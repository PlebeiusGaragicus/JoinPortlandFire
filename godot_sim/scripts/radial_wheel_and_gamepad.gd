class_name RadialWheelAndGamepad
extends CanvasLayer
## V11 CONTROLLER UX — input device detection, 8-slice radial action wheel & Bluetooth pad shortcuts.
##
##   1. Tracks the active input family (gamepad / touch / keyboard+mouse) and rewrites "[E]" style
##      prompts for it: format_prompt("[E] Open Door") -> "[X] Open Door" on Xbox, "[□] ..." on DualSense.
##   2. GTA-style wheel. Hold LB / L1, hold Tab, or call open_wheel() from a touch button. Aim with the
##      right stick, mouse or thumb; release to confirm -> wheel_action_triggered(action_id).
##   3. Edge-triggered pad shortcuts -> controller_action(action_id), plus get_gamepad_axes().
##      D-pad Left sends "command_orders" (V13 Incident Command wheel). Turnouts and high beams, which used
##      to be there, are on this wheel.
##   4. external_wheel_open: another wheel is up, so this one stays shut and its shortcuts stay quiet.
##
## Events used here are marked handled, so a parent's own _input() never sees the same button twice.
## Add this node AFTER MobileTouchControls: later siblings get _input() first, and it must see raw touches.
## Left alone on purpose, because PlayerController / Engine9Controller poll them: A, B, L3, both sticks, LT, RT.

signal input_mode_changed(mode_name: String)
signal wheel_action_triggered(action_id: String)
signal controller_action(action_id: String)

enum InputMode { KBM, GAMEPAD, TOUCH }
enum PadStyle { XBOX, PLAYSTATION }
enum WheelSource { NONE, PAD, KEY, API }

const MODE_NAMES := { InputMode.KBM: "kbm", InputMode.GAMEPAD: "gamepad", InputMode.TOUCH: "touch" }

const EMULATED_DEVICE := -1              # Godot's id for mouse-from-touch and touch-from-mouse events
const MODE_AXIS_THRESHOLD := 0.28
const STICK_DEADZONE := 0.16
const TRIGGER_DEADZONE := 0.06
const PRIMARY_USE_THRESHOLD := 0.35      # Same pull PlayerController uses for RT
const SELECT_THRESHOLD := 0.35           # Stick travel needed to pick a slice
const DEBOUNCE_MS := 70
const SHORT_TAP_MS := 350
const ANIM_SEC := 0.12
const TOUCH_SHADOW_MS := 250             # Keys and clicks this soon after a touch were injected by touch controls
const TOUCH_ADOPT_MS := 120              # open_wheel() this soon after a finger lands belongs to that finger

const SLICE_COUNT := 8
const SLICE_ARC := TAU / 8.0
const SLICE_HYSTERESIS := 0.07           # Radians past the border before the highlight moves (stops flicker)
const TOUCH_DRAG_MIN_PX := 34.0
const MOUSE_AIM_MIN_PX := 30.0
const MOUSE_AIM_MAX_PX := 110.0

## Slice 0 is at twelve o'clock, then clockwise: [action_id, title, description]
const ON_FOOT_SLICES: Array = [
	["turnout_toggle", "Turnout Gear", "Uniform / Turnouts"],
	["scba_toggle", "Scott SCBA Air", "Go On / Off Air"],
	["dispatch", "BOEC Dispatch", "Open 911 CAD"],
	["tic_toggle", "Thermal Camera", "FLIR TIC"],
	["gear_menu", "Crew & Gear", "Role / Lockers"],
	["deploy_safety", "Scene Safety", "Flares / Light / Tape"],
	["drop_tool", "Drop / Stow", "Equipped Tool"],
	["perspective", "Camera View", "Third / First Person"],
]
const DRIVING_SLICES: Array = [
	["siren", "Siren Cycle", "Wail / Yelp / Phaser"],
	["strobes", "Emergency Strobes", "Opticom On / Off"],
	["air_horn", "Air Horn Blast", "Grover Horn"],
	["pump_panel", "Pump Interlock", "OK To Pump"],
	["bay_door", "Bay 1 Door", "Open / Close"],
	["wipers", "Wipers Mode", "Auto / Low / High"],
	["dispatch", "BOEC Dispatch", "Open 911 CAD"],
	["headlights", "High Beams", "Headlights"],
]

const PAD_SHORTCUT_BUTTONS: Array = [
	JOY_BUTTON_X, JOY_BUTTON_Y, JOY_BUTTON_RIGHT_SHOULDER, JOY_BUTTON_RIGHT_STICK,
	JOY_BUTTON_DPAD_UP, JOY_BUTTON_DPAD_DOWN, JOY_BUTTON_DPAD_LEFT, JOY_BUTTON_DPAD_RIGHT,
	JOY_BUTTON_START, JOY_BUTTON_BACK, JOY_BUTTON_LEFT_SHOULDER,
]

const PLAYSTATION_LABELS := {
	"X": "□", "Y": "△", "A": "✕", "B": "○", "Hold B": "Hold ○", "Hold LB": "Hold L1",
	"LB": "L1", "RB": "R1", "LT": "L2", "RT": "R2", "Start": "Options", "Back": "Create",
}

const COL_GLASS := Color(0.045, 0.055, 0.075, 0.80)
const COL_GLASS_EDGE := Color(1.0, 1.0, 1.0, 0.20)
const COL_CRIMSON := Color(0.74, 0.07, 0.11, 0.94)
const COL_CRIMSON_DARK := Color(0.42, 0.03, 0.06, 0.94)
const COL_GOLD := Color(1.0, 0.80, 0.30, 1.0)
const COL_TEXT := Color(0.95, 0.97, 1.0, 1.0)
const COL_DIM := Color(0.68, 0.74, 0.82, 1.0)

## Keyboard key -> Xbox-style label. PlayStation names are substituted afterwards. Editable at runtime.
var gamepad_prompts := {
	"E": "X", "F": "Y", "G": "D-Right", "O": "D-Up", "B": "Hold LB", "N": "D-Down",
	"LMB": "RT", "RMB": "LT", "Q": "Hold B", "C": "B", "CTRL": "B", "SPACE": "A", "SHIFT": "L3",
	"V": "R3", "H": "RB", "L": "D-Up", "K": "Hold LB", "J": "L3", "I": "Start", "M": "Back", "TAB": "LB",
	"Y": "D-Up", "P": "D-Right", "`": "D-Left", ",": "D-Left",
	"W": "LS-Up", "S": "LS-Down", "A": "LS-Left", "D": "LS-Right", "RT": "RT", "LT": "LT",
}
var touch_prompts := {                   # Names printed on the MobileTouchControls buttons
	"E": "ACT", "F": "RIG", "LMB": "USE", "RT": "USE", "RMB": "AIM", "LT": "AIM", "SPACE": "JUMP",
	"V": "3P/1P", "B": "TURNOUTS", "O": "ON AIR", "Y": "TIC", "N": "DISPATCH", "P": "PUMP",
	"H": "SIREN", "L": "STROBES", "G": "BAY DOOR",
	"Q": "WHEEL", "I": "WHEEL", "K": "WHEEL", "J": "WHEEL", "TAB": "WHEEL",
	"W": "STICK", "A": "STICK", "S": "STICK", "D": "STICK", "SHIFT": "STICK",
}

var input_mode: InputMode = InputMode.KBM
var pad_style: PadStyle = PadStyle.XBOX

## Set by IncidentCommandOrders while its wheel is up. Cancels this wheel and blocks it and the shortcuts.
var external_wheel_open := false:
	set(v):
		external_wheel_open = v
		_pad_down.clear()                # The other wheel takes the releases
		if v:
			close_wheel(false)

var _driving := false
var _near_rig := false
var _near_station := true
var _shortcuts_enabled := true

var _pad_device := 0
var _pad_style_cache: Dictionary = {}    # device -> PadStyle
var _pad_down: Dictionary = {}           # Vector2i(device, button) -> accepted press time in ms, -1 when ignored
var _pad_last_edge: Dictionary = {}      # Vector2i(device, button) -> last press or release in ms
var _key_regex: RegEx

var _canvas: Control
var _tween: Tween
var _open := false
var _source: WheelSource = WheelSource.NONE
var _hovered := -1
var _badges: Dictionary = {}
var _mouse_aim := Vector2.ZERO
var _fingers: Dictionary = {}            # finger index -> time it landed, ms
var _last_touch_ms := -TOUCH_SHADOW_MS
var _touch_index := -1
var _touch_absolute := false
var _touch_origin := Vector2.INF
var _font: Font
var _font_bold: FontVariation
var _pill: StyleBoxFlat


func _init() -> void:
	layer = 11
	_key_regex = RegEx.create_from_string("\\[([^\\[\\]]+)\\]")


func _ready() -> void:
	setup()


## Builds the wheel. Safe to call more than once; _ready() also calls it.
func setup() -> void:
	if _canvas:
		return
	_font = ThemeDB.fallback_font
	_font_bold = FontVariation.new()
	_font_bold.base_font = _font
	_font_bold.variation_embolden = 0.7
	_pill = StyleBoxFlat.new()
	_pill.bg_color = Color(0.02, 0.025, 0.035, 0.90)
	_pill.border_color = Color(COL_GOLD, 0.75)
	_pill.set_border_width_all(1)
	_pill.set_corner_radius_all(20)

	_canvas = Control.new()
	_canvas.name = "WheelCanvas"
	_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_canvas.visible = false
	_canvas.draw.connect(func() -> void: _draw_wheel(_canvas))
	_canvas.resized.connect(func() -> void: _canvas.pivot_offset = _canvas.size * 0.5)
	add_child(_canvas)
	Input.joy_connection_changed.connect(_on_joy_connection_changed)
	set_process(false)


func _notification(what: int) -> void:
	# The release event never arrives in these cases, so drop the wheel instead of leaving it stuck open
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT or what == NOTIFICATION_PAUSED:
		close_wheel(false)
		_pad_down.clear()
		_fingers.clear()


# =============================================================================
# CONTEXT SET BY THE GAME
# =============================================================================

func set_driving_mode(driving: bool) -> void:
	if _driving == driving:
		return
	_driving = driving
	_set_hovered(-1)
	if _canvas:
		_canvas.queue_redraw()


func is_driving_mode() -> bool:
	return _driving


## near_rig: D-Right on foot means the pump panel instead of the bay door.
## near_station: a short X tap while driving works the bay door.
func set_proximity_context(near_rig: bool, near_station: bool) -> void:
	_near_rig = near_rig
	_near_station = near_station


## Turn off while a modal menu is open so the D-pad and Tab reach its buttons.
func set_shortcuts_enabled(enabled: bool) -> void:
	_shortcuts_enabled = enabled
	if not enabled:
		_pad_down.clear()
		close_wheel(false)


## Live status shown on a slice and in the centre readout, e.g. ("scba_toggle", "4500 PSI"). "" clears it.
func set_slice_badge(action_id: String, badge: String) -> void:
	if str(_badges.get(action_id, "")) == badge:
		return
	_badges[action_id] = badge
	if _canvas and _canvas.visible:
		_canvas.queue_redraw()


# =============================================================================
# INPUT DEVICE TRACKING & PROMPTS
# =============================================================================

func get_input_mode_name() -> String:
	return MODE_NAMES[input_mode]


static func classify_pad_name(joy_name: String) -> PadStyle:
	var n := joy_name.to_lower().strip_edges()
	if n == "wireless controller":           # How a DualShock 4 reports itself over plain HID
		return PadStyle.PLAYSTATION
	for tag: String in ["dualsense", "dualshock", "playstation", "sony", "ps3", "ps4", "ps5"]:
		if n.contains(tag):
			return PadStyle.PLAYSTATION
	return PadStyle.XBOX


func _style_for_device(device: int) -> PadStyle:
	if not _pad_style_cache.has(device):
		_pad_style_cache[device] = classify_pad_name(Input.get_joy_name(device))
	return _pad_style_cache[device]


func _track_input_mode(event: InputEvent) -> void:
	if event is InputEventJoypadButton \
			or (event is InputEventJoypadMotion and absf((event as InputEventJoypadMotion).axis_value) > MODE_AXIS_THRESHOLD):
		_pad_device = event.device
		_set_input_mode(InputMode.GAMEPAD, _style_for_device(event.device))
	elif event is InputEventScreenTouch or event is InputEventScreenDrag:
		if event.device == EMULATED_DEVICE:
			return
		_last_touch_ms = Time.get_ticks_msec()
		if event is InputEventScreenTouch:
			if (event as InputEventScreenTouch).pressed:
				_fingers[event.index] = _last_touch_ms
			else:
				_fingers.erase(event.index)
		_set_input_mode(InputMode.TOUCH, pad_style)
	elif _is_touch_shadow(event):
		return
	elif event is InputEventKey or event is InputEventMouseButton:
		_set_input_mode(InputMode.KBM, pad_style)


## True for mouse / key events that a touch produced: Godot's emulated mouse, or keys injected by touch controls.
func _is_touch_shadow(event: InputEvent) -> bool:
	return event.device == EMULATED_DEVICE or not _fingers.is_empty() \
		or Time.get_ticks_msec() - _last_touch_ms < TOUCH_SHADOW_MS


## Also announces an Xbox -> DualSense swap, because every on-screen glyph changes with it.
func _set_input_mode(mode: InputMode, style: PadStyle) -> void:
	if mode == input_mode and style == pad_style:
		return
	input_mode = mode
	pad_style = style
	if _canvas and _canvas.visible:
		_canvas.queue_redraw()
	input_mode_changed.emit(MODE_NAMES[mode])


func _on_joy_connection_changed(device: int, connected: bool) -> void:
	_pad_style_cache.erase(device)
	if not connected:
		for key: Vector2i in _pad_down.keys():
			if key.x == device:
				_pad_down.erase(key)
		if _source == WheelSource.PAD and _pad_device == device:
			close_wheel(false)


## Rewrites keyboard hints for the active device. Pass the raw keyboard prompt, not an already formatted one.
## Handles combined hints ("[LMB / RT]" -> "[RT]") and leaves tags with unknown keys as they are.
func format_prompt(raw_prompt: String) -> String:
	if input_mode == InputMode.KBM or not raw_prompt.contains("["):
		return raw_prompt
	var out := ""
	var pos := 0
	for m in _key_regex.search_all(raw_prompt):
		out += raw_prompt.substr(pos, m.get_start() - pos) + _format_tag(m.get_string(1))
		pos = m.get_end()
	return out + raw_prompt.substr(pos)


func _format_tag(inner: String) -> String:
	var table: Dictionary = gamepad_prompts if input_mode == InputMode.GAMEPAD else touch_prompts
	var labels := PackedStringArray()
	for part in inner.split("/"):
		var key := part.strip_edges().to_upper()
		if not table.has(key):
			return "[" + inner + "]"
		var label := str(table[key])
		if input_mode == InputMode.GAMEPAD:
			label = _pad_label(label)
		if not labels.has(label):
			labels.append(label)
	return "[" + " / ".join(labels) + "]"


func _pad_label(xbox_label: String) -> String:
	if pad_style == PadStyle.PLAYSTATION:
		return PLAYSTATION_LABELS.get(xbox_label, xbox_label)
	return xbox_label


# =============================================================================
# EVENT ROUTING
# =============================================================================

func _input(event: InputEvent) -> void:
	_track_input_mode(event)
	if not _shortcuts_enabled or external_wheel_open:
		return
	var used := false
	if event is InputEventJoypadButton:
		used = _handle_pad_button(event as InputEventJoypadButton)
	elif event is InputEventKey:
		used = _handle_key(event as InputEventKey)
	elif _open:
		used = _handle_wheel_pointer(event)
	if used and is_inside_tree():
		get_viewport().set_input_as_handled()


func _handle_key(event: InputEventKey) -> bool:
	if event.keycode == KEY_TAB and not (event.alt_pressed or event.meta_pressed or event.ctrl_pressed):
		if event.pressed and not event.echo:
			_open_from(WheelSource.KEY)
		elif not event.pressed and _source == WheelSource.KEY:
			close_wheel(true)
		return true
	if _open and event.keycode == KEY_ESCAPE and event.pressed:
		close_wheel(false)
		return true
	return false


func _handle_pad_button(event: InputEventJoypadButton) -> bool:
	var button := event.button_index
	if _open and button == JOY_BUTTON_B and event.pressed:
		close_wheel(false)
		return true
	if button not in PAD_SHORTCUT_BUTTONS:
		return false

	var key := Vector2i(event.device, button)
	var now := Time.get_ticks_msec()
	var since_edge := now - int(_pad_last_edge.get(key, -DEBOUNCE_MS))
	if event.pressed:
		if _pad_down.has(key):
			return true
		_pad_last_edge[key] = now
		if since_edge < DEBOUNCE_MS:
			_pad_down[key] = -1
			return true
		_pad_down[key] = now
		if button == JOY_BUTTON_LEFT_SHOULDER:
			_open_from(WheelSource.PAD)
		elif _open:
			_pad_down[key] = -1                                   # Other shortcuts wait until the wheel is closed
		else:
			var action := _shortcut_for(button)
			if action != "":
				controller_action.emit(action)
		return true

	var pressed_at := int(_pad_down.get(key, -1))
	_pad_down.erase(key)
	_pad_last_edge[key] = now
	if button == JOY_BUTTON_LEFT_SHOULDER:
		if _source == WheelSource.PAD:
			close_wheel(true)
	elif button == JOY_BUTTON_X and _driving and _near_station and not _open \
			and pressed_at >= 0 and now - pressed_at <= SHORT_TAP_MS:
		controller_action.emit("bay_door")
	return true


## Action fired on press. X while driving is a short tap, so it fires on release instead.
func _shortcut_for(button: JoyButton) -> String:
	match button:
		JOY_BUTTON_X: return "" if _driving else "interact"
		JOY_BUTTON_Y: return "drive_toggle"
		JOY_BUTTON_RIGHT_SHOULDER: return "siren" if _driving else "scba_toggle"
		JOY_BUTTON_RIGHT_STICK: return "perspective"
		JOY_BUTTON_DPAD_UP: return "strobes" if _driving else "tic_toggle"
		JOY_BUTTON_DPAD_DOWN: return "dispatch"
		JOY_BUTTON_DPAD_LEFT: return "command_orders"
		JOY_BUTTON_DPAD_RIGHT: return "pump_panel" if (_driving or _near_rig) else "bay_door"
		JOY_BUTTON_START: return "gear_menu"
		JOY_BUTTON_BACK: return "toggle_radar"
	return ""


# =============================================================================
# GAMEPAD AXES
# =============================================================================

static func apply_radial_deadzone(v: Vector2, deadzone: float = STICK_DEADZONE) -> Vector2:
	var mag := v.length()
	if mag <= deadzone:
		return Vector2.ZERO
	return v / mag * minf(1.0, (mag - deadzone) / (1.0 - deadzone))


## Sticks of the pad used last. Godot axis signs: x+ is right, y+ is down / backwards. steer+ is right.
## look_vec is zero while either wheel is open, because the right stick is choosing a slice.
func get_gamepad_axes() -> Dictionary:
	var d := _pad_device
	var move := apply_radial_deadzone(Vector2(Input.get_joy_axis(d, JOY_AXIS_LEFT_X), Input.get_joy_axis(d, JOY_AXIS_LEFT_Y)))
	var look := Vector2.ZERO
	var wheel_up := _open or external_wheel_open
	if not wheel_up:
		look = apply_radial_deadzone(Vector2(Input.get_joy_axis(d, JOY_AXIS_RIGHT_X), Input.get_joy_axis(d, JOY_AXIS_RIGHT_Y)))
	var rt := clampf(Input.get_joy_axis(d, JOY_AXIS_TRIGGER_RIGHT), 0.0, 1.0)
	var lt := clampf(Input.get_joy_axis(d, JOY_AXIS_TRIGGER_LEFT), 0.0, 1.0)
	return {
		"move_vec": move,
		"look_vec": look,
		"throttle": rt if rt > TRIGGER_DEADZONE else 0.0,
		"brake": lt if lt > TRIGGER_DEADZONE else 0.0,
		"steer": move.x,
		"sprint": Input.is_joy_button_pressed(d, JOY_BUTTON_LEFT_STICK),
		"primary_use": rt > PRIMARY_USE_THRESHOLD and not wheel_up,
	}


# =============================================================================
# WHEEL STATE
# =============================================================================

func is_wheel_open() -> bool:
	return _open


## From a touch WHEEL button: call this on press, and the finger that just landed (or `touch_index`) aims the
## wheel by dragging and confirms by lifting. Otherwise use set_stick_vector() and close_wheel(), or tap a slice.
func open_wheel(touch_index: int = -1) -> void:
	if touch_index < 0:
		var newest := Time.get_ticks_msec() - TOUCH_ADOPT_MS
		for finger: int in _fingers:
			if int(_fingers[finger]) >= newest:
				newest = int(_fingers[finger])
				touch_index = finger
	_open_from(WheelSource.API, touch_index)


func _open_from(source: WheelSource, touch_index: int = -1) -> void:
	if _open or external_wheel_open or not _shortcuts_enabled:
		return
	setup()
	_open = true
	_source = source
	_hovered = -1
	_mouse_aim = Vector2.ZERO
	_touch_index = touch_index
	_touch_absolute = false
	_touch_origin = Vector2.INF
	set_process(source == WheelSource.PAD)
	_animate(true)


## confirm = true fires the highlighted slice (nothing if none is highlighted); false cancels.
func close_wheel(confirm := true) -> void:
	if not _open:
		return
	var action := get_hovered_action()
	_open = false
	_source = WheelSource.NONE
	_touch_index = -1
	set_process(false)
	_animate(false)
	if confirm and action != "":
		wheel_action_triggered.emit(action)


func get_hovered_action() -> String:
	return "" if _hovered < 0 else str(_slices()[_hovered][0])


## Aim the wheel. Up is (0, -1), as on Godot stick axes. A centred stick keeps the last highlight,
## so letting the stick spring back before releasing LB still confirms.
func set_stick_vector(v: Vector2) -> void:
	if not _open or v.length() < SELECT_THRESHOLD:
		return
	var ang := v.angle() + PI * 0.5                               # 0 at twelve o'clock, clockwise
	if _hovered >= 0 and absf(angle_difference(_hovered * SLICE_ARC, ang)) < SLICE_ARC * 0.5 + SLICE_HYSTERESIS:
		return
	_set_hovered(posmod(roundi(ang / SLICE_ARC), SLICE_COUNT))


func clear_selection() -> void:
	_set_hovered(-1)


func _slices() -> Array:
	return DRIVING_SLICES if _driving else ON_FOOT_SLICES


func _set_hovered(idx: int) -> void:
	if idx == _hovered:
		return
	_hovered = idx
	if _canvas:
		_canvas.queue_redraw()


func _process(_delta: float) -> void:
	set_stick_vector(Vector2(Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_X), Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_Y)))


func _animate(opening: bool) -> void:
	if _tween:
		_tween.kill()
		_tween = null
	if not is_inside_tree():
		_canvas.visible = opening
		return
	if opening:
		if not _canvas.visible:
			_canvas.scale = Vector2.ONE * 0.84
			_canvas.modulate.a = 0.0
		_canvas.visible = true
		_canvas.queue_redraw()
	_tween = create_tween().set_parallel().set_ignore_time_scale().set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)
	_tween.tween_property(_canvas, "scale", Vector2.ONE * (1.0 if opening else 0.90), ANIM_SEC)
	_tween.tween_property(_canvas, "modulate:a", 1.0 if opening else 0.0, ANIM_SEC)
	if not opening:
		_tween.chain().tween_callback(_canvas.hide)


## Mouse and touch aiming while the wheel is open. Returns true when the event was used.
func _handle_wheel_pointer(event: InputEvent) -> bool:
	if event is InputEventMouse and _is_touch_shadow(event):
		return true                                               # The touch itself does the work
	var center := _canvas.size * 0.5

	if event is InputEventMouseMotion:
		if _source == WheelSource.PAD:
			return true
		if Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
			_mouse_aim = (_mouse_aim + (event as InputEventMouseMotion).relative).limit_length(MOUSE_AIM_MAX_PX)
			_aim_pixels(_mouse_aim, MOUSE_AIM_MIN_PX)
		else:
			_aim_pixels((event as InputEventMouseMotion).position - center, _inner_radius() * 0.5)
		return true

	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			if Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
				_aim_pixels(mb.position - center, _inner_radius() * 0.5)
			close_wheel(true)
		elif mb.pressed and mb.button_index == MOUSE_BUTTON_RIGHT:
			close_wheel(false)
		return true

	if event is InputEventScreenTouch:
		var touch := event as InputEventScreenTouch
		if touch.index == _touch_index and not touch.pressed:
			var own_finger := _touch_absolute
			close_wheel(not touch.canceled)
			return own_finger                                     # The WHEEL button must still see its finger lift
		if touch.pressed and _touch_index < 0:
			var offset := touch.position - center
			if offset.length() > _outer_radius() * 1.08:
				return false                                      # Outside the wheel: movement stick or another button
			_touch_index = touch.index
			_touch_absolute = true
			_aim_pixels(offset, _inner_radius())
			return true

	if event is InputEventScreenDrag and (event as InputEventScreenDrag).index == _touch_index:
		var drag := event as InputEventScreenDrag
		if _touch_absolute:
			_aim_pixels(drag.position - center, _inner_radius())
		else:
			if not _touch_origin.is_finite():
				_touch_origin = drag.position - drag.relative
			_aim_pixels(drag.position - _touch_origin, TOUCH_DRAG_MIN_PX)
		return true
	return false


## Pointers have a real position, so moving back to the middle clears the highlight (release = cancel).
func _aim_pixels(offset: Vector2, min_px: float) -> void:
	if offset.length() < min_px:
		clear_selection()
	else:
		set_stick_vector(offset.normalized())


# =============================================================================
# WHEEL DRAWING (vectors only; redrawn on change, never per frame)
# =============================================================================

func _outer_radius() -> float:
	return minf(_canvas.size.x, _canvas.size.y) * 0.42


func _inner_radius() -> float:
	return _outer_radius() * 0.44


func _draw_wheel(c: Control) -> void:
	var center := c.size * 0.5
	var r1 := _outer_radius()
	var r0 := _inner_radius()
	var k := r1 / 400.0                                           # Design units: the wheel is 400 px in radius
	if k < 0.05:
		return
	c.draw_rect(Rect2(-c.size * 0.2, c.size * 1.4), Color(0.0, 0.0, 0.0, 0.34))
	var slices := _slices()
	for i in SLICE_COUNT:
		if i != _hovered:
			_draw_slice(c, center, r0, r1, k, i, slices[i], false)
	if _hovered >= 0:
		_draw_slice(c, center, r0, r1, k, _hovered, slices[_hovered], true)
	_draw_hub(c, center, r0, k, slices)


func _sector(center: Vector2, r0: float, r1: float, mid: float, gap: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	var steps := 20
	var h1 := SLICE_ARC * 0.5 - gap / r1                          # Gap in pixels, so the slice edges stay parallel
	var h0 := SLICE_ARC * 0.5 - gap / r0
	for s in steps + 1:
		pts.append(center + Vector2.from_angle(mid - h1 + 2.0 * h1 * s / steps) * r1)
	for s in steps + 1:
		pts.append(center + Vector2.from_angle(mid + h0 - 2.0 * h0 * s / steps) * r0)
	return pts


func _draw_slice(c: Control, center: Vector2, r0: float, r1: float, k: float, idx: int, slice: Array, hot: bool) -> void:
	var mid := idx * SLICE_ARC - PI * 0.5
	var outer := r1 * (1.06 if hot else 1.0)
	var inner := r0 + 8.0 * k
	var pts := _sector(center, inner, outer, mid, 3.0 * k)
	if hot:
		var cols := PackedColorArray()
		for p in pts.size():
			cols.append(COL_CRIMSON if p * 2 < pts.size() else COL_CRIMSON_DARK)
		c.draw_polygon(pts, cols)
	else:
		c.draw_colored_polygon(pts, COL_GLASS)
	var edge := pts.duplicate()
	edge.append(pts[0])
	c.draw_polyline(edge, Color(COL_GOLD, 0.9) if hot else COL_GLASS_EDGE, (2.0 if hot else 1.3) * k, true)

	var half := SLICE_ARC * 0.5 - 0.015
	if hot:
		for g in 4:
			c.draw_arc(center, outer + (5.0 + g * 4.0) * k, mid - half, mid + half, 28, Color(COL_GOLD, 0.34 - g * 0.08), 5.0 * k, true)
		c.draw_arc(center, outer + 3.0 * k, mid - half, mid + half, 28, COL_GOLD, 4.0 * k, true)
	else:
		c.draw_arc(center, outer - 3.5 * k, mid - half, mid + half, 28, Color(COL_CRIMSON, 0.85), 3.0 * k, true)

	var at := center + Vector2.from_angle(mid) * (inner + outer) * 0.5
	var badge := str(_badges.get(slice[0], ""))
	var lift := 12.0 if badge != "" else 0.0
	_draw_icon(c, str(slice[0]), at - Vector2(0.0, (18.0 + lift) * k), 25.0 * k, COL_GOLD if hot else COL_TEXT)
	_draw_text(c, str(slice[1]), at + Vector2(0.0, (29.0 - lift) * k), 19.0 * k, 182.0 * k, COL_TEXT, true)
	if badge != "":
		_draw_badge(c, badge, at + Vector2(0.0, 43.0 * k), 14.0 * k, 130.0 * k)


func _draw_hub(c: Control, center: Vector2, r0: float, k: float, slices: Array) -> void:
	c.draw_circle(center, r0 - 2.0 * k, Color(0.03, 0.035, 0.05, 0.90))
	c.draw_arc(center, r0 - 2.0 * k, 0.0, TAU, 96, COL_CRIMSON, 4.0 * k, true)
	c.draw_arc(center, r0 - 9.0 * k, 0.0, TAU, 96, Color(COL_GOLD, 0.45), 1.3 * k, true)
	if _hovered >= 0:
		var dir := Vector2.from_angle(_hovered * SLICE_ARC - PI * 0.5)
		var side := dir.orthogonal() * 9.0 * k
		var base := center + dir * (r0 - 20.0 * k)
		c.draw_colored_polygon(PackedVector2Array([base + side, base + dir * 13.0 * k, base - side]), COL_GOLD)

	var width := r0 * 1.62
	_draw_text(c, "ENGINE 9" if _driving else "PF&R STATION 9", center - Vector2(0.0, 84.0 * k), 15.0 * k, width * 0.7, COL_GOLD, true)
	if _hovered < 0:
		_draw_text(c, "Choose Action", center, 29.0 * k, width, COL_TEXT, true)
		_draw_text(c, _aim_hint(), center + Vector2(0.0, 34.0 * k), 16.0 * k, width, COL_DIM, false)
	else:
		var slice: Array = slices[_hovered]
		var badge := str(_badges.get(slice[0], ""))
		_draw_text(c, str(slice[1]), center - Vector2(0.0, 18.0 * k), 32.0 * k, width, COL_TEXT, true)
		_draw_text(c, str(slice[2]), center + Vector2(0.0, 14.0 * k), 18.0 * k, width, COL_DIM, false)
		if badge != "":
			_draw_badge(c, badge, center + Vector2(0.0, 46.0 * k), 18.0 * k, width * 0.85)
	_draw_text(c, _confirm_hint(), center + Vector2(0.0, 98.0 * k), 14.0 * k, width * 0.72, COL_DIM, false)


func _aim_hint() -> String:
	match input_mode:
		InputMode.GAMEPAD: return "Aim with the right stick"
		InputMode.TOUCH: return "Slide toward a slice"
	return "Move the mouse"


func _confirm_hint() -> String:
	match input_mode:
		InputMode.GAMEPAD: return "Release %s to select" % _pad_label("LB")
		InputMode.TOUCH: return "Release to select"
	return "Release Tab or click"


## Centred on `at` (x = middle, y = text middle). Shrinks to fit max_w.
func _draw_text(c: Control, text: String, at: Vector2, px: float, max_w: float, col: Color, bold: bool) -> void:
	var font: Font = _font_bold if bold else _font
	var size := maxi(6, roundi(px))
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	if w > max_w:
		size = maxi(6, floori(size * max_w / w))
		w = font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var pos := Vector2(at.x - w * 0.5, at.y + (font.get_ascent(size) - font.get_descent(size)) * 0.5)
	c.draw_string_outline(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, maxi(2, size / 5), Color(0.0, 0.0, 0.0, 0.65))
	c.draw_string(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)


func _draw_badge(c: Control, text: String, at: Vector2, px: float, max_w: float) -> void:
	var w := minf(max_w, _font_bold.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(6, roundi(px))).x)
	var box := Vector2(w + px * 1.3, px * 1.6)
	c.draw_style_box(_pill, Rect2(at - box * 0.5, box))
	_draw_text(c, text, at, px, max_w, COL_GOLD, true)


# --- Icons: coordinates are in a -1..1 box around `o`, scaled by `s` -----------------------------

func _line(c: Control, o: Vector2, s: float, col: Color, xy: Array, w := 0.11) -> void:
	c.draw_polyline(_points(o, s, xy), col, w * s, true)


func _fill(c: Control, o: Vector2, s: float, col: Color, xy: Array) -> void:
	c.draw_colored_polygon(_points(o, s, xy), col)


func _arc(c: Control, o: Vector2, s: float, col: Color, x: float, y: float, r: float, from_deg: float, to_deg: float, w := 0.11) -> void:
	c.draw_arc(o + Vector2(x, y) * s, r * s, deg_to_rad(from_deg), deg_to_rad(to_deg), 24, col, w * s, true)


func _points(o: Vector2, s: float, xy: Array) -> PackedVector2Array:
	var pts := PackedVector2Array()
	for i in range(0, xy.size(), 2):
		pts.append(o + Vector2(xy[i], xy[i + 1]) * s)
	return pts


func _draw_icon(c: Control, id: String, o: Vector2, s: float, col: Color) -> void:
	var soft := Color(col, 0.35)
	match id:
		"turnout_toggle":                                         # Bunker coat with reflective bands
			var coat := [-0.35, -0.85, 0.35, -0.85, 1.0, -0.35, 0.78, 0.15, 0.5, -0.05, 0.5, 0.9, -0.5, 0.9, -0.5, -0.05, -0.78, 0.15, -1.0, -0.35]
			_fill(c, o, s, soft, coat)
			_line(c, o, s, col, coat + [-0.35, -0.85])
			_line(c, o, s, col, [0.0, -0.85, 0.0, 0.9], 0.08)
			_line(c, o, s, COL_GOLD, [-0.5, 0.25, 0.5, 0.25], 0.16)
			_line(c, o, s, COL_GOLD, [-0.5, 0.65, 0.5, 0.65], 0.16)
		"scba_toggle":                                            # Air cylinder, valve and gauge
			_arc(c, o, s, col, -0.2, -0.3, 0.38, 180, 360)
			_line(c, o, s, col, [-0.58, -0.3, -0.58, 0.9, 0.18, 0.9, 0.18, -0.3])
			_fill(c, o, s, soft, [-0.58, 0.1, 0.18, 0.1, 0.18, 0.9, -0.58, 0.9])
			_line(c, o, s, col, [-0.2, -0.68, -0.2, -0.95, 0.6, -0.95, 0.6, -0.45])
			_arc(c, o, s, col, 0.6, -0.12, 0.32, 0, 360)
			_line(c, o, s, col, [0.6, -0.12, 0.75, -0.3], 0.09)
		"dispatch":                                               # Portable radio, transmitting
			_line(c, o, s, col, [-0.55, -0.25, 0.2, -0.25, 0.2, 0.95, -0.55, 0.95, -0.55, -0.25])
			_fill(c, o, s, soft, [-0.4, -0.08, 0.05, -0.08, 0.05, 0.25, -0.4, 0.25])
			_line(c, o, s, col, [-0.35, 0.5, 0.0, 0.5], 0.08)
			_line(c, o, s, col, [-0.35, 0.7, 0.0, 0.7], 0.08)
			_line(c, o, s, col, [-0.4, -0.25, -0.4, -0.95], 0.15)
			_arc(c, o, s, col, -0.2, -0.75, 0.45, -40, 40)
			_arc(c, o, s, col, -0.2, -0.75, 0.8, -40, 40)
		"tic_toggle":                                             # Viewfinder brackets around a heat source
			for q: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
				_line(c, o, s, col, [q.x * 0.95, q.y * 0.4, q.x * 0.95, q.y * 0.85, q.x * 0.5, q.y * 0.85])
			var flame := [0.05, -0.75, 0.2, -0.28, 0.34, -0.42, 0.5, 0.15, 0.3, 0.54, 0.0, 0.64, -0.3, 0.54, -0.5, 0.15, -0.32, -0.25, -0.12, -0.05]
			_fill(c, o, s, soft, flame)
			_line(c, o, s, col, flame + [0.05, -0.75], 0.09)
		"gear_menu":                                              # Fire helmet with front shield
			_arc(c, o, s, col, 0.0, 0.3, 0.68, 180, 360)
			_line(c, o, s, col, [-1.0, 0.42, -0.68, 0.3, 0.68, 0.3, 1.0, 0.42, 0.7, 0.62, -0.7, 0.62, -1.0, 0.42])
			_fill(c, o, s, COL_GOLD, [-0.24, -0.42, 0.24, -0.42, 0.2, 0.08, 0.0, 0.24, -0.2, 0.08])
		"deploy_safety":                                          # Traffic cone
			_line(c, o, s, col, [-0.95, 0.85, 0.95, 0.85], 0.17)
			_line(c, o, s, col, [-0.6, 0.8, -0.1, -0.85, 0.1, -0.85, 0.6, 0.8])
			_fill(c, o, s, COL_GOLD, [-0.27, -0.3, 0.27, -0.3, 0.36, 0.02, -0.36, 0.02])
			_fill(c, o, s, soft, [-0.43, 0.25, 0.43, 0.25, 0.52, 0.55, -0.52, 0.55])
		"drop_tool":                                              # Arrow down into a tray
			_line(c, o, s, col, [0.0, -0.9, 0.0, 0.3], 0.16)
			_line(c, o, s, col, [-0.42, -0.1, 0.0, 0.36, 0.42, -0.1], 0.16)
			_line(c, o, s, col, [-0.9, 0.25, -0.9, 0.85, 0.9, 0.85, 0.9, 0.25])
		"perspective":                                            # Eye
			_arc(c, o, s, col, 0.0, 0.62, 1.14, 213, 327)
			_arc(c, o, s, col, 0.0, -0.62, 1.14, 33, 147)
			_arc(c, o, s, col, 0.0, 0.0, 0.34, 0, 360)
			c.draw_circle(o, 0.15 * s, col)
		"siren":                                                  # Speaker with sound waves
			var horn := [-0.9, -0.28, -0.5, -0.28, 0.0, -0.72, 0.0, 0.72, -0.5, 0.28, -0.9, 0.28]
			_fill(c, o, s, soft, horn)
			_line(c, o, s, col, horn + [-0.9, -0.28])
			for r: float in [0.3, 0.6, 0.9]:
				_arc(c, o, s, col, 0.05, 0.0, r, -42, 42)
		"strobes":                                                # Light bar with flash rays
			_line(c, o, s, col, [-0.9, 0.2, 0.9, 0.2, 0.9, 0.62, -0.9, 0.62, -0.9, 0.2])
			_fill(c, o, s, Color(0.95, 0.20, 0.20), [-0.82, 0.28, -0.1, 0.28, -0.1, 0.54, -0.82, 0.54])
			_fill(c, o, s, Color(0.35, 0.60, 1.0), [0.1, 0.28, 0.82, 0.28, 0.82, 0.54, 0.1, 0.54])
			_line(c, o, s, col, [-0.6, 0.0, -0.85, -0.5])
			_line(c, o, s, col, [-0.2, -0.05, -0.28, -0.7])
			_line(c, o, s, col, [0.2, -0.05, 0.28, -0.7])
			_line(c, o, s, col, [0.6, 0.0, 0.85, -0.5])
		"air_horn":                                               # Long chrome trumpet
			var bell := [-0.95, -0.08, 0.15, -0.16, 0.7, -0.55, 0.7, 0.55, 0.15, 0.16, -0.95, 0.08]
			_fill(c, o, s, soft, bell)
			_line(c, o, s, col, bell + [-0.95, -0.08])
			_line(c, o, s, col, [-0.55, 0.12, -0.55, 0.6, 0.0, 0.6, 0.0, 0.16], 0.09)
			_line(c, o, s, col, [0.9, -0.35, 0.9, 0.35], 0.13)
		"pump_panel":                                             # Pressure gauge
			_arc(c, o, s, col, 0.0, 0.0, 0.88, 0, 360)
			for deg in range(150, 391, 48):
				var d := Vector2.from_angle(deg_to_rad(deg))
				_line(c, o, s, col, [d.x * 0.6, d.y * 0.6, d.x * 0.76, d.y * 0.76], 0.09)
			_line(c, o, s, COL_GOLD, [0.0, 0.0, 0.36, -0.42], 0.13)
			c.draw_circle(o, 0.13 * s, col)
			_line(c, o, s, col, [-0.25, 0.5, 0.25, 0.5], 0.09)
		"bay_door":                                               # Sectional door, half raised
			_line(c, o, s, col, [-0.9, 0.9, -0.9, -0.45, 0.0, -0.92, 0.9, -0.45, 0.9, 0.9])
			_fill(c, o, s, soft, [-0.62, -0.28, 0.62, -0.28, 0.62, 0.25, -0.62, 0.25])
			for y: float in [-0.28, 0.0, 0.25]:
				_line(c, o, s, col, [-0.62, y, 0.62, y], 0.09)
			_line(c, o, s, col, [-0.25, 0.72, 0.0, 0.47, 0.25, 0.72])
		"wipers":                                                 # Windshield with one swept blade
			_line(c, o, s, col, [-0.95, 0.55, -0.7, -0.45, -0.35, -0.6, 0.35, -0.6, 0.7, -0.45, 0.95, 0.55, -0.95, 0.55])
			_arc(c, o, s, soft, 0.0, 0.55, 0.85, 205, 335, 0.14)
			_line(c, o, s, COL_GOLD, [0.0, 0.55, 0.5, -0.25], 0.13)
			c.draw_circle(o + Vector2(0.0, 0.55) * s, 0.13 * s, col)
		"headlights":                                             # High-beam dash symbol
			_arc(c, o, s, col, 0.1, 0.0, 0.62, -90, 90)
			_line(c, o, s, col, [0.1, -0.62, -0.05, -0.3, -0.05, 0.3, 0.1, 0.62])
			for y: float in [-0.48, -0.16, 0.16, 0.48]:
				_line(c, o, s, COL_GOLD, [-0.95, y, -0.25, y])
