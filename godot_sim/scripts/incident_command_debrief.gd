class_name IncidentCommandDebrief
extends CanvasLayer
## Times and scores one BOEC incident at a time, then shows the PF&R After-Action Debrief.
##
## Lifecycle: start_incident -> mark_rollout -> mark_on_scene -> record_action / tick_health
##            -> complete_incident (opens the modal) -> close_debrief
##
## The mark_* and record_action calls are idempotent, so main.gd may call them every frame.
## The stopwatch runs from _process; nothing needs to feed it.
##
## Score (100): turnout 15 + travel 25 + tactical objectives 45 + SCBA discipline 15.
## Grade: S >= 95, A >= 85, B >= 70, else C. A failed or abandoned incident is always C.
## Safety (set_safety_summary): a written reprimand on the call caps the grade at C. Administrative leave or termination
## makes it F, with no XP or medals for the call. Rescue XP already paid is never taken back.
## The career is static, so it outlives this node, and it is saved to user://career_save.json after every
## incident. Turnout medals and best_turnout_s only count calls that toned out with Engine 9 in quarters
## (`from_quarters` in the call dictionary, true when absent).

signal incident_started(call: Dictionary)
signal action_recorded(action_key: String, label: String)
signal incident_completed(summary: Dictionary)
signal debrief_closed()
signal career_updated(career: Dictionary)

const TURNOUT_FIRE_SEC := 80.0
const TURNOUT_EMS_SEC := 60.0
const TRAVEL_SEC := 240.0
const GOLD_TURNOUT_SEC := 60.0         # shown on every card; the score still uses the 80 s / 60 s limits above

const PTS_TURNOUT := 15.0
const PTS_TRAVEL := 25.0
const PTS_TACTICAL := 45.0
const PTS_SCBA := 15.0
const SCBA_PASS_PCT := 90.0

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
var _actions: Dictionary = {}          # key -> {"count", "at_sec", "details": Array[String]}
var _smoke_sec: float = 0.0
var _smoke_on_air_sec: float = 0.0
var _victims_this_call: int = 0
var _rescue_xp_paid: int = 0           # already in the career; complete_incident must not pay it twice
var _new_medals: Array[String] = []    # first earned on this call
var _safety: Dictionary = {}           # latest SafetyAccountabilitySystem summary; empty when nothing reports one

var _open: bool = false
var _restore_capture: bool = false
var _root: Control
var _center: CenterContainer
var _card: PanelContainer


func _init() -> void:
	layer = 9


func _ready() -> void:
	if _loaded_path != save_path:
		load_career()
	_root = Control.new()
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.visible = _open
	add_child(_root)
	var backdrop := ColorRect.new()
	backdrop.color = Color(0.01, 0.02, 0.04, 0.68)
	backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.add_child(backdrop)
	_center = CenterContainer.new()
	_center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_center)


func _process(delta: float) -> void:
	tick_clock(delta)


# =============================================================================
# INCIDENT TRACKING
# =============================================================================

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
	_active = true
	incident_started.emit(_call)


## Latest state of the safety ledger, from SafetyAccountabilitySystem.get_safety_summary(). Call it whenever that changes.
## Used: safety_status (whole shift), incident_status, incident_violations and incident_liability_usd (this call only).
func set_safety_summary(summary: Dictionary) -> void:
	_safety = summary.duplicate(true)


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
	save_career()

	_show_debrief(summary)
	incident_completed.emit(summary)
	career_updated.emit(get_career_summary())
	return summary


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
# DEBRIEF MODAL
# =============================================================================

func is_open() -> bool:
	return _open


func close_debrief() -> void:
	if _open:
		_hide_debrief()
		debrief_closed.emit()


func _hide_debrief() -> void:
	if not _open:
		return
	_open = false
	if _root:
		_root.visible = false
	if _restore_capture:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)


func _input(event: InputEvent) -> void:
	if not _open:
		return
	# Swallow every key and pad press while open, or main.gd would teleport / dispatch behind the card.
	if event is InputEventKey and event.pressed:
		get_viewport().set_input_as_handled()
		if not event.echo and event.keycode in [KEY_ENTER, KEY_KP_ENTER, KEY_ESCAPE]:
			close_debrief()
	elif event is InputEventJoypadButton and event.pressed:
		get_viewport().set_input_as_handled()
		if event.button_index in [JOY_BUTTON_A, JOY_BUTTON_B]:
			close_debrief()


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


func _build_card(s: Dictionary) -> PanelContainer:
	var grade_col: Color = GRADE_COLORS[s["grade"]]
	var card := PanelContainer.new()
	card.custom_minimum_size = Vector2(780, 0)
	card.add_theme_stylebox_override("panel", _box(Color(0.045, 0.065, 0.10, 0.97), Color(grade_col, 0.55), 12, 22))
	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 10)
	card.add_child(vb)

	# Header: call, address, grade badge
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 18)
	vb.add_child(head)
	var titles := VBoxContainer.new()
	titles.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	titles.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	head.add_child(titles)
	_text(titles, "PORTLAND FIRE & RESCUE  ·  POST-INCIDENT AFTER-ACTION DEBRIEF", 12, COL_CRIMSON)
	_text(titles, str(s["title"]), 24, COL_TEXT).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_text(titles, str(s["address"]), 15, COL_DIM).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_text(titles, "%s  ·  %s  ·  %s total" % [TYPE_TITLES[s["incident_type"]], s["outcome"], _mmss(s["total_sec"])],
		13, COL_EMERALD if s["success"] else COL_CRIMSON)

	var badge := PanelContainer.new()
	badge.custom_minimum_size = Vector2(122, 122)
	badge.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	badge.add_theme_stylebox_override("panel", _box(Color(grade_col, 0.13), grade_col, 14, 6, 3))
	head.add_child(badge)
	var bv := VBoxContainer.new()
	bv.alignment = BoxContainer.ALIGNMENT_CENTER
	bv.add_theme_constant_override("separation", -6)
	badge.add_child(bv)
	_text(bv, str(s["grade"]), 64, grade_col).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_text(bv, "%.1f / 100" % s["score"], 12, COL_TEXT).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER

	# Response times
	_section(vb, "NFPA 1710 RESPONSE TIMES")
	_time_row(vb, "Turnout", s["turnout_sec"], s["turnout_benchmark_sec"], s["turnout_pass"])
	_gold_row(vb, s)
	_time_row(vb, "Travel", s["travel_sec"], s["travel_benchmark_sec"], s["travel_pass"])

	# Checklist
	_section(vb, "TACTICAL CHECKLIST")
	for row in s["checklist"]:
		var hb := HBoxContainer.new()
		hb.add_theme_constant_override("separation", 10)
		vb.add_child(hb)
		var mark := _CheckMark.new()
		mark.done = row["done"]
		hb.add_child(mark)
		var txt := str(row["label"])
		if row["detail"] != "":
			txt += "  (%s)" % row["detail"]
		var l := _text(hb, txt, 14, COL_TEXT if row["done"] else COL_DIM)
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l.clip_text = true
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		_text(hb, _mmss(row["at_sec"]) if row["done"] else "Not done", 13, COL_EMERALD if row["done"] else COL_DIM)

	# SCBA
	_section(vb, "SCBA AIR DISCIPLINE")
	if float(s["smoke_exposure_sec"]) > 0.0:
		var scba_col := COL_EMERALD if s["scba_pass"] else COL_CRIMSON
		_meter_row(vb, "On air in smoke", float(s["scba_pct"]) / 100.0, SCBA_PASS_PCT / 100.0, scba_col,
			"%d%% of %s" % [roundi(s["scba_pct"]), _mmss(s["smoke_exposure_sec"])])
	else:
		_text(vb, "No smoke exposure on this call", 14, COL_DIM)

	_safety_section(vb, s["safety"], s["success"])

	# Career
	var c := get_shift_summary()
	_section(vb, "STATION 9 CAREER & SHIFT XP")
	var goal := "%d XP" % c["xp"]
	if c["next_rank"] != "":
		goal += ", %d to %s" % [c["xp_to_next"], c["next_rank"]]
	_meter_row(vb, str(c["rank"]), c["rank_progress"], -1.0, COL_GOLD, goal)
	if s["promoted"]:
		_text(vb, "PROMOTED TO %s" % str(s["rank"]).to_upper(), 16, COL_GOLD)
	var fastest := "none yet" if float(c["fastest_turnout_sec"]) < 0.0 else _mmss(c["fastest_turnout_sec"])
	_text(vb, "+%d XP this call   ·   %d XP this shift   ·   Calls %d   ·   Fires %d   ·   Victims rescued %d   ·   Best turnout %s" % [
		s["xp_earned"], _shift_xp, int(c["calls_completed"]) + int(c["calls_failed"]), c["fires_knocked_down"],
		c["victims_rescued"], fastest], 13, COL_TEXT)
	var earned: Array = s["medals_earned"]
	if earned.is_empty():
		_text(vb, "No new medals on this call   ·   %d earned in total" % (c["medals"] as Array).size(), 13, COL_DIM)
	else:
		_text(vb, "NEW MEDAL:  " + "   ·   ".join(PackedStringArray(earned)), 15, COL_GOLD).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART

	var btn := Button.new()
	btn.text = "[ENTER / ESC]  RETURN TO QUARTERS"
	btn.custom_minimum_size = Vector2(0, 42)
	btn.focus_mode = Control.FOCUS_NONE
	btn.add_theme_font_size_override("font_size", 15)
	btn.add_theme_stylebox_override("normal", _box(Color(0.70, 0.12, 0.10), Color(1.0, 0.45, 0.38, 0.7), 8, 8))
	btn.add_theme_stylebox_override("hover", _box(Color(0.84, 0.18, 0.14), Color(1.0, 0.60, 0.50), 8, 8))
	btn.add_theme_stylebox_override("pressed", _box(Color(0.55, 0.08, 0.07), Color(1.0, 0.45, 0.38), 8, 8))
	btn.pressed.connect(close_debrief)
	vb.add_child(btn)
	return card


func _safety_section(parent: Node, r: Dictionary, success: bool) -> void:
	_section(parent, "SAFETY & NFPA 1500 COMPLIANCE")
	var items: Array = r["violations"]
	if not r["monitored"]:
		_text(parent, "Not monitored on this call", 14, COL_DIM)
		return
	if items.is_empty() and not r["stand_down"]:
		_text(parent, "ZERO VIOLATIONS — EXEMPLARY SAFETY" + (" (+%d XP)" % SAFE_XP if success else ""), 15, COL_EMERALD)
		return
	var col := COL_CRIMSON if r["stand_down"] else COL_AMBER
	var verdict := "%d CITATION%s  (%d XP)" % [items.size(), "" if items.size() == 1 else "S", r["xp"]]
	if r["stand_down"]:
		verdict = "F — SAFETY FAILURE  ·  %s  (no XP or medals)" % ("EVOC RETRAINING REQUIRED" if r["status"] == "TERMINATED" else "SAFETY REVIEW PENDING")
	elif r["status"] == "WRITTEN_REPRIMAND":
		verdict = "FORMAL WRITTEN REPRIMAND  ·  grade capped at C  (%d XP)" % r["xp"]
	var head := HBoxContainer.new()
	parent.add_child(head)
	_text(head, verdict, 15, col).size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_text(head, "Liability %s" % _usd(r["liability_usd"]), 15, col)
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", 1)
	parent.add_child(lines)
	var shown := items.size() if items.size() <= SAFETY_LINES_MAX else SAFETY_LINES_MAX - 1
	for v: Dictionary in items.slice(0, shown):
		var hb := HBoxContainer.new()
		lines.add_child(hb)
		var l := _text(hb, str(v.get("title", "Safety violation")), 13, COL_TEXT)
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l.clip_text = true
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		_text(hb, _usd(int(v.get("cost_usd", 0))), 13, col)
	if items.is_empty():
		_text(lines, "Carried over from an earlier incident on this shift", 13, COL_DIM)
	elif shown < items.size():
		_text(lines, "and %d more, included in the total" % (items.size() - shown), 13, COL_DIM)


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
	var sec := float(s["turnout_sec"])
	if sec < 0.0:
		_meter_row(parent, "60 s gold mark", 0.0, 0.5, COL_DIM, "NOT RECORDED")
	elif not s["from_quarters"]:
		_meter_row(parent, "60 s gold mark", 0.0, 0.5, COL_DIM, "NOT IN QUARTERS AT ALARM")
	else:
		_meter_row(parent, "60 s gold mark", sec / (GOLD_TURNOUT_SEC * 2.0), 0.5, COL_GOLD if s["turnout_gold"] else COL_DIM,
			"%.1f s under  GOLD" % (GOLD_TURNOUT_SEC - sec) if s["turnout_gold"] else "%.1f s over" % (sec - GOLD_TURNOUT_SEC))


func _meter_row(parent: Node, label: String, frac: float, tick: float, col: Color, value: String) -> void:
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 12)
	parent.add_child(hb)
	_text(hb, label, 14, COL_TEXT).custom_minimum_size = Vector2(130, 0)
	var m := _Meter.new()
	m.frac = clampf(frac, 0.0, 1.0)
	m.tick = tick
	m.color = col
	hb.add_child(m)
	var v := _text(hb, value, 13, col)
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
	var t := int(ceilf(sec - 0.001))   # Round up so 80.4 s never reads as a passing 1:20
	return "%d:%02d" % [t / 60, t % 60]


## Horizontal bar with an optional benchmark tick (tick < 0 hides it).
class _Meter extends Control:
	var frac: float = 0.0
	var tick: float = -1.0
	var color: Color = Color.WHITE

	func _init() -> void:
		custom_minimum_size = Vector2(0, 12)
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
