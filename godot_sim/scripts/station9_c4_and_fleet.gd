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

const GLB_CHIEF_C4 := "res://assets_v4/v11_chief_c4_truck.glb"
const GLB_CHIEF_C4_TRAY := "res://assets_v4/v11_chief_c4_tray.glb"
const GLB_AMR_AMBULANCE := "res://assets_v4/v11_amr_ambulance.glb"
const GLB_PPB_INTERCEPTOR := "res://assets_v4/v10_veh_ppb_interceptor.glb"

const LAYER_VEHICLE := 4        # Physics Layer 3 (bit 4 = solid vehicles, same as Engine 9 & Traffic!)
const C4_PARK_XZ := Vector2(-23.2, -10.55)
const C4_PARK_YAW := PI * 0.5   # Facing west (-X) toward Chavez Blvd, parallel to Engine 9
const TRAY_STOWED_POS := Vector3(0.0, 0.782, 1.79)
const TRAY_SLIDE_M := 1.45
const TRAY_SLIDE_SPEED := 1.42  # m/s (~1.02s full slide)
const INTERACT_REACH_M := 3.6
const C4_TRUCK_VIS_END := 180.0
const C4_TRAY_VIS_END := 45.0   # Small Scott / medical / whiteboard items

## Dispatch agency code -> unit kind (Engine 9 "E9" is the player's rig, so it is never spawned here)
const AGENCY_UNIT_KIND := {"C4": "c4", "AMR": "amr", "PPB": "ppb"}

## Usual response per call type, used when the call lists no agencies (matches DispatchManager)
const DEFAULT_AGENCIES := {
	"medical":           ["AMR"],
	"medical_overdose":  ["AMR", "PPB"],
	"overdose":          ["AMR", "PPB"],
	"mvc":               ["AMR", "PPB"],
	"car_fire":          ["PPB"],
	"car_into_building": ["C4", "AMR", "PPB"],
	"gas_leak":          ["C4", "PPB"],
	"structure_fire":    ["C4", "AMR"],
	"commercial_fire":   ["C4", "AMR", "PPB"],
}

## Parking spot per unit around the scene: [along_m, side_m, yaw_offset_deg]
const UNIT_STAGING_DEFAULT := {
	"c4":  [-17.5, -5.2, 165.0],   # Command post angled w/ rear whiteboard facing the incident
	"amr": [16.5, 5.2, -12.0],
	"ppb": [-27.5, 2.5, 30.0],
}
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
	var tray_open: bool = false
	var tray_frac: float = 0.0   # 0.0 stowed .. 1.0 extended 1.45m rearward


class FlasherRig:
	var unit_type: String = ""   # "c4" | "amr" | "ppb"
	var light_a: OmniLight3D
	var light_b: OmniLight3D
	var phase_off: float = 0.0
	var active: bool = true


class BeamRig:
	var flasher: FlasherRig        # On / standby follows the unit's emergency lights
	var mesh_node: MeshInstance3D
	var mat: ShaderMaterial
	var fill: OmniLight3D          # Existing headlight fill (responding units only)
	var level: float = 0.0
	var sent_level: float = -1.0
	var sent_wet: float = -1.0


# --- Public State ---
var world_data: WorldData
var engine9: Engine9Controller
var audio_mgr: SimAudioManager
var weather_ctrl: WeatherLightingController   # Optional override; otherwise Engine 9's controller is used
var donning_ctrl: Node   # Optional TurnoutDonningController reference (untyped by class_name so it parses pre-rescan!)

var station9_c4_root: Node3D
var c4_tray_open: bool = false
var c4_tray_frac: float = 0.0
var active_responding_units: Array[Node3D] = []

# --- Internals ---
var _is_setup: bool = false
var _z0: float = 48.60
var _station_c4: CommandRigState
var _scene_c4_rigs: Array[CommandRigState] = []
var _flashers: Array[FlasherRig] = []
var _flash_t: float = 0.0
var _responding_root: Node3D
var _beams: Array[BeamRig] = []
var _beam_shader: Shader
var _beam_meshes: Dictionary = {}   # Unit kind -> shared ArrayMesh

var _sfx_player: AudioStreamPlayer
var _wav_tray_slide: AudioStreamWAV
var _wav_scba_swap: AudioStreamWAV


func _ready() -> void:
	name = "Station9_C4_And_Fleet"


func setup(wd: WorldData, engine9_ref: Engine9Controller = null, audio_ref: SimAudioManager = null) -> void:
	if _is_setup:
		return
	_is_setup = true
	world_data = wd
	engine9 = engine9_ref
	audio_mgr = audio_ref
	if wd:
		_z0 = wd.st9_z0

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

## Unit kinds to spawn, one of each at most. A non-empty `agencies` list is followed exactly.
func _resolve_responding_kinds(ctype: String, agencies: Array) -> Array[String]:
	var codes: Array = agencies if not agencies.is_empty() else DEFAULT_AGENCIES.get(ctype, ["C4", "AMR"])
	var kinds: Array[String] = []
	for code in codes:
		var kind: String = AGENCY_UNIT_KIND.get(str(code).strip_edges().to_upper(), "")
		if kind != "" and not kinds.has(kind):
			kinds.append(kind)
	return kinds


func spawn_responding_units(call_type: String, scene_pos: Vector3, road_dir: Vector3 = Vector3.FORWARD, agencies: Array = []) -> Array[Node3D]:
	## Spawns authentic Portland multi-agency responding fleet staged cleanly near `scene_pos`
	## along `road_dir`, snapped to USGS DEM ground with Layer-3 Jolt colliders & live LED strobes!
	clear_responding_units()

	var fwd := Vector3(road_dir.x, 0.0, road_dir.z)
	if fwd.length_squared() < 1e-4:
		fwd = Vector3.FORWARD
	else:
		fwd = fwd.normalized()
	var right := Vector3(-fwd.z, 0.0, fwd.x)  # Right-hand perpendicular on XZ
	var base_yaw := atan2(-fwd.x, -fwd.z)

	var ctype := call_type.to_lower().strip_edges()
	var layout: Dictionary = UNIT_STAGING.get(ctype, {})
	var plan: Array = []  # Each entry: [unit_kind, along_m, side_m, yaw_offset_deg]
	for kind: String in _resolve_responding_kinds(ctype, agencies):
		plan.append([kind] + (layout.get(kind, UNIT_STAGING_DEFAULT[kind]) as Array))

	var spawned: Array[Node3D] = []
	for idx in range(plan.size()):
		var spec: Array = plan[idx]
		var kind: String = spec[0]
		var along_m: float = float(spec[1])
		var side_m: float = float(spec[2])
		var yaw_off: float = deg_to_rad(float(spec[3]))

		var xz := Vector2(scene_pos.x, scene_pos.z) + Vector2(fwd.x, fwd.z) * along_m + Vector2(right.x, right.z) * side_m
		var gy := _sample_ground_y(xz.x, xz.y)
		var pos := Vector3(xz.x, gy, xz.y)
		var yaw := base_yaw + yaw_off
		var unit: Node3D = null

		match kind:
			"amr":
				unit = _spawn_amr_unit("Scene_AMR_%d" % idx, pos, yaw)
			"ppb":
				unit = _spawn_ppb_unit("Scene_PPB_%d" % idx, pos, yaw)
			"c4":
				var st := _build_chief_c4_rig("scene_%d" % idx, _responding_root, pos, yaw, true, true)
				_scene_c4_rigs.append(st)
				unit = st.root

		if unit:
			_align_to_terrain_slope(unit, xz.x, xz.y, yaw)
			unit.set_meta("unit_kind", kind)
			unit.set_meta("call_type", ctype)
			active_responding_units.append(unit)
			spawned.append(unit)

	return spawned


func clear_responding_units() -> void:
	for u in active_responding_units:
		if is_instance_valid(u):
			u.queue_free()
	active_responding_units.clear()
	_scene_c4_rigs.clear()
	# Prune flashers belonging to freed responding units (keep Station 9 Chief C4!)
	var kept: Array[FlasherRig] = []
	for fl in _flashers:
		if is_instance_valid(fl.light_a) and _station_c4 and fl.light_a.get_parent() == _station_c4.root:
			kept.append(fl)
	_flashers = kept
	_beams = _beams.filter(func(bm: BeamRig) -> bool: return kept.has(bm.flasher))


func despawn_scene_units() -> void:
	## Alias for `clear_responding_units()`.
	clear_responding_units()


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
# 3. PER-FRAME ANIMATION (SLIDE-OUT TRAY & LED EMERGENCY LIGHTBAR FLASHERS)
# =============================================================================

func _process(delta: float) -> void:
	var dt := clampf(delta, 0.0001, 0.05)
	step_tray_animation(dt)
	_update_emergency_flashers(dt)
	_update_beams(dt)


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
		if st == _station_c4:
			c4_tray_frac = st.tray_frac


func _update_emergency_flashers(delta: float) -> void:
	_flash_t += delta
	for fl in _flashers:
		if not is_instance_valid(fl.light_a) or not is_instance_valid(fl.light_b):
			continue
		if not fl.active:
			fl.light_a.light_energy = 0.0
			fl.light_b.light_energy = 0.0
			continue
		# Authentic Whelen double-flash alternating emergency strobe pattern!
		var cyc := fposmod(_flash_t * 2.6 + fl.phase_off, 1.0)
		var a_on := (cyc < 0.14) or (cyc > 0.22 and cyc < 0.36)
		var b_on := (cyc > 0.50 and cyc < 0.64) or (cyc > 0.72 and cyc < 0.86)
		fl.light_a.light_energy = 5.5 if a_on else 0.15
		fl.light_b.light_energy = 5.5 if b_on else 0.15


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
		bm.mesh_node.visible = bm.level > 0.01
		bm.mat.set_shader_parameter("output_level", bm.level)
		bm.mat.set_shader_parameter("wetness", drive.y)
		if is_instance_valid(bm.fill):
			bm.fill.light_energy = 2.6 * (1.0 + 0.40 * bm.level)


# =============================================================================
# 4. HELPERS (GLB LOADING, COLLIDERS, LIGHTS, TERRAIN SNAPPING, AUDIO)
# =============================================================================

func _attach_emergency_lights(root: Node3D, kind: String, bar_pos: Vector3, head_pos: Vector3, active: bool) -> void:
	var fl := FlasherRig.new()
	fl.unit_type = kind
	fl.phase_off = float(_flashers.size()) * 0.31
	fl.active = active

	var col_a := Color(1.0, 0.08, 0.06)
	var col_b := Color(0.12, 0.42, 1.0) if kind == "ppb" else Color(1.0, 0.96, 0.90)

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

	fl.light_a = la
	fl.light_b = lb
	_flashers.append(fl)
	_attach_beams(root, kind, fl, hl)


func _attach_beams(root: Node3D, kind: String, fl: FlasherRig, fill: OmniLight3D) -> void:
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
	bm.fill = fill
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
	var sb := StaticBody3D.new()
	sb.name = body_name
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


func _align_to_terrain_slope(node: Node3D, gx: float, gz: float, yaw_rad: float) -> void:
	if world_data == null:
		node.rotation = Vector3(0.0, yaw_rad, 0.0)
		return
	var up := world_data.sample_normal(gx, gz, 2.5)
	if up.y < 0.7:
		up = Vector3.UP
	var fwd_flat := Vector3(-sin(yaw_rad), 0.0, -cos(yaw_rad))
	var right := fwd_flat.cross(up).normalized()
	if right.length_squared() < 1e-4:
		node.rotation = Vector3(0.0, yaw_rad, 0.0)
		return
	var fwd := up.cross(right).normalized()
	node.basis = Basis(right, up, -fwd).orthonormalized()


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
