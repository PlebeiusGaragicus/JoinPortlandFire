class_name PortlandCivicAndAgencyFleet
extends Node3D
## V15L-CIVIC-FLEET-DISPATCH: Live Authentic Portland Municipal, Utility & Law Enforcement
## Patrol + Multi-Agency Incident-Response Fleet Controller.
##
## Features:
##   1. Ambient Living Portland Civic Patrols (10 lean, distance-culled units across SE Cesar Chavez,
##      Hawthorne, Belmont, Division & Powell built from world_data.traffic_lanes):
##        - 2x PPB Police Interceptors, 1x MCSO Sheriff SUV, 1x Unmarked Federal Tactical SUV,
##          1x PGE Bucket Truck, 1x PBOT Maintenance Truck, 1x TriMet Road Supervisor SUV,
##          2x Portland Automated Garbage/Recycling Trucks, 1x PPB SERT BearCat (parked near arterial)
##        - Smooth arterial following, 4-wheel terrain pitch/roll conformance via world_data.sample_height,
##          exact speed/radius spinning on Wheel_FL/Wheel_FR/Wheel_RL/Wheel_RR, solid Layer-3
##          AnimatableBody3D colliders (collision_layer = 4), clean 260 m visibility culling, and
##          capture-safe clear_near() / push_patrols_clear() keep-out controls.
##   2. Real-World Multi-Agency Incident Staging (dispatch_agency_for_event / dispatch_pge_bucket_truck /
##      dispatch_scene_support):
##        - PGE Bucket Truck stages ~14 m back from a downed powerline with flashing amber strobes,
##          elevates Aerial_Boom toward the pole transformer, and emits pge_crew_arrived(pos)
##          (automatically triggering utility_grid.request_pge_deenergize() when linked).
##        - Structure fire / MVC / Gas leak -> PPB Interceptor blocking traffic (alternating red/blue
##          strobes) + PBOT Maintenance Truck (flashing amber arrow-board).
##        - Bus / arterial incident -> adds TriMet Road Supervisor SUV.
##        - Major 2nd-alarm / tactical perimeter -> PPB SERT BearCat + MCSO Sheriff SUV + Federal SUV.
##   3. Graceful multi-part procedural fallbacks for any unimported GLB + clean _exit_tree() zero-RID-leak cleanup.

signal pge_crew_arrived(pos: Vector3)
signal pge_boom_elevated(pos: Vector3, elevation_deg: float)
signal agency_unit_staged(unit: Node3D, unit_kind: String, call_type: String)

# --- Official V15 Portland Civic & Agency Vehicle GLBs (-Z forward, min_y = 0.000) ---
const GLB_PPB_INTERCEPTOR := "res://assets_v4/v15_ppb_interceptor.glb"
const GLB_PPB_SERT_BEARCAT := "res://assets_v4/v15_ppb_sert_bearcat.glb"
const GLB_MCSO_SHERIFF_SUV := "res://assets_v4/v15_mcso_sheriff_suv.glb"
const GLB_FEDERAL_TACTICAL_SUV := "res://assets_v4/v15_federal_tactical_suv.glb"
const GLB_PGE_BUCKET_TRUCK := "res://assets_v4/v15_pge_bucket_truck.glb"
const GLB_PBOT_MAINTENANCE_TRUCK := "res://assets_v4/v15_pbot_maintenance_truck.glb"
const GLB_TRIMET_SUPERVISOR_SUV := "res://assets_v4/v15_trimet_supervisor_suv.glb"
const GLB_PORTLAND_GARBAGE_TRUCK := "res://assets_v4/v15_portland_garbage_truck.glb"

const LAYER_VEHICLE := 4              # Solid Jolt Layer 3 (matches Engine 9, TrafficManager & Station9C4AndFleet)
const CULL_DIST_M := 260.0            # Hide cleanly beyond 260 m for ultra-low draw overhead
const SHADOW_DIST_M := 55.0           # Disable shadow casting beyond 55 m
const STROBE_LIGHT_FADE_M := 115.0    # Staged strobe OmniLight3D fade start
const ROAD_DEM_LIFT_M := 0.06         # Road surface clearance over bare DEM outside Station 9 pad
const LANE_PT_STEP_M := 4.5
const MIN_PATROL_GAP_M := 24.0
const STEER_MAX_RAD := 0.42
const STEER_GAIN := 0.45
const WHELEN_BLOCKING_HZ := 1.25      # 75 FPM synced NFPA 1901 SignalAlert 75 blocking cadence (matches Station9C4AndFleet!)
const HYDRANT_KEEP_CLEAR_M := 4.6     # Never block active fire hydrants
const E9_TAILBOARD_CLEAR_M := 11.2    # Leave Engine 9's tailboard (>= 6.6 m behind) & pump/hydrant corridor clear
const E9_FRONT_CLEAR_M := 9.5
const PFR_UNIT_CLEAR_M := 6.8         # Minimum separation from PF&R C4, Truck 19, Engine 19 & AMR Medic staging

# PGE Downed-Line Standoff & Aerial_Boom Hydraulics
const PGE_STANDOFF_M := 14.0          # Safe ~14 m setback (> 10 m live-line exclusion zone)
const PGE_CURB_OFFSET_M := 1.6
const PGE_TRANSFORMER_H_M := 8.90     # Matches PortlandUtilityGridAndDownedLines.POLE_TRANSFORMER_Y
const PGE_BOOM_RAISE_TIME_S := 1.4
const PGE_BOOM_MIN_DEG := 28.0
const PGE_BOOM_MAX_DEG := 62.0

const WHEEL_NAMES: Array[String] = ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"]

## Per-vehicle physical & visual specifications (width, height, length, wheel_r, cruise_mps, strobe_mode, livery_colors)
const VEHICLE_SPECS := {
	"ppb_interceptor": {
		"glb": GLB_PPB_INTERCEPTOR,
		"label": "PPB Police Interceptor",
		"size": Vector3(1.98, 1.82, 5.05),
		"wheel_r": 0.37,
		"wheelbase": 2.95,
		"track": 1.68,
		"speed": 11.8,
		"strobe": "rb",
		"body_col": Color(0.05, 0.09, 0.18),
		"accent_col": Color(0.94, 0.95, 0.96),
		"has_boom": false,
		"has_arrow": false,
	},
	"ppb_sert_bearcat": {
		"glb": GLB_PPB_SERT_BEARCAT,
		"label": "PPB SERT BearCat G3",
		"size": Vector3(2.46, 2.58, 6.40),
		"wheel_r": 0.48,
		"wheelbase": 3.85,
		"track": 2.10,
		"speed": 0.0,
		"strobe": "rb",
		"body_col": Color(0.11, 0.12, 0.14),
		"accent_col": Color(0.18, 0.20, 0.23),
		"has_boom": false,
		"has_arrow": false,
	},
	"mcso_sheriff_suv": {
		"glb": GLB_MCSO_SHERIFF_SUV,
		"label": "MCSO Sheriff SUV",
		"size": Vector3(2.02, 1.90, 5.25),
		"wheel_r": 0.40,
		"wheelbase": 3.05,
		"track": 1.72,
		"speed": 11.5,
		"strobe": "rb",
		"body_col": Color(0.08, 0.21, 0.12),
		"accent_col": Color(0.84, 0.72, 0.34),
		"has_boom": false,
		"has_arrow": false,
	},
	"federal_tactical_suv": {
		"glb": GLB_FEDERAL_TACTICAL_SUV,
		"label": "Unmarked Federal Tactical SUV",
		"size": Vector3(2.06, 1.94, 5.73),
		"wheel_r": 0.41,
		"wheelbase": 3.35,
		"track": 1.76,
		"speed": 12.0,
		"strobe": "rb",
		"body_col": Color(0.04, 0.045, 0.055),
		"accent_col": Color(0.10, 0.11, 0.13),
		"has_boom": false,
		"has_arrow": false,
	},
	"pge_bucket_truck": {
		"glb": GLB_PGE_BUCKET_TRUCK,
		"label": "PGE Bucket Truck",
		"size": Vector3(2.42, 3.35, 7.80),
		"wheel_r": 0.49,
		"wheelbase": 4.60,
		"track": 2.04,
		"speed": 9.8,
		"strobe": "amber",
		"body_col": Color(0.95, 0.96, 0.97),
		"accent_col": Color(0.05, 0.36, 0.68),
		"has_boom": true,
		"has_arrow": false,
	},
	"pbot_maintenance_truck": {
		"glb": GLB_PBOT_MAINTENANCE_TRUCK,
		"label": "PBOT Maintenance Truck",
		"size": Vector3(2.30, 2.65, 6.50),
		"wheel_r": 0.44,
		"wheelbase": 3.95,
		"track": 1.94,
		"speed": 9.6,
		"strobe": "amber",
		"body_col": Color(0.94, 0.72, 0.08),
		"accent_col": Color(0.96, 0.96, 0.94),
		"has_boom": false,
		"has_arrow": true,
	},
	"trimet_supervisor_suv": {
		"glb": GLB_TRIMET_SUPERVISOR_SUV,
		"label": "TriMet Road Supervisor SUV",
		"size": Vector3(1.98, 1.84, 5.02),
		"wheel_r": 0.38,
		"wheelbase": 2.90,
		"track": 1.68,
		"speed": 11.2,
		"strobe": "amber",
		"body_col": Color(0.95, 0.96, 0.97),
		"accent_col": Color(0.08, 0.34, 0.66),
		"has_boom": false,
		"has_arrow": false,
	},
	"portland_garbage_truck": {
		"glb": GLB_PORTLAND_GARBAGE_TRUCK,
		"label": "Portland Garbage/Recycling Truck",
		"size": Vector3(2.52, 3.45, 8.90),
		"wheel_r": 0.52,
		"wheelbase": 5.30,
		"track": 2.12,
		"speed": 8.2,
		"strobe": "amber",
		"body_col": Color(0.12, 0.38, 0.20),
		"accent_col": Color(0.90, 0.92, 0.90),
		"has_boom": false,
		"has_arrow": false,
	},
}

## Exact 10-unit ambient civic patrol roster: [kind, preferred_corridor, initial_s_frac, parked]
const AMBIENT_PATROL_ROSTER: Array = [
	["ppb_interceptor", "chavez", 0.34, false],
	["ppb_interceptor", "hawthorne", 0.24, false],
	["mcso_sheriff_suv", "powell", 0.28, false],
	["federal_tactical_suv", "belmont", 0.22, false],
	["pge_bucket_truck", "division", 0.30, false],
	["pbot_maintenance_truck", "hawthorne", 0.72, false],
	["trimet_supervisor_suv", "chavez", 0.76, false],
	["portland_garbage_truck", "belmont", 0.68, false],
	["portland_garbage_truck", "division", 0.76, false],
	["ppb_sert_bearcat", "hawthorne", 0.42, true],
]

## Fallback arterial centerlines (used only if world_data.traffic_lanes is empty or missing a corridor)
const FALLBACK_CORRIDORS := {
	"chavez": {
		"lane_off": 4.8,
		"pts": [[-54.5, -1080.0], [-48.0, -600.0], [-42.0, -220.0], [-36.03, 0.0], [-30.0, 420.0], [-22.6, 1080.0]],
	},
	"hawthorne": {
		"lane_off": 2.9,
		"pts": [[-1280.0, -159.5], [-560.0, -157.7], [-180.0, -156.5], [160.0, -155.5], [760.0, -153.8]],
	},
	"belmont": {
		"lane_off": 2.9,
		"pts": [[-1240.0, -644.6], [-640.0, -644.3], [-60.0, -648.0], [420.0, -658.0], [1060.0, -656.2]],
	},
	"division": {
		"lane_off": 2.9,
		"pts": [[-1320.0, 648.5], [-400.0, 650.5], [180.0, 650.6], [310.0, 597.0], [1340.0, 588.7]],
	},
	"powell": {
		"lane_off": 3.4,
		"pts": [[-1450.0, 1270.0], [-420.0, 1442.0], [300.0, 1449.5], [860.0, 1463.5], [1460.0, 1468.0]],
	},
}

## Staging offsets per agency kind along road_dir: [along_m, side_m, yaw_offset_deg]
## Chosen to stay completely clear of Station9C4AndFleet's C4/Truck 19/Engine 19/AMR staging envelopes!
const STAGING_SLOTS := {
	"ppb_interceptor": [22.0, -3.2, -154.0],        # Blocking oncoming lane angled across traffic
	"pbot_maintenance_truck": [-33.0, 4.2, 10.0],   # Upstream lane closure w/ flashing amber arrow-board
	"trimet_supervisor_suv": [11.5, -5.4, -172.0],  # Curbside transit command supervisor
	"ppb_sert_bearcat": [-41.5, -4.6, 18.0],        # 2nd-alarm / tactical armored perimeter
	"mcso_sheriff_suv": [34.0, 4.0, -162.0],        # County outer perimeter traffic block
	"federal_tactical_suv": [-49.5, 4.4, 14.0],     # Stealth outer tactical staging
}
## Box-alarm structure/commercial fire outer traffic-blocking slots so the inner fireground belongs exclusively
## to Engine 9 (with clear front/side hydrant corridor & tailboard), Battalion Chief 4, Truck 19, Engine 19 & AMR!
const FIRE_SCENE_STAGING_SLOTS := {
	"ppb_interceptor": [42.0, -3.4, -152.0],        # Downstream outer lane block well clear of Truck 19 & AMR
	"pbot_maintenance_truck": [-50.0, 3.8, 12.0],   # Upstream outer lane closure w/ flashing amber arrow-board
	"trimet_supervisor_suv": [50.0, 4.0, -172.0],   # Outer transit detour supervisor
	"ppb_sert_bearcat": [-56.0, -4.4, 18.0],        # Outer tactical command perimeter
	"mcso_sheriff_suv": [56.0, -3.8, -162.0],       # Outer county traffic block
	"federal_tactical_suv": [-64.0, 4.2, 14.0],     # Outer perimeter staging
}


## Smooth closed right-hand arterial loop parameterized by arc length.
class CivicLanePath:
	var corridor_id: String = ""
	var pts: PackedVector3Array = PackedVector3Array()
	var dirs: PackedVector2Array = PackedVector2Array()
	var cum: PackedFloat32Array = PackedFloat32Array()
	var vmax: PackedFloat32Array = PackedFloat32Array()
	var center_pts: PackedVector2Array = PackedVector2Array()
	var length: float = 0.0
	var lane_off: float = 3.0

	static func smooth_centerline(raw: Array, step: float) -> PackedVector2Array:
		var out := PackedVector2Array()
		if raw.size() < 2:
			return out
		for i in range(raw.size() - 1):
			var a := Vector2(float(raw[i][0]), float(raw[i][1]))
			var b := Vector2(float(raw[i + 1][0]), float(raw[i + 1][1]))
			var dist := a.distance_to(b)
			if dist < 0.01:
				continue
			var n := maxi(1, int(ceil(dist / step)))
			for k in range(n):
				out.append(a.lerp(b, float(k) / float(n)))
		out.append(Vector2(float(raw[raw.size() - 1][0]), float(raw[raw.size() - 1][1])))
		for _pass in range(3):
			var src := out.duplicate()
			for i in range(1, src.size() - 1):
				out[i] = src[i - 1] * 0.25 + src[i] * 0.5 + src[i + 1] * 0.25
		return out

	static func _offset_side(center: PackedVector2Array, off: float) -> PackedVector2Array:
		var out := PackedVector2Array()
		var n := center.size()
		out.resize(n)
		for i in range(n):
			var d := (center[mini(i + 1, n - 1)] - center[maxi(i - 1, 0)]).normalized()
			if d.length_squared() < 1e-6:
				d = Vector2(0.0, -1.0)
			out[i] = center[i] + Vector2(-d.y, d.x) * off
		return out

	static func _append_arc(flat: PackedVector2Array, c: Vector2, d: Vector2, r: float) -> void:
		var rt := Vector2(-d.y, d.x)
		var n := maxi(6, int(ceil(PI * maxf(r, 1.0) / 1.4)))
		for k in range(1, n):
			var a := PI * float(k) / float(n)
			flat.append(c + rt * (r * cos(a)) + d * (r * sin(a)))

	static func make_loop(id: String, center: PackedVector2Array, off: float, wd: WorldData) -> CivicLanePath:
		var lp := CivicLanePath.new()
		lp.corridor_id = id
		lp.lane_off = off
		lp.center_pts = center.duplicate()
		if center.size() < 2:
			return lp
		var right := _offset_side(center, off)
		var left := _offset_side(center, -off)
		left.reverse()
		var flat := right.duplicate()
		var n := center.size()
		var end_dir := (center[n - 1] - center[n - 2]).normalized()
		var start_dir := (center[0] - center[1]).normalized()
		_append_arc(flat, center[n - 1], end_dir, off)
		flat.append_array(left)
		_append_arc(flat, center[0], start_dir, off)
		lp._bake(flat, wd)
		return lp

	func _bake(flat: PackedVector2Array, wd: WorldData) -> void:
		var n := flat.size()
		if n < 3:
			return
		pts.resize(n)
		dirs.resize(n)
		cum.resize(n)
		vmax.resize(n)
		var acc := 0.0
		for i in range(n):
			var gx := flat[i].x
			var gz := flat[i].y
			var gy := wd.sample_height(gx, gz) if wd != null else 48.6
			pts[i] = Vector3(gx, gy, gz)
			if i > 0:
				acc += flat[i].distance_to(flat[i - 1])
			cum[i] = acc
			var nx := flat[(i + 1) % n]
			var pv := flat[(i - 1 + n) % n]
			var seg := nx - pv
			dirs[i] = seg.normalized() if seg.length_squared() > 1e-6 else Vector2(0.0, -1.0)
		length = acc + flat[0].distance_to(flat[n - 1])
		# Smooth cornering speed from curvature + backward braking pass
		for i in range(n):
			var pr := (i - 1 + n) % n
			var nt := (i + 1) % n
			var ds := maxf(flat[pr].distance_to(flat[i]) + flat[i].distance_to(flat[nt]), 0.1)
			var kappa := absf(dirs[pr].angle_to(dirs[nt])) / ds
			vmax[i] = clampf(sqrt(2.6 / maxf(kappa, 0.0001)), 3.2, 24.0)
		for _pass in range(2):
			for i in range(n - 1, -1, -1):
				var nt := (i + 1) % n
				var ds := flat[i].distance_to(flat[nt])
				vmax[i] = minf(vmax[i], sqrt(vmax[nt] * vmax[nt] + 2.0 * 2.4 * ds))

	func wrap_s(s_val: float) -> float:
		return fposmod(s_val, length) if length > 0.01 else 0.0

	func seg_at(s_val: float) -> int:
		if pts.is_empty():
			return 0
		return clampi(cum.bsearch(s_val, false) - 1, 0, pts.size() - 1)

	func _seg_t(idx: int, s_val: float) -> float:
		var end_s := cum[idx + 1] if idx + 1 < pts.size() else length
		return clampf((s_val - cum[idx]) / maxf(end_s - cum[idx], 0.001), 0.0, 1.0)

	func pos_at(s_val: float) -> Vector3:
		if pts.is_empty():
			return Vector3.ZERO
		var w := wrap_s(s_val)
		var i := seg_at(w)
		return pts[i].lerp(pts[(i + 1) % pts.size()], _seg_t(i, w))

	func dir_at(s_val: float) -> Vector2:
		if dirs.is_empty():
			return Vector2(0.0, -1.0)
		var w := wrap_s(s_val)
		var i := seg_at(w)
		var d := dirs[i].lerp(dirs[(i + 1) % dirs.size()], _seg_t(i, w))
		return d.normalized() if d.length_squared() > 1e-6 else Vector2(0.0, -1.0)

	func vmax_at(s_val: float) -> float:
		if vmax.is_empty():
			return 12.0
		return vmax[seg_at(wrap_s(s_val))]


## Unified runtime state for both ambient patrolling vehicles and staged emergency response units.
class FleetUnit:
	var unit_id: String = ""
	var kind: String = ""
	var role: String = "patrol"          # "patrol" | "scene_support" | "tactical" | "pge_response"
	var call_type: String = ""
	var body: AnimatableBody3D
	var visual_root: Node3D
	var collider: CollisionShape3D
	var used_fallback: bool = false

	# Kinematics & patrol path
	var lane: CivicLanePath
	var s: float = 0.0
	var base_speed: float = 10.0
	var cur_speed: float = 0.0
	var is_parked: bool = false
	var paused_for_clear: bool = false
	var cleared_hidden: bool = false
	var half_len: float = 2.6
	var half_wid: float = 1.0
	var wheelbase: float = 3.0
	var track_w: float = 1.7
	var prev_yaw: float = 0.0
	var steer_angle: float = 0.0

	# Wheels (exact speed / radius spin on all 4 separate Wheel_* nodes)
	var wheel_nodes: Array[Node3D] = []  # [FL, FR, RL, RR]
	var wheel_radius: float = 0.40
	var wheel_spin_rad: float = 0.0
	var wheel_total_spin_rad: float = 0.0

	# Lightbar strobes & PBOT arrow-board
	var strobe_mode: String = "amber"    # "rb" | "amber"
	var strobes_active: bool = false
	var strobe_phase_off: float = 0.0
	var sync_group: int = 0              # 0 or 1 for synced Whelen Code-3 blocking alternating phases
	var strobe_red_meshes: Array[MeshInstance3D] = []
	var strobe_blue_meshes: Array[MeshInstance3D] = []
	var strobe_amber_meshes: Array[MeshInstance3D] = []
	var strobe_red_on: bool = false
	var strobe_blue_on: bool = false
	var strobe_amber_on: bool = false
	var strobe_light_a: OmniLight3D
	var strobe_light_b: OmniLight3D
	var arrow_segs: Array[MeshInstance3D] = []
	var arrow_board_active: bool = false
	var arrow_board_phase: int = -1

	# PGE Bucket Truck Aerial_Boom hydraulic state
	var boom_node: Node3D
	var turntable_node: Node3D
	var boom_elev_sign: float = 1.0
	var boom_elev_frac: float = 0.0
	var target_boom_pitch_rad: float = 0.0
	var target_boom_yaw_rad: float = 0.0
	var pge_target_pos: Vector3 = Vector3.ZERO
	var pge_staged_pos: Vector3 = Vector3.ZERO
	var pge_arrived_emitted: bool = false

	# Distance culling & shadow LOD
	var all_geoms: Array[GeometryInstance3D] = []
	var shadows_on: bool = true
	var culled_far: bool = false


# --- Public State ---
var world_data: WorldData
var weather_ctrl: WeatherLightingController
var utility_grid: Node
var auto_deenergize_on_pge_arrival: bool = true

var patrol_units: Array[Node3D] = []
var staged_units: Array[Node3D] = []

# --- Internal State ---
var _is_setup: bool = false
var _patrol_root: Node3D
var _staged_root: Node3D
var _lanes: Dictionary = {}                    # corridor_id -> CivicLanePath
var _lane_order: Array[CivicLanePath] = []
var _patrols: Array[FleetUnit] = []
var _staged: Array[FleetUnit] = []
var _clear_zones: Array[Dictionary] = []       # [{"center": Vector2, "radius": float}]
var _unit_serial: int = 0
var _strobe_t: float = 0.0
var _cull_tick: int = 0
var _manual_cam_pos: Vector3 = Vector3.INF
var _engine9_ref: Node3D
var _c4_fleet_ref: Node
var _siblings_scanned: bool = false

# Shared dynamic resources (explicitly cleared in _exit_tree for zero RID leaks)
var _scene_cache: Dictionary = {}              # glb_path -> PackedScene (or null if unavailable)
var _shared_mats: Dictionary = {}
var _shared_meshes: Dictionary = {}
var _mat_strobe_red_off: StandardMaterial3D
var _mat_strobe_red_on: StandardMaterial3D
var _mat_strobe_blue_off: StandardMaterial3D
var _mat_strobe_blue_on: StandardMaterial3D
var _mat_strobe_amber_off: StandardMaterial3D
var _mat_strobe_amber_on: StandardMaterial3D
var _mat_arrow_off: StandardMaterial3D
var _mat_arrow_on: StandardMaterial3D


func _ready() -> void:
	name = "Portland_Civic_And_Agency_Fleet"


func setup(wd: WorldData, wx: WeatherLightingController = null, utility_ref: Node = null) -> void:
	if _is_setup:
		_teardown_runtime_state()
	_is_setup = true
	world_data = wd
	weather_ctrl = wx
	utility_grid = utility_ref

	_ensure_shared_materials()

	_patrol_root = Node3D.new()
	_patrol_root.name = "Ambient_Portland_Civic_Patrols"
	add_child(_patrol_root)

	_staged_root = Node3D.new()
	_staged_root.name = "Staged_MultiAgency_Support"
	add_child(_staged_root)

	_build_corridor_lanes()
	_spawn_ambient_patrols()
	_refresh_strobe_visuals(0.0)


# =============================================================================
# 1. AMBIENT LIVING PORTLAND CIVIC PATROLS (10 LEAN, DISTANCE-CULLED UNITS)
# =============================================================================

func _build_corridor_lanes() -> void:
	_lanes.clear()
	_lane_order.clear()
	var corridor_defs: Array = [
		# [id, keywords, exclude_kw, axis ("z" or "x"), band_min, band_max, span_min, span_max, lane_off]
		["chavez", ["chavez", "chávez"], ["circle"], "z", -78.0, 12.0, -1260.0, 1290.0, 4.8],
		["hawthorne", ["hawthorne"], [], "x", -190.0, -135.0, -1360.0, 780.0, 2.9],
		["belmont", ["belmont"], [], "x", -690.0, -625.0, -1330.0, 1180.0, 2.9],
		["division", ["division"], [], "x", 575.0, 668.0, -1360.0, 1520.0, 2.9],
		["powell", ["powell"], ["frontage"], "x", 1150.0, 1500.0, -1760.0, 1490.0, 3.4],
	]

	var has_wd_lanes := world_data != null and not world_data.traffic_lanes.is_empty()
	for cdef: Array in corridor_defs:
		var cid: String = str(cdef[0])
		var lane_off: float = float(cdef[8])
		var raw_pts: Array = []
		if has_wd_lanes:
			raw_pts = _extract_corridor_from_world_data(
				cdef[1] as Array, cdef[2] as Array, str(cdef[3]),
				float(cdef[4]), float(cdef[5]), float(cdef[6]), float(cdef[7]), cid == "chavez"
			)
		if raw_pts.size() >= 2:
			var center := CivicLanePath.smooth_centerline(raw_pts, LANE_PT_STEP_M)
			var lp := CivicLanePath.make_loop(cid, center, lane_off, world_data)
			if lp.length > 80.0:
				_lanes[cid] = lp
				_lane_order.append(lp)

	# If world_data.traffic_lanes contained synthetic/unnamed test lanes without Portland names, use them directly!
	if _lanes.is_empty() and has_wd_lanes:
		var generic_idx := 0
		for entry_v: Variant in world_data.traffic_lanes:
			if typeof(entry_v) != TYPE_DICTIONARY:
				continue
			var entry := entry_v as Dictionary
			var pts: Array = entry.get("pts", [])
			if pts.size() < 2:
				continue
			var span := _polyline_length(pts)
			if span < 30.0:
				continue
			var cid := "lane_%d" % generic_idx
			var center := CivicLanePath.smooth_centerline(pts, LANE_PT_STEP_M)
			var lp := CivicLanePath.make_loop(cid, center, 3.0, world_data)
			if lp.length > 40.0:
				_lanes[cid] = lp
				_lane_order.append(lp)
				generic_idx += 1
				if generic_idx >= 5:
					break

	# Fill any missing named Portland corridors with authentic FMA 09 arterial fallbacks
	if _lane_order.is_empty():
		for cid_v: Variant in FALLBACK_CORRIDORS.keys():
			var cid := str(cid_v)
			var fb: Dictionary = FALLBACK_CORRIDORS[cid]
			var center := CivicLanePath.smooth_centerline(fb["pts"] as Array, LANE_PT_STEP_M)
			var lp := CivicLanePath.make_loop(cid, center, float(fb["lane_off"]), world_data)
			_lanes[cid] = lp
			_lane_order.append(lp)
	else:
		for cid_v: Variant in FALLBACK_CORRIDORS.keys():
			var cid := str(cid_v)
			if not _lanes.has(cid):
				# Prefer existing extracted world_data lane if synthetic test had custom lanes; otherwise fallback
				if has_wd_lanes and _lanes.has("lane_0"):
					_lanes[cid] = _lane_order[hash(cid) % _lane_order.size()]
				else:
					var fb: Dictionary = FALLBACK_CORRIDORS[cid]
					var center := CivicLanePath.smooth_centerline(fb["pts"] as Array, LANE_PT_STEP_M)
					var lp := CivicLanePath.make_loop(cid, center, float(fb["lane_off"]), world_data)
					_lanes[cid] = lp
					_lane_order.append(lp)


func _extract_corridor_from_world_data(
	keywords: Array, excludes: Array, axis: String,
	band_min: float, band_max: float, span_min: float, span_max: float,
	bridge_chavez_st9: bool
) -> Array:
	var collected: Array[Vector2] = []
	for lane_v: Variant in world_data.traffic_lanes:
		if typeof(lane_v) != TYPE_DICTIONARY:
			continue
		var lane := lane_v as Dictionary
		var nm := str(lane.get("name", "")).to_lower()
		var matched := false
		for kw: Variant in keywords:
			if str(kw) in nm:
				matched = true
				break
		if not matched:
			continue
		var excluded := false
		for ex: Variant in excludes:
			if str(ex) in nm:
				excluded = true
				break
		if excluded:
			continue
		var pts: Array = lane.get("pts", [])
		for p_v: Variant in pts:
			if typeof(p_v) != TYPE_ARRAY:
				continue
			var p := p_v as Array
			if p.size() < 2:
				continue
			var gx := float(p[0])
			var gz := float(p[1])
			if axis == "z":
				if gx >= band_min and gx <= band_max and gz >= span_min and gz <= span_max:
					collected.append(Vector2(gx, gz))
			else:
				if gz >= band_min and gz <= band_max and gx >= span_min and gx <= span_max:
					collected.append(Vector2(gx, gz))

	if collected.size() < 2:
		return []

	# Bridge SE Cesar Chavez smoothly past Station 9 (sim_runtime.json has an OSM gap between z=-217 and z=+808)
	if bridge_chavez_st9:
		var cx := world_data.chavez_x if world_data != null else -36.03
		collected.append(Vector2(cx - 1.0, -120.0))
		collected.append(Vector2(cx, 0.0))
		collected.append(Vector2(cx + 8.0, 380.0))

	if axis == "z":
		collected.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.y < b.y)
	else:
		collected.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.x < b.x)

	# Deduplicate tightly clustered / dual-carriageway vertices along the main axis
	var out: Array = []
	var last_p := Vector2(INF, INF)
	for pt in collected:
		var sep := absf(pt.y - last_p.y) if axis == "z" else absf(pt.x - last_p.x)
		if last_p.x == INF or sep >= 14.0:
			out.append([pt.x, pt.y])
			last_p = pt
	if out.size() < 2:
		return []
	var first_v := Vector2(float(out[0][0]), float(out[0][1]))
	var last_v := Vector2(float(out[out.size() - 1][0]), float(out[out.size() - 1][1]))
	if first_v.distance_to(last_v) < 120.0:
		return []
	return out


func _polyline_length(pts: Array) -> float:
	var acc := 0.0
	for i in range(pts.size() - 1):
		var a := Vector2(float(pts[i][0]), float(pts[i][1]))
		var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
		acc += a.distance_to(b)
	return acc


func _spawn_ambient_patrols() -> void:
	patrol_units.clear()
	_patrols.clear()
	var fallback_idx := 0
	for i in range(AMBIENT_PATROL_ROSTER.size()):
		var entry: Array = AMBIENT_PATROL_ROSTER[i]
		var kind: String = str(entry[0])
		var corr_id: String = str(entry[1])
		var s_frac: float = float(entry[2])
		var parked: bool = bool(entry[3])

		var lp: CivicLanePath = _lanes.get(corr_id, null)
		if lp == null and not _lane_order.is_empty():
			lp = _lane_order[fallback_idx % _lane_order.size()]
			fallback_idx += 1

		var unit := _build_fleet_unit(kind, "patrol", "", _patrol_root, "CivicPatrol_%02d_%s" % [i, kind])
		unit.lane = lp
		unit.is_parked = parked
		unit.strobe_phase_off = float(i) * 0.19
		# Refuse & PBOT utility trucks run a subtle live amber safety beacon on route; law enforcement cruises clean.
		unit.strobes_active = (kind == "portland_garbage_truck" or kind == "pbot_maintenance_truck")

		if parked:
			unit.cur_speed = 0.0
			unit.base_speed = 0.0
			var park_pose := _compute_bearcat_precinct_spot(lp)
			_place_unit_on_terrain(unit, park_pose["pos"] as Vector3, float(park_pose["yaw"]))
		else:
			if lp != null and lp.length > 10.0:
				unit.s = _find_clear_patrol_s(lp, lp.length * s_frac)
				unit.cur_speed = unit.base_speed * 0.85
				_place_unit_on_lane(unit)
			else:
				_place_unit_on_terrain(unit, Vector3(-31.0, _sample_road_y(-31.0, -140.0), -140.0 - float(i) * 28.0), 0.0)
			unit.prev_yaw = unit.body.transform.basis.get_euler().y

		_patrols.append(unit)
		patrol_units.append(unit.body)


func _compute_bearcat_precinct_spot(lp: CivicLanePath) -> Dictionary:
	## Parks the PPB SERT BearCat cleanly curbside along the arterial turnout well clear of Station 9's apron
	## and outside active moving travel lanes.
	if lp != null and lp.center_pts.size() >= 2:
		var idx := clampi(int(float(lp.center_pts.size()) * 0.42), 1, lp.center_pts.size() - 2)
		var c := lp.center_pts[idx]
		var d := (lp.center_pts[idx + 1] - lp.center_pts[idx - 1]).normalized()
		if d.length_squared() < 1e-6:
			d = Vector2(1.0, 0.0)
		var right2 := Vector2(-d.y, d.x)
		# Parallel curbside staging outside the travel lane (curb pocket ~4.85 m from centerline)
		var curb_xz := c + right2 * (lp.lane_off + 2.0)
		var gy := _sample_road_y(curb_xz.x, curb_xz.y)
		var yaw := atan2(-d.x, -d.y)
		return {"pos": Vector3(curb_xz.x, gy, curb_xz.y), "yaw": yaw}
	var gx := -185.0
	var gz := -152.1
	return {"pos": Vector3(gx, _sample_road_y(gx, gz), gz), "yaw": -PI * 0.5}


func _find_clear_patrol_s(lp: CivicLanePath, desired_s: float) -> float:
	if lp == null or lp.length <= 1.0:
		return 0.0
	var s_cand := lp.wrap_s(desired_s)
	for k in range(36):
		var test_s := lp.wrap_s(s_cand + float(k) * 12.0)
		var p3 := lp.pos_at(test_s)
		var p2 := Vector2(p3.x, p3.z)
		# Keep initial spawn clear of Station 9's immediate hero apron box
		if p2.x > -52.0 and p2.x < 22.0 and p2.y > -42.0 and p2.y < 36.0:
			continue
		var ok := true
		for other in _patrols:
			if other.body == null or not is_instance_valid(other.body):
				continue
			var op := other.body.position
			if Vector2(op.x, op.z).distance_squared_to(p2) < MIN_PATROL_GAP_M * MIN_PATROL_GAP_M:
				ok = false
				break
		if ok:
			return test_s
	return s_cand


# =============================================================================
# 2. REAL-WORLD MULTI-AGENCY EMERGENCY STAGING
# =============================================================================

func dispatch_agency_for_event(
	event_type: String,
	pos: Vector3,
	road_dir: Vector3 = Vector3.ZERO,
	instant: bool = false
) -> Array[Node3D]:
	## Unified multi-agency dispatcher for downed powerlines, structure fires, MVCs, gas leaks,
	## TriMet bus/arterial incidents, and 2nd-alarm / tactical perimeters.
	var et := event_type.to_lower().strip_edges()
	if et in ["downed_line", "downed_powerline", "powerline", "pge", "electrical", "utility_wire"]:
		var pge_u := dispatch_pge_bucket_truck(pos, road_dir, instant)
		var out: Array[Node3D] = []
		if pge_u != null:
			out.append(pge_u)
		return out
	return dispatch_scene_support(et, pos, road_dir, instant)


func dispatch_pge_bucket_truck(
	downed_line_pos: Vector3,
	road_dir: Vector3 = Vector3.ZERO,
	instant: bool = false
) -> Node3D:
	## Stages a PGE Bucket Truck ~14 m back from a downed powerline with flashing amber strobes,
	## elevates its Aerial_Boom toward the pole transformer, and emits pge_crew_arrived(pos)
	## (ready to trigger utility_grid.request_pge_deenergize()).
	_ensure_containers()
	_ensure_shared_materials()

	# Replace any existing PGE truck already working this downed powerline
	_remove_staged_matching(func(u: FleetUnit) -> bool:
		return u.role == "pge_response" and Vector2(u.pge_target_pos.x - downed_line_pos.x, u.pge_target_pos.z - downed_line_pos.z).length() < 22.0
	)

	var fwd_v := _resolve_road_dir(downed_line_pos, road_dir)
	var fwd2 := Vector2(fwd_v.x, fwd_v.z)
	var right2 := Vector2(-fwd2.y, fwd2.x)

	# Stage ~14 m back along road_dir from downed_line_pos, slightly curbside
	var line_xz := Vector2(downed_line_pos.x, downed_line_pos.z)
	var stage_xz := line_xz - fwd2 * PGE_STANDOFF_M + right2 * PGE_CURB_OFFSET_M
	var stage_y := _sample_road_y(stage_xz.x, stage_xz.y)
	var stage_pos := Vector3(stage_xz.x, stage_y, stage_xz.y)

	# Face the truck nose (-Z) toward the downed powerline / pole transformer
	var to_line := (line_xz - stage_xz).normalized()
	var stage_yaw := atan2(-to_line.x, -to_line.y)

	_unit_serial += 1
	var unit := _build_fleet_unit(
		"pge_bucket_truck", "pge_response", "downed_powerline",
		_staged_root, "Staged_PGE_BucketTruck_%d" % _unit_serial
	)
	unit.is_parked = true
	unit.cur_speed = 0.0
	unit.strobes_active = true
	unit.strobe_phase_off = 0.13
	unit.pge_target_pos = downed_line_pos
	unit.pge_staged_pos = stage_pos
	unit.pge_arrived_emitted = false
	_place_unit_on_terrain(unit, stage_pos, stage_yaw)
	_attach_staged_strobe_lights(unit)

	# Aim Aerial_Boom toward nearest PGE pole transformer (or pole above downed_line_pos)
	var transformer_pos := _resolve_pole_transformer_pos(downed_line_pos)
	_configure_pge_boom_target(unit, transformer_pos)

	if instant:
		unit.boom_elev_frac = 1.0
		_apply_pge_boom_pose(unit)
	else:
		unit.boom_elev_frac = 0.0
		_apply_pge_boom_pose(unit)

	_staged.append(unit)
	staged_units.append(unit.body)
	unit.body.set_meta("unit_kind", unit.kind)
	unit.body.set_meta("role", unit.role)
	unit.body.set_meta("downed_line_pos", downed_line_pos)
	_refresh_unit_strobes(unit)
	agency_unit_staged.emit(unit.body, unit.kind, "downed_powerline")

	if instant:
		_complete_pge_arrival(unit)
	return unit.body


func dispatch_scene_support(
	call_type: String,
	scene_pos: Vector3,
	road_dir: Vector3 = Vector3.FORWARD,
	instant: bool = false
) -> Array[Node3D]:
	## Stages authentic multi-agency scene support vehicles along road_dir:
	##   - structure_fire / commercial_fire / mvc / gas_leak / car_fire / car_into_building:
	##       PPB Interceptor (alternating red/blue strobes blocking lane) +
	##       PBOT Maintenance Truck (flashing amber arrow-board)
	##   - bus / arterial incident (or MVC/commercial fire on a TriMet bus corridor):
	##       adds TriMet Road Supervisor SUV
	##   - 2nd_alarm / second_alarm / tactical / tactical_perimeter:
	##       stages PPB SERT BearCat + MCSO Sheriff SUV + Unmarked Federal Tactical SUV
	_ensure_containers()
	_ensure_shared_materials()

	var ct := call_type.to_lower().strip_edges()
	var is_tactical := (
		ct == "2nd_alarm" or ct == "second_alarm" or ct == "tactical"
		or ct == "tactical_perimeter" or ct == "sert" or ct == "major"
		or "2nd_alarm" in ct or "second_alarm" in ct or "tactical" in ct
	)

	var kinds: Array[String] = []
	var role := "tactical" if is_tactical else "scene_support"
	if is_tactical:
		_remove_staged_matching(func(u: FleetUnit) -> bool: return u.role == "tactical")
		kinds = ["ppb_sert_bearcat", "mcso_sheriff_suv", "federal_tactical_suv"]
	else:
		_remove_staged_matching(func(u: FleetUnit) -> bool: return u.role == "scene_support")
		if ct in ["medical", "medical_overdose", "overdose"]:
			kinds = ["ppb_interceptor"]
		elif "bus" in ct or "trimet" in ct or "arterial" in ct:
			kinds = ["ppb_interceptor", "pbot_maintenance_truck", "trimet_supervisor_suv"]
		else:
			# Structure fire / commercial fire / MVC / Gas leak / Car fire / Car into building
			kinds = ["ppb_interceptor", "pbot_maintenance_truck"]
			if (ct in ["mvc", "commercial_fire", "car_into_building"]) and _is_on_trimet_arterial(scene_pos):
				kinds.append("trimet_supervisor_suv")

	var fwd_v := _resolve_road_dir(scene_pos, road_dir)
	var fwd2 := Vector2(fwd_v.x, fwd_v.z)
	var right2 := Vector2(-fwd2.y, fwd2.x)
	var base_yaw := atan2(-fwd2.x, -fwd2.y)
	var scene_xz := Vector2(scene_pos.x, scene_pos.z)
	var is_box_fire := ct == "structure_fire" or ct == "commercial_fire" or is_tactical
	var slot_table: Dictionary = FIRE_SCENE_STAGING_SLOTS if is_box_fire else STAGING_SLOTS

	var spawned: Array[Node3D] = []
	for idx in range(kinds.size()):
		var kind := kinds[idx]
		var slot: Array = slot_table.get(kind, STAGING_SLOTS.get(kind, [24.0 + float(idx) * 10.0, 3.5, 16.0]))
		var along_m: float = float(slot[0])
		var side_m: float = float(slot[1])
		var yaw_off: float = deg_to_rad(float(slot[2]))

		var raw_xz := scene_xz + fwd2 * along_m + right2 * side_m
		var clear_xz := _resolve_clear_stage_xz(raw_xz, fwd2, 3.8, scene_pos)
		var gy := _sample_road_y(clear_xz.x, clear_xz.y)
		var stage_pos := Vector3(clear_xz.x, gy, clear_xz.y)
		var stage_yaw := base_yaw + yaw_off

		_unit_serial += 1
		var unit := _build_fleet_unit(
			kind, role, ct, _staged_root, "Staged_%s_%d" % [kind, _unit_serial]
		)
		unit.is_parked = true
		unit.cur_speed = 0.0
		unit.strobes_active = true
		unit.sync_group = (_staged.size() + idx) % 2
		unit.strobe_phase_off = 0.5 if unit.sync_group == 1 else 0.0
		unit.arrow_board_active = (kind == "pbot_maintenance_truck")
		_place_unit_on_terrain(unit, stage_pos, stage_yaw)
		_attach_staged_strobe_lights(unit)

		unit.body.set_meta("unit_kind", kind)
		unit.body.set_meta("role", role)
		unit.body.set_meta("call_type", ct)
		unit.body.set_meta("instant_staged", instant)
		unit.body.set_meta("whelen_sync_group", unit.sync_group)

		_staged.append(unit)
		staged_units.append(unit.body)
		spawned.append(unit.body)
		_refresh_unit_strobes(unit)
		agency_unit_staged.emit(unit.body, kind, ct)

	return spawned


func clear_staged_units() -> void:
	## Cleanly removes and frees all staged emergency response & PGE utility vehicles.
	for u in _staged:
		_dispose_unit(u)
	_staged.clear()
	staged_units.clear()


func push_patrols_clear(center: Vector3, radius: float = 110.0) -> int:
	## Relocates or hides every ambient civic patrol unit within `radius` m of `center`
	## so hero capture shots stay 100% photobomb-free. Returns the number of units moved/cleared.
	var c2 := Vector2(center.x, center.z)
	var moved := 0
	for u in _patrols:
		if u.body == null or not is_instance_valid(u.body):
			continue
		var p3 := u.body.global_position if u.body.is_inside_tree() else u.body.position
		var p2 := Vector2(p3.x, p3.z)
		var keep_out := radius + u.half_len + 8.0
		if p2.distance_to(c2) >= keep_out:
			continue
		if u.is_parked or u.lane == null or u.lane.length < 20.0:
			u.cleared_hidden = true
			u.paused_for_clear = true
			u.body.visible = false
			u.body.collision_layer = 0
			moved += 1
			continue
		var safe_s := _find_s_outside_radius(u, c2, keep_out + 6.0)
		if safe_s >= 0.0:
			u.s = safe_s
			u.paused_for_clear = false
			_place_unit_on_lane(u)
			moved += 1
		else:
			u.cleared_hidden = true
			u.paused_for_clear = true
			u.body.visible = false
			u.body.collision_layer = 0
			moved += 1
	return moved


func clear_near(center: Vector3, radius: float = 110.0) -> int:
	## Capture-safe keep-out zone: pushes all patrols clear of (center, radius) AND holds moving
	## patrols outside the exclusion radius until release_clear_zones() is called.
	var c2 := Vector2(center.x, center.z)
	var updated := false
	for z in _clear_zones:
		if (z["center"] as Vector2).distance_to(c2) < 4.0:
			z["radius"] = maxf(float(z["radius"]), radius)
			updated = true
			break
	if not updated:
		_clear_zones.append({"center": c2, "radius": radius})
	return push_patrols_clear(center, radius)


func release_clear_zones() -> void:
	## Releases all active clear_near() capture exclusion zones and restores paused/hidden patrols.
	_clear_zones.clear()
	for u in _patrols:
		if u.body == null or not is_instance_valid(u.body):
			continue
		u.paused_for_clear = false
		if u.cleared_hidden:
			u.cleared_hidden = false
			u.body.collision_layer = LAYER_VEHICLE
			u.body.visible = not u.culled_far


func update_visibility_for_camera(cam_pos: Vector3) -> void:
	## Explicit camera distance-cull update (hides units beyond 260 m, disables shadows beyond 55 m).
	_manual_cam_pos = cam_pos
	_apply_distance_culling(cam_pos)


func step_simulation(delta: float) -> void:
	## Deterministic combined step helper for headless tests (advances patrols + wheels + strobes + PGE boom).
	var dt := clampf(delta, 0.0001, 0.1)
	_step_patrols(dt)
	_step_staged_fx(dt)


# =============================================================================
# 3. RUNTIME LOOPS (_physics_process FOR PATROLS/WHEELS, _process FOR STROBES/BOOM)
# =============================================================================

func _physics_process(delta: float) -> void:
	if not _is_setup or _patrols.is_empty():
		return
	var dt := clampf(delta, 0.0001, 0.05)
	_step_patrols(dt)
	_cull_tick += 1
	if _cull_tick % 4 == 0:
		var cam_p := _resolve_camera_pos()
		if cam_p.is_finite():
			_apply_distance_culling(cam_p)


func _process(delta: float) -> void:
	if not _is_setup:
		return
	var dt := clampf(delta, 0.0001, 0.05)
	_step_staged_fx(dt)


func _step_patrols(dt: float) -> void:
	for u in _patrols:
		if u.body == null or not is_instance_valid(u.body):
			continue
		if u.is_parked or u.cleared_hidden or u.lane == null or u.lane.length < 10.0:
			continue

		var target_spd := minf(u.base_speed, u.lane.vmax_at(u.s))
		# Keep clean headway behind any other patrol unit sharing the same corridor
		var headway_lim := _patrol_headway_limit(u)
		target_spd = minf(target_spd, headway_lim)

		# Respect active clear_near() capture exclusion zones
		if not _clear_zones.is_empty():
			var look_p3 := u.lane.pos_at(u.s + maxf(u.cur_speed * 1.4, 14.0))
			var look_p2 := Vector2(look_p3.x, look_p3.z)
			var blocked_zone := false
			for z in _clear_zones:
				var zc: Vector2 = z["center"]
				var zr: float = float(z["radius"]) + u.half_len + 6.0
				if look_p2.distance_to(zc) < zr:
					blocked_zone = true
					break
			u.paused_for_clear = blocked_zone
			if blocked_zone:
				target_spd = 0.0

		var accel_rate := 2.8 if target_spd >= u.cur_speed else 7.5
		u.cur_speed = move_toward(u.cur_speed, target_spd, accel_rate * dt)

		var step_m := u.cur_speed * dt
		if step_m > 0.0005:
			u.s = u.lane.wrap_s(u.s + step_m)
			_place_unit_on_lane(u)
			_spin_unit_wheels(u, u.cur_speed, dt)
		else:
			_spin_unit_wheels(u, 0.0, dt)


func _step_staged_fx(dt: float) -> void:
	_strobe_t += dt
	# Animate PGE Bucket Truck Aerial_Boom hydraulic elevation
	for u in _staged:
		if u.body == null or not is_instance_valid(u.body):
			continue
		if u.role == "pge_response" and u.boom_elev_frac < 1.0:
			u.boom_elev_frac = move_toward(u.boom_elev_frac, 1.0, dt / maxf(PGE_BOOM_RAISE_TIME_S, 0.1))
			_apply_pge_boom_pose(u)
			if u.boom_elev_frac >= 0.999 and not u.pge_arrived_emitted:
				_complete_pge_arrival(u)
	_refresh_strobe_visuals(dt)


func _patrol_headway_limit(u: FleetUnit) -> float:
	var limit := INF
	var my_pos := u.body.position
	var my_xz := Vector2(my_pos.x, my_pos.z)
	var my_fwd := Vector2(-u.body.basis.z.x, -u.body.basis.z.z).normalized()
	for other in _patrols:
		if other == u or other.body == null or not is_instance_valid(other.body) or other.cleared_hidden:
			continue
		var rel := Vector2(other.body.position.x, other.body.position.z) - my_xz
		if rel.length_squared() > 42.0 * 42.0:
			continue
		var along := rel.dot(my_fwd)
		if along <= 0.0:
			continue
		var lat := absf(rel.x * (-my_fwd.y) + rel.y * my_fwd.x)
		if lat < u.half_wid + other.half_wid + 0.8:
			var gap := along - u.half_len - other.half_len
			if gap < 4.5:
				limit = 0.0
			elif gap < 28.0:
				limit = minf(limit, other.cur_speed + (gap - 4.5) * 0.45)
	return limit


func _spin_unit_wheels(u: FleetUnit, speed_mps: float, dt: float) -> void:
	## Spins all 4 separate Wheel_* nodes at exact speed / radius (rad/s) + smooth FL/FR steering into turns.
	if u.wheel_nodes.is_empty():
		return
	var r := maxf(u.wheel_radius, 0.15)
	var d_theta := (speed_mps / r) * dt
	u.wheel_spin_rad = wrapf(u.wheel_spin_rad - d_theta, -TAU, TAU)
	u.wheel_total_spin_rad += absf(d_theta)

	var cur_yaw := u.body.transform.basis.get_euler().y
	var dy := wrapf(cur_yaw - u.prev_yaw, -PI, PI)
	u.prev_yaw = cur_yaw
	var yaw_rate := dy / maxf(dt, 0.0001)
	var tgt_steer := clampf(yaw_rate * STEER_GAIN, -STEER_MAX_RAD, STEER_MAX_RAD) if speed_mps > 0.25 else 0.0
	u.steer_angle = lerpf(u.steer_angle, tgt_steer, clampf(dt * 7.0, 0.0, 1.0))

	for i in range(u.wheel_nodes.size()):
		var w := u.wheel_nodes[i]
		if not is_instance_valid(w):
			continue
		var steer := u.steer_angle if i < 2 else 0.0
		w.rotation = Vector3(u.wheel_spin_rad, steer, 0.0)


func _place_unit_on_lane(u: FleetUnit) -> void:
	var p := u.lane.pos_at(u.s)
	var d := u.lane.dir_at(u.s)
	var yaw := atan2(-d.x, -d.y)
	_place_unit_on_terrain(u, p, yaw)


func _place_unit_on_terrain(u: FleetUnit, world_pos: Vector3, yaw_rad: float) -> void:
	## Conforms unit height, pitch, and roll cleanly to world_data.sample_height across all 4 tire contact points.
	var gx := world_pos.x
	var gz := world_pos.z
	var fwd_flat := Vector3(-sin(yaw_rad), 0.0, -cos(yaw_rad))
	var right_flat := Vector3(-fwd_flat.z, 0.0, fwd_flat.x)
	var half_wb := maxf(u.wheelbase * 0.5, 1.0)
	var half_tr := maxf(u.track_w * 0.5, 0.7)

	var front_xz := Vector2(gx + fwd_flat.x * half_wb, gz + fwd_flat.z * half_wb)
	var rear_xz := Vector2(gx - fwd_flat.x * half_wb, gz - fwd_flat.z * half_wb)
	var side_xz := Vector2(right_flat.x * half_tr, right_flat.z * half_tr)

	var fl := _sample_road_y(front_xz.x - side_xz.x, front_xz.y - side_xz.y)
	var fr := _sample_road_y(front_xz.x + side_xz.x, front_xz.y + side_xz.y)
	var rl := _sample_road_y(rear_xz.x - side_xz.x, rear_xz.y - side_xz.y)
	var rr := _sample_road_y(rear_xz.x + side_xz.x, rear_xz.y + side_xz.y)

	var climb := clampf((fl + fr - rl - rr) * 0.5 / (half_wb * 2.0), -0.35, 0.35)
	var cant := clampf((fr + rr - fl - rl) * 0.5 / (half_tr * 2.0), -0.25, 0.25)

	var mean_y := (fl + fr + rl + rr) * 0.25
	var fwd_3d := (fwd_flat + Vector3.UP * climb).normalized()
	var up_3d := (right_flat + Vector3.UP * cant).cross(fwd_3d).normalized()
	var b := Basis(fwd_3d.cross(up_3d).normalized(), up_3d, -fwd_3d).orthonormalized()
	u.body.transform = Transform3D(b, Vector3(gx, mean_y, gz))


func _sample_ground_y(gx: float, gz: float) -> float:
	if world_data != null:
		return world_data.sample_height(gx, gz)
	return 48.60


func _sample_road_y(gx: float, gz: float) -> float:
	if world_data == null:
		return 48.66
	var h := world_data.sample_height(gx, gz)
	# Station 9's flat street box already includes STREET_RISE = 0.06 in sample_height(); add lift elsewhere.
	if gx >= -46.0 and gx <= 16.0 and gz >= -45.5 and gz <= 40.5:
		return h
	return h + ROAD_DEM_LIFT_M


# =============================================================================
# 4. STROBE LIGHTBARS, PBOT ARROW-BOARD & PGE AERIAL_BOOM
# =============================================================================

func _refresh_strobe_visuals(_dt: float) -> void:
	for u in _patrols:
		if u.body != null and is_instance_valid(u.body) and not u.culled_far and not u.cleared_hidden:
			_refresh_unit_strobes(u)
	for u in _staged:
		if u.body != null and is_instance_valid(u.body) and not u.culled_far:
			_refresh_unit_strobes(u)


func _refresh_unit_strobes(u: FleetUnit) -> void:
	var want_red := false
	var want_blue := false
	var want_amber := false
	if u.strobes_active:
		if u.role != "patrol":
			# Synchronized Whelen SignalAlert 75 (1.25 Hz / 75 FPM) NFPA 1901 Code-3 blocking cadence —
			# phase-locked in lockstep harmony with Station9C4AndFleet (C4, Truck 19, Engine 19, AMR)!
			var bcyc := fposmod(_strobe_t * WHELEN_BLOCKING_HZ + (0.5 if u.sync_group == 1 else 0.0), 1.0)
			var grp_a := (bcyc < 0.10) or (bcyc > 0.15 and bcyc < 0.25) or (bcyc > 0.30 and bcyc < 0.44)
			var grp_b := (bcyc > 0.50 and bcyc < 0.60) or (bcyc > 0.65 and bcyc < 0.75) or (bcyc > 0.80 and bcyc < 0.94)
			if u.strobe_mode == "rb":
				want_red = grp_a
				want_blue = grp_b
			else:
				want_amber = grp_a or grp_b
		elif u.strobe_mode == "rb":
			# Alternating Whelen double-flash Red / Blue patrol strobe cadence
			var cyc := fposmod(_strobe_t * 2.8 + u.strobe_phase_off, 1.0)
			want_red = (cyc < 0.14) or (cyc > 0.20 and cyc < 0.34)
			want_blue = (cyc > 0.50 and cyc < 0.64) or (cyc > 0.70 and cyc < 0.84)
		else:
			# Subtle ambient utility / refuse safety amber beacon
			var acyc := fposmod(_strobe_t * 1.25 + u.strobe_phase_off, 1.0)
			want_amber = (acyc < 0.18) or (acyc > 0.28 and acyc < 0.46)

	if want_red != u.strobe_red_on:
		u.strobe_red_on = want_red
		var rmat := _mat_strobe_red_on if want_red else _mat_strobe_red_off
		for mi in u.strobe_red_meshes:
			if is_instance_valid(mi):
				mi.material_override = rmat

	if want_blue != u.strobe_blue_on:
		u.strobe_blue_on = want_blue
		var bmat := _mat_strobe_blue_on if want_blue else _mat_strobe_blue_off
		for mi in u.strobe_blue_meshes:
			if is_instance_valid(mi):
				mi.material_override = bmat

	if want_amber != u.strobe_amber_on:
		u.strobe_amber_on = want_amber
		var amat := _mat_strobe_amber_on if want_amber else _mat_strobe_amber_off
		for mi in u.strobe_amber_meshes:
			if is_instance_valid(mi):
				mi.material_override = amat

	# Update staged dynamic strobe OmniLight3Ds (zero lights exist on ambient patrols!)
	if is_instance_valid(u.strobe_light_a):
		if u.strobe_mode == "rb":
			u.strobe_light_a.light_energy = 5.5 if want_red else 0.0
		else:
			u.strobe_light_a.light_energy = 4.8 if want_amber else 0.0
	if is_instance_valid(u.strobe_light_b):
		u.strobe_light_b.light_energy = 5.5 if want_blue else 0.0

	# Sequential PBOT flashing amber arrow-board chevron sweep (4-beat pattern)
	if not u.arrow_segs.is_empty():
		var phase := int(fposmod(_strobe_t * 3.4 + u.strobe_phase_off, 4.0)) if u.arrow_board_active else -1
		if phase != u.arrow_board_phase:
			u.arrow_board_phase = phase
			for si in range(u.arrow_segs.size()):
				var smi := u.arrow_segs[si]
				if not is_instance_valid(smi):
					continue
				var lit := u.arrow_board_active and (phase == 3 or si <= phase)
				smi.material_override = _mat_arrow_on if lit else _mat_arrow_off


func _resolve_pole_transformer_pos(downed_line_pos: Vector3) -> Vector3:
	var fallback := Vector3(
		downed_line_pos.x,
		_sample_ground_y(downed_line_pos.x, downed_line_pos.z) + PGE_TRANSFORMER_H_M,
		downed_line_pos.z
	)
	if utility_grid == null or not is_instance_valid(utility_grid):
		return fallback
	var poles_v: Variant = utility_grid.get("_poles")
	if typeof(poles_v) != TYPE_ARRAY:
		return fallback
	var poles := poles_v as Array
	var best_d2 := 26.0 * 26.0
	var best_pos := fallback
	var l2 := Vector2(downed_line_pos.x, downed_line_pos.z)
	for entry_v: Variant in poles:
		if typeof(entry_v) != TYPE_ARRAY:
			continue
		var entry := entry_v as Array
		if entry.size() < 3:
			continue
		var px := float(entry[0])
		var py := float(entry[1])
		var pz := float(entry[2])
		var d2 := Vector2(px, pz).distance_squared_to(l2)
		if d2 < best_d2:
			best_d2 = d2
			best_pos = Vector3(px, py + PGE_TRANSFORMER_H_M, pz)
	return best_pos


func _local_pos_in_body(node: Node3D, body: Node3D) -> Vector3:
	var xf := Transform3D.IDENTITY
	var cur: Node = node
	while cur != null and cur != body and cur is Node3D:
		xf = (cur as Node3D).transform * xf
		cur = cur.get_parent()
	return xf.origin


func _configure_pge_boom_target(u: FleetUnit, transformer_world: Vector3) -> void:
	var inv := u.body.transform.affine_inverse()
	var local_tgt := inv * transformer_world
	var pivot := _local_pos_in_body(u.boom_node, u.body) if is_instance_valid(u.boom_node) else Vector3(0.0, 2.35, 1.8)
	var rel := local_tgt - pivot
	var horiz := maxf(Vector2(rel.x, rel.z).length(), 1.8)
	var rise := maxf(rel.y, 3.0)
	u.target_boom_pitch_rad = clampf(atan2(rise, horiz), deg_to_rad(PGE_BOOM_MIN_DEG), deg_to_rad(PGE_BOOM_MAX_DEG))
	# Aim azimuth gently toward the transformer pole relative to forward (-Z)
	var raw_yaw := atan2(-rel.x, -rel.z)
	u.target_boom_yaw_rad = clampf(raw_yaw, deg_to_rad(-50.0), deg_to_rad(50.0))


func _apply_pge_boom_pose(u: FleetUnit) -> void:
	var t := clampf(u.boom_elev_frac, 0.0, 1.0)
	var smooth := t * t * (3.0 - 2.0 * t)
	var pitch := u.boom_elev_sign * u.target_boom_pitch_rad * smooth
	var yaw := u.target_boom_yaw_rad * smooth
	if is_instance_valid(u.turntable_node):
		u.turntable_node.rotation.y = yaw
		if is_instance_valid(u.boom_node):
			var boom_yaw := 0.0 if u.boom_node.get_parent() == u.turntable_node else yaw
			u.boom_node.rotation = Vector3(pitch, boom_yaw, 0.0)
	elif is_instance_valid(u.boom_node):
		u.boom_node.rotation = Vector3(pitch, yaw, 0.0)
	if is_instance_valid(u.boom_node):
		var bkt := u.boom_node.find_child("Aerial_Bucket", true, false) as Node3D
		if bkt != null:
			bkt.rotation.x = -pitch


func _complete_pge_arrival(u: FleetUnit) -> void:
	if u.pge_arrived_emitted:
		return
	u.pge_arrived_emitted = true
	pge_boom_elevated.emit(u.pge_staged_pos, rad_to_deg(u.target_boom_pitch_rad))
	pge_crew_arrived.emit(u.pge_staged_pos)
	if auto_deenergize_on_pge_arrival and utility_grid != null and is_instance_valid(utility_grid):
		if utility_grid.has_method("request_pge_deenergize"):
			utility_grid.call("request_pge_deenergize")


# =============================================================================
# 5. VEHICLE FACTORY (GLB + GRACEFUL MULTI-PART FALLBACK + COLLIDERS)
# =============================================================================

func _build_fleet_unit(
	kind: String, role: String, call_type: String, parent: Node3D, node_name: String
) -> FleetUnit:
	var spec: Dictionary = VEHICLE_SPECS.get(kind, VEHICLE_SPECS["ppb_interceptor"])
	var sz: Vector3 = spec["size"]

	var u := FleetUnit.new()
	u.unit_id = node_name
	u.kind = kind
	u.role = role
	u.call_type = call_type
	u.base_speed = float(spec["speed"])
	u.wheel_radius = float(spec["wheel_r"])
	u.wheelbase = float(spec["wheelbase"])
	u.track_w = float(spec["track"])
	u.half_wid = sz.x * 0.5
	u.half_len = sz.z * 0.5
	u.strobe_mode = str(spec["strobe"])

	# Root solid Layer-3 AnimatableBody3D collider (collision_layer = 4)
	var body := AnimatableBody3D.new()
	body.name = node_name
	body.sync_to_physics = false
	body.collision_layer = LAYER_VEHICLE
	body.collision_mask = 0
	u.body = body

	var col := CollisionShape3D.new()
	col.name = "Vehicle_Layer3_Collider"
	var box := BoxShape3D.new()
	box.size = sz
	col.shape = box
	col.position = Vector3(0.0, sz.y * 0.5, 0.0)
	body.add_child(col)
	u.collider = col

	# Instantiate official GLB if imported/present, otherwise build authentic multi-part fallback!
	var glb_path := str(spec["glb"])
	var vis := _instantiate_glb(glb_path)
	if vis != null:
		u.used_fallback = false
		vis.name = "Vehicle_GLB"
	else:
		u.used_fallback = true
		vis = _build_fallback_vehicle(kind, spec)
	body.add_child(vis)
	u.visual_root = vis

	# Bind separate Wheel_FL/FR/RL/RR, Strobe_Red/Blue/Amber, Aerial_Boom & Arrow_Board
	_bind_vehicle_parts(u, vis, spec)
	_apply_vis_range_and_glass(vis, CULL_DIST_M, u.all_geoms)

	parent.add_child(body)
	return u


func _instantiate_glb(path: String) -> Node3D:
	if _scene_cache.has(path):
		var cached: Variant = _scene_cache[path]
		if cached is PackedScene:
			return (cached as PackedScene).instantiate() as Node3D
		return null

	if ResourceLoader.exists(path):
		var ps := load(path) as PackedScene
		_scene_cache[path] = ps
		if ps != null:
			return ps.instantiate() as Node3D
		return null

	# Check raw GLB on disk before Godot --import if available
	if FileAccess.file_exists(path):
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(path, st) == OK:
			var gen := doc.generate_scene(st) as Node3D
			if gen != null:
				var packed := PackedScene.new()
				if packed.pack(gen) == OK:
					_scene_cache[path] = packed
				return gen
	_scene_cache[path] = null
	return null


func _bind_vehicle_parts(u: FleetUnit, vis: Node3D, spec: Dictionary) -> void:
	# 1. Bind all 4 separate Wheel_* nodes & auto-detect radius from pivot.y / mesh bounds
	u.wheel_nodes.clear()
	for wname in WHEEL_NAMES:
		var wn := _find_node_ci(vis, wname) as Node3D
		if wn != null:
			wn = _ensure_centered_wheel_pivot(wn)
			u.wheel_nodes.append(wn)
	if not u.wheel_nodes.is_empty():
		var detected_r := _detect_wheel_radius(u.wheel_nodes[0], float(spec["wheel_r"]))
		u.wheel_radius = detected_r

	# 2. Bind Strobe_Red / Strobe_Blue / Strobe_Amber lightbar meshes
	_collect_strobes_recursive(vis, u)

	# 3. Bind PGE Aerial_Boom & optional Aerial_Turntable
	if bool(spec.get("has_boom", false)):
		u.turntable_node = _find_node_ci(vis, "Aerial_Turntable") as Node3D
		u.boom_node = _find_node_ci(vis, "Aerial_Boom") as Node3D
		if u.boom_node != null:
			u.boom_elev_sign = _detect_boom_elevation_sign(u.boom_node)

	# 4. Bind or attach PBOT rear/roof flashing amber Arrow_Board
	if bool(spec.get("has_arrow", false)):
		var ab := _find_node_ci(vis, "Arrow_Board") as Node3D
		if ab == null:
			var sz: Vector3 = spec["size"]
			ab = _build_pbot_arrow_board(Vector3(0.0, sz.y + 0.18, sz.z * 0.18))
			vis.add_child(ab)
		for seg_i in range(3):
			var seg := ab.find_child("Arrow_Seg_%d" % seg_i, true, false) as MeshInstance3D
			if seg != null:
				u.arrow_segs.append(seg)
		if u.arrow_segs.is_empty():
			_collect_meshes_under(ab, u.arrow_segs)


func _ensure_centered_wheel_pivot(wheel: Node3D) -> Node3D:
	## If a GLB wheel MeshInstance3D has mesh vertices offset from its node origin, wrap it under
	## a same-named Node3D pivot at its true axle center so rotation.x spins cleanly in place.
	if not (wheel is MeshInstance3D):
		return wheel
	var mi := wheel as MeshInstance3D
	if mi.mesh == null or mi.get_parent() == null:
		return wheel
	var center := mi.mesh.get_aabb().get_center()
	if center.length() <= 0.15:
		return wheel
	var parent := mi.get_parent()
	var orig_name := mi.name
	var orig_xf := mi.transform
	var pivot := Node3D.new()
	pivot.transform = Transform3D(orig_xf.basis, orig_xf.origin + orig_xf.basis * center)
	parent.remove_child(mi)
	mi.owner = null
	mi.name = orig_name + "_Mesh"
	mi.transform = Transform3D(Basis.IDENTITY, -center)
	pivot.name = orig_name
	pivot.add_child(mi)
	parent.add_child(pivot)
	return pivot


func _detect_wheel_radius(wheel: Node3D, default_r: float) -> float:
	if wheel is MeshInstance3D and (wheel as MeshInstance3D).mesh != null:
		var ab := (wheel as MeshInstance3D).mesh.get_aabb()
		var r := ab.size.y * 0.5
		if r >= 0.22 and r <= 0.78:
			return r
	for c in wheel.get_children():
		if c is MeshInstance3D and (c as MeshInstance3D).mesh != null:
			var cab := (c as MeshInstance3D).mesh.get_aabb()
			var cr := cab.size.y * 0.5
			if cr >= 0.22 and cr <= 0.78:
				return cr
	if wheel.position.y >= 0.22 and wheel.position.y <= 0.78:
		return wheel.position.y
	return default_r


func _detect_boom_elevation_sign(boom: Node3D) -> float:
	## Positive rotation.x elevates a forward-pointing (-Z) boom upward (+Y);
	## negative rotation.x elevates a rearward-pointing (+Z) boom upward (+Y).
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes_under(boom, meshes)
	var sum_z := 0.0
	var count := 0
	for mi in meshes:
		if mi.mesh == null:
			continue
		var center_local := mi.position + mi.mesh.get_aabb().get_center()
		sum_z += center_local.z
		count += 1
	if count > 0 and (sum_z / float(count)) > 0.25:
		return -1.0
	return 1.0


func _collect_strobes_recursive(node: Node, u: FleetUnit) -> void:
	var lo := node.name.to_lower()
	if "strobe_red" in lo:
		_collect_meshes_under(node, u.strobe_red_meshes)
		return
	if "strobe_blue" in lo:
		_collect_meshes_under(node, u.strobe_blue_meshes)
		return
	if "strobe_amber" in lo:
		_collect_meshes_under(node, u.strobe_amber_meshes)
		return
	for c in node.get_children():
		_collect_strobes_recursive(c, u)


func _collect_meshes_under(node: Node, out: Array[MeshInstance3D]) -> void:
	if node is MeshInstance3D:
		out.append(node as MeshInstance3D)
	for c in node.get_children():
		_collect_meshes_under(c, out)


func _find_node_ci(root: Node, target_name: String) -> Node:
	var exact := root.find_child(target_name, true, false)
	if exact != null:
		return exact
	var t_lo := target_name.to_lower()
	for n in root.find_children("*", "", true, false):
		if n.name.to_lower() == t_lo:
			return n
	return null


func _attach_staged_strobe_lights(u: FleetUnit) -> void:
	## Lean distance-faded shadowless OmniLight3Ds for staged emergency vehicles ONLY (never on patrols).
	var spec: Dictionary = VEHICLE_SPECS.get(u.kind, VEHICLE_SPECS["ppb_interceptor"])
	var sz: Vector3 = spec["size"]
	var bar_y := sz.y + 0.18
	var bar_z := -sz.z * 0.12

	var la := OmniLight3D.new()
	la.name = "StagedStrobeLight_A"
	la.position = Vector3(-0.38 if u.strobe_mode == "rb" else 0.0, bar_y, bar_z)
	la.light_color = Color(1.0, 0.08, 0.05) if u.strobe_mode == "rb" else Color(1.0, 0.58, 0.05)
	la.light_energy = 0.0
	la.omni_range = 13.0
	la.omni_attenuation = 1.4
	la.shadow_enabled = false
	la.distance_fade_enabled = true
	la.distance_fade_begin = STROBE_LIGHT_FADE_M
	la.distance_fade_length = 22.0
	u.body.add_child(la)
	u.strobe_light_a = la

	if u.strobe_mode == "rb":
		var lb := OmniLight3D.new()
		lb.name = "StagedStrobeLight_B"
		lb.position = Vector3(0.38, bar_y, bar_z)
		lb.light_color = Color(0.10, 0.42, 1.0)
		lb.light_energy = 0.0
		lb.omni_range = 13.0
		lb.omni_attenuation = 1.4
		lb.shadow_enabled = false
		lb.distance_fade_enabled = true
		lb.distance_fade_begin = STROBE_LIGHT_FADE_M
		lb.distance_fade_length = 22.0
		u.body.add_child(lb)
		u.strobe_light_b = lb


# =============================================================================
# 6. GRACEFUL MULTI-PART PROCEDURAL FALLBACK VEHICLE BUILDER
# =============================================================================

func _build_fallback_vehicle(kind: String, spec: Dictionary) -> Node3D:
	## Clean, multi-part placeholder with exact min_y = 0.000, -Z forward, separate Wheel_FL/FR/RL/RR,
	## Strobe_Red/Blue/Amber lightbars, PGE Aerial_Boom & PBOT Arrow_Board so everything runs pre-import!
	var root := Node3D.new()
	root.name = "Fallback_%s" % kind
	var sz: Vector3 = spec["size"]
	var wheel_r: float = float(spec["wheel_r"])
	var wb: float = float(spec["wheelbase"])
	var tr: float = float(spec["track"])
	var body_col: Color = spec["body_col"]
	var accent_col: Color = spec["accent_col"]
	var body_mat := _get_solid_mat("body_" + kind, body_col, 0.28, 0.35)
	var accent_mat := _get_solid_mat("accent_" + kind, accent_col, 0.34, 0.15)
	var glass_mat := _get_solid_mat("dark_glass", Color(0.03, 0.045, 0.065), 0.05, 0.22)
	var tire_mat := _get_solid_mat("rubber_tire", Color(0.07, 0.075, 0.08), 0.85, 0.02)
	var rim_mat := _get_solid_mat("wheel_rim", Color(0.66, 0.68, 0.72), 0.25, 0.75)

	var chassis_y0 := wheel_r * 0.78
	var lower_h := (sz.y - chassis_y0) * 0.50
	var upper_h := (sz.y - chassis_y0) * 0.44

	# Lower chassis body
	var lower := _make_box_mi("Chassis_Lower", Vector3(sz.x * 0.96, lower_h, sz.z * 0.96), body_mat)
	lower.position = Vector3(0.0, chassis_y0 + lower_h * 0.5, 0.0)
	root.add_child(lower)

	# Upper cab / greenhouse / utility packer silhouette
	if kind == "pge_bucket_truck" or kind == "pbot_maintenance_truck":
		var cab := _make_box_mi("Truck_Cab", Vector3(sz.x * 0.88, upper_h * 0.92, sz.z * 0.34), body_mat)
		cab.position = Vector3(0.0, chassis_y0 + lower_h + upper_h * 0.44, -sz.z * 0.26)
		root.add_child(cab)
		var bed := _make_box_mi("Utility_Body", Vector3(sz.x * 0.94, lower_h * 1.15, sz.z * 0.56), accent_mat)
		bed.position = Vector3(0.0, chassis_y0 + lower_h * 0.95, sz.z * 0.18)
		root.add_child(bed)
	elif kind == "portland_garbage_truck":
		var cab := _make_box_mi("Refuse_Cab", Vector3(sz.x * 0.88, sz.y * 0.62, sz.z * 0.24), accent_mat)
		cab.position = Vector3(0.0, chassis_y0 + sz.y * 0.31, -sz.z * 0.35)
		root.add_child(cab)
		var packer := _make_box_mi("Packer_Body", Vector3(sz.x * 0.96, sz.y - chassis_y0 - 0.10, sz.z * 0.68), body_mat)
		packer.position = Vector3(0.0, chassis_y0 + (sz.y - chassis_y0 - 0.10) * 0.5, sz.z * 0.13)
		root.add_child(packer)
	else:
		var cabin := _make_box_mi("Cabin_Upper", Vector3(sz.x * 0.84, upper_h, sz.z * 0.56), glass_mat)
		cabin.position = Vector3(0.0, chassis_y0 + lower_h + upper_h * 0.48, sz.z * 0.04)
		root.add_child(cabin)
		var roof := _make_box_mi("Roof_Cap", Vector3(sz.x * 0.82, 0.09, sz.z * 0.52), accent_mat)
		roof.position = Vector3(0.0, chassis_y0 + lower_h + upper_h * 0.96, sz.z * 0.04)
		root.add_child(roof)

	# 4 separate rolling Wheel_* nodes (pivot.y = wheel_r so min_y == 0.000!)
	var wheel_specs: Array = [
		["Wheel_FL", Vector3(-tr * 0.5, wheel_r, -wb * 0.5)],
		["Wheel_FR", Vector3( tr * 0.5, wheel_r, -wb * 0.5)],
		["Wheel_RL", Vector3(-tr * 0.5, wheel_r,  wb * 0.5)],
		["Wheel_RR", Vector3( tr * 0.5, wheel_r,  wb * 0.5)],
	]
	var tire_mesh := _get_wheel_mesh("tire_%s" % kind, wheel_r, 0.28)
	var rim_mesh := _get_wheel_mesh("rim_%s" % kind, wheel_r * 0.56, 0.30)
	for ws: Array in wheel_specs:
		var wp := Node3D.new()
		wp.name = str(ws[0])
		wp.position = ws[1] as Vector3
		var t_mi := MeshInstance3D.new()
		t_mi.name = "Tire"
		t_mi.mesh = tire_mesh
		t_mi.material_override = tire_mat
		t_mi.rotation.z = PI * 0.5
		wp.add_child(t_mi)
		var r_mi := MeshInstance3D.new()
		r_mi.name = "Rim"
		r_mi.mesh = rim_mesh
		r_mi.material_override = rim_mat
		r_mi.rotation.z = PI * 0.5
		wp.add_child(r_mi)
		root.add_child(wp)

	# Roof / visor strobe lightbars (Strobe_Red, Strobe_Blue, Strobe_Amber)
	var bar_y := sz.y + 0.04
	var bar_z := -sz.z * 0.16 if (kind == "pge_bucket_truck" or kind == "pbot_maintenance_truck") else -sz.z * 0.04
	if str(spec["strobe"]) == "rb":
		var sr := _make_box_mi("Strobe_Red", Vector3(0.46, 0.11, 0.20), _mat_strobe_red_off)
		sr.position = Vector3(-0.26, bar_y, bar_z)
		root.add_child(sr)
		var sb := _make_box_mi("Strobe_Blue", Vector3(0.46, 0.11, 0.20), _mat_strobe_blue_off)
		sb.position = Vector3(0.26, bar_y, bar_z)
		root.add_child(sb)
	else:
		var sa := _make_box_mi("Strobe_Amber", Vector3(0.76, 0.12, 0.22), _mat_strobe_amber_off)
		sa.position = Vector3(0.0, bar_y, bar_z)
		root.add_child(sa)

	# PGE Bucket Truck articulated Aerial_Turntable + Aerial_Boom (-Z stowed toward cab, elevates +X skyward!)
	if bool(spec.get("has_boom", false)):
		var tt := Node3D.new()
		tt.name = "Aerial_Turntable"
		tt.position = Vector3(0.0, 2.20, 1.85)
		var ped := _make_box_mi("Pedestal", Vector3(0.62, 0.55, 0.62), accent_mat)
		ped.position = Vector3(0.0, 0.15, 0.0)
		tt.add_child(ped)
		root.add_child(tt)

		var boom := Node3D.new()
		boom.name = "Aerial_Boom"
		boom.position = Vector3(0.0, 0.42, 0.0)
		var arm := _make_box_mi("Boom_Arm", Vector3(0.32, 0.34, 5.40), body_mat)
		arm.position = Vector3(0.0, 0.0, -2.55)
		boom.add_child(arm)
		var bucket := _make_box_mi("Fiberglass_Bucket", Vector3(0.78, 1.05, 0.78), accent_mat)
		bucket.position = Vector3(0.0, 0.25, -5.35)
		boom.add_child(bucket)
		tt.add_child(boom)

	# PBOT Maintenance Truck flashing amber Arrow_Board
	if bool(spec.get("has_arrow", false)):
		var ab := _build_pbot_arrow_board(Vector3(0.0, sz.y + 0.18, sz.z * 0.18))
		root.add_child(ab)

	return root


func _build_pbot_arrow_board(local_pos: Vector3) -> Node3D:
	var board := Node3D.new()
	board.name = "Arrow_Board"
	board.position = local_pos
	var backing := _make_box_mi("Arrow_Backing", Vector3(1.68, 0.68, 0.08), _get_solid_mat("arrow_frame", Color(0.07, 0.075, 0.08), 0.5, 0.2))
	board.add_child(backing)
	for i in range(3):
		var seg := _make_box_mi("Arrow_Seg_%d" % i, Vector3(0.36, 0.42, 0.11), _mat_arrow_off)
		seg.position = Vector3(-0.46 + float(i) * 0.46, 0.0, 0.0)
		board.add_child(seg)
	return board


# =============================================================================
# 7. DISTANCE CULLING, CLEARANCE HELPERS, INTROSPECTION & CLEAN _exit_tree()
# =============================================================================

func _resolve_camera_pos() -> Vector3:
	if is_inside_tree() and get_viewport() != null:
		var cam := get_viewport().get_camera_3d()
		if cam != null:
			return cam.global_position
	return _manual_cam_pos


func _apply_distance_culling(cam_pos: Vector3) -> void:
	var cam2 := Vector2(cam_pos.x, cam_pos.z)
	var cull2 := CULL_DIST_M * CULL_DIST_M
	var sh2 := SHADOW_DIST_M * SHADOW_DIST_M

	for list_u: Array[FleetUnit] in [_patrols, _staged]:
		for u in list_u:
			if u.body == null or not is_instance_valid(u.body):
				continue
			var p3 := u.body.global_position if u.body.is_inside_tree() else u.body.position
			var d2 := Vector2(p3.x, p3.z).distance_squared_to(cam2)
			var far := d2 > cull2
			if far != u.culled_far:
				u.culled_far = far
				if not u.cleared_hidden:
					u.body.visible = not far
			var want_sh := (not far) and (d2 <= sh2)
			if want_sh != u.shadows_on:
				u.shadows_on = want_sh
				var mode := GeometryInstance3D.SHADOW_CASTING_SETTING_ON if want_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				for gi in u.all_geoms:
					if is_instance_valid(gi):
						gi.cast_shadow = mode


func _apply_vis_range_and_glass(node: Node, vis_end: float, geom_out: Array[GeometryInstance3D]) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.visibility_range_end = vis_end
		gi.visibility_range_end_margin = 16.0
		geom_out.append(gi)
	if node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
		var mi := node as MeshInstance3D
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			if mat is StandardMaterial3D:
				var sm := mat as StandardMaterial3D
				var nm := sm.resource_name.to_lower()
				if ("glass" in nm or "window" in nm) and sm.transparency == BaseMaterial3D.TRANSPARENCY_DISABLED:
					sm.cull_mode = BaseMaterial3D.CULL_BACK
					sm.albedo_color = Color(0.025, 0.036, 0.050, 1.0)
					sm.metallic = 0.22
					sm.roughness = 0.045
	for c in node.get_children():
		_apply_vis_range_and_glass(c, vis_end, geom_out)


func _find_s_outside_radius(u: FleetUnit, center: Vector2, keep_out: float) -> float:
	var lp := u.lane
	var steps := maxi(16, int(lp.length / 10.0))
	for k in range(1, steps + 1):
		for dir_sign: float in [1.0, -1.0]:
			var cand_s := lp.wrap_s(u.s + dir_sign * float(k) * 10.0)
			var p3 := lp.pos_at(cand_s)
			var p2 := Vector2(p3.x, p3.z)
			if p2.distance_to(center) < keep_out:
				continue
			var free := true
			for other in _patrols:
				if other == u or other.body == null or not is_instance_valid(other.body) or other.cleared_hidden:
					continue
				if Vector2(other.body.position.x, other.body.position.z).distance_to(p2) < MIN_PATROL_GAP_M:
					free = false
					break
			if free:
				return cand_s
	return -1.0


func _resolve_road_dir(pos: Vector3, hint_dir: Vector3) -> Vector3:
	var flat := Vector3(hint_dir.x, 0.0, hint_dir.z)
	if flat.length_squared() > 1e-4:
		return flat.normalized()
	var p2 := Vector2(pos.x, pos.z)
	var best_d2 := 85.0 * 85.0
	var best_dir := Vector3.ZERO
	if world_data != null and not world_data.traffic_lanes.is_empty():
		for lane_v: Variant in world_data.traffic_lanes:
			if typeof(lane_v) != TYPE_DICTIONARY:
				continue
			var pts: Array = (lane_v as Dictionary).get("pts", [])
			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				var d2 := Geometry2D.get_closest_point_to_segment(p2, a, b).distance_squared_to(p2)
				if d2 < best_d2:
					var seg := b - a
					if seg.length_squared() > 0.25:
						best_d2 = d2
						best_dir = Vector3(seg.x, 0.0, seg.y).normalized()
	if best_dir.length_squared() > 0.25:
		return best_dir
	return Vector3(0.0, 0.0, -1.0)


func _is_on_trimet_arterial(pos: Vector3) -> bool:
	var cx := world_data.chavez_x if world_data != null else -36.03
	if absf(pos.x - cx) <= 24.0:
		return true
	if absf(pos.z + 157.0) <= 24.0:   # SE Hawthorne Blvd (Line 14)
		return true
	if absf(pos.z + 650.0) <= 26.0:   # SE Belmont St (Line 15)
		return true
	if absf(pos.z - 625.0) <= 45.0:   # SE Division St (FX2)
		return true
	if absf(pos.z - 1455.0) <= 32.0:  # SE Powell Blvd (Line 9)
		return true
	return false


func _scan_fleet_siblings() -> void:
	if _siblings_scanned:
		return
	_siblings_scanned = true
	var host := get_parent()
	if host == null:
		return
	for sib in host.get_children():
		if sib == self:
			continue
		if _engine9_ref == null and sib is Node3D and ("strobes_on" in sib) and ("speed_mps" in sib) and ("is_driven" in sib):
			_engine9_ref = sib as Node3D
		if _c4_fleet_ref == null and sib.has_method("spawn_responding_units") and "active_responding_units" in sib:
			_c4_fleet_ref = sib


func _conflicts_with_fireground_corridors(xz: Vector2, radius: float, scene_pos: Vector3) -> bool:
	_scan_fleet_siblings()
	# 1. Keep active fire hydrant completely clear
	if scene_pos.is_finite() and world_data != null and world_data.has_method("find_nearest_hydrant"):
		var sh: Dictionary = world_data.find_nearest_hydrant(scene_pos.x, scene_pos.z)
		if float(sh.get("dist_m", INF)) <= 85.0:
			var hp3: Vector3 = sh.get("pos", Vector3.ZERO) as Vector3
			if xz.distance_to(Vector2(hp3.x, hp3.z)) < HYDRANT_KEEP_CLEAR_M + radius * 0.45:
				return true
	# 2. Keep Engine 9's hull, pump panel, front bumper, 6.6 m tailboard & hydrant supply corridor clear!
	if _engine9_ref != null and is_instance_valid(_engine9_ref):
		var e9_p := _engine9_ref.global_position if _engine9_ref.is_inside_tree() else _engine9_ref.position
		var e9_xz := Vector2(e9_p.x, e9_p.z)
		if not scene_pos.is_finite() or e9_xz.distance_to(Vector2(scene_pos.x, scene_pos.z)) <= 95.0:
			var eb := _engine9_ref.global_transform.basis if _engine9_ref.is_inside_tree() else _engine9_ref.transform.basis
			var ef := Vector2(-eb.z.x, -eb.z.z)
			ef = ef.normalized() if ef.length_squared() > 1e-4 else Vector2(0.0, -1.0)
			var er := Vector2(-ef.y, ef.x)
			var rel := xz - e9_xz
			var lx := rel.dot(er)
			var lz := rel.dot(ef)
			if lx >= -(5.4 + radius * 0.4) and lx <= (4.4 + radius * 0.4) and lz >= -(E9_TAILBOARD_CLEAR_M + radius * 0.4) and lz <= (E9_FRONT_CLEAR_M + radius * 0.4):
				return true
			if world_data != null and world_data.has_method("find_nearest_hydrant"):
				var eh: Dictionary = world_data.find_nearest_hydrant(e9_xz.x, e9_xz.y)
				if float(eh.get("dist_m", INF)) <= 75.0:
					var ehp3: Vector3 = eh.get("pos", Vector3.ZERO) as Vector3
					var h2 := Vector2(ehp3.x, ehp3.z)
					if Geometry2D.get_closest_point_to_segment(xz, e9_xz, h2).distance_to(xz) < radius + 2.4:
						return true
	# 3. Never overlap Battalion Chief 4, Truck 19, Engine 19, AMR Medic, or PPB staged by Station9C4AndFleet!
	if _c4_fleet_ref != null and is_instance_valid(_c4_fleet_ref):
		var units_v: Variant = _c4_fleet_ref.get("active_responding_units")
		if units_v is Array:
			for ru_v: Variant in (units_v as Array):
				if ru_v is Node3D and is_instance_valid(ru_v as Node3D):
					var ru := ru_v as Node3D
					var rp: Vector3 = ru.get_meta("target_pos", ru.position) as Vector3
					if xz.distance_to(Vector2(rp.x, rp.z)) < PFR_UNIT_CLEAR_M + radius * 0.5:
						return true
	return false


func _resolve_clear_stage_xz(desired_xz: Vector2, fwd2: Vector2, radius: float, scene_pos: Vector3 = Vector3.INF) -> Vector2:
	var xz := desired_xz
	var step_dir := fwd2 if (scene_pos.is_finite() and (desired_xz - Vector2(scene_pos.x, scene_pos.z)).dot(fwd2) >= 0.0) else -fwd2
	for _attempt in range(12):
		var clash := false
		for u in _staged:
			if u.body == null or not is_instance_valid(u.body):
				continue
			var up := Vector2(u.body.position.x, u.body.position.z)
			if xz.distance_to(up) < radius + u.half_len + 1.5:
				xz += step_dir * 5.5
				clash = true
				break
		if not clash and _conflicts_with_fireground_corridors(xz, radius, scene_pos):
			xz += step_dir * 6.0
			clash = true
		if not clash:
			break
	return xz


func _remove_staged_matching(pred: Callable) -> void:
	var kept_u: Array[FleetUnit] = []
	var kept_n: Array[Node3D] = []
	for u in _staged:
		if bool(pred.call(u)):
			_dispose_unit(u)
		elif u.body != null and is_instance_valid(u.body):
			kept_u.append(u)
			kept_n.append(u.body)
	_staged = kept_u
	staged_units = kept_n


func _dispose_unit(u: FleetUnit, immediate: bool = false) -> void:
	if u.body != null and is_instance_valid(u.body):
		if u.body.get_parent() != null:
			u.body.get_parent().remove_child(u.body)
		if immediate:
			u.body.free()
		else:
			u.body.queue_free()
	u.body = null
	u.visual_root = null
	u.collider = null
	u.wheel_nodes.clear()
	u.strobe_red_meshes.clear()
	u.strobe_blue_meshes.clear()
	u.strobe_amber_meshes.clear()
	u.arrow_segs.clear()
	u.all_geoms.clear()
	u.strobe_light_a = null
	u.strobe_light_b = null
	u.boom_node = null
	u.turntable_node = null


func _ensure_containers() -> void:
	if _patrol_root == null or not is_instance_valid(_patrol_root):
		_patrol_root = Node3D.new()
		_patrol_root.name = "Ambient_Portland_Civic_Patrols"
		add_child(_patrol_root)
	if _staged_root == null or not is_instance_valid(_staged_root):
		_staged_root = Node3D.new()
		_staged_root.name = "Staged_MultiAgency_Support"
		add_child(_staged_root)


func _ensure_shared_materials() -> void:
	if _mat_strobe_red_off == null:
		_mat_strobe_red_off = _make_strobe_mat(Color(0.28, 0.03, 0.03), Color.BLACK, 0.0)
		_mat_strobe_red_on = _make_strobe_mat(Color(1.0, 0.14, 0.10), Color(1.0, 0.06, 0.04), 9.0)
		_mat_strobe_blue_off = _make_strobe_mat(Color(0.03, 0.08, 0.28), Color.BLACK, 0.0)
		_mat_strobe_blue_on = _make_strobe_mat(Color(0.14, 0.48, 1.0), Color(0.08, 0.38, 1.0), 9.5)
		_mat_strobe_amber_off = _make_strobe_mat(Color(0.32, 0.18, 0.02), Color.BLACK, 0.0)
		_mat_strobe_amber_on = _make_strobe_mat(Color(1.0, 0.64, 0.06), Color(1.0, 0.56, 0.03), 8.5)
		_mat_arrow_off = _make_strobe_mat(Color(0.18, 0.12, 0.02), Color.BLACK, 0.0)
		_mat_arrow_on = _make_strobe_mat(Color(1.0, 0.68, 0.04), Color(1.0, 0.60, 0.02), 9.5)


func _make_strobe_mat(albedo: Color, glow: Color, energy: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = albedo
	m.roughness = 0.16
	m.metallic = 0.05
	if energy > 0.0:
		m.emission_enabled = true
		m.emission = glow
		m.emission_energy_multiplier = energy
	return m


func _get_solid_mat(key: String, col: Color, rough: float, metal: float) -> StandardMaterial3D:
	if _shared_mats.has(key):
		return _shared_mats[key] as StandardMaterial3D
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	_shared_mats[key] = m
	return m


func _get_wheel_mesh(key: String, radius: float, width: float) -> CylinderMesh:
	if _shared_meshes.has(key):
		return _shared_meshes[key] as CylinderMesh
	var cm := CylinderMesh.new()
	cm.top_radius = radius
	cm.bottom_radius = radius
	cm.height = width
	cm.radial_segments = 16
	cm.rings = 1
	_shared_meshes[key] = cm
	return cm


func _make_box_mi(node_name: String, size: Vector3, mat: Material) -> MeshInstance3D:
	var key := "box_%.3f_%.3f_%.3f" % [size.x, size.y, size.z]
	var bm: BoxMesh
	if _shared_meshes.has(key):
		bm = _shared_meshes[key] as BoxMesh
	else:
		bm = BoxMesh.new()
		bm.size = size
		_shared_meshes[key] = bm
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = bm
	mi.material_override = mat
	return mi


# --- Introspection Helpers ---

func get_patrol_count() -> int:
	return _patrols.size()


func get_staged_count() -> int:
	return _staged.size()


func get_active_pge_truck() -> Node3D:
	for u in _staged:
		if u.role == "pge_response" and u.body != null and is_instance_valid(u.body):
			return u.body
	return null


func get_pge_boom_elevation_deg() -> float:
	for u in _staged:
		if u.role == "pge_response" and is_instance_valid(u.boom_node):
			return absf(rad_to_deg(u.boom_node.rotation.x))
	return 0.0


func get_patrol_summary() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for u in _patrols:
		if u.body == null or not is_instance_valid(u.body):
			continue
		out.append({
			"id": u.unit_id,
			"kind": u.kind,
			"corridor": u.lane.corridor_id if u.lane != null else "",
			"pos": u.body.position,
			"speed_mps": u.cur_speed,
			"is_parked": u.is_parked,
			"visible": u.body.visible,
			"collision_layer": u.body.collision_layer,
			"wheel_count": u.wheel_nodes.size(),
			"wheel_radius": u.wheel_radius,
			"wheel_total_spin_rad": u.wheel_total_spin_rad,
			"used_fallback": u.used_fallback,
		})
	return out


func get_staged_summary() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for u in _staged:
		if u.body == null or not is_instance_valid(u.body):
			continue
		var boom_deg := absf(rad_to_deg(u.boom_node.rotation.x)) if is_instance_valid(u.boom_node) else 0.0
		out.append({
			"id": u.unit_id,
			"kind": u.kind,
			"role": u.role,
			"call_type": u.call_type,
			"pos": u.body.position,
			"strobes_active": u.strobes_active,
			"strobe_mode": u.strobe_mode,
			"arrow_board_active": u.arrow_board_active,
			"boom_elevation_deg": boom_deg,
			"pge_arrived_emitted": u.pge_arrived_emitted,
			"collision_layer": u.body.collision_layer,
		})
	return out


# --- Clean Teardown & Zero-RID-Leak _exit_tree() ---

func _teardown_runtime_state(immediate: bool = false) -> void:
	for u in _patrols:
		_dispose_unit(u, immediate)
	_patrols.clear()
	patrol_units.clear()

	for u in _staged:
		_dispose_unit(u, immediate)
	_staged.clear()
	staged_units.clear()

	if _patrol_root != null and is_instance_valid(_patrol_root):
		if _patrol_root.get_parent() != null:
			_patrol_root.get_parent().remove_child(_patrol_root)
		if immediate:
			_patrol_root.free()
		else:
			_patrol_root.queue_free()
	_patrol_root = null

	if _staged_root != null and is_instance_valid(_staged_root):
		if _staged_root.get_parent() != null:
			_staged_root.get_parent().remove_child(_staged_root)
		if immediate:
			_staged_root.free()
		else:
			_staged_root.queue_free()
	_staged_root = null

	_lanes.clear()
	_lane_order.clear()
	_clear_zones.clear()
	_is_setup = false


func _exit_tree() -> void:
	# Release all tracked patrol/staged units, cached scenes, meshes & materials so ZERO RIDs leak!
	_teardown_runtime_state(true)
	_scene_cache.clear()
	_shared_mats.clear()
	_shared_meshes.clear()
	_mat_strobe_red_off = null
	_mat_strobe_red_on = null
	_mat_strobe_blue_off = null
	_mat_strobe_blue_on = null
	_mat_strobe_amber_off = null
	_mat_strobe_amber_on = null
	_mat_arrow_off = null
	_mat_arrow_on = null
	world_data = null
	weather_ctrl = null
	utility_grid = null
	_engine9_ref = null
	_c4_fleet_ref = null
	_siblings_scanned = false
