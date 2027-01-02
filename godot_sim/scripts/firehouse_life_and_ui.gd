class_name FirehouseLifeAndUI
extends CanvasLayer
## V11-F1 PORTLAND FIRE STATION 9 — QUICK GEAR & CREW ROLE POPUP MENU,
## GAME/DEV HUD SWITCHER, 12x SHIFT-SPEED CLOCK & FLOOR 2 DORM BUNK SLEEP/NAP!
##
## Features:
##   1. Quick Gear, Equipment & PF&R Crew Role Popup Menu ([I] key or HUD chip):
##      - Live Status Strip: Role, Uniform/Turnouts, Helmet Rank (YELLOW/RED/WHITE),
##        Scott SCBA Air PSI (4500 PSI) + On-Air status, Equipped Tool & Shift Clock Mode!
##      - 5 Authentic PF&R Crew Roles: DRIVER, OFFICER (Red Helmet), NOZZLE (Jump Seat behind Driver),
##        HYDRANT (Jump Seat behind Officer), and CHIEF C4 (White Helmet)!
##      - Exact Engine 9 local cab/jump-seat camera offsets via `get_engine9_seat_local_offset()`.
##      - Quick Gear Actions: Turnouts [B], On-Air SCBA [O], Helmet Rank cycle, Drop Tool [Q],
##        and Game HUD vs Dev Drawer [U]!
##      - Time & Weather Mode Switcher: LIVE REAL-TIME PORTLAND (1x), SHIFT SPEED (12x — 2 hrs = 24h Shift),
##        and FREEZE / MANUAL (with live time slider!).
##   2. Station 9 Floor 2 Dormitory Bunk Sleep / Nap System:
##      - Proximity detection around all Floor 2 bunks (X in [-8.8..+0.5], Y in [st9_z0+3.6..st9_z0+6.0], Z in [-0.5..+8.2]).
##      - [1] Take a 2-Hour Nap (smooth 1.4s fade-to-black, +2.0h shift clock, restores air/stamina).
##      - [2] Sleep Until Next Call (fade-to-black, +3.5..6.0h advance, red night-vision bunkroom alert
##        vignette + emits `wake_up_for_call` for instant BOEC 2-tone dispatch!).
##   3. V13 Shift & Career card in the [I] menu, and Station 9 routines (coffee, rig check, SCBA top-off).
##      Both need set_shift_systems(). The routines report what to refill; main.gd owns the tank and the air bottle.

signal menu_toggled(is_open: bool)
signal crew_role_changed(role_id: String)
signal turnout_toggle_requested()
signal on_air_toggle_requested()
signal wake_up_for_call()
signal time_scale_changed(mode: String)
signal helmet_rank_changed(rank: String)
signal hud_mode_toggled(dev_drawer_open: bool)
signal nap_completed(new_hour: float)
signal auto_dispatch_toggled(on: bool)
signal routine_completed(result: Dictionary)
signal turnout_benchmark_evaluated(seconds: float, benchmark_sec: float, passed: bool, is_ems: bool)

# 12x Shift Speed: 12 game seconds per real second = 1 game hour every 5 real minutes -> 2 real hrs = 24h shift!
const SHIFT_12X_HOURS_PER_SEC: float = 12.0 / 3600.0
const MAX_AIR_PSI: float = 4500.0
const SLEEP_FADE_TOTAL_SEC: float = 1.40
const ALERT_VIGNETTE_DURATION_SEC: float = 4.6
const ALERT_NIGHT_DURATION_SEC: float = 11.5
const ALERT_NIGHT_RED_HOLD_SEC: float = 4.2
const ROLLOUT_GRADE_HOLD_SEC: float = 5.5
const GEAR_FEEDBACK_HOLD_SEC: float = 2.0
const TURNOUT_BENCH_EMS_SEC: float = 60.0         # NFPA 1710 EMS turnout benchmark (60s)
const TURNOUT_BENCH_FIRE_SEC: float = 80.0        # NFPA 1710 Fire turnout benchmark (80s)
const SHIFTS: Array[String] = ["A", "B", "C"]

# Station 9 Floor 2 Dormitory Bunk Proximity Bounds (Y relative to world_data.st9_z0)
const DORM_X_MIN: float = -8.8
const DORM_X_MAX: float = 0.5
const DORM_Y_MIN: float = 3.6
const DORM_Y_MAX: float = 6.0
const DORM_Z_MIN: float = -0.5
const DORM_Z_MAX: float = 8.2

# Station 9 routines. Spots are (x, height above st9_z0, z), measured from the props they belong to.
const COFFEE_SPOTS: Array[Vector3] = [Vector3(-14.50, 4.19, 3.15), Vector3(-15.05, 0.16, 7.66)]   # F2 Bunn, F1 drip brewer
const COFFEE_REACH_M: float = 1.7
const COFFEE_BUFF_SEC: float = 600.0
const COFFEE_BUFF_MULT: float = 1.12
const SCBA_BENCH_MIN := Vector2(-4.4, -9.0)       # ready bench between the bays, centred on (-2.90, -7.40)
const SCBA_BENCH_MAX := Vector2(-1.4, -5.8)
const RIG_CHECK_XP: int = 25
const RIG_CHECK_EVERY_H: float = 24.0             # shift-clock hours
const RIG_TANK_GAL: float = 500.0
const RIG_NOSE_MIN := Vector2(-2.6, -7.2)         # Engine 9 local x/z, off the front bumper: clear of every
const RIG_NOSE_MAX := Vector2(2.6, -4.2)          # compartment and pump-panel reach, which also use [E]
const RIG_PARKED_POS := Vector3(-22.2, 0.08, -4.55)
const FLOOR_TOLERANCE_M: float = 1.2

# Authentic PF&R Engine 9 Crew Roles & Local Seat Camera Offsets
const CREW_ROLES: Array[Dictionary] = [
	{
		"id": "driver",
		"key": "1",
		"label": "DRIVER",
		"seat": "Front-Left Cab (Driver / Pump Operator)",
		"helmet": "yellow",
		"can_don_in_cab": false,
		"summary": "Drives Engine 9 & operates 1500 GPM Pump Panel",
		"seat_offset": Vector3(-0.62, 2.06, -3.26),
	},
	{
		"id": "officer",
		"key": "2",
		"label": "OFFICER",
		"seat": "Front-Right Cab (Company Officer)",
		"helmet": "red",
		"can_don_in_cab": false,
		"summary": "Company Officer — BOEC MDT CAD & 360 Size-Up (RED Helmet)",
		"seat_offset": Vector3(0.62, 2.06, -3.26),
	},
	{
		"id": "nozzle",
		"key": "3",
		"label": "NOZZLE",
		"seat": "Rear Jump Seat (Behind Driver)",
		"helmet": "yellow",
		"can_don_in_cab": true,
		"summary": "200-ft 1.75\" Preconnect #1 Attack Line (Don turnouts en route)",
		"seat_offset": Vector3(-0.62, 2.06, -1.95),
	},
	{
		"id": "hydrant",
		"key": "4",
		"label": "HYDRANT",
		"seat": "Rear Jump Seat (Behind Officer)",
		"helmet": "yellow",
		"can_don_in_cab": true,
		"summary": "Hydrant Wrench & 3\"/5\" Rear Supply Line (Don turnouts en route)",
		"seat_offset": Vector3(0.62, 2.06, -1.95),
	},
	{
		"id": "chief_c4",
		"key": "5",
		"label": "CHIEF C4",
		"seat": "Battalion Chief 4 Command Rig",
		"helmet": "white",
		"can_don_in_cab": false,
		"summary": "Battalion 4 Incident Command & Slide-Out Command Tray (WHITE Helmet)",
		"seat_offset": Vector3(0.62, 2.06, -3.26),
	},
]

const HELMET_RANKS: Array[String] = ["yellow", "red", "white"]

# Public API state
var is_menu_open: bool = false
var active_role: String = "driver"
var time_mode: String = "live"  # "live" | "shift_12x" | "manual"
var external_modal_open: bool = false

# Wired system references
var world_data: WorldData = null
var player: PlayerController = null
var weather_ctrl: WeatherLightingController = null
var hud: SimHUD = null
var career: Node = null            # IncidentCommandDebrief
var dispatch_mgr: Node = null      # DispatchManager
var engine9: Node3D = null

# Live firefighter gear state
var _tool_name: String = ""
var _in_turnouts: bool = false
var _on_air: bool = false
var _air_psi: float = MAX_AIR_PSI
var _helmet_rank: String = "yellow"
var _gear_state: String = "turnout_bunker"
var _gear_weight_lb: float = 63.5

# Internal UI & lifecycle state
var _is_setup: bool = false
var _bunk_modal_open: bool = false
var _sleep_active: bool = false
var _sleep_mode: String = ""       # "nap" | "call"
var _sleep_t: float = 0.0
var _sleep_midpoint_done: bool = false
var _sleep_delta_hours: float = 2.0
var _alert_vignette_t: float = 0.0
var _alert_vignette_dur: float = ALERT_VIGNETTE_DURATION_SEC
var _alert_is_night: bool = false
var _alert_amber_blend: float = 0.0
var _alert_from_bunk: bool = false
var _alert_banner_style_key: String = ""
var _turnout_active: bool = false
var _turnout_elapsed_s: float = 0.0
var _turnout_bench_s: float = TURNOUT_BENCH_FIRE_SEC
var _turnout_is_ems: bool = false
var _turnout_call_addr: String = ""
var _last_turnout_s: float = -1.0
var _last_turnout_passed: bool = false
var _rollout_grade_t: float = 0.0
var _gear_feedback_t: float = 0.0
var _gear_feedback_text: String = ""
var _gear_feedback_prog: float = 0.0
var _mouse_was_captured: bool = false
var _shift_apply_accum: float = 0.0
var _ui_clock_accum: float = 0.0
var _syncing_time_slider: bool = false
var _last_key_frame: int = -1
var _coffee_left_s: float = 0.0
var _shift_hours: float = 0.0          # shift clock since launch; naps count, scrubbing the slider does not
var _rig_check_at_h: float = -RIG_CHECK_EVERY_H

# V17 Apparatus Readiness & Seasonal Grille Wreath State
var _apparatus_override: Dictionary = {}
var _wreath_override: int = -1         # -1 = auto (calendar Nov 24..Jan 7 or Engine 9 rig state), 0 = off, 1 = on
var _siblings_checked: bool = false
var _sib_compartments: Node = null
var _sib_modular_hose: Node = null
var _sib_ladders: Node = null
var _sib_pump_panel: Node = null
var _sib_real_equip: Node = null
var _sib_living_interior: Node = null
var _sib_turnout_ctrl: Node = null
var _sib_pfr_gear: Node = null

# UI Nodes
var _ui_root: Control = null
var _quick_chip_btn: Button = null
var _menu_backdrop: ColorRect = null
var _menu_panel: PanelContainer = null
var _status_strip_lbl: RichTextLabel = null
var _apparatus_strip_lbl: RichTextLabel = null
var _role_btns: Dictionary = {}
var _time_btns: Dictionary = {}
var _manual_slider_box: HBoxContainer = null
var _manual_time_slider: HSlider = null
var _manual_time_lbl: Label = null
var _turnout_btn: Button = null
var _on_air_btn: Button = null
var _helmet_btn: Button = null
var _drop_btn: Button = null
var _hud_mode_btn: Button = null
var _career_lbl: RichTextLabel = null
var _career_bar: ProgressBar = null
var _auto_btn: Button = null
var _bunk_call_btn: Button = null

var _bunk_backdrop: ColorRect = null
var _bunk_panel: PanelContainer = null
var _bunk_time_lbl: Label = null

var _fade_overlay: ColorRect = null
var _fade_caption: Label = null
var _alert_overlay: ColorRect = null
var _alert_banner: PanelContainer = null
var _alert_label: Label = null
var _gear_feedback_panel: PanelContainer = null
var _gear_feedback_lbl: RichTextLabel = null
var _gear_feedback_bar: ProgressBar = null


# =============================================================================
# SETUP & PUBLIC API
# =============================================================================

func setup(wd: WorldData, player_ref: PlayerController, wx_ref: WeatherLightingController, hud_ref: SimHUD = null) -> void:
	name = "FirehouseLifeAndUI"
	layer = 32
	world_data = wd
	player = player_ref
	weather_ctrl = wx_ref
	hud = hud_ref
	if _is_setup:
		_refresh_all_ui()
		return
	_is_setup = true
	_build_ui()
	_resolve_apparatus_siblings()
	_refresh_all_ui()


## Connects the career save, live dispatch and the rig. Any of them may be null.
func set_shift_systems(career_ref: Node, dispatch_ref: Node, engine_ref: Node3D = null) -> void:
	career = career_ref
	dispatch_mgr = dispatch_ref
	engine9 = engine_ref
	if career != null and career.has_signal("career_updated"):
		if not career.is_connected("career_updated", _on_career_updated):
			career.connect("career_updated", _on_career_updated)
	_connect_dispatch_signals()
	_resolve_apparatus_siblings()
	_refresh_career_card()


func _connect_dispatch_signals() -> void:
	if not is_instance_valid(dispatch_mgr):
		return
	if dispatch_mgr.has_signal("call_activated") and not dispatch_mgr.is_connected("call_activated", _on_dispatch_call_activated):
		dispatch_mgr.connect("call_activated", _on_dispatch_call_activated)
	if dispatch_mgr.has_signal("turnout_completed") and not dispatch_mgr.is_connected("turnout_completed", _on_dispatch_turnout_completed):
		dispatch_mgr.connect("turnout_completed", _on_dispatch_turnout_completed)
	if dispatch_mgr.has_signal("call_cleared") and not dispatch_mgr.is_connected("call_cleared", _on_dispatch_call_cleared):
		dispatch_mgr.connect("call_cleared", _on_dispatch_call_cleared)


## Returns Portland Fire & Rescue's A / B / C 24-hour shift platoon currently on duty.
static func get_current_shift_platoon() -> String:
	return SHIFTS[posmod(floori(Time.get_unix_time_from_datetime_dict(Time.get_datetime_dict_from_system()) / 86400.0), 3)]


func _is_night_hours() -> bool:
	if weather_ctrl != null:
		var nf: Variant = weather_ctrl.get("night_factor")
		if nf != null and float(nf) >= 0.45:
			return true
		var h := float(weather_ctrl.time_of_day)
		return h < 6.5 or h >= 20.0
	return false


func _is_call_ems(call: Dictionary) -> bool:
	var ct := str(call.get("call_type", "")).to_lower()
	var cat := str(call.get("category", "")).to_lower()
	var grp := str(call.get("group", "")).to_lower()
	return ct.begins_with("medical") or ct == "ems" or "medical" in cat or "overdose" in cat or grp == "medical"


func _is_player_in_quarters() -> bool:
	if player != null and is_instance_valid(player):
		return DispatchManager.is_in_quarters(player.global_position)
	return true


## Triggered automatically on BOEC dispatch tone-out (or callable directly):
## starts the NFPA 1710 60s EMS / 80s Fire turnout stopwatch and ramps night-safe red->amber alerting.
func notify_dispatch_alarm(call: Dictionary) -> void:
	_resolve_apparatus_siblings()
	_turnout_is_ems = _is_call_ems(call)
	_turnout_bench_s = TURNOUT_BENCH_EMS_SEC if _turnout_is_ems else TURNOUT_BENCH_FIRE_SEC
	_turnout_call_addr = str(call.get("address", call.get("name", "FMA 09")))
	_turnout_elapsed_s = 0.0
	_rollout_grade_t = 0.0
	var from_q := bool(call.get("from_quarters", _is_player_in_quarters()))
	_turnout_active = from_q
	_alert_is_night = _is_night_hours()

	if is_instance_valid(_sib_living_interior) and _sib_living_interior.has_method("set_turnout_call_category"):
		_sib_living_interior.call("set_turnout_call_category", _turnout_is_ems)

	if from_q or _alert_from_bunk:
		_alert_vignette_dur = ALERT_NIGHT_DURATION_SEC if _alert_is_night else ALERT_VIGNETTE_DURATION_SEC
		_alert_vignette_t = _alert_vignette_dur
		_alert_amber_blend = 0.0
		_update_alert_vignette()
	_refresh_status_strip()


## Triggered when Engine 9 clears quarters: freezes the NFPA 1710 turnout stopwatch and surfaces pass/fail grade.
func notify_turnout_completed(seconds: float) -> void:
	var sec := maxf(0.0, seconds)
	_turnout_active = false
	_turnout_elapsed_s = sec
	_last_turnout_s = sec
	_last_turnout_passed = sec <= _turnout_bench_s
	_rollout_grade_t = ROLLOUT_GRADE_HOLD_SEC
	_alert_from_bunk = false
	_update_alert_vignette()
	_refresh_status_strip()
	turnout_benchmark_evaluated.emit(sec, _turnout_bench_s, _last_turnout_passed, _turnout_is_ems)


func clear_dispatch_alert() -> void:
	_turnout_active = false
	_turnout_elapsed_s = 0.0
	_turnout_call_addr = ""
	_rollout_grade_t = 0.0
	_alert_vignette_t = 0.0
	_alert_amber_blend = 0.0
	_alert_from_bunk = false
	_update_alert_vignette()
	_refresh_status_strip()


## Displays crisp tactile/HUD gear-donning feedback strip (progress 0..1) cleanly at bottom-center.
func set_gear_feedback_toast(stage_text: String, progress_01: float = -1.0, weight_lb: float = -1.0) -> void:
	_gear_feedback_text = stage_text
	if progress_01 >= 0.0:
		_gear_feedback_prog = clampf(progress_01, 0.0, 1.0)
	if weight_lb >= 0.0:
		_gear_weight_lb = weight_lb
	_gear_feedback_t = GEAR_FEEDBACK_HOLD_SEC if progress_01 >= 0.99 else 4.8
	_update_gear_feedback_strip()


## Returns live PF&R shift-status, night red->amber alert phase & NFPA 1710 turnout stopwatch telemetry.
func get_shift_and_turnout_status() -> Dictionary:
	var unit_st := "IN QUARTERS"
	if _turnout_active:
		unit_st = "TURNOUT SCRAMBLE"
	elif _has_active_call():
		unit_st = "RESPONDING"
	var phase := "idle"
	if _alert_vignette_t > 0.0:
		if _alert_is_night:
			phase = "red_alert" if _alert_amber_blend <= 0.02 else ("amber_turnout" if _alert_amber_blend >= 0.95 else "red_to_amber_ramp")
		else:
			phase = "red_alert"
	return {
		"shift_platoon": get_current_shift_platoon(),
		"unit_status": unit_st,
		"call_active": _has_active_call() or _turnout_active,
		"is_ems": _turnout_is_ems,
		"turnout_running": _turnout_active,
		"turnout_elapsed_s": _turnout_elapsed_s,
		"turnout_benchmark_s": _turnout_bench_s,
		"last_turnout_s": _last_turnout_s,
		"last_turnout_passed": _last_turnout_passed,
		"night_alert_active": _alert_vignette_t > 0.0 and _alert_is_night,
		"alert_phase": phase,
		"alert_amber_blend": _alert_amber_blend,
		"gear_state": _gear_state,
		"gear_weight_lb": _gear_weight_lb,
	}


func _on_dispatch_call_activated(call: Dictionary) -> void:
	notify_dispatch_alarm(call)


func _on_dispatch_turnout_completed(seconds: float) -> void:
	notify_turnout_completed(seconds)


func _on_dispatch_call_cleared() -> void:
	clear_dispatch_alert()


func _on_turnout_donning_feedback(_stage_id: String, stage_text: String, progress_01: float, weight_lb: float) -> void:
	set_gear_feedback_toast(stage_text, progress_01, weight_lb)


func _on_turnout_gear_state_changed(new_state: String, weight_lb: float) -> void:
	_gear_state = new_state
	_gear_weight_lb = weight_lb
	_refresh_status_strip()
	_update_gear_feedback_strip()


func toggle_gear_menu(force_state: int = -1) -> bool:
	if _sleep_active:
		return is_menu_open
	var target := (not is_menu_open) if force_state < 0 else (force_state > 0)
	if target == is_menu_open:
		return is_menu_open
	if target and _bunk_modal_open:
		_close_bunk_modal(false)

	is_menu_open = target
	if _menu_backdrop != null:
		_menu_backdrop.visible = is_menu_open
	if is_menu_open:
		_mouse_was_captured = (Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED)
		Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
		_refresh_all_ui()
	else:
		if _mouse_was_captured and not _bunk_modal_open:
			Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)
	menu_toggled.emit(is_menu_open)
	return is_menu_open


func near_dorm_bunk(player_pos: Vector3) -> bool:
	var z0 := world_data.st9_z0 if world_data else 48.60
	return player_pos.x >= DORM_X_MIN and player_pos.x <= DORM_X_MAX \
		and player_pos.y >= z0 + DORM_Y_MIN and player_pos.y <= z0 + DORM_Y_MAX \
		and player_pos.z >= DORM_Z_MIN and player_pos.z <= DORM_Z_MAX


func get_prompt_for_player(player_pos: Vector3) -> String:
	if _sleep_active or _bunk_modal_open or is_menu_open:
		return ""
	if near_dorm_bunk(player_pos):
		return "[E] Rest at Station 9 Bunk (Take Nap / Sleep Until Next Alarm)"
	match _routine_at(player_pos):
		"coffee":
			return "[E] Pour Fresh Stumptown Coffee (+12% Sprint Stamina Shift Buff)"
		"rig_check":
			return "[E] Perform Daily Engine 9 Rig Check (+25 Career XP & Full 500 Gal Tank)"
		"scba_topoff":
			return "[E] Top Off 3M Scott SCBA to 4500 PSI"
	return ""


## Runs the Station 9 routine at `wpos`: {"consumed": bool, "did": String, "msg": String}. `did` is "coffee",
## "rig_check", "scba_topoff", "bunk" or "". The caller shows `msg` and applies, when present:
## "refill_tank_gal" to the pump panel and "refill_psi" to the air bottle.
func interact_station_routine(wpos: Vector3) -> Dictionary:
	var out := {"consumed": false, "did": "", "msg": ""}
	if is_blocking_input():
		return out
	if interact_dorm_bunk(wpos):
		out["consumed"] = true
		out["did"] = "bunk"
		return out
	var did := _routine_at(wpos)
	if did == "":
		return out
	out["consumed"] = true
	out["did"] = did
	match did:
		"coffee":
			_coffee_left_s = COFFEE_BUFF_SEC
			out["msg"] = "FRESH STUMPTOWN COFFEE — +12% sprint for 10 minutes"
		"rig_check":
			_rig_check_at_h = _shift_hours
			out["refill_tank_gal"] = RIG_TANK_GAL
			out["msg"] = "ENGINE 9 RIG CHECK COMPLETE — 500 gal tank full"
			if career != null and career.has_method("add_career_xp"):
				career.call("add_career_xp", RIG_CHECK_XP)
				out["xp"] = RIG_CHECK_XP
				out["msg"] += ", +%d career XP" % RIG_CHECK_XP
		"scba_topoff":
			_air_psi = MAX_AIR_PSI
			out["refill_psi"] = MAX_AIR_PSI
			out["msg"] = "3M SCOTT SCBA TOPPED OFF — 4500 PSI"
			_refresh_status_strip()
	routine_completed.emit(out)
	return out


## 1.12 for 10 minutes after a coffee, otherwise 1.0.
func get_coffee_buff_mult() -> float:
	return COFFEE_BUFF_MULT if _coffee_left_s > 0.0 else 1.0


func get_coffee_buff_left_s() -> float:
	return _coffee_left_s


func is_rig_check_due() -> bool:
	return _shift_hours - _rig_check_at_h >= RIG_CHECK_EVERY_H


func set_live_auto_dispatch(on: bool) -> void:
	if dispatch_mgr == null or not dispatch_mgr.has_method("set_auto_dispatch_enabled"):
		return
	dispatch_mgr.call("set_auto_dispatch_enabled", on)
	_refresh_career_card()
	auto_dispatch_toggled.emit(on)


func is_live_auto_dispatch() -> bool:
	return dispatch_mgr != null and dispatch_mgr.get("auto_dispatch_enabled") == true


func _routine_at(p: Vector3) -> String:
	var z0 := world_data.st9_z0 if world_data else 48.60
	for spot in COFFEE_SPOTS:
		if absf(p.y - z0 - spot.y) <= FLOOR_TOLERANCE_M and Vector2(p.x - spot.x, p.z - spot.z).length() <= COFFEE_REACH_M:
			return "coffee"
	if absf(p.y - z0) > FLOOR_TOLERANCE_M:
		return ""
	if p.x >= SCBA_BENCH_MIN.x and p.x <= SCBA_BENCH_MAX.x and p.z >= SCBA_BENCH_MIN.y and p.z <= SCBA_BENCH_MAX.y:
		return "scba_topoff"
	if is_rig_check_due():
		var rig := engine9.global_transform if is_instance_valid(engine9) \
			else Transform3D(Basis(Vector3.UP, PI * 0.5), RIG_PARKED_POS + Vector3(0.0, z0, 0.0))
		var l := rig.affine_inverse() * p
		if DispatchManager.is_in_quarters(rig.origin) and l.x >= RIG_NOSE_MIN.x and l.x <= RIG_NOSE_MAX.x \
				and l.z >= RIG_NOSE_MIN.y and l.z <= RIG_NOSE_MAX.y:
			return "rig_check"
	return ""


func _has_active_call() -> bool:
	if dispatch_mgr == null:
		return false
	var c: Variant = dispatch_mgr.get("active_call")
	return c is Dictionary and not (c as Dictionary).is_empty()


func interact_dorm_bunk(player_pos: Vector3) -> bool:
	if _sleep_active or not near_dorm_bunk(player_pos):
		return false
	if is_menu_open:
		toggle_gear_menu(0)
	_open_bunk_modal()
	return true


func set_crew_role(role_id: String) -> void:
	var norm := role_id.strip_edges().to_lower()
	var meta := _find_role_meta(norm)
	if meta.is_empty():
		return
	active_role = String(meta["id"])
	_helmet_rank = String(meta["helmet"])
	_resolve_apparatus_siblings()
	if is_instance_valid(_sib_pfr_gear) and _sib_pfr_gear.has_method("sync_active_role_gear"):
		_sib_pfr_gear.call("sync_active_role_gear", active_role, _in_turnouts)
	_refresh_all_ui()
	crew_role_changed.emit(active_role)


func set_time_mode(mode: String) -> void:
	var norm := mode.strip_edges().to_lower()
	if norm != "live" and norm != "shift_12x" and norm != "manual":
		return
	time_mode = norm
	if weather_ctrl != null:
		weather_ctrl.auto_time_cycle = false
		if time_mode == "live":
			weather_ctrl.live_mode = true
		else:
			weather_ctrl.live_mode = false
	_refresh_all_ui()
	time_scale_changed.emit(time_mode)


## Cycles Shift Clock mode cleanly: LIVE (1x) -> SHIFT SPEED (12x) -> MANUAL -> LIVE.
func cycle_time_mode() -> String:
	var next_mode := "shift_12x"
	match time_mode:
		"live":
			next_mode = "shift_12x"
		"shift_12x":
			next_mode = "manual"
		_:
			next_mode = "live"
	set_time_mode(next_mode)
	return time_mode


## Optional explicit override for Engine 9 hose-bed, drop-down ladder-rack & seasonal wreath readiness in the [I] menu.
## Pass {} to return to live auto-sensing from Engine 9 / compartments / modular hose / ladders / pump panel.
func set_apparatus_readiness(info: Dictionary) -> void:
	_apparatus_override = info.duplicate() if info != null else {}
	_refresh_apparatus_readiness()


## Overrides seasonal Engine 9 holiday grille wreath indicator: -1 = auto (Nov 24 – Jan 7 or rig state), 0 = off, 1 = on.
func set_holiday_wreath_override(state: int) -> void:
	_wreath_override = clampi(state, -1, 1)
	_refresh_apparatus_readiness()


## Returns true during PF&R Station 9's traditional winter holiday wreath season
## (day after US Thanksgiving through January 10, matching Engine9RealEquipment).
func is_holiday_wreath_in_season(month_override: int = -1, day_override: int = -1) -> bool:
	var dt := Time.get_date_dict_from_system()
	var year := int(dt.get("year", 2026))
	var month := month_override if month_override > 0 else int(dt.get("month", 1))
	var day := day_override if day_override > 0 else int(dt.get("day", 1))
	match month:
		12:
			return true
		1:
			return day <= 10
		11:
			var first := {"year": year, "month": Time.MONTH_NOVEMBER, "day": 1, "hour": 12, "minute": 0, "second": 0}
			var weekday: int = Time.get_datetime_dict_from_unix_time(Time.get_unix_time_from_datetime_dict(first))["weekday"]
			var tg_day := 1 + posmod(Time.WEEKDAY_THURSDAY - weekday, 7) + 21
			return day > tg_day
	return false


## Returns a clean snapshot of Engine 9 hose-bed, drop-down ladder-rack, booster tank & seasonal wreath readiness.
func get_apparatus_readiness_summary() -> Dictionary:
	return _collect_apparatus_readiness()


func get_engine9_seat_local_offset(role_id: String = "") -> Vector3:
	var lookup := active_role if role_id.is_empty() else role_id.strip_edges().to_lower()
	var meta := _find_role_meta(lookup)
	if not meta.is_empty():
		return meta["seat_offset"] as Vector3
	return Vector3(-0.62, 2.06, -3.26)


func get_role_meta(role_id: String = "") -> Dictionary:
	var lookup := active_role if role_id.is_empty() else role_id.strip_edges().to_lower()
	var meta := _find_role_meta(lookup)
	return meta.duplicate() if not meta.is_empty() else CREW_ROLES[0].duplicate()


func update_live_gear_status(tool_name: String, in_turnouts: bool, on_air: bool, air_psi: float, helmet_rank: String) -> void:
	var norm_helmet := _normalize_helmet_rank(helmet_rank)
	var psi_clamped := clampf(air_psi, 0.0, MAX_AIR_PSI)
	var next_gear_state := "scba_on_air" if (in_turnouts and on_air) else ("turnout_bunker" if in_turnouts else "station_uniform")
	var next_weight := 65.0 if (in_turnouts and on_air) else (63.5 if in_turnouts else 0.0)
	if is_instance_valid(_sib_turnout_ctrl) and _sib_turnout_ctrl.has_method("get_gear_weight_lb"):
		next_weight = float(_sib_turnout_ctrl.call("get_gear_weight_lb"))
	var changed := (_tool_name != tool_name) or (_in_turnouts != in_turnouts) \
		or (_on_air != on_air) or (absf(_air_psi - psi_clamped) >= 1.0) or (_helmet_rank != norm_helmet) \
		or (_gear_state != next_gear_state) or (absf(_gear_weight_lb - next_weight) >= 0.4)
	_tool_name = tool_name
	_in_turnouts = in_turnouts
	_on_air = on_air
	_air_psi = psi_clamped
	_helmet_rank = norm_helmet
	_gear_state = next_gear_state
	_gear_weight_lb = next_weight
	if changed:
		_refresh_status_strip()
		_refresh_quick_chip()
		_refresh_action_buttons()


func is_blocking_input() -> bool:
	return is_menu_open or _bunk_modal_open or _sleep_active


func is_bunk_modal_open() -> bool:
	return _bunk_modal_open


func is_sleeping() -> bool:
	return _sleep_active


func cycle_helmet_rank() -> String:
	var idx := HELMET_RANKS.find(_helmet_rank)
	_helmet_rank = HELMET_RANKS[(idx + 1) % HELMET_RANKS.size()]
	_refresh_status_strip()
	_refresh_quick_chip()
	_refresh_action_buttons()
	helmet_rank_changed.emit(_helmet_rank)
	return _helmet_rank


func toggle_dev_drawer(force_state: int = -1) -> bool:
	if hud == null or hud.controls_drawer == null:
		return false
	var cur_open := hud.controls_drawer.visible
	var want_open := (not cur_open) if force_state < 0 else (force_state > 0)
	if want_open != cur_open:
		hud.toggle_drawer()
	_refresh_action_buttons()
	hud_mode_toggled.emit(hud.controls_drawer.visible)
	return hud.controls_drawer.visible


## Advances the 12x shift clock by `delta` real seconds and returns the new `time_of_day` in hours.
func step_shift_clock(delta: float) -> float:
	if weather_ctrl == null:
		return 0.0
	if time_mode != "shift_12x" or _sleep_active:
		return weather_ctrl.time_of_day
	weather_ctrl.live_mode = false
	weather_ctrl.auto_time_cycle = false
	weather_ctrl.time_of_day = fposmod(weather_ctrl.time_of_day + delta * SHIFT_12X_HOURS_PER_SEC, 24.0)
	_shift_apply_accum += delta
	if _shift_apply_accum >= 0.25 or delta >= 0.25:
		_shift_apply_accum = 0.0
		weather_ctrl.apply_all()
	return weather_ctrl.time_of_day


## Starts the smooth 1.4s 2-Hour Nap fade (+2.0h clock + restores SCBA/stamina). `instant = true` completes synchronously.
func start_nap_2h(instant: bool = false) -> void:
	_close_bunk_modal(false)
	_begin_sleep_sequence("nap", 2.0, instant)


## Starts Sleep Until Next Call (+3.5..6.0h shift clock + red bunkroom alert vignette + emits `wake_up_for_call`).
func start_sleep_until_call(instant: bool = false) -> void:
	_close_bunk_modal(false)
	var advance_h := randf_range(3.5, 6.0)
	if weather_ctrl != null:
		# Nudge afternoon/evening sleeps smoothly into night or pre-dawn alarm hours when within range
		var cur_h := weather_ctrl.time_of_day
		if cur_h >= 16.5 and cur_h <= 19.0:
			advance_h = randf_range(4.2, 5.8)
	_begin_sleep_sequence("call", advance_h, instant)


## Call from main._input() first so hotkeys (I, Esc, 1-5) inside the popup/bunk modal cleanly take priority.
func handle_key_event(event: InputEventKey) -> bool:
	if event == null or not event.pressed or event.echo:
		return false
	var cur_frame := Engine.get_process_frames()
	if cur_frame == _last_key_frame:
		return is_blocking_input()

	if _sleep_active:
		_last_key_frame = cur_frame
		return true

	# 1. Bunk Rest Modal hotkeys
	if _bunk_modal_open:
		_last_key_frame = cur_frame
		match event.keycode:
			KEY_1:
				start_nap_2h()
				return true
			KEY_2:
				if not _has_active_call():
					start_sleep_until_call()
				return true
			KEY_ESCAPE, KEY_E:
				_close_bunk_modal(true)
				return true
		return true

	# 2. Quick Gear & Crew Role Popup Menu hotkeys
	if event.keycode == KEY_I:
		if not is_blocking_input() and external_modal_open:
			return false
		_last_key_frame = cur_frame
		toggle_gear_menu()
		return true

	if is_menu_open:
		_last_key_frame = cur_frame
		match event.keycode:
			KEY_ESCAPE:
				toggle_gear_menu(0)
				return true
			KEY_1:
				set_crew_role("driver")
				return true
			KEY_2:
				set_crew_role("officer")
				return true
			KEY_3:
				set_crew_role("nozzle")
				return true
			KEY_4:
				set_crew_role("hydrant")
				return true
			KEY_5:
				set_crew_role("chief_c4")
				return true
			KEY_B:
				turnout_toggle_requested.emit()
				return true
			KEY_O:
				on_air_toggle_requested.emit()
				return true
			KEY_Q:
				_trigger_drop_tool()
				return true
			KEY_U:
				toggle_dev_drawer()
				return true
			KEY_L:
				set_live_auto_dispatch(not is_live_auto_dispatch())
				return true
		return true

	return false


# =============================================================================
# ENGINE CALLBACKS
# =============================================================================

func _input(event: InputEvent) -> void:
	if not _is_setup:
		return
	if event is InputEventKey:
		var vp := get_viewport()
		if vp != null and vp.is_input_handled():
			return
		if handle_key_event(event as InputEventKey) and vp != null:
			vp.set_input_as_handled()


func _process(delta: float) -> void:
	if not _is_setup:
		return

	_coffee_left_s = maxf(0.0, _coffee_left_s - delta)
	_shift_hours += delta * (SHIFT_12X_HOURS_PER_SEC if time_mode == "shift_12x" else 1.0 / 3600.0)

	# 1. Advance 12x Shift-Speed Clock cleanly
	if time_mode == "shift_12x" and not _sleep_active:
		step_shift_clock(delta)

	# 2. Drive Bunk Nap / Sleep-Until-Call fade-to-black timeline
	if _sleep_active:
		_tick_sleep_sequence(delta)

	# 3. Drive live NFPA 1710 turnout stopwatch & night-vision red->amber station alerting vignette
	if _turnout_active:
		if is_instance_valid(dispatch_mgr) and dispatch_mgr.has_method("is_turnout_running") and dispatch_mgr.has_method("get_turnout_elapsed_s"):
			if bool(dispatch_mgr.call("is_turnout_running")):
				_turnout_elapsed_s = maxf(_turnout_elapsed_s, float(dispatch_mgr.call("get_turnout_elapsed_s")))
			else:
				_turnout_elapsed_s += delta
		else:
			_turnout_elapsed_s += delta
	if _rollout_grade_t > 0.0:
		_rollout_grade_t = maxf(0.0, _rollout_grade_t - delta)
	if _alert_vignette_t > 0.0:
		_alert_vignette_t = maxf(0.0, _alert_vignette_t - delta)
	if _turnout_active or _rollout_grade_t > 0.0 or _alert_vignette_t > 0.0 \
			or (_alert_overlay != null and _alert_overlay.visible) or (_alert_banner != null and _alert_banner.visible):
		_update_alert_vignette()

	# 3b. Drive crisp bottom-center gear-donning HUD feedback strip
	if _gear_feedback_t > 0.0:
		_gear_feedback_t = maxf(0.0, _gear_feedback_t - delta)
		_update_gear_feedback_strip()
	elif _gear_feedback_panel != null and _gear_feedback_panel.visible:
		_gear_feedback_panel.visible = false

	# 4. Periodic 2 Hz clock readout sync inside status strip & chip
	_ui_clock_accum += delta
	if _ui_clock_accum >= 0.50:
		_ui_clock_accum = 0.0
		_refresh_quick_chip()
		if is_menu_open:
			_refresh_status_strip()
			_refresh_apparatus_readiness()
			_refresh_career_card()
			_sync_manual_slider()
		elif _bunk_modal_open and _bunk_time_lbl != null and weather_ctrl != null:
			_bunk_time_lbl.text = "CURRENT STATION 9 CLOCK: %s  (%s)" % [weather_ctrl.get_time_string(), _time_mode_badge()]


# =============================================================================
# DORM BUNK SLEEP / NAP LIFECYCLE
# =============================================================================

func _open_bunk_modal() -> void:
	_bunk_modal_open = true
	_mouse_was_captured = (Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED)
	Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
	if _bunk_time_lbl != null and weather_ctrl != null:
		_bunk_time_lbl.text = "CURRENT STATION 9 CLOCK: %s  (%s)" % [weather_ctrl.get_time_string(), _time_mode_badge()]
	if _bunk_call_btn != null:
		_bunk_call_btn.disabled = _has_active_call()
		_bunk_call_btn.text = "[2] Sleep Until Next Alarm\n     " + ("Not available: Engine 9 is on a call" if _bunk_call_btn.disabled \
			else "Advances shift +3.5–6.0 hrs -> 2-Tone BOEC Alarm wakes crew!")
	if _bunk_backdrop != null:
		_bunk_backdrop.visible = true


func _close_bunk_modal(restore_cursor: bool) -> void:
	if not _bunk_modal_open:
		return
	_bunk_modal_open = false
	if _bunk_backdrop != null:
		_bunk_backdrop.visible = false
	if restore_cursor and _mouse_was_captured and not is_menu_open and not _sleep_active:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)


func _begin_sleep_sequence(mode: String, delta_hours: float, instant: bool) -> void:
	_sleep_mode = mode
	_sleep_delta_hours = delta_hours
	_sleep_t = 0.0
	_sleep_midpoint_done = false

	if instant:
		_execute_sleep_midpoint()
		_finish_sleep_sequence()
		return

	_sleep_active = true
	if _fade_overlay != null:
		_fade_overlay.visible = true
		_fade_overlay.color = Color(0.01, 0.015, 0.025, 0.0)
	if _fade_caption != null:
		_fade_caption.text = "RESTING AT STATION 9 BUNK (+2.0 HRS)..." if mode == "nap" else "SLEEPING IN STATION 9 DORM — AWAITING NEXT BOEC CALL..."
		_fade_caption.modulate = Color(1.0, 1.0, 1.0, 0.0)


func _tick_sleep_sequence(delta: float) -> void:
	_sleep_t += delta
	var half_t := SLEEP_FADE_TOTAL_SEC * 0.5
	var fade_edge := 0.45
	var alpha := 0.0
	if _sleep_t < fade_edge:
		alpha = clampf(_sleep_t / fade_edge, 0.0, 1.0)
	elif _sleep_t < SLEEP_FADE_TOTAL_SEC - fade_edge:
		alpha = 1.0
	else:
		alpha = clampf((SLEEP_FADE_TOTAL_SEC - _sleep_t) / fade_edge, 0.0, 1.0)

	if _fade_overlay != null:
		_fade_overlay.color = Color(0.01, 0.015, 0.025, alpha)
	if _fade_caption != null:
		_fade_caption.modulate = Color(0.95, 0.97, 1.0, alpha)

	if not _sleep_midpoint_done and _sleep_t >= half_t:
		_execute_sleep_midpoint()

	if _sleep_t >= SLEEP_FADE_TOTAL_SEC:
		_finish_sleep_sequence()


func _execute_sleep_midpoint() -> void:
	_sleep_midpoint_done = true
	_shift_hours += _sleep_delta_hours
	var new_hour := 0.0
	if weather_ctrl != null:
		new_hour = fposmod(weather_ctrl.time_of_day + _sleep_delta_hours, 24.0)
		weather_ctrl.set_time_of_day(new_hour)
		# Keep shift_12x active if user was in shift speed; if live, shift to manual so nap time persists!
		if time_mode == "live":
			time_mode = "manual"
			time_scale_changed.emit(time_mode)

	# Restore SCBA cylinder / crew readiness on rest
	_air_psi = MAX_AIR_PSI
	_refresh_all_ui()

	if _sleep_mode == "call":
		_alert_from_bunk = true
		_alert_is_night = _is_night_hours()
		_alert_vignette_dur = ALERT_NIGHT_DURATION_SEC if _alert_is_night else ALERT_VIGNETTE_DURATION_SEC
		_alert_vignette_t = _alert_vignette_dur
		_alert_amber_blend = 0.0
		_update_alert_vignette()
		wake_up_for_call.emit()
	else:
		nap_completed.emit(new_hour)


func _finish_sleep_sequence() -> void:
	_sleep_active = false
	if _fade_overlay != null:
		_fade_overlay.visible = false
	if _mouse_was_captured and not is_menu_open and not _bunk_modal_open:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)


func _update_alert_vignette() -> void:
	if _alert_overlay == null or _alert_banner == null or _alert_label == null:
		return

	# A. Screen-edge night-vision red -> warm amber alert vignette
	if _alert_vignette_t > 0.0:
		var elapsed := _alert_vignette_dur - _alert_vignette_t
		var rise := smoothstep(0.0, 0.85 if _alert_is_night else 0.35, elapsed)
		var env_fade := clampf(_alert_vignette_t / 1.4, 0.0, 1.0)
		var amber := smoothstep(ALERT_NIGHT_RED_HOLD_SEC, _alert_vignette_dur - 1.5, elapsed) if _alert_is_night else 0.0
		_alert_amber_blend = amber
		var pulse_freq := lerpf(5.2, 2.2, amber) if _alert_is_night else 7.0
		var pulse := lerpf(0.58, 0.82, amber) + lerpf(0.42, 0.18, amber) * sin(elapsed * pulse_freq)
		var vig_col := Color(0.86, 0.08, 0.05).lerp(Color(0.95, 0.50, 0.14), amber)
		var max_alpha := lerpf(0.20, 0.11, amber) if _alert_is_night else 0.22
		_alert_overlay.visible = true
		_alert_overlay.color = Color(vig_col.r, vig_col.g, vig_col.b, max_alpha * pulse * rise * env_fade)
	else:
		_alert_amber_blend = 0.0
		_alert_overlay.visible = false

	# B. Live Shift-Status & NFPA 1710 (60s EMS / 80s Fire) Turnout Stopwatch Banner
	var shift_tag := "%s-SHIFT" % get_current_shift_platoon()
	var cat_tag := "NFPA 1710 EMS" if _turnout_is_ems else "NFPA 1710 FIRE"
	if _turnout_active:
		_alert_banner.visible = true
		_alert_banner.modulate = Color(1.0, 1.0, 1.0, 1.0)
		@warning_ignore("integer_division")
		var e_m := int(_turnout_elapsed_s) / 60
		@warning_ignore("integer_division")
		var e_s := int(_turnout_elapsed_s) % 60
		@warning_ignore("integer_division")
		var b_m := int(_turnout_bench_s) / 60
		@warning_ignore("integer_division")
		var b_s := int(_turnout_bench_s) % 60
		var mode_tag := "NIGHT RED->AMBER ALERT" if _alert_is_night else "BOEC 2-TONE ALARM"
		var pole_hint := "  |  HIT THE BRASS POLE!" if _alert_from_bunk else ""
		_alert_label.text = "%s  |  %s  |  TURNOUT %02d:%02d / %02d:%02d (%s)%s" % [
			shift_tag, mode_tag, e_m, e_s, b_m, b_s, cat_tag, pole_hint
		]
		var over := _turnout_elapsed_s > _turnout_bench_s
		var warn := _turnout_elapsed_s > (_turnout_bench_s - 15.0)
		var skey := "over" if over else ("warn" if warn else "ok")
		if skey != _alert_banner_style_key:
			_alert_banner_style_key = skey
			var border_col := Color(1.0, 0.28, 0.22, 0.90) if over else (Color(1.0, 0.72, 0.20, 0.90) if warn else Color(0.28, 0.94, 0.56, 0.85))
			var bg_col := Color(0.32, 0.04, 0.04, 0.92) if over else (Color(0.26, 0.14, 0.03, 0.92) if warn else Color(0.05, 0.18, 0.12, 0.90))
			_alert_banner.add_theme_stylebox_override("panel", _panel_style(bg_col, border_col, 8, 8))
			_alert_label.add_theme_color_override("font_color", Color(1.0, 0.84, 0.78) if over else (Color(1.0, 0.90, 0.68) if warn else Color(0.84, 1.0, 0.90)))
	elif _rollout_grade_t > 0.0 and _last_turnout_s >= 0.0:
		var fade := clampf(_rollout_grade_t / 1.0, 0.0, 1.0)
		_alert_banner.visible = true
		_alert_banner.modulate = Color(1.0, 1.0, 1.0, fade)
		@warning_ignore("integer_division")
		var r_m := int(_last_turnout_s) / 60
		@warning_ignore("integer_division")
		var r_s := int(_last_turnout_s) % 60
		var verdict := ""
		if _last_turnout_passed:
			verdict = "%s PASS · GOLD <60s!" % cat_tag if _last_turnout_s < 60.0 else "%s PASS <=%ds" % [cat_tag, int(_turnout_bench_s)]
		else:
			verdict = "OVER %s %ds BENCHMARK" % [cat_tag, int(_turnout_bench_s)]
		_alert_label.text = "%s  |  ENGINE 9 ROLLING — TURNOUT %02d:%02d (%s)" % [shift_tag, r_m, r_s, verdict]
		var gkey := "grade_pass" if _last_turnout_passed else "grade_fail"
		if gkey != _alert_banner_style_key:
			_alert_banner_style_key = gkey
			var g_bg := Color(0.05, 0.22, 0.13, 0.92) if _last_turnout_passed else Color(0.32, 0.05, 0.04, 0.92)
			var g_bd := Color(0.30, 0.96, 0.58, 0.88) if _last_turnout_passed else Color(1.0, 0.32, 0.24, 0.88)
			_alert_banner.add_theme_stylebox_override("panel", _panel_style(g_bg, g_bd, 8, 8))
			_alert_label.add_theme_color_override("font_color", Color(0.86, 1.0, 0.92) if _last_turnout_passed else Color(1.0, 0.84, 0.78))
	elif _alert_vignette_t > 0.0:
		var env_fade := clampf(_alert_vignette_t / 1.1, 0.0, 1.0)
		_alert_banner.visible = true
		_alert_banner.modulate = Color(1.0, 1.0, 1.0, env_fade)
		_alert_label.text = "%s  |  BOEC 2-TONE ALARM — STATION 9 ENGINE 9 RESPONDING! HIT THE BRASS FIRE POLE!" % shift_tag
		if _alert_banner_style_key != "bunk":
			_alert_banner_style_key = "bunk"
			_alert_banner.add_theme_stylebox_override("panel", _panel_style(Color(0.32, 0.03, 0.03, 0.90), Color(1.0, 0.28, 0.22, 0.85), 8, 8))
			_alert_label.add_theme_color_override("font_color", Color(1.0, 0.88, 0.72))
	else:
		_alert_banner.visible = false


func _update_gear_feedback_strip() -> void:
	if _gear_feedback_panel == null or _gear_feedback_lbl == null or _gear_feedback_bar == null:
		return
	if _gear_feedback_t <= 0.0 or _gear_feedback_text.is_empty():
		_gear_feedback_panel.visible = false
		return
	_gear_feedback_panel.visible = true
	var fade := clampf(_gear_feedback_t / 0.65, 0.0, 1.0)
	_gear_feedback_panel.modulate = Color(1.0, 1.0, 1.0, fade)
	var state_badge := "SCBA ON AIR" if _gear_state == "scba_on_air" else ("TURNOUT BUNKER" if _gear_state == "turnout_bunker" else "STATION UNIFORM")
	var state_col := "#4df29c" if _gear_state == "scba_on_air" else ("#ffd04d" if _gear_state == "turnout_bunker" else "#8ec8ff")
	_gear_feedback_lbl.text = "[center][color=%s][b]%s[/b][/color] [color=#8fa4bd](%.1f lb)[/color]  ·  %s[/center]" % [
		state_col, state_badge, _gear_weight_lb, _gear_feedback_text
	]
	_gear_feedback_bar.value = clampf(_gear_feedback_prog, 0.0, 1.0)


# =============================================================================
# UI CONSTRUCTION (DARK-GLASS AAA TACTICAL OVERLAYS)
# =============================================================================

func _panel_style(bg := Color(0.05, 0.08, 0.13, 0.90), border := Color(1.0, 1.0, 1.0, 0.18), radius := 10, pad := 14) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


func _btn_style(bg: Color, border: Color, radius := 6) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(7)
	return sb


func _build_ui() -> void:
	_ui_root = Control.new()
	_ui_root.name = "FirehouseLifeRoot"
	_ui_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_ui_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_ui_root)

	_build_quick_hud_chip()
	_build_gear_and_role_popup()
	_build_bunk_rest_modal()
	_build_sleep_and_alert_overlays()


func _build_quick_hud_chip() -> void:
	## Redundant bottom-right Game HUD button — hidden/disabled by default because SimHUD's top-right
	## status_pill already displays role/time/SCBA cleanly without overlapping FLIR TIC, BOEC CAD, or Mobile Touch.
	_quick_chip_btn = Button.new()
	_quick_chip_btn.name = "QuickGearChip"
	_quick_chip_btn.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_quick_chip_btn.offset_left = -320
	_quick_chip_btn.offset_right = -18
	_quick_chip_btn.offset_top = -96
	_quick_chip_btn.offset_bottom = -62
	_quick_chip_btn.focus_mode = Control.FOCUS_NONE
	_quick_chip_btn.visible = false
	_quick_chip_btn.disabled = true
	_quick_chip_btn.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_quick_chip_btn.add_theme_font_size_override("font_size", 11)
	_quick_chip_btn.add_theme_stylebox_override("normal", _btn_style(Color(0.05, 0.08, 0.13, 0.80), Color(1.0, 0.65, 0.25, 0.45), 7))
	_quick_chip_btn.add_theme_stylebox_override("hover", _btn_style(Color(0.10, 0.15, 0.23, 0.90), Color(1.0, 0.78, 0.30, 0.80), 7))
	_quick_chip_btn.pressed.connect(func(): toggle_gear_menu())
	_ui_root.add_child(_quick_chip_btn)


func _build_gear_and_role_popup() -> void:
	_menu_backdrop = ColorRect.new()
	_menu_backdrop.name = "GearMenuBackdrop"
	_menu_backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_menu_backdrop.color = Color(0.01, 0.02, 0.04, 0.48)
	_menu_backdrop.visible = false
	_ui_root.add_child(_menu_backdrop)

	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_menu_backdrop.add_child(center)

	_menu_panel = PanelContainer.new()
	_menu_panel.name = "QuickGearRoleCard"
	_menu_panel.custom_minimum_size = Vector2(640, 0)
	_menu_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.045, 0.070, 0.115, 0.94), Color(1.0, 0.38, 0.26, 0.52), 12, 16))
	center.add_child(_menu_panel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 10)
	_menu_panel.add_child(vb)

	# Header Row
	var hdr := HBoxContainer.new()
	vb.add_child(hdr)
	var title := Label.new()
	title.text = "PORTLAND FIRE STATION 9  —  CREW ROLE, GEAR & SHIFT OPS"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override("font_size", 14)
	title.add_theme_color_override("font_color", Color(1.0, 0.48, 0.36))
	hdr.add_child(title)

	var close_btn := Button.new()
	close_btn.text = "CLOSE [I / ESC]"
	close_btn.focus_mode = Control.FOCUS_NONE
	close_btn.add_theme_font_size_override("font_size", 11)
	close_btn.pressed.connect(func(): toggle_gear_menu(0))
	hdr.add_child(close_btn)

	# Live Status Strip
	var strip_pc := PanelContainer.new()
	strip_pc.add_theme_stylebox_override("panel", _panel_style(Color(0.025, 0.042, 0.072, 0.92), Color(0.28, 0.78, 0.98, 0.34), 8, 10))
	vb.add_child(strip_pc)

	_status_strip_lbl = RichTextLabel.new()
	_status_strip_lbl.bbcode_enabled = true
	_status_strip_lbl.fit_content = true
	_status_strip_lbl.scroll_active = false
	_status_strip_lbl.add_theme_font_size_override("normal_font_size", 12)
	strip_pc.add_child(_status_strip_lbl)

	# Engine 9 Hose-Bed, Hydraulic Drop-Down Ladder Rack & Seasonal Holiday Wreath Readiness Strip
	var app_pc := PanelContainer.new()
	app_pc.name = "Engine9ApparatusReadinessCard"
	app_pc.add_theme_stylebox_override("panel", _panel_style(Color(0.032, 0.048, 0.078, 0.92), Color(1.0, 0.42, 0.28, 0.36), 8, 9))
	vb.add_child(app_pc)

	_apparatus_strip_lbl = RichTextLabel.new()
	_apparatus_strip_lbl.name = "Engine9ApparatusReadinessLabel"
	_apparatus_strip_lbl.bbcode_enabled = true
	_apparatus_strip_lbl.fit_content = true
	_apparatus_strip_lbl.scroll_active = false
	_apparatus_strip_lbl.add_theme_font_size_override("normal_font_size", 11)
	_apparatus_strip_lbl.add_theme_font_size_override("bold_font_size", 11)
	app_pc.add_child(_apparatus_strip_lbl)

	# Shift & Career card
	vb.add_child(_section_lbl("SHIFT & CAREER"))
	var career_pc := PanelContainer.new()
	career_pc.name = "ShiftCareerCard"
	career_pc.add_theme_stylebox_override("panel", _panel_style(Color(0.060, 0.052, 0.030, 0.92), Color(1.0, 0.80, 0.30, 0.40), 8, 10))
	vb.add_child(career_pc)
	var career_vb := VBoxContainer.new()
	career_vb.add_theme_constant_override("separation", 6)
	career_pc.add_child(career_vb)
	_career_lbl = RichTextLabel.new()
	_career_lbl.bbcode_enabled = true
	_career_lbl.fit_content = true
	_career_lbl.scroll_active = false
	_career_lbl.add_theme_font_size_override("normal_font_size", 12)
	_career_lbl.add_theme_font_size_override("bold_font_size", 12)
	career_vb.add_child(_career_lbl)
	_career_bar = ProgressBar.new()
	_career_bar.max_value = 1.0
	_career_bar.step = 0.0
	_career_bar.show_percentage = false
	_career_bar.custom_minimum_size = Vector2(0, 6)
	_career_bar.add_theme_font_size_override("font_size", 1)
	_career_bar.add_theme_stylebox_override("background", _bar_style(Color(1.0, 1.0, 1.0, 0.12)))
	_career_bar.add_theme_stylebox_override("fill", _bar_style(Color(1.0, 0.80, 0.30)))
	career_vb.add_child(_career_bar)
	_auto_btn = _make_action_btn(career_vb, "", func(): set_live_auto_dispatch(not is_live_auto_dispatch()))

	# Section 1: PF&R Engine 9 & Battalion 4 Crew Roles
	vb.add_child(_section_lbl("ENGINE 9 & BATTALION 4 CREW ROLES  (HOTKEYS 1–5)"))
	var role_grid := GridContainer.new()
	role_grid.columns = 2
	role_grid.add_theme_constant_override("h_separation", 8)
	role_grid.add_theme_constant_override("v_separation", 6)
	vb.add_child(role_grid)

	for r: Dictionary in CREW_ROLES:
		var rid: String = r["id"]
		var btn := Button.new()
		btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		btn.focus_mode = Control.FOCUS_NONE
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.add_theme_font_size_override("font_size", 11)
		btn.text = "[%s] %s — %s\n     %s" % [r["key"], r["label"], r["seat"], r["summary"]]
		btn.pressed.connect(func(): set_crew_role(rid))
		role_grid.add_child(btn)
		_role_btns[rid] = btn

	# Section 2: Quick Gear & HUD Actions
	vb.add_child(_section_lbl("QUICK GEAR, SCBA & HUD CONTROLS"))
	var act_grid := GridContainer.new()
	act_grid.columns = 3
	act_grid.add_theme_constant_override("h_separation", 8)
	act_grid.add_theme_constant_override("v_separation", 6)
	vb.add_child(act_grid)

	_turnout_btn = _make_action_btn(act_grid, "Turnouts / Uniform [B]", func(): turnout_toggle_requested.emit())
	_on_air_btn = _make_action_btn(act_grid, "Scott SCBA On-Air [O]", func(): on_air_toggle_requested.emit())
	_helmet_btn = _make_action_btn(act_grid, "Helmet Rank: YELLOW", func(): cycle_helmet_rank())
	_drop_btn = _make_action_btn(act_grid, "Drop Equipped Tool [Q]", func(): _trigger_drop_tool())
	_hud_mode_btn = _make_action_btn(act_grid, "HUD: Game / Dev Drawer [U]", func(): toggle_dev_drawer())
	_make_action_btn(act_grid, "Swap 3P Shoulder", func():
		if player != null and is_instance_valid(player) and player.has_method("swap_camera_shoulder"):
			player.swap_camera_shoulder()
	)

	# Section 3: Time & Weather Shift Clock Switcher
	vb.add_child(_section_lbl("PORTLAND SHIFT CLOCK & WEATHER MODE"))
	var time_row := HBoxContainer.new()
	time_row.add_theme_constant_override("separation", 8)
	vb.add_child(time_row)

	var modes := [
		["live", "LIVE REAL-TIME PDX (1×)"],
		["shift_12x", "SHIFT SPEED (12× — 2h=24h)"],
		["manual", "FREEZE / MANUAL"],
	]
	for m in modes:
		var mid: String = m[0]
		var tb := Button.new()
		tb.text = m[1]
		tb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		tb.focus_mode = Control.FOCUS_NONE
		tb.add_theme_font_size_override("font_size", 11)
		tb.pressed.connect(func(): set_time_mode(mid))
		time_row.add_child(tb)
		_time_btns[mid] = tb

	# Manual Time-of-Day Slider (active in Manual mode, always interactive to scrub time)
	_manual_slider_box = HBoxContainer.new()
	_manual_slider_box.add_theme_constant_override("separation", 8)
	vb.add_child(_manual_slider_box)

	_manual_time_lbl = Label.new()
	_manual_time_lbl.text = "Manual Time: 15:12"
	_manual_time_lbl.custom_minimum_size = Vector2(130, 0)
	_manual_time_lbl.add_theme_font_size_override("font_size", 11)
	_manual_slider_box.add_child(_manual_time_lbl)

	_manual_time_slider = HSlider.new()
	_manual_time_slider.min_value = 0.0
	_manual_time_slider.max_value = 23.95
	_manual_time_slider.step = 0.05
	_manual_time_slider.value = 15.2
	_manual_time_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_manual_time_slider.focus_mode = Control.FOCUS_NONE
	_manual_time_slider.value_changed.connect(func(v: float):
		if _syncing_time_slider:
			return
		if time_mode != "manual":
			set_time_mode("manual")
		if weather_ctrl != null:
			weather_ctrl.set_time_of_day(v)
		_refresh_status_strip()
		if _manual_time_lbl != null and weather_ctrl != null:
			_manual_time_lbl.text = "Manual Time: %s" % weather_ctrl.get_time_string()
	)
	_manual_slider_box.add_child(_manual_time_slider)


func _build_bunk_rest_modal() -> void:
	_bunk_backdrop = ColorRect.new()
	_bunk_backdrop.name = "DormBunkBackdrop"
	_bunk_backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_bunk_backdrop.color = Color(0.01, 0.02, 0.04, 0.56)
	_bunk_backdrop.visible = false
	_ui_root.add_child(_bunk_backdrop)

	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_bunk_backdrop.add_child(center)

	_bunk_panel = PanelContainer.new()
	_bunk_panel.name = "DormBunkModal"
	_bunk_panel.custom_minimum_size = Vector2(460, 0)
	_bunk_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.04, 0.07, 0.11, 0.95), Color(0.28, 0.96, 0.56, 0.55), 12, 18))
	center.add_child(_bunk_panel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 10)
	_bunk_panel.add_child(vb)

	var title := Label.new()
	title.text = "STATION 9 DORMITORY — FLOOR 2 BUNKS"
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	title.add_theme_font_size_override("font_size", 15)
	title.add_theme_color_override("font_color", Color(0.36, 0.96, 0.62))
	vb.add_child(title)

	_bunk_time_lbl = Label.new()
	_bunk_time_lbl.text = "CURRENT STATION 9 CLOCK: 15:12"
	_bunk_time_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_bunk_time_lbl.add_theme_font_size_override("font_size", 12)
	_bunk_time_lbl.add_theme_color_override("font_color", Color(0.78, 0.86, 0.95))
	vb.add_child(_bunk_time_lbl)

	var nap_btn := Button.new()
	nap_btn.text = "[1] Take a 2-Hour Nap\n     Advances shift clock +2.0 hrs & restores stamina / SCBA air"
	nap_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	nap_btn.focus_mode = Control.FOCUS_NONE
	nap_btn.add_theme_font_size_override("font_size", 12)
	nap_btn.add_theme_stylebox_override("normal", _btn_style(Color(0.08, 0.15, 0.22, 0.92), Color(0.28, 0.88, 1.0, 0.55)))
	nap_btn.pressed.connect(func(): start_nap_2h())
	vb.add_child(nap_btn)

	var call_btn := Button.new()
	_bunk_call_btn = call_btn
	call_btn.text = "[2] Sleep Until Next Alarm\n     Advances shift +3.5–6.0 hrs -> 2-Tone BOEC Alarm wakes crew!"
	call_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	call_btn.focus_mode = Control.FOCUS_NONE
	call_btn.add_theme_font_size_override("font_size", 12)
	call_btn.add_theme_stylebox_override("normal", _btn_style(Color(0.22, 0.06, 0.06, 0.92), Color(1.0, 0.34, 0.26, 0.72)))
	call_btn.pressed.connect(func(): start_sleep_until_call())
	vb.add_child(call_btn)

	var cancel_btn := Button.new()
	cancel_btn.text = "[ESC] Stay Awake"
	cancel_btn.focus_mode = Control.FOCUS_NONE
	cancel_btn.add_theme_font_size_override("font_size", 11)
	cancel_btn.pressed.connect(func(): _close_bunk_modal(true))
	vb.add_child(cancel_btn)


func _build_sleep_and_alert_overlays() -> void:
	# Smooth fade-to-black screen for naps & sleep-until-call
	_fade_overlay = ColorRect.new()
	_fade_overlay.name = "DormSleepFade"
	_fade_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade_overlay.color = Color(0.01, 0.015, 0.025, 0.0)
	_fade_overlay.visible = false
	_fade_overlay.mouse_filter = Control.MOUSE_FILTER_STOP
	_ui_root.add_child(_fade_overlay)

	var fc := CenterContainer.new()
	fc.set_anchors_preset(Control.PRESET_FULL_RECT)
	_fade_overlay.add_child(fc)

	_fade_caption = Label.new()
	_fade_caption.text = "RESTING AT STATION 9..."
	_fade_caption.add_theme_font_size_override("font_size", 18)
	_fade_caption.add_theme_color_override("font_color", Color(0.92, 0.96, 1.0))
	fc.add_child(_fade_caption)

	# Warm red night-vision bunkroom alert vignette (flashes when waking for a call!)
	_alert_overlay = ColorRect.new()
	_alert_overlay.name = "BunkAlertVignette"
	_alert_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_alert_overlay.color = Color(0.88, 0.08, 0.06, 0.0)
	_alert_overlay.visible = false
	_alert_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_ui_root.add_child(_alert_overlay)

	_alert_banner = PanelContainer.new()
	_alert_banner.name = "BunkAlertBanner"
	_alert_banner.set_anchors_preset(Control.PRESET_TOP_WIDE)
	_alert_banner.offset_left = 260
	_alert_banner.offset_right = -260
	_alert_banner.offset_top = 96
	_alert_banner.offset_bottom = 140
	_alert_banner.visible = false
	_alert_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_alert_banner.add_theme_stylebox_override("panel", _panel_style(Color(0.32, 0.03, 0.03, 0.90), Color(1.0, 0.28, 0.22, 0.85), 8, 8))
	_ui_root.add_child(_alert_banner)

	_alert_label = Label.new()
	_alert_label.text = "BOEC 2-TONE ALARM — STATION 9 ENGINE 9 RESPONDING! HIT THE BRASS FIRE POLE!"
	_alert_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_alert_label.add_theme_font_size_override("font_size", 14)
	_alert_label.add_theme_color_override("font_color", Color(1.0, 0.88, 0.72))
	_alert_banner.add_child(_alert_label)

	# Crisp bottom-center turnout donning / doffing / on-air HUD feedback strip (hidden when idle)
	_gear_feedback_panel = PanelContainer.new()
	_gear_feedback_panel.name = "TurnoutDonningFeedbackStrip"
	_gear_feedback_panel.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	_gear_feedback_panel.offset_left = 320
	_gear_feedback_panel.offset_right = -320
	_gear_feedback_panel.offset_top = -132
	_gear_feedback_panel.offset_bottom = -84
	_gear_feedback_panel.visible = false
	_gear_feedback_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gear_feedback_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.035, 0.055, 0.092, 0.90), Color(1.0, 0.72, 0.24, 0.65), 8, 8))
	_ui_root.add_child(_gear_feedback_panel)

	var gvb := VBoxContainer.new()
	gvb.add_theme_constant_override("separation", 4)
	gvb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gear_feedback_panel.add_child(gvb)

	_gear_feedback_lbl = RichTextLabel.new()
	_gear_feedback_lbl.bbcode_enabled = true
	_gear_feedback_lbl.fit_content = true
	_gear_feedback_lbl.scroll_active = false
	_gear_feedback_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gear_feedback_lbl.add_theme_font_size_override("normal_font_size", 12)
	_gear_feedback_lbl.add_theme_font_size_override("bold_font_size", 12)
	gvb.add_child(_gear_feedback_lbl)

	_gear_feedback_bar = ProgressBar.new()
	_gear_feedback_bar.max_value = 1.0
	_gear_feedback_bar.step = 0.0
	_gear_feedback_bar.show_percentage = false
	_gear_feedback_bar.custom_minimum_size = Vector2(0, 5)
	_gear_feedback_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gear_feedback_bar.add_theme_font_size_override("font_size", 1)
	_gear_feedback_bar.add_theme_stylebox_override("background", _bar_style(Color(1.0, 1.0, 1.0, 0.14)))
	_gear_feedback_bar.add_theme_stylebox_override("fill", _bar_style(Color(1.0, 0.76, 0.24)))
	gvb.add_child(_gear_feedback_bar)


func _bar_style(col: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = col
	sb.set_corner_radius_all(3)
	return sb


func _section_lbl(txt: String) -> Label:
	var l := Label.new()
	l.text = txt
	l.add_theme_font_size_override("font_size", 11)
	l.add_theme_color_override("font_color", Color(0.62, 0.84, 1.0))
	return l


func _make_action_btn(parent: Node, txt: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.add_theme_font_size_override("font_size", 11)
	b.pressed.connect(cb)
	parent.add_child(b)
	return b


# =============================================================================
# UI REFRESH HELPERS
# =============================================================================

func _refresh_all_ui() -> void:
	_refresh_status_strip()
	_refresh_apparatus_readiness()
	_refresh_quick_chip()
	_refresh_role_buttons()
	_refresh_time_buttons()
	_refresh_action_buttons()
	_refresh_career_card()
	_sync_manual_slider()


func _resolve_apparatus_siblings() -> void:
	var par := get_parent()
	if par == null:
		return
	if not _siblings_checked:
		_siblings_checked = true
		var comp: Variant = par.get("engine9_compartments")
		if comp is Node and is_instance_valid(comp):
			_sib_compartments = comp as Node
		var mh: Variant = par.get("modular_hose")
		if mh is Node and is_instance_valid(mh):
			_sib_modular_hose = mh as Node
		var lad: Variant = par.get("ladders_ctrl")
		if lad is Node and is_instance_valid(lad):
			_sib_ladders = lad as Node
		var pp: Variant = par.get("pump_panel")
		if pp is Node and is_instance_valid(pp):
			_sib_pump_panel = pp as Node
		if par.has_meta("e9_real_equipment"):
			var eq_v: Variant = par.get_meta("e9_real_equipment")
			if eq_v is Node and is_instance_valid(eq_v):
				_sib_real_equip = eq_v as Node
		if _sib_compartments == null or _sib_modular_hose == null or _sib_ladders == null or _sib_pump_panel == null:
			for ch in par.get_children():
				if _sib_compartments == null and ch.has_method("get_nozzle_inlet"):
					_sib_compartments = ch
				elif _sib_modular_hose == null and ch.has_method("get_status_summary") and ch.has_method("is_hydrant_supply_flowing"):
					_sib_modular_hose = ch
				elif _sib_ladders == null and ch.has_method("interact") and "carrying_ladder" in ch:
					_sib_ladders = ch
				elif _sib_pump_panel == null and ch.has_method("get_all_discharge_pressures"):
					_sib_pump_panel = ch
		if _sib_real_equip == null and is_instance_valid(engine9):
			var eq_ch := engine9.get_node_or_null("Engine9RealEquipment")
			if eq_ch != null:
				_sib_real_equip = eq_ch
	if not is_instance_valid(_sib_living_interior):
		var li: Variant = par.get("st9_living_interior")
		if li is Node and is_instance_valid(li):
			_sib_living_interior = li as Node
		else:
			var li_n := par.get_node_or_null("Station9_LivingInterior")
			if li_n != null:
				_sib_living_interior = li_n
	if not is_instance_valid(_sib_pfr_gear):
		var pg: Variant = par.get("pfr_gear")
		if pg is Node and is_instance_valid(pg):
			_sib_pfr_gear = pg as Node
		else:
			var pg_n := par.get_node_or_null("PFR_Station9_Gear")
			if pg_n != null:
				_sib_pfr_gear = pg_n
	if not is_instance_valid(_sib_turnout_ctrl):
		var tc: Variant = par.get("turnout_ctrl")
		if tc is Node and is_instance_valid(tc):
			_sib_turnout_ctrl = tc as Node
		else:
			var tc_n := par.get_node_or_null("TurnoutDonningController")
			if tc_n != null:
				_sib_turnout_ctrl = tc_n
	if is_instance_valid(_sib_turnout_ctrl):
		if _sib_turnout_ctrl.has_signal("donning_feedback") and not _sib_turnout_ctrl.is_connected("donning_feedback", _on_turnout_donning_feedback):
			_sib_turnout_ctrl.connect("donning_feedback", _on_turnout_donning_feedback)
		if _sib_turnout_ctrl.has_signal("gear_state_changed") and not _sib_turnout_ctrl.is_connected("gear_state_changed", _on_turnout_gear_state_changed):
			_sib_turnout_ctrl.connect("gear_state_changed", _on_turnout_gear_state_changed)
	if not is_instance_valid(dispatch_mgr):
		var dm: Variant = par.get("dispatch_mgr")
		if dm is Node and is_instance_valid(dm):
			dispatch_mgr = dm as Node
			_connect_dispatch_signals()


func _detect_holiday_wreath_active() -> bool:
	if _wreath_override == 1:
		return true
	if _wreath_override == 0:
		return false
	if _apparatus_override.has("holiday_wreath"):
		return bool(_apparatus_override["holiday_wreath"])
	if is_instance_valid(_sib_real_equip):
		var wm: Variant = _sib_real_equip.get("_wreath_mode")
		if wm is String:
			if String(wm) == "on":
				return true
			if String(wm) == "off":
				return false
		if _sib_real_equip.has_method("is_holiday_wreath_season"):
			return bool(_sib_real_equip.call("is_holiday_wreath_season"))
	if is_instance_valid(engine9):
		for m_name in ["is_holiday_wreath_active", "get_holiday_wreath_active", "is_holiday_wreath_season"]:
			if engine9.has_method(m_name):
				return bool(engine9.call(m_name))
		for p_name in ["holiday_wreath_active", "holiday_wreath_visible", "holiday_wreath"]:
			var v: Variant = engine9.get(p_name)
			if v is bool:
				return bool(v)
	return is_holiday_wreath_in_season()


func _collect_apparatus_readiness() -> Dictionary:
	_resolve_apparatus_siblings()
	var pre1_deployed := false
	var pre2_deployed := false
	var supply_pct := 100
	var supply_flowing := false
	var tank_gal := RIG_TANK_GAL
	var rack_lowered := false
	var rack_moving := false
	var carrying_lad := false
	var deployed_ladders := 0
	var max_ladders := 2

	if is_instance_valid(_sib_real_equip):
		if _sib_real_equip.has_method("is_ladder_rack_lowered"):
			rack_lowered = bool(_sib_real_equip.call("is_ladder_rack_lowered"))
		if _sib_real_equip.has_method("is_ladder_rack_moving"):
			rack_moving = bool(_sib_real_equip.call("is_ladder_rack_moving"))

	if is_instance_valid(_sib_compartments):
		var act_line := str(_sib_compartments.get("active_line_id"))
		if act_line == "preconnect_1":
			pre1_deployed = true
		elif act_line == "preconnect_2":
			pre2_deployed = true

	if is_instance_valid(_sib_modular_hose):
		if _sib_modular_hose.has_method("get_status_summary"):
			var ms: Dictionary = _sib_modular_hose.call("get_status_summary")
			supply_flowing = bool(ms.get("supply_flowing", false))
			var bed_m := float(ms.get("supply_bed_m", 180.0))
			supply_pct = clampi(int(round(bed_m / 180.0 * 100.0)), 0, 100)
			var held_d := str(ms.get("held_discharge_id", ""))
			if held_d == "preconnect_1":
				pre1_deployed = true
			elif held_d == "preconnect_2":
				pre2_deployed = true
		var lines_v: Variant = _sib_modular_hose.get("lines")
		if lines_v is Array:
			for ln in (lines_v as Array):
				if ln is Object:
					var lid := str((ln as Object).get("line_id"))
					if lid == "preconnect_1":
						pre1_deployed = true
					elif lid == "preconnect_2":
						pre2_deployed = true

	if is_instance_valid(_sib_pump_panel):
		var tg: Variant = _sib_pump_panel.get("tank_gal")
		if tg != null:
			tank_gal = clampf(float(tg), 0.0, RIG_TANK_GAL)

	if is_instance_valid(_sib_ladders):
		carrying_lad = bool(_sib_ladders.get("carrying_ladder"))
		var lads: Variant = _sib_ladders.get("ladders")
		if lads is Array:
			deployed_ladders = (lads as Array).size()
		for p_name in ["rack_lowered", "ladder_rack_lowered", "hydraulic_rack_lowered"]:
			var rv: Variant = _sib_ladders.get(p_name)
			if rv is bool and bool(rv):
				rack_lowered = true

	if not rack_lowered and is_instance_valid(engine9):
		for m_name in ["is_ladder_rack_lowered", "get_ladder_rack_lowered"]:
			if engine9.has_method(m_name) and bool(engine9.call(m_name)):
				rack_lowered = true
				break
		if not rack_lowered:
			for p_name in ["ladder_rack_lowered", "rack_lowered", "hydraulic_rack_lowered"]:
				var rv2: Variant = engine9.get(p_name)
				if rv2 is bool and bool(rv2):
					rack_lowered = true
					break

	# Merge any explicit caller overrides cleanly
	if _apparatus_override.has("preconnect_1_deployed"):
		pre1_deployed = bool(_apparatus_override["preconnect_1_deployed"])
	if _apparatus_override.has("preconnect_2_deployed"):
		pre2_deployed = bool(_apparatus_override["preconnect_2_deployed"])
	if _apparatus_override.has("supply_bed_pct"):
		supply_pct = clampi(int(round(float(_apparatus_override["supply_bed_pct"]))), 0, 100)
	if _apparatus_override.has("supply_flowing"):
		supply_flowing = bool(_apparatus_override["supply_flowing"])
	if _apparatus_override.has("tank_gal"):
		tank_gal = clampf(float(_apparatus_override["tank_gal"]), 0.0, RIG_TANK_GAL)
	if _apparatus_override.has("rack_lowered"):
		rack_lowered = bool(_apparatus_override["rack_lowered"])
	if _apparatus_override.has("carrying_ladder"):
		carrying_lad = bool(_apparatus_override["carrying_ladder"])
	if _apparatus_override.has("deployed_ladders"):
		deployed_ladders = maxi(0, int(_apparatus_override["deployed_ladders"]))

	return {
		"preconnect_1_deployed": pre1_deployed,
		"preconnect_2_deployed": pre2_deployed,
		"supply_bed_pct": supply_pct,
		"supply_flowing": supply_flowing,
		"tank_gal": tank_gal,
		"rack_lowered": rack_lowered,
		"rack_moving": rack_moving,
		"carrying_ladder": carrying_lad,
		"deployed_ladders": deployed_ladders,
		"max_ladders": max_ladders,
		"holiday_wreath": _detect_holiday_wreath_active(),
	}


func _refresh_apparatus_readiness() -> void:
	if _apparatus_strip_lbl == null:
		return
	var st := _collect_apparatus_readiness()
	var pre1_s := "[color=#ffd04d][b]DEPLOYED[/b][/color]" if bool(st["preconnect_1_deployed"]) else "[color=#4df29c][b]READY[/b][/color]"
	var pre2_s := "[color=#ffd04d][b]DEPLOYED[/b][/color]" if bool(st["preconnect_2_deployed"]) else "[color=#4df29c][b]READY[/b][/color]"
	var sup_pct := int(st["supply_bed_pct"])
	var sup_s := "[color=#38efff][b]HYDRANT FLOW[/b][/color]" if bool(st["supply_flowing"]) else (
		"[color=#4df29c][b]%d%%[/b][/color]" % sup_pct if sup_pct >= 80 else "[color=#ffd04d][b]%d%%[/b][/color]" % sup_pct
	)
	var tank_g := int(round(float(st["tank_gal"])))
	var tank_col := "#4df29c" if tank_g >= 250 else ("#ffd04d" if tank_g >= 100 else "#ff4b3e")

	var rack_s := "[color=#38efff][b]HYDRAULIC MOVING...[/b][/color]" if bool(st["rack_moving"]) else (
		"[color=#ffd04d][b]LOWERED[/b][/color] [color=#9ab8dc](Drop-Down)[/color]" if bool(st["rack_lowered"]) else "[color=#4df29c][b]STOWED[/b][/color]"
	)
	var dep_l := int(st["deployed_ladders"])
	var max_l := int(st["max_ladders"])
	var lad_s := ""
	if bool(st["carrying_ladder"]):
		lad_s = "[color=#38efff][b]CARRYING 24' EXT[/b][/color]"
	elif dep_l >= max_l:
		lad_s = "[color=#ffd04d][b]ALL %d THROWN[/b][/color]" % dep_l
	elif dep_l > 0:
		lad_s = "[color=#ffd04d][b]%d/%d THROWN[/b][/color]" % [dep_l, max_l]
	else:
		lad_s = "[color=#4df29c][b]24' EXT READY[/b][/color]"

	var txt := (
		"[color=#ff7a64][b]ENGINE 9 HOSE BED:[/b][/color] Pre-1 %s  ·  Pre-2 %s  ·  5\" Supply %s  ·  Tank [color=%s][b]%d GAL[/b][/color]\n" +
		"[color=#ff7a64][b]LADDER RACK [Shift+L]:[/b][/color] %s  ·  %s"
	) % [pre1_s, pre2_s, sup_s, tank_col, tank_g, rack_s, lad_s]

	if bool(st["holiday_wreath"]):
		txt += "\n[color=#4df29c][b]✿[/b][/color] [color=#ff5242][b]ENGINE 9 SEASONAL GRILLE WREATH:[/b][/color] [color=#ffd04d][b]MOUNTED[/b][/color] [color=#9ab8dc](PF&R Winter Holiday Tradition)[/color]"

	_apparatus_strip_lbl.text = txt


func _on_career_updated(_summary: Dictionary) -> void:
	if is_menu_open:
		_refresh_career_card()


func _refresh_career_card() -> void:
	if _career_lbl == null:
		return
	if career != null and career.has_method("get_career_summary"):
		var c: Dictionary = career.call("get_career_summary")
		var goal := "%d XP" % int(c["total_xp"])
		if str(c["next_rank"]) != "":
			goal += ", %d to %s" % [int(c["xp_to_next"]), c["next_rank"]]
		var best := "none yet" if float(c["best_turnout_s"]) < 0.0 else "%.1f s" % float(c["best_turnout_s"])
		var medals: Array = c["medals"]
		_career_lbl.text = "RANK: [color=#ffd04d][b]%s[/b][/color]  (%s)\nCALLS: [b]%d[/b]  |  VICTIMS RESCUED: [b]%d[/b]  |  FIRES OUT: [b]%d[/b]  |  BEST TURNOUT: [b]%s[/b]\nMEDALS: %s" % [
			c["rank_title"], goal, int(c["total_calls"]), int(c["victims_rescued"]), int(c["fires_extinguished"]), best,
			"none yet" if medals.is_empty() else "[color=#ffd04d]%s[/color]" % "  ·  ".join(PackedStringArray(medals))]
		_career_bar.value = float(c["rank_progress"])
	else:
		_career_lbl.text = "Career record unavailable"
	if _coffee_left_s > 0.0:
		_career_lbl.text += "\nCOFFEE: +12%% sprint, %d:%02d left" % [int(_coffee_left_s) / 60, int(_coffee_left_s) % 60]
	var on := is_live_auto_dispatch()
	_auto_btn.disabled = dispatch_mgr == null
	_auto_btn.text = "[L] Live Shift Auto-Dispatch (Organic 24-Hr Calls): %s" % ("ON" if on else "OFF")
	_auto_btn.add_theme_stylebox_override("normal", _btn_style(Color(0.08, 0.28, 0.17, 0.95), Color(0.30, 0.95, 0.61, 0.85)) if on \
		else _btn_style(Color(0.07, 0.10, 0.15, 0.85), Color(1.0, 1.0, 1.0, 0.16)))


func _refresh_status_strip() -> void:
	if _status_strip_lbl == null:
		return
	var meta := get_role_meta()
	var role_lbl := String(meta.get("label", "DRIVER"))
	var seat_lbl := String(meta.get("seat", ""))
	var helmet_col := _helmet_hex(_helmet_rank)
	var gear_str := "[color=#4df29c]SCBA ON AIR (%.0f lb)[/color]" % _gear_weight_lb if (_in_turnouts and _on_air) else (
		"[color=#ffd04d]TURNOUT BUNKER (%.1f lb)[/color]" % _gear_weight_lb if _in_turnouts else "[color=#9ab8dc]STATION UNIFORM (0 lb)[/color]"
	)
	var air_col := "#4df29c" if _air_psi > 1500.0 else ("#ffd04d" if _air_psi > 900.0 else "#ff4b3e")
	var on_air_str := "[color=#4df29c][b]ON AIR[/b][/color]" if _on_air else "[color=#9aa4b2]OFF AIR[/color]"
	var tool_str := _tool_name if not _tool_name.is_empty() else "HANDS FREE"
	var clock_str := weather_ctrl.get_time_string() if weather_ctrl != null else "15:12"
	var shift_platoon := "%s-SHIFT" % get_current_shift_platoon()
	var alert_mode_str := "[color=#ff9a3c]NIGHT RED->AMBER[/color]" if _is_night_hours() else "[color=#8fa4bd]DAY OPS[/color]"
	var turnout_str := "[color=#8fa4bd]STANDBY (1710: 60s EMS / 80s Fire)[/color]"
	if _turnout_active:
		@warning_ignore("integer_division")
		var tm := int(_turnout_elapsed_s) / 60
		@warning_ignore("integer_division")
		var ts := int(_turnout_elapsed_s) % 60
		var b_lbl := "60s EMS" if _turnout_is_ems else "80s FIRE"
		var t_col := "#ff4b3e" if _turnout_elapsed_s > _turnout_bench_s else ("#ffd04d" if _turnout_elapsed_s > _turnout_bench_s - 15.0 else "#4df29c")
		turnout_str = "[color=%s][b]TURNOUT %02d:%02d[/b][/color] [color=#8fa4bd](NFPA 1710 %s)[/color]" % [t_col, tm, ts, b_lbl]
	elif _last_turnout_s >= 0.0:
		@warning_ignore("integer_division")
		var lm := int(_last_turnout_s) / 60
		@warning_ignore("integer_division")
		var ls := int(_last_turnout_s) % 60
		var l_col := "#4df29c" if _last_turnout_passed else "#ff4b3e"
		var l_tag := "PASS" if _last_turnout_passed else "OVER"
		turnout_str = "[color=%s][b]LAST TURNOUT %02d:%02d (%s)[/b][/color] [color=#8fa4bd](1710: %ds)[/color]" % [l_col, lm, ls, l_tag, int(_turnout_bench_s)]

	_status_strip_lbl.text = (
		"CREW ROLE: [color=%s][b]%s[/b][/color] [color=#8fa4bd](%s)[/color]  |  GEAR: %s  |  HELMET: [color=%s][b]%s[/b][/color]\n" +
		"SCOTT SCBA: [color=%s][b]%.0f PSI[/b][/color] (%s)  |  TOOL: [b]%s[/b]  |  CLOCK: [b]%s[/b] [%s]\n" +
		"SHIFT: [color=#ffd04d][b]%s[/b][/color] (%s)  |  STOPWATCH: %s"
	) % [
		helmet_col, role_lbl, seat_lbl, gear_str, helmet_col, _helmet_rank.to_upper(),
		air_col, _air_psi, on_air_str, tool_str, clock_str, _time_mode_badge(),
		shift_platoon, alert_mode_str, turnout_str
	]


func _refresh_quick_chip() -> void:
	if _quick_chip_btn == null:
		return
	var meta := get_role_meta()
	var clock_str := weather_ctrl.get_time_string() if weather_ctrl != null else "15:12"
	var air_tag := "ON AIR" if _on_air else "%.0f PSI" % _air_psi
	_quick_chip_btn.text = "[I] %s  |  %s  |  %s  |  %s (%s)" % [
		String(meta.get("label", "DRIVER")),
		"TURNOUTS" if _in_turnouts else "UNIFORM",
		air_tag,
		clock_str,
		_time_mode_badge()
	]


func _refresh_role_buttons() -> void:
	for rid: String in _role_btns:
		var btn := _role_btns[rid] as Button
		if btn == null:
			continue
		var selected := (rid == active_role)
		var meta := _find_role_meta(rid)
		var accent := _helmet_color(String(meta.get("helmet", "yellow")))
		var active_tag := "  [ACTIVE]" if selected else ""
		btn.text = "[%s] %s%s — %s\n     %s" % [
			String(meta.get("key", "")),
			String(meta.get("label", rid.to_upper())),
			active_tag,
			String(meta.get("seat", "")),
			String(meta.get("summary", "")),
		]
		if selected:
			btn.add_theme_stylebox_override("normal", _btn_style(Color(accent.r * 0.24, accent.g * 0.24, accent.b * 0.24, 0.94), accent, 7))
		else:
			btn.add_theme_stylebox_override("normal", _btn_style(Color(0.07, 0.10, 0.15, 0.85), Color(1.0, 1.0, 1.0, 0.16), 7))


func _refresh_time_buttons() -> void:
	for mid: String in _time_btns:
		var btn := _time_btns[mid] as Button
		if btn == null:
			continue
		if mid == time_mode:
			btn.add_theme_stylebox_override("normal", _btn_style(Color(0.10, 0.28, 0.36, 0.95), Color(0.28, 0.88, 1.0, 0.85), 6))
		else:
			btn.add_theme_stylebox_override("normal", _btn_style(Color(0.07, 0.10, 0.15, 0.85), Color(1.0, 1.0, 1.0, 0.16), 6))


func _refresh_action_buttons() -> void:
	if _turnout_btn != null:
		_turnout_btn.text = ("Remove Turnouts [B]" if _in_turnouts else "Don Turnouts [B]")
	if _on_air_btn != null:
		_on_air_btn.text = ("SCBA: ON AIR [O]" if _on_air else "SCBA: Go On Air [O]")
	if _helmet_btn != null:
		_helmet_btn.text = "Helmet: %s" % _helmet_rank.to_upper()
	if _drop_btn != null:
		_drop_btn.disabled = _tool_name.is_empty() and (player == null or (player.equipped_tool_id == "" and player.carried_object == null))
	if _hud_mode_btn != null:
		var dev_open := (hud != null and hud.controls_drawer != null and hud.controls_drawer.visible)
		_hud_mode_btn.text = ("HUD: Dev Drawer ON [U]" if dev_open else "HUD: Clean Game [U]")


func _sync_manual_slider() -> void:
	if _manual_time_slider == null or weather_ctrl == null:
		return
	_syncing_time_slider = true
	_manual_time_slider.value = weather_ctrl.time_of_day
	if _manual_time_lbl != null:
		_manual_time_lbl.text = "Time (%s): %s" % [_time_mode_badge(), weather_ctrl.get_time_string()]
	_syncing_time_slider = false


func _trigger_drop_tool() -> void:
	if player == null or not is_instance_valid(player):
		return
	if player.carried_object != null:
		player.drop_carried_object()
	elif player.equipped_tool_id != "":
		player.drop_tool()
	_tool_name = ""
	_refresh_status_strip()
	_refresh_action_buttons()


func _time_mode_badge() -> String:
	match time_mode:
		"live":
			return "LIVE 1×"
		"shift_12x":
			return "12× SHIFT"
		"manual":
			return "MANUAL"
	return "LIVE 1×"


static func _find_role_meta(role_id: String) -> Dictionary:
	for r: Dictionary in CREW_ROLES:
		if String(r["id"]) == role_id:
			return r
	return {}


func _normalize_helmet_rank(raw_rank: String) -> String:
	var r := raw_rank.strip_edges().to_lower()
	match r:
		"yellow", "firefighter", "ff":
			return "yellow"
		"red", "officer", "captain", "lieutenant":
			return "red"
		"white", "chief", "chief_c4", "battalion":
			return "white"
	return _helmet_rank


static func _helmet_hex(rank: String) -> String:
	match rank:
		"red":
			return "#ff5242"
		"white":
			return "#f4f8ff"
		_:
			return "#ffd04d"


static func _helmet_color(rank: String) -> Color:
	match rank:
		"red":
			return Color(1.0, 0.34, 0.26, 0.92)
		"white":
			return Color(0.92, 0.96, 1.0, 0.92)
		_:
			return Color(1.0, 0.80, 0.26, 0.92)
