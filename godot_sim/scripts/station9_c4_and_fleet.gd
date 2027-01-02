class_name Station9C4AndFleet
extends Node3D
## V11-E1: STATION 9 BATTALION CHIEF C4 COMMAND RIG (W/ SLIDE-OUT EXTENDOBED TRAY)
## & PORTLAND MULTI-AGENCY EMERGENCY VEHICLE FLEET FACTORY (AMR + PPB + PF&R C4)
##
## Features:
##   1. Parked PF&R Chief C4 Command Rig (`v11_chief_c4_truck.glb` + `v11_chief_c4_tray.glb`)
##      on Station 9's sunny front apron command stall beside Bay 1 & Bay 2
##      (`X = -23.2, Z = -10.55`, clear of Engine 9's Bay 1 lane and Chavez Blvd traffic),
##      complete with Layer-3 Jolt solid physics collider!
##   2. Interactive Slide-Out Command Bed Tray (1.45 m rearward extension along steel rails):
##      - Metallic steel-rail slide audio + latch clack + warm canopy LED worklight
##      - Exposed 4x 3M Scott Air-Pak 4500 PSI spare cylinders, Red ALS Trauma Bag, Yellow
##        Lifepak 15 AED, O2 tank, Motorola APX charger bank, irons & tilted PF&R FMA 09
##        Tactical Command Whiteboard (`ST9 / E9 / C4 / OPS 1`)!
##      - Interactive `[E]` fresh 3M Scott 4500 PSI SCBA cylinder swap (refills player air to 4500 PSI!)
##   3. Reusable Multi-Agency Emergency Vehicle Spawners (AMR Multnomah County Medic 309,
##      PPB Ford Explorer Interceptor & PF&R Chief C4 Command Rig w/ deployed tray) with
##      ground-snapped DEM alignment, Layer-3 Jolt colliders, flashing LED lightbars & headlights!
##   4. V12 headlight beams & LED scene-light halos on every unit: one additive, unshaded mesh per vehicle
##      (no lights, no shadows), brightening with dusk, night and rain and hidden outright in clear daylight.

signal tray_toggled(is_open: bool, rig_id: String)
signal scba_bottle_swapped(air_psi: float, rig_id: String)
signal unit_arrived(unit: Node3D, unit_kind: String)

const GLB_CHIEF_C4 := "res://assets_v4/v11_chief_c4_truck.glb"
const GLB_CHIEF_C4_TRAY := "res://assets_v4/v11_chief_c4_tray.glb"
const GLB_AMR_AMBULANCE := "res://assets_v4/v11_amr_ambulance.glb"
const GLB_PPB_INTERCEPTOR := "res://assets_v4/v10_veh_ppb_interceptor.glb"
const GLB_PFR_TRUCK := "res://assets_v4/v15_pfr_truck25_aerial.glb"
const GLB_BACKUP_ENGINE := "res://assets_v4/engine_backup_pierce.glb"
const GLB_BACKUP_ENGINE_FALLBACK := "res://assets_v4/engine9_exterior_pierce.glb"

const LAYER_VEHICLE := 4        # Physics Layer 3 (bit 4 = solid vehicles, same as Engine 9 & Traffic!)
const LAYER_BUILDING := 2       # Physics Layer 2 (bit 2 = rotated OBB building walls & walk-in shells)
const C4_PARK_XZ := Vector2(-23.2, -10.55)
const C4_PARK_YAW := PI * 0.5   # Facing west (-X) toward Chavez Blvd, parallel to Engine 9
const TRAY_STOWED_POS := Vector3(0.0, 0.782, 1.79)
const TRAY_SLIDE_M := 1.45
const TRAY_SLIDE_SPEED := 1.42  # m/s (~1.02s full slide)
const INTERACT_REACH_M := 3.6
const C4_TRUCK_VIS_END := 180.0
const C4_TRAY_VIS_END := 45.0   # Small Scott / medical / whiteboard items
const STROBE_CULL_DIST := 165.0
const FLOOD_CULL_DIST := 125.0
const CULL_UPDATE_INTERVAL := 0.15

# Blue Card ICS / NFPA 1500 fireground tactical staging safety constants
const COLLAPSE_ZONE_MULT := 1.5         # Strict 1.5x building-height structural collapse zone
const DEFAULT_BLDG_HEIGHT_M := 10.0     # Typical 2-story Portland wood-frame residential height when unindexed
const FIRE_STANDOFF_MIN_M := 18.0       # Minimum standoff from active structure flames
const CAR_FIRE_STANDOFF_M := 14.0       # Minimum standoff from active vehicle fire
const BACKDRAFT_BLAST_STANDOFF_M := 24.0 # Expanded blast-zone clearance when backdraft-primed or flashover active
const AMR_EXTRA_STANDOFF_M := 3.5       # Extra EMS cold/warm transition standoff for Medic 309
const CURB_CLEARANCE_M := 0.35          # Inside-curb margin so tires/mirrors never clip sidewalks or poles
const E9_FRONT_CLEAR_M := 9.5           # Keep >= 5 m ahead of Engine 9's front bumper (intake / trash line / egress)
const E9_TAILBOARD_CLEAR_M := 11.2      # Keep >= 6.6 m behind Engine 9's tailboard (4 rear hose beds + booster reel)
const E9_PUMP_SIDE_CLEAR_M := 5.4       # Driver-side 1500 GPM pump panel & crosslay operator bay clearance
const E9_OFFICER_SIDE_CLEAR_M := 4.4    # Officer-side hydraulic drop-down ladder rack & hydrant intake clearance
const HYDRANT_KEEP_CLEAR_M := 4.6       # Keep active fire hydrant nozzle face completely unobstructed
const HYDRANT_CORRIDOR_PAD_M := 2.75    # Clear 5" LDH supply corridor width between Engine 9 & active hydrant

# Synchronized Whelen Code-3 Response & NFPA 1901 On-Scene Blocking Cadences (shared with PortlandCivicAndAgencyFleet)
const WHELEN_RESPONSE_HZ := 2.75        # Fast alternating Code-3 ActionFlash while driving in
const WHELEN_BLOCKING_HZ := 1.25        # 75 FPM synced NFPA 1901 SignalAlert 75 blocking cadence once staged

# V15F MAYDAY Command Post Alpha & Priority Red Command Beacon constants
const MAYDAY_CP_ALPHA_DIST := 25.0      # 22-28 m street view of scene_pos for Command Post Alpha
const MAYDAY_CP_ALPHA_MIN := 22.0
const MAYDAY_CP_ALPHA_MAX := 28.0
const MAYDAY_BEACON_PEAK_ENERGY := 12.0
const MAYDAY_BEACON_BASE_ENERGY := 2.2
const MAYDAY_BEACON_RANGE := 24.0

## Dispatch agency code -> unit kind (Engine 9 "E9" is the player's rig, so it is never spawned here)
const AGENCY_UNIT_KIND := {
	"C4": "c4", "AMR": "amr", "PPB": "ppb",
	"E2": "e2", "E19": "e2", "ENGINE19": "e2", "E25": "e2", "E1": "e2",
	"T19": "truck", "TRUCK19": "truck", "L19": "truck",
	"T25": "truck", "TRUCK": "truck", "T1": "truck", "T7": "truck", "L25": "truck",
}

## Usual response per call type, used when the call lists no agencies (matches PF&R FMA 09 Box Alarm assignments)
const DEFAULT_AGENCIES := {
	"medical":           ["AMR"],
	"medical_overdose":  ["AMR", "PPB"],
	"overdose":          ["AMR", "PPB"],
	"mvc":               ["AMR", "PPB"],
	"car_fire":          ["PPB"],
	"car_into_building": ["C4", "AMR", "PPB"],
	"gas_leak":          ["C4", "PPB"],
	"structure_fire":    ["C4", "T19", "E19", "AMR"],
	"commercial_fire":   ["C4", "T19", "E19", "AMR", "PPB"],
}

## Parking spot per unit around the scene: [along_m, side_m, yaw_offset_deg]
## Note: side_m sign selects preferred curb side; magnitude is strictly clamped inside the real street curb!
const UNIT_STAGING_DEFAULT := {
	"c4":    [-25.5, -4.4, 168.0],  # Battalion Chief 4 Command Post Alpha outside 1.5x collapse zone, rear whiteboard facing scene
	"truck": [24.0, 4.2, 14.0],     # PF&R Truck 19 aerial/ladder access positioned on exposure side, clear of Engine 9 & collapse zone
	"amr":   [31.5, -4.4, 0.0],     # AMR Medic 309 cold-zone egress-ready curb staging (nose out for rapid hospital transport)
	"ppb":   [-38.0, 2.8, 24.0],    # PPB perimeter traffic control block
	"e2":    [-38.5, -4.4, 6.0],    # PF&R Engine 19 mutual-aid water-supply / backup engine clear of Engine 9 tailboard & hydrant
}
const SECOND_ALARM_STAGING := {
	"e2":    [-40.5, -4.4, 8.0],
	"truck": [26.0, 4.2, 14.0],
	"c4":    [-28.5, -4.6, 166.0],
	"amr":   [34.0, -4.4, 0.0],
	"ppb":   [-48.0, 3.0, 24.0],
}

# V13-B4 Code-3 Street Arrivals & PPB Traffic-Control Officer constants
const ARRIVAL_DIST_MIN := 65.0
const ARRIVAL_DIST_MAX := 105.0
const ARRIVAL_SPEED_MIN := 14.0
const ARRIVAL_SPEED_MAX := 18.0
const ARRIVAL_BRAKE_DECEL := 5.2       # Smooth emergency-vehicle braking (m/s^2)
const ARRIVAL_NOSE_DIVE_DEG := 2.0     # Realistic braking suspension nose-dive pitch
const PPB_OFFICER_CALL_TYPES := ["mvc", "car_into_building", "commercial_fire", "structure_fire"]
const PPB_OFFICER_SPOT := Vector3(1.65, 0.0, -2.65)   # off the front corner of the cruiser, X toward the live lane
const PPB_OFFICER_CYCLE_S := 4.6      # two come-through sweeps, then a held stop
const PPB_OFFICER_SWEEP_PART := 0.60  # share of the cycle spent waving traffic through
const PPB_WAND_ENERGY := 8.0          # HDR: well past the bloom threshold, day and night

## Where each GLB's tyres touch the ground, from the tread vertices: (half track, front axle z, rear axle z)
const WHEEL_LAYOUT := {
	"amr": Vector3(0.88, -2.45, 1.65),
	"ppb": Vector3(0.78, -1.36, 1.45),
	"c4": Vector3(0.83, -1.92, 1.78),
	"e2": Vector3(0.81, -2.33, 2.15),
	"truck": Vector3(1.01, -4.60, 3.46),
	"mutual_engine": Vector3(0.88, -2.45, 2.47),
}
const WHEEL_LAYOUT_DEFAULT := Vector3(0.84, -1.95, 1.85)
const TYRE_LIFT_M := 0.005
const PPB_OFFICER_VIS_END := 85.0

## Single-surface vertex-colored spatial shader for articulated PPB Traffic-Control Officer (1 draw call total, 0 lights).
## COLOR.a = 1.0 opaque uniform, 0.85 retroreflective ANSI vest stripes, 0.0 glowing emissive orange WandTip!
const PPB_OFFICER_SHADER_CODE := """
shader_type spatial;
render_mode cull_back;

uniform float wand_energy = 8.0;

void fragment() {
	float glow = clamp(1.0 - COLOR.a, 0.0, 1.0);
	ALBEDO = COLOR.rgb;
	EMISSION = COLOR.rgb * glow * wand_energy;
	ROUGHNESS = mix(0.76, 0.16, glow);
	METALLIC = mix(0.06, 0.0, glow);
}
"""
const UNIT_STAGING := {
	"medical":           {"amr": [-10.5, 4.2, 8.0]},
	"medical_overdose":  {"amr": [-10.5, 4.2, 6.0], "ppb": [-19.5, 3.6, 22.0]},
	"overdose":          {"amr": [-10.5, 4.2, 6.0], "ppb": [-19.5, 3.6, 22.0]},
	"mvc":               {"amr": [13.5, 4.5, -12.0], "ppb": [-14.5, 2.8, 28.0]},
	"car_into_building": {"amr": [12.5, 4.8, -10.0], "ppb": [-15.0, 3.2, 25.0]},
	"car_fire":          {"c4": [-16.5, -4.6, 170.0], "ppb": [-26.0, 2.2, 28.0]},
	"gas_leak":          {"c4": [-19.0, -5.0, 168.0], "amr": [18.0, 5.0, -14.0], "ppb": [-29.0, 2.4, 32.0]},
}
const SR_SFX := 22050

# --- V12 headlight beams & scene-light halos ---
const BEAM_STANDBY := 0.40        # Share of full output on a parked rig with its emergency lights off
const BEAM_RAMP_PER_S := 0.9      # Output change per second, so dusk, rain and switches never pop
const BEAM_RINGS := 7
const BEAM_SEGS := 20
const BEAM_TILT_DEG := 2.4        # Low-beam dip
const BEAM_TOE_OUT_DEG := 1.6
const BEAM_LED := Color(0.84, 0.92, 1.0)
const BEAM_HALOGEN := Color(1.0, 0.88, 0.70)
const SCENE_LED := Color(0.90, 0.95, 1.0)
## Lens positions on each GLB (vehicle space, front = -Z). heads: right-hand lamp, mirrored to the left.
## halos: [position, facing, radius_m], also mirrored.
const BEAM_LAYOUT := {
	"c4": {
		"head": Vector3(0.712, 0.946, -2.87), "tint": BEAM_LED, "length": 10.0, "vis_end": C4_TRUCK_VIS_END,
		"halos": [
			[Vector3(0.868, 1.620, 2.945), Vector3.BACK, 0.42],       # Rear canopy scene LEDs
			[Vector3(0.915, 1.765, 0.800), Vector3.RIGHT, 0.34],      # Side canopy scene LEDs
		],
	},
	"amr": {
		"head": Vector3(0.709, 0.948, -3.24), "tint": BEAM_HALOGEN, "length": 9.5, "vis_end": 240.0,
		"halos": [
			[Vector3(1.195, 2.556, 0.000), Vector3.RIGHT, 0.55],      # Side scene floods
			[Vector3(1.195, 2.556, 2.080), Vector3.RIGHT, 0.55],
			[Vector3(0.200, 2.585, 3.275), Vector3.BACK, 0.46],       # Rear load lights
		],
	},
	"ppb": {
		"head": Vector3(0.660, 0.880, -2.34), "tint": BEAM_LED, "length": 10.0, "vis_end": 240.0,
		"halos": [],
	},
	"e2": {
		"head": Vector3(0.920, 1.060, -4.42), "tint": BEAM_LED, "length": 11.0, "vis_end": 260.0,
		"halos": [
			[Vector3(1.220, 2.680, -0.400), Vector3.RIGHT, 0.58],    # Side scene floods
			[Vector3(1.220, 2.680,  2.100), Vector3.RIGHT, 0.58],
			[Vector3(0.550, 2.720,  4.400), Vector3.BACK,  0.48],    # Rear work lights
		],
	},
	"truck": {
		"head": Vector3(0.940, 1.020, -6.02), "tint": BEAM_LED, "length": 11.5, "vis_end": 280.0,
		"halos": [
			[Vector3(1.240, 2.760, -2.200), Vector3.RIGHT, 0.60],    # Aerial cab-side scene floods
			[Vector3(1.240, 2.760,  2.400), Vector3.RIGHT, 0.60],    # Mid-body aerial scene floods
			[Vector3(0.620, 2.800,  5.680), Vector3.BACK,  0.52],    # Rear turntable work lights
		],
	},
}

## Beams and halos share one mesh and one draw call. UV2.x = 0 beam, 1 halo; UV2.y = halo radius in metres.
const BEAM_SHADER_CODE := """
shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_back, shadows_disabled, fog_disabled;

uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;
uniform float output_level = 0.0;       // 0 off .. about 1.4 on a wet night
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform float fade_start_m = 110.0;
uniform float fade_end_m = 170.0;

varying vec3 v_tint;
varying float v_gain;
varying vec3 v_local;

void vertex() {
	v_local = VERTEX;
	float halo = UV2.x;
	vec3 centre = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec3 to_cam = CAMERA_POSITION_WORLD - centre;
	float cam_dist = max(length(to_cam), 0.001);
	float reach = 1.0 - smoothstep(fade_start_m, fade_end_m, cam_dist);
	v_tint = COLOR.rgb;
	v_gain = output_level * reach;
	if (halo > 0.5) {
		// Camera-facing quad that dims as the lens turns away, lifted off the bodywork toward the viewer
		vec3 facing = normalize(mat3(MODEL_MATRIX) * NORMAL);
		v_gain *= smoothstep(-0.10, 0.55, dot(facing, to_cam / cam_dist));
		vec2 corner = (UV * 2.0 - 1.0) * UV2.y * (1.0 + 0.25 * wetness);
		vec3 world = centre + INV_VIEW_MATRIX[0].xyz * corner.x + INV_VIEW_MATRIX[1].xyz * corner.y
				+ to_cam / cam_dist * min(0.10, cam_dist * 0.25);
		VERTEX = (inverse(MODEL_MATRIX) * vec4(world, 1.0)).xyz;
	}
	if (v_gain < 0.002) {
		VERTEX = vec3(0.0);             // Nothing to draw: collapse to zero area
	}
}

void fragment() {
	float raw = textureLod(depth_tex, SCREEN_UV, 0.0).r;
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	vec3 ndc = vec3(SCREEN_UV, raw) * 2.0 - 1.0;
#else
	vec3 ndc = vec3(SCREEN_UV * 2.0 - 1.0, max(raw, 0.000001));
#endif
	vec4 sv = INV_PROJECTION_MATRIX * vec4(ndc, 1.0);
	float gap = VERTEX.z - sv.z / sv.w;     // Metres of clear air behind this fragment

	float glow;
	if (UV2.x > 0.5) {
		float r = length(UV * 2.0 - 1.0);
		float rim = clamp(1.0 - r, 0.0, 1.0);
		glow = (rim * rim * 0.30 + exp(-r * r * 26.0) * 0.85) * rim;
		glow *= smoothstep(0.0, 0.10, gap);
	} else {
		float t = UV.y;
		float ndv = clamp(abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0);
		float axial = smoothstep(0.0, 0.05, t) * pow(1.0 - t, 1.8) * exp(-t * 2.0);
		float drift = sin(v_local.x * 3.1 + v_local.z * 1.7 + TIME * 1.3) * sin(v_local.y * 4.3 - TIME * 2.9);
		glow = pow(ndv, 2.6) * axial * 0.20 * (1.0 + drift * mix(0.04, 0.26, wetness));
		glow *= clamp(gap / 0.9, 0.0, 1.0) * smoothstep(0.5, 3.0, length(VERTEX));
	}
	ALBEDO = v_tint * glow * v_gain;
}
"""


class CommandRigState:
	var rig_id: String = "station9_c4"
	var root: Node3D
	var tray_node: Node3D
	var tray_body: AnimatableBody3D
	var work_light: OmniLight3D
	var command_beacon: OmniLight3D
	var beacon_dome: MeshInstance3D
	var beacon_mat: StandardMaterial3D
	var tray_open: bool = false
	var tray_frac: float = 0.0   # 0.0 stowed .. 1.0 extended 1.45m rearward


class FlasherRig:
	var unit_type: String = ""   # "c4" | "amr" | "ppb" | "e2" | "truck"
	var root: Node3D
	var light_a: OmniLight3D
	var light_b: OmniLight3D
	var phase_off: float = 0.0
	var sync_group: int = 0      # 0 = Whelen Sync Phase A, 1 = Phase B (0.5 cycle alternating blocking sync)
	var is_blocking: bool = false # false = Code-3 response ActionFlash; true = NFPA 1901 synced SignalAlert 75 blocking
	var col_a_response: Color = Color(1.0, 0.08, 0.06)
	var col_b_response: Color = Color(1.0, 0.96, 0.90)
	var col_b_blocking: Color = Color(1.0, 0.54, 0.04)
	var active: bool = true
	var culled: bool = false


class BeamRig:
	var flasher: FlasherRig        # On / standby follows the unit's emergency lights
	var root: Node3D
	var mesh_node: MeshInstance3D
	var mat: ShaderMaterial
	var fill: OmniLight3D          # Existing headlight fill (responding units only)
	var scene_flood: OmniLight3D   # Dusk/night LED scene floodlight (0 cost in daylight!)
	var vis_end: float = 240.0
	var culled: bool = false
	var level: float = 0.0
	var sent_level: float = -1.0
	var sent_wet: float = -1.0


enum PPBBone { PELVIS, CHEST, HEAD, HIP_L, KNEE_L, HIP_R, KNEE_R, SHOULDER_L, ELBOW_L, SHOULDER_R, ELBOW_R }


class ArrivalRig:
	var root: Node3D
	var kind: String = ""
	var call_type: String = ""
	var c4_state: CommandRigState = null
	var target_xz: Vector2 = Vector2.ZERO
	var target_yaw: float = 0.0
	var road_fwd: Vector2 = Vector2(0.0, -1.0)
	var road_right: Vector2 = Vector2(1.0, 0.0)
	var side_m: float = 0.0
	var half_wid: float = 1.1
	var half_len: float = 3.0
	var dist_left: float = 0.0
	var total_dist: float = 0.0
	var cruise_speed: float = 16.0
	var cur_speed: float = 0.0
	var cur_xz: Vector2 = Vector2.ZERO
	var cur_yaw: float = 0.0
	var pitch_rad: float = 0.0
	var pitch_vel: float = 0.0
	var peak_nose_dive_deg: float = 0.0
	var wheel_nodes: Array[Node3D] = []
	var wheel_radius: float = 0.44
	var wheel_spin_rad: float = 0.0
	var arrived: bool = true
	var sync_group: int = 0
	var deploy_ppb_officer: bool = false
	var officer_side_sign: float = -1.0


class PPBOfficerRig:
	var root: Node3D
	var cruiser: Node3D
	var skel: Skeleton3D
	var wand_tip: Node3D
	var phase: float = 0.0
	var base_yaw: float = 0.0
	var is_second_alarm: bool = false


# --- Public State ---
var world_data: WorldData
var engine9: Engine9Controller
var audio_mgr: SimAudioManager
var weather_ctrl: WeatherLightingController   # Optional override; otherwise Engine 9's controller is used
var donning_ctrl: Node   # Optional TurnoutDonningController reference (untyped by class_name so it parses pre-rescan!)
var crash_physics: Node  # Optional VehicleCrashPhysics reference for wreck-bounds avoidance

var station9_c4_root: Node3D
var c4_tray_open: bool = false
var c4_tray_frac: float = 0.0
var is_mayday_command_active: bool = false
var mayday_scene_pos: Vector3 = Vector3.ZERO
var active_responding_units: Array[Node3D] = []
var active_ppb_officers: Array[Node3D] = []

# --- Internals ---
var _is_setup: bool = false
var _z0: float = 48.60
var _station_c4: CommandRigState
var _scene_c4_rigs: Array[CommandRigState] = []
var _mayday_enabled_station_lights: bool = false
var _flashers: Array[FlasherRig] = []
var _flash_t: float = 0.0
var _responding_root: Node3D
var _beams: Array[BeamRig] = []
var _beam_shader: Shader
var _beam_meshes: Dictionary = {}   # Unit kind -> shared ArrayMesh
var _arrivals: Array[ArrivalRig] = []
var _ppb_officers: Array[PPBOfficerRig] = []
var _ppb_officer_shader: Shader
var _ppb_officer_mat: ShaderMaterial
var _ppb_officer_person: bool = false   # baked from the pedestrian model, not the box stand-in
var _ppb_officer_mesh: ArrayMesh
var _last_call_type: String = ""
var _unit_serial: int = 0
var _cull_accum: float = 0.0
var _cam_xz: Vector2 = Vector2.INF
var _fire_engine_ref: Node = null
var _world_fx_ref: Node = null
var _boec_radio_ref: Node = null
var _bldg_query_box: BoxShape3D = null
var _bldg_query_params: PhysicsShapeQueryParameters3D = null

var _sfx_player: AudioStreamPlayer
var _wav_tray_slide: AudioStreamWAV
var _wav_scba_swap: AudioStreamWAV


func _ready() -> void:
	name = "Station9_C4_And_Fleet"


func _exit_tree() -> void:
	_bldg_query_params = null
	_bldg_query_box = null


func setup(wd: WorldData, engine9_ref: Engine9Controller = null, audio_ref: SimAudioManager = null) -> void:
	if _is_setup:
		return
	_is_setup = true
	world_data = wd
	engine9 = engine9_ref
	audio_mgr = audio_ref
	if wd:
		_z0 = wd.st9_z0
		wd.prepare_road_surface()    # at boot, not under the first rig that leaves the apron
	_ensure_ppb_officer_resources()       # Baked at boot, so the first officer on scene costs nothing

	_setup_audio()
	_responding_root = Node3D.new()
	_responding_root.name = "Responding_MultiAgency_Fleet"
	add_child(_responding_root)

	_spawn_station9_chief_c4()
	print("[Station9 C4 & Fleet] Parked Chief C4 Command Rig at (%.1f, %.2f, %.2f) | Slide-out tray ready (1.45m) | Multi-agency spawner online" % [
		C4_PARK_XZ.x, _z0 + 0.08, C4_PARK_XZ.y
	])


func link_donning_controller(ctrl: Node) -> void:
	donning_ctrl = ctrl


func link_weather_controller(ctrl: WeatherLightingController) -> void:
	## Optional: drive the beams and halos from a specific weather controller.
	weather_ctrl = ctrl


func link_crash_physics(cp: Node) -> void:
	## Optional: respect VehicleCrashPhysics.get_active_wreck_bounds() when routing Code-3 arrivals.
	crash_physics = cp


# =============================================================================
# 1. STATION 9 PARKED CHIEF C4 COMMAND RIG & INTERACTIVE SLIDE-OUT TRAY
# =============================================================================

func _spawn_station9_chief_c4() -> void:
	var y_pad := _sample_ground_y(C4_PARK_XZ.x, C4_PARK_XZ.y)
	var pos := Vector3(C4_PARK_XZ.x, y_pad, C4_PARK_XZ.y)
	_station_c4 = _build_chief_c4_rig("station9_c4", self, pos, C4_PARK_YAW, false, false)
	station9_c4_root = _station_c4.root


func _build_chief_c4_rig(rig_id: String, parent: Node3D, world_pos: Vector3, yaw_rad: float,
		start_tray_open: bool, strobes_active: bool) -> CommandRigState:
	var st := CommandRigState.new()
	st.rig_id = rig_id
	st.tray_open = start_tray_open
	st.tray_frac = 1.0 if start_tray_open else 0.0

	var root := Node3D.new()
	root.name = "PFR_Chief_C4_" + rig_id
	root.position = world_pos
	root.rotation.y = yaw_rad
	parent.add_child(root)
	st.root = root

	# 1. Chief C4 Ford F-350 Super Duty + Commercial Canopy Visual
	var truck_vis := _load_glb_instance(GLB_CHIEF_C4)
	if truck_vis:
		truck_vis.name = "Chief_C4_Truck_Mesh"
		_set_vis_range(truck_vis, C4_TRUCK_VIS_END)
		root.add_child(truck_vis)
	else:
		_add_fallback_box(root, Vector3(0.0, 1.05, 0.0), Vector3(2.08, 2.10, 5.95), Color(0.74, 0.04, 0.04))

	# 2. Solid Layer-3 Jolt Truck Hull Collider
	_add_vehicle_collider(root, "Chief_C4_Solid_Layer3", Vector3(0.0, 1.075, 0.0), Vector3(2.08, 2.15, 5.95))

	# 3. Slide-Out Extendobed / TruckVault Command Tray + Solid Moving Collider
	var tray_body := AnimatableBody3D.new()
	tray_body.name = "Chief_C4_SlideOut_Tray"
	tray_body.sync_to_physics = false
	tray_body.collision_layer = LAYER_VEHICLE
	tray_body.collision_mask = 0
	tray_body.position = TRAY_STOWED_POS + Vector3(0.0, 0.0, TRAY_SLIDE_M * st.tray_frac)
	root.add_child(tray_body)
	st.tray_body = tray_body
	st.tray_node = tray_body

	var tray_cs := CollisionShape3D.new()
	var tray_bx := BoxShape3D.new()
	tray_bx.size = Vector3(1.56, 0.90, 2.08)
	tray_cs.shape = tray_bx
	tray_cs.position = Vector3(0.0, 0.45, 0.0)
	tray_body.add_child(tray_cs)

	var tray_vis := _load_glb_instance(GLB_CHIEF_C4_TRAY)
	if tray_vis:
		tray_vis.name = "Chief_C4_Tray_Mesh"
		_set_vis_range(tray_vis, C4_TRAY_VIS_END)
		_disable_shadows(tray_vis)
		tray_body.add_child(tray_vis)
	else:
		_add_fallback_box(tray_body, Vector3(0.0, 0.45, 0.0), Vector3(1.56, 0.90, 2.08), Color(0.18, 0.19, 0.21))

	# 4. Warm Canopy Interior LED Worklight (illuminates Scott cylinders, AED & FMA 09 command whiteboard!)
	var wl := OmniLight3D.new()
	wl.name = "Chief_C4_Canopy_Worklight"
	wl.position = Vector3(0.0, 1.88, 2.95)
	wl.light_color = Color(1.0, 0.94, 0.84)
	wl.light_energy = 2.4 if start_tray_open else 0.0
	wl.omni_range = 4.8
	wl.omni_attenuation = 1.4
	wl.shadow_enabled = false
	wl.distance_fade_enabled = true
	wl.distance_fade_begin = 60.0
	wl.distance_fade_length = 12.0
	root.add_child(wl)
	st.work_light = wl

	# 5. Emergency Lightbar Flashers & Headlights
	_attach_emergency_lights(root, "c4", Vector3(0.0, 2.24, -0.14), Vector3(0.0, 1.00, -3.05), strobes_active)

	# 6. V15F Battalion Chief C4 Red Roof Command Beacon (0 draw calls / off until MAYDAY Command mode)
	var beacon := OmniLight3D.new()
	beacon.name = "Chief_C4_Command_Beacon"
	beacon.position = Vector3(0.0, 2.38, -0.14)
	beacon.light_color = Color(1.0, 0.05, 0.04)
	beacon.light_energy = 0.0
	beacon.omni_range = 16.0
	beacon.omni_attenuation = 1.35
	beacon.shadow_enabled = false
	beacon.distance_fade_enabled = true
	beacon.distance_fade_begin = 140.0
	beacon.distance_fade_length = 25.0
	beacon.visible = false
	root.add_child(beacon)
	st.command_beacon = beacon

	var dome := MeshInstance3D.new()
	dome.name = "Chief_C4_Command_Beacon_Dome"
	var sph := SphereMesh.new()
	sph.radius = 0.11
	sph.height = 0.16
	sph.radial_segments = 12
	sph.rings = 6
	dome.mesh = sph
	var bmat := StandardMaterial3D.new()
	bmat.albedo_color = Color(0.95, 0.08, 0.06)
	bmat.emission_enabled = true
	bmat.emission = Color(1.0, 0.08, 0.05)
	bmat.emission_energy_multiplier = 6.0
	bmat.roughness = 0.18
	dome.material_override = bmat
	dome.position = Vector3(0.0, 2.31, -0.14)
	dome.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	dome.visibility_range_end = C4_TRUCK_VIS_END
	dome.visible = false
	root.add_child(dome)
	st.beacon_dome = dome
	st.beacon_mat = bmat
	return st


func toggle_c4_tray(force_open: int = -1) -> bool:
	## Toggle or force-set Station 9 Chief C4's slide-out command tray (-1 toggle, 0 close, 1 open).
	if _station_c4 == null:
		return false
	return _set_rig_tray(_station_c4, force_open)


func _set_rig_tray(st: CommandRigState, force_open: int = -1) -> bool:
	var want := (not st.tray_open) if force_open < 0 else (force_open > 0)
	if want == st.tray_open and force_open >= 0:
		return st.tray_open
	st.tray_open = want
	if st == _station_c4:
		c4_tray_open = want
	_play_sfx(_wav_tray_slide, -8.5, 1.04 if want else 0.92)
	tray_toggled.emit(want, st.rig_id)
	return st.tray_open


func set_c4_emergency_lights(enabled: bool) -> void:
	if _station_c4 == null:
		return
	for fl in _flashers:
		if fl.light_a and fl.light_a.get_parent() == _station_c4.root:
			fl.active = enabled
			if not enabled:
				fl.light_a.light_energy = 0.0
				fl.light_b.light_energy = 0.0


func set_mayday_command_mode(active: bool, scene_pos: Vector3 = Vector3.ZERO) -> void:
	## V15F MAYDAY / PASS Full Alarm Command Mode:
	##   - active = true: ramps Battalion Chief C4's red roof command beacon to high-intensity priority pulse
	##     on staged/visible C4 rigs and ensures Chief C4 is staged at Command Post Alpha (~22-28 m street
	##     view of scene_pos) if a scene is active.
	##   - active = false: resets MAYDAY command mode and restores normal C4 strobes cleanly.
	if not active:
		is_mayday_command_active = false
		mayday_scene_pos = Vector3.ZERO
		if _mayday_enabled_station_lights:
			_mayday_enabled_station_lights = false
			set_c4_emergency_lights(false)
		_apply_mayday_command_beacons()
		return

	is_mayday_command_active = true
	mayday_scene_pos = scene_pos

	# Check whether a scene Chief C4 rig is already staged
	var has_scene_c4 := false
	for st in _scene_c4_rigs:
		if st != null and is_instance_valid(st.root):
			has_scene_c4 = true
			break

	# If a scene is active and Chief C4 is not staged yet, stage Chief C4 at Command Post Alpha (~22-28 m)
	if not has_scene_c4 and scene_pos != Vector3.ZERO:
		if _stage_mayday_chief_c4_alpha(scene_pos) != null:
			has_scene_c4 = true

	# Ensure active C4 flashers are running on staged scene C4 rigs (or Station 9 C4 when no scene C4 exists)
	if has_scene_c4:
		for st in _scene_c4_rigs:
			if st == null or not is_instance_valid(st.root):
				continue
			for fl in _flashers:
				if is_instance_valid(fl.light_a) and fl.light_a.get_parent() == st.root:
					fl.active = true
	elif _station_c4 != null and is_instance_valid(_station_c4.root):
		var was_on := false
		for fl in _flashers:
			if is_instance_valid(fl.light_a) and fl.light_a.get_parent() == _station_c4.root:
				was_on = fl.active
				fl.active = true
		if not was_on:
			_mayday_enabled_station_lights = true

	_apply_mayday_command_beacons()


func _infer_mayday_road_dir(scene_pos: Vector3) -> Vector3:
	# 1. Nearest roadway tangent from world_data.traffic_lanes if available
	if world_data != null and not world_data.traffic_lanes.is_empty():
		var s2 := Vector2(scene_pos.x, scene_pos.z)
		var best_d2 := 900.0  # within 30 m
		var best_dir := Vector3.ZERO
		for lane_v: Variant in world_data.traffic_lanes:
			if typeof(lane_v) != TYPE_DICTIONARY:
				continue
			var pts: Array = (lane_v as Dictionary).get("pts", [])
			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				var d2 := Geometry2D.get_closest_point_to_segment(s2, a, b).distance_squared_to(s2)
				if d2 < best_d2:
					var seg := b - a
					if seg.length_squared() > 0.25:
						best_d2 = d2
						best_dir = Vector3(seg.x, 0.0, seg.y).normalized()
		if best_dir.length_squared() > 0.25:
			return best_dir

	# 2. Approach direction from Engine 9 if near scene
	if engine9 != null and is_instance_valid(engine9):
		var e9_pos := engine9.global_position if engine9.is_inside_tree() else engine9.position
		var to_scene := Vector3(scene_pos.x - e9_pos.x, 0.0, scene_pos.z - e9_pos.z)
		if to_scene.length() > 3.0 and to_scene.length() < 120.0:
			return to_scene.normalized()
	return Vector3.FORWARD


func _stage_mayday_chief_c4_alpha(scene_pos: Vector3) -> CommandRigState:
	if _responding_root == null:
		_responding_root = Node3D.new()
		_responding_root.name = "Responding_MultiAgency_Fleet"
		add_child(_responding_root)

	var road_dir := _infer_mayday_road_dir(scene_pos)
	var basis_info := _corridor_basis(road_dir)
	var fwd: Vector3 = basis_info["fwd"]
	var right: Vector3 = basis_info["right"]
	var base_yaw: float = float(basis_info["base_yaw"])
	var road_fwd := Vector2(fwd.x, fwd.z)
	var road_right := Vector2(right.x, right.z)

	var wrecks := _query_wreck_bounds()
	var reserved: Array[Vector3] = []
	for existing in active_responding_units:
		if not is_instance_valid(existing):
			continue
		var ekind := str(existing.get_meta("unit_kind", "ppb"))
		var erad := _unit_footprint(ekind).length()
		var tv: Vector3 = existing.get_meta("target_pos", existing.position) as Vector3
		reserved.append(Vector3(tv.x, tv.z, erad))

	var fp := _unit_footprint("c4")
	var s2 := Vector2(scene_pos.x, scene_pos.z)
	var street := _find_nearest_street_frame(s2, road_fwd)
	var s_fwd: Vector2 = street["fwd"]
	var s_right: Vector2 = street["right"]
	var s_center: Vector2 = street["center_xz"]
	var s_hw: float = float(street["half_width"])
	var hazard := _compute_fire_hazard_zones(scene_pos, _last_call_type if _last_call_type != "" else "structure_fire")
	var buildings: Array[Dictionary] = hazard["buildings"]
	var curb_lat := clampf(s_hw - fp.x - CURB_CLEARANCE_M, 1.35, maxf(1.35, s_hw - fp.x - 0.28))
	var target_xz := _resolve_tactical_curb_staging(
		s_center, s2, s_fwd, s_right, s_hw,
		-MAYDAY_CP_ALPHA_DIST, -curb_lat, base_yaw + deg_to_rad(165.0),
		"c4", fp, wrecks, reserved, buildings, hazard, false
	)
	# Keep Command Post Alpha in clean street view while never stepping inside a building or 1.5x collapse zone
	var d_scene := target_xz.distance_to(s2)
	if d_scene < MAYDAY_CP_ALPHA_MIN:
		var push_xz := _resolve_tactical_curb_staging(
			s_center, s2, s_fwd, s_right, s_hw,
			-MAYDAY_CP_ALPHA_MAX, -curb_lat, base_yaw + deg_to_rad(165.0),
			"c4", fp, wrecks, reserved, buildings, hazard, false
		)
		if push_xz.distance_to(s2) >= MAYDAY_CP_ALPHA_MIN:
			target_xz = push_xz

	var target_gy := _drive_y(target_xz.x, target_xz.y)
	var target_pos := Vector3(target_xz.x, target_gy, target_xz.y)
	# Angle rear command whiteboard (+Z local) toward scene_pos
	var to_scene2 := s2 - target_xz
	var target_yaw := atan2(to_scene2.x, to_scene2.y) if to_scene2.length_squared() > 0.25 else (base_yaw + deg_to_rad(165.0))

	var tag := "mayday_%d" % _unit_serial
	_unit_serial += 1
	var c4_st := _build_chief_c4_rig(tag, _responding_root, target_pos, target_yaw, true, true)
	var unit := c4_st.root
	unit.set_meta("unit_kind", "c4")
	unit.set_meta("callsign", "C4")
	unit.set_meta("unit_label", "PF&R Battalion Chief 4")
	unit.set_meta("call_type", _last_call_type if _last_call_type != "" else "structure_fire")
	unit.set_meta("second_alarm", false)
	unit.set_meta("mayday_cp_alpha", true)
	unit.set_meta("target_pos", target_pos)
	unit.set_meta("arriving", false)
	_set_unit_blocking_mode(unit, true, 0)
	_align_to_terrain_slope(unit, target_xz.x, target_xz.y, target_yaw)

	_scene_c4_rigs.append(c4_st)
	active_responding_units.append(unit)
	return c4_st


func _apply_mayday_command_beacons() -> void:
	var has_scene_c4 := false
	for st in _scene_c4_rigs:
		if st != null and is_instance_valid(st.root) and st.root.visible:
			has_scene_c4 = true
			break

	# Priority triple-flash red roof command pulse cadence when MAYDAY is active
	var cyc := fposmod(_flash_t * 3.8, 1.0)
	var pulse_on := (cyc < 0.16) or (cyc > 0.24 and cyc < 0.40) or (cyc > 0.48 and cyc < 0.64)
	var beacon_energy := MAYDAY_BEACON_PEAK_ENERGY if pulse_on else MAYDAY_BEACON_BASE_ENERGY

	for st in _all_command_rigs():
		if st == null or not is_instance_valid(st.root):
			continue
		var is_scene_rig := (st != _station_c4)
		var pulse_this := is_mayday_command_active and st.root.visible and (is_scene_rig or not has_scene_c4)
		if is_instance_valid(st.command_beacon):
			st.command_beacon.visible = pulse_this
			st.command_beacon.light_energy = beacon_energy if pulse_this else 0.0
			st.command_beacon.omni_range = MAYDAY_BEACON_RANGE if pulse_this else 16.0
		if is_instance_valid(st.beacon_dome):
			st.beacon_dome.visible = pulse_this
			if st.beacon_mat != null:
				st.beacon_mat.emission_energy_multiplier = (9.0 if pulse_on else 2.2) if pulse_this else 0.0


func _all_command_rigs() -> Array[CommandRigState]:
	var out: Array[CommandRigState] = []
	if _station_c4 and is_instance_valid(_station_c4.root):
		out.append(_station_c4)
	for st in _scene_c4_rigs:
		if is_instance_valid(st.root):
			out.append(st)
	return out


func _find_interactable_c4(player_pos: Vector3) -> Dictionary:
	var best := {"found": false, "dist": INF, "rig": null, "action": "", "prompt": ""}
	for st in _all_command_rigs():
		var local_p := st.root.global_transform.affine_inverse() * player_pos
		# Rear command zone behind Chief C4 canopy (+Z local = rear of truck!)
		var rear_center := Vector3(0.0, 0.9, 3.15 + TRAY_SLIDE_M * st.tray_frac * 0.65)
		var d_rear := Vector2(local_p.x - rear_center.x, local_p.z - rear_center.z).length()
		var dy := absf(local_p.y)
		if d_rear > INTERACT_REACH_M or dy > 2.4 or local_p.z < 1.35:
			continue
		if d_rear >= float(best["dist"]):
			continue

		var action := "toggle_tray"
		var prompt := "[E] Slide Out Chief C4 Command Bed Tray (Scott SCBA / Medical / Command Board)"
		if st.tray_open:
			# Driver-left side of deployed tray holds the 4 racked 3M Scott 4500 PSI cylinders (local x < -0.15)
			var needs_air := (donning_ctrl != null and float(donning_ctrl.get("air_psi")) < 4450.0)
			if local_p.x < -0.15 or (needs_air and local_p.z < 4.10):
				action = "swap_scba"
				prompt = "[E] Swap Fresh 3M Scott 4500 PSI Bottle (Chief C4 SCBA Rack)"
			else:
				action = "toggle_tray"
				prompt = "[E] Retract Chief C4 Command Bed Tray  |  (Step Left for Scott 4500 PSI Bottles)"
		best = {
			"found": true,
			"dist": d_rear,
			"rig": st,
			"rig_id": st.rig_id,
			"action": action,
			"prompt": prompt,
		}
	return best


func get_prompt_for_player(player_pos: Vector3) -> Dictionary:
	var hit := _find_interactable_c4(player_pos)
	if not bool(hit["found"]):
		return {"found": false, "prompt": "", "action": "", "rig_id": ""}
	return {
		"found": true,
		"prompt": str(hit["prompt"]),
		"action": str(hit["action"]),
		"rig_id": str(hit["rig_id"]),
	}


func interact(player_pos: Vector3) -> Dictionary:
	var hit := _find_interactable_c4(player_pos)
	if not bool(hit["found"]):
		return {"did": "", "ok": false}
	var st := hit["rig"] as CommandRigState
	var act := str(hit["action"])
	if act == "swap_scba":
		return swap_fresh_scba_bottle(st.rig_id)
	var now_open := _set_rig_tray(st, -1)
	var msg := (
		"Chief C4 Command Tray Deployed — Scott SCBA / Medical / FMA 09 Board Ready"
		if now_open
		else "Chief C4 Command Bed Tray Retracted"
	)
	return {
		"did": "tray_opened" if now_open else "tray_closed",
		"ok": true,
		"tray_open": now_open,
		"rig_id": st.rig_id,
		"msg": msg,
	}


func swap_fresh_scba_bottle(rig_id: String = "station9_c4") -> Dictionary:
	if donning_ctrl and donning_ctrl.has_method("refill_air_bottle"):
		donning_ctrl.call("refill_air_bottle", 4500.0)
	_play_sfx(_wav_scba_swap, -8.0, 1.0)
	scba_bottle_swapped.emit(4500.0, rig_id)
	return {
		"did": "swapped_scba",
		"ok": true,
		"air_psi": 4500.0,
		"tray_open": true,
		"rig_id": rig_id,
		"msg": "Swapped Fresh 3M Scott Air-Pak 4500 PSI Cylinder (100% AIR)",
	}


# =============================================================================
# 2. MULTI-AGENCY EMERGENCY VEHICLE SPAWNERS (AMR + PPB + CHIEF C4)
# =============================================================================

## Unit kinds to spawn, one of each at most. A non-empty `agencies` list is followed exactly;
## on live box-alarm structure/commercial fires with Battalion 4 (C4), PF&R Truck 19 and Engine 19 respond too.
func _resolve_responding_kinds(ctype: String, agencies: Array, include_box_truck: bool = false) -> Array[String]:
	var codes: Array = agencies if not agencies.is_empty() else DEFAULT_AGENCIES.get(ctype, ["C4", "AMR"])
	var kinds: Array[String] = []
	for code in codes:
		var kind: String = AGENCY_UNIT_KIND.get(str(code).strip_edges().to_upper(), "")
		if kind != "" and not kinds.has(kind):
			kinds.append(kind)
	if include_box_truck and (ctype == "structure_fire" or ctype == "commercial_fire"):
		if kinds.has("c4"):
			if not kinds.has("truck"):
				kinds.append("truck")
			if not kinds.has("e2"):
				kinds.append("e2")
	return kinds


func spawn_responding_units(call_type: String, scene_pos: Vector3, road_dir: Vector3 = Vector3.FORWARD,
		agencies: Array = [], instant: bool = false) -> Array[Node3D]:
	## Spawns authentic Portland multi-agency responding fleet staged cleanly along the real street curb
	## near `scene_pos`, strictly outside building footprints, outside the active 1.5x structural collapse
	## & backdraft blast zone, and clear of Engine 9's pump panel & attack-line corridor!
	## When `instant == false` (default), units spawn 65-105 m up `-road_dir`, drive in Code 3
	## at 14-18 m/s with smooth 2.0 deg nose-dive braking & spinning wheels, then park & deploy!
	clear_responding_units()

	var basis_info := _corridor_basis(road_dir)
	var fwd: Vector3 = basis_info["fwd"]
	var right: Vector3 = basis_info["right"]
	var base_yaw: float = float(basis_info["base_yaw"])

	var ctype := call_type.to_lower().strip_edges()
	_last_call_type = ctype
	var layout: Dictionary = UNIT_STAGING.get(ctype, {})
	var plan: Array = []  # Each entry: [unit_kind, along_m, side_m, yaw_offset_deg]
	for kind: String in _resolve_responding_kinds(ctype, agencies, not instant):
		plan.append([kind] + (layout.get(kind, UNIT_STAGING_DEFAULT[kind]) as Array))

	return _spawn_unit_wave(plan, ctype, scene_pos, fwd, right, base_yaw, instant, false)


func spawn_second_alarm_box(scene_pos: Vector3, road_dir: Vector3 = Vector3.FORWARD, instant: bool = false) -> Array[Node3D]:
	## Spawns a 2nd-Alarm mutual-aid reinforcement wave (Mutual-Aid Engine E2 + PF&R Truck 25 + Chief C4 + AMR + PPB)
	## driving in Code 3 along `-road_dir` without disturbing 1st-alarm units already staged on scene!
	_clear_second_alarm_units()

	var basis_info := _corridor_basis(road_dir)
	var fwd: Vector3 = basis_info["fwd"]
	var right: Vector3 = basis_info["right"]
	var base_yaw: float = float(basis_info["base_yaw"])

	var ctype := _last_call_type if _last_call_type != "" else "commercial_fire"
	var has_c4 := false
	var has_truck := false
	for u in active_responding_units:
		if not is_instance_valid(u):
			continue
		var uk := str(u.get_meta("unit_kind", ""))
		if uk == "c4":
			has_c4 = true
		elif uk == "truck":
			has_truck = true

	var plan: Array = [
		["e2"] + (SECOND_ALARM_STAGING["e2"] as Array),
		["c4"] + ((SECOND_ALARM_STAGING["c4"] if has_c4 else UNIT_STAGING_DEFAULT["c4"]) as Array),
		["amr"] + (SECOND_ALARM_STAGING["amr"] as Array),
		["ppb"] + (SECOND_ALARM_STAGING["ppb"] as Array),
	]
	if not has_truck and not instant:
		plan.insert(1, ["truck"] + (SECOND_ALARM_STAGING["truck"] as Array))
	return _spawn_unit_wave(plan, ctype, scene_pos, fwd, right, base_yaw, instant, true)


func _corridor_basis(road_dir: Vector3) -> Dictionary:
	var fwd := Vector3(road_dir.x, 0.0, road_dir.z)
	if fwd.length_squared() < 1e-4:
		fwd = Vector3.FORWARD
	else:
		fwd = fwd.normalized()
	var right := Vector3(-fwd.z, 0.0, fwd.x)  # Right-hand perpendicular on XZ
	var base_yaw := atan2(-fwd.x, -fwd.z)
	return {"fwd": fwd, "right": right, "base_yaw": base_yaw}


func _unit_footprint(kind: String) -> Vector2:
	## Returns (half_wid, half_len) in metres for clearance & avoidance math.
	match kind:
		"truck": return Vector2(1.32, 5.95)
		"e2":    return Vector2(1.26, 4.48)
		"amr":   return Vector2(1.20, 3.38)
		"c4":    return Vector2(1.06, 2.98)
		_:       return Vector2(1.00, 2.54)


func _find_sibling_with_method(cached: Node, method_name: String) -> Node:
	if cached != null and is_instance_valid(cached):
		return cached
	var host := get_parent()
	if host == null:
		return null
	for c in host.get_children():
		if c != self and c.has_method(method_name):
			return c
	return null


func _query_wreck_bounds() -> Array[Dictionary]:
	if crash_physics == null or not is_instance_valid(crash_physics):
		crash_physics = _find_sibling_with_method(crash_physics, "get_active_wreck_bounds")
	if crash_physics != null and is_instance_valid(crash_physics) and crash_physics.has_method("get_active_wreck_bounds"):
		var raw: Variant = crash_physics.call("get_active_wreck_bounds")
		if raw is Array:
			var out: Array[Dictionary] = []
			for item: Variant in (raw as Array):
				if item is Dictionary:
					out.append(item as Dictionary)
			return out
	return []


func _find_nearest_street_frame(scene_xz: Vector2, fallback_fwd: Vector2) -> Dictionary:
	## Snaps any incident coordinate (including off-street building footprints) onto the real Portland
	## street centerline & roadway half-width from TrafficManager.CORRIDORS + world_data.traffic_lanes.
	var f_dir := fallback_fwd.normalized() if fallback_fwd.length_squared() > 1e-4 else Vector2(0.0, -1.0)
	var best_d2 := 42.0 * 42.0
	var best_pt := scene_xz
	var best_seg_dir := f_dir
	var best_hw := 6.15
	var found := false

	for cname: Variant in TrafficManager.CORRIDORS.keys():
		var cdict: Dictionary = TrafficManager.CORRIDORS[cname]
		var hw_name := str(cdict.get("hw", "secondary"))
		var hw_m := float(TrafficManager.ROAD_HALF_WIDTH.get(hw_name, 6.15))
		var pts: Array = cdict.get("pts", [])
		for i in range(pts.size() - 1):
			var a := Vector2(float(pts[i][0]), float(pts[i][1]))
			var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
			var cl := Geometry2D.get_closest_point_to_segment(scene_xz, a, b)
			var d2 := cl.distance_squared_to(scene_xz)
			if d2 < best_d2:
				var seg := b - a
				if seg.length_squared() > 0.25:
					best_d2 = d2
					best_pt = cl
					best_seg_dir = seg.normalized()
					best_hw = hw_m
					found = true

	if world_data != null and not world_data.traffic_lanes.is_empty():
		for lane_v: Variant in world_data.traffic_lanes:
			if not (lane_v is Dictionary):
				continue
			var ldict := lane_v as Dictionary
			var hw_name := str(ldict.get("hw", "tertiary"))
			var hw_m := float(TrafficManager.ROAD_HALF_WIDTH.get(hw_name, 5.35))
			var pts: Array = ldict.get("pts", [])
			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				var cl := Geometry2D.get_closest_point_to_segment(scene_xz, a, b)
				var d2 := cl.distance_squared_to(scene_xz)
				if d2 < best_d2:
					var seg := b - a
					if seg.length_squared() > 0.25:
						best_d2 = d2
						best_pt = cl
						best_seg_dir = seg.normalized()
						best_hw = hw_m
						found = true

	if found and best_seg_dir.dot(f_dir) < 0.0:
		best_seg_dir = -best_seg_dir
	var right_2d := Vector2(-best_seg_dir.y, best_seg_dir.x)
	return {
		"found": found,
		"center_xz": best_pt,
		"fwd": best_seg_dir,
		"right": right_2d,
		"half_width": best_hw,
		"offset_from_street_m": sqrt(best_d2) if found else 0.0,
	}


func get_active_collapse_zone_info(scene_pos: Vector3) -> Dictionary:
	## Computes the active NFPA 1500 / Blue Card 1.5x structural collapse zone and backdraft/flashover
	## standoff radius around `scene_pos` using live FirePropagationEngine building & fire telemetry.
	var hz := _compute_fire_hazard_zones(scene_pos, _last_call_type if _last_call_type != "" else "structure_fire")
	return {
		"active": bool(hz["fire_active"]),
		"fire_center": hz["fire_center"] as Vector3,
		"building_height_m": float(hz["building_height_m"]),
		"collapse_margin_m": float(hz["collapse_margin_m"]),
		"blast_standoff_m": float(hz["blast_standoff_m"]),
		"backdraft_or_flashover": bool(hz["backdraft_or_flashover"]),
		"has_fire_building": not (hz["fire_building"] as Dictionary).is_empty(),
	}


func _compute_fire_hazard_zones(scene_pos: Vector3, ctype: String) -> Dictionary:
	var is_struct_fire := ctype == "structure_fire" or ctype == "commercial_fire"
	var is_car_fire := ctype == "car_fire"
	var is_fire_call := is_struct_fire or is_car_fire or ctype == "gas_leak"
	var fire_center := scene_pos
	var fire_active := is_fire_call
	var backdraft_or_flashover := false
	var buildings: Array[Dictionary] = []
	var fire_building: Dictionary = {}
	var extra_fires: Array[Vector3] = []   # (x, z, standoff_radius)

	_fire_engine_ref = _find_sibling_with_method(_fire_engine_ref, "get_buildings_near")
	if _fire_engine_ref != null and is_instance_valid(_fire_engine_ref):
		var raw_b: Variant = _fire_engine_ref.call("get_buildings_near", scene_pos, 95.0)
		if raw_b is Array:
			for item: Variant in (raw_b as Array):
				if item is Dictionary:
					buildings.append(item as Dictionary)
		if _fire_engine_ref.has_method("get_fire_status"):
			var st_v: Variant = _fire_engine_ref.call("get_fire_status")
			if st_v is Dictionary:
				var st := st_v as Dictionary
				if bool(st.get("active", false)):
					fire_active = true
					if _fire_engine_ref.has_method("get_fire_center"):
						fire_center = _fire_engine_ref.call("get_fire_center") as Vector3
					var hrr_kw := float(st.get("hrr_kw", 0.0))
					var upper_c := float(st.get("temp_upper_c", 22.0))
					backdraft_or_flashover = bool(st.get("backdraft_primed", false)) \
						or bool(st.get("flashover", false)) \
						or hrr_kw >= 2200.0 or upper_c >= 520.0

	_world_fx_ref = _find_sibling_with_method(_world_fx_ref, "get_world_fires")
	if _world_fx_ref != null and is_instance_valid(_world_fx_ref):
		var wf_v: Variant = _world_fx_ref.call("get_world_fires")
		if wf_v is Array:
			for f_v: Variant in (wf_v as Array):
				if f_v is Dictionary:
					var fd := f_v as Dictionary
					var inten := float(fd.get("intensity", 0.0))
					if inten > 0.08:
						var fp3: Vector3 = fd.get("pos", Vector3.ZERO) as Vector3
						extra_fires.append(Vector3(fp3.x, fp3.z, clampf(11.0 + inten * 5.0, 12.0, 18.0)))

	# Identify the burning structure footprint to enforce its exact 1.5x structural collapse zone
	var bldg_height := DEFAULT_BLDG_HEIGHT_M
	if is_struct_fire or fire_active:
		var probe2 := Vector2(fire_center.x, fire_center.z)
		var best_bd := 24.0
		for b: Dictionary in buildings:
			var d := _point_obb_signed_dist(probe2, float(b["x"]), float(b["z"]), float(b["lu"]) * 0.5, float(b["lv"]) * 0.5, float(b["yaw"]))
			if d < best_bd:
				best_bd = d
				fire_building = b
		if not fire_building.is_empty():
			var fy := float(fire_building.get("floor_y", 0.0))
			var pk := float(fire_building.get("peak", fy + DEFAULT_BLDG_HEIGHT_M))
			bldg_height = clampf(pk - fy, 6.5, 24.0)

	var collapse_margin := COLLAPSE_ZONE_MULT * bldg_height if is_struct_fire else 0.0
	var blast_standoff := 0.0
	if is_struct_fire:
		blast_standoff = BACKDRAFT_BLAST_STANDOFF_M if backdraft_or_flashover else maxf(FIRE_STANDOFF_MIN_M, collapse_margin + 3.0)
	elif is_car_fire:
		blast_standoff = CAR_FIRE_STANDOFF_M
	elif ctype == "gas_leak":
		blast_standoff = 18.0

	return {
		"is_struct_fire": is_struct_fire,
		"fire_active": fire_active,
		"fire_center": fire_center,
		"fire_xz": Vector2(fire_center.x, fire_center.z),
		"buildings": buildings,
		"fire_building": fire_building,
		"building_height_m": bldg_height,
		"collapse_margin_m": collapse_margin,
		"blast_standoff_m": blast_standoff,
		"backdraft_or_flashover": backdraft_or_flashover,
		"extra_fires": extra_fires,
	}


static func _point_obb_signed_dist(p: Vector2, bx: float, bz: float, hu: float, hv: float, yaw: float) -> float:
	var dx := p.x - bx
	var dz := p.y - bz
	var c := cos(yaw)
	var s := sin(yaw)
	var u := absf(dx * c - dz * s) - hu
	var v := absf(dx * s + dz * c) - hv
	return Vector2(maxf(u, 0.0), maxf(v, 0.0)).length() + minf(maxf(u, v), 0.0)


func _vehicle_obb_hits_building(xz: Vector2, yaw: float, fp: Vector2, buildings: Array[Dictionary], pad: float = 0.65) -> bool:
	var fwd := Vector2(-sin(yaw), -cos(yaw))
	var right := Vector2(-fwd.y, fwd.x)
	var wx := fp.x + pad
	var wz := fp.y + pad
	var samples: Array[Vector2] = [
		xz,
		xz + right * wx + fwd * wz,
		xz - right * wx + fwd * wz,
		xz + right * wx - fwd * wz,
		xz - right * wx - fwd * wz,
	]
	for b: Dictionary in buildings:
		var bx := float(b["x"])
		var bz := float(b["z"])
		var hu := float(b["lu"]) * 0.5
		var hv := float(b["lv"]) * 0.5
		var byaw := float(b["yaw"])
		var reach := hu + hv + wx + wz + 2.0
		if absf(xz.x - bx) > reach or absf(xz.y - bz) > reach:
			continue
		for pt in samples:
			if _point_obb_signed_dist(pt, bx, bz, hu, hv, byaw) < 0.0:
				return true
	# Layer-2 Jolt building collider check catches hero footprints (Station 9, Fred Meyer, walk-in shells) too!
	if is_inside_tree() and get_world_3d() != null:
		if _bldg_query_box == null:
			_bldg_query_box = BoxShape3D.new()
			_bldg_query_params = PhysicsShapeQueryParameters3D.new()
			_bldg_query_params.shape = _bldg_query_box
			_bldg_query_params.collision_mask = LAYER_BUILDING
		_bldg_query_box.size = Vector3(wx * 2.0, 1.8, wz * 2.0)
		var gy := _drive_y(xz.x, xz.y)
		_bldg_query_params.transform = Transform3D(Basis(Vector3.UP, yaw), Vector3(xz.x, gy + 1.25, xz.y))
		var hits := get_world_3d().direct_space_state.intersect_shape(_bldg_query_params, 2)
		if not hits.is_empty():
			return true
	return false


func _vehicle_inside_collapse_or_blast_zone(xz: Vector2, yaw: float, fp: Vector2, kind: String, hazard: Dictionary) -> bool:
	var blast_r := float(hazard["blast_standoff_m"])
	var collapse_m := float(hazard["collapse_margin_m"])
	var extra_ems := AMR_EXTRA_STANDOFF_M if kind == "amr" else 0.0
	var fwd := Vector2(-sin(yaw), -cos(yaw))
	var right := Vector2(-fwd.y, fwd.x)
	var samples: Array[Vector2] = [
		xz,
		xz + right * fp.x + fwd * fp.y,
		xz - right * fp.x + fwd * fp.y,
		xz + right * fp.x - fwd * fp.y,
		xz - right * fp.x - fwd * fp.y,
	]
	if bool(hazard["is_struct_fire"]):
		var fb: Dictionary = hazard["fire_building"]
		if not fb.is_empty():
			var bx := float(fb["x"])
			var bz := float(fb["z"])
			var hu := float(fb["lu"]) * 0.5
			var hv := float(fb["lv"]) * 0.5
			var byaw := float(fb["yaw"])
			var need_col := collapse_m + 0.8 + extra_ems
			for pt in samples:
				if _point_obb_signed_dist(pt, bx, bz, hu, hv, byaw) < need_col:
					return true
	if blast_r > 0.1:
		var fxz: Vector2 = hazard["fire_xz"]
		var need_blast := blast_r + extra_ems
		for pt in samples:
			if pt.distance_to(fxz) < need_blast:
				return true
	for ef: Vector3 in (hazard["extra_fires"] as Array):
		var exz := Vector2(ef.x, ef.y)
		var er := ef.z + extra_ems
		for pt in samples:
			if pt.distance_to(exz) < er:
				return true
	return false


func _blocks_engine9_pump_or_attack(xz: Vector2, yaw: float, fp: Vector2, scene_xz: Vector2, hazard: Dictionary) -> bool:
	var fwd := Vector2(-sin(yaw), -cos(yaw))
	var right := Vector2(-fwd.y, fwd.x)
	var samples: Array[Vector2] = [
		xz,
		xz + right * fp.x + fwd * fp.y,
		xz - right * fp.x + fwd * fp.y,
		xz + right * fp.x - fwd * fp.y,
		xz - right * fp.x - fwd * fp.y,
	]

	# 0. Always keep the active scene fire hydrant nozzle face unobstructed so Engine 9 / Engine 19 can wrap 5" LDH!
	var scene_hyd_xz := Vector2.INF
	if world_data != null and world_data.has_method("find_nearest_hydrant"):
		var sh: Dictionary = world_data.find_nearest_hydrant(scene_xz.x, scene_xz.y)
		if float(sh.get("dist_m", INF)) <= 85.0:
			var hp3: Vector3 = sh.get("pos", Vector3.ZERO) as Vector3
			scene_hyd_xz = Vector2(hp3.x, hp3.z)
			for pt in samples:
				if pt.distance_to(scene_hyd_xz) < HYDRANT_KEEP_CLEAR_M:
					return true

	if engine9 == null or not is_instance_valid(engine9):
		return false
	var e9_pos := engine9.global_position if engine9.is_inside_tree() else engine9.position
	var e9_xz := Vector2(e9_pos.x, e9_pos.z)
	if e9_xz.distance_to(scene_xz) > 95.0:
		return false   # Engine 9 still in quarters or en route far from the incident
	var e9_b := engine9.global_transform.basis if engine9.is_inside_tree() else engine9.transform.basis
	var e9_fwd := Vector2(-e9_b.z.x, -e9_b.z.z)
	if e9_fwd.length_squared() < 1e-4:
		e9_fwd = Vector2(0.0, -1.0)
	else:
		e9_fwd = e9_fwd.normalized()
	var e9_right := Vector2(-e9_fwd.y, e9_fwd.x)

	# 1. Keep Engine 9's hull, driver-side 1500 GPM pump panel, officer-side hydraulic ladder rack,
	#    front bumper intake (+9.5 m) AND rear tailboard hose beds (-11.2 m -> >= 6.6 m behind tailboard) clear!
	for pt in samples:
		var rel := pt - e9_xz
		var lx := rel.dot(e9_right)
		var lz := rel.dot(e9_fwd)
		if lx >= -E9_PUMP_SIDE_CLEAR_M and lx <= E9_OFFICER_SIDE_CLEAR_M and lz >= -E9_TAILBOARD_CLEAR_M and lz <= E9_FRONT_CLEAR_M:
			return true

	# 2. Keep Engine 9's straight attack-line hoselay path to the fire/incident completely unobstructed!
	var fxz: Vector2 = hazard["fire_xz"] if bool(hazard["fire_active"]) else scene_xz
	var d_hose := e9_xz.distance_to(fxz)
	if d_hose > 4.0 and d_hose < 85.0:
		var hose_clear := fp.x + 2.85
		for pt in samples:
			var cl := Geometry2D.get_closest_point_to_segment(pt, e9_xz, fxz)
			if cl.distance_to(pt) < hose_clear:
				return true

	# 3. Keep Engine 9's front/side hydrant supply corridor (5" LDH from nearest hydrant to front/midship intakes) clear!
	if world_data != null and world_data.has_method("find_nearest_hydrant"):
		var eh: Dictionary = world_data.find_nearest_hydrant(e9_xz.x, e9_xz.y)
		var eh_dist := float(eh.get("dist_m", INF))
		if eh_dist <= 75.0:
			var ehp3: Vector3 = eh.get("pos", Vector3.ZERO) as Vector3
			var hyd_xz := Vector2(ehp3.x, ehp3.z)
			var e9_front_intake := e9_xz + e9_fwd * 4.2
			var hyd_clear := fp.x + HYDRANT_CORRIDOR_PAD_M
			for pt in samples:
				if pt.distance_to(hyd_xz) < HYDRANT_KEEP_CLEAR_M:
					return true
				if Geometry2D.get_closest_point_to_segment(pt, e9_xz, hyd_xz).distance_to(pt) < hyd_clear:
					return true
				if Geometry2D.get_closest_point_to_segment(pt, e9_front_intake, hyd_xz).distance_to(pt) < hyd_clear:
					return true
	return false


func _compute_truck19_exposure_slot(street_center: Vector2, scene_xz: Vector2,
		road_fwd: Vector2, road_right: Vector2, road_half_w: float,
		hazard: Dictionary, fp: Vector2) -> Dictionary:
	## Positions PF&R Truck 19 (100' Pierce Arrow XT Aerial) on the primary exposure side for clear
	## aerial/ladder roof & exposure scrub access while staying inside the street curb and clear of Engine 9.
	var fire_xz: Vector2 = hazard["fire_xz"] if bool(hazard["fire_active"]) else scene_xz
	var bldg_side_sign := 1.0 if (fire_xz - street_center).dot(road_right) >= 0.0 else -1.0
	var max_curb := maxf(1.35, road_half_w - fp.x - CURB_CLEARANCE_M)
	var fb: Dictionary = hazard["fire_building"]
	var buildings: Array[Dictionary] = hazard["buildings"]

	var exp_along_sign := 1.0
	var exp_along_dist := 24.0
	var exposure_found := false
	if not buildings.is_empty():
		var fire_bx := float(fb.get("x", fire_xz.x))
		var fire_bz := float(fb.get("z", fire_xz.y))
		var best_score := INF
		for b: Dictionary in buildings:
			var bx := float(b.get("x", 0.0))
			var bz := float(b.get("z", 0.0))
			var d_fire := Vector2(bx - fire_bx, bz - fire_bz).length()
			if d_fire < 3.0 or d_fire > 34.0:
				continue   # skip the fire building itself and distant non-exposures
			var rel_s := Vector2(bx, bz) - street_center
			var same_side := (rel_s.dot(road_right) * bldg_side_sign) >= -2.0
			var score := d_fire - (6.0 if same_side else 0.0)
			if score < best_score:
				best_score = score
				var a_proj := rel_s.dot(road_fwd)
				if absf(a_proj) > 2.5:
					exp_along_sign = 1.0 if a_proj >= 0.0 else -1.0
					exp_along_dist = clampf(absf(a_proj) + 5.0, 21.0, 29.0)
					exposure_found = true

	var collapse_m := float(hazard.get("collapse_margin_m", 0.0))
	var along_m := exp_along_sign * maxf(exp_along_dist, collapse_m + 6.5)
	# Cant the aerial ~7.5 deg toward the exposure roofline for optimal turntable/outrigger geometry,
	# compensating curb setback by fp.y * sin(yaw_off) so front & rear bumpers stay 100% inside the curb!
	var yaw_off_deg := 7.5 * bldg_side_sign * exp_along_sign
	var swing_pad := fp.y * sin(deg_to_rad(absf(yaw_off_deg)))
	var safe_curb := maxf(1.25, max_curb - swing_pad)
	var side_m := bldg_side_sign * safe_curb
	return {
		"along_m": along_m,
		"side_m": side_m,
		"yaw_off_deg": yaw_off_deg,
		"exp_along_sign": exp_along_sign,
		"bldg_side_sign": bldg_side_sign,
		"exposure_found": exposure_found,
		"exposure_side": ("DELTA_EXPOSURE" if exp_along_sign > 0.0 else "BRAVO_EXPOSURE"),
	}


func _spot_is_clear_tactical(xz: Vector2, yaw: float, kind: String, fp: Vector2,
		scene_xz: Vector2, wrecks: Array[Dictionary], reserved: Array[Vector3],
		buildings: Array[Dictionary], hazard: Dictionary, check_fire_zones: bool) -> bool:
	var unit_rad := fp.length()
	for wb: Dictionary in wrecks:
		var wp: Vector3 = wb.get("pos", Vector3.ZERO)
		var wr: float = float(wb.get("radius", 3.2))
		var need := wr + unit_rad + 1.35
		if xz.distance_squared_to(Vector2(wp.x, wp.z)) < need * need:
			return false
	for res_v: Vector3 in reserved:
		var need_u := res_v.z + unit_rad + 1.65
		if xz.distance_squared_to(Vector2(res_v.x, res_v.y)) < need_u * need_u:
			return false
	if _vehicle_obb_hits_building(xz, yaw, fp, buildings):
		return false
	if check_fire_zones and _vehicle_inside_collapse_or_blast_zone(xz, yaw, fp, kind, hazard):
		return false
	if _blocks_engine9_pump_or_attack(xz, yaw, fp, scene_xz, hazard):
		return false
	return true


func _resolve_tactical_curb_staging(street_center: Vector2, scene_xz: Vector2,
		road_fwd: Vector2, road_right: Vector2, road_half_w: float,
		along_m: float, side_m: float, target_yaw: float, kind: String, fp: Vector2,
		wrecks: Array[Dictionary], reserved: Array[Vector3],
		buildings: Array[Dictionary], hazard: Dictionary, preserve_exact_if_clear: bool) -> Vector2:
	## Solves a real street-curb staging spot strictly inside the roadway half-width, outside every building
	## footprint, strictly outside the active 1.5x structural collapse & backdraft blast zone, and clear of
	## Engine 9's pump panel, attack-line path, wrecks & other responding apparatus.
	var check_fire := bool(hazard["fire_active"]) or bool(hazard["is_struct_fire"])
	if preserve_exact_if_clear and not check_fire:
		var exact_xz := scene_xz + road_fwd * along_m + road_right * side_m
		if _spot_is_clear_tactical(exact_xz, target_yaw, kind, fp, scene_xz, wrecks, reserved, buildings, hazard, false):
			return exact_xz

	var max_curb := maxf(1.25, road_half_w - fp.x - CURB_CLEARANCE_M)
	var pref_sign := -1.0 if side_m < 0.0 else 1.0
	var curb_mag := clampf(absf(side_m), minf(2.2, max_curb), max_curb)
	var along_sign := -1.0 if along_m < 0.0 else 1.0

	# Reserve Engine 9's prime first-due fire-attack curb slot + tailboard + front/side hydrant corridor right in front of the fire building
	var e9_en_route := true
	if engine9 != null and is_instance_valid(engine9):
		var e9_p := engine9.global_position if engine9.is_inside_tree() else engine9.position
		e9_en_route = Vector2(e9_p.x, e9_p.z).distance_to(scene_xz) > 65.0
	var e9_reserved_slot := check_fire and e9_en_route
	var bldg_side_sign := 1.0 if (scene_xz - street_center).dot(road_right) >= 0.0 else -1.0

	var best_fallback := street_center + road_fwd * along_m + road_right * (pref_sign * curb_mag)
	for step_i in range(16):
		var delta_along := 0.0 if step_i == 0 else (along_sign * float((step_i + 1) / 2) * 4.5 * (1.0 if step_i % 2 == 1 else -1.0))
		var cand_along := along_m + delta_along
		for s_try: float in [pref_sign, -pref_sign]:
			if e9_reserved_slot and absf(cand_along) < 14.5 and s_try == bldg_side_sign:
				continue
			var cand_xz := street_center + road_fwd * cand_along + road_right * (s_try * curb_mag)
			if _spot_is_clear_tactical(cand_xz, target_yaw, kind, fp, scene_xz, wrecks, reserved, buildings, hazard, check_fire):
				return cand_xz
	# Guaranteed fallback: keep stepping outward along the preferred street direction outside collapse/buildings
	for k in range(1, 14):
		var out_along := along_m + along_sign * (32.0 + float(k) * 5.0)
		var cand_xz := street_center + road_fwd * out_along + road_right * (pref_sign * curb_mag)
		if _spot_is_clear_tactical(cand_xz, target_yaw, kind, fp, scene_xz, wrecks, reserved, buildings, hazard, check_fire):
			return cand_xz
	return best_fallback


func _resolve_clear_staging_xz(desired_xz: Vector2, road_fwd: Vector2, unit_radius: float,
		wrecks: Array[Dictionary], reserved: Array[Vector3]) -> Vector2:
	var xz := desired_xz
	var fp := Vector2(maxf(unit_radius * 0.35, 1.05), maxf(unit_radius * 0.85, 2.8))
	var buildings: Array[Dictionary] = []
	_fire_engine_ref = _find_sibling_with_method(_fire_engine_ref, "get_buildings_near")
	if _fire_engine_ref != null and is_instance_valid(_fire_engine_ref):
		var raw_b: Variant = _fire_engine_ref.call("get_buildings_near", Vector3(desired_xz.x, _z0, desired_xz.y), 75.0)
		if raw_b is Array:
			for item: Variant in (raw_b as Array):
				if item is Dictionary:
					buildings.append(item as Dictionary)
	var yaw := atan2(-road_fwd.x, -road_fwd.y)
	for _attempt in range(12):
		var hit := false
		for wb: Dictionary in wrecks:
			var wp: Vector3 = wb.get("pos", Vector3.ZERO)
			var wr: float = float(wb.get("radius", 3.2))
			var need := wr + unit_radius + 1.35
			if xz.distance_squared_to(Vector2(wp.x, wp.z)) < need * need:
				xz -= road_fwd * 4.0
				hit = true
				break
		if hit:
			continue
		for res_v: Vector3 in reserved:
			var need_u := res_v.z + unit_radius + 1.4
			if xz.distance_squared_to(Vector2(res_v.x, res_v.y)) < need_u * need_u:
				xz -= road_fwd * 4.5
				hit = true
				break
		if hit:
			continue
		if _vehicle_obb_hits_building(xz, yaw, fp, buildings):
			xz -= road_fwd * 4.5
			hit = true
			continue
		if not hit:
			break
	return xz


func _spawn_unit_wave(plan: Array, ctype: String, scene_pos: Vector3, fwd: Vector3, right: Vector3,
		base_yaw: float, instant: bool, is_second_alarm: bool) -> Array[Node3D]:
	var fallback_fwd := Vector2(fwd.x, fwd.z)
	var scene_xz := Vector2(scene_pos.x, scene_pos.z)
	var street := _find_nearest_street_frame(scene_xz, fallback_fwd)
	var use_street := bool(street["found"]) and (not instant or ctype == "structure_fire" or ctype == "commercial_fire" or float(street["offset_from_street_m"]) > float(street["half_width"]))
	var road_fwd: Vector2 = street["fwd"] if use_street else fallback_fwd
	var road_right: Vector2 = street["right"] if use_street else Vector2(right.x, right.z)
	var street_center: Vector2 = street["center_xz"] if use_street else scene_xz
	var road_half_w: float = float(street["half_width"])
	var eff_base_yaw := atan2(-road_fwd.x, -road_fwd.y) if use_street else base_yaw

	var wrecks := _query_wreck_bounds()
	var hazard := _compute_fire_hazard_zones(scene_pos, ctype)
	var buildings: Array[Dictionary] = hazard["buildings"]
	var reserved: Array[Vector3] = []  # (x, z, radius) of already-staged/planned units
	for existing in active_responding_units:
		if not is_instance_valid(existing):
			continue
		var ekind := str(existing.get_meta("unit_kind", "ppb"))
		var efp := _unit_footprint(ekind)
		var erad := efp.length()
		var tpos: Variant = existing.get_meta("target_pos", existing.position)
		if tpos is Vector3:
			var tv: Vector3 = tpos
			reserved.append(Vector3(tv.x, tv.z, erad))
		else:
			reserved.append(Vector3(existing.position.x, existing.position.z, erad))

	var is_box_fire := (ctype == "structure_fire" or ctype == "commercial_fire")
	var truck_slot_info: Dictionary = {}
	if is_box_fire:
		truck_slot_info = _compute_truck19_exposure_slot(
			street_center, scene_xz, road_fwd, road_right, road_half_w, hazard, _unit_footprint("truck")
		)

	var spawned: Array[Node3D] = []
	for idx in range(plan.size()):
		var spec: Array = plan[idx]
		var kind: String = spec[0]
		var along_m: float = float(spec[1])
		var side_m: float = float(spec[2])
		var yaw_off: float = deg_to_rad(float(spec[3]))
		var fp := _unit_footprint(kind)
		var unit_rad := fp.length()

		# Box-alarm fireground choreography:
		# - Truck 19 takes exposure-side aerial/ladder access
		# - Battalion Chief 4 & Engine 19 take the opposite flank (Command Post Alpha + water supply), clear of Engine 9 tailboard/hydrant
		# - AMR Medic takes cold-zone opposite curb nose-out for rapid patient egress
		if is_box_fire and not truck_slot_info.is_empty():
			var exp_sign := float(truck_slot_info["exp_along_sign"])
			var bldg_side := float(truck_slot_info["bldg_side_sign"])
			if kind == "truck":
				along_m = float(truck_slot_info["along_m"])
				side_m = float(truck_slot_info["side_m"])
				yaw_off = deg_to_rad(float(truck_slot_info["yaw_off_deg"]))
			elif kind == "c4":
				along_m = -exp_sign * absf(along_m)
				side_m = -bldg_side * absf(side_m)
			elif kind == "e2":
				along_m = -exp_sign * maxf(absf(along_m), 37.5)
				side_m = bldg_side * absf(side_m)
			elif kind == "amr":
				along_m = exp_sign * maxf(absf(along_m), 33.5)
				side_m = -bldg_side * absf(side_m)
				yaw_off = 0.0 if exp_sign > 0.0 else PI   # Nose pointed outward away from fire for zero-backup egress!

		var target_yaw := eff_base_yaw + yaw_off

		var target_xz := _resolve_tactical_curb_staging(
			street_center, scene_xz, road_fwd, road_right, road_half_w,
			along_m, side_m, target_yaw, kind, fp, wrecks, reserved, buildings, hazard, instant
		)
		# Keep Chief C4's rear Command Whiteboard (+Z) facing toward the incident cleanly when on fire scenes
		if kind == "c4" and is_box_fire:
			var to_inc := scene_xz - target_xz
			if to_inc.length_squared() > 1.0:
				var curb_dir := road_fwd if to_inc.dot(road_fwd) >= 0.0 else -road_fwd
				target_yaw = atan2(curb_dir.x, curb_dir.y) + deg_to_rad(-10.0 if side_m < 0.0 else 10.0)

		reserved.append(Vector3(target_xz.x, target_xz.y, unit_rad))

		var target_gy := _drive_y(target_xz.x, target_xz.y)
		var target_pos := Vector3(target_xz.x, target_gy, target_xz.y)

		# Compute Code-3 street spawn position 65-105 m up `-road_dir` when driving in!
		var spawn_dist := 0.0
		var cruise_spd := ARRIVAL_SPEED_MAX
		var start_xz := target_xz
		var start_yaw := target_yaw
		if not instant:
			var base_stagger := 68.0 + float(idx) * 11.5 + (6.0 if is_second_alarm else 0.0)
			spawn_dist = clampf(base_stagger, ARRIVAL_DIST_MIN, ARRIVAL_DIST_MAX)
			var kind_spd := 17.4 if kind == "ppb" else (16.4 if kind == "c4" else (15.4 if kind == "amr" else (14.2 if kind == "truck" else 14.6)))
			cruise_spd = clampf(kind_spd - float(idx) * 0.25, ARRIVAL_SPEED_MIN, ARRIVAL_SPEED_MAX)
			start_xz = target_xz - road_fwd * spawn_dist
			start_yaw = eff_base_yaw

		var start_pos := Vector3(start_xz.x, _drive_y(start_xz.x, start_xz.y), start_xz.y)
		var tag := ("2A_%d" % _unit_serial) if is_second_alarm else ("%d" % _unit_serial)
		_unit_serial += 1

		var unit: Node3D = null
		var c4_st: CommandRigState = null
		match kind:
			"amr":
				unit = _spawn_amr_unit("Scene_AMR_%s" % tag, start_pos, start_yaw)
			"ppb":
				unit = _spawn_ppb_unit("Scene_PPB_%s" % tag, start_pos, start_yaw)
			"e2":
				unit = _spawn_e2_unit("Scene_Engine19_%s" % tag, start_pos, start_yaw)
			"truck":
				unit = _spawn_truck_unit("Scene_Truck19_%s" % tag, start_pos, start_yaw)
			"c4":
				# Open C4 slide-out tray immediately on instant stage, or automatically upon braking to a stop!
				c4_st = _build_chief_c4_rig("scene_%s" % tag, _responding_root, start_pos, start_yaw, instant, true)
				_scene_c4_rigs.append(c4_st)
				unit = c4_st.root

		if unit == null:
			continue

		var sync_grp := idx % 2
		unit.set_meta("unit_kind", kind)
		match kind:
			"c4":
				unit.set_meta("callsign", "C4")
				unit.set_meta("unit_label", "PF&R Battalion Chief 4")
				unit.set_meta("tactical_role", "command_post_alpha")
			"truck":
				unit.set_meta("callsign", "T19")
				unit.set_meta("unit_label", "PF&R Truck 19")
				unit.set_meta("tactical_role", "exposure_aerial_access")
				unit.set_meta("aerial_access_ready", true)
				if not truck_slot_info.is_empty():
					unit.set_meta("exposure_side", str(truck_slot_info["exposure_side"]))
			"e2":
				unit.set_meta("callsign", "E19")
				unit.set_meta("unit_label", "PF&R Engine 19")
				unit.set_meta("tactical_role", "water_supply_and_backup")
			"amr":
				unit.set_meta("callsign", "AMR 309")
				unit.set_meta("unit_label", "AMR Medic 309")
				unit.set_meta("tactical_role", "ems_egress_staging")
			_:
				unit.set_meta("callsign", "PPB")
				unit.set_meta("unit_label", "PPB Traffic Control")
				unit.set_meta("tactical_role", "traffic_blocking")

		_align_to_terrain_slope(unit, start_xz.x, start_xz.y, start_yaw)
		unit.set_meta("call_type", ctype)
		unit.set_meta("second_alarm", is_second_alarm)
		unit.set_meta("target_pos", target_pos)
		unit.set_meta("arriving", not instant)
		_set_unit_blocking_mode(unit, instant, sync_grp)
		active_responding_units.append(unit)
		spawned.append(unit)

		var want_officer := (kind == "ppb") and (ctype in PPB_OFFICER_CALL_TYPES)
		var off_side := -1.0 if side_m >= 0.0 else 1.0

		var rig := ArrivalRig.new()
		rig.root = unit
		rig.kind = kind
		rig.call_type = ctype
		rig.c4_state = c4_st
		rig.target_xz = target_xz
		rig.target_yaw = target_yaw
		rig.road_fwd = road_fwd
		rig.road_right = road_right
		rig.side_m = side_m
		rig.half_wid = fp.x
		rig.half_len = fp.y
		rig.dist_left = spawn_dist
		rig.total_dist = spawn_dist
		rig.cruise_speed = cruise_spd
		rig.cur_speed = 0.0 if instant else cruise_spd * 0.85
		rig.cur_xz = start_xz
		rig.cur_yaw = start_yaw
		rig.wheel_radius = 0.52 if (kind == "e2" or kind == "truck") else (0.46 if kind == "amr" else 0.42)
		rig.arrived = instant
		rig.sync_group = sync_grp
		rig.deploy_ppb_officer = want_officer
		rig.officer_side_sign = off_side
		_collect_wheel_nodes(unit, rig.wheel_nodes)
		_arrivals.append(rig)

		if instant and want_officer:
			_deploy_ppb_traffic_officer(rig, is_second_alarm)

	return spawned


func _clear_second_alarm_units() -> void:
	var freed_roots: Array[Node3D] = []
	var kept_units: Array[Node3D] = []
	for u in active_responding_units:
		if is_instance_valid(u) and bool(u.get_meta("second_alarm", false)):
			freed_roots.append(u)
			u.queue_free()
		elif is_instance_valid(u):
			kept_units.append(u)
	if freed_roots.is_empty():
		return
	active_responding_units = kept_units
	_scene_c4_rigs = _scene_c4_rigs.filter(func(st: CommandRigState) -> bool: return is_instance_valid(st.root) and not freed_roots.has(st.root))
	_arrivals = _arrivals.filter(func(r: ArrivalRig) -> bool: return is_instance_valid(r.root) and not freed_roots.has(r.root))
	var kept_officers: Array[PPBOfficerRig] = []
	var kept_officer_nodes: Array[Node3D] = []
	for off in _ppb_officers:
		if off.is_second_alarm or freed_roots.has(off.cruiser):
			if is_instance_valid(off.root):
				off.root.queue_free()
		elif is_instance_valid(off.root):
			kept_officers.append(off)
			kept_officer_nodes.append(off.root)
	_ppb_officers = kept_officers
	active_ppb_officers = kept_officer_nodes
	var kept_fl: Array[FlasherRig] = []
	for fl in _flashers:
		if is_instance_valid(fl.light_a) and not freed_roots.has(fl.light_a.get_parent() as Node3D):
			kept_fl.append(fl)
	_flashers = kept_fl
	_beams = _beams.filter(func(bm: BeamRig) -> bool: return kept_fl.has(bm.flasher))


func clear_responding_units() -> void:
	for u in active_responding_units:
		if is_instance_valid(u):
			u.queue_free()
	active_responding_units.clear()
	_scene_c4_rigs.clear()
	_arrivals.clear()
	for off in _ppb_officers:
		if is_instance_valid(off.root):
			off.root.queue_free()
	_ppb_officers.clear()
	active_ppb_officers.clear()
	# Prune flashers belonging to freed responding units (keep Station 9 Chief C4!)
	var kept: Array[FlasherRig] = []
	for fl in _flashers:
		if is_instance_valid(fl.light_a) and _station_c4 and fl.light_a.get_parent() == _station_c4.root:
			kept.append(fl)
	_flashers = kept
	_beams = _beams.filter(func(bm: BeamRig) -> bool: return kept.has(bm.flasher))
	set_mayday_command_mode(false)


func despawn_scene_units() -> void:
	## Alias for `clear_responding_units()`.
	clear_responding_units()


func get_arrival_status() -> Array[Dictionary]:
	## Introspection helper returning arrival progress for every active responding unit.
	var out: Array[Dictionary] = []
	for rig in _arrivals:
		if not is_instance_valid(rig.root):
			continue
		var has_off := false
		for off in _ppb_officers:
			if off.cruiser == rig.root and is_instance_valid(off.root):
				has_off = true
				break
		out.append({
			"name": rig.root.name,
			"kind": rig.kind,
			"arrived": rig.arrived,
			"dist_left": rig.dist_left,
			"speed_mps": rig.cur_speed,
			"pitch_deg": rad_to_deg(rig.pitch_rad),
			"peak_nose_dive_deg": rig.peak_nose_dive_deg,
			"wheel_spin_rad": rig.wheel_spin_rad,
			"has_officer": has_off,
		})
	return out


func _spawn_truck_unit(unit_name: String, pos: Vector3, yaw_rad: float) -> Node3D:
	var root := Node3D.new()
	root.name = unit_name
	root.position = pos
	root.rotation.y = yaw_rad
	_responding_root.add_child(root)

	var vis := _load_glb_instance(GLB_PFR_TRUCK)
	if vis:
		vis.name = "PFR_Truck25_Aerial_Mesh"
		# Exact real US Pierce Arrow XT 100' Aerial Ladder proportions: 2.58 m wide x 3.56 m tall x 11.85 m long
		vis.scale = Vector3(2.58 / 3.366, 1.0, 0.94)
		_set_vis_range(vis, 380.0)
		root.add_child(vis)
	else:
		var fb := _load_glb_instance(GLB_BACKUP_ENGINE)
		if fb:
			fb.name = "PFR_Truck25_Aerial_Mesh"
			fb.scale = Vector3(2.55 / 3.38, 3.15 / 4.11, 1.12)
			_set_vis_range(fb, 380.0)
			root.add_child(fb)
		else:
			_add_fallback_box(root, Vector3(0.0, 1.60, 0.0), Vector3(2.58, 3.20, 11.85), Color(0.78, 0.04, 0.04))

	_add_vehicle_collider(root, "Truck25_Solid_Layer3", Vector3(0.0, 1.60, -0.15), Vector3(2.58, 3.20, 11.85))
	_attach_emergency_lights(root, "truck", Vector3(0.0, 2.98, -4.52), Vector3(0.0, 1.02, -6.05), true)
	return root


func _spawn_e2_unit(unit_name: String, pos: Vector3, yaw_rad: float) -> Node3D:
	var root := Node3D.new()
	root.name = unit_name
	root.position = pos
	root.rotation.y = yaw_rad
	_responding_root.add_child(root)

	var vis := _load_glb_instance(GLB_BACKUP_ENGINE)
	if vis:
		vis.name = "Backup_Engine_E2_Mesh"
		# Exact real US Pierce Fire Engine proportions: 2.50 m wide x 3.00 m tall x 8.93 m long, tires at Y = 0.0
		vis.scale = Vector3(2.50 / 3.38, 3.00 / 4.11, 0.96)
		_set_vis_range(vis, 380.0)
		root.add_child(vis)
	else:
		var fb := _load_glb_instance(GLB_BACKUP_ENGINE_FALLBACK)
		if fb:
			fb.name = "Backup_Engine_E2_Mesh"
			fb.scale = Vector3(2.58 / 3.91, 3.08 / 4.10, 1.0)
			_set_vis_range(fb, 380.0)
			root.add_child(fb)
		else:
			_add_fallback_box(root, Vector3(0.0, 1.50, 0.0), Vector3(2.50, 3.00, 8.93), Color(0.76, 0.05, 0.05))

	_add_vehicle_collider(root, "E2_Solid_Layer3", Vector3(0.0, 1.50, 0.0), Vector3(2.50, 3.00, 8.93))
	_attach_emergency_lights(root, "e2", Vector3(0.0, 3.06, -3.15), Vector3(0.0, 1.05, -4.48), true)
	return root


func _spawn_amr_unit(unit_name: String, pos: Vector3, yaw_rad: float) -> Node3D:
	var root := Node3D.new()
	root.name = unit_name
	root.position = pos
	root.rotation.y = yaw_rad
	_responding_root.add_child(root)

	var vis := _load_glb_instance(GLB_AMR_AMBULANCE)
	if vis:
		_set_vis_range(vis, 380.0)
		root.add_child(vis)
	else:
		_add_fallback_box(root, Vector3(0.0, 1.375, 0.0), Vector3(2.38, 2.75, 6.75), Color(0.95, 0.96, 0.97))

	_add_vehicle_collider(root, "AMR_Solid_Layer3", Vector3(0.0, 1.375, 0.0), Vector3(2.38, 2.75, 6.75))
	_attach_emergency_lights(root, "amr", Vector3(0.0, 2.78, -1.16), Vector3(0.0, 0.96, -3.42), true)
	return root


func _spawn_ppb_unit(unit_name: String, pos: Vector3, yaw_rad: float) -> Node3D:
	var root := Node3D.new()
	root.name = unit_name
	root.position = pos
	root.rotation.y = yaw_rad
	_responding_root.add_child(root)

	var vis := _load_glb_instance(GLB_PPB_INTERCEPTOR)
	if vis:
		_set_vis_range(vis, 340.0)
		root.add_child(vis)
	else:
		_add_fallback_box(root, Vector3(0.0, 0.91, 0.0), Vector3(1.98, 1.82, 5.05), Color(0.04, 0.08, 0.18))

	_add_vehicle_collider(root, "PPB_Solid_Layer3", Vector3(0.0, 0.91, 0.0), Vector3(1.98, 1.82, 5.05))
	_attach_emergency_lights(root, "ppb", Vector3(0.0, 1.96, -0.10), Vector3(0.0, 0.85, -2.58), true)
	return root


# =============================================================================
# 3. PER-FRAME ANIMATION (CODE-3 ARRIVALS, PPB OFFICER, TRAY & STROBES)
# =============================================================================

func _process(delta: float) -> void:
	var dt := clampf(delta, 0.0001, 0.05)
	_update_camera_culling(dt)
	step_arrivals(dt)
	_animate_ppb_officers(dt)
	step_tray_animation(dt)
	_update_emergency_flashers(dt)
	_update_beams(dt)


func step_arrivals(delta: float) -> void:
	## Steps Code-3 street arrivals: cruising at 14-18 m/s along `-road_dir`, smooth wreck-avoidance
	## lane weave, kinematic braking with 2.0 deg nose-dive pitch, spinning Wheel* nodes, and staging!
	if _arrivals.is_empty():
		return
	var dt := clampf(delta, 0.0001, 0.05)
	var wrecks: Array[Dictionary] = []
	var any_moving := false
	for rig in _arrivals:
		if not rig.arrived:
			any_moving = true
			break
	if any_moving:
		wrecks = _query_wreck_bounds()

	for rig in _arrivals:
		if not is_instance_valid(rig.root):
			continue
		if rig.arrived:
			# Smoothly finish settling braking suspension rebound to 0 deg after parking
			if absf(rig.pitch_rad) > 0.0003 or absf(rig.pitch_vel) > 0.0003:
				var acc := -72.0 * rig.pitch_rad - 16.5 * rig.pitch_vel
				rig.pitch_vel += acc * dt
				rig.pitch_rad += rig.pitch_vel * dt
				if absf(rig.pitch_rad) < 0.0004 and absf(rig.pitch_vel) < 0.001:
					rig.pitch_rad = 0.0
					rig.pitch_vel = 0.0
				_align_to_terrain_slope_with_pitch(rig.root, rig.target_xz.x, rig.target_xz.y, rig.target_yaw, rig.pitch_rad)
			continue

		var brake_dist := (rig.cruise_speed * rig.cruise_speed) / (2.0 * ARRIVAL_BRAKE_DECEL)
		var target_spd := rig.cruise_speed
		if rig.dist_left <= brake_dist:
			target_spd = minf(rig.cruise_speed, sqrt(maxf(0.0, 2.0 * ARRIVAL_BRAKE_DECEL * rig.dist_left)))

		var prev_spd := rig.cur_speed
		if target_spd > rig.cur_speed:
			rig.cur_speed = move_toward(rig.cur_speed, target_spd, 7.5 * dt)
		else:
			rig.cur_speed = move_toward(rig.cur_speed, target_spd, ARRIVAL_BRAKE_DECEL * 1.18 * dt)
		# Keep creeping smoothly through the final centimetre so it never stalls short of target
		if rig.dist_left > 0.04 and rig.cur_speed < 0.85:
			rig.cur_speed = minf(0.85, rig.dist_left / dt)

		var decel := maxf(0.0, (prev_spd - rig.cur_speed) / dt)
		var braking_zone := smoothstep(brake_dist + 3.0, brake_dist - 1.5, rig.dist_left)
		var brake_frac := clampf(maxf(decel / ARRIVAL_BRAKE_DECEL, braking_zone * 0.92), 0.0, 1.0) * smoothstep(0.0, 1.6, rig.cur_speed)
		var target_pitch := -deg_to_rad(ARRIVAL_NOSE_DIVE_DEG) * brake_frac
		var p_acc := 78.0 * (target_pitch - rig.pitch_rad) - 16.5 * rig.pitch_vel
		rig.pitch_vel += p_acc * dt
		rig.pitch_rad = clampf(rig.pitch_rad + rig.pitch_vel * dt, -deg_to_rad(ARRIVAL_NOSE_DIVE_DEG + 0.35), deg_to_rad(0.8))
		rig.peak_nose_dive_deg = maxf(rig.peak_nose_dive_deg, rad_to_deg(-rig.pitch_rad))

		var step_m := minf(rig.cur_speed * dt, rig.dist_left)
		rig.dist_left = maxf(0.0, rig.dist_left - step_m)

		var base_xz := rig.target_xz - rig.road_fwd * rig.dist_left
		var avoid_xz := Vector2.ZERO
		if not wrecks.is_empty() and rig.dist_left > 3.5:
			var detour_fade := smoothstep(3.5, 9.0, rig.dist_left)
			for wb: Dictionary in wrecks:
				var wp: Vector3 = wb.get("pos", Vector3.ZERO)
				var wr: float = float(wb.get("radius", 3.2))
				var clearance := wr + rig.half_wid + 1.15
				var rel := base_xz - Vector2(wp.x, wp.z)
				var along := rel.dot(rig.road_fwd)
				var lat := rel.dot(rig.road_right)
				if absf(along) < clearance + 5.5 and absf(lat) < clearance:
					var sgn := 1.0 if lat >= 0.0 else -1.0
					if absf(lat) < 0.25:
						sgn = 1.0 if rig.side_m >= 0.0 else -1.0
					var push := (clearance - absf(lat)) * smoothstep(clearance + 5.5, clearance * 0.45, absf(along)) * detour_fade
					avoid_xz += rig.road_right * (sgn * push)

		var next_xz := base_xz + avoid_xz
		var delta_xz := next_xz - rig.cur_xz
		var travel_yaw := rig.cur_yaw
		if delta_xz.length_squared() > 1e-6:
			var dir2 := delta_xz.normalized()
			travel_yaw = atan2(-dir2.x, -dir2.y)

		var yaw_blend_dist := 16.0 if absf(wrapf(rig.target_yaw - travel_yaw, -PI, PI)) > PI * 0.5 else 13.0
		var park_t := smoothstep(yaw_blend_dist, 0.0, rig.dist_left)
		rig.cur_yaw = lerp_angle(travel_yaw, rig.target_yaw, park_t)
		rig.cur_xz = next_xz

		# Spin cached Wheel* nodes proportionally to forward distance rolled
		var d_wheel := step_m / maxf(rig.wheel_radius, 0.2)
		rig.wheel_spin_rad += d_wheel
		for w in rig.wheel_nodes:
			if is_instance_valid(w):
				w.rotation.x = fposmod(w.rotation.x - d_wheel, TAU)

		rig.root.position = Vector3(rig.cur_xz.x, rig.root.position.y, rig.cur_xz.y)    # the wheels set the height
		_align_to_terrain_slope_with_pitch(rig.root, rig.cur_xz.x, rig.cur_xz.y, rig.cur_yaw, rig.pitch_rad)

		if rig.dist_left <= 0.04:
			_finish_unit_arrival(rig)


func _finish_unit_arrival(rig: ArrivalRig) -> void:
	rig.arrived = true
	rig.dist_left = 0.0
	rig.cur_speed = 0.0
	rig.cur_xz = rig.target_xz
	rig.cur_yaw = rig.target_yaw
	rig.root.position = Vector3(rig.target_xz.x, rig.root.position.y, rig.target_xz.y)
	_align_to_terrain_slope_with_pitch(rig.root, rig.target_xz.x, rig.target_xz.y, rig.target_yaw, rig.pitch_rad)
	rig.root.set_meta("arriving", false)
	# Switch from Code-3 Response ActionFlash to NFPA 1901 synced Whelen SignalAlert 75 blocking pattern!
	_set_unit_blocking_mode(rig.root, true, rig.sync_group)

	if rig.c4_state != null and is_instance_valid(rig.c4_state.root):
		_set_rig_tray(rig.c4_state, 1)
		if rig.call_type == "structure_fire" or rig.call_type == "commercial_fire":
			_boec_radio_ref = _find_sibling_with_method(_boec_radio_ref, "announce_fireground_warning")
			if _boec_radio_ref != null and is_instance_valid(_boec_radio_ref):
				var addr := world_data.find_nearest_street(rig.target_xz.x, rig.target_xz.y) if world_data != null else "FMA 09"
				_boec_radio_ref.call("announce_fireground_warning", "command_transfer", {
					"address": addr,
					"pos": Vector3(rig.target_xz.x, rig.root.position.y, rig.target_xz.y),
				})
	if rig.deploy_ppb_officer:
		_deploy_ppb_traffic_officer(rig, bool(rig.root.get_meta("second_alarm", false)))
	unit_arrived.emit(rig.root, rig.kind)


func _collect_wheel_nodes(node: Node, out: Array[Node3D]) -> void:
	for c in node.get_children():
		if c is Node3D and c.name.to_lower().begins_with("wheel"):
			out.append(c as Node3D)
		_collect_wheel_nodes(c, out)


# =============================================================================
# 3B. PPB TRAFFIC-CONTROL OFFICER (1 DRAW CALL, 0 LIGHTS, 85 M CULL, ANIMATED WAND)
# =============================================================================

func _deploy_ppb_traffic_officer(rig: ArrivalRig, is_second_alarm: bool) -> void:
	if not is_instance_valid(rig.root):
		return
	for existing in _ppb_officers:
		if existing.cruiser == rig.root and is_instance_valid(existing.root):
			return

	# In the headlights off the front corner that faces the live lane, in plain view of everyone coming up the road
	var xf := rig.root.global_transform if rig.root.is_inside_tree() else rig.root.transform
	var world_p := xf * Vector3(rig.officer_side_sign * PPB_OFFICER_SPOT.x, 0.0, PPB_OFFICER_SPOT.z)
	var off_xz := Vector2(world_p.x, world_p.z)

	# Ensure officer never stands inside an active MVC/building wreck bound
	for wb: Dictionary in _query_wreck_bounds():
		var wp: Vector3 = wb.get("pos", Vector3.ZERO)
		var wr: float = float(wb.get("radius", 3.2)) + 0.85
		var rel := off_xz - Vector2(wp.x, wp.z)
		if rel.length_squared() < wr * wr:
			var push_dir := rel.normalized() if rel.length_squared() > 1e-4 else -rig.road_fwd
			off_xz = Vector2(wp.x, wp.z) + push_dir * (wr + 0.35)

	var gy := _drive_y(off_xz.x, off_xz.y)
	# Face oncoming traffic (-road_fwd), slightly angled toward the active travel lane
	var face_dir := (-rig.road_fwd + rig.road_right * (rig.officer_side_sign * 0.32)).normalized()
	var off_yaw := atan2(-face_dir.x, -face_dir.y)

	var officer_root := Node3D.new()
	officer_root.name = "PPB_Traffic_Officer_%s" % rig.root.name
	officer_root.position = Vector3(off_xz.x, gy, off_xz.y)
	officer_root.rotation.y = off_yaw
	_responding_root.add_child(officer_root)

	var built := _build_ppb_officer_skeleton()
	var skel: Skeleton3D = built["skeleton"]
	var wand_tip: Node3D = built["wand_tip"]
	officer_root.add_child(skel)

	var off := PPBOfficerRig.new()
	off.root = officer_root
	off.cruiser = rig.root
	off.skel = skel
	off.wand_tip = wand_tip
	off.phase = float(_ppb_officers.size()) * 1.1
	off.base_yaw = off_yaw
	off.is_second_alarm = is_second_alarm
	_ppb_officers.append(off)
	active_ppb_officers.append(officer_root)
	_pose_ppb_officer(off)


func _ensure_ppb_officer_resources() -> void:
	if _ppb_officer_mat == null:
		_ppb_officer_shader = Shader.new()
		_ppb_officer_shader.code = PPB_OFFICER_SHADER_CODE
		_ppb_officer_mat = ShaderMaterial.new()
		_ppb_officer_mat.shader = _ppb_officer_shader
		_ppb_officer_mat.set_shader_parameter(&"wand_energy", PPB_WAND_ENERGY)

	if _ppb_officer_mesh != null:
		return
	_ppb_officer_mesh = _bake_ppb_officer()
	_ppb_officer_person = _ppb_officer_mesh != null
	if _ppb_officer_person:
		return

	# Plain stand-in for projects where the pedestrian model is not imported
	var bone_offsets := _ppb_officer_bone_rest_world()
	var ppb_navy := Color(0.045, 0.082, 0.165, 1.0)     # Authentic Portland Police Bureau dark navy uniform
	var ppb_pants := Color(0.035, 0.062, 0.125, 1.0)
	var vest_lime := Color(0.76, 0.94, 0.14, 0.96)      # ANSI Class 2 hi-vis lime-yellow traffic vest
	var vest_silver := Color(0.92, 0.96, 1.0, 0.85)     # Retroreflective silver traffic stripes
	var belt_black := Color(0.09, 0.10, 0.11, 1.0)
	var boot_black := Color(0.08, 0.085, 0.095, 1.0)
	var gold_badge := Color(0.92, 0.74, 0.18, 0.92)     # PPB gold shield & cap badge
	var skin := Color(0.84, 0.65, 0.50, 1.0)
	var hair := Color(0.18, 0.13, 0.09, 1.0)
	var wand_handle := Color(0.08, 0.09, 0.10, 1.0)
	# Alpha = 0.0 drives bright HDR emissive orange in PPB_OFFICER_SHADER_CODE (0 lights, 0 extra draw calls!)
	var wand_glow := Color(1.0, 0.36, 0.04, 0.0)

	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	# Pelvis & Duty Belt (radio, holster, pouches)
	_st_skinned_box(st, bone_offsets[PPBBone.PELVIS] + Vector3(0.0, 0.04, 0.0), Vector3(0.32, 0.16, 0.20), ppb_pants, PPBBone.PELVIS)
	_st_skinned_box(st, bone_offsets[PPBBone.PELVIS] + Vector3(0.0, 0.10, 0.0), Vector3(0.35, 0.055, 0.23), belt_black, PPBBone.PELVIS)
	_st_skinned_box(st, bone_offsets[PPBBone.PELVIS] + Vector3(-0.18, 0.09, 0.02), Vector3(0.06, 0.11, 0.09), belt_black, PPBBone.PELVIS)

	# Chest: Dark Navy Uniform Shirt + High-Vis ANSI Traffic Vest + Silver Reflective Stripes + Gold PPB Badge
	_st_skinned_box(st, bone_offsets[PPBBone.CHEST] + Vector3(0.0, 0.19, 0.0), Vector3(0.38, 0.42, 0.22), ppb_navy, PPBBone.CHEST)
	_st_skinned_box(st, bone_offsets[PPBBone.CHEST] + Vector3(0.0, 0.18, 0.0), Vector3(0.40, 0.38, 0.236), vest_lime, PPBBone.CHEST)
	_st_skinned_box(st, bone_offsets[PPBBone.CHEST] + Vector3(0.0, 0.10, 0.0), Vector3(0.412, 0.045, 0.246), vest_silver, PPBBone.CHEST)
	_st_skinned_box(st, bone_offsets[PPBBone.CHEST] + Vector3(0.0, 0.23, 0.0), Vector3(0.412, 0.045, 0.246), vest_silver, PPBBone.CHEST)
	_st_skinned_box(st, bone_offsets[PPBBone.CHEST] + Vector3(-0.11, 0.29, -0.125), Vector3(0.052, 0.062, 0.016), gold_badge, PPBBone.CHEST)

	# Neck, Head, Hair & PPB Peaked Police Cap w/ Visor + Gold Cap Shield
	_st_skinned_box(st, bone_offsets[PPBBone.HEAD] + Vector3(0.0, 0.02, 0.0), Vector3(0.10, 0.08, 0.10), skin, PPBBone.HEAD)
	_st_skinned_box(st, bone_offsets[PPBBone.HEAD] + Vector3(0.0, 0.14, 0.0), Vector3(0.18, 0.21, 0.20), skin, PPBBone.HEAD)
	_st_skinned_box(st, bone_offsets[PPBBone.HEAD] + Vector3(0.0, 0.18, 0.04), Vector3(0.19, 0.12, 0.16), hair, PPBBone.HEAD)
	_st_skinned_box(st, bone_offsets[PPBBone.HEAD] + Vector3(0.0, 0.255, 0.0), Vector3(0.21, 0.095, 0.22), ppb_navy, PPBBone.HEAD)
	_st_skinned_box(st, bone_offsets[PPBBone.HEAD] + Vector3(0.0, 0.225, -0.14), Vector3(0.18, 0.022, 0.10), boot_black, PPBBone.HEAD)
	_st_skinned_box(st, bone_offsets[PPBBone.HEAD] + Vector3(0.0, 0.265, -0.115), Vector3(0.040, 0.044, 0.015), gold_badge, PPBBone.HEAD)

	# Legs & Duty Boots
	for pair: Array in [[PPBBone.HIP_L, PPBBone.KNEE_L], [PPBBone.HIP_R, PPBBone.KNEE_R]]:
		var hb: int = int(pair[0])
		var kb: int = int(pair[1])
		_st_skinned_box(st, bone_offsets[hb] + Vector3(0.0, -0.22, 0.0), Vector3(0.135, 0.44, 0.145), ppb_pants, hb)
		_st_skinned_box(st, bone_offsets[kb] + Vector3(0.0, -0.19, 0.0), Vector3(0.115, 0.38, 0.125), ppb_pants, kb)
		_st_skinned_box(st, bone_offsets[kb] + Vector3(0.0, -0.40, -0.03), Vector3(0.11, 0.10, 0.23), boot_black, kb)

	# Arms: PPB Navy Long Sleeves + Dark Tactical Gloves
	for pair: Array in [[PPBBone.SHOULDER_L, PPBBone.ELBOW_L], [PPBBone.SHOULDER_R, PPBBone.ELBOW_R]]:
		var sb: int = int(pair[0])
		var eb: int = int(pair[1])
		_st_skinned_box(st, bone_offsets[sb] + Vector3(0.0, -0.13, 0.0), Vector3(0.105, 0.26, 0.105), ppb_navy, sb)
		_st_skinned_box(st, bone_offsets[eb] + Vector3(0.0, -0.11, 0.0), Vector3(0.090, 0.22, 0.090), ppb_navy, eb)
		_st_skinned_box(st, bone_offsets[eb] + Vector3(0.0, -0.245, -0.01), Vector3(0.082, 0.10, 0.090), boot_black, eb)

	# Emissive Orange Illuminated Traffic Control Wand in Right Hand (skinned to ElbowR — 0 extra draw calls!)
	_st_skinned_box(st, bone_offsets[PPBBone.ELBOW_R] + Vector3(0.0, -0.275, -0.035), Vector3(0.036, 0.13, 0.036), wand_handle, PPBBone.ELBOW_R)
	_st_skinned_box(st, bone_offsets[PPBBone.ELBOW_R] + Vector3(0.0, -0.485, -0.055), Vector3(0.044, 0.34, 0.044), wand_glow, PPBBone.ELBOW_R)

	st.generate_normals()
	_ppb_officer_mesh = st.commit()


## The same sculpted person as the AMR medics, in PPB navy: hi-vis vest, duty belt, peaked cap and the lit wand.
## Alpha below 1 is read by PPB_OFFICER_SHADER_CODE: 0 glows, in between is reflective.
func _bake_ppb_officer() -> ArrayMesh:
	var navy := Color(0.045, 0.082, 0.165, 1.0)
	var pants := Color(0.035, 0.062, 0.125, 1.0)
	var lime := Color(0.76, 0.94, 0.14, 0.96)
	var silver := Color(0.92, 0.96, 1.0, 0.85)
	var black := Color(0.055, 0.060, 0.068, 1.0)
	var gold := Color(0.92, 0.74, 0.18, 0.92)
	var bands: Array = [      # See PFRCrewmatesController._build_amr_articulated_skeleton()
		["Body", black, 0.010, [[1, 0.970, 1.018]]],
		["Body", lime, 0.008, [[1, 1.035, 1.440], [0, -0.178, 0.178]]],
		["Body", silver, 0.011, [[1, 1.085, 1.130], [0, -0.178, 0.178]]],
		["Body", silver, 0.011, [[1, 1.215, 1.260], [0, -0.178, 0.178]]],
		["Body", navy, 0.012, [[1, 1.300, 1.365], [0, -0.080, 0.080], [2, 0.0, 1.0]]],
		["Body", gold, 0.015, [[1, 1.305, 1.352], [0, -0.072, -0.036], [2, -1.0, 0.0]]],
	]
	for side: float in [-1.0, 1.0]:
		bands.append(["Body", silver, 0.011, [[1, 1.260, 1.445], [0, minf(side * 0.092, side * 0.130), maxf(side * 0.092, side * 0.130)]]])
	for limb: String in ["Arm_L", "Arm_R"]:
		bands.append([limb, gold, 0.004, [[1, -0.105, -0.060], [0, -0.060, -0.030] if limb == "Arm_L" else [0, 0.030, 0.060]]])
	var crown := CylinderMesh.new()
	crown.top_radius = 0.124
	crown.bottom_radius = 0.100
	crown.height = 0.062
	crown.radial_segments = 20
	crown.rings = 1
	var band := CylinderMesh.new()
	band.top_radius = 0.101
	band.bottom_radius = 0.101
	band.height = 0.034
	band.radial_segments = 20
	band.rings = 1
	var peak := CylinderMesh.new()
	peak.top_radius = 0.092
	peak.bottom_radius = 0.096
	peak.height = 0.008
	peak.radial_segments = 20
	peak.rings = 1
	var shield := BoxMesh.new()
	shield.size = Vector3(0.030, 0.040, 0.010)
	var pouch := BoxMesh.new()
	pouch.size = Vector3(0.050, 0.125, 0.085)
	var grip := CylinderMesh.new()
	grip.top_radius = 0.017
	grip.bottom_radius = 0.019
	grip.height = 0.14
	grip.radial_segments = 12
	grip.rings = 1
	var wand := CapsuleMesh.new()
	wand.radius = 0.022
	wand.height = 0.35
	wand.radial_segments = 12
	wand.rings = 3
	var oval := Basis.from_scale(Vector3(1.0, 1.0, 1.16))
	var extras: Array = [
		[band, Transform3D(oval, Vector3(0.0, 0.212, -0.014)), black, PPBBone.HEAD],
		[crown, Transform3D(Basis(Vector3.RIGHT, 0.05) * oval, Vector3(0.0, 0.258, -0.016)), navy, PPBBone.HEAD],
		[peak, Transform3D(Basis(Vector3.RIGHT, -0.26) * Basis.from_scale(Vector3(0.94, 1.0, 0.86)), Vector3(0.0, 0.192, -0.098)), black, PPBBone.HEAD],
		[shield, Transform3D(Basis(Vector3.RIGHT, 0.20), Vector3(0.0, 0.246, -0.136)), gold, PPBBone.HEAD],
		[pouch, Transform3D(Basis.IDENTITY, Vector3(0.190, 0.060, 0.015)), black, PPBBone.PELVIS],
		[pouch, Transform3D(Basis.from_scale(Vector3(0.9, 0.75, 0.8)), Vector3(-0.186, 0.080, -0.010)), black, PPBBone.PELVIS],
		[grip, Transform3D(Basis(Vector3.RIGHT, 0.10), Vector3(0.0, -0.300, -0.040)), black, PPBBone.ELBOW_R],
		[wand, Transform3D(Basis(Vector3.RIGHT, 0.10), Vector3(0.0, -0.530, -0.063)), Color(1.0, 0.36, 0.04, 0.0), PPBBone.ELBOW_R],
	]
	return PFRCrewmatesController.bake_person({
		"Jacket": navy, "Trim": black, "Pants": pants, "Hair": Color(0.10, 0.07, 0.05), "Skin": Color(0.62, 0.38, 0.26), "Eye": Color(0.02, 0.02, 0.02),
		"Shoes": black, "Sole": black, "Glove": black}, bands, extras)


func _ppb_officer_bone_defs() -> Array:
	return [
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


func _ppb_officer_bone_rest_world() -> Array[Vector3]:
	var defs := _ppb_officer_bone_defs()
	var out: Array[Vector3] = []
	for i in range(defs.size()):
		var bd: Array = defs[i]
		var p_idx: int = int(bd[1])
		var off: Vector3 = bd[2] as Vector3
		out.append((out[p_idx] + off) if p_idx >= 0 else off)
	return out


func _build_ppb_officer_skeleton() -> Dictionary:
	_ensure_ppb_officer_resources()
	var skel := Skeleton3D.new()
	skel.name = "PPB_Officer_Skeleton"
	var defs: Array = PFRCrewmatesController.PERSON_BONES if _ppb_officer_person else _ppb_officer_bone_defs()
	for i in range(defs.size()):
		var bd: Array = defs[i]
		skel.add_bone(str(bd[0]))
		var p_idx: int = int(bd[1])
		if p_idx >= 0:
			skel.set_bone_parent(i, p_idx)
		skel.set_bone_rest(i, Transform3D(Basis.IDENTITY, bd[2] as Vector3))
	skel.reset_bone_poses()

	var mi := MeshInstance3D.new()
	mi.name = "PPB_Officer_Mesh"
	mi.mesh = _ppb_officer_mesh
	mi.material_override = _ppb_officer_mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = PPB_OFFICER_VIS_END
	mi.visibility_range_end_margin = 8.0
	skel.add_child(mi)
	mi.skeleton = NodePath("..")
	mi.skin = skel.create_skin_from_rest_transforms()

	# Zero-draw-call BoneAttachment3D + WandTip marker tracking the glowing orange tip of the wand!
	var attach := BoneAttachment3D.new()
	attach.name = "WandBoneAttach"
	attach.bone_name = "ElbowR"
	skel.add_child(attach)
	var wand_tip := Node3D.new()
	wand_tip.name = "WandTip"
	wand_tip.position = Vector3(0.0, -0.70, -0.08)
	wand_tip.set_meta("emissive_color", Color(1.0, 0.36, 0.04))
	wand_tip.set_meta("emissive_energy", PPB_WAND_ENERGY)
	attach.add_child(wand_tip)

	return {"skeleton": skel, "wand_tip": wand_tip}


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


func _animate_ppb_officers(delta: float) -> void:
	if _ppb_officers.is_empty():
		return
	for off in _ppb_officers:
		if not is_instance_valid(off.skel):
			continue
		off.phase += delta
		_pose_ppb_officer(off)


## Traffic control in two beats: the wand arm sweeps the lane through twice, then the free palm goes up and holds them.
## Hips, shoulders, elbows and head each run a little behind the joint that drives them, and the boots never leave the road.
func _pose_ppb_officer(off: PPBOfficerRig) -> void:
	var skel := off.skel
	var t := off.phase
	var u := fposmod(t / PPB_OFFICER_CYCLE_S, 1.0)
	var hold := _officer_hold(u)
	var hold_late := _officer_hold(u - 0.035)
	var sweep := _officer_sweep(u)                 # 0 wand out over the lane .. 1 drawn across the chest
	var sweep_late := _officer_sweep(u - 0.030)
	var breathe := sin(t * 1.7)

	# Weight rolls onto the left boot as the wand comes across, and settles square for the stop
	var lean := lerpf(sweep_late * 2.0 - 1.0, 0.25, hold)
	var pelvis_at := Vector3(-0.040 * lean, 0.889 - 0.010 * absf(lean) - 0.006 * sweep + breathe * 0.002, 0.0)
	var q_pelvis := Quaternion.from_euler(Vector3(-0.02, 0.09 * lean * (1.0 - hold), -0.035 * lean))
	skel.set_bone_pose_position(PPBBone.PELVIS, pelvis_at)
	skel.set_bone_pose_rotation(PPBBone.PELVIS, q_pelvis)
	var twist := lerpf(lerpf(-0.24, 0.26, sweep), -0.10, hold)
	skel.set_bone_pose_rotation(PPBBone.CHEST, Quaternion.from_euler(
			Vector3(-0.045 - 0.05 * sweep * (1.0 - hold) + breathe * 0.008, twist, 0.030 * lean + 0.02 * hold)))

	# Eyes work the road: a look one way, a pause, a look the other. The stop goes straight at the driver being held.
	var scan_raw := sin(t * 0.95 + 0.6)
	var scan := scan_raw / sqrt(scan_raw * scan_raw + 0.12)
	var look := lerpf(scan * 0.55, 0.06 * scan, hold_late * 0.8)
	skel.set_bone_pose_rotation(PPBBone.HEAD, Quaternion.from_euler(
			Vector3(-0.03 + 0.05 * hold_late + sin(t * 2.3) * 0.012, look - twist * 0.75, -look * 0.10)))

	_plant_officer_boot(skel, PPBBone.HIP_L, PPBBone.KNEE_L, pelvis_at, q_pelvis, Vector3(-0.175, 0.0, -0.055))
	_plant_officer_boot(skel, PPBBone.HIP_R, PPBBone.KNEE_R, pelvis_at, q_pelvis, Vector3(0.175, 0.0, 0.065))

	# Wand arm: out over the lane at shoulder height, drawn through to the far hip, then upright beside the head
	var q_out := Quaternion.from_euler(Vector3(0.42, 0.0, 1.30))
	var q_in := Quaternion.from_euler(Vector3(1.18, 0.38, -0.16))
	var q_up := Quaternion.from_euler(Vector3(1.05, -0.25, 0.62))
	var sh_r := q_out.slerp(q_in, sweep).slerp(q_up, hold)
	var el_r := lerpf(lerpf(0.22, 1.12, sweep_late), 1.62 + 0.05 * sin(t * 3.1), hold_late)
	skel.set_bone_pose_rotation(PPBBone.SHOULDER_R, sh_r)
	skel.set_bone_pose_rotation(PPBBone.ELBOW_R, Quaternion.from_euler(Vector3(el_r, 0.0, 0.10 * sweep_late * (1.0 - hold))))

	# Free arm: rides easy at the belt, echoes the wave, then drives out flat-palmed at the traffic
	var q_rest := Quaternion.from_euler(Vector3(0.10 + 0.16 * sweep_late, 0.0, -0.24))
	var q_stop := Quaternion.from_euler(Vector3(1.48 + breathe * 0.015, 0.0, -0.20))
	skel.set_bone_pose_rotation(PPBBone.SHOULDER_L, q_rest.slerp(q_stop, hold))
	# The elbow folds on the way up and snaps straight at the end, like a real "stop"
	var el_l := lerpf(0.62 + 0.18 * sweep_late, 0.10, hold_late) + 0.75 * sin(PI * hold) * (1.0 - hold_late * 0.5)
	skel.set_bone_pose_rotation(PPBBone.ELBOW_L, Quaternion.from_euler(Vector3(el_l, 0.0, 0.0)))
	# Keep BoneAttachment3D / WandTip synced immediately (also works cleanly in headless steps!)
	if is_instance_valid(off.wand_tip) and off.wand_tip.get_parent() is BoneAttachment3D:
		var att := off.wand_tip.get_parent() as BoneAttachment3D
		att.transform = skel.get_bone_global_pose(PPBBone.ELBOW_R)


## 0 while traffic is waved through, 1 while it is held.
static func _officer_hold(u: float) -> float:
	u = fposmod(u, 1.0)
	return smoothstep(PPB_OFFICER_SWEEP_PART - 0.02, PPB_OFFICER_SWEEP_PART + 0.10, u) * (1.0 - smoothstep(0.90, 1.0, u))


## Two sweeps: a brisk pull across the chest and a slower reach back out.
static func _officer_sweep(u: float) -> float:
	u = fposmod(u, 1.0)
	if u >= PPB_OFFICER_SWEEP_PART:
		return 0.0
	var beat := fposmod(u / PPB_OFFICER_SWEEP_PART * 2.0, 1.0)
	return smoothstep(0.0, 0.44, beat) * (1.0 - smoothstep(0.50, 1.0, beat))


## Two-bone leg solve, so hips can sway over boots that stay where they are. `sole` is in the officer's own space.
static func _plant_officer_boot(skel: Skeleton3D, hip: int, knee: int, pelvis_at: Vector3, q_pelvis: Quaternion, sole: Vector3) -> void:
	var thigh := skel.get_bone_rest(knee).origin.length()
	var shin := PFRCrewmatesController.PERSON_SHIN if skel.get_bone_count() > PPBBone.size() else thigh + 0.01      # knee to sole
	var to_sole := q_pelvis.inverse() * (sole - pelvis_at) - skel.get_bone_rest(hip).origin
	var reach := clampf(to_sole.length(), 0.3, (thigh + shin) * 0.9995)
	var bend := PI - acos(clampf((thigh * thigh + shin * shin - reach * reach) / (2.0 * thigh * shin), -1.0, 1.0))
	var lead := asin(clampf(shin * sin(bend) / reach, -1.0, 1.0))
	skel.set_bone_pose_rotation(hip, Quaternion(Vector3.DOWN, to_sole.normalized()) * Quaternion(Vector3.RIGHT, lead))
	skel.set_bone_pose_rotation(knee, Quaternion(Vector3.RIGHT, -bend))



func _update_camera_culling(delta: float) -> void:
	## Amortized distance culling (~6.5 Hz, zero allocations) so distant Chief C4 / fleet strobes,
	## canopy floodlights, and slide-out Battalion 4 Command Tray details cost zero GPU work when far away.
	_cull_accum += delta
	if _cull_accum < CULL_UPDATE_INTERVAL:
		return
	_cull_accum = 0.0
	_cam_xz = Vector2.INF
	if is_inside_tree() and get_viewport() != null:
		var cam := get_viewport().get_camera_3d()
		if cam != null:
			var cp := cam.global_position
			_cam_xz = Vector2(cp.x, cp.z)

	var has_cam := _cam_xz.is_finite()
	var strobe_r2 := STROBE_CULL_DIST * STROBE_CULL_DIST
	for fl in _flashers:
		if not is_instance_valid(fl.root):
			continue
		var far := false
		if has_cam:
			var rp := fl.root.global_position if fl.root.is_inside_tree() else fl.root.position
			far = Vector2(rp.x, rp.z).distance_squared_to(_cam_xz) > strobe_r2
		if far != fl.culled:
			fl.culled = far
			if is_instance_valid(fl.light_a):
				fl.light_a.visible = not far
			if is_instance_valid(fl.light_b):
				fl.light_b.visible = not far

	var tray_r2 := (C4_TRAY_VIS_END + 10.0) * (C4_TRAY_VIS_END + 10.0)
	var work_r2 := 72.0 * 72.0
	for st in _all_command_rigs():
		if st == null or not is_instance_valid(st.root):
			continue
		var d2 := 0.0
		if has_cam:
			var rp := st.root.global_position if st.root.is_inside_tree() else st.root.position
			d2 = Vector2(rp.x, rp.z).distance_squared_to(_cam_xz)
		if is_instance_valid(st.tray_node):
			var want_tray := (not has_cam) or (d2 <= tray_r2)
			if st.tray_node.visible != want_tray:
				st.tray_node.visible = want_tray
		if is_instance_valid(st.work_light):
			var want_work := st.tray_frac > 0.01 and ((not has_cam) or (d2 <= work_r2))
			if st.work_light.visible != want_work:
				st.work_light.visible = want_work

	var flood_r2 := FLOOD_CULL_DIST * FLOOD_CULL_DIST
	for bm in _beams:
		if not is_instance_valid(bm.root):
			continue
		var d2 := 0.0
		if has_cam:
			var rp := bm.root.global_position if bm.root.is_inside_tree() else bm.root.position
			d2 = Vector2(rp.x, rp.z).distance_squared_to(_cam_xz)
		var mesh_far := has_cam and d2 > (bm.vis_end + 15.0) * (bm.vis_end + 15.0)
		bm.culled = mesh_far
		if is_instance_valid(bm.mesh_node):
			var want_bm := (bm.level > 0.01) and (not mesh_far)
			if bm.mesh_node.visible != want_bm:
				bm.mesh_node.visible = want_bm
		if is_instance_valid(bm.scene_flood):
			var want_fl := (bm.level > 0.04) and ((not has_cam) or (d2 <= flood_r2))
			if bm.scene_flood.visible != want_fl:
				bm.scene_flood.visible = want_fl
		if is_instance_valid(bm.fill):
			var want_fill := (not has_cam) or (d2 <= flood_r2)
			if bm.fill.visible != want_fill:
				bm.fill.visible = want_fill


func step_tray_animation(delta: float) -> void:
	for st in _all_command_rigs():
		var goal := 1.0 if st.tray_open else 0.0
		if not is_equal_approx(st.tray_frac, goal):
			st.tray_frac = move_toward(st.tray_frac, goal, (TRAY_SLIDE_SPEED / TRAY_SLIDE_M) * delta)
		var smooth_f := st.tray_frac * st.tray_frac * (3.0 - 2.0 * st.tray_frac)
		if is_instance_valid(st.tray_node):
			st.tray_node.position = TRAY_STOWED_POS + Vector3(0.0, 0.0, TRAY_SLIDE_M * smooth_f)
		if is_instance_valid(st.work_light):
			st.work_light.light_energy = 2.4 * smooth_f
			if not _cam_xz.is_finite():
				st.work_light.visible = st.tray_frac > 0.01
		if st == _station_c4:
			c4_tray_frac = st.tray_frac


func _set_unit_blocking_mode(unit_root: Node3D, blocking: bool, sync_group: int) -> void:
	for fl in _flashers:
		if fl.root == unit_root:
			fl.is_blocking = blocking
			fl.sync_group = sync_group & 1
			if is_instance_valid(fl.light_b):
				fl.light_b.light_color = fl.col_b_blocking if blocking else fl.col_b_response
			break


func _update_emergency_flashers(delta: float) -> void:
	_flash_t += delta
	# Master synchronized Whelen SignalAlert 75 (75 FPM = 1.25 Hz) NFPA 1901 blocking pattern:
	# Group 0 and Group 1 alternate in crisp triple-pulse lockstep across C4, Truck 19, Engine 19, AMR & PPB!
	var blk_base := fposmod(_flash_t * WHELEN_BLOCKING_HZ, 1.0)
	for fl in _flashers:
		if fl.culled:
			continue
		if not is_instance_valid(fl.light_a) or not is_instance_valid(fl.light_b):
			continue
		if not fl.active:
			fl.light_a.light_energy = 0.0
			fl.light_b.light_energy = 0.0
			continue
		if is_mayday_command_active and fl.unit_type == "c4":
			var mcyc := fposmod(_flash_t * 4.2 + fl.phase_off, 1.0)
			var ma_on := (mcyc < 0.18) or (mcyc > 0.26 and mcyc < 0.44)
			var mb_on := (mcyc > 0.50 and mcyc < 0.68) or (mcyc > 0.74 and mcyc < 0.90)
			fl.light_a.light_energy = 9.5 if ma_on else 0.85
			fl.light_b.light_energy = 7.5 if mb_on else 0.65
		elif fl.is_blocking:
			var bcyc := fposmod(blk_base + (0.5 if fl.sync_group == 1 else 0.0), 1.0)
			var ba_on := (bcyc < 0.10) or (bcyc > 0.15 and bcyc < 0.25) or (bcyc > 0.30 and bcyc < 0.44)
			var bb_on := (bcyc > 0.50 and bcyc < 0.60) or (bcyc > 0.65 and bcyc < 0.75) or (bcyc > 0.80 and bcyc < 0.94)
			fl.light_a.light_energy = 6.2 if ba_on else 0.12
			fl.light_b.light_energy = 5.6 if bb_on else 0.12
		else:
			# Code-3 en-route Whelen ActionFlash rapid alternating Red / Clear-White (or Red / Blue on PPB)
			var cyc := fposmod(_flash_t * WHELEN_RESPONSE_HZ + fl.phase_off, 1.0)
			var a_on := (cyc < 0.14) or (cyc > 0.22 and cyc < 0.36)
			var b_on := (cyc > 0.50 and cyc < 0.64) or (cyc > 0.72 and cyc < 0.86)
			fl.light_a.light_energy = 5.8 if a_on else 0.15
			fl.light_b.light_energy = 5.8 if b_on else 0.15
	if is_mayday_command_active:
		_apply_mayday_command_beacons()


## Darkness and rain as (beam output, wetness). Clear daylight is (0, 0).
func _ambient_beam_drive() -> Vector2:
	var wx := weather_ctrl
	if wx == null and is_instance_valid(engine9):
		wx = engine9.weather_ctrl
	if not is_instance_valid(wx):
		return Vector2.ZERO
	var night := smoothstep(0.10, 0.62, wx.night_factor)
	var rain := clampf(wx.rain_intensity, 0.0, 1.0)
	return Vector2(clampf(night * (1.0 + 0.40 * rain) + (1.0 - night) * rain * 0.45, 0.0, 1.4), rain)


func _update_beams(delta: float) -> void:
	if _beams.is_empty():
		return
	var drive := _ambient_beam_drive()
	for bm in _beams:
		if not is_instance_valid(bm.mesh_node):
			continue
		var goal := drive.x * (1.0 if bm.flasher.active else BEAM_STANDBY)
		bm.level = goal if bm.sent_level < 0.0 else move_toward(bm.level, goal, BEAM_RAMP_PER_S * delta)
		if absf(bm.level - bm.sent_level) < 0.002 and absf(drive.y - bm.sent_wet) < 0.01:
			continue
		bm.sent_level = bm.level
		bm.sent_wet = drive.y
		bm.mesh_node.visible = (bm.level > 0.01) and (not bm.culled)
		bm.mat.set_shader_parameter("output_level", bm.level)
		bm.mat.set_shader_parameter("wetness", drive.y)
		if is_instance_valid(bm.fill):
			bm.fill.light_energy = 2.6 * (1.0 + 0.40 * bm.level)
		if is_instance_valid(bm.scene_flood):
			var flood_on := (bm.level > 0.04) and (not bm.culled)
			bm.scene_flood.visible = flood_on
			bm.scene_flood.light_energy = 3.2 * bm.level if flood_on else 0.0


# =============================================================================
# 4. HELPERS (GLB LOADING, COLLIDERS, LIGHTS, TERRAIN SNAPPING, AUDIO)
# =============================================================================

func _attach_emergency_lights(root: Node3D, kind: String, bar_pos: Vector3, head_pos: Vector3, active: bool) -> void:
	var fl := FlasherRig.new()
	fl.unit_type = kind
	fl.root = root
	fl.phase_off = float(_flashers.size()) * 0.31
	fl.active = active

	var col_a := Color(1.0, 0.08, 0.06)
	var col_b := Color(0.12, 0.42, 1.0) if kind == "ppb" else Color(1.0, 0.96, 0.90)
	var col_b_blk := Color(0.12, 0.42, 1.0) if kind == "ppb" else Color(1.0, 0.54, 0.04)
	fl.col_a_response = col_a
	fl.col_b_response = col_b
	fl.col_b_blocking = col_b_blk

	var la := OmniLight3D.new()
	la.name = "EmergencyFlash_A"
	la.position = bar_pos + Vector3(-0.42, 0.0, 0.0)
	la.light_color = col_a
	la.light_energy = 5.0 if active else 0.0
	la.omni_range = 14.0
	la.omni_attenuation = 1.4
	la.shadow_enabled = false
	la.distance_fade_enabled = true
	la.distance_fade_begin = 120.0
	la.distance_fade_length = 20.0
	root.add_child(la)

	var lb := OmniLight3D.new()
	lb.name = "EmergencyFlash_B"
	lb.position = bar_pos + Vector3(0.42, 0.0, 0.0)
	lb.light_color = col_b
	lb.light_energy = 0.0
	lb.omni_range = 14.0
	lb.omni_attenuation = 1.4
	lb.shadow_enabled = false
	lb.distance_fade_enabled = true
	lb.distance_fade_begin = 120.0
	lb.distance_fade_length = 20.0
	root.add_child(lb)

	# Forward working headlights fill (only on active scene units so Station 9 stays crisp!)
	var hl: OmniLight3D = null
	var sf: OmniLight3D = null
	if active:
		hl = OmniLight3D.new()
		hl.name = "HeadlightFill"
		hl.position = head_pos + Vector3(0.0, 0.0, -1.6)
		hl.light_color = Color(1.0, 0.96, 0.88)
		hl.light_energy = 2.6
		hl.omni_range = 11.0
		hl.shadow_enabled = false
		hl.distance_fade_enabled = true
		hl.distance_fade_begin = 110.0
		hl.distance_fade_length = 20.0
		root.add_child(hl)

		# Dusk/night LED scene floodlight (0 GPU cost in clear daylight — visible = false until dusk/night!)
		if kind == "c4" or kind == "truck" or kind == "amr":
			sf = OmniLight3D.new()
			sf.name = "SceneFloodLight"
			if kind == "c4":
				sf.position = Vector3(0.0, 2.05, 3.40)     # Illuminates Battalion 4 Command Whiteboard & rear apron
			elif kind == "truck":
				sf.position = Vector3(0.0, 2.85, 0.60)     # Aerial scene LED floodlights
			else:
				sf.position = Vector3(0.0, 2.50, 3.55)     # AMR rear patient loading floodlights
			sf.light_color = Color(0.95, 0.97, 1.0)
			sf.light_energy = 0.0
			sf.omni_range = 15.0
			sf.omni_attenuation = 1.35
			sf.shadow_enabled = false
			sf.distance_fade_enabled = true
			sf.distance_fade_begin = 95.0
			sf.distance_fade_length = 20.0
			sf.visible = false
			root.add_child(sf)

	fl.light_a = la
	fl.light_b = lb
	_flashers.append(fl)
	_attach_beams(root, kind, fl, hl, sf)


func _attach_beams(root: Node3D, kind: String, fl: FlasherRig, fill: OmniLight3D, scene_flood: OmniLight3D = null) -> void:
	if not BEAM_LAYOUT.has(kind):
		return
	if _beam_shader == null:
		_beam_shader = Shader.new()
		_beam_shader.code = BEAM_SHADER_CODE
	if not _beam_meshes.has(kind):
		_beam_meshes[kind] = _build_beam_mesh(BEAM_LAYOUT[kind])
	var vis_end: float = BEAM_LAYOUT[kind]["vis_end"]

	var bm := BeamRig.new()
	bm.flasher = fl
	bm.root = root
	bm.fill = fill
	bm.scene_flood = scene_flood
	bm.vis_end = vis_end
	bm.mat = ShaderMaterial.new()
	bm.mat.shader = _beam_shader
	bm.mat.set_shader_parameter("output_level", 0.0)
	bm.mat.set_shader_parameter("fade_start_m", vis_end * 0.60)
	bm.mat.set_shader_parameter("fade_end_m", vis_end * 0.95)

	var mi := MeshInstance3D.new()
	mi.name = "Headlight_Beams_And_Halos"
	mi.mesh = _beam_meshes[kind]
	mi.material_override = bm.mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	mi.extra_cull_margin = 0.8          # Halo quads are expanded in the vertex shader
	mi.visibility_range_end = vis_end   # Same range as the vehicle itself on the C4
	mi.visible = false
	root.add_child(mi)
	bm.mesh_node = mi
	_beams.append(bm)


func _build_beam_mesh(layout: Dictionary) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var head: Vector3 = layout["head"]
	var tint: Color = layout["tint"]
	for sx: float in [-1.0, 1.0]:
		var pos := Vector3(head.x * sx, head.y, head.z)
		_st_beam(st, pos, sx, float(layout["length"]), tint)
		_st_halo(st, pos + Vector3(0.0, 0.0, -0.02), Vector3.FORWARD, 0.50, tint)
		for h: Array in layout["halos"]:
			var hp: Vector3 = h[0]
			var hn: Vector3 = h[1]
			_st_halo(st, Vector3(hp.x * sx, hp.y, hp.z), Vector3(hn.x * sx, hn.y, hn.z), float(h[2]), SCENE_LED)
	return st.commit()


## Open cone from the lens (t = 0) to its throw (t = 1), dipped and toed out like a real low beam.
func _st_beam(st: SurfaceTool, pos: Vector3, sx: float, length: float, tint: Color) -> void:
	var xf := Transform3D(Basis.from_euler(Vector3(deg_to_rad(-BEAM_TILT_DEG), deg_to_rad(-BEAM_TOE_OUT_DEG * sx), 0.0)), pos)
	var r0 := 0.07
	var r1 := length * 0.17
	var slope := (r1 - r0) / length
	for ring in range(BEAM_RINGS - 1):
		for seg in range(BEAM_SEGS):
			var corner: Array[Array] = []
			for c: Vector2i in [Vector2i(0, 0), Vector2i(0, 1), Vector2i(1, 1), Vector2i(1, 0)]:
				var t := pow(float(ring + c.x) / float(BEAM_RINGS - 1), 1.6)     # Rings crowd the bright lens end
				var a := TAU * float(seg + c.y) / float(BEAM_SEGS)
				var radial := Vector3(cos(a), sin(a), 0.0)
				corner.append([xf * (radial * lerpf(r0, r1, t) + Vector3(0.0, 0.0, -length * t)),
					(xf.basis * (radial + Vector3(0.0, 0.0, slope))).normalized(), t])
			for k: int in [0, 1, 2, 0, 2, 3]:
				st.set_color(tint)
				st.set_normal(corner[k][1])
				st.set_uv(Vector2(0.0, corner[k][2]))
				st.set_uv2(Vector2.ZERO)
				st.add_vertex(corner[k][0])


## Four coincident points that the shader opens into a camera-facing quad.
func _st_halo(st: SurfaceTool, pos: Vector3, facing: Vector3, radius: float, tint: Color) -> void:
	for uv: Vector2 in [Vector2(0, 0), Vector2(1, 1), Vector2(1, 0), Vector2(0, 0), Vector2(0, 1), Vector2(1, 1)]:
		st.set_color(tint)
		st.set_normal(facing)
		st.set_uv(uv)
		st.set_uv2(Vector2(1.0, radius))
		st.add_vertex(pos)


func _add_vehicle_collider(parent: Node3D, body_name: String, center: Vector3, size: Vector3) -> StaticBody3D:
	# AnimatableBody3D inherits StaticBody3D and moves cleanly in Jolt Physics during Code-3 arrivals!
	var sb := AnimatableBody3D.new()
	sb.name = body_name
	sb.sync_to_physics = false
	sb.collision_layer = LAYER_VEHICLE
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = size
	cs.shape = bx
	cs.position = center
	sb.add_child(cs)
	parent.add_child(sb)
	return sb


func _add_fallback_box(parent: Node3D, center: Vector3, size: Vector3, col: Color) -> void:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = size
	var mat := StandardMaterial3D.new()
	mat.albedo_color = col
	mat.roughness = 0.35
	mi.mesh = bm
	mi.material_override = mat
	mi.position = center
	parent.add_child(mi)


func _sample_ground_y(gx: float, gz: float) -> float:
	if world_data:
		return world_data.sample_height(gx, gz)
	return _z0 + 0.08


func _drive_y(gx: float, gz: float) -> float:
	## Asphalt under a tyre or a boot: the road meshes ride above the bare DEM.
	return world_data.sample_drive_height(gx, gz) if world_data else _z0 + 0.08


func _align_to_terrain_slope(node: Node3D, gx: float, gz: float, yaw_rad: float) -> void:
	_align_to_terrain_slope_with_pitch(node, gx, gz, yaw_rad, 0.0)


func _align_to_terrain_slope_with_pitch(node: Node3D, gx: float, gz: float, yaw_rad: float, pitch_rad: float) -> void:
	## Sets height, pitch and roll from the plane through the four tyre contact patches. pitch_rad is suspension travel
	## on top of the road's own slope.
	var fwd_flat := Vector3(-sin(yaw_rad), 0.0, -cos(yaw_rad))
	var right_flat := Vector3(-fwd_flat.z, 0.0, fwd_flat.x)
	var wheels := _wheel_layout(node)
	var front := Vector3(gx, 0.0, gz) - fwd_flat * wheels.y
	var rear := Vector3(gx, 0.0, gz) - fwd_flat * wheels.z
	var side := right_flat * wheels.x
	var fl := _drive_y(front.x - side.x, front.z - side.z)
	var fr := _drive_y(front.x + side.x, front.z + side.z)
	var rl := _drive_y(rear.x - side.x, rear.z - side.z)
	var rr := _drive_y(rear.x + side.x, rear.z + side.z)

	var axle_base := wheels.z - wheels.y
	var climb := clampf((fl + fr - rl - rr) * 0.5 / axle_base, -0.40, 0.40)              # rise per metre, nose up
	var cant := clampf((fr + rr - fl - rl) * 0.5 / (wheels.x * 2.0), -0.25, 0.25)        # rise per metre, right side up
	# The axles are not centred on the model's origin: carry the mean height along the slope to it
	node.position.y = (fl + fr + rl + rr) * 0.25 + climb * (wheels.y + wheels.z) * 0.5 + TYRE_LIFT_M
	var fwd := (fwd_flat + Vector3.UP * climb).normalized()
	var up := (right_flat + Vector3.UP * cant).cross(fwd).normalized()
	var base_b := Basis(fwd.cross(up), up, -fwd).orthonormalized()
	node.basis = base_b * Basis(Vector3.RIGHT, pitch_rad) if absf(pitch_rad) > 1e-5 else base_b


func _wheel_layout(node: Node3D) -> Vector3:
	return WHEEL_LAYOUT.get(str(node.get_meta("unit_kind", "")), WHEEL_LAYOUT_DEFAULT)


func _load_glb_instance(path: String) -> Node3D:
	if ResourceLoader.exists(path):
		var ps := load(path) as PackedScene
		if ps:
			return ps.instantiate() as Node3D
	if FileAccess.file_exists(path):
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(path, st) == OK:
			return doc.generate_scene(st) as Node3D
	return null


func _disable_shadows(node: Node) -> void:
	if node is GeometryInstance3D:
		(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in node.get_children():
		_disable_shadows(c)


func _set_vis_range(node: Node, vis_end: float) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.visibility_range_end = vis_end
		gi.visibility_range_end_margin = vis_end * 0.1
	for c in node.get_children():
		_set_vis_range(c, vis_end)


func _setup_audio() -> void:
	_sfx_player = AudioStreamPlayer.new()
	_sfx_player.name = "ChiefC4_Tray_SFX"
	add_child(_sfx_player)

	var rng := RandomNumberGenerator.new()
	rng.seed = 40409

	# 1. Metallic Extendobed steel-rail roller slide + final locking detent clack (820ms)
	var n_sl := int(SR_SFX * 0.82)
	var s_sl := PackedFloat32Array(); s_sl.resize(n_sl)
	var lp := 0.0; var hp := 0.0
	for i in range(n_sl):
		var t := float(i) / float(SR_SFX)
		var env := minf(1.0, t / 0.05) * minf(1.0, (0.78 - t) / 0.12)
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.32
		hp += (lp - hp) * 0.10
		var bearings := (lp - hp) * (0.75 + 0.25 * sin(TAU * 38.0 * t)) * maxf(0.0, env)
		var rail_hum := sin(TAU * 165.0 * t) * 0.18 * maxf(0.0, env)
		var clack := 0.0
		if t >= 0.72:
			var dt := t - 0.72
			clack = (sin(TAU * 920.0 * dt) * 0.55 + sin(TAU * 2150.0 * dt) * 0.30) * exp(-dt * 42.0)
		s_sl[i] = clampf((bearings * 0.80 + rail_hum + clack * 0.85) * 0.65, -1.0, 1.0)
	_wav_tray_slide = _make_wav(s_sl)

	# 2. Fresh 3M Scott 4500 PSI Cylinder Swap: cam latch snap + quick valve pressure check hiss (440ms)
	var n_sw := int(SR_SFX * 0.44)
	var s_sw := PackedFloat32Array(); s_sw.resize(n_sw)
	var prev_n := 0.0
	for i in range(n_sw):
		var t := float(i) / float(SR_SFX)
		var clack := (sin(TAU * 1480.0 * t) * 0.5 + sin(TAU * 3100.0 * t) * 0.3) * exp(-t * 68.0)
		var n := rng.randf_range(-1.0, 1.0)
		var hiss := (n - prev_n * 0.82) * smoothstep(0.10, 0.14, t) * exp(-maxf(0.0, t - 0.14) * 11.0) * 0.52
		prev_n = n
		s_sw[i] = clampf(clack * 0.68 + hiss, -1.0, 1.0)
	_wav_scba_swap = _make_wav(s_sw)


func _make_wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR_SFX
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := int(clampf(samples[i], -1.0, 1.0) * 32760.0)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav


func _play_sfx(wav: AudioStreamWAV, vol_db: float = -8.5, pitch: float = 1.0) -> void:
	if wav == null or _sfx_player == null or not _sfx_player.is_inside_tree():
		return
	_sfx_player.stream = wav
	_sfx_player.volume_db = vol_db
	_sfx_player.pitch_scale = pitch
	_sfx_player.play()
