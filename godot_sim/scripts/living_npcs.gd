class_name LivingCityNPCManager
extends Node3D
## V8 LIVING PORTLAND SIDEWALKS: 48 pedestrians, joggers, dog-walkers & transit riders
##   - Patrols follow the real sidewalk strips beside the curved OSM centerlines (Chavez center +/- 9.45 m) and the
##     real Laurelhurst Park footpaths. Boots are snapped to the rendered concrete, DEM + 0.16 m as fallback.
##   - Patrols never cross a street carrying AI traffic, nor Station 9's bay apron.
##   - Walkers sidestep poles, hydrants, signs & trees, and keep right when passing each other.
##   - Dogs are optional: without the dog GLBs, the dog-walkers simply walk alone.
##   - Every NPC is an AnimatableBody3D cylinder on Layer 5 (collision_layer = 16).

const NPC_LAYER := 16
const CULL_DIST := 220.0
const FAR_UPDATE_DIST := 260.0
const DEM_RISE := 0.16
const INSTANCES_JSON := "res://data/sim_v4_instances.json"
const BUILDING_MARGIN := 0.55         # shoulder room kept between a patrol line and any wall
const MAX_CURB_SHIFT := 1.2           # how far a patrol may squeeze toward the curb to pass a building
const MIN_PATROL_LEN := 36.0

const PED_MODELS := [
	"res://assets_v4/npc_woman_puffer.glb",
	"res://assets_v4/npc_man_beanie.glb",
	"res://assets_v4/npc_woman_sweater.glb",
	"res://assets_v4/npc_man_jeans.glb",
]
const DOG_MODELS := [
	"res://assets_v4/dog_golden_retriever.glb",
	"res://assets_v4/dog_labrador_black.glb",
]

const DOG_AHEAD := 0.75
const DOG_RIGHT := 0.55
const DOG_HEIGHT := 0.62

enum Kind { WALKER, DOG_WALKER, JOGGER, WAITING }

## Sidewalk patrols: [street, axis (0 = x, 1 = z), from, to, offset right of travel direction, walkers, dog-walkers].
## Chavez's centerline runs north->south, so +offset is the WEST sidewalk; Hawthorne & Belmont run west->east, so
## +offset is the SOUTH sidewalk. Ranges break at Stark (z=-961), Belmont (-650), Hawthorne (-158) & Chavez itself.
const SIDEWALK_PATROLS := [
	["chavez", 1, -1118.0, -978.0, 9.45, 1, 0],
	["chavez", 1, -940.0, -674.0, 9.45, 1, 0],
	["chavez", 1, -626.0, -184.0, 9.45, 1, 1],
	["chavez", 1, -136.0, 320.0, 9.45, 4, 2],
	["chavez", 1, -1118.0, -978.0, -9.45, 0, 1],
	["chavez", 1, -940.0, -674.0, -9.45, 1, 0],
	["chavez", 1, -632.0, -184.0, -9.45, 1, 0],
	["chavez", 1, -136.0, -20.0, -9.45, 2, 1],     # stops north of the Station 9 apron...
	["chavez", 1, 19.0, 320.0, -9.45, 3, 1],       # ...and resumes south of it
	["hawthorne", 0, -560.0, -62.0, 8.49, 2, 0],
	["hawthorne", 0, -560.0, -62.0, -8.49, 1, 1],
	["hawthorne", 0, -14.0, 300.0, 8.49, 1, 1],
	["hawthorne", 0, -14.0, 300.0, -8.49, 2, 0],
	["belmont", 0, -540.0, -102.0, 8.49, 1, 1],
	["belmont", 0, -540.0, -102.0, -8.49, 2, 0],
	["belmont", 0, 14.0, 380.0, 7.69, 1, 0],
	["belmont", 0, 14.0, 380.0, -7.69, 1, 0],
]

## Real OSM footpaths inside Laurelhurst Park: [points, walkers, dog-walkers, joggers].
const PARK_PATROLS := [
	[[[-88, -1129], [-89, -1124], [-88, -1116], [-86, -1109], [-80, -1099], [-76, -1092], [-80, -1087], [-93, -1089], [-108, -1090], [-130, -1088], [-132, -1072], [-132, -1056], [-134, -1052], [-142, -1043], [-150, -1034], [-156, -1027], [-160, -1017], [-161, -1008], [-161, -997], [-160, -989], [-157, -984], [-151, -981], [-149, -976]], 2, 2, 1],
	[[[-97, -1228], [-106, -1218], [-121, -1201], [-131, -1190], [-144, -1176], [-157, -1165], [-170, -1160], [-184, -1154], [-197, -1144], [-216, -1135], [-229, -1129]], 1, 1, 3],
]

## Riders at real TriMet stops: [street, axis, coordinate along the street, offset, facing]. facing: "curb" watches
## for the bus, "+"/"-" turns along the street so a pair of riders chats face to face.
const BUS_STOP_RIDERS := [
	["chavez", 1, 125.0, -8.45, "+"],
	["chavez", 1, 126.3, -8.45, "-"],
	["chavez", 1, 120.3, 8.45, "curb"],
	["chavez", 1, -127.5, -8.45, "curb"],
]


class CityNPC:
	var kind: Kind = Kind.WALKER
	var body: AnimatableBody3D
	var pivot: Node3D
	var path: TrafficManager.LanePath
	var dodge: PackedFloat32Array           # per path point sidestep around street furniture
	var others: Array = []                  # every CityNPC sharing this sidewalk (including self)
	var s: float = 0.0
	var heading: int = 1                    # +1 / -1 along the path
	var speed: float = 1.4
	var cur_speed: float = 0.0
	var yaw: float = 0.0
	var lat: float = 0.0                    # metres right of the path line, relative to PATH direction
	var lat_target: float = 0.0
	var phase: float = 0.0
	var step_len: float = 0.72
	var bob: float = 0.045
	var paused: bool = false
	var home_yaw: float = 0.0
	var dog: Node3D
	var leash: MeshInstance3D
	var dog_neck: Vector3 = Vector3.ZERO    # collar position in dog space
	var hand: Vector3 = Vector3.ZERO


var world_data: WorldData
var engine9_ref: Engine9Controller
var npcs: Array[CityNPC] = []

var _probe: TrafficManager.SurfaceProbe
var _obstacles: PackedVector2Array = PackedVector2Array()
var _buildings: Array = []            # [centre: Vector2, half extents: Vector2, yaw, bounding radius]
var _ped_scenes: Array[PackedScene] = []
var _dog_specs: Array[Dictionary] = []
var _leash_mesh: CylinderMesh
var _rng := RandomNumberGenerator.new()
var _tick: int = 0
var _time: float = 0.0
var _model_i: int = 0
var _dog_i: int = 0


func spawn_living_npcs(wd: WorldData, e9: Engine9Controller = null) -> void:
	world_data = wd
	engine9_ref = e9
	if world_data == null:
		return
	_rng.seed = 39091706
	for p: String in PED_MODELS:
		if ResourceLoader.exists(p):
			var sc := load(p) as PackedScene
			if sc != null:
				_ped_scenes.append(sc)
	if _ped_scenes.is_empty():
		push_warning("LivingCityNPCManager: no pedestrian models available")
		return
	_load_dogs()
	_load_obstacles()
	_probe = TrafficManager.SurfaceProbe.new()
	_probe.add_glb("res://assets_v4/pbot_sidewalks_v4.glb")
	_probe.add_glb("res://assets_v4/roads_v7_seamless.glb")

	for row: Array in SIDEWALK_PATROLS:
		var center := _slice(TrafficManager.corridor_centerline(row[0], 1.5), row[1], row[2], row[3])
		_spawn_patrol(center, float(row[4]), row[5], row[6], 0, row[0] == "chavez")
	for row: Array in PARK_PATROLS:
		_spawn_patrol(TrafficManager.LanePath.smooth_centerline(row[0] as Array, 1.5), 0.0, row[1], row[2], row[3], false)
	for row: Array in BUS_STOP_RIDERS:
		_spawn_rider(row)

	_probe = null
	_obstacles.clear()
	_buildings.clear()
	for n in npcs:
		_animate(n, 0.0)


# --- Assets -----------------------------------------------------------------------------------------------------

func _load_dogs() -> void:
	_leash_mesh = CylinderMesh.new()
	_leash_mesh.top_radius = 0.007
	_leash_mesh.bottom_radius = 0.007
	_leash_mesh.height = 1.0
	_leash_mesh.radial_segments = 5
	_leash_mesh.rings = 1
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.05, 0.045, 0.05)
	mat.roughness = 0.8
	_leash_mesh.material = mat
	for p: String in DOG_MODELS:
		if not ResourceLoader.exists(p):
			continue
		var sc := load(p) as PackedScene
		if sc == null:
			continue
		var probe_inst := sc.instantiate() as Node3D
		if probe_inst == null:
			continue
		var ab := _tree_aabb(probe_inst, Transform3D.IDENTITY)
		probe_inst.free()
		if ab.size.y < 0.01:
			continue
		# Keep correctly sized dogs as authored; rescale anything that isn't retriever-sized.
		var k := 1.0 if ab.size.y > 0.5 and ab.size.y < 0.85 else DOG_HEIGHT / ab.size.y
		_dog_specs.append({"scene": sc, "scale": k, "drop": -ab.position.y * k,
			"neck": Vector3(0.0, ab.size.y * k * 0.70, -ab.size.z * k * 0.27)})


func _tree_aabb(n: Node, parent_xf: Transform3D) -> AABB:
	var xf := parent_xf
	if n is Node3D:
		xf = parent_xf * (n as Node3D).transform
	var out := AABB()
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		out = xf * (n as MeshInstance3D).mesh.get_aabb()
	for c in n.get_children():
		var sub := _tree_aabb(c, xf)
		if sub.has_surface():
			out = out.merge(sub) if out.has_surface() else sub
	return out


func _load_obstacles() -> void:
	## Trunks, poles, hydrants, signs & bike racks that stand on or near the sidewalk lines.
	if not FileAccess.file_exists(INSTANCES_JSON):
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(INSTANCES_JSON))
	if typeof(parsed) != TYPE_DICTIONARY:
		return
	var data: Dictionary = parsed
	for key: String in ["conifers", "broadleaves", "streetlights", "hydrants_3d", "signs_stop", "signs_speed20",
			"signs_pedbike", "signs_streetname", "bike_racks", "trimet_poles", "signal_gantries", "power_poles"]:
		for e: Variant in (data.get(key, []) as Array):
			if e is Array and (e as Array).size() >= 3:
				_obstacles.append(Vector2(float(e[0]), float(e[2])))
	# Building footprints [gx, gz, len_u, len_v, yaw, ...] around the patrolled streets.
	var zone := Rect2(-640.0, -1260.0, 1120.0, 1640.0)
	for key: String in ["building_obbs", "walkin_colliders"]:
		for e: Variant in (data.get(key, []) as Array):
			if e is Array and (e as Array).size() >= 5 and zone.has_point(Vector2(float(e[0]), float(e[1]))):
				var half := Vector2(float(e[2]), float(e[3])) * 0.5
				_buildings.append([Vector2(float(e[0]), float(e[1])), half, float(e[4]), half.length()])
	# Hand-placed hero props around Station 9 (see main.gd _populate_v5_solid_hero_props_and_npcs).
	var cx := world_data.chavez_x
	for q: Vector2 in [Vector2(cx - 9.0, -7.1), Vector2(cx - 9.0, -5.9), Vector2(cx - 8.6, -9.2), Vector2(cx - 8.4, 1.8), Vector2(cx - 8.6, 14.5), Vector2(cx + 8.8, -21.0)]:
		_obstacles.append(q)


# --- Spawning ---------------------------------------------------------------------------------------------------

func _slice(center: PackedVector2Array, axis: int, from: float, to: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for p in center:
		var c := p.x if axis == 0 else p.y
		if c >= from and c <= to:
			out.append(p)
	return out


func _bake_path(center: PackedVector2Array, off: float) -> TrafficManager.LanePath:
	var lp := TrafficManager.LanePath.make_open(center, off)
	lp.drape(world_data, _probe, 0.005, DEM_RISE)
	return lp


func _bake_dodge(path: TrafficManager.LanePath) -> PackedFloat32Array:
	## Sideways offset that clears each nearby obstacle by ~0.75 m, eased in and out over ~4 m.
	var n := path.pts.size()
	var out := PackedFloat32Array()
	out.resize(n)
	if n == 0:
		return out
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in path.pts:
		lo = lo.min(Vector2(p.x, p.z))
		hi = hi.max(Vector2(p.x, p.z))
	var box := Rect2(lo, hi - lo).grow(2.0)
	for o in _obstacles:
		if not box.has_point(o):
			continue
		var best := -1
		var best_d := 0.75 * 0.75
		for i in range(n):
			var d2 := Vector2(path.pts[i].x, path.pts[i].z).distance_squared_to(o)
			if d2 < best_d + 0.6:
				var side := (o - Vector2(path.pts[i].x, path.pts[i].z)).dot(Vector2(-path.dirs[i].y, path.dirs[i].x))
				if side * side < best_d and (best < 0 or d2 < Vector2(path.pts[best].x, path.pts[best].z).distance_squared_to(o)):
					best = i
		if best < 0:
			continue
		var rt := Vector2(-path.dirs[best].y, path.dirs[best].x)
		var o_side := (o - Vector2(path.pts[best].x, path.pts[best].z)).dot(rt)
		var want := o_side - 0.75 if o_side >= 0.0 else o_side + 0.75
		for i in range(maxi(0, best - 5), mini(n, best + 6)):
			var w := 1.0 - smoothstep(1.2, 5.0, absf(path.cum[i] - path.cum[best]))
			if absf(want * w) > absf(out[i]):
				out[i] = want * w
	return out


func _curb_shift(path: TrafficManager.LanePath, curb_side: float) -> PackedFloat32Array:
	## Per-point sidestep toward the curb that clears every building footprint; NAN where nothing clears it.
	var n := path.pts.size()
	var raw := PackedFloat32Array()
	raw.resize(n)
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in path.pts:
		lo = lo.min(Vector2(p.x, p.z))
		hi = hi.max(Vector2(p.x, p.z))
	var box := Rect2(lo, hi - lo)
	var near: Array = []
	for b: Array in _buildings:
		if box.grow(float(b[3]) + 2.0).has_point(b[0]):
			near.append(b)
	for i in range(n):
		var p := Vector2(path.pts[i].x, path.pts[i].z)
		var rt := Vector2(-path.dirs[i].y, path.dirs[i].x) * curb_side
		raw[i] = NAN
		var sh := 0.0
		while sh <= MAX_CURB_SHIFT + 0.01:
			if not _in_building(p + rt * sh, near):
				raw[i] = sh * curb_side
				break
			sh += 0.3
	# Hold the shift for ~3 m either side of a building corner, then ease it.
	var out := raw.duplicate()
	for i in range(n):
		if is_nan(raw[i]):
			continue
		for k in range(maxi(0, i - 2), mini(n, i + 3)):
			if not is_nan(raw[k]) and absf(raw[k]) > absf(out[i]):
				out[i] = raw[k]
	for _pass in range(2):
		var src := out.duplicate()
		for i in range(1, n - 1):
			if not (is_nan(src[i - 1]) or is_nan(src[i]) or is_nan(src[i + 1])):
				out[i] = src[i - 1] * 0.25 + src[i] * 0.5 + src[i + 1] * 0.25
	return out


func _in_building(p: Vector2, near: Array) -> bool:
	for b: Array in near:
		var rel: Vector2 = p - (b[0] as Vector2)
		var reach: float = float(b[3]) + BUILDING_MARGIN
		if rel.length_squared() > reach * reach:
			continue
		var q := rel.rotated(float(b[2]))
		var half: Vector2 = b[1]
		if absf(q.x) < half.x + BUILDING_MARGIN and absf(q.y) < half.y + BUILDING_MARGIN:
			return true
	return false


func _spawn_patrol(center: PackedVector2Array, off: float, walkers: int, dog_walkers: int, joggers: int, busy: bool) -> void:
	var total := walkers + dog_walkers + joggers
	if total == 0 or center.size() < 4:
		return
	# Split the block wherever a building closes the sidewalk completely.
	var curb_side := -signf(off) if off != 0.0 else 1.0
	var shift := _curb_shift(TrafficManager.LanePath.make_open(center, off), curb_side)
	var runs: Array = []    # [length, first index, last index, head count]
	var start := -1
	for i in range(center.size() + 1):
		var clear := i < center.size() and not is_nan(shift[i])
		if clear and start < 0:
			start = i
		elif not clear and start >= 0:
			var run_len := 0.0
			for k in range(start, i - 1):
				run_len += center[k].distance_to(center[k + 1])
			runs.append([run_len, start, i - 1, 0])
			start = -1
	if runs.is_empty():
		push_warning("LivingCityNPCManager: a sidewalk patrol is fully blocked by buildings")
		return
	runs.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	# Share the pedestrians out in proportion to stretch length.
	for _i in range(total):
		var pick: Array = runs[0]
		for r: Array in runs:
			if float(r[0]) >= MIN_PATROL_LEN and float(r[0]) / float(int(r[3]) + 1) > float(pick[0]) / float(int(pick[3]) + 1):
				pick = r
		pick[3] = int(pick[3]) + 1
	for r: Array in runs:
		var count: int = r[3]
		if count == 0:
			continue
		var dogs := mini(dog_walkers, int(ceil(float(count) * float(dog_walkers) / float(total))))
		var jogs := mini(joggers, count - dogs)
		var walks := count - dogs - jogs
		if walks > walkers:
			dogs += mini(walks - walkers, dog_walkers - dogs)
			walks = count - dogs - jogs
		total -= count
		walkers -= walks
		dog_walkers -= dogs
		joggers -= jogs
		_spawn_group(center.slice(r[1], int(r[2]) + 1), shift.slice(r[1], int(r[2]) + 1), off, walks, dogs, jogs, busy)


func _spawn_group(center: PackedVector2Array, shift: PackedFloat32Array, off: float, walkers: int, dog_walkers: int, joggers: int, busy: bool) -> void:
	var total := walkers + dog_walkers + joggers
	if center.size() < 4:
		return
	var path := _bake_path(center, off)
	var dodge := _bake_dodge(path)
	for i in range(dodge.size()):
		# Where a building already pushes us curbward, never let a pole push us back into the wall.
		dodge[i] = shift[i] if absf(shift[i]) > 0.05 else dodge[i]
	var group: Array = []
	var kinds: Array[Kind] = []
	for i in range(total):
		# Interleave so dog-walkers are spread out along the block.
		if dog_walkers > 0 and (i % 2 == 1 or total - i <= dog_walkers):
			kinds.append(Kind.DOG_WALKER)
			dog_walkers -= 1
		elif joggers > 0:
			kinds.append(Kind.JOGGER)
			joggers -= 1
		else:
			kinds.append(Kind.WALKER)
	for i in range(total):
		var n := _make_npc(kinds[i])
		n.path = path
		n.dodge = dodge
		n.others = group
		n.s = path.length * (float(i) + _rng.randf_range(0.25, 0.75)) / float(total)
		n.heading = 1 if (i + (1 if off > 0.0 else 0)) % 2 == 0 else -1
		if n.kind == Kind.JOGGER:
			n.speed = _rng.randf_range(2.7, 3.2)
			n.step_len = 1.05
			n.bob = 0.06
		else:
			n.speed = _rng.randf_range(1.25, 1.65 if not busy else 1.55)
		n.cur_speed = n.speed
		n.lat_target = _keep_right(n, false)
		n.lat = n.lat_target
		n.yaw = _travel_yaw(n)
		group.append(n)


func _spawn_rider(row: Array) -> void:
	var axis: int = row[1]
	var at: float = row[2]
	var center := _slice(TrafficManager.corridor_centerline(row[0], 1.0), axis, at - 6.0, at + 6.0)
	if center.size() < 4:
		return
	var path := _bake_path(center, float(row[3]))
	var n := _make_npc(Kind.WAITING)
	n.path = path
	n.dodge = PackedFloat32Array()
	n.dodge.resize(path.pts.size())
	var best := INF
	for i in range(path.pts.size()):
		var c := path.pts[i].x if axis == 0 else path.pts[i].z
		if absf(c - at) < best:
			best = absf(c - at)
			n.s = path.cum[i]
	var d := path.dir_at(n.s)
	match str(row[4]):
		"+": n.home_yaw = atan2(-d.x, -d.y)
		"-": n.home_yaw = atan2(d.x, d.y)
		_:
			var to_curb := Vector2(-d.y, d.x) * -signf(float(row[3]))
			n.home_yaw = atan2(-to_curb.x, -to_curb.y)
	n.yaw = n.home_yaw


func _make_npc(kind: Kind) -> CityNPC:
	var n := CityNPC.new()
	n.kind = kind
	n.phase = _rng.randf() * TAU
	var body := AnimatableBody3D.new()
	body.name = "NPC_%s_%d" % [Kind.keys()[kind], npcs.size()]
	body.sync_to_physics = false
	body.collision_layer = NPC_LAYER
	body.collision_mask = 0
	var cyl := CylinderShape3D.new()
	cyl.radius = 0.30
	cyl.height = 1.75
	var cs := CollisionShape3D.new()
	cs.shape = cyl
	cs.position.y = 0.875
	body.add_child(cs)
	n.pivot = Node3D.new()
	n.pivot.name = "Gait"
	body.add_child(n.pivot)
	var vis := _ped_scenes[_model_i % _ped_scenes.size()].instantiate() as Node3D
	_model_i += 1
	# Slight height variation so four models don't read as clones.
	vis.scale = Vector3.ONE * _rng.randf_range(0.96, 1.04)
	_apply_cull_dist(vis, CULL_DIST)
	n.pivot.add_child(vis)
	n.body = body
	if kind == Kind.DOG_WALKER and not _dog_specs.is_empty():
		_attach_dog(n)
	add_child(body)
	npcs.append(n)
	return n


func _attach_dog(n: CityNPC) -> void:
	var spec := _dog_specs[_dog_i % _dog_specs.size()]
	_dog_i += 1
	var k: float = spec["scale"]
	n.dog = Node3D.new()
	n.dog.name = "Dog"
	var vis := (spec["scene"] as PackedScene).instantiate() as Node3D
	vis.scale *= k
	vis.position.y += float(spec["drop"])
	_apply_cull_dist(vis, CULL_DIST)
	n.dog.add_child(vis)
	n.dog_neck = spec["neck"]
	n.hand = Vector3(0.27, 0.86, -0.06)
	n.body.add_child(n.dog)
	n.leash = MeshInstance3D.new()
	n.leash.name = "Leash"
	n.leash.mesh = _leash_mesh
	n.leash.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	n.leash.visibility_range_end = 90.0
	n.body.add_child(n.leash)


func _apply_cull_dist(node: Node, dist: float) -> void:
	if node is GeometryInstance3D:
		(node as GeometryInstance3D).visibility_range_end = dist
	for c in node.get_children():
		_apply_cull_dist(c, dist)


# --- Walking ----------------------------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if npcs.is_empty():
		return
	_tick += 1
	_time += delta
	var cam := get_viewport().get_camera_3d()
	var eye := cam.global_position if cam != null else Vector3.ZERO
	for i in range(npcs.size()):
		var n := npcs[i]
		var dt := delta
		# Beyond the draw distance nobody can see the gait: advance every 6th tick with the accumulated time.
		if cam != null and n.body.position.distance_squared_to(eye) > FAR_UPDATE_DIST * FAR_UPDATE_DIST:
			if (i + _tick) % 6 != 0:
				continue
			dt = delta * 6.0
		if n.kind != Kind.WAITING:
			if (i + _tick) % 6 == 0:
				_look_around(n)
			_walk(n, dt)
		_animate(n, dt)


func _travel_yaw(n: CityNPC) -> float:
	var d := n.path.dir_at(n.s) * float(n.heading)
	return atan2(-d.x, -d.y)


func _keep_right(n: CityNPC, passing: bool) -> float:
	## Sideways target relative to the PATH direction (hence * heading). Dog-walkers normally hold the middle, because
	## their dog trots 0.55 m to the right, and only move over while someone is passing.
	var side := 0.36
	if n.kind == Kind.DOG_WALKER:
		side = 0.34 if passing else 0.0
	return side * float(n.heading)


func _look_around(n: CityNPC) -> void:
	var passing := false
	var overtaking := false
	var oncoming := false
	var limit := n.speed
	for o: CityNPC in n.others:
		if o == n:
			continue
		var ahead := (o.s - n.s) * float(n.heading)
		if o.heading != n.heading:
			if ahead > -2.0 and ahead < 14.0:
				oncoming = true
				passing = passing or ahead < 7.0
			continue
		if absf(ahead) < 7.0:
			passing = true
		if ahead > -1.6 and ahead < 6.0 and o.speed < n.speed - 0.6:
			overtaking = true    # jogger coming up behind a walker
		if ahead > 0.0 and ahead < 7.0 and absf(o.lat - n.lat) < 0.6:
			# Fall in behind slower walkers, leaving room for our own dog in front.
			var room := ahead - (2.0 if n.dog != null else 1.3)
			limit = minf(limit, maxf(o.cur_speed + room * 0.6, 0.0))
	n.lat_target = _keep_right(n, passing)
	if overtaking and not oncoming:
		n.lat_target = -0.40 * float(n.heading)
	n.paused = _engine9_in_the_way(n)
	n.cur_speed = 0.0 if n.paused else move_toward(n.cur_speed, limit, 0.35)


func _engine9_in_the_way(n: CityNPC) -> bool:
	if engine9_ref == null:
		return false
	var e9 := engine9_ref
	var rel := n.body.global_position - e9.global_position
	if rel.length_squared() > 40.0 * 40.0:
		return false
	var b := e9.global_transform.basis
	var fwd := rel.dot(-b.z.normalized())
	var side := absf(rel.dot(b.x.normalized()))
	var spd := e9.speed_mps
	if absf(spd) > 0.4:
		# Rolling: freeze if we stand in, or are about to step into, the ~2.5 s swept path.
		var reach_f := 6.5 + maxf(spd, 0.0) * 2.5
		var reach_b := 6.5 + maxf(-spd, 0.0) * 2.5
		return side < 3.6 and fwd < reach_f and fwd > -reach_b
	# Parked across the sidewalk: turn back instead of walking through the bumper.
	var d := n.path.dir_at(n.s) * float(n.heading)
	var probe := rel + Vector3(d.x, 0.0, d.y) * 1.6
	if absf(probe.dot(-b.z.normalized())) < 5.3 and absf(probe.dot(b.x.normalized())) < 1.9:
		var away := rel - Vector3(d.x, 0.0, d.y) * 1.6
		if away.length_squared() > probe.length_squared():
			n.heading = -n.heading
	return false


func _walk(n: CityNPC, dt: float) -> void:
	var want := _travel_yaw(n)
	var err := wrapf(want - n.yaw, -PI, PI)
	n.yaw = wrapf(n.yaw + clampf(err, -2.6 * dt, 2.6 * dt), -PI, PI)
	# Slow to a pivot while turning around, then stride off again.
	var stride := n.cur_speed * clampf(cos(err), 0.0, 1.0)
	n.s += stride * dt * float(n.heading)
	n.phase = fposmod(n.phase + stride * dt * PI / n.step_len, TAU * 64.0)
	n.lat = move_toward(n.lat, n.lat_target, 0.55 * dt * clampf(stride, 0.0, 1.0))
	if n.s >= n.path.length - 0.6 and n.heading > 0:
		n.heading = -1
		n.lat_target = _keep_right(n, false)
	elif n.s <= 0.6 and n.heading < 0:
		n.heading = 1
		n.lat_target = _keep_right(n, false)
	n.s = clampf(n.s, 0.0, n.path.length)


func _animate(n: CityNPC, _dt: float) -> void:
	var p := n.path.pos_at(n.s)
	var d := n.path.dir_at(n.s)
	var i := n.path.seg_at(n.s)
	var side := n.lat + lerpf(n.dodge[i], n.dodge[mini(i + 1, n.dodge.size() - 1)], n.path._seg_t(i, n.s))
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), Vector3(p.x - d.y * side, p.y, p.z + d.x * side))

	if n.kind == Kind.WAITING:
		# Breathing, slow weight shift & glances up the street.
		var t := _time + n.phase
		n.pivot.position.y = 0.0
		n.pivot.scale = Vector3(1.0, 1.0 + sin(t * 1.5) * 0.0035, 1.0)
		n.pivot.rotation = Vector3(0.0, sin(t * 0.42) * 0.16 + sin(t * 0.17) * 0.12, sin(t * 0.6) * 0.012)
		return

	var gait := clampf(n.cur_speed / maxf(n.speed, 0.1), 0.0, 1.0)
	n.pivot.position.y = absf(sin(n.phase)) * n.bob * gait
	n.pivot.rotation = Vector3(-0.05 if n.kind == Kind.JOGGER else 0.0, 0.0, sin(n.phase) * 0.032 * gait)
	if n.dog != null:
		_animate_dog(n, p, gait)


func _animate_dog(n: CityNPC, p: Vector3, gait: float) -> void:
	var trot := n.phase * 1.9
	var wag := sin(_time * 9.0 + n.phase) * 0.07
	# Follow the slope of the sidewalk under the dog instead of the walker's height.
	var facing := Vector2(-sin(n.yaw), -cos(n.yaw)).dot(n.path.dir_at(n.s))
	var ground := n.path.pos_at(n.s + DOG_AHEAD * facing).y - p.y
	n.dog.position = Vector3(DOG_RIGHT, ground + absf(sin(trot)) * 0.035 * gait, -DOG_AHEAD + sin(n.phase * 0.31) * 0.05)
	n.dog.rotation = Vector3(sin(trot) * 0.03 * gait, wag, sin(trot) * 0.025 * gait)
	# Taut leash from the walker's hand to the collar.
	var a := n.pivot.transform * n.hand
	var c := n.dog.transform * n.dog_neck
	var span := c - a
	var len_m := maxf(span.length(), 0.05)
	var up := span / len_m
	var x := up.cross(Vector3.FORWARD if absf(up.z) < 0.9 else Vector3.RIGHT).normalized()
	n.leash.transform = Transform3D(Basis(x, up * len_m, x.cross(up)), (a + c) * 0.5)
