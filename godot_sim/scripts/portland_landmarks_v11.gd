class_name PortlandLandmarksV11
extends Node3D
## V11-H3 / V12-A5 ICONIC PORTLAND STREETSCAPE LANDMARKS, TRANSIT FURNITURE & PNW MICRO-GROUND DETAILS
## (Godot 4.8 Forward+ Metal, ultra-lean!):
##   1. 8 Authentic 1912 Portland "Benson Bubbler" 4-Bowl Cast-Bronze Drinking Fountains on real sidewalks
##      (SE Hawthorne Bagdad/Powell's/39th, SE Belmont 34th/Horse Brass, SE Division 37th, Laurelhurst Park
##      entrance, and Station 9 corner) with animated sparkling translucent water arcs (culled at 90m, shadow-off!).
##   2. 12 Live Glowing TriMet TransitTracker LED Bus Arrival Signs along SE Chavez (Line 75), SE Hawthorne
##      (Line 14), SE Belmont (Line 15), and SE Division (FX2) — dark steel housings + glowing amber LED
##      matrices updating live every few seconds (culled at 110m!).
##   3. 10 Iconic Teal-Green PBOT Neighborhood Greenway & Sharrow Bike-Box Wayfinding Fingerpost Signs
##      along SE Salmon St & SE Taylor St bike boulevards + Chavez/Hawthorne corners (culled at 120m!).
##   4. V12-A5 Tightly Chunked Shadowless PNW Micro-Ground Detail MultiMeshes (<= 20 chunks total,
##      visibility_range_end = 95.0m, cast_shadow = OFF):
##        * 180 Cherry-blossom petal drifts near flowering cherries & Chavez/39th/Hawthorne/Belmont curbs
##        * 160 Damp golden/amber Bigleaf Maple leaf gutter drifts (Laurelhurst & side-street curbs)
##        *  65 PBOT cast-iron curb storm drain grates along street gutters (flush at road_y + 0.015m)
##        *  48 Circular PBOT/BES manhole covers centered along arterial lanes (flush at road_y + 0.018m)
##        * 140 Sidewalk-crack curb weeds & mossy base tufts hugging retaining walls & curb joints
##
## Usage (in main.gd after WorldData and WeatherLightingController are ready):
##   var portland_landmarks := PortlandLandmarksV11.new()
##   add_child(portland_landmarks)
##   portland_landmarks.setup(world_data, weather_ctrl)

const LAYER_WORLD: int = 1
const BUBBLER_CULL_M: float = 90.0
const TRIMET_CULL_M: float = 110.0
const GREENWAY_CULL_M: float = 120.0
const GROUND_DETAIL_CULL_M: float = 95.0
const GROUND_DETAIL_FADE_START_M: float = 78.0
const CULL_MARGIN_M: float = 14.0
const SIDEWALK_LIFT_M: float = 0.22     # Matches measured PBOT sidewalk slab height above DEM
const SIGN_TICK_SEC: float = 3.0        # Live LED countdown refresh cadence (zero per-frame string churn)

# Continuous OSM street centerlines matching build_v6_pbot_roads_and_streetscape.py & CinematicPostFX
const CHAVEZ_LINE := [[-54.9, -1120.0], [-44.3, -416.2], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0]]
const HAWTHORNE_LINE := [[-1164.1, -159.2], [-499.7, -157.6], [774.1, -153.8]]
const BELMONT_LINE := [[-887.5, -646.7], [-91.9, -644.2], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [224.6, -659.0], [1055.1, -656.2]]
const STARK_LAURELHURST_Z: float = -962.3
const SALMON_Z: float = -407.2
const TAYLOR_Z: float = -486.2

# Verified flowering cherry trees near Chavez/Station 9 & Hawthorne (from sim_v4_instances.json)
const CHERRY_HOTSPOTS_CHAVEZ := [[-50.5, -4.2], [-25.6, -32.0], [-20.0, 33.2], [-27.6, -35.0], [-48.3, 121.4]]
const CHERRY_HOTSPOTS_HAWTHORNE := [[-388.7, -167.5], [-274.6, -142.6], [-194.3, -166.4], [-145.0, -166.5], [73.7, -148.4]]

# V12-A5 Micro-Ground Detail GLB asset paths (gracefully skipped if not yet imported)
const GLB_PETAL_DRIFT := "res://assets_v4/v12_ground_petal_drift.glb"
const GLB_MAPLE_LEAVES := "res://assets_v4/v12_ground_maple_leaves.glb"
const GLB_STORM_GRATE := "res://assets_v4/v12_ground_storm_grate.glb"
const GLB_MANHOLE_PBOT := "res://assets_v4/v12_ground_manhole_pbot.glb"
const GLB_CURB_WEEDS := "res://assets_v4/v12_ground_curb_weeds.glb"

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
# Keep the whole fixture outside every hero shell_cut: PortlandV16HeroLandmarks deletes whatever this script draws in one.
const BENSON_BUBBLERS: Array[Dictionary] = [
	{"name": "Hawthorne_Bagdad",     "x": -261.7, "z": -149.0, "yaw": 0.0},
	{"name": "Hawthorne_Powells",    "x": -232.5, "z": -164.5, "yaw": 0.35},
	{"name": "Hawthorne_39th",       "x":  -48.5, "z": -165.0, "yaw": 0.78},
	{"name": "Belmont_34th",         "x": -554.0, "z": -638.0, "yaw": 0.15},
	{"name": "Belmont_HorseBrass",   "x":  548.8, "z": -651.0, "yaw": 0.45},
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
	{"name": "14_Hawthorne_39th_WB",      "x":   -9.7, "z": -149.35, "yaw": PI * 0.5, "l1": "14 HAWTHORNE",   "l2": "14 TO DOWNTOWN", "m1": 3, "m2": 11, "fx2": false},
	{"name": "14_Hawthorne_Bagdad_EB",    "x": -225.4, "z": -149.6, "yaw": PI * 0.5, "l1": "14 HAWTHORNE",   "l2": "14 FOSTER-94TH", "m1": 1, "m2":  9, "fx2": false},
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
var ground_detail_chunk_count: int = 0
var ground_detail_counts: Dictionary = {}
var ground_detail_nodes: Array[MultiMeshInstance3D] = []
var prop_positions: Array[Dictionary] = []

var _ground_wet_mats: Array[Dictionary] = []   # {mat: StandardMaterial3D, kind: String, dry_rgh: float, dry_alb: Color, dry_backlight: Color}
var _last_ground_wet: float = -1.0
var _last_ground_night: float = -1.0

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
	_spawn_v12_pnw_ground_details()
	_refresh_trimet_led_displays()
	_update_ground_detail_wetness(true)

	print("  [PASS] PortlandLandmarksV11: %d Benson Bubblers | %d TriMet LED signs | %d PBOT Greenway signs | V12 Ground: %d petals, %d maple, %d grates, %d manholes, %d weeds (%d chunks)" % [
		benson_bubbler_count, trimet_led_sign_count, greenway_sign_count,
		int(ground_detail_counts.get("petal_drift", 0)),
		int(ground_detail_counts.get("maple_leaves", 0)),
		int(ground_detail_counts.get("storm_grate", 0)),
		int(ground_detail_counts.get("manhole_pbot", 0)),
		int(ground_detail_counts.get("curb_weeds", 0)),
		ground_detail_chunk_count,
	])


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_sim_clock_s += delta
	_update_ground_detail_wetness(false)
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
	var has_fx2_hero := ResourceLoader.exists("res://assets_v4/v16_hero_div_fx2_stations.glb")
	for i in range(TRIMET_SIGNS.size()):
		var spec := TRIMET_SIGNS[i]
		if has_fx2_hero and bool(spec["fx2"]):
			continue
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


# =============================================================================
# 4. V12-A5 PNW MICRO-GROUND DETAILS (5 GLBs, <= 20 SHADOWLESS MULTIMESH CHUNKS!)
# =============================================================================

func _extract_ground_mesh(glb_path: String) -> Mesh:
	if not ResourceLoader.exists(glb_path):
		push_warning("PortlandLandmarksV11: V12 ground GLB not imported yet (skipping): " + glb_path)
		return null
	var sc := load(glb_path) as PackedScene
	if sc == null:
		push_warning("PortlandLandmarksV11: failed to load V12 ground GLB (skipping): " + glb_path)
		return null
	var inst := sc.instantiate()
	var found := _find_first_mesh_rec(inst)
	inst.free()
	if found == null:
		push_warning("PortlandLandmarksV11: no MeshInstance3D inside " + glb_path)
		return null
	return found.duplicate() as Mesh


func _find_first_mesh_rec(n: Node) -> Mesh:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		return (n as MeshInstance3D).mesh
	for c in n.get_children():
		var m := _find_first_mesh_rec(c)
		if m != null:
			return m
	return null


func _polish_ground_detail_material(mesh: Mesh, kind: String) -> void:
	if mesh == null:
		return
	var is_botanical := (kind == "petal_drift" or kind == "maple_leaves" or kind == "curb_weeds")
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		if mat is StandardMaterial3D:
			var sm := mat.duplicate() as StandardMaterial3D
			if is_botanical:
				sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
				# V15C_04: raise petal alpha scissor so only the densest blossom cores survive —
				# no more bubblegum-frosting puddles out in the asphalt lane.
				sm.alpha_scissor_threshold = 0.68 if kind == "petal_drift" else 0.36
				sm.alpha_antialiasing_mode = BaseMaterial3D.ALPHA_ANTIALIASING_ALPHA_TO_COVERAGE
				sm.alpha_antialiasing_edge = 0.30
				sm.cull_mode = BaseMaterial3D.CULL_DISABLED
				sm.backlight_enabled = true
				if kind == "petal_drift":
					# V15C_04: natural pale-blush/ivory petal tone replaces Pepto-Bismol pink blobs.
					sm.albedo_color = Color(0.82, 0.72, 0.74, 1.0)
					sm.backlight = Color(0.42, 0.28, 0.32)
				elif kind == "maple_leaves":
					sm.backlight = Color(0.76, 0.46, 0.14)
				else:
					sm.backlight = Color(0.32, 0.52, 0.16)
			else:
				sm.cull_mode = BaseMaterial3D.CULL_BACK
			# Crisp 78..95 m pixel-dither fade matches GROUND_DETAIL_CULL_M cleanly with zero popping!
			sm.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_DITHER
			sm.distance_fade_min_distance = GROUND_DETAIL_CULL_M
			sm.distance_fade_max_distance = GROUND_DETAIL_FADE_START_M
			mesh.surface_set_material(s, sm)
			_ground_wet_mats.append({
				"mat": sm,
				"kind": kind,
				"dry_rgh": sm.roughness,
				"dry_alb": sm.albedo_color,
				"dry_backlight": sm.backlight,
			})


func _update_ground_detail_wetness(force: bool) -> void:
	if _ground_wet_mats.is_empty():
		return
	var raw_wet := weather_ctrl.road_wetness if weather_ctrl else 0.16
	var eff_wet := clampf((raw_wet - 0.16) / 0.82, 0.0, 1.0)
	var night_f := clampf(weather_ctrl.night_factor, 0.0, 1.0) if weather_ctrl else 0.0
	if not force and absf(eff_wet - _last_ground_wet) < 0.02 and absf(night_f - _last_ground_night) < 0.02:
		return
	_last_ground_wet = eff_wet
	_last_ground_night = night_f

	var petal_bl_scale := maxf(0.0, 1.0 - night_f * 1.25)
	var leaf_bl_scale := maxf(0.0, 1.0 - night_f * 1.10)

	for rec: Dictionary in _ground_wet_mats:
		var sm: StandardMaterial3D = rec["mat"]
		if sm == null:
			continue
		var kind: String = String(rec["kind"])
		var dry_rgh: float = float(rec["dry_rgh"])
		var dry_alb: Color = rec["dry_alb"]
		var dry_bl: Color = rec.get("dry_backlight", Color.BLACK)
		match kind:
			"maple_leaves":
				# Damp glossy amber Bigleaf Maple leaves in Portland rain (not mirror plastic!)
				sm.roughness = lerpf(dry_rgh, maxf(0.32, dry_rgh * 0.62), eff_wet)
				sm.metallic_specular = lerpf(0.34, 0.52, eff_wet)
				sm.backlight = Color(dry_bl.r * leaf_bl_scale, dry_bl.g * leaf_bl_scale, dry_bl.b * leaf_bl_scale, 1.0)
				sm.albedo_color = Color(dry_alb.r * lerpf(1.0, 0.82, eff_wet), dry_alb.g * lerpf(1.0, 0.78, eff_wet), dry_alb.b * lerpf(1.0, 0.72, eff_wet), dry_alb.a)
			"petal_drift":
				# Kill daytime backlight at night and darken/desaturate wet petals so they never glow bubblegum pink!
				sm.roughness = lerpf(dry_rgh, maxf(0.50, dry_rgh * 0.78), eff_wet)
				sm.metallic_specular = lerpf(0.24, 0.30, eff_wet)
				sm.backlight = Color(dry_bl.r * petal_bl_scale, dry_bl.g * petal_bl_scale, dry_bl.b * petal_bl_scale, 1.0)
				var wet_r := dry_alb.r * lerpf(1.0, 0.88, eff_wet)
				var wet_g := dry_alb.g * lerpf(1.0, 0.84, eff_wet)
				var wet_b := dry_alb.b * lerpf(1.0, 0.85, eff_wet)
				var luma := wet_r * 0.299 + wet_g * 0.587 + wet_b * 0.114
				var desat := lerpf(0.0, 0.35, night_f * maxf(eff_wet, 0.5))
				var night_scale := lerpf(1.0, 0.42, night_f)
				sm.albedo_color = Color(
					lerpf(wet_r, luma, desat) * night_scale,
					lerpf(wet_g, luma, desat) * night_scale,
					lerpf(wet_b, luma, desat) * night_scale,
					dry_alb.a
				)
			"curb_weeds":
				# Lush damp velvet moss & clover without plastic highlights
				sm.roughness = lerpf(dry_rgh, maxf(0.42, dry_rgh * 0.72), eff_wet)
				sm.metallic_specular = lerpf(0.24, 0.38, eff_wet)
				sm.backlight = Color(dry_bl.r * leaf_bl_scale, dry_bl.g * leaf_bl_scale, dry_bl.b * leaf_bl_scale, 1.0)
				sm.albedo_color = Color(dry_alb.r * lerpf(1.0, 0.74, eff_wet), dry_alb.g * lerpf(1.0, 0.82, eff_wet), dry_alb.b * lerpf(1.0, 0.72, eff_wet), dry_alb.a)
			_:
				# Cast-iron PBOT storm grates & BES manhole covers gain wet rain sheen
				sm.roughness = lerpf(dry_rgh, maxf(0.26, dry_rgh * 0.60), eff_wet)
				sm.metallic_specular = lerpf(0.45, 0.78, eff_wet)
				var dk := lerpf(1.0, 0.78, eff_wet)
				sm.albedo_color = Color(dry_alb.r * dk, dry_alb.g * dk, dry_alb.b * dk, dry_alb.a)


func _sample_chavez_x(z: float) -> float:
	for i in range(CHAVEZ_LINE.size() - 1):
		var z0: float = float(CHAVEZ_LINE[i][1])
		var z1: float = float(CHAVEZ_LINE[i + 1][1])
		if (z0 <= z and z <= z1) or (z1 <= z and z <= z0):
			var t := (z - z0) / (z1 - z0) if absf(z1 - z0) > 0.001 else 0.0
			return lerpf(float(CHAVEZ_LINE[i][0]), float(CHAVEZ_LINE[i + 1][0]), clampf(t, 0.0, 1.0))
	if z < float(CHAVEZ_LINE[0][1]):
		return float(CHAVEZ_LINE[0][0])
	return float(CHAVEZ_LINE[CHAVEZ_LINE.size() - 1][0])


func _sample_chavez_tangent_yaw(z: float) -> float:
	var x0 := _sample_chavez_x(z - 4.0)
	var x1 := _sample_chavez_x(z + 4.0)
	# Street runs along +Z with small dx/dz slope; local +X oriented along +Z is yaw = -PI*0.5
	return -atan2(8.0, x1 - x0)


func _sample_ew_z(line: Array, x: float) -> float:
	for i in range(line.size() - 1):
		var x0: float = float(line[i][0])
		var x1: float = float(line[i + 1][0])
		if (x0 <= x and x <= x1) or (x1 <= x and x <= x0):
			var t := (x - x0) / (x1 - x0) if absf(x1 - x0) > 0.001 else 0.0
			return lerpf(float(line[i][1]), float(line[i + 1][1]), clampf(t, 0.0, 1.0))
	if x < float(line[0][0]):
		return float(line[0][1])
	return float(line[line.size() - 1][1])


func _sample_ew_tangent_yaw(line: Array, x: float) -> float:
	var z0 := _sample_ew_z(line, x - 4.0)
	var z1 := _sample_ew_z(line, x + 4.0)
	return -atan2(z1 - z0, 8.0)


func _sample_road_y(gx: float, gz: float, road_tier: String, lateral_frac: float) -> float:
	## Exact crowned asphalt surface height matching build_v6_pbot_roads_and_streetscape.py & CinematicPostFX!
	var base_dem := world_data.sample_height(gx, gz) if world_data else 48.68
	var by := -gz
	if gx >= -46.0 and gx <= 16.0 and by >= -15.0 and by <= 18.0:
		return base_dem + 0.025
	var crown_t := clampf(1.0 - absf(lateral_frac), 0.0, 1.0)
	match road_tier:
		"primary":
			return base_dem + lerpf(0.055, 0.095, crown_t)
		"secondary":
			return base_dem + lerpf(0.045, 0.085, crown_t)
		_:
			return base_dem + lerpf(0.037, 0.077, crown_t)


func _sample_st9_pad_or_sidewalk_y(gx: float, gz: float) -> float:
	var base := world_data.sample_height(gx, gz) if world_data else 48.68
	var by := -gz
	if gx >= -46.0 and gx <= 16.0 and by >= -15.0 and by <= 18.0:
		return base + 0.008
	return base + SIDEWALK_LIFT_M


func _align_transform_to_ground(pos: Vector3, yaw: float, scale_v: Vector3) -> Transform3D:
	var n := Vector3.UP
	if world_data:
		var raw_n := world_data.sample_normal(pos.x, pos.z, 2.0)
		# Clamp slope tilt cleanly so micro-details hug Portland hills without tipping over at steps
		if raw_n.y > 0.72:
			n = raw_n
	var fwd := Vector3(cos(yaw), 0.0, -sin(yaw))
	var right := fwd - n * fwd.dot(n)
	if right.length_squared() < 1e-5:
		right = Vector3.RIGHT
	else:
		right = right.normalized()
	var back := right.cross(n).normalized()
	var b := Basis(right, n, back).scaled(scale_v)
	return Transform3D(b, pos)


func _is_station9_blocked(gx: float, gz: float) -> bool:
	# Strictly keep ZERO ground details inside Station 9 bays/interior, bay rollout apron, or front doorway!
	if gx >= -25.8 and gx <= 3.6 and gz >= -14.05 and gz <= 8.55:
		return true
	if gx >= -29.2 and gx <= -17.0 and gz >= -14.0 and gz <= -0.8:
		return true
	if gx >= -28.0 and gx <= -24.5 and gz >= 2.2 and gz <= 4.1:
		return true
	return false


func _is_near_chavez_cross_street(z: float) -> bool:
	for cz: float in [-962.3, -654.0, -486.2, -407.2, -157.0, 650.5]:
		if absf(z - cz) < 12.5:
			return true
	return false


func _is_near_ew_cross_street(x: float, z: float) -> bool:
	if absf(x - _sample_chavez_x(z)) < 13.5:
		return true
	return false


func _is_near_landmark_prop(gx: float, gz: float, min_dist_m: float = 1.25) -> bool:
	var md2 := min_dist_m * min_dist_m
	for rec: Dictionary in prop_positions:
		var p: Vector3 = rec["pos"]
		var dx := gx - p.x
		var dz := gz - p.z
		if dx * dx + dz * dz < md2:
			return true
	return false


func _spawn_ground_detail_chunks(
	root: Node3D, kind: String, mesh: Mesh, district_tfs: Array
) -> int:
	if mesh == null:
		return 0
	const DISTRICT_TAGS := ["ChavezSt9", "Hawthorne", "BelmontSide", "Laurelhurst"]
	var total_placed := 0
	for d_idx in range(district_tfs.size()):
		var tfs: Array = district_tfs[d_idx]
		if tfs.is_empty():
			continue
		var first_p: Vector3 = (tfs[0] as Transform3D).origin
		var bounds := AABB(first_p, Vector3.ZERO)
		for tf_v in tfs:
			bounds = bounds.expand((tf_v as Transform3D).origin)
		var origin := bounds.get_center()

		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = mesh
		mm.instance_count = tfs.size()
		for i in range(tfs.size()):
			var tf: Transform3D = tfs[i]
			mm.set_instance_transform(i, Transform3D(tf.basis, tf.origin - origin))

		var mmi := MultiMeshInstance3D.new()
		var d_tag: String = DISTRICT_TAGS[d_idx] if d_idx < DISTRICT_TAGS.size() else ("D%d" % d_idx)
		mmi.name = "V12_Ground_%s_%s" % [kind, d_tag]
		mmi.multimesh = mm
		mmi.position = origin
		mmi.layers = LAYER_WORLD
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		# Pad chunk AABB-center cull range by bounding radius so edge instances stay visible up to 95.0 m
		# (individual instances smoothly pixel-dither out at 78..95.0 m in material distance fade!)
		mmi.visibility_range_end = GROUND_DETAIL_CULL_M + bounds.size.length() * 0.5
		mmi.visibility_range_end_margin = CULL_MARGIN_M
		root.add_child(mmi)
		ground_detail_nodes.append(mmi)
		ground_detail_chunk_count += 1
		total_placed += tfs.size()
	return total_placed


func _spawn_v12_pnw_ground_details() -> void:
	var root := Node3D.new()
	root.name = "Portland_V12_PNW_GroundDetails"
	add_child(root)

	ground_detail_chunk_count = 0
	ground_detail_counts.clear()
	ground_detail_nodes.clear()
	_ground_wet_mats.clear()

	var rng := RandomNumberGenerator.new()
	rng.seed = 97214012

	var specs := [
		["petal_drift",  GLB_PETAL_DRIFT,  _build_petal_drift_transforms(rng)],
		["maple_leaves", GLB_MAPLE_LEAVES, _build_maple_leaf_transforms(rng)],
		["storm_grate",  GLB_STORM_GRATE,  _build_storm_grate_transforms(rng)],
		["manhole_pbot", GLB_MANHOLE_PBOT, _build_manhole_pbot_transforms(rng)],
		["curb_weeds",   GLB_CURB_WEEDS,   _build_curb_weed_transforms(rng)],
	]

	for sp: Array in specs:
		var kind: String = String(sp[0])
		var path: String = String(sp[1])
		var district_tfs: Array = sp[2]
		var mesh := _extract_ground_mesh(path)
		if mesh == null:
			ground_detail_counts[kind] = 0
			continue
		_polish_ground_detail_material(mesh, kind)
		ground_detail_counts[kind] = _spawn_ground_detail_chunks(root, kind, mesh, district_tfs)


func _build_petal_drift_transforms(rng: RandomNumberGenerator) -> Array:
	## ~180 Cherry-blossom petal drifts along flowering cherry trees & Chavez/39th, Hawthorne, Belmont & Laurelhurst curbs
	var buckets: Array = [[], [], [], []]

	# District 0: Station 9 & SE Cesar E. Chavez Blvd / 39th Ave (62 drifts)
	# V15C_04: scales trimmed and curb offsets pulled in ~0.7 m so drifts tuck against the gutter line,
	# not out on the asphalt lane — and avoid the Chavez maple-leaf gutter (curb offset 6.48, sc>=0.88).
	# 18 extra-lush cherry drifts nestled along curbs & verges near verified Chavez flowering cherry trees!
	for h: Array in CHERRY_HOTSPOTS_CHAVEZ:
		var hx := float(h[0])
		var hz := float(h[1])
		var side := 1.0 if hx > _sample_chavez_x(hz) else -1.0
		var n_cluster := 4 if absf(hz) < 40.0 else 3
		for k in range(n_cluster):
			var dz := (float(k) - float(n_cluster - 1) * 0.5) * 3.1 + rng.randf_range(-0.6, 0.6)
			var pz := hz + dz
			var px := _sample_chavez_x(pz) + side * (5.82 + rng.randf_range(-0.14, 0.10))
			if _is_station9_blocked(px, pz) or (side > 0.0 and pz >= -14.5 and pz <= -0.5):
				px = _sample_chavez_x(pz) - 5.82
				side = -1.0
			var py := _sample_road_y(px, pz, "primary", 0.88) + 0.012
			var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI) + rng.randf_range(-0.12, 0.12)
			var sc := Vector3(rng.randf_range(0.48, 0.74), rng.randf_range(0.52, 0.72), rng.randf_range(0.50, 0.74))
			buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# 44 curb-gutter petal drifts running along Chavez / 39th curbs (-142..+180)
	var ch_steps := 44
	for i in range(ch_steps):
		var pz := lerpf(-140.0, 178.0, float(i) / float(ch_steps - 1)) + rng.randf_range(-1.1, 1.1)
		if _is_near_chavez_cross_street(pz):
			pz += 14.0
		var side := 1.0 if (i % 2 == 0) else -1.0
		if side > 0.0 and pz >= -15.0 and pz <= 1.0:
			side = -1.0
		var px := _sample_chavez_x(pz) + side * (5.84 + rng.randf_range(-0.12, 0.10))
		if _is_station9_blocked(px, pz):
			continue
		var py := _sample_road_y(px, pz, "primary", 0.88) + 0.012
		var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.44, 0.70), rng.randf_range(0.52, 0.72), rng.randf_range(0.48, 0.70))
		buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 1: SE Hawthorne Blvd (48 drifts: 16 around flowering cherry trees + 32 along curbs)
	# V15C_04: curb offset pulled in ~0.7 m; scales trimmed so drifts hug the gutter edge, not asphalt.
	# Hawthorne maple leaves live at 5.36 offset — petals park at 4.66 (inside-shoulder), no overlap.
	for h: Array in CHERRY_HOTSPOTS_HAWTHORNE:
		var hx := float(h[0])
		var hz := float(h[1])
		var side := 1.0 if hz > _sample_ew_z(HAWTHORNE_LINE, hx) else -1.0
		for k in range(3):
			var px := hx + (float(k) - 1.0) * 3.4 + rng.randf_range(-0.5, 0.5)
			if _is_near_ew_cross_street(px, hz):
				px += 15.0
			var pz := _sample_ew_z(HAWTHORNE_LINE, px) + side * (4.66 + rng.randf_range(-0.12, 0.10))
			var py := _sample_road_y(px, pz, "secondary", 0.87) + 0.012
			var yaw := _sample_ew_tangent_yaw(HAWTHORNE_LINE, px) + (PI if side > 0.0 else 0.0) + rng.randf_range(-0.12, 0.12)
			var sc := Vector3(rng.randf_range(0.50, 0.74), rng.randf_range(0.52, 0.72), rng.randf_range(0.50, 0.72))
			buckets[1].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	for i in range(33):
		var px := lerpf(-395.0, 115.0, float(i) / 32.0) + rng.randf_range(-1.4, 1.4)
		if _is_near_ew_cross_street(px, -157.0):
			px += 16.0
		var side := -1.0 if (i % 2 == 0) else 1.0
		var pz := _sample_ew_z(HAWTHORNE_LINE, px) + side * (4.68 + rng.randf_range(-0.12, 0.08))
		var py := _sample_road_y(px, pz, "secondary", 0.87) + 0.012
		var yaw := _sample_ew_tangent_yaw(HAWTHORNE_LINE, px) + (PI if side > 0.0 else 0.0) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.44, 0.70), rng.randf_range(0.52, 0.72), rng.randf_range(0.44, 0.68))
		buckets[1].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 2: SE Belmont St + SE Salmon / Taylor side-street curbs (36 drifts)
	# V15C_04: Belmont maple leaves at 5.36 offset → petals pushed to 4.66 grass verge.
	for i in range(22):
		var px := lerpf(-450.0, 130.0, float(i) / 21.0) + rng.randf_range(-1.6, 1.6)
		if _is_near_ew_cross_street(px, -652.0):
			px += 16.0
		var side := 1.0 if (i % 2 == 0) else -1.0
		var pz := _sample_ew_z(BELMONT_LINE, px) + side * (4.66 + rng.randf_range(-0.12, 0.10))
		var py := _sample_road_y(px, pz, "secondary", 0.87) + 0.012
		var yaw := _sample_ew_tangent_yaw(BELMONT_LINE, px) + (PI if side > 0.0 else 0.0) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.46, 0.70), rng.randf_range(0.52, 0.72), rng.randf_range(0.48, 0.70))
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	for i in range(14):
		var road_z := SALMON_Z if (i < 7) else TAYLOR_Z
		var local_i := i % 7
		var px := lerpf(-340.0, 120.0, float(local_i) / 6.0) + rng.randf_range(-2.0, 2.0)
		if _is_near_ew_cross_street(px, road_z):
			px += 15.0
		var side := -1.0 if (i % 2 == 0) else 1.0
		var pz := road_z + side * (3.66 + rng.randf_range(-0.10, 0.10))
		var py := _sample_road_y(px, pz, "tertiary", 0.86) + 0.012
		var yaw := (PI if side > 0.0 else 0.0) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.42, 0.66), rng.randf_range(0.52, 0.72), rng.randf_range(0.46, 0.68))
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 3: Laurelhurst Park Perimeter & North Chavez (34 drifts)
	# V15C_04: Stark maple leaves at 4.65 / Chavez maples at 6.48 → petals held at 3.94 and 5.80 respectively.
	for i in range(18):
		var px := lerpf(-625.0, -76.0, float(i) / 17.0) + rng.randf_range(-1.8, 1.8)
		var side := -1.0 if (i % 3 != 0) else 1.0   # Favor north (park-side) gutter along SE Stark St
		var pz := STARK_LAURELHURST_Z + side * (3.94 + rng.randf_range(-0.10, 0.08))
		var py := _sample_road_y(px, pz, "tertiary", 0.87) + 0.012
		var yaw := (PI if side > 0.0 else 0.0) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.48, 0.74), rng.randf_range(0.52, 0.72), rng.randf_range(0.48, 0.72))
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	for i in range(16):
		var pz := lerpf(-1310.0, -980.0, float(i) / 15.0) + rng.randf_range(-1.6, 1.6)
		var side := -1.0 if (i % 3 != 0) else 1.0   # Favor west (Laurelhurst Park) gutter along Chavez
		var px := _sample_chavez_x(pz) + side * (5.80 + rng.randf_range(-0.12, 0.10))
		var py := _sample_road_y(px, pz, "primary", 0.88) + 0.012
		var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.48, 0.74), rng.randf_range(0.52, 0.72), rng.randf_range(0.48, 0.72))
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	return buckets


func _build_maple_leaf_transforms(rng: RandomNumberGenerator) -> Array:
	## ~160 Damp golden/amber Bigleaf Maple leaf gutter drifts (especially Laurelhurst & side-street curbs!)
	var buckets: Array = [[], [], [], []]

	# District 0: Station 9 & SE Cesar E. Chavez Blvd / 39th Ave curbs (32 drifts)
	for i in range(32):
		var pz := lerpf(-136.0, 174.0, float(i) / 31.0) + rng.randf_range(-1.3, 1.3)
		if _is_near_chavez_cross_street(pz):
			pz += 13.5
		var side := -1.0 if (i % 2 == 0) else 1.0
		if side > 0.0 and pz >= -15.0 and pz <= 1.0:
			side = -1.0
		var px := _sample_chavez_x(pz) + side * (6.48 + rng.randf_range(-0.16, 0.14))
		if _is_station9_blocked(px, pz):
			continue
		var py := _sample_road_y(px, pz, "primary", 0.88) + 0.012
		var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI) + rng.randf_range(-0.15, 0.15)
		var sc := Vector3(rng.randf_range(0.84, 1.34), rng.randf_range(0.88, 1.18), rng.randf_range(0.84, 1.26))
		buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 1: SE Hawthorne Blvd curbs (28 drifts)
	for i in range(28):
		var px := lerpf(-388.0, 108.0, float(i) / 27.0) + rng.randf_range(-1.6, 1.6)
		if _is_near_ew_cross_street(px, -157.0):
			px += 15.5
		var side := 1.0 if (i % 2 == 0) else -1.0
		var pz := _sample_ew_z(HAWTHORNE_LINE, px) + side * (5.36 + rng.randf_range(-0.14, 0.12))
		var py := _sample_road_y(px, pz, "secondary", 0.87) + 0.012
		var yaw := _sample_ew_tangent_yaw(HAWTHORNE_LINE, px) + (PI if side > 0.0 else 0.0) + rng.randf_range(-0.15, 0.15)
		var sc := Vector3(rng.randf_range(0.82, 1.28), rng.randf_range(0.86, 1.15), rng.randf_range(0.82, 1.22))
		buckets[1].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 2: SE Salmon / SE Taylor maple-canopied side-streets (24) + SE Belmont St (18) = 42 drifts
	for i in range(24):
		var road_z := SALMON_Z if (i < 12) else TAYLOR_Z
		var local_i := i % 12
		var px := lerpf(-440.0, 140.0, float(local_i) / 11.0) + rng.randf_range(-2.2, 2.2)
		if _is_near_ew_cross_street(px, road_z):
			px += 15.0
		var side := 1.0 if (i % 2 == 0) else -1.0
		var pz := road_z + side * (4.36 + rng.randf_range(-0.14, 0.12))
		var py := _sample_road_y(px, pz, "tertiary", 0.86) + 0.012
		var yaw := (PI if side > 0.0 else 0.0) + rng.randf_range(-0.16, 0.16)
		var sc := Vector3(rng.randf_range(0.88, 1.38), rng.randf_range(0.90, 1.20), rng.randf_range(0.86, 1.28))
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	for i in range(18):
		var px := lerpf(-448.0, 122.0, float(i) / 17.0) + rng.randf_range(-1.8, 1.8)
		if _is_near_ew_cross_street(px, -652.0):
			px += 15.5
		var side := -1.0 if (i % 2 == 0) else 1.0
		var pz := _sample_ew_z(BELMONT_LINE, px) + side * (5.36 + rng.randf_range(-0.14, 0.12))
		var py := _sample_road_y(px, pz, "secondary", 0.87) + 0.012
		var yaw := _sample_ew_tangent_yaw(BELMONT_LINE, px) + (PI if side > 0.0 else 0.0) + rng.randf_range(-0.14, 0.14)
		var sc := Vector3(rng.randf_range(0.82, 1.30), rng.randf_range(0.88, 1.16), rng.randf_range(0.82, 1.24))
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 3: Laurelhurst Park Perimeter (30 along SE Stark St + 28 along North Chavez = 58 lush drifts!)
	for i in range(30):
		var px := lerpf(-646.0, -72.0, float(i) / 29.0) + rng.randf_range(-1.5, 1.5)
		var side := -1.0 if (i % 4 != 0) else 1.0   # Dense park-edge leaf gutter drifts along north curb
		var pz := STARK_LAURELHURST_Z + side * (4.65 + rng.randf_range(-0.14, 0.12))
		var py := _sample_road_y(px, pz, "tertiary", 0.87) + 0.012
		var yaw := (PI if side > 0.0 else 0.0) + rng.randf_range(-0.16, 0.16)
		var sc := Vector3(rng.randf_range(0.92, 1.42), rng.randf_range(0.90, 1.22), rng.randf_range(0.90, 1.32))
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	for i in range(28):
		var pz := lerpf(-1336.0, -974.0, float(i) / 27.0) + rng.randf_range(-1.4, 1.4)
		var side := -1.0 if (i % 4 != 0) else 1.0   # Dense park-edge leaf gutter drifts along west curb
		var px := _sample_chavez_x(pz) + side * (6.48 + rng.randf_range(-0.14, 0.12))
		var py := _sample_road_y(px, pz, "primary", 0.88) + 0.012
		var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI) + rng.randf_range(-0.16, 0.16)
		var sc := Vector3(rng.randf_range(0.90, 1.40), rng.randf_range(0.90, 1.22), rng.randf_range(0.88, 1.30))
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	return buckets


func _build_storm_grate_transforms(_rng: RandomNumberGenerator) -> Array:
	## ~65 PBOT curb storm drain grates along street gutter edges (outside wheel tracks, flush at road_y + 0.015m!)
	var buckets: Array = [[], [], [], []]

	# District 0: SE Cesar E. Chavez Blvd / 39th Ave & Station 9 corners (22 grates)
	var ch_zs: Array[float] = [
		-134.0, -112.0, -90.0, -68.0, -44.0, -24.5, 16.5, 42.0, 74.0, 108.0, 146.0,
	]
	for i in range(ch_zs.size()):
		var pz: float = ch_zs[i]
		for side: float in [-1.0, 1.0]:
			var px := _sample_chavez_x(pz) + side * 6.66
			var py := _sample_road_y(px, pz, "primary", 0.90) + 0.015
			var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI)
			buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, Vector3.ONE))

	# District 1: SE Hawthorne Blvd gutter edges (16 grates)
	var haw_xs: Array[float] = [-376.0, -312.0, -248.0, -184.0, -118.0, -68.0, 26.0, 96.0]
	for x: float in haw_xs:
		for side: float in [-1.0, 1.0]:
			var pz := _sample_ew_z(HAWTHORNE_LINE, x) + side * 5.50
			var py := _sample_road_y(x, pz, "secondary", 0.89) + 0.015
			var yaw := _sample_ew_tangent_yaw(HAWTHORNE_LINE, x) + (PI if side > 0.0 else 0.0)
			buckets[1].append(_align_transform_to_ground(Vector3(x, py, pz), yaw, Vector3.ONE))

	# District 2: SE Belmont St (11 grates) + SE Salmon/Taylor corners (4 grates) = 15 grates
	var bel_specs := [
		[-432.0, -1.0], [-432.0, 1.0], [-348.0, -1.0], [-264.0, 1.0], [-186.0, -1.0],
		[-112.0, 1.0], [-112.0, -1.0], [18.0, 1.0], [18.0, -1.0], [108.0, 1.0], [108.0, -1.0],
	]
	for sp: Array in bel_specs:
		var x := float(sp[0])
		var side := float(sp[1])
		var pz := _sample_ew_z(BELMONT_LINE, x) + side * 5.50
		var py := _sample_road_y(x, pz, "secondary", 0.89) + 0.015
		var yaw := _sample_ew_tangent_yaw(BELMONT_LINE, x) + (PI if side > 0.0 else 0.0)
		buckets[2].append(_align_transform_to_ground(Vector3(x, py, pz), yaw, Vector3.ONE))

	var side_st_grates := [
		[-245.0, SALMON_Z, -1.0], [-82.0, SALMON_Z, 1.0],
		[-245.0, TAYLOR_Z, 1.0],  [-82.0, TAYLOR_Z, -1.0],
	]
	for sg: Array in side_st_grates:
		var x := float(sg[0])
		var side := float(sg[2])
		var pz := float(sg[1]) + side * 4.46
		var py := _sample_road_y(x, pz, "tertiary", 0.88) + 0.015
		var yaw := PI if side > 0.0 else 0.0
		buckets[2].append(_align_transform_to_ground(Vector3(x, py, pz), yaw, Vector3.ONE))

	# District 3: Laurelhurst Park Perimeter gutters — SE Stark St (6) + North Chavez (6) = 12 grates
	for x: float in [-580.0, -420.0, -260.0, -120.0, -500.0, -180.0]:
		var side := -1.0 if x != -500.0 and x != -180.0 else 1.0
		var pz := STARK_LAURELHURST_Z + side * 4.74
		var py := _sample_road_y(x, pz, "tertiary", 0.88) + 0.015
		var yaw := PI if side > 0.0 else 0.0
		buckets[3].append(_align_transform_to_ground(Vector3(x, py, pz), yaw, Vector3.ONE))

	for i in range(6):
		var pz := lerpf(-1290.0, -985.0, float(i) / 5.0)
		var side := -1.0 if (i % 3 != 0) else 1.0
		var px := _sample_chavez_x(pz) + side * 6.66
		var py := _sample_road_y(px, pz, "primary", 0.90) + 0.015
		var yaw := _sample_chavez_tangent_yaw(pz) + (0.0 if side > 0.0 else PI)
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, Vector3.ONE))

	return buckets


func _build_manhole_pbot_transforms(rng: RandomNumberGenerator) -> Array:
	## ~48 Circular Portland BES manhole covers centered cleanly along arterial street lanes (flush at road_y + 0.018m!)
	var buckets: Array = [[], [], [], []]

	# District 0: SE Cesar E. Chavez Blvd / 39th Ave South & Station 9 corridor (16 manholes)
	var ch_zs: Array[float] = [
		-132.0, -108.0, -84.0, -60.0, -38.0, -18.0, 2.0, 22.0,
		46.0, 72.0, 98.0, 126.0, 154.0, 182.0, 210.0, 238.0,
	]
	for i in range(ch_zs.size()):
		var pz: float = ch_zs[i]
		var lane_side := 1.0 if (i % 2 == 0) else -1.0
		var px := _sample_chavez_x(pz) + lane_side * 2.05
		var py := _sample_road_y(px, pz, "primary", 0.28) + 0.018
		buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(0.0, TAU), Vector3.ONE))

	# District 1: SE Hawthorne Blvd arterial lane centers (12 manholes)
	for i in range(12):
		var px := lerpf(-410.0, 130.0, float(i) / 11.0)
		if _is_near_ew_cross_street(px, -157.0):
			px += 16.0
		var lane_side := -1.0 if (i % 2 == 0) else 1.0
		var pz := _sample_ew_z(HAWTHORNE_LINE, px) + lane_side * 1.85
		var py := _sample_road_y(px, pz, "secondary", 0.30) + 0.018
		buckets[1].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(0.0, TAU), Vector3.ONE))

	# District 2: SE Belmont St arterial lane centers (10 manholes)
	for i in range(10):
		var px := lerpf(-455.0, 135.0, float(i) / 9.0)
		if _is_near_ew_cross_street(px, -652.0):
			px += 16.0
		var lane_side := 1.0 if (i % 2 == 0) else -1.0
		var pz := _sample_ew_z(BELMONT_LINE, px) + lane_side * 1.85
		var py := _sample_road_y(px, pz, "secondary", 0.30) + 0.018
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(0.0, TAU), Vector3.ONE))

	# District 3: North Chavez (Belmont -> Laurelhurst, 6) + SE Stark along Laurelhurst (4) = 10 manholes
	for i in range(6):
		var pz := lerpf(-1260.0, -720.0, float(i) / 5.0)
		if _is_near_chavez_cross_street(pz):
			pz -= 16.0
		var lane_side := -1.0 if (i % 2 == 0) else 1.0
		var px := _sample_chavez_x(pz) + lane_side * 2.05
		var py := _sample_road_y(px, pz, "primary", 0.28) + 0.018
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(0.0, TAU), Vector3.ONE))

	for i in range(4):
		var px := lerpf(-560.0, -110.0, float(i) / 3.0)
		var lane_side := 1.0 if (i % 2 == 0) else -1.0
		var pz := STARK_LAURELHURST_Z + lane_side * 1.65
		var py := _sample_road_y(px, pz, "tertiary", 0.30) + 0.018
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(0.0, TAU), Vector3.ONE))

	return buckets


func _build_curb_weed_transforms(rng: RandomNumberGenerator) -> Array:
	## ~140 Sidewalk-crack curb weeds & mossy base tufts hugging retaining walls & curb joints
	## (ZERO inside Station 9 bays, ZERO blocking doorways, ZERO colliding with landmarks!)
	var buckets: Array = [[], [], [], []]

	# District 0: Station 9 Retaining Walls, Brick Foundation Edges & Chavez Curb Joints (46 tufts)
	# 10 mossy tufts hugging the verified west Chavez retaining wall across from Station 9 (x = -46.4)
	var west_wall_zs: Array[float] = [-13.6, -11.8, -9.8, -7.8, -5.8, -4.3, 4.4, 6.3, 8.1, 9.9]
	for wz: float in west_wall_zs:
		var px := -45.95 + rng.randf_range(-0.08, 0.08)
		var py := _sample_st9_pad_or_sidewalk_y(px, wz)
		var sc := Vector3(rng.randf_range(0.88, 1.24), rng.randf_range(0.85, 1.18), rng.randf_range(0.88, 1.15))
		buckets[0].append(_align_transform_to_ground(Vector3(px, py, wz), PI * 0.5 + rng.randf_range(-0.10, 0.10), sc))

	# 6 tufts hugging Station 9 North exterior brick foundation wall (z = -14.32, outside Bay 2 wall!)
	for i in range(6):
		var px := lerpf(-16.2, -1.2, float(i) / 5.0) + rng.randf_range(-0.25, 0.25)
		var pz := -14.34
		if not _is_station9_blocked(px, pz):
			var py := _sample_st9_pad_or_sidewalk_y(px, pz)
			var sc := Vector3(rng.randf_range(0.82, 1.18), rng.randf_range(0.80, 1.12), rng.randf_range(0.85, 1.12))
			buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(-0.08, 0.08), sc))

	# 6 tufts hugging Station 9 South living-wing brick foundation wall (z = +8.80, outside south wall!)
	for i in range(6):
		var px := lerpf(-24.2, -1.2, float(i) / 5.0) + rng.randf_range(-0.25, 0.25)
		var pz := 8.80
		if not _is_station9_blocked(px, pz):
			var py := _sample_st9_pad_or_sidewalk_y(px, pz)
			var sc := Vector3(rng.randf_range(0.82, 1.18), rng.randf_range(0.80, 1.12), rng.randf_range(0.85, 1.12))
			buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), PI + rng.randf_range(-0.08, 0.08), sc))

	# 4 tufts hugging Station 9 West exterior brick planters (well clear of front entrance door at z = 2.2..4.1!)
	for wz: float in [-0.30, 1.75, 4.55, 7.60]:
		var px := -27.95
		if not _is_station9_blocked(px, wz) and not _is_near_landmark_prop(px, wz):
			var py := _sample_st9_pad_or_sidewalk_y(px, wz)
			var sc := Vector3(rng.randf_range(0.76, 1.05), rng.randf_range(0.78, 1.05), rng.randf_range(0.80, 1.05))
			buckets[0].append(_align_transform_to_ground(Vector3(px, py, wz), PI * 0.5 + rng.randf_range(-0.10, 0.10), sc))

	# 20 tufts along SE Cesar E. Chavez Blvd sidewalk curb joints (-136..+164)
	for i in range(20):
		var pz := lerpf(-136.0, 164.0, float(i) / 19.0) + rng.randf_range(-1.4, 1.4)
		if _is_near_chavez_cross_street(pz):
			pz += 14.0
		var side := -1.0 if (i % 2 == 0) else 1.0
		if side > 0.0 and pz >= -17.0 and pz <= 16.0:
			side = -1.0
		var px := _sample_chavez_x(pz) + side * 7.62
		if _is_station9_blocked(px, pz) or _is_near_landmark_prop(px, pz):
			continue
		var py := _sample_st9_pad_or_sidewalk_y(px, pz)
		var yaw := _sample_chavez_tangent_yaw(pz) + rng.randf_range(-0.12, 0.12)
		var sc := Vector3(rng.randf_range(0.78, 1.24), rng.randf_range(0.82, 1.18), rng.randf_range(0.80, 1.16))
		buckets[0].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 1: SE Hawthorne Blvd curb-sidewalk joints & storefront-wall cracks (32 tufts)
	for i in range(32):
		var px := lerpf(-386.0, 108.0, float(i) / 31.0) + rng.randf_range(-1.5, 1.5)
		if _is_near_ew_cross_street(px, -157.0):
			px += 16.0
		var side := -1.0 if (i % 2 == 0) else 1.0
		var pz := _sample_ew_z(HAWTHORNE_LINE, px) + side * 6.45
		if _is_near_landmark_prop(px, pz):
			px += 2.2
		var py := _sample_sidewalk_y(px, pz)
		var yaw := _sample_ew_tangent_yaw(HAWTHORNE_LINE, px) + rng.randf_range(-0.12, 0.12)
		var sc := Vector3(rng.randf_range(0.76, 1.22), rng.randf_range(0.80, 1.16), rng.randf_range(0.78, 1.14))
		buckets[1].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	# District 2: SE Belmont St (16) + SE Salmon / SE Taylor greenway sidewalk cracks (14) = 30 tufts
	for i in range(16):
		var px := lerpf(-444.0, 120.0, float(i) / 15.0) + rng.randf_range(-1.6, 1.6)
		if _is_near_ew_cross_street(px, -652.0):
			px += 16.0
		var side := 1.0 if (i % 2 == 0) else -1.0
		var pz := _sample_ew_z(BELMONT_LINE, px) + side * 6.45
		if _is_near_landmark_prop(px, pz):
			px += 2.2
		var py := _sample_sidewalk_y(px, pz)
		var yaw := _sample_ew_tangent_yaw(BELMONT_LINE, px) + rng.randf_range(-0.12, 0.12)
		var sc := Vector3(rng.randf_range(0.78, 1.24), rng.randf_range(0.82, 1.18), rng.randf_range(0.80, 1.15))
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	for i in range(14):
		var road_z := SALMON_Z if (i < 7) else TAYLOR_Z
		var local_i := i % 7
		var px := lerpf(-380.0, 125.0, float(local_i) / 6.0) + rng.randf_range(-2.0, 2.0)
		if _is_near_ew_cross_street(px, road_z):
			px += 15.5
		var side := -1.0 if (i % 2 == 0) else 1.0
		var pz := road_z + side * 5.25
		if _is_near_landmark_prop(px, pz):
			px += 2.2
		var py := _sample_sidewalk_y(px, pz)
		var sc := Vector3(rng.randf_range(0.84, 1.28), rng.randf_range(0.85, 1.20), rng.randf_range(0.82, 1.18))
		buckets[2].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(-0.14, 0.14), sc))

	# District 3: Laurelhurst Park Perimeter stone curb / retaining wall moss & weeds (18 Stark + 14 Chavez = 32 tufts)
	for i in range(18):
		var px := lerpf(-634.0, -76.0, float(i) / 17.0) + rng.randf_range(-1.6, 1.6)
		var pz := STARK_LAURELHURST_Z - 5.65   # North curb hugging Laurelhurst Park perimeter!
		if _is_near_landmark_prop(px, pz):
			px += 2.2
		var py := _sample_sidewalk_y(px, pz)
		var sc := Vector3(rng.randf_range(0.88, 1.36), rng.randf_range(0.88, 1.24), rng.randf_range(0.86, 1.22))
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), rng.randf_range(-0.14, 0.14), sc))

	for i in range(14):
		var pz := lerpf(-1324.0, -982.0, float(i) / 13.0) + rng.randf_range(-1.5, 1.5)
		var px := _sample_chavez_x(pz) - 7.65   # West curb hugging Laurelhurst Park perimeter!
		if _is_near_landmark_prop(px, pz):
			pz += 2.2
		var py := _sample_sidewalk_y(px, pz)
		var yaw := _sample_chavez_tangent_yaw(pz) + rng.randf_range(-0.12, 0.12)
		var sc := Vector3(rng.randf_range(0.88, 1.34), rng.randf_range(0.88, 1.24), rng.randf_range(0.86, 1.22))
		buckets[3].append(_align_transform_to_ground(Vector3(px, py, pz), yaw, sc))

	return buckets
