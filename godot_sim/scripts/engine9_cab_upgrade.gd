class_name Engine9CabUpgrade
extends Node3D
## V10-L AAA PIERCE ENFORCER CAB INTERIOR, ANIMATED 3D NEEDLES, LIVE 4 Hz MDC & EXTERIOR PUMP PANEL
##
## Attaches cleanly to `engine9.visual_pivot`:
##   - Layer 4 (Driver 1P Cab ONLY):
##       * `e9_cab_console_aaa.glb` (Overhead Whelen CenCom console, Motorola APX 8500 radio + coiled
##         hand-mic, CNC brushed aluminum gauge housing, rugged Panasonic Toughbook swivel mount,
##         safety-red grab handles, quilted dark leather Captain/Driver air-ride seats!)
##       * 4 real rotating red backlit 3D gauge needles (Speedometer 0-70 MPH, Tachometer 600-2500 RPM,
##         Air Brake 0-150 PSI, Water Tank 0-500 GAL)
##       * Night-vision red/amber switch backlighting driven by `weather_ctrl.night_factor` +
##         flashing red/green/amber Whelen CenCom status LEDs driven by `engine9.strobes_on`
##       * Live 4 Hz dynamic MDC Touch Screen (`ImageTexture`) displaying BOEC incident address,
##         speed, Opticom status, water tank gallons / hydrant pressure, and strobe/siren state
##   - Layer 2 (Exterior On-Foot / 3P / Live Mirrors ONLY):
##       * `e9_pump_panel_aaa.glb` flush behind the driver cab door at `X = -1.10, Z = -1.15, Y = 0.85..1.85`
##       * Live glowing green/amber pump pressure & water-tank level indicator LEDs
##       * Subtle hood task floodlight ramping smoothly at dusk/night
##
## 3-Line Hookup in `main.gd` (right after `engine9` is added to the tree):
##   var cab_upgrade := Engine9CabUpgrade.new()
##   add_child(cab_upgrade)
##   cab_upgrade.setup(engine9, weather_ctrl)
## Optional telemetry feed in `_refresh_hud(...)`. The callout is a name or the whole dispatch state ("name", else "address"):
##   cab_upgrade.update_mdc_telemetry(callout_str, float(hyd["dist_m"]), false, 500.0, sig_s)

const CAB_CONSOLE_GLB := "res://assets_v4/e9_cab_console_aaa.glb"
const PUMP_PANEL_GLB := "res://assets_v4/e9_pump_panel_aaa.glb"

const LAYER_EXTERIOR := 2
const LAYER_CAB_1P := 4

# Shared exact transforms matched 1:1 with scripts/build_v10_cab_details.py
const GAUGE_ORIGIN := Vector3(-0.620, 1.642, -3.922)
const GAUGE_PITCH_DEG := -16.0
const MDC_ORIGIN := Vector3(-0.060, 1.675, -3.880)
const MDC_YAW_DEG := -26.0
const MDC_PITCH_DEG := -15.0
const MDC_SCREEN_W := 0.294
const MDC_SCREEN_H := 0.194
const MDC_SCREEN_Z := 0.0185
const CENCOM_ORIGIN := Vector3(-0.180, 2.535, -3.900)
const CENCOM_PITCH_DEG := 32.0
const PUMP_PANEL_ORIGIN := Vector3(-1.10, 1.35, -1.15)
const PUMP_Z1 := 0.47
const PUMP_ZC := 0.14

const MDC_TEX_W := 512
const MDC_TEX_H := 336
const MDC_UPDATE_INTERVAL := 0.25   # 4 Hz live refresh

var engine9: Engine9Controller
var weather_ctrl: WeatherLightingController

var _is_setup: bool = false
var _cab_root: Node3D
var _pump_root: Node3D
var _cab_mesh_inst: Node3D
var _pump_mesh_inst: Node3D

# 4 Real Rotating Red Backlit 3D Gauge Needles
var _needle_speed: Node3D
var _needle_tach: Node3D
var _needle_air: Node3D
var _needle_water: Node3D
var _needle_mat: StandardMaterial3D

# Smoothed vehicle & instrument states
var _disp_mph: float = 0.0
var _disp_rpm: float = 650.0
var _disp_air_psi: float = 122.0
var _disp_water_gal: float = 500.0
var _anim_t: float = 0.0

# Dynamic Cab Backlights & Whelen Status LEDs (Layer 4)
var _mat_switch_backlight: StandardMaterial3D
var _mat_gauge_dials: StandardMaterial3D
var _mat_radio_lcd: StandardMaterial3D
var _mat_rocker_red: StandardMaterial3D
var _mat_rocker_amber: StandardMaterial3D
var _mat_map_lens: StandardMaterial3D
var _whelen_led_mats: Array[StandardMaterial3D] = []
var _telltale_led_mats: Array[StandardMaterial3D] = []
var _cab_night_dash_light: OmniLight3D

# Live 4 Hz MDC Touch Screen (`ImageTexture`)
var _mdc_quad: MeshInstance3D
var _mdc_mat: StandardMaterial3D
var _mdc_img: Image
var _mdc_tex: ImageTexture
var _mdc_buf: PackedByteArray
var _mdc_timer: float = 0.0
var _mdc_dirty: bool = true
var _mdc_was_in_cab: bool = false
var _mdc_shown: Array = []             # clock, speed, gear, siren & strobes as last drawn

# Live Telemetry State
var _callout_name: String = "STANDBY - ST9 1706 SE 39TH"
var _hydrant_dist_m: float = 19.0
var _hydrant_connected: bool = false
var _tank_gal: float = 500.0
var _opticom_str: String = "OPTICOM ARMED"
var _telemetry_supplied: bool = false

# Live Exterior Pump Panel Telemetry (driven by PumpPanelController!)
var _pump_panel_telemetry_active: bool = false
var _pump_intake_psi: float = 0.0
var _pump_discharge_psi: float = 125.0
var _pump_hydrant_flowing: bool = false
var _pump_active_discharges: int = 1

# Exterior Pump Panel Live LEDs & Night Task-Light (Layer 2)
var _pump_tank_led_mats: Array[StandardMaterial3D] = []
var _pump_status_ok_mat: StandardMaterial3D
var _pump_hydrant_led_mat: StandardMaterial3D
var _pump_gov_led_mat: StandardMaterial3D
var _pump_flood_lens_mat: StandardMaterial3D
var _pump_task_light: OmniLight3D

# Compact 5x7 crisp bitmap font (each glyph is 7 rows of 5-bit patterns, MSB = leftmost pixel)
const FONT_5X7: Dictionary = {
	" ": [0, 0, 0, 0, 0, 0, 0],
	"0": [14, 17, 19, 21, 25, 17, 14],
	"1": [4, 12, 4, 4, 4, 4, 14],
	"2": [14, 17, 1, 2, 4, 8, 31],
	"3": [30, 1, 1, 14, 1, 1, 30],
	"4": [2, 6, 10, 18, 31, 2, 2],
	"5": [31, 16, 30, 1, 1, 17, 14],
	"6": [6, 8, 16, 30, 17, 17, 14],
	"7": [31, 1, 2, 4, 8, 8, 8],
	"8": [14, 17, 17, 14, 17, 17, 14],
	"9": [14, 17, 17, 15, 1, 2, 12],
	"A": [14, 17, 17, 31, 17, 17, 17],
	"B": [30, 17, 17, 30, 17, 17, 30],
	"C": [14, 17, 16, 16, 16, 17, 14],
	"D": [28, 18, 17, 17, 17, 18, 28],
	"E": [31, 16, 16, 30, 16, 16, 31],
	"F": [31, 16, 16, 30, 16, 16, 16],
	"G": [14, 17, 16, 23, 17, 17, 15],
	"H": [17, 17, 17, 31, 17, 17, 17],
	"I": [14, 4, 4, 4, 4, 4, 14],
	"J": [7, 2, 2, 2, 2, 18, 12],
	"K": [17, 18, 20, 24, 20, 18, 17],
	"L": [16, 16, 16, 16, 16, 16, 31],
	"M": [17, 27, 21, 21, 17, 17, 17],
	"N": [17, 25, 21, 19, 17, 17, 17],
	"O": [14, 17, 17, 17, 17, 17, 14],
	"P": [30, 17, 17, 30, 16, 16, 16],
	"Q": [14, 17, 17, 17, 21, 18, 13],
	"R": [30, 17, 17, 30, 20, 18, 17],
	"S": [15, 16, 16, 14, 1, 1, 30],
	"T": [31, 4, 4, 4, 4, 4, 4],
	"U": [17, 17, 17, 17, 17, 17, 14],
	"V": [17, 17, 17, 17, 17, 10, 4],
	"W": [17, 17, 17, 21, 21, 27, 17],
	"X": [17, 17, 10, 4, 10, 17, 17],
	"Y": [17, 17, 10, 4, 4, 4, 4],
	"Z": [31, 1, 2, 4, 8, 16, 31],
	"-": [0, 0, 0, 31, 0, 0, 0],
	":": [0, 4, 4, 0, 4, 4, 0],
	".": [0, 0, 0, 0, 0, 12, 12],
	",": [0, 0, 0, 0, 0, 4, 8],
	"/": [1, 2, 2, 4, 8, 8, 16],
	"|": [4, 4, 4, 4, 4, 4, 4],
	"(": [2, 4, 8, 8, 8, 4, 2],
	")": [8, 4, 2, 2, 2, 4, 8],
	"[": [14, 8, 8, 8, 8, 8, 14],
	"]": [14, 2, 2, 2, 2, 2, 14],
	"+": [0, 4, 4, 31, 4, 4, 0],
	"%": [25, 25, 2, 4, 8, 19, 19],
	"!": [4, 4, 4, 4, 4, 0, 4],
	"#": [10, 10, 31, 10, 31, 10, 10],
	"&": [12, 18, 20, 8, 21, 18, 13],
	"'": [4, 4, 8, 0, 0, 0, 0],
}


func setup(engine9_ref: Engine9Controller, weather_ref: WeatherLightingController = null) -> void:
	if _is_setup:
		return
	if engine9_ref == null:
		push_warning("Engine9CabUpgrade: setup() called with null engine9_ref")
		return
	engine9 = engine9_ref
	weather_ctrl = weather_ref if weather_ref != null else engine9_ref.weather_ctrl
	if engine9.visual_pivot == null:
		engine9.ready.connect(_finish_setup, CONNECT_ONE_SHOT)
		return
	_finish_setup()


func _finish_setup() -> void:
	if _is_setup or engine9 == null or engine9.visual_pivot == null:
		return
	_is_setup = true
	name = "Engine9_V10_CabUpgrade"

	_retire_legacy_mdt_placeholder()
	# Retire legacy green Label3D digital dash readout so it never double-overlaps our AAA Pierce gauges!
	if engine9._dash_digital_lbl != null:
		engine9._dash_digital_lbl.visible = false
	_polish_cockpit_interior_materials()
	_build_layer4_cab_console()
	_build_layer4_3d_gauge_needles()
	_build_layer4_whelen_and_telltale_leds()
	_build_layer4_live_mdc_screen()
	_build_layer2_exterior_pump_panel()

	_update_night_and_strobe_lighting(0.0)
	_redraw_mdc_texture()
	print("[Engine9CabUpgrade] V10-L AAA Cab Console + 4 Animated Needles + 4Hz Live MDC (L4) & Side Pump Panel (L2) ready!")


func update_mdc_telemetry(
	callout: Variant,
	hydrant_dist_m: float,
	hydrant_connected: bool,
	tank_gal: float,
	opticom_str: String
) -> void:
	_telemetry_supplied = true
	var new_call := _callout_text(callout)
	var new_hyd_d := maxf(0.0, hydrant_dist_m)
	var new_tank := clampf(tank_gal, 0.0, 500.0)
	var clean_opt := opticom_str.strip_edges()
	var new_opt := clean_opt if clean_opt != "" else ("OPTICOM ARMED" if (engine9 and engine9.strobes_on) else "OPTICOM STANDBY")
	if new_call != _callout_name:
		_mdc_timer = MDC_UPDATE_INTERVAL      # a new call goes up at once, not on the next 4 Hz slot
	if new_call != _callout_name or absf(new_hyd_d - _hydrant_dist_m) >= 1.0 or hydrant_connected != _hydrant_connected or absf(new_tank - _tank_gal) >= 1.0 or new_opt != _opticom_str:
		_callout_name = new_call
		_hydrant_dist_m = new_hyd_d
		_hydrant_connected = hydrant_connected
		_tank_gal = new_tank
		_opticom_str = new_opt
		_mdc_dirty = true


static func _callout_text(callout: Variant) -> String:
	var text := ""
	if callout is Dictionary:
		for key: String in ["name", "address"]:
			text = str((callout as Dictionary).get(key, "")).strip_edges()
			if text != "":
				break
	elif callout != null:
		text = str(callout).strip_edges()
	return text if text != "" else "STANDBY - ST9 1706 SE 39TH"


## What the screen shows that changes by itself: clock, speed, gear, siren and strobes.
func _mdc_live_state() -> Array:
	var siren := engine9.siren_audio.get_siren_label() if engine9.siren_audio != null else "OFF"
	return [_mdc_clock(), roundi(engine9.get_speed_mph()), int(engine9.speed_mps > 0.2) - int(engine9.speed_mps < -0.2), siren, engine9.strobes_on]


func _mdc_clock() -> String:
	var wx := weather_ctrl
	if wx == null and engine9 != null:
		wx = engine9.weather_ctrl
	if wx == null:
		return "--:--"
	var minutes := int(floor(wx.time_of_day * 60.0)) % 1440
	return "%02d:%02d" % [int(minutes / 60.0), minutes % 60]


## Local frame of the exterior pump panel: x = 0 is the stainless face and -X points out at the operator.
## PumpPanelController mounts its moving handles, knobs and needles here. Null until Engine 9's visual pivot exists.
func get_pump_root() -> Node3D:
	return _pump_root if is_instance_valid(_pump_root) else null


func get_pump_panel_world_pos() -> Vector3:
	## Returns the exact world-space anchor of Engine 9's driver-side stainless pump panel!
	if _pump_root != null and is_instance_valid(_pump_root) and _pump_root.is_inside_tree():
		return _pump_root.global_position
	if engine9 != null and is_instance_valid(engine9):
		if engine9.visual_pivot != null and is_instance_valid(engine9.visual_pivot) and engine9.visual_pivot.is_inside_tree():
			return engine9.visual_pivot.to_global(PUMP_PANEL_ORIGIN)
		if engine9.is_inside_tree():
			return engine9.global_transform * PUMP_PANEL_ORIGIN
		return engine9.transform * PUMP_PANEL_ORIGIN
	return PUMP_PANEL_ORIGIN


func update_pump_panel_telemetry(
	intake_psi: float,
	discharge_psi: float,
	tank_gal: float,
	hydrant_flowing: bool,
	active_discharges: int
) -> void:
	## Syncs live PumpPanelController telemetry onto Engine 9's 3D stainless pump panel LEDs
	## (5-bar water tank gauge, intake/hydrant status LED, pump pressure OK LED & governor glow!).
	_pump_panel_telemetry_active = true
	_pump_intake_psi = maxf(0.0, intake_psi)
	_pump_discharge_psi = clampf(discharge_psi, 0.0, 250.0)
	_pump_hydrant_flowing = hydrant_flowing
	_pump_active_discharges = maxi(0, active_discharges)
	var clamped_tank := clampf(tank_gal, 0.0, 500.0)
	if absf(clamped_tank - _tank_gal) >= 0.5 or hydrant_flowing != _hydrant_connected:
		_tank_gal = clamped_tank
		_hydrant_connected = hydrant_flowing
		_mdc_dirty = true
	var nf := clampf(weather_ctrl.night_factor, 0.0, 1.0) if weather_ctrl != null else 0.0
	var phase_a := fmod(_anim_t * 6.5, 1.0) < 0.46
	_apply_pump_panel_leds(nf, phase_a)


func _polish_cockpit_interior_materials() -> void:
	## Neutralize over-bright pastel-pink A-pillar/dash materials on the legacy cockpit shell
	## into authentic matte charcoal powder-coated Pierce aluminum & deep crimson cab trim!
	if engine9 == null or engine9.cockpit_aaa == null:
		return
	var stack: Array[Node] = [engine9.cockpit_aaa]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is MeshInstance3D:
			var mi := n as MeshInstance3D
			if mi.mesh != null:
				for s in range(mi.mesh.get_surface_count()):
					var mat := mi.get_active_material(s)
					if mat is StandardMaterial3D:
						var sm := mat as StandardMaterial3D
						var col := sm.albedo_color
						var nm := sm.resource_name.to_lower()
						# Convert washed-out light red / pinkish interior pillars & dash trim to rich Pierce charcoal/crimson
						if col.r > 0.45 and col.g > 0.12 and col.r > col.g * 1.18 and not ("screen" in nm or "gauge" in nm or "dial" in nm):
							var dup := sm.duplicate() as StandardMaterial3D
							if "pillar" in nm or "frame" in nm or "dash" in nm or "console" in nm or col.g > 0.30:
								dup.albedo_color = Color(0.11, 0.12, 0.14)
								dup.metallic = 0.25
								dup.roughness = 0.58
							else:
								dup.albedo_color = Color(0.28, 0.018, 0.018)
								dup.roughness = 0.48
							mi.set_surface_override_material(s, dup)
		for c in n.get_children():
			stack.append(c)


func force_refresh_mdc() -> void:
	## Forces an immediate redraw of the live MDC texture (useful for crisp automated captures).
	if _mdc_img != null and _mdc_tex != null:
		_redraw_mdc_texture()


# =============================================================================
# LEGACY PLACEHOLDER CLEANUP (IN-MEMORY ONLY — NEVER MODIFIES FILES ON DISK)
# =============================================================================

func _retire_legacy_mdt_placeholder() -> void:
	## Removes ONLY the obsolete static officer-angled MDT placeholder slab & pole from the
	## runtime ArrayMesh copy of `engine9.cockpit_aaa` so our new driver-angled Toughbook CF-33
	## swivel mount sits cleanly on the center console with zero double-MDT clipping.
	if engine9 == null or engine9.cockpit_aaa == null:
		return
	var mi := _find_first_mesh_instance(engine9.cockpit_aaa)
	if mi == null or not (mi.mesh is ArrayMesh):
		return
	var src_mesh := mi.mesh as ArrayMesh
	var new_mesh := ArrayMesh.new()
	var removed_tris := 0

	for s_idx in range(src_mesh.get_surface_count()):
		var mat := src_mesh.surface_get_material(s_idx)
		var mat_name := mat.resource_name if mat else ""
		if mat_name == "Cab_BOEC_MDT":
			removed_tris += 2
			continue

		var arrays := src_mesh.surface_get_arrays(s_idx)
		if arrays.is_empty():
			continue
		var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var indices = arrays[Mesh.ARRAY_INDEX]
		var filter_this := (mat_name == "Cab_Leather_Dash" or mat_name == "Cab_Brushed_Steel")

		if filter_this and indices is PackedInt32Array and indices.size() >= 3:
			var kept_idx := PackedInt32Array()
			var i := 0
			while i + 2 < indices.size():
				var i0: int = indices[i]
				var i1: int = indices[i + 1]
				var i2: int = indices[i + 2]
				var c: Vector3 = (verts[i0] + verts[i1] + verts[i2]) / 3.0
				var in_old_mdt_box := (
					c.x >= -0.15 and c.x <= 0.27 and
					c.y >= 1.605 and c.y <= 1.90 and
					c.z >= -3.90 and c.z <= -3.64
				)
				var in_old_mdt_pole := (
					mat_name == "Cab_Brushed_Steel" and
					c.x >= 0.01 and c.x <= 0.11 and
					c.y >= 1.385 and c.y <= 1.73 and
					c.z >= -3.85 and c.z <= -3.75
				)
				if in_old_mdt_box or in_old_mdt_pole:
					removed_tris += 1
				else:
					kept_idx.append(i0)
					kept_idx.append(i1)
					kept_idx.append(i2)
				i += 3
			if kept_idx.size() >= 3:
				var out_arr := arrays.duplicate()
				out_arr[Mesh.ARRAY_INDEX] = kept_idx
				new_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, out_arr)
				new_mesh.surface_set_material(new_mesh.get_surface_count() - 1, mat)
		else:
			new_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
			new_mesh.surface_set_material(new_mesh.get_surface_count() - 1, mat)

	if removed_tris > 0 and new_mesh.get_surface_count() > 0:
		mi.mesh = new_mesh


func _find_first_mesh_instance(node: Node) -> MeshInstance3D:
	if node is MeshInstance3D:
		return node as MeshInstance3D
	for c in node.get_children():
		var found := _find_first_mesh_instance(c)
		if found != null:
			return found
	return null


# =============================================================================
# LAYER 4: CAB CONSOLE, 4 ANIMATED 3D NEEDLES, NIGHT LEDS & LIVE 4 Hz MDC
# =============================================================================

func _build_layer4_cab_console() -> void:
	_cab_root = Node3D.new()
	_cab_root.name = "Engine9_V10_CabConsole_L4"
	engine9.visual_pivot.add_child(_cab_root)

	if ResourceLoader.exists(CAB_CONSOLE_GLB):
		var sc := load(CAB_CONSOLE_GLB) as PackedScene
		if sc:
			_cab_mesh_inst = sc.instantiate() as Node3D
			_cab_mesh_inst.name = "CabConsole_AAA_Mesh"
			_cab_root.add_child(_cab_mesh_inst)
			_configure_layers(_cab_mesh_inst, LAYER_CAB_1P, false)
			_bind_cab_dynamic_materials(_cab_mesh_inst)
	else:
		push_warning("Engine9CabUpgrade: missing " + CAB_CONSOLE_GLB)

	# Subtle tactical red/amber night-vision dash fill light (Layer 4 ONLY — never bleeds outside!)
	_cab_night_dash_light = OmniLight3D.new()
	_cab_night_dash_light.name = "Cab_NightVision_DashGlow"
	_cab_night_dash_light.position = Vector3(-0.34, 1.92, -3.62)
	_cab_night_dash_light.light_color = Color(1.0, 0.34, 0.14)
	_cab_night_dash_light.light_energy = 0.0
	_cab_night_dash_light.omni_range = 1.65
	_cab_night_dash_light.shadow_enabled = false
	_cab_night_dash_light.light_cull_mask = LAYER_CAB_1P
	_cab_root.add_child(_cab_night_dash_light)


func _bind_cab_dynamic_materials(root: Node) -> void:
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			if not (mat is StandardMaterial3D):
				continue
			var mname := mat.resource_name
			if mname in [
				"Cab_Switch_Backlight", "Cab_Gauge_Dials", "Cab_Radio_LCD",
				"Cab_Rocker_Red", "Cab_Rocker_Amber", "Cab_MapLight_Lens"
			]:
				var dup := mat.duplicate() as StandardMaterial3D
				dup.emission_enabled = true
				mi.set_surface_override_material(s, dup)
				match mname:
					"Cab_Switch_Backlight": _mat_switch_backlight = dup
					"Cab_Gauge_Dials":      _mat_gauge_dials = dup
					"Cab_Radio_LCD":        _mat_radio_lcd = dup
					"Cab_Rocker_Red":       _mat_rocker_red = dup
					"Cab_Rocker_Amber":     _mat_rocker_amber = dup
					"Cab_MapLight_Lens":    _mat_map_lens = dup


func _build_layer4_3d_gauge_needles() -> void:
	var frame := Node3D.new()
	frame.name = "GaugeNeedles_Frame"
	frame.position = GAUGE_ORIGIN
	frame.rotation_degrees = Vector3(GAUGE_PITCH_DEG, 0.0, 0.0)
	_cab_root.add_child(frame)

	_needle_mat = StandardMaterial3D.new()
	_needle_mat.albedo_color = Color(1.0, 0.14, 0.06)
	_needle_mat.roughness = 0.22
	_needle_mat.emission_enabled = true
	_needle_mat.emission = Color(1.0, 0.10, 0.03)
	_needle_mat.emission_energy_multiplier = 2.6

	var cap_mat := StandardMaterial3D.new()
	cap_mat.albedo_color = Color(0.08, 0.09, 0.10)
	cap_mat.metallic = 0.85
	cap_mat.roughness = 0.22

	var ring_mat := StandardMaterial3D.new()
	ring_mat.albedo_color = Color(0.84, 0.86, 0.88)
	ring_mat.metallic = 1.0
	ring_mat.roughness = 0.14

	# Exact dial centers matching build_v10_cab_details.py GAUGE_DIALS
	_needle_speed = _make_gauge_needle(frame, "Needle_Speedo", Vector2(-0.146, +0.004), 0.056, 0.015, 0.0042, 0.010, cap_mat, ring_mat)
	_needle_tach  = _make_gauge_needle(frame, "Needle_Tach",   Vector2(+0.024, +0.004), 0.056, 0.015, 0.0042, 0.010, cap_mat, ring_mat)
	_needle_air   = _make_gauge_needle(frame, "Needle_AirPSI", Vector2(+0.186, +0.045), 0.033, 0.009, 0.0032, 0.007, cap_mat, ring_mat)
	_needle_water = _make_gauge_needle(frame, "Needle_Water",  Vector2(+0.186, -0.052), 0.033, 0.009, 0.0032, 0.007, cap_mat, ring_mat)


func _make_gauge_needle(
	parent: Node3D,
	node_name: String,
	xy: Vector2,
	blade_len: float,
	tail_len: float,
	base_w: float,
	cap_r: float,
	cap_mat: StandardMaterial3D,
	ring_mat: StandardMaterial3D
) -> Node3D:
	var pivot := Node3D.new()
	pivot.name = node_name
	pivot.position = Vector3(xy.x, xy.y, 0.0115)
	parent.add_child(pivot)

	# Tapered luminous red 3D pointer blade along +Y (built as sharp Prism/ArrayMesh pyramid-blade)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var hw := base_w * 0.5
	var tip_w := base_w * 0.18
	var d := 0.0024
	var p_bl := Vector3(-hw, -tail_len, 0.0)
	var p_br := Vector3(+hw, -tail_len, 0.0)
	var p_tl := Vector3(-tip_w, blade_len, 0.0)
	var p_tr := Vector3(+tip_w, blade_len, 0.0)
	var p_ridge_b := Vector3(0.0, -tail_len, d)
	var p_ridge_t := Vector3(0.0, blade_len, d * 0.55)
	# Two beveled ridge faces facing +Z so the needle catches real 3D highlight & reads razor sharp!
	st.add_vertex(p_bl); st.add_vertex(p_ridge_b); st.add_vertex(p_ridge_t)
	st.add_vertex(p_bl); st.add_vertex(p_ridge_t); st.add_vertex(p_tl)
	st.add_vertex(p_ridge_b); st.add_vertex(p_br); st.add_vertex(p_tr)
	st.add_vertex(p_ridge_b); st.add_vertex(p_tr); st.add_vertex(p_ridge_t)
	st.add_vertex(p_tl); st.add_vertex(p_ridge_t); st.add_vertex(p_tr)
	st.generate_normals()

	var blade_mi := MeshInstance3D.new()
	blade_mi.mesh = st.commit()
	blade_mi.material_override = _needle_mat
	blade_mi.layers = LAYER_CAB_1P
	blade_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	pivot.add_child(blade_mi)

	# Dark machined pivot hub cap + chrome trim collar
	var cyl := CylinderMesh.new()
	cyl.top_radius = cap_r * 0.86
	cyl.bottom_radius = cap_r
	cyl.height = 0.0055
	cyl.radial_segments = 16
	var cap_mi := MeshInstance3D.new()
	cap_mi.mesh = cyl
	cap_mi.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	cap_mi.position = Vector3(0.0, 0.0, 0.0022)
	cap_mi.material_override = cap_mat
	cap_mi.layers = LAYER_CAB_1P
	cap_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	pivot.add_child(cap_mi)

	var dot := CylinderMesh.new()
	dot.top_radius = cap_r * 0.42
	dot.bottom_radius = cap_r * 0.42
	dot.height = 0.0062
	dot.radial_segments = 12
	var dot_mi := MeshInstance3D.new()
	dot_mi.mesh = dot
	dot_mi.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	dot_mi.position = Vector3(0.0, 0.0, 0.0026)
	dot_mi.material_override = ring_mat
	dot_mi.layers = LAYER_CAB_1P
	dot_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	pivot.add_child(dot_mi)

	return pivot


func _build_layer4_whelen_and_telltale_leds() -> void:
	# 1. Overhead Whelen CenCom Code-3 / Traffic Advisor Flashing Status LEDs (8 LED pips!)
	var cencom_frame := Node3D.new()
	cencom_frame.name = "Whelen_Status_LEDs"
	cencom_frame.position = CENCOM_ORIGIN
	cencom_frame.rotation_degrees = Vector3(CENCOM_PITCH_DEG, 0.0, 0.0)
	_cab_root.add_child(cencom_frame)

	var led_box := BoxMesh.new()
	led_box.size = Vector3(0.032, 0.008, 0.007)
	var base_colors: Array[Color] = [
		Color(1.0, 0.08, 0.05),   # 0: Left Red Strobe
		Color(1.0, 0.08, 0.05),   # 1: Left-Center Red
		Color(0.10, 0.96, 0.34),  # 2: Master Green Active
		Color(1.0, 0.62, 0.06),   # 3: Amber Traffic Adv L
		Color(1.0, 0.62, 0.06),   # 4: Amber Traffic Adv R
		Color(0.10, 0.96, 0.34),  # 5: Opticom Green Active
		Color(1.0, 0.08, 0.05),   # 6: Right-Center Red
		Color(1.0, 0.08, 0.05),   # 7: Right Red Strobe
	]
	for i in range(8):
		var lx := -0.154 + float(i) * 0.044
		var m := _make_led_mat(base_colors[i], 2.4)
		_whelen_led_mats.append(m)
		var mi := MeshInstance3D.new()
		mi.mesh = led_box
		mi.position = Vector3(lx, -0.074, 0.0115)
		mi.material_override = m
		mi.layers = LAYER_CAB_1P
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		cencom_frame.add_child(mi)

	# 2. Gauge Panel Top Annunciator Telltale LEDs (6 crisp pips: CODE3, OPTICOM, SIREN, PARK, AIR, H2O)
	var gframe := Node3D.new()
	gframe.name = "Gauge_Telltale_LEDs"
	gframe.position = GAUGE_ORIGIN
	gframe.rotation_degrees = Vector3(GAUGE_PITCH_DEG, 0.0, 0.0)
	_cab_root.add_child(gframe)

	var pip_mesh := BoxMesh.new()
	pip_mesh.size = Vector3(0.028, 0.009, 0.005)
	var tt_colors: Array[Color] = [
		Color(1.0, 0.10, 0.06),   # 0: CODE 3 / Strobes
		Color(0.12, 0.98, 0.38),  # 1: OPTICOM Green
		Color(1.0, 0.60, 0.06),   # 2: SIREN / Horn Amber
		Color(1.0, 0.72, 0.10),   # 3: PARK Brake Amber
		Color(0.18, 0.92, 0.45),  # 4: AIR OK Green
		Color(0.18, 0.76, 1.00),  # 5: WATER TANK Blue/Red
	]
	for i in range(6):
		var tx := -0.170 + float(i) * 0.044
		var m := _make_led_mat(tt_colors[i], 2.0)
		_telltale_led_mats.append(m)
		var mi := MeshInstance3D.new()
		mi.mesh = pip_mesh
		mi.position = Vector3(tx, 0.095, 0.0112)
		mi.material_override = m
		mi.layers = LAYER_CAB_1P
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gframe.add_child(mi)


func _build_layer4_live_mdc_screen() -> void:
	_mdc_buf = PackedByteArray()
	_mdc_buf.resize(MDC_TEX_W * MDC_TEX_H * 4)
	_mdc_img = Image.create_empty(MDC_TEX_W, MDC_TEX_H, false, Image.FORMAT_RGBA8)
	_mdc_tex = ImageTexture.create_from_image(_mdc_img)

	_mdc_mat = StandardMaterial3D.new()
	_mdc_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_mdc_mat.albedo_texture = _mdc_tex
	_mdc_mat.albedo_color = Color(0.95, 0.98, 1.0)
	_mdc_mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR

	var mdc_mount := Node3D.new()
	mdc_mount.name = "Panasonic_Toughbook_MDC_Live"
	mdc_mount.position = MDC_ORIGIN
	mdc_mount.basis = Basis(Vector3.UP, deg_to_rad(MDC_YAW_DEG)) * Basis(Vector3.RIGHT, deg_to_rad(MDC_PITCH_DEG))
	_cab_root.add_child(mdc_mount)

	var qm := QuadMesh.new()
	qm.size = Vector2(MDC_SCREEN_W, MDC_SCREEN_H)
	_mdc_quad = MeshInstance3D.new()
	_mdc_quad.name = "MDC_LiveScreen_Quad"
	_mdc_quad.mesh = qm
	_mdc_quad.position = Vector3(0.0, 0.0, MDC_SCREEN_Z)
	_mdc_quad.material_override = _mdc_mat
	_mdc_quad.layers = LAYER_CAB_1P
	_mdc_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mdc_mount.add_child(_mdc_quad)


# =============================================================================
# LAYER 2: EXTERIOR SIDE-MOUNT PUMP OPERATOR PANEL + LIVE LEDS & NIGHT LIGHT
# =============================================================================

func _build_layer2_exterior_pump_panel() -> void:
	_pump_root = Node3D.new()
	_pump_root.name = "Engine9_V10_PumpPanel_L2"
	_pump_root.position = PUMP_PANEL_ORIGIN
	engine9.visual_pivot.add_child(_pump_root)

	if ResourceLoader.exists(PUMP_PANEL_GLB):
		var sc := load(PUMP_PANEL_GLB) as PackedScene
		if sc:
			_pump_mesh_inst = sc.instantiate() as Node3D
			_pump_mesh_inst.name = "Pierce_PumpPanel_AAA_Mesh"
			_pump_root.add_child(_pump_mesh_inst)
			_configure_layers(_pump_mesh_inst, LAYER_EXTERIOR, true)
			_bind_pump_dynamic_materials(_pump_mesh_inst)
	else:
		push_warning("Engine9CabUpgrade: missing " + PUMP_PANEL_GLB)

	# 1. Vertical 5-Segment Class 1 Water Tank LED Level Stack (right upper edge of pump panel)
	var led_z := PUMP_Z1 - 0.055
	var seg_mesh := BoxMesh.new()
	seg_mesh.size = Vector3(0.008, 0.017, 0.022)
	var seg_colors: Array[Color] = [
		Color(1.00, 0.16, 0.06),  # 0: 20% Low Red
		Color(1.00, 0.64, 0.05),  # 1: 40% Amber
		Color(0.10, 0.96, 0.32),  # 2: 60% Green
		Color(0.10, 0.96, 0.32),  # 3: 80% Green
		Color(0.10, 0.98, 0.38),  # 4: 100% Full Green
	]
	for i in range(5):
		var m := _make_led_mat(seg_colors[i], 2.8)
		_pump_tank_led_mats.append(m)
		var mi := MeshInstance3D.new()
		mi.mesh = seg_mesh
		mi.position = Vector3(-0.0155, 0.255 + float(i) * 0.025, led_z)
		mi.material_override = m
		mi.layers = LAYER_EXTERIOR
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_pump_root.add_child(mi)

	# 2. Pump Pressure / Hydrant Supply / Governor Status LEDs (flush on panel face)
	var dot_mesh := SphereMesh.new()
	dot_mesh.radius = 0.008
	dot_mesh.height = 0.016
	dot_mesh.radial_segments = 10
	dot_mesh.rings = 6

	_pump_status_ok_mat = _make_led_mat(Color(0.10, 0.98, 0.34), 3.0)
	_pump_hydrant_led_mat = _make_led_mat(Color(0.12, 0.96, 0.42), 2.4)
	_pump_gov_led_mat = _make_led_mat(Color(1.00, 0.64, 0.06), 2.4)

	var status_specs := [
		["LED_PumpOK",      Vector3(-0.006, 0.365, PUMP_ZC - 0.24), _pump_status_ok_mat],
		["LED_HydrantSup",  Vector3(-0.006, -0.215, PUMP_ZC), _pump_hydrant_led_mat],       # above the steamer cap
		["LED_GovPress",    Vector3(-0.006, -0.200, 0.040), _pump_gov_led_mat],              # right of the governor OLED
	]
	for sp in status_specs:
		var mi := MeshInstance3D.new()
		mi.name = sp[0]
		mi.mesh = dot_mesh
		mi.position = sp[1]
		mi.material_override = sp[2]
		mi.layers = LAYER_EXTERIOR
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		_pump_root.add_child(mi)

	# 3. Subtle Localized Night Panel Task-Light (Layer 2 ONLY — illuminates stainless gauges & chrome caps!)
	_pump_task_light = OmniLight3D.new()
	_pump_task_light.name = "PumpPanel_NightTaskLight"
	_pump_task_light.position = Vector3(-0.18, 0.36, PUMP_ZC)
	_pump_task_light.light_color = Color(0.95, 0.97, 1.0)
	_pump_task_light.light_energy = 0.20
	_pump_task_light.omni_range = 1.65
	_pump_task_light.omni_attenuation = 1.6
	_pump_task_light.shadow_enabled = false
	_pump_task_light.light_cull_mask = LAYER_EXTERIOR
	_pump_root.add_child(_pump_task_light)


func _bind_pump_dynamic_materials(root: Node) -> void:
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			if mat is StandardMaterial3D and mat.resource_name == "Pump_TaskLight_Lens":
				var dup := mat.duplicate() as StandardMaterial3D
				dup.emission_enabled = true
				mi.set_surface_override_material(s, dup)
				_pump_flood_lens_mat = dup


# =============================================================================
# REAL-TIME UPDATE LOOP (NEEDLES, NIGHT BACKLIGHTS, WHELEN LEDS & 4 Hz MDC)
# =============================================================================

func _process(delta: float) -> void:
	if not _is_setup or engine9 == null:
		return
	_anim_t += delta

	var in_cab := engine9.is_driven and engine9.is_first_person
	if in_cab:
		_update_gauge_needles(delta)
	_update_night_and_strobe_lighting(delta)

	# Redraw live Toughbook MDC ONLY when seated inside 1P Cab (0.00 ms CPU cost on foot!)
	_mdc_timer += delta
	if in_cab and not _mdc_was_in_cab:        # Taking the seat: never show what was on the screen when we last left it
		_mdc_timer = MDC_UPDATE_INTERVAL
		_mdc_dirty = true
	_mdc_was_in_cab = in_cab
	if _mdc_timer >= MDC_UPDATE_INTERVAL:
		_mdc_timer = 0.0
		if in_cab:
			if not _telemetry_supplied and engine9.world_data != null:
				var hyd := engine9.world_data.find_nearest_hydrant(engine9.global_position.x, engine9.global_position.z)
				_hydrant_dist_m = float(hyd.get("dist_m", 0.0))
				_opticom_str = "OPTICOM ACTIVE" if (engine9.strobes_on and absf(engine9.speed_mps) > 1.0) else ("OPTICOM ARMED" if engine9.strobes_on else "STANDBY")
				_mdc_dirty = true
			if _mdc_dirty or engine9.strobes_on or _mdc_live_state() != _mdc_shown:
				_redraw_mdc_texture()


func _update_gauge_needles(delta: float) -> void:
	# 1. Speedometer (0 - 70 MPH)
	var target_mph := clampf(engine9.get_speed_mph(), 0.0, 70.0)
	_disp_mph = lerpf(_disp_mph, target_mph, clampf(delta * 9.0, 0.0, 1.0))

	# 2. Tachometer (600 - 2500 RPM): authentic Allison 6-speed heavy diesel shift curve
	var spd := absf(engine9.speed_mps)
	var thr := absf(engine9.last_throttle)
	var gear_top := 5.5
	if spd > 19.0: gear_top = 29.0
	elif spd > 13.5: gear_top = 20.5
	elif spd > 9.0: gear_top = 14.5
	elif spd > 5.2: gear_top = 9.8
	var gear_frac := clampf(spd / gear_top, 0.0, 1.0)
	var idle_tremor := sin(_anim_t * 28.0) * 14.0
	var target_rpm := clampf(650.0 + gear_frac * 1380.0 + thr * 420.0 + idle_tremor, 600.0, 2480.0)
	_disp_rpm = lerpf(_disp_rpm, target_rpm, clampf(delta * 7.5, 0.0, 1.0))

	# 3. Air Brake Pressure (0 - 150 PSI): dips cleanly under braking or Grover air horn, recovers via governor
	var horn_on := engine9.siren_audio != null and engine9.siren_audio.air_horn_active
	var braking := (engine9.speed_mps > 0.6 and engine9.last_throttle < -0.1) or (absf(engine9.speed_mps) > 0.5 and Input.is_key_pressed(KEY_SPACE))
	var target_psi := 124.0
	if horn_on:
		target_psi = 104.0
	elif braking:
		target_psi = 112.0
	elif absf(engine9.speed_mps) < 0.25:
		target_psi = 120.0
	_disp_air_psi = lerpf(_disp_air_psi, target_psi, clampf(delta * 2.2, 0.0, 1.0))

	# 4. Water Tank (0 - 500 GAL)
	_disp_water_gal = lerpf(_disp_water_gal, _tank_gal, clampf(delta * 5.0, 0.0, 1.0))

	# Apply exact Z rotations (0% = +CCW left, 100% = -CW right)
	if _needle_speed:
		_needle_speed.rotation.z = deg_to_rad(lerpf(135.0, -135.0, _disp_mph / 70.0))
	if _needle_tach:
		_needle_tach.rotation.z = deg_to_rad(lerpf(135.0, -135.0, _disp_rpm / 2500.0))
	if _needle_air:
		_needle_air.rotation.z = deg_to_rad(lerpf(130.0, -130.0, _disp_air_psi / 150.0))
	if _needle_water:
		_needle_water.rotation.z = deg_to_rad(lerpf(130.0, -130.0, _disp_water_gal / 500.0))


func _update_night_and_strobe_lighting(_delta: float) -> void:
	var nf := clampf(weather_ctrl.night_factor, 0.0, 1.0) if weather_ctrl != null else 0.0
	var strobes := engine9.strobes_on
	var siren_active := engine9.siren_audio != null and (engine9.siren_audio.siren_mode > 0 or engine9.siren_audio.air_horn_active)

	# 1. Night-vision red/amber switch & gauge backlighting (crisp in day, rich glow at dusk/night)
	if _mat_switch_backlight:
		_mat_switch_backlight.emission_energy_multiplier = lerpf(0.65, 2.35, nf)
	if _mat_gauge_dials:
		_mat_gauge_dials.emission_energy_multiplier = lerpf(0.65, 2.10, nf)
	if _mat_radio_lcd:
		_mat_radio_lcd.emission_energy_multiplier = lerpf(0.85, 1.95, nf)
	if _mat_rocker_red:
		_mat_rocker_red.emission_energy_multiplier = lerpf(0.45, 2.20, nf) * (1.25 if strobes else 0.45)
	if _mat_rocker_amber:
		_mat_rocker_amber.emission_energy_multiplier = lerpf(0.35, 1.85, nf)
	if _mat_map_lens:
		_mat_map_lens.emission_energy_multiplier = lerpf(0.25, 1.25, nf)
	if _needle_mat:
		_needle_mat.emission_energy_multiplier = lerpf(2.2, 4.0, nf)
	if _cab_night_dash_light:
		_cab_night_dash_light.light_energy = 0.34 * nf
	if _mdc_mat:
		var mdc_b := lerpf(1.0, 0.82, nf)
		_mdc_mat.albedo_color = Color(mdc_b, mdc_b * 1.01, mdc_b * 1.03)

	# 2. Overhead Whelen CenCom Flashing Red/Green/Amber Status LEDs
	var phase_a := fmod(_anim_t * 6.5, 1.0) < 0.46
	var phase_b := fmod(_anim_t * 6.5 + 0.5, 1.0) < 0.46
	var sweep_idx := int(floor(_anim_t * 5.0)) % 2
	var opt_active := "ACTIVE" in _opticom_str.to_upper() or "PREEMPT" in _opticom_str.to_upper() or "GREEN" in _opticom_str.to_upper()

	if _whelen_led_mats.size() == 8:
		_set_led_energy(_whelen_led_mats[0], 3.8 if (strobes and phase_a) else 0.08)
		_set_led_energy(_whelen_led_mats[1], 3.8 if (strobes and phase_b) else 0.08)
		_set_led_energy(_whelen_led_mats[2], 3.0 if strobes else 0.15)
		_set_led_energy(_whelen_led_mats[3], 2.8 if (strobes and sweep_idx == 0) else (0.7 * nf + 0.08))
		_set_led_energy(_whelen_led_mats[4], 2.8 if (strobes and sweep_idx == 1) else (0.7 * nf + 0.08))
		_set_led_energy(_whelen_led_mats[5], 3.4 if (strobes and (opt_active or phase_a)) else 0.12)
		_set_led_energy(_whelen_led_mats[6], 3.8 if (strobes and phase_b) else 0.08)
		_set_led_energy(_whelen_led_mats[7], 3.8 if (strobes and phase_a) else 0.08)

	# 3. Gauge Panel Telltale LEDs
	if _telltale_led_mats.size() == 6:
		_set_led_energy(_telltale_led_mats[0], 3.2 if (strobes and phase_a) else 0.10)
		_set_led_energy(_telltale_led_mats[1], 3.0 if (opt_active or (strobes and absf(engine9.speed_mps) > 1.0)) else 0.12)
		_set_led_energy(_telltale_led_mats[2], 3.2 if siren_active else 0.08)
		_set_led_energy(_telltale_led_mats[3], 2.4 if absf(engine9.speed_mps) < 0.25 else 0.08)
		_set_led_energy(_telltale_led_mats[4], 2.2 if _disp_air_psi >= 90.0 else 0.10)
		_set_led_energy(_telltale_led_mats[5], 2.6 if _tank_gal >= 100.0 else (3.6 if phase_a else 0.15))

	# 4. Exterior Side Pump Panel Live LEDs & Night Task-Light (Layer 2)
	_apply_pump_panel_leds(nf, phase_a)


func _apply_pump_panel_leds(nf: float, phase_a: bool) -> void:
	var tank_frac := clampf(_tank_gal / 500.0, 0.0, 1.0)
	var low_tank_blink := (_tank_gal > 0.5 and _tank_gal < 90.0)
	for i in range(_pump_tank_led_mats.size()):
		var thresh := float(i) * 0.20 + 0.02
		var lit := tank_frac >= thresh
		if i == 0 and low_tank_blink:
			_set_led_energy(_pump_tank_led_mats[i], 3.8 if phase_a else 0.15)
		else:
			_set_led_energy(_pump_tank_led_mats[i], (3.2 if nf > 0.25 else 2.2) if lit else 0.06)

	if _pump_status_ok_mat:
		if _pump_panel_telemetry_active:
			if _pump_discharge_psi >= 8.0 and _pump_active_discharges > 0:
				var p_norm := clampf(_pump_discharge_psi / 250.0, 0.0, 1.0)
				_pump_status_ok_mat.emission = Color(0.08, 1.00, 0.44)
				_set_led_energy(_pump_status_ok_mat, lerpf(2.4, 4.6, p_norm) + 0.4 * sin(_anim_t * 5.0))
			elif _pump_discharge_psi >= 8.0:
				_pump_status_ok_mat.emission = Color(0.10, 0.96, 0.34)
				_set_led_energy(_pump_status_ok_mat, 2.5)
			else:
				_pump_status_ok_mat.emission = Color(1.00, 0.18, 0.06)
				_set_led_energy(_pump_status_ok_mat, 3.4 if phase_a else 0.35)
		else:
			_set_led_energy(_pump_status_ok_mat, 3.0 + 0.6 * sin(_anim_t * 3.0))

	if _pump_hydrant_led_mat:
		var hyd_on := _pump_hydrant_flowing if _pump_panel_telemetry_active else _hydrant_connected
		if hyd_on and (not _pump_panel_telemetry_active or _pump_intake_psi >= 5.0):
			_pump_hydrant_led_mat.emission = Color(0.08, 1.00, 0.36)
			_set_led_energy(_pump_hydrant_led_mat, 3.8)
		elif hyd_on:
			# LDH connected & flowing at steamer, waiting for Hydrant Intake valve open
			_pump_hydrant_led_mat.emission = Color(0.20, 0.88, 1.00)
			_set_led_energy(_pump_hydrant_led_mat, 3.2 if phase_a else 0.65)
		elif _hydrant_dist_m < 25.0:
			_pump_hydrant_led_mat.emission = Color(1.00, 0.62, 0.06)
			_set_led_energy(_pump_hydrant_led_mat, 2.8 if phase_a else 0.45)
		else:
			_pump_hydrant_led_mat.emission = Color(0.18, 0.60, 0.26)
			_set_led_energy(_pump_hydrant_led_mat, 0.45)

	if _pump_gov_led_mat:
		if _pump_panel_telemetry_active:
			var g_norm := clampf(_pump_discharge_psi / 250.0, 0.0, 1.0)
			if _pump_discharge_psi < 8.0:
				_pump_gov_led_mat.emission = Color(0.45, 0.32, 0.14)
				_set_led_energy(_pump_gov_led_mat, 0.45)
			elif _pump_discharge_psi <= 160.0:
				_pump_gov_led_mat.emission = Color(0.20, 0.96, 0.46)
				_set_led_energy(_pump_gov_led_mat, lerpf(2.0, 3.4, g_norm))
			else:
				_pump_gov_led_mat.emission = Color(1.00, 0.36, 0.06)
				_set_led_energy(_pump_gov_led_mat, lerpf(3.4, 4.8, g_norm))
		else:
			_set_led_energy(_pump_gov_led_mat, lerpf(1.8, 3.2, nf))

	if _pump_flood_lens_mat:
		_pump_flood_lens_mat.emission_energy_multiplier = lerpf(1.1, 4.2, nf)
	if _pump_task_light:
		var pump_boost := 0.28 if (_pump_panel_telemetry_active and _pump_active_discharges > 0 and _pump_discharge_psi >= 8.0) else 0.0
		_pump_task_light.light_energy = lerpf(0.18, 1.55, nf) + pump_boost


func _set_led_energy(mat: StandardMaterial3D, energy: float) -> void:
	mat.emission_energy_multiplier = energy


# =============================================================================
# LIVE 4 Hz PANASONIC TOUGHBOOK MDC TOUCH SCREEN RENDERER (`ImageTexture`)
# =============================================================================

func _redraw_mdc_texture() -> void:
	_mdc_dirty = false
	_mdc_shown = _mdc_live_state() if engine9 != null else []
	# Background: deep navy-charcoal Portland BOEC CAD night-safe UI
	_fill_rect(0, 0, MDC_TEX_W, MDC_TEX_H, 10, 15, 24)
	_stroke_rect(2, 2, MDC_TEX_W - 4, MDC_TEX_H - 4, 42, 68, 96, 2)

	# 1. Top Crimson PFR BOEC Header Bar (y: 4..44)
	_fill_rect(4, 4, MDC_TEX_W - 8, 40, 158, 18, 22)
	_fill_rect(4, 44, MDC_TEX_W - 8, 2, 232, 178, 54)
	_draw_text("BOEC FMA 09 | ENGINE 9", 14, 15, 2, 250, 248, 242)

	var code3 := engine9 != null and engine9.strobes_on
	var flash_on := fmod(_anim_t * 4.0, 1.0) < 0.55
	if code3:
		if flash_on:
			_fill_rect(356, 9, 92, 28, 245, 52, 28)
		else:
			_fill_rect(356, 9, 92, 28, 195, 118, 18)
		_draw_text("CODE 3", 367, 16, 2, 255, 255, 255)
	else:
		_fill_rect(356, 9, 92, 28, 22, 148, 68)
		_draw_text("AVAIL", 373, 16, 2, 245, 255, 248)

	_draw_text(_mdc_clock(), 456, 16, 2, 245, 232, 172)

	# 2. Incident / Callout Address Banner (left main column x: 10..356, y: 54..116)
	_fill_rect(10, 54, 346, 64, 17, 27, 44)
	var has_call := not _callout_name.to_upper().begins_with("STANDBY")
	if has_call:
		_stroke_rect(10, 54, 346, 64, 245, 128, 32, 2)
		_draw_text("ACTIVE BOEC DISPATCH CALLOUT", 20, 62, 1, 255, 172, 58)
	else:
		_stroke_rect(10, 54, 346, 64, 48, 126, 176, 2)
		_draw_text("BOEC CAD STATUS / ASSIGNMENT", 20, 62, 1, 102, 206, 248)

	var call_up := _callout_name.to_upper()
	var line1 := call_up.substr(0, 26)
	var line2 := call_up.substr(26, 26).strip_edges() if call_up.length() > 26 else "FMA 09 PRIMARY RESPONSE"
	_draw_text(line1, 20, 77, 2, 246, 250, 255)
	_draw_text(line2, 20, 99, 1, 172, 214, 238)

	# 3. Four Live Telemetry Cards (2x2 Grid, x: 10..356, y: 126..288)
	# Card A: SPEED & TRANSMISSION (x: 10..178, y: 126..202)
	_fill_rect(10, 126, 168, 76, 16, 24, 38)
	_stroke_rect(10, 126, 168, 76, 44, 78, 112, 1)
	_draw_text("APPARATUS SPEED", 18, 134, 1, 132, 176, 212)
	var mph_i := int(round(engine9.get_speed_mph())) if engine9 != null else 0
	var gear_s := "N"
	if engine9 != null:
		gear_s = "R" if engine9.speed_mps < -0.2 else ("D" if engine9.speed_mps > 0.2 else "N")
	_draw_text("%02d MPH" % mph_i, 18, 150, 3, 72, 248, 162)
	_draw_text("GEAR:%s  %4d RPM" % [gear_s, int(round(_disp_rpm))], 18, 184, 1, 205, 224, 238)

	# Card B: OPTICOM PREEMPTION (x: 186..356, y: 126..202)
	_fill_rect(186, 126, 170, 76, 16, 24, 38)
	var opt_u := _opticom_str.to_upper()
	var opt_hot := "PREEMPT" in opt_u or "ACTIVE" in opt_u or "GREEN" in opt_u
	if opt_hot:
		_stroke_rect(186, 126, 170, 76, 48, 226, 112, 2)
	else:
		_stroke_rect(186, 126, 170, 76, 44, 78, 112, 1)
	_draw_text("PBOT OPTICOM IR", 194, 134, 1, 132, 176, 212)
	# Status indicator bar
	if opt_hot:
		_fill_rect(194, 150, 152, 24, 18, 142, 62)
		_draw_text("PREEMPT GREEN", 204, 156, 2, 235, 255, 240)
	else:
		_fill_rect(194, 150, 152, 24, 32, 48, 68)
		_draw_text(opt_u.substr(0, 12), 200, 156, 2, 245, 198, 72)
	_draw_text(opt_u.substr(0, 22), 194, 184, 1, 170, 206, 228)

	# Card C: WATER TANK & HYDRANT SUPPLY (x: 10..178, y: 210..288)
	_fill_rect(10, 210, 168, 78, 16, 24, 38)
	_stroke_rect(10, 210, 168, 78, 44, 78, 112, 1)
	_draw_text("BOOSTER TANK / HYD", 18, 218, 1, 132, 176, 212)
	var gal_i := int(round(_tank_gal))
	_draw_text("%3d/500 GAL" % gal_i, 18, 232, 2, 82, 214, 255)
	# Tank progress bar
	_fill_rect(18, 252, 150, 10, 28, 38, 52)
	var bar_w := int(round(148.0 * clampf(_tank_gal / 500.0, 0.0, 1.0)))
	if _tank_gal < 100.0:
		_fill_rect(19, 253, bar_w, 8, 242, 54, 36)
	elif _tank_gal < 220.0:
		_fill_rect(19, 253, bar_w, 8, 245, 178, 32)
	else:
		_fill_rect(19, 253, bar_w, 8, 42, 188, 248)
	if _hydrant_connected:
		_draw_text("HYD: CONN 65 PSI", 18, 270, 1, 74, 248, 128)
	else:
		_draw_text("HYD: %.0fM (%.0f FT)" % [_hydrant_dist_m, _hydrant_dist_m * 3.28084], 18, 270, 1, 242, 206, 86)

	# Card D: STROBES & SIREN SYSTEMS (x: 186..356, y: 210..288)
	_fill_rect(186, 210, 170, 78, 16, 24, 38)
	_stroke_rect(186, 210, 170, 78, 44, 78, 112, 1)
	_draw_text("WARNING / SIREN", 194, 218, 1, 132, 176, 212)
	var siren_s := engine9.siren_audio.get_siren_label() if (engine9 != null and engine9.siren_audio != null) else "OFF"
	if code3:
		_fill_rect(194, 232, 152, 20, 198, 28, 24)
		_draw_text("STROBES: ON", 204, 236, 2, 255, 250, 248)
	else:
		_fill_rect(194, 232, 152, 20, 38, 46, 58)
		_draw_text("STROBES: OFF", 198, 236, 2, 165, 178, 192)
	var siren_on := siren_s != "OFF"
	var sir_col_r := 255 if siren_on else 160
	var sir_col_g := 184 if siren_on else 190
	var sir_col_b := 48 if siren_on else 210
	_draw_text("SIREN: " + siren_s.substr(0, 8), 194, 260, 2, sir_col_r, sir_col_g, sir_col_b)

	# 4. Right-Side Portland FMA 09 Tactical GIS Mini-Map (x: 364..502, y: 54..288)
	_fill_rect(364, 54, 138, 234, 12, 22, 34)
	_stroke_rect(364, 54, 138, 234, 48, 96, 136, 2)
	_draw_text("FMA 09 MAP", 386, 62, 1, 122, 212, 250)
	# Subtle Portland street grid
	for gx in range(374, 498, 18):
		_fill_rect(gx, 76, 1, 198, 24, 44, 62)
	for gy in range(84, 274, 20):
		_fill_rect(370, gy, 126, 1, 24, 44, 62)
	# FMA 09 boundary box (crimson)
	_stroke_rect(376, 86, 114, 174, 210, 56, 48, 2)
	# Key arterials: SE Cesar E Chavez Blvd (gold vertical), SE Hawthorne & SE Belmont (cyan horizontal)
	_fill_rect(418, 76, 4, 198, 238, 182, 34)
	_fill_rect(370, 146, 126, 3, 46, 198, 238)
	_fill_rect(370, 192, 126, 3, 46, 198, 238)
	# Station 9 marker + live Engine 9 GPS blip
	_fill_rect(424, 170, 7, 7, 245, 72, 48)
	var mx := 420
	var my := 174
	if engine9 != null:
		mx = clampi(420 + int(round(engine9.global_position.x * 0.055)), 374, 492)
		my = clampi(174 + int(round(engine9.global_position.z * 0.055)), 84, 266)
	_fill_rect(mx - 4, my - 4, 9, 9, 48, 255, 132)
	_stroke_rect(mx - 5, my - 5, 11, 11, 255, 255, 255, 1)
	_draw_text("CHAVEZ / HAW", 374, 276, 1, 152, 192, 218)

	# 5. Bottom Toughbook Touch Soft-Keys Bar (y: 296..328)
	var keys := ["ENRT", "ONSC", "PUMP", "MAP", "OPS1"]
	var active_k := 2 if _hydrant_connected else (0 if (engine9 != null and absf(engine9.speed_mps) > 0.5) else 4)
	for i in range(keys.size()):
		var kx := 10 + i * 99
		if i == active_k:
			_fill_rect(kx, 296, 92, 30, 32, 126, 196)
			_stroke_rect(kx, 296, 92, 30, 145, 224, 255, 2)
			_draw_text(keys[i], kx + 18, 304, 2, 255, 255, 255)
		else:
			_fill_rect(kx, 296, 92, 30, 22, 32, 48)
			_stroke_rect(kx, 296, 92, 30, 56, 82, 112, 1)
			_draw_text(keys[i], kx + 18, 304, 2, 178, 202, 224)

	_mdc_tex.update(_mdc_img)


func _fill_rect(x: int, y: int, w: int, h: int, r: int, g: int, b: int) -> void:
	var x0 := maxi(0, x)
	var y0 := maxi(0, y)
	var x1 := mini(MDC_TEX_W, x + w)
	var y1 := mini(MDC_TEX_H, y + h)
	if x1 <= x0 or y1 <= y0 or _mdc_img == null:
		return
	_mdc_img.fill_rect(Rect2i(x0, y0, x1 - x0, y1 - y0), Color8(r, g, b, 255))


func _stroke_rect(x: int, y: int, w: int, h: int, r: int, g: int, b: int, th: int) -> void:
	_fill_rect(x, y, w, th, r, g, b)
	_fill_rect(x, y + h - th, w, th, r, g, b)
	_fill_rect(x, y, th, h, r, g, b)
	_fill_rect(x + w - th, y, th, h, r, g, b)


func _draw_text(txt: String, x: int, y: int, scale_px: int, r: int, g: int, b: int) -> void:
	var cx := x
	var adv := 6 * scale_px
	for idx in range(txt.length()):
		var ch := txt.substr(idx, 1)
		var rows: Array = FONT_5X7.get(ch, FONT_5X7[" "])
		for ry in range(7):
			var bits: int = rows[ry]
			if bits == 0:
				continue
			for rx in range(5):
				if (bits & (16 >> rx)) != 0:
					_fill_rect(cx + rx * scale_px, y + ry * scale_px, scale_px, scale_px, r, g, b)
		cx += adv


# =============================================================================
# UTILITIES
# =============================================================================

func _make_led_mat(col: Color, energy: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col * 0.45
	m.roughness = 0.16
	m.emission_enabled = true
	m.emission = col
	m.emission_energy_multiplier = energy
	return m


func _configure_layers(node: Node, layer_mask: int, cast_shadows: bool) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = layer_mask
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in node.get_children():
		_configure_layers(c, layer_mask, cast_shadows)
