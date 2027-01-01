class_name PumpPanelController
extends CanvasLayer
## ENGINE 9 PIERCE ENFORCER 1500 GPM PUMP PANEL — DIRECT 3D MANIPULATION
##
## There is no pump menu. The operator works the real hardware on Engine 9's stainless side panel:
##   - 4 T-handle discharges that slide out along -X: drag to feather, click to snap 0 % <-> 100 %
##       "preconnect_1" (red 1.75", open by default for an instant attack), "preconnect_2" (blue 1.75"),
##       "discharge_3" (gold 2.5"), "discharge_4" (white 2.5")
##   - TANK-TO-PUMP and HYDRANT STEAMER pull-knobs, and the QUICK 125 toggle switch
##   - FRC PumpBoss governor: a turning knob (0-250 PSI), IDLE and MAX push-buttons and a live OLED
##   - 6 spring-damped needles over the GLB's blank dial faces, which read true against the printed 0-400 scale
## [E] / [P] steps up to a close-up operator camera. On foot with empty hands the crosshair works the same controls.
##
## The moving parts hang on `Engine9CabUpgrade.get_pump_root()`: x = 0 is the panel face, -X is toward the operator.
## Positions match emit_pump_operator_panel() in scripts/build_v10_cab_details.py.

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
const STANDALONE_OUTSET := Vector3(-0.02, 0.0, 0.0)  # The decimated phone rig bulges 12 mm past the faceplate at the header
const WARNING_NO_SOURCE := "NO WATER SOURCE — OPEN TANK-TO-PUMP OR HYDRANT INTAKE!"
const SR_SFX: int = 22050

const DISCHARGE_SPECS: Array[Dictionary] = [
	{"id": "preconnect_1", "title": "PRECONNECT 1 (RED 1.75\")", "color": Color(0.74, 0.03, 0.03)},
	{"id": "preconnect_2", "title": "PRECONNECT 2 (BLUE 1.75\")", "color": Color(0.04, 0.22, 0.78)},
	{"id": "discharge_3", "title": "DISCHARGE 3 (GOLD 2.5\")", "color": Color(0.90, 0.60, 0.04)},
	{"id": "discharge_4", "title": "DISCHARGE 4 (WHITE 2.5\")", "color": Color(0.88, 0.90, 0.93)},
]

# Panel layout in the pump root's frame (metres)
const PUMP_ZC := 0.14
const PUMP_Z0 := -0.19
const PANEL_GLB := "res://assets_v4/e9_pump_panel_aaa.glb"
const PANEL_GLB_MOBILE := "res://assets_mobile/e9_pump_panel_mobile.glb"   # Phone edition only, when packed
const LAYER_EXTERIOR := 2
const VIEW_LAYERS := 1 | 2 | 8                       # Same as every exterior camera: no cab interior (4)
const DRAW_RANGE_M := 30.0                           # Hardware is a few pixels beyond this
const AWAKE_RANGE_M := 25.0

## Focus order for D-pad / stick: upper row, then lower row, each left to right.
const CONTROL_ORDER: Array[String] = [
	"preconnect_1", "preconnect_2", "discharge_3", "discharge_4",
	"idle", "max", "governor", "tank", "hydrant", "quick_125",
]
const UPPER_ROW_COUNT := 4
const CONTROL_POS := {
	"preconnect_1": Vector3(0.0, -0.068, PUMP_ZC - 0.220),
	"preconnect_2": Vector3(0.0, -0.068, PUMP_ZC - 0.075),
	"discharge_3": Vector3(0.0, -0.068, PUMP_ZC + 0.075),
	"discharge_4": Vector3(0.0, -0.068, PUMP_ZC + 0.220),
	"idle": Vector3(0.0, -0.273, -0.105),
	"max": Vector3(0.0, -0.273, -0.045),
	"governor": Vector3(0.0, -0.270, PUMP_Z0 + 0.220),
	"tank": Vector3(0.0, -0.215, PUMP_ZC + 0.11),
	"hydrant": Vector3(0.0, -0.215, PUMP_ZC + 0.19),
	"quick_125": Vector3(0.0, -0.215, PUMP_ZC + 0.27),
}
## Half extents (y, z) of each control: the pick box, and the golden ring drawn just outside it.
const CONTROL_HALF := {
	"preconnect_1": Vector2(0.024, 0.054), "preconnect_2": Vector2(0.024, 0.054),
	"discharge_3": Vector2(0.024, 0.054), "discharge_4": Vector2(0.024, 0.054),
	"idle": Vector2(0.015, 0.024), "max": Vector2(0.015, 0.024),
	"governor": Vector2(0.030, 0.030),
	"tank": Vector2(0.027, 0.027), "hydrant": Vector2(0.027, 0.027),
	"quick_125": Vector2(0.034, 0.024),
}
const HANDLE_SLIDE := Vector2(0.018, 0.105)          # shut -> full open, metres out along -X
const KNOB_SLIDE := Vector2(0.018, 0.068)
const GRIP_OFFSET := 0.030                           # T-bar centre ahead of its slide node
const COLLAR_LOCK_DEG := 35.0
const TOGGLE_DEG := 28.0
const KNOB_SWEEP_DEG := 135.0                        # governor: -135 at 0 PSI .. +135 at 250 PSI
const BUTTON_TRAVEL := 0.004

# Printed dial scales (270 deg sweep). The compound intake dial starts at 30 inHg of vacuum.
const DIAL_SWEEP_DEG := 135.0
const DIAL_MAX_PSI := 400.0
const INTAKE_DIAL_MIN := -30.0

# Close-up operator camera: frames the whole 1 m panel between the hood light and the running board
const VIEW_POS := Vector3(-1.14, 0.04, PUMP_ZC + 0.04)
const VIEW_TARGET := Vector3(0.0, 0.0, PUMP_ZC)      # Phone: a touch higher, so the hood light is not on the screen edge
const VIEW_TARGET_DESKTOP := Vector3(0.0, -0.02, PUMP_ZC)
const VIEW_FOV := 54.0                               # Phone: header and lower caps both clear the screen edges
const VIEW_FOV_DESKTOP := 45.0
const VIEW_HALF_WIDTH := 0.38                        # Panel plus rails, kept in frame on tall phone screens
const VIEW_BLEND_S := 0.45

# Feel
const CLICK_SLOP_PX := 5.0
const HANDLE_DRAG_PX := 240.0                        # drag for the full 0..100 % stroke
const KNOB_PSI_PER_PX := 0.8
const WHEEL_PSI := 5.0
const WHEEL_FRAC := 0.05
const PAD_STEP_PSI := 10.0
const PAD_STEP_FRAC := 0.10
const TRIGGER_PSI_PER_S := 90.0
const TRIGGER_FRAC_PER_S := 0.8

# Fingers: controls are 22 % bigger to a touch than to the cursor, and a near miss still takes the closest one.
# Everything in PT is in points and multiplied by `_u()`.
const TOUCH_HIT_SCALE := 1.22
const TOUCH_SLOP_PT := 14.0                          # reach past the enlarged outline
const TOUCH_TAP_PT := 10.0                           # a finger rolls further than a mouse before it means to drag
const TOUCH_HANDLE_DRAG_PT := 110.0
const TOUCH_PSI_PER_PT := 1.6
const TOUCH_TURN_RAD := deg_to_rad(60.0)             # circling the governor this far switches it to turn by angle
const TOUCH_TURN_MIN_PT := 12.0                      # angles this close to the knob's centre are noise
const TOUCH_PILL_PT := Vector2(120.0, 44.0)
const TOUCH_PILL_FONT_PT := 15.0
const TOUCH_GAP_PT := 8.0
const TOUCH_INSETS_PT := Vector4(60.0, 14.0, 60.0, 21.0)   # Until set_ui_metrics() is called: clear of a landscape notch
## Box around the faceplate and around the controls at full stroke, which the callout keeps clear of: x, half height, half width
const PANEL_BOUNDS := Vector3(-0.088, 0.500, 0.345)
const CONTROL_BOUNDS := Vector3(-0.149, 0.40, 0.305)

const OLED_W := 256
const OLED_H := 112
## 5x7 glyphs the OLED needs, one 5-bit row each, MSB = left pixel
const OLED_FONT := {
	"0": [14, 17, 19, 21, 25, 17, 14], "1": [4, 12, 4, 4, 4, 4, 14], "2": [14, 17, 1, 2, 4, 8, 31],
	"3": [30, 1, 1, 14, 1, 1, 30], "4": [2, 6, 10, 18, 31, 2, 2], "5": [31, 16, 30, 1, 1, 17, 14],
	"6": [6, 8, 16, 30, 17, 17, 14], "7": [31, 1, 2, 4, 8, 8, 8], "8": [14, 17, 17, 14, 17, 17, 14],
	"9": [14, 17, 17, 15, 1, 2, 12], "A": [14, 17, 17, 31, 17, 17, 17], "C": [14, 17, 16, 16, 16, 17, 14],
	"E": [31, 16, 16, 30, 16, 16, 31], "G": [14, 17, 16, 23, 17, 17, 15], "I": [14, 4, 4, 4, 4, 4, 14],
	"K": [17, 18, 20, 24, 20, 18, 17], "M": [17, 27, 21, 21, 17, 17, 17], "N": [17, 25, 21, 19, 17, 17, 17],
	"O": [14, 17, 17, 17, 17, 17, 14], "P": [30, 17, 17, 30, 16, 16, 16], "R": [30, 17, 17, 30, 20, 18, 17],
	"S": [15, 16, 16, 14, 1, 1, 30], "T": [31, 4, 4, 4, 4, 4, 4], "U": [17, 17, 17, 17, 17, 17, 14],
	"W": [17, 17, 17, 21, 21, 27, 17],
}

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
var _telemetry_accum: float = 0.0

# Spring-damped gauge needles
var _disp_intake_psi: float = 0.0
var _vel_intake_psi: float = 0.0
var _disp_master_psi: float = 125.0
var _vel_master_psi: float = 0.0
var _disp_line_psi: Dictionary = {"preconnect_1": 0.0, "preconnect_2": 0.0, "discharge_3": 0.0, "discharge_4": 0.0}
var _vel_line_psi: Dictionary = {"preconnect_1": 0.0, "preconnect_2": 0.0, "discharge_3": 0.0, "discharge_4": 0.0}

# Mechanical Detent Click Audio
var _click_player: AudioStreamPlayer = null
var _wav_detent_heavy: AudioStreamWAV = null
var _wav_detent_light: AudioStreamWAV = null

# 3D hardware, all under `_hw_root`
var _hw_root: Node3D = null
var _moving: Dictionary = {}            # control id -> Node3D that slides, pivots, turns or depresses
var _collars: Dictionary = {}           # discharge id -> twist-lock collar
var _needles: Dictionary = {}           # "intake", "master" or discharge id -> pivot
var _leds: Dictionary = {}              # control id -> StandardMaterial3D
var _gov_ring_mat: StandardMaterial3D = null
var _pos: Dictionary = {}               # control id -> shown position, 0..1
var _press_t: Dictionary = {"idle": 0.0, "max": 0.0, "quick_125": 0.0}   # 1 = just pressed, runs down to 0
var _highlight: MeshInstance3D = null
var _anim_t: float = 0.0

# Governor OLED
var _oled_img: Image = null
var _oled_tex: ImageTexture = null
var _oled_shown: Array = []
var _oled_accum: float = 0.0

# Close-up operator view
var _panel_cam: Camera3D = null
var _prev_cam: Camera3D = null
var _view_player: Node = null           # Player whose camera and body make way while the view is open
var _view_player_external: bool = false
var _view_from := Transform3D.IDENTITY  # Where the blend started, in the pump root's frame
var _view_from_fov: float = VIEW_FOV_DESKTOP
var _view_t: float = 1.0
var _parallax := Vector2.ZERO
var _parallax_goal := Vector2.ZERO

# Pointer, focus & drag
var _hover_id: String = ""
var _hover_pinned: bool = false         # Set through set_hovered_control_id(): a resting cursor must not clear it
var _using_pad: bool = false
var _drag_id: String = ""
var _drag_value: float = 0.0
var _drag_travel: float = 0.0
var _drag_moved: bool = false
var _pad_b_down: bool = false           # B steps back on release, so the same press never reaches the crouch toggle
var _stick := Vector2.ZERO
var _stick_latched: bool = false
var _triggers := Vector2.ZERO           # x = LT, y = RT
var _trigger_accum: float = 0.0

# Touch: one finger works the panel, the rest are ignored until it lifts
var _touch_ui: bool = false             # Touch hints and the STEP BACK pill instead of key hints
var _touch_idx: int = -1
var _touch_on_pill: bool = false
var _touch_last := Vector2.ZERO
var _touch_from := Vector2.ZERO
var _touch_axis: int = -1               # T-handle drag axis, chosen once: 0 = x, 1 = y
var _touch_angle: float = 0.0           # How far this finger has gone round the governor, rad
var _touch_turning: bool = false
var _touch_pill: Button = null
var _ui_scale: float = 0.0              # Canvas units per point, and safe margins (left, top, right, bottom) in canvas
var _ui_insets := Vector4.ZERO          # units. 0 = nobody has called set_ui_metrics() yet
var _standalone: bool = false           # On its own faceplate: the phone edition

# HUD: one hint line while stepped up, and a callout beside the hovered control
var _panel_root: Control = null
var _strip: PanelContainer = null
var _strip_lbl: Label = null
var _btn_step_back: Button = null
var _tip: PanelContainer = null
var _tip_title: Label = null
var _tip_hint: Label = null


func _ready() -> void:
	name = "Engine9_PumpPanelController"
	layer = 20
	_bake_detent_audio()
	_build_hud()
	_init_steady_state()


func setup(engine9_ref: Engine9Controller, cab_ref: Engine9CabUpgrade = null, audio_ref: SimAudioManager = null) -> void:
	engine9 = engine9_ref
	cab_upgrade = cab_ref
	audio_mgr = audio_ref
	_init_steady_state()
	_ensure_hardware()
	_push_3d_telemetry()


func _exit_tree() -> void:
	if is_panel_open:
		_leave_operator_view()
		is_panel_open = false
	if is_instance_valid(_hw_root):
		_hw_root.queue_free()
		_hw_root = null


func _init_steady_state() -> void:
	_compute_targets()
	intake_psi = _target_intake_psi
	master_discharge_psi = _target_master_psi
	_disp_intake_psi = intake_psi
	_vel_intake_psi = 0.0
	_disp_master_psi = master_discharge_psi
	_vel_master_psi = 0.0
	for d_id: String in _discharge_psi.keys():
		_discharge_psi[d_id] = master_discharge_psi * float(discharge_levers.get(d_id, 0.0))
		_disp_line_psi[d_id] = float(_discharge_psi[d_id])
		_vel_line_psi[d_id] = 0.0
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
		return "[E / P / ESC] Step Back From Engine 9 Pump Panel"
	var status := "%d PSI | %d GAL" % [roundi(master_discharge_psi), roundi(tank_gal)]
	if not _has_water_source():
		status += " | NO SOURCE"
	elif intake_hydrant_open and hydrant_supply_flowing:
		status += " | HYDRANT %d PSI" % roundi(intake_psi)
	return "[E] Operate Engine 9 Pump Panel (%s)" % status


func toggle_panel(force_state: int = -1) -> bool:
	## Steps the operator up to the 3D panel (1), back from it (0), or flips between the two (-1).
	var next_state := not is_panel_open
	if force_state == 0:
		next_state = false
	elif force_state == 1:
		next_state = true
	if next_state == is_panel_open:
		return is_panel_open
	is_panel_open = next_state
	_pad_b_down = false
	_stick = Vector2.ZERO
	_stick_latched = false
	_triggers = Vector2.ZERO
	_drag_id = ""
	_touch_idx = -1
	_touch_on_pill = false
	_set_hover("")
	if is_panel_open:
		_touch_ui = _touch_ui or _is_touch_platform()
		_ensure_hardware(true)
		_enter_operator_view()
		_fit_strip_text()
	else:
		_leave_operator_view()
	if _panel_root != null:
		_panel_root.visible = is_panel_open
	_play_detent(false)
	panel_toggled.emit(is_panel_open)
	return is_panel_open


## Sizes the touch HUD in real points. `ui_scale` = canvas units per point; `insets` = safe margins in canvas units
## (x = left, y = top, z = right, w = bottom), both as MobileTouchControls reports them. Mouse and pad HUDs ignore it.
func set_ui_metrics(ui_scale: float, insets: Vector4) -> void:
	if is_equal_approx(ui_scale, _ui_scale) and insets.is_equal_approx(_ui_insets):
		return
	_ui_scale = maxf(ui_scale, 0.1)
	_ui_insets = insets
	if _touch_ui:
		_fit_strip_text()


## Touch hints, STEP BACK pill and phone framing instead of key hints. A first touch on the panel turns it on as well.
func set_touch_ui(on: bool) -> void:
	if on == _touch_ui:
		return
	_touch_ui = on
	_oled_shown = []
	_fit_strip_text()


## Canvas units per point for touch sizes. The desktop HUD is laid out in canvas units, so 1 there.
func _u() -> float:
	if not _touch_ui:
		return 1.0
	if _ui_scale > 0.0:
		return _ui_scale
	var window_h := float(DisplayServer.window_get_size().y)
	if window_h <= 0.0 or not is_inside_tree():
		return 1.0
	return clampf(get_viewport().get_visible_rect().size.y * maxf(1.0, DisplayServer.screen_get_scale()) / window_h, 0.75, 5.0)


func _touch_insets() -> Vector4:
	return _ui_insets if _ui_scale > 0.0 else TOUCH_INSETS_PT * _u()


## Puts the golden ring and callout on one control ("governor", "preconnect_1", ... see CONTROL_ORDER) and keeps them
## there until the mouse moves, the pad moves the focus or the panel closes. "" clears it.
func set_hovered_control_id(ctrl_id: String) -> void:
	var id := ctrl_id.strip_edges().to_lower()
	if id != "" and not CONTROL_POS.has(id):
		push_warning("PumpPanelController: unknown control '%s'" % ctrl_id)
		return
	_ensure_hardware()
	_set_hover(id)
	_hover_pinned = id != ""


func get_hovered_control_id() -> String:
	return _hover_id


func quick_charge_attack(close_panel: bool = true) -> Dictionary:
	## 1-Click Instant-Flow Attack Setup:
	##   - Auto-selects Hydrant Steamer if connected & flowing, otherwise Tank-to-Pump
	##   - Opens Preconnect #1 (Red 1.75") to 100% FULL
	##   - Dials Electronic Pressure Governor to 125 PSI
	##   - Primes hydraulic discharge immediately so 125 PSI attack flow is live in 1 gesture
	##   - Steps back from the panel when `close_panel` is set. The QUICK 125 switch and [Q] leave it false, so
	##     the operator watches the handles, governor and needles move.
	if hydrant_supply_flowing:
		intake_hydrant_open = true
		intake_tank_open = false
	else:
		intake_tank_open = true
		intake_hydrant_open = false
	discharge_levers["preconnect_1"] = 1.0
	throttle_psi = QUICK_CHARGE_PSI
	_press_t["quick_125"] = 1.0
	_play_detent(true)
	_compute_targets()
	if _has_water_source():
		intake_psi = _target_intake_psi
		master_discharge_psi = _target_master_psi
		_discharge_psi["preconnect_1"] = master_discharge_psi * float(discharge_levers["preconnect_1"])
	_check_source_warning(true)
	_push_3d_telemetry()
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
	## Advances the second-order spring-damped needles and turns them over the dial faces.
	var safe_dt := clampf(dt, 0.0, 0.05)
	if safe_dt <= 0.0:
		return
	var s := _spring(_disp_intake_psi, _vel_intake_psi, intake_psi, safe_dt)
	_disp_intake_psi = s.x
	_vel_intake_psi = s.y
	s = _spring(_disp_master_psi, _vel_master_psi, master_discharge_psi, safe_dt)
	_disp_master_psi = s.x
	_vel_master_psi = s.y
	for d_id: String in _disp_line_psi:
		s = _spring(float(_disp_line_psi[d_id]), float(_vel_line_psi[d_id]), float(_discharge_psi[d_id]), safe_dt)
		_disp_line_psi[d_id] = s.x
		_vel_line_psi[d_id] = s.y
	_pose_needles()


func _spring(shown: float, vel: float, goal: float, dt: float) -> Vector2:
	vel += ((goal - shown) * NEEDLE_SPRING_K - vel * NEEDLE_SPRING_DAMP) * dt
	return Vector2(clampf(shown + vel * dt, 0.0, MAX_PUMP_PSI), vel)


func set_hydrant_supply(flowing: bool, incoming_psi: float = 65.0) -> void:
	hydrant_supply_flowing = flowing
	hydrant_incoming_psi = clampf(incoming_psi, 0.0, 150.0) if flowing else 0.0
	_compute_targets()
	_check_source_warning(true)
	_push_3d_telemetry()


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


func set_discharge(discharge_id: String, open_frac: float) -> void:
	if not discharge_levers.has(discharge_id):
		push_warning("PumpPanelController: unknown discharge_id '%s'" % discharge_id)
		return
	if absf(float(discharge_levers[discharge_id]) - clampf(open_frac, 0.0, 1.0)) > 0.005:
		_play_detent(true)
	_move_discharge(discharge_id, open_frac)


func set_throttle_psi(target_psi: float) -> void:
	if absf(throttle_psi - clampf(target_psi, 0.0, MAX_PUMP_PSI)) >= 1.0:
		_play_detent(false)
	_move_throttle(target_psi)


## Silent setters behind set_discharge() and set_throttle_psi(). A drag calls them on every mouse event.
func _move_discharge(discharge_id: String, open_frac: float) -> void:
	discharge_levers[discharge_id] = clampf(open_frac, 0.0, 1.0)
	_compute_targets()
	_push_3d_telemetry()


func _move_throttle(target_psi: float) -> void:
	throttle_psi = clampf(target_psi, 0.0, MAX_PUMP_PSI)
	_compute_targets()
	_push_3d_telemetry()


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


func is_player_near_panel(player_pos: Vector3) -> bool:
	return near_pump_panel(player_pos)


func get_panel_world_pos() -> Vector3:
	return get_pump_panel_world_pos()


func get_interact_prompt(player_pos: Vector3) -> String:
	return get_prompt_for_player(player_pos)


func quick_charge_attack_line() -> Dictionary:
	return quick_charge_attack(false)


func set_discharge_lever(discharge_id: String, open_frac: float) -> void:
	set_discharge(discharge_id, open_frac)


func toggle_tank_intake() -> void:
	set_intake("tank", not intake_tank_open)


func toggle_hydrant_intake() -> void:
	set_intake("hydrant", not intake_hydrant_open)


func get_line_psi(discharge_id: String) -> float:
	return get_discharge_psi(discharge_id)


func get_line_gpm(discharge_id: String) -> float:
	return float(_discharge_gpm.get(discharge_id, 0.0))


## Marks a line as flowing at its current pressure, for callers that do not drain water through consume_water().
## Lapses after 0.18 s like any other flow, so call it every frame while the nozzle is open.
func set_line_flowing(discharge_id: String, flowing: bool) -> void:
	if not _discharge_gpm.has(discharge_id):
		return
	var psi := get_discharge_psi(discharge_id)
	var on := flowing and psi >= 0.5
	_discharge_gpm[discharge_id] = 150.0 * sqrt(psi / 100.0) if on else 0.0
	_discharge_flow_hold[discharge_id] = 0.18 if on else 0.0
	_recompute_total_gpm()


## Back to how the rig leaves the station: full tank, tank-to-pump open, preconnect 1 charged at 125 PSI.
func reset_pump() -> void:
	tank_gal = TANK_CAPACITY_GAL
	intake_tank_open = true
	intake_hydrant_open = false
	throttle_psi = QUICK_CHARGE_PSI
	for d_id: String in discharge_levers:
		discharge_levers[d_id] = 1.0 if d_id == "preconnect_1" else 0.0
		_discharge_gpm[d_id] = 0.0
		_discharge_flow_hold[d_id] = 0.0
	_init_steady_state()
	_recompute_total_gpm()
	_push_3d_telemetry()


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
# FRAME LOOP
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

	_ensure_hardware()
	step_gauge_springs(delta)
	if _hw_root == null:
		return
	if is_panel_open:
		_step_triggers(delta)
		_step_operator_view(delta)
	else:
		_step_on_foot_hover()
	if is_panel_open or _is_watched():
		_anim_t += delta
		_animate_hardware(delta)
		_update_leds()
		_oled_accum += delta
		if _oled_accum >= 0.1:
			_oled_accum = 0.0
			_refresh_oled()
	_update_callout()


func _is_watched() -> bool:
	if not _hw_root.is_inside_tree():
		return false
	var cam := _hw_root.get_viewport().get_camera_3d()
	return cam == null or cam.global_position.distance_squared_to(_hw_root.global_position) < AWAKE_RANGE_M * AWAKE_RANGE_M


func _push_3d_telemetry() -> void:
	if cab_upgrade != null and is_instance_valid(cab_upgrade) and cab_upgrade.has_method("update_pump_panel_telemetry"):
		cab_upgrade.update_pump_panel_telemetry(
			intake_psi,
			master_discharge_psi,
			tank_gal,
			hydrant_supply_flowing,
			get_active_discharge_count()
		)


# =============================================================================
# DIRECT MANIPULATION: POINTER, KEYBOARD & GAMEPAD
# =============================================================================

func _input(event: InputEvent) -> void:
	var used := _panel_input(event) if is_panel_open else _on_foot_input(event)
	if used and is_inside_tree():
		get_viewport().set_input_as_handled()


func _panel_input(event: InputEvent) -> bool:
	if event is InputEventScreenTouch:
		return _touch_button(event as InputEventScreenTouch)
	if event is InputEventScreenDrag:
		return _touch_drag(event as InputEventScreenDrag)
	# Godot repeats every touch as a mouse event. The touch has been handled; only the HUD buttons want the copy.
	if event is InputEventMouse and event.device == InputEvent.DEVICE_ID_EMULATION:
		return false
	if event is InputEventMouseMotion:
		var mm := event as InputEventMouseMotion
		if mm.relative.is_zero_approx():
			return false
		_using_pad = false
		var view := _panel_root.get_viewport_rect().size
		_parallax_goal = (mm.position / view - Vector2(0.5, 0.5)) * 2.0
		if _drag_id != "":
			_drag_by(mm.relative)
			return true
		_set_hover(pick_control_at_screen(mm.position))
		return false
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed:
			_using_pad = false
			_set_hover(pick_control_at_screen(mb.position))    # A touch arrives with no motion before it
		return _pointer_button(mb)
	if event is InputEventJoypadButton:
		return _handle_pad_button(event as InputEventJoypadButton)
	if event is InputEventJoypadMotion:
		return _handle_pad_axis(event as InputEventJoypadMotion)
	if event is InputEventKey and event.pressed:
		return _handle_key(event as InputEventKey)
	return false


# --- Touch: fingers on the 3D hardware ---------------------------------------

static func _is_touch_platform() -> bool:
	return DisplayServer.is_touchscreen_available() or OS.has_feature("web_ios") or OS.has_feature("web_android") \
		or OS.has_feature("ios") or OS.has_feature("android")


## Tap works a control the way a click does. Claims every finger, so none reaches the game behind the panel.
func _touch_button(te: InputEventScreenTouch) -> bool:
	if te.pressed:
		set_touch_ui(true)
		if _touch_idx != -1:
			return true
		_touch_idx = te.index
		_touch_last = te.position
		_touch_from = te.position
		_touch_axis = -1
		_touch_angle = 0.0
		_touch_turning = false
		_using_pad = false
		_touch_on_pill = _on_step_back(te.position, TOUCH_GAP_PT * _u())
		if not _touch_on_pill:
			_set_hover(pick_control_for_touch(te.position))
			_press_control(_hover_id)
		return true
	if te.index != _touch_idx:
		return true
	_touch_idx = -1
	if _touch_on_pill:
		_touch_on_pill = false
		if _on_step_back(te.position, TOUCH_GAP_PT * _u()) and not te.canceled:
			toggle_panel(0)
		return true
	var id := _drag_id
	_drag_id = ""
	if id != "" and not _drag_moved and not te.canceled:
		activate_control(id)
	return true


func _touch_drag(de: InputEventScreenDrag) -> bool:
	if de.index != _touch_idx:
		return true
	var prev := _touch_last
	_touch_last = de.position                                  # Positions, not `relative`: nothing is lost to a dropped event
	if _drag_id == "" or _touch_on_pill:
		return true
	if not _drag_moved:
		var off := de.position - _touch_from
		if off.length() < TOUCH_TAP_PT * _u():
			return true
		_drag_moved = true
		_touch_axis = 0 if absf(off.x) >= absf(off.y) else 1
		prev = _touch_from
	var rel := de.position - prev
	if _drag_id == "governor":
		var turn := _governor_turn(prev, de.position)
		_touch_angle += turn
		_touch_turning = _touch_turning or absf(_touch_angle) > TOUCH_TURN_RAD
		_drag_governor(rad_to_deg(turn) * MAX_PUMP_PSI / (KNOB_SWEEP_DEG * 2.0) if _touch_turning else (rel.x - rel.y) * TOUCH_PSI_PER_PT / _u())
	else:
		_drag_handle(rel[_touch_axis] / (TOUCH_HANDLE_DRAG_PT * _u()))
	return true


## Clockwise angle the finger went round the governor between two screen points, rad.
func _governor_turn(from: Vector2, to: Vector2) -> float:
	var at: Vector3 = CONTROL_POS["governor"]
	var centre := _panel_cam.unproject_position(_hw_root.global_transform * (at + Vector3(-0.024, 0.0, 0.0)))
	var a := from - centre
	var b := to - centre
	if minf(a.length(), b.length()) < TOUCH_TURN_MIN_PT * _u():
		return 0.0
	return a.angle_to(b)


func _on_step_back(screen_pos: Vector2, reach: float = 0.0) -> bool:
	for b: Button in [_touch_pill, _btn_step_back]:
		if b != null and b.is_visible_in_tree() and b.get_global_rect().grow(reach).has_point(screen_pos):
			return true
	return false


## The control under a fingertip: an exact hit first, else the nearest outline within reach.
func pick_control_for_touch(screen_pos: Vector2) -> String:
	var exact := pick_control_at_screen(screen_pos)
	if exact != "" or _panel_cam == null or not _panel_cam.is_inside_tree():
		return exact
	var best := ""
	var best_d := TOUCH_SLOP_PT * _u()
	for id in CONTROL_ORDER:
		var r := get_control_screen_rect(id)
		var grown := Rect2(r.get_center() - r.size * 0.5 * TOUCH_HIT_SCALE, r.size * TOUCH_HIT_SCALE)
		var d := screen_pos.distance_to(screen_pos.clamp(grown.position, grown.end))
		if d == 0.0:                                           # Inside an enlarged outline beats any near miss
			d = -1.0 / (1.0 + screen_pos.distance_to(r.get_center()))
		if d < best_d:
			best_d = d
			best = id
	return best


## Where a control is on screen in the close-up view, in canvas pixels.
func get_control_screen_rect(id: String) -> Rect2:
	if _panel_cam == null or not _panel_cam.is_inside_tree() or not CONTROL_POS.has(id):
		return Rect2()
	var box := _control_box(id)
	var r := Rect2(_panel_cam.unproject_position(_hw_root.global_transform * box.get_endpoint(0)), Vector2.ZERO)
	for i in range(1, 8):
		r = r.expand(_panel_cam.unproject_position(_hw_root.global_transform * box.get_endpoint(i)))
	return r


## Crosshair use without stepping up. Only claims the mouse while a control is under the crosshair.
func _on_foot_input(event: InputEvent) -> bool:
	if _drag_id != "" and event is InputEventMouseMotion:
		_drag_by((event as InputEventMouseMotion).relative)
		return true
	if event is InputEventMouseButton and (_hover_id != "" or _drag_id != "") and not _hover_pinned:
		return _pointer_button(event as InputEventMouseButton)
	return false


func _pointer_button(mb: InputEventMouseButton) -> bool:
	match mb.button_index:
		MOUSE_BUTTON_LEFT:
			if mb.pressed:
				return _press_control(_hover_id)
			if _drag_id != "":
				var id := _drag_id
				_drag_id = ""
				if not _drag_moved:
					activate_control(id)
				return true
		MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN:
			if mb.pressed and (_hover_id == "governor" or discharge_levers.has(_hover_id)):
				var dir := 1.0 if mb.button_index == MOUSE_BUTTON_WHEEL_UP else -1.0
				_adjust_control(_hover_id, WHEEL_PSI * dir, WHEEL_FRAC * dir)
				return true
	return false


func _press_control(id: String) -> bool:
	if id == "":
		return false
	if id == "governor" or discharge_levers.has(id):
		_drag_id = id
		_drag_value = throttle_psi if id == "governor" else float(discharge_levers[id])
		_drag_travel = 0.0
		_drag_moved = false
	else:
		activate_control(id)
	return true


## T-handles: right or down pulls out, left or up pushes in. Governor: right or up turns clockwise.
func _drag_by(rel: Vector2) -> void:
	_drag_travel += rel.length()
	if not _drag_moved and _drag_travel < CLICK_SLOP_PX:
		return
	_drag_moved = true
	if _drag_id == "governor":
		_drag_governor((rel.x - rel.y) * KNOB_PSI_PER_PX)
	else:
		_drag_handle((rel.x if absf(rel.x) >= absf(rel.y) else rel.y) / HANDLE_DRAG_PX)


func _drag_governor(psi_step: float) -> void:
	_drag_value = clampf(_drag_value + psi_step, 0.0, MAX_PUMP_PSI)
	var psi := roundf(_drag_value)
	if floorf(psi / 10.0) != floorf(throttle_psi / 10.0):
		_play_detent(false)
	_move_throttle(psi)


func _drag_handle(frac_step: float) -> void:
	_drag_value = clampf(_drag_value + frac_step, 0.0, 1.0)
	if floorf(_drag_value * 10.0) != floorf(float(discharge_levers[_drag_id]) * 10.0):
		_play_detent(_drag_value <= 0.0 or _drag_value >= 1.0)
	_move_discharge(_drag_id, _drag_value)


## Works one control the way a click does: snaps a T-handle, moves a valve, flips the switch or pushes a button.
func activate_control(id: String) -> void:
	match id:
		"tank":
			set_intake("tank", not intake_tank_open)
		"hydrant":
			set_intake("hydrant", not intake_hydrant_open)
		"quick_125":
			quick_charge_attack(false)
		"idle", "max":
			_press_t[id] = 1.0
			_play_detent(true)
			_move_throttle(0.0 if id == "idle" else MAX_PUMP_PSI)
		_:
			if discharge_levers.has(id):
				set_discharge(id, 1.0 if float(discharge_levers[id]) < 0.5 else 0.0)


## One step on the governor or a T-handle. Anything else falls through to the governor.
func _adjust_control(id: String, psi_step: float, frac_step: float) -> void:
	if discharge_levers.has(id):
		set_discharge(id, snappedf(float(discharge_levers[id]) + frac_step, 0.01))
	else:
		set_throttle_psi(throttle_psi + psi_step)


func _handle_key(ke: InputEventKey) -> bool:
	var big := 2.5 if ke.shift_pressed else 1.0
	match ke.keycode:                                          # These repeat while held
		KEY_UP:
			set_throttle_psi(throttle_psi + 10.0 * big)
			return true
		KEY_DOWN:
			set_throttle_psi(throttle_psi - 10.0 * big)
			return true
	if ke.echo:
		return false
	match ke.keycode:
		KEY_ESCAPE, KEY_E, KEY_P:
			toggle_panel(0)
		KEY_Q:
			quick_charge_attack(false)
		KEY_ENTER, KEY_KP_ENTER, KEY_SPACE:
			activate_control(_hover_id)
		KEY_LEFT:
			_move_focus(-1)
		KEY_RIGHT:
			_move_focus(1)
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
		_:
			return false
	return true


## Returns true for every button the panel owns, presses and releases alike, so none of them leaks to a focused widget.
func _handle_pad_button(event: InputEventJoypadButton) -> bool:
	if event.pressed:
		_using_pad = true
	match event.button_index:
		JOY_BUTTON_B:
			if event.pressed:
				_pad_b_down = true
			elif _pad_b_down:
				toggle_panel(0)
		JOY_BUTTON_A:
			if event.pressed:
				if _hover_id == "":
					_move_focus(1)
				else:
					activate_control(_hover_id)
		JOY_BUTTON_X:
			if event.pressed:
				quick_charge_attack(false)
		JOY_BUTTON_DPAD_UP:
			if event.pressed:
				_adjust_control(_hover_id, PAD_STEP_PSI, PAD_STEP_FRAC)
		JOY_BUTTON_DPAD_DOWN:
			if event.pressed:
				_adjust_control(_hover_id, -PAD_STEP_PSI, -PAD_STEP_FRAC)
		JOY_BUTTON_DPAD_RIGHT:
			if event.pressed:
				_move_focus(1)
		JOY_BUTTON_DPAD_LEFT:
			if event.pressed:
				_move_focus(-1)
		_:
			return false
	return true


func _handle_pad_axis(event: InputEventJoypadMotion) -> bool:
	match event.axis:
		JOY_AXIS_LEFT_X:
			_stick.x = event.axis_value
		JOY_AXIS_LEFT_Y:
			_stick.y = event.axis_value
		JOY_AXIS_TRIGGER_LEFT:
			_triggers.x = event.axis_value
			return true
		JOY_AXIS_TRIGGER_RIGHT:
			_triggers.y = event.axis_value
			return true
		_:
			return false
	# One push of the stick is one step. It has to come back towards the middle before the next.
	if _stick.length() < 0.35:
		_stick_latched = false
	elif not _stick_latched and _stick.length() > 0.6:
		_stick_latched = true
		_using_pad = true
		if absf(_stick.x) >= absf(_stick.y):
			_move_focus(1 if _stick.x > 0.0 else -1)
		else:
			_move_focus_row(_stick.y > 0.0)
	return true


func _step_triggers(delta: float) -> void:
	var pull := _triggers.y - _triggers.x
	if absf(pull) < 0.12:
		_trigger_accum = 0.0
		return
	_using_pad = true
	_trigger_accum += pull * delta
	if discharge_levers.has(_hover_id):
		_move_discharge(_hover_id, float(discharge_levers[_hover_id]) + pull * delta * TRIGGER_FRAC_PER_S)
	else:
		_move_throttle(throttle_psi + pull * delta * TRIGGER_PSI_PER_S)
	if absf(_trigger_accum) > 0.11:
		_trigger_accum = 0.0
		_play_detent(false)


func _move_focus(step: int) -> void:
	var at := CONTROL_ORDER.find(_hover_id)
	if at < 0:
		at = 0
	else:
		at = posmod(at + step, CONTROL_ORDER.size())
	_set_hover(CONTROL_ORDER[at])
	_play_detent(false)


func _move_focus_row(down: bool) -> void:
	var at := CONTROL_ORDER.find(_hover_id)
	if at < 0:
		_move_focus(1)
		return
	if (at < UPPER_ROW_COUNT) != down:
		return                                                 # Already in that row
	var z: float = CONTROL_POS[_hover_id].z
	var best := ""
	var best_d := INF
	for i in CONTROL_ORDER.size():
		if (i < UPPER_ROW_COUNT) == down:
			continue
		var d := absf(CONTROL_POS[CONTROL_ORDER[i]].z - z)
		if d < best_d:
			best_d = d
			best = CONTROL_ORDER[i]
	_set_hover(best)
	_play_detent(false)


func _set_hover(id: String) -> void:
	_hover_pinned = false
	_hover_id = id


# =============================================================================
# PICKING: ANALYTIC RAY VS. CONTROL BOXES (NO PHYSICS COLLIDERS)
# =============================================================================

func pick_control_at_screen(screen_pos: Vector2) -> String:
	if _panel_cam == null or not _panel_cam.is_inside_tree():
		return ""
	if _on_step_back(screen_pos):
		return ""
	return pick_control(_panel_cam.project_ray_origin(screen_pos), _panel_cam.project_ray_normal(screen_pos), 4.0)


## Nearest control hit by a world-space ray coming from the operator's side, or "".
func pick_control(origin: Vector3, dir: Vector3, reach: float) -> String:
	if _hw_root == null or not _hw_root.is_inside_tree():
		return ""
	var inv := _hw_root.global_transform.affine_inverse()
	var o := inv * origin
	var d := (inv.basis * dir).normalized()
	if o.x >= 0.0 or d.x <= 0.05:
		return ""
	var best := ""
	var best_d := reach
	for id in CONTROL_ORDER:
		var hit: Variant = _control_box(id).intersects_ray(o, d)
		if hit is Vector3:
			var dist := o.distance_to(hit as Vector3)
			if dist < best_d:
				best_d = dist
				best = id
	return best


## Pick box of a control at its shown position, from the panel face out to its front.
func _control_box(id: String) -> AABB:
	var at: Vector3 = CONTROL_POS[id]
	var half: Vector2 = CONTROL_HALF[id]
	var front := _control_front(id)
	return AABB(Vector3(-front, at.y - half.x, at.z - half.y), Vector3(front, half.x * 2.0, half.y * 2.0))


func _control_front(id: String) -> float:
	if discharge_levers.has(id):
		return _slide_out(id) + GRIP_OFFSET + 0.014
	match id:
		"tank", "hydrant": return _slide_out(id) + 0.022
		"governor": return 0.034
		"quick_125": return 0.050
	return 0.014


func _slide_out(id: String) -> float:
	var stroke := HANDLE_SLIDE if discharge_levers.has(id) else KNOB_SLIDE
	return lerpf(stroke.x, stroke.y, float(_pos.get(id, 0.0)))


func _get_player() -> Node:
	var host := get_parent()
	var p: Variant = host.get("player") if host != null else null
	return p as Node if is_instance_valid(p) and p is Node and "external_camera" in p else null


func _step_on_foot_hover() -> void:
	if _drag_id != "" and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		return                                                 # Keep hold of the handle until the button comes up
	_drag_id = ""
	if _hover_pinned:
		return
	var id := ""
	var p := _get_player()
	if p != null and _can_work_on_foot(p):
		var ray: Dictionary = p.call("get_crosshair_ray")
		id = pick_control(ray["origin"], ray["dir"], PANEL_INTERACT_RADIUS_M)
	if id != _hover_id:
		_set_hover(id)


## Empty hands only: with a tool or nozzle the same button swings or flows water.
func _can_work_on_foot(p: Node) -> bool:
	return p.get("is_active") == true and p.get("input_blocked") != true and p.get("external_camera") != true \
		and p.get("is_god_mode") != true and p.get("is_carrying_victim") != true \
		and str(p.get("equipped_tool_id")) == "" and p.get("carried_object") == null \
		and (p.get("require_mouse_capture") == false or Input.mouse_mode == Input.MOUSE_MODE_CAPTURED) \
		and near_pump_panel((p as Node3D).global_position)


func _cycle_discharge(discharge_id: String, backwards: bool = false) -> void:
	var cur := float(discharge_levers.get(discharge_id, 0.0))
	if backwards:
		set_discharge(discharge_id, 1.0 if cur < 0.25 else (0.0 if cur < 0.75 else 0.5))
	elif cur < 0.25:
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
# CLOSE-UP OPERATOR CAMERA
# =============================================================================

func _enter_operator_view() -> void:
	if _panel_cam == null or not _panel_cam.is_inside_tree():
		return
	_prev_cam = _panel_cam.get_viewport().get_camera_3d()
	_view_player = _get_player()
	if _view_player != null:
		_view_player_external = _view_player.get("external_camera") == true
		_view_player.set("external_camera", true)              # Otherwise it takes `current` back every frame
	_view_t = 1.0
	_parallax = Vector2.ZERO
	_parallax_goal = Vector2.ZERO
	_panel_cam.cull_mask = VIEW_LAYERS
	if _prev_cam != null:
		if _prev_cam.cull_mask & LAYER_EXTERIOR:
			_panel_cam.cull_mask = _prev_cam.cull_mask
		_panel_cam.far = _prev_cam.far
		_panel_cam.environment = _prev_cam.environment
		_panel_cam.attributes = _prev_cam.attributes
		_view_from = _hw_root.global_transform.affine_inverse() * _prev_cam.global_transform
		_view_from_fov = _prev_cam.fov
		# Glide in from where the operator stands. A camera across the street or behind the panel cuts instead.
		if _view_from.origin.x < -0.3 and _view_from.origin.length() < 6.0:
			_view_t = 0.0
	_panel_cam.make_current()
	_step_operator_view(0.0)


func _leave_operator_view() -> void:
	if is_instance_valid(_view_player):
		_view_player.set("external_camera", _view_player_external)
	_view_player = null
	if is_instance_valid(_panel_cam) and _panel_cam.is_inside_tree() and _panel_cam.current:
		if is_instance_valid(_prev_cam) and _prev_cam.is_inside_tree():
			_prev_cam.make_current()
		else:
			_panel_cam.clear_current(true)
	_prev_cam = null


func _step_operator_view(delta: float) -> void:
	if _panel_cam == null or not _panel_cam.is_inside_tree():
		return
	if is_instance_valid(_view_player):
		# The firefighter stands right where this camera floats. Their own _process shows them again on the way out.
		var body := _view_player.get("body_mesh") as Node3D
		if body != null:
			body.visible = false
	_parallax = _parallax.lerp(_parallax_goal.limit_length(1.2), 1.0 - exp(-5.0 * delta))
	var breathe := Vector2(sin(_anim_t * 0.9), sin(_anim_t * 0.63)) * 0.0022
	var at := VIEW_POS + Vector3(0.0, -_parallax.y * 0.018 + breathe.y, _parallax.x * 0.026 + breathe.x)
	var phone := _touch_ui or _standalone
	var goal := Transform3D(Basis.looking_at((VIEW_TARGET if phone else VIEW_TARGET_DESKTOP) - at, Vector3.UP), at)
	var size := _panel_cam.get_viewport().get_visible_rect().size
	var need := rad_to_deg(2.0 * atan(VIEW_HALF_WIDTH * size.y / (absf(VIEW_POS.x) * maxf(size.x, 1.0))))
	var base_fov := VIEW_FOV if phone else VIEW_FOV_DESKTOP
	var fov := clampf(need, base_fov, 100.0)
	_view_t = minf(1.0, _view_t + delta / VIEW_BLEND_S)
	var k := smoothstep(0.0, 1.0, _view_t)
	_panel_cam.transform = goal if k >= 1.0 else _view_from.interpolate_with(goal, k)
	_panel_cam.fov = lerpf(_view_from_fov, fov, k)


# =============================================================================
# 3D HARDWARE
# =============================================================================

## Mounts the live hardware once the pump root exists. `standalone_ok` lets a scene without Engine9CabUpgrade (the
## phone edition) get its own faceplate the first time the operator steps up.
func _ensure_hardware(standalone_ok: bool = false) -> void:
	if is_instance_valid(_hw_root):
		return
	_hw_root = null
	var mount: Node3D = null
	if is_instance_valid(cab_upgrade) and cab_upgrade.has_method("get_pump_root"):
		mount = cab_upgrade.call("get_pump_root") as Node3D
	elif standalone_ok:
		mount = _build_standalone_panel()
	if mount != null:
		_build_hardware(mount)


func _build_hardware(mount: Node3D) -> void:
	_hw_root = Node3D.new()
	_hw_root.name = "PumpPanel_LiveHardware"
	mount.add_child(_hw_root)
	_moving.clear()
	_collars.clear()
	_needles.clear()
	_leds.clear()

	var chrome := _make_mat(Color(0.84, 0.85, 0.87), 1.0, 0.11)
	var black := _make_mat(Color(0.035, 0.037, 0.042), 0.45, 0.42)
	_build_needles(black)
	_build_handles(chrome, black)
	_build_intakes(chrome)
	_build_governor(chrome, black)
	_build_oled()

	var torus := TorusMesh.new()
	torus.inner_radius = 0.95
	torus.outer_radius = 1.05
	torus.rings = 48
	torus.ring_segments = 8
	var gold := _make_mat(Color(1.0, 0.72, 0.16), 0.0, 0.4)
	gold.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	gold.emission_enabled = true
	gold.emission = Color(1.0, 0.66, 0.12)
	gold.emission_energy_multiplier = 1.6
	_highlight = _add_mesh(_hw_root, "Highlight_Ring", torus, gold)
	_highlight.visible = false

	_panel_cam = Camera3D.new()
	_panel_cam.name = "PumpPanel_OperatorCam"
	_panel_cam.near = 0.03
	_panel_cam.fov = VIEW_FOV if _touch_ui or _standalone else VIEW_FOV_DESKTOP
	_panel_cam.position = VIEW_POS
	_hw_root.add_child(_panel_cam)

	for id in CONTROL_ORDER:
		_pos[id] = _goal_pos(id)
	_animate_hardware(0.0)
	_pose_needles()
	_update_leds()
	_refresh_oled()


func _build_needles(hub_mat: Material) -> void:
	var red := _make_mat(Color(0.86, 0.03, 0.02), 0.0, 0.35)
	red.emission_enabled = true
	red.emission = Color(1.0, 0.06, 0.02)
	red.emission_energy_multiplier = 0.55
	red.cull_mode = BaseMaterial3D.CULL_DISABLED
	var big := _needle_mesh(0.0360, 0.0110, 0.0046)
	var small := _needle_mesh(0.0190, 0.0060, 0.0030)
	var big_hub := _lathe([Vector2(0.0058, 0.0), Vector2(0.0058, 0.0026), Vector2(0.0040, 0.0040), Vector2(0.0, 0.0040)], 16)
	var small_hub := _lathe([Vector2(0.0034, 0.0), Vector2(0.0034, 0.0022), Vector2(0.0022, 0.0032), Vector2(0.0, 0.0032)], 12)
	var specs := [
		["intake", "Needle_MasterIntake", Vector3(-0.0175, 0.305, PUMP_ZC - 0.14)],
		["master", "Needle_MasterDischarge", Vector3(-0.0175, 0.305, PUMP_ZC + 0.14)],
	]
	for i in DISCHARGE_SPECS.size():
		var id: String = DISCHARGE_SPECS[i]["id"]
		specs.append([id, "Needle_Line%d" % i, Vector3(-0.0175, 0.125, CONTROL_POS[id].z)])
	for sp: Array in specs:
		var pivot := _add_pivot(sp[1], sp[2])
		var is_master: bool = sp[0] == "intake" or sp[0] == "master"
		_add_mesh(pivot, "Blade", big if is_master else small, red)
		_add_mesh(pivot, "Hub", big_hub if is_master else small_hub, hub_mat)
		_needles[sp[0]] = pivot


func _build_handles(chrome: Material, black: Material) -> void:
	# The shaft reaches back through the flange even at full stroke. Ahead of it: grip collar and centre boss.
	var shaft := _lathe([
		Vector2(0.0075, -0.110), Vector2(0.0075, GRIP_OFFSET - 0.018), Vector2(0.0105, GRIP_OFFSET - 0.016),
		Vector2(0.0105, GRIP_OFFSET + 0.0135), Vector2(0.0075, GRIP_OFFSET + 0.0165), Vector2(0.0, GRIP_OFFSET + 0.0165),
	], 18)
	var collar := _lathe([
		Vector2(0.0120, 0.0), Vector2(0.0135, 0.002), Vector2(0.0135, 0.011), Vector2(0.0115, 0.013), Vector2(0.0078, 0.013),
	], 36, 0.10, 6)
	var bar := CapsuleMesh.new()
	bar.radius = 0.0122
	bar.height = 0.094
	bar.radial_segments = 16
	bar.rings = 6
	for i in DISCHARGE_SPECS.size():
		var spec := DISCHARGE_SPECS[i]
		var id: String = spec["id"]
		var at: Vector3 = CONTROL_POS[id]
		var slide := _add_pivot("THandle_%s" % id, at)
		_add_mesh(slide, "Shaft", shaft, chrome)
		var grip := _add_mesh(slide, "Grip", bar, _make_mat(spec["color"], 0.30, 0.28))
		grip.position = Vector3(-GRIP_OFFSET, 0.0, 0.0)
		grip.rotation.x = PI * 0.5
		_moving[id] = slide
		_collars[id] = _add_mesh(_hw_root, "TwistLock_%s" % id, collar, black)
		(_collars[id] as Node3D).position = at + Vector3(-0.018, 0.0, 0.0)
		_add_led(id, at + Vector3(-0.004, 0.038, 0.036), 0.0055)


func _build_intakes(chrome: Material) -> void:
	var stem := _lathe([Vector2(0.0060, -0.075), Vector2(0.0060, 0.004)], 14)
	var mushroom := _lathe([
		Vector2(0.0070, 0.0), Vector2(0.0165, 0.004), Vector2(0.0190, 0.008), Vector2(0.0190, 0.013),
		Vector2(0.0150, 0.0185), Vector2(0.0080, 0.0205), Vector2(0.0, 0.0210),
	], 28)
	for id: String in ["tank", "hydrant"]:
		var slide := _add_pivot("PullKnob_%s" % id, CONTROL_POS[id])
		_add_mesh(slide, "Stem", stem, chrome)
		var col := Color(0.74, 0.03, 0.03) if id == "tank" else Color(0.02, 0.50, 0.24)
		_add_mesh(slide, "Knob", mushroom, _make_mat(col, 0.30 if id == "tank" else 0.65, 0.24))
		_moving[id] = slide
		_add_led(id, CONTROL_POS[id] + Vector3(-0.004, 0.018, -0.029), 0.0048)

	# QUICK 125: bat-handle toggle pivoting just proud of its bushing
	var q_at: Vector3 = CONTROL_POS["quick_125"]
	var bat := _lathe([
		Vector2(0.0030, 0.0), Vector2(0.0034, 0.014), Vector2(0.0056, 0.030), Vector2(0.0056, 0.035),
		Vector2(0.0034, 0.0385), Vector2(0.0, 0.0390),
	], 16)
	var toggle := _add_pivot("Toggle_quick_125", q_at + Vector3(-0.008, 0.0, 0.0))
	_add_mesh(toggle, "Bat", bat, chrome)
	_moving["quick_125"] = toggle
	_add_led("quick_125", q_at + Vector3(-0.004, 0.018, -0.029), 0.0048)


func _build_governor(chrome: Material, black: Material) -> void:
	var at: Vector3 = CONTROL_POS["governor"]
	var knob := _add_pivot("Governor_Knob", at + Vector3(-0.003, 0.0, 0.0))
	_add_mesh(knob, "Body", _lathe([
		Vector2(0.0225, 0.0), Vector2(0.0225, 0.019), Vector2(0.0205, 0.0225), Vector2(0.0160, 0.0240), Vector2(0.0, 0.0240),
	], 72, 0.035, 18), black)
	var stripe := BoxMesh.new()
	stripe.size = Vector3(0.0024, 0.0150, 0.0032)
	var red := _make_mat(Color(0.95, 0.06, 0.03), 0.0, 0.35)
	red.emission_enabled = true
	red.emission = Color(1.0, 0.08, 0.03)
	red.emission_energy_multiplier = 1.1
	_add_mesh(knob, "Indicator", stripe, red).position = Vector3(-0.0245, 0.0125, 0.0)
	_moving["governor"] = knob

	var ring := TorusMesh.new()
	ring.inner_radius = 0.0245
	ring.outer_radius = 0.0278
	ring.rings = 40
	ring.ring_segments = 8
	_gov_ring_mat = _make_led_mat()
	var ring_mi := _add_mesh(_hw_root, "Governor_StatusRing", ring, _gov_ring_mat)
	ring_mi.position = at + Vector3(-0.003, 0.0, 0.0)
	ring_mi.rotation.z = PI * 0.5

	var cap := BoxMesh.new()
	cap.size = Vector3(0.010, 0.017, 0.036)
	var frame := BoxMesh.new()
	frame.size = Vector3(0.004, 0.022, 0.041)
	for id: String in ["idle", "max"]:
		var b_at: Vector3 = CONTROL_POS[id]
		_add_mesh(_hw_root, "ButtonFrame_%s" % id, frame, chrome).position = b_at + Vector3(-0.003, 0.0, 0.0)
		var pivot := _add_pivot("Button_%s" % id, b_at)
		var m := _make_mat(Color(0.05, 0.20, 0.72) if id == "idle" else Color(0.66, 0.03, 0.06), 0.0, 0.55)
		m.emission_enabled = true
		m.emission = Color(0.10, 0.36, 1.0) if id == "idle" else Color(1.0, 0.06, 0.10)
		_add_mesh(pivot, "Cap", cap, m).position.x = -0.006
		_moving[id] = pivot
		_leds[id] = m


func _build_oled() -> void:
	# On a phone the screen is a third of its texels wide: without mipmaps the digits break up
	var mips := _touch_ui or _standalone or _is_touch_platform()
	_oled_img = Image.create_empty(OLED_W, OLED_H, mips, Image.FORMAT_RGB8)
	_oled_tex = ImageTexture.create_from_image(_oled_img)
	_oled_shown = []
	var quad := QuadMesh.new()
	quad.size = Vector2(0.144, 0.063)
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_texture = _oled_tex
	m.albedo_color = Color(1.25, 1.25, 1.25)
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS if mips else BaseMaterial3D.TEXTURE_FILTER_LINEAR
	var mi := _add_mesh(_hw_root, "Governor_OLED", quad, m)
	mi.position = Vector3(-0.0035, -0.2085, -0.060)
	mi.rotation.y = -PI * 0.5                                  # Faces -X with its right edge toward +Z


## Plain faceplate for a scene without the cab upgrade. Uses the real panel GLB when that build ships it.
func _build_standalone_panel() -> Node3D:
	var host: Node3D = null
	if is_instance_valid(engine9):
		host = engine9.visual_pivot if engine9.visual_pivot != null else engine9
	elif get_parent() != null:
		# The phone edition draws its rig on a pivot of its own
		host = get_parent().get("engine9_visual") as Node3D
		if host == null:
			host = get_parent().get("engine9_body") as Node3D
	if host == null or not host.is_inside_tree():
		return null
	var root := Node3D.new()
	root.name = "PumpPanel_Standalone"
	root.position = FALLBACK_PANEL_LOCAL_POS + STANDALONE_OUTSET
	root.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF      # Its handles are animated per frame
	host.add_child(root)
	_standalone = true
	var panel_glb := PANEL_GLB_MOBILE if ResourceLoader.exists(PANEL_GLB_MOBILE) else PANEL_GLB
	if ResourceLoader.exists(panel_glb):
		var inst := (load(panel_glb) as PackedScene).instantiate() as Node3D
		root.add_child(inst)
		for mi: MeshInstance3D in inst.find_children("*", "MeshInstance3D", true, false):
			mi.layers = LAYER_EXTERIOR
		return root

	var plate := BoxMesh.new()
	plate.size = Vector3(0.076, 1.0, 0.66)
	_add_mesh(root, "Faceplate", plate, _make_mat(Color(0.60, 0.62, 0.65), 0.55, 0.38)).position = Vector3(0.038, 0.0, PUMP_ZC)
	var bay := BoxMesh.new()
	bay.size = Vector3(0.002, 0.147, 0.230)
	_add_mesh(root, "GovernorBay", bay, _make_mat(Color(0.05, 0.055, 0.065), 0.1, 0.4)).position = Vector3(-0.001, -0.2265, -0.050)
	var white := _make_mat(Color(0.94, 0.95, 0.96), 0.0, 0.4)
	var ink := _make_mat(Color(0.05, 0.06, 0.08), 0.0, 0.6)
	var dials := [
		[Vector3(0.0, 0.305, PUMP_ZC - 0.14), 0.0475, "MASTER INTAKE", INTAKE_DIAL_MIN],
		[Vector3(0.0, 0.305, PUMP_ZC + 0.14), 0.0475, "MASTER DISCHARGE", 0.0],
	]
	for spec in DISCHARGE_SPECS:
		dials.append([Vector3(0.0, 0.125, CONTROL_POS[spec["id"]].z), 0.0255, "", 0.0])
		_add_label(root, str(spec["title"]).get_slice(" (", 0), CONTROL_POS[spec["id"]] + Vector3(-0.002, 0.093, 0.0), 0.014)
	for dial: Array in dials:
		var at: Vector3 = dial[0]
		var r: float = dial[1]
		_add_mesh(root, "Dial", _lathe([Vector2(r * 1.16, 0.0), Vector2(r * 1.16, 0.014), Vector2(r, 0.014)], 32), ink).position = at
		_add_mesh(root, "DialFace", _lathe([Vector2(r, 0.0139), Vector2(0.0, 0.0139)], 32), white).position = at
		if dial[2] != "":
			_add_label(root, dial[2], at + Vector3(-0.002, -0.087, 0.0), 0.014)
		for psi: float in [0.0, 100.0, 200.0, 300.0, 400.0]:
			var a := _dial_angle(psi, dial[3])
			_add_label(root, str(int(psi)), at + Vector3(-0.0145, cos(a) * r * 0.76, sin(a) * r * 0.76), r * 0.24, Color(0.05, 0.06, 0.08))
	for pair: Array in [["tank", "TANK"], ["hydrant", "HYDRANT"], ["quick_125", "QUICK 125"]]:
		_add_label(root, pair[1], CONTROL_POS[pair[0]] + Vector3(-0.002, 0.043, 0.0), 0.011)
	for pair: Array in [["idle", "IDLE"], ["max", "MAX"]]:
		_add_label(root, pair[1], CONTROL_POS[pair[0]] + Vector3(-0.003, 0.0205, 0.0), 0.009)
	_add_label(root, "PUMPBOSS GOVERNOR", Vector3(-0.003, -0.1645, -0.050), 0.010)
	return root


func _add_label(parent: Node3D, text: String, at: Vector3, height: float, col := Color(0.97, 0.98, 1.0)) -> void:
	var l := Label3D.new()
	l.text = text
	l.font_size = 48
	l.pixel_size = height / 48.0
	l.outline_size = 0 if col.v < 0.5 else 12
	l.modulate = col
	l.outline_modulate = Color(0.05, 0.06, 0.08)
	l.layers = LAYER_EXTERIOR
	l.position = at
	l.rotation.y = -PI * 0.5
	parent.add_child(l)


func _add_pivot(node_name: String, at: Vector3) -> Node3D:
	var n := Node3D.new()
	n.name = node_name
	n.position = at
	_hw_root.add_child(n)
	return n


func _add_mesh(parent: Node3D, node_name: String, mesh: Mesh, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.material_override = mat
	mi.layers = LAYER_EXTERIOR
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = DRAW_RANGE_M
	parent.add_child(mi)
	return mi


func _add_led(id: String, at: Vector3, radius: float) -> void:
	var s := SphereMesh.new()
	s.radius = radius
	s.height = radius * 2.0
	s.radial_segments = 12
	s.rings = 6
	_leds[id] = _make_led_mat()
	_add_mesh(_hw_root, "LED_%s" % id, s, _leds[id]).position = at


func _make_mat(col: Color, metallic: float, roughness: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.metallic = metallic
	m.roughness = roughness
	return m


func _make_led_mat() -> StandardMaterial3D:
	var m := _make_mat(Color(0.05, 0.06, 0.07), 0.0, 0.16)
	m.emission_enabled = true
	return m


## Solid of revolution about -X. Profile points are (radius, distance out from the panel), back to front.
## `lobe` deepens the rim into `lobes` grips.
func _lathe(profile: Array[Vector2], segs: int, lobe: float = 0.0, lobes: int = 0) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in profile.size() - 1:
		var p0 := profile[i]
		var p1 := profile[i + 1]
		var along := (p1 - p0).normalized()
		for j in segs:
			var quad: Array[Vector3] = []
			var nrm: Array[Vector3] = []
			for c: Vector2i in [Vector2i(0, 0), Vector2i(0, 1), Vector2i(1, 1), Vector2i(1, 0)]:
				var a := TAU * float(j + c.y) / float(segs)
				var p := p0 if c.x == 0 else p1
				var r := p.x * (1.0 + lobe * cos(a * lobes))
				quad.append(Vector3(-p.y, cos(a) * r, sin(a) * r))
				var tilt := lobe * lobes * sin(a * lobes)      # The rim's own slope, so each grip catches light
				nrm.append(Vector3(along.x, along.y * (cos(a) - tilt * sin(a)), along.y * (sin(a) + tilt * cos(a))).normalized())
			for t: Vector3i in [Vector3i(0, 1, 2), Vector3i(0, 2, 3)]:
				var face := (quad[t.z] - quad[t.x]).cross(quad[t.y] - quad[t.x])
				if face.length_squared() < 1e-18:
					continue                                   # Collapsed at the axis
				var order := [t.x, t.y, t.z] if face.dot(nrm[t.x] + nrm[t.y] + nrm[t.z]) > 0.0 else [t.x, t.z, t.y]
				for k: int in order:
					st.set_normal(nrm[k])
					st.add_vertex(quad[k])
	return st.commit()


## Tapered pointer along +Y with a raised ridge toward the operator.
func _needle_mesh(blade: float, tail: float, width: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var ridge0 := Vector3(-0.0022, -tail, 0.0)
	var ridge1 := Vector3(-0.0012, blade, 0.0)
	for side: float in [-0.5, 0.5]:
		var lo := Vector3(0.0, -tail, width * side)
		var hi := Vector3(0.0, blade, width * side * 0.22)
		for v: Vector3 in [lo, ridge0, ridge1, lo, ridge1, hi]:
			st.add_vertex(v)
	st.generate_normals()
	return st.commit()


# =============================================================================
# HARDWARE MOTION, LEDS & OLED
# =============================================================================

func _goal_pos(id: String) -> float:
	match id:
		"governor": return throttle_psi / MAX_PUMP_PSI
		"tank": return 1.0 if intake_tank_open else 0.0
		"hydrant": return 1.0 if intake_hydrant_open else 0.0
		"quick_125": return 1.0 if _is_quick_set() else 0.0
		"idle", "max": return 0.0
	return float(discharge_levers[id])


func _is_quick_set() -> bool:
	return _has_water_source() and float(discharge_levers["preconnect_1"]) >= 0.99 and absf(throttle_psi - QUICK_CHARGE_PSI) < 0.5


func _animate_hardware(delta: float) -> void:
	for id: String in _press_t:
		_press_t[id] = maxf(0.0, float(_press_t[id]) - delta * 4.5)
	for id in CONTROL_ORDER:
		var node: Node3D = _moving[id]
		var goal := _goal_pos(id)
		var cur := lerpf(float(_pos[id]), goal, 1.0 - exp(-(32.0 if id == _drag_id else 11.0) * delta))
		if absf(goal - cur) < 0.0005:
			cur = goal
		_pos[id] = cur
		if discharge_levers.has(id):
			node.position.x = -_slide_out(id)
			var locked := id != _drag_id and absf(goal - cur) < 0.01
			var collar: Node3D = _collars[id]
			collar.rotation.x = lerp_angle(collar.rotation.x, deg_to_rad(COLLAR_LOCK_DEG) if locked else 0.0, 1.0 - exp(-16.0 * delta))
			continue
		match id:
			"tank", "hydrant":
				node.position.x = -_slide_out(id)
			"governor":
				node.rotation.x = deg_to_rad(lerpf(-KNOB_SWEEP_DEG, KNOB_SWEEP_DEG, cur))
			"quick_125":
				# Negative about Z lifts the bat. A flip while it is already up dips it and lets it snap back.
				var dip := sin(float(_press_t[id]) * PI) * 0.7
				node.rotation.z = -deg_to_rad(lerpf(-TOGGLE_DEG, TOGGLE_DEG, cur * (1.0 - dip)))
			"idle", "max":
				node.position.x = BUTTON_TRAVEL * smoothstep(0.0, 0.5, float(_press_t[id]))
	_pose_highlight()


func _dial_angle(psi: float, dial_min: float) -> float:
	return deg_to_rad(lerpf(-DIAL_SWEEP_DEG, DIAL_SWEEP_DEG, (psi - dial_min) / (DIAL_MAX_PSI - dial_min)))


func _pose_needles() -> void:
	if _needles.is_empty() or not is_instance_valid(_hw_root):
		return
	_turn_needle("intake", _dial_angle(_disp_intake_psi, INTAKE_DIAL_MIN))
	_turn_needle("master", _dial_angle(_disp_master_psi, 0.0))
	for d_id: String in _disp_line_psi:
		_turn_needle(d_id, _dial_angle(float(_disp_line_psi[d_id]), 0.0))


func _turn_needle(key: String, angle: float) -> void:
	var n: Node3D = _needles[key]
	if absf(n.rotation.x - angle) > 0.0002:
		n.rotation.x = angle


func _pose_highlight() -> void:
	_highlight.visible = _hover_id != ""
	if _hover_id == "":
		return
	var at: Vector3 = CONTROL_POS[_hover_id]
	var half: Vector2 = CONTROL_HALF[_hover_id]
	var k := 1.04 + 0.05 * sin(_anim_t * 6.0)
	var out := 0.004
	if discharge_levers.has(_hover_id):
		out = _slide_out(_hover_id) + GRIP_OFFSET
	elif _hover_id == "tank" or _hover_id == "hydrant":
		out = _slide_out(_hover_id) + 0.010
	# The torus lies in its own XZ plane: map that onto the panel's YZ plane, stretched to the control's outline
	_highlight.transform = Transform3D(
		Basis(Vector3(0.0, half.x * k, 0.0), Vector3(-0.030, 0.0, 0.0), Vector3(0.0, 0.0, half.y * k)),
		Vector3(-out, at.y, at.z))


func _light(mat: StandardMaterial3D, col: Color, energy: float) -> void:
	mat.emission = col
	mat.emission_energy_multiplier = energy


func _update_leds() -> void:
	var off := Color(0.10, 0.12, 0.14)
	var pulse := 2.6 + 1.2 * sin(_anim_t * 8.0)
	var hydrant_active := intake_hydrant_open and hydrant_supply_flowing
	for d_id: String in discharge_levers:
		var psi := float(_discharge_psi[d_id])
		if float(discharge_levers[d_id]) <= 0.02:
			_light(_leds[d_id], off, 0.3)
		elif psi < 8.0:
			_light(_leds[d_id], Color(1.0, 0.56, 0.06), pulse)          # Open but dry
		elif float(_discharge_gpm[d_id]) > 1.0:
			_light(_leds[d_id], Color(0.10, 1.0, 0.52), pulse)          # Flowing
		else:
			_light(_leds[d_id], Color(0.06, 0.95, 0.32), 2.6)           # Charged

	if intake_tank_open and tank_gal > 0.1:
		_light(_leds["tank"], Color(0.06, 0.95, 0.30), 2.6)
	else:
		_light(_leds["tank"], Color(1.0, 0.08, 0.04), pulse if intake_tank_open else 1.8)
	if hydrant_active:
		_light(_leds["hydrant"], Color(0.06, 1.0, 0.38), 2.8)
	elif hydrant_supply_flowing:
		_light(_leds["hydrant"], Color(0.10, 0.84, 1.0), pulse)         # Supply waiting at a shut valve
	elif intake_hydrant_open:
		_light(_leds["hydrant"], Color(1.0, 0.56, 0.06), pulse)
	else:
		_light(_leds["hydrant"], off, 0.3)
	if _is_quick_set():
		_light(_leds["quick_125"], Color(0.06, 1.0, 0.34), 3.0)
	else:
		_light(_leds["quick_125"], off, 0.3)

	(_leds["idle"] as StandardMaterial3D).emission_energy_multiplier = 1.6 if throttle_psi <= 0.5 else 0.45
	(_leds["max"] as StandardMaterial3D).emission_energy_multiplier = 1.6 if throttle_psi >= MAX_PUMP_PSI - 0.5 else 0.45
	_light(_gov_ring_mat, Color(1.0, 0.56, 0.08) if throttle_psi > 170.0 else Color(0.08, 0.80, 1.0), 2.2 if throttle_psi > 0.5 else 0.5)


## Redraws the 256x112 governor screen, only when a figure on it has changed.
func _refresh_oled() -> void:
	if _oled_img == null:
		return
	var now := [roundi(throttle_psi), roundi(master_discharge_psi), roundi(intake_psi), roundi(total_gpm), roundi(tank_gal), _has_water_source()]
	if now == _oled_shown:
		return
	_oled_shown = now
	var cyan := Color(0.35, 0.90, 1.0)
	var green := Color(0.30, 1.0, 0.50)
	var amber := Color(1.0, 0.68, 0.18)
	var red := Color(1.0, 0.26, 0.18)
	if _touch_ui or _standalone:
		_draw_phone_oled(now, cyan, green, amber, red)
		return
	_oled_img.fill(Color(0.008, 0.016, 0.024))
	_oled_text("SET %d PSI" % now[0], 10, 8, 3, cyan)
	_oled_text("OUT %d PSI" % now[1], 10, 36, 3, red if now[1] < 8 else (amber if now[1] > 170 else green))
	_oled_img.fill_rect(Rect2i(8, 63, OLED_W - 16, 1), Color(0.14, 0.24, 0.30))
	if now[5]:
		_oled_text("IN %d PSI" % now[2], 10, 70, 2, cyan)
		_oled_text("%d GPM" % now[3], 146, 70, 2, green if now[3] > 0 else cyan)
	else:
		_oled_text("NO WATER SOURCE", 10, 70, 2, red)
	var tank_col := red if now[4] < 90 else green
	_oled_text("TANK %dG" % now[4], 10, 91, 2, tank_col)
	_oled_img.fill_rect(Rect2i(146, 92, 98, 12), Color(0.10, 0.16, 0.20))
	_oled_img.fill_rect(Rect2i(147, 93, int(96.0 * clampf(tank_gal / TANK_CAPACITY_GAL, 0.0, 1.0)), 10), tank_col)
	if _oled_img.has_mipmaps():
		_oled_img.generate_mipmaps()
	_oled_tex.update(_oled_img)


## Same figures for a phone: four even rows, all in the large digits.
func _draw_phone_oled(now: Array, cyan: Color, green: Color, amber: Color, red: Color) -> void:
	var line := Color(0.20, 0.34, 0.42)
	_oled_img.fill(Color8(0x02, 0x06, 0x0A))
	_oled_text("SET %d PSI" % now[0], 6, 5, 3, cyan)
	_oled_text("OUT %d PSI" % now[1], 6, 32, 3, red if now[1] < 8 else (amber if now[1] > 170 else green))
	if now[5]:
		_oled_text("IN %d" % now[2], 6, 59, 3, cyan)
		_oled_img.fill_rect(Rect2i(117, 59, 2, 21), line)
		_oled_text("%d GPM" % now[3] if now[3] < 1000 else "%dGPM" % now[3], 125, 59, 3, green if now[3] > 0 else cyan)
	else:
		_oled_text("NO SOURCE", 6, 59, 3, red)
	var tank_col := red if now[4] < 90 else green
	_oled_text("TANK %dG" % now[4], 6, 86, 3, tank_col)
	_oled_img.fill_rect(Rect2i(174, 86, 76, 21), line)
	_oled_img.fill_rect(Rect2i(176, 88, 72, 17), Color8(0x02, 0x06, 0x0A))
	_oled_img.fill_rect(Rect2i(176, 88, int(72.0 * clampf(tank_gal / TANK_CAPACITY_GAL, 0.0, 1.0)), 17), tank_col)
	if _oled_img.has_mipmaps():
		_oled_img.generate_mipmaps()
	_oled_tex.update(_oled_img)


func _oled_text(text: String, x: int, y: int, px: int, col: Color) -> void:
	for ch in text:
		var rows: Array = OLED_FONT.get(ch, [])
		for ry in rows.size():
			for rx in 5:
				if int(rows[ry]) & (16 >> rx):
					_oled_img.fill_rect(Rect2i(x + rx * px, y + ry * px, px, px), col)
		x += 6 * px


# =============================================================================
# HUD: HINT LINE & CONTROL CALLOUT
# =============================================================================

func _make_style(bg: Color, border: Color, pad_x: int, pad_y: int) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(5)
	sb.content_margin_left = pad_x
	sb.content_margin_right = pad_x
	sb.content_margin_top = pad_y
	sb.content_margin_bottom = pad_y
	return sb


func _build_hud() -> void:
	# Invisible, but it keeps clicks on the panel away from HUD buttons underneath
	_panel_root = Control.new()
	_panel_root.name = "PumpPanel_UI_Root"
	_panel_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_panel_root.mouse_filter = Control.MOUSE_FILTER_STOP
	_panel_root.visible = false
	add_child(_panel_root)

	_strip = PanelContainer.new()
	_strip.name = "HintStrip"
	_strip.grow_vertical = Control.GROW_DIRECTION_BEGIN
	_strip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_panel_root.add_child(_strip)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_strip.add_child(row)
	_strip_lbl = _add_hud_label(row, 12, Color(0.90, 0.94, 0.98))
	_btn_step_back = Button.new()                              # The only way out on a touch screen
	_btn_step_back.flat = true
	_btn_step_back.focus_mode = Control.FOCUS_NONE
	_btn_step_back.add_theme_font_size_override("font_size", 12)
	_btn_step_back.add_theme_color_override("font_color", Color(1.0, 0.80, 0.36))
	_btn_step_back.pressed.connect(func() -> void: toggle_panel(0))
	row.add_child(_btn_step_back)

	_touch_pill = Button.new()
	_touch_pill.name = "TouchStepBack"
	_touch_pill.text = "STEP BACK"
	_touch_pill.focus_mode = Control.FOCUS_NONE
	_touch_pill.visible = false
	var bold := FontVariation.new()
	bold.base_font = ThemeDB.fallback_font
	bold.variation_embolden = 0.7
	_touch_pill.add_theme_font_override("font", bold)
	for state: String in ["font_color", "font_hover_color", "font_pressed_color"]:
		_touch_pill.add_theme_color_override(state, Color(1.0, 0.86, 0.46))
	_touch_pill.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	_touch_pill.pressed.connect(func() -> void: toggle_panel(0))
	_panel_root.add_child(_touch_pill)

	_tip = PanelContainer.new()
	_tip.name = "ControlCallout"
	_tip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tip.visible = false
	add_child(_tip)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 0)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tip.add_child(col)
	_tip_title = _add_hud_label(col, 14, Color(1.0, 0.97, 0.90))
	_tip_hint = _add_hud_label(col, 11, Color(0.72, 0.80, 0.88))
	_fit_strip_text()


func _add_hud_label(parent: Control, font_size: int, col: Color) -> Label:
	var l := Label.new()
	l.add_theme_font_size_override("font_size", font_size)
	l.add_theme_color_override("font_color", col)
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(l)
	return l


func _fit_strip_text() -> void:
	if _strip_lbl == null:
		return
	var wide := not is_inside_tree() or _panel_root.get_viewport_rect().size.x >= 900.0
	_strip_lbl.text = "DIRECT 3D PUMP PANEL — Drag 3D T-Handles  •  Spin Governor Knob  •  Click Valves  |  [Q] Quick 125  |" if wide \
		else "Drag handles  •  Turn knob  •  Tap valves"
	_btn_step_back.text = "[E / Esc / B] Step Back" if wide else "Step Back"
	_touch_pill.visible = _touch_ui
	_btn_step_back.visible = not _touch_ui
	if _touch_ui:
		_strip_lbl.text = "Slide 3D T-handles\nSpin governor • Tap valves"
	_layout_hud()


## Desktop: hint line along the bottom, in canvas units. Touch: hint in the bottom-left corner and STEP BACK at the top
## right, sized in points and inside the safe margins.
func _layout_hud() -> void:
	var u := _u()
	var strip_bg := Color(0.03, 0.04, 0.06, 0.62)
	var strip_rim := Color(1.0, 0.76, 0.28, 0.35)
	_strip.add_theme_stylebox_override("panel", _make_style(strip_bg, strip_rim, roundi(12.0 * u), roundi(3.0 * u)))
	_strip_lbl.add_theme_font_size_override("font_size", roundi(12.0 * u))
	_tip.add_theme_stylebox_override("panel", _make_style(Color(0.03, 0.04, 0.06, 0.84), Color(1.0, 0.76, 0.28, 0.85), roundi(10.0 * u), roundi(5.0 * u)))
	_tip_title.add_theme_font_size_override("font_size", roundi(13.0 * u) if _touch_ui else 14)
	_tip_hint.add_theme_font_size_override("font_size", roundi(12.0 * u) if _touch_ui else 11)
	if not _touch_ui:
		_strip.grow_horizontal = Control.GROW_DIRECTION_BOTH
		_strip.set_anchors_and_offsets_preset(Control.PRESET_CENTER_BOTTOM)
		_strip.offset_top = -8.0
		_strip.offset_bottom = -8.0
		return
	var ins := _touch_insets()
	_strip.grow_horizontal = Control.GROW_DIRECTION_END
	_strip.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_strip.offset_left = ins.x
	_strip.offset_right = ins.x
	_strip.offset_top = -ins.w
	_strip.offset_bottom = -ins.w
	var pill := TOUCH_PILL_PT * u
	_touch_pill.add_theme_font_size_override("font_size", roundi(TOUCH_PILL_FONT_PT * u))
	for state: String in ["normal", "hover", "pressed"]:
		var sb := _make_style(Color(0.16, 0.11, 0.03, 0.94) if state == "pressed" else Color(0.03, 0.04, 0.06, 0.78), Color(1.0, 0.76, 0.28, 0.90), roundi(8.0 * u), roundi(4.0 * u))
		sb.set_corner_radius_all(roundi(pill.y * 0.5))
		sb.set_border_width_all(maxi(1, roundi(1.5 * u)))
		_touch_pill.add_theme_stylebox_override(state, sb)
	_touch_pill.offset_left = -ins.z - pill.x
	_touch_pill.offset_right = -ins.z
	_touch_pill.offset_top = ins.y
	_touch_pill.offset_bottom = ins.y + pill.y


func _update_callout() -> void:
	if _hover_id == "" or not _hw_root.is_inside_tree():
		_tip.visible = false
		return
	var cam := _hw_root.get_viewport().get_camera_3d()
	var at: Vector3 = CONTROL_POS[_hover_id]
	var world := _hw_root.global_transform * Vector3(-_control_front(_hover_id), at.y, at.z)
	if cam == null or cam.is_position_behind(world):
		_tip.visible = false
		return
	_tip_title.text = _control_status(_hover_id).replace(" — ", "\n") if _touch_ui else _control_status(_hover_id)
	_tip_hint.text = _control_hint(_hover_id)
	_tip.visible = true
	_tip.reset_size()
	if _touch_ui and is_panel_open:
		_tip.position = _margin_spot(_tip.size, cam.unproject_position(world).y).round()
		return
	# Up and to the right of the ring, flipped to the left where the screen runs out
	var half: Vector2 = CONTROL_HALF[_hover_id]
	var p := cam.unproject_position(world)
	var rim := p.distance_to(cam.unproject_position(world + _hw_root.global_transform.basis.y * maxf(half.x, half.y)))
	var view := _panel_root.get_viewport_rect().size
	var pos := p + Vector2(rim + 12.0, -_tip.size.y - 10.0)
	if pos.x + _tip.size.x > view.x - 8.0:
		pos.x = p.x - rim - 12.0 - _tip.size.x
	_tip.position = pos.clamp(Vector2(8.0, 8.0), (view - _tip.size - Vector2(8.0, 44.0)).max(Vector2(8.0, 8.0)))


## Touch: a spot for a callout of `sz` beside the panel, level with `y`, never over the hardware. It goes on the side away
## from the hand working the control. A tall screen has no side margins, so there it sits above or below the panel.
func _margin_spot(sz: Vector2, y: float) -> Vector2:
	var u := _u()
	var gap := TOUCH_GAP_PT * u
	var view := _panel_root.get_viewport_rect().size
	var ins := _touch_insets()
	var panel := _bounds_on_screen(PANEL_BOUNDS)
	var controls := _bounds_on_screen(CONTROL_BOUNDS)
	var top := ins.y + TOUCH_PILL_PT.y * u + gap
	var bottom := view.y - ins.w - _strip.size.y - gap
	var on_left: bool = CONTROL_POS[_hover_id].z > PUMP_ZC
	var x := maxf(ins.x, panel.position.x - gap - sz.x) if on_left else minf(view.x - ins.z, panel.end.x + gap + sz.x) - sz.x
	if x + sz.x <= controls.position.x or x >= controls.end.x:
		return Vector2(x, clampf(y - sz.y * 0.5, top, maxf(top, bottom - sz.y)))
	x = clampf(panel.get_center().x - sz.x * 0.5, ins.x, maxf(ins.x, view.x - ins.z - sz.x))
	if panel.position.y - gap - sz.y >= top:
		return Vector2(x, panel.position.y - gap - sz.y)
	return Vector2(x, clampf(panel.end.y + gap, top, maxf(top, bottom - sz.y)))


func _bounds_on_screen(b: Vector3) -> Rect2:
	var xf := _hw_root.global_transform
	var r := Rect2(_panel_cam.unproject_position(xf * Vector3(b.x, -b.y, PUMP_ZC - b.z)), Vector2.ZERO)
	return r.expand(_panel_cam.unproject_position(xf * Vector3(b.x, b.y, PUMP_ZC + b.z)))


func _control_status(id: String) -> String:
	for spec in DISCHARGE_SPECS:
		if spec["id"] == id:
			return "%s — %d%% • %d PSI" % [spec["title"], roundi(float(discharge_levers[id]) * 100.0), roundi(float(_discharge_psi[id]))]
	match id:
		"governor":
			return "PUMPBOSS GOVERNOR — SET %d • OUT %d PSI" % [roundi(throttle_psi), roundi(master_discharge_psi)]
		"idle":
			return "GOVERNOR IDLE — 0 PSI"
		"max":
			return "GOVERNOR MAX — 250 PSI"
		"tank":
			return "TANK-TO-PUMP — %s • %d GAL" % ["OPEN" if intake_tank_open else "SHUT", roundi(tank_gal)]
		"hydrant":
			var supply := "%d PSI SUPPLY" % roundi(hydrant_incoming_psi) if hydrant_supply_flowing else "NO SUPPLY LINE"
			return "HYDRANT STEAMER — %s • %s" % ["OPEN" if intake_hydrant_open else "SHUT", supply]
	return "QUICK 125 — %s" % ("SET" if _is_quick_set() else "ATTACK LINE AT 125 PSI")


func _control_hint(id: String) -> String:
	if _touch_ui and not _using_pad:
		if discharge_levers.has(id):
			return "Drag to feather • Tap to snap"
		return "Swipe up or turn" if id == "governor" else "Tap"
	if discharge_levers.has(id):
		return "[A] Toggle • [D-Pad ↑↓ / RT LT] Feather" if _using_pad else "Drag to feather • Click to toggle"
	match id:
		"governor":
			return "[D-Pad ↑↓ / RT LT] Turn" if _using_pad else "Drag or scroll to turn"
		"tank", "hydrant":
			return "[A] Push / Pull" if _using_pad else "Click to push / pull"
		"quick_125":
			return "[A] Flip: water source + Preconnect 1 + 125 PSI" if _using_pad else "Click to flip: water source + Preconnect 1 + 125 PSI"
	return "[A] Press" if _using_pad else "Click to press"
