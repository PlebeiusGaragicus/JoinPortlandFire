class_name DestructibleStructureManager
extends Node3D
## V10-C DESTRUCTIBLE STRUCTURE: pull ceilings, open walls, force doors, break glass, burn joists down.
##
## activate_building_near() turns one real building into a layered assembly fitted to its footprint:
##   ceiling  drywall tiles > 2x8 joists, pink batts, Romex > attic void with rafters and roof deck
##   walls    drywall both faces > 2x6 studs, plates, batts, Romex (0.18 m overall)
##   openings a forceable entry door, one interior door, breakable window panes
##
## Walk-in houses keep their rooms and furniture: the partitions drawn by DetailedBuildingInteriors are
## swapped for breakable ones in the same place, and the real window panes are swapped for breakable panes.
## Every other building is a solid block in the base world, so a fire compartment is opened behind the
## facade nearest to the incident.
##
## V11: outside walls break too. Tools knock walk-through holes in them, punch_vehicle_breach() opens a crater, and a
## swing at any building that is not active yet activates it on contact.
##
## V12: boards, framing and doors share charred_surface_v12.gdshader. Fire heat chars them and lights the cracks;
## cool_surface_at() puts the embers out and leaves wet, steaming char that is slow to burn again.
##
## Static pieces are MultiMesh instances (about 15 draws per building). Each breakable piece also owns a
## StaticBody3D on layer 2 with the metadata "destructible_kind", "destructible_id" and "building_id".

signal ceiling_pulled(world_pos: Vector3, building_id: String)
signal wall_breached(world_pos: Vector3, building_id: String)
signal door_forced(world_pos: Vector3, building_id: String)
signal window_shattered(world_pos: Vector3, building_id: String)
signal structure_collapsed(world_pos: Vector3, building_id: String)

const MAX_DEBRIS: int = 64
const DEBRIS_LIFE: float = 25.0
const DEBRIS_FADE: float = 2.0
const DEBRIS_SOFT_CAP: int = 54          # above this the oldest pieces start fading early
const MAX_BUILDINGS: int = 4             # training house + current incident + two the crew is breaking into
const MAX_ACTIVATION_DIST: float = 60.0
const TRAINING_HOUSE := Vector3(-57.5, 48.8, 6.3)   # 1713 SE 39th Ave, across Chavez from Station 9

const LAYER_FLOOR: int = 1
const LAYER_WALL: int = 2
const LAYER_DEBRIS: int = 32             # not in the player's mask, so rubble never traps the player
const RENDER_LAYER: int = 8              # drawn by the player, cab and chase cameras; skipped by mirrors

const CEILING_HEIGHT: float = 2.65
const TILE: float = 1.2
const TILE_T: float = 0.04
const JOIST_W: float = 0.038
const JOIST_D: float = 0.184
const JOIST_OC: float = 0.6
const ATTIC_VOID: float = 1.1
const SHELL_T: float = 0.24
const WALL_T: float = 0.18
const BOARD_T: float = 0.02
const STUD_D: float = 0.14
const STUD_BAY: float = 1.1              # one panel spans two stud spaces, 0.55 m on centre
const PANEL_SPLIT: float = 1.25
const DOOR_H: float = 2.08
const OPEN_AT: float = 0.35              # a board lets go once its integrity is this low

const HEAT_TICK: float = 0.2
const CHAR_CELL: float = 0.3              # resolution of the scorch map painted on boards and trim
const HEAT_RADIUS: float = 2.6
const CHAR_RATE: float = 0.05            # per second at intensity 1 right at the flame
const BURN_RATE: float = 0.05
const SAG_TIME: float = 1.5

const CHAR_SHADER := "res://shaders/charred_surface_v12.gdshader"
const EMBER_RATE: float = 0.22           # per second at intensity 1 right at the flame
const EMBER_FADE: float = 0.030          # share lost per second once the fire has moved on
const DRY_RATE: float = 0.012            # wetness lost per second
const WET_RADIUS: float = 1.5            # what one hose impact soaks
const WET_GAIN: float = 1.3              # per unit of water_power at the impact point
const EMBER_QUENCH: float = 1.9
const WET_SHIELD: float = 0.85           # share of the heat that soaked material shrugs off
const SURFACE_TICK: float = 0.25

const HOOK_TOOLS: Array[String] = ["pike_pole", "ny_hook"]     # raised into ceilings, pass between studs
const MIN_BOX: float = 0.05              # no collision box is ever thinner than this on any axis
const BREACH_TOOLS: Array[String] = ["ny_hook", "pike_pole", "fire_axe", "flathead_axe", "halligan"]
const NY_HOOK_EXTRA_REACH: float = 0.35
const AUTO_ACTIVATE_DIST: float = 12.0   # operator to building
const STRIKE_GAP: float = 1.5            # the blow itself must land this close to the footprint
const SHELL_TOUGHNESS: float = 0.55      # siding, sheathing and studs against bare drywall
const SHELL_CELL: float = 1.1
const VEHICLE_ACTIVATION_DIST: float = 28.0
const VEHICLE_BREACH_MIN_MPS: float = 8.0

enum Kind { CEILING, WALL, STUD, DOOR, WINDOW }
const KIND_NAMES: Array[String] = ["ceiling", "wall", "stud", "door", "window"]

## Damage range per tool and kind, in Kind order.
const TOOLS: Dictionary = {
	"pike_pole":    [Vector2(0.65, 1.0), Vector2(0.30, 0.45), Vector2(0.0, 0.05), Vector2(0.04, 0.08), Vector2(1.0, 1.0)],
	"ny_hook":      [Vector2(0.85, 1.30), Vector2(0.39, 0.585), Vector2(0.0, 0.05), Vector2(0.45, 0.75), Vector2(1.0, 1.0)],
	"fire_axe":     [Vector2(0.35, 0.50), Vector2(0.55, 0.85), Vector2(0.45, 0.65), Vector2(0.38, 0.55), Vector2(1.0, 1.0)],
	"flathead_axe": [Vector2(0.30, 0.45), Vector2(0.55, 0.80), Vector2(0.40, 0.60), Vector2(0.38, 0.55), Vector2(1.0, 1.0)],
	"halligan":     [Vector2(0.35, 0.50), Vector2(0.55, 0.75), Vector2(0.10, 0.20), Vector2(0.60, 1.0), Vector2(1.0, 1.0)],
}
const OTHER_TOOL: Array = [Vector2(0.10, 0.20), Vector2(0.10, 0.20), Vector2(0.0, 0.0), Vector2(0.05, 0.10), Vector2(0.5, 1.0)]

const DEBRIS_GLB: Dictionary = {
	"drywall": "res://assets_v4/debris_drywall_chunk.glb",
	"joist": "res://assets_v4/debris_charred_joist.glb",
	"batt": "res://assets_v4/debris_insulation_batt.glb",
	"glass": "res://assets_v4/debris_glass_shard.glb",
}
## Collision box and mass per debris kind.
const DEBRIS_BODY: Dictionary = {
	"drywall": [Vector3(0.50, 0.035, 0.36), 3.0], "drywall_burnt": [Vector3(0.50, 0.035, 0.36), 2.2],
	"joist": [Vector3(0.88, 0.040, 0.13), 2.8], "batt": [Vector3(0.48, 0.13, 0.34), 0.5],
	"glass": [Vector3(0.20, 0.012, 0.11), 0.4], "splinter": [Vector3(0.34, 0.022, 0.04), 0.3],
	"masonry": [Vector3(0.26, 0.17, 0.20), 9.0], "timber": [Vector3(0.95, 0.04, 0.09), 3.2],
}

const SAMPLE_RATE: float = 22050.0
const SOUND_BUFFER: float = 3.0


## One breakable piece.
class Part:
	extends RefCounted
	var kind: int = 0
	var id: int = 0
	var asm: Assembly = null
	var pos: Vector3 = Vector3.ZERO          # centre, assembly space
	var basis: Basis = Basis.IDENTITY        # Z = outward face for walls, doors and windows
	var size: Vector3 = Vector3.ONE
	var integrity: float = 1.0
	var char_level: float = 0.0
	var opened: bool = false
	var collapsed: bool = false
	var frame_integrity: float = 1.0         # ceiling only: joists once they are exposed
	var sag: float = -1.0                    # >= 0 while coming down
	var level: int = 0
	var body: StaticBody3D = null
	var seed_f: float = 0.0
	var main: Array = []                     # [Batch, index] hidden when this piece opens
	var rim: Array = []                      # [Batch, index, Transform3D] shown when it opens
	var joists: Array = []                   # [Batch, index]
	var fill: Array = []                     # batts
	var wires: Array = []
	var joist_char: float = 0.0              # ceiling only: burned from the attic side
	var bay: Bay = null
	var hinge: Node3D = null
	var cell: int = -1                       # its place in the assembly's scorch map
	var mat: ShaderMaterial = null

	func world_pos() -> Vector3:
		return asm.global_transform * pos

	func world_normal() -> Vector3:
		return (asm.global_transform.basis * basis.z).normalized()

	## Distance from an assembly-space point to this box.
	func distance(p: Vector3) -> float:
		var q := basis.inverse() * (p - pos)
		var h := size * 0.5
		return (q - q.clamp(-h, h)).length()


## One panel-wide module of a stud wall.
class Bay:
	extends RefCounted
	var panels: Array[Part] = []
	var mid_stud: Part = null
	var fill: Array = []                     # [Batch, index, row]
	var wires: Array = []
	var full_rims: Array = []                # [outward normal, [Batch, index, Transform3D]] once a whole side is open

	func side_open(n: Vector3) -> bool:
		for p in panels:
			if p.basis.z.dot(n) > 0.9 and not p.opened:
				return false
		return true

	func is_clear() -> bool:
		for p in panels:
			if not p.opened:
				return false
		return true


## MultiMesh under construction, then a handle for editing single instances.
class Batch:
	extends RefCounted
	const HIDDEN := Transform3D(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO, Vector3(0.0, -50.0, 0.0))
	var xfs: Array[Transform3D] = []
	var custom: Array[Color] = []
	var mm: MultiMesh = null

	func add(xf: Transform3D, c: Color, shown: bool = true) -> int:
		xfs.append(xf if shown else HIDDEN)
		custom.append(c)
		return xfs.size() - 1

	func build(nm: String, mesh: Mesh, mat: Material, parent: Node3D, bounds: AABB, shadows: bool) -> void:
		if xfs.is_empty():
			return
		mm = MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_custom_data = true
		mm.mesh = mesh
		mm.instance_count = xfs.size()
		for i in range(xfs.size()):
			mm.set_instance_transform(i, xfs[i])
			mm.set_instance_custom_data(i, custom[i])
		var mmi := MultiMeshInstance3D.new()
		mmi.name = nm
		mmi.multimesh = mm
		mmi.material_override = mat
		mmi.layers = RENDER_LAYER
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.custom_aabb = bounds
		mmi.visibility_range_end = 110.0
		parent.add_child(mmi)

	func move(i: int, xf: Transform3D) -> void:
		if mm != null:
			mm.set_instance_transform(i, xf)

	func hide(i: int) -> void:
		move(i, HIDDEN)

	func set_burn(i: int, char_level: float, damage: float) -> void:
		var c := custom[i]
		c.r = char_level
		c.g = damage
		custom[i] = c
		if mm != null:
			mm.set_instance_custom_data(i, c)


## One activated building. Local space: origin at grade in the footprint centre, +Z = front.
class Assembly:
	extends Node3D
	var building_id: String = ""
	var label: String = ""
	var source: String = ""                  # "walkin" or "obb"
	var record: Array = []
	var half: Vector2 = Vector2.ONE          # half footprint (walk-in) or half compartment (obb)
	var walls: Array = []                    # [Vector2 a, Vector2 b] outline of the protected space
	var levels: Array[Dictionary] = []       # {"base", "floor", "ceil", "top"}
	var parts: Array[Part] = []
	var tiles: Array[Part] = []
	var windows: Array[Part] = []
	var doors: Array[Part] = []
	var grid: Dictionary = {}                # Vector2i -> Array[Part]
	var batches: Dictionary = {}
	var statics: StaticBody3D = null
	var floors: StaticBody3D = null
	var interior: RefCounted = null
	var saved_buffers: Dictionary = {}
	var saved_solids: Array[Dictionary] = []
	var scorch: PackedFloat32Array = PackedFloat32Array()   # char level at the ceiling, storeys stacked
	var scorch_size: Vector2i = Vector2i.ONE                # cells per storey
	var scorch_tex: ImageTexture = null                     # R char, G ember, B wet, each relative to its peak
	var ember: PackedFloat32Array = PackedFloat32Array()    # same layout as scorch
	var wet: PackedFloat32Array = PackedFloat32Array()
	var aged_at: float = 0.0                                # _clock when embers and wetness were last aged
	var surface_live: bool = false                          # something still glows, is wet or waits for upload
	var attic_dirty: bool = false
	var attic: Array = []                    # [Batch, index, scorch cell] rafters and roof deck
	var attic_scorch: PackedFloat32Array = PackedFloat32Array()
	var meshes: Array = []                   # MeshInstance3Ds with geometry removed for this building
	var outline: Array = []                  # outside walls of the whole building; `walls` may be one compartment
	var shell_hp: Dictionary = {}            # Vector3i(edge, cell along it, storey) -> integrity of the outside wall
	var breaches: Array[Dictionary] = []     # {"edge", "s", "w", "y0", "y1", "frame"} holes already in the outside walls
	var mats: Dictionary = {}                # this building's own copies of the scorched board materials
	var bounds: AABB = AABB()
	var used_at: int = 0


## Optional links. Left null, siblings of the right type are found automatically.
var world_root: Node = null
var streamer: CollisionStreamer = null
var detailed_interiors: DetailedBuildingInteriors = null
var dispatch_mgr: DispatchManager = null
var auto_activate_training_house: bool = true
var auto_activate_on_hit: bool = true        # a tool striking any other building opens it up
var sound_enabled: bool = true

var assemblies: Array[Assembly] = []
var active: Assembly = null

var _wd: WorldData = null
var _walkins: Array = []
var _obbs: Array = []
var _plans: Array = []
var _rng := RandomNumberGenerator.new()
var _next_id: int = 1
var _clock: float = 0.0
var _poll: float = 0.0
var _last_call: String = ""

var _mats: Dictionary = {}
var _meshes: Dictionary = {}
var _debris_mesh: Dictionary = {}            # kind -> [Mesh, scale-free local offset]
var _debris_mat: Dictionary = {}
var _debris_free: Array[RigidBody3D] = []
var _debris_live: Array[Dictionary] = []     # oldest first: {"body", "age"}
var _sagging: Array[Part] = []
var _heat: Dictionary = {}                   # Vector3i -> [position, dose], filling up
var _heat_queue: Array = []                  # the previous pool, worked off a few cells per frame
var _heat_step: int = 1
var _painted: Dictionary = {}
var _heat_t: float = 0.0
var _mesh_edits: Dictionary = {}             # instance id -> {"node", "original", "cuts": {building_id: Array}}
var _clouds: Array[GPUParticles3D] = []
var _embers: Array[GPUParticles3D] = []
var _cloud_i: int = 0
var _ember_i: int = 0
var _voices: Array[Dictionary] = []          # {"player", "until"}
var _voice_i: int = 0
var _sounds: Dictionary = {}                 # name -> PackedVector2Array
var _sound_task: int = -1


# ============================================================================== setup

func setup(wd: WorldData, instances_dict: Dictionary) -> void:
	name = "DestructibleStructureManager"
	_wd = wd
	_rng.seed = 909
	_walkins = instances_dict.get("walkin_colliders", [])
	_obbs = instances_dict.get("building_obbs", [])
	_find_links()
	_load_plans()
	_make_materials()
	_make_meshes()
	_load_debris()
	_make_particles()
	_make_voices()
	_sound_task = WorkerThreadPool.add_task(_bake_sounds)
	if auto_activate_training_house:
		activate_building_near(TRAINING_HOUSE, "1713 SE 39TH AVE")


func _exit_tree() -> void:
	_wait_for_sounds()


func _find_links() -> void:
	var host := get_parent()
	if host == null:
		return
	for n in host.get_children():
		if n is CollisionStreamer and streamer == null:
			streamer = n
		elif n is DetailedBuildingInteriors and detailed_interiors == null:
			detailed_interiors = n
		elif n is DispatchManager and dispatch_mgr == null:
			dispatch_mgr = n
	if world_root == null:
		world_root = host.get_node_or_null("Portland_FMA9_V5_World")


func _load_plans() -> void:
	for p: String in ["res://data/interior_floorplans.json",
			ProjectSettings.globalize_path("res://").path_join("../data/interior_floorplans.json").simplify_path()]:
		if not FileAccess.file_exists(p):
			continue
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(p))
		if typeof(parsed) == TYPE_DICTIONARY:
			_plans = (parsed as Dictionary).get("buildings", [])
			return


# ============================================================================== activation

## Builds the destructible assembly for the nearest real building. Calling it again for a building that is
## already active keeps its damage and just makes it the current one.
func activate_building_near(world_pos: Vector3, label: String = "") -> Dictionary:
	var near := _nearest_record(world_pos)
	var best: Array = near["record"]
	var best_dist: float = near["distance"]
	var is_walkin: bool = near["walkin"]
	if best.is_empty() or best_dist > MAX_ACTIVATION_DIST:
		return {"active": false, "reason": "no building within %d m" % int(MAX_ACTIVATION_DIST)}

	for a in assemblies:
		if is_same(a.record, best):
			_make_current(a)
			return _describe(a, best_dist, true)

	while assemblies.size() >= MAX_BUILDINGS:
		_release(_least_needed())

	var asm := Assembly.new()
	asm.record = best
	asm.label = label
	asm.source = "walkin" if is_walkin else "obb"
	var plan := _plan_for(best) if is_walkin else {}
	asm.building_id = str(plan.get("id", ""))
	if asm.building_id.is_empty():
		asm.building_id = "B_%d_%d" % [roundi(float(best[0])), roundi(float(best[1]))]
	if label.is_empty():
		asm.label = str(plan.get("address", asm.building_id))
	asm.name = "Destructible_" + asm.building_id.validate_node_name()
	add_child(asm)
	asm.statics = _body(asm, LAYER_WALL, "Shell")
	asm.floors = _body(asm, LAYER_FLOOR, "Floors")

	var partitions: Array = []
	if is_walkin:
		partitions = _fit_walkin(asm, plan)
	else:
		partitions = _fit_solid_building(asm, world_pos)
	for lv in range(asm.levels.size()):
		_build_ceiling(asm, lv)
	for w: Dictionary in partitions:
		_build_wall(asm, w)
	_detach_streamed_collider(asm)
	_finish(asm)
	assemblies.append(asm)
	_make_current(asm)
	return _describe(asm, best_dist, false)


## Nearest footprint to a point, without activating it. "record" is empty when nothing is close.
func _nearest_record(world_pos: Vector3, walkins_only: bool = false) -> Dictionary:
	var best: Array = []
	var best_score := INF
	var best_dist := INF
	var is_walkin := false
	for pass_i in range(1 if walkins_only else 2):
		for b: Array in (_walkins if pass_i == 0 else _obbs):
			var dx := world_pos.x - float(b[0])
			var dz := world_pos.z - float(b[1])
			if absf(dx) + absf(dz) > 400.0:
				continue
			var c := cos(float(b[4]))
			var s := sin(float(b[4]))
			var ex := maxf(absf(dx * c - dz * s) - float(b[2]) * 0.5, 0.0)
			var ez := maxf(absf(dx * s + dz * c) - float(b[3]) * 0.5, 0.0)
			var d := sqrt(ex * ex + ez * ez)
			var score := d + 0.001 * sqrt(dx * dx + dz * dz)     # inside two boxes: take the nearer centre
			if score < best_score and float(b[2]) >= 4.0 and float(b[3]) >= 4.0:
				best_score = score
				best_dist = d
				best = b
				is_walkin = pass_i == 0
	return {"record": best, "distance": best_dist, "walkin": is_walkin}


## For other systems: {"found", "distance_m", "center", "walkin"} of the nearest building. Activates nothing.
func nearest_building(world_pos: Vector3) -> Dictionary:
	var near := _nearest_record(world_pos)
	var r: Array = near["record"]
	if r.is_empty():
		return {"found": false, "distance_m": INF, "center": world_pos, "walkin": false}
	return {"found": true, "distance_m": near["distance"], "center": Vector3(float(r[0]), float(r[5]), float(r[1])), "walkin": near["walkin"]}


## Least recently used building, but never the one the viewer is standing at if another will do.
func _least_needed() -> Assembly:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	var best: Assembly = null
	var best_rank := INF
	for a in assemblies:
		var rank := float(a.used_at)
		if cam != null and a.global_position.distance_to(cam.global_position) < a.half.length() + 15.0:
			rank += 1e15
		if rank < best_rank:
			best_rank = rank
			best = a
	return best


## Storefronts opened up by the furnished-shop scripts have no streamed collider left: they already have an interior.
func _is_furnished_shop(rec: Array, walkin: bool) -> bool:
	if not is_instance_valid(streamer):
		return false
	var table := streamer._cell_walkins if walkin else streamer._cell_obbs
	var key := Vector2i(floori(float(rec[0]) / CollisionStreamer.CELL_SIZE), floori(float(rec[1]) / CollisionStreamer.CELL_SIZE))
	for r: Array in table.get(key, []):
		if is_same(r, rec):
			return false
	return true


func deactivate_building(building_id: String) -> void:
	for a in assemblies:
		if a.building_id == building_id:
			_release(a)
			return


## Back to an undamaged world: every building gets its original walls, interior and colliders back, and all debris
## returns to the pool. Nothing still burning or sagging can emit a signal afterwards.
func reset_all() -> void:
	_heat.clear()
	_heat_queue.clear()
	_painted.clear()
	_sagging.clear()
	_heat_t = 0.0
	while not assemblies.is_empty():
		_release(assemblies.back())
	active = null
	for d in _debris_live:
		var b: RigidBody3D = d["body"]
		b.linear_velocity = Vector3.ZERO
		b.angular_velocity = Vector3.ZERO
		b.freeze = true
		_park_debris(b)
	_debris_live.clear()
	for e: GPUParticles3D in _clouds + _embers:
		e.emitting = false
	for v in _voices:
		v["until"] = 0.0
		(v["player"] as AudioStreamPlayer3D).stop()
	_last_call = ""                              # the same address may be dispatched again


func _make_current(asm: Assembly) -> void:
	active = asm
	asm.used_at = Time.get_ticks_usec()


func _describe(asm: Assembly, dist: float, again: bool) -> Dictionary:
	var panels := 0
	for p in asm.parts:
		if p.kind == Kind.WALL:
			panels += 1
	return {
		"active": true, "already_active": again, "building_id": asm.building_id, "label": asm.label,
		"source": asm.source, "distance_m": dist, "center": asm.global_position, "yaw": asm.rotation.y,
		"ceiling_panels": asm.tiles.size(), "wall_panels": panels, "windows": asm.windows.size(),
		"doors": asm.doors.size(), "levels": asm.levels.size(),
		"entry_door": asm.doors[0].world_pos() if not asm.doors.is_empty() else asm.global_position,
	}


func _plan_for(rec: Array) -> Dictionary:
	for r: Dictionary in _plans:
		if absf(float(r["gx"]) - float(rec[0])) + absf(float(r["gz"]) - float(rec[1])) < 0.5:
			return r
	return {}


func _release(asm: Assembly) -> void:
	assemblies.erase(asm)
	if active == asm:
		active = assemblies.back() if not assemblies.is_empty() else null
	_sagging = _sagging.filter(func(p: Part) -> bool: return p.asm != asm)
	for mi: Variant in asm.meshes:
		if is_instance_valid(mi):
			var e: Dictionary = _mesh_edits.get((mi as Node).get_instance_id(), {})
			if e.is_empty() or not (e["cuts"] as Dictionary).has(asm.building_id) or not is_same(e["result"], (mi as MeshInstance3D).mesh):
				continue
			(e["cuts"] as Dictionary).erase(asm.building_id)
			_rebuild_mesh(e)
	if asm.interior != null:
		var it := asm.interior as DetailedBuildingInteriors.Interior
		for k: String in asm.saved_buffers:
			it.buffers[k] = asm.saved_buffers[k]
		it.solids = asm.saved_solids
		_refresh_interior(it)
	if is_instance_valid(streamer):
		var table := streamer._cell_walkins if asm.source == "walkin" else streamer._cell_obbs
		streamer._put(table, float(asm.record[0]), float(asm.record[1]), asm.record)
		_rebuild_streamed_cell(asm)
	for p in asm.parts:            # parts point at each other through their bays
		p.bay = null
		p.asm = null
	asm.queue_free()


# ------------------------------------------------------------------------------ walk-in houses

func _fit_walkin(asm: Assembly, plan: Dictionary) -> Array:
	var r := asm.record
	var base := float(r[5])
	var eave := float(r[6]) - base
	var peak := float(r[7]) - base
	asm.transform = Transform3D(Basis(Vector3.UP, float(r[4])), Vector3(float(r[0]), base, float(r[1])))
	asm.half = Vector2(float(r[2]), float(r[3])) * 0.5
	var obb := AABB(Vector3(-asm.half.x, -4.0, -asm.half.y), Vector3(asm.half.x * 2.0, eave + 8.0, asm.half.y * 2.0))

	var scan := _scan_shell(asm, obb, ["InnerWall"])
	asm.walls = _join_corners(_own_loop(scan["walls"], asm.half)[0], 0.04)      # the plinth stands 40 mm proud
	if not _encloses(asm.walls):
		asm.walls = _rect_outline(asm.half)
	asm.outline = asm.walls

	# Same storey spacing as the world builder
	var stories := int(plan.get("stories", clampi(roundi(eave / 3.1), 1, 5)))
	stories = clampi(stories, 1, 5)
	var storey := maxf(2.6, eave / float(stories))
	var roof := {"eave": eave - 0.14, "peak": peak, "pitched": peak - eave > 0.3,
		"rect": asm.walls.size() <= 8 and _outline_area(asm.walls) > asm.half.x * asm.half.y * 4.0 * 0.70}
	for i in range(stories):
		var b := float(i) * storey
		var top := i == stories - 1
		var ceil_y := b + CEILING_HEIGHT
		if top:
			var at_wall := _roof_y(roof, asm.half, Vector2(0.0, asm.half.y - SHELL_T))
			ceil_y = minf(ceil_y, at_wall - 0.30)
		else:
			ceil_y = minf(ceil_y, b + storey + 0.08 - 0.02 - 0.018 - JOIST_D - TILE_T)
		asm.levels.append({"base": b, "floor": b + 0.08, "ceil": maxf(ceil_y, b + 2.16), "top": top, "roof": roof, "holes": []})

	# Real window panes: take over from the static glass mesh
	var openings: Array[Dictionary] = []
	for w: Dictionary in scan["windows"]:
		openings.append(w)
		_add_window(asm, w)
	if not openings.is_empty():
		_cut(asm, "InnerGlass", "drop", [obb.grow(0.2)])

	# Entry door, in the opening the world builder left in the wall
	var door := _entry_opening(asm, plan, storey)
	if not door.is_empty():
		openings.append(door)
		_add_entry_door(asm, door)
	_build_shell_colliders(asm, asm.walls, 0.0, eave, openings, SHELL_T, 0.012)
	_cover_tall_windows(asm, openings)

	# Floor and roof the streamer used to provide
	_box_shape(asm.floors, Vector3(0.0, -0.04, 0.0), Vector3(asm.half.x * 2.0, 0.24, asm.half.y * 2.0))
	var thick := maxf(0.45, (peak - eave) * 0.55)
	var slab := _box_shape(asm.statics, Vector3(0.0, eave + thick * 0.42, 0.0), Vector3(asm.half.x * 2.0 + 0.6, thick, asm.half.y * 2.0 + 0.6))
	if is_instance_valid(streamer):
		slab.disabled = not streamer._roofs_solid
		streamer._roof_shapes.append(slab)

	var partitions := _take_partitions(asm)
	if partitions.is_empty():
		partitions = _default_partitions(asm, Rect2(-asm.half * 0.86, asm.half * 1.72))
	_add_interior_door(asm, partitions, door)
	return partitions


## Hands the partition walls of DetailedBuildingInteriors over to this assembly.
func _take_partitions(asm: Assembly) -> Array:
	var out: Array = []
	if not is_instance_valid(detailed_interiors):
		return out
	for cand in detailed_interiors.interiors:
		if Vector2(cand.frame.origin.x - asm.position.x, cand.frame.origin.z - asm.position.z).length() < 0.6:
			asm.interior = cand
			break
	if asm.interior == null:
		return out
	var it := asm.interior as DetailedBuildingInteriors.Interior
	var inv := asm.transform.affine_inverse()
	var kept: Array[Dictionary] = []
	for s in it.solids:
		var size: Vector3 = s["size"]
		var c: Vector3 = inv * (s["xf"] as Transform3D).origin
		var thin := minf(size.x, size.z)
		var lv := _level_at(asm, c.y)
		var bottom := c.y - size.y * 0.5 - float(asm.levels[lv]["floor"])
		if int(s["layer"]) == 2 and thin > 0.09 and thin < 0.15 and (size.y > 1.5 or bottom > 1.8):
			var along_x := size.x >= size.z
			var h := 0.5 * maxf(size.x, size.z)
			var d := Vector2(h, 0.0) if along_x else Vector2(0.0, h)
			var mid := Vector2(c.x, c.z)
			out.append({"a": mid - d, "b": mid + d, "level": lv, "y0": maxf(bottom, 0.0) if bottom > 0.5 else 0.0})
			continue
		if int(s["layer"]) == 1 and absf((s["xf"] as Transform3D).basis.y.y) < 0.98:
			# Stair ramp: leave the stairwell out of the ceiling below the next floor
			var ext := Vector2(size.x * 0.5 + 0.1, size.z * 0.5 * absf((s["xf"] as Transform3D).basis.z.y) + size.z * 0.36)
			(asm.levels[_level_at(asm, c.y)]["holes"] as Array).append(Rect2(Vector2(c.x, c.z) - ext, ext * 2.0))
		kept.append(s)
	if out.is_empty():
		asm.interior = null
		return out

	asm.saved_solids = it.solids
	it.solids = kept
	for part: String in ["DrywallWalls", "WoodTrim"]:
		if it.buffers.has(part):
			asm.saved_buffers[part] = it.buffers[part]
	it.buffers["DrywallWalls"] = PackedFloat32Array()
	# Baseboards and door casings would be buried in the thicker walls: this assembly draws its own
	if asm.saved_buffers.has("WoodTrim"):
		var src: PackedFloat32Array = asm.saved_buffers["WoodTrim"]
		var keep := PackedFloat32Array()
		for i in range(0, src.size(), 16):
			var p := inv * Vector3(src[i + 3], src[i + 7], src[i + 11])
			var on_wall := false
			for w: Dictionary in out:
				var r := Rect2(w["a"], Vector2.ZERO).expand(w["b"]).grow(0.13)
				if r.has_point(Vector2(p.x, p.z)) and _level_at(asm, p.y) == int(w["level"]):
					on_wall = true
					break
			if not on_wall:
				keep.append_array(src.slice(i, i + 16))
		it.buffers["WoodTrim"] = keep
	_refresh_interior(it)
	return out


func _refresh_interior(it: DetailedBuildingInteriors.Interior) -> void:
	if not is_instance_valid(detailed_interiors):
		return
	if is_instance_valid(it.body):
		it.body.queue_free()
		it.body = null
		detailed_interiors._spawn_solids(it)
	detailed_interiors._upload()


func _level_at(asm: Assembly, y: float) -> int:
	for i in range(asm.levels.size() - 1, 0, -1):
		if y > float(asm.levels[i]["base"]) + 0.06:
			return i
	return 0


func _entry_opening(asm: Assembly, plan: Dictionary, storey: float) -> Dictionary:
	# The builder opens the first window bay of the longest wall
	var hint := Vector2(0.0, asm.half.y)
	var doors: Array = plan.get("doors", [])
	if doors.size() > 1:
		hint = Vector2(float(doors[1][0]), float(doors[1][1]))
	var best: Array = []
	var best_score := INF
	for w: Array in asm.walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var score := Geometry2D.get_closest_point_to_segment(hint, a, b).distance_to(hint) - 0.02 * a.distance_to(b)
		if a.distance_to(b) >= 3.0 and score < best_score:
			best_score = score
			best = w
	if best.is_empty():
		return {}
	var a: Vector2 = best[0]
	var b: Vector2 = best[1]
	var inward := _inward(asm.walls, best)
	var d := (b - a).normalized()
	if Vector2(d.y, -d.x).dot(inward) < 0.0:        # run the edge the way the builder did
		var t := a
		a = b
		b = t
		d = -d
	var length := a.distance_to(b)
	var bays := clampi(int(length / 4.2), 1, 4)
	var mid := 0.5 / float(bays)
	var hw := minf(0.297 / float(bays), 0.68 / length)
	var t0 := maxf(0.05, mid - hw)
	var t1 := minf(0.95, mid + hw)
	var at := a + d * (0.5 * (t0 + t1) * length)
	return {"pos": at, "dir": d, "width": (t1 - t0) * length, "y0": 0.0, "y1": storey * 0.78, "out": -inward, "inset": SHELL_T * 0.5}


## White panels behind the part of a window that rises above the ceiling line, so the attic stays hidden.
func _cover_tall_windows(asm: Assembly, openings: Array[Dictionary]) -> void:
	for o in openings:
		var lv := asm.levels[_level_at(asm, 0.5 * (float(o["y0"]) + float(o["y1"])))]
		var y := float(lv["ceil"]) - 0.03
		if float(o["y1"]) > y + 0.02:
			var out: Vector2 = o["out"]
			var at: Vector2 = (o["pos"] as Vector2) - out * (SHELL_T + 0.015)
			_add_box(asm, "trim", Vector3(at.x, 0.5 * (y + float(o["y1"]) + 0.1), at.y), _facing(out),
				Vector3(float(o["width"]) + 0.16, float(o["y1"]) + 0.1 - y, 0.03))


# ------------------------------------------------------------------------------ solid buildings

## Opens a compartment behind the facade nearest to the incident.
func _fit_solid_building(asm: Assembly, target: Vector3) -> Array:
	var r := asm.record
	var base := float(r[5]) + 0.5
	asm.transform = Transform3D(Basis(Vector3.UP, float(r[4])), Vector3(float(r[0]), base, float(r[1])))
	var hb := Vector2(float(r[2]), float(r[3])) * 0.5
	var obb := AABB(Vector3(-hb.x, -5.0, -hb.y), Vector3(hb.x * 2.0, float(r[6]) - base + 8.0, hb.y * 2.0))
	var scan := _scan_shell(asm, obb, ["ChunkWall", "InnerWall"])
	var split := _own_loop(scan["walls"], hb)
	var outline := _join_corners(split[0], 0.0)
	var eave := float(scan["top"])
	if not _encloses(outline):
		outline = _rect_outline(hb)
		eave = float(r[6]) - base - 0.6
	eave = maxf(eave, 2.9)

	var want := asm.transform.affine_inverse() * Vector3(target.x, base, target.z)
	var zone := _best_zone(asm, outline, split[1], Vector2(want.x, want.z))
	var out: Vector2 = zone["out"]
	var old := asm.transform
	var centre: Vector2 = zone["centre"]

	# Re-centre the assembly on the compartment, +Z facing out of the facade
	asm.transform = old * Transform3D(_facing(out), Vector3(centre.x, 0.0, centre.y))
	asm.half = zone["half"]
	var to_new := asm.transform.affine_inverse() * old
	var moved: Array = []
	for w: Array in outline:
		var a := to_new * Vector3(w[0].x, 0.0, w[0].y)
		var b := to_new * Vector3(w[1].x, 0.0, w[1].y)
		moved.append([Vector2(a.x, a.z), Vector2(b.x, b.z)])
	asm.walls = _rect_outline(asm.half)
	asm.outline = moved

	# The ground mesh runs through the building: put the floor above it
	var floor_y := 0.08
	if _wd != null:
		for fx: float in [-1.0, 0.0, 1.0]:
			for fz: float in [-1.0, 0.0, 1.0]:
				var g := asm.transform * Vector3(asm.half.x * fx, 0.0, asm.half.y * fz)
				floor_y = maxf(floor_y, _wd.sample_height(g.x, g.z) + 0.06 - base)
	floor_y = clampf(floor_y, 0.08, maxf(0.08, eave - 2.75))
	var ceil_y := minf(floor_y - 0.08 + CEILING_HEIGHT, eave - 0.45)
	var roof := {"eave": eave, "peak": eave, "pitched": false, "rect": true}
	asm.levels.append({"base": floor_y - 0.08, "floor": floor_y, "ceil": ceil_y, "top": true, "roof": roof, "holes": []})

	# Door and windows cut through the facade
	var openings: Array[Dictionary] = []
	var w2 := asm.half.x - 0.2
	var bays: Array[float] = []
	for x: float in zone["bays"]:
		if absf(x) < w2 - 0.72:
			bays.append(x)
	# Door on the blank wall between two bays, or in place of a window when the room is too narrow
	var door_x := INF
	var bay_w: float = zone["bay_width"]
	for x: float in zone["bays"]:
		for c: float in [x - bay_w * 0.5, x + bay_w * 0.5]:
			if absf(c) < w2 - 0.75 and bay_w > 2.6 and absf(c + w2 * 0.45) < absf(door_x + w2 * 0.45):
				door_x = c
	var door_top := floor_y + DOOR_H + 0.09
	if door_x == INF:
		door_x = bays[0] if not bays.is_empty() else 0.0
		bays.erase(door_x)
		door_top = ceil_y - 0.10
	openings.append({"pos": Vector2(door_x, asm.half.y), "dir": Vector2.RIGHT, "width": 1.16, "y0": floor_y - 0.08,
		"y1": door_top, "out": Vector2(0.0, 1.0), "inset": 0.10})
	# Painted-on windows fill about 27-87 % of each storey of the facade texture
	var storey := eave / float(maxi(1, roundi(eave / 3.2)))
	var sill_y := clampf(storey * 0.33, floor_y + 0.30, floor_y + 1.0)
	var head_y := minf(maxf(storey * 0.82, sill_y + 0.9), ceil_y - 0.10)
	for x in bays.slice(0, 4):
		openings.append({"pos": Vector2(x, asm.half.y), "dir": Vector2.RIGHT, "width": minf(1.30, bay_w - 1.3) if bay_w > 2.6 else 0.9,
			"y0": sill_y, "y1": head_y, "out": Vector2(0.0, 1.0), "inset": 0.10})
	var holes: Array = []
	for o in openings:
		var hw := float(o["width"]) * 0.5
		holes.append(AABB(Vector3((o["pos"] as Vector2).x - hw, float(o["y0"]), asm.half.y - 0.45),
			Vector3(hw * 2.0, float(o["y1"]) - float(o["y0"]), 0.9)))
	_cut(asm, "ChunkWall", "vertical", holes)
	_cut(asm, "InnerWall", "vertical", holes)
	_add_entry_door(asm, openings[0])
	_outside_casing(asm, openings[0], Vector2(INF, 0.0))
	for i in range(1, openings.size()):
		_outside_casing(asm, openings[i], Vector2(storey * 0.26, storey * 0.88))
		_add_window(asm, openings[i])
		_window_frame(asm, openings[i])

	# Painted lining around the compartment, then the whole building as hollow walls with the same openings
	var top := minf(ceil_y + TILE_T + JOIST_D + ATTIC_VOID + 0.25, eave - 0.03)
	_build_shell_colliders(asm, asm.walls, floor_y - 0.3, top, openings, 0.20, 0.20)
	_build_shell_colliders(asm, moved, -0.5, float(r[6]) - base, openings, SHELL_T)
	_box_shape(asm.statics, to_new * Vector3(0.0, float(r[6]) - base - 0.15, 0.0), Vector3(hb.x * 2.0, 0.3, hb.y * 2.0), to_new.basis)
	_box_shape(asm.floors, Vector3(0.0, floor_y - 0.12, 0.0), Vector3(asm.half.x * 2.0 + 0.3, 0.24, asm.half.y * 2.0 + 0.3))
	var floor_mesh := MeshInstance3D.new()
	var fb := BoxMesh.new()
	fb.size = Vector3(asm.half.x * 2.0, 0.05, asm.half.y * 2.0)
	floor_mesh.mesh = fb
	floor_mesh.position = Vector3(0.0, floor_y - 0.025, 0.0)
	floor_mesh.material_override = _mats["floor"]
	floor_mesh.layers = RENDER_LAYER
	asm.add_child(floor_mesh)
	_add_stoop(asm, door_x, floor_y)

	var partitions := _default_partitions(asm, Rect2(-asm.half + Vector2(0.2, 0.2), asm.half * 2.0 - Vector2(0.4, 0.4)))
	_add_interior_door(asm, partitions, openings[0])
	return partitions


## Best rectangle behind one facade: roomy, close to the target and with a free doorstep.
func _best_zone(asm: Assembly, outline: Array, others: Array, target: Vector2) -> Dictionary:
	var best: Dictionary = {}
	for w: Array in outline:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var length := a.distance_to(b)
		if length < 4.0:
			continue
		var n := _inward(outline, w)
		var d := (b - a) / length
		var near := clampf((target - a).dot(d), 0.0, length)
		for along: float in [near, length * 0.5, length * 0.25, length * 0.75]:
			for width: float in [14.4, 12.0, 9.6, 7.2, 4.8, 3.6]:
				if width > length - 0.3:
					continue
				var s := clampf(along, width * 0.5 + 0.15, length - width * 0.5 - 0.15)
				var depth := 10.8
				while depth >= 3.0:
					if _rect_inside(outline, others, a + d * s + n * (depth * 0.5 + 0.08), d * width * 0.5, n * depth * 0.5):
						break
					depth -= 0.6
				if depth < 3.0:
					continue
				var score := minf(width * depth, 110.0) * 0.4 - (a + d * s).distance_to(target)
				if score <= float(best.get("score", -INF)) + 0.01:
					continue
				var step := asm.transform * Vector3(a.x + d.x * s - n.x * 1.6, 0.0, a.y + d.y * s - n.y * 1.6)
				if _inside(outline, a + d * s - n * 1.2) or _inside_other_building(step, asm.record):
					score -= 80.0                       # the door would open into another wall
					if score <= float(best.get("score", -INF)):
						continue
				# Painted-on windows sit in the middle of bays about 3.2 m wide: real openings go in the same spots
				var bays := maxi(1, roundi(length / 3.2))
				var flip := 1.0 if d.dot(Vector2(-n.y, n.x)) > 0.0 else -1.0
				var bay_x: Array[float] = []
				for k in range(bays):
					bay_x.append(((float(k) + 0.5) * length / float(bays) - s) * flip)
				bay_x.sort()
				best = {"score": score, "centre": a + d * s + n * (depth * 0.5 + 0.02), "half": Vector2(width, depth) * 0.5,
					"out": -n, "bays": bay_x, "bay_width": length / float(bays)}
	if best.is_empty():
		# Odd footprint: use the middle of the block
		best = {"centre": Vector2.ZERO, "out": Vector2(0.0, 1.0), "bays": [] as Array[float], "bay_width": 3.2,
			"half": Vector2(maxf(float(asm.record[2]) * 0.5 - 0.3, 1.8), maxf(float(asm.record[3]) * 0.5 - 0.3, 1.8))}
	return best


func _rect_inside(outline: Array, others: Array, c: Vector2, hx: Vector2, hy: Vector2) -> bool:
	if not _inside(outline, c):
		return false
	var ring: Array[Vector2] = [c - hx - hy, c + hx - hy, c + hx + hy, c - hx + hy]
	for list: Array in [outline, others]:
		for w: Array in list:
			if Geometry2D.is_point_in_polygon(((w[0] as Vector2) + w[1]) * 0.5, ring):
				return false
			for i in range(4):
				if Geometry2D.segment_intersects_segment(w[0], w[1], ring[i], ring[(i + 1) % 4]) != null:
					return false
	return true


## Puts the edges of one loop in order, moves them inward and makes neighbours meet in exact corners.
func _join_corners(loop: Array, inset: float) -> Array:
	var left := loop.duplicate()
	if left.size() < 3:
		return loop
	var chain: Array = [left.pop_back()]
	while not left.is_empty():
		var end: Vector2 = chain[-1][1]
		var next := 0
		for i in range(left.size()):
			if (left[i][0] as Vector2).distance_to(end) < (left[next][0] as Vector2).distance_to(end):
				next = i
		if (left[next][0] as Vector2).distance_to(end) > 0.2:
			return loop
		chain.append(left[next])
		left.remove_at(next)
	var area := 0.0
	for e: Array in chain:
		area += (e[0] as Vector2).cross(e[1])
	var turn := 1.0 if area > 0.0 else -1.0
	var lines: Array = []                    # [point, direction]
	for e: Array in chain:
		var d := ((e[1] as Vector2) - (e[0] as Vector2)).normalized()
		lines.append([(e[0] as Vector2) + Vector2(-d.y, d.x) * turn * inset, d, (e[1] as Vector2) + Vector2(-d.y, d.x) * turn * inset])
	var corners: Array[Vector2] = []
	for i in range(lines.size()):
		var p: Array = lines[i]
		var q: Array = lines[(i + 1) % lines.size()]
		var hit: Variant = Geometry2D.line_intersects_line(p[0], p[1], q[0], q[1]) if absf((p[1] as Vector2).cross(q[1])) > 0.2 else null
		corners.append(hit if hit != null else ((p[2] as Vector2) + (q[0] as Vector2)) * 0.5)
	var out: Array = []
	for i in range(corners.size()):
		out.append([corners[i - 1], corners[i]])
	return out


## Splits scanned edges into closed loops. Returns [the loop that fills this footprint box, all other edges]:
## a large box can also contain sheds and neighbouring buildings.
func _own_loop(edges: Array, half: Vector2) -> Array:
	var left := edges.duplicate()
	var loops: Array = []
	while not left.is_empty():
		var run: Array = [left.pop_back()]
		var grew := true
		while grew:
			grew = false
			for i in range(left.size() - 1, -1, -1):
				for e: Array in run:
					if minf((left[i][0] as Vector2).distance_to(e[1]), (left[i][1] as Vector2).distance_to(e[0])) < 0.12:
						run.append(left[i])
						left.remove_at(i)
						grew = true
						break
		loops.append(run)
	var best := -1
	var best_miss := INF
	for i in range(loops.size()):
		var r := Rect2(loops[i][0][0], Vector2.ZERO)
		for e: Array in loops[i]:
			r = r.expand(e[0]).expand(e[1])
		var miss := absf(r.size.x - half.x * 2.0) + absf(r.size.y - half.y * 2.0)
		if miss < best_miss:
			best_miss = miss
			best = i
	if best < 0:
		return [[], []]
	var rest: Array = []
	for i in range(loops.size()):
		if i != best:
			rest.append_array(loops[i])
	return [loops[best], rest]


func _inside_other_building(p: Vector3, own: Array) -> bool:
	for list: Array in [_walkins, _obbs]:
		for b: Array in list:
			var dx := p.x - float(b[0])
			if absf(dx) > 200.0 or is_same(b, own):
				continue
			var dz := p.z - float(b[1])
			var c := cos(float(b[4]))
			var s := sin(float(b[4]))
			if absf(dx * c - dz * s) < float(b[2]) * 0.5 and absf(dx * s + dz * c) < float(b[3]) * 0.5:
				return true
	return false


func _add_stoop(asm: Assembly, x: float, floor_y: float) -> void:
	if _wd == null:
		return
	var run := 1.4
	var front := asm.transform * Vector3(x, 0.0, asm.half.y + run)
	var drop := floor_y - (_wd.sample_height(front.x, front.z) - asm.position.y)
	if drop < 0.16:
		return
	run = maxf(run, drop * 1.7)
	var tilt := atan2(drop, run)
	var b := Basis(Vector3.RIGHT, tilt)
	var size := Vector3(1.5, 0.16, Vector2(run, drop).length())
	var at := Vector3(x, floor_y - drop * 0.5, asm.half.y + run * 0.5) - b.y * 0.08
	_box_shape(asm.floors, at, size, b)
	_add_box(asm, "concrete", at, b, size)


## A cross wall with an open doorway and a second room behind it.
func _default_partitions(asm: Assembly, r: Rect2) -> Array:
	var out: Array = []
	if r.size.x < 4.2 or r.size.y < 2.6:
		return out
	var x := r.position.x + r.size.x * 0.58
	var y_open := r.position.y + r.size.y * 0.34
	_split_wall(out, Vector2(x, r.position.y), Vector2(x, r.end.y), y_open - r.position.y)
	if r.size.y > 6.0 and r.end.x - x > 2.4:
		var z := r.position.y + r.size.y * 0.56
		_split_wall(out, Vector2(x + WALL_T * 0.5, z), Vector2(r.end.x, z), (r.end.x - x) * 0.62)
	return out


func _split_wall(out: Array, a: Vector2, b: Vector2, door_at: float) -> void:
	var d := (b - a).normalized()
	var length := a.distance_to(b)
	var g0 := clampf(door_at - 0.47, 0.25, length - 1.2)
	out.append({"a": a, "b": a + d * g0, "level": 0, "y0": 0.0})
	out.append({"a": a + d * g0, "b": a + d * (g0 + 0.94), "level": 0, "y0": 2.10})
	out.append({"a": a + d * (g0 + 0.94), "b": b, "level": 0, "y0": 0.0})


# ------------------------------------------------------------------------------ outline helpers

func _rect_outline(h: Vector2) -> Array:
	return [[Vector2(-h.x, -h.y), Vector2(h.x, -h.y)], [Vector2(h.x, -h.y), Vector2(h.x, h.y)],
		[Vector2(h.x, h.y), Vector2(-h.x, h.y)], [Vector2(-h.x, h.y), Vector2(-h.x, -h.y)]]


## Even-odd test; the segments need no particular order.
func _inside(walls: Array, p: Vector2) -> bool:
	var odd := false
	for w: Array in walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		if (a.y > p.y) != (b.y > p.y) and p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x:
			odd = not odd
	return odd


func _wall_distance(walls: Array, p: Vector2) -> float:
	var best := INF
	for w: Array in walls:
		best = minf(best, Geometry2D.get_closest_point_to_segment(p, w[0], w[1]).distance_squared_to(p))
	return sqrt(best)


func _inward(walls: Array, w: Array) -> Vector2:
	var a: Vector2 = w[0]
	var b: Vector2 = w[1]
	var n := (b - a).normalized().orthogonal()
	return n if _inside(walls, (a + b) * 0.5 + n * 0.12) else -n


func _outline_area(walls: Array) -> float:
	# Edges from _scan_shell share the builder's direction, so the shoelace sum closes
	var s := 0.0
	for w: Array in walls:
		s += (w[0] as Vector2).cross(w[1])
	return absf(s) * 0.5


## True when the scanned edges form closed loops.
func _encloses(walls: Array) -> bool:
	if walls.size() < 3:
		return false
	for w: Array in walls:
		for i in range(2):
			var joined := false
			for v: Array in walls:
				if not is_same(v, w) and minf((v[0] as Vector2).distance_to(w[i]), (v[1] as Vector2).distance_to(w[i])) < 0.15:
					joined = true
					break
			if not joined:
				return false
	return true


## Height of the underside of the rendered roof, matching add_realistic_roof in the world builder.
func _roof_y(roof: Dictionary, half: Vector2, p: Vector2) -> float:
	var ye := float(roof["eave"])
	if not roof["pitched"]:
		return ye
	var h := half + Vector2(0.42, 0.42)
	var t := absf(p.y) / h.y
	if roof["rect"]:
		var ridge := maxf(0.25, h.x - minf(h.x * 0.45, h.y * 0.72))
		t = maxf(t, (absf(p.x) - ridge) / (h.x - ridge))
	else:
		t = maxf(t, absf(p.x) / h.x)
	return lerpf(float(roof["peak"]), ye, clampf(t, 0.0, 1.0))


## Basis with +Z along `n` (a plan direction) and +Y up.
func _facing(n: Vector2) -> Basis:
	var z := Vector3(n.x, 0.0, n.y).normalized()
	return Basis(Vector3.UP.cross(z), Vector3.UP, z)


# ============================================================================== assembly builders

func _batch(asm: Assembly, key: String) -> Batch:
	if not asm.batches.has(key):
		asm.batches[key] = Batch.new()
	return asm.batches[key]


func _seed_color(occlusion: float = 1.0) -> Color:
	return Color(0.0, 0.0, _rng.randf(), occlusion)


func _add_box(asm: Assembly, key: String, at: Vector3, b: Basis, size: Vector3, occlusion: float = 1.0) -> Array:
	var bt := _batch(asm, key)
	return [bt, bt.add(Transform3D(b * Basis.from_scale(size), at), _seed_color(occlusion))]


func _body(parent: Node3D, layer: int, nm: String) -> StaticBody3D:
	var sb := StaticBody3D.new()
	sb.name = nm
	sb.collision_layer = layer
	sb.collision_mask = 0
	parent.add_child(sb)
	return sb


## Every collision box goes through here: a narrow bay or a door head just under the ceiling can work out to nothing or less.
static func _solid_size(size: Vector3) -> Vector3:
	return Vector3(maxf(MIN_BOX, size.x), maxf(MIN_BOX, size.y), maxf(MIN_BOX, size.z))


func _box_shape(body: PhysicsBody3D, at: Vector3, size: Vector3, b: Basis = Basis.IDENTITY) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = _solid_size(size)
	cs.shape = bx
	cs.transform = Transform3D(b.orthonormalized(), at)
	body.add_child(cs)
	return cs


func _add_part(asm: Assembly, kind: int, at: Vector3, b: Basis, size: Vector3, level: int, solid: Vector3 = Vector3.ZERO) -> Part:
	var p := Part.new()
	p.kind = kind
	p.id = _next_id
	_next_id += 1
	p.asm = asm
	p.pos = at
	p.basis = b
	p.size = size
	p.level = level
	p.seed_f = _rng.randf()
	p.body = StaticBody3D.new()
	p.body.name = "%s_%d" % [KIND_NAMES[kind], p.id]
	p.body.collision_layer = LAYER_WALL
	p.body.collision_mask = 0
	p.body.transform = Transform3D(b, at)
	p.body.set_meta("destructible_kind", KIND_NAMES[kind])
	p.body.set_meta("destructible_id", p.id)
	p.body.set_meta("building_id", asm.building_id)
	p.body.set_meta("destructible_part", p)
	_box_shape(p.body, Vector3.ZERO, solid if solid != Vector3.ZERO else size)
	asm.add_child(p.body)
	asm.parts.append(p)
	var key := Vector2i(floori(at.x / TILE), floori(at.z / TILE))
	if not asm.grid.has(key):
		asm.grid[key] = []
	(asm.grid[key] as Array).append(p)
	return p


# ------------------------------------------------------------------------------ ceiling and attic

func _build_ceiling(asm: Assembly, lv: int) -> void:
	var level := asm.levels[lv]
	var y := float(level["ceil"])
	var joist_y := y + TILE_T + JOIST_D * 0.5
	var joist_top := y + TILE_T + JOIST_D
	var inset := SHELL_T if asm.source == "walkin" else 0.20
	var xs := _tile_lines(asm, true, inset)
	var zs := _tile_lines(asm, false, inset)
	var columns: Array = []                 # [x0, x1, z min, z max] of the covered ceiling
	var holes: Array = level["holes"]
	var cell: Dictionary = {}               # Vector2i -> 1 tile, 2 stairwell

	for i in range(xs.size()):
		var x0: float = xs[i].x
		var x1: float = xs[i].y
		var z_min := INF
		var z_max := -INF
		for k in range(zs.size()):
			var z0: float = zs[k].x
			var z1: float = zs[k].y
			if not _tile_fits(asm.walls, x0, x1, z0, z1, inset):
				continue
			z_min = minf(z_min, z0)
			z_max = maxf(z_max, z1)
			var rect := Rect2(x0, z0, x1 - x0, z1 - z0)
			var in_hole := false
			for h: Rect2 in holes:
				in_hole = in_hole or h.has_point(rect.get_center()) or h.intersection(rect).get_area() > rect.get_area() * 0.3
			cell[Vector2i(i, k)] = 2 if in_hole else 1
			if in_hole:
				continue
			_build_tile(asm, lv, rect, y, joist_y, joist_top, k)
		if z_max > z_min:
			columns.append([x0, x1, z_min, z_max])
	# Finish the cut edges around a stairwell
	var depth := TILE_T + JOIST_D + 0.02
	for c: Vector2i in cell:
		if cell[c] != 2:
			continue
		var r := Rect2(xs[c.x].x, zs[c.y].x, xs[c.x].y - xs[c.x].x, zs[c.y].y - zs[c.y].x)
		for side: Vector2i in [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]:
			if int(cell.get(c + side, 0)) == 1:
				var at := r.get_center() + Vector2(side) * (r.size * 0.5 - Vector2(0.033, 0.033))
				var size := Vector3(0.024, depth, r.size.y) if side.x != 0 else Vector3(r.size.x, depth, 0.024)
				_add_box(asm, "trim", Vector3(at.x, y + depth * 0.5 - 0.004, at.y), Basis.IDENTITY, size)
	if bool(level["top"]) and not columns.is_empty():
		_build_attic(asm, level, columns, joist_top)


## Cell intervals along one axis: about 1.2 m each, broken at every wall line of the outline.
func _tile_lines(asm: Assembly, along_x: bool, inset: float) -> Array[Vector2]:
	var marks: Array[float] = []
	var h := asm.half.x if along_x else asm.half.y
	marks.append(-h + inset)
	marks.append(h - inset)
	for w: Array in asm.walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var c0 := a.x if along_x else a.y
		var c1 := b.x if along_x else b.y
		if absf(c0 - c1) < 0.12 and a.distance_to(b) > 0.5:
			for m: float in [c0 - inset, c0 + inset]:
				if m > -h + inset + 0.05 and m < h - inset - 0.05:
					marks.append(m)
	marks.sort()
	# Two wall ends on the same line differ by a few centimetres: keep one mark for both
	for i in range(marks.size() - 2, 0, -1):
		if marks[i] - marks[i - 1] < 0.15 or marks[-1] - marks[i] < 0.15:
			marks.remove_at(i)
	var out: Array[Vector2] = []
	for i in range(marks.size() - 1):
		var span := marks[i + 1] - marks[i]
		var n := maxi(1, ceili(span / (TILE + 0.05)))
		for k in range(n):
			out.append(Vector2(marks[i] + span * float(k) / float(n), marks[i] + span * float(k + 1) / float(n)))
	return out


func _tile_fits(walls: Array, x0: float, x1: float, z0: float, z1: float, inset: float) -> bool:
	for p: Vector2 in [Vector2((x0 + x1) * 0.5, (z0 + z1) * 0.5), Vector2(x0 + 0.03, z0 + 0.03), Vector2(x1 - 0.03, z0 + 0.03),
			Vector2(x0 + 0.03, z1 - 0.03), Vector2(x1 - 0.03, z1 - 0.03)]:
		if not _inside(walls, p) or _wall_distance(walls, p) < inset - 0.06:
			return false
	return true


func _build_tile(asm: Assembly, lv: int, r: Rect2, y: float, joist_y: float, joist_top: float, row: int) -> void:
	var c := r.get_center()
	var p := _add_part(asm, Kind.CEILING, Vector3(c.x, y + TILE_T * 0.5, c.y), Basis.IDENTITY, Vector3(r.size.x, TILE_T, r.size.y), lv)
	asm.tiles.append(p)
	p.main = _add_box(asm, "tile", p.pos, Basis.IDENTITY, p.size)
	# Ragged edge left on the neighbours once the tile is down. Quarter turns keep it from repeating.
	var flip := Basis(Vector3.UP, PI) if p.seed_f > 0.5 else Basis.IDENTITY
	var rim_xf := Transform3D(flip * Basis.from_scale(p.size), p.pos)
	var rb := _batch(asm, "tile_rim")
	p.rim = [rb, rb.add(rim_xf, _seed_color(), false), rim_xf]

	var k0 := ceili(r.position.x / JOIST_OC - 0.001)
	var k1 := ceili(r.end.x / JOIST_OC - 0.001)
	for k in range(k0, k1):
		p.joists.append(_add_box(asm, "wood", Vector3(float(k) * JOIST_OC, joist_y, c.y), Basis.IDENTITY, Vector3(JOIST_W, JOIST_D, r.size.y + 0.002), 0.55))
	for k in range(k0 - 1, k1):
		var b0 := maxf(float(k) * JOIST_OC + 0.021, r.position.x)
		var b1 := minf(float(k + 1) * JOIST_OC - 0.021, r.end.x)
		if b1 - b0 > 0.10:
			p.fill.append(_add_box(asm, "batt", Vector3((b0 + b1) * 0.5, y + TILE_T + 0.078, c.y), Basis.IDENTITY,
				Vector3(b1 - b0, 0.14, r.size.y * 0.985), 0.65))
	if lv == 0 and asm.source == "walkin":
		# The rendered floor stops short of the walls: carry it to the edge, just below its surface
		_add_box(asm, "floor", Vector3(c.x, float(asm.levels[0]["floor"]) - 0.029, c.y), Basis.IDENTITY, Vector3(r.size.x, 0.05, r.size.y))
	if row % 2 == 0:
		for cable: Array in [["romex_yellow", 0.16, 0.0], ["romex_white", 0.24, 0.02]]:
			p.wires.append(_add_box(asm, cable[0], Vector3(c.x, joist_y + 0.02 + float(cable[2]), c.y + float(cable[1]) * r.size.y),
				Basis.IDENTITY, Vector3(r.size.x + 0.004, 1.0, 1.0), 0.6))
	if not bool(asm.levels[lv]["top"]):
		_add_box(asm, "deck", Vector3(c.x, joist_top + 0.009, c.y), Basis.IDENTITY, Vector3(r.size.x + 0.002, 0.018, r.size.y + 0.002), 0.35)


func _build_attic(asm: Assembly, level: Dictionary, columns: Array, joist_top: float) -> void:
	var roof: Dictionary = level["roof"]
	var x_lo: float = columns[0][0]
	var x_hi: float = columns[-1][1]
	var highest := 0.0
	var n := maxi(1, roundi((x_hi - x_lo) / JOIST_OC))
	var step := (x_hi - x_lo) / float(n)
	var ridge_prev := Vector3.INF
	for i in range(n + 1):
		var x := x_lo + step * float(i)
		var span := Vector2(INF, -INF)
		for c: Array in columns:
			if x >= float(c[0]) - 0.01 and x <= float(c[1]) + 0.01:
				span = Vector2(minf(span.x, float(c[2])), maxf(span.y, float(c[3])))
		if span.y <= span.x:
			continue
		var ridge_z := clampf(0.0, span.x + 0.5, span.y - 0.5)
		var ridge_y := minf(joist_top + ATTIC_VOID + 0.16, _roof_y(roof, asm.half, Vector2(x, ridge_z)) - 0.06)
		highest = maxf(highest, ridge_y)
		for side: float in [span.x, span.y]:
			var wall_y := minf(joist_top + 0.34, _roof_y(roof, asm.half, Vector2(x, side)) - 0.05)
			wall_y = minf(wall_y, ridge_y - 0.02)
			var a := Vector3(x, wall_y, side)
			var b := Vector3(x, ridge_y, ridge_z)
			# In short lengths, so a fire below chars only the part it reaches
			var n_len := maxi(1, roundi(a.distance_to(b) / 1.2))
			for k in range(n_len):
				asm.attic.append(_add_beam(asm, "wood", a.lerp(b, float(k) / float(n_len)) + Vector3(0.0, -0.09, 0.0),
					a.lerp(b, float(k + 1) / float(n_len)) + Vector3(0.0, -0.09, 0.0), Vector2(JOIST_W, 0.14), 0.32))
			if i < n:
				var o := Vector3(step * 0.5, -0.008, 0.0)
				for k in range(n_len):
					asm.attic.append(_add_beam(asm, "deck", a.lerp(b, float(k) / float(n_len)) + o, a.lerp(b, float(k + 1) / float(n_len)) + o,
						Vector2(step + 0.004, 0.016), 0.2))
				# Knee wall: closes the eave between the ceiling and the rafter feet
				var foot := float(level["ceil"]) + BOARD_T
				if wall_y > foot + 0.02:
					asm.attic.append(_add_box(asm, "deck", Vector3(x + step * 0.5, 0.5 * (foot + wall_y), side + (0.035 if side == span.x else -0.035)), Basis.IDENTITY,
						Vector3(step + 0.004, wall_y - foot, 0.016), 0.2))
		var rp := Vector3(x, ridge_y - 0.11, ridge_z)
		if ridge_prev != Vector3.INF and absf(ridge_prev.z - ridge_z) < 0.3:
			asm.attic.append(_add_beam(asm, "wood", ridge_prev, rp, Vector2(JOIST_W, JOIST_D), 0.2))
		ridge_prev = rp
	level["attic_y"] = highest
	_close_gables(asm, level, columns, joist_top)

	# Low eaves: the rendered soffit and ceiling slab sit inside this attic, so take them out
	if asm.source == "walkin" and highest > float(roof["eave"]) - 0.20:
		var boxes: Array = []
		for c: Array in columns:
			var last: AABB = boxes[-1] if not boxes.is_empty() else AABB()
			if not boxes.is_empty() and absf(last.position.z - float(c[2])) < 0.01 and absf(last.end.z - float(c[3])) < 0.01:
				last.size.x = float(c[1]) - last.position.x
				boxes[-1] = last
			else:
				boxes.append(AABB(Vector3(c[0], float(level["ceil"]) - 0.5, c[2]), Vector3(float(c[1]) - float(c[0]), 2.0, float(c[3]) - float(c[2]))))
		_cut(asm, "InnerRoof", "horizontal", boxes)
		_cut(asm, "InnerWall", "horizontal", boxes)


## Sheathing across the attic wherever the plan ends or steps, so there is no view out past the rafters.
func _close_gables(asm: Assembly, level: Dictionary, columns: Array, joist_top: float) -> void:
	var roof: Dictionary = level["roof"]
	var foot := float(level["ceil"]) + BOARD_T
	var marks: Array[float] = []
	for c: Array in columns:
		for x: float in [float(c[0]), float(c[1])]:
			if not marks.any(func(m: float) -> bool: return absf(m - x) < 0.02):
				marks.append(x)
	for x in marks:
		var spans: Array[Vector2] = []           # just before and just after x
		for probe: float in [x - 0.05, x + 0.05]:
			var span := Vector2(INF, -INF)
			for c: Array in columns:
				if probe > float(c[0]) and probe < float(c[1]):
					span = Vector2(minf(span.x, float(c[2])), maxf(span.y, float(c[3])))
			spans.append(span)
		var whole := Vector2(minf(spans[0].x, spans[1].x), maxf(spans[0].y, spans[1].y))
		if whole.y <= whole.x:
			continue
		var ridge_z := clampf(0.0, whole.x + 0.5, whole.y - 0.5)
		var ridge_y := minf(joist_top + ATTIC_VOID + 0.16, _roof_y(roof, asm.half, Vector2(x, ridge_z)) - 0.06)
		var n := maxi(1, ceili((whole.y - whole.x) / 0.3))
		var dz := (whole.y - whole.x) / float(n)
		for i in range(n):
			var z := whole.x + dz * (float(i) + 0.5)
			if z > spans[0].x and z < spans[0].y and z > spans[1].x and z < spans[1].y:
				continue                         # attic carries on at both sides
			# A little inside the plan, clear of the plastered wall that runs on up the gable
			var inward := -0.035 if z > spans[0].x and z < spans[0].y else 0.035
			var side := whole.x if z < ridge_z else whole.y
			var wall_y := minf(minf(joist_top + 0.34, _roof_y(roof, asm.half, Vector2(x, side)) - 0.05), ridge_y - 0.02)
			var top := lerpf(wall_y, ridge_y, clampf((z - side) / (ridge_z - side), 0.0, 1.0)) + 0.045     # into the deck
			if top > foot + 0.02:
				asm.attic.append(_add_box(asm, "deck", Vector3(x + inward, 0.5 * (foot + top), z), Basis.IDENTITY, Vector3(0.016, top - foot, dz + 0.004), 0.2))


## Box member from a to b. `section` is width across and depth.
func _add_beam(asm: Assembly, key: String, a: Vector3, b: Vector3, section: Vector2, occlusion: float) -> Array:
	var z := (b - a).normalized()
	var x := Vector3.UP.cross(z).normalized()
	if absf(z.y) > 0.99:
		x = Vector3.RIGHT
	return _add_box(asm, key, (a + b) * 0.5, Basis(x, z.cross(x), z), Vector3(section.x, section.y, a.distance_to(b)), occlusion)


# ------------------------------------------------------------------------------ stud walls

## w: {"a", "b": plan points, "level", "y0": 0 for a full wall, door-head height for a header}
func _build_wall(asm: Assembly, w: Dictionary) -> void:
	var level := asm.levels[int(w["level"])]
	var a: Vector2 = w["a"]
	var b: Vector2 = w["b"]
	var length := a.distance_to(b)
	var base := float(level["floor"]) + float(w["y0"])
	var top := float(level["ceil"])
	var height := top - base
	if length < 0.06 or height < 0.06:
		return
	var header := float(w["y0"]) > 0.5
	var d := (b - a) / length
	var n := d.orthogonal()
	var front := _facing(n)
	var at := func(s: float, y: float, off: float) -> Vector3:
		var q: Vector2 = a + d * s + n * off
		return Vector3(q.x, y, q.y)

	# Plates
	var plate := 0.038
	_add_box(asm, "wood", at.call(length * 0.5, base + plate * 0.5, 0.0), front, Vector3(length, plate, STUD_D), 0.8)
	_add_box(asm, "wood", at.call(length * 0.5, top - plate, 0.0), front, Vector3(length, plate * 2.0, STUD_D), 0.7)

	var n_bays := maxi(1, roundi(length / STUD_BAY))
	var bw := length / float(n_bays)
	var stud_h := height - plate * 3.0
	var stud_y := base + plate + stud_h * 0.5
	# A header under a low ceiling is all plates: no room left for cripple studs
	for i in range(n_bays + 1 if stud_h > MIN_BOX else 0):
		_add_stud(asm, at.call(clampf(bw * float(i), 0.019, length - 0.019), stud_y, 0.0), front, stud_h, int(w["level"]))

	var rows: Array[Vector2] = [Vector2(base, top)]
	if not header and height > PANEL_SPLIT + 0.4:
		rows = [Vector2(base, base + PANEL_SPLIT), Vector2(base + PANEL_SPLIT, top)]
	for i in range(n_bays):
		var bay := Bay.new()
		var mid := bw * (float(i) + 0.5)
		if bw > 0.72 and stud_h > 0.1:
			bay.mid_stud = _add_stud(asm, at.call(mid, stud_y, 0.0), front, stud_h, int(w["level"]))
			bay.mid_stud.bay = bay
		for row in range(rows.size()):
			var y0 := rows[row].x
			var y1 := rows[row].y
			for side: float in [1.0, -1.0]:
				_add_wall_panel(asm, bay, at.call(mid, 0.5 * (y0 + y1), side * (WALL_T - BOARD_T) * 0.5), _facing(n * side),
					Vector3(bw, y1 - y0, BOARD_T), int(w["level"]), row == 0 and not header)
			# About half the cavities are insulated
			if not header and _rng.randf() < 0.5:
				var spaces: Array = [[mid, bw - 0.05]] if bay.mid_stud == null else [[mid - bw * 0.25, bw * 0.5 - 0.045], [mid + bw * 0.25, bw * 0.5 - 0.045]]
				for sp: Array in spaces:
					var e := _add_box(asm, "batt", at.call(float(sp[0]), 0.5 * (y0 + y1), 0.0), front * Basis(Vector3.RIGHT, PI * 0.5),
						Vector3(float(sp[1]), 0.10, (y1 - y0) * 0.96), 0.8)
					bay.fill.append([e[0], e[1], row])
		if rows.size() > 1:
			for side: float in [1.0, -1.0]:
				var fb := _facing(n * side)
				var fx := Transform3D(fb * Basis.from_scale(Vector3(bw, height, BOARD_T)), at.call(mid, base + height * 0.5, side * (WALL_T - BOARD_T) * 0.5))
				var rb := _batch(asm, "panel_rim")
				bay.full_rims.append([fb.z, [rb, rb.add(fx, _seed_color(), false), fx]])
		if not header:
			bay.wires = _add_box(asm, "romex_yellow", at.call(mid, base + 0.46, 0.012), front, Vector3(bw + 0.004, 1.0, 1.0), 0.8)

	# Painted end caps double as door jambs; headers get a head jamb
	if header:
		_add_box(asm, "trim", at.call(length * 0.5, base - 0.009, 0.0), front, Vector3(length, 0.018, WALL_T + 0.03))
		for side: float in [1.0, -1.0]:
			_add_box(asm, "trim", at.call(length * 0.5, base + 0.045, side * (WALL_T * 0.5 + 0.008)), front, Vector3(length + 0.16, 0.09, 0.016))
	else:
		if int(w["level"]) > 0:                  # seen from below where a wall runs beside the stairwell
			_add_box(asm, "trim", at.call(length * 0.5, base - 0.006, 0.0), front, Vector3(length, 0.012, WALL_T + 0.012))
		for s: float in [-0.007, length + 0.007]:
			_add_box(asm, "trim", at.call(s, base + height * 0.5, 0.0), front, Vector3(0.014, height - 0.002, WALL_T + 0.012))


func _add_stud(asm: Assembly, at: Vector3, b: Basis, h: float, level: int) -> Part:
	var p := _add_part(asm, Kind.STUD, at, b, Vector3(JOIST_W, h, STUD_D), level)
	p.main = _add_box(asm, "wood", at, b, p.size, 0.8)
	return p


func _add_wall_panel(asm: Assembly, bay: Bay, at: Vector3, b: Basis, size: Vector3, level: int, baseboard: bool) -> void:
	# The collider reaches into the cavity: 20 mm alone is easy to tunnel through
	var p := _add_part(asm, Kind.WALL, at, b, size, level, Vector3(size.x, size.y, 0.05))
	(p.body.get_child(0) as CollisionShape3D).position.z = -0.015
	p.bay = bay
	bay.panels.append(p)
	p.main = _add_box(asm, "panel_base" if baseboard else "panel", at, b, size)
	var turn := Basis(Vector3.BACK, PI) if p.seed_f > 0.5 else Basis.IDENTITY
	var xf := Transform3D(b * Basis.from_scale(size) * turn, at)
	var rb := _batch(asm, "panel_rim")
	p.rim = [rb, rb.add(xf, _seed_color(), false), xf]


# ------------------------------------------------------------------------------ shell, doors, windows

## Boxes along every outline edge with holes for the openings.
func _build_shell_colliders(asm: Assembly, walls: Array, y0: float, y1: float, openings: Array[Dictionary], thick: float, lining: float = 0.0) -> void:
	var paint_top := 0.0                     # board stops at the top ceiling; above it is bare attic
	for lv in asm.levels:
		paint_top = maxf(paint_top, float(lv["ceil"]) + BOARD_T)
	for w: Array in walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var length := a.distance_to(b)
		if length < 0.15:
			continue
		var d := (b - a) / length
		var n := _inward(walls, w)
		var cuts: Array = []
		for o in openings:
			var rel: Vector2 = (o["pos"] as Vector2) - a
			var s := rel.dot(d)
			if absf(rel.dot(n)) < 0.40 and absf(d.dot(o["dir"])) > 0.9 and s > 0.0 and s < length:
				cuts.append([s - float(o["width"]) * 0.5, s + float(o["width"]) * 0.5, float(o["y0"]), float(o["y1"])])
		cuts.sort_custom(func(p: Array, q: Array) -> bool: return p[0] < q[0])
		var pieces: Array = []
		# Openings on different storeys overlap in plan, so split the wall at every opening edge
		var marks: Array[float] = [0.0, length]
		for c: Array in cuts:
			marks.append(clampf(c[0], 0.0, length))
			marks.append(clampf(c[1], 0.0, length))
		marks.sort()
		for i in range(marks.size() - 1):
			if marks[i + 1] - marks[i] < 0.01:
				continue
			var mid := 0.5 * (marks[i] + marks[i + 1])
			var y := y0
			var here := cuts.filter(func(c: Array) -> bool: return mid > float(c[0]) and mid < float(c[1]))
			here.sort_custom(func(p: Array, q: Array) -> bool: return p[2] < q[2])
			for c: Array in here:
				if float(c[2]) - y > 0.02:
					pieces.append([marks[i], marks[i + 1], y, float(c[2])])
				y = maxf(y, float(c[3]))
			if y1 - y > 0.02:
				pieces.append([marks[i], marks[i + 1], y, y1])
		for p: Array in pieces:
			var q := a + d * (0.5 * (float(p[0]) + float(p[1]))) + n * (thick * 0.5)
			var at := Vector3(q.x, 0.5 * (float(p[2]) + float(p[3])), q.y)
			var size := Vector3(float(p[1]) - float(p[0]), float(p[3]) - float(p[2]), thick)
			_box_shape(asm.statics, at, size, _facing(n))
			var painted := minf(float(p[3]), paint_top) - float(p[2])
			if lining > 0.0 and painted > 0.01:
				# Flush with the inner face, or the whole thickness when there is no rendered wall behind it
				var off := n * (thick * 0.5 if lining >= thick else thick * 0.5 + lining * 0.5)
				if lining >= thick:
					off = Vector2.ZERO
				_add_box(asm, "lining", Vector3(at.x + off.x, float(p[2]) + painted * 0.5, at.z + off.y), _facing(n), Vector3(size.x, painted, lining))


func _add_window(asm: Assembly, o: Dictionary) -> void:
	var out: Vector2 = o["out"]
	var q: Vector2 = (o["pos"] as Vector2) - out * float(o["inset"])
	var size := Vector3(float(o["width"]), float(o["y1"]) - float(o["y0"]), 0.008)
	var at := Vector3(q.x, 0.5 * (float(o["y0"]) + float(o["y1"])), q.y)
	var p := _add_part(asm, Kind.WINDOW, at, _facing(out), size, _level_at(asm, at.y), Vector3(size.x, size.y, 0.05))
	p.main = _add_box(asm, "glass", at, p.basis, size)
	var xf := Transform3D(p.basis * Basis.from_scale(size), at)
	var rb := _batch(asm, "glass_rim")
	p.rim = [rb, rb.add(xf, _seed_color(), false), xf]
	asm.windows.append(p)


## Trim on the street side. Head and apron boards reach over `cover` (low, high) to hide what is left of a
## painted-on window around the new opening. Doors pass INF as the low end: no apron.
func _outside_casing(asm: Assembly, o: Dictionary, cover: Vector2) -> void:
	var b := _facing(o["out"])
	var w := float(o["width"])
	var y0 := float(o["y0"])
	var y1 := float(o["y1"])
	var c: Vector2 = (o["pos"] as Vector2) + (o["out"] as Vector2) * 0.045
	for s: float in [-1.0, 1.0]:
		_add_box(asm, "trim", Vector3(c.x, 0.5 * (y0 + y1), c.y) + b.x * (s * (w * 0.5 + 0.06)), b, Vector3(0.14, y1 - y0 + 0.02, 0.05))
	var head := maxf(0.17, cover.y - y1)
	_add_box(asm, "trim", Vector3(c.x, y1 + head * 0.5 - 0.005, c.y), b, Vector3(w + 0.30, head, 0.06))
	if cover.x != INF:
		var apron := maxf(0.10, y0 - cover.x)
		_add_box(asm, "trim", Vector3(c.x, y0 - apron * 0.5, c.y), b, Vector3(w + 0.26, apron, 0.05))
		_add_box(asm, "trim", Vector3(c.x, y0 - 0.01, c.y), b, Vector3(w + 0.36, 0.05, 0.12))


func _window_frame(asm: Assembly, o: Dictionary) -> void:
	var out: Vector2 = o["out"]
	var b := _facing(out)
	var w := float(o["width"])
	var y0 := float(o["y0"])
	var y1 := float(o["y1"])
	var c: Vector2 = (o["pos"] as Vector2) - out * 0.08
	var mid := Vector3(c.x, 0.5 * (y0 + y1), c.y)
	for s: float in [-1.0, 1.0]:
		_add_box(asm, "trim", mid + b.x * (s * (w * 0.5 - 0.02)), b, Vector3(0.05, y1 - y0, 0.28))
		_add_box(asm, "trim", mid + Vector3.UP * (s * ((y1 - y0) * 0.5 - 0.02)), b, Vector3(w + 0.06, 0.05, 0.30))
	_add_box(asm, "trim", mid, b, Vector3(w, 0.035, 0.05))


func _add_entry_door(asm: Assembly, o: Dictionary) -> void:
	var out: Vector2 = o["out"]
	var q: Vector2 = (o["pos"] as Vector2) - out * float(o["inset"])
	var b := _facing(out)
	var floor_y := float(asm.levels[0]["floor"])
	var width := float(o["width"])
	var y1 := float(o["y1"])
	var dw := minf(clampf(width - 0.10, 0.76, 1.06), width)
	var at := Vector3(q.x, floor_y, q.y)
	# Fill whatever the door does not: sidelights become panels, and a panel closes the space above
	var side := (width - dw) * 0.5
	for s: float in [-1.0, 1.0]:
		if side < 0.005:
			break                                # the door fills a narrow opening by itself
		var c := at + b.x * (s * (dw * 0.5 + side * 0.5)) + Vector3.UP * (y1 - floor_y) * 0.5
		_add_box(asm, "trim", c, b, Vector3(side, y1 - floor_y, 0.16))
		_box_shape(asm.statics, c, Vector3(side, y1 - floor_y, 0.16), b)
	var head := y1 - (floor_y + DOOR_H)
	if head > 0.02:
		var c := at + Vector3.UP * (DOOR_H + head * 0.5)
		_add_box(asm, "trim", c, b, Vector3(dw, head, 0.14))
		_box_shape(asm.statics, c, Vector3(dw, head, 0.14), b)
	_add_box(asm, "deck", at + Vector3.DOWN * 0.03, b, Vector3(width, 0.062, 0.34))     # sill across the wall thickness
	_add_door(asm, at, b, dw, 0, Color(0.36, 0.10, 0.07))


## Closes the partition doorway farthest from the entry.
func _add_interior_door(asm: Assembly, partitions: Array, entry: Dictionary) -> void:
	var best: Dictionary = {}
	var far := -1.0
	var from: Vector2 = entry.get("pos", Vector2.ZERO)
	for w: Dictionary in partitions:
		var width: float = (w["a"] as Vector2).distance_to(w["b"])
		if int(w["level"]) != 0 or float(w["y0"]) < 1.9 or width < 0.7 or width > 1.25:
			continue
		var d := ((w["a"] as Vector2) + (w["b"] as Vector2)).distance_to(from * 2.0)
		if d > far:
			far = d
			best = w
	if best.is_empty():
		return
	var a: Vector2 = best["a"]
	var b: Vector2 = best["b"]
	var mid := (a + b) * 0.5
	_add_door(asm, Vector3(mid.x, float(asm.levels[0]["floor"]), mid.y), _facing((b - a).orthogonal().normalized()),
		a.distance_to(b) - 0.045, 0, Color(0.86, 0.84, 0.78))


func _add_door(asm: Assembly, foot: Vector3, b: Basis, width: float, level: int, tint: Color) -> void:
	var size := Vector3(width, DOOR_H - 0.02, 0.045)
	var p := _add_part(asm, Kind.DOOR, foot + Vector3.UP * (DOOR_H * 0.5), b, size, level, Vector3(width, size.y, 0.07))
	# Re-hang the body on a hinge at the door edge
	p.hinge = Node3D.new()
	p.hinge.name = "Hinge_%d" % p.id
	p.hinge.transform = Transform3D(b, p.pos - b.x * width * 0.5)
	asm.remove_child(p.body)
	asm.add_child(p.hinge)
	p.hinge.add_child(p.body)
	p.body.transform = Transform3D(Basis.IDENTITY, Vector3(width * 0.5, 0.0, 0.0))
	p.mat = (_mats["door"] as ShaderMaterial).duplicate() as ShaderMaterial
	p.mat.set_shader_parameter("base_color", tint)
	var mi := MeshInstance3D.new()
	mi.mesh = _door_mesh(size)
	mi.set_surface_override_material(0, p.mat)
	mi.set_surface_override_material(1, _mats["brass"])
	mi.layers = RENDER_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF     # thin panels shadow themselves in stripes
	p.body.add_child(mi)
	asm.doors.append(p)


func _finish(asm: Assembly) -> void:
	var top := 0.0
	for lv in asm.levels:
		top = maxf(top, float(lv.get("attic_y", lv["ceil"])))
	var box := AABB(Vector3(-asm.half.x - 3.0, -2.0, -asm.half.y - 3.0), Vector3(asm.half.x * 2.0 + 6.0, top + 4.0, asm.half.y * 2.0 + 6.0))
	var setup_for: Dictionary = {
		"tile": ["tile", "board"], "tile_rim": ["tile_rim", "board_2s"], "panel": ["panel", "board"], "panel_base": ["panel_base", "board"],
		"panel_rim": ["panel_rim", "board_2s"], "wood": ["box", "wood"], "deck": ["box", "deck"], "batt": ["batt", "batt"],
		"romex_yellow": ["romex", "romex_yellow"], "romex_white": ["romex", "romex_white"], "trim": ["box", "trim"],
		"lining": ["box", "lining"], "glass": ["box", "glass"], "glass_rim": ["glass_rim", "glass"], "concrete": ["box", "concrete"], "floor": ["box", "floor"],
	}
	asm.scorch_size = Vector2i((asm.half * 2.0 / CHAR_CELL).ceil())
	asm.scorch.resize(asm.scorch_size.x * asm.scorch_size.y * asm.levels.size())
	asm.attic_scorch.resize(asm.scorch_size.x * asm.scorch_size.y)
	for e: Array in asm.attic:
		var o := (e[0] as Batch).xfs[int(e[1])].origin
		var cx := clampi(int((o.x + asm.half.x) / CHAR_CELL), 0, asm.scorch_size.x - 1)
		e.append(clampi(int((o.z + asm.half.y) / CHAR_CELL), 0, asm.scorch_size.y - 1) * asm.scorch_size.x + cx)
	asm.ember.resize(asm.scorch.size())
	asm.wet.resize(asm.scorch.size())
	asm.aged_at = _clock
	for p in asm.parts:
		p.cell = _scorch_index(asm, p.pos)
	_upload_scorch(asm)
	var storey := 100.0 if asm.levels.size() < 2 else float(asm.levels[1]["base"]) - float(asm.levels[0]["base"])
	var own: Dictionary = {}
	for key: String in ["board", "board_2s", "trim", "lining", "wood", "deck"]:
		var m := (_mats[key] as ShaderMaterial).duplicate() as ShaderMaterial
		m.set_shader_parameter("state_map", asm.scorch_tex)
		m.set_shader_parameter("to_assembly", Projection(asm.global_transform.affine_inverse()))
		m.set_shader_parameter("state_area", Vector4(asm.half.x, asm.half.y, float(asm.scorch_size.x) * CHAR_CELL, float(asm.scorch_size.y) * CHAR_CELL))
		m.set_shader_parameter("state_levels", Vector3(float(asm.levels.size()), storey, float(asm.levels[0]["base"])))
		own[key] = m
	asm.mats = own
	asm.bounds = AABB(Vector3(-90.0, -4.0, -90.0), Vector3(180.0, top + 10.0, 180.0))     # breaches can be anywhere on a big building
	for key: String in asm.batches:
		var s: Array = setup_for[key]
		(asm.batches[key] as Batch).build("MM_" + key, _meshes[s[0]], own.get(s[1], _mats[s[1]]), asm, box,
			asm.source == "obb" and key in ["lining", "deck"])     # outer buildings cast no shadow, so sun would leak in


# ------------------------------------------------------------------------------ streamed colliders

func _detach_streamed_collider(asm: Assembly) -> void:
	if not is_instance_valid(streamer):
		return
	var table := streamer._cell_walkins if asm.source == "walkin" else streamer._cell_obbs
	var key := _stream_cell(asm)
	if table.has(key):
		(table[key] as Array).erase(asm.record)
		_rebuild_streamed_cell(asm)


func _stream_cell(asm: Assembly) -> Vector2i:
	return Vector2i(floori(float(asm.record[0]) / CollisionStreamer.CELL_SIZE), floori(float(asm.record[1]) / CollisionStreamer.CELL_SIZE))


func _rebuild_streamed_cell(asm: Assembly) -> void:
	var key := _stream_cell(asm)
	if streamer._loaded_cells.has(key):
		var old: Node = streamer._loaded_cells[key]
		if is_instance_valid(old):
			old.queue_free()
		streamer._loaded_cells[key] = streamer._build_cell(key)   # same frame, so nobody falls through


# ------------------------------------------------------------------------------ editing the rendered shell

func _shell_meshes(name_part: String) -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	if not is_instance_valid(world_root):
		return out
	for n in world_root.find_children("*%s*" % name_part, "MeshInstance3D", true, false):
		if (n as MeshInstance3D).mesh != null:
			out.append(n)
	return out


## Reads the real outline, eave height and window panes of one building from the rendered meshes.
func _scan_shell(asm: Assembly, obb: AABB, wall_names: Array) -> Dictionary:
	var out := {"walls": [], "windows": [], "top": -INF}
	var grown := obb.grow(0.3)
	for wall_name: String in wall_names:
		for mi in _shell_meshes(wall_name):
			var to_local := asm.global_transform.affine_inverse() * mi.global_transform
			var near := to_local.affine_inverse() * grown
			if not near.intersects(mi.get_aabb()):
				continue
			for s in range(mi.mesh.get_surface_count()):
				var arr := mi.mesh.surface_get_arrays(s)
				var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
				var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
				for i in range(0, idx.size(), 3):
					if not near.has_point(v[idx[i]]):
						continue
					var t: Array[Vector3] = [to_local * v[idx[i]], to_local * v[idx[i + 1]], to_local * v[idx[i + 2]]]
					if not (grown.has_point(t[0]) and grown.has_point(t[1]) and grown.has_point(t[2])):
						continue
					# Only the foundation reaches a metre below grade: its bottom edges are the footprint
					for k in range(3):
						var a := t[k]
						var b := t[(k + 1) % 3]
						var c := t[(k + 2) % 3]
						if a.y < -1.0 and absf(a.y - b.y) < 0.04 and c.y > a.y + 0.5 and Vector2(a.x - b.x, a.z - b.z).length() > 0.15:
							out["walls"].append([Vector2(a.x, a.z), Vector2(b.x, b.z)])
							out["top"] = maxf(out["top"], c.y)
		if not (out["walls"] as Array).is_empty():
			break
	if asm.source != "walkin":
		return out

	var seen: Dictionary = {}
	for mi in _shell_meshes("InnerGlass"):
		var to_local := asm.global_transform.affine_inverse() * mi.global_transform
		var near := to_local.affine_inverse() * grown
		if not near.intersects(mi.get_aabb()):
			continue
		var original := _original_mesh(mi)
		for s in range(original.get_surface_count()):
			var arr := original.surface_get_arrays(s)
			var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
			for i in range(0, idx.size(), 3):
				if not near.has_point(v[idx[i]]):
					continue
				var a := to_local * v[idx[i]]
				var b := to_local * v[idx[i + 1]]
				var c := to_local * v[idx[i + 2]]
				if not (grown.has_point(a) and grown.has_point(b) and grown.has_point(c)):
					continue
				# Half of a rectangular pane: its two far corners span the whole pane
				var pair: Array[Vector3] = [a, b]
				for q: Array in [[b, c], [c, a]]:
					if (q[0] as Vector3).distance_to(q[1]) > pair[0].distance_to(pair[1]):
						pair = [q[0], q[1]]
				var mid := (pair[0] + pair[1]) * 0.5
				var key := Vector3i((mid * 10.0).round())
				var d := Vector2(pair[1].x - pair[0].x, pair[1].z - pair[0].z)
				if seen.has(key) or d.length() < 0.2:
					continue
				seen[key] = true
				out["windows"].append({"pos": Vector2(mid.x, mid.z), "dir": d.normalized(), "width": d.length(),
					"y0": minf(pair[0].y, pair[1].y), "y1": maxf(pair[0].y, pair[1].y)})
	# Move panes from mid-wall to the outline, which is how openings are described here
	var walls: Array = out["walls"]
	var on_wall: Array = []
	for w: Dictionary in out["windows"]:
		for e: Array in walls:
			var q := Geometry2D.get_closest_point_to_segment(w["pos"], e[0], e[1])
			var along := ((e[1] as Vector2) - (e[0] as Vector2)).normalized()
			if q.distance_to(w["pos"]) < 0.3 and absf(along.dot(w["dir"])) > 0.95:
				w["inset"] = q.distance_to(w["pos"])
				w["out"] = -_inward(walls, e)
				w["pos"] = q
				on_wall.append(w)
				break
	out["windows"] = on_wall
	return out


func _original_mesh(mi: MeshInstance3D) -> Mesh:
	var id := mi.get_instance_id()
	return _mesh_edits[id]["original"] if _mesh_edits.has(id) else mi.mesh


## mode: "drop" removes whole triangles inside a box; "vertical" and "horizontal" clip only faces of that kind.
## "all" clips everything. `frame` places the boxes when they do not line up with the assembly.
func _cut(asm: Assembly, name_part: String, mode: String, boxes: Array, frame: Transform3D = Transform3D.IDENTITY) -> void:
	for mi in _shell_meshes(name_part):
		var to_local := (asm.global_transform * frame).affine_inverse() * mi.global_transform
		var cuts: Array = []
		for b: AABB in boxes:
			var near := to_local.affine_inverse() * b
			if near.intersects(mi.get_aabb()):
				cuts.append({"to_local": to_local, "box": b, "near": near, "mode": mode})
		if cuts.is_empty():
			continue
		var id := mi.get_instance_id()
		if _mesh_edits.has(id) and not is_same(_mesh_edits[id]["result"], mi.mesh):
			# Another script cut stairwells or storefronts into it since: build on that mesh, not on a stale copy
			_mesh_edits.erase(id)
		if not _mesh_edits.has(id):
			_mesh_edits[id] = {"node": mi, "original": mi.mesh, "result": mi.mesh, "cuts": {}}
		var e: Dictionary = _mesh_edits[id]
		if not (e["cuts"] as Dictionary).has(asm.building_id):
			e["cuts"][asm.building_id] = []
		(e["cuts"][asm.building_id] as Array).append_array(cuts)
		if not asm.meshes.has(mi):
			asm.meshes.append(mi)
		_rebuild_mesh(e)


func _rebuild_mesh(e: Dictionary) -> void:
	var mi: MeshInstance3D = e["node"]
	var all: Array = []
	for k: String in e["cuts"]:
		all.append_array(e["cuts"][k])
	mi.mesh = e["original"] if all.is_empty() else _clip_mesh(e["original"], all)
	e["result"] = mi.mesh


func _clip_mesh(src: Mesh, cuts: Array) -> ArrayMesh:
	var out := ArrayMesh.new()
	var reach: AABB = cuts[0]["near"]
	for c: Dictionary in cuts:
		reach = reach.merge(c["near"])
	for s in range(src.get_surface_count()):
		var arr := src.surface_get_arrays(s)
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
		var keep := PackedInt32Array()
		var pieces: Array = []
		for i in range(0, idx.size(), 3):
			var a := v[idx[i]]
			var b := v[idx[i + 1]]
			var c := v[idx[i + 2]]
			var polys: Array = []
			var box := AABB(a, Vector3.ZERO).expand(b).expand(c)
			if box.grow(0.001).intersects(reach):
				polys = [[[a, Vector3(1, 0, 0)], [b, Vector3(0, 1, 0)], [c, Vector3(0, 0, 1)]]]
				var ny := absf((b - a).cross(c - a).normalized().y)
				for cut: Dictionary in cuts:
					if not box.grow(0.001).intersects(cut["near"]):
						continue
					var mode: String = cut["mode"]
					if (mode == "vertical" and ny > 0.5) or (mode == "horizontal" and ny < 0.99):
						continue
					if mode == "drop":
						var tl: Transform3D = cut["to_local"]
						var bx: AABB = cut["box"]
						if bx.has_point(tl * a) and bx.has_point(tl * b) and bx.has_point(tl * c):
							polys = []
						continue
					var next: Array = []
					for poly: Array in polys:
						next.append_array(_outside_box(poly, cut["to_local"], cut["box"]))
					polys = next
				if polys.size() != 1 or (polys[0] as Array).size() != 3 or not (polys[0][0][1] as Vector3).is_equal_approx(Vector3(1, 0, 0)):
					for poly: Array in polys:
						pieces.append([idx[i], idx[i + 1], idx[i + 2], poly])
					continue
			keep.append(idx[i])
			keep.append(idx[i + 1])
			keep.append(idx[i + 2])
		_append_pieces(arr, keep, pieces)
		if keep.is_empty():
			keep = PackedInt32Array([0, 0, 0])        # keeps surface numbers and material overrides aligned
		arr[Mesh.ARRAY_INDEX] = keep
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		out.surface_set_material(s, src.surface_get_material(s))
	return out


## Parts of a convex polygon outside an axis-aligned box. Corners are [position, source vertex weights].
func _outside_box(poly: Array, to_local: Transform3D, box: AABB) -> Array:
	var outside: Array = []
	var rest := poly
	for axis in range(3):
		for side: float in [-1.0, 1.0]:
			var lim := box.end[axis] if side > 0.0 else box.position[axis]
			var far: Array = []
			var near: Array = []
			for i in range(rest.size()):
				var p: Array = rest[i]
				var q: Array = rest[(i + 1) % rest.size()]
				var dp := ((to_local * (p[0] as Vector3))[axis] - lim) * side
				var dq := ((to_local * (q[0] as Vector3))[axis] - lim) * side
				(far if dp > 0.0 else near).append(p)
				if (dp > 0.0) != (dq > 0.0):
					var t := dp / (dp - dq)
					var m: Array = [(p[0] as Vector3).lerp(q[0], t), (p[1] as Vector3).lerp(q[1], t)]
					far.append(m)
					near.append(m)
			if near.size() < 3:
				return [poly]                         # no overlap with the box
			if far.size() >= 3:
				outside.append(far)
			rest = near
	return outside


func _append_pieces(arr: Array, keep: PackedInt32Array, pieces: Array) -> void:
	if pieces.is_empty():
		return
	var count := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	for ch in range(Mesh.ARRAY_MAX):
		if ch == Mesh.ARRAY_INDEX or arr[ch] == null:
			continue
		var data: Variant = arr[ch]
		var stride := 0
		if data is PackedFloat32Array or data is PackedInt32Array or data is PackedByteArray:
			stride = int(data.size() / count)
		for pc: Array in pieces:
			for corner: Array in pc[3]:
				var w: Vector3 = corner[1]
				if stride == 0:
					data.append(data[pc[0]] * w.x + data[pc[1]] * w.y + data[pc[2]] * w.z)
				else:
					for k in range(stride):
						data.append(data[pc[0] * stride + k] * w.x + data[pc[1] * stride + k] * w.y + data[pc[2] * stride + k] * w.z)
		arr[ch] = data
	var at := count
	for pc: Array in pieces:
		var n: int = (pc[3] as Array).size()
		for k in range(1, n - 1):
			keep.append(at)
			keep.append(at + k)
			keep.append(at + k + 1)
		at += n


# ============================================================================== tools

## hit_pos may be the tool tip or the operator's eye: the swing is traced from there along hit_dir.
## Striking a building that is not active yet activates it. A blow on an outside wall reports "exterior": true.
func apply_tool_hit(hit_pos: Vector3, hit_dir: Vector3, tool_id: String, reach_m: float = 3.2) -> Dictionary:
	var miss := {"hit": false, "opened": false, "kind": "", "tool": tool_id}
	if hit_dir.length_squared() < 1e-6:
		return miss
	var dir := hit_dir.normalized()
	var reach := reach_m + (NY_HOOK_EXTRA_REACH if tool_id == "ny_hook" else 0.0)
	var fresh: Dictionary = {}
	if auto_activate_on_hit and tool_id in BREACH_TOOLS:
		fresh = _activate_struck(hit_pos, dir, reach)
	if assemblies.is_empty():
		return miss
	var found := _find_target(hit_pos, dir, tool_id, reach, fresh)
	if found.is_empty():
		return miss
	if found.has("shell"):
		return _hit_shell(found["shell"], found["at"], dir, tool_id)
	var p: Part = found["part"]
	var at: Vector3 = found["at"]
	var range_v: Vector2 = (TOOLS.get(tool_id, OTHER_TOOL) as Array)[p.kind]
	var damage := _rng.randf_range(range_v.x, range_v.y)
	_make_current(p.asm)
	_damage(p, damage, at, dir)
	var opened := 1 if p.opened else 0
	if p.kind == Kind.CEILING and tool_id in HOOK_TOOLS and p.opened and _rng.randf() < (0.60 if tool_id == "ny_hook" else 0.45):
		# The hook often brings the next sheet down with it, on the operator's side
		var next := _neighbour_tile(p, hit_pos)
		if next != null:
			_open_ceiling(next, -dir)
			opened += 1
	elif p.kind == Kind.WALL and p.opened:
		for q in p.bay.panels:
			if not q.opened and q.basis.z.dot(p.basis.z) > 0.9:
				_set_integrity(q, q.integrity - 0.30)       # the sheet above or below cracks too
	return {
		"hit": true, "opened": p.opened, "panels_opened": opened, "kind": KIND_NAMES[p.kind], "tool": tool_id,
		"damage": damage, "integrity": p.integrity, "char_level": p.char_level, "position": at,
		"part_id": p.id, "building_id": p.asm.building_id,
		"passable": p.kind == Kind.WALL and p.bay != null and p.bay.is_clear(),
	}


## `fresh` is what _activate_struck() returned: bodies added this frame are not in the physics space yet, so the
## blow that opened the building up is resolved from the geometry alone.
func _find_target(from: Vector3, dir: Vector3, tool_id: String, reach: float, fresh: Dictionary = {}) -> Dictionary:
	var stop := from + dir * reach
	var start := from - dir * 0.15
	var hit: Dictionary = {}
	var shell: Assembly = null               # the swing ended on this building's outside wall
	var from_outside := false
	if not fresh.is_empty():
		if fresh.has("at"):
			hit = {"position": fresh["at"], "normal": -dir}
			stop = fresh["at"]
			shell = fresh["asm"]
			var lf := shell.global_transform.affine_inverse() * start
			from_outside = not _inside(shell.outline, Vector2(lf.x, lf.z))
	elif is_inside_tree():
		var q := PhysicsRayQueryParameters3D.create(start, stop, LAYER_WALL)
		q.hit_from_inside = true
		hit = get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			var body := hit["collider"] as Node
			if body.has_meta("destructible_part"):
				var p: Part = body.get_meta("destructible_part")
				if not p.opened and not (tool_id in HOOK_TOOLS and p.kind == Kind.STUD):
					return {"part": p, "at": hit["position"]}
			elif body.get_parent() is Assembly and body == (body.get_parent() as Assembly).statics:
				shell = body.get_parent()
				var lf := shell.global_transform.affine_inverse() * start
				from_outside = not _inside(shell.outline, Vector2(lf.x, lf.z))
			stop = hit["position"]

	# The hook is raised until it meets the ceiling, so a roughly upward swing is enough
	if tool_id in HOOK_TOOLS and dir.y > 0.25:
		var tile := _tile_hit(start, dir, reach + 0.6)
		if not tile.is_empty():
			return tile

	# Glancing blow: nearest intact piece around the end of the swing, then around the start
	for probe: Vector3 in [stop, from]:
		var best: Part = null
		var best_d := 0.55
		for a in assemblies:
			var lp := a.global_transform.affine_inverse() * probe
			for p in _parts_near(a, lp, 1.6):
				if p.opened or (p.kind == Kind.STUD and tool_id in HOOK_TOOLS):
					continue
				if from_outside and a == shell and p.kind != Kind.DOOR and p.kind != Kind.WINDOW:
					continue                                    # a partition on the far side of this wall
				var d := p.distance(lp)
				if d < best_d:
					best_d = d
					best = p
		if best != null:
			return {"part": best, "at": probe if best_d < 0.05 else best.world_pos().lerp(probe, 0.5)}
	# A zero normal means the ray began inside the wall: the tool tip was already buried in it
	if shell != null and absf((hit["normal"] as Vector3).y) < 0.5:
		return {"shell": shell, "at": hit["position"]}
	return {}


## Opens up the building this swing lands on, if it is not active yet. Swings at thin air never activate anything.
## Returns {"asm", "at"} for a struck wall, {"asm"} from inside a house, {} when there was nothing to activate.
func _activate_struck(from: Vector3, dir: Vector3, reach: float) -> Dictionary:
	var at := from
	var near: Dictionary = {}
	var on_wall := false
	if is_inside_tree():
		var q := PhysicsRayQueryParameters3D.create(from - dir * 0.15, from + dir * reach, LAYER_WALL)
		q.hit_from_inside = true
		var hit := get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			var body := hit["collider"] as Node
			if body.has_meta("destructible_part") or body.get_parent() is Assembly:
				return {}
			at = hit["position"]
			on_wall = true
			near = _nearest_record(at)
	if near.is_empty():
		# Inside a walk-in house the ceiling has no collider until the house is active
		near = _nearest_record(from, true)
		if float(near["distance"]) > 0.0:
			return {}
	var rec: Array = near["record"]
	if rec.is_empty() or float(near["distance"]) > STRIKE_GAP or at.distance_to(from) > AUTO_ACTIVATE_DIST:
		return {}
	if at.y > float(rec[7] if near["walkin"] else rec[6]) + 1.0 or _is_furnished_shop(rec, near["walkin"]):
		return {}
	for a in assemblies:
		if is_same(a.record, rec):
			return {}
	activate_building_near(at)
	return {"asm": active, "at": at} if on_wall else {"asm": active}


# ============================================================================== outside walls

func _hit_shell(asm: Assembly, at: Vector3, dir: Vector3, tool_id: String) -> Dictionary:
	var lp := asm.global_transform.affine_inverse() * at
	var spot := _wall_spot(asm, Vector2(lp.x, lp.z), Vector2.ZERO, 0.0)
	var range_v: Vector2 = (TOOLS.get(tool_id, OTHER_TOOL) as Array)[Kind.WALL]
	var damage := _rng.randf_range(range_v.x, range_v.y) * SHELL_TOUGHNESS
	var lv := _level_at(asm, lp.y)
	var cell := Vector3i(int(spot["edge"]), floori(float(spot["s"]) / SHELL_CELL), lv)
	var left := maxf(0.0, float(asm.shell_hp.get(cell, 1.0)) - damage)
	asm.shell_hp[cell] = left
	_make_current(asm)
	var opened := left <= OPEN_AT
	if opened:
		var level := asm.levels[lv]
		var y0 := float(level["floor"])
		var y1 := minf(y0 + 2.05, float(level["ceil"]) - 0.12)
		if lp.y > y1 + 0.4:                                     # from a ladder, above the top ceiling
			y0 = lp.y - 0.7
			y1 = lp.y + 0.7
		_breach_shell(asm, spot, 1.05, y0, y1, false)
		for i in range(5):
			_spawn_debris("masonry" if i < 2 else ("timber" if i == 2 else "drywall"), at - dir * 0.2 + Vector3(0.0, _rng.randf_range(-0.5, 0.4), 0.0),
				-dir * _rng.randf_range(0.6, 2.0) + Vector3(_rng.randf_range(-0.5, 0.5), 0.4, _rng.randf_range(-0.5, 0.5)), 0.7)
		_splinters(at, -dir, 4)
		_puff(at, Vector3(0.45, 0.8, 0.45), Color(0.80, 0.74, 0.68, 0.55), 36, 1.1)
		_play("crunch", at, 2.0, 0.85)
		wall_breached.emit(at, asm.building_id)
	else:
		_splinters(at, -dir, 2)
		_spawn_debris("masonry", at - dir * 0.12, -dir * 1.4, 0.35)
		_puff(at, Vector3(0.12, 0.12, 0.12), Color(0.78, 0.72, 0.66, 0.5), 12, 0.6)
	_play("chop", at, 0.0, 0.82)
	return {
		"hit": true, "opened": opened, "panels_opened": 1 if opened else 0, "kind": "wall", "tool": tool_id, "exterior": true,
		"damage": damage, "integrity": left, "char_level": 0.0, "position": at, "part_id": 0,
		"building_id": asm.building_id, "passable": opened,
	}


## Point on the outside wall nearest to `p`: {"edge", "s", "length", "a", "d", "inward"}. With `heading` given,
## walls facing the blow win over nearer ones it would only graze, and short jogs lose out to walls that fit `want_w`.
func _wall_spot(asm: Assembly, p: Vector2, heading: Vector2, want_w: float) -> Dictionary:
	var best: Dictionary = {}
	var best_score := INF
	for i in range(asm.outline.size()):
		var a: Vector2 = asm.outline[i][0]
		var b: Vector2 = asm.outline[i][1]
		var length := a.distance_to(b)
		if length < 0.3:
			continue
		var inward := _inward(asm.outline, asm.outline[i])
		var q := Geometry2D.get_closest_point_to_segment(p, a, b)
		var score := q.distance_to(p)
		if heading != Vector2.ZERO:
			score += 2.5 * clampf(0.35 - heading.dot(inward), 0.0, 1.0)
			score += maxf(0.0, want_w - length)
		if score < best_score:
			best_score = score
			best = {"edge": i, "s": a.distance_to(q), "length": length, "a": a, "d": (b - a) / length, "inward": inward}
	return best


## Cuts a real hole through the outside wall: rendered shell, photo facade, colliders, lining and trim.
## Returns the middle of the hole in world space.
func _breach_shell(asm: Assembly, spot: Dictionary, width: float, y0: float, y1: float, wrecked: bool) -> Vector3:
	var length: float = spot["length"]
	var w := minf(width, length)
	var s := clampf(float(spot["s"]), w * 0.5, length - w * 0.5)
	var inward: Vector2 = spot["inward"]
	var q: Vector2 = (spot["a"] as Vector2) + (spot["d"] as Vector2) * s
	var frame := Transform3D(_facing(-inward), Vector3(q.x, y0, q.y))      # X along the wall, Y up, Z outward
	var h := y1 - y0
	var mid := asm.global_transform * (frame * Vector3(0.0, h * 0.5, 0.0))
	for b in asm.breaches:
		if int(b["edge"]) == int(spot["edge"]) and absf(float(b["s"]) - s) + w * 0.5 <= float(b["w"]) * 0.5 + 0.25 \
				and float(b["y0"]) < y1 and float(b["y1"]) > y0:
			return mid                                          # already open here
	asm.breaches.append({"edge": spot["edge"], "s": s, "w": w, "y0": y0, "y1": y1, "frame": frame})

	var hole := AABB(Vector3(-w * 0.5, 0.0, -SHELL_T - 0.24), Vector3(w, h, SHELL_T + 0.24 + 0.36))
	for shell_name: String in ["InnerWall", "ChunkWall", "InnerGlass", "AIChunk", "AIHero"]:
		_cut(asm, shell_name, "all", [hole], frame)
	_carve_colliders(asm.statics, frame, hole)
	var tag := "~%d" % asm.breaches.size()
	_carve_boxes(asm, "lining", frame, hole, tag)
	_carve_boxes(asm, "trim", frame, hole, tag)

	# Openings that were in the way
	var inv := frame.affine_inverse()
	for p in asm.windows + asm.doors:
		if not hole.grow(0.12).has_point(inv * p.pos):
			continue
		if p.kind == Kind.WINDOW:
			_shatter(p, Vector3.ZERO, 0.0)
			(p.rim[0] as Batch).hide(int(p.rim[1]))
		else:
			_force_door(p, asm.global_transform.basis * -frame.basis.z)
			p.hinge.visible = false
			_disable_body(p)

	# A building with no interior behind this wall gets a bare room, so the hole does not look into nothing
	var behind := frame * Vector3(0.0, 0.5, -1.0)
	if asm.source == "obb" and not _inside(asm.walls, Vector2(behind.x, behind.z)):
		_add_bare_room(asm, frame, w, h, tag)

	# Torn edges on both faces, and the framing that shows in the thickness of the wall
	var rim := Batch.new()
	for z: float in [0.012, -SHELL_T - 0.012]:
		rim.add(frame * Transform3D(Basis.from_scale(Vector3(w + 0.05, h + 0.05, 0.03)) * (Basis(Vector3.BACK, PI) if z < 0.0 else Basis.IDENTITY),
			Vector3(0.0, h * 0.5, z)), _seed_color())
	asm.batches["rim" + tag] = rim
	rim.build("MM_BreachRim_%d" % asm.breaches.size(), _meshes["panel_rim"], asm.mats["board_2s"], asm, asm.bounds, false)
	var wood := Batch.new()
	var stud := func(at: Vector3, size: Vector3, lean: float) -> void:
		wood.add(frame * Transform3D(Basis(Vector3.BACK, lean) * Basis.from_scale(size), at), _seed_color(0.85))
	for side: float in [-1.0, 1.0]:
		stud.call(Vector3(side * (w * 0.5 + 0.005), h * 0.5, -SHELL_T * 0.5), Vector3(JOIST_W, h, SHELL_T - 0.03), 0.0)
	stud.call(Vector3(0.0, h + 0.005, -SHELL_T * 0.5), Vector3(w, JOIST_W, SHELL_T - 0.03), 0.0)
	if wrecked:
		# Snapped studs still nailed to the plates
		var n := int(w / 0.41)
		for i in range(1, n):
			var x := -w * 0.5 + w * float(i) / float(n)
			var up := _rng.randf_range(0.08, 0.34)
			var down := _rng.randf_range(0.15, 0.55)
			stud.call(Vector3(x, up * 0.5, -SHELL_T * 0.5), Vector3(JOIST_W, up, STUD_D), _rng.randf_range(-0.25, 0.25))
			stud.call(Vector3(x, h - down * 0.5, -SHELL_T * 0.5), Vector3(JOIST_W, down, STUD_D), _rng.randf_range(-0.2, 0.2))
	asm.batches["wood" + tag] = wood
	wood.build("MM_BreachWood_%d" % asm.breaches.size(), _meshes["box"], asm.mats["wood"], asm, asm.bounds, false)
	return mid


func _add_bare_room(asm: Assembly, frame: Transform3D, w: float, h: float, tag: String) -> void:
	var rw := w + 1.4
	var depth := 3.4
	var top := h + 0.25
	var z := -SHELL_T - depth * 0.5
	var walls := Batch.new()
	for b: Array in [[Vector3(0.0, top * 0.5, -SHELL_T - depth), Vector3(rw, top, 0.06)], [Vector3(-rw * 0.5, top * 0.5, z), Vector3(0.06, top, depth)],
			[Vector3(rw * 0.5, top * 0.5, z), Vector3(0.06, top, depth)], [Vector3(0.0, top, z), Vector3(rw, 0.06, depth)]]:
		var at: Vector3 = frame * (b[0] as Vector3)
		walls.add(Transform3D(frame.basis * Basis.from_scale(b[1]), at), _seed_color(0.55))
		_box_shape(asm.statics, at, b[1], frame.basis)
	asm.batches["lining_room" + tag] = walls
	walls.build("MM_BreachRoom_%d" % asm.breaches.size(), _meshes["box"], asm.mats["lining"], asm, asm.bounds, true)
	var floor_at := frame * Vector3(0.0, -0.03, z)
	var deck := Batch.new()
	deck.add(Transform3D(frame.basis * Basis.from_scale(Vector3(rw, 0.06, depth)), floor_at), _seed_color(0.7))
	asm.batches["deck" + tag] = deck
	deck.build("MM_BreachFloor_%d" % asm.breaches.size(), _meshes["box"], asm.mats["deck"], asm, asm.bounds, true)
	_box_shape(asm.floors, floor_at - Vector3(0.0, 0.06, 0.0), Vector3(rw, 0.18, depth), frame.basis)


## What is left of a box after taking `hole` out of it, as [centre, size] in the box's own axes.
## Null when they do not overlap.
func _box_minus(box_xf: Transform3D, size: Vector3, frame: Transform3D, hole: AABB) -> Variant:
	var cut := (box_xf.affine_inverse() * frame) * hole
	var lo := -size * 0.5
	var hi := size * 0.5
	for k in range(3):
		if cut.position[k] >= hi[k] - 0.004 or cut.end[k] <= lo[k] + 0.004:
			return null
	var out: Array = []
	for k in range(3):
		if cut.position[k] > lo[k] + 0.01:
			var top := hi
			top[k] = cut.position[k]
			out.append([(lo + top) * 0.5, top - lo])
			lo[k] = cut.position[k]
		if cut.end[k] < hi[k] - 0.01:
			var low := lo
			low[k] = cut.end[k]
			out.append([(low + hi) * 0.5, hi - low])
			hi[k] = cut.end[k]
	return out


func _carve_colliders(body: StaticBody3D, frame: Transform3D, hole: AABB) -> void:
	for n in body.get_children():
		var cs := n as CollisionShape3D
		if cs == null or not cs.shape is BoxShape3D or cs.is_queued_for_deletion():
			continue
		var left: Variant = _box_minus(cs.transform, (cs.shape as BoxShape3D).size, frame, hole)
		if left == null:
			continue
		for piece: Array in left:
			_box_shape(body, cs.transform * (piece[0] as Vector3), piece[1], cs.transform.basis)
		cs.disabled = true
		cs.queue_free()


## Same for the rendered boxes of one batch. The leftovers go into a new batch: a built one cannot grow.
func _carve_boxes(asm: Assembly, kind: String, frame: Transform3D, hole: AABB, tag: String) -> void:
	var rest := Batch.new()
	for key: String in asm.batches.keys():
		if not key.begins_with(kind):
			continue
		var bt: Batch = asm.batches[key]
		for i in range(bt.xfs.size()):
			var xf := bt.xfs[i]
			var size := xf.basis.get_scale().abs()
			if size.x < 1e-4:
				continue
			var turn := Transform3D(xf.basis.orthonormalized(), xf.origin)
			var left: Variant = _box_minus(turn, size, frame, hole)
			if left == null:
				continue
			bt.hide(i)
			bt.xfs[i] = Batch.HIDDEN
			for piece: Array in left:
				rest.add(Transform3D(turn.basis * Basis.from_scale(piece[1]), turn * (piece[0] as Vector3)), bt.custom[i])
	if not rest.xfs.is_empty():
		asm.batches[kind + "_cut" + tag] = rest
		rest.build("MM_%s_cut_%d" % [kind, asm.breaches.size()], _meshes["box"], asm.mats[kind], asm, asm.bounds, asm.source == "obb" and kind == "lining")


## A vehicle hits a building: opens a 2.4 - 3.6 m crater in the nearest outside wall, blows out the windows around it
## and throws rubble. Activates the building first if it has to (within 28 m). Slower than 8 m/s only dents.
## impact_dir is the vehicle's heading. Returns {"ok", "building_id", "debris_spawned", "breach_pos", ...}.
func punch_vehicle_breach(world_pos: Vector3, impact_dir: Vector3, impact_speed_mps: float) -> Dictionary:
	var out := {"ok": false, "building_id": "", "debris_spawned": 0, "breach_pos": world_pos, "breach_width_m": 0.0, "reason": ""}
	if impact_speed_mps < VEHICLE_BREACH_MIN_MPS:
		out["reason"] = "too slow"
		_puff(world_pos, Vector3(0.3, 0.3, 0.3), Color(0.78, 0.72, 0.66, 0.5), 14, 0.7)
		_play("chop", world_pos, 2.0, 0.6)
		return out
	var near := _nearest_record(world_pos)
	var rec: Array = near["record"]
	if rec.is_empty() or float(near["distance"]) > VEHICLE_ACTIVATION_DIST:
		out["reason"] = "no building within %d m" % int(VEHICLE_ACTIVATION_DIST)
		return out
	var flat := Vector3(impact_dir.x, 0.0, impact_dir.z)
	if flat.length_squared() < 1e-4:
		flat = Vector3(float(rec[0]) - world_pos.x, 0.0, float(rec[1]) - world_pos.z)
	flat = flat.normalized()
	var width := clampf(remap(impact_speed_mps, VEHICLE_BREACH_MIN_MPS, 22.0, 2.4, 3.6), 2.4, 3.6)
	var at := world_pos
	var is_active := assemblies.any(func(a: Assembly) -> bool: return is_same(a.record, rec))
	if not is_active and _is_furnished_shop(rec, near["walkin"]):
		# The shop front is already open glass and its room belongs to another script: rubble only
		out["building_id"] = "B_%d_%d" % [roundi(float(rec[0])), roundi(float(rec[1]))]
		at.y += 1.0
	else:
		var info := activate_building_near(world_pos)
		if not bool(info["active"]):
			out["reason"] = str(info.get("reason", ""))
			return out
		var asm := active
		out["building_id"] = asm.building_id
		var inv := asm.global_transform.affine_inverse()
		var lp := inv * world_pos
		var ld := inv.basis * flat
		var level := asm.levels[0]
		var y0 := float(level["floor"])
		var spot := _wall_spot(asm, Vector2(lp.x, lp.z), Vector2(ld.x, ld.z), width)
		at = _breach_shell(asm, spot, width, y0, minf(y0 + 2.35, float(level["ceil"]) - 0.06), true)
		out["breach_width_m"] = minf(width, float(spot["length"]))
		_wreck_around(asm, at, flat)
	out["breach_pos"] = at

	var count := clampi(roundi(remap(impact_speed_mps, VEHICLE_BREACH_MIN_MPS, 25.0, 18.0, 32.0)), 18, 32)
	var side := Vector3.UP.cross(flat)
	var kinds: Array[String] = ["masonry", "masonry", "masonry", "drywall", "drywall", "timber", "timber", "batt"]
	for i in range(count):
		var from := at + side * _rng.randf_range(-0.42, 0.42) * width + Vector3.UP * _rng.randf_range(-0.9, 1.0) + flat * _rng.randf_range(-0.35, 0.35)
		# Most of it is carried in with the vehicle, the rest falls back into the street
		var push := flat * impact_speed_mps * (_rng.randf_range(0.12, 0.42) if _rng.randf() < 0.65 else -_rng.randf_range(0.06, 0.2))
		_spawn_debris(kinds[i % kinds.size()], from, push + side * _rng.randf_range(-1.8, 1.8) + Vector3.UP * _rng.randf_range(0.3, 3.2), _rng.randf_range(0.75, 1.35))
	out["debris_spawned"] = count
	_puff(at, Vector3(width * 0.45, 1.0, 0.5), Color(0.66, 0.50, 0.42, 0.75), 90, 2.4)
	_puff(at + flat * 0.9, Vector3(width * 0.45, 0.9, 0.8), Color(0.95, 0.94, 0.91, 0.7), 70, 1.8)
	_play("crash", at, 9.0, 0.85)
	_play("crunch", at, 5.0, 0.75)
	out["ok"] = true
	wall_breached.emit(at, str(out["building_id"]))
	return out


## The shock takes out nearby glass, and the first partition behind the wall.
func _wreck_around(asm: Assembly, at: Vector3, heading: Vector3) -> void:
	var near: Array = []
	for p in asm.windows:
		var d := p.world_pos().distance_to(at)
		if not p.opened and d < 6.0:
			near.append([d, p])
	near.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	for e: Array in near.slice(0, 3):                         # the rest of the debris pool is for the rubble
		_shatter(e[1], heading, 3.0)
	var opened := 0
	for probe: Vector3 in [at + heading * 0.6, at + heading * 1.3]:
		var lp := asm.global_transform.affine_inverse() * probe
		for p in _parts_near(asm, lp, 1.2):
			if opened < 4 and p.kind == Kind.WALL and not p.opened and p.distance(lp) < 1.1:
				_open_wall(p, heading, false, true)
				opened += 1


func _tile_hit(from: Vector3, dir: Vector3, reach: float) -> Dictionary:
	for a in assemblies:
		var inv := a.global_transform.affine_inverse()
		var lp := inv * from
		var ld := inv.basis * dir
		for lv in a.levels:
			var t := (float(lv["ceil"]) - lp.y) / ld.y
			if t < 0.0 or t > reach:
				continue
			var at := lp + ld * t
			var p := _tile_at(a, at, a.levels.find(lv))
			if p != null and not p.opened:
				return {"part": p, "at": a.global_transform * at}
	return {}


func _tile_at(a: Assembly, lp: Vector3, level: int) -> Part:
	for p in _parts_near(a, lp, 1.0):
		if p.kind == Kind.CEILING and p.level == level \
				and absf(lp.x - p.pos.x) <= p.size.x * 0.5 + 0.001 and absf(lp.z - p.pos.z) <= p.size.z * 0.5 + 0.001:
			return p
	return null


func _neighbour_tile(p: Part, operator: Vector3) -> Part:
	var lp := p.asm.global_transform.affine_inverse() * operator
	var best: Part = null
	var best_d := INF
	for q in _parts_near(p.asm, p.pos, 1.5):
		if q.kind != Kind.CEILING or q.opened or q.level != p.level or q == p:
			continue
		var gap := (q.pos - p.pos).abs() - (q.size + p.size) * 0.5
		if maxf(gap.x, gap.z) > 0.05 or minf(gap.x, gap.z) > -0.1:
			continue                                        # diagonal or not touching
		var d := Vector2(q.pos.x - lp.x, q.pos.z - lp.z).length()
		if d < best_d:
			best_d = d
			best = q
	return best


func _parts_near(a: Assembly, lp: Vector3, r: float) -> Array[Part]:
	var out: Array[Part] = []
	for gx in range(floori((lp.x - r) / TILE), floori((lp.x + r) / TILE) + 1):
		for gz in range(floori((lp.z - r) / TILE), floori((lp.z + r) / TILE) + 1):
			for p: Part in a.grid.get(Vector2i(gx, gz), []):
				out.append(p)
	return out


func _set_integrity(p: Part, v: float) -> void:
	p.integrity = clampf(v, 0.0, 1.0)
	_show_burn(p)


func _damage(p: Part, amount: float, at: Vector3, dir: Vector3) -> void:
	_set_integrity(p, p.integrity - amount)
	match p.kind:
		Kind.CEILING:
			if p.integrity <= OPEN_AT:
				_open_ceiling(p, dir)
			else:
				_puff(at, Vector3(0.15, 0.05, 0.15), Color(0.95, 0.94, 0.91, 0.5), 10, 0.5)
				_play("chop", at, -6.0, 0.85)
		Kind.WALL:
			if p.integrity <= OPEN_AT:
				_open_wall(p, dir, true)
			else:
				_puff(at, Vector3(0.12, 0.12, 0.12), Color(0.95, 0.94, 0.91, 0.5), 10, 0.5)
				_spawn_debris("drywall", at - dir * 0.15, -dir * 1.2 + Vector3.DOWN * 0.3, 0.45)
				_play("chop", at, -2.0, 1.0)
		Kind.STUD:
			_splinters(at, -dir, 2)
			_play("chop", at, 0.0, 0.8)
			if p.integrity <= 0.05:
				_break_stud(p, -dir)
		Kind.DOOR:
			_splinters(at, -dir, 3)
			if p.integrity <= OPEN_AT:
				_force_door(p, dir)
			else:
				_play("chop", at, 1.0, 0.72)
				_rattle(p)
		Kind.WINDOW:
			if p.integrity <= 0.5:
				_shatter(p, dir, 1.6)


func _open_ceiling(p: Part, dir: Vector3) -> void:
	if p.opened:
		return
	_open_part(p)
	var xf := p.asm.global_transform
	var burnt := p.char_level > 0.35
	var toward := Vector3(-dir.x, 0.0, -dir.z)
	for i in range(_rng.randi_range(4, 7)):
		var at := xf * (p.pos + Vector3(_rng.randf_range(-0.38, 0.38) * p.size.x, -0.07 - 0.05 * float(i % 3), _rng.randf_range(-0.38, 0.38) * p.size.z))
		_spawn_debris("drywall_burnt" if burnt else "drywall", at,
			toward * _rng.randf_range(0.2, 1.1) + Vector3(_rng.randf_range(-0.6, 0.6), _rng.randf_range(-2.4, -0.8), _rng.randf_range(-0.6, 0.6)))
	# Most batts come down with the board; now and then one stays, hanging out of the joist bay
	var dropped := 0
	for f: Array in p.fill:
		var b: Batch = f[0]
		if dropped > 0 and _rng.randf() < 0.22:
			var t := b.xfs[int(f[1])]
			b.move(int(f[1]), Transform3D(Basis(Vector3.RIGHT, _rng.randf_range(0.22, 0.42)) * t.basis, t.origin + Vector3.DOWN * 0.13))
			continue
		b.hide(int(f[1]))
		if dropped < 2:
			_spawn_debris("batt", xf * (p.pos + Vector3(_rng.randf_range(-0.3, 0.3), -0.16, _rng.randf_range(-0.3, 0.3))),
				toward * 0.4 + Vector3.DOWN * 0.5)
		dropped += 1
	_puff(xf * (p.pos + Vector3.DOWN * 0.25), Vector3(0.5, 0.12, 0.5),
		Color(0.34, 0.32, 0.30, 0.6) if burnt else Color(0.96, 0.95, 0.92, 0.6), 44, 1.25)
	if burnt:
		_sparks(xf * p.pos, 24)
	_play("crunch", p.world_pos(), 2.0, _rng.randf_range(0.92, 1.08))
	ceiling_pulled.emit(p.world_pos(), p.asm.building_id)


func _open_wall(p: Part, dir: Vector3, by_tool: bool, quiet: bool = false) -> void:
	if p.opened:
		return
	_open_part(p)
	var n := p.world_normal()
	var xf := p.asm.global_transform
	var burnt := p.char_level > 0.35
	for i in range(_rng.randi_range(3, 5)):
		var at := xf * (p.pos + p.basis * Vector3(_rng.randf_range(-0.34, 0.34) * p.size.x, _rng.randf_range(-0.34, 0.34) * p.size.y, 0.09 + 0.05 * float(i % 3)))
		_spawn_debris("drywall_burnt" if burnt else "drywall", at, n * _rng.randf_range(0.7, 2.0) + Vector3(0.0, _rng.randf_range(-0.4, 0.8), 0.0), 0.85)
	var row := 1 if p.pos.y > float(p.asm.levels[p.level]["floor"]) + PANEL_SPLIT else 0
	var clear := p.bay.is_clear()
	for f: Array in p.bay.fill:
		if clear or (int(f[2]) == row and _rng.randf() < 0.5):
			(f[0] as Batch).hide(int(f[1]))
			if _rng.randf() < 0.6:
				_spawn_debris("batt", p.world_pos() + n * 0.3, n * 0.8, 0.8)
	for fr: Array in p.bay.full_rims:
		if (fr[0] as Vector3).dot(p.basis.z) > 0.9 and p.bay.side_open(fr[0]):
			for q in p.bay.panels:
				if q.basis.z.dot(p.basis.z) > 0.9:
					(q.rim[0] as Batch).hide(int(q.rim[1]))
			(fr[1][0] as Batch).move(int(fr[1][1]), fr[1][2])
	_puff(p.world_pos() + n * 0.15, Vector3(0.4, 0.45, 0.4), Color(0.30, 0.28, 0.27, 0.55) if burnt else Color(0.96, 0.95, 0.92, 0.55), 30, 0.95)
	_play("crunch", p.world_pos(), 0.0, _rng.randf_range(1.05, 1.2))
	if by_tool:
		_play("chop", p.world_pos(), 0.0, 1.0)
	# Through and through: the stud in the middle goes too, leaving a bay wide enough to walk through
	if clear and p.bay.mid_stud != null and not p.bay.mid_stud.opened:
		_break_stud(p.bay.mid_stud, dir)
	if clear and not p.bay.wires.is_empty():
		(p.bay.wires[0] as Batch).hide(int(p.bay.wires[1]))
	if not quiet:
		wall_breached.emit(p.world_pos(), p.asm.building_id)


func _break_stud(p: Part, dir: Vector3) -> void:
	if p.opened:
		return
	_open_part(p)
	_splinters(p.world_pos(), dir, 5)
	if p.char_level > 0.3:
		_spawn_debris("joist", p.world_pos(), dir * 0.8)
	_play("snap", p.world_pos(), -2.0, 1.1)


func _force_door(p: Part, dir: Vector3) -> void:
	if p.opened:
		return
	p.opened = true
	p.integrity = 0.0
	# Swing away from the crew
	var push := 1.0 if p.world_normal().dot(dir) > 0.0 else -1.0
	var open_y := -push * deg_to_rad(_rng.randf_range(98.0, 112.0))
	var rest := p.hinge.basis
	var tw := p.hinge.create_tween()         # dies with the building
	var swing := func(t: float) -> void:
		p.hinge.basis = rest * Basis(Vector3.UP, open_y * t) * Basis(Vector3.BACK, -0.035 * t)
	tw.tween_method(swing, 0.0, 1.0, 0.42).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	var latch := p.hinge.global_transform * Vector3(p.size.x - 0.05, 0.0, 0.0)
	_splinters(latch, dir, 6)
	_puff(latch, Vector3(0.1, 0.5, 0.1), Color(0.62, 0.50, 0.36, 0.35), 12, 0.6)
	_play("snap", latch, 4.0, 1.0)
	door_forced.emit(p.world_pos(), p.asm.building_id)


func _rattle(p: Part) -> void:
	var rest := p.hinge.basis
	var tw := p.hinge.create_tween()         # dies with the building
	var shake := func(t: float) -> void:
		if not p.opened:
			p.hinge.basis = rest * Basis(Vector3.UP, 0.035 * sin(t * 19.0) * (1.0 - t))
	tw.tween_method(shake, 0.0, 1.0, 0.3)


func _shatter(p: Part, dir: Vector3, speed: float) -> void:
	if p.opened:
		return
	_open_part(p)
	var xf := p.asm.global_transform
	for i in range(_rng.randi_range(7, 10)):
		var at := xf * (p.pos + p.basis * Vector3(_rng.randf_range(-0.42, 0.42) * p.size.x, _rng.randf_range(-0.42, 0.42) * p.size.y, 0.0)) + dir * 0.08
		_spawn_debris("glass", at, dir * speed * _rng.randf_range(0.5, 1.3) + Vector3(_rng.randf_range(-0.6, 0.6), _rng.randf_range(-0.2, 0.9), _rng.randf_range(-0.6, 0.6)),
			_rng.randf_range(0.6, 1.3))
	_play("glass", p.world_pos(), 2.0, _rng.randf_range(0.94, 1.06))
	window_shattered.emit(p.world_pos(), p.asm.building_id)


func _open_part(p: Part) -> void:
	p.opened = true
	p.integrity = 0.0
	if not p.main.is_empty():
		(p.main[0] as Batch).hide(int(p.main[1]))
	if not p.rim.is_empty():
		(p.rim[0] as Batch).move(int(p.rim[1]), p.rim[2])
	_disable_body(p)
	_show_burn(p)


func _disable_body(p: Part) -> void:
	(p.body.get_child(0) as CollisionShape3D).set_deferred("disabled", true)


func _show_burn(p: Part) -> void:
	var cracks := 1.0 - p.integrity
	if p.mat != null:
		p.mat.set_shader_parameter("char_amount", p.char_level)
		return
	if not p.main.is_empty():
		(p.main[0] as Batch).set_burn(int(p.main[1]), p.char_level, cracks if p.kind != Kind.STUD else 0.0)
	if not p.rim.is_empty():
		(p.rim[0] as Batch).set_burn(int(p.rim[1]), p.char_level, 0.0)
	# A closed ceiling shields its joists; once it is down they char with it
	var behind := maxf(p.char_level * (1.0 if p.opened else 0.55), p.joist_char)
	for e: Array in p.joists:
		(e[0] as Batch).set_burn(int(e[1]), behind, 0.0)
	for e: Array in p.fill:
		(e[0] as Batch).set_burn(int(e[1]), behind * 0.8, 0.0)


# ============================================================================== fire

## Call every frame for each burning cell. Doses are pooled and applied five times a second.
func apply_fire_heat(world_pos: Vector3, intensity: float, dt: float) -> void:
	if intensity <= 0.0 or dt <= 0.0 or assemblies.is_empty():
		return
	var key := Vector3i((world_pos / 0.8).round())
	if _heat.has(key):
		_heat[key][1] += intensity * dt
	else:
		_heat[key] = [world_pos, intensity * dt]


## The boards take their colour from this map, so scorching spreads smoothly across panel joints.
func _paint_scorch(a: Assembly, lp: Vector3, dose: float) -> void:
	var lv := _level_at(a, lp.y)
	var rise := absf(float(a.levels[lv]["ceil"]) - lp.y)
	var in_attic := lp.y > float(a.levels[lv]["ceil"]) + 0.05
	var reach := HEAT_RADIUS * HEAT_RADIUS - rise * rise
	if reach <= 0.0:
		return
	var w := a.scorch_size.x
	var h := a.scorch_size.y
	var cx := (lp.x + a.half.x) / CHAR_CELL - 0.5
	var cz := (lp.z + a.half.y) / CHAR_CELL - 0.5
	var r := sqrt(reach) / CHAR_CELL
	for iz in range(maxi(0, ceili(cz - r)), mini(h - 1, floori(cz + r)) + 1):
		for ix in range(maxi(0, ceili(cx - r)), mini(w - 1, floori(cx + r)) + 1):
			var flat := Vector2(float(ix) - cx, float(iz) - cz).length_squared() * CHAR_CELL * CHAR_CELL
			var f := 1.0 - sqrt(flat + rise * rise) / HEAT_RADIUS
			if f > 0.0:
				var i := (lv * h + iz) * w + ix
				var near := dose * pow(f, 1.4)
				var damp := a.wet[i]
				if damp > 0.0:
					a.wet[i] = maxf(0.0, damp - near * 0.03)      # the fire dries it out again
					near *= 1.0 - damp * WET_SHIELD
				var gain := near * CHAR_RATE * 1.35
				a.scorch[i] = minf(1.0, a.scorch[i] + gain)
				a.ember[i] = minf(1.0, a.ember[i] + near * EMBER_RATE)
				if in_attic:
					a.attic_scorch[iz * w + ix] = minf(1.0, a.attic_scorch[iz * w + ix] + gain * 1.2)


## Ages embers and wetness, then sends all three levels to the building's materials.
func _upload_scorch(a: Assembly) -> void:
	var dt := maxf(_clock - a.aged_at, 0.0)
	a.aged_at = _clock
	var n := a.scorch.size()
	var keep := exp(-EMBER_FADE * dt)
	var lost := 0.004 * dt
	var dried := DRY_RATE * dt
	var chars := a.scorch
	var embers := a.ember
	var wets := a.wet
	a.ember = PackedFloat32Array()           # sole owner while writing, so nothing is copied
	a.wet = PackedFloat32Array()
	var peak := Vector3.ZERO
	for i in range(n):
		peak.x = maxf(peak.x, chars[i])
		if embers[i] > 0.0:
			embers[i] = maxf(embers[i] * keep - lost, 0.0)
			peak.y = maxf(peak.y, embers[i])
		if wets[i] > 0.0:
			wets[i] = maxf(wets[i] - dried, 0.0)
			peak.z = maxf(peak.z, wets[i])
	a.ember = embers
	a.wet = wets
	# The map holds shares of the peak and the uniforms hold the peak
	var scale_c := 255.0 / maxf(peak.x, 0.001)
	var scale_e := 255.0 / maxf(peak.y, 0.001)
	var scale_w := 255.0 / maxf(peak.z, 0.001)
	var bytes := PackedByteArray()
	bytes.resize(n * 3)
	if peak != Vector3.ZERO:
		for i in range(n):
			bytes[i * 3] = int(chars[i] * scale_c)
			bytes[i * 3 + 1] = int(embers[i] * scale_e)
			bytes[i * 3 + 2] = int(wets[i] * scale_w)
	var img := Image.create_from_data(a.scorch_size.x, a.scorch_size.y * a.levels.size(), false, Image.FORMAT_RGB8, bytes)
	if a.scorch_tex == null:
		a.scorch_tex = ImageTexture.create_from_image(img)
	else:
		a.scorch_tex.update(img)
	for key: String in a.mats:
		var m := a.mats[key] as ShaderMaterial
		if not key in ["wood", "deck"]:      # framing has its char level per member
			m.set_shader_parameter("char_amount", peak.x)
		m.set_shader_parameter("ember_heat", peak.y)
		m.set_shader_parameter("wetness", peak.z)
	for d in a.doors:
		d.mat.set_shader_parameter("ember_heat", embers[d.cell] if d.cell >= 0 else 0.0)
		d.mat.set_shader_parameter("wetness", wets[d.cell] if d.cell >= 0 else 0.0)
	a.surface_live = peak.y > 0.0 or peak.z > 0.0
	if a.attic_dirty:
		a.attic_dirty = false
		for e: Array in a.attic:
			var burnt := a.attic_scorch[e[2]]
			if absf(burnt - (e[0] as Batch).custom[int(e[1])].r) > 0.02:
				(e[0] as Batch).set_burn(int(e[1]), burnt, 0.0)


## Map cell under an assembly-space point, -1 outside the mapped area.
func _scorch_index(a: Assembly, lp: Vector3) -> int:
	var ix := floori((lp.x + a.half.x) / CHAR_CELL)
	var iz := floori((lp.z + a.half.y) / CHAR_CELL)
	if ix < 0 or iz < 0 or ix >= a.scorch_size.x or iz >= a.scorch_size.y:
		return -1
	return (_level_at(a, lp.y) * a.scorch_size.y + iz) * a.scorch_size.x + ix


## Hose water landing on a surface: quenches the embers, soaks the char and slows further burning.
## water_power is a dose: 1.0 is about one second of a 100 PSI line. Returns how hot (0..1) the spot was before.
func cool_surface_at(world_pos: Vector3, water_power: float) -> float:
	if water_power <= 0.0:
		return 0.0
	var was_hot := 0.0
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos
		if absf(lp.x) > a.half.x + WET_RADIUS or absf(lp.z) > a.half.y + WET_RADIUS or lp.y < -1.0 or lp.y > a.bounds.end.y:
			continue
		var base := _level_at(a, lp.y) * a.scorch_size.y
		var cx := (lp.x + a.half.x) / CHAR_CELL - 0.5
		var cz := (lp.z + a.half.y) / CHAR_CELL - 0.5
		var r := WET_RADIUS / CHAR_CELL
		for iz in range(maxi(0, ceili(cz - r)), mini(a.scorch_size.y - 1, floori(cz + r)) + 1):
			for ix in range(maxi(0, ceili(cx - r)), mini(a.scorch_size.x - 1, floori(cx + r)) + 1):
				var f := 1.0 - Vector2(float(ix) - cx, float(iz) - cz).length() / r
				if f <= 0.0:
					continue
				var i := (base + iz) * a.scorch_size.x + ix
				was_hot = maxf(was_hot, a.ember[i] * minf(f * 1.5, 1.0))
				var soak := water_power * minf(f * 1.6, 1.0)
				a.ember[i] = maxf(0.0, a.ember[i] - soak * EMBER_QUENCH)
				a.wet[i] = minf(1.0, a.wet[i] + soak * WET_GAIN)
				a.surface_live = true
	return was_hot


## Char, ember and wet levels (0..1) of the surfaces at a point, as Vector3(char, ember, wet).
func get_surface_state_at(world_pos: Vector3) -> Vector3:
	for a in assemblies:
		var i := _scorch_index(a, a.global_transform.affine_inverse() * world_pos)
		if i >= 0:
			return Vector3(a.scorch[i], a.ember[i], a.wet[i])
	return Vector3.ZERO


## Applies everything received so far at once.
func _flush_heat() -> void:
	_work_heat(_heat_queue.size())
	_heat_queue = _heat.values()
	_heat = {}
	_work_heat(_heat_queue.size())


func _work_heat(count: int) -> void:
	if _heat_queue.is_empty():
		return
	var touched: Dictionary = {}
	for i in range(mini(count, _heat_queue.size())):
		var cell: Array = _heat_queue.pop_back()
		var dose: float = cell[1]
		for a in assemblies:
			var lp := a.global_transform.affine_inverse() * (cell[0] as Vector3)
			if absf(lp.x) > a.half.x + HEAT_RADIUS or absf(lp.z) > a.half.y + HEAT_RADIUS:
				continue
			_paint_scorch(a, lp, dose)
			a.attic_dirty = true
			_painted[a] = true
			a.used_at = Time.get_ticks_usec()                 # never drop the building that is on fire
			for p in _parts_near(a, lp, HEAT_RADIUS):
				if p.collapsed or p.sag >= 0.0:
					continue
				var d := p.distance(lp)
				if d >= HEAT_RADIUS:
					continue
				# Heat rises: pieces above the flame take the most
				var f := pow(1.0 - d / HEAT_RADIUS, 1.4) * (1.35 if p.pos.y > lp.y + 0.3 else 0.8)
				if p.cell >= 0:
					f *= 1.0 - a.wet[p.cell] * WET_SHIELD
				touched[p] = float(touched.get(p, 0.0)) + dose * f
				if p.kind == Kind.CEILING and lp.y > p.pos.y + 0.05:
					p.joist_char = minf(1.0, p.joist_char + dose * f * CHAR_RATE * 1.7)
	for p: Part in touched:
		_heat_part(p, touched[p])
	if _heat_queue.is_empty():
		for a: Variant in _painted:
			if is_instance_valid(a):
				_upload_scorch(a)
		_painted.clear()


func _heat_part(p: Part, dose: float) -> void:
	p.char_level = minf(1.0, p.char_level + dose * CHAR_RATE)
	if p.char_level > 0.4:
		var burn := dose * BURN_RATE
		if p.kind == Kind.CEILING and p.opened:
			p.frame_integrity -= burn                   # joists burn faster without the board below them
		elif p.kind == Kind.STUD:
			p.integrity = maxf(0.0, p.integrity - burn * 0.5)
		else:
			p.integrity = maxf(0.0, p.integrity - burn)
	_show_burn(p)
	match p.kind:
		Kind.CEILING:
			if p.integrity <= 0.0 and not p.opened or p.frame_integrity <= 0.0:
				_start_sag(p)
		Kind.WALL:
			if p.integrity <= 0.0:
				_open_wall(p, -p.world_normal(), false)
		Kind.STUD:
			if p.integrity <= 0.0:
				_break_stud(p, p.world_normal())
		Kind.DOOR:
			if p.integrity <= 0.0 and not p.opened:
				_force_door(p, -p.world_normal())
		Kind.WINDOW:
			if p.char_level > 0.45 and not p.opened:
				_shatter(p, p.world_normal(), 4.5)


func _start_sag(p: Part) -> void:
	if p.sag >= 0.0 or p.collapsed:
		return
	p.sag = 0.0
	_sagging.append(p)
	_play("groan", p.world_pos(), 4.0, _rng.randf_range(0.9, 1.05))


func _update_sag(delta: float) -> void:
	for i in range(_sagging.size() - 1, -1, -1):
		var p := _sagging[i]
		p.sag += delta / SAG_TIME
		if p.sag >= 1.0:
			_sagging.remove_at(i)
			_collapse(p)
			continue
		# Hinge down from one end, slowly at first, with a shudder
		var t := p.sag * p.sag
		var side := 1.0 if p.seed_f > 0.5 else -1.0
		var turn := Basis(Vector3.RIGHT, side * 0.30 * t + 0.006 * sin(p.sag * 60.0) * t)
		var pivot := p.pos + Vector3(0.0, 0.1, -side * p.size.z * 0.5)
		var move := Transform3D(turn, pivot + Vector3.DOWN * 0.10 * t) * Transform3D(Basis.IDENTITY, -pivot)
		var sets: Array = p.joists.duplicate()
		if p.opened:
			sets.append(p.rim)
		else:
			sets.append(p.main)
			sets.append_array(p.fill)
		for e: Array in sets:
			var xf: Transform3D = e[2] if e.size() > 2 else (e[0] as Batch).xfs[int(e[1])]
			(e[0] as Batch).move(int(e[1]), move * xf)


func _collapse(p: Part) -> void:
	p.collapsed = true
	p.frame_integrity = 0.0
	var was_open := p.opened
	if not was_open:
		_open_part(p)
	(p.rim[0] as Batch).hide(int(p.rim[1]))
	for e: Array in p.joists + p.fill + p.wires:
		(e[0] as Batch).hide(int(e[1]))
	var xf := p.asm.global_transform
	for e: Array in p.joists:
		var o := (e[0] as Batch).xfs[int(e[1])].origin
		for k: float in [-0.25, 0.25]:
			var b := _spawn_debris("joist", xf * Vector3(o.x, p.pos.y - 0.22, o.z + k * p.size.z), Vector3(_rng.randf_range(-0.5, 0.5), -1.6, _rng.randf_range(-0.5, 0.5)))
			b.global_basis = xf.basis * Basis(Vector3.UP, PI * 0.5 + _rng.randf_range(-0.3, 0.3))   # still lying along the joist line
	if not was_open:
		for i in range(_rng.randi_range(4, 6)):
			_spawn_debris("drywall_burnt", xf * (p.pos + Vector3(_rng.randf_range(-0.4, 0.4), -0.35 - 0.06 * float(i % 3), _rng.randf_range(-0.4, 0.4))),
				Vector3(_rng.randf_range(-0.7, 0.7), _rng.randf_range(-2.4, -1.0), _rng.randf_range(-0.7, 0.7)))
		_spawn_debris("batt", xf * (p.pos + Vector3.DOWN * 0.3), Vector3.DOWN, 0.9)
	_puff(xf * (p.pos + Vector3.DOWN * 0.3), Vector3(0.55, 0.2, 0.55), Color(0.20, 0.19, 0.18, 0.7), 44, 1.5)
	_sparks(xf * (p.pos + Vector3.DOWN * 0.2), 70)
	_play("crash", p.world_pos(), 6.0, _rng.randf_range(0.9, 1.05))
	structure_collapsed.emit(p.world_pos(), p.asm.building_id)
	if not was_open:
		ceiling_pulled.emit(p.world_pos(), p.asm.building_id)     # the bay is open to the attic either way


# ============================================================================== queries

## True where the ceiling has been pulled or has burned through. For a cell above a ceiling this looks at the
## ceiling below it; for a point in a room, at the ceiling overhead.
func is_ceiling_open_at(world_pos: Vector3) -> bool:
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos
		if absf(lp.x) > a.half.x or absf(lp.z) > a.half.y or lp.y < -0.5:
			continue
		var level := a.levels.size() - 1
		for i in range(a.levels.size()):
			# Up to the next floor, a point belongs to this storey's ceiling
			if i + 1 == a.levels.size() or lp.y < float(a.levels[i + 1]["floor"]) - 0.02:
				level = i
				break
		var p := _tile_at(a, lp, level)
		if p != null:
			return p.opened
	return false


## True when a ceiling tile, wall panel, stud or outside wall within `radius` of the point has been opened up, by tools, fire
## or a vehicle. Doors and windows do not count: they expose no cavity.
func is_breached_near(world_pos: Vector3, radius: float = 2.0) -> bool:
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos
		for p in _parts_near(a, lp, radius + TILE):         # pieces are filed by their centre
			if p.opened and p.kind in [Kind.CEILING, Kind.WALL, Kind.STUD] and p.distance(lp) <= radius:
				return true
		for h in a.breaches:
			var q := (h["frame"] as Transform3D).affine_inverse() * lp
			var hw := float(h["w"]) * 0.5
			if q.distance_to(q.clamp(Vector3(-hw, 0.0, -SHELL_T), Vector3(hw, float(h["y1"]) - float(h["y0"]), 0.0))) <= radius:
				return true
	return false


## Entry door of the active building nearest to the point: {"found", "pos": middle of the door, "out": street side}.
func get_entry_door_near(world_pos: Vector3, radius: float = 40.0) -> Dictionary:
	var best := {"found": false, "pos": Vector3.ZERO, "out": Vector3.ZERO}
	for a in assemblies:
		if a.doors.is_empty():
			continue
		var d := a.doors[0].world_pos().distance_to(world_pos)
		if d < radius:
			radius = d
			best = {"found": true, "pos": a.doors[0].world_pos(), "out": a.doors[0].world_normal()}
	return best


## Geometry of the current building. floor_y, ceiling_y and attic_y are world heights of the ground-floor room;
## "levels" lists every storey.
func get_active_building_bounds() -> Dictionary:
	if active == null:
		return {"active": false, "center": Vector3.ZERO, "extents": Vector3.ZERO, "yaw": 0.0,
			"floor_y": 0.0, "ceiling_y": 0.0, "attic_y": 0.0, "open_vents": 0}
	var base := active.global_position.y
	var lv: Array = []
	for l in active.levels:
		lv.append({"floor_y": base + float(l["floor"]), "ceiling_y": base + float(l["ceil"]),
			"attic_y": base + float(l.get("attic_y", float(l["ceil"]) + TILE_T + JOIST_D))})
	var vents := 0
	for p in active.windows + active.doors:
		if p.opened:
			vents += 1
	var top: float = lv[-1]["attic_y"]
	var floor_y: float = lv[0]["floor_y"]
	return {
		"active": true, "building_id": active.building_id, "label": active.label,
		"center": Vector3(active.global_position.x, 0.5 * (floor_y + top), active.global_position.z),
		"extents": Vector3(active.half.x, 0.5 * (top - floor_y), active.half.y), "yaw": active.rotation.y,
		"floor_y": floor_y, "ceiling_y": lv[0]["ceiling_y"], "attic_y": lv[0]["attic_y"],
		"open_vents": vents, "levels": lv,
	}


## Blows out the nearest intact window, glass flying outward.
func trigger_window_blowout(world_pos: Vector3) -> void:
	var best: Part = null
	var best_d := 12.0
	for a in assemblies:
		for p in a.windows:
			var d := p.world_pos().distance_to(world_pos)
			if d < 1.0 and p.opened:
				return                                      # that one is already out
			if not p.opened and d < best_d:
				best_d = d
				best = p
	if best != null:
		var out := best.world_normal()
		_shatter(best, out, 5.5)
		_puff(best.world_pos() + out * 0.3, Vector3(0.4, 0.4, 0.4), Color(0.10, 0.10, 0.10, 0.6), 30, 1.3)
		_sparks(best.world_pos() + out * 0.2, 30)


func get_debris_count() -> int:
	return _debris_live.size()


# ============================================================================== per-frame

func _process(delta: float) -> void:
	_clock += delta
	_poll += delta
	if _poll > 0.5:
		_poll = 0.0
		_follow_dispatch()
	_heat_t += delta
	if not _heat_queue.is_empty():
		_work_heat(_heat_step)
	elif _heat_t >= HEAT_TICK and not _heat.is_empty():
		_heat_t = 0.0
		_heat_queue = _heat.values()
		_heat = {}
		_heat_step = ceili(_heat_queue.size() / 8.0)
	for a in assemblies:
		if a.surface_live and _clock - a.aged_at >= SURFACE_TICK:
			_upload_scorch(a)
			break                                # one building per frame
	if not _sagging.is_empty():
		_update_sag(delta)
	_update_debris(delta)
	for v in _voices:
		if float(v["until"]) > 0.0 and _clock > float(v["until"]):
			v["until"] = 0.0
			(v["player"] as AudioStreamPlayer3D).stop()


## Every new BOEC callout opens up its incident building.
func _follow_dispatch() -> void:
	if not is_instance_valid(dispatch_mgr):
		_find_links()
		if not is_instance_valid(dispatch_mgr):
			return
	var call_d := dispatch_mgr.active_call
	var key := "" if call_d.is_empty() else "%s|%s|%s" % [call_d.get("name", ""), call_d.get("x", 0), call_d.get("z", 0)]
	if key == _last_call:
		return
	_last_call = key
	if not key.is_empty():
		activate_building_near(Vector3(float(call_d["x"]), float(call_d["y"]), float(call_d["z"])), str(call_d.get("name", "")))


# ============================================================================== debris

func _spawn_debris(kind: String, at: Vector3, velocity: Vector3, scale_f: float = 1.0) -> RigidBody3D:
	var b: RigidBody3D
	if not _debris_free.is_empty():
		b = _debris_free.pop_back()
	elif _debris_live.size() < MAX_DEBRIS:
		b = _new_debris_body()
	else:
		b = _debris_live.pop_front()["body"]               # pool exhausted: recycle the oldest
	var spec: Array = DEBRIS_BODY[kind]
	var s := scale_f * _rng.randf_range(0.82, 1.15)
	var cs := b.get_child(0) as CollisionShape3D
	var mi := b.get_child(1) as MeshInstance3D
	var size := (spec[0] as Vector3) * s
	(cs.shape as BoxShape3D).size = _solid_size(size)
	cs.disabled = false
	mi.mesh = _debris_mesh[kind]
	mi.material_override = _debris_mat.get(kind)
	mi.scale = Vector3.ONE * s
	mi.transparency = 0.0
	b.mass = float(spec[1]) * s * s
	b.linear_damp = 1.6 if kind == "batt" else 0.12
	b.visible = true
	b.freeze = false
	b.sleeping = false
	b.set_meta("debris_kind", kind)
	# Flat-ish start so sheets land like sheets
	var turn := Basis.from_euler(Vector3(_rng.randf_range(-0.7, 0.7), _rng.randf_range(-PI, PI), _rng.randf_range(-0.7, 0.7)))
	b.global_transform = Transform3D(turn, at)
	b.linear_velocity = velocity
	b.angular_velocity = Vector3(_rng.randf_range(-4, 4), _rng.randf_range(-3, 3), _rng.randf_range(-4, 4)) * (0.4 if kind == "batt" else 1.0)
	b.reset_physics_interpolation()
	_debris_live.append({"body": b, "age": 0.0})
	return b


func _new_debris_body() -> RigidBody3D:
	var b := RigidBody3D.new()
	b.name = "Debris_%d" % (_debris_live.size() + _debris_free.size())
	b.collision_layer = LAYER_DEBRIS
	b.collision_mask = LAYER_FLOOR | LAYER_WALL | 16 | LAYER_DEBRIS
	b.continuous_cd = true
	b.can_sleep = true
	b.angular_damp = 0.6
	var pm := PhysicsMaterial.new()
	pm.friction = 0.85
	pm.bounce = 0.06
	b.physics_material_override = pm
	var cs := CollisionShape3D.new()
	cs.shape = BoxShape3D.new()
	b.add_child(cs)
	var mi := MeshInstance3D.new()
	mi.layers = RENDER_LAYER
	b.add_child(mi)
	add_child(b)
	return b


func _update_debris(delta: float) -> void:
	var crowded := _debris_live.size() - DEBRIS_SOFT_CAP
	for i in range(_debris_live.size()):
		var d := _debris_live[i]
		d["age"] += delta
		if i < crowded and float(d["age"]) < DEBRIS_LIFE and float(d["age"]) > 3.0:
			d["age"] = DEBRIS_LIFE
		var over := float(d["age"]) - DEBRIS_LIFE
		if over >= 0.0:
			var b: RigidBody3D = d["body"]
			b.freeze = true
			(b.get_child(1) as MeshInstance3D).transparency = clampf(over / DEBRIS_FADE, 0.0, 1.0)
	for i in range(_debris_live.size() - 1, -1, -1):
		if float(_debris_live[i]["age"]) >= DEBRIS_LIFE + DEBRIS_FADE:
			var b: RigidBody3D = _debris_live[i]["body"]
			_debris_live.remove_at(i)
			_park_debris(b)


func _park_debris(b: RigidBody3D) -> void:
	b.visible = false
	(b.get_child(0) as CollisionShape3D).disabled = true
	_debris_free.append(b)


func _splinters(at: Vector3, dir: Vector3, count: int) -> void:
	for i in range(count):
		_spawn_debris("splinter", at + Vector3(_rng.randf_range(-0.08, 0.08), _rng.randf_range(-0.2, 0.2), _rng.randf_range(-0.08, 0.08)),
			dir * _rng.randf_range(0.8, 2.8) + Vector3(_rng.randf_range(-1, 1), _rng.randf_range(0.2, 1.8), _rng.randf_range(-1, 1)), _rng.randf_range(0.5, 1.2))


func _load_debris() -> void:
	for kind: String in DEBRIS_GLB:
		var mesh := _mesh_from_glb(DEBRIS_GLB[kind])
		if mesh == null:
			push_warning("DestructibleStructureManager: missing %s, using a box" % DEBRIS_GLB[kind])
			var bm := BoxMesh.new()
			bm.size = (DEBRIS_BODY[kind] as Array)[0]
			mesh = bm
		else:
			for s in range(mesh.get_surface_count()):
				var m := mesh.surface_get_material(s) as StandardMaterial3D
				if m != null:
					m.vertex_color_use_as_albedo = true
		_debris_mesh[kind] = mesh
	_debris_mesh["drywall_burnt"] = _debris_mesh["drywall"]
	var burnt := StandardMaterial3D.new()
	burnt.vertex_color_use_as_albedo = true
	burnt.albedo_color = Color(0.20, 0.17, 0.15)
	burnt.roughness = 0.96
	burnt.cull_mode = BaseMaterial3D.CULL_DISABLED
	_debris_mat["drywall_burnt"] = burnt
	_debris_mesh["splinter"] = _splinter_mesh()
	var fir := StandardMaterial3D.new()
	fir.albedo_color = Color(0.80, 0.60, 0.38)
	fir.roughness = 0.85
	_debris_mat["splinter"] = fir
	var stick := BoxMesh.new()
	stick.size = (DEBRIS_BODY["timber"] as Array)[0]
	_debris_mesh["timber"] = stick
	_debris_mat["timber"] = fir
	_debris_mesh["masonry"] = _rubble_mesh((DEBRIS_BODY["masonry"] as Array)[0])
	var brick := StandardMaterial3D.new()
	brick.albedo_color = Color(0.47, 0.25, 0.18)
	brick.roughness = 0.95
	_debris_mat["masonry"] = brick


func _mesh_from_glb(path: String) -> Mesh:
	var root: Node = null
	if ResourceLoader.exists(path):
		var sc := load(path) as PackedScene
		if sc != null:
			root = sc.instantiate()
	elif FileAccess.file_exists(path):
		# Built but not imported by the editor yet
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(path, state) == OK:
			root = doc.generate_scene(state)
	if root == null:
		return null
	var out: Mesh = null
	var todo: Array[Node] = [root]
	while not todo.is_empty() and out == null:
		var n: Node = todo.pop_back()
		if n is MeshInstance3D:
			out = (n as MeshInstance3D).mesh
		todo.append_array(n.get_children())
	root.free()
	return out


# ============================================================================== dust and embers

func _make_particles() -> void:
	# Soft round puff with some break-up
	var noise := FastNoiseLite.new()
	noise.frequency = 0.035
	var img := Image.create(64, 64, false, Image.FORMAT_RGBA8)
	for y in range(64):
		for x in range(64):
			var d := Vector2(float(x) - 31.5, float(y) - 31.5).length() / 31.5
			var a := clampf(1.0 - d, 0.0, 1.0)
			a = a * a * (3.0 - 2.0 * a) * clampf(0.62 + 0.55 * noise.get_noise_2d(x, y), 0.0, 1.0)
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, a))
	var tex := ImageTexture.create_from_image(img)

	var dust := StandardMaterial3D.new()
	dust.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dust.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	dust.billboard_keep_scale = true
	dust.vertex_color_use_as_albedo = true
	dust.albedo_texture = tex
	dust.roughness = 1.0
	dust.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
	dust.proximity_fade_enabled = true
	dust.proximity_fade_distance = 0.35
	dust.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA
	dust.distance_fade_min_distance = 0.25
	dust.distance_fade_max_distance = 1.1
	for i in range(5):
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.direction = Vector3.DOWN
		pm.spread = 120.0
		pm.initial_velocity_min = 0.3
		pm.initial_velocity_max = 1.5
		pm.damping_min = 0.9
		pm.damping_max = 1.8
		pm.gravity = Vector3(0.0, -0.22, 0.0)
		pm.angle_min = -180.0
		pm.angle_max = 180.0
		pm.scale_min = 0.45
		pm.scale_max = 1.1
		pm.scale_curve = _curve([Vector2(0.0, 0.55), Vector2(0.2, 1.0), Vector2(1.0, 1.7)])
		pm.color_ramp = _ramp([Color(1, 1, 1, 0.0), Color(1, 1, 1, 1.0), Color(1, 1, 1, 0.4), Color(1, 1, 1, 0.0)], [0.0, 0.10, 0.45, 1.0])
		_clouds.append(_emitter("Dust_%d" % i, pm, dust, Vector2(0.72, 0.72), 2.8))

	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	glow.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glow.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	glow.vertex_color_use_as_albedo = true
	glow.albedo_texture = tex
	glow.albedo_color = Color(3.2, 1.25, 0.28)
	for i in range(3):
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.emission_box_extents = Vector3(0.5, 0.15, 0.5)
		pm.direction = Vector3.DOWN
		pm.spread = 110.0
		pm.initial_velocity_min = 0.5
		pm.initial_velocity_max = 3.0
		pm.gravity = Vector3(0.0, -2.6, 0.0)
		pm.turbulence_enabled = true
		pm.turbulence_noise_strength = 1.4
		pm.turbulence_noise_scale = 2.5
		pm.scale_min = 0.5
		pm.scale_max = 1.4
		pm.color_ramp = _ramp([Color(1, 1, 0.8, 1), Color(1, 0.6, 0.3, 1), Color(0.6, 0.1, 0.0, 0)], [0.0, 0.5, 1.0])
		_embers.append(_emitter("Embers_%d" % i, pm, glow, Vector2(0.028, 0.028), 2.2))


func _emitter(nm: String, pm: ParticleProcessMaterial, mat: Material, size: Vector2, life: float) -> GPUParticles3D:
	var e := GPUParticles3D.new()
	e.name = nm
	e.emitting = false
	e.one_shot = true
	e.explosiveness = 0.92
	e.lifetime = life
	e.process_material = pm
	var q := QuadMesh.new()
	q.size = size
	q.material = mat
	e.draw_pass_1 = q
	e.visibility_aabb = AABB(Vector3(-4, -4, -4), Vector3(8, 8, 8))
	e.layers = RENDER_LAYER
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(e)
	return e


func _curve(pts: Array) -> CurveTexture:
	var c := Curve.new()
	c.max_value = 2.0
	for p: Vector2 in pts:
		c.add_point(p)
	var t := CurveTexture.new()
	t.curve = c
	return t


func _ramp(colors: Array, offsets: Array) -> GradientTexture1D:
	var g := Gradient.new()
	g.colors = PackedColorArray(colors)
	g.offsets = PackedFloat32Array(offsets)
	var t := GradientTexture1D.new()
	t.gradient = g
	return t


func _puff(at: Vector3, extents: Vector3, color: Color, amount: int, speed: float) -> void:
	var e := _clouds[_cloud_i]
	_cloud_i = (_cloud_i + 1) % _clouds.size()
	var pm := e.process_material as ParticleProcessMaterial
	pm.emission_box_extents = extents
	pm.color = color
	pm.initial_velocity_max = 1.5 * speed
	if e.amount != amount:
		e.amount = amount
	e.global_position = at
	e.restart()


func _sparks(at: Vector3, amount: int) -> void:
	var e := _embers[_ember_i]
	_ember_i = (_ember_i + 1) % _embers.size()
	if e.amount != amount:
		e.amount = amount
	e.global_position = at
	e.restart()


# ============================================================================== sound

func _make_voices() -> void:
	if not sound_enabled:
		return
	for i in range(6):
		var gen := AudioStreamGenerator.new()
		gen.mix_rate = SAMPLE_RATE
		gen.buffer_length = SOUND_BUFFER
		var pl := AudioStreamPlayer3D.new()
		pl.name = "StructureVoice_%d" % i
		pl.stream = gen
		pl.unit_size = 7.0
		pl.max_distance = 90.0
		add_child(pl)
		_voices.append({"player": pl, "until": 0.0})


func _play(sound: String, at: Vector3, volume_db: float, pitch: float) -> void:
	if _voices.is_empty() or not is_inside_tree():
		return
	_wait_for_sounds()
	var v := _voices[_voice_i]
	_voice_i = (_voice_i + 1) % _voices.size()
	var pl: AudioStreamPlayer3D = v["player"]
	pl.stop()
	pl.global_position = at
	pl.volume_db = volume_db
	pl.pitch_scale = pitch
	pl.play()
	var pb := pl.get_stream_playback() as AudioStreamGeneratorPlayback
	var buf: PackedVector2Array = _sounds[sound]
	if pb != null:
		pb.push_buffer(buf.slice(0, mini(buf.size(), pb.get_frames_available())))
	v["until"] = _clock + float(buf.size()) / SAMPLE_RATE / pitch + 0.15


func _wait_for_sounds() -> void:
	if _sound_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_sound_task)
		_sound_task = -1


## Runs on a worker thread. Every sound is filtered noise bursts plus a few decaying tones.
func _bake_sounds() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 77
	# Dry tearing: many short cracks over a papery hiss, then pieces landing
	var bursts: Array = []
	for i in range(26):
		bursts.append([rng.randf_range(0.0, 0.34), rng.randf_range(0.006, 0.030), rng.randf_range(0.25, 0.9), rng.randf_range(0.30, 0.85)])
	for i in range(7):
		bursts.append([rng.randf_range(0.48, 0.95), rng.randf_range(0.03, 0.07), rng.randf_range(0.2, 0.5), rng.randf_range(0.08, 0.2)])
	_sounds["crunch"] = _render(rng, 1.15, bursts, [[92.0, 9.0, 0.35, 0.0]], 0.10, 0.5)
	# Axe: hard click, board resonance, short debris tail
	_sounds["chop"] = _render(rng, 0.42, [[0.0, 0.006, 1.0, 0.95], [0.004, 0.035, 0.8, 0.35], [0.09, 0.02, 0.2, 0.5], [0.15, 0.03, 0.15, 0.4]],
		[[165.0, 22.0, 0.7, 0.0], [310.0, 34.0, 0.35, 0.0], [72.0, 15.0, 0.5, 0.0]], 0.0, 1.0)
	# Latch and frame letting go
	_sounds["snap"] = _render(rng, 0.9, [[0.0, 0.004, 1.0, 1.0], [0.018, 0.012, 0.9, 0.8], [0.05, 0.02, 0.7, 0.6], [0.11, 0.03, 0.4, 0.45], [0.38, 0.05, 0.8, 0.12]],
		[[2350.0, 24.0, 0.28, 0.0], [3900.0, 30.0, 0.16, 0.0], [120.0, 12.0, 0.6, 0.0], [84.0, 9.0, 0.7, 0.38]], 0.0, 1.0)
	# Glass: bright burst and a shower of short rings
	var rings: Array = []
	for i in range(34):
		rings.append([rng.randf_range(2300.0, 7800.0), rng.randf_range(14.0, 42.0), rng.randf_range(0.05, 0.20), absf(rng.randfn(0.0, 0.32))])
	_sounds["glass"] = _render(rng, 1.3, [[0.0, 0.02, 0.9, 1.0], [0.02, 0.07, 0.4, 0.9]], rings, 0.0, 1.0)
	_sounds["groan"] = _groan(rng)
	var falls: Array = [[0.0, 0.05, 1.0, 0.25]]
	for i in range(18):
		falls.append([rng.randf_range(0.0, 0.9), rng.randf_range(0.02, 0.09), rng.randf_range(0.3, 0.9), rng.randf_range(0.05, 0.45)])
	_sounds["crash"] = _render(rng, 1.8, falls, [[46.0, 4.0, 1.0, 0.0], [71.0, 6.0, 0.7, 0.02], [58.0, 5.0, 0.6, 0.34]], 0.06, 0.8)


## bursts: [start, decay time, gain, brightness 0..1]; tones: [hz, decay per second, gain, start]
func _render(rng: RandomNumberGenerator, length: float, bursts: Array, tones: Array, hiss: float, hiss_len: float) -> PackedVector2Array:
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	for b: Array in bursts:
		var i0 := int(float(b[0]) * SAMPLE_RATE)
		var decay := exp(-1.0 / (float(b[1]) * SAMPLE_RATE))
		var env := float(b[2])
		var lp := 0.0
		for i in range(i0, mini(n, i0 + int(float(b[1]) * SAMPLE_RATE * 6.0))):
			lp += (rng.randf_range(-1.0, 1.0) - lp) * float(b[3])
			mix[i] += lp * env
			env *= decay
	for t: Array in tones:
		var i0 := int(float(t[3]) * SAMPLE_RATE)
		var decay := exp(-float(t[1]) / SAMPLE_RATE)
		var env := float(t[2])
		var w := TAU * float(t[0]) / SAMPLE_RATE
		for i in range(i0, n):
			mix[i] += sin(w * float(i - i0)) * env
			env *= decay
			if env < 0.0008:
				break
	if hiss > 0.0:
		var m := int(hiss_len * SAMPLE_RATE)
		for i in range(mini(m, n)):
			mix[i] += rng.randf_range(-1.0, 1.0) * hiss * sin(PI * float(i) / float(m))
	return _to_frames(mix)


## Timber under load: slow stick-slip creaks whose rate climbs until the member gives way.
func _groan(rng: RandomNumberGenerator) -> PackedVector2Array:
	var n := int(1.7 * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	var phase := 0.0
	var slip := 0.0
	var ring := 0.0
	for i in range(n):
		var t := float(i) / float(n)
		var hz := 26.0 + 46.0 * t * t + 7.0 * sin(t * 19.0)
		phase += hz / SAMPLE_RATE
		if phase >= 1.0:
			phase -= 1.0
			slip = rng.randf_range(0.5, 1.0)
		slip *= 0.9965
		ring += TAU * (168.0 + 60.0 * sin(t * 5.0)) / SAMPLE_RATE
		mix[i] = (sin(ring) * 0.6 + sin(ring * 2.7) * 0.25 + sin(ring * 0.5) * 0.5) * slip * minf(1.0, t * 5.0) * (0.45 + 0.55 * t)
	return _to_frames(mix)


func _to_frames(mix: PackedFloat32Array) -> PackedVector2Array:
	var peak := 0.001
	for s in mix:
		peak = maxf(peak, absf(s))
	var out := PackedVector2Array()
	out.resize(mix.size())
	var fade := mini(400, mix.size())
	for i in range(mix.size()):
		var g := minf(1.0, float(mix.size() - i) / float(fade))
		var s := tanh(mix[i] / peak * 1.5) * 0.8 * g
		out[i] = Vector2(s, s)
	return out


# ============================================================================== meshes

## Triangle soup with flat normals. Colour red = material zone: 0 paint, 0.5 gypsum, 1 kraft paper. Green = white trim.
class Soup:
	extends RefCounted
	var v := PackedVector3Array()
	var n := PackedVector3Array()
	var c := PackedColorArray()

	## Any corner order: winding follows the given normal (Godot front faces are clockwise).
	func tri(a: Vector3, b: Vector3, d: Vector3, nrm: Vector3, col: Color) -> void:
		if (b - a).cross(d - a).dot(nrm) > 0.0:
			v.append_array([a, d, b])
		else:
			v.append_array([a, b, d])
		for i in range(3):
			n.append(nrm)
			c.append(col)

	func quad(p: Array[Vector3], nrm: Vector3, col: Color) -> void:
		tri(p[0], p[1], p[2], nrm, col)
		tri(p[0], p[2], p[3], nrm, col)

	## cols: colour per face in the order +X -X +Y -Y +Z -Z, or a single colour for all.
	func box(lo: Vector3, hi: Vector3, cols: Array) -> void:
		for axis in range(3):
			for side in range(2):
				var nrm := Vector3.ZERO
				nrm[axis] = 1.0 if side == 0 else -1.0
				var u := (axis + 1) % 3
				var w := (axis + 2) % 3
				var pts: Array[Vector3] = []
				for k: Array in [[0, 0], [1, 0], [1, 1], [0, 1]]:
					var p := Vector3.ZERO
					p[axis] = hi[axis] if side == 0 else lo[axis]
					p[u] = hi[u] if k[0] == 1 else lo[u]
					p[w] = hi[w] if k[1] == 1 else lo[w]
					pts.append(p)
				quad(pts, nrm, cols[(axis * 2 + side) % cols.size()])

	func commit(into: ArrayMesh = null) -> ArrayMesh:
		var m := into if into != null else ArrayMesh.new()
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = v
		arr[Mesh.ARRAY_NORMAL] = n
		arr[Mesh.ARRAY_COLOR] = c
		m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return m


const PAINT := Color(0.0, 0.0, 0.0)
const CORE := Color(0.5, 0.0, 0.0)
const KRAFT := Color(1.0, 0.0, 0.0)
const TRIM := Color(0.0, 1.0, 0.0)


func _make_meshes() -> void:
	var h := Vector3.ONE * 0.5
	var s := Soup.new()
	s.box(-h, h, [PAINT])
	_meshes["box"] = s.commit()
	s = Soup.new()
	s.box(-h, h, [CORE, CORE, KRAFT, PAINT, CORE, CORE])
	_meshes["tile"] = s.commit()
	s = Soup.new()
	s.box(-h, h, [CORE, CORE, CORE, CORE, PAINT, KRAFT])
	_meshes["panel"] = s.commit()
	# Lower panel carries the 140 x 14 mm baseboard (unit space: 1.25 m tall, 20 mm thick)
	s.box(Vector3(-0.5, -0.5, 0.5), Vector3(0.5, -0.5 + 0.14 / PANEL_SPLIT, 0.5 + 0.014 / BOARD_T), [TRIM])
	_meshes["panel_base"] = s.commit()
	_meshes["tile_rim"] = _torn_ring(false, 0.045, 0.11, 13)
	_meshes["panel_rim"] = _torn_ring(true, 0.035, 0.10, 15)
	_meshes["glass_rim"] = _torn_ring(true, 0.01, 0.26, 7)
	_meshes["batt"] = _batt_mesh()
	_meshes["romex"] = _romex_mesh()


## What is left around the edge of a broken sheet. Unit size; upright rings face +Z, flat ones face -Y.
func _torn_ring(upright: bool, bite_min: float, bite_max: float, per_side: int) -> ArrayMesh:
	var rng := RandomNumberGenerator.new()
	rng.seed = per_side * 31
	var edge: Array[Vector2] = []
	var corners: Array[Vector2] = [Vector2(-0.5, -0.5), Vector2(0.5, -0.5), Vector2(0.5, 0.5), Vector2(-0.5, 0.5)]
	for k in range(4):
		for i in range(per_side):
			edge.append(corners[k].lerp(corners[(k + 1) % 4], float(i) / float(per_side)))
	var inner: Array[Vector2] = []
	var paper: Array[Vector2] = []
	for i in range(edge.size()):
		var bite := rng.randf_range(bite_min, bite_max) * (1.0 if i % 2 == 0 else 0.55)
		inner.append(edge[i] * (1.0 - 2.0 * bite))
		paper.append(edge[i] * (1.0 - 2.0 * (bite + rng.randf_range(0.0, 0.03))))      # backing paper tears past the core
	var place := func(p: Vector2, depth: float) -> Vector3:
		return Vector3(p.x, p.y, -depth) if upright else Vector3(p.x, depth, p.y)
	var face := Vector3.BACK if upright else Vector3.DOWN
	var s := Soup.new()
	for i in range(edge.size()):
		var j := (i + 1) % edge.size()
		var front: Array[Vector3] = [place.call(edge[i], -0.5), place.call(edge[j], -0.5), place.call(inner[j], -0.5), place.call(inner[i], -0.5)]
		var back: Array[Vector3] = [place.call(edge[i], 0.5), place.call(edge[j], 0.5), place.call(paper[j], 0.5), place.call(paper[i], 0.5)]
		var lip: Array[Vector3] = [front[3], front[2], back[2], back[3]]
		s.quad(front, face, PAINT)
		s.quad(back, -face, KRAFT)
		var mid := (inner[i] + inner[j]) * 0.5
		s.quad(lip, (place.call(-mid, 0.0) as Vector3).normalized(), CORE)
	return s.commit()


## Lumpy unit pillow: X across the bay, Y thickness, Z along it.
func _batt_mesh() -> ArrayMesh:
	var noise := FastNoiseLite.new()
	noise.frequency = 1.6
	noise.fractal_octaves = 3
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.set_smooth_group(0)
	var nx := 8
	var nz := 14
	var at := func(i: int, k: int, side: float) -> Vector3:
		var x := float(i) / float(nx) - 0.5
		var z := float(k) / float(nz) - 0.5
		var round_off := 1.0 - pow(absf(x) * 2.0, 6.0) * 0.55
		return Vector3(x, side * (0.5 * round_off) + 0.16 * noise.get_noise_3d(x * 1.2, side * 3.0, z * 2.4), z)
	for side: float in [-1.0, 1.0]:
		for i in range(nx):
			for k in range(nz):
				var a: Vector3 = at.call(i, k, side)
				var b: Vector3 = at.call(i + 1, k, side)
				var c: Vector3 = at.call(i + 1, k + 1, side)
				var d: Vector3 = at.call(i, k + 1, side)
				for p: Vector3 in ([a, b, c, a, c, d] if side > 0.0 else [a, c, b, a, d, c]):
					st.add_vertex(p)
	for k in range(nz):
		for i: int in [0, nx]:
			var a: Vector3 = at.call(i, k, -1.0)
			var b: Vector3 = at.call(i, k, 1.0)
			var c: Vector3 = at.call(i, k + 1, 1.0)
			var d: Vector3 = at.call(i, k + 1, -1.0)
			for p: Vector3 in ([a, b, c, a, c, d] if i == 0 else [a, c, b, a, d, c]):
				st.add_vertex(p)
	for i in range(nx):
		for k: int in [0, nz]:
			var a: Vector3 = at.call(i, k, -1.0)
			var b: Vector3 = at.call(i + 1, k, -1.0)
			var c: Vector3 = at.call(i + 1, k, 1.0)
			var d: Vector3 = at.call(i, k, 1.0)
			for p: Vector3 in ([a, b, c, a, c, d] if k == 0 else [a, c, b, a, d, c]):
				st.add_vertex(p)
	st.generate_normals()
	return st.commit()


## Flat 12 x 6 mm cable along X with a little slack. Y and Z are in metres, only X is stretched.
func _romex_mesh() -> ArrayMesh:
	var s := Soup.new()
	var rings := 16
	var sides := 6
	var at := func(i: int, k: int) -> Vector3:
		var x := float(i) / float(rings) - 0.5
		var ang := TAU * float(k) / float(sides)
		return Vector3(x, 0.0035 * sin(ang) - 0.014 * absf(sin(x * TAU)), 0.0065 * cos(ang) + 0.006 * sin(x * TAU))
	for i in range(rings):
		for k in range(sides):
			var ang := TAU * (float(k) + 0.5) / float(sides)
			s.quad([at.call(i, k), at.call(i + 1, k), at.call(i + 1, k + 1), at.call(i, k + 1)] as Array[Vector3], Vector3(0.0, sin(ang), cos(ang)), PAINT)
	return s.commit()


## A box with its corners knocked about.
func _rubble_mesh(size: Vector3) -> ArrayMesh:
	var rng := RandomNumberGenerator.new()
	rng.seed = 5
	var c: Array[Vector3] = []
	for i in range(8):
		var k := Vector3(1.0 if i & 1 else -1.0, 1.0 if i & 2 else -1.0, 1.0 if i & 4 else -1.0) * 0.5
		c.append(k * size * Vector3(rng.randf_range(0.6, 1.0), rng.randf_range(0.6, 1.0), rng.randf_range(0.6, 1.0)))
	var s := Soup.new()
	for f: Array in [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]]:
		for t: Array in [[f[0], f[1], f[2]], [f[0], f[2], f[3]]]:
			var n := (c[t[1]] - c[t[0]]).cross(c[t[2]] - c[t[0]]).normalized()
			s.tri(c[t[0]], c[t[1]], c[t[2]], n if n.dot(c[t[0]] + c[t[1]] + c[t[2]]) > 0.0 else -n, PAINT)
	return s.commit()


func _splinter_mesh() -> ArrayMesh:
	var s := Soup.new()
	var a := Vector3(-0.17, 0.0, 0.0)
	var b := Vector3(0.17, 0.004, 0.003)
	var ring: Array[Vector3] = [Vector3(-0.03, 0.008, 0.0), Vector3(0.01, -0.004, 0.018), Vector3(-0.01, -0.006, -0.016)]
	for i in range(3):
		var p := ring[i]
		var q := ring[(i + 1) % 3]
		s.tri(a, p, q, (p + q).normalized(), PAINT)
		s.tri(b, p, q, (p + q).normalized(), PAINT)
	return s.commit()


## Six-panel slab (surface 0) with brass knob and deadbolt (surface 1).
func _door_mesh(size: Vector3) -> ArrayMesh:
	var s := Soup.new()
	var h := size * 0.5
	s.box(Vector3(-h.x, -h.y, -0.012), Vector3(h.x, h.y, 0.012), [PAINT])
	var stile := 0.115
	for x: float in [-h.x, -stile * 0.5, h.x - stile]:
		s.box(Vector3(x, -h.y, -h.z), Vector3(x + stile, h.y, h.z), [PAINT])
	for y: Vector2 in [Vector2(-h.y, -h.y + 0.22), Vector2(-h.y + 0.86, -h.y + 1.02), Vector2(h.y - 0.50, h.y - 0.38), Vector2(h.y - 0.12, h.y)]:
		s.box(Vector3(-h.x, y.x, -h.z + 0.001), Vector3(h.x, y.y, h.z - 0.001), [PAINT])
	var m := s.commit()
	var k := Soup.new()
	for side: float in [-1.0, 1.0]:
		for part: Array in [[-0.10, 0.030, 0.055], [0.06, 0.022, 0.012]]:
			var c := Vector3(h.x - 0.06, float(part[0]), side * h.z)
			var r := float(part[1])
			var tip := side * float(part[2])
			for i in range(10):
				var a0 := TAU * float(i) / 10.0
				var a1 := TAU * float(i + 1) / 10.0
				var p0 := c + Vector3(cos(a0), sin(a0), 0.0) * r
				var p1 := c + Vector3(cos(a1), sin(a1), 0.0) * r
				var o := Vector3(0.0, 0.0, tip)
				var mid := ((p0 + p1) * 0.5 - c).normalized()
				k.quad([p0, p1, p1 + o, p0 + o] as Array[Vector3], mid, PAINT)
				k.tri(c + o, p0 + o, p1 + o, Vector3(0.0, 0.0, side), PAINT)
	return k.commit(m)


# ============================================================================== materials

const SHADER_COMMON := "
uniform vec3 tint : source_color = vec3(1.0);
varying vec3 v_local;                     // metres from the centre of the member
varying vec3 v_face;
varying flat vec4 v_state;                // char, damage, seed, occlusion

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vnoise(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) { return 0.5 * vnoise(p) + 0.3 * vnoise(p * 2.1 + 7.3) + 0.2 * vnoise(p * 4.3 + 1.7); }
vec2 flat_uv(vec3 p, vec3 n) { vec3 a = abs(n); return a.y > a.x && a.y > a.z ? p.xz : (a.x > a.z ? p.zy : p.xy); }
void vertex() {
	vec3 sc = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	v_local = VERTEX * sc;
	v_face = NORMAL;
	v_state = INSTANCE_CUSTOM;
}
"

const BATT_FRAGMENT := "
void fragment() {
	vec2 uv = flat_uv(v_local * 1.0 + v_state.z * 5.0, v_face);
	float fluff = fbm(uv * vec2(26.0, 60.0));
	float clump = fbm(uv * 7.0);
	vec3 col = tint * (0.62 + 0.45 * fluff + 0.25 * clump);
	float heat = clamp(v_state.x * 1.5 + (clump - 0.5) * 0.6 * smoothstep(0.0, 0.2, v_state.x), 0.0, 1.0);
	col = mix(col, vec3(0.05, 0.04, 0.035) * (0.5 + fluff), smoothstep(0.15, 0.7, heat));
	ALBEDO = col;
	ROUGHNESS = 1.0;
	SPECULAR = 0.05;
	BACKLIGHT = tint * 0.12;
	AO = v_state.w * (0.72 + 0.28 * clump);
	AO_LIGHT_AFFECT = 0.4;
}
"


func _shader(modes: String, extra: String, fragment: String) -> Shader:
	var s := Shader.new()
	s.code = "shader_type spatial;\nrender_mode %s;\n%s\n%s\n%s" % [modes, extra, SHADER_COMMON, fragment]
	return s


func _shader_mat(shader: Shader, tint: Color) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = shader
	m.set_shader_parameter("tint", tint)
	return m


func _char_mat(shader: Shader, color: Color, params: Dictionary = {}) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = shader
	m.set_shader_parameter("base_color", color)
	for k: String in params:
		m.set_shader_parameter(k, params[k])
	return m


func _make_materials() -> void:
	var surface := load(CHAR_SHADER) as Shader
	var two_sided := Shader.new()
	two_sided.code = surface.code.replace("blend_mix, cull_back;", "blend_mix, cull_disabled;")
	var ivory := Color(0.93, 0.91, 0.86)
	var faded := {"height_fade": 1.0}
	_mats["board"] = _char_mat(surface, ivory, faded)
	_mats["board_2s"] = _char_mat(two_sided, ivory, faded)
	_mats["lining"] = _char_mat(surface, Color(0.90, 0.89, 0.84), faded)
	_mats["trim"] = _char_mat(surface, Color(0.94, 0.93, 0.90), faded)
	_mats["concrete"] = _char_mat(surface, Color(0.58, 0.57, 0.55))
	_mats["wood"] = _char_mat(surface, Color(0.80, 0.60, 0.38), {"is_wood": true, "base_roughness": 0.8})
	_mats["deck"] = _char_mat(surface, Color(0.46, 0.34, 0.22), {"is_wood": true, "base_roughness": 0.8})
	_mats["door"] = _char_mat(surface, Color.WHITE, {"is_wood": true, "painted_wood": true, "base_roughness": 0.42})
	_mats["batt"] = _shader_mat(_shader("cull_disabled", "", BATT_FRAGMENT), Color(1.0, 0.60, 0.64))
	for cable: Array in [["romex_yellow", Color(0.92, 0.76, 0.16)], ["romex_white", Color(0.90, 0.89, 0.84)]]:
		var m := StandardMaterial3D.new()
		m.albedo_color = cable[1]
		m.roughness = 0.45
		_mats[cable[0]] = m
	var brass := StandardMaterial3D.new()
	brass.albedo_color = Color(0.78, 0.60, 0.30)
	brass.metallic = 0.9
	brass.roughness = 0.3
	_mats["brass"] = brass
	var glass := StandardMaterial3D.new()
	glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glass.albedo_color = Color(0.62, 0.74, 0.76, 0.22)
	glass.metallic = 0.1
	glass.metallic_specular = 0.9
	glass.roughness = 0.04
	glass.cull_mode = BaseMaterial3D.CULL_DISABLED
	_mats["glass"] = glass
	var oak := StandardMaterial3D.new()
	oak.uv1_triplanar = true
	oak.uv1_world_triplanar = true
	oak.uv1_scale = Vector3.ONE * 0.5
	oak.roughness = 0.55
	if ResourceLoader.exists("res://textures/oak_floor/albedo.jpg"):
		oak.albedo_texture = load("res://textures/oak_floor/albedo.jpg")
	else:
		oak.albedo_color = Color(0.50, 0.35, 0.22)
	_mats["floor"] = oak
