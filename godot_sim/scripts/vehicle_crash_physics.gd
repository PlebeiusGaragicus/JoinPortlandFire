class_name VehicleCrashPhysics
extends Node3D
## V10 VEHICLE CRASH PHYSICS & MVC EXTRICATION SCENES
##   - Planar rigid-body impulse solver (mass, yaw inertia, restitution, friction) for Engine 9 vs AI, AI vs AI & AI vs wall.
##   - A struck vehicle leaves its TrafficManager lane and slides on locked tires along the road surface until it stops.
##   - Crumple: the vehicle's meshes are copied, subdivided near the hit, pushed in, creased and re-normalled on a worker
##     thread. Source meshes are shared by the whole fleet and are never written to.
##   - Shards, steam/smoke, skid ribbons, hazards and synthesized crash audio.
##   - spawn_mvc_scene() stages a two-car wreck at one of five FMA 09 intersections.

## info: {pos, address, severity 0..1, closing_mps, delta_v_mps, engine9, vehicle, body}
signal crash_occurred(info: Dictionary)
signal mvc_scene_spawned(info: Dictionary)

const MIN_CRASH_SPEED := 2.6           # Engine 9 or a moving wreck against a vehicle, m/s closing
const AI_AI_CRASH_SPEED := 4.5         # two drivers on their lanes; below this it is just a tight squeeze
const AI_AI_RANGE := 260.0             # unscripted AI crashes only happen where someone could see them
const MAX_AI_AI_ACTIVE := 2
const CLEANUP_DIST := 240.0
const CLEANUP_TIME := 120.0
const SCENE_MAX_AGE := 900.0           # a dispatched scene nobody ever reaches
const STEAM_THRESHOLD := 0.35
const WHEEL_SAFE_Y := 0.42             # nothing below this height is ever displaced
const MAX_DENTS := 7
const SLIDE_MASK := 2 | 4 | 16
const GRAVITY := 9.81
const SAMPLE_RATE := 22050

const V10 := "res://assets_v4/v10_veh_"
## a = bullet vehicle (front damage), b = struck vehicle. yaw_*: travel heading, 0 = north (-Z). rest_*: extra rotation
## at final rest. hit_b: contact on b as a fraction of its half width/length. push: metres b was shoved by a.
const MVC_SITES := [
	{
		"pos": Vector2(-38.9, -156.2), "address": "SE Cesar E Chavez Blvd & SE Hawthorne Blvd",
		"desc": "Two-vehicle T-bone, front passenger pinned behind crushed door",
		"a": "rivian_suv", "b": "toyota_prius", "yaw_a": 0.0, "yaw_b": -PI * 0.5,
		"rest_a": -0.16, "rest_b": 0.42, "hit_b": Vector2(1.0, -0.10), "push": 4.2,
	},
	{
		"pos": Vector2(-55.1, -961.7), "address": "SE Cesar E Chavez Blvd & SE Stark St",
		"desc": "Offset head-on, both hoods crushed, one occupant trapped by the dash",
		"a": "subaru_outback", "b": "rivian_suv", "yaw_a": PI, "yaw_b": 0.0,
		"rest_a": 0.20, "rest_b": 0.34, "hit_b": Vector2(-0.38, -1.0), "push": 1.6,
	},
	{
		"pos": Vector2(-271.6, -156.9), "address": "SE Hawthorne Blvd & SE 37th Ave",
		"desc": "Delivery van into passenger-side doors, patient entrapped",
		"a": "delivery_van", "b": "subaru_outback", "yaw_a": -PI * 0.5, "yaw_b": PI,
		"rest_a": 0.10, "rest_b": -0.38, "hit_b": Vector2(1.0, 0.08), "push": 3.6,
	},
	{
		"pos": Vector2(-23.0, 650.8), "address": "SE Cesar E Chavez Blvd & SE Division St",
		"desc": "High-speed rear-end, trunk crushed into the rear seat",
		"a": "rivian_suv", "b": "toyota_prius", "yaw_a": 0.0, "yaw_b": 0.0,
		"rest_a": 0.08, "rest_b": -0.36, "hit_b": Vector2(0.22, 1.0), "push": 5.5,
	},
	{
		"pos": Vector2(-564.1, -645.6), "address": "SE Belmont St & SE 34th Ave",
		"desc": "Red-light T-bone, front doors jammed, extrication needed",
		"a": "toyota_prius", "b": "subaru_outback", "yaw_a": PI * 0.5, "yaw_b": 0.0,
		"rest_a": 0.18, "rest_b": -0.30, "hit_b": Vector2(1.0, -0.22), "push": 2.6,
	},
]


## One blow, in the vehicle's body space.
class Dent:
	var center: Vector3
	var dir: Vector3            # unit, pointing into the vehicle
	var depth: float
	var radius: float
	var span: float             # half width of the contact patch
	var phase: float


class MeshPart:
	var node: MeshInstance3D
	var original: Mesh
	var overrides: Array[Material] = []
	var to_body: Transform3D
	var arrays: Array = []      # one surface array set per surface
	var mats: Array[Material] = []
	var names: PackedStringArray = PackedStringArray()


class CrashRecord:
	var v: TrafficManager.AIVehicle
	var vel: Vector3 = Vector3.ZERO
	var ang: float = 0.0
	var yaw: float = 0.0
	var asleep: bool = false
	var site: int = -1
	var visited: bool = false
	var age: float = 0.0
	var unseen: float = 0.0
	var last_hit: float = -10.0
	var front_damage: float = 0.0
	var dents: int = 0
	var phase: float = 0.0
	# suspension: x = pitch, y = roll
	var tilt: Vector2 = Vector2.ZERO
	var tilt_vel: Vector2 = Vector2.ZERO
	var tip: float = 0.0              # cyclists fall over
	var wall_normal: Vector3 = Vector3.ZERO
	var wall_time: float = 0.0
	var ground: PackedVector3Array = PackedVector3Array()
	var ground_center: Vector3 = Vector3.ZERO
	var parts: Array[MeshPart] = []
	var head_glow: StandardMaterial3D
	var head_glow_energy: float = 0.0
	var box: BoxShape3D
	var box_node: CollisionShape3D
	var box_size: Vector3
	var box_pos: Vector3
	var pending: Array[Dent] = []
	var job: CrumpleJob
	var task: int = -1
	var skid: SkidMarks
	var wheel_last: PackedVector3Array = PackedVector3Array()
	var skid_alpha: float = 0.0
	var steam: CPUParticles3D
	var smoke: CPUParticles3D
	var debris: Array[DebrisField] = []


## Dark rubber ribbons, one growing triangle list per crash.
class SkidMarks:
	extends MeshInstance3D
	const MAX_VERTS := 4200
	var _v := PackedVector3Array()
	var _n := PackedVector3Array()
	var _c := PackedColorArray()
	var _dirty := false

	func add_segment(a: Vector3, b: Vector3, width: float, alpha_a: float, alpha_b: float) -> void:
		if _v.size() >= MAX_VERTS:
			return
		var side := (b - a).cross(Vector3.UP)
		if side.length_squared() < 1e-6:
			return
		side = side.normalized() * width * 0.5
		var ca := Color(1.0, 1.0, 1.0, alpha_a)
		var cb := Color(1.0, 1.0, 1.0, alpha_b)
		_v.append_array([a - side, b - side, b + side, a - side, b + side, a + side])
		_c.append_array([ca, cb, cb, ca, cb, ca])
		for k in range(6):
			_n.append(Vector3.UP)
		_dirty = true

	func commit() -> void:
		if not _dirty:
			return
		_dirty = false
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = _v
		arr[Mesh.ARRAY_NORMAL] = _n
		arr[Mesh.ARRAY_COLOR] = _c
		var am := mesh as ArrayMesh
		if am == null:
			am = ArrayMesh.new()
			mesh = am
		am.clear_surfaces()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)


## Glass cubes & bumper fragments that fly, bounce once or twice and stay on the road.
class DebrisField:
	extends Node3D
	var _mm: Array[MultiMesh] = []
	var _pos := PackedVector3Array()
	var _vel := PackedVector3Array()
	var _rot := PackedVector3Array()
	var _size := PackedFloat32Array()
	var _floor := PackedFloat32Array()
	var _n_glass: int = 0
	var _left: int = 0

	func build(at: Vector3, dir: Vector3, n_glass: int, n_trim: int, floor_y: float, glass_mesh: Mesh, trim_mesh: Mesh, rng: RandomNumberGenerator) -> void:
		_n_glass = n_glass
		_left = n_glass + n_trim
		for pair: Array in [[glass_mesh, n_glass], [trim_mesh, n_trim]]:
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.mesh = pair[0]
			mm.instance_count = pair[1]
			mm.custom_aabb = AABB(at - Vector3(14.0, 3.0, 14.0), Vector3(28.0, 8.0, 28.0))
			var mi := MultiMeshInstance3D.new()
			mi.multimesh = mm
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.visibility_range_end = 110.0
			add_child(mi)
			_mm.append(mm)
		for i in range(_left):
			var glass := i < n_glass
			_pos.append(at + Vector3(rng.randf_range(-0.5, 0.5), rng.randf_range(-0.1, 0.4), rng.randf_range(-0.5, 0.5)))
			var out := Vector3(rng.randfn(0.0, 1.0), 0.0, rng.randfn(0.0, 1.0)) * (1.5 if glass else 1.1)
			_vel.append(dir * rng.randf_range(0.3, 4.5) + out + Vector3.UP * rng.randf_range(0.6, 3.4))
			_rot.append(Vector3(rng.randf() * TAU, rng.randf() * TAU, rng.randf() * TAU))
			_size.append(rng.randf_range(0.6, 2.0) if glass else rng.randf_range(0.5, 1.5))
			_floor.append(floor_y)
		_write()

	func step(dt: float) -> bool:
		## False once everything has settled.
		if _left <= 0:
			return false
		for i in range(_pos.size()):
			var vel := _vel[i]
			if vel == Vector3.ZERO:
				continue
			vel.y -= 9.81 * dt
			var p := _pos[i] + vel * dt
			var rest := _floor[i] + 0.008 * _size[i]
			if p.y <= rest:
				p.y = rest
				vel = Vector3(vel.x * 0.5, -vel.y * 0.28, vel.z * 0.5)
				if vel.length_squared() < 0.16:
					vel = Vector3.ZERO
					_rot[i] = Vector3(0.0, _rot[i].y, 0.0)
					_left -= 1
			else:
				_rot[i] += Vector3(9.0, 5.0, 7.0) * dt
			_pos[i] = p
			_vel[i] = vel
		_write()
		return _left > 0

	func _write() -> void:
		for i in range(_pos.size()):
			var xf := Transform3D(Basis.from_euler(_rot[i]).scaled(Vector3.ONE * _size[i]), _pos[i])
			if i < _n_glass:
				_mm[0].set_instance_transform(i, xf)
			else:
				_mm[1].set_instance_transform(i - _n_glass, xf)


## Pure array work; runs on a WorkerThreadPool thread and touches no nodes or resources.
class CrumpleJob:
	extends RefCounted
	const MAX_EDGE := 0.18
	const MAX_INDICES := 90000
	var dents: Array[Dent] = []
	var arrays: Array = []                 # [part][surface] -> surface arrays; replaced with new arrays where changed
	var names: Array[PackedStringArray] = []
	var xforms: Array[Transform3D] = []
	var changed: PackedByteArray = PackedByteArray()

	func run() -> void:
		for d in dents:
			for p in range(arrays.size()):
				for s in range((arrays[p] as Array).size()):
					var nm := names[p][s]
					if nm.begins_with("Tire") or nm.begins_with("Wheel") or nm.begins_with("Caliper"):
						continue
					var out := _dent_surface(arrays[p][s], xforms[p], nm, d)
					if not out.is_empty():
						arrays[p][s] = out
						changed[p] = 1

	static func falloff(p: Vector3, d: Dent) -> float:
		var t := d.dir.cross(Vector3.UP).normalized()
		var q := p - d.center
		q -= t * clampf(q.dot(t), -d.span, d.span)
		var dist := q.length()
		if dist >= d.radius:
			return 0.0
		var w := 1.0 - dist / d.radius
		return w * w * (3.0 - 2.0 * w) * smoothstep(WHEEL_SAFE_Y, WHEEL_SAFE_Y + 0.18, p.y)

	static func displace(p: Vector3, d: Dent, w: float) -> Vector3:
		## Two crossed families of sharp-ridged waves read as buckled sheet metal rather than a smooth bowl.
		var r1 := 1.0 - 2.0 * absf(sin(p.dot(Vector3(5.1, 6.4, 3.2)) + d.phase))
		var r2 := 1.0 - 2.0 * absf(sin(p.dot(Vector3(-3.7, 4.9, 7.3)) + d.phase * 1.7))
		var buckle := 0.6 * r1 + 0.4 * r2
		var out := p + d.dir * (d.depth * w * (1.0 + 0.36 * buckle))
		# Hoods & trunk lids tent upward when crushed lengthwise; doors mostly fold in.
		var tent := (0.34 if absf(d.dir.z) > 0.6 else 0.12) * smoothstep(0.62, 0.95, p.y) * (1.0 - smoothstep(1.15, 1.5, p.y))
		out.y += d.depth * w * (tent * (0.45 + 0.75 * buckle))
		out.y = maxf(out.y, WHEEL_SAFE_Y)
		return out

	func _dent_surface(src: Array, xf: Transform3D, nm: String, d: Dent) -> Array:
		var verts: PackedVector3Array = src[Mesh.ARRAY_VERTEX]
		var body_v: PackedVector3Array = xf * verts
		var reach := d.radius + d.span
		var r2 := reach * reach
		# Triangles can be far bigger than the dent, so test the surface bounds rather than its vertices.
		var box := AABB(body_v[0], Vector3.ZERO)
		for p in body_v:
			box = box.expand(p)
		if not box.grow(reach).has_point(d.center):
			return []

		var idx: PackedInt32Array
		if src[Mesh.ARRAY_INDEX] != null:
			idx = (src[Mesh.ARRAY_INDEX] as PackedInt32Array).duplicate()
		else:
			for i in range(verts.size()):
				idx.append(i)
		var norms: PackedVector3Array = (src[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
		var uvs := PackedVector2Array()
		if src[Mesh.ARRAY_TEX_UV] != null:
			uvs = (src[Mesh.ARRAY_TEX_UV] as PackedVector2Array).duplicate()
		var tans := PackedFloat32Array()
		if src[Mesh.ARRAY_TANGENT] != null:
			tans = (src[Mesh.ARRAY_TANGENT] as PackedFloat32Array).duplicate()
		var cols := PackedColorArray()
		if src[Mesh.ARRAY_COLOR] != null:
			cols = (src[Mesh.ARRAY_COLOR] as PackedColorArray).duplicate()

		# 1. Subdivide long edges near the hit. The test uses only edge end points, so both sides of a seam agree.
		if not (nm.begins_with("Interior") or nm.begins_with("Seat") or nm.begins_with("Stanchion")):
			for _pass in range(4):
				if idx.size() > MAX_INDICES:
					break
				var mids := {}
				var out := PackedInt32Array()
				var split := false
				for t in range(0, idx.size(), 3):
					var c := [idx[t], idx[t + 1], idx[t + 2]]
					var m := [-1, -1, -1]
					var any := false
					for e in range(3):
						var a: int = c[e]
						var b: int = c[(e + 1) % 3]
						var pa := body_v[a]
						var pb := body_v[b]
						if pa.distance_squared_to(pb) <= MAX_EDGE * MAX_EDGE:
							continue
						if Geometry3D.get_closest_point_to_segment(d.center, pa, pb).distance_squared_to(d.center) > r2:
							continue
						var key := mini(a, b) * 0x1000000 + maxi(a, b)
						if not mids.has(key):
							mids[key] = body_v.size()
							body_v.append((pa + pb) * 0.5)
							norms.append((norms[a] + norms[b]).normalized())
							if not uvs.is_empty():
								uvs.append((uvs[a] + uvs[b]) * 0.5)
							if not cols.is_empty():
								cols.append(cols[a].lerp(cols[b], 0.5))
							if not tans.is_empty():
								for k in range(3):
									tans.append((tans[a * 4 + k] + tans[b * 4 + k]) * 0.5)
								tans.append(tans[a * 4 + 3])
						m[e] = mids[key]
						any = true
					if not any:
						out.append_array(c)
						continue
					split = true
					_emit_split(out, c, m)
				idx = out
				if not split:
					break

		# 2. Keep roof/upper cabin glass intact so SUVs never turn into hollow X-ray cages; only knock out
		#    lower windshield/side-door glass directly at the crush core (y < 1.38m)!
		var glass := nm.contains("Glass")
		if glass:
			var kept := PackedInt32Array()
			for t in range(0, idx.size(), 3):
				var mid := (body_v[idx[t]] + body_v[idx[t + 1]] + body_v[idx[t + 2]]) / 3.0
				var ragged := 0.84 + 0.16 * sin(mid.x * 7.0 + mid.y * 9.0 + mid.z * 8.0 + d.phase)
				if mid.y > 1.38 or mid.distance_to(d.center) > reach * 0.58 * ragged:
					kept.append_array([idx[t], idx[t + 1], idx[t + 2]])
			idx = kept

		# 3. Push the sheet metal in.
		var moved := PackedByteArray()
		moved.resize(body_v.size())
		var n_moved := 0
		var rest := body_v.duplicate()
		for i in range(body_v.size()):
			if rest[i].distance_squared_to(d.center) >= r2:
				continue
			var w := falloff(rest[i], d)
			if w > 0.0005:
				body_v[i] = displace(rest[i], d, w)
				moved[i] = 1
				n_moved += 1
		if n_moved == 0 and not glass:
			return []

		# 4. New smooth normals for every moved vertex. Vertices that shared a position AND a normal (UV seams) are
		#    welded; factory hard edges keep separate normals.
		var acc := {}
		var key_of := {}
		for t in range(0, idx.size(), 3):
			var a := idx[t]
			var b := idx[t + 1]
			var c2 := idx[t + 2]
			if moved[a] + moved[b] + moved[c2] == 0:
				continue
			var fn := (body_v[c2] - body_v[a]).cross(body_v[b] - body_v[a])    # Godot winds front faces clockwise
			for i: int in [a, b, c2]:
				if moved[i] == 0:
					continue
				var k: Vector4i
				if key_of.has(i):
					k = key_of[i]
				else:
					var n := (norms[i] * 12.0).round()
					var q := (rest[i] * 2000.0).round()
					k = Vector4i(int(q.x), int(q.y), int(q.z), int(n.x + 13.0) + int(n.y + 13.0) * 32 + int(n.z + 13.0) * 1024)
					key_of[i] = k
				acc[k] = (acc.get(k, Vector3.ZERO) as Vector3) + fn
		var to_mesh_n := xf.basis.transposed()
		for i: int in key_of:
			var n: Vector3 = to_mesh_n * (acc[key_of[i]] as Vector3)
			if n.length_squared() > 1e-14:
				norms[i] = n.normalized()

		var res: Array = []
		res.resize(Mesh.ARRAY_MAX)
		var back: PackedVector3Array = xf.affine_inverse() * body_v
		for i in range(verts.size()):
			if moved[i] == 0:
				back[i] = verts[i]
		res[Mesh.ARRAY_VERTEX] = back
		res[Mesh.ARRAY_NORMAL] = norms
		if not uvs.is_empty():
			res[Mesh.ARRAY_TEX_UV] = uvs
		if not tans.is_empty():
			res[Mesh.ARRAY_TANGENT] = tans
		if not cols.is_empty():
			res[Mesh.ARRAY_COLOR] = cols
		res[Mesh.ARRAY_INDEX] = idx
		return res

	static func _emit_split(out: PackedInt32Array, c: Array, m: Array) -> void:
		## c = corners, m[e] = midpoint of edge e -> e+1 or -1. Winding is preserved.
		var n := int(m[0] >= 0) + int(m[1] >= 0) + int(m[2] >= 0)
		if n == 3:
			out.append_array([c[0], m[0], m[2], m[0], c[1], m[1], m[2], m[1], c[2], m[0], m[1], m[2]])
			return
		for e in range(3):
			var a: int = c[e]
			var b: int = c[(e + 1) % 3]
			var o: int = c[(e + 2) % 3]
			if n == 1 and m[e] >= 0:
				out.append_array([a, m[e], o, m[e], b, o])
				return
			if n == 2 and m[(e + 2) % 3] < 0:
				# edges a-b and b-o are split, o-a is not
				var ab: int = m[e]
				var bo: int = m[(e + 1) % 3]
				out.append_array([ab, b, bo, a, ab, bo, a, bo, o])
				return


var world_data: WorldData
var traffic: TrafficManager
var engine9: Engine9Controller

var records: Array[CrashRecord] = []

var _clock: float = 0.0
var _tick: int = 0
var _rng := RandomNumberGenerator.new()
var _surface_cache: Dictionary = {}     # Mesh -> {arrays, names}
var _skid_mat: StandardMaterial3D
var _glass_mesh: BoxMesh
var _trim_mesh: PrismMesh
var _spark_mesh: QuadMesh
var _puff_mesh: QuadMesh
var _sounds: Dictionary = {}
var _sound_task: int = -1
var _voices: Array[AudioStreamPlayer3D] = []
var _voice_until := PackedFloat64Array()
var _hiss: AudioStreamPlayer3D
var _hiss_pos: int = 0


func setup(wd: WorldData, traffic_ref: TrafficManager, engine9_ref: Engine9Controller) -> void:
	world_data = wd
	traffic = traffic_ref
	engine9 = engine9_ref
	if traffic != null:
		traffic.crash_physics = self
	if engine9 != null:
		engine9.crash_physics = self
	_rng.seed = 90909
	_build_shared_resources()
	_build_voices()
	if _sounds.is_empty() and _sound_task < 0:
		_sound_task = WorkerThreadPool.add_task(_bake_sounds)


func _exit_tree() -> void:
	_wait_for_sounds()
	for rec in records:
		if rec.task >= 0:
			WorkerThreadPool.wait_for_task_completion(rec.task)
			rec.task = -1


# --- Public API -------------------------------------------------------------------------------------------------

func report_engine9_impact(body: Object, point: Vector3, normal: Vector3, e9_velocity: Vector3) -> bool:
	## Called by Engine9Controller for each contact. normal points from Engine 9 into the vehicle. Returns true when
	## the momentum exchange was applied, false when this is an ordinary bump or an immovable obstacle.
	if traffic == null or engine9 == null:
		return false
	var v := traffic.find_vehicle(body)
	return v != null and _engine9_contact(v, point, normal, e9_velocity)


func spawn_mvc_scene(idx: int = -1) -> Dictionary:
	## Stage a two-vehicle wreck. idx 0..4 picks the intersection, -1 a random free one. If Engine 9 is standing on the
	## chosen spot the next free site is used. Returns {pos, address, desc, index} or {} when no models are loaded.
	if traffic == null or world_data == null:
		return {}
	var n := MVC_SITES.size()
	var pick := posmod(idx, n) if idx >= 0 else _rng.randi_range(0, n - 1)
	for k in range(n):
		var c := (pick + k) % n
		var sp: Vector2 = MVC_SITES[c]["pos"]
		var blocked := engine9 != null and sp.distance_to(Vector2(engine9.global_position.x, engine9.global_position.z)) < 14.0
		if not blocked and (idx >= 0 or not _site_active(c)):
			pick = c
			break
	_clear_site(pick)
	return _stage_scene(pick)


func reset_all_crashes() -> void:
	## Repair every vehicle, clear every wreck, skid mark & plume, and put AI vehicles back on their routes.
	for rec in records.duplicate():
		_end_crash(rec)
	if engine9 != null:
		engine9.clear_impact_state()


func get_active_crash_count() -> int:
	return records.size()


# --- Impact solver ----------------------------------------------------------------------------------------------

static func solve_impact(ma: float, ia: float, ra: Vector3, va: Vector3, wa: float,
		inv_mb: float, inv_ib: float, rb: Vector3, vb: Vector3, wb: float, n: Vector3, e: float, mu: float) -> Dictionary:
	## Planar impulse between A and B at a shared contact. n: unit, A -> B. inv_mb = inv_ib = 0 makes B immovable.
	var rel := (va + Vector3.UP.cross(ra) * wa) - (vb + Vector3.UP.cross(rb) * wb)
	rel.y = 0.0
	var closing := rel.dot(n)
	if closing <= 0.0:
		return {}
	var ca := ra.cross(n).y
	var cb := rb.cross(n).y
	var jn := (1.0 + e) * closing / (1.0 / ma + inv_mb + ca * ca / ia + cb * cb * inv_ib)
	var imp := n * jn
	var slip := rel - n * closing
	if slip.length() > 0.01:
		var t := slip.normalized()
		var ta := ra.cross(t).y
		var tb := rb.cross(t).y
		imp += t * minf(mu * jn, slip.length() / (1.0 / ma + inv_mb + ta * ta / ia + tb * tb * inv_ib))
	return {
		"closing": closing,
		"dva": -imp / ma, "dwa": -ra.cross(imp).y / ia,
		"dvb": imp * inv_mb, "dwb": rb.cross(imp).y * inv_ib,
	}


static func _yaw_inertia(mass: float, half_len: float, half_wid: float) -> float:
	return mass * (half_len * half_len + half_wid * half_wid) / 3.0


func _flat(p: Vector3) -> Vector3:
	return Vector3(p.x, 0.0, p.z)


func _ai_velocity(v: TrafficManager.AIVehicle) -> Vector3:
	var rec := _record_of(v)
	if rec != null:
		return rec.vel
	return _flat(-v.body.transform.basis.z).normalized() * v.cur_speed


func _engine9_contact(v: TrafficManager.AIVehicle, point: Vector3, normal: Vector3, ve: Vector3) -> bool:
	var n := _flat(normal)
	if n.length() < 0.4:
		n = _flat(v.body.global_position - engine9.global_position)
	n = n.normalized()
	var closing := (ve - _ai_velocity(v)).dot(n)
	var rec := _record_of(v)
	if rec == null and closing < MIN_CRASH_SPEED:
		return false
	# Pinned between the bumper and a wall: as solid as the wall.
	if rec != null and rec.wall_time > 0.0 and rec.wall_normal.dot(n) < -0.4 and closing < MIN_CRASH_SPEED:
		return false
	if closing <= 0.0:
		return true    # already separating
	var hard := closing >= MIN_CRASH_SPEED and (rec == null or _clock - rec.last_hit > 0.25)
	if rec == null:
		rec = _begin_crash(v)
	rec.asleep = false

	var patch := 0.5
	var ef := -engine9.global_transform.basis.z
	var touch := _obb_contact(engine9.global_position, ef, Engine9Controller.HULL_HALF_LEN, Engine9Controller.HULL_HALF_WID,
		v.body.global_position, -v.body.global_transform.basis.z, v.half_len, v.half_wid, 0.2)
	if not touch.is_empty():
		point = touch["point"]
		patch = touch["half_width"]
	var ra := _flat(point - engine9.global_position)
	var rb := _flat(point - v.body.global_position)
	var e := lerpf(0.22, 0.06, clampf(closing / 18.0, 0.0, 1.0)) if hard else 0.0
	var res := solve_impact(Engine9Controller.MASS_KG,
		_yaw_inertia(Engine9Controller.MASS_KG, Engine9Controller.HULL_HALF_LEN, Engine9Controller.HULL_HALF_WID), ra, ve, 0.0,
		1.0 / v.mass, 1.0 / _yaw_inertia(v.mass, v.half_len, v.half_wid), rb, rec.vel, rec.ang, n, e, 0.35 if hard else 0.15)
	if res.is_empty():
		return true
	var severity := clampf(closing / 14.0, 0.0, 1.0) if hard else 0.0
	engine9.apply_crash_impulse(res["dva"], res["dwa"], severity)
	_kick(rec, res["dvb"], res["dwb"])
	if hard:
		var info := _damage(rec, point, n, severity, patch, closing, (res["dvb"] as Vector3).length(), true)
		if engine9.audio_mgr != null:
			engine9.audio_mgr.play_collision_bump(0.4 + 0.6 * severity)
		engine9.vehicle_impact.emit(info)
	return true


func _vehicle_contact(a: TrafficManager.AIVehicle, b: TrafficManager.AIVehicle, point: Vector3, normal: Vector3, min_speed: float) -> bool:
	## normal: a -> b. Returns false when the closing speed is too low to knock an undamaged vehicle off its route.
	var n := _flat(normal)
	if n.length() < 0.4:
		n = _flat(b.body.global_position - a.body.global_position)
	n = n.normalized()
	var closing := (_ai_velocity(a) - _ai_velocity(b)).dot(n)
	var ra_rec := _record_of(a)
	var rb_rec := _record_of(b)
	if (ra_rec == null or rb_rec == null) and closing < min_speed:
		return false
	if closing <= 0.0:
		return true
	var hard := closing >= MIN_CRASH_SPEED
	if ra_rec == null:
		ra_rec = _begin_crash(a)
	if rb_rec == null:
		rb_rec = _begin_crash(b)
	ra_rec.asleep = false
	rb_rec.asleep = false
	var patch := 0.5
	var touch := _obb_contact(a.body.global_position, -a.body.global_transform.basis.z, a.half_len, a.half_wid,
		b.body.global_position, -b.body.global_transform.basis.z, b.half_len, b.half_wid, 0.2)
	if not touch.is_empty():
		point = touch["point"]
		patch = touch["half_width"]
	var res := solve_impact(a.mass, _yaw_inertia(a.mass, a.half_len, a.half_wid), _flat(point - a.body.global_position), ra_rec.vel, ra_rec.ang,
		1.0 / b.mass, 1.0 / _yaw_inertia(b.mass, b.half_len, b.half_wid), _flat(point - b.body.global_position), rb_rec.vel, rb_rec.ang,
		n, 0.12 if hard else 0.0, 0.35)
	if res.is_empty():
		return true
	_kick(ra_rec, res["dva"], res["dwa"])
	_kick(rb_rec, res["dvb"], res["dwb"])
	if hard:
		# The lighter vehicle takes more of the crush.
		var sev := clampf(closing / 14.0, 0.0, 1.0)
		var share := clampf(b.mass / (a.mass + b.mass) * 2.0, 0.35, 1.2)
		_damage(ra_rec, point, -n, clampf(sev * share, 0.0, 1.0), patch, closing, (res["dva"] as Vector3).length(), false)
		_damage(rb_rec, point, n, clampf(sev * (2.0 - share), 0.0, 1.0), patch, closing, (res["dvb"] as Vector3).length(), false)
	return true


static func _obb_contact(ca: Vector3, fa: Vector3, la: float, wa: float, cb: Vector3, fb: Vector3, lb: float, wb: float, margin: float) -> Dictionary:
	## 2D oriented-box test in XZ. {} or {normal: a -> b, point, half_width}. Boxes within `margin` count as touching.
	var a2 := Vector2(ca.x, ca.z)
	var b2 := Vector2(cb.x, cb.z)
	var af := Vector2(fa.x, fa.z).normalized()
	var bf := Vector2(fb.x, fb.z).normalized()
	var d := b2 - a2
	var best := INF
	var n := Vector2.ZERO
	for ax: Vector2 in [af, af.orthogonal(), bf, bf.orthogonal()]:
		var ra := la * absf(ax.dot(af)) + wa * absf(ax.dot(af.orthogonal()))
		var rb := lb * absf(ax.dot(bf)) + wb * absf(ax.dot(bf.orthogonal()))
		var sep := d.dot(ax)
		var overlap := ra + rb - absf(sep)
		if overlap < -margin:
			return {}
		if overlap < best:
			best = overlap
			n = ax * (1.0 if sep >= 0.0 else -1.0)
	var grow := margin * 0.5 + 0.03
	var shared := Geometry2D.intersect_polygons(_obb_poly(a2, af, la + grow, wa + grow), _obb_poly(b2, bf, lb + grow, wb + grow))
	var point := (a2 + b2) * 0.5
	var half := 0.4
	if not shared.is_empty():
		var poly: PackedVector2Array = shared[0]
		point = Vector2.ZERO
		var lo := INF
		var hi := -INF
		for q in poly:
			point += q
			lo = minf(lo, q.dot(n.orthogonal()))
			hi = maxf(hi, q.dot(n.orthogonal()))
		point /= float(poly.size())
		half = (hi - lo) * 0.5
	return {"normal": Vector3(n.x, 0.0, n.y), "point": Vector3(point.x, (ca.y + cb.y) * 0.5, point.y), "half_width": half}


static func _obb_poly(c: Vector2, f: Vector2, l: float, w: float) -> PackedVector2Array:
	var s := f.orthogonal()
	return PackedVector2Array([c + f * l + s * w, c + f * l - s * w, c - f * l - s * w, c - f * l + s * w])


func _kick(rec: CrashRecord, dv: Vector3, dw: float) -> void:
	rec.vel += _flat(dv)
	rec.ang = clampf(rec.ang + dw, -7.0, 7.0)
	var b := rec.v.body.transform.basis
	var soft := 0.35 if rec.v.is_bus else 1.0
	rec.tilt_vel.x = clampf(rec.tilt_vel.x + dv.dot(-b.z) * 0.14 * soft, -1.1, 1.1)
	rec.tilt_vel.y = clampf(rec.tilt_vel.y + dv.dot(b.x) * 0.20 * soft, -1.3, 1.3)


# --- Crash lifecycle --------------------------------------------------------------------------------------------

func _record_of(v: TrafficManager.AIVehicle) -> CrashRecord:
	if v.crashed:
		for rec in records:
			if rec.v == v:
				return rec
	return null


func _begin_crash(v: TrafficManager.AIVehicle) -> CrashRecord:
	var rec := CrashRecord.new()
	rec.v = v
	rec.vel = _flat(-v.body.transform.basis.z).normalized() * v.cur_speed
	rec.yaw = v.body.transform.basis.get_euler().y
	rec.phase = _rng.randf() * TAU
	for c in v.body.get_children():
		if c is CollisionShape3D:
			rec.box_node = c
			rec.box = (c as CollisionShape3D).shape as BoxShape3D
			rec.box_size = rec.box.size
			rec.box_pos = rec.box_node.position
	v.body.collision_mask = SLIDE_MASK
	traffic.mark_crashed(v)
	records.append(rec)
	return rec


func _end_crash(rec: CrashRecord) -> void:
	if rec.task >= 0:
		WorkerThreadPool.wait_for_task_completion(rec.task)
		rec.task = -1
	records.erase(rec)
	for n: Node in [rec.skid, rec.steam, rec.smoke]:
		if n != null:
			n.queue_free()
	for f in rec.debris:
		f.queue_free()
	var v := rec.v
	if rec.site >= 0:
		traffic.wrecks.erase(v)
		v.body.queue_free()
		return
	for part in rec.parts:
		part.node.mesh = part.original
		for i in range(part.overrides.size()):
			part.node.set_surface_override_material(i, part.overrides[i])
	rec.box.size = rec.box_size
	rec.box_node.position = rec.box_pos
	v.body.collision_mask = 0
	for ex in v.body.get_collision_exceptions():
		v.body.remove_collision_exception_with(ex)
	traffic.recover_vehicle(v, _viewer_position())


func _viewer_position() -> Vector3:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	if cam != null:
		return cam.global_position
	return engine9.global_position if engine9 != null else Vector3.ZERO


func _damage(rec: CrashRecord, point: Vector3, dir: Vector3, severity: float, patch: float, closing: float, delta_v: float, by_e9: bool) -> Dictionary:
	## Crumple, glass, plume, debris & sound for one hard hit. dir points into the vehicle.
	rec.last_hit = _clock
	var v := rec.v
	var ground := _ground_y(rec, point.x, point.z)
	var at := Vector3(point.x, ground + minf(0.85, v.height * 0.5), point.z)
	var fling := (rec.vel * 0.5 + dir * closing * 0.25)
	if not v.is_cyclist:
		_queue_dent(rec, at, dir, severity, patch)
		_spawn_debris(rec, at, fling, severity, ground, false)
		_burst(at, fling, severity)
		_play("crash" if severity > 0.3 else "crunch", at, lerpf(-4.0, 7.0, severity), _rng.randf_range(0.9, 1.1))
		_play("glass", at, lerpf(-9.0, 2.0, severity), _rng.randf_range(0.92, 1.12))
	else:
		_play("crunch", at, -6.0, 1.3)
	var slide := rec.vel.length()
	if slide > 2.5 and not v.is_cyclist:
		_play("screech", at, lerpf(-10.0, 0.0, clampf(slide / 12.0, 0.0, 1.0)), _rng.randf_range(0.92, 1.05), slide / (_grip() * GRAVITY))
	var info := {
		"pos": at, "address": world_data.find_nearest_street(at.x, at.z), "severity": severity, "closing_mps": closing,
		"delta_v_mps": delta_v, "engine9": by_e9, "vehicle": v.model_path.get_file().get_basename(), "body": v.body,
	}
	crash_occurred.emit(info)
	return info


func _queue_dent(rec: CrashRecord, world_point: Vector3, world_dir: Vector3, severity: float, patch: float) -> void:
	var v := rec.v
	var inv := v.body.global_transform.affine_inverse()
	var p := inv * world_point
	var d := inv.basis * world_dir
	d.y = 0.0
	d = d.normalized()
	# Back out along the blow to where it entered the hull.
	p.x = clampf(p.x, -v.half_wid, v.half_wid)
	p.z = clampf(p.z, -v.half_len, v.half_len)
	var exit_t := INF
	if absf(d.x) > 0.05:
		exit_t = minf(exit_t, (signf(-d.x) * v.half_wid - p.x) / -d.x)
	if absf(d.z) > 0.05:
		exit_t = minf(exit_t, (signf(-d.z) * v.half_len - p.z) / -d.z)
	p -= d * clampf(exit_t, 0.0, v.half_len)
	# Hood & grille damage is what bursts the radiator.
	if p.z < -v.half_len * 0.5:
		rec.front_damage += severity * (1.0 if d.z > 0.5 else 0.6)
	if rec.front_damage >= STEAM_THRESHOLD and rec.steam == null:
		_start_plume(rec)
	if rec.dents >= MAX_DENTS:
		return
	rec.dents += 1
	var dent := Dent.new()
	dent.center = p
	dent.dir = d
	dent.radius = lerpf(0.85, 1.65, severity)
	dent.depth = lerpf(0.12, 0.78, severity) * (0.65 if v.is_bus else 1.0)
	if absf(d.x) > 0.7:
		dent.depth = minf(dent.depth, v.half_wid * 0.62)    # the far door stays put
	dent.span = clampf(patch, 0.15, 0.6)
	dent.phase = _rng.randf() * TAU
	rec.pending.append(dent)
	# Pull the collider in with the sheet metal so contact stays flush.
	if absf(d.z) > 0.7:
		var cut := minf(dent.depth * 0.55, rec.box.size.z - rec.box_size.z * 0.7)
		rec.box.size.z -= cut
		rec.box_node.position.z += signf(d.z) * cut * 0.5
	elif absf(d.x) > 0.7:
		var cut := minf(dent.depth * 0.4, rec.box.size.x - rec.box_size.x * 0.7)
		rec.box.size.x -= cut
		rec.box_node.position.x += signf(d.x) * cut * 0.5


# --- Mesh crumple -----------------------------------------------------------------------------------------------

func _collect_parts(rec: CrashRecord) -> void:
	var nodes: Array[MeshInstance3D] = []
	traffic._collect_meshes(rec.v.body, nodes)
	var body_inv := rec.v.body.global_transform.affine_inverse()
	for mi in nodes:
		var part := MeshPart.new()
		part.node = mi
		part.original = mi.mesh
		part.to_body = body_inv * mi.global_transform
		var n := mi.mesh.get_surface_count()
		if not _surface_cache.has(mi.mesh):
			var arrs: Array = []
			var names := PackedStringArray()
			for s in range(n):
				arrs.append(mi.mesh.surface_get_arrays(s))
				var m := mi.mesh.surface_get_material(s)
				names.append(m.resource_name if m != null else "")
			_surface_cache[mi.mesh] = {"arrays": arrs, "names": names}
		var entry: Dictionary = _surface_cache[mi.mesh]
		part.arrays = (entry["arrays"] as Array).duplicate()
		part.names = entry["names"]
		for s in range(n):
			part.overrides.append(mi.get_surface_override_material(s))
			var mat := mi.get_active_material(s) if mi.material_override == null else mi.mesh.surface_get_material(s)
			if part.names[s] == "HeadlightGlow" and mat is StandardMaterial3D:
				if rec.head_glow == null:
					rec.head_glow = mat.duplicate() as StandardMaterial3D
					rec.head_glow_energy = rec.head_glow.emission_energy_multiplier
				mat = rec.head_glow
			part.mats.append(mat)
		rec.parts.append(part)


func _pump_crumple(rec: CrashRecord) -> void:
	if rec.task >= 0:
		if not WorkerThreadPool.is_task_completed(rec.task):
			return
		WorkerThreadPool.wait_for_task_completion(rec.task)
		rec.task = -1
		_commit_crumple(rec)
	if rec.pending.is_empty():
		return
	if rec.parts.is_empty():
		_collect_parts(rec)
	var job := CrumpleJob.new()
	job.dents = rec.pending.duplicate()
	rec.pending.clear()
	for part in rec.parts:
		job.arrays.append(part.arrays.duplicate())
		job.names.append(part.names)
		job.xforms.append(part.to_body)
	job.changed.resize(rec.parts.size())
	rec.job = job
	rec.task = WorkerThreadPool.add_task(job.run)


func _commit_crumple(rec: CrashRecord) -> void:
	for i in range(rec.parts.size()):
		if rec.job.changed[i] == 0:
			continue
		var part := rec.parts[i]
		part.arrays = rec.job.arrays[i]
		var am := ArrayMesh.new()
		for s in range(part.arrays.size()):
			var arr: Array = part.arrays[s]
			if arr[Mesh.ARRAY_INDEX] != null and (arr[Mesh.ARRAY_INDEX] as PackedInt32Array).is_empty():
				continue    # every pane of this glass surface is gone
			am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			am.surface_set_material(am.get_surface_count() - 1, part.mats[s])
		for s in range(part.overrides.size()):
			part.node.set_surface_override_material(s, null)
		part.node.mesh = am
	rec.job = null


# --- Simulation -------------------------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if traffic == null or world_data == null:
		return
	_clock += delta
	_tick += 1
	_detect_contacts()
	var viewer := _viewer_position()
	for rec in records.duplicate():
		if not rec.asleep:
			_slide(rec, delta)
		_pump_crumple(rec)
		for f in rec.debris:
			f.step(delta)
		if _expired(rec, viewer, delta):
			_end_crash(rec)


func _expired(rec: CrashRecord, viewer: Vector3, delta: float) -> bool:
	rec.age += delta
	if viewer.distance_to(rec.v.body.global_position) <= CLEANUP_DIST:
		rec.visited = true
		rec.unseen = 0.0
		return false
	# A dispatched scene waits for the crew to get there before the out-of-sight timer applies.
	if rec.site >= 0 and not rec.visited:
		return rec.age > SCENE_MAX_AGE
	rec.unseen += delta
	return rec.unseen > CLEANUP_TIME


func _detect_contacts() -> void:
	## Catches vehicles that drive INTO something. Engine 9's own forward hits arrive via report_engine9_impact().
	var list := traffic.vehicles
	var e9_pos := engine9.global_position if engine9 != null else Vector3.INF
	var e9_fwd := -engine9.global_transform.basis.z if engine9 != null else Vector3.FORWARD
	var n_ai := 0
	for rec in records:
		if rec.site < 0:
			n_ai += 1
	var viewer := _viewer_position()
	for i in range(list.size()):
		var v := list[i]
		if v.crashed:
			continue
		var p := v.body.transform.origin
		if engine9 != null and p.distance_squared_to(e9_pos) < 144.0:
			var hit := _obb_contact(e9_pos, e9_fwd, Engine9Controller.HULL_HALF_LEN, Engine9Controller.HULL_HALF_WID,
				p, -v.body.transform.basis.z, v.half_len, v.half_wid, 0.03)
			if not hit.is_empty() and _engine9_contact(v, hit["point"], hit["normal"], engine9.get_planar_velocity()):
				continue
		if v.cur_speed > MIN_CRASH_SPEED:
			for w: TrafficManager.AIVehicle in traffic.wrecks.duplicate():
				if p.distance_squared_to(w.body.transform.origin) < 144.0 and _check_pair(v, w, MIN_CRASH_SPEED, 0.0):
					break
			if v.crashed:
				continue
		if (i + _tick) % 4 != 0 or n_ai >= MAX_AI_AI_ACTIVE or p.distance_to(viewer) > AI_AI_RANGE or v.ghost_time > 0.0:
			continue
		for j in range(list.size()):
			var o := list[j]
			if j == i or o.crashed or o.ghost_time > 0.0 or o.path == v.path or v.is_cyclist or o.is_cyclist:
				continue
			# Boxes must overlap by 0.25 m: mirrors brushing in adjacent lanes is not a crash.
			if p.distance_squared_to(o.body.transform.origin) < 144.0 and _check_pair(v, o, AI_AI_CRASH_SPEED, -0.25):
				n_ai += 2
				break


func _check_pair(a: TrafficManager.AIVehicle, b: TrafficManager.AIVehicle, min_speed: float, margin: float) -> bool:
	var hit := _obb_contact(a.body.transform.origin, -a.body.transform.basis.z, a.half_len, a.half_wid,
		b.body.transform.origin, -b.body.transform.basis.z, b.half_len, b.half_wid, margin)
	return not hit.is_empty() and _vehicle_contact(a, b, hit["point"], hit["normal"], min_speed)


func _grip() -> float:
	var wet := engine9.weather_ctrl.road_wetness if engine9 != null and engine9.weather_ctrl != null else 0.0
	return lerpf(0.74, 0.46, clampf(wet, 0.0, 1.0))


func _ground_y(rec: CrashRecord, x: float, z: float) -> float:
	## Rendered road height: nearest baked lane point, corrected by the DEM slope between it and (x, z).
	var c := rec.ground_center
	if rec.ground.is_empty() and c == Vector3.ZERO or Vector2(x - c.x, z - c.z).length() > 25.0:
		rec.ground_center = Vector3(x, 0.0, z)
		rec.ground = traffic.road_points_near(rec.ground_center, 40.0)
	var dem := world_data.sample_height(x, z)
	var best := INF
	var near := Vector3.ZERO
	for p in rec.ground:
		var d2 := (p.x - x) * (p.x - x) + (p.z - z) * (p.z - z)
		if d2 < best:
			best = d2
			near = p
	if best > 15.0 * 15.0:
		return dem + 0.06
	return near.y + clampf(dem - world_data.sample_height(near.x, near.z), -0.8, 0.8)


func _slide(rec: CrashRecord, delta: float) -> void:
	var v := rec.v
	var body := v.body
	rec.wall_time = maxf(0.0, rec.wall_time - delta)
	var decel := _grip() * GRAVITY
	var inertia_ratio := _yaw_inertia(1.0, v.half_len, v.half_wid)
	rec.vel = rec.vel.move_toward(Vector3.ZERO, decel * delta)
	rec.ang = move_toward(rec.ang, 0.0, decel * v.half_len * 0.62 / inertia_ratio * delta)
	v.cur_speed = rec.vel.length()
	rec.yaw += rec.ang * delta

	# Suspension settles at ~1.6 Hz
	rec.tilt_vel += (-rec.tilt * 100.0 - rec.tilt_vel * 6.5) * delta
	rec.tilt += rec.tilt_vel * delta
	if v.is_cyclist:
		rec.tip = move_toward(rec.tip, 1.42, 3.4 * delta)

	var pos := body.position
	var wb := v.half_len * 0.62
	var fwd := Vector3(-sin(rec.yaw), 0.0, -cos(rec.yaw))
	var hf := _ground_y(rec, pos.x + fwd.x * wb, pos.z + fwd.z * wb)
	var hr := _ground_y(rec, pos.x - fwd.x * wb, pos.z - fwd.z * wb)
	var lift := absf(rec.tilt.y) * v.half_wid * 0.5 + absf(rec.tilt.x) * wb * 0.5 + sin(rec.tip) * v.half_wid
	pos.y = lerpf(pos.y, (hf + hr) * 0.5 + lift, clampf(delta * 14.0, 0.0, 1.0))
	body.transform = Transform3D(Basis.from_euler(Vector3(atan2(hf - hr, 2.0 * wb) + rec.tilt.x, rec.yaw, rec.tilt.y + rec.tip)), pos)

	var motion := rec.vel * delta
	for _bounce in range(3):
		if motion.length() < 0.0001:
			break
		var col := body.move_and_collide(motion, false, 0.01)
		if col == null:
			break
		motion = _slide_hit(rec, col)
	if absf(body.position.y - pos.y) > 0.001:
		body.position.y = pos.y

	_lay_rubber(rec)
	if rec.vel.length() < 0.06 and absf(rec.ang) < 0.04 and rec.tilt.length() + rec.tilt_vel.length() < 0.01 and (not v.is_cyclist or rec.tip >= 1.42):
		rec.asleep = true
		rec.vel = Vector3.ZERO
		rec.ang = 0.0
		v.cur_speed = 0.0
		if rec.skid != null:
			rec.skid.commit()


func _slide_hit(rec: CrashRecord, col: KinematicCollision3D) -> Vector3:
	## Resolve one contact of a sliding vehicle; returns the motion still to apply this tick.
	var other := col.get_collider()
	var n := _flat(col.get_normal())      # points at us
	if n.length() < 0.3:
		return Vector3.ZERO
	n = n.normalized()
	var rest := _flat(col.get_remainder())
	if engine9 != null and other == engine9:
		_engine9_contact(rec.v, col.get_position(), n, engine9.get_planar_velocity())
		return Vector3.ZERO
	var hit := traffic.find_vehicle(other)
	if hit != null and _vehicle_contact(rec.v, hit, col.get_position(), -n, MIN_CRASH_SPEED):
		return Vector3.ZERO
	if hit == null and other is AnimatableBody3D:
		rec.v.body.add_collision_exception_with(other as AnimatableBody3D)    # pedestrians & cyclists get out of the way
		return rest
	# Building, pole, parked vehicle or a driver we only nudged: bounce off.
	rec.wall_normal = n
	rec.wall_time = 0.15
	var v := rec.v
	var r := _flat(col.get_position() - v.body.global_position)
	var res := solve_impact(v.mass, _yaw_inertia(v.mass, v.half_len, v.half_wid), r, rec.vel, rec.ang,
		0.0, 0.0, Vector3.ZERO, Vector3.ZERO, 0.0, -n, 0.18, 0.4)
	if not res.is_empty():
		_kick(rec, res["dva"], res["dwa"])
		var closing: float = res["closing"]
		if closing > 4.0 and _clock - rec.last_hit > 0.2:
			_damage(rec, col.get_position(), n, clampf(closing / 15.0, 0.0, 1.0), 0.4, closing, (res["dva"] as Vector3).length(), false)
	return rest.slide(n)


# --- Skid marks -------------------------------------------------------------------------------------------------

func _wheel_points(v: TrafficManager.AIVehicle, pos: Vector3, yaw: float) -> PackedVector3Array:
	var f := Vector3(-sin(yaw), 0.0, -cos(yaw)) * v.half_len * 0.62
	var s := Vector3(cos(yaw), 0.0, -sin(yaw)) * v.half_wid * 0.82
	return PackedVector3Array([pos + f - s, pos + f + s, pos - f - s, pos - f + s])


func _make_skid(rec: CrashRecord) -> void:
	rec.skid = SkidMarks.new()
	rec.skid.name = "SkidMarks"
	rec.skid.material_override = _skid_mat
	rec.skid.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	rec.skid.visibility_range_end = 220.0
	add_child(rec.skid)


func _lay_rubber(rec: CrashRecord) -> void:
	if rec.v.is_cyclist:
		return
	var pts := _wheel_points(rec.v, rec.v.body.position, rec.yaw)
	if rec.wheel_last.is_empty():
		rec.wheel_last = pts
		return
	var step := 0.0
	for k in range(4):
		step = maxf(step, _flat(pts[k] - rec.wheel_last[k]).length())
	if step < 0.22:
		return
	if rec.skid == null:
		_make_skid(rec)
	var alpha := clampf(rec.vel.length() * 0.16 + absf(rec.ang) * 0.2, 0.15, 0.85)
	_rubber_step(rec, pts, rec.skid_alpha, alpha)
	rec.skid_alpha = alpha
	if _tick % 3 == 0:
		rec.skid.commit()


func _rubber_step(rec: CrashRecord, pts: PackedVector3Array, alpha_a: float, alpha_b: float) -> void:
	var width := 0.27 if rec.v.is_bus else 0.19
	for k in range(4):
		pts[k].y = _ground_y(rec, pts[k].x, pts[k].z) + 0.018
		if rec.wheel_last[k].y == 0.0 or alpha_a <= 0.0:
			rec.wheel_last[k].y = _ground_y(rec, rec.wheel_last[k].x, rec.wheel_last[k].z) + 0.018
		rec.skid.add_segment(rec.wheel_last[k], pts[k], width, alpha_a, alpha_b)
	rec.wheel_last = pts


func _paint_slide(rec: CrashRecord, from: Vector3, from_yaw: float, to: Vector3, to_yaw: float) -> void:
	## Skid marks for a slide that already happened.
	if rec.skid == null:
		_make_skid(rec)
	rec.wheel_last = _wheel_points(rec.v, _flat(from), from_yaw)
	var steps := maxi(6, int(from.distance_to(to) / 0.5))
	var prev := 0.0
	for i in range(1, steps + 1):
		var t := float(i) / float(steps)
		var a := minf(t * 2.5, 1.0) * 0.8
		_rubber_step(rec, _wheel_points(rec.v, _flat(from.lerp(to, t)), lerp_angle(from_yaw, to_yaw, t * t)), prev, a)
		prev = a
	rec.skid.commit()


# --- MVC scenes -------------------------------------------------------------------------------------------------

func _site_active(site: int) -> bool:
	for rec in records:
		if rec.site == site:
			return true
	return false


func _clear_site(site: int) -> void:
	for rec in records.duplicate():
		if rec.site == site:
			_end_crash(rec)


func _model_list(model: String) -> Array:
	return [V10 + model + ".glb", "res://assets_v4/car_tesla_y.glb", "res://assets_v4/car_green_subaru.glb"]


func _stage_scene(site: int) -> Dictionary:
	var s: Dictionary = MVC_SITES[site]
	var a := traffic.create_wreck(_model_list(s["a"]))
	var b := traffic.create_wreck(_model_list(s["b"]))
	if a == null or b == null:
		return {}
	# Give staged MVC wrecks rich contrasting PNW metallic clearcoat paints + opaque dark privacy glass!
	_style_wreck_materials(a.body, Color(0.05, 0.16, 0.09))   # Deep PNW Forest Green SUV
	_style_wreck_materials(b.body, Color(0.11, 0.21, 0.35))   # Metallic Slate Blue Sedan
	var p2: Vector2 = s["pos"]
	var center := Vector3(p2.x, world_data.sample_height(p2.x, p2.y), p2.y)
	# Nobody drives through a scene that is being staged.
	for v in traffic.vehicles:
		if not v.crashed and _flat(v.body.position - center).length() < 13.0:
			traffic.recover_vehicle(v, center)

	var ra := _begin_crash(a)
	var rb := _begin_crash(b)
	for rec: CrashRecord in [ra, rb]:
		rec.site = site
		rec.vel = Vector3.ZERO
	var fwd_a := Basis(Vector3.UP, float(s["yaw_a"])) * Vector3.FORWARD
	var fwd_b := Basis(Vector3.UP, float(s["yaw_b"])) * Vector3.FORWARD
	ra.yaw = float(s["yaw_a"]) + float(s["rest_a"])
	rb.yaw = float(s["yaw_b"]) + float(s["rest_b"])
	var pos_b := center + fwd_a * 1.2
	var basis_a := Basis(Vector3.UP, ra.yaw)
	var basis_b := Basis(Vector3.UP, rb.yaw)
	var hit: Vector2 = s["hit_b"]
	# T-bones: hit whichever side actually faces the bullet vehicle.
	if absf(hit.x) >= 1.0 and (basis_b * Vector3(hit.x, 0.0, 0.0)).dot(fwd_a) > 0.0:
		hit.x = -hit.x
	var contact := pos_b + basis_b * Vector3(hit.x * b.half_wid, 0.0, hit.y * b.half_len)
	var pos_a := contact - basis_a * Vector3(0.0, 0.0, -(a.half_len - 0.34))
	_rest_pose(ra, pos_a)
	_rest_pose(rb, pos_b)

	var push := float(s["push"])
	_paint_slide(ra, pos_a - fwd_a * (push + 9.0), float(s["yaw_a"]), pos_a, ra.yaw)
	_paint_slide(rb, pos_b - fwd_a * push - fwd_b * 2.5, float(s["yaw_b"]), pos_b, rb.yaw)

	var ground := _ground_y(rb, contact.x, contact.z)
	var at := Vector3(contact.x, ground + 0.72, contact.z)
	_queue_dent(ra, at, -(basis_a * Vector3.FORWARD), 0.72, 0.6)
	_queue_dent(rb, at, basis_a * Vector3.FORWARD, 0.66, 0.6)
	_spawn_debris(rb, at, fwd_a * 2.0, 0.85, ground, true)
	_spawn_debris(rb, at - fwd_a * push, fwd_a * 1.5, 0.45, ground, true)
	var info := {"pos": Vector3(center.x, ground, center.z), "address": s["address"], "desc": s["desc"], "index": site}
	mvc_scene_spawned.emit(info)
	return info


func _rest_pose(rec: CrashRecord, pos: Vector3) -> void:
	var wb := rec.v.half_len * 0.62
	var f := Basis(Vector3.UP, rec.yaw) * Vector3.FORWARD
	var hf := _ground_y(rec, pos.x + f.x * wb, pos.z + f.z * wb)
	var hr := _ground_y(rec, pos.x - f.x * wb, pos.z - f.z * wb)
	rec.v.body.transform = Transform3D(Basis.from_euler(Vector3(atan2(hf - hr, 2.0 * wb), rec.yaw, 0.0)), Vector3(pos.x, (hf + hr) * 0.5, pos.z))
	rec.asleep = true


# --- Lights & VFX -----------------------------------------------------------------------------------------------

func _process(delta: float) -> void:
	if traffic == null:
		return
	var hazard := fposmod(_clock, 0.70) < 0.36
	for rec in records:
		_update_lights(rec, hazard)
	_update_audio()


func _update_lights(rec: CrashRecord, hazard: bool) -> void:
	var v := rec.v
	if v.tail_mesh == null or traffic._amber_mats.size() < 2:
		return
	var amber := traffic._amber_mats[1 if hazard else 0]
	v.turn_l_mesh.material_override = amber
	v.turn_r_mesh.material_override = amber
	v.tail_mesh.material_override = traffic._tail_mats[1]
	# Loose wiring: irregular bursts, mostly dark once the front end is badly hit.
	var t := _clock + rec.phase * 10.0
	var noise := sin(t * 31.0) * sin(t * 17.3) + 0.5 * sin(t * 4.1)
	var lit := noise > clampf(rec.front_damage, 0.0, 0.8) - 0.25
	v.head_mesh.material_override = traffic._head_mats[1 if lit else 0]
	if rec.head_glow != null:
		rec.head_glow.emission_energy_multiplier = rec.head_glow_energy if lit else 0.0


func _build_shared_resources() -> void:
	_skid_mat = StandardMaterial3D.new()
	_skid_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_skid_mat.vertex_color_use_as_albedo = true
	_skid_mat.albedo_color = Color(0.018, 0.018, 0.020, 0.92)
	_skid_mat.roughness = 0.78
	_skid_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_skid_mat.render_priority = 1

	var glass := StandardMaterial3D.new()
	glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glass.albedo_color = Color(0.72, 0.88, 0.86, 0.55)
	glass.roughness = 0.04
	glass.metallic_specular = 0.9
	_glass_mesh = BoxMesh.new()
	_glass_mesh.size = Vector3(0.020, 0.012, 0.017)
	_glass_mesh.material = glass
	var trim := StandardMaterial3D.new()
	trim.albedo_color = Color(0.05, 0.05, 0.055)
	trim.roughness = 0.6
	_trim_mesh = PrismMesh.new()
	_trim_mesh.size = Vector3(0.17, 0.02, 0.10)
	_trim_mesh.material = trim

	var spark := StandardMaterial3D.new()
	spark.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	spark.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	spark.albedo_color = Color(0.86, 0.96, 0.96, 0.85)
	spark.roughness = 0.05
	_spark_mesh = QuadMesh.new()
	_spark_mesh.size = Vector2(0.022, 0.022)
	_spark_mesh.material = spark

	var fade := Gradient.new()
	fade.set_color(0, Color(1, 1, 1, 1))
	fade.set_color(1, Color(1, 1, 1, 0))
	fade.add_point(0.45, Color(1, 1, 1, 0.55))
	var tex := GradientTexture2D.new()
	tex.gradient = fade
	tex.width = 64
	tex.height = 64
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(0.5, 0.0)
	var puff := StandardMaterial3D.new()
	puff.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	puff.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	puff.vertex_color_use_as_albedo = true
	puff.albedo_texture = tex
	puff.roughness = 1.0
	puff.metallic_specular = 0.0
	puff.proximity_fade_enabled = true
	puff.proximity_fade_distance = 0.5
	_puff_mesh = QuadMesh.new()
	_puff_mesh.size = Vector2.ONE
	_puff_mesh.material = puff


func _plume(amount: int, life: float, tint: Color, size: Vector2, speed: Vector2) -> CPUParticles3D:
	var e := CPUParticles3D.new()
	e.mesh = _puff_mesh
	e.amount = amount
	e.lifetime = life
	e.local_coords = false
	e.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	e.emission_box_extents = Vector3(0.45, 0.05, 0.25)
	e.direction = Vector3.UP
	e.spread = 16.0
	e.gravity = Vector3(0.35, 0.5, 0.12)
	e.initial_velocity_min = speed.x
	e.initial_velocity_max = speed.y
	e.angle_min = -180.0
	e.angle_max = 180.0
	e.scale_amount_min = size.x
	e.scale_amount_max = size.y
	var grow := Curve.new()
	grow.add_point(Vector2(0.0, 0.25))
	grow.add_point(Vector2(1.0, 1.0))
	e.scale_amount_curve = grow
	var ramp := Gradient.new()
	ramp.set_color(0, Color(tint, 0.0))
	ramp.set_color(1, Color(tint, 0.0))
	ramp.add_point(0.12, tint)
	ramp.add_point(0.55, Color(tint, tint.a * 0.5))
	e.color_ramp = ramp
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	e.visibility_range_end = 260.0
	return e


func _style_wreck_materials(node: Node, paint_col: Color) -> void:
	## Gives staged MVC wrecks distinct rich PNW metallic clearcoat paints + solid glossy privacy glass!
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh:
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D:
					var sm := mat as StandardMaterial3D
					var nm := sm.resource_name.to_lower()
					if "glass" in nm or "window" in nm:
						var gdup := sm.duplicate() as StandardMaterial3D
						gdup.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
						gdup.cull_mode = BaseMaterial3D.CULL_BACK
						gdup.albedo_color = Color(0.025, 0.036, 0.050, 1.0)
						gdup.metallic = 0.22
						gdup.roughness = 0.045
						gdup.metallic_specular = 1.0
						gdup.clearcoat_enabled = true
						gdup.clearcoat = 1.0
						gdup.clearcoat_roughness = 0.02
						mi.set_surface_override_material(s, gdup)
					elif "body" in nm or "paint" in nm or "hood" in nm or "door" in nm:
						var pdup := sm.duplicate() as StandardMaterial3D
						pdup.albedo_color = paint_col
						pdup.metallic = 0.46
						pdup.roughness = 0.18
						pdup.clearcoat_enabled = true
						pdup.clearcoat = 1.0
						pdup.clearcoat_roughness = 0.05
						mi.set_surface_override_material(s, pdup)
	for c in node.get_children():
		_style_wreck_materials(c, paint_col)


func _start_plume(rec: CrashRecord) -> void:
	var v := rec.v
	if v.is_cyclist:
		return
	var at := Vector3(0.0, minf(v.height * 0.55, 1.15), -v.half_len * 0.74)
	rec.steam = _plume(78, 2.6, Color(0.95, 0.97, 0.99, 0.68), Vector2(0.85, 2.15), Vector2(1.6, 3.4))
	rec.steam.name = "RadiatorSteam"
	rec.steam.position = at
	v.body.add_child(rec.steam)
	rec.smoke = _plume(36, 4.0, Color(0.08, 0.08, 0.09, 0.58), Vector2(1.0, 2.8), Vector2(0.9, 1.9))
	rec.smoke.name = "HoodSmoke"
	rec.smoke.position = at + Vector3(0.18, 0.05, 0.3)
	v.body.add_child(rec.smoke)


func _spawn_debris(rec: CrashRecord, at: Vector3, fling: Vector3, severity: float, ground: float, settled: bool) -> void:
	if rec.debris.size() >= 4:
		return
	var f := DebrisField.new()
	add_child(f)
	f.build(at, fling.limit_length(6.0) * 0.45, int(lerpf(30.0, 95.0, severity)), int(lerpf(4.0, 16.0, severity)), ground, _glass_mesh, _trim_mesh, _rng)
	if settled:
		for _i in range(120):
			if not f.step(1.0 / 30.0):
				break
	rec.debris.append(f)


func _burst(at: Vector3, fling: Vector3, severity: float) -> void:
	## Glittering glass spray plus a puff of dust & airbag powder. Both free themselves.
	var g := CPUParticles3D.new()
	g.mesh = _spark_mesh
	g.amount = int(lerpf(40.0, 130.0, severity))
	g.lifetime = 0.9
	g.gravity = Vector3(0.0, -9.8, 0.0)
	g.direction = (fling * 0.2 + Vector3.UP).normalized()
	g.spread = 70.0
	g.initial_velocity_min = 1.5
	g.initial_velocity_max = lerpf(4.0, 9.0, severity)
	g.scale_amount_min = 0.6
	g.scale_amount_max = 2.0
	var d := _plume(14, 1.3, Color(0.62, 0.60, 0.57, 0.30), Vector2(0.6, 1.8), Vector2(0.6, 2.2))
	d.spread = 80.0
	for e: CPUParticles3D in [g, d]:
		e.one_shot = true
		e.explosiveness = 0.95
		e.emitting = false
		add_child(e)
		e.global_position = at
		e.finished.connect(e.queue_free)
		e.restart()


# --- Audio ------------------------------------------------------------------------------------------------------

func _build_voices() -> void:
	if not _voices.is_empty():
		return
	for i in range(7):
		var gen := AudioStreamGenerator.new()
		gen.mix_rate = SAMPLE_RATE
		gen.buffer_length = 2.0 if i < 6 else 0.25
		var pl := AudioStreamPlayer3D.new()
		pl.stream = gen
		pl.unit_size = 14.0 if i < 6 else 4.0
		pl.max_distance = 260.0 if i < 6 else 45.0
		add_child(pl)
		if i < 6:
			pl.name = "CrashVoice_%d" % i
			_voices.append(pl)
			_voice_until.append(0.0)
		else:
			pl.name = "SteamHiss"
			pl.volume_db = -7.0
			_hiss = pl


func _wait_for_sounds() -> void:
	if _sound_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_sound_task)
		_sound_task = -1


func _play(sound: String, at: Vector3, volume_db: float, pitch: float, seconds: float = 10.0) -> void:
	if not is_inside_tree() or _voices.is_empty():
		return
	_wait_for_sounds()
	# The voice that finishes first, so a new crash never cuts off the newest one.
	var k := 0
	for i in range(_voices.size()):
		if _voice_until[i] < _voice_until[k]:
			k = i
	var pl := _voices[k]
	pl.stop()
	pl.global_position = at
	pl.volume_db = volume_db
	pl.pitch_scale = pitch
	pl.play()
	var pb := pl.get_stream_playback() as AudioStreamGeneratorPlayback
	var buf: PackedVector2Array = _sounds[sound]
	var n := mini(buf.size(), int(seconds * SAMPLE_RATE))
	if pb == null:
		return
	buf = buf.slice(0, mini(n, pb.get_frames_available()))
	var tail := mini(2600, buf.size())
	for i in range(tail):
		buf[buf.size() - 1 - i] *= float(i) / float(tail)
	pb.push_buffer(buf)
	_voice_until[k] = _clock + float(buf.size()) / float(SAMPLE_RATE) / pitch + 0.1


func _update_audio() -> void:
	for i in range(_voices.size()):
		if _voices[i].playing and _clock > _voice_until[i]:
			_voices[i].stop()
	if _hiss == null or _sound_task >= 0 and not WorkerThreadPool.is_task_completed(_sound_task):
		return
	var viewer := _viewer_position()
	var near: CrashRecord = null
	var best := 45.0
	for rec in records:
		if rec.steam != null and rec.steam.global_position.distance_to(viewer) < best:
			best = rec.steam.global_position.distance_to(viewer)
			near = rec
	if near == null:
		if _hiss.playing:
			_hiss.stop()
		return
	_wait_for_sounds()
	_hiss.global_position = near.steam.global_position
	if not _hiss.playing:
		_hiss.play()
	var pb := _hiss.get_stream_playback() as AudioStreamGeneratorPlayback
	if pb == null:
		return
	var loop: PackedVector2Array = _sounds["hiss"]
	var room := pb.get_frames_available()
	while room > 0:
		var n := mini(room, loop.size() - _hiss_pos)
		pb.push_buffer(loop.slice(_hiss_pos, _hiss_pos + n))
		_hiss_pos = (_hiss_pos + n) % loop.size()
		room -= n


func _bake_sounds() -> void:
	## Worker thread. Filtered noise bursts for tearing sheet metal, inharmonic decaying partials for panels & glass.
	var rng := RandomNumberGenerator.new()
	rng.seed = 2026
	var out := {}
	var panels: Array = []
	for i in range(14):
		panels.append([rng.randf_range(170.0, 1500.0), rng.randf_range(5.0, 18.0), rng.randf_range(0.05, 0.20), absf(rng.randfn(0.0, 0.14))])
	var tears: Array = [[0.0, 0.03, 1.3, 0.55], [0.012, 0.10, 1.0, 0.25]]
	for i in range(22):
		tears.append([rng.randf_range(0.02, 0.62), rng.randf_range(0.006, 0.05), rng.randf_range(0.2, 0.8), rng.randf_range(0.15, 0.7)])
	out["crash"] = _render(rng, 1.7, tears, panels + [[48.0, 7.0, 1.2, 0.0], [83.0, 9.0, 0.8, 0.01]])
	out["crunch"] = _render(rng, 0.8, tears.slice(0, 10), panels.slice(0, 7) + [[66.0, 11.0, 0.9, 0.0]])
	var rings: Array = []
	for i in range(40):
		rings.append([rng.randf_range(2300.0, 8200.0), rng.randf_range(14.0, 45.0), rng.randf_range(0.04, 0.17), 0.03 + absf(rng.randfn(0.0, 0.36))])
	out["glass"] = _render(rng, 1.5, [[0.02, 0.02, 0.9, 1.0], [0.04, 0.09, 0.45, 0.9]], rings)
	out["screech"] = _render_screech(rng, 1.9)
	# Seamless hiss: cross-fade the end into the start
	var n := int(1.2 * SAMPLE_RATE)
	var fade := 2000
	var raw := PackedFloat32Array()
	var low := 0.0
	for i in range(n + fade):
		var w := rng.randf_range(-1.0, 1.0)
		low += (w - low) * 0.35
		raw.append((w - low) * 0.32)
	var hiss := PackedVector2Array()
	for i in range(n):
		var s := raw[i]
		if i < fade:
			var k := float(i) / float(fade)
			s = raw[i] * sqrt(k) + raw[n + i] * sqrt(1.0 - k)
		hiss.append(Vector2(s, s))
	out["hiss"] = hiss
	_sounds = out


func _render(rng: RandomNumberGenerator, length: float, bursts: Array, tones: Array) -> PackedVector2Array:
	## bursts: [start s, decay s, gain, brightness 0..1]; tones: [hz, decay per s, gain, start s]
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	for b: Array in bursts:
		var i0 := int(float(b[0]) * SAMPLE_RATE)
		var decay := exp(-1.0 / (float(b[1]) * SAMPLE_RATE))
		var env := float(b[2])
		var low := 0.0
		for i in range(i0, mini(n, i0 + int(float(b[1]) * SAMPLE_RATE * 5.0))):
			low += (rng.randf_range(-1.0, 1.0) - low) * float(b[3])
			mix[i] += low * env
			env *= decay
	for t: Array in tones:
		var i0 := int(float(t[3]) * SAMPLE_RATE)
		var w := TAU * float(t[0]) / SAMPLE_RATE
		var decay := exp(-float(t[1]) / SAMPLE_RATE)
		var env := float(t[2])
		for i in range(i0, mini(n, i0 + int(5.0 / float(t[1]) * SAMPLE_RATE))):
			mix[i] += sin(w * float(i - i0)) * env
			env *= decay
	return _normalized(mix)


func _render_screech(rng: RandomNumberGenerator, length: float) -> PackedVector2Array:
	## Stick-slip tire squeal: a wandering 600-900 Hz buzz with harmonics over a bed of rubber noise.
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	var phase := 0.0
	var wander := 0.0
	var low := 0.0
	for i in range(n):
		var t := float(i) / float(SAMPLE_RATE)
		wander += (rng.randf_range(-1.0, 1.0) - wander) * 0.004
		phase += TAU * (880.0 - 170.0 * t + wander * 900.0) / SAMPLE_RATE
		low += (rng.randf_range(-1.0, 1.0) - low) * 0.3
		var env := minf(t / 0.05, 1.0) * (1.0 - 0.45 * t / length)
		mix[i] = (sin(phase) * 0.45 + sin(phase * 2.02) * 0.22 + sin(phase * 3.01) * 0.12 + low * 0.55) * env
	return _normalized(mix)


func _normalized(mix: PackedFloat32Array) -> PackedVector2Array:
	var peak := 0.01
	for s in mix:
		peak = maxf(peak, absf(s))
	var out := PackedVector2Array()
	out.resize(mix.size())
	for i in range(mix.size()):
		var s := mix[i] / peak * 0.85
		out[i] = Vector2(s, s)
	return out
