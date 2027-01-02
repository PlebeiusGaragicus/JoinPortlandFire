class_name SafetyAccountabilitySystem
extends Node
## PF&R safety accountability, and the exterior NW Natural gas meters that make careless driving dangerous.
##
## Gas meters: NEW_METERS are drawn here. CORE_METERS are the ones MultiMeshWorldBuilder already draws within 240 m of
## Station 9. Both kinds rupture, leak, ignite and shut off the same way:
##   intact -> rupture_gas_meter_near() / check_vehicle_meter_impact() -> LEAKING -> check_ignition_sources() -> BURNING
##          -> TacticalToolsController.shut_off_gas_valve() -> SECURED -> clear_scene() -> intact
##
## Ledger: report_*() file violations. The standing only ever worsens until the record is cleared. Events that were not the
## player's fault go to `observations` and cost nothing. Nothing filed here ever stops the game: each entry shows a small toast
## that fades by itself, and the RECORD [F9] badge in the corner (or F9) opens the service record, over which the player keeps
## driving. The full-screen investigation report opens only when somebody calls show_investigation_debrief().
##
## Add it to the tree after IncidentCommandDebrief, so its keys are read first while the report is up.

signal gas_meter_ruptured(pos: Vector3, addr: String, meter_id: int)
signal gas_meter_secured(pos: Vector3, addr: String, meter_id: int)
signal gas_flash_ignition(pos: Vector3, addr: String, meter_id: int)
## severity: "citation" | "serious" | "critical"
signal safety_alert(title: String, detail: String, severity: String)
signal safety_standdown_triggered(summary: Dictionary)
signal investigation_toggled(open: bool)
signal shift_record_reset()
signal two_in_two_out_changed(status: Dictionary)
signal par_accountability_logged(event: Dictionary)
signal collapse_zone_breach_detected(dist_m: float, collapse_zone_m: float, construction_type: String)

enum MeterState { INTACT, LEAKING, BURNING, SECURED }

const STATUSES: Array[String] = ["CLEAR", "WRITTEN_REPRIMAND", "ADMIN_LEAVE", "TERMINATED"]
const TIER_NONE := 0
const TIER_REPRIMAND := 1
const TIER_LEAVE := 2
const TIER_TERMINATED := 3
const DETERMINATIONS: Array[String] = [
	"NO DISCIPLINARY ACTION", "FORMAL WRITTEN REPRIMAND", "SAFETY REVIEW PENDING — REMAINS ON DUTY", "EVOC RETRAINING REQUIRED — REMAINS ON DUTY",
]

const IMPACT_RADIUS_M := 2.1           # vehicles; a hand tool has to touch the meter: pass TOOL_RADIUS_M
const TOOL_RADIUS_M := 0.45
const IMPACT_MIN_MPS := 4.0
const IGNITION_RADIUS_M := 10.0
const METER_CENTER_Y := 0.55
const METER_VIEW_M := 95.0
const METER_BATCH_MAX := 64
const METER_BATCH_STEP_M := 6.0        # the batch is refilled each time the camera has moved this far
const GRID_M := 16.0
const CORE_METER_CHUNK_M := MultiMeshWorldBuilder.SMALL_PROP_CHUNK_SIZE
const UTILITY_METER_GLB := "res://assets_v4/v15_portland_utility_meters.glb"
const PGE_WALL_OFFSET_M := 1.4         # Oregon electrical code: gas and electric meter stay >= 3 ft apart along the wall

const LEAVE_CRASH_MPS := 10.0
const TERMINATE_STRIKE_MPS := 10.0
const RED_LIGHT_MPS := 8.9408          # 20 mph
const PROPERTY_REPRIMAND_USD := 50000
const PROPERTY_MIN_USD := 1000
const METER_COST_USD := 85000
const IGNITION_COST_USD := 310000
const TOOL_ASSAULT_COST_USD := 750000
const PROPERTY_COSTS := {
	"hydrant": [18500, "Sheared Fire Hydrant"], "tree": [6500, "Downed Street Tree"], "stop_sign": [1800, "Downed STOP Sign"],
	"fire_hydrant": [18500, "Sheared Fire Hydrant"], "street_tree": [6500, "Downed Street Tree"],
	"douglas_fir": [6500, "Downed Street Tree"], "power_pole": [16000, "Sheared Utility Pole"],
	"sign": [1800, "Downed Street Sign"], "bus_shelter": [14000, "Destroyed TriMet Bus Shelter"],
	"shelter": [14000, "Destroyed TriMet Bus Shelter"], "streetlight": [9500, "Downed PBOT Streetlight"],
	"pole": [16000, "Sheared Utility Pole"],
}
const TOOL_WORDS: Array[String] = ["tool", "axe", "halligan", "saw", "hook", "pike"]

const CODE_DRIVING := "NFPA 1500 §6.2.15 — Emergency Vehicle Safe Operation"
const CODE_CIVILIAN := "PF&R SOP 3.12 — Civilian Scene Protection"
const CODE_ORS_CARE := "ORS 820.300 — Emergency Vehicle Duty of Due Regard"
const CODE_OSHA := "OAR 437-002-0182 — Oregon OSHA Fire Fighter Safety"
const CODE_SCENE := "NFPA 1500 Ch. 8 — Emergency Operations"
const CODE_2IN_2OUT := "NFPA 1500 §8.5 / OAR 437-002-0182 — Two-In / Two-Out IDLH Standby"
const CODE_COLLAPSE_ZONE := "NFPA 1500 §8.1.9 — Structural Collapse Zone (1.5x Wall Height)"
const CODE_PAR := "NFPA 1561 / PF&R Blue Card — Personnel Accountability Report (PAR)"

const COLLAPSE_ZONE_FACTOR := 1.5
const URM_PARAPET_ALLOWANCE_M := 1.2
const URM_MIN_COLLAPSE_ZONE_M := 12.0
const TWO_IN_TWO_OUT_COOLDOWN_SEC := 45.0
const COLLAPSE_BREACH_COOLDOWN_SEC := 30.0

const DUPLICATE_SEC := 2.5             # one collision is often reported on several frames
const BANNER_SEC := 4.5
const BANNER_FADE_SEC := 0.8
const TOAST_WIDTH := 340.0
const TOAST_TOP := 316.0
const RECORD_WIDTH := 780.0
const RECORD_KEY := KEY_F8              # F8 opens PF&R Service Record (F9 stays Photo Mode)
const RECORD_KEY_NAME := "F8"
const RECORD_SCROLL_PX := 72
const CLEAR_CONFIRM_SEC := 3.0
const APPARATUS_VALUE_USD := 780000    # what replacing Engine 9 costs; a crash bills its share
const SEVERITIES: Array[String] = ["citation", "serious", "critical"]
const REPORT_ARM_SEC := 1.2            # keys held as the report opens must not wipe the record
const TIMELINE_MAX_PX := 210.0
const POLL_SEC := 0.25
const AUDIO_RATE := 22050

const COL_CRIMSON := Color(1.0, 0.32, 0.27)
const COL_AMBER := Color(1.0, 0.66, 0.24)
const COL_EMERALD := Color(0.30, 0.95, 0.61)
const COL_TEXT := Color(0.93, 0.95, 0.99)
const COL_DIM := Color("e2e8f0")
const COL_HEADER := Color("fcd34d")
const COL_ROSE := Color("ffe4e4")
const COL_CRIMSON_FILL := Color(0.56, 0.04, 0.07)

const ACCENTS := {
	"á": "a", "à": "a", "â": "a", "ä": "a", "ã": "a", "å": "a", "é": "e", "è": "e", "ê": "e", "ë": "e", "í": "i", "ì": "i",
	"î": "i", "ï": "i", "ó": "o", "ò": "o", "ô": "o", "ö": "o", "õ": "o", "ú": "u", "ù": "u", "û": "u", "ü": "u", "ñ": "n", "ç": "c",
	"Á": "A", "É": "E", "Í": "I", "Ó": "O", "Ú": "U", "Ñ": "N", "Ç": "C",
}
const STREET_WORDS := {
	"southeast": "SE", "northeast": "NE", "southwest": "SW", "northwest": "NW", "boulevard": "Blvd", "street": "St",
	"avenue": "Ave", "road": "Rd", "drive": "Dr", "court": "Ct", "place": "Pl", "lane": "Ln", "parkway": "Pkwy",
}
const UPPER_WORDS: Array[String] = ["SE", "NE", "SW", "NW", "N", "S", "E", "W", "FMA"]

## The gas bends what is behind it: a thin cone that redraws the scene with a small moving offset, strongest down its middle.
const SHIMMER_SHADER := """
shader_type spatial;
render_mode unshaded, cull_back, depth_draw_never, shadows_disabled;
uniform sampler2D screen_tex : hint_screen_texture, repeat_disable, filter_linear;
uniform float strength = 0.006;
void fragment() {
	float along = UV.y * 2.0;
	float body = pow(clamp(dot(NORMAL, VIEW), 0.0, 1.0), 1.5);
	float ends = smoothstep(0.0, 0.35, along) * smoothstep(0.0, 0.10, 1.0 - along);
	float t = TIME * 9.0;
	vec2 wob = vec2(sin(along * 38.0 + t * 1.7 + UV.x * 25.0), cos(along * 31.0 + t * 2.1 - UV.x * 19.0));
	ALBEDO = textureLod(screen_tex, SCREEN_UV + wob * strength * body * ends, 0.0).rgb;
	ALPHA = body * ends * 0.7;
}
"""

## [x, z, yaw (+Z faces away from the wall), curb valve x, curb valve z, address]. Wall points come from the City building
## footprints in data/buildings.geojson: side walls by a street, clear of doors, neighbours and roads. Height is sampled.
const NEW_METERS: Array[Array] = [
	[-6.42, 274.59, 1.566, -6.7, 280.1, "2024-2038 SE CESAR E CHAVEZ BLVD"],
	[-0.41, -262.71, 1.562, -0.5, -254.2, "1330 SE CESAR E CHAVEZ BLVD"],
	[-40.63, 262.91, 3.127, -43.4, 253.1, "2035-2039 SE CESAR E CHAVEZ BLVD"],
	[-41.98, 307.6, 3.141, -39.2, 307.6, "2101 SE CESAR E CHAVEZ BLVD"],
	[-15.81, 316.01, -3.14, -19.5, 316.1, "2116 SE CESAR E CHAVEZ BLVD"],
	[-0.61, 334.27, 1.569, -0.7, 338, "2124 SE CESAR E CHAVEZ BLVD"],
	[-42.6, 323.91, 3.128, -38.9, 323.9, "2123 SE CESAR E CHAVEZ BLVD"],
	[-86.16, 321.87, -1.576, -86, 292.1, "2123 SE CESAR E CHAVEZ BLVD"],
	[-48.42, 346.08, -0.026, -38.7, 343.1, "2129-2131 SE CESAR E CHAVEZ BLVD"],
	[-9, 354.63, 1.572, -9.1, 350.2, "2204 SE CESAR E CHAVEZ BLVD"],
	[-42.85, 368.85, -0.005, -38.1, 366.7, "2145 SE CESAR E CHAVEZ BLVD"],
	[-17.75, 379.41, -0.005, -18.1, 383.4, "2216 SE CESAR E CHAVEZ BLVD"],
	[-61.86, -358.94, -0.02, -56.2, -358.8, "1225 SE CESAR E CHAVEZ BLVD"],
	[-15.15, -397.51, 1.574, -15.2, -401.2, "1220-1230 SE CESAR E CHAVEZ BLVD"],
	[-5.91, 390.92, -0.001, -18, 391.1, "2222 SE CESAR E CHAVEZ BLVD"],
	[-41.99, 386.76, -3.14, -37.6, 386.7, "2225 SE CESAR E CHAVEZ BLVD"],
	[-55.14, 408.01, -1.566, -55, 414, "2233 SE CESAR E CHAVEZ BLVD"],
	[-0.24, 410.33, 1.554, -0.3, 413.7, "2236 SE CESAR E CHAVEZ BLVD"],
	[-57.01, -419.4, -0.005, -53.9, -419.5, "1135 SE CESAR E CHAVEZ BLVD"],
	[-15.21, 428.78, 3.139, -15.2, 426, "2256 SE CESAR E CHAVEZ BLVD"],
	[-62.55, -446.57, -3.14, -54.4, -446.7, "1121 SE CESAR E CHAVEZ BLVD"],
	[-12.96, 456.2, -0.026, -16.5, 456.2, "2262 SE CESAR E CHAVEZ BLVD"],
	[-43.34, 463.36, -0.005, -36, 463.1, "2271 SE CESAR E CHAVEZ BLVD"],
	[-13.8, 483.58, -0.005, -15.9, 481.6, "2282 SE CESAR E CHAVEZ BLVD"],
	[-178.38, -125.29, 1.566, -172, -149.4, "3730-3746 SE HAWTHORNE BLVD"],
	[207.11, -144.55, -1.581, 205.1, -148.3, "4122-4130 SE HAWTHORNE BLVD"],
	[-179.06, -188.13, 3.137, -173.8, -188.1, "3757 SE HAWTHORNE BLVD"],
	[-64.07, -257.57, 3.137, -58.8, -258, "3805 SE HAWTHORNE BLVD"],
	[234.98, -143.25, 1.546, 240, -143.2, "4134 SE HAWTHORNE BLVD"],
	[-193.42, -204.84, 3.135, -174, -205, "3747 SE HAWTHORNE BLVD"],
	[-230.64, -97.69, 1.566, -228.7, -96.1, "3708-3726 SE HAWTHORNE BLVD"],
	[217.51, -168.42, 1.623, 218, -162.3, "4111-4131 SE HAWTHORNE BLVD"],
	[252.53, -115.51, -0.001, 254.1, -113.6, "4220-4224 SE HAWTHORNE BLVD"],
	[232.71, -175.35, 1.56, 226.8, -163, "4203 SE HAWTHORNE BLVD"],
	[280.1, -140.65, 1.572, 284.4, -148.2, "4230-4236 SE HAWTHORNE BLVD"],
	[-276.57, -117.19, -0.005, -272.7, -117.4, "3628 SE HAWTHORNE BLVD"],
	[-238.95, -238.29, -1.569, -238.8, -242.7, "3729 SE HAWTHORNE BLVD"],
	[313.4, -144.53, 1.566, 312.9, -148.5, "4242 SE HAWTHORNE BLVD"],
	[-269.06, -210.4, 3.123, -270.1, -214.4, "3729-3731 SE HAWTHORNE BLVD"],
	[-293.95, -117.27, -0.005, -272.7, -117.9, "3632-3646 SE HAWTHORNE BLVD"],
	[296.31, -201.38, -3.074, 301.5, -201.7, "4231-4247 SE HAWTHORNE BLVD"],
	[332.28, -128.66, -0.005, 331.5, -124.7, "4300-4316 SE HAWTHORNE BLVD"],
	[-344.88, -196.13, 3.137, -345.9, -200.1, "3615 SE HAWTHORNE BLVD"],
	[318.68, -196.26, 3.137, 314.2, -195.8, "4307 SE HAWTHORNE BLVD"],
	[350.09, -123.12, 3.137, 331.4, -123.3, "4320-4326 SE HAWTHORNE BLVD"],
	[347.95, -139.33, -1.566, 347.3, -147.3, "4320-4326 SE HAWTHORNE BLVD"],
	[-368.76, -121.51, -0.01, -343, -120.9, "3574 SE HAWTHORNE BLVD"],
	[346.06, -168.44, -1.574, 348, -163, "4317-4321 SE HAWTHORNE BLVD"],
	[-68.47, -610.17, 0, -57.5, -609.2, "3840 SE BELMONT ST"],
	[-109.36, -627.9, -1.575, -109.3, -634.7, "3834 SE BELMONT ST"],
	[-130.5, -631.19, -1.578, -130.4, -634.8, "3820 SE BELMONT ST"],
	[-150.12, -616.7, 0.002, -154.4, -616.8, "3804 SE BELMONT ST"],
	[-202.05, -623.42, -1.575, -201.9, -635, "3750 SE BELMONT ST"],
	[112.76, -644.38, -1.576, 112.8, -649.7, "4014 SE BELMONT ST"],
	[132.13, -643.5, 1.566, 132.1, -649.7, "4020 SE BELMONT ST"],
	[169.33, -637.53, 1.572, 173.2, -653.3, "4102-4104 SE BELMONT ST"],
	[152.79, -644.99, 1.566, 152.7, -649.6, "4032 SE BELMONT ST"],
	[-220.51, -630.27, 1.566, -220.6, -635.1, "3730 SE BELMONT ST"],
	[193.57, -638.35, 1.605, 193.5, -649.7, "4124 SE BELMONT ST"],
	[-236.93, -632.57, -1.575, -236.9, -635.1, "3722 SE BELMONT ST"],
	[-80.37, -659.52, 1.576, -79.5, -655, "3839-3849 SE BELMONT ST"],
	[-109.81, -657.67, -1.575, -109.8, -653.2, "3833-3835 SE BELMONT ST"],
	[70.3, -668.71, -1.575, 78.5, -665.2, "4011-4017 SE BELMONT ST"],
	[7.48, -674.37, 1.581, 7.4, -668.9, "3927-3929 SE BELMONT ST"],
	[-14.65, -678.43, -1.575, -18.1, -665.2, "3921-3923 SE BELMONT ST"],
	[235.34, -631.32, -0.005, 233.8, -629.4, "4244-4246 SE BELMONT ST"],
	[96.99, -695.28, 1.536, 91.8, -665.1, "4021 SE BELMONT ST"],
	[-303.6, -634.51, -1.575, -307.5, -635.3, "3646 SE BELMONT ST"],
	[-197.23, -656.61, -1.585, -199.2, -655, "3775 SE BELMONT ST"],
	[106.88, -674.23, -1.575, 100.9, -665.2, "4029 SE BELMONT ST"],
	[-206.54, -670.63, -1.564, -206.5, -655, "3745 SE BELMONT ST"],
	[174.7, -676.55, 1.559, 168.4, -665.4, "4041 SE BELMONT ST"],
	[267.15, 528.33, 3.134, 262.3, 528.4, "4211-4225 SE DIVISION ST"],
	[1.86, 584.15, -1.57, 1.9, 578.8, "3941 SE DIVISION ST"],
	[281.57, 556.95, -0.011, 262.5, 557, "4211-4225 SE DIVISION ST"],
	[81.96, 616.42, -0.005, 73.4, 616.6, "4005 SE DIVISION ST"],
	[263.58, 557.83, 3.141, 262.4, 553.9, "4207 SE DIVISION ST"],
	[77.48, 634.35, -0.005, 73.8, 634.4, "4005 SE DIVISION ST"],
	[213.33, 580.46, -1.576, 209.4, 579.3, "4189 SE DIVISION ST"],
	[127.11, 638.72, 1.567, 127, 642.4, "4035 SE DIVISION ST"],
	[-139.37, 610.57, 3.138, -131.1, 610.6, "3747-3763 SE DIVISION ST"],
	[-108.88, 618.98, 3.137, -118.9, 619, "3829 SE DIVISION ST"],
	[304.22, 581.57, 1.562, 304.2, 588.7, "4211 SE DIVISION ST"],
	[-137.45, 633.82, -0.001, -131.1, 633.8, "3773-3775 SE DIVISION ST"],
	[-163.64, 626.13, -1.573, -163.6, 642.3, "3763-3765 SE DIVISION ST"],
	[-206.21, 623.66, 1.565, -206.3, 642.3, "3725 SE DIVISION ST"],
	[-191.82, 616.21, 1.571, -191.9, 642.3, "3735 SE DIVISION ST"],
	[166.22, 639.58, -0.005, 166.2, 642.4, "4141 SE DIVISION ST"],
	[355.17, 567.12, 0.018, 355.4, 588.4, "4313 SE DIVISION ST"],
	[-217.74, 638.09, -1.575, -217.7, 642.3, "3727 SE DIVISION ST"],
	[371.69, 565.79, 1.589, 371.8, 588.2, "4315 SE DIVISION ST"],
	[16.28, 659.83, 1.566, 15.3, 657.3, "3930 SE DIVISION ST"],
	[-75.81, 664.44, -1.575, -75.7, 659.1, "3848 SE DIVISION ST"],
	[-92.09, 665.32, -1.575, -92, 659.1, "3836 SE DIVISION ST"],
	[109.82, 662.85, -1.556, 107.9, 659, "4030-4040 SE DIVISION ST"],
	[95.06, 672.58, 1.572, 95, 659, "4010 SE DIVISION ST"],
	[83.86, 220.74, 1.566, 83.8, 213.2, "3966 SE HARRISON ST"],
	[-234.34, -33.42, 1.566, -234.4, -28.4, "3713 SE MARKET ST"],
	[232.21, -94.14, 3.123, 239.7, -94, "1535 SE 42ND AVE"],
	[71.94, -236.86, -3.131, 68.4, -236.8, "1406 SE 40TH AVE"],
	[-214.32, -101.81, 1.566, -214.4, -96.1, "3723 SE CLAY ST"],
	[-82.64, 222.72, 1.549, -82.7, 212.8, "3820 SE HARRISON ST"],
	[230.49, 102.86, -0.005, 238.4, 102.8, "1829 SE 42ND AVE"],
	[-252.02, 11.75, 3.137, -259.8, 11.8, "1722 SE 37TH AVE"],
	[-166.42, 192.06, -1.575, -166.4, 200.6, "3765 SE HARRISON ST"],
	[-224.19, 115.76, -1.575, -224.2, 120.4, "3723 SE STEPHENS ST"],
	[178.28, 166.46, -0.008, 172.7, 166.4, "1918 SE 41ST AVE"],
	[105.18, -235.24, 1.593, 105.1, -242.1, "4020 SE MADISON ST"],
	[-255.01, -14.27, -1.575, -257, -16.1, "1706 SE 37TH AVE"],
	[94.65, 235.39, -1.564, 94.8, 213.2, "4002 SE HARRISON ST"],
	[-242.02, 36.36, 1.566, -242.1, 41.4, "1730 SE 37TH AVE"],
	[231.56, -114.46, 3.135, 239.8, -114.3, "1521 SE 42ND AVE"],
	[-201.5, 139.97, 1.567, -201.5, 132.8, "3734 SE STEPHENS ST"],
	[155.25, -198.93, -0.005, 162.5, -199, "1425 SE 41ST AVE"],
	[117.84, -225.29, 1.566, 117.8, -242.1, "4028 SE MADISON ST"],
	[-251.8, -58.65, -0.005, -259.6, -58.7, "1612 SE 37TH AVE"],
	[-180.85, 180.79, -1.574, -180.8, 200.6, "3753 SE HARRISON ST"],
	[-238.46, 59.66, 1.567, -238.5, 53.6, "1806 SE 37TH AVE"],
	[-255.92, -33.22, -0.005, -259.6, -33.3, "3705 SE MARKET ST"],
	[51.04, 253.96, 1.572, 50.9, 280.6, "3941 SE LINCOLN ST"],
]

## Same order as "gas_meters" in data/sim_v4_instances.json.
const CORE_METERS: Array[Array] = [
	[117.11, -170.02, -0.002, 113.5, -163, "4025 SE HAWTHORNE BLVD"],
	[146.64, -100.06, 3.132, 160.7, -100, "1525 SE 41ST AVE"],
	[-196.03, -35.65, -0.002, -196, -28.4, "3741 SE MARKET ST"],
	[-63.71, -38.67, 0.022, -63.7, -28.6, "1621-1627 SE CESAR E CHAVEZ BLVD"],
	[-52.55, -106.32, 1.562, -44.8, -101.1, "1523 SE CESAR E CHAVEZ BLVD"],
	[194.79, -54.22, 1.542, 194.8, -67, "1604 SE 41ST AVE"],
	[98.1, -76.22, -1.572, 93.8, -76.2, "1604 SE 40TH AVE"],
	[-45.91, 144.15, 1.562, -44.1, 146.1, "1905-1907 SE CESAR E CHAVEZ BLVD"],
	[178.97, -113.16, -1.622, 172.9, -113.2, "1524 SE 41ST AVE"],
	[-111.53, -8.25, -1.572, -111.5, -16.4, "1702-1704 SE 38TH AVE"],
	[-71.3, -69.6, -1.612, -47.4, -62.8, "1613 SE CESAR E CHAVEZ BLVD"],
	[-113.07, 105.04, -1.572, -119.3, 105.1, "3807-3809 SE STEPHENS ST"],
	[-7.42, 244.28, 1.562, -20.5, 242.6, "2014 SE CESAR E CHAVEZ BLVD"],
	[44.4, 219.9, 3.142, 44.4, 213, "3942 SE HARRISON ST"],
	[176.94, -46.34, -1.582, 172.8, -46.3, "1610 SE 41ST AVE"],
	[-112.09, -67.5, -1.572, -119.9, -67.5, "1614 SE 38TH AVE"],
	[-146.17, -49.66, 3.132, -132.2, -49.6, "1627 SE 38TH AVE"],
	[110.79, 30.93, 1.562, 93.2, 30.8, "1724 SE 40TH AVE"],
	[176.59, 126.37, -1.572, 172.7, 126.4, "1848 SE 41ST AVE"],
	[-20.05, 224.32, -1.572, -21.6, 220.4, "2006 SE CESAR E CHAVEZ BLVD"],
	[-162.29, 1.86, -0.002, -162.3, -16.3, "3762 SE MARKET ST"],
	[150.51, 136.94, 1.562, 160.5, 136.9, "1903 SE 41ST AVE"],
	[-4.26, -236.4, 3.132, -4.3, -242, "3922 SE MADISON ST"],
	[150.64, 161.26, 1.572, 160.5, 161.3, "1917 SE 41ST AVE"],
	[-150.77, 91.78, -1.572, -131.6, 91.7, "1827 SE 38TH AVE"],
	[-111.7, 157.11, -0.002, -119.2, 157.1, "3806 SE STEPHENS ST"],
	[177.31, -9.77, -1.582, 172.8, -9.8, "1700 SE 41ST AVE"],
	[50.16, 35.97, -1.572, 81, 36.1, "1733 SE 40TH AVE"],
	[193.03, 58.35, 1.572, 172.7, 58.3, "1802 SE 41ST AVE"],
	[-87, 178.19, -3.132, -86.9, 200.7, "3821 SE HARRISON ST"],
	[-99.58, -109.69, 1.572, -119.8, -109.8, "1524 SE 38TH AVE"],
	[135.22, -5.25, -1.532, 160.6, -5.2, "1705 SE 41ST AVE"],
	[228.69, 46.42, 1.562, 238.8, 46.5, "1731 SE 42ND AVE"],
	[-139.89, -7.59, 1.562, -132.3, -7.6, "1705 SE 38TH AVE"],
	[-171.31, 98.79, 3.142, -171.5, 120.9, "3755 SE STEPHENS ST"],
	[7.43, -238.13, 3.142, 7.4, -242, "3930 SE MADISON ST"],
	[192.46, 6.52, 1.552, 172.8, 6.5, "1708 SE 41ST AVE"],
	[115.58, 172.9, 1.532, 92.4, 172.8, "1926 SE 40TH AVE"],
	[176.8, 105.37, -1.572, 172.7, 105.4, "1834 SE 41ST AVE"],
	[98.12, 148.5, -1.582, 92.6, 148.5, "1912 SE 40TH AVE"],
	[-114.55, -94.26, -1.582, -119.8, -94.3, "1534 SE 38TH AVE"],
	[-190, 97.95, 3.122, -190.2, 120.8, "3743 SE STEPHENS ST"],
	[1.11, 238.07, -0.002, -20.6, 238.6, "3916 SE HARRISON ST"],
	[-98.5, 57.73, 1.562, -119.6, 57.9, "1804 SE 38TH AVE"],
	[94.82, -105.7, -1.582, 93.9, -109.7, "1526 SE 40TH AVE"],
	[-73.26, 219.24, 3.132, -73.3, 212.8, "3828 SE HARRISON ST"],
	[-77.42, 155.31, -0.002, -77.3, 133.8, "3826 SE STEPHENS ST"],
	[-202.03, 97.49, 3.132, -202.3, 120.6, "3735 SE STEPHENS ST"],
	[231.25, 83.41, 1.562, 238.6, 83.5, "1821 SE 42ND AVE"],
	[-113.74, 183.48, -3.112, -119.3, 183.5, "1934 SE 38TH AVE"],
	[134.6, 31, -1.552, 160.6, 31, "1727 SE 41ST AVE"],
	[-66.1, 68.33, -1.572, -45, 67.9, "1811 SE CESAR E CHAVEZ BLVD"],
	[65.8, 69.02, 1.572, 80.8, 69.1, "1815 SE 40TH AVE"],
	[193.9, -21.16, 1.562, 172.8, -21.2, "1628 SE 41ST AVE"],
	[-54.04, -89.28, 1.602, -48.2, -99, "1535 SE CESAR E CHAVEZ BLVD"],
	[128.58, -73.65, -0.002, 160.6, -73.6, "SE PORTLAND FMA 09"],
	[-96.33, 140.66, 3.142, -96.3, 133.7, "3810 SE STEPHENS ST"],
	[-104.52, 13.63, 3.122, -119.9, 13.7, "1720 SE 38TH AVE"],
	[214.52, -18.39, -1.532, 239.2, -18.2, "1631 SE 42ND AVE"],
	[-44.89, 160.62, 1.562, -43.7, 164.6, "1915 SE CESAR E CHAVEZ BLVD"],
	[57.26, -22.9, -0.002, 81.3, -22.8, "1635 SE 40TH AVE"],
	[148.04, -44.91, 1.582, 160.6, -44.9, "1607 SE 41ST AVE"],
	[-230.86, 70.84, 0.002, -230.8, 53.6, "3716 SE MILL ST"],
	[-73.41, 194.07, -0.002, -73.4, 200.6, "3829 SE HARRISON ST"],
	[-17.75, 64.6, -1.562, -24.8, 64.8, "1810 SE CESAR E CHAVEZ BLVD"],
	[218.33, 6.23, -1.632, 239, 6.4, "1711 SE 42ND AVE"],
	[-50.92, -6.62, 1.572, -43.4, -8.5, "1705 SE CESAR E CHAVEZ BLVD"],
	[150.39, 122.12, 1.562, 160.5, 122.1, "1845 SE 41ST AVE"],
	[-173.89, -49.19, 3.142, -173.9, -28.5, "3745 SE MARKET ST"],
	[194.52, 31.46, 1.572, 172.8, 31.4, "1726 SE 41ST AVE"],
	[-220.53, 74.2, -0.012, -220.5, 53.6, "3724 SE MILL ST"],
	[133.24, 95.64, -1.582, 160.5, 95.7, "1829 SE 41ST AVE"],
	[-210.14, -40.47, -0.002, -210.1, -28.4, "3733 SE MARKET ST"],
	[-53.11, 9.65, 1.562, -42.7, 9.4, "1713 SE CESAR E CHAVEZ BLVD"],
	[-178.17, -62.61, -0.002, -178.2, -84, "3754 SE CLAY ST"],
	[150.49, 109.66, 1.572, 160.5, 109.7, "1837 SE 41ST AVE"],
	[-176.19, 32.32, -0.002, -176.2, 41.5, "3753 SE MILL ST"],
	[114.15, 100.79, 1.532, 92.8, 100.7, "1828 SE 40TH AVE"],
	[53.23, 22.96, -1.572, 81.1, 23.1, "1721 SE 40TH AVE"],
	[56.02, -62.71, -1.572, 52.9, -82.4, "1615 SE 40TH AVE"],
	[151.74, -11.16, 1.572, 160.6, -11.2, "1633 SE 41ST AVE"],
	[-44.2, 221.92, 1.572, -41.1, 221.9, "2005 SE CESAR E CHAVEZ BLVD"],
	[-157.7, 157.8, -1.572, -157.5, 133.3, "1923 SE 38TH AVE"],
	[151.88, 24.21, 1.542, 160.6, 24.2, "1721 SE 41ST AVE"],
	[-205.46, -101.72, -0.002, -205.4, -96.1, "3735 SE CLAY ST"],
	[80.66, -217.16, 1.562, 68.3, -217.2, "1414 SE 40TH AVE"],
	[-206.94, 75.13, -0.002, -206.9, 53.7, "3734 SE MILL ST"],
	[176.44, -92.55, -1.572, 172.9, -92.6, "1534 SE 41ST AVE"],
	[30.13, 191.34, -0.002, 30.1, 200.8, "3937 SE HARRISON ST"],
	[176.99, 147.92, -1.572, 172.7, 147.9, "1912 SE 41ST AVE"],
	[-217.39, -33.08, -0.002, -217.4, -28.4, "3725 SE MARKET ST"],
	[-218.55, 14.74, 3.142, -218.6, 41.4, "3723 SE MILL ST"],
	[-160.82, 152.06, 0.002, -160.6, 133.3, "3764 SE STEPHENS ST"],
	[65.51, 236.45, -0.002, 65.6, 213.1, "3960 SE HARRISON ST"],
	[97.75, 12.25, -1.572, 93.3, 12.2, "1714 SE 40TH AVE"],
	[-149.58, 191.25, 0.002, -149.6, 200.7, "3773 SE HARRISON ST"],
	[-44.97, 188.65, 1.582, -42.5, 190.6, "1933 SE CESAR E CHAVEZ BLVD"],
	[70.31, -204.39, -1.572, 68.3, -206.4, "1420 SE 40TH AVE"],
	[44.22, 186.03, -1.572, 44.2, 200.8, "1939 SE 40TH AVE"],
	[99.8, -97.28, -1.562, 93.9, -97.3, "1534 SE 40TH AVE"],
	[48.87, -200.63, 1.592, 56.1, -200.6, "1423 SE 40TH AVE"],
	[36.52, -194.2, -1.572, 56, -194.1, "1431 SE 40TH AVE"],
	[119.27, 34.7, -0.002, 93.2, 34.6, "1724 SE 40TH AVE"],
	[-98.73, 5.78, 1.562, -120, 5.9, "1712 SE 38TH AVE"],
	[-171.46, 58.39, 3.132, -171.4, 53.8, "3754 SE MILL ST"],
	[-233.79, -12.11, 3.142, -233.8, -16.2, "3714 SE MARKET ST"],
	[110.47, 185.03, -1.582, 110.4, 201.1, "4015 SE HARRISON ST"],
	[-196.35, 75.85, 0.042, -196.3, 53.7, "3742 SE MILL ST"],
	[149.43, 89.12, 1.592, 160.5, 89.1, "1823 SE 41ST AVE"],
	[134.44, 146.39, -1.582, 160.5, 146.4, "1911 SE 41ST AVE"],
	[115.17, 123.78, 1.572, 92.7, 123.7, "1848 SE 40TH AVE"],
	[-97.32, 44.97, 1.572, -119.7, 45.1, "1738 SE 38TH AVE"],
	[135.4, 66.2, -1.572, 160.5, 66.2, "1809 SE 41ST AVE"],
	[192.99, 46.63, 1.552, 172.8, 46.6, "1734 SE 41ST AVE"],
	[-190.39, 138.28, 3.142, -190.3, 133, "3742 SE STEPHENS ST"],
	[-112.76, 64.73, -1.572, -119.6, 64.8, "1812 SE 38TH AVE"],
	[-105.38, -39.07, -0.002, -105.4, -28.6, "1626 SE 38TH AVE"],
	[-82.37, 140.46, -3.112, -82.3, 133.8, "3820 SE STEPHENS ST"],
	[96.26, 74.08, -1.572, 93, 74.1, "1814 SE 40TH AVE"],
	[-153.62, 73.82, -1.582, -153.6, 53.8, "1817 SE 38TH AVE"],
	[-223.89, -62.38, -0.002, -223.9, -83.9, "3722 SE CLAY ST"],
	[113.66, 136.72, 1.532, 92.6, 136.6, "1902 SE 40TH AVE"],
	[-154.97, 14.72, -1.582, -132.1, 14.6, "1719 SE 38TH AVE"],
	[-18.97, -220.49, -0.012, -27.1, -230.3, "3912 SE MADISON ST"],
	[231.11, -37.95, 1.572, 239.3, -37.9, "1615 SE 42ND AVE"],
	[-65.98, 52.92, -1.522, -45.3, 52.5, "1801 SE CESAR E CHAVEZ BLVD"],
	[-173.88, 137.92, 3.142, -173.8, 133.1, "3756 SE STEPHENS ST"],
	[-227.95, -48.7, 3.142, -227.9, -28.4, "3719 SE MARKET ST"],
	[220.38, 22.77, -1.552, 238.9, 22.9, "1721 SE 42ND AVE"],
	[98.45, -62.77, -1.572, 93.8, -62.8, "1614 SE 40TH AVE"],
	[-57.12, 172.29, -1.572, -43.6, 172, "1921 SE CESAR E CHAVEZ BLVD"],
	[177.18, 93.03, -1.562, 172.7, 93, "1828 SE 41ST AVE"],
	[98.85, 160.87, -1.552, 92.5, 160.8, "1918 SE 40TH AVE"],
	[-185.49, 76.14, 0.052, -185.4, 53.7, "3750 SE MILL ST"],
	[69.69, -44.04, 1.582, 81.5, -44, "1625 SE 40TH AVE"],
	[-141.58, -61.94, 1.562, -132.2, -61.9, "1615 SE 38TH AVE"],
	[-146.3, 148.85, 0.002, -131.4, 148.9, "3774 SE STEPHENS ST"],
	[8.71, 234.69, 0.002, 8.8, 212.9, "3924 SE HARRISON ST"],
	[-111.34, 31.97, -1.572, -119.8, 32, "1730 SE 38TH AVE"],
	[9.89, 54.71, 1.562, -23.7, 55.5, "1800 SE CESAR E CHAVEZ BLVD"],
	[19.66, -235.73, 3.132, 19.7, -242, "3938 SE MADISON ST"],
	[97.88, -172.77, -0.012, 97.9, -163.8, "4019 SE HAWTHORNE BLVD"],
	[191.05, 19.3, 1.582, 172.8, 19.3, "1718 SE 41ST AVE"],
	[20.34, 236.5, -0.002, 20.4, 212.9, "3928 SE HARRISON ST"],
	[-206.22, -12.94, 3.142, -206.2, -16.2, "3734 SE MARKET ST"],
	[-177.2, 96.25, 1.622, -177.5, 120.9, "3749 SE STEPHENS ST"],
	[69.52, 13.12, 1.612, 81.1, 13.2, "1711 SE 40TH AVE"],
	[30.67, 236.12, -0.002, 30.8, 213, "3936 SE HARRISON ST"],
	[-13.5, 170.06, -1.552, -22.5, 170.2, "1924 SE CESAR E CHAVEZ BLVD"],
	[-2.04, 90.74, 1.582, -24.2, 91.2, "1822 SE CESAR E CHAVEZ BLVD"],
	[-140.14, 30.34, 1.562, -132, 30.3, "1729 SE 38TH AVE"],
	[-116.26, -80.8, -1.572, -119.9, -80.8, "1604 SE 38TH AVE"],
	[20.42, -176.86, 0.002, 20.3, -163.8, "3941 SE HAWTHORNE BLVD"],
	[215.34, 33.87, -1.572, 238.9, 34, "1727 SE 42ND AVE"],
	[133.14, 172.49, -1.592, 160.5, 172.5, "1927 SE 41ST AVE"],
	[-141.78, 63.68, 1.562, -141.8, 53.8, "1809 SE 38TH AVE"],
	[-221.37, 3.7, -0.002, -221.4, -16.2, "3724 SE MARKET ST"],
	[151.52, 46.98, 1.562, 160.6, 47, "1735 SE 41ST AVE"],
	[230.4, -58.66, 1.572, 230.4, -67, "1605 SE 42ND AVE"],
	[152.02, 10.1, 1.562, 160.6, 10.1, "1711 SE 41ST AVE"],
	[32.43, -221.89, -0.002, 32.4, -242, "3946 SE MADISON ST"],
	[193.31, 70.56, 1.562, 172.7, 70.5, "1810 SE 41ST AVE"],
	[98.35, -33.39, -1.572, 93.6, -33.4, "1634 SE 40TH AVE"],
	[100.01, -4.06, -1.562, 93.4, -4.1, "1704 SE 40TH AVE"],
	[-180.53, 2.2, -0.002, -180.6, -16.3, "3754 SE MARKET ST"],
	[55.46, -11.14, -1.572, 81.3, -11, "1649 SE 40TH AVE"],
	[57.75, 232.15, 0.002, 57.8, 213.1, "3950 SE HARRISON ST"],
	[230.84, -48.28, 1.562, 239.4, -48.2, "1611 SE 42ND AVE"],
	[-74.9, -51.21, -3.132, -74.9, -28.6, "3829 SE MARKET ST"],
	[115.4, -44.42, 1.562, 93.7, -44.5, "1624 SE 40TH AVE"],
	[-203.08, -80.11, 3.142, -203.1, -83.9, "3736 SE CLAY ST"],
	[208.5, -60.53, 1.572, 208.5, -67, "1604 SE 41ST AVE"],
	[149.43, 80.16, 1.562, 160.5, 80.2, "1815 SE 41ST AVE"],
	[-195.02, -10.1, -1.582, -195, -16.2, "3744 SE MARKET ST"],
	[-13.42, 155.88, -1.562, -22.8, 156.1, "1914 SE CESAR E CHAVEZ BLVD"],
	[-78.83, 109.24, -0.002, -78.9, 121.6, "3827 SE STEPHENS ST"],
	[69.83, -76.69, 1.562, 73.5, -83.5, "1603 SE 40TH AVE"],
	[-191.27, 32.39, -0.002, -191.3, 41.5, "3741 SE MILL ST"],
	[41.05, -224.22, -0.002, 56.1, -224.2, "1405 SE 40TH AVE"],
	[-54.38, -78.65, 1.562, -48.3, -78.7, "1605 SE CESAR E CHAVEZ BLVD"],
	[177.38, -32.01, -1.572, 172.8, -32, "1620 SE 41ST AVE"],
	[-195.74, -62.91, -0.172, -195.8, -84, "3744 SE CLAY ST"],
	[131.31, 184.77, -1.542, 131.2, 201.2, "1939 SE 41ST AVE"],
	[110.83, -13.4, 1.592, 93.5, -13.5, "1644 SE 40TH AVE"],
	[194.25, 137.22, 1.572, 172.7, 137.2, "1904 SE 41ST AVE"],
	[-7.89, 182.27, 3.142, -22.3, 182.5, "1934 SE CESAR E CHAVEZ BLVD"],
	[-66.51, 44.62, -1.582, -45.5, 44.1, "1737 SE CESAR E CHAVEZ BLVD"],
	[-95.55, 83.46, 1.582, -119.5, 83.6, "1820 SE 38TH AVE"],
	[103.49, 179.61, 3.132, 92.4, 179.5, "4005 SE HARRISON ST"],
	[229.16, 1.71, 1.562, 239.1, 1.8, "1705 SE 42ND AVE"],
	[176.86, 115.85, -1.572, 172.7, 115.8, "1842 SE 41ST AVE"],
	[135.24, 55.97, -1.572, 160.5, 56, "1803 SE 41ST AVE"],
	[138.18, -29.75, 1.562, 160.6, -29.7, "1623 SE 41ST AVE"],
	[217.53, -25.27, -1.572, 239.2, -25.1, "1623 SE 42ND AVE"],
	[-160.41, 102.41, 3.142, -160.6, 121.1, "3765 SE STEPHENS ST"],
	[144.77, -59.04, 0.012, 160.6, -59, "1601 SE 41ST AVE"],
	[95.64, 46.04, -1.572, 93.2, 44, "1734 SE 40TH AVE"],
	[213.64, 54.2, -2.002, 238.7, 54.4, "1805 SE 42ND AVE"],
	[-15.49, 35.7, -1.612, -25.4, 35.9, "1734 SE CESAR E CHAVEZ BLVD"],
	[-139.92, 6.04, 1.572, -132.2, 6, "1711 SE 38TH AVE"],
	[149.4, -36.5, 1.572, 160.6, -36.5, "1615 SE 41ST AVE"],
	[-202.6, 33.84, 0.002, -202.6, 41.5, "3735 SE MILL ST"],
	[57.29, -103.54, -1.572, 57.8, -94.9, "1527 SE 40TH AVE"],
	[-66.64, 136.94, -3.132, -66.6, 133.9, "SE PORTLAND FMA 09"],
	[231.23, 70.21, 1.572, 238.6, 70.3, "1811 SE 42ND AVE"],
	[-86.15, 94.35, 3.112, -86.3, 121.6, "3819 SE STEPHENS ST"],
	[-139.98, 102.28, -3.112, -131.5, 102.2, "3775 SE STEPHENS ST"],
	[-155, -38.15, 1.562, -155, -28.5, "3763 SE MARKET ST"],
	[-50.69, 19.24, 1.552, -46.9, 19.2, "1719 SE CESAR E CHAVEZ BLVD"],
	[-77.7, 8.42, -1.562, -77.7, -16.4, "SE PORTLAND FMA 09"],
	[178.98, 75.09, -1.612, 172.7, 75.1, "1818 SE 41ST AVE"],
	[96.42, 61.03, -1.572, 93.1, 61, "1804 SE 40TH AVE"],
	[-99.83, 194.27, 0.002, -99.8, 200.7, "3811 SE HARRISON ST"],
	[19.15, 176.11, 3.142, 19.1, 200.7, "3929 SE HARRISON ST"],
	[55.35, 173.19, -1.592, 80.2, 173.3, "1929 SE 40TH AVE"],
	[-91.7, 60.2, 1.572, -119.6, 60.4, "1804 SE 38TH AVE"],
	[-87.06, -107.24, 1.572, -119.8, -107.4, "SE PORTLAND FMA 09"],
	[42.49, -97.51, -1.502, 42.7, -94, "3971 SE CLAY ST"],
	[22.5, -103.2, -1.572, 29.3, -92.5, "3951 SE CLAY ST"],
	[203.26, 119.67, -1.562, 172.7, 119.6, "SE PORTLAND FMA 09"],
	[-50.01, 231.49, 1.572, -40.9, 233.3, "SE PORTLAND FMA 09"],
	[-202.58, 6.27, -1.572, -202.6, -16.2, "3734 SE MARKET ST"],
	[117.28, 78.41, -1.572, 93, 78.3, "1814 SE 40TH AVE"],
	[-92.43, 77.01, -1.572, -119.5, 77.2, "1820 SE 38TH AVE"],
	[118.07, -82.15, -1.572, 93.9, -82.3, "1604 SE 40TH AVE"],
	[-91.59, -74.46, 1.582, -119.9, -74.6, "1604 SE 38TH AVE"],
	[83.61, -216.08, 3.132, 68.3, -216.1, "4012 SE MADISON ST"],
	[48.09, -213.51, 1.562, 56.1, -213.5, "1405 SE 40TH AVE"],
	[18.61, -134.1, -1.532, 16.4, -148.2, "3942 SE HAWTHORNE BLVD"],
	[-9.79, -189.11, 1.652, -9.8, -164.3, "1440 SE CESAR E CHAVEZ BLVD"],
	[-6.67, -214.28, 1.582, -26.1, -232.9, "3922 SE MADISON ST"],
	[201.03, 85.51, -0.002, 172.7, 85.5, "1818 SE 41ST AVE"],
	[-64.66, 178.21, -3.132, -64.6, 200.6, "1933 SE CESAR E CHAVEZ BLVD"],
	[2.78, -88.85, -1.582, 26.5, -87.7, "3942 SE HAWTHORNE BLVD"],
	[-164.64, 30.38, 0.002, -164.7, 41.6, "1729 SE 38TH AVE"],
	[93.68, -133.56, -1.562, 92.6, -140.7, "4034 SE HAWTHORNE BLVD"],
	[40.98, 40.21, -1.572, 40.1, 40.2, "1733 SE 40TH AVE"],
	[-81.82, 41.07, 1.582, -48.4, 40.3, "1738 SE 38TH AVE"],
	[-160.7, 22.28, 1.572, -160.8, 41.6, "1719 SE 38TH AVE"],
	[197.51, -102.34, -1.552, 197.5, -79.2, "1524 SE 41ST AVE"],
	[151.71, -189.74, 3.142, 162.4, -187.6, "4033 SE HAWTHORNE BLVD"],
	[0.45, -107.21, -1.572, -26.8, -107, "3942 SE HAWTHORNE BLVD"],
	[32.76, -183.68, -3.132, 24.6, -163.6, "3945 SE HAWTHORNE BLVD"],
	[125.13, -27.04, -1.562, 93.6, -27.2, "1623 SE 41ST AVE"],
	[23.96, -106.08, -1.572, 30, -92.9, "3961 SE CLAY ST"],
	[128.75, 43.13, -0.002, 160.6, 43.2, "1735 SE 41ST AVE"],
	[-216.04, 12.56, -1.572, -216.1, -16.2, "3735 SE MILL ST"],
	[131.59, -70.07, -1.572, 160.6, -70, "1601 SE 41ST AVE"],
	[-78.04, 22.33, -1.572, -46.6, 14.1, "1719 SE CESAR E CHAVEZ BLVD"],
	[29.39, 16.06, 3.132, 29.4, 15.2, "1721 SE 40TH AVE"],
	[131.35, -8.46, 1.562, 160.6, -8.4, "1633 SE 41ST AVE"],
	[-5.28, 225.96, 0.002, -5.2, 212.8, "2006 SE CESAR E CHAVEZ BLVD"],
	[-112.26, 91.46, -1.572, -119.4, 91.5, "3807-3809 SE STEPHENS ST"],
	[201.24, 64.68, -0.002, 172.7, 64.7, "1802 SE 41ST AVE"],
	[-220.94, 78.69, 3.142, -220.9, 53.6, "3724 SE MILL ST"],
	[-152.03, 153.3, -1.572, -151.8, 133.3, "3774 SE STEPHENS ST"],
	[-115.22, -140.37, -1.572, -119.6, -140.4, "3832 SE HAWTHORNE BLVD"],
	[195.83, 88.26, -1.572, 172.7, 88.2, "1828 SE 41ST AVE"],
	[183.49, -129.15, -0.002, 172.9, -129.2, "4110 SE HAWTHORNE BLVD"],
	[43.47, -76.26, -1.572, 43.2, -81.9, "1603 SE 40TH AVE"],
	[6.42, 189.53, 0.002, 6.4, 200.7, "1934 SE CESAR E CHAVEZ BLVD"],
	[-30.82, -213.71, 0.012, -30.7, -209.7, "1402-1410 SE CESAR E CHAVEZ BLVD"],
	[-179.79, 155.71, 0.012, -179.6, 133.1, "3756 SE STEPHENS ST"],
	[-162.42, -137.18, -1.572, -161.4, -149.5, "3782 SE HAWTHORNE BLVD"],
	[-85.79, 62.84, 3.142, -119.6, 63.1, "1812 SE 38TH AVE"],
	[4.99, -104.5, 3.142, 27.4, -90.6, "3942 SE HAWTHORNE BLVD"],
	[-49.31, -122.48, 1.572, -45.4, -119.4, "3862 SE HAWTHORNE BLVD"],
	[121.48, -37.52, -0.002, 93.6, -37.7, "1624 SE 40TH AVE"],
	[13.33, -170.72, 1.562, 13, -163.5, "3929-3931 SE HAWTHORNE BLVD"],
	[55.19, 150.33, -0.002, 80.4, 150.5, "1844 SE CESAR E CHAVEZ BLVD"],
	[-97.8, -100.56, -1.572, -119.8, -100.7, "1534 SE 38TH AVE"],
	[-79.03, -72.42, -1.572, -47.4, -62.6, "1605 SE CESAR E CHAVEZ BLVD"],
	[140.38, -172.99, 0.002, 140.4, -167, "4031 SE HAWTHORNE BLVD"],
	[202.56, -97.51, 3.122, 202.6, -79.2, "1534 SE 41ST AVE"],
	[38.57, -1.9, -1.582, 37.7, -1.9, "1649 SE 40TH AVE"],
	[53.71, 169.09, 1.572, 80.3, 169.2, "1929 SE 40TH AVE"],
	[12.88, 175.11, -0.002, 12.8, 200.7, "3929 SE HARRISON ST"],
	[-178.64, -135.63, -0.032, -183, -149.8, "3764-3768 SE HAWTHORNE BLVD"],
	[211.1, 105.71, 1.562, 238.4, 105.9, "1839 SE 42ND AVE"],
	[-198.98, 91.67, -0.012, -199.3, 120.7, "3735 SE STEPHENS ST"],
	[84.52, -205.84, -1.572, 68.3, -205.9, "4005 SE HAWTHORNE BLVD"],
	[-169.6, 166.38, 3.142, -169.3, 133.2, "3753 SE HARRISON ST"],
	[-101.72, 166.89, 3.142, -119.2, 166.9, "3811 SE HARRISON ST"],
	[-164.68, 70.86, -0.002, -164.6, 53.8, "1809 SE 38TH AVE"],
	[-82.48, -54.97, -1.572, -82.5, -28.6, "3829 SE MARKET ST"],
	[-17.48, -126.75, -0.002, -27.1, -126.4, "3902 SE HAWTHORNE BLVD"],
	[-164.82, 82.98, -1.572, -164.7, 53.8, "1817 SE 38TH AVE"],
	[-93, -7.54, -3.132, -93, -16.4, "1702-1704 SE 38TH AVE"],
	[131.11, 18.36, 1.562, 160.6, 18.4, "1721 SE 41ST AVE"],
	[-180.53, 9.91, 0.012, -180.6, -16.3, "3754 SE MARKET ST"],
	[121.26, 105.92, 3.132, 92.8, 105.8, "1848 SE 40TH AVE"],
	[197.6, 14.9, -1.562, 172.8, 14.9, "1718 SE 41ST AVE"],
	[123.79, 41.38, 1.572, 93.2, 41.2, "1734 SE 40TH AVE"],
	[-81.36, 81.37, -1.562, -113.9, 81.6, "1821 SE CESAR E CHAVEZ BLVD"],
	[-69.84, -6.14, -3.112, -69.8, -16.4, "1705 SE CESAR E CHAVEZ BLVD"],
	[198.33, -36.03, -1.572, 172.8, -36, "1620 SE 41ST AVE"],
	[46.65, -71.81, -1.742, 46.1, -82, "1615 SE 40TH AVE"],
	[95.87, -209.74, -0.002, 68.3, -209.8, "4020 SE MADISON ST"],
	[129.62, -191.68, 3.142, 113.7, -162.9, "4029 SE HAWTHORNE BLVD"],
	[204.73, 75.2, -1.572, 172.7, 75.2, "1811 SE 42ND AVE"],
	[49.99, -188.43, 3.122, 56, -188.4, "3953-3959 SE HAWTHORNE BLVD"],
	[-181.02, 82.12, -1.572, -180.9, 53.7, "3750 SE MILL ST"],
	[-142.81, -52.78, 1.582, -132.2, -52.7, "1627 SE 38TH AVE"],
	[62.6, 55.36, -1.572, 80.9, 55.5, "1733 SE 40TH AVE"],
	[-214.4, 86.88, 0.012, -214.3, 53.6, "3724 SE MILL ST"],
	[28.03, 175.64, -0.002, 27.9, 200.8, "3937 SE HARRISON ST"],
	[208.21, 65.2, 0.012, 238.7, 65.4, "1805 SE 42ND AVE"],
	[-169.75, 9.9, -0.002, -169.8, -16.3, "3754 SE MARKET ST"],
	[-90.18, -68.68, 1.562, -119.9, -68.8, "1614 SE 38TH AVE"],
	[211.53, -89.77, 1.562, 211.5, -79.2, "1535 SE 42ND AVE"],
	[48.96, 18.07, 1.562, 81.1, 18.3, "1721 SE 40TH AVE"],
	[7.44, 166.3, -3.132, -22.6, 166.8, "1924 SE CESAR E CHAVEZ BLVD"],
	[120.42, 12.81, 3.142, 93.3, 12.7, "1714 SE 40TH AVE"],
	[121.77, 104.19, -0.002, 92.8, 104, "1828 SE 40TH AVE"],
	[-69.46, 166.58, 3.142, -43.7, 166.1, "3829 SE HARRISON ST"],
	[-73.61, 59.27, 1.582, -45.2, 58.6, "1801 SE CESAR E CHAVEZ BLVD"],
	[198.41, -49.52, -1.572, 198.4, -67, "1610 SE 41ST AVE"],
	[76.79, -134.82, 1.562, 81.6, -134.8, "3962-3966 SE HAWTHORNE BLVD"],
	[80.36, -195.54, 3.142, 68.2, -193.6, "4005 SE HAWTHORNE BLVD"],
	[-139.97, 171.29, 1.572, -131.4, 171.3, "1923 SE 38TH AVE"],
	[204.46, 10.03, 1.592, 172.8, 10, "1708 SE 41ST AVE"],
	[0.51, 74.48, -1.562, -24.5, 75, "1810 SE CESAR E CHAVEZ BLVD"],
	[98.66, -203.04, -3.132, 68.3, -203.2, "4019 SE HAWTHORNE BLVD"],
	[38.27, -133.23, 3.132, 26.4, -149.2, "3950 SE HAWTHORNE BLVD"],
	[-198.86, 86.56, 0.002, -198.8, 53.7, "3742 SE MILL ST"],
	[113.11, -113.32, -1.572, 93.9, -113.3, "SE PORTLAND FMA 09"],
	[204.37, 88.3, -1.572, 172.7, 88.3, "1821 SE 42ND AVE"],
	[45.43, -43.62, -1.572, 79.4, -43.4, "1625 SE 40TH AVE"],
	[-55.81, -239.46, 3.142, -55.8, -240.4, "3805 SE HAWTHORNE BLVD"],
	[58.28, 53.9, 1.572, 80.9, 54, "1733 SE 40TH AVE"],
]


var violations: Array[Dictionary] = []     # at fault, oldest first
var observations: Array[Dictionary] = []   # same shape, not the player's fault
var total_liability_usd: int = 0
var civilians_injured: int = 0             # at fault
var safety_status: String = "CLEAR"

var world_data: WorldData = null
var tactical_tools: Node = null
var boec_radio: Node = null
var debrief: Node = null
var fire_engine: Node = null
var world_fx: Node = null
var multimesh_world: Node = null
var crash_physics: Node = null             # VehicleCrashPhysics; the one TacticalToolsController knows is used when unset

## {"id", "pos", "yaw", "valve", "addr", "core", "state", "player_fault", "fx"}; the id is the index
var _meters: Array[Dictionary] = []
var _grid: Dictionary = {}                 # Vector2i -> Array of ids
var _active_ids: Array[int] = []           # every meter that is not intact
var _batch: MultiMeshInstance3D = null     # NW Natural gas meter body (opaque)
var _batch_glass: MultiMeshInstance3D = null  # NW Natural gas meter clear index dome (translucent)
var _pge_batch: MultiMeshInstance3D = null    # PGE ring-style meter socket + chassis (opaque)
var _pge_batch_glass: MultiMeshInstance3D = null  # PGE protruding clear glass meter dome (translucent)
var _pge_positions: Array[Dictionary] = []    # {"pos", "yaw"} for every PGE electric meter
var _batch_at: Vector3 = Vector3.INF
var _solids: StaticBody3D = null
var _solid_shapes: Dictionary = {}         # id -> CollisionShape3D
var _hidden_core: Dictionary = {}          # id -> [MultiMesh, index, transform to restore]

var _clock: float = 0.0
var _poll: float = 0.0
var _incident_from: int = 0                # index in `violations` where the running incident starts
var _ui: CanvasLayer = null
var _banner: PanelContainer = null
var _banner_title: Label = null
var _banner_detail: Label = null
var _banner_left: float = 0.0
var _banner_rank: int = -1
var _report_root: Control = null
var _report_center: CenterContainer = null
var _report_card: PanelContainer = null
var _open: bool = false
var _open_for: float = 0.0
var _timeline: ScrollContainer = null
var _restore_capture: bool = false
var _badge: PanelContainer = null
var _badge_label: Label = null
var _record_root: Control = null
var _record_card: PanelContainer = null
var _record_scroll: ScrollContainer = null
var _record_clear: Button = null
var _record_buttons: Array[Array] = []     # [Button, Callable]: clicks are matched in _input(), ahead of main.gd's mouse capture
var _record_open: bool = false
var _record_recapture: bool = false
var _clear_armed: float = 0.0
var _cleared_mine: Array[Dictionary] = []  # of the running incident: cleared from the record, still scored at its end

var _hiss_wav: AudioStreamWAV = null
var _boom_wav: AudioStreamWAV = null
var _puff_tex: GradientTexture2D = null
var _shimmer_mat: ShaderMaterial = null

# Blue Card / NFPA 1500 Tactical Accountability: 2-In/2-Out, Collapse Zone & PAR Log (lazy siblings, NEVER auto-pops modals)
var _crewmates_ref: Node = null
var _victim_rescue_ref: Node = null
var _cmd_orders_ref: Node = null
var _roof_sounding_ref: Node = null
var _player_ref: Node3D = null
var _two_in_two_out: Dictionary = {
	"interior_active": false,
	"interior_count": 0,
	"standby_rit_count": 0,
	"standby_rit_ready": false,
	"known_rescue_exception": false,
	"compliant": true,
	"status_label": "EXTERIOR STANDBY",
	"reason": "",
}
var _last_2in2out_alert_sec: float = -999.0
var _last_2in2out_rescue_sec: float = -999.0
var _last_2in2out_state_key: String = ""
var _last_collapse_warn_sec: float = -999.0
var _par_log: Array[Dictionary] = []
var _par_emergency_count: int = 0


# =============================================================================
# SETUP
# =============================================================================

## Everything after `tools` is optional. `mm_world` lets a ruptured core meter disappear from MultiMeshWorldBuilder's batch.
func setup(wd: WorldData, tools: Node = null, radio: Node = null, debrief_card: Node = null, fire_eng: Node = null,
		world_fires: Node = null, mm_world: Node = null, crash_phys: Node = null) -> void:
	world_data = wd
	tactical_tools = tools
	boec_radio = radio
	debrief = debrief_card
	fire_engine = fire_eng
	world_fx = world_fires
	multimesh_world = mm_world
	if crash_phys != null:
		set_crash_physics(crash_phys)
	if tactical_tools != null and tactical_tools.has_signal("dynamic_gas_leak_secured"):
		if not tactical_tools.is_connected("dynamic_gas_leak_secured", _on_leak_secured):
			tactical_tools.connect("dynamic_gas_leak_secured", _on_leak_secured)
	if debrief != null and debrief.has_signal("incident_started") and not debrief.is_connected("incident_started", _on_incident_started):
		debrief.connect("incident_started", _on_incident_started)
	if _meters.is_empty():
		_place_meters()
	if _ui == null:
		_build_ui()
	if _hiss_wav == null:
		_bake_audio()
	_push_summary()


## Burning wrecks then light leaking gas near them, and every collision of Engine 9 goes on the service record.
func set_crash_physics(cp: Node) -> void:
	crash_physics = cp
	if cp == null:
		return
	if cp.has_signal("vehicle_collision_reported") and not cp.is_connected("vehicle_collision_reported", _on_vehicle_collision):
		cp.connect("vehicle_collision_reported", _on_vehicle_collision)
	var rig := _rig()
	if rig != null and rig.has_signal("apparatus_crash_damaged") and not rig.is_connected("apparatus_crash_damaged", report_apparatus_damage):
		rig.connect("apparatus_crash_damaged", report_apparatus_damage)


func _rig() -> Node:
	var e: Variant = crash_physics.get("engine9") if is_instance_valid(crash_physics) else null
	return e as Node if is_instance_valid(e) else null


func _rig_is_driven() -> bool:
	var rig := _rig()
	return rig != null and bool(rig.get("is_driven"))


func _place_meters() -> void:
	for table: Array in [NEW_METERS, CORE_METERS]:
		for row: Array in table:
			var id := _meters.size()
			var p := Vector3(float(row[0]), 0.0, float(row[1]))
			p.y = _ground(p.x, p.z) + METER_CENTER_Y
			var v := Vector3(float(row[3]), 0.0, float(row[4]))
			v.y = _ground(v.x, v.z)
			_meters.append({
				"id": id, "pos": p, "yaw": float(row[2]), "valve": v, "addr": clean_address(str(row[5])), "core": table == CORE_METERS,
				"state": MeterState.INTACT, "player_fault": false, "fx": null,
			})
			var cell := Vector2i(floori(p.x / GRID_M), floori(p.z / GRID_M))
			if not _grid.has(cell):
				_grid[cell] = []
			_grid[cell].append(id)

	# One batch per surface (body + translucent dome) for the whole city, refilled with the meters around the camera. Left
	# as a single 2 km wide MultiMesh it could not be distance-culled at all: visibility ranges measure to the middle of the batch.
	var sculpted := _load_utility_meshes()
	_batch = _make_batch("NWNaturalMeters_Body", sculpted.get("NW_Natural_Gas_Meter"))
	_batch_glass = _make_batch("NWNaturalMeters_Dome", sculpted.get("NW_Gas_GlassDome"))
	_pge_batch = _make_batch("PGEElectricMeters_Body", sculpted.get("PGE_Electric_Meter_Set"))
	_pge_batch_glass = _make_batch("PGEElectricMeters_Dome", sculpted.get("PGE_Electric_GlassDome"))

	# PGE electric meters: mount one per gas meter, offset along the wall per Oregon electrical separation code, grounded
	# at the same siding height. Alternating sides avoids bunching at addresses with neighbouring gas meters.
	_pge_positions.clear()
	for i in range(_meters.size()):
		var m := _meters[i]
		var side := 1.0 if (i % 2 == 0) else -1.0
		var along := Basis(Vector3.UP, float(m["yaw"])) * Vector3(side * PGE_WALL_OFFSET_M, 0.0, 0.0)
		var ppos: Vector3 = (m["pos"] as Vector3) + along
		ppos.y = _ground(ppos.x, ppos.z)
		_pge_positions.append({"pos": ppos, "yaw": float(m["yaw"])})

	_solids = StaticBody3D.new()
	_solids.name = "NWNaturalMeterSolids"
	_solids.collision_layer = 16
	_solids.collision_mask = 0
	var box := BoxShape3D.new()
	box.size = Vector3(0.52, 0.90, 0.26)
	for i in range(NEW_METERS.size()):
		var cs := CollisionShape3D.new()
		cs.shape = box
		cs.transform = _meter_xf(_meters[i]) * Transform3D(Basis.IDENTITY, Vector3(0.0, -0.10, 0.13))
		_solids.add_child(cs)
		_solid_shapes[i] = cs
	add_child(_solids)


## Loads sculpted NW Natural and PGE meter meshes from the v15J museum-grade GLB and returns them by name. The instantiated
## scene is freed right after the ArrayMesh resources are captured, so no temporary Node3D RIDs leak.
func _load_utility_meshes() -> Dictionary:
	var out := {}
	if not ResourceLoader.exists(UTILITY_METER_GLB):
		push_warning("safety_accountability_system: missing %s — falling back to procedural meter mesh" % UTILITY_METER_GLB)
		out["NW_Natural_Gas_Meter"] = _meter_mesh()
		return out
	var scene: PackedScene = load(UTILITY_METER_GLB) as PackedScene
	if scene == null:
		out["NW_Natural_Gas_Meter"] = _meter_mesh()
		return out
	var root: Node = scene.instantiate()
	for part: String in ["NW_Natural_Gas_Meter", "NW_Gas_GlassDome", "PGE_Electric_Meter_Set", "PGE_Electric_GlassDome"]:
		var node := root.find_child(part, true, false) as MeshInstance3D
		if node != null and node.mesh != null:
			out[part] = node.mesh
	root.free()
	if not out.has("NW_Natural_Gas_Meter"):
		out["NW_Natural_Gas_Meter"] = _meter_mesh()
	return out


func _make_batch(nm: String, mesh: Mesh) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = mesh
	mm.instance_count = METER_BATCH_MAX
	mm.visible_instance_count = 0
	var mmi := MultiMeshInstance3D.new()
	mmi.name = nm
	mmi.multimesh = mm
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visible = false
	add_child(mmi)
	return mmi


func _ground(x: float, z: float) -> float:
	return world_data.sample_height(x, z) if world_data != null else 48.6


## Release the cached batch nodes when the system leaves the tree so ZERO MultiMesh / MultiMeshInstance3D RIDs leak at exit.
## Godot frees direct children automatically, but queue_free() is still explicit and lets references drop here.
func _exit_tree() -> void:
	for b: MultiMeshInstance3D in [_batch, _batch_glass, _pge_batch, _pge_batch_glass]:
		if is_instance_valid(b):
			b.queue_free()
	_batch = null
	_batch_glass = null
	_pge_batch = null
	_pge_batch_glass = null


static func _meter_xf(m: Dictionary) -> Transform3D:
	return Transform3D(Basis(Vector3.UP, float(m["yaw"])), m["pos"])


## Draw transform for the sculpted GLB mesh, whose geometry has min_y = 0 at the base. Shifts the origin down from the
## rupture-physics centre (0.55 m above grade) so the mesh's base sits cleanly on the ground.
static func _meter_draw_xf(m: Dictionary) -> Transform3D:
	var p: Vector3 = m["pos"]
	return Transform3D(Basis(Vector3.UP, float(m["yaw"])), Vector3(p.x, p.y - METER_CENTER_Y, p.z))


## Meters drawn by this system. get_all_meter_count() adds the ones MultiMeshWorldBuilder draws.
func get_placed_meter_count() -> int:
	return NEW_METERS.size()


func get_all_meter_count() -> int:
	return _meters.size()


func get_meter(meter_id: int) -> Dictionary:
	return _meters[meter_id].duplicate() if meter_id >= 0 and meter_id < _meters.size() else {}


## Ids of meters that are leaking or burning right now.
func get_open_leak_ids() -> Array[int]:
	var out: Array[int] = []
	for id in _active_ids:
		if _meters[id]["state"] in [MeterState.LEAKING, MeterState.BURNING]:
			out.append(id)
	return out


# =============================================================================
# FRAME LOOP
# =============================================================================

func _process(delta: float) -> void:
	_clock += delta
	if _open:
		_open_for += delta
	if _clear_armed > 0.0:
		_clear_armed -= delta
		if _clear_armed <= 0.0 and is_instance_valid(_record_clear):
			_record_clear.text = "Clear Shift Record"
	if _banner_left > 0.0:
		_banner_left -= delta
		_banner.modulate.a = clampf(_banner_left / BANNER_FADE_SEC, 0.0, 1.0)
		if _banner_left <= 0.0:
			_hide_banner()
	_poll += delta
	if _poll >= POLL_SEC:
		_poll = 0.0
		_poll_ignition()
		_poll_tactical_safety()
		_refresh_badge()
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	if cam != null:
		refresh_meter_batch(cam.global_position)


## Refills the batches when `eye` has moved far enough. Returns how many NW Natural gas meters are drawn. PGE electric
## meters are refilled on the same cadence so they always match what the player can see.
func refresh_meter_batch(eye: Vector3) -> int:
	if _batch == null:
		return 0
	if eye.distance_squared_to(_batch_at) < METER_BATCH_STEP_M * METER_BATCH_STEP_M:
		return _batch.multimesh.visible_instance_count
	_batch_at = eye
	var n := 0
	var box := AABB()
	for i in range(NEW_METERS.size()):
		var m := _meters[i]
		var p: Vector3 = m["pos"]
		if m["state"] != MeterState.INTACT or p.distance_squared_to(eye) > METER_VIEW_M * METER_VIEW_M or n >= METER_BATCH_MAX:
			continue
		var xf := _meter_draw_xf(m)
		_batch.multimesh.set_instance_transform(n, xf)
		if _batch_glass != null:
			_batch_glass.multimesh.set_instance_transform(n, xf)
		var own := AABB(p - Vector3.ONE, Vector3.ONE * 2.0)
		box = own if n == 0 else box.merge(own)
		n += 1
	_batch.multimesh.visible_instance_count = n
	_batch.visible = n > 0
	if _batch_glass != null:
		_batch_glass.multimesh.visible_instance_count = n
		_batch_glass.visible = n > 0
	if n > 0:
		_batch.custom_aabb = box
		if _batch_glass != null:
			_batch_glass.custom_aabb = box
	_refresh_pge_batch(eye)
	return n


## Same distance-culled batch pattern as the gas meters: pick up to METER_BATCH_MAX PGE electric meters within METER_VIEW_M
## of the camera and drive the two PGE MultiMeshInstance3D surfaces from the same list so the body + glass dome stay aligned.
func _refresh_pge_batch(eye: Vector3) -> void:
	if _pge_batch == null:
		return
	var pn := 0
	var pbox := AABB()
	for i in range(_pge_positions.size()):
		if pn >= METER_BATCH_MAX:
			break
		var pp: Dictionary = _pge_positions[i]
		var ppos: Vector3 = pp["pos"]
		if ppos.distance_squared_to(eye) > METER_VIEW_M * METER_VIEW_M:
			continue
		var pxf := Transform3D(Basis(Vector3.UP, float(pp["yaw"])), ppos)
		_pge_batch.multimesh.set_instance_transform(pn, pxf)
		if _pge_batch_glass != null:
			_pge_batch_glass.multimesh.set_instance_transform(pn, pxf)
		var pown := AABB(ppos + Vector3(-1.0, 0.0, -1.0), Vector3(2.0, 2.4, 2.0))
		pbox = pown if pn == 0 else pbox.merge(pown)
		pn += 1
	_pge_batch.multimesh.visible_instance_count = pn
	_pge_batch.visible = pn > 0
	if _pge_batch_glass != null:
		_pge_batch_glass.multimesh.visible_instance_count = pn
		_pge_batch_glass.visible = pn > 0
	if pn > 0:
		_pge_batch.custom_aabb = pbox
		if _pge_batch_glass != null:
			_pge_batch_glass.custom_aabb = pbox


## Burning rooms, wrecks and world fires light any gas they can reach. Nothing runs while no meter is leaking.
func _poll_ignition() -> void:
	var leaking := false
	for id in _active_ids:
		leaking = leaking or _meters[id]["state"] == MeterState.LEAKING
	if not leaking:
		return
	if is_instance_valid(fire_engine) and fire_engine.has_method("get_active_compartment_info"):
		var room: Dictionary = fire_engine.call("get_active_compartment_info")
		if bool(room.get("active", false)) and not bool(room.get("extinguished", false)):
			var half: Vector2 = room.get("half", Vector2.ONE)
			check_ignition_sources((room["frame"] as Transform3D).origin, maxf(half.x, half.y))
	if is_instance_valid(world_fx) and world_fx.has_method("get_world_fires"):
		for f: Dictionary in world_fx.call("get_world_fires"):
			check_ignition_sources(f["pos"], 1.0)
	var wrecks: Variant = crash_physics
	if not is_instance_valid(wrecks) and is_instance_valid(tactical_tools):
		wrecks = tactical_tools.get("crash_physics")
	if is_instance_valid(wrecks) and wrecks.has_method("get_vehicle_fires"):
		for f: Dictionary in wrecks.call("get_vehicle_fires"):
			if float(f.get("intensity", 1.0)) > 0.05:
				check_ignition_sources(f["pos"], 1.0)
	for id in _active_ids.duplicate():
		if _meters[id]["state"] == MeterState.BURNING:
			check_ignition_sources(_meters[id]["pos"], 1.0)


# =============================================================================
# GAS METERS: RUPTURE, IGNITION, SHUTOFF
# =============================================================================

func _nearest_intact(from: Vector3, to: Vector3, radius: float) -> int:
	var a := Vector2(from.x, from.z)
	var b := Vector2(to.x, to.z)
	var lo := a.min(b) - Vector2.ONE * radius
	var hi := a.max(b) + Vector2.ONE * radius
	var best := -1
	var best_d := radius
	for cx in range(floori(lo.x / GRID_M), floori(hi.x / GRID_M) + 1):
		for cz in range(floori(lo.y / GRID_M), floori(hi.y / GRID_M) + 1):
			for id: int in _grid.get(Vector2i(cx, cz), []):
				var m := _meters[id]
				var p: Vector3 = m["pos"]
				if m["state"] != MeterState.INTACT or absf(p.y - from.y) > 4.0:
					continue
				var q := Vector2(p.x, p.z)
				var d := q.distance_to(Geometry2D.get_closest_point_to_segment(q, a, b))
				if d <= best_d:
					best = id
					best_d = d
	return best


## Something hit the wall or the meter at `pos` with this speed. Returns {"ruptured", "meter_id", "pos", "addr"}.
## Below a 1 m radius the blow must also land at meter height and on the outside of its wall.
func rupture_gas_meter_near(pos: Vector3, speed_mps: float, caused_by_player: bool = true, radius_m: float = IMPACT_RADIUS_M) -> Dictionary:
	if absf(speed_mps) < IMPACT_MIN_MPS:
		return _no_rupture()
	var id := _nearest_intact(pos, pos, radius_m)
	if id >= 0 and radius_m < 1.0:
		var at := _meter_xf(_meters[id]).affine_inverse() * pos
		if absf(at.y) > 0.9 or at.z < -0.08:
			return _no_rupture()
	return _rupture(id, caused_by_player)


## Call every frame for a moving vehicle. `forward` (any length) makes Engine 9's whole 9.1 m hull count, not just its middle.
func check_vehicle_meter_impact(veh_pos: Vector3, speed_mps: float, is_engine9: bool, forward: Vector3 = Vector3.ZERO) -> Dictionary:
	if absf(speed_mps) < IMPACT_MIN_MPS:
		return _no_rupture()
	var reach := Vector3.ZERO
	var flat := Vector3(forward.x, 0.0, forward.z)
	if is_engine9 and flat.length_squared() > 0.0001:
		reach = flat.normalized() * Engine9Controller.HULL_HALF_LEN
	return _rupture(_nearest_intact(veh_pos - reach, veh_pos + reach, IMPACT_RADIUS_M), is_engine9)


## For WorldDestructionAndFire.street_prop_destroyed. A smashed core gas meter ruptures. Anything with a price here, or
## worth $1,000 or more, is billed; bins, cones and shrubs are not worth a citation.
func on_street_prop_destroyed(kind: String, pos: Vector3, cost_usd: int, caused_by_player: bool = true) -> void:
	if kind == "gas_meter":
		_rupture(_nearest_intact(pos, pos, 0.40), caused_by_player)
	elif caused_by_player and kind != "electric_meter" and (PROPERTY_COSTS.has(kind) or cost_usd >= PROPERTY_MIN_USD):
		report_property_damage(kind, pos, 0 if PROPERTY_COSTS.has(kind) else cost_usd)


static func _no_rupture() -> Dictionary:
	return {"ruptured": false, "meter_id": -1, "pos": Vector3.ZERO, "addr": ""}


func _rupture(id: int, caused_by_player: bool) -> Dictionary:
	if id < 0:
		return _no_rupture()
	var m := _meters[id]
	var p: Vector3 = m["pos"]
	m["state"] = MeterState.LEAKING
	m["player_fault"] = caused_by_player
	_active_ids.append(id)
	if m["core"]:
		_hide_core_meter(id)
	else:
		(_solid_shapes[id] as CollisionShape3D).set_deferred("disabled", true)
	_batch_at = Vector3.INF
	_spawn_leak_fx(m)
	if tactical_tools != null and tactical_tools.has_method("register_dynamic_gas_leak"):
		tactical_tools.call("register_dynamic_gas_leak", id, p, m["addr"], m["valve"])
	gas_meter_ruptured.emit(p, m["addr"], id)
	report_gas_meter_rupture(p, m["addr"], caused_by_player)
	return {"ruptured": true, "meter_id": id, "pos": p, "addr": m["addr"]}


## Open flame, a vehicle fire or grinding sparks at `fire_pos`. Lights every leaking meter within 10 m of its edge and
## returns how many caught. Burning rooms and world fires are checked on their own; call this for sparks.
func check_ignition_sources(fire_pos: Vector3, fire_radius: float = 0.0) -> int:
	var lit := 0
	for id in _active_ids.duplicate():
		var m := _meters[id]
		if m["state"] == MeterState.LEAKING and fire_pos.distance_to(m["pos"]) - maxf(fire_radius, 0.0) <= IGNITION_RADIUS_M:
			_ignite(m)
			lit += 1
	return lit


func _ignite(m: Dictionary) -> void:
	m["state"] = MeterState.BURNING
	var p: Vector3 = m["pos"]
	_spawn_jet_fx(m)
	if tactical_tools != null and tactical_tools.has_method("set_dynamic_gas_leak_burning"):
		tactical_tools.call("set_dynamic_gas_leak_burning", m["id"], true)
	gas_flash_ignition.emit(p, m["addr"], m["id"])
	_file({
		"kind": "gas_ignition", "title": "Natural Gas Flash Ignition", "codes": [CODE_SCENE, CODE_OSHA], "pos": p, "addr": m["addr"],
		"cost_usd": IGNITION_COST_USD, "tier": TIER_LEAVE, "severity": "critical",
		"detail": "Unsecured gas from a ruptured meter ignited into a pressurized jet flame.",
	}, m["player_fault"])
	_radio("Engine 9, Battalion 4 — gas ignition at %s! Do not put the jet out. Protect exposures and close the curb valve!" % m["addr"])


func _on_leak_secured(meter_id: int, _addr: String) -> void:
	if meter_id < 0 or meter_id >= _meters.size():
		return
	var m := _meters[meter_id]
	if not m["state"] in [MeterState.LEAKING, MeterState.BURNING]:
		return
	m["state"] = MeterState.SECURED
	_stop_leak_fx(m)
	gas_meter_secured.emit(m["pos"], m["addr"], meter_id)


## Puts every meter back and stops all gas, leaving the ledger alone. Call it after WorldDestructionAndFire.reset_all().
func clear_scene() -> void:
	for id in _active_ids:
		var m := _meters[id]
		if is_instance_valid(m["fx"]):
			(m["fx"] as Node).queue_free()
		m["fx"] = null
		m["state"] = MeterState.INTACT
		m["player_fault"] = false
		if _solid_shapes.has(id):
			(_solid_shapes[id] as CollisionShape3D).set_deferred("disabled", false)
		if tactical_tools != null and tactical_tools.has_method("clear_dynamic_gas_leak"):
			tactical_tools.call("clear_dynamic_gas_leak", id)
	_active_ids.clear()
	for h: Array in _hidden_core.values():
		(h[0] as MultiMesh).set_instance_transform(int(h[1]), h[2])
	_hidden_core.clear()
	_batch_at = Vector3.INF


## MultiMeshWorldBuilder fills its chunks in record order and CORE_METERS keeps that order, so the index is a count.
func _hide_core_meter(id: int) -> void:
	if not is_instance_valid(multimesh_world):
		return
	var p: Vector3 = _meters[id]["pos"]
	var cell := Vector2i(floori(p.x / CORE_METER_CHUNK_M), floori(p.z / CORE_METER_CHUNK_M))
	var node := multimesh_world.get_node_or_null("MM_NWN_GasMeters_%d_%d" % [cell.x, cell.y]) as MultiMeshInstance3D
	if node == null:
		return
	var at := 0
	for i in range(NEW_METERS.size(), id):
		var q: Vector3 = _meters[i]["pos"]
		if Vector2i(floori(q.x / CORE_METER_CHUNK_M), floori(q.z / CORE_METER_CHUNK_M)) == cell:
			at += 1
	if at >= node.multimesh.instance_count:
		return
	var rest := Transform3D(Basis(Vector3.UP, float(_meters[id]["yaw"]) + PI),      # that model faces the other way
			p - Vector3.UP * (METER_CENTER_Y - 0.02))
	_hidden_core[id] = [node.multimesh, at, rest]
	node.multimesh.set_instance_transform(at, Transform3D(Basis.from_scale(Vector3.ZERO), rest.origin))


# =============================================================================
# LEDGER
# =============================================================================

## `cause` is free text; a word such as "axe", "halligan" or "tool" makes it a tool assault. Returns the filed entry.
func report_civilian_struck(npc_name: String, pos: Vector3, cause: String, speed_mps: float, is_player_fault: bool) -> Dictionary:
	var low := cause.to_lower()
	var by_tool := false
	for w in TOOL_WORDS:
		by_tool = by_tool or w in low
	if _is_duplicate("civilian", pos, 1.5, npc_name):
		return {}
	var speed := absf(speed_mps)
	var who := npc_name if npc_name != "" else "Unidentified civilian"
	var tier := TIER_LEAVE
	if by_tool or speed > TERMINATE_STRIKE_MPS or (is_player_fault and civilians_injured >= 1):
		tier = TIER_TERMINATED
	if is_player_fault:
		civilians_injured += 1
	var addr := _address(pos)
	var entry := _file({
		"kind": "civilian", "subject": npc_name,
		"title": "Negligent Tool Strike on Civilian" if by_tool else "Vehicular Strike on Civilian (Engine 9)" if is_player_fault else "Civilian Struck",
		"codes": [CODE_CIVILIAN, CODE_OSHA] if by_tool else [CODE_DRIVING, CODE_CIVILIAN, CODE_ORS_CARE],
		"pos": pos, "addr": addr, "tier": tier, "severity": "critical",
		"cost_usd": TOOL_ASSAULT_COST_USD if by_tool else _scaled(speed, 2.0, 20.0, 185000, 1250000),
		"detail": "%s injured%s. CRITICAL NFPA 1500 / OSHA CLASS-A VIOLATION." % [who, "" if by_tool else " at %d mph" % _mph(speed)] \
			if is_player_fault else "%s injured. Render ALS aid." % who,
	}, is_player_fault)
	if is_player_fault:
		_radio("Engine 9, Battalion 4 — STOP ALL OPERATIONS IMMEDIATELY! You just struck a civilian at %s! Render immediate ALS aid, hold the scene for PPB Traffic Division and PF&R Safety Officer!" % addr)
	return entry


## Engine 9 into a structure. Other vehicles are not the crew's liability and are ignored.
func report_building_crash(pos: Vector3, speed_mps: float, is_engine9: bool) -> Dictionary:
	var speed := absf(speed_mps)
	var tier := TIER_LEAVE if speed >= LEAVE_CRASH_MPS else TIER_REPRIMAND
	if not is_engine9 or _is_duplicate("building", pos, 12.0, "", tier):
		return {}
	var addr := _address(pos)
	var entry := _file({
		"kind": "building", "title": "Apparatus Collision with Structure", "codes": [CODE_DRIVING, CODE_ORS_CARE, CODE_OSHA],
		"pos": pos, "addr": addr, "tier": tier, "severity": "critical" if tier == TIER_LEAVE else "serious",
		"cost_usd": _scaled(speed, 2.0, 18.0, 35000, 240000), "detail": "Engine 9 struck a building at %d mph." % _mph(speed),
	}, true)
	_radio("Engine 9, Battalion 4 — I have you into a structure at %s. Report crew injuries, occupants and structural status now." % addr)
	return entry


## The first rupture on a shift is a written reprimand, any later one administrative leave.
func report_gas_meter_rupture(pos: Vector3, addr: String, caused_by_player: bool) -> Dictionary:
	if _is_duplicate("gas_rupture", pos, 1.0):
		return {}
	var tier := TIER_REPRIMAND
	for v in violations:
		if v["kind"] == "gas_rupture":
			tier = TIER_LEAVE
	var entry := _file({
		"kind": "gas_rupture", "title": "Hazmat Infrastructure Rupture — NW Natural Gas Meter", "codes": [CODE_SCENE, CODE_OSHA],
		"pos": pos, "addr": addr, "tier": tier, "severity": "critical" if tier == TIER_LEAVE else "serious", "cost_usd": METER_COST_USD,
		"detail": "Evacuate upwind, no ignition sources, close the curb valve.",
	}, caused_by_player)
	_radio("Engine 9, Battalion 4 — ruptured gas meter at %s. Evacuate upwind, eliminate ignition sources, and shut the curb valve!" % addr)
	return entry


## Crossing at 20 mph or less without a collision is how a red light is cleared Code 3, and files nothing.
func report_red_light_violation(intersection_name: String, speed_mps: float, caused_collision: bool) -> Dictionary:
	var speed := absf(speed_mps)
	if speed <= RED_LIGHT_MPS and not caused_collision:
		return {}
	var tier := TIER_LEAVE if caused_collision else TIER_NONE
	if _is_duplicate("red_light", Vector3.ZERO, INF, intersection_name, tier):
		return {}
	return _file({
		"kind": "red_light", "subject": intersection_name,
		"title": "Red-Light Collision" if caused_collision else "Failure to Stop at Red Signal",
		"codes": [CODE_DRIVING, CODE_ORS_CARE], "pos": Vector3.ZERO, "addr": intersection_name, "tier": tier,
		"severity": "critical" if caused_collision else "citation", "cost_usd": 165000 if caused_collision else 440,
		"detail": "Entered on red at %d mph. Code 3 still requires stopping and clearing the intersection." % _mph(speed),
	}, true)


## A cost of 0 or less uses the standard price for `kind`. Discipline starts once the shift's property damage reaches $50,000.
func report_property_damage(kind: String, pos: Vector3, cost_usd: int) -> Dictionary:
	if _is_duplicate("property", pos, 0.5, kind):
		return {}
	var known: Array = PROPERTY_COSTS.get(kind, [2500, "Property Damage — " + kind.replace("_", " ").capitalize()])
	var cost := cost_usd if cost_usd > 0 else int(known[0])
	var total := cost
	for v in violations:
		if v["kind"] == "property":
			total += int(v["cost_usd"])
	return _file({
		"kind": "property", "subject": kind, "title": str(known[1]), "codes": [CODE_DRIVING], "pos": pos, "addr": _address(pos),
		"tier": TIER_REPRIMAND if total >= PROPERTY_REPRIMAND_USD else TIER_NONE, "severity": "citation", "cost_usd": cost,
		"detail": "Municipal property destroyed.",
	}, true)


## For VehicleCrashPhysics.vehicle_collision_reported: Engine 9 against another vehicle, moving or parked.
func _on_vehicle_collision(pos: Vector3, speed_mps: float, stage: int, is_engine9: bool) -> void:
	if is_engine9:
		report_vehicle_collision(pos, speed_mps, stage, _rig_is_driven())


## For the service record only: the grade of a call does not depend on it.
func report_vehicle_collision(pos: Vector3, speed_mps: float, stage: int = 1, is_player_fault: bool = true) -> Dictionary:
	if _is_duplicate("vehicle_collision", pos, 8.0):
		return {}
	var speed := absf(speed_mps)
	return _file({
		"kind": "vehicle_collision", "title": "Vehicle Collision (Engine 9)", "codes": [CODE_DRIVING, CODE_ORS_CARE], "pos": pos,
		"addr": _address(pos), "tier": TIER_NONE, "severity": "critical" if stage >= 3 else ("serious" if stage >= 2 or speed >= LEAVE_CRASH_MPS else "citation"),
		"cost_usd": _scaled(speed, 2.0, 22.0, 4000, 68000), "detail": "Struck another vehicle, closing at %d mph." % _mph(speed), "record_only": true,
	}, is_player_fault)


## For Engine9Controller.apparatus_crash_damaged; see that signal for the keys. Record only, like report_vehicle_collision().
func report_apparatus_damage(info: Dictionary) -> Dictionary:
	var pos: Vector3 = info.get("pos", Vector3.ZERO)
	var stage := int(info.get("stage", 0))
	var pct := float(info.get("damage_pct", 0.0))
	var what := str(info.get("label", ""))
	var worse := bool(info.get("new_stage", false))
	if not worse and _is_duplicate("apparatus_crash", pos, 6.0):
		return {}
	var detail := "Hit %s at %d mph. Engine 9 is %d%% damaged" % [what.to_lower() if what != "" else "an obstacle", roundi(float(info.get("mph", 0.0))), roundi(float(info.get("crash_damage", pct)))]
	if stage > 0:
		detail += ": " + str(info.get("stage_name", "")).to_lower()
	return _file({
		"kind": "apparatus_crash", "title": "Apparatus Totaled — Engine 9" if bool(info.get("totaled", false)) else "Apparatus Damage — Engine 9",
		"codes": [CODE_DRIVING], "pos": pos, "addr": _address(pos), "tier": TIER_NONE,
		"severity": "critical" if stage >= 3 else ("serious" if stage >= 1 or pct >= 10.0 else "citation"),
		"cost_usd": maxi(1000, roundi(pct * 0.01 * APPARATUS_VALUE_USD / 1000.0) * 1000), "detail": detail + ".", "record_only": true,
	}, _rig_is_driven())


func _file(entry: Dictionary, at_fault: bool) -> Dictionary:
	entry["at_sec"] = _clock
	entry["at_fault"] = at_fault
	entry["addr"] = clean_address(str(entry["addr"]))
	if not at_fault:
		entry["tier"] = TIER_NONE
		entry["cost_usd"] = 0
		observations.append(entry)
	else:
		violations.append(entry)
		total_liability_usd += int(entry["cost_usd"])
		safety_status = STATUSES[maxi(STATUSES.find(safety_status), int(entry["tier"]))]
	_push_summary()
	var detail := "%s · %s" % [entry["addr"], entry["detail"]]
	if int(entry["cost_usd"]) > 0:
		detail = detail.trim_suffix(".") + " · Liability %s" % usd(entry["cost_usd"])
	_show_banner(entry["title"], detail, entry["severity"])
	safety_alert.emit(str(entry["title"]), detail, str(entry["severity"]))
	if int(entry["tier"]) >= TIER_LEAVE:
		safety_standdown_triggered.emit(get_safety_summary())       # listeners may note it; nothing opens, nobody is sent home
	_refresh_badge()
	if _record_open:
		_rebuild_record()
	return entry


## The same event again within a moment. A repeat that calls for harsher discipline still counts.
func _is_duplicate(kind: String, pos: Vector3, radius: float, subject: String = "", tier: int = TIER_NONE) -> bool:
	for list: Array[Dictionary] in [violations, observations]:
		for i in range(list.size() - 1, -1, -1):
			var v := list[i]
			if _clock - float(v["at_sec"]) > DUPLICATE_SEC:
				break
			if v["kind"] == kind and str(v.get("subject", "")) == subject and tier <= int(v["tier"]) \
					and (v["pos"] as Vector3).distance_to(pos) <= radius:
				return true
	return false


## Always false: whatever the record says, the crew stays in service, and [R] resets the scene. main.gd asks this before a reset.
## The standing itself is in `safety_status`.
func is_stood_down() -> bool:
	return false


# =============================================================================
# NFPA 1500 / BLUE CARD TACTICAL SAFETY: 2-IN / 2-OUT, 1.5x COLLAPSE ZONE & PAR
# (Strictly non-blocking: toasts, radio callouts & passive [F8] log — NEVER auto-pops modals!)
# =============================================================================

func _resolve_tactical_siblings() -> void:
	var host := get_parent()
	if host == null:
		return
	if not is_instance_valid(_crewmates_ref) or not is_instance_valid(_victim_rescue_ref) \
			or not is_instance_valid(_cmd_orders_ref) or not is_instance_valid(_roof_sounding_ref) or not is_instance_valid(_player_ref):
		for ch in host.get_children():
			if ch == self:
				continue
			if not is_instance_valid(_crewmates_ref) and ch.has_method("get_active_engine9_crew"):
				_crewmates_ref = ch
			elif not is_instance_valid(_victim_rescue_ref) and ch.has_method("get_rescue_status"):
				_victim_rescue_ref = ch
			elif not is_instance_valid(_cmd_orders_ref) and ch.has_method("get_collapse_zone_info"):
				_cmd_orders_ref = ch
			elif not is_instance_valid(_roof_sounding_ref) and ch.has_method("get_structural_integrity_state"):
				_roof_sounding_ref = ch
			elif not is_instance_valid(_player_ref) and ch is Node3D and ch.has_method("get_victim_carry_anchor"):
				_player_ref = ch as Node3D


func _poll_tactical_safety() -> void:
	_resolve_tactical_siblings()
	evaluate_two_in_two_out()
	_poll_collapse_zone_perimeter()


## Pure NFPA 1500 §8.1.9 collapse-zone perimeter calculation (1.5 x effective wall height).
## Adds URM masonry parapet allowance for pre-1935 Portland brick storefronts & weakened wall lean margin.
static func calculate_collapse_zone_m(wall_height_m: float, construction_type: String = "", min_reserve_ratio: float = 1.0) -> float:
	var norm := construction_type.strip_edges().to_upper()
	var is_urm := norm == "URM_BRICK" or "URM" in norm or "MASONRY" in norm
	var eff_h := maxf(wall_height_m, 4.0)
	if is_urm and eff_h < 10.5:
		eff_h += URM_PARAPET_ALLOWANCE_M
	if is_urm and min_reserve_ratio < 0.65:
		eff_h += 0.8
	var cz := snappedf(eff_h * COLLAPSE_ZONE_FACTOR, 0.5)
	return maxf(cz, URM_MIN_COLLAPSE_ZONE_M) if is_urm else cz


func get_two_in_two_out_status() -> Dictionary:
	return _two_in_two_out.duplicate(true)


func get_par_accountability_log() -> Array[Dictionary]:
	return _par_log.duplicate(true)


func record_par_event(reason: String, emergency: bool, completed: bool, companies_accounted: int = 4) -> Dictionary:
	var ev := {
		"at_sec": _clock,
		"reason": reason,
		"emergency": emergency,
		"completed": completed,
		"companies_accounted": companies_accounted,
	}
	_par_log.append(ev)
	if emergency and not completed:
		_par_emergency_count += 1
		_show_banner("EMERGENCY PAR INITIATED", "%s — All companies report accountability!" % reason, "critical")
	par_accountability_logged.emit(ev)
	if _record_open:
		_rebuild_record()
	_push_summary()
	return ev


func get_collapse_zone_status() -> Dictionary:
	_resolve_tactical_siblings()
	var active := false
	var center := Vector3.ZERO
	var wall_h := 8.0
	var ctype := "LEGACY_TIMBER"
	var is_urm := false
	var is_weakened := false
	var stage := 1
	var reserve := 1.0
	var cz_m := calculate_collapse_zone_m(wall_h, ctype, reserve)

	if is_instance_valid(_cmd_orders_ref) and _cmd_orders_ref.has_method("get_collapse_zone_info"):
		var czi: Dictionary = _cmd_orders_ref.call("get_collapse_zone_info")
		center = czi.get("center", Vector3.ZERO) as Vector3
		wall_h = float(czi.get("wall_height_m", czi.get("building_height_m", wall_h)))
		ctype = str(czi.get("construction_type", ctype))
		is_urm = bool(czi.get("is_urm", false))
		is_weakened = bool(czi.get("is_weakened", false))
		stage = int(czi.get("collapse_stage", 1))
		reserve = float(czi.get("min_reserve_ratio", 1.0))
		cz_m = maxf(float(czi.get("collapse_zone_m", 0.0)), calculate_collapse_zone_m(wall_h, ctype, reserve))
		active = bool(czi.get("evacuation_active", false)) or is_weakened or stage >= 2

	if is_instance_valid(_roof_sounding_ref) and _roof_sounding_ref.has_method("get_structural_integrity_state"):
		var rst: Dictionary = _roof_sounding_ref.call("get_structural_integrity_state")
		if bool(rst.get("active", false)):
			ctype = str(rst.get("construction_type", ctype))
			is_urm = ctype == "URM_BRICK"
			wall_h = maxf(float(rst.get("wall_height_m", wall_h)), 4.0)
			stage = maxi(stage, int(rst.get("collapse_stage", 1)))
			reserve = minf(reserve, float(rst.get("min_reserve_ratio", 1.0)))
			is_weakened = is_weakened or stage >= 2 or reserve < 0.65 or bool(rst.get("evacuate_ordered", false))
			cz_m = maxf(cz_m, maxf(float(rst.get("collapse_zone_m", 0.0)), calculate_collapse_zone_m(wall_h, ctype, reserve)))
			active = active or is_weakened

	var p_dist := INF
	var inside := false
	if active and center != Vector3.ZERO and is_instance_valid(_player_ref) and _player_ref.is_inside_tree():
		var pp := _player_ref.global_position
		p_dist = Vector2(pp.x - center.x, pp.z - center.z).length()
		inside = p_dist <= cz_m
	return {
		"active": active,
		"center": center,
		"wall_height_m": snappedf(wall_h, 0.1),
		"collapse_zone_m": snappedf(cz_m, 0.5),
		"construction_type": ctype,
		"is_urm": is_urm,
		"is_weakened": is_weakened,
		"collapse_stage": stage,
		"min_reserve_ratio": snappedf(reserve, 0.02),
		"player_dist_m": snappedf(p_dist, 0.1) if is_finite(p_dist) else -1.0,
		"player_inside_zone": inside,
	}


func _poll_collapse_zone_perimeter() -> void:
	var cz := get_collapse_zone_status()
	if not bool(cz["active"]) or not bool(cz["player_inside_zone"]):
		return
	var stage := int(cz["collapse_stage"])
	var evac_on := is_instance_valid(_cmd_orders_ref) and bool(_cmd_orders_ref.get("_evacuation_active"))
	if not evac_on and stage < 3:
		return
	if _clock - _last_collapse_warn_sec < COLLAPSE_BREACH_COOLDOWN_SEC:
		return
	_last_collapse_warn_sec = _clock
	var cz_m := float(cz["collapse_zone_m"])
	var dist_m := float(cz["player_dist_m"])
	var ctype := str(cz["construction_type"])
	var pos := _player_ref.global_position if is_instance_valid(_player_ref) else Vector3.ZERO
	_file({
		"kind": "collapse_zone",
		"title": "Inside 1.5x Collapse Zone (%s)" % ("URM Masonry" if bool(cz["is_urm"]) else ctype.replace("_", " ").capitalize()),
		"codes": [CODE_COLLAPSE_ZONE, CODE_OSHA],
		"pos": pos,
		"addr": _address(pos),
		"tier": TIER_NONE,
		"severity": "serious",
		"cost_usd": 0,
		"detail": "Personnel %.0f m from weakened structure (1.5x collapse zone = %.0f m). Withdraw outside perimeter!" % [dist_m, cz_m],
		"record_only": true,
	}, false)
	_radio("SAFETY OFFICER — Personnel inside the %.0f m (1.5x wall-height) collapse zone! Withdraw immediately!" % cz_m)
	collapse_zone_breach_detected.emit(dist_m, cz_m, ctype)


## Evaluates live NFPA 1500 / OAR 437-002-0182 2-In / 2-Out IDLH safety awareness, honoring the
## OSHA 29 CFR 1910.134(g)(4) Known-Rescue Exception when trapped victims are confirmed inside!
func evaluate_two_in_two_out() -> Dictionary:
	_resolve_tactical_siblings()
	var interior_active := false
	var interior_count := 0
	var standby_count := 0
	var known_rescue := false
	var player_pos := Vector3.ZERO

	if is_instance_valid(fire_engine) and fire_engine.has_method("get_active_compartment_info"):
		var room: Dictionary = fire_engine.call("get_active_compartment_info")
		if bool(room.get("active", false)) and not bool(room.get("extinguished", false)):
			if is_instance_valid(_player_ref) and _player_ref.is_inside_tree() and not _rig_is_driven():
				player_pos = _player_ref.global_position
				var in_smoke := fire_engine.has_method("is_pos_in_smoke") and bool(fire_engine.call("is_pos_in_smoke", player_pos))
				var in_box := false
				if room.has("frame") and room.has("half"):
					var local_p: Vector3 = (room["frame"] as Transform3D).affine_inverse() * player_pos
					var half: Vector2 = room["half"]
					in_box = absf(local_p.x) <= half.x + 0.35 and absf(local_p.z) <= half.y + 0.35 and absf(local_p.y) <= 4.0
				if in_smoke or in_box:
					interior_active = true
					interior_count = 1
			if interior_active:
				if is_instance_valid(_crewmates_ref):
					if bool(_crewmates_ref.get("backup_ff_active")):
						interior_count += 1
					if _crewmates_ref.has_method("get_active_engine9_crew"):
						for cm: Variant in _crewmates_ref.call("get_active_engine9_crew"):
							if cm == null:
								continue
							if bool(cm.get("backup_active")):
								continue
							var st_i: int = int(cm.get("state"))
							if st_i != 1: # Not SEATED in cab
								var role_s := str(cm.get("role"))
								# Exterior officer, hydrant, nozzle outside IDLH count as 2-Out standby; driver counts if not solo-pumping
								if role_s != "driver":
									standby_count += 1
				if is_instance_valid(_cmd_orders_ref) and bool(_cmd_orders_ref.get("_ric_deployed")):
					standby_count += 2
				if is_instance_valid(_victim_rescue_ref) and _victim_rescue_ref.has_method("get_rescue_status"):
					var rs: Dictionary = _victim_rescue_ref.call("get_rescue_status")
					known_rescue = int(rs.get("total", 0)) > int(rs.get("rescued", 0))

	var compliant := true
	var label := "EXTERIOR STANDBY"
	var reason := ""
	if interior_active:
		if standby_count >= 2:
			label = "2-IN/2-OUT OK" if interior_count >= 2 else "SOLO ENTRY (2-OUT OK)"
			reason = "IDLH entry with %d-Out standby RIT on scene." % standby_count
		elif known_rescue:
			label = "KNOWN RESCUE EX."
			reason = "2-IN / 2-OUT KNOWN-RESCUE EXCEPTION: Interior entry authorized for trapped civilian(s) — notifying Command to stage standby RIT!"
			if _clock - _last_2in2out_rescue_sec >= TWO_IN_TWO_OUT_COOLDOWN_SEC:
				_last_2in2out_rescue_sec = _clock
				report_two_in_two_out_violation(player_pos, interior_count, standby_count, true)
		else:
			compliant = false
			label = "NO 2-OUT RIT!"
			reason = "2-IN / 2-OUT VIOLATION: Interior IDLH entry without standby 2-Out RIT (no active known rescue) — stage RIT [R] or request 2nd Alarm!"
			if _clock - _last_2in2out_alert_sec >= TWO_IN_TWO_OUT_COOLDOWN_SEC:
				_last_2in2out_alert_sec = _clock
				report_two_in_two_out_violation(player_pos, interior_count, standby_count, false)

	_two_in_two_out = {
		"interior_active": interior_active,
		"interior_count": interior_count,
		"standby_rit_count": standby_count,
		"standby_rit_ready": standby_count >= 2,
		"known_rescue_exception": known_rescue,
		"compliant": compliant,
		"status_label": label,
		"reason": reason,
	}
	var state_key := "%s|%s|%d|%d" % [label, str(compliant), interior_count, standby_count]
	if state_key != _last_2in2out_state_key:
		_last_2in2out_state_key = state_key
		two_in_two_out_changed.emit(_two_in_two_out.duplicate(true))
	return _two_in_two_out


## Logs either a non-fault OSHA 1910.134(g)(4) Known-Rescue Exception advisory OR a serious 2-In / 2-Out
## safety citation (strictly non-blocking: toast + radio + Service Record — NEVER opens a modal).
func report_two_in_two_out_violation(pos: Vector3, interior_count: int, standby_count: int, known_rescue: bool = false) -> Dictionary:
	var addr := _address(pos)
	if known_rescue:
		var obs := _file({
			"kind": "two_in_two_out_rescue_exception",
			"title": "2-In / 2-Out Exception — Known Life-Safety Rescue",
			"codes": [CODE_2IN_2OUT],
			"pos": pos,
			"addr": addr,
			"tier": TIER_NONE,
			"severity": "citation",
			"cost_usd": 0,
			"detail": "Interior entry (%d-In / %d-Out) authorized under OSHA known-rescue exception. Establish standby RIT immediately." % [interior_count, standby_count],
			"record_only": true,
		}, false)
		_radio("Engine 9, Battalion 4 copies KNOWN-RESCUE EXCEPTION for 2-In / 2-Out at %s — interior entry authorized, staging standby RIT now!" % addr)
		return obs
	var entry := _file({
		"kind": "two_in_two_out",
		"title": "NFPA 1500 Two-In / Two-Out Violation — No Standby RIT",
		"codes": [CODE_2IN_2OUT, CODE_OSHA],
		"pos": pos,
		"addr": addr,
		"tier": TIER_REPRIMAND,
		"severity": "serious",
		"cost_usd": 0,
		"detail": "Interior IDLH entry (%d-In / %d-Out) without 2-Out standby RIT and no known rescue exception. Stage RIT [R] or request 2nd Alarm." % [interior_count, standby_count],
	}, true)
	_radio("SAFETY ALERT — Engine 9 entered IDLH at %s WITHOUT 2-Out standby RIT (no known rescue)! Stage RIT or withdraw until standby is established!" % addr)
	return entry


func get_safety_summary() -> Dictionary:
	var mine: Array[Dictionary] = []
	for v: Dictionary in _cleared_mine + violations.slice(_incident_from):
		if not bool(v.get("record_only", false)):
			mine.append(v)
	var tier := TIER_NONE
	var cost := 0
	for v: Dictionary in mine:
		tier = maxi(tier, int(v["tier"]))
		cost += int(v["cost_usd"])
	return {
		"safety_status": safety_status, "determination": DETERMINATIONS[STATUSES.find(safety_status)],
		"violations": violations.duplicate(true), "total_liability_usd": total_liability_usd, "civilians_injured": civilians_injured,
		"incident_status": STATUSES[tier], "incident_violations": mine.duplicate(true), "incident_liability_usd": cost,
		"open_gas_leaks": get_open_leak_ids().size(),
		"two_in_two_out": _two_in_two_out.duplicate(true),
		"collapse_zone": get_collapse_zone_status(),
		"par_events_count": _par_log.size(),
		"emergency_par_count": _par_emergency_count,
	}


## A new incident starts with a clean sheet. The shift record and its discipline stay. Runs by itself with a debrief card.
func begin_incident() -> void:
	_incident_from = violations.size()
	_cleared_mine.clear()
	_last_2in2out_alert_sec = -999.0
	_last_2in2out_rescue_sec = -999.0
	_last_2in2out_state_key = ""
	_last_collapse_warn_sec = -999.0
	_push_summary()


func _on_incident_started(_call: Dictionary) -> void:
	begin_incident()


func _push_summary() -> void:
	if debrief != null and is_instance_valid(debrief) and debrief.has_method("set_safety_summary"):
		debrief.call("set_safety_summary", get_safety_summary())


## Clean record, intact meters, no gas, no safety UI. An incident that was running under a violation is dropped unscored,
## or wiping the record would earn it the clean-safety bonus.
func reset_shift_record() -> void:
	if not violations.is_empty() and is_instance_valid(debrief) and debrief.has_method("clear_incident"):
		debrief.call("clear_incident")
	violations.clear()
	observations.clear()
	total_liability_usd = 0
	civilians_injured = 0
	safety_status = "CLEAR"
	_incident_from = 0
	_cleared_mine.clear()
	_par_log.clear()
	_par_emergency_count = 0
	_last_2in2out_alert_sec = -999.0
	_last_2in2out_rescue_sec = -999.0
	_last_2in2out_state_key = ""
	_last_collapse_warn_sec = -999.0
	clear_scene()
	_hide_banner()
	_close_report()
	_refresh_badge()
	if _record_open:
		_rebuild_record()
	_push_summary()
	shift_record_reset.emit()


## The button in the service record: empties the ledger and nothing else. The scene, the call and the rig stay as they are, and a
## call in progress is still graded on what happened during it.
func clear_service_record() -> void:
	_cleared_mine.append_array(violations.slice(_incident_from))
	violations.clear()
	observations.clear()
	total_liability_usd = 0
	civilians_injured = 0
	safety_status = "CLEAR"
	_incident_from = 0
	_hide_banner()
	_refresh_badge()
	if _record_open:
		_rebuild_record()
	_push_summary()


func _address(pos: Vector3) -> String:
	return clean_address(world_data.find_nearest_street(pos.x, pos.z)) if world_data != null else "Portland FMA 09"


## "2035 SE CESAR E CHAVEZ BLVD" and "Southeast César E. Chávez Boulevard" both read "... SE Cesar Chavez Blvd".
static func clean_address(raw: String) -> String:
	var s := raw
	for a: String in ACCENTS:
		s = s.replace(a, ACCENTS[a])
	var out := PackedStringArray()
	for w in s.split(" ", false):
		var low := w.to_lower()
		if low in ["e", "e."] and not out.is_empty() and out[-1] == "Cesar":
			continue
		if STREET_WORDS.has(low):
			w = STREET_WORDS[low]
		elif w.length() > 1 and w == w.to_upper() and not UPPER_WORDS.has(w):
			w = w.left(1) + low.substr(1)
		if UPPER_WORDS.has(w) and not out.is_empty() and out[-1] == w:
			continue
		out.append(w)
	return " ".join(out)


## Listeners of safety_alert cover the case without a radio.
func _radio(message: String) -> void:
	if is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
		boec_radio.call("announce_tactical_transmission", "CHIEF_C4", message, "BATTALION 4")


static func _scaled(speed: float, slow: float, fast: float, low: int, high: int) -> int:
	return roundi(lerpf(low, high, clampf((speed - slow) / (fast - slow), 0.0, 1.0)) / 1000.0) * 1000


static func _mph(speed: float) -> int:
	return roundi(speed * 2.23694)


static func usd(amount: int) -> String:
	return IncidentCommandDebrief._usd(amount)


# =============================================================================
# BANNER & INVESTIGATION REPORT
# =============================================================================

## The full-screen investigation report only. main.gd blocks the controls while this is true, so the service record never counts.
func is_open() -> bool:
	return _open


func is_record_open() -> bool:
	return _record_open


func is_banner_visible() -> bool:
	return _banner != null and _banner.visible


func _build_ui() -> void:
	_ui = CanvasLayer.new()
	_ui.name = "SafetyUI"
	_ui.layer = 33                     # above every other card and menu
	add_child(_ui)

	_banner = PanelContainer.new()
	_banner.name = "SafetyToast"
	_banner.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	_banner.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	_banner.offset_left = -14.0 - TOAST_WIDTH
	_banner.offset_right = -14.0
	_banner.offset_top = TOAST_TOP        # under the minimap and its address line
	_banner.custom_minimum_size = Vector2(TOAST_WIDTH, 0)
	_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_banner.visible = false
	_ui.add_child(_banner)
	var vb := VBoxContainer.new()
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_theme_constant_override("separation", 1)
	_banner.add_child(vb)
	_banner_title = _label(vb, "", 13, COL_TEXT)
	_banner_title.clip_text = true
	_banner_title.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_banner_detail = _label(vb, "", 11, COL_DIM)
	_banner_detail.clip_text = true
	_banner_detail.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS

	_badge = PanelContainer.new()
	_badge.name = "RecordBadge"
	_badge.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_badge.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	_badge.grow_vertical = Control.GROW_DIRECTION_BEGIN
	_badge.offset_left = -12.0
	_badge.offset_right = -12.0
	_badge.offset_top = -12.0
	_badge.offset_bottom = -12.0
	_badge.mouse_filter = Control.MOUSE_FILTER_IGNORE    # _input() tests clicks on it against its rectangle
	_badge.visible = false
	_ui.add_child(_badge)
	_badge_label = _label(_badge, "", 11, COL_TEXT)

	_record_root = Control.new()
	_record_root.name = "ServiceRecord"
	_record_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_record_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_record_root.visible = false
	_ui.add_child(_record_root)

	_report_root = Control.new()
	_report_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_report_root.visible = false
	_ui.add_child(_report_root)
	var backdrop := ColorRect.new()
	backdrop.color = Color(0.02, 0.01, 0.015, 0.74)
	backdrop.set_anchors_preset(Control.PRESET_FULL_RECT)
	_report_root.add_child(backdrop)
	_report_center = CenterContainer.new()
	_report_center.set_anchors_preset(Control.PRESET_FULL_RECT)
	_report_center.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_report_root.add_child(_report_center)


func _show_banner(title: String, detail: String, severity: String) -> void:
	var rank := SEVERITIES.find(severity)
	if _banner == null or _open or _record_open or _ui_hidden() or (_banner_left > BANNER_FADE_SEC and rank < _banner_rank):
		return
	_banner_rank = rank
	_banner_left = BANNER_SEC
	_banner_title.text = title
	_banner_detail.text = detail
	var pill := _box(Color(0.045, 0.055, 0.08, 0.84), Color(_severity_color(severity), 0.75), 15, 7)
	pill.content_margin_left = 14.0
	pill.content_margin_right = 14.0
	_banner.add_theme_stylebox_override("panel", pill)
	_banner.modulate.a = 1.0
	_banner.visible = true


func _hide_banner() -> void:
	_banner_left = 0.0
	_banner_rank = -1
	if _banner != null:
		_banner.visible = false


func _severity_color(severity: String) -> Color:
	return {"critical": COL_CRIMSON, "serious": COL_AMBER}.get(severity, COL_HEADER)


# --- Service record ----------------------------------------------------------------------------------------------
# An overlay, not a modal: the sim runs on, the pedals work, and main.gd never hears of it. The mouse is free while it is up.

func toggle_service_record() -> void:
	if _record_open:
		close_service_record()
	else:
		open_service_record()


func open_service_record() -> void:
	if _record_root == null or _record_open or _open:
		return
	_record_open = true
	_badge.visible = false
	_hide_banner()
	_rebuild_record()
	_record_root.visible = true
	_record_recapture = Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED
	if _record_recapture:
		_set_capture(false)


func close_service_record() -> void:
	if not _record_open:
		return
	_record_open = false
	_clear_armed = 0.0
	_record_root.visible = false
	_drop_record_card()
	if _record_recapture and not _main_modal_open():
		_set_capture(true)
	_record_recapture = false


## main.gd keeps its own note of the capture, so it has to be the one that changes it.
func _set_capture(on: bool) -> void:
	var host := get_parent()
	if host != null and host.has_method("_set_mouse_capture"):
		host.call("_set_mouse_capture", on)
	else:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED if on else Input.MOUSE_MODE_VISIBLE)


func _main_modal_open() -> bool:
	var host := get_parent()
	return host != null and host.has_method("_any_modal_open") and bool(host.call("_any_modal_open"))


func _in_photo_mode() -> bool:
	var hud: Variant = get_parent().get("hud") if get_parent() != null else null
	return is_instance_valid(hud) and (hud as Object).has_method("is_photo_mode") and bool((hud as Object).call("is_photo_mode"))


## Staged captures, photo mode and a HUD switched off with F1 show neither the badge nor toasts.
func _ui_hidden() -> bool:
	var host := get_parent()
	if host == null:
		return false
	if host.get("_capture_mode") == true or _in_photo_mode():
		return true
	var hud: Variant = host.get("hud")
	var root: Variant = (hud as Object).get("hud_root") if is_instance_valid(hud) else null
	return is_instance_valid(root) and root is Control and not (root as Control).visible


func _refresh_badge() -> void:
	if _badge == null:
		return
	if _record_open and (_main_modal_open() or _in_photo_mode()):
		_record_recapture = false                  # a card that does take the controls has come up: make way for it
		close_service_record()
	_badge.visible = not _open and not _record_open and not _ui_hidden()
	var worst := -1
	for v in violations:
		worst = maxi(worst, SEVERITIES.find(str(v["severity"])))
	var col: Color = COL_EMERALD if worst < 0 else _severity_color(SEVERITIES[worst])
	var txt := "RECORD [%s]" % RECORD_KEY_NAME
	if not violations.is_empty():
		txt += "  ·  %d" % violations.size()
	if _badge_label.text == txt and _badge.has_meta("tint") and _badge.get_meta("tint") == col:
		return
	_badge_label.text = txt
	_badge.set_meta("tint", col)
	_badge_label.add_theme_color_override("font_color", col.lightened(0.35))
	var pill := _box(Color(0.045, 0.055, 0.08, 0.66), Color(col, 0.55), 10, 3)
	pill.content_margin_left = 10.0
	pill.content_margin_right = 10.0
	_badge.add_theme_stylebox_override("panel", pill)


func _drop_record_card() -> void:
	if is_instance_valid(_record_card):
		_record_card.queue_free()
	_record_card = null
	_record_scroll = null
	_record_clear = null
	_record_buttons.clear()


## Draws the record as it is now, keeping the place in the list.
func _rebuild_record() -> void:
	var at := _record_scroll.scroll_vertical if is_instance_valid(_record_scroll) else 0
	_drop_record_card()
	_clear_armed = 0.0
	_record_card = _build_record()
	_record_root.add_child(_record_card)
	if at > 0:
		_record_scroll.set_deferred("scroll_vertical", at)


func _build_record() -> PanelContainer:
	var s := get_safety_summary()
	var card := PanelContainer.new()
	card.anchor_left = 0.5
	card.anchor_right = 0.5
	card.anchor_top = 0.12
	card.anchor_bottom = 0.88
	card.offset_left = -RECORD_WIDTH * 0.5
	card.offset_right = RECORD_WIDTH * 0.5
	card.add_theme_stylebox_override("panel", _box(Color(0.035, 0.05, 0.08, 0.93), Color(0.45, 0.58, 0.78, 0.45), 14, 20))
	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 8)
	card.add_child(vb)
	_label(vb, "PORTLAND FIRE & RESCUE  ·  STATION 9, ENGINE 9", 12, COL_DIM)
	_label(vb, "Service Record & Incident Log", 24, COL_TEXT)

	var cards := HBoxContainer.new()
	cards.add_theme_constant_override("separation", 10)
	vb.add_child(cards)
	var tier := STATUSES.find(safety_status)
	var standing_col := COL_EMERALD if tier <= TIER_NONE else (COL_AMBER if tier == TIER_REPRIMAND else COL_CRIMSON)
	_stat(cards, "CURRENT STANDING", str(s["determination"]), standing_col, 2.4)
	_stat(cards, "TOTAL LIABILITY", usd(total_liability_usd), COL_HEADER if total_liability_usd > 0 else COL_EMERALD, 1.0)
	_stat(cards, "CIVILIANS INJURED", str(civilians_injured), COL_CRIMSON if civilians_injured > 0 else COL_EMERALD, 0.9)

	var t2_st: Dictionary = s.get("two_in_two_out", {})
	var cz_st: Dictionary = s.get("collapse_zone", {})
	var ics_line := "NFPA 1500 ACCOUNTABILITY  ·  2-IN/2-OUT: %s  ·  1.5x COLLAPSE ZONE: %.0f m (%s)  ·  PAR CHECKS: %d (%d EMERG)" % [
		str(t2_st.get("status_label", "EXTERIOR STANDBY")),
		float(cz_st.get("collapse_zone_m", 12.0)),
		"URM" if bool(cz_st.get("is_urm", false)) else str(cz_st.get("construction_type", "TIMBER")).replace("_", " "),
		int(s.get("par_events_count", 0)),
		int(s.get("emergency_par_count", 0)),
	]
	_label(vb, ics_line, 12, COL_EMERALD if bool(t2_st.get("compliant", true)) else COL_AMBER)

	var rows: Array[Dictionary] = []
	rows.append_array(violations)
	rows.append_array(observations)
	rows.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["at_sec"]) < float(b["at_sec"]))
	_section(vb, "SHIFT LOG  ·  %d ENTR%s" % [rows.size(), "Y" if rows.size() == 1 else "IES"])
	_record_scroll = ScrollContainer.new()
	_record_scroll.name = "RecordLog"
	_record_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_record_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vb.add_child(_record_scroll)
	var inset := MarginContainer.new()
	inset.add_theme_constant_override("margin_right", 14)
	inset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_record_scroll.add_child(inset)
	var list := VBoxContainer.new()
	list.add_theme_constant_override("separation", 7)
	inset.add_child(list)
	if rows.is_empty():
		_label(list, "Clean record. No violations, collisions or property damage on this shift.", 14, COL_EMERALD)
	for v in rows:
		_record_row(list, v)
	if int(s["open_gas_leaks"]) > 0:
		_label(vb, "Gas still flowing from %d ruptured meter%s: close the curb valve" % [s["open_gas_leaks"], "" if s["open_gas_leaks"] == 1 else "s"], 13, COL_AMBER)

	var buttons := HBoxContainer.new()
	buttons.add_theme_constant_override("separation", 12)
	vb.add_child(buttons)
	_record_button(buttons, "Return to Duty  [%s / Esc]" % RECORD_KEY_NAME, Color(0.10, 0.30, 0.24), close_service_record)
	_record_clear = _record_button(buttons, "Clear Shift Record", Color(0.13, 0.17, 0.24), _ask_clear_record)
	return card


func _stat(parent: Node, caption: String, value: String, col: Color, share: float) -> void:
	var box := PanelContainer.new()
	box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	box.size_flags_stretch_ratio = share
	box.add_theme_stylebox_override("panel", _box(Color(col, 0.10), Color(col, 0.40), 8, 10))
	parent.add_child(box)
	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 2)
	box.add_child(vb)
	_label(vb, caption, 10, COL_DIM)
	var l := _label(vb, value, 15, col.lightened(0.2))
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART


func _record_row(list: Node, v: Dictionary) -> void:
	var mine := bool(v.get("at_fault", true))
	var severity := str(v["severity"])
	var col := _severity_color(severity) if mine else Color(0.62, 0.70, 0.80)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	list.add_child(row)
	_label(row, _mmss(v["at_sec"]), 13, COL_DIM).custom_minimum_size = Vector2(44, 0)
	var tag := PanelContainer.new()
	tag.custom_minimum_size = Vector2(84, 0)
	tag.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	tag.add_theme_stylebox_override("panel", _box(Color(col, 0.16), Color(col, 0.65), 9, 3))
	row.add_child(tag)
	_label(tag, severity.to_upper() if mine else "NOT AT FAULT", 10, col.lightened(0.25)).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	var what := VBoxContainer.new()
	what.add_theme_constant_override("separation", 0)
	what.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(what)
	_label(what, str(v["title"]), 14, COL_TEXT).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_label(what, "%s  ·  %s" % [v["addr"], v["detail"]], 12, Color(COL_DIM, 0.75)).autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_label(row, usd(int(v["cost_usd"])) if int(v["cost_usd"]) > 0 else "—", 14, COL_HEADER)


func _record_button(parent: Node, txt: String, col: Color, action: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.custom_minimum_size = Vector2(0, 38)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE               # Space and Enter stay with the rig
	b.add_theme_font_size_override("font_size", 14)
	b.add_theme_stylebox_override("normal", _box(col, col.lightened(0.35), 8, 7))
	b.add_theme_stylebox_override("hover", _box(col.lightened(0.12), col.lightened(0.55), 8, 7))
	parent.add_child(b)
	_record_buttons.append([b, action])
	return b


## Asks once more on the button itself; the second click within CLEAR_CONFIRM_SEC does it.
func _ask_clear_record() -> void:
	if _clear_armed > 0.0:
		clear_service_record()
		return
	_clear_armed = CLEAR_CONFIRM_SEC
	_record_clear.text = "Click Again to Clear"


func _typing() -> bool:
	var focus := get_viewport().gui_get_focus_owner()
	return focus is LineEdit or focus is TextEdit


## Only gets here when no modal has taken the key. SimHUD, added earlier, is asked after this.
func _unhandled_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.keycode != RECORD_KEY or key.shift_pressed:
		return
	if _open or _typing() or _in_photo_mode() or _main_modal_open():
		return
	get_viewport().set_input_as_handled()
	toggle_service_record()


## What main.gd would take first: Esc and the wheel while the record is up, and clicks on the badge or the record.
func _record_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key != null and _record_open and key.pressed and not _main_modal_open():
		var used := true
		match key.keycode:
			KEY_ESCAPE:
				if not key.echo:
					close_service_record()
			KEY_PAGEUP:
				_record_scroll.scroll_vertical -= RECORD_SCROLL_PX * 4
			KEY_PAGEDOWN:
				_record_scroll.scroll_vertical += RECORD_SCROLL_PX * 4
			_:
				used = false                       # everything else still drives the rig
		if used:
			get_viewport().set_input_as_handled()
		return
	var mb := event as InputEventMouseButton
	if mb == null or Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED:
		return
	if not _record_open:
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT and _badge.visible and _badge.get_global_rect().grow(4.0).has_point(mb.position) \
				and not _main_modal_open():
			get_viewport().set_input_as_handled()
			open_service_record()
		return
	if not is_instance_valid(_record_card) or not _record_card.get_global_rect().has_point(mb.position):
		return
	get_viewport().set_input_as_handled()
	if not mb.pressed:
		return
	if mb.button_index == MOUSE_BUTTON_WHEEL_UP:
		_record_scroll.scroll_vertical -= RECORD_SCROLL_PX
	elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN:
		_record_scroll.scroll_vertical += RECORD_SCROLL_PX
	elif mb.button_index == MOUSE_BUTTON_LEFT:
		for e: Array in _record_buttons:
			if (e[0] as Button).get_global_rect().has_point(mb.position):
				(e[1] as Callable).call()
				return


## Opens the full-screen report, or refreshes it when it is already up. Without a summary it shows the current record. Nothing in
## the game calls this by itself: it takes the controls until it is closed.
func show_investigation_debrief(summary: Dictionary = {}) -> void:
	if _report_root == null:
		return
	close_service_record()
	if _report_card != null:
		_report_card.queue_free()
	_report_card = _build_report(summary if not summary.is_empty() else get_safety_summary())
	_report_center.add_child(_report_card)
	_hide_banner()
	_open_for = 0.0
	if _open:
		return
	_open = true
	_report_root.visible = true
	_restore_capture = Input.get_mouse_mode() == Input.MOUSE_MODE_CAPTURED
	if _restore_capture:
		Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
	investigation_toggled.emit(true)


## [R], Start on a pad, or the button: wipes the record and starts a clean shift.
func acknowledge_and_reset() -> void:
	if _open:
		reset_shift_record()


## Other names for the same thing, for menus.
func open_investigation(summary: Dictionary = {}) -> void:
	show_investigation_debrief(summary)


func show_debrief(summary: Dictionary = {}) -> void:
	show_investigation_debrief(summary)


## [Esc]: back to the scene with the record standing. show_investigation_debrief() brings the report up again.
func continue_scene_aid() -> void:
	_close_report()


func _close_report() -> void:
	if not _open:
		return
	_open = false
	_report_root.visible = false
	if _restore_capture:
		Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)
	investigation_toggled.emit(false)


func _input(event: InputEvent) -> void:
	if not _open:
		if _badge != null:
			_record_input(event)
		return
	# Every key and pad press stops here, or main.gd would act on it behind the report
	if event is InputEventKey:
		get_viewport().set_input_as_handled()
		if event.pressed and not event.echo and _open_for >= REPORT_ARM_SEC:
			if event.keycode == KEY_R:             # never Space: that is the brake and the jump key
				acknowledge_and_reset()
			elif event.keycode == KEY_ESCAPE:
				continue_scene_aid()
		if event.pressed and event.keycode in [KEY_UP, KEY_DOWN]:
			_scroll_timeline(-1 if event.keycode == KEY_UP else 1)
	elif event is InputEventJoypadButton:
		get_viewport().set_input_as_handled()
		if event.pressed and _open_for >= REPORT_ARM_SEC:
			if event.button_index == JOY_BUTTON_START:      # A is the brake and the jump button
				acknowledge_and_reset()
			elif event.button_index == JOY_BUTTON_B:
				continue_scene_aid()
		if event.pressed and event.button_index in [JOY_BUTTON_DPAD_UP, JOY_BUTTON_DPAD_DOWN]:
			_scroll_timeline(-1 if event.button_index == JOY_BUTTON_DPAD_UP else 1)


func _scroll_timeline(dir: int) -> void:
	if is_instance_valid(_timeline):
		_timeline.scroll_vertical += dir * 48


## Report rows. The same kind of entry filed again within moments becomes one row with "count", the summed "cost_usd" and the
## victims' "names". Different addresses stay apart, except for one vehicle running through several people.
static func aggregate_violations(items: Array) -> Array[Dictionary]:
	var rows: Array[Dictionary] = []
	for v: Dictionary in items:
		var person: bool = v["kind"] == "civilian"
		var who := str(v.get("subject", "")) if person else ""
		if person and who == "":
			who = "Unidentified civilian"
		var into := {}
		for r in rows:
			if r["title"] == v["title"] and (person or r["addr"] == v["addr"]) and float(v["at_sec"]) - float(r["last_sec"]) <= DUPLICATE_SEC:
				into = r
		if into.is_empty():
			into = {"title": v["title"], "addr": v["addr"], "at_sec": v["at_sec"], "count": 0, "cost_usd": 0, "names": PackedStringArray()}
			rows.append(into)
		into["count"] += 1
		into["cost_usd"] += int(v["cost_usd"])
		into["last_sec"] = v["at_sec"]
		if who != "":
			var names: PackedStringArray = into["names"]
			names.append(who)
			into["names"] = names
	for r in rows:
		if r["count"] > 1:
			r["title"] = "%s (×%d)" % [str(r["title"]).trim_suffix(" (Engine 9)"), r["count"]]
	return rows


func _build_report(s: Dictionary) -> PanelContainer:
	var items: Array = s.get("violations", [])
	var card := PanelContainer.new()
	card.custom_minimum_size = Vector2(840, 0)
	card.add_theme_stylebox_override("panel", _box(Color(0.045, 0.065, 0.10, 0.97), Color(COL_CRIMSON, 0.65), 12, 22))
	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 9)
	card.add_child(vb)
	_label(vb, "PORTLAND FIRE & RESCUE — OFFICE OF THE SAFETY OFFICER", 13, COL_ROSE)
	_label(vb, "NFPA 1500 INVESTIGATION REPORT", 26, COL_TEXT)
	_label(vb, "Station 9, Engine 9   ·   %s" % ("1 civilian injured" if s["civilians_injured"] == 1 else "%d civilians injured" % s["civilians_injured"]), 14, COL_DIM)

	_section(vb, "DISCIPLINARY DETERMINATION")
	var verdict := PanelContainer.new()
	verdict.add_theme_stylebox_override("panel", _box(COL_CRIMSON_FILL, COL_CRIMSON, 8, 10, 2))
	vb.add_child(verdict)
	_label(verdict, str(s["determination"]), 23, Color.WHITE).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER

	_section(vb, "VIOLATED STANDARDS")
	var codes: Array[String] = []
	for v: Dictionary in items:
		for c: String in v["codes"]:
			if not codes.has(c):
				codes.append(c)
	var code_box := VBoxContainer.new()
	code_box.add_theme_constant_override("separation", 2)
	vb.add_child(code_box)
	for c in codes:
		_label(code_box, c, 14, COL_TEXT)

	_section(vb, "INCIDENT TIMELINE & ESTIMATED CITY OF PORTLAND LIABILITY")
	_timeline = ScrollContainer.new()
	_timeline.name = "Timeline"
	_timeline.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vb.add_child(_timeline)
	var inset := MarginContainer.new()         # keeps the amounts clear of the scroll bar
	inset.add_theme_constant_override("margin_right", 14)
	inset.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_timeline.add_child(inset)
	var list := VBoxContainer.new()
	list.name = "Rows"
	list.add_theme_constant_override("separation", 6)
	inset.add_child(list)
	for v in aggregate_violations(items):
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 12)
		list.add_child(row)
		_label(row, _mmss(v["at_sec"]), 14, COL_DIM).custom_minimum_size = Vector2(46, 0)
		var txt := "%s · %s" % [v["title"], v["addr"]]
		if not (v["names"] as PackedStringArray).is_empty():
			txt += "\nInjured: " + ", ".join(v["names"])
		var what := _label(row, txt, 14, COL_TEXT)
		what.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		what.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_label(row, usd(v["cost_usd"]), 14, COL_HEADER)
	var timeline := _timeline
	var fit := func() -> void: timeline.custom_minimum_size.y = minf(inset.get_combined_minimum_size().y, TIMELINE_MAX_PX)
	inset.minimum_size_changed.connect(fit)    # wrapped rows only know their height once they have a width
	fit.call()
	var total := HBoxContainer.new()
	vb.add_child(total)
	_label(total, "TOTAL ESTIMATED LIABILITY", 15, COL_TEXT).size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_label(total, usd(s["total_liability_usd"]), 20, COL_ROSE)
	if int(s["open_gas_leaks"]) > 0:
		_label(vb, "GAS STILL FLOWING from %d ruptured meter%s: close the curb valve" % [s["open_gas_leaks"], "" if s["open_gas_leaks"] == 1 else "s"], 14, COL_AMBER)

	var buttons := HBoxContainer.new()
	buttons.add_theme_constant_override("separation", 12)
	vb.add_child(buttons)
	_button(buttons, "[R]  Acknowledge & Reset Shift (Clean Record)", Color(0.62, 0.11, 0.10), acknowledge_and_reset)
	_button(buttons, "[Esc]  Continue Scene Aid (Render EMS / Secure Gas)", Color(0.11, 0.20, 0.31), continue_scene_aid)
	return card


func _section(parent: Node, title: String) -> void:
	var sep := ColorRect.new()
	sep.color = Color(1.0, 1.0, 1.0, 0.10)
	sep.custom_minimum_size = Vector2(0, 1)
	parent.add_child(sep)
	_label(parent, title, 13, COL_HEADER)


func _label(parent: Node, txt: String, font_size: int, col: Color) -> Label:
	var l := Label.new()
	l.text = txt
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	l.add_theme_font_size_override("font_size", font_size)
	l.add_theme_color_override("font_color", col)
	parent.add_child(l)
	return l


func _button(parent: Node, txt: String, col: Color, action: Callable) -> void:
	var b := Button.new()
	b.text = txt
	b.custom_minimum_size = Vector2(0, 42)
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.focus_mode = Control.FOCUS_NONE
	b.add_theme_font_size_override("font_size", 14)
	b.add_theme_stylebox_override("normal", _box(col, col.lightened(0.35), 8, 8))
	b.add_theme_stylebox_override("hover", _box(col.lightened(0.12), col.lightened(0.55), 8, 8))
	b.add_theme_stylebox_override("pressed", _box(col.darkened(0.2), col.lightened(0.35), 8, 8))
	b.pressed.connect(action)
	parent.add_child(b)


static func _box(bg: Color, border: Color, radius: int, pad: int, width: int = 1) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(width)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


static func _mmss(sec: float) -> String:
	return "%d:%02d" % [int(sec) / 60, int(sec) % 60]


# =============================================================================
# METER MODEL
# =============================================================================

## One surface with vertex colours, so the batch is one draw call. Origin 0.55 m above grade on the wall face, +Z outward.
func _meter_mesh() -> ArrayMesh:
	var steel := Color(0.50, 0.53, 0.56)
	var grey := Color(0.66, 0.68, 0.70)
	var brass := Color(0.80, 0.60, 0.20)
	var dark := Color(0.06, 0.08, 0.09)
	var upright := Basis.IDENTITY
	var along_x := Basis(Vector3.BACK, PI * 0.5)
	var along_z := Basis(Vector3.RIGHT, PI * 0.5)
	var parts: Array[Array] = [
		[_cyl(0.022, 0.022, 0.95), upright, Vector3(-0.20, -0.275, 0.14), steel],           # riser, into the ground
		[_cyl(0.036, 0.036, 0.09), upright, Vector3(-0.20, -0.20, 0.14), brass],             # shutoff cock
		[_bx(0.018, 0.075, 0.018), upright, Vector3(-0.20, -0.20, 0.185), brass],
		[_cyl(0.085, 0.085, 0.045), upright, Vector3(-0.20, 0.13, 0.14), grey],              # regulator and its dome
		[_cyl(0.030, 0.075, 0.055), upright, Vector3(-0.20, 0.18, 0.14), grey],
		[_cyl(0.020, 0.020, 0.42), along_x, Vector3(0.01, 0.215, 0.14), steel],              # manifold
		[_cyl(0.026, 0.026, 0.06), upright, Vector3(-0.04, 0.185, 0.14), brass],             # meter unions
		[_cyl(0.026, 0.026, 0.06), upright, Vector3(0.16, 0.185, 0.14), brass],
		[_cyl(0.020, 0.020, 0.16), along_z, Vector3(0.215, 0.215, 0.07), steel],             # into the building
		[_bx(0.30, 0.24, 0.19), upright, Vector3(0.06, -0.02, 0.15), grey],                  # diaphragm meter
		[_bx(0.26, 0.07, 0.17), upright, Vector3(0.06, 0.13, 0.15), grey.lightened(0.12)],
		[_bx(0.15, 0.055, 0.012), upright, Vector3(0.06, 0.13, 0.238), dark],                # index window
		[_bx(0.12, 0.045, 0.008), upright, Vector3(0.06, -0.05, 0.247), Color(0.10, 0.30, 0.58)],
		[_bx(0.05, 0.03, 0.14), upright, Vector3(-0.20, 0.05, 0.07), steel],                 # wall bracket
	]
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var cols := PackedColorArray()
	var idx := PackedInt32Array()
	for part in parts:
		var arr := (part[0] as PrimitiveMesh).get_mesh_arrays()
		var base := verts.size()
		var xf := Transform3D(part[1], part[2])
		for v: Vector3 in arr[Mesh.ARRAY_VERTEX]:
			verts.append(xf * v)
			cols.append(part[3])
		for nrm: Vector3 in arr[Mesh.ARRAY_NORMAL]:
			norms.append(xf.basis * nrm)
		for i: int in arr[Mesh.ARRAY_INDEX]:
			idx.append(base + i)
	var out := []
	out.resize(Mesh.ARRAY_MAX)
	out[Mesh.ARRAY_VERTEX] = verts
	out[Mesh.ARRAY_NORMAL] = norms
	out[Mesh.ARRAY_COLOR] = cols
	out[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, out)
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	mat.vertex_color_is_srgb = true
	mat.metallic = 0.55
	mat.roughness = 0.42
	mesh.surface_set_material(0, mat)
	return mesh


static func _cyl(top: float, bottom: float, height: float) -> CylinderMesh:
	var c := CylinderMesh.new()
	c.top_radius = top
	c.bottom_radius = bottom
	c.height = height
	c.radial_segments = 10
	c.rings = 0
	return c


static func _bx(x: float, y: float, z: float) -> BoxMesh:
	var b := BoxMesh.new()
	b.size = Vector3(x, y, z)
	return b


# =============================================================================
# LEAK, JET & BLAST EFFECTS
# =============================================================================

## Everything a broken meter shows hangs under one node with the meter's own axes.
func _spawn_leak_fx(m: Dictionary) -> void:
	var root := Node3D.new()
	root.name = "RupturedMeter_%d" % m["id"]
	root.transform = _meter_xf(m)
	add_child(root)
	m["fx"] = root

	var steel := StandardMaterial3D.new()
	steel.albedo_color = Color(0.40, 0.41, 0.43)
	steel.metallic = 0.75
	steel.roughness = 0.38
	var tip := Vector3(-0.13, -0.20, 0.24)
	_mesh_node(root, "ShearedStub", _cyl(0.024, 0.024, 0.34), Transform3D(Basis.IDENTITY, Vector3(-0.20, -0.42, 0.14)), steel)
	_mesh_node(root, "BentStub", _cyl(0.027, 0.022, 0.14), Transform3D(Basis(Vector3(0.83, 0.0, -0.56).normalized(), 1.05), Vector3(-0.165, -0.23, 0.19)), steel)
	_mesh_node(root, "FallenMeter", _bx(0.30, 0.34, 0.19), Transform3D(Basis.from_euler(Vector3(1.35, 0.5, 0.25)), Vector3(0.42, -0.45, 0.50)), steel)

	var pm := ParticleProcessMaterial.new()
	# Natural gas is clear: what shows is a thin high-pressure jet of dust and cold vapour, see-through from every side
	var jet_dir := Vector3(0.10, 1.0, 0.55)
	pm.direction = jet_dir
	pm.spread = 3.5
	pm.initial_velocity_min = 6.5
	pm.initial_velocity_max = 8.5
	pm.damping_min = 5.0
	pm.damping_max = 9.0
	pm.gravity = Vector3(0.0, 0.8, 0.0)
	pm.scale_curve = _growth(0.12, 1.0)
	pm.color_ramp = _ramp([0.0, 0.3, 1.0], [Color(0.66, 0.65, 0.61, 0.20), Color(0.58, 0.56, 0.51, 0.10), Color(0.52, 0.50, 0.46, 0.0)])
	_emitter(root, "GasPlume", pm, tip, 42, 0.34, 0.38, false)

	if _shimmer_mat == null:
		var sh := Shader.new()
		sh.code = SHIMMER_SHADER
		_shimmer_mat = ShaderMaterial.new()
		_shimmer_mat.shader = sh
		_shimmer_mat.render_priority = -1      # the dust draws over it
	var cone := _cyl(0.26, 0.03, 2.0)
	cone.radial_segments = 20
	cone.cap_top = false
	cone.cap_bottom = false
	var up := jet_dir.normalized()
	var side := up.cross(Vector3.BACK).normalized()
	_mesh_node(root, "GasShimmer", cone, Transform3D(Basis(side, up, side.cross(up)), tip + up * 1.0), _shimmer_mat)

	var hiss := AudioStreamPlayer3D.new()
	hiss.name = "GasHiss"
	hiss.stream = _hiss_wav
	hiss.position = tip
	hiss.unit_size = 7.0
	hiss.max_distance = 130.0
	hiss.volume_db = 5.0
	root.add_child(hiss)
	if hiss.is_inside_tree():
		hiss.play()


func _spawn_jet_fx(m: Dictionary) -> void:
	var root: Node3D = m["fx"]
	if not is_instance_valid(root):
		return
	var tip := Vector3(-0.13, -0.20, 0.24)
	(root.get_node("GasPlume") as GPUParticles3D).emitting = false
	(root.get_node("GasShimmer") as Node3D).visible = false
	var pm := ParticleProcessMaterial.new()
	pm.direction = Vector3(0.10, 1.0, 0.45)
	pm.spread = 8.0
	pm.initial_velocity_min = 8.0
	pm.initial_velocity_max = 11.5
	pm.damping_min = 4.0
	pm.damping_max = 7.0
	pm.gravity = Vector3(0.0, 3.0, 0.0)
	pm.scale_curve = _growth(0.14, 1.0)
	pm.color_ramp = _ramp([0.0, 0.16, 0.45, 1.0], [Color(0.25, 0.50, 1.0, 0.95), Color(1.0, 0.72, 0.28, 0.85), Color(1.0, 0.36, 0.06, 0.55), Color(0.35, 0.05, 0.01, 0.0)])
	_emitter(root, "GasJet", pm, tip, 150, 0.62, 1.25, true)

	var light := OmniLight3D.new()
	light.name = "JetLight"
	light.position = tip + Vector3(0.1, 1.6, 0.8)
	light.light_color = Color(1.0, 0.56, 0.22)
	light.light_energy = 5.0
	light.omni_range = 15.0
	light.shadow_enabled = false
	root.add_child(light)

	var blast := StandardMaterial3D.new()
	blast.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	blast.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	blast.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	blast.cull_mode = BaseMaterial3D.CULL_DISABLED
	blast.albedo_color = Color(1.0, 0.62, 0.30, 0.55)
	var ball := SphereMesh.new()
	ball.radius = 1.0
	ball.height = 2.0
	ball.radial_segments = 24
	ball.rings = 12
	var wave := _mesh_node(root, "Shockwave", ball, Transform3D(Basis.from_scale(Vector3.ONE * 0.3), tip), blast)
	if is_inside_tree():
		var tw := wave.create_tween().set_parallel(true)
		tw.tween_property(wave, "scale", Vector3.ONE * 9.0, 0.38).set_ease(Tween.EASE_OUT).set_trans(Tween.TRANS_CUBIC)
		tw.tween_property(blast, "albedo_color:a", 0.0, 0.38)
		tw.chain().tween_callback(wave.queue_free)
		var flicker := light.create_tween().set_loops()
		for e: float in [6.4, 4.2, 5.7, 4.6]:
			flicker.tween_property(light, "light_energy", e, 0.07)

	var boom := AudioStreamPlayer3D.new()
	boom.name = "GasBlast"
	boom.stream = _boom_wav
	boom.position = tip
	boom.unit_size = 22.0
	boom.max_distance = 450.0
	boom.volume_db = 8.0
	root.add_child(boom)
	if boom.is_inside_tree():
		boom.play()
	(root.get_node("GasHiss") as AudioStreamPlayer3D).pitch_scale = 0.55      # a lit jet roars instead of hissing


func _stop_leak_fx(m: Dictionary) -> void:
	var root: Node3D = m["fx"]
	if not is_instance_valid(root):
		return
	(root.get_node("GasHiss") as AudioStreamPlayer3D).stop()
	(root.get_node("GasShimmer") as Node3D).visible = false
	for nm: String in ["GasPlume", "GasJet"]:
		var em := root.get_node_or_null(nm) as GPUParticles3D
		if em != null:
			em.emitting = false
	var light := root.get_node_or_null("JetLight")
	if light != null:
		light.queue_free()


func _mesh_node(parent: Node3D, nm: String, mesh: Mesh, xf: Transform3D, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = nm
	mi.mesh = mesh
	mi.material_override = mat
	mi.transform = xf
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _emitter(parent: Node3D, nm: String, pm: ParticleProcessMaterial, at: Vector3, amount: int, life: float, puff_m: float, glow: bool) -> void:
	if _puff_tex == null:
		_puff_tex = GradientTexture2D.new()
		_puff_tex.width = 64
		_puff_tex.height = 64
		_puff_tex.fill = GradientTexture2D.FILL_RADIAL
		_puff_tex.fill_from = Vector2(0.5, 0.5)
		_puff_tex.fill_to = Vector2(1.0, 0.5)
		_puff_tex.gradient = _gradient([0.0, 0.5, 1.0], [Color.WHITE, Color(1.0, 1.0, 1.0, 0.35), Color(1.0, 1.0, 1.0, 0.0)])
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD if glow else BaseMaterial3D.BLEND_MODE_MIX
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	mat.vertex_color_use_as_albedo = true
	mat.albedo_texture = _puff_tex
	var quad := QuadMesh.new()
	quad.size = Vector2(puff_m, puff_m)
	quad.material = mat
	var em := GPUParticles3D.new()
	em.name = nm
	em.process_material = pm
	em.draw_pass_1 = quad
	em.amount = amount
	em.lifetime = life
	em.position = at
	em.visibility_aabb = AABB(Vector3(-3.0, -1.0, -2.0), Vector3(6.0, 8.0, 7.0))
	em.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(em)


static func _gradient(at: Array, colors: Array) -> Gradient:
	var g := Gradient.new()
	g.offsets = PackedFloat32Array(at)
	g.colors = PackedColorArray(colors)
	return g


static func _ramp(at: Array, colors: Array) -> GradientTexture1D:
	var t := GradientTexture1D.new()
	t.gradient = _gradient(at, colors)
	return t


static func _growth(from: float, to: float) -> CurveTexture:
	var c := Curve.new()
	c.add_point(Vector2(0.0, from))
	c.add_point(Vector2(1.0, to))
	var t := CurveTexture.new()
	t.curve = c
	return t


## Baked once at setup, so a rupture never waits for it.
func _bake_audio() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 909
	# Hiss: white noise less its own low end, plus a whistling band near 3 kHz. The ends are cross-faded for the loop.
	var fade := 2205
	var n := int(AUDIO_RATE * 1.5)
	var raw := PackedFloat32Array()
	raw.resize(n + fade)
	var low := 0.0
	var b1 := 0.0
	var b2 := 0.0
	var w := 2.0 * sin(PI * 3000.0 / AUDIO_RATE)
	for i in range(raw.size()):
		var x := rng.randf_range(-1.0, 1.0)
		low += 0.18 * (x - low)
		b1 += w * b2
		b2 += w * (x - b1 - 0.35 * b2)
		raw[i] = (x - low) * 0.34 + b2 * 0.20
	for i in range(fade):
		var k := float(i) / fade
		raw[i] = raw[i] * sqrt(k) + raw[n + i] * sqrt(1.0 - k)
	raw.resize(n)
	_hiss_wav = _wav(raw)
	_hiss_wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
	_hiss_wav.loop_end = n

	# Blast: a falling sub-bass thump under a burst of darkening noise
	var boom := PackedFloat32Array()
	boom.resize(int(AUDIO_RATE * 1.3))
	var phase := 0.0
	var dull := 0.0
	for i in range(boom.size()):
		var t := float(i) / AUDIO_RATE
		phase += TAU * (34.0 + 70.0 * exp(-t * 9.0)) / AUDIO_RATE
		dull += lerpf(0.55, 0.05, minf(t * 3.0, 1.0)) * (rng.randf_range(-1.0, 1.0) - dull)
		boom[i] = (sin(phase) * 0.75 * exp(-t * 3.4) + dull * 0.9 * exp(-t * 4.2)) * minf(t / 0.002, 1.0)
	_boom_wav = _wav(boom)


static func _wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		bytes.encode_s16(i * 2, int(clampf(samples[i], -1.0, 1.0) * 32000.0))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = AUDIO_RATE
	wav.data = bytes
	return wav
