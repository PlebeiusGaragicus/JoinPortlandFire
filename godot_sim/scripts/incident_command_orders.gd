class_name IncidentCommandOrders
extends CanvasLayer
## V13-B1 / BLUE CARD NIMS ICS COMMAND — six-sector tactical orders wheel + Battalion Chief ICS engine.
##
##   Open with toggle_wheel() / open_wheel(). Then pick an order:
##     - 1-6, or aim with the mouse / right stick / finger and click, press A or RT, or lift the finger.
##     - While open: [Q] cycle strategy (OFFENSIVE / TRANSITIONAL / DEFENSIVE), [X] Emergency Evacuate
##       (3-long-blast air horn + clear 1.5x collapse zone + Emergency PAR), [P] PAR Roll Call, [R] Deploy RIC.
##     - Holding the key that opened it and letting go over a sector works too; a quick tap leaves it open.
##     - Esc, right click, B, or the open key again cancels.
##   issue_order() does the same without the wheel and accepts both wheel orders and ICS commands.
##
## Add this node AFTER RadialWheelAndGamepad: later siblings get _input() first, and an open wheel must see
## keys before the gear wheel and main.gd do. The two wheels lock each other out on their own.
## Crew replies reach the radio through PFRCrewmatesController.crew_action_report. BOEC / Chief C4 ICS
## traffic is sent here.

signal order_issued(order_id: String, speaker: String, ack_text: String)
signal second_alarm_requested(address: String)
signal wheel_toggled(open: bool)
signal strategy_changed(new_strategy: String, prev_strategy: String, reason: String)
signal benchmark_completed(benchmark_id: String, label: String, elapsed_sec: float)
signal par_check_requested(reason: String, emergency: bool)
signal par_completed(accounted: Dictionary, all_accounted: bool, elapsed_sec: float)
signal evacuation_ordered(collapse_zone_m: float, reason: String)
signal ric_deployed(target_pos: Vector3, reason: String)
signal two_in_two_out_alert(compliant: bool, known_rescue_exception: bool, reason: String)
signal collapse_zone_updated(collapse_zone_m: float, wall_height_m: float, construction_type: String, is_urm: bool)

## PF&R Blue Card / NIMS ICS Strategy Modes
const STRATEGY_OFFENSIVE := "OFFENSIVE"
const STRATEGY_TRANSITIONAL := "TRANSITIONAL"
const STRATEGY_DEFENSIVE := "DEFENSIVE"
const STRATEGY_ORDER: Array[String] = [STRATEGY_OFFENSIVE, STRATEGY_TRANSITIONAL, STRATEGY_DEFENSIVE]

## PF&R Company Tactical Benchmarks (Blue Card / NIMS ICS)
const BENCHMARK_SPECS: Array[Array] = [
	["sizeup_360", "360° Size-Up"],
	["water_supply", "Water Supply Established"],
	["water_on_fire", "Water on Fire"],
	["primary_search_clear", "Primary Search All Clear"],
	["utilities_controlled", "Utilities Controlled"],
	["loss_stopped", "Loss Stopped"],
	["fire_under_control", "Fire Under Control"],
]

## Companies tracked on the NIMS / PF&R PAR Accountability Board
## [unit_id, label, speaker_display, radio_role]
const PAR_UNITS: Array[Array] = [
	["engine_9", "ENGINE 9", "Capt. Lindholm (E9)", "ENGINE9_OFFICER"],
	["truck", "TRUCK / SUPPORT", "Truck 1 Support", "ENGINE9_OFFICER"],
	["chief_c4", "CHIEF C4", "Chief C4 (IC)", "CHIEF_C4"],
	["amr_309", "AMR MEDIC 309", "AMR Medic 309", "AMR_MEDIC"],
]

const PAR_INTERVAL_SEC := 600.0          # Standard 10-minute PAR benchmark (Blue Card / NFPA 1561)
const PAR_PREWARN_SEC := 60.0            # 60-second pre-warning before routine 10-minute PAR due
const EMERGENCY_PAR_DEBOUNCE_SEC := 15.0 # Cooldown preventing duplicate emergency PAR storms from same event
const COLLAPSE_ZONE_FACTOR := 1.5        # 1.5x building wall height collapse zone (NFPA 1500 / PF&R SOP)
const URM_PARAPET_ALLOWANCE_M := 1.2     # Extra wall height for pre-1935 Portland URM masonry parapets
const URM_MIN_COLLAPSE_ZONE_M := 12.0    # Minimum 1.5x standoff for URM commercial storefronts
const DEFAULT_BLDG_HEIGHT_M := 8.0       # Typical 2-story SE Portland residential height -> 12 m collapse zone
const ICS_POLL_INTERVAL_SEC := 0.50

## [order id, who, what, hub detail, colour], clockwise from twelve o'clock; keys 1-6 in the same order
const ORDERS := [
	["hydrant", "BROOKS", "HIT HYDRANT", "5-inch supply to Engine 9", COL_GOLD],
	["attack_line", "REYES", "ADVANCE LINE", "1.75-inch line, water on the fire", COL_CRIMSON],
	["sizeup_search", "LINDHOLM", "360° / SEARCH", "Perimeter walk, entry & victims", COL_CYAN],
	["second_alarm", "REQUEST", "2ND ALARM", "BOEC box assignment", COL_CRIMSON],
	["amr_triage", "AMR", "STAGE TRIAGE", "Medic 309 to patient or curbside", COL_CYAN],
	["regroup", "ALL COMPANIES", "STANDBY", "Regroup at Engine 9", COL_GOLD],
]
const SECTOR_COUNT := 6
const SECTOR_ARC := TAU / SECTOR_COUNT
const SECTOR_HYSTERESIS := 0.08

const SECOND_ALARM_COOLDOWN_SEC := 120.0
const MUTUAL_AID_DELAY_SEC := 6.0
const MUTUAL_AID_META := "mutual_aid"
## [unit kind, model, collider size, lightbar, headlights]
const MUTUAL_AID_UNITS := [
	["mutual_engine", "res://assets_v4/engine_backup_pierce.glb", Vector3(2.58, 3.08, 9.40), Vector3(0.0, 3.0, -3.3), Vector3(0.0, 1.0, -4.7)],
	["mutual_amr", "", Vector3(2.38, 2.75, 6.75), Vector3.ZERO, Vector3.ZERO],   # built by Station9C4AndFleet
	["mutual_battalion", "res://assets_v4/v10_veh_pfr_battalion.glb", Vector3(2.02, 1.92, 5.15), Vector3(0.0, 1.95, -0.3), Vector3(0.0, 0.8, -2.6)],
]

const HOLD_MS := 250                     # Key or D-pad held this long: letting go picks the sector
const STICK_THRESHOLD := 0.35
const TRIGGER_THRESHOLD := 0.5
const MOUSE_AIM_MIN_PX := 26.0
const MOUSE_AIM_MAX_PX := 90.0
const AIM_RANGE_M := 120.0
const AIM_MIN_M := 4.0                   # Closer hits are the cab or a wall at the player's shoulder
const AIM_FIRE_RADIUS_M := 25.0          # With a fire burning, a mark this close to it overrides the crew's own aim
const AIM_CALL_RADIUS_M := 45.0
const ANIM_SEC := 0.12

const COL_GOLD := Color(1.0, 0.80, 0.30)
const COL_CRIMSON := Color(0.90, 0.13, 0.16)
const COL_CYAN := Color(0.25, 0.84, 0.98)
const COL_EMERALD := Color(0.28, 0.92, 0.56)
const COL_AMBER := Color(1.0, 0.62, 0.18)
const COL_GLASS := Color(0.035, 0.045, 0.065, 0.66)
const COL_TEXT := Color(0.95, 0.97, 1.0)
const COL_DIM := Color(0.66, 0.73, 0.82)

const FROST_SHADER := """
shader_type canvas_item;
uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear_mipmap;
uniform float inner = 0.4;
void fragment() {
	float r = length(UV - vec2(0.5)) * 2.0;
	float edge = fwidth(r) * 1.5;
	vec3 c = vec3(0.0);
	for (int i = 0; i < 6; i++) {
		float a = float(i) * 1.0472;
		c += textureLod(screen_tex, SCREEN_UV + vec2(cos(a), sin(a)) * SCREEN_PIXEL_SIZE * 7.0, 2.5).rgb;
	}
	COLOR = vec4(c / 6.0 * 0.55, smoothstep(inner - edge, inner, r) * (1.0 - smoothstep(1.0 - edge, 1.0, r)) * COLOR.a);
}
"""

var crewmates: Node                      # PFRCrewmatesController
var boec_radio: Node
var audio_mgr: Node
var radial_wheel: Node                   # Found among the siblings when left unset
var fleet: Node                          # Station9C4AndFleet, same

var _canvas: Control
var _frost: ColorRect
var _font: Font
var _font_bold: FontVariation
var _tween: Tween
var _open := false
var _opened_ms := 0
var _hovered := -1
var _mark := Vector3.INF                 # What the player was looking at when the wheel opened
var _mouse_aim := Vector2.ZERO
var _pad_device := 0
var _using_pad := false
var _trigger_down := false
var _touch_index := -1
var _redraw_t := 0.0

var _alarm_ready_ms := 0
var _alarm_call: Dictionary = {}         # A new incident may ask again right away
var _aid_due_ms := -1                    # -1 = no units on the way
var _aid_call: Dictionary = {}
var _aid_scene := Vector3.ZERO

# Blue Card / NIMS ICS Command State Machine
var _strategy: String = STRATEGY_OFFENSIVE
var _strategy_history: Array[Dictionary] = []
var _ics_clock_sec: float = 0.0
var _ics_active: bool = false
var _ics_poll_t: float = 0.0
var _benchmarks: Dictionary = {}         # id -> {"label", "done", "at_sec", "detail"}
var _par_timer_sec: float = 0.0          # Seconds since incident start or last completed PAR
var _par_interval_sec: float = PAR_INTERVAL_SEC
var _par_prewarn_sent: bool = false
var _last_emergency_par_sec: float = -999.0
var _par_count: int = 0
var _par_emergency_count: int = 0
var _par_in_progress: bool = false
var _par_emergency_active: bool = false
var _par_reason: String = ""
var _par_units: Dictionary = {}          # unit_id -> {"label", "status", "accounted", "at_sec", "note"}
var _par_queue: Array[Dictionary] = []   # Staggered radio roll-call entries
var _evacuation_active: bool = false
var _evacuation_count: int = 0
var _ric_deployed: bool = false
var _ric_target: Vector3 = Vector3.INF
var _collapse_zone_m: float = DEFAULT_BLDG_HEIGHT_M * COLLAPSE_ZONE_FACTOR
var _collapse_zone_center: Vector3 = Vector3.ZERO
var _building_height_m: float = DEFAULT_BLDG_HEIGHT_M
var _wall_height_m: float = DEFAULT_BLDG_HEIGHT_M
var _construction_type: String = "LEGACY_TIMBER"
var _is_urm_structure: bool = false
var _is_weakened_structure: bool = false
var _collapse_stage: int = 1
var _min_reserve_ratio: float = 1.0
var _two_in_two_out: Dictionary = {
	"interior_active": false,
	"interior_count": 0,
	"standby_rit_count": 0,
	"standby_rit_ready": false,
	"known_rescue_exception": false,
	"compliant": true,
	"status_label": "EXTERIOR STANDBY",
	"reason": "",
}
var _last_2in2out_key: String = ""
var _ics_pills: Array[Dictionary] = []   # Clickable rects populated by _draw_ics_bar()
var _evac_player: AudioStreamPlayer = null
var _evac_horn_wav: AudioStreamWAV = null

# Cached sibling nodes discovered lazily (zero hard coupling to main.gd)
var _fire_engine_ref: Node = null
var _victim_rescue_ref: Node = null
var _debrief_ref: Node = null
var _roof_sounding_ref: Node = null
var _overhaul_ref: Node = null
var _safety_ref: Node = null


func _init() -> void:
	layer = 28
	_init_ics_tables()


func _ready() -> void:
	_build()
	_ensure_evac_audio()
	_connect_emergency_par_triggers()
	set_process(true)


func setup(crewmates_ctrl: Node, boec_radio_ref: Node = null, audio_mgr_ref: Node = null) -> void:
	crewmates = crewmates_ctrl
	boec_radio = boec_radio_ref
	audio_mgr = audio_mgr_ref
	_build()
	_ensure_evac_audio()
	_connect_emergency_par_triggers()
	set_process(true)


func _build() -> void:
	if _canvas != null:
		return
	_font = ThemeDB.fallback_font
	_font_bold = FontVariation.new()
	_font_bold.base_font = _font
	_font_bold.variation_embolden = 0.7

	_canvas = Control.new()
	_canvas.name = "OrdersCanvas"
	_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_canvas.visible = false
	_canvas.draw.connect(_draw_wheel)
	_canvas.resized.connect(_layout)

	_frost = ColorRect.new()
	_frost.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_frost.show_behind_parent = true
	var mat := ShaderMaterial.new()
	mat.shader = Shader.new()
	mat.shader.code = FROST_SHADER
	mat.set_shader_parameter("inner", _inner_ratio())
	_frost.material = mat
	_canvas.add_child(_frost)
	add_child(_canvas)
	_layout()


func _layout() -> void:
	if _canvas == null:
		return
	_canvas.pivot_offset = _canvas.size * 0.5
	var r := _outer_radius()
	_frost.size = Vector2.ONE * r * 2.0
	_frost.position = _canvas.size * 0.5 - Vector2.ONE * r


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT or what == NOTIFICATION_PAUSED:
		close_wheel(false)


func _exit_tree() -> void:
	close_wheel(false)


# =============================================================================
# WHEEL STATE
# =============================================================================

func is_open() -> bool:
	return _open


func toggle_wheel() -> void:
	if _open:
		close_wheel(false)
	else:
		open_wheel()


func open_wheel() -> void:
	if _open or not is_inside_tree():
		return
	_build()
	_sync_live_ics_telemetry()
	var radial := _find_sibling(radial_wheel, "is_wheel_open")
	radial_wheel = radial
	if radial != null:
		radial.set("external_wheel_open", true)       # Cancels the gear wheel if it is up
	_open = true
	_opened_ms = Time.get_ticks_msec()
	_hovered = -1
	_mouse_aim = Vector2.ZERO
	_touch_index = -1
	_using_pad = radial != null and radial.has_method("get_input_mode_name") and str(radial.call("get_input_mode_name")) == "gamepad"
	_trigger_down = Input.get_joy_axis(_pad_device, JOY_AXIS_TRIGGER_RIGHT) > TRIGGER_THRESHOLD
	_mark = _read_mark()
	set_process(true)
	_animate(true)
	_click()
	wheel_toggled.emit(true)


## commit = true sends the highlighted order (nothing if none is); false cancels.
func close_wheel(commit: bool = false) -> void:
	if not _open:
		return
	_open = false
	if is_instance_valid(radial_wheel):
		radial_wheel.set("external_wheel_open", false)
	var pick := get_hovered_order() if commit else ""
	_animate(false)
	wheel_toggled.emit(false)
	if pick != "":
		_click()
		issue_order(pick, _target_for(pick))


func get_hovered_order() -> String:
	return "" if _hovered < 0 else str(ORDERS[_hovered][0])


## Aims the wheel; up is (0, -1). A centred stick keeps the last highlight.
func set_stick_vector(v: Vector2) -> void:
	if not _open or v.length() < STICK_THRESHOLD:
		return
	var ang := v.angle() + PI * 0.5
	if _hovered >= 0 and absf(angle_difference(_hovered * SECTOR_ARC, ang)) < SECTOR_ARC * 0.5 + SECTOR_HYSTERESIS:
		return
	_set_hovered(posmod(roundi(ang / SECTOR_ARC), SECTOR_COUNT))


## Highlights a sector directly (0..5, -1 = none) without any pointer or stick input.
func set_hovered_index(idx: int) -> void:
	_build()
	_set_hovered(clampi(idx, -1, SECTOR_COUNT - 1))


## main.gd calls this for every new call: a fresh incident may strike its own second alarm at once.
func reset_second_alarm() -> void:
	_alarm_ready_ms = 0
	_alarm_call = {}
	_aid_due_ms = -1
	_aid_call = {}
	reset_incident_command()
	if _canvas != null:
		_canvas.queue_redraw()


func _set_hovered(idx: int) -> void:
	if idx == _hovered:
		return
	_hovered = idx
	if _canvas != null:
		_canvas.queue_redraw()


func _animate(opening: bool) -> void:
	if _tween:
		_tween.kill()
		_tween = null
	if not is_inside_tree() or is_queued_for_deletion():
		if _canvas != null:
			_canvas.visible = opening
		return
	if opening:
		if not _canvas.visible:
			_canvas.scale = Vector2.ONE * 0.86
			_canvas.modulate.a = 0.0
		_canvas.visible = true
		_canvas.queue_redraw()
	_tween = create_tween().set_parallel().set_ignore_time_scale().set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)
	_tween.tween_property(_canvas, "scale", Vector2.ONE * (1.0 if opening else 0.92), ANIM_SEC)
	_tween.tween_property(_canvas, "modulate:a", 1.0 if opening else 0.0, ANIM_SEC)
	if not opening:
		_tween.chain().tween_callback(_canvas.hide)


func _click() -> void:
	if is_instance_valid(audio_mgr) and audio_mgr.has_method("play_scba_click"):
		audio_mgr.call("play_scba_click")


func _process(delta: float) -> void:
	if _open:
		if _using_pad:
			set_stick_vector(Vector2(Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_X), Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_Y)))
		_redraw_t += delta
		if _redraw_t > 0.35:
			_redraw_t = 0.0
			if _canvas != null:
				_canvas.queue_redraw()
	if _aid_due_ms >= 0 and Time.get_ticks_msec() >= _aid_due_ms and _aid_models_ready():
		_spawn_mutual_aid()

	_tick_ics(delta)


# =============================================================================
# BLUE CARD / NIMS ICS COMMAND ENGINE
# =============================================================================

func _init_ics_tables() -> void:
	_benchmarks.clear()
	for spec: Array in BENCHMARK_SPECS:
		_benchmarks[str(spec[0])] = {
			"id": str(spec[0]),
			"label": str(spec[1]),
			"done": false,
			"at_sec": -1.0,
			"detail": "",
		}
	_par_units.clear()
	for u: Array in PAR_UNITS:
		_par_units[str(u[0])] = {
			"id": str(u[0]),
			"label": str(u[1]),
			"speaker": str(u[2]),
			"radio_role": str(u[3]),
			"status": "STANDBY",
			"accounted": true,
			"at_sec": -1.0,
			"note": "",
		}


## Resets Blue Card strategy, benchmarks, PAR board, evacuation, and RIC state for a new incident.
func reset_incident_command() -> void:
	_strategy = STRATEGY_OFFENSIVE
	_strategy_history = [{"strategy": STRATEGY_OFFENSIVE, "at_sec": 0.0, "reason": "Initial Blue Card size-up"}]
	_ics_clock_sec = 0.0
	_ics_active = false
	_par_timer_sec = 0.0
	_par_prewarn_sent = false
	_last_emergency_par_sec = -999.0
	_par_count = 0
	_par_emergency_count = 0
	_par_in_progress = false
	_par_emergency_active = false
	_par_reason = ""
	_par_queue.clear()
	_evacuation_active = false
	_evacuation_count = 0
	_ric_deployed = false
	_ric_target = Vector3.INF
	_building_height_m = DEFAULT_BLDG_HEIGHT_M
	_wall_height_m = DEFAULT_BLDG_HEIGHT_M
	_collapse_zone_m = DEFAULT_BLDG_HEIGHT_M * COLLAPSE_ZONE_FACTOR
	_collapse_zone_center = Vector3.ZERO
	_construction_type = "LEGACY_TIMBER"
	_is_urm_structure = false
	_is_weakened_structure = false
	_collapse_stage = 1
	_min_reserve_ratio = 1.0
	_two_in_two_out = {
		"interior_active": false,
		"interior_count": 0,
		"standby_rit_count": 0,
		"standby_rit_ready": false,
		"known_rescue_exception": false,
		"compliant": true,
		"status_label": "EXTERIOR STANDBY",
		"reason": "",
	}
	_last_2in2out_key = ""
	_init_ics_tables()
	if _canvas != null:
		_canvas.queue_redraw()


func set_par_interval_sec(interval_sec: float) -> void:
	_par_interval_sec = clampf(interval_sec, 30.0, 1800.0)


func get_two_in_two_out_status() -> Dictionary:
	return _two_in_two_out.duplicate(true)


func is_two_in_two_out_compliant() -> bool:
	return bool(_two_in_two_out.get("compliant", true))


func get_strategy() -> String:
	return _strategy


## Switches Incident Strategy: OFFENSIVE, TRANSITIONAL, or DEFENSIVE.
## Entering DEFENSIVE automatically establishes the 1.5x collapse zone and recalls interior crews.
func set_strategy(mode: String, reason: String = "") -> Dictionary:
	var norm := mode.strip_edges().to_upper()
	if norm in ["OFF", "INTERIOR", "ATTACK"]:
		norm = STRATEGY_OFFENSIVE
	elif norm in ["TRANS", "RESET", "EXTERIOR_RESET", "HIT_HARD"]:
		norm = STRATEGY_TRANSITIONAL
	elif norm in ["DEF", "EXTERIOR", "EVAC", "EVACUATE"]:
		norm = STRATEGY_DEFENSIVE
	if not (norm in STRATEGY_ORDER):
		return {"ok": false, "speaker": "CHIEF C4", "ack": "Invalid ICS strategy mode: %s" % mode, "strategy": _strategy}

	var prev := _strategy
	_strategy = norm
	_ics_active = true
	var why := reason.strip_edges()
	var msg := ""
	match norm:
		STRATEGY_OFFENSIVE:
			_evacuation_active = false
			if why.is_empty():
				why = "Interior fire attack & primary search"
			msg = "Command to all companies: Incident strategy OFFENSIVE — interior attack line advancing, Primary Search active."
		STRATEGY_TRANSITIONAL:
			_evacuation_active = false
			if why.is_empty():
				why = "Exterior water reset before interior push"
			msg = "Command to all companies: TRANSITIONAL ATTACK — hit it hard from the yard to cool upper gas layer before interior entry!"
		STRATEGY_DEFENSIVE:
			if why.is_empty():
				why = "Structural safety / collapse zone protection"
			_refresh_collapse_zone()
			msg = "Command to all companies: DEFENSIVE STRATEGY — withdraw interior crews, maintain %.0f m (1.5x) collapse zone, master streams & exposure protection!" % _collapse_zone_m
			if is_instance_valid(crewmates) and crewmates.has_method("execute_command_order"):
				crewmates.call("execute_command_order", "regroup", Vector3.INF)

	_strategy_history.append({"strategy": norm, "prev": prev, "at_sec": _ics_clock_sec, "reason": why})
	_radio("CHIEF_C4", "CHIEF C4 (IC)", msg)
	strategy_changed.emit(norm, prev, why)
	_push_ics_to_debrief()
	if _canvas != null:
		_canvas.queue_redraw()
	return {"ok": true, "speaker": "CHIEF C4 (IC)", "ack": msg, "strategy": norm, "prev_strategy": prev}


func cycle_strategy() -> Dictionary:
	var idx := STRATEGY_ORDER.find(_strategy)
	var nxt := STRATEGY_ORDER[(idx + 1) % STRATEGY_ORDER.size()]
	return set_strategy(nxt, "Battalion Chief tactical shift")


## Issues PF&R Emergency Evacuation Order:
##  1. Switches strategy to DEFENSIVE
##  2. Sounds 3-long-blast air horn evacuation signal
##  3. Recalls interior crews out of the 1.5x collapse zone
##  4. Immediately runs an Emergency PAR roll call across all companies!
func order_evacuation(reason: String = "") -> Dictionary:
	_ics_active = true
	_evacuation_active = true
	_evacuation_count += 1
	_refresh_collapse_zone()
	var prev := _strategy
	_strategy = STRATEGY_DEFENSIVE
	var why := reason.strip_edges()
	if why.is_empty():
		why = "Structural hazard / deteriorating interior conditions"
	_strategy_history.append({"strategy": STRATEGY_DEFENSIVE, "prev": prev, "at_sec": _ics_clock_sec, "reason": "EVACUATE: " + why})

	_play_evac_three_blasts()
	if is_instance_valid(crewmates) and crewmates.has_method("execute_command_order"):
		crewmates.call("execute_command_order", "regroup", Vector3.INF)

	var msg := "EMERGENCY TRAFFIC — EVACUATE THE BUILDING! ALL INTERIOR COMPANIES EXIT IMMEDIATELY, CLEAR %.0f m (1.5x) COLLAPSE ZONE! SOUNDING 3 LONG BLASTS — STAND BY FOR EMERGENCY PAR!" % _collapse_zone_m
	_radio("CHIEF_C4", "CHIEF C4 (IC)", msg)
	if prev != STRATEGY_DEFENSIVE:
		strategy_changed.emit(STRATEGY_DEFENSIVE, prev, "EVACUATION: " + why)
	evacuation_ordered.emit(_collapse_zone_m, why)
	initiate_par_check(true, "Emergency Evacuation Roll Call")
	_push_ics_to_debrief()
	if _canvas != null:
		_canvas.queue_redraw()
	return {
		"ok": true,
		"speaker": "CHIEF C4 (IC)",
		"ack": msg,
		"strategy": STRATEGY_DEFENSIVE,
		"collapse_zone_m": _collapse_zone_m,
		"emergency_par": true,
	}


## Deploys Rapid Intervention Crew (RIC / RIT) for firefighter rescue or on-deck safety standby.
func deploy_ric(target_pos: Vector3 = Vector3.INF, reason: String = "") -> Dictionary:
	_ics_active = true
	_ric_deployed = true
	var resolved_target := target_pos
	if not resolved_target.is_finite():
		resolved_target = _resolve_ric_target()
	_ric_target = resolved_target
	var why := reason.strip_edges()
	if why.is_empty():
		why = "Blue Card Rapid Intervention Crew deployment"

	if is_instance_valid(crewmates) and crewmates.has_method("deploy_rit_rescue"):
		var lunar := {
			"pos": resolved_target if resolved_target.is_finite() else Vector3.ZERO,
			"unit": "ENGINE 9",
			"assignment": "RIC / RIT RESCUE",
			"resources": "RIC TEAM, FORCIBLE ENTRY IRONS, UAC TRANSFILL AIR, FLIR TIC",
			"reason": why,
		}
		crewmates.call("deploy_rit_rescue", resolved_target if resolved_target.is_finite() else Vector3.ZERO, lunar)

	fleet = _find_sibling(fleet, "set_mayday_command_mode")
	if is_instance_valid(fleet) and fleet.has_method("set_mayday_command_mode"):
		var scene_p := resolved_target if resolved_target.is_finite() else _collapse_zone_center
		fleet.call("set_mayday_command_mode", true, scene_p)

	var msg := "Chief C4 copies — RIC DEPLOYED with forcible-entry irons, FLIR K65 TIC, and spare SCBA air pack! (%s)" % why
	_radio("CHIEF_C4", "CHIEF C4 (IC)", msg)
	ric_deployed.emit(resolved_target if resolved_target.is_finite() else Vector3.ZERO, why)
	_push_ics_to_debrief()
	if _canvas != null:
		_canvas.queue_redraw()
	return {"ok": true, "speaker": "CHIEF C4 (IC)", "ack": msg, "target_pos": resolved_target}


## Initiates a 10-minute routine or Emergency Personnel Accountability Report (PAR) across all companies.
func initiate_par_check(emergency: bool = false, reason: String = "") -> Dictionary:
	_ics_active = true
	_par_in_progress = true
	_par_emergency_active = emergency
	_par_reason = reason.strip_edges()
	if _par_reason.is_empty():
		_par_reason = "Emergency Evacuation PAR" if emergency else "10-Minute Routine Blue Card PAR"
	if emergency:
		_par_emergency_count += 1

	_par_queue.clear()
	var delay := 0.8 if emergency else 0.65
	for u: Array in PAR_UNITS:
		var uid := str(u[0])
		var entry: Dictionary = _par_units[uid]
		entry["status"] = "POLLING"
		entry["accounted"] = false
		entry["at_sec"] = -1.0
		var note := _compose_par_unit_report(uid, emergency)
		entry["note"] = note
		_par_queue.append({
			"unit_id": uid,
			"due_t": delay,
			"speaker": str(u[2]),
			"radio_role": str(u[3]),
			"note": note,
		})
		delay += 0.65

	var hdr := "EMERGENCY PAR — ALL COMPANIES REPORT PERSONNEL ACCOUNTABILITY NOW! (Engine 9, Truck, Chief C4, AMR 309)" if emergency \
		else "Command to all companies: 10-minute benchmark — initiate PAR roll call (Engine 9, Truck, Chief C4, AMR 309)."
	if not emergency:
		_radio("CHIEF_C4", "CHIEF C4 (IC)", hdr)
	_par_prewarn_sent = false
	if emergency:
		_last_emergency_par_sec = _ics_clock_sec
	par_check_requested.emit(_par_reason, emergency)
	_notify_safety_par_event(_par_reason, emergency, false)
	_push_ics_to_debrief()
	if _canvas != null:
		_canvas.queue_redraw()
	return {"ok": true, "speaker": "CHIEF C4 (IC)", "ack": hdr, "emergency": emergency, "reason": _par_reason}


## Records completion of one of the 7 PF&R Company Tactical Benchmarks. Idempotent.
func mark_benchmark(benchmark_id: String, detail: String = "") -> bool:
	var key := benchmark_id.strip_edges().to_lower()
	if not _benchmarks.has(key):
		return false
	var row: Dictionary = _benchmarks[key]
	if bool(row["done"]):
		if not detail.is_empty() and str(row["detail"]).is_empty():
			row["detail"] = detail
		return false
	_ics_active = true
	row["done"] = true
	row["at_sec"] = _ics_clock_sec
	row["detail"] = detail
	benchmark_completed.emit(key, str(row["label"]), _ics_clock_sec)
	_push_ics_to_debrief()
	if _canvas != null:
		_canvas.queue_redraw()
	return true


func get_benchmarks() -> Dictionary:
	return _benchmarks.duplicate(true)


func get_par_status() -> Dictionary:
	var accounted_n := 0
	for uid: String in _par_units:
		if bool(_par_units[uid]["accounted"]):
			accounted_n += 1
	return {
		"in_progress": _par_in_progress,
		"emergency": _par_emergency_active,
		"reason": _par_reason,
		"completed_checks": _par_count,
		"emergency_checks": _par_emergency_count,
		"seconds_since_last_par": _par_timer_sec,
		"seconds_until_next_par": maxf(0.0, _par_interval_sec - _par_timer_sec),
		"interval_sec": _par_interval_sec,
		"units_accounted": accounted_n,
		"units_total": _par_units.size(),
		"all_accounted": accounted_n >= _par_units.size() and not _par_in_progress,
		"units": _par_units.duplicate(true),
	}


func get_collapse_zone_info() -> Dictionary:
	_refresh_collapse_zone()
	return {
		"center": _collapse_zone_center,
		"building_height_m": _building_height_m,
		"wall_height_m": _wall_height_m,
		"collapse_zone_m": _collapse_zone_m,
		"factor": COLLAPSE_ZONE_FACTOR,
		"construction_type": _construction_type,
		"is_urm": _is_urm_structure,
		"is_weakened": _is_weakened_structure,
		"collapse_stage": _collapse_stage,
		"min_reserve_ratio": snappedf(_min_reserve_ratio, 0.02),
		"evacuation_active": _evacuation_active,
		"strategy": _strategy,
	}


func get_ics_summary() -> Dictionary:
	var done_count := 0
	for key: String in _benchmarks:
		if bool(_benchmarks[key]["done"]):
			done_count += 1
	return {
		"active": _ics_active,
		"strategy": _strategy,
		"strategy_history": _strategy_history.duplicate(true),
		"elapsed_sec": _ics_clock_sec,
		"benchmarks": _benchmarks.duplicate(true),
		"benchmarks_done": done_count,
		"benchmarks_total": _benchmarks.size(),
		"par": get_par_status(),
		"evacuation_active": _evacuation_active,
		"evacuation_count": _evacuation_count,
		"ric_deployed": _ric_deployed,
		"ric_target": _ric_target,
		"collapse_zone_m": _collapse_zone_m,
		"wall_height_m": _wall_height_m,
		"construction_type": _construction_type,
		"is_urm": _is_urm_structure,
		"is_weakened": _is_weakened_structure,
		"collapse_stage": _collapse_stage,
		"collapse_zone_center": _collapse_zone_center,
		"two_in_two_out": _two_in_two_out.duplicate(true),
	}


func _tick_ics(delta: float) -> void:
	# Process staggered PAR company replies
	if _par_in_progress and not _par_queue.is_empty():
		var next_q: Array[Dictionary] = []
		for item: Dictionary in _par_queue:
			item["due_t"] = float(item["due_t"]) - delta
			if float(item["due_t"]) <= 0.0:
				var uid := str(item["unit_id"])
				var row: Dictionary = _par_units[uid]
				row["status"] = "PAR ACCOUNTED"
				row["accounted"] = true
				row["at_sec"] = _ics_clock_sec
				_radio(str(item["radio_role"]), str(item["speaker"]), str(item["note"]))
			else:
				next_q.append(item)
		_par_queue = next_q
		if _par_queue.is_empty():
			_par_in_progress = false
			_par_count += 1
			_par_timer_sec = 0.0
			_par_prewarn_sent = false
			var summary_line := "Command copies — ALL COMPANIES PAR COMPLETE (%d/%d accounted for)." % [_par_units.size(), _par_units.size()]
			_radio("CHIEF_C4", "CHIEF C4 (IC)", summary_line)
			_notify_safety_par_event(_par_reason, _par_emergency_active, true)
			par_completed.emit(_par_units.duplicate(true), true, _ics_clock_sec)
			_push_ics_to_debrief()
			if _canvas != null:
				_canvas.queue_redraw()

	_ics_poll_t += delta
	if _ics_poll_t < ICS_POLL_INTERVAL_SEC:
		return
	var step := _ics_poll_t
	_ics_poll_t = 0.0

	_connect_emergency_par_triggers()
	var has_incident := _has_active_incident()
	if has_incident:
		if not _ics_active:
			_ics_active = true
		_ics_clock_sec += step
		if not _par_in_progress:
			_par_timer_sec += step
			if not _par_prewarn_sent and _par_interval_sec > PAR_PREWARN_SEC * 1.5 and (_par_interval_sec - _par_timer_sec) <= PAR_PREWARN_SEC:
				_par_prewarn_sent = true
				_radio("CHIEF_C4", "CHIEF C4 (IC)", "Command advisory — routine 10-minute PAR benchmark due in 60 seconds. Standby for headcounts.")
			if _par_timer_sec >= _par_interval_sec:
				initiate_par_check(false, "10-Minute Elapsed Benchmark PAR")
		_sync_live_ics_telemetry()


func _connect_emergency_par_triggers() -> void:
	## Automatically links Backdraft Detonation & Roof/Structural Collapse events to Emergency PAR
	## and 3-long-blast evacuation tones without requiring extra wiring in main.gd.
	_fire_engine_ref = _find_sibling(_fire_engine_ref, "get_active_compartment_info")
	if is_instance_valid(_fire_engine_ref):
		if _fire_engine_ref.has_signal("backdraft_detonated") and not _fire_engine_ref.is_connected("backdraft_detonated", _on_backdraft_detonated):
			_fire_engine_ref.connect("backdraft_detonated", _on_backdraft_detonated)
	_roof_sounding_ref = _find_sibling(_roof_sounding_ref, "get_structural_integrity_state")
	if is_instance_valid(_roof_sounding_ref):
		if _roof_sounding_ref.has_signal("building_collapse_triggered") and not _roof_sounding_ref.is_connected("building_collapse_triggered", _on_building_collapse_triggered):
			_roof_sounding_ref.connect("building_collapse_triggered", _on_building_collapse_triggered)
		if _roof_sounding_ref.has_signal("roof_bay_collapsed") and not _roof_sounding_ref.is_connected("roof_bay_collapsed", _on_roof_bay_collapsed):
			_roof_sounding_ref.connect("roof_bay_collapsed", _on_roof_bay_collapsed)
		if _roof_sounding_ref.has_signal("firefighter_fell_through") and not _roof_sounding_ref.is_connected("firefighter_fell_through", _on_firefighter_fell_through):
			_roof_sounding_ref.connect("firefighter_fell_through", _on_firefighter_fell_through)
		if _roof_sounding_ref.has_signal("structural_collapse_warning") and not _roof_sounding_ref.is_connected("structural_collapse_warning", _on_structural_collapse_warning):
			_roof_sounding_ref.connect("structural_collapse_warning", _on_structural_collapse_warning)


func _on_backdraft_detonated(_pos: Vector3, peak_pa: float) -> void:
	if _ics_clock_sec - _last_emergency_par_sec < EMERGENCY_PAR_DEBOUNCE_SEC and _par_in_progress and _par_emergency_active:
		return
	_refresh_collapse_zone()
	_play_evac_three_blasts()
	var reason := "Backdraft Detonation (%.0f Pa)" % peak_pa
	_radio("CHIEF_C4", "CHIEF C4 (IC)", "EMERGENCY TRAFFIC — BACKDRAFT DETONATION (%.0f Pa)! SOUNDING 3 LONG BLASTS — ALL COMPANIES EMERGENCY PAR NOW!" % peak_pa)
	initiate_par_check(true, reason)


func _on_building_collapse_triggered(_pos: Vector3, _building_id: String, collapse_mode: String, collapse_zone_m: float) -> void:
	if collapse_zone_m > _collapse_zone_m:
		_collapse_zone_m = snappedf(collapse_zone_m, 0.5)
	_is_weakened_structure = true
	_collapse_stage = 4
	order_evacuation("Full Structural Collapse (%s)" % collapse_mode)


func _on_roof_bay_collapsed(_pos: Vector3, _building_id: String, _bay_index: int, _vent_area_m2: float) -> void:
	_is_weakened_structure = true
	_collapse_stage = maxi(_collapse_stage, 3)
	_refresh_collapse_zone()
	if _ics_clock_sec - _last_emergency_par_sec < EMERGENCY_PAR_DEBOUNCE_SEC and _par_in_progress and _par_emergency_active:
		return
	_play_evac_three_blasts()
	_radio("CHIEF_C4", "CHIEF C4 (IC)", "EMERGENCY TRAFFIC — ROOF BAY COLLAPSE / BURN-THROUGH! CLEAR %.0f m (1.5x) COLLAPSE ZONE — EMERGENCY PAR!" % _collapse_zone_m)
	initiate_par_check(true, "Roof Collapse / Burn-Through")


func _on_firefighter_fell_through(pos: Vector3, surface_type: String, _building_id: String, drop_m: float) -> void:
	var why := "Firefighter fell through %s (%.1f m drop)" % [surface_type, drop_m]
	deploy_ric(pos, why)
	if not (_par_in_progress and _par_emergency_active):
		_play_evac_three_blasts()
		_radio("CHIEF_C4", "CHIEF C4 (IC)", "MAYDAY EMERGENCY TRAFFIC — FIREFIGHTER THROUGH THE %s! RIC DEPLOYED — ALL COMPANIES EMERGENCY PAR!" % surface_type.to_upper())
		initiate_par_check(true, "MAYDAY — " + why)


func _on_structural_collapse_warning(_building_id: String, stage: int, strategy_rec: String, collapse_zone_m: float, warning_text: String) -> void:
	_collapse_stage = maxi(_collapse_stage, stage)
	if stage >= 2:
		_is_weakened_structure = true
	if collapse_zone_m > _collapse_zone_m:
		_collapse_zone_m = snappedf(collapse_zone_m, 0.5)
	_refresh_collapse_zone()
	if stage >= 3 and strategy_rec == STRATEGY_DEFENSIVE and not _evacuation_active:
		_radio("CHIEF_C4", "CHIEF C4 (IC)", "STRUCTURAL ADVISORY: %s — Maintain %.0f m (1.5x) collapse zone!" % [warning_text, _collapse_zone_m])


func _notify_safety_par_event(reason: String, emergency: bool, completed: bool) -> void:
	_safety_ref = _find_sibling(_safety_ref, "record_par_event")
	if is_instance_valid(_safety_ref):
		_safety_ref.call("record_par_event", reason, emergency, completed, _par_units.size())


func _has_active_incident() -> bool:
	if not _active_call().is_empty():
		return true
	_fire_engine_ref = _find_sibling(_fire_engine_ref, "get_active_compartment_info")
	if is_instance_valid(_fire_engine_ref):
		var info: Dictionary = _fire_engine_ref.call("get_active_compartment_info")
		if bool(info.get("active", false)):
			return true
	_debrief_ref = _find_sibling(_debrief_ref, "is_incident_active")
	if is_instance_valid(_debrief_ref) and bool(_debrief_ref.call("is_incident_active")):
		return true
	return false


func _sync_live_ics_telemetry() -> void:
	_fire_engine_ref = _find_sibling(_fire_engine_ref, "get_active_compartment_info")
	_victim_rescue_ref = _find_sibling(_victim_rescue_ref, "get_rescue_status")
	_debrief_ref = _find_sibling(_debrief_ref, "is_incident_active")
	_overhaul_ref = _find_sibling(_overhaul_ref, "is_overhaul_active")
	_safety_ref = _find_sibling(_safety_ref, "get_two_in_two_out_status")
	_refresh_collapse_zone()
	_sync_two_in_two_out()

	if is_instance_valid(crewmates):
		if bool(crewmates.get("sizeup_360_complete")):
			mark_benchmark("sizeup_360", "Capt. Lindholm 360° complete")
		if bool(crewmates.get("hydrant_supply_active")):
			mark_benchmark("water_supply", "5-inch hydrant supply charged")
		if bool(crewmates.get("attack_water_flowing")):
			mark_benchmark("water_on_fire", "Attack line flowing")
		if bool(crewmates.get("rit_active")) and not _ric_deployed:
			_ric_deployed = true

	var fire_extinguished := false
	if is_instance_valid(_fire_engine_ref):
		var fs: Dictionary = _fire_engine_ref.call("get_fire_status") if _fire_engine_ref.has_method("get_fire_status") else {}
		if bool(fs.get("hydrant_connected", false)):
			mark_benchmark("water_supply", "Pressurized hydrant connected")
		if bool(fs.get("water_on", false)) or float(fs.get("knockdown_pct", 0.0)) >= 20.0:
			mark_benchmark("water_on_fire", "Knockdown %.0f%%" % float(fs.get("knockdown_pct", 0.0)))
		if float(fs.get("knockdown_pct", 0.0)) >= 85.0 or bool(fs.get("extinguished", false)):
			mark_benchmark("loss_stopped", "Main body knocked down")
		fire_extinguished = bool(fs.get("extinguished", false))

	var search_clear := false
	if is_instance_valid(_victim_rescue_ref):
		var rs: Dictionary = _victim_rescue_ref.call("get_rescue_status")
		var total := int(rs.get("total", 0))
		var rescued := int(rs.get("rescued", 0))
		if total > 0 and rescued >= total:
			search_clear = true
			mark_benchmark("primary_search_clear", "%d/%d victims out to AMR" % [rescued, total])
		elif total == 0:
			search_clear = true

	if is_instance_valid(_debrief_ref) and _debrief_ref.has_method("has_action"):
		if bool(_debrief_ref.call("has_action", "gas_secured")):
			mark_benchmark("utilities_controlled", "NW Natural gas secured")
		if bool(_debrief_ref.call("has_action", "hydrant_supply")):
			mark_benchmark("water_supply", "Hydrant supply established")
		if bool(_debrief_ref.call("has_action", "water_on_fire")):
			mark_benchmark("water_on_fire", "Attack line knockdown")
		if bool(_debrief_ref.call("has_action", "overhaul_complete")) and fire_extinguished and search_clear:
			mark_benchmark("fire_under_control", "Zero rekindle — overhaul complete")

	if fire_extinguished and search_clear:
		var overhaul_busy := is_instance_valid(_overhaul_ref) and bool(_overhaul_ref.call("is_overhaul_active"))
		if not overhaul_busy:
			mark_benchmark("fire_under_control", "Fire knocked down & search clear")

	_push_ics_to_debrief()


func _sync_two_in_two_out() -> void:
	## Synchronizes real NFPA 1500 / OAR 437-002-0182 2-In / 2-Out IDLH safety status with
	## SafetyAccountabilitySystem (or evaluates directly on web/standalone builds).
	var st: Dictionary = {}
	if is_instance_valid(_safety_ref) and _safety_ref.has_method("get_two_in_two_out_status"):
		st = _safety_ref.call("get_two_in_two_out_status")
	else:
		st = _evaluate_two_in_two_out_fallback()
	if st.is_empty():
		return
	_two_in_two_out = st.duplicate(true)
	var key := "%s|%s|%s" % [str(st.get("status_label", "")), str(st.get("compliant", true)), str(st.get("known_rescue_exception", false))]
	if key != _last_2in2out_key:
		_last_2in2out_key = key
		if bool(st.get("interior_active", false)):
			var compliant := bool(st.get("compliant", true))
			var rescue_ex := bool(st.get("known_rescue_exception", false))
			var reason := str(st.get("reason", ""))
			two_in_two_out_alert.emit(compliant, rescue_ex, reason)
			# If SafetyAccountabilitySystem isn't present (e.g. WebGL2), Command itself announces 2-In / 2-Out!
			if not is_instance_valid(_safety_ref) and (not compliant or rescue_ex):
				_radio("CHIEF_C4", "CHIEF C4 (IC)", reason)
		if _canvas != null:
			_canvas.queue_redraw()


func _evaluate_two_in_two_out_fallback() -> Dictionary:
	var interior_active := false
	var interior_count := 0
	var standby_count := 0
	var known_rescue := false
	if is_instance_valid(_fire_engine_ref) and is_instance_valid(crewmates):
		var info: Dictionary = _fire_engine_ref.call("get_active_compartment_info")
		if bool(info.get("active", false)) and not bool(info.get("extinguished", false)):
			var p: Variant = crewmates.get("player_ref")
			if is_instance_valid(p) and p is Node3D:
				var ppos := (p as Node3D).global_position
				if _fire_engine_ref.has_method("is_pos_in_smoke") and bool(_fire_engine_ref.call("is_pos_in_smoke", ppos)):
					interior_active = true
					interior_count = 1
			if interior_active:
				if bool(crewmates.get("backup_ff_active")):
					interior_count += 1
				if crewmates.has_method("get_active_engine9_crew"):
					for cm: Variant in crewmates.call("get_active_engine9_crew"):
						if cm == null:
							continue
						if bool(cm.get("backup_active")):
							continue
						var st_i: int = int(cm.get("state"))
						if st_i != 1: # Not SEATED
							standby_count += 1
				if _ric_deployed:
					standby_count += 2
				if is_instance_valid(_victim_rescue_ref) and _victim_rescue_ref.has_method("get_rescue_status"):
					var rs: Dictionary = _victim_rescue_ref.call("get_rescue_status")
					known_rescue = int(rs.get("total", 0)) > int(rs.get("rescued", 0))
	var compliant := true
	var label := "EXTERIOR STANDBY"
	var reason := ""
	if interior_active:
		if standby_count >= 2:
			label = "2-IN/2-OUT OK" if interior_count >= 2 else "SOLO ENTRY (2-OUT OK)"
			reason = "Interior IDLH operations with %d-Out standby RIT ready." % standby_count
		elif known_rescue:
			label = "KNOWN RESCUE EX."
			reason = "2-IN / 2-OUT KNOWN-RESCUE EXCEPTION: Interior entry authorized for trapped occupant — establishing standby RIT!"
		else:
			compliant = false
			label = "NO 2-OUT RIT!"
			reason = "2-IN / 2-OUT ALERT: Interior IDLH entry without 2-Out standby RIT (no known rescue exception) — stage RIT [R]!"
	return {
		"interior_active": interior_active,
		"interior_count": interior_count,
		"standby_rit_count": standby_count,
		"standby_rit_ready": standby_count >= 2,
		"known_rescue_exception": known_rescue,
		"compliant": compliant,
		"status_label": label,
		"reason": reason,
	}


func _refresh_collapse_zone() -> void:
	## Computes authentic NFPA 1500 / PF&R 1.5x wall-height collapse zone perimeter, accounting for
	## URM brick parapets & weakened structural states from RoofSoundingAndCollapse.
	var prev_cz := _collapse_zone_m
	var prev_urm := _is_urm_structure
	var prev_type := _construction_type

	_fire_engine_ref = _find_sibling(_fire_engine_ref, "get_active_compartment_info")
	_roof_sounding_ref = _find_sibling(_roof_sounding_ref, "get_structural_integrity_state")

	var center_found := false
	var est_wall_h := DEFAULT_BLDG_HEIGHT_M
	var ctype := "LEGACY_TIMBER"
	var is_urm := false
	var is_weakened := _evacuation_active
	var stage := 1
	var reserve := 1.0

	if is_instance_valid(_fire_engine_ref):
		var info: Dictionary = _fire_engine_ref.call("get_active_compartment_info")
		if bool(info.get("active", false)):
			var frame: Transform3D = info.get("frame", Transform3D.IDENTITY)
			_collapse_zone_center = frame.origin
			center_found = true
			var ceil_h := maxf(3.0, float(info.get("ceiling_y", 0.0)) - float(info.get("floor_y", 0.0)))
			var outer: Rect2 = info.get("outer", Rect2(-4.0, -4.0, 8.0, 8.0))
			est_wall_h = clampf(maxf(ceil_h * 2.1, minf(outer.size.x, outer.size.y) * 0.72), 6.0, 18.0)

	var call := _active_call()
	if not center_found and call.has("x") and call.has("z"):
		_collapse_zone_center = Vector3(float(call.get("scene_x", call["x"])), 0.0, float(call.get("scene_z", call["z"])))
		center_found = true

	var call_type := str(call.get("call_type", call.get("type", ""))).to_lower()
	var call_addr := str(call.get("address", call.get("name", ""))).to_lower()
	if call_type == "commercial_fire" or "hawthorne" in call_addr or "belmont" in call_addr or "division" in call_addr or "stark" in call_addr:
		ctype = "URM_BRICK"
		is_urm = true
		est_wall_h = maxf(est_wall_h, 9.2)

	if is_instance_valid(_roof_sounding_ref):
		var rst: Dictionary = _roof_sounding_ref.call("get_structural_integrity_state")
		if bool(rst.get("active", false)):
			var rc := str(rst.get("construction_type", "")).to_upper()
			if rc != "":
				ctype = rc
				is_urm = (rc == "URM_BRICK")
			var wh := float(rst.get("wall_height_m", 0.0))
			if wh > 2.5:
				est_wall_h = wh
			stage = int(rst.get("collapse_stage", 1))
			reserve = float(rst.get("min_reserve_ratio", 1.0))
			is_weakened = is_weakened or stage >= 2 or reserve < 0.65 or bool(rst.get("evacuate_ordered", false))

	var eff_wall_h := est_wall_h + (URM_PARAPET_ALLOWANCE_M if (is_urm and est_wall_h < 10.5) else 0.0)
	var cz := snappedf(eff_wall_h * COLLAPSE_ZONE_FACTOR, 0.5)
	if is_urm:
		cz = maxf(cz, URM_MIN_COLLAPSE_ZONE_M)
	if is_weakened and is_urm:
		cz = snappedf(maxf(cz, (eff_wall_h + 0.8) * COLLAPSE_ZONE_FACTOR), 0.5)

	_wall_height_m = snappedf(eff_wall_h, 0.1)
	_building_height_m = _wall_height_m
	_collapse_zone_m = cz
	_construction_type = ctype
	_is_urm_structure = is_urm
	_is_weakened_structure = is_weakened
	_collapse_stage = stage
	_min_reserve_ratio = reserve

	if absf(_collapse_zone_m - prev_cz) >= 0.4 or _is_urm_structure != prev_urm or _construction_type != prev_type:
		collapse_zone_updated.emit(_collapse_zone_m, _wall_height_m, _construction_type, _is_urm_structure)


func _resolve_ric_target() -> Vector3:
	if is_instance_valid(crewmates):
		var p: Variant = crewmates.get("player_ref")
		if is_instance_valid(p) and p is Node3D:
			return (p as Node3D).global_position
		if crewmates.has_method("get_burning_fire_pos"):
			var fp: Vector3 = crewmates.call("get_burning_fire_pos")
			if fp.is_finite():
				return fp
	if _collapse_zone_center != Vector3.ZERO:
		return _collapse_zone_center
	return Vector3.ZERO


func _compose_par_unit_report(unit_id: String, emergency: bool) -> String:
	match unit_id:
		"engine_9":
			if emergency or _evacuation_active:
				return "Engine 9 PAR — 4 firefighters accounted for, withdrawn outside %.0f m collapse zone!" % _collapse_zone_m
			return "Engine 9 PAR — 4 firefighters accounted for, working %s strategy." % _strategy
		"truck":
			if _ric_deployed:
				return "Truck Support PAR — all hands accounted for, RIC tools & ladders staged at Alpha!"
			return "Truck Support PAR — crew accounted for, standing by for ventilation or RIC!"
		"chief_c4":
			return "Chief C4 PAR — Command Post Alpha operational, tactical board current."
		"amr_309":
			if is_instance_valid(crewmates) and bool(crewmates.get("amr_on_patient")):
				return "AMR Medic 309 PAR — 2 paramedics accounted for, active patient care at triage!"
			return "AMR Medic 309 PAR — 2 paramedics accounted for, curbside triage staged!"
	return "Company PAR — all personnel accounted for."


func _push_ics_to_debrief() -> void:
	_debrief_ref = _find_sibling(_debrief_ref, "record_ics_snapshot")
	if is_instance_valid(_debrief_ref) and _debrief_ref.has_method("record_ics_snapshot"):
		_debrief_ref.call("record_ics_snapshot", get_ics_summary())


func _radio(role: String, display_speaker: String, text: String) -> void:
	if is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
		boec_radio.call("announce_tactical_transmission", role, text, display_speaker)


func _ensure_evac_audio() -> void:
	if _evac_player != null and is_instance_valid(_evac_player):
		return
	if not is_inside_tree():
		return
	_evac_player = AudioStreamPlayer.new()
	_evac_player.name = "EvacThreeBlastHorn"
	_evac_player.bus = "Master"
	_evac_player.volume_db = -5.5
	add_child(_evac_player)
	_evac_horn_wav = _bake_evac_three_blast_wav()


func _play_evac_three_blasts() -> void:
	_ensure_evac_audio()
	if is_instance_valid(_evac_player) and _evac_player.is_inside_tree() and _evac_horn_wav != null:
		if AudioServer.get_driver_name() != "Dummy":
			_evac_player.stop()
			_evac_player.stream = _evac_horn_wav
			_evac_player.play()


## Synthesizes authentic 3-long-blast Pierce Grover air horn evacuation tones (3 x 1.05s blasts).
static func _bake_evac_three_blast_wav() -> AudioStreamWAV:
	const SR := 16000
	const BLAST_S := 1.05
	const GAP_S := 0.42
	const TOTAL_S := BLAST_S * 3.0 + GAP_S * 2.0 + 0.12
	var n := int(SR * TOTAL_S)
	var data := PackedByteArray()
	data.resize(n * 2)
	for i in range(n):
		var t := float(i) / float(SR)
		var env := 0.0
		for b in range(3):
			var t0 := float(b) * (BLAST_S + GAP_S)
			var lt := t - t0
			if lt >= 0.0 and lt <= BLAST_S:
				var atk := clampf(lt / 0.04, 0.0, 1.0)
				var rel := clampf((BLAST_S - lt) / 0.06, 0.0, 1.0)
				env = maxf(env, atk * rel)
		var s := 0.0
		if env > 0.0001:
			# Dual-bell fire apparatus air horn: 248 Hz + 311 Hz with brass overtones
			var w1 := sin(TAU * 248.0 * t) * 0.46 + sin(TAU * 496.0 * t) * 0.22 + sin(TAU * 744.0 * t) * 0.10
			var w2 := sin(TAU * 311.0 * t) * 0.42 + sin(TAU * 622.0 * t) * 0.18 + sin(TAU * 933.0 * t) * 0.08
			s = clampf((w1 + w2) * 0.56 * env, -0.88, 0.88)
		data.encode_s16(i * 2, clampi(int(round(s * 32767.0)), -32768, 32767))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR
	wav.stereo = false
	wav.data = data
	return wav


# =============================================================================
# INPUT (only while open; everything that could reach the game underneath is swallowed)
# =============================================================================

func _input(event: InputEvent) -> void:
	if not _open:
		return
	var used := false
	if event is InputEventKey:
		used = _handle_key(event as InputEventKey)
	elif event is InputEventJoypadButton:
		used = _handle_pad_button(event as InputEventJoypadButton)
	elif event is InputEventJoypadMotion:
		used = _handle_pad_motion(event as InputEventJoypadMotion)
	elif event is InputEventMouse:
		used = _handle_mouse(event as InputEventMouse)
	elif event is InputEventScreenTouch or event is InputEventScreenDrag:
		used = _handle_touch(event)
	if used and is_inside_tree():
		get_viewport().set_input_as_handled()


func _handle_key(event: InputEventKey) -> bool:
	_using_pad = false
	var key := event.keycode if event.keycode != KEY_NONE else event.physical_keycode
	var is_open_key := key in [KEY_QUOTELEFT, KEY_COMMA] or event.physical_keycode == KEY_QUOTELEFT
	if not event.pressed:
		if is_open_key:
			_on_open_button_released()
		return is_open_key                            # Other releases belong to whoever saw the press
	if event.echo:
		return true
	if key == KEY_ESCAPE or is_open_key:
		close_wheel(false)
		return true
	# Blue Card ICS Command hotkeys while wheel is open
	match key:
		KEY_Q:
			_click()
			cycle_strategy()
			return true
		KEY_X:
			_click()
			close_wheel(false)
			issue_order("evacuate")
			return true
		KEY_P:
			_click()
			close_wheel(false)
			issue_order("par_check")
			return true
		KEY_R:
			_click()
			close_wheel(false)
			issue_order("deploy_ric", _mark)
			return true
	var number := -1
	if key >= KEY_1 and key <= KEY_6:
		number = key - KEY_1
	elif key >= KEY_KP_1 and key <= KEY_KP_6:
		number = key - KEY_KP_1
	if number >= 0:
		_set_hovered(number)
		close_wheel(true)
	elif key in [KEY_ENTER, KEY_KP_ENTER] and _hovered >= 0:
		close_wheel(true)
	return true


func _on_open_button_released() -> void:
	if Time.get_ticks_msec() - _opened_ms >= HOLD_MS:
		close_wheel(true)


func _handle_pad_button(event: InputEventJoypadButton) -> bool:
	_using_pad = true
	_pad_device = event.device
	if not event.pressed:
		if event.button_index == JOY_BUTTON_DPAD_LEFT:
			_on_open_button_released()
		return true
	match event.button_index:
		JOY_BUTTON_A:
			if _hovered >= 0:
				close_wheel(true)
		JOY_BUTTON_B, JOY_BUTTON_DPAD_LEFT:
			close_wheel(false)
		JOY_BUTTON_X:
			_click()
			cycle_strategy()
		JOY_BUTTON_Y:
			_click()
			close_wheel(false)
			issue_order("par_check")
		JOY_BUTTON_DPAD_UP:
			_set_hovered(posmod(_hovered - 1, SECTOR_COUNT) if _hovered >= 0 else 0)
		JOY_BUTTON_DPAD_DOWN:
			_set_hovered((_hovered + 1) % SECTOR_COUNT)
	return true


func _handle_pad_motion(event: InputEventJoypadMotion) -> bool:
	if absf(event.axis_value) > STICK_THRESHOLD:
		_using_pad = true
		_pad_device = event.device
	if event.axis == JOY_AXIS_TRIGGER_RIGHT:
		var down := event.axis_value > TRIGGER_THRESHOLD
		if down and not _trigger_down and _hovered >= 0:
			_trigger_down = true
			close_wheel(true)
			return true
		_trigger_down = down
	return true


func _handle_mouse(event: InputEventMouse) -> bool:
	if event.device == InputEvent.DEVICE_ID_EMULATION:
		return true                                   # The touch itself does the work
	var offset := event.position - _canvas.size * 0.5
	var captured := Input.mouse_mode == Input.MOUSE_MODE_CAPTURED
	if event is InputEventMouseMotion:
		var rel := (event as InputEventMouseMotion).relative
		if rel == Vector2.ZERO:
			return true
		_using_pad = false
		if captured:
			_mouse_aim = (_mouse_aim + rel).limit_length(MOUSE_AIM_MAX_PX)
			_aim_pixels(_mouse_aim, MOUSE_AIM_MIN_PX)
		else:
			if _pill_at(event.position) != "":
				_set_hovered(-1)
			else:
				_aim_pixels(offset, _inner_radius() * 0.5)
	elif event is InputEventMouseButton and event.is_pressed():
		var button := (event as InputEventMouseButton).button_index
		if button == MOUSE_BUTTON_LEFT:
			if not captured:
				var pill := _pill_at(event.position)
				if pill != "":
					_execute_ics_pill(pill)
					return true
				_aim_pixels(offset, _inner_radius() * 0.5)
			close_wheel(true)
		elif button == MOUSE_BUTTON_RIGHT:
			close_wheel(false)
	return true


func _pill_at(pos: Vector2) -> String:
	for p: Dictionary in _ics_pills:
		if (p["rect"] as Rect2).has_point(pos):
			return str(p["id"])
	return ""


func _execute_ics_pill(pill_id: String) -> void:
	_click()
	match pill_id:
		"cycle_strategy":
			cycle_strategy()
		"evacuate":
			close_wheel(false)
			issue_order("evacuate")
		"par_check":
			close_wheel(false)
			issue_order("par_check")
		"deploy_ric":
			close_wheel(false)
			issue_order("deploy_ric", _mark)


func _handle_touch(event: InputEvent) -> bool:
	var center := _canvas.size * 0.5
	if event is InputEventScreenTouch:
		var touch := event as InputEventScreenTouch
		if touch.pressed and _touch_index < 0:
			var pill := _pill_at(touch.position)
			if pill != "":
				_execute_ics_pill(pill)
				return true
			_touch_index = touch.index
			_aim_pixels(touch.position - center, _inner_radius())
			return true
		if not touch.pressed and touch.index == _touch_index:
			if (touch.position - center).length() > _outer_radius() * 1.15:
				_set_hovered(-1)                      # Lifted outside the wheel: cancel
			close_wheel(not touch.canceled)
			return true
		return false                                  # The button that opened the wheel must see its finger lift
	var drag := event as InputEventScreenDrag
	if drag.index != _touch_index:
		return false
	_aim_pixels(drag.position - center, _inner_radius())
	return true


func _aim_pixels(offset: Vector2, min_px: float) -> void:
	if offset.length() < min_px:
		_set_hovered(-1)
	else:
		set_stick_vector(offset.normalized())


# =============================================================================
# ORDERS
# =============================================================================

## Sends one order (wheel orders 1-6 OR Blue Card ICS commands).
## Returns {ok, order_id, speaker, ack}; order_issued fires only when it was accepted.
func issue_order(order_id: String, target_pos: Vector3 = Vector3.INF, address: String = "") -> Dictionary:
	var id := order_id.strip_edges().to_lower()
	var res := {"ok": false, "speaker": "", "ack": ""}
	match id:
		"second_alarm":
			res = _request_second_alarm(address, target_pos)
		"offensive", "strategy_offensive":
			res = set_strategy(STRATEGY_OFFENSIVE, address)
		"transitional", "strategy_transitional":
			res = set_strategy(STRATEGY_TRANSITIONAL, address)
		"defensive", "strategy_defensive":
			res = set_strategy(STRATEGY_DEFENSIVE, address)
		"evacuate", "evacuate_defensive", "emergency_evac":
			res = order_evacuation(address)
		"par", "par_check":
			res = initiate_par_check(false, address)
		"emergency_par":
			res = initiate_par_check(true, address)
		"ric", "deploy_ric", "rit", "deploy_rit":
			res = deploy_ric(target_pos, address)
		"utilities_controlled", "loss_stopped", "fire_under_control", "primary_search_clear", "sizeup_360", "water_supply", "water_on_fire":
			var ok_b := mark_benchmark(id, address)
			var lbl := str(_benchmarks[id]["label"])
			res = {
				"ok": ok_b,
				"speaker": "CHIEF C4 (IC)",
				"ack": "Command logs tactical benchmark: %s at %s." % [lbl, _mmss(_ics_clock_sec)] if ok_b else "%s already logged." % lbl,
			}
			if ok_b:
				_radio("CHIEF_C4", "CHIEF C4 (IC)", str(res["ack"]))
		_:
			if is_instance_valid(crewmates) and crewmates.has_method("execute_command_order"):
				res = crewmates.call("execute_command_order", id, target_pos)
	res["order_id"] = id
	if bool(res.get("ok", false)):
		order_issued.emit(id, str(res.get("speaker", "")), str(res.get("ack", "")))
	return res


func get_second_alarm_cooldown() -> float:
	if _active_call() != _alarm_call:
		return 0.0
	return maxf(0.0, (_alarm_ready_ms - Time.get_ticks_msec()) / 1000.0)


func _active_call() -> Dictionary:
	if not is_instance_valid(crewmates):
		return {}
	var call: Variant = crewmates.get("active_call")
	return call if call is Dictionary else {}


func _request_second_alarm(address: String, target: Vector3) -> Dictionary:
	var call := _active_call()
	var addr := address.strip_edges()
	if addr == "":
		addr = str(call.get("address", call.get("name", "")))
	if call.is_empty() and addr == "":
		return _boec(false, "Negative, Engine 9 — BOEC shows no active incident to upgrade.")
	if addr == "":
		addr = "the incident"
	var wait := ceili(get_second_alarm_cooldown())
	if wait > 0:
		return _boec(false, "Engine 9, your second alarm is already out — stand by.")
	_alarm_call = call.duplicate(true)
	_alarm_ready_ms = Time.get_ticks_msec() + int(SECOND_ALARM_COOLDOWN_SEC * 1000.0)

	_aid_scene = target
	if not target.is_finite() and call.has("x") and call.has("z"):
		_aid_scene = Vector3(float(call.get("scene_x", call["x"])), 0.0, float(call.get("scene_z", call["z"])))
	fleet = _find_sibling(fleet, "spawn_responding_units")
	if fleet != null and not fleet.has_method("spawn_second_alarm_box") and _aid_scene.is_finite() and not _mutual_aid_on_scene():
		_aid_call = call.duplicate(true)
		_aid_due_ms = Time.get_ticks_msec() + int(MUTUAL_AID_DELAY_SEC * 1000.0)
		for unit: Array in MUTUAL_AID_UNITS:
			if str(unit[1]) != "" and ResourceLoader.exists(unit[1]):
				ResourceLoader.load_threaded_request(unit[1])
		set_process(true)
	second_alarm_requested.emit(addr)
	return _boec(true, "BOEC copies, second alarm box assignment for %s — mutual aid companies responding!" % addr)


func _boec(ok: bool, text: String) -> Dictionary:
	if is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
		boec_radio.call("announce_tactical_transmission", "BOEC", text)
	return {"ok": ok, "speaker": "BOEC", "ack": text}


## Passes the player's mark on only when it says more than the crew already knows.
func _target_for(order_id: String) -> Vector3:
	if not _mark.is_finite() or not is_instance_valid(crewmates):
		return Vector3.INF
	var call := _active_call()
	match order_id:
		"hydrant":
			return _mark                              # Only used when it is on a hydrant
		"attack_line":
			var fire := crewmates.call("get_burning_fire_pos") as Vector3
			if fire.is_finite():
				return _mark if _mark.distance_to(fire) <= AIM_FIRE_RADIUS_M else Vector3.INF
			if call.has("x") and call.has("z"):
				var at := Vector2(float(call.get("scene_x", call["x"])), float(call.get("scene_z", call["z"])))
				return _mark if at.distance_to(Vector2(_mark.x, _mark.z)) <= AIM_CALL_RADIUS_M else Vector3.INF
			return _mark
		"sizeup_search":
			return _mark if call.is_empty() else Vector3.INF
	return Vector3.INF


func _read_mark() -> Vector3:
	var cam := get_viewport().get_camera_3d()
	if cam == null or cam.get_world_3d() == null:
		return Vector3.INF
	var from := cam.global_position
	var q := PhysicsRayQueryParameters3D.create(from, from - cam.global_basis.z * AIM_RANGE_M)
	var skip: Array[RID] = []
	if is_instance_valid(crewmates):
		for key: String in ["player_ref", "engine9_ref"]:
			var body: Variant = crewmates.get(key)
			if is_instance_valid(body) and body is CollisionObject3D:
				skip.append((body as CollisionObject3D).get_rid())
	q.exclude = skip
	var hit := cam.get_world_3d().direct_space_state.intersect_ray(q)
	if hit.is_empty() or from.distance_to(hit["position"]) < AIM_MIN_M:
		return Vector3.INF
	return hit["position"]


func _find_sibling(known: Node, method: String) -> Node:
	if is_instance_valid(known):
		return known
	if get_parent() != null:
		for ch in get_parent().get_children():
			if ch != self and ch.has_method(method):
				return ch
	return null


# =============================================================================
# SECOND ALARM UNITS (staged in the fleet, so clearing the call removes them too)
# =============================================================================

func _mutual_aid_on_scene() -> bool:
	for u: Variant in fleet.get("active_responding_units"):
		if is_instance_valid(u) and (u as Node).has_meta(MUTUAL_AID_META):
			return true
	return false


func _aid_models_ready() -> bool:
	for unit: Array in MUTUAL_AID_UNITS:
		if str(unit[1]) != "" and ResourceLoader.load_threaded_get_status(unit[1]) == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			return false
	return true


func _spawn_mutual_aid() -> void:
	_aid_due_ms = -1
	var scenes := {}
	for unit: Array in MUTUAL_AID_UNITS:              # Collect them even when cancelled, or the loads stay pending
		if str(unit[1]) != "" and ResourceLoader.load_threaded_get_status(unit[1]) == ResourceLoader.THREAD_LOAD_LOADED:
			scenes[unit[1]] = ResourceLoader.load_threaded_get(unit[1])
	if not is_instance_valid(fleet) or _active_call() != _aid_call:
		return                                        # Call cleared or replaced while they were responding
	var root := fleet.get("_responding_root") as Node3D
	if root == null:
		return
	var spots := _staging_spots(MUTUAL_AID_UNITS.size())
	for i in range(spots.size()):
		var spec: Array = MUTUAL_AID_UNITS[i]
		var at: Vector3 = spots[i]["pos"]
		var yaw: float = spots[i]["yaw"]
		var unit: Node3D
		if str(spec[1]) == "":
			unit = fleet.call("_spawn_amr_unit", "Mutual_Aid_AMR", at, yaw)
		else:
			unit = Node3D.new()
			unit.name = "Mutual_Aid_%s" % str(spec[0])
			unit.position = at
			root.add_child(unit)
			var size: Vector3 = spec[2]
			if scenes.has(spec[1]):
				var vis := (scenes[spec[1]] as PackedScene).instantiate() as Node3D
				if spec[0] == "mutual_engine":
					vis.scale = Vector3(2.58 / 3.91, 3.08 / 4.10, 1.0)    # Same mesh proportions as Engine 9
				fleet.call("_set_vis_range", vis, 340.0)
				unit.add_child(vis)
			else:
				fleet.call("_add_fallback_box", unit, Vector3(0.0, size.y * 0.5, 0.0), size, Color(0.74, 0.04, 0.04))
			fleet.call("_add_vehicle_collider", unit, "Solid_Layer3", Vector3(0.0, size.y * 0.5, 0.0), size)
			fleet.call("_attach_emergency_lights", unit, spec[0], spec[3], spec[4], true)
		fleet.call("_align_to_terrain_slope", unit, at.x, at.z, yaw)
		unit.set_meta("unit_kind", spec[0])
		unit.set_meta(MUTUAL_AID_META, true)
		(fleet.get("active_responding_units") as Array).append(unit)


## Kerb-lane spots 26-80 m from the scene, clear of buildings, rigs and the player; out of view first.
func _staging_spots(count: int) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var wd: Variant = crewmates.get("world_data")
	if not is_instance_valid(wd):
		return out
	var scene := Vector2(_aid_scene.x, _aid_scene.z)
	var taken: Array[Vector2] = []
	for key: String in ["engine9_ref", "player_ref"]:
		var n: Variant = crewmates.get(key)
		if is_instance_valid(n) and n is Node3D and (n as Node3D).is_inside_tree():
			taken.append(Vector2((n as Node3D).global_position.x, (n as Node3D).global_position.z))
	for u: Variant in fleet.get("active_responding_units"):
		if is_instance_valid(u):
			taken.append(Vector2((u as Node3D).global_position.x, (u as Node3D).global_position.z))

	var cam := get_viewport().get_camera_3d()
	var options: Array[Dictionary] = []
	for lane: Variant in wd.get("traffic_lanes"):
		var pts: Array = (lane as Dictionary).get("pts", []) if lane is Dictionary else []
		for i in range(pts.size() - 1):
			var a := Vector2(float(pts[i][0]), float(pts[i][1]))
			var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
			var length := a.distance_to(b)
			if length < 8.0 or Geometry2D.get_closest_point_to_segment(scene, a, b).distance_to(scene) > 80.0:
				continue
			var dir := (b - a) / length
			var along := 5.0
			while along < length - 4.0:
				var p := a + dir * along + Vector2(-dir.y, dir.x) * 2.4
				var d := p.distance_to(scene)
				along += 8.0
				if d < 26.0 or d > 80.0:
					continue
				var pos := Vector3(p.x, float(wd.call("sample_height", p.x, p.y)), p.y)
				var seen := cam != null and cam.is_position_in_frustum(pos + Vector3.UP)
				options.append({"pos": pos, "xz": p, "yaw": atan2(-dir.x, -dir.y), "score": d + (100.0 if seen else 0.0)})
	options.sort_custom(func(x: Dictionary, y: Dictionary) -> bool: return x["score"] < y["score"])
	for o in options:
		if out.size() >= count:
			break
		var clear := bool(crewmates.call("is_clear_of_buildings", o["xz"], 2.2))
		for t in taken:
			clear = clear and t.distance_to(o["xz"]) > 13.0
		if clear:
			out.append(o)
			taken.append(o["xz"])
	return out


# =============================================================================
# DRAWING (redrawn on change, never per frame)
# =============================================================================

func _inner_ratio() -> float:
	return 0.43


func _outer_radius() -> float:
	return minf(_canvas.size.x, _canvas.size.y) * 0.27


func _inner_radius() -> float:
	return _outer_radius() * _inner_ratio()


func _status_for(order_id: String) -> String:
	if order_id == "second_alarm":
		var wait := ceili(get_second_alarm_cooldown())
		return "DISPATCHED %d:%02d" % [wait / 60, wait % 60] if wait > 0 else ""
	if not is_instance_valid(crewmates):
		return ""
	match order_id:
		"hydrant": return "CHARGED" if bool(crewmates.get("hydrant_supply_active")) else ""
		"attack_line": return "FLOWING" if bool(crewmates.get("attack_water_flowing")) else ""
		"sizeup_search": return "360 COMPLETE" if bool(crewmates.get("sizeup_360_complete")) else ""
		"amr_triage": return "ON PATIENT" if bool(crewmates.get("amr_on_patient")) else ""
	return ""


func _strategy_color() -> Color:
	match _strategy:
		STRATEGY_TRANSITIONAL: return COL_AMBER
		STRATEGY_DEFENSIVE: return COL_GOLD
	return COL_CRIMSON


func _draw_wheel() -> void:
	var c := _canvas
	var center := c.size * 0.5
	var r1 := _outer_radius()
	var r0 := _inner_radius()
	var k := r1 / 400.0                               # Design units: the wheel is 400 px in radius
	if k < 0.05:
		return
	for i in SECTOR_COUNT:
		if i != _hovered:
			_draw_sector(center, r0, r1, k, i, false)
	if _hovered >= 0:
		_draw_sector(center, r0, r1, k, _hovered, true)
	_draw_hub(center, r0, k)
	_draw_blue_card_strips(center, r1, k)


func _draw_sector(center: Vector2, r0: float, r1: float, k: float, idx: int, hot: bool) -> void:
	var c := _canvas
	var order: Array = ORDERS[idx]
	var accent: Color = order[4]
	var mid := idx * SECTOR_ARC - PI * 0.5
	var outer := r1 * (1.05 if hot else 1.0)
	var inner := r0 + 7.0 * k
	var gap := 3.0 * k
	var pts := PackedVector2Array()
	var cols := PackedColorArray()
	var steps := 24
	for s in steps + 1:
		pts.append(center + Vector2.from_angle(lerpf(mid - SECTOR_ARC * 0.5 + gap / outer, mid + SECTOR_ARC * 0.5 - gap / outer, float(s) / steps)) * outer)
		cols.append(Color(accent.darkened(0.35), 0.80) if hot else COL_GLASS)
	for s in steps + 1:
		pts.append(center + Vector2.from_angle(lerpf(mid + SECTOR_ARC * 0.5 - gap / inner, mid - SECTOR_ARC * 0.5 + gap / inner, float(s) / steps)) * inner)
		cols.append(Color(accent.darkened(0.78), 0.86) if hot else Color(COL_GLASS, 0.86))
	c.draw_polygon(pts, cols)
	pts.append(pts[0])
	c.draw_polyline(pts, Color(accent, 0.95) if hot else Color(1.0, 1.0, 1.0, 0.16), (2.2 if hot else 1.2) * k, true)
	var half := SECTOR_ARC * 0.5 - 0.02
	if hot:
		for g in 4:
			c.draw_arc(center, outer + (6.0 + g * 4.0) * k, mid - half, mid + half, 32, Color(accent, 0.32 - g * 0.08), 5.0 * k, true)
	c.draw_arc(center, outer - 4.0 * k, mid - half, mid + half, 32, Color(accent, 1.0 if hot else 0.80), (5.0 if hot else 3.5) * k, true)

	var at := center + Vector2.from_angle(mid) * (inner + outer) * 0.5
	var num_at := at - Vector2(0.0, 48.0 * k)
	c.draw_circle(num_at, 15.0 * k, Color(accent, 1.0 if hot else 0.22))
	c.draw_arc(num_at, 15.0 * k, 0.0, TAU, 32, accent, 1.5 * k, true)
	_draw_text(str(idx + 1), num_at, 18.0 * k, 24.0 * k, Color(0.03, 0.03, 0.05) if hot else accent, true, not hot)
	_draw_text(str(order[1]), at - Vector2(0.0, 14.0 * k), 17.0 * k, 200.0 * k, COL_TEXT if hot else accent, true)
	_draw_text(str(order[2]), at + Vector2(0.0, 10.0 * k), 22.0 * k, 205.0 * k, COL_TEXT, true)
	var status := _status_for(str(order[0]))
	if status != "":
		_draw_text(status, at + Vector2(0.0, 36.0 * k), 14.0 * k, 180.0 * k, COL_GOLD, true)


func _draw_hub(center: Vector2, r0: float, k: float) -> void:
	var c := _canvas
	var strat_col := _strategy_color()
	c.draw_circle(center, r0 - 2.0 * k, Color(0.025, 0.032, 0.048, 0.80))
	c.draw_arc(center, r0 - 2.0 * k, 0.0, TAU, 96, strat_col, 3.5 * k, true)
	c.draw_arc(center, r0 - 9.0 * k, 0.0, TAU, 96, Color(COL_GOLD, 0.45), 1.3 * k, true)
	var width := r0 * 1.62
	_draw_text("PF&R BLUE CARD", center - Vector2(0.0, 88.0 * k), 14.0 * k, width * 0.78, COL_GOLD, true)
	_draw_text(_strategy, center - Vector2(0.0, 62.0 * k), 15.0 * k, width * 0.78, strat_col, true)
	if _hovered < 0:
		_draw_text("Issue Order", center - Vector2(0.0, 2.0 * k), 29.0 * k, width, COL_TEXT, true)
		_draw_text("Right stick, then A" if _using_pad else "Point, or press 1-6", center + Vector2(0.0, 32.0 * k), 15.0 * k, width, COL_DIM, false)
	else:
		var order: Array = ORDERS[_hovered]
		var dir := Vector2.from_angle(_hovered * SECTOR_ARC - PI * 0.5)
		var side := dir.orthogonal() * 9.0 * k
		var base := center + dir * (r0 - 20.0 * k)
		c.draw_colored_polygon(PackedVector2Array([base + side, base + dir * 13.0 * k, base - side]), order[4])
		_draw_text(str(order[1]), center - Vector2(0.0, 32.0 * k), 19.0 * k, width, order[4], true)
		_draw_text(str(order[2]), center - Vector2(0.0, 2.0 * k), 30.0 * k, width, COL_TEXT, true)
		_draw_text(str(order[3]), center + Vector2(0.0, 30.0 * k), 15.0 * k, width, COL_DIM, false)
	_draw_text("B to cancel" if _using_pad else "Esc to cancel", center + Vector2(0.0, 96.0 * k), 14.0 * k, width * 0.7, COL_DIM, false)


## Draws the Blue Card NIMS ICS top status strip, 4 quick ICS action pills, and 7 company benchmarks.
func _draw_blue_card_strips(center: Vector2, r1: float, k: float) -> void:
	var c := _canvas
	_ics_pills.clear()
	var vp := c.size
	var strat_col := _strategy_color()

	# 1. Top Blue Card Command Header Strip (above wheel)
	var top_w := minf(vp.x - 40.0, maxf(540.0, r1 * 2.55))
	var top_h := maxf(34.0, 44.0 * k)
	var top_y := maxf(16.0, center.y - r1 - top_h - 18.0 * k)
	var top_rect := Rect2(center.x - top_w * 0.5, top_y, top_w, top_h)
	c.draw_rect(top_rect, Color(0.03, 0.04, 0.06, 0.86), true)
	c.draw_rect(top_rect, Color(strat_col, 0.72), false, 1.5)
	var par_rem := maxf(0.0, _par_interval_sec - _par_timer_sec)
	var par_str := "PAR POLLING" if _par_in_progress else ("NEXT PAR %s (%d)" % [_mmss(par_rem), _par_count])
	var ric_str := "RIC DEPLOYED" if _ric_deployed else "RIC STANDBY"
	var cz_tag := "1.5x URM COLLAPSE: %.0f m" % _collapse_zone_m if _is_urm_structure else ("1.5x WEAKENED ZONE: %.0f m" % _collapse_zone_m if _is_weakened_structure else "1.5x COLLAPSE ZONE: %.0f m" % _collapse_zone_m)
	var t2_lbl := str(_two_in_two_out.get("status_label", "2-IN/2-OUT OK"))
	var header_txt := "NIMS ICS: %s  |  %s  |  %s  |  %s  |  %s" % [
		_strategy, cz_tag, t2_lbl, par_str, ric_str
	]
	_draw_text(header_txt, top_rect.get_center(), 15.0 * k, top_w - 20.0, COL_TEXT, true)

	# 2. Bottom Quick Blue Card Action Pills (below wheel)
	var pill_defs: Array[Array] = [
		["cycle_strategy", "[Q] STRATEGY: %s" % _strategy, strat_col],
		["evacuate", "[X] EVACUATE (3-BLAST)", COL_CRIMSON],
		["par_check", "[P] PAR ROLL CALL", COL_CYAN],
		["deploy_ric", "[R] %s" % ("RIC ACTIVE" if _ric_deployed else "DEPLOY RIC"), COL_GOLD if not _ric_deployed else COL_EMERALD],
	]
	var gap := 10.0
	var bar_w := minf(vp.x - 36.0, maxf(600.0, r1 * 2.80))
	var pill_w := (bar_w - gap * float(pill_defs.size() - 1)) / float(pill_defs.size())
	var pill_h := maxf(30.0, 38.0 * k)
	var pills_y := minf(vp.y - pill_h - 46.0, center.y + r1 + 18.0 * k)
	var x0 := center.x - bar_w * 0.5
	for i in range(pill_defs.size()):
		var pd: Array = pill_defs[i]
		var col: Color = pd[2]
		var rect := Rect2(x0 + float(i) * (pill_w + gap), pills_y, pill_w, pill_h)
		c.draw_rect(rect, Color(col.darkened(0.72), 0.88), true)
		c.draw_rect(rect, Color(col, 0.85), false, 1.5)
		_draw_text(str(pd[1]), rect.get_center(), 14.0 * k, pill_w - 10.0, COL_TEXT, true)
		_ics_pills.append({"id": str(pd[0]), "rect": rect})

	# 3. Compact 7-Benchmark Blue Card Tracker Row (beneath the pills)
	var bm_y := pills_y + pill_h + 10.0
	if bm_y + 24.0 <= vp.y - 6.0:
		var bm_rect := Rect2(x0, bm_y, bar_w, 26.0)
		c.draw_rect(bm_rect, Color(0.025, 0.032, 0.048, 0.82), true)
		c.draw_rect(bm_rect, Color(1.0, 1.0, 1.0, 0.14), false, 1.0)
		var slot_w := bar_w / float(BENCHMARK_SPECS.size())
		for i in range(BENCHMARK_SPECS.size()):
			var bid := str(BENCHMARK_SPECS[i][0])
			var row: Dictionary = _benchmarks[bid]
			var done := bool(row["done"])
			var short_lbl := _short_benchmark_label(bid)
			var txt := "%s %s" % ["✓" if done else "○", short_lbl]
			if done and float(row["at_sec"]) >= 0.0:
				txt += " %s" % _mmss(float(row["at_sec"]))
			var cx := x0 + (float(i) + 0.5) * slot_w
			_draw_text(txt, Vector2(cx, bm_y + 13.0), 12.0 * k, slot_w - 6.0, COL_EMERALD if done else COL_DIM, done, true)


static func _short_benchmark_label(bid: String) -> String:
	match bid:
		"sizeup_360": return "360°"
		"water_supply": return "SUPPLY"
		"water_on_fire": return "WATER"
		"primary_search_clear": return "SEARCH"
		"utilities_controlled": return "UTILS"
		"loss_stopped": return "LOSS"
		"fire_under_control": return "CONTROL"
	return bid.to_upper()


static func _mmss(sec: float) -> String:
	var t := maxi(0, int(floorf(sec)))
	return "%d:%02d" % [t / 60, t % 60]


## Centred on `at`. Shrinks to fit max_w.
func _draw_text(text: String, at: Vector2, px: float, max_w: float, col: Color, bold: bool, outline: bool = true) -> void:
	var font: Font = _font_bold if bold else _font
	var size := maxi(11, roundi(px))      # The compact wheel scales labels down: keep them readable
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	if w > max_w:
		size = maxi(6, floori(size * max_w / w))
		w = font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var pos := Vector2(at.x - w * 0.5, at.y + (font.get_ascent(size) - font.get_descent(size)) * 0.5)
	if outline:
		_canvas.draw_string_outline(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, maxi(2, roundi(size * 0.2)), Color(0.0, 0.0, 0.0, 0.65))
	_canvas.draw_string(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)
