class_name MobileTouchControls
extends CanvasLayer
## V11-WEB1 AAA MOBILE TOUCHSCREEN CONTROLS (iOS Safari & Android Chrome WebGL2)
##
## Responsive landscape + portrait virtual multitouch HUD for Portland Fire Station 9 & FMA 09.
## Auto-enables on touchscreen / web_ios / web_android devices and exposes `set_enabled()` /
## `toggle_enabled()` so desktop testers can preview and exercise mobile controls anytime.
##
## ON-FOOT MODE:
##   - Bottom-left floating analog thumbstick (140px outer ring, 58px glowing nub, 0.12 deadzone,
##     >0.85 magnitude auto-sprint) -> `get_move_vector()`, `is_sprinting()`, virtual WASD + Shift.
##   - Right-half multi-touch drag-to-look pad -> `consume_look_delta()`, `look_dragged(delta_px)`.
##   - Right-side ergonomic thumb arc: USE/SPRAY (crimson hold), [E] ACT (gold dynamic context),
##     DRIVE (F) (cyan), JUMP / 2x FLY (slate).
##   - Top-right tactical pill bar: 3P/1P, TURNOUTS, ON AIR, TIC, DISPATCH, PUMP.
##
## DRIVING MODE (`set_driving_mode(true)`):
##   - Bottom-left responsive virtual steering wheel slider (`steer_axis` in -1.0..+1.0).
##   - Bottom-right tall hold pedals: GAS (emerald) & BRAKE / REV (crimson).
##   - Top-right driving quick pills: SIREN, STROBES, BAY DOOR, EXIT RIG.
##
## ZERO edits required in `player_controller.gd` or `engine9_controller.gd`: emits clean signals,
## provides polling getters, and optionally injects real Godot InputEventKey / InputEventAction.

signal action_pressed(action_name: String)
signal action_released(action_name: String)
signal look_dragged(delta_px: Vector2)
signal driving_mode_changed(driving: bool)

const STICK_OUTER_DIAMETER: float = 140.0
const STICK_OUTER_RADIUS: float = 70.0
const STICK_NUB_DIAMETER: float = 58.0
const STICK_NUB_RADIUS: float = 29.0
const STICK_DEADZONE: float = 0.12
const SPRINT_THRESHOLD: float = 0.85
const STEER_DEADZONE: float = 0.06
const DOUBLE_TAP_FLY_MS: int = 380

const COL_BG_DARK := Color(0.05, 0.08, 0.13, 0.76)
const COL_BG_PRESSED := Color(0.14, 0.22, 0.34, 0.92)
const COL_BORDER_SOFT := Color(1.0, 1.0, 1.0, 0.24)
const COL_CRIMSON_BG := Color(0.72, 0.13, 0.16, 0.86)
const COL_CRIMSON_BORDER := Color(1.0, 0.36, 0.34, 0.95)
const COL_GOLD_BG := Color(0.68, 0.45, 0.07, 0.88)
const COL_GOLD_BORDER := Color(1.0, 0.82, 0.30, 0.96)
const COL_CYAN_BG := Color(0.07, 0.42, 0.56, 0.86)
const COL_CYAN_BORDER := Color(0.32, 0.88, 1.0, 0.94)
const COL_SLATE_BG := Color(0.14, 0.20, 0.29, 0.86)
const COL_SLATE_BORDER := Color(0.70, 0.80, 0.92, 0.88)
const COL_EMERALD_BG := Color(0.07, 0.48, 0.25, 0.88)
const COL_EMERALD_BORDER := Color(0.30, 0.96, 0.60, 0.96)
const COL_AMBER_GLOW := Color(1.0, 0.76, 0.24, 0.95)

## Public live input state (readable directly or via getter methods)
var move_vec: Vector2 = Vector2.ZERO
var sprint_held: bool = false
var look_delta: Vector2 = Vector2.ZERO
var steer_axis: float = 0.0
var throttle_val: float = 0.0
var brake_val: float = 0.0
var is_driving_mode: bool = false

## Tuning & integration knobs
var look_sensitivity: float = 1.0
var inject_input_events: bool = true
var allow_mouse_preview: bool = true

var _enabled: bool = false
var _modal_hidden: bool = false
var _explicit_enabled_set: bool = false
var _ui_built: bool = false

## Legacy button ID aliases so callers/tests using older pill IDs still resolve cleanly
const _BUTTON_ALIASES := {
	"drive": "drive_toggle",
	"toggle_view": "3p_1p",
	"perspective": "3p_1p",
	"toggle_turnouts": "turnouts",
	"toggle_on_air": "on_air",
	"toggle_tic": "tic",
	"pump_panel": "pump",
}
var _context_label: String = "ACT"
var _ui_root: Control
var _onfoot_root: Control
var _driving_root: Control

var _stick_view: _ThumbstickView
var _steer_view: _SteerPadView
var _steer_rect: Rect2 = Rect2()
var _look_hint_label: Label

var _stick_home_center: Vector2 = Vector2(132.0, 560.0)
var _stick_active_center: Vector2 = Vector2(132.0, 560.0)
var _stick_touch_idx: int = -1
var _steer_touch_idx: int = -1
var _look_touch_idx: int = -1
var _look_last_pos: Vector2 = Vector2.ZERO

## Maps touch index (int) -> role string ("stick", "steer", "look", or "btn:<action>")
var _touch_roles: Dictionary = {}
## Maps action_name (String) -> _TouchButtonSpec
var _buttons: Dictionary = {}
## Tracks currently held synthetic keys so we only emit clean press/release edges
var _virtual_keys_held: Dictionary = {}
var _virtual_mouse_held: Dictionary = {}
var _injecting_input: bool = false
var _last_jump_tap_ms: int = -10000
var _pill_active_states: Dictionary = {}
var _mouse_preview_idx: int = -100
var _mouse_preview_down: bool = false


# =============================================================================
# INNER VISUAL CONTROLS (ZERO EXTERNAL TEXTURES — CRISP RETINA VECTOR DRAW)
# =============================================================================

class _ThumbstickView extends Control:
	var outer_radius: float = 70.0
	var nub_radius: float = 29.0
	var deadzone: float = 0.12
	var sprint_threshold: float = 0.85
	var stick_center_local: Vector2 = Vector2(70.0, 70.0)
	var nub_offset: Vector2 = Vector2.ZERO
	var is_active: bool = false
	var is_sprinting: bool = false

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		var c := stick_center_local
		var r := outer_radius
		var accent := Color(1.0, 0.76, 0.24, 0.96) if is_sprinting else (Color(0.35, 0.86, 1.0, 0.92) if is_active else Color(0.85, 0.92, 1.0, 0.42))

		# Outer ambient halo & translucent glass disc
		draw_circle(c, r + 6.0, Color(accent.r, accent.g, accent.b, 0.12 if is_active else 0.05))
		draw_circle(c, r, Color(0.05, 0.08, 0.13, 0.62 if is_active else 0.48))

		# Deadzone & sprint threshold guide rings
		draw_arc(c, r * deadzone, 0.0, TAU, 24, Color(1.0, 1.0, 1.0, 0.14), 1.2, true)
		draw_arc(c, r * sprint_threshold, 0.0, TAU, 48, Color(1.0, 0.78, 0.25, 0.42 if is_sprinting else 0.16), 1.5, true)

		# Crisp outer border ring
		draw_arc(c, r, 0.0, TAU, 64, accent, 2.6 if is_active else 2.0, true)

		# Cardinal directional chevrons
		var tick_col := Color(1.0, 1.0, 1.0, 0.34 if is_active else 0.22)
		for ang in [0.0, PI * 0.5, PI, PI * 1.5]:
			var dir := Vector2(cos(ang), sin(ang))
			var perp := Vector2(-dir.y, dir.x)
			var tip := c + dir * (r - 8.0)
			var left_pt := c + dir * (r - 14.0) + perp * 4.5
			var right_pt := c + dir * (r - 14.0) - perp * 4.5
			draw_polyline(PackedVector2Array([left_pt, tip, right_pt]), tick_col, 1.8, true)

		# Dynamic tether line when deflected
		if nub_offset.length() > 2.0:
			draw_line(c, c + nub_offset, Color(accent.r, accent.g, accent.b, 0.45), 3.0, true)

		# Glowing 58px thumb nub
		var nub_pos := c + nub_offset
		draw_circle(nub_pos, nub_radius + 7.0, Color(accent.r, accent.g, accent.b, 0.24 if is_active else 0.10))
		draw_circle(nub_pos, nub_radius, Color(0.11, 0.16, 0.24, 0.90) if not is_sprinting else Color(0.36, 0.24, 0.06, 0.92))
		draw_arc(nub_pos, nub_radius, 0.0, TAU, 48, accent, 2.6, true)
		draw_circle(nub_pos, nub_radius * 0.42, Color(accent.r, accent.g, accent.b, 0.55 if is_active else 0.28))

		# Micro label
		var font: Font = ThemeDB.fallback_font
		if font != null:
			var tag := "SPRINT" if is_sprinting else "MOVE"
			var tag_col := Color(1.0, 0.84, 0.34, 0.95) if is_sprinting else Color(0.88, 0.94, 1.0, 0.65)
			draw_string(font, c + Vector2(-28.0, -r - 10.0), tag, HORIZONTAL_ALIGNMENT_CENTER, 56.0, 11, tag_col)


class _SteerPadView extends Control:
	var steer_value: float = 0.0
	var is_active: bool = false

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		var rect := Rect2(Vector2.ZERO, size)
		var center := rect.size * 0.5
		var half_w := maxf(24.0, rect.size.x * 0.5 - 30.0)
		var accent := Color(0.32, 0.88, 1.0, 0.95) if is_active else Color(0.76, 0.86, 0.96, 0.45)

		# Glass track backdrop
		var style := StyleBoxFlat.new()
		style.bg_color = Color(0.05, 0.08, 0.13, 0.78)
		style.border_color = accent
		style.set_border_width_all(2)
		style.set_corner_radius_all(18)
		draw_style_box(style, rect)

		# Horizontal slider rail
		var rail_y := center.y + 4.0
		var rail_left := center.x - half_w
		var rail_right := center.x + half_w
		draw_line(Vector2(rail_left, rail_y), Vector2(rail_right, rail_y), Color(1.0, 1.0, 1.0, 0.22), 6.0, true)
		draw_line(Vector2(center.x, rail_y - 12.0), Vector2(center.x, rail_y + 12.0), Color(1.0, 1.0, 1.0, 0.32), 2.0, true)

		# Active steering deflection bar
		var puck_x := center.x + steer_value * half_w
		if absf(steer_value) > 0.02:
			var bar_col := Color(0.32, 0.88, 1.0, 0.85) if absf(steer_value) < 0.8 else Color(1.0, 0.76, 0.24, 0.90)
			draw_line(Vector2(center.x, rail_y), Vector2(puck_x, rail_y), bar_col, 7.0, true)

		# Virtual rotating steering wheel puck
		var puck_c := Vector2(puck_x, rail_y)
		var wheel_r := 23.0
		draw_circle(puck_c, wheel_r + 5.0, Color(accent.r, accent.g, accent.b, 0.20 if is_active else 0.08))
		draw_circle(puck_c, wheel_r, Color(0.09, 0.14, 0.21, 0.94))
		draw_arc(puck_c, wheel_r, 0.0, TAU, 36, accent, 3.0, true)
		draw_circle(puck_c, 6.0, Color(0.90, 0.22, 0.20, 0.92))
		var rot := steer_value * 1.45
		for sp_ang in [rot, rot + 2.094, rot - 2.094]:
			var spoke := Vector2(cos(sp_ang - PI * 0.5), sin(sp_ang - PI * 0.5)) * (wheel_r - 3.0)
			draw_line(puck_c, puck_c + spoke, Color(0.86, 0.92, 0.98, 0.78), 2.6, true)

		var font: Font = ThemeDB.fallback_font
		if font != null:
			draw_string(font, Vector2(12.0, 20.0), "◄ LEFT", HORIZONTAL_ALIGNMENT_LEFT, 80.0, 11, Color(0.88, 0.94, 1.0, 0.82))
			draw_string(font, Vector2(rect.size.x - 92.0, 20.0), "RIGHT ►", HORIZONTAL_ALIGNMENT_RIGHT, 80.0, 11, Color(0.88, 0.94, 1.0, 0.82))
			draw_string(font, Vector2(center.x - 36.0, 20.0), "STEER", HORIZONTAL_ALIGNMENT_CENTER, 72.0, 10, Color(0.68, 0.80, 0.92, 0.65))


class _TouchButtonSpec extends RefCounted:
	var id: String = ""
	var mode: String = "onfoot"
	var is_hold: bool = false
	var keycode: Key = KEY_NONE
	var mouse_button: int = 0
	var base_bg: Color = Color(0.08, 0.12, 0.18, 0.82)
	var base_border: Color = Color(1.0, 1.0, 1.0, 0.28)
	var corner_radius: int = 14
	var panel: PanelContainer
	var style: StyleBoxFlat
	var title_label: Label
	var sub_label: Label
	var cached_rect: Rect2 = Rect2()
	var pressed: bool = false
	var active_highlight: bool = false
	var touch_idx: int = -1


# =============================================================================
# LIFECYCLE
# =============================================================================

func _init() -> void:
	name = "MobileTouchControls"
	layer = 12


func _ready() -> void:
	layer = 12
	_ensure_ui_built()
	if not _explicit_enabled_set:
		_enabled = is_mobile_or_touch_platform()
	_sync_visibility()
	_apply_mode_visibility()
	_layout_controls()
	var vp := get_viewport()
	if vp != null and not vp.size_changed.is_connected(_layout_controls):
		vp.size_changed.connect(_layout_controls)


func _ensure_ui_built() -> void:
	if _ui_built:
		return
	_ui_built = true
	_build_ui()
	_apply_mode_visibility()
	_layout_controls()


## Detects touchscreen devices and mobile web browsers (iOS Safari / Android Chrome).
static func is_mobile_or_touch_platform() -> bool:
	return DisplayServer.is_touchscreen_available() \
		or OS.has_feature("web_android") \
		or OS.has_feature("web_ios") \
		or OS.has_feature("android") \
		or OS.has_feature("ios")


# =============================================================================
# PUBLIC API
# =============================================================================

func _sync_visibility() -> void:
	visible = _enabled and not _modal_hidden


func _resolve_button_id(action_name: String) -> String:
	if _buttons.has(action_name):
		return action_name
	return String(_BUTTON_ALIASES.get(action_name, action_name))


func set_enabled(on: bool) -> void:
	_ensure_ui_built()
	_explicit_enabled_set = true
	if _enabled == on:
		_sync_visibility()
		return
	_enabled = on
	_sync_visibility()
	if not _enabled:
		_release_all_inputs()
	elif not _modal_hidden:
		_apply_mode_visibility()
		_layout_controls()


func set_modal_hidden(hidden: bool) -> void:
	_ensure_ui_built()
	if _modal_hidden == hidden:
		_sync_visibility()
		return
	_modal_hidden = hidden
	if _modal_hidden:
		_release_all_inputs()
	_sync_visibility()
	if _enabled and not _modal_hidden:
		_apply_mode_visibility()
		_layout_controls()


func is_modal_hidden() -> bool:
	return _modal_hidden


func toggle_enabled() -> bool:
	set_enabled(not _enabled)
	return _enabled


func is_enabled() -> bool:
	return _enabled


func get_move_vector() -> Vector2:
	return move_vec


func is_sprinting() -> bool:
	return sprint_held


func get_drive_inputs() -> Dictionary:
	return {
		"throttle": throttle_val,
		"brake": brake_val,
		"steer": steer_axis,
	}


func consume_look_delta() -> Vector2:
	var out := look_delta
	look_delta = Vector2.ZERO
	return out


func set_driving_mode(driving: bool) -> void:
	_ensure_ui_built()
	if is_driving_mode == driving:
		return
	_release_all_inputs()
	is_driving_mode = driving
	_apply_mode_visibility()
	_layout_controls()
	driving_mode_changed.emit(is_driving_mode)


## Dynamically updates the gold [E] ACT button label (e.g. "OPEN BAY L1", "GRAB NY HOOK").
func set_context_label(txt: String) -> void:
	_ensure_ui_built()
	var cleaned := txt.strip_edges()
	if cleaned == "":
		cleaned = "ACT"
	# Strip redundant leading "[E]" prefix if caller passed a full prompt string
	if cleaned.begins_with("[E]"):
		cleaned = cleaned.substr(3).strip_edges()
	if cleaned.length() > 11:
		cleaned = cleaned.substr(0, 10) + "…"
	_context_label = cleaned
	if _buttons.has("interact"):
		var spec := _buttons["interact"] as _TouchButtonSpec
		if spec != null and spec.title_label != null:
			spec.title_label.clip_text = true
			spec.title_label.text = "[E] " + _context_label
		if spec != null and spec.panel != null:
			spec.panel.clip_contents = true


func get_context_label() -> String:
	return _context_label


## Highlights a top-right tactical pill (e.g. "on_air", "tic", "strobes").
func set_pill_active(action_name: String, active: bool) -> void:
	_ensure_ui_built()
	var resolved := _resolve_button_id(action_name)
	_pill_active_states[resolved] = active
	if _buttons.has(resolved):
		var spec := _buttons[resolved] as _TouchButtonSpec
		if spec != null:
			spec.active_highlight = active
			_refresh_button_style(spec)


## Helper getters for responsive verification & automated tests
func get_stick_home_center() -> Vector2:
	_ensure_ui_built()
	return _stick_home_center


func get_steer_pad_rect() -> Rect2:
	_ensure_ui_built()
	if _steer_view != null and _steer_view.is_inside_tree():
		var gr := _steer_view.get_global_rect()
		if gr.size.x > 1.0 and gr.size.y > 1.0:
			return gr
	return _steer_rect


func get_button_rect(action_name: String) -> Rect2:
	_ensure_ui_built()
	var resolved := _resolve_button_id(action_name)
	if _buttons.has(resolved):
		var spec := _buttons[resolved] as _TouchButtonSpec
		if spec != null:
			if spec.panel != null and spec.panel.is_inside_tree():
				var gr := spec.panel.get_global_rect()
				if gr.size.x > 1.0 and gr.size.y > 1.0:
					return gr
			return spec.cached_rect
	return Rect2()


func feed_touch_event(event: InputEvent) -> void:
	_handle_input_event(event)


# =============================================================================
# UI CONSTRUCTION
# =============================================================================

func _build_ui() -> void:
	_ui_root = Control.new()
	_ui_root.name = "MobileControlsRoot"
	_ui_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_ui_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_ui_root)

	_onfoot_root = Control.new()
	_onfoot_root.name = "OnFootControls"
	_onfoot_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_onfoot_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_ui_root.add_child(_onfoot_root)

	_driving_root = Control.new()
	_driving_root.name = "DrivingControls"
	_driving_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_driving_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_ui_root.add_child(_driving_root)

	# Subtle drag-to-look hint on right side
	_look_hint_label = Label.new()
	_look_hint_label.text = "DRAG TO LOOK"
	_look_hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_look_hint_label.add_theme_font_size_override("font_size", 10)
	_look_hint_label.add_theme_color_override("font_color", Color(0.85, 0.92, 1.0, 0.30))
	_look_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_ui_root.add_child(_look_hint_label)

	# 1. ON-FOOT FLOATING ANALOG THUMBSTICK (140px outer, 58px nub)
	_stick_view = _ThumbstickView.new()
	_stick_view.name = "VirtualThumbstick"
	_stick_view.outer_radius = STICK_OUTER_RADIUS
	_stick_view.nub_radius = STICK_NUB_RADIUS
	_stick_view.deadzone = STICK_DEADZONE
	_stick_view.sprint_threshold = SPRINT_THRESHOLD
	_onfoot_root.add_child(_stick_view)

	# 2. ON-FOOT RIGHT-SIDE ERGONOMIC ACTION CLUSTER
	# Only continuous held controls (use_spray, jump, drive_gas, drive_brake) inject virtual input;
	# discrete tap buttons emit action_pressed / action_released only (zero duplicate key injection).
	_create_button("use_spray", "onfoot", "USE /\nSPRAY", "HOLD", true, KEY_NONE, MOUSE_BUTTON_LEFT,
		COL_CRIMSON_BG, COL_CRIMSON_BORDER, 46, 14)
	_create_button("interact", "onfoot", "[E] ACT", "INTERACT", false, KEY_NONE, 0,
		COL_GOLD_BG, COL_GOLD_BORDER, 16, 13)
	_create_button("drive_toggle", "onfoot", "DRIVE (F)", "ENGINE 9", false, KEY_NONE, 0,
		COL_CYAN_BG, COL_CYAN_BORDER, 16, 12)
	_create_button("jump", "onfoot", "JUMP", "2× FLY", true, KEY_SPACE, 0,
		COL_SLATE_BG, COL_SLATE_BORDER, 22, 13)

	# 3. ON-FOOT COMPACT TOP-RIGHT MOBILE PILL BAR (discrete taps — signal only, zero key injection)
	_create_button("3p_1p", "onfoot", "3P/1P", "", false, KEY_NONE, 0,
		COL_BG_DARK, COL_BORDER_SOFT, 14, 11)
	_create_button("turnouts", "onfoot", "TURNOUTS", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(1.0, 0.78, 0.28, 0.45), 14, 11)
	_create_button("on_air", "onfoot", "ON AIR", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(0.32, 0.88, 1.0, 0.48), 14, 11)
	_create_button("tic", "onfoot", "TIC", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(1.0, 0.48, 0.20, 0.52), 14, 11)
	_create_button("dispatch", "onfoot", "DISPATCH", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(1.0, 0.34, 0.32, 0.52), 14, 11)
	_create_button("pump", "onfoot", "PUMP", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(0.30, 0.94, 0.62, 0.48), 14, 11)

	# 4. DRIVING MODE CONTROLS
	_steer_view = _SteerPadView.new()
	_steer_view.name = "VirtualSteerPad"
	_driving_root.add_child(_steer_view)

	_create_button("drive_gas", "driving", "GAS", "THROTTLE", true, KEY_W, 0,
		COL_EMERALD_BG, COL_EMERALD_BORDER, 18, 16)
	_create_button("drive_brake", "driving", "BRAKE\n/ REV", "HOLD", true, KEY_S, 0,
		COL_CRIMSON_BG, COL_CRIMSON_BORDER, 18, 13)

	_create_button("siren", "driving", "SIREN", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(1.0, 0.36, 0.32, 0.62), 14, 11)
	_create_button("strobes", "driving", "STROBES", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(0.36, 0.72, 1.0, 0.62), 14, 11)
	_create_button("bay_door", "driving", "BAY DOOR", "", false, KEY_NONE, 0,
		COL_BG_DARK, Color(1.0, 0.80, 0.28, 0.56), 14, 11)
	_create_button("exit_rig", "driving", "EXIT RIG", "", false, KEY_NONE, 0,
		COL_CYAN_BG, COL_CYAN_BORDER, 14, 11)


func _create_button(
	id: String,
	mode: String,
	title: String,
	subtitle: String,
	is_hold: bool,
	keycode: Key,
	mouse_btn: int,
	bg: Color,
	border: Color,
	radius: int,
	font_size: int
) -> _TouchButtonSpec:
	var spec := _TouchButtonSpec.new()
	spec.id = id
	spec.mode = mode
	spec.is_hold = is_hold
	spec.keycode = keycode
	spec.mouse_button = mouse_btn
	spec.base_bg = bg
	spec.base_border = border
	spec.corner_radius = radius

	var pc := PanelContainer.new()
	pc.name = "Btn_" + id
	pc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var style := StyleBoxFlat.new()
	style.bg_color = bg
	style.border_color = border
	style.set_border_width_all(2)
	style.set_corner_radius_all(radius)
	style.set_content_margin_all(6)
	pc.add_theme_stylebox_override("panel", style)

	var vb := VBoxContainer.new()
	vb.alignment = BoxContainer.ALIGNMENT_CENTER
	vb.add_theme_constant_override("separation", 1)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pc.add_child(vb)

	var lbl := Label.new()
	lbl.text = title
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	lbl.add_theme_font_size_override("font_size", font_size)
	lbl.add_theme_color_override("font_color", Color(0.97, 0.98, 1.0, 0.96))
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(lbl)

	var sub: Label = null
	if subtitle != "":
		sub = Label.new()
		sub.text = subtitle
		sub.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		sub.add_theme_font_size_override("font_size", 9)
		sub.add_theme_color_override("font_color", Color(0.90, 0.95, 1.0, 0.72))
		sub.mouse_filter = Control.MOUSE_FILTER_IGNORE
		vb.add_child(sub)

	spec.panel = pc
	spec.style = style
	spec.title_label = lbl
	spec.sub_label = sub

	var parent_root := _driving_root if mode == "driving" else _onfoot_root
	parent_root.add_child(pc)
	_buttons[id] = spec
	return spec


func _refresh_button_style(spec: _TouchButtonSpec) -> void:
	if spec == null or spec.style == null:
		return
	if spec.pressed:
		spec.style.bg_color = spec.base_bg.lightened(0.24)
		spec.style.bg_color.a = 0.96
		spec.style.border_color = Color(1.0, 1.0, 1.0, 0.98)
		spec.style.set_border_width_all(3)
	elif spec.active_highlight:
		spec.style.bg_color = spec.base_bg.lerp(COL_AMBER_GLOW, 0.36)
		spec.style.bg_color.a = 0.92
		spec.style.border_color = COL_AMBER_GLOW
		spec.style.set_border_width_all(2)
	else:
		spec.style.bg_color = spec.base_bg
		spec.style.border_color = spec.base_border
		spec.style.set_border_width_all(2)


func _apply_mode_visibility() -> void:
	if _onfoot_root != null:
		_onfoot_root.visible = not is_driving_mode
	if _driving_root != null:
		_driving_root.visible = is_driving_mode


# =============================================================================
# RESPONSIVE LANDSCAPE & PORTRAIT LAYOUT
# =============================================================================

func _get_viewport_size() -> Vector2:
	var vp := get_viewport()
	if vp != null:
		var s := vp.get_visible_rect().size
		if s.x >= 100.0 and s.y >= 100.0:
			return s
	return Vector2(1280.0, 720.0)


func _get_safe_insets(vp_size: Vector2) -> Dictionary:
	var inset_l: float = 18.0
	var inset_r: float = 18.0
	var inset_t: float = 14.0
	var inset_b: float = 18.0
	var safe := DisplayServer.get_display_safe_area()
	var win_sz := DisplayServer.window_get_size()
	if safe.size.x > 0 and safe.size.y > 0 and win_sz.x > 0 and win_sz.y > 0:
		var sx := vp_size.x / float(win_sz.x)
		var sy := vp_size.y / float(win_sz.y)
		inset_l = maxf(inset_l, float(safe.position.x) * sx + 8.0)
		inset_t = maxf(inset_t, float(safe.position.y) * sy + 8.0)
		inset_r = maxf(inset_r, float(win_sz.x - (safe.position.x + safe.size.x)) * sx + 8.0)
		inset_b = maxf(inset_b, float(win_sz.y - (safe.position.y + safe.size.y)) * sy + 8.0)
	return {"l": inset_l, "r": inset_r, "t": inset_t, "b": inset_b}


func _place_btn(id: String, pos: Vector2, sz: Vector2) -> void:
	if not _buttons.has(id):
		return
	var spec := _buttons[id] as _TouchButtonSpec
	if spec == null or spec.panel == null:
		return
	spec.panel.position = pos
	spec.panel.size = sz
	spec.panel.custom_minimum_size = sz
	spec.cached_rect = Rect2(pos, sz)


func _layout_controls() -> void:
	var vp := _get_viewport_size()
	var ins := _get_safe_insets(vp)
	var il: float = ins["l"]
	var ir: float = ins["r"]
	var it: float = ins["t"]
	var ib: float = ins["b"]
	var portrait := vp.y > vp.x

	# 1. BOTTOM-LEFT FLOATING ANALOG THUMBSTICK (140px outer, 58px nub)
	var stick_margin_x := il + (26.0 if portrait else 44.0)
	var stick_margin_y := ib + (36.0 if portrait else 34.0)
	_stick_home_center = Vector2(stick_margin_x + STICK_OUTER_RADIUS, vp.y - stick_margin_y - STICK_OUTER_RADIUS)
	if _stick_touch_idx == -1:
		_stick_active_center = _stick_home_center
	_update_stick_view_rect()

	# 2. ON-FOOT RIGHT-SIDE ERGONOMIC THUMB ARC
	var use_d := 84.0 if portrait else 94.0
	var use_pos := Vector2(vp.x - ir - use_d - (14.0 if portrait else 24.0), vp.y - ib - use_d - (22.0 if portrait else 28.0))
	_place_btn("use_spray", use_pos, Vector2(use_d, use_d))

	var act_w := 112.0 if portrait else 132.0
	var act_h := 52.0 if portrait else 56.0
	var act_pos := Vector2(use_pos.x - act_w - 12.0, use_pos.y + use_d - act_h - 4.0)
	_place_btn("interact", act_pos, Vector2(act_w, act_h))

	var jump_w := 74.0 if portrait else 82.0
	var jump_h := 58.0 if portrait else 64.0
	var jump_pos := Vector2(use_pos.x + (use_d - jump_w) * 0.5, use_pos.y - jump_h - 14.0)
	_place_btn("jump", jump_pos, Vector2(jump_w, jump_h))

	var drive_w := 96.0 if portrait else 104.0
	var drive_h := 46.0 if portrait else 48.0
	var drive_pos := Vector2(act_pos.x + (act_w - drive_w), act_pos.y - drive_h - 12.0)
	_place_btn("drive_toggle", drive_pos, Vector2(drive_w, drive_h))

	# 3. TOP-RIGHT MOBILE TACTICAL PILL BAR (1 row in landscape, 2 clean rows in portrait)
	var pills: Array[Array] = [
		["3p_1p", 62.0],
		["turnouts", 82.0],
		["on_air", 68.0],
		["tic", 48.0],
		["dispatch", 78.0],
		["pump", 58.0],
	]
	var pill_h := 34.0
	var pill_gap := 6.0
	if portrait:
		# Two tidy 3-pill rows anchored top-right
		for row_idx in range(2):
			var row_items := pills.slice(row_idx * 3, row_idx * 3 + 3)
			var total_w := 0.0
			for item in row_items:
				total_w += float(item[1])
			total_w += pill_gap * float(row_items.size() - 1)
			var cx := vp.x - ir - total_w
			var cy := it + 8.0 + float(row_idx) * (pill_h + pill_gap)
			for item in row_items:
				var pw := float(item[1])
				_place_btn(String(item[0]), Vector2(cx, cy), Vector2(pw, pill_h))
				cx += pw + pill_gap
	else:
		var total_w := 0.0
		for item in pills:
			total_w += float(item[1])
		total_w += pill_gap * float(pills.size() - 1)
		var cx := vp.x - ir - total_w
		var cy := it + 10.0
		for item in pills:
			var pw := float(item[1])
			_place_btn(String(item[0]), Vector2(cx, cy), Vector2(pw, pill_h))
			cx += pw + pill_gap

	# 4. DRIVING MODE LAYOUT
	var steer_w := 184.0 if portrait else 236.0
	var steer_h := 84.0 if portrait else 96.0
	if _steer_view != null:
		_steer_view.position = Vector2(il + (14.0 if portrait else 28.0), vp.y - ib - steer_h - 24.0)
		_steer_view.size = Vector2(steer_w, steer_h)
		_steer_rect = Rect2(_steer_view.position, _steer_view.size)
		_steer_view.queue_redraw()

	var gas_w := 74.0 if portrait else 88.0
	var gas_h := 130.0 if portrait else 148.0
	var brake_w := 74.0 if portrait else 86.0
	var brake_h := 116.0 if portrait else 130.0
	var gas_pos := Vector2(vp.x - ir - gas_w - (14.0 if portrait else 24.0), vp.y - ib - gas_h - 20.0)
	var brake_pos := Vector2(gas_pos.x - brake_w - 14.0, vp.y - ib - brake_h - 20.0)
	_place_btn("drive_gas", gas_pos, Vector2(gas_w, gas_h))
	_place_btn("drive_brake", brake_pos, Vector2(brake_w, brake_h))

	var drive_pills: Array[Array] = [
		["siren", 68.0],
		["strobes", 78.0],
		["bay_door", 86.0],
		["exit_rig", 84.0],
	]
	if portrait:
		for row_idx in range(2):
			var row_items := drive_pills.slice(row_idx * 2, row_idx * 2 + 2)
			var total_w := 0.0
			for item in row_items:
				total_w += float(item[1])
			total_w += pill_gap * float(row_items.size() - 1)
			var cx := vp.x - ir - total_w
			var cy := it + 8.0 + float(row_idx) * (pill_h + pill_gap)
			for item in row_items:
				var pw := float(item[1])
				_place_btn(String(item[0]), Vector2(cx, cy), Vector2(pw, pill_h))
				cx += pw + pill_gap
	else:
		var total_w := 0.0
		for item in drive_pills:
			total_w += float(item[1])
		total_w += pill_gap * float(drive_pills.size() - 1)
		var cx := vp.x - ir - total_w
		var cy := it + 10.0
		for item in drive_pills:
			var pw := float(item[1])
			_place_btn(String(item[0]), Vector2(cx, cy), Vector2(pw, pill_h))
			cx += pw + pill_gap

	# Look pad micro-hint
	if _look_hint_label != null:
		_look_hint_label.position = Vector2(vp.x - ir - 140.0, it + (86.0 if portrait else 52.0))
		_look_hint_label.size = Vector2(130.0, 18.0)


func _update_stick_view_rect() -> void:
	if _stick_view == null:
		return
	var pad := 24.0
	var box_r := STICK_OUTER_RADIUS + pad
	_stick_view.position = _stick_active_center - Vector2(box_r, box_r)
	_stick_view.size = Vector2(box_r * 2.0, box_r * 2.0)
	_stick_view.stick_center_local = Vector2(box_r, box_r)
	_stick_view.queue_redraw()


# =============================================================================
# MULTITOUCH INPUT ROUTING
# =============================================================================

func _input(event: InputEvent) -> void:
	if not _enabled or _modal_hidden or _injecting_input:
		return
	_handle_input_event(event)


func _handle_input_event(event: InputEvent) -> void:
	if not _enabled or _modal_hidden or event == null:
		return

	if event is InputEventScreenTouch:
		var te := event as InputEventScreenTouch
		if te.pressed:
			_on_touch_down(te.index, te.position)
		else:
			_on_touch_up(te.index)
		return

	if event is InputEventScreenDrag:
		var de := event as InputEventScreenDrag
		_on_touch_drag(de.index, de.position, de.relative)
		return

	# Desktop preview support with mouse (skips Godot emulated-from-touch mouse events)
	if allow_mouse_preview:
		if event is InputEventMouseButton:
			var mb := event as InputEventMouseButton
			if mb.device == InputEvent.DEVICE_ID_EMULATION or mb.button_index != MOUSE_BUTTON_LEFT:
				return
			if mb.pressed:
				_mouse_preview_down = true
				_on_touch_down(_mouse_preview_idx, mb.position)
			elif _mouse_preview_down:
				_mouse_preview_down = false
				_on_touch_up(_mouse_preview_idx)
		elif event is InputEventMouseMotion and _mouse_preview_down:
			var mm := event as InputEventMouseMotion
			if mm.device == InputEvent.DEVICE_ID_EMULATION:
				return
			_on_touch_drag(_mouse_preview_idx, mm.position, mm.relative)


func _on_touch_down(idx: int, pos: Vector2) -> void:
	var vp := _get_viewport_size()
	var active_mode := "driving" if is_driving_mode else "onfoot"

	# 1. Hit-test active mode buttons first
	for key in _buttons:
		var spec := _buttons[key] as _TouchButtonSpec
		if spec == null or spec.mode != active_mode or spec.panel == null or not spec.panel.visible:
			continue
		var btn_rect := get_button_rect(spec.id)
		if btn_rect.grow(6.0).has_point(pos):
			_press_button(spec, idx)
			_consume_input_safely()
			return

	# 2. Driving Mode: Steering slider on left, look drag on right
	if is_driving_mode:
		if _steer_touch_idx == -1 and _steer_view != null:
			var steer_zone := get_steer_pad_rect().grow(28.0)
			if steer_zone.has_point(pos) or (pos.x < vp.x * 0.48 and pos.y > vp.y * 0.30):
				_steer_touch_idx = idx
				_touch_roles[idx] = "steer"
				_update_steer_from_x(pos.x)
				_consume_input_safely()
				return
		if _look_touch_idx == -1 and pos.x >= vp.x * 0.46:
			_look_touch_idx = idx
			_look_last_pos = pos
			_touch_roles[idx] = "look"
			return
		return

	# 3. On-Foot Mode: Bottom-left floating thumbstick vs Right-half drag-to-look
	if _stick_touch_idx == -1 and _is_in_stick_zone(pos, vp):
		_stick_touch_idx = idx
		_touch_roles[idx] = "stick"
		if pos.distance_to(_stick_home_center) <= STICK_OUTER_RADIUS * 1.15:
			_stick_active_center = _stick_home_center
		else:
			var min_x := STICK_OUTER_RADIUS + 14.0
			var max_x := vp.x * 0.44 - STICK_OUTER_RADIUS * 0.35
			var min_y := vp.y * 0.30
			var max_y := vp.y - STICK_OUTER_RADIUS - 14.0
			_stick_active_center = Vector2(clampf(pos.x, min_x, maxf(min_x, max_x)), clampf(pos.y, min_y, maxf(min_y, max_y)))
		_update_stick_view_rect()
		_update_stick_from_pos(pos)
		_consume_input_safely()
		return

	if _look_touch_idx == -1 and pos.x >= vp.x * 0.46:
		_look_touch_idx = idx
		_look_last_pos = pos
		_touch_roles[idx] = "look"


func _on_touch_drag(idx: int, pos: Vector2, rel: Vector2) -> void:
	var role: String = String(_touch_roles.get(idx, ""))
	match role:
		"stick":
			_update_stick_from_pos(pos)
			_consume_input_safely()
		"steer":
			_update_steer_from_x(pos.x)
			_consume_input_safely()
		"look":
			var delta_px := rel if rel != Vector2.ZERO else (pos - _look_last_pos)
			_look_last_pos = pos
			if delta_px != Vector2.ZERO:
				var scaled := delta_px * look_sensitivity
				look_delta += scaled
				look_dragged.emit(scaled)
				_consume_input_safely()


func _on_touch_up(idx: int) -> void:
	var role: String = String(_touch_roles.get(idx, ""))
	_touch_roles.erase(idx)
	if role == "":
		return

	if role == "stick":
		_reset_stick()
		_consume_input_safely()
	elif role == "steer":
		_reset_steer()
		_consume_input_safely()
	elif role == "look":
		_look_touch_idx = -1
	elif role.begins_with("btn:"):
		var btn_id := role.substr(4)
		if _buttons.has(btn_id):
			var spec := _buttons[btn_id] as _TouchButtonSpec
			if spec != null and spec.touch_idx == idx:
				_release_button(spec)
				_consume_input_safely()


func _is_in_stick_zone(pos: Vector2, vp: Vector2) -> bool:
	if pos.distance_to(_stick_home_center) <= STICK_OUTER_RADIUS * 1.35:
		return true
	return pos.x < vp.x * 0.46 and pos.y > vp.y * 0.24


# =============================================================================
# THUMBSTICK & STEERING MATH
# =============================================================================

func _update_stick_from_pos(pos: Vector2) -> void:
	var delta := pos - _stick_active_center
	var dist := delta.length()
	var clamped_delta := delta if dist <= STICK_OUTER_RADIUS else delta.normalized() * STICK_OUTER_RADIUS
	var raw_mag := clampf(dist / STICK_OUTER_RADIUS, 0.0, 1.0)

	if raw_mag < STICK_DEADZONE:
		move_vec = Vector2.ZERO
		sprint_held = false
	else:
		var norm_mag := clampf((raw_mag - STICK_DEADZONE) / (1.0 - STICK_DEADZONE), 0.0, 1.0)
		move_vec = delta.normalized() * norm_mag
		sprint_held = raw_mag > SPRINT_THRESHOLD

	if _stick_view != null:
		_stick_view.is_active = true
		_stick_view.is_sprinting = sprint_held
		_stick_view.nub_offset = clamped_delta
		_stick_view.queue_redraw()

	_sync_onfoot_virtual_keys()


func _reset_stick() -> void:
	_stick_touch_idx = -1
	move_vec = Vector2.ZERO
	sprint_held = false
	_stick_active_center = _stick_home_center
	if _stick_view != null:
		_stick_view.is_active = false
		_stick_view.is_sprinting = false
		_stick_view.nub_offset = Vector2.ZERO
		_update_stick_view_rect()
	_sync_onfoot_virtual_keys()


func _update_steer_from_x(pos_x: float) -> void:
	if _steer_view == null:
		return
	var rect := get_steer_pad_rect()
	var center_x := rect.position.x + rect.size.x * 0.5
	var half_w := maxf(24.0, rect.size.x * 0.5 - 24.0)
	var raw := clampf((pos_x - center_x) / half_w, -1.0, 1.0)
	if absf(raw) < STEER_DEADZONE:
		steer_axis = 0.0
	else:
		var sgn := 1.0 if raw > 0.0 else -1.0
		steer_axis = sgn * clampf((absf(raw) - STEER_DEADZONE) / (1.0 - STEER_DEADZONE), 0.0, 1.0)
	_steer_view.is_active = true
	_steer_view.steer_value = steer_axis
	_steer_view.queue_redraw()
	_sync_driving_virtual_keys()


func _reset_steer() -> void:
	_steer_touch_idx = -1
	steer_axis = 0.0
	if _steer_view != null:
		_steer_view.is_active = false
		_steer_view.steer_value = 0.0
		_steer_view.queue_redraw()
	_sync_driving_virtual_keys()


# =============================================================================
# BUTTON PRESS / RELEASE & VIRTUAL INPUT INJECTION
# =============================================================================

func _press_button(spec: _TouchButtonSpec, idx: int) -> void:
	spec.pressed = true
	spec.touch_idx = idx
	_touch_roles[idx] = "btn:" + spec.id
	_refresh_button_style(spec)

	# ONLY inject virtual InputEventKey/Mouse for continuous held controls.
	# All discrete tap buttons (interact, drive_toggle, exit_rig, siren, strobes, bay_door,
	# turnouts, on_air, tic, dispatch, pump, 3p_1p, perspective) ONLY emit action_pressed.
	if spec.id == "drive_gas":
		throttle_val = 1.0
		_set_virtual_key(KEY_W, true)
		_emit_virtual_action(spec.id, true)
	elif spec.id == "drive_brake":
		brake_val = 1.0
		_set_virtual_key(KEY_S, true)
		_emit_virtual_action(spec.id, true)
	elif spec.id == "jump":
		_set_virtual_key(KEY_SPACE, true)
		_emit_virtual_action(spec.id, true)
	elif spec.id == "use_spray":
		if spec.mouse_button != 0:
			_set_virtual_mouse(spec.mouse_button, true)
		_emit_virtual_action(spec.id, true)

	action_pressed.emit(spec.id)

	# Double-tap JUMP triggers Superman fly!
	if spec.id == "jump":
		var now_ms := Time.get_ticks_msec()
		if now_ms - _last_jump_tap_ms <= DOUBLE_TAP_FLY_MS:
			_last_jump_tap_ms = -10000
			action_pressed.emit("superman_fly")
		else:
			_last_jump_tap_ms = now_ms


func _release_button(spec: _TouchButtonSpec) -> void:
	spec.pressed = false
	spec.touch_idx = -1
	_refresh_button_style(spec)

	if spec.id == "drive_gas":
		throttle_val = 0.0
		_set_virtual_key(KEY_W, false)
		_emit_virtual_action(spec.id, false)
	elif spec.id == "drive_brake":
		brake_val = 0.0
		_set_virtual_key(KEY_S, false)
		_emit_virtual_action(spec.id, false)
	elif spec.id == "jump":
		_set_virtual_key(KEY_SPACE, false)
		_emit_virtual_action(spec.id, false)
	elif spec.id == "use_spray":
		if spec.mouse_button != 0:
			_set_virtual_mouse(spec.mouse_button, false)
		_emit_virtual_action(spec.id, false)

	action_released.emit(spec.id)


func _sync_onfoot_virtual_keys() -> void:
	_set_virtual_key(KEY_W, move_vec.y < -0.22)
	_set_virtual_key(KEY_S, move_vec.y > 0.22)
	_set_virtual_key(KEY_A, move_vec.x < -0.22)
	_set_virtual_key(KEY_D, move_vec.x > 0.22)
	_set_virtual_key(KEY_SHIFT, sprint_held)


func _sync_driving_virtual_keys() -> void:
	_set_virtual_key(KEY_A, steer_axis < -0.15)
	_set_virtual_key(KEY_D, steer_axis > 0.15)


func _set_virtual_key(keycode: Key, pressed: bool) -> void:
	var was_held: bool = bool(_virtual_keys_held.get(keycode, false))
	if was_held == pressed:
		return
	_virtual_keys_held[keycode] = pressed
	if not inject_input_events:
		return
	var ev := InputEventKey.new()
	ev.keycode = keycode
	ev.physical_keycode = keycode
	ev.pressed = pressed
	_injecting_input = true
	Input.parse_input_event(ev)
	_injecting_input = false


func _set_virtual_mouse(button_idx: int, pressed: bool) -> void:
	var was_held: bool = bool(_virtual_mouse_held.get(button_idx, false))
	if was_held == pressed:
		return
	_virtual_mouse_held[button_idx] = pressed
	if not inject_input_events:
		return
	var ev := InputEventMouseButton.new()
	ev.button_index = button_idx as MouseButton
	ev.pressed = pressed
	ev.position = Vector2(-1000.0, -1000.0)
	_injecting_input = true
	Input.parse_input_event(ev)
	_injecting_input = false


func _emit_virtual_action(action_name: String, pressed: bool) -> void:
	if not inject_input_events:
		return
	if InputMap.has_action(action_name):
		var ev := InputEventAction.new()
		ev.action = action_name
		ev.pressed = pressed
		ev.strength = 1.0 if pressed else 0.0
		_injecting_input = true
		Input.parse_input_event(ev)
		_injecting_input = false


func _release_all_inputs() -> void:
	_touch_roles.clear()
	_look_touch_idx = -1
	_mouse_preview_down = false
	look_delta = Vector2.ZERO
	_reset_stick()
	_reset_steer()
	for key in _buttons:
		var spec := _buttons[key] as _TouchButtonSpec
		if spec != null and spec.pressed:
			_release_button(spec)
	throttle_val = 0.0
	brake_val = 0.0
	for k in _virtual_keys_held.keys():
		if bool(_virtual_keys_held[k]):
			_set_virtual_key(k as Key, false)
	for m in _virtual_mouse_held.keys():
		if bool(_virtual_mouse_held[m]):
			_set_virtual_mouse(int(m), false)


func _consume_input_safely() -> void:
	var vp := get_viewport()
	if vp != null:
		vp.set_input_as_handled()
