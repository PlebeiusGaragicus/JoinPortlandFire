class_name PortlandMicroLandscaping
extends Node3D
## Core Southeast Portland Neighborhood Micro-Landscaping & Overhead PGE Utility Service Drops.
##
## Dresses ~350-500 residential & commercial lots across Station 9 / SE Cesar Chavez Blvd /
## Hawthorne / Belmont / Division with authentic Portland streetscape micro-details:
##   1. Dark Oregon Cedar Bark-Dust Planting Beds: terrain-conformed mulch strips tucked cleanly along
##      house foundations, front-yard borders & street-tree root wells (draped +0.035 m over DEM,
##      zero Z-fighting!).
##   2. Concrete Driveway Aprons, Curb Cuts & Stepped Concrete Front Walks: pale-grey brushed poured
##      concrete walkways bridging sidewalks to residential front porches (+ stepped risers on slopes)
##      and flared curb-cut driveway aprons ending cleanly at the curb edge (zero asphalt overlap!).
##   3. Craftsman Porch Details: wooden & wrought-iron porch railings, porch steps, residential curbside
##      mailboxes on cedar posts, terracotta/cedar porch planters with lush PNW foliage, and gleaming
##      brushed-brass house-number plaques with crisp embossed SE Portland address digits!
##   4. Overhead PGE Utility Service Drops (Pole-to-Eave!): realistic catenary black insulated triplex
##      power service cables (+ coax/fiber drop) swooping cleanly from real street PGE utility poles
##      directly to galvanized weatherhead conduit masts on the pole-facing eaves of nearby buildings!
##
## Performance Guard:
##   - Strictly <= 29 batched MultiMesh / ArrayMesh draw calls (26 core + 3 V16 Phase 3B streetscape!)
##   - Zero shadow casters on ground mulch, concrete walks, ADA domes, expansion joints, curb reveals, wires & porch micro-details
##   - Visibility cull: 125 m wires/ADA domes, 120 m curb reveals, 115 m expansion joints, 105 m walks/aprons, 90 m bark-dust, 85 m porch details
##   - Setup < 300 ms!
##
## Usage (main.gd):
##     var micro_land := PortlandMicroLandscaping.new()
##     add_child(micro_land)
##     micro_land.setup(world_data, weather_ctrl, v5_inst)

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const OVERRIDES_REL_DIR: String = "../data/building_overrides"

const BARK_CULL_M: float = 90.0
const WALK_CULL_M: float = 105.0
const PORCH_CULL_M: float = 85.0
const WIRE_CULL_M: float = 125.0
const ADA_CULL_M: float = 125.0            ## V16 Phase 3B: ADA yellow tactile warning domes (110..140 m)
const JOINT_CULL_M: float = 115.0          ## V16 Phase 3B: 1.52 m (5 ft) sidewalk concrete expansion joints
const CURB_REVEAL_CULL_M: float = 120.0    ## V16 Phase 3B: 3.04 m (10 ft) weathered concrete curb reveals
const BARK_LIFT_M: float = 0.035
const WALK_LIFT_M: float = 0.044
const CURB_MARGIN_M: float = 0.35
const SIDEWALK_PANEL_M: float = 1.52       ## 5 ft standard Portland PBOT poured concrete panel spacing
const CURB_SECTION_M: float = 3.04         ## 10 ft standard Portland concrete curb pour spacing
const ADA_PAD_W: float = 1.20              ## Official PBOT 48 in x 24 in detectable warning panel
const ADA_PAD_D: float = 0.62
const ADA_PAD_H: float = 0.018
const ROAD_CELL_M: float = 64.0
const POLE_CELL_M: float = 48.0
const BARK_SKIP_CELL_M: float = 16.0
const BLDG_CELL_M: float = 48.0
const BLDG_OBB_MARGIN_M: float = 0.35      ## V16 Phase 1C: +0.35 m strict rotated-OBB clearance!
const QUAD_SPLIT_X: float = -36.0
const QUAD_SPLIT_Z: float = 0.0
const RAMP_INTERVAL_S: float = 0.6

const MAX_LOTS: int = 490
const MAX_TREE_WELLS: int = 240
const POLE_ATTACH_H_M: float = 8.65       # Matches power_pole_pge.glb secondary neutral service spool
const TELECOM_ATTACH_H_M: float = 7.55    # Matches lower telecom/fiber lash height

# Station 9 hero apron & Fred Meyer exclusion zones
const STATION9_LOT := Rect2(-47.0, -37.0, 74.0, 59.0)
const STATION9_APRON_EXCLUDE := Rect2(-46.5, -18.5, 42.0, 34.0)
const STATION9_WIRE_CLEAR := Rect2(-46.5, -20.0, 64.0, 38.0)
const FRED_MEYER_LOT := Rect2(-165.0, -256.0, 115.0, 92.0)

## V16 Phase 3B verified arterial backbones across SE Cesar Chavez, SE Hawthorne, SE Belmont & SE Division
## used together with world_data.traffic_lanes for complete arterial intersection & sidewalk corner geometry.
const ARTERIAL_BACKBONES: Array[Dictionary] = [
	{
		"name": "chavez", "hw": 7.35, "z_tier": 0.040,
		"pts": [
			[-55.0, -961.7], [-49.1, -654.7], [-48.1, -608.4], [-45.6, -486.1],
			[-44.3, -416.2], [-46.1, -357.1], [-46.2, -288.7], [-46.6, -226.6],
			[-41.9, -216.7], [-38.8, -156.2], [-37.0, -120.0], [-36.3, -22.5],
			[-31.4, 206.6], [-29.6, 286.0], [-28.4, 344.2], [-22.9, 650.9], [-22.3, 808.5],
		],
	},
	{
		"name": "hawthorne", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-972.4, -159.5], [-566.5, -157.7], [-413.3, -157.1], [-337.5, -157.1],
			[-271.6, -156.9], [-167.3, -156.5], [-125.6, -156.2], [-38.8, -156.2],
			[62.0, -155.7], [167.3, -155.6], [246.2, -155.4], [550.0, -154.9], [837.8, -144.5],
		],
	},
	{
		"name": "belmont_w", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-973.0, -645.5], [-887.5, -646.7], [-564.7, -646.6], [-360.0, -645.2],
			[-163.5, -644.4], [-86.4, -644.4], [-49.1, -654.7],
		],
	},
	{
		"name": "belmont_e", "hw": 5.35, "z_tier": 0.022,
		"pts": [
			[-49.1, -654.7], [-14.5, -659.6], [224.6, -659.0], [552.2, -657.9], [866.8, -658.2],
		],
	},
	{
		"name": "division", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-961.3, 649.1], [-565.3, 649.8], [-350.0, 650.2], [-22.9, 650.9],
			[207.6, 650.5], [247.2, 634.9], [285.1, 600.9], [696.8, 593.9], [882.7, 592.5],
		],
	},
]

## Core pedestrian corridors for 1.52 m (5 ft) sidewalk concrete expansion joints & curb reveals:
## Hawthorne (37th-41st: x in [-280..180]) & Cesar Chavez (Station 9 to Hawthorne & Belmont: z in [-665..65]).
const CORE_PED_CORRIDORS: Array[Dictionary] = [
	{
		"name": "hawthorne_37_41", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-280.0, -156.9], [-271.6, -156.9], [-167.3, -156.5], [-125.6, -156.2],
			[-38.8, -156.2], [62.0, -155.7], [87.6, -155.6], [167.3, -155.6], [180.0, -155.6],
		],
	},
	{
		"name": "chavez_st9_belmont", "hw": 7.35, "z_tier": 0.040,
		"pts": [
			[-49.1, -665.0], [-49.1, -654.7], [-48.1, -608.4], [-45.6, -486.1],
			[-44.3, -416.2], [-46.1, -357.1], [-46.2, -288.7], [-46.6, -226.6],
			[-41.9, -216.7], [-38.8, -156.2], [-37.0, -120.0], [-36.3, -22.5], [-34.4, 65.0],
		],
	},
]

# Core neighborhood coverage: Station 9 + Hawthorne residential grid PLUS full Chavez Belmont->Division corridor!
const CORE_SQUARE := Rect2(-265.0, -265.0, 440.0, 530.0)     # x in [-265..175], z in [-265..265]
const CHAVEZ_STRIP := Rect2(-115.0, -700.0, 145.0, 1400.0)   # x in [-115..30], z in [-700..700]

# Compact verified OSM road network across core Station 9 / Hawthorne / Belmont / Division / Chavez:
# [ax, az, bx, bz, half_width]
const CORE_ROADS: Array[float] = [
	# SE Cesar E. Chavez Blvd
	-55.0, -961.7, -49.1, -654.7, 7.6,   -49.1, -654.7, -48.1, -608.4, 7.6,
	-48.1, -608.4, -45.6, -486.1, 7.6,   -45.6, -486.1, -44.3, -416.2, 7.6,
	-44.3, -416.2, -46.1, -357.1, 7.6,   -46.1, -357.1, -46.2, -288.7, 7.6,
	-46.2, -288.7, -46.6, -226.6, 7.6,   -46.6, -226.6, -41.9, -216.7, 7.6,
	-41.9, -216.7, -38.8, -156.2, 7.6,   -38.8, -156.2, -37.0, -120.0, 7.6,
	-37.0, -120.0, -36.3, -22.5, 7.6,    -36.3, -22.5, -31.4, 206.6, 7.6,
	-31.4, 206.6, -29.6, 286.0, 7.6,     -29.6, 286.0, -28.4, 344.2, 7.6,
	-28.4, 344.2, -22.9, 650.9, 7.6,     -22.9, 650.9, -22.3, 808.5, 7.6,
	# Major E-W arterials: Belmont, Hawthorne, Division
	-360.0, -645.2, -86.4, -644.4, 6.2,  -86.4, -644.4, -49.1, -654.7, 6.2,
	-49.1, -654.7, -14.5, -659.6, 5.4,   -14.5, -659.6, 224.6, -659.0, 5.4,
	-337.5, -157.1, -38.8, -156.2, 6.2,  -38.8, -156.2, 246.2, -155.4, 6.2,
	-350.0, 650.2, -22.9, 650.9, 6.2,    -22.9, 650.9, 207.6, 650.5, 6.2,
	# N-S neighborhood avenues (36th, 37th, 38th, 40th, 41st, 42nd)
	-337.5, -157.1, -339.4, 206.3, 4.55,
	-275.6, -725.0, -276.4, -249.3, 4.55, -276.4, -249.3, -271.6, -156.9, 4.55,
	-271.6, -156.9, -265.8, -89.9, 4.55,  -265.8, -89.9, -266.0, 126.1, 4.55,
	-266.0, 126.1, -264.6, 286.0, 4.55,   -264.6, 286.0, -263.6, 650.5, 4.55,
	-162.3, -724.0, -163.5, -644.4, 4.55, -163.5, -644.4, -164.8, -486.4, 4.55,
	-168.1, -407.7, -167.3, -156.5, 4.55, -125.6, -156.2, -125.0, 650.6, 4.55,
	-151.3, 650.6, -151.3, 888.1, 4.55,
	46.0, -725.0, 47.3, -659.3, 4.55,     90.7, -659.1, 90.6, -578.8, 4.55,
	63.3, -485.9, 62.0, -155.7, 4.55,     87.6, -155.6, 86.1, 207.1, 4.55,
	62.0, 419.6, 68.2, 650.7, 4.55,
	169.0, -485.7, 168.6, -192.1, 4.55,   168.6, -192.1, 166.7, -73.0, 4.55,
	166.7, -73.0, 166.5, 207.4, 4.55,     166.5, 207.4, 164.8, 286.9, 4.55,
	152.8, 286.9, 159.8, 650.7, 4.55,     149.5, 650.7, 148.7, 888.2, 4.55,
	# E-W neighborhood streets (Morrison -> Yamhill -> Taylor -> Salmon -> Main -> Madison -> Clay -> Market -> Mill -> Stephens -> Harrison -> Lincoln -> Grant -> Sherman -> Caruthers -> Ivon)
	-300.0, -724.6, -50.4, -724.6, 4.55,  -300.0, -565.8, -47.2, -565.3, 4.55,
	-47.5, -581.8, 227.6, -578.3, 4.55,   -300.0, -486.4, 169.0, -485.7, 4.55,
	-300.0, -408.0, 168.6, -406.9, 4.55,  -300.0, -328.0, 190.4, -327.3, 4.55,
	-300.0, -249.3, -168.4, -247.9, 4.55, -40.5, -248.0, 217.3, -248.3, 4.55,
	-265.8, -89.9, -169.5, -90.1, 4.55,   32.6, -87.4, 87.8, -90.4, 4.55,
	166.7, -73.0, 260.0, -72.8, 4.55,     -265.6, -22.2, -36.3, -22.5, 4.55,
	-266.2, 47.4, -125.8, 47.8, 4.55,     -266.0, 126.1, -32.8, 127.9, 4.55,
	-300.0, 206.3, 243.9, 207.3, 4.55,    -270.1, 285.5, 234.9, 286.9, 4.55,
	-28.4, 344.2, 254.8, 344.3, 4.55,     -300.0, 365.1, -125.0, 365.1, 4.55,
	-125.0, 420.7, 154.2, 419.8, 4.55,    -264.1, 442.0, -125.0, 441.4, 4.55,
	-264.0, 495.5, -125.0, 495.7, 4.55,   -25.1, 496.2, 155.6, 495.8, 4.55,
	-264.0, 571.8, -125.0, 572.3, 4.55,   -23.4, 572.7, 158.5, 572.8, 4.55,
	-151.2, 730.2, 150.0, 729.8, 4.55,
]

const BARK_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}
void fragment() {
	vec2 p = v_world.xz;
	// Oregon dark cedar bark-dust organic shredded mulch texture
	float chip = vn(p * 11.5) * 0.55 + vn(p * 29.0 + vec2(4.2, 1.7)) * 0.30 + h21(floor(p * 34.0)) * 0.15;
	vec3 dry_col = mix(vec3(0.085, 0.048, 0.028), vec3(0.21, 0.115, 0.062), chip);
	vec3 col = dry_col * mix(1.0, 0.62, wetness);
	ALBEDO = col;
	ROUGHNESS = mix(0.95, 0.56, wetness);
	METALLIC = 0.0;
}
"""

const CONCRETE_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
varying vec2 v_uv;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_uv = UV;
}
void fragment() {
	vec2 p = v_world.xz;
	float grain = vn(p * 7.5) * 0.58 + vn(p * 26.0) * 0.28 + vn(vec2(v_uv.x * 48.0, v_uv.y * 5.0)) * 0.14;
	// Crisp 1.52 m (5 ft) poured-concrete expansion joints + troweled picture-frame edge reveal
	float panel_f = abs(fract(v_uv.y / 1.52) - 0.5);
	float joint_l = smoothstep(0.468, 0.495, panel_f);
	float edge_d = min(v_uv.x, 1.0 - v_uv.x);
	float edge_hi = smoothstep(0.0, 0.065, edge_d);
	float frame_line = smoothstep(0.014, 0.0, abs(edge_d - 0.085)) * 0.22;
	float panel_var = (h21(vec2(floor(v_uv.y / 1.52), floor(p.x * 0.25))) - 0.5) * 0.07;
	vec3 base = mix(vec3(0.57, 0.56, 0.53), vec3(0.71, 0.70, 0.67), grain) + vec3(panel_var);
	base *= mix(0.82, 1.0, edge_hi);
	base *= (1.0 - joint_l * 0.42 - frame_line);
	// Subtle PNW moss tint right at the outer concrete borders and joint seams
	float moss = ((1.0 - edge_hi) + joint_l * 0.35) * smoothstep(0.48, 0.84, vn(p * 3.4));
	base = mix(base, vec3(0.22, 0.29, 0.15), clamp(moss * 0.38, 0.0, 0.45));
	ALBEDO = base * mix(1.0, 0.70, wetness);
	ROUGHNESS = mix(0.88, 0.30, wetness);
	METALLIC = 0.0;
}
"""

const ADA_DOME_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_local;
varying vec3 v_world;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_local = VERTEX;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}
void fragment() {
	// Official Portland PBOT Safety Yellow #E8B71A (sRGB -> linear via source-like linear values)
	vec3 yellow = vec3(0.807, 0.474, 0.010);
	float stipple = vn(v_local.xz * 72.0) * 0.6 + vn(v_world.xz * 4.5) * 0.4;
	// Subtle darkening in the mat valleys between truncated domes & brighter wear on raised dome caps
	float dome_h = smoothstep(0.009, 0.0175, v_local.y);
	float bevel_ao = smoothstep(-0.004, 0.011, v_local.y);
	vec3 col = yellow * mix(0.84, 1.08, dome_h) * mix(0.76, 1.0, bevel_ao);
	col *= 0.94 + 0.12 * stipple;
	// Subtle tire/boot grime near outer pad rim
	float grime = smoothstep(0.55, 0.92, vn(v_world.xz * 5.2)) * (1.0 - dome_h * 0.65) * 0.18;
	col = mix(col, vec3(0.16, 0.14, 0.10), grime);
	ALBEDO = col * mix(1.0, 0.80, wetness);
	ROUGHNESS = mix(0.58, 0.20, wetness);
	METALLIC = 0.0;
}
"""

const SIDEWALK_JOINT_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 p = v_world.xz;
	float n = vn(p * 18.0) * 0.65 + vn(p * 48.0) * 0.35;
	// Deep scored concrete control-joint shadow groove with subtle PNW moss flecks
	vec3 groove = mix(vec3(0.13, 0.135, 0.13), vec3(0.24, 0.24, 0.225), n);
	float moss = smoothstep(0.62, 0.90, vn(p * 6.5 + v_c.r * 13.0)) * 0.42;
	groove = mix(groove, vec3(0.14, 0.21, 0.09), moss);
	ALBEDO = groove * mix(1.0, 0.65, wetness);
	ROUGHNESS = mix(0.94, 0.38, wetness);
	METALLIC = 0.0;
}
"""

const CURB_REVEAL_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
varying vec3 v_local;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_local = VERTEX;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 p = v_world.xz;
	float grain = vn(p * 12.0) * 0.6 + vn(p * 34.0) * 0.4;
	float tone = mix(0.90, 1.08, v_c.r);
	// Weathered Portland poured-concrete curb cap with crisp dark edge reveal along gutter/verge faces
	vec3 conc = mix(vec3(0.50, 0.495, 0.475), vec3(0.66, 0.65, 0.625), grain) * tone;
	float edge_reveal = smoothstep(0.36, 0.49, abs(v_local.x));
	float end_joint = smoothstep(0.47, 0.50, abs(v_local.z));
	conc *= (1.0 - edge_reveal * 0.30 - end_joint * 0.48);
	float grime = smoothstep(0.58, 0.88, vn(p * 3.8)) * 0.16;
	conc = mix(conc, vec3(0.24, 0.27, 0.20), grime);
	ALBEDO = conc * mix(1.0, 0.72, wetness);
	ROUGHNESS = mix(0.90, 0.32, wetness);
	METALLIC = 0.0;
}
"""

const PROP_SHADER_CODE: String = """
shader_type spatial;
// INSTANCE_CUSTOM: r = roughness, g = metallic, b = pattern (1 = cedar wood, 2 = terracotta, 3 = brass)
varying vec3 v_p;
varying vec3 v_n;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	vec3 s = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	v_p = VERTEX * s;
	v_n = abs(NORMAL);
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 a = COLOR.rgb;
	vec2 q = v_n.y > 0.6 ? v_p.xz : (v_n.x > 0.6 ? v_p.zy : v_p.xy);
	int pat = int(v_c.b + 0.5);
	if (pat == 1) {
		a *= 0.78 + 0.30 * vn(vec2(q.x * 3.0, q.y * 36.0));
	} else if (pat == 2) {
		a *= 0.88 + 0.20 * vn(q * 18.0);
	}
	ALBEDO = a;
	ROUGHNESS = v_c.r;
	METALLIC = v_c.g;
}
"""

const COL_CEDAR := Color(0.46, 0.28, 0.15)
const COL_PORCH_CREAM := Color(0.88, 0.85, 0.78)
const COL_PORCH_SAGE := Color(0.38, 0.48, 0.40)
const COL_WROUGHT := Color(0.09, 0.10, 0.11)
const COL_CONC_STEP := Color(0.64, 0.63, 0.60)
const COL_TERRACOTTA := Color(0.68, 0.32, 0.18)
const COL_BRASS := Color(0.84, 0.66, 0.24)
const COL_MAIL_GREEN := Color(0.14, 0.30, 0.20)
const COL_MAIL_BLACK := Color(0.11, 0.12, 0.14)
const COL_MAIL_GALV := Color(0.68, 0.71, 0.74)
const COL_FLAG_RED := Color(0.84, 0.14, 0.12)
const COL_GALV_PIPE := Color(0.66, 0.68, 0.70)

const FOLIAGE_COLS: Array[Color] = [
	Color(0.16, 0.40, 0.16), Color(0.22, 0.46, 0.19), Color(0.13, 0.33, 0.17), Color(0.28, 0.48, 0.20),
]
const BLOOM_COLS: Array[Color] = [
	Color(0.88, 0.28, 0.42), Color(0.92, 0.76, 0.18), Color(0.56, 0.34, 0.78), Color(0.94, 0.92, 0.88),
]

var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController
var _rng := RandomNumberGenerator.new()

var _road_grid: Dictionary = {}
var _all_road_segs: Array = []             # Full arterial + traffic_lanes segments: [ax, az, bx, bz, hw, is_arterial, z_tier]
var _all_road_grid: Dictionary = {}
var _driveway_curb_pts: PackedVector2Array = PackedVector2Array()
var _pole_grid: Dictionary = {}
var _existing_bark_grid: Dictionary = {}
var _bldg_grid: Dictionary = {}            # Vector2i -> Array of [cx, cz, hu, hv, cos_y, sin_y]
var _poles: Array = []
var _collision_streamer: Node = null

var _unit_box: BoxMesh
var _unit_cyl: CylinderMesh
var _unit_ball: SphereMesh
var _ada_dome_mesh: ArrayMesh
var _bark_mat: ShaderMaterial
var _conc_mat: ShaderMaterial
var _prop_mat: ShaderMaterial
var _ada_mat: ShaderMaterial
var _joint_mat: ShaderMaterial
var _curb_mat: ShaderMaterial
var _wire_mat: StandardMaterial3D
var _digit_mat: StandardMaterial3D
var _digit_cache: Dictionary = {}    # "0".."9" -> [verts, norms, idx, width]

var _quads: Array[QuadChunk] = []
var _digit_halves: Array[DigitBuf] = []   # 2 halves (North/South)
var _ada_items: Array = []                # [Transform3D, Color, Color custom] -> 1 MultiMesh draw call!
var _joint_items: Array = []              # [Transform3D, Color, Color custom] -> 1 MultiMesh draw call!
var _curb_items: Array = []               # [Transform3D, Color, Color custom] -> 1 MultiMesh draw call!
var _tick: float = 0.0
var _last_wet: float = -1.0


class MeshAccum:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var idx := PackedInt32Array()

	func add_quad(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, u0: float, u1: float, v0: float, v1: float) -> void:
		var base: int = verts.size()
		var n: Vector3 = (p2 - p0).cross(p1 - p0).normalized()
		if n.y < 0.0:
			n = -n
		verts.append(p0); verts.append(p1); verts.append(p2); verts.append(p3)
		norms.append(n); norms.append(n); norms.append(n); norms.append(n)
		uvs.append(Vector2(u0, v0)); uvs.append(Vector2(u1, v0))
		uvs.append(Vector2(u1, v1)); uvs.append(Vector2(u0, v1))
		idx.append(base); idx.append(base + 1); idx.append(base + 2)
		idx.append(base); idx.append(base + 2); idx.append(base + 3)

	func to_array_mesh() -> ArrayMesh:
		if verts.is_empty():
			return null
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = verts
		arr[Mesh.ARRAY_NORMAL] = norms
		arr[Mesh.ARRAY_TEX_UV] = uvs
		arr[Mesh.ARRAY_INDEX] = idx
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return am


class WireAccum:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()

	func add_catenary(p0: Vector3, p1: Vector3, sag_m: float, radius: float, segs: int) -> void:
		var dir: Vector3 = p1 - p0
		var h_len: float = Vector2(dir.x, dir.z).length()
		if h_len < 0.5:
			return
		var side: Vector3 = Vector3(-dir.z, 0.0, dir.x).normalized()
		var up := Vector3.UP
		# 3-sided triangular prism cross-section along catenary: clean from EVERY angle, ultra-lightweight!
		var ring_dirs: Array[Vector3] = [
			up,
			side * 0.866 - up * 0.5,
			-side * 0.866 - up * 0.5,
		]
		var base_start: int = verts.size()
		for i in range(segs + 1):
			var t: float = float(i) / float(segs)
			var sag: float = 4.0 * sag_m * t * (1.0 - t)
			var c: Vector3 = p0.lerp(p1, t) - Vector3(0.0, sag, 0.0)
			for rd: Vector3 in ring_dirs:
				verts.append(c + rd * radius)
				norms.append(rd)
		for i in range(segs):
			var r0: int = base_start + i * 3
			var r1: int = r0 + 3
			for k in range(3):
				var kn: int = (k + 1) % 3
				idx.append(r0 + k); idx.append(r1 + k); idx.append(r1 + kn)
				idx.append(r0 + k); idx.append(r1 + kn); idx.append(r0 + kn)

	func to_array_mesh() -> ArrayMesh:
		if verts.is_empty():
			return null
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = verts
		arr[Mesh.ARRAY_NORMAL] = norms
		arr[Mesh.ARRAY_INDEX] = idx
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return am


class DigitBuf:
	var label: String
	var origin: Vector3
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()

	func _init(p_label: String, p_origin: Vector3) -> void:
		label = p_label
		origin = p_origin


class QuadChunk:
	var label: String
	var origin: Vector3
	var bark := MeshAccum.new()
	var walk := MeshAccum.new()
	var wire := WireAccum.new()
	var boxes: Array = []   # [Transform3D, linear Color, custom Color]
	var cyls: Array = []
	var balls: Array = []

	func _init(p_label: String, p_origin: Vector3) -> void:
		label = p_label
		origin = p_origin


# =============================================================================
# SETUP & WETNESS SYNC
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if wd == null:
		push_warning("PortlandMicroLandscaping: WorldData missing")
		return
	if _wd != null:
		return
	_wd = wd
	_wx = wx
	_rng.seed = 9721409
	var t0: int = Time.get_ticks_msec()

	for key: String in [
		"lots_dressed", "bark_beds", "tree_wells", "front_walks", "driveway_aprons",
		"porch_railings", "mailboxes", "planters", "house_plaques", "service_drops",
		"ada_tactile_domes", "ada_intersections", "sidewalk_joints", "curb_reveals",
		"draw_calls", "streetscape_draw_calls", "prop_instances", "asphalt_overlaps", "setup_ms",
		"obb_rejected", "obb_rejected_bark", "obb_rejected_walks", "obb_rejected_railings",
		"obb_rejected_planters", "obb_rejected_mailboxes", "obb_rejected_streetscape",
	]:
		stats[key] = 0

	var inst: Dictionary = instances_dict
	if inst.is_empty():
		inst = _load_json_dict(INSTANCES_PATH)

	_find_collision_streamer()
	_build_road_grid()
	_build_streetscape_road_index()
	_build_bldg_grid(inst)
	_index_poles_and_existing_bark(inst)
	_build_resources()
	_init_chunks()

	var lots: Array = _collect_core_lots(inst)
	for lot: Dictionary in lots:
		_dress_lot(lot)

	_build_tree_root_wells(inst)
	_build_ada_tactile_domes(inst)
	_build_sidewalk_joints_and_curb_reveals()
	_commit_all()
	_digit_cache.clear()
	_bldg_grid.clear()
	_all_road_segs.clear()
	_all_road_grid.clear()
	_driveway_curb_pts.clear()
	_ada_items.clear()
	_joint_items.clear()
	_curb_items.clear()
	_apply_wetness(true)
	stats["setup_ms"] = Time.get_ticks_msec() - t0

	print("  PortlandMicroLandscaping: %d lots dressed | %d bark-dust beds (%d foundation + %d tree wells) | %d walks, %d aprons | %d railings, %d mailboxes, %d planters, %d plaques | %d ADA tactile domes (%d intersections), %d sidewalk joints, %d curb reveals | %d OBB-rejected (bark=%d, walks=%d, rail=%d, plan=%d, mail=%d, street=%d) | %d PGE drops | %d draw calls (+%d streetscape) in %d ms" % [
		stats["lots_dressed"], stats["bark_beds"] + stats["tree_wells"], stats["bark_beds"], stats["tree_wells"],
		stats["front_walks"], stats["driveway_aprons"], stats["porch_railings"], stats["mailboxes"],
		stats["planters"], stats["house_plaques"], stats["ada_tactile_domes"], stats["ada_intersections"],
		stats["sidewalk_joints"], stats["curb_reveals"], stats["obb_rejected"], stats["obb_rejected_bark"],
		stats["obb_rejected_walks"], stats["obb_rejected_railings"], stats["obb_rejected_planters"],
		stats["obb_rejected_mailboxes"], stats["obb_rejected_streetscape"], stats["service_drops"],
		stats["draw_calls"], stats["streetscape_draw_calls"], stats["setup_ms"],
	])


func _process(delta: float) -> void:
	_tick += delta
	if _tick >= RAMP_INTERVAL_S:
		_tick = 0.0
		_apply_wetness(false)


func _apply_wetness(force: bool) -> void:
	if _bark_mat == null:
		return
	var w: float = 0.0
	if _wx != null and is_instance_valid(_wx):
		var ri: Variant = _wx.get("rain_intensity")
		if typeof(ri) == TYPE_FLOAT or typeof(ri) == TYPE_INT:
			w = clampf(float(ri), 0.0, 1.0)
	if not force and absf(w - _last_wet) < 0.02:
		return
	_last_wet = w
	_bark_mat.set_shader_parameter("wetness", w)
	_conc_mat.set_shader_parameter("wetness", w)
	if _ada_mat != null:
		_ada_mat.set_shader_parameter("wetness", w)
	if _joint_mat != null:
		_joint_mat.set_shader_parameter("wetness", w)
	if _curb_mat != null:
		_curb_mat.set_shader_parameter("wetness", w)


# =============================================================================
# SPATIAL INDEXING & LOT SELECTION
# =============================================================================

func _load_json_dict(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	return parsed if parsed is Dictionary else {}


func _build_road_grid() -> void:
	var n_segs: int = CORE_ROADS.size() / 5
	for si in range(n_segs):
		var base: int = si * 5
		var ax: float = CORE_ROADS[base]
		var az: float = CORE_ROADS[base + 1]
		var bx: float = CORE_ROADS[base + 2]
		var bz: float = CORE_ROADS[base + 3]
		var pad: float = CORE_ROADS[base + 4] + 28.0
		var ix0: int = int(floor((minf(ax, bx) - pad) / ROAD_CELL_M))
		var ix1: int = int(floor((maxf(ax, bx) + pad) / ROAD_CELL_M))
		var iz0: int = int(floor((minf(az, bz) - pad) / ROAD_CELL_M))
		var iz1: int = int(floor((maxf(az, bz) + pad) / ROAD_CELL_M))
		for ix in range(ix0, ix1 + 1):
			for iz in range(iz0, iz1 + 1):
				var key := Vector2i(ix, iz)
				if not _road_grid.has(key):
					_road_grid[key] = PackedInt32Array()
				var arr: PackedInt32Array = _road_grid[key]
				arr.append(si)
				_road_grid[key] = arr


func _nearest_road_info(p: Vector2) -> Dictionary:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best_clr: float = 999.0
	var best_q := p
	var best_hw: float = 4.55
	if _road_grid.has(key):
		var list: PackedInt32Array = _road_grid[key]
		for si: int in list:
			var base: int = si * 5
			var a := Vector2(CORE_ROADS[base], CORE_ROADS[base + 1])
			var b := Vector2(CORE_ROADS[base + 2], CORE_ROADS[base + 3])
			var hw: float = CORE_ROADS[base + 4]
			var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
			var clr: float = p.distance_to(q) - hw
			if clr < best_clr:
				best_clr = clr
				best_q = q
				best_hw = hw
	return {"clr": best_clr, "q": best_q, "hw": best_hw}


func road_clearance(p: Vector2) -> float:
	return float(_nearest_road_info(p)["clr"])


## V16 Phase 1C: Exact rotated-OBB spatial hash of ALL building_obbs + walkin_colliders (matches CollisionStreamer 1:1).
func _build_bldg_grid(inst: Dictionary) -> void:
	_bldg_grid.clear()
	for src_key: String in ["building_obbs", "walkin_colliders"]:
		for b: Variant in inst.get(src_key, []):
			if not (b is Array) or (b as Array).size() < 7:
				continue
			var cx: float = float(b[0])
			var cz: float = float(b[1])
			var hu: float = float(b[2]) * 0.5
			var hv: float = float(b[3]) * 0.5
			var yaw: float = float(b[4])
			var rec: Array = [cx, cz, hu, hv, cos(yaw), sin(yaw)]
			var reach: float = sqrt(hu * hu + hv * hv) + 2.5
			var x0: int = int(floor((cx - reach) / BLDG_CELL_M))
			var x1: int = int(floor((cx + reach) / BLDG_CELL_M))
			var z0: int = int(floor((cz - reach) / BLDG_CELL_M))
			var z1: int = int(floor((cz + reach) / BLDG_CELL_M))
			for gx in range(x0, x1 + 1):
				for gz in range(z0, z1 + 1):
					var k := Vector2i(gx, gz)
					if not _bldg_grid.has(k):
						_bldg_grid[k] = []
					(_bldg_grid[k] as Array).append(rec)


## Exact signed distance from 2D world point p (x, z) to nearest rotated building OBB wall (negative = inside).
func _min_building_dist(p: Vector2) -> float:
	var cell := Vector2i(int(floor(p.x / BLDG_CELL_M)), int(floor(p.y / BLDG_CELL_M)))
	var list: Variant = _bldg_grid.get(cell)
	if list == null:
		return 1e6
	var best_d: float = 1e6
	for rec: Array in list:
		var dx: float = p.x - float(rec[0])
		var dz: float = p.y - float(rec[1])
		var c: float = float(rec[4])
		var s: float = float(rec[5])
		var lx: float = dx * c - dz * s
		var lz: float = dx * s + dz * c
		var ex: float = absf(lx) - float(rec[2])
		var ez: float = absf(lz) - float(rec[3])
		var d: float = maxf(ex, ez) if (ex <= 0.0 and ez <= 0.0) else sqrt(maxf(ex, 0.0) * maxf(ex, 0.0) + maxf(ez, 0.0) * maxf(ez, 0.0))
		if d < best_d:
			best_d = d
	return best_d


func _is_clear_of_buildings(p: Vector2, margin: float = BLDG_OBB_MARGIN_M) -> bool:
	return _min_building_dist(p) >= margin


func _is_strip_clear_of_buildings(center: Vector2, u_dir: Vector2, v_dir: Vector2, width_u: float, depth_v: float, margin: float = BLDG_OBB_MARGIN_M) -> bool:
	if not _is_clear_of_buildings(center, margin):
		return false
	var hu: float = width_u * 0.5
	var hv: float = depth_v * 0.5
	for su: float in [-1.0, 0.0, 1.0]:
		for sv: float in [-1.0, 1.0]:
			if not _is_clear_of_buildings(center + u_dir * (su * hu) + v_dir * (sv * hv), margin):
				return false
	return true


func _is_segment_clear_of_buildings(a: Vector2, b: Vector2, tan_2d: Vector2, half_w: float, margin: float = BLDG_OBB_MARGIN_M) -> bool:
	var segs: int = maxi(2, int(ceil(a.distance_to(b) / 1.5)))
	for i in range(segs + 1):
		var c: Vector2 = a.lerp(b, float(i) / float(segs))
		if not _is_clear_of_buildings(c, margin):
			return false
		if not _is_clear_of_buildings(c - tan_2d * half_w, margin):
			return false
		if not _is_clear_of_buildings(c + tan_2d * half_w, margin):
			return false
	return true


func _note_obb_reject(bucket_key: String) -> void:
	stats["obb_rejected"] = int(stats["obb_rejected"]) + 1
	stats[bucket_key] = int(stats[bucket_key]) + 1


func _index_poles_and_existing_bark(inst: Dictionary) -> void:
	for p: Variant in inst.get("power_poles", []):
		if not (p is Array) or (p as Array).size() < 3:
			continue
		var gx: float = float(p[0])
		var gy: float = float(p[1])
		var gz: float = float(p[2])
		if gx < -340.0 or gx > 250.0 or gz < -780.0 or gz > 780.0:
			continue
		var idx: int = _poles.size()
		_poles.append(Vector3(gx, gy, gz))
		var key := Vector2i(int(floor(gx / POLE_CELL_M)), int(floor(gz / POLE_CELL_M)))
		if not _pole_grid.has(key):
			_pole_grid[key] = PackedInt32Array()
		var arr: PackedInt32Array = _pole_grid[key]
		arr.append(idx)
		_pole_grid[key] = arr

	for b: Variant in inst.get("bark_beds", []):
		if not (b is Array) or (b as Array).size() < 3:
			continue
		var bx: float = float(b[0])
		var bz: float = float(b[2])
		var key := Vector2i(int(floor(bx / BARK_SKIP_CELL_M)), int(floor(bz / BARK_SKIP_CELL_M)))
		if not _existing_bark_grid.has(key):
			_existing_bark_grid[key] = PackedVector2Array()
		var arr: PackedVector2Array = _existing_bark_grid[key]
		arr.append(Vector2(bx, bz))
		_existing_bark_grid[key] = arr


func _near_existing_bark(p: Vector2, min_d: float) -> bool:
	var cx: int = int(floor(p.x / BARK_SKIP_CELL_M))
	var cz: int = int(floor(p.y / BARK_SKIP_CELL_M))
	var min_d2: float = min_d * min_d
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var key := Vector2i(cx + dx, cz + dz)
			if not _existing_bark_grid.has(key):
				continue
			var pts: PackedVector2Array = _existing_bark_grid[key]
			for bp: Vector2 in pts:
				if p.distance_squared_to(bp) < min_d2:
					return true
	return false


func _find_nearest_pole(p: Vector2, max_dist: float) -> Vector3:
	var cx: int = int(floor(p.x / POLE_CELL_M))
	var cz: int = int(floor(p.y / POLE_CELL_M))
	var best_d2: float = max_dist * max_dist
	var best := Vector3(INF, 0.0, 0.0)
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var key := Vector2i(cx + dx, cz + dz)
			if not _pole_grid.has(key):
				continue
			var idxs: PackedInt32Array = _pole_grid[key]
			for idx: int in idxs:
				var pole: Vector3 = _poles[idx]
				var ddx: float = pole.x - p.x
				var ddz: float = pole.z - p.y
				var d2: float = ddx * ddx + ddz * ddz
				if d2 >= 16.0 and d2 < best_d2:
					best_d2 = d2
					best = pole
	return best


func _collect_core_lots(inst: Dictionary) -> Array:
	var candidates: Array = []
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Variant in inst.get(key, []):
			if not (r is Array) or (r as Array).size() < 7:
				continue
			var cx: float = float(r[0])
			if cx < -265.0 or cx > 175.0:
				continue
			var cz: float = float(r[1])
			if cz < -700.0 or cz > 700.0:
				continue
			var sx: float = float(r[2])
			var sz: float = float(r[3])
			var area: float = sx * sz
			if area < 34.0 or area > 2200.0:
				continue
			var pt := Vector2(cx, cz)
			if not (CORE_SQUARE.has_point(pt) or CHAVEZ_STRIP.has_point(pt)):
				continue
			if STATION9_LOT.has_point(pt) or FRED_MEYER_LOT.has_point(pt):
				continue
			var d_st9: float = pt.distance_squared_to(Vector2(-36.0, 0.0))
			candidates.append({
				"cx": cx, "cz": cz, "sx": sx, "sz": sz,
				"yaw": float(r[4]), "y1": float(r[6]),
				"area": area, "dist2": d_st9,
			})

	# Sort closest-first so Station 9 + Chavez + Hawthorne + Belmont + Division core gets 100% coverage!
	candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["dist2"]) < float(b["dist2"]))
	if candidates.size() > MAX_LOTS:
		candidates.resize(MAX_LOTS)
	return candidates


# =============================================================================
# RESOURCES & 4 QUADRANT CHUNKS (TOTAL <= 26 DRAW CALLS!)
# =============================================================================

func _build_resources() -> void:
	_unit_box = BoxMesh.new()
	_unit_cyl = CylinderMesh.new()
	_unit_cyl.top_radius = 0.5
	_unit_cyl.bottom_radius = 0.5
	_unit_cyl.height = 1.0
	_unit_cyl.radial_segments = 8
	_unit_cyl.rings = 1
	_unit_ball = SphereMesh.new()
	_unit_ball.radial_segments = 8
	_unit_ball.rings = 4

	var bs := Shader.new()
	bs.code = BARK_SHADER_CODE
	_bark_mat = ShaderMaterial.new()
	_bark_mat.shader = bs

	var cs := Shader.new()
	cs.code = CONCRETE_SHADER_CODE
	_conc_mat = ShaderMaterial.new()
	_conc_mat.shader = cs

	var ps := Shader.new()
	ps.code = PROP_SHADER_CODE
	_prop_mat = ShaderMaterial.new()
	_prop_mat.shader = ps

	var as_sh := Shader.new()
	as_sh.code = ADA_DOME_SHADER_CODE
	_ada_mat = ShaderMaterial.new()
	_ada_mat.shader = as_sh

	var js := Shader.new()
	js.code = SIDEWALK_JOINT_SHADER_CODE
	_joint_mat = ShaderMaterial.new()
	_joint_mat.shader = js

	var crs := Shader.new()
	crs.code = CURB_REVEAL_SHADER_CODE
	_curb_mat = ShaderMaterial.new()
	_curb_mat.shader = crs

	_ada_dome_mesh = _build_ada_dome_mesh()

	_wire_mat = StandardMaterial3D.new()
	_wire_mat.albedo_color = Color(0.045, 0.048, 0.055)
	_wire_mat.roughness = 0.72
	_wire_mat.metallic = 0.08

	_digit_mat = StandardMaterial3D.new()
	_digit_mat.albedo_color = Color(0.08, 0.06, 0.04)
	_digit_mat.roughness = 0.35
	_digit_mat.metallic = 0.30

	# Cache ONLY the 10 digits "0".."9" (~3 ms total!) so 400+ brass house-number plaques build instantaneously!
	var font_used: Font = ThemeDB.fallback_font
	if not OS.has_feature("web"):
		var sf := SystemFont.new()
		sf.font_names = PackedStringArray(["Helvetica Neue", "Arial", "sans-serif"])
		sf.font_weight = 700
		font_used = sf
	for d_idx in range(10):
		var ch: String = str(d_idx)
		var tm := TextMesh.new()
		tm.text = ch
		tm.font = font_used
		tm.font_size = 16
		tm.pixel_size = 0.0068
		tm.depth = 0.008
		tm.curve_step = 6.5
		var arr: Array = tm.get_mesh_arrays()
		var bb: AABB = tm.get_aabb()
		if not arr.is_empty():
			var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
			var ii: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
			_digit_cache[ch] = [v, nn, ii, bb.size.x, bb.get_center()]


func _init_chunks() -> void:
	_quads = [
		QuadChunk.new("MicroNW", Vector3(-160.0, 50.0, -300.0)),
		QuadChunk.new("MicroNE", Vector3(  80.0, 50.0, -300.0)),
		QuadChunk.new("MicroSW", Vector3(-160.0, 48.0,  300.0)),
		QuadChunk.new("MicroSE", Vector3(  80.0, 48.0,  300.0)),
	]
	_digit_halves = [
		DigitBuf.new("PlaqueDigitsNorth", Vector3(-36.0, 50.0, -300.0)),
		DigitBuf.new("PlaqueDigitsSouth", Vector3(-36.0, 48.0,  300.0)),
	]


func _quad_for(gx: float, gz: float) -> QuadChunk:
	var idx: int = (1 if gx >= QUAD_SPLIT_X else 0) + (2 if gz >= QUAD_SPLIT_Z else 0)
	return _quads[idx]


func _push_box(q: QuadChunk, xf: Transform3D, col: Color, rough: float = 0.68, metal: float = 0.0, pat: float = 0.0) -> void:
	var loc := Transform3D(xf.basis, xf.origin - q.origin)
	q.boxes.append([loc, col.srgb_to_linear(), Color(rough, metal, pat)])
	stats["prop_instances"] += 1


func _push_cyl(q: QuadChunk, xf: Transform3D, col: Color, rough: float = 0.55, metal: float = 0.0, pat: float = 0.0) -> void:
	var loc := Transform3D(xf.basis, xf.origin - q.origin)
	q.cyls.append([loc, col.srgb_to_linear(), Color(rough, metal, pat)])
	stats["prop_instances"] += 1


func _push_ball(q: QuadChunk, xf: Transform3D, col: Color, rough: float = 0.78) -> void:
	var loc := Transform3D(xf.basis, xf.origin - q.origin)
	q.balls.append([loc, col.srgb_to_linear(), Color(rough, 0.0, 0.0)])
	stats["prop_instances"] += 1


# =============================================================================
# PER-LOT MICRO-LANDSCAPING & POLE-TO-EAVE SERVICE DROP
# =============================================================================

func _dress_lot(lot: Dictionary) -> void:
	var cx: float = float(lot["cx"])
	var cz: float = float(lot["cz"])
	var sx: float = float(lot["sx"])
	var sz: float = float(lot["sz"])
	var yaw: float = float(lot["yaw"])
	var y1: float = float(lot["y1"])
	var area: float = float(lot["area"])

	var pt := Vector2(cx, cz)
	var rinfo: Dictionary = _nearest_road_info(pt)
	var r_clr: float = float(rinfo["clr"])
	if r_clr > 36.0:
		return
	var r_q: Vector2 = rinfo["q"]
	var to_street := (r_q - pt).normalized()
	if to_street.length_squared() < 0.01:
		return

	# Find the exact rotated OBB face pointing toward the nearest street (zero per-lot array allocations!)
	var u := Vector2(cos(yaw), -sin(yaw))
	var v := Vector2(sin(yaw), cos(yaw))
	var du: float = u.dot(to_street)
	var dv: float = v.dot(to_street)
	var out_n: Vector2
	var half_depth: float
	var front_w: float
	if absf(du) >= absf(dv):
		out_n = u if du >= 0.0 else -u
		half_depth = sx * 0.5
		front_w = sz
	else:
		out_n = v if dv >= 0.0 else -v
		half_depth = sz * 0.5
		front_w = sx

	var tan_2d := Vector2(-out_n.y, out_n.x)    # tangent along front facade
	var wall_center := Vector2(cx + out_n.x * half_depth, cz + out_n.y * half_depth)
	var wall_clr: float = road_clearance(wall_center)
	if wall_clr < 0.85:
		return

	var q: QuadChunk = _quad_for(cx, cz)
	var is_residential: bool = area < 340.0 and front_w < 20.0
	var ground_y: float = _wd.sample_height(wall_center.x, wall_center.y)
	var facade_frame := Transform3D(
		Basis(Vector3(tan_2d.x, 0.0, tan_2d.y), Vector3.UP, Vector3(out_n.x, 0.0, out_n.y)),
		Vector3(wall_center.x, ground_y, wall_center.y)
	)

	# 1. DARK OREGON CEDAR BARK-DUST FOUNDATION PLANTING BEDS (draped +0.035m over DEM, strict +0.35m OBB margin!)
	if wall_clr >= 2.05 and not _near_existing_bark(wall_center + out_n * 0.9, 1.4):
		var bed_d: float = clampf(minf(1.25, wall_clr - 1.50), 0.55, 1.25)
		if is_residential and front_w >= 6.5:
			# Split left & right of front porch walk so bark-dust frames the walkway cleanly!
			var side_w: float = maxf(1.5, (front_w - 2.40) * 0.5)
			for sgn: float in [-1.0, 1.0]:
				var strip_c: Vector2 = wall_center + tan_2d * (sgn * (1.20 + side_w * 0.5)) + out_n * (bed_d * 0.5 + BLDG_OBB_MARGIN_M + 0.02)
				if road_clearance(strip_c) >= CURB_MARGIN_M + bed_d * 0.5:
					if _is_strip_clear_of_buildings(strip_c, tan_2d, out_n, side_w, bed_d, BLDG_OBB_MARGIN_M):
						_add_draped_strip(q.bark, q.origin, strip_c, tan_2d, out_n, side_w, bed_d, BARK_LIFT_M, 2)
						stats["bark_beds"] += 1
					else:
						_note_obb_reject("obb_rejected_bark")
		else:
			var strip_w: float = clampf(front_w - 1.2, 2.2, 10.0)
			var strip_c: Vector2 = wall_center + out_n * (bed_d * 0.5 + BLDG_OBB_MARGIN_M + 0.02)
			if road_clearance(strip_c) >= CURB_MARGIN_M + bed_d * 0.5:
				if _is_strip_clear_of_buildings(strip_c, tan_2d, out_n, strip_w, bed_d, BLDG_OBB_MARGIN_M):
					_add_draped_strip(q.bark, q.origin, strip_c, tan_2d, out_n, strip_w, bed_d, BARK_LIFT_M, 3)
					stats["bark_beds"] += 1
				else:
					_note_obb_reject("obb_rejected_bark")

	# 2. RESIDENTIAL CONCRETE FRONT WALK, STEPPED LANDING, FLARED DRIVEWAY APRON & CRAFTSMAN PORCH DETAILS
	if is_residential:
		var walk_len: float = clampf(wall_clr - 1.85, 0.0, 11.5)
		if walk_len >= 1.4:
			var walk_start: Vector2 = wall_center + out_n * 0.96
			var walk_end: Vector2 = walk_start + out_n * walk_len
			if road_clearance(walk_end) >= CURB_MARGIN_M:
				if _is_segment_clear_of_buildings(walk_start, walk_end, tan_2d, 0.575, BLDG_OBB_MARGIN_M):
					_add_draped_walkway(q.walk, q.origin, walk_start, walk_end, tan_2d, 1.15)
					stats["front_walks"] += 1
				else:
					_note_obb_reject("obb_rejected_walks")

				# Curbside residential mailbox on cedar post tucked neatly beside front walk!
				var mb_p2: Vector2 = walk_end - out_n * 0.45 + tan_2d * 0.92
				if road_clearance(mb_p2) >= CURB_MARGIN_M + 0.25:
					if _is_clear_of_buildings(mb_p2, BLDG_OBB_MARGIN_M + 0.15):
						_add_mailbox(q, mb_p2, out_n)
						stats["mailboxes"] += 1
					else:
						_note_obb_reject("obb_rejected_mailboxes")

		# Flared concrete driveway apron & curb cut on ~68% of residential lots with clear side yard
		var lot_hash: int = abs(int(cx * 13.0 + cz * 7.0))
		if wall_clr >= 4.2 and (lot_hash % 10) < 7:
			var drv_side: float = 1.0 if (lot_hash % 2 == 0) else -1.0
			var drv_off: float = drv_side * (front_w * 0.5 + 1.85)
			var drv_in: Vector2 = wall_center + tan_2d * drv_off + out_n * (BLDG_OBB_MARGIN_M + 0.05)
			var drv_clr: float = road_clearance(drv_in)
			if drv_clr >= 3.2 and drv_clr <= 15.0:
				var drv_len: float = drv_clr - 0.12
				var drv_curb: Vector2 = drv_in + out_n * drv_len
				if road_clearance(drv_curb) >= 0.05 and not STATION9_LOT.has_point(drv_curb):
					if _is_segment_clear_of_buildings(drv_in, drv_curb, tan_2d, 1.425, BLDG_OBB_MARGIN_M):
						_add_flared_driveway_apron(q.walk, q.origin, drv_in, drv_curb, tan_2d, out_n, 2.85)
						_driveway_curb_pts.append(drv_curb)
						stats["driveway_aprons"] += 1
					else:
						_note_obb_reject("obb_rejected_walks")

		# Craftsman porch steps, railings (wood or wrought iron), planters & brass house-number plaque!
		if wall_clr >= 1.95:
			_add_craftsman_porch(q, facade_frame, front_w, lot_hash, cx, cz)

	# 3. OVERHEAD PGE UTILITY SERVICE DROP (REAL POLE -> WEATHERHEAD EAVE!)
	var pole: Vector3 = _find_nearest_pole(pt, 36.0)
	if pole.x < 1e9:
		var to_pole := Vector2(pole.x - cx, pole.z - cz).normalized()
		# Closest face on the building's rotated OBB perimeter facing the pole
		var pu: float = u.dot(to_pole)
		var pv: float = v.dot(to_pole)
		var eave_n: Vector2
		var eave_d: float
		if absf(pu) >= absf(pv):
			eave_n = u if pu >= 0.0 else -u
			eave_d = sx * 0.5
		else:
			eave_n = v if pv >= 0.0 else -v
			eave_d = sz * 0.5
		var eave_2d := Vector2(cx + eave_n.x * (eave_d + 0.06), cz + eave_n.y * (eave_d + 0.06))
		var mid_2d := (eave_2d + Vector2(pole.x, pole.z)) * 0.5
		if not STATION9_WIRE_CLEAR.has_point(eave_2d) and not STATION9_WIRE_CLEAR.has_point(mid_2d):
			var span: float = eave_2d.distance_to(Vector2(pole.x, pole.z))
			if span >= 3.8 and span <= 34.0:
				var eave_g: float = _wd.sample_height(eave_2d.x, eave_2d.y)
				var pole_top := Vector3(pole.x, pole.y + POLE_ATTACH_H_M, pole.z)
				var eave_y: float = clampf(y1 - 0.35, eave_g + 3.4, pole.y + POLE_ATTACH_H_M - 0.35)
				var eave_pt := Vector3(eave_2d.x, eave_y, eave_2d.y)
				var sag: float = clampf(span * 0.030, 0.22, 0.78)
				q.wire.add_catenary(pole_top - q.origin, eave_pt - q.origin, sag, 0.025, 5)
				# Secondary lower fiber/coax drop on ~55% of lots
				if (abs(int(cx + cz)) % 11) < 6:
					var tel_p0 := Vector3(pole.x, pole.y + TELECOM_ATTACH_H_M, pole.z)
					var tel_p1 := Vector3(eave_2d.x, maxf(eave_g + 3.1, eave_y - 0.28), eave_2d.y)
					q.wire.add_catenary(tel_p0 - q.origin, tel_p1 - q.origin, sag * 1.15, 0.017, 5)
				# Galvanized weatherhead conduit riser mast on the eave (only if clear of overlapping neighbor OBBs!)
				if _min_building_dist(eave_2d) >= 0.0:
					_push_cyl(
						q,
						Transform3D(Basis.from_scale(Vector3(0.055, 0.56, 0.055)), eave_pt + Vector3(0.0, 0.08, 0.0)),
						COL_GALV_PIPE, 0.38, 0.78
					)
				stats["service_drops"] += 1

	stats["lots_dressed"] += 1


# =============================================================================
# TERRAIN-DRAPED MESH BUILDERS (ZERO Z-FIGHTING!)
# =============================================================================

func _sample_pt(p2: Vector2, lift: float, origin: Vector3) -> Vector3:
	return Vector3(p2.x, _wd.sample_height(p2.x, p2.y) + lift, p2.y) - origin


func _add_draped_strip(
	acc: MeshAccum, origin: Vector3, center: Vector2,
	u_dir: Vector2, v_dir: Vector2, width_u: float, depth_v: float,
	lift: float, segs_u: int
) -> void:
	var hu: float = width_u * 0.5
	var hv: float = depth_v * 0.5
	for i in range(segs_u):
		var t0: float = float(i) / float(segs_u)
		var t1: float = float(i + 1) / float(segs_u)
		var u0: float = lerpf(-hu, hu, t0)
		var u1: float = lerpf(-hu, hu, t1)
		var p00: Vector3 = _sample_pt(center + u_dir * u0 - v_dir * hv, lift, origin)
		var p10: Vector3 = _sample_pt(center + u_dir * u1 - v_dir * hv, lift, origin)
		var p11: Vector3 = _sample_pt(center + u_dir * u1 + v_dir * hv, lift, origin)
		var p01: Vector3 = _sample_pt(center + u_dir * u0 + v_dir * hv, lift, origin)
		acc.add_quad(p00, p10, p11, p01, t0, t1, 0.0, 1.0)


func _add_draped_walkway(acc: MeshAccum, origin: Vector3, start_2d: Vector2, end_2d: Vector2, tan_2d: Vector2, width: float) -> void:
	var total_len: float = start_2d.distance_to(end_2d)
	var segs: int = maxi(2, int(ceil(total_len / 1.8)))
	var hw: float = width * 0.5
	for i in range(segs):
		var t0: float = float(i) / float(segs)
		var t1: float = float(i + 1) / float(segs)
		var c0: Vector2 = start_2d.lerp(end_2d, t0)
		var c1: Vector2 = start_2d.lerp(end_2d, t1)
		var p00: Vector3 = _sample_pt(c0 - tan_2d * hw, WALK_LIFT_M, origin)
		var p10: Vector3 = _sample_pt(c0 + tan_2d * hw, WALK_LIFT_M, origin)
		var p11: Vector3 = _sample_pt(c1 + tan_2d * hw, WALK_LIFT_M, origin)
		var p01: Vector3 = _sample_pt(c1 - tan_2d * hw, WALK_LIFT_M, origin)
		acc.add_quad(p00, p10, p11, p01, 0.0, 1.0, t0 * total_len, t1 * total_len)


func _add_flared_driveway_apron(
	acc: MeshAccum, origin: Vector3, inner_2d: Vector2, curb_2d: Vector2,
	tan_2d: Vector2, out_n: Vector2, base_w: float
) -> void:
	var total_len: float = inner_2d.distance_to(curb_2d)
	var flare_len: float = minf(1.35, total_len * 0.35)
	var neck_2d: Vector2 = curb_2d - out_n * flare_len
	var hw: float = base_w * 0.5
	var hw_flare: float = hw + 0.72

	# Straight driveway approach ribbon
	var segs: int = maxi(2, int(ceil((total_len - flare_len) / 2.2)))
	for i in range(segs):
		var t0: float = float(i) / float(segs)
		var t1: float = float(i + 1) / float(segs)
		var c0: Vector2 = inner_2d.lerp(neck_2d, t0)
		var c1: Vector2 = inner_2d.lerp(neck_2d, t1)
		var p00: Vector3 = _sample_pt(c0 - tan_2d * hw, WALK_LIFT_M, origin)
		var p10: Vector3 = _sample_pt(c0 + tan_2d * hw, WALK_LIFT_M, origin)
		var p11: Vector3 = _sample_pt(c1 + tan_2d * hw, WALK_LIFT_M, origin)
		var p01: Vector3 = _sample_pt(c1 - tan_2d * hw, WALK_LIFT_M, origin)
		acc.add_quad(p00, p10, p11, p01, 0.0, 1.0, t0 * (total_len - flare_len), t1 * (total_len - flare_len))

	# Flared curb-cut trapezoid meeting the street gutter cleanly
	var f00: Vector3 = _sample_pt(neck_2d - tan_2d * hw, WALK_LIFT_M, origin)
	var f10: Vector3 = _sample_pt(neck_2d + tan_2d * hw, WALK_LIFT_M, origin)
	var f11: Vector3 = _sample_pt(curb_2d + tan_2d * hw_flare, WALK_LIFT_M * 0.72, origin)
	var f01: Vector3 = _sample_pt(curb_2d - tan_2d * hw_flare, WALK_LIFT_M * 0.72, origin)
	acc.add_quad(f00, f10, f11, f01, 0.0, 1.0, 0.0, flare_len)

	# Crisp PBOT concrete depressed-curb flare wing cheeks (left & right beveled concrete returns!)
	var wing_w: float = 0.24
	for sgn: float in [-1.0, 1.0]:
		var w_in_0: Vector2 = neck_2d + tan_2d * (sgn * hw)
		var w_in_1: Vector2 = curb_2d + tan_2d * (sgn * hw_flare)
		var w_out_0: Vector2 = neck_2d + tan_2d * (sgn * (hw + wing_w))
		var w_out_1: Vector2 = curb_2d + tan_2d * (sgn * (hw_flare + wing_w * 0.75))
		var q00: Vector3 = _sample_pt(w_in_0, WALK_LIFT_M, origin)
		var q10: Vector3 = _sample_pt(w_out_0, WALK_LIFT_M + 0.032, origin)
		var q11: Vector3 = _sample_pt(w_out_1, WALK_LIFT_M * 0.72 + 0.018, origin)
		var q01: Vector3 = _sample_pt(w_in_1, WALK_LIFT_M * 0.72, origin)
		if sgn > 0.0:
			acc.add_quad(q00, q10, q11, q01, 0.0, 0.16, 0.0, flare_len)
		else:
			acc.add_quad(q10, q00, q01, q11, 0.0, 0.16, 0.0, flare_len)


# =============================================================================
# CRAFTSMAN PORCH RAILINGS, STEPS, PLANTERS, MAILBOXES & BRASS PLAQUES
# =============================================================================

func _add_craftsman_porch(q: QuadChunk, f: Transform3D, front_w: float, lot_hash: int, cx: float, cz: float) -> void:
	var iron_style: bool = (lot_hash % 3 == 0)
	var rail_col: Color = COL_WROUGHT if iron_style else (COL_PORCH_CREAM if (lot_hash % 2 == 0) else COL_CEDAR)
	var rail_metal: float = 0.72 if iron_style else 0.0
	var rail_rough: float = 0.36 if iron_style else 0.74
	var rail_pat: float = 0.0 if iron_style else 1.0

	# Two stepped concrete porch entry steps bridging the front walk up to the porch stoop
	# Positioned strictly >= +0.35 m outside EVERY building OBB (including attached wings / neighbors!)
	var step1_w := f * Vector3(0.0, 0.08, 0.78)
	var step2_w := f * Vector3(0.0, 0.16, 0.58)
	var steps_ok: bool = _is_clear_of_buildings(Vector2(step1_w.x, step1_w.z), BLDG_OBB_MARGIN_M) \
		and _is_clear_of_buildings(Vector2(step2_w.x, step2_w.z), BLDG_OBB_MARGIN_M)
	if steps_ok:
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(1.42, 0.16, 0.40)), Vector3(0.0, 0.08, 0.78)), COL_CONC_STEP, 0.88)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(1.56, 0.32, 0.40)), Vector3(0.0, 0.16, 0.58)), COL_CONC_STEP, 0.88)

	# Flanking porch newel posts & top/bottom handrails (extending cleanly on both sides of steps!)
	var wing_w: float = clampf(front_w * 0.24, 0.85, 1.85)
	var any_rail: bool = false
	for sgn: float in [-1.0, 1.0]:
		var step_x: float = sgn * 0.74
		var p_front := f * Vector3(step_x, 0.48, 0.90)
		var p_back := f * Vector3(step_x, 0.66, 0.42)
		var p_wing_outer := f * Vector3(sgn * (0.76 + wing_w), 0.80, 0.42)
		var p_wing_mid := f * Vector3(sgn * (0.76 + wing_w * 0.5), 0.80, 0.42)
		if not (_is_clear_of_buildings(Vector2(p_front.x, p_front.z), BLDG_OBB_MARGIN_M)
				and _is_clear_of_buildings(Vector2(p_back.x, p_back.z), BLDG_OBB_MARGIN_M)
				and _is_clear_of_buildings(Vector2(p_wing_mid.x, p_wing_mid.z), BLDG_OBB_MARGIN_M)
				and _is_clear_of_buildings(Vector2(p_wing_outer.x, p_wing_outer.z), BLDG_OBB_MARGIN_M)):
			_note_obb_reject("obb_rejected_railings")
			continue
		any_rail = true
		# Step-flank handrail post + angled handrail
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.08, 0.96, 0.08)), Vector3(step_x, 0.48, 0.90)), rail_col, rail_rough, rail_metal, rail_pat)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.08, 1.04, 0.08)), Vector3(step_x, 0.66, 0.42)), rail_col, rail_rough, rail_metal, rail_pat)
		var hand_rot := Basis(Vector3.RIGHT, 0.26)
		_push_box(q, f * Transform3D(hand_rot * Basis.from_scale(Vector3(0.06, 0.055, 0.54)), Vector3(step_x, 1.03, 0.66)), rail_col, rail_rough, rail_metal, rail_pat)

		# Horizontal porch wing balustrade + balusters
		var wing_cx: float = sgn * (0.76 + wing_w * 0.5)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(wing_w, 0.06, 0.07)), Vector3(wing_cx, 1.12, 0.42)), rail_col, rail_rough, rail_metal, rail_pat)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(wing_w, 0.05, 0.06)), Vector3(wing_cx, 0.46, 0.42)), rail_col, rail_rough, rail_metal, rail_pat)
		var n_bal: int = maxi(2, int(wing_w / 0.34))
		for bi in range(n_bal):
			var bx: float = sgn * (0.94 + float(bi) * (wing_w - 0.32) / maxf(1.0, float(n_bal - 1)))
			var bw := f * Vector3(bx, 0.79, 0.42)
			if not _is_clear_of_buildings(Vector2(bw.x, bw.z), BLDG_OBB_MARGIN_M):
				continue
			if iron_style:
				_push_cyl(q, f * Transform3D(Basis.from_scale(Vector3(0.022, 0.64, 0.022)), Vector3(bx, 0.79, 0.42)), rail_col, rail_rough, rail_metal)
			else:
				_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.036, 0.64, 0.036)), Vector3(bx, 0.79, 0.42)), rail_col, rail_rough, 0.0, 1.0)
	if any_rail:
		stats["porch_railings"] += 1

	# Flanking terracotta or cedar porch planters with lush PNW fern/boxwood foliage & floral pops!
	var use_cedar_box: bool = (lot_hash % 2 == 1)
	var fol_col: Color = FOLIAGE_COLS[lot_hash % FOLIAGE_COLS.size()]
	var blm_col: Color = BLOOM_COLS[(lot_hash / 2) % BLOOM_COLS.size()]
	for sgn: float in [-1.0, 1.0]:
		var px: float = sgn * 1.04
		var pz: float = 0.74
		var pl_w := f * Vector3(px, 0.25, pz)
		if not _is_clear_of_buildings(Vector2(pl_w.x, pl_w.z), BLDG_OBB_MARGIN_M + 0.20):
			_note_obb_reject("obb_rejected_planters")
			continue
		if use_cedar_box:
			_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.36, 0.38, 0.36)), Vector3(px, 0.19, pz)), COL_CEDAR, 0.78, 0.0, 1.0)
		else:
			_push_cyl(q, f * Transform3D(Basis.from_scale(Vector3(0.36, 0.36, 0.36)), Vector3(px, 0.18, pz)), COL_TERRACOTTA, 0.80, 0.0, 2.0)
		_push_ball(q, f * Transform3D(Basis.from_scale(Vector3(0.42, 0.38, 0.42)), Vector3(px, 0.48, pz)), fol_col, 0.76)
		if (lot_hash % 3) != 2:
			_push_ball(q, f * Transform3D(Basis.from_scale(Vector3(0.16, 0.14, 0.16)), Vector3(px + sgn * 0.05, 0.62, pz + 0.04)), blm_col, 0.65)
		stats["planters"] += 1

	# Brushed-brass house-number plaque mounted cleanly beside the front door!
	var plaque_pos := Vector3(0.92, 1.62, 0.06)
	_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.36, 0.16, 0.024)), plaque_pos), COL_BRASS, 0.28, 0.86, 3.0)
	var addr_num: String = _portland_house_number(cx, cz)
	_stamp_house_digits(f, plaque_pos + Vector3(0.0, 0.0, 0.014), addr_num, cz)
	stats["house_plaques"] += 1


func _add_mailbox(q: QuadChunk, p2: Vector2, out_n: Vector2) -> void:
	var gy: float = _wd.sample_height(p2.x, p2.y)
	var tan_2d := Vector2(-out_n.y, out_n.x)
	var mf := Transform3D(
		Basis(Vector3(tan_2d.x, 0.0, tan_2d.y), Vector3.UP, Vector3(out_n.x, 0.0, out_n.y)),
		Vector3(p2.x, gy, p2.y)
	)
	# Cedar post + cross-arm
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.10, 1.06, 0.10)), Vector3(0.0, 0.53, 0.0)), COL_CEDAR, 0.82, 0.0, 1.0)
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.12, 0.06, 0.34)), Vector3(0.0, 1.04, 0.06)), COL_CEDAR, 0.82, 0.0, 1.0)
	# Classic arched-top USPS mailbox body (base + barrel top + red flag)
	var m_hash: int = abs(int(p2.x * 7.0 + p2.y * 11.0)) % 3
	var m_col: Color = COL_MAIL_BLACK if m_hash == 0 else (COL_MAIL_GREEN if m_hash == 1 else COL_MAIL_GALV)
	var m_metal: float = 0.75 if m_hash == 2 else 0.35
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.20, 0.14, 0.44)), Vector3(0.0, 1.14, 0.08)), m_col, 0.36, m_metal)
	var lay := Basis(Vector3.RIGHT, PI * 0.5)
	_push_cyl(q, mf * Transform3D(lay * Basis.from_scale(Vector3(0.20, 0.44, 0.14)), Vector3(0.0, 1.21, 0.08)), m_col, 0.36, m_metal)
	# Little red outgoing-mail flag on the side
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.015, 0.11, 0.045)), Vector3(0.11, 1.22, 0.16)), COL_FLAG_RED, 0.42)


func _portland_house_number(cx: float, cz: float) -> String:
	# Authentic SE Portland block numbering anchored to Station 9 = 1706 SE 39th (z=0 -> 1700 block)
	var block: int = clampi(17 + int(round(cz / 78.0)), 6, 29)
	var lot_in_blk: int = abs(int(round(cz * 0.65))) % 45
	var num: int = block * 100 + lot_in_blk * 2 + (1 if cx < -36.0 else 0)
	return str(num)


func _stamp_house_digits(f: Transform3D, local_p: Vector3, text_num: String, gz: float) -> void:
	var db: DigitBuf = _digit_halves[0] if gz < QUAD_SPLIT_Z else _digit_halves[1]
	var total_w: float = 0.0
	var spacing: float = 0.012
	for i in range(text_num.length()):
		var ch: String = text_num.substr(i, 1)
		if _digit_cache.has(ch):
			total_w += float(_digit_cache[ch][3]) + spacing
	if total_w <= 0.0:
		return
	total_w -= spacing
	var cursor_x: float = -total_w * 0.5
	var base_xf: Transform3D = Transform3D(Basis.IDENTITY, -db.origin) * f * Transform3D(Basis.IDENTITY, local_p)
	for i in range(text_num.length()):
		var ch: String = text_num.substr(i, 1)
		if not _digit_cache.has(ch):
			continue
		var entry: Array = _digit_cache[ch]
		var dv: PackedVector3Array = entry[0]
		var dn: PackedVector3Array = entry[1]
		var di: PackedInt32Array = entry[2]
		var dw: float = float(entry[3])
		var dc: Vector3 = entry[4]
		var off := Vector3(cursor_x + dw * 0.5 - dc.x, -dc.y, 0.0)
		var g_xf: Transform3D = base_xf * Transform3D(Basis.IDENTITY, off)
		var v_base: int = db.verts.size()
		for vi in range(dv.size()):
			db.verts.append(g_xf * dv[vi])
			db.norms.append((g_xf.basis * dn[vi]).normalized())
		for ii: int in di:
			db.idx.append(v_base + ii)
		cursor_x += dw + spacing


# =============================================================================
# STREET-TREE DARK OREGON CEDAR BARK-DUST ROOT WELLS
# =============================================================================

func _build_tree_root_wells(inst: Dictionary) -> void:
	var count: int = 0
	for key: String in ["broadleaves", "conifers"]:
		for t: Variant in inst.get(key, []):
			if count >= MAX_TREE_WELLS:
				return
			if not (t is Array) or (t as Array).size() < 3:
				continue
			var tx: float = float(t[0])
			if tx < -265.0 or tx > 175.0:
				continue
			var tz: float = float(t[2])
			if tz < -700.0 or tz > 700.0:
				continue
			var pt := Vector2(tx, tz)
			if not (CORE_SQUARE.has_point(pt) or CHAVEZ_STRIP.has_point(pt)):
				continue
			if STATION9_LOT.has_point(pt) or FRED_MEYER_LOT.has_point(pt):
				continue
			var clr: float = road_clearance(pt)
			# Street-tree planting strip sits cleanly right behind the curb (0.85..4.5 m from asphalt!)
			if clr < 0.85 or clr > 5.0:
				continue
			if _near_existing_bark(pt, 1.5):
				continue
			var q: QuadChunk = _quad_for(tx, tz)
			var well_s: float = clampf(clr * 0.95, 1.15, 1.75)
			if not _is_strip_clear_of_buildings(pt, Vector2(1.0, 0.0), Vector2(0.0, 1.0), well_s, well_s, BLDG_OBB_MARGIN_M):
				_note_obb_reject("obb_rejected_bark")
				continue
			_add_draped_strip(q.bark, q.origin, pt, Vector2(1.0, 0.0), Vector2(0.0, 1.0), well_s, well_s, BARK_LIFT_M, 1)
			count += 1
			stats["tree_wells"] += 1


# =============================================================================
# COMMIT ALL BATCHES (STRICTLY <= 26 DRAW CALLS, ZERO SHADOW CASTERS!)
# =============================================================================

func _commit_all() -> void:
	for q: QuadChunk in _quads:
		var root := Node3D.new()
		root.name = q.label
		root.position = q.origin
		add_child(root)

		var bark_m: ArrayMesh = q.bark.to_array_mesh()
		if bark_m != null:
			_add_mesh_node(root, "BarkDustBeds", bark_m, _bark_mat, BARK_CULL_M)

		var walk_m: ArrayMesh = q.walk.to_array_mesh()
		if walk_m != null:
			_add_mesh_node(root, "WalksAndAprons", walk_m, _conc_mat, WALK_CULL_M)

		var wire_m: ArrayMesh = q.wire.to_array_mesh()
		if wire_m != null:
			_add_mesh_node(root, "PGEServiceDrops", wire_m, _wire_mat, WIRE_CULL_M)

		_add_mm_node(root, "PorchBoxes", _unit_box, q.boxes, PORCH_CULL_M)
		_add_mm_node(root, "PorchCyls", _unit_cyl, q.cyls, PORCH_CULL_M)
		_add_mm_node(root, "PlanterFoliage", _unit_ball, q.balls, PORCH_CULL_M)

	for db: DigitBuf in _digit_halves:
		if db.verts.is_empty():
			continue
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = db.verts
		arr[Mesh.ARRAY_NORMAL] = db.norms
		arr[Mesh.ARRAY_INDEX] = db.idx
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		var holder := Node3D.new()
		holder.name = db.label
		holder.position = db.origin
		add_child(holder)
		_add_mesh_node(holder, "Digits", am, _digit_mat, PORCH_CULL_M * 0.72)

	# V16 Phase 3B Streetscape Details: strictly <= 3 added MultiMesh draw calls (budget <= 4!),
	# zero shadow casters, visibility culled at 115..125 m!
	var sc_root := Node3D.new()
	sc_root.name = "PortlandStreetscapeV16"
	add_child(sc_root)
	if _add_streetscape_mm(sc_root, "ADA_TactileWarningDomes", _ada_dome_mesh, _ada_mat, _ada_items, ADA_CULL_M):
		stats["streetscape_draw_calls"] += 1
	if _add_streetscape_mm(sc_root, "SidewalkExpansionJoints", _unit_box, _joint_mat, _joint_items, JOINT_CULL_M):
		stats["streetscape_draw_calls"] += 1
	if _add_streetscape_mm(sc_root, "SidewalkCurbReveals", _unit_box, _curb_mat, _curb_items, CURB_REVEAL_CULL_M):
		stats["streetscape_draw_calls"] += 1


func _add_streetscape_mm(parent: Node3D, node_name: String, mesh: Mesh, mat: Material, items: Array, cull: float) -> bool:
	if items.is_empty() or mesh == null:
		return false
	var csum := Vector3.ZERO
	for it: Array in items:
		csum += (it[0] as Transform3D).origin
	var center: Vector3 = csum / float(items.size())
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		var xf: Transform3D = items[i][0]
		xf.origin -= center
		mm.set_instance_transform(i, xf)
		mm.set_instance_color(i, items[i][1])
		mm.set_instance_custom_data(i, items[i][2])
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.position = center
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visibility_range_end = cull
	mmi.visibility_range_end_margin = minf(16.0, cull * 0.12)
	mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	parent.add_child(mmi)
	stats["draw_calls"] += 1
	return true


# =============================================================================
# V16 PHASE 3B: OFFICIAL PORTLAND PBOT ADA YELLOW TACTILE DOMES,
# 1.52 M (5 FT) CONCRETE SIDEWALK EXPANSION JOINTS & CURB REVEALS
# =============================================================================

func _find_collision_streamer() -> void:
	_collision_streamer = null
	var p: Node = get_parent()
	if p == null:
		return
	for c: Node in p.get_children():
		if c.has_method("sample_walkable_surface"):
			_collision_streamer = c
			return


func _hw_for_class(hw_str: String) -> float:
	match hw_str:
		"primary", "primary_link": return 7.35
		"secondary", "secondary_link": return 6.15
		"tertiary", "tertiary_link": return 5.35
		_: return 4.55


func _ztier_for_class(hw_str: String) -> float:
	match hw_str:
		"primary", "primary_link": return 0.040
		"secondary", "secondary_link": return 0.030
		"tertiary", "tertiary_link": return 0.022
		_: return 0.012


func _is_arterial_road_name(road_name: String) -> bool:
	var low: String = road_name.to_lower()
	return ("chavez" in low) or ("chávez" in low) or ("hawthorne" in low) or ("belmont" in low) or ("division" in low)


func _push_all_road_seg(ax: float, az: float, bx: float, bz: float, hw: float, is_art: bool, z_tier: float) -> void:
	if absf(bx - ax) + absf(bz - az) < 1.0:
		return
	var si: int = _all_road_segs.size()
	_all_road_segs.append([ax, az, bx, bz, hw, is_art, z_tier])
	var pad: float = hw + 18.0
	var ix0: int = int(floor((minf(ax, bx) - pad) / ROAD_CELL_M))
	var ix1: int = int(floor((maxf(ax, bx) + pad) / ROAD_CELL_M))
	var iz0: int = int(floor((minf(az, bz) - pad) / ROAD_CELL_M))
	var iz1: int = int(floor((maxf(az, bz) + pad) / ROAD_CELL_M))
	for ix in range(ix0, ix1 + 1):
		for iz in range(iz0, iz1 + 1):
			var key := Vector2i(ix, iz)
			if not _all_road_grid.has(key):
				_all_road_grid[key] = PackedInt32Array()
			var arr: PackedInt32Array = _all_road_grid[key]
			arr.append(si)
			_all_road_grid[key] = arr


func _build_streetscape_road_index() -> void:
	_all_road_segs.clear()
	_all_road_grid.clear()
	# 1. Core residential & arterial segments
	var n_core: int = CORE_ROADS.size() / 5
	for i in range(n_core):
		var b: int = i * 5
		var hw: float = CORE_ROADS[b + 4]
		var is_art: bool = hw >= 5.35
		var zt: float = 0.040 if hw >= 7.0 else (0.030 if hw >= 6.0 else (0.022 if hw >= 5.0 else 0.012))
		_push_all_road_seg(CORE_ROADS[b], CORE_ROADS[b + 1], CORE_ROADS[b + 2], CORE_ROADS[b + 3], minf(hw, 7.35), is_art, zt)

	# 2. Verified 4-arterial backbones (Chavez, Hawthorne, Belmont, Division)
	for bb: Dictionary in ARTERIAL_BACKBONES:
		var pts: Array = bb["pts"]
		var hw: float = float(bb["hw"])
		var zt: float = float(bb["z_tier"])
		for j in range(pts.size() - 1):
			var p0: Array = pts[j]
			var p1: Array = pts[j + 1]
			_push_all_road_seg(float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1]), hw, true, zt)

	# 3. Real OSM/PBOT traffic_lanes from WorldData across the 4-arterial study area
	for lane: Variant in _wd.traffic_lanes:
		if not (lane is Dictionary):
			continue
		var d: Dictionary = lane as Dictionary
		var pts: Variant = d.get("pts", [])
		if not (pts is Array) or (pts as Array).size() < 2:
			continue
		var rname: String = str(d.get("name", ""))
		var hw_str: String = str(d.get("hw", "residential"))
		var hw: float = _hw_for_class(hw_str)
		var zt: float = _ztier_for_class(hw_str)
		var is_art: bool = _is_arterial_road_name(rname)
		var arr_pts: Array = pts as Array
		for j in range(arr_pts.size() - 1):
			var p0: Variant = arr_pts[j]
			var p1: Variant = arr_pts[j + 1]
			if not (p0 is Array) or not (p1 is Array) or (p0 as Array).size() < 2 or (p1 as Array).size() < 2:
				continue
			var ax: float = float(p0[0])
			var az: float = float(p0[1])
			var bx: float = float(p1[0])
			var bz: float = float(p1[1])
			if maxf(ax, bx) < -1120.0 or minf(ax, bx) > 1020.0 or maxf(az, bz) < -1040.0 or minf(az, bz) > 940.0:
				continue
			_push_all_road_seg(ax, az, bx, bz, hw, is_art, zt)


## Signed distance from world point p to the nearest road asphalt edge across ALL arterials & traffic_lanes.
func _all_road_clearance(p: Vector2) -> float:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best: float = 999.0
	if not _all_road_grid.has(key):
		return best
	var list: PackedInt32Array = _all_road_grid[key]
	for si: int in list:
		var rec: Array = _all_road_segs[si]
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(
			p, Vector2(float(rec[0]), float(rec[1])), Vector2(float(rec[2]), float(rec[3]))
		)
		var clr: float = p.distance_to(q) - float(rec[4])
		if clr < best:
			best = clr
	return best


func _nearest_arterial_frame(p: Vector2, max_dist: float) -> Dictionary:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	if not _all_road_grid.has(key):
		return {}
	var best_d: float = max_dist
	var best_q := p
	var best_dir := Vector2(1.0, 0.0)
	var best_hw: float = 6.15
	var best_zt: float = 0.030
	var list: PackedInt32Array = _all_road_grid[key]
	for si: int in list:
		var rec: Array = _all_road_segs[si]
		if not bool(rec[5]):
			continue
		var a := Vector2(float(rec[0]), float(rec[1]))
		var b := Vector2(float(rec[2]), float(rec[3]))
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
		var d: float = p.distance_to(q)
		if d < best_d:
			var delta := b - a
			if delta.length_squared() < 0.01:
				continue
			best_d = d
			best_q = q
			best_dir = delta.normalized()
			best_hw = float(rec[4])
			best_zt = float(rec[6])
	if best_d >= max_dist:
		return {}
	return {"q": best_q, "dir": best_dir, "hw": best_hw, "z_tier": best_zt, "dist": best_d}


func _nearest_cross_street(p: Vector2, art_dir: Vector2, max_dist: float) -> Dictionary:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best_d: float = max_dist
	var best_dir := Vector2(-art_dir.y, art_dir.x)
	var best_hw: float = 4.55
	var found: bool = false
	if _all_road_grid.has(key):
		var list: PackedInt32Array = _all_road_grid[key]
		for si: int in list:
			var rec: Array = _all_road_segs[si]
			var a := Vector2(float(rec[0]), float(rec[1]))
			var b := Vector2(float(rec[2]), float(rec[3]))
			var delta := b - a
			if delta.length_squared() < 1.0:
				continue
			var sdir := delta.normalized()
			# Must be a crossing street (angle >= ~50 deg from arterial)
			if absf(sdir.dot(art_dir)) > 0.62:
				continue
			var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
			var d: float = p.distance_to(q)
			if d < best_d:
				best_d = d
				best_dir = sdir
				best_hw = float(rec[4])
				found = true
	return {"found": found, "dir": best_dir, "hw": best_hw}


## Exact PBOT sidewalk slab / curb top height (matches pbot_sidewalks_v4.glb & Station 9 flat sidewalks!).
func _sample_pbot_sidewalk_y(gx: float, gz: float, z_tier: float, is_curb: bool) -> float:
	var base: float = _wd.sample_height(gx, gz)
	var on_st9_flat: bool = gx >= -46.5 and gx <= -25.5 and gz >= -45.5 and gz <= 40.5
	var y_formula: float
	if on_st9_flat:
		y_formula = maxf(base, _wd.st9_z0 + 0.13)
	else:
		# Matches build_v6_pbot_roads_and_streetscape.py:
		# z_base_add = 0.015 + z_tier; sidewalk top = dem + z_base_add + 0.155; curb top = dem + z_base_add + 0.160
		y_formula = base + 0.015 + z_tier + (0.160 if is_curb else 0.155)
	if _collision_streamer != null and is_instance_valid(_collision_streamer):
		var y_walk: float = float(_collision_streamer.call("sample_walkable_surface", gx, gz, y_formula))
		if absf(y_walk - y_formula) <= 0.08:
			return y_walk
	return y_formula


func _surface_basis(gx: float, gz: float, x_dir_2d: Vector2) -> Basis:
	var up: Vector3 = _wd.sample_normal(gx, gz, 2.0)
	if up.y < 0.85:
		up = Vector3.UP
	var x_axis := Vector3(x_dir_2d.x, 0.0, x_dir_2d.y)
	x_axis = (x_axis - up * x_axis.dot(up)).normalized()
	var z_axis: Vector3 = x_axis.cross(up).normalized()
	return Basis(x_axis, up, z_axis)


## Sculpted 3D PBOT ADA Detectable Warning Panel (1.20 m x 0.62 m x 0.018 m):
## beveled mat with ground-buried anti-float skirt (-0.025 m) + 12x6 (72) raised 3D truncated-dome nubs!
func _build_ada_dome_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()

	var add_quad := func(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3) -> void:
		var base_i: int = verts.size()
		var n: Vector3 = (p2 - p0).cross(p1 - p0).normalized()
		verts.append(p0); verts.append(p1); verts.append(p2); verts.append(p3)
		norms.append(n); norms.append(n); norms.append(n); norms.append(n)
		idx.append(base_i); idx.append(base_i + 1); idx.append(base_i + 2)
		idx.append(base_i); idx.append(base_i + 2); idx.append(base_i + 3)

	var add_frustum := func(cx: float, cz: float, y0: float, y1: float, hx0: float, hz0: float, hx1: float, hz1: float) -> void:
		var b0 := Vector3(cx - hx0, y0, cz - hz0)
		var b1 := Vector3(cx + hx0, y0, cz - hz0)
		var b2 := Vector3(cx + hx0, y0, cz + hz0)
		var b3 := Vector3(cx - hx0, y0, cz + hz0)
		var t0 := Vector3(cx - hx1, y1, cz - hz1)
		var t1 := Vector3(cx + hx1, y1, cz - hz1)
		var t2 := Vector3(cx + hx1, y1, cz + hz1)
		var t3 := Vector3(cx - hx1, y1, cz + hz1)
		# Top face (+Y) and 4 beveled/sloped side faces (CCW outward)
		add_quad.call(t0, t1, t2, t3)
		add_quad.call(b0, b1, t1, t0)
		add_quad.call(b1, b2, t2, t1)
		add_quad.call(b2, b3, t3, t2)
		add_quad.call(b3, b0, t0, t3)

	# 1. Ground-buried perimeter skirt (-0.025..0.002) + beveled mat body (0.002..0.011)
	var hw: float = ADA_PAD_W * 0.5
	var hd: float = ADA_PAD_D * 0.5
	add_frustum.call(0.0, 0.0, -0.025, 0.011, hw, hd, hw - 0.018, hd - 0.018)

	# 2. 12 x 6 = 72 crisp raised 3D truncated-dome nubs (0.011 -> 0.018 m exact!)
	var cols: int = 12
	var rows: int = 6
	var span_x: float = ADA_PAD_W - 0.14
	var span_z: float = ADA_PAD_D - 0.12
	for ix in range(cols):
		var dx: float = -span_x * 0.5 + (float(ix) + 0.5) / float(cols) * span_x
		for iz in range(rows):
			var dz: float = -span_z * 0.5 + (float(iz) + 0.5) / float(rows) * span_z
			add_frustum.call(dx, dz, 0.011, ADA_PAD_H, 0.019, 0.019, 0.011, 0.011)

	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	arr[Mesh.ARRAY_INDEX] = idx
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return am


func _build_ada_tactile_domes(inst: Dictionary) -> void:
	_ada_items.clear()
	var intersections: Array = []   # [{pos: Vector2, dir: Vector2, hw: float, z_tier: float, cross_dir: Vector2, cross_hw: float}]

	var try_add_ix := func(raw_p: Vector2) -> void:
		if raw_p.x < -1020.0 or raw_p.x > 920.0 or raw_p.y < -990.0 or raw_p.y > 840.0:
			return
		var af: Dictionary = _nearest_arterial_frame(raw_p, 16.0)
		if af.is_empty():
			return
		var q: Vector2 = af["q"]
		for ex: Dictionary in intersections:
			if q.distance_squared_to(ex["pos"] as Vector2) < 22.0 * 22.0:
				return
		var art_dir: Vector2 = af["dir"]
		var cs: Dictionary = _nearest_cross_street(q, art_dir, 18.0)
		var cdir: Vector2 = cs["dir"]
		# Orthogonalize cross-street normal cleanly for crisp corner geometry
		var perp := Vector2(-art_dir.y, art_dir.x)
		if absf(cdir.dot(perp)) < 0.75:
			cdir = perp
		else:
			cdir = perp if cdir.dot(perp) >= 0.0 else -perp
		intersections.append({
			"pos": q,
			"dir": art_dir,
			"hw": float(af["hw"]),
			"z_tier": float(af["z_tier"]),
			"cross_dir": cdir,
			"cross_hw": float(cs["hw"]),
		})

	# Source 1: Official signalized intersections (`signals` in sim_v4_instances.json)
	for s: Variant in inst.get("signals", []):
		if s is Array and (s as Array).size() >= 3:
			try_add_ix.call(Vector2(float(s[0]), float(s[2])))

	# Source 2: Signal gantries (`signal_gantries` — offset ~8.4 m NE from intersection center)
	for g: Variant in inst.get("signal_gantries", []):
		if g is Array and (g as Array).size() >= 3:
			try_add_ix.call(Vector2(float(g[0]) - 8.2, float(g[2]) + 8.2))

	# Source 3: Arterial x Cross-street intersections from world_data.traffic_lanes + CORE_ROADS
	var art_segs: Array = []
	var all_n: int = _all_road_segs.size()
	for si in range(all_n):
		if bool(_all_road_segs[si][5]):
			art_segs.append(si)
	for ai: int in art_segs:
		var ra: Array = _all_road_segs[ai]
		var a0 := Vector2(float(ra[0]), float(ra[1]))
		var a1 := Vector2(float(ra[2]), float(ra[3]))
		var adir := (a1 - a0).normalized()
		var min_ax: float = minf(a0.x, a1.x) - 10.0
		var max_ax: float = maxf(a0.x, a1.x) + 10.0
		var min_az: float = minf(a0.y, a1.y) - 10.0
		var max_az: float = maxf(a0.y, a1.y) + 10.0
		var ix0: int = int(floor(min_ax / ROAD_CELL_M))
		var ix1: int = int(floor(max_ax / ROAD_CELL_M))
		var iz0: int = int(floor(min_az / ROAD_CELL_M))
		var iz1: int = int(floor(max_az / ROAD_CELL_M))
		var visited := {}
		for gx in range(ix0, ix1 + 1):
			for gz in range(iz0, iz1 + 1):
				var list: Variant = _all_road_grid.get(Vector2i(gx, gz))
				if list == null:
					continue
				for bi: int in (list as PackedInt32Array):
					if bi == ai or visited.has(bi):
						continue
					visited[bi] = true
					var rb: Array = _all_road_segs[bi]
					var b0 := Vector2(float(rb[0]), float(rb[1]))
					var b1 := Vector2(float(rb[2]), float(rb[3]))
					if maxf(b0.x, b1.x) < min_ax or minf(b0.x, b1.x) > max_ax:
						continue
					if maxf(b0.y, b1.y) < min_az or minf(b0.y, b1.y) > max_az:
						continue
					var bdir := (b1 - b0).normalized()
					if absf(adir.dot(bdir)) > 0.55:
						continue
					var hit: Variant = Geometry2D.segment_intersects_segment(a0, a1, b0, b1)
					if hit is Vector2:
						try_add_ix.call(hit as Vector2)
					else:
						# Catch T-intersections where cross-street terminates within 3.5 m of arterial centerline
						for end_pt: Vector2 in [b0, b1]:
							var q_end: Vector2 = Geometry2D.get_closest_point_to_segment(end_pt, a0, a1)
							if end_pt.distance_to(q_end) <= 4.0:
								try_add_ix.call(q_end)

	# Source 4: Arterial stop-controlled intersections (`signs_stop` approaching the 4 arterials)
	for st: Variant in inst.get("signs_stop", []):
		if st is Array and (st as Array).size() >= 3:
			try_add_ix.call(Vector2(float(st[0]), float(st[2])))

	stats["ada_intersections"] = intersections.size()

	var placed_pts := PackedVector2Array()
	var col_lin := Color(0.910, 0.718, 0.102).srgb_to_linear()

	for ix_rec: Dictionary in intersections:
		var center: Vector2 = ix_rec["pos"]
		var dir_a: Vector2 = ix_rec["dir"]
		var dir_b: Vector2 = ix_rec["cross_dir"]
		var hw_a: float = float(ix_rec["hw"])
		var hw_b: float = float(ix_rec["cross_hw"])
		var z_tier: float = float(ix_rec["z_tier"])

		for sa: float in [-1.0, 1.0]:
			for sb: float in [-1.0, 1.0]:
				# Two directional ADA curb-ramp warning pads per sidewalk corner:
				# Pad 0 faces across the arterial; Pad 1 faces across the cross-street!
				var candidates: Array = [
					[center + dir_a * (sb * (hw_b + 2.25)) + dir_b * (sa * (hw_a + 1.85)), dir_a, dir_b],
					[center + dir_a * (sb * (hw_b + 1.85)) + dir_b * (sa * (hw_a + 2.25)), dir_b, dir_a],
				]
				for cand: Array in candidates:
					var pad_c: Vector2 = cand[0]
					var u_dir: Vector2 = cand[1]
					var v_dir: Vector2 = cand[2]
					if STATION9_APRON_EXCLUDE.has_point(pad_c):
						continue

					# Strict asphalt-lane guard: center & all 4 corners must stay >= 0.40 m off ALL road asphalt!
					var on_asphalt: bool = false
					var hu: float = ADA_PAD_W * 0.5
					var hv: float = ADA_PAD_D * 0.5
					if _all_road_clearance(pad_c) < 0.40:
						on_asphalt = true
					else:
						for su: float in [-1.0, 1.0]:
							for sv: float in [-1.0, 1.0]:
								if _all_road_clearance(pad_c + u_dir * (su * hu) + v_dir * (sv * hv)) < 0.35:
									on_asphalt = true
									break
							if on_asphalt:
								break
					if on_asphalt:
						continue

					# Strict Phase 1C rotated-OBB building rejection (0 pads inside buildings!)
					if not _is_strip_clear_of_buildings(pad_c, u_dir, v_dir, ADA_PAD_W + 0.08, ADA_PAD_D + 0.08, BLDG_OBB_MARGIN_M):
						_note_obb_reject("obb_rejected_streetscape")
						continue

					# Dedup nearby overlapping pads at skewed corners
					var dup: bool = false
					for prev_p: Vector2 in placed_pts:
						if pad_c.distance_squared_to(prev_p) < 1.25 * 1.25:
							dup = true
							break
					if dup:
						continue

					var y_sw: float = _sample_pbot_sidewalk_y(pad_c.x, pad_c.y, z_tier, false) + 0.004
					var b_surf: Basis = _surface_basis(pad_c.x, pad_c.y, u_dir)
					_ada_items.append([Transform3D(b_surf, Vector3(pad_c.x, y_sw, pad_c.y)), col_lin, Color(0.5, 0.0, 0.0)])
					placed_pts.append(pad_c)
					stats["ada_tactile_domes"] += 1


func _near_driveway_cut(p: Vector2, rad: float) -> bool:
	var r2: float = rad * rad
	for dp: Vector2 in _driveway_curb_pts:
		if p.distance_squared_to(dp) < r2:
			return true
	return false


func _build_sidewalk_joints_and_curb_reveals() -> void:
	_joint_items.clear()
	_curb_items.clear()
	var joint_col := Color(0.22, 0.22, 0.21).srgb_to_linear()
	var curb_col := Color(0.62, 0.61, 0.58).srgb_to_linear()

	for corr: Dictionary in CORE_PED_CORRIDORS:
		var pts: Array = corr["pts"]
		var hw: float = float(corr["hw"])
		var z_tier: float = float(corr["z_tier"])
		var is_chavez: bool = String(corr["name"]).begins_with("chavez")

		for side: float in [-1.0, 1.0]:
			var dist_j: float = 0.76
			var dist_c: float = 1.52
			var cum_len: float = 0.0

			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				var delta := b - a
				var seg_len: float = delta.length()
				if seg_len < 0.5:
					continue
				var dir := delta / seg_len
				var side_n := Vector2(-dir.y, dir.x) * side
				var seg_end: float = cum_len + seg_len

				# 1. Transverse 1.52 m (5 ft) Portland concrete sidewalk expansion control joints
				while dist_j < seg_end:
					var t: float = clampf((dist_j - cum_len) / seg_len, 0.0, 1.0)
					var base_p: Vector2 = a.lerp(b, t)
					var on_st9_flat: bool = is_chavez and base_p.y >= -45.5 and base_p.y <= 40.5
					var sw_off: float = 8.55 if on_st9_flat else (hw + 2.34)
					var jc: Vector2 = base_p + side_n * sw_off
					dist_j += SIDEWALK_PANEL_M

					if STATION9_APRON_EXCLUDE.has_point(jc):
						continue
					if _near_driveway_cut(jc, 2.6):
						continue
					var jw: float = 1.54
					var p_l: Vector2 = jc - side_n * (jw * 0.5)
					var p_r: Vector2 = jc + side_n * (jw * 0.5)
					if _all_road_clearance(jc) < 0.65 or _all_road_clearance(p_l) < 0.50 or _all_road_clearance(p_r) < 0.50:
						continue
					if not _is_strip_clear_of_buildings(jc, side_n, dir, jw + 0.08, 0.08, BLDG_OBB_MARGIN_M):
						_note_obb_reject("obb_rejected_streetscape")
						continue

					var yl: float = _sample_pbot_sidewalk_y(p_l.x, p_l.y, z_tier, false)
					var yr: float = _sample_pbot_sidewalk_y(p_r.x, p_r.y, z_tier, false)
					var ym: float = (yl + yr) * 0.5
					var b_j: Basis = _surface_basis(jc.x, jc.y, side_n)
					var xf_j := Transform3D(b_j * Basis.from_scale(Vector3(jw, 0.012, 0.032)), Vector3(jc.x, ym - 0.001, jc.y))
					var seed_j: float = fposmod(absf(jc.x * 0.13 + jc.y * 0.29), 1.0)
					_joint_items.append([xf_j, joint_col, Color(seed_j, 0.0, 0.0)])
					stats["sidewalk_joints"] += 1

				# 2. Weathered concrete curb reveal edging strips every 3.04 m (10 ft pours)
				while dist_c < seg_end:
					var t_c: float = clampf((dist_c - cum_len) / seg_len, 0.0, 1.0)
					var base_c: Vector2 = a.lerp(b, t_c)
					var on_st9_flat_c: bool = is_chavez and base_c.y >= -45.5 and base_c.y <= 40.5
					var curb_off: float = 7.65 if on_st9_flat_c else (hw + 0.44)
					var cc: Vector2 = base_c + side_n * curb_off
					dist_c += CURB_SECTION_M

					if STATION9_APRON_EXCLUDE.has_point(cc):
						continue
					if _near_driveway_cut(cc, 2.8):
						continue
					var clen: float = CURB_SECTION_M - 0.08
					var c_a: Vector2 = cc - dir * (clen * 0.48)
					var c_b: Vector2 = cc + dir * (clen * 0.48)
					if _all_road_clearance(cc) < 0.20 or _all_road_clearance(c_a) < 0.18 or _all_road_clearance(c_b) < 0.18:
						continue
					if not _is_strip_clear_of_buildings(cc, side_n, dir, 0.24, clen, BLDG_OBB_MARGIN_M):
						_note_obb_reject("obb_rejected_streetscape")
						continue

					var yc: float = _sample_pbot_sidewalk_y(cc.x, cc.y, z_tier, true)
					var b_c: Basis = _surface_basis(cc.x, cc.y, side_n)
					var xf_c := Transform3D(b_c * Basis.from_scale(Vector3(0.21, 0.014, clen)), Vector3(cc.x, yc - 0.001, cc.y))
					var tone_c: float = fposmod(absf(sin(cc.x * 12.9898 + cc.y * 78.233) * 43758.5453), 1.0)
					_curb_items.append([xf_c, curb_col, Color(tone_c, 0.0, 0.0)])
					stats["curb_reveals"] += 1

				cum_len = seg_end


func _add_mesh_node(parent: Node3D, node_name: String, mesh: Mesh, mat: Material, cull: float) -> void:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = cull
	mi.visibility_range_end_margin = minf(18.0, cull * 0.12)
	parent.add_child(mi)
	stats["draw_calls"] += 1


func _add_mm_node(parent: Node3D, node_name: String, mesh: Mesh, items: Array, cull: float) -> void:
	if items.is_empty():
		return
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		mm.set_instance_transform(i, items[i][0])
		mm.set_instance_color(i, items[i][1])
		mm.set_instance_custom_data(i, items[i][2])
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.multimesh = mm
	if DisplayServer.get_name() == "headless":
		var tfs: Array = []
		tfs.resize(items.size())
		for i in range(items.size()):
			tfs[i] = items[i][0]
		mmi.set_meta(&"instance_transforms", tfs)
	mmi.material_override = _prop_mat
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visibility_range_end = cull
	mmi.visibility_range_end_margin = minf(14.0, cull * 0.12)
	mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	parent.add_child(mmi)
	stats["draw_calls"] += 1
