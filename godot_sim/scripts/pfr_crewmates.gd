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
##       * AMR Paramedics (the same sculpted rig in navy EMS uniform with hi-vis stripes + nitrile gloves, no helmet or air pack):
##           - Auto-deploy on medical / medical_overdose / mvc / car_into_building calls from AMR Medic 309
##             to kneel beside the scene patient with CPR / BVM / trauma assessment animation!
##   - Dynamic 4-Seat Role Alignment via set_player_role("driver"|"officer"|"nozzle"|"hydrant"):
##     hides the player's chosen role twin so you never collide with yourself while the other 3
##     Engine 9 crewmates fill the remaining seats and execute their fireground assignments!
##   - V11/V12 Budget: shadowless crew & props, 85 m cull distance, <= +6 draw calls max on active scene,
##     terrain-grounded via world_data, 0 wall clipping via building OBB pushout & asphalt clearance.
##   - V15: every one of the seven is a FirefighterCharacterAAA (hero_firefighter_pfr.glb), the player's own rig: planted-foot gait,
##     breathing, nozzle stance. This script adds what only the crew does: weight shifts, talking hands, radio, pump panel,
##     hydrant wrench, patient care and the cab seats. See "Crew poses".
##   - V17: seven sculpted faces (pfr_crew_heads_v17.glb) and eyes that go to the fire, the eaves, each other and you. See _attention().
##   - V13 Incident Command orders: execute_command_order() overrides a crewmate at any time, before arrival
##     or mid-scene. An order holds until the next order, a new or cleared call, or Engine 9 driving off.

signal crew_action_report(role_name: String, message: String)
signal rit_contact_made(pos: Vector3, rescuers: int)
signal crew_radio_callout(speaker: String, message: String)
signal victim_handoff_received(victim_name: String, vitals: Dictionary)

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

const UNIFORM_GLB := "res://assets_v4/pfr_station_uniform_kit.glb"     # Same joints as the hero rig
const CREW_HEADS_GLB := "res://assets_v4/pfr_crew_heads_v17.glb"       # Head_<role>, each authored around the rig's Head joint
## Multiplies the hero rig's face, so the crew are not seven twins. Only while CREW_HEADS_GLB is missing: its faces are painted.
const SKIN_TINTS := {"driver": Color(0.80, 0.70, 0.64), "officer": Color(1.0, 0.98, 0.96), "nozzle": Color(0.94, 0.84, 0.76), "hydrant": Color(0.66, 0.54, 0.47),
	"chief_c4": Color(1.0, 0.93, 0.90), "amr_lead": Color(0.98, 0.92, 0.86), "amr_partner": Color(0.76, 0.64, 0.56)}
const NO_REACH := Vector3.INF            # This arm is left to the rig's own swing
# Gloves at rest, in the body's own space: feet on Y = 0, facing -Z. Mirrored for the left.
const PALM_HIP := Vector3(0.262, 1.02, -0.03)
const PALM_STRAP := Vector3(0.135, 1.30, -0.215)
const PALM_MIC := Vector3(0.085, 1.385, -0.225)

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
const CHOCK_SPOT_LOCAL := Vector3(-1.62, 0.0, 2.35)      # Beside A171 left-rear dual tire for setting wheel chocks
const CHOCK_KNEEL_DURATION := 2.2                        # Seconds Eng. Cole kneels to set fore & aft yellow wheel chocks
const PUMP_MONITOR_INTERVAL := 2.0                       # Seconds between live A171 pump/hydrant pressure checks
const BACKUP_DIST_MIN := 1.5                             # Back-Up FF standoff window behind nozzleman (1.5 - 2.5 m)
const BACKUP_DIST_TARGET := 2.0
const BACKUP_DIST_MAX := 2.5
const BACKUP_MAX_RANGE_M := 62.0
const COLLAPSE_ZONE_FACTOR := 1.5                        # NFPA 1500 / PF&R 1.5x building wall-height standoff
const CHIEF_MIN_STANDOFF_M := 16.0                       # Minimum upwind Battalion Chief C4 Command Post standoff
const STEAMER_INTAKE_LOCAL := Vector3(-1.24, 0.96, -1.00)
const CROSSLAY_PORT_LOCAL := Vector3(-1.190, 1.900, -1.215)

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

# V17 Attention
const FACE_FULL_DIST := 45.0             # Beyond this, eyes & blinks are worked out FACE_FAR_HZ times a second
const FACE_FAR_HZ := 10.0
const NOTICE_DIST := 8.0                 # Someone walking up from this near gets a look
const NOTICE_HOLD := 2.4
const PEER_DIST := 7.0
const EYE_HEIGHT := 1.62

# V13-B1 Incident Command orders
const COMMAND_ORDERS := ["hydrant", "attack_line", "sizeup_search", "amr_triage", "regroup"]
const ROLE_SPEAKERS := {"driver": "Eng. Cole", "officer": "Capt. Lindholm", "nozzle": "FF Reyes", "hydrant": "FF Brooks"}
const ORDER_RUN_BOOST := 1.22            # An ordered crewmate runs this much faster than the usual fireground pace
const HYDRANT_MAX_LAY := 300.0           # About 1000 ft of 5" in the hose bed
const HYDRANT_PICK_RADIUS := 12.0        # Aim within this of a plug to choose it over the nearest one
const PRECONNECT_REACH := 58.0           # 200 ft crosslay
const STREAM_REACH := 22.0
const SIZEUP_MAX_DIST := 150.0
const PATIENT_SEARCH_RADIUS := 120.0
const AMR_RELEASE_DIST := 250.0
const OBB_BUCKET := 64.0
const ROUTE_CELL := 1.5
const ROUTE_MARGIN := 30.0               # Room around a run to find a way past buildings
const ROUTE_CLEARANCE := 1.2
const WALK_CLEARANCE := 0.92
## Station 9 is not in the building index: [center, half, yaw, radius]
const STATION_OBBS := [
	[Vector2(-7.2, -7.35), Vector2(10.1, 6.25), 0.0, 11.9],
	[Vector2(-11.1, 3.6), Vector2(14.0, 4.5), 0.0, 14.8],
]
const STATION_BAY := Rect2(-17.3, -13.6, 20.2, 12.5)
const BAY_EXIT := [Vector2(-16.6, -6.25), Vector2(-18.9, -6.55)]   # Out of Bay 1 beside the parked rig

enum CrewState { STATION_IDLE, SEATED, ON_SCENE_MOVE, ON_SCENE_WORK, TALKING, RIT_RESCUE }

# V15F RIT (Rapid Intervention Team) & Reading Smoke constants
const RIT_SPEED_OUTSIDE := 4.8           # Rapid exterior sprint toward MAYDAY / PASS alarm (m/s)
const RIT_SPEED_INSIDE := 3.0            # Controlled interior advance through smoke/structure (m/s)
const RIT_CONTACT_RADIUS := 2.6          # Contact & transfill air connection distance (m)
const RIT_ENTRY_SWING_DIST := 6.0        # Distance from doorway/building wall to swing forcible-entry irons
const RIT_TELEPORT_CATCHUP_DIST := 140.0 # Stage nearby if player triggered MAYDAY across town from Station 9
const SMOKE_BACKDRAFT_RADIUS := 24.0     # Crew within this range of fire_center retreat on BACKDRAFT_INRUSH
const SMOKE_CAUTION_RADIUS := 28.0       # Exterior Engine 9 defensive caution range on VENT_LIMITED_PUMPING
const SMOKE_EAVES_RADIUS := 48.0         # Chief/Officer roof & eaves tracking range
const SMOKE_RETREAT_MIN := 5.5
const SMOKE_RETREAT_TARGET := 6.6        # Clean 5-8 m retreat out of doorway flow path
const SMOKE_RETREAT_MAX := 7.8
const SMOKE_RETREAT_SPEED := 3.9
const SMOKE_DEFENSIVE_STANDOFF := 10.5

# Bones of a person baked by bake_person()
enum AMRBone { PELVIS, CHEST, HEAD, HIP_L, KNEE_L, HIP_R, KNEE_R, SHOULDER_L, ELBOW_L, SHOULDER_R, ELBOW_R, PROP }

const PERSON_GLB := "res://assets_v4/anim_pedestrian_casual.glb"
## Joints of the pedestrian model as [bone, parent, offset]. Everyone baked from it shares this skeleton.
const PERSON_BONES := [
	["Pelvis",    -1, Vector3(0.0, 0.90, 0.0)],
	["Chest",      0, Vector3(0.0, 0.16, 0.0)],
	["Head",       1, Vector3(0.0, 0.41, 0.008)],
	["HipL",       0, Vector3(-0.088, -0.02, 0.0)],
	["KneeL",      3, Vector3(0.0, -0.42, 0.0)],
	["HipR",       0, Vector3(0.088, -0.02, 0.0)],
	["KneeR",      5, Vector3(0.0, -0.42, 0.0)],
	["ShoulderL",  1, Vector3(-0.205, 0.34, 0.006)],
	["ElbowL",     7, Vector3(0.0, -0.275, 0.0)],
	["ShoulderR",  1, Vector3(0.205, 0.34, 0.006)],
	["ElbowR",     9, Vector3(0.0, -0.275, 0.0)],
	["Prop",      10, Vector3(-0.015, -0.30, -0.055)],
]
const PERSON_PARTS := {"Arm_L": 7, "Forearm_L": 8, "Arm_R": 9, "Forearm_R": 10, "Head": 2, "Hair_Short": 2, "Leg_L": 3, "Shin_L": 4, "Leg_R": 5, "Shin_R": 6, "Body": -1}
const PERSON_SHIN := 0.46                # Knee to sole

# AMR patient care
const COT_HALF := Vector2(0.33, 1.02)    # Stryker frame, wheels and rails included
const COT_CLEAR := 0.75                  # Medics stay this far outside it
const COT_MATTRESS_Y := 0.80
const COT_SEARCH := 8.0
const CARE_CHECK_S := 0.5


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
	var care_w: float = 0.0               # 0 upright & walking .. 1 down at the patient

	var body: AnimatableBody3D
	var vis_root: Node3D
	var model_root: Node3D
	var bubble_label: Label3D
	var contact_ao: MeshInstance3D
	var rig: FirefighterCharacterAAA
	var wrench: MeshInstance3D            # Hydrant wrench / bag-valve mask / wheel chock, drawn only while in use
	var bvm: MeshInstance3D
	var chock_prop: MeshInstance3D

	# Joints of the rig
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

	# Pose state
	var anim_dt: float = 0.0              # Time since the rig was last posed (far crewmates skip ticks)
	var anim_tick: int = 0
	var face_dt: float = 0.0              # The same for what the face does, see _face_due()
	var watch_at: Vector3 = Vector3.INF   # Last answer of _attention()
	var prev_pos: Vector3 = Vector3.INF
	var player_near: bool = false         # Has already noticed the player who is standing here
	var notice_t: float = 0.0
	var still_w: float = 0.0              # 1 once standing at ease
	var kneel_w: float = 0.0
	var palm_w: PackedFloat32Array = [0.0, 0.0]
	var palm: PackedVector3Array = [Vector3.ZERO, Vector3.ZERO]
	var pole: PackedVector3Array = [Vector3.ZERO, Vector3.ZERO]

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
	var route: Array[Vector3] = []        # Corners still to pass before target_pos (command orders)

	# V15F RIT Rescue & Reading Smoke state
	var rit_slot: int = -1                # 0 = lead (Officer/Halligan), 1 = partner (FF/Fire Axe), -1 = not RIT
	var rit_tool_id: String = ""          # "halligan" or "fire_axe" carried on RIT advance
	var rit_entry_swung: bool = false     # True once forcible-entry posture triggered near doorway/building
	var rit_entry_timer: float = 0.0      # Seconds holding forcible-entry swing/ready posture
	var smoke_stance: String = ""         # "", "backdraft_retreat", "defensive_caution", "track_eaves", "overhaul_ready"
	var smoke_retreat_active: bool = false
	var smoke_retreat_target: Vector3 = Vector3.ZERO
	var smoke_crouching: bool = false

	# Back-Up Firefighter & Company Role tactical state
	var backup_active: bool = false
	var backup_target_role: String = ""   # "player" or "nozzle"
	var backup_corner_pos: Vector3 = Vector3.INF
	var backup_braced: bool = false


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
var wheel_chocks_set: bool = false
var backup_ff_active: bool = false
var backup_ff_role: String = ""
var backup_nozzle_relief_mult: float = 1.0
var sizeup_360_report: Dictionary = {}
var chief_command_post_standoff_m: float = 0.0
var amr_rehab_active: bool = false
var amr_last_handoff_vitals: Dictionary = {}

# V15F RIT Rescue & Reading Smoke live state
var rit_active: bool = false
var rit_target: Vector3 = Vector3.ZERO
var rit_contact_established: bool = false
var rit_lunar_ctx: Dictionary = {}
var rit_rescuer_roles: Array[String] = []

var _smoke_posture: String = ""
var _smoke_fire_center: Vector3 = Vector3.ZERO
var _smoke_last_announced_posture: String = ""

var _is_setup: bool = false
var _time: float = 0.0
var _parked_on_scene_t: float = 0.0
var _on_scene_deployed: bool = false
var _cam_pos: Vector3 = Vector3.INF
var _override_mats: Dictionary = {}      # Helmet, shield & skin materials shared between rigs
var _medic_meshes: Dictionary = {}       # joint name -> EMS uniform mesh
var _crew_heads: Node = null             # CREW_HEADS_GLB, kept only while the crew is being built
var _crew_heads_tried: bool = false
var _c4_station_xz: Vector2 = STATION_IDLE_SPOTS["chief_c4"][0]
var _hydrant_cache_pos: Vector3 = Vector3.ZERO
var _hydrant_cache_valid: bool = false

# Spatial building & roadway cache (loaded once lazily on first call, sliced to 95 m around call)
var _all_obbs_loaded: bool = false
var _obb_buckets: Dictionary = {}        # Vector2i cell of OBB_BUCKET metres -> OBBs touching it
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
var _amr_deployed: bool = false
var _amr_patient_pos: Vector3 = Vector3.ZERO
var _amr_cot: Transform3D = Transform3D.IDENTITY
var _amr_cot_near: bool = false
var _amr_at_cot: bool = false            # Working over the stretcher instead of the ground
var _amr_patient_here: bool = true       # False while the cot is still waiting for its patient
var _amr_lying: Transform3D            # The patient, +Z toward the head
var _amr_lying_known: bool = false
var _amr_head_right: bool = false      # Which hand of the working medics the patient's head is at
var _amr_check_t: float = 0.0
var _ems_ctrl: Node = null

# Cached optional sibling nodes for PF&R company tactics (discovered lazily, zero coupling to main.gd)
var _pump_panel_ref: Node = null
var _scene_safety_ref: Node = null
var _weather_ctrl_ref: Node = null
var _ics_orders_ref: Node = null
var _roof_sounding_ref: Node = null
var _hose_sys_ref: Node = null
var _victim_rescue_ref: Node = null
var _pump_monitor_t: float = 0.0
var _pump_hydrant_logged: bool = false
var _pump_low_tank_warned: bool = false
var _pump_cavitation_warned: bool = false
var _amr_handoff_pos: Vector3 = Vector3.INF
var _amr_handoff_vitals: Dictionary = {}
var _amr_handoff_name: String = ""

# V13-B1 Incident Command orders
var _orders: Dictionary = {}             # role (or "amr") -> {"id", "target", "started"}
var _last_order: String = ""
var _attack_target: Vector3 = Vector3.INF   # Commanded aim point; INF = the call's own fire
var _attack_dry: bool = false            # Line stretched, but nothing within reach of the stream
var _amr_curbside: bool = false          # Triage staged with no patient there yet
var _clear_zones: Array[Rect2] = []      # Areas whose buildings are already in _call_obbs


func setup(wd: WorldData, e9: Node3D, player_node: Node3D = null) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "PFR_Crewmates_Controller"
	world_data = wd
	engine9_ref = e9
	player_ref = player_node
	_build_tactical_fx_pool()
	_spawn_all_crewmates()
	_spawn_amr_medics()
	_release_crew_heads()
	set_player_role(player_role)
	_ensure_building_index()                  # At boot, so the first dispatch or order does not hitch
	print("[PFRCrewmatesController] Spawned %d PF&R crew (%s): 3 Yellow / 1 Red / 1 White C4 + %d AMR Medics | Player role: %s" % [
		members.size(), "fallback rig" if members[0].rig.using_fallback else FirefighterCharacterAAA.GLB_PATH.get_file(), amr_medics.size(), player_role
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
			if _orders.has(m.role):
				_drop_order(m)
			if m.state == CrewState.RIT_RESCUE:
				_clear_member_rit(m)
				rit_rescuer_roles.erase(m.role)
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
				if _on_scene_deployed and not active_call.is_empty() and not _orders.has(m.role):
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
	_clear_zones.clear()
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
		"last_order": _last_order,
		"active_orders": _active_order_ids(),
		"rit_active": rit_active,
		"rit_contact_established": rit_contact_established,
		"rit_target": rit_target,
		"rit_rescuers": rit_rescuer_roles.duplicate(),
		"smoke_posture": _smoke_posture,
		"wheel_chocks_set": wheel_chocks_set,
		"backup_ff_active": backup_ff_active,
		"backup_ff_role": backup_ff_role,
		"backup_nozzle_relief_mult": backup_nozzle_relief_mult,
		"sizeup_360_report": sizeup_360_report.duplicate(true),
		"chief_command_post_standoff_m": chief_command_post_standoff_m,
		"amr_rehab_active": amr_rehab_active,
		"amr_last_handoff_vitals": amr_last_handoff_vitals.duplicate(true),
	}


func get_backup_firefighter_status() -> Dictionary:
	var bm := get_member(backup_ff_role) if backup_ff_role != "" else null
	return {
		"active": backup_ff_active,
		"role": backup_ff_role,
		"name": bm.crew_name if bm != null else "",
		"target": bm.backup_target_role if bm != null else "",
		"braced": bm.backup_braced if bm != null else false,
		"corner_pos": bm.backup_corner_pos if bm != null else Vector3.INF,
		"nozzle_relief_mult": backup_nozzle_relief_mult,
	}


func receive_rescued_victim_handoff(victim_name: String, handoff_pos: Vector3, vitals: Dictionary) -> void:
	## Called by VictimSearchAndRescue upon triage handoff so AMR Medic 309 immediately attends
	## the rescued civilian and logs clinical vitals (SpO2, COHb, CO exposure & smoke inhalation).
	if not _is_setup or amr_medics.is_empty():
		return
	_amr_handoff_name = victim_name
	_amr_handoff_pos = handoff_pos
	_amr_handoff_vitals = vitals.duplicate(true)
	amr_last_handoff_vitals = _amr_handoff_vitals.duplicate(true)
	amr_rehab_active = true
	_amr_curbside = false
	_add_clearance_zone(Rect2(_xz(handoff_pos), Vector2.ZERO).grow(ROUTE_MARGIN))
	_deploy_amr_medics(handoff_pos)
	var spo2 := int(round(float(vitals.get("spo2_pct", 94.0))))
	var cohb := float(vitals.get("cohb_pct", 8.0))
	var smoke_st := str(vitals.get("smoke_inhalation_status", "SMOKE INHALATION"))
	var co_st := str(vitals.get("co_exposure_status", "CO EXPOSURE"))
	var airway := str(vitals.get("airway_status", "PATENT"))
	var msg := "AMR Medic 309: Received %s at triage — SpO2 %d%%, COHb %.1f%% (%s), %s, airway %s. High-flow 100%% O2 & transport prep!" % [
		victim_name, spo2, cohb, co_st, smoke_st, airway
	]
	_show_crew_bubble(amr_medics[0], msg, 6.0)
	crew_action_report.emit("AMR Medic 309", msg)
	victim_handoff_received.emit(victim_name, _amr_handoff_vitals.duplicate(true))


func _count_visible_amr() -> int:
	var c := 0
	for a in amr_medics:
		if a.body != null and a.body.visible:
			c += 1
	return c


func _reset_tactical_state() -> void:
	cancel_rit_rescue()
	_clear_smoke_reaction()
	hydrant_supply_active = false
	attack_water_flowing = false
	sizeup_360_complete = false
	chief_at_command_post = false
	amr_on_patient = false
	wheel_chocks_set = false
	backup_ff_active = false
	backup_ff_role = ""
	backup_nozzle_relief_mult = 1.0
	sizeup_360_report.clear()
	chief_command_post_standoff_m = 0.0
	amr_rehab_active = false
	amr_last_handoff_vitals.clear()
	_amr_handoff_pos = Vector3.INF
	_amr_handoff_vitals.clear()
	_amr_handoff_name = ""
	_pump_monitor_t = 0.0
	_pump_hydrant_logged = false
	_pump_low_tank_warned = false
	_pump_cavitation_warned = false
	_amr_deployed = false
	_reported_events.clear()
	_orders.clear()
	_attack_target = Vector3.INF
	_attack_dry = false
	_amr_curbside = false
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
		m.route.clear()
		m.reported_action = false
		m.backup_active = false
		m.backup_target_role = ""
		m.backup_corner_pos = Vector3.INF
		m.backup_braced = false
		if m.chock_prop != null:
			m.chock_prop.visible = false


# --- Visual Construction ----------------------------------------------------------------------------------------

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
	## Spawns 2 AMR Paramedics on the crew's rig (navy EMS uniforms + blue nitrile gloves).
	## Kept stowed & invisible (0 draws) until an EMS / MVC / Car-Into-Building call is active on scene.
	var specs := [
		["amr_lead",    "AMR Medic 309 (Lead)",    "Paramedic"],
		["amr_partner", "AMR Medic 309 (Partner)", "EMT-P"],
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

		_mount_rig(m)
		_dress_medic(m)
		m.bvm = _build_bvm()
		m.rig.add_child(m.bvm)
		_configure_visual_layers(vis_root)
		_build_crew_speech_bubble(m)
		_add_contact_ao(m)
		amr_medics.append(m)
		members_by_role[m.role] = m


# --- People baked from the pedestrian model (the PPB traffic officer in Station9C4AndFleet) -----------------------

## The pedestrian in uniform as one skinned surface for make_person_skeleton(), or null when the model is missing.
## tints: material name -> colour, plus "Glove". bands: [part, colour, lift, [[axis, min, max], ...]], strips of the garment itself
## laid over it. extras: [mesh, place in bone space, colour, bone].
static func bake_person(tints: Dictionary, bands: Array = [], extras: Array = []) -> ArrayMesh:
	var ps := load(PERSON_GLB) as PackedScene if ResourceLoader.exists(PERSON_GLB) else null
	if ps == null:
		return null
	var rig := ps.instantiate()
	var joints := _person_joints()
	var out := {"v": PackedVector3Array(), "n": PackedVector3Array(), "c": PackedColorArray(), "b": PackedInt32Array(), "w": PackedFloat32Array(), "i": PackedInt32Array()}
	for part: String in PERSON_PARTS:
		var mi := rig.find_child(part, true, false) as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		var bone: int = PERSON_PARTS[part]
		var at: Vector3 = joints[bone] if bone >= 0 else Vector3.ZERO
		for s in range(mi.mesh.get_surface_count()):
			var arr := mi.mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var norms: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
			var index: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(verts.size()))
			var mat := mi.get_active_material(s)
			var key := mat.resource_name if mat != null else "Jacket"
			if key == "Skin" and part.begins_with("Forearm"):
				key = "Glove"
			var tint: Color = tints.get(key, tints["Jacket"])
			var base := (out["v"] as PackedVector3Array).size()
			for k in range(verts.size()):
				_person_vertex(out, verts[k] + at, norms[k], tint, bone)
			for k in index:
				out["i"].append(base + k)
			if key == "Glove" or key == "Skin" or key == "Shoes" or key == "Sole":
				continue
			for band: Array in bands:
				if str(band[0]) == part:
					_person_band(out, verts, norms, index, band, at, bone)
	rig.free()
	for e: Array in extras:
		var arr := (e[0] as PrimitiveMesh).get_mesh_arrays()
		var xf: Transform3D = e[1]
		var base := (out["v"] as PackedVector3Array).size()
		for k in range((arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()):
			_person_vertex(out, xf * (arr[Mesh.ARRAY_VERTEX][k] as Vector3) + joints[int(e[3])], (xf.basis * (arr[Mesh.ARRAY_NORMAL][k] as Vector3)).normalized(), e[2], int(e[3]))
		for k: int in arr[Mesh.ARRAY_INDEX]:
			out["i"].append(base + k)
	var surface: Array = []
	surface.resize(Mesh.ARRAY_MAX)
	surface[Mesh.ARRAY_VERTEX] = out["v"]
	surface[Mesh.ARRAY_NORMAL] = out["n"]
	surface[Mesh.ARRAY_COLOR] = out["c"]
	surface[Mesh.ARRAY_BONES] = out["b"]
	surface[Mesh.ARRAY_WEIGHTS] = out["w"]
	surface[Mesh.ARRAY_INDEX] = out["i"]
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, surface)
	return mesh


static func make_person_skeleton(mesh: Mesh, mat: Material) -> Skeleton3D:
	var skel := Skeleton3D.new()
	for i in range(PERSON_BONES.size()):
		skel.add_bone(str(PERSON_BONES[i][0]))
		if int(PERSON_BONES[i][1]) >= 0:
			skel.set_bone_parent(i, int(PERSON_BONES[i][1]))
		skel.set_bone_rest(i, Transform3D(Basis.IDENTITY, PERSON_BONES[i][2] as Vector3))
	skel.reset_bone_poses()
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	skel.add_child(mi)
	mi.skeleton = NodePath("..")
	mi.skin = skel.create_skin_from_rest_transforms()
	return skel


static func _person_joints() -> Array[Vector3]:
	var out: Array[Vector3] = []
	for b: Array in PERSON_BONES:
		out.append((out[int(b[1])] if int(b[1]) >= 0 else Vector3.ZERO) + (b[2] as Vector3))
	return out


static func _person_vertex(out: Dictionary, p: Vector3, n: Vector3, col: Color, bone: int) -> void:
	out["v"].append(p)
	out["n"].append(n)
	out["c"].append(col)
	# The trunk bends over the whole waist; every other part turns about its own joint
	var up := smoothstep(0.93, 1.16, p.y) if bone < 0 else 1.0
	for b: int in ([AMRBone.CHEST, AMRBone.PELVIS, 0, 0] if bone < 0 else [bone, 0, 0, 0]):
		out["b"].append(b)
	for w: float in [up, 1.0 - up, 0.0, 0.0]:
		out["w"].append(w)


static func _person_band(out: Dictionary, verts: PackedVector3Array, norms: PackedVector3Array, index: PackedInt32Array, band: Array, at: Vector3, bone: int) -> void:
	## Cuts the garment's own triangles to a box and floats them a few millimetres off it, so a stripe fits every fold.
	for t in range(0, index.size(), 3):
		var poly: Array = []
		for k in range(3):
			poly.append([verts[index[t + k]], norms[index[t + k]]])
		for lim: Array in band[3]:
			for side: float in [1.0, -1.0]:
				var axis: int = lim[0]
				var edge: float = lim[1] if side > 0.0 else lim[2]
				var cut: Array = []
				for k in range(poly.size()):
					var a: Array = poly[k]
					var b: Array = poly[(k + 1) % poly.size()]
					var da := ((a[0] as Vector3)[axis] - edge) * side
					var db := ((b[0] as Vector3)[axis] - edge) * side
					if da >= 0.0:
						cut.append(a)
					if (da >= 0.0) != (db >= 0.0):
						var f := da / (da - db)
						cut.append([(a[0] as Vector3).lerp(b[0], f), (a[1] as Vector3).lerp(b[1], f).normalized()])
				poly = cut
		var base := (out["v"] as PackedVector3Array).size()
		for q: Array in poly:
			_person_vertex(out, (q[0] as Vector3) + (q[1] as Vector3) * float(band[2]) + at, q[1], band[1], bone)
		for k in range(1, poly.size() - 1):
			for j: int in [0, k, k + 1]:
				out["i"].append(base + j)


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

	_mount_rig(m)
	_wear_crew_head(m, false)
	_apply_pfr_uniform_and_helmet(m)
	if m.role == "hydrant":
		m.wrench = _build_hydrant_wrench()
		m.rig.add_child(m.wrench)
	elif m.role == "driver":
		m.chock_prop = _build_wheel_chock_prop()
		m.rig.add_child(m.chock_prop)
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


func _mount_rig(m: CrewMember) -> void:
	var rig := FirefighterCharacterAAA.new()
	rig.name = "HeroRig"
	rig.foot_ground_mask = 0                  # Boots rest at the body's own ground height
	m.vis_root.add_child(rig)
	rig.set_carrying_victim(false)            # Loads the model now, also when the controller is not in the tree yet
	m.rig = rig
	m.model_root = rig
	m.pelvis = rig.Pelvis
	m.spine = rig.Spine
	m.chest = rig.Chest
	m.head = rig.Head
	m.helmet = rig.Helmet
	m.scba = rig.SCBA_Pack
	m.hip_l = rig.HipL
	m.hip_r = rig.HipR
	m.knee_l = rig.KneeL
	m.knee_r = rig.KneeR
	m.shoulder_l = rig.ShoulderL
	m.shoulder_r = rig.ShoulderR
	m.elbow_l = rig.ElbowL
	m.elbow_r = rig.ElbowR


## Their own sculpted face on the rig's Head joint. False, with the hero face left as it was, when there is none for this role.
func _wear_crew_head(m: CrewMember, helmetless: bool) -> bool:
	if m.rig.using_fallback:
		return false
	var heads := _crew_head_template()
	var src := heads.find_child("Head_" + m.role, true, false) as Node3D if heads != null else null
	if src == null:
		return false
	var head := src.duplicate() as Node3D     # Meshes and materials stay shared, and no other role uses them
	if m.rig.swap_custom_head(head, helmetless):     # Also drops the joint offset the node was exported with
		return true
	head.free()
	return false


func _crew_head_template() -> Node:
	if _crew_heads_tried:
		return _crew_heads
	_crew_heads_tried = true
	if ResourceLoader.exists(CREW_HEADS_GLB):
		var ps := load(CREW_HEADS_GLB) as PackedScene
		if ps != null:
			_crew_heads = ps.instantiate()
	elif FileAccess.file_exists(CREW_HEADS_GLB):     # On disk but not imported yet
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(CREW_HEADS_GLB, st) == OK:
			_crew_heads = doc.generate_scene(st)
	return _crew_heads


func _release_crew_heads() -> void:
	if _crew_heads != null:
		_crew_heads.free()
	_crew_heads = null
	_crew_heads_tried = false


func _apply_pfr_uniform_and_helmet(m: CrewMember) -> void:
	## Cairns helmet in the rank colour (Yellow/Red/White) and front shield ("9" is in the sculpt, "C4" goes over it). The PBI
	## turnouts, their lime/silver triple trim and the Scott pack come as sculpted.
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(m.rig, meshes)
	for mi in meshes:
		for s in range(mi.mesh.get_surface_count()):
			var base := mi.mesh.surface_get_material(s) as StandardMaterial3D
			var nm := base.resource_name if base != null else ""
			if nm == "FF_Helmet_Leather":
				mi.set_surface_override_material(s, _helmet_material(m, base))
			elif nm == "FF_Helmet_Shield" and m.shield_number == "C4":
				if not _override_mats.has("chief_shield"):
					var sm := StandardMaterial3D.new()
					sm.albedo_color = Color(0.95, 0.94, 0.90)
					sm.roughness = 0.35
					_override_mats["chief_shield"] = sm
				mi.set_surface_override_material(s, _override_mats["chief_shield"])
			elif nm == "FF_Skin" and not m.rig.has_custom_head():
				mi.set_surface_override_material(s, _skin_material(m, base))

	if m.role == "chief_c4":
		m.scba.visible = false                # The Incident Commander does not wear an air pack
	if m.shield_number == "C4":
		var shield_lbl := Label3D.new()
		shield_lbl.name = "HelmetShield_C4"
		shield_lbl.text = "C4"
		shield_lbl.font_size = 44
		shield_lbl.pixel_size = 0.00125
		shield_lbl.modulate = Color(0.86, 0.68, 0.14)
		shield_lbl.outline_modulate = Color(0.08, 0.06, 0.04)
		shield_lbl.outline_size = 8
		shield_lbl.double_sided = false
		shield_lbl.position = Vector3(0.0, 0.065, -0.158)
		shield_lbl.rotation.y = PI
		shield_lbl.visibility_range_end = 40.0
		m.helmet.add_child(shield_lbl)


func _helmet_material(m: CrewMember, base: StandardMaterial3D) -> StandardMaterial3D:
	if not _override_mats.has(m.helmet_color_name):
		var hm := StandardMaterial3D.new()
		hm.resource_name = "CairnsHelmet_%s" % m.helmet_color_name
		hm.albedo_color = m.helmet_color
		hm.roughness = 0.28
		hm.metallic = 0.06
		hm.clearcoat_enabled = true
		hm.clearcoat = 0.85
		hm.clearcoat_roughness = 0.14
		hm.normal_enabled = base.normal_enabled
		hm.normal_texture = base.normal_texture
		hm.normal_scale = base.normal_scale
		_override_mats[m.helmet_color_name] = hm
	return _override_mats[m.helmet_color_name]


func _skin_material(m: CrewMember, base: StandardMaterial3D) -> StandardMaterial3D:
	var key := "skin_" + m.role
	if not _override_mats.has(key):
		var sm := base.duplicate() as StandardMaterial3D
		sm.albedo_color = SKIN_TINTS.get(m.role, Color.WHITE)
		_override_mats[key] = sm
	return _override_mats[key]


func _dress_medic(m: CrewMember) -> void:
	## Swaps the turnouts for the navy station uniform on the same joints. Ball cap, blue gloves, no air pack.
	if m.rig.using_fallback:
		return
	if _medic_meshes.is_empty():
		_build_medic_meshes(m.head as MeshInstance3D)
	for joint: String in _medic_meshes:
		var node := m.rig.joints[joint] as Node3D
		if not node is MeshInstance3D:        # Under the turnout coat the waist is a bare joint
			var part := MeshInstance3D.new()
			part.name = "Uniform" + joint
			node.add_child(part)
			node = part
		(node as MeshInstance3D).mesh = _medic_meshes[joint]
	m.helmet.visible = false
	m.scba.visible = false
	var cap := _build_ems_cap()
	m.head.add_child(cap)
	if _wear_crew_head(m, true):
		_fit_cap_over_hair(m, cap)
		return
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(m.head, meshes)
	for mi in meshes:
		for s in range(mi.mesh.get_surface_count()):
			var base := mi.mesh.surface_get_material(s) as StandardMaterial3D
			if base != null and base.resource_name == "FF_Skin":
				mi.set_surface_override_material(s, _skin_material(m, base))


func _fit_cap_over_hair(m: CrewMember, cap: MeshInstance3D) -> void:
	## The cap was cut for the bald hero head. Let it out until the sculpted hair above its edge is inside.
	var need := 1.0
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(m.head, meshes)
	for mi in meshes:
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(s)
			if mat == null or not mat.resource_name.begins_with("FF_Hair"):
				continue
			var xf := mi.transform
			var up := mi.get_parent()
			while up != m.head and up is Node3D:
				xf = (up as Node3D).transform * xf
				up = up.get_parent()
			for v: Vector3 in (mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX] as PackedVector3Array):
				var p := xf * v - CAP_CENTER
				if p.y > 0.0:
					need = maxf(need, (p / CAP_RADII).length() + 0.02)
	need = minf(need, 1.20)
	cap.transform = Transform3D(Basis.from_scale(Vector3.ONE * need), CAP_CENTER * (1.0 - need))


const CAP_CENTER := Vector3(0.0, 0.172, -0.006)
const CAP_RADII := Vector3(0.090, 0.088, 0.112)

func _build_ems_cap() -> MeshInstance3D:
	var crown := SphereMesh.new()
	crown.radius = 1.0
	crown.height = 1.0
	crown.is_hemisphere = true
	crown.radial_segments = 24
	crown.rings = 8
	var brim := CylinderMesh.new()
	brim.top_radius = 1.0
	brim.bottom_radius = 1.0
	brim.height = 1.0
	brim.radial_segments = 24
	brim.rings = 1
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.append_from(crown, 0, Transform3D(Basis.from_scale(CAP_RADII), CAP_CENTER))
	st.append_from(brim, 0, Transform3D(Basis(Vector3.RIGHT, -0.16) * Basis.from_scale(Vector3(0.074, 0.006, 0.085)), Vector3(0.0, 0.170, -0.100)))
	var navy := StandardMaterial3D.new()
	navy.albedo_color = Color(0.035, 0.055, 0.115)
	navy.roughness = 0.85
	st.set_material(navy)
	var mi := MeshInstance3D.new()
	mi.name = "EMSCap"
	mi.mesh = st.commit()
	return mi


func _build_medic_meshes(head: MeshInstance3D) -> void:
	var ps := load(UNIFORM_GLB) as PackedScene if ResourceLoader.exists(UNIFORM_GLB) else null
	if ps == null:
		push_warning("PFRCrewmatesController: %s is missing, AMR medics stay in turnouts" % UNIFORM_GLB)
		return
	var white := Color(0.90, 0.93, 0.95)
	var lime := Color(0.78, 0.95, 0.16)
	var bands := {"Chest": [[white, 0.004, [[1, 0.006, 0.016]]], [lime, 0.005, [[1, 0.016, 0.052]]], [white, 0.004, [[1, 0.052, 0.062]]]]}
	for side: float in [-1.0, 1.0]:
		bands["Chest"].append([white, 0.005, [[1, 0.062, 0.235], [0, minf(side * 0.098, side * 0.130), maxf(side * 0.098, side * 0.130)]]])
	for s: String in ["L", "R"]:
		bands["UpperArm" + s] = [[white, 0.004, [[1, -0.212, -0.200]]], [lime, 0.005, [[1, -0.200, -0.168]]], [white, 0.004, [[1, -0.168, -0.156]]]]
		bands["Shin" + s] = [[white, 0.004, [[1, -0.215, -0.185]]]]
	var stripe := StandardMaterial3D.new()
	stripe.vertex_color_use_as_albedo = true
	stripe.vertex_color_is_srgb = true
	stripe.roughness = 0.45
	var nitrile := StandardMaterial3D.new()
	nitrile.albedo_color = Color(0.10, 0.33, 0.78)
	nitrile.roughness = 0.42
	var kit := ps.instantiate()
	for n in kit.find_children("Uni_*", "MeshInstance3D", true, false):
		var joint := String(n.name).trim_prefix("Uni_")
		var src := (n as MeshInstance3D).mesh
		var arr := src.surface_get_arrays(0)
		var uv: PackedVector2Array = arr[Mesh.ARRAY_TEX_UV]
		var index: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
		var keep := PackedInt32Array()
		for t in range(0, index.size(), 3):
			# Portland Fire patch, badge and station tab share one corner of the sheet: not on an AMR shirt
			var at := (uv[index[t]] + uv[index[t + 1]] + uv[index[t + 2]]) / 3.0
			if at.y > 0.876 and (at.x < 0.5 or at.x < 0.75 and at.y < 0.905):
				continue
			keep.append_array(index.slice(t, t + 3))
		arr[Mesh.ARRAY_INDEX] = keep
		var mesh := ArrayMesh.new()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		mesh.surface_set_material(0, nitrile if joint.begins_with("Hand") else src.surface_get_material(0))
		if bands.has(joint):
			var out := {"v": PackedVector3Array(), "n": PackedVector3Array(), "c": PackedColorArray(), "b": PackedInt32Array(), "w": PackedFloat32Array(), "i": PackedInt32Array()}
			for band: Array in bands[joint]:
				_person_band(out, arr[Mesh.ARRAY_VERTEX], arr[Mesh.ARRAY_NORMAL], keep, [joint] + band, Vector3.ZERO, 0)
			if not (out["i"] as PackedInt32Array).is_empty():
				var surface: Array = []
				surface.resize(Mesh.ARRAY_MAX)
				surface[Mesh.ARRAY_VERTEX] = out["v"]
				surface[Mesh.ARRAY_NORMAL] = out["n"]
				surface[Mesh.ARRAY_COLOR] = out["c"]
				surface[Mesh.ARRAY_INDEX] = out["i"]
				mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, surface)
				mesh.surface_set_material(1, stripe)
		_medic_meshes[joint] = mesh
	kit.free()
	# The face without the helmet's chin strap
	if head == null or head.mesh == null:
		return
	var face := ArrayMesh.new()
	for s in range(head.mesh.get_surface_count()):
		var mat := head.mesh.surface_get_material(s)
		if mat != null and mat.resource_name == "FF_Aramid_Black":
			continue
		face.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, head.mesh.surface_get_arrays(s))
		face.surface_set_material(face.get_surface_count() - 1, mat)
	if face.get_surface_count() > 0:
		_medic_meshes["Head"] = face


func _build_hydrant_wrench() -> MeshInstance3D:
	## Origin on the operating nut, handle along +Z toward the firefighter.
	var steel := StandardMaterial3D.new()
	steel.albedo_color = Color(0.60, 0.61, 0.63)
	steel.metallic = 0.85
	steel.roughness = 0.38
	var head := CylinderMesh.new()
	head.top_radius = 0.042
	head.bottom_radius = 0.042
	head.height = 0.045
	head.radial_segments = 12
	head.rings = 1
	var bar := CylinderMesh.new()
	bar.top_radius = 0.013
	bar.bottom_radius = 0.016
	bar.height = 0.48
	bar.radial_segments = 8
	bar.rings = 1
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.append_from(head, 0, Transform3D.IDENTITY)
	st.append_from(bar, 0, Transform3D(Basis(Vector3.RIGHT, PI * 0.5), Vector3(0.0, 0.0, 0.26)))
	st.set_material(steel)
	var mi := MeshInstance3D.new()
	mi.name = "HydrantWrench"
	mi.mesh = st.commit()
	mi.visible = false
	return mi


func _build_wheel_chock_prop() -> MeshInstance3D:
	## Cast-aluminum safety-yellow serrated wheel chock held by Eng. Cole while kneeling at A171 rear duals.
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.95, 0.76, 0.08)
	mat.metallic = 0.35
	mat.roughness = 0.42
	var base := BoxMesh.new()
	base.size = Vector3(0.20, 0.055, 0.26)
	var wedge := PrismMesh.new()
	wedge.left_to_right = 0.85
	wedge.size = Vector3(0.20, 0.145, 0.24)
	var handle := CylinderMesh.new()
	handle.top_radius = 0.012
	handle.bottom_radius = 0.012
	handle.height = 0.16
	handle.radial_segments = 8
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.append_from(base, 0, Transform3D(Basis.IDENTITY, Vector3(0.0, 0.028, 0.0)))
	st.append_from(wedge, 0, Transform3D(Basis.IDENTITY, Vector3(0.0, 0.105, -0.01)))
	st.append_from(handle, 0, Transform3D(Basis(Vector3.BACK, PI * 0.5), Vector3(0.0, 0.11, 0.13)))
	st.set_material(mat)
	var mi := MeshInstance3D.new()
	mi.name = "WheelChockProp"
	mi.mesh = st.commit()
	mi.visible = false
	return mi


func _build_bvm() -> MeshInstance3D:
	## Bag-valve mask: origin in the squeezing glove, mask toward -Z.
	var bag := CapsuleMesh.new()
	bag.radius = 0.052
	bag.height = 0.185
	bag.radial_segments = 14
	bag.rings = 5
	var mask := CylinderMesh.new()
	mask.top_radius = 0.016
	mask.bottom_radius = 0.046
	mask.height = 0.050
	mask.radial_segments = 14
	mask.rings = 1
	var mesh := ArrayMesh.new()
	for e: Array in [[bag, -0.02, Color(0.34, 0.68, 0.84)], [mask, -0.145, Color(0.80, 0.90, 0.94)]]:
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		st.append_from(e[0] as Mesh, 0, Transform3D(Basis(Vector3.RIGHT, PI * 0.5), Vector3(0.0, 0.0, e[1])))
		var mat := StandardMaterial3D.new()
		mat.albedo_color = e[2]
		mat.roughness = 0.35
		st.set_material(mat)
		st.commit(mesh)
	var mi := MeshInstance3D.new()
	mi.name = "BagValveMask"
	mi.mesh = mesh
	mi.visible = false
	return mi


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
		# ~20 surfaces per crewmate, and every shadow cascade would draw them all again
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
		if not speaker.is_amr_medic:           # Medic 309 reports over the radio panel only, no lettering above the street
			_show_crew_bubble(speaker, message, 5.5)
	crew_action_report.emit(role_name, message)


# --- Grounding, Spatial Building/Road Clearance & Scene Sibling Queries -----------------------------------------

var _cached_collision_streamer: Node = null

func _ground_y(x: float, z: float) -> float:
	var z0 := world_data.st9_z0 if world_data != null else 48.60
	# Station 9 Bay 1/2 interior floor slab
	if x >= -17.3 and x <= 2.9 and z >= -13.6 and z <= -1.1:
		return z0 + 0.16
	# Station 9 South Living Wing interior floor slab
	if x >= -25.1 and x <= 2.9 and z >= -0.9 and z <= 8.1:
		return z0 + 0.16
	var fallback_y := z0 + 0.08
	if world_data != null:
		if world_data.has_method("terrain_height_at"):
			fallback_y = float(world_data.call("terrain_height_at", x, z))
		else:
			fallback_y = world_data.sample_walk_height(x, z)
	# V16 Phase 1: align crewmate boots to raised PBOT sidewalks & crowned arterial roads!
	if _cached_collision_streamer == null or not is_instance_valid(_cached_collision_streamer):
		var p := get_parent()
		if p != null:
			var cs: Variant = p.get("collision_streamer")
			if cs is Node and is_instance_valid(cs):
				_cached_collision_streamer = cs as Node
	if _cached_collision_streamer != null and _cached_collision_streamer.has_method("sample_walkable_surface"):
		return float(_cached_collision_streamer.call("sample_walkable_surface", x, z, fallback_y))
	return fallback_y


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
	for b: Array in _all_obbs:
		var r := Vector2.ONE * float(b[3])
		var lo := Vector2i((((b[0] as Vector2) - r) / OBB_BUCKET).floor())
		var hi := Vector2i((((b[0] as Vector2) + r) / OBB_BUCKET).floor())
		for y in range(lo.y, hi.y + 1):
			for x in range(lo.x, hi.x + 1):
				(_obb_buckets.get_or_add(Vector2i(x, y), []) as Array).append(b)


func _prepare_call_spatial_context() -> void:
	_ensure_building_index()
	_call_obbs.clear()
	_clear_zones.clear()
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

	_slice_roads(c2, search_r)
	_fire_aim_pos = _resolve_fire_aim_pos()


func _slice_roads(c2: Vector2, search_r: float) -> void:
	# Slice nearby roadway centerlines from world_data.traffic_lanes so 360° waypoints stay off asphalt
	_call_roads.clear()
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
	if _attack_target.is_finite():
		return _attack_target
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
			if not _orders.has("hydrant"):    # Lines under a command order are put away by _drop_order()
				_hide_supply_hose()
				hydrant_supply_active = false
			if not _orders.has("nozzle"):
				_hide_attack_hose_and_water()
			wheel_chocks_set = false
			_pump_hydrant_logged = false
			_pump_low_tank_warned = false
			_pump_cavitation_warned = false
		_on_scene_deployed = false
	elif on_scene_ready:
		_on_scene_deployed = true

	var cam := get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
	var cam_pos := cam.global_position if cam != null else Vector3.INF
	_cam_pos = cam_pos
	_update_backup_firefighter_assignment(on_scene_ready, should_board)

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
	if rit_active and m.state == CrewState.RIT_RESCUE:
		_step_rit_rescue(m, dt)
		return

	var ordered := _update_order(m, on_scene_ready)
	if should_board and not ordered:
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

	if _step_smoke_reaction(m, dt):
		return

	if ordered:
		_step_order(m, dt)
		return

	if m.backup_active and not should_board:
		_step_backup_firefighter(m, dt)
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
				_step_driver_engineer_tactics(m, dt)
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
	var is_fire := _is_fire_call(active_call) or _orders.has("hydrant")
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
	var is_fire := _attack_line_working()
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
					var msg := "FF Reyes: 1.75-inch attack line charged — water on the fire, knocking down Alpha side flames!"
					if _attack_dry:
						msg = "FF Reyes: Attack line stretched and charged, nozzle shut — nothing in reach of the stream from here!"
					else:
						attack_water_flowing = true
						_activate_water_vfx(m)
						if not _is_fire_call(active_call) and not _structure_fire_burning():
							msg = "FF Reyes: 1.75-inch attack line charged — water flowing on your target, Command!"
					_emit_tactical_report("water_on_fire", "FF Reyes", msg, m)
		1:  # Braced nozzle crouch spraying fire
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			var sweep := sin(_time * 1.35) * 0.11 if is_fire else 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw + sweep, 5.0 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			if is_fire:
				if not attack_water_flowing and not _attack_dry:
					attack_water_flowing = true
					_activate_water_vfx(m)
				_attack_hose_update_t += dt
				if _attack_hose_update_t >= HOSE_UPDATE_INTERVAL:
					_attack_hose_update_t = 0.0
					_update_attack_hose(m)


func _step_driver_engineer_tactics(m: CrewMember, dt: float) -> void:
	## Eng. Marcus Cole (Apparatus Operator / Engineer):
	##   Stage 0: Walks to A171 left-rear dual tire to set wheel chocks
	##   Stage 1: Visually kneels beside rear duals for 2.2 s placing fore & aft yellow wheel chocks
	##   Stage 2: Moves to driver stainless pump panel, monitors discharge PSI, booster tank & hydrant supply!
	var e9_xf := _e9_world_xf()
	var panel_inward := e9_xf.basis.x.normalized()
	var inward_yaw := atan2(-panel_inward.x, -panel_inward.z)
	if wheel_chocks_set and m.tactical_stage < 2:
		m.tactical_stage = 2
	match m.tactical_stage:
		0:
			var chock_w := e9_xf * CHOCK_SPOT_LOCAL
			m.target_pos = Vector3(chock_w.x, _ground_y(chock_w.x, chock_w.z), chock_w.z)
			m.action_target = e9_xf * Vector3(-0.92, 0.14, 2.35)
			m.work_yaw = inward_yaw
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			if m.state == CrewState.ON_SCENE_WORK:
				m.tactical_stage = 1
				m.tactical_timer = 0.0
		1:
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			m.action_target = e9_xf * Vector3(-0.92, 0.14, 2.35)
			m.cur_yaw = rotate_toward(m.cur_yaw, inward_yaw, 6.0 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			m.tactical_timer += dt
			if m.tactical_timer >= CHOCK_KNEEL_DURATION:
				wheel_chocks_set = true
				m.tactical_stage = 2
				m.tactical_timer = 0.0
				_sync_scene_safety_chocks()
				_emit_tactical_report(
					"wheel_chocks_set",
					"Eng. Cole",
					"Eng. Cole: Wheel chocks set on A171 left-rear duals — moving to pump panel to monitor discharge pressure!",
					m
				)
		2:
			var pump_w := e9_xf * PUMP_PANEL_LOCAL
			m.target_pos = Vector3(pump_w.x, _ground_y(pump_w.x, pump_w.z), pump_w.z)
			m.work_yaw = inward_yaw
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
			if m.state == CrewState.ON_SCENE_WORK:
				_monitor_pump_panel_telemetry(m, dt)


func _sync_scene_safety_chocks() -> void:
	_scene_safety_ref = _find_sibling_node(_scene_safety_ref, "update_engine9_wheel_chocks")
	if is_instance_valid(_scene_safety_ref) and engine9_ref != null and is_instance_valid(engine9_ref):
		_scene_safety_ref.call("update_engine9_wheel_chocks", engine9_ref)


func _monitor_pump_panel_telemetry(m: CrewMember, dt: float) -> void:
	_pump_monitor_t += dt
	if _pump_monitor_t < PUMP_MONITOR_INTERVAL:
		return
	_pump_monitor_t = 0.0
	_pump_panel_ref = _find_sibling_node(_pump_panel_ref, "get_all_discharge_pressures")
	var psi := 125.0
	var tank := 500.0
	var intake := 65.0 if hydrant_supply_active else 0.0
	var hyd_flowing := hydrant_supply_active
	var cavitating := false
	if is_instance_valid(_pump_panel_ref):
		psi = float(_pump_panel_ref.get("master_discharge_psi"))
		tank = float(_pump_panel_ref.get("tank_gal"))
		intake = float(_pump_panel_ref.get("intake_psi"))
		hyd_flowing = hyd_flowing or bool(_pump_panel_ref.get("hydrant_supply_flowing"))
		cavitating = bool(_pump_panel_ref.get("is_cavitating"))
	if hyd_flowing and not _pump_hydrant_logged:
		_pump_hydrant_logged = true
		var in_psi := intake if intake > 10.0 else 65.0
		_emit_tactical_report(
			"pump_hydrant_transfer",
			"Eng. Cole",
			"Eng. Cole (A171 Pump Panel): Positive hydrant supply online (%.0f PSI intake) — transferred off booster tank, holding %.0f PSI discharge!" % [in_psi, psi],
			m
		)
	elif not hyd_flowing and tank <= 125.0 and not _pump_low_tank_warned:
		_pump_low_tank_warned = true
		_emit_tactical_report(
			"pump_low_tank",
			"Eng. Cole",
			"Eng. Cole (A171 Pump Panel): Booster tank down to %.0f gal — need 5-inch hydrant supply charged!" % tank,
			m
		)
	elif cavitating and not _pump_cavitation_warned:
		_pump_cavitation_warned = true
		_emit_tactical_report(
			"pump_cavitation",
			"Eng. Cole",
			"Eng. Cole (A171 Pump Panel): Intake cavitation warning — throttling back discharge pressure to protect pump!",
			m
		)


func _find_sibling_node(cached: Node, method_name: String) -> Node:
	if is_instance_valid(cached):
		return cached
	var host := get_parent()
	if host != null:
		for ch in host.get_children():
			if ch != self and ch.has_method(method_name):
				return ch
	return null


func _is_player_on_hoseline() -> bool:
	if not is_instance_valid(player_ref) or not player_ref.is_inside_tree():
		return false
	if _is_e9_driven():
		return false
	var tool_id := str(player_ref.get("equipped_tool_id"))
	return tool_id == "hoseline"


func _update_backup_firefighter_assignment(on_scene_ready: bool, should_board: bool) -> void:
	## Assigns an available PF&R firefighter to act as Back-Up Firefighter (1.5 - 2.5 m behind the
	## nozzleman, feeding 1.75" hose slack around door corners and absorbing nozzle reaction).
	var want_role := ""
	var want_target := ""
	if not should_board and not rit_active and _smoke_posture != "BACKDRAFT_RETREAT":
		var e9_pos := _e9_world_pos()
		var player_hose := _is_player_on_hoseline()
		if player_hose and player_ref.global_position.distance_to(e9_pos) <= BACKUP_MAX_RANGE_M:
			# Player is on the 1.75" nozzle: assign available firefighter to back them up!
			for cand_role: String in ["nozzle", "hydrant"]:
				var cm := get_member(cand_role)
				if cm == null or cm.is_player_role or cm.state == CrewState.RIT_RESCUE:
					continue
				if _orders.has(cand_role):
					continue
				# Let Brooks finish wrenching the hydrant before stepping up as backup (unless hydrant is already active or not a fire call)
				if cand_role == "hydrant" and on_scene_ready and _is_fire_call(active_call) and not hydrant_supply_active and cm.tactical_stage < 2:
					continue
				want_role = cand_role
				want_target = "player"
				break
		elif on_scene_ready and _is_fire_call(active_call) and hydrant_supply_active:
			# AI FF Reyes is on the attack line; once Brooks secures the hydrant, Brooks moves up to back up Reyes!
			var noz := get_member("nozzle")
			var hyd := get_member("hydrant")
			if noz != null and not noz.is_player_role and noz.state in [CrewState.ON_SCENE_MOVE, CrewState.ON_SCENE_WORK]:
				if hyd != null and not hyd.is_player_role and hyd.tactical_stage >= 2 and not _orders.has("hydrant"):
					if hyd.state != CrewState.RIT_RESCUE and noz.body.position.distance_to(e9_pos) <= BACKUP_MAX_RANGE_M:
						want_role = "hydrant"
						want_target = "nozzle"

	backup_ff_active = false
	backup_ff_role = ""
	backup_nozzle_relief_mult = 1.0
	for m in members:
		if not m.is_engine9_crew:
			continue
		var is_chosen := (m.role == want_role and want_role != "")
		if is_chosen:
			if not m.backup_active:
				if m.state == CrewState.SEATED:
					var dm := _e9_world_xf() * m.dismount_local
					var dm2 := _push_outside_buildings(Vector2(dm.x, dm.z), 0.9)
					_set_member_pose_transform(m, Vector3(dm2.x, _ground_y(dm2.x, dm2.y), dm2.y), m.cur_yaw)
				if m.role == "nozzle" and want_target == "player":
					_hide_attack_hose_and_water()
				m.route.clear()
				m.stall_timer = 0.0
				m.best_wp_dist = INF
			m.backup_active = true
			m.backup_target_role = want_target
			backup_ff_active = true
			backup_ff_role = m.role
		else:
			m.backup_active = false
			m.backup_target_role = ""
			m.backup_corner_pos = Vector3.INF
			m.backup_braced = false


func _step_backup_firefighter(m: CrewMember, dt: float) -> void:
	## Back-Up Firefighter stays 1.5 - 2.5 m behind the nozzleman (player or FF Reyes), anchoring the
	## 1.75" hoseline bend around door corners, feeding slack, and bracing against nozzle reaction!
	var noz_pos := Vector3.ZERO
	var noz_fwd := Vector3.FORWARD
	var noz_spraying := false
	if m.backup_target_role == "player" and is_instance_valid(player_ref):
		noz_pos = player_ref.global_position
		var p_yaw := float(player_ref.get("look_yaw"))
		noz_fwd = Vector3(-sin(p_yaw), 0.0, -cos(p_yaw)).normalized()
		noz_spraying = bool(player_ref.get("is_spraying_hose"))
	else:
		var noz := get_member("nozzle")
		if noz == null:
			m.backup_active = false
			return
		noz_pos = noz.body.position
		noz_fwd = Vector3(-sin(noz.cur_yaw), 0.0, -cos(noz.cur_yaw)).normalized()
		noz_spraying = attack_water_flowing

	# Anchor back-direction along real hose bend / doorway corner back toward Engine 9
	var corner := _find_hose_corner_for_backup(noz_pos, noz_fwd)
	m.backup_corner_pos = corner
	var back_2d := Vector2(-noz_fwd.x, -noz_fwd.z)
	if corner.is_finite():
		var to_corner := Vector2(corner.x - noz_pos.x, corner.z - noz_pos.z)
		if to_corner.length_squared() > 0.04:
			back_2d = (back_2d * 0.45 + to_corner.normalized() * 0.55).normalized()
	else:
		var to_rig := Vector2(_e9_world_pos().x - noz_pos.x, _e9_world_pos().z - noz_pos.z)
		if to_rig.length_squared() > 1.0:
			back_2d = (back_2d * 0.65 + to_rig.normalized() * 0.35).normalized()

	var cur := m.body.position
	var cur_d := Vector2(cur.x - noz_pos.x, cur.z - noz_pos.z).length()
	var ideal_xz := Vector2(noz_pos.x, noz_pos.z) + back_2d * BACKUP_DIST_TARGET
	var in_interior := m.backup_target_role == "player" and _building_clearance(Vector2(noz_pos.x, noz_pos.z)) < 0.4
	if not in_interior and not _call_obbs.is_empty():
		ideal_xz = _push_outside_buildings(ideal_xz, 0.72)

	var target_y := noz_pos.y if in_interior else _ground_y(ideal_xz.x, ideal_xz.y)
	var look_to_noz := Vector2(noz_pos.x - cur.x, noz_pos.z - cur.z)
	m.work_yaw = atan2(-look_to_noz.x, -look_to_noz.y) if look_to_noz.length_squared() > 0.04 else atan2(-noz_fwd.x, -noz_fwd.z)
	m.action_target = noz_pos + Vector3(0.0, 0.95, 0.0)
	m.scene_task = "hose_backup"

	# Keep deadband strictly inside [BACKUP_DIST_MIN, BACKUP_DIST_MAX] (1.5 - 2.5 m) so backup stays planted when feeding
	var in_window := cur_d >= BACKUP_DIST_MIN and cur_d <= BACKUP_DIST_MAX
	if in_window and (noz_spraying or cur.distance_to(Vector3(ideal_xz.x, target_y, ideal_xz.y)) < 1.15):
		m.state = CrewState.ON_SCENE_WORK
		m.cur_speed = move_toward(m.cur_speed, 0.0, 9.0 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 6.5 * dt)
		var ny := move_toward(cur.y, target_y, 2.8 * dt)
		_set_member_pose_transform(m, Vector3(cur.x, ny, cur.z), m.cur_yaw)
		m.backup_braced = noz_spraying
		backup_nozzle_relief_mult = 0.65 if noz_spraying else 0.85
		if not _reported_events.has("backup_ff_on_line"):
			var corner_note := "around the door corner" if corner.is_finite() else "behind your nozzle"
			_emit_tactical_report(
				"backup_ff_on_line",
				m.crew_name,
				"%s: Back-up on your 1.75-inch line (2 m back) — feeding hose slack %s and taking nozzle reaction!" % [m.crew_name, corner_note],
				m
			)
	else:
		m.backup_braced = false
		backup_nozzle_relief_mult = 0.85 if cur_d <= 3.0 else 1.0
		m.target_pos = Vector3(ideal_xz.x, target_y, ideal_xz.y)
		if in_interior:
			# Direct interior follow through doorways & stairs without exterior OBB pushout fighting interior entry
			var delta_xz := Vector2(m.target_pos.x - cur.x, m.target_pos.z - cur.z)
			var dist := delta_xz.length()
			if dist > 0.15:
				var dir := delta_xz / dist
				var want_yaw := atan2(-dir.x, -dir.y)
				m.cur_yaw = rotate_toward(m.cur_yaw, want_yaw, 8.0 * dt)
				var spd := clampf(m.move_speed * 1.15 * clampf(dist / 0.9, 0.35, 1.0), 0.7, 3.6)
				m.cur_speed = move_toward(m.cur_speed, spd, 8.5 * dt)
				var step_len := minf(m.cur_speed * dt, dist)
				var next2 := Vector2(cur.x, cur.z) + dir * step_len
				var ny := move_toward(cur.y, target_y, maxf(m.cur_speed, 2.2) * dt)
				m.phase = fposmod(m.phase + step_len * PI / 0.88, TAU * 64.0)
				m.state = CrewState.ON_SCENE_MOVE
				_set_member_pose_transform(m, Vector3(next2.x, ny, next2.y), m.cur_yaw)
			else:
				m.state = CrewState.ON_SCENE_WORK
				m.cur_speed = 0.0
		else:
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)


func _find_hose_corner_for_backup(noz_pos: Vector3, noz_fwd: Vector3) -> Vector3:
	## Locates a hose corner / door jamb 1.2 - 4.2 m behind the nozzleman using ModularHoseSystem
	## held_line / attack line waypoints or a doorway jamb probe so the Back-Up FF feeds 1.75" slack around corners.
	_hose_sys_ref = _find_sibling_node(_hose_sys_ref, "get_hose_path")
	if is_instance_valid(_hose_sys_ref):
		var candidate_pts: Array = []
		var held: Variant = _hose_sys_ref.get("held_line")
		if held != null and held.get("pts") is PackedVector3Array:
			candidate_pts.append(held.get("pts"))
		else:
			var all_lines: Variant = _hose_sys_ref.get("lines")
			if all_lines is Array:
				for ln: Variant in (all_lines as Array):
					if ln != null and str(ln.get("kind")) == "attack" and ln.get("pts") is PackedVector3Array:
						candidate_pts.append(ln.get("pts"))
		var best := Vector3.INF
		var best_d := 4.2
		for pts_v: Variant in candidate_pts:
			var pts: PackedVector3Array = pts_v
			var arr_len := pts.size()
			for i in range(1, arr_len - 1):
				var p0: Vector3 = pts[i - 1]
				var p1: Vector3 = pts[i]
				var p2: Vector3 = pts[i + 1]
				var d := Vector2(p1.x - noz_pos.x, p1.z - noz_pos.z).length()
				if d < 1.1 or d > best_d:
					continue
				var v1 := Vector2(p1.x - p0.x, p1.z - p0.z).normalized()
				var v2 := Vector2(p2.x - p1.x, p2.z - p1.z).normalized()
				# A corner bend (> ~25 deg deflection) along the hoseline
				if v1.dot(v2) < 0.90:
					best_d = d
					best = p1
		if best.is_finite():
			return best
	# Fallback: check if a wall jamb sits within 1.5 - 3.0 m behind the nozzleman
	if is_inside_tree() and get_world_3d() != null:
		var space := get_world_3d().direct_space_state
		var probe_back := noz_pos - noz_fwd * 2.0 + Vector3.UP * 0.95
		var side_v := Vector3(-noz_fwd.z, 0.0, noz_fwd.x).normalized()
		for s: float in [-1.0, 1.0]:
			var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(probe_back, probe_back + side_v * (s * 1.1), 2))
			if not hit.is_empty():
				return probe_back - Vector3.UP * 0.95
	return Vector3.INF


func _sample_vvdc_sizeup() -> Dictionary:
	var out := {
		"smoke_summary": "light haze",
		"smoke_velocity_mps": 0.0,
		"smoke_color_label": "gray",
		"turbulent": false,
		"vent_limited": false,
		"attic_extension": false,
		"neutral_plane_m": 2.0,
	}
	if not _structure_fire_burning():
		return out
	var vv: Dictionary = _fire_engine.call("get_vvdc_state") if _fire_engine.has_method("get_vvdc_state") else {}
	if vv.is_empty():
		return out
	var vel := float(vv.get("velocity_mps", 0.0))
	var turb := float(vv.get("turbulence", 0.0))
	var dens := float(vv.get("density", 0.0))
	var col: Color = vv.get("color_rgb", Color(0.5, 0.5, 0.5)) as Color
	var luma := col.r * 0.299 + col.g * 0.587 + col.b * 0.114
	var wood := float(vv.get("wood_ratio", 0.0))
	var steam := float(vv.get("steam_fraction", 0.0))
	var eave_v := float(vv.get("eave_velocity_mps", 0.0))
	var attic_c := float(vv.get("attic_temp_c", 20.0))
	var col_lbl := "white steam" if steam > 0.45 else ("black" if luma < 0.16 else ("brown-black structural" if wood > 0.35 and luma < 0.35 else ("dark gray" if luma < 0.42 else "gray-white")))
	var vel_lbl := "turbulent pressurized" if (vel >= 4.0 or turb >= 0.65) else ("fast-pushing" if vel >= 2.0 else "lazy laminar")
	var dens_lbl := "thick opaque" if dens >= 0.65 else ("moderate" if dens >= 0.30 else "light")
	var summary := "%s %s %s smoke (%.1f m/s)" % [vel_lbl, dens_lbl, col_lbl, vel]
	if eave_v > 0.8 or attic_c > 140.0:
		summary += " pushing from eaves"
	out["smoke_summary"] = summary
	out["smoke_velocity_mps"] = snappedf(vel, 0.1)
	out["smoke_color_label"] = col_lbl
	out["turbulent"] = vel >= 4.0 or turb >= 0.65
	out["vent_limited"] = bool(vv.get("vent_limited", false))
	out["attic_extension"] = eave_v > 0.8 or attic_c > 140.0
	out["neutral_plane_m"] = snappedf(float(vv.get("neutral_plane_m", 1.5)), 0.2)
	return out


func _assess_basement_and_egress(alpha_pos: Vector3, charlie_pos: Vector3) -> Dictionary:
	## Detects basement walkout slope (Charlie grade lower than Alpha grade) and rear egress clearance.
	var grade_drop := alpha_pos.y - charlie_pos.y
	var has_walkout_basement := grade_drop >= 0.75
	var charlie_clear := not _point_in_any_building(Vector2(charlie_pos.x, charlie_pos.z), 0.7)
	var basement_note := "walkout basement exposure on Charlie (%.1f m grade drop)" % grade_drop if has_walkout_basement else "grade-level foundation, check interior basement stairs"
	var egress_note := "rear Charlie egress clear" if charlie_clear else "tight Charlie rear yard clearance"
	return {
		"has_walkout_basement": has_walkout_basement,
		"grade_drop_m": snappedf(grade_drop, 0.2),
		"rear_egress_clear": charlie_clear,
		"basement_note": basement_note,
		"egress_note": egress_note,
	}


func _assess_exposure_hazards() -> Dictionary:
	## Measures nearest neighboring Bravo/Delta exposure building separation from the fire building OBB.
	var nearest_m := 999.0
	var count_close := 0
	if not _target_building_obb.is_empty():
		var tc: Vector2 = _target_building_obb["center"] as Vector2
		var tr: float = float(_target_building_obb["radius"])
		for b: Array in _call_obbs:
			var bc: Vector2 = b[0] as Vector2
			if bc.distance_squared_to(tc) < 1.0:
				continue
			var gap := maxf(0.0, bc.distance_to(tc) - tr - float(b[3]))
			if gap < nearest_m:
				nearest_m = gap
			if gap <= 9.0:
				count_close += 1
	var summary := "close Bravo/Delta exposure %.0f m away — protect siding!" % nearest_m if nearest_m <= 9.0 else ("exposures clear (>%.0f m separation)" % minf(nearest_m, 15.0))
	return {"nearest_m": snappedf(nearest_m, 0.5), "close_count": count_close, "summary": summary}


func _step_officer_360_tactics(m: CrewMember, dt: float) -> void:
	## Capt. Sarah Lindholm (Company Officer): active 360° exterior building perimeter size-up
	## (outside building footprints & off asphalt), reading smoke velocity/color, rear egress,
	## basement & exposure hazards, and directing the nozzle crew!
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
				m.route.clear()
				var cur_p := m.body.position
				var look_b := Vector2(m.action_target.x - cur_p.x, m.action_target.z - cur_p.z)
				if look_b.length_squared() > 0.01:
					m.work_yaw = atan2(-look_b.x, -look_b.y)
				# Rear Charlie-side corner report: basement grade, rear egress & exposure check!
				if m.waypoint_idx == 2 and (_is_fire_call(active_call) or _structure_fire_burning()) and not _reported_events.has("sizeup_charlie"):
					var vv_c := _sample_vvdc_sizeup()
					var be_c := _assess_basement_and_egress(m.waypoints[0], cur_p)
					var ex_c := _assess_exposure_hazards()
					var charlie_msg := "Capt. Lindholm (Charlie Side): %s; %s; %s — %s!" % [
						str(vv_c["smoke_summary"]).capitalize(), str(be_c["basement_note"]), str(be_c["egress_note"]), str(ex_c["summary"])
					]
					_emit_tactical_report("sizeup_charlie", "Capt. Lindholm", charlie_msg, m)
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
					var vv := _sample_vvdc_sizeup()
					var charlie_pt := m.waypoints[mini(2, m.waypoints.size() - 1)]
					var be := _assess_basement_and_egress(m.waypoints[0], charlie_pt)
					var ex := _assess_exposure_hazards()
					var attack_dir := "Transitional exterior reset first, then advance 1.75-inch Alpha entry!" if bool(vv["vent_limited"]) else ("Pull ceilings for attic extension after knockdown!" if bool(vv["attic_extension"]) else "Advance 1.75-inch attack line through Alpha entry, stay low below neutral plane!")
					var noz_who := "Nozzle crew" if (player_role == "nozzle" or _is_player_on_hoseline()) else "Reyes"
					sizeup_360_report = {
						"smoke_summary": str(vv["smoke_summary"]),
						"smoke_velocity_mps": float(vv["smoke_velocity_mps"]),
						"smoke_color_label": str(vv["smoke_color_label"]),
						"vent_limited": bool(vv["vent_limited"]),
						"attic_extension": bool(vv["attic_extension"]),
						"neutral_plane_m": float(vv["neutral_plane_m"]),
						"has_walkout_basement": bool(be["has_walkout_basement"]),
						"basement_note": str(be["basement_note"]),
						"rear_egress_clear": bool(be["rear_egress_clear"]),
						"nearest_exposure_m": float(ex["nearest_m"]),
						"exposure_summary": str(ex["summary"]),
						"nozzle_direction": attack_dir,
					}
					var msg := "Capt. Lindholm: 360 complete — %s; %s; %s. %s: %s" % [
						str(vv["smoke_summary"]), str(be["basement_note"]), str(ex["summary"]), noz_who, attack_dir
					]
					if not _is_fire_call(active_call) and not _structure_fire_burning():
						var ct := _call_type()
						if ct == "gas_leak":
							msg = "Capt. Lindholm: 360 complete — perimeter checked upwind, establishing Engine 9 Command!"
						elif ct in ["mvc", "car_into_building"]:
							msg = "Capt. Lindholm: 360 complete — vehicle stabilized, hazards assessed, Engine 9 Command!"
						else:
							msg = "Capt. Lindholm: Scene size-up complete — clear access for AMR Medic 309!"
					if _orders.has("officer"):
						msg = _sizeup_order_report()
					_emit_tactical_report("sizeup_360", "Capt. Lindholm", msg, m)
				else:
					m.tactical_stage = 0
					if _orders.has("officer"):
						var next_wp := m.waypoints[m.waypoint_idx]
						m.route = _plan_route(_xz(m.body.position), _xz(next_wp))["pts"]
		2:  # 360 complete — holding Alpha-side Command vantage with radio ready & directing nozzle crew
			m.state = CrewState.ON_SCENE_WORK
			m.cur_speed = 0.0
			m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 4.0 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)


func _step_chief_c4(m: CrewMember, dt: float, on_scene_ready: bool) -> void:
	m.body.visible = true
	m.vis_root.visible = true
	m.body.collision_layer = CREW_LAYER

	if rit_active and m.state == CrewState.RIT_RESCUE:
		_step_rit_rescue(m, dt)
		return

	if m.state == CrewState.TALKING:
		m.talk_timer -= dt
		m.cur_speed = move_toward(m.cur_speed, 0.0, 6.0 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.talk_yaw, 5.5 * dt)
		_set_member_pose_transform(m, m.body.position, m.cur_yaw)
		if m.talk_timer <= 0.0:
			m.state = m.prev_state
		return

	if _step_smoke_reaction(m, dt):
		return

	if on_scene_ready and _call_needs_chief_c4(active_call):
		if m.scene_task != "command_post":
			_assign_chief_command_post(m)
		else:
			# If collapse zone expanded (e.g. URM weakening or evacuation), relocate upwind outside 1.5x collapse zone!
			var cz_needed := _get_safe_collapse_standoff_m()
			var bldg_p := _call_building_pos()
			if _xz(m.target_pos).distance_to(_xz(bldg_p)) < cz_needed - 0.8:
				_assign_chief_command_post(m)
		_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
		if m.state == CrewState.ON_SCENE_WORK and m.tactical_stage == 0:
			m.tactical_stage = 1
			chief_at_command_post = true
			_emit_tactical_report(
				"chief_command_post",
				"Chief Vance",
				"Chief Vance: Battalion 4 Command Post established upwind (%.0f m standoff, outside 1.5x collapse zone) — tracking Engine 9 & responding units!" % chief_command_post_standoff_m,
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
	if _orders.has("amr") and _amr_deployed and _e9_world_pos().distance_to(_amr_patient_pos) > AMR_RELEASE_DIST:
		_orders.erase("amr")                      # Engine 9 is long gone: nobody is left to see them pack up
	var fire_rehab_ready := on_scene_ready and _is_fire_call(active_call) and (_find_fleet_unit("amr") != null or _amr_handoff_pos.is_finite())
	var want_amr := (on_scene_ready and _is_amr_call(active_call)) or fire_rehab_ready or _orders.has("amr")
	if not want_amr:
		if _amr_deployed:
			_stow_amr_medics()
		return

	if not _amr_deployed:
		if fire_rehab_ready and not _amr_handoff_pos.is_finite():
			amr_rehab_active = true
			_amr_curbside = true
			_deploy_amr_medics(_compute_amr_rehab_spot())
		else:
			_deploy_amr_medics(_amr_handoff_pos if _amr_handoff_pos.is_finite() else Vector3.INF)

	_amr_check_t -= dt
	if _amr_check_t <= 0.0:
		_amr_check_t = CARE_CHECK_S
		if _read_amr_scene():                     # The cot was staged, moved, or has its patient aboard now
			_send_amr_medics()

	var all_arrived := true
	for m in amr_medics:
		_update_bubble_timer(m, dt)
		m.care_w = move_toward(m.care_w, 1.0 if m.state == CrewState.ON_SCENE_WORK else 0.0, dt / 0.55)
		if m.state == CrewState.TALKING:
			m.talk_timer -= dt
			m.cur_speed = move_toward(m.cur_speed, 0.0, 6.0 * dt)
			m.cur_yaw = rotate_toward(m.cur_yaw, m.talk_yaw, 5.5 * dt)
			_set_member_pose_transform(m, m.body.position, m.cur_yaw)
			if m.talk_timer <= 0.0:
				m.state = m.prev_state
		else:
			if m.state == CrewState.ON_SCENE_WORK or m.care_w < 0.3:      # On your feet before you walk off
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
			msg = "AMR Medic 309: Trauma patient stabilized — c-spine & rapid transport prep!" if _amr_patient_here \
				else "AMR Medic 309: Stryker cot is set beside the vehicle — ready for your patient!"
		elif ct == "medical":
			msg = "AMR Medic 309: Patient side — chest assessment & 12-lead ECG underway!"
		if amr_rehab_active and not _amr_handoff_pos.is_finite():
			msg = "AMR Medic 309: Triage & Firefighter Rehab established upwind beside Medic 309 (outside collapse zone) — ready for victims & crew rehab!"
		elif _amr_curbside:
			msg = "AMR Medic 309: Curbside triage is set up — bring us your patients!"
		_emit_tactical_report("amr_patient_care", "AMR Medic 309", msg, amr_medics[0])


func _deploy_amr_medics(patient_pos: Vector3 = Vector3.INF) -> void:
	var redirect := _amr_deployed             # Medics already on foot walk over from where they are
	_amr_deployed = true
	amr_on_patient = false
	_amr_patient_pos = patient_pos if patient_pos.is_finite() else _find_scene_patient_pos()

	# Find AMR Medic 309 unit side if spawned by Station9C4AndFleet; else stage 11 m out from patient
	var amr_rig := _find_fleet_unit("amr")
	var start_spots: Array[Vector3] = []
	if redirect:
		for m in amr_medics:
			start_spots.append(m.body.position)
	elif amr_rig != null:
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

	for i in range(amr_medics.size()):
		var m := amr_medics[i]
		if not redirect:
			m.care_w = 0.0
		m.cur_speed = 0.0
		m.body.visible = true
		m.vis_root.visible = true
		m.body.collision_layer = CREW_LAYER
		_set_member_pose_transform(m, start_spots[i], m.cur_yaw)
	_amr_cot_near = false
	_read_amr_scene()
	_amr_check_t = CARE_CHECK_S
	_send_amr_medics()


func _read_amr_scene() -> bool:
	## Where the stretcher stands and whether the patient is on it. True when the medics have to take up new places.
	var was_cot := _amr_cot_near
	var was_at := _amr_at_cot
	var was_pos := _amr_cot.origin
	_amr_cot_near = false
	_amr_at_cot = false
	_amr_patient_here = true
	_amr_lying_known = false
	if not is_instance_valid(_ems_ctrl):
		_ems_ctrl = null
		if get_parent() != null:
			for ch in get_parent().get_children():
				if ch.has_method("get_stretcher_state"):
					_ems_ctrl = ch
					break
	if _ems_ctrl != null:
		var cot: Dictionary = _ems_ctrl.call("get_stretcher_state")
		if bool(cot.get("staged", false)):
			var xf: Transform3D = cot["xf"]
			if _xz(xf.origin).distance_to(_xz(_amr_patient_pos)) < COT_SEARCH:
				_amr_cot = xf
				_amr_cot_near = true
				# A trapped patient comes to the cot; anyone else is treated where they lie until they are lifted onto it
				_amr_at_cot = bool(cot["loaded"]) or bool(cot["trauma"])
				_amr_patient_here = bool(cot["loaded"]) or not _amr_at_cot
				_amr_lying = cot["patient"]
				_amr_lying_known = _amr_patient_here
	return _amr_cot_near != was_cot or _amr_at_cot != was_at or (_amr_cot_near and _amr_cot.origin.distance_to(was_pos) > 0.4)


func _send_amr_medics() -> void:
	var spots := _amr_work_spots()
	for i in range(amr_medics.size()):
		var m := amr_medics[i]
		var at := _push_outside_buildings(spots[i][0], 0.85)
		var look: Vector2 = (spots[i][1] as Vector2) - at
		m.target_pos = Vector3(at.x, _ground_y(at.x, at.y), at.y)
		m.action_target = _amr_cot.origin if _amr_at_cot else _amr_patient_pos
		m.work_yaw = atan2(-look.x, -look.y)
		m.tactical_stage = 0
		m.tactical_timer = 0.0
		m.reported_action = false
		m.scene_task = "amr_patient_care"
		m.stall_timer = 0.0
		m.best_wp_dist = INF
		m.route.clear()
		if _orders.has("amr"):
			m.route = _plan_route(_xz(m.body.position), at)["pts"]
		if _amr_cot_near:
			m.route.append_array(_way_round_cot(_xz(m.route.back() if not m.route.is_empty() else m.body.position), at))
		m.state = CrewState.ON_SCENE_MOVE


## [[place, what to face], ...] for the lead and the partner.
func _amr_work_spots() -> Array:
	var patient := _xz(_amr_patient_pos)
	var from := (_xz(amr_medics[0].body.position) + _xz(amr_medics[1].body.position)) * 0.5
	_amr_head_right = false
	if _amr_at_cot:
		# Shoulder to shoulder along the side away from the wreck, 0.75 m clear of the frame
		var away := patient - _xz(_amr_cot.origin)
		if away.length() < 0.3:
			away = from - _xz(_amr_cot.origin)
		return _spots_along(_amr_cot, away, COT_HALF.x + COT_CLEAR, -0.42, 0.68)
	if _amr_lying_known:
		# Side by side along the patient, away from the cot. Airway work goes to the head, compressions to the chest
		var clear_of := patient - _xz(_amr_cot.origin) if _amr_cot_near else from - patient
		var b := _amr_lying.basis.orthonormalized()
		if absf(_xz(b.x).dot(clear_of)) < 0.3:
			clear_of = from - patient
		var lead_z: float = {"medical_overdose": 0.66, "medical": 0.34}.get(_call_type(), 0.42)
		return _spots_along(Transform3D(b, _amr_lying.origin), clear_of, 0.60, lead_z, lead_z - 1.05)
	# Around someone on the ground: nearest places first, never within reach of the cot's wheels
	var approach := from - patient
	var heading := approach.normalized() if approach.length_squared() > 0.25 else Vector2(0.0, 1.0)
	var picks: Array = []
	for clear: float in [COT_CLEAR, 0.35, -1.0]:
		for deg: float in [35.0, -55.0, 65.0, -85.0, 95.0, 0.0, -115.0, 125.0, 155.0, -145.0, 180.0]:
			var p := patient + heading.rotated(deg_to_rad(deg)) * 0.86
			if picks.size() >= 2 or (not picks.is_empty() and p.distance_to(picks[0][0]) < 0.95):
				continue
			if not _amr_cot_near or _cot_gap(p) >= clear:
				picks.append([p, patient])
	return picks


## Both medics on one side of a lying patient (+Z = head), facing them square on.
func _spots_along(lying: Transform3D, toward: Vector2, lateral: float, lead_z: float, partner_z: float) -> Array:
	var side := 1.0 if _xz(lying.basis.x).dot(toward) >= 0.0 else -1.0
	_amr_head_right = side < 0.0
	var out: Array = []
	for z: float in [lead_z, partner_z]:
		out.append([_xz(lying * Vector3(side * lateral, 0.0, z)), _xz(lying * Vector3(0.0, 0.0, z))])
	return out


## Corners to pass so that nobody walks through the stretcher or over the patient beside it. Empty when the way is clear.
func _way_round_cot(from: Vector2, to: Vector2) -> Array[Vector3]:
	var inv := _amr_cot.affine_inverse()
	var a := _xz(inv * Vector3(from.x, _amr_cot.origin.y, from.y))
	var b := _xz(inv * Vector3(to.x, _amr_cot.origin.y, to.y))
	var keep := Rect2(-COT_HALF, COT_HALF * 2.0).grow(0.42)
	if _amr_lying_known and not _amr_at_cot:
		var lie := _xz(inv * _amr_lying.origin)
		keep = keep.merge(Rect2(lie - Vector2(0.28, 0.90), Vector2(0.56, 1.80)).grow(0.22))
	var out: Array[Vector3] = []
	if not _crosses(keep, a, b):
		return out
	var best: Array[Vector2] = []
	var best_len := INF
	for z: float in [keep.end.y + 0.62, keep.position.y - 0.62]:
		var far := Vector2(keep.end.x + 0.3 if b.x > keep.get_center().x else keep.position.x - 0.3, z)
		var near := Vector2(keep.end.x + 0.3 if a.x > keep.get_center().x else keep.position.x - 0.3, z)
		var way: Array[Vector2] = [far]
		if _crosses(keep, a, far):
			way = [near, far]
		var length := a.distance_to(way[0]) + way[0].distance_to(far) + far.distance_to(b)
		if length < best_len:
			best_len = length
			best = way
	for p: Vector2 in best:
		out.append(_grounded(_xz(_amr_cot * Vector3(p.x, 0.0, p.y))))
	return out


static func _crosses(box: Rect2, a: Vector2, b: Vector2) -> bool:
	for i in range(1, 24):
		if box.has_point(a.lerp(b, i / 24.0)) and not box.has_point(b):
			return true
	return false


## Metres from the edge of the stretcher frame.
func _cot_gap(p: Vector2) -> float:
	var q := _amr_cot.affine_inverse() * Vector3(p.x, _amr_cot.origin.y, p.y)
	return Vector2(maxf(absf(q.x) - COT_HALF.x, 0.0), maxf(absf(q.z) - COT_HALF.y, 0.0)).length()


func _stow_amr_medics() -> void:
	_amr_deployed = false
	amr_on_patient = false
	_amr_cot_near = false
	_amr_at_cot = false
	for m in amr_medics:
		m.state = CrewState.STATION_IDLE
		m.care_w = 0.0
		m.scene_task = ""
		m.tactical_stage = 0
		m.cur_speed = 0.0
		m.route.clear()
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
	m.route.clear()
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
			_attack_target = Vector3.INF
			_attack_dry = false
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
			# Eng. Cole dismounts to set wheel chocks on A171 left-rear duals, then mans the pump panel!
			var chock_w := e9_xf * CHOCK_SPOT_LOCAL
			var pump_w := e9_xf * PUMP_PANEL_LOCAL
			var dest := pump_w if wheel_chocks_set else chock_w
			m.target_pos = Vector3(dest.x, _ground_y(dest.x, dest.z), dest.z)
			m.action_target = e9_xf * Vector3(-0.92, 0.14, 2.35)
			var panel_inward := e9_xf.basis.x.normalized()
			m.work_yaw = atan2(-panel_inward.x, -panel_inward.z)
			m.tactical_stage = 2 if wheel_chocks_set else 0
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


func _build_360_perimeter_waypoints(e9_pos: Vector3, around: Vector3 = Vector3.INF, around_obb: Array = []) -> Array[Vector3]:
	## Generates 4-5 exterior 360° perimeter corners around the target building (or scene box),
	## strictly outside every building footprint and off roadway asphalt!
	## `around` (with its building, if any) sizes up that place instead of the active call.
	var center: Vector2
	var half: Vector2
	var yaw: float = 0.0
	if around.is_finite():
		center = around_obb[0] as Vector2 if not around_obb.is_empty() else _xz(around)
		half = around_obb[1] as Vector2 if not around_obb.is_empty() else Vector2(5.5, 5.5)
		yaw = float(around_obb[2]) if not around_obb.is_empty() else 0.0
	elif not _target_building_obb.is_empty() and (_call_type() in STRUCTURE_360_TYPES or _call_type() == ""):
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


func _get_upwind_dir_2d() -> Vector2:
	## Unit 2D vector pointing UPWIND (into the wind, away from downwind smoke drift).
	_weather_ctrl_ref = _find_sibling_node(_weather_ctrl_ref, "get_time_string")
	if is_instance_valid(_weather_ctrl_ref):
		var wv: Variant = _weather_ctrl_ref.get("wind_dir")
		if wv is Vector3 and (wv as Vector3).length_squared() > 0.01:
			var w2 := Vector2((wv as Vector3).x, (wv as Vector3).z)
			if w2.length_squared() > 0.001:
				return -w2.normalized()
		elif wv is Vector2 and (wv as Vector2).length_squared() > 0.01:
			return -(wv as Vector2).normalized()
	if is_instance_valid(_fire_engine):
		var fw: Variant = _fire_engine.get("_wind")
		if fw is Vector3 and (fw as Vector3).length_squared() > 0.01:
			var f2 := Vector2((fw as Vector3).x, (fw as Vector3).z)
			if f2.length_squared() > 0.001:
				return -f2.normalized()
	# Prevailing SE Portland NW breeze fallback
	return Vector2(-0.74, -0.67).normalized()


func _get_safe_collapse_standoff_m() -> float:
	## Computes safe >= 1.5x building height collapse-zone standoff for Battalion Chief C4 & AMR Rehab.
	var cz_m := 0.0
	_ics_orders_ref = _find_sibling_node(_ics_orders_ref, "get_collapse_zone_info")
	if is_instance_valid(_ics_orders_ref):
		var czi: Dictionary = _ics_orders_ref.call("get_collapse_zone_info")
		cz_m = maxf(cz_m, float(czi.get("collapse_zone_m", 0.0)))
	_roof_sounding_ref = _find_sibling_node(_roof_sounding_ref, "get_structural_integrity_state")
	if is_instance_valid(_roof_sounding_ref):
		var rst: Dictionary = _roof_sounding_ref.call("get_structural_integrity_state")
		if bool(rst.get("active", false)):
			cz_m = maxf(cz_m, float(rst.get("collapse_zone_m", 0.0)))
	var bldg_r := float(_target_building_obb.get("radius", 6.0)) if not _target_building_obb.is_empty() else 6.0
	var est_h := 10.0 if _call_type() == "commercial_fire" else 8.0
	cz_m = maxf(cz_m, est_h * COLLAPSE_ZONE_FACTOR)
	return maxf(bldg_r + cz_m + 2.5, CHIEF_MIN_STANDOFF_M)


func _compute_amr_rehab_spot() -> Vector3:
	## Stages AMR triage & firefighter rehab beside Medic 309 or upwind outside the 1.5x collapse zone.
	var bldg_p := _call_building_pos()
	var standoff := _get_safe_collapse_standoff_m()
	var amr_rig := _find_fleet_unit("amr")
	if amr_rig != null:
		var xf := amr_rig.global_transform if amr_rig.is_inside_tree() else amr_rig.transform
		var rear_side := xf * Vector3(2.1, 0.0, 2.2)
		if _xz(rear_side).distance_to(_xz(bldg_p)) >= standoff - 1.5:
			var p2 := _push_outside_buildings(_xz(rear_side), 1.1)
			return Vector3(p2.x, _ground_y(p2.x, p2.y), p2.y)
	var upwind := _get_upwind_dir_2d()
	var side := Vector2(-upwind.y, upwind.x)
	var cand := _keep_off_asphalt(_push_outside_buildings(_xz(bldg_p) + upwind * (standoff + 1.5) + side * 5.0, 1.3), _xz(bldg_p))
	return Vector3(cand.x, _ground_y(cand.x, cand.y), cand.y)


func _assign_chief_command_post(m: CrewMember) -> void:
	## Positions Battalion Chief Vance upwind at safe collapse-zone standoff (>= 1.5x building height),
	## beside Chief C4's slide-out command board when clear of the collapse zone, else upwind ICP!
	var cpos := _call_pos()
	var bldg_p := _call_building_pos()
	var min_standoff := _get_safe_collapse_standoff_m()
	var upwind := _get_upwind_dir_2d()
	var c4_rig := _find_fleet_unit("c4")
	var cp: Vector3
	var board_target: Vector3

	var use_c4_board := false
	if c4_rig != null:
		var xf := c4_rig.global_transform if c4_rig.is_inside_tree() else c4_rig.transform
		var stand_w := xf * Vector3(1.18, 0.0, 3.85)
		if _xz(stand_w).distance_to(_xz(bldg_p)) >= min_standoff - 1.0:
			use_c4_board = true
			var stand2 := _push_outside_buildings(Vector2(stand_w.x, stand_w.z), 0.95)
			cp = Vector3(stand2.x, _ground_y(stand2.x, stand2.y), stand2.y)
			board_target = xf * Vector3(0.0, 1.35, 3.30)

	if not use_c4_board:
		var cp2 := _keep_off_asphalt(_push_outside_buildings(Vector2(bldg_p.x, bldg_p.z) + upwind * (min_standoff + 2.0), 1.3), Vector2(bldg_p.x, bldg_p.z))
		cp = Vector3(cp2.x, _ground_y(cp2.x, cp2.y), cp2.y)
		board_target = cpos

	chief_command_post_standoff_m = snappedf(_xz(cp).distance_to(_xz(bldg_p)), 0.5)
	m.target_pos = cp
	m.action_target = board_target
	var look := Vector2(board_target.x - cp.x, board_target.z - cp.z)
	m.work_yaw = atan2(-look.x, -look.y)
	m.scene_task = "command_post"
	m.tactical_stage = 0
	m.reported_action = false

	# Arrive cleanly from ~8 m behind the command post if Chief C4 was stationed back at Station 9 across town
	if Vector2(m.body.position.x - cp.x, m.body.position.z - cp.z).length() > 65.0:
		var arrive2 := _push_outside_buildings(Vector2(cp.x, cp.z) + upwind * 7.5, 1.1)
		_set_member_pose_transform(m, Vector3(arrive2.x, _ground_y(arrive2.x, arrive2.y), arrive2.y), m.work_yaw)
	m.state = CrewState.ON_SCENE_MOVE


# --- V15F Authentic PF&R RIT (Rapid Intervention Team) Rescue & Reading Smoke Crew Behavior --------------------

func deploy_rit_rescue(target_pos: Vector3, lunar_ctx: Dictionary = {}) -> void:
	## Immediately transitions 2 available PF&R crewmates (Company Officer + Firefighter) into
	## RIT_RESCUE mode to track the downed firefighter's PASS alarm, advance rapidly with forcible-entry
	## irons, make contact within 2.6 m, and kneel to connect transfill SCBA air.
	if not _is_setup or members.is_empty():
		return

	# Clean any previous RIT assignment before re-deploying
	if rit_active:
		for old_role: String in rit_rescuer_roles:
			var om := get_member(old_role)
			if om != null:
				_clear_member_rit(om)
		rit_rescuer_roles.clear()

	rit_active = true
	rit_target = target_pos
	rit_contact_established = false
	rit_lunar_ctx = lunar_ctx.duplicate(true) if lunar_ctx != null else {}

	_add_clearance_zone(Rect2(_xz(target_pos), Vector2.ZERO).grow(36.0))

	# Select 2 available PF&R crewmates: Company Officer first + Firefighter (always 2 non-player crew)
	var priority_roles: Array[String] = ["officer", "nozzle", "hydrant", "driver", "chief_c4"]
	var picked: Array[CrewMember] = []
	for role_key: String in priority_roles:
		var cand := get_member(role_key)
		if cand == null or cand.is_player_role or cand.is_amr_medic:
			continue
		picked.append(cand)
		if picked.size() >= 2:
			break

	if picked.is_empty():
		rit_active = false
		return

	for idx in range(picked.size()):
		var m := picked[idx]
		rit_rescuer_roles.append(m.role)
		if _orders.has(m.role):
			_orders.erase(m.role)
		if m.role == "nozzle":
			_hide_attack_hose_and_water()
		m.smoke_retreat_active = false
		m.smoke_crouching = false
		m.smoke_stance = ""

		if m.state == CrewState.SEATED:
			var dm := _e9_world_xf() * m.dismount_local
			var dm2 := _push_outside_buildings(Vector2(dm.x, dm.z), 0.9)
			_set_member_pose_transform(m, Vector3(dm2.x, _ground_y(dm2.x, dm2.y), dm2.y), m.cur_yaw)

		m.body.visible = true
		m.vis_root.visible = true
		m.body.collision_layer = CREW_LAYER

		# If rescuer is stranded far across town (e.g. > 140 m away), stage cleanly ~22 m outside target
		if m.body.position.distance_to(target_pos) > RIT_TELEPORT_CATCHUP_DIST:
			var e9_dir := Vector2(_e9_world_pos().x - target_pos.x, _e9_world_pos().z - target_pos.z)
			var approach := e9_dir.normalized() if e9_dir.length_squared() > 1.0 else Vector2(-1.0, 0.0)
			var side := Vector2(-approach.y, approach.x) * (1.2 if idx == 0 else -1.2)
			var stage2 := _push_outside_buildings(_xz(target_pos) + approach * 22.0 + side, 1.0)
			_set_member_pose_transform(m, Vector3(stage2.x, _ground_y(stage2.x, stage2.y), stage2.y), atan2(approach.x, approach.y))

		m.state = CrewState.RIT_RESCUE
		m.prev_state = CrewState.RIT_RESCUE
		m.scene_task = "rit_rescue"
		m.rit_slot = idx
		m.rit_tool_id = "halligan" if idx == 0 else "fire_axe"
		m.rit_entry_swung = false
		m.rit_entry_timer = 0.0
		m.tactical_stage = 0
		m.tactical_timer = 0.0
		m.stall_timer = 0.0
		m.best_wp_dist = INF
		m.route.clear()
		m.waypoints.clear()
		m.waypoint_idx = 0
		m.talk_timer = 0.0
		m.action_target = target_pos
		m.target_pos = _rit_flank_spot(target_pos, m.body.position, idx)
		_hold_tool(m, m.rit_tool_id)

	var deploy_msg := "RIT DEPLOYED — TRACKING YOUR PASS ALARM! HOLD POSITION!"
	_show_crew_bubble(picked[0], deploy_msg, 5.5)
	crew_radio_callout.emit("CAPT. LINDHOLM (RIT)", deploy_msg)


func update_rit_target(live_player_pos: Vector3) -> void:
	## Keeps advancing or assisting RIT crewmates locked onto the downed firefighter's live position.
	if not rit_active:
		return
	rit_target = live_player_pos
	for role_key: String in rit_rescuer_roles:
		var m := get_member(role_key)
		if m == null or m.state != CrewState.RIT_RESCUE:
			continue
		m.action_target = live_player_pos
		m.target_pos = _rit_flank_spot(live_player_pos, m.body.position, m.rit_slot)
		if m.tactical_stage == 1 and m.body.position.distance_to(live_player_pos) > RIT_CONTACT_RADIUS + 1.4:
			m.tactical_stage = 0
			m.tactical_timer = 0.0


func cancel_rit_rescue() -> void:
	## Cleanly exits RIT rescue mode and returns assigned crewmates to standard fireground / idle state.
	var was_active := rit_active or not rit_rescuer_roles.is_empty()
	rit_active = false
	rit_contact_established = false
	rit_target = Vector3.ZERO
	rit_lunar_ctx.clear()
	if not was_active:
		return
	for role_key: String in rit_rescuer_roles:
		var m := get_member(role_key)
		if m != null:
			_clear_member_rit(m)
	rit_rescuer_roles.clear()


func _clear_member_rit(m: CrewMember) -> void:
	if m.rig != null and m.rig.attached_tool_id in ["halligan", "fire_axe"]:
		_hold_tool(m, "")
	m.rit_slot = -1
	m.rit_tool_id = ""
	m.rit_entry_swung = false
	m.rit_entry_timer = 0.0
	m.tactical_stage = 0
	m.tactical_timer = 0.0
	m.scene_task = ""
	if m.state == CrewState.RIT_RESCUE:
		m.state = CrewState.ON_SCENE_MOVE if (_on_scene_deployed and _has_active_call()) else CrewState.STATION_IDLE
		m.cur_speed = 0.0


func _rit_flank_spot(target: Vector3, from_pos: Vector3, slot: int) -> Vector3:
	var dir2 := Vector2(from_pos.x - target.x, from_pos.z - target.z)
	var approach := dir2.normalized() if dir2.length_squared() > 0.04 else Vector2(0.0, 1.0)
	var perp := Vector2(-approach.y, approach.x)
	var side_sign := -1.0 if slot == 0 else 1.0
	var p2 := Vector2(target.x, target.z) + approach * 0.95 + perp * (side_sign * 0.72)
	return Vector3(p2.x, target.y, p2.y)


func _is_rit_inside_building(pos: Vector3) -> bool:
	# Station 9 bay or living wing slabs
	if pos.x >= -17.3 and pos.x <= 2.9 and pos.z >= -13.6 and pos.z <= -1.1:
		return true
	if pos.x >= -25.1 and pos.x <= 2.9 and pos.z >= -0.9 and pos.z <= 8.1:
		return true
	if _building_clearance(Vector2(pos.x, pos.z)) < 0.25:
		return true
	if bool(rit_lunar_ctx.get("interior", false)) and pos.distance_to(rit_target) <= 8.0:
		return true
	return false


func _should_trigger_rit_forcible_entry(m: CrewMember, cur: Vector3, inside: bool, horiz_dist: float) -> bool:
	if m.rit_entry_swung:
		return false
	var cur2 := Vector2(cur.x, cur.z)
	var clearance := _building_clearance(cur2)
	# Approaching an exterior building wall / doorway toward the downed firefighter
	if clearance <= 3.8 and clearance >= -0.6 and horiz_dist > RIT_CONTACT_RADIUS:
		return true
	if inside and horiz_dist <= RIT_ENTRY_SWING_DIST + 2.0:
		return true
	var door_v: Variant = rit_lunar_ctx.get("door_pos", rit_lunar_ctx.get("entry_pos", null))
	if door_v is Vector3 and cur.distance_to(door_v as Vector3) <= 4.5:
		return true
	return false


func _step_rit_rescue(m: CrewMember, dt: float) -> void:
	m.body.visible = true
	m.vis_root.visible = true
	m.body.collision_layer = CREW_LAYER

	if m.rit_entry_timer > 0.0:
		m.rit_entry_timer = maxf(0.0, m.rit_entry_timer - dt)

	var cur := m.body.position
	var to_target := rit_target - cur
	var horiz_to := Vector2(to_target.x, to_target.z)
	var horiz_dist := horiz_to.length()
	var dist_3d := to_target.length()

	if m.tactical_stage == 0:
		# Check contact within 2.6 m of downed firefighter
		if dist_3d <= RIT_CONTACT_RADIUS or (horiz_dist <= RIT_CONTACT_RADIUS and absf(to_target.y) <= 2.2):
			m.tactical_stage = 1
			m.tactical_timer = 0.0
			m.cur_speed = 0.0
			m.rit_entry_timer = 0.0
			if horiz_dist > 0.05:
				m.work_yaw = atan2(-horiz_to.x, -horiz_to.y)
			_hold_tool(m, "")
			if not rit_contact_established:
				rit_contact_established = true
				var rescuer_count := maxi(rit_rescuer_roles.size(), 1)
				var contact_msg := "COMMAND FROM RIT — CONTACT MADE WITH DOWNED FIREFIGHTER! TRANSFILL AIR CONNECTED, PREPARING EXTRACTION!"
				_show_crew_bubble(m, contact_msg, 6.0)
				rit_contact_made.emit(rit_target, rescuer_count)
				crew_radio_callout.emit("CAPT. LINDHOLM (RIT)", contact_msg)
			_set_member_pose_transform(m, cur, m.cur_yaw)
			return

		var inside := _is_rit_inside_building(cur)
		if _should_trigger_rit_forcible_entry(m, cur, inside, horiz_dist):
			m.rit_entry_swung = true
			m.rit_entry_timer = 1.45
			if m.rig != null and m.rit_tool_id != "":
				m.rig.trigger_tool_action(m.rit_tool_id)

		# Advance rapidly straight toward target_pos (slight flank offset only when closing within 3.8 m)
		var goal := _rit_flank_spot(rit_target, cur, m.rit_slot) if horiz_dist <= 3.8 else rit_target
		var delta_xz := Vector2(goal.x - cur.x, goal.z - cur.z)
		var step_dist := delta_xz.length()
		if step_dist > 0.02:
			var dir := delta_xz / step_dist
			var want_yaw := atan2(-dir.x, -dir.y)
			m.cur_yaw = rotate_toward(m.cur_yaw, want_yaw, 8.5 * dt)
			var base_spd := RIT_SPEED_INSIDE if inside else RIT_SPEED_OUTSIDE
			var turn_scale := clampf(1.3 - absf(angle_difference(m.cur_yaw, want_yaw)) * 0.65, 0.35, 1.0)
			var desired_spd := base_spd * turn_scale
			m.cur_speed = move_toward(m.cur_speed, desired_spd, 9.5 * dt)
			var step_len := minf(m.cur_speed * dt, step_dist)
			var cur2 := Vector2(cur.x, cur.z)
			var next2 := cur2 + dir * step_len
			var new_horiz := Vector2(rit_target.x - next2.x, rit_target.z - next2.y).length()
			var gy := _ground_y(next2.x, next2.y)
			var desired_y := gy
			if absf(rit_target.y - gy) > 0.25:
				var hi_blend := 14.0 if inside else 9.5
				var blend := 1.0 - smoothstep(1.5, hi_blend, new_horiz)
				desired_y = lerpf(gy, rit_target.y, blend)
			var ny := move_toward(cur.y, desired_y, maxf(m.cur_speed * 0.95, 3.2) * dt)
			m.phase = fposmod(m.phase + step_len * PI / 0.88, TAU * 64.0)
			_set_member_pose_transform(m, Vector3(next2.x, ny, next2.y), m.cur_yaw)
		else:
			_set_member_pose_transform(m, cur, m.cur_yaw)
	else:
		# Kneeling/assist stance beside downed firefighter — transfill air connected
		m.tactical_timer += dt
		m.cur_speed = move_toward(m.cur_speed, 0.0, 10.0 * dt)
		if horiz_dist > 0.05:
			m.work_yaw = atan2(-horiz_to.x, -horiz_to.y)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 6.0 * dt)
		var ny := move_toward(cur.y, rit_target.y if absf(rit_target.y - _ground_y(cur.x, cur.z)) > 0.25 else _ground_y(cur.x, cur.z), 3.0 * dt)
		_set_member_pose_transform(m, Vector3(cur.x, ny, cur.z), m.cur_yaw)
		if dist_3d > RIT_CONTACT_RADIUS + 1.4:
			m.tactical_stage = 0
			m.tactical_timer = 0.0


func update_reading_smoke_reaction(vvdc: Dictionary, fire_center: Vector3) -> void:
	## Real-world "Reading Smoke" crew tactical reaction:
	##   - BACKDRAFT_INRUSH / BACKDRAFT (or inrush_pull > 0.35): nearby crew retreats 5-8 m out of
	##     the doorway flow path and crouches low in protective stance.
	##   - VENT_LIMITED_PUMPING: exterior Engine 9 crew holds defensive caution outside the door
	##     while Chief / Company Officer tracks the eaves.
	##   - WATER_STEAM_SHIFT / SUPPRESSION_STEAM: crew transitions into overhaul readiness stance.
	if not _is_setup or members.is_empty():
		return
	if vvdc.is_empty():
		_clear_smoke_reaction()
		return

	var posture := _classify_smoke_posture(vvdc)
	var prev_posture := _smoke_posture
	var center_shifted := fire_center.distance_to(_smoke_fire_center) > 14.0
	_smoke_posture = posture
	_smoke_fire_center = fire_center

	if posture == "":
		_clear_smoke_reaction()
		return

	_add_clearance_zone(Rect2(_xz(fire_center), Vector2.ZERO).grow(32.0))

	match posture:
		"BACKDRAFT_RETREAT":
			var fire2 := _xz(fire_center)
			var entering := (prev_posture != "BACKDRAFT_RETREAT") or center_shifted
			var speaker_m: CrewMember = null
			for idx in range(members.size()):
				var m := members[idx]
				if m.is_player_role or m.state == CrewState.SEATED or m.state == CrewState.RIT_RESCUE:
					continue
				var cur2 := _xz(m.body.position)
				var dist_fire := cur2.distance_to(fire2)
				if dist_fire > SMOKE_BACKDRAFT_RADIUS:
					continue
				if speaker_m == null or m.role == "officer" or m.role == "chief_c4":
					speaker_m = m
				m.smoke_stance = "backdraft_retreat"
				if entering or not m.smoke_retreat_active:
					m.smoke_retreat_target = _compute_backdraft_retreat_spot(m, fire_center, idx)
					m.smoke_retreat_active = true
					m.smoke_crouching = false
					m.route.clear()
			if _smoke_last_announced_posture != "BACKDRAFT_RETREAT":
				_smoke_last_announced_posture = "BACKDRAFT_RETREAT"
				var msg := "BACKDRAFT INRUSH! CLEAR THE DOORWAY FLOW PATH — FALL BACK AND GET LOW!"
				if speaker_m != null:
					_show_crew_bubble(speaker_m, msg, 5.0)
				crew_radio_callout.emit("CAPT. LINDHOLM", msg)

		"VENT_LIMITED_CAUTION":
			var fire2 := _xz(fire_center)
			var speaker_m: CrewMember = null
			for m in members:
				if m.is_player_role or m.state == CrewState.SEATED or m.state == CrewState.RIT_RESCUE:
					continue
				var dist_fire := _xz(m.body.position).distance_to(fire2)
				m.smoke_retreat_active = false
				m.smoke_crouching = false
				if m.role == "officer" or m.role == "chief_c4":
					if dist_fire <= SMOKE_EAVES_RADIUS:
						m.smoke_stance = "track_eaves"
						if speaker_m == null or m.role == "chief_c4":
							speaker_m = m
				elif dist_fire <= SMOKE_CAUTION_RADIUS:
					m.smoke_stance = "defensive_caution"
			if _smoke_last_announced_posture != "VENT_LIMITED_CAUTION":
				_smoke_last_announced_posture = "VENT_LIMITED_CAUTION"
				var msg := "VENT-LIMITED PUMPING SMOKE — ENGINE 9 HOLD DEFENSIVE OUTSIDE THE DOOR! WATCHING THE EAVES!"
				if speaker_m != null:
					_show_crew_bubble(speaker_m, msg, 5.0)
				crew_radio_callout.emit("CHIEF VANCE (C4)", msg)

		"OVERHAUL_READY":
			var fire2 := _xz(fire_center)
			var speaker_m: CrewMember = null
			for m in members:
				if m.is_player_role or m.state == CrewState.SEATED or m.state == CrewState.RIT_RESCUE:
					continue
				m.smoke_retreat_active = false
				m.smoke_crouching = false
				if _xz(m.body.position).distance_to(fire2) <= SMOKE_EAVES_RADIUS:
					m.smoke_stance = "overhaul_ready"
					if speaker_m == null or m.role == "officer":
						speaker_m = m
			if _smoke_last_announced_posture != "OVERHAUL_READY":
				_smoke_last_announced_posture = "OVERHAUL_READY"
				var msg := "STEAM CONVERSION CONFIRMED — WATER ON THE FIRE! CREW TRANSITION TO OVERHAUL READINESS!"
				if speaker_m != null:
					_show_crew_bubble(speaker_m, msg, 5.0)
				crew_radio_callout.emit("CAPT. LINDHOLM", msg)


func get_smoke_reaction_state() -> Dictionary:
	var retreating: Array[String] = []
	var crouching: Array[String] = []
	var stances: Dictionary = {}
	for m in members:
		if m.smoke_retreat_active:
			retreating.append(m.role)
		if m.smoke_crouching:
			crouching.append(m.role)
		if m.smoke_stance != "":
			stances[m.role] = m.smoke_stance
	return {
		"posture": _smoke_posture,
		"fire_center": _smoke_fire_center,
		"retreating_roles": retreating,
		"crouching_roles": crouching,
		"stances": stances,
	}


func _clear_smoke_reaction() -> void:
	_smoke_posture = ""
	_smoke_fire_center = Vector3.ZERO
	_smoke_last_announced_posture = ""
	for m in members:
		m.smoke_stance = ""
		m.smoke_retreat_active = false
		m.smoke_retreat_target = Vector3.ZERO
		m.smoke_crouching = false


func _classify_smoke_posture(vvdc: Dictionary) -> String:
	var inrush_pull := maxf(
		float(vvdc.get("inrush_pull", 0.0)),
		maxf(float(vvdc.get("inward_suction", 0.0)), float(vvdc.get("backdraft_inrush_strength", 0.0)))
	)
	if inrush_pull > 0.35 or bool(vvdc.get("backdraft_inrush", false)) or bool(vvdc.get("backdraft_active", false)):
		return "BACKDRAFT_RETREAT"

	var tokens: Array[String] = []
	for key: String in ["stage", "regime", "regime_name", "vvdc_regime", "fire_regime", "state", "backdraft_stage"]:
		var v: Variant = vvdc.get(key, null)
		if v is String and not (v as String).strip_edges().is_empty():
			tokens.append((v as String).strip_edges().to_upper().replace("-", "_").replace(" ", "_"))

	for tok: String in tokens:
		if tok in ["BACKDRAFT_INRUSH", "BACKDRAFT", "BACKDRAFT_BLAST", "BACKDRAFT_DETONATED", "SMOKE_EXPLOSION", "INRUSH", "DEFLAGRATION"]:
			return "BACKDRAFT_RETREAT"
	for tok: String in tokens:
		if tok in ["VENT_LIMITED_PUMPING", "VENT_LIMITED", "PUMPING", "BREATHING", "BLACK_FIRE"]:
			return "VENT_LIMITED_CAUTION"
	for tok: String in tokens:
		if tok in ["WATER_STEAM_SHIFT", "SUPPRESSION_STEAM", "WATER_ON_FIRE", "STEAM_SHIFT", "KNOCKDOWN"]:
			return "OVERHAUL_READY"

	if bool(vvdc.get("backdraft_primed", false)):
		return "VENT_LIMITED_CAUTION"
	if float(vvdc.get("steam_fraction", 0.0)) >= 0.45 or bool(vvdc.get("steam_shift", false)):
		return "OVERHAUL_READY"
	return ""


func _compute_backdraft_retreat_spot(m: CrewMember, fire_center: Vector3, slot_idx: int) -> Vector3:
	## Computes a clean 5.5-7.8 m retreat spot moving backward & slightly off the doorway flow-path axis.
	var cur2 := _xz(m.body.position)
	var fire2 := _xz(fire_center)
	var away := cur2 - fire2
	if away.length_squared() < 0.04:
		away = Vector2(sin(m.cur_yaw), cos(m.cur_yaw))
	away = away.normalized()
	var perp := Vector2(-away.y, away.x)
	var side_sign := -1.0 if (slot_idx % 2 == 0) else 1.0
	var base_dir := (away + perp * (side_sign * 0.24)).normalized()

	var best := cur2 + base_dir * SMOKE_RETREAT_TARGET
	var found_clear := false
	for dist_m: float in [SMOKE_RETREAT_TARGET, 5.8, 7.4]:
		for deg: float in [0.0, 22.0 * side_sign, -22.0 * side_sign, 42.0 * side_sign, -42.0 * side_sign]:
			var cand := cur2 + base_dir.rotated(deg_to_rad(deg)) * dist_m
			if not _point_in_any_building(cand, 0.95) and cand.distance_to(fire2) >= cur2.distance_to(fire2) + 4.5:
				best = cand
				found_clear = true
				break
		if found_clear:
			break
	if not found_clear:
		best = _push_outside_buildings(best, 0.95)
	return _grounded(best)


func _step_smoke_reaction(m: CrewMember, dt: float) -> bool:
	if _smoke_posture == "" or m.smoke_stance == "":
		return false

	var cur := m.body.position
	var cur2 := _xz(cur)
	var fire2 := _xz(_smoke_fire_center)
	var to_fire := fire2 - cur2
	var fire_yaw := atan2(-to_fire.x, -to_fire.y) if to_fire.length_squared() > 0.04 else m.cur_yaw

	if m.smoke_stance == "backdraft_retreat" and m.smoke_retreat_active:
		var goal := m.smoke_retreat_target
		var delta_xz := Vector2(goal.x - cur.x, goal.z - cur.z)
		var dist := delta_xz.length()
		if dist <= 0.40:
			m.cur_speed = move_toward(m.cur_speed, 0.0, 10.0 * dt)
			m.cur_yaw = rotate_toward(m.cur_yaw, fire_yaw, 7.0 * dt)
			m.smoke_crouching = true
			m.state = CrewState.ON_SCENE_WORK
			_set_member_pose_transform(m, Vector3(cur.x, _ground_y(cur.x, cur.z), cur.z), m.cur_yaw)
		else:
			var dir := delta_xz / dist
			var want_yaw := atan2(-dir.x, -dir.y)
			m.cur_yaw = rotate_toward(m.cur_yaw, want_yaw, 9.0 * dt)
			var desired_spd := SMOKE_RETREAT_SPEED * clampf(dist / 1.0, 0.45, 1.0)
			m.cur_speed = move_toward(m.cur_speed, desired_spd, 10.0 * dt)
			var step_len := minf(m.cur_speed * dt, dist)
			var next2 := cur2 + dir * step_len
			if not _call_obbs.is_empty():
				next2 = _push_outside_buildings(next2, WALK_CLEARANCE)
			var ny := move_toward(cur.y, _ground_y(next2.x, next2.y), maxf(m.cur_speed, 1.5) * 0.6 * dt)
			m.phase = fposmod(m.phase + step_len * PI / 0.88, TAU * 64.0)
			m.smoke_crouching = false
			m.state = CrewState.ON_SCENE_MOVE
			_set_member_pose_transform(m, Vector3(next2.x, ny, next2.y), m.cur_yaw)
		return true

	if m.smoke_stance == "track_eaves":
		m.cur_speed = move_toward(m.cur_speed, 0.0, 7.5 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, fire_yaw, 5.5 * dt)
		m.state = CrewState.ON_SCENE_WORK
		_set_member_pose_transform(m, Vector3(cur.x, _ground_y(cur.x, cur.z), cur.z), m.cur_yaw)
		return true

	if m.smoke_stance == "defensive_caution":
		var dist_fire := cur2.distance_to(fire2)
		if dist_fire < SMOKE_DEFENSIVE_STANDOFF - 1.0 and m.role != "driver":
			var away := (cur2 - fire2).normalized() if dist_fire > 0.2 else Vector2(sin(m.cur_yaw), cos(m.cur_yaw))
			var hold_pt := _push_outside_buildings(fire2 + away * SMOKE_DEFENSIVE_STANDOFF, 1.0)
			m.target_pos = _grounded(hold_pt)
			m.work_yaw = fire_yaw
			_move_toward_target(m, dt, CrewState.ON_SCENE_WORK)
		else:
			m.cur_speed = move_toward(m.cur_speed, 0.0, 7.5 * dt)
			m.cur_yaw = rotate_toward(m.cur_yaw, fire_yaw, 5.5 * dt)
			m.state = CrewState.ON_SCENE_WORK
			_set_member_pose_transform(m, Vector3(cur.x, _ground_y(cur.x, cur.z), cur.z), m.cur_yaw)
		return true

	# "overhaul_ready" lets normal movement/orders proceed while driving overhaul-ready posture in _animate_member
	return false


# --- V13-B1 Incident Command Orders -----------------------------------------------------------------------------

func execute_command_order(order_id: String, target_pos: Vector3 = Vector3.INF) -> Dictionary:
	## Puts the crew on a command order now, whatever they were doing. While Engine 9 is rolling the order is
	## held until it stops. `target_pos` is the player's mark; INF lets the crew pick (nearest plug, the fire...).
	## Returns {ok, speaker, ack} and sends the same words out as crew_action_report, refusals included.
	var id := order_id.strip_edges().to_lower()
	if not _is_setup or not (id in COMMAND_ORDERS):
		return {"ok": false, "speaker": "", "ack": ""}
	var res: Dictionary
	match id:
		"hydrant": res = _order_crewmate("hydrant", id, target_pos)
		"attack_line": res = _order_crewmate("nozzle", id, target_pos)
		"sizeup_search": res = _order_crewmate("officer", id, target_pos)
		"amr_triage": res = _begin_amr_order(target_pos)
		_: res = _begin_regroup()
	if bool(res["ok"]):
		_last_order = id
	crew_action_report.emit(str(res["speaker"]), str(res["ack"]))
	return res


## Centre of the live structure fire, or INF when nothing is burning.
func get_burning_fire_pos() -> Vector3:
	return _fire_engine.call("get_fire_center") as Vector3 if _structure_fire_burning() else Vector3.INF


func is_clear_of_buildings(p: Vector2, margin: float) -> bool:
	_add_clearance_zone(Rect2(p, Vector2.ZERO).grow(ROUTE_MARGIN))
	return _building_clearance(p) >= margin


func get_last_order() -> String:
	return _last_order


func _active_order_ids() -> Dictionary:
	var out := {}
	for role: String in _orders:
		out[role] = _orders[role]["id"]
	return out


func _reply(ok: bool, speaker: String, ack: String, m: CrewMember = null) -> Dictionary:
	if m != null and not m.is_player_role:
		_show_crew_bubble(m, ack, 5.5)
	return {"ok": ok, "speaker": speaker, "ack": ack}


func _order_crewmate(role: String, id: String, target: Vector3) -> Dictionary:
	var m := get_member(role)
	var who := str(ROLE_SPEAKERS[role])
	if m.is_player_role:
		return _reply(false, who, "Negative Command — you're riding the %s position, that job is yours!" % role)
	var order := {"id": id, "target": target, "started": false}
	if absf(_e9_speed()) > BOARD_SPEED_THRESHOLD:
		if _orders.has(role):
			_drop_order(m)
		_orders[role] = order
		return _reply(true, who, "Copy Command — %s is on it as soon as Engine 9 stops!" % who.get_slice(" ", 1), m)
	return _begin_order(m, order)


## Starts a held order once Engine 9 has stopped, and ends a running one when it drives off.
## Returns true while the crewmate is out working an order.
func _update_order(m: CrewMember, on_scene_ready: bool) -> bool:
	if not _orders.has(m.role):
		return false
	var order: Dictionary = _orders[m.role]
	if absf(_e9_speed()) > BOARD_SPEED_THRESHOLD:
		if bool(order["started"]):
			_drop_order(m)
		return false
	if not bool(order["started"]):
		if _has_active_call() and not on_scene_ready:
			return false                              # Stopped in traffic on the way there
		var res := _begin_order(m, order)
		if not bool(res["ok"]):
			_orders.erase(m.role)
			crew_action_report.emit(str(res["speaker"]), str(res["ack"]))
			return false
	return true


func _begin_order(m: CrewMember, order: Dictionary) -> Dictionary:
	match str(order["id"]):
		"hydrant": return _begin_hydrant_order(m, order)
		"attack_line": return _begin_attack_order(m, order)
	return _begin_sizeup_order(m, order)


## Where a crewmate sets off from: beside the cab when still aboard (or left far behind), else where they stand.
func _order_start(m: CrewMember) -> Vector2:
	if m.state != CrewState.SEATED and _xz(m.body.position).distance_to(_xz(_e9_world_pos())) < 320.0:
		return _xz(m.body.position)
	var door := _xz(_e9_world_xf() * m.dismount_local)
	_add_clearance_zone(Rect2(door, Vector2.ZERO).grow(ROUTE_MARGIN))
	return _push_outside_buildings(door, WALK_CLEARANCE)


func _commit_order(m: CrewMember, order: Dictionary, start: Vector2, route: Array[Vector3], target: Vector2, look_at: Vector3) -> void:
	order["started"] = true
	_orders[m.role] = order
	if start.distance_to(_xz(m.body.position)) > 0.05 or m.state == CrewState.SEATED:
		_set_member_pose_transform(m, _grounded(start), m.cur_yaw)
	m.route = route
	m.target_pos = _grounded(target)
	m.action_target = look_at
	var look := _xz(look_at) - target
	if look.length_squared() > 0.01:
		m.work_yaw = atan2(-look.x, -look.y)
	m.state = CrewState.ON_SCENE_MOVE
	m.talk_timer = 0.0
	m.tactical_stage = 0
	m.tactical_timer = 0.0
	m.stall_timer = 0.0
	m.best_wp_dist = INF
	m.waypoints.clear()
	m.waypoint_idx = 0
	m.reported_action = false
	m.backup_active = false
	m.backup_target_role = ""
	m.backup_braced = false
	m.scene_task = str(order["id"])


func _drop_order(m: CrewMember) -> void:
	_orders.erase(m.role)
	m.route.clear()
	m.scene_task = ""
	if m.role == "hydrant":
		_hide_supply_hose()
		hydrant_supply_active = false
	elif m.role == "nozzle":
		_hide_attack_hose_and_water()
		_attack_target = Vector3.INF
		_attack_dry = false


func _begin_hydrant_order(m: CrewMember, order: Dictionary) -> Dictionary:
	var e9 := _e9_world_pos()
	var target: Vector3 = order["target"]
	if world_data == null or world_data.hydrants.is_empty():
		return _reply(false, "FF Brooks", "Negative Command — no hydrant on the map out here!", m)
	var info := world_data.find_nearest_hydrant(e9.x, e9.z)
	if target.is_finite():
		var marked := world_data.find_nearest_hydrant(target.x, target.z)
		if float(marked["dist_m"]) <= HYDRANT_PICK_RADIUS:
			info = marked
	var plug := _xz(info["pos"] as Vector3)
	if plug.distance_to(_xz(e9)) > HYDRANT_MAX_LAY:
		return _reply(false, "FF Brooks", "Negative Command — nearest hydrant is past the end of our 5-inch!", m)
	if hydrant_supply_active and plug.distance_to(_xz(_hydrant_cache_pos)) < 0.5:
		return _reply(true, "FF Brooks", "Copy Command — that hydrant's already ours, 5-inch supply is charged to Engine 9!", m)

	var start := _order_start(m)
	_add_clearance_zone(Rect2(start, Vector2.ZERO).expand(plug).grow(ROUTE_MARGIN))
	var side := (_xz(e9) - plug).normalized() if plug.distance_to(_xz(e9)) > 0.5 else Vector2.RIGHT
	var stand := _push_outside_buildings(plug + side * 1.05, 0.95)
	var plan := _plan_route(start, stand)
	if not bool(plan["ok"]):
		return _reply(false, "FF Brooks", "Negative Command — I can't find a way through to that hydrant!", m)
	_hide_supply_hose()
	hydrant_supply_active = false
	_hydrant_cache_pos = _grounded(plug)
	_hydrant_cache_valid = true
	_reported_events.erase("hydrant_secured")
	_commit_order(m, order, start, plan["pts"], stand, _hydrant_cache_pos)
	return _reply(true, "FF Brooks", "Copy Command — Brooks en route to nearest hydrant with 5-inch supply!", m)


func _begin_attack_order(m: CrewMember, order: Dictionary) -> Dictionary:
	var e9 := _xz(_e9_world_pos())
	var start := _order_start(m)
	var mark: Vector3 = order["target"]
	var aim := Vector3.INF
	var spot: Vector2
	var ack := "Copy Command — Reyes advancing 1.75-inch attack line to Alpha side!"
	if mark.is_finite():
		var gy := _ground_y(mark.x, mark.z)
		aim = Vector3(mark.x, clampf(mark.y, gy + 0.4, gy + 14.0), mark.z)
		spot = _attack_spot_for(_xz(aim), e9, start)
		ack = "Copy Command — Reyes advancing 1.75-inch attack line to your mark!"
	elif _has_active_call():
		_attack_target = Vector3.INF
		aim = _resolve_fire_aim_pos()
		var cpos := _call_pos()
		var approach := (e9 - _xz(cpos)).normalized() if e9.distance_to(_xz(cpos)) > 1.0 else Vector2(0.0, 1.0)
		spot = _compute_nozzle_attack_spot(_e9_world_pos(), cpos, approach, Vector2(-approach.y, approach.x))

	var dry := not aim.is_finite()
	if dry:
		aim = _e9_world_xf() * Vector3(0.0, 1.5, -24.0)
		spot = _xz(_e9_world_xf() * Vector3(-2.0, 0.0, -12.0))
		ack = "Copy Command — Reyes stretching a 1.75-inch line off Engine 9, give me a target!"
	elif spot.distance_to(e9) > PRECONNECT_REACH:
		spot = e9 + (spot - e9).normalized() * PRECONNECT_REACH
		dry = spot.distance_to(_xz(aim)) > STREAM_REACH
		if dry:
			ack = "Copy Command — Reyes stretching the 1.75-inch as far as it goes, we need Engine 9 closer!"
	_add_clearance_zone(Rect2(start, Vector2.ZERO).expand(spot).grow(ROUTE_MARGIN))
	spot = _push_outside_buildings(spot, 1.35)
	var plan := _plan_route(start, spot)
	if not bool(plan["ok"]):
		return _reply(false, "FF Reyes", "Negative Command — I can't get a line through to there!", m)

	_shut_nozzle()
	_attack_dry = dry
	_attack_target = aim if mark.is_finite() else Vector3.INF
	_fire_aim_pos = aim
	_attack_hose_update_t = HOSE_UPDATE_INTERVAL
	_attack_hose_last_tip = Vector3.INF
	_reported_events.erase("water_on_fire")
	_commit_order(m, order, start, plan["pts"], spot, aim)
	return _reply(true, "FF Reyes", ack, m)


func _begin_sizeup_order(m: CrewMember, order: Dictionary) -> Dictionary:
	var e9_pos := _e9_world_pos()
	var start := _order_start(m)
	var mark: Vector3 = order["target"]
	var around := Vector3.INF
	var around_obb: Array = []
	if mark.is_finite() and _xz(mark).distance_to(_xz(e9_pos)) <= SIZEUP_MAX_DIST:
		around = mark
	elif not _has_active_call():
		around = e9_pos
	if around.is_finite():
		_add_clearance_zone(Rect2(_xz(around), Vector2.ZERO).grow(60.0))
		if around == mark:
			around_obb = _building_at(_xz(mark), 8.0)
		if not _has_active_call():
			_slice_roads(_xz(around), 60.0)
	var stops := _build_360_perimeter_waypoints(e9_pos, around, around_obb)
	var plan := {"ok": false, "pts": [] as Array[Vector3]}
	while not stops.is_empty():
		plan = _plan_route(start, _xz(stops[0]))
		if bool(plan["ok"]):
			break
		stops.remove_at(0)
	if stops.is_empty():
		return _reply(false, "Capt. Lindholm", "Negative Command — no safe way around that one on foot!", m)

	var look_at := around
	if not around.is_finite():
		look_at = _resolve_fire_aim_pos() if not _target_building_obb.is_empty() else _call_pos()
	elif not around_obb.is_empty():
		look_at = _grounded(around_obb[0] as Vector2)
	sizeup_360_complete = false
	_reported_events.erase("sizeup_360")
	_commit_order(m, order, start, plan["pts"], _xz(stops[0]), look_at)
	m.waypoints = stops
	return _reply(true, "Capt. Lindholm", "Copy Command — Lindholm initiating 360 perimeter & primary search support!", m)


func _begin_amr_order(target: Vector3) -> Dictionary:
	var lead := amr_medics[0]
	var has_call := _has_active_call()
	var patient := _nearest_patient_pos(target, HYDRANT_PICK_RADIUS) if target.is_finite() \
		else _nearest_patient_pos(_call_pos() if has_call else _e9_world_pos(), PATIENT_SEARCH_RADIUS)
	var curbside := not patient.is_finite()
	if curbside:
		var at := _xz(_e9_world_xf() * Vector3(4.6, 0.0, 3.5))
		if target.is_finite():
			at = _xz(target)
		elif has_call and (_is_amr_call(active_call) or _xz(_call_pos()).distance_to(_xz(_e9_world_pos())) > ON_SCENE_RADIUS):
			at = _xz(_call_pos())
		_add_clearance_zone(Rect2(at, Vector2.ZERO).grow(ROUTE_MARGIN))
		patient = _grounded(_push_outside_buildings(at, 1.6))
	if _amr_deployed and _amr_patient_pos.distance_to(patient) < 1.5:
		_orders["amr"] = {"id": "amr_triage", "target": target, "started": true}
		return _reply(true, "AMR Medic 309", "Medic 309 copy — we're already working there, Command!", lead)
	_add_clearance_zone(Rect2(_xz(patient), Vector2.ZERO).grow(ROUTE_MARGIN))
	_orders["amr"] = {"id": "amr_triage", "target": target, "started": true}
	_amr_curbside = curbside
	_reported_events.erase("amr_patient_care")
	_deploy_amr_medics(patient)
	return _reply(true, "AMR Medic 309", "Medic 309 copy — paramedics staging curbside triage now!" if curbside \
		else "Medic 309 copy — paramedics moving to the patient now!", lead)


## Brings Engine 9's crew back to the rig. Medics stay with their patient, a charged supply line stays in,
## and Chief Vance holds the Command Post whenever there is one.
func _begin_regroup() -> Dictionary:
	var officer := get_member("officer")
	var speaker := officer if not officer.is_player_role else get_member("driver")
	var who := str(ROLE_SPEAKERS[speaker.role])
	for m in get_active_engine9_crew():
		if m.state == CrewState.SEATED:
			_orders.erase(m.role)                     # Aboard already: just forget any held order
			continue
		if m.role == "nozzle":
			_shut_nozzle()
			_attack_target = Vector3.INF
		var xf := _e9_world_xf()
		var post := _xz(xf * (PUMP_PANEL_LOCAL if m.role == "driver" else m.dismount_local))
		var start := _order_start(m)
		_add_clearance_zone(Rect2(start, Vector2.ZERO).expand(post).grow(ROUTE_MARGIN))
		post = _push_outside_buildings(post, WALK_CLEARANCE)
		var plan := _plan_route(start, post)
		var order := {"id": "regroup", "target": Vector3.INF, "started": true}
		_commit_order(m, order, start, plan["pts"], post, _grounded(post) - xf.basis.z * 5.0)
		if m.role == "driver":
			m.work_yaw = atan2(-xf.basis.x.x, -xf.basis.x.z)
	return _reply(true, who, "Copy Command — all Engine 9 companies regrouping at the rig and standing by!", speaker)


func _step_order(m: CrewMember, dt: float) -> void:
	if str(_orders[m.role]["id"]) != "regroup":
		match m.role:
			"hydrant": _step_hydrant_tactics(m, dt)
			"nozzle": _step_nozzle_tactics(m, dt)
			"officer": _step_officer_360_tactics(m, dt)
		return
	_move_toward_target(m, dt, CrewState.ON_SCENE_WORK if m.role == "driver" else CrewState.STATION_IDLE)
	if m.role == "nozzle" and _attack_hose_mi.visible:
		if m.state == CrewState.STATION_IDLE:
			_hide_attack_hose_and_water()
		else:
			_attack_hose_update_t += dt
			if _attack_hose_update_t >= HOSE_UPDATE_INTERVAL:
				_attack_hose_update_t = 0.0
				_update_attack_hose(m)


func _attack_line_working() -> bool:
	return _is_fire_call(active_call) or _orders.has("nozzle")


## Stops the stream but keeps the hose in Reyes's hands.
func _shut_nozzle() -> void:
	attack_water_flowing = false
	_water_arc_mi.visible = false
	_water_mist_mm.visible = false


func _sizeup_order_report() -> String:
	var out := "Capt. Lindholm: 360 complete — "
	out += "fire showing, " if _structure_fire_burning() else "no active fire showing, "
	out += "entry on the Alpha side, "
	var host := get_parent()
	if host != null:
		for ch in host.get_children():
			if not (ch.has_method("get_victims") and ch.has_method("get_rescue_status")):
				continue
			var inside := 0
			var located := 0
			for v: Dictionary in ch.call("get_victims"):
				if not bool(v["rescued"]):
					inside += 1
					located += int(bool(v["located"]))
			if inside > 0:
				return out + "%d %s still inside, %d located. Primary search is a go!" % [inside, "victim" if inside == 1 else "victims", located]
			if int((ch.call("get_rescue_status") as Dictionary)["total"]) > 0:
				return out + "all victims are out!"
	return out + "no victims reported!"


## Closest scene patient, or rescued fire victim at triage. INF when there is none within `radius`.
func _nearest_patient_pos(from: Vector3, radius: float) -> Vector3:
	var best := Vector3.INF
	var best_d := radius
	var host := get_parent()
	if host == null:
		return best
	for ch in host.get_children():
		var found: Array[Vector3] = []
		if ch.has_method("get_scene_npcs"):
			for npc: Dictionary in ch.call("get_scene_npcs"):
				if str(npc.get("role", "")) == "patient":
					found.append(npc.get("pos", Vector3.INF) as Vector3)
		elif ch.has_method("get_victims"):
			for v: Dictionary in ch.call("get_victims"):
				if bool(v["rescued"]):
					found.append(v["pos"] as Vector3)
		for p in found:
			var d := _xz(p).distance_to(_xz(from)) if p.is_finite() else INF
			if d < best_d:
				best_d = d
				best = _grounded(_xz(p))
	return best


## A stand 8 m or more from `aim`, outside every building, with no other building in the way of the stream.
func _attack_spot_for(aim: Vector2, e9: Vector2, from: Vector2) -> Vector2:
	_add_clearance_zone(Rect2(aim, Vector2.ZERO).grow(ROUTE_MARGIN))
	var home := _building_at(aim, 1.5)
	for radius: float in [NOZZLE_STANDOFF_TARGET, 10.0, 13.0, 17.0, 21.0]:
		var best := Vector2.INF
		var best_score := INF
		for k in range(20):
			var p := aim + Vector2.from_angle(TAU * k / 20.0) * radius
			var score := p.distance_to(e9) + p.distance_to(from) * 0.3
			if score >= best_score or _building_clearance(p) < 1.35 or (not home.is_empty() and _obb_signed_dist(p, home) < 4.0):
				continue
			if _stream_blocked(p, aim, home):
				continue
			best = p
			best_score = score
		if best.is_finite():
			return best
	return _push_outside_buildings(aim, NOZZLE_STANDOFF_TARGET)     # Deep inside a big building: off its nearest wall


func _stream_blocked(from: Vector2, aim: Vector2, home: Array) -> bool:
	var steps := ceili(from.distance_to(aim) / 1.5)
	for b: Array in _call_obbs:
		if b == home or (b[0] as Vector2).distance_to(aim) > float(b[3]) + STREAM_REACH:
			continue
		for i in range(1, steps):
			if _obb_signed_dist(from.lerp(aim, float(i) / steps), b) < 0.0:
				return true
	return false


# --- V13-B1 Routes Around Buildings -----------------------------------------------------------------------------

func _xz(p: Vector3) -> Vector2:
	return Vector2(p.x, p.z)


func _grounded(p: Vector2) -> Vector3:
	return Vector3(p.x, _ground_y(p.x, p.y), p.y)


## Distance to the nearest building wall, negative inside. Only accurate up to 2 m.
func _building_clearance(p: Vector2) -> float:
	var best := INF
	for b: Array in _call_obbs:
		var reach := float(b[3]) + 2.0
		if p.distance_squared_to(b[0] as Vector2) < reach * reach:
			best = minf(best, _obb_signed_dist(p, b))
	return best


func _building_at(p: Vector2, slack: float) -> Array:
	var best: Array = []
	var best_d := slack
	for b: Array in _call_obbs:
		var d := _obb_signed_dist(p, b)
		if d < best_d:
			best_d = d
			best = b
	return best


## Adds the buildings in `zone` to the ones the crew steers around.
func _add_clearance_zone(zone: Rect2) -> void:
	for done in _clear_zones:
		if done.encloses(zone):
			return
	_ensure_building_index()
	_clear_zones.append(zone)
	var known := {}
	for b: Array in _call_obbs:
		known[b[0]] = true
	var lo := Vector2i((zone.position / OBB_BUCKET).floor())
	var hi := Vector2i((zone.end / OBB_BUCKET).floor())
	for y in range(lo.y, hi.y + 1):
		for x in range(lo.x, hi.x + 1):
			for b: Array in _obb_buckets.get(Vector2i(x, y), []):
				if not known.has(b[0]):
					known[b[0]] = true
					_call_obbs.append(b)
	if not STATION_BAY.has_point(_xz(_e9_world_pos())):   # With the rig in the bay the crew works in there
		for b: Array in STATION_OBBS:
			if not known.has(b[0]) and zone.intersects(Rect2((b[0] as Vector2) - (b[1] as Vector2), (b[1] as Vector2) * 2.0)):
				_call_obbs.append(b)


## Parked rigs near the crew. Only routes avoid them.
func _rig_obbs() -> Array:
	var out: Array = []
	var rigs: Array = [[_e9_world_xf(), Vector2(1.3, 4.75)]]
	var host := get_parent()
	if host != null:
		for ch in host.get_children():
			var units: Variant = ch.get("active_responding_units")
			if units is Array:
				for u: Variant in (units as Array) + [ch.get("station9_c4_root")]:
					if is_instance_valid(u) and u is Node3D:
						rigs.append([(u as Node3D).global_transform if (u as Node3D).is_inside_tree() else (u as Node3D).transform, Vector2(1.2, 3.4)])
	for rig: Array in rigs:
		var xf: Transform3D = rig[0]
		var half: Vector2 = rig[1]
		out.append([_xz(xf.origin), half, atan2(-xf.basis.x.z, xf.basis.x.x), half.length()])
	return out


## Shortest walk between two points that stays clear of buildings and parked rigs: {ok, pts}.
## `pts` are the corners to pass; the last one is `to`.
func _plan_route(from: Vector2, to: Vector2) -> Dictionary:
	var pts: Array[Vector3] = []
	var leaving := STATION_BAY.has_point(from)
	if STATION_BAY.has_point(to):
		if leaving:
			return {"ok": true, "pts": pts}
		var way_in := _plan_route(from, BAY_EXIT[1])
		(way_in["pts"] as Array).append(_grounded(BAY_EXIT[0]))
		return way_in
	if leaving:
		for p: Vector2 in BAY_EXIT:
			pts.append(_grounded(p))
		from = BAY_EXIT[1]
	var area := Rect2(from, Vector2.ZERO).expand(to).grow(ROUTE_MARGIN)
	_add_clearance_zone(area)
	var grid := AStarGrid2D.new()
	grid.region = Rect2i(Vector2i.ZERO, Vector2i((area.size / ROUTE_CELL).ceil()) + Vector2i.ONE)
	grid.cell_size = Vector2.ONE * ROUTE_CELL
	grid.offset = area.position
	grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_ONLY_IF_NO_OBSTACLES
	grid.default_compute_heuristic = AStarGrid2D.HEURISTIC_OCTILE
	grid.default_estimate_heuristic = AStarGrid2D.HEURISTIC_OCTILE
	grid.update()
	for b: Array in _call_obbs:
		_block_cells(grid, b, ROUTE_CLEARANCE)
	for b: Array in STATION_OBBS:
		_block_cells(grid, b, 0.6)
	for b: Array in _rig_obbs():
		_block_cells(grid, b, 0.4)
	var a := _open_cell(grid, from)
	var z := _open_cell(grid, to)
	if a.x < 0 or z.x < 0:
		return {"ok": false, "pts": pts}
	var cells := grid.get_id_path(a, z)
	if cells.is_empty():
		return {"ok": false, "pts": pts}
	# Keep only the cells where the way actually turns
	var anchor := 0
	for i in range(1, cells.size()):
		if i + 1 < cells.size() and _cells_see(grid, cells[anchor], cells[i + 1]):
			continue
		anchor = i
		pts.append(_grounded(grid.get_point_position(cells[i])))
	if cells.size() > 1 and from.distance_to(to) > 2.0:
		pts[-1] = _grounded(to)
	else:
		pts.append(_grounded(to))
	return {"ok": true, "pts": pts}


func _block_cells(grid: AStarGrid2D, obb: Array, clearance: float) -> void:
	var c: Vector2 = (obb[0] as Vector2) - grid.offset
	var r := Vector2.ONE * (float(obb[3]) + clearance)
	var lo := Vector2i(((c - r) / ROUTE_CELL).floor()).max(Vector2i.ZERO)
	var hi := Vector2i(((c + r) / ROUTE_CELL).ceil()).min(grid.region.size - Vector2i.ONE)
	for y in range(lo.y, hi.y + 1):
		for x in range(lo.x, hi.x + 1):
			if _obb_signed_dist(grid.offset + Vector2(x, y) * ROUTE_CELL, obb) < clearance:
				grid.set_point_solid(Vector2i(x, y))


func _open_cell(grid: AStarGrid2D, p: Vector2) -> Vector2i:
	var at := Vector2i(((p - grid.offset) / ROUTE_CELL).round())
	for ring in range(0, 5):
		var best := Vector2i(-1, -1)
		var best_d := INF
		for y in range(-ring, ring + 1):
			for x in range(-ring, ring + 1):
				var c := at + Vector2i(x, y)
				if maxi(absi(x), absi(y)) != ring or not grid.is_in_boundsv(c) or grid.is_point_solid(c):
					continue
				var d := grid.get_point_position(c).distance_to(p)
				if d < best_d:
					best_d = d
					best = c
		if best.x >= 0:
			return best
	return Vector2i(-1, -1)


func _cells_see(grid: AStarGrid2D, a: Vector2i, b: Vector2i) -> bool:
	var steps := maxi(absi(b.x - a.x), absi(b.y - a.y)) * 2
	for i in range(1, steps):
		if grid.is_point_solid(Vector2i(Vector2(a).lerp(Vector2(b), float(i) / steps).round())):
			return false
	return true


func _move_toward_target(m: CrewMember, dt: float, arrived_state: CrewState) -> void:
	var cur := m.body.position
	while not m.route.is_empty() and _xz(m.route[0]).distance_to(_xz(cur)) <= 0.7:
		m.route.remove_at(0)
		m.best_wp_dist = INF
		m.stall_timer = 0.0
	var on_route := not m.route.is_empty()
	var goal := m.route[0] if on_route else m.target_pos
	var ordered := _orders.has("amr" if m.is_amr_medic else m.role)
	var delta_xz := Vector2(goal.x - cur.x, goal.z - cur.z)
	var dist := delta_xz.length()
	if dist <= 0.35 and not on_route:
		m.cur_speed = move_toward(m.cur_speed, 0.0, 8.0 * dt)
		m.cur_yaw = rotate_toward(m.cur_yaw, m.work_yaw, 5.0 * dt)
		var settled := _xz(cur).move_toward(_xz(m.target_pos), maxf(m.cur_speed, 1.0) * dt)   # Last step, not a snap
		if settled.distance_to(_xz(m.target_pos)) < 0.01:
			m.state = arrived_state
		_set_member_pose_transform(m, _grounded(settled), m.cur_yaw)
		return

	if arrived_state == CrewState.ON_SCENE_WORK:
		m.state = CrewState.ON_SCENE_MOVE
	var dir := delta_xz / dist
	var want_yaw := atan2(-dir.x, -dir.y)
	m.cur_yaw = rotate_toward(m.cur_yaw, want_yaw, 6.5 * dt)
	var desired_spd := m.move_speed * (ORDER_RUN_BOOST if ordered else 1.0) * (1.0 if on_route else clampf(dist / 1.5, 0.35, 1.0))
	# Turn into the run first: going sideways while the hips still spin drags the planted boot along
	desired_spd *= clampf(1.25 - absf(angle_difference(m.cur_yaw, want_yaw)) * 0.9, 0.10, 1.0)
	m.cur_speed = move_toward(m.cur_speed, desired_spd, (3.2 if desired_spd > m.cur_speed else 6.0) * dt)
	var step := minf(m.cur_speed * dt, dist)
	var cur2 := Vector2(cur.x, cur.z)
	var next2 := cur2 + dir * step
	var clearance := WALK_CLEARANCE
	if ordered:
		# Ease out to the full clearance instead of snapping. Inside a building there is no wall to be pushed from.
		clearance = minf(WALK_CLEARANCE, _building_clearance(cur2) + step)
	if (_on_scene_deployed or ordered) and clearance > step * 0.5 and not _call_obbs.is_empty():
		var pushed := _push_outside_buildings(next2, clearance)
		var progress := (pushed - cur2).dot(dir)
		if progress < step * 0.45:
			# Smooth wall-slide steering around building corners (preferring exterior away from target building)
			var tang_a := Vector2(-dir.y, dir.x)
			var tang_b := -tang_a
			var cand_a := _push_outside_buildings(cur2 + (dir * 0.35 + tang_a * 0.95).normalized() * step, clearance)
			var cand_b := _push_outside_buildings(cur2 + (dir * 0.35 + tang_b * 0.95).normalized() * step, clearance)
			var score_a := (cand_a - cur2).length() + (0.25 if not _target_building_obb.is_empty() and cand_a.distance_squared_to(_target_building_obb["center"] as Vector2) > cur2.distance_squared_to(_target_building_obb["center"] as Vector2) else 0.0)
			var score_b := (cand_b - cur2).length() + (0.25 if not _target_building_obb.is_empty() and cand_b.distance_squared_to(_target_building_obb["center"] as Vector2) > cur2.distance_squared_to(_target_building_obb["center"] as Vector2) else 0.0)
			pushed = cand_a if score_a >= score_b else cand_b
		if (pushed - cur2).length() < step * 0.22:
			m.stall_timer += dt
		next2 = pushed
	var new_dist := Vector2(goal.x - next2.x, goal.z - next2.y).length()
	if new_dist < m.best_wp_dist - 0.12:
		m.best_wp_dist = new_dist
		m.stall_timer = 0.0
	else:
		m.stall_timer += dt
	var ny := _ground_y(next2.x, next2.y)
	if absf(ny - cur.y) < 0.72:                # Step smoothly onto curbs, porches & stair treads
		ny = move_toward(cur.y, ny, maxf(m.cur_speed, 1.2) * 0.55 * dt)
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
	var nozzle_tip := _hose_end_world_pos(m)
	# Braced, the line has to stay on the coupling through every sweep; on the run nobody sees 30 cm
	if not force and _attack_hose_last_tip.is_finite() and nozzle_tip.distance_to(_attack_hose_last_tip) < (0.04 if m.tactical_stage >= 1 else 0.30):
		return
	_attack_hose_last_tip = nozzle_tip
	var start_w := _e9_world_xf() * CROSSLAY_PORT_LOCAL
	var pts := _sample_grounded_hose_polyline(start_w, nozzle_tip, 0.042, 0.34, 18)
	_attack_hose_mi.mesh = _build_hose_tube_mesh(pts, 0.032, Color("#c92020"), Color("#242830"), true)
	_attack_hose_mi.visible = true


func _nozzle_tip_world_pos(m: CrewMember) -> Vector3:
	if m.rig.attached_tool_id != "" and m.rig.is_inside_tree():
		return m.rig.get_tool_tip()
	return m.body.position + Basis(Vector3.UP, m.cur_yaw) * Vector3(0.14, 0.94 if m.tactical_stage >= 1 else 1.06, -0.56)


func _hose_end_world_pos(m: CrewMember) -> Vector3:
	## The coupling behind the nozzle.
	if m.rig.attached_tool_id != "" and m.rig.is_inside_tree():
		return m.rig.get_tool_butt()
	return _nozzle_tip_world_pos(m)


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
	var tip := _nozzle_tip_world_pos(m)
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
	var tip := _nozzle_tip_world_pos(nozzle)
	_water_arc_base_yaw = atan2(tip.x - _fire_aim_pos.x, tip.z - _fire_aim_pos.z)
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


# --- Crew poses -------------------------------------------------------------------------------------------------
# FirefighterCharacterAAA walks, breathes, turns the head and holds the nozzle. Everything below is laid over its pose of
# the same tick. Positions are in the rig's own space: metres, feet on Y = 0, facing -Z.

func _animate_member(m: CrewMember, dt: float) -> void:
	_update_contact_ao(m)
	if not _pose_due(m, dt):
		return
	var d := m.anim_dt
	m.anim_dt = 0.0
	var t := _time + m.mood
	if m.state == CrewState.SEATED:
		_hold_tool(m, "")
		if m.wrench != null:
			m.wrench.visible = false
		if m.chock_prop != null:
			m.chock_prop.visible = false
		m.kneel_w = 0.0
		m.still_w = 0.0
		m.palm_w.fill(0.0)
		m.prev_pos = Vector3.INF
		_pose_seated(m, t)
		if _face_due(m, d):
			m.rig.update_face(m.face_dt)
			m.face_dt = 0.0
		return
	m.vis_root.position.y = 0.0

	var rit_mode := m.state == CrewState.RIT_RESCUE
	var rit_assisting := rit_mode and m.tactical_stage >= 1
	var rit_tool := m.rit_tool_id if (rit_mode and not rit_assisting) else ""
	var rit_swinging := rit_mode and not rit_assisting and m.rit_entry_timer > 0.0

	var working := m.state == CrewState.ON_SCENE_WORK
	var standing := m.cur_speed < 0.05
	var look := _glance(m, t) * (1.0 if standing else 0.35)     # (yaw, pitch)
	var reach := [NO_REACH, NO_REACH]                           # left & right glove
	var elbows := Vector3(0.55, -1.0, 0.25)                     # which way the elbows point; mirrored for the left
	var backup_mode := (not rit_mode) and m.backup_active and m.state in [CrewState.ON_SCENE_MOVE, CrewState.ON_SCENE_WORK]
	var backup_bracing := backup_mode and working and m.backup_braced and not m.smoke_crouching
	var on_line := (not rit_mode) and (not backup_mode) and m.role == "nozzle" and _attack_line_working() and m.state in [CrewState.ON_SCENE_MOVE, CrewState.ON_SCENE_WORK]
	var braced := on_line and working and not m.smoke_crouching
	var hydrant_kneeling := (not rit_mode) and (not backup_mode) and m.role == "hydrant" and working and m.tactical_stage == 1
	var driver_chocking := (not rit_mode) and m.role == "driver" and working and m.tactical_stage == 1
	var kneeling := hydrant_kneeling or driver_chocking or rit_assisting
	var smoke_crouch := (not rit_mode) and m.smoke_crouching

	if rit_mode:
		if rit_assisting:
			look = Vector2(0.0, -0.45)
		else:
			look = Vector2(0.0, -0.04)
	elif m.state == CrewState.TALKING:
		# Eyes on the player, small nods, hands that come up with a phrase and rest between two
		look = Vector2(sin(t * 1.3) * 0.07, sin(t * 4.6) * 0.045 * (0.5 + 0.5 * sin(t * 0.9)))
		if fposmod(t * 0.31, 1.0) < 0.72:
			reach[1] = Vector3(0.25 + 0.05 * sin(t * 2.3), 1.13 + 0.055 * sin(t * 3.7), -0.36 - 0.035 * sin(t * 2.9))
		if fposmod(t * 0.31 + 0.45, 1.0) < 0.40:
			reach[0] = Vector3(-0.24 - 0.04 * sin(t * 2.6), 1.09 + 0.045 * sin(t * 3.1), -0.33)
	elif smoke_crouch:
		# Backdraft protective crouch: ducked low, gloved arms shielding helmet & facepiece
		look = Vector2(0.0, -0.22)
		reach = [Vector3(-0.18, 0.98, -0.32), Vector3(0.19, 1.02, -0.30)]
		elbows = Vector3(0.85, -0.45, -0.25)
	elif m.smoke_stance == "track_eaves" and standing:
		# Chief / Officer reading smoke at the roofline & eaves with lapel mic keyed
		reach[1] = PALM_MIC
		look = Vector2(sin(t * 0.85) * 0.42, 0.36 + sin(t * 1.05) * 0.08)
	elif m.smoke_stance == "defensive_caution" and standing and not braced:
		# Exterior Engine 9 crew holding defensive caution outside the door
		reach = [PALM_STRAP * Vector3(-1.0, 1.0, 1.0), PALM_STRAP]
		look = Vector2(sin(t * 0.7) * 0.20, 0.08)
	elif m.smoke_stance == "overhaul_ready" and standing and not braced:
		# Overhaul readiness stance after steam conversion
		reach = [PALM_STRAP * Vector3(-1.0, 1.0, 1.0), PALM_MIC if m.role in ["officer", "chief_c4"] else PALM_STRAP]
		look = Vector2(sin(t * 0.9) * 0.35, 0.06)
	elif braced:
		var aim := _fire_aim_pos - m.body.position
		look = Vector2(0.0, clampf(atan2(aim.y - 1.1, maxf(Vector2(aim.x, aim.z).length(), 1.0)) + 0.06, -0.25, 0.50))
	elif backup_mode and working:
		# Back-Up Firefighter: braced against 1.75" nozzle reaction OR hand-over-hand feeding hose slack around door corner
		if backup_bracing:
			var jitter := sin(t * 14.0) * 0.012
			reach = [Vector3(-0.14, 0.72 + jitter, -0.44), Vector3(0.14, 0.78 - jitter, -0.36)]
			elbows = Vector3(0.75, -0.65, 0.35)
			look = Vector2(0.0, 0.04)
		else:
			var feed := sin(t * 3.8)
			reach = [Vector3(-0.16, 0.86 + 0.03 * feed, -0.38 - 0.09 * feed), Vector3(0.16, 0.86 - 0.03 * feed, -0.38 + 0.09 * feed)]
			elbows = Vector3(0.70, -0.75, 0.28)
			look = Vector2(sin(t * 1.1) * 0.14, -0.06)
	elif working:
		match m.role:
			"officer":                                          # Lapel mic up, reading eaves/smoke & directing nozzle crew
				reach[1] = PALM_MIC
				if sizeup_360_complete and fposmod(t * 0.24, 1.0) < 0.38:
					reach[0] = Vector3(-0.18, 1.24 + 0.03 * sin(t * 2.4), -0.54)
				look = Vector2(sin(t * 0.85) * 0.55, 0.12 + sin(t * 1.1) * 0.10)
			"chief_c4":                                         # Marker on the C4 board, glancing up at the scene
				var up := smoothstep(0.45, 0.85, sin(t * 0.65))
				reach[1] = (Vector3(0.14, 1.20, -0.50) + Vector3(0.11 * sin(t * 1.4), 0.07 * sin(t * 2.8), 0.0)).lerp(Vector3(0.22, 1.08, -0.34), up)
				reach[0] = Vector3(-0.13, 1.06, -0.32)
				look = Vector2(-0.10 + 0.12 * sin(t * 1.4), -0.30).lerp(Vector2(0.55, 0.05), up)
			"driver":                                           # One hand on the throttle, the other from valve to valve
				var valve := _care_hand(t * 0.55, [Vector3(0.0, 0.0, 0.0), Vector3(0.13, -0.10, 0.0), Vector3(0.05, 0.12, -0.02), Vector3(0.16, 0.05, 0.0)])
				reach[0] = Vector3(-0.17, 1.16 + 0.006 * sin(t * 2.2), -0.36)
				reach[1] = Vector3(0.10, 1.20, -0.37) + Vector3(valve.x, valve.y, valve.z)
				var check := smoothstep(0.55, 0.8, sin(t * 0.5))
				look = Vector2(-0.12 - valve.x * 1.6, -0.20 + valve.y).lerp(Vector2(0.75, 0.0), check)
			"hydrant":
				if not hydrant_kneeling:
					reach[0] = PALM_HIP * Vector3(-1.0, 1.0, 1.0)
					elbows = Vector3(1.0, -0.15, 0.55)
					look.y -= 0.14
			"nozzle":
				reach = [PALM_STRAP * Vector3(-1.0, 1.0, 1.0), PALM_STRAP]
	elif standing:
		# At ease: arms hang most of the time, then a habit of their own for a few seconds
		var beat := fposmod(t / 15.0, 1.0)
		if beat > 0.42 and beat < 0.80:
			match m.role:
				"officer", "hydrant":
					reach = [PALM_HIP * Vector3(-1.0, 1.0, 1.0), PALM_HIP]
					elbows = Vector3(1.0, -0.15, 0.55)
				"nozzle":
					reach = [PALM_STRAP * Vector3(-1.0, 1.0, 1.0), PALM_STRAP]
				"chief_c4":
					reach[1] = PALM_MIC
					look.x = 0.25
				"driver":
					reach[0] = PALM_STRAP * Vector3(-1.0, 1.0, 1.0)

	var active_tool := rit_tool if rit_tool != "" else ("hoseline" if on_line else "")
	_hold_tool(m, active_tool)
	m.rig.is_spraying = braced and attack_water_flowing
	var rig_aiming := braced or rit_swinging
	var rig_crouching := (braced and attack_water_flowing) or backup_bracing or smoke_crouch
	if _face_due(m, d):
		m.watch_at = _attention(m, t, m.face_dt, braced, standing)
		m.face_dt = 0.0
	_look_at(m, m.watch_at, look)
	_step_rig(m, d, look, active_tool, rig_aiming, rig_crouching)

	m.kneel_w = move_toward(m.kneel_w, 1.0 if kneeling else 0.0, d / 0.45)
	m.still_w = move_toward(m.still_w, 1.0 if standing and not braced and not backup_bracing and not kneeling and not smoke_crouch else 0.0, d / 0.6)
	if m.still_w > 0.0:
		_shift_weight(m, t, smoothstep(0.0, 1.0, m.still_w))
	if m.kneel_w > 0.0:
		var w := smoothstep(0.0, 1.0, m.kneel_w)
		if rit_assisting:
			# RIT kneeling assist: transfill SCBA air connection & downed-firefighter harness check
			var assist_l := _care_hand(t * 0.9, [Vector3(-0.18, 0.40, -0.52), Vector3(-0.14, 0.44, -0.56), Vector3(-0.20, 0.38, -0.48)])
			var assist_r := _care_hand(t * 0.85 + 1.1, [Vector3(0.16, 0.46, -0.50), Vector3(0.10, 0.42, -0.55), Vector3(0.18, 0.44, -0.47)])
			var watch_pt := Vector3(0.0, 0.40, -0.56)
			_pose_body(m, w, Vector3(0.0, 0.50, -0.02), Vector3(-0.34, 0.0, 0.0), Vector3(-0.44, 0.0, 0.0), [_sole(-0.16, -0.38), _knee_down(0.14, 0.02)], watch_pt)
			reach = [assist_l, assist_r]
			elbows = Vector3(0.85, -0.55, 0.32)
		elif driver_chocking:
			# Eng. Cole kneeling beside A171 left-rear duals placing fore & aft yellow wheel chocks!
			var chock_phase := clampf(m.tactical_timer / CHOCK_KNEEL_DURATION, 0.0, 1.0)
			var lateral := lerpf(-0.22, 0.22, smoothstep(0.35, 0.65, chock_phase))
			var press := 0.04 * sin(t * 5.2)
			var chock_local := Vector3(lateral, 0.14 + press * 0.4, -0.56 - absf(press))
			if m.chock_prop != null:
				m.chock_prop.transform = Transform3D(Basis(Vector3.UP, -PI * 0.5), chock_local)
			_pose_body(m, w, Vector3(0.0, 0.48, -0.02), Vector3(-0.38, 0.0, 0.0), Vector3(-0.48, lateral * 0.35, 0.0), [_sole(-0.16, -0.38), _knee_down(0.13, 0.02)], chock_local)
			reach = [chock_local + Vector3(-0.11, 0.05, 0.04), chock_local + Vector3(0.11, 0.05, 0.04)]
			elbows = Vector3(0.85, -0.55, 0.30)
		elif hydrant_kneeling and m.wrench != null:
			# Hydrant wrench: the handle sweeps over the nut, both gloves ride on it
			var plug := m.body.transform.affine_inverse() * m.action_target
			var nut := Vector3(clampf(plug.x, -0.15, 0.15), 0.90, clampf(plug.z, -1.20, -0.90))
			var turn := 0.42 * sin(t * 4.4)
			var bar := Basis(Vector3.UP, turn)
			m.wrench.transform = Transform3D(bar, nut)
			_pose_body(m, w, Vector3(0.0, 0.50, 0.0), Vector3(-0.16, turn * 0.10, 0.0), Vector3(-0.34, turn * 0.22, 0.0), [_sole(-0.15, -0.40), _knee_down(0.11, 0.0)], nut)
			reach = [nut + bar * Vector3(-0.005, 0.02, 0.36), nut + bar * Vector3(0.005, 0.02, 0.46)]
			elbows = Vector3(0.9, -0.7, 0.3)
	if m.wrench != null:
		m.wrench.visible = hydrant_kneeling and m.kneel_w > 0.6
	if m.chock_prop != null:
		m.chock_prop.visible = driver_chocking and m.kneel_w > 0.45
	_reach(m, d, reach, elbows, 90.0 if (hydrant_kneeling or driver_chocking) else 11.0)


func _animate_amr_medic(m: CrewMember, dt: float) -> void:
	## Jog in on planted boots, sink into the working pose, and treat with both gloves on what they are working on.
	_update_contact_ao(m)
	if not _pose_due(m, dt):
		return
	var d := m.anim_dt
	m.anim_dt = 0.0
	var t := _time + m.mood
	var look := _glance(m, t) * (1.0 if m.cur_speed < 0.05 else 0.3)
	var watch := Vector3.INF
	if m.state == CrewState.TALKING:
		watch = _player_eyes()
	elif m.state == CrewState.ON_SCENE_MOVE and _eyes_of(m).distance_to(_amr_patient_pos) < 14.0:
		watch = _amr_patient_pos + Vector3(0.0, 0.5, 0.0)     # Sizing the patient up on the way in
	_look_at(m, watch, look * (0.3 if m.state == CrewState.TALKING else 1.0))
	_step_rig(m, d, look, "", false, false)
	m.still_w = move_toward(m.still_w, 1.0 if m.cur_speed < 0.05 and m.care_w < 0.01 else 0.0, d / 0.6)
	if m.still_w > 0.0:
		_shift_weight(m, t, smoothstep(0.0, 1.0, m.still_w))
	var w := smoothstep(0.0, 1.0, m.care_w)
	m.bvm.visible = false
	if w <= 0.0:
		return
	var care := _amr_care_pose(m)
	_pose_body(m, w, care["at"], care["hips"], care["chest"], care["feet"], care["watch"])
	var palms: Array = [care["palm_l"], care["palm_r"]]
	for i in range(2):
		_arm_to(m, i, palms[i], Vector3(0.85 if i == 1 else -0.85, -0.55, 0.35), w)
	# The bag-valve mask only exists while it is in use, and gives under the glove that squeezes it
	if bool(care["has_bag"]) and w > 0.6:
		var squeeze := 1.0 - 0.34 * float(care["bag"])
		var at: Vector3 = (palms[1] as Vector3) + Vector3(0.0, -0.02, 0.0)
		m.bvm.transform = Transform3D(Basis.looking_at((palms[0] as Vector3) + Vector3(0.05, -0.05, 0.0) - at).scaled_local(Vector3(squeeze, squeeze, 1.0)), at)
		m.bvm.visible = true


func _pose_due(m: CrewMember, dt: float) -> bool:
	## Every tick up close, every 2nd beyond 22 m, every 3rd beyond 45 m, never when culled.
	m.anim_dt = minf(m.anim_dt + dt, 0.1)
	m.anim_tick += 1
	var gap := m.body.position.distance_to(_cam_pos) if _cam_pos.is_finite() else 0.0
	if gap > CULL_DIST + CULL_MARGIN + 5.0 and m.role != "nozzle" and m.state != CrewState.RIT_RESCUE:     # Water leaves from Reyes's nozzle at any range; RIT always animates
		m.prev_pos = Vector3.INF
		return false
	return m.anim_tick % (1 if gap < 22.0 else (2 if gap < 45.0 else 3)) == 0


func _face_due(m: CrewMember, d: float) -> bool:
	## Adds d to face_dt. True when it is time to spend that on the face: on every pose up close, at FACE_FAR_HZ far away.
	m.face_dt += d
	if not _cam_pos.is_finite() or m.body.position.distance_squared_to(_cam_pos) < FACE_FULL_DIST * FACE_FULL_DIST:
		return true
	return m.face_dt > 0.95 / FACE_FAR_HZ      # Just under a period, or rounding would skip every other one


func _step_rig(m: CrewMember, d: float, look: Vector2, tool: String, aiming: bool, crouching: bool) -> void:
	# The speed the body really moved at, so a planted boot stays where it is whatever steering or a wall did to the step
	var v := (m.body.position - m.prev_pos) / d if m.prev_pos.is_finite() else Vector3.ZERO
	m.prev_pos = m.body.position
	v.y = 0.0
	if v.length() > 9.0:                      # Put somewhere else, not walked there
		v = Vector3.ZERO
	m.rig.head_yaw = look.x
	m.rig.update_animation(d, v.rotated(Vector3.UP, -m.cur_yaw), true, crouching, false, 0.0, look.y, tool, aiming)


func _hold_nozzle(m: CrewMember, on: bool) -> void:
	_hold_tool(m, "hoseline" if on else "")


func _hold_tool(m: CrewMember, tool_id: String) -> void:
	if m == null or m.rig == null:
		return
	if m.rig.attached_tool_id == tool_id:
		return
	if tool_id != "":
		m.rig.attach_tool_visual(tool_id, null)
		_configure_visual_layers(m.rig.ToolSocketR)
	else:
		var old := m.rig.clear_tool_visual()
		if old != null:
			old.queue_free()


func _look_at(m: CrewMember, at: Vector3, look: Vector2) -> void:
	## Eyes on a world point (INF: wherever `look` says). Nods and small scans of the pose stay on top of it.
	m.rig.look_target_world = at
	if not at.is_finite():
		m.rig.gaze_bias = Vector2.ZERO
	elif m.state == CrewState.TALKING:
		m.rig.gaze_bias = look
	else:
		m.rig.gaze_bias = Vector2(look.x * 0.25, 0.0)


func _attention(m: CrewMember, t: float, d: float, braced: bool, standing: bool) -> Vector3:
	## The world point this crewmate's eyes are on, INF when the pose itself knows better (gauges, command board, patient).
	var here := _eyes_of(m)
	var player := _player_eyes()
	var gap := here.distance_to(player) if player.is_finite() else INF
	m.notice_t = maxf(0.0, m.notice_t - d)
	if gap > NOTICE_DIST + 2.0:
		m.player_near = false
	elif gap < NOTICE_DIST and not m.player_near:
		m.player_near = true
		m.notice_t = NOTICE_HOLD

	if m.state == CrewState.TALKING:
		return player
	if m.state == CrewState.RIT_RESCUE or m.smoke_crouching or m.smoke_retreat_active:
		return Vector3.INF
	var fire := _fire_seat(here)
	if braced:
		return fire
	if m.notice_t > 0.0:
		return player

	var beat := fposmod(t / 11.0, 1.0)
	if m.smoke_stance == "track_eaves":              # Mostly the roofline, as posed, and down to the seat of it
		return fire if beat < 0.30 else Vector3.INF
	if m.smoke_stance in ["defensive_caution", "overhaul_ready"] and standing:
		return fire if beat < 0.55 else Vector3.INF

	match m.state:
		CrewState.ON_SCENE_MOVE, CrewState.ON_SCENE_WORK:
			var working := m.state == CrewState.ON_SCENE_WORK
			if m.backup_active:                             # Back-Up FF watches nozzleman & fire/corner
				if m.backup_target_role == "player" and player.is_finite():
					return fire if (m.backup_braced and beat < 0.55 and fire.is_finite()) else player
				var noz_m := get_member("nozzle")
				if noz_m != null and not noz_m.is_player_role:
					return fire if (m.backup_braced and beat < 0.55 and fire.is_finite()) else _eyes_of(noz_m)
			match m.role:
				"officer":                                  # Reads smoke/eaves on 360° and tracks nozzle crew once complete
					if not m.waypoints.is_empty() and beat < 0.45:
						var eaves := 6.0 if _call_type() in ["structure_fire", "commercial_fire"] or _structure_fire_burning() else 1.5
						return Vector3(m.action_target.x, m.body.position.y + eaves, m.action_target.z)
					if working and sizeup_360_complete and beat >= 0.70 and beat < 0.90:
						var noz_m2 := get_member("nozzle")
						if _is_player_on_hoseline() and player.is_finite():
							return player
						if noz_m2 != null and not noz_m2.is_player_role:
							return _eyes_of(noz_m2)
					if working and beat < 0.70:
						return fire
				"nozzle":
					return fire
				"chief_c4":                                 # In step with the marker leaving the board
					if working and sin(t * 0.65) > 0.65:
						return fire
				"driver":                                   # In step with the glance off the gauges
					if working and sin(t * 0.5) > 0.67:
						return fire
				"hydrant":
					if working and beat < 0.40:
						return _e9_world_xf() * STEAMER_INTAKE_LOCAL
					if working and beat > 0.55 and beat < 0.80:
						return fire
		CrewState.STATION_IDLE:
			if standing:
				var peer := _peer_to_watch(m, here)
				if peer != null and peer.state == CrewState.TALKING:
					return _eyes_of(peer)
				if gap < 2.6 or (gap < NOTICE_DIST and beat > 0.55 and beat < 0.75):
					return player
				if peer != null and beat > 0.12 and beat < 0.34:
					return _eyes_of(peer)
	return Vector3.INF


func _peer_to_watch(m: CrewMember, here: Vector3) -> CrewMember:
	## Whoever is talking nearby, otherwise the nearest crewmate on foot.
	var best: CrewMember = null
	var best_d := PEER_DIST
	for o in members:
		if o == m or o.is_player_role or not o.body.visible or o.state == CrewState.SEATED:
			continue
		var gap := here.distance_to(_eyes_of(o))
		if gap >= PEER_DIST:
			continue
		if o.state == CrewState.TALKING:
			return o
		if gap < best_d:
			best_d = gap
			best = o
	return best


func _eyes_of(m: CrewMember) -> Vector3:
	var at := m.body.global_position if m.body.is_inside_tree() else m.body.position
	return at + Vector3(0.0, EYE_HEIGHT - 0.55 * m.kneel_w, 0.0)


func _player_eyes() -> Vector3:
	if not is_instance_valid(player_ref) or not player_ref.is_inside_tree() or not player_ref.is_visible_in_tree():
		return Vector3.INF
	var at := player_ref.global_position
	at.y = float(player_ref.call("get_head_world_y")) if player_ref.has_method("get_head_world_y") else at.y + EYE_HEIGHT
	return at


func _fire_seat(from: Vector3) -> Vector3:
	## What is burning, or INF when nothing is or it is too far off to be looked at.
	var at := Vector3.INF
	if _smoke_posture != "":
		at = _smoke_fire_center
	elif _attack_line_working():
		at = _fire_aim_pos
	return at if at.is_finite() and at != Vector3.ZERO and from.distance_to(at) < ON_SCENE_RADIUS else Vector3.INF


static func _glance(m: CrewMember, t: float) -> Vector2:
	## Look at something for about three seconds, then at something else.
	var k := floorf(t / 3.1)
	var f := smoothstep(0.0, 0.22, t / 3.1 - k)
	var out := Vector2.ZERO
	for j in range(2):
		var n := (k + j) * 12.9898 + m.mood * 7.7
		out += Vector2((fposmod(sin(n) * 43758.55, 1.0) - 0.5) * 1.15, (fposmod(sin(n * 1.7) * 24634.63, 1.0) - 0.55) * 0.22) * (f if j == 1 else 1.0 - f)
	return out


func _shift_weight(m: CrewMember, t: float, w: float) -> void:
	## Contrapposto: the hips settle over one leg, the other knee softens, and every dozen seconds the sides change.
	var s := clampf(2.4 * sin(t * 0.24), -1.0, 1.0)
	s *= 1.5 - 0.5 * s * s
	var ankles := [_ankle_xf(m, 0), _ankle_xf(m, 1)]
	m.pelvis.position += Vector3(0.040 * s, -0.002 - 0.009 * absf(s), 0.0) * w
	m.pelvis.quaternion = (Quaternion(Vector3.BACK, 0.050 * s * w) * Quaternion(Vector3.UP, -0.05 * s * w) * m.pelvis.quaternion).normalized()
	m.spine.quaternion = (Quaternion(Vector3.BACK, -0.070 * s * w) * m.spine.quaternion).normalized()
	for i in range(2):
		var xf: Transform3D = ankles[i]
		xf.origin.z += (-0.035 if (i == 0) == (fposmod(m.mood, 2.0) < 1.0) else 0.035) * w
		_leg_to(m, i, xf)


func _pose_seated(m: CrewMember, t: float) -> void:
	## Cab posture: pelvis on the cushion (seat_local.y = 1.38 -> eye ~2.06 m, helmet top ~2.34 m inside the 2.53 m Pierce cab
	## roof), thighs forward, knees bent 90 deg, gloves on the wheel or on the thighs.
	m.vis_root.position.y = -0.90
	m.pelvis.transform = Transform3D(Basis(Vector3.RIGHT, -0.06), Vector3(0.0, 0.94, 0.0))
	m.spine.quaternion = Quaternion(Vector3.RIGHT, 0.05 + 0.012 * sin(t * 1.9))
	m.chest.quaternion = Quaternion.IDENTITY
	var look := _glance(m, t) * (0.35 if m.role == "driver" else 0.8)
	m.rig.Neck.quaternion = Quaternion.from_euler(Vector3(look.y, look.x, 0.0) * 0.4)
	m.head.quaternion = Quaternion.from_euler(Vector3(look.y, look.x, 0.0) * 0.6)
	for i in range(2):
		var sx := -1.0 if i == 0 else 1.0
		var s := "L" if i == 0 else "R"
		(m.rig.joints["Hip" + s] as Node3D).quaternion = Quaternion.from_euler(Vector3(1.42, 0.0, sx * 0.05))
		(m.rig.joints["Knee" + s] as Node3D).quaternion = Quaternion(Vector3.RIGHT, -1.42)
		(m.rig.joints["Ankle" + s] as Node3D).quaternion = Quaternion.IDENTITY
		if m.role == "driver":
			_arm_to(m, i, Vector3(sx * 0.19, 1.23, -0.54), Vector3(sx * 0.7, -1.0, 0.0), 1.0)
		else:
			_arm_to(m, i, Vector3(sx * 0.125, 1.065, -0.29), Vector3(sx, -0.5, 0.4), 1.0)


func _reach(m: CrewMember, d: float, goal: Array, elbows: Vector3, follow: float) -> void:
	## Gloves travel to a new place and back into the swing instead of jumping. follow: how tightly they track a moving goal.
	for i in range(2):
		var to: Vector3 = goal[i]
		var side := Vector3(-1.0 if i == 0 else 1.0, 1.0, 1.0)
		if to.is_finite():
			var k := 1.0 - exp(-follow * d) if m.palm_w[i] > 0.0 else 1.0
			m.palm[i] = m.palm[i].lerp(to, k)
			m.pole[i] = m.pole[i].lerp(elbows * side, k)
		m.palm_w[i] = move_toward(m.palm_w[i], 1.0 if to.is_finite() else 0.0, d / 0.50)
		if m.palm_w[i] > 0.0:
			_arm_to(m, i, m.palm[i], m.pole[i], smoothstep(0.0, 1.0, m.palm_w[i]))


func _pose_body(m: CrewMember, w: float, at: Vector3, hips: Vector3, back: Vector3, feet: Array, watch: Vector3) -> void:
	## Hips, back, boots and eyes of a working posture, faded in by w. feet: an ankle transform for each leg.
	var ankles := [_ankle_xf(m, 0), _ankle_xf(m, 1)]
	m.pelvis.transform = m.pelvis.transform.interpolate_with(Transform3D(Basis.from_euler(hips), at), w)
	m.spine.quaternion = m.spine.quaternion.slerp(Quaternion.from_euler(back), w)
	for i in range(2):
		_leg_to(m, i, (ankles[i] as Transform3D).interpolate_with(feet[i], w))
	var trunk := m.pelvis.transform * m.spine.transform * m.chest.transform
	var eye := trunk * (m.rig.Neck.position + m.head.position + Vector3(0.0, 0.12, 0.0))
	var gaze := trunk.basis.inverse() * (watch - eye)
	var turn := Vector3(clampf(atan2(gaze.y, Vector2(gaze.x, gaze.z).length()), -0.70, 0.95), clampf(atan2(-gaze.x, -gaze.z), -0.95, 0.95), 0.0)
	m.rig.Neck.quaternion = m.rig.Neck.quaternion.slerp(Quaternion.from_euler(turn * 0.45), w)
	m.head.quaternion = m.head.quaternion.slerp(Quaternion.from_euler(turn * 0.55), w)


## Ankle of a boot flat on the ground.
static func _sole(x: float, z: float) -> Transform3D:
	return Transform3D(Basis(Vector3.UP, -signf(x) * 0.14), Vector3(x, 0.11, z))


## Ankle of a leg whose knee is on the ground below the hip, toes tucked under.
static func _knee_down(x: float, z: float) -> Transform3D:
	return Transform3D(Basis(Vector3.RIGHT, -1.35), Vector3(x, 0.23, z + 0.20))


static func _ankle_xf(m: CrewMember, i: int) -> Transform3D:
	var s := "L" if i == 0 else "R"
	return m.pelvis.transform * (m.rig.joints["Hip" + s] as Node3D).transform * (m.rig.joints["Knee" + s] as Node3D).transform * (m.rig.joints["Ankle" + s] as Node3D).transform


static func _leg_to(m: CrewMember, i: int, ankle: Transform3D) -> void:
	var s := "L" if i == 0 else "R"
	var hip := m.rig.joints["Hip" + s] as Node3D
	var knee := m.rig.joints["Knee" + s] as Node3D
	var foot := m.rig.joints["Ankle" + s] as Node3D
	var limb := _bend(m.pelvis.transform * hip.position, ankle.origin, knee.position, foot.position, Vector3(-0.12 if i == 0 else 0.12, 0.0, -1.0), false)
	hip.quaternion = (m.pelvis.transform.basis.orthonormalized().transposed() * limb[0]).get_rotation_quaternion()
	knee.quaternion = (limb[0].transposed() * limb[1]).get_rotation_quaternion()
	foot.quaternion = (limb[1].transposed() * ankle.basis.orthonormalized()).get_rotation_quaternion()


static func _arm_to(m: CrewMember, i: int, palm: Vector3, elbow_dir: Vector3, w: float) -> void:
	## Two-bone arm with the palm on `palm`. The glove runs on from the forearm, a little curled.
	var s := "L" if i == 0 else "R"
	var shoulder := m.rig.joints["Shoulder" + s] as Node3D
	var elbow := m.rig.joints["Elbow" + s] as Node3D
	var hand := m.rig.joints["Hand" + s] as Node3D
	var trunk := m.pelvis.transform * m.spine.transform * m.chest.transform
	var curl := Quaternion(Vector3.RIGHT, 0.12)
	var to_palm := hand.position + curl * (m.rig.joints["ToolSocket" + s] as Node3D).position
	var limb := _bend(trunk * shoulder.position, palm, elbow.position, to_palm, elbow_dir, true)
	shoulder.quaternion = shoulder.quaternion.slerp((trunk.basis.orthonormalized().transposed() * limb[0]).get_rotation_quaternion(), w)
	elbow.quaternion = elbow.quaternion.slerp((limb[0].transposed() * limb[1]).get_rotation_quaternion(), w)
	hand.quaternion = hand.quaternion.slerp(curl, w)


## Bases of the two segments of a limb from `root` to `end`. r1, r2: the segments at rest. arm: the joint folds forward, not back.
static func _bend(root: Vector3, end: Vector3, r1: Vector3, r2: Vector3, pole: Vector3, arm: bool) -> Array[Basis]:
	var l1 := r1.length()
	var l2 := r2.length()
	var d := end - root
	var n := d.normalized()
	var dist := clampf(d.length(), absf(l1 - l2) + 0.02, (l1 + l2) * 0.9985)
	var side := (pole - n * pole.dot(n)).normalized()
	var a := (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
	var mid := root + n * a + side * sqrt(maxf(0.0, l1 * l1 - a * a))
	var hinge := side.cross(n) if arm else n.cross(side)
	var out: Array[Basis] = []
	for seg: Array in [[mid - root, r1], [root + n * dist - mid, r2]]:
		out.append(_limb(seg[0], hinge) * _limb(seg[1], Vector3.RIGHT).transposed())
	return out


## -Y along `dir`, X as near to `hinge` as it gets.
static func _limb(dir: Vector3, hinge: Vector3) -> Basis:
	var y := -dir.normalized()
	var x := (hinge - y * hinge.dot(y)).normalized()
	return Basis(x, y, x.cross(y))


func _amr_care_pose(m: CrewMember) -> Dictionary:
	## Kneeling on the ground beside the patient, or bent over the stretcher from 0.75 m outside its frame: -Z toward the
	## patient, X along their body.
	var t := _time + m.mood
	var ct := _call_type()
	var lead := m.amr_role_idx == 0
	var cot := _amr_at_cot
	var breathe := sin(t * 1.9)
	var top := (COT_MATTRESS_Y + (0.20 if _amr_patient_here else 0.07)) if cot else 0.27      # What the gloves rest on
	var near := 0.80 if cot else 0.56
	var at := Vector3(0.0, 0.84, -0.10) if cot else Vector3(0.0, 0.50, -0.02)
	var hips := Vector3(-0.30, 0.0, 0.0) if cot else Vector3(-0.42, 0.0, 0.0)
	var chest := Vector3(-0.46 + breathe * 0.012, 0.0, 0.0) if cot else Vector3(-0.50 + breathe * 0.012, 0.0, 0.0)
	var palm_l := Vector3(-0.16, top, -near)
	var palm_r := Vector3(0.16, top, -near)
	var watch := Vector3(0.0, top, -near)
	var has_bag := false
	var bag := 0.0

	if lead and ct == "medical_overdose" and _amr_patient_here or not lead and cot and _amr_patient_here:
		# Bag-valve mask: one glove seals the mask, the other squeezes about 14 breaths a minute and lets the bag refill
		has_bag = true
		var beat := fposmod(t / 4.2, 1.0)
		bag = smoothstep(0.0, 0.20, beat) * (1.0 - smoothstep(0.30, 0.52, beat))
		palm_l = Vector3(-0.10, top + 0.06, -near - 0.02)
		palm_r = Vector3(0.11 - 0.020 * bag, top + 0.11 - 0.012 * bag, -near + 0.10)
		watch = Vector3(0.0, top + 0.05, -near).lerp(Vector3(0.38 if not _amr_head_right else -0.38, top - 0.02, -near - 0.05), smoothstep(0.50, 0.62, beat) * (1.0 - smoothstep(0.86, 0.98, beat)))
		chest.x -= 0.035 * bag
	elif lead and ct == "medical" and _amr_patient_here and not cot:
		# Chest compressions, 108 a minute: locked elbows, the whole trunk drops and recoils
		var pump := 0.5 - 0.5 * cos(t * TAU * 1.8)
		at += Vector3(0.0, 0.020 - 0.035 * pump, -0.045)
		chest.x -= 0.10 + 0.075 * pump
		palm_l = Vector3(0.0, top + 0.045 - 0.052 * pump, -near + 0.02)
		palm_r = Vector3(0.004, top + 0.015 - 0.052 * pump, -near + 0.02)
		watch = Vector3(-0.30, top, -near)
	elif not _amr_patient_here:
		# Empty cot: smooth the sheet, run a strap out, tug the buckle
		var a := _care_hand(t * (0.95 if lead else 0.82), [Vector3(-0.30, 0.0, 0.0), Vector3(-0.08, 0.0, -0.07), Vector3(-0.22, 0.03, -0.02)])
		var b := _care_hand(t * (0.82 if lead else 0.95) + 1.7, [Vector3(0.10, 0.0, -0.05), Vector3(0.30, 0.0, 0.0), Vector3(0.18, 0.04, 0.02)])
		palm_l += a + Vector3(0.16, 0.0, 0.0)
		palm_r += b - Vector3(0.16, 0.0, 0.0)
		watch = palm_r if fposmod(t * 0.21, 1.0) < 0.55 else palm_l
		chest.y = (palm_l.x + palm_r.x) * -0.35
	elif lead:
		# Head-to-toe trauma check: one glove steadies the neck while the other works down chest, belly and hip
		var probe := _care_hand(t * 0.85, [Vector3(-0.04, 0.0, -0.03), Vector3(0.08, 0.0, 0.02), Vector3(0.19, -0.01, -0.04), Vector3(0.30, -0.03, 0.01), Vector3(0.14, 0.01, 0.0)])
		palm_l = Vector3(-0.27, top - 0.02 + breathe * 0.003, -near - 0.01)
		palm_r = Vector3(0.0, top, -near) + probe
		watch = palm_r
		chest.y = -palm_r.x * 0.40
	else:
		# Two fingers on the wrist against a count, then the other glove checks the line
		var line := _care_hand(t * 0.60, [Vector3.ZERO, Vector3(0.10, 0.06, 0.05), Vector3(0.03, 0.0, -0.03)])
		palm_l = Vector3(-0.15, top - 0.07 + sin(t * 7.2) * 0.0015, -near + 0.08)
		palm_r = Vector3(0.13, top - 0.02, -near + 0.02) + line
		watch = palm_l.lerp(palm_r, smoothstep(-0.25, 0.25, sin(t * 0.72)))
		chest.y = 0.06 * sin(t * 0.72)

	if _amr_head_right and not has_bag:           # Same work seen from the patient's other side
		var was_l := palm_l
		palm_l = palm_r * Vector3(-1.0, 1.0, 1.0)
		palm_r = was_l * Vector3(-1.0, 1.0, 1.0)
		watch.x = -watch.x
		chest.y = -chest.y

	# Every few seconds the eyes come up to read the scene
	var up := smoothstep(0.86, 0.90, fposmod(t / 7.5, 1.0)) * (1.0 - smoothstep(0.96, 1.0, fposmod(t / 7.5, 1.0)))
	watch = watch.lerp(Vector3(0.5 if lead else -0.5, 1.5, -2.2), up)

	var feet: Array
	if cot:                                       # Staggered stance, knees soft
		feet = [_sole(-0.15, -0.25 if lead else 0.22), _sole(0.15, 0.22 if lead else -0.25)]
	else:                                         # Both knees down; the partner has one boot forward, ready to get up
		feet = [_knee_down(-0.12, at.z), _knee_down(0.12, at.z) if lead else _sole(0.20, -0.36)]
	return {"at": at, "hips": hips, "chest": chest, "feet": feet, "palm_l": palm_l, "palm_r": palm_r, "watch": watch, "bag": bag, "has_bag": has_bag}


## A glove going from one point to the next: lift, settle, press and hold.
static func _care_hand(t: float, points: Array) -> Vector3:
	var i := floori(t)
	var f := t - float(i)
	var k := smoothstep(0.0, 0.46, f)
	var p := (points[posmod(i, points.size())] as Vector3).lerp(points[posmod(i + 1, points.size())], k)
	p.y += 0.045 * sin(PI * k) - 0.008 * sin(PI * smoothstep(0.5, 0.95, f))
	return p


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
	if m.state == CrewState.RIT_RESCUE:
		var rit_line := "Capt. Lindholm (RIT): Stay calm — RIT has you! Transfill air is on, we're getting you out!" if rit_contact_established else "Capt. Lindholm (RIT): RIT on the way — stay low, keep your PASS sounding!"
		_show_crew_bubble(m, rit_line, BUBBLE_DURATION)
		return {
			"did": "talked",
			"role": m.role,
			"name": m.crew_name,
			"line": rit_line,
		}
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
		if not amr_last_handoff_vitals.is_empty():
			var hv := amr_last_handoff_vitals
			lines = [
				"AMR Medic 309: Monitoring %s — SpO2 %d%%, COHb %.1f%%, %s. High-flow O2 on!" % [
					_amr_handoff_name if _amr_handoff_name != "" else "rescued patient",
					int(round(float(hv.get("spo2_pct", 94.0)))), float(hv.get("cohb_pct", 12.0)),
					str(hv.get("smoke_inhalation_status", "smoke inhalation")).to_lower()
				],
				"AMR Medic 309: Rehab station's open here at Medic 309 — grab water & swap SCBA bottles when you rotate out!",
			]
		elif amr_rehab_active:
			lines = [
				"AMR Medic 309: Rehab & triage staged upwind outside the collapse zone — step up for vitals & hydration anytime!",
				"AMR Medic 309: Ready for any primary-search rescues — bring victims straight to the green triage zone!",
			]
		else:
			lines = [
				"AMR Medic 309: Thanks for the quick scene security, Engine 9 — airway's patent and vitals are up!",
				"AMR Medic 309: Packaging patient for transport to Providence Portland Medical Center!",
			]
	elif on_scene:
		if m.backup_active:
			lines = [
				"%s (Back-Up): I've got the 1.75-inch slack around the corner — push in and I'll absorb the nozzle reaction!" % m.crew_name,
				"%s (Back-Up): Staying right on your tail at 2 m — holler if you need more line fed in!" % m.crew_name,
			]
		match m.role:
			"officer":
				if sizeup_360_complete and not sizeup_360_report.is_empty():
					lines = [
						"Capt. Lindholm: 360 complete — %s; %s; %s!" % [
							str(sizeup_360_report.get("smoke_summary", "smoke showing")),
							str(sizeup_360_report.get("basement_note", "check basement")),
							str(sizeup_360_report.get("exposure_summary", "exposures noted"))
						],
						"Capt. Lindholm: %s" % str(sizeup_360_report.get("nozzle_direction", "Advance 1.75-inch attack line Alpha side!")),
					]
				elif sizeup_360_complete:
					lines = [
						"Capt. Lindholm: 360 complete — heavy smoke Alpha/Bravo side, Engine 9 Command established!",
						"Capt. Lindholm: Primary search & fire attack on %s — watch overhead power lines!" % call_nm,
					]
				else:
					lines = [
						"Capt. Lindholm: Finishing my 360 perimeter walk — checking rear egress, basement & exposures!",
						"Capt. Lindholm: Pull the 200ft red crosslay and standby on Alpha side!",
					]
			"hydrant":
				if not lines.is_empty():
					pass
				else:
					var h_dist := int(round(_e9_world_pos().distance_to(_hydrant_cache_pos))) if _hydrant_cache_valid else 35
					if hydrant_supply_active:
						lines = [
							"FF Brooks (Hydrant): 5-inch supply line's charged from the plug — Engine 9 has positive water!",
							"FF Brooks (Hydrant): Hydrant valve's wide open at 65 PSI static — ready to back up your attack line!",
						]
					else:
						lines = [
							"FF Brooks (Hydrant): Plug's %d m out — wrenching the stem open now for 5-inch supply!" % h_dist,
						]
			"driver":
				lines = [
					"Eng. Cole (Driver): Wheel chocks are set on A171 — pump engaged at 125 PSI, preconnect #1 charged!",
					"Eng. Cole (Driver): Watching intake & discharge gauges — tank-to-pump open, ready for hydrant transfer!",
				]
			"nozzle":
				if not lines.is_empty():
					pass
				elif attack_water_flowing:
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
					"Chief Vance (C4): Battalion 4 Command Post upwind at %.0f m standoff — outside 1.5x collapse zone!" % maxf(chief_command_post_standoff_m, CHIEF_MIN_STANDOFF_M),
					"Chief Vance (C4): Command established on %s — give me a CAN report and PAR when you make entry!" % call_nm,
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
