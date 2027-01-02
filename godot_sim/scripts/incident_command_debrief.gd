class_name IncidentCommandDebrief
extends CanvasLayer
## PF&R Battalion Chief Training-Academy After-Action Review (AAR) & Career Tracker.
##
## Lifecycle: start_incident -> mark_rollout -> mark_on_scene -> record_action / tick_health
##            -> complete_incident (logs, saves, emits incident_completed — NEVER auto-popups!)
##            -> show_investigation_debrief / show_debrief / [F8] or [Shift+F8] (on-demand AAR) -> close_debrief
##
## CRITICAL NON-DISRUPTION RULE:
##   - NEVER auto-popup or interrupt live gameplay on incident completion or safety events!
##   - Opens ONLY when explicitly requested via show_investigation_debrief(), show_debrief(),
##     open_investigation(), open_debrief(), toggle_debrief(), or [F8]/[Shift+F8].
##
## Score (100): turnout 15 + travel 25 + tactical objectives 45 + SCBA discipline 15.
## Battalion Chief NFPA 1410 Training-Academy Evaluation (6 pillars):
##   1. Turnout & Response Time (NFPA 1710 / 1410 benchmarks)
##   2. 360° Size-Up & Reading Smoke Accuracy (Dave Dodson VVDC recognition & flow-path judgment)
##   3. Water-on-Fire Time & Hydrant Supply (NFPA 1410 initial attack flow, 5" LDH supply & PDP)
##   4. Neutral-Plane & Thermal Discipline (overhead gas cooling, neutral-plane preservation & floor flux)
##   5. Structural Collapse & Vent Coordination (roof sounding, 1.5x collapse zone & coordinated vent)
##   6. Victim Rescue & Crew PAR Accountability (Primary Search, SCBA/PASS/LUNAR Mayday & PAR)

signal incident_started(call: Dictionary)
signal action_recorded(action_key: String, label: String)
signal incident_completed(summary: Dictionary)
signal debrief_closed()
signal career_updated(career: Dictionary)
signal aar_toggled(open: bool)

const TURNOUT_FIRE_SEC := 80.0
const TURNOUT_EMS_SEC := 60.0
const TRAVEL_SEC := 240.0
const GOLD_TURNOUT_SEC := 60.0         # shown on every card; the score still uses the 80 s / 60 s limits above

const PTS_TURNOUT := 15.0
const PTS_TRAVEL := 25.0
const PTS_TACTICAL := 45.0
const PTS_SCBA := 15.0
const SCBA_PASS_PCT := 90.0

const TELEMETRY_POLL_SEC := 0.50
const PDP_TOLERANCE_PSI := 28.0
const PDP_DEFAULT_TARGET_PSI := 145.0
const PDP_OVERPRESSURE_PSI := 215.0
const PDP_UNDERPRESSURE_PSI := 80.0
const ROOF_CRITICAL_INTEGRITY := 0.30
const NFPA1410_WATER_EXEMPLARY_SEC := 90.0
const NFPA1410_WATER_PASS_SEC := 120.0
const NFPA1410_NEUTRAL_PLANE_WARN_M := 1.00
const NFPA1410_FLASHOVER_FLUX_KW_M2 := 20.0

const ACTION_LABELS := {
	"hydrant_supply": "Established pressurized hydrant supply",
	"water_on_fire": "Charged attack line knocked down fire",
	"ceiling_pulled": "Pulled ceiling to expose concealed attic fire",
	"roof_vented": "Cut vertical roof ventilation opening",
	"gas_secured": "Shut off ruptured NW Natural gas main",
	"patient_assessed": "Assessed & stabilized patient on scene",
	"bystanders_evacuated": "Cleared civilians from hazard zone",
	"victim_rescued": "Carried trapped victim out to EMS",
	"overhaul_complete": "Completed overhaul with no hidden fire left",
	"ppv_deployed": "Deployed PPV fan & cleared smoke",
	"extrication_complete": "Freed trapped patient with Jaws of Life",
}
const SCBA_KEY := "scba_discipline"
const VICTIM_KEY := "victim_rescued"
## Paid on top of the 25 XP every action earns. victim_rescued pays once per victim.
const BONUS_XP := {"victim_rescued": 150, "overhaul_complete": 75, "ppv_deployed": 50, "extrication_complete": 100}

const MEDAL_TURNOUT := "NFPA 1710 Gold Turnout (<60s)"
const MEDAL_LIFESAVER := "Lifesaver Medal"
const MEDAL_OVERHAUL := "Zero-Rekindle Overhaul"
const MEDAL_JAWS := "Jaws of Life Rescue"

## Objectives and their share of the tactical score. Each set sums to 100.
const OBJECTIVES := {
	"fire": {"water_on_fire": 40, "hydrant_supply": 20, "ceiling_pulled": 15, "bystanders_evacuated": 15, "roof_vented": 10},
	"gas": {"gas_secured": 55, "bystanders_evacuated": 30, "hydrant_supply": 15},
	"ems": {"patient_assessed": 80, "bystanders_evacuated": 20},
	"mvc": {"patient_assessed": 60, "bystanders_evacuated": 25, "hydrant_supply": 15},
}
const TYPE_TITLES := {"fire": "STRUCTURE FIRE", "gas": "GAS EMERGENCY", "ems": "MEDICAL", "mvc": "VEHICLE CRASH"}

const FAILED_OUTCOMES: Array[String] = ["FAILED", "LOST", "ABANDONED", "CANCELLED"]
const RANKS: Array[Dictionary] = [
	{"title": "Probationary FF", "xp": 0},
	{"title": "Firefighter", "xp": 400},
	{"title": "Senior FF", "xp": 1200},
	{"title": "Apparatus Operator", "xp": 2500},
	{"title": "Lieutenant", "xp": 4500},
	{"title": "Captain", "xp": 7000},
	{"title": "Battalion Chief", "xp": 10000},
]
const GRADE_XP := {"S": 150, "A": 75, "B": 25, "C": 0, "F": 0}
const SAFE_XP := 150                   # no violation on the call
const REPRIMAND_XP := -100
const CITATION_XP := -25               # each violation too small for discipline
const STANDDOWN_STATUSES: Array[String] = ["ADMIN_LEAVE", "TERMINATED"]
const SAFETY_LINES_MAX := 3            # lines under the verdict: itemised violations, or two and a count of the rest
const LOG_LIMIT := 50
const RECENT_LIMIT := 10
const SAVE_VERSION := 1
const SAVE_MAX_COUNT := 1.0e9          # a hand-edited save cannot overflow the counters

const COL_GOLD := Color(1.0, 0.80, 0.30)
const COL_EMERALD := Color(0.30, 0.95, 0.61)
const COL_AMBER := Color(1.0, 0.66, 0.24)
const COL_BLUE := Color(0.46, 0.78, 1.0)
const COL_CRIMSON := Color(1.0, 0.32, 0.27)
const COL_TEXT := Color(0.93, 0.95, 0.99)
const COL_DIM := Color(0.62, 0.69, 0.79)
const GRADE_COLORS := {"S": COL_GOLD, "A": COL_EMERALD, "B": COL_BLUE, "C": COL_AMBER, "F": COL_CRIMSON}

static var _career: Dictionary = _new_career()
static var _loaded_path: String = ""
static var _shift_xp: int = 0          # this game session only
static var _shift_calls: int = 0
static var _demo_backup: Dictionary = {}    # the real career while a demo preview is up; empty otherwise

## Set before add_child() to use another file.
var save_path: String = "user://career_save.json"

var _call: Dictionary = {}
var _type: String = ""
var _objectives: Dictionary = {}
var _active: bool = false
var _clock: float = 0.0
var _rollout_at: float = -1.0
var _on_scene_at: float = -1.0
var _actions: Dictionary = {}          # key -> {"at_sec", "details": Array[String]}
var _smoke_sec: float = 0.0
var _smoke_on_air_sec: float = 0.0
var _victims_this_call: int = 0
var _rescue_xp_paid: int = 0           # already in the career; complete_incident must not pay it twice
var _new_medals: Array[String] = []    # first earned on this call
var _safety: Dictionary = {}           # latest SafetyAccountabilitySystem summary; empty when nothing reports one
var _last_summary: Dictionary = {}     # Most recently completed incident AAR (opened only on demand)

# Battalion Chief Training-Academy live telemetry counters
var _telemetry: Dictionary = {}
var _ics_snapshot: Dictionary = {}
var _poll_accum: float = 0.0

# Lazy sibling caches (discovered cleanly from parent scene without modifying other scripts)
var _fire_ref: Node = null
var _pump_ref: Node = null
var _hydraulics_ref: Node = null
var _roof_ref: Node = null
var _turnout_ref: Node = null
var _orders_ref: Node = null
var _victim_ref: Node = null
var _smoke_hud_ref: Node = null
var _mayday_ref: Node = null
var _player_ref: Node3D = null

var _open: bool = false
var _opened_while_active: bool = false
var _restore_capture: bool = false
var _root: Control
var _center: CenterContainer
var _card: PanelContainer
var _scroll: ScrollContainer


func _init() -> void:
	layer = 9
	_reset_telemetry()


func _ready() -> void:
	if _loaded_path != save_path:
		load_career()
	_root = Control.new()
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.visible = _open
	add_child(_root)
	var backdrop := ColorRect.new()
	backdrop.color = Color(0.01, 0.02, 0.04, 0.72)
	backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.add_child(backdrop)
	_center = CenterContainer.new()
	_center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_center)


func _process(delta: float) -> void:
	tick_clock(delta)
	if _active:
		_poll_accum += delta
		if _poll_accum >= TELEMETRY_POLL_SEC:
			var dt := _poll_accum
			_poll_accum = 0.0
			_sample_live_telemetry(dt)


# =============================================================================
# INCIDENT TRACKING & ACADEMY TELEMETRY
# =============================================================================

func _reset_telemetry() -> void:
	_telemetry = {
		# Pillar 2: 360° Size-Up & Reading Smoke Accuracy
		"sizeup_hud_viewed_sec": 0.0,
		"sizeup_regimes_seen": [],
		"smoke_red_flags_observed": 0,
		"attic_push_seen": false,
		"backdraft_primed_seen": false,
		"backdraft_blast_triggered": false,
		"vent_limited_seen": false,
		"flashover_seen": false,
		"door_controlled_before_push": true,
		# Pillar 3: Water-on-Fire Time & Hydrant Supply
		"water_first_at_sec": -1.0,
		"min_tank_gal_before_hydrant": 500.0,
		"tank_ran_dry": false,
		"hydrant_before_dry": false,
		"pdp_samples": 0,
		"pdp_good_samples": 0,
		"pdp_overpressure_samples": 0,
		"pdp_underpressure_samples": 0,
		"avg_pdp_psi": 0.0,
		"target_pdp_psi": PDP_DEFAULT_TARGET_PSI,
		# Pillar 4: Neutral-Plane & Thermal Discipline
		"peak_upper_temp_c": 22.0,
		"min_upper_temp_after_water_c": 9999.0,
		"upper_layer_cooled": false,
		"min_neutral_plane_m": 2.65,
		"last_neutral_plane_m": 2.65,
		"neutral_plane_lifted": false,
		"peak_floor_flux_kwm2": 0.0,
		"flashover_exposure_sec": 0.0,
		# Pillar 5: Structural Collapse & Vent Coordination
		"roof_sounded_count": 0,
		"roof_min_integrity": 1.0,
		"roof_critical_seen": false,
		"roof_collapse_fall": false,
		"collapse_zone_sec": 0.0,
		"collapse_zone_breach_sec": 0.0,
		"collapse_zone_m": 12.0,
		"roof_vented_at_sec": -1.0,
		"vent_before_water": false,
		# Pillar 6: Victim Rescue, SCBA / PASS / Mayday & Crew PAR Accountability
		"vibralert_triggered": false,
		"vibralert_responded": true,
		"air_depleted_zero": false,
		"min_air_psi": 4500.0,
		"pass_full_alarm_sec": 0.0,
		"mayday_triggered": false,
		"mayday_cleared": false,
		"mayday_lunar_complete": false,
		"mayday_trigger_source": "",
		"victims_total": 0,
		"victims_rescued_alive": 0,
		"victims_rescued_total": 0,
		"par_completed_count": 0,
		"strategy_switches": 0,
		"evacuation_ordered": false,
	}
	_ics_snapshot = {}
	_poll_accum = 0.0


## `call` is any dispatch dictionary. Used when present: name, address, category, objectives
## (Array of action keys that apply) and an explicit type under call_type / incident_type / type / nature.
## Starting a new incident drops an unfinished one without logging it. An open debrief is dismissed
## without debrief_closed, so a handler that clears the old callout cannot clear this new one.
func start_incident(call: Dictionary) -> void:
	if call.is_empty():
		return
	_hide_debrief()
	_call = call.duplicate()
	_type = classify_call(call)
	_objectives = (OBJECTIVES[_type] as Dictionary).duplicate()
	var wanted: Array = call.get("objectives", [])
	if not wanted.is_empty():
		_objectives.clear()
		for key in wanted:
			if ACTION_LABELS.has(str(key)):
				_objectives[str(key)] = int(OBJECTIVES[_type].get(str(key), 20))
	_clock = 0.0
	_rollout_at = -1.0
	_on_scene_at = -1.0
	_actions = {}
	_smoke_sec = 0.0
	_smoke_on_air_sec = 0.0
	_victims_this_call = 0
	_rescue_xp_paid = 0
	_new_medals.clear()
	_reset_telemetry()
	_active = true
	incident_started.emit(_call)


## Latest state of the safety ledger, from SafetyAccountabilitySystem.get_safety_summary(). Call it whenever that changes.
func set_safety_summary(summary: Dictionary) -> void:
	_safety = summary.duplicate(true)


## Receives live Blue Card ICS benchmarks, strategy, collapse-zone, and PAR snapshots from IncidentCommandOrders.
func record_ics_snapshot(ics: Dictionary) -> void:
	if ics.is_empty():
		return
	_ics_snapshot = ics.duplicate(true)
	if not _active:
		return
	var par: Dictionary = ics.get("par", {})
	_telemetry["par_completed_count"] = maxi(int(_telemetry["par_completed_count"]), int(par.get("completed_checks", 0)))
	var hist: Array = ics.get("strategy_history", [])
	_telemetry["strategy_switches"] = maxi(0, hist.size() - 1)
	if bool(ics.get("evacuation_active", false)) or int(ics.get("evacuation_count", 0)) > 0:
		_telemetry["evacuation_ordered"] = true
	if float(ics.get("collapse_zone_m", 0.0)) > 0.0:
		_telemetry["collapse_zone_m"] = float(ics.get("collapse_zone_m", 12.0))


## Direct telemetry injection hook for tactical events (and automated academy grading checks).
func record_tactical_telemetry(key: String, value: Variant) -> void:
	if _telemetry.has(key):
		_telemetry[key] = value


## Records a live Dave Dodson Reading Smoke observation for the 360° Size-Up academy evaluation pillar.
func record_sizeup_observation(regime_name: String, red_flag: String = "") -> void:
	if not _active:
		return
	var r := regime_name.strip_edges().to_upper()
	if r.is_empty() or r == "NONE":
		return
	var seen: Array = _telemetry["sizeup_regimes_seen"]
	if not seen.has(r):
		seen.append(r)
	if "ATTIC" in r:
		_telemetry["attic_push_seen"] = true
	if not red_flag.strip_edges().is_empty():
		_telemetry["smoke_red_flags_observed"] = int(_telemetry["smoke_red_flags_observed"]) + 1


func has_completed_aar() -> bool:
	return not _last_summary.is_empty()


func _find_sibling(known: Node, method: String) -> Node:
	if is_instance_valid(known):
		return known
	if get_parent() != null:
		for ch in get_parent().get_children():
			if ch != self and ch.has_method(method):
				return ch
	return null


func _sample_live_telemetry(dt: float) -> void:
	if get_parent() == null:
		return
	_fire_ref = _find_sibling(_fire_ref, "get_vvdc_state")
	_pump_ref = _find_sibling(_pump_ref, "get_pump_panel_world_pos")
	_hydraulics_ref = _find_sibling(_hydraulics_ref, "get_hydraulics_telemetry")
	_roof_ref = _find_sibling(_roof_ref, "get_sounding_status")
	_turnout_ref = _find_sibling(_turnout_ref, "get_scba_pass_telemetry")
	_orders_ref = _find_sibling(_orders_ref, "get_ics_summary")
	_victim_ref = _find_sibling(_victim_ref, "get_rescue_status")
	_smoke_hud_ref = _find_sibling(_smoke_hud_ref, "get_dodson_sizeup_summary")
	_mayday_ref = _find_sibling(_mayday_ref, "get_mayday_state")
	if not is_instance_valid(_player_ref):
		var p: Variant = get_parent().get("player")
		if is_instance_valid(p) and p is Node3D:
			_player_ref = p as Node3D

	# 1. Reading Smoke, Neutral-Plane & Thermal Discipline telemetry
	var fire_active := false
	var fire_center := Vector3.ZERO
	if is_instance_valid(_fire_ref):
		var vv: Dictionary = _fire_ref.call("get_vvdc_state")
		var fs: Dictionary = _fire_ref.call("get_fire_status") if _fire_ref.has_method("get_fire_status") else {}
		fire_active = bool(vv.get("active", false)) and not bool(vv.get("extinguished", false))
		if _fire_ref.has_method("get_fire_center"):
			fire_center = _fire_ref.call("get_fire_center") as Vector3
		var upper_c := float(vv.get("temp_upper_c", fs.get("room_avg_temp_c", 22.0)))
		var np_m := float(vv.get("neutral_plane_m", vv.get("neutral_plane_y", 2.65)))
		var floor_flux := float(vv.get("floor_flux_kw_m2", vv.get("floor_flux_kwm2", 0.0)))
		_telemetry["peak_upper_temp_c"] = maxf(float(_telemetry["peak_upper_temp_c"]), upper_c)
		_telemetry["peak_floor_flux_kwm2"] = maxf(float(_telemetry["peak_floor_flux_kwm2"]), maxf(0.0, floor_flux))
		if fire_active and np_m > 0.0:
			_telemetry["min_neutral_plane_m"] = minf(float(_telemetry["min_neutral_plane_m"]), np_m)
			_telemetry["last_neutral_plane_m"] = np_m
		if bool(vv.get("backdraft_primed", false)) or bool(fs.get("backdraft_primed", false)):
			_telemetry["backdraft_primed_seen"] = true
		if bool(vv.get("vent_limited", false)) or bool(fs.get("vent_limited", false)):
			_telemetry["vent_limited_seen"] = true
		if int(fs.get("attic_cells", 0)) > 0 or float(vv.get("eave_velocity_mps", 0.0)) >= 1.2:
			_telemetry["attic_push_seen"] = true
		var flash_now := bool(vv.get("flashover", false)) or bool(vv.get("flashover_active", false))
		if flash_now:
			_telemetry["flashover_seen"] = true
			if fire_active and is_instance_valid(_player_ref) and fire_center != Vector3.ZERO:
				var d_fire := _player_ref.global_position.distance_to(fire_center)
				if d_fire < 6.5 and not bool(fs.get("water_on", false)):
					_telemetry["flashover_exposure_sec"] = float(_telemetry["flashover_exposure_sec"]) + dt
		var stage := str(vv.get("ignition_stage", vv.get("backdraft_stage", ""))).to_upper()
		if ("BACKDRAFT" in stage and "BLAST" in stage) or stage == "DEFLAGRATION":
			_telemetry["backdraft_blast_triggered"] = true
			_telemetry["door_controlled_before_push"] = false
		if bool(fs.get("water_on", false)) or _actions.has("water_on_fire"):
			if float(_telemetry["water_first_at_sec"]) < 0.0:
				_telemetry["water_first_at_sec"] = _clock
			_telemetry["min_upper_temp_after_water_c"] = minf(float(_telemetry["min_upper_temp_after_water_c"]), upper_c)
			if float(_telemetry["peak_upper_temp_c"]) >= 180.0 and upper_c <= float(_telemetry["peak_upper_temp_c"]) - 75.0:
				_telemetry["upper_layer_cooled"] = true
			if float(_telemetry["min_neutral_plane_m"]) <= 1.45 and np_m >= float(_telemetry["min_neutral_plane_m"]) + 0.30:
				_telemetry["neutral_plane_lifted"] = true
		if bool(fs.get("hydrant_connected", false)) and not bool(_telemetry["tank_ran_dry"]):
			_telemetry["hydrant_before_dry"] = true

	if is_instance_valid(_smoke_hud_ref):
		var smk: Dictionary = _smoke_hud_ref.call("get_dodson_sizeup_summary")
		_telemetry["sizeup_hud_viewed_sec"] = maxf(float(_telemetry["sizeup_hud_viewed_sec"]), float(smk.get("sizeup_viewed_sec", 0.0)))
		_telemetry["smoke_red_flags_observed"] = maxi(int(_telemetry["smoke_red_flags_observed"]), int(smk.get("red_flags_observed", 0)))
		var obs: Array = smk.get("regimes_observed", [])
		var seen: Array = _telemetry["sizeup_regimes_seen"]
		for rg: Variant in obs:
			var rgs := str(rg)
			if not seen.has(rgs):
				seen.append(rgs)
			if "ATTIC" in rgs:
				_telemetry["attic_push_seen"] = true

	# 2. Water Supply & Hydraulics telemetry
	if is_instance_valid(_pump_ref):
		var tank_v: Variant = _pump_ref.get("tank_gal")
		var psi_v: Variant = _pump_ref.get("master_discharge_psi")
		var hyd_open_v: Variant = _pump_ref.get("intake_hydrant_open")
		var hyd_flow_v: Variant = _pump_ref.get("hydrant_supply_flowing")
		var tank_gal := float(tank_v) if tank_v != null else 500.0
		var psi := float(psi_v) if psi_v != null else 0.0
		var hyd_on := (bool(hyd_open_v) and bool(hyd_flow_v)) or _actions.has("hydrant_supply")
		if not hyd_on:
			_telemetry["min_tank_gal_before_hydrant"] = minf(float(_telemetry["min_tank_gal_before_hydrant"]), tank_gal)
			if tank_gal <= 2.0:
				_telemetry["tank_ran_dry"] = true
		elif not bool(_telemetry["tank_ran_dry"]):
			_telemetry["hydrant_before_dry"] = true

		var target_pdp := PDP_DEFAULT_TARGET_PSI
		if is_instance_valid(_hydraulics_ref):
			var last_pdp: Variant = _hydraulics_ref.get("last_pdp_by_line")
			if last_pdp is Dictionary and not (last_pdp as Dictionary).is_empty():
				var best_pdp := 0.0
				for v: Variant in (last_pdp as Dictionary).values():
					best_pdp = maxf(best_pdp, float(v))
				if best_pdp > 40.0:
					target_pdp = best_pdp
		_telemetry["target_pdp_psi"] = target_pdp
		if psi >= 25.0:
			var n := int(_telemetry["pdp_samples"]) + 1
			_telemetry["pdp_samples"] = n
			_telemetry["avg_pdp_psi"] = (float(_telemetry["avg_pdp_psi"]) * float(n - 1) + psi) / float(n)
			if psi > PDP_OVERPRESSURE_PSI:
				_telemetry["pdp_overpressure_samples"] = int(_telemetry["pdp_overpressure_samples"]) + 1
			elif psi < PDP_UNDERPRESSURE_PSI:
				_telemetry["pdp_underpressure_samples"] = int(_telemetry["pdp_underpressure_samples"]) + 1
			elif absf(psi - target_pdp) <= PDP_TOLERANCE_PSI:
				_telemetry["pdp_good_samples"] = int(_telemetry["pdp_good_samples"]) + 1

	# 3. Structural Safety & 1.5x Collapse Zone compliance
	if is_instance_valid(_orders_ref):
		record_ics_snapshot(_orders_ref.call("get_ics_summary"))

	if is_instance_valid(_roof_ref):
		var rs: Dictionary = _roof_ref.call("get_sounding_status")
		var integ := float(rs.get("last_integrity", 1.0))
		var verd := str(rs.get("last_verdict", "")).to_lower()
		if verd != "":
			_telemetry["roof_sounded_count"] = maxi(int(_telemetry["roof_sounded_count"]), 1)
		_telemetry["roof_min_integrity"] = minf(float(_telemetry["roof_min_integrity"]), integ)
		if integ <= ROOF_CRITICAL_INTEGRITY or verd == "critical":
			_telemetry["roof_critical_seen"] = true

	var collapse_hazard := bool(_telemetry["roof_critical_seen"]) or str(_ics_snapshot.get("strategy", "")) == "DEFENSIVE"
	if collapse_hazard and fire_active and is_instance_valid(_player_ref) and fire_center != Vector3.ZERO:
		_telemetry["collapse_zone_sec"] = float(_telemetry["collapse_zone_sec"]) + dt
		var cz_m := float(_telemetry["collapse_zone_m"])
		var d_xz := Vector2(_player_ref.global_position.x - fire_center.x, _player_ref.global_position.z - fire_center.z).length()
		if d_xz < cz_m:
			_telemetry["collapse_zone_breach_sec"] = float(_telemetry["collapse_zone_breach_sec"]) + dt

	# 4. SCBA / PASS / Victim Search & PAR accountability
	if is_instance_valid(_turnout_ref):
		var scba: Dictionary = _turnout_ref.call("get_scba_pass_telemetry")
		var air_psi := float(scba.get("air_psi", 4500.0))
		_telemetry["min_air_psi"] = minf(float(_telemetry["min_air_psi"]), air_psi)
		if bool(scba.get("vibralert_active", false)) or air_psi <= 1500.0:
			_telemetry["vibralert_triggered"] = true
		if air_psi <= 50.0:
			_telemetry["air_depleted_zero"] = true
			_telemetry["vibralert_responded"] = false
		var pass_s := str(scba.get("pass_state_name", "ARMED")).to_upper()
		if "FULL" in pass_s:
			_telemetry["pass_full_alarm_sec"] = float(_telemetry["pass_full_alarm_sec"]) + dt

	if is_instance_valid(_victim_ref):
		var vstat: Dictionary = _victim_ref.call("get_rescue_status")
		_telemetry["victims_total"] = maxi(int(_telemetry["victims_total"]), int(vstat.get("total", 0)))
		_telemetry["victims_rescued_total"] = maxi(int(_telemetry["victims_rescued_total"]), int(vstat.get("rescued", 0)))
		if vstat.has("rescued_alive"):
			_telemetry["victims_rescued_alive"] = maxi(int(_telemetry["victims_rescued_alive"]), int(vstat.get("rescued_alive", 0)))

	if is_instance_valid(_mayday_ref):
		var ms: Dictionary = _mayday_ref.call("get_mayday_state")
		if bool(ms.get("mayday_active", false)):
			_telemetry["mayday_triggered"] = true
			var src_s := str(ms.get("trigger_source", ""))
			if not src_s.is_empty():
				_telemetry["mayday_trigger_source"] = src_s
		if bool(ms.get("rescue_cleared", false)):
			_telemetry["mayday_cleared"] = true


## What the ledger does to this call's grade and XP. "monitored" is false when no safety system ever reported.
func _safety_result() -> Dictionary:
	var items: Array = _safety.get("incident_violations", [])
	var shift := str(_safety.get("safety_status", "CLEAR"))
	var status := shift if STANDDOWN_STATUSES.has(shift) else str(_safety.get("incident_status", shift))
	var xp := 0
	if STANDDOWN_STATUSES.has(status):
		xp = 0
	elif status == "WRITTEN_REPRIMAND":
		xp = REPRIMAND_XP
	elif not items.is_empty():
		xp = CITATION_XP * items.size()
	elif not _safety.is_empty():
		xp = SAFE_XP
	return {
		"monitored": not _safety.is_empty(), "status": status, "violations": items, "xp": xp,
		"liability_usd": int(_safety.get("incident_liability_usd", 0)), "stand_down": STANDDOWN_STATUSES.has(status),
	}


## Drops the running incident without scoring or logging it. main.gd calls this when the scene is reset.
func clear_incident() -> void:
	_active = false


## "fire" | "gas" | "ems" | "mvc". Reads only type fields, never the name: a fire at a gas station
## is a fire. Station 9's built-in targets carry just a category and all ignite, so they stay "fire".
static func classify_call(call: Dictionary) -> String:
	var explicit := ""
	for key in ["call_type", "incident_type", "type", "nature"]:
		explicit += " " + str(call.get(key, ""))
	explicit = explicit.to_lower().replace("_", " ").replace("-", " ").replace("/", " ")
	var found := _type_from_words(explicit.split(" ", false))
	if found != "":
		return found
	var category := str(call.get("category", "")).to_lower().replace("/", " ").replace("_", " ")
	if "fuel" in category:
		return "fire"
	found = _type_from_words(category.split(" ", false))
	return found if found != "" else "fire"


static func _type_from_words(words: PackedStringArray) -> String:
	for w in words:
		if w in ["fire", "smoke"]:
			return "fire"
	for w in words:
		if w in ["gas", "hazmat"]:
			return "gas"
		if w in ["mvc", "mva", "crash", "extrication", "collision"]:
			return "mvc"
		if w in ["ems", "medical", "cardiac", "patient", "overdose", "aid", "trauma"]:
			return "ems"
	return ""


## Advances the incident stopwatch. _process calls this; only tests need to call it directly.
func tick_clock(delta: float) -> void:
	if _active:
		_clock += delta


## Engine 9 has left Bay 1. Ends turnout time.
func mark_rollout() -> void:
	if _active and _rollout_at < 0.0:
		_rollout_at = _clock


## Engine 9 has arrived. Ends travel time. Without a rollout, travel counts from dispatch and turnout scores 0.
func mark_on_scene() -> void:
	if _active and _on_scene_at < 0.0:
		_on_scene_at = _clock


## Returns true the first time an action is completed. Repeats with a new `detail` (a second patient,
## say) are kept for the log but score nothing extra. SCBA discipline comes from tick_health, not here.
func record_action(action_key: String, detail := "") -> bool:
	if not _active or action_key == SCBA_KEY:
		return false
	if not ACTION_LABELS.has(action_key):
		push_warning("IncidentCommandDebrief: unknown action '%s'" % action_key)
		return false
	if _actions.has(action_key):
		var seen: Array = _actions[action_key]["details"]
		if detail != "" and not seen.has(detail):
			seen.append(detail)
			if action_key == VICTIM_KEY:
				_credit_victim()
		return false
	_actions[action_key] = {"at_sec": _clock, "details": [detail] if detail != "" else []}
	if action_key == "water_on_fire" and float(_telemetry["water_first_at_sec"]) < 0.0:
		_telemetry["water_first_at_sec"] = _clock
	if action_key == "roof_vented" and float(_telemetry["roof_vented_at_sec"]) < 0.0:
		_telemetry["roof_vented_at_sec"] = _clock
		if float(_telemetry["water_first_at_sec"]) < 0.0 and not bool(_telemetry["backdraft_primed_seen"]):
			_telemetry["vent_before_water"] = true
	if action_key == "hydrant_supply" and not bool(_telemetry["tank_ran_dry"]):
		_telemetry["hydrant_before_dry"] = true
	if action_key == VICTIM_KEY:
		_credit_victim()
	action_recorded.emit(action_key, str(ACTION_LABELS[action_key]))
	return true


## One victim handed to EMS. Every call counts one more victim, so call it once per rescue, not every frame.
## Works without an active incident too: the rescue and its XP then go straight to the career.
func record_victim_rescued(victim_name := "") -> void:
	if not _active:
		_credit_victim()
		return
	var base := victim_name if victim_name != "" else "Victim %d" % (_victims_this_call + 1)
	var detail := base
	var seen: Array = _actions[VICTIM_KEY]["details"] if _actions.has(VICTIM_KEY) else []
	var n := 2
	while seen.has(detail):
		detail = "%s #%d" % [base, n]
		n += 1
	record_action(VICTIM_KEY, detail)


func has_action(action_key: String) -> bool:
	return _actions.has(action_key)


## Count and XP are saved at once, so the rescue survives even if this incident is reset before it is scored.
func _credit_victim() -> void:
	var xp := int(BONUS_XP[VICTIM_KEY])
	_victims_this_call += 1
	_rescue_xp_paid += xp
	_career["victims_rescued"] += 1
	_career["xp"] += xp
	_shift_xp += xp
	_award_medal(MEDAL_LIFESAVER)
	save_career()
	career_updated.emit(get_career_summary())


func tick_health(delta: float, in_smoke: bool, on_air: bool) -> void:
	if not _active or not in_smoke:
		return
	_smoke_sec += delta
	if on_air:
		_smoke_on_air_sec += delta


func is_incident_active() -> bool:
	return _active


func get_elapsed_sec() -> float:
	return _clock


## Share of smoke exposure spent on air. 100 when there was no exposure.
func get_scba_pct() -> float:
	return 100.0 if _smoke_sec <= 0.0 else clampf(100.0 * _smoke_on_air_sec / _smoke_sec, 0.0, 100.0)


# =============================================================================
# BATTALION CHIEF NFPA 1410 TRAINING-ACADEMY EVALUATION (6 PILLARS)
# =============================================================================

func get_academy_assessment() -> Dictionary:
	return _compute_academy_grading(get_scba_pct())


func _compute_academy_grading(scba_pct: float) -> Dictionary:
	var coaching: Array[String] = []
	var is_fire := (_type == "fire" or _type == "")
	var turnout_bench := TURNOUT_EMS_SEC if _type == "ems" else TURNOUT_FIRE_SEC
	var turnout_s := _rollout_at
	var travel_s := (_on_scene_at - maxf(_rollout_at, 0.0)) if _on_scene_at >= 0.0 else -1.0
	var water_at := float(_telemetry["water_first_at_sec"])
	var water_delay := (water_at - maxf(_on_scene_at, 0.0)) if water_at >= 0.0 else -1.0

	# --- Pillar 1: Turnout & Response Time (NFPA 1710 / 1410) ---
	var p1_score := 90.0
	var p1_parts: Array[String] = []
	if turnout_s >= 0.0:
		var t_cred := _time_credit(turnout_s, turnout_bench)
		if turnout_s < GOLD_TURNOUT_SEC:
			p1_score = 100.0
			p1_parts.append("Turnout %s (GOLD <60s)" % _mmss(turnout_s))
		elif turnout_s <= turnout_bench:
			p1_score = 88.0 + 10.0 * (1.0 - (turnout_s - GOLD_TURNOUT_SEC) / maxf(turnout_bench - GOLD_TURNOUT_SEC, 1.0))
			p1_parts.append("Turnout %s (PASS <=%s)" % [_mmss(turnout_s), _mmss(turnout_bench)])
		else:
			p1_score = clampf(40.0 + 48.0 * t_cred, 25.0, 82.0)
			p1_parts.append("Turnout %s (OVER %s)" % [_mmss(turnout_s), _mmss(turnout_bench)])
			coaching.append("NFPA 1710 Turnout: Engine 9 rolled out in %s (benchmark %s). Hit the brass pole and don turnouts at the rig immediately on the Station 9 pre-alert chime." % [_mmss(turnout_s), _mmss(turnout_bench)])
	else:
		p1_score = 78.0 if not _active else 88.0
		p1_parts.append("Turnout pending")
	if travel_s >= 0.0:
		var tr_cred := _time_credit(travel_s, TRAVEL_SEC)
		if travel_s <= TRAVEL_SEC:
			p1_parts.append("Travel %s (PASS <=4:00)" % _mmss(travel_s))
		else:
			p1_score = minf(p1_score, clampf(50.0 + 38.0 * tr_cred, 30.0, 82.0))
			p1_parts.append("Travel %s (OVER 4:00)" % _mmss(travel_s))
			coaching.append("Response Routing: Travel took %s (NFPA 1710 limit 4:00). Stay on FMA 09 arterials with Opticom signal preemption active." % _mmss(travel_s))
	else:
		p1_parts.append("En route / staging")
	var p1_detail := " · ".join(PackedStringArray(p1_parts))

	# --- Pillar 2: 360° Size-Up & Reading Smoke Accuracy (Dave Dodson VVDC) ---
	var p2_score := 92.0
	var p2_detail := "360° size-up and VVDC smoke read aligned with fire behavior."
	if is_fire:
		var seen_regimes: Array = _telemetry["sizeup_regimes_seen"]
		var viewed_s := float(_telemetry["sizeup_hud_viewed_sec"])
		if bool(_telemetry["backdraft_blast_triggered"]):
			p2_score -= 44.0
			p2_detail = "Backdraft blast triggered — pulsing tan/yellow closed-door smoke not cooled/vented before entry!"
			coaching.append("Reading Smoke (Backdraft): Pulsing tan/yellow smoke at a closed door signals oxygen-starved pyrolysis fuel — cool and vertically vent BEFORE forcing entry.")
		elif bool(_telemetry["backdraft_primed_seen"]) and not bool(_telemetry["upper_layer_cooled"]) and not _actions.has("water_on_fire"):
			p2_score -= 22.0
			p2_detail = "Backdraft-primed smoke observed without transitional cooling or vertical vent."
			coaching.append("360° Size-Up: Recognize pressurized pulsing smoke at the lintel; announce conditions on TAC-2 and reset the upper gas layer before committing interior.")
		elif bool(_telemetry["attic_push_seen"]) and not _actions.has("ceiling_pulled") and not _actions.has("roof_vented"):
			p2_score -= 16.0
			p2_detail = "Brown wood/attic eave smoke observed, but ceiling/attic void was not opened."
			coaching.append("Reading Smoke (Attic Push): Pressurized brown smoke from eaves indicates structural wood involvement — pull ceiling with an NY hook and check attic trusses.")
		else:
			if viewed_s >= 1.5 or not seen_regimes.is_empty():
				p2_score = minf(100.0, p2_score + 6.0)
				p2_detail = "360° VVDC read logged (%d regime%s observed); tactical attack matched smoke conditions." % [
					maxi(1, seen_regimes.size()), "" if maxi(1, seen_regimes.size()) == 1 else "s"]
			else:
				p2_detail = "Exterior smoke conditions managed; toggle [F4] during 360° walk-around for full VVDC telemetry."
	else:
		p2_score = 96.0
		p2_detail = "360° scene size-up & hazard isolation completed (%s)." % TYPE_TITLES.get(_type, "INCIDENT")

	# --- Pillar 3: Water-on-Fire Time & Hydrant Supply (NFPA 1410) ---
	var p3_score := 90.0
	var p3_parts: Array[String] = []
	if is_fire or _actions.has("hydrant_supply"):
		var hyd_done := _actions.has("hydrant_supply") or bool(_telemetry["hydrant_before_dry"])
		var dry := bool(_telemetry["tank_ran_dry"])
		var min_tank := float(_telemetry["min_tank_gal_before_hydrant"])
		var pdp_n := int(_telemetry["pdp_samples"])
		var pdp_avg := float(_telemetry["avg_pdp_psi"])
		var pdp_tgt := float(_telemetry["target_pdp_psi"])
		if is_fire:
			if not _actions.has("water_on_fire") and water_at < 0.0:
				p3_score -= 30.0
				p3_parts.append("No water on seat of fire")
				coaching.append("NFPA 1410 Water-on-Fire: Deploy the 1.75-inch preconnect and establish flow onto the seat within 2:00 of arrival.")
			elif water_delay >= 0.0 and water_delay <= NFPA1410_WATER_EXEMPLARY_SEC:
				p3_score = minf(100.0, p3_score + 8.0)
				p3_parts.append("Water-on-fire %s (EXEMPLARY <=1:30)" % _mmss(water_delay))
			elif water_delay >= 0.0 and water_delay <= NFPA1410_WATER_PASS_SEC:
				p3_score = minf(100.0, p3_score + 4.0)
				p3_parts.append("Water-on-fire %s (PASS <=2:00)" % _mmss(water_delay))
			elif water_delay > NFPA1410_WATER_PASS_SEC:
				p3_score -= 14.0
				p3_parts.append("Water-on-fire %s (target <=2:00)" % _mmss(water_delay))
				coaching.append("NFPA 1410 Attack Tempo: Initial attack water took %s on scene; charge the crosslay early or hit a transitional reset from Alpha." % _mmss(water_delay))
			elif water_at >= 0.0:
				p3_parts.append("Water applied at %s" % _mmss(water_at))
		if dry:
			p3_score -= 38.0
			p3_parts.append("500-gal tank ran DRY before hydrant!")
			coaching.append("NFPA 1410 Hydrant Supply: Lay 5-inch LDH to the hydrant immediately on arrival — never exhaust Engine 9's 500-gal booster tank during interior attack.")
		elif not hyd_done and is_fire:
			p3_score -= 20.0
			p3_parts.append("No hydrant supply (min tank %.0f gal)" % min_tank)
			coaching.append("Continuous Water Supply: Establish positive pressurized hydrant supply before committing deep interior handlines.")
		else:
			p3_score = minf(100.0, p3_score + 4.0)
			p3_parts.append("Hydrant secured (%.0f gal reserve)" % min_tank)
		if pdp_n > 0:
			var bad_over := int(_telemetry["pdp_overpressure_samples"])
			var bad_under := int(_telemetry["pdp_underpressure_samples"])
			if bad_over > pdp_n / 3:
				p3_score -= 12.0
				p3_parts.append("PDP %.0f PSI high" % pdp_avg)
				coaching.append("Pump Hydraulics: Avg PDP (%.0f PSI) exceeded target (%.0f PSI); set the FRC PumpBoss cleanly to prevent nozzle whip." % [pdp_avg, pdp_tgt])
			elif bad_under > pdp_n / 3:
				p3_score -= 12.0
				p3_parts.append("PDP %.0f PSI low" % pdp_avg)
				coaching.append("Pump Hydraulics: Avg PDP (%.0f PSI) ran under target (%.0f PSI); verify intake supply and set governor to 125–150 PSI." % [pdp_avg, pdp_tgt])
			else:
				p3_parts.append("PDP %.0f PSI steady" % pdp_avg)
	else:
		p3_score = 95.0
		p3_parts.append("Apparatus staging & protection standby appropriate for %s" % TYPE_TITLES.get(_type, "CALL"))
	var p3_detail := " · ".join(PackedStringArray(p3_parts))

	# --- Pillar 4: Neutral-Plane & Thermal Discipline ---
	var p4_score := 94.0
	var p4_parts: Array[String] = []
	var peak_t := float(_telemetry["peak_upper_temp_c"])
	var min_np := float(_telemetry["min_neutral_plane_m"])
	var last_np := float(_telemetry["last_neutral_plane_m"])
	var peak_flux := float(_telemetry["peak_floor_flux_kwm2"])
	var flash_exp := float(_telemetry["flashover_exposure_sec"])
	if is_fire:
		p4_parts.append("Peak %d°C" % roundi(peak_t))
		p4_parts.append("Min NP %.2f m" % min_np)
		if flash_exp >= 4.0:
			p4_score -= clampf(flash_exp * 4.5, 16.0, 42.0)
			p4_parts.append("Uncooled flashover exposure %.0fs!" % flash_exp)
			coaching.append("Thermal Discipline: Never push past a banking neutral plane (<1.0 m) into flashover (>20 kW/m² floor flux) without overhead gas cooling pulses.")
		elif bool(_telemetry["flashover_seen"]) and not bool(_telemetry["upper_layer_cooled"]):
			p4_score -= 18.0
			p4_parts.append("Flashover reached without overhead reset")
			coaching.append("Overhead Gas Cooling: Sweep the ceiling gas layer with short steep-angle fog/straight pulses when floor flux approaches 20 kW/m².")
		if min_np < NFPA1410_NEUTRAL_PLANE_WARN_M:
			if bool(_telemetry["neutral_plane_lifted"]) or bool(_telemetry["upper_layer_cooled"]):
				p4_score = minf(100.0, p4_score + 4.0)
				p4_parts.append("Layer lifted to %.2f m" % last_np)
			else:
				p4_score -= 10.0
				p4_parts.append("Low banked layer")
				coaching.append("Neutral-Plane Management: Stay low under a <1.0 m neutral plane and coordinate overhead cooling + exhaust vent to lift visibility.")
		elif bool(_telemetry["upper_layer_cooled"]):
			p4_score = minf(100.0, p4_score + 6.0)
			p4_parts.append("Upper layer cooled cleanly")
		if peak_flux >= NFPA1410_FLASHOVER_FLUX_KW_M2:
			p4_parts.append("Flux %.0f kW/m²" % peak_flux)
	else:
		p4_score = 96.0
		p4_parts.append("Ambient thermal environment — zero compartment heat hazard")
	var p4_detail := " · ".join(PackedStringArray(p4_parts))

	# --- Pillar 5: Structural Collapse & Vent Coordination ---
	var p5_score := 95.0
	var p5_parts: Array[String] = []
	var cz_sec := float(_telemetry["collapse_zone_sec"])
	var cz_breach := float(_telemetry["collapse_zone_breach_sec"])
	var cz_m := float(_telemetry["collapse_zone_m"])
	var min_integ := float(_telemetry["roof_min_integrity"])
	if bool(_telemetry["roof_collapse_fall"]):
		p5_score -= 48.0
		p5_parts.append("Roof/floor fall-through (deck %.0f%%)" % (min_integ * 100.0))
		coaching.append("Roof Sounding & Safety: Sound every stride with a 6-ft hook/halligan; back off immediately when deck turns SPONGY (<65%) or CRITICAL (<28%).")
	elif cz_sec > 1.0:
		var comply_pct := clampf(100.0 * (1.0 - cz_breach / cz_sec), 0.0, 100.0)
		if comply_pct < 75.0:
			p5_score -= (100.0 - comply_pct) * 0.45
			p5_parts.append("1.5x Collapse Zone (%.0f m) %.0f%% compliant" % [cz_m, comply_pct])
			coaching.append("Collapse Zone (1.5x H): Once roof integrity is critical or DEFENSIVE strategy is declared, hold all crews outside the %.0f m collapse zone." % cz_m)
		else:
			p5_score = minf(100.0, 92.0 + (comply_pct - 75.0) * 0.32)
			p5_parts.append("1.5x Collapse Zone (%.0f m) respected (%.0f%%)" % [cz_m, comply_pct])
	elif bool(_telemetry["roof_critical_seen"]):
		if bool(_telemetry["evacuation_ordered"]):
			p5_score = 98.0
			p5_parts.append("Critical roof reserve — defensive evac ordered")
		else:
			p5_score -= 18.0
			p5_parts.append("Critical deck (%.0f%%) without evac order" % (min_integ * 100.0))
			coaching.append("Command Transition: When roof integrity drops critical, trigger a 3-blast evacuation and transition DEFENSIVE immediately.")
	elif int(_telemetry["roof_sounded_count"]) > 0:
		p5_score = 100.0
		p5_parts.append("Roof sounded properly (%.0f%% min)" % (min_integ * 100.0))
	else:
		p5_parts.append("Collapse standoff clean")

	if bool(_telemetry["vent_before_water"]) and not bool(_telemetry["backdraft_primed_seen"]):
		p5_score -= 12.0
		p5_parts.append("Uncoordinated vent before water")
		coaching.append("UL FSRI Vent Coordination: Coordinate vertical roof ventilation with a charged attack line on TAC-2 so new intake air does not accelerate flashover.")
	elif _actions.has("roof_vented") or _actions.has("ppv_deployed") or _actions.has("ceiling_pulled"):
		p5_score = minf(100.0, p5_score + 4.0)
		p5_parts.append("Vent/overhaul coordinated")
	var p5_detail := " · ".join(PackedStringArray(p5_parts))

	# --- Pillar 6: Victim Rescue & Crew PAR Accountability ---
	var p6_score := 100.0
	var p6_parts: Array[String] = []
	if _smoke_sec > 0.0:
		if scba_pct < SCBA_PASS_PCT:
			p6_score -= (SCBA_PASS_PCT - scba_pct) * 0.65
			p6_parts.append("On air %.0f%% in smoke" % scba_pct)
			coaching.append("SCBA Air Discipline: Don Scott X3 Pro facepiece [O] BEFORE entering smoke — zero unprotected IDLH exposure.")
		else:
			p6_parts.append("On air %.0f%% in smoke" % scba_pct)
	else:
		p6_parts.append("Zero unprotected smoke exposure")

	if bool(_telemetry["air_depleted_zero"]):
		p6_score -= 30.0
		p6_parts.append("SCBA depleted (0 PSI)")
		coaching.append("Rule of Air: Exit IDLH immediately at the 33% / 1500 PSI Vibralert — never run a cylinder to 0 PSI.")
	elif bool(_telemetry["vibralert_triggered"]):
		p6_parts.append("Min air %.0f PSI" % float(_telemetry["min_air_psi"]))

	if bool(_telemetry["mayday_triggered"]):
		if bool(_telemetry["mayday_cleared"]):
			p6_parts.append("LUNAR Mayday cleared (PAR OK)")
		else:
			p6_score -= 10.0
			p6_parts.append("Mayday active (%s)" % str(_telemetry["mayday_trigger_source"]))
			coaching.append("NFPA 1407 Mayday Protocol: Transmit complete LUNAR on TAC-2, hold traffic for RIT, and confirm PAR clearance once extricated.")
	elif float(_telemetry["pass_full_alarm_sec"]) > 4.0:
		p6_score -= 12.0
		p6_parts.append("PASS alarm %.0fs" % float(_telemetry["pass_full_alarm_sec"]))
		coaching.append("PASS Accountability: Keep moving inside IDLH or transmit a LUNAR Mayday [M] immediately if trapped.")

	var v_tot := int(_telemetry["victims_total"])
	var v_res := maxi(_victims_this_call, int(_telemetry["victims_rescued_total"]))
	if v_tot > 0:
		if v_res >= v_tot:
			p6_parts.append("Search ALL CLEAR (%d/%d)" % [v_res, v_tot])
		else:
			p6_score -= 22.0
			p6_parts.append("Search incomplete (%d/%d)" % [v_res, v_tot])
			coaching.append("Primary Search / VES: Sweep all rooms with FLIR K65 [T] and extract every trapped victim to AMR Medic 309.")

	var par_n := int(_telemetry["par_completed_count"])
	if par_n > 0:
		p6_parts.append("PAR %dx confirmed" % par_n)
	elif is_fire and _clock >= 180.0:
		p6_score -= 6.0
		coaching.append("Blue Card PAR: Conduct a company Personnel Accountability Report ([`] -> [P]) on working fires after benchmarks or evacuation.")

	var p6_detail := " · ".join(PackedStringArray(p6_parts))

	p1_score = clampf(snappedf(p1_score, 0.1), 0.0, 100.0)
	p2_score = clampf(snappedf(p2_score, 0.1), 0.0, 100.0)
	p3_score = clampf(snappedf(p3_score, 0.1), 0.0, 100.0)
	p4_score = clampf(snappedf(p4_score, 0.1), 0.0, 100.0)
	p5_score = clampf(snappedf(p5_score, 0.1), 0.0, 100.0)
	p6_score = clampf(snappedf(p6_score, 0.1), 0.0, 100.0)
	var overall := snappedf((p1_score + p2_score + p3_score + p4_score + p5_score + p6_score) / 6.0, 0.1)

	if coaching.is_empty():
		coaching.append("Battalion Chief Commendation: Textbook PF&R NFPA 1410 / Blue Card execution — turnout speed, 360° Reading Smoke accuracy, water-on-fire & hydrant supply, neutral-plane discipline, vent/collapse coordination, and crew PAR all met training-academy standard.")

	return {
		"overall_score": overall,
		"overall_rating": _rating_for_pillar(overall),
		"nfpa_1410_standard_met": overall >= 80.0,
		"metrics_strip": {
			"turnout": _mmss(turnout_s) if turnout_s >= 0.0 else "--:--",
			"water_on_fire": _mmss(water_delay) if water_delay >= 0.0 else ("--" if not is_fire else "NONE"),
			"min_neutral_plane": "%.2f m" % min_np if is_fire else "N/A",
			"peak_upper_temp": "%d°C" % roundi(peak_t) if is_fire else "AMB",
			"victims_par": "%d/%d · PAR %dx" % [v_res, v_tot, par_n],
		},
		"pillars": [
			{"id": "turnout_response", "title": "1. Turnout & Response Time", "score": p1_score, "rating": _rating_for_pillar(p1_score), "detail": p1_detail},
			{"id": "sizeup_reading_smoke", "title": "2. 360° Size-Up & Reading Smoke", "score": p2_score, "rating": _rating_for_pillar(p2_score), "detail": p2_detail},
			{"id": "water_hydrant_supply", "title": "3. Water-on-Fire & Hydrant Supply", "score": p3_score, "rating": _rating_for_pillar(p3_score), "detail": p3_detail},
			{"id": "neutral_plane_thermal", "title": "4. Neutral-Plane & Thermal Discipline", "score": p4_score, "rating": _rating_for_pillar(p4_score), "detail": p4_detail},
			{"id": "collapse_vent_coordination", "title": "5. Collapse & Vent Coordination", "score": p5_score, "rating": _rating_for_pillar(p5_score), "detail": p5_detail},
			{"id": "rescue_par_accountability", "title": "6. Victim Rescue & Crew PAR", "score": p6_score, "rating": _rating_for_pillar(p6_score), "detail": p6_detail},
		],
		"coaching_takeaways": coaching,
		"ics_strategy": str(_ics_snapshot.get("strategy", "OFFENSIVE")),
		"ics_benchmarks": (_ics_snapshot.get("benchmarks", {}) as Dictionary).duplicate(true),
	}


static func _rating_for_pillar(score: float) -> String:
	if score >= 92.0: return "EXEMPLARY"
	if score >= 80.0: return "PROFICIENT"
	if score >= 65.0: return "NEEDS COACHING"
	return "CRITICAL"


static func _color_for_pillar(score: float) -> Color:
	if score >= 92.0: return COL_EMERALD
	if score >= 80.0: return COL_BLUE
	if score >= 65.0: return COL_AMBER
	return COL_CRIMSON


# =============================================================================
# SCORING & CAREER
# =============================================================================

static func grade_for_score(score: float) -> String:
	if score >= 95.0: return "S"
	if score >= 85.0: return "A"
	if score >= 70.0: return "B"
	return "C"


## Full credit at or under the benchmark, falling to none at twice the benchmark. Unrecorded = none.
static func _time_credit(sec: float, benchmark: float) -> float:
	return 0.0 if sec < 0.0 else clampf(2.0 - sec / benchmark, 0.0, 1.0)


func complete_incident(outcome := "MITIGATED") -> Dictionary:
	if not _active:
		return {}
	_sample_live_telemetry(0.0)
	_active = false
	var outcome_s := outcome.strip_edges().to_upper()
	var success := not FAILED_OUTCOMES.has(outcome_s)

	var turnout_bench := TURNOUT_EMS_SEC if _type == "ems" else TURNOUT_FIRE_SEC
	var turnout := _rollout_at
	var travel := -1.0
	if _on_scene_at >= 0.0:
		travel = _on_scene_at - maxf(_rollout_at, 0.0)

	var total_w := 0.0
	var done_w := 0.0
	var checklist: Array[Dictionary] = []
	for key in _objectives:
		total_w += float(_objectives[key])
		if _actions.has(key):
			done_w += float(_objectives[key])
		checklist.append(_checklist_row(key, true))
	for key in _actions:
		if not _objectives.has(key):
			checklist.append(_checklist_row(key, false))

	var scba_pct := get_scba_pct()
	var score := PTS_TURNOUT * _time_credit(turnout, turnout_bench) \
		+ PTS_TRAVEL * _time_credit(travel, TRAVEL_SEC) \
		+ PTS_TACTICAL * (done_w / total_w if total_w > 0.0 else 1.0) \
		+ PTS_SCBA * scba_pct / 100.0
	score = snappedf(score, 0.1)
	var grade := grade_for_score(score) if success else "C"
	var safety := _safety_result()
	var stood_down: bool = safety["stand_down"]
	if stood_down:
		grade = "F"
	elif safety["status"] == "WRITTEN_REPRIMAND":
		grade = "C"

	var bonus := 0
	for key in BONUS_XP:
		if _actions.has(key):
			bonus += int(BONUS_XP[key]) * (_victims_this_call if key == VICTIM_KEY else 1)
	var xp := _actions.size() * 25 + bonus
	if success:
		xp += 100 + roundi(score * 2.0) + int(GRADE_XP[grade])
	if stood_down:
		xp = _rescue_xp_paid
	elif success or int(safety["xp"]) < 0:
		xp = maxi(_rescue_xp_paid, xp + int(safety["xp"]))

	var rank_before := _rank_index(int(_career["xp"]) - _rescue_xp_paid)
	_career["xp"] += xp - _rescue_xp_paid
	_shift_xp += xp - _rescue_xp_paid
	_shift_calls += 1
	if success:
		_career["calls_completed"] += 1
		_career["grades"][grade] += 1
	else:
		_career["calls_failed"] += 1
	if _actions.has("water_on_fire"):
		_career["fires_knocked_down"] += 1
	var patients := 0
	if _actions.has("patient_assessed"):
		patients = maxi(1, (_actions["patient_assessed"]["details"] as Array).size())
		_career["lives_saved"] += patients
	var from_quarters := bool(_call.get("from_quarters", true))
	var gold := from_quarters and turnout >= 0.0 and turnout < GOLD_TURNOUT_SEC
	if success and not stood_down:
		if gold:
			_award_medal(MEDAL_TURNOUT)
		if _actions.has("overhaul_complete"):
			_award_medal(MEDAL_OVERHAUL)
		if _actions.has("extrication_complete"):
			_award_medal(MEDAL_JAWS)
	if from_quarters and turnout >= 0.0 and (float(_career["fastest_turnout_sec"]) < 0.0 or turnout < float(_career["fastest_turnout_sec"])):
		_career["fastest_turnout_sec"] = turnout

	var academy := _compute_academy_grading(scba_pct)
	var summary := {
		"title": str(_call.get("name", "FMA 09 Incident")),
		"address": _display_address(),
		"incident_type": _type,
		"outcome": outcome_s,
		"success": success,
		"grade": grade,
		"score": score,
		"xp_earned": xp,
		"bonus_xp": bonus,
		"from_quarters": from_quarters,
		"turnout_gold": gold,
		"medals_earned": _new_medals.duplicate(),
		"victims_rescued": _victims_this_call,
		"total_sec": _clock,
		"turnout_sec": turnout,
		"turnout_benchmark_sec": turnout_bench,
		"turnout_pass": turnout >= 0.0 and turnout <= turnout_bench,
		"travel_sec": travel,
		"travel_benchmark_sec": TRAVEL_SEC,
		"travel_pass": travel >= 0.0 and travel <= TRAVEL_SEC,
		"checklist": checklist,
		"actions_completed": _actions.keys(),
		"scba_pct": scba_pct,
		"smoke_exposure_sec": _smoke_sec,
		"scba_pass": scba_pct >= SCBA_PASS_PCT,
		"patients_treated": patients,
		"safety": safety,
		"academy_grading": academy,
		"ics_snapshot": _ics_snapshot.duplicate(true),
		"promoted": _rank_index(int(_career["xp"])) > rank_before,
		"rank": str(RANKS[_rank_index(int(_career["xp"]))]["title"]),
	}
	var log_arr: Array = _career["log"]
	log_arr.append({
		"title": summary["title"], "address": summary["address"], "incident_type": _type,
		"outcome": outcome_s, "grade": grade, "score": score, "xp_earned": xp,
		"turnout_s": turnout, "unix_time": int(Time.get_unix_time_from_system()),
	})
	if log_arr.size() > LOG_LIMIT:
		log_arr.pop_front()
	_last_summary = summary.duplicate(true)
	save_career()

	# CRITICAL NON-DISRUPTION RULE: NEVER auto-popup! AAR opens ONLY when explicitly requested.
	incident_completed.emit(summary)
	career_updated.emit(get_career_summary())
	return summary


## Builds an on-demand AAR summary for live mid-incident review or shift readiness review.
func build_live_aar_summary() -> Dictionary:
	if _active:
		_sample_live_telemetry(0.0)
	var t_kind := _type if _type != "" else "fire"
	var turnout_bench := TURNOUT_EMS_SEC if t_kind == "ems" else TURNOUT_FIRE_SEC
	var turnout := _rollout_at
	var travel := (_on_scene_at - maxf(_rollout_at, 0.0)) if _on_scene_at >= 0.0 else -1.0
	var checklist: Array[Dictionary] = []
	var total_w := 0.0
	var done_w := 0.0
	var objs := _objectives if not _objectives.is_empty() else (OBJECTIVES[t_kind] as Dictionary)
	for key in objs:
		total_w += float(objs[key])
		if _actions.has(key):
			done_w += float(objs[key])
		checklist.append(_checklist_row(key, true))
	for key in _actions:
		if not objs.has(key):
			checklist.append(_checklist_row(key, false))
	var scba_pct := get_scba_pct()
	var score := snappedf(
		PTS_TURNOUT * _time_credit(turnout, turnout_bench)
		+ PTS_TRAVEL * _time_credit(travel, TRAVEL_SEC)
		+ PTS_TACTICAL * (done_w / total_w if total_w > 0.0 else 1.0)
		+ PTS_SCBA * scba_pct / 100.0,
		0.1
	)
	var safety := _safety_result()
	var academy := _compute_academy_grading(scba_pct)
	var grade := grade_for_score(score if _active else float(academy["overall_score"]))
	return {
		"title": str(_call.get("name", "Station 9 Battalion Training Review")),
		"address": _display_address() if not _call.is_empty() else "1706 SE Cesar Chavez Blvd — FMA 09",
		"incident_type": t_kind,
		"outcome": "IN PROGRESS — LIVE AAR" if _active else "SHIFT TRAINING READINESS",
		"success": true,
		"grade": grade,
		"score": score if _active else float(academy["overall_score"]),
		"xp_earned": _rescue_xp_paid,
		"bonus_xp": 0,
		"from_quarters": bool(_call.get("from_quarters", true)),
		"turnout_gold": turnout >= 0.0 and turnout < GOLD_TURNOUT_SEC,
		"medals_earned": _new_medals.duplicate(),
		"victims_rescued": _victims_this_call,
		"total_sec": _clock,
		"turnout_sec": turnout,
		"turnout_benchmark_sec": turnout_bench,
		"turnout_pass": turnout >= 0.0 and turnout <= turnout_bench,
		"travel_sec": travel,
		"travel_benchmark_sec": TRAVEL_SEC,
		"travel_pass": travel >= 0.0 and travel <= TRAVEL_SEC,
		"checklist": checklist,
		"actions_completed": _actions.keys(),
		"scba_pct": scba_pct,
		"smoke_exposure_sec": _smoke_sec,
		"scba_pass": scba_pct >= SCBA_PASS_PCT,
		"patients_treated": 0,
		"safety": safety,
		"academy_grading": academy,
		"ics_snapshot": _ics_snapshot.duplicate(true),
		"promoted": false,
		"rank": str(RANKS[_rank_index(int(_career["xp"]))]["title"]),
	}


func get_last_summary() -> Dictionary:
	return _last_summary.duplicate(true)


func _checklist_row(key: String, objective: bool) -> Dictionary:
	var done := _actions.has(key)
	return {
		"key": key, "label": str(ACTION_LABELS[key]), "done": done, "objective": objective,
		"detail": ", ".join(PackedStringArray(_actions[key]["details"])) if done else "",
		"at_sec": float(_actions[key]["at_sec"]) if done else -1.0,
	}


## The dispatch data has no street address for some targets; say where it is rather than invent one.
func _display_address() -> String:
	for key in ["address", "street"]:
		var v := str(_call.get(key, ""))
		if v != "":
			return v
	if _call.has("dist_km"):
		return "FMA 09, %.2f km from Station 9" % float(_call["dist_km"])
	return "FMA 09, Portland"


static func _new_career() -> Dictionary:
	return {
		"xp": 0, "calls_completed": 0, "calls_failed": 0, "fastest_turnout_sec": -1.0,
		"fires_knocked_down": 0, "lives_saved": 0, "victims_rescued": 0, "medals": [],
		"grades": {"S": 0, "A": 0, "B": 0, "C": 0, "F": 0}, "log": [],
	}


static func _rank_index(xp: int) -> int:
	var idx := 0
	for i in range(RANKS.size()):
		if xp >= int(RANKS[i]["xp"]):
			idx = i
	return idx


## Career totals plus rank, next_rank, xp_to_next and rank_progress (0..1 toward the next rank).
## fastest_turnout_sec is -1 until a turnout has been recorded.
func get_shift_summary() -> Dictionary:
	var out := _career.duplicate(true)
	var xp := int(_career["xp"])
	var idx := _rank_index(xp)
	out["rank"] = str(RANKS[idx]["title"])
	out["next_rank"] = ""
	out["xp_to_next"] = 0
	out["rank_progress"] = 1.0
	if idx + 1 < RANKS.size():
		var lo := int(RANKS[idx]["xp"])
		var hi := int(RANKS[idx + 1]["xp"])
		out["next_rank"] = str(RANKS[idx + 1]["title"])
		out["xp_to_next"] = hi - xp
		out["rank_progress"] = float(xp - lo) / float(hi - lo)
	return out


## Erases the whole career, including the saved file's contents.
func reset_shift() -> void:
	_career = _new_career()
	_shift_xp = 0
	_shift_calls = 0
	save_career()
	career_updated.emit(get_career_summary())


## Everything the save file holds, plus next_rank, xp_to_next, rank_progress (0..1), shift_xp and shift_calls.
## best_turnout_s is -1 until a turnout from quarters has been recorded. recent_calls runs oldest to newest.
func get_career_summary() -> Dictionary:
	var out := _save_data()
	var s := get_shift_summary()
	for key in ["next_rank", "xp_to_next", "rank_progress"]:
		out[key] = s[key]
	out["shift_xp"] = _shift_xp
	out["shift_calls"] = _shift_calls
	if not _demo_backup.is_empty():
		out["rank_title"] = "Firefighter I"
	return out


## Shows a made-up mid-career record for screenshots. Memory only: nothing is saved while it is up, and switching it
## off puts the real career back exactly as it was.
func set_demo_career_preview(active: bool) -> void:
	if active == (not _demo_backup.is_empty()):
		return
	if active:
		_demo_backup = {"career": _career, "shift_xp": _shift_xp, "shift_calls": _shift_calls}
		_career = _new_career()
		_career.merge({
			"xp": 680, "calls_completed": 4, "fastest_turnout_sec": 41.0, "fires_knocked_down": 2, "lives_saved": 3,
			"victims_rescued": 3, "medals": [MEDAL_TURNOUT, MEDAL_LIFESAVER, MEDAL_OVERHAUL],
			"grades": {"S": 1, "A": 2, "B": 1, "C": 0, "F": 0},
		}, true)
		_shift_xp = 680
		_shift_calls = 4
	else:
		_career = _demo_backup["career"]
		_shift_xp = int(_demo_backup["shift_xp"])
		_shift_calls = int(_demo_backup["shift_calls"])
		_demo_backup = {}
	career_updated.emit(get_career_summary())


## XP earned outside an incident, such as the morning rig check. Returns the new career total.
func add_career_xp(amount: int) -> int:
	if amount > 0:
		_career["xp"] += amount
		_shift_xp += amount
		save_career()
		career_updated.emit(get_career_summary())
	return int(_career["xp"])


func _award_medal(medal: String) -> void:
	var medals: Array = _career["medals"]
	if not medals.has(medal):
		medals.append(medal)
		if _active or not _call.is_empty():
			_new_medals.append(medal)


# =============================================================================
# CAREER SAVE FILE
# =============================================================================

func _save_data() -> Dictionary:
	var log_arr: Array = _career["log"]
	return {
		"version": SAVE_VERSION,
		"total_calls": int(_career["calls_completed"]) + int(_career["calls_failed"]),
		"total_xp": int(_career["xp"]),
		"rank_title": str(RANKS[_rank_index(int(_career["xp"]))]["title"]),
		"victims_rescued": int(_career["victims_rescued"]),
		"fires_extinguished": int(_career["fires_knocked_down"]),
		"best_turnout_s": float(_career["fastest_turnout_sec"]),
		"medals": (_career["medals"] as Array).duplicate(),
		"recent_calls": log_arr.slice(-RECENT_LIMIT).duplicate(true),
		"calls_failed": int(_career["calls_failed"]),
		"lives_saved": int(_career["lives_saved"]),
		"grades": (_career["grades"] as Dictionary).duplicate(),
	}


## Writes a temporary file first, so a crash mid-write cannot damage the existing save.
func save_career() -> bool:
	if not _demo_backup.is_empty():
		return false                       # a demo preview is up: never write made-up numbers over the real save
	var tmp := save_path + ".tmp"
	var f := FileAccess.open(tmp, FileAccess.WRITE)
	if f == null:
		push_warning("IncidentCommandDebrief: cannot write %s (%s)" % [tmp, error_string(FileAccess.get_open_error())])
		return false
	var ok := f.store_string(JSON.stringify(_save_data(), "\t"))
	f.close()
	if not ok or DirAccess.rename_absolute(tmp, save_path) != OK:
		push_warning("IncidentCommandDebrief: cannot save %s" % save_path)
		return false
	return true


## Returns false and keeps the career in memory when the file is missing or unreadable. An unreadable file is
## kept beside the save as *.corrupt, because the next save would otherwise overwrite it.
func load_career() -> bool:
	_loaded_path = save_path
	if not FileAccess.file_exists(save_path):
		return false
	var json := JSON.new()
	if json.parse(FileAccess.get_file_as_string(save_path)) != OK or not (json.data is Dictionary):
		DirAccess.rename_absolute(save_path, save_path + ".corrupt")
		return false
	var d: Dictionary = json.data
	var c := _new_career()
	c["xp"] = _count(d, "total_xp")
	c["calls_failed"] = _count(d, "calls_failed")
	c["calls_completed"] = maxi(0, _count(d, "total_calls") - int(c["calls_failed"]))
	c["victims_rescued"] = _count(d, "victims_rescued")
	c["fires_knocked_down"] = _count(d, "fires_extinguished")
	c["lives_saved"] = _count(d, "lives_saved")
	c["fastest_turnout_sec"] = _number(d, "best_turnout_s", -1.0)
	if d.get("grades") is Dictionary:
		for g: String in c["grades"]:
			c["grades"][g] = _count(d["grades"], g)
	if d.get("medals") is Array:
		for m in d["medals"]:
			if m is String and not (c["medals"] as Array).has(m):
				c["medals"].append(m)
	if d.get("recent_calls") is Array:
		for r in (d["recent_calls"] as Array).slice(-RECENT_LIMIT):
			if r is Dictionary:
				var grade := str(r.get("grade", "C"))
				c["log"].append({
					"title": str(r.get("title", "FMA 09 Incident")), "address": str(r.get("address", "FMA 09, Portland")),
					"incident_type": str(r.get("incident_type", "fire")), "outcome": str(r.get("outcome", "")),
					"grade": grade if GRADE_XP.has(grade) else "C", "score": _number(r, "score", 0.0),
					"xp_earned": _count(r, "xp_earned"), "turnout_s": _number(r, "turnout_s", -1.0),
					"unix_time": int(_number(r, "unix_time", 0.0)),
				})
	_career = c
	career_updated.emit(get_career_summary())
	return true


static func _number(d: Dictionary, key: String, fallback: float) -> float:
	var v: Variant = d.get(key)
	return float(v) if (v is float or v is int) and is_finite(float(v)) else fallback


static func _count(d: Dictionary, key: String) -> int:
	return int(clampf(_number(d, key, 0.0), 0.0, SAVE_MAX_COUNT))


# =============================================================================
# ON-DEMAND BATTALION CHIEF AAR MODAL (NEVER AUTO-POPUPS)
# =============================================================================

func is_open() -> bool:
	return _open


## Explicit on-demand entry point for the Battalion Chief Training-Academy AAR.
func show_investigation_debrief(summary: Dictionary = {}) -> void:
	var data := summary
	if data.is_empty():
		data = _last_summary if (not _active and not _last_summary.is_empty()) else build_live_aar_summary()
	if not data.has("academy_grading"):
		data = data.duplicate(true)
		data["academy_grading"] = _compute_academy_grading(float(data.get("scba_pct", get_scba_pct())))
	_opened_while_active = _active
	_show_debrief(data)


## Preserved aliases for explicit on-demand opening from menus, shortcuts, or callers.
func open_investigation(summary: Dictionary = {}) -> void:
	show_investigation_debrief(summary)


func show_debrief(summary: Dictionary = {}) -> void:
	show_investigation_debrief(summary)


func open_debrief(summary: Dictionary = {}) -> void:
	show_investigation_debrief(summary)


func toggle_debrief(summary: Dictionary = {}) -> void:
	if _open:
		close_debrief()
	else:
		show_investigation_debrief(summary)


func close_debrief() -> void:
	if _open:
		var mid_incident := _opened_while_active and _active
		_hide_debrief()
		aar_toggled.emit(false)
		# Only emit debrief_closed (which main.gd connects to clearing a finished incident) when no active call is running.
		if not mid_incident:
			debrief_closed.emit()


func _hide_debrief() -> void:
	if not _open:
		return
	_open = false
	_opened_while_active = false
	if _root:
		_root.visible = false
	if _restore_capture:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)


func _unhandled_input(event: InputEvent) -> void:
	if _open:
		return
	var kev := event as InputEventKey
	if kev == null or not kev.pressed or kev.echo or kev.keycode != KEY_F8:
		return
	# When SafetyAccountabilitySystem is present it owns plain F8; Shift+F8 always opens Battalion Chief AAR
	# (and plain F8 reaches here on Web/builds without SafetyAccountabilitySystem).
	var focus := get_viewport().gui_get_focus_owner() if is_inside_tree() else null
	if focus is LineEdit or focus is TextEdit:
		return
	get_viewport().set_input_as_handled()
	toggle_debrief()


func _input(event: InputEvent) -> void:
	if not _open:
		return
	# Swallow every key and pad press while open, or main.gd would teleport / dispatch behind the card.
	if event is InputEventKey and event.pressed:
		get_viewport().set_input_as_handled()
		if not event.echo:
			if event.keycode in [KEY_ENTER, KEY_KP_ENTER, KEY_ESCAPE, KEY_F8]:
				close_debrief()
			elif event.keycode in [KEY_UP, KEY_PAGEUP] and is_instance_valid(_scroll):
				_scroll.scroll_vertical = maxi(0, _scroll.scroll_vertical - (160 if event.keycode == KEY_PAGEUP else 56))
			elif event.keycode in [KEY_DOWN, KEY_PAGEDOWN] and is_instance_valid(_scroll):
				_scroll.scroll_vertical += (160 if event.keycode == KEY_PAGEDOWN else 56)
	elif event is InputEventJoypadButton and event.pressed:
		get_viewport().set_input_as_handled()
		if event.button_index in [JOY_BUTTON_A, JOY_BUTTON_B]:
			close_debrief()
		elif event.button_index == JOY_BUTTON_DPAD_UP and is_instance_valid(_scroll):
			_scroll.scroll_vertical = maxi(0, _scroll.scroll_vertical - 64)
		elif event.button_index == JOY_BUTTON_DPAD_DOWN and is_instance_valid(_scroll):
			_scroll.scroll_vertical += 64


func _show_debrief(s: Dictionary) -> void:
	_open = true
	_restore_capture = Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED
	if _restore_capture:
		Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
	if _root == null:
		return
	if _card:
		_card.queue_free()
	_card = _build_card(s)
	_center.add_child(_card)
	_root.visible = true
	aar_toggled.emit(true)


func _build_card(s: Dictionary) -> PanelContainer:
	var grade_s := str(s.get("grade", "B"))
	var grade_col: Color = GRADE_COLORS.get(grade_s, COL_BLUE)
	var vp_h := get_viewport().get_visible_rect().size.y if (is_inside_tree() and get_viewport() != null) else 960.0
	var max_scroll_h := clampf(vp_h - 210.0, 320.0, 620.0)

	var card := PanelContainer.new()
	card.custom_minimum_size = Vector2(820, 0)
	card.add_theme_stylebox_override("panel", _box(Color(0.042, 0.060, 0.095, 0.97), Color(grade_col, 0.55), 12, 20))
	var outer_vb := VBoxContainer.new()
	outer_vb.add_theme_constant_override("separation", 10)
	card.add_child(outer_vb)

	# Header: call, address, grade badge
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 18)
	outer_vb.add_child(head)
	var titles := VBoxContainer.new()
	titles.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	titles.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	head.add_child(titles)
	_text(titles, "PORTLAND FIRE & RESCUE  ·  BATTALION CHIEF NFPA 1410 AFTER-ACTION REVIEW", 12, COL_CRIMSON)
	_text(titles, str(s.get("title", "FMA 09 Incident")), 23, COL_TEXT).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_text(titles, str(s.get("address", "FMA 09, Portland")), 14, COL_DIM).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var t_title := str(TYPE_TITLES.get(str(s.get("incident_type", "fire")), "INCIDENT"))
	_text(titles, "%s  ·  %s  ·  %s total" % [t_title, str(s.get("outcome", "")), _mmss(float(s.get("total_sec", 0.0)))],
		13, COL_EMERALD if bool(s.get("success", true)) else COL_CRIMSON)

	var badge := PanelContainer.new()
	badge.custom_minimum_size = Vector2(118, 114)
	badge.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	badge.add_theme_stylebox_override("panel", _box(Color(grade_col, 0.13), grade_col, 14, 6, 3))
	head.add_child(badge)
	var bv := VBoxContainer.new()
	bv.alignment = BoxContainer.ALIGNMENT_CENTER
	bv.add_theme_constant_override("separation", -6)
	badge.add_child(bv)
	_text(bv, grade_s, 58, grade_col).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_text(bv, "%.1f / 100" % float(s.get("score", 0.0)), 12, COL_TEXT).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER

	# Scrollable body so Battalion Chief Academy grading + checklist never clips on smaller screens
	_scroll = ScrollContainer.new()
	_scroll.custom_minimum_size = Vector2(780, max_scroll_h)
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	outer_vb.add_child(_scroll)
	var vb := VBoxContainer.new()
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_theme_constant_override("separation", 9)
	_scroll.add_child(vb)

	# 1. Battalion Chief Training-Academy 4-Pillar Grading & Coaching
	var academy: Dictionary = s.get("academy_grading", _compute_academy_grading(float(s.get("scba_pct", 100.0))))
	_academy_section(vb, academy)

	# 2. Blue Card ICS Benchmarks (if any tracked)
	var ics_bms: Dictionary = academy.get("ics_benchmarks", {})
	if not ics_bms.is_empty():
		_ics_benchmarks_section(vb, str(academy.get("ics_strategy", "OFFENSIVE")), ics_bms)

	# 3. Response times
	_section(vb, "NFPA 1710 RESPONSE TIMES")
	_time_row(vb, "Turnout", float(s.get("turnout_sec", -1.0)), float(s.get("turnout_benchmark_sec", TURNOUT_FIRE_SEC)), bool(s.get("turnout_pass", false)))
	_gold_row(vb, s)
	_time_row(vb, "Travel", float(s.get("travel_sec", -1.0)), float(s.get("travel_benchmark_sec", TRAVEL_SEC)), bool(s.get("travel_pass", false)))

	# 4. Tactical Checklist
	_section(vb, "TACTICAL CHECKLIST")
	for row: Dictionary in s.get("checklist", []):
		var hb := HBoxContainer.new()
		hb.add_theme_constant_override("separation", 10)
		vb.add_child(hb)
		var mark := _CheckMark.new()
		mark.done = bool(row["done"])
		hb.add_child(mark)
		var txt := str(row["label"])
		if str(row["detail"]) != "":
			txt += "  (%s)" % row["detail"]
		var l := _text(hb, txt, 13, COL_TEXT if bool(row["done"]) else COL_DIM)
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l.clip_text = true
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		_text(hb, _mmss(float(row["at_sec"])) if bool(row["done"]) else "Not done", 12, COL_EMERALD if bool(row["done"]) else COL_DIM)

	# 5. SCBA Air Discipline
	_section(vb, "SCBA AIR DISCIPLINE")
	if float(s.get("smoke_exposure_sec", 0.0)) > 0.0:
		var scba_col := COL_EMERALD if bool(s.get("scba_pass", true)) else COL_CRIMSON
		_meter_row(vb, "On air in smoke", float(s.get("scba_pct", 100.0)) / 100.0, SCBA_PASS_PCT / 100.0, scba_col,
			"%d%% of %s" % [roundi(float(s.get("scba_pct", 100.0))), _mmss(float(s.get("smoke_exposure_sec", 0.0)))])
	else:
		_text(vb, "No smoke exposure on this call", 13, COL_DIM)

	# 6. Non-disruptive PF&R Service Record & Safety Summary
	_safety_section(vb, s.get("safety", _safety_result()), bool(s.get("success", true)))

	# 7. Career & Shift XP
	var c := get_shift_summary()
	_section(vb, "STATION 9 CAREER & SHIFT XP")
	var goal := "%d XP" % c["xp"]
	if c["next_rank"] != "":
		goal += ", %d to %s" % [c["xp_to_next"], c["next_rank"]]
	_meter_row(vb, str(c["rank"]), float(c["rank_progress"]), -1.0, COL_GOLD, goal)
	if bool(s.get("promoted", false)):
		_text(vb, "PROMOTED TO %s" % str(s.get("rank", "")).to_upper(), 15, COL_GOLD)
	var fastest := "none yet" if float(c["fastest_turnout_sec"]) < 0.0 else _mmss(float(c["fastest_turnout_sec"]))
	_text(vb, "+%d XP this call   ·   %d XP this shift   ·   Calls %d   ·   Fires %d   ·   Victims rescued %d   ·   Best turnout %s" % [
		int(s.get("xp_earned", 0)), _shift_xp, int(c["calls_completed"]) + int(c["calls_failed"]), int(c["fires_knocked_down"]),
		int(c["victims_rescued"]), fastest], 12, COL_TEXT)
	var earned: Array = s.get("medals_earned", [])
	if earned.is_empty():
		_text(vb, "No new medals on this call   ·   %d earned in total" % (c["medals"] as Array).size(), 12, COL_DIM)
	else:
		_text(vb, "NEW MEDAL:  " + "   ·   ".join(PackedStringArray(earned)), 14, COL_GOLD).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART

	var btn := Button.new()
	btn.text = "[ENTER / ESC]  RETURN TO ACTIVE OPS" if (_opened_while_active and _active) else "[ENTER / ESC]  CLOSE AFTER-ACTION REVIEW"
	btn.custom_minimum_size = Vector2(0, 40)
	btn.focus_mode = Control.FOCUS_NONE
	btn.add_theme_font_size_override("font_size", 14)
	btn.add_theme_stylebox_override("normal", _box(Color(0.70, 0.12, 0.10), Color(1.0, 0.45, 0.38, 0.7), 8, 8))
	btn.add_theme_stylebox_override("hover", _box(Color(0.84, 0.18, 0.14), Color(1.0, 0.60, 0.50), 8, 8))
	btn.add_theme_stylebox_override("pressed", _box(Color(0.55, 0.08, 0.07), Color(1.0, 0.45, 0.38), 8, 8))
	btn.pressed.connect(close_debrief)
	outer_vb.add_child(btn)
	return card


func _academy_section(parent: Node, academy: Dictionary) -> void:
	var ov := float(academy.get("overall_score", 90.0))
	var ov_col := _color_for_pillar(ov)
	var std_tag := "NFPA 1410 PASS" if bool(academy.get("nfpa_1410_standard_met", ov >= 80.0)) else "REMEDIAL DRILL ADVISED"
	_section(parent, "BATTALION CHIEF NFPA 1410 EVALUATION  ·  %.0f/100 (%s  ·  %s)" % [ov, str(academy.get("overall_rating", "PROFICIENT")), std_tag])

	# Compact 5-cell NFPA 1410 KPI Strip
	var kpi: Dictionary = academy.get("metrics_strip", {})
	if not kpi.is_empty():
		var kpi_bar := HBoxContainer.new()
		kpi_bar.add_theme_constant_override("separation", 6)
		parent.add_child(kpi_bar)
		var kpi_items := [
			["TURNOUT", str(kpi.get("turnout", "--:--"))],
			["WATER-ON-FIRE", str(kpi.get("water_on_fire", "--"))],
			["MIN NEUT. PLANE", str(kpi.get("min_neutral_plane", "N/A"))],
			["PEAK UPPER TEMP", str(kpi.get("peak_upper_temp", "AMB"))],
			["VICTIMS / PAR", str(kpi.get("victims_par", "0/0 · PAR 0x"))],
		]
		for pair: Array in kpi_items:
			var cell := PanelContainer.new()
			cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			cell.add_theme_stylebox_override("panel", _box(Color(0.055, 0.080, 0.125, 0.90), Color(1.0, 1.0, 1.0, 0.14), 5, 6, 1))
			kpi_bar.add_child(cell)
			var cv := VBoxContainer.new()
			cv.add_theme_constant_override("separation", 1)
			cell.add_child(cv)
			_text(cv, String(pair[0]), 9, COL_DIM)
			_text(cv, String(pair[1]), 12, COL_TEXT)

	# Balanced 2-column 6-Pillar NFPA 1410 Evaluation Matrix
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override("h_separation", 8)
	grid.add_theme_constant_override("v_separation", 7)
	parent.add_child(grid)

	for p: Dictionary in academy.get("pillars", []):
		var sc := float(p.get("score", 0.0))
		var col := _color_for_pillar(sc)
		var box := PanelContainer.new()
		box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		box.add_theme_stylebox_override("panel", _box(Color(0.06, 0.08, 0.12, 0.88), Color(col, 0.38), 6, 8, 1))
		grid.add_child(box)
		var pv := VBoxContainer.new()
		pv.add_theme_constant_override("separation", 3)
		box.add_child(pv)
		var top := HBoxContainer.new()
		pv.add_child(top)
		var tl_title := _text(top, str(p.get("title", "")), 12, COL_TEXT)
		tl_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		tl_title.clip_text = true
		tl_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		_text(top, "%.0f%% %s" % [sc, str(p.get("rating", ""))], 11, col)
		var m := _Meter.new()
		m.frac = clampf(sc / 100.0, 0.0, 1.0)
		m.tick = 0.80
		m.color = col
		pv.add_child(m)
		var dl := _text(pv, str(p.get("detail", "")), 11, COL_DIM)
		dl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART

	var tips: Array = academy.get("coaching_takeaways", [])
	if not tips.is_empty():
		var coach_panel := PanelContainer.new()
		coach_panel.add_theme_stylebox_override("panel", _box(Color(0.055, 0.070, 0.105, 0.92), Color(ov_col, 0.45), 6, 9, 1))
		parent.add_child(coach_panel)
		var cv := VBoxContainer.new()
		cv.add_theme_constant_override("separation", 4)
		coach_panel.add_child(cv)
		_text(cv, "BATTALION CHIEF TRAINING-ACADEMY COACHING", 11, COL_GOLD)
		for tip: Variant in tips:
			var tl := _text(cv, "•  %s" % str(tip), 12, COL_TEXT)
			tl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART


func _ics_benchmarks_section(parent: Node, strategy: String, bms: Dictionary) -> void:
	_section(parent, "BLUE CARD / NIMS ICS COMMAND BENCHMARKS  ·  FINAL STRATEGY: %s" % strategy)
	var done_parts: Array[String] = []
	var open_parts: Array[String] = []
	for k: String in bms:
		var r: Dictionary = bms[k]
		var lbl := str(r.get("label", k))
		if bool(r.get("done", false)):
			done_parts.append("✓ %s (%s)" % [lbl, _mmss(float(r.get("at_sec", 0.0)))])
		else:
			open_parts.append("○ %s" % lbl)
	if not done_parts.is_empty():
		var l1 := _text(parent, "   ·   ".join(PackedStringArray(done_parts)), 12, COL_EMERALD)
		l1.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	if not open_parts.is_empty():
		var l2 := _text(parent, "   ·   ".join(PackedStringArray(open_parts)), 12, COL_DIM)
		l2.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART


func _safety_section(parent: Node, r: Dictionary, success: bool) -> void:
	_section(parent, "PF&R SERVICE RECORD & NFPA 1500 SAFETY")
	var items: Array = r.get("violations", [])
	if not bool(r.get("monitored", false)):
		_text(parent, "Not monitored on this call", 13, COL_DIM)
		return
	if items.is_empty() and not bool(r.get("stand_down", false)):
		_text(parent, "ZERO VIOLATIONS — EXEMPLARY SAFETY" + (" (+%d XP)" % SAFE_XP if success else ""), 14, COL_EMERALD)
		return
	var col := COL_CRIMSON if bool(r.get("stand_down", false)) else COL_AMBER
	var verdict := "%d SAFETY NOTE%s  (%d XP)" % [items.size(), "" if items.size() == 1 else "S", int(r.get("xp", 0))]
	if bool(r.get("stand_down", false)):
		verdict = "TRAINING SAFETY REVIEW LOGGED  ·  EVOC / SAFETY REMEDIATION ADVISED"
	elif str(r.get("status", "")) == "WRITTEN_REPRIMAND":
		verdict = "FORMAL SAFETY COACHING  ·  grade capped at C  (%d XP)" % int(r.get("xp", 0))
	var head := HBoxContainer.new()
	parent.add_child(head)
	_text(head, verdict, 14, col).size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_text(head, "Liability %s" % _usd(int(r.get("liability_usd", 0))), 14, col)
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 1)
	parent.add_child(lines)
	var shown := items.size() if items.size() <= SAFETY_LINES_MAX else SAFETY_LINES_MAX - 1
	for v: Dictionary in items.slice(0, shown):
		var hb := HBoxContainer.new()
		lines.add_child(hb)
		var l := _text(hb, str(v.get("title", "Safety observation")), 12, COL_TEXT)
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l.clip_text = true
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		_text(hb, _usd(int(v.get("cost_usd", 0))), 12, col)
	if items.is_empty():
		_text(lines, "Logged from earlier shift safety record — press [F8] for full PF&R Service Record", 12, COL_DIM)
	elif shown < items.size():
		_text(lines, "and %d more on the PF&R Service Record" % (items.size() - shown), 12, COL_DIM)


static func _usd(amount: int) -> String:
	var digits := str(absi(amount))
	var out := ""
	while digits.length() > 3:
		out = "," + digits.right(3) + out
		digits = digits.left(-3)
	return ("-$" if amount < 0 else "$") + digits + out


func _time_row(parent: Node, label: String, sec: float, bench: float, passed: bool) -> void:
	if sec < 0.0:
		_meter_row(parent, label, 0.0, 0.5, COL_DIM, "NOT RECORDED  (limit %s)" % _mmss(bench))
		return
	# The bar spans twice the benchmark, so the tick at the middle is the limit.
	_meter_row(parent, label, sec / (bench * 2.0), 0.5, COL_EMERALD if passed else COL_CRIMSON,
		"%s / %s  %s" % [_mmss(sec), _mmss(bench), "PASS" if passed else "OVER"])


## The 60 s gold mark, which earns the medal but does not change the score.
func _gold_row(parent: Node, s: Dictionary) -> void:
	var sec := float(s.get("turnout_sec", -1.0))
	if sec < 0.0:
		_meter_row(parent, "60 s gold mark", 0.0, 0.5, COL_DIM, "NOT RECORDED")
	elif not bool(s.get("from_quarters", true)):
		_meter_row(parent, "60 s gold mark", 0.0, 0.5, COL_DIM, "NOT IN QUARTERS AT ALARM")
	else:
		_meter_row(parent, "60 s gold mark", sec / (GOLD_TURNOUT_SEC * 2.0), 0.5, COL_GOLD if bool(s.get("turnout_gold", false)) else COL_DIM,
			"%.1f s under  GOLD" % (GOLD_TURNOUT_SEC - sec) if bool(s.get("turnout_gold", false)) else "%.1f s over" % (sec - GOLD_TURNOUT_SEC))


func _meter_row(parent: Node, label: String, frac: float, tick: float, col: Color, value: String) -> void:
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 12)
	parent.add_child(hb)
	_text(hb, label, 13, COL_TEXT).custom_minimum_size = Vector2(130, 0)
	var m := _Meter.new()
	m.frac = clampf(frac, 0.0, 1.0)
	m.tick = tick
	m.color = col
	hb.add_child(m)
	var v := _text(hb, value, 12, col)
	v.custom_minimum_size = Vector2(210, 0)
	v.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT


func _section(parent: Node, title: String) -> void:
	var sep := ColorRect.new()
	sep.color = Color(1.0, 1.0, 1.0, 0.10)
	sep.custom_minimum_size = Vector2(0, 1)
	parent.add_child(sep)
	_text(parent, title, 11, COL_AMBER)


func _text(parent: Node, txt: String, font_size: int, col: Color) -> Label:
	var l := Label.new()
	l.text = txt
	l.add_theme_font_size_override("font_size", font_size)
	l.add_theme_color_override("font_color", col)
	parent.add_child(l)
	return l


func _box(bg: Color, border: Color, radius: int, pad: int, width := 1) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(width)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


static func _mmss(sec: float) -> String:
	var t := maxi(0, int(ceilf(sec - 0.001)))   # Round up so 80.4 s never reads as a passing 1:20
	return "%d:%02d" % [t / 60, t % 60]


## Horizontal bar with an optional benchmark tick (tick < 0 hides it).
class _Meter extends Control:
	var frac: float = 0.0
	var tick: float = -1.0
	var color: Color = Color.WHITE

	func _init() -> void:
		custom_minimum_size = Vector2(0, 11)
		size_flags_horizontal = Control.SIZE_EXPAND_FILL
		size_flags_vertical = Control.SIZE_SHRINK_CENTER

	func _draw() -> void:
		draw_rect(Rect2(Vector2.ZERO, size), Color(1.0, 1.0, 1.0, 0.10))
		draw_rect(Rect2(0.0, 0.0, size.x * frac, size.y), color)
		if tick >= 0.0:
			draw_rect(Rect2(size.x * tick - 1.0, -3.0, 2.0, size.y + 6.0), Color(1.0, 1.0, 1.0, 0.9))


## Drawn rather than typed: the default font has no guaranteed check glyph.
class _CheckMark extends Control:
	var done: bool = false

	func _init() -> void:
		custom_minimum_size = Vector2(18, 18)
		size_flags_vertical = Control.SIZE_SHRINK_CENTER

	func _draw() -> void:
		var c := Vector2(9, 9)
		if done:
			draw_circle(c, 9.0, Color(0.13, 0.62, 0.37))
			draw_polyline(PackedVector2Array([Vector2(4.8, 9.4), Vector2(7.9, 12.4), Vector2(13.4, 6.2)]), Color.WHITE, 2.2, true)
		else:
			draw_arc(c, 8.0, 0.0, TAU, 28, Color(0.62, 0.69, 0.79, 0.7), 1.5, true)
