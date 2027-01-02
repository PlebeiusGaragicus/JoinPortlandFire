class_name BOECDispatchMenu
extends CanvasLayer
## Portland BOEC 911 CAD dispatch console for FMA 09
##   - Category pills and a scrollable list of every catalog incident and landmark in DispatchManager
##   - Each row: call type, real address, BOEC fire block, driving distance from the actor, responding agencies
##     and a DISPATCH button
##   - Bottom bar: random callout, clear the active call, and a live summary of the active incident
##
## The menu never changes the mouse mode. Connect menu_visibility_changed to release / recapture the cursor.

signal call_dispatched(call: Dictionary)
signal call_cleared()
signal menu_visibility_changed(open: bool)

const CATEGORIES: Array[String] = ["ALL", "FIRE", "CRASH", "MEDICAL", "HAZMAT"]
const CRIMSON := Color(1.0, 0.32, 0.26)
const GOLD := Color(1.0, 0.82, 0.30)
const CYAN := Color(0.30, 0.92, 1.0)
const TEXT := Color(0.94, 0.96, 1.0)
const MUTED := Color(0.64, 0.72, 0.82)
const TYPE_COLORS := {
	"structure_fire": Color(0.80, 0.16, 0.12),
	"commercial_fire": Color(0.84, 0.30, 0.08),
	"car_fire": Color(0.74, 0.40, 0.06),
	"car_into_building": Color(0.50, 0.26, 0.70),
	"mvc": Color(0.36, 0.34, 0.74),
	"medical": Color(0.12, 0.42, 0.78),
	"medical_overdose": Color(0.06, 0.50, 0.58),
	"gas_leak": Color(0.42, 0.50, 0.08),
}
## [background, border, text]
const AGENCY_STYLES := {
	"E9": [Color(0.66, 0.10, 0.10), Color(1.0, 0.42, 0.36), Color.WHITE],
	"C4": [Color(0.94, 0.94, 0.92), Color(0.92, 0.70, 0.20), Color(0.34, 0.22, 0.02)],
	"AMR": [Color(0.10, 0.28, 0.66), Color(0.96, 0.28, 0.28), Color.WHITE],
	"PPB": [Color(0.04, 0.10, 0.28), Color(0.24, 0.86, 1.0), Color(0.66, 0.95, 1.0)],
}
const LIVE_REFRESH_S := 0.25
const DISTANCE_REFRESH_M := 15.0

var dispatch_mgr: DispatchManager
var active_filter := "ALL"

var _root: Control
var _filter_buttons: Dictionary = {}
var _list: VBoxContainer
var _scroll: ScrollContainer
var _count_label: Label
var _channel_badge: PanelContainer
var _channel_label: Label
var _summary_label: RichTextLabel
var _clear_button: Button
var _rows: Array[Dictionary] = []         # {call, panel, distance_label, button}
var _hovered_call: Dictionary = {}
var _actor_pos := DispatchManager.STATION_EXIT
var _measured_from := Vector3(INF, INF, INF)
var _live_accum := 0.0


func _init() -> void:
	layer = 25


func _ready() -> void:
	_ensure_ui()


func setup(dm: DispatchManager) -> void:
	dispatch_mgr = dm
	_ensure_ui()
	_build_rows()
	set_filter(active_filter)
	dm.call_activated.connect(func(_c: Dictionary) -> void: _refresh_live())
	dm.callout_cleared.connect(_refresh_live)
	_refresh_live()


func is_open() -> bool:
	return _root != null and _root.visible


func toggle_menu() -> void:
	if is_open():
		close_menu()
	else:
		open_menu()


func open_menu() -> void:
	if is_open() or dispatch_mgr == null:
		return
	_root.visible = true
	_refresh_distances()
	_refresh_live()
	menu_visibility_changed.emit(true)


func close_menu() -> void:
	if not is_open():
		return
	_root.visible = false
	menu_visibility_changed.emit(false)


## Player or Engine 9 position. Distances and dispatched routes start here.
func set_actor_pos(pos: Vector3) -> void:
	_actor_pos = pos
	if is_open() and pos.distance_to(_measured_from) > DISTANCE_REFRESH_M:
		_refresh_distances()


func set_filter(category: String) -> void:
	active_filter = category if category in CATEGORIES else "ALL"
	for key: String in _filter_buttons:
		(_filter_buttons[key] as Button).set_pressed_no_signal(key == active_filter)
	var shown := 0
	for row in _rows:
		var vis: bool = active_filter == "ALL" or row["call"]["category_group"] == active_filter
		(row["panel"] as Control).visible = vis
		shown += int(vis)
	_count_label.text = "%d CALLS" % shown
	_scroll.scroll_vertical = 0


func get_visible_calls() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for row in _rows:
		if (row["panel"] as Control).visible:
			out.append(row["call"])
	return out


func dispatch_call(call: Dictionary) -> Dictionary:
	return _finish_dispatch(dispatch_mgr.dispatch_custom_call(call, _actor_pos))


func dispatch_random() -> Dictionary:
	dispatch_mgr.set_actor_pos(_actor_pos)
	return _finish_dispatch(dispatch_mgr.trigger_next_callout())


func clear_active_call() -> void:
	if dispatch_mgr.active_call.is_empty():
		return
	dispatch_mgr.clear_callout()
	call_cleared.emit()


func get_cross_streets(call: Dictionary) -> String:
	var existing := str(call.get("cross_streets", "")).strip_edges()
	if not existing.is_empty():
		return existing
	var pos := Vector3(float(call.get("x", 0.0)), 0.0, float(call.get("z", 0.0))) if call.has("x") else Vector3.INF
	return BOECRadioAudio.resolve_cross_streets(str(call.get("address", call.get("name", ""))), pos)


func get_tactical_channel(call: Dictionary) -> String:
	var existing := str(call.get("tac_channel", "")).strip_edges()
	if not existing.is_empty():
		return existing
	return BOECRadioAudio.resolve_tactical_channel(str(call.get("call_type", "structure_fire")))


func format_boec_cad_script(call: Dictionary) -> String:
	var pos := Vector3(float(call.get("x", 0.0)), 0.0, float(call.get("z", 0.0))) if call.has("x") else Vector3.INF
	return BOECRadioAudio.format_boec_dispatch_phrase(
		str(call.get("call_type", "structure_fire")),
		str(call.get("address", call.get("name", "FMA 09"))),
		get_cross_streets(call),
		"",
		pos
	)


func _finish_dispatch(call: Dictionary) -> Dictionary:
	if not call.is_empty():
		if not call.has("cross_streets"):
			call["cross_streets"] = get_cross_streets(call)
		if not call.has("tac_channel"):
			call["tac_channel"] = get_tactical_channel(call)
		if not call.has("boec_script"):
			call["boec_script"] = format_boec_cad_script(call)
		close_menu()
		call_dispatched.emit(call)
	return call


func _input(event: InputEvent) -> void:
	if not is_open() or not (event is InputEventKey) or not event.is_pressed() or event.is_echo():
		return
	if (event as InputEventKey).keycode in [KEY_ESCAPE, KEY_N]:
		get_viewport().set_input_as_handled()
		close_menu()


func _process(delta: float) -> void:
	if not is_open():
		return
	_live_accum += delta
	if _live_accum >= LIVE_REFRESH_S:
		_live_accum = 0.0
		_refresh_live()


# =============================================================================
# LIVE DATA
# =============================================================================

func _refresh_distances() -> void:
	_measured_from = _actor_pos
	var targets := PackedVector2Array()
	for row in _rows:
		targets.append(Vector2(row["call"]["x"], row["call"]["z"]))
	var dists := dispatch_mgr.compute_street_distances(Vector2(_actor_pos.x, _actor_pos.z), targets)
	for i in range(_rows.size()):
		var m := dists[i]
		(_rows[i]["distance_label"] as Label).text = ("%.1f km" % (m / 1000.0)) if m >= 1000.0 else ("%d m" % roundi(m))


func _refresh_live() -> void:
	var c: Dictionary = dispatch_mgr.active_call if dispatch_mgr else {}
	_clear_button.disabled = c.is_empty()
	for row in _rows:
		var is_active: bool = not c.is_empty() and row["call"]["id"] == c["id"]
		var b: Button = row["button"]
		b.disabled = is_active
		b.text = "ACTIVE" if is_active else "DISPATCH"

	var radio_locked := false
	var radio_ch := "TAC-2"
	if get_parent() != null:
		var br: Variant = get_parent().get("boec_radio")
		if is_instance_valid(br):
			if br.has_method("is_mayday_priority_locked"):
				radio_locked = bool(br.call("is_mayday_priority_locked"))
			if br.has_method("get_active_tactical_channel"):
				radio_ch = str(br.call("get_active_tactical_channel"))

	if _channel_label != null:
		if radio_locked:
			_channel_label.text = "MAYDAY HOLD — %s" % radio_ch
			_channel_label.add_theme_color_override("font_color", Color.WHITE)
			_channel_badge.add_theme_stylebox_override("panel", _box(Color(0.68, 0.08, 0.08, 0.96), CRIMSON, 5, 8, 3))
		elif not c.is_empty():
			var call_ch := get_tactical_channel(c)
			_channel_label.text = "CH: %s  ·  QC-II" % call_ch
			_channel_label.add_theme_color_override("font_color", GOLD)
			_channel_badge.add_theme_stylebox_override("panel", _box(Color(0.18, 0.12, 0.04, 0.92), Color(GOLD, 0.72), 5, 8, 3))
		else:
			_channel_label.text = "STANDBY · TAC-2 / QC-II"
			_channel_label.add_theme_color_override("font_color", CYAN)
			_channel_badge.add_theme_stylebox_override("panel", _box(Color(0.05, 0.14, 0.20, 0.90), Color(CYAN, 0.50), 5, 8, 3))

	if c.is_empty():
		if not _hovered_call.is_empty():
			var preview_ch := get_tactical_channel(_hovered_call)
			var script_txt := format_boec_cad_script(_hovered_call).replace("[", "[lb]")
			_summary_label.text = "[color=#a3b7d1]NO ACTIVE CALL — Engine 9 available in quarters[/color]\n[color=#ffd04d][b]BOEC %s PREVIEW:[/b][/color] \"%s\"" % [preview_ch, script_txt]
		else:
			_summary_label.text = "[color=#a3b7d1]NO ACTIVE CALL — Engine 9 available in quarters  |  Monitoring BOEC FMA 09 (TAC-2 / OPS-1) — hover any call for BOEC tone-out script[/color]"
		return
	var t := int(dispatch_mgr.elapsed_sec)
	var d := Vector2(_actor_pos.x - float(c["x"]), _actor_pos.z - float(c["z"])).length()
	var status := "[color=#4df29c][b]ON SCENE[/b][/color]" if dispatch_mgr.arrived else "[color=#ffd04d][b]EN ROUTE — %d m out[/b][/color]" % roundi(d)
	var tac := get_tactical_channel(c)
	var boec_line := format_boec_cad_script(c).replace("[", "[lb]")
	var lock_prefix := "[color=#ff5242][b]ALL COMPANIES ON %s, HOLD TRAFFIC FOR MAYDAY[/b][/color]  |  " % radio_ch if radio_locked else ""
	_summary_label.text = "%s[color=#ff5242][b]ACTIVE:[/b][/color] [b]%s[/b]  |  BLOCK %s  |  [color=#4deaff][b]%s[/b][/color]  |  %s  |  %s  |  [b]%02d:%02d[/b]\n[color=#ffd04d][b]BOEC %s:[/b][/color] \"%s\"" % [
		lock_prefix, str(c["name"]).replace("[", "[lb]"), c["box"], tac, " • ".join(c["agencies"] as PackedStringArray), status, t / 60, t % 60,
		tac, boec_line]


# =============================================================================
# UI CONSTRUCTION
# =============================================================================

static func _box(bg: Color, border: Color, radius: int, pad_x: int, pad_y: int, width: int = 1) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(width)
	sb.set_corner_radius_all(radius)
	sb.content_margin_left = pad_x
	sb.content_margin_right = pad_x
	sb.content_margin_top = pad_y
	sb.content_margin_bottom = pad_y
	return sb


static func _label(txt: String, font_px: int, col: Color) -> Label:
	var l := Label.new()
	l.text = txt
	l.add_theme_font_size_override("font_size", font_px)
	l.add_theme_color_override("font_color", col)
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return l


static func _button(txt: String, accent: Color, font_px: int = 12) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	b.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	b.add_theme_font_size_override("font_size", font_px)
	b.add_theme_color_override("font_color", accent.lightened(0.45))
	b.add_theme_color_override("font_hover_color", Color.WHITE)
	b.add_theme_color_override("font_pressed_color", Color.WHITE)
	b.add_theme_color_override("font_hover_pressed_color", Color.WHITE)
	b.add_theme_color_override("font_disabled_color", Color(0.55, 0.61, 0.69))
	var dark := Color(accent.r * 0.22, accent.g * 0.22, accent.b * 0.22, 0.92)
	b.add_theme_stylebox_override("normal", _box(dark, Color(accent, 0.55), 6, 12, 6))
	b.add_theme_stylebox_override("hover", _box(dark.lerp(accent, 0.38), accent, 6, 12, 6))
	b.add_theme_stylebox_override("pressed", _box(dark.lerp(accent, 0.55), accent, 6, 12, 6))
	b.add_theme_stylebox_override("hover_pressed", _box(dark.lerp(accent, 0.65), accent, 6, 12, 6))
	b.add_theme_stylebox_override("disabled", _box(Color(0.10, 0.13, 0.17, 0.85), Color(1, 1, 1, 0.10), 6, 12, 6))
	return b


static func _pill(txt: String, bg: Color, border: Color, fg: Color, min_w: float) -> PanelContainer:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", _box(bg, border, 5, 7, 2))
	p.custom_minimum_size = Vector2(min_w, 0.0)
	p.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var l := _label(txt, 11, fg)
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	p.add_child(l)
	return p


func _ensure_ui() -> void:
	if _root != null:
		return
	layer = 25
	_root = Control.new()
	_root.name = "BOECDispatchRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_STOP
	_root.visible = false
	add_child(_root)

	var dim := ColorRect.new()
	dim.color = Color(0.0, 0.01, 0.03, 0.78)
	dim.set_anchors_preset(Control.PRESET_FULL_RECT)
	dim.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(dim)

	# Proportional margins keep the console inside any window size.
	var panel := PanelContainer.new()
	panel.name = "CadConsole"
	panel.anchor_left = 0.12
	panel.anchor_right = 0.88
	panel.anchor_top = 0.07
	panel.anchor_bottom = 0.93
	var ps := _box(Color(0.04, 0.065, 0.10, 0.96), Color(CRIMSON, 0.60), 12, 16, 14)
	ps.shadow_color = Color(0, 0, 0, 0.5)
	ps.shadow_size = 18
	panel.add_theme_stylebox_override("panel", ps)
	_root.add_child(panel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 10)
	panel.add_child(vb)

	var header := HBoxContainer.new()
	header.add_theme_constant_override("separation", 10)
	vb.add_child(header)
	var title := _label("PORTLAND BOEC 911 — FMA 09 CAD DISPATCH", 19, CRIMSON)
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.clip_text = true
	header.add_child(title)
	_channel_badge = PanelContainer.new()
	_channel_badge.add_theme_stylebox_override("panel", _box(Color(0.05, 0.14, 0.20, 0.90), Color(CYAN, 0.50), 5, 8, 3))
	_channel_badge.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_channel_badge.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_channel_label = _label("STANDBY · TAC-2 / QC-II", 11, CYAN)
	_channel_badge.add_child(_channel_label)
	header.add_child(_channel_badge)
	var close := _button("[ESC / N] CLOSE", MUTED)
	close.pressed.connect(close_menu)
	header.add_child(close)

	var rule := ColorRect.new()
	rule.color = Color(GOLD, 0.45)
	rule.custom_minimum_size = Vector2(0.0, 2.0)
	vb.add_child(rule)

	var filters := HBoxContainer.new()
	filters.add_theme_constant_override("separation", 8)
	vb.add_child(filters)
	var accents := {"ALL": GOLD, "FIRE": CRIMSON, "CRASH": Color(0.68, 0.50, 1.0), "MEDICAL": Color(0.34, 0.66, 1.0), "HAZMAT": Color(0.74, 0.88, 0.24)}
	for key in CATEGORIES:
		var b := _button(key, accents[key])
		b.toggle_mode = true
		b.pressed.connect(set_filter.bind(key))
		filters.add_child(b)
		_filter_buttons[key] = b
	_count_label = _label("", 12, MUTED)
	_count_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_count_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	filters.add_child(_count_label)

	_scroll = ScrollContainer.new()
	_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vb.add_child(_scroll)
	_list = VBoxContainer.new()
	_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_list.add_theme_constant_override("separation", 5)
	_scroll.add_child(_list)

	var strip := PanelContainer.new()
	strip.add_theme_stylebox_override("panel", _box(Color(0.10, 0.03, 0.04, 0.85), Color(CRIMSON, 0.35), 8, 12, 8))
	vb.add_child(strip)
	_summary_label = RichTextLabel.new()
	_summary_label.bbcode_enabled = true
	_summary_label.fit_content = true
	_summary_label.scroll_active = false
	_summary_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_summary_label.add_theme_font_size_override("normal_font_size", 13)
	_summary_label.add_theme_font_size_override("bold_font_size", 13)
	strip.add_child(_summary_label)

	var actions := HBoxContainer.new()
	actions.add_theme_constant_override("separation", 10)
	vb.add_child(actions)
	var random := _button("RANDOM CALLOUT", GOLD, 13)
	random.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	random.pressed.connect(dispatch_random)
	actions.add_child(random)
	_clear_button = _button("CLEAR ACTIVE CALL", CYAN, 13)
	_clear_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_clear_button.pressed.connect(clear_active_call)
	actions.add_child(_clear_button)


func _build_rows() -> void:
	for row in _rows:
		(row["panel"] as Node).queue_free()
	_rows.clear()
	for c in dispatch_mgr.get_all_calls():
		_add_row(c)


func _add_row(c: Dictionary) -> void:
	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", _box(Color(0.075, 0.11, 0.16, 0.92), Color(1, 1, 1, 0.08), 7, 10, 7))
	var x_st := get_cross_streets(c)
	var tac := get_tactical_channel(c)
	panel.tooltip_text = "%s\nBOEC %s: %s" % [str(c["notes"]), tac, format_boec_cad_script(c)]
	panel.mouse_filter = Control.MOUSE_FILTER_PASS
	panel.mouse_entered.connect(func() -> void:
		_hovered_call = c
		if dispatch_mgr != null and dispatch_mgr.active_call.is_empty():
			_refresh_live()
	)
	_list.add_child(panel)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	panel.add_child(row)

	var tint: Color = TYPE_COLORS[c["call_type"]]
	row.add_child(_pill(str(c["type_label"]), tint, tint.lightened(0.35), Color.WHITE, 128.0))

	var info := VBoxContainer.new()
	info.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	info.add_theme_constant_override("separation", 0)
	info.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(info)
	for l: Label in [
		_label(str(c["address"]), 14, TEXT),
		_label("%s  ·  X-ST: %s  ·  BLK %s  ·  %s" % [c["title"], x_st, c["box"], tac], 11, MUTED),
	]:
		l.clip_text = true
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		info.add_child(l)

	var dist := _label("", 13, GOLD)
	dist.custom_minimum_size = Vector2(62.0, 0.0)
	dist.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	dist.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(dist)

	# Fixed-width slots so each agency lines up down the list.
	var agencies := HBoxContainer.new()
	agencies.add_theme_constant_override("separation", 4)
	agencies.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(agencies)
	for a: String in AGENCY_STYLES:
		var st: Array = AGENCY_STYLES[a]
		var badge := _pill(a, st[0], st[1], st[2], 42.0)
		if not (c["agencies"] as PackedStringArray).has(a):
			badge.modulate.a = 0.0
		agencies.add_child(badge)

	var go := _button("DISPATCH", CRIMSON)
	go.custom_minimum_size = Vector2(92.0, 0.0)
	go.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	go.pressed.connect(dispatch_call.bind(c))
	row.add_child(go)
	_rows.append({"call": c, "panel": panel, "distance_label": dist, "button": go})
