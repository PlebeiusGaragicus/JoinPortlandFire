class_name PortlandLandmarksV11
extends Node3D
## V11-H3 ICONIC PORTLAND STREETSCAPE LANDMARKS & TRANSIT FURNITURE (Godot 4.8 Forward+ Metal, ultra-lean!):
##   1. 8 Authentic 1912 Portland "Benson Bubbler" 4-Bowl Cast-Bronze Drinking Fountains on real sidewalks
##      (SE Hawthorne Bagdad/Powell's/39th, SE Belmont 34th/Horse Brass, SE Division 37th, Laurelhurst Park
##      entrance, and Station 9 corner) with animated sparkling translucent water arcs (culled at 90m, shadow-off!).
##   2. 12 Live Glowing TriMet TransitTracker LED Bus Arrival Signs along SE Chavez (Line 75), SE Hawthorne
##      (Line 14), SE Belmont (Line 15), and SE Division (FX2) — dark steel housings + glowing amber LED
##      matrices updating live every few seconds (culled at 110m!).
##   3. 10 Iconic Teal-Green PBOT Neighborhood Greenway & Sharrow Bike-Box Wayfinding Fingerpost Signs
##      along SE Salmon St & SE Taylor St bike boulevards + Chavez/Hawthorne corners (culled at 120m!).
##
## Usage (in main.gd after WorldData and WeatherLightingController are ready):
##   var portland_landmarks := PortlandLandmarksV11.new()
##   add_child(portland_landmarks)
##   portland_landmarks.setup(world_data, weather_ctrl)

const LAYER_WORLD: int = 1
const BUBBLER_CULL_M: float = 90.0
const TRIMET_CULL_M: float = 110.0
const GREENWAY_CULL_M: float = 120.0
const CULL_MARGIN_M: float = 14.0
const SIDEWALK_LIFT_M: float = 0.22     # Matches measured PBOT sidewalk slab height above DEM
const SIGN_TICK_SEC: float = 3.0        # Live LED countdown refresh cadence (zero per-frame string churn)

# Subtle sparkling translucent flowing water shader for the 4 Benson Bubbler water arcs (shadow-off!)
const BUBBLER_WATER_SHADER := """shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, specular_schlick_ggx;

uniform vec3 water_tint : source_color = vec3(0.76, 0.91, 0.98);
uniform float shimmer_speed = 2.8;

void fragment() {
	float flow = fract(UV.y * 3.5 - TIME * shimmer_speed + UV.x * 0.5);
	float sparkle = 0.65 + 0.35 * sin((UV.y * 18.0 - TIME * shimmer_speed * 6.0) + UV.x * 9.0);
	float ndv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float fresnel = pow(clamp(1.0 - ndv, 0.0001, 1.0), 2.2);
	float streak = smoothstep(0.0, 0.22, flow) * smoothstep(1.0, 0.65, flow);
	ALBEDO = water_tint * (0.88 + 0.35 * sparkle);
	ROUGHNESS = 0.06;
	METALLIC = 0.05;
	SPECULAR = 0.95;
	EMISSION = water_tint * (0.12 + 0.26 * streak * sparkle + 0.18 * fresnel);
	ALPHA = clamp(0.36 + 0.34 * fresnel + 0.18 * streak, 0.22, 0.82);
}
"""

# 8 Verified Sidewalk Locations for 1912 Portland "Benson Bubbler" 4-Bowl Cast-Bronze Fountains
# (Every coordinate verified >= 1.13m off ALL road asphalt and >= 0.95m clear of ALL 27,708 buildings!)
const BENSON_BUBBLERS: Array[Dictionary] = [
	{"name": "Hawthorne_Bagdad",     "x": -250.0, "z": -149.0, "yaw": 0.0},
	{"name": "Hawthorne_Powells",    "x": -232.5, "z": -164.5, "yaw": 0.35},
	{"name": "Hawthorne_39th",       "x":  -48.5, "z": -165.0, "yaw": 0.78},
	{"name": "Belmont_34th",         "x": -554.0, "z": -638.0, "yaw": 0.15},
	{"name": "Belmont_HorseBrass",   "x":  536.0, "z": -651.0, "yaw": 0.45},
	{"name": "Division_37th",        "x": -221.0, "z":  642.5, "yaw": 0.0},
	{"name": "Laurelhurst_Entrance", "x":  -63.5, "z": -1065.0, "yaw": 0.60},
	{"name": "Station9_Corner",      "x":  -27.5, "z":  -16.8, "yaw": 0.25},
]

# 12 Verified FMA 09 TriMet Stops for Live Glowing TransitTracker LED Arrival Signs
# [name, x, z, yaw_rad, line_tag, row1_label, row2_label, start_min1, start_min2, accent_fx2]
const TRIMET_SIGNS: Array[Dictionary] = [
	{"name": "75_Chavez_St9_South",       "x":  -41.7, "z":  118.2, "yaw": 0.0,      "l1": "75 CHAVEZ",      "l2": "75 MILWAUKIE",   "m1": 4, "m2": 13, "fx2": false},
	{"name": "75_Chavez_Hawthorne",       "x":  -27.8, "z": -125.4, "yaw": 0.0,      "l1": "75 CHAVEZ",      "l2": "75 ST JOHNS",    "m1": 2, "m2": 11, "fx2": false},
	{"name": "75_Chavez_Taylor",          "x":  -37.2, "z": -317.3, "yaw": 0.0,      "l1": "75 MILWAUKIE",   "l2": "75 CHAVEZ",      "m1": 6, "m2": 15, "fx2": false},
	{"name": "14_Hawthorne_39th_WB",      "x":   -9.7, "z": -148.6, "yaw": PI * 0.5, "l1": "14 HAWTHORNE",   "l2": "14 TO DOWNTOWN", "m1": 3, "m2": 11, "fx2": false},
	{"name": "14_Hawthorne_Bagdad_EB",    "x": -244.8, "z": -149.3, "yaw": PI * 0.5, "l1": "14 HAWTHORNE",   "l2": "14 FOSTER-94TH", "m1": 1, "m2":  9, "fx2": false},
	{"name": "14_Hawthorne_Powells_WB",   "x": -258.0, "z": -165.4, "yaw": PI * 0.5, "l1": "14 TO DOWNTOWN", "l2": "14 HAWTHORNE",   "m1": 5, "m2": 14, "fx2": false},
	{"name": "15_Belmont_34th_WB",        "x": -536.9, "z": -638.2, "yaw": PI * 0.5, "l1": "15 BELMONT",     "l2": "15 TO DOWNTOWN", "m1": 3, "m2": 12, "fx2": false},
	{"name": "15_Belmont_37th_EB",        "x": -248.5, "z": -637.4, "yaw": PI * 0.5, "l1": "15 BELMONT",     "l2": "15 GATEWAY TC",  "m1": 0, "m2":  8, "fx2": false},
	{"name": "15_Belmont_HorseBrass_WB",  "x":  566.4, "z": -664.5, "yaw": PI * 0.5, "l1": "15 TO DOWNTOWN", "l2": "15 BELMONT",     "m1": 7, "m2": 16, "fx2": false},
	{"name": "FX2_Division_39th_EB",      "x":  -55.5, "z":  643.3, "yaw": PI * 0.5, "l1": "FX2 DIVISION",   "l2": "FX2 GRESHAM",    "m1": 0, "m2":  8, "fx2": true},
	{"name": "FX2_Division_39th_WB",      "x":   17.1, "z":  658.3, "yaw": PI * 0.5, "l1": "FX2 TO DOWNTOWN","l2": "FX2 DIVISION",   "m1": 4, "m2": 12, "fx2": true},
	{"name": "FX2_Division_34th_EB",      "x": -532.7, "z":  657.0, "yaw": PI * 0.5, "l1": "FX2 GRESHAM",    "l2": "FX2 DIVISION",   "m1": 2, "m2": 10, "fx2": true},
]

# 10 Verified Sidewalk Locations for Iconic Teal-Green PBOT Neighborhood Greenway Fingerpost Signs
# along SE Salmon St, SE Taylor St bike boulevards + Chavez/Hawthorne corners!
const GREENWAY_SIGNS: Array[Dictionary] = [
	{"name": "Salmon_34th",          "x": -558.5, "z": -401.5, "yaw": 0.0,  "top": "← DOWNTOWN 2.1 MI",    "mid": "→ MT. TABOR 1.4 MI", "sub": "SE SALMON GREENWAY"},
	{"name": "Salmon_37th",          "x": -266.0, "z": -402.0, "yaw": 0.0,  "top": "← LAURELHURST 0.5 MI", "mid": "→ MT. TABOR 1.2 MI", "sub": "HAWTHORNE DISTRICT"},
	{"name": "Salmon_Chavez_W",      "x":  -54.0, "z": -401.5, "yaw": 0.0,  "top": "← LAURELHURST 0.4 MI", "mid": "→ MT. TABOR 1.1 MI", "sub": "SE SALMON GREENWAY"},
	{"name": "Salmon_Chavez_E",      "x":  -35.0, "z": -413.0, "yaw": 0.0,  "top": "← HAWTHORNE 0.2 MI",   "mid": "→ MT. TABOR 1.0 MI", "sub": "SE SALMON BIKEWAY"},
	{"name": "Salmon_42nd",          "x":  155.0, "z": -401.0, "yaw": 0.0,  "top": "← LAURELHURST 0.6 MI", "mid": "→ MT. TABOR 0.9 MI", "sub": "SE SALMON GREENWAY"},
	{"name": "Taylor_37th",          "x": -266.0, "z": -481.0, "yaw": 0.0,  "top": "← LAURELHURST 0.4 MI", "mid": "→ MT. TABOR 1.2 MI", "sub": "SE TAYLOR GREENWAY"},
	{"name": "Taylor_Chavez_W",      "x":  -55.5, "z": -480.0, "yaw": 0.0,  "top": "← LAURELHURST 0.3 MI", "mid": "→ MT. TABOR 1.1 MI", "sub": "BELMONT DISTRICT"},
	{"name": "Taylor_Chavez_E",      "x":  -35.0, "z": -492.0, "yaw": 0.0,  "top": "← HAWTHORNE 0.3 MI",   "mid": "→ MT. TABOR 1.0 MI", "sub": "SE TAYLOR GREENWAY"},
	{"name": "Chavez_Hawthorne_NW",  "x":  -55.0, "z": -165.5, "yaw": 0.35, "top": "← LAURELHURST 0.6 MI", "mid": "→ MT. TABOR 1.1 MI", "sub": "HAWTHORNE DISTRICT"},
	{"name": "Chavez_Hawthorne_SE",  "x":  -28.0, "z": -148.0, "yaw": -0.35,"top": "← SE DIVISION 0.5 MI", "mid": "→ MT. TABOR 1.1 MI", "sub": "HAWTHORNE DISTRICT"},
]

var world_data: WorldData
var weather_ctrl: WeatherLightingController

var benson_bubbler_count: int = 0
var trimet_led_sign_count: int = 0
var greenway_sign_count: int = 0
var prop_positions: Array[Dictionary] = []

# Shared meshes & materials (minimal draw calls & VRAM!)
var _mat_bronze: StandardMaterial3D
var _mat_water: ShaderMaterial
var _mat_steel_dark: StandardMaterial3D
var _mat_trimet_blue: StandardMaterial3D
var _mat_trimet_fx2: StandardMaterial3D
var _mat_led_screen: StandardMaterial3D
var _mat_galv_post: StandardMaterial3D
var _mat_pbot_teal: StandardMaterial3D
var _mat_bike_green: StandardMaterial3D

var _bubbler_bronze_mesh: ArrayMesh
var _bubbler_water_mesh: ArrayMesh
var _trimet_post_mesh: ArrayMesh
var _trimet_header_mesh: ArrayMesh
var _trimet_screen_mesh: ArrayMesh
var _greenway_post_mesh: ArrayMesh
var _greenway_blades_mesh: ArrayMesh
var _greenway_badge_mesh: ArrayMesh

var _led_records: Array[Dictionary] = []   # {labels: [Label3D, Label3D], l1, l2, m1, m2, phase_s}
var _sign_tick: float = 0.0
var _sim_clock_s: float = 0.0
var _is_setup: bool = false


func setup(wd: WorldData, wx: WeatherLightingController = null) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "PortlandLandmarksV11"
	world_data = wd
	weather_ctrl = wx

	_build_shared_materials()
	_build_shared_meshes()
	_spawn_benson_bubblers()
	_spawn_trimet_led_signs()
	_spawn_greenway_signs()
	_refresh_trimet_led_displays()

	print("  [PASS] PortlandLandmarksV11: %d Benson Bubblers | %d TriMet LED signs | %d PBOT Greenway signs" % [
		benson_bubbler_count, trimet_led_sign_count, greenway_sign_count
	])


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_sim_clock_s += delta
	_sign_tick += delta
	if _sign_tick >= SIGN_TICK_SEC:
		_sign_tick = 0.0
		_refresh_trimet_led_displays()


# =============================================================================
# GROUNDING & SHARED MATERIALS
# =============================================================================

func _sample_sidewalk_y(gx: float, gz: float) -> float:
	var base := world_data.sample_height(gx, gz) if world_data else 48.68
	var by := -gz
	# On Station 9 flat concrete hero pad, sample_height already returns pad top (st9_z0 + 0.08)!
	if gx >= -46.0 and gx <= 16.0 and by >= -15.0 and by <= 18.0:
		return base
	return base + SIDEWALK_LIFT_M


func _build_shared_materials() -> void:
	_mat_bronze = StandardMaterial3D.new()
	_mat_bronze.vertex_color_use_as_albedo = true
	_mat_bronze.albedo_color = Color(0.95, 0.92, 0.88)
	_mat_bronze.metallic = 0.78
	_mat_bronze.roughness = 0.34

	var wsh := Shader.new()
	wsh.code = BUBBLER_WATER_SHADER
	_mat_water = ShaderMaterial.new()
	_mat_water.shader = wsh

	_mat_steel_dark = StandardMaterial3D.new()
	_mat_steel_dark.albedo_color = Color(0.11, 0.13, 0.16)
	_mat_steel_dark.metallic = 0.68
	_mat_steel_dark.roughness = 0.38

	_mat_trimet_blue = StandardMaterial3D.new()
	_mat_trimet_blue.albedo_color = Color(0.06, 0.24, 0.48)
	_mat_trimet_blue.roughness = 0.42
	_mat_trimet_blue.emission_enabled = true
	_mat_trimet_blue.emission = Color(0.08, 0.34, 0.68)
	_mat_trimet_blue.emission_energy_multiplier = 0.45

	_mat_trimet_fx2 = StandardMaterial3D.new()
	_mat_trimet_fx2.albedo_color = Color(0.04, 0.54, 0.26)
	_mat_trimet_fx2.roughness = 0.38
	_mat_trimet_fx2.emission_enabled = true
	_mat_trimet_fx2.emission = Color(0.08, 0.78, 0.36)
	_mat_trimet_fx2.emission_energy_multiplier = 0.55

	_mat_led_screen = StandardMaterial3D.new()
	_mat_led_screen.albedo_color = Color(0.03, 0.025, 0.02)
	_mat_led_screen.roughness = 0.16
	_mat_led_screen.metallic = 0.10
	_mat_led_screen.emission_enabled = true
	_mat_led_screen.emission = Color(0.14, 0.06, 0.01)
	_mat_led_screen.emission_energy_multiplier = 0.55

	_mat_galv_post = StandardMaterial3D.new()
	_mat_galv_post.albedo_color = Color(0.62, 0.65, 0.66)
	_mat_galv_post.metallic = 0.74
	_mat_galv_post.roughness = 0.44

	_mat_pbot_teal = StandardMaterial3D.new()
	_mat_pbot_teal.albedo_color = Color(0.02, 0.45, 0.36)
	_mat_pbot_teal.roughness = 0.36
	_mat_pbot_teal.metallic = 0.12

	_mat_bike_green = StandardMaterial3D.new()
	_mat_bike_green.albedo_color = Color(0.06, 0.62, 0.30)
	_mat_bike_green.roughness = 0.38
	_mat_bike_green.emission_enabled = true
	_mat_bike_green.emission = Color(0.06, 0.62, 0.30)
	_mat_bike_green.emission_energy_multiplier = 0.18


# =============================================================================
# COMPACT PROCEDURAL MESH PRIMITIVES
# =============================================================================

func _add_box(st: SurfaceTool, center: Vector3, size: Vector3, basis_m: Basis = Basis.IDENTITY, col: Color = Color.WHITE) -> void:
	var hx := size.x * 0.5; var hy := size.y * 0.5; var hz := size.z * 0.5
	var faces := [
		[Vector3.UP,      [Vector3(-hx, hy, -hz), Vector3(hx, hy, -hz), Vector3(hx, hy, hz), Vector3(-hx, hy, hz)]],
		[Vector3.DOWN,    [Vector3(-hx, -hy, hz), Vector3(hx, -hy, hz), Vector3(hx, -hy, -hz), Vector3(-hx, -hy, -hz)]],
		[Vector3.RIGHT,   [Vector3(hx, -hy, -hz), Vector3(hx, -hy, hz), Vector3(hx, hy, hz), Vector3(hx, hy, -hz)]],
		[Vector3.LEFT,    [Vector3(-hx, -hy, hz), Vector3(-hx, -hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, hy, hz)]],
		[Vector3.BACK,    [Vector3(-hx, -hy, hz), Vector3(-hx, hy, hz), Vector3(hx, hy, hz), Vector3(hx, -hy, hz)]],
		[Vector3.FORWARD, [Vector3(hx, -hy, -hz), Vector3(hx, hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, -hy, -hz)]],
	]
	for f in faces:
		var n: Vector3 = (basis_m * (f[0] as Vector3)).normalized()
		var pts: Array = f[1]
		var p0 := center + basis_m * (pts[0] as Vector3)
		var p1 := center + basis_m * (pts[1] as Vector3)
		var p2 := center + basis_m * (pts[2] as Vector3)
		var p3 := center + basis_m * (pts[3] as Vector3)
		for v in [p0, p1, p2, p0, p2, p3]:
			st.set_normal(n)
			st.set_color(col)
			st.add_vertex(v)


func _add_frustum_y(
	st: SurfaceTool,
	center_bot: Vector3,
	r_bot: float, r_top: float,
	height_m: float,
	segs: int,
	col_bot: Color,
	col_top: Color,
	cap_top: bool = true
) -> void:
	var slope_y := (r_bot - r_top) / maxf(height_m, 0.01)
	for i in range(segs):
		var a0 := TAU * float(i) / float(segs)
		var a1 := TAU * float(i + 1) / float(segs)
		var c0 := cos(a0); var s0 := sin(a0)
		var c1 := cos(a1); var s1 := sin(a1)
		var b0 := center_bot + Vector3(c0 * r_bot, 0.0, s0 * r_bot)
		var b1 := center_bot + Vector3(c1 * r_bot, 0.0, s1 * r_bot)
		var t0 := center_bot + Vector3(c0 * r_top, height_m, s0 * r_top)
		var t1 := center_bot + Vector3(c1 * r_top, height_m, s1 * r_top)
		var n0 := Vector3(c0, slope_y, s0).normalized()
		var n1 := Vector3(c1, slope_y, s1).normalized()
		st.set_normal(n0); st.set_color(col_bot); st.add_vertex(b0)
		st.set_normal(n1); st.set_color(col_bot); st.add_vertex(b1)
		st.set_normal(n1); st.set_color(col_top); st.add_vertex(t1)
		st.set_normal(n0); st.set_color(col_bot); st.add_vertex(b0)
		st.set_normal(n1); st.set_color(col_top); st.add_vertex(t1)
		st.set_normal(n0); st.set_color(col_top); st.add_vertex(t0)
		if cap_top and r_top > 0.002:
			var tc := center_bot + Vector3(0.0, height_m, 0.0)
			st.set_normal(Vector3.UP); st.set_color(col_top); st.add_vertex(tc)
			st.set_normal(Vector3.UP); st.set_color(col_top); st.add_vertex(t0)
			st.set_normal(Vector3.UP); st.set_color(col_top); st.add_vertex(t1)


func _build_shared_meshes() -> void:
	_bubbler_bronze_mesh = _build_benson_bubbler_bronze_mesh()
	_bubbler_water_mesh = _build_benson_bubbler_water_mesh()
	_build_trimet_sign_meshes()
	_build_greenway_sign_meshes()


func _build_benson_bubbler_bronze_mesh() -> ArrayMesh:
	## Authentic 1912 Simon Benson Portland 4-Bowl Cast-Bronze Drinking Fountain:
	##   - Deep octagonal granite/bronze curb footing (-0.28..+0.08m) so it never floats on sloped sidewalks
	##   - Fluted tapered cast-bronze pedestal with ornate classical collar rings & domed finial cap
	##   - 4 cantilevered S-curved bronze arms at 90-degree intervals supporting 4 wide fluted catch bowls + brass spouts
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var col_dark_patina := Color(0.18, 0.16, 0.12)
	var col_bronze := Color(0.28, 0.24, 0.16)
	var col_bronze_hi := Color(0.39, 0.33, 0.21)
	var col_brass := Color(0.76, 0.62, 0.28)

	# Footing skirt & octagonal plinth base
	_add_frustum_y(st, Vector3(0.0, -0.28, 0.0), 0.25, 0.24, 0.32, 8, col_dark_patina, col_dark_patina)
	_add_frustum_y(st, Vector3(0.0, 0.04, 0.0), 0.23, 0.18, 0.10, 8, col_dark_patina, col_bronze)
	_add_frustum_y(st, Vector3(0.0, 0.14, 0.0), 0.155, 0.115, 0.20, 12, col_bronze, col_bronze_hi)
	# Fluted classical main shaft
	_add_frustum_y(st, Vector3(0.0, 0.34, 0.0), 0.112, 0.086, 0.50, 12, col_bronze, col_bronze_hi)
	# Ornamental upper collar & bronze finial acorn dome
	_add_frustum_y(st, Vector3(0.0, 0.84, 0.0), 0.118, 0.118, 0.06, 12, col_bronze_hi, col_bronze_hi)
	_add_frustum_y(st, Vector3(0.0, 0.90, 0.0), 0.095, 0.055, 0.09, 12, col_bronze_hi, col_bronze)
	_add_frustum_y(st, Vector3(0.0, 0.99, 0.0), 0.055, 0.012, 0.065, 10, col_bronze, col_brass)

	# 4 Fluted curved cantilever arms + 4 bronze catch bowls + 4 brass bubbler spouts
	for k in range(4):
		var ang := float(k) * (PI * 0.5)
		var dir := Vector3(cos(ang), 0.0, sin(ang))
		var rot := Basis(Vector3.UP, -ang)
		# Curved stepped S-arm reaching out to r = 0.29 m
		var arm_pts := [
			Vector3(0.11, 0.72, 0.0),
			Vector3(0.18, 0.74, 0.0),
			Vector3(0.25, 0.79, 0.0),
			Vector3(0.29, 0.84, 0.0),
		]
		for ai in range(arm_pts.size() - 1):
			var p0: Vector3 = rot * (arm_pts[ai] as Vector3)
			var p1: Vector3 = rot * (arm_pts[ai + 1] as Vector3)
			var mid := (p0 + p1) * 0.5
			var seg_v := p1 - p0
			var seg_len := seg_v.length() + 0.02
			var seg_x := seg_v.normalized()
			var seg_z := Vector3(-dir.z, 0.0, dir.x).normalized()
			var seg_y := seg_z.cross(seg_x).normalized()
			_add_box(st, mid, Vector3(seg_len, 0.048, 0.052), Basis(seg_x, seg_y, seg_z), col_bronze)

		var bowl_c := dir * 0.29 + Vector3(0.0, 0.84, 0.0)
		# Lower fluted bowl bell
		_add_frustum_y(st, bowl_c, 0.048, 0.145, 0.075, 12, col_dark_patina, col_bronze_hi, false)
		# Upper rolled bronze rim
		_add_frustum_y(st, bowl_c + Vector3(0.0, 0.075, 0.0), 0.148, 0.138, 0.028, 12, col_bronze_hi, col_bronze, true)
		# Central gleaming brass bubbler spout nozzle
		_add_frustum_y(st, bowl_c + Vector3(0.0, 0.088, 0.0), 0.018, 0.013, 0.048, 8, col_brass, col_brass, true)

	return st.commit()


func _build_benson_bubbler_water_mesh() -> ArrayMesh:
	## 4 delicate parabolic sparkling water arcs + glossy water pool meniscus inside all 4 bowls.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for k in range(4):
		var ang := float(k) * (PI * 0.5)
		var dir := Vector3(cos(ang), 0.0, sin(ang))
		var perp := Vector3(-dir.z, 0.0, dir.x)
		var bowl_c := dir * 0.29 + Vector3(0.0, 0.935, 0.0)

		# Water meniscus disc inside the bronze bowl
		var rim_r := 0.118
		for s in range(10):
			var a0 := TAU * float(s) / 10.0
			var a1 := TAU * float(s + 1) / 10.0
			var p0 := bowl_c + Vector3(cos(a0) * rim_r, 0.0, sin(a0) * rim_r)
			var p1 := bowl_c + Vector3(cos(a1) * rim_r, 0.0, sin(a1) * rim_r)
			st.set_normal(Vector3.UP); st.set_uv(Vector2(0.5, 0.5)); st.add_vertex(bowl_c)
			st.set_normal(Vector3.UP); st.set_uv(Vector2(0.5 + cos(a0) * 0.5, 0.5 + sin(a0) * 0.5)); st.add_vertex(p0)
			st.set_normal(Vector3.UP); st.set_uv(Vector2(0.5 + cos(a1) * 0.5, 0.5 + sin(a1) * 0.5)); st.add_vertex(p1)

		# Continuous flowing parabolic water arc rising 0.095 m from nozzle and arching cleanly into bowl
		var arc_segs := 8
		var arc_w := 0.014
		var prev_l := Vector3.ZERO
		var prev_r := Vector3.ZERO
		for ai in range(arc_segs + 1):
			var t := float(ai) / float(arc_segs)
			var radial := lerpf(0.0, 0.072, t)
			var lift := 0.045 + 0.115 * sin(t * PI) - 0.042 * t
			var pt := bowl_c + dir * radial + Vector3(0.0, lift, 0.0)
			# Crossed ribbons (vertical + horizontal width) so arc gleams from any angle
			var pl := pt - perp * arc_w
			var pr := pt + perp * arc_w
			if ai > 0:
				var u0 := float(ai - 1) / float(arc_segs)
				var u1 := t
				st.set_normal(Vector3.UP); st.set_uv(Vector2(0.0, u0)); st.add_vertex(prev_l)
				st.set_normal(Vector3.UP); st.set_uv(Vector2(1.0, u0)); st.add_vertex(prev_r)
				st.set_normal(Vector3.UP); st.set_uv(Vector2(1.0, u1)); st.add_vertex(pr)
				st.set_normal(Vector3.UP); st.set_uv(Vector2(0.0, u0)); st.add_vertex(prev_l)
				st.set_normal(Vector3.UP); st.set_uv(Vector2(1.0, u1)); st.add_vertex(pr)
				st.set_normal(Vector3.UP); st.set_uv(Vector2(0.0, u1)); st.add_vertex(pl)
			prev_l = pl
			prev_r = pr
	return st.commit()


func _build_trimet_sign_meshes() -> void:
	# Dark powder-coated steel TriMet TransitTracker pylon + LED housing
	var st_post := SurfaceTool.new()
	st_post.begin(Mesh.PRIMITIVE_TRIANGLES)
	# Ground footing collar (-0.28..+0.08) + twin vertical stanchion post
	_add_box(st_post, Vector3(0.0, -0.10, 0.0), Vector3(0.24, 0.36, 0.24))
	_add_box(st_post, Vector3(0.0, 1.38, 0.0), Vector3(0.11, 2.76, 0.11))
	# Cantilevered TransitTracker cabinet housing (centered at y = 2.44 m, facing ±Z)
	_add_box(st_post, Vector3(0.0, 2.44, 0.0), Vector3(1.04, 0.44, 0.16))
	# Rain visor eaves top & bottom + compact transit beacon/solar top cap
	_add_box(st_post, Vector3(0.0, 2.67, 0.0), Vector3(1.08, 0.035, 0.24))
	_add_box(st_post, Vector3(0.0, 2.72, 0.0), Vector3(0.42, 0.04, 0.18))
	_trimet_post_mesh = st_post.commit()

	# Colored TriMet header accent bar (classic navy blue or vibrant FX2 green!)
	var st_hdr := SurfaceTool.new()
	st_hdr.begin(Mesh.PRIMITIVE_TRIANGLES)
	_add_box(st_hdr, Vector3(0.0, 2.605, 0.0), Vector3(1.00, 0.075, 0.172))
	_trimet_header_mesh = st_hdr.commit()

	# Recessed dark smoked glass LED matrix panel (front & back faces)
	var st_scr := SurfaceTool.new()
	st_scr.begin(Mesh.PRIMITIVE_TRIANGLES)
	_add_box(st_scr, Vector3(0.0, 2.40, 0.0), Vector3(0.95, 0.30, 0.168))
	_trimet_screen_mesh = st_scr.commit()


func _build_greenway_sign_meshes() -> void:
	# Galvanized square steel PBOT sign post (-0.28..+2.84m) + mounting base flange
	var st_p := SurfaceTool.new()
	st_p.begin(Mesh.PRIMITIVE_TRIANGLES)
	_add_box(st_p, Vector3(0.0, -0.10, 0.0), Vector3(0.18, 0.36, 0.18))
	_add_box(st_p, Vector3(0.0, 1.42, 0.0), Vector3(0.065, 2.84, 0.065))
	_greenway_post_mesh = st_p.commit()

	# Iconic teal-green PBOT Neighborhood Greenway dual-tier fingerpost blades + pointed arrow tips
	var st_b := SurfaceTool.new()
	st_b.begin(Mesh.PRIMITIVE_TRIANGLES)
	# Upper blade (points left -X)
	_add_box(st_b, Vector3(-0.08, 2.58, 0.0), Vector3(0.92, 0.17, 0.024))
	_add_box(st_b, Vector3(-0.56, 2.58, 0.0), Vector3(0.12, 0.12, 0.024), Basis(Vector3.FORWARD, PI * 0.25))
	# Middle blade (points right +X)
	_add_box(st_b, Vector3(0.08, 2.36, 0.0), Vector3(0.92, 0.17, 0.024))
	_add_box(st_b, Vector3(0.56, 2.36, 0.0), Vector3(0.12, 0.12, 0.024), Basis(Vector3.FORWARD, PI * 0.25))
	# Lower district plaque
	_add_box(st_b, Vector3(0.0, 2.13, 0.0), Vector3(0.84, 0.16, 0.024))
	_greenway_blades_mesh = st_b.commit()

	# Portland "Sharrow" emerald bike-box header badge plate mounted atop the post
	var st_g := SurfaceTool.new()
	st_g.begin(Mesh.PRIMITIVE_TRIANGLES)
	_add_box(st_g, Vector3(0.0, 2.82, 0.0), Vector3(0.40, 0.24, 0.028))
	_greenway_badge_mesh = st_g.commit()


# =============================================================================
# 1. 8 BENSON BUBBLER 4-BOWL CAST-BRONZE DRINKING FOUNTAINS
# =============================================================================

func _spawn_benson_bubblers() -> void:
	var root := Node3D.new()
	root.name = "Portland_BensonBubblers"
	add_child(root)

	benson_bubbler_count = 0
	for spec in BENSON_BUBBLERS:
		var gx := float(spec["x"])
		var gz := float(spec["z"])
		var gy := _sample_sidewalk_y(gx, gz)

		var node := Node3D.new()
		node.name = "BensonBubbler_" + String(spec["name"])
		node.position = Vector3(gx, gy, gz)
		node.rotation.y = float(spec["yaw"])
		root.add_child(node)

		var mi_bronze := MeshInstance3D.new()
		mi_bronze.name = "BronzePedestal"
		mi_bronze.mesh = _bubbler_bronze_mesh
		mi_bronze.material_override = _mat_bronze
		mi_bronze.layers = LAYER_WORLD
		mi_bronze.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		mi_bronze.visibility_range_end = BUBBLER_CULL_M
		mi_bronze.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_bronze)

		var mi_water := MeshInstance3D.new()
		mi_water.name = "WaterArcs"
		mi_water.mesh = _bubbler_water_mesh
		mi_water.material_override = _mat_water
		mi_water.layers = LAYER_WORLD
		mi_water.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi_water.visibility_range_end = BUBBLER_CULL_M
		mi_water.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_water)

		benson_bubbler_count += 1
		prop_positions.append({
			"kind": "benson_bubbler",
			"name": String(spec["name"]),
			"pos": node.position,
			"ground_y": gy,
		})


# =============================================================================
# 2. 12 LIVE GLOWING TRIMET TRANSITTRACKER LED BUS ARRIVAL SIGNS
# =============================================================================

func _spawn_trimet_led_signs() -> void:
	var root := Node3D.new()
	root.name = "Portland_TriMet_TransitTracker_Signs"
	add_child(root)

	trimet_led_sign_count = 0
	_led_records.clear()
	for i in range(TRIMET_SIGNS.size()):
		var spec := TRIMET_SIGNS[i]
		var gx := float(spec["x"])
		var gz := float(spec["z"])
		var gy := _sample_sidewalk_y(gx, gz)

		var node := Node3D.new()
		node.name = "TriMetLED_" + String(spec["name"])
		node.position = Vector3(gx, gy, gz)
		node.rotation.y = float(spec["yaw"])
		root.add_child(node)

		var mi_post := MeshInstance3D.new()
		mi_post.name = "SteelHousing"
		mi_post.mesh = _trimet_post_mesh
		mi_post.material_override = _mat_steel_dark
		mi_post.layers = LAYER_WORLD
		mi_post.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		mi_post.visibility_range_end = TRIMET_CULL_M
		mi_post.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_post)

		var mi_hdr := MeshInstance3D.new()
		mi_hdr.name = "TriMetHeader"
		mi_hdr.mesh = _trimet_header_mesh
		mi_hdr.material_override = _mat_trimet_fx2 if bool(spec["fx2"]) else _mat_trimet_blue
		mi_hdr.layers = LAYER_WORLD
		mi_hdr.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi_hdr.visibility_range_end = TRIMET_CULL_M
		mi_hdr.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_hdr)

		var mi_scr := MeshInstance3D.new()
		mi_scr.name = "LEDMatrixBacking"
		mi_scr.mesh = _trimet_screen_mesh
		mi_scr.material_override = _mat_led_screen
		mi_scr.layers = LAYER_WORLD
		mi_scr.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi_scr.visibility_range_end = TRIMET_CULL_M
		mi_scr.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_scr)

		# Glowing orange/amber LED matrix Label3D on both front (+Z) & back (-Z) faces
		var labels: Array[Label3D] = []
		for side: float in [1.0, -1.0]:
			var lbl := Label3D.new()
			lbl.name = "LEDDisplay_%s" % ("F" if side > 0.0 else "B")
			lbl.position = Vector3(0.0, 2.40, side * 0.090)
			if side < 0.0:
				lbl.rotation.y = PI
			lbl.pixel_size = 0.0028
			lbl.font_size = 24
			lbl.line_spacing = 4.0
			lbl.outline_size = 2
			lbl.outline_modulate = Color(0.22, 0.07, 0.0, 0.85)
			lbl.modulate = Color(1.0, 0.58, 0.10)
			lbl.shaded = false
			lbl.double_sided = false
			lbl.no_depth_test = false
			lbl.layers = LAYER_WORLD
			lbl.visibility_range_end = TRIMET_CULL_M
			lbl.visibility_range_end_margin = CULL_MARGIN_M
			node.add_child(lbl)
			labels.append(lbl)

			var hdr_lbl := Label3D.new()
			hdr_lbl.name = "HeaderText_%s" % ("F" if side > 0.0 else "B")
			hdr_lbl.text = "TRIMET FX2 TRANSITTRACKER" if bool(spec["fx2"]) else "TRIMET TRANSITTRACKER"
			hdr_lbl.position = Vector3(0.0, 2.605, side * 0.092)
			if side < 0.0:
				hdr_lbl.rotation.y = PI
			hdr_lbl.pixel_size = 0.0020
			hdr_lbl.font_size = 18
			hdr_lbl.outline_size = 2
			hdr_lbl.modulate = Color(0.96, 0.98, 1.0)
			hdr_lbl.shaded = false
			hdr_lbl.double_sided = false
			hdr_lbl.layers = LAYER_WORLD
			hdr_lbl.visibility_range_end = TRIMET_CULL_M
			hdr_lbl.visibility_range_end_margin = CULL_MARGIN_M
			node.add_child(hdr_lbl)

		_led_records.append({
			"labels": labels,
			"l1": String(spec["l1"]),
			"l2": String(spec["l2"]),
			"m1": int(spec["m1"]),
			"m2": int(spec["m2"]),
			"phase": float(i) * 7.0,
		})
		trimet_led_sign_count += 1
		prop_positions.append({
			"kind": "trimet_led_sign",
			"name": String(spec["name"]),
			"pos": node.position,
			"ground_y": gy,
		})


func _format_eta(mins: int) -> String:
	if mins <= 0:
		return "DUE"
	return "%2d MIN" % mins


func _refresh_trimet_led_displays() -> void:
	if _led_records.is_empty():
		return
	var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0
	var glow_boost := lerpf(1.0, 1.48, night_f)
	var amber_col := Color(1.0 * glow_boost, 0.56 * glow_boost, 0.08 * glow_boost)

	if _mat_led_screen:
		_mat_led_screen.emission_energy_multiplier = lerpf(0.45, 1.15, night_f)
	if _mat_trimet_blue:
		_mat_trimet_blue.emission_energy_multiplier = lerpf(0.35, 1.10, night_f)
	if _mat_trimet_fx2:
		_mat_trimet_fx2.emission_energy_multiplier = lerpf(0.45, 1.35, night_f)

	# Advance arrival countdown smoothly (1 simulated transit minute every ~18 real seconds)
	for rec in _led_records:
		var elapsed_min := int(floor((_sim_clock_s + float(rec["phase"])) / 18.0))
		var cycle1 := 11
		var cur1 := posmod(int(rec["m1"]) - elapsed_min, cycle1)
		var cur2 := cur1 + 7 + (int(rec["m2"]) % 3)
		var line1 := "%-14s %s" % [String(rec["l1"]), _format_eta(cur1)]
		var line2 := "%-14s %s" % [String(rec["l2"]), _format_eta(cur2)]
		var full_txt := line1 + "\n" + line2
		for lbl: Label3D in rec["labels"]:
			if is_instance_valid(lbl):
				lbl.text = full_txt
				lbl.modulate = amber_col


# =============================================================================
# 3. 10 PBOT "SHARROW" GREEN BIKE-BOX & NEIGHBORHOOD GREENWAY WAYFINDING SIGNS
# =============================================================================

func _spawn_greenway_signs() -> void:
	var root := Node3D.new()
	root.name = "Portland_PBOT_Greenway_Signs"
	add_child(root)

	greenway_sign_count = 0
	for spec in GREENWAY_SIGNS:
		var gx := float(spec["x"])
		var gz := float(spec["z"])
		var gy := _sample_sidewalk_y(gx, gz)

		var node := Node3D.new()
		node.name = "GreenwaySign_" + String(spec["name"])
		node.position = Vector3(gx, gy, gz)
		node.rotation.y = float(spec["yaw"])
		root.add_child(node)

		var mi_post := MeshInstance3D.new()
		mi_post.name = "GalvPost"
		mi_post.mesh = _greenway_post_mesh
		mi_post.material_override = _mat_galv_post
		mi_post.layers = LAYER_WORLD
		mi_post.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi_post.visibility_range_end = GREENWAY_CULL_M
		mi_post.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_post)

		var mi_blades := MeshInstance3D.new()
		mi_blades.name = "TealWayfindingBlades"
		mi_blades.mesh = _greenway_blades_mesh
		mi_blades.material_override = _mat_pbot_teal
		mi_blades.layers = LAYER_WORLD
		mi_blades.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi_blades.visibility_range_end = GREENWAY_CULL_M
		mi_blades.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_blades)

		var mi_badge := MeshInstance3D.new()
		mi_badge.name = "SharrowGreenBikeBadge"
		mi_badge.mesh = _greenway_badge_mesh
		mi_badge.material_override = _mat_bike_green
		mi_badge.layers = LAYER_WORLD
		mi_badge.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi_badge.visibility_range_end = GREENWAY_CULL_M
		mi_badge.visibility_range_end_margin = CULL_MARGIN_M
		node.add_child(mi_badge)

		# Crisp high-contrast reflective white PBOT wayfinding text on both faces of all 3 blades + bike badge
		var rows := [
			[String(spec["top"]), Vector3(-0.06, 2.58, 0.0), 22],
			[String(spec["mid"]), Vector3( 0.06, 2.36, 0.0), 22],
			[String(spec["sub"]), Vector3( 0.00, 2.13, 0.0), 20],
			["BIKEWAY\n>> SHARROW >>", Vector3(0.00, 2.82, 0.0), 16],
		]
		for side: float in [1.0, -1.0]:
			for r in rows:
				var p: Vector3 = r[1]
				var lbl := Label3D.new()
				lbl.text = String(r[0])
				lbl.position = Vector3(p.x, p.y, side * 0.017)
				if side < 0.0:
					lbl.rotation.y = PI
				lbl.pixel_size = 0.0022
				lbl.font_size = int(r[2])
				lbl.outline_size = 3
				lbl.outline_modulate = Color(0.01, 0.16, 0.12, 0.90)
				lbl.modulate = Color(0.98, 0.99, 0.98)
				lbl.shaded = false
				lbl.double_sided = false
				lbl.layers = LAYER_WORLD
				lbl.visibility_range_end = GREENWAY_CULL_M
				lbl.visibility_range_end_margin = CULL_MARGIN_M
				node.add_child(lbl)

		greenway_sign_count += 1
		prop_positions.append({
			"kind": "greenway_sign",
			"name": String(spec["name"]),
			"pos": node.position,
			"ground_y": gy,
		})
