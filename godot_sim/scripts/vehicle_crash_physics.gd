class_name VehicleCrashPhysics
extends Node3D
## V10 VEHICLE CRASH PHYSICS & MVC EXTRICATION SCENES
##   - Planar rigid-body impulse solver (mass, yaw inertia, restitution, friction) for Engine 9 vs AI, AI vs AI & AI vs wall.
##   - A struck vehicle leaves its TrafficManager lane and slides on locked tires along the road surface until it stops.
##   - Crumple: the vehicle's meshes are copied, subdivided near the hit, pushed in, creased and re-normalled on a worker
##     thread. Source meshes are shared by the whole fleet and are never written to.
##   - Shards, steam/smoke, skid ribbons, hazards and synthesized crash audio.
##   - spawn_mvc_scene() stages a two-car wreck at one of six FMA 09 intersections.
##   - V11 vehicle into building: a sliding wreck or Engine 9 hitting a layer 2 wall breaks the facade open (rubble, gypsum
##     dust, a jagged breach) and calls punch_vehicle_breach() on the destructible manager when one is set.
##     spawn_car_into_building_scene() stages one.
##   - V12 extrication: each staged scene has one jammed front door with a patient behind it. apply_hydraulic_spread() pries
##     it over ~3.2 s; the door is cut out of the wreck's own sheet metal, bends open, then flies off and lands on the road.

## info: {pos, address, severity 0..1, closing_mps, delta_v_mps, engine9, vehicle, body}
signal crash_occurred(info: Dictionary)
signal mvc_scene_spawned(info: Dictionary)
## info: {pos, normal, speed_mps, severity 0..1, engine9, breached, address}. pos is on the wall face, normal points out of
## the building. breached = the destructible manager opened a real hole; otherwise the breach is only drawn on the wall.
signal building_impact_occurred(info: Dictionary)
## A jammed door came off its hinges. world_pos is the middle of the door opening.
signal door_extricated(world_pos: Vector3, address: String)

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

const BUILDING_LAYER := 2
const MAX_WALL_NORMAL_Y := 0.55        # flatter than this is ground or roof, not a wall
const WALL_BREACH_SPEED := 4.0         # m/s into the wall, for a sliding wreck
const E9_PROBE_SPEED := 5.0
const E9_BREACH_SPEED := 5.5
const E9_BREACH_COOLDOWN := 1.5
const WRECK_BREACH_COOLDOWN := 0.6
const MAX_SCARS := 10
const MAX_CUSTOM_SCENES := 3
const SNAP_RADIUS := 22.0
const PUNCH := &"punch_vehicle_breach"
const BLDG_SITE := 100                 # CrashRecord.site of the first building scene; MVC scenes use 0..5

const EXTRICATION_TIME := 3.2          # seconds of active spreading
const DOOR_SWING := 0.38               # radians the door is bent open before it lets go
const SPARK_COUNT := 72
## Front door per model, body space. box: front edge (z), rear edge (z), bottom, top. cabin: where the A-pillar meets the
## roof (z), pillar height at the door's front edge, window sill height, roof half width as a fraction of the body's.
const DOORS := {
	"v10_veh_toyota_prius": {"box": Vector4(-0.88, 0.02, 0.34, 1.35), "cabin": Vector4(-0.45, 1.10, 0.92, 0.70)},
	"v10_veh_subaru_outback": {"box": Vector4(-0.94, -0.03, 0.42, 1.42), "cabin": Vector4(-0.66, 1.18, 1.00, 0.70)},
	"v10_veh_rivian_suv": {"box": Vector4(-0.94, 0.03, 0.52, 1.74), "cabin": Vector4(-0.74, 1.48, 1.21, 0.78)},
	"v10_veh_delivery_van": {"box": Vector4(-1.76, -1.00, 0.84, 2.16), "cabin": Vector4(-1.72, 2.10, 1.32, 0.87)},
}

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
	{
		"pos": Vector2(-563.5, -160.2), "address": "SE Hawthorne Blvd & SE 34th Ave",
		"desc": "Westbound SUV T-boned a northbound sedan, front door crushed, driver pinned",
		"a": "rivian_suv", "b": "toyota_prius", "yaw_a": PI * 0.5, "yaw_b": 0.0,
		"rest_a": -0.14, "rest_b": 0.36, "hit_b": Vector2(1.0, -0.12), "push": 3.0,
	},
]

## Street facades from the Portland footprint data: wall = point on the wall face, normal = out of the building. Each face was
## checked against the building's footprint and has no tree, pole or hydrant within 3 m of the tire tracks. At 1713 the
## tracks do cross the front hedge & retaining wall.
## "near" lists neighbouring street numbers that have no footprint of their own; asking for one picks this site.
## The city's records still list Cesar E Chavez Blvd under its old name, SE 39th Ave.
const CAR_INTO_BLDG_SITES := [
	{
		"wall": Vector2(-223.60, -168.60), "normal": Vector2(0.0, 1.0), "address": "3729 SE Hawthorne Blvd",
		"near": ["3735 SE Hawthorne"], "model": "subaru_outback", "skew": 0.26,
		"desc": "Vehicle into storefront, front end through the wall, driver still in the car",
	},
	{
		"wall": Vector2(117.23, -645.45), "normal": Vector2(0.0, -1.0), "address": "4014 SE Belmont St",
		"near": ["4012 SE Belmont"], "model": "delivery_van", "skew": 0.20,
		"desc": "Delivery van into occupied building, check structural stability & gas",
	},
	{
		"wall": Vector2(-48.53, 68.40), "normal": Vector2(1.0, 0.0), "address": "1811 SE Cesar E Chavez Blvd",
		"near": ["1740 SE Cesar E Chavez", "1811 SE 39th"], "model": "rivian_suv", "skew": 0.30,
		"desc": "SUV left the roadway into a house, occupants inside",
	},
	{
		"wall": Vector2(-50.95, 6.31), "normal": Vector2(1.0, 0.0), "address": "1713 SE 39th Ave",
		"near": ["1713 SE Cesar E Chavez"], "model": "subaru_outback", "skew": 0.16,
		"desc": "Vehicle into the front of a house across from Station 9",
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
	var last_wall: float = -10.0
	var curb_line: float = INF        # staged building scenes: lane centre to curb, so the sidewalk is raised
	var lawn: bool = false            # a yard lies between the sidewalk and the building
	var door: TrappedDoor


## The jammed front door of a staged wreck, from first bite of the spreader to lying on the asphalt.
class TrappedDoor:
	var address: String = ""
	var side: float = 1.0             # +1 = the vehicle's right (+X)
	var lo: Vector3                   # opening, body space
	var hi: Vector3
	var hinge: Vector3
	var cabin: Vector4
	var half_wid: float
	var hull := PackedVector3Array()  # extreme points of the door mesh, for resting on the ground
	var progress: float = 0.0
	var opened: bool = false
	var job: DoorCutJob
	var task: int = -1
	var node: MeshInstance3D          # child of the wreck while hinged, of VehicleCrashPhysics once it is off
	var idle: float = 10.0            # seconds since the spreader last pushed
	var rattling: bool = false
	var rest: Transform3D
	var next_creak: float = 0.0
	# flight
	var flying: bool = false
	var center: Vector3               # middle of the door mesh, in its own space
	var pos: Vector3
	var basis: Basis
	var vel: Vector3
	var spin: Vector3
	var landed: bool = false
	var grounded: bool = false
	var air: float = 0.0

	func mouth() -> Vector3:
		return Vector3(hi.x if side > 0.0 else lo.x, (lo.y + hi.y) * 0.5, (lo.z + hi.z) * 0.5)


## What one building impact leaves on a facade. Lives as long as its wreck; Engine 9's own (rec = null) time out.
class WallScar:
	var rec: CrashRecord
	var node: Node3D
	var rubble: BrickDebrisField
	var unseen: float = 0.0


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


## Hot orange steel chips under the spreader tips. One fixed MultiMesh, hidden when nothing is flying.
class SparkPool:
	extends MultiMeshInstance3D
	var _pos := PackedVector3Array()
	var _vel := PackedVector3Array()
	var _life := PackedFloat32Array()
	var _floor: float = 0.0
	var _next: int = 0
	var _due: float = 0.0

	func build(count: int, chip: Mesh) -> void:
		multimesh = MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.mesh = chip
		multimesh.instance_count = count
		cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		top_level = true
		visible = false
		_pos.resize(count)
		_vel.resize(count)
		_life.resize(count)
		for i in range(count):
			_write(i)

	func spray(at: Vector3, out: Vector3, amount: float, floor_y: float, rng: RandomNumberGenerator) -> void:
		_floor = floor_y
		_due += amount
		while _due >= 1.0:
			_due -= 1.0
			_pos[_next] = at + Vector3(rng.randf_range(-0.02, 0.02), rng.randf_range(-0.07, 0.07), rng.randf_range(-0.02, 0.02))
			_vel[_next] = out * rng.randf_range(0.8, 4.2) + Vector3(rng.randfn(0.0, 1.1), rng.randf_range(-0.3, 2.6), rng.randfn(0.0, 1.1))
			_life[_next] = rng.randf_range(0.22, 0.62)
			_next = (_next + 1) % _life.size()
		custom_aabb = AABB(at - Vector3.ONE * 5.0, Vector3.ONE * 10.0)
		visible = true

	func step(dt: float) -> void:
		if not visible:
			return
		var live := false
		for i in range(_life.size()):
			if _life[i] <= 0.0:
				continue
			_life[i] -= dt
			_vel[i].y -= 9.81 * dt
			_pos[i] += _vel[i] * dt
			if _pos[i].y < _floor + 0.01:
				_pos[i].y = _floor + 0.01
				_vel[i] = Vector3(_vel[i].x * 0.6, absf(_vel[i].y) * 0.35, _vel[i].z * 0.6)
			live = live or _life[i] > 0.0
			_write(i)
		visible = live

	func _write(i: int) -> void:
		if _life[i] <= 0.0:
			multimesh.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * 0.0001), _pos[i]))
			return
		# Stretched along the direction of flight, thinning out as it cools.
		var d := _vel[i].normalized() if _vel[i].length_squared() > 0.01 else Vector3.FORWARD
		var b := Basis.looking_at(d, Vector3.RIGHT if absf(d.y) > 0.95 else Vector3.UP)
		var k := clampf(_life[i] * 4.0, 0.2, 1.0)
		multimesh.set_instance_transform(i, Transform3D(b * Basis.from_scale(Vector3(k, k, 0.5 + _vel[i].length() * 0.35)), _pos[i]))


## Brick, block, plasterboard, stud splinters & glass knocked out of a wall. Flies and settles like DebrisField.
class BrickDebrisField:
	extends DebrisField
	enum { BRICK, BLOCK, BOARD, STUD, GLASS }
	const HALF_T := [0.033, 0.06, 0.008, 0.02, 0.006]
	const TINTS := [Color(0.50, 0.20, 0.14), Color(0.52, 0.51, 0.48), Color(0.86, 0.84, 0.79), Color(0.66, 0.48, 0.30), Color(1, 1, 1)]
	var _kind := PackedInt32Array()
	var _slot := PackedInt32Array()
	var _shape := PackedVector3Array()

	## at = wall face at ground level, n = out of the building. settled = a pile that is already on the ground, kept clear
	## of the `clear_half` metres either side of the centre where the vehicle stands.
	func build_rubble(at: Vector3, n: Vector3, width: float, height: float, severity: float, speed: float, settled: bool,
			clear_half: float, meshes: Array[Mesh], rng: RandomNumberGenerator) -> void:
		var counts := [int(lerpf(26.0, 72.0, severity)), int(lerpf(6.0, 16.0, severity)), int(lerpf(10.0, 26.0, severity)),
			int(lerpf(5.0, 13.0, severity)), int(lerpf(18.0, 46.0, severity))]
		var side := Vector3.UP.cross(n)
		for k in range(counts.size()):
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.use_colors = true
			mm.mesh = meshes[k]
			mm.instance_count = counts[k]
			mm.custom_aabb = AABB(at - Vector3(14.0, 3.0, 14.0), Vector3(28.0, 9.0, 28.0))
			var mi := MultiMeshInstance3D.new()
			mi.multimesh = mm
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.visibility_range_end = 130.0
			add_child(mi)
			_mm.append(mm)
			for i in range(counts[k]):
				_kind.append(k)
				_slot.append(i)
				mm.set_instance_color(i, (TINTS[k] as Color).darkened(rng.randf_range(0.0, 0.35)))
				var size := rng.randf_range(0.6, 1.25)
				_size.append(size)
				_shape.append(Vector3(rng.randf_range(0.45, 1.0), rng.randf_range(0.8, 1.2), rng.randf_range(0.6, 1.0)) if k != GLASS else Vector3.ONE * 1.6)
				# DebrisField.step() rests a piece 0.008 * size above its floor.
				var lie: float = at.y + HALF_T[k] * size - 0.008 * size
				if settled:
					var along := rng.randfn(0.0, width * 0.42)
					var out := absf(rng.randfn(0.0, 0.75)) + 0.06
					if absf(along) < clear_half:
						along = (clear_half + rng.randf_range(0.0, 0.5)) * (1.0 if rng.randf() < 0.5 else -1.0)
					var heap := 0.30 * severity * exp(-out * 2.2) * exp(-absf(absf(along) - clear_half) * 1.6) * rng.randf()
					_floor.append(lie)
					_pos.append(Vector3(at.x, lie + 0.008 * size + heap, at.z) + side * along + n * out)
					_vel.append(Vector3.ZERO)
					var tilt := minf(heap * 4.0, 0.7)
					_rot.append(Vector3(rng.randf_range(-tilt, tilt), rng.randf() * TAU, rng.randf_range(-tilt, tilt)))
				else:
					_floor.append(lie)
					_pos.append(at + side * rng.randf_range(-0.5, 0.5) * width + n * rng.randf_range(0.05, 0.3) + Vector3.UP * rng.randf_range(0.25, maxf(0.5, height)))
					_vel.append(n * rng.randf_range(0.4, 1.2 + speed * 0.32) + side * rng.randfn(0.0, 1.3) + Vector3.UP * rng.randf_range(0.2, 1.4 + speed * 0.16))
					_rot.append(Vector3(rng.randf() * TAU, rng.randf() * TAU, rng.randf() * TAU))
		_left = 0 if settled else _pos.size()
		_write()

	func _write() -> void:
		for i in range(_pos.size()):
			_mm[_kind[i]].set_instance_transform(_slot[i], Transform3D(Basis.from_euler(_rot[i]) * Basis.from_scale(_shape[i] * _size[i]), _pos[i]))


## Flat-shaded, vertex-coloured triangles.
class Soup:
	var _v := PackedVector3Array()
	var _n := PackedVector3Array()
	var _c := PackedColorArray()

	func quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3, out: Vector3, col: Color) -> void:
		var n := (c - a).cross(b - a)
		if n.length_squared() < 1e-12:
			return
		if n.dot(out) < 0.0:
			var swap := b
			b = d
			d = swap
			n = -n
		n = n.normalized()
		for p: Vector3 in [a, b, c, a, c, d]:
			_v.append(p)
			_n.append(n)
			_c.append(col)

	func box(xf: Transform3D, size: Vector3, col: Color) -> void:
		for axis in range(3):
			for s: float in [-1.0, 1.0]:
				var o := Vector3.ZERO
				var u := Vector3.ZERO
				var w := Vector3.ZERO
				o[axis] = s * size[axis] * 0.5
				u[(axis + 1) % 3] = size[(axis + 1) % 3] * 0.5
				w[(axis + 2) % 3] = size[(axis + 2) % 3] * 0.5
				quad(xf * (o - u - w), xf * (o + u - w), xf * (o + u + w), xf * (o - u + w), xf.basis * o, col)

	func mesh() -> ArrayMesh:
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = _v
		arr[Mesh.ARRAY_NORMAL] = _n
		arr[Mesh.ARRAY_COLOR] = _c
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return am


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


## Cuts the door out of a wreck's (already crumpled) sheet metal along the door gaps and lines the hole. Worker thread,
## array work only. Side effects stay in `arrays`, `changed` & `door`.
class DoorCutJob:
	extends RefCounted
	const SKIP := ["Tire", "Wheel", "Caliper", "Interior", "Seat", "Headlight", "RoofRack"]
	const MAX_EDGE := 0.17
	const SKIN := 0.055                    # door thickness
	const INNER := Color(0.10, 0.10, 0.11)
	var arrays: Array = []                 # [part][surface] -> surface arrays
	var names: Array[PackedStringArray] = []
	var xforms: Array[Transform3D] = []
	var colors: Array = []                 # [part][surface] -> Color
	var changed := PackedByteArray()
	var side: float = 1.0
	var lo: Vector3
	var hi: Vector3
	var hinge: Vector3
	var cabin: Vector4                     # see DOORS
	var half_wid: float
	var door: Array = []                   # finished surface arrays, origin on the hinge line
	var center: Vector3
	var hull := PackedVector3Array()
	# door shell under construction, body space
	var _v := PackedVector3Array()
	var _n := PackedVector3Array()
	var _c := PackedColorArray()
	var _i := PackedInt32Array()
	var _rim: Array = []                   # [a, b, outward] edges that lie on a cut

	func run() -> void:
		for p in range(arrays.size()):
			for s in range((arrays[p] as Array).size()):
				var skip := false
				for prefix: String in SKIP:
					skip = skip or names[p][s].begins_with(prefix)
				if skip:
					continue
				var out := _cut(arrays[p][s], xforms[p], colors[p][s])
				if not out.is_empty():
					arrays[p][s] = out
					changed[p] = 1
		_line_opening()
		_finish_door()

	func _cut(src: Array, xf: Transform3D, col: Color) -> Array:
		var verts: PackedVector3Array = (src[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
		var body_v: PackedVector3Array = xf * verts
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
		var idx := PackedInt32Array()
		if src[Mesh.ARRAY_INDEX] != null:
			idx = src[Mesh.ARRAY_INDEX]
		else:
			for i in range(verts.size()):
				idx.append(i)
		# A point is inside when axis value * sign <= limit for all five planes. The outer side is open.
		var planes := [[0, -side, -minf(absf(lo.x), absf(hi.x))], [2, -1.0, -lo.z], [2, 1.0, hi.z], [1, -1.0, -lo.y], [1, 1.0, hi.y]]
		var kept := PackedInt32Array()
		var cut := false
		for t in range(0, idx.size(), 3):
			var poly: Array = [idx[t], idx[t + 1], idx[t + 2]]
			var miss := false
			for pl: Array in planes:
				var beyond := 0
				for i: int in poly:
					beyond += int(body_v[i][pl[0]] * pl[1] > pl[2])
				miss = miss or beyond == 3
			if miss:
				kept.append_array(poly)
				continue
			# Slice plane by plane. Everything outside stays on the car.
			for pl: Array in planes:
				var inside: Array = []
				var outside: Array = []
				for k in range(poly.size()):
					var a: int = poly[k]
					var b: int = poly[(k + 1) % poly.size()]
					var da: float = body_v[a][pl[0]] * pl[1] - pl[2]
					var db: float = body_v[b][pl[0]] * pl[1] - pl[2]
					if da <= 0.0:
						inside.append(a)
					else:
						outside.append(a)
					if (da <= 0.0) == (db <= 0.0):
						continue
					var f := da / (da - db)
					var m := verts.size()
					verts.append(verts[a].lerp(verts[b], f))
					body_v.append(body_v[a].lerp(body_v[b], f))
					norms.append(norms[a].lerp(norms[b], f).normalized())
					if not uvs.is_empty():
						uvs.append(uvs[a].lerp(uvs[b], f))
					if not cols.is_empty():
						cols.append(cols[a].lerp(cols[b], f))
					if not tans.is_empty():
						for q in range(3):
							tans.append(lerpf(tans[a * 4 + q], tans[b * 4 + q], f))
						tans.append(tans[a * 4 + 3])
					inside.append(m)
					outside.append(m)
				for k in range(1, outside.size() - 1):
					kept.append_array([outside[0], outside[k], outside[k + 1]])
				poly = inside
				if poly.size() < 3:
					break
			if poly.size() < 3:
				continue
			cut = true
			var base := _v.size()
			for i: int in poly:
				_v.append(body_v[i])
				_n.append((xf.basis * norms[i]).normalized())
				_c.append(col)
			for k in range(1, poly.size() - 1):
				_i.append_array([base, base + k, base + k + 1])
			for k in range(poly.size()):
				var a := body_v[poly[k]]
				var b := body_v[poly[(k + 1) % poly.size()]]
				for pl: Array in planes.slice(1):
					if absf(a[pl[0]] * pl[1] - pl[2]) < 0.0005 and absf(b[pl[0]] * pl[1] - pl[2]) < 0.0005:
						var out := Vector3.ZERO
						out[pl[0]] = pl[1]
						_rim.append([a, b, out])
		if not cut:
			return []
		var res: Array = []
		res.resize(Mesh.ARRAY_MAX)
		res[Mesh.ARRAY_VERTEX] = verts
		res[Mesh.ARRAY_NORMAL] = norms
		if not uvs.is_empty():
			res[Mesh.ARRAY_TEX_UV] = uvs
		if not tans.is_empty():
			res[Mesh.ARRAY_TANGENT] = tans
		if not cols.is_empty():
			res[Mesh.ARRAY_COLOR] = cols
		res[Mesh.ARRAY_INDEX] = kept
		return res

	func _line_opening() -> void:
		## The cabin has no inner skin, so without this the hole would show the street through the far side. The box faces
		## inward and joins the dark interior surface, which costs no extra draw call. That material is double sided, so the box
		## has to stay inside the cabin: it follows the A-pillar & the leaning side glass and ends at the centreline, short of
		## the far side, which may be crushed in.
		for p in range(arrays.size()):
			for s in range((arrays[p] as Array).size()):
				if not names[p][s].begins_with("Interior"):
					continue
				var src: Array = (arrays[p][s] as Array).duplicate()
				var verts: PackedVector3Array = (src[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
				var norms: PackedVector3Array = (src[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
				var idx := PackedInt32Array()
				if src[Mesh.ARRAY_INDEX] != null:
					idx = (src[Mesh.ARRAY_INDEX] as PackedInt32Array).duplicate()
				else:
					for i in range(verts.size()):
						idx.append(i)
				var inv := xforms[p].affine_inverse()
				var near: Array[Vector3] = []
				for q: Vector2 in [Vector2(lo.z, lo.y), Vector2(lo.z, cabin.z), Vector2(lo.z, cabin.y), Vector2(cabin.x + 0.05, hi.y - 0.03),
						Vector2(hi.z, hi.y - 0.03), Vector2(hi.z, cabin.z), Vector2(hi.z, lo.y)]:
					var lean := clampf((q.y - cabin.z) / (hi.y - cabin.z), 0.0, 1.0)
					near.append(Vector3(side * (half_wid * lerpf(1.0, cabin.w, lean) - 0.07), q.y, q.x))
				var far_x := -side * half_wid * 0.06
				var mid := Vector3(near[0].x * 0.5, (lo.y + hi.y) * 0.5, (lo.z + hi.z) * 0.5)
				var box := Soup.new()
				for k in range(near.size()):
					var a := near[k]
					var b := near[(k + 1) % near.size()]
					var fa := Vector3(far_x, a.y, a.z)
					var fb := Vector3(far_x, b.y, b.z)
					box.quad(a, b, fb, fa, mid - (a + b) * 0.5, Color.WHITE)
					box.quad(Vector3(far_x, mid.y, mid.z), fa, fb, fb, Vector3(side, 0.0, 0.0), Color.WHITE)
				var base := verts.size()
				for i in range(box._v.size()):
					verts.append(inv * box._v[i])
					norms.append((inv.basis * box._n[i]).normalized())
					idx.append(base + i)
				src[Mesh.ARRAY_VERTEX] = verts
				src[Mesh.ARRAY_NORMAL] = norms
				src[Mesh.ARRAY_INDEX] = idx
				var extra := box._v.size()
				if src[Mesh.ARRAY_TEX_UV] != null:
					var uvs := (src[Mesh.ARRAY_TEX_UV] as PackedVector2Array).duplicate()
					uvs.resize(base + extra)
					src[Mesh.ARRAY_TEX_UV] = uvs
				if src[Mesh.ARRAY_TANGENT] != null:
					var tans := (src[Mesh.ARRAY_TANGENT] as PackedFloat32Array).duplicate()
					for i in range(extra):
						tans.append_array([1.0, 0.0, 0.0, 1.0])
					src[Mesh.ARRAY_TANGENT] = tans
				if src[Mesh.ARRAY_COLOR] != null:
					var cols := (src[Mesh.ARRAY_COLOR] as PackedColorArray).duplicate()
					for i in range(extra):
						cols.append(Color.WHITE)
					src[Mesh.ARRAY_COLOR] = cols
				for m in range(Mesh.ARRAY_TEX_UV2, Mesh.ARRAY_INDEX):
					src[m] = null            # second UVs, custom & skin channels would no longer match in length
				arrays[p][s] = src
				changed[p] = 1
				return

	func _twist(p: Vector3) -> Vector3:
		## Buckled panel: bowed along its length, with a deep bite where the spreader tips went in at the latch.
		var u := clampf((p.z - lo.z) / (hi.z - lo.z), 0.0, 1.0)
		var h := (p.y - lo.y) / (hi.y - lo.y)
		var bite := exp(-pow((h - 0.46) / 0.16, 2.0)) * u * u
		var wave := sin(h * 8.0 + u * 5.0) * 0.022 + sin(u * 9.0 - h * 4.0) * 0.016
		return Vector3(p.x + side * (bite * 0.11 + wave * u - 0.05 * sin(u * PI)), p.y - bite * 0.02, p.z - bite * 0.06)

	func _finish_door() -> void:
		if _v.is_empty():
			return
		# Split long edges so the panel can bend. The test looks at edge ends only, so neighbours agree.
		for _pass in range(3):
			var mids := {}
			var out := PackedInt32Array()
			for t in range(0, _i.size(), 3):
				var c := [_i[t], _i[t + 1], _i[t + 2]]
				var m := [-1, -1, -1]
				for e in range(3):
					var a: int = c[e]
					var b: int = c[(e + 1) % 3]
					if _v[a].distance_squared_to(_v[b]) <= MAX_EDGE * MAX_EDGE:
						continue
					var key := mini(a, b) * 0x1000000 + maxi(a, b)
					if not mids.has(key):
						mids[key] = _v.size()
						_v.append((_v[a] + _v[b]) * 0.5)
						_n.append((_n[a] + _n[b]).normalized())
						_c.append(_c[a])
					m[e] = mids[key]
				if m == [-1, -1, -1]:
					out.append_array(c)
				else:
					CrumpleJob._emit_split(out, c, m)
			_i = out
		var flat := _v.duplicate()
		for i in range(_v.size()):
			_v[i] = _twist(_v[i])
		# Fresh normals, welded where both position and factory normal matched.
		var acc := {}
		var keys: Array[Vector4i] = []
		for i in range(_v.size()):
			var q := (flat[i] * 1000.0).round()
			var n := (_n[i] * 6.0).round()
			keys.append(Vector4i(int(q.x), int(q.y), int(q.z), int(n.x + 7.0) + int(n.y + 7.0) * 16 + int(n.z + 7.0) * 256))
		for t in range(0, _i.size(), 3):
			var fn := (_v[_i[t + 2]] - _v[_i[t]]).cross(_v[_i[t + 1]] - _v[_i[t]])
			for k in range(3):
				acc[keys[_i[t + k]]] = (acc.get(keys[_i[t + k]], Vector3.ZERO) as Vector3) + fn
		for i in range(_v.size()):
			var n: Vector3 = acc.get(keys[i], Vector3.ZERO)
			if n.length_squared() > 1e-14:
				_n[i] = n.normalized()
		# Inner panel: the same shell moved inward and turned around, then the rim that closes the gap.
		var count := _v.size()
		var tris := _i.size()
		var inward := Vector3(-side * SKIN, 0.0, 0.0)
		for i in range(count):
			_v.append(_v[i] + inward)
			_n.append(-_n[i])
			_c.append(INNER)
		for t in range(0, tris, 3):
			_i.append_array([_i[t] + count, _i[t + 2] + count, _i[t + 1] + count])
		var rim := Soup.new()
		for e: Array in _rim:
			var a := _twist(e[0])
			var b := _twist(e[1])
			rim.quad(a, b, b + inward, a + inward, e[2], INNER)
		var base := _v.size()
		_v.append_array(rim._v)
		_n.append_array(rim._n)
		_c.append_array(rim._c)
		for i in range(rim._v.size()):
			_i.append(base + i)
		var box := AABB(_v[0] - hinge, Vector3.ZERO)
		for i in range(_v.size()):
			_v[i] -= hinge
			box = box.expand(_v[i])
		center = box.get_center()
		for x in range(-1, 2):
			for y in range(-1, 2):
				for z in range(-1, 2):
					var dir := Vector3(x, y, z)
					var far := _v[0]
					for q in _v:
						if q.dot(dir) > far.dot(dir):
							far = q
					hull.append(far - center)
		door.resize(Mesh.ARRAY_MAX)
		door[Mesh.ARRAY_VERTEX] = _v
		door[Mesh.ARRAY_NORMAL] = _n
		door[Mesh.ARRAY_COLOR] = _c
		door[Mesh.ARRAY_INDEX] = _i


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
var _smoke_mesh: QuadMesh
var _sounds: Dictionary = {}
var _sound_task: int = -1
var _voices: Array[AudioStreamPlayer3D] = []
var _voice_until := PackedFloat64Array()
var _hiss: AudioStreamPlayer3D
var _hiss_pos: int = 0
var _door_mat: StandardMaterial3D
var _sparks: SparkPool

var _destructible_mgr: Node
var _scars: Array[WallScar] = []
var _custom_serial: int = 0
var _e9_wall_cool: float = 0.0
var _e9_last_vel: Vector3 = Vector3.ZERO
var _e9_last_pos: Vector3 = Vector3.INF
var _rubble_meshes: Array[Mesh] = []
var _frame_mat: StandardMaterial3D
var _void_mat: StandardMaterial3D
var _crack_tex: Array[ImageTexture] = []     # 0 = cracks with a dark core, 1 = cracks around an open hole


func setup(wd: WorldData, traffic_ref: TrafficManager, engine9_ref: Engine9Controller, dm: Node = null) -> void:
	if dm != null:
		set_destructible_manager(dm)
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
		_join_door_task(rec)


# --- Public API -------------------------------------------------------------------------------------------------

func set_destructible_manager(dm: Node) -> void:
	## Any node with punch_vehicle_breach(). Can be set, replaced or cleared (null) at any time.
	_destructible_mgr = dm


func report_engine9_impact(body: Object, point: Vector3, normal: Vector3, e9_velocity: Vector3) -> bool:
	## Called by Engine9Controller for each contact. normal points from Engine 9 into the vehicle. Returns true when
	## the momentum exchange was applied, false when this is an ordinary bump or an immovable obstacle.
	if traffic == null or engine9 == null:
		return false
	var v := traffic.find_vehicle(body)
	return v != null and _engine9_contact(v, point, normal, e9_velocity)


func spawn_mvc_scene(idx: int = -1) -> Dictionary:
	## Stage a two-vehicle wreck. idx 0..5 picks the intersection, -1 a random free one. If Engine 9 is standing on the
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


func spawn_car_into_building_scene(at_pos: Vector3 = Vector3.INF, address: String = "") -> Dictionary:
	## Stage a vehicle nose-first in a facade. Without at_pos: the curated site matching `address`, else a random free one.
	## With at_pos: the nearest outside wall within 22 m, or {} when there is none. Returns {pos, wall_pos, wall_normal,
	## address, vehicle, breached, desc, index}, or {} when no models are loaded.
	if traffic == null or world_data == null:
		return {}
	if at_pos.is_finite():
		var face := _find_building_face(at_pos)
		if face.is_empty():
			return {}
		var custom: Array[CrashRecord] = []
		for rec in records.duplicate():
			if rec.site < BLDG_SITE:
				continue
			if _flat(rec.v.body.global_position - (face["wall"] as Vector3)).length() < 9.0:
				_end_crash(rec)          # same wall: stage it afresh
			elif rec.site >= BLDG_SITE + CAR_INTO_BLDG_SITES.size():
				custom.append(rec)
		if custom.size() >= MAX_CUSTOM_SCENES:
			_end_crash(custom[0])
		_custom_serial += 1
		var wall: Vector3 = face["wall"]
		var label := address if not address.is_empty() else world_data.find_nearest_street(wall.x, wall.z)
		var models := ["subaru_outback", "rivian_suv", "delivery_van"]
		return _stage_building_scene(BLDG_SITE + CAR_INTO_BLDG_SITES.size() + _custom_serial, wall, face["normal"], label,
			"Vehicle into building, possible entrapment & structural damage", models[_rng.randi_range(0, 2)], _rng.randf_range(0.14, 0.32))

	var n := CAR_INTO_BLDG_SITES.size()
	var wanted := _match_building_site(address)
	var pick := wanted if wanted >= 0 else _rng.randi_range(0, n - 1)
	for k in range(n):
		var c := (pick + k) % n
		var w2: Vector2 = CAR_INTO_BLDG_SITES[c]["wall"]
		var n2: Vector2 = CAR_INTO_BLDG_SITES[c]["normal"]
		var stand := w2 + n2 * 2.5
		var blocked := engine9 != null and stand.distance_to(Vector2(engine9.global_position.x, engine9.global_position.z)) < 9.0
		if not blocked and (c == wanted or not _site_active(BLDG_SITE + c)):
			pick = c
			break
	_clear_site(BLDG_SITE + pick)
	var s: Dictionary = CAR_INTO_BLDG_SITES[pick]
	var w: Vector2 = s["wall"]
	var nn: Vector2 = s["normal"]
	return _stage_building_scene(BLDG_SITE + pick, Vector3(w.x, 0.0, w.y), Vector3(nn.x, 0.0, nn.y),
		address if pick == wanted else str(s["address"]), s["desc"], s["model"], s["skew"])


func get_nearest_trapped_door(world_pos: Vector3, max_dist: float = 4.2) -> Dictionary:
	## Nearest jammed door of a staged wreck, or an already opened one when no jammed door is in range. Returns {found,
	## door_pos, vehicle_id, address, progress, opened}, plus normal (out of the car), aft (toward its tail) & ground_y.
	## vehicle_id is the instance id of the wreck's body. Distance is horizontal, so feet & eye positions both work.
	var rec := _door_record(world_pos, max_dist)
	if rec == null:
		return {"found": false, "door_pos": Vector3.ZERO, "vehicle_id": 0, "address": "", "progress": 0.0, "opened": false}
	return _door_info(rec)


func apply_hydraulic_spread(world_pos: Vector3, delta: float) -> Dictionary:
	## Call every frame while the spreader is working within reach of a jammed door. Returns {active, progress, completed,
	## door_pos, vehicle_id, address}. completed is true only on the call that takes the door off.
	var rec := _door_record(world_pos, 4.2)
	if rec == null or rec.door.opened:
		return {"active": false, "progress": 1.0 if rec != null else 0.0, "completed": false,
			"door_pos": Vector3.ZERO, "vehicle_id": 0, "address": ""}
	var d := rec.door
	d.progress = minf(d.progress + maxf(delta, 0.0) / EXTRICATION_TIME, 1.0)
	d.idle = 0.0
	if d.job == null:
		_start_door_cut(rec)
	var info := _door_info(rec)
	var at := rec.v.body.global_transform * Vector3(d.mouth().x, d.mouth().y, d.hi.z)
	_sparks.spray(at, info["normal"], delta * lerpf(70.0, 130.0, d.progress), info["ground_y"], _rng)
	if _clock >= d.next_creak:
		d.next_creak = _clock + _rng.randf_range(0.45, 0.75)
		_play("crunch", at, lerpf(-15.0, -8.0, d.progress), _rng.randf_range(0.45, 0.62), 0.4)
	if d.progress >= 1.0:
		_pop_door(rec)
	return {"active": true, "progress": d.progress, "completed": d.opened,
		"door_pos": info["door_pos"], "vehicle_id": info["vehicle_id"], "address": d.address}


func clear_mvc_scenes() -> void:
	## Remove every staged scene (MVC & car into building) with its breach. Live crashes stay.
	for rec in records.duplicate():
		if rec.site >= 0:
			_end_crash(rec)


func reset_all_crashes() -> void:
	## Repair every vehicle, clear every wreck, skid mark & plume, and put AI vehicles back on their routes.
	for rec in records.duplicate():
		_end_crash(rec)
	for scar in _scars.duplicate():
		_free_scar(scar)
	_e9_wall_cool = 0.0
	_e9_last_vel = Vector3.ZERO
	if engine9 != null:
		engine9.clear_impact_state()


func get_active_crash_count() -> int:
	return records.size()


func get_active_wreck_bounds() -> Array[Dictionary]:
	## Exposes world-space {pos, radius} bounds for all active MVC, Car-Into-Building, and live wrecks
	## so arriving Code-3 fleet units and AI crewmates never clip into crumpled fenders!
	var out: Array[Dictionary] = []
	for rec in records:
		if rec == null or rec.v == null or not is_instance_valid(rec.v.body):
			continue
		var body := rec.v.body
		var pos := body.global_position if body.is_inside_tree() else body.position
		var radius := sqrt(rec.v.half_len * rec.v.half_len + rec.v.half_wid * rec.v.half_wid) + 0.35
		out.append({
			"pos": pos,
			"radius": radius,
			"site": rec.site,
			"staged": rec.site >= 0,
			"half_len": rec.v.half_len,
			"half_wid": rec.v.half_wid,
			"yaw": rec.yaw,
		})
	return out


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
	_join_door_task(rec)
	if rec.door != null and rec.door.node != null:
		rec.door.node.queue_free()
	records.erase(rec)
	for n: Node in [rec.skid, rec.steam, rec.smoke]:
		if n != null:
			n.queue_free()
	for f in rec.debris:
		f.queue_free()
	for scar in _scars.duplicate():
		if scar.rec == rec:
			_free_scar(scar)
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
	if rec.door != null and rec.door.task >= 0:
		return                    # the door is being cut from these arrays; the next dent waits for it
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
		_rebuild_part(part)
	rec.job = null


func _rebuild_part(part: MeshPart) -> void:
	var am := ArrayMesh.new()
	for s in range(part.arrays.size()):
		var arr: Array = part.arrays[s]
		if arr[Mesh.ARRAY_INDEX] != null and (arr[Mesh.ARRAY_INDEX] as PackedInt32Array).is_empty():
			continue    # every pane of this glass surface is gone
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		am.surface_set_material(am.get_surface_count() - 1, part.mats[s])
	for s in range(part.node.get_surface_override_material_count()):
		part.node.set_surface_override_material(s, null)
	part.node.mesh = am


# --- Extrication ------------------------------------------------------------------------------------------------

func _arm_door(rec: CrashRecord, address: String, blocker: CrashRecord = null, wall: Vector3 = Vector3.ZERO, wall_n: Vector3 = Vector3.ZERO) -> void:
	## Jams the front door on whichever side the crew can reach: away from the other car, or from the wall.
	var v := rec.v
	var spec: Dictionary = DOORS.get(v.model_path.get_file().get_basename(), {
		"box": Vector4(-v.half_len * 0.38, 0.0, v.height * 0.27, v.height * 0.90),
		"cabin": Vector4(-v.half_len * 0.24, v.height * 0.74, v.height * 0.62, 0.70)})
	var box: Vector4 = spec["box"]
	var d := TrappedDoor.new()
	d.cabin = spec["cabin"]
	d.half_wid = v.half_wid
	d.address = address
	var best := -INF
	for side: float in [-1.0, 1.0]:
		var stand := v.body.transform * Vector3(side * (v.half_wid + 0.9), 0.0, (box.x + box.y) * 0.5)
		var room := 0.0
		if blocker != null:
			var q := blocker.v.body.transform.affine_inverse() * stand
			room = maxf(absf(q.x) - blocker.v.half_wid, absf(q.z) - blocker.v.half_len)
		elif wall_n != Vector3.ZERO:
			room = (stand - wall).dot(wall_n)
		if room > best:
			best = room
			d.side = side
	var inner := d.side * v.half_wid * (d.cabin.w - 0.03)
	var outer := d.side * v.half_wid
	d.lo = Vector3(minf(inner, outer), box.z, box.x)
	d.hi = Vector3(maxf(inner, outer), box.w, box.y)
	d.hinge = Vector3(d.side * (v.half_wid - 0.05), (box.z + box.w) * 0.5, box.x)
	rec.door = d


func _door_record(world_pos: Vector3, max_dist: float) -> CrashRecord:
	var best: CrashRecord = null
	var best_d := INF
	for rec in records:
		if rec.door == null:
			continue
		var off := rec.v.body.global_transform * rec.door.mouth() - world_pos
		var dist := _flat(off).length()
		if dist > max_dist or absf(off.y) > 3.5:
			continue
		if rec.door.opened:
			dist += 1000.0         # only when nothing is left to open
		if dist < best_d:
			best_d = dist
			best = rec
	return best


func _door_info(rec: CrashRecord) -> Dictionary:
	var d := rec.door
	var xf := d.rest if d.rattling else rec.v.body.global_transform
	var at := xf * d.mouth()
	var n := _flat(xf.basis.x * d.side).normalized()
	return {
		"found": true, "door_pos": at, "vehicle_id": rec.v.body.get_instance_id(), "address": d.address, "progress": d.progress,
		"opened": d.opened, "normal": n, "aft": _flat(xf.basis.z).normalized(), "ground_y": _ground_y(rec, at.x + n.x, at.z + n.z),
	}


func _join_door_task(rec: CrashRecord) -> void:
	if rec.door != null and rec.door.task >= 0:
		WorkerThreadPool.wait_for_task_completion(rec.door.task)
		rec.door.task = -1


func _start_door_cut(rec: CrashRecord) -> void:
	## Needs the finished crumple, because the door is cut from the crushed panels.
	if rec.task >= 0:
		WorkerThreadPool.wait_for_task_completion(rec.task)
		rec.task = -1
		_commit_crumple(rec)
	if rec.parts.is_empty():
		_collect_parts(rec)
	var d := rec.door
	var job := DoorCutJob.new()
	job.side = d.side
	job.lo = d.lo
	job.hi = d.hi
	job.hinge = d.hinge
	job.cabin = d.cabin
	job.half_wid = d.half_wid
	for part in rec.parts:
		job.arrays.append(part.arrays.duplicate())
		job.names.append(part.names)
		job.xforms.append(part.to_body)
		var tints: Array[Color] = []
		for m in part.mats:
			tints.append((m as BaseMaterial3D).albedo_color if m is BaseMaterial3D else Color(0.3, 0.3, 0.32))
		job.colors.append(tints)
	job.changed.resize(rec.parts.size())
	d.job = job
	d.task = WorkerThreadPool.add_task(job.run)


func _hang_door(rec: CrashRecord) -> void:
	## The cut is done: open the hole in the wreck and hang the loose door in it.
	_join_door_task(rec)
	var d := rec.door
	for i in range(rec.parts.size()):
		if d.job.changed[i] != 0:
			rec.parts[i].arrays = d.job.arrays[i]
			_rebuild_part(rec.parts[i])
	d.node = MeshInstance3D.new()
	d.node.name = "JammedDoor"
	if not d.job.door.is_empty():
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, d.job.door)
		am.surface_set_material(0, _door_mat)
		d.node.mesh = am
		d.center = d.job.center
		d.hull = d.job.hull
	d.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	d.node.visibility_range_end = 160.0
	d.node.position = d.hinge
	rec.v.body.add_child(d.node)
	d.job.arrays.clear()


func _pop_door(rec: CrashRecord) -> void:
	var d := rec.door
	if d.node == null:
		_hang_door(rec)
	_set_rattle(rec, 0.0)
	d.opened = true
	var info := _door_info(rec)
	var n: Vector3 = info["normal"]
	var aft: Vector3 = info["aft"]
	var at: Vector3 = info["door_pos"]
	d.node.rotation = Vector3(0.0, d.side * DOOR_SWING, 0.0)
	var from := rec.v.body.global_transform * d.node.transform
	rec.v.body.remove_child(d.node)
	add_child(d.node)
	d.node.top_level = true
	d.basis = from.basis.orthonormalized()
	d.pos = from * d.center
	d.node.global_transform = from
	# Forward of square, so it lands clear of the patient & the crew working behind the opening.
	d.vel = n * _rng.randf_range(2.9, 3.5) - aft * _rng.randf_range(1.0, 1.5) + Vector3.UP * _rng.randf_range(1.9, 2.4)
	d.spin = aft * (-d.side * signf(n.cross(aft).y) * _rng.randf_range(3.2, 4.6)) + Vector3.UP * _rng.randf_range(-2.2, 2.2)
	d.flying = true
	_sparks.spray(at, n, 46.0, info["ground_y"], _rng)
	_play("crash", at, -3.0, _rng.randf_range(1.05, 1.2), 1.0)
	_play("glass", at, -8.0, 1.05)
	door_extricated.emit(at, d.address)


func _step_door(rec: CrashRecord, delta: float) -> void:
	var d := rec.door
	if d.node == null and d.task >= 0 and WorkerThreadPool.is_task_completed(d.task):
		_hang_door(rec)
	if d.flying:
		_fly_door(rec, delta)
		return
	if d.opened:
		return
	d.idle += delta
	if d.node != null:
		d.node.rotation.y = d.side * DOOR_SWING * d.progress * d.progress
	_set_rattle(rec, clampf(1.0 - d.idle * 3.0, 0.0, 1.0) if d.job != null else 0.0)


func _set_rattle(rec: CrashRecord, amount: float) -> void:
	## Shakes the parked chassis on its suspension around its rest pose, and puts it back exactly.
	var d := rec.door
	var body := rec.v.body
	if not rec.asleep:
		d.rattling = false         # something hit the wreck and _slide() owns its pose again
		return
	if amount <= 0.0:
		if d.rattling:
			body.global_transform = d.rest
			d.rattling = false
		return
	if not d.rattling:
		d.rest = body.global_transform
		d.rattling = true
	var roll := (sin(_clock * 41.0) * 0.0035 + sin(_clock * 67.0) * 0.002 + 0.008 * d.progress * d.side) * amount
	var pitch := sin(_clock * 53.0) * 0.0018 * amount
	body.global_transform = d.rest * Transform3D(Basis.from_euler(Vector3(pitch, 0.0, roll)), Vector3(0.0, absf(sin(_clock * 47.0)) * 0.004 * amount, 0.0))


static func _support(b: Basis, hull: PackedVector3Array) -> float:
	## How far a tilted body reaches below its centre.
	var low := 0.0
	for p in hull:
		low = minf(low, (b * p).y)
	return -low


static func _support_along(b: Basis, hull: PackedVector3Array, up_n: Vector3) -> float:
	## How far a tilted body reaches below its centre along a sloped road normal.
	var low := 0.0
	for p in hull:
		low = minf(low, (b * p).dot(up_n))
	return -low


func _road_normal(rec: CrashRecord, x: float, z: float) -> Vector3:
	const S := 0.65
	var hx0 := _ground_y(rec, x - S, z)
	var hx1 := _ground_y(rec, x + S, z)
	var hz0 := _ground_y(rec, x, z - S)
	var hz1 := _ground_y(rec, x, z + S)
	var n := Vector3(hx0 - hx1, 2.0 * S, hz0 - hz1)
	if n.length_squared() < 1e-6:
		return Vector3.UP
	n = n.normalized()
	return n if n.y > 0.72 else Vector3.UP


func _door_flush_y(rec: CrashRecord, b: Basis, hull: PackedVector3Array, pos: Vector3, slope_n: Vector3) -> float:
	## Exact centre height so the door rests smoothly flush on sloped Portland asphalt with zero poke-through or hover.
	var center_g := _ground_y(rec, pos.x, pos.z)
	var y_plane := center_g + _support_along(b, hull, slope_n) / maxf(slope_n.y, 0.72) + 0.006
	for p in hull:
		var w := b * p
		var g := _ground_y(rec, pos.x + w.x, pos.z + w.z)
		y_plane = maxf(y_plane, g - w.y + 0.004)
	return y_plane


static func _snap_door_basis_to_normal(b: Basis, target_x: Vector3) -> Basis:
	## Exact orthogonal projection locking the door's flat thickness axis (X) onto the sloped road normal.
	var x_axis := target_x.normalized()
	var z_proj := b.z - x_axis * b.z.dot(x_axis)
	if z_proj.length_squared() < 1e-6:
		z_proj = b.y - x_axis * b.y.dot(x_axis)
	var z_axis := z_proj.normalized()
	var y_axis := z_axis.cross(x_axis).normalized()
	return Basis(x_axis, y_axis, z_axis).orthonormalized()


func _fly_door(rec: CrashRecord, delta: float) -> void:
	var d := rec.door
	var dt := clampf(delta, 0.0001, 0.05)
	d.air += dt
	var slope_n := _road_normal(rec, d.pos.x, d.pos.z)

	if not d.grounded:
		d.vel.y -= GRAVITY * dt
		d.pos += d.vel * dt
		if d.spin.length_squared() > 1e-6:
			d.basis = (Basis(d.spin.normalized(), d.spin.length() * dt) * d.basis).orthonormalized()
		slope_n = _road_normal(rec, d.pos.x, d.pos.z)
		var rest := _door_flush_y(rec, d.basis, d.hull, d.pos, slope_n)
		if d.pos.y <= rest:
			d.pos.y = rest
			var vn := d.vel.dot(slope_n)
			if not d.landed or vn < -1.15:
				_play("crunch", d.pos, clampf(-12.0 - vn * 1.6, -12.0, -2.0), _rng.randf_range(1.15, 1.35), 0.6)
			d.landed = true
			var vt := d.vel - slope_n * vn
			if vn < -1.15:
				d.vel = vt * 0.62 + slope_n * (-vn * 0.24)
				d.spin *= 0.52
			else:
				# Transition cleanly into sliding/rocking contact with zero vertical micro-bounce jitter!
				d.grounded = true
				d.vel = vt * 0.72
				d.spin *= 0.45
	else:
		# Smooth frame-rate-independent slide along sloped tangent plane & flush settling onto slope_n!
		d.vel -= slope_n * d.vel.dot(slope_n)
		d.vel *= exp(-6.0 * dt)
		d.pos += d.vel * dt
		slope_n = _road_normal(rec, d.pos.x, d.pos.z)

		d.spin *= exp(-10.0 * dt)
		if d.spin.length_squared() > 1e-6:
			d.basis = (Basis(d.spin.normalized(), d.spin.length() * dt) * d.basis).orthonormalized()

		var target_x := slope_n * (1.0 if d.basis.x.dot(slope_n) >= 0.0 else -1.0)
		var axis := d.basis.x.cross(target_x)
		var tilt := d.basis.x.angle_to(target_x)
		if axis.length_squared() > 1e-10:
			var step_a := tilt * (1.0 - exp(-11.0 * dt))
			d.basis = (Basis(axis.normalized(), step_a) * d.basis).orthonormalized()
			tilt = d.basis.x.angle_to(target_x)

		d.pos.y = _door_flush_y(rec, d.basis, d.hull, d.pos, slope_n)
		if (tilt < 0.008 and d.vel.length() < 0.06 and d.spin.length() < 0.08) or d.air > 4.5:
			d.basis = _snap_door_basis_to_normal(d.basis, target_x)
			d.pos.y = _door_flush_y(rec, d.basis, d.hull, d.pos, slope_n)
			d.vel = Vector3.ZERO
			d.spin = Vector3.ZERO
			d.flying = false

	d.node.global_transform = Transform3D(d.basis, d.pos - d.basis * d.center)


# --- Simulation -------------------------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if traffic == null or world_data == null:
		return
	_clock += delta
	_tick += 1
	_detect_contacts()
	_probe_engine9_walls(delta)
	var viewer := _viewer_position()
	_update_scars(viewer, delta)
	if _sparks != null:
		_sparks.step(delta)
	for rec in records.duplicate():
		if not rec.asleep:
			_slide(rec, delta)
		_pump_crumple(rec)
		if rec.door != null:
			_step_door(rec, delta)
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
	var y := near.y + clampf(dem - world_data.sample_height(near.x, near.z), -0.8, 0.8)
	if rec.curb_line < INF:
		# Past the curb: 0.14 m up onto the verge & sidewalk, then down to the lawn, which is drawn 0.16 m below the DEM.
		var past := sqrt(best) - rec.curb_line
		y += 0.14 * smoothstep(0.30, 0.55, past) - (0.33 * smoothstep(3.2, 3.9, past) if rec.lawn else 0.0)
	return y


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
		var travel := rec.vel
		_kick(rec, res["dva"], res["dwa"])
		var closing: float = res["closing"]
		if closing > WALL_BREACH_SPEED and _clock - rec.last_hit > 0.2:
			var at := col.get_position()
			var patch := 0.4
			var building := _is_building_wall(other, col.get_normal()) and not v.is_cyclist
			if building:
				var face := _hull_contact(v.body.global_position, -v.body.global_transform.basis.z, v.half_len, v.half_wid, at, n)
				at = face["point"]
				patch = face["patch"]
			_damage(rec, at, n, clampf(closing / 15.0, 0.0, 1.0), patch, closing, (res["dva"] as Vector3).length(), false)
			if building and _clock - rec.last_wall > WRECK_BREACH_COOLDOWN:
				_wreck_hits_building(rec, at, n, travel, closing)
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
	_arm_door(rb, s["address"], ra)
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


# --- Vehicle into building --------------------------------------------------------------------------------------

static func _is_building_wall(body: Object, normal: Vector3) -> bool:
	## Static only: the bay doors & pedestrians are AnimatableBody3D and a breach drawn on them would hang in the air.
	return body is StaticBody3D and ((body as StaticBody3D).collision_layer & BUILDING_LAYER) != 0 and absf(normal.y) <= MAX_WALL_NORMAL_Y


static func _hull_contact(pos: Vector3, fwd: Vector3, half_len: float, half_wid: float, at: Vector3, n: Vector3) -> Dictionary:
	## Where a hull meets a flat wall: {point, patch = half width of the dent, width = metres of wall it takes out}. The
	## physics contact of two flat faces is an arbitrary corner, so square hits are centred on the bumper or the doors.
	var right := fwd.cross(Vector3.UP)
	var along := fwd.dot(n)
	var across := right.dot(n)
	var point := at
	var patch := 0.4
	var width := half_wid * 2.0
	if absf(along) > 0.94:
		point = pos - fwd * signf(along) * half_len
		patch = half_wid * 0.85
	elif absf(across) > 0.94:
		point = pos - right * signf(across) * half_wid
		patch = 0.6
		width = minf(half_len * 1.5, 3.8)
	point += n * (at - point).dot(n)
	point.y = at.y
	return {"point": point, "patch": patch, "width": width}


static func _breach_severity(speed: float) -> float:
	return clampf((speed - 3.5) / 14.0, 0.25, 1.0)


func _wreck_hits_building(rec: CrashRecord, at: Vector3, n: Vector3, travel: Vector3, speed: float) -> void:
	rec.last_wall = _clock
	var v := rec.v
	var ground := _ground_y(rec, at.x, at.z)
	var face := _hull_contact(v.body.global_position, -v.body.global_transform.basis.z, v.half_len, v.half_wid, at, n)
	var severity := _breach_severity(speed)
	_breach_wall(Vector3(at.x, ground, at.z), n, travel, face["width"], v.height, speed, severity, rec)
	if severity > STEAM_THRESHOLD and rec.steam == null:
		_start_plume(rec)


func _breach_wall(base: Vector3, n: Vector3, travel: Vector3, width: float, height: float, speed: float, severity: float,
		rec: CrashRecord) -> Dictionary:
	## A live impact. base = wall face at ground level. rec is null for Engine 9.
	var opened := _punch_structure(base, n, travel, width, height, speed)
	_add_scar(base, n, width, height, severity, speed, opened, rec, false)
	var mid := base + Vector3.UP * minf(1.1, height * 0.5)
	_gypsum_cloud(mid + n * 0.3, n, width, severity)
	_play("structure", mid, lerpf(0.0, 10.0, severity), _rng.randf_range(0.88, 1.06))
	var info := {
		"pos": mid, "normal": n, "speed_mps": speed, "severity": severity, "engine9": rec == null,
		"breached": opened["breached"], "address": world_data.find_nearest_street(mid.x, mid.z),
	}
	building_impact_occurred.emit(info)
	return info


func _punch_structure(base: Vector3, n: Vector3, travel: Vector3, width: float, height: float, speed: float) -> Dictionary:
	## Ask the destructible manager for a real hole. Returns {breached, width, center}.
	var out := {"breached": false, "width": width, "center": base}
	if not is_instance_valid(_destructible_mgr) or not _destructible_mgr.has_method(PUNCH):
		return out
	var heading := _flat(travel).normalized()
	if heading.dot(-n) < 0.35:
		heading = -n         # a scrape along the wall still breaks inwards
	var hit := base + Vector3.UP * minf(0.9, height * 0.5)
	var res: Variant
	# Both forms exist: (pos, dir, speed) and (pos, dir, vehicle width, vehicle height, speed).
	if _destructible_mgr.get_method_argument_count(PUNCH) >= 5:
		res = _destructible_mgr.call(PUNCH, hit, heading, width, height, speed)
	else:
		res = _destructible_mgr.call(PUNCH, hit, heading, speed)
	if res is Dictionary:
		var d: Dictionary = res
		var hole := float(d.get("breach_width_m", width))
		# "ok" with no width means rubble only, e.g. a furnished shop front.
		out["breached"] = bool(d.get("breached", d.get("ok", true))) and hole > 0.1
		if out["breached"]:
			out["width"] = maxf(width, hole)
			var c: Vector3 = d.get("breach_pos", base)
			var slide := _flat(c - base)
			slide -= n * slide.dot(n)
			if slide.length() < 3.0:
				out["center"] = base + slide
	else:
		out["breached"] = res == null or bool(res)
	return out


func _probe_engine9_walls(delta: float) -> void:
	## Engine 9 moves itself and loses its speed in the same tick it touches a wall, so look a little ahead of the bumper.
	_e9_wall_cool = maxf(0.0, _e9_wall_cool - delta)
	if engine9 == null or not engine9.is_inside_tree() or not is_inside_tree():
		return
	var pos := engine9.global_position
	var now := engine9.get_planar_velocity()
	var vel := now
	# It also ticks before this node: after a hit the probe missed, last tick's velocity is the impact velocity.
	if _e9_last_vel.length() > now.length() and pos.distance_to(_e9_last_pos) < 2.0:
		vel = _e9_last_vel
	_e9_last_vel = now
	_e9_last_pos = pos
	if _e9_wall_cool > 0.0 or vel.length() <= E9_PROBE_SPEED:
		return
	var fwd := _flat(-engine9.global_transform.basis.z).normalized()
	var right := fwd.cross(Vector3.UP)
	var dir := fwd * (1.0 if vel.dot(fwd) >= 0.0 else -1.0)
	var reach := 1.3 + vel.length() * delta * 1.5
	var space := get_world_3d().direct_space_state
	var best := INF
	var n := Vector3.ZERO
	var hits: Array[Vector3] = []
	for k in range(5):
		var from := pos + Vector3.UP * 1.0 + dir * (Engine9Controller.HULL_HALF_LEN - 1.0) + right * (float(k - 2) * 0.5 * Engine9Controller.HULL_HALF_WID)
		var q := PhysicsRayQueryParameters3D.create(from, from + dir * reach, BUILDING_LAYER, [engine9.get_rid()])
		var hit := space.intersect_ray(q)
		if hit.is_empty() or not _is_building_wall(hit["collider"], hit["normal"]):
			continue
		var d := from.distance_to(hit["position"])
		if d < best - 0.4:
			hits.clear()
		if d < best:
			best = d
			n = _flat(hit["normal"]).normalized()
		if d < best + 0.4:
			hits.append(hit["position"])
	if hits.is_empty():
		return
	var closing := -vel.dot(n)
	if closing <= E9_BREACH_SPEED:
		return
	_e9_wall_cool = E9_BREACH_COOLDOWN
	var at := Vector3.ZERO
	for h in hits:
		at += h / float(hits.size())
	var severity := _breach_severity(closing)
	var base := Vector3(at.x, pos.y, at.z)
	var width := minf(Engine9Controller.HULL_HALF_WID * 2.0 * maxf(absf(dir.dot(n)), 0.7), 2.6)
	var info := _breach_wall(base, n, vel, width, 2.9, closing, severity, null)
	# An opened wall no longer stops the rig, so take the momentum here; a solid one stops it on its own.
	var loss := minf(closing * (0.42 if info["breached"] else 0.12), maxf(0.0, -now.dot(n)))
	engine9.apply_crash_impulse(n * loss, 0.0, severity)
	var mid: Vector3 = info["pos"]
	_burst(mid + n * 0.2, n * closing * 0.5, severity)
	_play("crash" if severity > 0.3 else "crunch", mid, lerpf(-4.0, 6.0, severity), _rng.randf_range(0.82, 0.95))
	_play("glass", mid, lerpf(-9.0, 1.0, severity), _rng.randf_range(0.92, 1.1))
	if engine9.audio_mgr != null:
		engine9.audio_mgr.play_collision_bump(0.4 + 0.6 * severity)


# --- Breach visuals ---------------------------------------------------------------------------------------------

func _update_scars(viewer: Vector3, delta: float) -> void:
	for scar in _scars.duplicate():
		scar.rubble.step(delta)
		if scar.rec != null:
			continue
		scar.unseen = scar.unseen + delta if viewer.distance_to(scar.node.global_position) > CLEANUP_DIST else 0.0
		if scar.unseen > CLEANUP_TIME:
			_free_scar(scar)


func _free_scar(scar: WallScar) -> void:
	_scars.erase(scar)
	scar.node.queue_free()
	scar.rubble.queue_free()


func _add_scar(base: Vector3, n: Vector3, width: float, height: float, severity: float, speed: float, opened: Dictionary,
		rec: CrashRecord, staged: bool) -> void:
	if _scars.size() >= MAX_SCARS:
		for old in _scars:
			if old.rec == null or old.rec.site < 0:
				_free_scar(old)
				break
	var open: bool = opened["breached"]
	var w := clampf(float(opened["width"]) + 0.35, 1.8, 4.2)
	var h := clampf(height * 0.82 + 0.35, 1.5, 2.6)
	var scar := WallScar.new()
	scar.rec = rec
	scar.node = Node3D.new()
	scar.node.name = "WallBreach"
	add_child(scar.node)
	scar.node.global_transform = Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), opened["center"])
	_build_breach_frame(scar.node, w, h, open)

	# Projected, so it lies on the rendered facade even where that is not exactly on the collider.
	var cracks := Decal.new()
	cracks.name = "WallCracks"
	cracks.texture_albedo = _crack_tex[1 if open else 0]
	cracks.size = Vector3(w * 2.0, 1.2, h * 2.0)
	cracks.transform = Transform3D(Basis(Vector3.RIGHT, Vector3(0.0, 0.0, 1.0), Vector3.DOWN), Vector3(0.0, h * 0.5, 0.0))
	cracks.normal_fade = 0.4              # not on the ground or the vehicle's flanks
	cracks.cull_mask = 1 | 8              # not on Engine 9 (layer 2)
	cracks.distance_fade_enabled = true
	cracks.distance_fade_begin = 90.0
	cracks.distance_fade_length = 30.0
	scar.node.add_child(cracks)

	if staged:
		var haze := _plume(18, 5.0, Color(0.86, 0.84, 0.79, 0.26), Vector2(1.0, 2.8), Vector2(0.15, 0.55))
		haze.name = "GypsumHaze"
		haze.emission_box_extents = Vector3(w * 0.5, 0.35, 0.3)
		haze.position = Vector3(0.0, 0.7, 0.45)
		scar.node.add_child(haze)
	scar.rubble = BrickDebrisField.new()
	add_child(scar.rubble)
	var clear_half := rec.v.half_wid + 0.1 if staged else 0.0
	scar.rubble.build_rubble(opened["center"], n, w, h, severity, speed, staged, clear_half, _rubble_meshes, _rng)
	_scars.append(scar)


func _build_breach_frame(parent: Node3D, w: float, h: float, open: bool) -> void:
	## Local space: X along the wall, Y up, Z out of it. Broken masonry lip, loose bricks & snapped studs; a dark void fills
	## the middle unless there is a real hole behind it.
	const SIDES := 26
	var mid := Vector3(0.0, h * 0.5, 0.0)
	var inner := PackedVector3Array()
	var outer := PackedVector3Array()
	for i in range(SIDES):
		var a := TAU * float(i) / float(SIDES)
		# Between an ellipse and a rectangle, with every other point bitten back.
		var d := Vector2(signf(cos(a)) * pow(absf(cos(a)), 0.62), signf(sin(a)) * pow(absf(sin(a)), 0.62))
		var bite := _rng.randf_range(0.80, 0.92) if i % 2 == 0 else _rng.randf_range(0.97, 1.10)
		var p := mid + Vector3(d.x * w * 0.5, d.y * h * 0.5, 0.0) * bite
		var q := mid + (p - mid) * _rng.randf_range(1.08, 1.22)
		p.y = maxf(p.y, 0.0)
		q.y = maxf(q.y, 0.0)
		inner.append(p + Vector3(0.0, 0.0, _rng.randf_range(0.04, 0.13)))
		outer.append(q + Vector3(0.0, 0.0, 0.012))
	var soup := Soup.new()
	var brick := Color(0.46, 0.19, 0.13)
	var mortar := Color(0.56, 0.54, 0.50)
	var gypsum := Color(0.84, 0.82, 0.77)
	var wood := Color(0.62, 0.45, 0.28)
	for i in range(SIDES):
		var j := (i + 1) % SIDES
		var tone := (brick if _rng.randf() < 0.55 else (mortar if _rng.randf() < 0.6 else gypsum)).darkened(_rng.randf_range(0.0, 0.3))
		soup.quad(inner[i], inner[j], outer[j], outer[i], Vector3.BACK, tone)
		var deep := Vector3(0.0, 0.0, -0.22)
		soup.quad(inner[i], inner[j], Vector3(inner[j].x, inner[j].y, 0.0) + deep, Vector3(inner[i].x, inner[i].y, 0.0) + deep,
			mid - inner[i], tone.darkened(0.35))
		if inner[i].y > 0.12 and _rng.randf() < 0.8:
			var turn := Basis.from_euler(Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(-0.6, 0.6), _rng.randf_range(-0.35, 0.35)))
			soup.box(Transform3D(turn, inner[i]), Vector3(0.20, 0.065, 0.10) * _rng.randf_range(0.7, 1.1), brick.darkened(_rng.randf_range(0.0, 0.35)))
	# 2x6 studs at 0.4 m: a stub hanging from the top, another on the sill, both pushed in at the broken end.
	var n_studs := int(w / 0.4)
	for i in range(n_studs):
		var x := (float(i) + 0.5) / float(n_studs) * w * 0.86 - w * 0.43
		for top: bool in [true, false]:
			var length := _rng.randf_range(0.30, 0.85) if top else _rng.randf_range(0.10, 0.38)
			var lean := Basis.from_euler(Vector3(_rng.randf_range(0.05, 0.5) * (1.0 if top else -1.0), 0.0, _rng.randf_range(-0.2, 0.2)))
			var root := Vector3(x, h * 0.93 if top else 0.02, -0.02)
			var down := lean * (Vector3.DOWN if top else Vector3.UP)
			var tone := wood.darkened(_rng.randf_range(0.0, 0.3))
			soup.box(Transform3D(lean, root + down * length * 0.5), Vector3(0.038, length, 0.10), tone)
			for _k in range(2):     # splinters past the break
				var spike := lean * Basis.from_euler(Vector3(_rng.randf_range(-0.2, 0.2), 0.0, _rng.randf_range(-0.25, 0.25)))
				soup.box(Transform3D(spike, root + down * (length + 0.06) + Vector3(_rng.randf_range(-0.012, 0.012), 0.0, 0.0)), Vector3(0.010, 0.2, 0.018), tone.lightened(0.2))
	var frame := MeshInstance3D.new()
	frame.name = "BreachFrame"
	frame.mesh = soup.mesh()
	frame.material_override = _frame_mat
	frame.visibility_range_end = 160.0
	parent.add_child(frame)
	if open:
		return
	var dark := Soup.new()
	for i in range(SIDES):
		var j := (i + 1) % SIDES
		var a := Vector3(inner[i].x, inner[i].y, 0.02)
		var b := Vector3(inner[j].x, inner[j].y, 0.02)
		var c := mid + Vector3(0.0, 0.0, 0.02)
		dark.quad(c, a, (a + b) * 0.5, b, Vector3.BACK, Color.WHITE)
	var hole := MeshInstance3D.new()
	hole.name = "BreachVoid"
	hole.mesh = dark.mesh()
	hole.material_override = _void_mat
	hole.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	hole.visibility_range_end = 160.0
	parent.add_child(hole)


func _gypsum_cloud(at: Vector3, n: Vector3, width: float, severity: float) -> void:
	## A fast jet of plaster dust out of the hole and a slow, big cloud behind it. Both free themselves.
	var side := Vector3.UP.cross(n).abs() * width * 0.45
	for slow: bool in [false, true]:
		var e := _plume(int(lerpf(24.0, 60.0, severity)), 4.8 if slow else 2.2, Color(0.88, 0.85, 0.79, 0.42 if slow else 0.58),
			Vector2(1.6, 4.4) if slow else Vector2(0.8, 2.4), Vector2(0.4, 1.6) if slow else Vector2(1.5, lerpf(3.0, 7.0, severity)))
		e.emission_box_extents = side + Vector3(0.1, 0.7, 0.1)
		e.direction = (n + Vector3.UP * (0.5 if slow else 0.15)).normalized()
		e.spread = 50.0 if slow else 32.0
		e.damping_min = 0.6
		e.damping_max = 1.8
		e.gravity = Vector3(0.15, 0.12, 0.05)
		e.one_shot = true
		e.explosiveness = 0.7 if slow else 0.94
		e.emitting = false
		add_child(e)
		e.global_position = at
		e.finished.connect(e.queue_free)
		e.restart()


func _build_breach_resources() -> void:
	if not _rubble_meshes.is_empty():
		return
	for spec: Array in [[Vector3(0.20, 0.066, 0.10), 0.92], [Vector3(0.24, 0.12, 0.19), 0.96], [Vector3(0.36, 0.016, 0.26), 0.9], [Vector3(0.52, 0.040, 0.06), 0.85]]:
		var m := StandardMaterial3D.new()
		m.vertex_color_use_as_albedo = true
		m.roughness = spec[1]
		var bm := BoxMesh.new()
		bm.size = spec[0]
		bm.material = m
		_rubble_meshes.append(bm)
	_rubble_meshes.append(_glass_mesh)
	_frame_mat = StandardMaterial3D.new()
	_frame_mat.vertex_color_use_as_albedo = true
	_frame_mat.roughness = 0.94
	_frame_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_void_mat = StandardMaterial3D.new()
	_void_mat.albedo_color = Color(0.012, 0.011, 0.010)
	_void_mat.roughness = 1.0
	_void_mat.metallic_specular = 0.0
	_void_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	var rng := RandomNumberGenerator.new()
	rng.seed = 1706
	for open: bool in [false, true]:
		var img := Image.create_empty(256, 256, false, Image.FORMAT_RGBA8)
		img.fill(Color(0.05, 0.045, 0.04, 0.0))
		if not open:
			var phase := rng.randf() * TAU
			for y in range(56, 200):
				for x in range(56, 200):
					var p := Vector2(x - 128, y - 128) / 128.0
					var a := p.angle()
					var edge := 0.44 + 0.035 * sin(a * 7.0 + phase) + 0.03 * sin(a * 13.0 + phase * 2.0) + 0.02 * sin(a * 23.0)
					var r := pow(pow(absf(p.x), 3.0) + pow(absf(p.y), 3.0), 1.0 / 3.0)
					if r < edge:
						img.set_pixel(x, y, Color(0.012, 0.011, 0.010, 0.97))
		# Cracks run outwards from the rim, fork and thin out.
		for c in range(26):
			var a := TAU * (float(c) + rng.randf_range(-0.3, 0.3)) / 26.0
			_draw_crack(img, rng, Vector2(128, 128) + Vector2.from_angle(a) * 52.0, a, rng.randf_range(28.0, 70.0), 2.4, 1)
		img.generate_mipmaps()
		_crack_tex.append(ImageTexture.create_from_image(img))


func _draw_crack(img: Image, rng: RandomNumberGenerator, from: Vector2, heading: float, length: float, thick: float, forks: int) -> void:
	var p := from
	var a := heading
	var run := 0.0
	while run < length:
		if fmod(run, 6.0) < 1.0:
			a = heading + rng.randf_range(-0.65, 0.65)
		p += Vector2.from_angle(a)
		run += 1.0
		var left := 1.0 - run / length
		var r := ceili(thick * 0.5 * left)
		for dx in range(-r + 1, r + 1):
			for dy in range(-r + 1, r + 1):
				var x := int(p.x) + dx
				var y := int(p.y) + dy
				if x >= 2 and y >= 2 and x < 254 and y < 254:
					img.set_pixel(x, y, Color(0.05, 0.045, 0.04, maxf(img.get_pixel(x, y).a, 0.35 + 0.6 * left)))
		if forks > 0 and run > length * 0.35 and rng.randf() < 0.05:
			_draw_crack(img, rng, p, heading + rng.randf_range(0.5, 1.0) * (1.0 if rng.randf() < 0.5 else -1.0), length * 0.45, thick * 0.6, forks - 1)


# --- Car into building scenes -----------------------------------------------------------------------------------

func _match_building_site(address: String) -> int:
	if address.is_empty():
		return -1
	for i in range(CAR_INTO_BLDG_SITES.size()):
		var s: Dictionary = CAR_INTO_BLDG_SITES[i]
		for known: String in [s["address"]] + (s["near"] as Array):
			if address.to_lower().begins_with(known.to_lower()):
				return i
	return -1


func _lanes_around(center: Vector3, radius: float) -> Array:
	## [lane point, unit travel direction, metres from the lane centre to the road edge] within `radius`.
	var out: Array = []
	var seen := {}
	for v in traffic.vehicles:
		if v.path == null or seen.has(v.path):
			continue
		seen[v.path] = true
		var pts := v.path.pts
		for i in range(0, pts.size(), 8):
			if Vector2(pts[i].x - center.x, pts[i].z - center.z).length() > radius + 24.0:
				continue
			for k in range(i, mini(i + 8, pts.size())):
				if Vector2(pts[k].x - center.x, pts[k].z - center.z).length() <= radius:
					var d := v.path.dirs[mini(k, v.path.dirs.size() - 1)]
					out.append([pts[k], Vector3(d.x, 0.0, d.y).normalized(), v.max_right + v.half_wid + 0.2])
	return out


func _lane_in_front(lanes: Array, wall: Vector3, n: Vector3) -> Array:
	## Nearest lane entry on the street side of a wall, or [].
	var best: Array = []
	var best_d := INF
	for lane: Array in lanes:
		var rel := _flat((lane[0] as Vector3) - wall)
		if rel.dot(n) > 2.0 and rel.length() < best_d:
			best_d = rel.length()
			best = lane
	return best


func _find_building_face(at_pos: Vector3) -> Dictionary:
	## {wall, normal} of the outside wall nearest to at_pos, favouring walls that face a street. Colliders only exist around
	## the player, so a call further away is answered from the destructible manager's footprint list.
	var lanes := _lanes_around(at_pos, SNAP_RADIUS + 40.0)
	var found := _ray_building_face(at_pos, lanes)
	return found if not found.is_empty() else _footprint_face(at_pos, lanes)


func _face_score(wall: Vector3, n: Vector3, at_pos: Vector3, lanes: Array) -> float:
	var score := _flat(wall - at_pos).length()
	var lane := _lane_in_front(lanes, wall, n)
	return score + (0.25 * _flat((lane[0] as Vector3) - wall).length() if not lane.is_empty() else 14.0)


func _ray_building_face(at_pos: Vector3, lanes: Array) -> Dictionary:
	if not is_inside_tree():
		return {}
	var space := get_world_3d().direct_space_state
	var y := world_data.sample_height(at_pos.x, at_pos.z) + 1.2
	var center := Vector3(at_pos.x, y, at_pos.z)
	# Dispatch coordinates are often the middle of a building; then look back at it from outside.
	var inside := not space.intersect_ray(PhysicsRayQueryParameters3D.create(center + Vector3.UP * 60.0, center, BUILDING_LAYER)).is_empty()
	var best := {}
	var best_score := INF
	for k in range(8):
		var dir := Vector3.FORWARD.rotated(Vector3.UP, TAU * float(k) / 8.0)
		var hit := {}
		if inside:
			var r := 3.0
			while r <= SNAP_RADIUS and hit.is_empty():
				hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(center + dir * r, center, BUILDING_LAYER))
				r += 3.0
		else:
			hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(center, center + dir * SNAP_RADIUS, BUILDING_LAYER))
		if hit.is_empty() or not _is_building_wall(hit["collider"], hit["normal"]):
			continue
		var n := _flat(hit["normal"]).normalized()
		var side := Vector3.UP.cross(n)
		for shift: float in [0.0, 1.5, -1.5, 3.0, -3.0, 5.0, -5.0]:
			var wall: Vector3 = (hit["position"] as Vector3) + side * shift
			var score := _face_score(wall, n, at_pos, lanes)
			if score >= best_score or _flat(wall - at_pos).length() > SNAP_RADIUS or not _wall_is_usable(space, wall, n):
				continue
			if _vehicle_space_blocked(space, wall, n, 4 | 16):
				score += 6.0          # a tree, pole or parked car; still better than nothing
			if score < best_score:
				best_score = score
				best = {"wall": wall, "normal": n}
	return best


func _wall_is_usable(space: PhysicsDirectSpaceState3D, wall: Vector3, n: Vector3) -> bool:
	## Flat for a vehicle's width, outdoors, with room for the vehicle in front of it.
	var side := Vector3.UP.cross(n)
	for x: float in [-1.2, 0.0, 1.2]:
		var from := wall + side * x + n * 1.5
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(from, from - n * 1.7, BUILDING_LAYER))
		if hit.is_empty() or absf(from.distance_to(hit["position"]) - 1.5) > 0.12 or not _is_building_wall(hit["collider"], hit["normal"]):
			return false
	var out := wall + n * 2.5
	if not space.intersect_ray(PhysicsRayQueryParameters3D.create(out + Vector3.UP * 60.0, out, BUILDING_LAYER)).is_empty():
		return false
	return not _vehicle_space_blocked(space, wall, n, BUILDING_LAYER)


func _vehicle_space_blocked(space: PhysicsDirectSpaceState3D, wall: Vector3, n: Vector3, mask: int) -> bool:
	var box := BoxShape3D.new()
	box.size = Vector3(2.3, 1.2, 4.0)
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = box
	q.collision_mask = mask
	q.transform = Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), wall + n * 2.2)
	for hit in space.intersect_shape(q, 8):
		if traffic.find_vehicle(hit["collider"]) == null:     # AI traffic drives on
			return true
	return false


func _footprint_face(at_pos: Vector3, lanes: Array) -> Dictionary:
	if not is_instance_valid(_destructible_mgr):
		return {}
	var near: Array = []
	for key: StringName in [&"_walkins", &"_obbs"]:
		var list: Variant = _destructible_mgr.get(key)
		if not list is Array:
			continue
		for b: Array in list:
			if absf(float(b[0]) - at_pos.x) < 80.0 and absf(float(b[1]) - at_pos.z) < 80.0:
				near.append([Transform3D(Basis(Vector3.UP, float(b[4])), Vector3(float(b[0]), 0.0, float(b[1]))), float(b[2]) * 0.5, float(b[3]) * 0.5])
	var best := {}
	var best_score := INF
	for b: Array in near:
		var xf: Transform3D = b[0]
		var p := xf.affine_inverse() * _flat(at_pos)
		for f: Array in [[Vector3.RIGHT, b[1], b[2]], [Vector3.LEFT, b[1], b[2]], [Vector3.BACK, b[2], b[1]], [Vector3.FORWARD, b[2], b[1]]]:
			var room := float(f[2]) - 1.4
			if room < 0.0:
				continue
			var n: Vector3 = f[0]
			var along := n.cross(Vector3.UP).abs()
			var wall := xf * (n * float(f[1]) + along * clampf(p.dot(along), -room, room))
			var out := xf.basis * n
			if _flat(wall - at_pos).length() > SNAP_RADIUS:
				continue
			var score := _face_score(wall, out, at_pos, lanes)
			if score < best_score and not _in_footprint(near, wall + out * 1.2) and not _in_footprint(near, wall + out * 3.4):
				best_score = score
				best = {"wall": wall, "normal": out}
	return best


func _in_footprint(near: Array, p: Vector3) -> bool:
	for b: Array in near:
		var q := (b[0] as Transform3D).affine_inverse() * _flat(p)
		if absf(q.x) < float(b[1]) + 0.9 and absf(q.z) < float(b[2]) + 0.9:
			return true
	return false


func _stage_building_scene(site: int, wall: Vector3, n: Vector3, address: String, desc: String, model: String, skew: float) -> Dictionary:
	var v := traffic.create_wreck(_model_list(model))
	if v == null:
		return {}
	_style_wreck_materials(v.body, [Color(0.05, 0.16, 0.09), Color(0.11, 0.21, 0.35), Color(0.34, 0.05, 0.05), Color(0.62, 0.63, 0.64)][site % 4])
	for other in traffic.vehicles:
		if not other.crashed and _flat(other.body.position - wall).length() < 7.0:
			traffic.recover_vehicle(other, wall)
	var rec := _begin_crash(v)
	rec.site = site
	rec.vel = Vector3.ZERO

	# It left the nearest lane and kept some of its direction of travel.
	var lane := _lane_in_front(_lanes_around(wall, 45.0), wall, n)
	var along := Vector3.UP.cross(n)
	var road := wall + n * 12.0
	if not lane.is_empty():
		road = _flat(lane[0])
		rec.curb_line = lane[2]
		rec.lawn = absf((wall - road).dot(n)) - rec.curb_line - 3.2 > 2.6
		var dir: Vector3 = lane[1]
		if absf(dir.dot(along)) > 0.5:
			along *= signf(dir.dot(along))
	var fwd := (along * sin(skew) - n * cos(skew)).normalized()
	rec.yaw = atan2(-fwd.x, -fwd.z)
	var embed := _rng.randf_range(0.9, 1.15)
	var pos := _flat(wall) - fwd * (v.half_len - embed)
	_rest_pose(rec, pos)
	var run := _flat(road - pos)
	var start := pos + n * maxf(run.dot(n), 4.0) - along * 17.0
	_paint_curve(rec, start, along, pos, fwd)

	var ground := _ground_y(rec, wall.x, wall.z)
	var base := Vector3(wall.x, ground, wall.z)
	var nose := pos + fwd * v.half_len + Vector3.UP * (ground + 0.75)
	var right := fwd.cross(Vector3.UP)
	_queue_dent(rec, nose, -fwd, 0.95, 0.6)
	_queue_dent(rec, nose + right * v.half_wid * 0.65, (-fwd - right * 0.35).normalized(), 0.5, 0.35)
	# The radiator is inside the building; let the steam out where the hood leaves the wall.
	if rec.steam != null:
		rec.steam.position.z = -(v.half_len - embed - 0.35)
		rec.smoke.position.z = rec.steam.position.z + 0.2

	var speed := 14.0
	var severity := _breach_severity(speed)
	var opened := _punch_structure(base, n, fwd, v.half_wid * 2.0, v.height, speed)
	opened["center"] = base            # the scar belongs around the vehicle
	_add_scar(base, n, v.half_wid * 2.0, v.height, severity, speed, opened, rec, true)
	_spawn_debris(rec, base + n * 0.9 + Vector3.UP * 0.6, n * 2.0, 0.8, ground, true)

	_arm_door(rec, address, null, base, n)

	var mid := base + Vector3.UP * 0.9
	var out := n * 2.5
	var info := {
		"pos": Vector3(wall.x + out.x, _ground_y(rec, wall.x + out.x, wall.z + out.z), wall.z + out.z), "wall_pos": mid, "wall_normal": n,
		"address": address, "vehicle": v, "breached": opened["breached"], "desc": desc, "index": site,
	}
	building_impact_occurred.emit({
		"pos": mid, "normal": n, "speed_mps": speed, "severity": severity, "engine9": false, "breached": opened["breached"], "address": address,
	})
	mvc_scene_spawned.emit(info)
	return info


func _paint_curve(rec: CrashRecord, from: Vector3, from_dir: Vector3, to: Vector3, to_dir: Vector3) -> void:
	## Skid marks along a curve that leaves the lane heading from_dir and arrives heading to_dir.
	if rec.skid == null:
		_make_skid(rec)
	var reach := from.distance_to(to) * 0.45
	var c1 := from + from_dir * reach
	var c2 := to - to_dir * reach
	rec.wheel_last = _wheel_points(rec.v, from, atan2(-from_dir.x, -from_dir.z))
	var steps := clampi(int(from.distance_to(to) / 0.45), 8, 90)
	var prev := 0.0
	var last := from
	for i in range(1, steps + 1):
		var t := float(i) / float(steps)
		var p := from.bezier_interpolate(c1, c2, to, t)
		var d := p - last
		var a := minf(t * 3.0, 1.0) * 0.85
		_rubber_step(rec, _wheel_points(rec.v, p, atan2(-d.x, -d.z)), prev, a)
		prev = a
		last = p
	rec.skid.commit()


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
	var oily := puff.duplicate() as StandardMaterial3D
	oily.albedo_texture = _wisp_texture()
	_smoke_mesh = QuadMesh.new()
	_smoke_mesh.size = Vector2.ONE
	_smoke_mesh.material = oily
	_build_breach_resources()

	_door_mat = StandardMaterial3D.new()
	_door_mat.vertex_color_use_as_albedo = true
	_door_mat.vertex_color_is_srgb = true
	_door_mat.metallic = 0.40
	_door_mat.roughness = 0.20
	_door_mat.clearcoat_enabled = true
	_door_mat.clearcoat = 0.8
	_door_mat.clearcoat_roughness = 0.08
	if _sparks == null:
		var hot := StandardMaterial3D.new()
		hot.albedo_color = Color(0.0, 0.0, 0.0)
		hot.emission_enabled = true
		hot.emission = Color(1.0, 0.42, 0.06)
		hot.emission_energy_multiplier = 7.0
		var chip := BoxMesh.new()
		chip.size = Vector3(0.0045, 0.0045, 0.045)
		chip.material = hot
		_sparks = SparkPool.new()
		_sparks.name = "SpreaderSparks"
		_sparks.build(SPARK_COUNT, chip)
		add_child(_sparks)


## Round soft puff with its alpha torn into wisps by fractal noise.
func _wisp_texture() -> ImageTexture:
	const SIZE := 96
	var noise := FastNoiseLite.new()
	noise.seed = 34
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.fractal_type = FastNoiseLite.FRACTAL_FBM
	noise.fractal_octaves = 4
	noise.frequency = 0.034
	var img := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RGBA8)
	for y in range(SIZE):
		for x in range(SIZE):
			var r := Vector2(x + 0.5, y + 0.5).distance_to(Vector2.ONE * SIZE * 0.5) / (SIZE * 0.5)
			var n := 0.5 + 0.5 * noise.get_noise_2d(x, y)
			var a := (1.0 - smoothstep(0.0, 1.0, r)) * smoothstep(0.28, 0.72, n - 0.18 * r)
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, a))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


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
	rec.smoke = _plume(18, 4.0, Color(0.24, 0.25, 0.27, 0.24), Vector2(1.0, 2.8), Vector2(0.9, 1.9))
	rec.smoke.mesh = _smoke_mesh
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
	var hiss_rng := rng.state
	out["structure"] = _render_structure(rng, rings)
	rng.state = hiss_rng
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


func _render_structure(rng: RandomNumberGenerator, rings: Array) -> PackedVector2Array:
	## A wall giving way: sub-bass thud & masonry crunch, snapping studs, a little glass, then falling brick.
	var bursts: Array = [[0.0, 0.13, 2.6, 0.05], [0.0, 0.025, 1.0, 0.35], [0.05, 0.26, 2.0, 0.035]]
	for i in range(9):
		bursts.append([rng.randf_range(0.03, 0.5), rng.randf_range(0.003, 0.012), rng.randf_range(0.4, 0.9), 0.8])
	for i in range(34):
		var t := rng.randf_range(0.3, 1.75)
		bursts.append([t, rng.randf_range(0.006, 0.03), rng.randf_range(0.25, 0.8) * (1.0 - t * 0.42), rng.randf_range(0.10, 0.32)])
	var tones: Array = [[31.0, 4.5, 1.3, 0.0], [46.0, 6.0, 1.1, 0.0], [63.0, 8.0, 0.8, 0.01], [88.0, 11.0, 0.45, 0.02]]
	for i in range(7):
		tones.append([rng.randf_range(170.0, 430.0), rng.randf_range(20.0, 36.0), rng.randf_range(0.12, 0.3), rng.randf_range(0.02, 0.4)])
	for r: Array in rings.slice(0, 12):
		tones.append([r[0], r[1], float(r[2]) * 0.5, float(r[3]) + 0.05])
	return _render(rng, 1.9, bursts, tones)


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
