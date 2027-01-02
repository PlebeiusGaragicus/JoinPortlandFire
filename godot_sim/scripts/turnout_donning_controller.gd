class_name TurnoutDonningController
extends Node
## V11-E1: PF&R STATION UNIFORM <-> ANIMATED 5-STAGE TURNOUT DONNING + 3M SCOTT SCBA MASK-UP ("ON AIR")
##
## Authentic Portland Fire & Rescue gear transitions driven procedurally right on top of
## `PlayerController.character` (FirefighterCharacterAAA) with ZERO edits to player_controller.gd
## or firefighter_character_aaa.gd!
##
## Features:
##   1. PF&R Station Uniform Mode: crisp dark navy button-up duty shirt (metallic PF&R Maltese cross
##      chest badge + shoulder sleeve patches), dark navy duty pants, polished black station boots,
##      bare hands, and crossbody saddle-leather radio sling w/ Motorola APX & lapel mic!
##   2. Real-Order 5-Stage Animated Turnout Donning (4.2s) & Reverse Doffing (2.2s):
##      - Stage 1 (0.0-1.0s): Stepping Into Bunker Pants (left/right knee lift + suspender pull)
##      - Stage 2 (1.0-1.7s): Pulling On Nomex Flash Hood (BEFORE coat!)
##      - Stage 3 (1.7-2.7s): Swinging On Turnout Coat (NFPA PBI Gold triple-trim coat + snap)
##      - Stage 4 (2.7-3.5s): Crossbody Leather Radio Sling & 3M Scott Air-Pak X3 Pro SCBA (+ PASS chirp)
##      - Stage 5 (3.5-4.2s): Donning Leather Cairns Helmet (Yellow / Red / White rank shell)
##   3. Real-Order 5-Step "Going On Air" SCBA Mask-Up (3.6s, Hold [O]) & Reverse Off-Air (2.4s):
##      - Step 1: Take leather Cairns helmet OFF (left hand holds helmet at left hip/side)
##      - Step 2: Place 3M Scott AV-3000 HT full-facepiece mask onto face
##      - Step 3: Pull Nomex flash hood snugly up over mask perimeter & neck
##      - Step 4: Place leather Cairns helmet BACK ON head
##      - Step 5: Click 3M Scott EZ-Flo+ regulator onto mask -> CLICK + HISS + rhythmic SCBA
##                inhalation/exhalation breathing audio + live 4500->0 PSI air gauge (~150 PSI/min)
##   4. Smoke Exposure & Coughing: `update_smoke_exposure(in_smoke, delta)` triggers realistic
##      procedural cough audio bursts every ~2.5s when unprotected in smoke + HUD warning!
##   5. Interchangeable PF&R Leather Cairns Helmet Ranks:
##      - "firefighter" -> YELLOW (PF&R Engine 9 crew)
##      - "officer"     -> RED    (PF&R Company Officer / Captain)
##      - "chief"       -> WHITE  (PF&R Battalion Chief C4)

signal donning_stage_changed(stage_text: String)
signal turnout_state_changed(in_turnouts: bool)
signal on_air_state_changed(on_air: bool)
signal helmet_rank_changed(rank: String)
signal air_psi_changed(psi: float)
signal breath_event(phase: String, psi_drop: float, breath_rate_bpm: float, exertion_01: float)
signal pass_state_changed(state_name: String, state_id: int)
signal pass_full_alarm_triggered(pos: Vector3)
signal gear_state_changed(gear_state: String, weight_lb: float)
signal donning_feedback(stage_id: String, stage_text: String, progress_01: float, weight_lb: float)

const UNIFORM_GLB := "res://assets_v4/pfr_station_uniform_kit.glb"
const GEAR_GLB := "res://assets_v4/pfr_radio_sling_scott.glb"

const GEAR_STATE_UNIFORM := "station_uniform"
const GEAR_STATE_BUNKER := "turnout_bunker"
const GEAR_STATE_SCBA_ON_AIR := "scba_on_air"
const BUNKER_GEAR_FULL_LB := 65.0

const DON_DURATION := 4.2
const DOFF_DURATION := 2.2
const MASK_ON_DURATION := 3.6
const MASK_OFF_DURATION := 2.4
const AIR_MAX_PSI := 4500.0
const AIR_BURN_PSI_PER_SEC := 2.5   # 150 PSI/min realistic working firefighter air consumption (legacy fallback)
const AIR_LOW_WARN_PSI := 1500.0    # 33% NFPA 1981 EoSTI / Scott Vibralert low-air alarm threshold
const HOLD_O_TRIGGER_SEC := 0.45
const SR_SFX := 22050

# --- NFPA 1982 P.A.S.S. timing constants ---
const PASS_PRE_ALARM_SEC := 20.0
const PASS_FULL_ALARM_SEC := 30.0
const PASS_MOTION_VEL_THRESHOLD := 0.12
const PASS_LOOK_DELTA_THRESHOLD := 0.03

# --- Breath-by-breath physiology constants ---
const REST_BPM := 14.0
const MAX_BPM := 35.0
const REST_PSI_PER_BREATH := 7.0    # 14 BPM * 7.0 PSI = 98 PSI/min = ~39 L/min (rest RMV)
const MAX_PSI_PER_BREATH := 8.8     # 35 BPM * 8.8 PSI = 308 PSI/min = ~123 L/min (heavy RMV)
const REST_HR_BPM := 72.0
const MAX_HR_BPM := 188.0
const BREATH_INHALE_FRAC := 0.42

enum PassState { OFF = 0, ARMED = 1, PRE_ALARM = 2, FULL_ALARM = 3 }

const RANK_ORDER: Array[String] = ["firefighter", "officer", "chief"]
const RANK_LABELS := {
	"firefighter": "YELLOW (Firefighter)",
	"officer": "RED (Officer / Captain)",
	"chief": "WHITE (Battalion Chief C4)",
}
const RANK_COLORS := {
	"firefighter": Color(0.94, 0.72, 0.04),
	"officer": Color(0.72, 0.04, 0.05),
	"chief": Color(0.95, 0.96, 0.98),
}

const UNIFORM_MAP := {
	"Uni_Pelvis": "Pelvis",
	"Uni_Spine": "Spine",
	"Uni_Chest": "Chest",
	"Uni_UpperArmL": "UpperArmL",
	"Uni_UpperArmR": "UpperArmR",
	"Uni_ForearmL": "ForearmL",
	"Uni_ForearmR": "ForearmR",
	"Uni_HandL": "HandL",
	"Uni_HandR": "HandR",
	"Uni_ThighL": "ThighL",
	"Uni_ThighR": "ThighR",
	"Uni_ShinL": "ShinL",
	"Uni_ShinR": "ShinR",
	"Uni_BootL": "BootL",
	"Uni_BootR": "BootR",
}

const LEG_JOINTS: Array[String] = ["ThighL", "ThighR", "ShinL", "ShinR", "BootL", "BootR"]
const TORSO_ARM_JOINTS: Array[String] = [
	"Pelvis", "Spine", "Chest",
	"UpperArmL", "UpperArmR", "ForearmL", "ForearmR", "HandL", "HandR",
]

enum AnimMode {
	NONE,
	DON_TURNOUTS,
	DOFF_TURNOUTS,
	GO_ON_AIR,
	GO_OFF_AIR,
}

# --- Public State ---
var is_in_turnouts: bool = true
var is_animating: bool = false
var helmet_rank: String = "firefighter"
var is_on_air: bool = false
var air_psi: float = AIR_MAX_PSI
var is_coughing: bool = false
var smoke_warning: String = ""
var current_stage_text: String = ""
var gear_state: String = GEAR_STATE_BUNKER
var gear_weight_lb: float = 63.5
var donning_progress: float = 0.0

# --- V15F Breath-by-Breath Physiology & NFPA 1982 P.A.S.S. Telemetry ---
var pass_state: int = PassState.OFF
var pass_motionless_sec: float = 0.0
var current_exertion: float = 0.0
var heart_rate_bpm: float = REST_HR_BPM
var breath_rate_bpm: float = REST_BPM
var exhale_fog_pulse: float = 0.0
var pass_led_color: Color = Color(0.1, 0.95, 0.35)
var pass_led_energy: float = 0.0

# --- References ---
var _player: PlayerController
var _character: FirefighterCharacterAAA
var _world_data: WorldData
var _audio_mgr: SimAudioManager
var _z0: float = 48.60
var _is_setup: bool = false
var pass_audio: PassAndScbaAudio = null

# --- Breath-by-breath state ---
var _breath_cycle_t: float = 0.0
var _breath_is_inhaling: bool = false
var _pending_inhale_psi_drop: float = 0.0
var _last_breath_cycle_len: float = 60.0 / REST_BPM

# --- Workload inputs (set via set_workload_metrics) ---
var _workload_target_exertion: float = 0.0
var _workload_carrying_victim: bool = false
var _workload_tool_impulse: float = 0.0
var _workload_temp_c: float = 22.0
var _workload_is_moving: bool = false
var _workload_high_stress: bool = false
var _workload_is_moving_manual_set: bool = false

# --- PASS LED blink state ---
var _pass_blink_t: float = 0.0

# --- Fallback motion tracking ---
var _last_head_yaw: float = 0.0
var _last_head_pitch: float = 0.0
var _last_player_pos: Vector3 = Vector3.ZERO
var _motion_detected_this_frame: bool = false

# --- Mounted Wearables & Cached Meshes ---
var _turnout_meshes: Dictionary = {}        # joint_name -> Mesh (original hero_firefighter_pfr mesh)
var _uniform_nodes: Dictionary = {}         # joint_name -> Node3D (mounted station uniform piece)
var _neck_mesh_orig: Mesh = null
var _neck_mesh_bare: Mesh = null
var _head_mesh_orig: Mesh = null
var _head_mesh_no_strap: Mesh = null
var _helmet_mesh_orig: Mesh = null
var _helmet_rest_pos: Vector3 = Vector3(0.0, 0.170, -0.002)

var _radio_sling_uniform: Node3D
var _radio_sling_turnout: Node3D
var _nomex_hood_down: Node3D
var _nomex_hood_up: Node3D
var _scott_mask: Node3D
var _scott_regulator: Node3D
var _scott_x3_overlay: Node3D
var _helmet_shells: Dictionary = {}         # Unused on V17 hero firefighter; kept empty for legacy fallback only
var _helmet_rank_mats: Dictionary = {}      # Cached rank-tinted StandardMaterial3D per (rank, surface) on V17 Cairns 1044
var _sib_pfr_gear: Node = null

# --- Granular Garment Visibility Flags (for 5-stage transitions!) ---
var _show_bunker_legs: bool = true
var _show_bunker_coat: bool = true
var _show_nomex_down: bool = true
var _show_nomex_up: bool = false
var _show_scba: bool = true
var _show_helmet: bool = true
var _show_mask: bool = false
var _show_regulator: bool = false

# --- Animation State ---
var _anim_mode: int = AnimMode.NONE
var _anim_t: float = 0.0
var _anim_dur: float = 1.0
var _last_stage_idx: int = -1
var _boot_step_l_fired: bool = false
var _hold_o_t: float = 0.0
var _hold_o_fired: bool = false

# --- Smoke / Breathing / Audio State ---
var _in_smoke: bool = false
var _cough_cd: float = 0.35
var _cough_active_t: float = 0.0
var _cough_flip: bool = false
var _breath_t: float = 0.0
var _breath_phase: int = 0
var _vibralert_t: float = 0.0

var _sfx_pool: Array[AudioStreamPlayer] = []
var _sfx_idx: int = 0
var _breath_player: AudioStreamPlayer
var _wav_cloth: AudioStreamWAV
var _wav_buckle: AudioStreamWAV
var _wav_boot_thud: AudioStreamWAV
var _wav_scba_thump: AudioStreamWAV
var _wav_helmet_seat: AudioStreamWAV
var _wav_pass_chirp: AudioStreamWAV
var _wav_reg_click_hiss: AudioStreamWAV
var _wav_breath_in: AudioStreamWAV
var _wav_breath_out: AudioStreamWAV
var _wav_vibralert: AudioStreamWAV
var _wav_cough_a: AudioStreamWAV
var _wav_cough_b: AudioStreamWAV


func _ready() -> void:
	name = "TurnoutDonningController"
	# Run AFTER PlayerController._process() (priority 0) so our dressing/mask-up joint poses layer smoothly on top!
	process_priority = 50


func setup(player_ref: PlayerController, wd: WorldData, audio_ref: SimAudioManager = null) -> void:
	_player = player_ref
	_world_data = wd
	_audio_mgr = audio_ref
	if wd:
		_z0 = wd.st9_z0
	process_priority = 50
	if _player:
		_player.turnout_ctrl = self      # The burn model reads get_thermal_protection() from here

	if not _is_setup:
		_is_setup = true
		_setup_audio_players()
		_bake_procedural_audio()
		if pass_audio == null:
			pass_audio = PassAndScbaAudio.new()
			add_child(pass_audio)

	if _player:
		if _player.character == null:
			if not _player.ready.is_connected(_on_player_ready):
				_player.ready.connect(_on_player_ready, CONNECT_ONE_SHOT)
		else:
			_bind_character()

	set_helmet_rank(helmet_rank)
	set_turnouts_immediate(is_in_turnouts)


func _on_player_ready() -> void:
	_bind_character()
	set_helmet_rank(helmet_rank)
	set_turnouts_immediate(is_in_turnouts)


func _bind_character() -> void:
	if _player == null or _player.character == null:
		return
	_character = _player.character
	if _character.joints.is_empty():
		_character._load_model()
	_mount_wearables_on_character()


# =============================================================================
# PUBLIC API — TURNOUTS, HELMET RANKS, ON-AIR MASK-UP & SMOKE EXPOSURE
# =============================================================================

func toggle_turnouts() -> void:
	if is_animating:
		return
	if is_in_turnouts:
		_start_anim(AnimMode.DOFF_TURNOUTS, DOFF_DURATION)
	else:
		_start_anim(AnimMode.DON_TURNOUTS, DON_DURATION)


func set_turnouts_immediate(in_turnouts: bool) -> void:
	_anim_mode = AnimMode.NONE
	_anim_t = 0.0
	donning_progress = 0.0
	is_animating = false
	_last_stage_idx = -1
	is_in_turnouts = in_turnouts
	if not in_turnouts and is_on_air:
		is_on_air = false
		on_air_state_changed.emit(false)
	_show_bunker_legs = in_turnouts
	_show_bunker_coat = in_turnouts
	_show_nomex_down = in_turnouts and not is_on_air
	_show_nomex_up = in_turnouts and is_on_air
	_show_scba = in_turnouts
	_show_helmet = in_turnouts
	_show_mask = in_turnouts and is_on_air
	_show_regulator = in_turnouts and is_on_air
	_reset_helmet_transform()
	_apply_wearables()
	_sync_gear_state_and_weight()
	current_stage_text = "PF&R Full Turnout Gear" if in_turnouts else "PF&R Station Uniform"
	turnout_state_changed.emit(in_turnouts)


func set_helmet_rank(rank: String) -> void:
	var norm := rank.to_lower().strip_edges()
	if norm == "yellow" or norm == "ff":
		norm = "firefighter"
	elif norm == "red" or norm == "captain" or norm == "capt":
		norm = "officer"
	elif norm == "white" or norm == "c4" or norm == "battalion":
		norm = "chief"
	if norm not in RANK_ORDER:
		norm = "firefighter"
	helmet_rank = norm
	_apply_helmet_rank_visual()
	helmet_rank_changed.emit(helmet_rank)


func cycle_helmet_rank() -> String:
	var idx := RANK_ORDER.find(helmet_rank)
	var next_rank: String = RANK_ORDER[(idx + 1) % RANK_ORDER.size()]
	set_helmet_rank(next_rank)
	_play_sfx(_wav_helmet_seat if _wav_helmet_seat != null else _wav_buckle, -9.5, 1.05)
	_trigger_tactile_feedback(0.16, Vector3.DOWN, 0.14, 0.08, 0.06)
	var rlbl: String = RANK_LABELS.get(helmet_rank, "YELLOW")
	current_stage_text = "Cairns 1044 Leather Helmet: %s" % rlbl
	donning_feedback.emit("helmet_rank", current_stage_text, 1.0, gear_weight_lb)
	return helmet_rank


func toggle_on_air() -> void:
	if is_animating:
		return
	if not is_in_turnouts:
		current_stage_text = "Don Full Turnouts [B] before going On Air!"
		donning_stage_changed.emit(current_stage_text)
		return
	if not is_on_air and air_psi <= 0.5:
		current_stage_text = "SCBA BOTTLE EMPTY — Swap Fresh 3M Scott 4500 PSI Bottle at Chief C4!"
		donning_stage_changed.emit(current_stage_text)
		_play_sfx(_wav_vibralert, -8.0, 1.0)
		return
	if is_on_air:
		_start_anim(AnimMode.GO_OFF_AIR, MASK_OFF_DURATION)
	else:
		_start_anim(AnimMode.GO_ON_AIR, MASK_ON_DURATION)


func set_on_air_immediate(on_air: bool) -> void:
	if on_air and not is_in_turnouts:
		set_turnouts_immediate(true)
	_anim_mode = AnimMode.NONE
	_anim_t = 0.0
	donning_progress = 0.0
	is_animating = false
	_last_stage_idx = -1
	is_on_air = on_air and air_psi > 0.5
	_show_helmet = is_in_turnouts
	_show_mask = is_on_air
	_show_nomex_up = is_on_air
	_show_nomex_down = is_in_turnouts and not is_on_air
	_show_regulator = is_on_air
	_reset_helmet_transform()
	_apply_wearables()
	_sync_gear_state_and_weight()
	if is_on_air:
		is_coughing = false
		smoke_warning = ""
		_play_sfx(_wav_reg_click_hiss, -8.5, 1.0)
		current_stage_text = "ON AIR — 3M Scott Air-Pak (%.0f PSI)" % air_psi
	else:
		if _breath_player and _breath_player.playing:
			_breath_player.stop()
		current_stage_text = "OFF AIR — Breathing Ambient Air"
	on_air_state_changed.emit(is_on_air)


func refill_air_bottle(psi: float = AIR_MAX_PSI) -> void:
	air_psi = clampf(psi, 0.0, AIR_MAX_PSI)
	_play_sfx(_wav_reg_click_hiss, -9.5, 1.18)
	air_psi_changed.emit(air_psi)
	current_stage_text = "3M Scott 4500 PSI Cylinder Swapped (100% AIR)"
	donning_stage_changed.emit(current_stage_text)


func update_on_air_hold_input(is_o_pressed: bool, delta: float) -> float:
	## Optional Hold [O] UX helper: hold for 0.45s to toggle On/Off Air. Returns 0..1 progress.
	if is_o_pressed:
		if not _hold_o_fired:
			_hold_o_t += delta
			if _hold_o_t >= HOLD_O_TRIGGER_SEC:
				_hold_o_fired = true
				toggle_on_air()
		return clampf(_hold_o_t / HOLD_O_TRIGGER_SEC, 0.0, 1.0)
	else:
		_hold_o_t = 0.0
		_hold_o_fired = false
		return 0.0


func update_smoke_exposure(in_smoke: bool, delta: float) -> void:
	_in_smoke = in_smoke
	var protected := is_on_air and air_psi > 0.5
	if in_smoke and not protected:
		smoke_warning = "IN SMOKE — HOLD [O] TO GO ON AIR!"
		_cough_cd -= delta
		if _cough_cd <= 0.0:
			_cough_cd = randf_range(2.2, 2.9)
			_cough_active_t = 0.85
			_cough_flip = not _cough_flip
			_play_sfx(_wav_cough_a if _cough_flip else _wav_cough_b, -7.0, randf_range(0.93, 1.07))
		_cough_active_t = maxf(0.0, _cough_active_t - delta)
		is_coughing = true
	else:
		is_coughing = false
		_cough_active_t = 0.0
		_cough_cd = minf(_cough_cd, 0.45)
		if is_on_air and air_psi <= AIR_LOW_WARN_PSI:
			smoke_warning = "LOW AIR (%.0f PSI) — SWAP SCOTT BOTTLE AT CHIEF C4!" % air_psi
		else:
			smoke_warning = ""


func near_turnout_lockers(player_pos: Vector3) -> bool:
	## Floor 1 only: the 5 personalized North Wall lockers (Bay 2) or the legacy Bay 1 bank.
	if player_pos.y >= _z0 + 3.0:
		return false
	var at_north_wall := (
		player_pos.x >= -3.8 and player_pos.x <= 1.0
		and player_pos.z >= -14.0 and player_pos.z <= -10.8
	)
	var at_bay1_bank := (
		player_pos.x >= -15.5 and player_pos.x <= -3.5
		and player_pos.z >= -3.4 and player_pos.z <= -0.4
	)
	return at_north_wall or at_bay1_bank


## Canonical live gear state for player_controller physics, lockers & shift UI:
## "station_uniform" | "turnout_bunker" | "scba_on_air".
func get_gear_state() -> String:
	if is_on_air and is_in_turnouts:
		return GEAR_STATE_SCBA_ON_AIR
	if is_in_turnouts or _show_bunker_legs or _show_bunker_coat:
		return GEAR_STATE_BUNKER
	return GEAR_STATE_UNIFORM


## Live carried bunker gear + 3M Scott Air-Pak X3 Pro weight in pounds (matches PlayerController._gear_weight_frac).
func get_gear_weight_lb() -> float:
	var lb := 0.0
	if _show_bunker_legs: lb += 14.0
	if _show_bunker_coat: lb += 13.0
	if _show_nomex_down or _show_nomex_up: lb += 1.0
	if _show_helmet: lb += 4.0
	if _show_mask: lb += 1.5
	if _show_scba: lb += 31.5
	return lb


func get_gear_weight_frac() -> float:
	return clampf(get_gear_weight_lb() / BUNKER_GEAR_FULL_LB, 0.0, 1.0)


func _sync_gear_state_and_weight() -> void:
	var prev_state := gear_state
	gear_weight_lb = get_gear_weight_lb()
	gear_state = get_gear_state()
	if _player != null and is_instance_valid(_player):
		_player.gear_weight_lb = gear_weight_lb
	if gear_state != prev_state:
		gear_state_changed.emit(gear_state, gear_weight_lb)


func _resolve_pfr_gear_sibling() -> void:
	if is_instance_valid(_sib_pfr_gear):
		return
	var par := get_parent()
	if par == null:
		return
	var pg: Variant = par.get("pfr_gear")
	if pg is Node and is_instance_valid(pg):
		_sib_pfr_gear = pg as Node
		return
	var by_name := par.get_node_or_null("PFR_Station9_Gear")
	if by_name != null:
		_sib_pfr_gear = by_name


func get_prompt_for_player(player_pos: Vector3) -> String:
	if smoke_warning != "":
		return smoke_warning
	if is_animating and current_stage_text != "":
		var pct := int(round(donning_progress * 100.0))
		return "%s  [%d%% · %.0f lb]" % [current_stage_text, pct, gear_weight_lb]
	if near_turnout_lockers(player_pos):
		_resolve_pfr_gear_sibling()
		var rlbl: String = RANK_LABELS.get(helmet_rank, "YELLOW")
		var locker_tag := ""
		if is_instance_valid(_sib_pfr_gear) and _sib_pfr_gear.has_method("get_nearest_turnout_locker"):
			var near_lk: Dictionary = _sib_pfr_gear.call("get_nearest_turnout_locker", player_pos, 2.8)
			if not near_lk.is_empty():
				locker_tag = " (%s)" % String(near_lk.get("name", ""))
		if is_in_turnouts:
			var air_tag := "Hold [O] Off Air (%.0f PSI)" % air_psi if is_on_air else "Hold [O] Go On Air"
			return "[E / B] Stow Turnouts -> Station Uniform%s  |  [Shift+B] Cairns 1044: %s  |  %s" % [locker_tag, rlbl, air_tag]
		return "[E / B] Don Full PF&R Turnout Gear%s (+63.5 lb)  |  [Shift+B] Cairns 1044: %s" % [locker_tag, rlbl]
	return ""


func get_status_dict() -> Dictionary:
	return {
		"in_turnouts": is_in_turnouts,
		"is_animating": is_animating,
		"gear_state": gear_state,
		"gear_weight_lb": gear_weight_lb,
		"gear_weight_frac": get_gear_weight_frac(),
		"donning_progress": donning_progress,
		"helmet_rank": helmet_rank,
		"helmet_label": RANK_LABELS.get(helmet_rank, "YELLOW"),
		"is_on_air": is_on_air,
		"air_psi": air_psi,
		"air_pct": clampf(air_psi / AIR_MAX_PSI, 0.0, 1.0),
		"is_coughing": is_coughing,
		"smoke_warning": smoke_warning,
		"stage_text": current_stage_text,
	}


## What is worn right now, garment by garment, so a half-finished donning protects exactly as far as it got.
## `coverage` is the share of the body behind NFPA 1971 gear (0.90 = everything but the facepiece, 1.0 = sealed on air).
## `tpp_cal_cm2` is the thermal protective performance of the composite over the covered part (NFPA 1971 minimum: 35).
func get_thermal_protection() -> Dictionary:
	var cov := 0.0
	if _show_bunker_legs: cov += 0.35                            # Bunker pants and boots
	if _show_bunker_coat: cov += 0.41                            # Coat and gloves
	if _show_nomex_down or _show_nomex_up: cov += 0.08
	if _show_helmet: cov += 0.06
	if _show_mask: cov += 0.10
	var label := "STATION UNIFORM"
	if cov >= 0.99:
		label = "FULL TURNOUTS - ON AIR"
	elif cov >= 0.89:
		label = "FULL TURNOUTS"
	elif cov > 0.01:
		label = "PARTIAL TURNOUTS"
	var w_lb := get_gear_weight_lb()
	return {"coverage": cov, "tpp_cal_cm2": 35.0 if _show_bunker_coat or _show_bunker_legs else 0.0, "label": label,
		"gear_state": get_gear_state(), "gear_weight_lb": w_lb, "gear_weight_frac": clampf(w_lb / BUNKER_GEAR_FULL_LB, 0.0, 1.0),
		"pants": _show_bunker_legs, "coat": _show_bunker_coat, "gloves": _show_bunker_coat, "hood": _show_nomex_down or _show_nomex_up,
		"helmet": _show_helmet, "scba": _show_scba, "facepiece": _show_mask}


## Firefighter down: emergency tone at once, and the PASS goes to full alarm when the pack is in use.
func on_player_incapacitated() -> void:
	if pass_audio:
		pass_audio.play_mayday_emergency_tone()
	trigger_manual_pass_panic()


func on_player_revived() -> void:
	reset_pass_alarm()


# =============================================================================
# V15F — BREATH-BY-BREATH PHYSIOLOGY, NFPA 1982 P.A.S.S. & WORKLOAD METRICS
# =============================================================================

func set_workload_metrics(
		exertion_01: float,
		temp_c: float = 22.0,
		carrying_victim: bool = false,
		tool_impulse: float = 0.0,
		is_moving: bool = false,
		high_stress: bool = false) -> void:
	## Live physiology inputs: firefighter workload, ambient heat, burden & motion.
	## Smooth inertia is applied each frame in _update_physiology().
	var e := clampf(exertion_01, 0.0, 1.0)
	if carrying_victim:
		e = maxf(e, 0.55)
	if temp_c > 100.0:
		e = clampf(e + 0.15 * clampf((temp_c - 100.0) / 200.0, 0.0, 1.0), 0.0, 1.0)
	if tool_impulse > 0.01:
		e = clampf(e + 0.18 * clampf(tool_impulse, 0.0, 1.5) / 1.5, 0.0, 1.0)
	if high_stress:
		e = clampf(e + 0.12, 0.0, 1.0)
	_workload_target_exertion = e
	_workload_temp_c = temp_c
	_workload_carrying_victim = carrying_victim
	_workload_tool_impulse = tool_impulse
	_workload_is_moving = is_moving
	_workload_high_stress = high_stress
	_workload_is_moving_manual_set = true


func reset_pass_alarm() -> void:
	## Explicitly reset PASS back to ARMED (while On Air) or OFF (otherwise).
	pass_motionless_sec = 0.0
	_pass_blink_t = 0.0
	if is_on_air:
		_set_pass_state(PassState.ARMED)
	else:
		_set_pass_state(PassState.OFF)


func trigger_manual_pass_panic() -> void:
	## Manual red panic-button activation -> immediate FULL ALARM.
	if not is_on_air:
		return
	_set_pass_state(PassState.FULL_ALARM)


func get_scba_pass_telemetry() -> Dictionary:
	return {
		"on_air": is_on_air,
		"air_psi": air_psi,
		"air_frac": clampf(air_psi / AIR_MAX_PSI, 0.0, 1.0),
		"breath_rate_bpm": breath_rate_bpm,
		"heart_rate_bpm": heart_rate_bpm,
		"exertion_01": current_exertion,
		"exhale_fog_pulse": exhale_fog_pulse,
		"pass_state": pass_state,
		"pass_state_name": _pass_state_name(pass_state),
		"pass_motionless_sec": pass_motionless_sec,
		"vibralert_active": is_on_air and air_psi <= AIR_LOW_WARN_PSI,
		"pass_led_color": pass_led_color,
		"pass_led_energy": pass_led_energy,
	}


static func _pass_state_name(st: int) -> String:
	match st:
		PassState.OFF: return "OFF"
		PassState.ARMED: return "ARMED"
		PassState.PRE_ALARM: return "PRE_ALARM"
		PassState.FULL_ALARM: return "FULL_ALARM"
	return "OFF"


# =============================================================================
# PER-FRAME UPDATE & DETERMINISTIC STEPPER
# =============================================================================

func _process(delta: float) -> void:
	step_animation(clampf(delta, 0.0001, 0.05))


func step_animation(delta: float) -> void:
	## Advances donning/doffing/mask-up animation, SCBA air consumption & breathing audio.
	if _is_setup and _character != null:
		# Keep first-person camera clear of torso/helmet/mask wearables
		_sync_first_person_occlusion()

	# Smooth physiology inertia runs every frame (even off air, to recover heart rate!)
	_update_physiology(delta)

	# Decay the exhale fog pulse smoothly
	if exhale_fog_pulse > 0.0:
		exhale_fog_pulse = maxf(0.0, exhale_fog_pulse - delta * 1.35)

	if is_on_air and _anim_mode == AnimMode.NONE:
		_update_on_air_consumption(delta)
		_update_pass_state(delta)
		_update_pass_led_visual(delta)
	else:
		# Off air: PASS is OFF, LED dimmed
		if pass_state != PassState.OFF:
			_set_pass_state(PassState.OFF)
		pass_led_energy = 0.0
		pass_motionless_sec = 0.0
		_push_led_to_character()

	if _anim_mode == AnimMode.NONE:
		return

	_anim_t += delta
	donning_progress = clampf(_anim_t / maxf(_anim_dur, 0.01), 0.0, 1.0)
	var done := _anim_t >= _anim_dur

	match _anim_mode:
		AnimMode.DON_TURNOUTS:
			_step_don_turnouts(_anim_t)
		AnimMode.DOFF_TURNOUTS:
			_step_doff_turnouts(_anim_t)
		AnimMode.GO_ON_AIR:
			_step_go_on_air(_anim_t)
		AnimMode.GO_OFF_AIR:
			_step_go_off_air(_anim_t)

	if done:
		_finish_current_anim()


func _start_anim(mode: int, dur: float) -> void:
	_anim_mode = mode
	_anim_t = 0.0
	_anim_dur = dur
	donning_progress = 0.0
	_last_stage_idx = -1
	_boot_step_l_fired = false
	is_animating = true


func _finish_current_anim() -> void:
	var finished_mode := _anim_mode
	_anim_mode = AnimMode.NONE
	donning_progress = 0.0
	is_animating = false
	_last_stage_idx = -1
	_boot_step_l_fired = false
	_reset_helmet_transform()

	match finished_mode:
		AnimMode.DON_TURNOUTS:
			is_in_turnouts = true
			_show_bunker_legs = true
			_show_bunker_coat = true
			_show_nomex_down = true
			_show_nomex_up = false
			_show_scba = true
			_show_helmet = true
			_show_mask = false
			_show_regulator = false
			_apply_wearables()
			_sync_gear_state_and_weight()
			current_stage_text = "PF&R Turnouts Ready (%.1f lb) — Hold [O] to Go On Air" % gear_weight_lb
			donning_stage_changed.emit(current_stage_text)
			donning_feedback.emit("don_complete", current_stage_text, 1.0, gear_weight_lb)
			turnout_state_changed.emit(true)
		AnimMode.DOFF_TURNOUTS:
			is_in_turnouts = false
			if is_on_air:
				is_on_air = false
				on_air_state_changed.emit(false)
			_show_bunker_legs = false
			_show_bunker_coat = false
			_show_nomex_down = false
			_show_nomex_up = false
			_show_scba = false
			_show_helmet = false
			_show_mask = false
			_show_regulator = false
			_apply_wearables()
			_sync_gear_state_and_weight()
			current_stage_text = "PF&R Station Uniform Equipped (0 lb)"
			donning_stage_changed.emit(current_stage_text)
			donning_feedback.emit("doff_complete", current_stage_text, 1.0, gear_weight_lb)
			turnout_state_changed.emit(false)
		AnimMode.GO_ON_AIR:
			is_on_air = true
			_show_helmet = true
			_show_mask = true
			_show_nomex_up = true
			_show_nomex_down = false
			_show_regulator = true
			_apply_wearables()
			_sync_gear_state_and_weight()
			_breath_t = 0.25
			_breath_phase = 0
			is_coughing = false
			smoke_warning = ""
			current_stage_text = "ON AIR — 3M Scott Air-Pak (%.0f PSI · %.1f lb)" % [air_psi, gear_weight_lb]
			donning_stage_changed.emit(current_stage_text)
			donning_feedback.emit("on_air_complete", current_stage_text, 1.0, gear_weight_lb)
			on_air_state_changed.emit(true)
		AnimMode.GO_OFF_AIR:
			is_on_air = false
			_show_helmet = is_in_turnouts
			_show_mask = false
			_show_nomex_up = false
			_show_nomex_down = is_in_turnouts
			_show_regulator = false
			_apply_wearables()
			_sync_gear_state_and_weight()
			if _breath_player and _breath_player.playing:
				_breath_player.stop()
			current_stage_text = "OFF AIR — Scott AV-3000 HT Stowed (%.1f lb)" % gear_weight_lb
			donning_stage_changed.emit(current_stage_text)
			donning_feedback.emit("off_air_complete", current_stage_text, 1.0, gear_weight_lb)
			on_air_state_changed.emit(false)


func _stage_id_for_index(idx: int) -> String:
	match idx:
		1: return "don_boots_pants"
		2: return "don_hood"
		3: return "don_coat"
		4: return "don_scba"
		5: return "don_helmet"
		11: return "doff_helmet"
		12: return "doff_scba"
		13: return "doff_coat"
		14: return "doff_boots_pants"
		21: return "on_air_helmet_off"
		22: return "on_air_mask"
		23: return "on_air_hood"
		24: return "on_air_helmet_on"
		25: return "on_air_regulator"
		31: return "off_air_regulator"
		32: return "off_air_hood"
		33: return "off_air_mask"
		34: return "off_air_helmet_on"
	return "stage_%d" % idx


func _trigger_tactile_feedback(strength: float, dir: Vector3 = Vector3.DOWN, joy_weak: float = 0.0, joy_strong: float = 0.0, joy_dur: float = 0.08) -> void:
	## Subtle camera weight-settle punch + optional gamepad haptic pulse when stepping into boots,
	## snapping turnout coat, hoisting the 31.5-lb Scott SCBA, or seating the Cairns 1044 helmet.
	if _player != null and is_instance_valid(_player) and _player.is_active and _player.has_method("apply_tool_impact_feedback"):
		_player.apply_tool_impact_feedback(clampf(strength, 0.0, 0.55), dir)
	if (joy_weak > 0.0 or joy_strong > 0.0) and not Input.get_connected_joypads().is_empty():
		Input.start_joy_vibration(int(Input.get_connected_joypads()[0]), clampf(joy_weak, 0.0, 1.0), clampf(joy_strong, 0.0, 1.0), clampf(joy_dur, 0.02, 0.25))


func _emit_stage(idx: int, text: String, wav: AudioStreamWAV = null, vol_db: float = -9.0, pitch: float = 1.0) -> void:
	if idx == _last_stage_idx:
		return
	_last_stage_idx = idx
	current_stage_text = text
	donning_stage_changed.emit(text)
	donning_feedback.emit(_stage_id_for_index(idx), text, donning_progress, gear_weight_lb)
	if wav:
		_play_sfx(wav, vol_db, pitch)


# =============================================================================
# 5-STAGE ANIMATED TURNOUT DONNING (4.2s) & REVERSE DOFFING (2.2s)
# =============================================================================

func _step_don_turnouts(t: float) -> void:
	var w := _envelope(t, DON_DURATION, 0.16, 0.20)
	if t < 1.0:
		# STAGE 1 (0.0-1.0s): Stepping Into Bunker Boots & Pants + Pulling Suspenders
		_emit_stage(1, "Stage 1/5: Stepping Into Bunker Boots & Pants (+14 lb)", _wav_cloth, -8.5, 0.95)
		if t >= 0.18 and not _boot_step_l_fired:
			_boot_step_l_fired = true
			_play_sfx(_wav_boot_thud, -8.0, 0.95)
			_trigger_tactile_feedback(0.18, Vector3.DOWN, 0.18, 0.10, 0.07)
		if t >= 0.45 and not _show_bunker_legs:
			_show_bunker_legs = true
			_apply_wearables()
			_play_sfx(_wav_boot_thud, -7.5, 1.05)
			_play_sfx(_wav_cloth, -9.5, 1.08)
			_trigger_tactile_feedback(0.22, Vector3.DOWN, 0.22, 0.14, 0.08)
			donning_feedback.emit("don_boots_pants", current_stage_text, donning_progress, gear_weight_lb)
		var u := t / 1.0
		# Step left knee up (0.0..0.38), step right knee up (0.38..0.74), pull suspenders up (0.74..1.0)
		var l_lift := sin(clampf(u / 0.38, 0.0, 1.0) * PI)
		var r_lift := sin(clampf((u - 0.36) / 0.38, 0.0, 1.0) * PI)
		var pull := sin(clampf((u - 0.68) / 0.32, 0.0, 1.0) * PI)
		_blend_pose(w, {
			"pelvis_shift": Vector3((l_lift - r_lift) * 0.055, -0.04 * (l_lift + r_lift) - 0.06 * pull, 0.0),
			"spine_eul": Vector3(-0.18 * (l_lift + r_lift) - 0.12 * pull, 0.0, (r_lift - l_lift) * 0.10),
			"chest_eul": Vector3(-0.14 * (l_lift + r_lift) + 0.10 * pull, 0.0, 0.0),
			"hip_l": Vector3(0.95 * l_lift, 0.0, 0.06 * l_lift),
			"knee_l": Vector3(-1.35 * l_lift, 0.0, 0.0),
			"hip_r": Vector3(0.95 * r_lift, 0.0, -0.06 * r_lift),
			"knee_r": Vector3(-1.35 * r_lift, 0.0, 0.0),
			"sh_l": Vector3(0.55 + 0.65 * pull, 0.15, -0.22 - 0.15 * pull),
			"el_l": Vector3(0.95 + 0.65 * pull, 0.0, 0.0),
			"sh_r": Vector3(0.55 + 0.65 * pull, -0.15, 0.22 + 0.15 * pull),
			"el_r": Vector3(0.95 + 0.65 * pull, 0.0, 0.0),
		})
	elif t < 1.7:
		# STAGE 2 (1.0-1.7s): Pulling On Nomex Flash Hood (BEFORE COAT!)
		_emit_stage(2, "Stage 2/5: Pulling On Nomex Flash Hood (+1 lb)", _wav_cloth, -9.0, 1.15)
		if t >= 1.25 and not _show_nomex_down:
			_show_nomex_down = true
			_apply_wearables()
			_trigger_tactile_feedback(0.12, Vector3.UP, 0.10, 0.04, 0.05)
			donning_feedback.emit("don_hood", current_stage_text, donning_progress, gear_weight_lb)
		var u := (t - 1.0) / 0.7
		var arch := sin(u * PI)
		_blend_pose(w, {
			"neck_eul": Vector3(-0.16 * arch, 0.0, 0.0),
			"head_eul": Vector3(-0.20 * arch, 0.0, 0.0),
			"sh_l": Vector3(1.85 * arch + 0.45 * (1.0 - arch), 0.35 * arch, -0.35 * arch),
			"el_l": Vector3(1.65 * arch + 0.50 * (1.0 - arch), 0.0, 0.0),
			"sh_r": Vector3(1.85 * arch + 0.45 * (1.0 - arch), -0.35 * arch, 0.35 * arch),
			"el_r": Vector3(1.65 * arch + 0.50 * (1.0 - arch), 0.0, 0.0),
		})
	elif t < 2.7:
		# STAGE 3 (1.7-2.7s): Swinging On Turnout Coat + Snapping Storm Flap
		_emit_stage(3, "Stage 3/5: Swinging On PBI Gold Turnout Coat & Gloves (+13 lb)", _wav_cloth, -7.5, 0.88)
		if t >= 2.15 and not _show_bunker_coat:
			_show_bunker_coat = true
			_apply_wearables()
			_play_sfx(_wav_buckle, -8.5, 0.96)
			_trigger_tactile_feedback(0.24, Vector3(0.0, 0.0, 1.0), 0.20, 0.12, 0.08)
			donning_feedback.emit("don_coat", current_stage_text, donning_progress, gear_weight_lb)
		var u := (t - 1.7) / 1.0
		var swing := sin(clampf(u / 0.58, 0.0, 1.0) * PI)
		var snap := sin(clampf((u - 0.55) / 0.45, 0.0, 1.0) * PI)
		_blend_pose(w, {
			"spine_eul": Vector3(0.08 * swing - 0.06 * snap, 0.24 * swing, 0.0),
			"chest_eul": Vector3(0.10 * swing - 0.08 * snap, -0.32 * swing, 0.0),
			"sh_l": Vector3(-0.35 * swing + 0.95 * snap, 0.25 * snap, -1.25 * swing - 0.22 * snap),
			"el_l": Vector3(0.45 * swing + 1.45 * snap, 0.0, 0.0),
			"sh_r": Vector3(1.15 * swing + 0.95 * snap, -0.25 * snap, 1.15 * swing + 0.22 * snap),
			"el_r": Vector3(0.65 * swing + 1.45 * snap, 0.0, 0.0),
		})
	elif t < 3.5:
		# STAGE 4 (2.7-3.5s): Hoisting 3M Scott Air-Pak X3 Pro SCBA (+ Scott PASS Chirp!)
		_emit_stage(4, "Stage 4/5: Hoisting 3M Scott X3 Pro SCBA (+31.5 lb · PASS Chirp)", _wav_pass_chirp, -8.0, 1.0)
		if t >= 3.05 and not _show_scba:
			_show_scba = true
			_apply_wearables()
			_play_sfx(_wav_scba_thump, -7.2, 1.0)
			_trigger_tactile_feedback(0.38, Vector3.DOWN, 0.30, 0.36, 0.13)
			donning_feedback.emit("don_scba", current_stage_text, donning_progress, gear_weight_lb)
		var u := (t - 2.7) / 0.8
		var hoist := sin(u * PI)
		_blend_pose(w, {
			"pelvis_shift": Vector3(0.0, -0.055 * hoist, 0.0),
			"spine_eul": Vector3(-0.22 * hoist, 0.0, 0.0),
			"chest_eul": Vector3(-0.18 * hoist, 0.0, 0.0),
			"sh_l": Vector3(1.55 * hoist, 0.20 * hoist, -0.68 * hoist),
			"el_l": Vector3(1.30 * hoist, 0.0, 0.0),
			"sh_r": Vector3(1.65 * hoist, -0.25 * hoist, 0.68 * hoist),
			"el_r": Vector3(1.35 * hoist, 0.0, 0.0),
		})
	else:
		# STAGE 5 (3.5-4.2s): Seating V17 Cairns 1044 Leather Helmet
		var rlbl: String = RANK_LABELS.get(helmet_rank, "YELLOW")
		_emit_stage(5, "Stage 5/5: Seating Cairns 1044 Leather Helmet — %s (+4 lb)" % rlbl, _wav_helmet_seat, -8.0, 1.06)
		if t >= 3.75 and not _show_helmet:
			_show_helmet = true
			_apply_wearables()
			_play_sfx(_wav_buckle, -9.0, 1.12)
			_trigger_tactile_feedback(0.24, Vector3.DOWN, 0.18, 0.12, 0.08)
			donning_feedback.emit("don_helmet", current_stage_text, donning_progress, gear_weight_lb)
		var u := clampf((t - 3.5) / 0.7, 0.0, 1.0)
		var lift := sin(u * PI)
		_blend_pose(w, {
			"head_eul": Vector3(-0.10 * lift, 0.0, 0.0),
			"sh_l": Vector3(2.15 * lift, 0.25 * lift, -0.45 * lift),
			"el_l": Vector3(1.45 * lift, 0.0, 0.0),
			"sh_r": Vector3(2.15 * lift, -0.25 * lift, 0.45 * lift),
			"el_r": Vector3(1.45 * lift, 0.0, 0.0),
		})


func _step_doff_turnouts(t: float) -> void:
	var w := _envelope(t, DOFF_DURATION, 0.12, 0.16)
	if t < 0.45:
		_emit_stage(11, "Doffing 1/4: Removing Cairns 1044 Leather Helmet (-4 lb)", _wav_helmet_seat, -9.5, 0.90)
		if t >= 0.22 and _show_helmet:
			_show_helmet = false
			_show_mask = false
			_show_regulator = false
			_show_nomex_up = false
			if is_on_air:
				is_on_air = false
				if _breath_player and _breath_player.playing:
					_breath_player.stop()
				on_air_state_changed.emit(false)
			_apply_wearables()
			_trigger_tactile_feedback(0.16, Vector3.UP, 0.14, 0.06, 0.06)
			donning_feedback.emit("doff_helmet", current_stage_text, donning_progress, gear_weight_lb)
		var u := sin((t / 0.45) * PI)
		_blend_pose(w, {
			"sh_l": Vector3(2.05 * u, 0.20 * u, -0.40 * u),
			"el_l": Vector3(1.35 * u, 0.0, 0.0),
			"sh_r": Vector3(2.05 * u, -0.20 * u, 0.40 * u),
			"el_r": Vector3(1.35 * u, 0.0, 0.0),
		})
	elif t < 1.00:
		_emit_stage(12, "Doffing 2/4: Unstrapping 3M Scott SCBA Pack (-31.5 lb)", _wav_scba_thump, -8.5, 0.88)
		if t >= 0.72 and _show_scba:
			_show_scba = false
			_apply_wearables()
			_trigger_tactile_feedback(0.28, Vector3.UP, 0.22, 0.18, 0.09)
			donning_feedback.emit("doff_scba", current_stage_text, donning_progress, gear_weight_lb)
		var u := sin(((t - 0.45) / 0.55) * PI)
		_blend_pose(w, {
			"spine_eul": Vector3(-0.18 * u, 0.0, 0.0),
			"sh_l": Vector3(1.35 * u, 0.15 * u, -0.65 * u),
			"el_l": Vector3(1.20 * u, 0.0, 0.0),
			"sh_r": Vector3(1.35 * u, -0.15 * u, 0.65 * u),
			"el_r": Vector3(1.20 * u, 0.0, 0.0),
		})
	elif t < 1.60:
		_emit_stage(13, "Doffing 3/4: Shedding Turnout Coat & Nomex Hood (-14 lb)", _wav_cloth, -8.5, 1.04)
		if t >= 1.28 and (_show_bunker_coat or _show_nomex_down):
			_show_bunker_coat = false
			_show_nomex_down = false
			_apply_wearables()
			_trigger_tactile_feedback(0.16, Vector3(0.0, 0.0, -1.0), 0.14, 0.06, 0.06)
			donning_feedback.emit("doff_coat", current_stage_text, donning_progress, gear_weight_lb)
		var u := sin(((t - 1.00) / 0.60) * PI)
		_blend_pose(w, {
			"chest_eul": Vector3(0.08 * u, 0.22 * u, 0.0),
			"sh_l": Vector3(0.65 * u, 0.25 * u, -1.10 * u),
			"el_l": Vector3(0.90 * u, 0.0, 0.0),
			"sh_r": Vector3(0.65 * u, -0.25 * u, 1.10 * u),
			"el_r": Vector3(0.90 * u, 0.0, 0.0),
		})
	else:
		_emit_stage(14, "Doffing 4/4: Stepping Out of Bunker Boots & Pants -> Station Uniform (0 lb)", _wav_boot_thud, -9.0, 0.92)
		if t >= 1.88 and _show_bunker_legs:
			_show_bunker_legs = false
			_apply_wearables()
			_play_sfx(_wav_cloth, -9.5, 0.94)
			_trigger_tactile_feedback(0.16, Vector3.UP, 0.14, 0.06, 0.06)
			donning_feedback.emit("doff_boots_pants", current_stage_text, donning_progress, gear_weight_lb)
		var u := clampf((t - 1.60) / 0.60, 0.0, 1.0)
		var l_lift := sin(clampf(u / 0.5, 0.0, 1.0) * PI)
		var r_lift := sin(clampf((u - 0.45) / 0.55, 0.0, 1.0) * PI)
		_blend_pose(w, {
			"hip_l": Vector3(0.75 * l_lift, 0.0, 0.0),
			"knee_l": Vector3(-1.10 * l_lift, 0.0, 0.0),
			"hip_r": Vector3(0.75 * r_lift, 0.0, 0.0),
			"knee_r": Vector3(-1.10 * r_lift, 0.0, 0.0),
		})


# =============================================================================
# 5-STEP "GOING ON AIR" 3M SCOTT SCBA MASK-UP (3.6s) & REVERSE OFF-AIR (2.4s)
# =============================================================================

func _step_go_on_air(t: float) -> void:
	var w := _envelope(t, MASK_ON_DURATION, 0.14, 0.18)
	if t < 0.65:
		# STEP 1 (0.0-0.65s): Take Leather Cairns Helmet OFF (left hand lifts helmet to left hip/side!)
		_emit_stage(21, "On Air 1/5: Lifting Cairns 1044 Leather Helmet to Hip", _wav_helmet_seat, -9.0, 0.96)
		var u := clampf(t / 0.65, 0.0, 1.0)
		var reach := sin(clampf(u / 0.45, 0.0, 1.0) * PI * 0.5)
		var lower := smoothstep(0.38, 1.0, u)
		_blend_pose(w, {
			"head_eul": Vector3(0.08 * reach * (1.0 - lower), 0.12 * lower, 0.0),
			"sh_l": Vector3(lerpf(2.20 * reach, 0.32, lower), 0.15 * reach, lerpf(-0.42 * reach, -0.34, lower)),
			"el_l": Vector3(lerpf(1.45 * reach, 0.72, lower), 0.0, 0.0),
			"sh_r": Vector3(0.35 * lower, -0.10, 0.16),
			"el_r": Vector3(0.55 * lower, 0.0, 0.0),
		})
		_position_helmet_in_transit(lower)
	elif t < 1.45:
		# STEP 2 (0.65-1.45s): Place 3M Scott AV-3000 HT Full-Facepiece Mask onto Face!
		_emit_stage(22, "On Air 2/5: Sealing 3M Scott AV-3000 HT Facepiece (+1.5 lb)", _wav_cloth, -8.5, 1.12)
		if t >= 0.95 and not _show_mask:
			_show_mask = true
			_apply_wearables()
			_play_sfx(_wav_buckle, -10.0, 1.15)
			_trigger_tactile_feedback(0.18, Vector3(0.0, 0.0, 1.0), 0.16, 0.10, 0.07)
			donning_feedback.emit("on_air_mask", current_stage_text, donning_progress, gear_weight_lb)
		var u := (t - 0.65) / 0.80
		var pull := sin(u * PI)
		_blend_pose(w, {
			"head_eul": Vector3(-0.14 * pull, 0.0, 0.0),
			"sh_l": Vector3(1.55 * pull + 0.35 * (1.0 - pull), 0.32 * pull, -0.34),
			"el_l": Vector3(1.75 * pull + 0.65 * (1.0 - pull), 0.0, 0.0),
			"sh_r": Vector3(1.65 * pull + 0.35 * (1.0 - pull), -0.32 * pull, 0.34),
			"el_r": Vector3(1.75 * pull + 0.65 * (1.0 - pull), 0.0, 0.0),
		})
		_position_helmet_in_transit(1.0)
	elif t < 2.25:
		# STEP 3 (1.45-2.25s): Pull Nomex Flash Hood Snugly Up Over Mask Perimeter & Neck!
		_emit_stage(23, "On Air 3/5: Securing Nomex Flash Hood Over Mask Seal", _wav_cloth, -8.0, 1.05)
		if t >= 1.75 and not _show_nomex_up:
			_show_nomex_down = false
			_show_nomex_up = true
			_apply_wearables()
			_trigger_tactile_feedback(0.14, Vector3.UP, 0.12, 0.06, 0.06)
			donning_feedback.emit("on_air_hood", current_stage_text, donning_progress, gear_weight_lb)
		var u := (t - 1.45) / 0.80
		var pull := sin(u * PI)
		_blend_pose(w, {
			"neck_eul": Vector3(-0.12 * pull, 0.0, 0.0),
			"head_eul": Vector3(-0.18 * pull, 0.0, 0.0),
			"sh_l": Vector3(2.05 * pull + 0.35 * (1.0 - pull), 0.28 * pull, -0.40 * pull),
			"el_l": Vector3(1.65 * pull + 0.65 * (1.0 - pull), 0.0, 0.0),
			"sh_r": Vector3(2.05 * pull + 0.35 * (1.0 - pull), -0.28 * pull, 0.40 * pull),
			"el_r": Vector3(1.65 * pull + 0.65 * (1.0 - pull), 0.0, 0.0),
		})
		_position_helmet_in_transit(1.0)
	elif t < 2.95:
		# STEP 4 (2.25-2.95s): Place Leather Cairns Helmet BACK ON Head!
		_emit_stage(24, "On Air 4/5: Seating Cairns 1044 Leather Helmet", _wav_helmet_seat, -8.0, 1.08)
		var u := clampf((t - 2.25) / 0.70, 0.0, 1.0)
		var seat := smoothstep(0.0, 0.82, u)
		var lift := sin(u * PI)
		_blend_pose(w, {
			"head_eul": Vector3(-0.08 * lift, 0.0, 0.0),
			"sh_l": Vector3(lerpf(0.45, 2.20, lift), 0.22 * lift, -0.42 * lift),
			"el_l": Vector3(lerpf(0.70, 1.45, lift), 0.0, 0.0),
			"sh_r": Vector3(1.85 * lift, -0.22 * lift, 0.38 * lift),
			"el_r": Vector3(1.35 * lift, 0.0, 0.0),
		})
		_position_helmet_in_transit(1.0 - seat)
	else:
		# STEP 5 (2.95-3.60s): Click 3M Scott EZ-Flo+ Regulator Onto Mask -> CLICK + HISS!
		_emit_stage(25, "On Air 5/5: Clicking Scott EZ-Flo+ Regulator On Air (CLICK + HISS)", _wav_reg_click_hiss, -7.5, 1.0)
		_reset_helmet_transform()
		if t >= 3.20 and not _show_regulator:
			_show_regulator = true
			_apply_wearables()
			_trigger_tactile_feedback(0.28, Vector3(0.0, 0.0, -1.0), 0.26, 0.22, 0.11)
			donning_feedback.emit("on_air_regulator", current_stage_text, donning_progress, gear_weight_lb)
		var u := clampf((t - 2.95) / 0.65, 0.0, 1.0)
		var click := sin(u * PI)
		_blend_pose(w, {
			"head_eul": Vector3(-0.10 * click, 0.08 * click, 0.0),
			"sh_r": Vector3(1.48 * click, -0.48 * click, 0.22 * click),
			"el_r": Vector3(1.92 * click, 0.0, 0.0),
			"sh_l": Vector3(0.45 * click, 0.15 * click, -0.18),
			"el_l": Vector3(0.75 * click, 0.0, 0.0),
		})


func _step_go_off_air(t: float) -> void:
	var w := _envelope(t, MASK_OFF_DURATION, 0.12, 0.16)
	if t < 0.55:
		_emit_stage(31, "Off Air 1/4: Unclipping Scott EZ-Flo+ Regulator", _wav_reg_click_hiss, -8.5, 0.88)
		if t >= 0.26 and _show_regulator:
			_show_regulator = false
			_apply_wearables()
			_trigger_tactile_feedback(0.18, Vector3(0.0, 0.0, 1.0), 0.14, 0.08, 0.07)
			donning_feedback.emit("off_air_regulator", current_stage_text, donning_progress, gear_weight_lb)
		var u := sin((t / 0.55) * PI)
		_blend_pose(w, {
			"sh_r": Vector3(1.45 * u, -0.45 * u, 0.22 * u),
			"el_r": Vector3(1.85 * u, 0.0, 0.0),
		})
	elif t < 1.15:
		_emit_stage(32, "Off Air 2/4: Lifting Cairns 1044 Helmet & Pulling Nomex Hood Down", _wav_cloth, -8.5, 0.98)
		var u := clampf((t - 0.55) / 0.60, 0.0, 1.0)
		if u >= 0.55 and _show_nomex_up:
			_show_nomex_up = false
			_show_nomex_down = true
			_apply_wearables()
			donning_feedback.emit("off_air_hood", current_stage_text, donning_progress, gear_weight_lb)
		_position_helmet_in_transit(smoothstep(0.0, 0.55, u))
		var arch := sin(u * PI)
		_blend_pose(w, {
			"sh_l": Vector3(1.85 * arch + 0.35, 0.20, -0.38),
			"el_l": Vector3(1.40 * arch + 0.60, 0.0, 0.0),
			"sh_r": Vector3(1.85 * arch, -0.25, 0.35),
			"el_r": Vector3(1.45 * arch, 0.0, 0.0),
		})
	elif t < 1.75:
		_emit_stage(33, "Off Air 3/4: Removing 3M Scott AV-3000 HT Mask (-1.5 lb)", _wav_cloth, -9.0, 1.08)
		var u := (t - 1.15) / 0.60
		if u >= 0.48 and _show_mask:
			_show_mask = false
			_apply_wearables()
			_trigger_tactile_feedback(0.14, Vector3(0.0, 0.0, -1.0), 0.12, 0.05, 0.06)
			donning_feedback.emit("off_air_mask", current_stage_text, donning_progress, gear_weight_lb)
		_position_helmet_in_transit(1.0)
		var pull := sin(u * PI)
		_blend_pose(w, {
			"sh_r": Vector3(1.55 * pull, -0.30 * pull, 0.30),
			"el_r": Vector3(1.65 * pull, 0.0, 0.0),
		})
	else:
		_emit_stage(34, "Off Air 4/4: Seating Cairns 1044 Leather Helmet", _wav_helmet_seat, -8.5, 1.04)
		var u := clampf((t - 1.75) / 0.65, 0.0, 1.0)
		var seat := smoothstep(0.0, 0.85, u)
		_position_helmet_in_transit(1.0 - seat)
		var lift := sin(u * PI)
		_blend_pose(w, {
			"sh_l": Vector3(2.05 * lift, 0.20 * lift, -0.40 * lift),
			"el_l": Vector3(1.40 * lift, 0.0, 0.0),
		})


func _position_helmet_in_transit(hip_frac: float) -> void:
	## Smoothly transitions the Cairns helmet from head crown (0.0) to tucked at left hip/side (1.0).
	if _character == null or _character.Helmet == null or _character.Pelvis == null:
		return
	var f := clampf(hip_frac, 0.0, 1.0)
	if f <= 0.001:
		_reset_helmet_transform()
		return
	var head := _character.Head
	if head == null:
		return
	var rest_global := head.global_transform * Transform3D(Basis.IDENTITY, _helmet_rest_pos)
	# Tucked securely at left hip/side (-X left side of Pelvis, tilted naturally outward!)
	var hip_basis := Basis.from_euler(Vector3(0.35, 0.45, -1.25))
	var hip_global := _character.Pelvis.global_transform * Transform3D(hip_basis, Vector3(-0.30, -0.02, -0.08))
	var cur := rest_global.interpolate_with(hip_global, f)
	_character.Helmet.global_transform = cur


func _reset_helmet_transform() -> void:
	if _character and _character.Helmet:
		_character.Helmet.position = _helmet_rest_pos
		_character.Helmet.quaternion = Quaternion.IDENTITY


func _blend_pose(weight: float, p: Dictionary) -> void:
	if _character == null or weight <= 0.001:
		return
	var w := clampf(weight, 0.0, 1.0)
	if p.has("pelvis_shift") and _character.Pelvis:
		_character.Pelvis.position += (p["pelvis_shift"] as Vector3) * w
	if p.has("spine_eul") and _character.Spine:
		_character.Spine.quaternion = _character.Spine.quaternion.slerp(Quaternion.from_euler(p["spine_eul"]), w)
	if p.has("chest_eul") and _character.Chest:
		_character.Chest.quaternion = _character.Chest.quaternion.slerp(Quaternion.from_euler(p["chest_eul"]), w)
	if p.has("neck_eul") and _character.Neck:
		_character.Neck.quaternion = _character.Neck.quaternion.slerp(Quaternion.from_euler(p["neck_eul"]), w)
	if p.has("head_eul") and _character.Head:
		_character.Head.quaternion = _character.Head.quaternion.slerp(Quaternion.from_euler(p["head_eul"]), w)
	if p.has("hip_l") and _character.HipL:
		_character.HipL.quaternion = _character.HipL.quaternion.slerp(Quaternion.from_euler(p["hip_l"]), w)
	if p.has("knee_l") and _character.KneeL:
		_character.KneeL.quaternion = _character.KneeL.quaternion.slerp(Quaternion.from_euler(p["knee_l"]), w)
	if p.has("hip_r") and _character.HipR:
		_character.HipR.quaternion = _character.HipR.quaternion.slerp(Quaternion.from_euler(p["hip_r"]), w)
	if p.has("knee_r") and _character.KneeR:
		_character.KneeR.quaternion = _character.KneeR.quaternion.slerp(Quaternion.from_euler(p["knee_r"]), w)
	if p.has("sh_l") and _character.ShoulderL:
		_character.ShoulderL.quaternion = _character.ShoulderL.quaternion.slerp(Quaternion.from_euler(p["sh_l"]), w)
	if p.has("el_l") and _character.ElbowL:
		_character.ElbowL.quaternion = _character.ElbowL.quaternion.slerp(Quaternion.from_euler(p["el_l"]), w)
	if p.has("sh_r") and _character.ShoulderR:
		_character.ShoulderR.quaternion = _character.ShoulderR.quaternion.slerp(Quaternion.from_euler(p["sh_r"]), w)
	if p.has("el_r") and _character.ElbowR:
		_character.ElbowR.quaternion = _character.ElbowR.quaternion.slerp(Quaternion.from_euler(p["el_r"]), w)


static func _envelope(t: float, dur: float, fade_in: float, fade_out: float) -> float:
	var a := smoothstep(0.0, maxf(fade_in, 0.01), t)
	var b := 1.0 - smoothstep(maxf(0.0, dur - fade_out), dur, t)
	return clampf(a * b, 0.0, 1.0)


# =============================================================================
# ON-AIR PSI DEPLETION, SCBA BREATHING LOOP & VIBRALERT LOW-AIR ALARM
# =============================================================================

func _update_on_air_consumption(delta: float) -> void:
	if air_psi <= 0.0:
		_on_air_starvation()
		return

	# ---- Breath-by-breath cycle ----
	var cycle_len: float = 60.0 / maxf(breath_rate_bpm, 1.0)
	_last_breath_cycle_len = cycle_len
	_breath_cycle_t += delta
	if _breath_cycle_t >= cycle_len:
		_breath_cycle_t -= cycle_len
	var inhale_end := cycle_len * BREATH_INHALE_FRAC
	var want_inhaling := _breath_cycle_t < inhale_end

	if want_inhaling and not _breath_is_inhaling:
		# ---- Start INHALE: drop PSI by one full breath's worth & play audio ----
		_breath_is_inhaling = true
		var psi_per_breath: float = lerpf(REST_PSI_PER_BREATH, MAX_PSI_PER_BREATH, current_exertion)
		var prev_psi := air_psi
		air_psi = maxf(0.0, air_psi - psi_per_breath)
		_pending_inhale_psi_drop = prev_psi - air_psi
		var low_air: bool = air_psi <= AIR_LOW_WARN_PSI
		if pass_audio:
			pass_audio.play_scba_inhale(current_exertion, low_air)
		# Legacy inhale fallback (kept so existing UI reacts)
		_play_breath(_wav_breath_in, lerpf(-15.0, -9.0, current_exertion))
		air_psi_changed.emit(air_psi)
		breath_event.emit("inhale", _pending_inhale_psi_drop, breath_rate_bpm, current_exertion)
		# Vibralert pulses once per inhale when <= 33%
		if low_air:
			var severity: float = clampf(1.0 - (air_psi / AIR_LOW_WARN_PSI), 0.0, 1.0)
			if pass_audio:
				pass_audio.play_vibralert_pulse(severity)
			_play_sfx(_wav_vibralert, lerpf(-12.0, -6.0, severity), 1.0)
		if air_psi <= 0.0:
			_on_air_starvation()
			return
	elif not want_inhaling and _breath_is_inhaling:
		# ---- Start EXHALE: PSI holds flat, trigger mask-fog pulse & audio ----
		_breath_is_inhaling = false
		exhale_fog_pulse = clampf(0.35 + 0.55 * current_exertion, 0.0, 1.0)
		if pass_audio:
			pass_audio.play_scba_exhale(current_exertion)
		_play_breath(_wav_breath_out, lerpf(-16.0, -11.0, current_exertion))
		breath_event.emit("exhale", 0.0, breath_rate_bpm, current_exertion)


func _on_air_starvation() -> void:
	is_on_air = false
	_show_regulator = false
	_apply_wearables()
	if _breath_player and _breath_player.playing:
		_breath_player.stop()
	if pass_audio:
		pass_audio.play_air_starvation_gasp()
		pass_audio.set_pass_alarm_mode(PassAndScbaAudio.MODE_OFF)
	current_stage_text = "SCBA AIR DEPLETED (0 PSI) — Swap Bottle at Chief C4!"
	donning_stage_changed.emit(current_stage_text)
	on_air_state_changed.emit(false)
	_set_pass_state(PassState.OFF)


func _update_physiology(delta: float) -> void:
	# Smoothly approach target exertion with asymmetric inertia (ramps up faster than down)
	var target := _workload_target_exertion if is_on_air else 0.0
	var k: float = 0.55 if target > current_exertion else 0.22
	current_exertion = lerpf(current_exertion, target, clampf(k * delta, 0.0, 1.0))
	# Breath rate & heart rate track exertion with gentle lag
	var target_bpm: float = lerpf(REST_BPM, MAX_BPM, current_exertion)
	var target_hr: float = lerpf(REST_HR_BPM, MAX_HR_BPM, current_exertion)
	breath_rate_bpm = lerpf(breath_rate_bpm, target_bpm, clampf(0.85 * delta, 0.0, 1.0))
	heart_rate_bpm = lerpf(heart_rate_bpm, target_hr, clampf(0.60 * delta, 0.0, 1.0))


func _detect_motion() -> bool:
	# Manual override wins when set via set_workload_metrics()
	if _workload_is_moving_manual_set:
		return _workload_is_moving
	# Fallback: inspect player velocity / look delta
	if _player == null:
		return false
	var moved := false
	var vel_node: Variant = _player.get("velocity")
	if vel_node is Vector3:
		if (vel_node as Vector3).length() > PASS_MOTION_VEL_THRESHOLD:
			moved = true
	if _character != null and _character.Head:
		var eul := _character.Head.quaternion.get_euler()
		if absf(eul.x - _last_head_pitch) > PASS_LOOK_DELTA_THRESHOLD \
				or absf(eul.y - _last_head_yaw) > PASS_LOOK_DELTA_THRESHOLD:
			moved = true
		_last_head_pitch = eul.x
		_last_head_yaw = eul.y
	return moved


func _update_pass_state(delta: float) -> void:
	var moving := _detect_motion()
	match pass_state:
		PassState.OFF:
			# Newly on-air: arm PASS, play arm chirp
			_set_pass_state(PassState.ARMED)
			pass_motionless_sec = 0.0
			if pass_audio:
				pass_audio.play_pass_arm_chirp()
		PassState.ARMED:
			if moving:
				pass_motionless_sec = 0.0
			else:
				pass_motionless_sec += delta
				if pass_motionless_sec >= PASS_PRE_ALARM_SEC:
					_set_pass_state(PassState.PRE_ALARM)
		PassState.PRE_ALARM:
			if moving:
				# Any movement resets immediately back to ARMED
				pass_motionless_sec = 0.0
				_set_pass_state(PassState.ARMED)
				if pass_audio:
					pass_audio.play_pass_motion_reset_chirp()
			else:
				pass_motionless_sec += delta
				if pass_motionless_sec >= PASS_FULL_ALARM_SEC:
					_set_pass_state(PassState.FULL_ALARM)
		PassState.FULL_ALARM:
			# Full alarm does NOT auto-clear on jiggle; only reset_pass_alarm / coming off air
			pass_motionless_sec += delta


func _set_pass_state(new_state: int) -> void:
	if new_state == pass_state:
		return
	var was_full := pass_state == PassState.FULL_ALARM
	var was_armed_or_pre := pass_state == PassState.ARMED or pass_state == PassState.PRE_ALARM
	pass_state = new_state
	if pass_audio:
		match new_state:
			PassState.OFF:
				pass_audio.set_pass_alarm_mode(PassAndScbaAudio.MODE_OFF)
				if was_armed_or_pre:
					pass_audio.play_pass_disarm_chirp()
			PassState.ARMED:
				pass_audio.set_pass_alarm_mode(PassAndScbaAudio.MODE_ARMED)
			PassState.PRE_ALARM:
				pass_audio.set_pass_alarm_mode(PassAndScbaAudio.MODE_PRE_ALARM)
			PassState.FULL_ALARM:
				pass_audio.set_pass_alarm_mode(PassAndScbaAudio.MODE_FULL_ALARM)
	pass_state_changed.emit(_pass_state_name(new_state), new_state)
	if new_state == PassState.FULL_ALARM and not was_full:
		var pos := Vector3.ZERO
		if _player != null:
			var p: Variant = _player.get("global_position")
			if p is Vector3:
				pos = p as Vector3
		pass_full_alarm_triggered.emit(pos)


func _update_pass_led_visual(delta: float) -> void:
	_pass_blink_t += delta
	match pass_state:
		PassState.ARMED:
			# Green @ 1 Hz slow blink
			var blink: float = 0.5 + 0.5 * sin(TAU * 1.0 * _pass_blink_t)
			pass_led_color = Color(0.12, 1.0, 0.38)
			pass_led_energy = lerpf(0.3, 1.2, blink)
		PassState.PRE_ALARM:
			# Alternating amber/red @ 3 Hz
			var phase: float = sin(TAU * 3.0 * _pass_blink_t)
			if phase >= 0.0:
				pass_led_color = Color(1.0, 0.72, 0.08)
			else:
				pass_led_color = Color(1.0, 0.18, 0.08)
			pass_led_energy = lerpf(1.0, 3.0, 0.5 + 0.5 * absf(phase))
		PassState.FULL_ALARM:
			# Alternating crimson/amber @ 6 Hz, HDR brightness
			var phase: float = sin(TAU * 6.0 * _pass_blink_t)
			if phase >= 0.0:
				pass_led_color = Color(1.0, 0.04, 0.04)
			else:
				pass_led_color = Color(1.0, 0.65, 0.0)
			pass_led_energy = 5.5
		_:
			pass_led_color = Color(0.1, 0.95, 0.35)
			pass_led_energy = 0.0
	_push_led_to_character()


func _push_led_to_character() -> void:
	if _character and _character.has_method("set_pass_led_visual"):
		_character.call("set_pass_led_visual", pass_state, pass_led_color, pass_led_energy)


# =============================================================================
# WEARABLE GLB LOADING & CHARACTER RIG MOUNTING
# =============================================================================

func _load_glb_scene(path: String) -> Node3D:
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


func _extract_mesh_node(root: Node, target_name: String) -> Node3D:
	if root == null:
		return null
	var n := root.find_child(target_name, true, false) as Node3D
	if n == null:
		return null
	if n.get_parent():
		n.get_parent().remove_child(n)
	n.owner = null
	for c in n.find_children("*", "", true, false):
		c.owner = null
	n.transform = Transform3D.IDENTITY
	return n


func _mount_wearables_on_character() -> void:
	if _character == null:
		return

	# Cache original turnout meshes on hero_firefighter_pfr.glb joints
	for jname: String in LEG_JOINTS + TORSO_ARM_JOINTS:
		var jn := _character.joints.get(jname) as MeshInstance3D
		if jn and jn.mesh:
			_turnout_meshes[jname] = jn.mesh

	# Cache Neck (bare skin vs baked black hood) and Head (with vs without helmet chinstrap)
	var neck_mi := _character.Neck as MeshInstance3D
	if neck_mi and neck_mi.mesh:
		_neck_mesh_orig = neck_mi.mesh
		_neck_mesh_bare = _filter_mesh_surfaces(neck_mi.mesh, ["FF_Aramid_Black"])

	var head_mi := _character.Head as MeshInstance3D
	if head_mi and head_mi.mesh:
		_head_mesh_orig = head_mi.mesh
		_head_mesh_no_strap = _filter_mesh_surfaces(head_mi.mesh, ["FF_Aramid_Black", "FF_Black_Polymer"])

	if _character.Helmet:
		_helmet_rest_pos = _character.Helmet.position
		if _character.Helmet is MeshInstance3D:
			_helmet_mesh_orig = (_character.Helmet as MeshInstance3D).mesh

	# 1. Mount PF&R Station Uniform Kit onto exact matching joints
	var uni_scene := _load_glb_scene(UNIFORM_GLB)
	if uni_scene:
		for uni_name: String in UNIFORM_MAP:
			var jname: String = UNIFORM_MAP[uni_name]
			var joint := _character.joints.get(jname) as Node3D
			var piece := _extract_mesh_node(uni_scene, uni_name)
			if joint and piece:
				joint.add_child(piece)
				_uniform_nodes[jname] = piece
		uni_scene.queue_free()

	# 2. Mount Uniform Radio Sling, Nomex Hoods, Scott AV-3000 HT Mask, EZ-Flo+ Regulator & Scott X3 Pro Overlay
	# Note: Keep the V17 sculpted Cairns 1044 leather helmet & APX 8000XE turnout chest from hero_firefighter_pfr.glb
	# intact — rank colors (Yellow/Red/White) tint FF_Helmet_Leather directly in _apply_helmet_rank_visual().
	var gear_scene := _load_glb_scene(GEAR_GLB)
	if gear_scene:
		_radio_sling_uniform = _mount_piece(gear_scene, "Radio_Sling_Uniform", _character.Chest)
		_nomex_hood_down = _mount_piece(gear_scene, "Nomex_Hood_Down", _character.Neck)
		_nomex_hood_up = _mount_piece(gear_scene, "Nomex_Hood_Up", _character.Head)
		_scott_mask = _mount_piece(gear_scene, "Scott_AV3000_Mask", _character.Head)
		_scott_regulator = _mount_piece(gear_scene, "Scott_EZFlo_Regulator", _character.Head)
		_scott_x3_overlay = _mount_piece(gear_scene, "Scott_X3Pro_Overlay", _character.SCBA_Pack)
		gear_scene.queue_free()


func _mount_piece(scene: Node, piece_name: String, parent_joint: Node3D) -> Node3D:
	if parent_joint == null:
		return null
	var piece := _extract_mesh_node(scene, piece_name)
	if piece:
		_disable_shadow_casting(piece)
		parent_joint.add_child(piece)
	return piece


func _disable_shadow_casting(node: Node) -> void:
	if node is GeometryInstance3D:
		(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in node.get_children():
		_disable_shadow_casting(c)


func _filter_mesh_surfaces(src: Mesh, excluded_mat_names: Array[String]) -> ArrayMesh:
	var out := ArrayMesh.new()
	for s in range(src.get_surface_count()):
		var mat := src.surface_get_material(s)
		var mname := mat.resource_name if mat else ""
		var skip := false
		for ex in excluded_mat_names:
			if ex in mname:
				skip = true
				break
		if skip:
			continue
		var arrays := src.surface_get_arrays(s)
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		out.surface_set_material(out.get_surface_count() - 1, mat)
	return out if out.get_surface_count() > 0 else null


func _apply_wearables() -> void:
	if _character == null:
		return

	# 1. Legs & Boots (Bunker Pants vs Station Duty Pants & Boots)
	for jname in LEG_JOINTS:
		var jn := _character.joints.get(jname) as MeshInstance3D
		if jn and _turnout_meshes.has(jname):
			jn.mesh = _turnout_meshes[jname] if _show_bunker_legs else null
		var un := _uniform_nodes.get(jname) as Node3D
		if un:
			un.visible = not _show_bunker_legs

	# 2. Torso & Arms (Turnout Coat vs PF&R Navy Button-Up Duty Shirt + Badges)
	for jname in TORSO_ARM_JOINTS:
		var jn := _character.joints.get(jname) as MeshInstance3D
		if jn and _turnout_meshes.has(jname):
			jn.mesh = _turnout_meshes[jname] if _show_bunker_coat else null
		var un := _uniform_nodes.get(jname) as Node3D
		if un:
			un.visible = not _show_bunker_coat

	# 3. Bare Skin Neck (cleanly replaces old baked black ring so cream Nomex hood or open uniform shirt shines!)
	var neck_mi := _character.Neck as MeshInstance3D
	if neck_mi and _neck_mesh_bare:
		neck_mi.mesh = _neck_mesh_bare

	# 4. Head chinstrap only shown when wearing leather Cairns helmet!
	var head_mi := _character.Head as MeshInstance3D
	if head_mi and _head_mesh_orig and _head_mesh_no_strap:
		head_mi.mesh = _head_mesh_orig if _show_helmet else _head_mesh_no_strap

	# 5. Crossbody Saddle-Leather Radio Sling (snug on uniform, outer fit on turnout coat!)
	if _radio_sling_uniform:
		_radio_sling_uniform.visible = not _show_bunker_coat
	if _radio_sling_turnout:
		_radio_sling_turnout.visible = _show_bunker_coat and _show_scba

	# 6. Cream Nomex Flash Hood (Down around neck BEFORE coat, Up over head & mask when On Air!)
	if _nomex_hood_down:
		_nomex_hood_down.visible = _show_nomex_down
	if _nomex_hood_up:
		_nomex_hood_up.visible = _show_nomex_up

	# 7. 3M Scott Air-Pak X3 Pro SCBA Pack
	if _character.SCBA_Pack:
		_character.SCBA_Pack.visible = _show_scba and not bool(_character.get("_fp_view"))
	if _scott_x3_overlay:
		_scott_x3_overlay.visible = _show_scba

	# 8. 3M Scott AV-3000 HT Facepiece Mask & EZ-Flo+ Regulator
	if _scott_mask:
		_scott_mask.visible = _show_mask
	if _scott_regulator:
		_scott_regulator.visible = _show_regulator

	# 9. V17 Sculpted Cairns 1044 Leather Helmet (Yellow / Red / White rank tint on FF_Helmet_Leather)
	if _character.Helmet:
		_character.Helmet.visible = _show_helmet
	_apply_helmet_rank_visual()
	_sync_gear_state_and_weight()


func _apply_helmet_rank_visual() -> void:
	if _character == null or _character.Helmet == null:
		return
	var col: Color = RANK_COLORS.get(helmet_rank, Color(0.95, 0.78, 0.14))
	if _character.Helmet is MeshInstance3D:
		var hmi := _character.Helmet as MeshInstance3D
		# Preserve V17 sculpted Cairns 1044 leather helmet mesh if somehow cleared
		if hmi.mesh == null and _helmet_mesh_orig != null:
			hmi.mesh = _helmet_mesh_orig
		if hmi.mesh:
			var tinted := false
			for s in range(hmi.mesh.get_surface_count()):
				var smat := hmi.mesh.surface_get_material(s)
				if smat and "FF_Helmet_Leather" in smat.resource_name:
					var cache_key := "%s_%d" % [helmet_rank, s]
					var rank_mat: StandardMaterial3D = _helmet_rank_mats.get(cache_key, null)
					if rank_mat == null:
						var dup := smat.duplicate() as StandardMaterial3D
						if dup:
							dup.resource_name = "Cairns1044_%s_%d" % [helmet_rank, s]
							if helmet_rank == "firefighter":
								# Keep authentic hand-tooled weathered yellow Cairns leather albedo_texture
								# without double-multiplying yellow x yellow into brown!
								dup.albedo_color = Color(1.0, 1.0, 1.0)
								dup.clearcoat_enabled = true
								dup.clearcoat = 0.72
								dup.clearcoat_roughness = 0.18
							else:
								# Clear baked yellow albedo_texture so Officer Red and Battalion Chief White
								# read razor-clean while preserving 100% of leather grain normal & ORM roughness!
								dup.albedo_texture = null
								dup.albedo_color = col
								dup.roughness = 0.28
								dup.metallic = 0.06
								dup.clearcoat_enabled = true
								dup.clearcoat = 0.85
								dup.clearcoat_roughness = 0.14
							rank_mat = dup
							_helmet_rank_mats[cache_key] = rank_mat
					if rank_mat != null:
						hmi.set_surface_override_material(s, rank_mat)
						tinted = true
			if tinted:
				return
	var matched := false
	for rkey: String in _helmet_shells:
		var node := _helmet_shells[rkey] as Node3D
		if is_instance_valid(node):
			node.visible = (rkey == helmet_rank)
			if rkey == helmet_rank:
				matched = true
	# Fallback mannequin support (if hero GLBs weren't loaded)
	if not matched:
		for c in _character.Helmet.find_children("*", "MeshInstance3D", true, false):
			var mi := c as MeshInstance3D
			var mat := StandardMaterial3D.new()
			mat.albedo_color = col
			mat.roughness = 0.25
			mi.material_override = mat


func _sync_first_person_occlusion() -> void:
	var fp := bool(_character.get("_fp_view"))
	if _character.SCBA_Pack:
		_character.SCBA_Pack.visible = _show_scba and not fp
	for n: Node3D in [_uniform_nodes.get("Chest"), _uniform_nodes.get("Spine"),
			_radio_sling_uniform, _radio_sling_turnout]:
		if is_instance_valid(n):
			if n is MeshInstance3D:
				(n as MeshInstance3D).layers = 0 if fp else 1
			for c in n.find_children("*", "MeshInstance3D", true, false):
				(c as MeshInstance3D).layers = 0 if fp else 1


# =============================================================================
# PROCEDURAL PCM AUDIO (Cloth Rustle, Buckles, Scott PASS Chirp, EZ-Flo+ Click/Hiss,
# Rhythmic SCBA Breathing, Low-Air Vibralert & Realistic Smoke Cough Bursts!)
# =============================================================================

func _setup_audio_players() -> void:
	for i in range(4):
		var sp := AudioStreamPlayer.new()
		sp.name = "Donning_SFX_%d" % i
		add_child(sp)
		_sfx_pool.append(sp)
	_breath_player = AudioStreamPlayer.new()
	_breath_player.name = "Scott_SCBA_Breathing"
	add_child(_breath_player)


func _play_sfx(wav: AudioStreamWAV, vol_db: float = -9.0, pitch: float = 1.0) -> void:
	if wav == null or _sfx_pool.is_empty():
		return
	var p := _sfx_pool[_sfx_idx]
	_sfx_idx = (_sfx_idx + 1) % _sfx_pool.size()
	if not p.is_inside_tree():
		return
	p.stream = wav
	p.volume_db = vol_db
	p.pitch_scale = pitch
	p.play()


func _play_breath(wav: AudioStreamWAV, vol_db: float) -> void:
	if wav == null or _breath_player == null or not _breath_player.is_inside_tree():
		return
	_breath_player.stream = wav
	_breath_player.volume_db = vol_db
	_breath_player.pitch_scale = randf_range(0.96, 1.04)
	_breath_player.play()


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


func _bake_procedural_audio() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 11042026

	# 1. Heavy PBI/Nomex cloth rustle (340ms band-passed noise)
	var n_cl := int(SR_SFX * 0.34)
	var s_cl := PackedFloat32Array(); s_cl.resize(n_cl)
	var lp := 0.0; var hp := 0.0
	for i in range(n_cl):
		var t := float(i) / float(SR_SFX)
		var env := sin(minf(1.0, t / 0.06) * PI * 0.5) * exp(-t * 6.5)
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.24
		hp += (lp - hp) * 0.06
		s_cl[i] = (lp - hp) * env * 1.15
	_wav_cloth = _make_wav(s_cl)

	# 2. Metallic brass buckle / chinstrap snap (90ms)
	var n_bk := int(SR_SFX * 0.09)
	var s_bk := PackedFloat32Array(); s_bk.resize(n_bk)
	for i in range(n_bk):
		var t := float(i) / float(SR_SFX)
		var env := exp(-t * 58.0)
		s_bk[i] = (sin(TAU * 1950.0 * t) * 0.45 + sin(TAU * 3680.0 * t) * 0.30 + rng.randf_range(-0.25, 0.25)) * env * 0.72
	_wav_buckle = _make_wav(s_bk)

	# 2b. Heavy rubber bunker-boot heel stomp thud (140ms: 82 Hz sub-thump + rubber scuff)
	var n_bt := int(SR_SFX * 0.14)
	var s_bt := PackedFloat32Array(); s_bt.resize(n_bt)
	lp = 0.0
	for i in range(n_bt):
		var t := float(i) / float(SR_SFX)
		var env := sin(minf(1.0, t / 0.008) * PI * 0.5) * exp(-t * 28.0)
		var thump := sin(TAU * (112.0 - 44.0 * minf(1.0, t * 9.0)) * t) * 0.72
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.18
		s_bt[i] = clampf((thump + lp * 0.45) * env * 0.88, -1.0, 1.0)
	_wav_boot_thud = _make_wav(s_bt)

	# 2c. 31.5-lb 3M Scott Air-Pak shoulder-harness settle thump + chest latch click (180ms)
	var n_sc := int(SR_SFX * 0.18)
	var s_sc := PackedFloat32Array(); s_sc.resize(n_sc)
	lp = 0.0
	for i in range(n_sc):
		var t := float(i) / float(SR_SFX)
		var thump_env := sin(minf(1.0, t / 0.012) * PI * 0.5) * exp(-t * 22.0)
		var thump := sin(TAU * (94.0 - 26.0 * minf(1.0, t * 7.0)) * t) * 0.65 * thump_env
		var dt_click := t - 0.075
		var click := 0.0
		if dt_click >= 0.0:
			click = (sin(TAU * 2250.0 * dt_click) * 0.50 + sin(TAU * 3950.0 * dt_click) * 0.30) * exp(-dt_click * 75.0) * 0.62
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.22
		s_sc[i] = clampf(thump + lp * 0.28 * thump_env + click, -1.0, 1.0)
	_wav_scba_thump = _make_wav(s_sc)

	# 2d. Cairns 1044 leather helmet brim seat tap + brass chinstrap snap (130ms)
	var n_hm := int(SR_SFX * 0.13)
	var s_hm := PackedFloat32Array(); s_hm.resize(n_hm)
	for i in range(n_hm):
		var t := float(i) / float(SR_SFX)
		var leather := sin(TAU * 320.0 * t) * 0.45 * exp(-t * 36.0)
		var dt_sn := t - 0.048
		var snap := 0.0
		if dt_sn >= 0.0:
			snap = (sin(TAU * 2650.0 * dt_sn) * 0.48 + sin(TAU * 4320.0 * dt_sn) * 0.28 + rng.randf_range(-0.18, 0.18)) * exp(-dt_sn * 72.0) * 0.64
		s_hm[i] = clampf(leather + snap, -1.0, 1.0)
	_wav_helmet_seat = _make_wav(s_hm)

	# 3. 3M Scott Air-Pak PASS activation twin-chirp (240ms: 2850 Hz -> 3320 Hz)
	var n_ps := int(SR_SFX * 0.24)
	var s_ps := PackedFloat32Array(); s_ps.resize(n_ps)
	for i in range(n_ps):
		var t := float(i) / float(SR_SFX)
		var active := (t < 0.085) or (t > 0.135 and t < 0.225)
		var f := 2850.0 if t < 0.11 else 3320.0
		var env := 1.0 if active else 0.0
		s_ps[i] = sin(TAU * f * t) * env * 0.36
	_wav_pass_chirp = _make_wav(s_ps)

	# 4. Scott EZ-Flo+ Regulator CLICK + Air Purge HISS (360ms)
	var n_rg := int(SR_SFX * 0.36)
	var s_rg := PackedFloat32Array(); s_rg.resize(n_rg)
	var prev_n := 0.0
	for i in range(n_rg):
		var t := float(i) / float(SR_SFX)
		var click := (sin(TAU * 2400.0 * t) * 0.6 + sin(TAU * 4200.0 * t) * 0.35) * exp(-t * 95.0)
		var n := rng.randf_range(-1.0, 1.0)
		var hiss := (n - prev_n * 0.80) * smoothstep(0.025, 0.055, t) * exp(-maxf(0.0, t - 0.05) * 9.0) * 0.55
		prev_n = n
		s_rg[i] = clampf(click * 0.70 + hiss, -1.0, 1.0)
	_wav_reg_click_hiss = _make_wav(s_rg)

	# 5. Rhythmic SCBA Inhale (950ms filtered demand-valve air rush)
	var n_in := int(SR_SFX * 0.95)
	var s_in := PackedFloat32Array(); s_in.resize(n_in)
	lp = 0.0; hp = 0.0
	for i in range(n_in):
		var t := float(i) / float(SR_SFX)
		var u := t / 0.95
		var env := sin(PI * pow(u, 0.78))
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.36
		hp += (lp - hp) * 0.11
		var valve := sin(TAU * 420.0 * t) * 0.06
		s_in[i] = ((lp - hp) * 0.85 + valve) * env * 0.62
	_wav_breath_in = _make_wav(s_in)

	# 6. Rhythmic SCBA Exhale (1050ms warm lower-pitched flutter exhaust)
	var n_ex := int(SR_SFX * 1.05)
	var s_ex := PackedFloat32Array(); s_ex.resize(n_ex)
	lp = 0.0; hp = 0.0
	for i in range(n_ex):
		var t := float(i) / float(SR_SFX)
		var u := t / 1.05
		var env := sin(PI * pow(u, 0.68)) * (0.86 + 0.14 * sin(TAU * 28.0 * t))
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.22
		hp += (lp - hp) * 0.05
		s_ex[i] = (lp - hp) * env * 0.78
	_wav_breath_out = _make_wav(s_ex)

	# 7. Scott Vibralert Low-Air Bell/Buzz Alarm (380ms)
	var n_vb := int(SR_SFX * 0.38)
	var s_vb := PackedFloat32Array(); s_vb.resize(n_vb)
	for i in range(n_vb):
		var t := float(i) / float(SR_SFX)
		var env := minf(1.0, t / 0.01) * minf(1.0, (0.38 - t) / 0.04)
		var trem := 0.55 + 0.45 * sin(TAU * 24.0 * t)
		s_vb[i] = (sin(TAU * 1620.0 * t) * 0.5 + sin(TAU * 2430.0 * t) * 0.35) * trem * env * 0.45
	_wav_vibralert = _make_wav(s_vb)

	# 8. Two Realistic Firefighter Smoke Cough Bursts (520ms & 620ms)
	_wav_cough_a = _bake_cough_wav(rng, [0.04, 0.24], 148.0)
	_wav_cough_b = _bake_cough_wav(rng, [0.03, 0.21, 0.39], 136.0)


func _bake_cough_wav(rng: RandomNumberGenerator, burst_starts: Array, base_hz: float) -> AudioStreamWAV:
	var dur := 0.62
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var lp := 0.0; var hp := 0.0
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var env := 0.0
		for bs_v in burst_starts:
			var dt: float = t - float(bs_v)
			if dt >= 0.0 and dt < 0.16:
				env = maxf(env, sin(minf(1.0, dt / 0.018) * PI * 0.5) * exp(-dt * 19.0))
		var noise_v := rng.randf_range(-1.0, 1.0)
		lp += (noise_v - lp) * 0.30
		hp += (lp - hp) * 0.06
		var glottal := sin(TAU * (base_hz - 24.0 * t) * t) * 0.42 + sin(TAU * (base_hz * 2.1) * t) * 0.22
		s[i] = ((lp - hp) * 1.15 + glottal * 0.55) * env * 0.72
	return _make_wav(s)
