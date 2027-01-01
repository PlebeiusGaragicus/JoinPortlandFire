class_name IncidentCommandOrders
extends CanvasLayer
## V13-B1 INCIDENT COMMAND — six-sector radio orders wheel for the Engine 9 crew, AMR and BOEC.
##
##   Open with toggle_wheel() / open_wheel(). Then pick an order:
##     - 1-6, or aim with the mouse / right stick / finger and click, press A or RT, or lift the finger.
##     - Holding the key that opened it and letting go over a sector works too; a quick tap leaves it open.
##     - Esc, right click, B, or the open key again cancels.
##   issue_order() does the same without the wheel.
##
## Add this node AFTER RadialWheelAndGamepad: later siblings get _input() first, and an open wheel must see
## keys before the gear wheel and main.gd do. The two wheels lock each other out on their own.
## Crew replies reach the radio through PFRCrewmatesController.crew_action_report. Only BOEC traffic is sent here.

signal order_issued(order_id: String, speaker: String, ack_text: String)
signal second_alarm_requested(address: String)
signal wheel_toggled(open: bool)

## [order id, who, what, hub detail, colour], clockwise from twelve o'clock; keys 1-6 in the same order
const ORDERS := [
	["hydrant", "BROOKS", "HIT HYDRANT", "5-inch supply to Engine 9", COL_GOLD],
	["attack_line", "REYES", "ADVANCE LINE", "1.75-inch line, water on the fire", COL_CRIMSON],
	["sizeup_search", "LINDHOLM", "360° / SEARCH", "Perimeter walk, entry & victims", COL_CYAN],
	["second_alarm", "REQUEST", "2ND ALARM", "BOEC box assignment", COL_CRIMSON],
	["amr_triage", "AMR", "STAGE TRIAGE", "Medic 309 to patient or curbside", COL_CYAN],
	["regroup", "ALL COMPANIES", "STANDBY", "Regroup at Engine 9", COL_GOLD],
]
const SECTOR_COUNT := 6
const SECTOR_ARC := TAU / SECTOR_COUNT
const SECTOR_HYSTERESIS := 0.08

const SECOND_ALARM_COOLDOWN_SEC := 120.0
const MUTUAL_AID_DELAY_SEC := 6.0
const MUTUAL_AID_META := "mutual_aid"
## [unit kind, model, collider size, lightbar, headlights]
const MUTUAL_AID_UNITS := [
	["mutual_engine", "res://assets_v4/engine_backup_pierce.glb", Vector3(2.58, 3.08, 9.40), Vector3(0.0, 3.0, -3.3), Vector3(0.0, 1.0, -4.7)],
	["mutual_amr", "", Vector3(2.38, 2.75, 6.75), Vector3.ZERO, Vector3.ZERO],   # built by Station9C4AndFleet
	["mutual_battalion", "res://assets_v4/v10_veh_pfr_battalion.glb", Vector3(2.02, 1.92, 5.15), Vector3(0.0, 1.95, -0.3), Vector3(0.0, 0.8, -2.6)],
]

const HOLD_MS := 250                     # Key or D-pad held this long: letting go picks the sector
const STICK_THRESHOLD := 0.35
const TRIGGER_THRESHOLD := 0.5
const MOUSE_AIM_MIN_PX := 26.0
const MOUSE_AIM_MAX_PX := 90.0
const AIM_RANGE_M := 120.0
const AIM_MIN_M := 4.0                   # Closer hits are the cab or a wall at the player's shoulder
const AIM_FIRE_RADIUS_M := 25.0          # With a fire burning, a mark this close to it overrides the crew's own aim
const AIM_CALL_RADIUS_M := 45.0
const ANIM_SEC := 0.12

const COL_GOLD := Color(1.0, 0.80, 0.30)
const COL_CRIMSON := Color(0.90, 0.13, 0.16)
const COL_CYAN := Color(0.25, 0.84, 0.98)
const COL_GLASS := Color(0.035, 0.045, 0.065, 0.66)
const COL_TEXT := Color(0.95, 0.97, 1.0)
const COL_DIM := Color(0.66, 0.73, 0.82)

const FROST_SHADER := "
shader_type canvas_item;
uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear_mipmap;
uniform float inner = 0.4;
void fragment() {
	float r = length(UV - vec2(0.5)) * 2.0;
	float edge = fwidth(r) * 1.5;
	vec3 c = vec3(0.0);
	for (int i = 0; i < 6; i++) {
		float a = float(i) * 1.0472;
		c += textureLod(screen_tex, SCREEN_UV + vec2(cos(a), sin(a)) * SCREEN_PIXEL_SIZE * 7.0, 2.5).rgb;
	}
	COLOR = vec4(c / 6.0 * 0.55, smoothstep(inner - edge, inner, r) * (1.0 - smoothstep(1.0 - edge, 1.0, r)) * COLOR.a);
}
"

var crewmates: Node                      # PFRCrewmatesController
var boec_radio: Node
var audio_mgr: Node
var radial_wheel: Node                   # Found among the siblings when left unset
var fleet: Node                          # Station9C4AndFleet, same

var _canvas: Control
var _frost: ColorRect
var _font: Font
var _font_bold: FontVariation
var _tween: Tween
var _open := false
var _opened_ms := 0
var _hovered := -1
var _mark := Vector3.INF                 # What the player was looking at when the wheel opened
var _mouse_aim := Vector2.ZERO
var _pad_device := 0
var _using_pad := false
var _trigger_down := false
var _touch_index := -1
var _redraw_t := 0.0

var _alarm_ready_ms := 0
var _alarm_call: Dictionary = {}         # A new incident may ask again right away
var _aid_due_ms := -1                    # -1 = no units on the way
var _aid_call: Dictionary = {}
var _aid_scene := Vector3.ZERO


func _init() -> void:
	layer = 28


func _ready() -> void:
	_build()


func setup(crewmates_ctrl: Node, boec_radio_ref: Node = null, audio_mgr_ref: Node = null) -> void:
	crewmates = crewmates_ctrl
	boec_radio = boec_radio_ref
	audio_mgr = audio_mgr_ref
	_build()


func _build() -> void:
	if _canvas != null:
		return
	_font = ThemeDB.fallback_font
	_font_bold = FontVariation.new()
	_font_bold.base_font = _font
	_font_bold.variation_embolden = 0.7

	_canvas = Control.new()
	_canvas.name = "OrdersCanvas"
	_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_canvas.visible = false
	_canvas.draw.connect(_draw_wheel)
	_canvas.resized.connect(_layout)

	_frost = ColorRect.new()
	_frost.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_frost.show_behind_parent = true
	var mat := ShaderMaterial.new()
	mat.shader = Shader.new()
	mat.shader.code = FROST_SHADER
	mat.set_shader_parameter("inner", _inner_ratio())
	_frost.material = mat
	_canvas.add_child(_frost)
	add_child(_canvas)
	_layout()
	set_process(false)


func _layout() -> void:
	_canvas.pivot_offset = _canvas.size * 0.5
	var r := _outer_radius()
	_frost.size = Vector2.ONE * r * 2.0
	_frost.position = _canvas.size * 0.5 - Vector2.ONE * r


func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT or what == NOTIFICATION_PAUSED:
		close_wheel(false)


func _exit_tree() -> void:
	close_wheel(false)


# =============================================================================
# WHEEL STATE
# =============================================================================

func is_open() -> bool:
	return _open


func toggle_wheel() -> void:
	if _open:
		close_wheel(false)
	else:
		open_wheel()


func open_wheel() -> void:
	if _open or not is_inside_tree():
		return
	_build()
	var radial := _find_sibling(radial_wheel, "is_wheel_open")
	radial_wheel = radial
	if radial != null:
		radial.set("external_wheel_open", true)       # Cancels the gear wheel if it is up
	_open = true
	_opened_ms = Time.get_ticks_msec()
	_hovered = -1
	_mouse_aim = Vector2.ZERO
	_touch_index = -1
	_using_pad = radial != null and radial.has_method("get_input_mode_name") and str(radial.call("get_input_mode_name")) == "gamepad"
	_trigger_down = Input.get_joy_axis(_pad_device, JOY_AXIS_TRIGGER_RIGHT) > TRIGGER_THRESHOLD
	_mark = _read_mark()
	set_process(true)
	_animate(true)
	_click()
	wheel_toggled.emit(true)


## commit = true sends the highlighted order (nothing if none is); false cancels.
func close_wheel(commit: bool = false) -> void:
	if not _open:
		return
	_open = false
	if is_instance_valid(radial_wheel):
		radial_wheel.set("external_wheel_open", false)
	var pick := get_hovered_order() if commit else ""
	set_process(_aid_due_ms >= 0)
	_animate(false)
	wheel_toggled.emit(false)
	if pick != "":
		_click()
		issue_order(pick, _target_for(pick))


func get_hovered_order() -> String:
	return "" if _hovered < 0 else str(ORDERS[_hovered][0])


## Aims the wheel; up is (0, -1). A centred stick keeps the last highlight.
func set_stick_vector(v: Vector2) -> void:
	if not _open or v.length() < STICK_THRESHOLD:
		return
	var ang := v.angle() + PI * 0.5
	if _hovered >= 0 and absf(angle_difference(_hovered * SECTOR_ARC, ang)) < SECTOR_ARC * 0.5 + SECTOR_HYSTERESIS:
		return
	_set_hovered(posmod(roundi(ang / SECTOR_ARC), SECTOR_COUNT))


## Highlights a sector directly (0..5, -1 = none) without any pointer or stick input.
func set_hovered_index(idx: int) -> void:
	_build()
	_set_hovered(clampi(idx, -1, SECTOR_COUNT - 1))


## main.gd calls this for every new call: a fresh incident may strike its own second alarm at once.
func reset_second_alarm() -> void:
	_alarm_ready_ms = 0
	_alarm_call = {}
	_aid_due_ms = -1
	_aid_call = {}
	if _canvas != null:
		_canvas.queue_redraw()


func _set_hovered(idx: int) -> void:
	if idx == _hovered:
		return
	_hovered = idx
	_canvas.queue_redraw()


func _animate(opening: bool) -> void:
	if _tween:
		_tween.kill()
		_tween = null
	if not is_inside_tree() or is_queued_for_deletion():
		_canvas.visible = opening
		return
	if opening:
		if not _canvas.visible:
			_canvas.scale = Vector2.ONE * 0.86
			_canvas.modulate.a = 0.0
		_canvas.visible = true
		_canvas.queue_redraw()
	_tween = create_tween().set_parallel().set_ignore_time_scale().set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)
	_tween.tween_property(_canvas, "scale", Vector2.ONE * (1.0 if opening else 0.92), ANIM_SEC)
	_tween.tween_property(_canvas, "modulate:a", 1.0 if opening else 0.0, ANIM_SEC)
	if not opening:
		_tween.chain().tween_callback(_canvas.hide)


func _click() -> void:
	if is_instance_valid(audio_mgr) and audio_mgr.has_method("play_scba_click"):
		audio_mgr.call("play_scba_click")


func _process(delta: float) -> void:
	if _open:
		if _using_pad:
			set_stick_vector(Vector2(Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_X), Input.get_joy_axis(_pad_device, JOY_AXIS_RIGHT_Y)))
		_redraw_t += delta
		if _redraw_t > 0.5:                           # Cooldown and crew status tick over while it is up
			_redraw_t = 0.0
			_canvas.queue_redraw()
	if _aid_due_ms >= 0 and Time.get_ticks_msec() >= _aid_due_ms and _aid_models_ready():
		_spawn_mutual_aid()
	if not _open and _aid_due_ms < 0:
		set_process(false)


# =============================================================================
# INPUT (only while open; everything that could reach the game underneath is swallowed)
# =============================================================================

func _input(event: InputEvent) -> void:
	if not _open:
		return
	var used := false
	if event is InputEventKey:
		used = _handle_key(event as InputEventKey)
	elif event is InputEventJoypadButton:
		used = _handle_pad_button(event as InputEventJoypadButton)
	elif event is InputEventJoypadMotion:
		used = _handle_pad_motion(event as InputEventJoypadMotion)
	elif event is InputEventMouse:
		used = _handle_mouse(event as InputEventMouse)
	elif event is InputEventScreenTouch or event is InputEventScreenDrag:
		used = _handle_touch(event)
	if used and is_inside_tree():
		get_viewport().set_input_as_handled()


func _handle_key(event: InputEventKey) -> bool:
	_using_pad = false
	var key := event.keycode if event.keycode != KEY_NONE else event.physical_keycode
	var is_open_key := key in [KEY_QUOTELEFT, KEY_COMMA] or event.physical_keycode == KEY_QUOTELEFT
	if not event.pressed:
		if is_open_key:
			_on_open_button_released()
		return is_open_key                            # Other releases belong to whoever saw the press
	if event.echo:
		return true
	if key == KEY_ESCAPE or is_open_key:
		close_wheel(false)
		return true
	var number := -1
	if key >= KEY_1 and key <= KEY_6:
		number = key - KEY_1
	elif key >= KEY_KP_1 and key <= KEY_KP_6:
		number = key - KEY_KP_1
	if number >= 0:
		_set_hovered(number)
		close_wheel(true)
	elif key in [KEY_ENTER, KEY_KP_ENTER] and _hovered >= 0:
		close_wheel(true)
	return true


func _on_open_button_released() -> void:
	if Time.get_ticks_msec() - _opened_ms >= HOLD_MS:
		close_wheel(true)


func _handle_pad_button(event: InputEventJoypadButton) -> bool:
	_using_pad = true
	_pad_device = event.device
	if not event.pressed:
		if event.button_index == JOY_BUTTON_DPAD_LEFT:
			_on_open_button_released()
		return true
	match event.button_index:
		JOY_BUTTON_A:
			if _hovered >= 0:
				close_wheel(true)
		JOY_BUTTON_B, JOY_BUTTON_DPAD_LEFT:
			close_wheel(false)
		JOY_BUTTON_DPAD_UP:
			_set_hovered(posmod(_hovered - 1, SECTOR_COUNT) if _hovered >= 0 else 0)
		JOY_BUTTON_DPAD_DOWN:
			_set_hovered((_hovered + 1) % SECTOR_COUNT)
	return true


func _handle_pad_motion(event: InputEventJoypadMotion) -> bool:
	if absf(event.axis_value) > STICK_THRESHOLD:
		_using_pad = true
		_pad_device = event.device
	if event.axis == JOY_AXIS_TRIGGER_RIGHT:
		var down := event.axis_value > TRIGGER_THRESHOLD
		if down and not _trigger_down and _hovered >= 0:
			_trigger_down = true
			close_wheel(true)
			return true
		_trigger_down = down
	return true


func _handle_mouse(event: InputEventMouse) -> bool:
	if event.device == InputEvent.DEVICE_ID_EMULATION:
		return true                                   # The touch itself does the work
	var offset := event.position - _canvas.size * 0.5
	var captured := Input.mouse_mode == Input.MOUSE_MODE_CAPTURED
	if event is InputEventMouseMotion:
		var rel := (event as InputEventMouseMotion).relative
		if rel == Vector2.ZERO:
			return true
		_using_pad = false
		if captured:
			_mouse_aim = (_mouse_aim + rel).limit_length(MOUSE_AIM_MAX_PX)
			_aim_pixels(_mouse_aim, MOUSE_AIM_MIN_PX)
		else:
			_aim_pixels(offset, _inner_radius() * 0.5)
	elif event is InputEventMouseButton and event.is_pressed():
		var button := (event as InputEventMouseButton).button_index
		if button == MOUSE_BUTTON_LEFT:
			if not captured:
				_aim_pixels(offset, _inner_radius() * 0.5)
			close_wheel(true)
		elif button == MOUSE_BUTTON_RIGHT:
			close_wheel(false)
	return true


func _handle_touch(event: InputEvent) -> bool:
	var center := _canvas.size * 0.5
	if event is InputEventScreenTouch:
		var touch := event as InputEventScreenTouch
		if touch.pressed and _touch_index < 0:
			_touch_index = touch.index
			_aim_pixels(touch.position - center, _inner_radius())
			return true
		if not touch.pressed and touch.index == _touch_index:
			if (touch.position - center).length() > _outer_radius() * 1.15:
				_set_hovered(-1)                      # Lifted outside the wheel: cancel
			close_wheel(not touch.canceled)
			return true
		return false                                  # The button that opened the wheel must see its finger lift
	var drag := event as InputEventScreenDrag
	if drag.index != _touch_index:
		return false
	_aim_pixels(drag.position - center, _inner_radius())
	return true


func _aim_pixels(offset: Vector2, min_px: float) -> void:
	if offset.length() < min_px:
		_set_hovered(-1)
	else:
		set_stick_vector(offset.normalized())


# =============================================================================
# ORDERS
# =============================================================================

## Sends one order. Returns {ok, order_id, speaker, ack}; order_issued fires only when it was accepted.
func issue_order(order_id: String, target_pos: Vector3 = Vector3.INF, address: String = "") -> Dictionary:
	var id := order_id.strip_edges().to_lower()
	var res := {"ok": false, "speaker": "", "ack": ""}
	if id == "second_alarm":
		res = _request_second_alarm(address, target_pos)
	elif is_instance_valid(crewmates) and crewmates.has_method("execute_command_order"):
		res = crewmates.call("execute_command_order", id, target_pos)
	res["order_id"] = id
	if bool(res["ok"]):
		order_issued.emit(id, str(res["speaker"]), str(res["ack"]))
	return res


func get_second_alarm_cooldown() -> float:
	if _active_call() != _alarm_call:
		return 0.0
	return maxf(0.0, (_alarm_ready_ms - Time.get_ticks_msec()) / 1000.0)


func _active_call() -> Dictionary:
	if not is_instance_valid(crewmates):
		return {}
	var call: Variant = crewmates.get("active_call")
	return call if call is Dictionary else {}


func _request_second_alarm(address: String, target: Vector3) -> Dictionary:
	var call := _active_call()
	var addr := address.strip_edges()
	if addr == "":
		addr = str(call.get("address", call.get("name", "")))
	if call.is_empty() and addr == "":
		return _boec(false, "Negative, Engine 9 — BOEC shows no active incident to upgrade.")
	if addr == "":
		addr = "the incident"
	var wait := ceili(get_second_alarm_cooldown())
	if wait > 0:
		return _boec(false, "Engine 9, your second alarm is already out — stand by.")
	_alarm_call = call.duplicate(true)
	_alarm_ready_ms = Time.get_ticks_msec() + int(SECOND_ALARM_COOLDOWN_SEC * 1000.0)

	_aid_scene = target
	if not target.is_finite() and call.has("x") and call.has("z"):
		_aid_scene = Vector3(float(call.get("scene_x", call["x"])), 0.0, float(call.get("scene_z", call["z"])))
	fleet = _find_sibling(fleet, "spawn_responding_units")
	if fleet != null and not fleet.has_method("spawn_second_alarm_box") and _aid_scene.is_finite() and not _mutual_aid_on_scene():
		_aid_call = call.duplicate(true)
		_aid_due_ms = Time.get_ticks_msec() + int(MUTUAL_AID_DELAY_SEC * 1000.0)
		for unit: Array in MUTUAL_AID_UNITS:
			if str(unit[1]) != "" and ResourceLoader.exists(unit[1]):
				ResourceLoader.load_threaded_request(unit[1])
		set_process(true)
	second_alarm_requested.emit(addr)
	return _boec(true, "BOEC copies, second alarm box assignment for %s — mutual aid companies responding!" % addr)


func _boec(ok: bool, text: String) -> Dictionary:
	if is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
		boec_radio.call("announce_tactical_transmission", "BOEC", text)
	return {"ok": ok, "speaker": "BOEC", "ack": text}


## Passes the player's mark on only when it says more than the crew already knows.
func _target_for(order_id: String) -> Vector3:
	if not _mark.is_finite() or not is_instance_valid(crewmates):
		return Vector3.INF
	var call := _active_call()
	match order_id:
		"hydrant":
			return _mark                              # Only used when it is on a hydrant
		"attack_line":
			var fire := crewmates.call("get_burning_fire_pos") as Vector3
			if fire.is_finite():
				return _mark if _mark.distance_to(fire) <= AIM_FIRE_RADIUS_M else Vector3.INF
			if call.has("x") and call.has("z"):
				var at := Vector2(float(call.get("scene_x", call["x"])), float(call.get("scene_z", call["z"])))
				return _mark if at.distance_to(Vector2(_mark.x, _mark.z)) <= AIM_CALL_RADIUS_M else Vector3.INF
			return _mark
		"sizeup_search":
			return _mark if call.is_empty() else Vector3.INF
	return Vector3.INF


func _read_mark() -> Vector3:
	var cam := get_viewport().get_camera_3d()
	if cam == null or cam.get_world_3d() == null:
		return Vector3.INF
	var from := cam.global_position
	var q := PhysicsRayQueryParameters3D.create(from, from - cam.global_basis.z * AIM_RANGE_M)
	var skip: Array[RID] = []
	if is_instance_valid(crewmates):
		for key: String in ["player_ref", "engine9_ref"]:
			var body: Variant = crewmates.get(key)
			if is_instance_valid(body) and body is CollisionObject3D:
				skip.append((body as CollisionObject3D).get_rid())
	q.exclude = skip
	var hit := cam.get_world_3d().direct_space_state.intersect_ray(q)
	if hit.is_empty() or from.distance_to(hit["position"]) < AIM_MIN_M:
		return Vector3.INF
	return hit["position"]


func _find_sibling(known: Node, method: String) -> Node:
	if is_instance_valid(known):
		return known
	if get_parent() != null:
		for ch in get_parent().get_children():
			if ch.has_method(method):
				return ch
	return null


# =============================================================================
# SECOND ALARM UNITS (staged in the fleet, so clearing the call removes them too)
# =============================================================================

func _mutual_aid_on_scene() -> bool:
	for u: Variant in fleet.get("active_responding_units"):
		if is_instance_valid(u) and (u as Node).has_meta(MUTUAL_AID_META):
			return true
	return false


func _aid_models_ready() -> bool:
	for unit: Array in MUTUAL_AID_UNITS:
		if str(unit[1]) != "" and ResourceLoader.load_threaded_get_status(unit[1]) == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			return false
	return true


func _spawn_mutual_aid() -> void:
	_aid_due_ms = -1
	var scenes := {}
	for unit: Array in MUTUAL_AID_UNITS:              # Collect them even when cancelled, or the loads stay pending
		if str(unit[1]) != "" and ResourceLoader.load_threaded_get_status(unit[1]) == ResourceLoader.THREAD_LOAD_LOADED:
			scenes[unit[1]] = ResourceLoader.load_threaded_get(unit[1])
	if not is_instance_valid(fleet) or _active_call() != _aid_call:
		return                                        # Call cleared or replaced while they were responding
	var root := fleet.get("_responding_root") as Node3D
	if root == null:
		return
	var spots := _staging_spots(MUTUAL_AID_UNITS.size())
	for i in range(spots.size()):
		var spec: Array = MUTUAL_AID_UNITS[i]
		var at: Vector3 = spots[i]["pos"]
		var yaw: float = spots[i]["yaw"]
		var unit: Node3D
		if str(spec[1]) == "":
			unit = fleet.call("_spawn_amr_unit", "Mutual_Aid_AMR", at, yaw)
		else:
			unit = Node3D.new()
			unit.name = "Mutual_Aid_%s" % str(spec[0])
			unit.position = at
			root.add_child(unit)
			var size: Vector3 = spec[2]
			if scenes.has(spec[1]):
				var vis := (scenes[spec[1]] as PackedScene).instantiate() as Node3D
				if spec[0] == "mutual_engine":
					vis.scale = Vector3(2.58 / 3.91, 3.08 / 4.10, 1.0)    # Same mesh proportions as Engine 9
				fleet.call("_set_vis_range", vis, 340.0)
				unit.add_child(vis)
			else:
				fleet.call("_add_fallback_box", unit, Vector3(0.0, size.y * 0.5, 0.0), size, Color(0.74, 0.04, 0.04))
			fleet.call("_add_vehicle_collider", unit, "Solid_Layer3", Vector3(0.0, size.y * 0.5, 0.0), size)
			fleet.call("_attach_emergency_lights", unit, spec[0], spec[3], spec[4], true)
		fleet.call("_align_to_terrain_slope", unit, at.x, at.z, yaw)
		unit.set_meta("unit_kind", spec[0])
		unit.set_meta(MUTUAL_AID_META, true)
		(fleet.get("active_responding_units") as Array).append(unit)


## Kerb-lane spots 26-80 m from the scene, clear of buildings, rigs and the player; out of view first.
func _staging_spots(count: int) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var wd: Variant = crewmates.get("world_data")
	if not is_instance_valid(wd):
		return out
	var scene := Vector2(_aid_scene.x, _aid_scene.z)
	var taken: Array[Vector2] = []
	for key: String in ["engine9_ref", "player_ref"]:
		var n: Variant = crewmates.get(key)
		if is_instance_valid(n) and n is Node3D and (n as Node3D).is_inside_tree():
			taken.append(Vector2((n as Node3D).global_position.x, (n as Node3D).global_position.z))
	for u: Variant in fleet.get("active_responding_units"):
		if is_instance_valid(u):
			taken.append(Vector2((u as Node3D).global_position.x, (u as Node3D).global_position.z))

	var cam := get_viewport().get_camera_3d()
	var options: Array[Dictionary] = []
	for lane: Variant in wd.get("traffic_lanes"):
		var pts: Array = (lane as Dictionary).get("pts", []) if lane is Dictionary else []
		for i in range(pts.size() - 1):
			var a := Vector2(float(pts[i][0]), float(pts[i][1]))
			var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
			var length := a.distance_to(b)
			if length < 8.0 or Geometry2D.get_closest_point_to_segment(scene, a, b).distance_to(scene) > 80.0:
				continue
			var dir := (b - a) / length
			var along := 5.0
			while along < length - 4.0:
				var p := a + dir * along + Vector2(-dir.y, dir.x) * 2.4
				var d := p.distance_to(scene)
				along += 8.0
				if d < 26.0 or d > 80.0:
					continue
				var pos := Vector3(p.x, float(wd.call("sample_height", p.x, p.y)), p.y)
				var seen := cam != null and cam.is_position_in_frustum(pos + Vector3.UP)
				options.append({"pos": pos, "xz": p, "yaw": atan2(-dir.x, -dir.y), "score": d + (100.0 if seen else 0.0)})
	options.sort_custom(func(x: Dictionary, y: Dictionary) -> bool: return x["score"] < y["score"])
	for o in options:
		if out.size() >= count:
			break
		var clear := bool(crewmates.call("is_clear_of_buildings", o["xz"], 2.2))
		for t in taken:
			clear = clear and t.distance_to(o["xz"]) > 13.0
		if clear:
			out.append(o)
			taken.append(o["xz"])
	return out


# =============================================================================
# DRAWING (redrawn on change, never per frame)
# =============================================================================

func _inner_ratio() -> float:
	return 0.43


func _outer_radius() -> float:
	return minf(_canvas.size.x, _canvas.size.y) * 0.27


func _inner_radius() -> float:
	return _outer_radius() * _inner_ratio()


func _status_for(order_id: String) -> String:
	if order_id == "second_alarm":
		var wait := ceili(get_second_alarm_cooldown())
		return "DISPATCHED %d:%02d" % [wait / 60, wait % 60] if wait > 0 else ""
	if not is_instance_valid(crewmates):
		return ""
	match order_id:
		"hydrant": return "CHARGED" if bool(crewmates.get("hydrant_supply_active")) else ""
		"attack_line": return "FLOWING" if bool(crewmates.get("attack_water_flowing")) else ""
		"sizeup_search": return "360 COMPLETE" if bool(crewmates.get("sizeup_360_complete")) else ""
		"amr_triage": return "ON PATIENT" if bool(crewmates.get("amr_on_patient")) else ""
	return ""


func _draw_wheel() -> void:
	var c := _canvas
	var center := c.size * 0.5
	var r1 := _outer_radius()
	var r0 := _inner_radius()
	var k := r1 / 400.0                               # Design units: the wheel is 400 px in radius
	if k < 0.05:
		return
	for i in SECTOR_COUNT:
		if i != _hovered:
			_draw_sector(center, r0, r1, k, i, false)
	if _hovered >= 0:
		_draw_sector(center, r0, r1, k, _hovered, true)
	_draw_hub(center, r0, k)


func _draw_sector(center: Vector2, r0: float, r1: float, k: float, idx: int, hot: bool) -> void:
	var c := _canvas
	var order: Array = ORDERS[idx]
	var accent: Color = order[4]
	var mid := idx * SECTOR_ARC - PI * 0.5
	var outer := r1 * (1.05 if hot else 1.0)
	var inner := r0 + 7.0 * k
	var gap := 3.0 * k
	var pts := PackedVector2Array()
	var cols := PackedColorArray()
	var steps := 24
	for s in steps + 1:
		pts.append(center + Vector2.from_angle(lerpf(mid - SECTOR_ARC * 0.5 + gap / outer, mid + SECTOR_ARC * 0.5 - gap / outer, float(s) / steps)) * outer)
		cols.append(Color(accent.darkened(0.35), 0.80) if hot else COL_GLASS)
	for s in steps + 1:
		pts.append(center + Vector2.from_angle(lerpf(mid + SECTOR_ARC * 0.5 - gap / inner, mid - SECTOR_ARC * 0.5 + gap / inner, float(s) / steps)) * inner)
		cols.append(Color(accent.darkened(0.78), 0.86) if hot else Color(COL_GLASS, 0.86))
	c.draw_polygon(pts, cols)
	pts.append(pts[0])
	c.draw_polyline(pts, Color(accent, 0.95) if hot else Color(1.0, 1.0, 1.0, 0.16), (2.2 if hot else 1.2) * k, true)
	var half := SECTOR_ARC * 0.5 - 0.02
	if hot:
		for g in 4:
			c.draw_arc(center, outer + (6.0 + g * 4.0) * k, mid - half, mid + half, 32, Color(accent, 0.32 - g * 0.08), 5.0 * k, true)
	c.draw_arc(center, outer - 4.0 * k, mid - half, mid + half, 32, Color(accent, 1.0 if hot else 0.80), (5.0 if hot else 3.5) * k, true)

	var at := center + Vector2.from_angle(mid) * (inner + outer) * 0.5
	var num_at := at - Vector2(0.0, 48.0 * k)
	c.draw_circle(num_at, 15.0 * k, Color(accent, 1.0 if hot else 0.22))
	c.draw_arc(num_at, 15.0 * k, 0.0, TAU, 32, accent, 1.5 * k, true)
	_draw_text(str(idx + 1), num_at, 18.0 * k, 24.0 * k, Color(0.03, 0.03, 0.05) if hot else accent, true, not hot)
	_draw_text(str(order[1]), at - Vector2(0.0, 14.0 * k), 17.0 * k, 200.0 * k, COL_TEXT if hot else accent, true)
	_draw_text(str(order[2]), at + Vector2(0.0, 10.0 * k), 22.0 * k, 205.0 * k, COL_TEXT, true)
	var status := _status_for(str(order[0]))
	if status != "":
		_draw_text(status, at + Vector2(0.0, 36.0 * k), 14.0 * k, 180.0 * k, COL_GOLD, true)


func _draw_hub(center: Vector2, r0: float, k: float) -> void:
	var c := _canvas
	c.draw_circle(center, r0 - 2.0 * k, Color(0.025, 0.032, 0.048, 0.78))
	c.draw_arc(center, r0 - 2.0 * k, 0.0, TAU, 96, COL_CRIMSON, 3.5 * k, true)
	c.draw_arc(center, r0 - 9.0 * k, 0.0, TAU, 96, Color(COL_GOLD, 0.45), 1.3 * k, true)
	var width := r0 * 1.62
	_draw_text("PF&R COMMAND", center - Vector2(0.0, 84.0 * k), 15.0 * k, width * 0.7, COL_GOLD, true)
	if _hovered < 0:
		_draw_text("Issue Order", center - Vector2(0.0, 4.0 * k), 30.0 * k, width, COL_TEXT, true)
		_draw_text("Right stick, then A" if _using_pad else "Point, or press 1-6", center + Vector2(0.0, 30.0 * k), 16.0 * k, width, COL_DIM, false)
	else:
		var order: Array = ORDERS[_hovered]
		var dir := Vector2.from_angle(_hovered * SECTOR_ARC - PI * 0.5)
		var side := dir.orthogonal() * 9.0 * k
		var base := center + dir * (r0 - 20.0 * k)
		c.draw_colored_polygon(PackedVector2Array([base + side, base + dir * 13.0 * k, base - side]), order[4])
		_draw_text(str(order[1]), center - Vector2(0.0, 40.0 * k), 20.0 * k, width, order[4], true)
		_draw_text(str(order[2]), center - Vector2(0.0, 8.0 * k), 31.0 * k, width, COL_TEXT, true)
		_draw_text(str(order[3]), center + Vector2(0.0, 26.0 * k), 16.0 * k, width, COL_DIM, false)
	_draw_text("B to cancel" if _using_pad else "Esc to cancel", center + Vector2(0.0, 96.0 * k), 14.0 * k, width * 0.7, COL_DIM, false)


## Centred on `at`. Shrinks to fit max_w.
func _draw_text(text: String, at: Vector2, px: float, max_w: float, col: Color, bold: bool, outline: bool = true) -> void:
	var font: Font = _font_bold if bold else _font
	var size := maxi(11, roundi(px))      # The compact wheel scales labels down: keep them readable
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	if w > max_w:
		size = maxi(6, floori(size * max_w / w))
		w = font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var pos := Vector2(at.x - w * 0.5, at.y + (font.get_ascent(size) - font.get_descent(size)) * 0.5)
	if outline:
		_canvas.draw_string_outline(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, maxi(2, roundi(size * 0.2)), Color(0.0, 0.0, 0.0, 0.65))
	_canvas.draw_string(font, pos, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)
