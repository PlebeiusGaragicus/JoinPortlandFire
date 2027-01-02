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
## With `v17_engine9_pierce_cab.glb` exported (scripts/build_v17_engine9_pierce_cab.py) the cab and the pump panel are the real
## Engine 9's, modelled from photos: nine-dial dash, Command Zone pod, overhead switch banks, split mirrors, A171 pump panel.
## Without it everything above is built as before.
##
## 3-Line Hookup in `main.gd` (right after `engine9` is added to the tree):
##   var cab_upgrade := Engine9CabUpgrade.new()
##   add_child(cab_upgrade)
##   cab_upgrade.setup(engine9, weather_ctrl)
## Optional telemetry feed in `_refresh_hud(...)`. The callout is a name or the whole dispatch state ("name", else "address"):
##   cab_upgrade.update_mdc_telemetry(callout_str, float(hyd["dist_m"]), false, 500.0, sig_s)

const CAB_CONSOLE_GLB := "res://assets_v4/e9_cab_console_aaa.glb"
const PUMP_PANEL_GLB := "res://assets_v4/e9_pump_panel_aaa.glb"
const REAL_CAB_GLB := "res://assets_v4/v17_engine9_pierce_cab.glb"

const LAYER_EXTERIOR := 2
const LAYER_CAB_1P := 4

# View-dependent detail. Distances are from the active camera to Engine 9's origin, ranges to the part itself
const CAB_DETAIL_END_M := 12.0       # Cab console, needles, LEDs & MDC
const PUMP_SHADOW_END_M := 12.0      # The pump panel's handles stop casting into the shadow maps
const PARKED_THROTTLE_M := 18.0      # Parked and further away than this: lights & LEDs refresh at 4 Hz
const PARKED_UPDATE_INTERVAL := 0.25
const PUMP_LED_VIS_END := 36.0
const PUMP_PANEL_VIS_END := 65.0     # One mesh with its steel faceplate: culled sooner, bare paint would show in its place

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

# The real cab. Dial sweeps, lamp positions and node names match scripts/build_v17_engine9_pierce_cab.py
const REAL_NODES: Array[String] = [
	"Pierce_DashCluster", "SteeringWheel_Pivot", "Pierce_CommandZone_Console", "Overhead_SwitchBank_Left",
	"Overhead_SwitchBank_Right", "Mirrors_WestCoast", "PumpPanel_A171_Real",
]
const REAL_STEER_RATIO := 4.5                              # same as engine9_controller.gd gives the old wheel
const REAL_MDC_SHIFT := Vector3(0.26, 0.035, 0.0)          # Toughbook and radio move over for the Command Zone pod
const REAL_COOLANT_F := 192.0
const REAL_PUMP_LED_Z := 0.3625
const REAL_PUMP_LED_DY := 0.014
const REAL_MASTER_FULL_PSI := 600.0
const REAL_MASTER_SWEEP_DEG := 130.0

# Cummins L9 (450 HP) + Allison 3000 EVS 6-speed + Dual Air-Brake Reservoir Physics (Pierce Enforcer A171)
const CUMMINS_IDLE_RPM := 650.0
const CUMMINS_REDLINE_RPM := 2200.0
const AIR_GOV_CUTOUT_PSI := 125.0
const AIR_GOV_CUTIN_PSI := 112.0
const AIR_LOW_WARN_PSI := 65.0
const AIR_MIN_PSI := 32.0
const ALLISON_UP_MPS: Array[float] = [4.7, 8.7, 13.2, 18.1, 23.2]     # 1->2..5->6 shift points (~10.5..52 MPH)
const ALLISON_DOWN_HYST_MPS := 1.6
const ALLISON_GEAR_SPAN: Array[Vector2] = [
	Vector2(0.0, 5.2),     # 1st
	Vector2(3.1, 9.4),     # 2nd
	Vector2(7.0, 14.0),    # 3rd
	Vector2(11.4, 19.0),   # 4th (direct 1:1)
	Vector2(16.2, 24.4),   # 5th (OD)
	Vector2(21.2, 33.5),   # 6th (OD)
]
## Lens colour of every live lamp: the two overhead banks, then the dash telltales
const REAL_LAMPS: Dictionary = {
	"LED_EmergencyMaster": Color(0.10, 0.95, 0.42), "LED_LoadManager": Color(0.60, 1.00, 0.76),
	"LED_PerimeterLights": Color(0.60, 1.00, 0.76), "LED_SirenBrake": Color(1.00, 0.07, 0.05),
	"LED_FogLights": Color(0.10, 0.95, 0.42), "LED_LightDimmer": Color(0.10, 0.95, 0.42),
	"LED_DriverAlley": Color(1.00, 0.07, 0.05), "LED_DriverScene": Color(1.00, 0.07, 0.05),
	"LED_FrontScene": Color(1.00, 0.24, 0.07), "LED_RearScene": Color(1.00, 0.24, 0.07),
	"LED_OfficerScene": Color(0.10, 0.95, 0.42), "LED_OfficerAlley": Color(0.10, 0.95, 0.42),
	"LED_TT_Code3": Color(1.00, 0.10, 0.06), "LED_TT_Opticom": Color(0.12, 0.98, 0.38),
	"LED_TT_Siren": Color(1.00, 0.60, 0.06), "LED_TT_Park": Color(1.00, 0.12, 0.06),
	"LED_TT_Air": Color(0.18, 0.92, 0.45), "LED_TT_Water": Color(0.18, 0.76, 1.00),
}
const TELLTALE_NAMES: Array[String] = ["LED_TT_Code3", "LED_TT_Opticom", "LED_TT_Siren", "LED_TT_Park", "LED_TT_Air", "LED_TT_Water"]

enum Cut { KEEP, DROP, MOVE }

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
var _pump_casters: Array[GeometryInstance3D] = []
var _pump_casting: bool = true
var _cam_dist: float = 0.0
var _parked_t: float = 0.0

# 4 Real Rotating Red Backlit 3D Gauge Needles
var _needle_speed: Node3D
var _needle_tach: Node3D
var _needle_air: Node3D
var _needle_water: Node3D
var _needle_mat: StandardMaterial3D

# The real cab (all null or empty while its GLB is missing)
var _real: Dictionary = {}                 # node name -> Node3D, filled by _load_real_cab()
var _needle_rear_air: Node3D
var _real_wheel: Node3D
var _real_speed_lbl: Label3D
var _real_speed_shown: int = -1
var _real_glow_mats: Array[StandardMaterial3D] = []
var _lamps: MultiMesh                      # every lamp lens in one draw call
var _lamp_idx: Dictionary = {}             # lamp name -> instance
var _lamp_level: PackedFloat32Array = PackedFloat32Array()
var _lamp_colors: PackedColorArray = PackedColorArray()
var _cz_indicators_mm: MultiMesh           # Command Zone LCD live tank bar, interlock tiles & rig plan-view overlay
var _cz_ind_colors: PackedColorArray = PackedColorArray()
var _cz_status_lbl: Label3D
var _cz_status_shown: String = ""
var _cz_status_col_key: int = -1
var _cz_tank_lbl: Label3D
var _cz_tank_shown: int = -1
var _pump_needle_in: Node3D
var _pump_needle_out: Node3D
var _pump_wye: Node3D
var _pump_barrel: Node3D
var _pump_live_hw: Node
var _supply_line_on: bool = false         # from the HUD feed: _hydrant_connected is written by both feeds and may alternate
var _disp_intake_psi: float = 0.0
var _disp_discharge_psi: float = 0.0
var _disp_coolant_f: float = REAL_COOLANT_F

# Cached sibling apparatus telemetry nodes (resolved lazily once — zero per-frame tree search!)
var _compartments_ref: Node = null
var _real_equip_ref: Node = null
var _sibling_retry_t: float = 0.0

# Smoothed vehicle & instrument states (Cummins L9 + Allison 6-speed + Dual Air Reservoirs)
var _disp_mph: float = 0.0
var _disp_rpm: float = CUMMINS_IDLE_RPM
var _allison_gear: int = 0                # -1=R, 0=N/P, 1..6=D1..D6
var _shift_dip_t: float = 0.0
var _air_primary_psi: float = 124.0
var _air_secondary_psi: float = 122.5
var _air_governor_charging: bool = false
var _air_was_braking: bool = false
var _air_was_parked: bool = true
var _air_brake_cd: float = 0.0
var _disp_air_psi: float = 124.0
var _disp_rear_air_psi: float = 122.5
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
var _mdc_shown: Array = []             # retained for compatibility; zero-alloc primitive checks drive redraws
var _mdc_last_clock: String = ""
var _mdc_last_mph: int = -1
var _mdc_last_gear: int = -99
var _mdc_last_siren: String = ""
var _mdc_last_strobes: bool = false
var _mdc_last_warn_mask: int = -1
var _mdc_last_air_psi: int = -1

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
	process_priority = 100               # After whatever moves or switches cameras, so the cab is there on the first frame

	_load_real_cab()
	_retire_legacy_mdt_placeholder()
	if not _real.is_empty():
		_recut_mesh(_find_first_mesh_instance(engine9.cockpit_aaa) if engine9.cockpit_aaa != null else null, _cut_cockpit)
	# Retire legacy green Label3D digital dash readout so it never double-overlaps our AAA Pierce gauges!
	if engine9._dash_digital_lbl != null:
		engine9._dash_digital_lbl.visible = false
	_polish_cockpit_interior_materials()
	_build_layer4_cab_console()
	if _real.is_empty():
		_build_layer4_3d_gauge_needles()
	else:
		_build_layer4_real_cab()
	_build_layer4_whelen_and_telltale_leds()
	_build_layer4_live_mdc_screen()
	_build_layer2_exterior_pump_panel()
	_air_was_parked = engine9.parking_brake
	_refresh_sibling_refs()

	_update_night_and_strobe_lighting(0.0)
	_redraw_mdc_texture()
	print("[Engine9CabUpgrade] V10-L AAA Cab Console + Pierce Enforcer Live Dash/CommandZone + 4Hz MDC (L4) & Side Pump Panel (L2) ready!")


func get_air_pressure_primary_psi() -> float:
	return _air_primary_psi


func get_air_pressure_secondary_psi() -> float:
	return _air_secondary_psi


func set_air_pressure_psi(primary_psi: float, secondary_psi: float = -1.0) -> void:
	_air_primary_psi = clampf(primary_psi, AIR_MIN_PSI, AIR_GOV_CUTOUT_PSI)
	_air_secondary_psi = clampf(secondary_psi if secondary_psi >= 0.0 else primary_psi - 1.5, AIR_MIN_PSI, AIR_GOV_CUTOUT_PSI)
	if minf(_air_primary_psi, _air_secondary_psi) <= AIR_GOV_CUTIN_PSI:
		_air_governor_charging = true
	_mdc_dirty = true


func is_low_air_warning() -> bool:
	return _air_primary_psi < AIR_LOW_WARN_PSI or _air_secondary_psi < AIR_LOW_WARN_PSI


func get_engine_rpm() -> float:
	return _disp_rpm


func get_allison_gear() -> int:
	return _allison_gear


func get_allison_gear_label() -> String:
	if engine9 != null and engine9.pump_engaged:
		return "PMP"
	if _allison_gear < 0:
		return "R"
	if _allison_gear == 0:
		return "P" if (engine9 != null and engine9.parking_brake) else "N"
	return "D%d" % _allison_gear


func is_compartment_ajar() -> bool:
	return _get_open_bay_mask() != 0


func is_ladder_rack_interlock_active() -> bool:
	return _get_ladder_rack_state() > 0


func _refresh_sibling_refs() -> void:
	if engine9 == null or engine9.visual_pivot == null:
		return
	if not is_instance_valid(_compartments_ref):
		_compartments_ref = engine9.visual_pivot.get_node_or_null("Engine9_Compartments")
	if not is_instance_valid(_real_equip_ref):
		_real_equip_ref = engine9.visual_pivot.get_node_or_null("Engine9_RealEquipment")


func _get_open_bay_mask() -> int:
	if is_instance_valid(_compartments_ref):
		if _compartments_ref.has_method("get_open_bay_mask"):
			return int(_compartments_ref.call("get_open_bay_mask"))
		if _compartments_ref.has_method("has_any_bay_open"):
			return 1 if bool(_compartments_ref.call("has_any_bay_open")) else 0
	return 0


func _get_ladder_rack_state() -> int:
	## 0 = stowed, 1 = lowered/moving (amber interlock), 2 = driving with rack down (urgent red/amber interlock)
	if not is_instance_valid(_real_equip_ref):
		return 0
	var lowered := false
	if _real_equip_ref.has_method("is_ladder_rack_lowered") and bool(_real_equip_ref.call("is_ladder_rack_lowered")):
		lowered = true
	elif _real_equip_ref.has_method("is_ladder_rack_moving") and bool(_real_equip_ref.call("is_ladder_rack_moving")):
		lowered = true
	if not lowered:
		return 0
	if _real_equip_ref.has_method("is_drive_interlock_triggered") and bool(_real_equip_ref.call("is_drive_interlock_triggered")):
		return 2
	if engine9 != null and engine9.is_driven and (absf(engine9.speed_mps) > 0.25 or not engine9.parking_brake):
		return 2
	return 1


func _get_cab_warn_mask() -> int:
	## Compact bitmask: 1=door_ajar, 2=rack_down, 4=rack_drive_interlock, 8=pump_engaged, 16=park_brake, 32=low_air
	var m := 0
	if _get_open_bay_mask() != 0:
		m |= 1
	var rs := _get_ladder_rack_state()
	if rs >= 1:
		m |= 2
	if rs >= 2:
		m |= 4
	if engine9 != null and engine9.pump_engaged:
		m |= 8
	if engine9 != null and engine9.parking_brake:
		m |= 16
	if is_low_air_warning():
		m |= 32
	return m


func update_mdc_telemetry(
	callout: Variant,
	hydrant_dist_m: float,
	hydrant_connected: bool,
	tank_gal: float,
	opticom_str: String
) -> void:
	_telemetry_supplied = true
	_supply_line_on = hydrant_connected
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
	_hide_live_master_needles()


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
			if not _real.is_empty():
				_recut_mesh(_find_first_mesh_instance(_cab_mesh_inst), _cut_console)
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

	if not _real.is_empty():
		return                             # the real dash has its own telltales, see _build_real_lamps()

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
	mdc_mount.position = MDC_ORIGIN if _real.is_empty() else MDC_ORIGIN + REAL_MDC_SHIFT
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

	if not _real.is_empty():
		_mount_real_pump_panel()
	elif ResourceLoader.exists(PUMP_PANEL_GLB):
		var sc := load(PUMP_PANEL_GLB) as PackedScene
		if sc:
			_pump_mesh_inst = sc.instantiate() as Node3D
			_pump_mesh_inst.name = "Pierce_PumpPanel_AAA_Mesh"
			_pump_root.add_child(_pump_mesh_inst)
			_configure_layers(_pump_mesh_inst, LAYER_EXTERIOR, true)
			var parts := _pump_mesh_inst.find_children("*", "GeometryInstance3D", true, false)
			parts.append(_pump_mesh_inst)
			for n in parts:
				if n is GeometryInstance3D:
					_limit_range(n as GeometryInstance3D, PUMP_PANEL_VIS_END)
					_pump_casters.append(n as GeometryInstance3D)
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
		if not _real.is_empty():           # on the blue Water Level plate, Refill at the bottom
			mi.position = Vector3(-0.0020, float(i) * REAL_PUMP_LED_DY, REAL_PUMP_LED_Z)
			mi.scale = Vector3(0.50, 0.44, 0.36)
		mi.material_override = m
		mi.layers = LAYER_EXTERIOR
		_limit_range(mi, PUMP_LED_VIS_END)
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
	if not _real.is_empty():               # beside their legends on the PumpBoss and above the No. 3 discharge
		status_specs[0][1] = Vector3(-0.0015, -0.2165, 0.042)
		status_specs[1][1] = Vector3(-0.0015, -0.2865, 0.245)
		status_specs[2][1] = Vector3(-0.0015, -0.1925, 0.042)
	for sp in status_specs:
		var mi := MeshInstance3D.new()
		mi.name = sp[0]
		mi.mesh = dot_mesh
		if not _real.is_empty():
			mi.scale = Vector3.ONE * 0.6
		mi.position = sp[1]
		mi.material_override = sp[2]
		mi.layers = LAYER_EXTERIOR
		_limit_range(mi, PUMP_LED_VIS_END)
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
# THE REAL CAB & A171 PANEL (`v17_engine9_pierce_cab.glb`)
# =============================================================================

func _load_real_cab() -> void:
	## Takes the GLB apart into `_real`. Leaves it empty, and the older cab in place, when the file is absent or incomplete.
	if not ResourceLoader.exists(REAL_CAB_GLB):
		return
	var sc := load(REAL_CAB_GLB) as PackedScene
	if sc == null:
		return
	var root := sc.instantiate()
	var found: Dictionary = {}
	for n: String in REAL_NODES:
		var part := root.find_child(n, true, false) as Node3D
		if part == null:
			push_warning("Engine9CabUpgrade: %s has no %s, keeping the older cab" % [REAL_CAB_GLB, n])
			root.free()
			return
		found[n] = part
	for n: String in REAL_NODES:
		var part: Node3D = found[n]
		part.get_parent().remove_child(part)
		_disown(part)
	root.free()
	_real = found


func _disown(node: Node) -> void:
	node.owner = null
	for c in node.get_children():
		_disown(c)


func _gauge_frame() -> Transform3D:
	return Transform3D(Basis(Vector3.RIGHT, deg_to_rad(GAUGE_PITCH_DEG)), GAUGE_ORIGIN)


func _build_layer4_real_cab() -> void:
	for n: String in REAL_NODES:
		if n == "PumpPanel_A171_Real":
			continue
		var part: Node3D = _real[n]
		_cab_root.add_child(part)
		_configure_layers(part, LAYER_CAB_1P, false)

	var dash: Node3D = _real["Pierce_DashCluster"]
	_needle_tach = dash.find_child("Needle_RPM", true, false) as Node3D
	_needle_speed = dash.find_child("Needle_MPH", true, false) as Node3D
	_needle_water = dash.find_child("Needle_Water", true, false) as Node3D
	_needle_air = dash.find_child("Needle_Air", true, false) as Node3D
	_needle_rear_air = dash.find_child("Needle_RearAir", true, false) as Node3D

	_real_wheel = (_real["SteeringWheel_Pivot"] as Node3D).find_child("Pierce_SteeringWheel", true, false) as Node3D
	if _real_wheel != null and engine9.steering_wheel_node != null:
		engine9.steering_wheel_node.visible = false

	# The pump / overheat readout the controller forces on, lifted clear of the hood and the wheel's rim
	if engine9._dash_digital_lbl != null:
		engine9._dash_digital_lbl.position = _gauge_frame() * Vector3(0.0, 0.170, 0.050)
	# The controller's turn arrows go onto the dash face, outboard of the small dials
	for side in 2:
		var lamps: Array[MeshInstance3D] = engine9._turn_lamps_l if side == 0 else engine9._turn_lamps_r
		for lamp in lamps:
			if lamp != null and lamp.layers == LAYER_CAB_1P:
				lamp.position = _gauge_frame() * Vector3(-0.240 if side == 0 else 0.232, 0.060, 0.010)

	_bind_real_glow_materials()
	_build_real_lamps()
	_build_real_speed_readout()
	_bind_real_convex_mirrors()


func _bind_real_glow_materials() -> void:
	## Dial faces, LCDs and switch legends glow through two shared atlases, so night level is two material writes.
	for n: String in REAL_NODES:
		var meshes: Array[Node] = (_real[n] as Node3D).find_children("*", "MeshInstance3D", true, false)
		meshes.append(_real[n])
		for node in meshes:
			var mi := node as MeshInstance3D
			if mi == null or mi.mesh == null:
				continue
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.mesh.surface_get_material(s) as StandardMaterial3D
				if mat == null or _real_glow_mats.has(mat) or not mat.resource_name in ["E9V17_Dash", "E9V17_Cab"]:
					continue
				mat.emission_enabled = true
				mat.emission = Color.BLACK         # the emission map alone
				mat.emission_operator = BaseMaterial3D.EMISSION_OP_ADD
				_real_glow_mats.append(mat)


func _build_real_lamps() -> void:
	## Turns the GLB's LED_* lenses into one unshaded MultiMesh: eighteen live lamps, one draw call, no material per lamp.
	var xforms: Array[Transform3D] = []
	var names: Array[String] = []
	for holder: String in ["Overhead_SwitchBank_Left", "Overhead_SwitchBank_Right", "Pierce_DashCluster"]:
		for node in (_real[holder] as Node3D).find_children("LED_*", "MeshInstance3D", true, false):
			var lens := node as MeshInstance3D
			if lens.mesh == null or not REAL_LAMPS.has(String(lens.name)):
				continue
			var xf := lens.transform
			var up := lens.get_parent() as Node3D
			while up != null and up != _cab_root:
				xf = up.transform * xf
				up = up.get_parent() as Node3D
			var box := lens.mesh.get_aabb()
			xforms.append(xf * Transform3D(Basis.from_scale(box.size), box.get_center()))
			names.append(String(lens.name))
			lens.free()
	if names.is_empty():
		return

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	var box_mesh := BoxMesh.new()
	box_mesh.size = Vector3.ONE
	box_mesh.material = mat
	_lamps = MultiMesh.new()
	_lamps.transform_format = MultiMesh.TRANSFORM_3D
	_lamps.use_colors = true
	_lamps.mesh = box_mesh
	_lamps.instance_count = names.size()
	_lamp_level.resize(names.size())
	_lamp_level.fill(-1.0)
	_lamp_colors.resize(names.size())
	for i in range(names.size()):
		_lamp_colors[i] = Color(-1.0, -1.0, -1.0, -1.0)
		_lamps.set_instance_transform(i, xforms[i])
		_lamp_idx[names[i]] = i
		_set_lamp(names[i], 0.1)

	var mmi := MultiMeshInstance3D.new()
	mmi.name = "Cab_Live_Lamps"
	mmi.multimesh = _lamps
	mmi.layers = LAYER_CAB_1P
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_cab_root.add_child(mmi)


func _set_lamp(lamp: String, energy: float) -> void:
	_set_lamp_tinted(lamp, energy, REAL_LAMPS[lamp])


func _set_lamp_tinted(lamp: String, energy: float, base_col: Color) -> void:
	var i: int = _lamp_idx.get(lamp, -1)
	if i < 0:
		return
	var c: Color = base_col * (0.10 + 0.60 * energy)
	c.a = 1.0
	if is_equal_approx(_lamp_level[i], energy) and _lamp_colors[i].is_equal_approx(c):
		return
	_lamp_level[i] = energy
	_lamp_colors[i] = c
	_lamps.set_instance_color(i, c)


func _update_switch_bank_lamps(nf: float, strobes: bool, siren_active: bool, phase_a: bool) -> void:
	var on := lerpf(2.6, 3.6, nf)
	var off := lerpf(0.10, 0.45, nf)       # legend lighting keeps the lenses findable at night
	var dark := nf > 0.35
	var parked := absf(engine9.speed_mps) < 0.25
	var ajar := is_compartment_ajar()
	var siren_turning := siren_active or (engine9.siren_audio != null and engine9.siren_audio.get_siren_label() != "OFF")
	_set_lamp("LED_EmergencyMaster", on if strobes else off)
	_set_lamp("LED_LoadManager", on if engine9.pump_engaged else on * 0.8)
	_set_lamp("LED_PerimeterLights", on if (ajar or (parked and (strobes or dark))) else off)
	_set_lamp("LED_SirenBrake", on if siren_turning else off)
	_set_lamp("LED_FogLights", on if (engine9.headlights_high or dark) else off)
	_set_lamp("LED_LightDimmer", on if (strobes and dark) else off)
	_set_lamp("LED_FrontScene", on if engine9.headlights_high else off)
	_set_lamp("LED_RearScene", on if (engine9.is_reversing or (strobes and parked)) else off)
	_set_lamp("LED_DriverScene", on if (strobes and parked and dark) else off)
	_set_lamp("LED_OfficerScene", on if (strobes and parked and dark) else off)
	_set_lamp("LED_DriverAlley", on if (engine9.turn_signal < 0 and phase_a) else off)
	_set_lamp("LED_OfficerAlley", on if (engine9.turn_signal > 0 and phase_a) else off)


func _build_real_speed_readout() -> void:
	## Live figure under GROUND SPEED + zero-allocation Command Zone LCD status indicators (1 MultiMesh + 2 Label3Ds).
	var anchor := (_real["Pierce_CommandZone_Console"] as Node3D).find_child("Anchor_GroundSpeed", true, false) as Node3D
	if anchor == null:
		return
	_real_speed_lbl = Label3D.new()
	_real_speed_lbl.name = "CommandZone_GroundSpeed"
	_real_speed_lbl.text = "0 MPH"
	_real_speed_lbl.font_size = 40
	_real_speed_lbl.pixel_size = 0.00024
	_real_speed_lbl.outline_size = 0
	_real_speed_lbl.modulate = Color(0.94, 0.97, 1.0)
	_real_speed_lbl.double_sided = false
	_real_speed_lbl.layers = LAYER_CAB_1P
	_real_speed_lbl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	anchor.add_child(_real_speed_lbl)

	# 1. Center Command Zone LCD status/gear box (sits inside the baked black digital readout box below the center gauge)
	_cz_status_lbl = Label3D.new()
	_cz_status_lbl.name = "CommandZone_StatusReadout"
	_cz_status_lbl.position = Vector3(0.069, -0.051, 0.0008)
	_cz_status_lbl.text = "PARK"
	_cz_status_lbl.font_size = 28
	_cz_status_lbl.pixel_size = 0.00020
	_cz_status_lbl.outline_size = 0
	_cz_status_lbl.modulate = Color(1.0, 0.42, 0.24)
	_cz_status_lbl.double_sided = false
	_cz_status_lbl.layers = LAYER_CAB_1P
	_cz_status_lbl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	anchor.add_child(_cz_status_lbl)

	# 2. Compact 500-gallon water tank numeric readout under the 5-bar Command Zone tank gauge
	_cz_tank_lbl = Label3D.new()
	_cz_tank_lbl.name = "CommandZone_WaterTankReadout"
	_cz_tank_lbl.position = Vector3(0.002, -0.0625, 0.0008)
	_cz_tank_lbl.text = "500G"
	_cz_tank_lbl.font_size = 24
	_cz_tank_lbl.pixel_size = 0.00018
	_cz_tank_lbl.outline_size = 0
	_cz_tank_lbl.modulate = Color(0.28, 0.88, 1.0)
	_cz_tank_lbl.double_sided = false
	_cz_tank_lbl.layers = LAYER_CAB_1P
	_cz_tank_lbl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	anchor.add_child(_cz_tank_lbl)

	# 3. Single 13-instance MultiMesh for ALL Command Zone LCD live LEDs (tank bar + 4 warning tiles + rig plan-view strips)
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	var qm := QuadMesh.new()
	qm.size = Vector2.ONE
	qm.material = mat
	_cz_indicators_mm = MultiMesh.new()
	_cz_indicators_mm.transform_format = MultiMesh.TRANSFORM_3D
	_cz_indicators_mm.use_colors = true
	_cz_indicators_mm.mesh = qm
	_cz_indicators_mm.instance_count = 13
	_cz_ind_colors.resize(13)
	for i in range(13):
		_cz_ind_colors[i] = Color(-1.0, -1.0, -1.0, -1.0)

	# Instances 0..4: 5-segment Water Tank Level Bar (bottom = 20% red .. top = 100% cyan/green)
	for i in range(5):
		var xf := Transform3D(Basis.from_scale(Vector3(0.032, 0.0052, 1.0)), Vector3(0.002, -0.055 + float(i) * 0.0074, 0.0006))
		_cz_indicators_mm.set_instance_transform(i, xf)
	# Instances 5..8: Bottom Command Zone Annunciator Tiles (5=DOOR AJAR, 6=RACK DOWN, 7=PUMP ENG, 8=PARK/LO-AIR)
	var tile_xs: Array[float] = [-0.002, 0.044, 0.090, 0.136]
	for j in range(4):
		var xf := Transform3D(Basis.from_scale(Vector3(0.034, 0.0068, 1.0)), Vector3(tile_xs[j], -0.071, 0.0006))
		_cz_indicators_mm.set_instance_transform(5 + j, xf)
	# Instances 9..12: Rig Plan-View Diagram Overlays (9=Driver L1-L3, 10=Officer R1-R3, 11=Rear Bay, 12=Officer Ladder Rack)
	_cz_indicators_mm.set_instance_transform(9,  Transform3D(Basis.from_scale(Vector3(0.0044, 0.044, 1.0)), Vector3(0.123, -0.018, 0.0007)))
	_cz_indicators_mm.set_instance_transform(10, Transform3D(Basis.from_scale(Vector3(0.0044, 0.044, 1.0)), Vector3(0.161, -0.018, 0.0007)))
	_cz_indicators_mm.set_instance_transform(11, Transform3D(Basis.from_scale(Vector3(0.030, 0.0044, 1.0)), Vector3(0.142, -0.043, 0.0007)))
	_cz_indicators_mm.set_instance_transform(12, Transform3D(Basis.from_scale(Vector3(0.0040, 0.050, 1.0)), Vector3(0.167, -0.016, 0.0007)))

	var mmi := MultiMeshInstance3D.new()
	mmi.name = "CommandZone_LiveIndicators"
	mmi.multimesh = _cz_indicators_mm
	mmi.layers = LAYER_CAB_1P
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	anchor.add_child(mmi)


func _set_cz_ind(idx: int, col: Color) -> void:
	if _cz_indicators_mm == null or idx < 0 or idx >= _cz_ind_colors.size():
		return
	if _cz_ind_colors[idx].is_equal_approx(col):
		return
	_cz_ind_colors[idx] = col
	_cz_indicators_mm.set_instance_color(idx, col)


func _update_command_zone_lcd(phase_a: bool, phase_fast: bool) -> void:
	if _cz_indicators_mm == null and _cz_status_lbl == null:
		return
	var bay_mask := _get_open_bay_mask()
	var door_ajar := bay_mask != 0
	var rack_state := _get_ladder_rack_state()
	var pump_on := engine9.pump_engaged
	var park_on := engine9.parking_brake
	var low_air := is_low_air_warning()

	# 1. 5-Segment Water Tank Bar (instances 0..4) + numeric gallon readout
	var tank_frac := clampf(_disp_water_gal / 500.0, 0.0, 1.0)
	var low_tank_blink := _disp_water_gal > 0.5 and _disp_water_gal < 90.0
	var dim := Color(0.06, 0.09, 0.14, 1.0)
	for i in range(5):
		var lit := tank_frac >= float(i) * 0.20 + 0.02
		var col := dim
		if lit:
			if i == 0:
				col = Color(1.0, 0.16, 0.08, 1.0) if (not low_tank_blink or phase_a) else dim
			elif i == 1:
				col = Color(1.0, 0.68, 0.08, 1.0)
			else:
				col = Color(0.14, 0.86, 1.0, 1.0)
		_set_cz_ind(i, col)

	if _cz_tank_lbl != null:
		var gal_i := roundi(_disp_water_gal)
		if gal_i != _cz_tank_shown:
			_cz_tank_shown = gal_i
			_cz_tank_lbl.text = "%dG" % gal_i
			_cz_tank_lbl.modulate = Color(1.0, 0.24, 0.16) if gal_i < 90 else (Color(1.0, 0.78, 0.18) if gal_i < 200 else Color(0.28, 0.88, 1.0))

	# 2. Four Command Zone Status Annunciator Tiles (5=AJAR, 6=RACK, 7=PUMP, 8=PARK/AIR)
	var off_tile := Color(0.08, 0.11, 0.16, 1.0)
	_set_cz_ind(5, (Color(1.0, 0.12, 0.08, 1.0) if phase_a else Color(0.28, 0.04, 0.03, 1.0)) if door_ajar else off_tile)
	if rack_state == 2:
		_set_cz_ind(6, Color(1.0, 0.22, 0.04, 1.0) if phase_fast else Color(1.0, 0.72, 0.06, 1.0))
	elif rack_state == 1:
		_set_cz_ind(6, Color(1.0, 0.68, 0.06, 1.0) if phase_a else Color(0.45, 0.28, 0.03, 1.0))
	else:
		_set_cz_ind(6, off_tile)
	if pump_on:
		_set_cz_ind(7, Color(0.10, 0.98, 0.42, 1.0) if park_on else (Color(1.0, 0.68, 0.08, 1.0) if phase_a else off_tile))
	else:
		_set_cz_ind(7, off_tile)
	if low_air:
		_set_cz_ind(8, Color(1.0, 0.08, 0.05, 1.0) if phase_fast else Color(0.30, 0.03, 0.02, 1.0))
	elif park_on:
		_set_cz_ind(8, Color(0.95, 0.16, 0.10, 1.0))
	else:
		_set_cz_ind(8, off_tile)

	# 3. Rig Plan-View Diagram Overlays (9=Driver L1-L3, 10=Officer R1-R3, 11=Rear Bay, 12=Officer Ladder Rack)
	var plan_off := Color(0.12, 0.18, 0.30, 1.0)
	var ajar_col := Color(1.0, 0.10, 0.08, 1.0) if phase_a else Color(0.40, 0.05, 0.04, 1.0)
	_set_cz_ind(9,  ajar_col if (bay_mask & 0b0000111) != 0 else plan_off)
	_set_cz_ind(10, ajar_col if (bay_mask & 0b0111000) != 0 else plan_off)
	_set_cz_ind(11, ajar_col if (bay_mask & 0b1000000) != 0 else plan_off)
	if rack_state == 2:
		_set_cz_ind(12, Color(1.0, 0.18, 0.04, 1.0) if phase_fast else Color(1.0, 0.72, 0.06, 1.0))
	elif rack_state == 1:
		_set_cz_ind(12, Color(1.0, 0.66, 0.06, 1.0))
	else:
		_set_cz_ind(12, plan_off)

	# 4. Priority Digital Readout in Center Command Zone Box (dirty-checked — zero string allocs on steady frames!)
	if _cz_status_lbl != null:
		var txt := get_allison_gear_label()
		var col_key := 0
		if low_air:
			txt = "LO AIR!"
			col_key = 1
		elif rack_state == 2:
			txt = "RACK DN!"
			col_key = 2
		elif door_ajar:
			txt = "AJAR!"
			col_key = 1
		elif rack_state == 1:
			txt = "RACK DN"
			col_key = 2
		elif pump_on:
			txt = "PUMP OK" if park_on else "PMP SHFT"
			col_key = 3 if park_on else 2
		elif park_on:
			txt = "PARK"
			col_key = 4
		if txt != _cz_status_shown:
			_cz_status_shown = txt
			_cz_status_lbl.text = txt
		if col_key != _cz_status_col_key:
			_cz_status_col_key = col_key
			match col_key:
				1: _cz_status_lbl.modulate = Color(1.0, 0.18, 0.12)
				2: _cz_status_lbl.modulate = Color(1.0, 0.74, 0.10)
				3: _cz_status_lbl.modulate = Color(0.16, 0.98, 0.48)
				4: _cz_status_lbl.modulate = Color(1.0, 0.44, 0.24)
				_: _cz_status_lbl.modulate = Color(0.88, 0.96, 1.0)


func _bind_real_convex_mirrors() -> void:
	## The lower convex glass shows the near ground from the same render the flat glass above it already gets.
	## Phones have no mirror viewports: there the glass stays plain polished metal.
	var mirrors: Node3D = _real["Mirrors_WestCoast"]
	for pair: Array in [["Mirror_Convex_L", engine9.left_mirror_vp], ["Mirror_Convex_R", engine9.right_mirror_vp]]:
		var glass := mirrors.find_child(pair[0], true, false) as MeshInstance3D
		var vp := pair[1] as SubViewport
		if glass == null or vp == null:
			continue
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.albedo_texture = vp.get_texture()
		mat.albedo_color = Color(0.90, 0.93, 0.95)
		mat.texture_repeat = false
		mat.uv1_scale = Vector3(-1.0, 0.44, 1.0)
		mat.uv1_offset = Vector3(1.0, 0.54, 0.0)
		glass.material_override = mat


func _pose_real_needles(delta: float) -> void:
	# The real WATER dial is coolant temperature; 500-gal tank level drives Command Zone LCD, TANK telltale, MDC & pump panel
	var target_f := REAL_COOLANT_F
	if engine9.cab_overheat_alarm:
		target_f = 256.0
	elif engine9.crash_damage >= 35.0:     # radiator gone
		target_f = 244.0
	elif engine9.pump_engaged:
		target_f = 198.0
	_disp_coolant_f = lerpf(_disp_coolant_f, target_f, clampf(delta * 0.12, 0.0, 1.0))
	_pose_needle(_needle_speed, _disp_mph / 85.0, 130.0)
	_pose_needle(_needle_tach, _disp_rpm / 2500.0, 130.0)
	_pose_needle(_needle_air, _disp_air_psi / 150.0, 125.0)
	_pose_needle(_needle_rear_air, _disp_rear_air_psi / 150.0, 125.0)
	_pose_needle(_needle_water, (_disp_coolant_f - 140.0) / 120.0, 115.0)


func _pose_needle(needle: Node3D, frac: float, half_deg: float) -> void:
	if needle != null:
		needle.rotation.z = deg_to_rad(lerpf(half_deg, -half_deg, clampf(frac, 0.0, 1.0)))


func _update_real_cab() -> void:
	if _real_wheel != null:
		_real_wheel.rotation.z = engine9.steer_angle * REAL_STEER_RATIO
	if _real_speed_lbl != null:
		var mph := roundi(engine9.get_speed_mph())
		if mph != _real_speed_shown:
			_real_speed_shown = mph
			_real_speed_lbl.text = "%d MPH" % mph


func _mount_real_pump_panel() -> void:
	var panel: Node3D = _real["PumpPanel_A171_Real"]
	panel.position = Vector3.ZERO          # the GLB stands it at PUMP_PANEL_ORIGIN, which is where _pump_root is
	_pump_root.add_child(panel)
	_pump_mesh_inst = panel
	_configure_layers(panel, LAYER_EXTERIOR, false)
	_pump_needle_in = panel.find_child("Needle_PumpIntake", true, false) as Node3D
	_pump_needle_out = panel.find_child("Needle_PumpDischarge", true, false) as Node3D
	_pump_wye = panel.find_child("Waterous_Gated_Wye", true, false) as Node3D
	_pump_barrel = panel.find_child("Steamer_Barrel", true, false) as Node3D
	if _pump_barrel == null:
		_pump_wye = null                   # nothing to swap it for
	else:
		_pump_barrel.visible = false
	var parts := panel.find_children("*", "GeometryInstance3D", true, false)
	parts.append(panel)
	for n in parts:
		var gi := n as GeometryInstance3D
		if gi == null:
			continue
		var small := gi == _pump_needle_in or gi == _pump_needle_out
		_limit_range(gi, PUMP_LED_VIS_END if small else PUMP_PANEL_VIS_END)
		if gi == panel or gi == _pump_wye or gi == _pump_barrel:
			gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
			_pump_casters.append(gi)
	_bind_pump_dynamic_materials(panel)
	_pose_pump_master(_pump_needle_in, 0.0)
	_pose_pump_master(_pump_needle_out, 0.0)


func _update_pump_master_needles(delta: float) -> void:
	## PUMP INTAKE and PUMP DISCHARGE, on the printed 0-600 PSI scale.
	if _pump_needle_in == null or _pump_needle_out == null or _cam_dist > PUMP_LED_VIS_END:
		return
	var goal_in := _pump_intake_psi if _pump_panel_telemetry_active else 0.0
	var goal_out := _pump_discharge_psi if _pump_panel_telemetry_active else 0.0
	if absf(goal_in - _disp_intake_psi) < 0.05 and absf(goal_out - _disp_discharge_psi) < 0.05:
		return
	var k := clampf(delta * 7.0, 0.0, 1.0)
	_disp_intake_psi = lerpf(_disp_intake_psi, goal_in, k)
	_disp_discharge_psi = lerpf(_disp_discharge_psi, goal_out, k)
	_pose_pump_master(_pump_needle_in, _disp_intake_psi)
	_pose_pump_master(_pump_needle_out, _disp_discharge_psi)


func _pose_pump_master(needle: Node3D, psi: float) -> void:
	# The dial faces -X, so a positive turn about X carries the pointer to the operator's right
	if needle != null:
		needle.rotation.x = deg_to_rad(lerpf(-REAL_MASTER_SWEEP_DEG, REAL_MASTER_SWEEP_DEG, clampf(psi / REAL_MASTER_FULL_PSI, 0.0, 1.0)))


func _hide_live_master_needles() -> void:
	## PumpPanelController hangs its own pair where the older panel had its master gauges. It may rebuild its hardware.
	if _pump_needle_in == null or _pump_needle_out == null or is_instance_valid(_pump_live_hw):
		return
	_pump_live_hw = _pump_root.get_node_or_null("PumpPanel_LiveHardware")
	if _pump_live_hw == null:
		return
	for n: String in ["Needle_MasterIntake", "Needle_MasterDischarge"]:
		var needle := _pump_live_hw.get_node_or_null(n) as Node3D
		if needle != null:
			needle.visible = false


func _recut_mesh(mi: MeshInstance3D, rule: Callable) -> void:
	## Swaps `mi`'s mesh for a runtime copy in which `rule(material name, triangle centre)` has dropped or moved triangles.
	## Nothing on disk changes. Run it before surface overrides are set: emptied surfaces shift the indices after them.
	if mi == null or not (mi.mesh is ArrayMesh):
		return
	var src := mi.mesh as ArrayMesh
	var out := ArrayMesh.new()
	for s in range(src.get_surface_count()):
		var mat := src.surface_get_material(s)
		var mat_name := mat.resource_name if mat != null else ""
		var arrays := src.surface_get_arrays(s)
		if arrays.is_empty():
			continue
		if arrays[Mesh.ARRAY_INDEX] is PackedInt32Array:
			var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var indices: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
			var kept := PackedInt32Array()
			var moved: Dictionary = {}
			for i in range(0, indices.size() - 2, 3):
				var a := indices[i]
				var b := indices[i + 1]
				var c := indices[i + 2]
				var what: int = rule.call(mat_name, (verts[a] + verts[b] + verts[c]) / 3.0)
				if what == Cut.DROP:
					continue
				kept.append(a)
				kept.append(b)
				kept.append(c)
				if what == Cut.MOVE:
					moved[a] = true
					moved[b] = true
					moved[c] = true
			if kept.is_empty():
				continue
			if not moved.is_empty():
				for v: int in moved:
					var p := verts[v]
					# The Toughbook also rises clear of the dash top. The radio below it only slides over
					verts[v] = p + (REAL_MDC_SHIFT if p.y > 1.54 else Vector3(REAL_MDC_SHIFT.x, 0.0, 0.0))
				arrays[Mesh.ARRAY_VERTEX] = verts
			arrays[Mesh.ARRAY_INDEX] = kept
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		out.surface_set_material(out.get_surface_count() - 1, mat)
	if out.get_surface_count() > 0:
		mi.mesh = out


func _cut_console(mat_name: String, c: Vector3) -> int:
	if mat_name == "Cab_Gauge_Dials" or mat_name == "Cab_MapLight_Lens":
		return Cut.DROP
	if absf(c.x) > 1.0 and c.y > 1.5 and c.z < -4.15:                                          # red A-pillar handles
		return Cut.DROP
	if c.y > 2.50 and c.z > -3.85 and c.z < -3.60 and ((c.x > -0.82 and c.x < -0.62) or (c.x > 0.26 and c.x < 0.46)):
		return Cut.DROP                                                                        # map-light pods
	if c.x < -0.30 and c.y < 1.80 and c.z < -3.80:                                             # four-gauge housing
		var g := _gauge_frame().affine_inverse() * c
		if absf(g.x) < 0.31 and absf(g.y) < 0.13 and absf(g.z) < 0.05:
			return Cut.DROP
	if c.x > -0.30 and c.x < 0.15 and c.y > 1.30 and c.y < 1.88 and c.z > -4.05 and c.z < -3.525:
		return Cut.MOVE                                                                        # Toughbook, radio, mic
	return Cut.KEEP


func _cut_cockpit(mat_name: String, c: Vector3) -> int:
	match mat_name:
		"Cab_Pierce_Gauges", "Cab_AirBrakeYellow":
			return Cut.DROP
		"Cab_Leather_Dash":                # the dash slab and its gauge box: the real dash body takes their place
			if absf(c.x) < 1.15 and c.y > 1.35 and c.y < 1.61 and c.z > -4.34 and c.z < -3.82:
				return Cut.DROP
			if c.x > -0.95 and c.x < -0.29 and c.y > 1.57 and c.y < 1.75 and c.z > -4.19 and c.z < -3.93:
				return Cut.DROP
		"Cab_Brushed_Steel":               # slab mirror heads and their brackets
			if absf(c.x) > 1.15 and c.y > 1.70 and c.z < -3.85:
				return Cut.DROP
	return Cut.KEEP


# =============================================================================
# REAL-TIME UPDATE LOOP (NEEDLES, NIGHT BACKLIGHTS, WHELEN LEDS & 4 Hz MDC)
# =============================================================================

func _process(delta: float) -> void:
	if not _is_setup or engine9 == null:
		return
	_anim_t += delta
	_update_view_detail()

	# Lazily resolve Engine9_Compartments & Engine9_RealEquipment once (max 1 Hz retry only while missing)
	if not is_instance_valid(_compartments_ref) or not is_instance_valid(_real_equip_ref):
		_sibling_retry_t += delta
		if _sibling_retry_t >= 1.0:
			_sibling_retry_t = 0.0
			_refresh_sibling_refs()

	var in_cab := engine9.is_driven and engine9.is_first_person
	var cab_vis := in_cab and (_cab_root == null or _cab_root.visible)
	# Keep zero-alloc air-brake pressure physics running whenever driven or recharging so 3P->1P view switches read true PSI
	if engine9.is_driven or _air_governor_charging:
		_step_air_brake_system(delta)
	if cab_vis:
		_update_gauge_needles(delta)
		_update_real_cab()
	_update_pump_master_needles(delta)
	_parked_t += delta
	var parked_far := _cam_dist > PARKED_THROTTLE_M and absf(engine9.speed_mps) < 0.2 and not cab_vis
	if not parked_far or _parked_t >= PARKED_UPDATE_INTERVAL:
		_parked_t = 0.0
		_update_night_and_strobe_lighting(delta)

	# Redraw live Toughbook MDC ONLY when seated inside 1P Cab & console is visible (0.00 ms CPU cost on foot!)
	_mdc_timer += delta
	if cab_vis and not _mdc_was_in_cab:        # Taking the seat: never show what was on the screen when we last left it
		_mdc_timer = MDC_UPDATE_INTERVAL
		_mdc_dirty = true
	_mdc_was_in_cab = cab_vis
	if _mdc_timer >= MDC_UPDATE_INTERVAL:
		_mdc_timer = 0.0
		if cab_vis:
			if not _telemetry_supplied and engine9.world_data != null:
				var hyd := engine9.world_data.find_nearest_hydrant(engine9.global_position.x, engine9.global_position.z)
				_hydrant_dist_m = float(hyd.get("dist_m", 0.0))
				_opticom_str = "OPTICOM ACTIVE" if (engine9.strobes_on and absf(engine9.speed_mps) > 1.0) else ("OPTICOM ARMED" if engine9.strobes_on else "STANDBY")
				_mdc_dirty = true
			if _mdc_dirty or engine9.strobes_on or _mdc_state_changed():
				_redraw_mdc_texture()


func _mdc_state_changed() -> bool:
	## Zero-allocation primitive dirty check replacing per-tick Array allocation.
	if engine9 == null:
		return false
	var clk := _mdc_clock()
	var mph := roundi(engine9.get_speed_mph())
	var siren := engine9.siren_audio.get_siren_label() if engine9.siren_audio != null else "OFF"
	var wmask := _get_cab_warn_mask()
	var air_i := roundi(_air_primary_psi)
	return (
		clk != _mdc_last_clock
		or mph != _mdc_last_mph
		or _allison_gear != _mdc_last_gear
		or siren != _mdc_last_siren
		or engine9.strobes_on != _mdc_last_strobes
		or wmask != _mdc_last_warn_mask
		or abs(air_i - _mdc_last_air_psi) >= 2
	)


func _update_view_detail() -> void:
	## The console lives on the cab layer, which on-foot, chase and photo cameras do not render. Taking it out of the scene
	## for them spares the culling pass its 43 to 47 surfaces and the dash light.
	var cam := get_viewport().get_camera_3d()
	_cam_dist = cam.global_position.distance_to(engine9.global_position) if cam != null else 0.0
	if _cab_root != null:
		_cab_root.visible = cam == null or ((cam.cull_mask & LAYER_CAB_1P) != 0 and _cam_dist < CAB_DETAIL_END_M)
	var casting := _cam_dist < PUMP_SHADOW_END_M
	if casting != _pump_casting:
		_pump_casting = casting
		for gi in _pump_casters:
			gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if casting else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _step_air_brake_system(delta: float) -> void:
	## Authentic Pierce Enforcer dual-circuit air-brake reservoir simulation:
	##   - Hard service brake application drops Primary & Secondary PSI by -4 to -9 PSI
	##   - Parking brake set/release draws -3.5 PSI; Grover air horn draws -8.5 PSI/s
	##   - Below 112 PSI Bendix D-2 governor engages compressor and recharges smoothly to 125 PSI cut-out
	##   - Below 65 PSI triggers Low-Air warning lamp & Command Zone LCD alert
	var dt := clampf(delta, 0.0, 0.05)
	if _air_brake_cd > 0.0:
		_air_brake_cd = maxf(0.0, _air_brake_cd - dt)

	var pedal := clampf(float(engine9._brake_pressure), 0.0, 1.0)
	var braking_now := engine9.is_braking or pedal > 0.15 or (engine9.is_driven and absf(engine9.speed_mps) > 0.5 and Input.is_key_pressed(KEY_SPACE))
	var horn_on := engine9.siren_audio != null and engine9.siren_audio.air_horn_active

	# 1. Edge-triggered service brake chamber fill drop (-4 to -9 PSI)
	if braking_now and not _air_was_braking and _air_brake_cd <= 0.0:
		var intensity := clampf(maxf(pedal, absf(engine9.speed_mps) / 14.0), 0.0, 1.0)
		var drop := lerpf(4.0, 9.0, intensity)
		_air_primary_psi = maxf(AIR_MIN_PSI, _air_primary_psi - drop)
		_air_secondary_psi = maxf(AIR_MIN_PSI, _air_secondary_psi - drop * 0.88)
		_air_brake_cd = 0.35
	elif braking_now and absf(engine9.speed_mps) > 0.3:
		# Sustained heavy braking bleeds minor modulating air
		_air_primary_psi = maxf(AIR_MIN_PSI, _air_primary_psi - 1.2 * dt)
		_air_secondary_psi = maxf(AIR_MIN_PSI, _air_secondary_psi - 1.0 * dt)
	_air_was_braking = braking_now

	# 2. Spring-brake parking valve charge/exhaust puff
	if engine9.parking_brake != _air_was_parked:
		_air_was_parked = engine9.parking_brake
		_air_primary_psi = maxf(AIR_MIN_PSI, _air_primary_psi - 3.5)
		_air_secondary_psi = maxf(AIR_MIN_PSI, _air_secondary_psi - 3.0)

	# 3. Grover Stuttertone air horn consumption
	if horn_on:
		_air_primary_psi = maxf(AIR_MIN_PSI, _air_primary_psi - 8.5 * dt)
		_air_secondary_psi = maxf(AIR_MIN_PSI, _air_secondary_psi - 4.0 * dt)

	# 4. Bendix D-2 Air Compressor Governor Cut-In (112 PSI) -> Recharge -> Cut-Out (125 PSI)
	if minf(_air_primary_psi, _air_secondary_psi) <= AIR_GOV_CUTIN_PSI:
		_air_governor_charging = true
	if _air_governor_charging and not engine9.drivetrain_disabled:
		var rpm_f := clampf((_disp_rpm - CUMMINS_IDLE_RPM) / (CUMMINS_REDLINE_RPM - CUMMINS_IDLE_RPM), 0.0, 1.0)
		var fill_rate := lerpf(5.2, 13.5, rpm_f)
		_air_primary_psi = minf(AIR_GOV_CUTOUT_PSI, _air_primary_psi + fill_rate * dt)
		_air_secondary_psi = minf(AIR_GOV_CUTOUT_PSI, _air_secondary_psi + fill_rate * 0.96 * dt)
		if _air_primary_psi >= AIR_GOV_CUTOUT_PSI - 0.05 and _air_secondary_psi >= AIR_GOV_CUTOUT_PSI - 0.05:
			_air_primary_psi = AIR_GOV_CUTOUT_PSI
			_air_secondary_psi = AIR_GOV_CUTOUT_PSI
			_air_governor_charging = false


func _update_allison_gear(spd: float, thr: float) -> void:
	## Authentic Allison 3000 EVS 6-speed automatic shift logic with downshift hysteresis & 4th-gear pump lockup.
	var prev := _allison_gear
	if engine9.drivetrain_disabled:
		_allison_gear = 0
		return
	if engine9.pump_engaged:
		_allison_gear = 4                  # Direct-drive 4th gear lockup for Waterous 1500 GPM pump
		return
	if engine9.is_reversing or engine9.speed_mps < -0.15:
		_allison_gear = -1
		return
	if engine9.parking_brake or (spd < 0.15 and thr < 0.05):
		_allison_gear = 0
		return
	var g := clampi(_allison_gear, 1, 6)
	# Upshift check (higher throttle holds gears slightly longer for crisp response acceleration)
	var thr_shift_boost := thr * 1.1
	while g < 6 and spd >= ALLISON_UP_MPS[g - 1] + thr_shift_boost:
		g += 1
	# Downshift check with hysteresis so gears never hunt
	while g > 1 and spd < ALLISON_UP_MPS[g - 2] - ALLISON_DOWN_HYST_MPS:
		g -= 1
	_allison_gear = g
	if g > prev and prev >= 1:
		_shift_dip_t = 0.24                # Crisp Allison upshift RPM drop


func _update_gauge_needles(delta: float) -> void:
	# 1. Speedometer (0 - 70 MPH legacy, 0 - 85 MPH real Pierce Enforcer)
	var target_mph := clampf(engine9.get_speed_mph(), 0.0, 70.0 if _real.is_empty() else 85.0)
	_disp_mph = lerpf(_disp_mph, target_mph, clampf(delta * 10.5, 0.0, 1.0))

	# 2. Cummins L9 Tachometer (650 RPM idle -> 2,200 RPM redline, Allison 6-speed shifts + pump gear)
	var spd := absf(engine9.speed_mps)
	var thr := clampf(absf(engine9.last_throttle), 0.0, 1.0)
	_update_allison_gear(spd, thr)
	if _shift_dip_t > 0.0:
		_shift_dip_t = maxf(0.0, _shift_dip_t - delta)

	var target_rpm := 0.0
	if not engine9.drivetrain_disabled:
		var idle_tremor := sin(_anim_t * 28.0) * 11.0
		if engine9.pump_engaged:
			# Matches real Engine 9 A171 Waterous pump rating plate (150 PSI ~ 1262 RPM, 250 PSI ~ 1440-1880 RPM)
			var p_psi := _pump_discharge_psi if _pump_panel_telemetry_active else 125.0
			var flow_load := 180.0 * float(mini(_pump_active_discharges, 3)) if _pump_panel_telemetry_active else 0.0
			target_rpm = clampf(850.0 + (p_psi / 250.0) * 760.0 + flow_load + idle_tremor, CUMMINS_IDLE_RPM, CUMMINS_REDLINE_RPM)
		elif _allison_gear == 0:
			target_rpm = CUMMINS_IDLE_RPM + thr * 380.0 + idle_tremor
		elif _allison_gear < 0:
			var rev_f := clampf(spd / maxf(engine9.max_rev_mps, 1.0), 0.0, 1.0)
			target_rpm = clampf(CUMMINS_IDLE_RPM + rev_f * 1150.0 + thr * 240.0 + idle_tremor, CUMMINS_IDLE_RPM, 2050.0)
		else:
			var span: Vector2 = ALLISON_GEAR_SPAN[_allison_gear - 1]
			var g_frac := clampf((spd - span.x) / maxf(span.y - span.x, 0.5), 0.0, 1.0)
			var base_lo := CUMMINS_IDLE_RPM if _allison_gear == 1 else 1080.0
			var converter_slip := thr * (310.0 if _allison_gear <= 2 else 160.0)
			var shift_dip := -260.0 * (_shift_dip_t / 0.24)
			target_rpm = clampf(lerpf(base_lo, 2060.0, g_frac) + converter_slip + shift_dip + idle_tremor, CUMMINS_IDLE_RPM, CUMMINS_REDLINE_RPM)
	_disp_rpm = lerpf(_disp_rpm, target_rpm, clampf(delta * 8.5, 0.0, 1.0))

	# 3. Dual Air-Brake Needles (Primary / Secondary PSI smoothed from live reservoir model)
	var air_k := clampf(delta * 7.5, 0.0, 1.0)
	_disp_air_psi = lerpf(_disp_air_psi, _air_primary_psi, air_k)
	_disp_rear_air_psi = lerpf(_disp_rear_air_psi, _air_secondary_psi, air_k)

	# 4. Water Tank (0 - 500 GAL)
	_disp_water_gal = lerpf(_disp_water_gal, _tank_gal, clampf(delta * 5.0, 0.0, 1.0))

	if not _real.is_empty():
		_pose_real_needles(delta)
		return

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
	var phase_fast := fmod(_anim_t * 10.0, 1.0) < 0.50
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

	# 3. Gauge Panel Telltale LEDs & Command Zone LCD Live Indicators (culled when outside 1P cab!)
	var low_air := is_low_air_warning()
	var air_ok := minf(_air_primary_psi, _air_secondary_psi) >= 90.0
	var ajar := is_compartment_ajar()
	var rack_st := _get_ladder_rack_state()

	if _telltale_led_mats.size() == 6 and (_cab_root == null or _cab_root.visible):
		_set_led_energy(_telltale_led_mats[0], 3.2 if (strobes and phase_a) else 0.10)
		_set_led_energy(_telltale_led_mats[1], 3.0 if (opt_active or (strobes and absf(engine9.speed_mps) > 1.0)) else 0.12)
		_set_led_energy(_telltale_led_mats[2], 3.2 if siren_active else 0.08)
		_set_led_energy(_telltale_led_mats[3], 2.6 if engine9.parking_brake else (3.4 if (ajar or rack_st > 0) and phase_a else 0.08))
		if low_air:
			_telltale_led_mats[4].emission = Color(1.0, 0.10, 0.06)
			_set_led_energy(_telltale_led_mats[4], 4.2 if phase_fast else 0.18)
		else:
			_telltale_led_mats[4].emission = Color(0.18, 0.92, 0.45) if air_ok else Color(1.0, 0.68, 0.06)
			_set_led_energy(_telltale_led_mats[4], 2.2 if air_ok else 2.8)
		_set_led_energy(_telltale_led_mats[5], 2.6 if _tank_gal >= 100.0 else (3.6 if phase_a else 0.15))

	if _cab_root != null and _cab_root.visible:
		if _lamps != null:
			_set_lamp("LED_TT_Code3", 3.2 if (strobes and phase_a) else 0.10)
			_set_lamp("LED_TT_Opticom", 3.0 if (opt_active or (strobes and absf(engine9.speed_mps) > 1.0)) else 0.12)
			_set_lamp("LED_TT_Siren", 3.2 if siren_active else (2.8 if rack_st > 0 and phase_a else 0.08))
			# Park / Interlock telltale: red when parked; flashes bright red when Compartment-Ajar or Rack-Down interlock fires!
			if ajar and phase_a:
				_set_lamp_tinted("LED_TT_Park", 4.0, Color(1.0, 0.06, 0.04))
			elif engine9.pump_engaged and engine9.parking_brake:
				_set_lamp_tinted("LED_TT_Park", 3.0, Color(0.10, 0.98, 0.42))
			elif engine9.parking_brake:
				_set_lamp_tinted("LED_TT_Park", 2.6, Color(1.0, 0.12, 0.06))
			else:
				_set_lamp_tinted("LED_TT_Park", 0.08, Color(1.0, 0.12, 0.06))
			# Air Pressure telltale: green >=90, amber 65..90, rapid bright RED flash <65 PSI!
			if low_air:
				_set_lamp_tinted("LED_TT_Air", 4.4 if phase_fast else 0.15, Color(1.0, 0.08, 0.05))
			elif not air_ok:
				_set_lamp_tinted("LED_TT_Air", 2.8, Color(1.0, 0.68, 0.06))
			else:
				_set_lamp_tinted("LED_TT_Air", 2.2, Color(0.18, 0.92, 0.45))
			# Water Tank telltale: cyan >=150 gal, amber 60..150 gal, red flash <60 gal
			if _tank_gal < 60.0:
				_set_lamp_tinted("LED_TT_Water", 4.0 if phase_a else 0.15, Color(1.0, 0.10, 0.06))
			elif _tank_gal < 150.0:
				_set_lamp_tinted("LED_TT_Water", 2.8, Color(1.0, 0.68, 0.06))
			else:
				_set_lamp_tinted("LED_TT_Water", 2.6, Color(0.18, 0.76, 1.00))
			_update_switch_bank_lamps(nf, strobes, siren_active, phase_a)
		_update_command_zone_lcd(phase_a, phase_fast)

	for m in _real_glow_mats:
		m.emission_energy_multiplier = lerpf(0.75, 1.70, nf)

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

	if _pump_wye != null:                  # a supply line takes the gated wye's place on the steamer
		var supplied := _supply_line_on or _pump_hydrant_flowing
		_pump_wye.visible = not supplied
		_pump_barrel.visible = supplied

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
	var clk_now := _mdc_clock()
	var mph_now := roundi(engine9.get_speed_mph()) if engine9 != null else 0
	var siren_now := engine9.siren_audio.get_siren_label() if (engine9 != null and engine9.siren_audio != null) else "OFF"
	var wmask := _get_cab_warn_mask()
	_mdc_last_clock = clk_now
	_mdc_last_mph = mph_now
	_mdc_last_gear = _allison_gear
	_mdc_last_siren = siren_now
	_mdc_last_strobes = engine9 != null and engine9.strobes_on
	_mdc_last_warn_mask = wmask
	_mdc_last_air_psi = roundi(_air_primary_psi)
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

	_draw_text(clk_now, 456, 16, 2, 245, 232, 172)

	# 2. Incident / Callout Address Banner (left main column x: 10..356, y: 54..116)
	_fill_rect(10, 54, 346, 64, 17, 27, 44)
	var has_call := not _callout_name.to_upper().begins_with("STANDBY")
	if (wmask & 32) != 0:
		_stroke_rect(10, 54, 346, 64, 248, 42, 34, 2)
		_draw_text("LOW AIR PRESSURE <65 PSI!", 20, 62, 1, 255, 88, 72)
	elif (wmask & 4) != 0:
		_stroke_rect(10, 54, 346, 64, 248, 152, 24, 2)
		_draw_text("INTERLOCK: LADDER RACK DOWN!", 20, 62, 1, 255, 192, 48)
	elif (wmask & 1) != 0:
		_stroke_rect(10, 54, 346, 64, 242, 48, 42, 2)
		_draw_text("WARNING: COMPARTMENT DOOR AJAR", 20, 62, 1, 255, 102, 86)
	elif has_call:
		_stroke_rect(10, 54, 346, 64, 245, 128, 32, 2)
		_draw_text("ACTIVE BOEC DISPATCH CALLOUT", 20, 62, 1, 255, 172, 58)
	else:
		_stroke_rect(10, 54, 346, 64, 48, 126, 176, 2)
		_draw_text("BOEC CAD STATUS / ASSIGNMENT", 20, 62, 1, 102, 206, 248)

	var call_up := _callout_name.to_upper()
	var line1 := call_up.substr(0, 26)
	var line2 := call_up.substr(26, 26).strip_edges() if call_up.length() > 26 else "AIR %3d/%3d PSI | FMA 09" % [roundi(_air_primary_psi), roundi(_air_secondary_psi)]
	_draw_text(line1, 20, 77, 2, 246, 250, 255)
	_draw_text(line2, 20, 99, 1, 172, 214, 238)

	# 3. Four Live Telemetry Cards (2x2 Grid, x: 10..356, y: 126..288)
	# Card A: SPEED & TRANSMISSION (x: 10..178, y: 126..202)
	_fill_rect(10, 126, 168, 76, 16, 24, 38)
	_stroke_rect(10, 126, 168, 76, 44, 78, 112, 1)
	_draw_text("APPARATUS SPEED", 18, 134, 1, 132, 176, 212)
	var gear_s := get_allison_gear_label()
	_draw_text("%02d MPH" % mph_now, 18, 150, 3, 72, 248, 162)
	_draw_text("G:%-3s %4d RPM" % [gear_s, int(round(_disp_rpm))], 18, 184, 1, 205, 224, 238)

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


func _limit_range(gi: GeometryInstance3D, end_m: float) -> void:
	gi.visibility_range_end = end_m
	gi.visibility_range_end_margin = 2.0


func _configure_layers(node: Node, layer_mask: int, cast_shadows: bool) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = layer_mask
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in node.get_children():
		_configure_layers(c, layer_mask, cast_shadows)
