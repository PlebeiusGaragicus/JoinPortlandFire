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
signal photo_mode_changed(active: bool)
signal photo_shutter_pressed()

const NFPA_TRAVEL_SEC := 240.0    ## NFPA 1710 first-engine travel benchmark
const NFPA_LATE_SEC := 300.0      ## Past this the banner turns crimson
const COL_EMERALD := Color(0.30, 0.95, 0.61)
const COL_AMBER := Color(1.0, 0.76, 0.28)
const COL_CRIMSON := Color(1.0, 0.27, 0.23)
const COL_CYAN := Color(0.24, 0.92, 1.0)
const PHOTO_MODE_BAR_TEXT := "PHOTO MODE [F9 Exit]  |  WASD + Space/Ctrl: Dolly  |  Mouse: Look (RMB: Orbit)  |  Q/E: Tilt  |  Scroll: FOV (28°–85°)  |  [P] Snap Shutter  |  [H] Hide Bar"
const SCBA_FULL_PSI := 4500.0
const SCBA_LOW_PCT := 33.0        ## Low-air alarm point
const ENGINE9_TANK_CAP_GAL := 500.0
const ENGINE9_NEAR_M := 12.0      ## Proximity radius for subtle Engine 9 tank/pump/suspension chip
const TELEMETRY_MAX_WIDTH := 328.0
const TOOL_CARD_WIDTH := 314.0
const STREET_ABBREVIATIONS := [
	["César E. Chávez", "Cesar Chavez"], ["Cesar E. Chavez", "Cesar Chavez"], ["Cesar E Chavez", "Cesar Chavez"],
	["Southeast ", "SE "], ["Northeast ", "NE "], ["Southwest ", "SW "], ["Northwest ", "NW "],
	["Boulevard", "Blvd"], ["Avenue", "Ave"], ["Street", "St"],
]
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
var _stats_street_label: Label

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

# V12 F9 Cinematic Photo Mode & Tactical Radio Subtitle Pill
var _photo_mode: bool = false
var _photo_bar_hidden: bool = false
var _photo_transitioning: bool = false
var _pre_photo_dev_mode: bool = false
var _photo_bar_panel: PanelContainer
var _photo_bar_label: Label
var _shutter_flash: ColorRect
var _shutter_flash_alpha: float = 0.0
var _photo_toast: Label
var _photo_toast_t: float = 0.0

# V12 smoke & heat edge vignette: one full-screen quad, hidden while the air is clear
const SMOKE_VIGNETTE_SHADER := """shader_type canvas_item;
uniform float obscure = 0.0;
uniform float thermal = 0.0;
void fragment() {
	vec2 q = (UV - 0.5) * 2.0;
	float edge = smoothstep(0.45, 1.35, length(q));
	float shimmer = 0.88 + 0.12 * sin(TIME * 2.3 + q.x * 3.0 + q.y * 2.0);
	float smoke = edge * obscure * 0.46;
	float heat = smoothstep(0.75, 1.40, length(q)) * thermal * 0.34 * shimmer;
	COLOR = vec4(mix(vec3(0.07, 0.065, 0.06), vec3(0.95, 0.30, 0.06), heat / max(smoke + heat, 0.001)), min(smoke + heat, 0.58));
}"""
var _smoke_rect: ColorRect
var _smoke_mat: ShaderMaterial

var _radio_sub_anchor: CenterContainer
var _radio_sub_panel: PanelContainer
var _radio_sub_style: StyleBoxFlat
var _radio_sub_badge: Label
var _radio_sub_badge_style: StyleBoxFlat
var _radio_sub_text: Label
var _radio_sub_timer: float = 0.0
var _radio_sub_duration: float = 4.5

# V13-B5 Animated Tactical Objective Checklist & Station 9 Scramble Turnout Timer
const CHECKLIST_WIDTH := 286.0
const CHECKLIST_FLASH_DUR := 0.65
var _checklist_panel: PanelContainer
var _checklist_style: StyleBoxFlat
var _checklist_count_label: Label
var _checklist_rows_box: VBoxContainer
var _objectives: Array[Dictionary] = []        # [{"id": String, "label": String, "done": bool}]
var _objective_rows: Array[Dictionary] = []    # [{"id", "row_panel", "row_style", "icon", "label", "done", "flash_t"}]
var _checklist_fade_t: float = 0.0

var _scramble_active: bool = false
var _scramble_elapsed_s: float = 0.0
var _scramble_target_s: float = 60.0
var _scramble_pulse_t: float = 0.0
var _pill_scramble_box: VBoxContainer
var _pill_scramble_label: Label
var _pill_scramble_style: StyleBoxFlat
var _pill_scramble_bar: ProgressBar
var _pill_scramble_bar_fill: StyleBoxFlat

# V15F Apple HDR/EDR 2D Glass Readability + Live SCBA/Breath-Rate/PASS & Roof-Sounding Status Pill
# V17 Battalion Chief Command-Board Polish: Stacked Zero-Overlap Roof Sounding / Structural Reserve Strip
# + Subtle Non-Intrusive Live ICS Strategy Chip (OFFENSIVE / TRANSITIONAL / DEFENSIVE) & Nozzle/Pump Flow Readout
var _scba_pass_stack: VBoxContainer
var _scba_pass_anchor: HBoxContainer
var _scba_pass_panel: PanelContainer
var _scba_pass_style: StyleBoxFlat
var _scba_pass_label: Label
var _roof_row: HBoxContainer
var _roof_panel: PanelContainer
var _roof_style: StyleBoxFlat
var _roof_label: Label
var _roof_reserve_bar: ProgressBar
var _roof_reserve_fill: StyleBoxFlat
var _tactical_ops_row: HBoxContainer
var _ics_panel: PanelContainer
var _ics_style: StyleBoxFlat
var _ics_label: Label
var _flow_panel: PanelContainer
var _flow_style: StyleBoxFlat
var _flow_label: Label
var _rig_panel: PanelContainer
var _rig_style: StyleBoxFlat
var _rig_label: Label
var _rig_tank_bar: ProgressBar
var _rig_tank_fill: StyleBoxFlat
var _scba_pass_state: Dictionary = {
	"on_air": false, "air_psi": SCBA_FULL_PSI, "breath_rate_bpm": 0.0, "exertion_01": 0.0,
	"pass_state": "OFF", "vibralert": false, "roof_sounding_text": "", "roof_sounding_severity": "",
	"structural_reserve_pct": -1.0,
}
var _scba_pass_flash_t: float = 0.0
var _roof_flash_t: float = 0.0
var _ics_strategy: String = ""
var _ics_override_active: bool = false
var _flow_gpm: float = 0.0
var _flow_psi: float = 0.0
var _flow_source: String = ""
var _flow_override_active: bool = false
var _rig_override_active: bool = false
var _rig_visible_state: bool = false
var _rig_tank_gal: float = ENGINE9_TANK_CAP_GAL
var _rig_tank_cap_gal: float = ENGINE9_TANK_CAP_GAL
var _rig_pump_engaged: bool = false
var _rig_pump_psi: float = 0.0
var _rig_hydrant_supply: bool = false
var _rig_driving: bool = false
var _rig_roll_deg: float = 0.0
var _rig_pitch_deg: float = 0.0
var _rig_slosh_pct: float = 0.0
var _rig_ride_lift_cm: float = 0.0
var _capture_mode: bool = false
var _quiet_ops_suppressed: bool = false
var _ops_poll_accum: float = 0.0
var _ops_siblings_checked: bool = false
var _sib_fire_engine: Node = null
var _sib_pump_panel: Node = null
var _sib_modular_hose: Node = null
var _sib_ic_orders: Node = null
var _sib_roof_sounding: Node = null
var _sib_engine9: Node = null
var _sib_player: Node = null


func _ready() -> void:
	var args: PackedStringArray = OS.get_cmdline_args() + OS.get_cmdline_user_args()
	_capture_mode = args.has("--capture-test")
	_build_smoke_vignette()      # first child, so it stays behind every card
	hud_root = Control.new()
	hud_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	hud_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(hud_root)

	_build_crosshair()
	_build_telemetry_card()
	_build_dispatch_banner()
	_build_radio_subtitle_pill()
	_build_bottom_prompt()
	_build_controls_drawer()
	_build_status_pill()
	_build_objective_checklist()
	_build_scba_pass_pill()
	_build_photo_mode_overlay()
	# main.gd's capture run hides the drawer directly, so follow its visibility rather than assume it.
	controls_drawer.visibility_changed.connect(func():
		if not _photo_mode and not _photo_transitioning:
			dev_mode = controls_drawer.visible
	)
	_apply_hud_mode()


func _process(delta: float) -> void:
	var dt := minf(delta, 0.1)
	if _radio_sub_timer > 0.0:
		_radio_sub_timer = maxf(0.0, _radio_sub_timer - dt)
		if _radio_sub_panel != null:
			if _radio_sub_timer <= 0.0 or _photo_mode or not hud_root.visible:
				_radio_sub_panel.visible = false
			else:
				var fade_out := clampf(_radio_sub_timer / 0.45, 0.0, 1.0)
				_radio_sub_panel.modulate.a = fade_out
	if _photo_toast_t > 0.0:
		_photo_toast_t = maxf(0.0, _photo_toast_t - dt)
		_photo_toast.modulate.a = clampf(_photo_toast_t / 0.4, 0.0, 1.0)
		_photo_toast.visible = _photo_toast_t > 0.0
	if _shutter_flash_alpha > 0.0 and _shutter_flash != null:
		_shutter_flash_alpha = maxf(0.0, _shutter_flash_alpha - dt * 4.5)
		_shutter_flash.color.a = _shutter_flash_alpha
		_shutter_flash.visible = _shutter_flash_alpha > 0.005
	_tick_objective_checklist(dt)
	_tick_scramble_timer(dt)
	_tick_scba_pass_pill(dt)
	_tick_tactical_ops_poll(dt)


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey):
		return
	var kev := event as InputEventKey
	if not kev.pressed or kev.echo:
		return
	if kev.keycode == KEY_F9:
		toggle_photo_mode()
		var vp := get_viewport()
		if vp != null:
			vp.set_input_as_handled()
	elif _photo_mode:
		if kev.keycode == KEY_H:
			set_photo_bar_hidden(not _photo_bar_hidden)
			var vp := get_viewport()
			if vp != null:
				vp.set_input_as_handled()
		elif kev.keycode == KEY_P:
			trigger_photo_shutter()
			var vp := get_viewport()
			if vp != null:
				vp.set_input_as_handled()


## V15F — Apple HDR/EDR 2D Glass Readability helper.
## project.godot has viewport/hdr_2d = true on macOS Metal Forward+, which blends 2D CanvasLayer
## alpha in linear space, making dark-glass StyleBoxFlat backgrounds (alpha ~0.60..0.70) look
## noticeably more translucent over bright streets or blazing HDR fire. Boost dark-glass alpha
## so cards stay crisp on HDR and unchanged on SDR/WebGL2 (where hdr_2d is false).
func _glass_alpha(sdr_alpha: float) -> float:
	var vp := get_viewport()
	if vp != null and vp.use_hdr_2d:
		return clampf(pow(sdr_alpha, 0.48), 0.78, 0.94)
	return sdr_alpha


func _panel_style(bg := Color(0.045, 0.055, 0.072, 0.76), border := Color(1.0, 1.0, 1.0, 0.14)) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(bg.r, bg.g, bg.b, _glass_alpha(bg.a))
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
	# V15 AAA Studio Top-Left Player Stats Card (matte obsidian-slate + 2px PF&R red left accent stripe)
	telemetry_card = PanelContainer.new()
	telemetry_card.name = "TelemetryCard"
	var tc_style := StyleBoxFlat.new()
	tc_style.bg_color = Color(0.045, 0.055, 0.072, _glass_alpha(0.76))
	tc_style.border_color = Color(1.0, 0.33, 0.24, 0.88)
	tc_style.border_width_left = 2
	tc_style.border_width_right = 0
	tc_style.border_width_top = 0
	tc_style.border_width_bottom = 0
	tc_style.set_corner_radius_all(8)
	tc_style.content_margin_left = 12
	tc_style.content_margin_right = 12
	tc_style.content_margin_top = 8
	tc_style.content_margin_bottom = 8
	telemetry_card.add_theme_stylebox_override("panel", tc_style)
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

	var vb := VBoxContainer.new()
	vb.name = "StatsVBox"
	vb.add_theme_constant_override("separation", 3)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	telemetry_card.add_child(vb)

	# Row 1: Bold Street / Location + right-aligned Clock + Role
	var row1 := HBoxContainer.new()
	row1.name = "StatsRow1"
	row1.add_theme_constant_override("separation", 8)
	row1.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(row1)

	_stats_street_label = Label.new()
	_stats_street_label.name = "StreetLabel"
	_stats_street_label.text = "STATION 9"
	_stats_street_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_stats_street_label.clip_text = true
	_stats_street_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_stats_street_label.add_theme_font_size_override("font_size", 13)
	_stats_street_label.add_theme_color_override("font_color", Color(0.96, 0.98, 1.0))
	_stats_street_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row1.add_child(_stats_street_label)

	_pill_clock = Label.new()
	_pill_clock.name = "ClockLabel"
	_pill_clock.text = "--:--"
	_pill_clock.add_theme_font_size_override("font_size", 13)
	_pill_clock.add_theme_color_override("font_color", Color(0.72, 0.80, 0.90))
	_pill_clock.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row1.add_child(_pill_clock)

	_pill_role = Label.new()
	_pill_role.name = "RoleLabel"
	_pill_role.text = ""
	_pill_role.add_theme_font_size_override("font_size", 11)
	_pill_role.add_theme_color_override("font_color", COL_AMBER)
	_pill_role.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row1.add_child(_pill_role)

	# Row 2: Mode · Speed · Heading · Hydrant (tight tabular line via RichTextLabel for BBCode colors)
	telemetry_label = RichTextLabel.new()
	telemetry_label.name = "TelemetryRow2"
	telemetry_label.bbcode_enabled = true
	telemetry_label.fit_content = true
	telemetry_label.scroll_active = false
	telemetry_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	telemetry_label.clip_contents = true
	telemetry_label.custom_minimum_size = Vector2(TELEMETRY_MAX_WIDTH - 26.0, 0.0)
	telemetry_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	telemetry_label.add_theme_font_size_override("normal_font_size", 12)
	telemetry_label.add_theme_font_size_override("bold_font_size", 12)
	vb.add_child(telemetry_label)

	# Row 3: Whisper-quiet 11px key hint
	_pill_hint_label = Label.new()
	_pill_hint_label.name = "HintLabel"
	_pill_hint_label.text = "[?] Controls  ·  [I] Gear  ·  [N] Dispatch"
	_pill_hint_label.add_theme_font_size_override("font_size", 11)
	_pill_hint_label.add_theme_color_override("font_color", Color(0.54, 0.60, 0.70, 0.88))
	_pill_hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_pill_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_pill_hint_label)

	# Hidden legacy pill labels kept for API compatibility with update_game_status_pill()
	_pill_speed = Label.new()
	_pill_speed.visible = false
	_pill_speed.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_pill_speed)

	_pill_air = Label.new()
	_pill_air.visible = false
	_pill_air.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_pill_air)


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
	# V15 AAA HUD redesign: top-right corner is now owned by the Tactical Minimap Radar.
	# status_pill stays as an invisible stub so existing API / visibility_changed consumers
	# keep working; clock/role/speed/air labels now live inside the top-left stats card,
	# and the Station 9 Scramble Turnout countdown lives as a self-contained panel pinned
	# directly below the stats card (x=[14..342], y=~116 when active).
	status_pill = PanelContainer.new()
	status_pill.name = "TopRightStatusPill_Deprecated"
	status_pill.anchor_left = 0.0
	status_pill.anchor_right = 0.0
	status_pill.anchor_top = 0.0
	status_pill.anchor_bottom = 0.0
	status_pill.visible = false
	status_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(status_pill)

	# V13-B5 Live Station 9 Scramble Turnout Countdown — standalone pill below top-left stats card
	var scramble_panel := PanelContainer.new()
	scramble_panel.name = "ScrambleTurnoutPanel"
	var scr_style := _panel_style(Color(0.045, 0.055, 0.072, 0.78), Color(COL_EMERALD.r, COL_EMERALD.g, COL_EMERALD.b, 0.60))
	scr_style.border_width_left = 3
	scr_style.border_width_right = 0
	scr_style.border_width_top = 0
	scr_style.border_width_bottom = 0
	scr_style.set_corner_radius_all(6)
	scr_style.content_margin_left = 10
	scr_style.content_margin_right = 10
	scr_style.content_margin_top = 4
	scr_style.content_margin_bottom = 5
	scramble_panel.add_theme_stylebox_override("panel", scr_style)
	scramble_panel.anchor_left = 0.0
	scramble_panel.anchor_right = 0.0
	scramble_panel.anchor_top = 0.0
	scramble_panel.anchor_bottom = 0.0
	scramble_panel.offset_left = 14.0
	scramble_panel.offset_right = 14.0 + TELEMETRY_MAX_WIDTH
	scramble_panel.offset_top = 380.0
	scramble_panel.custom_minimum_size = Vector2(TELEMETRY_MAX_WIDTH, 0.0)
	scramble_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	scramble_panel.visible = false
	hud_root.add_child(scramble_panel)

	_pill_scramble_box = VBoxContainer.new()
	_pill_scramble_box.name = "ScrambleTurnoutBox"
	_pill_scramble_box.add_theme_constant_override("separation", 3)
	_pill_scramble_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pill_scramble_box.visible = false
	scramble_panel.add_child(_pill_scramble_box)
	_pill_scramble_box.set_meta("host_panel", scramble_panel)

	_pill_scramble_style = _chip_style(Color(0.08, 0.24, 0.16, 0.92))
	_pill_scramble_label = _chip_label(_pill_scramble_box, 11, COL_EMERALD)
	_pill_scramble_label.add_theme_stylebox_override("normal", _pill_scramble_style)
	_pill_scramble_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_pill_scramble_label.text = "TURNOUT 01:00"

	_pill_scramble_bar = ProgressBar.new()
	_pill_scramble_bar.max_value = 60.0
	_pill_scramble_bar.value = 60.0
	_pill_scramble_bar.step = 0.0
	_pill_scramble_bar.show_percentage = false
	_pill_scramble_bar.custom_minimum_size = Vector2(0.0, 3.0)
	_pill_scramble_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sbar_bg := StyleBoxFlat.new()
	sbar_bg.bg_color = Color(1.0, 1.0, 1.0, 0.12)
	sbar_bg.set_corner_radius_all(2)
	_pill_scramble_bar_fill = sbar_bg.duplicate()
	_pill_scramble_bar_fill.bg_color = COL_EMERALD
	_pill_scramble_bar.add_theme_stylebox_override("background", sbar_bg)
	_pill_scramble_bar.add_theme_stylebox_override("fill", _pill_scramble_bar_fill)
	_pill_scramble_bar.add_theme_font_size_override("font_size", 1)
	_pill_scramble_box.add_child(_pill_scramble_bar)

	_refresh_status_pill()


func _build_objective_checklist() -> void:
	# V15 AAA HUD redesign: Objective Checklist is now pinned TOP-LEFT below the
	# top-left Tool / Hydrant card at x=[14..300], y=[216..~370]. The ENTIRE right
	# column (y=[290..586]) is now reserved for ReadingSmokeSizeUpHUD [F4] and the
	# FLIR K65 TIC PIP (y=[598..852]), matching AAA studio spatial composition.
	_checklist_panel = PanelContainer.new()
	_checklist_panel.name = "IncidentObjectiveChecklist"
	_checklist_style = _panel_style(Color(0.045, 0.055, 0.072, 0.78), Color(1.0, 0.76, 0.28, 0.34))
	_checklist_style.border_width_left = 3
	_checklist_style.border_width_right = 0
	_checklist_style.border_width_top = 0
	_checklist_style.border_width_bottom = 0
	_checklist_style.set_corner_radius_all(8)
	_checklist_style.content_margin_left = 10
	_checklist_style.content_margin_right = 10
	_checklist_style.content_margin_top = 8
	_checklist_style.content_margin_bottom = 8
	_checklist_panel.add_theme_stylebox_override("panel", _checklist_style)
	_checklist_panel.anchor_left = 0.0
	_checklist_panel.anchor_right = 0.0
	_checklist_panel.anchor_top = 0.0
	_checklist_panel.anchor_bottom = 0.0
	_checklist_panel.offset_left = 14.0
	_checklist_panel.offset_right = 14.0 + CHECKLIST_WIDTH
	_checklist_panel.offset_top = 216.0
	_checklist_panel.custom_minimum_size = Vector2(CHECKLIST_WIDTH, 0.0)
	_checklist_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_checklist_panel.visible = false
	hud_root.add_child(_checklist_panel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 5)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_checklist_panel.add_child(vb)

	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 6)
	hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(hdr)

	var title := _chip_label(hdr, 10, Color(1.0, 0.78, 0.34, 0.94))
	title.text = "INCIDENT OBJECTIVES"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL

	_checklist_count_label = _chip_label(hdr, 10, COL_AMBER)
	_checklist_count_label.text = "0/0"
	_checklist_count_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT

	var div := ColorRect.new()
	div.color = Color(1.0, 1.0, 1.0, 0.11)
	div.custom_minimum_size = Vector2(0.0, 1.0)
	div.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(div)

	_checklist_rows_box = VBoxContainer.new()
	_checklist_rows_box.add_theme_constant_override("separation", 3)
	_checklist_rows_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_checklist_rows_box)


func _build_bottom_prompt() -> void:
	# V15 AAA HUD redesign: the sprawling bottom keybind wall is REMOVED permanently.
	# This becomes a transient single-line interaction prompt pill (e.g. "[E] Climb Ladder",
	# "[E] Open Bay L1") that appears ONLY when a short "[KEY] Action" hint is provided,
	# clamped to y=[-48..-16] at screen-bottom-center.
	var anchor := CenterContainer.new()
	anchor.name = "TransientInteractionPromptAnchor"
	anchor.anchor_left = 0.0
	anchor.anchor_right = 1.0
	anchor.anchor_top = 1.0
	anchor.anchor_bottom = 1.0
	anchor.offset_left = 20.0
	anchor.offset_right = -20.0
	anchor.offset_top = -48.0
	anchor.offset_bottom = -16.0
	anchor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(anchor)

	_bottom_prompt_panel = PanelContainer.new()
	_bottom_prompt_panel.name = "TransientInteractionPrompt"
	var pill_sb := _panel_style(Color(0.045, 0.055, 0.072, 0.88), Color(1.0, 0.78, 0.28, 0.72))
	pill_sb.border_width_left = 3
	pill_sb.border_width_right = 0
	pill_sb.border_width_top = 0
	pill_sb.border_width_bottom = 0
	pill_sb.set_corner_radius_all(10)
	pill_sb.content_margin_left = 16
	pill_sb.content_margin_right = 18
	pill_sb.content_margin_top = 6
	pill_sb.content_margin_bottom = 6
	_bottom_prompt_panel.add_theme_stylebox_override("panel", pill_sb)
	_bottom_prompt_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_bottom_prompt_panel.visible = false
	anchor.add_child(_bottom_prompt_panel)

	prompt_label = Label.new()
	prompt_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	prompt_label.add_theme_font_size_override("font_size", 13)
	prompt_label.add_theme_color_override("font_color", Color(0.94, 0.97, 1.0))
	prompt_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_bottom_prompt_panel.add_child(prompt_label)


func _build_radio_subtitle_pill() -> void:
	_radio_sub_anchor = CenterContainer.new()
	_radio_sub_anchor.name = "TacticalRadioSubtitleAnchor"
	_radio_sub_anchor.anchor_left = 0.0
	_radio_sub_anchor.anchor_right = 1.0
	_radio_sub_anchor.anchor_top = 0.0
	_radio_sub_anchor.anchor_bottom = 0.0
	_radio_sub_anchor.offset_left = BANNER_SIDE_MARGIN
	_radio_sub_anchor.offset_right = -BANNER_SIDE_MARGIN
	_radio_sub_anchor.offset_top = 92.0
	_radio_sub_anchor.offset_bottom = 144.0
	_radio_sub_anchor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(_radio_sub_anchor)

	_radio_sub_style = _panel_style(Color(0.04, 0.07, 0.11, 0.88), Color(0.24, 0.92, 1.0, 0.78))
	_radio_sub_style.border_width_left = 4
	_radio_sub_style.set_corner_radius_all(8)
	_radio_sub_style.content_margin_left = 10
	_radio_sub_style.content_margin_right = 12
	_radio_sub_style.content_margin_top = 6
	_radio_sub_style.content_margin_bottom = 6

	_radio_sub_panel = PanelContainer.new()
	_radio_sub_panel.name = "TacticalRadioSubtitlePill"
	_radio_sub_panel.add_theme_stylebox_override("panel", _radio_sub_style)
	_radio_sub_panel.visible = false
	_radio_sub_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_radio_sub_anchor.add_child(_radio_sub_panel)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 9)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_radio_sub_panel.add_child(row)

	_radio_sub_badge_style = _chip_style(Color(0.08, 0.28, 0.36, 0.95))
	_radio_sub_badge = _chip_label(row, 11, COL_CYAN)
	_radio_sub_badge.add_theme_stylebox_override("normal", _radio_sub_badge_style)
	_radio_sub_badge.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_radio_sub_badge.text = "BOEC"

	_radio_sub_text = _chip_label(row, 12, Color(0.95, 0.97, 1.0))
	_radio_sub_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_radio_sub_text.custom_minimum_size = Vector2(220.0, 0.0)
	_radio_sub_text.size_flags_vertical = Control.SIZE_SHRINK_CENTER


func _build_photo_mode_overlay() -> void:
	_shutter_flash = ColorRect.new()
	_shutter_flash.name = "PhotoShutterFlash"
	_shutter_flash.set_anchors_preset(Control.PRESET_FULL_RECT)
	_shutter_flash.color = Color(1.0, 1.0, 1.0, 0.0)
	_shutter_flash.visible = false
	_shutter_flash.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(_shutter_flash)

	var bar_anchor := CenterContainer.new()
	bar_anchor.name = "PhotoModeBarAnchor"
	bar_anchor.anchor_left = 0.0
	bar_anchor.anchor_right = 1.0
	bar_anchor.anchor_top = 1.0
	bar_anchor.anchor_bottom = 1.0
	bar_anchor.offset_left = 20.0
	bar_anchor.offset_right = -20.0
	bar_anchor.offset_top = -50.0
	bar_anchor.offset_bottom = -14.0
	bar_anchor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(bar_anchor)

	var sb := _panel_style(Color(0.03, 0.05, 0.08, 0.68), Color(0.32, 0.90, 1.0, 0.34))
	sb.set_corner_radius_all(14)
	sb.content_margin_left = 18
	sb.content_margin_right = 18
	sb.content_margin_top = 7
	sb.content_margin_bottom = 7

	_photo_bar_panel = PanelContainer.new()
	_photo_bar_panel.name = "PhotoModeCinematicBar"
	_photo_bar_panel.add_theme_stylebox_override("panel", sb)
	_photo_bar_panel.visible = false
	_photo_bar_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bar_anchor.add_child(_photo_bar_panel)

	_photo_bar_label = Label.new()
	_photo_bar_label.text = PHOTO_MODE_BAR_TEXT
	_photo_bar_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_photo_bar_label.add_theme_font_size_override("font_size", 12)
	_photo_bar_label.add_theme_color_override("font_color", Color(0.92, 0.96, 1.0, 0.94))
	_photo_bar_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_photo_bar_panel.add_child(_photo_bar_label)

	_photo_toast = Label.new()
	_photo_toast.name = "PhotoSavedToast"
	_photo_toast.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	_photo_toast.offset_top = -92.0
	_photo_toast.offset_bottom = -60.0
	_photo_toast.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_photo_toast.add_theme_font_size_override("font_size", 16)
	_photo_toast.add_theme_color_override("font_color", COL_EMERALD)
	_photo_toast.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.85))
	_photo_toast.add_theme_constant_override("outline_size", 6)
	_photo_toast.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_photo_toast.visible = false
	hud_root.add_child(_photo_toast)


func _build_smoke_vignette() -> void:
	var sh := Shader.new()
	sh.code = SMOKE_VIGNETTE_SHADER
	_smoke_mat = ShaderMaterial.new()
	_smoke_mat.shader = sh
	_smoke_rect = ColorRect.new()
	_smoke_rect.name = "SmokeHeatVignette"
	_smoke_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_smoke_rect.material = _smoke_mat
	_smoke_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_smoke_rect.visible = false
	add_child(_smoke_rect)


## Translucent smoke (grey) and heat (amber) at the screen edges, both 0..1. Hidden in Photo Mode.
func set_smoke_heat_feedback(obscure: float, thermal: float) -> void:
	if _smoke_rect == null:
		return
	var o := clampf(obscure, 0.0, 1.0)
	var t := clampf(thermal, 0.0, 1.0)
	_smoke_rect.visible = (o > 0.01 or t > 0.01) and not _photo_mode
	if _smoke_rect.visible:
		_smoke_mat.set_shader_parameter("obscure", o)
		_smoke_mat.set_shader_parameter("thermal", t)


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
	_add_btn(g_v11, "On-Air SCBA Mask (O)", func(): mode_action.emit("scba_toggle"))
	_add_btn(g_v11, "MAYDAY Radio (M)", func(): mode_action.emit("mayday"))
	_add_btn(g_v11, "PASS Panic (Shift+M)", func(): mode_action.emit("pass_panic"))
	_add_btn(g_v11, "Minimap Radar (F3)", func(): mode_action.emit("minimap_radar"))
	_add_btn(g_v11, "Chief Reading Smoke (F4)", func(): mode_action.emit("reading_smoke"))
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
	if _photo_mode:
		_apply_photo_mode_visibility()
		return
	if telemetry_card:
		telemetry_card.visible = true
	if controls_drawer:
		controls_drawer.visible = dev_mode
	if status_pill:
		# V15: status_pill is the deprecated top-right pill — kept as an invisible stub.
		status_pill.visible = false
	if _bottom_prompt_panel:
		# Transient interaction prompt shows only on demand via update_hud().
		# Never force it visible here or the old keybar wall returns.
		pass
	if _pill_hint_label:
		# Top-left whisper hint stays visible on desktop and hides cleanly on mobile touch.
		_pill_hint_label.visible = not _mobile_mode
	if dispatch_panel:
		dispatch_panel.visible = _has_active_dispatch and not _dispatch_banner_suppressed
	if _photo_bar_panel:
		_photo_bar_panel.visible = false
	_sync_radio_subtitle_visibility()
	_sync_objective_checklist_visibility()
	_refresh_scba_pass_pill()
	_refresh_tactical_ops_chips()


func _apply_photo_mode_visibility() -> void:
	_photo_transitioning = true
	if _smoke_rect:
		_smoke_rect.visible = false
	if telemetry_card:
		telemetry_card.visible = false
	if dispatch_panel:
		dispatch_panel.visible = false
	if controls_drawer:
		controls_drawer.visible = false
	if status_pill:
		status_pill.visible = false
	if _checklist_panel:
		_checklist_panel.visible = false
	if _bottom_prompt_panel:
		_bottom_prompt_panel.visible = false
	if _pill_scramble_box != null and _pill_scramble_box.has_meta("host_panel"):
		var host: PanelContainer = _pill_scramble_box.get_meta("host_panel")
		if host != null and is_instance_valid(host):
			host.visible = false
	if crosshair:
		crosshair.visible = false
	if _radio_sub_panel:
		_radio_sub_panel.visible = false
	if _scba_pass_panel:
		_scba_pass_panel.visible = false
	if _roof_panel:
		_roof_panel.visible = false
	if _ics_panel:
		_ics_panel.visible = false
	if _flow_panel:
		_flow_panel.visible = false
	if _rig_panel:
		_rig_panel.visible = false
	if _photo_bar_panel:
		_photo_bar_panel.visible = _photo_mode and not _photo_bar_hidden
	_photo_transitioning = false


func toggle_photo_mode() -> bool:
	set_photo_mode(not _photo_mode)
	return _photo_mode


func set_photo_mode(active: bool) -> void:
	if active == _photo_mode:
		return
	if active:
		_pre_photo_dev_mode = dev_mode
		_photo_mode = true
		_photo_bar_hidden = false
		_apply_photo_mode_visibility()
	else:
		_photo_mode = false
		_photo_bar_hidden = false
		hide_photo_toast()
		_photo_transitioning = true
		dev_mode = _pre_photo_dev_mode
		_apply_hud_mode()
		_photo_transitioning = false
	photo_mode_changed.emit(_photo_mode)


func is_photo_mode() -> bool:
	return _photo_mode


func set_photo_bar_hidden(hidden: bool) -> void:
	_photo_bar_hidden = hidden
	if _photo_bar_panel != null:
		_photo_bar_panel.visible = _photo_mode and not _photo_bar_hidden


func is_photo_bar_hidden() -> bool:
	return _photo_bar_hidden


## Only announces the press. Whoever grabs the frame calls flash_shutter() afterwards, or the flash would be in the photo.
func trigger_photo_shutter() -> void:
	photo_shutter_pressed.emit()


func flash_shutter() -> void:
	if _shutter_flash != null:
		_shutter_flash_alpha = 0.72
		_shutter_flash.color.a = _shutter_flash_alpha
		_shutter_flash.visible = true


## The normal toasts sit on the minimap HUD, which Photo Mode hides.
func show_photo_toast(msg: String, duration: float = 2.8) -> void:
	_photo_toast.text = msg
	_photo_toast.modulate.a = 1.0
	_photo_toast.visible = true
	_photo_toast_t = duration


## Clears everything Photo Mode draws over the picture, so a grabbed frame is clean.
func hide_photo_toast() -> void:
	_photo_toast_t = 0.0
	if _photo_toast != null:
		_photo_toast.visible = false
	_shutter_flash_alpha = 0.0
	if _shutter_flash != null:
		_shutter_flash.visible = false


## Displays a compact, unobtrusive PF&R tactical radio subtitle pill with gold/cyan channel badge.
## Automatically hides cleanly when F9 Photo Mode is active or F1 hides the HUD.
func show_radio_subtitle(speaker: String, text: String, duration: float = 4.5) -> void:
	var clean_txt := text.strip_edges()
	if clean_txt.is_empty():
		clear_radio_subtitle()
		return
	var clean_spk := speaker.strip_edges().to_upper()
	if clean_spk.is_empty():
		clean_spk = "BOEC"
	_radio_sub_duration = maxf(0.5, duration)
	_radio_sub_timer = _radio_sub_duration

	if _radio_sub_badge != null and _radio_sub_badge_style != null and _radio_sub_style != null:
		_radio_sub_badge.text = clean_spk
		var accent := COL_CYAN
		var badge_bg := Color(0.07, 0.25, 0.34, 0.95)
		if "CHIEF" in clean_spk or "C4" in clean_spk or "OFFICER" in clean_spk or "LINDHOLM" in clean_spk or "E9" in clean_spk:
			accent = COL_AMBER
			badge_bg = Color(0.32, 0.21, 0.05, 0.95)
		elif "AMR" in clean_spk or "MEDIC" in clean_spk:
			accent = COL_EMERALD
			badge_bg = Color(0.06, 0.28, 0.20, 0.95)
		_radio_sub_badge.add_theme_color_override("font_color", accent)
		_radio_sub_badge_style.bg_color = badge_bg
		_radio_sub_style.border_color = Color(accent, 0.80)

	if _radio_sub_text != null:
		var clipped := clean_txt if clean_txt.length() <= 140 else (clean_txt.substr(0, 139).strip_edges() + "…")
		_radio_sub_text.text = clipped
	if _radio_sub_panel != null:
		_radio_sub_panel.modulate.a = 1.0
	_sync_radio_subtitle_visibility()


func clear_radio_subtitle() -> void:
	_radio_sub_timer = 0.0
	if _radio_sub_panel != null:
		_radio_sub_panel.visible = false
	if _capture_mode:
		_quiet_ops_suppressed = true
		_refresh_tactical_ops_chips()


func is_radio_subtitle_visible() -> bool:
	return _radio_sub_panel != null and _radio_sub_panel.visible and hud_root != null and hud_root.visible


func _sync_radio_subtitle_visibility() -> void:
	if _radio_sub_anchor != null:
		var top_y := 92.0 if (_has_active_dispatch and not _dispatch_banner_suppressed) else 16.0
		_radio_sub_anchor.offset_top = top_y
		_radio_sub_anchor.offset_bottom = top_y + 52.0
	if _radio_sub_panel != null:
		_radio_sub_panel.visible = (_radio_sub_timer > 0.0) and (not _photo_mode) and (hud_root == null or hud_root.visible)


## Hides desktop whisper-quiet top-left key hint while Mobile Touch Controls are active.
## The transient interaction prompt pill auto-manages visibility via update_hud().
func set_mobile_mode(is_mobile: bool) -> void:
	_mobile_mode = is_mobile
	if _pill_hint_label != null:
		_pill_hint_label.visible = not _mobile_mode


func is_mobile_mode() -> bool:
	return _mobile_mode


## Suppresses the top-center dispatch banner while full-screen modals (e.g. BOEC CAD) are open.
func set_dispatch_banner_suppressed(suppressed: bool) -> void:
	_dispatch_banner_suppressed = suppressed
	if dispatch_panel != null:
		dispatch_panel.visible = _has_active_dispatch and (not _dispatch_banner_suppressed) and (not _photo_mode)
	_sync_radio_subtitle_visibility()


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
	# V15: Clock / Role / Speed live inside the top-left Player Stats card now.
	# Air status is rendered authoritatively by the bottom-center SCBA pill; the
	# legacy _pill_air label is kept hidden for API compatibility.
	if _pill_clock == null:
		return
	var clock_s := str(_pill_state["time_str"])
	_pill_clock.text = clock_s if clock_s != "" else "--:--"
	if _pill_speed != null:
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
	if _pill_role != null:
		_pill_role.text = str(_pill_state["role"]).to_upper().replace("_", " ")
		_pill_role.visible = _pill_role.text != ""
	if _pill_air != null:
		# Hidden: SCBA pill owns on-air display; keep field for API compat.
		_pill_air.visible = false
		if bool(_pill_state["on_air"]):
			var pct := clampf(float(_pill_state["air_pct"]), 0.0, 100.0)
			_pill_air.text = "AIR %d%%" % roundi(pct)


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
		dispatch_panel.visible = _has_active_dispatch and (not _dispatch_banner_suppressed) and (not _photo_mode)
	_sync_radio_subtitle_visibility()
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
	_sync_radio_subtitle_visibility()
	_sync_objective_checklist_visibility()
	_refresh_scba_pass_pill()
	_refresh_tactical_ops_chips()


# =============================================================================
# V13-B5 ANIMATED TACTICAL OBJECTIVE CHECKLIST & SCRAMBLE TURNOUT TIMER
# =============================================================================

## Populates or updates the right-side Incident Objective Checklist.
## Each entry supports {"id": String, "label": String, "done": bool}.
## Automatically hides when idle/empty, in Photo Mode, when F1 hides HUD, or when Dev Drawer is open.
func set_objectives(items: Array) -> void:
	var prev_done: Dictionary = {}
	for existing in _objectives:
		prev_done[str(existing.get("id", ""))] = bool(existing.get("done", false))
	var was_empty := _objectives.is_empty()

	var cleaned: Array[Dictionary] = []
	for i in range(items.size()):
		var raw: Variant = items[i]
		if not (raw is Dictionary):
			continue
		var d := raw as Dictionary
		var oid := str(d.get("id", str(i))).strip_edges()
		if oid.is_empty():
			oid = str(i)
		var lbl := str(d.get("label", d.get("text", d.get("title", "")))).strip_edges()
		if lbl.is_empty():
			continue
		var is_done := bool(d.get("done", d.get("completed", false)))
		cleaned.append({
			"id": oid,
			"label": lbl,
			"done": is_done,
			"_just_done": is_done and prev_done.has(oid) and not bool(prev_done[oid]),
		})

	_objectives = cleaned
	if was_empty and not _objectives.is_empty():
		_checklist_fade_t = 0.25
		if _checklist_panel != null:
			_checklist_panel.modulate.a = _checklist_fade_t
	_rebuild_objective_rows()
	_sync_objective_checklist_visibility()


## Marks a single objective done by id and triggers the emerald completion pop/flash highlight.
func mark_objective_done(id: String) -> void:
	var target_id := id.strip_edges()
	if target_id.is_empty():
		return
	var changed := false
	for i in range(_objectives.size()):
		if str(_objectives[i].get("id", "")) == target_id:
			if not bool(_objectives[i].get("done", false)):
				_objectives[i]["done"] = true
				changed = true
				if i < _objective_rows.size():
					_apply_objective_row_state(_objective_rows[i], true, true)
			break
	if changed:
		_refresh_checklist_header()


## Live re-label of one checklist row ("Primary Search (1/2)") without touching its done state.
func set_objective_label(id: String, label: String) -> void:
	var clean := label.strip_edges()
	if clean.is_empty():
		return
	for i in range(_objectives.size()):
		if str(_objectives[i].get("id", "")) != id:
			continue
		if str(_objectives[i].get("label", "")) == clean:
			return
		_objectives[i]["label"] = clean
		if i < _objective_rows.size():
			var lbl := _objective_rows[i].get("label") as Label
			if lbl != null:
				lbl.text = _clip_text(clean, 34)
		return


## Clears all objectives and auto-hides the checklist.
func clear_objectives() -> void:
	_objectives.clear()
	_objective_rows.clear()
	if _checklist_rows_box != null:
		for child in _checklist_rows_box.get_children():
			_checklist_rows_box.remove_child(child)
			child.queue_free()
	_sync_objective_checklist_visibility()


func get_objectives() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for item in _objectives:
		out.append({
			"id": str(item.get("id", "")),
			"label": str(item.get("label", "")),
			"done": bool(item.get("done", false)),
		})
	return out


func is_checklist_visible() -> bool:
	return _checklist_panel != null and _checklist_panel.visible and hud_root != null and hud_root.visible


## Shows or hides a live turnout scramble countdown inside the top-right Status Pill when toned at Station 9.
func set_scramble_timer(active: bool, elapsed_s: float, target_s: float = 60.0) -> void:
	_scramble_active = active
	var elap := maxf(0.0, elapsed_s) if is_finite(elapsed_s) else 0.0
	var targ := maxf(1.0, target_s) if is_finite(target_s) else 60.0
	_scramble_elapsed_s = elap
	_scramble_target_s = targ
	if _pill_scramble_box == null:
		return
	_pill_scramble_box.visible = active
	if active:
		var remaining := targ - elap
		var col := COL_EMERALD
		var bg := Color(0.07, 0.24, 0.16, 0.92)
		if remaining <= 0.0:
			var over := int(ceil(absf(remaining)))
			_pill_scramble_label.text = "TURNOUT +%d:%02d" % [over / 60, over % 60]
			col = COL_CRIMSON
			bg = Color(0.36, 0.07, 0.07, 0.95)
		else:
			var rem_i := int(ceil(remaining))
			_pill_scramble_label.text = "TURNOUT %d:%02d" % [rem_i / 60, rem_i % 60]
			if remaining <= 10.0:
				col = COL_CRIMSON
				bg = Color(0.34, 0.08, 0.07, 0.95)
			elif remaining <= 25.0:
				col = COL_AMBER
				bg = Color(0.30, 0.20, 0.05, 0.94)
		_pill_scramble_label.add_theme_color_override("font_color", col)
		_pill_scramble_style.bg_color = bg
		_pill_scramble_bar.max_value = targ
		_pill_scramble_bar.value = clampf(remaining, 0.0, targ)
		_pill_scramble_bar_fill.bg_color = col
	_sync_checklist_position()


func is_scramble_timer_active() -> bool:
	return _scramble_active and _pill_scramble_box != null and _pill_scramble_box.visible


func get_scramble_text() -> String:
	return _pill_scramble_label.text if _pill_scramble_label != null else ""


func _rebuild_objective_rows() -> void:
	_objective_rows.clear()
	if _checklist_rows_box == null:
		return
	for child in _checklist_rows_box.get_children():
		_checklist_rows_box.remove_child(child)
		child.queue_free()
	for item in _objectives:
		var is_done := bool(item.get("done", false))
		var just_done := bool(item.get("_just_done", false))

		var row_style := StyleBoxFlat.new()
		row_style.bg_color = Color(0.0, 0.0, 0.0, 0.0)
		row_style.set_corner_radius_all(5)
		row_style.content_margin_left = 4
		row_style.content_margin_right = 4
		row_style.content_margin_top = 2
		row_style.content_margin_bottom = 2

		var row_panel := PanelContainer.new()
		row_panel.add_theme_stylebox_override("panel", row_style)
		row_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
		_checklist_rows_box.add_child(row_panel)

		var hb := HBoxContainer.new()
		hb.add_theme_constant_override("separation", 6)
		hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
		row_panel.add_child(hb)

		var icon := Label.new()
		icon.custom_minimum_size = Vector2(16.0, 18.0)
		icon.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		icon.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
		icon.pivot_offset = Vector2(8.0, 9.0)
		icon.add_theme_font_size_override("font_size", 13)
		icon.mouse_filter = Control.MOUSE_FILTER_IGNORE
		hb.add_child(icon)

		var lbl := Label.new()
		lbl.text = _clip_text(str(item.get("label", "")), 34)
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		lbl.add_theme_font_size_override("font_size", 12)
		lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
		hb.add_child(lbl)

		var rec := {
			"id": str(item.get("id", "")),
			"row_panel": row_panel,
			"row_style": row_style,
			"icon": icon,
			"label": lbl,
			"done": is_done,
			"flash_t": 0.0,
		}
		_apply_objective_row_state(rec, is_done, just_done)
		_objective_rows.append(rec)
	_refresh_checklist_header()


func _apply_objective_row_state(rec: Dictionary, is_done: bool, trigger_flash: bool) -> void:
	rec["done"] = is_done
	var icon := rec["icon"] as Label
	var lbl := rec["label"] as Label
	var row_style := rec["row_style"] as StyleBoxFlat
	if is_done:
		icon.text = "✓"
		icon.add_theme_color_override("font_color", COL_EMERALD)
		lbl.add_theme_color_override("font_color", Color(0.66, 0.94, 0.78, 0.86))
		row_style.bg_color = Color(0.14, 0.56, 0.34, 0.16)
		if trigger_flash:
			rec["flash_t"] = 1.0
			icon.scale = Vector2(1.38, 1.38)
			row_style.bg_color = Color(0.22, 0.92, 0.54, 0.40)
	else:
		icon.text = "○"
		icon.scale = Vector2.ONE
		icon.add_theme_color_override("font_color", COL_AMBER)
		lbl.add_theme_color_override("font_color", Color(0.94, 0.96, 1.0, 0.96))
		row_style.bg_color = Color(0.0, 0.0, 0.0, 0.0)
		rec["flash_t"] = 0.0


func _refresh_checklist_header() -> void:
	if _checklist_count_label == null or _checklist_style == null:
		return
	var total := _objectives.size()
	var done_count := 0
	for item in _objectives:
		if bool(item.get("done", false)):
			done_count += 1
	_checklist_count_label.text = "%d/%d" % [done_count, total]
	var all_done := total > 0 and done_count == total
	_checklist_count_label.add_theme_color_override("font_color", COL_EMERALD if all_done else COL_AMBER)
	_checklist_style.border_color = Color(COL_EMERALD, 0.62) if all_done else Color(COL_AMBER, 0.38)


func _sync_checklist_position() -> void:
	# V15: Objectives now live TOP-LEFT below the Tool/Hydrant card at y=216+.
	# When the Scramble Turnout strip is active (station only), shift objectives down
	# cleanly so the pill never overlaps the top-left stack.
	if _checklist_panel == null:
		return
	var top_y := 248.0 if _scramble_active else 216.0
	_checklist_panel.anchor_left = 0.0
	_checklist_panel.anchor_right = 0.0
	_checklist_panel.anchor_top = 0.0
	_checklist_panel.anchor_bottom = 0.0
	_checklist_panel.offset_left = 14.0
	_checklist_panel.offset_right = 14.0 + CHECKLIST_WIDTH
	_checklist_panel.offset_top = top_y
	# Keep the standalone Scramble Turnout pill tucked directly above objectives.
	if _pill_scramble_box != null and _pill_scramble_box.has_meta("host_panel"):
		var host: PanelContainer = _pill_scramble_box.get_meta("host_panel")
		if host != null and is_instance_valid(host):
			host.offset_left = 14.0
			host.offset_right = 14.0 + TELEMETRY_MAX_WIDTH
			host.offset_top = 212.0
			host.visible = _scramble_active


func _sync_objective_checklist_visibility() -> void:
	if _checklist_panel == null:
		return
	var drawer_open := dev_mode or (controls_drawer != null and controls_drawer.visible)
	var show := (not _objectives.is_empty()) and (not _photo_mode) and (not drawer_open) and (hud_root == null or hud_root.visible)
	_checklist_panel.visible = show
	if show:
		_sync_checklist_position()


func _tick_objective_checklist(dt: float) -> void:
	if _checklist_panel == null or not _checklist_panel.visible:
		return
	if _checklist_fade_t < 1.0:
		_checklist_fade_t = minf(1.0, _checklist_fade_t + dt * 5.0)
		_checklist_panel.modulate.a = _checklist_fade_t
	_sync_checklist_position()
	for rec in _objective_rows:
		var ft := float(rec.get("flash_t", 0.0))
		if ft <= 0.0:
			continue
		ft = maxf(0.0, ft - dt / CHECKLIST_FLASH_DUR)
		rec["flash_t"] = ft
		var icon := rec["icon"] as Label
		var row_style := rec["row_style"] as StyleBoxFlat
		var pop := 1.0 + 0.40 * sin(ft * PI)
		icon.scale = Vector2(pop, pop) if ft > 0.0 else Vector2.ONE
		row_style.bg_color = Color(0.18, 0.85, 0.48, lerpf(0.16, 0.42, ft))


func _tick_scramble_timer(dt: float) -> void:
	if not _scramble_active or _pill_scramble_label == null or not _pill_scramble_box.visible:
		return
	var remaining := _scramble_target_s - _scramble_elapsed_s
	if remaining <= 10.0:
		_scramble_pulse_t += dt
		var pulse := 0.72 + 0.28 * sin(_scramble_pulse_t * 9.0)
		_pill_scramble_label.modulate = Color(1.0, pulse, pulse, 1.0)
	else:
		_scramble_pulse_t = 0.0
		_pill_scramble_label.modulate = Color.WHITE


# =============================================================================
# V15F / V17 LIVE SCBA / BREATH-RATE / PASS / ROOF-SOUNDING & ICS OPS STRIP
# Bottom-center vertical stack cleanly clear of the bottom-right [F8] Service
# Record badge (offset_right = -340), the bottom transient [E] prompt (y=-48..-16),
# the top-right radar / Reading Smoke / FLIR TIC column, and left cards!
#   Row 1 (top):    Roof Sounding & Structural Reserve Strip (SOLID / SPONGY / CRITICAL)
#   Row 2 (middle): Live ICS Strategy Chip (OFFENSIVE / TRANSITIONAL / DEFENSIVE) + Nozzle/Pump Flow
#   Row 3 (bottom): SCBA PSI / Breath-Rate / PASS Status Strip
# =============================================================================

func _build_scba_pass_pill() -> void:
	_scba_pass_stack = VBoxContainer.new()
	_scba_pass_stack.name = "BottomCenterTacticalStack"
	_scba_pass_stack.anchor_left = 0.0
	_scba_pass_stack.anchor_right = 1.0
	_scba_pass_stack.anchor_top = 1.0
	_scba_pass_stack.anchor_bottom = 1.0
	_scba_pass_stack.grow_vertical = Control.GROW_DIRECTION_BEGIN
	_scba_pass_stack.offset_left = 340.0
	_scba_pass_stack.offset_right = -340.0
	_scba_pass_stack.offset_top = -148.0
	_scba_pass_stack.offset_bottom = -54.0
	_scba_pass_stack.alignment = BoxContainer.ALIGNMENT_END
	_scba_pass_stack.add_theme_constant_override("separation", 5)
	_scba_pass_stack.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hud_root.add_child(_scba_pass_stack)

	# Row 1: Dedicated Roof Sounding & Structural Reserve Strip (zero horizontal overlap w/ SCBA or [F8] badge!)
	_roof_row = HBoxContainer.new()
	_roof_row.name = "RoofSoundingRow"
	_roof_row.alignment = BoxContainer.ALIGNMENT_CENTER
	_roof_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_pass_stack.add_child(_roof_row)

	_roof_style = _panel_style(Color(0.05, 0.16, 0.10, 0.86), Color(0.30, 0.95, 0.61, 0.72))
	_roof_style.border_width_left = 4
	_roof_style.set_corner_radius_all(8)
	_roof_style.content_margin_left = 12
	_roof_style.content_margin_right = 12
	_roof_style.content_margin_top = 4
	_roof_style.content_margin_bottom = 4

	_roof_panel = PanelContainer.new()
	_roof_panel.name = "RoofSoundingStrip"
	_roof_panel.add_theme_stylebox_override("panel", _roof_style)
	_roof_panel.visible = false
	_roof_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_roof_row.add_child(_roof_panel)

	var roof_hb := HBoxContainer.new()
	roof_hb.add_theme_constant_override("separation", 10)
	roof_hb.alignment = BoxContainer.ALIGNMENT_CENTER
	roof_hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_roof_panel.add_child(roof_hb)

	_roof_label = Label.new()
	_roof_label.text = ""
	_roof_label.add_theme_font_size_override("font_size", 12)
	_roof_label.add_theme_color_override("font_color", Color(0.90, 0.99, 0.94))
	_roof_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.75))
	_roof_label.add_theme_constant_override("outline_size", 3)
	_roof_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	roof_hb.add_child(_roof_label)

	_roof_reserve_bar = ProgressBar.new()
	_roof_reserve_bar.name = "StructuralReserveBar"
	_roof_reserve_bar.max_value = 100.0
	_roof_reserve_bar.value = 100.0
	_roof_reserve_bar.step = 0.0
	_roof_reserve_bar.show_percentage = false
	_roof_reserve_bar.custom_minimum_size = Vector2(64.0, 5.0)
	_roof_reserve_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_roof_reserve_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_roof_reserve_bar.visible = false
	var rbar_bg := StyleBoxFlat.new()
	rbar_bg.bg_color = Color(1.0, 1.0, 1.0, 0.14)
	rbar_bg.set_corner_radius_all(2)
	_roof_reserve_fill = rbar_bg.duplicate()
	_roof_reserve_fill.bg_color = COL_EMERALD
	_roof_reserve_bar.add_theme_stylebox_override("background", rbar_bg)
	_roof_reserve_bar.add_theme_stylebox_override("fill", _roof_reserve_fill)
	_roof_reserve_bar.add_theme_font_size_override("font_size", 1)
	roof_hb.add_child(_roof_reserve_bar)

	# Row 2: Subtle Live ICS Strategy Chip & Nozzle/Pump Flow Readout (hidden when idle / Photo Mode / quiet HUD)
	_tactical_ops_row = HBoxContainer.new()
	_tactical_ops_row.name = "LiveIcsFlowRow"
	_tactical_ops_row.alignment = BoxContainer.ALIGNMENT_CENTER
	_tactical_ops_row.add_theme_constant_override("separation", 7)
	_tactical_ops_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_pass_stack.add_child(_tactical_ops_row)

	_ics_style = _panel_style(Color(0.045, 0.055, 0.072, 0.80), Color(0.30, 0.95, 0.61, 0.68))
	_ics_style.border_width_left = 3
	_ics_style.set_corner_radius_all(7)
	_ics_style.content_margin_left = 10
	_ics_style.content_margin_right = 10
	_ics_style.content_margin_top = 3
	_ics_style.content_margin_bottom = 3

	_ics_panel = PanelContainer.new()
	_ics_panel.name = "LiveIcsStrategyChip"
	_ics_panel.add_theme_stylebox_override("panel", _ics_style)
	_ics_panel.visible = false
	_ics_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tactical_ops_row.add_child(_ics_panel)

	_ics_label = Label.new()
	_ics_label.text = "ICS · OFFENSIVE"
	_ics_label.add_theme_font_size_override("font_size", 11)
	_ics_label.add_theme_color_override("font_color", COL_EMERALD)
	_ics_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.65))
	_ics_label.add_theme_constant_override("outline_size", 2)
	_ics_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_ics_panel.add_child(_ics_label)

	_flow_style = _panel_style(Color(0.045, 0.055, 0.072, 0.80), Color(0.24, 0.92, 1.0, 0.62))
	_flow_style.border_width_left = 3
	_flow_style.set_corner_radius_all(7)
	_flow_style.content_margin_left = 10
	_flow_style.content_margin_right = 10
	_flow_style.content_margin_top = 3
	_flow_style.content_margin_bottom = 3

	_flow_panel = PanelContainer.new()
	_flow_panel.name = "LiveNozzlePumpFlowChip"
	_flow_panel.add_theme_stylebox_override("panel", _flow_style)
	_flow_panel.visible = false
	_flow_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tactical_ops_row.add_child(_flow_panel)

	_flow_label = Label.new()
	_flow_label.text = "FLOW 0 GPM"
	_flow_label.add_theme_font_size_override("font_size", 11)
	_flow_label.add_theme_color_override("font_color", COL_CYAN)
	_flow_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.65))
	_flow_label.add_theme_constant_override("outline_size", 2)
	_flow_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_flow_panel.add_child(_flow_label)

	# Subtle optional Engine 9 Tank-Water (500 GAL) & Suspension/Pump Status chip (only when inside/near E9!)
	_rig_style = _panel_style(Color(0.045, 0.055, 0.072, 0.78), Color(0.24, 0.92, 1.0, 0.58))
	_rig_style.border_width_left = 3
	_rig_style.set_corner_radius_all(7)
	_rig_style.content_margin_left = 10
	_rig_style.content_margin_right = 10
	_rig_style.content_margin_top = 3
	_rig_style.content_margin_bottom = 3

	_rig_panel = PanelContainer.new()
	_rig_panel.name = "Engine9RigStatusChip"
	_rig_panel.add_theme_stylebox_override("panel", _rig_style)
	_rig_panel.visible = false
	_rig_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tactical_ops_row.add_child(_rig_panel)

	var rig_hb := HBoxContainer.new()
	rig_hb.add_theme_constant_override("separation", 8)
	rig_hb.alignment = BoxContainer.ALIGNMENT_CENTER
	rig_hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_rig_panel.add_child(rig_hb)

	_rig_label = Label.new()
	_rig_label.text = "E9 TANK 100% (500 GAL)"
	_rig_label.add_theme_font_size_override("font_size", 11)
	_rig_label.add_theme_color_override("font_color", Color(0.88, 0.96, 1.0))
	_rig_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.65))
	_rig_label.add_theme_constant_override("outline_size", 2)
	_rig_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	rig_hb.add_child(_rig_label)

	_rig_tank_bar = ProgressBar.new()
	_rig_tank_bar.name = "Engine9TankBar"
	_rig_tank_bar.max_value = 100.0
	_rig_tank_bar.value = 100.0
	_rig_tank_bar.step = 0.0
	_rig_tank_bar.show_percentage = false
	_rig_tank_bar.custom_minimum_size = Vector2(44.0, 4.0)
	_rig_tank_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_rig_tank_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var tbar_bg := StyleBoxFlat.new()
	tbar_bg.bg_color = Color(1.0, 1.0, 1.0, 0.14)
	tbar_bg.set_corner_radius_all(2)
	_rig_tank_fill = tbar_bg.duplicate()
	_rig_tank_fill.bg_color = COL_CYAN
	_rig_tank_bar.add_theme_stylebox_override("background", tbar_bg)
	_rig_tank_bar.add_theme_stylebox_override("fill", _rig_tank_fill)
	_rig_tank_bar.add_theme_font_size_override("font_size", 1)
	rig_hb.add_child(_rig_tank_bar)

	# Row 3: SCBA PSI / Breath-Rate / PASS Status Strip (kept under _scba_pass_anchor for compatibility)
	_scba_pass_anchor = HBoxContainer.new()
	_scba_pass_anchor.name = "ScbaPassRoofSoundingStrip"
	_scba_pass_anchor.alignment = BoxContainer.ALIGNMENT_CENTER
	_scba_pass_anchor.add_theme_constant_override("separation", 8)
	_scba_pass_anchor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_pass_stack.add_child(_scba_pass_anchor)

	_scba_pass_style = _panel_style(Color(0.05, 0.08, 0.12, 0.82), Color(0.30, 0.95, 0.61, 0.62))
	_scba_pass_style.border_width_left = 4
	_scba_pass_style.set_corner_radius_all(8)
	_scba_pass_style.content_margin_left = 12
	_scba_pass_style.content_margin_right = 12
	_scba_pass_style.content_margin_top = 4
	_scba_pass_style.content_margin_bottom = 4

	_scba_pass_panel = PanelContainer.new()
	_scba_pass_panel.name = "ScbaPassStatusPill"
	_scba_pass_panel.add_theme_stylebox_override("panel", _scba_pass_style)
	_scba_pass_panel.visible = false
	_scba_pass_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_pass_anchor.add_child(_scba_pass_panel)

	_scba_pass_label = Label.new()
	_scba_pass_label.text = "SCBA 4,500 PSI • 14 BR/MIN • PASS: ARMED"
	_scba_pass_label.add_theme_font_size_override("font_size", 12)
	_scba_pass_label.add_theme_color_override("font_color", Color(0.94, 0.98, 1.0))
	_scba_pass_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.70))
	_scba_pass_label.add_theme_constant_override("outline_size", 3)
	_scba_pass_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_pass_panel.add_child(_scba_pass_label)


## V15F — Feeds the bottom-center SCBA / Breath-Rate / PASS / Roof-Sounding status strip.
## All keys optional; omitted keys keep their last value.
##   on_air (bool), air_psi (float 0..4500), breath_rate_bpm (float), exertion_01 (float 0..1),
##   pass_state (String: "OFF" | "ARMED" | "PRE_ALARM" | "FULL_ALARM"), vibralert (bool),
##   roof_sounding_text (String; "" hides the strip), roof_sounding_severity (String: "" | "solid" | "spongy" | "critical"),
##   structural_reserve_pct (float 0..100; <0 hides bar).
func update_scba_pass_status(info: Dictionary) -> void:
	for key in ["on_air", "air_psi", "breath_rate_bpm", "exertion_01", "pass_state", "vibralert", "roof_sounding_text", "roof_sounding_severity", "structural_reserve_pct"]:
		if info.has(key):
			_scba_pass_state[key] = info[key]
	if info.has("ics_strategy"):
		set_ics_strategy(str(info["ics_strategy"]))
	if info.has("flow_gpm"):
		set_nozzle_pump_flow(float(info["flow_gpm"]), float(info.get("pump_psi", 0.0)), str(info.get("flow_source", "")))
	_refresh_scba_pass_pill()


## Compatibility alias preserved for external callers invoking set_scba_pass_state().
func set_scba_pass_state(info: Dictionary) -> void:
	update_scba_pass_status(info)


## Sets the Roof Sounding & Structural Reserve Strip cleanly ("solid" | "spongy" | "critical" | "" to hide).
func set_roof_sounding_status(verdict: String, reserve_pct: float = -1.0, custom_text: String = "") -> void:
	var sev := verdict.strip_edges().to_lower()
	var txt := custom_text.strip_edges()
	if txt.is_empty() and not sev.is_empty():
		match sev:
			"critical", "evacuate", "collapse":
				sev = "critical"
				txt = "CRITICAL — EVACUATE COLLAPSE ZONE"
			"spongy", "warning", "weak":
				sev = "spongy"
				txt = "ROOF DECK: SPONGY"
			_:
				sev = "solid"
				txt = "ROOF DECK: SOLID"
	_scba_pass_state["roof_sounding_text"] = txt
	_scba_pass_state["roof_sounding_severity"] = sev
	_scba_pass_state["structural_reserve_pct"] = reserve_pct
	_refresh_scba_pass_pill()


## Sets the subtle Live ICS Strategy chip ("OFFENSIVE" | "TRANSITIONAL" | "DEFENSIVE" | "" to hide).
func set_ics_strategy(strategy: String) -> void:
	var norm := strategy.strip_edges().to_upper()
	if norm.is_empty():
		_ics_strategy = ""
		_ics_override_active = false
	elif norm in ["OFFENSIVE", "TRANSITIONAL", "DEFENSIVE"]:
		_ics_strategy = norm
		_ics_override_active = true
		_quiet_ops_suppressed = false
	else:
		_ics_strategy = norm
		_ics_override_active = true
		_quiet_ops_suppressed = false
	_refresh_tactical_ops_chips()


## Sets the subtle Live Nozzle / Pump Flow chip (flow_gpm <= 0.5 hides it cleanly).
func set_nozzle_pump_flow(flow_gpm: float, pump_psi: float = 0.0, source: String = "") -> void:
	if flow_gpm <= 0.5:
		_flow_gpm = 0.0
		_flow_psi = 0.0
		_flow_source = ""
		_flow_override_active = false
	else:
		_flow_gpm = flow_gpm
		_flow_psi = maxf(0.0, pump_psi)
		_flow_source = source.strip_edges().to_upper()
		_flow_override_active = true
		_quiet_ops_suppressed = false
	_refresh_tactical_ops_chips()


## Sets the subtle optional Engine 9 Tank-Water % (500 GAL) & Suspension/Pump status chip.
## Pass {"visible": false} or call clear_engine9_status() to hide and resume auto-proximity sensing.
func set_engine9_status(info: Dictionary) -> void:
	if info.is_empty() or (info.has("visible") and not bool(info["visible"])):
		clear_engine9_status()
		return
	_rig_override_active = true
	_rig_visible_state = true
	_quiet_ops_suppressed = false
	if info.has("tank_cap_gal"):
		_rig_tank_cap_gal = maxf(1.0, float(info["tank_cap_gal"]))
	if info.has("tank_gal"):
		_rig_tank_gal = clampf(float(info["tank_gal"]), 0.0, _rig_tank_cap_gal)
	if info.has("pump_engaged"):
		_rig_pump_engaged = bool(info["pump_engaged"])
	if info.has("pump_psi"):
		_rig_pump_psi = maxf(0.0, float(info["pump_psi"]))
	if info.has("hydrant_supply"):
		_rig_hydrant_supply = bool(info["hydrant_supply"])
	if info.has("driving"):
		_rig_driving = bool(info["driving"])
	if info.has("roll_deg"):
		_rig_roll_deg = float(info["roll_deg"])
	if info.has("pitch_deg"):
		_rig_pitch_deg = float(info["pitch_deg"])
	if info.has("slosh_pct"):
		_rig_slosh_pct = clampf(float(info["slosh_pct"]), 0.0, 100.0)
	if info.has("static_ride_lift_m"):
		_rig_ride_lift_cm = float(info["static_ride_lift_m"]) * 100.0
	_refresh_tactical_ops_chips()


func clear_engine9_status() -> void:
	_rig_override_active = false
	_rig_visible_state = false
	_refresh_tactical_ops_chips()


func is_engine9_status_visible() -> bool:
	return _rig_panel != null and _rig_panel.visible and (hud_root == null or hud_root.visible)


## Combined updater for Live ICS Strategy, Nozzle/Pump Flow, Roof Sounding & optional Engine 9 Rig Status.
func update_tactical_ops(info: Dictionary) -> void:
	if info.has("ics_strategy"):
		set_ics_strategy(str(info["ics_strategy"]))
	if info.has("flow_gpm"):
		set_nozzle_pump_flow(float(info["flow_gpm"]), float(info.get("pump_psi", 0.0)), str(info.get("flow_source", "")))
	if info.has("engine9_status") and info["engine9_status"] is Dictionary:
		set_engine9_status(info["engine9_status"] as Dictionary)
	if info.has("roof_sounding_text") or info.has("roof_sounding_severity") or info.has("structural_reserve_pct"):
		update_scba_pass_status(info)


func clear_tactical_ops() -> void:
	_ics_strategy = ""
	_ics_override_active = false
	_flow_gpm = 0.0
	_flow_psi = 0.0
	_flow_source = ""
	_flow_override_active = false
	_rig_override_active = false
	_rig_visible_state = false
	_refresh_tactical_ops_chips()


func is_ics_strategy_visible() -> bool:
	return _ics_panel != null and _ics_panel.visible and (hud_root == null or hud_root.visible)


func is_flow_readout_visible() -> bool:
	return _flow_panel != null and _flow_panel.visible and (hud_root == null or hud_root.visible)


func _refresh_scba_pass_pill() -> void:
	if _scba_pass_panel == null or _scba_pass_style == null:
		return
	var hud_on := hud_root == null or hud_root.visible
	var on_air := bool(_scba_pass_state.get("on_air", false))
	var show_scba := on_air and not _photo_mode and hud_on
	_scba_pass_panel.visible = show_scba
	if show_scba:
		var psi := clampf(float(_scba_pass_state.get("air_psi", SCBA_FULL_PSI)), 0.0, SCBA_FULL_PSI)
		var bpm := clampf(float(_scba_pass_state.get("breath_rate_bpm", 0.0)), 0.0, 240.0)
		var pass_s := str(_scba_pass_state.get("pass_state", "OFF")).to_upper()
		var vibra := bool(_scba_pass_state.get("vibralert", false))
		_scba_pass_label.text = "SCBA %s PSI • %d BR/MIN • PASS: %s" % [
			_fmt_thousands(int(round(psi))), int(round(bpm)), pass_s.replace("_", " "),
		]
		var accent := COL_EMERALD
		var bg := Color(0.05, 0.08, 0.12, 0.82)
		var txt_col := Color(0.94, 0.98, 1.0)
		if pass_s == "FULL_ALARM":
			accent = COL_CRIMSON
			bg = Color(0.26, 0.04, 0.04, 0.88)
			txt_col = Color(1.0, 0.92, 0.88)
		elif pass_s == "PRE_ALARM" or vibra:
			accent = COL_AMBER
			bg = Color(0.20, 0.13, 0.03, 0.85)
			txt_col = Color(1.0, 0.94, 0.72)
		elif psi <= SCBA_FULL_PSI * (SCBA_LOW_PCT / 100.0):
			accent = COL_CRIMSON
			bg = Color(0.26, 0.04, 0.04, 0.85)
			txt_col = Color(1.0, 0.88, 0.80)
		_scba_pass_style.bg_color = Color(bg.r, bg.g, bg.b, _glass_alpha(bg.a))
		_scba_pass_style.border_color = Color(accent.r, accent.g, accent.b, 0.78)
		_scba_pass_label.add_theme_color_override("font_color", txt_col)
		if pass_s != "FULL_ALARM":
			_scba_pass_flash_t = 0.0
			_scba_pass_label.modulate = Color.WHITE

	var roof_text := str(_scba_pass_state.get("roof_sounding_text", "")).strip_edges()
	var roof_sev := str(_scba_pass_state.get("roof_sounding_severity", "")).strip_edges().to_lower()
	var reserve_pct := float(_scba_pass_state.get("structural_reserve_pct", -1.0))
	var show_roof := (roof_text != "" or reserve_pct >= 0.0) and not _photo_mode and hud_on
	_roof_panel.visible = show_roof
	if show_roof:
		if roof_sev == "" and reserve_pct >= 0.0:
			roof_sev = "critical" if reserve_pct <= 28.0 else ("spongy" if reserve_pct <= 62.0 else "solid")
		var sev_accent := COL_EMERALD
		var sev_bg := Color(0.04, 0.14, 0.09, 0.86)
		var sev_txt := Color(0.88, 1.0, 0.94)
		var display_txt := roof_text
		match roof_sev:
			"spongy", "warning", "weak":
				roof_sev = "spongy"
				sev_accent = COL_AMBER
				sev_bg = Color(0.20, 0.13, 0.03, 0.88)
				sev_txt = Color(1.0, 0.94, 0.72)
				if display_txt.is_empty():
					display_txt = "ROOF DECK: SPONGY"
			"critical", "evacuate", "collapse":
				roof_sev = "critical"
				sev_accent = COL_CRIMSON
				sev_bg = Color(0.30, 0.04, 0.04, 0.92)
				sev_txt = Color(1.0, 0.90, 0.84)
				if display_txt.is_empty():
					display_txt = "CRITICAL — EVACUATE COLLAPSE ZONE"
				elif not ("EVACUATE" in display_txt.to_upper()) and not ("BACK OFF" in display_txt.to_upper()):
					display_txt = "CRITICAL — EVACUATE COLLAPSE ZONE · " + display_txt
			_:
				roof_sev = "solid"
				sev_accent = COL_EMERALD
				sev_bg = Color(0.04, 0.14, 0.09, 0.86)
				sev_txt = Color(0.88, 1.0, 0.94)
				if display_txt.is_empty():
					display_txt = "ROOF DECK: SOLID"
		if reserve_pct >= 0.0:
			var r_clamped := clampf(reserve_pct, 0.0, 100.0)
			if not ("%" in display_txt):
				display_txt += "  ·  RESERVE %d%%" % roundi(r_clamped)
			if _roof_reserve_bar != null:
				_roof_reserve_bar.visible = true
				_roof_reserve_bar.value = r_clamped
				_roof_reserve_fill.bg_color = sev_accent
		elif _roof_reserve_bar != null:
			_roof_reserve_bar.visible = false

		_roof_style.bg_color = Color(sev_bg.r, sev_bg.g, sev_bg.b, _glass_alpha(sev_bg.a))
		_roof_style.border_color = Color(sev_accent.r, sev_accent.g, sev_accent.b, 0.88)
		_roof_label.add_theme_color_override("font_color", sev_txt)
		_roof_label.text = display_txt
		if roof_sev != "critical":
			_roof_flash_t = 0.0
			_roof_panel.modulate = Color.WHITE


func _refresh_tactical_ops_chips() -> void:
	if _ics_panel == null or _flow_panel == null:
		return
	var hud_on := (hud_root == null or hud_root.visible) and (not _photo_mode) and (not _quiet_ops_suppressed)
	var show_ics := hud_on and (not _ics_strategy.is_empty())
	_ics_panel.visible = show_ics
	if show_ics:
		var col := COL_EMERALD
		var bg := Color(0.045, 0.068, 0.062, 0.82)
		match _ics_strategy:
			"TRANSITIONAL":
				col = COL_AMBER
				bg = Color(0.14, 0.10, 0.035, 0.84)
			"DEFENSIVE":
				col = COL_CRIMSON
				bg = Color(0.22, 0.045, 0.045, 0.86)
			_:
				col = COL_EMERALD
				bg = Color(0.04, 0.11, 0.075, 0.82)
		_ics_style.bg_color = Color(bg.r, bg.g, bg.b, _glass_alpha(bg.a))
		_ics_style.border_color = Color(col.r, col.g, col.b, 0.78)
		_ics_label.add_theme_color_override("font_color", col)
		_ics_label.text = "ICS · %s" % _ics_strategy

	var show_flow := hud_on and (_flow_gpm > 0.5)
	_flow_panel.visible = show_flow
	if show_flow:
		var prefix := _flow_source if not _flow_source.is_empty() else "FLOW"
		var psi_txt := (" · %d PSI" % roundi(_flow_psi)) if _flow_psi > 1.0 else ""
		_flow_label.text = "%s %d GPM%s" % [prefix, roundi(_flow_gpm), psi_txt]
		var fcol := COL_CYAN if _flow_gpm < 300.0 else COL_EMERALD
		_flow_style.bg_color = Color(0.045, 0.060, 0.082, _glass_alpha(0.82))
		_flow_style.border_color = Color(fcol.r, fcol.g, fcol.b, 0.74)
		_flow_label.add_theme_color_override("font_color", fcol)

	if _rig_panel != null:
		var show_rig := hud_on and _rig_visible_state
		_rig_panel.visible = show_rig
		if show_rig:
			var tank_pct := clampf((_rig_tank_gal / maxf(_rig_tank_cap_gal, 1.0)) * 100.0, 0.0, 100.0)
			var tank_col := COL_CYAN if tank_pct >= 50.0 else (COL_AMBER if tank_pct >= 20.0 else COL_CRIMSON)
			var pump_txt := ""
			if _rig_pump_engaged:
				pump_txt = ("PUMP %d PSI" % roundi(_rig_pump_psi)) if _rig_pump_psi > 5.0 else "PUMP ENGAGED"
			elif _rig_hydrant_supply:
				pump_txt = "HYD SUPPLY"
			elif _rig_driving:
				pump_txt = "ROAD"
			else:
				pump_txt = "PUMP IDLE"

			var susp_txt := ""
			var high_roll := absf(_rig_roll_deg) >= 3.0 or _rig_slosh_pct >= 62.0
			if _rig_driving or absf(_rig_roll_deg) >= 0.8 or absf(_rig_pitch_deg) >= 0.8 or _rig_slosh_pct >= 18.0:
				if _rig_slosh_pct >= 22.0:
					susp_txt = "ROLL %.1f° · SLOSH %d%%" % [absf(_rig_roll_deg), roundi(_rig_slosh_pct)]
				elif absf(_rig_roll_deg) >= 0.8 or absf(_rig_pitch_deg) >= 0.8:
					susp_txt = "SUSP R%.1f° P%.1f°" % [absf(_rig_roll_deg), absf(_rig_pitch_deg)]
				else:
					susp_txt = "SUSP LEVEL"
			elif _rig_ride_lift_cm >= 0.6:
				susp_txt = "RIDE +%.1fcm" % _rig_ride_lift_cm

			var txt := "TANK %d%% (%d/%d GAL)  ·  %s" % [
				roundi(tank_pct), roundi(_rig_tank_gal), roundi(_rig_tank_cap_gal), pump_txt
			]
			if not susp_txt.is_empty():
				txt += "  ·  " + susp_txt
			_rig_label.text = txt
			var accent := COL_CRIMSON if tank_pct < 20.0 else (COL_AMBER if (tank_pct < 50.0 or high_roll) else (COL_EMERALD if _rig_pump_engaged else COL_CYAN))
			_rig_style.bg_color = Color(0.045, 0.055, 0.072, _glass_alpha(0.78))
			_rig_style.border_color = Color(accent.r, accent.g, accent.b, 0.72)
			_rig_label.add_theme_color_override("font_color", Color(1.0, 0.86, 0.62) if (tank_pct < 20.0 or high_roll) else Color(0.88, 0.96, 1.0))
			if _rig_tank_bar != null:
				_rig_tank_bar.value = tank_pct
				_rig_tank_fill.bg_color = tank_col


func _resolve_ops_siblings() -> void:
	if _ops_siblings_checked:
		return
	var par := get_parent()
	if par == null:
		return
	_ops_siblings_checked = true
	var fe: Variant = par.get("fire_engine")
	if fe is Node and is_instance_valid(fe):
		_sib_fire_engine = fe as Node
	var pp: Variant = par.get("pump_panel")
	if pp is Node and is_instance_valid(pp):
		_sib_pump_panel = pp as Node
	var mh: Variant = par.get("hose_system")
	if not (mh is Node and is_instance_valid(mh)):
		mh = par.get("modular_hose")
	if mh is Node and is_instance_valid(mh):
		_sib_modular_hose = mh as Node
	var ico: Variant = par.get("cmd_orders")
	if not (ico is Node and is_instance_valid(ico)):
		ico = par.get("ic_orders")
	if ico is Node and is_instance_valid(ico):
		_sib_ic_orders = ico as Node
	var rs: Variant = par.get("roof_sounding")
	if rs is Node and is_instance_valid(rs):
		_sib_roof_sounding = rs as Node
	var e9: Variant = par.get("engine9")
	if e9 is Node and is_instance_valid(e9):
		_sib_engine9 = e9 as Node
	var pl: Variant = par.get("player")
	if pl is Node and is_instance_valid(pl):
		_sib_player = pl as Node
	if _sib_ic_orders == null or _sib_roof_sounding == null or _sib_modular_hose == null or _sib_engine9 == null:
		for ch in par.get_children():
			if _sib_ic_orders == null and ch.has_method("get_ics_summary"):
				_sib_ic_orders = ch
			elif _sib_roof_sounding == null and ch.has_method("get_structural_integrity_state"):
				_sib_roof_sounding = ch
			elif _sib_modular_hose == null and ch.has_method("get_nozzle_telemetry_data"):
				_sib_modular_hose = ch
			elif _sib_engine9 == null and ch.has_method("get_suspension_state"):
				_sib_engine9 = ch


func _tick_tactical_ops_poll(dt: float) -> void:
	# Quiet in capture runs & Photo Mode unless explicitly driven via public setters
	if _capture_mode or _photo_mode or _quiet_ops_suppressed:
		return
	if hud_root != null and not hud_root.visible:
		return
	_ops_poll_accum += dt
	if _ops_poll_accum < 0.25:
		return
	_ops_poll_accum = 0.0
	_resolve_ops_siblings()

	var dirty := false
	if not _ics_override_active:
		var next_ics := ""
		# 1. Authoritative ICS Strategy from IncidentCommandOrders when active
		if is_instance_valid(_sib_ic_orders) and _sib_ic_orders.has_method("get_ics_summary"):
			var ics_sum: Dictionary = _sib_ic_orders.call("get_ics_summary")
			if bool(ics_sum.get("active", false)):
				var s_raw := str(ics_sum.get("strategy", "")).strip_edges().to_upper()
				if "DEFENSIVE" in s_raw:
					next_ics = "DEFENSIVE"
				elif "TRANSITIONAL" in s_raw:
					next_ics = "TRANSITIONAL"
				elif "OFFENSIVE" in s_raw:
					next_ics = "OFFENSIVE"
		# 2. Fallback to live fire + structural integrity recommendation when fire is active
		if next_ics.is_empty() and is_instance_valid(_sib_fire_engine) and _sib_fire_engine.has_method("get_fire_status"):
			var fs: Dictionary = _sib_fire_engine.call("get_fire_status")
			if bool(fs.get("active", false)) and not bool(fs.get("extinguished", false)):
				var roof_sev := str(_scba_pass_state.get("roof_sounding_severity", "")).to_lower()
				if roof_sev == "critical" or bool(fs.get("flashover", false)) or bool(fs.get("backdraft_primed", false)):
					next_ics = "DEFENSIVE"
				elif float(fs.get("temp_upper_c", 20.0)) >= 480.0 or int(fs.get("attic_cells", 0)) > 0:
					next_ics = "TRANSITIONAL"
				else:
					next_ics = "OFFENSIVE"
		if next_ics != _ics_strategy:
			_ics_strategy = next_ics
			dirty = true

	# Auto-enrich Structural Reserve % on the Roof Sounding strip when RoofSoundingAndCollapse is active
	if is_instance_valid(_sib_roof_sounding) and _sib_roof_sounding.has_method("get_structural_integrity_state"):
		var rst: Dictionary = _sib_roof_sounding.call("get_structural_integrity_state")
		if bool(rst.get("active", false)):
			var res_pct := clampf(float(rst.get("min_reserve_ratio", 1.0)) * 100.0, 0.0, 100.0)
			var ev_ord := bool(rst.get("evacuate_ordered", false))
			var roof_showing := not str(_scba_pass_state.get("roof_sounding_text", "")).strip_edges().is_empty()
			if roof_showing or ev_ord:
				var prev_res := float(_scba_pass_state.get("structural_reserve_pct", -1.0))
				if absf(res_pct - prev_res) >= 1.0 or (ev_ord and not roof_showing):
					_scba_pass_state["structural_reserve_pct"] = res_pct
					if ev_ord and not roof_showing:
						_scba_pass_state["roof_sounding_severity"] = "critical"
						_scba_pass_state["roof_sounding_text"] = "CRITICAL — EVACUATE COLLAPSE ZONE"
					_refresh_scba_pass_pill()

	if not _flow_override_active:
		var gpm := 0.0
		var psi := 0.0
		var src := ""
		if is_instance_valid(_sib_modular_hose) and _sib_modular_hose.has_method("get_nozzle_telemetry_data"):
			var nt: Dictionary = _sib_modular_hose.call("get_nozzle_telemetry_data")
			if bool(nt.get("flowing", false)) and float(nt.get("gpm", 0.0)) > 1.0:
				gpm = float(nt.get("gpm", 0.0))
				psi = float(nt.get("psi", 0.0))
				src = "NOZZLE"
		if gpm <= 1.0 and is_instance_valid(_sib_pump_panel):
			var pgpm_v: Variant = _sib_pump_panel.get("total_gpm")
			var pgpm := float(pgpm_v) if pgpm_v != null else 0.0
			if pgpm > 1.0:
				gpm = pgpm
				var mpsi_v: Variant = _sib_pump_panel.get("master_discharge_psi")
				psi = float(mpsi_v) if mpsi_v != null else 0.0
				src = "PUMP"
		if absf(gpm - _flow_gpm) >= 1.0 or absf(psi - _flow_psi) >= 1.0 or src != _flow_source:
			_flow_gpm = gpm
			_flow_psi = psi
			_flow_source = src
			dirty = true

	# Auto-sense subtle Engine 9 Tank-Water (500 GAL) & Suspension/Pump status ONLY when inside or near Engine 9
	if not _rig_override_active and is_instance_valid(_sib_engine9):
		var e9_driven := bool(_sib_engine9.get("is_driven"))
		var e9_pump := bool(_sib_engine9.get("pump_engaged"))
		var near_e9 := e9_driven
		if not near_e9 and is_instance_valid(_sib_player) and (_sib_engine9 is Node3D) and (_sib_player is Node3D):
			var dist_e9 := (_sib_player as Node3D).global_position.distance_to((_sib_engine9 as Node3D).global_position)
			near_e9 = dist_e9 <= (24.0 if e9_pump else ENGINE9_NEAR_M)
		if near_e9:
			var t_gal := ENGINE9_TANK_CAP_GAL
			if _sib_engine9.has_method("get_tank_water_gallons"):
				t_gal = float(_sib_engine9.call("get_tank_water_gallons"))
			elif is_instance_valid(_sib_pump_panel):
				var tg_v: Variant = _sib_pump_panel.get("tank_gal")
				if tg_v != null:
					t_gal = float(tg_v)
			var p_psi := 0.0
			if is_instance_valid(_sib_pump_panel):
				var mp_v: Variant = _sib_pump_panel.get("master_discharge_psi")
				if mp_v != null:
					p_psi = float(mp_v)
			var hyd_sup := is_instance_valid(_sib_fire_engine) and bool(_sib_fire_engine.get("hydrant_connected"))
			var r_deg := 0.0
			var p_deg := 0.0
			var s_pct := 0.0
			var lift_cm := 0.0
			if _sib_engine9.has_method("get_suspension_state"):
				var ss: Dictionary = _sib_engine9.call("get_suspension_state")
				r_deg = float(ss.get("roll_deg", 0.0))
				p_deg = float(ss.get("pitch_deg", 0.0))
				var sl_long := absf(float(ss.get("slosh_long", 0.0)))
				var sl_lat := absf(float(ss.get("slosh_lat", 0.0)))
				s_pct = clampf(maxf(sl_long, sl_lat) * 100.0, 0.0, 100.0)
				lift_cm = float(ss.get("static_ride_lift_m", 0.0)) * 100.0
			if (not _rig_visible_state
					or absf(t_gal - _rig_tank_gal) >= 1.0
					or e9_pump != _rig_pump_engaged
					or absf(p_psi - _rig_pump_psi) >= 2.0
					or hyd_sup != _rig_hydrant_supply
					or e9_driven != _rig_driving
					or absf(r_deg - _rig_roll_deg) >= 0.15
					or absf(p_deg - _rig_pitch_deg) >= 0.15
					or absf(s_pct - _rig_slosh_pct) >= 3.0
					or absf(lift_cm - _rig_ride_lift_cm) >= 0.2):
				_rig_visible_state = true
				_rig_tank_gal = clampf(t_gal, 0.0, _rig_tank_cap_gal)
				_rig_pump_engaged = e9_pump
				_rig_pump_psi = p_psi
				_rig_hydrant_supply = hyd_sup
				_rig_driving = e9_driven
				_rig_roll_deg = r_deg
				_rig_pitch_deg = p_deg
				_rig_slosh_pct = s_pct
				_rig_ride_lift_cm = lift_cm
				dirty = true
		elif _rig_visible_state:
			_rig_visible_state = false
			dirty = true

	if dirty:
		_refresh_tactical_ops_chips()


func _tick_scba_pass_pill(dt: float) -> void:
	if _scba_pass_panel != null and _scba_pass_panel.visible:
		var pass_s := str(_scba_pass_state.get("pass_state", "OFF")).to_upper()
		if pass_s == "FULL_ALARM":
			_scba_pass_flash_t += dt
			var pulse := 0.66 + 0.34 * sin(_scba_pass_flash_t * 11.0)
			_scba_pass_label.modulate = Color(1.0, pulse, pulse, 1.0)
		elif _scba_pass_label.modulate != Color.WHITE:
			_scba_pass_flash_t = 0.0
			_scba_pass_label.modulate = Color.WHITE
	else:
		_scba_pass_flash_t = 0.0

	if _roof_panel != null and _roof_panel.visible:
		var roof_sev := str(_scba_pass_state.get("roof_sounding_severity", "")).strip_edges().to_lower()
		if roof_sev in ["critical", "evacuate", "collapse"]:
			_roof_flash_t += dt
			var r_pulse := 0.68 + 0.32 * sin(_roof_flash_t * 9.5)
			_roof_panel.modulate = Color(1.0, lerpf(0.76, 1.0, r_pulse), lerpf(0.76, 1.0, r_pulse), lerpf(0.84, 1.0, r_pulse))
		elif _roof_panel.modulate != Color.WHITE:
			_roof_flash_t = 0.0
			_roof_panel.modulate = Color.WHITE
	else:
		_roof_flash_t = 0.0


func is_scba_pass_pill_visible() -> bool:
	return _scba_pass_panel != null and _scba_pass_panel.visible


func is_roof_sounding_visible() -> bool:
	return _roof_panel != null and _roof_panel.visible


## Turns 4210 into "4,210", the format the Scott PAK-TRACKER readout uses.
static func _fmt_thousands(n: int) -> String:
	var sign_s := "-" if n < 0 else ""
	var s := str(absi(n))
	if s.length() <= 3:
		return sign_s + s
	var out := ""
	for i in range(s.length()):
		if i > 0 and (s.length() - i) % 3 == 0:
			out += ","
		out += s[i]
	return sign_s + out


static func _clip_text(txt: String, max_chars: int) -> String:
	var clean := txt.strip_edges().replace("[", "[lb]")
	if clean.length() <= max_chars:
		return clean
	return clean.substr(0, maxi(1, max_chars - 1)).strip_edges() + "…"


## "SE Cesar E Chavez Blvd (Station 9)" -> "SE Cesar Chavez Blvd": short enough that the pill never cuts it.
static func _abbreviate_street(street: String) -> String:
	var s := street
	var paren := s.find("(")
	if paren > 0:
		s = s.substr(0, paren)
	for pair: Array in STREET_ABBREVIATIONS:
		s = s.replace(str(pair[0]), str(pair[1]))
	return _clip_text(s, 30)


func update_hud(info: Dictionary) -> void:
	var mode_str: String = info.get("mode", "FOOT 1P")
	var spd_mph: float = info.get("speed_mph", 0.0)
	var compass: String = info.get("compass", "N")
	var street: String = info.get("street", "SE Cesar E Chavez Blvd")
	var street_game := _abbreviate_street(street)
	var mode_game := str(info.get("mode_short", mode_str))
	var block: String = info.get("block", "0909")
	var hyd_m: float = info.get("hyd_m", 0.0)
	var hyd_ft := hyd_m * 3.28084
	var tod_s: String = info.get("time_str", "15:12")
	var siren_s: String = info.get("siren", "OFF")
	var alt_m: float = info.get("alt_m", 48.6)

	# Row 1 — Street / Location (bold) with left-accent red ST9 tag
	if _stats_street_label != null:
		_stats_street_label.text = "ST9  " + street_game.to_upper()

	# Row 2 — MODE · SPEED · HDG · HYD  (tight tabular line via RichTextLabel for color hierarchy)
	var row2 := "[color=#9ca5b6]%s[/color]  [color=#f4f8ff][b]%.0f MPH[/b][/color]  [color=#6e788c]HDG[/color] [color=#f4f8ff][b]%s[/b][/color]" % [
		mode_game.to_upper(), spd_mph, compass,
	]
	if bool(info.get("aerial", false)):
		row2 += "  [color=#6e788c]ALT[/color] [color=#8fc6ff][b]%.0f ft[/b][/color]" % (alt_m * 3.28084)
	else:
		row2 += "  [color=#6e788c]HYD[/color] [color=#8fe4a6][b]%.0f ft[/b][/color]" % hyd_ft
	if siren_s != "OFF":
		row2 += "  [color=#ffb347][b]SIR %s[/b][/color]" % siren_s
	if block != "" and block != "0909":
		row2 += "  [color=#6e788c]BLK[/color] [color=#ffd04d][b]%s[/b][/color]" % block
	telemetry_label.text = row2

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

	# Transient interaction prompt pill: show only for short, single-line "[KEY] Action" hints.
	# Any longer / keybar-wall payload is suppressed so the bottom edge stays 100% clean cinema viewport.
	var prompt_text: String = info.get("prompt", "")
	prompt_label.text = prompt_text
	var trimmed := prompt_text.strip_edges()
	var is_transient_prompt := (
		trimmed.begins_with("[") and trimmed.length() <= 64 and
		not ("WASD" in trimmed) and not ("WALK:" in trimmed) and not ("SPRINT" in trimmed)
	)
	if _bottom_prompt_panel != null:
		_bottom_prompt_panel.visible = is_transient_prompt and (not _photo_mode) and (hud_root == null or hud_root.visible)
	crosshair.visible = (not _photo_mode) and bool(info.get("show_crosshair", true))
