class_name BelmontDivisionInteriors
extends Node3D
## SE Belmont St, SE Stark St & SE Division St: 21 verified real Portland businesses
## plus 6 full walk-in furnished commercial interiors.
##
## Usage (main.gd, after building GLBs and CollisionStreamer exist):
##     var bd_interiors := BelmontDivisionInteriors.new()
##     add_child(bd_interiors)
##     bd_interiors.setup(world_data, weather_ctrl, v5_inst)
##     bd_interiors.open_shells(world_root, collision_streamer)
##
## Placement: every business is anchored to its real PortlandMaps building footprint in
## data/buildings.geojson, with `x`/`z` on the exact street-facing wall plane. Sidewalk
## props are validated against real OSM/PBOT road asphalt edges and existing street furniture
## so zero props touch asphalt. All interior furniture is batched into MultiMeshes with
## 85 m fade and strict room-envelope bounds checking.

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const INTERIOR_CULL: float = 85.0
const SIGN_CULL: float = 320.0
const STREET_CELL: float = 80.0
const DOOR_W: float = 1.80
const CURB_MARGIN: float = 0.40
const ENERGY_DAY: float = 0.75
const ENERGY_NIGHT: float = 2.60
const RAMP_INTERVAL: float = 0.5

const NORTH := Vector3(0.0, 0.0, 1.0)    # Building on north side of street, facade looks south (+Z)
const SOUTH := Vector3(0.0, 0.0, -1.0)   # Building on south side of street, facade looks north (-Z)

## V16 3D Hero Landmark footprints where flat procedural storefront plaques & walk-in suites must NEVER be double-placed:
const HERO_EXCLUSION_RECTS: Array[Rect2] = [
	Rect2(-56.4, 604.6, 22.2, 37.0),     # Tom's Restaurant & Bar (3871 SE Division St)
	Rect2(512.0, -651.5, 36.5, 25.0),    # The Horse Brass Pub & Old Belmont Square (4520-4534 SE Belmont St)
	Rect2(386.0, -651.4, 17.2, 39.6),    # Movie Madness Video & More (4320 SE Belmont St)
	Rect2(-666.0, -687.5, 62.5, 31.7),   # H Mart Belmont / 1929 Belmont Dairy (3301 SE Belmont St)
	Rect2(-507.6, -688.2, 42.4, 31.4),   # Avalon Theatre & Wunderland Arcade (3433-3451 SE Belmont St)
	Rect2(487.2, -954.4, 17.4, 30.4),    # Belmont Station Biercafe & Bottle Shop (4500 SE Stark St)
	Rect2(-1134.0, -1005.0, 46.0, 33.0), # The Goodfoot Pub & Baby Doll Pizza (2821-2845 SE Stark St)
]

## Verified road centerlines + asphalt half-widths [ax, az, bx, bz, hw] across Belmont, Stark,
## Division & intersecting avenues so every sidewalk prop and threshold ramp stays strictly off asphalt.
const ROAD_SEGS: Array[float] = [
	# SE Belmont St
	-887.5, -646.7, -163.5, -644.4, 6.15,
	-163.5, -644.4,  -86.4, -644.4, 6.15,
	 -14.5, -659.6,  224.6, -659.0, 5.35,
	 224.6, -659.0, 1055.1, -656.2, 5.35,
	# SE Stark St
	-1232.0, -964.8, -1152.1, -964.5, 5.35,
	-1152.1, -964.5, -1080.1, -963.8, 5.35,
	-1080.1, -963.8,  -979.9, -963.6, 5.35,
	  220.1, -960.6,   393.3, -960.2, 5.35,
	  393.3, -960.2,   730.0, -959.2, 5.35,
	# SE Division St
	-1031.9,  649.0,  -961.3,  649.1, 6.15,
	 -961.3,  649.1,  -877.7,  649.4, 6.15,
	 -877.7,  649.4,  -564.9,  649.8, 6.15,
	 -564.9,  649.8,   -79.5,  650.8, 6.15,
	# Intersecting avenues & alleys near our 21 businesses
	-1152.1, -964.5, -1152.1, -881.7, 4.55,
	-1072.4, -963.8, -1072.7, -881.7, 4.55,
	 -966.4,  640.2,  -961.3,  649.1, 4.55,
	 -961.3,  649.1,  -957.1,  789.1, 4.55,
	 -877.7,  649.4,  -877.6,  684.9, 4.55,
	 -799.4,  655.9,  -798.9,  789.5, 4.55,
	 -719.4,  649.6,  -719.4,  789.8, 4.55,
	 -672.8, -725.8,  -672.7, -566.3, 4.55,
	 -640.1,  649.7,  -641.0,  966.0, 4.55,
	 -563.7, -725.5,  -565.3, -401.5, 4.55,
	 -566.1,  609.7,  -564.9,  649.8, 4.55,
	 -564.9,  649.8,  -564.4,  789.8, 4.55,
	 -457.9, -725.2,  -458.7, -487.0, 4.55,
	 -385.4,  650.2,  -384.5,  808.1, 4.55,
	 -304.9,  650.4,  -304.9,  803.0, 4.55,
	 -264.1,  442.0,  -263.6,  650.5, 4.55,
	 -225.8,  650.6,  -226.5,  967.3, 4.55,
	  380.2, -622.9,   380.1, -658.3, 2.60,
	  410.3, -658.3,   409.2, -154.8, 4.55,
	  484.1, -884.9,   483.7, -657.9, 4.55,
	  485.3,-1179.9,   485.0, -959.9, 4.55,
	  485.0, -959.9,   484.1, -884.9, 4.55,
	  552.2, -657.9,   552.2, -622.5, 2.60,
	  558.0, -959.7,   557.7, -792.5, 4.55,
]

## 21 Verified Real Portland Businesses along SE Belmont St, SE Stark St & SE Division St.
## (x, z) sits directly on the verified PortlandMaps street wall; n points out toward the street.
const SHOPS: Array[Dictionary] = [
	# --- SE BELMONT ST (11 businesses, 3 walk-in interiors) ---
	{
		"name": "HORSE BRASS PUB", "addr": "4534 SE Belmont St", "corridor": "belmont",
		"x": 536.50, "z": -649.97, "n": SOUTH, "y": 3.65, "w": 8.6, "h": 0.80,
		"board": Color(0.11, 0.22, 0.14), "ink": Color(0.98, 0.80, 0.32),
		"neon": "PUB", "goods": "", "heater": true, "suite": "horse_brass",
	},
	{
		"name": "MOVIE MADNESS", "addr": "4320 SE Belmont St", "corridor": "belmont",
		"x": 394.70, "z": -649.97, "n": SOUTH, "y": 3.22, "w": 7.8, "h": 0.72,
		"board": Color(0.08, 0.06, 0.12), "ink": Color(1.0, 0.86, 0.16),
		"neon": "VIDEO", "goods": "", "accent": Color(0.84, 0.10, 0.14), "badge": "EST. 91", "suite": "movie_madness",
	},
	{
		"name": "H MART", "addr": "3301 SE Belmont St", "corridor": "belmont",
		"x": -648.00, "z": -656.33, "n": NORTH, "y": 3.92, "w": 9.4, "h": 0.86,
		"board": Color(0.92, 0.93, 0.91), "ink": Color(0.84, 0.12, 0.10),
		"neon": "MARKET", "goods": "", "accent": Color(0.14, 0.56, 0.22), "deck": -4.6, "suite": "hmart",
	},
	{
		"name": "H MART FOOD HALL", "addr": "3301 SE Belmont St (East)", "corridor": "belmont",
		"x": -618.00, "z": -656.39, "n": NORTH, "y": 3.70, "w": 7.8, "h": 0.84,
		"board": Color(0.92, 0.93, 0.91), "ink": Color(0.84, 0.12, 0.10),
		"neon": "K-MARKET", "goods": "produce", "accent": Color(0.14, 0.56, 0.22),
	},
	{
		"name": "FOXTROT", "addr": "3244 SE Belmont St", "corridor": "belmont",
		"x": -709.00, "z": -635.05, "n": SOUTH, "y": 3.45, "w": 4.8, "h": 0.70,
		"board": Color(0.24, 0.10, 0.14), "ink": Color(1.0, 0.82, 0.42),
		"neon": "COCKTAILS", "goods": "bottles", "heater": true, "deck": 0.0,
	},
	{
		"name": "LAUGHING PLANET", "addr": "3320 SE Belmont St", "corridor": "belmont",
		"x": -636.60, "z": -638.86, "n": SOUTH, "y": 3.50, "w": 6.8, "h": 0.76,
		"board": Color(0.88, 0.34, 0.08), "ink": Color(1.0, 0.95, 0.74),
		"neon": "BURRITOS", "goods": "cafe",
	},
	{
		"name": "BAR LOON", "addr": "3326 SE Belmont St", "corridor": "belmont",
		"x": -621.50, "z": -639.25, "n": SOUTH, "y": 3.50, "w": 6.6, "h": 0.74,
		"board": Color(0.14, 0.12, 0.16), "ink": Color(0.98, 0.74, 0.28),
		"neon": "BAR & GRILL", "goods": "bottles",
	},
	{
		"name": "AALTO LOUNGE", "addr": "3356 SE Belmont St", "corridor": "belmont",
		"x": -580.90, "z": -636.94, "n": SOUTH, "y": 3.50, "w": 7.0, "h": 0.76,
		"board": Color(0.14, 0.11, 0.10), "ink": Color(0.98, 0.84, 0.56),
		"neon": "LOUNGE", "goods": "bottles", "heater": true,
	},
	{
		"name": "BELMONT INN", "addr": "3357 SE Belmont St", "corridor": "belmont",
		"x": -589.00, "z": -656.32, "n": NORTH, "y": 3.55, "w": 6.8, "h": 0.76,
		"board": Color(0.36, 0.08, 0.08), "ink": Color(1.0, 0.84, 0.36),
		"neon": "TAVERN", "goods": "bottles", "heater": true,
	},
	{
		"name": "ANANSI BEAT", "addr": "3409 SE Belmont St", "corridor": "belmont",
		"x": -543.10, "z": -656.22, "n": NORTH, "y": 3.50, "w": 7.0, "h": 0.74,
		"board": Color(0.16, 0.34, 0.28), "ink": Color(0.98, 0.90, 0.68),
		"neon": "MUSIC", "goods": "gifts", "deck": 2.4,
	},
	{
		"name": "AVALON THEATRE & ARCADE", "addr": "3451 SE Belmont St", "corridor": "belmont",
		"x": -487.20, "z": -656.64, "n": NORTH, "y": 3.65, "w": 9.8, "h": 0.92,
		"board": Color(0.10, 0.10, 0.26), "ink": Color(1.0, 0.74, 0.18),
		"neon": "ARCADE", "goods": "games", "accent": Color(0.84, 0.14, 0.38), "heater": true,
	},
	# --- SE STARK ST (3 businesses, 1 walk-in interior) ---
	{
		"name": "BELMONT STATION", "addr": "4500 SE Stark St", "corridor": "stark",
		"x": 497.20, "z": -952.24, "n": SOUTH, "y": 3.48, "w": 7.4, "h": 0.74,
		"board": Color(0.24, 0.13, 0.07), "ink": Color(1.0, 0.80, 0.24),
		"neon": "BIERCAFE", "goods": "", "heater": true, "suite": "belmont_station",
	},
	{
		"name": "BABY DOLL PIZZA", "addr": "2835 SE Stark St", "corridor": "stark",
		"x": -1110.00, "z": -973.24, "n": NORTH, "y": 3.50, "w": 6.8, "h": 0.76,
		"board": Color(0.68, 0.12, 0.12), "ink": Color(0.99, 0.92, 0.72),
		"neon": "PIZZA", "goods": "cafe", "heater": true,
	},
	{
		"name": "GOODFOOT PUB & LOUNGE", "addr": "2845 SE Stark St", "corridor": "stark",
		"x": -1095.80, "z": -973.11, "n": NORTH, "y": 3.50, "w": 6.8, "h": 0.76,
		"board": Color(0.22, 0.08, 0.24), "ink": Color(1.0, 0.72, 0.20),
		"neon": "LOUNGE", "goods": "bottles", "heater": true,
	},
	# --- SE DIVISION ST (7 businesses, 2 walk-in interiors; Tom's Restaurant & Bar at 3871 SE Division uses v16_hero_toms_bar.glb) ---
	{
		"name": "BOLLYWOOD THEATER", "addr": "3010 SE Division St", "corridor": "division",
		"x": -919.50, "z": 657.06, "n": SOUTH, "y": 3.55, "w": 8.0, "h": 0.80,
		"board": Color(0.76, 0.14, 0.14), "ink": Color(1.0, 0.88, 0.28),
		"neon": "INDIAN", "goods": "cafe", "accent": Color(0.08, 0.56, 0.58),
	},
	{
		"name": "OK CHICKEN & KHAO SOI", "addr": "3226 SE Division St", "corridor": "division",
		"x": -767.40, "z": 662.58, "n": SOUTH, "y": 3.48, "w": 7.2, "h": 0.78,
		"board": Color(0.12, 0.32, 0.20), "ink": Color(1.0, 0.86, 0.24),
		"neon": "THAI", "goods": "cafe", "heater": true, "deck": 0.0,
	},
	{
		"name": "SALT & STRAW", "addr": "3345 SE Division St", "corridor": "division",
		"x": -643.10, "z": 639.93, "n": NORTH, "y": 3.88, "w": 7.8, "h": 0.82,
		"board": Color(0.95, 0.93, 0.88), "ink": Color(0.84, 0.10, 0.14),
		"neon": "ICE CREAM", "goods": "", "heater": true, "deck": 3.2, "suite": "salt_straw",
	},
	{
		"name": "AVA GENE'S", "addr": "3377 SE Division St", "corridor": "division",
		"x": -590.40, "z": 639.82, "n": NORTH, "y": 3.45, "w": 6.6, "h": 0.74,
		"board": Color(0.14, 0.14, 0.15), "ink": Color(0.96, 0.90, 0.76),
		"neon": "PASTA", "goods": "bottles", "heater": true,
	},
	{
		"name": "LAURETTA JEAN'S", "addr": "3402 SE Division St", "corridor": "division",
		"x": -551.40, "z": 659.17, "n": SOUTH, "y": 3.45, "w": 7.0, "h": 0.74,
		"board": Color(0.20, 0.32, 0.42), "ink": Color(1.0, 0.88, 0.56),
		"neon": "PIES", "goods": "pies", "heater": true,
	},
	{
		"name": "DIVISION WINES", "addr": "3564 SE Division St", "corridor": "division",
		"x": -351.50, "z": 658.93, "n": SOUTH, "y": 3.15, "w": 5.6, "h": 0.70,
		"board": Color(0.32, 0.07, 0.14), "ink": Color(0.98, 0.90, 0.74),
		"neon": "WINE BAR", "goods": "bottles",
	},
	{
		"name": "PINE STATE BISCUITS", "addr": "3640 SE Division St", "corridor": "division",
		"x": -244.10, "z": 658.82, "n": SOUTH, "y": 3.04, "w": 7.6, "h": 0.72,
		"board": Color(0.76, 0.10, 0.10), "ink": Color(0.98, 0.94, 0.82),
		"neon": "BISCUITS", "goods": "", "heater": true, "suite": "pine_state",
	},
]

## 6 Full Walk-In Furnished Commercial Interiors.
## w/d = interior room size, ceil = world Y of the real roof/ceiling slab above floor,
## door = doorway centre along local +X (+ is right when viewed from the street).
const SUITES: Dictionary = {
	"horse_brass": {
		"kind": "pub", "w": 15.0, "d": 17.0, "ceil": 60.40, "door": 0.0, "max_oh": 2.75,
		"wall": Color(0.14, 0.24, 0.17), "floor": Color(0.32, 0.20, 0.11), "floor_pat": 4.0,
		"ceil_col": Color(0.30, 0.22, 0.15), "wainscot": Color(0.26, 0.14, 0.08),
	},
	"movie_madness": {
		"kind": "video", "w": 13.4, "d": 19.0, "ceil": 56.70, "door": 0.0, "max_oh": 2.36,
		"wall": Color(0.24, 0.14, 0.18), "floor": Color(0.22, 0.10, 0.16), "floor_pat": 5.0,
		"ceil_col": Color(0.18, 0.16, 0.20), "wainscot": Color(0.12, 0.10, 0.14),
	},
	"belmont_station": {
		"kind": "biercafe", "w": 11.4, "d": 17.5, "ceil": 62.38, "door": -1.6, "max_oh": 2.66,
		"wall": Color(0.56, 0.42, 0.25), "floor": Color(0.40, 0.28, 0.16), "floor_pat": 4.0,
		"ceil_col": Color(0.46, 0.36, 0.24), "wainscot": Color(0.34, 0.22, 0.12),
	},
	"hmart": {
		"kind": "market", "w": 16.0, "d": 18.0, "ceil": 51.60, "door": 0.0, "max_oh": 2.85,
		"wall": Color(0.90, 0.89, 0.84), "floor": Color(0.78, 0.76, 0.70), "floor_pat": 6.0,
		"ceil_col": Color(0.92, 0.91, 0.88), "wainscot": Color(0.16, 0.42, 0.20),
	},
	"salt_straw": {
		"kind": "icecream", "w": 12.6, "d": 15.0, "ceil": 46.80, "door": -2.0, "max_oh": 2.75,
		"wall": Color(0.94, 0.93, 0.90), "floor": Color(0.64, 0.46, 0.28), "floor_pat": 4.0,
		"wall_pat": 6.0, "ceil_col": Color(0.96, 0.95, 0.93), "wainscot": Color(0.70, 0.50, 0.30),
	},
	"pine_state": {
		"kind": "diner", "w": 12.6, "d": 14.5, "ceil": 47.62, "door": -1.8, "max_oh": 2.30,
		"wall": Color(0.74, 0.54, 0.32), "floor": Color(0.90, 0.88, 0.82), "floor_pat": 2.0,
		"wall_pat": 1.0, "ceil_col": Color(0.68, 0.50, 0.30), "wainscot": Color(0.56, 0.36, 0.18),
	},
}

const WOOD := Color(0.46, 0.28, 0.14)
const DARK_OAK := Color(0.24, 0.13, 0.07)
const OAK := Color(0.62, 0.42, 0.23)
const PINE := Color(0.78, 0.58, 0.34)
const MAHOGANY := Color(0.30, 0.11, 0.06)
const BRASS := Color(0.88, 0.66, 0.24)
const STEEL := Color(0.70, 0.72, 0.74)
const BLACK := Color(0.05, 0.05, 0.06)
const CREAM := Color(0.94, 0.92, 0.86)
const WARM := Color(1.0, 0.74, 0.38)
const COOL_LED := Color(0.88, 0.95, 1.0)
const VINYL_RED := Color(0.74, 0.07, 0.08)
const PUB_OXBLOOD := Color(0.42, 0.06, 0.07)

const PROP_COLORS: Array[Color] = [
	Color(0.78, 0.12, 0.12), Color(0.12, 0.34, 0.68), Color(0.14, 0.52, 0.24),
	Color(0.92, 0.70, 0.14), Color(0.90, 0.86, 0.78), Color(0.48, 0.16, 0.56),
	Color(0.88, 0.38, 0.10), Color(0.08, 0.56, 0.58), Color(0.86, 0.28, 0.48),
]

const ICE_CREAM_FLAVORS: Array[Color] = [
	Color(0.96, 0.93, 0.84), # Double Fold Vanilla
	Color(0.88, 0.64, 0.36), # Sea Salt Caramel
	Color(0.95, 0.54, 0.64), # Strawberry Honey Balsamic
	Color(0.72, 0.58, 0.86), # Honey Lavender
	Color(0.62, 0.88, 0.68), # Mint Chip
	Color(0.32, 0.18, 0.12), # Chocolate Gooey Brownie
	Color(0.86, 0.84, 0.52), # Arbequina Olive Oil
	Color(0.94, 0.74, 0.34), # Honeycomb & Pear
]

const PAINT_CODE: String = """
shader_type spatial;
// INSTANCE_CUSTOM: r = roughness, g = metallic, b = pattern
// 1 = wood grain, 2 = checker tile, 3 = brick mortar, 4 = plank floor,
// 5 = vintage theater/pub carpet, 6 = subway tile / veined stone marble
uniform float fill = 0.0;
varying vec3 v_p;
varying vec3 v_n;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + vec2(1, 1)), f.x), f.y);
}
void vertex() {
	vec3 s = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	v_p = VERTEX * s;
	v_n = abs(NORMAL);
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 a = COLOR.rgb;
	float rough = v_c.r;
	vec2 q = v_n.y > 0.6 ? v_p.xz : (v_n.x > 0.6 ? v_p.zy : v_p.xy);
	int pat = int(v_c.b + 0.5);
	if (pat == 1) {
		vec2 g = v_n.y > 0.6 ? q : q.yx;
		a *= 0.74 + 0.38 * vn(vec2(g.x * 2.2, g.y * 40.0)) + 0.10 * vn(g * 3.0);
	} else if (pat == 2) {
		vec2 c = floor(q / 0.38);
		a *= mix(0.11, 1.0, mod(c.x + c.y, 2.0));
	} else if (pat == 3) {
		vec2 b = q / vec2(0.24, 0.08);
		b.x += 0.5 * mod(floor(b.y), 2.0);
		vec2 f = fract(b);
		float mortar = max(step(f.x, 0.055), step(f.y, 0.13));
		a = mix(a * (0.72 + 0.48 * h21(floor(b))), vec3(0.42, 0.39, 0.35), mortar);
	} else if (pat == 4) {
		vec2 b = vec2(q.x / 0.13, q.y / 1.9);
		b.y += h21(vec2(floor(b.x), 3.0));
		a *= (0.72 + 0.40 * h21(floor(b))) * (0.85 + 0.28 * vn(vec2(q.x * 46.0, q.y * 3.0)));
		a *= 1.0 - 0.52 * step(fract(b.x), 0.05);
	} else if (pat == 5) {
		vec2 c = abs(fract(q / 0.85) - 0.5);
		float d = smoothstep(0.032, 0.0, abs(c.x + c.y - 0.34));
		a = mix(a * (0.82 + 0.36 * vn(q * 55.0)), vec3(0.66, 0.46, 0.16), d * 0.65);
	} else if (pat == 6) {
		if (v_n.y > 0.6) {
			float vein = vn(q * 4.5 + vec2(vn(q * 2.2) * 1.6, 0.0));
			float m = smoothstep(0.46, 0.54, vein);
			a *= 0.90 + 0.12 * m;
		} else {
			vec2 t = q / vec2(0.22, 0.10);
			t.x += 0.5 * mod(floor(t.y), 2.0);
			vec2 f = fract(t);
			float grout = max(step(f.x, 0.04), step(f.y, 0.08));
			a = mix(a * (0.94 + 0.08 * h21(floor(t))), a * 0.72, grout);
		}
	} else if (pat == 7) {
		// Carrara white marble veining on all faces (for Salt & Straw dipping counter)
		float vein = vn(q * 3.8 + vec2(vn(q * 2.4) * 1.8, vn(q * 1.7)));
		float streak = smoothstep(0.44, 0.56, vein);
		a = mix(a * 0.84, a * 1.02, streak);
	}
	ALBEDO = a;
	ROUGHNESS = rough;
	METALLIC = v_c.g;
	EMISSION = a * vec3(1.0, 0.84, 0.62) * fill;
}
"""

const GLOW_CODE: String = """
shader_type spatial;
// INSTANCE_CUSTOM: r = strength (0 reads as 1), b = 2 for flickering fireplace flames
uniform float energy = 0.75;
varying vec3 v_p;
varying flat vec4 v_c;
void vertex() {
	v_p = VERTEX;
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 c = COLOR.rgb;
	float k = v_c.r > 0.0 ? v_c.r : 1.0;
	if (v_c.b > 1.5) {
		float flick = 0.78 + 0.22 * sin(TIME * 9.5 + v_p.x * 12.0) * cos(TIME * 14.3 + v_p.y * 8.0);
		c *= mix(vec3(1.0, 0.42, 0.08), vec3(1.0, 0.86, 0.34), clamp(v_p.y + 0.5, 0.0, 1.0));
		k *= flick * 1.45;
	}
	ALBEDO = c * 0.35;
	EMISSION = c * energy * k;
	ROUGHNESS = 0.32;
}
"""

var stats: Dictionary = {}
var street_points: Array = []      # [name, Vector3 centre, Vector2 half_extents]
var suite_info: Dictionary = {}    # suite key -> {frame, w, d, h, ow, oh, door, ramp_len, ramp_drop, obb, solids}

var _wd: WorldData
var _wx: WeatherLightingController
var _obbs: Array = []
var _obstacles: PackedVector2Array = PackedVector2Array()
var _batches: Array[Batch] = []
var _cells: Dictionary = {}
var _rng := RandomNumberGenerator.new()

var _unit_box: BoxMesh
var _unit_cyl: CylinderMesh
var _unit_ball: SphereMesh
var _street_paint: ShaderMaterial
var _room_paint: ShaderMaterial
var _glow_mat: ShaderMaterial
var _glass_mat: StandardMaterial3D
var _font: Font
var _text_cache: Dictionary = {}
var _lights: Array[OmniLight3D] = []
var _light_peaks: Array[float] = []
var _tick: float = 0.0
var _last_k: float = -1.0

# Active drawing context
var _b: Batch
var _t: Transform3D = Transform3D.IDENTITY
var _room: AABB
var _bounded: bool = false
var _door_x: float = 0.0
var _solids: Array = []


## Batched MultiMesh + merged TextMesh sharing one origin and one cull distance.
class Batch:
	var label: String
	var frame: Transform3D
	var cull: float
	var paint: ShaderMaterial
	var groups: Dictionary = {}
	var tv: PackedVector3Array = PackedVector3Array()
	var tn: PackedVector3Array = PackedVector3Array()
	var tc: PackedColorArray = PackedColorArray()

	func push(group: String, xf: Transform3D, col: Color, custom: Color) -> void:
		if not groups.has(group):
			groups[group] = []
		groups[group].append([xf, col.srgb_to_linear(), custom])


# =============================================================================
# SETUP
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if wd == null or wx == null:
		push_warning("BelmontDivisionInteriors: WorldData / WeatherLightingController missing")
		return
	if _wd != null:
		return
	_wd = wd
	_wx = wx
	_rng.seed = 97215
	for key: String in [
		"businesses", "signs", "neon_signs", "window_displays", "heaters", "decks",
		"interiors", "instances", "out_of_bounds_dropped", "street_props_skipped",
		"horse_brass_taps", "movie_madness_racks", "belmont_station_coolers",
		"hmart_islands", "salt_straw_tubs", "pine_state_booths",
	]:
		stats[key] = 0

	var inst := instances_dict
	if inst.is_empty():
		inst = _load_instances()

	_collect(inst)
	_build_resources()
	for shop: Dictionary in SHOPS:
		_build_shop(shop)
	for b: Batch in _batches:
		_commit(b)
	_batches.clear()
	_cells.clear()
	_text_cache.clear()
	_apply_ramp(true)

	print("  BelmontDivisionInteriors: %d businesses (%d signs, %d neons, %d window displays, %d heaters, %d decks) | %d walk-in interiors, %d batched pieces, %d dropped out of bounds" % [
		stats["businesses"], stats["signs"], stats["neon_signs"], stats["window_displays"],
		stats["heaters"], stats["decks"], stats["interiors"], stats["instances"],
		stats["out_of_bounds_dropped"],
	])


func _process(delta: float) -> void:
	_tick += delta
	if _tick >= RAMP_INTERVAL:
		_tick = 0.0
		_apply_ramp(false)


func _apply_ramp(force: bool) -> void:
	if not is_instance_valid(_wx) or _glow_mat == null:
		return
	var k := clampf(_wx.night_factor, 0.0, 1.0)
	if not force and absf(k - _last_k) < 0.005:
		return
	_last_k = k
	_glow_mat.set_shader_parameter("energy", lerpf(ENERGY_DAY, ENERGY_NIGHT, k))
	_room_paint.set_shader_parameter("fill", lerpf(0.20, 0.42, k))
	_street_paint.set_shader_parameter("fill", lerpf(0.0, 0.07, k))
	for i in range(_lights.size()):
		_lights[i].light_energy = _light_peaks[i] * lerpf(0.40, 1.0, k)


func _load_instances() -> Dictionary:
	var f := FileAccess.open(INSTANCES_PATH, FileAccess.READ)
	if f == null:
		push_warning("BelmontDivisionInteriors: cannot open " + INSTANCES_PATH)
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	return parsed if parsed is Dictionary else {}


func _collect(inst: Dictionary) -> void:
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Array in inst.get(key, []):
			var gz := float(r[1])
			if (gz > -1040.0 and gz < -890.0) or (gz > -730.0 and gz < -580.0) or (gz > 580.0 and gz < 730.0):
				_obbs.append(r)
	for key: String in [
		"broadleaves", "conifers", "streetlights", "power_poles", "hydrants_3d", "bike_racks",
		"trimet_poles", "signal_gantries", "signals", "signs_stop", "signs_speed20",
		"signs_pedbike", "signs_streetname",
	]:
		for p: Array in inst.get(key, []):
			var gz := float(p[2])
			if (gz > -1020.0 and gz < -910.0) or (gz > -710.0 and gz < -600.0) or (gz > 600.0 and gz < 710.0):
				_obstacles.append(Vector2(float(p[0]), gz))
	# Keep clear of sibling street-life props when already mounted
	if get_parent() != null:
		for sib: Node in get_parent().get_children():
			if sib == self:
				continue
			if sib.get("prop_points") is PackedVector3Array:
				for p3: Vector3 in sib.get("prop_points"):
					_obstacles.append(Vector2(p3.x, p3.z))


func _build_resources() -> void:
	_unit_box = BoxMesh.new()
	_unit_cyl = CylinderMesh.new()
	_unit_cyl.top_radius = 0.5
	_unit_cyl.bottom_radius = 0.5
	_unit_cyl.height = 1.0
	_unit_cyl.radial_segments = 12
	_unit_cyl.rings = 1
	_unit_ball = SphereMesh.new()
	_unit_ball.radial_segments = 10
	_unit_ball.rings = 5

	var ps := Shader.new()
	ps.code = PAINT_CODE
	_street_paint = ShaderMaterial.new()
	_street_paint.shader = ps
	_room_paint = ShaderMaterial.new()
	_room_paint.shader = ps

	var gs := Shader.new()
	gs.code = GLOW_CODE
	_glow_mat = ShaderMaterial.new()
	_glow_mat.shader = gs

	_glass_mat = StandardMaterial3D.new()
	_glass_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_glass_mat.albedo_color = Color(0.74, 0.86, 0.90, 0.12)
	_glass_mat.roughness = 0.04
	_glass_mat.metallic_specular = 0.65

	if not OS.has_feature("web"):
		var sf := SystemFont.new()
		sf.font_names = PackedStringArray(["Avenir Next Condensed", "Arial Narrow", "Helvetica Neue", "Arial", "sans-serif"])
		sf.font_weight = 700
		_font = sf
	else:
		_font = ThemeDB.fallback_font


# =============================================================================
# GEOMETRY, ROAD CLEARANCE & BATCH HELPERS
# =============================================================================

func _obb_at(p: Vector2, slack: float = 0.0) -> Array:
	var best: Array = []
	var best_area := INF
	for r: Array in _obbs:
		var l := _to_obb(r, p)
		if absf(l.x) <= float(r[2]) * 0.5 + slack and absf(l.y) <= float(r[3]) * 0.5 + slack:
			var area := float(r[2]) * float(r[3])
			if area < best_area:
				best_area = area
				best = r
	return best


func _to_obb(r: Array, p: Vector2) -> Vector2:
	var d := p - Vector2(float(r[0]), float(r[1]))
	var yaw := float(r[4])
	return Vector2(d.dot(Vector2(cos(yaw), -sin(yaw))), d.dot(Vector2(sin(yaw), cos(yaw))))


## Signed distance from 2D world point p to the nearest road asphalt edge (negative = on asphalt).
func road_clearance(p: Vector2) -> float:
	var best := 999.0
	for i in range(0, ROAD_SEGS.size(), 5):
		var a := Vector2(ROAD_SEGS[i], ROAD_SEGS[i + 1])
		var b := Vector2(ROAD_SEGS[i + 2], ROAD_SEGS[i + 3])
		var hw := ROAD_SEGS[i + 4]
		var q := Geometry2D.get_closest_point_to_segment(p, a, b)
		best = minf(best, p.distance_to(q) - hw)
	return best


## True when a world-aligned footprint centered at c with half extents `half` stays strictly
## off all road asphalt (with CURB_MARGIN), outside buildings, and clear of street obstacles.
func _sidewalk_ok(c: Vector3, half: Vector2) -> bool:
	for sx: float in [-1.0, 0.0, 1.0]:
		for sz: float in [-1.0, 0.0, 1.0]:
			var pt := Vector2(c.x + sx * half.x, c.z + sz * half.y)
			if road_clearance(pt) < CURB_MARGIN:
				return false
			if not _obb_at(pt, 0.04).is_empty():
				return false
	for o: Vector2 in _obstacles:
		if absf(o.x - c.x) < half.x + 0.35 and absf(o.y - c.z) < half.y + 0.35:
			return false
	return true


func _facade_frame(x: float, z: float, n: Vector3, y: float) -> Transform3D:
	return Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), Vector3(x, y, z))


func _new_batch(label: String, frame: Transform3D, cull: float, paint: ShaderMaterial) -> Batch:
	var b := Batch.new()
	b.label = label
	b.frame = frame
	b.cull = cull
	b.paint = paint
	_batches.append(b)
	return b


func _street_cell(p: Vector3) -> Batch:
	var key := Vector2i(int(floor(p.x / STREET_CELL)), int(floor(p.z / STREET_CELL)))
	if not _cells.has(key):
		var o := Vector3((key.x + 0.5) * STREET_CELL, p.y, (key.y + 0.5) * STREET_CELL)
		_cells[key] = _new_batch("BDStreet_%d_%d" % [key.x, key.y], Transform3D(Basis.IDENTITY, o), SIGN_CULL, _street_paint)
	return _cells[key]


func _use_street(frame: Transform3D) -> void:
	_b = _street_cell(frame.origin)
	_t = _b.frame.affine_inverse() * frame
	_bounded = false


func _piece(group: String, xf: Transform3D, col: Color, custom: Color) -> void:
	var full := _t * xf
	if _bounded and not _room.encloses(full * AABB(Vector3.ONE * -0.5, Vector3.ONE)):
		stats["out_of_bounds_dropped"] += 1
		return
	_b.push(group, full, col, custom)


func _box(p: Vector3, s: Vector3, col: Color, pat: float = 0.0, rough: float = 0.62, metal: float = 0.0, rot: Basis = Basis.IDENTITY) -> void:
	_piece("box", Transform3D(rot * Basis.from_scale(s), p), col, Color(rough, metal, pat))


func _cyl(p: Vector3, r: float, h: float, col: Color, rough: float = 0.5, metal: float = 0.0, rot: Basis = Basis.IDENTITY) -> void:
	_piece("cyl", Transform3D(rot * Basis.from_scale(Vector3(r * 2.0, h, r * 2.0)), p), col, Color(rough, metal, 0.0))


func _ball(p: Vector3, s: Vector3, col: Color, rough: float = 0.7) -> void:
	_piece("ball", Transform3D(Basis.from_scale(s), p), col, Color(rough, 0.0, 0.0))


func _gbox(p: Vector3, s: Vector3, col: Color, k: float = 1.0, rot: Basis = Basis.IDENTITY, pat: float = 0.0) -> void:
	_piece("gbox", Transform3D(rot * Basis.from_scale(s), p), col, Color(k, 0.0, pat))


func _gcyl(p: Vector3, r: float, h: float, col: Color, k: float = 1.0, rot: Basis = Basis.IDENTITY) -> void:
	_piece("gcyl", Transform3D(rot * Basis.from_scale(Vector3(r * 2.0, h, r * 2.0)), p), col, Color(k, 0.0, 0.0))


func _gball(p: Vector3, s: Vector3, col: Color, k: float = 1.0, pat: float = 0.0) -> void:
	_piece("gball", Transform3D(Basis.from_scale(s), p), col, Color(k, 0.0, pat))


func _glass(p: Vector3, s: Vector3, rot: Basis = Basis.IDENTITY) -> void:
	_piece("glass", Transform3D(rot * Basis.from_scale(s), p), Color.WHITE, Color(0, 0, 0))


func _solid(p: Vector3, s: Vector3) -> void:
	var xf := _t * Transform3D(Basis.IDENTITY, p)
	if _bounded:
		var box := xf * AABB(-s * 0.5, s)
		var foyer := AABB(Vector3(_door_x - DOOR_W * 0.5 - 0.20, 0.0, -2.05), Vector3(DOOR_W + 0.40, 2.40, 1.85))
		if box.intersects(foyer):
			return
	_solids.append([xf, s])


func _at(p: Vector3, yaw: float, draw: Callable) -> void:
	var saved := _t
	_t = _t * Transform3D(Basis(Vector3.UP, yaw), p)
	draw.call()
	_t = saved


func _text(label: String, p: Vector3, cap_h: float, max_w: float, col: Color, k: float = 1.0, yaw: float = 0.0) -> void:
	if not _text_cache.has(label):
		var tm := TextMesh.new()
		tm.text = label
		tm.font = _font
		tm.font_size = 48
		tm.pixel_size = 1.0 / 48.0
		tm.depth = 0.05
		tm.curve_step = 2.0
		var a := tm.get_mesh_arrays()
		_text_cache[label] = [a, tm.get_aabb()]
	var arr: Array = _text_cache[label][0]
	var bb: AABB = _text_cache[label][1]
	if arr.is_empty() or bb.size.x <= 0.0:
		return
	var s := minf(cap_h * 1.25, max_w / bb.size.x)
	var c := bb.get_center()
	var xf := _t * Transform3D(Basis(Vector3.UP, yaw), p) * Transform3D(Basis.from_scale(Vector3(s, s, minf(s, 0.5))), Vector3(-c.x * s, -c.y * s, 0.0))
	if _bounded and not _room.encloses(xf * bb):
		stats["out_of_bounds_dropped"] += 1
		return
	var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
	var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
	var lin := col.srgb_to_linear() * k
	lin.a = 1.0
	for i in idx:
		_b.tv.append(xf * v[i])
		_b.tn.append((xf.basis * nn[i]).normalized())
		_b.tc.append(lin)


func _commit(b: Batch) -> void:
	var root := Node3D.new()
	root.name = b.label
	root.transform = b.frame
	add_child(root)
	for g: String in b.groups:
		var items: Array = b.groups[g]
		var mesh: Mesh = _unit_box
		if g.ends_with("cyl"):
			mesh = _unit_cyl
		elif g.ends_with("ball"):
			mesh = _unit_ball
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
		stats["instances"] += items.size()
		var mmi := MultiMeshInstance3D.new()
		mmi.name = g
		mmi.multimesh = mm
		if g == "glass":
			mmi.material_override = _glass_mat
		elif g.begins_with("g"):
			mmi.material_override = _glow_mat
		else:
			mmi.material_override = b.paint
		_finish(mmi, b, root)
	if not b.tv.is_empty():
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = b.tv
		arr[Mesh.ARRAY_NORMAL] = b.tn
		arr[Mesh.ARRAY_COLOR] = b.tc
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		var mi := MeshInstance3D.new()
		mi.name = "lettering"
		mi.mesh = am
		mi.material_override = _glow_mat
		_finish(mi, b, root)


func _finish(gi: GeometryInstance3D, b: Batch, root: Node3D) -> void:
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi.visibility_range_end = b.cull
	gi.visibility_range_end_margin = minf(12.0, b.cull * 0.12)
	if b.cull <= INTERIOR_CULL:
		gi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	root.add_child(gi)


# =============================================================================
# STOREFRONT SIGNS, LIT WINDOWS & SIDEWALK PROPS
# =============================================================================

func _build_shop(shop: Dictionary) -> void:
	var n: Vector3 = shop["n"]
	var x: float = shop["x"]
	var z: float = shop["z"]
	# Never double-place flat plaques or walk-in suites over dedicated 3D V16 hero landmarks!
	var pt2 := Vector2(x, z)
	for hero_rect: Rect2 in HERO_EXCLUSION_RECTS:
		if hero_rect.grow(1.5).has_point(pt2):
			return
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var glb_path := String(spec.get("glb", ""))
		if glb_path == "" or not ResourceLoader.exists(glb_path):
			continue
		if spec.has("shell_cuts"):
			for r in spec["shell_cuts"]:
				if r is Rect2 and (r as Rect2).size.x > 0.0 and (r as Rect2).grow(1.8).has_point(pt2):
					return
		elif spec.has("shell_cut") and spec["shell_cut"] is Rect2:
			var r0: Rect2 = spec["shell_cut"]
			if r0.size.x > 0.0 and r0.grow(1.8).has_point(pt2):
				return
	var obb := _obb_at(Vector2(x - n.x * 1.5, z - n.z * 1.5), 0.35)
	if obb.is_empty():
		push_warning("BelmontDivisionInteriors: no building behind %s, skipped" % shop["name"])
		return
	var ground_y := _wd.sample_height(x, z)
	var frame := _facade_frame(x, z, n, ground_y)
	stats["businesses"] += 1

	var min_sign_y := float(shop["y"])
	if shop.has("suite"):
		var suite_key := String(shop["suite"])
		_build_suite(suite_key, frame, obb)
		if suite_info.has(suite_key):
			var si: Dictionary = suite_info[suite_key]
			var opening_top: float = (si["frame"] as Transform3D).origin.y + float(si["oh"])
			min_sign_y = maxf(min_sign_y, (opening_top - ground_y) + float(shop["h"]) * 0.5 + 0.10)

	_use_street(frame)
	var eave := float(obb[6]) - (0.6 if obb.size() == 7 else 0.0) - ground_y
	var stand_out := 0.47 if eave < min_sign_y + float(shop["h"]) * 0.5 + 0.10 else 0.0
	_build_sign(shop, min_sign_y, stand_out)
	if String(shop.get("goods", "")) != "":
		var sw_clr := road_clearance(Vector2(x, z))
		_build_window_display(String(shop["goods"]), sw_clr)
	_build_sidewalk(shop, frame)


func _build_sign(shop: Dictionary, sign_y: float, out: float) -> void:
	var w: float = shop["w"]
	var h: float = shop["h"]
	var c := Vector3(0.0, sign_y, 0.17 + out)
	var board: Color = shop["board"]
	var ink: Color = shop["ink"]
	var face := c.z + 0.155
	if out > 0.0:
		for e: float in [-0.4, 0.0, 0.4]:
			_box(Vector3(w * e, c.y - h * 0.5 + 0.06, out * 0.5 + 0.02), Vector3(0.05, 0.05, out + 0.04), BLACK, 0.0, 0.4, 0.5)
	_box(c, Vector3(w + 0.14, h + 0.12, 0.24), board.darkened(0.45), 0.0, 0.5)
	_box(c, Vector3(w, h, 0.30), board, 0.0, 0.55)
	if shop.has("accent"):
		_box(c + Vector3(-w * 0.38, 0.0, 0.004), Vector3(w * 0.24, h, 0.30), shop["accent"], 0.0, 0.5)
		var badge: String = String(shop.get("badge", ""))
		if badge != "":
			_text(badge, Vector3(-w * 0.38, c.y, face), h * 0.48, w * 0.20, ink, 0.55)
		_text(shop["name"], Vector3(w * 0.12, c.y, face), h * 0.60, w * 0.66, ink, 0.44)
	else:
		_text(shop["name"], Vector3(0.0, c.y, face), h * 0.64, w - 0.50, ink, 0.44)
	# Warm gooseneck fascia lamps
	var lamps := maxi(2, int(w / 2.4))
	for i in range(lamps):
		var lx := (float(i) + 0.5) / lamps * w - w * 0.5
		_box(Vector3(lx, c.y + h * 0.5 + 0.20, 0.34 + out), Vector3(0.03, 0.03, 0.55), BLACK, 0.0, 0.4, 0.6)
		_cyl(Vector3(lx, c.y + h * 0.5 + 0.15, 0.60 + out), 0.10, 0.09, BLACK, 0.4, 0.6)
		_gcyl(Vector3(lx, c.y + h * 0.5 + 0.10, 0.60 + out), 0.07, 0.02, WARM, 1.2)
	stats["signs"] += 1

	var neon: String = shop.get("neon", "")
	if neon != "":
		var bx := w * 0.5 + 0.28
		var by := maxf(sign_y, 2.92)
		var bz := 0.70 + out
		_box(Vector3(bx, by, bz), Vector3(0.10, 0.52, 1.18), BLACK, 0.0, 0.4, 0.3)
		_box(Vector3(bx - 0.10, by, 0.17 + out), Vector3(0.22, 0.08, 0.08), BLACK)
		var ncol: Color = ink if ink.s > 0.25 else Color(1.0, 0.24, 0.20)
		for s: float in [-1.0, 1.0]:
			_text(neon, Vector3(bx + s * 0.06, by, bz), 0.23, 1.02, ncol, 1.0, s * PI * 0.5)
			for e: float in [-0.22, 0.22]:
				_gbox(Vector3(bx + s * 0.06, by + e, bz), Vector3(0.02, 0.02, 1.08), ncol, 0.85)
		stats["neon_signs"] += 1


func _build_window_display(goods: String, sw_clr: float) -> void:
	# Flush depth on tighter sidewalks so displays never crowd the curb
	var d := 0.40 if sw_clr > 1.2 else 0.22
	var w := 2.4
	var cx := -1.8
	_box(Vector3(cx, 0.24, d * 0.5), Vector3(w, 0.48, d), WOOD, 1.0)
	_box(Vector3(cx, 2.14, d * 0.5), Vector3(w, 0.08, d), WOOD, 1.0)
	_box(Vector3(cx, 1.28, d * 0.35), Vector3(w - 0.10, 1.64, 0.02), Color(0.88, 0.82, 0.70))
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(cx + sx * (w * 0.5 - 0.03), 1.28, d * 0.5), Vector3(0.06, 1.64, d), WOOD, 1.0)
	_gbox(Vector3(cx, 2.08, d - 0.05), Vector3(w - 0.20, 0.025, 0.03), WARM, 1.15)
	for s in range(3):
		var y := 0.52 + 0.50 * s
		var sd := d * 0.42
		_box(Vector3(cx, y, d * 0.65), Vector3(w - 0.12, 0.025, sd), OAK, 1.0)
		var x := cx - w * 0.5 + 0.18
		while x < cx + w * 0.5 - 0.18:
			x += _display_item(goods, Vector3(x, y + 0.013, d * 0.65))
	_glass(Vector3(cx, 1.28, d - 0.01), Vector3(w - 0.10, 1.64, 0.012))
	stats["window_displays"] += 1


func _display_item(goods: String, p: Vector3) -> float:
	var c: Color = PROP_COLORS[_rng.randi() % PROP_COLORS.size()]
	match goods:
		"bottles":
			var h := _rng.randf_range(0.20, 0.28)
			_gcyl(p + Vector3(0, h * 0.5, 0), 0.032, h, c.lightened(0.22), 0.32)
			_cyl(p + Vector3(0, h + 0.035, 0), 0.012, 0.07, BLACK)
			return 0.13
		"pies":
			_cyl(p + Vector3(0, 0.02, 0), 0.11, 0.02, STEEL, 0.3, 0.8)
			_cyl(p + Vector3(0, 0.055, 0), 0.095, 0.05, Color(0.84, 0.58, 0.26), 0.6)
			_cyl(p + Vector3(0, 0.082, 0), 0.082, 0.012, Color(0.68, 0.16, 0.18) if _rng.randf() < 0.5 else Color(0.88, 0.68, 0.24), 0.4)
			return 0.27
		"produce":
			for k in range(3):
				_ball(p + Vector3((k - 1) * 0.06, 0.05, 0), Vector3(0.08, 0.08, 0.08),
					[Color(0.82, 0.14, 0.10), Color(0.94, 0.54, 0.08), Color(0.24, 0.62, 0.18)][(_rng.randi() + k) % 3], 0.45)
			return 0.24
		"cafe":
			_box(p + Vector3(0, 0.10, 0), Vector3(0.11, 0.20, 0.07), c.darkened(0.15), 0.0, 0.6)
			_gbox(p + Vector3(0, 0.12, 0.038), Vector3(0.08, 0.07, 0.005), CREAM, 0.35)
			return 0.17
		"games":
			_box(p + Vector3(0, 0.10, 0), Vector3(0.14, 0.19, 0.03), c, 0.0, 0.35)
			_gbox(p + Vector3(0, 0.11, 0.017), Vector3(0.10, 0.10, 0.004), c.lightened(0.45), 0.55)
			return 0.19
	_cyl(p + Vector3(0, 0.08, 0), 0.055, 0.16, c.lightened(0.18), 0.35)
	return 0.22


func _build_sidewalk(shop: Dictionary, frame: Transform3D) -> void:
	var has_suite := shop.has("suite")
	var suite_door := float(SUITES[String(shop["suite"])]["door"]) if has_suite and SUITES.has(String(shop["suite"])) else 999.0
	if shop.has("deck"):
		var length := 3.6
		var dep := 1.15
		var dx := float(shop["deck"])
		var c := frame * Vector3(dx, 0.0, 0.12 + dep * 0.5)
		var door_ok := (not has_suite) or absf(dx - suite_door) >= length * 0.5 + DOOR_W * 0.5 + 0.45
		if door_ok and _sidewalk_ok(c, Vector2(length * 0.5, dep * 0.5)):
			_build_deck(dx, length, dep)
			street_points.append([shop["name"] + " deck", c, Vector2(length * 0.5, dep * 0.5)])
			stats["decks"] += 1
		else:
			stats["street_props_skipped"] += 1
	if shop.get("heater", false):
		for hx: float in [3.5, -3.5, 4.4, -4.4, 2.7]:
			if has_suite and absf(hx - suite_door) < DOOR_W * 0.5 + 1.25:
				continue
			var hc := frame * Vector3(hx, 0.0, 0.72)
			if _sidewalk_ok(hc, Vector2(0.42, 0.42)):
				_build_heater(Vector3(hx, 0.16, 0.72))
				street_points.append([shop["name"] + " heater", hc, Vector2(0.42, 0.42)])
				stats["heaters"] += 1
				return
		stats["street_props_skipped"] += 1


func _build_heater(p: Vector3) -> void:
	_cyl(p + Vector3(0, 0.22, 0), 0.20, 0.44, STEEL, 0.3, 0.8)
	_cyl(p + Vector3(0, 1.05, 0), 0.035, 1.30, STEEL, 0.3, 0.8)
	_gcyl(p + Vector3(0, 1.80, 0), 0.10, 0.24, Color(1.0, 0.34, 0.06), 1.15)
	_cyl(p + Vector3(0, 1.95, 0), 0.38, 0.035, STEEL, 0.25, 0.9)
	_cyl(p + Vector3(0, 1.99, 0), 0.18, 0.05, STEEL, 0.25, 0.9)


func _build_deck(cx: float, length: float, dep: float) -> void:
	var zc := 0.12 + dep * 0.5
	_box(Vector3(cx, 0.16, zc), Vector3(length, 0.15, dep), Color(0.50, 0.34, 0.20), 4.0, 0.8)
	_box(Vector3(cx, 0.46, zc + dep * 0.5 - 0.10), Vector3(length, 0.44, 0.18), Color(0.40, 0.25, 0.13), 1.0, 0.8)
	for i in range(int(length / 0.26)):
		var px := cx - length * 0.5 + 0.16 + 0.26 * i
		_ball(Vector3(px, 0.76, zc + dep * 0.5 - 0.10), Vector3(0.26, _rng.randf_range(0.20, 0.34), 0.17), Color(0.16, 0.38, 0.14))
		if i % 2 == 0:
			_ball(Vector3(px, 0.90, zc + dep * 0.5 - 0.08), Vector3(0.08, 0.08, 0.08), Color(0.88, 0.26, 0.36))
	for s: float in [-1.0, 1.0]:
		_at(Vector3(cx + s * length * 0.25, 0.23, 0.50), 0.0, func() -> void:
			_table(0.28, 0.74, OAK)
			_stool(Vector3(-0.52, 0, 0), 0.46, BLACK)
			_stool(Vector3(0.52, 0, 0), 0.46, BLACK))


# =============================================================================
# 6 WALK-IN FURNISHED COMMERCIAL INTERIORS
# =============================================================================

func _build_suite(key: String, street: Transform3D, obb: Array) -> void:
	var s: Dictionary = SUITES[key]
	var w: float = s["w"]
	var d: float = s["d"]
	# Guarantee all four corners sit strictly inside the real building's rotated OBB footprint
	for _i in range(40):
		var ok := true
		for sx: float in [-1.0, 1.0]:
			for sz: float in [-0.2, -d]:
				var c := street * Vector3(sx * w * 0.5, 0.0, sz)
				var l := _to_obb(obb, Vector2(c.x, c.z))
				if absf(l.x) > float(obb[2]) * 0.5 - 0.12 or absf(l.y) > float(obb[3]) * 0.5 - 0.12:
					ok = false
		if ok:
			break
		w -= 0.1
		d -= 0.2

	# Floor clears the USGS DEM everywhere inside the suite so terrain never pokes through
	var fy := -INF
	for ix in range(5):
		for iz in range(7):
			var p := street * Vector3((ix / 4.0 - 0.5) * w, 0.0, -d * iz / 6.0)
			fy = maxf(fy, _wd.sample_height(p.x, p.z) + 0.15)
	var frame := street
	frame.origin.y = fy
	var h: float = float(s["ceil"]) - 0.06 - fy
	var ow := w - 0.70
	var oh := minf(h - 0.12, float(s.get("max_oh", 2.75)))
	var door := float(s["door"])

	# Dynamic entrance ramp connecting exterior sidewalk smoothly up to interior floor `fy`
	var door_world := street * Vector3(door, 0.0, 0.85)
	var front_y := _wd.sample_height(door_world.x, door_world.z)
	var ramp_drop := maxf(0.18, fy - front_y + 0.08)
	var avail_sw := maxf(1.05, road_clearance(Vector2(door_world.x - street.basis.z.x * 0.85, door_world.z - street.basis.z.z * 0.85)) - CURB_MARGIN)
	var ramp_len := clampf(ramp_drop / tan(deg_to_rad(15.0)), 1.15, minf(2.35, avail_sw))

	# Room architectural shell (visible at SIGN_CULL = 320 m so open windows never look hollow)
	_b = _new_batch("BDShell_" + key, frame, SIGN_CULL, _room_paint)
	_t = Transform3D.IDENTITY
	_bounded = false
	_door_x = door
	_solids = []
	var wall: Color = s["wall"]
	var wall_pat: float = float(s.get("wall_pat", 0.0))
	var ceil_col: Color = s.get("ceil_col", Color(0.82, 0.78, 0.70))
	var wainscot: Color = s.get("wainscot", WOOD.darkened(0.15))

	_box(Vector3(0, -0.05, -d * 0.5 - 0.02), Vector3(w, 0.10, d - 0.04), s["floor"], s["floor_pat"], 0.42 if float(s["floor_pat"]) != 5.0 else 0.92)
	_box(Vector3(0, h + 0.02, -d * 0.5 - 0.14), Vector3(w, 0.05, d - 0.28), ceil_col, 0.0, 0.92)
	_box(Vector3(0, h * 0.5, -d + 0.04), Vector3(w, h, 0.08), wall, wall_pat)
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(sx * (w * 0.5 - 0.04), h * 0.5, -d * 0.5 - 0.14), Vector3(0.08, h, d - 0.28), wall, wall_pat)
		_box(Vector3(sx * (w * 0.5 - 0.09), 0.48, -d * 0.5 - 0.16), Vector3(0.03, 0.96, d - 0.34), wainscot, 1.0)
		_box(Vector3(sx * (w * 0.5 + ow * 0.5) * 0.5, h * 0.5, -0.31), Vector3((w - ow) * 0.5, h, 0.06), wall, wall_pat)
	_box(Vector3(0, (h + oh) * 0.5, -0.31), Vector3(ow, h - oh, 0.06), wall, wall_pat)
	_build_storefront(ow, oh, door, ramp_len, ramp_drop)

	# Furnished MultiMesh interior (85 m fade per spec, strictly bounded inside room box!)
	_b = _new_batch("BDInterior_" + key, frame, INTERIOR_CULL, _room_paint)
	_room = AABB(Vector3(-w * 0.5 + 0.02, -0.002, -d + 0.02), Vector3(w - 0.04, h + 0.004, d - 0.34)).grow(0.001)
	_bounded = true
	match String(s["kind"]):
		"pub": _fill_horse_brass(w, d, h)
		"video": _fill_movie_madness(w, d, h)
		"biercafe": _fill_belmont_station(w, d, h)
		"market": _fill_hmart(w, d, h)
		"icecream": _fill_salt_straw(w, d, h)
		"diner": _fill_pine_state(w, d, h)
	_bounded = false
	_t = Transform3D.IDENTITY

	# Practical warm interior OmniLights (65-85m fade, shadowless for 60 FPS)
	var n_lights := 3 if d >= 16.5 else 2
	for i in range(n_lights):
		var col := Color(1.0, 0.86, 0.68) if key in ["salt_straw", "hmart"] else Color(1.0, 0.78, 0.50)
		var peak := 2.4 if key in ["salt_straw", "hmart"] else 1.85
		_add_light(frame * Vector3(0.0, h - 0.35, -d * (i + 0.5) / n_lights), peak, maxf(w, d / n_lights) * 0.70 + 1.8, col)
	if key == "horse_brass":
		# Extra warm hearth glow in front of the brick fireplace
		_add_light(frame * Vector3(0.0, 1.0, -d + 1.6), 3.4, 7.5, Color(1.0, 0.46, 0.12))

	# Interior ReflectionProbe prevents exterior sky-bleed inside all 6 Belmont/Division interiors!
	var probe := ReflectionProbe.new()
	probe.name = "InteriorProbe_" + key
	probe.transform = frame * Transform3D(Basis.IDENTITY, Vector3(0.0, h * 0.5, -d * 0.5))
	probe.size = Vector3(w + 0.4, h + 0.4, d + 0.4)
	probe.interior = true
	probe.ambient_mode = ReflectionProbe.AMBIENT_COLOR
	probe.ambient_color = Color(0.14, 0.10, 0.06) if key == "horse_brass" else Color(0.24, 0.20, 0.16)
	probe.ambient_color_energy = 0.28 if key == "horse_brass" else 0.36
	probe.intensity = 0.55
	probe.update_mode = ReflectionProbe.UPDATE_ONCE
	add_child(probe)

	suite_info[key] = {
		"frame": frame, "w": w, "d": d, "h": h, "ow": ow, "oh": oh,
		"door": door, "ramp_len": ramp_len, "ramp_drop": ramp_drop,
		"obb": obb, "solids": _solids,
	}
	stats["interiors"] += 1


func _add_light(p: Vector3, peak: float, radius: float, col: Color = Color(1.0, 0.80, 0.56)) -> void:
	var l := OmniLight3D.new()
	l.position = p
	l.light_color = col
	l.omni_range = radius
	l.shadow_enabled = false
	l.distance_fade_enabled = true
	l.distance_fade_begin = 65.0
	l.distance_fade_length = 20.0
	add_child(l)
	_lights.append(l)
	_light_peaks.append(peak)


func _build_storefront(ow: float, oh: float, door: float, ramp_len: float, ramp_drop: float) -> void:
	var metal := Color(0.07, 0.07, 0.08)
	var z := -0.14
	var dh := minf(2.14, oh - 0.12)
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(sx * (ow * 0.5 - 0.04), oh * 0.5, -0.17), Vector3(0.08, oh, 0.34), metal, 0.0, 0.4, 0.3)
		_box(Vector3(door + sx * (DOOR_W * 0.5 + 0.04), oh * 0.5, z), Vector3(0.08, oh, 0.12), metal, 0.0, 0.4, 0.3)
	_box(Vector3(0, oh - 0.05, -0.17), Vector3(ow, 0.10, 0.34), metal, 0.0, 0.4, 0.3)
	_box(Vector3(door, dh + 0.03, z), Vector3(DOOR_W, 0.06, 0.10), metal, 0.0, 0.4, 0.3)
	if oh - dh > 0.18:
		_glass(Vector3(door, (dh + 0.06 + oh - 0.10) * 0.5, z), Vector3(DOOR_W, oh - dh - 0.16, 0.015))
	for run: Vector2 in [
		Vector2(-ow * 0.5 + 0.08, door - DOOR_W * 0.5 - 0.08),
		Vector2(door + DOOR_W * 0.5 + 0.08, ow * 0.5 - 0.08),
	]:
		var rw := run.y - run.x
		if rw < 0.3:
			continue
		var mid := (run.x + run.y) * 0.5
		_box(Vector3(mid, 0.22, z), Vector3(rw, 0.44, 0.14), WOOD.darkened(0.30), 1.0)
		if oh > 2.40:
			_box(Vector3(mid, dh + 0.03, z), Vector3(rw, 0.05, 0.10), metal, 0.0, 0.4, 0.3)
		var panes := maxi(1, int(round(rw / 1.9)))
		for i in range(1, panes):
			_box(Vector3(run.x + rw * i / panes, oh * 0.5 + 0.20, z), Vector3(0.05, oh - 0.42, 0.10), metal, 0.0, 0.4, 0.3)
		_glass(Vector3(mid, (0.44 + oh - 0.10) * 0.5, z), Vector3(rw, oh - 0.54, 0.015))
		_solid(Vector3(mid, oh * 0.5, z), Vector3(maxf(0.10, rw - 0.04), oh, 0.14))
	# Open glass door leaf swung flush out of doorway path against the right glass panel
	var leaf_h := dh - 0.05
	_at(Vector3(door + DOOR_W * 0.5 + 0.02, 0.0, -0.22), deg_to_rad(86.0), func() -> void:
		_glass(Vector3(0.72, leaf_h * 0.5, 0.0), Vector3(1.26, leaf_h - 0.22, 0.02))
		for e: float in [0.05, 1.38]:
			_box(Vector3(e, leaf_h * 0.5, 0.0), Vector3(0.09, leaf_h, 0.05), metal, 0.0, 0.4, 0.3)
		for e: float in [0.07, leaf_h - 0.06]:
			_box(Vector3(0.72, e, 0.0), Vector3(1.36, 0.11, 0.05), metal, 0.0, 0.4, 0.3)
		_cyl(Vector3(1.26, 1.02, 0.06), 0.015, 0.46, BRASS, 0.3, 0.9))
	# Smooth concrete threshold ramp bridging interior floor flush down to sidewalk
	var r_in := 0.25
	var r_run := ramp_len + r_in
	var slope := atan2(ramp_drop, r_run)
	var diag := sqrt(r_run * r_run + ramp_drop * ramp_drop)
	var r_rot := Basis(Vector3.RIGHT, slope)
	var top_mid := Vector3(door, -ramp_drop * 0.5, 0.5 * (ramp_len - r_in))
	_box(top_mid - r_rot.y * 0.04, Vector3(DOOR_W + 0.24, 0.08, diag + 0.08), Color(0.54, 0.53, 0.50), 0.0, 0.88, 0.0, r_rot)


# =============================================================================
# SHARED FURNITURE PRIMITIVES
# =============================================================================

func _stool(p: Vector3, seat: float, col: Color, chrome: bool = true) -> void:
	var leg := STEEL if chrome else DARK_OAK
	_cyl(p + Vector3(0, 0.02, 0), 0.16, 0.03, leg, 0.3, 0.8 if chrome else 0.0)
	_cyl(p + Vector3(0, seat * 0.5, 0), 0.024, seat - 0.06, leg, 0.3, 0.8 if chrome else 0.0)
	_cyl(p + Vector3(0, seat, 0), 0.17, 0.075, col, 0.35)


func _table(r: float, h: float, col: Color, pat: float = 1.0) -> void:
	_cyl(Vector3(0, 0.02, 0), r * 0.55, 0.03, BLACK, 0.4, 0.5)
	_cyl(Vector3(0, h * 0.5, 0), 0.035, h - 0.06, BLACK, 0.4, 0.5)
	_cyl(Vector3(0, h, 0), r, 0.045, col, 0.25 if pat == 6.0 else 0.35)


func _chair(p: Vector3, yaw: float, col: Color) -> void:
	_at(p, yaw, func() -> void:
		_box(Vector3(0, 0.45, 0), Vector3(0.40, 0.04, 0.40), col, 1.0)
		_box(Vector3(0, 0.76, 0.19), Vector3(0.40, 0.32, 0.03), col, 1.0)
		for lx: float in [-0.17, 0.17]:
			_box(Vector3(lx, 0.22, -0.17), Vector3(0.035, 0.44, 0.035), col.darkened(0.28))
			_box(Vector3(lx, 0.45, 0.18), Vector3(0.035, 0.90, 0.035), col.darkened(0.28)))


func _pendant(p: Vector3, drop: float, shade_col: Color, lamp_r: float = 0.17, glow_k: float = 1.45) -> void:
	_cyl(p + Vector3(0, -drop * 0.5, 0), 0.008, drop, BLACK)
	_cyl(p + Vector3(0, -drop - 0.03, 0), 0.055, 0.06, BLACK, 0.4, 0.5)
	_cyl(p + Vector3(0, -drop - 0.09, 0), lamp_r, 0.09, shade_col, 0.35, 0.4)
	_gball(p + Vector3(0, -drop - 0.15, 0), Vector3(0.12, 0.12, 0.12), WARM, glow_k)


func _poster(p: Vector3, yaw: float, w: float, h: float) -> void:
	var a: Color = PROP_COLORS[_rng.randi() % PROP_COLORS.size()]
	var b: Color = PROP_COLORS[_rng.randi() % PROP_COLORS.size()].lightened(0.25)
	_at(p, yaw, func() -> void:
		_box(Vector3.ZERO, Vector3(w + 0.07, h + 0.07, 0.03), BLACK, 0.0, 0.3)
		_box(Vector3(0, 0, 0.012), Vector3(w, h, 0.02), a)
		_box(Vector3(0, -h * 0.35, 0.014), Vector3(w * 0.78, h * 0.11, 0.02), b)
		_cyl(Vector3(0, h * 0.10, 0.018), minf(w, h) * 0.30, 0.012, b, 0.6, 0.0, Basis(Vector3.RIGHT, PI * 0.5)))


func _booth(vinyl: Color, wood_col: Color, table_col: Color, chrome_trim: bool) -> void:
	for s: float in [-1.0, 1.0]:
		_box(Vector3(0, 0.22, s * 0.72), Vector3(1.22, 0.44, 0.46), wood_col, 1.0)
		_box(Vector3(0, 0.47, s * 0.70), Vector3(1.18, 0.10, 0.46), vinyl, 0.0, 0.28)
		_box(Vector3(0, 0.84, s * 0.90), Vector3(1.20, 0.70, 0.10), vinyl, 0.0, 0.28)
		for i in range(4):
			_box(Vector3((i - 1.5) * 0.29, 0.86, s * 0.842), Vector3(0.24, 0.58, 0.03), vinyl.lightened(0.08), 0.0, 0.28)
		_solid(Vector3(0, 0.56, s * 0.78), Vector3(1.22, 1.12, 0.44))
	_cyl(Vector3(0, 0.36, 0), 0.04, 0.72, STEEL if chrome_trim else DARK_OAK, 0.3, 0.8 if chrome_trim else 0.0)
	_box(Vector3(0, 0.75, 0), Vector3(1.12, 0.05, 0.64), table_col, 1.0 if not chrome_trim else 0.0, 0.22)
	if chrome_trim:
		_box(Vector3(0, 0.75, 0), Vector3(1.15, 0.032, 0.67), STEEL, 0.0, 0.2, 0.9)
	# Condiments (ketchup / mustard / honey / salt)
	_cyl(Vector3(-0.42, 0.85, 0.12), 0.024, 0.14, Color(0.80, 0.08, 0.06), 0.3)
	_cyl(Vector3(-0.42, 0.85, 0.00), 0.024, 0.14, Color(0.94, 0.76, 0.10), 0.3)
	_gcyl(Vector3(-0.34, 0.82, -0.10), 0.026, 0.08, WARM, 0.75)
	_solid(Vector3(0, 0.40, 0), Vector3(1.12, 0.80, 0.64))


# =============================================================================
# INTERIOR 1: HORSE BRASS PUB (4534 SE Belmont St)
# Dark-oak English pub bar w/ 16 brass tap handles & glowing back-bar bottle shelves,
# wooden pub booths, dartboard wall, warm brick fireplace & hanging tavern lamps!
# =============================================================================

func _fill_horse_brass(w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	# Exposed dark-oak ceiling beams
	for iz in range(5):
		var bz := -1.8 - iz * ((d - 3.6) / 4.0)
		_box(Vector3(0.0, h - 0.11, bz), Vector3(w - 0.22, 0.18, 0.22), DARK_OAK, 1.0, 0.65)

	# Classic Dark-Oak English Pub Bar along left wall (16 brass tap handles + glowing bottle shelves)
	_at(Vector3(-hw + 2.05, 0.0, -8.0), PI * 0.5, func() -> void:
		var blen := 10.4
		_box(Vector3(0, 0.54, 0), Vector3(blen, 1.08, 0.58), DARK_OAK, 1.0, 0.42)
		_box(Vector3(0, 1.11, 0.05), Vector3(blen + 0.12, 0.08, 0.76), MAHOGANY.lightened(0.10), 1.0, 0.14)
		_cyl(Vector3(0, 0.20, 0.44), 0.024, blen, BRASS, 0.22, 0.92, Basis(Vector3.BACK, PI * 0.5))
		var panels := 11
		for i in range(panels):
			var px := ((i + 0.5) / panels - 0.5) * blen
			_box(Vector3(px, 0.56, 0.30), Vector3(blen / panels - 0.16, 0.72, 0.024), DARK_OAK.lightened(0.09), 1.0, 0.45)
			_box(Vector3(px, 0.56, 0.315), Vector3(0.14, 0.14, 0.014), BRASS, 0.0, 0.28, 0.92)
		# 13 padded oxblood leather pub barstools
		for i in range(13):
			_stool(Vector3((i - 6.0) * 0.76, 0.0, 0.80), 0.76, PUB_OXBLOOD, false)
		# Two ornate brass 8-tap bridge towers = 16 BRASS TAP HANDLES!
		for tower_x: float in [-2.3, 2.3]:
			var tw := 8 * 0.15
			for e: float in [-1.0, 1.0]:
				_cyl(Vector3(tower_x + e * tw * 0.46, 1.32, -0.06), 0.04, 0.36, BRASS, 0.18, 0.95)
			_cyl(Vector3(tower_x, 1.50, -0.06), 0.052, tw + 0.16, BRASS, 0.18, 0.95, Basis(Vector3.BACK, PI * 0.5))
			_box(Vector3(tower_x, 1.16, 0.06), Vector3(tw + 0.20, 0.02, 0.18), STEEL, 0.0, 0.22, 0.92)
			for t in range(8):
				var tx := tower_x + (t - 3.5) * 0.15
				_cyl(Vector3(tx, 1.45, 0.02), 0.013, 0.11, BRASS, 0.20, 0.95)
				_cyl(Vector3(tx, 1.63, -0.02), 0.017, 0.22, BRASS, 0.18, 0.96)
				_ball(Vector3(tx, 1.76, -0.02), Vector3(0.05, 0.07, 0.04), PROP_COLORS[t % PROP_COLORS.size()], 0.3)
				stats["horse_brass_taps"] += 1
		# Poured English ale pints along the bar
		for i in range(9):
			_gcyl(Vector3(-4.2 + i * 1.05, 1.22, 0.20), 0.042, 0.15, Color(0.92, 0.54, 0.12), 0.30)
		# Back-bar dark-oak cabinetry, arched mirror, 3 glowing bottle shelves & canopy
		_box(Vector3(0, 0.46, -1.52), Vector3(blen, 0.92, 0.46), DARK_OAK, 1.0, 0.45)
		_box(Vector3(0, 1.68, -1.72), Vector3(blen, 1.48, 0.03), Color(0.28, 0.32, 0.34), 0.0, 0.08, 0.90)
		_box(Vector3(0, 2.52, -1.56), Vector3(blen, 0.22, 0.42), DARK_OAK, 1.0, 0.42)
		for sh in range(3):
			var y := 1.02 + sh * 0.46
			_gbox(Vector3(0, y - 0.024, -1.56), Vector3(blen - 0.12, 0.016, 0.28), Color(1.0, 0.68, 0.28), 0.68)
			_box(Vector3(0, y, -1.56), Vector3(blen - 0.06, 0.026, 0.30), DARK_OAK.lightened(0.12), 1.0)
			var bx := -blen * 0.5 + 0.16
			while bx < blen * 0.5 - 0.14:
				var bh := _rng.randf_range(0.20, 0.28)
				var bc := Color(0.88, 0.46, 0.12) if _rng.randf() < 0.55 else Color.from_hsv(_rng.randf(), 0.65, 0.85)
				_gcyl(Vector3(bx, y + 0.014 + bh * 0.5, -1.56), 0.034, bh, bc, 0.48)
				_cyl(Vector3(bx, y + bh + 0.045, -1.56), 0.012, 0.07, BLACK)
				bx += 0.115
		_solid(Vector3(0, 0.56, 0.0), Vector3(blen, 1.12, 0.72))
		_solid(Vector3(0, 1.25, -1.52), Vector3(blen, 2.50, 0.48)))
	_text("HORSE BRASS PUB  EST. 1976", Vector3(-hw + 0.48, 3.05, -8.0), 0.34, 7.2, Color(1.0, 0.78, 0.28), 0.95, PI * 0.5)

	# Warm Brick Fireplace & Hearth centered on the rear wall
	_at(Vector3(-0.2, 0.0, -d + 0.68), 0.0, func() -> void:
		# Full-height brick chimney breast
		_box(Vector3(0, h * 0.5, -0.18), Vector3(2.8, h - 0.06, 0.78), Color(0.56, 0.24, 0.16), 3.0, 0.86)
		# Raised stone hearth
		_box(Vector3(0, 0.12, 0.24), Vector3(3.1, 0.24, 0.76), Color(0.36, 0.34, 0.32), 0.0, 0.82)
		# Heavy dark-oak mantel & brass horse medallions
		_box(Vector3(0, 1.54, 0.24), Vector3(3.05, 0.14, 0.34), DARK_OAK, 1.0, 0.38)
		for mx: float in [-0.95, -0.48, 0.0, 0.48, 0.95]:
			_cyl(Vector3(mx, 1.98, 0.23), 0.11, 0.02, BRASS, 0.22, 0.94, Basis(Vector3.RIGHT, PI * 0.5))
		# Soot-dark firebox opening + stacked charred firewood logs + glowing red-orange ember bed!
		_box(Vector3(0, 0.82, 0.22), Vector3(1.56, 1.12, 0.06), Color(0.03, 0.025, 0.025), 0.0, 0.98)
		_box(Vector3(0, 1.46, 0.23), Vector3(1.66, 0.20, 0.04), Color(0.06, 0.05, 0.045), 0.0, 0.98)
		for lx: float in [-0.38, -0.10, 0.14, 0.36]:
			_cyl(Vector3(lx, 0.33, 0.28), 0.072, 0.52, Color(0.14, 0.07, 0.035), 0.92, 0.0, Basis(Vector3.BACK, PI * 0.5 + lx * 0.45))
		_gbox(Vector3(0.0, 0.29, 0.29), Vector3(1.24, 0.11, 0.26), Color(1.0, 0.26, 0.03), 2.4, Basis.IDENTITY, 2.0)
		_gbox(Vector3(-0.22, 0.36, 0.28), Vector3(0.55, 0.09, 0.16), Color(1.0, 0.46, 0.07), 2.1, Basis(Vector3.UP, 0.18), 2.0)
		_gbox(Vector3( 0.24, 0.35, 0.28), Vector3(0.48, 0.08, 0.15), Color(1.0, 0.42, 0.05), 2.0, Basis(Vector3.UP, -0.22), 2.0)
		_solid(Vector3(0, 1.4, 0.0), Vector3(3.0, 2.8, 1.0)))

	# Wooden English Pub Booths along the right wall (4 booths)
	for i in range(4):
		var bz := -2.4 - i * 2.55
		_at(Vector3(hw - 0.88, 0.0, bz), PI, func() -> void: _booth(PUB_OXBLOOD, DARK_OAK, OAK, false))
		_poster(Vector3(hw - 0.12, 1.95, bz), -PI * 0.5, 0.72, 0.92)

	# Dartboard Wall along rear-right wall beside the fireplace (2 dartboards + scoreboards + lamp!)
	for di in range(2):
		var dz := -d + 1.9 + di * 1.95
		_at(Vector3(hw - 0.14, 1.73, dz), -PI * 0.5, func() -> void:
			_box(Vector3(0, 0, -0.01), Vector3(0.92, 1.04, 0.04), DARK_OAK, 1.0, 0.5)
			var lay := Basis(Vector3.RIGHT, PI * 0.5)
			_cyl(Vector3(0, 0, 0.025), 0.24, 0.03, BLACK, 0.85, 0.0, lay)
			_cyl(Vector3(0, 0, 0.032), 0.18, 0.024, CREAM, 0.85, 0.0, lay)
			_cyl(Vector3(0, 0, 0.038), 0.12, 0.020, Color(0.10, 0.44, 0.16), 0.85, 0.0, lay)
			_cyl(Vector3(0, 0, 0.043), 0.05, 0.016, Color(0.84, 0.10, 0.10), 0.85, 0.0, lay)
			# Brass darts stuck in board + chalkboard scoreboard below
			for k in range(3):
				_cyl(Vector3(-0.04 + k * 0.04, 0.02 - k * 0.03, 0.09), 0.006, 0.11, BRASS, 0.2, 0.9, lay)
			_box(Vector3(0.62, 0.0, 0.01), Vector3(0.32, 0.64, 0.025), Color(0.06, 0.09, 0.07), 0.0, 0.95)
			_gbox(Vector3(0, 0.56, 0.14), Vector3(0.50, 0.03, 0.06), WARM, 1.15))

	# Cozy authentic English pub floor seating (two warm staggered rows of dark-oak tavern tables!)
	for tz: float in [-3.4, -6.2, -9.0, -11.8]:
		_at(Vector3(1.75, 0.0, tz), 0.0, func() -> void:
			_table(0.46, 0.76, OAK)
			_chair(Vector3(0, 0, 0.66), 0.0, DARK_OAK)
			_chair(Vector3(0, 0, -0.66), PI, DARK_OAK)
			_gcyl(Vector3(0.14, 0.84, 0.08), 0.04, 0.14, Color(0.92, 0.56, 0.12), 0.30)
			_gcyl(Vector3(-0.12, 0.81, -0.06), 0.026, 0.07, WARM, 0.85)
			_solid(Vector3(0, 0.40, 0), Vector3(0.90, 0.80, 0.90)))
	for tz2: float in [-4.8, -7.8, -10.8]:
		_at(Vector3(-0.65, 0.0, tz2), 0.35, func() -> void:
			_table(0.44, 0.76, OAK)
			_chair(Vector3(0, 0, 0.64), 0.0, DARK_OAK)
			_chair(Vector3(0, 0, -0.64), PI, DARK_OAK)
			_gcyl(Vector3(0.10, 0.84, 0.06), 0.038, 0.13, Color(0.88, 0.52, 0.10), 0.30)
			_solid(Vector3(0, 0.40, 0), Vector3(0.86, 0.80, 0.86)))

	# Hanging brass & amber-glass English tavern lamps
	var drop := clampf(h - 2.48, 0.22, 1.25)
	for ix in range(3):
		for iz in range(4):
			var lx := -hw + 2.4 + ix * ((w - 4.8) / 2.0)
			var lz := -2.2 - iz * ((d - 4.4) / 3.0)
			_pendant(Vector3(lx, h - 0.05, lz), drop, Color(0.14, 0.36, 0.18), 0.19, 1.55)


# =============================================================================
# INTERIOR 2: MOVIE MADNESS (4320 SE Belmont St)
# 36 DVD/VHS rental shelf racks (30+!), glowing neon film-strip sign,
# front checkout counter & 4 glass museum display cases with colorful movie props!
# =============================================================================

func _video_rack(length: float, rack_h: float, double_sided: bool, genre: String) -> void:
	var dep := 0.52 if double_sided else 0.28
	_box(Vector3(0, rack_h * 0.5, 0), Vector3(length, rack_h, 0.03), Color(0.10, 0.09, 0.12), 0.0, 0.65)
	for e: float in [-1.0, 1.0]:
		_box(Vector3(e * (length * 0.5 - 0.02), rack_h * 0.5, 0), Vector3(0.04, rack_h, dep), Color(0.14, 0.12, 0.16), 0.0, 0.6)
	# Yellow & red indie video-store genre header strip on top
	_box(Vector3(0, rack_h + 0.07, 0), Vector3(length, 0.14, 0.05), Color(0.95, 0.80, 0.14), 0.0, 0.4)
	if genre != "":
		_text(genre, Vector3(0, rack_h + 0.07, 0.035), 0.085, length - 0.2, Color(0.76, 0.06, 0.10), 0.35)
		if double_sided:
			_text(genre, Vector3(0, rack_h + 0.07, -0.035), 0.085, length - 0.2, Color(0.76, 0.06, 0.10), 0.35, PI)
	var sides: Array[float] = []
	if double_sided:
		sides = [-1.0, 1.0]
	else:
		sides = [1.0]
	for sh in range(5):
		var sy := 0.20 + sh * ((rack_h - 0.34) / 4.0)
		_box(Vector3(0, sy, 0), Vector3(length - 0.06, 0.024, dep), Color(0.16, 0.14, 0.18), 0.0, 0.6)
		for sd: float in sides:
			var x := -length * 0.5 + 0.10
			while x < length * 0.5 - 0.10:
				var col: Color = PROP_COLORS[_rng.randi() % PROP_COLORS.size()]
				if _rng.randf() < 0.22:
					# Face-out featured VHS/DVD cover art!
					_box(Vector3(x + 0.07, sy + 0.115, sd * (dep * 0.30)), Vector3(0.135, 0.20, 0.024), col, 0.0, 0.35)
					_gbox(Vector3(x + 0.07, sy + 0.125, sd * (dep * 0.30 + 0.015)), Vector3(0.10, 0.09, 0.004), col.lightened(0.45), 0.35)
					x += 0.165
				else:
					# Spine-out rental cases packed tightly
					_box(Vector3(x + 0.018, sy + 0.11, sd * (dep * 0.28)), Vector3(0.026, 0.195, 0.135), col, 0.0, 0.42)
					x += 0.044
	_solid(Vector3(0, rack_h * 0.5, 0), Vector3(length, rack_h, dep))
	stats["movie_madness_racks"] += 1


func _museum_case(p: Vector3, prop_style: int, label: String) -> void:
	_at(p, 0.0, func() -> void:
		# Matte black museum pedestal + brass trim + lit glass showcase
		_box(Vector3(0, 0.42, 0), Vector3(1.16, 0.84, 0.82), Color(0.08, 0.08, 0.10), 0.0, 0.45)
		_box(Vector3(0, 0.85, 0), Vector3(1.18, 0.03, 0.84), BRASS, 0.0, 0.28, 0.90)
		_box(Vector3(0, 1.88, 0), Vector3(1.18, 0.06, 0.84), Color(0.08, 0.08, 0.10), 0.0, 0.45)
		_gbox(Vector3(0, 1.84, 0), Vector3(1.06, 0.02, 0.72), WARM, 1.25)
		for sx: float in [-0.56, 0.56]:
			for sz: float in [-0.39, 0.39]:
				_box(Vector3(sx, 1.36, sz), Vector3(0.03, 1.00, 0.03), BLACK, 0.0, 0.35, 0.5)
		for sz: float in [-0.40, 0.40]:
			_glass(Vector3(0, 1.36, sz), Vector3(1.10, 0.98, 0.014))
		for sx: float in [-0.57, 0.57]:
			_glass(Vector3(sx, 1.36, 0), Vector3(0.014, 0.98, 0.78))
		# Brass placard on front of pedestal
		_box(Vector3(0, 0.66, 0.42), Vector3(0.66, 0.16, 0.018), BRASS, 0.0, 0.28, 0.90)
		_text(label, Vector3(0, 0.66, 0.44), 0.065, 0.58, BLACK, 0.2)
		# Colorful stylized Hollywood museum prop inside the glass case!
		match prop_style:
			0: # Golden costume dress bust + feathered hat (Sound of Music / Hollywood classic)
				_cyl(Vector3(0, 1.05, 0), 0.16, 0.36, Color(0.84, 0.12, 0.22), 0.55)
				_ball(Vector3(0, 1.32, 0), Vector3(0.32, 0.42, 0.22), Color(0.92, 0.70, 0.18), 0.35)
				_cyl(Vector3(0, 1.58, 0), 0.22, 0.04, Color(0.14, 0.36, 0.72), 0.5)
				_ball(Vector3(0, 1.66, 0), Vector3(0.18, 0.14, 0.18), Color(0.95, 0.85, 0.24), 0.4)
			1: # Glowing Sci-Fi Alien Egg + Emerald Crystal Helmet
				_ball(Vector3(-0.22, 1.18, 0), Vector3(0.32, 0.52, 0.32), Color(0.18, 0.48, 0.24), 0.4)
				_gball(Vector3(-0.22, 1.42, 0), Vector3(0.16, 0.12, 0.16), Color(0.24, 1.0, 0.42), 1.2)
				_ball(Vector3(0.24, 1.18, 0), Vector3(0.30, 0.34, 0.30), Color(0.12, 0.56, 0.86), 0.2)
				_gbox(Vector3(0.24, 1.20, 0.14), Vector3(0.20, 0.09, 0.03), Color(0.20, 0.92, 1.0), 1.3)
			2: # Vintage 35mm Cinema Camera + Director's Clapboard
				_box(Vector3(-0.18, 1.22, 0), Vector3(0.36, 0.24, 0.22), Color(0.14, 0.14, 0.16), 0.0, 0.3, 0.6)
				_cyl(Vector3(-0.26, 1.44, 0), 0.11, 0.06, STEEL, 0.25, 0.9, Basis(Vector3.RIGHT, PI * 0.5))
				_cyl(Vector3(-0.08, 1.44, 0), 0.11, 0.06, STEEL, 0.25, 0.9, Basis(Vector3.RIGHT, PI * 0.5))
				_cyl(Vector3(0.06, 1.22, 0), 0.06, 0.14, BRASS, 0.25, 0.9, Basis(Vector3.BACK, PI * 0.5))
				_box(Vector3(0.32, 1.10, 0.08), Vector3(0.28, 0.24, 0.024), BLACK, 0.0, 0.5)
				_box(Vector3(0.32, 1.24, 0.08), Vector3(0.28, 0.05, 0.026), CREAM, 0.0, 0.4)
			3: # Golden Trophy Statue + Ruby Laser Sword + Vintage Mask
				_cyl(Vector3(-0.24, 1.20, 0), 0.08, 0.54, BRASS, 0.16, 0.98)
				_ball(Vector3(-0.24, 1.54, 0), Vector3(0.14, 0.18, 0.14), BRASS, 0.16)
				_gcyl(Vector3(0.12, 1.28, 0), 0.022, 0.72, Color(1.0, 0.16, 0.24), 1.6, Basis(Vector3.BACK, 0.28))
				_ball(Vector3(0.34, 1.14, 0), Vector3(0.22, 0.28, 0.14), Color(0.92, 0.34, 0.14), 0.35)
		_solid(Vector3(0, 0.95, 0), Vector3(1.18, 1.90, 0.84)))


func _fill_movie_madness(w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var rh := minf(1.80, h - 0.50)

	# 4 Illuminated Glass Museum Prop Display Cases in the front gallery!
	_museum_case(Vector3(-4.2, 0.0, -2.2), 0, "CLASSIC COSTUME")
	_museum_case(Vector3(-2.3, 0.0, -2.2), 1, "SCI-FI ARCHIVE")
	_museum_case(Vector3(-4.2, 0.0, -4.4), 2, "35MM CAMERA")
	_museum_case(Vector3(-2.3, 0.0, -4.4), 3, "HOLLYWOOD PROPS")

	# Front Checkout Counter (right of doorway, clear walkway from door at x=0!)
	_at(Vector3(3.6, 0.0, -2.8), 0.0, func() -> void:
		_box(Vector3(0, 0.48, 0), Vector3(3.6, 0.96, 0.72), Color(0.16, 0.12, 0.18), 0.0, 0.45)
		_box(Vector3(0, 0.99, 0), Vector3(3.7, 0.06, 0.80), Color(0.88, 0.14, 0.16), 0.0, 0.25)
		# Dual retro POS / VHS rental terminals + yellow "RETURN DROP" slot
		for mx: float in [-0.9, 0.9]:
			_box(Vector3(mx, 1.18, -0.08), Vector3(0.36, 0.30, 0.28), Color(0.84, 0.82, 0.74), 0.0, 0.4)
			_gbox(Vector3(mx, 1.20, 0.07), Vector3(0.28, 0.21, 0.01), Color(0.32, 0.82, 1.0), 0.75)
		_box(Vector3(0.0, 1.06, 0.16), Vector3(0.60, 0.08, 0.22), Color(0.96, 0.80, 0.14), 0.0, 0.4)
		for k in range(6):
			_box(Vector3(-1.45, 1.04 + k * 0.032, 0.12), Vector3(0.16, 0.028, 0.22), PROP_COLORS[k % PROP_COLORS.size()])
		_solid(Vector3(0, 0.52, 0), Vector3(3.6, 1.04, 0.78)))

	# 36 DVD/VHS Rental Shelf Racks!
	# 1. Six aisle rows x 3 double-sided racks = 18 center aisle racks (leaving 1.45m wide center + side aisles!)
	var genres: Array[String] = [
		"NEW RELEASES", "STAFF PICKS", "HORROR", "SCI-FI", "CULT CLASSICS", "FILM NOIR",
		"FOREIGN", "DOCUMENTARY", "ANIME", "COMEDY", "INDIE DRAMA", "PORTLAND FILM",
		"ACTION", "MUSICALS", "WESTERN", "THRILLER", "SILENT ERA", "CRITERION",
	]
	var gi := 0
	for iz in range(6):
		var rz := -6.2 - iz * 1.95
		for rx: float in [-3.9, 0.0, 3.9]:
			var gname := genres[gi % genres.size()]
			gi += 1
			_at(Vector3(rx, 0.0, rz), 0.0, func() -> void: _video_rack(2.45, rh, true, gname))

	# 2. Left & Right perimeter wall racks (6 per side = 12 racks!)
	for side: float in [-1.0, 1.0]:
		for i in range(6):
			var rz := -6.0 - i * 2.0
			_at(Vector3(side * (hw - 0.26), 0.0, rz), -side * PI * 0.5, func() -> void: _video_rack(1.80, rh, false, ""))

	# 3. Rear wall racks (6 racks spanning back wall = 36 total racks!)
	for i in range(6):
		var rx := -hw + 1.30 + i * ((w - 2.60) / 5.0)
		_at(Vector3(rx, 0.0, -d + 0.26), 0.0, func() -> void: _video_rack(1.85, rh, false, ""))

	# Glowing Neon Film-Strip Sign spanning the rear wall above the racks!
	var fy_sign := minf(h - 0.26, rh + 0.36)
	_box(Vector3(0.0, fy_sign, -d + 0.14), Vector3(9.4, 0.44, 0.06), BLACK, 0.0, 0.3)
	for sy: float in [-0.19, 0.19]:
		_gbox(Vector3(0.0, fy_sign + sy, -d + 0.18), Vector3(9.2, 0.025, 0.025), Color(0.18, 0.86, 1.0), 1.35)
		for sp in range(22):
			var sx := -4.4 + sp * 0.42
			_gbox(Vector3(sx, fy_sign + sy * 0.72, -d + 0.18), Vector3(0.12, 0.045, 0.02), Color(1.0, 0.82, 0.16), 1.1)
	_text("MOVIE MADNESS  *  80,000+ TITLES", Vector3(0.0, fy_sign, -d + 0.20), 0.24, 8.4, Color(1.0, 0.28, 0.46), 1.15)

	# Framed classic movie posters along the front side walls
	for i in range(2):
		_poster(Vector3(hw - 0.12, 1.55, -1.6 - i * 1.9), -PI * 0.5, 0.72, 1.04)
		_poster(Vector3(-hw + 0.12, 1.55, -1.6 - i * 1.9), PI * 0.5, 0.72, 1.04)

	# Overhead fluorescent / track light bars (tight to low 2.49m ceiling!)
	for ix in range(3):
		for iz in range(5):
			var lx := -hw + 2.2 + ix * ((w - 4.4) / 2.0)
			var lz := -2.2 - iz * ((d - 4.4) / 4.0)
			_box(Vector3(lx, h - 0.04, lz), Vector3(1.5, 0.04, 0.16), Color(0.22, 0.22, 0.24), 0.0, 0.4)
			_gbox(Vector3(lx, h - 0.07, lz), Vector3(1.42, 0.02, 0.12), Color(1.0, 0.94, 0.84), 1.25)


# =============================================================================
# INTERIOR 3: BELMONT STATION BIERCAFE & BOTTLE SHOP (4500 SE Stark St)
# Rows of glass-door illuminated craft beer coolers lining the walls,
# central tasting bar w/ 12 taps & stools + hanging chalkboard taplist!
# =============================================================================

func _beer_cooler(width: float, cooler_h: float, count_stat: String = "belmont_station_coolers") -> void:
	# Commercial 2-door glass-front illuminated craft beer cooler facing local +Z (open front, back at z=-0.62)
	var shell_col := Color(0.10, 0.11, 0.13)
	# Open-front 5-panel cabinet shell (back, top, bottom kickplate, left & right sides)
	_box(Vector3(0, cooler_h * 0.5, -0.59), Vector3(width, cooler_h, 0.06), shell_col, 0.0, 0.35, 0.55)
	_box(Vector3(0, cooler_h * 0.5, -0.55), Vector3(width - 0.10, cooler_h - 0.22, 0.02), Color(0.90, 0.93, 0.96), 0.0, 0.28)
	_box(Vector3(0, 0.08, -0.31), Vector3(width, 0.16, 0.60), shell_col, 0.0, 0.35, 0.55)
	_box(Vector3(0, cooler_h - 0.06, -0.31), Vector3(width, 0.12, 0.60), shell_col, 0.0, 0.35, 0.55)
	for sx: float in [-width * 0.5 + 0.03, width * 0.5 - 0.03]:
		_box(Vector3(sx, cooler_h * 0.5, -0.31), Vector3(0.06, cooler_h, 0.60), shell_col, 0.0, 0.35, 0.55)
	# Bright cool-white vertical interior cooler LEDs
	for sx: float in [-width * 0.45, 0.0, width * 0.45]:
		_gbox(Vector3(sx, cooler_h * 0.5, -0.06), Vector3(0.024, cooler_h - 0.28, 0.024), COOL_LED, 1.45)
	_gbox(Vector3(0, cooler_h - 0.14, -0.10), Vector3(width - 0.14, 0.026, 0.05), COOL_LED, 1.35)
	# 5 shelves packed with colorful craft beer cans, bomber bottles & 6-packs!
	for sh in range(5):
		var sy := 0.24 + sh * ((cooler_h - 0.46) / 4.5)
		_box(Vector3(0, sy, -0.30), Vector3(width - 0.12, 0.022, 0.50), STEEL, 0.0, 0.3, 0.8)
		var x := -width * 0.5 + 0.14
		while x < width * 0.5 - 0.12:
			var col: Color = PROP_COLORS[_rng.randi() % PROP_COLORS.size()]
			if sh < 2:
				# Craft bomber bottles (22oz amber/green/stout bottles)
				_gcyl(Vector3(x, sy + 0.14, -0.22), 0.036, 0.25, col, 0.32)
				_cyl(Vector3(x, sy + 0.29, -0.22), 0.013, 0.06, BLACK)
				x += 0.105
			else:
				# Colorful craft IPA / Pilsner / Sour cans & 4-packs
				_gcyl(Vector3(x, sy + 0.09, -0.20), 0.034, 0.15, col.lightened(0.18), 0.36)
				_cyl(Vector3(x, sy + 0.168, -0.20), 0.032, 0.008, STEEL, 0.2, 0.9)
				x += 0.088
	# Twin glass doors + silver handles + black mullion frame
	for sx: float in [-width * 0.25, width * 0.25]:
		_glass(Vector3(sx, cooler_h * 0.5, 0.0), Vector3(width * 0.46, cooler_h - 0.22, 0.018))
	for sx: float in [-width * 0.49, 0.0, width * 0.49]:
		_box(Vector3(sx, cooler_h * 0.5, 0.0), Vector3(0.05, cooler_h, 0.05), BLACK, 0.0, 0.35, 0.6)
	for sx: float in [-0.07, 0.07]:
		_cyl(Vector3(sx, cooler_h * 0.5, 0.045), 0.012, 0.58, STEEL, 0.2, 0.95)
	_solid(Vector3(0, cooler_h * 0.5, -0.32), Vector3(width, cooler_h, 0.66))
	if count_stat != "":
		stats[count_stat] = int(stats.get(count_stat, 0)) + 1


func _fill_belmont_station(w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var ch := minf(2.18, h - 0.38)

	# 1. 6 Glass-Door Illuminated Craft Beer Coolers lining the ENTIRE left wall!
	for i in range(6):
		var cz := -2.2 - i * 2.40
		_at(Vector3(-hw + 0.72, 0.0, cz), PI * 0.5, func() -> void: _beer_cooler(2.26, ch, "belmont_station_coolers"))

	# 2. 4 Glass-Door Illuminated Craft Beer Coolers lining the rear wall! (10 coolers = 20 glass doors!)
	for i in range(4):
		var cx := -hw + 2.15 + i * 2.38
		_at(Vector3(cx, 0.0, -d + 0.72), 0.0, func() -> void: _beer_cooler(2.24, ch, "belmont_station_coolers"))

	# 3. Central Tasting Bar with 12 Draft Taps, Flight Paddles & 8 Stools!
	_at(Vector3(1.55, 0.0, -8.8), -PI * 0.5, func() -> void:
		var blen := 6.0
		_box(Vector3(0, 0.52, 0), Vector3(blen, 1.04, 0.66), OAK, 1.0, 0.42)
		_box(Vector3(0, 0.52, 0.34), Vector3(blen - 0.16, 0.78, 0.025), STEEL.darkened(0.20), 0.0, 0.45, 0.72)
		_box(Vector3(0, 1.07, 0.05), Vector3(blen + 0.14, 0.07, 0.84), OAK.lightened(0.10), 1.0, 0.15)
		_cyl(Vector3(0, 0.20, 0.46), 0.022, blen, STEEL, 0.25, 0.9, Basis(Vector3.BACK, PI * 0.5))
		# 8 padded barstools facing the tasting bar
		for i in range(8):
			_stool(Vector3((i - 3.5) * 0.72, 0.0, 0.80), 0.74, DARK_OAK, true)
		# 12-tap copper/brass draft bridge
		var tw := 12 * 0.12
		for e: float in [-1.0, 1.0]:
			_cyl(Vector3(e * tw * 0.46, 1.28, -0.05), 0.036, 0.34, BRASS, 0.20, 0.95)
		_cyl(Vector3(0, 1.46, -0.05), 0.048, tw + 0.16, BRASS, 0.20, 0.95, Basis(Vector3.BACK, PI * 0.5))
		for t in range(12):
			var tx := (t - 5.5) * 0.12
			_cyl(Vector3(tx, 1.42, 0.02), 0.011, 0.09, STEEL, 0.2, 0.95)
			_box(Vector3(tx, 1.60, -0.02), Vector3(0.036, 0.20, 0.032), PROP_COLORS[t % PROP_COLORS.size()])
		# Wooden tasting flight paddles with 4 colorful craft-beer tasters!
		for fx: float in [-2.1, -0.7, 1.1, 2.2]:
			_box(Vector3(fx, 1.12, 0.22), Vector3(0.42, 0.02, 0.12), OAK, 1.0)
			for g in range(4):
				var gc: Color = [Color(0.96, 0.80, 0.20), Color(0.88, 0.46, 0.10), Color(0.18, 0.08, 0.05), Color(0.84, 0.18, 0.24)][g]
				_gcyl(Vector3(fx - 0.14 + g * 0.095, 1.175, 0.22), 0.026, 0.09, gc, 0.38)
		_solid(Vector3(0, 0.55, 0.0), Vector3(blen, 1.10, 0.84)))

	# 4. Hanging Chalkboard Taplist suspended above the tasting bar & right wall!
	var tap_y := minf(h - 0.58, 2.20)
	_at(Vector3(1.55, tap_y, -8.8), -PI * 0.5, func() -> void:
		var rod_h := maxf(0.04, (h - 0.02) - (tap_y + 0.48))
		for sx: float in [-1.4, 1.4]:
			_cyl(Vector3(sx, 0.48 + rod_h * 0.5, 0.0), 0.012, rod_h, BLACK)
		_box(Vector3(0, 0, 0), Vector3(3.6, 0.96, 0.07), OAK, 1.0, 0.5)
		_box(Vector3(0, 0, 0.015), Vector3(3.44, 0.82, 0.06), Color(0.06, 0.08, 0.07), 0.0, 0.95)
		_text("BELMONT STATION TAPLIST\n1. PFRIEM IPA   2. BREAKSIDE\n3. BONEYARD RPM  4. WAYFINDER\n5. FORT GEORGE   6. BLOCK 15",
			Vector3(0, 0, 0.06), 0.105, 3.0, Color(0.98, 0.95, 0.84), 0.45)
		_gbox(Vector3(0, 0.50, 0.16), Vector3(2.8, 0.025, 0.04), WARM, 1.25))

	# 5. Bottle-Shop Wooden Display Rack + Checkout Desk + Biercafe Tasting Tables on right
	_at(Vector3(hw - 1.65, 0.0, -2.5), 0.0, func() -> void:
		_box(Vector3(0, 0.48, 0), Vector3(2.4, 0.96, 0.64), WOOD, 1.0)
		_box(Vector3(0, 0.98, 0), Vector3(2.48, 0.05, 0.72), OAK, 1.0, 0.25)
		_box(Vector3(0.4, 1.18, 0), Vector3(0.32, 0.26, 0.05), BLACK, 0.0, 0.2)
		_gbox(Vector3(0.4, 1.18, 0.03), Vector3(0.28, 0.20, 0.01), Color(0.45, 0.75, 0.95), 0.65)
		_solid(Vector3(0, 0.50, 0), Vector3(2.4, 1.0, 0.70)))
	for tz: float in [-4.8, -13.2]:
		_at(Vector3(hw - 1.55, 0.0, tz), 0.0, func() -> void:
			_box(Vector3(0, 0.75, 0), Vector3(1.40, 0.06, 0.84), OAK, 1.0, 0.32)
			for lx: float in [-0.58, 0.58]:
				for lz: float in [-0.32, 0.32]:
					_box(Vector3(lx, 0.37, lz), Vector3(0.06, 0.74, 0.06), BLACK, 0.0, 0.4, 0.6)
			_chair(Vector3(0, 0, 0.64), 0.0, WOOD)
			_chair(Vector3(0, 0, -0.64), PI, WOOD)
			_gcyl(Vector3(0.24, 0.85, 0.08), 0.04, 0.14, Color(0.95, 0.62, 0.12), 0.32)
			_solid(Vector3(0, 0.40, 0), Vector3(1.40, 0.80, 0.84)))

	_text("1,200+ CRAFT BEERS", Vector3(hw - 0.14, minf(h - 0.34, 2.38), -8.8), 0.26, 4.4, Color(1.0, 0.72, 0.18), 1.0, -PI * 0.5)
	var drop := clampf(h - 2.38, 0.12, 0.65)
	for ix in range(2):
		for iz in range(4):
			_pendant(Vector3(-hw + 2.8 + ix * (w - 5.6), h - 0.04, -2.4 - iz * ((d - 4.8) / 3.0)), drop, Color(0.14, 0.14, 0.16), 0.18, 1.45)


# =============================================================================
# INTERIOR 4: H MART (3301 SE Belmont St)
# Asian grocery produce islands, illuminated bakery & deli display case,
# sake/soju & Oregon wine racks & 3 illuminated checkout lanes!
# =============================================================================

func _produce_island(p: Vector3, style: int) -> void:
	_at(p, 0.0, func() -> void:
		_box(Vector3(0, 0.40, 0), Vector3(2.30, 0.80, 1.32), WOOD, 1.0, 0.65)
		_box(Vector3(0, 0.82, 0), Vector3(2.40, 0.06, 1.42), OAK, 1.0, 0.45)
		# Elevated center tier + colorful piles of fresh Asian market produce
		_box(Vector3(0, 0.96, 0), Vector3(1.80, 0.24, 0.64), WOOD.darkened(0.10), 1.0)
		var palettes := [
			[Color(0.84, 0.12, 0.10), Color(0.32, 0.68, 0.16), Color(0.96, 0.54, 0.06)], # Apples, Bok Choy & Citrus
			[Color(0.18, 0.52, 0.16), Color(0.92, 0.78, 0.10), Color(0.76, 0.16, 0.22)], # Greens, Asian Pears & Tomatoes
			[Color(0.42, 0.14, 0.46), Color(0.92, 0.44, 0.12), Color(0.26, 0.60, 0.22)], # Eggplant, Persimmons & Peppers
			[Color(0.88, 0.24, 0.36), Color(0.94, 0.74, 0.22), Color(0.22, 0.56, 0.32)], # Dragonfruit, Mango & Melons
		]
		var pal: Array = palettes[style % palettes.size()]
		for ix in range(9):
			var px := -0.96 + ix * 0.24
			var col: Color = pal[ix / 3]
			for sz: float in [-0.46, 0.46]:
				_ball(Vector3(px, 0.92, sz), Vector3(0.20, 0.14, 0.22), col, 0.45)
			if ix >= 1 and ix <= 7:
				_ball(Vector3(px, 1.14, 0.0), Vector3(0.22, 0.16, 0.30), pal[(ix + 1) % 3], 0.45)
		# Chalkboard fresh-produce price placard
		_cyl(Vector3(0, 1.38, 0), 0.014, 0.52, BLACK)
		_box(Vector3(0, 1.62, 0), Vector3(0.68, 0.28, 0.03), Color(0.07, 0.09, 0.08), 0.0, 0.9)
		_text("FRESH", Vector3(0, 1.62, 0.024), 0.10, 0.58, CREAM, 0.45)
		_solid(Vector3(0, 0.55, 0), Vector3(2.38, 1.10, 1.40)))
	stats["hmart_islands"] += 1


func _wine_rack(length: float, rh: float) -> void:
	_box(Vector3(0, rh * 0.5, -0.18), Vector3(length, rh, 0.34), DARK_OAK, 1.0, 0.5)
	for sh in range(6):
		var sy := 0.24 + sh * ((rh - 0.38) / 5.5)
		_box(Vector3(0, sy, -0.16), Vector3(length - 0.08, 0.026, 0.32), OAK, 1.0)
		if sh == 2 or sh == 4:
			_gbox(Vector3(0, sy - 0.02, -0.14), Vector3(length - 0.12, 0.014, 0.24), WARM, 0.55)
		var x := -length * 0.5 + 0.12
		while x < length * 0.5 - 0.10:
			var wc := Color(0.10, 0.24, 0.12) if _rng.randf() < 0.65 else Color(0.38, 0.22, 0.08)
			_gcyl(Vector3(x, sy + 0.14, -0.14), 0.034, 0.26, wc, 0.24)
			_cyl(Vector3(x, sy + 0.30, -0.14), 0.012, 0.07, Color(0.54, 0.08, 0.10) if _rng.randf() < 0.5 else BRASS)
			x += 0.105
	_solid(Vector3(0, rh * 0.5, -0.18), Vector3(length, rh, 0.36))


func _fill_hmart(w: float, d: float, h: float) -> void:
	var hw := w * 0.5

	# 1. 4 Asian Market Produce Islands in the left & center market floor!
	_produce_island(Vector3(-3.8, 0.0, -4.4), 0)
	_produce_island(Vector3(-3.8, 0.0, -8.2), 1)
	_produce_island(Vector3(-3.8, 0.0, -12.0), 2)
	_produce_island(Vector3(0.2, 0.0, -8.6), 3)

	# 2. Illuminated Asian Bakery, Banchan & Deli Display Case across the rear wall!
	_at(Vector3(-0.6, 0.0, -d + 2.2), 0.0, func() -> void:
		var blen := 8.4
		_box(Vector3(0, 0.46, 0), Vector3(blen, 0.92, 0.82), DARK_OAK, 1.0, 0.45)
		_box(Vector3(0, 0.95, 0), Vector3(blen + 0.08, 0.06, 0.88), CREAM, 6.0, 0.20)
		_box(Vector3(0, 1.68, -0.06), Vector3(blen, 0.05, 0.68), BLACK, 0.0, 0.35)
		_gbox(Vector3(0, 1.64, 0.16), Vector3(blen - 0.20, 0.025, 0.05), WARM, 1.35)
		# 2 illuminated bakery tiers loaded with milk-bread loaves, pastries, tarts & cakes!
		for sh in range(2):
			var sy := 1.02 + sh * 0.30
			_box(Vector3(0, sy, 0.0), Vector3(blen - 0.16, 0.018, 0.60), Color(0.88, 0.88, 0.90), 0.0, 0.15)
			for i in range(22):
				var bx := -blen * 0.5 + 0.32 + i * ((blen - 0.64) / 21.0)
				if sh == 0:
					if i % 3 == 0:
						_cyl(Vector3(bx, sy + 0.08, 0.04), 0.12, 0.14, Color(0.96, 0.92, 0.86), 0.35)
						_cyl(Vector3(bx, sy + 0.16, 0.04), 0.10, 0.02, Color(0.82, 0.16, 0.24), 0.3)
					else:
						_ball(Vector3(bx, sy + 0.07, 0.02), Vector3(0.22, 0.12, 0.18), Color(0.76, 0.48, 0.20), 0.65)
				else:
					_ball(Vector3(bx, sy + 0.05, 0.06), Vector3(0.14, 0.08, 0.16), Color(0.84, 0.56, 0.24), 0.55)
		_glass(Vector3(0, 1.32, 0.34), Vector3(blen - 0.04, 0.68, 0.015))
		for e: float in [-blen * 0.5, blen * 0.5]:
			_glass(Vector3(e, 1.32, 0.0), Vector3(0.015, 0.68, 0.72))
		_solid(Vector3(0, 0.75, 0), Vector3(blen, 1.50, 0.86)))
	# Rear bakery & deli wall + glowing header
	_box(Vector3(-0.6, 1.65, -d + 0.35), Vector3(8.4, 2.20, 0.42), OAK, 1.0, 0.5)
	_text("H MART ASIAN BAKERY & DELI", Vector3(-0.6, 3.15, -d + 0.22), 0.32, 7.6, Color(1.0, 0.84, 0.42), 0.95)

	# 3. Floor-to-Ceiling Sake, Soju & Oregon Wine Racks along the right wall!
	for i in range(5):
		var wz := -6.2 - i * 2.25
		_at(Vector3(hw - 0.44, 0.0, wz), -PI * 0.5, func() -> void: _wine_rack(2.12, 2.38))
	_text("SAKE, SOJU & OREGON WINE", Vector3(hw - 0.22, 2.95, -10.7), 0.32, 6.8, Color(0.96, 0.76, 0.36), 0.95, -PI * 0.5)

	# 4. Specialty Cheese & Refrigerated Gourmet Wall on the left wall
	for i in range(5):
		var cz := -3.2 - i * 2.65
		_at(Vector3(-hw + 0.72, 0.0, cz), PI * 0.5, func() -> void: _beer_cooler(2.40, 2.32, ""))

	# 5. 3 Illuminated Checkout Lanes in the front-right zone!
	for lane in range(3):
		var lx := 2.4 + lane * 2.15
		_at(Vector3(lx, 0.0, -3.2), 0.0, func() -> void:
			_box(Vector3(0, 0.45, 0), Vector3(0.76, 0.90, 2.50), DARK_OAK, 1.0, 0.45)
			_box(Vector3(0, 0.92, -0.25), Vector3(0.56, 0.04, 1.65), BLACK, 0.0, 0.4)
			_box(Vector3(0, 0.92, 0.88), Vector3(0.72, 0.04, 0.62), STEEL, 0.0, 0.25, 0.85)
			# POS touchscreen + glowing illuminated lane-number beacon!
			_box(Vector3(-0.22, 1.14, 0.55), Vector3(0.30, 0.24, 0.04), BLACK, 0.0, 0.2)
			_gbox(Vector3(-0.22, 1.14, 0.58), Vector3(0.26, 0.19, 0.01), Color(0.42, 0.80, 1.0), 0.70)
			_cyl(Vector3(0.28, 1.56, 0.80), 0.018, 1.28, STEEL, 0.25, 0.9)
			_gbox(Vector3(0.28, 2.26, 0.80), Vector3(0.28, 0.28, 0.28), Color(0.98, 0.86, 0.36), 1.35)
			_text(str(lane + 1), Vector3(0.28, 2.26, 0.96), 0.18, 0.22, Color(0.10, 0.26, 0.12), 0.35)
			_solid(Vector3(0, 0.50, 0), Vector3(0.80, 1.0, 2.52)))

	var drop := clampf(h - 2.95, 0.25, 1.15)
	for ix in range(3):
		for iz in range(4):
			_pendant(Vector3(-hw + 2.6 + ix * ((w - 5.2) / 2.0), h - 0.05, -2.6 - iz * ((d - 5.0) / 3.0)), drop, Color(0.14, 0.24, 0.15), 0.20, 1.55)


# =============================================================================
# INTERIOR 5: SALT & STRAW ICE CREAM (3345 SE Division St)
# Bright marble dipping counter w/ 24 colorful ice cream tubs, glowing menu board,
# wooden wall shelving & café tables!
# =============================================================================

func _fill_salt_straw(w: float, d: float, h: float) -> void:
	var hw := w * 0.5

	# 1. White Veined Marble Dipping Counter w/ 24 Colorful Ice Cream Tubs & Sneeze-Guard!
	_at(Vector3(1.1, 0.0, -7.8), -PI * 0.5, func() -> void:
		var clen := 7.6
		# Carrara white veined marble body (pat=7) with warm oak kickplate & brass rail
		_box(Vector3(0, 0.46, 0), Vector3(clen, 0.92, 0.90), Color(0.96, 0.95, 0.93), 7.0, 0.16)
		_box(Vector3(0, 0.07, 0.46), Vector3(clen, 0.14, 0.04), OAK, 1.0, 0.5)
		_box(Vector3(0, 0.95, 0), Vector3(clen + 0.08, 0.06, 0.98), Color(0.98, 0.97, 0.95), 7.0, 0.10)
		# Recessed stainless cold dipping cabinet (2 rows x 12 tubs = 24 COLORFUL ICE CREAM TUBS!)
		_box(Vector3(-0.6, 0.99, 0.02), Vector3(5.4, 0.03, 0.72), STEEL, 0.0, 0.20, 0.92)
		for row in range(2):
			for col_i in range(12):
				var tx := -3.10 + col_i * 0.44
				var tz := -0.17 + row * 0.34
				var fcol: Color = ICE_CREAM_FLAVORS[(col_i + row * 3) % ICE_CREAM_FLAVORS.size()]
				_cyl(Vector3(tx, 1.01, tz), 0.145, 0.04, STEEL, 0.22, 0.92)
				_ball(Vector3(tx, 1.05, tz), Vector3(0.26, 0.13, 0.26), fcol, 0.42)
				_ball(Vector3(tx + 0.03, 1.09, tz - 0.02), Vector3(0.16, 0.09, 0.16), fcol.lightened(0.10), 0.42)
				stats["salt_straw_tubs"] += 1
		# Warm LED dipping-case light strip + angled clear glass sneeze-guard
		_gbox(Vector3(-0.6, 1.44, 0.16), Vector3(5.3, 0.025, 0.04), Color(1.0, 0.94, 0.84), 1.35)
		for sx: float in [-3.30, -0.60, 2.10]:
			_cyl(Vector3(sx, 1.22, 0.42), 0.014, 0.48, BRASS, 0.22, 0.94)
		_glass(Vector3(-0.6, 1.22, 0.42), Vector3(5.4, 0.46, 0.016))
		_glass(Vector3(-0.6, 1.45, 0.18), Vector3(5.4, 0.016, 0.50))
		# Waffle-cone rolling station & glass cone tower + POS till at south end of counter
		for ci in range(4):
			_cyl(Vector3(2.55 + ci * 0.14, 1.12, 0.16), 0.042, 0.26, Color(0.84, 0.58, 0.26), 0.55)
		_box(Vector3(3.30, 1.12, 0.0), Vector3(0.32, 0.24, 0.06), Color(0.95, 0.94, 0.92), 0.0, 0.2)
		_gbox(Vector3(3.30, 1.12, 0.04), Vector3(0.28, 0.19, 0.01), Color(0.96, 0.46, 0.52), 0.70)
		_solid(Vector3(0, 0.56, 0), Vector3(clen, 1.12, 0.96)))

	# 2. Back Service Counter + Glowing Salt & Straw Menu Board on right wall!
	_box(Vector3(hw - 0.50, 0.45, -7.8), Vector3(0.68, 0.90, 7.8), OAK, 1.0, 0.45)
	_box(Vector3(hw - 0.50, 0.92, -7.8), Vector3(0.74, 0.05, 7.9), Color(0.96, 0.95, 0.93), 7.0, 0.14)
	_solid(Vector3(hw - 0.50, 0.48, -7.8), Vector3(0.72, 0.96, 7.8))
	# Glowing Salt & Straw flavor menu board on right wall above back counter
	var my := 2.38
	_box(Vector3(hw - 0.16, my, -7.8), Vector3(0.06, 1.56, 5.2), OAK, 1.0, 0.4)
	_box(Vector3(hw - 0.19, my, -7.8), Vector3(0.04, 1.42, 5.0), Color(0.09, 0.11, 0.10), 0.0, 0.92)
	_text("SALT & STRAW PORTLAND\nSEA SALT CARAMEL\nHONEY LAVENDER\nSTRAWBERRY BALSAMIC\nPEAR & BLUE CHEESE\nFRESH WAFFLE CONES",
		Vector3(hw - 0.24, my, -7.8), 0.135, 4.4, Color(0.99, 0.96, 0.88), 0.55, -PI * 0.5)
	for gz: float in [-9.6, -7.8, -6.0]:
		_gbox(Vector3(hw - 0.36, my + 0.84, gz), Vector3(0.04, 0.03, 0.95), WARM, 1.35)

	# 3. Wooden Wall Shelving along left & rear walls stocked with colorful pints & waffle jars!
	for i in range(4):
		var sz := -3.4 - i * 2.55
		_at(Vector3(-hw + 0.26, 0.0, sz), PI * 0.5, func() -> void:
			for sh in range(4):
				var sy := 0.85 + sh * 0.42
				_box(Vector3(0, sy, 0), Vector3(2.10, 0.035, 0.30), OAK, 1.0, 0.4)
				for k in range(11):
					var pc: Color = ICE_CREAM_FLAVORS[(k + sh + i) % ICE_CREAM_FLAVORS.size()]
					_cyl(Vector3(-0.92 + k * 0.185, sy + 0.085, 0.0), 0.055, 0.14, pc, 0.35)
					_cyl(Vector3(-0.92 + k * 0.185, sy + 0.16, 0.0), 0.058, 0.018, Color(0.84, 0.10, 0.14), 0.3)
			_solid(Vector3(0, 1.4, 0), Vector3(2.1, 1.4, 0.30)))
	# Rear wall pint freezer & glowing red "SALT & STRAW" neon script!
	_at(Vector3(-1.4, 0.0, -d + 0.72), 0.0, func() -> void: _beer_cooler(2.3, 2.2, ""))
	_text("SALT & STRAW", Vector3(2.4, 2.45, -d + 0.16), 0.38, 4.4, Color(1.0, 0.18, 0.22), 1.15)

	# 4. Bright Marble & Oak Café Tables (leaving clear central queue walkway from door at x=-2.0!)
	for tp: Vector3 in [
		Vector3(-4.2, 0.0, -2.6), Vector3(-4.2, 0.0, -5.8), Vector3(-4.2, 0.0, -9.2),
		Vector3(-4.2, 0.0, -12.4), Vector3(3.6, 0.0, -2.2),
	]:
		_at(tp, 0.0, func() -> void:
			_table(0.40, 0.75, Color(0.97, 0.96, 0.94), 6.0)
			_chair(Vector3(0, 0, 0.58), 0.0, Color(0.84, 0.12, 0.16))
			_chair(Vector3(0, 0, -0.58), PI, OAK)
			_cyl(Vector3(0.10, 0.80, 0.06), 0.04, 0.07, Color(0.95, 0.54, 0.64), 0.4)
			_solid(Vector3(0, 0.40, 0), Vector3(0.80, 0.80, 0.80)))

	# Bright milk-glass globe pendant lamps
	var drop := clampf(h - 2.62, 0.20, 1.05)
	for ix in range(3):
		for iz in range(3):
			var lx := -hw + 2.2 + ix * ((w - 4.4) / 2.0)
			var lz := -2.8 - iz * ((d - 5.4) / 2.0)
			_cyl(Vector3(lx, h - drop * 0.5, lz), 0.008, drop, BRASS, 0.25, 0.9)
			_gball(Vector3(lx, h - drop - 0.12, lz), Vector3(0.26, 0.26, 0.26), Color(1.0, 0.95, 0.84), 1.45)


# =============================================================================
# INTERIOR 6: PINE STATE BISCUITS (3640 SE Division St)
# Warm wood-paneled Portland diner counter, kitchen pass-through window,
# 5 red vinyl booths & black-and-cream checkered floor!
# =============================================================================

func _fill_pine_state(w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var k_wall_z := -d + 2.45

	# 1. Warm Wood-Paneled Kitchen Partition + Kitchen Pass-Through Window across rear!
	# Left & right pine-paneled walls framing a wide 4.4m kitchen pass-through window
	var pw_left := -0.4 - 2.2
	var pw_right := -0.4 + 2.2
	var lw := (pw_left + hw) - 0.08
	var rw := (hw - pw_right) - 0.08
	_box(Vector3(-hw + 0.08 + lw * 0.5, h * 0.5, k_wall_z), Vector3(lw, h - 0.06, 0.16), PINE, 1.0, 0.55)
	_box(Vector3(pw_right + rw * 0.5, h * 0.5, k_wall_z), Vector3(rw, h - 0.06, 0.16), PINE, 1.0, 0.55)
	# Under-window pine knee wall + upper soffit above pass-through window
	_box(Vector3(-0.4, 0.52, k_wall_z), Vector3(4.4, 1.04, 0.18), PINE, 1.0, 0.55)
	_box(Vector3(-0.4, (h + 1.98) * 0.5, k_wall_z), Vector3(4.4, maxf(0.14, h - 2.02), 0.18), PINE, 1.0, 0.55)
	# Stainless-steel pass-through shelf, order ticket rail & warm red/amber heat lamps!
	_box(Vector3(-0.4, 1.06, k_wall_z + 0.08), Vector3(4.5, 0.05, 0.44), STEEL, 0.0, 0.22, 0.92)
	_box(Vector3(-0.4, 1.95, k_wall_z + 0.10), Vector3(4.4, 0.04, 0.05), STEEL, 0.0, 0.25, 0.9)
	for ti in range(8):
		_box(Vector3(-2.1 + ti * 0.48, 1.85, k_wall_z + 0.11), Vector3(0.09, 0.14, 0.008), CREAM, 0.0, 0.7)
	for hlx: float in [-1.8, -0.8, 0.2, 1.2]:
		_cyl(Vector3(hlx, 1.87, k_wall_z + 0.06), 0.075, 0.10, Color(0.78, 0.12, 0.10), 0.3, 0.5)
		_gball(Vector3(hlx, 1.79, k_wall_z + 0.06), Vector3(0.09, 0.09, 0.09), Color(1.0, 0.56, 0.14), 1.65)
	# Plates of fresh golden buttermilk biscuits & gravy waiting on the pass-through shelf!
	for pi in range(5):
		var px := -2.0 + pi * 0.80
		_cyl(Vector3(px, 1.10, k_wall_z + 0.12), 0.13, 0.02, CREAM, 0.25)
		_cyl(Vector3(px, 1.14, k_wall_z + 0.12), 0.085, 0.065, Color(0.86, 0.62, 0.26), 0.65)
		_cyl(Vector3(px, 1.18, k_wall_z + 0.12), 0.065, 0.02, Color(0.92, 0.86, 0.72), 0.4)
	# Warm-lit stainless kitchen interior visible behind the pass-through!
	_box(Vector3(-0.4, 0.46, -d + 0.55), Vector3(5.4, 0.92, 0.78), STEEL, 0.0, 0.30, 0.85)
	_box(Vector3(-0.4, h - 0.30, -d + 0.65), Vector3(4.8, 0.46, 0.92), STEEL.darkened(0.10), 0.0, 0.28, 0.88)
	_gbox(Vector3(-0.4, h - 0.55, -d + 0.70), Vector3(4.2, 0.03, 0.12), Color(1.0, 0.92, 0.76), 1.65)
	_solid(Vector3(0.0, h * 0.5, k_wall_z), Vector3(w - 0.2, h, 0.22))

	# 2. Warm Wood-Paneled Portland Diner Service & Eat-At Counter w/ 9 Red Vinyl Stools!
	var cnt_z := k_wall_z + 1.85
	_at(Vector3(-0.4, 0.0, cnt_z), 0.0, func() -> void:
		var clen := 7.6
		_box(Vector3(0, 0.48, 0), Vector3(clen, 0.96, 0.64), PINE, 1.0, 0.52)
		# Vertical tongue-and-groove pine slats along counter front
		for i in range(18):
			_box(Vector3(-clen * 0.5 + 0.22 + i * 0.42, 0.48, 0.33), Vector3(0.03, 0.88, 0.02), DARK_OAK, 1.0)
		_box(Vector3(0, 0.99, 0.05), Vector3(clen + 0.10, 0.06, 0.78), CREAM, 0.0, 0.20)
		_box(Vector3(0, 0.99, 0.05), Vector3(clen + 0.12, 0.035, 0.80), STEEL, 0.0, 0.20, 0.92)
		# 9 Cherry-Red Vinyl Swivel Diner Stools!
		for i in range(9):
			_stool(Vector3((i - 4.0) * 0.80, 0.0, 0.74), 0.72, VINYL_RED, true)
		# Coffee carafe, ceramic mugs, honey bottles, brass pickup bell & cash register
		for mx: float in [-2.6, -1.2, 0.4, 1.8]:
			_cyl(Vector3(mx, 1.07, 0.22), 0.042, 0.09, CREAM, 0.28)
			_cyl(Vector3(mx + 0.20, 1.09, 0.18), 0.025, 0.14, Color(0.92, 0.68, 0.14), 0.3)
		_cyl(Vector3(-0.35, 1.05, 0.06), 0.045, 0.04, BRASS, 0.2, 0.95)
		_box(Vector3(2.90, 1.15, -0.04), Vector3(0.34, 0.26, 0.06), BLACK, 0.0, 0.2)
		_gbox(Vector3(2.90, 1.15, 0.00), Vector3(0.28, 0.20, 0.01), Color(0.96, 0.76, 0.30), 0.70)
		_solid(Vector3(0, 0.52, 0), Vector3(clen, 1.04, 0.78)))

	# Glowing Diner Menu Board on the right side of the kitchen wall
	_box(Vector3(hw - 1.95, 1.62, k_wall_z + 0.12), Vector3(3.1, 1.06, 0.05), DARK_OAK, 1.0, 0.45)
	_box(Vector3(hw - 1.95, 1.62, k_wall_z + 0.14), Vector3(2.96, 0.94, 0.04), Color(0.07, 0.09, 0.08), 0.0, 0.94)
	_text("PINE STATE BISCUITS\nTHE REGGIE DELUXE\nBISCUITS & GRAVY\nTHE SQUAWKING GOAT\nFRIED GREEN TOMATO\nSWEET TEA & COFFEE",
		Vector3(hw - 1.95, 1.62, k_wall_z + 0.18), 0.10, 2.65, Color(0.99, 0.95, 0.82), 0.48)

	# 3. 5 Cherry-Red Vinyl Diner Booths! (3 lining right wall + 2 lining front-left wall!)
	for i in range(3):
		var bz := -2.0 - i * 2.45
		_at(Vector3(hw - 0.88, 0.0, bz), PI, func() -> void: _booth(VINYL_RED, PINE, CREAM, true))
		_poster(Vector3(hw - 0.12, 1.58, bz), -PI * 0.5, 0.64, 0.76)
		stats["pine_state_booths"] += 1
	for i in range(2):
		var bz := -3.0 - i * 2.65
		_at(Vector3(-hw + 0.88, 0.0, bz), 0.0, func() -> void: _booth(VINYL_RED, PINE, CREAM, true))
		_poster(Vector3(-hw + 0.12, 1.58, bz), PI * 0.5, 0.64, 0.76)
		stats["pine_state_booths"] += 1

	# Center 4-top diner table (clear of doorway at x=-1.8!)
	_at(Vector3(0.85, 0.0, -4.4), 0.0, func() -> void:
		_box(Vector3(0, 0.75, 0), Vector3(1.10, 0.05, 0.78), CREAM, 0.0, 0.22)
		_box(Vector3(0, 0.75, 0), Vector3(1.13, 0.032, 0.81), STEEL, 0.0, 0.2, 0.92)
		_cyl(Vector3(0, 0.37, 0), 0.04, 0.74, STEEL, 0.25, 0.9)
		_chair(Vector3(0, 0, 0.62), 0.0, VINYL_RED)
		_chair(Vector3(0, 0, -0.62), PI, VINYL_RED)
		_solid(Vector3(0, 0.40, 0), Vector3(1.12, 0.80, 0.80)))

	# Glowing red neon "HOT BISCUITS" sign on left wall + compact retro red diner lamps
	_text("HOT BISCUITS", Vector3(-hw + 0.14, minf(h - 0.32, 2.02), -7.6), 0.26, 2.8, Color(1.0, 0.22, 0.16), 1.1, PI * 0.5)
	var drop := clampf(h - 2.22, 0.08, 0.28)
	for ix in range(3):
		for iz in range(3):
			_pendant(Vector3(-hw + 2.3 + ix * ((w - 4.6) / 2.0), h - 0.03, -2.2 - iz * 3.1), drop, VINYL_RED, 0.16, 1.4)


# =============================================================================
# OPENING THE BUILDING SHELLS & HOLLOWING JOLT COLLIDERS (IN MEMORY ONLY)
# =============================================================================

## Cuts all 6 suite rooms and storefront openings out of loaded building wall/roof meshes
## under `world_root`, and hollows the corresponding Jolt OBB colliders in `collision_streamer`.
## Modifies in-memory resources only; nothing on disk is changed.
func open_shells(world_root: Node3D, collision_streamer: CollisionStreamer = null) -> Dictionary:
	var res := {"shells_cut": 0, "triangles_cut": 0, "colliders_opened": 0}
	if suite_info.is_empty():
		push_warning("BelmontDivisionInteriors.open_shells: call setup() first")
		return res
	var cut_suites: Dictionary = {}
	if world_root != null:
		for node in world_root.find_children("*", "MeshInstance3D", true, false):
			var mi := node as MeshInstance3D
			if mi.mesh == null:
				continue
			var nm := String(mi.name)
			var is_roof := nm.contains("InnerRoof") or nm.contains("ChunkRoof")
			if not (is_roof or nm.contains("InnerWall") or nm.contains("InnerGlass") or nm.contains("ChunkWall")):
				continue
			var boxes: Array = []
			var inv := mi.global_transform.affine_inverse()
			var bounds := mi.mesh.get_aabb()
			for key: String in suite_info:
				var si: Dictionary = suite_info[key]
				var w: float = si["w"]
				var h: float = si["h"]
				var ow: float = si["ow"]
				var oh: float = si["oh"]
				var holes: Array[AABB] = [
					AABB(Vector3(-w * 0.5, -0.02, -float(si["d"])), Vector3(w, h + 0.03, float(si["d"]) - 0.32)),
				]
				if not is_roof:
					holes.append(AABB(Vector3(-ow * 0.5, -0.55, -0.65), Vector3(ow, oh + 0.55, 2.2)))
					holes.append(AABB(Vector3(-ow * 0.5 - 0.6, oh - 0.01, 0.12), Vector3(ow + 1.2, 1.2, 1.5)))
				var local: Transform3D = inv * (si["frame"] as Transform3D)
				for hole in holes:
					if bounds.intersects(local * hole):
						boxes.append([key, local.affine_inverse(), hole, local * hole])
			if boxes.is_empty():
				continue
			res["triangles_cut"] += _cut_mesh(mi, boxes, cut_suites)
	res["shells_cut"] = cut_suites.size()
	if collision_streamer != null:
		res["colliders_opened"] = _open_colliders(collision_streamer)
	print("  BelmontDivisionInteriors: opened %d storefronts (%d wall triangles clipped), %d building colliders hollowed" % [
		res["shells_cut"], res["triangles_cut"], res["colliders_opened"],
	])
	if res["shells_cut"] < suite_info.size():
		push_warning("BelmontDivisionInteriors.open_shells: only %d of %d storefronts were cut" % [res["shells_cut"], suite_info.size()])
	return res


func _cut_mesh(mi: MeshInstance3D, boxes: Array, cut_suites: Dictionary) -> int:
	var src := mi.mesh
	var out := ArrayMesh.new()
	var total := 0
	for s in range(src.get_surface_count()):
		var arr := src.surface_get_arrays(s)
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
		var keep := PackedInt32Array()
		var pieces: Array = []
		for i in range(0, idx.size(), 3):
			var a := v[idx[i]]
			var b := v[idx[i + 1]]
			var c := v[idx[i + 2]]
			var tri: AABB = AABB(a, Vector3.ZERO).expand(b).expand(c)
			var whole: Array = [[a, Vector3(1, 0, 0)], [b, Vector3(0, 1, 0)], [c, Vector3(0, 0, 1)]]
			var parts: Array = [whole]
			for bx: Array in boxes:
				if not (bx[3] as AABB).intersects(tri.grow(0.001)):
					continue
				var next: Array = []
				for part: Array in parts:
					var cut := _subtract_box(part, bx[1], bx[2])
					if cut.size() != 1 or not is_same(cut[0], part):
						cut_suites[bx[0]] = true
					next.append_array(cut)
				parts = next
			if parts.size() == 1 and is_same(parts[0], whole):
				keep.append(idx[i]); keep.append(idx[i + 1]); keep.append(idx[i + 2])
				continue
			total += 1
			for part: Array in parts:
				pieces.append([idx[i], idx[i + 1], idx[i + 2], part])
		if not pieces.is_empty() or keep.size() != idx.size():
			_append_pieces(arr, keep, pieces)
		arr[Mesh.ARRAY_INDEX] = keep if not keep.is_empty() else PackedInt32Array([0, 0, 0])
		var at := out.get_surface_count()
		out.add_surface_from_arrays(src.surface_get_primitive_type(s), arr)
		out.surface_set_material(at, src.surface_get_material(s))
		if src is ArrayMesh:
			out.surface_set_name(at, (src as ArrayMesh).surface_get_name(s))
	if total > 0:
		mi.mesh = out
	return total


func _subtract_box(poly: Array, to_box: Transform3D, box: AABB) -> Array:
	var outside: Array = []
	var inside := poly
	for axis in range(3):
		for side: float in [-1.0, 1.0]:
			var lim: float = box.end[axis] if side > 0.0 else box.position[axis]
			var o: Array = []
			var n: Array = []
			var any_out := false
			var any_in := false
			for i in range(inside.size()):
				var p: Array = inside[i]
				var q: Array = inside[(i + 1) % inside.size()]
				var dp: float = ((to_box * (p[0] as Vector3))[axis] - lim) * side
				var dq: float = ((to_box * (q[0] as Vector3))[axis] - lim) * side
				if dp > 0.0:
					any_out = any_out or dp > 1e-4
					o.append(p)
				else:
					any_in = any_in or dp < -1e-4
					n.append(p)
				if (dp > 0.0) != (dq > 0.0):
					var t := dp / (dp - dq)
					var m: Array = [(p[0] as Vector3).lerp(q[0], t), (p[1] as Vector3).lerp(q[1], t)]
					o.append(m)
					n.append(m)
			if not any_out:
				continue
			if not any_in:
				return [poly]
			if o.size() >= 3:
				outside.append(o)
			inside = n
			if inside.size() < 3:
				return [poly]
	return outside


func _append_pieces(arr: Array, keep: PackedInt32Array, pieces: Array) -> void:
	var count := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	var strides: Dictionary = {}
	for ch in range(Mesh.ARRAY_MAX):
		if ch == Mesh.ARRAY_INDEX or arr[ch] == null:
			continue
		var typed: bool = arr[ch] is PackedVector3Array or arr[ch] is PackedVector2Array or arr[ch] is PackedColorArray
		strides[ch] = 0 if typed else int(arr[ch].size() / count)
	for pc: Array in pieces:
		var part: Array = pc[3]
		for corner: Array in part:
			var wt: Vector3 = corner[1]
			for ch: int in strides:
				var data: Variant = arr[ch]
				if strides[ch] == 0:
					data.append(data[pc[0]] * wt.x + data[pc[1]] * wt.y + data[pc[2]] * wt.z)
				else:
					for k in range(int(strides[ch])):
						data.append(data[int(pc[0]) * int(strides[ch]) + k])
				arr[ch] = data
		for i in range(1, part.size() - 1):
			keep.append(count)
			keep.append(count + i)
			keep.append(count + i + 1)
		count += part.size()


func _open_colliders(streamer: CollisionStreamer) -> int:
	var walls := StaticBody3D.new()
	walls.name = "BelmontDivisionSuiteWalls"
	walls.collision_layer = 2
	walls.collision_mask = 0
	add_child(walls)
	var floors := StaticBody3D.new()
	floors.name = "BelmontDivisionSuiteFloors"
	floors.collision_layer = 1
	floors.collision_mask = 0
	add_child(floors)

	var opened := 0
	var touched: Dictionary = {}
	for cell: Vector2i in streamer._cell_obbs:
		var kept: Array = []
		for r: Array in streamer._cell_obbs[cell]:
			var hole := _suite_hole(r)
			if hole.is_empty():
				kept.append(r)
				continue
			_ring_colliders(walls, r, hole)
			touched[cell] = true
			opened += 1
		if touched.has(cell):
			streamer._cell_obbs[cell] = kept
	for cell: Vector2i in touched:
		if streamer._loaded_cells.has(cell):
			var node: Node3D = streamer._loaded_cells[cell]
			streamer._loaded_cells.erase(cell)
			if is_instance_valid(node):
				node.queue_free()
			streamer._last_cell = Vector2i(999999, 999999)

	for key: String in suite_info:
		var si: Dictionary = suite_info[key]
		var f: Transform3D = si["frame"]
		var w: float = si["w"]
		var d: float = si["d"]
		var h: float = si["h"]
		var ow: float = si["ow"]
		var oh: float = si["oh"]
		var door: float = si["door"]
		var rlen: float = si["ramp_len"]
		var rdrop: float = si["ramp_drop"]
		var y_crest := 0.02
		var r_crest_z := 0.12   # Crest sits 12cm OUTSIDE floor slab edge so capsule NEVER snags on floor lip!
		var slope := atan2(rdrop + y_crest, rlen)
		var diag := sqrt(rlen * rlen + (rdrop + y_crest) * (rdrop + y_crest))
		var r_rot := Basis(Vector3.RIGHT, slope)
		var top_mid := Vector3(door, 0.5 * (y_crest - rdrop), r_crest_z + rlen * 0.5)
		# Clear any colliding tree trunks, streetlight poles or hydrants directly in front of the door!
		var door_wpos := f * Vector3(door, 0.0, 0.2)
		var out_n := f.basis.z.normalized()
		if streamer.has_method("clear_props_near"):
			streamer.clear_props_near(door_wpos, 2.5, true)
			streamer.clear_props_near(door_wpos + out_n * 1.4, 2.1, true)
		# Walkable Layer 1 room floor + smooth dynamic entrance ramp + flush threshold bridge pad
		_shape(floors, f * Transform3D(Basis.IDENTITY, Vector3(0.0, -0.15, -d * 0.5)), Vector3(w, 0.30, d))
		_shape(floors, f * Transform3D(r_rot, top_mid - r_rot.y * 0.12), Vector3(DOOR_W + 0.36, 0.24, diag + 0.14))
		_shape(floors, f * Transform3D(Basis.IDENTITY, Vector3(door, y_crest - 0.10, -0.08)), Vector3(DOOR_W + 0.36, 0.20, 0.48))
		# Layer 2 solid ceiling, perimeter walls, front wings & interior furniture solids
		_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(0.0, h + 0.10, -d * 0.5)), Vector3(w, 0.20, d))
		_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(0.0, h * 0.5, -d)), Vector3(w, h, 0.20))
		_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(0.0, (h + oh) * 0.5, -0.15)), Vector3(w, h - oh, 0.30))
		for s: float in [-1.0, 1.0]:
			_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(s * w * 0.5, h * 0.5, -d * 0.5)), Vector3(0.20, h, d))
			_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(s * (w + ow) * 0.25, h * 0.5, -0.15)), Vector3((w - ow) * 0.5, h, 0.30))
		for so: Array in si["solids"]:
			_shape(walls, f * (so[0] as Transform3D), so[1])
	return opened


## Room rectangle projected +0.6 m through the street facade in OBB local space so no front
## sliver can ever block an open doorway.
func _suite_hole(r: Array) -> Array:
	var hu := float(r[2]) * 0.5
	var hv := float(r[3]) * 0.5
	for key: String in suite_info:
		var si: Dictionary = suite_info[key]
		var f: Transform3D = si["frame"]
		var lo := Vector2(INF, INF)
		var hi := Vector2(-INF, -INF)
		for sx: float in [-0.5, 0.5]:
			for z: float in [0.6, -float(si["d"])]:
				var c := f * Vector3(sx * float(si["w"]), 0.0, z)
				var l := _to_obb(r, Vector2(c.x, c.z))
				lo = lo.min(l)
				hi = hi.max(l)
		if minf(hi.x, hu) - maxf(lo.x, -hu) > 0.5 and minf(hi.y, hv) - maxf(lo.y, -hv) > 0.5:
			return [lo.x, hi.x, lo.y, hi.y, f.origin.y + float(si["h"])]
	return []


func _ring_colliders(body: StaticBody3D, r: Array, hole: Array) -> void:
	var hu := float(r[2]) * 0.50
	var hv := float(r[3]) * 0.50
	var y0 := float(r[5])
	var y1 := maxf(float(r[6]), y0 + 3.0)
	var u0 := maxf(hole[0], -hu)
	var u1 := minf(hole[1], hu)
	var v0 := maxf(hole[2], -hv)
	var v1 := minf(hole[3], hv)
	for b: Array in [
		[-hu, u0, -hv, hv, y0, y1], [u1, hu, -hv, hv, y0, y1],
		[u0, u1, -hv, v0, y0, y1], [u0, u1, v1, hv, y0, y1],
		[u0, u1, v0, v1, float(hole[4]) + 0.20, y1],
	]:
		var size := Vector3(float(b[1]) - float(b[0]), float(b[5]) - float(b[4]), float(b[3]) - float(b[2]))
		if size.x < 0.6 or size.z < 0.6 or size.y < 0.1:
			continue
		var rot := Basis(Vector3.UP, float(r[4]))
		var c := Vector3((float(b[0]) + float(b[1])) * 0.5, 0.0, (float(b[2]) + float(b[3])) * 0.5)
		_shape(body, Transform3D(rot, Vector3(float(r[0]), (float(b[4]) + float(b[5])) * 0.5, float(r[1])) + rot * c), size)


func _shape(body: StaticBody3D, xf: Transform3D, size: Vector3) -> void:
	var cs := CollisionShape3D.new()
	var bs := BoxShape3D.new()
	bs.size = size
	cs.shape = bs
	cs.transform = xf
	body.add_child(cs)
