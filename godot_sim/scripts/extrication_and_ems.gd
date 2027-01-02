class_name ExtricationAndEMSController
extends Node3D
## V12 HOLMATRO EXTRICATION & STRYKER EMS
##   - Hand-held Holmatro Pentheon spreader for player.equip_tool("holmatro", ...) with jaws that open as the door gives way.
##   - tick_extrication() drives VehicleCrashPhysics.apply_hydraulic_spread() on the jammed door of a staged wreck.
##   - One Stryker Power-PRO XT per scene and one patient: trapped in the wreck, the dispatch system's own "ScenePatient"
##     when it put one on scene, or a figure baked from the pedestrian model.
##   - [E] stabilise, [E] load: the patient is lifted onto the stretcher, then ems_patient_loaded fires.
## Cost: stretcher 1 draw call, own patient 1, spreader 3 while it is in someone's hands, sparks 1 while it bites.
## No shadows, no lights.

## The door came off and the occupant is free. world_pos is the middle of the door opening.
signal patient_extricated(world_pos: Vector3, address: String)
signal ems_patient_stabilized(address: String)
## The patient is strapped to the stretcher.
signal ems_patient_loaded(address: String)

enum Stage { NONE, TRAPPED, RELEASING, WAITING, TREATING, STABLE, LOADING, LOADED }

const TOOL_ID := "holmatro"
const TOOL_NAME := "HOLMATRO JAWS OF LIFE"
const SPREADER_GLB := "res://assets_v4/v12_holmatro_spreader.glb"
const STRETCHER_GLB := "res://assets_v4/v12_stryker_stretcher.glb"
const LIFEPAK_GLB := "res://assets_v4/v15_lifepak35_monitor.glb"
const PED_GLB := "res://assets_v4/anim_pedestrian_casual.glb"

const TOOL_REACH := 4.2
const EMS_REACH := 3.4
const JAW_ANGLE := 0.56                # radians per arm, fully open
const TREAT_TIME := 2.0
const SEAT_TIME := 0.55                # the door is off, the patient is still in the seat
const RELEASE_TIME := 1.5
const LOAD_TIME := 1.6
const MATTRESS_Y := 0.80               # matches build_v12_extrication_and_ems.py
const LIFEPAK_GROUND_OFF := 0.92       # distance from patient to the ground LIFEPAK 35
const LIFEPAK_MOUNT := Vector3(0.0, 0.888, 1.052)   # head-end monitor bracket on the Stryker, in its local space
const ADOPT_RANGE := 16.0
const DOOR_RANGE := 14.0
const AUDIO_GAP := 0.45                # seconds between pump sound calls
const DRAW_DIST := 130.0
const JAW_TIP := Vector3(0.0, 0.0, -0.368)     # in the space of either arm
const SPARK_COUNT := 48
const PROP_LAYER := 4                  # vehicles & rigs: solid to the player
const BLOCKERS := 2 | 4 | 16
const TRAUMA := ["mvc", "car_into_building"]

var world_data: WorldData
var crash_physics: VehicleCrashPhysics
var audio_mgr: Node

var stage: Stage = Stage.NONE
var call_type: String = ""
var address: String = ""

var _stretcher: Node3D
var _solid: StaticBody3D
var _figure: MeshInstance3D            # our own patient
var _lifepak_ground: Node3D            # LIFEPAK 35 staged on the ground beside the patient
var _lifepak_cot: Node3D               # second LIFEPAK 35 mounted on the Stryker head bracket for transport
var _bodies: Dictionary = {}           # pose -> ArrayMesh
var _patient: Node3D                   # _figure, or the dispatch system's patient
var _adopted: bool = false
var _packaged_for_dispatch: bool = false
var _dispatch_patient: Node3D          # stands in the wings while our packaged figure rides the stretcher
var _adopt_in: float = -1.0
var _vehicle_id: int = 0
var _door: Dictionary = {}
var _clock: float = 0.0
var _from: Transform3D
var _to: Transform3D
var _move_time: float = 1.0
var _arc: float = 0.0

var _tool: WeakRef
var _spread: float = 0.0
var _spread_want: float = 0.0
var _audio_wait: float = 0.0
var _sparks: VehicleCrashPhysics.SparkPool     # shavings off the spreader tips, hidden when idle
var _cutting: bool = false             # set by tick_extrication() for one frame
var _bite: float = 0.0
var _rng := RandomNumberGenerator.new()


func setup(wd: WorldData, crash: VehicleCrashPhysics, audio: Node) -> void:
	world_data = wd
	crash_physics = crash
	audio_mgr = audio
	if crash_physics != null and not crash_physics.door_extricated.is_connected(_on_door_extricated):
		crash_physics.door_extricated.connect(_on_door_extricated)
	if _stretcher == null:
		_build_stretcher()
		_figure = MeshInstance3D.new()
		_figure.name = "EMSPatient"
		var skin := StandardMaterial3D.new()
		skin.vertex_color_use_as_albedo = true
		skin.vertex_color_is_srgb = true
		skin.roughness = 0.82
		_figure.material_override = skin
		_figure.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_figure.visibility_range_end = DRAW_DIST
		_figure.visible = false
		add_child(_figure)
		for pose: String in ["seated", "supine", "packaged"]:
			_bodies[pose] = _bake_person(pose)
		_build_sparks()
		_build_lifepaks()


# =============================================================================
# HOLMATRO SPREADER
# =============================================================================

## Spreader for player.equip_tool("holmatro", "HOLMATRO JAWS OF LIFE", spawn_holmatro_mesh()). The caller owns the node.
func spawn_holmatro_mesh() -> Node3D:
	var hold := Node3D.new()
	hold.name = "Holmatro_Spreader"
	var model := _instance(SPREADER_GLB)
	hold.add_child(model if model != null else _plain_spreader())
	_no_shadows(hold)
	_tool = weakref(hold)
	_spread = 0.0
	_spread_want = 0.0
	return hold


## 0 = shut, 1 = fully open. Works on any node that has JawL & JawR below it.
func animate_holmatro_jaws(tool_node: Node3D, spread_01: float) -> void:
	if tool_node == null or not is_instance_valid(tool_node):
		return
	var a := clampf(spread_01, 0.0, 1.0) * JAW_ANGLE
	var left := tool_node.find_child("JawL", true, false) as Node3D
	var right := tool_node.find_child("JawR", true, false) as Node3D
	if left != null:
		left.rotation = Vector3(0.0, a, 0.0)
	if right != null:
		right.rotation = Vector3(0.0, -a, 0.0)


## Call every frame while the player is on foot. {active, progress, completed, prompt, msg}. completed is true once, on
## the frame the door comes off.
func tick_extrication(player_pos: Vector3, equipped_tool_id: String, holding_use: bool, delta: float) -> Dictionary:
	var out := {"active": false, "progress": 0.0, "completed": false, "prompt": "", "msg": ""}
	_audio_wait = maxf(0.0, _audio_wait - delta)
	_spread_want = 0.0
	if crash_physics == null:
		return out
	var door := crash_physics.get_nearest_trapped_door(player_pos, TOOL_REACH)
	if not bool(door["found"]) or bool(door["opened"]):
		return out
	out["progress"] = door["progress"]
	out["prompt"] = _door_prompt(door, equipped_tool_id)
	if equipped_tool_id != TOOL_ID:
		return out
	_spread_want = float(door["progress"])      # the arms stay where the gap is
	if not holding_use:
		return out
	var res := crash_physics.apply_hydraulic_spread(player_pos, delta)
	out["active"] = res["active"]
	out["progress"] = res["progress"]
	out["completed"] = res["completed"]
	_spread_want = float(res["progress"])
	_cutting = bool(res["active"]) and not bool(res["completed"])
	if _audio_wait <= 0.0 and audio_mgr != null and audio_mgr.has_method("play_hydraulic_spread"):
		_audio_wait = AUDIO_GAP
		audio_mgr.call("play_hydraulic_spread")
	if bool(res["completed"]):
		out["prompt"] = ""
		out["msg"] = "DOOR POPPED — PATIENT EXTRICATED, %s" % str(res["address"])
	else:
		out["prompt"] = "SPREADING DOOR… %d%%" % int(float(res["progress"]) * 100.0)
	return out


func _build_sparks() -> void:
	var fleck := BoxMesh.new()
	fleck.size = Vector3(0.0045, 0.0045, 0.030)
	var hot := StandardMaterial3D.new()
	hot.albedo_color = Color.BLACK
	hot.emission_enabled = true
	hot.emission = Color(1.0, 0.55, 0.16)
	hot.emission_energy_multiplier = 7.0
	fleck.material = hot
	_sparks = VehicleCrashPhysics.SparkPool.new()
	_sparks.name = "SpreaderTipSparks"
	_sparks.build(SPARK_COUNT, fleck)
	_sparks.visibility_range_end = 60.0
	add_child(_sparks)


func _spark_tips(held: Node3D, delta: float) -> void:
	## Steel gives in bites: a burst off both tips, then a trickle until the arms find the next hold.
	_bite = fposmod(_bite + delta / 0.62, 1.0)
	var rate := lerpf(95.0, 14.0, smoothstep(0.05, 0.45, _bite))
	for side: String in ["JawL", "JawR"]:
		var arm := held.find_child(side, true, false) as Node3D
		if arm == null or not arm.is_inside_tree():
			continue
		var tip := arm.global_transform * JAW_TIP
		var back := (arm.global_basis.z + Vector3.UP * 0.35).normalized()      # off the metal, toward the operator
		_sparks.spray(tip, back * 0.55, rate * 0.5 * delta, _floor_under(tip), _rng)


func _floor_under(p: Vector3) -> float:
	return world_data.sample_height(p.x, p.z) if world_data != null else p.y - 1.0


func _door_prompt(door: Dictionary, tool_id: String) -> String:
	if tool_id != TOOL_ID:
		return "Patient trapped: [Shift+H] or Engine 9 Bay R3 -> Grab Holmatro Jaws of Life"
	return "[HOLD LMB / RT] Spread Jammed Door (%d%%)" % int(float(door["progress"]) * 100.0)


func _on_door_extricated(world_pos: Vector3, addr: String) -> void:
	patient_extricated.emit(world_pos, addr)
	if stage == Stage.TRAPPED and _vehicle_id == int(_door_at(world_pos).get("vehicle_id", 0)):
		_release_patient()
	elif stage == Stage.NONE or stage == Stage.LOADED:
		# Nobody staged EMS for this wreck yet.
		var door := _door_at(world_pos)
		if not door.is_empty():
			_reset_scene()
			_stage_at_door(door, "mvc", addr)
			_release_patient()


func _door_at(world_pos: Vector3) -> Dictionary:
	var door := crash_physics.get_nearest_trapped_door(world_pos, 0.5)
	return door if bool(door["found"]) else {}


# =============================================================================
# EMS SCENE
# =============================================================================

## Puts the stretcher & patient on scene and returns the stretcher. Call it after the crash scene and the dispatch NPCs
## have been spawned. For "mvc" & "car_into_building" a wreck with a jammed door within 14 m supplies the patient.
func stage_ems_stretcher(scene_pos: Vector3, p_call_type: String, p_address: String) -> Node3D:
	if _stretcher == null:
		push_warning("ExtricationAndEMSController: call setup() first")
		return null
	_reset_scene()
	var kind := p_call_type.to_lower().strip_edges()
	if kind in TRAUMA and crash_physics != null:
		var door := crash_physics.get_nearest_trapped_door(scene_pos, DOOR_RANGE)
		if bool(door["found"]) and not bool(door["opened"]):
			_stage_at_door(door, kind, p_address)
			return _stretcher
	call_type = kind
	address = p_address
	stage = Stage.WAITING
	if not _adopt_scene_patient(scene_pos):
		_show_figure("supine", Transform3D(Basis.IDENTITY, _on_ground(scene_pos)))
		_adopt_in = 0.4                 # the dispatch patient may still be on its way into the tree
	_park_stretcher_beside_patient()
	_stage_lifepaks()
	return _stretcher


func clear_ems_scene() -> void:
	_reset_scene()


func is_ems_active() -> bool:
	return stage != Stage.NONE


## For the AMR crew: {staged, xf, loaded, trauma, patient}. loaded = the patient is on the mattress or on the way up to it.
func get_stretcher_state() -> Dictionary:
	if stage == Stage.NONE or _stretcher == null or not _stretcher.visible:
		return {"staged": false}
	return {"staged": true, "xf": _stretcher.global_transform if _stretcher.is_inside_tree() else _stretcher.transform,
		"loaded": stage == Stage.LOADING or stage == Stage.LOADED, "trauma": call_type in TRAUMA,
		"patient": _patient.global_transform if is_instance_valid(_patient) and _patient.is_inside_tree() else _figure.transform}


func _reset_scene() -> void:
	# A dispatch patient goes back to its owner as it is; dispatch frees it with the call.
	stage = Stage.NONE
	call_type = ""
	address = ""
	if _packaged_for_dispatch and is_instance_valid(_dispatch_patient):
		_dispatch_patient.visible = true
	_packaged_for_dispatch = false
	_dispatch_patient = null
	_patient = null
	_adopted = false
	_adopt_in = -1.0
	_vehicle_id = 0
	_door = {}
	_clock = 0.0
	if _stretcher != null:
		_stretcher.visible = false
		_solid.collision_layer = 0
		_figure.visible = false
	if _lifepak_ground != null:
		_lifepak_ground.visible = false
	if _lifepak_cot != null:
		_lifepak_cot.visible = false


func _stage_at_door(door: Dictionary, kind: String, addr: String) -> void:
	_door = door
	_vehicle_id = int(door["vehicle_id"])
	call_type = kind
	address = addr
	stage = Stage.TRAPPED
	_patient = _figure
	_figure.visible = false
	var n: Vector3 = door["normal"]
	var aft: Vector3 = door["aft"]
	# Behind the opening and a lane's width out, clear of where the door lands. Head end toward the front of the car.
	var at := _door_ground() + n * 2.45 + aft * 1.55
	_place_stretcher(Transform3D(_lying_basis(-aft), at))
	_stage_lifepaks()


func _door_ground() -> Vector3:
	var p: Vector3 = _door["door_pos"]
	return Vector3(p.x, _door["ground_y"], p.z)


static func _lying_basis(head_dir: Vector3) -> Basis:
	## +Z = toward the head, +Y up. Used for the stretcher and for anyone lying down.
	var z := Vector3(head_dir.x, 0.0, head_dir.z).normalized()
	return Basis(Vector3.UP.cross(z), Vector3.UP, z)


func _release_patient() -> void:
	var n: Vector3 = _door["normal"]
	var aft: Vector3 = _door["aft"]
	var seat := _door_ground() - n * 0.50 + aft * 0.12 + Vector3.UP * 0.42
	_show_figure("seated", Transform3D(_lying_basis(aft), seat))
	stage = Stage.RELEASING
	_clock = -SEAT_TIME
	_begin_move(Transform3D(_lying_basis(-aft), _door_ground() + n * 1.15 + aft * 1.35), RELEASE_TIME, 0.25)


func _show_figure(pose: String, at: Transform3D) -> void:
	_patient = _figure
	_adopted = false
	_figure.mesh = _bodies[pose]
	_figure.global_transform = at
	_figure.visible = true


func _adopt_scene_patient(near: Vector3) -> bool:
	if not is_inside_tree():
		return false
	var best: Node3D = null
	var best_d := ADOPT_RANGE
	for n in get_tree().root.find_children("ScenePatient*", "Node3D", true, false):
		var n3 := n as Node3D
		if n3.is_queued_for_deletion() or not n3.is_inside_tree():
			continue
		var off := n3.global_position - near
		var d := Vector2(off.x, off.z).length()
		if d < best_d:
			best_d = d
			best = n3
	if best == null:
		return false
	_patient = best
	_adopted = true
	_figure.visible = false
	return true


func _on_ground(p: Vector3) -> Vector3:
	return Vector3(p.x, world_data.sample_height(p.x, p.z) + 0.06 if world_data != null else p.y, p.z)


func _park_stretcher_beside_patient() -> void:
	var b := _lying_basis(_patient.global_transform.basis.z)
	var base := _patient.global_position
	var pick := Transform3D(b, base + b.x * 1.30)
	for off: Vector3 in [b.x * 1.30, b.x * -1.30, b.x * 1.80, b.x * -1.80, b.z * 2.40, b.z * -2.40]:
		var xf := Transform3D(b, base + off)
		if _is_clear(xf):
			pick = xf
			break
	_place_stretcher(pick)


func _is_clear(xf: Transform3D) -> bool:
	if not is_inside_tree() or get_world_3d() == null:
		return true
	var space := get_world_3d().direct_space_state
	if space == null:
		return true
	var q := PhysicsShapeQueryParameters3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.75, 0.8, 2.2)
	q.shape = box
	q.transform = xf * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.75, 0.0))
	q.collision_mask = BLOCKERS
	q.exclude = [_solid.get_rid()]
	return space.intersect_shape(q, 1).is_empty()


func _place_stretcher(xf: Transform3D) -> void:
	_stretcher.global_transform = xf
	_stretcher.visible = true
	_solid.collision_layer = PROP_LAYER


# =============================================================================
# INTERACTION
# =============================================================================

## [E]. {consumed, did, stage, msg, address}. did: "" | "treating" | "loading" | "busy".
func interact_ems(player_pos: Vector3) -> Dictionary:
	var out := {"consumed": false, "did": "", "stage": stage, "msg": "", "address": address}
	if not _in_reach(player_pos):
		return out
	match stage:
		Stage.WAITING:
			stage = Stage.TREATING
			_clock = 0.0
			_adopt_in = -1.0
			_beep()
			out["did"] = "treating"
			out["msg"] = _treat_text()
		Stage.STABLE:
			stage = Stage.LOADING
			_clock = 0.0
			if _adopted:
				# Collar, straps and a straight back: the dispatch figure's sitting pose, label and ground ring don't fit a mattress
				_dispatch_patient = _patient
				_packaged_for_dispatch = true
				_show_figure("packaged", Transform3D(_lying_basis(_patient.global_transform.basis.z), _patient.global_position))
				_dispatch_patient.visible = false
			else:
				_figure.mesh = _bodies["packaged"]
			_begin_move(_on_mattress(), LOAD_TIME, 0.30)
			out["did"] = "loading"
			out["msg"] = "Lifting patient onto the Stryker…"
		Stage.RELEASING, Stage.TREATING, Stage.LOADING:
			out["did"] = "busy"
		_:
			return out
	out["consumed"] = true
	out["stage"] = stage
	return out


## {found, prompt} for the HUD: the jammed door first, then the patient.
func get_prompt_for_player(player_pos: Vector3, equipped_tool_id: String) -> Dictionary:
	if crash_physics != null:
		var door := crash_physics.get_nearest_trapped_door(player_pos, TOOL_REACH)
		if bool(door["found"]) and not bool(door["opened"]):
			return {"found": true, "prompt": _door_prompt(door, equipped_tool_id)}
	var text := ""
	if _in_reach(player_pos):
		match stage:
			Stage.WAITING:
				text = "[E] Stabilize Patient (Vitals / Narcan / C-Collar)"
			Stage.TREATING:
				text = "Stabilizing patient… %d%%" % int(clampf(_clock / TREAT_TIME, 0.0, 1.0) * 100.0)
			Stage.STABLE:
				text = "[E] Load Patient onto Stryker Stretcher -> AMR Medic 309"
			Stage.LOADING:
				text = "Loading patient…"
	return {"found": text != "", "prompt": text}


func _in_reach(p: Vector3) -> bool:
	if stage in [Stage.NONE, Stage.TRAPPED, Stage.LOADED] or not is_instance_valid(_patient):
		return false
	for n: Node3D in [_patient, _stretcher]:
		var off := n.global_position - p
		if Vector2(off.x, off.z).length() <= EMS_REACH and absf(off.y) < 3.0:
			return true
	return false


func _treat_text() -> String:
	match call_type:
		"medical_overdose", "overdose":
			return "Airway open, 4 mg intranasal Narcan given, checking vitals…"
		"mvc", "car_into_building":
			return "Holding C-spine, fitting collar, checking vitals…"
	return "Taking vitals, oxygen on, 12-lead running…"


func _beep() -> void:
	if audio_mgr != null and audio_mgr.has_method("play_ecg_beep"):
		audio_mgr.call("play_ecg_beep", 88.0)


# =============================================================================
# ANIMATION
# =============================================================================

func _on_mattress() -> Transform3D:
	return _stretcher.global_transform * Transform3D(Basis.IDENTITY, Vector3(0.0, MATTRESS_Y, 0.0))


func _begin_move(to: Transform3D, seconds: float, arc: float) -> void:
	_from = _patient.global_transform
	_to = to
	_move_time = seconds
	_arc = arc


func _move_patient() -> bool:
	var t := clampf(_clock / _move_time, 0.0, 1.0)
	var k := t * t * (3.0 - 2.0 * t)
	# Height leads on the way up and lags on the way down, so nobody is dragged through the side rail.
	var up := _to.origin.y > _from.origin.y
	var ky := smoothstep(0.0, 0.6, t) if up else smoothstep(0.35, 1.0, t)
	var p := _from.origin.lerp(_to.origin, k)
	p.y = lerpf(_from.origin.y, _to.origin.y, ky) + sin(t * PI) * _arc
	var b := Basis(_from.basis.get_rotation_quaternion().slerp(_to.basis.get_rotation_quaternion(), k))
	_patient.global_transform = Transform3D(b, p)
	return t >= 1.0


func _process(delta: float) -> void:
	var held := _tool.get_ref() as Node3D if _tool != null else null
	if held != null and not is_equal_approx(_spread, _spread_want):
		_spread = move_toward(_spread, _spread_want, delta * 1.6)
		animate_holmatro_jaws(held, _spread)
	if _sparks != null:
		if _cutting and held != null:
			_spark_tips(held, delta)
		_cutting = false
		_sparks.step(delta)
	if stage == Stage.NONE:
		return
	if not is_instance_valid(_patient) or (_packaged_for_dispatch and not is_instance_valid(_dispatch_patient)) or (_vehicle_id != 0 and not is_instance_id_valid(_vehicle_id)):
		_reset_scene()                   # the call was cleared, or the wreck was towed
		return
	if _adopt_in > 0.0:
		_adopt_in -= delta
		if _adopt_in <= 0.0 and _adopt_scene_patient(_patient.global_position):
			_park_stretcher_beside_patient()
	_clock += delta
	match stage:
		Stage.RELEASING:
			if _clock >= 0.0:
				_figure.mesh = _bodies["supine"]
				if _move_patient():
					stage = Stage.WAITING
		Stage.TREATING:
			if _clock >= TREAT_TIME:
				stage = Stage.STABLE
				_beep()
				ems_patient_stabilized.emit(address)
		Stage.LOADING:
			if _move_patient():
				stage = Stage.LOADED
				ems_patient_loaded.emit(address)
		Stage.LOADED:
			_patient.global_transform = _on_mattress()       # Strapped in: goes wherever the stretcher goes


# =============================================================================
# MODELS
# =============================================================================

static func _instance(path: String) -> Node3D:
	if not ResourceLoader.exists(path):
		return null
	var ps := load(path) as PackedScene
	return ps.instantiate() as Node3D if ps != null else null


static func _no_shadows(n: Node) -> void:
	if n is GeometryInstance3D:
		(n as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in n.get_children():
		_no_shadows(c)


func _build_stretcher() -> void:
	_stretcher = Node3D.new()
	_stretcher.name = "StrykerPowerPRO"
	var model := _instance(STRETCHER_GLB)
	_stretcher.add_child(model if model != null else _plain_stretcher())
	_no_shadows(_stretcher)
	for n in _stretcher.find_children("*", "GeometryInstance3D", true, false):
		(n as GeometryInstance3D).visibility_range_end = DRAW_DIST
	_solid = StaticBody3D.new()
	_solid.collision_layer = 0
	_solid.collision_mask = 0
	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.62, 0.80, 2.0)
	cs.shape = box
	cs.position.y = 0.42
	_solid.add_child(cs)
	_stretcher.add_child(_solid)
	_stretcher.visible = false
	add_child(_stretcher)


## Vertex-coloured boxes & capsules merged into one surface, for models that are not imported yet.
class Blocks:
	var st := SurfaceTool.new()

	func _init() -> void:
		st.begin(Mesh.PRIMITIVE_TRIANGLES)

	func add(mesh: Mesh, xf: Transform3D, col: Color) -> void:
		for s in range(mesh.get_surface_count()):
			var arr := mesh.surface_get_arrays(s)
			var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var n: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
			var nb := xf.basis.inverse().transposed()
			var idx := PackedInt32Array()
			if arr[Mesh.ARRAY_INDEX] != null:
				idx = arr[Mesh.ARRAY_INDEX]
			else:
				for i in range(v.size()):
					idx.append(i)
			for i in idx:
				st.set_color(col)
				st.set_normal((nb * n[i]).normalized())
				st.add_vertex(xf * v[i])

	func box(at: Vector3, size: Vector3, col: Color, rot: Vector3 = Vector3.ZERO) -> void:
		var m := BoxMesh.new()
		m.size = size
		add(m, Transform3D(Basis.from_euler(rot), at), col)

	func commit() -> ArrayMesh:
		st.index()
		return st.commit()

	func node(node_name: String) -> MeshInstance3D:
		var mi := MeshInstance3D.new()
		mi.name = node_name
		mi.mesh = commit()
		var m := StandardMaterial3D.new()
		m.vertex_color_use_as_albedo = true
		m.vertex_color_is_srgb = true
		m.roughness = 0.45
		mi.material_override = m
		return mi


static func _plain_spreader() -> Node3D:
	var root := Node3D.new()
	var green := Color(0.36, 0.80, 0.10)
	var black := Color(0.08, 0.08, 0.09)
	var steel := Color(0.62, 0.63, 0.65)
	var b := Blocks.new()
	b.box(Vector3(0.0, 0.15, 0.02), Vector3(0.15, 0.15, 0.24), green)
	b.box(Vector3(0.0, 0.15, 0.17), Vector3(0.14, 0.14, 0.08), black)
	b.box(Vector3(0.0, 0.10, 0.28), Vector3(0.09, 0.08, 0.14), black)
	b.box(Vector3(0.0, 0.15, -0.16), Vector3(0.13, 0.08, 0.12), black)
	for x: float in [-0.12, 0.12]:
		b.box(Vector3(x, 0.19, -0.04), Vector3(0.025, 0.17, 0.025), black)
	b.box(Vector3(0.0, 0.28, -0.04), Vector3(0.26, 0.03, 0.03), black)
	root.add_child(b.node("Body"))
	for s: float in [-1.0, 1.0]:
		var j := Blocks.new()
		j.box(Vector3(s * 0.012, 0.0, -0.18), Vector3(0.045, 0.04, 0.38), steel)
		var jaw := j.node("JawL" if s < 0.0 else "JawR")
		jaw.position = Vector3(s * 0.034, 0.15, -0.205)
		root.add_child(jaw)
	return root


static func _plain_stretcher() -> Node3D:
	var yellow := Color(0.98, 0.80, 0.05)
	var navy := Color(0.13, 0.16, 0.23)
	var black := Color(0.08, 0.08, 0.09)
	var b := Blocks.new()
	b.box(Vector3(0.0, 0.76, 0.02), Vector3(0.52, 0.08, 1.88), navy)
	for z: float in [-0.66, -0.14, 0.30]:
		b.box(Vector3(0.0, 0.803, z), Vector3(0.54, 0.006, 0.05), Color(0.84, 0.06, 0.06))
	for x: float in [-0.27, 0.27]:
		b.box(Vector3(x, 0.665, 0.0), Vector3(0.04, 0.04, 1.90), yellow)
		b.box(Vector3(x, 0.222, 0.0), Vector3(0.04, 0.04, 1.55), yellow)
		b.box(Vector3(x * 0.75, 0.43, 0.0), Vector3(0.03, 0.05, 1.20), yellow, Vector3(0.34, 0.0, 0.0))
		b.box(Vector3(x * 0.60, 0.43, 0.0), Vector3(0.03, 0.05, 1.20), yellow, Vector3(-0.34, 0.0, 0.0))
		b.box(Vector3(x * 1.17, 0.88, 0.28), Vector3(0.025, 0.025, 0.58), yellow)
		for z: float in [-0.72, 0.72]:
			b.box(Vector3(x * 0.9, 0.10, z), Vector3(0.035, 0.20, 0.14), black)
	return b.node("Stretcher")


# --- Patient --------------------------------------------------------------------------------------------------

## The pedestrian model posed and merged into a single surface. Lying poses: head toward +Z, face up, back on Y = 0.
static func _bake_person(pose: String) -> ArrayMesh:
	var body := _instance(PED_GLB)
	if body == null:
		body = _plain_person()
	var rot := {
		"Arm_L": Vector3(0.05, 0.0, -0.20), "Arm_R": Vector3(0.05, 0.0, 0.16), "Forearm_R": Vector3(0.50, 0.0, 0.0),
		"Leg_L": Vector3(0.0, 0.0, -0.06), "Leg_R": Vector3(0.10, 0.0, 0.05), "Shin_R": Vector3(-0.20, 0.0, 0.0), "Head": Vector3(0.0, 0.20, 0.0),
	}
	if pose == "packaged":
		rot = {"Arm_L": Vector3(0.10, 0.0, -0.04), "Arm_R": Vector3(0.10, 0.0, 0.04), "Forearm_L": Vector3(0.45, 0.0, 0.35), "Forearm_R": Vector3(0.45, 0.0, -0.35)}
	elif pose == "seated":
		rot = {
			"Leg_L": Vector3(1.42, 0.0, -0.06), "Leg_R": Vector3(1.42, 0.0, 0.06), "Shin_L": Vector3(-1.05, 0.0, 0.0), "Shin_R": Vector3(-1.05, 0.0, 0.0),
			"Arm_L": Vector3(0.35, 0.0, -0.06), "Arm_R": Vector3(0.30, 0.0, 0.06), "Forearm_L": Vector3(0.9, 0.0, 0.0), "Forearm_R": Vector3(0.7, 0.0, 0.0),
			"Head": Vector3(-0.35, 0.25, 0.0),
		}
	for limb: String in rot:
		var n := body.find_child(limb, true, false) as Node3D
		if n != null:
			n.rotation = rot[limb]
	var root := Transform3D(Basis.from_euler(Vector3(PI * 0.5, 0.0, 0.0)), Vector3(0.0, 0.13, -0.85))
	if pose == "seated":
		root = Transform3D(Basis.from_euler(Vector3(0.22, 0.0, 0.0)), Vector3(0.0, -0.80, -0.19))
	var tints := {"Jacket": Color(0.30, 0.36, 0.44), "Pants": Color(0.17, 0.19, 0.25), "Hair": Color(0.20, 0.13, 0.08), "Skin": Color(0.80, 0.62, 0.52)}
	var b := Blocks.new()
	_merge_person(body, root, tints, b)
	if pose == "packaged":
		var white := Color(0.92, 0.93, 0.90)
		var red := Color(0.84, 0.06, 0.06)
		var collar := CylinderMesh.new()
		collar.top_radius = 0.082
		collar.bottom_radius = 0.094
		collar.height = 0.085
		collar.radial_segments = 20
		collar.rings = 1
		b.add(collar, Transform3D(Basis.from_euler(Vector3(PI * 0.5, 0.0, 0.0)), Vector3(0.0, 0.135, 0.620)), white)
		for belt: Vector3 in [Vector3(0.34, 0.268, 0.268), Vector3(0.02, 0.258, 0.268), Vector3(-0.42, 0.212, 0.215)]:   # z, top, half width
			var w := belt.z - 0.07
			b.box(Vector3(0.0, belt.y, belt.x), Vector3(w * 2.0, 0.006, 0.050), red)
			for s: float in [-1.0, 1.0]:
				# over the shoulder of the body, then straight down to the mattress edge
				b.box(Vector3(s * (w + 0.035), belt.y - 0.035, belt.x), Vector3(0.100, 0.006, 0.050), red, Vector3(0.0, 0.0, -s * PI * 0.25))
				b.box(Vector3(s * belt.z, (belt.y - 0.07) * 0.5, belt.x), Vector3(0.006, belt.y - 0.066, 0.050), red)
			b.box(Vector3(0.02, belt.y + 0.007, belt.x), Vector3(0.06, 0.012, 0.054), Color(0.08, 0.08, 0.09))
	body.free()
	return b.commit()


static func _merge_person(n: Node, xf: Transform3D, tints: Dictionary, out: Blocks) -> void:
	if n.name in [&"Backpack", &"Beanie", &"Hair_Long"]:
		return
	var here := xf * (n as Node3D).transform if n is Node3D and n.get_parent() != null else xf
	var mi := n as MeshInstance3D
	if mi != null and mi.mesh != null:
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s) as BaseMaterial3D
			var col := mat.albedo_color if mat != null else Color(0.5, 0.5, 0.5)
			if mat != null and tints.has(mat.resource_name):
				col = tints[mat.resource_name]
			var one := ArrayMesh.new()
			one.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, mi.mesh.surface_get_arrays(s))
			out.add(one, here, col)
	for c in n.get_children():
		_merge_person(c, here, tints, out)


# --- LIFEPAK 35 monitor ---------------------------------------------------------------------------------------

func _build_lifepaks() -> void:
	_lifepak_ground = _make_lifepak_node("LIFEPAK35_Ground")
	add_child(_lifepak_ground)
	_lifepak_cot = _make_lifepak_node("LIFEPAK35_Cot")
	# The cot monitor rides with the stretcher once the patient is loaded.
	_stretcher.add_child(_lifepak_cot)
	_lifepak_cot.transform = Transform3D(Basis.IDENTITY, LIFEPAK_MOUNT)


func _make_lifepak_node(node_name: String) -> Node3D:
	var root := Node3D.new()
	root.name = node_name
	var model := _instance(LIFEPAK_GLB)
	root.add_child(model if model != null else _plain_lifepak())
	_no_shadows(root)
	for n in root.find_children("*", "GeometryInstance3D", true, false):
		(n as GeometryInstance3D).visibility_range_end = DRAW_DIST
	root.visible = false
	return root


func _stage_lifepaks() -> void:
	if _lifepak_ground == null or _lifepak_cot == null or _stretcher == null or not _stretcher.visible:
		return
	_place_lifepak_ground()
	_lifepak_cot.visible = true


func _place_lifepak_ground() -> void:
	# Opposite the stretcher from the patient, angled to face the responders working on the patient.
	var anchor_pos: Vector3
	var anchor_basis: Basis
	if is_instance_valid(_patient) and _patient.is_inside_tree():
		anchor_pos = _patient.global_position
		anchor_basis = _patient.global_transform.basis
	else:
		anchor_pos = _stretcher.global_position
		anchor_basis = _stretcher.global_transform.basis
	var side := anchor_basis.x.normalized()
	var stretcher_off := _stretcher.global_position - anchor_pos
	var toward_stretcher := side.dot(Vector3(stretcher_off.x, 0.0, stretcher_off.z))
	var away_sign := -1.0 if toward_stretcher >= 0.0 else 1.0
	var dir := side * away_sign
	var pos := anchor_pos + dir * LIFEPAK_GROUND_OFF
	if world_data != null:
		pos.y = world_data.sample_height(pos.x, pos.z) + 0.02
	# Face the monitor screen back toward the patient: monitor's -Z faces operator, so point +Z away from patient.
	var look_from_monitor := (anchor_pos - pos)
	look_from_monitor.y = 0.0
	var fwd := look_from_monitor.normalized() if look_from_monitor.length() > 0.001 else -dir
	var up := Vector3.UP
	var right := up.cross(fwd).normalized()
	var b := Basis(right, up, -fwd)
	_lifepak_ground.global_transform = Transform3D(b, pos)
	_lifepak_ground.visible = true


static func _plain_lifepak() -> Node3D:
	var root := Node3D.new()
	var charcoal := Color(0.10, 0.11, 0.12)
	var amber := Color(0.98, 0.72, 0.10)
	var red := Color(0.90, 0.10, 0.08)
	var screen := Color(0.10, 0.80, 0.34)
	var slate := Color(0.14, 0.16, 0.20)
	var b := Blocks.new()
	b.box(Vector3(0.0, 0.135, 0.0), Vector3(0.340, 0.230, 0.180), charcoal)
	b.box(Vector3(0.0, 0.252, 0.0), Vector3(0.200, 0.020, 0.036), charcoal)          # carry handle bar
	b.box(Vector3(0.0, 0.244, 0.060), Vector3(0.300, 0.010, 0.006), amber)           # Stryker accent
	b.box(Vector3(-0.036, 0.135, -0.093), Vector3(0.220, 0.165, 0.004), screen)      # glowing screen
	for k in 3:
		b.box(Vector3(0.118, 0.195 - 0.050 * k, -0.093), Vector3(0.040, 0.034, 0.004), red)
	# Side pockets
	for s: float in [-1.0, 1.0]:
		b.box(Vector3(s * 0.206, 0.110, 0.0), Vector3(0.072, 0.150, 0.195), slate)
	# Rear bag
	b.box(Vector3(0.0, 0.110, 0.125), Vector3(0.260, 0.160, 0.070), slate)
	root.add_child(b.node("LIFEPAK35"))
	return root


func _exit_tree() -> void:
	if _lifepak_ground != null and is_instance_valid(_lifepak_ground):
		_lifepak_ground.queue_free()
		_lifepak_ground = null
	if _lifepak_cot != null and is_instance_valid(_lifepak_cot):
		_lifepak_cot.queue_free()
		_lifepak_cot = null


static func _plain_person() -> Node3D:
	var body := Node3D.new()
	# [name, parent, pivot, radius, length, mesh centre, material name]
	for p: Array in [
			["Body", "", Vector3.ZERO, 0.17, 0.66, Vector3(0.0, 1.16, 0.0), "Jacket"],
			["Head", "", Vector3(0.0, 1.50, 0.0), 0.10, 0.27, Vector3(0.0, 0.13, 0.0), "Skin"],
			["Arm_L", "", Vector3(-0.205, 1.40, 0.0), 0.05, 0.58, Vector3(0.0, -0.27, 0.0), "Jacket"],
			["Arm_R", "", Vector3(0.205, 1.40, 0.0), 0.05, 0.58, Vector3(0.0, -0.27, 0.0), "Jacket"],
			["Leg_L", "", Vector3(-0.09, 0.88, 0.0), 0.075, 0.46, Vector3(0.0, -0.21, 0.0), "Pants"],
			["Leg_R", "", Vector3(0.09, 0.88, 0.0), 0.075, 0.46, Vector3(0.0, -0.21, 0.0), "Pants"],
			["Shin_L", "Leg_L", Vector3(0.0, -0.42, 0.0), 0.06, 0.46, Vector3(0.0, -0.20, 0.0), "Pants"],
			["Shin_R", "Leg_R", Vector3(0.0, -0.42, 0.0), 0.06, 0.46, Vector3(0.0, -0.20, 0.0), "Pants"],
		]:
		var limb := Node3D.new()
		limb.name = p[0]
		limb.position = p[2]
		var mi := MeshInstance3D.new()
		var cap := CapsuleMesh.new()
		cap.radius = p[3]
		cap.height = p[4]
		cap.radial_segments = 12
		cap.rings = 4
		mi.mesh = cap
		mi.position = p[5]
		var mat := StandardMaterial3D.new()
		mat.resource_name = p[6]
		mi.material_override = mat
		limb.add_child(mi)
		(body if str(p[1]) == "" else body.get_node(str(p[1]))).add_child(limb)
	return body
