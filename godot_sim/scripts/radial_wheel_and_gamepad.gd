class_name RadialWheelAndGamepad
extends CanvasLayer
## V17 CONTROLLER UX & QUICK TOOL RADIAL — input device detection, 8-slice quick tool / tactical ops radial
## wheel & Bluetooth DualSense / Xbox gamepad ergonomics.
##
##   1. Tracks the active input family (gamepad / touch / keyboard+mouse) and rewrites "[E]" style
##      prompts for it: format_prompt("[E] Open Door") -> "[X] Open Door" on Xbox, "[□] ..." on DualSense.
##   2. GTA/Battlefield-style 8-slice wheel with pre-cached vector geometry (zero frame hitch on open/close).
##      Hold LB / L1, hold Tab, or call open_wheel() / open_tool_wheel(). Aim with right stick (with
##      anti-snapback protection + smooth radial deadzone + haptic detent), mouse, number keys 1-8, or thumb.
##      On foot in full Station 9, flips cleanly between QUICK TOOLS (Halligan, Flathead Axe, Pike Pole /
##      NY Hook, Chainsaw/K12, FLIR K65 TIC, Altair 4XR 4-Gas, Holmatro Jaws, Hose Nozzle) and OPS & GEAR
##      via RB/R1, Space, Mouse Wheel, or clicking the hub mode pill.
##   3. Edge-triggered pad shortcuts -> controller_action(action_id), plus get_gamepad_axes().
##      D-pad Left sends "command_orders" (Incident Command Orders wheel).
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
enum WheelMode { ACTIONS, TOOLS }

const MODE_NAMES := { InputMode.KBM: "kbm", InputMode.GAMEPAD: "gamepad", InputMode.TOUCH: "touch" }

const EMULATED_DEVICE := -1              # Godot's id for mouse-from-touch and touch-from-mouse events
const MODE_AXIS_THRESHOLD := 0.28
const STICK_DEADZONE := 0.16
const STICK_OUTER_DEADZONE := 0.96       # Guarantees full 1.0 deflection on worn DualSense / Xbox sticks
const TRIGGER_DEADZONE := 0.06
const PRIMARY_USE_THRESHOLD := 0.35      # Same pull PlayerController uses for RT
const SELECT_THRESHOLD := 0.34           # Stick travel needed to snap-select a slice
const SNAPBACK_GUARD_MS := 105           # Prevents DualSense/Xbox spring-back from flipping to opposite slice
const SNAPBACK_DROP_RATE := 0.14         # Rapid inward stick drop that arms the anti-snapback guard
const DEBOUNCE_MS := 70
const SHORT_TAP_MS := 350
const ANIM_SEC := 0.105
const TOUCH_SHADOW_MS := 250             # Keys and clicks this soon after a touch were injected by touch controls
const TOUCH_ADOPT_MS := 120              # open_wheel() this soon after a finger lands belongs to that finger

const SLICE_COUNT := 8
const SLICE_ARC := TAU / 8.0
const SLICE_HYSTERESIS := 0.085          # Radians (~4.9 deg) past divider before highlight moves (zero flicker)
const SECTOR_STEPS := 18
const TOUCH_DRAG_MIN_PX := 34.0
const MOUSE_AIM_MIN_PX := 28.0
const MOUSE_AIM_MAX_PX := 112.0

## Slice 0 is at twelve o'clock, then clockwise: [action_id, title, description]
const TOOL_SLICES: Array = [
	["tool_halligan", "Halligan Bar", "Forcible Entry · Irons"],
	["tool_flathead_axe", "Flathead Axe", "Entry · Roof Sounding"],
	["tool_ny_hook", "Pike / NY Hook", "6-ft Pull Ceiling · Sound"],
	["vent_saw", "Chainsaw / K12", "Stihl MS 462 R Vent Saw"],
	["tic_toggle", "FLIR K65 TIC", "NFPA 1801 Thermal Cam"],
	["gas_meter", "Altair 4XR 4-Gas", "CO · LEL · O2 · H2S"],
	["holmatro", "Holmatro Jaws", "720-Bar Rescue Spreader"],
	["tool_hoseline", "Hose Nozzle", "1¾\" Attack Preconnect"],
]
const ON_FOOT_SLICES: Array = [
	["turnout_toggle", "Turnout Gear", "Uniform / Turnouts"],
	["scba_toggle", "Scott SCBA Air", "Go On / Off Air"],
	["dispatch", "BOEC Dispatch", "Open 911 CAD"],
	["tic_toggle", "FLIR K65 TIC", "NFPA 1801 Thermal Cam"],
	["gear_menu", "Crew & Gear", "Role / Lockers"],
	["deploy_safety", "Scene Safety", "Flares / Light / Tape"],
	["drop_tool", "Drop / Stow", "Equipped Tool"],
	["perspective", "Camera View", "Third / First Person"],
]
const DRIVING_SLICES: Array = [
	["siren", "Siren Cycle", "Q2B / Wail / Yelp / Phaser"],
	["strobes", "Code-3 Strobes", "Whelen / Opticom"],
	["air_horn", "Air Horn Blast", "Grover Stuttertone"],
	["pump_panel", "Pump Interlock", "Waterous A171 Gear"],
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

# HDR-2D safe colors (all channels <= 0.98) + distinct per-tool / category accents
const COL_GLASS := Color(0.042, 0.052, 0.072, 0.84)
const COL_GLASS_HDR := Color(0.042, 0.052, 0.072, 0.90)
const COL_GLASS_EDGE := Color(1.0, 1.0, 1.0, 0.19)
const COL_CRIMSON := Color(0.76, 0.08, 0.12, 0.95)
const COL_CRIMSON_DARK := Color(0.42, 0.03, 0.06, 0.95)
const COL_GOLD := Color(0.98, 0.78, 0.28, 1.0)
const COL_TEXT := Color(0.95, 0.97, 0.99, 1.0)
const COL_DIM := Color(0.68, 0.75, 0.84, 1.0)

const SLICE_ACCENTS := {
	"tool_halligan": Color(0.96, 0.74, 0.24, 1.0),
	"tool_flathead_axe": Color(0.94, 0.28, 0.24, 1.0),
	"tool_ny_hook": Color(0.98, 0.80, 0.30, 1.0),
	"vent_saw": Color(0.98, 0.50, 0.14, 1.0),
	"tic_toggle": Color(0.28, 0.88, 0.98, 1.0),
	"gas_meter": Color(0.26, 0.92, 0.54, 1.0),
	"holmatro": Color(0.98, 0.66, 0.16, 1.0),
	"tool_hoseline": Color(0.22, 0.76, 0.98, 1.0),
	"scba_toggle": Color(0.32, 0.88, 0.98, 1.0),
	"turnout_toggle": Color(0.96, 0.76, 0.24, 1.0),
	"dispatch": Color(0.94, 0.28, 0.26, 1.0),
	"gear_menu": Color(0.96, 0.74, 0.26, 1.0),
	"deploy_safety": Color(0.98, 0.56, 0.16, 1.0),
	"drop_tool": Color(0.74, 0.80, 0.88, 1.0),
	"perspective": Color(0.42, 0.82, 0.96, 1.0),
	"siren": Color(0.96, 0.26, 0.24, 1.0),
	"strobes": Color(0.36, 0.66, 0.98, 1.0),
	"air_horn": Color(0.98, 0.78, 0.28, 1.0),
	"pump_panel": Color(0.28, 0.88, 0.98, 1.0),
	"bay_door": Color(0.96, 0.72, 0.24, 1.0),
	"wipers": Color(0.44, 0.84, 0.96, 1.0),
	"headlights": Color(0.98, 0.86, 0.42, 1.0),
}

## Keyboard key -> Xbox-style label. PlayStation names are substituted afterwards. Editable at runtime.
var gamepad_prompts := {
	"E": "X", "F": "Y", "G": "D-Right", "O": "D-Up", "B": "Hold LB", "N": "D-Down",
	"LMB": "RT", "RMB": "LT", "Q": "Hold B", "C": "B", "CTRL": "B", "SPACE": "A", "SHIFT": "L3",
	"V": "R3", "H": "RB", "L": "D-Up", "K": "Hold LB", "J": "L3", "I": "Start", "M": "Back", "TAB": "LB",
	"T": "D-Up", "Y": "D-Up", "Z": "Hold LB", "P": "D-Right", "`": "D-Left", ",": "D-Left",
	"W": "LS-Up", "S": "LS-Down", "A": "LS-Left", "D": "LS-Right", "RT": "RT", "LT": "LT",
}
var touch_prompts := {                   # Names printed on the MobileTouchControls buttons
	"E": "ACT", "F": "RIG", "LMB": "USE", "RT": "USE", "RMB": "AIM", "LT": "AIM", "SPACE": "JUMP",
	"V": "3P/1P", "B": "TURNOUTS", "O": "ON AIR", "T": "TIC", "Y": "TIC", "N": "DISPATCH", "P": "PUMP",
	"H": "SIREN", "L": "STROBES", "G": "BAY DOOR",
	"Q": "WHEEL", "I": "WHEEL", "K": "WHEEL", "J": "WHEEL", "Z": "WHEEL", "TAB": "WHEEL",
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
var _wheel_mode: WheelMode = WheelMode.TOOLS
var _mode_user_set := false

var _pad_device := 0
var _pad_style_cache: Dictionary = {}    # device -> PadStyle
var _pad_down: Dictionary = {}           # Vector2i(device, button) -> accepted press time in ms, -1 when ignored
var _pad_last_edge: Dictionary = {}      # Vector2i(device, button) -> last press or release in ms
var _key_regex: RegEx

# Smooth right-stick tracking & anti-snapback guard (DualSense / Xbox ergonomics)
var _stick_filtered := Vector2.ZERO
var _stick_prev_mag := 0.0
var _stick_snap_lock_until_ms := 0
var _stick_last_dir := Vector2.ZERO

var _canvas: Control
var _tween: Tween
var _open := false
var _source: WheelSource = WheelSource.NONE
var _hovered := -1
var _badges: Dictionary = {}
var _tool_badges: Dictionary = {}
var _mouse_aim := Vector2.ZERO
var _fingers: Dictionary = {}            # finger index -> time it landed, ms
var _last_touch_ms := -TOUCH_SHADOW_MS
var _touch_index := -1
var _touch_absolute := false
var _touch_origin := Vector2.INF
var _font: Font
var _font_bold: Font
var _font_condensed: Font
var _pill: StyleBoxFlat
var _mode_pill_style: StyleBoxFlat
var _hdr_2d := false

# Pre-cached sector polygon geometry per viewport size (zero trig/allocation on open or hover!)
var _geom_size := Vector2.ZERO
var _geom_r0 := 0.0
var _geom_r1 := 0.0
var _geom_k := 0.0
var _geom_center := Vector2.ZERO
var _geom_idle_pts: Array[PackedVector2Array] = []
var _geom_idle_edges: Array[PackedVector2Array] = []
var _geom_hot_pts: Array[PackedVector2Array] = []
var _geom_hot_edges: Array[PackedVector2Array] = []
var _geom_hot_cols: Array[PackedColorArray] = []
var _mode_pill_rect := Rect2()

# Lazy sibling refs for quick-tool direct equipping (resolved once, zero per-frame search)
var _player_ref: Node = null
var _comp_ref: Node = null
var _hose_ref: Node = null
var _tic_ref: Node = null
var _siblings_resolved := false


func _init() -> void:
	layer = 11
	_key_regex = RegEx.create_from_string("\\[([^\\[\\]]+)\\]")


func _ready() -> void:
	setup()


## Builds the wheel and pre-warms fonts, styles & sector geometry (zero hitch on first open).
## Safe to call more than once; _ready() also calls it.
func setup() -> void:
	if _canvas:
		return
	var use_sys := not OS.has_feature("web") and not OS.has_feature("ios")
	if use_sys:
		var sf := SystemFont.new()
		sf.font_names = PackedStringArray(["Avenir Next", "SF Pro Text", "Helvetica Neue", "Arial"])
		sf.font_weight = 500
		_font = sf
		var sfb := SystemFont.new()
		sfb.font_names = PackedStringArray(["Avenir Next", "SF Pro Text", "Helvetica Neue", "Arial"])
		sfb.font_weight = 700
		_font_bold = sfb
		var sfc := SystemFont.new()
		sfc.font_names = PackedStringArray(["Avenir Next Condensed", "DIN Condensed", "Helvetica Neue", "Arial"])
		sfc.font_weight = 700
		_font_condensed = sfc
	else:
		_font = ThemeDB.fallback_font
		var fb := FontVariation.new()
		fb.base_font = _font
		fb.variation_embolden = 0.65
		_font_bold = fb
		_font_condensed = fb

	_pill = StyleBoxFlat.new()
	_pill.bg_color = Color(0.02, 0.028, 0.040, 0.92)
	_pill.border_color = Color(COL_GOLD, 0.78)
	_pill.set_border_width_all(1)
	_pill.set_corner_radius_all(20)

	_mode_pill_style = StyleBoxFlat.new()
	_mode_pill_style.bg_color = Color(0.075, 0.092, 0.124, 0.94)
	_mode_pill_style.border_color = Color(1.0, 1.0, 1.0, 0.22)
	_mode_pill_style.set_border_width_all(1)
	_mode_pill_style.set_corner_radius_all(12)

	_canvas = Control.new()
	_canvas.name = "WheelCanvas"
	_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_canvas.visible = false
	_canvas.draw.connect(func() -> void: _draw_wheel(_canvas))
	_canvas.resized.connect(_on_canvas_resized)
	add_child(_canvas)
	var vp := get_viewport()
	_hdr_2d = vp != null and vp.use_hdr_2d
	_on_canvas_resized()
	if not Input.joy_connection_changed.is_connected(_on_joy_connection_changed):
		Input.joy_connection_changed.connect(_on_joy_connection_changed)
	set_process(false)


func _on_canvas_resized() -> void:
	if _canvas == null:
		return
	_canvas.pivot_offset = _canvas.size * 0.5
	_rebuild_sector_cache(_canvas.size)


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
	if _canvas and _canvas.visible:
		_canvas.queue_redraw()


func is_driving_mode() -> bool:
	return _driving


## Switches between WheelMode.TOOLS (8-tool Quick Tool Wheel) and WheelMode.ACTIONS (Ops & Gear).
func set_wheel_mode(mode: int) -> void:
	var next: WheelMode = WheelMode.TOOLS if mode == WheelMode.TOOLS else WheelMode.ACTIONS
	_mode_user_set = true
	if _wheel_mode == next:
		return
	_wheel_mode = next
	_sync_live_tool_badges()
	if _canvas and _canvas.visible:
		_canvas.queue_redraw()


func get_wheel_mode() -> int:
	return int(_effective_wheel_mode())


func toggle_wheel_mode() -> void:
	if _driving or not _has_full_tool_rig():
		return
	set_wheel_mode(WheelMode.ACTIONS if _effective_wheel_mode() == WheelMode.TOOLS else WheelMode.TOOLS)
	_fire_haptic_tick(0.22, 0.022)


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
	if not _open or not event.pressed or event.echo:
		return false
	if event.keycode == KEY_ESCAPE:
		close_wheel(false)
		return true
	if event.keycode == KEY_SPACE or event.keycode == KEY_Q or event.keycode == KEY_R:
		toggle_wheel_mode()
		return true
	# Quick keyboard 1-8 snap-selection while wheel is open
	if event.keycode >= KEY_1 and event.keycode <= KEY_8:
		_set_hovered(event.keycode - KEY_1)
		close_wheel(true)
		return true
	return false


func _handle_pad_button(event: InputEventJoypadButton) -> bool:
	var button := event.button_index
	if _open and button == JOY_BUTTON_B and event.pressed:
		close_wheel(false)
		return true
	if _open and button == JOY_BUTTON_RIGHT_SHOULDER and event.pressed:
		toggle_wheel_mode()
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
# GAMEPAD AXES & SMOOTH DEADZONE / RESPONSE CURVE
# =============================================================================

static func apply_radial_deadzone(v: Vector2, deadzone: float = STICK_DEADZONE) -> Vector2:
	var mag := v.length()
	if mag <= deadzone:
		return Vector2.ZERO
	var span := maxf(0.001, STICK_OUTER_DEADZONE - deadzone)
	return (v / mag) * minf(1.0, (mag - deadzone) / span)


static func apply_stick_curve(v: Vector2, deadzone: float = STICK_DEADZONE, outer_deadzone: float = STICK_OUTER_DEADZONE, expo: float = 0.22) -> Vector2:
	var mag := v.length()
	if mag <= deadzone:
		return Vector2.ZERO
	var t := clampf((mag - deadzone) / maxf(0.001, outer_deadzone - deadzone), 0.0, 1.0)
	var shaped := lerpf(t, t * t, clampf(expo, 0.0, 1.0))
	return (v / mag) * shaped


## Sticks of the pad used last. Godot axis signs: x+ is right, y+ is down / backwards. steer+ is right.
## look_vec is zero while either wheel is open, because the right stick is choosing a slice.
func get_gamepad_axes() -> Dictionary:
	var d := _pad_device
	var move := apply_radial_deadzone(Vector2(Input.get_joy_axis(d, JOY_AXIS_LEFT_X), Input.get_joy_axis(d, JOY_AXIS_LEFT_Y)))
	var look := Vector2.ZERO
	var wheel_up := _open or external_wheel_open
	if not wheel_up:
		look = apply_stick_curve(Vector2(Input.get_joy_axis(d, JOY_AXIS_RIGHT_X), Input.get_joy_axis(d, JOY_AXIS_RIGHT_Y)), STICK_DEADZONE, STICK_OUTER_DEADZONE, 0.28)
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
# WHEEL STATE & QUICK TOOL EQUIPPING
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


func open_tool_wheel(touch_index: int = -1) -> void:
	set_wheel_mode(WheelMode.TOOLS)
	open_wheel(touch_index)


func _open_from(source: WheelSource, touch_index: int = -1) -> void:
	if _open or external_wheel_open or not _shortcuts_enabled:
		return
	setup()
	_open = true
	_source = source
	_hovered = -1
	_mouse_aim = Vector2.ZERO
	_stick_filtered = Vector2.ZERO
	_stick_prev_mag = 0.0
	_stick_snap_lock_until_ms = 0
	_stick_last_dir = Vector2.ZERO
	_touch_index = touch_index
	_touch_absolute = false
	_touch_origin = Vector2.INF
	_sync_live_tool_badges()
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
		if action.begins_with("tool_"):
			_equip_radial_tool(action)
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


func _effective_wheel_mode() -> WheelMode:
	if _driving:
		return WheelMode.ACTIONS
	if not _mode_user_set and not _has_full_tool_rig():
		return WheelMode.ACTIONS
	return _wheel_mode


func _slices() -> Array:
	if _driving:
		return DRIVING_SLICES
	return TOOL_SLICES if _effective_wheel_mode() == WheelMode.TOOLS else ON_FOOT_SLICES


func _set_hovered(idx: int) -> void:
	if idx == _hovered:
		return
	_hovered = idx
	if idx >= 0 and input_mode == InputMode.GAMEPAD and _open:
		_fire_haptic_tick(0.15, 0.018)
	if _canvas:
		_canvas.queue_redraw()


func _fire_haptic_tick(weak_mag: float, dur_s: float) -> void:
	if _pad_device < 0 or not is_inside_tree():
		return
	if Input.get_connected_joypads().has(_pad_device):
		Input.start_joy_vibration(_pad_device, weak_mag, 0.0, dur_s)


func _process(delta: float) -> void:
	var raw := Vector2(Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_X), Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_Y))
	var clean := apply_radial_deadzone(raw, STICK_DEADZONE)
	# Light exponential smoothing (tau ~ 18 ms) kills stick jitter while staying instant for flicks
	var alpha := clampf(1.0 - exp(-delta * 56.0), 0.25, 1.0)
	_stick_filtered = _stick_filtered.lerp(clean, alpha)
	var mag := _stick_filtered.length()
	var now_ms := Time.get_ticks_msec()

	# Anti-snapback protection: if the stick was deflected outward and suddenly drops inward, ignore
	# opposite-hemisphere rebound spikes for SNAPBACK_GUARD_MS so releasing RS never flips the tool!
	if _stick_prev_mag > 0.55 and mag < _stick_prev_mag - SNAPBACK_DROP_RATE:
		_stick_snap_lock_until_ms = now_ms + SNAPBACK_GUARD_MS
	if mag >= SELECT_THRESHOLD:
		var dir := _stick_filtered / mag
		var blocked_snapback := now_ms < _stick_snap_lock_until_ms and _stick_last_dir != Vector2.ZERO and dir.dot(_stick_last_dir) < -0.25
		if not blocked_snapback:
			_stick_last_dir = dir
			set_stick_vector(_stick_filtered)
	_stick_prev_mag = mag


func _animate(opening: bool) -> void:
	if _tween:
		_tween.kill()
		_tween = null
	if not is_inside_tree():
		_canvas.visible = opening
		return
	_canvas.pivot_offset = _canvas.size * 0.5
	if _geom_size != _canvas.size:
		_rebuild_sector_cache(_canvas.size)
	if opening:
		if not _canvas.visible:
			_canvas.scale = Vector2.ONE * 0.88
			_canvas.modulate.a = 0.0
		_canvas.visible = true
		_canvas.queue_redraw()
	_tween = create_tween().set_parallel().set_ignore_time_scale().set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)
	_tween.tween_property(_canvas, "scale", Vector2.ONE * (1.0 if opening else 0.92), ANIM_SEC)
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
		if mb.pressed and (mb.button_index == MOUSE_BUTTON_WHEEL_UP or mb.button_index == MOUSE_BUTTON_WHEEL_DOWN):
			toggle_wheel_mode()
			return true
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			if Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
				if not _driving and _has_full_tool_rig() and _mode_pill_rect.has_point(mb.position):
					toggle_wheel_mode()
					return true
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
			if not _driving and _has_full_tool_rig() and _mode_pill_rect.has_point(touch.position):
				toggle_wheel_mode()
				return true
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
# SIBLING DISCOVERY & DIRECT QUICK-TOOL EQUIPPING
# =============================================================================

func _resolve_siblings() -> void:
	if _siblings_resolved or not is_inside_tree():
		return
	var p := get_parent()
	if p == null:
		return
	_siblings_resolved = true
	var pl: Variant = p.get("player")
	if is_instance_valid(pl) and pl is Node:
		_player_ref = pl as Node
	var rc: Variant = p.get("rig_compartments")
	if is_instance_valid(rc) and rc is Node:
		_comp_ref = rc as Node
	var hs: Variant = p.get("hose_system")
	if is_instance_valid(hs) and hs is Node:
		_hose_ref = hs as Node
	var tt: Variant = p.get("tactical_tools")
	if is_instance_valid(tt) and tt is Node:
		_tic_ref = tt as Node


func _has_full_tool_rig() -> bool:
	_resolve_siblings()
	return is_instance_valid(_player_ref) and _player_ref.has_method("equip_tool")


func _sync_live_tool_badges() -> void:
	_tool_badges.clear()
	_resolve_siblings()
	if is_instance_valid(_player_ref):
		var eq := str(_player_ref.get("equipped_tool_id"))
		match eq:
			"halligan": _tool_badges["tool_halligan"] = "IN HAND"
			"flathead_axe", "fire_axe": _tool_badges["tool_flathead_axe"] = "IN HAND"
			"ny_hook", "pike_pole": _tool_badges["tool_ny_hook"] = "IN HAND"
			"vent_saw": _tool_badges["vent_saw"] = "IN HAND"
			"holmatro": _tool_badges["holmatro"] = "IN HAND"
			"hoseline": _tool_badges["tool_hoseline"] = "IN HAND"
	if is_instance_valid(_tic_ref):
		if _tic_ref.get("tic_active") == true or (_tic_ref.has_method("is_tic_active") and bool(_tic_ref.call("is_tic_active"))):
			_tool_badges["tic_toggle"] = "ACTIVE"
		if _tic_ref.get("gas_meter_active") == true or (_tic_ref.has_method("is_gas_meter_active") and bool(_tic_ref.call("is_gas_meter_active"))):
			_tool_badges["gas_meter"] = "ACTIVE"


func _badge_for(action_id: String) -> String:
	var live := str(_tool_badges.get(action_id, ""))
	if live != "":
		return live
	return str(_badges.get(action_id, ""))


func _equip_radial_tool(action_id: String) -> void:
	_resolve_siblings()
	if not is_instance_valid(_player_ref) or not _player_ref.has_method("equip_tool"):
		return
	if _player_ref.get("is_active") == false:
		return
	if _player_ref.get("is_carrying_victim") == true:
		_toast("Set victim down before equipping tools")
		return
	var cur_id := str(_player_ref.get("equipped_tool_id"))
	var target_id := ""
	var display_name := ""
	match action_id:
		"tool_halligan":
			target_id = "halligan"
			display_name = "HALLIGAN BAR"
		"tool_flathead_axe":
			target_id = "flathead_axe"
			display_name = "FLATHEAD AXE"
		"tool_ny_hook":
			target_id = "ny_hook"
			display_name = "6-FT NEW YORK HOOK"
		"tool_hoseline":
			target_id = "hoseline"
			display_name = "1-3/4\" HOSE NOZZLE"
		_:
			return

	# Selecting the already-equipped tool stows it cleanly
	if cur_id == target_id:
		if _player_ref.has_method("unequip_tool"):
			var old_n: Node3D = _player_ref.call("unequip_tool") as Node3D
			if is_instance_valid(old_n):
				old_n.queue_free()
			var consumed := false
			if is_instance_valid(_hose_ref) and _hose_ref.has_method("handle_tool_dropped"):
				var hr: Dictionary = _hose_ref.call("handle_tool_dropped", cur_id, _player_ref.get("global_position"))
				consumed = bool(hr.get("consumed", false))
			if not consumed and is_instance_valid(_comp_ref) and _comp_ref.has_method("restock"):
				_comp_ref.call("restock", cur_id)
			_toast("Stowed %s" % display_name)
		return

	# Stow previous tool cleanly before equipping the new one
	if cur_id != "" and _player_ref.has_method("unequip_tool"):
		var prev_n: Node3D = _player_ref.call("unequip_tool") as Node3D
		if is_instance_valid(prev_n):
			prev_n.queue_free()
		var prev_consumed := false
		if is_instance_valid(_hose_ref) and _hose_ref.has_method("handle_tool_dropped"):
			var phr: Dictionary = _hose_ref.call("handle_tool_dropped", cur_id, _player_ref.get("global_position"))
			prev_consumed = bool(phr.get("consumed", false))
		if not prev_consumed and is_instance_valid(_comp_ref) and _comp_ref.has_method("restock"):
			_comp_ref.call("restock", cur_id)

	var vis: Node3D = null
	if target_id == "hoseline":
		if _near_rig and is_instance_valid(_hose_ref) and _hose_ref.has_method("interact"):
			var ppos: Vector3 = _player_ref.get("global_position")
			var pfwd: Vector3 = -(_player_ref as Node3D).global_transform.basis.z
			var hres: Dictionary = _hose_ref.call("interact", ppos, "", pfwd)
			if bool(hres.get("consumed", false)) and str(hres.get("equip_tool_id", "")) == "hoseline":
				_player_ref.call("equip_tool", "hoseline", str(hres.get("equip_tool_name", display_name)), hres.get("equip_node") as Node3D)
				if str(hres.get("msg", "")) != "":
					_toast(str(hres["msg"]))
				return
		if is_instance_valid(_comp_ref) and _comp_ref.has_method("make_hand_nozzle"):
			vis = _comp_ref.call("make_hand_nozzle", "preconnect_1") as Node3D
	elif is_instance_valid(_comp_ref) and _comp_ref.has_method("take_from_rack"):
		_comp_ref.call("take_from_rack", target_id)

	_player_ref.call("equip_tool", target_id, display_name, vis)
	_toast("Equipped %s" % display_name)


func _toast(msg: String) -> void:
	var p := get_parent()
	if is_instance_valid(p) and p.has_method("_show_toast"):
		p.call("_show_toast", msg, 2.2)


# =============================================================================
# PRE-CACHED SECTOR GEOMETRY & VECTOR DRAWING (ZERO FRAME HITCH)
# =============================================================================

func _outer_radius() -> float:
	return minf(_canvas.size.x, _canvas.size.y) * 0.42


func _inner_radius() -> float:
	return _outer_radius() * 0.44


func _rebuild_sector_cache(sz: Vector2) -> void:
	_geom_size = sz
	_geom_center = sz * 0.5
	_geom_r1 = minf(sz.x, sz.y) * 0.42
	_geom_r0 = _geom_r1 * 0.44
	_geom_k = _geom_r1 / 400.0
	_geom_idle_pts.clear()
	_geom_idle_edges.clear()
	_geom_hot_pts.clear()
	_geom_hot_edges.clear()
	_geom_hot_cols.clear()
	if _geom_k < 0.05:
		return
	var inner := _geom_r0 + 8.0 * _geom_k
	var hot_outer := _geom_r1 * 1.055
	var gap := 3.0 * _geom_k
	for i in range(SLICE_COUNT):
		var mid := i * SLICE_ARC - PI * 0.5
		var idle_pts := _sector(_geom_center, inner, _geom_r1, mid, gap)
		var idle_edge := idle_pts.duplicate()
		idle_edge.append(idle_pts[0])
		_geom_idle_pts.append(idle_pts)
		_geom_idle_edges.append(idle_edge)

		var hot_pts := _sector(_geom_center, inner, hot_outer, mid, gap)
		var hot_edge := hot_pts.duplicate()
		hot_edge.append(hot_pts[0])
		var cols := PackedColorArray()
		cols.resize(hot_pts.size())
		for p in range(hot_pts.size()):
			cols[p] = COL_CRIMSON if p * 2 < hot_pts.size() else COL_CRIMSON_DARK
		_geom_hot_pts.append(hot_pts)
		_geom_hot_edges.append(hot_edge)
		_geom_hot_cols.append(cols)


func _draw_wheel(c: Control) -> void:
	if c.size != _geom_size or _geom_idle_pts.size() < SLICE_COUNT:
		_rebuild_sector_cache(c.size)
	if _geom_k < 0.05 or _geom_idle_pts.size() < SLICE_COUNT:
		return
	var center := _geom_center
	var r0 := _geom_r0
	var r1 := _geom_r1
	var k := _geom_k
	c.draw_rect(Rect2(-c.size * 0.2, c.size * 1.4), Color(0.0, 0.0, 0.0, 0.36))
	var slices := _slices()
	for i in range(SLICE_COUNT):
		if i != _hovered:
			_draw_slice(c, center, r0, r1, k, i, slices[i], false)
	if _hovered >= 0:
		_draw_slice(c, center, r0, r1, k, _hovered, slices[_hovered], true)
	_draw_hub(c, center, r0, k, slices)


func _sector(center: Vector2, r0: float, r1: float, mid: float, gap: float) -> PackedVector2Array:
	var pts := PackedVector2Array()
	pts.resize((SECTOR_STEPS + 1) * 2)
	var h1 := SLICE_ARC * 0.5 - gap / r1                          # Gap in pixels, so the slice edges stay parallel
	var h0 := SLICE_ARC * 0.5 - gap / r0
	var inv_steps := 1.0 / float(SECTOR_STEPS)
	for s in range(SECTOR_STEPS + 1):
		var u := float(s) * inv_steps
		pts[s] = center + Vector2.from_angle(mid - h1 + 2.0 * h1 * u) * r1
		pts[SECTOR_STEPS + 1 + s] = center + Vector2.from_angle(mid + h0 - 2.0 * h0 * u) * r0
	return pts


func _draw_slice(c: Control, center: Vector2, r0: float, r1: float, k: float, idx: int, slice: Array, hot: bool) -> void:
	var action_id := str(slice[0])
	var accent: Color = SLICE_ACCENTS.get(action_id, COL_GOLD)
	var mid := idx * SLICE_ARC - PI * 0.5
	var outer := r1 * (1.055 if hot else 1.0)
	var inner := r0 + 8.0 * k
	var glass_col := COL_GLASS_HDR if _hdr_2d else COL_GLASS

	if hot:
		c.draw_polygon(_geom_hot_pts[idx], _geom_hot_cols[idx])
		c.draw_polyline(_geom_hot_edges[idx], Color(accent.r, accent.g, accent.b, 0.94), 2.1 * k, true)
	else:
		c.draw_colored_polygon(_geom_idle_pts[idx], glass_col)
		c.draw_polyline(_geom_idle_edges[idx], COL_GLASS_EDGE, 1.25 * k, true)

	var half := SLICE_ARC * 0.5 - 0.016
	if hot:
		for g in range(3):
			c.draw_arc(center, outer + (4.5 + g * 4.2) * k, mid - half, mid + half, 24, Color(accent.r, accent.g, accent.b, 0.30 - g * 0.085), 4.6 * k, true)
		c.draw_arc(center, outer + 2.8 * k, mid - half, mid + half, 24, accent, 3.8 * k, true)
	else:
		c.draw_arc(center, outer - 3.5 * k, mid - half, mid + half, 24, Color(accent.r, accent.g, accent.b, 0.72), 3.2 * k, true)

	var at := center + Vector2.from_angle(mid) * (inner + outer) * 0.5
	var badge := _badge_for(action_id)
	var lift := 11.0 if badge != "" else 0.0
	var icon_col := accent if hot else Color(lerpf(COL_TEXT.r, accent.r, 0.24), lerpf(COL_TEXT.g, accent.g, 0.24), lerpf(COL_TEXT.b, accent.b, 0.24), 0.96)
	_draw_icon(c, action_id, at - Vector2(0.0, (18.0 + lift) * k), 24.5 * k, icon_col)
	_draw_text(c, str(slice[1]), at + Vector2(0.0, (28.0 - lift) * k), 18.5 * k, 180.0 * k, COL_TEXT, true)
	if badge != "":
		_draw_badge(c, badge, at + Vector2(0.0, 44.0 * k), 13.5 * k, 134.0 * k, accent)


func _draw_hub(c: Control, center: Vector2, r0: float, k: float, slices: Array) -> void:
	var hub_accent := COL_GOLD
	if _hovered >= 0:
		hub_accent = SLICE_ACCENTS.get(str(slices[_hovered][0]), COL_GOLD)

	c.draw_circle(center, r0 - 2.0 * k, Color(0.028, 0.034, 0.048, 0.93))
	c.draw_arc(center, r0 - 2.0 * k, 0.0, TAU, 84, COL_CRIMSON, 3.8 * k, true)
	c.draw_arc(center, r0 - 9.0 * k, 0.0, TAU, 84, Color(hub_accent.r, hub_accent.g, hub_accent.b, 0.45), 1.3 * k, true)

	if _hovered >= 0:
		var ang := _hovered * SLICE_ARC - PI * 0.5
		var dir := Vector2.from_angle(ang)
		var side := dir.orthogonal() * 8.5 * k
		var base := center + dir * (r0 - 20.0 * k)
		c.draw_colored_polygon(PackedVector2Array([base + side, base + dir * 13.0 * k, base - side]), hub_accent)
		c.draw_arc(center, r0 - 2.0 * k, ang - SLICE_ARC * 0.42, ang + SLICE_ARC * 0.42, 20, hub_accent, 4.4 * k, true)

	var width := r0 * 1.62
	var header_txt := "ENGINE 9 (A171)" if _driving else ("QUICK TOOL WHEEL" if _effective_wheel_mode() == WheelMode.TOOLS else "STATION 9 OPS")
	_draw_text(c, header_txt, center - Vector2(0.0, 88.0 * k), 15.0 * k, width * 0.80, COL_GOLD, true, _font_condensed)

	if _hovered < 0:
		_draw_text(c, "Select Tool" if (not _driving and _effective_wheel_mode() == WheelMode.TOOLS) else "Choose Action", center - Vector2(0.0, 6.0 * k), 27.5 * k, width, COL_TEXT, true)
		_draw_text(c, _aim_hint(), center + Vector2(0.0, 26.0 * k), 15.5 * k, width, COL_DIM, false)
	else:
		var slice: Array = slices[_hovered]
		var badge := _badge_for(str(slice[0]))
		_draw_text(c, str(slice[1]), center - Vector2(0.0, 20.0 * k), 30.0 * k, width, COL_TEXT, true)
		_draw_text(c, str(slice[2]), center + Vector2(0.0, 12.0 * k), 17.0 * k, width, COL_DIM, false)
		if badge != "":
			_draw_badge(c, badge, center + Vector2(0.0, 42.0 * k), 16.5 * k, width * 0.85, hub_accent)

	# Interactive mode-switch pill on foot (when full Station 9 tool rig is available)
	if not _driving and _has_full_tool_rig():
		var toggle_lbl := _mode_switch_hint()
		var pill_h := 24.0 * k
		var pill_w := minf(width * 0.84, maxf(130.0 * k, _font_condensed.get_string_size(toggle_lbl, HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(6, roundi(13.0 * k))).x + 22.0 * k))
		var pill_at := center + Vector2(0.0, 74.0 * k)
		_mode_pill_rect = Rect2(pill_at - Vector2(pill_w, pill_h) * 0.5, Vector2(pill_w, pill_h))
		c.draw_style_box(_mode_pill_style, _mode_pill_rect)
		_draw_text(c, toggle_lbl, pill_at, 13.0 * k, pill_w - 10.0 * k, COL_GOLD, true, _font_condensed)
		_draw_text(c, _confirm_hint(), center + Vector2(0.0, 106.0 * k), 13.0 * k, width * 0.72, COL_DIM, false)
	else:
		_mode_pill_rect = Rect2()
		_draw_text(c, _confirm_hint(), center + Vector2(0.0, 96.0 * k), 14.0 * k, width * 0.72, COL_DIM, false)


func _aim_hint() -> String:
	match input_mode:
		InputMode.GAMEPAD: return "Aim with right stick"
		InputMode.TOUCH: return "Slide toward a slice"
	return "Move mouse or press 1–8"


func _mode_switch_hint() -> String:
	var other := "OPS & GEAR" if _effective_wheel_mode() == WheelMode.TOOLS else "QUICK TOOLS"
	match input_mode:
		InputMode.GAMEPAD: return "[%s] %s" % [_pad_label("RB"), other]
		InputMode.TOUCH: return "TAP: %s" % other
	return "[SPACE / SCROLL] %s" % other


func _confirm_hint() -> String:
	match input_mode:
		InputMode.GAMEPAD: return "Release %s · %s Cancel" % [_pad_label("LB"), _pad_label("B")]
		InputMode.TOUCH: return "Release to select"
	return "Release Tab or click"


## Centred on `at` (x = middle, y = text middle). Shrinks to fit max_w.
func _draw_text(c: Control, text: String, at: Vector2, px: float, max_w: float, col: Color, bold: bool, font_override: Font = null) -> void:
	var font: Font = font_override if font_override != null else (_font_bold if bold else _font)
	var size := maxi(6, roundi(px))
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	if w > max_w:
		size = maxi(6, floori(size * max_w / w))
		w = font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var pos := Vector2(at.x - w * 0.5, at.y + (font.get_ascent(size) - font.get_descent(size)) * 0.5)
	c.draw_string_outline(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, maxi(2, size / 5), Color(0.0, 0.0, 0.0, 0.72))
	c.draw_string(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)


func _draw_badge(c: Control, text: String, at: Vector2, px: float, max_w: float, accent: Color = COL_GOLD) -> void:
	var w := minf(max_w, _font_bold.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(6, roundi(px))).x)
	var box := Vector2(w + px * 1.35, px * 1.58)
	_pill.border_color = Color(accent.r, accent.g, accent.b, 0.80)
	c.draw_style_box(_pill, Rect2(at - box * 0.5, box))
	_draw_text(c, text, at, px, max_w, accent, true)


# --- Icons: coordinates are in a -1..1 box around `o`, scaled by `s` -----------------------------

func _line(c: Control, o: Vector2, s: float, col: Color, xy: Array, w := 0.11) -> void:
	c.draw_polyline(_points(o, s, xy), col, w * s, true)


func _fill(c: Control, o: Vector2, s: float, col: Color, xy: Array) -> void:
	c.draw_colored_polygon(_points(o, s, xy), col)


func _arc(c: Control, o: Vector2, s: float, col: Color, x: float, y: float, r: float, from_deg: float, to_deg: float, w := 0.11) -> void:
	c.draw_arc(o + Vector2(x, y) * s, r * s, deg_to_rad(from_deg), deg_to_rad(to_deg), 20, col, w * s, true)


func _points(o: Vector2, s: float, xy: Array) -> PackedVector2Array:
	var pts := PackedVector2Array()
	var n := xy.size() >> 1
	pts.resize(n)
	for i in range(n):
		pts[i] = o + Vector2(float(xy[i * 2]), float(xy[i * 2 + 1])) * s
	return pts


func _draw_icon(c: Control, id: String, o: Vector2, s: float, col: Color) -> void:
	var soft := Color(col, 0.34)
	match id:
		"tool_halligan":                                          # Halligan bar: shaft + adze + spike pick + forked claw
			_line(c, o, s, col, [-0.52, 0.62, 0.44, -0.44], 0.16)
			# Adze blade & tapered spike at top-right head
			_fill(c, o, s, soft, [0.18, -0.68, 0.78, -0.78, 0.86, -0.52, 0.42, -0.34])
			_line(c, o, s, col, [0.12, -0.68, 0.84, -0.76, 0.44, -0.42, 0.86, -0.06], 0.12)
			# Curved forked claw at bottom-left
			_line(c, o, s, col, [-0.88, 0.56, -0.52, 0.62, -0.44, 0.92], 0.13)
			_line(c, o, s, col, [-0.76, 0.76, -0.52, 0.62], 0.11)
		"tool_flathead_axe":                                      # Flathead fire axe: broad flat poll + curved bit + handle
			_line(c, o, s, col, [-0.72, 0.82, 0.34, -0.42], 0.16)
			var head := [0.05, -0.72, 0.52, -0.84, 0.82, -0.48, 0.62, -0.05, 0.22, -0.24]
			_fill(c, o, s, soft, head)
			_line(c, o, s, col, head + [0.05, -0.72], 0.12)
			_line(c, o, s, COL_GOLD, [0.76, -0.46, 0.60, -0.08], 0.11)
		"tool_ny_hook":                                           # 6-ft New York Roof Hook / Pike Pole
			_line(c, o, s, col, [-0.72, 0.84, 0.52, -0.56], 0.14)
			# Vertical spear point + double-prong pulling hook
			_line(c, o, s, col, [0.52, -0.56, 0.78, -0.86], 0.13)
			_line(c, o, s, col, [0.40, -0.42, 0.90, -0.28, 0.78, 0.04], 0.13)
			_line(c, o, s, col, [0.36, -0.40, 0.04, -0.76], 0.12)
			# Pry end chisel at base
			_line(c, o, s, COL_GOLD, [-0.88, 0.74, -0.58, 0.94], 0.13)
		"vent_saw":                                               # Stihl MS 462 R Rescue Chainsaw / K12
			var body := [-0.88, -0.24, -0.14, -0.24, -0.04, 0.44, -0.88, 0.44]
			_fill(c, o, s, soft, body)
			_line(c, o, s, col, body + [-0.88, -0.24], 0.12)
			# Wrap top handle
			_line(c, o, s, col, [-0.74, -0.24, -0.62, -0.64, -0.18, -0.64, -0.16, -0.24], 0.11)
			# Guide bar + chain teeth
			_fill(c, o, s, soft, [-0.06, -0.06, 0.86, -0.12, 0.94, 0.08, 0.86, 0.28, -0.06, 0.24])
			_line(c, o, s, col, [-0.06, -0.06, 0.86, -0.12, 0.94, 0.08, 0.86, 0.28, -0.06, 0.24], 0.11)
			_line(c, o, s, COL_GOLD, [0.14, -0.16, 0.22, -0.06, 0.44, -0.18, 0.52, -0.08, 0.72, -0.18], 0.09)
		"gas_meter":                                              # MSA ALTAIR 4XR 4-Gas Detector
			var case_pts := [-0.52, -0.74, 0.52, -0.74, 0.62, -0.58, 0.62, 0.72, 0.48, 0.88, -0.48, 0.88, -0.62, 0.72, -0.62, -0.58]
			_fill(c, o, s, soft, case_pts)
			_line(c, o, s, col, case_pts + [-0.52, -0.74], 0.12)
			# Sensor grille & LCD readout
			_fill(c, o, s, Color(0.05, 0.12, 0.08, 0.85), [-0.40, -0.18, 0.40, -0.18, 0.40, 0.34, -0.40, 0.34])
			_line(c, o, s, col, [-0.40, -0.18, 0.40, -0.18, 0.40, 0.34, -0.40, 0.34, -0.40, -0.18], 0.09)
			_line(c, o, s, COL_GOLD, [-0.30, -0.48, 0.30, -0.48], 0.10)
			_line(c, o, s, col, [-0.26, 0.12, -0.08, 0.12, 0.02, -0.06, 0.14, 0.22, 0.28, 0.06], 0.09)
			c.draw_circle(o + Vector2(0.0, 0.60) * s, 0.13 * s, col)
		"holmatro":                                               # Holmatro Pentheon Hydraulic Spreader (Jaws of Life)
			var cyl := [-0.88, -0.26, -0.10, -0.26, -0.10, 0.26, -0.88, 0.26]
			_fill(c, o, s, soft, cyl)
			_line(c, o, s, col, cyl + [-0.88, -0.26], 0.12)
			# Rear D-handle
			_line(c, o, s, col, [-0.74, -0.26, -0.74, -0.58, -0.34, -0.58, -0.34, -0.26], 0.11)
			# Twin hydraulic spreader jaws opened wide
			var jaw_top := [-0.10, -0.20, 0.56, -0.76, 0.94, -0.52, 0.30, -0.06]
			var jaw_bot := [-0.10, 0.20, 0.56, 0.76, 0.94, 0.52, 0.30, 0.06]
			_fill(c, o, s, soft, jaw_top)
			_line(c, o, s, col, jaw_top + [-0.10, -0.20], 0.11)
			_fill(c, o, s, soft, jaw_bot)
			_line(c, o, s, col, jaw_bot + [-0.10, 0.20], 0.11)
			c.draw_circle(o + Vector2(0.02, 0.0) * s, 0.13 * s, COL_GOLD)
		"tool_hoseline":                                          # 1¾" Combination Fog Hose Nozzle + spray fan
			var barrel := [-0.88, -0.20, 0.24, -0.24, 0.36, -0.34, 0.36, 0.22, 0.24, 0.14, -0.88, 0.10]
			_fill(c, o, s, soft, barrel)
			_line(c, o, s, col, barrel + [-0.88, -0.20], 0.11)
			# Pistol grip + bail handle
			_line(c, o, s, col, [-0.46, 0.12, -0.60, 0.74, -0.32, 0.74, -0.20, 0.12], 0.12)
			_line(c, o, s, COL_GOLD, [-0.14, -0.22, 0.06, -0.56, 0.28, -0.56], 0.11)
			# High-velocity fog / straight stream rays
			_line(c, o, s, col, [0.48, -0.06, 0.96, -0.44], 0.10)
			_line(c, o, s, col, [0.48, -0.06, 0.98, -0.06], 0.12)
			_line(c, o, s, col, [0.48, -0.06, 0.96, 0.32], 0.10)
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
