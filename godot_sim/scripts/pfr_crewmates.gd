class_name PFRCrewmatesController
extends Node3D
## V12 AUTONOMOUS PORTLAND FIRE & RESCUE ENGINE 9 CREWMATES, BATTALION CHIEF C4 & AMR MEDIC 309
##   - Authentic PF&R Station 9 company + Battalion Chief C4 with exact Cairns helmet hierarchy:
##       * 3 Firefighters = YELLOW Cairns helmets (#f2c618):
##           - "driver"  : Eng. Marcus Cole  (Front-Left Seat, Exterior Pump Panel on Scene)
##           - "nozzle"  : FF Elena Reyes    (Rear-Left Seat, 1.75" Attack Line + Water Stream on Scene)
##           - "hydrant" : FF Devon Brooks   (Rear-Right Seat, Real Hydrant Run + Wrench + 5" Supply Hose)
##       * Company Officer = RED Cairns helmet (#d91e18):
##           - "officer" : Capt. Sarah Lindholm (Front-Right Seat, Active 360° Perimeter Size-Up w/ Radio)
##       * Battalion Chief C4 = WHITE Cairns helmet (#f4f6f8):
##           - "chief_c4": Chief Ray Vance   (Station 9 C4 Pad, Command Post beside C4 Slide-Out Board)
##       * AMR Paramedics (2 lightweight 1-draw articulated medics in dark navy EMS shirts + nitrile gloves):
##           - Auto-deploy on medical / medical_overdose / mvc / car_into_building calls from AMR Medic 309
##             to kneel beside the scene patient with CPR / BVM / trauma assessment animation!
##   - Dynamic 4-Seat Role Alignment via set_player_role("driver"|"officer"|"nozzle"|"hydrant"):
##     hides the player's chosen role twin so you never collide with yourself while the other 3
##     Engine 9 crewmates fill the remaining seats and execute their fireground assignments!
##   - V11/V12 Budget: shadowless crew & props, 85 m cull distance, <= +6 draw calls max on active scene,
##     terrain-grounded via world_data, 0 wall clipping via building OBB pushout & asphalt clearance.

signal crew_action_report(role_name: String, message: String)

const CREW_LAYER := 16                   # Physics Layer 5 (solid on foot, 0 while seated/hidden)
const VISUAL_LAYER := 1                  # Layer 1: visible on foot, 3P chase & inside 1P cab
const CULL_DIST := 85.0
const CULL_MARGIN := 8.0
const CAB_HIDE_CAM_DIST := 0.65          # Hide crewmate mesh if within 0.65 m of active 1P camera
const ON_SCENE_RADIUS := 65.0            # Engine 9 stopped within 65 m of call triggers fireground ops
const BOARD_SPEED_THRESHOLD := 1.2       # Engine 9 speed > 1.2 m/s (or is_driven) boards crew into cab
const BUBBLE_DURATION := 5.0
const BUBBLE_FADE_TIME := 0.9

# V12 Tactical AI constants
const HYDRANT_WRENCH_DURATION := 2.5     # Seconds Brooks kneels and cranks hydrant wrench before water supply
const NOZZLE_STANDOFF_MIN := 7.0         # Min safe exterior facade standoff (m) for Reyes nozzle crouch
const NOZZLE_STANDOFF_MAX := 9.0         # Max safe exterior facade standoff (m)
const NOZZLE_STANDOFF_TARGET := 8.0
const PERIMETER_WALL_MARGIN := 2.2       # Capt. Lindholm 360° exterior clearance from building walls
const PERIMETER_CORNER_PAUSE := 1.45     # Seconds Lindholm pauses with lapel radio at each 360° corner
const BUILDING_CLEAR_MARGIN := 1.15      # Minimum wall pushout margin for zero clipping
const HOSE_UPDATE_INTERVAL := 0.08       # Throttled attack hose spline rebuild while Reyes advances
const CREW_STREAM_PSI := 115.0
const CREW_WATER_RATE := 0.35            # Share of a player line's cooling that Reyes's line delivers
const CREW_WATER_TICK := 0.05            # Seconds between stream traces
const MIST_ARC_COUNT := 14               # Mist puffs along the outer 35% of the stream; the rest mark the impact
const MIST_POOL_COUNT := 32              # Pooled spray/mist billboards in 1 MultiMesh draw call
const INSTANCES_JSON := "res://data/sim_v4_instances.json"

const FIRE_CALL_TYPES := ["structure_fire", "commercial_fire", "car_fire"]
const STRUCTURE_360_TYPES := ["structure_fire", "commercial_fire", "car_into_building", "gas_leak"]
const CHIEF_CALL_TYPES := ["structure_fire", "commercial_fire", "gas_leak", "car_into_building", "mvc"]
const AMR_CALL_TYPES := ["medical", "medical_overdose", "mvc", "car_into_building"]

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
const STEAMER_INTAKE_LOCAL := Vector3(-1.24, 0.96, -1.00)
const CROSSLAY_PORT_LOCAL := Vector3(-1.24, 1.06, 0.20)

## Station 9 idle positions (X, Z, yaw_deg) — all clear of Engine 9 Bay 1 path & solid walls
const STATION_IDLE_SPOTS := {
	"driver":   [Vector2(-23.2, -2.05), 0.0],       # Inspecting Engine 9 driver-side compartments
	"officer":  [Vector2(-22.5, -7.20), 90.0],      # Bay 1 apron between Engine 9 & Chief C4, facing Chavez Blvd
	"nozzle":   [Vector2(-14.2, -3.40), 75.0],      # Checking crosslay / Bay 1 lockers
	"hydrant":  [Vector2(-15.8, -7.85), 15.0],      # Near Bay 1/2 median SCBA ready bench
	"chief_c4": [Vector2(-19.7, -9.25), 14.0],      # Beside Chief C4's rear command tray (clear of its 1.45 m slide-out)
}

## Lightweight animated scrolling pressurized water stream shader (1 draw call, 0 shadows, 0 lights)
const WATER_ARC_SHADER := """
shader_type spatial;
render_mode blend_mix, depth_draw_never, unshaded, cull_disabled, shadows_disabled;

uniform vec3 core_color : source_color = vec3(0.86, 0.95, 1.0);
uniform vec3 foam_color : source_color = vec3(0.98, 0.99, 1.0);
uniform float flow_speed = 9.5;
uniform float stream_alpha = 0.40;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

// Value noise that repeats every 14 cells in x, so it closes without a seam around the stream
float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float x0 = mod(i.x, 14.0);
	float x1 = mod(i.x + 1.0, 14.0);
	return mix(mix(hash(vec2(x0, i.y)), hash(vec2(x1, i.y)), f.x), mix(hash(vec2(x0, i.y + 1.0)), hash(vec2(x1, i.y + 1.0)), f.x), f.y);
}

void vertex() {
	float t = UV.y;
	float ripple = sin(t * 18.0 - TIME * 28.0) * 0.014 * smoothstep(0.05, 0.85, t);
	float spread = 1.0 + t * 0.85;
	VERTEX += NORMAL * (ripple * spread);
}

void fragment() {
	float t = UV.y;
	float streak_a = sin(UV.x * 18.8495 + sin(t * 8.0 - TIME * flow_speed) * 1.4) * 0.5 + 0.5;
	float streak_b = sin(t * 26.0 - TIME * flow_speed * 2.1 + UV.x * 6.2831) * 0.5 + 0.5;
	float foam = smoothstep(0.32, 0.86, streak_a * 0.55 + streak_b * 0.65 + t * 0.35);
	vec3 col = mix(core_color, foam_color, foam);
	// Thin towards the silhouette, so the stream has no hard pipe edge
	float ndv = abs(dot(normalize(NORMAL), VIEW));
	float rim = pow(ndv, 1.35);
	// Solid at the tip, torn into fast stretched droplets further out
	float spray = vnoise(vec2(UV.x * 14.0, t * 28.0 - TIME * 18.0));
	float breakup = mix(1.0, smoothstep(0.28, 0.74, spray) * 1.25, smoothstep(0.04, 0.55, t));
	float fade_ends = smoothstep(0.0, 0.06, t) * (1.0 - smoothstep(0.68, 1.0, t));
	ALBEDO = col;
	ALPHA = clamp(stream_alpha * fade_ends * rim * breakup * (0.58 + 0.42 * foam), 0.0, 1.0);
}
"""

## Soft camera-billboarded radial mist/spray puff shader for MultiMesh water mist (1 draw call, 0 shadows)
const WATER_MIST_SHADER := """
shader_type spatial;
render_mode blend_mix, depth_draw_never, unshaded, cull_disabled, shadows_disabled;

varying float v_alpha;

void vertex() {
	vec3 center = (MODEL_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	vec3 world = center + INV_VIEW_MATRIX[0].xyz * (VERTEX.x * sx) + INV_VIEW_MATRIX[1].xyz * (VERTEX.y * sy);
	VERTEX = (inverse(MODEL_MATRIX) * vec4(world, 1.0)).xyz;
	v_alpha = INSTANCE_CUSTOM.a;
}

void fragment() {
	vec2 d = UV * 2.0 - 1.0;
	float r2 = dot(d, d);
	if (r2 > 1.0) { discard; }
	float soft = pow(1.0 - r2, 1.8);
	ALBEDO = vec3(0.92, 0.96, 1.0);
	ALPHA = soft * v_alpha * 0.48;
}
"""

enum CrewState { STATION_IDLE, SEATED, ON_SCENE_MOVE, ON_SCENE_WORK, TALKING }

# AMR Skeleton bone indices
enum AMRBone { PELVIS, CHEST, HEAD, HIP_L, KNEE_L, HIP_R, KNEE_R, SHOULDER_L, ELBOW_L, SHOULDER_R, ELBOW_R }


class CrewMember:
	var role: String = ""                 # "driver", "officer", "nozzle", "hydrant", "chief_c4", "amr_lead", "amr_partner"
	var crew_name: String = ""
	var short_title: String = ""
	var helmet_color: Color = HELMET_YELLOW
	var helmet_color_name: String = "YELLOW"
	var shield_number: String = "9"
	var is_engine9_crew: bool = true
	var is_player_role: bool = false
	var is_amr_medic: bool = false
	var amr_role_idx: int = 0

	var body: AnimatableBody3D
	var vis_root: Node3D
	var model_root: Node3D
	var bubble_label: Label3D
	var contact_ao: MeshInstance3D
	var is_hero_rig: bool = false
	var skel: Skeleton3D = null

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

	# V12 Tactical AI state
	var tactical_stage: int = 0
	var tactical_timer: float = 0.0
	var stall_timer: float = 0.0
	var best_wp_dist: float = INF
	var waypoints: Array[Vector3] = []
	var waypoint_idx: int = 0
	var reported_action: bool = false
	var action_target: Vector3 = Vector3.ZERO


var world_data: WorldData
var engine9_ref: Node3D
var player_ref: Node3D
var active_call: Dictionary = {}
var player_role: String = "driver"
var members: Array[CrewMember] = []
var members_by_role: Dictionary = {}     # role -> CrewMember
var amr_medics: Array[CrewMember] = []   # 2 lightweight articulated AMR Medic 309 paramedics

# V12 live tactical telemetry flags
var hydrant_supply_active: bool = false
var attack_water_flowing: bool = false
var sizeup_360_complete: bool = false
var chief_at_command_post: bool = false
var amr_on_patient: bool = false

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

# Spatial building & roadway cache (loaded once lazily on first call, sliced to 95 m around call)
var _all_obbs_loaded: bool = false
var _all_obbs: Array = []                # [center: Vector2, half: Vector2, yaw: float, radius: float]
var _call_obbs: Array = []
var _call_roads: Array = []              # [a: Vector2, b: Vector2, half_w: float]
var _target_building_obb: Dictionary = {}
var _fire_aim_pos: Vector3 = Vector3.ZERO
var _reported_events: Dictionary = {}

# V12 Tactical Visual Props (+4 draws max for fireground hoses & water VFX, 0 shadows, 85 m cull)
var _tactical_fx_root: Node3D
var _supply_hose_mi: MeshInstance3D
var _supply_hose_mat: StandardMaterial3D
var _attack_hose_mi: MeshInstance3D
var _attack_hose_mat: StandardMaterial3D
var _attack_hose_update_t: float = 0.0
var _attack_hose_last_tip: Vector3 = Vector3.INF
var _water_arc_mi: MeshInstance3D
var _water_arc_mat: ShaderMaterial
var _water_arc_built_len: float = -1.0
var _water_arc_built_dy: float = 0.0
var _water_arc_base_yaw: float = 0.0
var _water_mist_mm: MultiMeshInstance3D
var _water_mist_mat: ShaderMaterial
var _contact_ao_mesh: PlaneMesh
var _fire_engine: Node = null
var _crew_water_t: float = 0.0
var _stream_end: Vector3 = Vector3.INF   # where the traced stream last landed
var _amr_shared_mat: StandardMaterial3D
var _amr_deployed: bool = false
var _amr_patient_pos: Vector3 = Vector3.ZERO


func setup(wd: WorldData, e9: Node3D, player_node: Node3D = null) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "PFR_Crewmates_Controller"
	world_data = wd
	engine9_ref = e9
	player_ref = player_node
	_load_base_model()
	_build_tactical_fx_pool()
	_spawn_all_crewmates()
	_spawn_amr_medics()
	set_player_role(player_role)
	print("[PFRCrewmatesController] Spawned %d PF&R crew (%s): 3 Yellow / 1 Red / 1 White C4 + %d AMR Medics | Player role: %s" % [
		members.size(), _model_path.get_file() if _model_path != "" else "fallback", amr_medics.size(), player_role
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
			if m.role == "nozzle":
				_hide_attack_hose_and_water()
			elif m.role == "hydrant":
				_hide_supply_hose()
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
	_reset_tactical_state()
	if _has_active_call():
		_prepare_call_spatial_context()


func clear_active_call() -> void:
	active_call = {}
	_parked_on_scene_t = 0.0
	_on_scene_deployed = false
	_hydrant_cache_valid = false
	_call_obbs.clear()
	_call_roads.clear()
	_target_building_obb.clear()
	_reset_tactical_state()
	for m in members:
		m.scene_task = ""
		m.tactical_stage = 0
		m.tactical_timer = 0.0
		m.stall_timer = 0.0
		m.best_wp_dist = INF
		m.waypoints.clear()
		m.waypoint_idx = 0
		m.reported_action = false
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


func get_amr_medics() -> Array[CrewMember]:
	return amr_medics


func get_tactical_status() -> Dictionary:
	var officer := get_member("officer")
	var nozzle := get_member("nozzle")
	var hydrant := get_member("hydrant")
	var chief := get_member("chief_c4")
	return {
		"on_scene_deployed": _on_scene_deployed,
		"hydrant_supply_active": hydrant_supply_active,
		"hydrant_stage": hydrant.tactical_stage if hydrant != null else -1,
		"hydrant_pos": _hydrant_cache_pos,
		"supply_hose_visible": _supply_hose_mi != null and _supply_hose_mi.visible,
		"attack_water_flowing": attack_water_flowing,
		"attack_hose_visible": _attack_hose_mi != null and _attack_hose_mi.visible,
		"water_arc_visible": _water_arc_mi != null and _water_arc_mi.visible,
		"water_mist_visible": _water_mist_mm != null and _water_mist_mm.visible,
		"nozzle_stage": nozzle.tactical_stage if nozzle != null else -1,
		"sizeup_360_complete": sizeup_360_complete,
		"officer_waypoints": officer.waypoints.duplicate() if officer != null else [],
		"officer_waypoint_idx": officer.waypoint_idx if officer != null else 0,
		"chief_at_command_post": chief_at_command_post,
		"chief_stage": chief.tactical_stage if chief != null else -1,
		"amr_deployed": _amr_deployed,
		"amr_on_patient": amr_on_patient,
		"amr_visible_count": _count_visible_amr(),
	}


func _count_visible_amr() -> int:
	var c := 0
	for a in amr_medics:
		if a.body != null and a.body.visible:
			c += 1
	return c


func _reset_tactical_state() -> void:
	hydrant_supply_active = false
	attack_water_flowing = false
	sizeup_360_complete = false
	chief_at_command_post = false
	amr_on_patient = false
	_amr_deployed = false
	_reported_events.clear()
	_hide_supply_hose()
	_hide_attack_hose_and_water()
	_stow_amr_medics()
	for m in members:
		m.scene_task = ""
		m.tactical_stage = 0
		m.tactical_timer = 0.0
		m.stall_timer = 0.0
		m.best_wp_dist = INF
		m.waypoints.clear()
		m.waypoint_idx = 0
		m.reported_action = false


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


func _build_tactical_fx_pool() -> void:
	## Pre-allocates the 4 pooled shadowless fireground tactical VFX meshes (all hidden until deployed):
	##   1. Yellow 5" LDH supply hose (Brooks -> Engine 9)
	##   2. Red 1.75" attack hoseline + nozzle tip (Engine 9 -> Reyes)
	##   3. Pressurized water stream arc (Reyes nozzle -> fire centroid)
	##   4. Pooled spray/impact mist MultiMesh (32 soft billboards in 1 draw call)
	_tactical_fx_root = Node3D.new()
	_tactical_fx_root.name = "PFR_Tactical_FX"
	add_child(_tactical_fx_root)

	# 1. Yellow 5" Supply Hose
	_supply_hose_mat = StandardMaterial3D.new()
	_supply_hose_mat.vertex_color_use_as_albedo = true
	_supply_hose_mat.roughness = 0.74
	_supply_hose_mat.metallic = 0.08
	_supply_hose_mi = MeshInstance3D.new()
	_supply_hose_mi.name = "SupplyHose_5in_Yellow"
	_supply_hose_mi.material_override = _supply_hose_mat
	_supply_hose_mi.layers = VISUAL_LAYER
	_supply_hose_mi.visibility_range_end = CULL_DIST
	_supply_hose_mi.visibility_range_end_margin = CULL_MARGIN
	_supply_hose_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_supply_hose_mi.visible = false
	_tactical_fx_root.add_child(_supply_hose_mi)

	# 2. Red 1.75" Attack Hoseline
	_attack_hose_mat = StandardMaterial3D.new()
	_attack_hose_mat.vertex_color_use_as_albedo = true
	_attack_hose_mat.roughness = 0.78
	_attack_hose_mat.metallic = 0.06
	_attack_hose_mi = MeshInstance3D.new()
	_attack_hose_mi.name = "AttackHose_175in_Red"
	_attack_hose_mi.material_override = _attack_hose_mat
	_attack_hose_mi.layers = VISUAL_LAYER
	_attack_hose_mi.visibility_range_end = CULL_DIST
	_attack_hose_mi.visibility_range_end_margin = CULL_MARGIN
	_attack_hose_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_attack_hose_mi.visible = false
	_tactical_fx_root.add_child(_attack_hose_mi)

	# 3. Pressurized Water Arc
	var arc_sh := Shader.new()
	arc_sh.code = WATER_ARC_SHADER
	_water_arc_mat = ShaderMaterial.new()
	_water_arc_mat.shader = arc_sh
	_water_arc_mi = MeshInstance3D.new()
	_water_arc_mi.name = "NozzleWaterArc"
	_water_arc_mi.material_override = _water_arc_mat
	_water_arc_mi.layers = VISUAL_LAYER
	_water_arc_mi.visibility_range_end = CULL_DIST
	_water_arc_mi.visibility_range_end_margin = CULL_MARGIN
	_water_arc_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_water_arc_mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	_water_arc_mi.visible = false
	_tactical_fx_root.add_child(_water_arc_mi)

	# 4. Pooled Water Mist MultiMesh (32 billboarded puffs, 1 draw call)
	var mist_sh := Shader.new()
	mist_sh.code = WATER_MIST_SHADER
	_water_mist_mat = ShaderMaterial.new()
	_water_mist_mat.shader = mist_sh
	var quad := QuadMesh.new()
	quad.size = Vector2(1.0, 1.0)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = quad
	mm.instance_count = MIST_POOL_COUNT
	for i in range(MIST_POOL_COUNT):
		mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * 0.001), Vector3.ZERO))
		mm.set_instance_custom_data(i, Color(1.0, 1.0, 1.0, 0.0))
	_water_mist_mm = MultiMeshInstance3D.new()
	_water_mist_mm.name = "NozzleWaterMist_Pool"
	_water_mist_mm.multimesh = mm
	_water_mist_mm.material_override = _water_mist_mat
	_water_mist_mm.layers = VISUAL_LAYER
	_water_mist_mm.visibility_range_end = CULL_DIST
	_water_mist_mm.visibility_range_end_margin = CULL_MARGIN
	_water_mist_mm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_water_mist_mm.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	_water_mist_mm.extra_cull_margin = 16.0
	_water_mist_mm.visible = false
	_tactical_fx_root.add_child(_water_mist_mm)


func _spawn_all_crewmates() -> void:
	var roster := [
		["driver",   "Eng. Marcus Cole",     "Driver / Engineer", HELMET_YELLOW, "YELLOW", "9",  true,  2.4],
		["officer",  "Capt. Sarah Lindholm", "Company Officer",   HELMET_RED,    "RED",    "9",  true,  2.85],
		["nozzle",   "FF Elena Reyes",       "Nozzle FF",         HELMET_YELLOW, "YELLOW", "9",  true,  3.1],
		["hydrant",  "FF Devon Brooks",      "Hydrant FF",        HELMET_YELLOW, "YELLOW", "9",  true,  3.8],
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


func _spawn_amr_medics() -> void:
	## Spawns 2 lightweight 1-draw articulated AMR Paramedics (dark navy EMS shirts + cyan nitrile gloves).
	## Kept stowed & invisible (0 draws) until an EMS / MVC / Car-Into-Building call is active on scene.
	_amr_shared_mat = StandardMaterial3D.new()
	_amr_shared_mat.vertex_color_use_as_albedo = true
	_amr_shared_mat.roughness = 0.76
	_amr_shared_mat.metallic = 0.04

	var specs := [
		["amr_lead",    "AMR Medic 309 (Lead)",    "Paramedic", Color("#d8a984"), Color("#2c1e16"), true],
		["amr_partner", "AMR Medic 309 (Partner)", "EMT-P",     Color("#b47e58"), Color("#181414"), false],
	]
	for idx in range(specs.size()):
		var sp: Array = specs[idx]
		var m := CrewMember.new()
		m.role = str(sp[0])
		m.crew_name = str(sp[1])
		m.short_title = str(sp[2])
		m.is_engine9_crew = false
		m.is_amr_medic = true
		m.amr_role_idx = idx
		m.move_speed = 2.85
		m.mood = 3.1 + float(idx) * 2.15
		m.home_pos = Vector3(-25.0, _ground_y(-25.0, -14.0), -14.0)

		var body := AnimatableBody3D.new()
		body.name = "AMR_Medic_%d" % (idx + 1)
		body.sync_to_physics = false
		body.collision_layer = 0
		body.collision_mask = 0
		body.visible = false
		var cyl := CylinderShape3D.new()
		cyl.radius = 0.28
		cyl.height = 1.74
		var cs := CollisionShape3D.new()
		cs.shape = cyl
		cs.position.y = 0.87
		body.add_child(cs)
		add_child(body)
		m.body = body

		var vis_root := Node3D.new()
		vis_root.name = "VisualRoot"
		body.add_child(vis_root)
		m.vis_root = vis_root

		var skel := _build_amr_articulated_skeleton(sp[3] as Color, sp[4] as Color, bool(sp[5]))
		vis_root.add_child(skel)
		m.skel = skel
		m.model_root = skel

		_build_crew_speech_bubble(m)
		_add_contact_ao(m)
		amr_medics.append(m)
		members_by_role[m.role] = m


func _build_amr_articulated_skeleton(skin_col: Color, hair_col: Color, has_bvm: bool) -> Skeleton3D:
	## Builds a single-surface skinned ArrayMesh on a Skeleton3D (EXACTLY 1 draw call per AMR medic,
	## zero shadows, 85 m cull) in dark navy AMR EMS uniform + reflective chest stripe + cyan nitrile gloves!
	var skel := Skeleton3D.new()
	skel.name = "AMR_Skeleton"

	# Bone hierarchy: [name, parent_idx, rest_local_pos]
	var bone_defs := [
		["Pelvis",    -1, Vector3(0.0, 0.90, 0.0)],
		["Chest",      0, Vector3(0.0, 0.16, 0.0)],
		["Head",       1, Vector3(0.0, 0.42, 0.0)],
		["HipL",       0, Vector3(-0.105, -0.02, 0.0)],
		["KneeL",      3, Vector3(0.0, -0.44, 0.0)],
		["HipR",       0, Vector3( 0.105, -0.02, 0.0)],
		["KneeR",      5, Vector3(0.0, -0.44, 0.0)],
		["ShoulderL",  1, Vector3(-0.225, 0.34, 0.0)],
		["ElbowL",     7, Vector3(0.0, -0.27, 0.0)],
		["ShoulderR",  1, Vector3( 0.225, 0.34, 0.0)],
		["ElbowR",     9, Vector3(0.0, -0.27, 0.0)],
	]
	var rest_world: Array[Vector3] = []
	for i in range(bone_defs.size()):
		var bd: Array = bone_defs[i]
		skel.add_bone(str(bd[0]))
		var p_idx: int = int(bd[1])
		if p_idx >= 0:
			skel.set_bone_parent(i, p_idx)
		var off: Vector3 = bd[2] as Vector3
		skel.set_bone_rest(i, Transform3D(Basis.IDENTITY, off))
		rest_world.append((rest_world[p_idx] + off) if p_idx >= 0 else off)
	skel.reset_bone_poses()

	var navy_shirt := Color("#112340")       # Authentic AMR dark navy EMS uniform shirt
	var navy_pants := Color("#0c1526")       # Dark navy tactical EMS trousers
	var silver_trim := Color("#dce8f6")      # Reflective EMS chest/back trim
	var amr_patch := Color("#1e5ec8")        # AMR royal-blue Star of Life shoulder/badge accent
	var boot_col := Color("#141518")         # Black EMS duty boots
	var nitrile := Color("#36b5f0")          # Distinct medical cyan-blue nitrile gloves!
	var bvm_blue := Color("#4ec7e8")         # Compact bag-valve-mask squeeze bag on lead medic hand
	var belt_col := Color("#1a1c20")

	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	# Pelvis / waist belt
	_st_skinned_box(st, rest_world[AMRBone.PELVIS] + Vector3(0.0, 0.04, 0.0), Vector3(0.32, 0.16, 0.20), navy_pants, AMRBone.PELVIS)
	_st_skinned_box(st, rest_world[AMRBone.PELVIS] + Vector3(0.0, 0.10, 0.0), Vector3(0.34, 0.05, 0.22), belt_col, AMRBone.PELVIS)

	# Chest / Dark Navy EMS Shirt + Reflective Silver Trim + Shoulder Patches
	_st_skinned_box(st, rest_world[AMRBone.CHEST] + Vector3(0.0, 0.19, 0.0), Vector3(0.38, 0.42, 0.22), navy_shirt, AMRBone.CHEST)
	_st_skinned_box(st, rest_world[AMRBone.CHEST] + Vector3(0.0, 0.25, 0.0), Vector3(0.392, 0.045, 0.232), silver_trim, AMRBone.CHEST)
	_st_skinned_box(st, rest_world[AMRBone.CHEST] + Vector3(-0.09, 0.32, -0.115), Vector3(0.06, 0.05, 0.014), amr_patch, AMRBone.CHEST)
	_st_skinned_box(st, rest_world[AMRBone.CHEST] + Vector3(0.0, 0.20, 0.118), Vector3(0.22, 0.07, 0.016), amr_patch, AMRBone.CHEST)
	# Compact red EMS belt trauma pouch on partner medic's side
	if not has_bvm:
		_st_skinned_box(st, rest_world[AMRBone.PELVIS] + Vector3(0.19, 0.06, 0.02), Vector3(0.08, 0.14, 0.14), Color("#c42525"), AMRBone.PELVIS)

	# Neck + Head + Hair
	_st_skinned_box(st, rest_world[AMRBone.HEAD] + Vector3(0.0, 0.02, 0.0), Vector3(0.10, 0.08, 0.10), skin_col, AMRBone.HEAD)
	_st_skinned_box(st, rest_world[AMRBone.HEAD] + Vector3(0.0, 0.14, 0.0), Vector3(0.18, 0.21, 0.20), skin_col, AMRBone.HEAD)
	_st_skinned_box(st, rest_world[AMRBone.HEAD] + Vector3(0.0, 0.22, 0.02), Vector3(0.195, 0.10, 0.21), hair_col, AMRBone.HEAD)

	# Legs (Thighs + Shins + Black Duty Boots)
	for pair: Array in [[AMRBone.HIP_L, AMRBone.KNEE_L], [AMRBone.HIP_R, AMRBone.KNEE_R]]:
		var hb: int = int(pair[0])
		var kb: int = int(pair[1])
		_st_skinned_box(st, rest_world[hb] + Vector3(0.0, -0.22, 0.0), Vector3(0.135, 0.44, 0.145), navy_pants, hb)
		_st_skinned_box(st, rest_world[kb] + Vector3(0.0, -0.19, 0.0), Vector3(0.115, 0.38, 0.125), navy_pants, kb)
		_st_skinned_box(st, rest_world[kb] + Vector3(0.0, -0.40, -0.03), Vector3(0.11, 0.10, 0.23), boot_col, kb)

	# Arms (Short/Mid Navy EMS Sleeves + Forearms + Bright Nitrile Gloves!)
	for pair: Array in [[AMRBone.SHOULDER_L, AMRBone.ELBOW_L, -1.0], [AMRBone.SHOULDER_R, AMRBone.ELBOW_R, 1.0]]:
		var sb: int = int(pair[0])
		var eb: int = int(pair[1])
		var sx: float = float(pair[2])
		_st_skinned_box(st, rest_world[sb] + Vector3(0.0, -0.13, 0.0), Vector3(0.105, 0.26, 0.105), navy_shirt, sb)
		_st_skinned_box(st, rest_world[sb] + Vector3(sx * 0.056, -0.06, 0.0), Vector3(0.012, 0.06, 0.055), amr_patch, sb)
		_st_skinned_box(st, rest_world[eb] + Vector3(0.0, -0.11, 0.0), Vector3(0.085, 0.22, 0.085), skin_col, eb)
		# Cyan-blue nitrile glove covering hand & wrist!
		_st_skinned_box(st, rest_world[eb] + Vector3(0.0, -0.255, -0.01), Vector3(0.082, 0.11, 0.092), nitrile, eb)

	# Optional compact Bag-Valve-Mask (BVM) squeeze bulb in Lead Medic's right gloved hand
	if has_bvm:
		_st_skinned_box(st, rest_world[AMRBone.ELBOW_R] + Vector3(-0.04, -0.27, -0.09), Vector3(0.10, 0.10, 0.17), bvm_blue, AMRBone.ELBOW_R)

	st.generate_normals()
	var mesh := st.commit()

	var mi := MeshInstance3D.new()
	mi.name = "AMR_Medic_Mesh"
	mi.mesh = mesh
	mi.material_override = _amr_shared_mat
	mi.layers = VISUAL_LAYER
	mi.visibility_range_end = CULL_DIST
	mi.visibility_range_end_margin = CULL_MARGIN
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	skel.add_child(mi)
	mi.skeleton = NodePath("..")
	mi.skin = skel.create_skin_from_rest_transforms()
	return skel


func _st_skinned_box(st: SurfaceTool, center: Vector3, size: Vector3, col: Color, bone_idx: int) -> void:
	var hx := size.x * 0.5
	var hy := size.y * 0.5
	var hz := size.z * 0.5
	var c := [
		center + Vector3(-hx, -hy, -hz), center + Vector3( hx, -hy, -hz),
		center + Vector3( hx,  hy, -hz), center + Vector3(-hx,  hy, -hz),
		center + Vector3(-hx, -hy,  hz), center + Vector3( hx, -hy,  hz),
		center + Vector3( hx,  hy,  hz), center + Vector3(-hx,  hy,  hz),
	]
	var faces := [
		[0, 1, 2, 3], [5, 4, 7, 6], [4, 0, 3, 7],
		[1, 5, 6, 2], [3, 2, 6, 7], [4, 5, 1, 0],
	]
	var bones := PackedInt32Array([bone_idx, 0, 0, 0])
	var weights := PackedFloat32Array([1.0, 0.0, 0.0, 0.0])
	for f: Array in faces:
		for k: int in [0, 1, 2, 0, 2, 3]:
			st.set_color(col)
			st.set_bones(bones)
			st.set_weights(weights)
			st.add_vertex(c[int(f[k])] as Vector3)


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
	_add_contact_ao(m)


func _add_contact_ao(m: CrewMember) -> void:
	## Soft dark disc under the boots (radius 0.36 m). Crewmates cast no shadows, so this is what grounds them.
	if _contact_ao_mesh == null:
		var fade := Gradient.new()
		fade.set_color(0, Color(0.0, 0.0, 0.0, 0.36))
		fade.set_color(1, Color(0.0, 0.0, 0.0, 0.0))
		fade.add_point(0.45, Color(0.0, 0.0, 0.0, 0.24))
		var tex := GradientTexture2D.new()
		tex.gradient = fade
		tex.width = 64
		tex.height = 64
		tex.fill = GradientTexture2D.FILL_RADIAL
		tex.fill_from = Vector2(0.5, 0.5)
		tex.fill_to = Vector2(0.5, 0.0)
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.albedo_texture = tex
		_contact_ao_mesh = PlaneMesh.new()
		_contact_ao_mesh.size = Vector2(0.72, 0.72)
		_contact_ao_mesh.material = mat
	var disc := MeshInstance3D.new()
	disc.name = "BootContactAO"
	disc.mesh = _contact_ao_mesh
	disc.position.y = 0.015
	disc.layers = VISUAL_LAYER
	disc.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	disc.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	disc.visibility_range_end = 45.0
	m.body.add_child(disc)
	m.contact_ao = disc


func _update_contact_ao(m: CrewMember) -> void:
	if m.contact_ao == null:
		return
	m.contact_ao.visible = m.state != CrewState.SEATED
	if m.contact_ao.visible and m.body.visible and world_data != null:
		# Lie flat on sloped ground instead of cutting into it
		var n := m.body.basis.inverse() * world_data.sample_normal(m.body.position.x, m.body.position.z)
		m.contact_ao.basis = Basis(Quaternion(Vector3.UP, n.normalized()))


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


func _show_crew_bubble(m: CrewMember, line: String, duration: float = BUBBLE_DURATION) -> void:
	if m == null or m.bubble_label == null:
		return
	m.bubble_label.text = line
	m.bubble_label.modulate = Color(1.0, 0.96, 0.84, 1.0)
	m.bubble_label.outline_modulate = Color(0.06, 0.06, 0.09, 0.96)
	m.bubble_label.visible = true
	m.bubble_timer = duration


func _emit_tactical_report(key: String, role_name: String, message: String, speaker: CrewMember = null) -> void:
	if _reported_events.has(key):
		return
	_reported_events[key] = true
	if speaker != null:
		speaker.reported_action = true
		_show_crew_bubble(speaker, message, 5.5)
	crew_action_report.emit(role_name, message)


# --- Grounding, Spatial Building/Road Clearance & Scene Sibling Queries -----------------------------------------

func _ground_y(x: float, z: float) -> float:
	var z0 := world_data.st9_z0 if world_data != null else 48.60
	# Station 9 Bay 1/2 interior floor slab
	if x >= -17.3 and x <= 2.9 and z >= -13.6 and z <= -1.1:
		return z0 + 0.16
	# Station 9 South Living Wing interior floor slab
	if x >= -25.1 and x <= 2.9 and z >= -0.9 and z <= 8.1:
		return z0 + 0.16
	if world_data != null:
		if world_data.has_method("terrain_height_at"):
			return float(world_data.call("terrain_height_at", x, z))
		return world_data.sample_height(x, z)
	return z0 + 0.08


func _ensure_building_index() -> void:
	if _all_obbs_loaded:
		return
	_all_obbs_loaded = true
	if not FileAccess.file_exists(INSTANCES_JSON):
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(INSTANCES_JSON))
	if typeof(parsed) != TYPE_DICTIONARY:
		return
	var data: Dictionary = parsed
	for key: String in ["building_obbs", "walkin_colliders"]:
		for e: Variant in (data.get(key, []) as Array):
			if e is Array and (e as Array).size() >= 5:
				var half := Vector2(float(e[2]), float(e[3])) * 0.5
				_all_obbs.append([Vector2(float(e[0]), float(e[1])), half, float(e[4]), half.length()])


func _prepare_call_spatial_context() -> void:
	_ensure_building_index()
	_call_obbs.clear()
	_call_roads.clear()
	_target_building_obb.clear()

	var cpos := _call_building_pos()
	var c2 := Vector2(cpos.x, cpos.z)
	var search_r := 95.0

	# Slice nearby building OBBs within 95 m of the call for O(1) wall-clearance checks
	var best_obb: Array = []
	var best_sdf := 28.0
	for b: Array in _all_obbs:
		var bc: Vector2 = b[0] as Vector2
		var brad: float = float(b[3])
		if bc.distance_squared_to(c2) > (search_r + brad) * (search_r + brad):
			continue
		_call_obbs.append(b)
		var sdf := _obb_signed_dist(c2, b)
		if sdf < best_sdf:
			best_sdf = sdf
			best_obb = b

	if not best_obb.is_empty():
		_target_building_obb = {
			"center": best_obb[0] as Vector2,
			"half": best_obb[1] as Vector2,
			"yaw": float(best_obb[2]),
			"radius": float(best_obb[3]),
		}

	# Slice nearby roadway centerlines from world_data.traffic_lanes so 360° waypoints stay off asphalt
	if world_data != null:
		for lane_v: Variant in world_data.traffic_lanes:
			if typeof(lane_v) != TYPE_DICTIONARY:
				continue
			var lane: Dictionary = lane_v
			var pts: Array = lane.get("pts", [])
			if pts.size() < 2:
				continue
			var hw := str(lane.get("hw", "residential"))
			var half_w := 4.4
			match hw:
				"trunk", "primary": half_w = 6.6
				"secondary": half_w = 5.8
				"tertiary": half_w = 5.0
				_: half_w = 4.3
			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b_pt := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				if Geometry2D.get_closest_point_to_segment(c2, a, b_pt).distance_to(c2) <= search_r:
					_call_roads.append([a, b_pt, half_w])

	_fire_aim_pos = _resolve_fire_aim_pos()


func _obb_signed_dist(p: Vector2, obb: Array) -> float:
	var rel: Vector2 = p - (obb[0] as Vector2)
	var local := rel.rotated(float(obb[2]))
	var half: Vector2 = obb[1] as Vector2
	var q := Vector2(absf(local.x), absf(local.y)) - half
	return Vector2(maxf(q.x, 0.0), maxf(q.y, 0.0)).length() + minf(maxf(q.x, q.y), 0.0)


func _point_in_any_building(p: Vector2, margin: float = BUILDING_CLEAR_MARGIN) -> bool:
	for b: Array in _call_obbs:
		if _obb_signed_dist(p, b) < margin:
			return true
	return false


func _push_outside_buildings(p: Vector2, margin: float = BUILDING_CLEAR_MARGIN) -> Vector2:
	var out := p
	for _pass in range(3):
		var moved := false
		for b: Array in _call_obbs:
			var center: Vector2 = b[0] as Vector2
			var half: Vector2 = b[1] as Vector2
			var yaw: float = float(b[2])
			var reach: float = float(b[3]) + margin + 1.0
			var rel := out - center
			if rel.length_squared() > reach * reach:
				continue
			var local := rel.rotated(yaw)
			var ex := half.x + margin
			var ez := half.y + margin
			if absf(local.x) < ex and absf(local.y) < ez:
				var dx := ex - absf(local.x)
				var dz := ez - absf(local.y)
				if dx < dz:
					local.x = ex * (1.0 if local.x >= 0.0 else -1.0)
				else:
					local.y = ez * (1.0 if local.y >= 0.0 else -1.0)
				out = center + local.rotated(-yaw)
				moved = true
		if not moved:
			break
	return out


func _point_on_asphalt(p: Vector2, extra_margin: float = 0.35) -> bool:
	for seg: Array in _call_roads:
		var closest := Geometry2D.get_closest_point_to_segment(p, seg[0] as Vector2, seg[1] as Vector2)
		if p.distance_to(closest) < float(seg[2]) + extra_margin:
			return true
	return false


func _keep_off_asphalt(p: Vector2, pull_toward: Vector2) -> Vector2:
	if not _point_on_asphalt(p):
		return p
	var best := p
	# Step gently toward the sidewalk/building side or outward normal until clear of asphalt & buildings
	var toward := pull_toward - p
	if toward.length_squared() > 0.01:
		var dir := toward.normalized()
		for step_m: float in [1.2, 2.4, 3.6, 4.8]:
			var cand := p + dir * step_m
			if not _point_on_asphalt(cand) and not _point_in_any_building(cand, 1.0):
				return cand
	for seg: Array in _call_roads:
		var a: Vector2 = seg[0] as Vector2
		var b_pt: Vector2 = seg[1] as Vector2
		var hw: float = float(seg[2])
		var closest := Geometry2D.get_closest_point_to_segment(best, a, b_pt)
		var away := best - closest
		var d := away.length()
		if d < hw + 0.45:
			var nrm := away / maxf(d, 0.001)
			if d < 0.05:
				var tang := (b_pt - a).normalized()
				nrm = Vector2(-tang.y, tang.x)
				if (pull_toward - closest).dot(nrm) < 0.0:
					nrm = -nrm
			var cand := closest + nrm * (hw + 0.95)
			if not _point_in_any_building(cand, 1.0):
				best = cand
	return _push_outside_buildings(best, 1.05)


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
	if active_call.is_empty():
		return false
	return (active_call.has("x") and active_call.has("z")) or (active_call.has("scene_x") and active_call.has("scene_z"))


func _call_type() -> String:
	return str(active_call.get("call_type", active_call.get("type", ""))).strip_edges().to_lower()


func _call_pos() -> Vector3:
	var cx := float(active_call.get("scene_x", active_call.get("x", 0.0)))
	var cz := float(active_call.get("scene_z", active_call.get("z", 0.0)))
	var cy := float(active_call.get("y", _ground_y(cx, cz)))
	return Vector3(cx, cy, cz)


func _call_building_pos() -> Vector3:
	var cx := float(active_call.get("x", active_call.get("scene_x", 0.0)))
	var cz := float(active_call.get("z", active_call.get("scene_z", 0.0)))
	return Vector3(cx, _ground_y(cx, cz), cz)


func _is_fire_call(call: Dictionary) -> bool:
	if call.is_empty():
		return false
	var ctype := str(call.get("call_type", call.get("type", ""))).strip_edges().to_lower()
	if ctype in FIRE_CALL_TYPES:
		return true
	if ctype != "":
		return false
	var blob := (str(call.get("category", "")) + " " + str(call.get("name", ""))).to_lower()
	for kw: String in ["fire", "smoke", "flames", "structure", "commercial"]:
		if kw in blob:
			return true
	return false


func _is_amr_call(call: Dictionary) -> bool:
	if call.is_empty():
		return false
	var ctype := str(call.get("call_type", call.get("type", ""))).strip_edges().to_lower()
	if ctype in AMR_CALL_TYPES:
		return true
	var blob := (str(call.get("category", "")) + " " + str(call.get("name", ""))).to_lower()
	for kw: String in ["medical", "overdose", "cardiac", "mvc", "crash", "car_into_building"]:
		if kw in blob:
			return true
	return false


func _call_needs_chief_c4(call: Dictionary) -> bool:
	if call.is_empty():
		return false
	var ctype := str(call.get("call_type", call.get("type", ""))).strip_edges().to_lower()
	if ctype in CHIEF_CALL_TYPES:
		return true
	var agencies: Variant = call.get("agencies", [])
	if agencies is Array and not (agencies as Array).is_empty():
		for ag in (agencies as Array):
			var s := str(ag).to_upper()
			if "C4" in s or "B4" in s or "BATTALION" in s or "CHIEF" in s:
				return true
		return false
	if ctype != "":
		return false
	var blob := (str(call.get("category", "")) + " " + str(call.get("name", ""))).to_lower()
	for kw: String in ["structure", "commercial", "gas", "hazmat", "alarm", "rescue", "mvc", "crash"]:
		if kw in blob:
			return true
	return false


func _find_fleet_unit(unit_kind: String) -> Node3D:
	var host := get_parent()
	if host == null:
		return null
	for ch in host.get_children():
		if ch.name == "Station9_C4_And_Fleet" or ch.get("active_responding_units") != null:
			var units: Variant = ch.get("active_responding_units")
			if units is Array:
				for u in (units as Array):
					if u is Node3D and is_instance_valid(u) and str((u as Node3D).get_meta("unit_kind", "")) == unit_kind:
						return u as Node3D
	return null


func _find_scene_patient_pos() -> Vector3:
	var host := get_parent()
	if host != null:
		for ch in host.get_children():
			if ch.has_method("get_scene_npcs"):
				var list: Variant = ch.call("get_scene_npcs")
				if list is Array:
					for item in (list as Array):
						if item is Dictionary and str((item as Dictionary).get("role", "")) == "patient":
							var p: Vector3 = (item as Dictionary).get("pos", Vector3.ZERO) as Vector3
							return Vector3(p.x, _ground_y(p.x, p.z), p.z)
	var cp := _call_pos()
	var safe2 := _push_outside_buildings(Vector2(cp.x, cp.z), 1.0)
	return Vector3(safe2.x, _ground_y(safe2.x, safe2.y), safe2.y)


func _resolve_fire_aim_pos() -> Vector3:
	# The burning compartment while FirePropagationEngine has one, else target building face / call pos
	if _structure_fire_burning():
		return _fire_engine.call("get_fire_center") as Vector3
	var ctype := _call_type()
	if not _target_building_obb.is_empty() and ctype != "car_fire":
		var bc: Vector2 = _target_building_obb["center"] as Vector2
		var gy := _ground_y(bc.x, bc.y)
		return Vector3(bc.x, gy + 2.3, bc.y)
	var cp := _call_pos()
	return Vector3(cp.x, _ground_y(cp.x, cp.z) + (1.1 if ctype == "car_fire" else 2.2), cp.z)


func _structure_fire_burning() -> bool:
	## True while FirePropagationEngine has a live fire. Its fire center is stale or zero at any other time.
	if not is_instance_valid(_fire_engine):
		_fire_engine = null
		var host := get_parent()
		if host != null:
			for ch in host.get_children():
				if ch.has_method("get_fire_center") and ch.has_method("apply_water_stream") and ch.has_method("get_fire_status"):
					_fire_engine = ch
					break
	if _fire_engine == null:
		return false
	var st: Dictionary = _fire_engine.call("get_fire_status")
	return bool(st.get("active", false)) and not bool(st.get("extinguished", false))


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
	var cpos := _call_pos() if has_call else Vector3.ZERO
	var dist_to_call := Vector2(e9_pos.x - cpos.x, e9_pos.z - cpos.z).length() if has_call else INF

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
		if _on_scene_deployed:
			_hide_supply_hose()
			_hide_attack_hose_and_water()
			hydrant_supply_active = false
			attack_water_flowing = false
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

	_step_amr_medics(dt, on_scene_ready)
	if attack_water_flowing:
		_update_water_vfx(dt)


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
		_set_member_pose_transform(m, m.body.position, m.cur_yaw)
		if m.talk_timer <= 0.0:
			m.state = m.prev_state
		return

	if on_scene_ready:
		var was_seated := (m.state == CrewState.SEATED or m.state == CrewState.STATION_IDLE)
		if was_seated or m.scene_task == "":
			_assign_scene_task_for_member(m, was_seated)
		match m.role:
			"hydrant":
				_step_hydrant_tactics(m, dt)
			"nozzle":
				_step_nozzle_tactics(m, dt)
			"officer":
				_step_officer_360_tactics(m, dt)
			"driver":
				var pump_w := _e9_world_xf() * PUMP_PANEL_LOCAL
				m.target_pos = Vector3(pump_w.x, _ground_y(pump_w.x, pump_w.z), pump_w.z)
				var panel_inward := (_e9_world_xf().basis.x).normalized()
				m.work_yaw = atan2(-panel_inward.x, -panel_inward.z)
				_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			_:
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
		var dm := _e9_world_xf() * m.dismount_local
		var standby := Vector3(dm.x, _ground_y(dm.x, dm.z), dm.z)
		if m.state == CrewState.SEATED:
			_set_member_pose_transform(m, standby, m.cur_yaw)
		m.target_pos = standby
		m.work_yaw = atan2(-_e9_world_xf().basis.z.x, -_e9_world_xf().basis.z.z)
		_move_toward_target(m, dt, CrewState.STATION_IDLE)


func _step_hydrant_tactics(m: CrewMember, dt: float) -> void:
	## FF Brooks (Hydrant Man): runs from Engine 9 to nearest Portland fire hydrant,
	## kneels & turns wrench for 2.5 s, deploys visible yellow 5" supply hose, and emits report!
	var is_fire := _is_fire_call(active_call)
	match m.tactical_stage:
		0:  # Running to hydrant (or staging spot on non-fire calls)
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			if m.state == CrewState.ON_SCENE_WORK:
				if is_fire:
					m.tactical_stage = 1
					m.tactical_timer = 0.0
				else:
					m.tactical_stage = 2
		1:  # Kneeling & turning hydrant wrench for 2.5 s
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 5.5 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			m.tactical_timer += dt
			if m.tactical_timer >= HYDRANT_WRENCH_DURATION:
				m.tactical_stage = 2
				hydrant_supply_active = true
				_deploy_supply_hose()
				_emit_tactical_report(
					"hydrant_secured",
					"FF Brooks",
					"FF Brooks: Hydrant secured, positive water supply to Engine 9!",
					m
				)
		2:  # Supply secured — monitoring charged hydrant valve
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 4.0 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)


func _step_nozzle_tactics(m: CrewMember, dt: float) -> void:
	## FF Reyes (Nozzle FF): pulls animated 1.75" red attack hoseline from Engine 9 to ~7-9 m
	## outside the facade, drops into wide nozzle crouch, and sprays pressurized water + mist!
	var is_fire := _is_fire_call(active_call)
	match m.tactical_stage:
		0:  # Pulling attack line toward fire target
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			if is_fire:
				_attack_hose_update_t += dt
				if _attack_hose_update_t >= HOSE_UPDATE_INTERVAL or not _attack_hose_mi.visible:
					_attack_hose_update_t = 0.0
					_update_attack_hose(m)
			if m.state == CrewState.ON_SCENE_WORK:
				m.tactical_stage = 1
				m.tactical_timer = 0.0
				if is_fire:
					_update_attack_hose(m, true)
					attack_water_flowing = true
					_activate_water_vfx(m)
					_emit_tactical_report(
						"water_on_fire",
						"FF Reyes",
						"FF Reyes: 1.75-inch attack line charged — water on the fire, knocking down Alpha side flames!",
						m
					)
		1:  # Braced nozzle crouch spraying fire
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			var sweep := sin(_time * 1.35) * 0.11 if is_fire else 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw + sweep, 5.0 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			if is_fire and not attack_water_flowing:
				attack_water_flowing = true
				_activate_water_vfx(m)


func _step_officer_360_tactics(m: CrewMember, dt: float) -> void:
	## Capt. Sarah Lindholm (Company Officer): active 360° exterior building perimeter size-up
	## (outside building footprints & off asphalt), pausing at corners with radio lapel posture!
	if m.waypoints.is_empty():
		_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
		return

	match m.tactical_stage:
		0:  # Walking to current perimeter corner waypoint
			m.target_pos = m.waypoints[m.waypoint_idx]
			var to_bldg := Vector2(m.action_target.x - m.target_pos.x, m.action_target.z - m.target_pos.z)
			if to_bldg.length_squared() > 0.01:
				m.work_yaw = atan2(-to_bldg.x, -to_bldg.y)
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			if m.state == CrewState.ON_SCENE_WORK or m.stall_timer >= 1.2:
				m.tactical_stage = 1
				m.tactical_timer = 0.0
				m.stall_timer = 0.0
				var cur_p := m.body.position
				var look_b := Vector2(m.action_target.x - cur_p.x, m.action_target.z - cur_p.z)
				if look_b.length_squared() > 0.01:
					m.work_yaw = atan2(-look_b.x, -look_b.y)
		1:  # Corner pause with shoulder-radio lapel mic posture scanning building
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 4.8 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			m.tactical_timer += dt
			if m.tactical_timer >= PERIMETER_CORNER_PAUSE:
				m.waypoint_idx += 1
				m.stall_timer = 0.0
				m.best_wp_dist = INF
				if m.waypoint_idx >= m.waypoints.size():
					m.tactical_stage = 2
					sizeup_360_complete = true
					var msg := "Capt. Lindholm: 360 complete — heavy smoke showing Alpha/Bravo side, establishing Engine 9 Command!"
					if not _is_fire_call(active_call):
						var ct := _call_type()
						if ct == "gas_leak":
							msg = "Capt. Lindholm: 360 complete — perimeter checked upwind, establishing Engine 9 Command!"
						elif ct in ["mvc", "car_into_building"]:
							msg = "Capt. Lindholm: 360 complete — vehicle stabilized, hazards assessed, Engine 9 Command!"
						else:
							msg = "Capt. Lindholm: Scene size-up complete — clear access for AMR Medic 309!"
					_emit_tactical_report("sizeup_360", "Capt. Lindholm", msg, m)
				else:
					m.tactical_stage = 0
		2:  # 360 complete — holding Alpha-side Command vantage with radio ready
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 4.0 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)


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
		if m.state == CrewState.ON_SCENE_WORK and m.tactical_stage == 0:
			m.tactical_stage = 1
			chief_at_command_post = true
			_emit_tactical_report(
				"chief_command_post",
				"Chief Vance",
				"Chief Vance: Battalion 4 established at C4 Command Board — tracking Engine 9 & responding units!",
				m
			)
	else:
		m.scene_task = ""
		m.tactical_stage = 0
		chief_at_command_post = false
		m.target_pos = m.home_pos
		m.work_yaw = m.home_yaw
		if m.body.position.distance_to(m.home_pos) > 70.0:
			_set_member_pose_transform(m, m.home_pos, m.home_yaw)
			m.state = CrewState.STATION_IDLE
			m.cur_speed = 0.0
		else:
			_move_toward_target(m, dt, CrewState.STATION_IDLE)


func _step_amr_medics(dt: float, on_scene_ready: bool) -> void:
	var want_amr := on_scene_ready and _is_amr_call(active_call)
	if not want_amr:
		if _amr_deployed:
			_stow_amr_medics()
		return

	if not _amr_deployed:
		_deploy_amr_medics()

	var all_arrived := true
	for m in amr_medics:
		_update_bubble_timer(m, dt)
		if m.state == CrewState.TALKING:
			m.talk_timer -= dt
			m.cur_speed = move_toward(m.cur_speed, 0.0, 6.0 * dt)
			m.cur_yaw = rotate_toward(m.cur_yaw, m.talk_yaw, 5.5 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			if m.talk_timer <= 0.0:
				m.state = m.prev_state
		else:
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			if m.state == CrewState.ON_SCENE_WORK:
				m.tactical_stage = 1
			else:
				all_arrived = false
		_animate_amr_medic(m, dt)

	if all_arrived and not amr_on_patient:
		amr_on_patient = true
		var ct := _call_type()
		var msg := "AMR Medic 309: Medics at patient's side — primary assessment & vitals underway!"
		if ct == "medical_overdose":
			msg = "AMR Medic 309: Patient side — BVM ventilations & airway management underway!"
		elif ct == "mvc" or ct == "car_into_building":
			msg = "AMR Medic 309: Trauma patient stabilized — c-spine & rapid transport prep!"
		elif ct == "medical":
			msg = "AMR Medic 309: Patient side — chest assessment & 12-lead ECG underway!"
		_emit_tactical_report("amr_patient_care", "AMR Medic 309", msg, amr_medics[0])


func _deploy_amr_medics() -> void:
	_amr_deployed = true
	amr_on_patient = false
	_amr_patient_pos = _find_scene_patient_pos()

	# Find AMR Medic 309 unit side if spawned by Station9C4AndFleet; else stage 11 m out from patient
	var amr_rig := _find_fleet_unit("amr")
	var start_spots: Array[Vector3] = []
	if amr_rig != null:
		var xf := amr_rig.global_transform if amr_rig.is_inside_tree() else amr_rig.transform
		var s0 := xf * Vector3(1.75, 0.0, 1.05)
		var s1 := xf * Vector3(1.75, 0.0, 2.35)
		var p0 := _push_outside_buildings(Vector2(s0.x, s0.z), 0.9)
		var p1 := _push_outside_buildings(Vector2(s1.x, s1.z), 0.9)
		start_spots = [
			Vector3(p0.x, _ground_y(p0.x, p0.y), p0.y),
			Vector3(p1.x, _ground_y(p1.x, p1.y), p1.y),
		]
	else:
		var e9_p := _e9_world_pos()
		var from_pat := Vector2(e9_p.x - _amr_patient_pos.x, e9_p.z - _amr_patient_pos.z)
		var dir := from_pat.normalized() if from_pat.length_squared() > 1.0 else Vector2(1.0, 0.0)
		var perp := Vector2(-dir.y, dir.x)
		var p0 := _push_outside_buildings(Vector2(_amr_patient_pos.x, _amr_patient_pos.z) + dir * 10.5 + perp * 1.4, 0.9)
		var p1 := _push_outside_buildings(Vector2(_amr_patient_pos.x, _amr_patient_pos.z) + dir * 11.8 + perp * 2.1, 0.9)
		start_spots = [
			Vector3(p0.x, _ground_y(p0.x, p0.y), p0.y),
			Vector3(p1.x, _ground_y(p1.x, p1.y), p1.y),
		]

	# Kneeling targets tightly beside the scene patient (left & right/head sides)
	var approach := Vector2(start_spots[0].x - _amr_patient_pos.x, start_spots[0].z - _amr_patient_pos.z)
	var a_dir := approach.normalized() if approach.length_squared() > 0.25 else Vector2(0.0, 1.0)
	var a_perp := Vector2(-a_dir.y, a_dir.x)
	var kneel_offsets := [
		a_dir * 0.85 + a_perp * 0.55,
		a_dir * 0.55 - a_perp * 0.85,
	]

	for i in range(amr_medics.size()):
		var m := amr_medics[i]
		var sp := start_spots[i]
		var k2 := _push_outside_buildings(Vector2(_amr_patient_pos.x, _amr_patient_pos.z) + kneel_offsets[i], 0.85)
		m.target_pos = Vector3(k2.x, _ground_y(k2.x, k2.y), k2.y)
		m.action_target = _amr_patient_pos
		var look := Vector2(_amr_patient_pos.x - k2.x, _amr_patient_pos.z - k2.y)
		m.work_yaw = atan2(-look.x, -look.y)
		m.cur_yaw = m.work_yaw
		m.cur_speed = 0.0
		m.tactical_stage = 0
		m.tactical_timer = 0.0
		m.reported_action = false
		m.scene_task = "amr_patient_care"
		m.state = CrewState.ON_SCENE_MOVE
		m.body.visible = true
		m.vis_root.visible = true
		m.body.collision_layer = CREW_LAYER
		_set_member_pose_transform(m, sp, m.cur_yaw)


func _stow_amr_medics() -> void:
	_amr_deployed = false
	amr_on_patient = false
	for m in amr_medics:
		m.state = CrewState.STATION_IDLE
		m.scene_task = ""
		m.tactical_stage = 0
		m.cur_speed = 0.0
		m.bubble_timer = 0.0
		if m.bubble_label != null:
			m.bubble_label.visible = false
		if m.body != null:
			m.body.visible = false
			m.body.collision_layer = 0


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
		var dm2 := _push_outside_buildings(Vector2(dm.x, dm.z), 0.9)
		_set_member_pose_transform(m, Vector3(dm2.x, _ground_y(dm2.x, dm2.y), dm2.y), m.cur_yaw)

	var cpos := _call_pos()
	var to_rig := Vector2(e9_pos.x - cpos.x, e9_pos.z - cpos.z)
	var approach := to_rig.normalized() if to_rig.length_squared() > 1.0 else Vector2(0.0, 1.0)
	var right_v := Vector2(-approach.y, approach.x)
	m.tactical_stage = 0
	m.tactical_timer = 0.0
	m.stall_timer = 0.0
	m.best_wp_dist = INF
	m.reported_action = false

	match m.role:
		"officer":
			# Capt. Lindholm executes an active 360° perimeter size-up around the building/scene!
			m.waypoints = _build_360_perimeter_waypoints(e9_pos)
			m.waypoint_idx = 0
			m.action_target = _fire_aim_pos if not _target_building_obb.is_empty() else cpos
			if not m.waypoints.is_empty():
				m.target_pos = m.waypoints[0]
			else:
				var p2 := _keep_off_asphalt(_push_outside_buildings(Vector2(cpos.x, cpos.z) + approach * 10.5 + right_v * 2.4), Vector2(cpos.x, cpos.z))
				m.target_pos = Vector3(p2.x, _ground_y(p2.x, p2.y), p2.y)
			var look := Vector2(m.action_target.x - m.target_pos.x, m.action_target.z - m.target_pos.z)
			m.work_yaw = atan2(-look.x, -look.y)
			m.scene_task = "size_up_360"
			m.state = CrewState.ON_SCENE_MOVE
		"nozzle":
			# FF Reyes pulls 1.75" attack hoseline to ~7-9 m safely outside the target facade!
			_fire_aim_pos = _resolve_fire_aim_pos()
			m.action_target = _fire_aim_pos
			var attack_p2 := _compute_nozzle_attack_spot(e9_pos, cpos, approach, right_v)
			m.target_pos = Vector3(attack_p2.x, _ground_y(attack_p2.x, attack_p2.y), attack_p2.y)
			var look := Vector2(_fire_aim_pos.x - attack_p2.x, _fire_aim_pos.z - attack_p2.y)
			m.work_yaw = atan2(-look.x, -look.y)
			m.scene_task = "front_entry"
			m.state = CrewState.ON_SCENE_MOVE
			_attack_hose_update_t = HOSE_UPDATE_INTERVAL
			_attack_hose_last_tip = Vector3.INF
		"hydrant":
			# FF Brooks sprints to world_data.find_nearest_hydrant(e9.x, e9.z), kneels & deploys 5" supply hose!
			var hpos := Vector3(e9_pos.x + 12.0, _ground_y(e9_pos.x + 12.0, e9_pos.z + 6.0), e9_pos.z + 6.0)
			if world_data != null:
				var hinfo := world_data.find_nearest_hydrant(e9_pos.x, e9_pos.z)
				if hinfo.has("pos"):
					var hp: Vector3 = hinfo["pos"] as Vector3
					hpos = Vector3(hp.x, _ground_y(hp.x, hp.z), hp.z)
			_hydrant_cache_pos = hpos
			_hydrant_cache_valid = true
			m.action_target = hpos
			var from_h := Vector2(e9_pos.x - hpos.x, e9_pos.z - hpos.z)
			var h_off := from_h.normalized() * 1.05 if from_h.length_squared() > 0.25 else Vector2(1.05, 0.0)
			var p2 := _push_outside_buildings(Vector2(hpos.x, hpos.z) + h_off, 0.95)
			m.target_pos = Vector3(p2.x, _ground_y(p2.x, p2.y), p2.y)
			var look := Vector2(hpos.x - p2.x, hpos.z - p2.y)
			m.work_yaw = atan2(-look.x, -look.y)
			m.scene_task = "hydrant_supply"
			m.state = CrewState.ON_SCENE_MOVE
		"driver":
			# Eng. Cole walks to Engine 9's driver-side exterior pump panel!
			var pump_w := e9_xf * PUMP_PANEL_LOCAL
			m.target_pos = Vector3(pump_w.x, _ground_y(pump_w.x, pump_w.z), pump_w.z)
			var panel_inward := e9_xf.basis.x.normalized()
			m.work_yaw = atan2(-panel_inward.x, -panel_inward.z)
			m.scene_task = "pump_panel"
			m.state = CrewState.ON_SCENE_MOVE


func _compute_nozzle_attack_spot(e9_pos: Vector3, cpos: Vector3, approach: Vector2, right_v: Vector2) -> Vector2:
	## Places FF Reyes safely 7-9 m outside the burning building facade (or 8 m off car fire),
	## pushed cleanly outside all building footprints for zero wall clipping.
	var ctype := _call_type()
	if not _target_building_obb.is_empty() and ctype != "car_fire":
		var bc: Vector2 = _target_building_obb["center"] as Vector2
		var half: Vector2 = _target_building_obb["half"] as Vector2
		var yaw: float = float(_target_building_obb["yaw"])
		# Choose the facade face facing toward Engine 9 / street side
		var rel_e9 := (Vector2(e9_pos.x, e9_pos.z) - bc).rotated(yaw)
		var local_spot: Vector2
		if absf(rel_e9.x) / maxf(half.x, 1.0) >= absf(rel_e9.y) / maxf(half.y, 1.0):
			var sx := 1.0 if rel_e9.x >= 0.0 else -1.0
			local_spot = Vector2(sx * (half.x + NOZZLE_STANDOFF_TARGET), clampf(rel_e9.y * 0.35, -half.y * 0.6, half.y * 0.6))
		else:
			var sz := 1.0 if rel_e9.y >= 0.0 else -1.0
			local_spot = Vector2(clampf(rel_e9.x * 0.35, -half.x * 0.6, half.x * 0.6), sz * (half.y + NOZZLE_STANDOFF_TARGET))
		var world_spot := bc + local_spot.rotated(-yaw)
		var safe := _push_outside_buildings(world_spot, 1.35)
		# Verify standoff from target building stays cleanly inside [NOZZLE_STANDOFF_MIN, NOZZLE_STANDOFF_MAX + 2]
		var target_arr := [bc, half, yaw, float(_target_building_obb["radius"])]
		var sdf := _obb_signed_dist(safe, target_arr)
		if sdf < NOZZLE_STANDOFF_MIN:
			var out_dir := (safe - bc).normalized() if safe.distance_squared_to(bc) > 0.1 else approach
			safe = _push_outside_buildings(safe + out_dir * (NOZZLE_STANDOFF_TARGET - sdf), 1.35)
		return safe

	var p2 := Vector2(cpos.x, cpos.z) + approach * NOZZLE_STANDOFF_TARGET - right_v * 1.6
	return _push_outside_buildings(p2, 1.35)


func _build_360_perimeter_waypoints(e9_pos: Vector3) -> Array[Vector3]:
	## Generates 4-5 exterior 360° perimeter corners around the target building (or scene box),
	## strictly outside every building footprint and off roadway asphalt!
	var center: Vector2
	var half: Vector2
	var yaw: float = 0.0
	if not _target_building_obb.is_empty() and (_call_type() in STRUCTURE_360_TYPES or _call_type() == ""):
		center = _target_building_obb["center"] as Vector2
		half = _target_building_obb["half"] as Vector2
		yaw = float(_target_building_obb["yaw"])
	else:
		var cp := _call_pos()
		center = Vector2(cp.x, cp.z)
		half = Vector2(5.5, 5.5)
		yaw = 0.0

	var mx := half.x + PERIMETER_WALL_MARGIN
	var mz := half.y + PERIMETER_WALL_MARGIN
	var raw_corners := [
		center + Vector2( mx,  mz).rotated(-yaw),
		center + Vector2(-mx,  mz).rotated(-yaw),
		center + Vector2(-mx, -mz).rotated(-yaw),
		center + Vector2( mx, -mz).rotated(-yaw),
	]

	# Start from the Alpha-side corner closest to Engine 9 and walk all 4 corners + return to Alpha!
	var e9_2 := Vector2(e9_pos.x, e9_pos.z)
	var start_idx := 0
	var best_d2 := INF
	for i in range(raw_corners.size()):
		var d2 := (raw_corners[i] as Vector2).distance_squared_to(e9_2)
		if d2 < best_d2:
			best_d2 = d2
			start_idx = i

	var corners: Array[Vector2] = []
	for step in range(5):  # 4 distinct corners + return to Alpha command overlook
		var raw: Vector2 = raw_corners[(start_idx + step) % 4] as Vector2
		var safe := _find_clear_perimeter_point(raw, center)
		corners.append(safe)

	# Insert a clean exterior bend waypoint only when a corner-to-corner chord grazes a building AND a clear spot exists
	var out: Array[Vector3] = []
	for i in range(corners.size()):
		var a := corners[i]
		out.append(Vector3(a.x, _ground_y(a.x, a.y), a.y))
		if i + 1 < corners.size():
			var b := corners[i + 1]
			var mid := (a + b) * 0.5
			if _point_in_any_building(mid, 0.95):
				var pushed := _find_clear_perimeter_point(mid, center)
				if not _point_in_any_building(pushed, 0.85) and pushed.distance_to(a) > 1.5 and pushed.distance_to(b) > 1.5 and pushed.distance_to(mid) < 6.0:
					out.append(Vector3(pushed.x, _ground_y(pushed.x, pushed.y), pushed.y))
	return out


func _find_clear_perimeter_point(raw: Vector2, bldg_center: Vector2) -> Vector2:
	## Finds the nearest valid exterior point outside ALL buildings (>= 0.95 m) and off asphalt.
	var cand := _push_outside_buildings(raw, 1.15)
	cand = _keep_off_asphalt(cand, bldg_center)
	cand = _push_outside_buildings(cand, 1.05)
	if not _point_in_any_building(cand, 0.85) and not _point_on_asphalt(cand):
		return cand
	var out_dir := (raw - bldg_center).normalized() if raw.distance_squared_to(bldg_center) > 0.1 else Vector2(1.0, 0.0)
	for ring: float in [1.5, 3.0, 4.8, 6.8]:
		for k in range(12):
			var ang := atan2(out_dir.y, out_dir.x) + TAU * float(k) / 12.0
			var probe := raw + Vector2(cos(ang), sin(ang)) * ring
			if not _point_in_any_building(probe, 0.95) and not _point_on_asphalt(probe):
				return probe
	for ring: float in [1.5, 3.5, 6.0]:
		for k in range(12):
			var ang := atan2(out_dir.y, out_dir.x) + TAU * float(k) / 12.0
			var probe := raw + Vector2(cos(ang), sin(ang)) * ring
			if not _point_in_any_building(probe, 0.90):
				return probe
	return cand


func _assign_chief_command_post(m: CrewMember) -> void:
	## Positions Battalion Chief Vance right beside Chief C4's open slide-out command board
	## (when staged by Station9C4AndFleet), or at a clean upwind Command Post fallback!
	var cpos := _call_pos()
	var c4_rig := _find_fleet_unit("c4")
	var cp: Vector3
	var board_target: Vector3

	if c4_rig != null:
		var xf := c4_rig.global_transform if c4_rig.is_inside_tree() else c4_rig.transform
		# Open tray collider spans X [-0.78..0.78], Z [2.20..4.28]; stand at (1.18, 0, 3.85) cleanly beside the whiteboard!
		var stand_w := xf * Vector3(1.18, 0.0, 3.85)
		var stand2 := _push_outside_buildings(Vector2(stand_w.x, stand_w.z), 0.95)
		cp = Vector3(stand2.x, _ground_y(stand2.x, stand2.y), stand2.y)
		board_target = xf * Vector3(0.0, 1.35, 3.30)
	else:
		var upwind := Vector2(-0.74, -0.67).normalized()
		var cp2 := _keep_off_asphalt(_push_outside_buildings(Vector2(cpos.x, cpos.z) + upwind * 19.0, 1.3), Vector2(cpos.x, cpos.z))
		cp = Vector3(cp2.x, _ground_y(cp2.x, cp2.y), cp2.y)
		board_target = cpos

	m.target_pos = cp
	m.action_target = board_target
	var look := Vector2(board_target.x - cp.x, board_target.z - cp.z)
	m.work_yaw = atan2(-look.x, -look.y)
	m.scene_task = "command_post"
	m.tactical_stage = 0
	m.reported_action = false

	# Arrive cleanly from ~8 m behind the command post if Chief C4 was stationed back at Station 9 across town
	if Vector2(m.body.position.x - cp.x, m.body.position.z - cp.z).length() > 65.0:
		var arrive2 := _push_outside_buildings(Vector2(cp.x, cp.z) + Vector2(-0.74, -0.67).normalized() * 7.5, 1.1)
		_set_member_pose_transform(m, Vector3(arrive2.x, _ground_y(arrive2.x, arrive2.y), arrive2.y), m.work_yaw)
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
	var cur2 := Vector2(cur.x, cur.z)
	var next2 := cur2 + dir * step
	if _on_scene_deployed and not _call_obbs.is_empty():
		var pushed := _push_outside_buildings(next2, 0.92)
		var progress := (pushed - cur2).dot(dir)
		if progress < step * 0.45:
			# Smooth wall-slide steering around building corners (preferring exterior away from target building)
			var tang_a := Vector2(-dir.y, dir.x)
			var tang_b := -tang_a
			var cand_a := _push_outside_buildings(cur2 + (dir * 0.35 + tang_a * 0.95).normalized() * step, 0.92)
			var cand_b := _push_outside_buildings(cur2 + (dir * 0.35 + tang_b * 0.95).normalized() * step, 0.92)
			var score_a := (cand_a - cur2).length() + (0.25 if not _target_building_obb.is_empty() and cand_a.distance_squared_to(_target_building_obb["center"] as Vector2) > cur2.distance_squared_to(_target_building_obb["center"] as Vector2) else 0.0)
			var score_b := (cand_b - cur2).length() + (0.25 if not _target_building_obb.is_empty() and cand_b.distance_squared_to(_target_building_obb["center"] as Vector2) > cur2.distance_squared_to(_target_building_obb["center"] as Vector2) else 0.0)
			pushed = cand_a if score_a >= score_b else cand_b
		if (pushed - cur2).length() < step * 0.22:
			m.stall_timer += dt
		next2 = pushed
	var new_dist := Vector2(m.target_pos.x - next2.x, m.target_pos.z - next2.y).length()
	if new_dist < m.best_wp_dist - 0.12:
		m.best_wp_dist = new_dist
		m.stall_timer = 0.0
	else:
		m.stall_timer += dt
	var ny := _ground_y(next2.x, next2.y)
	m.phase = fposmod(m.phase + (next2 - cur2).length() * PI / 0.88, TAU * 64.0)
	_set_member_pose_transform(m, Vector3(next2.x, ny, next2.y), m.cur_yaw)


func _set_member_pose_transform(m: CrewMember, pos: Vector3, yaw: float) -> void:
	m.body.transform = Transform3D(Basis(Vector3.UP, yaw), pos)


# --- V12 Fireground Hose & Water VFX Builders (4 Draws Total, 0 Shadows, 85 m Cull) -----------------------------

func _deploy_supply_hose() -> void:
	## Builds a grounded 5" hi-vis yellow LDH supply hose from Engine 9 steamer intake to the secured hydrant!
	if _supply_hose_mi == null or not _hydrant_cache_valid:
		return
	var start_w := _e9_world_xf() * STEAMER_INTAKE_LOCAL
	var end_w := Vector3(_hydrant_cache_pos.x, _ground_y(_hydrant_cache_pos.x, _hydrant_cache_pos.z) + 0.44, _hydrant_cache_pos.z)
	var pts := _sample_grounded_hose_polyline(start_w, end_w, 0.075, 0.48, 22)
	_supply_hose_mi.mesh = _build_hose_tube_mesh(pts, 0.068, Color("#eab308"), Color("#c8cdd4"), true)
	_supply_hose_mi.visible = true


func _hide_supply_hose() -> void:
	if _supply_hose_mi != null:
		_supply_hose_mi.visible = false


func _update_attack_hose(m: CrewMember, force: bool = false) -> void:
	## Updates the animated red 1.75" attack hoseline from Engine 9 crosslay to FF Reyes's nozzle hand!
	if _attack_hose_mi == null or m == null:
		return
	var nozzle_tip := _nozzle_hand_world_pos(m)
	if not force and _attack_hose_last_tip.is_finite() and nozzle_tip.distance_squared_to(_attack_hose_last_tip) < 0.09:
		return
	_attack_hose_last_tip = nozzle_tip
	var start_w := _e9_world_xf() * CROSSLAY_PORT_LOCAL
	var pts := _sample_grounded_hose_polyline(start_w, nozzle_tip, 0.042, 0.34, 18)
	_attack_hose_mi.mesh = _build_hose_tube_mesh(pts, 0.032, Color("#c92020"), Color("#242830"), true)
	_attack_hose_mi.visible = true


func _nozzle_hand_world_pos(m: CrewMember) -> Vector3:
	var base := m.body.position
	var fwd := Vector3(-sin(m.cur_yaw), 0.0, -cos(m.cur_yaw))
	var right := Vector3(cos(m.cur_yaw), 0.0, -sin(m.cur_yaw))
	var crouch_h := 0.94 if m.tactical_stage >= 1 else 1.06
	return base + Vector3(0.0, crouch_h, 0.0) + fwd * 0.56 + right * 0.14


func _sample_grounded_hose_polyline(start_w: Vector3, end_w: Vector3, lay_y: float, flake_amp: float, segs: int) -> PackedVector3Array:
	var pts := PackedVector3Array()
	pts.resize(segs + 1)
	var span := Vector2(end_w.x - start_w.x, end_w.z - start_w.z)
	var span_len := maxf(span.length(), 0.5)
	var perp := Vector2(-span.y, span.x) / span_len
	for i in range(segs + 1):
		var t := float(i) / float(segs)
		var p2 := Vector2(lerpf(start_w.x, end_w.x, t), lerpf(start_w.z, end_w.z, t))
		# Realistic S-curve hose flake on the middle grounded stretch
		var flake := sin(t * PI) * sin(t * TAU * 1.5) * flake_amp * clampf(span_len / 12.0, 0.25, 1.0)
		p2 += perp * flake
		var gy := _ground_y(p2.x, p2.y) + lay_y
		var y := gy
		if t < 0.10:
			y = lerpf(start_w.y, gy, smoothstep(0.0, 0.10, t))
		elif t > 0.90:
			y = lerpf(gy, end_w.y, smoothstep(0.90, 1.0, t))
		pts[i] = Vector3(p2.x, y, p2.y)
	return pts


func _build_hose_tube_mesh(pts: PackedVector3Array, radius: float, hose_col: Color, coupling_col: Color, with_end_caps: bool) -> ArrayMesh:
	var n := pts.size()
	if n < 2:
		return ArrayMesh.new()
	var sides := 6
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var rings: Array[PackedVector3Array] = []
	var ring_cols: Array[Color] = []
	for i in range(n):
		var tang: Vector3
		if i == 0:
			tang = (pts[1] - pts[0]).normalized()
		elif i == n - 1:
			tang = (pts[n - 1] - pts[n - 2]).normalized()
		else:
			tang = (pts[i + 1] - pts[i - 1]).normalized()
		if tang.length_squared() < 0.001:
			tang = Vector3.FORWARD
		var up := Vector3.UP if absf(tang.y) < 0.95 else Vector3.RIGHT
		var side := tang.cross(up).normalized()
		var ortho := side.cross(tang).normalized()
		var is_coupling := with_end_caps and (i == 0 or i == n - 1)
		var r := radius * (1.35 if is_coupling else 1.0)
		var ring := PackedVector3Array()
		ring.resize(sides)
		for k in range(sides):
			var a := TAU * float(k) / float(sides)
			ring[k] = pts[i] + (side * cos(a) + ortho * sin(a)) * r
		rings.append(ring)
		ring_cols.append(coupling_col if is_coupling else hose_col)

	for i in range(n - 1):
		var r0 := rings[i]
		var r1 := rings[i + 1]
		var c0 := ring_cols[i]
		var c1 := ring_cols[i + 1]
		for k in range(sides):
			var kn := (k + 1) % sides
			st.set_color(c0); st.add_vertex(r0[k])
			st.set_color(c1); st.add_vertex(r1[k])
			st.set_color(c1); st.add_vertex(r1[kn])
			st.set_color(c0); st.add_vertex(r0[k])
			st.set_color(c1); st.add_vertex(r1[kn])
			st.set_color(c0); st.add_vertex(r0[kn])

	st.generate_normals()
	return st.commit()


func _activate_water_vfx(m: CrewMember) -> void:
	if _water_arc_mi == null or _water_mist_mm == null or m == null:
		return
	_fire_aim_pos = _resolve_fire_aim_pos()
	_stream_end = Vector3.INF
	_crew_water_t = CREW_WATER_TICK
	var tip := _nozzle_hand_world_pos(m)
	var delta := _fire_aim_pos - tip
	_water_arc_base_yaw = atan2(-delta.x, -delta.z)
	_fit_water_arc(tip, _fire_aim_pos)
	_water_arc_mi.transform = Transform3D(Basis(Vector3.UP, _water_arc_base_yaw), tip)
	_water_arc_mi.visible = true
	_water_mist_mm.position = _fire_aim_pos
	_water_mist_mm.visible = true


func _fit_water_arc(tip: Vector3, end: Vector3) -> void:
	## Rebuilds the stream mesh when its end has moved noticeably.
	var delta := end - tip
	var horiz_len := clampf(Vector2(delta.x, delta.z).length(), 2.0, 22.0)
	var dy := clampf(delta.y, -2.5, 6.5)
	if absf(horiz_len - _water_arc_built_len) > 0.35 or absf(dy - _water_arc_built_dy) > 0.25 or _water_arc_mi.mesh == null:
		_water_arc_built_len = horiz_len
		_water_arc_built_dy = dy
		_water_arc_mi.mesh = _build_water_arc_mesh(horiz_len, dy)


func _spray_fire(tip: Vector3, yaw: float, dt: float) -> void:
	## Puts Reyes's water on the fire at a reduced rate and finds out where it lands.
	_crew_water_t += dt
	if _crew_water_t < CREW_WATER_TICK:
		return
	var step := minf(_crew_water_t, 0.1)
	_crew_water_t = 0.0
	if not _structure_fire_burning():
		return
	var to := _fire_aim_pos - tip
	var d := maxf(Vector2(to.x, to.z).length(), 0.5)
	# Low launch angle that drops a stream of this pressure on the aim point
	var v2 := pow(FirePropagationEngine.stream_ballistics(CREW_STREAM_PSI).x, 2.0)
	var g := FirePropagationEngine.GRAVITY
	var disc := v2 * v2 - g * (g * d * d + 2.0 * to.y * v2)
	var rise := (v2 - sqrt(disc)) / (g * d) if disc > 0.0 else 0.7
	var aim_dir := Vector3(-sin(yaw), rise, -cos(yaw)).normalized()
	var res: Dictionary = _fire_engine.call("apply_water_stream", tip, aim_dir, step * CREW_WATER_RATE, CREW_STREAM_PSI, true)
	_stream_end = res["impact"] if bool(res.get("hit", false)) else Vector3.INF


func _arc_lift(horiz_len: float) -> float:
	return clampf(horiz_len * 0.11, 0.45, 1.85)


func _arc_point(horiz_len: float, dy: float, t: float) -> Vector3:
	return Vector3(0.0, dy * t + sin(t * PI) * _arc_lift(horiz_len), -horiz_len * t)


func _build_water_arc_mesh(horiz_len: float, dy: float) -> ArrayMesh:
	## Parabolic high-pressure 1.75" water stream mesh in local space along -Z (20 segments, 10 sides).
	var segs := 20
	var sides := 10
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var pts: Array[Vector3] = []
	for i in range(segs + 1):
		pts.append(_arc_point(horiz_len, dy, float(i) / float(segs)))

	var rings: Array[PackedVector3Array] = []
	var norms: Array[PackedVector3Array] = []
	for i in range(segs + 1):
		var t := float(i) / float(segs)
		var tang: Vector3 = (pts[mini(i + 1, segs)] - pts[maxi(i - 1, 0)]).normalized()
		var side := tang.cross(Vector3.UP).normalized()
		if side.length_squared() < 0.01:
			side = Vector3.RIGHT
		var ortho := side.cross(tang).normalized()
		var r := lerpf(0.022, 0.13, pow(t, 1.25))
		var ring := PackedVector3Array()
		var nring := PackedVector3Array()
		ring.resize(sides)
		nring.resize(sides)
		for k in range(sides):
			var a := TAU * float(k) / float(sides)
			var nrm := (side * cos(a) + ortho * sin(a)).normalized()
			ring[k] = pts[i] + nrm * r
			nring[k] = nrm
		rings.append(ring)
		norms.append(nring)

	for i in range(segs):
		var t0 := float(i) / float(segs)
		var t1 := float(i + 1) / float(segs)
		for k in range(sides):
			var kn := (k + 1) % sides
			var u0 := float(k) / float(sides)
			var u1 := float(k + 1) / float(sides)
			st.set_normal(norms[i][k]);      st.set_uv(Vector2(u0, t0)); st.add_vertex(rings[i][k])
			st.set_normal(norms[i + 1][k]);  st.set_uv(Vector2(u0, t1)); st.add_vertex(rings[i + 1][k])
			st.set_normal(norms[i + 1][kn]); st.set_uv(Vector2(u1, t1)); st.add_vertex(rings[i + 1][kn])
			st.set_normal(norms[i][k]);      st.set_uv(Vector2(u0, t0)); st.add_vertex(rings[i][k])
			st.set_normal(norms[i + 1][kn]); st.set_uv(Vector2(u1, t1)); st.add_vertex(rings[i + 1][kn])
			st.set_normal(norms[i][kn]);     st.set_uv(Vector2(u1, t0)); st.add_vertex(rings[i][kn])
	return st.commit()


func _update_water_vfx(dt: float) -> void:
	var nozzle := get_member("nozzle")
	if nozzle == null or nozzle.is_player_role or not _water_arc_mi.visible:
		return
	var tip := _nozzle_hand_world_pos(nozzle)
	var sweep := sin(_time * 1.35) * 0.11
	var pitch_bob := sin(_time * 2.1) * 0.04
	_spray_fire(tip, _water_arc_base_yaw + sweep, dt)
	_fit_water_arc(tip, _stream_end if _stream_end.is_finite() else _fire_aim_pos)
	var basis := Basis(Vector3.UP, _water_arc_base_yaw + sweep) * Basis(Vector3.RIGHT, pitch_bob)
	_water_arc_mi.transform = Transform3D(basis, tip)

	# Spray drifting off the outer stream, then mist/steam around the impact (zero allocations, 1 MultiMesh draw!)
	var mm := _water_mist_mm.multimesh
	if mm == null:
		return
	var impact := tip + basis * Vector3(0.0, _water_arc_built_dy, -_water_arc_built_len)
	_water_mist_mm.position = impact
	for i in range(MIST_ARC_COUNT):
		var fi := float(i)
		var life := fposmod(_time * 1.7 + fi * 0.618034, 1.0)
		var along := lerpf(0.65, 1.0, fposmod(fi / float(MIST_ARC_COUNT) + life * 0.12, 1.0))
		var drift := Vector3(sin(fi * 2.4) * 0.16, -0.22 * life + cos(fi * 1.7) * 0.06, 0.0) * (0.4 + life)
		var p := tip + basis * (_arc_point(_water_arc_built_len, _water_arc_built_dy, along) + drift) - impact
		mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * lerpf(0.16, 0.52, life)), p))
		mm.set_instance_custom_data(i, Color(1.0, 1.0, 1.0, sin(life * PI) * 0.6))
	for i in range(MIST_ARC_COUNT, MIST_POOL_COUNT):
		var fi := float(i)
		var life := fposmod(_time * 0.92 + fi / float(MIST_POOL_COUNT - MIST_ARC_COUNT), 1.0)
		var ang := fi * 2.399963 + _time * 0.4
		var spread := (0.28 + life * 1.65)
		var local_p := Vector3(cos(ang) * spread * 0.85, life * 2.15 - 0.25, sin(ang) * spread * 0.85)
		var sz := lerpf(0.45, 1.85, life)
		var alpha := sin(life * PI)
		mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * sz), local_p))
		mm.set_instance_custom_data(i, Color(1.0, 1.0, 1.0, alpha))


func _hide_attack_hose_and_water() -> void:
	attack_water_flowing = false
	_attack_hose_last_tip = Vector3.INF
	if _attack_hose_mi != null:
		_attack_hose_mi.visible = false
	if _water_arc_mi != null:
		_water_arc_mi.visible = false
	if _water_mist_mm != null:
		_water_mist_mm.visible = false


# --- Procedural Animation (Idle Breathing, Stride, Seated Cab, Fireground & AMR Gestures) -----------------------

func _pose_torso(m: CrewMember, rot: Vector3) -> void:
	## The hero coat is one rigid piece under Chest: bending at the chest joint opens a gap at the hem, so bend the spine.
	if m.is_hero_rig and m.spine != null:
		m.spine.rotation = rot
		if m.chest != null:
			m.chest.rotation = Vector3.ZERO
	elif m.chest != null:
		m.chest.rotation = rot


func _animate_member(m: CrewMember, _dt: float) -> void:
	_update_contact_ao(m)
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
		_pose_torso(m, Vector3(0.05 + breathe * 0.012, 0.0, 0.0))
		if m.hip_l != null: m.hip_l.rotation = Vector3(1.42, 0.0, -0.05)
		if m.hip_r != null: m.hip_r.rotation = Vector3(1.42, 0.0,  0.05)
		if m.knee_l != null: m.knee_l.rotation = Vector3(-1.42, 0.0, 0.0)
		if m.knee_r != null: m.knee_r.rotation = Vector3(-1.42, 0.0, 0.0)
		if m.role == "driver":
			if m.shoulder_l != null: m.shoulder_l.rotation = Vector3(0.95, 0.0, -0.14)
			if m.shoulder_r != null: m.shoulder_r.rotation = Vector3(0.95, 0.0,  0.14)
			if m.elbow_l != null: m.elbow_l.rotation = Vector3(0.55, 0.0, 0.0)
			if m.elbow_r != null: m.elbow_r.rotation = Vector3(0.55, 0.0, 0.0)
		else:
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

	var pelvis_y := m.pelvis_rest_y + absf(sl) * (0.032 if jog else 0.018) * gait
	var pelvis_rot := Vector3(-0.06 * gait if jog else 0.0, sl * 0.05 * gait, cl * 0.015 * gait)
	var chest_rot := Vector3(breathe * 0.016, -sl * 0.04 * gait, 0.0)
	var hip_l_rot := Vector3(sl * leg_amp, 0.0, 0.0)
	var hip_r_rot := Vector3(-sl * leg_amp, 0.0, 0.0)
	var knee_l_rot := Vector3(-(0.04 * gait + knee_amp * pow(maxf(cl, 0.0), 1.4)), 0.0, 0.0)
	var knee_r_rot := Vector3(-(0.04 * gait + knee_amp * pow(maxf(-cl, 0.0), 1.4)), 0.0, 0.0)

	var arm_l := -sl * (0.58 if jog else 0.36) * gait + breathe * 0.015
	var arm_r := sl * (0.58 if jog else 0.36) * gait - breathe * 0.015
	var el_l := lerpf(0.16, 1.25 if jog else 0.35, gait)
	var el_r := lerpf(0.16, 1.25 if jog else 0.35, gait)
	var arm_lz := -0.06
	var arm_rz := 0.06
	var head_p := breathe * 0.02
	var head_y := sin(t * 0.55) * 0.24 * (1.0 - gait * 0.6)

	# Pulling attack line while advancing (FF Reyes)
	if m.state == CrewState.ON_SCENE_MOVE and m.role == "nozzle" and _is_fire_call(active_call):
		arm_r = 0.76
		el_r = 0.92
		arm_rz = -0.08
		chest_rot.x = -0.10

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
				# Capt. Lindholm: corner pause / command radio lapel mic posture scanning eaves & smoke!
				arm_r = 1.15
				el_r = 1.72
				arm_rz = -0.22
				arm_l = 0.38 + sin(t * 1.6) * 0.08
				el_l = 0.65
				head_p = 0.10 + sin(t * 1.1) * 0.08
				head_y = sin(t * 1.05) * 0.48
			"chief_c4":
				# Chief Vance: gesturing actively over Chief C4's open tactical whiteboard!
				var write_wave := sin(t * 2.8)
				var glance_scene := smoothstep(0.45, 0.85, sin(t * 0.65))
				arm_r = 0.95 + write_wave * 0.18
				el_r = 0.95 + cos(t * 2.8) * 0.22
				arm_rz = -0.12 + sin(t * 1.4) * 0.18
				arm_l = 0.78
				el_l = 1.38
				arm_lz = 0.14
				chest_rot = Vector3(-0.08, sin(t * 0.8) * 0.12, 0.0)
				head_p = lerpf(-0.18, 0.06, glance_scene)
				head_y = lerpf(sin(t * 1.4) * 0.18, 0.48, glance_scene)
			"driver":
				# Eng. Cole: operating Engine 9 exterior stainless pump panel valves & throttle
				arm_l = 0.82 + sin(t * 2.2) * 0.08
				arm_r = 0.92 + cos(t * 2.8) * 0.10
				el_l = 0.75
				el_r = 0.88
				head_p = -0.08
				head_y = sin(t * 1.2) * 0.22
			"nozzle":
				if _is_fire_call(active_call):
					# FF Reyes: wide firefighter nozzle crouch braced against 150 GPM hose reaction!
					var recoil := sin(t * 22.0) * 0.014
					var crouch_drop := 0.22
					if m.pelvis != null:
						pelvis_y = m.pelvis_rest_y - crouch_drop
						pelvis_rot = Vector3(-0.14, 0.12, 0.0)
					else:
						m.vis_root.position.y = -crouch_drop
					chest_rot = Vector3(-0.18 + recoil, -0.08, 0.0)
					hip_l_rot = Vector3(0.68, 0.0, -0.22)
					hip_r_rot = Vector3(0.32, 0.0,  0.22)
					knee_l_rot = Vector3(-0.92, 0.0, 0.0)
					knee_r_rot = Vector3(-0.62, 0.0, 0.0)
					arm_l = 0.96 + recoil * 1.4
					arm_r = 0.82 - recoil * 1.4
					el_l = 0.78
					el_r = 1.04
					arm_lz = 0.18
					arm_rz = -0.14
					head_p = 0.12
					head_y = sin(t * 1.35) * 0.16
				else:
					arm_l = 0.72
					arm_r = 0.68
					el_l = 0.95
					el_r = 0.88
					head_y = sin(t * 0.8) * 0.16
			"hydrant":
				if m.tactical_stage == 1:
					# FF Brooks: kneeling at hydrant cranking hydrant wrench for 2.5 s!
					var kneel_drop := 0.38
					if m.pelvis != null:
						pelvis_y = m.pelvis_rest_y - kneel_drop
						pelvis_rot = Vector3(-0.18, 0.0, 0.0)
					else:
						m.vis_root.position.y = -kneel_drop
					chest_rot = Vector3(-0.24, sin(t * 5.6) * 0.12, 0.0)
					hip_l_rot = Vector3(1.18, 0.0, -0.10)
					knee_l_rot = Vector3(-1.32, 0.0, 0.0)
					hip_r_rot = Vector3(0.30, 0.0, 0.10)
					knee_r_rot = Vector3(-1.48, 0.0, 0.0)
					var crank := sin(t * 5.6) * 0.32
					arm_l = 0.88 + crank
					arm_r = 0.88 - crank
					el_l = 0.92 + cos(t * 5.6) * 0.18
					el_r = 0.92 - cos(t * 5.6) * 0.18
					arm_lz = 0.14
					arm_rz = -0.14
					head_p = -0.28
				else:
					# Secured hydrant valve ready posture
					arm_l = 0.52
					arm_r = 0.60 + sin(t * 2.2) * 0.06
					el_l = 0.72
					el_r = 0.82
					head_p = -0.14
					head_y = sin(t * 0.9) * 0.28

	if m.pelvis != null:
		m.pelvis.position.y = pelvis_y
		m.pelvis.rotation = pelvis_rot
	_pose_torso(m, chest_rot)
	if m.hip_l != null: m.hip_l.rotation = hip_l_rot
	if m.hip_r != null: m.hip_r.rotation = hip_r_rot
	if m.knee_l != null: m.knee_l.rotation = knee_l_rot
	if m.knee_r != null: m.knee_r.rotation = knee_r_rot
	if m.shoulder_l != null: m.shoulder_l.rotation = Vector3(arm_l, 0.0, arm_lz)
	if m.shoulder_r != null: m.shoulder_r.rotation = Vector3(arm_r, 0.0, arm_rz)
	if m.elbow_l != null: m.elbow_l.rotation = Vector3(el_l, 0.0, 0.0)
	if m.elbow_r != null: m.elbow_r.rotation = Vector3(el_r, 0.0, 0.0)
	if m.head != null: m.head.rotation = Vector3(head_p, head_y, 0.0)


func _animate_amr_medic(m: CrewMember, _dt: float) -> void:
	## Procedural Skeleton3D animation for AMR Paramedics: brisk stride -> kneeling patient care
	## (BVM ventilation on overdose, CPR compressions / assessment on cardiac/medical, trauma exam on MVC).
	if m.skel == null:
		return
	_update_contact_ao(m)
	var sk := m.skel
	var t := _time + m.mood
	var gait := clampf(m.cur_speed / maxf(m.move_speed, 0.5), 0.0, 1.0)
	var sl := sin(m.phase)
	var cl := cos(m.phase)

	if m.state == CrewState.ON_SCENE_WORK:
		# Kneeling beside patient performing active EMS treatment
		var ct := _call_type()
		sk.set_bone_pose_position(AMRBone.PELVIS, Vector3(0.0, 0.48, 0.0))
		sk.set_bone_pose_rotation(AMRBone.PELVIS, Quaternion.from_euler(Vector3(-0.18, 0.0, 0.0)))
		sk.set_bone_pose_rotation(AMRBone.HIP_L, Quaternion.from_euler(Vector3(1.12, 0.0, -0.10)))
		sk.set_bone_pose_rotation(AMRBone.KNEE_L, Quaternion.from_euler(Vector3(-1.38, 0.0, 0.0)))
		sk.set_bone_pose_rotation(AMRBone.HIP_R, Quaternion.from_euler(Vector3(0.32, 0.0, 0.10)))
		sk.set_bone_pose_rotation(AMRBone.KNEE_R, Quaternion.from_euler(Vector3(-1.52, 0.0, 0.0)))

		if m.amr_role_idx == 0:
			if ct == "medical_overdose":
				# Lead Medic: BVM ventilation (left hand sealing airway mask, right hand rhythmic bag squeeze!)
				var squeeze := pow(maxf(sin(t * 2.5), 0.0), 1.6)
				sk.set_bone_pose_rotation(AMRBone.CHEST, Quaternion.from_euler(Vector3(-0.42 - squeeze * 0.05, 0.0, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.HEAD, Quaternion.from_euler(Vector3(-0.34, sin(t * 0.9) * 0.12, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.SHOULDER_L, Quaternion.from_euler(Vector3(0.95, 0.0, 0.16)))
				sk.set_bone_pose_rotation(AMRBone.ELBOW_L, Quaternion.from_euler(Vector3(0.62, 0.0, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.SHOULDER_R, Quaternion.from_euler(Vector3(1.02 + squeeze * 0.16, 0.0, -0.18)))
				sk.set_bone_pose_rotation(AMRBone.ELBOW_R, Quaternion.from_euler(Vector3(0.68 + squeeze * 0.34, 0.0, 0.0)))
			elif ct == "medical":
				# Lead Medic: rhythmic CPR / chest compressions (~105/min)
				var pump := sin(t * 10.8) * 0.5 + 0.5
				sk.set_bone_pose_rotation(AMRBone.CHEST, Quaternion.from_euler(Vector3(-0.48 - pump * 0.12, 0.0, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.HEAD, Quaternion.from_euler(Vector3(-0.38, 0.0, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.SHOULDER_L, Quaternion.from_euler(Vector3(1.12 + pump * 0.12, 0.0, 0.24)))
				sk.set_bone_pose_rotation(AMRBone.SHOULDER_R, Quaternion.from_euler(Vector3(1.12 + pump * 0.12, 0.0, -0.24)))
				sk.set_bone_pose_rotation(AMRBone.ELBOW_L, Quaternion.from_euler(Vector3(0.18, 0.0, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.ELBOW_R, Quaternion.from_euler(Vector3(0.18, 0.0, 0.0)))
			else:
				# Lead Medic: trauma c-spine & airway stabilization on MVC / car-into-building
				var check := sin(t * 2.2) * 0.10
				sk.set_bone_pose_rotation(AMRBone.CHEST, Quaternion.from_euler(Vector3(-0.40, check * 0.4, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.HEAD, Quaternion.from_euler(Vector3(-0.34, sin(t * 1.1) * 0.16, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.SHOULDER_L, Quaternion.from_euler(Vector3(0.92 + check, 0.0, 0.16)))
				sk.set_bone_pose_rotation(AMRBone.SHOULDER_R, Quaternion.from_euler(Vector3(0.96 - check, 0.0, -0.16)))
				sk.set_bone_pose_rotation(AMRBone.ELBOW_L, Quaternion.from_euler(Vector3(0.55, 0.0, 0.0)))
				sk.set_bone_pose_rotation(AMRBone.ELBOW_R, Quaternion.from_euler(Vector3(0.60, 0.0, 0.0)))
		else:
			# Partner Medic: checking carotid/radial pulse, IV access & Lifepak vitals monitor
			var reach := sin(t * 1.8) * 0.14
			sk.set_bone_pose_rotation(AMRBone.CHEST, Quaternion.from_euler(Vector3(-0.36, -0.08 + reach * 0.3, 0.0)))
			sk.set_bone_pose_rotation(AMRBone.HEAD, Quaternion.from_euler(Vector3(-0.28, sin(t * 1.2) * 0.25, 0.0)))
			sk.set_bone_pose_rotation(AMRBone.SHOULDER_L, Quaternion.from_euler(Vector3(0.84 + reach, 0.0, 0.12)))
			sk.set_bone_pose_rotation(AMRBone.SHOULDER_R, Quaternion.from_euler(Vector3(0.90 - reach, 0.0, -0.14)))
			sk.set_bone_pose_rotation(AMRBone.ELBOW_L, Quaternion.from_euler(Vector3(0.68, 0.0, 0.0)))
			sk.set_bone_pose_rotation(AMRBone.ELBOW_R, Quaternion.from_euler(Vector3(0.82, 0.0, 0.0)))
		return

	# Walking smoothly from AMR Medic 309 to patient
	var bob := absf(sl) * 0.022 * gait
	sk.set_bone_pose_position(AMRBone.PELVIS, Vector3(0.0, 0.90 + bob, 0.0))
	sk.set_bone_pose_rotation(AMRBone.PELVIS, Quaternion.from_euler(Vector3(0.0, sl * 0.05 * gait, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.CHEST, Quaternion.from_euler(Vector3(sin(t * 2.0) * 0.015, -sl * 0.04 * gait, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.HEAD, Quaternion.from_euler(Vector3(0.0, sin(t * 0.8) * 0.14, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.HIP_L, Quaternion.from_euler(Vector3(sl * 0.52 * gait, 0.0, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.HIP_R, Quaternion.from_euler(Vector3(-sl * 0.52 * gait, 0.0, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.KNEE_L, Quaternion.from_euler(Vector3(-(0.05 * gait + 0.78 * gait * pow(maxf(cl, 0.0), 1.4)), 0.0, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.KNEE_R, Quaternion.from_euler(Vector3(-(0.05 * gait + 0.78 * gait * pow(maxf(-cl, 0.0), 1.4)), 0.0, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.SHOULDER_L, Quaternion.from_euler(Vector3(-sl * 0.40 * gait, 0.0, -0.05)))
	sk.set_bone_pose_rotation(AMRBone.SHOULDER_R, Quaternion.from_euler(Vector3(sl * 0.40 * gait, 0.0, 0.05)))
	sk.set_bone_pose_rotation(AMRBone.ELBOW_L, Quaternion.from_euler(Vector3(lerpf(0.18, 0.52, gait), 0.0, 0.0)))
	sk.set_bone_pose_rotation(AMRBone.ELBOW_R, Quaternion.from_euler(Vector3(lerpf(0.18, 0.52, gait), 0.0, 0.0)))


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
	## Finds the closest visible, on-foot PF&R crewmate, Battalion Chief C4, or deployed AMR Paramedic.
	var best: CrewMember = null
	var best_d2 := max_dist * max_dist
	var best_pos := Vector3.ZERO
	var all_candidates: Array[CrewMember] = []
	all_candidates.append_array(members)
	if _amr_deployed:
		all_candidates.append_array(amr_medics)
	for m in all_candidates:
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
	## Turns nearest crewmate toward the player and displays role/scene-specific PF&R/AMR dialogue via 3D speech bubble.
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
	_show_crew_bubble(m, line, BUBBLE_DURATION)

	return {
		"did": "talked",
		"role": m.role,
		"name": m.crew_name,
		"line": line,
	}


func _pick_crew_dialogue(m: CrewMember) -> String:
	var on_scene := _on_scene_deployed or m.prev_state == CrewState.ON_SCENE_MOVE or m.prev_state == CrewState.ON_SCENE_WORK
	var call_nm := str(active_call.get("name", active_call.get("address", "the incident")))
	var lines: Array[String] = []
	if m.is_amr_medic:
		lines = [
			"AMR Medic 309: Thanks for the quick scene security, Engine 9 — airway's patent and vitals are up!",
			"AMR Medic 309: Packaging patient for transport to Providence Portland Medical Center!",
		]
	elif on_scene:
		match m.role:
			"officer":
				if sizeup_360_complete:
					lines = [
						"Capt. Lindholm: 360 complete — heavy smoke Alpha/Bravo side, Engine 9 Command established!",
						"Capt. Lindholm: Primary search & fire attack on %s — watch overhead power lines!" % call_nm,
					]
				else:
					lines = [
						"Capt. Lindholm: Finishing my 360 perimeter walk — standby for Bravo/Charlie report!",
						"Capt. Lindholm: Pull the 200ft red crosslay and standby on Alpha side!",
					]
			"hydrant":
				var h_dist := int(round(_e9_world_pos().distance_to(_hydrant_cache_pos))) if _hydrant_cache_valid else 35
				if hydrant_supply_active:
					lines = [
						"FF Brooks (Hydrant): 5-inch supply line's charged from the plug — Engine 9 has positive water!",
						"FF Brooks (Hydrant): Hydrant valve's wide open at 65 PSI static — standing by on the plug!",
					]
				else:
					lines = [
						"FF Brooks (Hydrant): Plug's %d m out — wrenching the stem open now for 5-inch supply!" % h_dist,
					]
			"driver":
				lines = [
					"Eng. Cole (Driver): Pump engaged at 125 PSI, preconnect #1 is charged!",
					"Eng. Cole (Driver): Tank-to-pump open at 500 gal — switching smoothly onto Brooks's hydrant supply!",
				]
			"nozzle":
				if attack_water_flowing:
					lines = [
						"FF Reyes (Nozzle): Water's on the fire! Knocking down the Alpha side flames — back me up!",
						"FF Reyes (Nozzle): Holding 150 GPM on the 1-3/4\" red preconnect — steam's lifting!",
					]
				else:
					lines = [
						"FF Reyes (Nozzle): Pulling the 1-3/4\" red preconnect into position — bleed the air and let's push in!",
					]
			"chief_c4":
				lines = [
					"Chief Vance (C4): Battalion 4 has Command at the C4 board — keep crews on air!",
					"Chief Vance (C4): Command established on %s — give me a CAN report when you make entry!" % call_nm,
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
