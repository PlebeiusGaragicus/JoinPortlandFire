class_name Station9LivingInterior
extends Node3D
## V10-I PORTLAND FIRE STATION 9 — AAA LIVING INTERIOR & OFF-DUTY CREW PROPS
## Populates Station 9's real Floor 1 & Floor 2 living wing rooms with bespoke Blender 5.3
## PBR furniture GLBs, procedural accent fixtures (rolling chairs, coffee table, kitchen island
## w/ coffee pot, nightstands, floor & bedside reading lamps), Layer-5 solid colliders,
## distance culling, and 2 warm shadowless ceiling lights.
##
## OPT-7: what the street sees through the glazed Watch Office and west Dayroom is always in the scene. The other rooms
## are switched off for street-level cameras outside the station walls (see _update_rooms).
##
## V12 lived-in layer (6 draw calls in total, no shadow casters, no extra lights):
##   - Bay 1 & 2 fluorescent tube fixtures that dim and turn red while the BOEC alarm runs
##   - Bay status board with a live turnout timer, redrawn into one ImageTexture
##   - Floor 1 drip coffee station with steam, set dining table, newspaper and framed 1912 firehouse blueprint
##   - Floor 2 personal locker bank and bedside belongings
##
## Usage in main.gd (after world_data is loaded):
##   var st9_interior := Station9LivingInterior.new()
##   add_child(st9_interior)
##   st9_interior.setup(world_data)
##   nodes_st9_f2.append(st9_interior.floor2_root)  # optional: hide F2 props with Floor 2 toggle

const DIR := "res://assets_v4/"
# V15B_06 / V15C_06 apron draw-call cut: tighten interior prop + bunk + furniture cull to 28 m
# (with a smooth 4 m dither margin). Everything Station 9 lives on — hero GLBs, bunks, dining,
# lockers, placards, reading lamps — vanishes once the camera is driving out on Chavez, while
# staying 100% rich the moment a firefighter walks through the apparatus bay door.
const VIS_END := 28.0
const VIS_MARGIN := 4.0
const ROOM_VIS_END := 24.0       # Rooms away from the street front
const ROOM_VIS_MARGIN := 1.0
const DETAIL_VIS_END := 16.0     # Parts a few centimetres across
const STEAM_VIS_END := 20.0
const STEAM_VIS_MARGIN := 2.5
# V15B_06 / V15C_06 interior-light fade: begin at 18 m, 8 m length. Outside Chavez lanes the four
# interior OmniLight3Ds (warm ceilings, bay fluorescent fill, reading lamps, alarm twins) cost nothing.
const INT_LIGHT_FADE_BEGIN := 18.0
const INT_LIGHT_FADE_LENGTH := 8.0
const LAYER_WORLD := 1
const COLLISION_PROPS := 16  # Physics Layer 5 (bit 16), shared with lockers & bay gear
const ALARM_AUTO_DIM_SEC := 18.0

# Outer walls of station9_v4_pbr.glb. X and Z are world coordinates, Y is relative to st9_z0
const WING_BOX := AABB(Vector3(-25.48, -1.0, -0.94), Vector3(28.84, 8.5, 9.38))    # Watch Office to gym, both floors
const BAYS_BOX := AABB(Vector3(-17.69, -1.0, -13.97), Vector3(21.05, 8.5, 13.03))  # Apparatus Bays 1 & 2
const STREET_EYE_MAX_Y := 4.0    # Higher cameras look down into Floor 2 or an opened roof: everything stays on
const ROOM_PEEK_M := 12.0        # Closer than this a room shows through its own windows
const PROBE_SETTLE_FRAMES := 45  # The interior probe captures once, over several frames, after it first comes into view
# Same coordinates. Room -> [floor, box]
const ROOMS := {
	"F1_Hall": [1, AABB(Vector3(-17.5, 0.0, -0.9), Vector3(6.9, 4.0, 9.3))],
	"F1_East": [1, AABB(Vector3(-10.6, 0.0, -0.9), Vector3(13.9, 4.0, 9.3))],
	"F2_DayroomTable": [2, AABB(Vector3(-21.3, 4.1, 3.1), Vector3(0.9, 0.7, 1.5))],
	"F2_Galley": [2, AABB(Vector3(-19.2, 4.1, -0.9), Vector3(10.0, 3.2, 9.3))],
	"F2_Dorm": [2, AABB(Vector3(-9.2, 4.1, -0.9), Vector3(12.5, 3.2, 9.3))],
}

# Exact Station 9 slab elevations relative to world_data.st9_z0 (~48.60 m)
const FLOOR1_Y := 0.16
const FLOOR2_Y := 4.19
const NORTH_WALL_Z := -13.53   # Bay 2 brick, faces +Z (same as PFRStation9Gear)

# V12 props, measured from station9_v4_pbr.glb (Y relative to st9_z0)
const TRUSS_BOTTOM_Y := 5.98
const TUBE_TRUSS_X: Array[float] = [-15.0, -11.2, -7.4, -3.6]
const TUBE_LANE_Z: Array[float] = [-3.35, -9.10]     # Bay 1, Bay 2: opposite side from the exhaust rails
const BAY_SOUTH_WALL_Z := -1.24                      # faces -Z
const HALL_NORTH_WALL_Z := -0.88                     # other side of the same wall, faces +Z
const BAY_BOARD_POS := Vector3(-1.75, 2.95, BAY_SOUTH_WALL_Z)
const BAY_BOARD_SIZE := Vector2(1.92, 0.96)
const BAY_BOARD_PX := Vector2i(480, 240)
const COUNTER_TOP_Y := 1.10                          # Floor 1 stainless back counter
const LONG_TABLE_TOP_Y := 0.98                       # Floor 1 oak table, X -22.4..-18.0, Z 5.475..6.725
const TURNOUT_GOAL_SEC := 80                         # NFPA 1710 turnout goal for fire calls (legacy alias)
const TURNOUT_GOAL_FIRE_SEC := 80                    # NFPA 1710 turnout benchmark: Fire / Rescue / HazMat
const TURNOUT_GOAL_EMS_SEC := 60                     # NFPA 1710 turnout benchmark: EMS / Medical
const TURNOUT_MAX_SEC := 600
const SHIFTS: Array[String] = ["A", "B", "C"]

# PF&R Night-Vision Station Alerting Ramp (classic red -> warm amber ~2200K at night so crew night-vision stays sharp)
const ALARM_SOFT_START_SEC := 1.25
const ALARM_RED_HOLD_SEC := 4.8
const ALARM_AMBER_RAMP_END_SEC := 13.0
const ALARM_COLOR_RED := Color(1.0, 0.08, 0.04)
const ALARM_COLOR_AMBER := Color(1.0, 0.56, 0.16)

# 4 Floor 2 East Dormitory Bunks (all cleanly inside DORM bounds, clear of stairwell X > +0.5 & brass pole (1.5, -2.03))
const DORM_BUNK_SPECS: Array[Dictionary] = [
	{
		"id": 1,
		"label": "BUNK 1 — ENG. COLE (DRIVER)",
		"crew": "ENG. COLE",
		"role": "driver",
		"bed_pos": Vector3(-7.20, FLOOR2_Y, 6.10),
		"bed_yaw": 0.0,
		"nightstand_pos": Vector3(-7.95, FLOOR2_Y, 7.35),
		"stand_pos": Vector3(-5.55, FLOOR2_Y, 6.10),
	},
	{
		"id": 2,
		"label": "BUNK 2 — CAPT. LINDHOLM (OFFICER)",
		"crew": "CAPT. LINDHOLM",
		"role": "officer",
		"bed_pos": Vector3(-7.20, FLOOR2_Y, 1.10),
		"bed_yaw": 0.0,
		"nightstand_pos": Vector3(-7.95, FLOOR2_Y, 0.05),
		"stand_pos": Vector3(-5.55, FLOOR2_Y, 1.10),
	},
	{
		"id": 3,
		"label": "BUNK 3 — FF REYES (NOZZLE)",
		"crew": "FF REYES",
		"role": "nozzle",
		"bed_pos": Vector3(-1.72, FLOOR2_Y, 2.90),
		"bed_yaw": 0.0,
		"nightstand_pos": Vector3(-0.22, FLOOR2_Y, 2.90),
		"stand_pos": Vector3(-1.72, FLOOR2_Y, 4.10),
	},
	{
		"id": 4,
		"label": "BUNK 4 — FF BROOKS (HYDRANT)",
		"crew": "FF BROOKS",
		"role": "hydrant",
		"bed_pos": Vector3(-2.25, FLOOR2_Y, 7.25),
		"bed_yaw": 0.0,
		"nightstand_pos": Vector3(-0.70, FLOOR2_Y, 7.25),
		"stand_pos": Vector3(-2.90, FLOOR2_Y, 6.00),
	},
]

var floor1_root: Node3D
var floor2_root: Node3D
var interior_lights: Array[OmniLight3D] = []
var alarm_light: OmniLight3D
var bay_alarm_light: OmniLight3D
var alarm_bars: Array[Node3D] = []
var status_board_node: Node3D
var placed_count: int = 0
var collider_count: int = 0

var _z0: float = 48.60
var _is_setup: bool = false
var _body_f1: StaticBody3D
var _body_f2: StaticBody3D
var _scene_cache: Dictionary = {}
var _rooms: Dictionary = {}            # ROOMS key -> Node3D under its floor root
var _probe: ReflectionProbe
var _probe_frames: int = 0

# Live BOEC Station Alerting state
var _alarm_active: bool = false
var _alarm_elapsed: float = 0.0
var _alarm_night_mode: bool = false
var _alarm_amber_blend: float = 0.0
var _alarm_ramp_phase: String = "idle"
var _night_override: int = -1          # -1 = auto from weather_ctrl, 0 = force day, 1 = force night
var _interior_light_bases: Array[Dictionary] = []
var _weather_ctrl: Node = null
var _dispatch_mgr: Node = null
var _pfr_gear: Node = null


## Runs every frame after the cameras have moved. Separate from this node's own _process, which sleeps between alarms.
class RoomGate extends Node:
	var update: Callable

	func _init(on_frame: Callable) -> void:
		name = "RoomGate"
		process_priority = 100
		update = on_frame

	func _process(_delta: float) -> void:
		update.call()


# Anchors & live UI displays
var _bunk_beds: Array[Dictionary] = []
var _interactive_props: Array[Dictionary] = []
var _coffee_steam_emitters: Array[CPUParticles3D] = []
var _status_e9_lbl: Label3D
var _status_c4_lbl: Label3D
var _status_call_lbl: Label3D
var _status_e9: String = "IN QUARTERS"
var _status_c4: String = "IN QUARTERS"
var _status_call: String = "STANDBY — NO ACTIVE DISPATCH"

# V12 bay status board, turnout timer & tube fixtures
var _tube_mat: ShaderMaterial
var _board_img: Image
var _board_tex: ImageTexture
var _turnout_running: bool = false
var _turnout_sec: float = 0.0
var _turnout_shown: int = -1
var _turnout_goal_sec: int = TURNOUT_GOAL_FIRE_SEC
var _turnout_is_ems: bool = false
var _turnout_completed_sec: float = -1.0
var _status_m9: String = "IN QUARTERS"

# Shared procedural accent PBR materials
var _mat_oak: StandardMaterial3D
var _mat_oak_dark: StandardMaterial3D
var _mat_steel: StandardMaterial3D
var _mat_stainless: StandardMaterial3D
var _mat_brass: StandardMaterial3D
var _mat_leather: StandardMaterial3D
var _mat_red: StandardMaterial3D
var _mat_ceramic: StandardMaterial3D
var _mat_coffee: StandardMaterial3D
var _mat_lamp_shade: StandardMaterial3D
var _mat_alarm_housing: StandardMaterial3D
var _mat_alarm_led: StandardMaterial3D
var _mat_wool_blanket: StandardMaterial3D
var _mat_wool_stripe: StandardMaterial3D
var _mat_clock_body: StandardMaterial3D
var _mat_clock_led: StandardMaterial3D
var _mat_board_frame: StandardMaterial3D
var _mat_board_glass: StandardMaterial3D
var _mat_namecard_bg: StandardMaterial3D


func setup(wd: WorldData) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "Station9_LivingInterior"
	set_process(false)  # Zero idle CPU cost until trigger_station_alarm(true) activates
	if wd:
		_z0 = wd.st9_z0

	_make_materials()

	floor1_root = Node3D.new()
	floor1_root.name = "Station9_Living_Floor1"
	add_child(floor1_root)

	floor2_root = Node3D.new()
	floor2_root.name = "Station9_Living_Floor2"
	add_child(floor2_root)

	for key: String in ROOMS:
		var room := Node3D.new()
		room.name = "Room_" + key
		(floor1_root if ROOMS[key][0] == 1 else floor2_root).add_child(room)
		_rooms[key] = room

	_body_f1 = StaticBody3D.new()
	_body_f1.name = "Station9_LivingF1_Solid_Layer5"
	_body_f1.collision_layer = COLLISION_PROPS
	_body_f1.collision_mask = 0
	floor1_root.add_child(_body_f1)

	_body_f2 = StaticBody3D.new()
	_body_f2.name = "Station9_LivingF2_Solid_Layer5"
	_body_f2.collision_layer = COLLISION_PROPS
	_body_f2.collision_mask = 0
	floor2_root.add_child(_body_f2)

	# --- FLOOR 1 LIVING WING (y = z0 + 0.16) ---
	_populate_floor1_watch_office()
	_populate_floor1_gym()
	_populate_floor1_lounge_and_dining()

	# --- FLOOR 2 CREW QUARTERS (y = z0 + 4.19; east stairwell X > +0.5 & brass pole (1.5,-2.03) 100% clear) ---
	_populate_floor2_west_dayroom()
	_populate_floor2_center_kitchen_dining()
	_populate_floor2_east_dormitory()

	# --- BOEC RED STATION ALERTING LIGHT BARS + SHADOWLESS RED ALARM LIGHT (IDLE = OFF) ---
	_add_boec_station_alerting_system()

	# --- V12 LIVED-IN LAYER (6 draw calls, no shadow casters) ---
	_add_bay_tube_fixtures()
	_add_bay_status_board()
	_add_floor1_lived_in_props()
	_add_printed_matter()
	_add_floor2_lived_in_props()

	# --- 2 WARM SHADOWLESS INTERIOR CEILING LIGHTS (distance-faded cleanly at 75 m) ---
	_add_warm_ceiling_lights()
	_add_interior_reflection_probe_and_ceiling_seal()
	for key: String in _rooms:
		_tighten_room(_rooms[key])
	add_child(RoomGate.new(_update_rooms))

	print("[Station9 Living Interior] Placed %d hero GLBs | %d Layer-5 colliders | %d warm ceiling lights | %d BOEC alarm bars | %d bunks (culled @ %.0fm)" % [
		placed_count, collider_count, interior_lights.size(), alarm_bars.size(), _bunk_beds.size(), VIS_END
	])


## Switches the rooms in ROOMS for the active camera: on inside the station, near their own windows and from above,
## off for a camera at street level elsewhere. Only the room nodes are touched, so the HUD's Floor 2 layer toggle on
## floor2_root keeps working.
func _update_rooms() -> void:
	if _probe == null:
		return
	var cam := get_viewport().get_camera_3d()
	if _probe_frames < PROBE_SETTLE_FRAMES:      # The interior reflections must be captured with the furniture in place
		if cam != null and _probe.is_visible_in_tree() and cam.is_position_in_frustum(_probe.global_position):
			_probe_frames += 1
		return
	var eye := cam.global_position - Vector3(0.0, _z0, 0.0) if cam != null else Vector3.ZERO
	var all_on := cam == null or eye.y > STREET_EYE_MAX_Y or WING_BOX.has_point(eye) or BAYS_BOX.has_point(eye)
	for key: String in _rooms:
		var box: AABB = ROOMS[key][1]
		(_rooms[key] as Node3D).visible = all_on or eye.distance_to(eye.clamp(box.position, box.end)) < ROOM_PEEK_M


func _tighten_room(node: Node) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		if gi.visibility_range_end > ROOM_VIS_END:
			gi.visibility_range_end = ROOM_VIS_END
			gi.visibility_range_end_margin = ROOM_VIS_MARGIN
	for c in node.get_children():
		_tighten_room(c)


func _process(delta: float) -> void:
	if _turnout_running:
		if is_instance_valid(_dispatch_mgr) and _dispatch_mgr.has_method("is_turnout_running") and _dispatch_mgr.has_method("get_turnout_elapsed_s"):
			if bool(_dispatch_mgr.call("is_turnout_running")):
				_turnout_sec = maxf(_turnout_sec, float(_dispatch_mgr.call("get_turnout_elapsed_s")))
			else:
				_turnout_sec += delta
		else:
			_turnout_sec += delta
		if _turnout_sec >= float(TURNOUT_MAX_SEC):
			_turnout_running = false
		if int(_turnout_sec) != _turnout_shown:
			_draw_turnout_timer()
			_push_board()
			_refresh_watch_office_call_label()
	if not _alarm_active:
		set_process(_turnout_running)
		return
	_alarm_elapsed += delta
	if _alarm_elapsed >= ALARM_AUTO_DIM_SEC:
		_set_alarm(false)                                     # The lights rest; the turnout clock keeps counting
		return

	# Smooth PF&R BOEC station alerting envelope: gentle soft-start + graceful final 2.5s fade-out
	var start_dur := ALARM_SOFT_START_SEC if _alarm_night_mode else 0.55
	var rise := smoothstep(0.0, start_dur, _alarm_elapsed)
	var tail := 1.0
	if _alarm_elapsed > ALARM_AUTO_DIM_SEC - 2.5:
		tail = clampf((ALARM_AUTO_DIM_SEC - _alarm_elapsed) / 2.5, 0.0, 1.0)
	var env := rise * tail

	# Classic firehouse night-vision protection: hold deep crimson red on initial tone-out,
	# then ramp smoothly from red -> warm amber (~2200K) so crew isn't blinded during turnout!
	var amber := 0.0
	if _alarm_night_mode:
		amber = smoothstep(ALARM_RED_HOLD_SEC, ALARM_AMBER_RAMP_END_SEC, _alarm_elapsed)
		if tail < 0.99:
			_alarm_ramp_phase = "cooldown"
		elif amber <= 0.01:
			_alarm_ramp_phase = "red_alert"
		elif amber < 0.98:
			_alarm_ramp_phase = "red_to_amber_ramp"
		else:
			_alarm_ramp_phase = "amber_turnout"
	else:
		_alarm_ramp_phase = "cooldown" if tail < 0.99 else "red_alert"
	_alarm_amber_blend = amber

	var alert_col := ALARM_COLOR_RED.lerp(ALARM_COLOR_AMBER, amber)
	var pulse_freq := lerpf(4.8, 2.2, amber) if _alarm_night_mode else 5.2
	var pulse_amp := lerpf(0.42, 0.14, amber) if _alarm_night_mode else 0.45
	var pulse := (1.0 - pulse_amp) + pulse_amp * sin(_alarm_elapsed * pulse_freq)
	var peak_energy := lerpf(2.35, 2.85, amber) if _alarm_night_mode else 3.2

	if _mat_alarm_led != null:
		_mat_alarm_led.albedo_color = alert_col
		_mat_alarm_led.emission = alert_col
		_mat_alarm_led.emission_energy_multiplier = lerpf(0.15, lerpf(4.6, 3.8, amber), pulse * env)
	if alarm_light != null and is_instance_valid(alarm_light):
		alarm_light.light_color = alert_col
		alarm_light.light_energy = peak_energy * pulse * env
	if bay_alarm_light != null and is_instance_valid(bay_alarm_light):
		bay_alarm_light.light_color = alert_col
		bay_alarm_light.light_energy = peak_energy * pulse * env
	if _tube_mat != null:
		_tube_mat.set_shader_parameter("alarm", env)
		_tube_mat.set_shader_parameter("pulse", pulse)
		_tube_mat.set_shader_parameter("amber_ramp", amber)
	_apply_interior_lights_alert_ramp(env, amber)
	if is_instance_valid(_pfr_gear) and _pfr_gear.has_method("set_locker_alert_mode"):
		_pfr_gear.call("set_locker_alert_mode", true, amber, pulse * env)


## Optional wiring hooks (also auto-discovered from sibling nodes on get_parent()).
func set_weather_controller(wx: Node) -> void:
	_weather_ctrl = wx


func set_dispatch_manager(dm: Node) -> void:
	_dispatch_mgr = dm
	_connect_dispatch_signals()


func set_pfr_gear(gear: Node) -> void:
	_pfr_gear = gear


## Explicitly sets the NFPA 1710 turnout benchmark category: true = 60s EMS, false = 80s Fire.
func set_turnout_call_category(is_ems: bool) -> void:
	_turnout_is_ems = is_ems
	_turnout_goal_sec = TURNOUT_GOAL_EMS_SEC if is_ems else TURNOUT_GOAL_FIRE_SEC
	_draw_board()
	_refresh_watch_office_call_label()


## Optional night-vision alert override: -1 = auto from weather_ctrl, 0 = day alert, 1 = night red->amber ramp.
func set_night_alert_override(mode: int) -> void:
	_night_override = clampi(mode, -1, 1)


func is_night_alert_mode() -> bool:
	if _night_override == 1:
		return true
	if _night_override == 0:
		return false
	_resolve_station_siblings()
	if is_instance_valid(_weather_ctrl):
		var nf: Variant = _weather_ctrl.get("night_factor")
		if nf != null and float(nf) >= 0.45:
			return true
		var tod: Variant = _weather_ctrl.get("time_of_day")
		if tod != null:
			var h := float(tod)
			return h < 6.5 or h >= 20.0
	return false


func _resolve_station_siblings() -> void:
	if is_instance_valid(_weather_ctrl) and is_instance_valid(_dispatch_mgr) and is_instance_valid(_pfr_gear):
		return
	var par := get_parent()
	if par == null:
		return
	if not is_instance_valid(_weather_ctrl):
		var wx: Variant = par.get("weather_ctrl")
		if wx is Node and is_instance_valid(wx):
			_weather_ctrl = wx as Node
	if not is_instance_valid(_dispatch_mgr):
		var dm: Variant = par.get("dispatch_mgr")
		if dm is Node and is_instance_valid(dm):
			_dispatch_mgr = dm as Node
	if not is_instance_valid(_pfr_gear):
		var pg: Variant = par.get("pfr_gear")
		if pg is Node and is_instance_valid(pg):
			_pfr_gear = pg as Node
		else:
			var pg_n := par.get_node_or_null("PFR_Station9_Gear")
			if pg_n != null:
				_pfr_gear = pg_n
	_connect_dispatch_signals()


func _connect_dispatch_signals() -> void:
	if not is_instance_valid(_dispatch_mgr):
		return
	if _dispatch_mgr.has_signal("turnout_completed") and not _dispatch_mgr.is_connected("turnout_completed", _on_dispatch_turnout_completed):
		_dispatch_mgr.connect("turnout_completed", _on_dispatch_turnout_completed)


func _on_dispatch_turnout_completed(seconds: float) -> void:
	_turnout_completed_sec = maxf(0.0, seconds)
	_turnout_sec = _turnout_completed_sec
	_turnout_running = false
	_draw_board()
	_refresh_watch_office_call_label()


func _detect_active_call_is_ems() -> bool:
	_resolve_station_siblings()
	if is_instance_valid(_dispatch_mgr):
		var c: Variant = _dispatch_mgr.get("active_call")
		if c is Dictionary and not (c as Dictionary).is_empty():
			var cd := c as Dictionary
			var ct := str(cd.get("call_type", "")).to_lower()
			var cat := str(cd.get("category", "")).to_lower()
			var grp := str(cd.get("group", "")).to_lower()
			if ct.begins_with("medical") or ct == "ems" or "medical" in cat or "overdose" in cat or grp == "medical":
				return true
			return false
	var up := _status_call.to_upper()
	return "MEDICAL" in up or "OVERDOSE" in up or "EMS" in up


func _apply_interior_lights_alert_ramp(env: float, amber: float) -> void:
	if _interior_light_bases.is_empty():
		return
	for rec: Dictionary in _interior_light_bases:
		var l := rec.get("light") as OmniLight3D
		if l == null or not is_instance_valid(l):
			continue
		var base_col := rec["color"] as Color
		var base_e := float(rec["energy"])
		if _alarm_night_mode:
			# Night-vision protection: dip harsh overhead glare into deep crimson on initial tone-out,
			# then smoothly ramp up to warm 2200K turnout amber so crew sees pole, boots & rig clearly!
			var target_col := ALARM_COLOR_RED.lerp(ALARM_COLOR_AMBER, amber)
			var energy_mult := lerpf(0.34, 0.90, amber)
			l.light_color = base_col.lerp(target_col, clampf(env * lerpf(0.72, 0.62, amber), 0.0, 1.0))
			l.light_energy = base_e * lerpf(1.0, energy_mult, env)
		else:
			# Daytime: keep Watch Office & Bay overhead illumination sharp with a subtle crimson alert cue
			l.light_color = base_col.lerp(ALARM_COLOR_RED, clampf(env * 0.22, 0.0, 1.0))
			l.light_energy = base_e


func _restore_interior_lights() -> void:
	for rec: Dictionary in _interior_light_bases:
		var l := rec.get("light") as OmniLight3D
		if l == null or not is_instance_valid(l):
			continue
		l.light_color = rec["color"] as Color
		l.light_energy = float(rec["energy"])


## Activates or clears the Portland Fire BOEC Station Alerting lights across Floor 1 & Floor 2.
## At night, ramps cleanly from night-vision crimson red -> warm amber so crew night-vision isn't blinded!
## Auto-dims after 18s; dedicated shadowless alarm OmniLight3Ds stay visible=false when idle (zero FPS cost).
## Also starts the NFPA 1710 turnout clock (60s EMS / 80s Fire) on the bay board; clearing stops and resets it.
func trigger_station_alarm(active: bool) -> void:
	_resolve_station_siblings()
	_turnout_running = active
	_turnout_sec = 0.0
	_turnout_completed_sec = -1.0
	if active:
		_turnout_is_ems = _detect_active_call_is_ems()
		_turnout_goal_sec = TURNOUT_GOAL_EMS_SEC if _turnout_is_ems else TURNOUT_GOAL_FIRE_SEC
	else:
		_turnout_is_ems = false
		_turnout_goal_sec = TURNOUT_GOAL_FIRE_SEC
	_set_alarm(active)
	_draw_board()
	_refresh_watch_office_call_label()


func _set_alarm(active: bool) -> void:
	_alarm_active = active
	_alarm_elapsed = 0.0
	_alarm_amber_blend = 0.0
	if active:
		_alarm_night_mode = is_night_alert_mode()
		_alarm_ramp_phase = "red_alert"
		if _mat_alarm_led != null:
			_mat_alarm_led.albedo_color = ALARM_COLOR_RED
			_mat_alarm_led.emission = ALARM_COLOR_RED
			_mat_alarm_led.emission_energy_multiplier = 1.4 if _alarm_night_mode else 4.6
		if alarm_light != null and is_instance_valid(alarm_light):
			alarm_light.light_color = ALARM_COLOR_RED
			alarm_light.light_energy = 0.45 if _alarm_night_mode else 3.0
			alarm_light.visible = true
		if bay_alarm_light != null and is_instance_valid(bay_alarm_light):
			bay_alarm_light.light_color = ALARM_COLOR_RED
			bay_alarm_light.light_energy = 0.45 if _alarm_night_mode else 3.0
			bay_alarm_light.visible = true
		if _tube_mat != null:
			_tube_mat.set_shader_parameter("alarm", 0.25 if _alarm_night_mode else 1.0)
			_tube_mat.set_shader_parameter("amber_ramp", 0.0)
		if is_instance_valid(_pfr_gear) and _pfr_gear.has_method("set_locker_alert_mode"):
			_pfr_gear.call("set_locker_alert_mode", true, 0.0, 0.55 if _alarm_night_mode else 1.0)
		set_process(true)
	else:
		_alarm_ramp_phase = "idle"
		if _mat_alarm_led != null:
			_mat_alarm_led.albedo_color = Color(0.28, 0.02, 0.02)
			_mat_alarm_led.emission = Color(1.0, 0.06, 0.03)
			_mat_alarm_led.emission_energy_multiplier = 0.15
		if alarm_light != null and is_instance_valid(alarm_light):
			alarm_light.light_color = ALARM_COLOR_RED
			alarm_light.light_energy = 0.0
			alarm_light.visible = false
		if bay_alarm_light != null and is_instance_valid(bay_alarm_light):
			bay_alarm_light.light_color = ALARM_COLOR_RED
			bay_alarm_light.light_energy = 0.0
			bay_alarm_light.visible = false
		if _tube_mat != null:
			_tube_mat.set_shader_parameter("alarm", 0.0)
			_tube_mat.set_shader_parameter("amber_ramp", 0.0)
		_restore_interior_lights()
		if is_instance_valid(_pfr_gear) and _pfr_gear.has_method("set_locker_alert_mode"):
			_pfr_gear.call("set_locker_alert_mode", false, 0.0, 0.0)
		set_process(_turnout_running)


func is_station_alarm_active() -> bool:
	return _alarm_active


## Seconds since the last dispatch tone, or -1 when no turnout is being timed.
func get_turnout_seconds() -> float:
	return _turnout_sec if _turnout_running else -1.0


## Active NFPA 1710 turnout benchmark in seconds (60 for EMS/Medical, 80 for Fire/Rescue).
func get_turnout_goal_seconds() -> int:
	return _turnout_goal_sec


## Final recorded turnout time after Engine 9 departs quarters, or -1.0 if none recorded for current call.
func get_last_turnout_seconds() -> float:
	return _turnout_completed_sec


## Live telemetry for Station 9 night-vision alert lighting ramp & NFPA 1710 turnout stopwatch.
func get_alert_lighting_state() -> Dictionary:
	var eval_sec := _turnout_completed_sec if _turnout_completed_sec >= 0.0 else (_turnout_sec if _turnout_running else -1.0)
	return {
		"alarm_active": _alarm_active,
		"alarm_elapsed_s": _alarm_elapsed,
		"night_mode": _alarm_night_mode if _alarm_active else is_night_alert_mode(),
		"ramp_phase": _alarm_ramp_phase,
		"amber_blend": _alarm_amber_blend,
		"turnout_running": _turnout_running,
		"turnout_sec": get_turnout_seconds(),
		"last_turnout_sec": _turnout_completed_sec,
		"turnout_goal_sec": _turnout_goal_sec,
		"is_ems_call": _turnout_is_ems,
		"benchmark_met": eval_sec >= 0.0 and eval_sec <= float(_turnout_goal_sec),
		"shift_code": current_shift(),
	}


## MEDIC 9 line of the bay board (update_status_board() covers ENGINE 9 and CHIEF 4).
func set_medic_status(m9_status: String) -> void:
	_status_m9 = m9_status.strip_edges().to_upper() if not m9_status.strip_edges().is_empty() else "IN QUARTERS"
	_draw_board()


## Returns world-space anchors for all 4 Floor 2 dormitory bunks (using _z0 + FLOOR2_Y)
## so FirehouseLifeAndUI's sleep/nap system snaps cleanly to every 3D bed.
func get_bunk_beds() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for b in _bunk_beds:
		out.append({
			"id": int(b["id"]),
			"label": String(b["label"]),
			"pos": b["pos"] as Vector3,
			"stand_pos": b["stand_pos"] as Vector3,
			"node": b["node"] as Node3D,
		})
	return out


## Returns world-space interactive station props (Coffee Maker, Watch Desk CAD, Gym Rack, Dorm Bunks).
func get_interactive_station_props() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for p in _interactive_props:
		out.append({
			"id": String(p["id"]),
			"kind": String(p["kind"]),
			"label": String(p["label"]),
			"prompt": String(p["prompt"]),
			"pos": p["pos"] as Vector3,
			"stand_pos": p["stand_pos"] as Vector3,
			"node": p["node"] as Node3D,
		})
	return out


## Updates the glowing Floor 1 Watch Office "STATION 9 — FMA 09 STATUS BOARD" wall display.
func update_status_board(e9_status: String, c4_status: String, call_text: String) -> void:
	_status_e9 = e9_status.strip_edges().to_upper() if not e9_status.strip_edges().is_empty() else "IN QUARTERS"
	_status_c4 = c4_status.strip_edges().to_upper() if not c4_status.strip_edges().is_empty() else "IN QUARTERS"
	_status_call = call_text.strip_edges().to_upper() if not call_text.strip_edges().is_empty() else "STANDBY — NO ACTIVE DISPATCH"

	if _status_e9_lbl != null and is_instance_valid(_status_e9_lbl):
		_status_e9_lbl.text = "E9  %s" % _status_e9
		_status_e9_lbl.modulate = _unit_status_color(_status_e9)
	if _status_c4_lbl != null and is_instance_valid(_status_c4_lbl):
		_status_c4_lbl.text = "C4  %s" % _status_c4
		_status_c4_lbl.modulate = _unit_status_color(_status_c4)
	_refresh_watch_office_call_label()
	_draw_board()


func _refresh_watch_office_call_label() -> void:
	if _status_call_lbl == null or not is_instance_valid(_status_call_lbl):
		return
	var is_standby := ("STANDBY" in _status_call or "NONE" in _status_call or "NO ACTIVE" in _status_call)
	var bench_tag := "60s EMS" if _turnout_is_ems else "80s FIRE"
	if _turnout_running:
		@warning_ignore("integer_division")
		var mm := int(_turnout_sec) / 60
		@warning_ignore("integer_division")
		var ss := int(_turnout_sec) % 60
		_status_call_lbl.text = "%s-SHIFT · TURNOUT %02d:%02d (%s)\n%s" % [current_shift(), mm, ss, bench_tag, _status_call]
		_status_call_lbl.modulate = Color(1.0, 0.34, 0.24) if int(_turnout_sec) > _turnout_goal_sec else Color(1.0, 0.80, 0.24)
	elif _turnout_completed_sec >= 0.0 and not is_standby:
		@warning_ignore("integer_division")
		var mm2 := int(_turnout_completed_sec) / 60
		@warning_ignore("integer_division")
		var ss2 := int(_turnout_completed_sec) % 60
		var verdict := "PASS" if _turnout_completed_sec <= float(_turnout_goal_sec) else "OVER"
		_status_call_lbl.text = "%s-SHIFT · ROLLOUT %02d:%02d (%s %s)\n%s" % [current_shift(), mm2, ss2, bench_tag, verdict, _status_call]
		_status_call_lbl.modulate = Color(0.28, 0.96, 0.58) if verdict == "PASS" else Color(1.0, 0.42, 0.28)
	else:
		_status_call_lbl.text = "%s-SHIFT · ACTIVE CALL:\n%s" % [current_shift(), _status_call]
		_status_call_lbl.modulate = Color(0.68, 0.86, 0.96) if is_standby else Color(1.0, 0.80, 0.24)


func get_status_board_state() -> Dictionary:
	return {
		"e9_status": _status_e9,
		"c4_status": _status_c4,
		"call_text": _status_call,
	}


# =============================================================================
# FLOOR 1 LIVING WING (y = z0 + 0.16)
# =============================================================================

func _populate_floor1_watch_office() -> void:
	## West Watch Office (X in [-24.0..-18.5], Z in [+0.5..+3.7]):
	## Dispatch console w/ dual glowing CAD monitors, backlit FMA 09 wall map, red hotline phone,
	## 6-bay Motorola APX charger bank, glowing "STATION 9 — FMA 09 STATUS BOARD" & twin rolling chairs!
	var desk_pos := Vector3(-20.50, FLOOR1_Y, 2.68)
	var desk_anchor := _group(floor1_root, desk_pos, 0.0)
	desk_anchor.name = "WatchOffice_CAD_Desk"
	desk_anchor.set_meta("display_name", "Open BOEC CAD Dispatch")
	_place(floor1_root, "st9_int_watch_desk.glb", desk_pos, 180.0)
	# Solid Layer-5 desk console + rear map stand colliders
	_add_solid(_body_f1, Vector3(-20.50, FLOOR1_Y + 0.56, 2.42), Vector3(2.26, 1.12, 0.90))
	_add_solid(_body_f1, Vector3(-20.50, FLOOR1_Y + 1.26, 3.52), Vector3(2.30, 2.52, 0.14))

	# Twin rolling firehouse watch chairs tucked cleanly on the operator (north) side of console
	_build_rolling_chair(floor1_root, Vector3(-20.97, FLOOR1_Y, 1.56), 16.0)
	_build_rolling_chair(floor1_root, Vector3(-19.97, FLOOR1_Y, 1.56), -18.0)

	# Glowing Floor 1 Watch Office "STATION 9 — FMA 09 STATUS BOARD" wall display (South wall, facing -Z)
	_build_watch_office_status_board(Vector3(-23.15, FLOOR1_Y + 1.82, 3.66))

	_register_interactive_prop(
		"watch_desk", "cad", "Open BOEC CAD Dispatch",
		Vector3(-20.50, _z0 + FLOOR1_Y + 0.90, 2.68),
		Vector3(-20.50, _z0 + FLOOR1_Y, 1.35),
		desk_anchor
	)


func _populate_floor1_gym() -> void:
	## Firehouse Fitness Gym (X in [-3.1..+2.8], Z in [+1.5..+7.4], black rubber floor mat):
	## Heavy steel power squat rack + loaded Olympic barbell w/ bumper plates + 2-tier dumbbell rack!
	## Keeps existing gym_bench_press at (0.4, 5.8), treadmills, stairs & partition wall 100% clear.
	var rack_pos := Vector3(-1.72, FLOOR1_Y, 3.45)
	var rack_anchor := _group(_rooms["F1_East"], rack_pos, 0.0)
	rack_anchor.name = "FirehouseGym_SquatRack"
	rack_anchor.set_meta("display_name", "Firehouse Workout")
	_place(_rooms["F1_East"], "st9_int_gym_rack.glb", rack_pos, 90.0)
	# Solid Layer-5 squat rack upright frame & dumbbell rack colliders (rotated +90 deg)
	_add_solid(_body_f1, Vector3(-1.76, FLOOR1_Y + 1.13, 3.69), Vector3(1.30, 2.26, 1.32))
	_add_solid(_body_f1, Vector3(-1.72, FLOOR1_Y + 0.44, 2.61), Vector3(1.30, 0.88, 0.50))

	_register_interactive_prop(
		"gym_rack", "gym", "Firehouse Workout",
		Vector3(-1.72, _z0 + FLOOR1_Y + 1.00, 3.45),
		Vector3(-0.65, _z0 + FLOOR1_Y, 3.45),
		rack_anchor
	)


func _populate_floor1_lounge_and_dining() -> void:
	## Enriches Floor 1 open kitchen-hall & east dayroom lounge cleanly without touching Bay 1 doorway!
	# Heavy oak 8-seat crew dining table in open center kitchen-hall (X in [-14.25..-11.75], Z in [+1.92..+3.18])
	_place(_rooms["F1_Hall"], "st9_int_dining_table.glb", Vector3(-13.00, FLOOR1_Y, 2.55), 0.0)
	_add_solid(_body_f1, Vector3(-13.00, FLOOR1_Y + 0.40, 2.55), Vector3(2.50, 0.80, 1.24))

	# Pair of plush leather recliners in open East Dayroom wing facing Floor 1 Dayroom lounge/TV
	_place(_rooms["F1_East"], "st9_int_recliner_chair.glb", Vector3(-4.40, FLOOR1_Y, 4.25), -114.0)
	_add_solid(_body_f1, Vector3(-4.40, FLOOR1_Y + 0.52, 4.25), Vector3(0.96, 1.04, 0.96))
	_place(_rooms["F1_East"], "st9_int_recliner_chair.glb", Vector3(-4.40, FLOOR1_Y, 5.60), -102.0)
	_add_solid(_body_f1, Vector3(-4.40, FLOOR1_Y + 0.52, 5.60), Vector3(0.96, 1.04, 0.96))


# =============================================================================
# FLOOR 2 CREW QUARTERS (y = z0 + 4.19)
# =============================================================================

func _populate_floor2_west_dayroom() -> void:
	## West Dayroom (X in [-24.8..-19.3], Z in [+2.5..+5.3]):
	## Glowing 65" firehouse TV mounted flush on solid East partition wall (X = -19.30, facing -X),
	## 4 plush dark brown leather recliners facing TV, oak & steel coffee table, warm floor lamp!
	_place(floor2_root, "st9_int_dayroom_tv.glb", Vector3(-19.30, FLOOR2_Y + 1.32, 3.85), -90.0)

	# 4 plush leather recliners arranged in 2 stadium rows facing the 65" wall TV
	var recliners := [
		[Vector3(-22.15, FLOOR2_Y, 3.10),  76.0],
		[Vector3(-22.15, FLOOR2_Y, 4.42), 104.0],
		[Vector3(-23.75, FLOOR2_Y, 3.10),  81.0],
		[Vector3(-23.75, FLOOR2_Y, 4.42),  99.0],
	]
	for rec in recliners:
		var pos: Vector3 = rec[0]
		var yaw: float = rec[1]
		_place(floor2_root, "st9_int_recliner_chair.glb", pos, yaw)
		_add_solid(_body_f2, pos + Vector3(0.0, 0.52, 0.0), Vector3(0.96, 1.04, 0.96))

	# Heavy oak & black steel Dayroom coffee table w/ coffee mugs & PF&R manual
	var ct_pos := Vector3(-20.85, FLOOR2_Y, 3.85)
	_build_coffee_table(_rooms["F2_DayroomTable"], ct_pos)
	_add_solid(_body_f2, ct_pos + Vector3(0.0, 0.23, 0.0), Vector3(0.68, 0.46, 1.24))

	# Warm brass & linen firehouse standing floor lamp beside TV wall
	_build_floor_lamp(floor2_root, Vector3(-19.82, FLOOR2_Y, 5.12))


func _populate_floor2_center_kitchen_dining() -> void:
	## Center Kitchen & Dining Galley (X in [-16.0..-8.6], Z in [+2.77..+4.43]):
	## Placed cleanly in the wide-open central Floor 2 galley with ZERO wall clipping and ZERO bed overlap!
	## Commercial 6-burner stainless firehouse range + hood + Bunn coffee maker,
	## Butcher-block & stainless kitchen counter island w/ coffee pot & mugs,
	## Heavy oak 8-seat Portland firehouse crew dining table w/ plates, mugs & benches!
	# 1. Commercial 6-burner stainless firehouse range + overhead hood + Bunn coffee maker (flush along N galley wall Z=+2.79)
	var range_pos := Vector3(-15.10, FLOOR2_Y, 3.19)
	_place(_rooms["F2_Galley"], "st9_int_kitchen_range.glb", range_pos, 0.0)
	_add_solid(_body_f2, Vector3(-15.10, FLOOR2_Y + 0.55, 3.19), Vector3(1.84, 1.10, 0.80))

	# Bunn coffee pot gentle rising steam wisps (CPUParticles3D, strictly culled at 20m!)
	var coffee_anchor := _group(_rooms["F2_Galley"], Vector3(-14.50, FLOOR2_Y + 1.15, 3.15), 0.0)
	coffee_anchor.name = "FirehouseCoffeeStation"
	coffee_anchor.set_meta("display_name", "Pour Firehouse Coffee")
	_add_coffee_steam_particles(_rooms["F2_Galley"], Vector3(-14.50, FLOOR2_Y + 1.52, 3.15), "BunnCoffee_SteamWisps")
	_register_interactive_prop(
		"coffee_maker", "coffee", "Pour Firehouse Coffee",
		Vector3(-14.50, _z0 + FLOOR2_Y + 1.15, 3.15),
		Vector3(-14.50, _z0 + FLOOR2_Y, 4.05),
		coffee_anchor
	)

	# 2. Kitchen counter island w/ commercial stainless coffee pot & ceramic mugs (adjacent along N galley wall)
	var isl_pos := Vector3(-13.15, FLOOR2_Y, 3.12)
	_build_kitchen_island(_rooms["F2_Galley"], isl_pos)
	_add_solid(_body_f2, isl_pos + Vector3(0.0, 0.46, 0.0), Vector3(1.74, 0.92, 0.66))
	_add_coffee_steam_particles(_rooms["F2_Galley"], isl_pos + Vector3(-0.38, 1.18, 0.04), "IslandPot_SteamWisps")

	# 3. Heavy oak 8-seat Portland firehouse crew dining table w/ plates, mugs & benches
	var dt_pos := Vector3(-10.10, FLOOR2_Y, 3.60)
	_place(_rooms["F2_Galley"], "st9_int_dining_table.glb", dt_pos, 0.0)
	# Collider fitted tightly to the oak tabletop so players navigate the gallery cleanly
	_add_solid(_body_f2, dt_pos + Vector3(0.0, 0.40, 0.0), Vector3(2.50, 0.80, 0.88))


func _populate_floor2_east_dormitory() -> void:
	## East Dormitory Bunkroom (X in [-8.3..-0.5], leaving east stairwell X > +0.5 & brass fire pole 100% clear!):
	## 4 solid oak/steel firehouse dormitory twin beds w/ folded PF&R wool blankets, bedside crew name cards,
	## plus 4 oak nightstands, glowing warm bedside reading lamps & digital alarm clock radios!
	for spec in DORM_BUNK_SPECS:
		var bid: int = int(spec["id"])
		var blabel: String = String(spec["label"])
		var bcrew: String = String(spec["crew"])
		var bpos: Vector3 = spec["bed_pos"] as Vector3
		var byaw: float = float(spec["bed_yaw"])
		var npos: Vector3 = spec["nightstand_pos"] as Vector3
		var spos: Vector3 = spec["stand_pos"] as Vector3

		var bunk_anchor := _group(_rooms["F2_Dorm"], bpos, byaw)
		bunk_anchor.name = "DormBunk_%d" % bid
		bunk_anchor.set_meta("display_name", blabel)
		bunk_anchor.set_meta("bunk_id", bid)

		var bed_inst := _place(_rooms["F2_Dorm"], "st9_int_bunk_bed.glb", bpos, byaw)
		if bed_inst != null:
			bed_inst.set_meta("display_name", blabel)
		_add_solid(_body_f2, bpos + Vector3(0.0, 0.36, 0.0), Vector3(2.16, 0.72, 1.24))

		# Neatly folded PF&R heritage wool throw blanket across foot of bed + crisp crew name card on headboard
		_decorate_dorm_bunk(bunk_anchor, bcrew, bid)

		_build_nightstand_and_lamp(_rooms["F2_Dorm"], npos, bid)
		_add_solid(_body_f2, npos + Vector3(0.0, 0.28, 0.0), Vector3(0.54, 0.56, 0.54))

		var world_bed_pos := bpos + Vector3(0.0, _z0, 0.0)
		var world_stand_pos := spos + Vector3(0.0, _z0, 0.0)
		_bunk_beds.append({
			"id": bid,
			"label": blabel,
			"pos": world_bed_pos,
			"stand_pos": world_stand_pos,
			"node": bunk_anchor,
		})
		_register_interactive_prop(
			"dorm_bunk_%d" % bid, "bunk", "Rest / Sleep Until Next Call",
			world_bed_pos + Vector3(0.0, 0.55, 0.0),
			world_stand_pos,
			bunk_anchor
		)


# =============================================================================
# BOEC RED STATION ALERTING SYSTEM (IDLE = ZERO EXTRA OMNILIGHT COST)
# =============================================================================

func _add_boec_station_alerting_system() -> void:
	## Authentic Portland Fire BOEC architectural red LED station alerting light bars in:
	##   - Floor 2 East Dormitory (above west & east bunk bays!)
	##   - Floor 2 Kitchen Galley & West Dayroom
	##   - Floor 1 Watch Office & Apparatus Bay personnel doorway (both sides!)
	##   - Bay 2 north brick wall above the 5 personalized turnout lockers
	var bay2_z := NORTH_WALL_Z + 0.037   # Housing is 0.072 deep: its back sits flush on the brick
	var bar_specs := [
		[_rooms["F2_Dorm"], "BOEC_AlertBar_F2_DormWest",  Vector3(-6.80, FLOOR2_Y + 2.62, 4.59),   0.0, 0.92],
		[_rooms["F2_Dorm"], "BOEC_AlertBar_F2_DormEast",  Vector3(-1.95, FLOOR2_Y + 2.68, 4.50),   0.0, 0.96],
		[_rooms["F2_Galley"], "BOEC_AlertBar_F2_Kitchen",   Vector3(-13.15, FLOOR2_Y + 2.62, 2.79),  0.0, 0.92],
		[floor2_root, "BOEC_AlertBar_F2_Dayroom",   Vector3(-19.26, FLOOR2_Y + 2.52, 3.85), -90.0, 0.88],
		[floor1_root, "BOEC_AlertBar_F1_Watch",     Vector3(-20.50, FLOOR1_Y + 2.78, 3.66), 180.0, 0.96],
		[_rooms["F1_Hall"], "BOEC_AlertBar_F1_BayDoorIn", Vector3(-16.10, FLOOR1_Y + 2.54, -0.85),  0.0, 0.92],
		[floor1_root, "BOEC_AlertBar_F1_BayDoorOut",Vector3(-16.10, FLOOR1_Y + 2.54, -1.26),180.0, 0.92],
		[floor1_root, "BOEC_AlertBar_F1_Bay2West", Vector3(-2.65, FLOOR1_Y + 2.42, bay2_z),   0.0, 0.96],
		[floor1_root, "BOEC_AlertBar_F1_Bay2East", Vector3(-0.05, FLOOR1_Y + 2.42, bay2_z),   0.0, 0.96],
	]
	for sp in bar_specs:
		var bar := _build_boec_alert_bar(sp[0] as Node3D, String(sp[1]), sp[2] as Vector3, float(sp[3]), float(sp[4]))
		alarm_bars.append(bar)

	# Dedicated shadowless red alarm OmniLight3D: visible = false when idle -> ZERO GPU cost during normal play!
	alarm_light = OmniLight3D.new()
	alarm_light.name = "BOEC_StationAlarm_RedOmni"
	alarm_light.position = Vector3(-4.80, _z0 + FLOOR2_Y + 2.35, 3.90)
	alarm_light.light_color = Color(1.0, 0.08, 0.04)
	alarm_light.light_energy = 0.0
	alarm_light.omni_range = 18.0
	alarm_light.omni_attenuation = 1.20
	alarm_light.shadow_enabled = false
	alarm_light.distance_fade_enabled = true
	alarm_light.distance_fade_begin = INT_LIGHT_FADE_BEGIN
	alarm_light.distance_fade_length = INT_LIGHT_FADE_LENGTH
	alarm_light.visible = false
	floor2_root.add_child(alarm_light)

	# Bay-level twin: the Floor 2 slab keeps the light above from reading in the apparatus bay
	bay_alarm_light = OmniLight3D.new()
	bay_alarm_light.name = "BOEC_StationAlarm_BayRedOmni"
	bay_alarm_light.position = Vector3(-1.35, _z0 + 3.3, -10.6)
	bay_alarm_light.light_color = Color(1.0, 0.12, 0.08)
	bay_alarm_light.light_energy = 0.0
	bay_alarm_light.omni_range = 15.0
	bay_alarm_light.omni_attenuation = 1.20
	bay_alarm_light.shadow_enabled = false
	bay_alarm_light.distance_fade_enabled = true
	bay_alarm_light.distance_fade_begin = INT_LIGHT_FADE_BEGIN
	bay_alarm_light.distance_fade_length = INT_LIGHT_FADE_LENGTH
	bay_alarm_light.visible = false
	floor1_root.add_child(bay_alarm_light)


func _build_boec_alert_bar(parent: Node3D, bar_name: String, rel_pos: Vector3, yaw_deg: float, width: float) -> Node3D:
	var g := _group(parent, rel_pos, yaw_deg)
	g.name = bar_name
	# Matte charcoal aluminum architectural housing + end-caps + glowing crimson LED diffuser bar
	_box(g, Vector3(0.0, 0.0, 0.0), Vector3(width, 0.095, 0.072), _mat_alarm_housing, Vector3.ZERO, false)
	_box(g, Vector3(0.0, 0.0, 0.036), Vector3(width - 0.08, 0.056, 0.018), _mat_alarm_led, Vector3.ZERO, false)
	_box(g, Vector3(0.0, -0.046, 0.010), Vector3(width - 0.12, 0.014, 0.042), _mat_alarm_led, Vector3.ZERO, false)
	for sx: float in [-1.0, 1.0]:
		_box(g, Vector3(sx * (width * 0.5 - 0.018), 0.0, 0.008), Vector3(0.036, 0.102, 0.082), _mat_steel, Vector3.ZERO, false)
	return g


# =============================================================================
# 2 WARM SHADOWLESS INTERIOR CEILING OMNILIGHTS (DISTANCE-FADED @ 75 m)
# =============================================================================

func _add_warm_ceiling_lights() -> void:
	var specs := [
		[floor1_root, "IntLiving_F1_CeilingWarm", Vector3(-14.2, FLOOR1_Y + 3.40, 3.4), Color(1.0, 0.87, 0.68), 2.4, 15.0, 1.35],
		[floor2_root, "IntLiving_F2_CeilingWarm", Vector3(-14.5, FLOOR2_Y + 3.05, 3.8), Color(1.0, 0.85, 0.64), 2.8, 17.0, 1.35],
		# Subtle warm-white shadowless bay fill lights under overhead fluorescent rows (crisp bay floor & navy uniform rim separation!)
		[floor1_root, "Bay1_FluorescentFill",     Vector3(-9.3,  5.25,          -3.35), Color(1.0, 0.94, 0.86), 1.35, 11.5, 1.25],
		[floor1_root, "Bay2_FluorescentFill",     Vector3(-7.4,  5.25,          -9.10), Color(1.0, 0.94, 0.86), 1.35, 11.5, 1.25],
	]
	for sp in specs:
		var parent: Node3D = sp[0]
		var l := OmniLight3D.new()
		l.name = sp[1]
		l.position = (sp[2] as Vector3) + Vector3(0.0, _z0, 0.0)
		l.light_color = sp[3]
		l.light_energy = sp[4]
		l.omni_range = sp[5]
		l.omni_attenuation = sp[6]
		l.shadow_enabled = false
		l.distance_fade_enabled = true
		l.distance_fade_begin = INT_LIGHT_FADE_BEGIN
		l.distance_fade_length = INT_LIGHT_FADE_LENGTH
		parent.add_child(l)
		interior_lights.append(l)
		_interior_light_bases.append({"light": l, "color": l.light_color, "energy": l.light_energy})


# =============================================================================
# PROCEDURAL ACCENT FIXTURES (CULLED @ 75 m)
# =============================================================================

func _build_rolling_chair(parent: Node3D, rel_pos: Vector3, yaw_deg: float) -> void:
	var g := _group(parent, rel_pos, yaw_deg)
	var base := Node3D.new()
	base.name = "CasterBase"
	g.add_child(base)
	# 5-star rolling caster base & pneumatic cylinder
	_cyl(base, Vector3(0.0, 0.24, 0.0), 0.026, 0.36, _mat_steel)
	for i in range(5):
		var a := float(i) * TAU / 5.0
		var spoke_dir := Vector3(cos(a), 0.0, sin(a))
		_box(base, spoke_dir * 0.14 + Vector3(0.0, 0.075, 0.0), Vector3(0.28, 0.026, 0.030), _mat_steel, Vector3(0.0, -rad_to_deg(a), 0.0))
		_cyl(base, spoke_dir * 0.27 + Vector3(0.0, 0.030, 0.0), 0.028, 0.056, _mat_steel)
	for part in base.get_children():
		(part as GeometryInstance3D).visibility_range_end = DETAIL_VIS_END
		(part as GeometryInstance3D).visibility_range_end_margin = ROOM_VIS_MARGIN
	# Padded leather seat, curved armrests & ergonomic backrest
	_box(g, Vector3(0.0, 0.46, 0.0), Vector3(0.48, 0.075, 0.46), _mat_leather)
	_box(g, Vector3(0.0, 0.78, -0.22), Vector3(0.45, 0.48, 0.068), _mat_leather, Vector3(-8.0, 0.0, 0.0))
	_box(g, Vector3(0.0, 0.56, -0.21), Vector3(0.055, 0.28, 0.030), _mat_steel)
	for sx: float in [-0.25, 0.25]:
		_box(g, Vector3(sx, 0.56, 0.0), Vector3(0.026, 0.18, 0.030), _mat_steel)
		_box(g, Vector3(sx, 0.65, 0.02), Vector3(0.055, 0.030, 0.28), _mat_leather)


func _build_coffee_table(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	# Thick oak top + lower slatted shelf + welded steel corner legs
	_box(g, Vector3(0.0, 0.425, 0.0), Vector3(0.68, 0.046, 1.24), _mat_oak)
	_box(g, Vector3(0.0, 0.145, 0.0), Vector3(0.58, 0.026, 1.12), _mat_oak_dark)
	for sx: float in [-0.30, 0.30]:
		for sz: float in [-0.56, 0.56]:
			_box(g, Vector3(sx, 0.21, sz), Vector3(0.042, 0.42, 0.042), _mat_steel)
	# Off-duty firehouse props on coffee table: red manual binder, TV remote & 2 coffee mugs
	_box(g, Vector3(-0.08, 0.460, -0.22), Vector3(0.24, 0.024, 0.30), _mat_red, Vector3(0.0, 14.0, 0.0))
	_box(g, Vector3(0.14, 0.456, 0.12), Vector3(0.052, 0.016, 0.18), _mat_steel, Vector3(0.0, -22.0, 0.0))
	_cyl(g, Vector3(0.10, 0.495, -0.34), 0.040, 0.095, _mat_ceramic)
	_cyl(g, Vector3(-0.12, 0.495, 0.36), 0.040, 0.095, _mat_red)


func _add_interior_reflection_probe_and_ceiling_seal() -> void:
	## 1. Interior ReflectionProbe blocks outdoor blue sky-bleed inside Station 9 living quarters!
	var probe := ReflectionProbe.new()
	probe.name = "Station9_Living_InteriorProbe"
	probe.position = Vector3(-11.0, _z0 + 4.1, 3.8)
	probe.size = Vector3(28.5, 8.2, 9.6)
	probe.interior = true
	probe.ambient_mode = ReflectionProbe.AMBIENT_COLOR
	probe.ambient_color = Color(0.32, 0.27, 0.21)
	probe.ambient_color_energy = 0.42
	probe.intensity = 0.65
	probe.update_mode = ReflectionProbe.UPDATE_ONCE
	add_child(probe)
	_probe = probe

	## 2. Seal Floor 2 acoustic ceiling slab cleanly across the West Dayroom & Kitchen Galley
	##    so there is ZERO studio-set gap above the interior partition walls!
	var ceil_mat := StandardMaterial3D.new()
	ceil_mat.albedo_color = Color(0.84, 0.82, 0.78)
	ceil_mat.roughness = 0.92
	ceil_mat.metallic = 0.0
	_box(floor2_root, Vector3(-16.5, _z0 + FLOOR2_Y + 2.92, 3.9), Vector3(17.4, 0.14, 7.6), ceil_mat, Vector3.ZERO, false)


func _build_floor_lamp(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	_cyl(g, Vector3(0.0, 0.018, 0.0), 0.165, 0.036, _mat_steel)
	_cyl(g, Vector3(0.0, 0.80, 0.0), 0.016, 1.56, _mat_brass)
	_cyl(g, Vector3(0.0, 1.62, 0.0), 0.20, 0.32, _mat_lamp_shade, false)
	var bulb := OmniLight3D.new()
	bulb.name = "FloorLamp_Glow"
	bulb.position = Vector3(0.0, 1.60, 0.0)
	bulb.light_color = Color(1.0, 0.74, 0.38)
	bulb.light_energy = 2.2
	bulb.omni_range = 6.0
	bulb.shadow_enabled = false
	bulb.distance_fade_enabled = true
	bulb.distance_fade_begin = INT_LIGHT_FADE_BEGIN
	bulb.distance_fade_length = INT_LIGHT_FADE_LENGTH
	g.add_child(bulb)


func _build_kitchen_island(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	# Butcher-block oak top + stainless commercial cabinet body + recessed toe-kick
	_box(g, Vector3(0.0, 0.895, 0.0), Vector3(1.74, 0.050, 0.66), _mat_oak)
	_box(g, Vector3(0.0, 0.465, 0.0), Vector3(1.66, 0.81, 0.58), _mat_stainless)
	_box(g, Vector3(0.0, 0.045, 0.0), Vector3(1.58, 0.09, 0.50), _mat_steel)
	# Cabinet door reveals & chrome pulls on front (+Z)
	for dx: float in [-0.52, 0.0, 0.52]:
		_box(g, Vector3(dx, 0.46, 0.296), Vector3(0.46, 0.68, 0.016), _mat_stainless)
		_box(g, Vector3(dx + 0.16, 0.54, 0.316), Vector3(0.016, 0.14, 0.018), _mat_brass)
	# Commercial stainless firehouse coffee pot & mug cluster on island top (Y = 0.92)
	_cyl(g, Vector3(-0.38, 0.938, 0.04), 0.088, 0.036, _mat_steel)        # warmer base
	_cyl(g, Vector3(-0.38, 1.045, 0.04), 0.072, 0.180, _mat_coffee)       # filled coffee pot body
	_cyl(g, Vector3(-0.38, 1.155, 0.04), 0.058, 0.044, _mat_steel)        # pouring lid
	_box(g, Vector3(-0.29, 1.055, 0.04), Vector3(0.035, 0.12, 0.018), _mat_steel)
	# Cutting board + 3 ceramic mugs
	_box(g, Vector3(0.24, 0.932, 0.0), Vector3(0.44, 0.024, 0.30), _mat_oak_dark)
	for mx: float in [-0.14, -0.02, 0.60]:
		_cyl(g, Vector3(mx, 0.968, -0.08), 0.038, 0.095, _mat_red if mx < 0.0 else _mat_ceramic)


func _build_nightstand_and_lamp(parent: Node3D, rel_pos: Vector3, bunk_id: int = 1) -> void:
	var g := _group(parent, rel_pos, 0.0)
	# Solid oak dormitory nightstand w/ drawer & steel legs
	_box(g, Vector3(0.0, 0.54, 0.0), Vector3(0.54, 0.036, 0.54), _mat_oak)
	_box(g, Vector3(0.0, 0.34, 0.0), Vector3(0.48, 0.36, 0.48), _mat_oak_dark)
	_box(g, Vector3(0.0, 0.38, 0.246), Vector3(0.42, 0.16, 0.018), _mat_oak)
	_box(g, Vector3(0.0, 0.38, 0.264), Vector3(0.11, 0.016, 0.016), _mat_brass)
	for sx: float in [-0.21, 0.21]:
		for sz: float in [-0.21, 0.21]:
			_box(g, Vector3(sx, 0.08, sz), Vector3(0.034, 0.16, 0.034), _mat_steel)
	# Warm glowing bedside reading lamp (offset slightly back-left to make room for clock radio)
	_cyl(g, Vector3(-0.08, 0.576, -0.06), 0.068, 0.036, _mat_steel)
	_cyl(g, Vector3(-0.08, 0.680, -0.06), 0.014, 0.18, _mat_brass)
	_cyl(g, Vector3(-0.08, 0.805, -0.06), 0.115, 0.185, _mat_lamp_shade, false)

	# Warm glowing bedside alarm clock radio (sits cleanly on top surface Y = 0.558)
	var clk := Node3D.new()
	clk.name = "BedsideAlarmClock_%d" % bunk_id
	clk.position = Vector3(0.13, 0.558, 0.11)
	clk.rotation_degrees = Vector3(0.0, -24.0, 0.0)
	g.add_child(clk)
	_box(clk, Vector3(0.0, 0.036, 0.0), Vector3(0.165, 0.072, 0.092), _mat_clock_body, Vector3.ZERO, false)
	_box(clk, Vector3(0.0, 0.038, 0.047), Vector3(0.132, 0.044, 0.008), _mat_clock_led, Vector3.ZERO, false)
	_box(clk, Vector3(0.0, 0.074, -0.008), Vector3(0.075, 0.008, 0.028), _mat_steel, Vector3.ZERO, false)  # snooze bar
	var clk_lbl := Label3D.new()
	clk_lbl.text = "06:45"
	clk_lbl.position = Vector3(0.0, 0.038, 0.053)
	clk_lbl.pixel_size = 0.00075
	clk_lbl.font_size = 38
	clk_lbl.modulate = Color(1.0, 0.56, 0.18)
	clk_lbl.outline_size = 3
	clk_lbl.outline_modulate = Color(0.12, 0.03, 0.0)
	clk_lbl.shaded = false
	clk_lbl.double_sided = false
	clk_lbl.billboard = BaseMaterial3D.BILLBOARD_DISABLED
	_configure_visuals(clk_lbl, false)
	clk.add_child(clk_lbl)


func _decorate_dorm_bunk(bunk_anchor: Node3D, crew_name: String, bunk_id: int) -> void:
	## Adds a neatly folded PF&R heritage wool throw blanket across the foot of the bed
	## plus crisp bedside crew name cards on the headboard and footboard.
	# Folded PF&R wool throw blanket (rests cleanly atop st9_int_bunk_bed.glb foot at Y=0.655)
	_box(bunk_anchor, Vector3(0.68, 0.658, 0.0), Vector3(0.42, 0.058, 1.16), _mat_wool_blanket, Vector3.ZERO, false)
	_box(bunk_anchor, Vector3(0.68, 0.690, 0.0), Vector3(0.43, 0.012, 0.10), _mat_wool_stripe, Vector3.ZERO, false)
	for sz: float in [-0.42, 0.42]:
		_box(bunk_anchor, Vector3(0.68, 0.690, sz), Vector3(0.43, 0.010, 0.045), _mat_wool_stripe, Vector3.ZERO, false)

	# Crisp crew name card riveted onto the oak headboard (local X = -0.905, facing +X toward room)
	_box(bunk_anchor, Vector3(-0.905, 0.945, 0.0), Vector3(0.016, 0.115, 0.46), _mat_namecard_bg, Vector3.ZERO, false)
	var head_lbl := Label3D.new()
	head_lbl.name = "BunkHeadboardCard_%d" % bunk_id
	head_lbl.text = "BUNK %d  |  %s" % [bunk_id, crew_name]
	head_lbl.position = Vector3(-0.893, 0.945, 0.0)
	head_lbl.rotation_degrees = Vector3(0.0, 90.0, 0.0)
	head_lbl.pixel_size = 0.00135
	head_lbl.font_size = 30
	head_lbl.modulate = Color(0.98, 0.94, 0.80)
	head_lbl.outline_size = 4
	head_lbl.outline_modulate = Color(0.04, 0.05, 0.07)
	head_lbl.shaded = false
	head_lbl.double_sided = false
	head_lbl.billboard = BaseMaterial3D.BILLBOARD_DISABLED
	_configure_visuals(head_lbl, false)
	bunk_anchor.add_child(head_lbl)

	# Matching brass-framed bunk placard on the footboard (+X = +1.075, facing +X)
	_box(bunk_anchor, Vector3(1.072, 0.56, 0.0), Vector3(0.014, 0.095, 0.42), _mat_namecard_bg, Vector3.ZERO, false)
	var foot_lbl := Label3D.new()
	foot_lbl.name = "BunkFootboardCard_%d" % bunk_id
	foot_lbl.text = "STN 9  •  %s" % crew_name
	foot_lbl.position = Vector3(1.084, 0.56, 0.0)
	foot_lbl.rotation_degrees = Vector3(0.0, 90.0, 0.0)
	foot_lbl.pixel_size = 0.00125
	foot_lbl.font_size = 28
	foot_lbl.modulate = Color(0.96, 0.84, 0.46)
	foot_lbl.outline_size = 4
	foot_lbl.outline_modulate = Color(0.04, 0.05, 0.07)
	foot_lbl.shaded = false
	foot_lbl.double_sided = false
	foot_lbl.billboard = BaseMaterial3D.BILLBOARD_DISABLED
	_configure_visuals(foot_lbl, false)
	bunk_anchor.add_child(foot_lbl)


func _add_coffee_steam_particles(parent: Node3D, rel_pos: Vector3, node_name: String) -> void:
	## Gentle rising firehouse coffee steam wisps (CPUParticles3D, strictly culled at 20m!).
	var p := CPUParticles3D.new()
	p.name = node_name
	p.position = rel_pos + Vector3(0.0, _z0, 0.0)
	p.amount = 10
	p.lifetime = 1.85
	p.preprocess = 0.6
	p.speed_scale = 0.85
	p.randomness = 0.35
	p.emission_shape = CPUParticles3D.EMISSION_SHAPE_SPHERE
	p.emission_sphere_radius = 0.032
	p.direction = Vector3(0.0, 1.0, 0.0)
	p.spread = 16.0
	p.gravity = Vector3(0.0, 0.06, 0.0)
	p.initial_velocity_min = 0.09
	p.initial_velocity_max = 0.16
	p.damping_min = 0.02
	p.damping_max = 0.05
	p.scale_amount_min = 0.45
	p.scale_amount_max = 1.10

	var grad := Gradient.new()
	grad.set_color(0, Color(0.96, 0.96, 0.98, 0.0))
	grad.add_point(0.22, Color(0.96, 0.96, 0.98, 0.34))
	grad.add_point(0.70, Color(0.94, 0.94, 0.96, 0.18))
	grad.set_color(grad.get_point_count() - 1, Color(0.92, 0.92, 0.95, 0.0))
	p.color_ramp = grad

	var wisp_tex := GradientTexture2D.new()
	wisp_tex.width = 32
	wisp_tex.height = 32
	wisp_tex.fill = GradientTexture2D.FILL_RADIAL
	wisp_tex.fill_from = Vector2(0.5, 0.5)
	wisp_tex.fill_to = Vector2(1.0, 0.5)
	var rgrad := Gradient.new()
	rgrad.set_color(0, Color(1.0, 1.0, 1.0, 0.85))
	rgrad.set_color(1, Color(1.0, 1.0, 1.0, 0.0))
	wisp_tex.gradient = rgrad

	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	mat.billboard_keep_scale = true
	mat.vertex_color_use_as_albedo = true
	mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	mat.albedo_texture = wisp_tex

	var qm := QuadMesh.new()
	qm.size = Vector2(0.11, 0.11)
	qm.material = mat
	p.mesh = qm

	p.layers = LAYER_WORLD
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.visibility_range_end = STEAM_VIS_END
	p.visibility_range_end_margin = STEAM_VIS_MARGIN
	p.emitting = true
	parent.add_child(p)
	_coffee_steam_emitters.append(p)


func _build_watch_office_status_board(rel_pos: Vector3) -> void:
	## Glowing Floor 1 Watch Office "STATION 9 — FMA 09 STATUS BOARD" dark-glass wall display.
	status_board_node = _group(floor1_root, rel_pos, 180.0)
	status_board_node.name = "WatchOffice_FMA09_StatusBoard"
	status_board_node.set_meta("display_name", "Station 9 — FMA 09 Status Board")

	# Dark steel outer bezel + dark smoked-glass display panel + PF&R crimson top header accent
	_box(status_board_node, Vector3(0.0, 0.0, -0.015), Vector3(1.58, 0.94, 0.045), _mat_board_frame, Vector3.ZERO, false)
	_box(status_board_node, Vector3(0.0, -0.04, 0.010), Vector3(1.48, 0.78, 0.014), _mat_board_glass, Vector3.ZERO, false)
	_box(status_board_node, Vector3(0.0, 0.39, 0.012), Vector3(1.48, 0.11, 0.016), _mat_red, Vector3.ZERO, false)

	var hdr := _make_board_label("STATION 9 — FMA 09 STATUS BOARD", Vector3(0.0, 0.39, 0.024), 0.0019, 34, Color(1.0, 0.97, 0.88))
	hdr.name = "StatusBoardHeader"
	status_board_node.add_child(hdr)

	_status_e9_lbl = _make_board_label("", Vector3(-0.68, 0.18, 0.024), 0.0018, 34, Color(0.24, 0.95, 0.56))
	_status_e9_lbl.name = "StatusBoard_E9"
	_status_e9_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	status_board_node.add_child(_status_e9_lbl)

	_status_c4_lbl = _make_board_label("", Vector3(-0.68, 0.02, 0.024), 0.0018, 34, Color(0.24, 0.95, 0.56))
	_status_c4_lbl.name = "StatusBoard_C4"
	_status_c4_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	status_board_node.add_child(_status_c4_lbl)

	_status_call_lbl = _make_board_label("", Vector3(-0.68, -0.22, 0.024), 0.0016, 28, Color(0.68, 0.86, 0.96))
	_status_call_lbl.name = "StatusBoard_ActiveCall"
	_status_call_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_status_call_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status_call_lbl.width = 860.0
	status_board_node.add_child(_status_call_lbl)

	update_status_board(_status_e9, _status_c4, _status_call)


func _make_board_label(txt: String, local_pos: Vector3, px: float, fsize: int, col: Color) -> Label3D:
	var lbl := Label3D.new()
	lbl.text = txt
	lbl.position = local_pos
	lbl.pixel_size = px
	lbl.font_size = fsize
	lbl.modulate = col
	lbl.outline_size = 5
	lbl.outline_modulate = Color(0.02, 0.04, 0.06)
	lbl.shaded = false
	lbl.double_sided = false
	lbl.billboard = BaseMaterial3D.BILLBOARD_DISABLED
	_configure_visuals(lbl, false)
	return lbl


func _register_interactive_prop(prop_id: String, kind: String, label: String, world_pos: Vector3, world_stand: Vector3, node_ref: Node3D) -> void:
	_interactive_props.append({
		"id": prop_id,
		"kind": kind,
		"label": label,
		"prompt": "[E] " + label,
		"pos": world_pos,
		"stand_pos": world_stand,
		"node": node_ref,
	})


static func _unit_status_color(status_txt: String) -> Color:
	var up := status_txt.to_upper()
	if "RESPOND" in up or "EN ROUTE" in up or "ALARM" in up:
		return Color(1.0, 0.34, 0.24)
	if "ON SCENE" in up or "WORKING" in up:
		return Color(1.0, 0.78, 0.22)
	if "CLEAR" in up or "RETURNING" in up:
		return Color(0.36, 0.84, 1.0)
	return Color(0.26, 0.96, 0.56)


# =============================================================================
# V12 LIVED-IN LAYER: 6 DRAW CALLS (tubes, board, printed matter, steam, one prop batch per floor)
# =============================================================================

const TUBE_SHADER := """
shader_type spatial;
uniform float alarm = 0.0;
uniform float pulse = 0.5;
uniform float amber_ramp = 0.0;
varying flat float lit;
varying flat float seed;
float hash(float n) { return fract(sin(n * 78.233) * 43758.5453); }
void vertex() {
	lit = 1.0 - COLOR.a;
	seed = float(INSTANCE_ID);
}
void fragment() {
	ALBEDO = COLOR.rgb;
	ROUGHNESS = 0.38;
	// Ballast hum: a faint ripple on every tube, and one ageing fixture that stutters now and then
	float hum = 0.975 + 0.025 * sin(TIME * 37.0 + seed * 2.4);
	float slot = floor(TIME * 0.35 + seed * 3.7);
	float tired = step(abs(seed - 5.0), 0.1) * step(0.72, hash(slot + seed));
	hum *= 1.0 - tired * 0.55 * step(0.5, hash(floor(TIME * 17.0)));
	vec3 white = vec3(1.0, 0.90, 0.74) * 2.6 * hum * (0.94 + 0.12 * hash(seed + 4.0));
	vec3 red = vec3(1.0, 0.10, 0.05) * (0.35 + 1.5 * pulse);
	vec3 amber = vec3(1.0, 0.56, 0.16) * (1.20 + 0.55 * pulse);
	vec3 alert_col = mix(red, amber, clamp(amber_ramp, 0.0, 1.0));
	EMISSION = lit * mix(white, alert_col, alarm * 0.90);
}
"""


func _add_bay_tube_fixtures() -> void:
	## Eight-foot twin-tube strip fixtures bolted under the bay trusses, one lane per bay.
	var g := DetailedBuildingInteriors.Geo.new()
	var enamel := Color(0.80, 0.80, 0.77)
	var tube := Color(0.95, 0.93, 0.88, 0.0)                     # alpha 0 = glows
	g.box(0.0, -0.045, 0.0, 2.44, 0.09, 0.13, enamel)
	g.box(0.0, -0.098, 0.0, 2.40, 0.016, 0.30, enamel)
	for sx: float in [-1.0, 1.0]:
		g.box(sx * 1.205, -0.125, 0.0, 0.03, 0.055, 0.26, enamel.darkened(0.25))
	for sz: float in [-1.0, 1.0]:
		g.box(0.0, -0.128, sz * 0.075, 2.37, 0.036, 0.036, tube)
	var sh := Shader.new()
	sh.code = TUBE_SHADER
	_tube_mat = ShaderMaterial.new()
	_tube_mat.shader = sh
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = g.commit(_tube_mat)
	mm.instance_count = TUBE_TRUSS_X.size() * TUBE_LANE_Z.size()
	var i := 0
	for z in TUBE_LANE_Z:
		for x in TUBE_TRUSS_X:
			mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, Vector3(x, TRUSS_BOTTOM_Y, z)))
			i += 1
	var mmi := MultiMeshInstance3D.new()
	mmi.name = "Bay_FluorescentTubes"
	mmi.multimesh = mm
	mmi.position = Vector3(0.0, _z0, 0.0)
	_configure_visuals(mmi, false)
	floor1_root.add_child(mmi)


func _add_batch(parent: Node3D, node_name: String, mesh: ArrayMesh) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.position = Vector3(0.0, _z0, 0.0)
	_configure_visuals(mi, false)
	parent.add_child(mi)
	return mi


func _vertex_color_material() -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.vertex_color_use_as_albedo = true
	m.vertex_color_is_srgb = true
	m.roughness = 0.45
	m.metallic = 0.08
	return m


func _add_floor1_lived_in_props() -> void:
	var g := DetailedBuildingInteriors.Geo.new()
	var steel := Color(0.72, 0.74, 0.77)
	var black := Color(0.09, 0.09, 0.10)
	var coffee := Color(0.15, 0.08, 0.04)
	var cream := Color(0.93, 0.90, 0.83)
	var navy := Color(0.14, 0.20, 0.34)
	var red := Color(0.66, 0.10, 0.09)

	# Commercial twin-warmer drip brewer on the stainless back counter, left of the range hood. Faces -Z (the room)
	var c := Vector3(-15.05, COUNTER_TOP_Y, 7.66)
	g.box(c.x, c.y + 0.03, c.z, 0.42, 0.06, 0.44, steel)
	g.box(c.x, c.y + 0.26, c.z + 0.15, 0.42, 0.40, 0.14, steel)
	g.box(c.x, c.y + 0.50, c.z, 0.42, 0.12, 0.44, steel)
	g.box(c.x, c.y + 0.50, c.z - 0.223, 0.34, 0.07, 0.006, black)
	g.box(c.x + 0.10, c.y + 0.50, c.z - 0.228, 0.03, 0.03, 0.006, red)
	g.cylinder(c.x, c.y + 0.37, c.z - 0.06, 0.055, 0.07, 14, black, 0.085)
	g.cylinder(c.x, c.y + 0.06, c.z - 0.06, 0.085, 0.01, 16, black)
	g.cylinder(c.x, c.y + 0.07, c.z - 0.06, 0.078, 0.11, 16, coffee, 0.070)
	g.cylinder(c.x, c.y + 0.18, c.z - 0.06, 0.070, 0.05, 16, Color(0.66, 0.70, 0.72), 0.045)
	g.box(c.x, c.y + 0.15, c.z - 0.155, 0.022, 0.12, 0.035, black)
	g.cylinder(c.x, c.y + 0.56, c.z + 0.04, 0.085, 0.012, 16, black)
	g.cylinder(c.x, c.y + 0.572, c.z + 0.04, 0.078, 0.11, 16, coffee.lightened(0.05), 0.070)
	g.cylinder(c.x, c.y + 0.682, c.z + 0.04, 0.070, 0.05, 16, Color(0.66, 0.70, 0.72), 0.045)
	# Mug row, sugar jar and filter stack beside it
	for k in range(5):
		_mug(g, Vector3(c.x + 0.34 + 0.11 * float(k % 3), c.y, c.z - 0.10 + 0.13 * float(floori(float(k) / 3.0))), [cream, navy, red][k % 3])
	g.cylinder(c.x + 0.36, c.y, c.z + 0.18, 0.045, 0.13, 12, Color(0.90, 0.91, 0.92))
	g.cylinder(c.x + 0.36, c.y + 0.13, c.z + 0.18, 0.047, 0.018, 12, steel)
	g.cylinder(c.x + 0.50, c.y, c.z + 0.18, 0.050, 0.07, 14, cream, 0.075)

	# Long oak table: condiment caddy, napkins, shakers, mugs and two cleared plates. The newspaper is printed matter
	var t := Vector3(-20.20, LONG_TABLE_TOP_Y, 6.10)
	g.box(t.x, t.y + 0.012, t.z, 0.34, 0.024, 0.18, Color(0.36, 0.22, 0.12))
	g.box(t.x, t.y + 0.16, t.z, 0.016, 0.30, 0.016, steel)
	g.cylinder(t.x - 0.12, t.y + 0.024, t.z, 0.032, 0.14, 12, red, 0.028)
	g.cylinder(t.x - 0.12, t.y + 0.164, t.z, 0.014, 0.04, 8, red, 0.006)
	g.cylinder(t.x - 0.05, t.y + 0.024, t.z + 0.03, 0.030, 0.13, 12, Color(0.90, 0.70, 0.12), 0.026)
	g.cylinder(t.x - 0.05, t.y + 0.154, t.z + 0.03, 0.013, 0.04, 8, Color(0.90, 0.70, 0.12), 0.006)
	g.cylinder(t.x + 0.05, t.y + 0.024, t.z + 0.04, 0.024, 0.11, 10, Color(0.56, 0.12, 0.06))
	g.cylinder(t.x + 0.05, t.y + 0.134, t.z + 0.04, 0.010, 0.05, 8, Color(0.16, 0.34, 0.18))
	for sx: float in [0.10, 0.145]:
		g.cylinder(t.x + sx, t.y + 0.024, t.z - 0.04, 0.019, 0.07, 10, Color(0.88, 0.89, 0.90) if sx < 0.12 else Color(0.25, 0.23, 0.22))
		g.cylinder(t.x + sx, t.y + 0.094, t.z - 0.04, 0.020, 0.016, 10, steel)
	g.box(t.x + 0.34, t.y + 0.065, t.z, 0.10, 0.13, 0.13, steel)
	g.box(t.x + 0.34, t.y + 0.070, t.z, 0.104, 0.09, 0.10, Color(0.95, 0.95, 0.93))
	for m: Array in [[-1.30, -0.36, navy], [-0.46, 0.38, cream], [0.72, -0.40, red], [1.48, 0.34, cream]]:
		_mug(g, t + Vector3(m[0], 0.0, m[1]), m[2])
	for px: float in [-1.60, 1.14]:
		g.cylinder(t.x + px, t.y, t.z + 0.36, 0.085, 0.012, 20, cream, 0.130)
		g.box(t.x + px + 0.17, t.y + 0.004, t.z + 0.36, 0.022, 0.006, 0.19, steel)

	# Aluminium frame behind the bay status board
	var b := BAY_BOARD_POS
	g.box(b.x, b.y, b.z - 0.020, BAY_BOARD_SIZE.x + 0.08, BAY_BOARD_SIZE.y + 0.08, 0.040, Color(0.56, 0.58, 0.61))
	g.box(b.x, b.y - BAY_BOARD_SIZE.y * 0.5 - 0.055, b.z - 0.050, BAY_BOARD_SIZE.x * 0.7, 0.018, 0.10, Color(0.56, 0.58, 0.61))
	for k in range(3):
		g.box(b.x - 0.30 + 0.16 * float(k), b.y - BAY_BOARD_SIZE.y * 0.5 - 0.037, b.z - 0.060, 0.12, 0.018, 0.018, [red, navy, black][k])
	# Oak frame for the 1912 blueprint
	g.box(-13.10, 1.82, HALL_NORTH_WALL_Z + 0.014, 1.26, 0.86, 0.028, Color(0.30, 0.18, 0.09))
	_add_batch(floor1_root, "Floor1_LivedIn_Batch", g.commit(_vertex_color_material()))

	_add_coffee_steam_particles(_rooms["F1_Hall"], Vector3(c.x, c.y + 0.74, c.z + 0.04), "DripCoffee_SteamWisps")


func _mug(g: DetailedBuildingInteriors.Geo, at: Vector3, col: Color) -> void:
	g.cylinder(at.x, at.y, at.z, 0.038, 0.092, 12, col)
	g.cylinder(at.x, at.y + 0.0925, at.z, 0.033, 0.001, 12, Color(0.15, 0.08, 0.04))
	g.box(at.x + 0.050, at.y + 0.048, at.z, 0.030, 0.052, 0.012, col)


func _add_floor2_lived_in_props() -> void:
	var g := DetailedBuildingInteriors.Geo.new()
	# Four personal lockers against the dorm divider (X = -3.93, faces +X): clear of bunk 3, the stairs and the fire pole
	var body := Color(0.34, 0.37, 0.41)
	var plates := [Color(0.92, 0.72, 0.16), Color(0.74, 0.12, 0.10), Color(0.92, 0.72, 0.16), Color(0.92, 0.72, 0.16)]
	var wall_x := -3.93
	for k in range(4):
		var z := 0.20 + 0.42 * float(k)
		g.box(wall_x + 0.235, FLOOR2_Y + 0.05, z, 0.41, 0.10, 0.40, Color(0.10, 0.10, 0.11))
		g.box(wall_x + 0.235, FLOOR2_Y + 1.00, z, 0.45, 1.80, 0.41, body)
		g.box(wall_x + 0.465, FLOOR2_Y + 1.00, z, 0.014, 1.74, 0.38, body.lightened(0.10))
		for v in range(4):
			g.box(wall_x + 0.474, FLOOR2_Y + 1.52 + 0.045 * float(v), z, 0.005, 0.014, 0.22, Color(0.08, 0.08, 0.09))
		g.box(wall_x + 0.474, FLOOR2_Y + 1.42, z, 0.005, 0.06, 0.17, plates[k])
		g.box(wall_x + 0.484, FLOOR2_Y + 1.02, z + 0.14, 0.026, 0.13, 0.022, Color(0.76, 0.78, 0.80))
	# A duffel and a station cap on top of the bank
	g.box(wall_x + 0.23, FLOOR2_Y + 2.01, 0.42, 0.30, 0.22, 0.56, Color(0.12, 0.17, 0.28))
	g.box(wall_x + 0.23, FLOOR2_Y + 2.13, 0.42, 0.04, 0.03, 0.30, Color(0.06, 0.07, 0.08))
	g.cylinder(wall_x + 0.24, FLOOR2_Y + 1.90, 1.40, 0.095, 0.10, 14, Color(0.10, 0.14, 0.24), 0.080)
	g.box(wall_x + 0.36, FLOOR2_Y + 1.91, 1.40, 0.10, 0.012, 0.15, Color(0.10, 0.14, 0.24))
	_add_solid(_body_f2, Vector3(wall_x + 0.235, FLOOR2_Y + 0.95, 0.83), Vector3(0.47, 1.90, 1.68))

	# Bedside belongings on the free front-left corner of each nightstand (top at 0.558)
	var covers := [Color(0.56, 0.18, 0.14), Color(0.18, 0.34, 0.44), Color(0.78, 0.62, 0.26), Color(0.24, 0.38, 0.26)]
	for k in range(DORM_BUNK_SPECS.size()):
		var n: Vector3 = DORM_BUNK_SPECS[k]["nightstand_pos"]
		g.box(n.x - 0.13, n.y + 0.572, n.z + 0.16, 0.14, 0.028, 0.19, covers[k])
		g.box(n.x - 0.13, n.y + 0.572, n.z + 0.16, 0.144, 0.018, 0.184, Color(0.93, 0.91, 0.84))
		g.box(n.x - 0.135, n.y + 0.590, n.z + 0.15, 0.065, 0.008, 0.13, Color(0.05, 0.05, 0.06))
		g.cylinder(n.x + 0.15, n.y + 0.558, n.z - 0.14, 0.028, 0.10, 12, Color(0.70, 0.80, 0.84), 0.032)
	_add_batch(_rooms["F2_Dorm"], "Floor2_LivedIn_Batch", g.commit(_vertex_color_material()))


## Blueprint and newspaper share one texture and one two-quad mesh.
func _add_printed_matter() -> void:
	var img := Image.create_empty(512, 192, true, Image.FORMAT_RGB8)
	_paint_blueprint(img)
	_paint_newspaper(img)
	img.generate_mipmaps()
	var mat := StandardMaterial3D.new()
	mat.albedo_texture = ImageTexture.create_from_image(img)
	mat.roughness = 0.60
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	_uv_quad(st, Vector3(-13.10, 1.82, HALL_NORTH_WALL_Z + 0.031), Vector3(0.58, 0.0, 0.0), Vector3(0.0, 0.38, 0.0), Rect2(0.0, 0.0, 0.5625, 1.0))
	# Folded in half beside the caddy and read from the south bench
	var paper := Vector3(-20.92, LONG_TABLE_TOP_Y + 0.010, 6.16)
	var yaw := Basis(Vector3.UP, deg_to_rad(12.0))
	_uv_quad(st, paper, yaw * Vector3(0.19, 0.0, 0.0), yaw * Vector3(0.0, 0.0, -0.14), Rect2(0.5625, 0.0, 0.4375, 1.0))
	st.set_material(mat)
	_add_batch(floor1_root, "Floor1_PrintedMatter", st.commit())


static func _uv_quad(st: SurfaceTool, mid: Vector3, right: Vector3, up: Vector3, uv: Rect2) -> void:
	var n := right.cross(up).normalized()
	var corners := [mid - right + up, mid + right + up, mid + right - up, mid - right - up]
	var uvs := [uv.position, Vector2(uv.end.x, uv.position.y), uv.end, Vector2(uv.position.x, uv.end.y)]
	for i: int in [0, 1, 2, 0, 2, 3]:
		st.set_normal(n)
		st.set_uv(uvs[i])
		st.add_vertex(corners[i])


static func _frame_rect(img: Image, r: Rect2i, w: int, col: Color) -> void:
	img.fill_rect(Rect2i(r.position, Vector2i(r.size.x, w)), col)
	img.fill_rect(Rect2i(r.position.x, r.end.y - w, r.size.x, w), col)
	img.fill_rect(Rect2i(r.position, Vector2i(w, r.size.y)), col)
	img.fill_rect(Rect2i(r.end.x - w, r.position.y, w, r.size.y), col)


func _paint_blueprint(img: Image) -> void:
	## Front elevation of the 1912 Belmont firehouse: two arched bays, upper windows, cornice and hose tower.
	var line := Color(0.84, 0.90, 0.96)
	var faint := Color(0.16, 0.30, 0.52)
	img.fill_rect(Rect2i(0, 0, 288, 192), Color(0.08, 0.20, 0.42))
	for x in range(0, 288, 16):
		img.fill_rect(Rect2i(x, 0, 1, 192), faint)
	for y in range(0, 192, 16):
		img.fill_rect(Rect2i(0, y, 288, 1), faint)
	_frame_rect(img, Rect2i(5, 5, 278, 182), 1, line)
	_frame_rect(img, Rect2i(50, 52, 150, 98), 2, line)           # facade
	_frame_rect(img, Rect2i(44, 46, 162, 7), 1, line)            # cornice
	_frame_rect(img, Rect2i(200, 22, 30, 128), 2, line)          # hose tower
	_frame_rect(img, Rect2i(196, 16, 38, 7), 1, line)
	_frame_rect(img, Rect2i(208, 32, 14, 20), 1, line)
	img.fill_rect(Rect2i(24, 150, 232, 2), line)                 # grade
	for bx: int in [62, 132]:
		_frame_rect(img, Rect2i(bx, 108, 56, 43), 1, line)
		for a in range(0, 181, 3):
			var v := Vector2.from_angle(deg_to_rad(180.0 + float(a))) * Vector2(28.0, 12.0)
			img.fill_rect(Rect2i(bx + 28 + int(v.x), 108 + int(v.y), 1, 1), line)
		img.fill_rect(Rect2i(bx + 28, 108, 1, 42), line)
	for wx in range(5):
		_frame_rect(img, Rect2i(58 + wx * 29, 62, 18, 26), 1, line)
		img.fill_rect(Rect2i(58 + wx * 29, 74, 18, 1), line)
	img.fill_rect(Rect2i(50, 158, 150, 1), line)                 # dimension line
	for dx: int in [50, 199]:
		img.fill_rect(Rect2i(dx, 155, 1, 7), line)
	_text(img, "BELMONT FIREHOUSE 1912", Vector2i(50, 168), 1, line)
	_text(img, "FRONT ELEVATION", Vector2i(14, 12), 1, line)
	_text(img, "PFB NO. 9", Vector2i(222, 174), 1, line)


func _paint_newspaper(img: Image) -> void:
	var ink := Color(0.16, 0.16, 0.17)
	var grey := Color(0.52, 0.51, 0.48)
	var ox := 288
	img.fill_rect(Rect2i(ox, 0, 224, 192), Color(0.84, 0.82, 0.75))
	_text(img, "ROSE CITY NEWS", Vector2i(ox + 28, 8), 2, ink)
	img.fill_rect(Rect2i(ox + 8, 27, 208, 2), ink)
	_text(img, "RAIN TO RETURN BY FRIDAY", Vector2i(ox + 8, 34), 1, ink)
	img.fill_rect(Rect2i(ox + 8, 46, 100, 62), grey)
	img.fill_rect(Rect2i(ox + 8, 82, 100, 26), Color(0.30, 0.30, 0.30))
	for col in range(2):
		for row in range(34 if col == 1 else 18):
			var y := (46 if col == 1 else 114) + row * 4
			if y > 184:
				break
			img.fill_rect(Rect2i(ox + 8 + col * 110, y, 98 - (row * 37 + col * 11) % 30, 1), grey)


func _add_bay_status_board() -> void:
	## Display face of the bay whiteboard. The frame is part of the Floor 1 batch.
	_board_img = Image.create_empty(BAY_BOARD_PX.x, BAY_BOARD_PX.y, true, Image.FORMAT_RGB8)
	_board_tex = ImageTexture.create_from_image(_board_img)
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_texture = _board_tex
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	_uv_quad(st, BAY_BOARD_POS + Vector3(0.0, 0.0, -0.043), Vector3(-BAY_BOARD_SIZE.x * 0.5, 0.0, 0.0), Vector3(0.0, BAY_BOARD_SIZE.y * 0.5, 0.0), Rect2(0.0, 0.0, 1.0, 1.0))
	st.set_material(mat)
	var mi := _add_batch(floor1_root, "Bay_StatusBoard_TurnoutTimer", st.commit())
	mi.set_meta("display_name", "Station 9 Bay Status & Turnout Timer")
	_draw_board()


## A / B / C platoon on duty: 24 hours on, 48 off, by calendar day.
static func current_shift() -> String:
	return SHIFTS[posmod(floori(Time.get_unix_time_from_datetime_dict(Time.get_datetime_dict_from_system()) / 86400.0), 3)]


func _draw_board() -> void:
	if _board_img == null:
		return
	var white := Color(0.90, 0.93, 0.94)
	_board_img.fill(Color(0.035, 0.050, 0.065))
	_board_img.fill_rect(Rect2i(0, 0, BAY_BOARD_PX.x, 34), Color(0.52, 0.05, 0.05))
	_text(_board_img, "ENGINE 9 | MEDIC 9 | CHIEF 4 — FMA 09", Vector2i(18, 10), 2, Color(1.0, 0.96, 0.86))
	var rows := [["ENGINE 9", _status_e9], ["MEDIC 9", _status_m9], ["CHIEF 4", _status_c4]]
	for i in range(rows.size()):
		var y := 48 + i * 24
		_text(_board_img, rows[i][0], Vector2i(18, y), 2, white)
		_text(_board_img, String(rows[i][1]).left(24), Vector2i(150, y), 2, _unit_status_color(rows[i][1]))
	_board_img.fill_rect(Rect2i(18, 120, 444, 1), Color(0.24, 0.30, 0.34))
	var alert_tag := "NIGHT RED-AMB" if (_alarm_active and _alarm_night_mode) else ("NIGHT MODE" if is_night_alert_mode() else "DAY OPS")
	_text(_board_img, "%s SHIFT ON DUTY" % current_shift(), Vector2i(18, 130), 2, Color(0.98, 0.80, 0.30))
	_text(_board_img, alert_tag, Vector2i(296, 130), 2, Color(1.0, 0.58, 0.20) if ("NIGHT" in alert_tag) else Color(0.56, 0.74, 0.84))
	_text(_board_img, _status_call.left(72), Vector2i(18, 152), 1, Color(0.64, 0.82, 0.92))
	_draw_turnout_timer()
	_push_board()


func _draw_turnout_timer() -> void:
	if _board_img == null:
		return
	var has_recorded := (not _turnout_running) and (_turnout_completed_sec >= 0.0)
	var disp_sec := int(_turnout_completed_sec) if has_recorded else int(_turnout_sec)
	_turnout_shown = disp_sec
	var goal_sec := _turnout_goal_sec
	_board_img.fill_rect(Rect2i(0, 166, BAY_BOARD_PX.x, BAY_BOARD_PX.y - 166), Color(0.015, 0.020, 0.026))
	var col := Color(0.26, 0.96, 0.56)
	if disp_sec > goal_sec:
		col = Color(1.0, 0.30, 0.20)
	elif disp_sec > goal_sec - 15:
		col = Color(1.0, 0.78, 0.22)
	if not _turnout_running and not has_recorded:
		col = Color(0.30, 0.42, 0.44)
	_text(_board_img, "TURNOUT", Vector2i(18, 180), 3, Color(0.90, 0.93, 0.94))
	var cat_tag := "EMS" if _turnout_is_ems else "FIRE"
	@warning_ignore("integer_division")
	_text(_board_img, "1710 %d:%02d %s" % [goal_sec / 60, goal_sec % 60, cat_tag], Vector2i(18, 212), 2, Color(0.52, 0.62, 0.66))
	@warning_ignore("integer_division")
	_text(_board_img, "%02d:%02d" % [disp_sec / 60, disp_sec % 60], Vector2i(190, 178), 7, col)
	var badge := "LIVE" if _turnout_running else (("PASS" if disp_sec <= goal_sec else "OVER") if has_recorded else "STBY")
	_text(_board_img, badge, Vector2i(414, 196), 2, col)


func _push_board() -> void:
	_board_img.generate_mipmaps()
	_board_tex.update(_board_img)


## 5 x 7 pixel font, one string per glyph, rows top to bottom as base-32 digits (bit 4 = left pixel).
const GLYPHS: Dictionary = {
	"A": "EHHVHHH", "B": "UHHUHHU", "C": "EHGGGHE", "D": "UHHHHHU", "E": "VGGUGGV", "F": "VGGUGGG", "G": "EHGNHHF", "H": "HHHVHHH",
	"I": "E44444E", "J": "72222IC", "K": "HIKOKIH", "L": "GGGGGGV", "M": "HRLLHHH", "N": "HPLJHHH", "O": "EHHHHHE", "P": "UHHUGGG",
	"Q": "EHHHLID", "R": "UHHUKIH", "S": "FGGE11U", "T": "V444444", "U": "HHHHHHE", "V": "HHHHHA4", "W": "HHHLLRH", "X": "HHA4AHH",
	"Y": "HHA4444", "Z": "V1248GV", "0": "EHJLPHE", "1": "4C4444E", "2": "EH168GV", "3": "U11E11U", "4": "26AIV22", "5": "VGU11HE",
	"6": "EGGUHHE", "7": "V124888", "8": "EHHEHHE", "9": "EHHF11E", "|": "4444444", "—": "000V000", "-": "000E000", ":": "0440440",
	".": "00000CC", ",": "0000C48", "/": "11248GG", "&": "CIK8LID", "'": "4480000", "#": "AAVAVAA", "(": "2488842", ")": "8422248",
}


static func _text(img: Image, txt: String, at: Vector2i, px: int, col: Color) -> void:
	var x := at.x
	for ch in txt:
		var rows: String = GLYPHS.get(ch, "")
		for r in range(rows.length()):
			var bits := "0123456789ABCDEFGHIJKLMNOPQRSTUV".find(rows[r])
			for b in range(5):
				if bits & (16 >> b):
					img.fill_rect(Rect2i(x + b * px, at.y + r * px, px, px), col)
		x += 6 * px


# =============================================================================
# SHARED HELPERS
# =============================================================================

func _make_materials() -> void:
	_mat_oak = StandardMaterial3D.new()
	_mat_oak.albedo_color = Color(0.44, 0.28, 0.14)
	_mat_oak.roughness = 0.48

	_mat_oak_dark = StandardMaterial3D.new()
	_mat_oak_dark.albedo_color = Color(0.24, 0.14, 0.07)
	_mat_oak_dark.roughness = 0.52

	_mat_steel = StandardMaterial3D.new()
	_mat_steel.albedo_color = Color(0.11, 0.12, 0.13)
	_mat_steel.metallic = 0.80
	_mat_steel.roughness = 0.42

	_mat_stainless = StandardMaterial3D.new()
	_mat_stainless.albedo_color = Color(0.74, 0.76, 0.79)
	_mat_stainless.metallic = 0.90
	_mat_stainless.roughness = 0.26

	_mat_brass = StandardMaterial3D.new()
	_mat_brass.albedo_color = Color(0.82, 0.60, 0.20)
	_mat_brass.metallic = 0.92
	_mat_brass.roughness = 0.24

	_mat_leather = StandardMaterial3D.new()
	_mat_leather.albedo_color = Color(0.16, 0.08, 0.045)
	_mat_leather.roughness = 0.46

	_mat_red = StandardMaterial3D.new()
	_mat_red.albedo_color = Color(0.62, 0.04, 0.04)
	_mat_red.roughness = 0.30

	_mat_ceramic = StandardMaterial3D.new()
	_mat_ceramic.albedo_color = Color(0.88, 0.87, 0.84)
	_mat_ceramic.roughness = 0.18

	_mat_coffee = StandardMaterial3D.new()
	_mat_coffee.albedo_color = Color(0.06, 0.03, 0.015)
	_mat_coffee.roughness = 0.12

	_mat_lamp_shade = StandardMaterial3D.new()
	_mat_lamp_shade.albedo_color = Color(0.98, 0.90, 0.72)
	_mat_lamp_shade.roughness = 0.65
	_mat_lamp_shade.emission_enabled = true
	_mat_lamp_shade.emission = Color(1.0, 0.86, 0.58)
	_mat_lamp_shade.emission_energy_multiplier = 2.2

	_mat_alarm_housing = StandardMaterial3D.new()
	_mat_alarm_housing.albedo_color = Color(0.14, 0.15, 0.17)
	_mat_alarm_housing.metallic = 0.65
	_mat_alarm_housing.roughness = 0.38

	_mat_alarm_led = StandardMaterial3D.new()
	_mat_alarm_led.albedo_color = Color(0.28, 0.02, 0.02)
	_mat_alarm_led.roughness = 0.18
	_mat_alarm_led.emission_enabled = true
	_mat_alarm_led.emission = Color(1.0, 0.06, 0.03)
	_mat_alarm_led.emission_energy_multiplier = 0.15

	_mat_wool_blanket = StandardMaterial3D.new()
	_mat_wool_blanket.albedo_color = Color(0.14, 0.19, 0.28)
	_mat_wool_blanket.roughness = 0.94

	_mat_wool_stripe = StandardMaterial3D.new()
	_mat_wool_stripe.albedo_color = Color(0.68, 0.12, 0.10)
	_mat_wool_stripe.roughness = 0.92

	_mat_clock_body = StandardMaterial3D.new()
	_mat_clock_body.albedo_color = Color(0.08, 0.09, 0.10)
	_mat_clock_body.roughness = 0.42

	_mat_clock_led = StandardMaterial3D.new()
	_mat_clock_led.albedo_color = Color(0.12, 0.04, 0.02)
	_mat_clock_led.roughness = 0.15
	_mat_clock_led.emission_enabled = true
	_mat_clock_led.emission = Color(0.95, 0.36, 0.08)
	_mat_clock_led.emission_energy_multiplier = 0.45

	_mat_board_frame = StandardMaterial3D.new()
	_mat_board_frame.albedo_color = Color(0.10, 0.11, 0.13)
	_mat_board_frame.metallic = 0.72
	_mat_board_frame.roughness = 0.34

	_mat_board_glass = StandardMaterial3D.new()
	_mat_board_glass.albedo_color = Color(0.03, 0.06, 0.10)
	_mat_board_glass.metallic = 0.12
	_mat_board_glass.roughness = 0.14
	_mat_board_glass.emission_enabled = true
	_mat_board_glass.emission = Color(0.04, 0.10, 0.16)
	_mat_board_glass.emission_energy_multiplier = 0.75

	_mat_namecard_bg = StandardMaterial3D.new()
	_mat_namecard_bg.albedo_color = Color(0.08, 0.09, 0.11)
	_mat_namecard_bg.metallic = 0.40
	_mat_namecard_bg.roughness = 0.36


func _load_scene(file: String) -> PackedScene:
	if _scene_cache.has(file):
		return _scene_cache[file] as PackedScene
	var path := DIR + file
	var sc: PackedScene = null
	if ResourceLoader.exists(path):
		sc = load(path) as PackedScene
	if sc == null:
		push_warning("Station9LivingInterior: missing or un-imported asset " + path)
	_scene_cache[file] = sc
	return sc


func _place(parent: Node3D, file: String, rel_pos: Vector3, yaw_deg: float = 0.0) -> Node3D:
	var sc := _load_scene(file)
	if sc == null:
		return null
	var inst := sc.instantiate() as Node3D
	inst.name = "%s_%d" % [file.get_basename(), placed_count]
	inst.position = rel_pos + Vector3(0.0, _z0, 0.0)
	inst.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	_configure_visuals(inst, false)
	parent.add_child(inst)
	placed_count += 1
	return inst


func _group(parent: Node3D, rel_pos: Vector3, yaw_deg: float) -> Node3D:
	var g := Node3D.new()
	g.position = rel_pos + Vector3(0.0, _z0, 0.0)
	g.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	parent.add_child(g)
	return g


func _configure_visuals(node: Node, cast_sh: bool) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = LAYER_WORLD
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gi.visibility_range_end = VIS_END
		gi.visibility_range_end_margin = VIS_MARGIN
	for c in node.get_children():
		_configure_visuals(c, cast_sh)


func _box(parent: Node3D, pos: Vector3, size: Vector3, mat: Material, rot_deg: Vector3 = Vector3.ZERO, cast_sh: bool = false) -> void:
	var bm := BoxMesh.new()
	bm.size = size
	bm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = bm
	mi.position = pos
	mi.rotation_degrees = rot_deg
	_configure_visuals(mi, cast_sh)
	parent.add_child(mi)


func _cyl(parent: Node3D, pos: Vector3, radius: float, height: float, mat: Material, cast_sh: bool = false) -> void:
	var cm := CylinderMesh.new()
	cm.top_radius = radius
	cm.bottom_radius = radius
	cm.height = height
	cm.radial_segments = 16
	cm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = cm
	mi.position = pos
	_configure_visuals(mi, cast_sh)
	parent.add_child(mi)


func _add_solid(body: StaticBody3D, rel_center: Vector3, size: Vector3) -> void:
	var bx := BoxShape3D.new()
	bx.size = size
	var cs := CollisionShape3D.new()
	cs.shape = bx
	cs.position = rel_center + Vector3(0.0, _z0, 0.0)
	body.add_child(cs)
	collider_count += 1


func _exit_tree() -> void:
	# Every mesh, light, body and collider added by this module lives under floor1_root / floor2_root,
	# which are children of self and are freed with the tree. No temporary GLB instances are kept after
	# _instantiate_glb() (GLB scenes are consumed into floor roots or freed in place there).
	# Drop our caches and shared refs so PackedScene, Image, ImageTexture and Material resources collect.
	_scene_cache.clear()
	_rooms.clear()
	_interior_light_bases.clear()
	_weather_ctrl = null
	_dispatch_mgr = null
	_pfr_gear = null
	_probe = null
	_bunk_beds.clear()
	_interactive_props.clear()
	_coffee_steam_emitters.clear()
	interior_lights.clear()
	alarm_bars.clear()
	alarm_light = null
	bay_alarm_light = null
	status_board_node = null
	_tube_mat = null
	_board_img = null
	_board_tex = null
	_body_f1 = null
	_body_f2 = null
	floor1_root = null
	floor2_root = null
