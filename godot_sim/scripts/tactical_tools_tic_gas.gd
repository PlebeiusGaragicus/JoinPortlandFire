class_name TacticalToolsController
extends CanvasLayer
## V11-G3 TACTICAL FIREFIGHTING INSTRUMENTATION:
##   1. Handheld FLIR K65 / MSA Fire-Service Thermal Imaging Camera (TIC)
##      - Mode 0: OFF (0.00 ms GPU/CPU cost)
##      - Mode 1: HANDHELD PIP CORNER SCREEN (ruggedized yellow/black FLIR K65 housing at bottom-right)
##      - Mode 2: FULLSCREEN THERMAL VISOR (full-screen NFPA 1801 TI Basic Plus thermal overlay)
##      - Live NFPA telemetry: center spot reticle + spot temperature (68F..1,420F), vertical
##        150F..1200F color bar with live marker, battery gauge, FLIR K65 • PF&R E9 header,
##        pulsing "CONCEALED HOTSPOT DETECTED" warning for concealed attic fires behind drywall,
##        and 8-slot dynamic 3D->UV world heat-source projection (attic/room fire cells, patients,
##        burning vehicles) straight through walls and blinding black smoke!
##   2. Portable MSA Altair 4XR 4-Gas Combustible Detector (LEL% / CO / O2 / H2S)
##      - Auto-surfaces whenever a BOEC Natural Gas Leak (`gas_leak`) call is active, or toggled manually
##      - Live distance/smoke-based LEL% (0..85%, ALARM > 10% LEL!), CO (0..1,999 ppm), O2 (20.9..7.5%), H2S (0 ppm)
##      - V15S: at a structure fire CO and O2 are the burning room's own gas (FireZoneDynamics), at the height of the meter
##      - Spawns physical NW Natural Gas Meter & Brass Quarter-Turn Curb Shutoff Valve at incident edge
##      - Interactive `[E] Shut Off NW Natural Gas Main Valve` rotates brass valve 90 deg closed,
##        stops LEL alarm (LEL -> 0%), and emits `gas_leak_mitigated(address)`.
##      - Any number of ruptured building meters at once (register_dynamic_gas_leak), each with its own curb valve.
##        Closing one emits `dynamic_gas_leak_secured`, never `gas_leak_mitigated`: that one completes the BOEC call.

signal tic_mode_changed(mode: int)
signal gas_meter_toggled(visible: bool)
signal gas_alarm_state_changed(alarm_active: bool, lel_pct: float)
signal gas_leak_mitigated(address: String)
signal dynamic_gas_leak_secured(meter_id: int, address: String)

enum TicMode {
	OFF = 0,
	PIP = 1,
	FULLSCREEN = 2,
}

const TIC_SHADER_PATH: String = "res://shaders/thermal_tic_overlay.gdshader"
const MAX_HEAT_SPOTS: int = 8
const AMBIENT_TEMP_F: float = 68.0
const MAX_TEMP_F: float = 1420.0
const VICTIM_LABEL_RANGE_M: float = 24.0
const VICTIM_SHAPE_RANGE_M: float = 45.0
const PIP_SAMPLE_RECT := Vector4(0.24, 0.22, 0.52, 0.56)
const GAS_VALVE_INTERACT_RANGE_M: float = 4.5
const GAS_ALARM_LEL_THRESHOLD: float = 10.0
const GAS_ALARM_CO_THRESHOLD: float = 35.0
const GAS_ALARM_O2_THRESHOLD: float = 19.5
const GAS_HIGH_ALARM_LEL: int = 50
const GAS_CO_SENSOR_MAX: float = 1999.0          # the ALTAIR 4XR reads CO to 1,999 ppm
const GAS_FIRE_RANGE_M: float = 12.0
const GAS_METER_HEIGHT_M: float = 1.15           # clipped to the chest strap
const GAS_LOWER_LAYER_SHARE: float = 0.12        # smoke mixed into the air under the hot layer
const GAS_OUTDOOR_SHARE: float = 0.03            # what is left of it a step outside the wall
# Meter readout colours, all 6:1 or better on its slate screen
const GAS_COL_CRITICAL := Color("ff6b6b")
const GAS_COL_WARNING := Color("fbbf24")
const GAS_COL_SAFE := Color("4ade80")
const GAS_STROBE_HZ: float = 3.0              # WCAG 2.3.1: no more than three flashes a second
const GAS_SHUTOFF_COPY := "CLOSE CURB GAS SHUTOFF [E]"
const DYNAMIC_LEAK_RANGE_M: float = 45.0
const DYNAMIC_LEAK_SHOW_M: float = 60.0          # the meter comes up by itself this close to an open ruptured meter
const CHIRP_SAMPLE_RATE: int = 22050

# External scene references (all optional / duck-typed for clean decoupled integration)
var world_data: WorldData = null
var fire_engine: Node = null
var dispatch_manager: Node = null
var audio_manager: Node = null
var crash_physics: Node = null
var living_npcs: Node = null
var camera_override: Camera3D = null
var victim_rescue: Node = null                   # VictimSearchAndRescue

# Live TIC state
var tic_mode: int = TicMode.OFF
var spot_temp_f: float = AMBIENT_TEMP_F
var max_visible_temp_f: float = AMBIENT_TEMP_F
var concealed_hotspot_detected: bool = false
var active_hotspot_count: int = 0
var battery_pct: float = 94.0

# Live 4-Gas Detector & Gas Leak state
var gas_meter_manual_visible: bool = false
var gas_meter_visible: bool = false
var gas_leak_active: bool = false
var gas_valve_closed: bool = false
var gas_leak_address: String = ""
var gas_leak_pos: Vector3 = Vector3.ZERO
var lel_pct: float = 0.0
var co_ppm: float = 0.0
var o2_pct: float = 20.9
var h2s_ppm: float = 0.0
## Ruptured building meters: id -> {"pos", "addr", "valve_pos", "closed", "burning", "node", "pivot", "ring", "ring_mat"}
var _dynamic_leaks: Dictionary = {}
var _dynamic_near: bool = false
var gas_alarm_active: bool = false

var _hud_visible: bool = true
var _is_setup: bool = false
var _clock: float = 0.0
var _chirp_timer: float = 0.0
var _dispatch_poll_timer: float = 0.0
var _last_dispatch_key: String = ""
var _auto_scan_done: bool = false

# Pre-allocated buffers (zero per-frame allocations while TIC is running)
var _heat_spots: PackedVector4Array = PackedVector4Array()
var _custom_heat_sources: Dictionary = {}  # id -> {"pos", "temp_c", "radius_m", "kind", "concealed"}
var _candidates: Array[Dictionary] = []
var _victim_marks: Array[Dictionary] = []  # projected body shapes of this frame, drawn by _TicVictimOverlay

# Shaders & UI nodes
var _tic_shader: Shader = null
var _tic_pip_mat: ShaderMaterial = null
var _tic_full_mat: ShaderMaterial = null

var _root: Control = null

# Fullscreen TIC Visor nodes
var _full_root: Control = null
var _full_rect: ColorRect = null
var _full_reticle: _TicReticleOverlay = null
var _full_victims: _TicVictimOverlay = null
var _full_temp_bar: _NfpaTempBar = null
var _full_temp_lbl: Label = null
var _full_hdr_lbl: Label = null
var _full_battery: _BatteryIcon = null
var _full_concealed_banner: PanelContainer = null
var _full_concealed_lbl: Label = null

# Handheld PIP FLIR K65 nodes
var _pip_root: PanelContainer = null
var _pip_screen_rect: ColorRect = null
var _pip_reticle: _TicReticleOverlay = null
var _pip_victims: _TicVictimOverlay = null
var _pip_temp_bar: _NfpaTempBar = null
var _pip_temp_lbl: Label = null
var _pip_battery: _BatteryIcon = null
var _pip_concealed_banner: PanelContainer = null
var _pip_concealed_lbl: Label = null

# Ruggedized Yellow MSA Altair 4XR 4-Gas Meter nodes
var _gas_root: PanelContainer = null
var _gas_led_l: ColorRect = null
var _gas_led_r: ColorRect = null
var _gas_lel_val: Label = null
var _gas_co_val: Label = null
var _gas_o2_val: Label = null
var _gas_h2s_val: Label = null
var _gas_alarm_strip: PanelContainer = null
var _gas_alarm_lbl: Label = null
var _gas_status_lbl: Label = null

# 3D NW Natural Gas Meter & Brass Quarter-Turn Shutoff Valve nodes
var _gas_valve_node: Node3D = null
var _valve_handle_pivot: Node3D = null
var _valve_ring_mesh: MeshInstance3D = null
var _valve_ring_mat: StandardMaterial3D = null
var _valve_hiss_mesh: MeshInstance3D = null
var _valve_target_angle: float = 0.0
var _valve_current_angle: float = 0.0

# Optional lightweight piezo chirp fallback player (used only if audio_mgr lacks play_gas_meter_chirp)
var _fallback_chirp_player: AudioStreamPlayer = null
var _fallback_chirp_wav: AudioStreamWAV = null
var _fallback_clunk_wav: AudioStreamWAV = null


# =============================================================================
# VECTOR OVERLAY SUB-CONTROLS (Crisp Retina Vector Graphics, Zero External PNGs)
# =============================================================================

class _TicReticleOverlay extends Control:
	var is_pip: bool = false
	var spot_temp_f: float = 68.0
	var concealed: bool = false

	func _draw() -> void:
		var sz := size
		if sz.x < 10.0 or sz.y < 10.0:
			return
		var ctr := sz * 0.5
		var half := 16.0 if is_pip else 26.0
		var corner := 6.0 if is_pip else 10.0
		var gap := 4.0 if is_pip else 6.0
		var arm := 9.0 if is_pip else 14.0
		var col := Color(1.0, 0.28, 0.20, 0.95) if (spot_temp_f >= 500.0 or concealed) else Color(0.96, 0.99, 1.0, 0.92)
		var shadow := Color(0.0, 0.0, 0.0, 0.72)
		var lw := 1.8 if is_pip else 2.2

		# Corner brackets (drawn with crisp dark drop-outline for readability over bright white-hot flames!)
		for pass_idx in range(2):
			var c := shadow if pass_idx == 0 else col
			var w := (lw + 2.0) if pass_idx == 0 else lw
			for sx: float in [-1.0, 1.0]:
				for sy: float in [-1.0, 1.0]:
					var p := ctr + Vector2(sx * half, sy * half)
					draw_line(p, p + Vector2(-sx * corner, 0.0), c, w, true)
					draw_line(p, p + Vector2(0.0, -sy * corner), c, w, true)
			# Center target hairlines
			draw_line(ctr + Vector2(-arm, 0.0), ctr + Vector2(-gap, 0.0), c, w, true)
			draw_line(ctr + Vector2(gap, 0.0), ctr + Vector2(arm, 0.0), c, w, true)
			draw_line(ctr + Vector2(0.0, -arm), ctr + Vector2(0.0, -gap), c, w, true)
			draw_line(ctr + Vector2(0.0, gap), ctr + Vector2(0.0, arm), c, w, true)
		draw_circle(ctr, 2.0 if is_pip else 2.6, col)


## Human shapes seen through smoke and drywall, with a small temperature marker when close enough to act on.
class _TicVictimOverlay extends Control:
	const GOLD := Color(1.0, 0.80, 0.34)
	const BODY := Color(1.0, 0.92, 0.66, 0.94)
	const CORE := Color(1.0, 0.985, 0.92, 0.96)
	## [joint a, joint b, thickness in metres], joints in VictimSearchAndRescue.JOINTS order
	const BONES: Array = [[1, 2, 0.30], [3, 4, 0.11], [4, 5, 0.09], [6, 7, 0.11], [7, 8, 0.09], [9, 10, 0.15], [10, 11, 0.11], [12, 13, 0.15], [13, 14, 0.11]]
	const HEAD_R: float = 0.125

	var is_pip: bool = false
	var sample_rect: Vector4 = Vector4(0.0, 0.0, 1.0, 1.0)
	var marks: Array[Dictionary] = []          # {"uv": PackedVector2Array, "per_m": float, "label": String}

	func show_marks(m: Array[Dictionary]) -> void:
		marks = m
		visible = not m.is_empty()
		if visible:
			queue_redraw()

	func _draw() -> void:
		if size.x < 10.0 or size.y < 10.0:
			return
		for m in marks:
			var pts := PackedVector2Array()
			for uv: Vector2 in m["uv"]:
				pts.append(Vector2((uv.x - sample_rect.x) / sample_rect.z, (uv.y - sample_rect.y) / sample_rect.w) * size)
			var px: float = float(m["per_m"]) / sample_rect.w * size.y
			_shape(pts, px * 1.75, Color(GOLD, 0.10))
			_shape(pts, px * 1.30, Color(GOLD, 0.16))
			_shape(pts, px, BODY)
			_shape(pts, px * 0.55, CORE)
			if str(m["label"]) != "":
				_marker(pts, px, str(m["label"]))

	func _shape(pts: PackedVector2Array, px: float, col: Color) -> void:
		for b: Array in BONES:
			var w := maxf(float(b[2]) * px, 1.5)
			draw_line(pts[b[0]], pts[b[1]], col, w)
			draw_circle(pts[b[0]], w * 0.5, col)
			draw_circle(pts[b[1]], w * 0.5, col)
		draw_circle(pts[0], maxf(HEAD_R * px, 2.0), col)

	func _marker(pts: PackedVector2Array, px: float, text: String) -> void:
		var box := Rect2(pts[0], Vector2.ZERO)
		for p in pts:
			box = box.expand(p)
		box = box.grow(HEAD_R * px + 5.0)
		var arm := 6.0 if is_pip else 10.0
		for c: Vector2 in [Vector2(0, 0), Vector2(1, 0), Vector2(0, 1), Vector2(1, 1)]:
			var at := box.position + box.size * c
			var into := Vector2.ONE - c * 2.0
			for pass_i in range(2):
				var col := Color(0.0, 0.0, 0.0, 0.6) if pass_i == 0 else Color(1.0, 0.90, 0.50, 0.9)
				var w := 3.0 if pass_i == 0 else 1.4
				draw_line(at, at + Vector2(into.x * arm, 0.0), col, w)
				draw_line(at, at + Vector2(0.0, into.y * arm), col, w)
		var font := ThemeDB.fallback_font
		if font == null:
			return
		var fsize := 10 if is_pip else 14
		var tw := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize).x
		var at := Vector2(clampf(box.get_center().x - tw * 0.5, 4.0, maxf(size.x - tw - 4.0, 4.0)), clampf(box.position.y - 5.0, fsize + 2.0, size.y - 4.0))
		draw_string_outline(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, 4, Color(0.0, 0.0, 0.0, 0.8))
		draw_string(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, Color(1.0, 0.95, 0.72))


class _NfpaTempBar extends Control:
	var spot_temp_f: float = 68.0
	var is_pip: bool = false

	const BAR_STOPS := [
		[0.00, Color(0.06, 0.10, 0.18)],
		[0.24, Color(0.45, 0.49, 0.55)],
		[0.42, Color(0.92, 0.94, 0.96)],
		[0.54, Color(1.00, 0.92, 0.16)],  # 500 F+ Yellow
		[0.74, Color(1.00, 0.42, 0.04)],  # 750 F+ Orange
		[0.90, Color(0.94, 0.05, 0.04)],  # 1000 F+ Crimson Red
		[1.00, Color(1.00, 0.14, 0.10)],  # 1200 F+
	]

	func _sample_bar(f: float) -> Color:
		var t := clampf(f, 0.0, 1.0)
		for i in range(BAR_STOPS.size() - 1):
			var a: Array = BAR_STOPS[i]
			var b: Array = BAR_STOPS[i + 1]
			if t <= float(b[0]):
				var u := (t - float(a[0])) / maxf(float(b[0]) - float(a[0]), 0.0001)
				return (a[1] as Color).lerp(b[1] as Color, u)
		return BAR_STOPS[BAR_STOPS.size() - 1][1]

	func _draw() -> void:
		var sz := size
		if sz.x < 10.0 or sz.y < 30.0:
			return
		var bar_w := 10.0 if is_pip else 16.0
		var pad_y := 12.0 if is_pip else 18.0
		var bar_x := sz.x - bar_w - 4.0
		var bar_h := maxf(sz.y - pad_y * 2.0, 20.0)

		# Dark recessed frame behind bar
		draw_rect(Rect2(bar_x - 2.0, pad_y - 2.0, bar_w + 4.0, bar_h + 4.0), Color(0.03, 0.04, 0.06, 0.86), true)

		# Smooth NFPA vertical gradient (bottom = 150F, top = 1200F)
		var segs := 28
		var seg_h := bar_h / float(segs)
		for i in range(segs):
			var frac := float(i) / float(segs - 1)
			var y := pad_y + bar_h - (float(i) + 1.0) * seg_h
			draw_rect(Rect2(bar_x, y, bar_w, seg_h + 0.6), _sample_bar(frac), true)

		draw_rect(Rect2(bar_x, pad_y, bar_w, bar_h), Color(0.85, 0.90, 0.95, 0.72), false, 1.0)

		# Scale labels (1200F top, 750F mid, 500F yellow threshold, 150F bottom)
		var font := ThemeDB.fallback_font
		var fsize := 9 if is_pip else 11
		var ticks := [[1.0, "1200°"], [0.57, "750°"], [0.33, "500°"], [0.0, "150°"]]
		for tk: Array in ticks:
			var frac := float(tk[0])
			var ty := pad_y + bar_h * (1.0 - frac)
			draw_line(Vector2(bar_x - 4.0, ty), Vector2(bar_x, ty), Color(0.95, 0.97, 1.0, 0.85), 1.2)
			if font != null:
				draw_string(font, Vector2(0.0, ty + 3.5), str(tk[1]), HORIZONTAL_ALIGNMENT_RIGHT, bar_x - 6.0, fsize, Color(0.95, 0.97, 1.0, 0.92))

		# Live moving temperature caret arrow along left side of bar
		var norm := clampf((spot_temp_f - 150.0) / (1200.0 - 150.0), 0.0, 1.0)
		var cy := pad_y + bar_h * (1.0 - norm)
		var tri := PackedVector2Array([
			Vector2(bar_x - 1.0, cy),
			Vector2(bar_x - (7.0 if is_pip else 9.0), cy - (4.0 if is_pip else 5.5)),
			Vector2(bar_x - (7.0 if is_pip else 9.0), cy + (4.0 if is_pip else 5.5)),
		])
		draw_colored_polygon(tri, Color(1.0, 0.96, 0.25) if spot_temp_f >= 500.0 else Color.WHITE)


class _BatteryIcon extends Control:
	var pct: float = 94.0

	func _draw() -> void:
		var w := size.x - 4.0
		var h := size.y - 4.0
		if w < 10.0 or h < 6.0:
			return
		var bx := 1.0
		var by := 2.0
		draw_rect(Rect2(bx, by, w - 3.0, h), Color(0.92, 0.96, 1.0, 0.9), false, 1.2)
		draw_rect(Rect2(bx + w - 2.5, by + h * 0.28, 2.5, h * 0.44), Color(0.92, 0.96, 1.0, 0.9), true)
		var bars := clampi(ceili(pct / 25.0), 0, 4)
		var fill_col := Color(0.28, 0.94, 0.45) if pct > 35.0 else Color(1.0, 0.30, 0.20)
		var inner_w := (w - 9.0) / 4.0
		for i in range(bars):
			draw_rect(Rect2(bx + 2.5 + float(i) * (inner_w + 1.0), by + 2.0, maxf(inner_w - 0.5, 1.5), h - 4.0), fill_col, true)


# =============================================================================
# LIFECYCLE & SETUP
# =============================================================================

func _init() -> void:
	layer = 6
	name = "TacticalToolsController"
	_heat_spots.resize(MAX_HEAT_SPOTS)
	for i in range(MAX_HEAT_SPOTS):
		_heat_spots[i] = Vector4.ZERO


func _ready() -> void:
	layer = 6
	if not _is_setup:
		_build_ui_and_audio()


func _exit_tree() -> void:
	if is_instance_valid(_gas_valve_node):
		_gas_valve_node.queue_free()
		_gas_valve_node = null
	clear_all_dynamic_gas_leaks()


func setup(wd: WorldData, fire_eng: Node = null, dispatch_mgr: Node = null, audio_mgr: Node = null) -> void:
	world_data = wd
	fire_engine = fire_eng
	dispatch_manager = dispatch_mgr
	audio_manager = audio_mgr
	if not _is_setup:
		_build_ui_and_audio()
	_is_setup = true
	_sync_tic_visibility()
	_sync_gas_meter_visibility()


func set_extra_sources(crash_phys: Node = null, npcs: Node = null) -> void:
	crash_physics = crash_phys
	living_npcs = npcs


## VictimSearchAndRescue, or anything with get_victim_heat_signatures(). Pass null to disconnect.
func set_victim_rescue_controller(vctrl: Node) -> void:
	victim_rescue = vctrl


func set_camera_override(cam: Camera3D) -> void:
	camera_override = cam


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	visible = vis
	if _root != null:
		_root.visible = vis


func is_hud_visible() -> bool:
	return _hud_visible


# =============================================================================
# 1. THERMAL IMAGING CAMERA (TIC) PUBLIC API
# =============================================================================

func toggle_tic() -> int:
	set_tic_mode((tic_mode + 1) % 3)
	return tic_mode


func set_tic_mode(mode: int) -> void:
	var clamped := clampi(mode, TicMode.OFF, TicMode.FULLSCREEN)
	if clamped == tic_mode and _is_setup:
		_sync_tic_visibility()
		return
	tic_mode = clamped
	if tic_mode == TicMode.OFF:
		concealed_hotspot_detected = false
		active_hotspot_count = 0
		_victim_marks.clear()
		spot_temp_f = AMBIENT_TEMP_F
	_sync_tic_visibility()
	tic_mode_changed.emit(tic_mode)


func get_tic_mode() -> int:
	return tic_mode


func register_heat_source(id: String, world_pos: Vector3, temp_c: float, radius_m: float = 0.85,
		kind: String = "patient", concealed: bool = false) -> void:
	_custom_heat_sources[id] = {
		"pos": world_pos,
		"temp_c": temp_c,
		"radius_m": maxf(radius_m, 0.25),
		"kind": kind,
		"concealed": concealed,
	}


func unregister_heat_source(id: String) -> void:
	_custom_heat_sources.erase(id)


func clear_custom_heat_sources() -> void:
	_custom_heat_sources.clear()


func get_tic_telemetry() -> Dictionary:
	return {
		"mode": tic_mode,
		"spot_temp_f": spot_temp_f,
		"spot_temp_c": (spot_temp_f - 32.0) / 1.8,
		"max_temp_f": max_visible_temp_f,
		"concealed_hotspot": concealed_hotspot_detected,
		"hotspot_count": active_hotspot_count,
		"heat_spots": _heat_spots.duplicate(),
		"battery_pct": battery_pct,
		"victims_in_view": _victim_marks.size(),
	}


# =============================================================================
# 2. 4-GAS DETECTOR & INTERACTIVE GAS MAIN SHUTOFF PUBLIC API
# =============================================================================

func toggle_gas_meter() -> bool:
	gas_meter_manual_visible = not gas_meter_manual_visible
	_sync_gas_meter_visibility()
	gas_meter_toggled.emit(gas_meter_visible)
	return gas_meter_visible


func set_gas_meter_visible(vis: bool) -> void:
	gas_meter_manual_visible = vis
	_sync_gas_meter_visibility()
	gas_meter_toggled.emit(gas_meter_visible)


func is_gas_meter_visible() -> bool:
	return gas_meter_visible


func start_gas_leak_incident(world_pos: Vector3, address: String = "") -> Node3D:
	gas_leak_active = true
	gas_valve_closed = false
	gas_leak_pos = world_pos
	gas_leak_address = address if not address.is_empty() else (
		world_data.find_nearest_street(world_pos.x, world_pos.z) if world_data != null else "SE Portland FMA 09"
	)
	_valve_target_angle = 0.0
	_valve_current_angle = 0.0
	var valve_pos := _compute_valve_edge_position(world_pos)
	_spawn_or_place_gas_valve(valve_pos)
	_sync_gas_meter_visibility()
	return _gas_valve_node


func clear_gas_leak_incident() -> void:
	gas_leak_active = false
	gas_valve_closed = false
	gas_leak_address = ""
	if is_instance_valid(_gas_valve_node):
		_gas_valve_node.queue_free()
		_gas_valve_node = null
		_valve_handle_pivot = null
		_valve_ring_mesh = null
		_valve_ring_mat = null
		_valve_hiss_mesh = null
	_sync_gas_meter_visibility()


func get_gas_valve_node() -> Node3D:
	return _gas_valve_node if is_instance_valid(_gas_valve_node) else null


func _valve_world_pos() -> Vector3:
	if not is_instance_valid(_gas_valve_node):
		return gas_leak_pos
	return _gas_valve_node.global_position if _gas_valve_node.is_inside_tree() else _gas_valve_node.position


## A building meter has been sheared off. `valve_pos` is where its curb valve goes. Registering an id again replaces it.
func register_dynamic_gas_leak(id: int, pos: Vector3, addr: String, valve_pos: Vector3) -> void:
	clear_dynamic_gas_leak(id)
	var leak := {"pos": pos, "addr": addr, "valve_pos": valve_pos, "closed": false, "burning": false}
	leak.merge(_build_curb_valve(valve_pos))
	_dynamic_leaks[id] = leak
	_update_dynamic_near()


## Forgets a leak and removes its curb valve.
func clear_dynamic_gas_leak(id: int) -> void:
	if not _dynamic_leaks.has(id):
		return
	var node: Variant = _dynamic_leaks[id]["node"]
	if is_instance_valid(node):
		(node as Node).queue_free()
	_dynamic_leaks.erase(id)
	_settle_if_gas_stopped()
	_update_dynamic_near()


func clear_all_dynamic_gas_leaks() -> void:
	for id: int in _dynamic_leaks.keys():
		clear_dynamic_gas_leak(id)


## A lit jet burns its own gas: far less LEL around it, but carbon monoxide instead.
func set_dynamic_gas_leak_burning(id: int, burning: bool) -> void:
	if _dynamic_leaks.has(id):
		_dynamic_leaks[id]["burning"] = burning


func has_open_dynamic_leak() -> bool:
	for leak: Dictionary in _dynamic_leaks.values():
		if not bool(leak["closed"]):
			return true
	return false


func get_open_dynamic_leak_ids() -> Array[int]:
	var out: Array[int] = []
	for id: int in _dynamic_leaks:
		if not bool(_dynamic_leaks[id]["closed"]):
			out.append(id)
	return out


func _any_gas_flowing() -> bool:
	return (gas_leak_active and not gas_valve_closed) or has_open_dynamic_leak()


## The LEL reading and its alarm stop at once when the last open source is shut.
func _settle_if_gas_stopped() -> void:
	if _any_gas_flowing():
		return
	var prev_alarm := gas_alarm_active
	lel_pct = 0.0
	gas_alarm_active = co_ppm >= GAS_ALARM_CO_THRESHOLD or o2_pct < GAS_ALARM_O2_THRESHOLD
	if prev_alarm != gas_alarm_active:
		gas_alarm_state_changed.emit(gas_alarm_active, lel_pct)
	_refresh_gas_meter_ui()


func _update_dynamic_near() -> void:
	var near := false
	var actor := _resolve_actor_position()
	for leak: Dictionary in _dynamic_leaks.values():
		if not bool(leak["closed"]) and _flat_dist(actor, leak["pos"]) < DYNAMIC_LEAK_SHOW_M:
			near = true
			break
	if near != _dynamic_near:
		_dynamic_near = near
		_sync_gas_meter_visibility()


static func _flat_dist(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


## Id of the closest open curb valve in reach, or -1.
func _dynamic_valve_in_reach(player_pos: Vector3, reach: float) -> int:
	var best := -1
	var best_d := reach
	for id: int in _dynamic_leaks:
		var leak: Dictionary = _dynamic_leaks[id]
		var vpos: Vector3 = leak["valve_pos"]
		var d := _flat_dist(player_pos, vpos)
		if not bool(leak["closed"]) and d <= best_d and absf(player_pos.y - vpos.y) <= 3.5:
			best = id
			best_d = d
	return best


## True when the BOEC incident's own valve is open, in reach, and no farther than curb valve `dyn_id`.
func _incident_valve_first(player_pos: Vector3, dyn_id: int) -> bool:
	if not gas_leak_active or gas_valve_closed or not is_instance_valid(_gas_valve_node):
		return false
	var d := _flat_dist(player_pos, _valve_world_pos())
	return d <= GAS_VALVE_INTERACT_RANGE_M and d <= _flat_dist(player_pos, _dynamic_leaks[dyn_id]["valve_pos"])


func get_gas_valve_prompt(player_pos: Vector3) -> Dictionary:
	var dyn := _dynamic_valve_in_reach(player_pos, GAS_VALVE_INTERACT_RANGE_M)
	if dyn >= 0 and not _incident_valve_first(player_pos, dyn):
		var leak: Dictionary = _dynamic_leaks[dyn]
		return {
			"found": true,
			"prompt": "[E] Close Curb Gas Shutoff — %s" % str(leak["addr"]),
			"pos": leak["valve_pos"],
			"node": leak["node"],
			"meter_id": dyn,
		}
	if not gas_leak_active or gas_valve_closed or not is_instance_valid(_gas_valve_node):
		return {"found": false, "prompt": "", "pos": Vector3.ZERO, "node": null}
	var vpos := _valve_world_pos()
	var dist := Vector2(player_pos.x - vpos.x, player_pos.z - vpos.z).length()
	var vert := absf(player_pos.y - vpos.y)
	if dist <= GAS_VALVE_INTERACT_RANGE_M and vert <= 3.5:
		return {
			"found": true,
			"prompt": "[E] Shut Off NW Natural Gas Main Valve",
			"pos": vpos,
			"node": _gas_valve_node,
		}
	return {"found": false, "prompt": "", "pos": vpos, "node": _gas_valve_node}


## Closes the nearest open valve in reach. "meter_id" is the ruptured building meter it fed, or -1 for the BOEC incident.
func shut_off_gas_valve(player_pos: Vector3) -> Dictionary:
	var dyn := _dynamic_valve_in_reach(player_pos, GAS_VALVE_INTERACT_RANGE_M + 0.5)
	if dyn >= 0 and not _incident_valve_first(player_pos, dyn):
		return _shut_dynamic_valve(dyn)
	if not gas_leak_active or not is_instance_valid(_gas_valve_node):
		return {"did": "", "message": ""}
	if gas_valve_closed:
		return {"did": "already_closed", "message": "Gas main valve already shut off."}
	var vpos := _valve_world_pos()
	var dist := Vector2(player_pos.x - vpos.x, player_pos.z - vpos.z).length()
	if dist > GAS_VALVE_INTERACT_RANGE_M + 0.5:
		return {"did": "", "message": ""}

	# Rotate brass quarter-turn curb shutoff valve 90 degrees closed!
	gas_valve_closed = true
	_valve_target_angle = PI * 0.5
	_valve_current_angle = PI * 0.5
	if is_instance_valid(_valve_handle_pivot):
		_valve_handle_pivot.rotation.y = _valve_current_angle
	if is_instance_valid(_valve_hiss_mesh):
		_valve_hiss_mesh.visible = false
	if _valve_ring_mat != null:
		_valve_ring_mat.albedo_color = Color(0.18, 0.94, 0.48, 0.55)
		_valve_ring_mat.emission = Color(0.12, 0.92, 0.45)

	# Immediately silence LEL alarm & clear LEL reading toward 0% (unless a ruptured building meter is still open)
	_settle_if_gas_stopped()
	_play_valve_clunk_sfx()

	gas_leak_mitigated.emit(gas_leak_address)
	return {
		"did": "shut_off",
		"meter_id": -1,
		"message": "Gas main secured — LEL dropping to 0%!",
	}


func _shut_dynamic_valve(id: int) -> Dictionary:
	var leak: Dictionary = _dynamic_leaks[id]
	leak["closed"] = true
	leak["burning"] = false
	if is_instance_valid(leak["pivot"]):
		(leak["pivot"] as Node3D).rotation.y = PI * 0.5
	var ring_mat: StandardMaterial3D = leak["ring_mat"]
	ring_mat.albedo_color = Color(0.18, 0.94, 0.48, 0.55)
	ring_mat.emission = Color(0.12, 0.92, 0.45)
	ring_mat.emission_energy_multiplier = 0.45
	_settle_if_gas_stopped()
	_update_dynamic_near()
	_play_valve_clunk_sfx()
	dynamic_gas_leak_secured.emit(id, str(leak["addr"]))
	return {
		"did": "shut_off",
		"meter_id": id,
		"message": "Curb valve closed — gas secured at %s" % str(leak["addr"]),
	}


func get_gas_readings() -> Dictionary:
	return {
		"lel_pct": lel_pct,
		"co_ppm": co_ppm,
		"o2_pct": o2_pct,
		"h2s_ppm": h2s_ppm,
		"alarm_active": gas_alarm_active,
		"gas_leak_active": gas_leak_active,
		"valve_closed": gas_valve_closed,
		"address": gas_leak_address,
		"open_dynamic_leaks": get_open_dynamic_leak_ids().size(),
	}


# =============================================================================
# FRAME LOOP (Zero cost when TIC is OFF and no gas leak / meter active!)
# =============================================================================

func _process(delta: float) -> void:
	var dt := minf(delta, 0.1)
	_clock += dt

	# Auto-discover optional sibling scene sources once if main.gd didn't pass them
	if not _auto_scan_done and is_inside_tree():
		_auto_scan_done = true
		_discover_optional_scene_nodes()

	# Periodically check DispatchManager for newly triggered BOEC Natural Gas Leak calls (4 Hz)
	_dispatch_poll_timer += dt
	if _dispatch_poll_timer >= 0.25:
		_dispatch_poll_timer = 0.0
		_poll_dispatch_for_gas_leak()
		if not _dynamic_leaks.is_empty():
			_update_dynamic_near()

	for leak: Dictionary in _dynamic_leaks.values():
		if not bool(leak["closed"]) and is_instance_valid(leak["ring"]):
			var beat := 0.5 + 0.5 * sin(_clock * 5.2)
			(leak["ring_mat"] as StandardMaterial3D).emission_energy_multiplier = 1.1 + 1.4 * beat
			(leak["ring"] as Node3D).scale = Vector3(1.0 + 0.08 * beat, 1.0, 1.0 + 0.08 * beat)

	# Animate subtle highlight ring / handle on active NW Natural Gas Main Valve
	if is_instance_valid(_gas_valve_node):
		if is_instance_valid(_valve_handle_pivot) and absf(_valve_current_angle - _valve_target_angle) > 0.002:
			_valve_current_angle = move_toward(_valve_current_angle, _valve_target_angle, dt * 6.0)
			_valve_handle_pivot.rotation.y = _valve_current_angle
		if is_instance_valid(_valve_ring_mesh) and _valve_ring_mat != null:
			var pulse := 0.55 + 0.45 * sin(_clock * (5.2 if not gas_valve_closed else 1.8))
			_valve_ring_mat.emission_energy_multiplier = (1.1 + 1.4 * pulse) if not gas_valve_closed else 0.45
			var s := 1.0 + 0.08 * pulse if not gas_valve_closed else 0.92
			_valve_ring_mesh.scale = Vector3(s, 1.0, s)

	# 1. TIC update — STRICTLY SKIPPED when OFF (0.00 ms GPU & CPU cost!)
	if tic_mode != TicMode.OFF:
		update_tic_frame(dt)

	# 2. 4-Gas Detector update (only when visible or gas leak active!)
	if gas_meter_visible or gas_leak_active or _dynamic_near:
		var actor_pos := _resolve_actor_position()
		update_gas_readings(actor_pos, dt)


# =============================================================================
# TIC HEAT-SOURCE PROJECTION & TELEMETRY
# =============================================================================

func update_tic_frame(delta: float, cam_arg: Camera3D = null) -> Dictionary:
	if tic_mode == TicMode.OFF:
		return get_tic_telemetry()

	var cam := cam_arg if cam_arg != null else _get_active_camera()
	var vp_size := Vector2(1600.0, 960.0)
	if is_inside_tree() and get_viewport() != null:
		var r := get_viewport().get_visible_rect().size
		if r.x > 16.0 and r.y > 16.0:
			vp_size = r
	var aspect := vp_size.x / maxf(vp_size.y, 1.0)

	# Slow realistic battery drain (~0.02%/s)
	battery_pct = maxf(18.0, battery_pct - delta * 0.015)

	# Collect all candidate 3D heat sources into _candidates
	_candidates.clear()
	_gather_fire_engine_heat_sources()
	_gather_dispatch_heat_sources()
	_gather_scene_patient_and_vehicle_sources()
	_gather_custom_heat_sources()
	_gather_victim_heat_sources()
	_victim_marks.clear()

	# Project candidates into screen UV space & prioritize concealed attic hotspots + hottest flames/patients
	var chosen_concealed: Array[Dictionary] = []
	var chosen_general: Array[Dictionary] = []
	var chosen_victims: Array[Dictionary] = []
	var best_spot_temp_f := AMBIENT_TEMP_F + sin(_clock * 1.3) * 0.4
	var peak_visible_f := best_spot_temp_f
	var saw_concealed := false

	if cam != null and is_instance_valid(cam):
		var cam_xf := cam.global_transform if cam.is_inside_tree() else cam.transform
		var cam_pos := cam_xf.origin
		var cam_fwd := -cam_xf.basis.z
		for src: Dictionary in _candidates:
			var wpos: Vector3 = src["pos"]
			var to_src := wpos - cam_pos
			var dist := to_src.length()
			if dist < 0.25 or dist > 260.0:
				continue
			var dir := to_src / dist
			var align := cam_fwd.dot(dir)
			if align <= 0.08:
				continue

			var uv := _project_world_to_uv(cam, wpos, vp_size)
			# Accept hotspots inside or near screen edges so large plumes bleed onto edge cleanly
			if uv.x < -0.22 or uv.x > 1.22 or uv.y < -0.22 or uv.y > 1.22:
				continue

			var temp_c: float = float(src["temp_c"])
			var temp_f := clampf(temp_c * 1.8 + 32.0, AMBIENT_TEMP_F, MAX_TEMP_F)
			var is_concealed: bool = bool(src["concealed"])
			var kind: String = str(src["kind"])
			var intensity := _temp_to_thermal_intensity(temp_c, kind, is_concealed)
			var radius_m: float = float(src["radius_m"])
			var rad_uv := clampf((radius_m * 0.62) / maxf(dist, 1.4), 0.024, 0.24)

			# Concealed attic fire visibility check (within active TIC viewfinder or facing toward it)
			var in_view := _uv_in_active_tic_frame(uv)
			if is_concealed and in_view and dist < 65.0 and intensity >= 0.48:
				saw_concealed = true

			if in_view:
				peak_visible_f = maxf(peak_visible_f, temp_f)

			# Center reticle spot temperature measurement (center UV = (0.5, 0.5))
			var d_ret := (uv - Vector2(0.5, 0.5)) * Vector2(aspect, 1.0)
			var ret_d := d_ret.length()
			var overlap := exp(-(ret_d * ret_d) / maxf(rad_uv * rad_uv * 1.15, 0.0008))
			# Also account for close direct angular look-at (helps tight attic cells & headless math)
			var ang_overlap := smoothstep(0.955, 0.996, align) * clampf(1.0 - dist / 55.0, 0.0, 1.0)
			var spot_w := maxf(overlap, ang_overlap * 0.85)
			if spot_w > 0.04:
				# Distance slight atmospheric IR attenuation through dense smoke
				var smoke_atten := clampf(1.0 - dist * 0.004, 0.72, 1.0)
				var measured_f := lerpf(AMBIENT_TEMP_F, temp_f * smoke_atten, clampf(spot_w, 0.0, 1.0))
				best_spot_temp_f = maxf(best_spot_temp_f, measured_f)

			var score := intensity * (1.8 if is_concealed else 1.0) * (1.0 / (0.35 + ret_d * 2.2)) * (1.0 / (1.0 + dist * 0.06))
			var item := {
				"uv": uv,
				"rad": rad_uv,
				"intensity": intensity,
				"score": score,
			}
			if kind == "victim":
				chosen_victims.append(item)
			elif is_concealed:
				chosen_concealed.append(item)
			else:
				chosen_general.append(item)

		_project_victims(cam, cam_xf, vp_size)

	chosen_concealed.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
	chosen_general.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))

	# Reserve up to 4 slots for concealed attic fires so room flames never crowd out hidden attic extension!
	# A victim's torso always gets a slot: nobody is missed because the room around them is burning.
	var filled := 0
	for it: Dictionary in chosen_victims:
		if filled >= 2:
			break
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	var max_c := mini(chosen_concealed.size(), 4)
	for i in range(max_c):
		var it := chosen_concealed[i]
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	for it: Dictionary in chosen_general:
		if filled >= MAX_HEAT_SPOTS:
			break
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	# Backfill remaining slots with any extra concealed cells
	for i in range(max_c, chosen_concealed.size()):
		if filled >= MAX_HEAT_SPOTS:
			break
		var it := chosen_concealed[i]
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	active_hotspot_count = filled
	for i in range(filled, MAX_HEAT_SPOTS):
		_heat_spots[i] = Vector4.ZERO

	# Smooth spot temp response (~140ms thermal detector response time, immediate snap if delta >= 0.08)
	var blend := clampf(1.0 - exp(-maxf(delta, 0.016) * 14.0), 0.25, 1.0)
	spot_temp_f = clampf(lerpf(spot_temp_f, best_spot_temp_f, blend), 58.0, MAX_TEMP_F)
	max_visible_temp_f = clampf(peak_visible_f, AMBIENT_TEMP_F, MAX_TEMP_F)
	concealed_hotspot_detected = saw_concealed

	# Push updated uniforms to active TIC ShaderMaterial
	var active_mat := _tic_pip_mat if tic_mode == TicMode.PIP else _tic_full_mat
	if active_mat != null:
		active_mat.set_shader_parameter("heat_spots", _heat_spots)
		active_mat.set_shader_parameter("aspect_ratio", aspect)

	_refresh_tic_ui()
	return get_tic_telemetry()


func _project_world_to_uv(cam: Camera3D, world_pos: Vector3, vp_size: Vector2) -> Vector2:
	# Primary path: native Camera3D.unproject_position() into viewport pixel coordinates
	if cam.is_inside_tree() and cam.get_viewport() != null:
		var screen_pt := cam.unproject_position(world_pos)
		if is_finite(screen_pt.x) and is_finite(screen_pt.y) and vp_size.x > 16.0 and vp_size.y > 16.0:
			var uv := Vector2(screen_pt.x / vp_size.x, screen_pt.y / vp_size.y)
			if absf(uv.x) < 10.0 and absf(uv.y) < 10.0:
				return uv
	# Analytical perspective fallback (guarantees exact projection even in minimal headless scenes)
	var cam_xf := cam.global_transform if cam.is_inside_tree() else cam.transform
	var local := cam_xf.affine_inverse() * world_pos
	var depth := maxf(-local.z, 0.05)
	var tan_half := tan(deg_to_rad(cam.fov * 0.5))
	var aspect := vp_size.x / maxf(vp_size.y, 1.0)
	var ndc_x := local.x / (depth * tan_half * aspect)
	var ndc_y := local.y / (depth * tan_half)
	return Vector2(0.5 + ndc_x * 0.5, 0.5 - ndc_y * 0.5)


func _uv_in_active_tic_frame(uv: Vector2) -> bool:
	if tic_mode == TicMode.PIP:
		return (
			uv.x >= PIP_SAMPLE_RECT.x - 0.06 and uv.x <= PIP_SAMPLE_RECT.x + PIP_SAMPLE_RECT.z + 0.06
			and uv.y >= PIP_SAMPLE_RECT.y - 0.06 and uv.y <= PIP_SAMPLE_RECT.y + PIP_SAMPLE_RECT.w + 0.06
		)
	return uv.x >= -0.05 and uv.x <= 1.05 and uv.y >= -0.05 and uv.y <= 1.05


func _temp_to_thermal_intensity(temp_c: float, kind: String, concealed: bool) -> float:
	if kind == "victim" or kind == "victim_head":
		# The overlay adds the crisp body, so the halo stays in the palette's golden-white band (two overlapping spots add up)
		return 0.48 if kind == "victim" else 0.42
	if kind == "patient" or kind == "person":
		# Warm human body (~37C / 98.6F): unmistakable bright white-hot glow through blinding black smoke!
		return clampf(0.49 + (temp_c - 34.0) * 0.012, 0.46, 0.56)
	# Fire / concealed attic / burning vehicle thermal intensity curve matching NFPA 1801 thresholds:
	#   150C (302F) -> ~0.55 white-hot
	#   260C (500F) -> ~0.64 NFPA yellow
	#   400C (752F) -> ~0.78 NFPA orange
	#   540C (1004F) -> ~0.90 NFPA crimson-red
	#   750C+ (1380F+) -> 1.00 saturated crimson peak
	var t_norm := clampf((temp_c - 40.0) / 720.0, 0.0, 1.0)
	var base := 0.48 + pow(t_norm, 0.78) * 0.52
	if concealed:
		# Concealed attic fires bleed unmistakably through drywall in yellow/orange/crimson!
		return clampf(maxf(base, 0.64), 0.62, 0.98)
	return clampf(base, 0.35, 1.0)


func _gather_fire_engine_heat_sources() -> void:
	if fire_engine == null or not is_instance_valid(fire_engine):
		return
	var raw_cells: Variant = fire_engine.get("cells")
	if typeof(raw_cells) != TYPE_ARRAY:
		return
	var cells_arr: Array = raw_cells
	for c_var: Variant in cells_arr:
		if typeof(c_var) != TYPE_DICTIONARY:
			continue
		var c: Dictionary = c_var
		var temp_c := float(c.get("temp_c", 22.0))
		var inten := float(c.get("intensity", 0.0))
		var burning := bool(c.get("burning", false))
		if not burning and temp_c < 95.0 and inten < 0.04:
			continue
		var layer_i := int(c.get("layer", 0))
		var is_open := bool(c.get("open", false))
		var is_concealed := (layer_i == 1 and not is_open)
		var eff_temp_c := maxf(temp_c, 280.0 + inten * 490.0) if burning else temp_c
		var pos: Vector3 = c.get("pos", Vector3.ZERO)
		_candidates.append({
			"pos": pos,
			"temp_c": eff_temp_c,
			"radius_m": 1.65 if is_concealed else 1.45,
			"kind": "attic_fire" if layer_i == 1 else "room_fire",
			"concealed": is_concealed,
		})


func _gather_dispatch_heat_sources() -> void:
	if dispatch_manager == null or not is_instance_valid(dispatch_manager):
		return
	var call_var: Variant = dispatch_manager.get("active_call")
	if typeof(call_var) != TYPE_DICTIONARY:
		return
	var call: Dictionary = call_var
	if call.is_empty() or _is_gas_leak_call(call):
		return
	var found_actor_patient := false
	var actors_var: Variant = dispatch_manager.get("_actors")
	if typeof(actors_var) == TYPE_ARRAY:
		for act: Variant in (actors_var as Array):
			if typeof(act) == TYPE_OBJECT and is_instance_valid(act) and str(act.get("role")) == "patient":
				var n3 := act.get("root") as Node3D
				if n3 != null and is_instance_valid(n3):
					var ppos := n3.global_position if n3.is_inside_tree() else n3.position
					_candidates.append({
						"pos": ppos + Vector3(0.0, 0.55, 0.0),
						"temp_c": 37.0,
						"radius_m": 0.90,
						"kind": "patient",
						"concealed": false,
					})
					found_actor_patient = true
	var cx := float(call.get("x", 0.0))
	var cy := float(call.get("y", world_data.sample_height(cx, float(call.get("z", 0.0))) if world_data != null else 48.6))
	var cz := float(call.get("z", 0.0))
	var ct := str(call.get("call_type", call.get("type", ""))).to_lower()
	var cat := str(call.get("category", "")).to_lower()
	if ct == "car_fire" or "vehicle fire" in cat:
		_candidates.append({
			"pos": Vector3(cx, cy + 1.25, cz),
			"temp_c": 620.0,
			"radius_m": 1.85,
			"kind": "vehicle_fire",
			"concealed": false,
		})
	elif (not found_actor_patient) and ("medical" in ct or "overdose" in ct or "medical" in cat or "ems" in cat or call.has("patient")):
		_candidates.append({
			"pos": Vector3(cx, cy + 0.65, cz),
			"temp_c": 37.2,
			"radius_m": 0.95,
			"kind": "patient",
			"concealed": false,
		})
	elif _candidates.is_empty() and ("fire" in ct or "fire" in cat or ct.is_empty()):
		# Dispatch beacon structure fire fallback when FirePropagationEngine has no cells ignited yet
		_candidates.append({
			"pos": Vector3(cx, cy + 2.4, cz),
			"temp_c": 640.0,
			"radius_m": 2.4,
			"kind": "dispatch_fire",
			"concealed": false,
		})


func _gather_scene_patient_and_vehicle_sources() -> void:
	if not is_inside_tree():
		return
	var tree := get_tree()
	if tree == null:
		return
	# Downed / trapped scene patients tagged via groups
	for grp: String in ["patients", "scene_patients", "downed_patients"]:
		for n: Node in tree.get_nodes_in_group(grp):
			if n is Node3D and is_instance_valid(n) and (n as Node3D).visible:
				_candidates.append({
					"pos": (n as Node3D).global_position + Vector3(0.0, 0.75, 0.0),
					"temp_c": 37.0,
					"radius_m": 0.85,
					"kind": "patient",
					"concealed": false,
				})
	# Burning / smoking wrecked vehicles tagged via groups
	for grp: String in ["burning_vehicles", "tic_heat_source"]:
		for n: Node in tree.get_nodes_in_group(grp):
			if n is Node3D and is_instance_valid(n) and (n as Node3D).visible:
				var tc := float(n.get_meta("thermal_temp_c", 480.0))
				var rm := float(n.get_meta("thermal_radius_m", 1.5))
				var conc := bool(n.get_meta("thermal_concealed", false))
				var kind := str(n.get_meta("thermal_kind", "vehicle_fire"))
				_candidates.append({
					"pos": (n as Node3D).global_position + Vector3(0.0, 1.0, 0.0),
					"temp_c": tc,
					"radius_m": rm,
					"kind": kind,
					"concealed": conc,
				})
	# Active MVC crash wrecks (hot engine bays & entrapped occupants)
	if crash_physics != null and is_instance_valid(crash_physics):
		var wrecks_var: Variant = crash_physics.get("_wrecks")
		if typeof(wrecks_var) == TYPE_ARRAY:
			for w: Variant in (wrecks_var as Array):
				if typeof(w) == TYPE_OBJECT and is_instance_valid(w):
					var root_v: Variant = w.get("root")
					if root_v is Node3D and is_instance_valid(root_v):
						var wpos := (root_v as Node3D).global_position
						_candidates.append({
							"pos": wpos + Vector3(0.0, 0.95, 0.0),
							"temp_c": 310.0,
							"radius_m": 1.35,
							"kind": "vehicle_fire",
							"concealed": false,
						})


func _gather_custom_heat_sources() -> void:
	for id: String in _custom_heat_sources:
		_candidates.append(_custom_heat_sources[id])


func _victim_signatures() -> Array:
	if victim_rescue == null or not is_instance_valid(victim_rescue) or not victim_rescue.has_method("get_victim_heat_signatures"):
		return []
	return (victim_rescue.call("get_victim_heat_signatures") as Array).filter(func(s: Dictionary) -> bool:
		return not bool(s.get("rescued", false)) and not bool(s.get("carried", false)))


func _gather_victim_heat_sources() -> void:
	for s: Dictionary in _victim_signatures():
		var temp_c := float(s.get("temp_c", 37.0))
		_candidates.append({"pos": s["pos"], "temp_c": temp_c, "radius_m": 0.55, "kind": "victim", "concealed": false})
		var joints: PackedVector3Array = s.get("joints", PackedVector3Array())
		if not joints.is_empty():
			_candidates.append({"pos": joints[0], "temp_c": temp_c, "radius_m": 0.26, "kind": "victim_head", "concealed": false})


func _project_victims(cam: Camera3D, cam_xf: Transform3D, vp_size: Vector2) -> void:
	## Body outlines for the overlay. A victim seen in the viewfinder within label range counts as located.
	var inv := cam_xf.affine_inverse()
	for s: Dictionary in _victim_signatures():
		var pos: Vector3 = s["pos"]
		var dist := cam_xf.origin.distance_to(pos)
		var depth := -(inv * pos).z
		if dist > VICTIM_SHAPE_RANGE_M or depth < 0.3 or not _uv_in_active_tic_frame(_project_world_to_uv(cam, pos, vp_size)):
			continue
		var near := dist <= VICTIM_LABEL_RANGE_M
		if near and _hud_visible and victim_rescue.has_method("notify_tic_spotted"):
			victim_rescue.call("notify_tic_spotted", str(s["name"]))
		var uvs := PackedVector2Array()
		for j: Vector3 in s.get("joints", PackedVector3Array()):
			if -(inv * j).z < 0.15:
				break                                # a limb is beside or behind the lens
			uvs.append(_project_world_to_uv(cam, j, vp_size))
		if uvs.size() < 15:
			continue
		_victim_marks.append({
			"uv": uvs, "per_m": 0.5 / (tan(deg_to_rad(cam.fov * 0.5)) * depth),
			"label": "VICTIM ~%d°F" % floori(float(s["temp_c"]) * 1.8 + 32.0) if near else "",
		})


# =============================================================================
# 4-GAS DETECTOR SIMULATION & DISPATCH INTEGRATION
# =============================================================================

func update_gas_readings(player_pos: Vector3, delta: float) -> Dictionary:
	var dt := maxf(delta, 0.001)

	# 1. Natural Gas LEL% from active unmitigated gas_leak incident
	var target_lel := 0.0
	if gas_leak_active and not gas_valve_closed:
		var source_pos := _valve_world_pos() if is_instance_valid(_gas_valve_node) else gas_leak_pos
		var d_leak := Vector2(player_pos.x - gas_leak_pos.x, player_pos.z - gas_leak_pos.z).length()
		var d_valve := Vector2(player_pos.x - source_pos.x, player_pos.z - source_pos.z).length()
		var d := minf(d_leak, d_valve)
		if d < 45.0:
			# 45m -> 0%, 24m -> ~11% (crosses ALARM > 10% LEL), 8m -> ~52%, <=2m -> ~78-85% LEL!
			var prox := clampf(1.0 - (d / 45.0), 0.0, 1.0)
			var plume := pow(prox, 1.65) * 82.0
			# Subtle turbulent natural-gas wind gust variation
			var gust := (sin(_clock * 2.3) * 0.6 + cos(_clock * 4.1) * 0.4) * clampf(prox * 4.5, 0.0, 3.8)
			target_lel = clampf(plume + gust, 0.0, 85.0)

	# 1B. Ruptured building meters: 100% LEL at the break, ~82% at 6 m, ~11% at 33 m. The worst one sets the reading.
	var leak_co := 0.0
	for leak: Dictionary in _dynamic_leaks.values():
		if bool(leak["closed"]):
			continue
		var d_dyn := _flat_dist(player_pos, leak["pos"])
		if d_dyn >= DYNAMIC_LEAK_RANGE_M:
			continue
		var prox_dyn := 1.0 - d_dyn / DYNAMIC_LEAK_RANGE_M
		var gust_dyn := (sin(_clock * 2.3) * 0.6 + cos(_clock * 4.1) * 0.4) * clampf(prox_dyn * 4.5, 0.0, 3.0)
		var plume_dyn := pow(prox_dyn, 1.65) * 110.0 + gust_dyn
		if bool(leak["burning"]):
			plume_dyn *= 0.22
			leak_co = maxf(leak_co, 95.0 * clampf(1.0 - d_dyn / 14.0, 0.0, 1.0))
		target_lel = maxf(target_lel, clampf(plume_dyn, 0.0, 100.0))

	# 2. Carbon Monoxide (CO ppm) inside/near active structure fire smoke!
	var target_co := 0.0
	var fire_o2 := 20.9
	var measured := false                            # from the gas model, which has its own oxygen
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_vvdc_state") \
			and fire_engine.has_method("get_active_compartment_info"):
		var air := _sample_fire_gas(player_pos)
		target_co = air.x
		fire_o2 = air.y
		measured = true
	elif fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_fire_status"):
		var st: Dictionary = fire_engine.call("get_fire_status")
		if bool(st.get("active", false)):
			var fcenter: Vector3 = fire_engine.call("get_fire_center") if fire_engine.has_method("get_fire_center") else Vector3.ZERO
			var d_fire := player_pos.distance_to(fcenter)
			var active_cells := float(st.get("active_cells", 0))
			var fire_scale := clampf(0.35 + active_cells / 14.0, 0.35, 1.0)
			if d_fire < 32.0:
				# Inside active smoke (<12m): climbs into 120..450 ppm!
				var smoke_p := clampf(1.0 - (d_fire / 32.0), 0.0, 1.0)
				var interior_boost := 1.0 + smoothstep(14.0, 5.5, d_fire) * 0.65
				target_co = clampf(pow(smoke_p, 1.25) * 285.0 * fire_scale * interior_boost, 0.0, 450.0)
	elif dispatch_manager != null and is_instance_valid(dispatch_manager):
		var call_var: Variant = dispatch_manager.get("active_call")
		if typeof(call_var) == TYPE_DICTIONARY:
			var call: Dictionary = call_var
			if not call.is_empty() and not _is_gas_leak_call(call):
				var fpos := Vector3(float(call.get("x", 0.0)), float(call.get("y", 48.6)), float(call.get("z", 0.0)))
				var df := player_pos.distance_to(fpos)
				if df < 24.0:
					target_co = clampf(pow(1.0 - df / 24.0, 1.3) * 260.0, 0.0, 320.0)

	var displacing_co := leak_co if measured else maxf(target_co, leak_co)
	target_co = maxf(target_co, leak_co)

	# 3. Oxygen (O2%): displaced by a gas plume (20.9% down to 18.8%), or burned up in the fire room, whichever is lower
	var displacement := clampf((displacing_co / 450.0) * 1.65 + (target_lel / 85.0) * 1.55, 0.0, 2.1)
	var target_o2 := minf(clampf(20.9 - displacement, 18.8, 20.9), fire_o2)

	# 4. H2S stays 0 ppm for standard Portland natural gas / structural smoke
	var target_h2s := 0.0

	# Smooth electrochemical/catalytic sensor lag (fast purge when shut off!)
	var flowing := _any_gas_flowing()
	var shut_off := not flowing and (gas_valve_closed or not _dynamic_leaks.is_empty())
	var lel_rate := 5.5 if shut_off else 2.8
	var k_lel := clampf(1.0 - exp(-dt * lel_rate), 0.0, 1.0)
	var k_gas := clampf(1.0 - exp(-dt * 2.4), 0.0, 1.0)
	lel_pct = lerpf(lel_pct, target_lel, k_lel)
	if shut_off and lel_pct < 0.25:
		lel_pct = 0.0
	co_ppm = lerpf(co_ppm, target_co, k_gas)
	if co_ppm < 0.5 and target_co <= 0.0:
		co_ppm = 0.0
	o2_pct = lerpf(o2_pct, target_o2, k_gas)
	h2s_ppm = lerpf(h2s_ppm, target_h2s, k_gas)

	var prev_alarm := gas_alarm_active
	gas_alarm_active = (
		(not shut_off and lel_pct > GAS_ALARM_LEL_THRESHOLD)
		or co_ppm >= GAS_ALARM_CO_THRESHOLD
		or o2_pct < GAS_ALARM_O2_THRESHOLD
	)
	if gas_alarm_active != prev_alarm:
		gas_alarm_state_changed.emit(gas_alarm_active, lel_pct)

	# Audio alarm chirp when LEL > 10% (or CO/O2 alarm)
	if gas_alarm_active:
		var alarm_norm := clampf(maxf(lel_pct / 60.0, co_ppm / 300.0), 0.25, 1.0)
		var period := lerpf(0.62, 0.26, alarm_norm)
		_chirp_timer += dt
		if _chirp_timer >= period:
			_chirp_timer = 0.0
			_emit_gas_alarm_chirp(alarm_norm)
	else:
		_chirp_timer = 0.0

	_refresh_gas_meter_ui()
	return get_gas_readings()


## CO (ppm) and O2 (%) at the meter, from the gas in the burning room. The hot layer holds nearly all of it; below the layer
## and outside the walls it is thinned with fresh air, down to nothing 12 m away. Stays live after knockdown, until it clears.
func _sample_fire_gas(player_pos: Vector3) -> Vector2:
	var clean := Vector2(0.0, 20.9)
	var info: Dictionary = fire_engine.call("get_active_compartment_info")
	if not (bool(info.get("active", false)) or bool(info.get("extinguished", false))):
		return clean
	var half: Vector2 = info["half"]
	var local := (info["frame"] as Transform3D).affine_inverse() * player_pos
	var room_h := float(info["ceiling_y"]) - float(info["floor_y"])
	var gap := Vector3(maxf(absf(local.x) - half.x, 0.0), maxf(maxf(local.y - room_h, -1.0 - local.y), 0.0), maxf(absf(local.z) - half.y, 0.0)).length()
	if gap >= GAS_FIRE_RANGE_M:
		return clean
	var gas: Dictionary = fire_engine.call("get_vvdc_state")
	var share := 0.0
	if gap <= 0.0:
		var layer := float(gas.get("layer_interface_y", room_h))
		share = lerpf(GAS_LOWER_LAYER_SHARE, 1.0, smoothstep(layer - 0.20, layer + 0.20, local.y + GAS_METER_HEIGHT_M))
	else:
		share = GAS_OUTDOOR_SHARE * pow(1.0 - gap / GAS_FIRE_RANGE_M, 2.0)
	var co := clampf(float(gas.get("co_ppm", 0.0)) * share, 0.0, GAS_CO_SENSOR_MAX)
	return Vector2(co, clampf(lerpf(20.9, float(gas.get("o2_pct", 20.9)), share), 0.0, 20.9))


func _poll_dispatch_for_gas_leak() -> void:
	if dispatch_manager == null or not is_instance_valid(dispatch_manager):
		return
	var call_var: Variant = dispatch_manager.get("active_call")
	if typeof(call_var) != TYPE_DICTIONARY:
		return
	var call: Dictionary = call_var
	if call.is_empty():
		if _last_dispatch_key != "":
			_last_dispatch_key = ""
			if gas_leak_active:
				clear_gas_leak_incident()
		return
	if not _is_gas_leak_call(call):
		return
	var key := "%s|%.1f|%.1f" % [str(call.get("name", "")), float(call.get("x", 0.0)), float(call.get("z", 0.0))]
	if key == _last_dispatch_key:
		return
	var cx := float(call.get("x", 0.0))
	var cz := float(call.get("z", 0.0))
	var cy := float(call.get("y", world_data.sample_height(cx, cz) if world_data != null else 48.6))
	var call_pos := Vector3(cx, cy, cz)
	var addr := str(call.get("address", call.get("name", "SE Portland Gas Leak")))
	# Deduplicate: if start_gas_leak_incident() was already called for this active call
	# (same address or within 35 m), bind _last_dispatch_key and NEVER restart/move the valve!
	if gas_leak_active:
		var norm_active := gas_leak_address.strip_edges().to_lower()
		var norm_call := addr.strip_edges().to_lower()
		var same_addr := (
			not norm_active.is_empty()
			and not norm_call.is_empty()
			and (norm_active == norm_call or norm_active in norm_call or norm_call in norm_active)
		)
		var dist_xz := Vector2(gas_leak_pos.x - call_pos.x, gas_leak_pos.z - call_pos.z).length()
		var valve_dist_xz := Vector2(_valve_world_pos().x - call_pos.x, _valve_world_pos().z - call_pos.z).length() if is_instance_valid(_gas_valve_node) else INF
		if same_addr or dist_xz <= 35.0 or valve_dist_xz <= 35.0:
			_last_dispatch_key = key
			return
	_last_dispatch_key = key
	start_gas_leak_incident(call_pos, addr)


func _is_gas_leak_call(call: Dictionary) -> bool:
	for k: String in ["type", "kind", "call_type", "incident_type", "category", "name"]:
		var val := str(call.get(k, "")).to_lower()
		if val == "gas_leak" or "gas_leak" in val or "natural gas" in val or "gas leak" in val or "odor of gas" in val:
			return true
	return false


func _emit_gas_alarm_chirp(intensity: float) -> void:
	if audio_manager != null and is_instance_valid(audio_manager) and audio_manager.has_method("play_gas_meter_chirp"):
		audio_manager.call("play_gas_meter_chirp", intensity)
		return
	if _fallback_chirp_player != null and _fallback_chirp_wav != null and is_inside_tree():
		_fallback_chirp_player.stream = _fallback_chirp_wav
		_fallback_chirp_player.volume_db = lerpf(-14.0, -7.5, clampf(intensity, 0.0, 1.0))
		_fallback_chirp_player.pitch_scale = lerpf(0.96, 1.14, clampf(intensity, 0.0, 1.0))
		_fallback_chirp_player.play()


func _play_valve_clunk_sfx() -> void:
	if audio_manager != null and is_instance_valid(audio_manager):
		if audio_manager.has_method("play_hydrant_wrench"):
			audio_manager.call("play_hydrant_wrench")
			return
		if audio_manager.has_method("play_collision_bump"):
			audio_manager.call("play_collision_bump", 0.45)
			return
	if _fallback_chirp_player != null and _fallback_clunk_wav != null and is_inside_tree():
		_fallback_chirp_player.stream = _fallback_clunk_wav
		_fallback_chirp_player.volume_db = -9.0
		_fallback_chirp_player.pitch_scale = 1.0
		_fallback_chirp_player.play()


# =============================================================================
# 3D PHYSICAL NW NATURAL GAS METER & BRASS QUARTER-TURN SHUTOFF VALVE
# =============================================================================

func _compute_valve_edge_position(incident_pos: Vector3) -> Vector3:
	# Place cleanly at the curb/side edge of the incident building (~4.5m offset), grounded on DEM!
	var vx := incident_pos.x + 4.2
	var vz := incident_pos.z + 2.4
	var vy := incident_pos.y
	if world_data != null:
		vy = world_data.sample_height(vx, vz)
	return Vector3(vx, vy, vz)


func _resolve_world_parent() -> Node:
	var p := get_parent()
	if p is Node3D:
		return p
	if is_inside_tree() and get_tree().current_scene is Node3D:
		return get_tree().current_scene
	return self


func _spawn_or_place_gas_valve(world_pos: Vector3) -> void:
	if is_instance_valid(_gas_valve_node):
		if _gas_valve_node.is_inside_tree():
			_gas_valve_node.global_position = world_pos
		else:
			_gas_valve_node.position = world_pos
		if is_instance_valid(_valve_handle_pivot):
			_valve_handle_pivot.rotation.y = 0.0
		if is_instance_valid(_valve_hiss_mesh):
			_valve_hiss_mesh.visible = true
		if _valve_ring_mat != null:
			_valve_ring_mat.albedo_color = Color(1.0, 0.78, 0.08, 0.65)
			_valve_ring_mat.emission = Color(1.0, 0.66, 0.05)
		return

	var root := Node3D.new()
	root.name = "NWNaturalGasMainValve"
	_resolve_world_parent().add_child(root)
	if root.is_inside_tree():
		root.global_position = world_pos
	else:
		root.position = world_pos
	_gas_valve_node = root

	# Shared lean PBR materials (zero shadow-casting lights, pure material craft)
	var mat_pad := _pbr_mat(Color(0.56, 0.57, 0.56), 0.88, 0.0)
	var mat_pipe := _pbr_mat(Color(0.42, 0.45, 0.48), 0.42, 0.68)
	var mat_meter := _pbr_mat(Color(0.58, 0.61, 0.64), 0.46, 0.42)
	var mat_yellow := _pbr_mat(Color(0.95, 0.76, 0.06), 0.34, 0.08, Color(0.95, 0.72, 0.05), 0.35)
	var mat_brass := _pbr_mat(Color(0.84, 0.66, 0.22), 0.26, 0.88, Color(0.86, 0.66, 0.16), 0.22)
	var mat_glass := _pbr_mat(Color(0.14, 0.18, 0.20), 0.12, 0.15)
	var mat_red_tag := _pbr_mat(Color(0.86, 0.14, 0.10), 0.38, 0.05, Color(0.90, 0.16, 0.10), 0.45)

	# 1. Concrete utility meter pad
	_add_box_mesh(root, "ConcretePad", Vector3(0.70, 0.08, 0.50), Vector3(0.0, 0.04, 0.0), mat_pad)

	# 2. High-visibility safety-yellow NW Natural protective bollard post
	_add_cyl_mesh(root, "YellowBollard", 0.055, 0.055, 0.96, Vector3(-0.34, 0.48, 0.16), mat_yellow)
	_add_cyl_mesh(root, "BollardCap", 0.060, 0.060, 0.06, Vector3(-0.34, 0.97, 0.16), mat_red_tag)

	# 3. Underground steel service riser + regulator elbow + house feed manifold
	_add_cyl_mesh(root, "ServiceRiser", 0.026, 0.026, 0.74, Vector3(-0.14, 0.37, 0.0), mat_pipe)
	_add_cyl_mesh(root, "RegulatorBell", 0.075, 0.075, 0.09, Vector3(-0.14, 0.76, 0.0), mat_meter)
	_add_box_mesh(root, "ManifoldBar", Vector3(0.32, 0.045, 0.045), Vector3(0.02, 0.84, 0.0), mat_pipe)
	_add_cyl_mesh(root, "HouseReturnPipe", 0.024, 0.024, 0.80, Vector3(0.18, 0.44, 0.0), mat_pipe)

	# 4. Authentic NW Natural cast-aluminum residential/commercial gas meter box + dial window
	_add_box_mesh(root, "MeterHousing", Vector3(0.28, 0.34, 0.20), Vector3(0.02, 0.62, 0.0), mat_meter)
	_add_box_mesh(root, "MeterDialGlass", Vector3(0.13, 0.08, 0.02), Vector3(0.02, 0.68, 0.105), mat_glass)
	_add_box_mesh(root, "UtilityStripe", Vector3(0.24, 0.05, 0.015), Vector3(0.02, 0.52, 0.104), mat_yellow)

	# 5. Brass Quarter-Turn Curb Shutoff Valve Body + Rotatable 90-deg T-Lug Handle!
	_add_cyl_mesh(root, "BrassValveBody", 0.044, 0.044, 0.12, Vector3(-0.14, 0.52, 0.0), mat_brass)
	var pivot := Node3D.new()
	pivot.name = "BrassQuarterTurnHandle"
	pivot.position = Vector3(-0.14, 0.52, 0.055)
	root.add_child(pivot)
	_valve_handle_pivot = pivot
	# Handle bar aligned parallel (0 deg) when OPEN, rotates 90 deg perpendicular when CLOSED!
	_add_box_mesh(pivot, "ValveStem", Vector3(0.036, 0.036, 0.05), Vector3(0.0, 0.0, 0.015), mat_brass)
	_add_box_mesh(pivot, "ValveLugBar", Vector3(0.038, 0.17, 0.028), Vector3(0.0, 0.0, 0.045), mat_brass)
	_add_box_mesh(pivot, "ValveLockTab", Vector3(0.052, 0.042, 0.018), Vector3(0.0, 0.06, 0.048), mat_yellow)

	# 6. Visual highlight ring around meter/valve (yellow pulsing when OPEN -> emerald when CLOSED)
	var ring_mi := MeshInstance3D.new()
	ring_mi.name = "ValveHighlightRing"
	var torus := TorusMesh.new()
	torus.inner_radius = 0.44
	torus.outer_radius = 0.52
	torus.rings = 18
	torus.ring_segments = 8
	ring_mi.mesh = torus
	ring_mi.position = Vector3(0.0, 0.10, 0.0)
	ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_valve_ring_mat = StandardMaterial3D.new()
	_valve_ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_valve_ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_valve_ring_mat.albedo_color = Color(1.0, 0.78, 0.08, 0.65)
	_valve_ring_mat.emission_enabled = true
	_valve_ring_mat.emission = Color(1.0, 0.66, 0.05)
	_valve_ring_mat.emission_energy_multiplier = 1.8
	ring_mi.material_override = _valve_ring_mat
	root.add_child(ring_mi)
	_valve_ring_mesh = ring_mi

	# 7. Subtle translucent escaping gas shimmer cone above riser (disappears when valve is shut!)
	var hiss_mi := MeshInstance3D.new()
	hiss_mi.name = "GasLeakPlumeHint"
	var cone := CylinderMesh.new()
	cone.top_radius = 0.24
	cone.bottom_radius = 0.03
	cone.height = 0.85
	cone.radial_segments = 12
	hiss_mi.mesh = cone
	hiss_mi.position = Vector3(-0.14, 1.18, 0.0)
	hiss_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var hmat := StandardMaterial3D.new()
	hmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	hmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	hmat.albedo_color = Color(0.95, 0.90, 0.45, 0.18)
	hiss_mi.material_override = hmat
	root.add_child(hiss_mi)
	_valve_hiss_mesh = hiss_mi

	# 8. StaticBody3D collider for physical solid presence & interaction raycasts (Layer 5 = Props)
	var sb := StaticBody3D.new()
	sb.name = "GasMeterCollider"
	sb.collision_layer = 16
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(0.82, 1.05, 0.56)
	cs.shape = bx
	cs.position = Vector3(-0.04, 0.52, 0.04)
	sb.add_child(cs)
	root.add_child(sb)


## Cast-iron curb box with a quarter-turn brass stem, set in the planting strip for one ruptured building meter.
func _build_curb_valve(world_pos: Vector3) -> Dictionary:
	var root := Node3D.new()
	root.name = "CurbGasShutoff"
	_resolve_world_parent().add_child(root)
	if root.is_inside_tree():
		root.global_position = world_pos
	else:
		root.position = world_pos
	var iron := _pbr_mat(Color(0.20, 0.21, 0.22), 0.72, 0.55)
	var yellow := _pbr_mat(Color(0.95, 0.76, 0.06), 0.40, 0.05, Color(0.95, 0.72, 0.05), 0.35)
	var brass := _pbr_mat(Color(0.84, 0.66, 0.22), 0.26, 0.88, Color(0.86, 0.66, 0.16), 0.22)
	_add_cyl_mesh(root, "CurbBox", 0.17, 0.19, 0.40, Vector3(0.0, -0.13, 0.0), iron)
	_add_cyl_mesh(root, "LidRing", 0.145, 0.145, 0.02, Vector3(0.0, 0.075, 0.0), yellow)
	_add_cyl_mesh(root, "ValveStem", 0.030, 0.030, 0.34, Vector3(0.0, 0.24, 0.0), brass)
	var pivot := Node3D.new()
	pivot.name = "CurbValveHandle"
	pivot.position = Vector3(0.0, 0.43, 0.0)
	root.add_child(pivot)
	_add_box_mesh(pivot, "HandleBar", Vector3(0.34, 0.035, 0.045), Vector3.ZERO, brass)
	_add_box_mesh(pivot, "HandleTip", Vector3(0.05, 0.045, 0.055), Vector3(0.16, 0.0, 0.0), yellow)
	var torus := TorusMesh.new()
	torus.inner_radius = 0.38
	torus.outer_radius = 0.45
	torus.rings = 18
	torus.ring_segments = 8
	var ring := MeshInstance3D.new()
	ring.name = "CurbValveRing"
	ring.mesh = torus
	ring.position = Vector3(0.0, 0.10, 0.0)
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var ring_mat := StandardMaterial3D.new()
	ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ring_mat.albedo_color = Color(1.0, 0.78, 0.08, 0.65)
	ring_mat.emission_enabled = true
	ring_mat.emission = Color(1.0, 0.66, 0.05)
	ring.material_override = ring_mat
	root.add_child(ring)
	return {"node": root, "pivot": pivot, "ring": ring, "ring_mat": ring_mat}


func _pbr_mat(col: Color, rough: float, metal: float, emit := Color.BLACK, emit_e: float = 0.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	if emit_e > 0.0:
		m.emission_enabled = true
		m.emission = emit
		m.emission_energy_multiplier = emit_e
	return m


func _add_box_mesh(parent: Node3D, nm: String, sz: Vector3, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = nm
	var bm := BoxMesh.new()
	bm.size = sz
	mi.mesh = bm
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _add_cyl_mesh(parent: Node3D, nm: String, rt: float, rb: float, h: float, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = nm
	var cm := CylinderMesh.new()
	cm.top_radius = rt
	cm.bottom_radius = rb
	cm.height = h
	cm.radial_segments = 12
	mi.mesh = cm
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


# =============================================================================
# UI CONSTRUCTION (FLIR K65 PIP + FULLSCREEN VISOR + MSA ALTAIR 4XR 4-GAS METER)
# =============================================================================

func _build_ui_and_audio() -> void:
	_tic_shader = load(TIC_SHADER_PATH) as Shader
	if _tic_shader == null:
		push_warning("TacticalToolsController: could not load " + TIC_SHADER_PATH)

	_tic_full_mat = ShaderMaterial.new()
	_tic_full_mat.shader = _tic_shader
	_tic_full_mat.set_shader_parameter("mode_pip", 0.0)
	_tic_full_mat.set_shader_parameter("sample_rect", Vector4(0.0, 0.0, 1.0, 1.0))
	_tic_full_mat.set_shader_parameter("heat_spots", _heat_spots)

	_tic_pip_mat = ShaderMaterial.new()
	_tic_pip_mat.shader = _tic_shader
	_tic_pip_mat.set_shader_parameter("mode_pip", 1.0)
	_tic_pip_mat.set_shader_parameter("sample_rect", PIP_SAMPLE_RECT)
	_tic_pip_mat.set_shader_parameter("heat_spots", _heat_spots)

	_root = Control.new()
	_root.name = "TacticalToolsRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.visible = _hud_visible
	visible = _hud_visible
	add_child(_root)

	_build_fullscreen_tic_ui()
	_build_pip_tic_ui()
	_build_gas_meter_ui()
	_build_fallback_audio()

	_sync_tic_visibility()
	_sync_gas_meter_visibility()


func _style_box(bg: Color, border: Color, bw: int = 2, radius: int = 8, pad: int = 6) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(bw)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


func _build_fullscreen_tic_ui() -> void:
	_full_root = Control.new()
	_full_root.name = "TIC_FullscreenVisor"
	_full_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.visible = false
	_root.add_child(_full_root)

	# Fullscreen thermal shader reading live Metal framebuffer
	_full_rect = ColorRect.new()
	_full_rect.name = "ThermalScreenFull"
	_full_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_rect.color = Color.WHITE
	_full_rect.material = _tic_full_mat
	_full_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_rect)

	# Top NFPA FLIR K65 Header Bar
	var top_bar := PanelContainer.new()
	top_bar.add_theme_stylebox_override("panel", _style_box(Color(0.04, 0.05, 0.07, 0.78), Color(0.95, 0.76, 0.08, 0.75), 2, 6, 6))
	top_bar.set_anchors_preset(Control.PRESET_CENTER_TOP)
	top_bar.offset_left = -210
	top_bar.offset_right = 210
	top_bar.offset_top = 18
	top_bar.offset_bottom = 52
	top_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(top_bar)

	var hb := HBoxContainer.new()
	hb.alignment = BoxContainer.ALIGNMENT_CENTER
	hb.add_theme_constant_override("separation", 14)
	hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top_bar.add_child(hb)

	_full_hdr_lbl = Label.new()
	_full_hdr_lbl.text = "FLIR K65 • PF&R E9   |   NFPA 1801 TI BASIC+"
	_full_hdr_lbl.add_theme_font_size_override("font_size", 13)
	_full_hdr_lbl.add_theme_color_override("font_color", Color(0.98, 0.85, 0.22))
	hb.add_child(_full_hdr_lbl)

	_full_battery = _BatteryIcon.new()
	_full_battery.custom_minimum_size = Vector2(30, 16)
	_full_battery.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hb.add_child(_full_battery)

	# Pulsing Concealed Attic Hotspot Alert Banner
	_full_concealed_banner = PanelContainer.new()
	_full_concealed_banner.add_theme_stylebox_override("panel", _style_box(Color(0.45, 0.04, 0.03, 0.90), Color(1.0, 0.30, 0.14, 0.95), 2, 6, 6))
	_full_concealed_banner.set_anchors_preset(Control.PRESET_CENTER_TOP)
	_full_concealed_banner.offset_left = -205
	_full_concealed_banner.offset_right = 205
	_full_concealed_banner.offset_top = 60
	_full_concealed_banner.offset_bottom = 94
	_full_concealed_banner.visible = false
	_full_concealed_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_concealed_banner)

	_full_concealed_lbl = Label.new()
	_full_concealed_lbl.text = "▲ CONCEALED HOTSPOT DETECTED — CHECK ATTIC ▲"
	_full_concealed_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_full_concealed_lbl.add_theme_font_size_override("font_size", 13)
	_full_concealed_lbl.add_theme_color_override("font_color", Color(1.0, 0.92, 0.32))
	_full_concealed_banner.add_child(_full_concealed_lbl)

	# Center precision thermal reticle overlay
	_full_victims = _TicVictimOverlay.new()
	_full_victims.is_pip = false
	_full_victims.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_victims.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_victims.visible = false
	_full_root.add_child(_full_victims)

	_full_reticle = _TicReticleOverlay.new()
	_full_reticle.is_pip = false
	_full_reticle.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_reticle)

	# Live digital center spot temperature readout directly below center reticle
	var temp_pill := PanelContainer.new()
	temp_pill.add_theme_stylebox_override("panel", _style_box(Color(0.03, 0.04, 0.06, 0.80), Color(1.0, 1.0, 1.0, 0.38), 1, 5, 4))
	temp_pill.set_anchors_preset(Control.PRESET_CENTER)
	temp_pill.offset_left = -56
	temp_pill.offset_right = 56
	temp_pill.offset_top = 34
	temp_pill.offset_bottom = 66
	temp_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(temp_pill)

	_full_temp_lbl = Label.new()
	_full_temp_lbl.text = "68°F"
	_full_temp_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_full_temp_lbl.add_theme_font_size_override("font_size", 18)
	_full_temp_lbl.add_theme_color_override("font_color", Color(0.96, 0.98, 1.0))
	temp_pill.add_child(_full_temp_lbl)

	# Right-side vertical NFPA 150F..1200F color temperature bar
	_full_temp_bar = _NfpaTempBar.new()
	_full_temp_bar.is_pip = false
	_full_temp_bar.set_anchors_preset(Control.PRESET_CENTER_RIGHT)
	_full_temp_bar.offset_left = -82
	_full_temp_bar.offset_right = -18
	_full_temp_bar.offset_top = -170
	_full_temp_bar.offset_bottom = 170
	_full_temp_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_temp_bar)


func _build_pip_tic_ui() -> void:
	# Ruggedized yellow/black FLIR K65 handheld corner housing at bottom-right (above SimHUD bottom bar)
	_pip_root = PanelContainer.new()
	_pip_root.name = "TIC_HandheldPIP"
	_pip_root.add_theme_stylebox_override("panel", _style_box(Color(0.94, 0.75, 0.07, 0.98), Color(0.09, 0.10, 0.12, 1.0), 4, 14, 7))
	_pip_root.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_pip_root.offset_left = -362
	_pip_root.offset_right = -16
	_pip_root.offset_top = -362
	_pip_root.offset_bottom = -108
	_pip_root.visible = false
	_pip_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_pip_root)

	# Inner charcoal protective rubber bezel
	var bezel := PanelContainer.new()
	bezel.add_theme_stylebox_override("panel", _style_box(Color(0.07, 0.08, 0.10, 1.0), Color(0.24, 0.26, 0.30, 0.9), 2, 10, 6))
	bezel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pip_root.add_child(bezel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 4)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bezel.add_child(vb)

	# Top molded FLIR K65 • PF&R E9 header strip + Battery Icon
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 6)
	hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(hdr)

	var title_lbl := Label.new()
	title_lbl.text = "FLIR K65 • PF&R E9"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override("font_size", 11)
	title_lbl.add_theme_color_override("font_color", Color(0.98, 0.82, 0.16))
	hdr.add_child(title_lbl)

	var badge_lbl := Label.new()
	badge_lbl.text = "TI BASIC+"
	badge_lbl.add_theme_font_size_override("font_size", 10)
	badge_lbl.add_theme_color_override("font_color", Color(0.68, 0.86, 1.0))
	hdr.add_child(badge_lbl)

	_pip_battery = _BatteryIcon.new()
	_pip_battery.custom_minimum_size = Vector2(26, 14)
	_pip_battery.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_pip_battery)

	# Recessed Live Thermal LCD Viewport
	var screen_wrap := Control.new()
	screen_wrap.size_flags_vertical = Control.SIZE_EXPAND_FILL
	screen_wrap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	screen_wrap.clip_contents = true
	screen_wrap.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(screen_wrap)

	_pip_screen_rect = ColorRect.new()
	_pip_screen_rect.name = "ThermalScreenPIP"
	_pip_screen_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pip_screen_rect.color = Color.WHITE
	_pip_screen_rect.material = _tic_pip_mat
	_pip_screen_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_screen_rect)

	_pip_victims = _TicVictimOverlay.new()
	_pip_victims.is_pip = true
	_pip_victims.sample_rect = PIP_SAMPLE_RECT
	_pip_victims.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pip_victims.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pip_victims.visible = false
	screen_wrap.add_child(_pip_victims)

	_pip_reticle = _TicReticleOverlay.new()
	_pip_reticle.is_pip = true
	_pip_reticle.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pip_reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_reticle)

	_pip_temp_bar = _NfpaTempBar.new()
	_pip_temp_bar.is_pip = true
	_pip_temp_bar.set_anchors_preset(Control.PRESET_RIGHT_WIDE)
	_pip_temp_bar.offset_left = -50
	_pip_temp_bar.offset_right = -2
	_pip_temp_bar.offset_top = 4
	_pip_temp_bar.offset_bottom = -4
	_pip_temp_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_temp_bar)

	# Live digital spot temp pill inside bottom-center of PIP screen
	var pip_temp_bg := PanelContainer.new()
	pip_temp_bg.add_theme_stylebox_override("panel", _style_box(Color(0.03, 0.04, 0.06, 0.82), Color(1.0, 1.0, 1.0, 0.35), 1, 4, 2))
	pip_temp_bg.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	pip_temp_bg.offset_left = -44
	pip_temp_bg.offset_right = 44
	pip_temp_bg.offset_top = -28
	pip_temp_bg.offset_bottom = -4
	pip_temp_bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(pip_temp_bg)

	_pip_temp_lbl = Label.new()
	_pip_temp_lbl.text = "68°F"
	_pip_temp_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_pip_temp_lbl.add_theme_font_size_override("font_size", 14)
	_pip_temp_lbl.add_theme_color_override("font_color", Color(0.96, 0.99, 1.0))
	pip_temp_bg.add_child(_pip_temp_lbl)

	# Pulsing Concealed Hotspot Banner inside top of PIP LCD
	_pip_concealed_banner = PanelContainer.new()
	_pip_concealed_banner.add_theme_stylebox_override("panel", _style_box(Color(0.55, 0.04, 0.03, 0.92), Color(1.0, 0.35, 0.14, 0.95), 1, 4, 2))
	_pip_concealed_banner.set_anchors_preset(Control.PRESET_TOP_WIDE)
	_pip_concealed_banner.offset_left = 4
	_pip_concealed_banner.offset_right = -52
	_pip_concealed_banner.offset_top = 4
	_pip_concealed_banner.offset_bottom = 26
	_pip_concealed_banner.visible = false
	_pip_concealed_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_concealed_banner)

	_pip_concealed_lbl = Label.new()
	_pip_concealed_lbl.text = "CONCEALED HOTSPOT DETECTED"
	_pip_concealed_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_pip_concealed_lbl.add_theme_font_size_override("font_size", 10)
	_pip_concealed_lbl.add_theme_color_override("font_color", Color(1.0, 0.94, 0.25))
	_pip_concealed_banner.add_child(_pip_concealed_lbl)


func _build_gas_meter_ui() -> void:
	# Compact ruggedized yellow MSA Altair 4XR clipped neatly on left margin below SimHUD telemetry card
	_gas_root = PanelContainer.new()
	_gas_root.name = "MSA_Altair_4XR_GasMeter"
	_gas_root.add_theme_stylebox_override("panel", _style_box(Color(0.95, 0.77, 0.07, 0.97), Color(0.10, 0.11, 0.13, 1.0), 4, 14, 7))
	_gas_root.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_gas_root.offset_left = 14
	_gas_root.offset_top = 192
	_gas_root.offset_right = 274
	_gas_root.offset_bottom = 368
	_gas_root.visible = false
	_gas_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_gas_root)

	var inner := PanelContainer.new()
	inner.add_theme_stylebox_override("panel", _style_box(Color(0.08, 0.09, 0.11, 1.0), Color(0.24, 0.26, 0.28, 0.95), 2, 9, 7))
	inner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gas_root.add_child(inner)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 5)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	inner.add_child(vb)

	# Top LED alarm lenses + MSA ALTAIR 4XR badge
	var top_h := HBoxContainer.new()
	top_h.add_theme_constant_override("separation", 6)
	top_h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(top_h)

	_gas_led_l = _make_gas_led(top_h)

	var brand := Label.new()
	brand.text = "MSA ALTAIR 4XR"
	brand.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	brand.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	brand.add_theme_font_size_override("font_size", 11)
	brand.add_theme_color_override("font_color", Color(0.98, 0.82, 0.14))
	top_h.add_child(brand)

	_gas_led_r = _make_gas_led(top_h)

	# Recessed Backlit 4-Gas LCD Readout Grid
	var lcd := PanelContainer.new()
	lcd.add_theme_stylebox_override("panel", _style_box(Color(0.05, 0.10, 0.11, 1.0), Color(0.32, 0.45, 0.48, 0.75), 1, 5, 6))
	lcd.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(lcd)

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override("h_separation", 10)
	grid.add_theme_constant_override("v_separation", 4)
	grid.mouse_filter = Control.MOUSE_FILTER_IGNORE
	lcd.add_child(grid)

	_gas_lel_val = _make_gas_cell(grid, "LEL", "0%")
	_gas_co_val = _make_gas_cell(grid, "CO", "0 ppm")
	_gas_o2_val = _make_gas_cell(grid, "O2", "20.9%")
	_gas_h2s_val = _make_gas_cell(grid, "H2S", "0 ppm")

	# Flashing LEL / CO / O2 Alarm Banner
	_gas_alarm_strip = PanelContainer.new()
	_gas_alarm_strip.add_theme_stylebox_override("panel", _style_box(Color(0.75, 0.06, 0.04, 0.96), Color(1.0, 0.40, 0.25, 1.0), 1, 4, 3))
	_gas_alarm_strip.visible = false
	_gas_alarm_strip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_gas_alarm_strip)

	_gas_alarm_lbl = Label.new()
	_gas_alarm_lbl.text = "ALARM > 10% LEL"
	_gas_alarm_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_gas_alarm_lbl.add_theme_font_size_override("font_size", 11)
	_gas_alarm_lbl.add_theme_color_override("font_color", Color.WHITE)
	_gas_alarm_strip.add_child(_gas_alarm_lbl)

	_gas_status_lbl = Label.new()
	_gas_status_lbl.text = "NORMAL AIR • 4-GAS READY"
	_gas_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_gas_status_lbl.add_theme_font_size_override("font_size", 10)
	_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_SAFE)
	vb.add_child(_gas_status_lbl)


## One alarm lens. The child panel's soft shadow is its glow.
func _make_gas_led(parent: Node) -> ColorRect:
	var led := ColorRect.new()
	led.custom_minimum_size = Vector2(12, 10)
	led.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	led.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(led)
	var glow := Panel.new()
	glow.name = "Glow"
	glow.set_anchors_preset(Control.PRESET_FULL_RECT)
	glow.mouse_filter = Control.MOUSE_FILTER_IGNORE
	glow.visible = false
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(1.0, 0.36, 0.30)
	sb.shadow_color = Color(1.0, 0.10, 0.06, 0.75)
	sb.shadow_size = 9
	glow.add_theme_stylebox_override("panel", sb)
	led.add_child(glow)
	_set_gas_led(led, false, false)
	return led


func _set_gas_led(led: ColorRect, alarm: bool, lit: bool) -> void:
	led.color = GAS_COL_SAFE if not alarm else (Color(1.0, 0.16, 0.10) if lit else Color(0.34, 0.04, 0.04))
	(led.get_node("Glow") as Panel).visible = alarm and lit


func _make_gas_cell(grid: GridContainer, gas_name: String, init_val: String) -> Label:
	var box := VBoxContainer.new()
	box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	box.add_theme_constant_override("separation", 0)
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	grid.add_child(box)

	var hdr := Label.new()
	hdr.text = gas_name
	hdr.add_theme_font_size_override("font_size", 9)
	hdr.add_theme_color_override("font_color", Color("cbd5e1"))
	box.add_child(hdr)

	var val := Label.new()
	val.text = init_val
	val.add_theme_font_size_override("font_size", 15)
	val.add_theme_color_override("font_color", GAS_COL_SAFE)
	box.add_child(val)
	return val


func _build_fallback_audio() -> void:
	_fallback_chirp_player = AudioStreamPlayer.new()
	_fallback_chirp_player.name = "GasMeterPiezoFallback"
	add_child(_fallback_chirp_player)

	# Pre-bake authentic 3.1 kHz MSA Altair dual-pulse piezo alarm chirp (110ms)
	var n := int(CHIRP_SAMPLE_RATE * 0.11)
	var s := PackedFloat32Array()
	s.resize(n)
	for i in range(n):
		var t := float(i) / float(CHIRP_SAMPLE_RATE)
		var pulse := 1.0 if (t < 0.042 or (t > 0.058 and t < 0.102)) else 0.0
		var env := minf(1.0, t / 0.003) * minf(1.0, (0.11 - t) / 0.005)
		s[i] = (sin(TAU * 3120.0 * t) * 0.65 + sin(TAU * 6240.0 * t) * 0.20) * pulse * env * 0.42
	_fallback_chirp_wav = _make_wav_16bit(s)

	# Pre-bake brass quarter-turn wrench shutoff clunk (120ms)
	var n2 := int(CHIRP_SAMPLE_RATE * 0.12)
	var s2 := PackedFloat32Array()
	s2.resize(n2)
	for i in range(n2):
		var t := float(i) / float(CHIRP_SAMPLE_RATE)
		var env := exp(-t * 34.0)
		s2[i] = (sin(TAU * 220.0 * t) * 0.55 + sin(TAU * 780.0 * t) * 0.35 + sin(TAU * 1440.0 * t) * 0.18) * env * 0.6
	_fallback_clunk_wav = _make_wav_16bit(s2)


func _make_wav_16bit(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = CHIRP_SAMPLE_RATE
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := int(clampf(samples[i], -1.0, 1.0) * 32760.0)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav


# =============================================================================
# UI REFRESH & HELPERS
# =============================================================================

func _sync_tic_visibility() -> void:
	if _pip_root != null:
		_pip_root.visible = (tic_mode == TicMode.PIP)
	if _full_root != null:
		_full_root.visible = (tic_mode == TicMode.FULLSCREEN)
	if _root != null:
		_root.visible = _hud_visible
	visible = _hud_visible


func _sync_gas_meter_visibility() -> void:
	gas_meter_visible = gas_meter_manual_visible or gas_leak_active or _dynamic_near
	if _gas_root != null:
		_gas_root.visible = gas_meter_visible
	if _root != null:
		_root.visible = _hud_visible
	visible = _hud_visible


func _refresh_tic_ui() -> void:
	var tf_int := roundi(spot_temp_f)
	var temp_str := "%d°F" % tf_int
	if tf_int >= 1000:
		temp_str = "%d,%03d°F" % [tf_int / 1000, tf_int % 1000]
	var temp_col := Color(0.96, 0.99, 1.0)
	if spot_temp_f >= 1000.0:
		temp_col = Color(1.0, 0.24, 0.18)
	elif spot_temp_f >= 750.0:
		temp_col = Color(1.0, 0.56, 0.12)
	elif spot_temp_f >= 500.0:
		temp_col = Color(1.0, 0.92, 0.20)

	var pulse_alpha := 0.58 + 0.42 * sin(_clock * 8.5)

	if tic_mode == TicMode.FULLSCREEN:
		if _full_temp_lbl != null:
			_full_temp_lbl.text = temp_str
			_full_temp_lbl.add_theme_color_override("font_color", temp_col)
		if _full_victims != null:
			_full_victims.show_marks(_victim_marks)
		if _full_reticle != null:
			_full_reticle.spot_temp_f = spot_temp_f
			_full_reticle.concealed = concealed_hotspot_detected
			_full_reticle.queue_redraw()
		if _full_temp_bar != null:
			_full_temp_bar.spot_temp_f = spot_temp_f
			_full_temp_bar.queue_redraw()
		if _full_battery != null:
			_full_battery.pct = battery_pct
			_full_battery.queue_redraw()
		if _full_concealed_banner != null:
			_full_concealed_banner.visible = concealed_hotspot_detected
			_full_concealed_banner.modulate.a = pulse_alpha
	elif tic_mode == TicMode.PIP:
		if _pip_temp_lbl != null:
			_pip_temp_lbl.text = temp_str
			_pip_temp_lbl.add_theme_color_override("font_color", temp_col)
		if _pip_victims != null:
			_pip_victims.show_marks(_victim_marks)
		if _pip_reticle != null:
			_pip_reticle.spot_temp_f = spot_temp_f
			_pip_reticle.concealed = concealed_hotspot_detected
			_pip_reticle.queue_redraw()
		if _pip_temp_bar != null:
			_pip_temp_bar.spot_temp_f = spot_temp_f
			_pip_temp_bar.queue_redraw()
		if _pip_battery != null:
			_pip_battery.pct = battery_pct
			_pip_battery.queue_redraw()
		if _pip_concealed_banner != null:
			_pip_concealed_banner.visible = concealed_hotspot_detected
			_pip_concealed_banner.modulate.a = pulse_alpha


func _refresh_gas_meter_ui() -> void:
	if _gas_lel_val == null:
		return
	var lel_i := clampi(roundi(lel_pct), 0, 100)
	var co_i := roundi(co_ppm)
	var h2s_i := roundi(h2s_ppm)

	_gas_lel_val.text = "%d%%" % lel_i
	_gas_co_val.text = "%d ppm" % co_i
	_gas_o2_val.text = "%.1f%%" % o2_pct
	_gas_h2s_val.text = "%d ppm" % h2s_i

	_gas_lel_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if lel_pct > GAS_ALARM_LEL_THRESHOLD else (GAS_COL_WARNING if lel_pct > 2.0 else GAS_COL_SAFE))
	_gas_co_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if co_ppm >= 100.0 else (GAS_COL_WARNING if co_ppm >= GAS_ALARM_CO_THRESHOLD else GAS_COL_SAFE))
	_gas_o2_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if o2_pct < GAS_ALARM_O2_THRESHOLD else (GAS_COL_WARNING if o2_pct < 20.2 else GAS_COL_SAFE))

	var flash_on := fmod(_clock * GAS_STROBE_HZ, 1.0) < 0.55
	if gas_alarm_active:
		_set_gas_led(_gas_led_l, true, flash_on)
		_set_gas_led(_gas_led_r, true, not flash_on)
		_gas_alarm_strip.visible = true
		_gas_alarm_strip.modulate.a = 1.0 if flash_on else 0.86      # the text has to stay readable
		if lel_i >= GAS_HIGH_ALARM_LEL:
			_gas_alarm_lbl.text = "HIGH ALARM — EXPLOSIVE! (%d%% LEL)" % lel_i
		elif lel_pct > GAS_ALARM_LEL_THRESHOLD:
			_gas_alarm_lbl.text = "ALARM > 10%% LEL (%d%%)" % lel_i
		elif co_ppm >= GAS_ALARM_CO_THRESHOLD:
			_gas_alarm_lbl.text = "CO HIGH ALARM! (%d PPM)" % co_i
		else:
			_gas_alarm_lbl.text = "O2 LOW ALARM! (%.1f%%)" % o2_pct
		_gas_status_lbl.text = GAS_SHUTOFF_COPY if _any_gas_flowing() else "EVACUATE / SCBA REQUIRED"
		_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_CRITICAL)
	else:
		_set_gas_led(_gas_led_l, false, false)
		_set_gas_led(_gas_led_r, false, false)
		_gas_alarm_strip.visible = false
		if _dynamic_near:
			_gas_status_lbl.text = GAS_SHUTOFF_COPY
			_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_WARNING)
		elif gas_valve_closed:
			_gas_status_lbl.text = "GAS MAIN SECURED • LEL 0%"
			_gas_status_lbl.add_theme_color_override("font_color", Color(0.45, 0.94, 0.98))
		elif gas_leak_active:
			_gas_status_lbl.text = "GAS CALL ACTIVE • SWEEP AREA"
			_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_WARNING)
		else:
			_gas_status_lbl.text = "NORMAL AIR • 4-GAS READY"
			_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_SAFE)


func _get_active_camera() -> Camera3D:
	if camera_override != null and is_instance_valid(camera_override):
		return camera_override
	if is_inside_tree() and get_viewport() != null:
		return get_viewport().get_camera_3d()
	return null


func _resolve_actor_position() -> Vector3:
	if is_inside_tree() and get_parent() != null:
		var player_node := get_parent().get_node_or_null("Player_Firefighter") as Node3D
		if player_node != null and is_instance_valid(player_node):
			return player_node.global_position
	var cam := _get_active_camera()
	if cam != null:
		return cam.global_position
	return Vector3.ZERO


func _discover_optional_scene_nodes() -> void:
	var p := get_parent()
	if p == null:
		return
	for c: Node in p.get_children():
		if crash_physics == null and c.get_script() != null and str(c.get_script().resource_path).ends_with("vehicle_crash_physics.gd"):
			crash_physics = c
		elif living_npcs == null and c.get_script() != null and str(c.get_script().resource_path).ends_with("living_npcs.gd"):
			living_npcs = c
