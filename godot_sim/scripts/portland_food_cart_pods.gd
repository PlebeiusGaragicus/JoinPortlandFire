class_name PortlandFoodCartPods
extends Node3D
## V11 AUTHENTIC EASTSIDE PORTLAND FOOD CART PODS (Hawthorne Cart Pod + Division Night Market Pod)
##   - 2 curated, verified open-lot Eastside Portland food cart pods:
##       1. Hawthorne Cart Pod (3250 SE Hawthorne Blvd, between SE 32nd & SE 33rd Ave):
##          "POTATO CHAMPION", "PYRO WOOD-FIRED PIZZA", "PDX THAI NOODLES", "CHICKEN & GUNS"
##          + Central Cedar Picnic Pergola + 4 Wooden Picnic Tables + Warm Glowing Fire Pit Table
##       2. Division Night Market Pod (3750 SE Division St, between SE 37th & SE 38th Ave):
##          "PORTLAND TACOS", "RAMEN EXPRESS", "STUMPTOWN ESPRESSO", "BIER & PRETZEL"
##          + Covered Rain Canopy + 4 Wooden Picnic Tables + Chalkboard A-Frame Menus + Fire Pit Table
##   - Programmatically validates every cart & structure against WorldData traffic lanes + OSM arterial
##     centerlines and sim_v4_instances.json building footprints (>= 1.5 m clear of road edges, >= 1.2 m clear of buildings).
##   - Auto-syncs neon menu glow, serving-window warmth, fire-pit embers & catenary Edison string lights
##     to weather_ctrl.night_factor (subtle by day, blazing cyberpunk amber/magenta/teal at night!).
##   - Ultra-lean Apple M2 Metal Forward+ GPU budget:
##       * Shared vertex-colored PBR & metallic materials + MultiMesh Edison bulbs & picnic slats
##       * Shader-animated rising kitchen exhaust steam & fire-pit wisps on Layer 4 (value 8, mirror-excluded)
##       * Max 1 shadowless OmniLight3D per pod (distance-faded by 120 m, disabled by day)
##       * Strict visibility_range_end: 160 m main pods, 140 m Edison bulbs, 120 m micro-details & steam
##       * Solid Layer-5 colliders (collision_layer = 16) on all carts, tables, fire pits & posts
##
## Usage (in main.gd after WeatherLightingController and terrain are loaded):
##   var cart_pods := PortlandFoodCartPods.new()
##   add_child(cart_pods)
##   cart_pods.setup(world_data, weather_ctrl, v5_inst)   # v5_inst optional

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const VISUAL_LAYER: int = 1
const STEAM_LAYER: int = 8                 # Layer 4 (1 << 3): drawn on main cameras, skipped by Engine 9 mirrors (1 | 2)
const COLLIDER_LAYER: int = 16             # Layer 5 (1 << 4): solid urban props collider (player & Engine 9 collide)

const POD_CULL_M: float = 160.0
const BULB_CULL_M: float = 90.0            # Strict <= 90 m cull for evening string-light bulbs & glow halos!
const HALO_CULL_M: float = 90.0
const STEAM_CULL_M: float = 90.0           # Strict <= 90 m cull for vent-hood & fire-pit steam wisps!
const LIGHT_CULL_M: float = 90.0           # Strict <= 90 m cull for pod ambiance OmniLight3D!
const DETAIL_CULL_M: float = 120.0
const CULL_MARGIN_M: float = 8.0
const ACTIVE_DIST_M: float = 230.0
const UPDATE_INTERVAL: float = 0.25

const MIN_BLD_CLEARANCE: float = 1.25
const MIN_HERO_CLEARANCE: float = 1.25
const MIN_ROAD_CLEARANCE: float = 1.55

## Verified OSM road segments near both pod neighborhoods [ax, az, bx, bz, half_width_m]
## Used alongside WorldData.traffic_lanes (which omits central SE Division St).
const LOCAL_ROAD_SEGS: Array = [
	# SE Hawthorne Blvd (secondary, curb half-width 6.5 m) & intersecting 32nd-34th Aves
	[-860.0, -158.7, -565.5, -158.0, 6.5],
	[-809.3, -240.0, -809.3, -80.0, 4.8],
	[-726.4, -240.0, -726.4, -80.0, 4.8],
	[-673.7, -240.0, -673.7, -80.0, 4.8],
	# SE Division St (secondary, curb half-width 6.5 m), nearby avenues & east service driveway
	[-563.9, 650.8, -79.3, 651.9, 6.5],
	[-263.6, 560.0, -263.6, 720.0, 4.8],
	[-167.1, 629.2, -167.1, 651.6, 2.5],
	[-147.9, 560.0, -147.9, 720.0, 4.8],
]

## Rising kitchen-exhaust steam shader: ultra-soft wispy wind-curled steam, mirror-excluded, strictly culled <= 90 m!
const STEAM_SHADER: String = """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled;

uniform vec3 steam_tint : source_color = vec3(0.92, 0.90, 0.88);
uniform vec3 warm_tint : source_color = vec3(1.0, 0.68, 0.42);
uniform float warm_mix = 0.25;
uniform float opacity = 0.14;
uniform vec2 wind_drift = vec2(0.18, 0.06);
uniform float fade_start_m = 66.0;
uniform float fade_end_m = 90.0;

float h21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}
float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x),
		mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x),
		f.y
	);
}

varying float v_seed;
varying float v_warm;
varying float v_cam_dist;

void vertex() {
	v_seed = COLOR.r * 37.0;
	v_warm = COLOR.g;
	vec3 wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_cam_dist = distance(wpos, CAMERA_POSITION_WORLD);
	if (v_cam_dist > fade_end_m + 2.0) {
		VERTEX = vec3(0.0);
	} else {
		float h = 1.0 - UV.y;
		float h_curve = pow(max(h, 0.0001), 1.28);
		float curl_a = sin(TIME * 1.22 + h * 4.2 + v_seed) * 0.24 * h_curve;
		float curl_b = cos(TIME * 0.84 + h * 6.4 - v_seed * 1.6) * 0.15 * h * h;
		float flare = (UV.x - 0.5) * h * 0.92;
		VERTEX.x += wind_drift.x * h_curve * 1.95 + curl_a + flare;
		VERTEX.z += wind_drift.y * h_curve * 1.95 + curl_b;
	}
}

void fragment() {
	float dist_fade = 1.0 - smoothstep(fade_start_m, fade_end_m, v_cam_dist);
	if (dist_fade <= 0.005) {
		ALPHA = 0.0;
		discard;
	}
	float h = 1.0 - UV.y;
	float edge_x = clamp(1.0 - abs(UV.x * 2.0 - 1.0), 0.0, 1.0);
	float t = TIME * (0.54 + 0.26 * v_warm);
	// Domain-warped 3-octave wispy culinary steam turbulence
	vec2 p = vec2(UV.x * 2.5 + v_seed + sin(h * 3.6 - t * 0.72) * 0.26, h * 2.35 - t);
	float n1 = vnoise(p);
	float n2 = vnoise(p * 2.15 + vec2(n1 * 0.82 - v_seed * 0.4, -t * 0.62));
	float n3 = vnoise(p * 4.25 + vec2(v_seed * 0.3, -t * 1.10));
	float plume = n1 * 0.52 + n2 * 0.33 + n3 * 0.15;

	// Soft collar emergence + feathered edge & Fresnel dissolve (eliminates crossed-quad bars!)
	float v_fade = smoothstep(0.0, 0.26, h) * (1.0 - smoothstep(0.38, 1.0, h));
	float x_fade = pow(max(edge_x, 0.0001), 2.25);
	float ndv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float view_soft = smoothstep(0.14, 0.66, ndv);

	float wisp = smoothstep(0.32, 0.86, plume + (edge_x - 0.5) * 0.20) * v_fade * x_fade * view_soft * dist_fade;
	vec3 col = mix(steam_tint, warm_tint, clamp(warm_mix * (1.0 - h * 0.35) + v_warm * (1.0 - h * 0.52), 0.0, 1.0));
	ALBEDO = col;
	ALPHA = clamp(wisp * opacity * (1.0 + v_warm * 0.20), 0.0, 0.16);
}
"""

## Warm 2400K Edison string-light evening glow halo (billboard sprite per bulb, mirror-excluded, strictly <= 90 m!)
const BULB_HALO_SHADER: String = """
shader_type spatial;
render_mode blend_add, unshaded, cull_disabled, depth_draw_never, shadows_disabled;

uniform vec3 halo_color : source_color = vec3(1.0, 0.72, 0.34);
uniform float halo_strength = 0.0;
uniform float fade_start_m = 64.0;
uniform float fade_end_m = 90.0;

varying float v_phase;
varying float v_cam_dist;

void vertex() {
	v_phase = INSTANCE_CUSTOM.x * 6.2831853;
	vec3 center_w = (MODEL_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	v_cam_dist = distance(center_w, CAMERA_POSITION_WORLD);
	if (halo_strength <= 0.005 || v_cam_dist > fade_end_m + 2.0) {
		VERTEX = vec3(0.0);
	} else {
		// Camera-facing billboard quad in world space (Metal 4.0 & WebGL2 safe)
		float breathe = 0.94 + 0.06 * sin(TIME * 2.1 + v_phase);
		vec3 world_p = center_w + (INV_VIEW_MATRIX[0].xyz * VERTEX.x + INV_VIEW_MATRIX[1].xyz * VERTEX.y) * breathe;
		VERTEX = (inverse(MODEL_MATRIX) * vec4(world_p, 1.0)).xyz;
	}
}

void fragment() {
	float dist_fade = 1.0 - smoothstep(fade_start_m, fade_end_m, v_cam_dist);
	if (dist_fade <= 0.005 || halo_strength <= 0.005) {
		ALPHA = 0.0;
		discard;
	}
	vec2 q = UV * 2.0 - 1.0;
	float r2 = dot(q, q);
	if (r2 >= 1.0) {
		ALPHA = 0.0;
		discard;
	}
	float core = exp(-r2 * 8.5) * 0.55;
	float corona = pow(max(1.0 - r2, 0.0001), 2.8) * 0.45;
	float shimmer = 0.92 + 0.08 * sin(TIME * 3.4 + v_phase * 1.7);
	float glow = (core + corona) * halo_strength * dist_fade * shimmer;
	ALBEDO = halo_color;
	ALPHA = clamp(glow, 0.0, 0.55);
}
"""

var world_data: WorldData
var weather_ctrl: WeatherLightingController

var pod_count: int = 0
var cart_count: int = 0
var min_building_clearance_m: float = 999.0
var min_hero_clearance_m: float = 999.0
var min_road_clearance_m: float = 999.0
var cart_world_positions: Array[Vector3] = []
var pod_stats: Dictionary = {}

var _pod_centers: Array[Vector3] = []
var _pod_lights: Array[OmniLight3D] = []
var _pod_light_peaks: Array[float] = []
var _pod_halo_nodes: Array[MultiMeshInstance3D] = []
var _pod_steam_nodes: Array[MeshInstance3D] = []

# Shared materials (minimizes draw calls & GPU state switches)
var _mat_matte: StandardMaterial3D
var _mat_ground_pad: StandardMaterial3D
var _mat_metal: StandardMaterial3D
var _mat_canopy_poly: StandardMaterial3D
var _mat_slate: StandardMaterial3D
var _mat_chalk_text: StandardMaterial3D
var _mat_bulb: StandardMaterial3D
var _mat_bulb_halo: ShaderMaterial
var _mat_window_glow: StandardMaterial3D
var _mat_ember_glow: StandardMaterial3D
var _mat_slat_wood: StandardMaterial3D
var _neon_mats: Dictionary = {}            # color key -> StandardMaterial3D
var _steam_mat: ShaderMaterial
var _text_cache: Dictionary = {}

# Local footprint, hero shell_cut & road obstacle caches (scoped to pod neighborhoods)
var _blds: Array[Dictionary] = []
var _hero_rects: Array[Rect2] = []
var _roads: Array[Array] = []              # [Vector2 a, Vector2 b, float half_w]

var _tick: float = 1.0
var _last_night: float = -1.0
var _last_evening: float = -1.0
var _last_wet: float = -1.0
var _last_wind: Vector2 = Vector2(999.0, 999.0)
var _is_setup: bool = false


func setup(wd: WorldData, wx: WeatherLightingController = null, instances_dict: Dictionary = {}) -> void:
	if _is_setup:
		return
	if wd == null:
		push_warning("PortlandFoodCartPods: WorldData missing")
		return
	_is_setup = true
	name = "Portland_Food_Cart_Pods"
	world_data = wd
	weather_ctrl = wx

	_build_shared_materials()
	_collect_local_obstacles(instances_dict)

	var specs := _get_pod_specs()
	var total_bulbs := 0
	var total_tables := 0
	var total_chalkboards := 0
	var total_steam_vents := 0

	for spec: Dictionary in specs:
		var res := _build_pod(spec)
		if bool(res.get("built", false)):
			pod_count += 1
			cart_count += int(res.get("carts", 0))
			total_bulbs += int(res.get("bulbs", 0))
			total_tables += int(res.get("tables", 0))
			total_chalkboards += int(res.get("chalkboards", 0))
			total_steam_vents += int(res.get("steam_vents", 0))
			_pod_centers.append(res["center"] as Vector3)

	pod_stats = {
		"pods": pod_count,
		"carts": cart_count,
		"edison_bulbs": total_bulbs,
		"picnic_tables": total_tables,
		"chalkboards": total_chalkboards,
		"steam_vents": total_steam_vents,
		"min_building_clearance_m": snappedf(min_building_clearance_m, 0.01),
		"min_hero_clearance_m": snappedf(min_hero_clearance_m, 0.01),
		"min_road_clearance_m": snappedf(min_road_clearance_m, 0.01),
		"evening_vfx_cull_m": BULB_CULL_M,
	}

	_sync_lighting(true)
	print("  PortlandFoodCartPods: %d pods, %d carts, %d Edison bulbs, %d picnic tables, %d chalkboards, %d steam vents | min clear bld=%.2fm hero=%.2fm road=%.2fm" % [
		pod_count, cart_count, total_bulbs, total_tables, total_chalkboards, total_steam_vents,
		min_building_clearance_m, min_hero_clearance_m, min_road_clearance_m])


func get_pod_centers() -> Array[Vector3]:
	return _pod_centers.duplicate()


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_tick += delta
	if _tick < UPDATE_INTERVAL:
		return
	_tick = 0.0
	_sync_lighting(false)


# ---------------------------------------------------------------------------------------
# 1. POD SPECIFICATIONS (Verified flat open lots on SE Hawthorne & SE Division!)
# ---------------------------------------------------------------------------------------
func _get_pod_specs() -> Array[Dictionary]:
	# Facing conventions: yaw = 0 -> cart serving window faces local +Z (South);
	# yaw = PI/2 -> faces +X (East); yaw = -PI/2 -> faces -X (West); yaw = PI -> faces -Z (North).
	return [
		{
			"id": "Hawthorne_Cart_Pod",
			"title": "HAWTHORNE CART POD",
			"subtitle": "SE 32ND & HAWTHORNE  •  OPEN LATE",
			"center": Vector2(-752.0, -138.5),
			"pad_size": Vector2(10.0, 19.6),
			"arch_pos": Vector2(-752.0, -148.4),
			"arch_yaw": PI,                      # Faces North toward SE Hawthorne Blvd
			"arch_span": 7.2,
			"arch_neon": "magenta",
			"shelter_kind": "pergola",
			"shelter_center": Vector2(-752.0, -138.7),
			"shelter_size": Vector2(3.3, 15.0),
			"fire_pit": Vector2(-752.0, -138.7),
			"light_pos": Vector2(-752.0, -138.7),
			"light_color": Color(1.0, 0.72, 0.38),
			"light_energy": 3.4,
			"light_range": 17.0,
			"picnic_tables": [
				{"pos": Vector2(-752.0, -144.6), "yaw": PI * 0.5},
				{"pos": Vector2(-752.0, -141.4), "yaw": PI * 0.5},
				{"pos": Vector2(-752.0, -136.0), "yaw": PI * 0.5},
				{"pos": Vector2(-752.0, -132.8), "yaw": PI * 0.5},
			],
			"carts": [
				{
					"name": "POTATO CHAMPION",
					"menu": "BELGIAN FRIES • POUTINE\nSATAY • CURRY KETCHUP",
					"chalk": "FRIES $6\nPOUTINE $10\nOPEN TIL 2AM",
					"pos": Vector2(-755.4, -144.2),
					"yaw": PI * 0.5,             # Faces East into central courtyard
					"len": 4.6, "dep": 2.2, "h": 2.75,
					"body_col": Color(0.56, 0.80, 0.74),    # Retro mint-teal
					"lower_col": Color(0.92, 0.88, 0.76),   # Cream skirt
					"stripe_col": Color(0.88, 0.34, 0.12),  # Burnt orange stripe
					"neon": "amber",
					"style": "corrugated",
					"chalkboard": false,
				},
				{
					"name": "PYRO WOOD-FIRED PIZZA",
					"menu": "MARGHERITA • PEPPERONI\nHOT HONEY • 900F OVEN",
					"chalk": "WOOD-FIRED\nWHOLE PIE $16\nSLICE $4.50",
					"pos": Vector2(-755.4, -133.2),
					"yaw": PI * 0.5,
					"len": 4.6, "dep": 2.2, "h": 2.80,
					"body_col": Color(0.68, 0.18, 0.14),    # Brick red
					"lower_col": Color(0.16, 0.15, 0.17),   # Matte charcoal
					"stripe_col": Color(0.92, 0.62, 0.18),  # Copper gold
					"neon": "ruby",
					"style": "oven",
					"chalkboard": false,
				},
				{
					"name": "PDX THAI NOODLES",
					"menu": "PAD THAI • PAD SEE EW\nDRUNKEN NOODLES • CURRY",
					"chalk": "PAD THAI $13\nGREEN CURRY\nTHAI ICED TEA",
					"pos": Vector2(-748.6, -144.2),
					"yaw": -PI * 0.5,            # Faces West into central courtyard
					"len": 4.6, "dep": 2.2, "h": 2.75,
					"body_col": Color(0.12, 0.58, 0.64),    # Vibrant teal
					"lower_col": Color(0.90, 0.36, 0.44),   # Coral lower skirt
					"stripe_col": Color(0.98, 0.84, 0.24),  # Marigold stripe
					"neon": "teal",
					"style": "corrugated",
					"chalkboard": false,
				},
				{
					"name": "CHICKEN & GUNS",
					"menu": "OAK-ROASTED CHICKEN\nAJI SAUCE • LATIN POTATOES",
					"chalk": "1/4 CHICKEN\nAJI VERDE\nFRIED YUCA",
					"pos": Vector2(-748.6, -133.2),
					"yaw": -PI * 0.5,
					"len": 4.6, "dep": 2.2, "h": 2.78,
					"body_col": Color(0.18, 0.17, 0.19),    # Charcoal black
					"lower_col": Color(0.84, 0.64, 0.14),   # Mustard gold
					"stripe_col": Color(0.90, 0.22, 0.18),  # Chili red
					"neon": "magenta",
					"style": "corrugated",
					"chalkboard": false,
				},
			],
		},
		{
			"id": "Division_Night_Market_Pod",
			"title": "DIVISION NIGHT MARKET",
			"subtitle": "SE 37TH & DIVISION  •  FOOD CARTS & BIER",
			"center": Vector2(-180.5, 634.0),
			"pad_size": Vector2(15.6, 16.4),
			"arch_pos": Vector2(-180.5, 642.0),
			"arch_yaw": 0.0,                     # Faces South (+Z) toward SE Division St
			"arch_span": 8.0,
			"arch_neon": "teal",
			"shelter_kind": "canopy",
			"shelter_center": Vector2(-180.5, 634.4),
			"shelter_size": Vector2(7.4, 6.8),
			"fire_pit": Vector2(-180.5, 639.8),
			"light_pos": Vector2(-180.5, 634.8),
			"light_color": Color(1.0, 0.68, 0.42),
			"light_energy": 3.8,
			"light_range": 18.0,
			"picnic_tables": [
				{"pos": Vector2(-182.3, 632.7), "yaw": 0.0},
				{"pos": Vector2(-178.7, 632.7), "yaw": 0.0},
				{"pos": Vector2(-182.3, 636.1), "yaw": 0.0},
				{"pos": Vector2(-178.7, 636.1), "yaw": 0.0},
			],
			"carts": [
				{
					"name": "PORTLAND TACOS",
					"menu": "CARNITAS • AL PASTOR\nELOTE • FRESH HORCHATA",
					"chalk": "TACOS $4\nAL PASTOR\nHORCHATA",
					"pos": Vector2(-184.4, 626.8),
					"yaw": 0.0,                  # Faces South (+Z) into plaza & toward SE Division
					"len": 4.8, "dep": 2.3, "h": 2.80,
					"body_col": Color(0.90, 0.42, 0.14),    # Sunset orange
					"lower_col": Color(0.10, 0.56, 0.58),   # Turquoise skirt
					"stripe_col": Color(0.98, 0.84, 0.22),  # Gold stripe
					"neon": "magenta",
					"style": "corrugated",
					"chalkboard": true,
				},
				{
					"name": "RAMEN EXPRESS",
					"menu": "TONKOTSU • SPICY MISO\nPORK BUNS • GYOZA",
					"chalk": "TONKOTSU $15\nSPICY MISO\nGYOZA $8",
					"pos": Vector2(-176.6, 626.8),
					"yaw": 0.0,
					"len": 4.8, "dep": 2.3, "h": 2.80,
					"body_col": Color(0.74, 0.12, 0.14),    # Deep vermilion red
					"lower_col": Color(0.20, 0.19, 0.21),   # Cast iron
					"stripe_col": Color(0.96, 0.90, 0.78),  # Cream banner band
					"neon": "ruby",
					"style": "corrugated",
					"chalkboard": true,
				},
				{
					"name": "STUMPTOWN ESPRESSO",
					"menu": "HAIR BENDER • OAT LATTE\nCOLD BREW • PASTRIES",
					"chalk": "ESPRESSO\nOAT LATTE $5\nCOLD BREW",
					"pos": Vector2(-187.4, 635.2),
					"yaw": PI * 0.5,             # Faces East into central plaza
					"len": 4.8, "dep": 2.3, "h": 2.72,
					"body_col": Color(0.76, 0.78, 0.80),    # Airstream silver
					"lower_col": Color(0.14, 0.34, 0.24),   # Pacific NW pine green
					"stripe_col": Color(0.94, 0.86, 0.68),  # Warm cream stripe
					"neon": "teal",
					"style": "airstream",
					"chalkboard": true,
				},
				{
					"name": "BIER & PRETZEL",
					"menu": "LOCAL IPA • PILSNER\nWARM PRETZEL & CHEESE",
					"chalk": "PDX IPA $7\nPILSNER $6\nPRETZEL $8",
					"pos": Vector2(-173.6, 635.2),
					"yaw": -PI * 0.5,            # Faces West into central plaza
					"len": 4.8, "dep": 2.3, "h": 2.78,
					"body_col": Color(0.16, 0.24, 0.38),    # Bavarian navy
					"lower_col": Color(0.56, 0.34, 0.16),   # Cedar slat lower skirt
					"stripe_col": Color(0.92, 0.72, 0.24),  # Brass gold stripe
					"neon": "amber",
					"style": "corrugated",
					"chalkboard": true,
				},
			],
		},
	]


# ---------------------------------------------------------------------------------------
# 2. PROGRAMMATIC BUILDING & ROAD CLEARANCE VALIDATION
# ---------------------------------------------------------------------------------------
func _collect_local_obstacles(instances_dict: Dictionary) -> void:
	# Road segments from WorldData.traffic_lanes + local OSM road centerlines
	for seg: Array in LOCAL_ROAD_SEGS:
		_roads.append([Vector2(float(seg[0]), float(seg[1])), Vector2(float(seg[2]), float(seg[3])), float(seg[4])])
	if world_data != null:
		for lane: Dictionary in world_data.traffic_lanes:
			var pts: Array = lane.get("pts", [])
			var hw_name := String(lane.get("hw", "secondary"))
			var hw_w := 6.5 if hw_name in ["primary", "secondary"] else (5.5 if hw_name == "tertiary" else 4.8)
			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				if _near_any_pod_zone((a + b) * 0.5, 140.0):
					_roads.append([a, b, hw_w])

	# Hero landmark shell_cut footprints (zero overlap with hero plazas, stairs, doorways, or buildings!)
	_hero_rects.clear()
	var seen_hero: Dictionary = {}
	for hspec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var cuts_all: Array[Rect2] = []
		if hspec.has("shell_cuts") and hspec["shell_cuts"] is Array:
			for rv: Variant in (hspec["shell_cuts"] as Array):
				if rv is Rect2:
					cuts_all.append(rv as Rect2)
		if hspec.has("shell_cut") and hspec["shell_cut"] is Rect2:
			cuts_all.append(hspec["shell_cut"] as Rect2)
		for hr: Rect2 in cuts_all:
			if hr.size.x <= 0.0 or hr.size.y <= 0.0:
				continue
			if not _near_any_pod_zone(hr.get_center(), 90.0 + maxf(hr.size.x, hr.size.y) * 0.5):
				continue
			var hk := "%.2f,%.2f,%.2f,%.2f" % [hr.position.x, hr.position.y, hr.size.x, hr.size.y]
			if seen_hero.has(hk):
				continue
			seen_hero[hk] = true
			_hero_rects.append(hr)

	# Building OBBs + walkin_colliders from instances_dict or sim_v4_instances.json
	var inst := instances_dict
	if inst.is_empty():
		var f := FileAccess.open(INSTANCES_PATH, FileAccess.READ)
		if f != null:
			var parsed: Variant = JSON.parse_string(f.get_as_text())
			f.close()
			if typeof(parsed) == TYPE_DICTIONARY:
				inst = parsed as Dictionary
	if inst.is_empty():
		return

	for key: String in ["building_obbs", "walkin_colliders"]:
		for b: Array in inst.get(key, []):
			if b.size() < 5:
				continue
			var c := Vector2(float(b[0]), float(b[1]))
			if not _near_any_pod_zone(c, 90.0):
				continue
			var yaw := float(b[4])
			_blds.append({
				"c": c,
				"u": Vector2(cos(yaw), -sin(yaw)),
				"v": Vector2(sin(yaw), cos(yaw)),
				"hu": float(b[2]) * 0.5,
				"hv": float(b[3]) * 0.5,
			})


func _near_any_pod_zone(p: Vector2, rad: float) -> bool:
	return p.distance_to(Vector2(-752.0, -138.5)) < rad or p.distance_to(Vector2(-180.5, 634.0)) < rad


func _building_clearance(p: Vector2) -> float:
	var best := 999.0
	for r: Dictionary in _blds:
		var d := p - (r["c"] as Vector2)
		if d.length_squared() > 3600.0:
			continue
		var du := absf(d.dot(r["u"] as Vector2)) - float(r["hu"])
		var dv := absf(d.dot(r["v"] as Vector2)) - float(r["hv"])
		var dist := maxf(du, dv) if (du <= 0.0 and dv <= 0.0) else Vector2(maxf(du, 0.0), maxf(dv, 0.0)).length()
		if dist < best:
			best = dist
	return best


func _road_edge_clearance(p: Vector2) -> float:
	var best := 999.0
	for seg: Array in _roads:
		var a: Vector2 = seg[0]
		var b: Vector2 = seg[1]
		var hw: float = float(seg[2])
		var ab := b - a
		var l2 := ab.length_squared()
		var t := clampf((p - a).dot(ab) / maxf(l2, 1e-6), 0.0, 1.0)
		var dist := p.distance_to(a + ab * t) - hw
		if dist < best:
			best = dist
	return best


func _hero_clearance(p: Vector2) -> float:
	var best := 999.0
	for r: Rect2 in _hero_rects:
		var dx := maxf(r.position.x - p.x, p.x - r.end.x)
		var dz := maxf(r.position.y - p.y, p.y - r.end.y)
		var dist := maxf(dx, dz) if (dx <= 0.0 and dz <= 0.0) else Vector2(maxf(dx, 0.0), maxf(dz, 0.0)).length()
		if dist < best:
			best = dist
	return best


func _box_hero_margin(center: Vector2, half_ext: Vector2, yaw: float) -> float:
	var c := cos(yaw)
	var s := sin(yaw)
	var ux := Vector2(c, -s)
	var uz := Vector2(s, c)
	var mh := 999.0
	for sx: float in [-1.0, 0.0, 1.0]:
		for sz: float in [-1.0, 0.0, 1.0]:
			var pt := center + ux * (sx * half_ext.x) + uz * (sz * half_ext.y)
			mh = minf(mh, _hero_clearance(pt))
	return mh


func _verify_and_nudge_box(center: Vector2, half_ext: Vector2, yaw: float) -> Vector2:
	## Checks all 4 corners + center against buildings, hero shell_cuts & road edges; nudges inward if needed.
	var best_pos := center
	var best_margin := _box_min_margin(center, half_ext, yaw)
	var best_hero := _box_hero_margin(center, half_ext, yaw)
	if best_margin.x >= MIN_BLD_CLEARANCE and best_margin.y >= MIN_ROAD_CLEARANCE and best_hero >= MIN_HERO_CLEARANCE:
		min_building_clearance_m = minf(min_building_clearance_m, best_margin.x)
		min_hero_clearance_m = minf(min_hero_clearance_m, best_hero)
		min_road_clearance_m = minf(min_road_clearance_m, best_margin.y)
		return center

	# Small spiral nudge search (up to 3.0 m) if any footprint were ever tighter than threshold
	for ring in range(1, 7):
		var step := float(ring) * 0.5
		for k in range(8):
			var ang := float(k) * (TAU / 8.0)
			var cand := center + Vector2(cos(ang), sin(ang)) * step
			var m := _box_min_margin(cand, half_ext, yaw)
			var mh := _box_hero_margin(cand, half_ext, yaw)
			if m.x >= MIN_BLD_CLEARANCE and m.y >= MIN_ROAD_CLEARANCE and mh >= MIN_HERO_CLEARANCE:
				min_building_clearance_m = minf(min_building_clearance_m, m.x)
				min_hero_clearance_m = minf(min_hero_clearance_m, mh)
				min_road_clearance_m = minf(min_road_clearance_m, m.y)
				return cand
			if minf(minf(m.x, m.y), mh) > minf(minf(best_margin.x, best_margin.y), best_hero):
				best_margin = m
				best_hero = mh
				best_pos = cand

	min_building_clearance_m = minf(min_building_clearance_m, best_margin.x)
	min_hero_clearance_m = minf(min_hero_clearance_m, best_hero)
	min_road_clearance_m = minf(min_road_clearance_m, best_margin.y)
	return best_pos


func _box_min_margin(center: Vector2, half_ext: Vector2, yaw: float) -> Vector2:
	var c := cos(yaw)
	var s := sin(yaw)
	var ux := Vector2(c, -s)
	var uz := Vector2(s, c)
	var mb := 999.0
	var mr := 999.0
	for sx: float in [-1.0, 0.0, 1.0]:
		for sz: float in [-1.0, 0.0, 1.0]:
			var pt := center + ux * (sx * half_ext.x) + uz * (sz * half_ext.y)
			mb = minf(mb, _building_clearance(pt))
			mr = minf(mr, _road_edge_clearance(pt))
	return Vector2(mb, mr)


# ---------------------------------------------------------------------------------------
# 3. SHARED MATERIALS
# ---------------------------------------------------------------------------------------
func _build_shared_materials() -> void:
	_mat_matte = StandardMaterial3D.new()
	_mat_matte.resource_name = "FoodPod_Matte_VC"
	_mat_matte.vertex_color_use_as_albedo = true
	_mat_matte.roughness = 0.78
	_mat_matte.metallic = 0.08

	_mat_ground_pad = StandardMaterial3D.new()
	_mat_ground_pad.resource_name = "FoodPod_GroundPad_WetPBR"
	_mat_ground_pad.albedo_color = Color(0.24, 0.23, 0.22)
	_mat_ground_pad.roughness = 0.78
	_mat_ground_pad.metallic = 0.04

	_mat_metal = StandardMaterial3D.new()
	_mat_metal.resource_name = "FoodPod_Metal_VC"
	_mat_metal.vertex_color_use_as_albedo = true
	_mat_metal.roughness = 0.26
	_mat_metal.metallic = 0.86

	_mat_canopy_poly = StandardMaterial3D.new()
	_mat_canopy_poly.resource_name = "FoodPod_PolyCanopy"
	_mat_canopy_poly.albedo_color = Color(0.86, 0.90, 0.92, 0.56)
	_mat_canopy_poly.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_mat_canopy_poly.roughness = 0.28
	_mat_canopy_poly.cull_mode = BaseMaterial3D.CULL_DISABLED

	_mat_slate = StandardMaterial3D.new()
	_mat_slate.resource_name = "FoodPod_ChalkSlate"
	_mat_slate.albedo_color = Color(0.08, 0.09, 0.10)
	_mat_slate.roughness = 0.94

	_mat_chalk_text = StandardMaterial3D.new()
	_mat_chalk_text.resource_name = "FoodPod_ChalkText"
	_mat_chalk_text.albedo_color = Color(0.96, 0.95, 0.88)
	_mat_chalk_text.roughness = 0.88
	_mat_chalk_text.emission_enabled = true
	_mat_chalk_text.emission = Color(0.96, 0.94, 0.86)
	_mat_chalk_text.emission_energy_multiplier = 0.25

	_mat_bulb = StandardMaterial3D.new()
	_mat_bulb.resource_name = "FoodPod_EdisonBulb"
	_mat_bulb.albedo_color = Color(1.0, 0.88, 0.62)
	_mat_bulb.roughness = 0.16
	_mat_bulb.emission_enabled = true
	_mat_bulb.emission = Color(1.0, 0.72, 0.30)
	_mat_bulb.emission_energy_multiplier = 0.45

	var hsh := Shader.new()
	hsh.code = BULB_HALO_SHADER
	_mat_bulb_halo = ShaderMaterial.new()
	_mat_bulb_halo.shader = hsh
	_mat_bulb_halo.set_shader_parameter("halo_color", Color(1.0, 0.72, 0.34))
	_mat_bulb_halo.set_shader_parameter("halo_strength", 0.0)
	_mat_bulb_halo.set_shader_parameter("fade_start_m", 64.0)
	_mat_bulb_halo.set_shader_parameter("fade_end_m", HALO_CULL_M)

	_mat_window_glow = StandardMaterial3D.new()
	_mat_window_glow.resource_name = "FoodPod_ServingWindowGlow"
	_mat_window_glow.albedo_color = Color(1.0, 0.92, 0.76)
	_mat_window_glow.roughness = 0.35
	_mat_window_glow.emission_enabled = true
	_mat_window_glow.emission = Color(1.0, 0.80, 0.50)
	_mat_window_glow.emission_energy_multiplier = 0.45

	_mat_ember_glow = StandardMaterial3D.new()
	_mat_ember_glow.resource_name = "FoodPod_FirePitEmbers"
	_mat_ember_glow.albedo_color = Color(0.95, 0.34, 0.08)
	_mat_ember_glow.roughness = 0.85
	_mat_ember_glow.emission_enabled = true
	_mat_ember_glow.emission = Color(1.0, 0.40, 0.08)
	_mat_ember_glow.emission_energy_multiplier = 1.4

	_mat_slat_wood = StandardMaterial3D.new()
	_mat_slat_wood.resource_name = "FoodPod_PicnicCedarSlat"
	_mat_slat_wood.albedo_color = Color(0.24, 0.14, 0.09)
	_mat_slat_wood.roughness = 0.82

	var neon_palette := {
		"amber": Color(1.0, 0.66, 0.14),
		"magenta": Color(1.0, 0.18, 0.62),
		"teal": Color(0.08, 0.90, 0.94),
		"ruby": Color(1.0, 0.16, 0.14),
	}
	for k: String in neon_palette:
		var c: Color = neon_palette[k]
		var m := StandardMaterial3D.new()
		m.resource_name = "FoodPod_Neon_" + k
		m.albedo_color = c.lerp(Color.WHITE, 0.35)
		m.roughness = 0.22
		m.emission_enabled = true
		m.emission = c
		m.emission_energy_multiplier = 0.55
		_neon_mats[k] = m

	var sh := Shader.new()
	sh.code = STEAM_SHADER
	_steam_mat = ShaderMaterial.new()
	_steam_mat.shader = sh
	_steam_mat.set_shader_parameter("steam_tint", Color(0.92, 0.90, 0.88))
	_steam_mat.set_shader_parameter("warm_tint", Color(1.0, 0.68, 0.42))
	_steam_mat.set_shader_parameter("warm_mix", 0.22)
	_steam_mat.set_shader_parameter("opacity", 0.13)
	_steam_mat.set_shader_parameter("fade_start_m", 66.0)
	_steam_mat.set_shader_parameter("fade_end_m", STEAM_CULL_M)


# ---------------------------------------------------------------------------------------
# 4. POD BUILDER (Batched Geometry, MultiMesh Bulbs/Slats, Steam Layer 4, Layer 5 Colliders)
# ---------------------------------------------------------------------------------------
func _build_pod(spec: Dictionary) -> Dictionary:
	var pod_root := Node3D.new()
	pod_root.name = String(spec["id"])
	var c2: Vector2 = spec["center"]
	var base_y := world_data.sample_height(c2.x, c2.y)
	var origin := Vector3(c2.x, base_y, c2.y)
	pod_root.position = origin
	add_child(pod_root)

	# Batched SurfaceTools for main pod (160m cull) and micro-details (120m cull)
	var st_matte := SurfaceTool.new(); st_matte.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_pad := SurfaceTool.new(); st_pad.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_metal := SurfaceTool.new(); st_metal.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_win := SurfaceTool.new(); st_win.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_ember := SurfaceTool.new(); st_ember.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_canopy := SurfaceTool.new(); st_canopy.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_detail_matte := SurfaceTool.new(); st_detail_matte.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_detail_slate := SurfaceTool.new(); st_detail_slate.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_chalk_txt := SurfaceTool.new(); st_chalk_txt.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_steam := SurfaceTool.new(); st_steam.begin(Mesh.PRIMITIVE_TRIANGLES)

	var st_neons: Dictionary = {}
	var st_menu_neons: Dictionary = {}
	for k: String in _neon_mats:
		var sm := SurfaceTool.new(); sm.begin(Mesh.PRIMITIVE_TRIANGLES)
		st_neons[k] = sm
		var stxt := SurfaceTool.new(); stxt.begin(Mesh.PRIMITIVE_TRIANGLES)
		st_menu_neons[k] = stxt

	# Solid Layer-5 static collider body for all carts, posts, tables & fire pit in this pod
	var collider := StaticBody3D.new()
	collider.name = String(spec["id"]) + "_Colliders"
	collider.collision_layer = COLLIDER_LAYER
	collider.collision_mask = 0
	pod_root.add_child(collider)

	var bulb_positions: PackedVector3Array = PackedVector3Array()
	var slat_transforms: Array[Transform3D] = []
	var cart_anchors: Array[Vector3] = []
	var built_carts := 0
	var built_chalkboards := 0
	var built_steam_vents := 0

	# A. Wet-Reactive Sleek Slate Courtyard Pad & Weathered Cedar Timber Curbs
	var pad_sz: Vector2 = spec["pad_size"]
	_add_box(st_pad, Vector3(0.0, -0.04, 0.0), Vector3(pad_sz.x, 0.14, pad_sz.y), Basis.IDENTITY, Color.WHITE)
	var curb_col := Color(0.24, 0.14, 0.09)
	_add_box(st_matte, Vector3(0.0, 0.05, -pad_sz.y * 0.5), Vector3(pad_sz.x + 0.18, 0.12, 0.16), Basis.IDENTITY, curb_col)
	_add_box(st_matte, Vector3(0.0, 0.05, pad_sz.y * 0.5), Vector3(pad_sz.x + 0.18, 0.12, 0.16), Basis.IDENTITY, curb_col)
	_add_box(st_matte, Vector3(-pad_sz.x * 0.5, 0.05, 0.0), Vector3(0.16, 0.12, pad_sz.y), Basis.IDENTITY, curb_col)
	_add_box(st_matte, Vector3(pad_sz.x * 0.5, 0.05, 0.0), Vector3(0.16, 0.12, pad_sz.y), Basis.IDENTITY, curb_col)

	# B. Entrance Welcome Arch + Glowing Cyberpunk Header Sign
	var arch_p2 := _verify_and_nudge_box(spec["arch_pos"] as Vector2, Vector2(float(spec["arch_span"]) * 0.5, 0.35), float(spec["arch_yaw"]))
	var arch_anchors := _build_entrance_arch(
		arch_p2, float(spec["arch_yaw"]), float(spec["arch_span"]),
		String(spec["title"]), String(spec["subtitle"]),
		origin, st_matte, st_metal, st_neons[String(spec["arch_neon"])] as SurfaceTool, collider
	)

	# C. Central Cedar Picnic Pergola OR Covered Rain Canopy
	var shelter_anchors: Array[Vector3] = []
	var sh_c2: Vector2 = spec["shelter_center"]
	var sh_sz: Vector2 = spec["shelter_size"]
	if String(spec["shelter_kind"]) == "pergola":
		shelter_anchors = _build_cedar_pergola(sh_c2, sh_sz, origin, st_matte, st_metal, collider)
	else:
		shelter_anchors = _build_rain_canopy(sh_c2, sh_sz, origin, st_matte, st_metal, st_canopy, collider)

	# D. 4 Themed Food Carts (verified clearances, corrugated steel / Airstream silhouettes, neon menus, exhaust steam!)
	var seed_idx := 0
	for cspec: Dictionary in spec["carts"]:
		seed_idx += 1
		var yaw := float(cspec["yaw"])
		var cart_len := float(cspec["len"])
		var cart_dep := float(cspec["dep"])
		var safe_p2 := _verify_and_nudge_box(cspec["pos"] as Vector2, Vector2(cart_len * 0.5, cart_dep * 0.5), yaw)
		var gy := world_data.sample_height(safe_p2.x, safe_p2.y)
		cart_world_positions.append(Vector3(safe_p2.x, gy, safe_p2.y))
		var neon_k := String(cspec["neon"])
		var roof_anchor := _build_food_cart(
			cspec, safe_p2, gy, origin, seed_idx,
			st_matte, st_metal, st_win, st_neons[neon_k] as SurfaceTool,
			st_menu_neons[neon_k] as SurfaceTool, st_detail_matte, st_detail_slate,
			st_chalk_txt, st_steam, collider
		)
		cart_anchors.append(roof_anchor)
		built_carts += 1
		built_steam_vents += 1
		if bool(cspec.get("chalkboard", false)):
			built_chalkboards += 1

	# E. 4 Wooden Picnic Tables (batched cedar slats via MultiMesh + Layer-5 colliders!)
	var tables: Array = spec["picnic_tables"]
	for tspec: Dictionary in tables:
		var tp2: Vector2 = tspec["pos"]
		var tyaw: float = float(tspec["yaw"])
		var tgy := world_data.sample_height(tp2.x, tp2.y)
		_build_picnic_table(Vector3(tp2.x, tgy, tp2.y) - origin, tyaw, st_detail_matte, slat_transforms, collider)

	# F. Warm Glowing Fire Pit Table (with pulsing embers + rising Layer-4 heat wisps!)
	var fp2: Vector2 = spec["fire_pit"]
	var fgy := world_data.sample_height(fp2.x, fp2.y)
	_build_fire_pit_table(Vector3(fp2.x, fgy, fp2.y) - origin, st_matte, st_metal, st_ember, st_steam, collider)
	built_steam_vents += 1

	# G. Catenary Edison Bulb String Lights crisscrossing between arch, shelter & all 4 carts!
	_add_catenary_strings(arch_anchors, shelter_anchors, cart_anchors, st_detail_matte, bulb_positions)

	# Commit batched static meshes (strict distance culling, zero shadow waste on micro-details & steam!)
	_commit_mesh(pod_root, "Structures_Matte", st_matte, _mat_matte, VISUAL_LAYER, POD_CULL_M, true)
	_commit_mesh(pod_root, "Courtyard_GroundPad", st_pad, _mat_ground_pad, VISUAL_LAYER, POD_CULL_M, false)
	_commit_mesh(pod_root, "Structures_Metal", st_metal, _mat_metal, VISUAL_LAYER, POD_CULL_M, false)
	_commit_mesh(pod_root, "Serving_Windows", st_win, _mat_window_glow, VISUAL_LAYER, POD_CULL_M, false)
	_commit_mesh(pod_root, "FirePit_Embers", st_ember, _mat_ember_glow, VISUAL_LAYER, DETAIL_CULL_M, false)
	_commit_mesh(pod_root, "Rain_Canopy_Poly", st_canopy, _mat_canopy_poly, VISUAL_LAYER, POD_CULL_M, false)
	_commit_mesh(pod_root, "MicroDetails_Matte", st_detail_matte, _mat_matte, VISUAL_LAYER, DETAIL_CULL_M, false)
	_commit_mesh(pod_root, "Chalkboard_Slates", st_detail_slate, _mat_slate, VISUAL_LAYER, DETAIL_CULL_M, false)
	_commit_mesh(pod_root, "Chalkboard_Text", st_chalk_txt, _mat_chalk_text, VISUAL_LAYER, DETAIL_CULL_M, false)
	var steam_mi := _commit_mesh(pod_root, "Kitchen_Steam_Wisps", st_steam, _steam_mat, STEAM_LAYER, STEAM_CULL_M, false)
	_pod_steam_nodes.append(steam_mi)

	for k: String in _neon_mats:
		_commit_mesh(pod_root, "Neon_Headers_" + k, st_neons[k] as SurfaceTool, _neon_mats[k] as Material, VISUAL_LAYER, POD_CULL_M, false)
		_commit_mesh(pod_root, "Neon_Menus_" + k, st_menu_neons[k] as SurfaceTool, _neon_mats[k] as Material, VISUAL_LAYER, DETAIL_CULL_M, false)

	# MultiMesh for Edison Bulbs + Soft Warm Evening Glow Halos (strictly culled <= 90 m, 0 shadow casters!)
	var halo_mmi: MultiMeshInstance3D = null
	if not bulb_positions.is_empty():
		var bulb_mesh := SphereMesh.new()
		bulb_mesh.radius = 0.048
		bulb_mesh.height = 0.11
		bulb_mesh.radial_segments = 6
		bulb_mesh.rings = 4
		bulb_mesh.material = _mat_bulb
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = bulb_mesh
		mm.instance_count = bulb_positions.size()
		for i in range(bulb_positions.size()):
			mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, bulb_positions[i]))
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "Edison_Bulbs_MM"
		mmi.multimesh = mm
		mmi.layers = VISUAL_LAYER
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = BULB_CULL_M
		mmi.visibility_range_end_margin = CULL_MARGIN_M
		pod_root.add_child(mmi)

		# Soft warm tungsten string-light evening halo sprites (Layer 4 mirror-excluded, hidden midday & > 90 m!)
		var halo_quad := QuadMesh.new()
		halo_quad.size = Vector2(0.46, 0.46)
		halo_quad.material = _mat_bulb_halo
		var hmm := MultiMesh.new()
		hmm.transform_format = MultiMesh.TRANSFORM_3D
		hmm.use_custom_data = true
		hmm.mesh = halo_quad
		hmm.instance_count = bulb_positions.size()
		for i in range(bulb_positions.size()):
			hmm.set_instance_transform(i, Transform3D(Basis.IDENTITY, bulb_positions[i]))
			hmm.set_instance_custom_data(i, Color(fposmod(float(i) * 0.3719, 1.0), 0.0, 0.0, 0.0))
		halo_mmi = MultiMeshInstance3D.new()
		halo_mmi.name = "Edison_Halos_MM"
		halo_mmi.multimesh = hmm
		halo_mmi.layers = STEAM_LAYER
		halo_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		halo_mmi.visibility_range_end = HALO_CULL_M
		halo_mmi.visibility_range_end_margin = CULL_MARGIN_M
		halo_mmi.visible = false
		pod_root.add_child(halo_mmi)
	_pod_halo_nodes.append(halo_mmi)

	# MultiMesh for Wooden Picnic Table Slats (1 draw call per pod!)
	if not slat_transforms.is_empty():
		var slat_mesh := BoxMesh.new()
		slat_mesh.size = Vector3(1.80, 0.045, 0.145)
		slat_mesh.material = _mat_slat_wood
		var smm := MultiMesh.new()
		smm.transform_format = MultiMesh.TRANSFORM_3D
		smm.mesh = slat_mesh
		smm.instance_count = slat_transforms.size()
		for i in range(slat_transforms.size()):
			smm.set_instance_transform(i, slat_transforms[i])
		var smmi := MultiMeshInstance3D.new()
		smmi.name = "Picnic_Slats_MM"
		smmi.multimesh = smm
		smmi.layers = VISUAL_LAYER
		smmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		smmi.visibility_range_end = DETAIL_CULL_M
		smmi.visibility_range_end_margin = CULL_MARGIN_M
		pod_root.add_child(smmi)

	# Max 1 Shadowless Ambiance OmniLight3D per pod (hidden midday & strictly culled <= 90 m!)
	var lp2: Vector2 = spec["light_pos"]
	var light := OmniLight3D.new()
	light.name = String(spec["id"]) + "_AmbianceLight"
	light.position = Vector3(lp2.x - origin.x, 3.35, lp2.y - origin.z)
	light.light_color = spec["light_color"] as Color
	light.light_energy = 0.0
	light.omni_range = float(spec["light_range"])
	light.omni_attenuation = 1.35
	light.shadow_enabled = false
	light.distance_fade_enabled = true
	light.distance_fade_begin = 60.0
	light.distance_fade_length = 30.0        # Completely faded out by 90 m!
	light.visible = false
	pod_root.add_child(light)
	_pod_lights.append(light)
	_pod_light_peaks.append(float(spec["light_energy"]))

	return {
		"built": true,
		"center": origin,
		"carts": built_carts,
		"bulbs": bulb_positions.size(),
		"tables": tables.size(),
		"chalkboards": built_chalkboards,
		"steam_vents": built_steam_vents,
	}


# ---------------------------------------------------------------------------------------
# 5. ARCHITECTURAL ELEMENT BUILDERS
# ---------------------------------------------------------------------------------------
func _build_food_cart(
	cspec: Dictionary, p2: Vector2, gy: float, origin: Vector3, seed_idx: int,
	st_matte: SurfaceTool, st_metal: SurfaceTool, st_win: SurfaceTool,
	st_neon_head: SurfaceTool, st_neon_menu: SurfaceTool,
	st_det_matte: SurfaceTool, st_det_slate: SurfaceTool, st_chalk: SurfaceTool,
	st_steam: SurfaceTool, collider: StaticBody3D
) -> Vector3:
	var local_base := Vector3(p2.x - origin.x, gy - origin.y, p2.y - origin.z)
	var b := Basis(Vector3.UP, float(cspec["yaw"]))
	var cart_len := float(cspec["len"])
	var cart_dep := float(cspec["dep"])
	var cart_h := float(cspec["h"])
	var body_col: Color = cspec["body_col"]
	var lower_col: Color = cspec["lower_col"]
	var stripe_col: Color = cspec["stripe_col"]
	var style := String(cspec.get("style", "corrugated"))

	# Chassis frame & twin rubber tires + steel rims (keeps cart elevated 0.34 m off gravel!)
	var chassis_y := 0.34
	var body_h := cart_h - chassis_y
	var dark_iron := Color(0.14, 0.14, 0.15)
	_add_box(st_metal, local_base + b * Vector3(0.0, chassis_y - 0.06, 0.0), Vector3(cart_len - 0.18, 0.12, cart_dep - 0.16), b, dark_iron)
	for wx: float in [-cart_len * 0.24, cart_len * 0.24]:
		for wz: float in [-cart_dep * 0.44, cart_dep * 0.44]:
			var wheel_p := local_base + b * Vector3(wx, 0.27, wz)
			_add_box(st_matte, wheel_p, Vector3(0.52, 0.52, 0.18), b, Color(0.09, 0.09, 0.10))
			_add_box(st_metal, wheel_p + b * Vector3(0.0, 0.0, signf(wz) * 0.02), Vector3(0.28, 0.28, 0.18), b, Color(0.76, 0.78, 0.80))

	# Trailer hitch tongue + twin silver propane tanks on left end (-X)
	_add_box(st_metal, local_base + b * Vector3(-cart_len * 0.5 - 0.34, 0.32, 0.0), Vector3(0.70, 0.09, 0.26), b, dark_iron)
	for pz: float in [-0.22, 0.22]:
		_add_cylinder_approx(st_metal, local_base + b * Vector3(-cart_len * 0.5 - 0.26, 0.38, pz), 0.16, 0.62, b, Color(0.84, 0.86, 0.88))

	# Lower painted skirt + upper painted/corrugated body + accent trim stripe
	var split_h := body_h * 0.40
	var upper_h := body_h - split_h
	_add_box(st_matte, local_base + b * Vector3(0.0, chassis_y + split_h * 0.5, 0.0), Vector3(cart_len, split_h, cart_dep), b, lower_col)
	_add_box(st_matte, local_base + b * Vector3(0.0, chassis_y + split_h + upper_h * 0.5, 0.0), Vector3(cart_len, upper_h, cart_dep), b, body_col)
	_add_box(st_matte, local_base + b * Vector3(0.0, chassis_y + split_h, 0.0), Vector3(cart_len + 0.04, 0.12, cart_dep + 0.04), b, stripe_col)

	# Roof style: rounded chamfered Airstream aluminum cap OR corrugated ribbed roofline
	if style == "airstream":
		_add_box(st_metal, local_base + b * Vector3(0.0, cart_h + 0.12, 0.0), Vector3(cart_len - 0.24, 0.24, cart_dep - 0.28), b, Color(0.84, 0.86, 0.88))
		_add_box(st_metal, local_base + b * Vector3(0.0, cart_h + 0.25, 0.0), Vector3(cart_len - 0.60, 0.14, cart_dep - 0.68), b, Color(0.88, 0.90, 0.92))
	else:
		_add_box(st_metal, local_base + b * Vector3(0.0, cart_h + 0.05, 0.0), Vector3(cart_len + 0.10, 0.10, cart_dep + 0.10), b, Color(0.68, 0.70, 0.72))
		# Vertical corrugated metal ribs on front & back walls for authentic step-van/trailer relief
		var rib_count := 8
		for i in range(rib_count):
			var rx := lerpf(-cart_len * 0.45, cart_len * 0.45, float(i) / float(rib_count - 1))
			_add_box(st_det_matte, local_base + b * Vector3(rx, chassis_y + split_h * 0.5, cart_dep * 0.5 + 0.02), Vector3(0.045, split_h - 0.10, 0.03), b, lower_col * 0.82)
			_add_box(st_det_matte, local_base + b * Vector3(rx, chassis_y + body_h * 0.5, -cart_dep * 0.5 - 0.02), Vector3(0.045, body_h - 0.14, 0.03), b, body_col * 0.84)

	# Open glowing serving window (front +Z face) with stainless interior frame & fold-down counter shelf
	var win_w := cart_len * 0.52
	var win_h := 0.92
	var win_y := chassis_y + split_h + 0.58
	var front_z := cart_dep * 0.5
	# Dark metal window frame
	_add_box(st_metal, local_base + b * Vector3(0.0, win_y, front_z + 0.02), Vector3(win_w + 0.14, win_h + 0.14, 0.06), b, dark_iron)
	# Warm glowing kitchen interior plane
	_add_box(st_win, local_base + b * Vector3(0.0, win_y, front_z + 0.055), Vector3(win_w, win_h, 0.02), b, Color(1.0, 0.92, 0.76))
	# Hinged lift-up serving window awning propped open at 26 degrees!
	var awn_b := b * Basis(Vector3.RIGHT, deg_to_rad(-28.0))
	_add_box(st_matte, local_base + b * Vector3(0.0, win_y + win_h * 0.5 + 0.24, front_z + 0.44), Vector3(win_w + 0.24, 0.06, 0.86), awn_b, stripe_col)
	# Brushed stainless steel serving counter shelf + 2 brackets
	var shelf_y := win_y - win_h * 0.5 - 0.04
	_add_box(st_metal, local_base + b * Vector3(0.0, shelf_y, front_z + 0.24), Vector3(win_w + 0.36, 0.055, 0.44), b, Color(0.84, 0.86, 0.88))
	for bx: float in [-win_w * 0.38, win_w * 0.38]:
		_add_box(st_metal, local_base + b * Vector3(bx, shelf_y - 0.16, front_z + 0.16), Vector3(0.05, 0.28, 0.26), b, dark_iron)

	# Micro-details on serving counter: condiment squeeze bottles & napkin dispenser (120m cull!)
	_add_box(st_det_matte, local_base + b * Vector3(-win_w * 0.36, shelf_y + 0.12, front_z + 0.28), Vector3(0.07, 0.20, 0.07), b, Color(0.92, 0.16, 0.12))   # Sriracha / ketchup
	_add_box(st_det_matte, local_base + b * Vector3(-win_w * 0.30, shelf_y + 0.11, front_z + 0.29), Vector3(0.07, 0.18, 0.07), b, Color(0.96, 0.78, 0.14))   # Mustard / aji
	_add_box(st_det_matte, local_base + b * Vector3(win_w * 0.34, shelf_y + 0.10, front_z + 0.27), Vector3(0.14, 0.16, 0.12), b, Color(0.76, 0.78, 0.80))    # Napkin holder

	# Rooftop backlit cyberpunk neon header sign box + neon border rails + legible TextMesh title!
	var sign_w := cart_len * 0.88
	var sign_h := 0.56
	var sign_y := cart_h + 0.42
	var sign_pos := local_base + b * Vector3(0.0, sign_y, front_z - 0.12)
	_add_box(st_matte, sign_pos, Vector3(sign_w, sign_h, 0.12), b, Color(0.07, 0.07, 0.09))
	# Neon border strips top & bottom of header board
	_add_box(st_neon_head, sign_pos + b * Vector3(0.0, sign_h * 0.5 + 0.02, 0.05), Vector3(sign_w + 0.04, 0.04, 0.04), b, Color.WHITE)
	_add_box(st_neon_head, sign_pos + b * Vector3(0.0, -sign_h * 0.5 - 0.02, 0.05), Vector3(sign_w + 0.04, 0.04, 0.04), b, Color.WHITE)
	_append_text_mesh(st_neon_head, String(cspec["name"]), 0.26, sign_w - 0.24, Transform3D(b, sign_pos + b * Vector3(0.0, 0.02, 0.075)))

	# Side-mounted glowing backlit menu board beside serving window (120m cull!)
	var menu_x := win_w * 0.5 + 0.56
	if menu_x + 0.36 < cart_len * 0.5:
		var menu_p := local_base + b * Vector3(menu_x, win_y + 0.06, front_z + 0.04)
		_add_box(st_det_slate, menu_p, Vector3(0.84, 0.68, 0.05), b, Color(0.08, 0.09, 0.10))
		_append_text_mesh(st_neon_menu, String(cspec["menu"]), 0.085, 0.74, Transform3D(b, menu_p + b * Vector3(0.0, 0.0, 0.035)))

	# Optional freestanding wooden Chalkboard A-Frame menu beside cart front (hero-footprint checked!)
	if bool(cspec.get("chalkboard", false)):
		var cb_p := local_base + b * Vector3(-win_w * 0.5 - 0.52, 0.0, front_z + 0.62)
		var cb_world := Vector2(origin.x + cb_p.x, origin.z + cb_p.z)
		if _hero_clearance(cb_world) >= 0.85:
			var cb_b := b * Basis(Vector3.UP, deg_to_rad(14.0))
			_build_chalkboard_aframe(cb_p, cb_b, String(cspec.get("chalk", "DAILY\nSPECIALS")), st_det_matte, st_det_slate, st_chalk)

	# Roof stainless exhaust hood / wood-fired chimney + subtle vent-hood steam wisps (Layer 4, <= 90 m cull!)
	var vent_x := -cart_len * 0.22 if style == "oven" else cart_len * 0.24
	var vent_h := 0.88 if style == "oven" else 0.42
	var vent_pos := local_base + b * Vector3(vent_x, cart_h + 0.08, -cart_dep * 0.12)
	if style == "oven":
		_add_cylinder_approx(st_metal, vent_pos, 0.15, vent_h, b, Color(0.24, 0.24, 0.26))
		_add_box(st_metal, vent_pos + Vector3(0.0, vent_h + 0.08, 0.0), Vector3(0.46, 0.07, 0.46), b, Color(0.30, 0.30, 0.32))
	else:
		_add_box(st_metal, vent_pos + Vector3(0.0, vent_h * 0.5, 0.0), Vector3(0.68, vent_h, 0.56), b, Color(0.76, 0.78, 0.80))
		_add_box(st_metal, vent_pos + Vector3(0.0, vent_h + 0.06, 0.0), Vector3(0.80, 0.07, 0.68), b, Color(0.64, 0.66, 0.68))

	_add_steam_plume(st_steam, vent_pos + Vector3(0.0, vent_h + 0.08, 0.0), 1.32, 2.35, float(seed_idx) * 0.13, 0.22)
	# Subtle secondary warm cooking wisp from the stainless vent louver right above the serving awning (same draw call!)
	var louver_pos := local_base + b * Vector3(vent_x * 0.45, cart_h - 0.10, front_z + 0.22)
	_add_steam_plume(st_steam, louver_pos, 0.74, 1.35, float(seed_idx) * 0.27 + 0.41, 0.36)

	# Solid Layer-5 box collider covering cart body
	_add_box_collider(collider, local_base + b * Vector3(0.0, cart_h * 0.5, 0.0), Vector3(cart_len, cart_h, cart_dep), b)

	# Return rooftop front anchor for Edison string lights
	return local_base + b * Vector3(0.0, cart_h + 0.28, front_z)


func _build_entrance_arch(
	p2: Vector2, yaw: float, span: float, title: String, subtitle: String,
	origin: Vector3, st_matte: SurfaceTool, st_metal: SurfaceTool, st_neon: SurfaceTool,
	collider: StaticBody3D
) -> Array[Vector3]:
	var gy := world_data.sample_height(p2.x, p2.y)
	var base := Vector3(p2.x - origin.x, gy - origin.y, p2.y - origin.z)
	var b := Basis(Vector3.UP, yaw)
	var cedar := Color(0.24, 0.14, 0.09)
	var post_h := 3.65
	var half_span := span * 0.5

	var anchors: Array[Vector3] = []
	for sx: float in [-1.0, 1.0]:
		var px := base + b * Vector3(sx * half_span, 0.0, 0.0)
		_add_box(st_matte, px + Vector3(0.0, post_h * 0.5 - 0.15, 0.0), Vector3(0.24, post_h + 0.30, 0.24), b, cedar)
		_add_box(st_metal, px + Vector3(0.0, 0.18, 0.0), Vector3(0.30, 0.36, 0.30), b, Color(0.18, 0.18, 0.20))
		_add_box_collider(collider, px + Vector3(0.0, post_h * 0.5, 0.0), Vector3(0.30, post_h, 0.30), b)
		anchors.append(px + Vector3(0.0, post_h - 0.12, 0.0))

	# Overhead heavy cedar beam + dark marquee board + neon title + subtitle on BOTH faces!
	_add_box(st_matte, base + b * Vector3(0.0, post_h, 0.0), Vector3(span + 0.65, 0.24, 0.26), b, cedar)
	var board_w := minf(span - 0.55, 6.2)
	var board_h := 0.72
	var board_pos := base + b * Vector3(0.0, post_h + 0.38, 0.0)
	_add_box(st_matte, board_pos, Vector3(board_w, board_h, 0.14), b, Color(0.06, 0.06, 0.08))
	for face_z: float in [0.085, -0.085]:
		var fb := b if face_z > 0.0 else b * Basis(Vector3.UP, PI)
		_add_box(st_neon, board_pos + b * Vector3(0.0, board_h * 0.5 + 0.02, face_z), Vector3(board_w + 0.06, 0.04, 0.04), fb, Color.WHITE)
		_add_box(st_neon, board_pos + b * Vector3(0.0, -board_h * 0.5 - 0.02, face_z), Vector3(board_w + 0.06, 0.04, 0.04), fb, Color.WHITE)
		_append_text_mesh(st_neon, title, 0.30, board_w - 0.30, Transform3D(fb, board_pos + b * Vector3(0.0, 0.10, face_z)))
		_append_text_mesh(st_neon, subtitle, 0.115, board_w - 0.40, Transform3D(fb, board_pos + b * Vector3(0.0, -0.18, face_z)))
	return anchors


func _build_cedar_pergola(
	c2: Vector2, sz: Vector2, origin: Vector3,
	st_matte: SurfaceTool, st_metal: SurfaceTool, collider: StaticBody3D
) -> Array[Vector3]:
	var gy := world_data.sample_height(c2.x, c2.y)
	var base := Vector3(c2.x - origin.x, gy - origin.y, c2.y - origin.z)
	var cedar := Color(0.24, 0.14, 0.09)
	var beam_h := 3.18
	var hx := sz.x * 0.5
	var hz := sz.y * 0.5
	var anchors: Array[Vector3] = []

	# 6 cedar posts positioned clear of cart serving windows (-hz, 0, +hz)
	for px: float in [-hx, hx]:
		for pz: float in [-hz, 0.0, hz]:
			var p := base + Vector3(px, 0.0, pz)
			_add_box(st_matte, p + Vector3(0.0, beam_h * 0.5 - 0.12, 0.0), Vector3(0.18, beam_h + 0.24, 0.18), Basis.IDENTITY, cedar)
			_add_box(st_metal, p + Vector3(0.0, 0.12, 0.0), Vector3(0.24, 0.24, 0.24), Basis.IDENTITY, Color(0.18, 0.18, 0.20))
			_add_box_collider(collider, p + Vector3(0.0, beam_h * 0.5, 0.0), Vector3(0.22, beam_h, 0.22), Basis.IDENTITY)
			anchors.append(p + Vector3(0.0, beam_h + 0.04, 0.0))

	# Twin longitudinal beams + open cedar cross-rafters
	for px: float in [-hx, hx]:
		_add_box(st_matte, base + Vector3(px, beam_h, 0.0), Vector3(0.16, 0.22, sz.y + 0.55), Basis.IDENTITY, cedar)
	var rafters := 13
	for i in range(rafters):
		var rz := lerpf(-hz - 0.15, hz + 0.15, float(i) / float(rafters - 1))
		_add_box(st_matte, base + Vector3(0.0, beam_h + 0.16, rz), Vector3(sz.x + 0.60, 0.12, 0.09), Basis.IDENTITY, cedar * 1.06)
	return anchors


func _build_rain_canopy(
	c2: Vector2, sz: Vector2, origin: Vector3,
	st_matte: SurfaceTool, st_metal: SurfaceTool, st_canopy: SurfaceTool, collider: StaticBody3D
) -> Array[Vector3]:
	var gy := world_data.sample_height(c2.x, c2.y)
	var base := Vector3(c2.x - origin.x, gy - origin.y, c2.y - origin.z)
	var cedar := Color(0.24, 0.14, 0.09)
	var iron := Color(0.18, 0.19, 0.21)
	var eave_h := 3.15
	var ridge_h := 3.72
	var hx := sz.x * 0.5
	var hz := sz.y * 0.5
	var anchors: Array[Vector3] = []

	for px: float in [-hx, hx]:
		for pz: float in [-hz, hz]:
			var p := base + Vector3(px, 0.0, pz)
			_add_box(st_matte, p + Vector3(0.0, eave_h * 0.5 - 0.12, 0.0), Vector3(0.20, eave_h + 0.24, 0.20), Basis.IDENTITY, cedar)
			_add_box(st_metal, p + Vector3(0.0, 0.14, 0.0), Vector3(0.26, 0.28, 0.26), Basis.IDENTITY, iron)
			_add_box_collider(collider, p + Vector3(0.0, eave_h * 0.5, 0.0), Vector3(0.24, eave_h, 0.24), Basis.IDENTITY)
			anchors.append(p + Vector3(0.0, eave_h - 0.04, 0.0))

	# Perimeter steel-and-cedar eaves + ridge beam + angled translucent polycarbonate roof slopes
	for px: float in [-hx, hx]:
		_add_box(st_matte, base + Vector3(px, eave_h, 0.0), Vector3(0.16, 0.20, sz.y + 0.50), Basis.IDENTITY, cedar)
	for pz: float in [-hz, hz]:
		_add_box(st_matte, base + Vector3(0.0, eave_h, pz), Vector3(sz.x + 0.50, 0.20, 0.16), Basis.IDENTITY, cedar)
	_add_box(st_metal, base + Vector3(0.0, ridge_h, 0.0), Vector3(0.14, 0.18, sz.y + 0.56), Basis.IDENTITY, iron)

	var slope_run := hx + 0.45
	var slope_rise := ridge_h - eave_h
	var slope_len := sqrt(slope_run * slope_run + slope_rise * slope_rise)
	var slope_ang := atan2(slope_rise, slope_run)
	for side: float in [-1.0, 1.0]:
		var rb := Basis(Vector3.FORWARD, side * slope_ang)
		var rp := base + Vector3(side * slope_run * 0.5, eave_h + slope_rise * 0.5 + 0.04, 0.0)
		_add_box(st_canopy, rp, Vector3(slope_len, 0.04, sz.y + 0.65), rb, Color.WHITE)
		# Steel purlins under translucent polycarbonate roof
		for pz: float in [-hz, -hz * 0.33, hz * 0.33, hz]:
			_add_box(st_metal, base + Vector3(side * slope_run * 0.5, eave_h + slope_rise * 0.5 - 0.04, pz), Vector3(slope_len, 0.07, 0.07), rb, iron)
	return anchors


func _build_picnic_table(
	local_pos: Vector3, yaw: float, st_frame: SurfaceTool,
	slat_transforms: Array[Transform3D], collider: StaticBody3D
) -> void:
	var b := Basis(Vector3.UP, yaw)
	var leg_col := Color(0.16, 0.10, 0.07)
	# Twin A-frame leg assemblies
	for lx: float in [-0.66, 0.66]:
		for side: float in [-1.0, 1.0]:
			var lb := b * Basis(Vector3.RIGHT, side * deg_to_rad(22.0))
			_add_box(st_frame, local_pos + b * Vector3(lx, 0.38, side * 0.20), Vector3(0.08, 0.78, 0.08), lb, leg_col)
		_add_box(st_frame, local_pos + b * Vector3(lx, 0.42, 0.0), Vector3(0.07, 0.07, 1.38), b, leg_col)
		_add_box(st_frame, local_pos + b * Vector3(lx, 0.70, 0.0), Vector3(0.07, 0.07, 0.76), b, leg_col)

	# 5 tabletop cedar slats + 4 bench cedar slats (all batched into 1 MultiMesh per pod!)
	for i in range(5):
		var tz := lerpf(-0.31, 0.31, float(i) / 4.0)
		slat_transforms.append(Transform3D(b, local_pos + b * Vector3(0.0, 0.75, tz)))
	for side: float in [-1.0, 1.0]:
		for bz_off: float in [-0.08, 0.08]:
			slat_transforms.append(Transform3D(b, local_pos + b * Vector3(0.0, 0.455, side * 0.64 + bz_off)))

	_add_box_collider(collider, local_pos + Vector3(0.0, 0.40, 0.0), Vector3(1.82, 0.80, 1.46), b)


func _build_fire_pit_table(
	local_pos: Vector3, st_matte: SurfaceTool, st_metal: SurfaceTool,
	st_ember: SurfaceTool, st_steam: SurfaceTool, collider: StaticBody3D
) -> void:
	# Portland volcanic basalt stone pedestal + heavy cedar drink ledge + dark-iron fire bowl + glowing coals!
	_add_cylinder_approx(st_matte, local_pos, 0.72, 0.54, Basis.IDENTITY, Color(0.28, 0.28, 0.30))
	_add_cylinder_approx(st_matte, local_pos + Vector3(0.0, 0.52, 0.0), 0.86, 0.09, Basis.IDENTITY, Color(0.24, 0.14, 0.09))
	_add_cylinder_approx(st_metal, local_pos + Vector3(0.0, 0.56, 0.0), 0.56, 0.12, Basis.IDENTITY, Color(0.14, 0.14, 0.15))
	# Glowing ember bed & charred cedar logs
	_add_cylinder_approx(st_ember, local_pos + Vector3(0.0, 0.63, 0.0), 0.44, 0.08, Basis.IDENTITY, Color(1.0, 0.42, 0.10))
	for ang_deg: float in [20.0, 135.0]:
		var lb := Basis(Vector3.UP, deg_to_rad(ang_deg)) * Basis(Vector3.RIGHT, deg_to_rad(14.0))
		_add_box(st_matte, local_pos + Vector3(0.0, 0.70, 0.0), Vector3(0.10, 0.10, 0.62), lb, Color(0.16, 0.12, 0.10))
	# Warm rising fire-pit wisps on Layer 4 (mirror-excluded!)
	_add_steam_plume(st_steam, local_pos + Vector3(0.0, 0.68, 0.0), 0.78, 1.85, 0.77, 0.82)
	_add_box_collider(collider, local_pos + Vector3(0.0, 0.35, 0.0), Vector3(1.64, 0.70, 1.64), Basis.IDENTITY)


func _build_chalkboard_aframe(
	local_pos: Vector3, b: Basis, text: String,
	st_frame: SurfaceTool, st_slate: SurfaceTool, st_chalk: SurfaceTool
) -> void:
	var wood := Color(0.24, 0.14, 0.09)
	for side: float in [-1.0, 1.0]:
		var tilt := b * Basis(Vector3.RIGHT, side * deg_to_rad(14.0))
		var p := local_pos + b * Vector3(0.0, 0.46, side * 0.13)
		_add_box(st_frame, p, Vector3(0.58, 0.92, 0.045), tilt, wood)
		_add_box(st_slate, p + tilt * Vector3(0.0, 0.04, side * 0.028), Vector3(0.48, 0.72, 0.012), tilt, Color(0.08, 0.09, 0.10))
		var tb := tilt if side > 0.0 else tilt * Basis(Vector3.UP, PI)
		_append_text_mesh(st_chalk, text, 0.085, 0.42, Transform3D(tb, p + tilt * Vector3(0.0, 0.04, side * 0.040)))


func _add_catenary_strings(
	arch_anchors: Array[Vector3], shelter_anchors: Array[Vector3], cart_anchors: Array[Vector3],
	st_wire: SurfaceTool, bulb_positions: PackedVector3Array
) -> void:
	var spans: Array[Array] = []
	if arch_anchors.size() >= 2:
		spans.append([arch_anchors[0], arch_anchors[1], 0.38])
	if shelter_anchors.size() >= 4:
		spans.append([shelter_anchors[0], shelter_anchors[shelter_anchors.size() - 1], 0.32])
		spans.append([shelter_anchors[1], shelter_anchors[shelter_anchors.size() - 2], 0.32])
		if arch_anchors.size() >= 2:
			spans.append([arch_anchors[0], shelter_anchors[0], 0.36])
			spans.append([arch_anchors[1], shelter_anchors[shelter_anchors.size() - 1], 0.36])
	# Connect carts across the courtyard and to the shelter for true Portland cart-pod canopy!
	for i in range(cart_anchors.size()):
		var a := cart_anchors[i]
		if i + 1 < cart_anchors.size():
			spans.append([a, cart_anchors[i + 1], 0.42])
		if not shelter_anchors.is_empty():
			var nearest := shelter_anchors[0]
			var best_d := a.distance_squared_to(nearest)
			for s: Vector3 in shelter_anchors:
				var d := a.distance_squared_to(s)
				if d < best_d:
					best_d = d
					nearest = s
			spans.append([a, nearest, 0.30])

	var wire_col := Color(0.07, 0.07, 0.08)
	for sp: Array in spans:
		var a: Vector3 = sp[0]
		var b: Vector3 = sp[1]
		var sag: float = float(sp[2])
		var dist := a.distance_to(b)
		if dist < 1.2 or dist > 22.0:
			continue
		var segs := clampi(int(round(dist / 0.85)), 4, 18)
		var prev := a
		for i in range(1, segs + 1):
			var t := float(i) / float(segs)
			var cur := a.lerp(b, t) - Vector3(0.0, sag * 4.0 * t * (1.0 - t), 0.0)
			var seg_v := cur - prev
			var seg_l := seg_v.length()
			if seg_l > 0.01:
				var wb := _basis_from_z(seg_v / seg_l)
				_add_box(st_wire, (prev + cur) * 0.5, Vector3(0.018, 0.018, seg_l), wb, wire_col)
			if i < segs:
				bulb_positions.append(cur - Vector3(0.0, 0.065, 0.0))
			prev = cur


# ---------------------------------------------------------------------------------------
# 6. LIGHTING, EVENING STRING-LIGHT GLOW, LIVE WIND STEAM & <= 90 M CULL SYNC
# ---------------------------------------------------------------------------------------
func _camera_position() -> Vector3:
	if not is_inside_tree():
		return Vector3.ZERO
	var cam := get_viewport().get_camera_3d()
	return cam.global_position if cam else Vector3.ZERO


func _sample_live_wind() -> Vector3:
	if is_instance_valid(weather_ctrl):
		if weather_ctrl.has_method("get_live_wind_vector"):
			var v: Variant = weather_ctrl.call("get_live_wind_vector")
			if v is Vector3:
				return v as Vector3
		var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
		var mps := maxf(weather_ctrl.wind_speed_mph, 0.0) * 0.44704
		return Vector3(sin(a) * mps, 0.0, -cos(a) * mps)
	return Vector3(1.2, 0.0, -1.6)


func _sync_lighting(force: bool) -> void:
	var night := 0.0
	var rain := 0.0
	var road_wet := 0.0
	var tod := 15.0
	var clouds := 0.25
	var wind_dir := Vector2(0.18, 0.06)
	if is_instance_valid(weather_ctrl):
		night = clampf(weather_ctrl.night_factor, 0.0, 1.0)
		rain = clampf(weather_ctrl.rain_intensity, 0.0, 1.0)
		road_wet = clampf(weather_ctrl.road_wetness, 0.0, 1.0)
		tod = weather_ctrl.time_of_day
		clouds = clampf(weather_ctrl.cloud_cover, 0.0, 1.0)
		if weather_ctrl.weather == WeatherLightingController.Weather.RAIN:
			rain = maxf(rain, 0.65)
			road_wet = maxf(road_wet, 0.82)
		var wv := _sample_live_wind()
		var hz := Vector2(wv.x, wv.z)
		var spd := clampf(hz.length() * 0.095, 0.08, 0.72)
		wind_dir = (hz.normalized() * spd) if hz.length_squared() > 0.0001 else Vector2(0.18, 0.06)

	# Warm evening string-light glow ramps gently at golden hour / dusk & damp Portland overcast, blazing warmly at night!
	var dusk_w := smoothstep(16.6, 19.3, tod) * (1.0 - smoothstep(23.5, 24.0, tod))
	var dawn_w := 1.0 - smoothstep(5.4, 8.0, tod)
	var overcast_w := clampf(rain * 0.42 + maxf(clouds - 0.65, 0.0) * 0.55, 0.0, 0.48)
	var evening_glow := clampf(maxf(night, maxf(maxf(dusk_w * 0.72, dawn_w * 0.58), overcast_w)), 0.0, 1.0)

	var wet_t := 0.0
	if rain > 0.15 or road_wet > 0.35:
		wet_t = clampf(maxf(smoothstep(0.15, 0.55, rain), smoothstep(0.35, 0.72, road_wet)), 0.0, 1.0)

	# Strict <= 90 m per-pod distance culling for steam wisps, warm Edison halos & ambiance lights (0 ms away!)
	var cam_pos := _camera_position()
	var any_near_90 := false
	var light_on_global := evening_glow > 0.14
	var halo_on_global := evening_glow > 0.08
	for i in range(_pod_centers.size()):
		var d := cam_pos.distance_to(_pod_centers[i])
		var near_90 := d <= BULB_CULL_M
		if near_90:
			any_near_90 = true
		if i < _pod_steam_nodes.size() and _pod_steam_nodes[i] != null:
			_pod_steam_nodes[i].visible = d <= STEAM_CULL_M
		if i < _pod_halo_nodes.size() and _pod_halo_nodes[i] != null:
			_pod_halo_nodes[i].visible = halo_on_global and (d <= HALO_CULL_M)
		if i < _pod_lights.size() and _pod_lights[i] != null:
			var l := _pod_lights[i]
			var show_l := light_on_global and (d <= LIGHT_CULL_M)
			l.visible = show_l
			if show_l:
				var dist_fade := 1.0 - smoothstep(60.0, LIGHT_CULL_M, d)
				l.light_energy = _pod_light_peaks[i] * smoothstep(0.14, 0.90, evening_glow) * dist_fade

	if any_near_90 and _steam_mat != null and (force or wind_dir.distance_squared_to(_last_wind) > 0.0004):
		_last_wind = wind_dir
		_steam_mat.set_shader_parameter("wind_drift", wind_dir)

	if not force and absf(night - _last_night) < 0.015 and absf(evening_glow - _last_evening) < 0.015 and absf(wet_t - _last_wet) < 0.015:
		return
	_last_night = night
	_last_evening = evening_glow
	_last_wet = wet_t

	# Wet-reactive Cyberpunk courtyard ground pad (matte dry gravel -> sleek reflective wet slate!)
	if _mat_ground_pad != null:
		var dry_col := Color(0.24, 0.23, 0.22)
		var wet_col := Color(0.055, 0.062, 0.075)
		_mat_ground_pad.albedo_color = dry_col.lerp(wet_col, wet_t)
		_mat_ground_pad.roughness = lerpf(0.78, 0.08, wet_t)
		_mat_ground_pad.metallic = lerpf(0.04, 0.18, wet_t)

	# Subtle daylight signage -> warm evening string-light glow -> blazing cyberpunk amber/magenta/teal night!
	for k: String in _neon_mats:
		var m: StandardMaterial3D = _neon_mats[k]
		m.emission_energy_multiplier = lerpf(0.36, 4.35, maxf(night, evening_glow * 0.65))
	_mat_bulb.emission = Color(1.0, 0.78, 0.42).lerp(Color(1.0, 0.68, 0.26), evening_glow)
	_mat_bulb.emission_energy_multiplier = lerpf(0.22, 5.10, evening_glow)
	if _mat_bulb_halo != null:
		_mat_bulb_halo.set_shader_parameter("halo_color", Color(1.0, 0.76, 0.38).lerp(Color(1.0, 0.64, 0.26), night))
		_mat_bulb_halo.set_shader_parameter("halo_strength", smoothstep(0.08, 0.92, evening_glow) * lerpf(0.42, 0.78, night))
	_mat_window_glow.emission_energy_multiplier = lerpf(0.22, 2.30, evening_glow)
	_mat_ember_glow.emission_energy_multiplier = lerpf(1.10, 4.60, maxf(night, evening_glow * 0.75))
	_mat_chalk_text.emission_energy_multiplier = lerpf(0.10, 0.85, evening_glow)

	if _steam_mat != null:
		var steam_warm := Color(1.0, 0.78, 0.48).lerp(Color(1.0, 0.56, 0.44), night)
		_steam_mat.set_shader_parameter("warm_tint", steam_warm)
		_steam_mat.set_shader_parameter("warm_mix", lerpf(0.16, 0.64, evening_glow))
		_steam_mat.set_shader_parameter("opacity", lerpf(0.10, 0.15, maxf(evening_glow, rain * 0.65)))
		_steam_mat.set_shader_parameter("wind_drift", wind_dir)


# ---------------------------------------------------------------------------------------
# 7. GEOMETRY & COLLIDER HELPERS
# ---------------------------------------------------------------------------------------
func _commit_mesh(
	parent: Node3D, node_name: String, st: SurfaceTool, mat: Material,
	layer_mask: int, cull_end: float, casts_shadow: bool
) -> MeshInstance3D:
	var mesh := st.commit()
	if mesh == null or mesh.get_surface_count() == 0:
		return null
	mesh.surface_set_material(0, mat)
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.layers = layer_mask
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if casts_shadow else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = cull_end
	mi.visibility_range_end_margin = CULL_MARGIN_M
	parent.add_child(mi)
	return mi


func _add_box_collider(body: StaticBody3D, pos: Vector3, size: Vector3, rot: Basis) -> void:
	var cs := CollisionShape3D.new()
	var sh := BoxShape3D.new()
	sh.size = size
	cs.shape = sh
	cs.transform = Transform3D(rot, pos)
	body.add_child(cs)


func _add_box(st: SurfaceTool, center: Vector3, size: Vector3, rot: Basis, col: Color) -> void:
	var hx := size.x * 0.5
	var hy := size.y * 0.5
	var hz := size.z * 0.5
	var faces := [
		[Vector3.UP,      [Vector3(-hx, hy, -hz), Vector3(hx, hy, -hz), Vector3(hx, hy, hz), Vector3(-hx, hy, hz)]],
		[Vector3.DOWN,    [Vector3(-hx, -hy, hz), Vector3(hx, -hy, hz), Vector3(hx, -hy, -hz), Vector3(-hx, -hy, -hz)]],
		[Vector3.RIGHT,   [Vector3(hx, -hy, -hz), Vector3(hx, -hy, hz), Vector3(hx, hy, hz), Vector3(hx, hy, -hz)]],
		[Vector3.LEFT,    [Vector3(-hx, -hy, hz), Vector3(-hx, -hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, hy, hz)]],
		[Vector3.BACK,    [Vector3(-hx, -hy, hz), Vector3(-hx, hy, hz), Vector3(hx, hy, hz), Vector3(hx, -hy, hz)]],
		[Vector3.FORWARD, [Vector3(hx, -hy, -hz), Vector3(hx, hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, -hy, -hz)]],
	]
	for f: Array in faces:
		var n := (rot * (f[0] as Vector3)).normalized()
		var pts: Array = f[1]
		var w0 := center + rot * (pts[0] as Vector3)
		var w1 := center + rot * (pts[1] as Vector3)
		var w2 := center + rot * (pts[2] as Vector3)
		var w3 := center + rot * (pts[3] as Vector3)
		for v: Vector3 in [w0, w1, w2, w0, w2, w3]:
			st.set_normal(n)
			st.set_color(col)
			st.add_vertex(v)


func _add_cylinder_approx(
	st: SurfaceTool, base_center: Vector3, radius: float, height: float,
	rot: Basis, col: Color, sides: int = 8
) -> void:
	for i in range(sides):
		var a0 := float(i) * TAU / float(sides)
		var a1 := float(i + 1) * TAU / float(sides)
		var p0 := Vector3(cos(a0) * radius, 0.0, sin(a0) * radius)
		var p1 := Vector3(cos(a1) * radius, 0.0, sin(a1) * radius)
		var t0 := p0 + Vector3(0.0, height, 0.0)
		var t1 := p1 + Vector3(0.0, height, 0.0)
		var n := (rot * Vector3(cos((a0 + a1) * 0.5), 0.0, sin((a0 + a1) * 0.5))).normalized()
		var w0 := base_center + rot * p0
		var w1 := base_center + rot * p1
		var wt0 := base_center + rot * t0
		var wt1 := base_center + rot * t1
		for v: Vector3 in [w0, w1, wt1, w0, wt1, wt0]:
			st.set_normal(n)
			st.set_color(col)
			st.add_vertex(v)
		# Top cap triangle
		var top_c := base_center + rot * Vector3(0.0, height, 0.0)
		var up_n := (rot * Vector3.UP).normalized()
		for v: Vector3 in [top_c, wt1, wt0]:
			st.set_normal(up_n)
			st.set_color(col * 1.05)
			st.add_vertex(v)


func _add_steam_plume(st: SurfaceTool, base_pos: Vector3, width: float, height: float, seed_val: float, warm_val: float) -> void:
	## Crossed vertical ribbon quads driven by STEAM_SHADER on Layer 4 (value 8, mirror-excluded).
	var hw := width * 0.5
	var c := Color(seed_val, warm_val, 0.0, 1.0)
	for ang_deg: float in [0.0, 60.0, 120.0]:
		var rad := deg_to_rad(ang_deg)
		var dx := Vector3(cos(rad) * hw, 0.0, sin(rad) * hw)
		var p0 := base_pos - dx
		var p1 := base_pos + dx
		var p2 := base_pos + dx + Vector3(0.0, height, 0.0)
		var p3 := base_pos - dx + Vector3(0.0, height, 0.0)
		var n := Vector3(-sin(rad), 0.0, cos(rad))
		var tris := [
			[p0, Vector2(0.0, 1.0)], [p1, Vector2(1.0, 1.0)], [p2, Vector2(1.0, 0.0)],
			[p0, Vector2(0.0, 1.0)], [p2, Vector2(1.0, 0.0)], [p3, Vector2(0.0, 0.0)],
		]
		for tv: Array in tris:
			st.set_normal(n)
			st.set_color(c)
			st.set_uv(tv[1] as Vector2)
			st.add_vertex(tv[0] as Vector3)


func _append_text_mesh(st: SurfaceTool, text: String, height: float, max_w: float, xf: Transform3D) -> void:
	var key := "%s|%.3f" % [text, height]
	if not _text_cache.has(key):
		var tm := TextMesh.new()
		tm.text = text
		tm.font_size = 36
		tm.pixel_size = height / 36.0
		tm.depth = 0.0
		tm.curve_step = 4.2
		tm.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		tm.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
		_text_cache[key] = tm
	var mesh: TextMesh = _text_cache[key]
	if mesh.get_surface_count() == 0:
		return
	var w := mesh.get_aabb().size.x
	var s := minf(1.0, max_w / w) if w > 0.001 else 1.0
	st.append_from(mesh, 0, Transform3D(xf.basis * Basis.from_scale(Vector3(s, s, 1.0)), xf.origin))


func _basis_from_z(z_dir: Vector3) -> Basis:
	var up := Vector3.UP if absf(z_dir.y) < 0.95 else Vector3.RIGHT
	var x := up.cross(z_dir).normalized()
	var y := z_dir.cross(x).normalized()
	return Basis(x, y, z_dir)
