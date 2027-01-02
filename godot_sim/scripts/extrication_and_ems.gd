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
## Structured MIST / vitals handoff to AMR Medic 309 completed on cot loading.
signal amr_handoff_completed(address: String, handoff_report: Dictionary)
## Step-chock cribbing deployed or cleared under the trapped wreck.
signal vehicle_stabilized_changed(address: String, stabilized: bool)
## 12V negative terminal / EV HV loop disconnected & SRS airbag hazard neutralized.
signal vehicle_hazards_secured(address: String, hazard_info: Dictionary)
## Issued when cutting an unstabilized wreck or working near live/undeployed SRS inflators.
signal extrication_safety_warning(warning_kind: String, message: String, address: String)
## Fired as each heavy-rescue Holmatro phase completes (glass_cut, ab_pillars, door_pop, roof_flap, dash_roll).
signal extrication_phase_completed(phase_id: String, label: String, address: String)
## Fired as PF&R Paramedic Engine rapid trauma triage steps complete (bleeding_control, airway, c_collar, backboard).
signal trauma_triage_step_changed(step_id: String, label: String, address: String)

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
const TRAUMA := ["mvc", "car_into_building", "trauma"]
const FIRE_SMOKE_TYPES := ["fire", "structure_fire", "smoke", "smoke_inhalation", "victim", "rescue"]
const HOLMATRO_MAX_BAR := 720.0        # Holmatro Pentheon 720 bar (10,500 psi) operating pressure
const GLASS_CHIP_COUNT := 36
const SFX_SAMPLE_RATE := 22050
## Heavy-rescue Holmatro Pentheon cut milestones: [threshold_01, phase_id, short_label].
const EXTRICATION_MILESTONES := [
	[0.14, "glass_cut", "LAMINATED WINDSHIELD CUT"],
	[0.30, "ab_pillars", "A/B-PILLAR RELIEF CUTS"],
	[0.52, "door_pop", "DOOR POP — NADER PIN & HINGES"],
	[0.74, "roof_flap", "C-PILLAR CUT & ROOF FLAP"],
	[0.92, "dash_roll", "DASH ROLL — LOWER EXTREMITY RELIEF"],
]
## PF&R Paramedic Engine rapid trauma triage progression (X-A-B-C-E -> AMR Medic 309).
const TRAUMA_TRIAGE_STEPS := [
	[0.00, "bleeding_control", "X: BLEEDING CONTROL (PRESSURE DRESSING / CAT TQ)"],
	[0.25, "airway", "A/B: AIRWAY & 15L NRB O2 (JAW-THRUST + NPA)"],
	[0.50, "c_collar", "C: RIGID C-COLLAR + 18G IV NS BOLUS (LIFEPAK 35)"],
	[0.75, "backboard", "E: LONG SPINE BACKBOARD + HEAD BLOCKS + SPIDER STRAPS"],
]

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
var _glass_chips: VehicleCrashPhysics.SparkPool # laminated windshield glass dust & flecks during glass management
var _step_chocks: MeshInstance3D               # 4-point yellow/black polymer step-chocks under the wreck's rocker sills
var _tool_sfx: AudioStreamPlayer3D             # procedural Holmatro hydraulic pump groan, boron-steel pop & glass saw
var _tool_sfx_wavs: Dictionary = {}
var _groan_cool: float = 0.0
var _cutting: bool = false             # set by tick_extrication() for one frame
var _cutting_glass: bool = false       # true while cutting laminated windshield (0..14%)
var _bite: float = 0.0
var _last_extrication_progress: float = 0.0
var _extrication_active: bool = false
var _extrication_pressure_bar: float = 0.0
var _extrication_phase: String = ""
var _extrication_phase_id: String = ""
var _phases_completed: Array[String] = []
var _vehicle_stabilized: bool = false
var _battery_disconnected: bool = false
var _airbags_deployed_state: bool = false
var _vehicle_is_ev: bool = false
var _unstabilized_warned: bool = false
var _srs_hazard_warned: bool = false
var _active_safety_warning: String = ""
var _trauma_step_idx: int = -1
var _trauma_checklist: Dictionary = {}
var _vitals_init: Dictionary = {}
var _vitals_target: Dictionary = {}
var _vitals_live: Dictionary = {}
var _amr_handoff_done: bool = false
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
		_build_step_chocks()
		_build_tool_audio()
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


## Call every frame while the player is on foot. {active, progress, completed, prompt, msg, phase, phase_id,
## pressure_bar, stabilized, battery_disconnected, warning}. completed is true once, on the frame the door comes off.
func tick_extrication(player_pos: Vector3, equipped_tool_id: String, holding_use: bool, delta: float) -> Dictionary:
	var out := {
		"active": false, "progress": 0.0, "completed": false, "prompt": "", "msg": "",
		"phase": "", "phase_id": "", "pressure_bar": 0.0,
		"stabilized": _vehicle_stabilized, "battery_disconnected": _battery_disconnected, "warning": "",
	}
	_audio_wait = maxf(0.0, _audio_wait - delta)
	_groan_cool = maxf(0.0, _groan_cool - delta)
	_spread_want = 0.0
	_extrication_active = false
	_extrication_pressure_bar = 0.0
	_extrication_phase = ""
	_extrication_phase_id = ""
	_active_safety_warning = ""
	if crash_physics == null:
		return out
	var door := crash_physics.get_nearest_trapped_door(player_pos, TOOL_REACH)
	if not bool(door["found"]) or bool(door["opened"]):
		_last_extrication_progress = 0.0
		return out
	_sync_door_safety_meta(door)
	var prog := float(door["progress"])
	out["progress"] = prog
	out["phase"] = _extrication_phase_label(prog)
	out["phase_id"] = _extrication_phase_id_for(prog)
	out["stabilized"] = _vehicle_stabilized
	out["battery_disconnected"] = _battery_disconnected
	out["prompt"] = _door_prompt(door, equipped_tool_id)
	if equipped_tool_id != TOOL_ID:
		return out
	_spread_want = prog      # the arms stay where the gap is
	if not holding_use:
		return out
	# Step-chock vehicle stabilization & 12V/SRS airbag hazard checks before/during cutting.
	var warn_text := ""
	if not _vehicle_stabilized:
		warn_text = "⚠ UNSTABILIZED WRECK — CHASSIS SHIFTING! Press [E] for Step-Chocks"
		if not _unstabilized_warned:
			_unstabilized_warned = true
			extrication_safety_warning.emit("unstabilized_vehicle", warn_text, str(door.get("address", address)))
	elif not _battery_disconnected and prog >= 0.14:
		warn_text = "⚠ LIVE SRS / %s HAZARD — Peel & Peek Pillars or [E] Disconnect 12V!" % ("HV EV" if _vehicle_is_ev else "AIRBAG")
		if not _srs_hazard_warned:
			_srs_hazard_warned = true
			extrication_safety_warning.emit("srs_airbag_hazard", warn_text, str(door.get("address", address)))
	_active_safety_warning = warn_text
	out["warning"] = warn_text

	var res := crash_physics.apply_hydraulic_spread(player_pos, delta)
	var new_prog := float(res["progress"])
	var phase := _extrication_phase_label(new_prog)
	var phase_id := _extrication_phase_id_for(new_prog)
	var bar := _hydraulic_pressure_bar(new_prog)
	out["active"] = res["active"]
	out["progress"] = new_prog
	out["completed"] = res["completed"]
	out["phase"] = phase
	out["phase_id"] = phase_id
	out["pressure_bar"] = bar
	_extrication_active = bool(res["active"])
	_extrication_pressure_bar = bar
	_extrication_phase = phase
	_extrication_phase_id = phase_id
	_spread_want = new_prog
	_cutting = bool(res["active"]) and not bool(res["completed"])
	_cutting_glass = _cutting and new_prog < 0.14

	var door_pos: Vector3 = res.get("door_pos", player_pos)
	var addr_s := str(res.get("address", address))
	# Check heavy-rescue phase milestones: laminated glass (14%), A/B-pillars (30%), door pop (52%), roof flap (74%), dash roll (92%).
	var crossed_steel_pop := false
	var crossed_glass := false
	for m: Array in EXTRICATION_MILESTONES:
		var thr := float(m[0])
		var mid := str(m[1])
		var mlabel := str(m[2])
		if _last_extrication_progress < thr and new_prog >= thr:
			if mid not in _phases_completed:
				_phases_completed.append(mid)
			extrication_phase_completed.emit(mid, mlabel, addr_s)
			if mid == "glass_cut":
				crossed_glass = true
			else:
				crossed_steel_pop = true
	_last_extrication_progress = 0.0 if bool(res["completed"]) else new_prog

	var held := _tool.get_ref() as Node3D if _tool != null else null
	if crossed_steel_pop and _sparks != null and held != null:
		_spark_tips(held, 0.20)
	if (crossed_glass or _cutting_glass) and _glass_chips != null and held != null:
		_spray_laminated_glass(held, 0.16 if crossed_glass else delta)

	# Realistic Holmatro hydraulic pump groan, boron-steel snap pop, and laminated glass cutting rasp!
	if crossed_glass:
		_play_tool_sfx("glass_cut", door_pos, -6.0, _rng.randf_range(0.95, 1.12))
	elif crossed_steel_pop:
		_play_tool_sfx("steel_pop", door_pos, -3.5, _rng.randf_range(0.92, 1.14))
	elif _groan_cool <= 0.0 and _cutting:
		_groan_cool = 0.52
		if _cutting_glass:
			_play_tool_sfx("glass_cut", door_pos, -9.5, _rng.randf_range(0.92, 1.08))
		else:
			var load_pitch := lerpf(0.86, 1.24, clampf((bar - 180.0) / (HOLMATRO_MAX_BAR - 180.0), 0.0, 1.0))
			_play_tool_sfx("pump_groan", door_pos, -8.0, load_pitch)
	if (_audio_wait <= 0.0 or crossed_steel_pop) and audio_mgr != null and audio_mgr.has_method("play_hydraulic_spread"):
		_audio_wait = AUDIO_GAP
		audio_mgr.call("play_hydraulic_spread")

	if bool(res["completed"]):
		if "dash_roll" not in _phases_completed:
			_phases_completed.append("dash_roll")
		out["prompt"] = ""
		var safety_note := " [STABILIZED + 12V ISOLATED]" if (_vehicle_stabilized and _battery_disconnected) \
			else (" [UNSTABILIZED CUT!]" if not _vehicle_stabilized else " [SRS BATTERY HOT!]")
		out["msg"] = "A/B/C-PILLARS CUT, DOOR POPPED, ROOF FLAPPED & DASH ROLLED — PATIENT FREE (%s)%s" % [addr_s, safety_note]
	else:
		var pct := int(new_prog * 100.0)
		var base_prompt := "%s %s %d%% | %d BAR" % [phase, _progress_bar(new_prog), pct, roundi(bar)]
		out["prompt"] = (warn_text + "  |  " + base_prompt) if warn_text != "" else base_prompt
	return out


## Wedges 4-point polymer step-chocks under the wreck's rocker panels to stabilize suspension before cutting.
func deploy_step_chocks(player_pos: Vector3 = Vector3.INF) -> Dictionary:
	var door := _resolve_active_door(player_pos)
	if door.is_empty():
		return {"ok": false, "stabilized": _vehicle_stabilized, "msg": ""}
	_sync_door_safety_meta(door)
	if _vehicle_stabilized:
		return {"ok": true, "already": true, "stabilized": true, "msg": "Step-chocks already wedged (4-point cribbing secure)."}
	_vehicle_stabilized = true
	_unstabilized_warned = false
	var vid := int(door.get("vehicle_id", _vehicle_id))
	if crash_physics != null and vid != 0 and crash_physics.has_method("set_trapped_vehicle_stabilized"):
		crash_physics.set_trapped_vehicle_stabilized(vid, true)
	_place_step_chocks(door)
	var at: Vector3 = door.get("door_pos", Vector3.ZERO)
	_play_tool_sfx("chock_thunk", at, -5.0, _rng.randf_range(0.95, 1.05))
	var addr_s := str(door.get("address", address))
	vehicle_stabilized_changed.emit(addr_s, true)
	var next_hint := "[E] Next: Disconnect 12V Battery (%s SRS Hazard)" % ("EV HV /" if _vehicle_is_ev else "Live") if not _battery_disconnected else "Ready for Holmatro Extrication!"
	return {"ok": true, "stabilized": true, "msg": "4-POINT STEP-CHOCKS WEDGED — WRECK STABILIZED! " + next_hint}


## Disconnects 12V negative terminal (and checks EV high-voltage loop) to isolate undeployed SRS airbags & pretensioners.
func disconnect_vehicle_battery(player_pos: Vector3 = Vector3.INF) -> Dictionary:
	var door := _resolve_active_door(player_pos)
	if door.is_empty():
		return {"ok": false, "battery_disconnected": _battery_disconnected, "msg": ""}
	_sync_door_safety_meta(door)
	if _battery_disconnected:
		return {"ok": true, "already": true, "battery_disconnected": true, "msg": "12V battery & SRS inflators already isolated."}
	_battery_disconnected = true
	_srs_hazard_warned = false
	var vid := int(door.get("vehicle_id", _vehicle_id))
	if crash_physics != null and vid != 0 and crash_physics.has_method("set_trapped_vehicle_battery_disconnected"):
		crash_physics.set_trapped_vehicle_battery_disconnected(vid, true)
	var at: Vector3 = door.get("door_pos", Vector3.ZERO)
	_play_tool_sfx("battery_snip", at, -5.5, 1.0)
	var addr_s := str(door.get("address", address))
	var info := get_vehicle_safety_state()
	vehicle_hazards_secured.emit(addr_s, info)
	var bag_note := "Deployed primary bags + curtain canisters isolated" if _airbags_deployed_state else "UNDEPLOYED SRS airbags & pretensioners neutralized (5-10-20 clear)"
	var ev_note := " + EV HV orange loop verified" if _vehicle_is_ev else ""
	return {"ok": true, "battery_disconnected": true, "msg": "12V NEGATIVE CUT%s — %s! Ready for Holmatro Cut." % [ev_note, bag_note]}


## Live Battalion-Chief vehicle stabilization, battery disconnect, and SRS airbag hazard state.
func get_vehicle_safety_state() -> Dictionary:
	var srs_status := "ISOLATED (12V OFF)" if _battery_disconnected else (
		"DEPLOYED — SECONDARY CURTAIN/PRETENSIONER HAZARD" if _airbags_deployed_state else "LIVE UNDEPLOYED SRS AIRBAGS (5-10-20 RULE)"
	)
	return {
		"stabilized": _vehicle_stabilized,
		"step_chocks_placed": _vehicle_stabilized,
		"battery_disconnected": _battery_disconnected,
		"airbags_deployed": _airbags_deployed_state,
		"is_ev": _vehicle_is_ev,
		"srs_hazard_active": not _battery_disconnected,
		"srs_status": srs_status,
		"unstabilized_warning_issued": _unstabilized_warned,
		"srs_warning_issued": _srs_hazard_warned,
		"active_warning": _active_safety_warning,
		"stabilization_efficiency_mult": 1.0 if _vehicle_stabilized else 0.82,
	}


func get_extrication_status() -> Dictionary:
	return {
		"active": _extrication_active,
		"progress": _last_extrication_progress,
		"phase": _extrication_phase,
		"phase_id": _extrication_phase_id,
		"phases_completed": _phases_completed.duplicate(),
		"pressure_bar": _extrication_pressure_bar,
		"tool_equipped": _tool != null and _tool.get_ref() != null,
		"stabilized": _vehicle_stabilized,
		"step_chocks_placed": _vehicle_stabilized,
		"battery_disconnected": _battery_disconnected,
		"airbags_deployed": _airbags_deployed_state,
		"srs_hazard_active": not _battery_disconnected,
		"safety_warning": _active_safety_warning,
	}


static func _extrication_phase_id_for(prog: float) -> String:
	if prog < 0.14:
		return "glass_cut"
	if prog < 0.30:
		return "ab_pillars"
	if prog < 0.52:
		return "door_pop"
	if prog < 0.74:
		return "roof_flap"
	return "dash_roll"


static func _extrication_phase_label(prog: float) -> String:
	if prog < 0.14:
		return "GLASS MANAGEMENT — CUTTING LAMINATED WINDSHIELD"
	if prog < 0.30:
		return "A/B-PILLAR RELIEF CUTS — PEEL & PEEK SRS"
	if prog < 0.52:
		return "DOOR POP — SPREADING NADER PIN & HINGES"
	if prog < 0.74:
		return "C-PILLAR CUT & ROOF FLAP — CABIN ACCESS"
	return "DASH ROLL — RELIEVING PINNED LOWER EXTREMITIES"


static func _hydraulic_pressure_bar(prog: float) -> float:
	# Holmatro Pentheon ramps quickly under boron-steel load up to 720 bar relief valve; dips slightly during glass cut
	if prog < 0.14:
		return clampf(195.0 + 90.0 * (prog / 0.14) + 12.0 * sin(prog * 90.0), 180.0, 310.0)
	var load_curve := 0.38 + 0.62 * smoothstep(0.14, 0.86, prog)
	var bite_ripple := 26.0 * sin(prog * 32.0)
	return clampf(HOLMATRO_MAX_BAR * load_curve + bite_ripple, 220.0, HOLMATRO_MAX_BAR)


static func _progress_bar(prog: float, width: int = 10) -> String:
	var filled := clampi(roundi(prog * float(width)), 0, width)
	var bar := "["
	for i in range(width):
		bar += "█" if i < filled else "░"
	return bar + "]"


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

	var shard := BoxMesh.new()
	shard.size = Vector3(0.012, 0.006, 0.016)
	var glass_mat := StandardMaterial3D.new()
	glass_mat.albedo_color = Color(0.82, 0.93, 0.98, 0.85)
	glass_mat.roughness = 0.12
	glass_mat.metallic = 0.15
	glass_mat.emission_enabled = true
	glass_mat.emission = Color(0.65, 0.82, 0.92)
	glass_mat.emission_energy_multiplier = 1.2
	shard.material = glass_mat
	_glass_chips = VehicleCrashPhysics.SparkPool.new()
	_glass_chips.name = "LaminatedGlassChips"
	_glass_chips.build(GLASS_CHIP_COUNT, shard)
	_glass_chips.visibility_range_end = 50.0
	add_child(_glass_chips)


func _spray_laminated_glass(held: Node3D, delta: float) -> void:
	if _glass_chips == null or held == null or not held.is_inside_tree():
		return
	var arm := held.find_child("JawL", true, false) as Node3D
	var tip := arm.global_transform * JAW_TIP if arm != null and arm.is_inside_tree() else held.global_position
	var out_dir := (held.global_basis.z + Vector3.UP * 0.45).normalized()
	_glass_chips.spray(tip, out_dir * 0.45, 58.0 * delta, _floor_under(tip), _rng)


func _build_step_chocks() -> void:
	## 4-point yellow/black polymer step-chock cribbing cluster wedged under a trapped wreck's rocker sills (1 draw call).
	var yellow := Color(0.96, 0.78, 0.06)
	var rubber := Color(0.10, 0.10, 0.11)
	var b := Blocks.new()
	for side: float in [-1.0, 1.0]:
		for end: float in [-1.0, 1.0]:
			var x := side * 0.92
			var z := end * 1.15
			# Three stepped cribbing tiers facing inward under the pinch-weld rocker panel
			b.box(Vector3(x, 0.035, z), Vector3(0.36, 0.07, 0.15), yellow)
			b.box(Vector3(x + side * 0.05, 0.095, z), Vector3(0.26, 0.055, 0.145), yellow)
			b.box(Vector3(x + side * 0.10, 0.145, z), Vector3(0.15, 0.050, 0.140), yellow)
			b.box(Vector3(x, 0.005, z), Vector3(0.37, 0.010, 0.155), rubber)
	_step_chocks = b.node("VehicleStepChocks")
	_step_chocks.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_step_chocks.visibility_range_end = DRAW_DIST
	_step_chocks.visible = false
	add_child(_step_chocks)


func _place_step_chocks(door: Dictionary) -> void:
	if _step_chocks == null:
		return
	var vpos: Vector3 = door.get("vehicle_pos", door.get("door_pos", Vector3.ZERO))
	var aft: Vector3 = door.get("aft", Vector3.BACK)
	var n: Vector3 = door.get("normal", Vector3.RIGHT)
	var side_sign := float(door.get("side", 1.0))
	var right := (n * side_sign).normalized()
	var z_axis := Vector3(aft.x, 0.0, aft.z).normalized()
	if z_axis.length_squared() < 1e-4:
		z_axis = Vector3.BACK
	var x_axis := Vector3.UP.cross(z_axis).normalized()
	if x_axis.dot(right) < 0.0:
		x_axis = -x_axis
	var hw := float(door.get("half_wid", 0.92))
	var hl := float(door.get("half_len", 2.2))
	var gy := world_data.sample_height(vpos.x, vpos.z) + 0.01 if world_data != null else float(door.get("ground_y", vpos.y))
	var b := Basis(x_axis, Vector3.UP, z_axis) * Basis.from_scale(Vector3(clampf(hw / 0.92, 0.75, 1.35), 1.0, clampf(hl / 2.2, 0.75, 1.35)))
	var xf := Transform3D(b, Vector3(vpos.x, gy, vpos.z))
	if _step_chocks.is_inside_tree():
		_step_chocks.global_transform = xf
	else:
		_step_chocks.transform = xf
	_step_chocks.visible = true


func _build_tool_audio() -> void:
	if _tool_sfx != null:
		return
	_tool_sfx = AudioStreamPlayer3D.new()
	_tool_sfx.name = "HolmatroToolAudio"
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = SFX_SAMPLE_RATE
	gen.buffer_length = 0.65
	_tool_sfx.stream = gen
	_tool_sfx.unit_size = 6.0
	_tool_sfx.max_distance = 55.0
	add_child(_tool_sfx)
	_bake_tool_wavs()


func _bake_tool_wavs() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 72009
	# 1. Holmatro 720-bar hydraulic pump groan (138 Hz electric hydraulic motor + gear harmonics + oil bypass hiss)
	_tool_sfx_wavs["pump_groan"] = _synth_buf(0.52, func(t: float, _i: int) -> float:
		var env := minf(t / 0.04, 1.0) * minf((0.52 - t) / 0.08, 1.0)
		var f := 134.0 + 38.0 * t + 6.0 * sin(TAU * 9.0 * t)
		var motor := sin(TAU * f * t) * 0.48 + sin(TAU * f * 2.01 * t) * 0.28 + sin(TAU * f * 3.0 * t) * 0.14
		var fluid := rng.randf_range(-1.0, 1.0) * 0.16
		return (motor + fluid) * env * 0.72
	)
	# 2. Boron-steel pillar / Nader-pin snap POP (violent crisp impulse + metallic ring)
	_tool_sfx_wavs["steel_pop"] = _synth_buf(0.32, func(t: float, _i: int) -> float:
		var crack := exp(-t / 0.012) * rng.randf_range(-1.0, 1.0) * 1.4
		var ring := exp(-t / 0.075) * (sin(TAU * 520.0 * t) * 0.55 + sin(TAU * 1340.0 * t) * 0.35 + sin(TAU * 2410.0 * t) * 0.22)
		var thud := exp(-t / 0.045) * sin(TAU * 92.0 * t) * 0.85
		return clampf((crack + ring + thud) * 0.65, -0.92, 0.92)
	)
	# 3. Laminated windshield glass cutting rasp (Glas-Master / saw high-freq brittle crunch)
	_tool_sfx_wavs["glass_cut"] = _synth_buf(0.40, func(t: float, _i: int) -> float:
		var env := minf(t / 0.02, 1.0) * exp(-t / 0.28)
		var saw := 0.5 + 0.5 * sin(TAU * 26.0 * t)
		var grit := rng.randf_range(-1.0, 1.0) * (0.45 + 0.55 * saw)
		var tink := sin(TAU * 4200.0 * t) * 0.25 + sin(TAU * 6350.0 * t) * 0.18
		return clampf((grit * 0.70 + tink * saw) * env * 0.75, -0.90, 0.90)
	)
	# 4. Step-chock wedge thunk under pinch-weld sill
	_tool_sfx_wavs["chock_thunk"] = _synth_buf(0.20, func(t: float, _i: int) -> float:
		var thump := exp(-t / 0.032) * (sin(TAU * 115.0 * t) * 0.80 + sin(TAU * 240.0 * t) * 0.35)
		var scuff := exp(-t / 0.055) * rng.randf_range(-1.0, 1.0) * 0.28
		return clampf((thump + scuff) * 0.80, -0.90, 0.90)
	)
	# 5. 12V battery cable shear & relay drop click
	_tool_sfx_wavs["battery_snip"] = _synth_buf(0.16, func(t: float, _i: int) -> float:
		var snip := exp(-t / 0.010) * (rng.randf_range(-1.0, 1.0) * 0.85 + sin(TAU * 1850.0 * t) * 0.55)
		var relay := exp(-maxf(t - 0.055, 0.0) / 0.015) * (1.0 if t >= 0.055 else 0.0) * sin(TAU * 920.0 * t) * 0.55
		return clampf((snip + relay) * 0.75, -0.90, 0.90)
	)


static func _synth_buf(seconds: float, fn: Callable) -> PackedVector2Array:
	var n := int(seconds * SFX_SAMPLE_RATE)
	var out := PackedVector2Array()
	out.resize(n)
	for i in range(n):
		var s := float(fn.call(float(i) / float(SFX_SAMPLE_RATE), i))
		out[i] = Vector2(s, s)
	return out


func _play_tool_sfx(key: String, at: Vector3, vol_db: float, pitch: float) -> void:
	if _tool_sfx == null or not is_inside_tree() or not _tool_sfx_wavs.has(key):
		return
	_tool_sfx.stop()
	_tool_sfx.global_position = at
	_tool_sfx.volume_db = vol_db
	_tool_sfx.pitch_scale = pitch
	_tool_sfx.play()
	var pb := _tool_sfx.get_stream_playback() as AudioStreamGeneratorPlayback
	if pb == null:
		return
	var buf: PackedVector2Array = _tool_sfx_wavs[key]
	pb.push_buffer(buf.slice(0, mini(buf.size(), pb.get_frames_available())))


func _resolve_active_door(player_pos: Vector3) -> Dictionary:
	if crash_physics != null and player_pos.is_finite():
		var near := crash_physics.get_nearest_trapped_door(player_pos, TOOL_REACH)
		if bool(near.get("found", false)) and not bool(near.get("opened", false)):
			return near
	if not _door.is_empty() and not bool(_door.get("opened", false)):
		return _door
	return {}


func _sync_door_safety_meta(door: Dictionary) -> void:
	var vid := int(door.get("vehicle_id", 0))
	if vid != 0 and vid != _vehicle_id and stage == Stage.NONE:
		_vehicle_id = vid
		_door = door
		_vehicle_stabilized = bool(door.get("stabilized", false))
		_battery_disconnected = bool(door.get("battery_disconnected", false))
		_unstabilized_warned = false
		_srs_hazard_warned = false
		_phases_completed.clear()
	_airbags_deployed_state = bool(door.get("airbags_deployed", false))
	_vehicle_is_ev = bool(door.get("is_ev", false))
	if bool(door.get("stabilized", false)):
		_vehicle_stabilized = true
	if bool(door.get("battery_disconnected", false)):
		_battery_disconnected = true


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
	_sync_door_safety_meta(door)
	var prog := float(door["progress"])
	var stab_prefix := ""
	if not _vehicle_stabilized:
		stab_prefix = "[E] Wedge Step-Chocks First (Stabilize Wreck!) | "
	elif not _battery_disconnected:
		var tag := "12V/EV HV" if _vehicle_is_ev else "12V Battery"
		stab_prefix = "[E] Disconnect %s (SRS Airbag Hazard) | " % tag
	if tool_id != TOOL_ID:
		return stab_prefix + "Patient trapped: [Shift+H] or Engine 9 Bay R3 -> Holmatro Jaws of Life"
	if prog > 0.01:
		var warn := "⚠ UNSTABILIZED! " if not _vehicle_stabilized else ("⚠ SRS HOT! " if not _battery_disconnected else "")
		return "%s[HOLD LMB / RT] %s %s %d%%" % [warn, _extrication_phase_label(prog), _progress_bar(prog), int(prog * 100.0)]
	return stab_prefix + "[HOLD LMB / RT] Holmatro: Cut Glass -> A/B/C-Pillars -> Door Pop -> Roof Flap -> Dash Roll (0%)"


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
	_init_patient_vitals(kind, false)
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


## Realistic PF&R paramedic triage vitals for the active patient (AVPU/GCS, SpO2, COHb%, HR, BP, RR, Shock Index).
func get_patient_vitals() -> Dictionary:
	if stage == Stage.NONE or _vitals_live.is_empty():
		return {}
	var out := _vitals_live.duplicate(true)
	var sbp := maxf(float(out["bp_sys"]), 1.0)
	out["bp_str"] = "%d/%d" % [roundi(sbp), roundi(float(out["bp_dia"]))]
	out["shock_index"] = snappedf(float(out["hr_bpm"]) / sbp, 0.01)
	out["stabilized"] = stage in [Stage.STABLE, Stage.LOADING, Stage.LOADED]
	out["loaded"] = stage == Stage.LOADED
	out["amr_handoff_ready"] = stage in [Stage.STABLE, Stage.LOADING, Stage.LOADED]
	out["amr_handoff_complete"] = _amr_handoff_done
	out["trauma_checklist"] = get_trauma_triage_checklist()
	out["summary_line"] = format_vitals_summary()
	return out


## Live PF&R Paramedic Engine rapid trauma triage checklist (airway, bleeding control, C-collar, backboard -> AMR Medic).
func get_trauma_triage_checklist() -> Dictionary:
	if _trauma_checklist.is_empty():
		return {
			"bleeding_control": false,
			"airway_secured": false,
			"c_collar_applied": false,
			"backboard_packaged": false,
			"active_step_id": "",
			"active_step_label": "",
		}
	return _trauma_checklist.duplicate(true)


func format_vitals_summary() -> String:
	if _vitals_live.is_empty():
		return ""
	var gcs := roundi(float(_vitals_live["gcs"]))
	var avpu := str(_vitals_live["avpu"])
	var spo2 := roundi(float(_vitals_live["spo2_pct"]))
	var cohb := float(_vitals_live["cohb_pct"])
	var hr := roundi(float(_vitals_live["hr_bpm"]))
	var bp_s := roundi(float(_vitals_live["bp_sys"]))
	var bp_d := roundi(float(_vitals_live["bp_dia"]))
	return "GCS %d (%s) | SpO2 %d%% | COHb %.1f%% | HR %d | BP %d/%d" % [gcs, avpu, spo2, cohb, hr, bp_s, bp_d]


## Authentic PF&R-to-AMR Medic 309 MIST verbal handoff summary (Mechanism, Injuries/Status, Signs/Vitals, Treatments).
func format_amr_handoff_report() -> String:
	if _vitals_live.is_empty():
		return ""
	var tx := str(_vitals_live.get("intervention", "Basic Life Support"))
	if call_type in TRAUMA:
		var done_items: PackedStringArray = PackedStringArray()
		if bool(_trauma_checklist.get("bleeding_control", false)):
			done_items.append("Bleeding Controlled")
		if bool(_trauma_checklist.get("airway_secured", false)):
			done_items.append("Airway/15L O2")
		if bool(_trauma_checklist.get("c_collar_applied", false)):
			done_items.append("Rigid C-Collar/IV")
		if bool(_trauma_checklist.get("backboard_packaged", false)):
			done_items.append("Backboard + Head Blocks")
		if not done_items.is_empty():
			tx = ", ".join(done_items)
	return "AMR MEDIC 309 HANDOFF (%s): %s | %s | Tx: %s" % [
		str(_vitals_live.get("triage_tag", "YELLOW")),
		str(_vitals_live.get("mechanism", "EMS Patient")),
		format_vitals_summary(),
		tx,
	]


## For the AMR crew: {staged, xf, loaded, trauma, patient, vitals, handoff_report, handoff_complete, stage, call_type, address}.
## loaded = the patient is on the mattress or on the way up to it.
func get_stretcher_state() -> Dictionary:
	if stage == Stage.NONE or _stretcher == null or not _stretcher.visible:
		return {"staged": false}
	return {
		"staged": true,
		"xf": _stretcher.global_transform if _stretcher.is_inside_tree() else _stretcher.transform,
		"loaded": stage == Stage.LOADING or stage == Stage.LOADED,
		"trauma": call_type in TRAUMA,
		"patient": _patient.global_transform if is_instance_valid(_patient) and _patient.is_inside_tree() else _figure.transform,
		"vitals": get_patient_vitals(),
		"trauma_checklist": get_trauma_triage_checklist(),
		"vehicle_safety": get_vehicle_safety_state(),
		"handoff_report": format_amr_handoff_report(),
		"handoff_complete": _amr_handoff_done,
		"stage": stage,
		"call_type": call_type,
		"address": address,
	}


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
	_last_extrication_progress = 0.0
	_extrication_active = false
	_extrication_pressure_bar = 0.0
	_extrication_phase = ""
	_extrication_phase_id = ""
	_phases_completed.clear()
	_vehicle_stabilized = false
	_battery_disconnected = false
	_airbags_deployed_state = false
	_vehicle_is_ev = false
	_unstabilized_warned = false
	_srs_hazard_warned = false
	_active_safety_warning = ""
	_cutting_glass = false
	_trauma_step_idx = -1
	_trauma_checklist.clear()
	_vitals_init.clear()
	_vitals_target.clear()
	_vitals_live.clear()
	_amr_handoff_done = false
	if _stretcher != null:
		_stretcher.visible = false
		_solid.collision_layer = 0
		_figure.visible = false
	if _step_chocks != null:
		_step_chocks.visible = false
	if _glass_chips != null:
		_glass_chips.clear()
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
	_vehicle_stabilized = bool(door.get("stabilized", false))
	_battery_disconnected = bool(door.get("battery_disconnected", false))
	_airbags_deployed_state = bool(door.get("airbags_deployed", false))
	_vehicle_is_ev = bool(door.get("is_ev", false))
	_init_patient_vitals(kind, true)
	_patient = _figure
	_figure.visible = false
	var n: Vector3 = door["normal"]
	var aft: Vector3 = door["aft"]
	# Behind the opening and a lane's width out, clear of where the door lands. Head end toward the front of the car.
	var at := _door_ground() + n * 2.45 + aft * 1.55
	_place_stretcher(Transform3D(_lying_basis(-aft), at))
	_stage_lifepaks()


func _init_patient_vitals(kind: String, entrapped: bool) -> void:
	_amr_handoff_done = false
	var k := kind.to_lower()
	if k in FIRE_SMOKE_TYPES or "fire" in k or "smoke" in k or "victim" in k:
		_vitals_init = {
			"avpu": "V", "gcs": 12.0, "spo2_pct": 84.0, "cohb_pct": 24.5,
			"hr_bpm": 124.0, "bp_sys": 104.0, "bp_dia": 68.0, "rr_rpm": 26.0,
			"triage_tag": "RED (IMMEDIATE)", "mechanism": "Smoke Inhalation / CO Toxicity",
			"intervention": "High-Flow 15 L/min NRB O2 + Rad-57 CO-Oximetry + Airway",
		}
		_vitals_target = {
			"avpu": "A", "gcs": 14.0, "spo2_pct": 96.0, "cohb_pct": 16.0,
			"hr_bpm": 102.0, "bp_sys": 114.0, "bp_dia": 74.0, "rr_rpm": 20.0,
			"triage_tag": "YELLOW (STABILIZED)", "mechanism": "Smoke Inhalation / CO Toxicity",
			"intervention": "High-Flow 15 L/min NRB O2 + Rad-57 CO-Oximetry + Airway",
		}
	elif k in TRAUMA or "mvc" in k or "crash" in k:
		_vitals_init = {
			"avpu": "P" if entrapped else "V", "gcs": 10.0 if entrapped else 12.0, "spo2_pct": 91.0, "cohb_pct": 1.2,
			"hr_bpm": 122.0 if entrapped else 114.0, "bp_sys": 92.0 if entrapped else 98.0, "bp_dia": 60.0 if entrapped else 64.0, "rr_rpm": 24.0,
			"triage_tag": "RED (TRAUMA)", "mechanism": "MVC Blunt Trauma / Entrapment" if entrapped else "MVC Blunt Trauma",
			"intervention": "C-Spine Collar + Backboard + 18G IV NS + O2",
		}
		_vitals_target = {
			"avpu": "A", "gcs": 13.0, "spo2_pct": 98.0, "cohb_pct": 1.1,
			"hr_bpm": 98.0, "bp_sys": 112.0, "bp_dia": 72.0, "rr_rpm": 18.0,
			"triage_tag": "YELLOW (TRAUMA STABLE)", "mechanism": "MVC Blunt Trauma / Entrapment" if entrapped else "MVC Blunt Trauma",
			"intervention": "C-Spine Collar + Backboard + 18G IV NS + O2",
		}
	elif k in ["medical_overdose", "overdose"]:
		_vitals_init = {
			"avpu": "U", "gcs": 6.0, "spo2_pct": 78.0, "cohb_pct": 1.4,
			"hr_bpm": 56.0, "bp_sys": 92.0, "bp_dia": 58.0, "rr_rpm": 6.0,
			"triage_tag": "RED (IMMEDIATE)", "mechanism": "Suspected Opioid Overdose",
			"intervention": "4 mg IN Naloxone + BVM O2 + Airway",
		}
		_vitals_target = {
			"avpu": "V", "gcs": 13.0, "spo2_pct": 97.0, "cohb_pct": 1.3,
			"hr_bpm": 88.0, "bp_sys": 118.0, "bp_dia": 76.0, "rr_rpm": 16.0,
			"triage_tag": "YELLOW (ROSC/ALERT)", "mechanism": "Suspected Opioid Overdose",
			"intervention": "4 mg IN Naloxone + BVM O2 + Airway",
		}
	else:
		_vitals_init = {
			"avpu": "A", "gcs": 14.0, "spo2_pct": 91.0, "cohb_pct": 1.5,
			"hr_bpm": 108.0, "bp_sys": 148.0, "bp_dia": 92.0, "rr_rpm": 22.0,
			"triage_tag": "YELLOW (DELAYED)", "mechanism": "Acute Medical / Cardiac",
			"intervention": "LIFEPAK 35 12-Lead ECG + O2 + IV Access",
		}
		_vitals_target = {
			"avpu": "A", "gcs": 15.0, "spo2_pct": 98.0, "cohb_pct": 1.4,
			"hr_bpm": 86.0, "bp_sys": 134.0, "bp_dia": 84.0, "rr_rpm": 16.0,
			"triage_tag": "GREEN (STABLE)", "mechanism": "Acute Medical / Cardiac",
			"intervention": "LIFEPAK 35 12-Lead ECG + O2 + IV Access",
		}
	_vitals_live = _vitals_init.duplicate(true)
	_trauma_step_idx = -1
	_trauma_checklist = {
		"bleeding_control": false,
		"airway_secured": false,
		"c_collar_applied": false,
		"backboard_packaged": false,
		"active_step_id": "",
		"active_step_label": "",
	}


func _update_live_vitals(treat_frac: float) -> void:
	if _vitals_init.is_empty() or _vitals_target.is_empty():
		return
	var t := clampf(treat_frac, 0.0, 1.0)
	var k := t * t * (3.0 - 2.0 * t)
	if call_type in TRAUMA:
		# Clinical trauma response curves tied to PF&R Paramedic X-A-B-C-E sequence:
		#   0-25%: Bleeding control stabilizes BP & lowers tachycardic HR
		#  25-50%: Jaw-thrust airway + 15L NRB O2 restores SpO2 & RR
		#  50-75%: Rigid C-collar + 18G IV bolus improves perfusion & GCS/AVPU
		#  75-100%: Long spine backboard + head blocks packaging for Stryker extraction
		var k_bleed := smoothstep(0.0, 0.60, t)
		var k_airway := smoothstep(0.20, 0.65, t)
		var k_neuro := smoothstep(0.45, 0.95, t)
		_vitals_live["bp_sys"] = lerpf(float(_vitals_init["bp_sys"]), float(_vitals_target["bp_sys"]), k_bleed)
		_vitals_live["bp_dia"] = lerpf(float(_vitals_init["bp_dia"]), float(_vitals_target["bp_dia"]), k_bleed)
		_vitals_live["hr_bpm"] = lerpf(float(_vitals_init["hr_bpm"]), float(_vitals_target["hr_bpm"]), k_bleed)
		_vitals_live["spo2_pct"] = lerpf(float(_vitals_init["spo2_pct"]), float(_vitals_target["spo2_pct"]), k_airway)
		_vitals_live["rr_rpm"] = lerpf(float(_vitals_init["rr_rpm"]), float(_vitals_target["rr_rpm"]), k_airway)
		_vitals_live["cohb_pct"] = lerpf(float(_vitals_init["cohb_pct"]), float(_vitals_target["cohb_pct"]), k)
		_vitals_live["gcs"] = lerpf(float(_vitals_init["gcs"]), float(_vitals_target["gcs"]), k_neuro)
		_advance_trauma_triage_steps(t)
	else:
		for key: String in ["gcs", "spo2_pct", "cohb_pct", "hr_bpm", "bp_sys", "bp_dia", "rr_rpm"]:
			_vitals_live[key] = lerpf(float(_vitals_init[key]), float(_vitals_target[key]), k)
	_vitals_live["avpu"] = str(_vitals_target["avpu"]) if t >= 0.65 else str(_vitals_init["avpu"])
	_vitals_live["triage_tag"] = str(_vitals_target["triage_tag"]) if t >= 0.95 else str(_vitals_init["triage_tag"])


func _advance_trauma_triage_steps(t: float) -> void:
	var step_idx := 0
	for i in range(TRAUMA_TRIAGE_STEPS.size()):
		if t >= float((TRAUMA_TRIAGE_STEPS[i] as Array)[0]):
			step_idx = i
	_trauma_checklist["bleeding_control"] = t >= 0.22
	_trauma_checklist["airway_secured"] = t >= 0.48
	_trauma_checklist["c_collar_applied"] = t >= 0.72
	_trauma_checklist["backboard_packaged"] = t >= 0.96
	var cur: Array = TRAUMA_TRIAGE_STEPS[step_idx]
	_trauma_checklist["active_step_id"] = str(cur[1])
	_trauma_checklist["active_step_label"] = str(cur[2])
	if step_idx != _trauma_step_idx:
		_trauma_step_idx = step_idx
		trauma_triage_step_changed.emit(str(cur[1]), str(cur[2]), address)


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

## [E]. {consumed, did, stage, msg, address}. did: "" | "stabilized_vehicle" | "battery_disconnected" | "treating" | "loading" | "busy".
func interact_ems(player_pos: Vector3) -> Dictionary:
	var out := {"consumed": false, "did": "", "stage": stage, "msg": "", "address": address}
	# Battalion-Chief pre-cut safety: while a patient is trapped (or player stands next to any jammed wreck),
	# [E] deploys 4-point step-chocks first, then disconnects 12V negative battery / EV HV loop to isolate SRS airbags!
	var trap_door := _resolve_active_door(player_pos)
	if not trap_door.is_empty() and (stage == Stage.TRAPPED or stage == Stage.NONE):
		var door_pos: Vector3 = trap_door.get("door_pos", Vector3.INF)
		var near_door := door_pos.is_finite() and Vector2(door_pos.x - player_pos.x, door_pos.z - player_pos.z).length() <= TOOL_REACH
		if near_door:
			_sync_door_safety_meta(trap_door)
			if not _vehicle_stabilized:
				var ch := deploy_step_chocks(player_pos)
				out["consumed"] = true
				out["did"] = "stabilized_vehicle"
				out["msg"] = str(ch.get("msg", ""))
				out["address"] = str(trap_door.get("address", address))
				return out
			if not _battery_disconnected:
				var bt := disconnect_vehicle_battery(player_pos)
				out["consumed"] = true
				out["did"] = "battery_disconnected"
				out["msg"] = str(bt.get("msg", ""))
				out["address"] = str(trap_door.get("address", address))
				return out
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
				# Collar, straps, long spine backboard & head blocks: dispatch sitting pose doesn't fit a Stryker mattress
				_dispatch_patient = _patient
				_packaged_for_dispatch = true
				_show_figure("packaged", Transform3D(_lying_basis(_patient.global_transform.basis.z), _patient.global_position))
				_dispatch_patient.visible = false
			else:
				_figure.mesh = _bodies["packaged"]
			_begin_move(_on_mattress(), LOAD_TIME, 0.30)
			out["did"] = "loading"
			out["msg"] = "Backboard extraction onto Stryker -> " + format_amr_handoff_report()
		Stage.RELEASING, Stage.TREATING, Stage.LOADING:
			out["did"] = "busy"
		_:
			return out
	out["consumed"] = true
	out["stage"] = stage
	return out


## {found, prompt} for the HUD: the jammed door first, then the patient with live PF&R triage vitals.
func get_prompt_for_player(player_pos: Vector3, equipped_tool_id: String) -> Dictionary:
	if crash_physics != null:
		var door := crash_physics.get_nearest_trapped_door(player_pos, TOOL_REACH)
		if bool(door["found"]) and not bool(door["opened"]):
			return {"found": true, "prompt": _door_prompt(door, equipped_tool_id)}
	var text := ""
	if _in_reach(player_pos):
		var vitals_str := format_vitals_summary()
		var tag := str(_vitals_live.get("triage_tag", "EMS"))
		match stage:
			Stage.WAITING:
				if call_type in TRAUMA:
					text = "[E] PF&R Rapid Trauma Triage (Bleeding/Airway/C-Collar/Backboard) [%s • %s]" % [tag, vitals_str]
				else:
					text = "[E] Treat Patient [%s • %s]" % [tag, vitals_str] if vitals_str != "" else "[E] Stabilize Patient (Vitals / Narcan / C-Collar)"
			Stage.TREATING:
				var pct := int(clampf(_clock / TREAT_TIME, 0.0, 1.0) * 100.0)
				var step_lbl := str(_trauma_checklist.get("active_step_label", ""))
				if call_type in TRAUMA and step_lbl != "":
					text = "%s (%d%%) [%s]" % [step_lbl, pct, vitals_str]
				else:
					text = "Stabilizing… %d%% [%s]" % [pct, vitals_str]
			Stage.STABLE:
				if call_type in TRAUMA:
					text = "[E] Backboard Extraction onto Stryker -> AMR Medic 309 [%s • %s]" % [tag, vitals_str]
				else:
					text = "[E] Load onto Stryker -> AMR Medic 309 [%s • %s]" % [tag, vitals_str] if vitals_str != "" else "[E] Load Patient onto Stryker Stretcher -> AMR Medic 309"
			Stage.LOADING:
				text = "Backboard Extraction onto Stryker Power-PRO XT -> AMR Medic 309…" if call_type in TRAUMA else "Loading onto Stryker Power-PRO XT -> AMR Medic 309…"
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
	var v_str := format_vitals_summary()
	var suffix := (" [%s]" % v_str) if v_str != "" else ""
	if call_type in FIRE_SMOKE_TYPES or "fire" in call_type or "smoke" in call_type:
		return "High-flow 15 L/min NRB O2 on, Rad-57 CO-oximetry running…" + suffix
	match call_type:
		"medical_overdose", "overdose":
			return "Airway open, 4 mg intranasal Narcan given, BVM O2…" + suffix
		"mvc", "car_into_building", "trauma":
			return "PF&R Rapid Trauma Triage: Bleeding control, jaw-thrust airway + 15L O2, rigid C-collar & backboard…" + suffix
	return "Taking vitals, oxygen on, LIFEPAK 35 12-lead running…" + suffix


func _beep() -> void:
	if audio_mgr != null and audio_mgr.has_method("play_ecg_beep"):
		var hr := float(_vitals_live.get("hr_bpm", 88.0))
		audio_mgr.call("play_ecg_beep", hr)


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
	if held != null:
		if not is_equal_approx(_spread, _spread_want) or _cutting:
			_spread = move_toward(_spread, _spread_want, delta * 1.6)
			var vib := sin(_bite * TAU * 3.0) * 0.014 if _cutting else 0.0
			animate_holmatro_jaws(held, clampf(_spread + vib, 0.0, 1.0))
	if _sparks != null:
		if _cutting and held != null:
			_spark_tips(held, delta)
		_cutting = false
		_sparks.step(delta)
	if _glass_chips != null:
		if _cutting_glass and held != null:
			_spray_laminated_glass(held, delta)
		_cutting_glass = false
		_glass_chips.step(delta)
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
			_update_live_vitals(clampf(_clock / TREAT_TIME, 0.0, 1.0))
			if _clock >= TREAT_TIME:
				_update_live_vitals(1.0)
				stage = Stage.STABLE
				_beep()
				ems_patient_stabilized.emit(address)
		Stage.LOADING:
			if _move_patient():
				stage = Stage.LOADED
				_amr_handoff_done = true
				# Crew transitions monitor from ground onto Stryker cot bracket for seamless AMR Medic 309 transport!
				if _lifepak_ground != null:
					_lifepak_ground.visible = false
				if _lifepak_cot != null:
					_lifepak_cot.visible = true
				_beep()
				ems_patient_loaded.emit(address)
				amr_handoff_completed.emit(address, {
					"address": address,
					"call_type": call_type,
					"vitals": get_patient_vitals(),
					"trauma_checklist": get_trauma_triage_checklist(),
					"vehicle_safety": get_vehicle_safety_state(),
					"extrication_phases": _phases_completed.duplicate(),
					"mist_summary": format_amr_handoff_report(),
					"unit": "AMR Medic 309",
				})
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
		var board_yellow := Color(0.96, 0.78, 0.08)
		var foam_red := Color(0.76, 0.10, 0.08)
		# Authentic PF&R safety-yellow HDPE long spine backboard + side head-immobilizer blocks under packaged patient.
		b.box(Vector3(0.0, 0.018, -0.02), Vector3(0.44, 0.032, 1.82), board_yellow)
		for hs: float in [-1.0, 1.0]:
			b.box(Vector3(hs * 0.145, 0.105, 0.74), Vector3(0.075, 0.145, 0.19), foam_red)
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
	if _tool_sfx != null and is_instance_valid(_tool_sfx):
		_tool_sfx.stop()
		_tool_sfx.stream = null
		_tool_sfx = null
	_tool_sfx_wavs.clear()
	if _step_chocks != null and is_instance_valid(_step_chocks):
		_step_chocks.queue_free()
		_step_chocks = null
	if _glass_chips != null and is_instance_valid(_glass_chips):
		_glass_chips.queue_free()
		_glass_chips = null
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
