class_name PFRCrewmatesController
extends Node3D
## V11 AUTONOMOUS PORTLAND FIRE & RESCUE ENGINE 9 CREWMATES & BATTALION CHIEF C4
##   - Authentic PF&R Station 9 company + Battalion Chief C4 with exact Cairns helmet hierarchy:
##       * 3 Firefighters = YELLOW Cairns helmets (#f2c618):
##           - "driver"  : Eng. Marcus Cole  (Front-Left Seat, Exterior Pump Panel on Scene)
##           - "nozzle"  : FF Elena Reyes    (Rear-Left Seat, Front Entry Attack Line on Scene)
##           - "hydrant" : FF Devon Brooks   (Rear-Right Seat, Nearest Hydrant Supply on Scene)
##       * Company Officer = RED Cairns helmet (#d91e18):
##           - "officer" : Capt. Sarah Lindholm (Front-Right Seat, 360/Alpha Size-Up w/ Radio on Scene)
##       * Battalion Chief C4 = WHITE Cairns helmet (#f4f6f8):
##           - "chief_c4": Chief Ray Vance   (Station 9 C4 Pad, Upwind Incident Command Post on Scene)
##   - Dynamic 4-Seat Role Alignment via set_player_role("driver"|"officer"|"nozzle"|"hydrant"):
##     hides the player's chosen role twin so you never collide with yourself while the other 3
##     Engine 9 crewmates fill the remaining seats and execute their fireground assignments!
##   - Smooth procedural idle breathing, walking/jogging stride, seated cab posture, task gestures
##     (radio mic, pump panel levers, nozzle ready, hydrant valve), and GTA-style [E] dialogue
##     with floating 3D billboard speech bubbles!

const CREW_LAYER := 16                   # Physics Layer 5 (solid on foot, 0 while seated/hidden)
const VISUAL_LAYER := 1                  # Layer 1: visible on foot, 3P chase & inside 1P cab
const CULL_DIST := 85.0
const CULL_MARGIN := 8.0
const CAB_HIDE_CAM_DIST := 0.65          # Hide crewmate mesh if within 0.65 m of active 1P camera
const ON_SCENE_RADIUS := 65.0            # Engine 9 stopped within 65 m of call triggers fireground ops
const BOARD_SPEED_THRESHOLD := 1.2       # Engine 9 speed > 1.2 m/s (or is_driven) boards crew into cab
const BUBBLE_DURATION := 5.0
const BUBBLE_FADE_TIME := 0.9

const HELMET_YELLOW := Color("#f2c618")  # 3 Firefighters (Driver, Nozzle, Hydrant)
const HELMET_RED := Color("#d91e18")     # Company Officer (Captain)
const HELMET_WHITE := Color("#f4f6f8")   # Battalion Chief C4

const MODEL_CANDIDATES := [
	"res://assets_v4/hero_firefighter_v10.glb",
	"res://assets_v4/hero_firefighter_pfr.glb",
	"res://assets_v4/anim_pedestrian_casual.glb",
]

const VALID_PLAYER_ROLES := ["driver", "officer", "nozzle", "hydrant"]

## Exact Engine 9 cab seat coordinates in Engine 9 local space (facing -Z forward)
const SEAT_LOCAL := {
	"driver":  Vector3(-0.68, 1.38, -2.95),
	"officer": Vector3( 0.68, 1.38, -2.95),
	"nozzle":  Vector3(-0.68, 1.38, -1.55),
	"hydrant": Vector3( 0.68, 1.38, -1.55),
}

## Clean dismount offsets beside Engine 9's cab doors in Engine 9 local space
const DISMOUNT_LOCAL := {
	"driver":  Vector3(-2.15, 0.0, -2.65),
	"officer": Vector3( 2.15, 0.0, -2.65),
	"nozzle":  Vector3(-2.15, 0.0, -1.35),
	"hydrant": Vector3( 2.15, 0.0, -1.35),
}

## Driver-side exterior stainless pump panel work spot in Engine 9 local space
const PUMP_PANEL_LOCAL := Vector3(-1.55, 0.0, -0.50)

## Station 9 idle positions (X, Z, yaw_deg) — all clear of Engine 9 Bay 1 path & solid walls
const STATION_IDLE_SPOTS := {
	"driver":   [Vector2(-23.2, -2.05), 0.0],       # Inspecting Engine 9 driver-side compartments
	"officer":  [Vector2(-22.5, -7.20), 90.0],      # Bay 1 apron between Engine 9 & Chief C4, facing Chavez Blvd
	"nozzle":   [Vector2(-14.2, -3.40), 75.0],      # Checking crosslay / Bay 1 lockers
	"hydrant":  [Vector2(-15.8, -7.85), 15.0],      # Near Bay 1/2 median SCBA ready bench
	"chief_c4": [Vector2(-19.7, -9.25), 14.0],      # Beside Chief C4's rear command tray (clear of its 1.45 m slide-out)
}

enum CrewState { STATION_IDLE, SEATED, ON_SCENE_MOVE, ON_SCENE_WORK, TALKING }


class CrewMember:
	var role: String = ""                 # "driver", "officer", "nozzle", "hydrant", "chief_c4"
	var crew_name: String = ""
	var short_title: String = ""
	var helmet_color: Color = HELMET_YELLOW
	var helmet_color_name: String = "YELLOW"
	var shield_number: String = "9"
	var is_engine9_crew: bool = true
	var is_player_role: bool = false

	var body: AnimatableBody3D
	var vis_root: Node3D
	var model_root: Node3D
	var bubble_label: Label3D
	var is_hero_rig: bool = false

	# Articulated joint references (supports hero_firefighter_pfr.glb & anim_pedestrian_casual.glb)
	var pelvis: Node3D
	var spine: Node3D
	var chest: Node3D
	var head: Node3D
	var helmet: Node3D
	var scba: Node3D
	var hip_l: Node3D
	var hip_r: Node3D
	var knee_l: Node3D
	var knee_r: Node3D
	var shoulder_l: Node3D
	var shoulder_r: Node3D
	var elbow_l: Node3D
	var elbow_r: Node3D
	var pelvis_rest_y: float = 0.94

	# Runtime AI & animation state
	var state: CrewState = CrewState.STATION_IDLE
	var prev_state: CrewState = CrewState.STATION_IDLE
	var home_pos: Vector3 = Vector3.ZERO
	var home_yaw: float = 0.0
	var target_pos: Vector3 = Vector3.ZERO
	var work_yaw: float = 0.0
	var cur_yaw: float = 0.0
	var move_speed: float = 2.6
	var cur_speed: float = 0.0
	var phase: float = 0.0
	var mood: float = 0.0
	var talk_timer: float = 0.0
	var talk_yaw: float = 0.0
	var bubble_timer: float = 0.0
	var line_idx: int = 0
	var scene_task: String = ""
	var seat_local: Vector3 = Vector3.ZERO
	var dismount_local: Vector3 = Vector3.ZERO


var world_data: WorldData
var engine9_ref: Node3D
var player_ref: Node3D
var active_call: Dictionary = {}
var player_role: String = "driver"
var members: Array[CrewMember] = []
var members_by_role: Dictionary = {}     # role -> CrewMember

var _is_setup: bool = false
var _time: float = 0.0
var _parked_on_scene_t: float = 0.0
var _on_scene_deployed: bool = false
var _model_scene: PackedScene = null
var _model_path: String = ""
var _model_is_hero: bool = false
var _c4_station_xz: Vector2 = STATION_IDLE_SPOTS["chief_c4"][0]
var _hydrant_cache_pos: Vector3 = Vector3.ZERO
var _hydrant_cache_valid: bool = false


func setup(wd: WorldData, e9: Node3D, player_node: Node3D = null) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "PFR_Crewmates_Controller"
	world_data = wd
	engine9_ref = e9
	player_ref = player_node
	_load_base_model()
	_spawn_all_crewmates()
	set_player_role(player_role)
	print("[PFRCrewmatesController] Spawned %d PF&R crew (%s): 3 Yellow / 1 Red / 1 White C4 | Player role: %s" % [
		members.size(), _model_path.get_file() if _model_path != "" else "fallback", player_role
	])


func set_player_role(role: String) -> void:
	## Aligns the 4 Engine 9 cab/fireground seats to the player's chosen role:
	## hides the player's AI twin and activates the remaining 3 Engine 9 crewmates (+ Chief C4).
	var norm := role.strip_edges().to_lower()
	if not (norm in VALID_PLAYER_ROLES):
		push_warning("PFRCrewmatesController: unknown player role '%s' (expected driver/officer/nozzle/hydrant)" % role)
		return
	player_role = norm
	for m in members:
		if not m.is_engine9_crew:
			m.is_player_role = false
			m.body.visible = true
			continue
		var hide_me := (m.role == player_role)
		m.is_player_role = hide_me
		if hide_me:
			m.body.visible = false
			m.body.collision_layer = 0
			m.bubble_timer = 0.0
			if m.bubble_label != null:
				m.bubble_label.visible = false
		else:
			m.body.visible = true
			if m.state == CrewState.SEATED:
				m.body.collision_layer = 0
				_snap_to_cab_seat(m)
			else:
				m.body.collision_layer = CREW_LAYER
				if _on_scene_deployed and not active_call.is_empty():
					_assign_scene_task_for_member(m, true)


func set_active_call(call: Dictionary) -> void:
	active_call = call.duplicate(true) if call != null else {}
	_parked_on_scene_t = 0.0
	_on_scene_deployed = false
	_hydrant_cache_valid = false


func clear_active_call() -> void:
	active_call = {}
	_parked_on_scene_t = 0.0
	_on_scene_deployed = false
	_hydrant_cache_valid = false
	for m in members:
		m.scene_task = ""
		if m.is_player_role:
			continue
		if not _is_en_route():
			m.state = CrewState.STATION_IDLE
			m.cur_speed = 0.0
			m.target_pos = m.home_pos
			m.cur_yaw = m.home_yaw
			m.body.collision_layer = CREW_LAYER
			_set_member_pose_transform(m, m.home_pos, m.home_yaw)


func set_c4_station_pos(pos: Vector3) -> void:
	## Optional override to align Chief C4 beside a dynamically placed Battalion 4 rig.
	_c4_station_xz = Vector2(pos.x, pos.z)
	var chief := get_member("chief_c4")
	if chief != null:
		chief.home_pos = Vector3(pos.x, _ground_y(pos.x, pos.z), pos.z)
		if chief.state == CrewState.STATION_IDLE:
			_set_member_pose_transform(chief, chief.home_pos, chief.home_yaw)


func get_member(role: String) -> CrewMember:
	return members_by_role.get(role.strip_edges().to_lower(), null) as CrewMember


func get_active_engine9_crew() -> Array[CrewMember]:
	var out: Array[CrewMember] = []
	for m in members:
		if m.is_engine9_crew and not m.is_player_role:
			out.append(m)
	return out


# --- Visual Construction ----------------------------------------------------------------------------------------

func _load_base_model() -> void:
	for path: String in MODEL_CANDIDATES:
		if ResourceLoader.exists(path):
			var sc := load(path) as PackedScene
			if sc != null:
				_model_scene = sc
				_model_path = path
				_model_is_hero = ("hero_firefighter" in path)
				return
	_model_scene = null
	_model_path = ""
	_model_is_hero = false


func _spawn_all_crewmates() -> void:
	var roster := [
		["driver",   "Eng. Marcus Cole",     "Driver / Engineer", HELMET_YELLOW, "YELLOW", "9",  true,  2.4],
		["officer",  "Capt. Sarah Lindholm", "Company Officer",   HELMET_RED,    "RED",    "9",  true,  2.5],
		["nozzle",   "FF Elena Reyes",       "Nozzle FF",         HELMET_YELLOW, "YELLOW", "9",  true,  3.1],
		["hydrant",  "FF Devon Brooks",      "Hydrant FF",        HELMET_YELLOW, "YELLOW", "9",  true,  3.6],
		["chief_c4", "Chief Ray Vance",      "Battalion Chief C4",HELMET_WHITE,  "WHITE",  "C4", false, 2.5],
	]
	for i in range(roster.size()):
		var r: Array = roster[i]
		var m := CrewMember.new()
		m.role = str(r[0])
		m.crew_name = str(r[1])
		m.short_title = str(r[2])
		m.helmet_color = r[3] as Color
		m.helmet_color_name = str(r[4])
		m.shield_number = str(r[5])
		m.is_engine9_crew = bool(r[6])
		m.move_speed = float(r[7])
		m.mood = float(i) * 1.73 + 0.4
		if SEAT_LOCAL.has(m.role):
			m.seat_local = SEAT_LOCAL[m.role]
			m.dismount_local = DISMOUNT_LOCAL[m.role]

		var spot: Array = STATION_IDLE_SPOTS[m.role]
		var xz: Vector2 = spot[0]
		if m.role == "chief_c4":
			xz = _c4_station_xz
		m.home_pos = Vector3(xz.x, _ground_y(xz.x, xz.y), xz.y)
		m.home_yaw = deg_to_rad(float(spot[1]))
		m.target_pos = m.home_pos
		m.work_yaw = m.home_yaw
		m.cur_yaw = m.home_yaw

		_build_crewmate_node(m)
		_set_member_pose_transform(m, m.home_pos, m.home_yaw)
		members.append(m)
		members_by_role[m.role] = m


func _build_crewmate_node(m: CrewMember) -> void:
	var body := AnimatableBody3D.new()
	body.name = "PFR_Crew_%s" % m.role
	body.sync_to_physics = false
	body.collision_layer = CREW_LAYER
	body.collision_mask = 0
	var cyl := CylinderShape3D.new()
	cyl.radius = 0.30
	cyl.height = 1.78
	var cs := CollisionShape3D.new()
	cs.shape = cyl
	cs.position.y = 0.89
	body.add_child(cs)
	add_child(body)
	m.body = body

	var vis_root := Node3D.new()
	vis_root.name = "VisualRoot"
	body.add_child(vis_root)
	m.vis_root = vis_root

	var inst: Node3D = null
	if _model_scene != null:
		inst = _model_scene.instantiate() as Node3D
	if inst == null:
		inst = _build_procedural_firefighter(m)
		m.is_hero_rig = true
	else:
		m.is_hero_rig = _model_is_hero
	vis_root.add_child(inst)
	m.model_root = inst

	_bind_joints(m, inst)
	_apply_pfr_uniform_and_helmet(m, inst)
	_ground_model_min_y(inst)
	_configure_visual_layers(vis_root)
	_build_crew_speech_bubble(m)


func _bind_joints(m: CrewMember, root: Node3D) -> void:
	if m.is_hero_rig:
		m.pelvis = root.find_child("Pelvis", true, false) as Node3D
		m.spine = root.find_child("Spine", true, false) as Node3D
		m.chest = root.find_child("Chest", true, false) as Node3D
		m.head = root.find_child("Head", true, false) as Node3D
		m.helmet = root.find_child("Helmet", true, false) as Node3D
		m.scba = root.find_child("SCBA_Pack", true, false) as Node3D
		m.hip_l = root.find_child("HipL", true, false) as Node3D
		m.hip_r = root.find_child("HipR", true, false) as Node3D
		m.knee_l = root.find_child("KneeL", true, false) as Node3D
		m.knee_r = root.find_child("KneeR", true, false) as Node3D
		m.shoulder_l = root.find_child("ShoulderL", true, false) as Node3D
		m.shoulder_r = root.find_child("ShoulderR", true, false) as Node3D
		m.elbow_l = root.find_child("ElbowL", true, false) as Node3D
		m.elbow_r = root.find_child("ElbowR", true, false) as Node3D
		if m.pelvis != null:
			m.pelvis_rest_y = m.pelvis.position.y
	else:
		# anim_pedestrian_casual.glb fallback joint names
		m.chest = root.find_child("Body", true, false) as Node3D
		m.head = root.find_child("Head", true, false) as Node3D
		m.hip_l = root.find_child("Leg_L", true, false) as Node3D
		m.hip_r = root.find_child("Leg_R", true, false) as Node3D
		m.knee_l = root.find_child("Shin_L", true, false) as Node3D
		m.knee_r = root.find_child("Shin_R", true, false) as Node3D
		m.shoulder_l = root.find_child("Arm_L", true, false) as Node3D
		m.shoulder_r = root.find_child("Arm_R", true, false) as Node3D
		m.elbow_l = root.find_child("Forearm_L", true, false) as Node3D
		m.elbow_r = root.find_child("Forearm_R", true, false) as Node3D


func _apply_pfr_uniform_and_helmet(m: CrewMember, root: Node3D) -> void:
	## Applies authentic Cairns helmet color (Yellow/Red/White), tan/gold PBI turnout coat,
	## reflective lime/silver NFPA triple trim, and front shield number ("9" or "C4").
	var helmet_mat := StandardMaterial3D.new()
	helmet_mat.resource_name = "CairnsHelmet_%s" % m.helmet_color_name
	helmet_mat.albedo_color = m.helmet_color
	helmet_mat.roughness = 0.28
	helmet_mat.metallic = 0.06
	helmet_mat.clearcoat_enabled = true
	helmet_mat.clearcoat = 0.85
	helmet_mat.clearcoat_roughness = 0.14

	var turnout_mat := StandardMaterial3D.new()
	turnout_mat.albedo_color = Color(0.71, 0.57, 0.34)
	turnout_mat.roughness = 0.86

	var chief_shield_mat := StandardMaterial3D.new()
	chief_shield_mat.albedo_color = Color(0.95, 0.94, 0.90)
	chief_shield_mat.roughness = 0.35

	var found_helmet_surface := false
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(root, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		for s in range(mi.mesh.get_surface_count()):
			var base := mi.mesh.surface_get_material(s) as StandardMaterial3D
			var nm := base.resource_name.to_lower() if base != null else ""
			if "helmet" in nm and not ("shield" in nm):
				var hm := helmet_mat.duplicate() as StandardMaterial3D
				if base != null and base.normal_enabled and base.normal_texture != null:
					hm.normal_enabled = true
					hm.normal_texture = base.normal_texture
					hm.normal_scale = base.normal_scale
				mi.set_surface_override_material(s, hm)
				found_helmet_surface = true
			elif "shield" in nm and m.shield_number == "C4":
				mi.set_surface_override_material(s, chief_shield_mat)
			elif not m.is_hero_rig:
				if nm == "jacket" or nm == "pants":
					mi.set_surface_override_material(s, turnout_mat)
				elif nm == "shoes":
					var boot := StandardMaterial3D.new()
					boot.albedo_color = Color(0.06, 0.06, 0.07)
					boot.roughness = 0.55
					mi.set_surface_override_material(s, boot)

	# Hide SCBA airpack on Battalion Chief C4 for authentic Incident Commander silhouette
	if m.role == "chief_c4" and m.scba != null:
		m.scba.visible = false

	# Fallback pedestrian GLB: remove casual beanie/backpack and attach procedural Cairns helmet + NFPA trim!
	if not m.is_hero_rig:
		for drop_nm: String in ["Beanie", "Backpack"]:
			var extra := root.find_child(drop_nm, true, false)
			if extra != null:
				extra.visible = false
		if m.head != null and not found_helmet_surface:
			m.helmet = _attach_procedural_cairns_helmet(m.head, helmet_mat)
		if m.chest != null:
			_attach_reflective_trim(m.chest)

	# Crisp front shield number ("C4" for Chief Vance, or "9" on fallback helmets without baked texture)
	if m.helmet != null and (m.shield_number == "C4" or not m.is_hero_rig):
		var shield_lbl := Label3D.new()
		shield_lbl.name = "HelmetShield_%s" % m.shield_number
		shield_lbl.text = m.shield_number
		shield_lbl.font_size = 44
		shield_lbl.pixel_size = 0.00125
		shield_lbl.modulate = Color(0.86, 0.68, 0.14) if m.shield_number == "C4" else Color(0.96, 0.84, 0.22)
		shield_lbl.outline_modulate = Color(0.08, 0.06, 0.04)
		shield_lbl.outline_size = 8
		shield_lbl.double_sided = false
		shield_lbl.position = Vector3(0.0, 0.065 if m.is_hero_rig else 0.095, -0.158 if m.is_hero_rig else -0.135)
		shield_lbl.rotation.y = PI
		shield_lbl.visibility_range_end = 40.0
		m.helmet.add_child(shield_lbl)


func _attach_procedural_cairns_helmet(parent_head: Node3D, helmet_mat: StandardMaterial3D) -> Node3D:
	var h_root := Node3D.new()
	h_root.name = "Helmet"
	h_root.position = Vector3(0.0, 0.14, 0.0)
	parent_head.add_child(h_root)

	var dome := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 0.125
	sph.height = 0.19
	dome.mesh = sph
	dome.position = Vector3(0.0, 0.05, 0.0)
	dome.material_override = helmet_mat
	h_root.add_child(dome)

	var brim := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.145
	cyl.bottom_radius = 0.165
	cyl.height = 0.025
	brim.mesh = cyl
	brim.position = Vector3(0.0, -0.01, 0.03)
	brim.scale = Vector3(0.92, 1.0, 1.24)
	brim.material_override = helmet_mat
	h_root.add_child(brim)
	return h_root


func _attach_reflective_trim(parent_chest: Node3D) -> void:
	var lime := StandardMaterial3D.new()
	lime.albedo_color = Color(0.76, 0.92, 0.12)
	lime.roughness = 0.35
	lime.emission_enabled = true
	lime.emission = Color(0.32, 0.40, 0.04)
	lime.emission_energy_multiplier = 0.35
	for ty: float in [0.92, 1.16]:
		var band := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(0.41, 0.05, 0.25)
		band.mesh = bm
		band.position = Vector3(0.0, ty, 0.0)
		band.material_override = lime
		parent_chest.add_child(band)


func _build_procedural_firefighter(m: CrewMember) -> Node3D:
	## Minimal clean fallback mannequin if all GLB files are missing.
	var root := Node3D.new()
	root.name = "FallbackFirefighter"
	var coat := StandardMaterial3D.new()
	coat.albedo_color = Color(0.71, 0.57, 0.34)
	coat.roughness = 0.86
	var hmat := StandardMaterial3D.new()
	hmat.resource_name = "FF_Helmet_Leather"
	hmat.albedo_color = m.helmet_color
	hmat.roughness = 0.28

	var pelvis := Node3D.new(); pelvis.name = "Pelvis"; pelvis.position = Vector3(0, 0.94, 0); root.add_child(pelvis)
	var spine := Node3D.new(); spine.name = "Spine"; spine.position = Vector3(0, 0.14, 0); pelvis.add_child(spine)
	var chest := Node3D.new(); chest.name = "Chest"; chest.position = Vector3(0, 0.18, 0); spine.add_child(chest)
	var torso_mi := MeshInstance3D.new()
	var t_box := BoxMesh.new(); t_box.size = Vector3(0.40, 0.52, 0.24)
	torso_mi.mesh = t_box; torso_mi.material_override = coat; torso_mi.position = Vector3(0, 0.12, 0)
	chest.add_child(torso_mi)
	var head := Node3D.new(); head.name = "Head"; head.position = Vector3(0, 0.34, 0); chest.add_child(head)
	_attach_procedural_cairns_helmet(head, hmat)
	for side: Array in [["L", -1.0], ["R", 1.0]]:
		var sx: float = side[1]
		var hip := Node3D.new(); hip.name = "Hip" + side[0]; hip.position = Vector3(sx * 0.11, 0.0, 0); pelvis.add_child(hip)
		var knee := Node3D.new(); knee.name = "Knee" + side[0]; knee.position = Vector3(0, -0.45, 0); hip.add_child(knee)
		for seg: Array in [[hip, 0.45], [knee, 0.49]]:
			var mi := MeshInstance3D.new()
			var cap := CapsuleMesh.new(); cap.radius = 0.075; cap.height = float(seg[1])
			mi.mesh = cap; mi.material_override = coat; mi.position = Vector3(0, -float(seg[1]) * 0.5, 0)
			(seg[0] as Node3D).add_child(mi)
		var sh := Node3D.new(); sh.name = "Shoulder" + side[0]; sh.position = Vector3(sx * 0.24, 0.20, 0); chest.add_child(sh)
		var el := Node3D.new(); el.name = "Elbow" + side[0]; el.position = Vector3(0, -0.28, 0); sh.add_child(el)
		for seg: Array in [[sh, 0.28], [el, 0.28]]:
			var mi := MeshInstance3D.new()
			var cap := CapsuleMesh.new(); cap.radius = 0.055; cap.height = float(seg[1])
			mi.mesh = cap; mi.material_override = coat; mi.position = Vector3(0, -float(seg[1]) * 0.5, 0)
			(seg[0] as Node3D).add_child(mi)
	return root


func _ground_model_min_y(root: Node3D) -> void:
	## Guarantees min_y == 0.0 so boots rest flush on concrete/terrain.
	var min_y := INF
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(root, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		var xf := Transform3D.IDENTITY
		var cur: Node = mi
		while cur != null and cur != root and cur is Node3D:
			xf = (cur as Node3D).transform * xf
			cur = cur.get_parent()
		var ab := xf * mi.mesh.get_aabb()
		min_y = minf(min_y, ab.position.y)
	if min_y < INF and absf(min_y) > 0.005:
		root.position.y -= min_y


func _collect_meshes(n: Node, out: Array[MeshInstance3D]) -> void:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		out.append(n as MeshInstance3D)
	for c in n.get_children():
		_collect_meshes(c, out)


func _configure_visual_layers(root: Node) -> void:
	if root is GeometryInstance3D:
		var gi := root as GeometryInstance3D
		gi.layers = VISUAL_LAYER
		gi.visibility_range_end = CULL_DIST
		gi.visibility_range_end_margin = CULL_MARGIN
		# ~64 surfaces per crewmate: shadow passes alone cost ~800 draw calls at Station 9
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in root.get_children():
		_configure_visual_layers(c)


func _build_crew_speech_bubble(m: CrewMember) -> void:
	var lbl := Label3D.new()
	lbl.name = "CrewSpeechBubble_%s" % m.role
	lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	lbl.font_size = 28
	lbl.pixel_size = 0.0046
	lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lbl.width = 600.0
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	lbl.modulate = Color(1.0, 0.96, 0.84, 1.0)
	lbl.outline_modulate = Color(0.06, 0.06, 0.09, 0.96)
	lbl.outline_size = 12
	lbl.layers = VISUAL_LAYER
	lbl.visibility_range_end = 56.0
	lbl.position = Vector3(0.0, 2.12, 0.0)
	lbl.visible = false
	m.body.add_child(lbl)
	m.bubble_label = lbl


# --- Grounding & Engine 9 Queries -------------------------------------------------------------------------------

func _ground_y(x: float, z: float) -> float:
	var z0 := world_data.st9_z0 if world_data != null else 48.60
	# Station 9 Bay 1/2 interior floor slab
	if x >= -17.3 and x <= 2.9 and z >= -13.6 and z <= -1.1:
		return z0 + 0.16
	# Station 9 South Living Wing interior floor slab
	if x >= -25.1 and x <= 2.9 and z >= -0.9 and z <= 8.1:
		return z0 + 0.16
	if world_data != null:
		return world_data.sample_height(x, z)
	return z0 + 0.08


func _e9_world_pos() -> Vector3:
	if engine9_ref == null or not is_instance_valid(engine9_ref):
		return Vector3(-22.2, _ground_y(-22.2, -4.55), -4.55)
	return engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position


func _e9_world_xf() -> Transform3D:
	if engine9_ref == null or not is_instance_valid(engine9_ref):
		return Transform3D(Basis(Vector3.UP, PI * 0.5), _e9_world_pos())
	var vp := engine9_ref.get("visual_pivot") as Node3D
	if vp != null and is_instance_valid(vp) and vp.is_inside_tree():
		return vp.global_transform
	return engine9_ref.global_transform if engine9_ref.is_inside_tree() else engine9_ref.transform


func _is_e9_driven() -> bool:
	if engine9_ref == null or not is_instance_valid(engine9_ref):
		return false
	return bool(engine9_ref.get("is_driven"))


func _e9_speed() -> float:
	if engine9_ref == null or not is_instance_valid(engine9_ref):
		return 0.0
	return float(engine9_ref.get("speed_mps"))


func _is_en_route() -> bool:
	return _is_e9_driven() or absf(_e9_speed()) > BOARD_SPEED_THRESHOLD


func _has_active_call() -> bool:
	return not active_call.is_empty() and active_call.has("x") and active_call.has("z")


func _call_pos() -> Vector3:
	var cx := float(active_call.get("x", 0.0))
	var cz := float(active_call.get("z", 0.0))
	var cy := float(active_call.get("y", _ground_y(cx, cz)))
	return Vector3(cx, cy, cz)


func _call_needs_chief_c4(call: Dictionary) -> bool:
	if call.is_empty():
		return false
	var agencies: Variant = call.get("agencies", [])
	if agencies is Array and not (agencies as Array).is_empty():
		for ag in (agencies as Array):
			var s := str(ag).to_upper()
			if "C4" in s or "B4" in s or "BATTALION" in s or "CHIEF" in s:
				return true
		return false
	var ctype := str(call.get("type", call.get("call_type", ""))).to_lower()
	if ctype in ["structure_fire", "commercial_fire", "gas_leak", "car_into_building"]:
		return true
	if ctype != "":
		return false
	var blob := (str(call.get("category", "")) + " " + str(call.get("name", ""))).to_lower()
	for kw: String in ["structure", "commercial", "gas", "hazmat", "alarm", "rescue"]:
		if kw in blob:
			return true
	return false


# --- Frame Update & Fireground State Machine --------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	step_crew(delta)


func step_crew(delta: float) -> void:
	if not _is_setup or members.is_empty():
		return
	var dt := clampf(delta, 0.001, 0.1)
	_time += dt

	var e9_pos := _e9_world_pos()
	var e9_spd := absf(_e9_speed())
	var driven := _is_e9_driven()
	var has_call := _has_active_call()
	var dist_to_call := Vector2(e9_pos.x - float(active_call.get("x", 0.0)), e9_pos.z - float(active_call.get("z", 0.0))).length() if has_call else INF

	var on_scene_ready := false
	if has_call and dist_to_call <= ON_SCENE_RADIUS and e9_spd <= BOARD_SPEED_THRESHOLD:
		if not driven:
			on_scene_ready = true
			_parked_on_scene_t = 2.0
		elif e9_spd < 0.35:
			_parked_on_scene_t += dt
			if _parked_on_scene_t >= 1.4:
				on_scene_ready = true
		else:
			_parked_on_scene_t = 0.0
	else:
		_parked_on_scene_t = 0.0

	var should_board := (driven or e9_spd > BOARD_SPEED_THRESHOLD) and not on_scene_ready
	if should_board:
		_on_scene_deployed = false
	elif on_scene_ready:
		_on_scene_deployed = true

	var cam := get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
	var cam_pos := cam.global_position if cam != null else Vector3.INF

	for m in members:
		_update_bubble_timer(m, dt)
		if m.is_player_role:
			m.body.visible = false
			m.body.collision_layer = 0
			continue

		if m.is_engine9_crew:
			_step_engine9_crewmate(m, dt, should_board, on_scene_ready, cam_pos)
		else:
			_step_chief_c4(m, dt, on_scene_ready)

		_animate_member(m, dt)


func _step_engine9_crewmate(m: CrewMember, dt: float, should_board: bool, on_scene_ready: bool, cam_pos: Vector3) -> void:
	if should_board:
		m.state = CrewState.SEATED
		m.cur_speed = 0.0
		m.talk_timer = 0.0
		m.body.visible = true
		m.body.collision_layer = 0
		_snap_to_cab_seat(m)
		# Prevent any mesh clipping into the 1P driver/seat camera when seated inside the cab!
		if cam_pos.is_finite():
			var head_p := (m.body.global_position if m.body.is_inside_tree() else m.body.position) + Vector3(0.0, 0.68, 0.0)
			m.vis_root.visible = head_p.distance_to(cam_pos) >= CAB_HIDE_CAM_DIST
		else:
			m.vis_root.visible = true
		return

	m.body.visible = true
	m.vis_root.visible = true
	m.body.collision_layer = CREW_LAYER

	if m.state == CrewState.TALKING:
		m.talk_timer -= dt
		m.cur_speed = move_toward(m.cur_speed, 0.0, 6.0 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.talk_yaw, 5.5 * dt)
		var p_now := m.body.position
		_set_member_pose_transform(m, p_now, m.cur_yaw)
		if m.talk_timer <= 0.0:
			m.state = m.prev_state
		return

	if on_scene_ready:
		var was_seated := (m.state == CrewState.SEATED or m.state == CrewState.STATION_IDLE)
		if was_seated or m.scene_task == "":
			_assign_scene_task_for_member(m, was_seated)
		# Keep driver's pump panel target synchronized with Engine 9's transform
		if m.role == "driver":
			var pump_w := _e9_world_xf() * PUMP_PANEL_LOCAL
			m.target_pos = Vector3(pump_w.x, _ground_y(pump_w.x, pump_w.z), pump_w.z)
			var panel_inward := (_e9_world_xf().basis.x).normalized()
			m.work_yaw = atan2(-panel_inward.x, -panel_inward.z)
		_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
		return

	# Parked without an active nearby call: Station 9 idle spots if near Station 9, else beside Engine 9
	var e9_pos := _e9_world_pos()
	var near_station := Vector2(e9_pos.x + 18.0, e9_pos.z + 4.0).length() < 42.0
	if near_station:
		if m.state == CrewState.SEATED:
			var dm := _e9_world_xf() * m.dismount_local
			_set_member_pose_transform(m, Vector3(dm.x, _ground_y(dm.x, dm.z), dm.z), m.home_yaw)
		m.scene_task = ""
		m.target_pos = m.home_pos
		m.work_yaw = m.home_yaw
		_move_toward_target(m, dt, CrewState.STATION_IDLE)
	else:
		# Standby outside Engine 9 when parked mid-city without an active call
		var dm := _e9_world_xf() * m.dismount_local
		var standby := Vector3(dm.x, _ground_y(dm.x, dm.z), dm.z)
		if m.state == CrewState.SEATED:
			_set_member_pose_transform(m, standby, m.cur_yaw)
		m.target_pos = standby
		m.work_yaw = atan2(-_e9_world_xf().basis.z.x, -_e9_world_xf().basis.z.z)
		_move_toward_target(m, dt, CrewState.STATION_IDLE)


func _step_chief_c4(m: CrewMember, dt: float, on_scene_ready: bool) -> void:
	m.body.visible = true
	m.vis_root.visible = true
	m.body.collision_layer = CREW_LAYER

	if m.state == CrewState.TALKING:
		m.talk_timer -= dt
		m.cur_speed = move_toward(m.cur_speed, 0.0, 6.0 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.talk_yaw, 5.5 * dt)
		_set_member_pose_transform(m, m.body.position, m.cur_yaw)
		if m.talk_timer <= 0.0:
			m.state = m.prev_state
		return

	if on_scene_ready and _call_needs_chief_c4(active_call):
		if m.scene_task != "command_post":
			_assign_chief_command_post(m)
		_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
	else:
		m.scene_task = ""
		m.target_pos = m.home_pos
		m.work_yaw = m.home_yaw
		if m.body.position.distance_to(m.home_pos) > 70.0:
			_set_member_pose_transform(m, m.home_pos, m.home_yaw)
			m.state = CrewState.STATION_IDLE
			m.cur_speed = 0.0
		else:
			_move_toward_target(m, dt, CrewState.STATION_IDLE)


func _snap_to_cab_seat(m: CrewMember) -> void:
	var xf := _e9_world_xf()
	var seat_world := xf * m.seat_local
	m.body.global_transform = Transform3D(xf.basis.orthonormalized(), seat_world)
	m.cur_yaw = m.body.rotation.y


func _assign_scene_task_for_member(m: CrewMember, dismount_from_cab: bool) -> void:
	var e9_xf := _e9_world_xf()
	var e9_pos := e9_xf.origin
	if dismount_from_cab:
		var dm := e9_xf * m.dismount_local
		var dm_g := Vector3(dm.x, _ground_y(dm.x, dm.z), dm.z)
		_set_member_pose_transform(m, dm_g, m.cur_yaw)

	var cpos := _call_pos()
	var to_rig := Vector2(e9_pos.x - cpos.x, e9_pos.z - cpos.z)
	var approach := to_rig.normalized() if to_rig.length_squared() > 1.0 else Vector2(0.0, 1.0)
	var right_v := Vector2(-approach.y, approach.x)

	match m.role:
		"officer":
			# Walks toward incident front to perform size-up with radio hand raised!
			var p2 := Vector2(cpos.x, cpos.z) + approach * 10.5 + right_v * 2.4
			m.target_pos = Vector3(p2.x, _ground_y(p2.x, p2.y), p2.y)
			var look := Vector2(cpos.x - p2.x, cpos.z - p2.y)
			m.work_yaw = atan2(-look.x, -look.y)
			m.scene_task = "size_up"
			m.state = CrewState.ON_SCENE_MOVE
		"nozzle":
			# Advances toward front entry point of the incident!
			var p2 := Vector2(cpos.x, cpos.z) + approach * 7.5 - right_v * 1.8
			m.target_pos = Vector3(p2.x, _ground_y(p2.x, p2.y), p2.y)
			var look := Vector2(cpos.x - p2.x, cpos.z - p2.y)
			m.work_yaw = atan2(-look.x, -look.y)
			m.scene_task = "front_entry"
			m.state = CrewState.ON_SCENE_MOVE
		"hydrant":
			# Jogs directly to world_data.find_nearest_hydrant(e9.x, e9.z) and stands ready at the plug!
			var hpos := Vector3(e9_pos.x + 12.0, e9_pos.y, e9_pos.z + 6.0)
			if world_data != null:
				var hinfo := world_data.find_nearest_hydrant(e9_pos.x, e9_pos.z)
				if hinfo.has("pos"):
					hpos = hinfo["pos"] as Vector3
			_hydrant_cache_pos = hpos
			_hydrant_cache_valid = true
			var from_h := Vector2(e9_pos.x - hpos.x, e9_pos.z - hpos.z)
			var h_off := from_h.normalized() * 1.25 if from_h.length_squared() > 0.25 else Vector2(1.25, 0.0)
			var p2 := Vector2(hpos.x, hpos.z) + h_off
			m.target_pos = Vector3(p2.x, _ground_y(p2.x, p2.y), p2.y)
			var look := Vector2(hpos.x - p2.x, hpos.z - p2.y)
			m.work_yaw = atan2(-look.x, -look.y)
			m.scene_task = "hydrant_supply"
			m.state = CrewState.ON_SCENE_MOVE
		"driver":
			# Walks to Engine 9's driver-side exterior pump panel (-1.55, 0, -0.5) local!
			var pump_w := e9_xf * PUMP_PANEL_LOCAL
			m.target_pos = Vector3(pump_w.x, _ground_y(pump_w.x, pump_w.z), pump_w.z)
			var panel_inward := e9_xf.basis.x.normalized()
			m.work_yaw = atan2(-panel_inward.x, -panel_inward.z)
			m.scene_task = "pump_panel"
			m.state = CrewState.ON_SCENE_MOVE


func _assign_chief_command_post(m: CrewMember) -> void:
	var cpos := _call_pos()
	# ~20 m upwind of incident (authentic Portland SW/NW prevailing breeze or clean upwind offset)
	var upwind := Vector2(-0.74, -0.67).normalized()
	var cp2 := Vector2(cpos.x, cpos.z) + upwind * 20.0
	var cp := Vector3(cp2.x, _ground_y(cp2.x, cp2.y), cp2.y)
	m.target_pos = cp
	var look := Vector2(cpos.x - cp.x, cpos.z - cp.z)
	m.work_yaw = atan2(-look.x, -look.y)
	m.scene_task = "command_post"
	# Arrive cleanly from 32 m out if Chief C4 was stationed back at Station 9 across town
	if Vector2(m.body.position.x - cp.x, m.body.position.z - cp.z).length() > 65.0:
		var arrive2 := cp2 + upwind * 12.0
		var arrive_p := Vector3(arrive2.x, _ground_y(arrive2.x, arrive2.y), arrive2.y)
		_set_member_pose_transform(m, arrive_p, m.work_yaw)
	m.state = CrewState.ON_SCENE_MOVE


func _move_toward_target(m: CrewMember, dt: float, arrived_state: CrewState) -> void:
	var cur := m.body.position
	var delta_xz := Vector2(m.target_pos.x - cur.x, m.target_pos.z - cur.z)
	var dist := delta_xz.length()
	if dist <= 0.35:
		m.cur_speed = move_toward(m.cur_speed, 0.0, 8.0 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 5.0 * dt)
		m.state = arrived_state
		var snapped := Vector3(m.target_pos.x, _ground_y(m.target_pos.x, m.target_pos.z), m.target_pos.z)
		_set_member_pose_transform(m, snapped, m.cur_yaw)
		return

	if arrived_state == CrewState.ON_SCENE_WORK:
		m.state = CrewState.ON_SCENE_MOVE
	var dir := delta_xz / dist
	var want_yaw := atan2(-dir.x, -dir.y)
	m.cur_yaw = rotate_toward(m.cur_yaw, want_yaw, 6.5 * dt)
	var desired_spd := m.move_speed * clampf(dist / 1.5, 0.35, 1.0)
	m.cur_speed = move_toward(m.cur_speed, desired_spd, 6.0 * dt)
	var step := minf(m.cur_speed * dt, dist)
	var nx := cur.x + dir.x * step
	var nz := cur.z + dir.y * step
	var ny := _ground_y(nx, nz)
	m.phase = fposmod(m.phase + step * PI / 0.88, TAU * 64.0)
	_set_member_pose_transform(m, Vector3(nx, ny, nz), m.cur_yaw)


func _set_member_pose_transform(m: CrewMember, pos: Vector3, yaw: float) -> void:
	m.body.transform = Transform3D(Basis(Vector3.UP, yaw), pos)


# --- Procedural Animation (Idle Breathing, Stride, Seated Cab, Fireground Gestures) -----------------------------

func _animate_member(m: CrewMember, _dt: float) -> void:
	var t := _time + m.mood
	var breathe := sin(t * 2.1)

	if m.state == CrewState.SEATED:
		# Seated cab posture: rest pelvis directly on the seat cushion (seat_local.y = 1.38 -> eye ~2.06 m,
		# helmet top ~2.34 m cleanly inside the 2.53 m Pierce cab roof!), thighs forward, knees bent 90 deg.
		if m.pelvis != null:
			m.pelvis.position.y = m.pelvis_rest_y
			m.pelvis.rotation = Vector3(-0.06, 0.0, 0.0)
			m.vis_root.position.y = -(m.pelvis_rest_y - 0.04)
		else:
			m.vis_root.position.y = -0.84
		if m.chest != null:
			m.chest.rotation = Vector3(0.05 + breathe * 0.012, 0.0, 0.0)
		if m.hip_l != null: m.hip_l.rotation = Vector3(1.42, 0.0, -0.05)
		if m.hip_r != null: m.hip_r.rotation = Vector3(1.42, 0.0,  0.05)
		if m.knee_l != null: m.knee_l.rotation = Vector3(-1.42, 0.0, 0.0)
		if m.knee_r != null: m.knee_r.rotation = Vector3(-1.42, 0.0, 0.0)
		if m.role == "driver":
			# Hands on Pierce Enforcer steering wheel
			if m.shoulder_l != null: m.shoulder_l.rotation = Vector3(0.95, 0.0, -0.14)
			if m.shoulder_r != null: m.shoulder_r.rotation = Vector3(0.95, 0.0,  0.14)
			if m.elbow_l != null: m.elbow_l.rotation = Vector3(0.55, 0.0, 0.0)
			if m.elbow_r != null: m.elbow_r.rotation = Vector3(0.55, 0.0, 0.0)
		else:
			# Crew seated hands relaxed on knees / gear
			if m.shoulder_l != null: m.shoulder_l.rotation = Vector3(0.45, 0.0, -0.08)
			if m.shoulder_r != null: m.shoulder_r.rotation = Vector3(0.45, 0.0,  0.08)
			if m.elbow_l != null: m.elbow_l.rotation = Vector3(0.85, 0.0, 0.0)
			if m.elbow_r != null: m.elbow_r.rotation = Vector3(0.85, 0.0, 0.0)
		if m.head != null:
			m.head.rotation = Vector3(0.02, sin(t * 0.65) * 0.14, 0.0)
		return

	# Standing / Walking / Fireground work posture
	m.vis_root.position.y = 0.0
	var gait := clampf(m.cur_speed / maxf(m.move_speed, 0.5), 0.0, 1.0)
	var jog := m.cur_speed > 2.6
	var sl := sin(m.phase)
	var cl := cos(m.phase)
	var leg_amp := (0.68 if jog else 0.48) * gait
	var knee_amp := (1.15 if jog else 0.72) * gait

	if m.pelvis != null:
		var bob := absf(sl) * (0.032 if jog else 0.018) * gait
		m.pelvis.position.y = m.pelvis_rest_y + bob
		m.pelvis.rotation = Vector3(-0.06 * gait if jog else 0.0, sl * 0.05 * gait, cl * 0.015 * gait)
	if m.chest != null:
		m.chest.rotation = Vector3(breathe * 0.016, -sl * 0.04 * gait, 0.0)

	if m.hip_l != null: m.hip_l.rotation = Vector3(sl * leg_amp, 0.0, 0.0)
	if m.hip_r != null: m.hip_r.rotation = Vector3(-sl * leg_amp, 0.0, 0.0)
	if m.knee_l != null: m.knee_l.rotation = Vector3(-(0.04 * gait + knee_amp * pow(maxf(cl, 0.0), 1.4)), 0.0, 0.0)
	if m.knee_r != null: m.knee_r.rotation = Vector3(-(0.04 * gait + knee_amp * pow(maxf(-cl, 0.0), 1.4)), 0.0, 0.0)

	var arm_l := -sl * (0.58 if jog else 0.36) * gait + breathe * 0.015
	var arm_r := sl * (0.58 if jog else 0.36) * gait - breathe * 0.015
	var el_l := lerpf(0.16, 1.25 if jog else 0.35, gait)
	var el_r := lerpf(0.16, 1.25 if jog else 0.35, gait)
	var arm_lz := -0.06
	var arm_rz := 0.06
	var head_p := breathe * 0.02
	var head_y := sin(t * 0.55) * 0.24 * (1.0 - gait * 0.6)

	# Role-specific fireground & dialogue gestures
	if m.state == CrewState.TALKING:
		head_p = sin(t * 5.2) * 0.11
		head_y = sin(t * 1.9) * 0.08
		arm_r = 0.85 + sin(t * 4.0) * 0.14
		el_r = 1.05 + sin(t * 4.0) * 0.12
		arm_rz = 0.18
	elif m.state == CrewState.ON_SCENE_WORK:
		match m.role:
			"officer":
				# Radio lapel mic raised for 360 / Alpha-side size-up!
				arm_r = 1.08
				el_r = 1.65
				arm_rz = -0.18
				head_y = sin(t * 0.9) * 0.42
			"chief_c4":
				# Command post radio & tactical board monitoring
				arm_r = 1.02
				el_r = 1.55
				arm_rz = -0.15
				arm_l = 0.58
				el_l = 1.15
				head_y = sin(t * 0.75) * 0.35
			"driver":
				# Operating Engine 9 exterior stainless pump panel valves & throttle
				arm_l = 0.82 + sin(t * 2.2) * 0.08
				arm_r = 0.92 + cos(t * 2.8) * 0.10
				el_l = 0.75
				el_r = 0.88
				head_p = -0.08
				head_y = sin(t * 1.2) * 0.22
			"nozzle":
				# Ready attack stance facing incident front entry
				arm_l = 0.72
				arm_r = 0.68
				el_l = 0.95
				el_r = 0.88
				head_y = sin(t * 0.8) * 0.16
			"hydrant":
				# Working hydrant wrench / 5-inch LDH supply connection
				arm_l = 0.65 + sin(t * 3.1) * 0.12
				arm_r = 0.65 - sin(t * 3.1) * 0.12
				el_l = 0.85
				el_r = 0.85
				head_p = -0.22

	if m.shoulder_l != null: m.shoulder_l.rotation = Vector3(arm_l, 0.0, arm_lz)
	if m.shoulder_r != null: m.shoulder_r.rotation = Vector3(arm_r, 0.0, arm_rz)
	if m.elbow_l != null: m.elbow_l.rotation = Vector3(el_l, 0.0, 0.0)
	if m.elbow_r != null: m.elbow_r.rotation = Vector3(el_r, 0.0, 0.0)
	if m.head != null: m.head.rotation = Vector3(head_p, head_y, 0.0)


func _update_bubble_timer(m: CrewMember, dt: float) -> void:
	if m.bubble_label == null or m.bubble_timer <= 0.0:
		return
	m.bubble_timer -= dt
	if m.bubble_timer <= 0.0 or m.is_player_role:
		m.bubble_timer = 0.0
		m.bubble_label.visible = false
		return
	var alpha := clampf(m.bubble_timer / BUBBLE_FADE_TIME, 0.0, 1.0)
	m.bubble_label.modulate = Color(1.0, 0.96, 0.84, alpha)
	m.bubble_label.outline_modulate = Color(0.06, 0.06, 0.09, 0.96 * alpha)


# --- GTA-Style Crewmate Interaction ([E]) -----------------------------------------------------------------------

func get_nearest_interactable_crewmate(player_pos: Vector3, max_dist: float = 3.2) -> Dictionary:
	## Finds the closest visible, on-foot PF&R crewmate or Battalion Chief C4 within `max_dist` metres.
	var best: CrewMember = null
	var best_d2 := max_dist * max_dist
	var best_pos := Vector3.ZERO
	for m in members:
		if m.is_player_role or m.state == CrewState.SEATED or m.body == null or not is_instance_valid(m.body):
			continue
		if not m.body.visible:
			continue
		var p := m.body.global_position if m.body.is_inside_tree() else m.body.position
		if absf(p.y - player_pos.y) > 2.6:
			continue
		var d2 := Vector2(p.x - player_pos.x, p.z - player_pos.z).length_squared()
		if d2 <= best_d2:
			best_d2 = d2
			best = m
			best_pos = p
	if best == null:
		return {"found": false, "role": "", "node": null, "pos": Vector3.ZERO, "name": "", "prompt": ""}
	var prompt := "[E] Talk to %s (%s)" % [best.crew_name, best.short_title]
	return {
		"found": true,
		"role": best.role,
		"node": best.body,
		"pos": best_pos,
		"name": best.crew_name,
		"prompt": prompt,
	}


func interact_with_crewmate(player_pos: Vector3) -> Dictionary:
	## Turns nearest crewmate toward the player and displays role/scene-specific PF&R dialogue via 3D speech bubble.
	var info := get_nearest_interactable_crewmate(player_pos, 3.5)
	if not bool(info.get("found", false)):
		return {"did": "", "role": "", "name": "", "line": ""}
	var m := get_member(str(info["role"]))
	if m == null:
		return {"did": "", "role": "", "name": "", "line": ""}

	var mpos: Vector3 = info["pos"]
	var to_p := Vector2(player_pos.x - mpos.x, player_pos.z - mpos.z)
	if to_p.length_squared() > 0.001:
		m.talk_yaw = atan2(-to_p.x, -to_p.y)
	if m.state != CrewState.TALKING:
		m.prev_state = m.state
	m.state = CrewState.TALKING
	m.talk_timer = 4.0
	m.cur_speed = 0.0

	var line := _pick_crew_dialogue(m)
	if m.bubble_label != null:
		m.bubble_label.text = line
		m.bubble_label.modulate = Color(1.0, 0.96, 0.84, 1.0)
		m.bubble_label.outline_modulate = Color(0.06, 0.06, 0.09, 0.96)
		m.bubble_label.visible = true
		m.bubble_timer = BUBBLE_DURATION

	return {
		"did": "talked",
		"role": m.role,
		"name": m.crew_name,
		"line": line,
	}


func _pick_crew_dialogue(m: CrewMember) -> String:
	var on_scene := _on_scene_deployed or m.prev_state == CrewState.ON_SCENE_MOVE or m.prev_state == CrewState.ON_SCENE_WORK
	var call_nm := str(active_call.get("name", "the incident"))
	var lines: Array[String] = []
	if on_scene:
		match m.role:
			"officer":
				lines = [
					"Capt. Lindholm: Size-up complete — smoke showing Alpha side, pull the 200ft red crosslay!",
					"Capt. Lindholm: Primary search & fire attack on %s — watch overhead power lines!" % call_nm,
					"Capt. Lindholm: Establishing Engine 9 attack group — call out if fire extends to the attic!",
				]
			"hydrant":
				var h_dist := int(round(_e9_world_pos().distance_to(_hydrant_cache_pos))) if _hydrant_cache_valid else 35
				lines = [
					"FF Brooks (Hydrant): Plug's right at the corner — I've got 5-inch supply ready!",
					"FF Brooks (Hydrant): Hydrant's %d m out, cap's off and wrench is on — yell when you want water!" % h_dist,
				]
			"driver":
				lines = [
					"Eng. Cole (Driver): Pump engaged at 125 PSI, preconnect #1 is charged!",
					"Eng. Cole (Driver): Tank-to-pump open at 500 gal — ready to switch over to hydrant intake!",
				]
			"nozzle":
				lines = [
					"FF Reyes (Nozzle): Line's flaked out at the front entry — bleed the air and let's push in!",
					"FF Reyes (Nozzle): Ready on the 1-3/4\" red preconnect — back me up with the irons!",
				]
			"chief_c4":
				lines = [
					"Chief Vance (C4): Battalion 4 has Chavez Command, keep crews on air!",
					"Chief Vance (C4): Command established upwind of %s — give me a CAN report when you make entry!" % call_nm,
				]
	else:
		match m.role:
			"officer":
				lines = [
					"Capt. Lindholm: Morning shift check's done — Engine 9 is in service for FMA 09!",
					"Capt. Lindholm: Fresh pot of coffee up in the Floor 2 galley before BOEC tones us out.",
				]
			"hydrant":
				lines = [
					"FF Brooks (Hydrant): Just checked the 5-inch LDH bed and hydrant bag — we're set to roll!",
					"FF Brooks (Hydrant): Remember the plug right south of the apron on SE 39th if we drill today.",
				]
			"driver":
				lines = [
					"Eng. Cole (Driver): Pierce Enforcer's topped off at 500 gallons and air brakes hold 122 PSI.",
					"Eng. Cole (Driver): Opticom's armed on Chavez — say the word and we're rolling code 3.",
				]
			"nozzle":
				lines = [
					"FF Reyes (Nozzle): Crosslay #1 is packed tight and the pike pole's racked in L3.",
					"FF Reyes (Nozzle): Quiet morning on Hawthorne so far — ready whenever the bell drops!",
				]
			"chief_c4":
				lines = [
					"Chief Vance (C4): Battalion 4 standing by at Station 9 — stay sharp on Chavez & Division today.",
					"Chief Vance (C4): Good morning, Engine 9 — I'll back you up on any working fire or MVC in FMA 09.",
				]
	if lines.is_empty():
		return "%s: Ready for orders!" % m.crew_name
	var pick := lines[m.line_idx % lines.size()]
	m.line_idx += 1
	return pick
