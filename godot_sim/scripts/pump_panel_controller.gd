class_name PumpPanelController
extends CanvasLayer
## V11-B2 ENGINE 9 PIERCE ENFORCER 1500 GPM INTERACTIVE EXTERIOR PUMP PANEL
##
## Firefighter-authentic yet ultra-clean exterior pump operator panel:
##   - 2 Intakes: TANK-TO-PUMP (500 gal booster tank + auto +250 GPM tank fill from hydrant)
##                HYDRANT STEAMER INTAKE (65 PSI / 1,500 GPM unlimited supply when LDH connected)
##   - 4 Discharges:
##       1. PRECONNECT 1 — 200ft 1.75" (RED)    ("preconnect_1", default 1.0 open for instant quick-attack!)
##       2. PRECONNECT 2 — 200ft 1.75" (BLUE)   ("preconnect_2", default 0.0)
##       3. DISCHARGE 3  — OPEN 2.5" PORT       ("discharge_3",  default 0.0)
##       4. DISCHARGE 4  — OPEN 2.5" PORT       ("discharge_4",  default 0.0)
##   - Master Governor Pump Throttle (0–250 PSI, default 125 PSI) + Quick Presets + Realistic 180 PSI/s Sweep!
##   - Mouse-clickable & full keyboard hotkeys (1-6, Up/Down throttle, Esc/E/P close).

signal panel_toggled(is_open: bool)
signal water_source_warning(msg: String)

const TANK_CAPACITY_GAL: float = 500.0
const TANK_FILL_GPM: float = 250.0
const MAX_PUMP_PSI: float = 250.0
const MAX_PUMP_GPM: float = 1500.0
const QUICK_CHARGE_PSI: float = 125.0
const RAMP_PSI_PER_SEC: float = 180.0
const NEEDLE_SPRING_K: float = 118.0
const NEEDLE_SPRING_DAMP: float = 17.5
const PANEL_INTERACT_RADIUS_M: float = 2.6
const FALLBACK_PANEL_LOCAL_POS := Vector3(-1.10, 1.35, -1.15)
const WARNING_NO_SOURCE := "NO WATER SOURCE — OPEN TANK-TO-PUMP OR HYDRANT INTAKE!"
const SR_SFX: int = 22050


class _AnalogNeedleGauge extends Control:
	var min_val: float = 0.0
	var max_val: float = 250.0
	var value: float = 0.0
	var accent_color: Color = Color(0.28, 0.98, 0.56)
	var warn_frac: float = 0.68
	var danger_frac: float = 0.86

	func _init() -> void:
		custom_minimum_size = Vector2(96, 48)
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		var r := minf(size.x * 0.42, size.y * 0.84)
		var center := Vector2(size.x * 0.5, size.y * 0.84)
		var a0 := deg_to_rad(-200.0)
		var a1 := deg_to_rad(20.0)
		var sweep := a1 - a0
		var frac := clampf((value - min_val) / maxf(max_val - min_val, 0.001), 0.0, 1.0)

		# Recessed gauge track & color zones
		draw_arc(center, r, a0, a1, 32, Color(0.16, 0.21, 0.28, 0.95), 5.0, true)
		draw_arc(center, r, a0 + sweep * warn_frac, a0 + sweep * danger_frac, 12, Color(0.98, 0.64, 0.16, 0.35), 4.0, true)
		draw_arc(center, r, a0 + sweep * danger_frac, a1, 10, Color(0.98, 0.24, 0.20, 0.42), 4.0, true)

		# Active filled pressure arc
		if frac > 0.005:
			var col := accent_color
			if frac >= danger_frac:
				col = Color(1.0, 0.28, 0.24)
			elif frac >= warn_frac:
				col = Color(1.0, 0.68, 0.18)
			draw_arc(center, r, a0, a0 + sweep * frac, maxi(6, int(frac * 28.0)), col, 4.5, true)

		# Crisp Pierce bezel tick marks
		for i in range(9):
			var tf := float(i) / 8.0
			var ta := a0 + sweep * tf
			var dir := Vector2(cos(ta), sin(ta))
			var inner := r - (7.0 if i % 2 == 0 else 4.5)
			draw_line(center + dir * inner, center + dir * (r + 1.5), Color(0.74, 0.82, 0.92, 0.72 if i % 2 == 0 else 0.40), 1.4 if i % 2 == 0 else 1.0, true)

		# Smooth spring-damped luminous pointer needle
		var na := a0 + sweep * frac
		var ndir := Vector2(cos(na), sin(na))
		var tip := center + ndir * (r - 3.5)
		var tail := center - ndir * 5.0
		draw_line(tail, tip, Color(1.0, 0.34, 0.22, 0.98), 2.4, true)
		draw_line(center, tip, Color(1.0, 0.90, 0.72, 0.85), 1.1, true)
		draw_circle(center, 4.2, Color(0.84, 0.70, 0.34, 1.0))
		draw_circle(center, 2.0, Color(0.14, 0.16, 0.20, 1.0))

const DISCHARGE_SPECS: Array[Dictionary] = [
	{
		"id": "preconnect_1",
		"key": "3",
		"title": "PRECONNECT 1 — 200ft 1.75\" (RED)",
		"short": "PRECONN 1 (RED)",
		"color": Color(0.96, 0.24, 0.20),
		"default": 1.0,
	},
	{
		"id": "preconnect_2",
		"key": "4",
		"title": "PRECONNECT 2 — 200ft 1.75\" (BLUE)",
		"short": "PRECONN 2 (BLUE)",
		"color": Color(0.24, 0.62, 1.00),
		"default": 0.0,
	},
	{
		"id": "discharge_3",
		"key": "5",
		"title": "DISCHARGE 3 — OPEN 2.5\" PORT",
		"short": "DISCHARGE 3 (2.5\")",
		"color": Color(0.98, 0.78, 0.20),
		"default": 0.0,
	},
	{
		"id": "discharge_4",
		"key": "6",
		"title": "DISCHARGE 4 — OPEN 2.5\" PORT",
		"short": "DISCHARGE 4 (2.5\")",
		"color": Color(0.84, 0.88, 0.94),
		"default": 0.0,
	},
]

# Public Telemetry & State Contract
var is_panel_open: bool = false
var tank_gal: float = TANK_CAPACITY_GAL
var master_discharge_psi: float = 125.0
var intake_psi: float = 0.0
var total_gpm: float = 0.0

# Pump Valve & Governor Controls
var intake_tank_open: bool = true
var intake_hydrant_open: bool = false
var hydrant_supply_flowing: bool = false
var hydrant_incoming_psi: float = 65.0
var throttle_psi: float = 125.0

var discharge_levers: Dictionary = {
	"preconnect_1": 1.0,
	"preconnect_2": 0.0,
	"discharge_3": 0.0,
	"discharge_4": 0.0,
}

# References
var engine9: Engine9Controller = null
var cab_upgrade: Engine9CabUpgrade = null
var audio_mgr: SimAudioManager = null

# Internal Hydraulic Simulation State
var _discharge_psi: Dictionary = {
	"preconnect_1": 125.0,
	"preconnect_2": 0.0,
	"discharge_3": 0.0,
	"discharge_4": 0.0,
}
var _discharge_gpm: Dictionary = {
	"preconnect_1": 0.0,
	"preconnect_2": 0.0,
	"discharge_3": 0.0,
	"discharge_4": 0.0,
}
var _discharge_flow_hold: Dictionary = {
	"preconnect_1": 0.0,
	"preconnect_2": 0.0,
	"discharge_3": 0.0,
	"discharge_4": 0.0,
}
var _target_intake_psi: float = 0.0
var _target_master_psi: float = 125.0
var _is_refilling_tank: bool = false
var _last_hydraulics_frame: int = -1
var _had_source: bool = true
var _warning_cooldown: float = 0.0
var _ui_refresh_accum: float = 0.0
var _telemetry_accum: float = 0.0
var _syncing_ui: bool = false

# Smooth Spring-Damped Visual Gauge Needles & Panel Fade
var _disp_intake_psi: float = 0.0
var _vel_intake_psi: float = 0.0
var _disp_master_psi: float = 125.0
var _vel_master_psi: float = 0.0
var _disp_flow_gpm: float = 0.0
var _vel_flow_gpm: float = 0.0
var _led_pulse_t: float = 0.0
var _panel_alpha: float = 0.0

# Mechanical Detent Click Audio
var _click_player: AudioStreamPlayer = null
var _wav_detent_heavy: AudioStreamWAV = null
var _wav_detent_light: AudioStreamWAV = null

# UI Widgets
var _panel_root: Control = null
var _card: PanelContainer = null
var _btn_quick_charge: Button = null
var _lbl_quick_charge_sub: Label = null
var _gauge_intake: _AnalogNeedleGauge = null
var _gauge_master: _AnalogNeedleGauge = null
var _gauge_flow: _AnalogNeedleGauge = null
var _lbl_intake_psi: Label = null
var _lbl_intake_sub: Label = null
var _lbl_master_psi: Label = null
var _bar_master_psi: ProgressBar = null
var _lbl_tank_gal: Label = null
var _lbl_tank_sub: Label = null
var _tank_led_rects: Array[ColorRect] = []
var _lbl_flow_gpm: Label = null
var _lbl_flow_sub: Label = null
var _warning_box: PanelContainer = null
var _warning_lbl: Label = null
var _btn_intake_tank: Button = null
var _lbl_intake_tank_state: Label = null
var _led_intake_tank: Dictionary = {}
var _btn_intake_hydrant: Button = null
var _lbl_intake_hydrant_state: Label = null
var _led_intake_hydrant: Dictionary = {}
var _hydrant_card_panel: PanelContainer = null
var _discharge_ui: Dictionary = {}
var _throttle_slider: HSlider = null
var _lbl_throttle_val: Label = null
var _throttle_preset_btns: Array[Dictionary] = []


func _ready() -> void:
	name = "Engine9_PumpPanelController"
	layer = 20
	_bake_detent_audio()
	_build_ui()
	_init_steady_state()
	_refresh_ui()


func setup(engine9_ref: Engine9Controller, cab_ref: Engine9CabUpgrade = null, audio_ref: SimAudioManager = null) -> void:
	engine9 = engine9_ref
	cab_upgrade = cab_ref
	audio_mgr = audio_ref
	_init_steady_state()
	_push_3d_telemetry()
	_refresh_ui()


func _init_steady_state() -> void:
	_compute_targets()
	intake_psi = _target_intake_psi
	master_discharge_psi = _target_master_psi
	_disp_intake_psi = intake_psi
	_vel_intake_psi = 0.0
	_disp_master_psi = master_discharge_psi
	_vel_master_psi = 0.0
	_disp_flow_gpm = total_gpm
	_vel_flow_gpm = 0.0
	for d_id: String in _discharge_psi.keys():
		_discharge_psi[d_id] = master_discharge_psi * float(discharge_levers.get(d_id, 0.0))
	_had_source = _has_water_source()


# =============================================================================
# PUBLIC API CONTRACT
# =============================================================================

func get_pump_panel_world_pos() -> Vector3:
	if cab_upgrade != null and is_instance_valid(cab_upgrade) and cab_upgrade.has_method("get_pump_panel_world_pos"):
		return cab_upgrade.get_pump_panel_world_pos()
	if engine9 != null and is_instance_valid(engine9):
		if engine9.visual_pivot != null and is_instance_valid(engine9.visual_pivot) and engine9.visual_pivot.is_inside_tree():
			return engine9.visual_pivot.to_global(FALLBACK_PANEL_LOCAL_POS)
		if engine9.is_inside_tree():
			return engine9.global_transform * FALLBACK_PANEL_LOCAL_POS
		return engine9.transform * FALLBACK_PANEL_LOCAL_POS
	return FALLBACK_PANEL_LOCAL_POS


func near_pump_panel(player_pos: Vector3) -> bool:
	if engine9 == null and cab_upgrade == null:
		return false
	var panel_pos := get_pump_panel_world_pos()
	# Measure against chest height when player stands on apron, while also accepting direct panel_pos checks
	var direct_d := player_pos.distance_to(panel_pos)
	var chest_d := (player_pos + Vector3(0.0, 0.95, 0.0)).distance_to(panel_pos)
	return minf(direct_d, chest_d) <= PANEL_INTERACT_RADIUS_M


func get_prompt_for_player(player_pos: Vector3) -> String:
	if not near_pump_panel(player_pos):
		return ""
	if is_panel_open:
		return "[E / P / ESC] Close Engine 9 Pump Panel"
	var status := "%d PSI | %d GAL" % [roundi(master_discharge_psi), roundi(tank_gal)]
	if not _has_water_source():
		status += " | NO SOURCE"
	elif intake_hydrant_open and hydrant_supply_flowing:
		status += " | HYDRANT %d PSI" % roundi(intake_psi)
	return "[E] Operate Engine 9 Pump Panel (%s)" % status


func toggle_panel(force_state: int = -1) -> bool:
	var next_state := not is_panel_open
	if force_state == 0:
		next_state = false
	elif force_state == 1:
		next_state = true
	if next_state == is_panel_open:
		if _panel_root != null and not is_panel_open and _panel_alpha <= 0.01:
			_panel_root.visible = false
		return is_panel_open
	is_panel_open = next_state
	if _panel_root != null:
		if is_panel_open:
			_panel_root.visible = true
			_panel_root.mouse_filter = Control.MOUSE_FILTER_STOP
			if not is_inside_tree() or DisplayServer.get_name() == "headless":
				_panel_alpha = 1.0
				_panel_root.modulate.a = 1.0
		else:
			_panel_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
			if not is_inside_tree() or DisplayServer.get_name() == "headless":
				_panel_alpha = 0.0
				_panel_root.modulate.a = 0.0
				_panel_root.visible = false
	_play_detent(false)
	_refresh_ui()
	panel_toggled.emit(is_panel_open)
	return is_panel_open


func quick_charge_attack(close_panel: bool = true) -> Dictionary:
	## 1-Click Instant-Flow Attack Setup:
	##   - Auto-selects Hydrant Steamer if connected & flowing, otherwise Tank-to-Pump
	##   - Opens Preconnect #1 (Red 1.75") to 100% FULL
	##   - Dials Electronic Pressure Governor to 125 PSI
	##   - Primes hydraulic discharge immediately so 125 PSI attack flow is live in 1 gesture
	##   - Smoothly closes the pump panel when open so you can sprint straight back to the nozzle!
	if hydrant_supply_flowing:
		intake_hydrant_open = true
		intake_tank_open = false
	else:
		intake_tank_open = true
		intake_hydrant_open = false
	discharge_levers["preconnect_1"] = 1.0
	throttle_psi = QUICK_CHARGE_PSI
	_play_detent(true)
	_compute_targets()
	if _has_water_source():
		intake_psi = _target_intake_psi
		master_discharge_psi = _target_master_psi
		_discharge_psi["preconnect_1"] = master_discharge_psi * float(discharge_levers["preconnect_1"])
	_check_source_warning(true)
	_push_3d_telemetry()
	_refresh_ui()
	if close_panel and is_panel_open:
		toggle_panel(0)
	var src := "hydrant" if (intake_hydrant_open and hydrant_supply_flowing) else ("tank" if (intake_tank_open and tank_gal > 0.1) else "none")
	return {
		"ok": _has_water_source(),
		"source": src,
		"discharge_id": "preconnect_1",
		"master_psi": master_discharge_psi,
		"discharge_psi": float(_discharge_psi["preconnect_1"]),
		"closed_panel": close_panel,
	}


func get_displayed_master_psi() -> float:
	return _disp_master_psi


func get_displayed_intake_psi() -> float:
	return _disp_intake_psi


func step_gauge_springs(dt: float) -> void:
	## Advances smooth second-order spring-damped gauge needles (zero jumpy needle teleporting).
	var safe_dt := clampf(dt, 0.0, 0.05)
	if safe_dt <= 0.0:
		return
	var f_in := (intake_psi - _disp_intake_psi) * NEEDLE_SPRING_K - _vel_intake_psi * NEEDLE_SPRING_DAMP
	_vel_intake_psi += f_in * safe_dt
	_disp_intake_psi = clampf(_disp_intake_psi + _vel_intake_psi * safe_dt, 0.0, MAX_PUMP_PSI)

	var f_m := (master_discharge_psi - _disp_master_psi) * NEEDLE_SPRING_K - _vel_master_psi * NEEDLE_SPRING_DAMP
	_vel_master_psi += f_m * safe_dt
	_disp_master_psi = clampf(_disp_master_psi + _vel_master_psi * safe_dt, 0.0, MAX_PUMP_PSI)

	var f_g := (total_gpm - _disp_flow_gpm) * NEEDLE_SPRING_K - _vel_flow_gpm * NEEDLE_SPRING_DAMP
	_vel_flow_gpm += f_g * safe_dt
	_disp_flow_gpm = clampf(_disp_flow_gpm + _vel_flow_gpm * safe_dt, 0.0, MAX_PUMP_GPM)

	if _gauge_intake != null:
		_gauge_intake.value = _disp_intake_psi
		_gauge_intake.queue_redraw()
	if _gauge_master != null:
		_gauge_master.value = _disp_master_psi
		_gauge_master.queue_redraw()
	if _gauge_flow != null:
		_gauge_flow.value = _disp_flow_gpm
		_gauge_flow.queue_redraw()
	if _bar_master_psi != null:
		_bar_master_psi.value = _disp_master_psi


func set_hydrant_supply(flowing: bool, incoming_psi: float = 65.0) -> void:
	hydrant_supply_flowing = flowing
	hydrant_incoming_psi = clampf(incoming_psi, 0.0, 150.0) if flowing else 0.0
	_compute_targets()
	_check_source_warning(true)
	_push_3d_telemetry()
	_refresh_ui()


func set_intake(intake_id: String, is_open: bool) -> void:
	var key := intake_id.strip_edges().to_lower()
	var changed := false
	if key == "tank" or key == "tank_to_pump":
		changed = (intake_tank_open != is_open)
		intake_tank_open = is_open
	elif key == "hydrant" or key == "hydrant_steamer":
		changed = (intake_hydrant_open != is_open)
		intake_hydrant_open = is_open
	else:
		push_warning("PumpPanelController: unknown intake_id '%s'" % intake_id)
		return
	if changed:
		_play_detent(true)
	_compute_targets()
	_check_source_warning(true)
	_push_3d_telemetry()
	_refresh_ui()


func set_discharge(discharge_id: String, open_frac: float) -> void:
	if not discharge_levers.has(discharge_id):
		push_warning("PumpPanelController: unknown discharge_id '%s'" % discharge_id)
		return
	var clamped := clampf(open_frac, 0.0, 1.0)
	var changed := absf(float(discharge_levers[discharge_id]) - clamped) > 0.005
	discharge_levers[discharge_id] = clamped
	if changed:
		_play_detent(true)
	_compute_targets()
	_push_3d_telemetry()
	_refresh_ui()


func set_throttle_psi(target_psi: float) -> void:
	var clamped := clampf(target_psi, 0.0, MAX_PUMP_PSI)
	if absf(throttle_psi - clamped) >= 1.0:
		_play_detent(false)
	throttle_psi = clamped
	_compute_targets()
	_push_3d_telemetry()
	_refresh_ui()


func get_discharge_psi(discharge_id: String) -> float:
	if not _discharge_psi.has(discharge_id):
		return 0.0
	return float(_discharge_psi[discharge_id])


func get_all_discharge_pressures() -> Dictionary:
	return {
		"preconnect_1": float(_discharge_psi["preconnect_1"]),
		"preconnect_2": float(_discharge_psi["preconnect_2"]),
		"discharge_3": float(_discharge_psi["discharge_3"]),
		"discharge_4": float(_discharge_psi["discharge_4"]),
	}


func get_active_discharge_count() -> int:
	var n := 0
	for d_id: String in discharge_levers.keys():
		if float(discharge_levers[d_id]) > 0.02:
			n += 1
	return n


func step_hydraulics(dt: float) -> void:
	## Advances realistic 180 PSI/s pump pressure sweeps and hydrant tank auto-refill.
	## Safe to call from headless verification tests as well as _process().
	if dt <= 0.0:
		return
	_compute_targets()
	var ramp := RAMP_PSI_PER_SEC * dt
	intake_psi = move_toward(intake_psi, _target_intake_psi, ramp)
	master_discharge_psi = move_toward(master_discharge_psi, _target_master_psi, ramp)

	for d_id: String in _discharge_psi.keys():
		var lever := float(discharge_levers.get(d_id, 0.0))
		var target_d := master_discharge_psi * lever
		_discharge_psi[d_id] = move_toward(float(_discharge_psi[d_id]), target_d, ramp)
		var hold := float(_discharge_flow_hold[d_id])
		if hold > 0.0:
			hold = maxf(0.0, hold - dt)
			_discharge_flow_hold[d_id] = hold
			if hold <= 0.0:
				_discharge_gpm[d_id] = 0.0

	# Automatic +250 GPM TANK FILL whenever Hydrant Steamer intake is open & flowing!
	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing
	_is_refilling_tank = hydrant_active and tank_gal < (TANK_CAPACITY_GAL - 0.05)
	if hydrant_active and tank_gal < TANK_CAPACITY_GAL:
		tank_gal = minf(TANK_CAPACITY_GAL, tank_gal + (TANK_FILL_GPM / 60.0) * dt)

	_recompute_total_gpm()
	_check_source_warning(false)


func consume_water(discharge_id: String, dt: float) -> float:
	## Computes delivered PSI on `discharge_id`, drains booster tank realistically when
	## running without hydrant supply, refills tank when hydrant intake is open & flowing,
	## and returns the delivered nozzle PSI!
	var safe_dt := maxf(dt, 0.0)
	if not is_inside_tree() or Engine.get_process_frames() == 0:
		step_hydraulics(safe_dt)
	elif _last_hydraulics_frame != Engine.get_process_frames():
		_last_hydraulics_frame = Engine.get_process_frames()
		step_hydraulics(safe_dt)

	if not _discharge_psi.has(discharge_id):
		return 0.0

	var delivered_psi := float(_discharge_psi[discharge_id])
	var has_src := _has_water_source()
	if not has_src:
		if _warning_cooldown <= 0.0:
			water_source_warning.emit(WARNING_NO_SOURCE)
			_warning_cooldown = 2.5
		if delivered_psi < 8.0:
			_discharge_gpm[discharge_id] = 0.0
			_recompute_total_gpm()
			return 0.0

	if delivered_psi < 0.5:
		_discharge_gpm[discharge_id] = 0.0
		_recompute_total_gpm()
		return 0.0

	# Realistic fireground nozzle flow: 150 GPM @ 100 PSI, scaling with sqrt(PSI / 100)
	var gpm := 150.0 * sqrt(delivered_psi / 100.0)
	_discharge_gpm[discharge_id] = gpm
	_discharge_flow_hold[discharge_id] = 0.18

	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing
	if hydrant_active:
		# Unlimited 1,500 GPM hydrant supply + auto tank refill already handled in step_hydraulics()
		pass
	elif intake_tank_open and tank_gal > 0.1:
		var gal_used := (gpm / 60.0) * safe_dt
		tank_gal = maxf(0.0, tank_gal - gal_used)
		if tank_gal <= 0.1:
			_compute_targets()
			if _warning_cooldown <= 0.0:
				water_source_warning.emit(WARNING_NO_SOURCE)
				_warning_cooldown = 2.5
	else:
		_discharge_gpm[discharge_id] = 0.0
		_recompute_total_gpm()
		return 0.0

	_recompute_total_gpm()
	return delivered_psi


# =============================================================================
# HYDRAULIC MATH INTERNALS
# =============================================================================

func _has_water_source() -> bool:
	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing
	var tank_active := intake_tank_open and tank_gal > 0.1
	return hydrant_active or tank_active


func _compute_targets() -> void:
	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing
	var has_src := _has_water_source()
	_target_intake_psi = hydrant_incoming_psi if hydrant_active else 0.0
	if not has_src:
		_target_master_psi = 0.0
	else:
		var intake_boost := (_target_intake_psi * 0.25) if hydrant_active else 0.0
		_target_master_psi = clampf(throttle_psi + intake_boost, 0.0, MAX_PUMP_PSI)


func _recompute_total_gpm() -> void:
	var sum := 0.0
	for d_id: String in _discharge_gpm.keys():
		sum += float(_discharge_gpm[d_id])
	if _is_refilling_tank:
		sum += TANK_FILL_GPM
	total_gpm = clampf(sum, 0.0, MAX_PUMP_GPM)


func _check_source_warning(force_emit: bool) -> void:
	var now_src := _has_water_source()
	if not now_src and (_had_source or force_emit):
		if _warning_cooldown <= 0.0 or force_emit:
			water_source_warning.emit(WARNING_NO_SOURCE)
			_warning_cooldown = 2.5
	_had_source = now_src


# =============================================================================
# FRAME LOOP & KEYBOARD HOTKEYS
# =============================================================================

func _process(delta: float) -> void:
	if _warning_cooldown > 0.0:
		_warning_cooldown = maxf(0.0, _warning_cooldown - delta)

	var frame := Engine.get_process_frames()
	if _last_hydraulics_frame != frame:
		_last_hydraulics_frame = frame
		step_hydraulics(delta)

	_telemetry_accum += delta
	if _telemetry_accum >= 0.08:
		_telemetry_accum = 0.0
		_push_3d_telemetry()

	# Smooth panel fade-in / fade-out glide
	if _panel_root != null:
		var goal_a := 1.0 if is_panel_open else 0.0
		if not is_equal_approx(_panel_alpha, goal_a):
			var rate := 9.0 if is_panel_open else 7.0
			_panel_alpha = move_toward(_panel_alpha, goal_a, delta * rate)
			_panel_root.modulate.a = _panel_alpha
			if not is_panel_open and _panel_alpha <= 0.01:
				_panel_root.visible = false

	# Smooth 60 FPS spring-damped gauge needles & pulsing flow-indicator LEDs
	step_gauge_springs(delta)
	if is_panel_open or _panel_alpha > 0.01:
		_led_pulse_t += delta
		_update_flow_leds()
		_ui_refresh_accum += delta
		if _ui_refresh_accum >= 0.05:
			_ui_refresh_accum = 0.0
			_refresh_ui()


func _push_3d_telemetry() -> void:
	if cab_upgrade != null and is_instance_valid(cab_upgrade) and cab_upgrade.has_method("update_pump_panel_telemetry"):
		cab_upgrade.update_pump_panel_telemetry(
			intake_psi,
			master_discharge_psi,
			tank_gal,
			hydrant_supply_flowing,
			get_active_discharge_count()
		)


func _input(event: InputEvent) -> void:
	if not is_panel_open:
		return
	if event is InputEventKey and event.pressed and not event.echo:
		var ke := event as InputEventKey
		var handled := true
		match ke.keycode:
			KEY_ESCAPE, KEY_E, KEY_P:
				toggle_panel(0)
			KEY_Q, KEY_ENTER, KEY_KP_ENTER:
				quick_charge_attack(true)
			KEY_1:
				set_intake("tank", not intake_tank_open)
			KEY_2:
				set_intake("hydrant", not intake_hydrant_open)
			KEY_3:
				_cycle_discharge("preconnect_1")
			KEY_4:
				_cycle_discharge("preconnect_2")
			KEY_5:
				_cycle_discharge("discharge_3")
			KEY_6:
				_cycle_discharge("discharge_4")
			KEY_UP:
				var step_up := 25.0 if ke.shift_pressed else 10.0
				set_throttle_psi(throttle_psi + step_up)
			KEY_DOWN:
				var step_dn := 25.0 if ke.shift_pressed else 10.0
				set_throttle_psi(throttle_psi - step_dn)
			_:
				handled = false
		if handled and get_viewport() != null:
			get_viewport().set_input_as_handled()


func _cycle_discharge(discharge_id: String) -> void:
	var cur := float(discharge_levers.get(discharge_id, 0.0))
	if cur < 0.25:
		set_discharge(discharge_id, 0.5)
	elif cur < 0.85:
		set_discharge(discharge_id, 1.0)
	else:
		set_discharge(discharge_id, 0.0)


# =============================================================================
# CRISP MECHANICAL DETENT AUDIO (ZERO EXTERNAL ASSETS)
# =============================================================================

func _bake_detent_audio() -> void:
	_click_player = AudioStreamPlayer.new()
	_click_player.name = "PumpValveDetentAudio"
	add_child(_click_player)
	_wav_detent_heavy = _make_detent_wav(0.055, 175.0, 1480.0, 0.65)
	_wav_detent_light = _make_detent_wav(0.032, 290.0, 2100.0, 0.45)


func _make_detent_wav(dur: float, thump_hz: float, ping_hz: float, gain: float) -> AudioStreamWAV:
	var count := int(SR_SFX * dur)
	var bytes := PackedByteArray()
	bytes.resize(count * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = int(thump_hz * 100.0)
	for i in range(count):
		var t := float(i) / float(SR_SFX)
		var click := sin(TAU * ping_hz * t) * exp(-t * 140.0) * 0.45
		var body := sin(TAU * thump_hz * t) * exp(-t * 68.0) * 0.65
		var grit := rng.randf_range(-1.0, 1.0) * exp(-t * 180.0) * 0.30
		var s := clampf((click + body + grit) * gain, -1.0, 1.0)
		var v := int(s * 32760.0)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR_SFX
	wav.stereo = false
	wav.data = bytes
	return wav


func _play_detent(heavy: bool) -> void:
	if _click_player == null or not is_inside_tree():
		return
	var wav := _wav_detent_heavy if heavy else _wav_detent_light
	if wav == null:
		return
	_click_player.stream = wav
	_click_player.volume_db = -8.0 if heavy else -12.0
	_click_player.pitch_scale = randf_range(0.95, 1.06)
	_click_player.play()


# =============================================================================
# SLEEK STAINLESS / DARK TACTICAL FIREHOUSE UI PANEL
# =============================================================================

func _make_style(bg: Color, border: Color, radius: int = 8, border_w: int = 1, pad: int = 10) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(border_w)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


func _style_button(btn: Button, bg: Color, hover: Color, border: Color, text_col := Color(0.96, 0.98, 1.0)) -> void:
	btn.add_theme_stylebox_override("normal", _make_style(bg, border, 6, 1, 6))
	btn.add_theme_stylebox_override("hover", _make_style(hover, border.lightened(0.25), 6, 1, 6))
	btn.add_theme_stylebox_override("pressed", _make_style(bg.darkened(0.18), border, 6, 1, 6))
	btn.add_theme_color_override("font_color", text_col)
	btn.add_theme_color_override("font_hover_color", Color.WHITE)
	btn.focus_mode = Control.FOCUS_NONE


func _build_ui() -> void:
	_panel_root = Control.new()
	_panel_root.name = "PumpPanel_UI_Root"
	_panel_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_panel_root.mouse_filter = Control.MOUSE_FILTER_STOP
	_panel_root.visible = false
	add_child(_panel_root)

	# Subtle dim backdrop (clicking outside card closes panel!)
	var backdrop := ColorRect.new()
	backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	backdrop.color = Color(0.02, 0.03, 0.05, 0.42)
	backdrop.gui_input.connect(func(ev: InputEvent):
		if ev is InputEventMouseButton and ev.pressed and (ev as InputEventMouseButton).button_index == MOUSE_BUTTON_LEFT:
			toggle_panel(0)
	)
	_panel_root.add_child(backdrop)

	# Main Brushed-Stainless / Dark Tactical Card
	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_panel_root.add_child(center)

	_card = PanelContainer.new()
	_card.custom_minimum_size = Vector2(760, 0)
	_card.add_theme_stylebox_override("panel", _make_style(
		Color(0.075, 0.095, 0.125, 0.96),
		Color(0.68, 0.75, 0.84, 0.55),
		12, 2, 14
	))
	center.add_child(_card)

	var main_vb := VBoxContainer.new()
	main_vb.add_theme_constant_override("separation", 10)
	_card.add_child(main_vb)

	# 1. HEADER BAR (Pierce Crimson + Stainless Badge + Close X)
	var hdr_panel := PanelContainer.new()
	hdr_panel.add_theme_stylebox_override("panel", _make_style(
		Color(0.56, 0.07, 0.08, 0.96),
		Color(0.95, 0.74, 0.24, 0.75),
		8, 2, 8
	))
	main_vb.add_child(hdr_panel)

	var hdr_hb := HBoxContainer.new()
	hdr_panel.add_child(hdr_hb)

	var title_lbl := Label.new()
	title_lbl.text = "PIERCE ENFORCER 1500 GPM PUMP PANEL — ENGINE 9"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override("font_size", 16)
	title_lbl.add_theme_color_override("font_color", Color(0.99, 0.98, 0.95))
	hdr_hb.add_child(title_lbl)

	var close_btn := Button.new()
	close_btn.text = "CLOSE [E / ESC]"
	close_btn.add_theme_font_size_override("font_size", 11)
	_style_button(close_btn, Color(0.18, 0.04, 0.05), Color(0.32, 0.08, 0.09), Color(1.0, 0.65, 0.55, 0.65))
	close_btn.pressed.connect(func(): toggle_panel(0))
	hdr_hb.add_child(close_btn)

	# 1B. PROMINENT 1-CLICK QUICK CHARGE BAR (INSTANT 125 PSI ATTACK + AUTO-SOURCE + SMOOTH CLOSE)
	var qc_panel := PanelContainer.new()
	qc_panel.add_theme_stylebox_override("panel", _make_style(
		Color(0.05, 0.16, 0.10, 0.96),
		Color(0.26, 0.96, 0.54, 0.80),
		8, 2, 7
	))
	main_vb.add_child(qc_panel)

	var qc_hb := HBoxContainer.new()
	qc_hb.add_theme_constant_override("separation", 10)
	qc_panel.add_child(qc_hb)

	_btn_quick_charge = Button.new()
	_btn_quick_charge.text = "⚡ QUICK CHARGE: 125 PSI ATTACK  [Q / ENTER]"
	_btn_quick_charge.custom_minimum_size = Vector2(360, 34)
	_btn_quick_charge.add_theme_font_size_override("font_size", 13)
	_style_button(_btn_quick_charge, Color(0.09, 0.48, 0.24), Color(0.13, 0.62, 0.32), Color(0.38, 1.0, 0.60))
	_btn_quick_charge.pressed.connect(func(): quick_charge_attack(true))
	qc_hb.add_child(_btn_quick_charge)

	_lbl_quick_charge_sub = Label.new()
	_lbl_quick_charge_sub.text = "Auto-opens Tank-to-Pump + Preconnect #1 @ 125 PSI & closes panel"
	_lbl_quick_charge_sub.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_lbl_quick_charge_sub.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_lbl_quick_charge_sub.autowrap_mode = TextServer.AUTOWRAP_WORD
	_lbl_quick_charge_sub.add_theme_font_size_override("font_size", 11)
	_lbl_quick_charge_sub.add_theme_color_override("font_color", Color(0.74, 0.96, 0.82))
	qc_hb.add_child(_lbl_quick_charge_sub)

	# 2. LIVE SPRING-DAMPED ANALOG + DIGITAL TELEMETRY GAUGE STRIP (4 Cards)
	var gauges_hb := HBoxContainer.new()
	gauges_hb.add_theme_constant_override("separation", 8)
	main_vb.add_child(gauges_hb)

	# Card 1: INTAKE PSI
	var c_in := _make_gauge_card(gauges_hb, "INTAKE PSI")
	_gauge_intake = _AnalogNeedleGauge.new()
	_gauge_intake.max_val = 150.0
	_gauge_intake.accent_color = Color(0.38, 0.84, 1.0)
	_gauge_intake.warn_frac = 0.72
	_gauge_intake.danger_frac = 0.90
	c_in.add_child(_gauge_intake)
	_lbl_intake_psi = _add_big_readout(c_in, "0 PSI", Color(0.55, 0.82, 0.96))
	_lbl_intake_sub = _add_sub_readout(c_in, "TANK GRAVITY")

	# Card 2: MASTER DISCHARGE PSI
	var c_dis := _make_gauge_card(gauges_hb, "MASTER DISCHARGE")
	_gauge_master = _AnalogNeedleGauge.new()
	_gauge_master.max_val = MAX_PUMP_PSI
	_gauge_master.accent_color = Color(0.28, 0.98, 0.56)
	_gauge_master.warn_frac = 0.68
	_gauge_master.danger_frac = 0.86
	c_dis.add_child(_gauge_master)
	_lbl_master_psi = _add_big_readout(c_dis, "125 PSI", Color(0.28, 0.98, 0.56))
	_bar_master_psi = ProgressBar.new()
	_bar_master_psi.min_value = 0.0
	_bar_master_psi.max_value = MAX_PUMP_PSI
	_bar_master_psi.value = 125.0
	_bar_master_psi.show_percentage = false
	_bar_master_psi.custom_minimum_size = Vector2(0, 6)
	c_dis.add_child(_bar_master_psi)

	# Card 3: BOOSTER TANK + 5-LED REAL SIDE PANEL BAR
	var c_tk := _make_gauge_card(gauges_hb, "BOOSTER TANK")
	_lbl_tank_gal = _add_big_readout(c_tk, "500 GAL", Color(0.32, 0.88, 1.0))
	var led_hb := HBoxContainer.new()
	led_hb.add_theme_constant_override("separation", 4)
	c_tk.add_child(led_hb)
	var led_cols: Array[Color] = [
		Color(1.0, 0.20, 0.12),
		Color(1.0, 0.66, 0.10),
		Color(0.14, 0.94, 0.38),
		Color(0.14, 0.94, 0.38),
		Color(0.18, 1.00, 0.48),
	]
	for i in range(5):
		var r := ColorRect.new()
		r.custom_minimum_size = Vector2(0, 10)
		r.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		r.color = led_cols[i]
		led_hb.add_child(r)
		_tank_led_rects.append(r)
	_lbl_tank_sub = _add_sub_readout(c_tk, "100% FULL")

	# Card 4: LIVE FLOW GPM
	var c_fl := _make_gauge_card(gauges_hb, "LIVE FLOW")
	_gauge_flow = _AnalogNeedleGauge.new()
	_gauge_flow.max_val = MAX_PUMP_GPM
	_gauge_flow.accent_color = Color(0.36, 0.92, 1.0)
	_gauge_flow.warn_frac = 0.72
	_gauge_flow.danger_frac = 0.90
	c_fl.add_child(_gauge_flow)
	_lbl_flow_gpm = _add_big_readout(c_fl, "0 GPM", Color(0.45, 0.90, 1.0))
	_lbl_flow_sub = _add_sub_readout(c_fl, "MAX 1,500 GPM")

	# 3. NO-WATER-SOURCE WARNING BAR
	_warning_box = PanelContainer.new()
	_warning_box.add_theme_stylebox_override("panel", _make_style(
		Color(0.44, 0.06, 0.05, 0.95),
		Color(1.0, 0.36, 0.18, 0.95),
		6, 2, 7
	))
	_warning_box.visible = false
	main_vb.add_child(_warning_box)

	_warning_lbl = Label.new()
	_warning_lbl.text = "⚠ " + WARNING_NO_SOURCE
	_warning_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_warning_lbl.add_theme_font_size_override("font_size", 13)
	_warning_lbl.add_theme_color_override("font_color", Color(1.0, 0.92, 0.72))
	_warning_box.add_child(_warning_lbl)

	# 4. MAIN BODY: LEFT (2 INTAKES) + RIGHT (4 DISCHARGES)
	var body_hb := HBoxContainer.new()
	body_hb.add_theme_constant_override("separation", 12)
	main_vb.add_child(body_hb)

	# --- LEFT COLUMN: 2 INTAKES ---
	var intake_col := VBoxContainer.new()
	intake_col.custom_minimum_size = Vector2(265, 0)
	intake_col.add_theme_constant_override("separation", 8)
	body_hb.add_child(intake_col)

	var in_hdr := Label.new()
	in_hdr.text = "WATER INTAKES (KEYS 1–2)"
	in_hdr.add_theme_font_size_override("font_size", 11)
	in_hdr.add_theme_color_override("font_color", Color(0.55, 0.85, 1.0))
	intake_col.add_child(in_hdr)

	# Intake 1: TANK-TO-PUMP
	var tk_card := PanelContainer.new()
	tk_card.add_theme_stylebox_override("panel", _make_style(
		Color(0.08, 0.13, 0.20, 0.94),
		Color(0.26, 0.62, 0.95, 0.65),
		8, 1, 10
	))
	intake_col.add_child(tk_card)
	var tk_vb := VBoxContainer.new()
	tk_vb.add_theme_constant_override("separation", 6)
	tk_card.add_child(tk_vb)

	var tk_hdr := HBoxContainer.new()
	tk_hdr.add_theme_constant_override("separation", 6)
	tk_vb.add_child(tk_hdr)

	var tk_title := Label.new()
	tk_title.text = "[1] TANK-TO-PUMP"
	tk_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tk_title.add_theme_font_size_override("font_size", 13)
	tk_title.add_theme_color_override("font_color", Color(0.86, 0.95, 1.0))
	tk_hdr.add_child(tk_title)
	_led_intake_tank = _make_flow_led(tk_hdr)

	_lbl_intake_tank_state = Label.new()
	_lbl_intake_tank_state.text = "500 GAL BOOSTER TANK — GRAVITY FEED"
	_lbl_intake_tank_state.add_theme_font_size_override("font_size", 11)
	_lbl_intake_tank_state.add_theme_color_override("font_color", Color(0.68, 0.80, 0.92))
	tk_vb.add_child(_lbl_intake_tank_state)

	_btn_intake_tank = Button.new()
	_btn_intake_tank.text = "VALVE OPEN (ON)"
	_btn_intake_tank.custom_minimum_size = Vector2(0, 34)
	_btn_intake_tank.add_theme_font_size_override("font_size", 12)
	_btn_intake_tank.pressed.connect(func(): set_intake("tank", not intake_tank_open))
	tk_vb.add_child(_btn_intake_tank)

	# Intake 2: HYDRANT STEAMER INTAKE
	_hydrant_card_panel = PanelContainer.new()
	_hydrant_card_panel.add_theme_stylebox_override("panel", _make_style(
		Color(0.08, 0.14, 0.12, 0.94),
		Color(0.24, 0.72, 0.44, 0.50),
		8, 1, 10
	))
	intake_col.add_child(_hydrant_card_panel)
	var hy_vb := VBoxContainer.new()
	hy_vb.add_theme_constant_override("separation", 6)
	_hydrant_card_panel.add_child(hy_vb)

	var hy_hdr := HBoxContainer.new()
	hy_hdr.add_theme_constant_override("separation", 6)
	hy_vb.add_child(hy_hdr)

	var hy_title := Label.new()
	hy_title.text = "[2] HYDRANT STEAMER"
	hy_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hy_title.add_theme_font_size_override("font_size", 13)
	hy_title.add_theme_color_override("font_color", Color(0.86, 1.0, 0.90))
	hy_hdr.add_child(hy_title)
	_led_intake_hydrant = _make_flow_led(hy_hdr)

	_lbl_intake_hydrant_state = Label.new()
	_lbl_intake_hydrant_state.text = "STANDBY — CONNECT 5\" LDH AT HYDRANT"
	_lbl_intake_hydrant_state.autowrap_mode = TextServer.AUTOWRAP_WORD
	_lbl_intake_hydrant_state.add_theme_font_size_override("font_size", 11)
	_lbl_intake_hydrant_state.add_theme_color_override("font_color", Color(0.75, 0.84, 0.78))
	hy_vb.add_child(_lbl_intake_hydrant_state)

	_btn_intake_hydrant = Button.new()
	_btn_intake_hydrant.text = "VALVE CLOSED (OFF)"
	_btn_intake_hydrant.custom_minimum_size = Vector2(0, 34)
	_btn_intake_hydrant.add_theme_font_size_override("font_size", 12)
	_btn_intake_hydrant.pressed.connect(func(): set_intake("hydrant", not intake_hydrant_open))
	hy_vb.add_child(_btn_intake_hydrant)

	var fill_note := Label.new()
	fill_note.text = "AUTO TANK FILL (+250 GPM) engages when Hydrant Steamer is open & flowing."
	fill_note.autowrap_mode = TextServer.AUTOWRAP_WORD
	fill_note.add_theme_font_size_override("font_size", 10)
	fill_note.add_theme_color_override("font_color", Color(0.62, 0.72, 0.82))
	intake_col.add_child(fill_note)

	# --- RIGHT COLUMN: 4 DISCHARGES ---
	var dis_col := VBoxContainer.new()
	dis_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	dis_col.add_theme_constant_override("separation", 7)
	body_hb.add_child(dis_col)

	var dis_hdr := Label.new()
	dis_hdr.text = "DISCHARGE PULL-LEVERS (KEYS 3–6  |  0% / 50% / 100% OR DRAG)"
	dis_hdr.add_theme_font_size_override("font_size", 11)
	dis_hdr.add_theme_color_override("font_color", Color(1.0, 0.76, 0.42))
	dis_col.add_child(dis_hdr)

	for spec in DISCHARGE_SPECS:
		var d_id: String = spec["id"]
		var d_col: Color = spec["color"]
		var d_card := PanelContainer.new()
		d_card.add_theme_stylebox_override("panel", _make_style(
			Color(0.10, 0.125, 0.16, 0.94),
			Color(d_col.r, d_col.g, d_col.b, 0.55),
			7, 1, 8
		))
		dis_col.add_child(d_card)

		var d_vb := VBoxContainer.new()
		d_vb.add_theme_constant_override("separation", 5)
		d_card.add_child(d_vb)

		var top_hb := HBoxContainer.new()
		top_hb.add_theme_constant_override("separation", 8)
		d_vb.add_child(top_hb)

		var swatch := ColorRect.new()
		swatch.custom_minimum_size = Vector2(8, 16)
		swatch.color = d_col
		top_hb.add_child(swatch)

		var d_lbl := Label.new()
		d_lbl.text = "[%s] %s" % [spec["key"], spec["title"]]
		d_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		d_lbl.add_theme_font_size_override("font_size", 12)
		d_lbl.add_theme_color_override("font_color", Color(0.94, 0.96, 0.99))
		top_hb.add_child(d_lbl)

		var d_led := _make_flow_led(top_hb)

		var psi_lbl := Label.new()
		psi_lbl.text = "0 PSI"
		psi_lbl.custom_minimum_size = Vector2(76, 0)
		psi_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		psi_lbl.add_theme_font_size_override("font_size", 13)
		psi_lbl.add_theme_color_override("font_color", Color(0.32, 0.96, 0.62))
		top_hb.add_child(psi_lbl)

		var ctrl_hb := HBoxContainer.new()
		ctrl_hb.add_theme_constant_override("separation", 6)
		d_vb.add_child(ctrl_hb)

		var b_shut := Button.new()
		b_shut.text = "SHUT"
		b_shut.custom_minimum_size = Vector2(52, 24)
		b_shut.add_theme_font_size_override("font_size", 10)
		b_shut.pressed.connect(func(): set_discharge(d_id, 0.0))
		ctrl_hb.add_child(b_shut)

		var b_half := Button.new()
		b_half.text = "50%"
		b_half.custom_minimum_size = Vector2(46, 24)
		b_half.add_theme_font_size_override("font_size", 10)
		b_half.pressed.connect(func(): set_discharge(d_id, 0.5))
		ctrl_hb.add_child(b_half)

		var b_full := Button.new()
		b_full.text = "FULL"
		b_full.custom_minimum_size = Vector2(52, 24)
		b_full.add_theme_font_size_override("font_size", 10)
		b_full.pressed.connect(func(): set_discharge(d_id, 1.0))
		ctrl_hb.add_child(b_full)

		var sl := HSlider.new()
		sl.min_value = 0.0
		sl.max_value = 100.0
		sl.step = 5.0
		sl.value = float(spec["default"]) * 100.0
		sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sl.focus_mode = Control.FOCUS_NONE
		sl.value_changed.connect(func(v: float):
			if not _syncing_ui:
				set_discharge(d_id, v / 100.0)
		)
		ctrl_hb.add_child(sl)

		var pct_lbl := Label.new()
		pct_lbl.text = "0%"
		pct_lbl.custom_minimum_size = Vector2(36, 0)
		pct_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		pct_lbl.add_theme_font_size_override("font_size", 11)
		pct_lbl.add_theme_color_override("font_color", Color(0.78, 0.86, 0.94))
		ctrl_hb.add_child(pct_lbl)

		_discharge_ui[d_id] = {
			"psi_lbl": psi_lbl,
			"pct_lbl": pct_lbl,
			"slider": sl,
			"b_shut": b_shut,
			"b_half": b_half,
			"b_full": b_full,
			"led": d_led,
			"color": d_col,
		}

	# 5. PUMP GOVERNOR THROTTLE DECK (0 – 250 PSI + 4 Quick Presets)
	var thr_panel := PanelContainer.new()
	thr_panel.add_theme_stylebox_override("panel", _make_style(
		Color(0.10, 0.12, 0.15, 0.95),
		Color(0.68, 0.74, 0.82, 0.45),
		8, 1, 10
	))
	main_vb.add_child(thr_panel)

	var thr_vb := VBoxContainer.new()
	thr_vb.add_theme_constant_override("separation", 7)
	thr_panel.add_child(thr_vb)

	var thr_top := HBoxContainer.new()
	thr_vb.add_child(thr_top)

	var thr_title := Label.new()
	thr_title.text = "ELECTRONIC PRESSURE GOVERNOR / PUMP THROTTLE (↑ / ↓)"
	thr_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	thr_title.add_theme_font_size_override("font_size", 12)
	thr_title.add_theme_color_override("font_color", Color(0.95, 0.86, 0.56))
	thr_top.add_child(thr_title)

	_lbl_throttle_val = Label.new()
	_lbl_throttle_val.text = "SETPOINT: 125 PSI"
	_lbl_throttle_val.add_theme_font_size_override("font_size", 13)
	_lbl_throttle_val.add_theme_color_override("font_color", Color(0.32, 0.98, 0.62))
	thr_top.add_child(_lbl_throttle_val)

	_throttle_slider = HSlider.new()
	_throttle_slider.min_value = 0.0
	_throttle_slider.max_value = MAX_PUMP_PSI
	_throttle_slider.step = 5.0
	_throttle_slider.value = throttle_psi
	_throttle_slider.focus_mode = Control.FOCUS_NONE
	_throttle_slider.value_changed.connect(func(v: float):
		if not _syncing_ui:
			set_throttle_psi(v)
	)
	thr_vb.add_child(_throttle_slider)

	var presets_hb := HBoxContainer.new()
	presets_hb.add_theme_constant_override("separation", 8)
	thr_vb.add_child(presets_hb)

	var preset_defs := [
		["IDLE 0", 0.0, Color(0.20, 0.24, 0.30)],
		["1.75\" ATTACK 125 PSI", 125.0, Color(0.14, 0.44, 0.26)],
		["HEAVY 175 PSI", 175.0, Color(0.56, 0.34, 0.08)],
		["MAX 250 PSI", 250.0, Color(0.58, 0.12, 0.10)],
	]
	for p in preset_defs:
		var pb := Button.new()
		pb.text = p[0]
		pb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		pb.custom_minimum_size = Vector2(0, 30)
		pb.add_theme_font_size_override("font_size", 11)
		var target_v: float = p[1]
		var base_c: Color = p[2]
		_style_button(pb, base_c, base_c.lightened(0.16), base_c.lightened(0.35))
		pb.pressed.connect(func(): set_throttle_psi(target_v))
		presets_hb.add_child(pb)
		_throttle_preset_btns.append({"btn": pb, "psi": target_v, "col": base_c})

	# 6. FOOTER HINT
	var foot := Label.new()
	foot.text = "HOTKEYS:  [Q / ENTER] Quick Charge 125 PSI   |   [1-2] Intakes   |   [3-6] Discharges   |   [↑/↓] Throttle   |   [E / P / ESC] Close"
	foot.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	foot.add_theme_font_size_override("font_size", 11)
	foot.add_theme_color_override("font_color", Color(0.66, 0.74, 0.84))
	main_vb.add_child(foot)


func _make_flow_led(parent: HBoxContainer) -> Dictionary:
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 4)
	hb.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(hb)

	var dot := PanelContainer.new()
	dot.custom_minimum_size = Vector2(10, 10)
	dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var st := StyleBoxFlat.new()
	st.bg_color = Color(0.18, 0.22, 0.28)
	st.border_color = Color(0.35, 0.42, 0.50, 0.65)
	st.set_border_width_all(1)
	st.set_corner_radius_all(5)
	dot.add_theme_stylebox_override("panel", st)
	hb.add_child(dot)

	var tag := Label.new()
	tag.text = "OFF"
	tag.custom_minimum_size = Vector2(30, 0)
	tag.add_theme_font_size_override("font_size", 9)
	tag.add_theme_color_override("font_color", Color(0.50, 0.58, 0.66))
	tag.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hb.add_child(tag)
	return {"style": st, "tag": tag}


func _set_flow_led(led: Dictionary, col: Color, tag_text: String, pulse_strength: float = 0.0) -> void:
	if led.is_empty():
		return
	var pulse := 1.0
	if pulse_strength > 0.0:
		pulse = 1.0 - pulse_strength * 0.5 * (1.0 - sin(_led_pulse_t * 8.0))
	var st: StyleBoxFlat = led["style"]
	var tag: Label = led["tag"]
	st.bg_color = Color(col.r * pulse, col.g * pulse, col.b * pulse, 1.0)
	st.border_color = col.lightened(0.35) if pulse_strength > 0.0 or col.v > 0.45 else Color(0.34, 0.40, 0.48, 0.60)
	tag.text = tag_text
	tag.add_theme_color_override("font_color", col.lightened(0.18) if col.v > 0.45 else Color(0.50, 0.58, 0.66))


func _update_flow_leds() -> void:
	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing
	var tank_active := intake_tank_open and tank_gal > 0.1

	# Intake 1: Tank-to-Pump LED
	if _is_refilling_tank:
		_set_flow_led(_led_intake_tank, Color(0.24, 1.0, 0.56), "FILL", 0.45)
	elif tank_active and total_gpm > 1.0 and not hydrant_active:
		_set_flow_led(_led_intake_tank, Color(0.24, 0.86, 1.0), "FLOW", 0.48)
	elif tank_active:
		_set_flow_led(_led_intake_tank, Color(0.26, 0.78, 1.0), "OPEN", 0.0)
	elif intake_tank_open and tank_gal <= 0.1:
		_set_flow_led(_led_intake_tank, Color(1.0, 0.24, 0.20), "DRY", 0.60)
	else:
		_set_flow_led(_led_intake_tank, Color(0.20, 0.24, 0.30), "OFF", 0.0)

	# Intake 2: Hydrant Steamer LED
	if hydrant_active:
		_set_flow_led(_led_intake_hydrant, Color(0.20, 1.0, 0.48), "FLOW", 0.48)
	elif hydrant_supply_flowing:
		_set_flow_led(_led_intake_hydrant, Color(1.0, 0.74, 0.20), "RDY", 0.40)
	elif intake_hydrant_open:
		_set_flow_led(_led_intake_hydrant, Color(0.95, 0.52, 0.16), "DRY", 0.25)
	else:
		_set_flow_led(_led_intake_hydrant, Color(0.20, 0.24, 0.30), "OFF", 0.0)

	# 4 Discharge Flow-Indicator LEDs
	for d_id: String in _discharge_ui.keys():
		var ui: Dictionary = _discharge_ui[d_id]
		var led: Dictionary = ui.get("led", {})
		var lever := float(discharge_levers.get(d_id, 0.0))
		var psi := float(_discharge_psi.get(d_id, 0.0))
		var gpm := float(_discharge_gpm.get(d_id, 0.0))
		if gpm > 1.0 and psi >= 8.0:
			_set_flow_led(led, Color(0.24, 1.0, 0.72), "FLOW", 0.50)
		elif lever > 0.02 and psi >= 8.0:
			_set_flow_led(led, Color(0.26, 0.96, 0.52), "CHRG", 0.0)
		elif lever > 0.02:
			_set_flow_led(led, Color(1.0, 0.66, 0.18), "DRY", 0.35)
		else:
			_set_flow_led(led, Color(0.20, 0.24, 0.30), "OFF", 0.0)


func _make_gauge_card(parent: HBoxContainer, title: String) -> VBoxContainer:
	var pc := PanelContainer.new()
	pc.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pc.add_theme_stylebox_override("panel", _make_style(
		Color(0.05, 0.07, 0.10, 0.96),
		Color(0.36, 0.46, 0.58, 0.55),
		7, 1, 8
	))
	parent.add_child(pc)
	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 3)
	pc.add_child(vb)
	var l := Label.new()
	l.text = title
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	l.add_theme_font_size_override("font_size", 10)
	l.add_theme_color_override("font_color", Color(0.64, 0.76, 0.88))
	vb.add_child(l)
	return vb


func _add_big_readout(parent: VBoxContainer, txt: String, col: Color) -> Label:
	var l := Label.new()
	l.text = txt
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	l.add_theme_font_size_override("font_size", 20)
	l.add_theme_color_override("font_color", col)
	parent.add_child(l)
	return l


func _add_sub_readout(parent: VBoxContainer, txt: String) -> Label:
	var l := Label.new()
	l.text = txt
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	l.add_theme_font_size_override("font_size", 10)
	l.add_theme_color_override("font_color", Color(0.66, 0.75, 0.84))
	parent.add_child(l)
	return l


func _refresh_ui() -> void:
	if _panel_root == null:
		return
	_syncing_ui = true

	var has_src := _has_water_source()
	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing

	# 0. Quick Charge Context Subtitle
	if _lbl_quick_charge_sub != null:
		if hydrant_supply_flowing:
			_lbl_quick_charge_sub.text = "HYDRANT READY: Opens Steamer Intake + Preconnect #1 @ 125 PSI & closes panel"
			_lbl_quick_charge_sub.add_theme_color_override("font_color", Color(0.46, 1.0, 0.64))
		else:
			_lbl_quick_charge_sub.text = "Auto-opens Tank-to-Pump + Preconnect #1 @ 125 PSI & closes panel"
			_lbl_quick_charge_sub.add_theme_color_override("font_color", Color(0.74, 0.94, 0.82))

	# 1. Top Gauges
	_lbl_intake_psi.text = "%d PSI" % roundi(intake_psi)
	if hydrant_active:
		_lbl_intake_psi.add_theme_color_override("font_color", Color(0.24, 1.0, 0.50))
		_lbl_intake_sub.text = "HYDRANT CHARGED"
	elif hydrant_supply_flowing:
		_lbl_intake_psi.add_theme_color_override("font_color", Color(0.98, 0.76, 0.24))
		_lbl_intake_sub.text = "LDH READY (OPEN [2])"
	elif intake_tank_open and tank_gal > 0.1:
		_lbl_intake_psi.add_theme_color_override("font_color", Color(0.55, 0.82, 0.96))
		_lbl_intake_sub.text = "TANK GRAVITY"
	else:
		_lbl_intake_psi.add_theme_color_override("font_color", Color(0.95, 0.34, 0.28))
		_lbl_intake_sub.text = "NO INTAKE"

	_lbl_master_psi.text = "%d PSI" % roundi(master_discharge_psi)
	_bar_master_psi.value = _disp_master_psi
	if not has_src or master_discharge_psi < 8.0:
		_lbl_master_psi.add_theme_color_override("font_color", Color(0.98, 0.32, 0.26))
	elif master_discharge_psi > 170.0:
		_lbl_master_psi.add_theme_color_override("font_color", Color(1.0, 0.62, 0.18))
	else:
		_lbl_master_psi.add_theme_color_override("font_color", Color(0.28, 0.98, 0.56))

	_lbl_tank_gal.text = "%d GAL" % roundi(tank_gal)
	var tank_frac := clampf(tank_gal / TANK_CAPACITY_GAL, 0.0, 1.0)
	var led_on_cols: Array[Color] = [
		Color(1.0, 0.22, 0.12),
		Color(1.0, 0.68, 0.12),
		Color(0.14, 0.96, 0.38),
		Color(0.14, 0.96, 0.38),
		Color(0.20, 1.00, 0.50),
	]
	for i in range(_tank_led_rects.size()):
		var thresh := float(i) * 0.20 + 0.02
		var lit := tank_frac >= thresh
		_tank_led_rects[i].color = led_on_cols[i] if lit else Color(0.16, 0.20, 0.26)
	if _is_refilling_tank:
		_lbl_tank_sub.text = "REFILLING +250 GPM"
		_lbl_tank_sub.add_theme_color_override("font_color", Color(0.30, 1.0, 0.54))
	elif tank_gal <= 0.1:
		_lbl_tank_sub.text = "EMPTY!"
		_lbl_tank_sub.add_theme_color_override("font_color", Color(1.0, 0.32, 0.26))
	else:
		_lbl_tank_sub.text = "%d%% (%d / 500)" % [roundi(tank_frac * 100.0), roundi(tank_gal)]
		_lbl_tank_sub.add_theme_color_override("font_color", Color(0.66, 0.78, 0.88))

	_lbl_flow_gpm.text = "%d GPM" % roundi(total_gpm)
	_lbl_flow_sub.text = "UNLIMITED HYDRANT" if hydrant_active else ("TANK RESERVE" if (intake_tank_open and tank_gal > 0.1) else "NO FLOW")

	# 2. Warning Banner
	_warning_box.visible = not has_src
	if not has_src:
		if intake_tank_open and tank_gal <= 0.1 and not hydrant_active:
			_warning_lbl.text = "⚠ BOOSTER TANK EMPTY — " + WARNING_NO_SOURCE
		else:
			_warning_lbl.text = "⚠ " + WARNING_NO_SOURCE

	# 3. Intake Controls
	if intake_tank_open:
		_btn_intake_tank.text = "TANK-TO-PUMP: OPEN"
		_style_button(_btn_intake_tank, Color(0.10, 0.44, 0.74), Color(0.16, 0.54, 0.86), Color(0.42, 0.84, 1.0))
	else:
		_btn_intake_tank.text = "TANK-TO-PUMP: CLOSED"
		_style_button(_btn_intake_tank, Color(0.18, 0.21, 0.26), Color(0.24, 0.28, 0.34), Color(0.44, 0.50, 0.58))
	_lbl_intake_tank_state.text = (
		"%d GAL — REFILLING +250 GPM" % roundi(tank_gal) if _is_refilling_tank
		else ("%d / 500 GAL BOOSTER TANK" % roundi(tank_gal))
	)

	if hydrant_supply_flowing:
		_hydrant_card_panel.add_theme_stylebox_override("panel", _make_style(
			Color(0.06, 0.22, 0.12, 0.96),
			Color(0.20, 0.98, 0.46, 0.92),
			8, 2, 10
		))
		_lbl_intake_hydrant_state.text = "HYDRANT FLOWING (%d PSI / 1,500 GPM)!" % roundi(hydrant_incoming_psi)
		_lbl_intake_hydrant_state.add_theme_color_override("font_color", Color(0.45, 1.0, 0.62))
	else:
		_hydrant_card_panel.add_theme_stylebox_override("panel", _make_style(
			Color(0.08, 0.12, 0.14, 0.94),
			Color(0.32, 0.44, 0.48, 0.55),
			8, 1, 10
		))
		_lbl_intake_hydrant_state.text = "NO LDH SUPPLY — CONNECT HYDRANT [E]"
		_lbl_intake_hydrant_state.add_theme_color_override("font_color", Color(0.76, 0.80, 0.78))

	if intake_hydrant_open:
		var h_bg := Color(0.10, 0.54, 0.26) if hydrant_supply_flowing else Color(0.56, 0.36, 0.08)
		_btn_intake_hydrant.text = "STEAMER INTAKE: OPEN"
		_style_button(_btn_intake_hydrant, h_bg, h_bg.lightened(0.14), h_bg.lightened(0.40))
	else:
		_btn_intake_hydrant.text = "STEAMER INTAKE: CLOSED"
		_style_button(_btn_intake_hydrant, Color(0.18, 0.21, 0.26), Color(0.24, 0.28, 0.34), Color(0.44, 0.50, 0.58))

	# 4. Discharge Pull-Levers
	for d_id: String in _discharge_ui.keys():
		var ui: Dictionary = _discharge_ui[d_id]
		var frac := float(discharge_levers.get(d_id, 0.0))
		var psi := float(_discharge_psi.get(d_id, 0.0))
		var col: Color = ui["color"]
		(ui["psi_lbl"] as Label).text = "%d PSI" % roundi(psi)
		(ui["psi_lbl"] as Label).add_theme_color_override(
			"font_color",
			Color(0.30, 0.98, 0.58) if psi >= 8.0 else Color(0.52, 0.60, 0.68)
		)
		(ui["pct_lbl"] as Label).text = "%d%%" % roundi(frac * 100.0)
		(ui["slider"] as HSlider).value = frac * 100.0

		var b_shut: Button = ui["b_shut"]
		var b_half: Button = ui["b_half"]
		var b_full: Button = ui["b_full"]
		var off_bg := Color(0.16, 0.19, 0.24)
		var off_bd := Color(0.34, 0.40, 0.48)
		_style_button(b_shut, Color(0.44, 0.16, 0.16) if frac <= 0.02 else off_bg, Color(0.52, 0.22, 0.22), Color(0.95, 0.45, 0.40) if frac <= 0.02 else off_bd)
		_style_button(b_half, Color(0.50, 0.36, 0.10) if (frac > 0.25 and frac < 0.75) else off_bg, Color(0.60, 0.44, 0.16), Color(1.0, 0.78, 0.30) if (frac > 0.25 and frac < 0.75) else off_bd)
		var full_bg := col.darkened(0.42)
		_style_button(b_full, full_bg if frac >= 0.95 else off_bg, full_bg.lightened(0.15), col if frac >= 0.95 else off_bd)

	# 5. Governor Throttle
	_throttle_slider.value = throttle_psi
	_lbl_throttle_val.text = "SETPOINT: %d PSI" % roundi(throttle_psi)
	for entry in _throttle_preset_btns:
		var pb: Button = entry["btn"]
		var p_val: float = entry["psi"]
		var c: Color = entry["col"]
		var active := absf(throttle_psi - p_val) <= 2.5
		_style_button(pb, c.lightened(0.12) if active else c.darkened(0.25), c.lightened(0.20), Color.WHITE if active else c.lightened(0.28))

	_update_flow_leds()
	_syncing_ui = false
