class_name SimHUD
extends CanvasLayer
## Sleek AAA Firefighter FMA 09 Training HUD:
##   - Top-Left Live Tactical Telemetry (Mode, Speed MPH, Compass, Street, BOEC Fire Block, Nearest Hydrant)
##   - Active Dispatch Callout Banner + NFPA 1710 4:00 Countdown
##   - Context Prompts & Driver Cab Status Bar
##   - Toggleable Right Control Drawer (Time of Day slider, Weather, Mode/1P-3P/God Mode, Teleport 1-6, Cutaways & GIS Layers)
##
## Two modes, and the drawer being open IS dev mode:
##   - GAME (default): compact telemetry + top-right status pill, drawer closed
##   - DEV  ([U] / set_dev_mode(true)): full telemetry + Testing & Dev drawer

signal time_changed(hours: float)
signal auto_time_toggled(enabled: bool)
signal weather_selected(w_idx: int)
signal live_weather_toggled(enabled: bool)
signal live_weather_refresh_requested()
signal mode_action(action: String)
signal teleport_requested(idx: int)
signal layer_toggled(layer_key: String, visible: bool)
signal dev_mode_changed(enabled: bool)

const NFPA_TRAVEL_SEC := 240.0    ## NFPA 1710 first-engine travel benchmark
const NFPA_LATE_SEC := 300.0      ## Past this the banner turns crimson
const COL_EMERALD := Color(0.30, 0.95, 0.61)
const COL_AMBER := Color(1.0, 0.76, 0.28)
const COL_CRIMSON := Color(1.0, 0.27, 0.23)
const SCBA_FULL_PSI := 4500.0
const SCBA_LOW_PCT := 33.0        ## Low-air alarm point
const TELEMETRY_MAX_WIDTH := 340.0
const BANNER_SIDE_MARGIN := 396.0 ## Clears the 14..354 px clamped telemetry card and the status pill / drawer

var telemetry_card: PanelContainer
var telemetry_label: RichTextLabel
var dispatch_panel: PanelContainer
var dispatch_label: RichTextLabel
var prompt_label: Label
var controls_drawer: PanelContainer
var time_slider: HSlider
var time_readout: Label
var hud_root: Control
var crosshair: ColorRect
var status_pill: PanelContainer

## False = clean Game Mode, true = Testing & Dev drawer open.
var dev_mode: bool = false:
	set(enabled):
		if enabled == dev_mode:
			return
		dev_mode = enabled
		_apply_hud_mode()
		dev_mode_changed.emit(enabled)

var _drawer_open: bool = false
var _syncing_slider: bool = false
var _layer_cbs: Dictionary = {}
var _live_weather_cb: CheckBox

var _dispatch_badge: Label
var _dispatch_style: StyleBoxFlat
var _dispatch_bar: ProgressBar
var _dispatch_bar_fill: StyleBoxFlat
var _dispatch_agencies: Label
var _pill_clock: Label
var _pill_speed: Label
var _pill_role: Label
var _pill_air: Label
var _pill_hint_label: Label
var _bottom_prompt_panel: PanelContainer
var _mobile_mode: bool = false
var _dispatch_banner_suppressed: bool = false
var _has_active_dispatch: bool = false
var _pill_state: Dictionary = {"time_str": "", "time_mode": "live", "role": "driver", "on_air": false, "air_pct": 100.0}


func _ready() -> void:
	hud_root = Control.new()
	hud_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	hud_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(hud_root)

	_build_crosshair()
	_build_telemetry_card()
	_build_dispatch_banner()
	_build_bottom_prompt()
	_build_controls_drawer()
	_build_status_pill()
	# main.gd's capture run hides the drawer directly, so follow its visibility rather than assume it.
	controls_drawer.visibility_changed.connect(func(): dev_mode = controls_drawer.visible)
	_apply_hud_mode()


func _panel_style(bg := Color(0.05, 0.08, 0.12, 0.80), border := Color(1.0, 1.0, 1.0, 0.16)) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(8)
	sb.set_content_margin_all(10)
	return sb


func _build_crosshair() -> void:
	crosshair = ColorRect.new()
	crosshair.color = Color(1.0, 1.0, 1.0, 0.65)
	crosshair.size = Vector2(4, 4)
	crosshair.set_anchors_preset(Control.PRESET_CENTER)
	crosshair.offset_left = -2; crosshair.offset_top = -2
	crosshair.offset_right = 2; crosshair.offset_bottom = 2
	crosshair.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(crosshair)


func _build_telemetry_card() -> void:
	telemetry_card = PanelContainer.new()
	telemetry_card.name = "TelemetryCard"
	telemetry_card.add_theme_stylebox_override("panel", _panel_style())
	telemetry_card.anchor_left = 0.0
	telemetry_card.anchor_right = 0.0
	telemetry_card.anchor_top = 0.0
	telemetry_card.anchor_bottom = 0.0
	telemetry_card.offset_left = 14.0
	telemetry_card.offset_top = 14.0
	telemetry_card.offset_right = 14.0 + TELEMETRY_MAX_WIDTH
	telemetry_card.custom_minimum_size = Vector2(TELEMETRY_MAX_WIDTH, 0.0)
	telemetry_card.clip_contents = true
	telemetry_card.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(telemetry_card)

	telemetry_label = RichTextLabel.new()
	telemetry_label.bbcode_enabled = true
	telemetry_label.fit_content = true
	telemetry_label.scroll_active = false
	telemetry_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	telemetry_label.clip_contents = true
	telemetry_label.custom_minimum_size = Vector2(TELEMETRY_MAX_WIDTH - 22.0, 0.0)
	telemetry_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	telemetry_label.add_theme_font_size_override("normal_font_size", 13)
	telemetry_label.add_theme_font_size_override("bold_font_size", 13)
	telemetry_card.add_child(telemetry_label)


func _build_dispatch_banner() -> void:
	dispatch_panel = PanelContainer.new()
	_dispatch_style = _panel_style(Color(0.07, 0.07, 0.10, 0.90), COL_EMERALD)
	_dispatch_style.border_width_left = 5
	_dispatch_style.set_content_margin_all(7)
	_dispatch_style.content_margin_left = 12
	dispatch_panel.add_theme_stylebox_override("panel", _dispatch_style)
	dispatch_panel.set_anchors_preset(Control.PRESET_TOP_WIDE)
	dispatch_panel.offset_left = BANNER_SIDE_MARGIN
	dispatch_panel.offset_right = -BANNER_SIDE_MARGIN
	dispatch_panel.offset_top = 14
	dispatch_panel.offset_bottom = 86
	dispatch_panel.visible = false
	dispatch_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(dispatch_panel)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	dispatch_panel.add_child(row)

	# Call type badge
	_dispatch_badge = _chip_label(row, 12, Color.WHITE)
	_dispatch_badge.add_theme_stylebox_override("normal", _chip_style(Color(0.76, 0.12, 0.10, 0.95)))
	_dispatch_badge.custom_minimum_size = Vector2(118, 0)
	_dispatch_badge.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_dispatch_badge.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_dispatch_badge.size_flags_vertical = Control.SIZE_SHRINK_CENTER

	var col := VBoxContainer.new()
	col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col.add_theme_constant_override("separation", 2)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(col)

	dispatch_label = RichTextLabel.new()
	dispatch_label.bbcode_enabled = true
	dispatch_label.fit_content = true
	dispatch_label.scroll_active = false
	dispatch_label.autowrap_mode = TextServer.AUTOWRAP_OFF
	dispatch_label.clip_contents = true
	dispatch_label.custom_minimum_size = Vector2(1, 0)
	dispatch_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	dispatch_label.add_theme_font_size_override("normal_font_size", 13)
	dispatch_label.add_theme_font_size_override("bold_font_size", 13)
	col.add_child(dispatch_label)

	# Travel clock bar, full at the 5:00 crimson line
	_dispatch_bar = ProgressBar.new()
	_dispatch_bar.max_value = NFPA_LATE_SEC
	_dispatch_bar.step = 0.0
	_dispatch_bar.show_percentage = false
	_dispatch_bar.custom_minimum_size = Vector2(0, 4)
	_dispatch_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var bar_bg := StyleBoxFlat.new()
	bar_bg.bg_color = Color(1.0, 1.0, 1.0, 0.12)
	bar_bg.set_corner_radius_all(2)
	_dispatch_bar_fill = bar_bg.duplicate()
	_dispatch_bar.add_theme_stylebox_override("background", bar_bg)
	_dispatch_bar.add_theme_stylebox_override("fill", _dispatch_bar_fill)
	_dispatch_bar.add_theme_font_size_override("font_size", 1)
	col.add_child(_dispatch_bar)

	_dispatch_agencies = _chip_label(col, 11, Color(0.72, 0.80, 0.90))
	_dispatch_agencies.clip_text = true
	_dispatch_agencies.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS


func _chip_style(bg: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.set_corner_radius_all(5)
	sb.content_margin_left = 8
	sb.content_margin_right = 8
	sb.content_margin_top = 2
	sb.content_margin_bottom = 2
	return sb


func _chip_label(parent: Node, font_size: int, col: Color) -> Label:
	var l := Label.new()
	l.add_theme_font_size_override("font_size", font_size)
	l.add_theme_color_override("font_color", col)
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(l)
	return l


func _build_status_pill() -> void:
	status_pill = PanelContainer.new()
	var sb := _panel_style(Color(0.05, 0.08, 0.12, 0.72))
	sb.set_corner_radius_all(12)
	sb.set_content_margin_all(8)
	status_pill.add_theme_stylebox_override("panel", sb)
	status_pill.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	status_pill.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	status_pill.offset_left = -14
	status_pill.offset_right = -14
	status_pill.offset_top = 14
	status_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(status_pill)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 3)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	status_pill.add_child(vb)
	var row := HBoxContainer.new()
	row.alignment = BoxContainer.ALIGNMENT_END
	row.add_theme_constant_override("separation", 6)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(row)

	_pill_clock = _chip_label(row, 15, Color.WHITE)
	_pill_speed = _chip_label(row, 11, COL_EMERALD)
	_pill_speed.add_theme_stylebox_override("normal", _chip_style(Color(1.0, 1.0, 1.0, 0.08)))
	_pill_role = _chip_label(row, 11, COL_AMBER)
	_pill_role.add_theme_stylebox_override("normal", _chip_style(Color(1.0, 1.0, 1.0, 0.08)))
	_pill_air = _chip_label(row, 11, COL_EMERALD)
	_pill_air.add_theme_stylebox_override("normal", _chip_style(Color(1.0, 1.0, 1.0, 0.08)))

	_pill_hint_label = _chip_label(vb, 10, Color(0.70, 0.77, 0.86, 0.85))
	_pill_hint_label.text = "[I] Gear  [N] Dispatch  [U] Dev"
	_pill_hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_pill_hint_label.visible = not _mobile_mode
	_refresh_status_pill()


func _build_bottom_prompt() -> void:
	_bottom_prompt_panel = PanelContainer.new()
	_bottom_prompt_panel.name = "BottomKeyboardHintBar"
	_bottom_prompt_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.05, 0.08, 0.12, 0.78)))
	_bottom_prompt_panel.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	_bottom_prompt_panel.offset_left = 20
	_bottom_prompt_panel.offset_right = -20
	_bottom_prompt_panel.offset_top = -54
	_bottom_prompt_panel.offset_bottom = -12
	_bottom_prompt_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_bottom_prompt_panel.visible = not _mobile_mode
	hud_root.add_child(_bottom_prompt_panel)

	prompt_label = Label.new()
	prompt_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	prompt_label.add_theme_font_size_override("font_size", 13)
	prompt_label.add_theme_color_override("font_color", Color(0.92, 0.95, 0.99))
	prompt_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_bottom_prompt_panel.add_child(prompt_label)


func _add_section_header(parent: VBoxContainer, txt: String) -> void:
	var l := Label.new()
	l.text = txt
	l.add_theme_font_size_override("font_size", 11)
	l.add_theme_color_override("font_color", Color(1.0, 0.45, 0.36))
	parent.add_child(l)


func _add_btn(parent: Node, txt: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.add_theme_font_size_override("font_size", 11)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.pressed.connect(cb)
	parent.add_child(b)
	return b


func _build_controls_drawer() -> void:
	controls_drawer = PanelContainer.new()
	controls_drawer.add_theme_stylebox_override("panel", _panel_style())
	controls_drawer.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	controls_drawer.offset_left = -296
	controls_drawer.offset_right = -14
	controls_drawer.offset_top = 14
	controls_drawer.offset_bottom = 785
	hud_root.add_child(controls_drawer)

	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	controls_drawer.add_child(scroll)

	var vb := VBoxContainer.new()
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_theme_constant_override("separation", 6)
	scroll.add_child(vb)

	# 1. Simulator Modes & Views
	_add_section_header(vb, "TESTING & DEV MODE (ESC=CURSOR, U=CLOSE)")
	var g1 := GridContainer.new()
	g1.columns = 2
	vb.add_child(g1)
	_add_btn(g1, "Drive Engine 9 (F)", func(): mode_action.emit("drive_toggle"))
	_add_btn(g1, "1P / 3P View (V)", func(): mode_action.emit("perspective"))
	_add_btn(g1, "Superman Fly (2xSpace)", func(): mode_action.emit("god_mode"))
	_add_btn(g1, "Bay 1 Door (G)", func(): mode_action.emit("bay_door"))
	_add_btn(g1, "Strobes (L)", func(): mode_action.emit("strobes"))
	_add_btn(g1, "Siren (H)", func(): mode_action.emit("siren"))
	_add_btn(g1, "Headlights (K)", func(): mode_action.emit("headlights"))
	_add_btn(g1, "MVC Crash (X)", func(): mode_action.emit("mvc_crash"))
	_add_btn(g1, "Reset / Unstuck (R)", func(): mode_action.emit("reset"))
	_add_btn(g1, "Flashlight (T)", func(): mode_action.emit("flashlight"))

	# 1B. V11 crew, gear & incident systems
	_add_section_header(vb, "DISPATCH, GEAR & PUMP")
	var g_v11 := GridContainer.new()
	g_v11.columns = 2
	vb.add_child(g_v11)
	_add_btn(g_v11, "BOEC Dispatch Menu (N)", func(): mode_action.emit("dispatch"))
	_add_btn(g_v11, "Gear & Role Menu (I)", func(): mode_action.emit("gear_menu"))
	_add_btn(g_v11, "Turnout Gear (B)", func(): mode_action.emit("turnout_toggle"))
	_add_btn(g_v11, "On Air / SCBA (O)", func(): mode_action.emit("scba_toggle"))
	_add_btn(g_v11, "Thermal Camera (T)", func(): mode_action.emit("tic_toggle"))
	_add_btn(g_v11, "Pump Panel (P)", func(): mode_action.emit("pump_panel"))
	_add_btn(g_v11, "12x Shift Clock", func(): mode_action.emit("shift_clock"))

	# 2. Time of Day & Lighting
	_add_section_header(vb, "TIME OF DAY & LIGHTING")
	var th := HBoxContainer.new()
	vb.add_child(th)
	time_readout = Label.new()
	time_readout.text = "15:12"
	time_readout.custom_minimum_size = Vector2(44, 0)
	time_readout.add_theme_font_size_override("font_size", 12)
	th.add_child(time_readout)

	time_slider = HSlider.new()
	time_slider.min_value = 0.0
	time_slider.max_value = 23.95
	time_slider.step = 0.05
	time_slider.value = 15.2
	time_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	time_slider.focus_mode = Control.FOCUS_NONE
	time_slider.value_changed.connect(func(v: float):
		if not _syncing_slider:
			time_changed.emit(v)
	)
	th.add_child(time_slider)

	var g_tod := GridContainer.new()
	g_tod.columns = 5
	vb.add_child(g_tod)
	_add_btn(g_tod, "Dawn", func(): time_changed.emit(6.5))
	_add_btn(g_tod, "Day", func(): time_changed.emit(14.5))
	_add_btn(g_tod, "Sun", func(): time_changed.emit(19.1))
	_add_btn(g_tod, "Twi", func(): time_changed.emit(20.1))
	_add_btn(g_tod, "Ngt", func(): time_changed.emit(22.8))

	var cb_cyc := CheckBox.new()
	cb_cyc.text = "Auto Day/Night Cycle"
	cb_cyc.add_theme_font_size_override("font_size", 11)
	cb_cyc.focus_mode = Control.FOCUS_NONE
	cb_cyc.toggled.connect(func(on: bool): auto_time_toggled.emit(on))
	vb.add_child(cb_cyc)

	# 3. Weather Controls
	_add_section_header(vb, "PORTLAND WEATHER")
	_live_weather_cb = CheckBox.new()
	_live_weather_cb.text = "Live PDX Weather (Auto 1h)"
	_live_weather_cb.button_pressed = true
	_live_weather_cb.add_theme_font_size_override("font_size", 11)
	_live_weather_cb.focus_mode = Control.FOCUS_NONE
	_live_weather_cb.toggled.connect(func(on: bool): live_weather_toggled.emit(on))
	vb.add_child(_live_weather_cb)
	_add_btn(vb, "Sync Now", func(): live_weather_refresh_requested.emit())

	var g_w := GridContainer.new()
	g_w.columns = 2
	vb.add_child(g_w)
	_add_btn(g_w, "Clear", func(): weather_selected.emit(0))
	_add_btn(g_w, "PNW Overcast", func(): weather_selected.emit(1))
	_add_btn(g_w, "PNW Rain", func(): weather_selected.emit(2))
	_add_btn(g_w, "Heavy Fog", func(): weather_selected.emit(3))

	# 4. Quick FMA 09 Fast-Travel Teleports (Keys 1-6!)
	_add_section_header(vb, "FMA 09 QUICK JUMP (KEYS 1-6)")
	var g_tp := GridContainer.new()
	g_tp.columns = 2
	vb.add_child(g_tp)
	_add_btn(g_tp, "1. Station 9 Bay", func(): teleport_requested.emit(1))
	_add_btn(g_tp, "2. Engine 9 Cab", func(): teleport_requested.emit(2))
	_add_btn(g_tp, "3. 1912 Belmont", func(): teleport_requested.emit(3))
	_add_btn(g_tp, "4. Laurelhurst", func(): teleport_requested.emit(4))
	_add_btn(g_tp, "5. Mt. Tabor", func(): teleport_requested.emit(5))
	_add_btn(g_tp, "6. Prov Hospital", func(): teleport_requested.emit(6))

	# 5. Architectural Cutaways & Firefighter Tactical GIS Layers!
	_add_section_header(vb, "CUTAWAYS & TACTICAL GIS")
	var layers := [
		["st9_roof", "Station 9 Roof (Solid)", true],
		["st9_f2", "Station 9 Floor 2", true],
		["bldg_roofs", "All Building Roofs (27,700)", true],
		["hydrants", "641 Curb Fire Hydrants", true],
		["water_mains", "10,290 Water Bureau Mains", false],
		["fma_bounds", "FMA 09 Boundary & Blocks", false],
		["isochrones", "NFPA 1710 Isochrones", false],
		["trees", "Urban Forest Canopy", true],
	]
	for item in layers:
		var cb := CheckBox.new()
		cb.text = item[1]
		cb.button_pressed = item[2]
		cb.add_theme_font_size_override("font_size", 11)
		cb.focus_mode = Control.FOCUS_NONE
		var key: String = item[0]
		cb.toggled.connect(func(v: bool): layer_toggled.emit(key, v))
		_layer_cbs[key] = cb
		vb.add_child(cb)


func sync_layer_checkbox(key: String, vis: bool) -> void:
	if _layer_cbs.has(key):
		(_layer_cbs[key] as CheckBox).set_pressed_no_signal(vis)


func sync_live_weather_checkbox(on: bool) -> void:
	if _live_weather_cb:
		_live_weather_cb.set_pressed_no_signal(on)


func toggle_drawer() -> void:
	set_dev_mode(not dev_mode)


func set_dev_mode(enabled: bool) -> void:
	dev_mode = enabled


func is_dev_mode() -> bool:
	return dev_mode


func _apply_hud_mode() -> void:
	_drawer_open = dev_mode
	if controls_drawer:
		controls_drawer.visible = dev_mode
	if status_pill:
		status_pill.visible = not dev_mode
	if _bottom_prompt_panel:
		_bottom_prompt_panel.visible = not _mobile_mode
	if _pill_hint_label:
		_pill_hint_label.visible = not _mobile_mode


## Hides desktop keyboard hint bar and top-right keybind hints while Mobile Touch Controls are active.
func set_mobile_mode(is_mobile: bool) -> void:
	_mobile_mode = is_mobile
	if _bottom_prompt_panel != null:
		_bottom_prompt_panel.visible = not _mobile_mode
	if _pill_hint_label != null:
		_pill_hint_label.visible = not _mobile_mode


func is_mobile_mode() -> bool:
	return _mobile_mode


## Suppresses the top-center dispatch banner while full-screen modals (e.g. BOEC CAD) are open.
func set_dispatch_banner_suppressed(suppressed: bool) -> void:
	_dispatch_banner_suppressed = suppressed
	if dispatch_panel != null:
		dispatch_panel.visible = _has_active_dispatch and not _dispatch_banner_suppressed


## Feeds the Game Mode status pill. Every key is optional; omitted keys keep their last value.
##   time_str: "15:12"   time_mode: "live" | "shift_12x" | "manual"   role: "driver" | "officer" | ...
##   on_air: bool        air_pct: 0..100  (or air_psi: 0..4500)
func update_game_status_pill(info: Dictionary) -> void:
	for key in ["time_str", "time_mode", "role", "on_air", "air_pct"]:
		if info.has(key):
			_pill_state[key] = info[key]
	if info.has("air_psi") and not info.has("air_pct"):
		_pill_state["air_pct"] = float(info["air_psi"]) / SCBA_FULL_PSI * 100.0
	_refresh_status_pill()


func _refresh_status_pill() -> void:
	if status_pill == null:
		return
	var clock_s := str(_pill_state["time_str"])
	_pill_clock.text = clock_s if clock_s != "" else "--:--"
	match str(_pill_state["time_mode"]).to_lower():
		"shift_12x":
			_pill_speed.text = "12× SHIFT"
			_pill_speed.add_theme_color_override("font_color", COL_AMBER)
		"manual":
			_pill_speed.text = "MANUAL"
			_pill_speed.add_theme_color_override("font_color", Color(0.72, 0.80, 0.90))
		_:
			_pill_speed.text = "LIVE"
			_pill_speed.add_theme_color_override("font_color", COL_EMERALD)
	_pill_role.text = str(_pill_state["role"]).to_upper().replace("_", " ")
	_pill_role.visible = _pill_role.text != ""
	_pill_air.visible = bool(_pill_state["on_air"])
	if _pill_air.visible:
		var pct := clampf(float(_pill_state["air_pct"]), 0.0, 100.0)
		_pill_air.text = "AIR %d%%" % roundi(pct)
		_pill_air.add_theme_color_override("font_color", COL_CRIMSON if pct <= SCBA_LOW_PCT else (COL_AMBER if pct <= 50.0 else COL_EMERALD))


## NFPA 1710 travel clock colour: emerald < 4:00, amber 4:00..5:00, crimson > 5:00.
static func nfpa_color(elapsed_sec: float) -> Color:
	if elapsed_sec < NFPA_TRAVEL_SEC:
		return COL_EMERALD
	return COL_AMBER if elapsed_sec <= NFPA_LATE_SEC else COL_CRIMSON


## The call's own "agencies" (Array or String) when it has them, else the usual response for its type.
func _agencies_for(disp: Dictionary, call_type: String) -> String:
	var given: Variant = disp.get("agencies", null)
	if given is Array or given is PackedStringArray:
		var names := PackedStringArray()
		for a in given:
			names.append(str(a))
		if not names.is_empty():
			return "  ·  ".join(names)
	elif given != null and str(given) != "":
		return str(given)
	var t := call_type.to_lower()
	if "gas" in t or "hazmat" in t or "fuel" in t:
		return "PF&R Engine 9  ·  PF&R HazMat  ·  NW Natural  ·  Portland Police"
	if "medical" in t or "ems" in t:
		return "PF&R Engine 9  ·  AMR Ambulance"
	return "PF&R Engine 9  ·  AMR Ambulance  ·  Portland Police"


func _update_dispatch_banner(disp: Dictionary) -> void:
	_has_active_dispatch = not disp.is_empty()
	if dispatch_panel != null:
		dispatch_panel.visible = _has_active_dispatch and not _dispatch_banner_suppressed
	if not _has_active_dispatch:
		return
	var elap := float(disp.get("elapsed_sec", 0.0))
	var col := nfpa_color(elap)
	var hex := col.to_html(false)
	var call_type := str(disp.get("call_type", disp.get("category", "ALARM")))
	# Street names and business names are data, so keep a stray "[" from being read as BBCode.
	var title := str(disp.get("name", "FMA 09")).replace("[", "[lb]")
	var address := str(disp.get("address", "")).replace("[", "[lb]")
	if address != "" and not (address in title) and not (address.to_lower() in title.to_lower()):
		title += "  [color=#b8cce6]%s[/color]" % address
	var status := "[color=#4df29c][b]ON SCENE[/b][/color]" if bool(disp.get("arrived", false)) else ("[color=#ffd04d][b]EN ROUTE[/b] %.0f m[/color]" % float(disp.get("dist_m", 0.0)))
	var eta_s := ""
	if disp.has("eta_min"):
		eta_s = "   Optimal ETA %.2f min" % float(disp["eta_min"])
	dispatch_label.text = "%s   [b]%s[/b]\nNFPA 1710  [color=#%s][b]%02d:%02d / 04:00[/b][/color]%s" % [
		status, title, hex, int(elap) / 60, int(elap) % 60, eta_s
	]
	_dispatch_badge.text = call_type.to_upper().replace("_", " ")
	_dispatch_agencies.text = _agencies_for(disp, call_type)
	_dispatch_bar.value = elap
	_dispatch_bar_fill.bg_color = col
	_dispatch_style.border_color = Color(col, 0.85)


func set_hud_visible(v: bool) -> void:
	hud_root.visible = v


static func _clip_text(txt: String, max_chars: int) -> String:
	var clean := txt.strip_edges().replace("[", "[lb]")
	if clean.length() <= max_chars:
		return clean
	return clean.substr(0, maxi(1, max_chars - 1)).strip_edges() + "…"


func update_hud(info: Dictionary) -> void:
	var mode_str: String = info.get("mode", "FOOT 1P")
	var spd_mph: float = info.get("speed_mph", 0.0)
	var compass: String = info.get("compass", "N")
	var street: String = info.get("street", "SE Cesar E Chavez Blvd")
	var street_dev := _clip_text(street, 34)
	var street_game := _clip_text(street, 26)
	var block: String = info.get("block", "0909")
	var hyd_m: float = info.get("hyd_m", 0.0)
	var hyd_ft := hyd_m * 3.28084
	var tod_s: String = info.get("time_str", "15:12")
	var wx_s: String = info.get("weather", "Clear")
	var siren_s: String = info.get("siren", "OFF")
	var alt_m: float = info.get("alt_m", 48.6)
	var fly_spd: float = info.get("fly_speed", 38.0)
	var fps_val: int = int(info.get("fps", 60))

	var txt := "[b][color=#ff5242]STATION 9 — FMA 09[/color][/b]  [color=#6ef2a8][b]%d FPS[/b][/color]\n" % fps_val
	txt += "[color=#82e8ff]%s[/color]  |  [b]%.0f MPH[/b]  |  HDG [b]%s[/b]  |  ALT %.0fm\n" % [mode_str, spd_mph, compass, alt_m]
	txt += "LOC: [b]%s[/b]\n" % street_dev
	txt += "BOEC BLOCK: [color=#ffd04d][b]%s[/b][/color]  |  HYDRANT: [color=#4df29c][b]%.0f ft (%.0fm)[/b][/color]\n" % [block, hyd_ft, hyd_m]
	txt += "TIME: [b]%s[/b] (%s)  |  SIREN: [b]%s[/b]" % [tod_s, wx_s, siren_s]
	if "SUPERMAN" in mode_str or "GOD" in mode_str:
		txt += "  |  FLY: %.0f m/s" % fly_spd
	var live_line: String = str(info.get("live_weather_line", ""))
	if not live_line.is_empty():
		if "[color=" in live_line:
			txt += "\n" + live_line
		else:
			txt += "\n[color=#82f2c8]%s[/color]" % live_line
	if not dev_mode:
		txt = "[b][color=#ff5242]STATION 9[/color]  %s[/b]\n" % street_game
		txt += "[color=#82e8ff]%s[/color]  |  [b]%.0f MPH[/b]  |  HDG [b]%s[/b]\n" % [mode_str, spd_mph, compass]
		txt += "BLOCK [color=#ffd04d][b]%s[/b][/color]  |  HYDRANT [color=#4df29c][b]%.0f ft[/b][/color]" % [block, hyd_ft]
		if siren_s != "OFF":
			txt += "  |  SIREN [b]%s[/b]" % siren_s
	telemetry_label.text = txt
	if telemetry_card != null:
		telemetry_card.offset_right = 14.0 + TELEMETRY_MAX_WIDTH
		if telemetry_card.size.x > TELEMETRY_MAX_WIDTH:
			telemetry_card.size.x = TELEMETRY_MAX_WIDTH
	if str(_pill_state["time_str"]) != tod_s:
		update_game_status_pill({"time_str": tod_s})

	_syncing_slider = true
	time_slider.value = float(info.get("time_f", 15.2))
	time_readout.text = tod_s
	_syncing_slider = false

	_update_dispatch_banner(info.get("dispatch", {}))

	prompt_label.text = info.get("prompt", "")
	crosshair.visible = bool(info.get("show_crosshair", true))
