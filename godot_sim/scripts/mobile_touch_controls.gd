class_name MobileTouchControls
extends CanvasLayer
## V14 iPHONE-FIRST TOUCH CONTROLS (native iOS, iOS Safari & Android Chrome WebGL2)
##
## All sizes below are in POINTS (CSS px / UIKit pt) and scaled by `get_ui_scale()`, so a 44 pt button is 44 pt under the
## thumb on every phone, whatever the project's virtual canvas size is.
##
## ON FOOT
##   - Left: floating thumbstick that spawns under the thumb. 0.12 radial deadzone, pow(1.35) response, sprint ring at 0.86.
##   - Right: drag to look. Precise below 12 pt, accelerated for flicks, ~0.11 s glide on release. Dragging off USE also looks.
##   - Thumb arc: USE/SPRAY, [E] context badge, JUMP, CROUCH, and ENTER RIG / PUMP PANEL only when relevant.
##   - Top right: OPS drawer (turnouts, air, TIC, pump, orders), 3P/1P, DISPATCH.
## DRIVING (`set_driving_mode(true)`)
##   - Steering slider with optional TILT steering, GAS & BRAKE/REV pedals, SIREN, STROBES, EXIT RIG.
## CONTROLLER: the overlay fades out while a pad is used and returns on the next touch.
##
## TWO WAYS TO USE IT
##   inject_input_events = true  (main.gd): the controls drive everything themselves. Analog move, primary action and driving
##       go straight to the nodes in groups "touch_player" / "touch_rig"; keys are injected for the rest. CROUCH (C),
##       JUMP (Space) and ORDERS (,) are already handled by those keys: do not handle their action_pressed again.
##       The look is delivered through `look_dragged`, in the same pixels handle_mouse_look() takes.
##   inject_input_events = false (mobile_lite_main.gd): poll get_move_vector(), is_sprinting(), get_drive_inputs() and
##       consume_look_radians() (or consume_look_delta()), and act on action_pressed / action_released.
##
## Screen convention everywhere: +x = right, +y = down. So move y < 0 is forward and steer > 0 is right.

signal action_pressed(action_name: String)
signal action_released(action_name: String)
signal look_dragged(delta_px: Vector2)
signal driving_mode_changed(driving: bool)
signal gamepad_mode_changed(pad_active: bool)
## The scale, safe insets, canvas size, driving mode or enabled state changed: lay out anything that matches these controls again
signal layout_changed

const STICK_OUTER_RADIUS: float = 70.0
const STICK_OUTER_RADIUS_PORTRAIT: float = 56.0
const STICK_NUB_RATIO: float = 0.41
const STICK_DEADZONE: float = 0.12
const STICK_CURVE: float = 1.35
const SPRINT_THRESHOLD: float = 0.86
const SPRINT_RELEASE: float = 0.80          ## Hysteresis: the sprint does not flicker on the ring
const STICK_FOLLOW: float = 1.30            ## Past this many radii the base is towed along behind the thumb
const STEER_DEADZONE: float = 0.06
const STEER_CURVE: float = 1.25
const DOUBLE_TAP_FLY_MS: int = 380

const LOOK_RAD_PER_PX: float = 0.0025       ## PlayerController.handle_mouse_look(): what one delivered look pixel turns
const LOOK_BASE_GAIN: float = 1.45          ## Look pixels per point of finger travel, before acceleration
const LOOK_FINE_GAIN: float = 0.60          ## Multiplier at the very start of a drag ...
const LOOK_FINE_TRAVEL: float = 12.0        ## ... gone after this many points
const LOOK_ACCEL_MAX: float = 2.9
const LOOK_SPEED_SLOW: float = 140.0        ## pt/s where the acceleration starts
const LOOK_SPEED_FAST: float = 1300.0       ## pt/s where it is complete
const LOOK_FILTER_TAU: float = 0.016        ## Evens out touch events that arrive unevenly between frames
const LOOK_GLIDE_TAU: float = 0.11
const LOOK_GLIDE_MIN: float = 60.0          ## Look px/s below which a lifted finger simply stops
const LOOK_GLIDE_MAX: float = 1800.0
const BUTTON_LOOK_SLOP: float = 6.0         ## Points a finger on USE may wander before it also turns the camera
const AIM_HINT_TTL: float = 0.12

const TILT_FULL_DEG: float = 26.0
const TILT_DEADZONE_DEG: float = 2.5
const TILT_TAU: float = 0.08

const NOTCH_ASPECT: float = 1.95            ## Longer than this = iPhone with a notch or Dynamic Island
const NOTCH_SIDE_INSET: float = 48.0        ## Inner edge of the Dynamic Island in landscape
const NOTCH_TOP_INSET: float = 47.0
const HOME_BAR_INSET: float = 24.0
const PREVIEW_MIN_HEIGHT: float = 393.0     ## A desktop window counts as at least an iPhone 15 Pro in landscape
const PAD_AXIS_THRESHOLD: float = 0.35
const DRAWER_IDLE_S: float = 6.0

# Smoked glass: one dark tint everywhere, the colour lives in the hairline
const HAIRLINE_PT: float = 1.25
const COL_BG_DARK := Color(0.04, 0.07, 0.11, 0.74)
const COL_BORDER_SOFT := Color(1.0, 1.0, 1.0, 0.30)
const COL_CRIMSON_BG := Color(0.24, 0.04, 0.06, 0.76)
const COL_CRIMSON_BORDER := Color(1.0, 0.34, 0.34, 0.78)
const COL_GOLD_BG := Color(0.30, 0.20, 0.04, 0.84)
const COL_GOLD_BORDER := Color(1.0, 0.82, 0.30, 0.88)
const COL_CYAN_BG := Color(0.03, 0.17, 0.24, 0.80)
const COL_CYAN_BORDER := Color(0.32, 0.88, 1.0, 0.76)
const COL_SLATE_BG := Color(0.05, 0.08, 0.13, 0.70)
const COL_SLATE_BORDER := Color(0.78, 0.87, 0.97, 0.46)
const COL_EMERALD_BORDER := Color(0.30, 0.96, 0.60, 0.90)
const COL_GAS_GLOW := Color(0.16, 1.0, 0.52)
const COL_BRAKE_GLOW := Color(1.0, 0.16, 0.22)
const COL_AMBER_GLOW := Color(1.0, 0.76, 0.24, 0.95)

const PLAYER_GROUP := &"touch_player"
const RIG_GROUP := &"touch_rig"

## Button ids used by older callers and the names used by set_context_visibility()
const _BUTTON_ALIASES := {
	"drive": "drive_toggle",
	"enter_rig": "drive_toggle",
	"use_tool": "use_spray",
	"toggle_view": "3p_1p",
	"perspective": "3p_1p",
	"toggle_turnouts": "turnouts",
	"toggle_on_air": "on_air",
	"toggle_tic": "tic",
	"pump_panel": "pump",
}
const _DRAWER_FOOT: Array = [["turnouts", 84.0], ["on_air", 66.0], ["tic", 52.0], ["pump", 58.0], ["orders", 70.0]]
const _DRAWER_DRIVE: Array = [["bay_door", 84.0], ["3p_1p", 58.0], ["dispatch", 84.0], ["pump", 58.0]]

## Live input state (readable directly or through the getters)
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

var _ui_root: Control
var _stick_view: _ThumbstickView
var _steer_view: _SteerPadView
var _pad_badge: _ButtonView
var _ui: float = 1.0                        # Canvas units per point
var _insets: Vector4 = Vector4.ZERO         # Safe margins in canvas units: left, top, right, bottom
var _layout_override: Dictionary = {}
var _layout_key: Array = []                 # What layout_changed last announced

var _touch_roles: Dictionary = {}           # touch index -> "stick", "steer", "look", "btn:<id>" or "idle"
var _touch_last: Dictionary = {}            # touch index -> last position
var _touch_start: Dictionary = {}           # touch index -> first position
var _buttons: Dictionary = {}               # id -> _TouchButtonSpec
var _ctx_flags: Dictionary = {}             # id -> bool, from set_context_visibility()
var _context_label: String = "ACT"
var _context_live: bool = false
var _prompt_wants_rig: bool = false
var _near_rig: bool = true
var _ops_open: bool = false
var _ops_idle_t: float = 0.0

var _stick_r: float = STICK_OUTER_RADIUS    # Canvas units
var _stick_home_center: Vector2 = Vector2.ZERO
var _stick_active_center: Vector2 = Vector2.ZERO
var _stick_grab: Vector2 = Vector2.ZERO     # Base centre minus landing point, when the safe area pushed the base aside
var _stick_touch_idx: int = -1
var _steer_touch_idx: int = -1
var _steer_rect: Rect2 = Rect2()
var _steer_origin_x: float = 0.0

var _look_touch_idx: int = -1
var _look_raw: Vector2 = Vector2.ZERO       # Points dragged since the last frame
var _look_travel: float = 0.0               # Points dragged since the finger landed
var _look_speed: float = 0.0                # pt/s
var _look_backlog: Vector2 = Vector2.ZERO   # Look pixels earned but not yet delivered
var _look_vel: Vector2 = Vector2.ZERO       # Look px/s as delivered
var _look_glide: Vector2 = Vector2.ZERO
var _look_unread_t: float = 0.0
var _aim_offset: Vector2 = Vector2.ZERO
var _aim_strength: float = 0.0
var _aim_ttl: float = 0.0

var _tilt_on: bool = false
var _tilt_deg: float = 0.0

var _pad_active: bool = false
var _overlay_alpha: float = 1.0
var _badge_t: float = 0.0

var _virtual_keys_held: Dictionary = {}
var _virtual_mouse_held: Dictionary = {}
var _injecting_input: bool = false
var _last_jump_tap_ms: int = -10000
var _linked: bool = false
const _MOUSE_IDX: int = -100
var _mouse_preview_down: bool = false


# =============================================================================
# VIEWS: vector drawn, no textures
# =============================================================================

static func _draw_label(c: Control, text: String, center: Vector2, size_px: float, max_w: float, col: Color) -> void:
	var font: Font = ThemeDB.fallback_font
	if font == null or text == "":
		return
	var fs := maxi(6, roundi(size_px))
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs).x
	if w > max_w:
		fs = maxi(6, floori(fs * max_w / w))
		w = font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs).x
	var at := Vector2(center.x - w * 0.5, center.y + (font.get_ascent(fs) - font.get_descent(fs)) * 0.5)
	c.draw_string_outline(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs, maxi(2, roundi(fs * 0.22)), Color(0.0, 0.0, 0.0, 0.45 * col.a))
	c.draw_string(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs, col)


class _ThumbstickView extends Control:
	var radius: float = 70.0
	var ui: float = 1.0
	var nub_offset: Vector2 = Vector2.ZERO
	var is_active: bool = false
	var is_sprinting: bool = false
	var glow: float = 0.0                   # 0..1, eased in when the sprint ring is crossed

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		var c := size * 0.5
		var idle := Color(0.85, 0.92, 1.0, 0.34)
		var accent := (Color(0.35, 0.86, 1.0, 0.92) if is_active else idle).lerp(MobileTouchControls.COL_AMBER_GLOW, glow)
		draw_circle(c, radius, Color(0.05, 0.08, 0.13, 0.46 if is_active else 0.24))
		if glow > 0.01:
			for i in 3:
				draw_arc(c, radius + (3.0 + 4.0 * i) * ui, 0.0, TAU, 64, Color(1.0, 0.76, 0.24, glow * (0.42 - 0.12 * i)), 4.0 * ui, true)
		if is_active:
			draw_arc(c, radius * MobileTouchControls.SPRINT_THRESHOLD, 0.0, TAU, 64, Color(1.0, 0.78, 0.25, lerpf(0.20, 0.75, glow)), 1.5 * ui, true)
		draw_arc(c, radius, 0.0, TAU, 72, accent, (2.0 if is_active else MobileTouchControls.HAIRLINE_PT) * ui, true)
		for i in 4:
			var dir := Vector2.from_angle(PI * 0.5 * i)
			var side := dir.orthogonal() * 4.5 * ui
			var tip := c + dir * (radius - 8.0 * ui)
			draw_polyline(PackedVector2Array([tip - dir * 6.0 * ui + side, tip, tip - dir * 6.0 * ui - side]), Color(1.0, 1.0, 1.0, 0.30 if is_active else 0.16), 1.8 * ui, true)
		var nub := c + nub_offset
		var nub_r := radius * MobileTouchControls.STICK_NUB_RATIO
		draw_circle(nub, nub_r + 5.0 * ui, Color(accent, 0.20 if is_active else 0.06))
		draw_circle(nub, nub_r, Color(0.11, 0.16, 0.24, 0.88 if is_active else 0.46).lerp(Color(0.36, 0.24, 0.06, 0.92), glow))
		draw_arc(nub, nub_r, 0.0, TAU, 48, accent, (1.8 if is_active else MobileTouchControls.HAIRLINE_PT) * ui, true)
		if is_sprinting:
			MobileTouchControls._draw_label(self, "SPRINT", c - Vector2(0.0, radius + 16.0 * ui), 11.0 * ui, 90.0 * ui, Color(1.0, 0.84, 0.34, glow))


class _SteerPadView extends Control:
	var steer_value: float = 0.0
	var is_active: bool = false
	var tilt: bool = false
	var ui: float = 1.0
	var _style := StyleBoxFlat.new()

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		var accent := Color(0.32, 0.88, 1.0, 0.95) if is_active or tilt else Color(0.76, 0.86, 0.96, 0.45)
		_style.bg_color = MobileTouchControls.COL_BG_DARK
		_style.border_color = accent
		_style.set_border_width_all(maxi(1, roundi(MobileTouchControls.HAIRLINE_PT * ui)))
		_style.set_corner_radius_all(roundi(size.y * 0.5))
		_style.anti_aliasing = true
		draw_style_box(_style, Rect2(Vector2.ZERO, size))
		var c := size * 0.5
		var half := size.x * 0.5 - size.y * 0.5
		draw_line(c - Vector2(half, 0.0), c + Vector2(half, 0.0), Color(1.0, 1.0, 1.0, 0.14), 3.0 * ui, true)
		for s: float in [-1.0, 1.0]:
			var tip := c + Vector2(s * (half + size.y * 0.22), 0.0)
			draw_polyline(PackedVector2Array([tip + Vector2(-s * 7.0, -7.0) * ui, tip, tip + Vector2(-s * 7.0, 7.0) * ui]), Color(1.0, 1.0, 1.0, 0.60), 2.4 * ui, true)
		var puck := c + Vector2(steer_value * half, 0.0)
		if absf(steer_value) > 0.02:
			draw_line(c, puck, accent.lerp(MobileTouchControls.COL_AMBER_GLOW, smoothstep(0.6, 1.0, absf(steer_value))), 3.0 * ui, true)
		var r := size.y * 0.36
		draw_circle(puck, r, Color(0.09, 0.14, 0.21, 0.94))
		draw_arc(puck, r, 0.0, TAU, 40, accent, 1.8 * ui, true)
		for i in 3:
			var spoke := Vector2.from_angle(-PI * 0.5 + steer_value * 1.45 + TAU / 3.0 * i) * (r - 3.0 * ui)
			draw_line(puck, puck + spoke, Color(0.86, 0.92, 0.98, 0.78), 2.6 * ui, true)
		draw_circle(puck, 5.0 * ui, Color(0.90, 0.22, 0.20, 0.95))


class _ButtonView extends Control:
	var title: String = ""
	var subtitle: String = ""
	var font_pt: float = 13.0
	var corner_pt: float = 14.0             # Large = circle / pill
	var bg: Color = Color.BLACK
	var border: Color = Color.WHITE
	var pressed: bool = false
	var highlight: bool = false
	var pedal_glow: Color = Color.TRANSPARENT   # Set = drawn as a pedal: tread grooves and light strips of this colour
	var ui: float = 1.0
	var _style := StyleBoxFlat.new()
	var _sheen := StyleBoxFlat.new()

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		var fill := bg
		var edge := border
		var line_pt := MobileTouchControls.HAIRLINE_PT
		if pressed:
			fill = bg.lerp(pedal_glow, 0.26) if pedal_glow.a > 0.0 else bg.lightened(0.20)
			fill.a = 0.90
			edge = Color(1.0, 1.0, 1.0, 0.92)
			line_pt = 1.75
		elif highlight:
			fill = bg.lerp(MobileTouchControls.COL_AMBER_GLOW, 0.20)
			fill.a = 0.84
			edge = MobileTouchControls.COL_AMBER_GLOW
			line_pt = 1.75
		var radius := minf(corner_pt * ui, minf(size.x, size.y) * 0.5)
		_style.bg_color = fill
		_style.border_color = edge
		_style.set_border_width_all(maxi(1, roundi(line_pt * ui)))
		_style.set_corner_radius_all(roundi(radius))
		_style.corner_detail = 12
		_style.anti_aliasing = true
		draw_style_box(_style, Rect2(Vector2.ZERO, size))
		# Light falling on the upper half of the glass
		var inset := line_pt * ui
		_sheen.bg_color = Color(1.0, 1.0, 1.0, 0.055)
		_sheen.corner_radius_top_left = roundi(maxf(0.0, radius - inset))
		_sheen.corner_radius_top_right = _sheen.corner_radius_top_left
		_sheen.corner_detail = 12
		draw_style_box(_sheen, Rect2(Vector2.ONE * inset, Vector2(size.x - inset * 2.0, size.y * 0.5 - inset)))
		if pedal_glow.a > 0.0:
			_draw_pedal(radius)
		var lines := title.split("\n")
		var step := font_pt * 1.15 * ui
		var total := step * lines.size() + (10.0 * ui if subtitle != "" else 0.0)
		var y := (size.y - total) * 0.5 + step * 0.5
		var max_w := size.x - 10.0 * ui
		for line in lines:
			MobileTouchControls._draw_label(self, line, Vector2(size.x * 0.5, y), font_pt * ui, max_w, Color(0.97, 0.98, 1.0, 0.98))
			y += step
		if subtitle != "":
			MobileTouchControls._draw_label(self, subtitle, Vector2(size.x * 0.5, y - step * 0.5 + 6.0 * ui), 9.0 * ui, max_w, Color(0.90, 0.95, 1.0, 0.72))


	func _draw_pedal(radius: float) -> void:
		# Tread: a dark groove with a lit lower lip, leaving the label's band free
		var label_half := font_pt * 1.15 * ui * title.split("\n").size() * 0.5 + 5.0 * ui
		var x0 := 16.0 * ui
		var x1 := size.x - x0
		var step := 9.0 * ui
		var line := maxf(1.0, ui)
		var y := 15.0 * ui
		while y <= size.y - 14.0 * ui:
			if absf(y - size.y * 0.5) > label_half:
				draw_line(Vector2(x0, y), Vector2(x1, y), Color(0.0, 0.0, 0.0, 0.50), line * 1.5)
				draw_line(Vector2(x0, y + line * 1.5), Vector2(x1, y + line * 1.5), Color(1.0, 1.0, 1.0, 0.30 if pressed else 0.17), line)
			y += step
		# Light strips down both edges, bleeding into the glass
		var top := radius * 0.9
		var bottom := size.y - top
		var bleed := Color(pedal_glow, 0.62 if pressed else 0.34)
		var none := Color(pedal_glow, 0.0)
		for side: float in [0.0, 1.0]:
			var edge_x := absf(side * size.x - 3.0 * ui)
			var in_x := absf(side * size.x - 19.0 * ui)
			draw_polygon(
				PackedVector2Array([Vector2(edge_x, top), Vector2(in_x, top + 8.0 * ui), Vector2(in_x, bottom - 8.0 * ui), Vector2(edge_x, bottom)]),
				PackedColorArray([bleed, none, none, bleed]))
			draw_line(Vector2(edge_x, top), Vector2(edge_x, bottom), Color(pedal_glow, 1.0 if pressed else 0.90), 2.5 * ui, true)
			draw_line(Vector2(edge_x, top + 4.0 * ui), Vector2(edge_x, bottom - 4.0 * ui), Color(pedal_glow.lightened(0.65), 0.95), ui, true)


class _TouchButtonSpec extends RefCounted:
	var id: String = ""
	var mode: String = "onfoot"             # "onfoot", "driving" or "both"
	var keycode: Key = KEY_NONE             # Held for as long as the button is
	var tap_key: Key = KEY_NONE             # Pressed and released at once
	var drag_look: bool = false             # Dragging off the button turns the camera while it stays held
	var view: _ButtonView
	var rect: Rect2 = Rect2()
	var pressed: bool = false
	var touch_idx: int = -1
	var alpha: float = 0.0


# =============================================================================
# LIFECYCLE
# =============================================================================

func _init() -> void:
	name = "MobileTouchControls"
	layer = 12
	process_priority = -10                  # Deliver input before the nodes that use it run


func _ready() -> void:
	_ensure_ui_built()
	if not _explicit_enabled_set:
		_enabled = is_mobile_or_touch_platform()
	allow_mouse_preview = allow_mouse_preview and not _is_phone_os()
	_sync_visibility()
	_layout_controls()
	get_viewport().size_changed.connect(_layout_controls)
	Input.joy_connection_changed.connect(_on_joy_connection_changed)


func _exit_tree() -> void:
	_release_all_inputs()


func _notification(what: int) -> void:
	# A call, the app switcher or a tab change swallows the finger lifts: never keep walking or flowing water because of it
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT or what == NOTIFICATION_APPLICATION_PAUSED or what == NOTIFICATION_WM_WINDOW_FOCUS_OUT:
		if _ui_built and _enabled:
			_release_all_inputs()


func _process(delta: float) -> void:
	advance(delta)


## One frame of look filtering, tilt, pad detection and fades. Public so that tests can step it without a main loop.
func advance(delta: float) -> void:
	if not _enabled or _modal_hidden or not _ui_built:
		return
	_poll_gamepad()
	_step_look(delta)
	_step_tilt(delta)
	_push_to_targets()
	_step_visuals(delta)


## Detects touchscreen devices and mobile web browsers (iOS Safari / Android Chrome).
static func is_mobile_or_touch_platform() -> bool:
	return DisplayServer.is_touchscreen_available() or _is_phone_os()


static func _is_phone_os() -> bool:
	return OS.has_feature("web_android") or OS.has_feature("web_ios") or OS.has_feature("android") or OS.has_feature("ios")


# =============================================================================
# PUBLIC API
# =============================================================================

func set_enabled(on: bool) -> void:
	_ensure_ui_built()
	_explicit_enabled_set = true
	if _enabled and not on:
		_release_all_inputs()
	_enabled = on
	_sync_visibility()
	_layout_controls()


func toggle_enabled() -> bool:
	set_enabled(not _enabled)
	return _enabled


func is_enabled() -> bool:
	return _enabled


func set_modal_hidden(hidden: bool) -> void:
	_ensure_ui_built()
	if hidden and not _modal_hidden:
		_release_all_inputs()
	_modal_hidden = hidden
	_sync_visibility()
	_layout_controls()


func is_modal_hidden() -> bool:
	return _modal_hidden


func get_move_vector() -> Vector2:
	return move_vec


func is_sprinting() -> bool:
	return sprint_held


func get_drive_inputs() -> Dictionary:
	return {"throttle": throttle_val, "brake": brake_val, "steer": steer_axis}


func set_sensitivity(val: float) -> void:
	look_sensitivity = clampf(val, 0.1, 5.0)


## Filtered look movement since the last call, in handle_mouse_look() pixels.
func consume_look_delta() -> Vector2:
	var out := look_delta
	look_delta = Vector2.ZERO
	_look_unread_t = 0.0
	return out


## The same movement as an angle, ready for PlayerController.apply_touch_look() and Engine9Controller.apply_touch_chase_orbit().
func consume_look_radians() -> Vector2:
	return consume_look_delta() * LOOK_RAD_PER_PX


## Current turn rate in look pixels per second, including the glide after a flick.
func get_look_velocity() -> Vector2:
	return _look_vel


## Call every frame while something worth aiming at is near the crosshair. `screen_offset` is the target minus the
## crosshair in viewport pixels, `strength` 0..1. Slows the look over the target and leans toward it, but only while the
## finger is already moving, so the camera never turns by itself.
func apply_aim_assist_hint(screen_offset: Vector2, strength: float) -> void:
	_aim_offset = screen_offset
	_aim_strength = clampf(strength, 0.0, 1.0)
	_aim_ttl = AIM_HINT_TTL


func set_driving_mode(driving: bool) -> void:
	_ensure_ui_built()
	if is_driving_mode == driving:
		return
	_release_all_inputs()
	is_driving_mode = driving
	_ops_open = false
	_layout_controls()
	driving_mode_changed.emit(is_driving_mode)


## Shows or hides situational buttons. Keys: enter_rig, interact, use_tool, pump_panel, crouch, orders, or any button id.
## A key that was never passed keeps its automatic behaviour. pump_panel = true also moves PUMP PANEL from the OPS drawer
## into the thumb arc; false removes it altogether.
func set_context_visibility(flags: Dictionary) -> void:
	_ensure_ui_built()
	var changed := false
	for key in flags:
		var id := _resolve_button_id(String(key))
		var on := bool(flags[key])
		if _ctx_flags.get(id) != on:
			_ctx_flags[id] = on
			changed = true
	if changed:
		_layout_controls()


## Takes a full prompt ("[E] Carry Victim to Safety") or a short name and shows it on the context badge.
func set_context_label(txt: String) -> void:
	_ensure_ui_built()
	var parsed := shorten_prompt(txt)
	_prompt_wants_rig = bool(parsed["rig"])
	var text := String(parsed["label"])
	if text == _context_label:
		return
	_context_label = text
	_context_live = text != "ACT"
	_refresh_context_badge()


func get_context_label() -> String:
	return _context_label


## Highlights a toggle that is switched on (e.g. "on_air", "tic", "strobes").
func set_pill_active(action_name: String, active: bool) -> void:
	_ensure_ui_built()
	var spec := _spec(action_name)
	if spec != null and spec.view.highlight != active:
		spec.view.highlight = active
		spec.view.queue_redraw()


func set_tilt_steering(on: bool) -> void:
	_ensure_ui_built()
	_tilt_on = on
	_tilt_deg = 0.0
	if on:
		_start_web_tilt()
	elif _steer_touch_idx == -1:
		_set_steer(0.0)
	_steer_view.tilt = on
	_steer_view.queue_redraw()
	_set_title("tilt", "TILT: ON" if on else "TILT: OFF")
	set_pill_active("tilt", on)


func is_tilt_steering() -> bool:
	return _tilt_on


## True while a controller is in use and the overlay is faded out.
func is_gamepad_active() -> bool:
	return _pad_active


func get_overlay_opacity() -> float:
	return _overlay_alpha


## Canvas units per point. Use it to size other mobile HUD elements to match.
func get_ui_scale() -> float:
	return _ui


## Safe margins in canvas units: x = left, y = top, z = right, w = bottom.
func get_safe_insets() -> Vector4:
	return _insets


## The canvas everything is laid out on, in canvas units (the override's size while one is set).
func get_canvas_size() -> Vector2:
	return _get_viewport_size()


func get_stick_home_center() -> Vector2:
	_ensure_ui_built()
	return _stick_home_center


func get_stick_rect() -> Rect2:
	return Rect2(_stick_active_center - Vector2.ONE * _stick_r, Vector2.ONE * _stick_r * 2.0)


func get_steer_pad_rect() -> Rect2:
	_ensure_ui_built()
	return _steer_rect


func get_button_rect(action_name: String) -> Rect2:
	_ensure_ui_built()
	var spec := _spec(action_name)
	return spec.rect if spec != null else Rect2()


## Whether the button can be pressed right now (right mode, drawer open, relevant).
func is_button_shown(action_name: String) -> bool:
	_ensure_ui_built()
	var spec := _spec(action_name)
	return spec != null and _wants_shown(spec)


func feed_touch_event(event: InputEvent) -> void:
	_handle_input_event(event)


## Lays the controls out for a given canvas instead of the real window (tests, previews). Empty = back to the window.
## Keys: size (Vector2, canvas units), ui_scale (float), phone (bool: cutout and home bar margins of an iPhone).
## An iPhone 15 Pro in a desktop window: {"phone": true, "ui_scale": canvas height / 393.0}.
func set_layout_override(metrics: Dictionary) -> void:
	_ensure_ui_built()
	_layout_override = metrics
	_layout_controls()


# =============================================================================
# PURE MATH
# =============================================================================

## Stick response: 0 inside the deadzone, then a soft start for doorways, 1 at the rim.
static func stick_response(raw_mag: float) -> float:
	return pow(clampf((raw_mag - STICK_DEADZONE) / (1.0 - STICK_DEADZONE), 0.0, 1.0), STICK_CURVE)


## Look pixels per point for a finger moving at `speed` pt/s that has travelled `travel` pt since it landed.
static func look_gain(speed: float, travel: float) -> float:
	var fine := lerpf(LOOK_FINE_GAIN, 1.0, smoothstep(2.0, LOOK_FINE_TRAVEL, travel))
	return LOOK_BASE_GAIN * fine * lerpf(1.0, LOOK_ACCEL_MAX, smoothstep(LOOK_SPEED_SLOW, LOOK_SPEED_FAST, speed))


static func shape_steer(raw: float) -> float:
	return signf(raw) * pow(clampf((absf(raw) - STEER_DEADZONE) / (1.0 - STEER_DEADZONE), 0.0, 1.0), STEER_CURVE)


## Steering angle in degrees from an accelerometer reading in screen axes: + = phone turned clockwise.
static func tilt_degrees(accel: Vector3) -> float:
	return rad_to_deg(asin(clampf(accel.x / accel.length(), -1.0, 1.0))) if accel.length() > 0.5 else 0.0


static func shape_tilt(deg: float) -> float:
	return signf(deg) * clampf((absf(deg) - TILT_DEADZONE_DEG) / (TILT_FULL_DEG - TILT_DEADZONE_DEG), 0.0, 1.0)


## Canvas units per point for a window `pts_h` points high. Phones get true points, so 44 pt stays 44 pt under the thumb.
static func ui_scale_for(canvas_h: float, pts_h: float, phone: bool) -> float:
	return clampf(canvas_h / maxf(1.0, pts_h if phone else maxf(pts_h, PREVIEW_MIN_HEIGHT)), 0.75, 5.0)


## Safe margins (left, top, right, bottom) in canvas units. `safe` and `window` are in device pixels. Safari reports the
## whole screen as safe, so a phone without reported insets gets the iPhone's: cutout at the sides, home bar below.
static func compute_safe_insets(canvas: Vector2, window: Vector2, safe: Rect2, ui_scale: float, phone: bool) -> Vector4:
	var out := Vector4(18.0, 12.0, 18.0, 16.0)
	if not phone:
		return out * ui_scale
	var found := Vector4.ZERO
	if safe.has_area() and window.x > 0.0 and window.y > 0.0:
		var k := canvas / window
		found = Vector4(safe.position.x * k.x, safe.position.y * k.y, (window.x - safe.end.x) * k.x, (window.y - safe.end.y) * k.y) / ui_scale
	if maxf(maxf(found.x, found.y), maxf(found.z, found.w)) > 1.0:
		out = Vector4(maxf(out.x, found.x + 4.0), maxf(out.y, found.y + 4.0), maxf(out.z, found.z + 4.0), maxf(out.w, found.w + 4.0))
	elif maxf(canvas.x, canvas.y) / maxf(1.0, minf(canvas.x, canvas.y)) >= NOTCH_ASPECT:
		if canvas.x > canvas.y:
			out = Vector4(NOTCH_SIDE_INSET, 12.0, NOTCH_SIDE_INSET, HOME_BAR_INSET)
		else:
			out = Vector4(18.0, NOTCH_TOP_INSET, 18.0, HOME_BAR_INSET)
	return out * ui_scale


## Picks the part of a prompt that the ACT button would do and shortens it to badge size.
## {label: "CARRY VICTIM", rig: false}; label "ACT" = nothing to do here. rig = the prompt offers boarding Engine 9.
static func shorten_prompt(prompt: String) -> Dictionary:
	var rest := prompt.strip_edges()
	var label := ""
	var rig := false
	if rest.find("[") == -1:
		label = rest
	while label == "" and rest.find("[") != -1:
		var open := rest.find("[")
		var close := rest.find("]", open)
		if close == -1:
			break
		var tags := rest.substr(open + 1, close - open - 1).to_upper().replace("/", " ").split(" ", false)
		var next := rest.find("[", close)
		var body := rest.substr(close + 1, (next - close - 1) if next != -1 else -1).strip_edges()
		rest = rest.substr(next) if next != -1 else ""
		if "F" in tags or "RIG" in tags or "Y" in tags:
			rig = true
		if "E" in tags or "ACT" in tags or "X" in tags or "□" in tags:
			label = body
	label = label.to_upper()
	if "PUMP PANEL" in label:
		label = "PUMP PANEL"
	for sep: String in ["—", "–", " - ", "•", "|", "(", ":", ","]:
		var cut := label.find(sep)
		if cut > 0:
			label = label.substr(0, cut)
	var picked := ""
	for word in label.split(" ", false):
		if word in ["THE", "A", "AN"]:
			continue
		if picked != "" and (word in ["TO", "FROM", "FOR", "WITH", "AND", "ON", "IN", "AT"] or picked.length() + 1 + word.length() > 16):
			break
		picked = word if picked == "" else picked + " " + word
	if picked.length() > 16:
		picked = picked.substr(0, 15) + "…"
	return {"label": picked if picked != "" else "ACT", "rig": rig}


# =============================================================================
# UI CONSTRUCTION
# =============================================================================

func _ensure_ui_built() -> void:
	if _ui_built:
		return
	_ui_built = true
	_ui_root = Control.new()
	_ui_root.name = "MobileControlsRoot"
	_ui_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_ui_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_ui_root)
	_stick_view = _ThumbstickView.new()
	_ui_root.add_child(_stick_view)
	_steer_view = _SteerPadView.new()
	_ui_root.add_child(_steer_view)

	# Thumb arc
	_add_button("use_spray", "onfoot", "USE\nSPRAY", 14.0, 99.0, COL_CRIMSON_BG, COL_CRIMSON_BORDER).drag_look = true
	_add_button("interact", "onfoot", "[E] ACT", 13.0, 18.0, COL_SLATE_BG, COL_SLATE_BORDER)
	_add_button("jump", "onfoot", "JUMP", 12.0, 99.0, COL_SLATE_BG, COL_SLATE_BORDER, "2× FLY").keycode = KEY_SPACE
	_add_button("crouch", "onfoot", "CROUCH", 11.0, 99.0, COL_SLATE_BG, COL_SLATE_BORDER).keycode = KEY_C
	_add_button("drive_toggle", "onfoot", "ENTER RIG", 13.0, 18.0, COL_CYAN_BG, COL_CYAN_BORDER)
	# Tactical tray
	_add_button("ops", "both", "OPS", 12.0, 99.0, COL_BG_DARK, COL_GOLD_BORDER)
	_add_button("3p_1p", "both", "3P/1P", 11.0, 99.0, COL_BG_DARK, COL_BORDER_SOFT)
	_add_button("dispatch", "both", "DISPATCH", 11.0, 99.0, COL_BG_DARK, Color(1.0, 0.34, 0.32, 0.62))
	_add_button("turnouts", "onfoot", "TURNOUTS", 11.0, 99.0, COL_BG_DARK, Color(1.0, 0.78, 0.28, 0.55))
	_add_button("on_air", "onfoot", "ON AIR", 11.0, 99.0, COL_BG_DARK, Color(0.32, 0.88, 1.0, 0.55))
	_add_button("tic", "onfoot", "TIC", 11.0, 99.0, COL_BG_DARK, Color(1.0, 0.48, 0.20, 0.60))
	_add_button("orders", "onfoot", "ORDERS", 11.0, 99.0, COL_BG_DARK, Color(0.70, 0.60, 1.0, 0.60)).tap_key = KEY_COMMA
	_add_button("pump", "both", "PUMP", 11.0, 99.0, COL_BG_DARK, Color(0.30, 0.94, 0.62, 0.55))
	# Driving
	var gas := _add_button("drive_gas", "driving", "GAS", 17.0, 20.0, COL_BG_DARK, Color(0.55, 1.0, 0.76, 0.42))
	gas.keycode = KEY_W
	gas.view.pedal_glow = COL_GAS_GLOW
	var brake := _add_button("drive_brake", "driving", "BRAKE\nREV", 14.0, 20.0, COL_BG_DARK, Color(1.0, 0.62, 0.62, 0.42))
	brake.keycode = KEY_S
	brake.view.pedal_glow = COL_BRAKE_GLOW
	_add_button("siren", "driving", "SIREN", 11.0, 99.0, COL_BG_DARK, Color(1.0, 0.36, 0.32, 0.68))
	_add_button("strobes", "driving", "STROBES", 11.0, 99.0, COL_BG_DARK, Color(0.36, 0.72, 1.0, 0.68))
	_add_button("bay_door", "driving", "BAY DOOR", 11.0, 99.0, COL_BG_DARK, Color(1.0, 0.80, 0.28, 0.60))
	_add_button("exit_rig", "driving", "EXIT RIG", 11.0, 99.0, COL_CYAN_BG, COL_CYAN_BORDER)
	_add_button("tilt", "driving", "TILT: OFF", 11.0, 99.0, COL_BG_DARK, COL_BORDER_SOFT)

	_pad_badge = _ButtonView.new()          # Outside the root, so it stays visible while the overlay is faded
	_pad_badge.title = "PAD CONNECTED"
	_pad_badge.font_pt = 10.0
	_pad_badge.corner_pt = 99.0
	_pad_badge.bg = COL_BG_DARK
	_pad_badge.border = COL_EMERALD_BORDER
	_pad_badge.visible = false
	add_child(_pad_badge)
	_layout_controls()


func _add_button(id: String, mode: String, title: String, font_pt: float, corner_pt: float, bg: Color, border: Color, subtitle: String = "") -> _TouchButtonSpec:
	var spec := _TouchButtonSpec.new()
	spec.id = id
	spec.mode = mode
	spec.view = _ButtonView.new()
	spec.view.name = "Btn_" + id
	spec.view.title = title
	spec.view.subtitle = subtitle
	spec.view.font_pt = font_pt
	spec.view.corner_pt = corner_pt
	spec.view.bg = bg
	spec.view.border = border
	spec.view.modulate.a = 0.0
	spec.view.visible = false
	_ui_root.add_child(spec.view)
	_buttons[id] = spec
	return spec


func _spec(action_name: String) -> _TouchButtonSpec:
	return _buttons.get(_resolve_button_id(action_name)) as _TouchButtonSpec


func _resolve_button_id(action_name: String) -> String:
	return action_name if _buttons.has(action_name) else String(_BUTTON_ALIASES.get(action_name, action_name))


func _set_title(id: String, title: String) -> void:
	var spec := _spec(id)
	if spec.view.title != title:
		spec.view.title = title
		spec.view.queue_redraw()


func _refresh_context_badge() -> void:
	var v := _spec("interact").view
	v.bg = COL_GOLD_BG if _context_live else COL_SLATE_BG
	v.border = COL_GOLD_BORDER if _context_live else COL_SLATE_BORDER
	v.title = "[E] ACT" if not _context_live else _context_label
	v.subtitle = "[E]" if _context_live else ""
	v.queue_redraw()


func _sync_visibility() -> void:
	visible = _enabled and not _modal_hidden


func _in_mode(spec: _TouchButtonSpec) -> bool:
	return spec.mode == "both" or spec.mode == ("driving" if is_driving_mode else "onfoot")


func _wants_shown(spec: _TouchButtonSpec) -> bool:
	if not _in_mode(spec) or not bool(_ctx_flags.get(spec.id, true)):
		return false
	match spec.id:
		"drive_toggle":
			return bool(_ctx_flags[spec.id]) if _ctx_flags.has(spec.id) else (_near_rig or _prompt_wants_rig)
		"pump":
			return _ops_open or _pump_in_arc()
		"turnouts", "on_air", "tic", "orders", "bay_door":
			return _ops_open
		"3p_1p", "dispatch":
			return _ops_open or not is_driving_mode
	return true


func _pump_in_arc() -> bool:
	return not is_driving_mode and bool(_ctx_flags.get("pump", false))


# =============================================================================
# LAYOUT
# =============================================================================

func _get_viewport_size() -> Vector2:
	if _layout_override.has("size"):
		return _layout_override["size"]
	if is_inside_tree():
		var s := get_viewport().get_visible_rect().size
		if s.x >= 100.0 and s.y >= 100.0:
			return s
	return Vector2(1280.0, 720.0)


func _update_metrics(canvas: Vector2) -> void:
	var window := Vector2(DisplayServer.window_get_size())
	var phone := bool(_layout_override.get("phone", _is_phone_os()))
	if _layout_override.has("ui_scale"):
		_ui = float(_layout_override["ui_scale"])
	elif window.y > 0.0:
		_ui = ui_scale_for(canvas.y, window.y / maxf(1.0, DisplayServer.screen_get_scale()), _is_phone_os())
	else:
		_ui = 1.0
	# Only a real phone knows its safe area: on a desktop this is the monitor minus the menu bar
	var safe := Rect2(DisplayServer.get_display_safe_area()) if _is_phone_os() and not _layout_override.has("size") else Rect2()
	_insets = compute_safe_insets(canvas, window, safe, _ui, phone)


## `pos` and `sz` in canvas units.
func _place(id: String, pos: Vector2, sz: Vector2) -> void:
	var spec := _spec(id)
	spec.rect = Rect2(pos, sz)
	spec.view.ui = _ui
	spec.view.position = pos
	spec.view.size = sz
	spec.view.queue_redraw()


## Right-aligned rows of pills, wrapped to the available width. Returns the y below the last row.
func _place_pills(items: Array, right: float, top: float, max_w: float) -> float:
	var h := 40.0 * _ui
	var gap := 8.0 * _ui
	var y := top
	var row: Array = []
	var row_w := 0.0
	for i in range(items.size() + 1):
		var w := float(items[i][1]) * _ui if i < items.size() else INF
		if row_w + w > max_w and not row.is_empty():
			var x := right - (row_w - gap)
			for it: Array in row:
				_place(String(it[0]), Vector2(x, y), Vector2(float(it[1]) * _ui, h))
				x += float(it[1]) * _ui + gap
			y += h + gap
			row = []
			row_w = 0.0
		if i < items.size():
			row.append(items[i])
			row_w += w + gap
	return y


func _layout_controls() -> void:
	if not _ui_built:
		return
	var vp := _get_viewport_size()
	_update_metrics(vp)
	var u := _ui
	var portrait := vp.y > vp.x
	var left := _insets.x
	var right := vp.x - _insets.z
	var bottom := vp.y - _insets.w

	_stick_r = (STICK_OUTER_RADIUS_PORTRAIT if portrait else STICK_OUTER_RADIUS) * u
	_stick_home_center = Vector2(left + (4.0 if portrait else 22.0) * u + _stick_r, bottom - 14.0 * u - _stick_r)
	if _stick_touch_idx == -1:
		_stick_active_center = _stick_home_center
	_sync_stick_view()

	# Thumb arc around USE
	var use_d := (80.0 if portrait else 90.0) * u
	var use := Vector2(right - use_d - 4.0 * u, bottom - use_d - 6.0 * u)
	_place("use_spray", use, Vector2.ONE * use_d)
	_place("jump", Vector2(use.x + use_d - 66.0 * u, use.y - 74.0 * u), Vector2.ONE * 62.0 * u)
	_place("crouch", Vector2(use.x - 66.0 * u, bottom - 60.0 * u), Vector2.ONE * 56.0 * u)
	var badge := Vector2(106.0 if portrait else 132.0, 50.0) * u
	var badge_pos := Vector2(use.x - 8.0 * u - badge.x, bottom - 68.0 * u - badge.y)
	_place("interact", badge_pos, badge)
	var above := badge_pos - Vector2(0.0, 54.0 * u)
	_place("drive_toggle", above, Vector2(badge.x, 46.0 * u))

	# Top-right tray: one row, and the drawer below it when open
	var top := _insets.y + 4.0 * u
	var width := right - left
	if is_driving_mode:
		_place_pills([["ops", 54.0], ["siren", 64.0], ["strobes", 78.0], ["exit_rig", 82.0]], right, top, width)
		_place_pills(_DRAWER_DRIVE, right, top + 48.0 * u, width)
	else:
		_place_pills([["ops", 54.0], ["3p_1p", 58.0], ["dispatch", 84.0]], right, top, width)
		_place_pills(_DRAWER_FOOT, right, top + 48.0 * u, width)
	var pump := _spec("pump")
	pump.view.title = "PUMP PANEL" if _pump_in_arc() else "PUMP"
	pump.view.font_pt = 13.0 if _pump_in_arc() else 11.0
	if _pump_in_arc():
		_place("pump", above - Vector2(0.0, 54.0 * u if is_button_shown("drive_toggle") else 0.0), Vector2(badge.x, 46.0 * u))

	# Driving
	var steer := Vector2(150.0 if portrait else 226.0, 72.0) * u
	_steer_rect = Rect2(Vector2(left + (0.0 if portrait else 10.0) * u, bottom - steer.y - 14.0 * u), steer)
	_steer_view.ui = u
	_steer_view.position = _steer_rect.position
	_steer_view.size = steer
	_steer_view.queue_redraw()
	_place("tilt", _steer_rect.position - Vector2(0.0, 50.0 * u), Vector2(84.0, 40.0) * u)
	var gas := Vector2(76.0 if portrait else 88.0, 136.0) * u
	_place("drive_gas", Vector2(right - gas.x - 4.0 * u, bottom - gas.y - 6.0 * u), gas)
	var brake := Vector2(76.0 if portrait else 88.0, 104.0) * u
	_place("drive_brake", Vector2(right - gas.x - brake.x - 18.0 * u, bottom - brake.y - 6.0 * u), brake)

	_stick_view.visible = not is_driving_mode
	_steer_view.visible = is_driving_mode
	_pad_badge.ui = u
	_pad_badge.size = Vector2(128.0, 26.0) * u
	_pad_badge.position = Vector2((vp.x - _pad_badge.size.x) * 0.5, bottom - 30.0 * u)
	_pad_badge.queue_redraw()

	# Also runs whenever a contextual button comes or goes, which is nobody else's business
	var key := [_ui, _insets, vp, is_driving_mode, _enabled]
	if key != _layout_key:
		_layout_key = key
		layout_changed.emit()


func _sync_stick_view() -> void:
	var half := _stick_r + 30.0 * _ui
	_stick_view.ui = _ui
	_stick_view.radius = _stick_r
	_stick_view.position = _stick_active_center - Vector2.ONE * half
	_stick_view.size = Vector2.ONE * half * 2.0
	_stick_view.queue_redraw()


func _step_visuals(delta: float) -> void:
	# Boarding distance, when nobody tells us through set_context_visibility()
	var near := true
	var player := _target(PLAYER_GROUP) as Node3D
	var rig := _target(RIG_GROUP) as Node3D
	if player != null and rig != null:
		var p := (rig.global_transform.affine_inverse() * player.global_position).abs()
		near = Vector2(maxf(0.0, p.x - 1.3), maxf(0.0, p.z - 4.6)).length() < (3.0 if _near_rig else 2.5) and p.y < 4.0
	var rig_before := is_button_shown("drive_toggle")
	_near_rig = near
	if _pump_in_arc() and rig_before != is_button_shown("drive_toggle"):
		_layout_controls()

	if _ops_open:
		_ops_idle_t += delta
		if _ops_idle_t > DRAWER_IDLE_S:
			_set_ops_open(false)
	for id: String in _buttons:
		var spec := _buttons[id] as _TouchButtonSpec
		var shown := _wants_shown(spec)
		if spec.pressed and not shown:
			_touch_roles[spec.touch_idx] = "idle"
			_release_button(spec)
		var goal := 0.0
		if shown:
			goal = 0.55 if id == "interact" and not _context_live and not spec.pressed else 1.0
		if spec.alpha != goal:
			spec.alpha = move_toward(spec.alpha, goal, delta * 7.0) if _in_mode(spec) else 0.0
			spec.view.modulate.a = spec.alpha
			spec.view.visible = spec.alpha > 0.01

	var glow := 1.0 if sprint_held else 0.0
	if _stick_view.glow != glow:
		_stick_view.glow = move_toward(_stick_view.glow, glow, delta * 9.0)
		_stick_view.queue_redraw()

	_overlay_alpha = move_toward(_overlay_alpha, 0.0 if _pad_active else 1.0, delta * 4.0)
	_ui_root.modulate.a = _overlay_alpha
	_ui_root.visible = _overlay_alpha > 0.005
	_badge_t = maxf(0.0, _badge_t - delta)
	_pad_badge.modulate.a = move_toward(_pad_badge.modulate.a, 0.9 if _badge_t > 0.0 else 0.0, delta * 3.0)
	_pad_badge.visible = _pad_badge.modulate.a > 0.01


func _set_ops_open(open: bool) -> void:
	_ops_open = open
	_ops_idle_t = 0.0
	set_pill_active("ops", open)


# =============================================================================
# CONTROLLER AUTO-HIDE
# =============================================================================

func _on_joy_connection_changed(_device: int, connected: bool) -> void:
	if connected:
		_badge_t = 3.0                      # Say so; the overlay stays until the pad is really used
	elif Input.get_connected_joypads().is_empty():
		_set_pad_active(false)


## Polled, because the action wheels run first and keep pad events from reaching _input().
func _poll_gamepad() -> void:
	if _pad_active:
		return
	for d in Input.get_connected_joypads():
		for axis in [JOY_AXIS_LEFT_X, JOY_AXIS_LEFT_Y, JOY_AXIS_RIGHT_X, JOY_AXIS_RIGHT_Y, JOY_AXIS_TRIGGER_LEFT, JOY_AXIS_TRIGGER_RIGHT]:
			if absf(Input.get_joy_axis(d, axis)) > PAD_AXIS_THRESHOLD:
				_note_pad_activity()
				return
		for button in range(JOY_BUTTON_A, JOY_BUTTON_DPAD_RIGHT + 1):
			if Input.is_joy_button_pressed(d, button as JoyButton):
				_note_pad_activity()
				return


func _note_pad_activity() -> void:
	if _touch_roles.is_empty():             # A finger on the glass wins
		_set_pad_active(true)


func _set_pad_active(active: bool) -> void:
	if active == _pad_active:
		return
	_pad_active = active
	_badge_t = 3.0 if active else 0.0
	if active:
		_set_ops_open(false)
		_look_glide = Vector2.ZERO
	else:
		_overlay_alpha = 1.0
		_ui_root.modulate.a = 1.0
		_ui_root.visible = true
	gamepad_mode_changed.emit(active)


# =============================================================================
# MULTITOUCH ROUTING: every finger keeps the role it landed with
# =============================================================================

func _input(event: InputEvent) -> void:
	if not _injecting_input:
		_handle_input_event(event)


func _handle_input_event(event: InputEvent) -> void:
	if not _enabled or _modal_hidden or event == null:
		return
	if event is InputEventScreenTouch:
		var te := event as InputEventScreenTouch
		if te.pressed and not te.canceled:
			_on_touch_down(te.index, te.position)
		else:
			_on_touch_up(te.index)
	elif event is InputEventScreenDrag:
		_on_touch_drag((event as InputEventScreenDrag).index, (event as InputEventScreenDrag).position)
	elif event is InputEventJoypadButton:
		if event.is_pressed():
			_note_pad_activity()
	elif event is InputEventJoypadMotion:
		if absf((event as InputEventJoypadMotion).axis_value) > PAD_AXIS_THRESHOLD:
			_note_pad_activity()
	elif allow_mouse_preview and event is InputEventMouse and event.device != InputEvent.DEVICE_ID_EMULATION:
		# Desktop preview: the left mouse button is one finger
		if event is InputEventMouseButton and (event as InputEventMouseButton).button_index == MOUSE_BUTTON_LEFT:
			if event.is_pressed():
				_mouse_preview_down = true
				_on_touch_down(_MOUSE_IDX, (event as InputEventMouseButton).position)
			elif _mouse_preview_down:
				_mouse_preview_down = false
				_on_touch_up(_MOUSE_IDX)
		elif event is InputEventMouseMotion and _mouse_preview_down:
			_on_touch_drag(_MOUSE_IDX, (event as InputEventMouseMotion).position)


func _on_touch_down(idx: int, pos: Vector2) -> void:
	if _touch_roles.has(idx):               # Its lift was lost (system gesture): finish the old touch first
		_on_touch_up(idx)
	var woke := _pad_active
	_set_pad_active(false)
	_touch_last[idx] = pos
	_touch_start[idx] = pos
	_touch_roles[idx] = "idle"
	var vp := _get_viewport_size()

	# Nearest button wins where the enlarged hit areas overlap
	var best: _TouchButtonSpec = null
	var best_d := INF
	for id: String in _buttons:
		var spec := _buttons[id] as _TouchButtonSpec
		if spec.pressed or not _wants_shown(spec) or not spec.rect.grow(6.0 * _ui).has_point(pos):
			continue
		var d := pos.distance_to(pos.clamp(spec.rect.position, spec.rect.end)) * 1000.0 + pos.distance_to(spec.rect.get_center())
		if d < best_d:
			best_d = d
			best = spec
	if best != null:
		if not woke:                        # The first tap after using a pad only brings the buttons back
			_press_button(best, idx)
		_consume_input_safely()
		return

	if is_driving_mode:
		if _steer_touch_idx == -1 and (_steer_rect.grow(24.0 * _ui).has_point(pos) or (pos.x < vp.x * 0.44 and pos.y > vp.y * 0.34)):
			_steer_touch_idx = idx
			_touch_roles[idx] = "steer"
			# On the pad the position counts; anywhere else the thumb starts from straight ahead
			_steer_origin_x = _steer_rect.get_center().x if _steer_rect.grow(10.0 * _ui).has_point(pos) else pos.x
			_update_steer(pos.x)
			_consume_input_safely()
			return
	elif _stick_touch_idx == -1 and pos.x < vp.x * 0.44 and pos.y > vp.y * 0.30:
		_stick_touch_idx = idx
		_touch_roles[idx] = "stick"
		_stick_active_center = _clamp_stick_center(pos, vp)
		_stick_grab = _stick_active_center - pos
		_update_stick(pos)
		_sync_stick_view()
		_consume_input_safely()
		return

	if pos.x >= vp.x * 0.44 and (_look_touch_idx == -1 or String(_touch_roles.get(_look_touch_idx, "")) != "look"):
		_touch_roles[idx] = "look"          # Also takes over from a finger that was looking off the USE button
		_begin_look(idx)


func _on_touch_drag(idx: int, pos: Vector2) -> void:
	if not _touch_roles.has(idx):           # Landed while a menu was open
		return
	var moved := pos - (_touch_last[idx] as Vector2)
	_touch_last[idx] = pos
	var role := String(_touch_roles[idx])
	if role == "stick":
		_update_stick(pos)
	elif role == "steer":
		_update_steer(pos.x)
	elif role == "look":
		_add_look(idx, moved)
	elif role.begins_with("btn:"):
		var spec := _buttons[role.substr(4)] as _TouchButtonSpec
		if spec.drag_look:
			if _look_touch_idx == -1 and pos.distance_to(_touch_start[idx]) > BUTTON_LOOK_SLOP * _ui:
				_begin_look(idx)
				moved = Vector2.ZERO        # The slop itself must not jump the view
			_add_look(idx, moved)
	if role != "idle":
		_consume_input_safely()


func _on_touch_up(idx: int) -> void:
	var role := String(_touch_roles.get(idx, ""))
	_touch_roles.erase(idx)
	_touch_last.erase(idx)
	_touch_start.erase(idx)
	if idx == _look_touch_idx:
		_end_look()
	if role == "stick":
		_reset_stick()
	elif role == "steer":
		_steer_touch_idx = -1
		_steer_view.is_active = false
		_set_steer(0.0)
	elif role.begins_with("btn:"):
		var spec := _buttons[role.substr(4)] as _TouchButtonSpec
		if spec.pressed and spec.touch_idx == idx:
			_release_button(spec)
	if role != "" and role != "look" and role != "idle":
		_consume_input_safely()


func _consume_input_safely() -> void:
	if is_inside_tree():
		get_viewport().set_input_as_handled()


# =============================================================================
# THUMBSTICK, STEERING & TILT
# =============================================================================

func _clamp_stick_center(pos: Vector2, vp: Vector2) -> Vector2:
	var lo := Vector2(_insets.x, vp.y * 0.24) + Vector2.ONE * _stick_r
	var hi := Vector2(vp.x * 0.46, vp.y - _insets.w) - Vector2.ONE * _stick_r
	return Vector2(clampf(pos.x, lo.x, maxf(lo.x, hi.x)), clampf(pos.y, minf(lo.y, hi.y), hi.y))


func _update_stick(pos: Vector2) -> void:
	var offset := pos + _stick_grab - _stick_active_center
	var dist := offset.length()
	if dist > _stick_r * STICK_FOLLOW:      # Tow the base, so reversing direction never needs a long way back
		var vp := _get_viewport_size()
		_stick_active_center = _clamp_stick_center(pos + _stick_grab - offset / dist * _stick_r * STICK_FOLLOW, vp)
		offset = pos + _stick_grab - _stick_active_center
		dist = offset.length()
		_sync_stick_view()
	var raw := minf(1.0, dist / _stick_r)
	var dir := offset / dist if dist > 0.001 else Vector2.ZERO
	move_vec = dir * stick_response(raw)
	sprint_held = raw > (SPRINT_RELEASE if sprint_held else SPRINT_THRESHOLD)
	_stick_view.is_active = true
	_stick_view.is_sprinting = sprint_held
	_stick_view.nub_offset = dir * raw * _stick_r
	_stick_view.queue_redraw()
	_sync_move_keys()


func _reset_stick() -> void:
	_stick_touch_idx = -1
	move_vec = Vector2.ZERO
	sprint_held = false
	_stick_active_center = _stick_home_center
	_stick_view.is_active = false
	_stick_view.is_sprinting = false
	_stick_view.nub_offset = Vector2.ZERO
	_sync_stick_view()
	_sync_move_keys()
	_push_to_targets()


func _update_steer(x: float) -> void:
	_steer_view.is_active = true
	_set_steer(shape_steer(clampf((x - _steer_origin_x) / maxf(1.0, _steer_rect.size.x * 0.5 - 30.0 * _ui), -1.0, 1.0)))


func _set_steer(v: float) -> void:
	steer_axis = v
	_steer_view.steer_value = v
	_steer_view.queue_redraw()
	_set_virtual_key(KEY_A, v < -0.15)
	_set_virtual_key(KEY_D, v > 0.15)
	_push_to_targets()


func _step_tilt(delta: float) -> void:
	if not _tilt_on or not is_driving_mode:
		return
	var deg := _web_tilt_degrees() if OS.has_feature("web") else tilt_degrees(Input.get_accelerometer())
	_tilt_deg = lerpf(_tilt_deg, deg, 1.0 - exp(-delta / TILT_TAU))
	if _steer_touch_idx == -1:              # A thumb on the pad overrides the tilt
		_set_steer(shape_tilt(_tilt_deg))


## Godot has no motion sensors on the web, so Safari's own event is used. It only asks for permission from inside a tap:
## the touchend of the very tap that pressed the TILT button.
func _start_web_tilt() -> void:
	if not OS.has_feature("web"):
		return
	JavaScriptBridge.eval("""
	(function () {
		if (window.__st9Tilt !== undefined || typeof DeviceOrientationEvent === 'undefined') return;
		window.__st9Tilt = 0;
		var listen = function () {
			window.addEventListener('deviceorientation', function (e) {
				var a = (screen.orientation && screen.orientation.angle !== undefined) ? screen.orientation.angle : (window.orientation || 0);
				a = (a + 360) % 360;
				window.__st9Tilt = (a === 90 ? e.beta : a === 270 ? -e.beta : a === 180 ? -e.gamma : e.gamma) || 0;
			});
		};
		if (typeof DeviceOrientationEvent.requestPermission !== 'function') { listen(); return; }
		document.addEventListener('touchend', function () {
			DeviceOrientationEvent.requestPermission()
				.then(function (r) { if (r === 'granted') listen(); else window.__st9Tilt = undefined; })
				.catch(function () { window.__st9Tilt = undefined; });
		}, { once: true, capture: true });
	})();
	""", true)


func _web_tilt_degrees() -> float:
	var v: Variant = JavaScriptBridge.eval("window.__st9Tilt || 0", true)
	return float(v) if v is float or v is int else 0.0


# =============================================================================
# LOOK: normalise to points -> acceleration curve -> smoothing -> glide
# =============================================================================

func _begin_look(idx: int) -> void:
	_look_touch_idx = idx
	_look_raw = Vector2.ZERO
	_look_backlog = Vector2.ZERO
	_look_glide = Vector2.ZERO              # Touching the screen stops the spin
	_look_vel = Vector2.ZERO
	_look_travel = 0.0
	_look_speed = 0.0


func _add_look(idx: int, moved: Vector2) -> void:
	if idx == _look_touch_idx and moved.length() < _get_viewport_size().length() * 0.35:   # More is a reused touch id
		_look_raw += moved / _ui
		_look_travel += moved.length() / _ui


func _end_look() -> void:
	_look_touch_idx = -1
	_look_backlog += _look_raw * look_gain(_look_speed, _look_travel) * look_sensitivity
	_look_raw = Vector2.ZERO
	_look_glide = _look_vel.limit_length(LOOK_GLIDE_MAX) if _look_vel.length() > LOOK_GLIDE_MIN else Vector2.ZERO


func _step_look(delta: float) -> void:
	var dt := clampf(delta, 0.001, 0.1)
	_aim_ttl = maxf(0.0, _aim_ttl - dt)
	var held := _look_touch_idx != -1
	if held:
		var speed := _look_raw.length() / dt
		_look_speed = lerpf(_look_speed, speed, 1.0 - exp(-dt / (0.02 if speed > _look_speed else 0.07)))
		var gain := look_gain(_look_speed, _look_travel) * look_sensitivity
		if _aim_ttl > 0.0 and _look_raw != Vector2.ZERO:
			var canvas_h := _get_viewport_size().y
			var close := _aim_strength * (1.0 - smoothstep(0.03, 0.18, _aim_offset.length() / canvas_h))
			gain *= 1.0 - 0.40 * close
			# Screen offset -> angle (64 degree camera) -> look pixels; closes at most part of the gap per second
			_look_backlog += _aim_offset / canvas_h * deg_to_rad(64.0) / LOOK_RAD_PER_PX * (1.0 - exp(-2.2 * close * dt))
		_look_backlog += _look_raw * gain
		_look_raw = Vector2.ZERO
	var out := _look_backlog * (1.0 - exp(-dt / LOOK_FILTER_TAU))
	_look_backlog -= out
	if not held and _look_glide != Vector2.ZERO:
		var keep := exp(-dt / LOOK_GLIDE_TAU)
		out += _look_glide * LOOK_GLIDE_TAU * (1.0 - keep)
		_look_glide *= keep
		if _look_glide.length() < 4.0:
			_look_glide = Vector2.ZERO
	if _look_backlog.length() < 0.01:
		_look_backlog = Vector2.ZERO
	_look_vel = _look_vel.lerp(out / dt, 1.0 - exp(-dt / 0.03)) if held else out / dt
	_look_unread_t += dt
	if _look_unread_t > 0.25:               # Nobody polls: do not save up a turn for whoever asks first
		look_delta = Vector2.ZERO
	if out != Vector2.ZERO:
		look_delta += out
		look_dragged.emit(out)


# =============================================================================
# BUTTONS
# =============================================================================

func _press_button(spec: _TouchButtonSpec, idx: int) -> void:
	spec.pressed = true
	spec.touch_idx = idx
	_touch_roles[idx] = "btn:" + spec.id
	spec.view.pressed = true
	spec.view.queue_redraw()
	_ops_idle_t = 0.0
	if spec.keycode != KEY_NONE:
		_set_virtual_key(spec.keycode, true)
	if spec.tap_key != KEY_NONE:
		_set_virtual_key(spec.tap_key, true)
		_set_virtual_key(spec.tap_key, false)
	match spec.id:
		"drive_gas":
			throttle_val = 1.0
		"drive_brake":
			brake_val = 1.0
		"use_spray":
			_set_virtual_mouse(MOUSE_BUTTON_LEFT, true)
		"ops":
			_set_ops_open(not _ops_open)
		"tilt":
			set_tilt_steering(not _tilt_on)
	_emit_virtual_action(spec.id, true)
	_push_to_targets()
	_injecting_input = true                 # Clicks a handler injects in response are not new touches
	action_pressed.emit(spec.id)
	_injecting_input = false

	if spec.id == "jump":
		var now := Time.get_ticks_msec()
		var double := now - _last_jump_tap_ms <= DOUBLE_TAP_FLY_MS
		_last_jump_tap_ms = -10000 if double else now
		# A linked PlayerController takes off on its own double Space; toggling flight here as well would cancel it
		if double and not (inject_input_events and _target(PLAYER_GROUP) != null):
			action_pressed.emit("superman_fly")


func _release_button(spec: _TouchButtonSpec) -> void:
	spec.pressed = false
	spec.touch_idx = -1
	spec.view.pressed = false
	spec.view.queue_redraw()
	if spec.keycode != KEY_NONE:
		_set_virtual_key(spec.keycode, false)
	match spec.id:
		"drive_gas":
			throttle_val = 0.0
		"drive_brake":
			brake_val = 0.0
		"use_spray":
			_set_virtual_mouse(MOUSE_BUTTON_LEFT, false)
	_emit_virtual_action(spec.id, false)
	_push_to_targets()
	action_released.emit(spec.id)


func _release_all_inputs() -> void:
	if not _ui_built:
		return
	_touch_roles.clear()
	_touch_last.clear()
	_touch_start.clear()
	_mouse_preview_down = false
	_begin_look(-1)
	look_delta = Vector2.ZERO
	_reset_stick()
	_steer_touch_idx = -1
	_steer_view.is_active = false
	_set_steer(0.0)
	for id: String in _buttons:
		var spec := _buttons[id] as _TouchButtonSpec
		if spec.pressed:
			_release_button(spec)
	for k: int in _virtual_keys_held.keys():
		_set_virtual_key(k as Key, false)
	_set_virtual_mouse(MOUSE_BUTTON_LEFT, false)
	_unlink_targets()


# =============================================================================
# DELIVERY
# =============================================================================

func _target(group: StringName) -> Node:
	return get_tree().get_first_node_in_group(group) if is_inside_tree() else null


## Analog values straight to the real controllers; the injected WASD keys only serve systems that read nothing else.
func _push_to_targets() -> void:
	if not inject_input_events or not _enabled or _modal_hidden:
		return
	var player := _target(PLAYER_GROUP)
	var rig := _target(RIG_GROUP)
	if player != null:
		player.call("set_touch_mode", true)
		player.call("set_touch_move", move_vec, sprint_held)
		player.call("set_touch_primary", (_buttons["use_spray"] as _TouchButtonSpec).pressed)
	if rig != null:
		rig.call("set_touch_mode", true)
		rig.call("set_touch_driving_input", throttle_val, brake_val, steer_axis)
	_linked = player != null or rig != null


func _unlink_targets() -> void:
	if not _linked:
		return
	_linked = false
	for group: StringName in [PLAYER_GROUP, RIG_GROUP]:
		var node := _target(group)
		if node != null:
			node.call("set_touch_mode", false)


func _sync_move_keys() -> void:
	_set_virtual_key(KEY_W, move_vec.y < -0.22)
	_set_virtual_key(KEY_S, move_vec.y > 0.22)
	_set_virtual_key(KEY_A, move_vec.x < -0.22)
	_set_virtual_key(KEY_D, move_vec.x > 0.22)
	_set_virtual_key(KEY_SHIFT, sprint_held)


func _set_virtual_key(keycode: Key, pressed: bool) -> void:
	if bool(_virtual_keys_held.get(keycode, false)) == pressed:
		return
	_virtual_keys_held[keycode] = pressed
	var ev := InputEventKey.new()
	ev.keycode = keycode
	ev.physical_keycode = keycode
	ev.pressed = pressed
	_inject(ev)


func _set_virtual_mouse(button: MouseButton, pressed: bool) -> void:
	if bool(_virtual_mouse_held.get(button, false)) == pressed:
		return
	_virtual_mouse_held[button] = pressed
	var ev := InputEventMouseButton.new()
	ev.button_index = button
	ev.pressed = pressed
	ev.position = Vector2(-1000.0, -1000.0)
	ev.device = InputEvent.DEVICE_ID_EMULATION
	_inject(ev)


func _emit_virtual_action(action_name: String, pressed: bool) -> void:
	if InputMap.has_action(action_name):
		var ev := InputEventAction.new()
		ev.action = action_name
		ev.pressed = pressed
		ev.strength = 1.0 if pressed else 0.0
		_inject(ev)


func _inject(ev: InputEvent) -> void:
	if inject_input_events:
		var before := _injecting_input
		_injecting_input = true
		Input.parse_input_event(ev)
		_injecting_input = before
