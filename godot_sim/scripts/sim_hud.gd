class_name SimHUD
extends CanvasLayer
## Sleek AAA Firefighter FMA 09 Training HUD:
##   - Top-Left Live Tactical Telemetry (Mode, Speed MPH, Compass, Street, BOEC Fire Block, Nearest Hydrant)
##   - Active Dispatch Callout Banner + NFPA 1710 4:00 Countdown
##   - Context Prompts & Driver Cab Status Bar
##   - Toggleable Right Control Drawer (Time of Day slider, Weather, Mode/1P-3P/God Mode, Teleport 1-6, Cutaways & GIS Layers)

signal time_changed(hours: float)
signal auto_time_toggled(enabled: bool)
signal weather_selected(w_idx: int)
signal live_weather_toggled(enabled: bool)
signal live_weather_refresh_requested()
signal mode_action(action: String)
signal teleport_requested(idx: int)
signal layer_toggled(layer_key: String, visible: bool)

var telemetry_label: RichTextLabel
var dispatch_panel: PanelContainer
var dispatch_label: RichTextLabel
var prompt_label: Label
var controls_drawer: PanelContainer
var time_slider: HSlider
var time_readout: Label
var hud_root: Control
var crosshair: ColorRect

var _drawer_open: bool = true
var _syncing_slider: bool = false
var _layer_cbs: Dictionary = {}
var _live_weather_cb: CheckBox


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
	var pc := PanelContainer.new()
	pc.add_theme_stylebox_override("panel", _panel_style())
	pc.position = Vector2(14, 14)
	pc.custom_minimum_size = Vector2(360, 0)
	pc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(pc)

	telemetry_label = RichTextLabel.new()
	telemetry_label.bbcode_enabled = true
	telemetry_label.fit_content = true
	telemetry_label.scroll_active = false
	telemetry_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	telemetry_label.add_theme_font_size_override("normal_font_size", 13)
	pc.add_child(telemetry_label)


func _build_dispatch_banner() -> void:
	dispatch_panel = PanelContainer.new()
	dispatch_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.20, 0.04, 0.04, 0.86), Color(1.0, 0.30, 0.22, 0.65)))
	dispatch_panel.set_anchors_preset(Control.PRESET_TOP_WIDE)
	dispatch_panel.offset_left = 400
	dispatch_panel.offset_right = -320
	dispatch_panel.offset_top = 14
	dispatch_panel.offset_bottom = 86
	dispatch_panel.visible = false
	dispatch_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(dispatch_panel)

	dispatch_label = RichTextLabel.new()
	dispatch_label.bbcode_enabled = true
	dispatch_label.fit_content = true
	dispatch_label.scroll_active = false
	dispatch_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	dispatch_label.add_theme_font_size_override("normal_font_size", 14)
	dispatch_panel.add_child(dispatch_label)


func _build_bottom_prompt() -> void:
	var pc := PanelContainer.new()
	pc.add_theme_stylebox_override("panel", _panel_style(Color(0.05, 0.08, 0.12, 0.78)))
	pc.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	pc.offset_left = 20
	pc.offset_right = -20
	pc.offset_top = -54
	pc.offset_bottom = -12
	pc.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(pc)

	prompt_label = Label.new()
	prompt_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	prompt_label.add_theme_font_size_override("font_size", 13)
	prompt_label.add_theme_color_override("font_color", Color(0.92, 0.95, 0.99))
	prompt_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	pc.add_child(prompt_label)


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
	_add_section_header(vb, "SIMULATOR MODES (ESC=CURSOR, U=PANEL)")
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
	_add_btn(g1, "New Dispatch (N)", func(): mode_action.emit("dispatch"))
	_add_btn(g1, "MVC Crash (X)", func(): mode_action.emit("mvc_crash"))
	_add_btn(g1, "Reset / Unstuck (R)", func(): mode_action.emit("reset"))
	_add_btn(g1, "Flashlight (T)", func(): mode_action.emit("flashlight"))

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
	_drawer_open = not _drawer_open
	controls_drawer.visible = _drawer_open


func set_hud_visible(v: bool) -> void:
	hud_root.visible = v


func update_hud(info: Dictionary) -> void:
	var mode_str: String = info.get("mode", "FOOT 1P")
	var spd_mph: float = info.get("speed_mph", 0.0)
	var compass: String = info.get("compass", "N")
	var street: String = info.get("street", "SE Cesar E Chavez Blvd")
	var block: String = info.get("block", "0909")
	var hyd_m: float = info.get("hyd_m", 0.0)
	var hyd_ft := hyd_m * 3.28084
	var tod_s: String = info.get("time_str", "15:12")
	var wx_s: String = info.get("weather", "Clear")
	var siren_s: String = info.get("siren", "OFF")
	var alt_m: float = info.get("alt_m", 48.6)
	var fly_spd: float = info.get("fly_speed", 38.0)
	var fps_val: int = int(info.get("fps", 60))

	var txt := "[b][color=#ff5242]PORTLAND FIRE STATION 9 — FMA 09[/color][/b]  [color=#6ef2a8][b]%d FPS[/b][/color]\n" % fps_val
	txt += "[color=#82e8ff]%s[/color]  |  [b]%.0f MPH[/b]  |  HDG [b]%s[/b]  |  ALT %.0fm\n" % [mode_str, spd_mph, compass, alt_m]
	txt += "LOC: [b]%s[/b]\n" % street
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
	telemetry_label.text = txt

	_syncing_slider = true
	time_slider.value = float(info.get("time_f", 15.2))
	time_readout.text = tod_s
	_syncing_slider = false

	# Dispatch Banner
	var disp: Dictionary = info.get("dispatch", {})
	if disp.is_empty():
		dispatch_panel.visible = false
	else:
		dispatch_panel.visible = true
		var elap: float = float(disp["elapsed_sec"])
		var mins := int(elap) / 60
		var secs := int(elap) % 60
		var status := "[color=#4df29c][b]ON SCENE![/b][/color]" if disp["arrived"] else ("[color=#ffd04d]EN ROUTE — %.0fm[/color]" % float(disp["dist_m"]))
		var nfpa_col := "#4df29c" if elap <= 240.0 else "#ff453a"
		dispatch_label.text = "[center][b]ALARM DISPATCH:[/b] %s (%s)  —  %s\nNFPA 1710 CLOCK: [color=%s][b]%02d:%02d / 04:00[/b][/color]   (Optimal ETA: %.2f min)[/center]" % [
			disp["name"], disp["category"], status, nfpa_col, mins, secs, float(disp["eta_min"])
		]

	prompt_label.text = info.get("prompt", "")
	crosshair.visible = bool(info.get("show_crosshair", true))
