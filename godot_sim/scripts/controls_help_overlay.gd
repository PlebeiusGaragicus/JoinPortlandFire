class_name ControlsHelpOverlay
extends CanvasLayer
## Studio-grade [?] V17 Battalion-Chief Field Controls & Gamepad Reference overlay for Portland Fire Station 9 (FMA 09).
##
## Architectural dark-glass presentation (Cyberpunk 2077 / Battlefield / Far Cry restraint):
##   - Full-viewport subtle dark backdrop dimmer (rgba(6, 9, 14, 0.56)) — click outside to close.
##   - Centered 960 x 640 px matte-charcoal card (HDR-2D safe alpha 0.93), 1 px rgba(255,255,255,0.14)
##     border, and a thin 2 px PF&R crimson top accent bar.
##   - Clean 2-tab pill switcher: KEYBOARD & MOUSE | GAMEPAD / CONTROLLER (Xbox & DualSense).
##   - 2x2 categorized grid with sculpted miniature keycaps (subtle bottom bevel), live V17 bindings
##     audited against main.gd / engine9_controller.gd / pump_panel_controller.gd / player_controller.gd,
##     plus a compact tactical sub-mode footer strip (A171 Pump Panel & Roof Sounding/Vent Ops).
##   - Runs with PROCESS_MODE_ALWAYS so it stays responsive if main.gd pauses the SceneTree while open.
##   - Opens/closes with [?] or [/] (plus [Esc] / click-outside / Gamepad [B]/[○]); intentionally does
##     NOT hijack [H] (Cycle Q2B/Wail/Yelp/Phaser Siren) or [Shift+H] (Holmatro Jaws of Life).
##
## Public API:
##   signal overlay_toggled(open: bool)
##   toggle() / open_overlay() / close_overlay() / is_open() -> bool
##   set_tab(tab_index: int) / get_active_tab() -> int
##   set_external_modal_open(blocked: bool) / set_hotkey_enabled(enabled: bool)

signal overlay_toggled(open: bool)

const TAB_KEYBOARD: int = 0
const TAB_GAMEPAD: int = 1

const CARD_WIDTH: float = 960.0
const CARD_HEIGHT: float = 640.0
const VIEWPORT_MARGIN: float = 20.0
const KEY_COL_WIDTH_KB: float = 104.0
const KEY_COL_WIDTH_PAD: float = 118.0
const OPEN_ANIM_SEC: float = 0.12
const CLOSE_ANIM_SEC: float = 0.085

# HDR-2D safe palette (all RGB channels <= 0.98 so Metal Forward+ bloom never washes out text)
const COL_BACKDROP := Color(6.0 / 255.0, 9.0 / 255.0, 14.0 / 255.0, 0.56)
const COL_CARD_BG := Color(0.052, 0.062, 0.078, 0.93)
const COL_CARD_BORDER := Color(1.0, 1.0, 1.0, 0.14)
const COL_PFR_CRIMSON := Color(0.84, 0.11, 0.14, 0.96)
const COL_QUAD_BG := Color(0.034, 0.041, 0.054, 0.90)
const COL_QUAD_BORDER := Color(1.0, 1.0, 1.0, 0.08)
const COL_FOOTER_BG := Color(0.030, 0.038, 0.052, 0.92)
const COL_FOOTER_BORDER := Color(1.0, 1.0, 1.0, 0.09)
const COL_DIVIDER := Color(1.0, 1.0, 1.0, 0.085)
const COL_SECTION_TICK := Color(0.70, 0.76, 0.85, 0.76)
const COL_ACCENT_AMBER := Color(0.95, 0.74, 0.24, 0.95)
const COL_ACCENT_CYAN := Color(0.32, 0.84, 0.96, 0.95)

const COL_TEXT_TITLE := Color(0.95, 0.96, 0.98, 0.98)
const COL_TEXT_SECTION := Color(0.88, 0.92, 0.96, 0.97)
const COL_TEXT_DESC := Color(0.84, 0.88, 0.93, 0.96)
const COL_TEXT_EMPHASIS := Color(0.97, 0.97, 0.98, 1.0)
const COL_TEXT_MUTED := Color(0.58, 0.64, 0.73, 0.92)
const COL_TEXT_SUBTLE := Color(0.68, 0.74, 0.82, 0.92)

const COL_KEYCAP_BG := Color(0.118, 0.136, 0.168, 0.97)
const COL_KEYCAP_BORDER := Color(0.32, 0.37, 0.46, 0.92)
const COL_KEYCAP_TEXT := Color(0.95, 0.97, 0.98, 0.98)

const COL_KEYCAP_ALT_BG := Color(0.076, 0.090, 0.116, 0.95)
const COL_KEYCAP_ALT_BORDER := Color(0.24, 0.29, 0.36, 0.78)
const COL_KEYCAP_ALT_TEXT := Color(0.75, 0.81, 0.89, 0.95)

const COL_KEYCAP_EMG_BG := Color(0.36, 0.074, 0.086, 0.97)
const COL_KEYCAP_EMG_BORDER := Color(0.86, 0.24, 0.26, 0.90)
const COL_KEYCAP_EMG_TEXT := Color(0.98, 0.96, 0.96, 1.0)

const COL_CTX_BG := Color(0.086, 0.102, 0.130, 0.88)
const COL_CTX_BORDER := Color(1.0, 1.0, 1.0, 0.13)

const COL_TAB_TRACK_BG := Color(0.028, 0.034, 0.045, 0.94)
const COL_TAB_TRACK_BORDER := Color(1.0, 1.0, 1.0, 0.09)
const COL_TAB_ACTIVE_BG := Color(0.135, 0.155, 0.192, 0.98)
const COL_TAB_ACTIVE_BORDER := Color(1.0, 1.0, 1.0, 0.16)
const COL_TAB_HOVER_BG := Color(0.090, 0.104, 0.130, 0.72)

const COL_CLOSE_BG := Color(0.078, 0.090, 0.112, 0.90)
const COL_CLOSE_HOVER_BG := Color(0.128, 0.146, 0.180, 0.96)
const COL_CLOSE_BORDER := Color(1.0, 1.0, 1.0, 0.12)
const COL_CLOSE_HOVER_BORDER := Color(1.0, 1.0, 1.0, 0.26)

# Keyboard & Mouse 2x2 Quadrant Data (100% audited against main.gd, engine9_controller.gd, player_controller.gd & V17 systems)
const KB_SECTIONS: Array = [
	{
		"title": "MOVEMENT, SEARCH & ROOF OPS",
		"accent": false,
		"row_gap": 3,
		"items": [
			{"tokens": [{"kind": "key", "text": "WASD"}], "desc": "Move Firefighter · Steer & Drive Apparatus"},
			{"tokens": [{"kind": "key", "text": "Shift"}], "desc": "Sprint (Foot) · Mach Boost (Aerial)"},
			{"tokens": [{"kind": "key", "text": "C"}, {"kind": "sep", "text": "/"}, {"kind": "key", "text": "Ctrl"}], "desc": "Smoke-Layer Crouch (Foot) · Center Cab View (Cab)"},
			{"tokens": [{"kind": "key", "text": "Space"}], "desc": "Jump (2× Aerial Flight) · Air Brake / Handbrake (Cab)"},
			{"tokens": [{"kind": "key", "text": "E"}], "desc": "Interact: Step-Chocks, 12V Cut, Victims, Ladders, Preconnects, Doors, Hydrant, Lockers", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "V"}], "desc": "Wipe SCBA Visor (On Air) · 1P / 3P View (Shift+V Shoulder)"},
			{"tokens": [{"kind": "key", "text": "1–6"}], "desc": "Fast Travel (Stn 9, Cab, Hawthorne, Laurelhurst, Tabor, Park)"},
		],
	},
	{
		"title": "SCBA, SURVIVAL & MAYDAY",
		"accent": true,
		"row_gap": 3,
		"items": [
			{"tokens": [{"kind": "tag", "text": "HOLD"}, {"kind": "key", "text": "O"}], "desc": "Don / Doff 3M Scott SCBA Mask (1P On Air · 4500 PSI)", "emphasis": true},
			{"tokens": [{"kind": "emg", "text": "M"}], "desc": "MAYDAY Live Mic Radio (LUNAR + Auto RIT)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "Shift"}, {"kind": "sep", "text": "+"}, {"kind": "key", "text": "M"}], "desc": "Manual PASS Panic Full Alarm"},
			{"tokens": [{"kind": "key", "text": "T"}], "desc": "NFPA 1801 FLIR K65 Thermal Camera (PiP / Fullscreen)"},
			{"tokens": [{"kind": "key", "text": "Z"}], "desc": "MSA ALTAIR 4XR 4-Gas Detector (Foot) · Wipers (Cab)"},
			{"tokens": [{"kind": "key", "text": "B"}], "desc": "Turnout Gear (Shift+B: Cycle Helmet Rank)"},
			{"tokens": [{"kind": "key", "text": "J"}], "desc": "Turnout Flashlight (Foot) · Hold Grover Air Horn (Cab)"},
			{"tokens": [{"kind": "key", "text": "I"}], "desc": "Firehouse Gear, Crew Role & 24-Hr Shift Menu"},
		],
	},
	{
		"title": "ENGINE 9 (A171) & WATEROUS PUMP OPS",
		"accent": false,
		"row_gap": 2,
		"items": [
			{"tokens": [{"kind": "key", "text": "F"}], "desc": "Board / Exit Engine 9 (Pierce Enforcer A171)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "P"}], "desc": "500-Gal Waterous A171 3D Pump Panel (Foot) · Pump Gear (Cab)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "Shift"}, {"kind": "sep", "text": "+"}, {"kind": "key", "text": "L"}], "desc": "Officer-Side Hydraulic Zico Ladder Rack (24' Ext, 14' Roof, Hooks)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "L"}], "desc": "Code-3 Whelen Emergency Strobes & Opticom"},
			{"tokens": [{"kind": "key", "text": "H"}], "desc": "Cycle Siren (Federal Q2B Growler / Wail / Yelp / Phaser)"},
			{"tokens": [{"kind": "tag", "text": "HOLD"}, {"kind": "key", "text": "J"}, {"kind": "ctx", "text": "CAB"}], "desc": "Grover Stuttertone Dual-Trumpet Air Horn"},
			{"tokens": [{"kind": "key", "text": "K"}, {"kind": "sep", "text": "/"}, {"kind": "key", "text": "G"}], "desc": "High-Beam Headlights (K) · Bay 1 Door / Close Bay (G)"},
			{"tokens": [{"kind": "key", "text": "R"}], "desc": "Apparatus Recovery & Repair (Cab) · Revive / Quarters (Foot)"},
		],
	},
	{
		"title": "TOOLS, EXTRICATION, COMMAND & AAR",
		"accent": false,
		"row_gap": 2,
		"items": [
			{"tokens": [{"kind": "tag", "text": "HOLD"}, {"kind": "key", "text": "Tab"}], "desc": "Quick Tool & Ops Radial Wheel (Space / Scroll: Switch Page)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "LMB"}], "desc": "Use Tool · Force Locked Door · Spray Hose · Holmatro Spread"},
			{"tokens": [{"kind": "key", "text": "Q"}], "desc": "Stow / Drop Equipped Tool"},
			{"tokens": [{"kind": "key", "text": "Shift"}, {"kind": "sep", "text": "+"}, {"kind": "key", "text": "H"}], "desc": "Holmatro Pentheon Jaws ([E] at Wreck: Step-Chocks & 12V Cut)"},
			{"tokens": [{"kind": "key", "text": "Y"}], "desc": "Deploy Scene Safety Cones / Flares / Tape (Cab: Pump Gear)"},
			{"tokens": [{"kind": "key", "text": "`"}, {"kind": "sep", "text": "/"}, {"kind": "key", "text": ","}], "desc": "Incident Command Radio Orders Wheel (Crew / 2nd Alarm)"},
			{"tokens": [{"kind": "key", "text": "N"}], "desc": "BOEC 911 Dispatch CAD · X / Shift+X: Stage MVC Wreck"},
			{"tokens": [{"kind": "key", "text": "F4"}, {"kind": "sep", "text": "/"}, {"kind": "key", "text": "F8"}], "desc": "Chief 360° Reading Smoke VVDC (F4) · NFPA 1410 Chief AAR (F8)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "F3"}, {"kind": "sep", "text": "/"}, {"kind": "key", "text": "F9"}], "desc": "Minimap Radar (F3) · Photo Mode (F9) · F1 HUD · ? Controls"},
		],
	},
]

# Gamepad / Controller 2x2 Quadrant Data (exact DualSense + Xbox bindings from RadialWheelAndGamepad / Player / Engine 9)
const PAD_SECTIONS: Array = [
	{
		"title": "MOVEMENT & ON-FOOT SEARCH",
		"accent": false,
		"row_gap": 4,
		"items": [
			{"tokens": [{"kind": "key", "text": "LS"}], "desc": "Move Firefighter / Climb Ladder"},
			{"tokens": [{"kind": "key", "text": "RS"}], "desc": "Look / Aim Camera"},
			{"tokens": [{"kind": "key", "text": "L3"}], "desc": "Sprint Toggle"},
			{"tokens": [{"kind": "key", "text": "A"}, {"kind": "alt", "text": "✕", "symbol": true}], "desc": "Jump (2× Aerial Flight) · Revive When Downed"},
			{"tokens": [{"kind": "key", "text": "B"}, {"kind": "alt", "text": "○", "symbol": true}], "desc": "Smoke-Layer Crouch (Hold: Stow / Drop Tool)"},
			{"tokens": [{"kind": "key", "text": "X"}, {"kind": "alt", "text": "□", "symbol": true}], "desc": "Interact (Step-Chocks, Victims, Ladders, Hose, Doors, Lockers)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "R3"}], "desc": "1P–3P Camera View"},
		],
	},
	{
		"title": "TOOL RADIAL, SCBA & TACTICAL",
		"accent": true,
		"row_gap": 4,
		"items": [
			{"tokens": [{"kind": "tag", "text": "HOLD"}, {"kind": "key", "text": "LB"}, {"kind": "alt", "text": "L1"}], "desc": "Quick Tool & Ops Radial (Aim RS · RB/R1 Page · Release)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "RB"}, {"kind": "alt", "text": "R1"}], "desc": "3M Scott SCBA On / Off Air (On Foot)"},
			{"tokens": [{"kind": "key", "text": "RT"}, {"kind": "alt", "text": "R2"}], "desc": "Use Tool / Force Door / Spray Hose / Holmatro Spread"},
			{"tokens": [{"kind": "key", "text": "LT"}, {"kind": "alt", "text": "L2"}], "desc": "Fine Aim / Nozzle Precision"},
			{"tokens": [{"kind": "key", "text": "D-Up"}], "desc": "NFPA 1801 FLIR K65 Thermal Camera (On Foot)"},
			{"tokens": [{"kind": "key", "text": "Start"}, {"kind": "alt", "text": "Opt"}], "desc": "Firehouse Gear, Crew Role & Shift Menu"},
			{"tokens": [{"kind": "key", "text": "Back"}, {"kind": "alt", "text": "Create"}], "desc": "Toggle Tactical Minimap Radar"},
		],
	},
	{
		"title": "ENGINE 9 (A171) & APPARATUS OPS",
		"accent": false,
		"row_gap": 4,
		"items": [
			{"tokens": [{"kind": "key", "text": "Y"}, {"kind": "alt", "text": "△", "symbol": true}], "desc": "Board / Exit Engine 9 (Pierce Enforcer A171)", "emphasis": true},
			{"tokens": [{"kind": "key", "text": "RT"}, {"kind": "alt", "text": "R2"}], "desc": "Throttle (Accelerate)"},
			{"tokens": [{"kind": "key", "text": "LT"}, {"kind": "alt", "text": "L2"}], "desc": "Service Brake / Reverse"},
			{"tokens": [{"kind": "key", "text": "LS"}], "desc": "Steer Apparatus"},
			{"tokens": [{"kind": "key", "text": "A"}, {"kind": "alt", "text": "✕", "symbol": true}], "desc": "Air Brake / Parking Handbrake"},
			{"tokens": [{"kind": "key", "text": "L3"}], "desc": "Grover Stuttertone Air Horn Blast"},
			{"tokens": [{"kind": "key", "text": "RB"}, {"kind": "alt", "text": "R1"}], "desc": "Cycle Siren (Q2B Growler / Wail / Yelp / Phaser)"},
		],
	},
	{
		"title": "D-PAD COMMAND, PUMP & DISPATCH",
		"accent": false,
		"row_gap": 4,
		"items": [
			{"tokens": [{"kind": "key", "text": "D-Down"}], "desc": "BOEC 911 Dispatch CAD Console"},
			{"tokens": [{"kind": "key", "text": "D-Up"}], "desc": "Code-3 Strobes (Cab) · FLIR K65 TIC (Foot)"},
			{"tokens": [{"kind": "key", "text": "D-Left"}], "desc": "Incident Command Radio Orders Wheel"},
			{"tokens": [{"kind": "key", "text": "D-Right"}], "desc": "Waterous A171 3D Pump Panel (Rig) / Bay 1 Door"},
			{"tokens": [{"kind": "tag", "text": "TAP"}, {"kind": "key", "text": "X"}, {"kind": "alt", "text": "□", "symbol": true}], "desc": "Bay 1 Overhead Door (In Cab at Station 9)"},
			{"tokens": [{"kind": "tag", "text": "HOLD"}, {"kind": "key", "text": "LB"}, {"kind": "alt", "text": "L1"}], "desc": "Cab Wheel (Q2B, Strobes, Air Horn, Pump, Wipers, Beams)"},
			{"tokens": [{"kind": "key", "text": "Back"}, {"kind": "alt", "text": "Create"}], "desc": "Toggle Minimap Radar"},
		],
	},
]

const FOOTER_KB_LEFT: String = "WATEROUS A171 PUMP [P]:  [Q] Quick-Charge · [1–8] Tank / Hydrant / Lines · [↑/↓] PSI · [F] Foam · [G] Governor"
const FOOTER_KB_RIGHT: String = "ROOF OPS: Walk w/ Axe / Halligan / NY Hook = Auto Sound · [LMB]/[E] Vertical Vent & 14' Roof Ladder"
const FOOTER_PAD_LEFT: String = "A171 PUMP PANEL:  [X/□] Quick-Charge · [A/✕] Activate Valve · [LS/D-Pad] Select · [B/○] Step Back"
const FOOTER_PAD_RIGHT: String = "QUICK TOOL RADIAL:  Hold [LB/L1] + Aim [RS] · [RB/R1] Flip Tools / Ops Page · [B/○] Cancel"

var external_modal_open: bool = false
var hotkey_enabled: bool = true

var _open: bool = false
var _active_tab: int = TAB_KEYBOARD
var _capture_mode: bool = false
var _tween: Tween = null

# Cached fonts & StyleBoxes
var _font_display: Font = null
var _font_section: Font = null
var _font_body: Font = null
var _font_body_bold: Font = null
var _font_keycap: Font = null

var _style_card: StyleBoxFlat = null
var _style_accent_bar: StyleBoxFlat = null
var _style_quad: StyleBoxFlat = null
var _style_footer: StyleBoxFlat = null
var _style_keycap: StyleBoxFlat = null
var _style_keycap_alt: StyleBoxFlat = null
var _style_keycap_emg: StyleBoxFlat = null
var _style_keycap_mini: StyleBoxFlat = null
var _style_ctx_pill: StyleBoxFlat = null
var _style_tab_track: StyleBoxFlat = null
var _style_tab_active: StyleBoxFlat = null
var _style_tab_inactive: StyleBoxFlat = null
var _style_tab_hover: StyleBoxFlat = null
var _style_close_normal: StyleBoxFlat = null
var _style_close_hover: StyleBoxFlat = null

# Scene nodes
var _root: Control = null
var _backdrop: ColorRect = null
var _card_frame: Panel = null
var _close_badge: PanelContainer = null
var _kb_tab_btn: Button = null
var _kb_tab_accent: ColorRect = null
var _pad_tab_btn: Button = null
var _pad_tab_accent: ColorRect = null
var _tab_hint_label: Label = null
var _kb_grid: VBoxContainer = null
var _pad_grid: VBoxContainer = null
var _grid_scroll: ScrollContainer = null
var _footer_left_lbl: Label = null
var _footer_right_lbl: Label = null


func _init() -> void:
	name = "ControlsHelpOverlay"
	layer = 26
	process_mode = Node.PROCESS_MODE_ALWAYS


func _ready() -> void:
	var args: PackedStringArray = OS.get_cmdline_args() + OS.get_cmdline_user_args()
	_capture_mode = args.has("--capture-test")
	_ensure_ui()
	var vp: Viewport = get_viewport()
	if vp != null and not vp.size_changed.is_connected(_update_card_size):
		vp.size_changed.connect(_update_card_size)
	_update_card_size()


# =============================================================================
# PUBLIC API
# =============================================================================

func is_open() -> bool:
	return _open


func toggle() -> void:
	if _open:
		close_overlay()
	else:
		open_overlay()


func open_overlay() -> void:
	if _open:
		return
	_ensure_ui()
	_open = true
	_root.mouse_filter = Control.MOUSE_FILTER_STOP
	_backdrop.mouse_filter = Control.MOUSE_FILTER_STOP
	_update_card_size()
	if _grid_scroll != null:
		_grid_scroll.scroll_vertical = 0
	_animate_visibility(true)
	overlay_toggled.emit(true)


func close_overlay() -> void:
	if not _open:
		return
	_open = false
	if _root != null:
		_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if _backdrop != null:
		_backdrop.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_animate_visibility(false)
	overlay_toggled.emit(false)


func set_tab(tab_index: int) -> void:
	_ensure_ui()
	_active_tab = TAB_GAMEPAD if tab_index == TAB_GAMEPAD else TAB_KEYBOARD
	_apply_tab_state()


func get_active_tab() -> int:
	return _active_tab


func set_external_modal_open(blocked: bool) -> void:
	external_modal_open = blocked


func set_hotkey_enabled(enabled: bool) -> void:
	hotkey_enabled = enabled


# =============================================================================
# INPUT HANDLING
# =============================================================================

func _input(event: InputEvent) -> void:
	if event is InputEventKey:
		var kev: InputEventKey = event as InputEventKey
		if not kev.pressed:
			return
		if kev.echo:
			if _open and not kev.meta_pressed and not kev.alt_pressed:
				_consume_input()
			return

		if _open:
			if kev.keycode == KEY_ESCAPE or _is_help_toggle_key(kev):
				_consume_input()
				close_overlay()
				return
			if kev.keycode == KEY_TAB or kev.keycode == KEY_LEFT or kev.keycode == KEY_RIGHT:
				_consume_input()
				set_tab(TAB_GAMEPAD if _active_tab == TAB_KEYBOARD else TAB_KEYBOARD)
				return
			if not kev.meta_pressed and not kev.alt_pressed:
				_consume_input()
			return

		if not hotkey_enabled or external_modal_open:
			return
		if _is_text_input_focused():
			return
		if _is_help_toggle_key(kev):
			_consume_input()
			open_overlay()
			return

	if not _open:
		return

	if event is InputEventJoypadButton:
		var jb: InputEventJoypadButton = event as InputEventJoypadButton
		if jb.pressed:
			if jb.button_index == JOY_BUTTON_B:
				_consume_input()
				close_overlay()
				return
			if jb.button_index == JOY_BUTTON_LEFT_SHOULDER:
				_consume_input()
				set_tab(TAB_KEYBOARD)
				return
			if jb.button_index == JOY_BUTTON_RIGHT_SHOULDER:
				_consume_input()
				set_tab(TAB_GAMEPAD)
				return
		_consume_input()


func _is_help_toggle_key(kev: InputEventKey) -> bool:
	if kev.ctrl_pressed or kev.alt_pressed or kev.meta_pressed:
		return false
	return kev.keycode == KEY_SLASH or kev.keycode == KEY_QUESTION or kev.unicode == 63


func _is_text_input_focused() -> bool:
	var vp: Viewport = get_viewport()
	if vp == null:
		return false
	var owner: Control = vp.gui_get_focus_owner()
	return owner is LineEdit or owner is TextEdit


func _consume_input() -> void:
	var vp: Viewport = get_viewport()
	if vp != null:
		vp.set_input_as_handled()


# =============================================================================
# TYPOGRAPHY & STYLE SYSTEM
# =============================================================================

func _init_fonts() -> void:
	if _font_body != null:
		return
	var use_system_fonts: bool = not OS.has_feature("web") and not OS.has_feature("ios")
	if use_system_fonts:
		var condensed: PackedStringArray = PackedStringArray(["Avenir Next Condensed", "DIN Condensed", "Arial Narrow", "Helvetica Neue"])
		var sans: PackedStringArray = PackedStringArray(["Avenir Next", "SF Pro Text", "Helvetica Neue", "Arial"])
		var mono: PackedStringArray = PackedStringArray(["SF Mono", "Menlo", "Consolas", "Monaco", "Avenir Next"])
		_font_display = _make_sys_font(condensed, 700, 1)
		_font_section = _make_sys_font(condensed, 700, 1)
		_font_body = _make_sys_font(sans, 500, 0)
		_font_body_bold = _make_sys_font(sans, 700, 0)
		_font_keycap = _make_sys_font(mono, 700, 0)
	else:
		var base: Font = ThemeDB.fallback_font
		_font_display = _make_fallback_font(base, 0.55, 1)
		_font_section = _make_fallback_font(base, 0.50, 1)
		_font_body = base
		_font_body_bold = _make_fallback_font(base, 0.45, 0)
		_font_keycap = _make_fallback_font(base, 0.50, 0)


func _make_sys_font(names: PackedStringArray, weight: int, spacing: int) -> Font:
	var sf := SystemFont.new()
	sf.font_names = names
	sf.font_weight = weight
	var fv := FontVariation.new()
	fv.base_font = sf
	fv.spacing_glyph = spacing
	return fv


func _make_fallback_font(base: Font, embolden: float, spacing: int) -> Font:
	var fv := FontVariation.new()
	fv.base_font = base
	fv.variation_embolden = embolden
	fv.spacing_glyph = spacing
	return fv


func _init_styles() -> void:
	if _style_card != null:
		return

	_style_card = StyleBoxFlat.new()
	_style_card.bg_color = COL_CARD_BG
	_style_card.border_color = COL_CARD_BORDER
	_style_card.set_border_width_all(1)
	_style_card.set_corner_radius_all(6)
	_style_card.shadow_color = Color(0.0, 0.0, 0.0, 0.52)
	_style_card.shadow_size = 24
	_style_card.shadow_offset = Vector2(0.0, 8.0)

	_style_accent_bar = StyleBoxFlat.new()
	_style_accent_bar.bg_color = COL_PFR_CRIMSON
	_style_accent_bar.corner_radius_top_left = 5
	_style_accent_bar.corner_radius_top_right = 5
	_style_accent_bar.corner_radius_bottom_left = 0
	_style_accent_bar.corner_radius_bottom_right = 0

	_style_quad = StyleBoxFlat.new()
	_style_quad.bg_color = COL_QUAD_BG
	_style_quad.border_color = COL_QUAD_BORDER
	_style_quad.set_border_width_all(1)
	_style_quad.set_corner_radius_all(4)
	_style_quad.content_margin_left = 12
	_style_quad.content_margin_right = 12
	_style_quad.content_margin_top = 7
	_style_quad.content_margin_bottom = 7

	_style_footer = StyleBoxFlat.new()
	_style_footer.bg_color = COL_FOOTER_BG
	_style_footer.border_color = COL_FOOTER_BORDER
	_style_footer.set_border_width_all(1)
	_style_footer.set_corner_radius_all(4)
	_style_footer.content_margin_left = 12
	_style_footer.content_margin_right = 12
	_style_footer.content_margin_top = 5
	_style_footer.content_margin_bottom = 5

	_style_keycap = _make_keycap_style(COL_KEYCAP_BG, COL_KEYCAP_BORDER, 6, 0)
	_style_keycap_alt = _make_keycap_style(COL_KEYCAP_ALT_BG, COL_KEYCAP_ALT_BORDER, 5, 0)
	_style_keycap_emg = _make_keycap_style(COL_KEYCAP_EMG_BG, COL_KEYCAP_EMG_BORDER, 7, 0)
	_style_keycap_mini = _make_keycap_style(COL_KEYCAP_BG, COL_KEYCAP_BORDER, 5, 0)

	_style_ctx_pill = StyleBoxFlat.new()
	_style_ctx_pill.bg_color = COL_CTX_BG
	_style_ctx_pill.border_color = COL_CTX_BORDER
	_style_ctx_pill.set_border_width_all(1)
	_style_ctx_pill.set_corner_radius_all(3)
	_style_ctx_pill.content_margin_left = 4
	_style_ctx_pill.content_margin_right = 4
	_style_ctx_pill.content_margin_top = 0
	_style_ctx_pill.content_margin_bottom = 1

	_style_tab_track = StyleBoxFlat.new()
	_style_tab_track.bg_color = COL_TAB_TRACK_BG
	_style_tab_track.border_color = COL_TAB_TRACK_BORDER
	_style_tab_track.set_border_width_all(1)
	_style_tab_track.set_corner_radius_all(5)
	_style_tab_track.content_margin_left = 2
	_style_tab_track.content_margin_right = 2
	_style_tab_track.content_margin_top = 2
	_style_tab_track.content_margin_bottom = 2

	_style_tab_active = StyleBoxFlat.new()
	_style_tab_active.bg_color = COL_TAB_ACTIVE_BG
	_style_tab_active.border_color = COL_TAB_ACTIVE_BORDER
	_style_tab_active.set_border_width_all(1)
	_style_tab_active.set_corner_radius_all(4)
	_style_tab_active.content_margin_left = 14
	_style_tab_active.content_margin_right = 14
	_style_tab_active.content_margin_top = 3
	_style_tab_active.content_margin_bottom = 4

	_style_tab_inactive = StyleBoxFlat.new()
	_style_tab_inactive.bg_color = Color(0.0, 0.0, 0.0, 0.0)
	_style_tab_inactive.set_border_width_all(0)
	_style_tab_inactive.set_corner_radius_all(4)
	_style_tab_inactive.content_margin_left = 14
	_style_tab_inactive.content_margin_right = 14
	_style_tab_inactive.content_margin_top = 4
	_style_tab_inactive.content_margin_bottom = 5

	_style_tab_hover = StyleBoxFlat.new()
	_style_tab_hover.bg_color = COL_TAB_HOVER_BG
	_style_tab_hover.set_border_width_all(0)
	_style_tab_hover.set_corner_radius_all(4)
	_style_tab_hover.content_margin_left = 14
	_style_tab_hover.content_margin_right = 14
	_style_tab_hover.content_margin_top = 4
	_style_tab_hover.content_margin_bottom = 5

	_style_close_normal = StyleBoxFlat.new()
	_style_close_normal.bg_color = COL_CLOSE_BG
	_style_close_normal.border_color = COL_CLOSE_BORDER
	_style_close_normal.set_border_width_all(1)
	_style_close_normal.set_corner_radius_all(5)
	_style_close_normal.content_margin_left = 8
	_style_close_normal.content_margin_right = 9
	_style_close_normal.content_margin_top = 3
	_style_close_normal.content_margin_bottom = 3

	_style_close_hover = StyleBoxFlat.new()
	_style_close_hover.bg_color = COL_CLOSE_HOVER_BG
	_style_close_hover.border_color = COL_CLOSE_HOVER_BORDER
	_style_close_hover.set_border_width_all(1)
	_style_close_hover.set_corner_radius_all(5)
	_style_close_hover.content_margin_left = 8
	_style_close_hover.content_margin_right = 9
	_style_close_hover.content_margin_top = 3
	_style_close_hover.content_margin_bottom = 3


func _make_keycap_style(bg: Color, border: Color, pad_x: int, pad_y: int) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = 1
	sb.border_width_right = 1
	sb.border_width_top = 1
	sb.border_width_bottom = 2
	sb.set_corner_radius_all(4)
	sb.content_margin_left = pad_x
	sb.content_margin_right = pad_x
	sb.content_margin_top = pad_y
	sb.content_margin_bottom = pad_y
	sb.shadow_color = Color(0.0, 0.0, 0.0, 0.45)
	sb.shadow_size = 1
	sb.shadow_offset = Vector2(0.0, 1.0)
	return sb


# =============================================================================
# UI CONSTRUCTION
# =============================================================================

func _ensure_ui() -> void:
	if _root != null:
		return
	layer = 26
	_init_fonts()
	_init_styles()

	_root = Control.new()
	_root.name = "ControlsHelpRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.visible = false
	add_child(_root)

	_backdrop = ColorRect.new()
	_backdrop.name = "BackdropDimmer"
	_backdrop.color = COL_BACKDROP
	_backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_backdrop.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_backdrop.gui_input.connect(_on_backdrop_gui_input)
	_root.add_child(_backdrop)

	var center := CenterContainer.new()
	center.name = "CardCenter"
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(center)

	_card_frame = Panel.new()
	_card_frame.name = "ControlsCard"
	_card_frame.custom_minimum_size = Vector2(CARD_WIDTH, CARD_HEIGHT)
	_card_frame.mouse_filter = Control.MOUSE_FILTER_STOP
	_card_frame.add_theme_stylebox_override("panel", _style_card)
	_card_frame.resized.connect(func() -> void:
		if _card_frame != null:
			_card_frame.pivot_offset = _card_frame.size * 0.5
	)
	center.add_child(_card_frame)

	# Thin 2 px PF&R crimson top accent bar inset cleanly inside the 1 px card border
	var accent_bar := Panel.new()
	accent_bar.name = "TopCrimsonAccent"
	accent_bar.anchor_left = 0.0
	accent_bar.anchor_right = 1.0
	accent_bar.anchor_top = 0.0
	accent_bar.anchor_bottom = 0.0
	accent_bar.offset_left = 1.0
	accent_bar.offset_right = -1.0
	accent_bar.offset_top = 1.0
	accent_bar.offset_bottom = 3.0
	accent_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	accent_bar.add_theme_stylebox_override("panel", _style_accent_bar)
	_card_frame.add_child(accent_bar)

	var margin := MarginContainer.new()
	margin.name = "CardMargin"
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	margin.offset_top = 3.0
	margin.add_theme_constant_override("margin_left", 20)
	margin.add_theme_constant_override("margin_right", 20)
	margin.add_theme_constant_override("margin_top", 10)
	margin.add_theme_constant_override("margin_bottom", 10)
	margin.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_card_frame.add_child(margin)

	var main_vbox := VBoxContainer.new()
	main_vbox.name = "MainColumn"
	main_vbox.add_theme_constant_override("separation", 6)
	main_vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	margin.add_child(main_vbox)

	main_vbox.add_child(_build_header_row())
	main_vbox.add_child(_build_tab_bar())

	var divider := ColorRect.new()
	divider.name = "HeaderDivider"
	divider.color = COL_DIVIDER
	divider.custom_minimum_size = Vector2(0.0, 1.0)
	divider.mouse_filter = Control.MOUSE_FILTER_IGNORE
	main_vbox.add_child(divider)

	_grid_scroll = ScrollContainer.new()
	_grid_scroll.name = "GridViewport"
	_grid_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_grid_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_grid_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_grid_scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_AUTO
	_grid_scroll.add_theme_stylebox_override("panel", StyleBoxEmpty.new())
	main_vbox.add_child(_grid_scroll)

	var tab_stack := VBoxContainer.new()
	tab_stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tab_stack.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab_stack.add_theme_constant_override("separation", 0)
	tab_stack.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_grid_scroll.add_child(tab_stack)

	_kb_grid = _build_quadrant_grid(KB_SECTIONS, KEY_COL_WIDTH_KB, 0.90, 1.10)
	_kb_grid.name = "KeyboardMouseGrid"
	tab_stack.add_child(_kb_grid)

	_pad_grid = _build_quadrant_grid(PAD_SECTIONS, KEY_COL_WIDTH_PAD, 1.0, 1.0)
	_pad_grid.name = "GamepadControllerGrid"
	tab_stack.add_child(_pad_grid)

	main_vbox.add_child(_build_footer_strip())

	_apply_tab_state()


func _build_header_row() -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = "HeaderRow"
	row.add_theme_constant_override("separation", 12)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var title := Label.new()
	title.name = "TitleLabel"
	title.text = "PORTLAND FIRE STATION 9 (FMA 09) — V17 FIELD CONTROLS"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	title.clip_text = true
	title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	title.add_theme_font_override("font", _font_display)
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_color_override("font_color", COL_TEXT_TITLE)
	title.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(title)

	_close_badge = PanelContainer.new()
	_close_badge.name = "CloseKeycapBadge"
	_close_badge.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_close_badge.mouse_filter = Control.MOUSE_FILTER_STOP
	_close_badge.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	_close_badge.add_theme_stylebox_override("panel", _style_close_normal)
	_close_badge.mouse_entered.connect(func() -> void:
		if _close_badge != null:
			_close_badge.add_theme_stylebox_override("panel", _style_close_hover)
	)
	_close_badge.mouse_exited.connect(func() -> void:
		if _close_badge != null:
			_close_badge.add_theme_stylebox_override("panel", _style_close_normal)
	)
	_close_badge.gui_input.connect(_on_close_badge_gui_input)
	row.add_child(_close_badge)

	var badge_row := HBoxContainer.new()
	badge_row.add_theme_constant_override("separation", 5)
	badge_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_close_badge.add_child(badge_row)

	badge_row.add_child(_make_keycap_pill("?", _style_keycap_mini, COL_KEYCAP_TEXT, _font_keycap, 10))
	badge_row.add_child(_make_text_label("or", _font_body, 11, COL_TEXT_MUTED))
	badge_row.add_child(_make_keycap_pill("Esc", _style_keycap_mini, COL_KEYCAP_TEXT, _font_keycap, 10))
	badge_row.add_child(_make_text_label("to Close", _font_body, 11, COL_TEXT_SUBTLE))

	return row


func _build_tab_bar() -> HBoxContainer:
	var bar := HBoxContainer.new()
	bar.name = "TabBarRow"
	bar.add_theme_constant_override("separation", 12)
	bar.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var track := PanelContainer.new()
	track.name = "TabPillTrack"
	track.add_theme_stylebox_override("panel", _style_tab_track)
	track.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bar.add_child(track)

	var pills := HBoxContainer.new()
	pills.add_theme_constant_override("separation", 3)
	pills.mouse_filter = Control.MOUSE_FILTER_IGNORE
	track.add_child(pills)

	_kb_tab_btn = _make_tab_button("KEYBOARD & MOUSE", TAB_KEYBOARD)
	_kb_tab_accent = _attach_tab_accent(_kb_tab_btn)
	pills.add_child(_kb_tab_btn)

	_pad_tab_btn = _make_tab_button("GAMEPAD / CONTROLLER", TAB_GAMEPAD)
	_pad_tab_accent = _attach_tab_accent(_pad_tab_btn)
	pills.add_child(_pad_tab_btn)

	_tab_hint_label = Label.new()
	_tab_hint_label.name = "TabHintLabel"
	_tab_hint_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tab_hint_label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_tab_hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_tab_hint_label.add_theme_font_override("font", _font_section)
	_tab_hint_label.add_theme_font_size_override("font_size", 11)
	_tab_hint_label.add_theme_color_override("font_color", COL_TEXT_MUTED)
	_tab_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bar.add_child(_tab_hint_label)

	return bar


func _build_footer_strip() -> PanelContainer:
	var panel := PanelContainer.new()
	panel.name = "TacticalSubModeFooter"
	panel.add_theme_stylebox_override("panel", _style_footer)
	panel.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 2)
	vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	panel.add_child(vbox)

	_footer_left_lbl = Label.new()
	_footer_left_lbl.name = "FooterLine1"
	_footer_left_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_footer_left_lbl.clip_text = true
	_footer_left_lbl.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_footer_left_lbl.add_theme_font_override("font", _font_body)
	_footer_left_lbl.add_theme_font_size_override("font_size", 11)
	_footer_left_lbl.add_theme_color_override("font_color", COL_ACCENT_CYAN)
	_footer_left_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_child(_footer_left_lbl)

	_footer_right_lbl = Label.new()
	_footer_right_lbl.name = "FooterLine2"
	_footer_right_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_footer_right_lbl.clip_text = true
	_footer_right_lbl.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_footer_right_lbl.add_theme_font_override("font", _font_body)
	_footer_right_lbl.add_theme_font_size_override("font_size", 11)
	_footer_right_lbl.add_theme_color_override("font_color", COL_ACCENT_AMBER)
	_footer_right_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_child(_footer_right_lbl)

	return panel


func _make_tab_button(label_text: String, tab_index: int) -> Button:
	var btn := Button.new()
	btn.text = label_text
	btn.focus_mode = Control.FOCUS_NONE
	btn.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	btn.add_theme_font_override("font", _font_section)
	btn.add_theme_font_size_override("font_size", 12)
	btn.pressed.connect(set_tab.bind(tab_index))
	return btn


func _attach_tab_accent(btn: Button) -> ColorRect:
	var bar := ColorRect.new()
	bar.color = COL_PFR_CRIMSON
	bar.anchor_left = 0.0
	bar.anchor_right = 1.0
	bar.anchor_top = 1.0
	bar.anchor_bottom = 1.0
	bar.offset_left = 8.0
	bar.offset_right = -8.0
	bar.offset_top = -2.0
	bar.offset_bottom = 0.0
	bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	btn.add_child(bar)
	return bar


func _apply_tab_state() -> void:
	var kb_active: bool = (_active_tab == TAB_KEYBOARD)
	if _kb_grid != null:
		_kb_grid.visible = kb_active
	if _pad_grid != null:
		_pad_grid.visible = not kb_active
	if _kb_tab_btn != null:
		_style_tab_button(_kb_tab_btn, kb_active)
	if _kb_tab_accent != null:
		_kb_tab_accent.visible = kb_active
	if _pad_tab_btn != null:
		_style_tab_button(_pad_tab_btn, not kb_active)
	if _pad_tab_accent != null:
		_pad_tab_accent.visible = not kb_active
	if _tab_hint_label != null:
		_tab_hint_label.text = "TAB / ARROWS TO SWITCH  ·  DUALSENSE & XBOX SUPPORTED" if kb_active else "XBOX / DUALSENSE BINDINGS  ·  LB / RB TO SWITCH  ·  B / ○ CLOSE"
	if _footer_left_lbl != null:
		_footer_left_lbl.text = FOOTER_KB_LEFT if kb_active else FOOTER_PAD_LEFT
	if _footer_right_lbl != null:
		_footer_right_lbl.text = FOOTER_KB_RIGHT if kb_active else FOOTER_PAD_RIGHT
	if _grid_scroll != null:
		_grid_scroll.scroll_vertical = 0


func _style_tab_button(btn: Button, active: bool) -> void:
	var style_norm: StyleBoxFlat = _style_tab_active if active else _style_tab_inactive
	var style_hov: StyleBoxFlat = _style_tab_active if active else _style_tab_hover
	btn.add_theme_stylebox_override("normal", style_norm)
	btn.add_theme_stylebox_override("hover", style_hov)
	btn.add_theme_stylebox_override("pressed", _style_tab_active)
	btn.add_theme_stylebox_override("hover_pressed", _style_tab_active)
	var col_text: Color = COL_TEXT_TITLE if active else COL_TEXT_MUTED
	btn.add_theme_color_override("font_color", col_text)
	btn.add_theme_color_override("font_hover_color", COL_TEXT_TITLE)
	btn.add_theme_color_override("font_pressed_color", COL_TEXT_TITLE)


func _build_quadrant_grid(sections: Array, key_col_width: float, top_ratio: float, bottom_ratio: float) -> VBoxContainer:
	var root_box := VBoxContainer.new()
	root_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	root_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	root_box.add_theme_constant_override("separation", 8)
	root_box.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var top_row := HBoxContainer.new()
	top_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	top_row.size_flags_stretch_ratio = top_ratio
	top_row.add_theme_constant_override("separation", 10)
	top_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top_row.add_child(_build_category_card(sections[0] as Dictionary, key_col_width))
	top_row.add_child(_build_category_card(sections[1] as Dictionary, key_col_width))
	root_box.add_child(top_row)

	var bottom_row := HBoxContainer.new()
	bottom_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bottom_row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	bottom_row.size_flags_stretch_ratio = bottom_ratio
	bottom_row.add_theme_constant_override("separation", 10)
	bottom_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bottom_row.add_child(_build_category_card(sections[2] as Dictionary, key_col_width))
	bottom_row.add_child(_build_category_card(sections[3] as Dictionary, key_col_width))
	root_box.add_child(bottom_row)

	return root_box


func _build_category_card(section: Dictionary, key_col_width: float) -> PanelContainer:
	var card := PanelContainer.new()
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	card.size_flags_vertical = Control.SIZE_EXPAND_FILL
	card.add_theme_stylebox_override("panel", _style_quad)
	card.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var col := VBoxContainer.new()
	col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col.size_flags_vertical = Control.SIZE_EXPAND_FILL
	col.add_theme_constant_override("separation", 4)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	card.add_child(col)

	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 7)
	hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(hdr)

	var tick := ColorRect.new()
	tick.custom_minimum_size = Vector2(2.0, 11.0)
	tick.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	tick.color = COL_PFR_CRIMSON if bool(section.get("accent", false)) else COL_SECTION_TICK
	tick.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(tick)

	var title_lbl := Label.new()
	title_lbl.text = str(section.get("title", ""))
	title_lbl.add_theme_font_override("font", _font_section)
	title_lbl.add_theme_font_size_override("font_size", 12)
	title_lbl.add_theme_color_override("font_color", COL_TEXT_SECTION)
	title_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(title_lbl)

	var rule := ColorRect.new()
	rule.custom_minimum_size = Vector2(0.0, 1.0)
	rule.color = COL_DIVIDER
	rule.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(rule)

	var rows_box := VBoxContainer.new()
	rows_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	rows_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	rows_box.add_theme_constant_override("separation", int(section.get("row_gap", 3)))
	rows_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(rows_box)

	var items: Array = section.get("items", [])
	for raw_item in items:
		if raw_item is Dictionary:
			rows_box.add_child(_build_binding_row(raw_item as Dictionary, key_col_width))

	return card


func _build_binding_row(entry: Dictionary, key_col_width: float) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_theme_constant_override("separation", 9)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var keys_box := HBoxContainer.new()
	keys_box.custom_minimum_size = Vector2(key_col_width, 0.0)
	keys_box.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	keys_box.add_theme_constant_override("separation", 3)
	keys_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(keys_box)

	var tokens: Array = entry.get("tokens", [])
	for raw_tok in tokens:
		if not (raw_tok is Dictionary):
			continue
		var tok: Dictionary = raw_tok as Dictionary
		var kind: String = str(tok.get("kind", "key"))
		var txt: String = str(tok.get("text", ""))
		var is_symbol: bool = bool(tok.get("symbol", false))
		match kind:
			"key":
				keys_box.add_child(_make_keycap_pill(txt, _style_keycap, COL_KEYCAP_TEXT, _font_body_bold if is_symbol else _font_keycap, 10))
			"alt":
				keys_box.add_child(_make_keycap_pill(txt, _style_keycap_alt, COL_KEYCAP_ALT_TEXT, _font_body_bold if is_symbol else _font_keycap, 10))
			"emg":
				keys_box.add_child(_make_keycap_pill(txt, _style_keycap_emg, COL_KEYCAP_EMG_TEXT, _font_keycap, 10))
			"sep":
				keys_box.add_child(_make_text_label(txt, _font_body, 10, COL_TEXT_MUTED))
			"tag":
				keys_box.add_child(_make_text_label(txt, _font_section, 10, COL_TEXT_MUTED))
			"ctx":
				keys_box.add_child(_make_keycap_pill(txt, _style_ctx_pill, COL_TEXT_SUBTLE, _font_section, 9))

	var is_emph: bool = bool(entry.get("emphasis", false))
	var desc := Label.new()
	desc.text = str(entry.get("desc", ""))
	desc.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	desc.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	desc.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	desc.add_theme_font_override("font", _font_body_bold if is_emph else _font_body)
	desc.add_theme_font_size_override("font_size", 11)
	desc.add_theme_color_override("font_color", COL_TEXT_EMPHASIS if is_emph else COL_TEXT_DESC)
	desc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(desc)

	return row


func _make_keycap_pill(text: String, style: StyleBoxFlat, text_color: Color, font: Font, font_size: int) -> PanelContainer:
	var pill := PanelContainer.new()
	pill.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	pill.add_theme_stylebox_override("panel", style)
	pill.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var lbl := Label.new()
	lbl.text = text
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	lbl.add_theme_font_override("font", font)
	lbl.add_theme_font_size_override("font_size", font_size)
	lbl.add_theme_color_override("font_color", text_color)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pill.add_child(lbl)
	return pill


func _make_text_label(text: String, font: Font, font_size: int, color: Color) -> Label:
	var lbl := Label.new()
	lbl.text = text
	lbl.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	lbl.add_theme_font_override("font", font)
	lbl.add_theme_font_size_override("font_size", font_size)
	lbl.add_theme_color_override("font_color", color)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return lbl


# =============================================================================
# LAYOUT, POINTER INTERACTION & MOTION
# =============================================================================

func _update_card_size() -> void:
	if _card_frame == null:
		return
	var vp: Viewport = get_viewport()
	if vp == null:
		_card_frame.custom_minimum_size = Vector2(CARD_WIDTH, CARD_HEIGHT)
		return
	var vp_size: Vector2 = vp.get_visible_rect().size
	if vp_size.x <= 0.0 or vp_size.y <= 0.0:
		_card_frame.custom_minimum_size = Vector2(CARD_WIDTH, CARD_HEIGHT)
		return
	var w: float = minf(CARD_WIDTH, maxf(360.0, vp_size.x - VIEWPORT_MARGIN * 2.0))
	var h: float = minf(CARD_HEIGHT, maxf(320.0, vp_size.y - VIEWPORT_MARGIN * 2.0))
	_card_frame.custom_minimum_size = Vector2(w, h)


func _on_backdrop_gui_input(event: InputEvent) -> void:
	if not _open:
		return
	if event is InputEventMouseButton:
		var mb: InputEventMouseButton = event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			_consume_input()
			close_overlay()


func _on_close_badge_gui_input(event: InputEvent) -> void:
	if not _open:
		return
	if event is InputEventMouseButton:
		var mb: InputEventMouseButton = event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			_consume_input()
			close_overlay()


func _animate_visibility(opening: bool) -> void:
	if _tween != null:
		_tween.kill()
		_tween = null
	if _root == null or _card_frame == null:
		return

	if _capture_mode or not is_inside_tree():
		_root.visible = opening
		_root.modulate.a = 1.0 if opening else 0.0
		_card_frame.scale = Vector2.ONE
		return

	_card_frame.pivot_offset = _card_frame.size * 0.5
	if opening:
		if not _root.visible:
			_root.modulate.a = 0.0
			_card_frame.scale = Vector2(0.975, 0.975)
		_root.visible = true
		_tween = create_tween()
		_tween.set_pause_mode(Tween.TWEEN_PAUSE_PROCESS)
		_tween.set_ignore_time_scale(true)
		_tween.set_parallel(true)
		_tween.set_trans(Tween.TRANS_CUBIC)
		_tween.set_ease(Tween.EASE_OUT)
		_tween.tween_property(_root, "modulate:a", 1.0, OPEN_ANIM_SEC)
		_tween.tween_property(_card_frame, "scale", Vector2.ONE, OPEN_ANIM_SEC)
	else:
		_tween = create_tween()
		_tween.set_pause_mode(Tween.TWEEN_PAUSE_PROCESS)
		_tween.set_ignore_time_scale(true)
		_tween.set_parallel(true)
		_tween.set_trans(Tween.TRANS_CUBIC)
		_tween.set_ease(Tween.EASE_IN)
		_tween.tween_property(_root, "modulate:a", 0.0, CLOSE_ANIM_SEC)
		_tween.tween_property(_card_frame, "scale", Vector2(0.985, 0.985), CLOSE_ANIM_SEC)
		_tween.chain().tween_callback(func() -> void:
			if not _open and _root != null:
				_root.visible = false
		)
