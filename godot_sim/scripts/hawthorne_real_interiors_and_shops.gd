class_name HawthorneRealBusinesses
extends Node3D
## SE Hawthorne Blvd: real storefront signage plus seven furnished walk-in interiors.
##
## Usage (main.gd, any time after the building GLBs and the CollisionStreamer exist):
##     var shops := HawthorneRealBusinesses.new(); add_child(shops)
##     shops.setup(world_data, weather_ctrl, v5_inst)
##     shops.open_shells(world_root, collision_streamer)   # cuts the storefront openings (see below)
##
## setup() only adds children of this node. The stock building shells are closed: their street walls
## carry a few 1.4 m windows and CollisionStreamer fills each footprint with one solid box. So
## open_shells() clips the seven rooms and storefront openings out of the loaded wall and roof meshes
## and swaps those solid boxes for hollow ones, in memory only. Without that call the interiors exist but are mostly
## hidden and cannot be entered.
##
## Placement: data/osm_fma9.json has no shop/amenity names on Hawthorne, so each business is placed
## by street address on its footprint in data/buildings.geojson. `x`/`z` is the centre of its bay on
## the real street wall. Curb lines are data/pbot_curbs.geojson.

const INTERIOR_CULL: float = 85.0
const SIGN_CULL: float = 190.0       # signs, facades, murals and room shells
const PATIO_CULL: float = 115.0      # decks and heaters
const STREET_CELL: float = 80.0
const DOOR_W: float = 1.80
const CURB_MARGIN: float = 0.25
const ENERGY_DAY: float = 0.75
const ENERGY_NIGHT: float = 2.5
const RAMP_INTERVAL: float = 0.5

## PBOT curb faces, [x, z]. Bulb-outs are left out, so the lines err toward the building.
const CURB_N: Array[Vector2] = [
	Vector2(-697, -166.9), Vector2(-584, -166.4), Vector2(-371, -166.0), Vector2(-235, -165.6),
	Vector2(-107, -165.3), Vector2(46, -164.8), Vector2(211, -164.3), Vector2(380, -163.9), Vector2(623, -163.3),
]
const CURB_S: Array[Vector2] = [
	Vector2(-697, -150.3), Vector2(-584, -150.6), Vector2(-371, -150.0), Vector2(-235, -149.8),
	Vector2(-107, -149.5), Vector2(46, -149.0), Vector2(211, -148.1), Vector2(380, -147.5), Vector2(865, -146.7),
]

const NORTH := Vector3(0, 0, 1)    # Building on the north side, facade looks south (+Z)
const SOUTH := Vector3(0, 0, -1)

## Real businesses, each checked against data/osm_parking_and_pois.json and the web (audited 2027-01-01). Drop an
## entry when the business closes; never invent a replacement. `bid` is only needed for hero_replaced_bids.
## y = sign centre above grade, w/h = sign board, goods = window display contents.
const SHOPS: Array[Dictionary] = [
	{"name": "BAGDAD THEATER & PUB", "addr": "3702 SE Hawthorne", "x": -252.9, "z": -147.1, "n": SOUTH, "y": 2.72, "w": 4.6, "h": 0.5, "board": Color(0.30, 0.04, 0.06), "ink": Color(1.0, 0.76, 0.34), "neon": "PUB", "goods": "", "suite": "bagdad", "suite_x": -244.7},
	{"name": "BACK STAGE BAR", "addr": "3702 SE Hawthorne", "x": -234.6, "z": -147.02, "n": SOUTH, "y": 3.4, "w": 4.2, "h": 0.66, "board": Color(0.06, 0.05, 0.09), "ink": Color(0.25, 0.85, 1.0), "neon": "POOL", "goods": "bottles", "display_z": -1.4, "heater": true},
	{"name": "POWELL'S BOOKS ON HAWTHORNE", "addr": "3723 SE Hawthorne", "x": -234.88, "z": -168.63, "n": NORTH, "y": 3.42, "w": 8.4, "h": 0.62, "board": Color(0.72, 0.06, 0.07), "ink": Color(1.0, 0.96, 0.88), "neon": "BOOKS", "goods": "", "suite": "powells"},
	{"name": "THE FRESH POT", "addr": "3729 SE Hawthorne", "x": -224.13, "z": -168.58, "n": NORTH, "y": 3.42, "w": 6.4, "h": 0.62, "board": Color(0.13, 0.20, 0.17), "ink": Color(1.0, 0.86, 0.58), "neon": "ESPRESSO", "goods": "", "suite": "freshpot", "deck": -2.55, "heater": true},
	{"name": "MEMENTO", "addr": "3707 SE Hawthorne", "x": -257.7, "z": -168.73, "n": NORTH, "y": 3.5, "w": 5.0, "h": 0.74, "board": Color(0.47, 0.12, 0.11), "ink": Color(0.98, 0.92, 0.80), "neon": "GIFTS", "goods": "gifts"},
	{"name": "NICK'S FAMOUS CONEY ISLAND", "addr": "3746 SE Hawthorne", "x": -187.6, "z": -147.34, "n": SOUTH, "y": 3.52, "w": 8.6, "h": 0.74, "board": Color(0.93, 0.88, 0.74), "ink": Color(0.85, 0.07, 0.06), "neon": "CONEYS", "goods": "", "suite": "nicks", "heater": true},
	{"name": "BREAD AND INK CAFE", "addr": "3610 SE Hawthorne", "x": -317.3, "z": -147.72, "n": SOUTH, "y": 3.5, "w": 6.6, "h": 0.72, "board": Color(0.35, 0.11, 0.08), "ink": Color(1.0, 0.90, 0.68), "neon": "WAFFLES", "goods": "", "suite": "breadink"},
	{"name": "RED LIGHT CLOTHING EXCHANGE", "addr": "3590 SE Hawthorne", "x": -355.7, "z": -147.94, "n": SOUTH, "y": 3.5, "w": 10.0, "h": 0.74, "board": Color(0.58, 0.04, 0.07), "ink": Color(1.0, 0.94, 0.86), "neon": "VINTAGE", "goods": "", "suite": "redlight"},
	{"name": "JACKPOT RECORDS", "addr": "3574 SE Hawthorne", "x": -371.61, "z": -147.65, "n": SOUTH, "y": 3.5, "w": 6.4, "h": 0.74, "board": Color(0.05, 0.05, 0.07), "ink": Color(1.0, 0.80, 0.12), "neon": "VINYL", "goods": "", "suite": "jackpot"},
	{"name": "TENDER LOVING EMPIRE", "addr": "3541 SE Hawthorne", "x": -427.2, "z": -168.58, "n": NORTH, "y": 3.5, "w": 6.0, "h": 0.74, "board": Color(0.90, 0.87, 0.78), "ink": Color(0.90, 0.24, 0.18), "neon": "HANDMADE", "goods": "gifts"},
	{"name": "FRIED EGG I'M IN LOVE", "addr": "3549 SE Hawthorne", "x": -412.1, "z": -168.51, "n": NORTH, "y": 3.5, "w": 5.4, "h": 0.74, "board": Color(0.96, 0.78, 0.16), "ink": Color(0.10, 0.08, 0.07), "neon": "", "goods": ""},
	{"name": "HAWTHORNE\nGAME EXCHANGE", "addr": "1428 SE 36th", "x": -335.8, "z": -168.94, "n": NORTH, "y": 3.75, "w": 4.6, "h": 1.3, "board": Color(0.95, 0.38, 0.12), "ink": Color(0.55, 0.95, 0.98), "neon": "OPEN", "goods": "games", "oval": true},
	{"name": "PRESENTS OF MIND", "addr": "3633 SE Hawthorne", "x": -295.5, "z": -167.46, "n": NORTH, "y": 3.5, "w": 5.8, "h": 0.74, "board": Color(0.20, 0.12, 0.34), "ink": Color(1.0, 0.82, 0.30), "neon": "CARDS", "goods": "gifts"},
	{"name": "Fred Meyer", "addr": "3805 SE Hawthorne", "x": -62.0, "z": -167.74, "n": NORTH, "y": 3.75, "w": 8.0, "h": 1.2, "board": Color(0.86, 0.83, 0.75), "ink": Color(0.92, 0.07, 0.06), "neon": "", "goods": ""},
	{"name": "NEW SEASONS MARKET", "addr": "4034 SE Hawthorne", "x": 124.3, "z": -149.0, "n": SOUTH, "y": 4.5, "w": 9.6, "h": 1.0, "board": Color(0.18, 0.28, 0.14), "ink": Color(1.0, 0.95, 0.82), "neon": "", "goods": ""},
	{"name": "PEPINO'S MEXICAN GRILL", "addr": "3832 SE Hawthorne", "x": -106.7, "z": -147.55, "n": SOUTH, "y": 3.5, "w": 6.0, "h": 0.74, "board": Color(0.10, 0.42, 0.20), "ink": Color(1.0, 0.85, 0.22), "neon": "BURRITOS", "goods": "bottles"},
	{"name": "CHASE", "addr": "3902 SE Hawthorne", "bid": "1S1E01DA-8500-B1", "x": -17.4, "z": -147.14, "n": SOUTH, "y": 3.5, "w": 6.4, "h": 0.84, "board": Color(0.0, 0.369, 0.722), "ink": Color(1.0, 1.0, 1.0), "neon": "", "goods": ""},
	{"name": "RINGCRAFT", "addr": "4220 SE Hawthorne", "x": 259.1, "z": -146.08, "n": SOUTH, "y": 3.5, "w": 7.6, "h": 0.78, "board": Color(0.07, 0.07, 0.08), "ink": Color(0.97, 0.96, 0.92), "neon": "MUAY THAI", "goods": "", "accent": Color(0.96, 0.70, 0.16)},
	{"name": "THE PERFUME HOUSE", "addr": "3328 SE Hawthorne", "x": -628.4, "z": -141.13, "n": SOUTH, "y": 3.0, "w": 5.4, "h": 0.8, "board": Color(0.05, 0.05, 0.06), "ink": Color(0.94, 0.74, 0.34), "neon": "", "goods": "bottles"},
	{"name": "STEELY'S", "addr": "4343 SE Hawthorne", "x": 380.4, "z": -167.36, "n": NORTH, "y": 3.5, "w": 6.6, "h": 0.74, "board": Color(0.12, 0.13, 0.15), "ink": Color(1.0, 0.84, 0.44), "neon": "PUB", "goods": "bottles"},
	{"name": "FARMHOUSE KITCHEN THAI", "addr": "3354 SE Hawthorne", "x": -584.1, "z": -143.36, "n": SOUTH, "y": 3.5, "w": 6.4, "h": 0.74, "board": Color(0.16, 0.34, 0.48), "ink": Color(1.0, 0.62, 0.76), "neon": "THAI", "goods": "bottles"},
	{"name": "GOLD DUST MERIDIAN", "addr": "3267 SE Hawthorne", "x": -696.96, "z": -169.37, "n": NORTH, "y": 3.5, "w": 6.2, "h": 0.74, "board": Color(0.10, 0.08, 0.05), "ink": Color(1.0, 0.72, 0.18), "neon": "COCKTAILS", "goods": "bottles", "heater": true},
	{"name": "HOUSE OF VINTAGE", "addr": "3315 SE Hawthorne", "x": -651.6, "z": -173.95, "n": NORTH, "y": 3.5, "w": 7.0, "h": 0.84, "board": Color(0.10, 0.36, 0.40), "ink": Color(1.0, 0.72, 0.32), "neon": "VINTAGE", "goods": "gifts"},
	{"name": "FOOTWISE", "addr": "3426 SE Hawthorne", "x": -528.0, "z": -146.76, "n": SOUTH, "y": 3.5, "w": 5.0, "h": 0.74, "board": Color(0.10, 0.11, 0.12), "ink": Color(0.96, 0.97, 0.97), "neon": "", "goods": "shoes"},
	{"name": "¿POR QUÉ NO?", "addr": "4635 SE Hawthorne", "x": 623.2, "z": -166.18, "n": NORTH, "y": 3.5, "w": 5.6, "h": 0.84, "board": Color(0.05, 0.50, 0.56), "ink": Color(1.0, 0.80, 0.16), "neon": "TACOS", "goods": "bottles", "deck": -2.0, "heater": true},
	{"name": "THE SAPPHIRE HOTEL", "addr": "5008 SE Hawthorne", "x": 865.3, "z": -143.72, "n": SOUTH, "y": 3.5, "w": 6.2, "h": 0.78, "board": Color(0.04, 0.06, 0.16), "ink": Color(0.24, 0.48, 1.0), "neon": "COCKTAILS", "goods": "bottles"},
	{"name": "BARLEY MILL PUB", "addr": "1629 SE Hawthorne", "x": -2078.1, "z": -185.6, "n": NORTH, "y": 3.5, "w": 6.0, "h": 0.78, "board": Color(0.28, 0.16, 0.07), "ink": Color(1.0, 0.82, 0.42), "neon": "McMENAMINS", "goods": "bottles"},
]

## Interior rooms. w/d = room size, ceil = world y of the shell's first slab above the floor,
## door = doorway centre along the facade (+ is right as seen from the street).
const SUITES: Dictionary = {
	"bagdad":   {"kind": "theater", "w": 20.0, "d": 32.0, "ceil": 54.98, "door": 0.0,  "wall": Color(0.46, 0.17, 0.20), "floor": Color(0.40, 0.09, 0.12), "floor_pat": 5.0},
	"powells":  {"kind": "books",   "w": 8.9,  "d": 17.0, "ceil": 52.17, "door": 0.0,  "wall": Color(0.78, 0.72, 0.58), "floor": Color(0.47, 0.30, 0.16), "floor_pat": 4.0},
	"nicks":    {"kind": "pub",     "w": 11.6, "d": 15.0, "ceil": 53.12, "door": 0.0,  "wall": Color(0.72, 0.60, 0.38), "floor": Color(0.80, 0.76, 0.66), "floor_pat": 2.0, "neon": "CONEY ISLAND", "accent": Color(1.0, 0.14, 0.08)},
	"freshpot": {"kind": "cafe",    "w": 9.9,  "d": 13.0, "ceil": 52.15, "door": 2.2,  "wall": Color(0.60, 0.68, 0.58), "floor": Color(0.50, 0.33, 0.19), "floor_pat": 4.0, "neon": "FRESH POT", "menu": "THE FRESH POT\nESPRESSO\nCAPPUCCINO\nOAT LATTE\nCOLD BREW\nDRIP COFFEE"},
	"breadink": {"kind": "cafe",    "w": 14.0, "d": 13.0, "ceil": 51.82, "door": 2.0,  "wall": Color(0.86, 0.76, 0.54), "floor": Color(0.42, 0.25, 0.14), "floor_pat": 4.0, "neon": "WAFFLES", "menu": "BREAD AND INK\nYEAST WAFFLES\nEGGS BENEDICT\nBLINTZES\nHOUSE BURGER\nCOFFEE"},
	"redlight": {"kind": "vintage", "w": 14.0, "d": 15.0, "ceil": 51.67, "door": 0.0,  "wall": Color(0.70, 0.22, 0.24), "floor": Color(0.34, 0.24, 0.17), "floor_pat": 4.0, "neon": "RED LIGHT"},
	"jackpot":  {"kind": "records", "w": 7.3,  "d": 16.0, "ceil": 52.20, "door": 0.0,  "wall": Color(0.88, 0.83, 0.70), "floor": Color(0.24, 0.24, 0.26), "floor_pat": 2.0, "neon": "JACKPOT"},
}

const WOOD := Color(0.46, 0.28, 0.14)
const OAK := Color(0.62, 0.42, 0.23)
const MAHOGANY := Color(0.30, 0.11, 0.06)
const BRASS := Color(0.86, 0.64, 0.26)
const STEEL := Color(0.66, 0.68, 0.70)
const BLACK := Color(0.045, 0.045, 0.05)
const WARM := Color(1.0, 0.72, 0.38)
const BOOK_COLORS: Array[Color] = [
	Color(0.62, 0.10, 0.10), Color(0.10, 0.22, 0.48), Color(0.12, 0.38, 0.22), Color(0.86, 0.66, 0.18),
	Color(0.88, 0.84, 0.74), Color(0.36, 0.14, 0.40), Color(0.84, 0.36, 0.10), Color(0.08, 0.44, 0.48), Color(0.16, 0.13, 0.12),
]

const PAINT_CODE: String = """
shader_type spatial;
// Instance custom data: r = roughness, g = metallic, b = pattern
// (1 wood grain, 2 checker tile, 3 brick, 4 floor planks, 5 carpet)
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
		a *= 0.72 + 0.42 * vn(vec2(g.x * 2.2, g.y * 42.0)) + 0.10 * vn(g * 3.0);
	} else if (pat == 2) {
		vec2 c = floor(q / 0.42);
		a *= mix(0.12, 1.0, mod(c.x + c.y, 2.0));
	} else if (pat == 3) {
		vec2 b = q / vec2(0.24, 0.08);
		b.x += 0.5 * mod(floor(b.y), 2.0);
		vec2 f = fract(b);
		float mortar = max(step(f.x, 0.05), step(f.y, 0.12));
		a = mix(a * (0.72 + 0.5 * h21(floor(b))), vec3(0.42, 0.39, 0.35), mortar);
	} else if (pat == 4) {
		vec2 b = vec2(q.x / 0.13, q.y / 1.9);
		b.y += h21(vec2(floor(b.x), 3.0));
		a *= (0.70 + 0.42 * h21(floor(b))) * (0.84 + 0.30 * vn(vec2(q.x * 46.0, q.y * 3.0)));
		a *= 1.0 - 0.55 * step(fract(b.x), 0.05);
	} else if (pat == 5) {
		vec2 c = abs(fract(q / 0.9) - 0.5);
		float d = smoothstep(0.03, 0.0, abs(c.x + c.y - 0.34));
		a = mix(a * (0.8 + 0.4 * vn(q * 60.0)), vec3(0.62, 0.38, 0.10), d * 0.7);
	}
	ALBEDO = a;
	ROUGHNESS = rough;
	METALLIC = v_c.g;
	EMISSION = a * vec3(1.0, 0.80, 0.56) * fill;
}
"""

const GLOW_CODE: String = """
shader_type spatial;
// Instance custom data: r = strength (0 reads as 1, e.g. lettering), b = 1 for the movie screen
uniform float energy = 0.75;
varying vec3 v_p;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
void vertex() {
	v_p = VERTEX;
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 c = COLOR.rgb;
	float k = v_c.r > 0.0 ? v_c.r : 1.0;
	if (v_c.b > 0.5) {
		// Black-and-white night drive: moon, skyline, road; gate weave and flicker
		vec2 p = v_p.xy + vec2(0.0, 0.002 * sin(TIME * 23.0));
		float lum = 0.20 + 0.25 * smoothstep(-0.05, 0.5, p.y);
		lum = max(lum, smoothstep(0.075, 0.066, length((p - vec2(0.27, 0.26)) * vec2(2.4, 1.0))));
		float col = floor((p.x + TIME * 0.012) * 22.0);
		float roof = -0.02 + 0.26 * h21(vec2(col, 5.0));
		if (p.y < roof && p.y > -0.12) {
			vec2 w = floor(vec2((p.x + TIME * 0.012) * 88.0, p.y * 46.0));
			lum = 0.05 + 0.75 * step(0.72, h21(w)) * step(0.3, fract((p.x + TIME * 0.012) * 88.0));
		}
		if (p.y <= -0.12) {
			float z = 0.10 / max(-0.10 - p.y, 0.012);
			float rx = p.x * z;
			lum = abs(rx) < 0.16 ? 0.20 : 0.09;
			lum += 0.7 * step(abs(rx), 0.008) * step(0.5, fract(z * 1.3 + TIME * 1.6));
		}
		lum *= 0.94 + 0.06 * h21(vec2(floor(TIME * 24.0), 1.0));
		c *= lum;
	}
	ALBEDO = c * 0.35;
	EMISSION = c * energy * k;
	ROUGHNESS = 0.35;
}
"""

const MURAL_CODE: String = """
shader_type spatial;
uniform int style = 0;
uniform float fill = 0.0;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + vec2(1, 1)), f.x), f.y);
}
vec3 pal(float t) { return 0.52 + 0.46 * cos(6.2831 * (t + vec3(0.02, 0.36, 0.68))); }
void fragment() {
	vec2 p = vec2(UV.x * 4.0, 1.0 - UV.y);
	vec3 c;
	if (style == 0) {
		// Looping bands and blooms on black (SE 36th)
		vec2 w = p * 2.2 + 0.8 * vec2(vn(p * 1.7), vn(p * 1.7 + 9.0));
		float r = length(fract(w * 0.5) - 0.5);
		float b = floor(r * 9.0);
		c = pal(h21(floor(w * 0.5)) + b * 0.17);
		c = mix(c, vec3(0.03), step(fract(r * 9.0), 0.16));
		c = mix(c, vec3(0.97, 0.80, 0.16), step(r, 0.06));
	} else {
		// Dusk forest with one big rooted tree (SE 40th)
		c = mix(vec3(0.93, 0.50, 0.36), vec3(0.24, 0.46, 0.50), p.y);
		for (int i = 0; i < 3; i++) {
			float f = float(i);
			float ridge = 0.62 - 0.15 * f + 0.12 * vn(vec2(p.x * (1.5 + f) + f * 7.0, f));
			float tx = p.x * (7.0 + 3.0 * f);
			ridge += 0.13 * (1.0 - abs(fract(tx) - 0.5) * 2.0) * h21(vec2(floor(tx), f));
			c = mix(c, vec3(0.20, 0.38, 0.30) * (1.0 - 0.28 * f), step(p.y, ridge));
		}
		float dx = p.x - 2.75 + 0.06 * sin(p.y * 9.0);
		float half_w = 0.13 + 0.55 * exp(-p.y * 9.0) + 0.5 * smoothstep(0.68, 1.1, p.y);
		float bark = 0.7 + 0.5 * vn(vec2(dx * 34.0, p.y * 5.0));
		c = mix(c, vec3(0.20, 0.12, 0.08) * bark, step(abs(dx), half_w * (0.72 + 0.5 * vn(vec2(dx * 11.0, p.y * 3.0)))));
	}
	ALBEDO = c * c * 0.9;
	ROUGHNESS = 0.85;
	EMISSION = ALBEDO * fill;
}
"""

var stats: Dictionary = {}
var street_points: Array = []      # [name, Vector3 centre, radius] of everything standing on a sidewalk
var hero_replaced_bids: Array[String] = []   # BLDG_IDs that have their own hero model; set before setup()
var suite_info: Dictionary = {}    # suite key -> {frame, w, d, h, ow, oh, door, obb, solids}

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
var _mural_mats: Array[ShaderMaterial] = []
var _font: Font
var _text_cache: Dictionary = {}
var _lights: Array[OmniLight3D] = []
var _light_peaks: Array[float] = []
var _tick: float = 0.0
var _last_k: float = -1.0

# Drawing state: current batch, its local transform, and the room box that pieces must stay inside
var _b: Batch
var _t: Transform3D = Transform3D.IDENTITY
var _room: AABB
var _bounded: bool = false
var _door_x: float = 0.0
var _solids: Array = []


## Everything that shares one origin and one cull distance, grouped by mesh + material.
class Batch:
	var label: String
	var frame: Transform3D
	var cull: float
	var paint: ShaderMaterial
	var groups: Dictionary = {}     # "box" / "cyl" / "ball" / "gbox" / "gcyl" / "gball" / "glass" -> [xf, colour, custom]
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

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary) -> void:
	if wd == null or wx == null:
		push_warning("HawthorneRealBusinesses: WorldData / WeatherLightingController missing")
		return
	if _wd != null:
		return   # Already built
	_wd = wd
	_wx = wx
	_rng.seed = 97214
	for key: String in ["businesses", "signs", "neon_signs", "window_displays", "heaters", "decks",
			"murals", "interiors", "instances", "out_of_bounds_dropped", "street_props_skipped", "hero_skipped"]:
		stats[key] = 0

	_collect(instances_dict)
	_build_resources()
	for shop: Dictionary in SHOPS:
		if not hero_replaced_bids.has(String(shop.get("bid", ""))):
			_build_shop(shop)
	_build_murals()
	_build_fred_meyer_panels()
	for b: Batch in _batches:
		_commit(b)
	_batches.clear()
	_cells.clear()
	_text_cache.clear()
	_apply_ramp(true)

	print("  HawthorneRealBusinesses: %d businesses, %d signs, %d neons, %d window displays, %d heaters, %d decks, %d murals | %d interiors, %d batched pieces, %d dropped out of bounds, %d left to hero landmarks" % [
		stats["businesses"], stats["signs"], stats["neon_signs"], stats["window_displays"], stats["heaters"],
		stats["decks"], stats["murals"], stats["interiors"], stats["instances"], stats["out_of_bounds_dropped"], stats["hero_skipped"]])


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
	_room_paint.set_shader_parameter("fill", lerpf(0.16, 0.38, k))
	_street_paint.set_shader_parameter("fill", lerpf(0.0, 0.07, k))
	for m in _mural_mats:
		m.set_shader_parameter("fill", 0.10 * k)
	for i in range(_lights.size()):
		_lights[i].light_energy = _light_peaks[i] * lerpf(0.35, 1.0, k)


func _collect(inst: Dictionary) -> void:
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Array in inst.get(key, []):
			if float(r[1]) > -225.0 and float(r[1]) < -90.0:
				_obbs.append(r)
	# Existing sidewalk furniture that heaters and decks must keep clear of
	for key: String in ["broadleaves", "conifers", "streetlights", "power_poles", "hydrants_3d", "bike_racks",
			"trimet_poles", "signal_gantries", "signs_stop", "signs_speed20", "signs_pedbike", "signs_streetname"]:
		for p: Array in inst.get(key, []):
			if float(p[2]) > -175.0 and float(p[2]) < -115.0:
				_obstacles.append(Vector2(float(p[0]), float(p[2])))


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
	_glass_mat.albedo_color = Color(0.72, 0.84, 0.86, 0.10)
	_glass_mat.roughness = 0.04
	_glass_mat.metallic_specular = 0.6
	var ms := Shader.new()
	ms.code = MURAL_CODE
	for i in range(2):
		var mm := ShaderMaterial.new()
		mm.shader = ms
		mm.set_shader_parameter("style", i)
		_mural_mats.append(mm)
	if not OS.has_feature("web"):
		var sf := SystemFont.new()
		sf.font_names = PackedStringArray(["Avenir Next Condensed", "Arial Narrow", "Helvetica Neue", "Arial", "sans-serif"])
		sf.font_weight = 700
		_font = sf
	else:
		_font = ThemeDB.fallback_font


# =============================================================================
# GEOMETRY HELPERS
# =============================================================================

## Smallest building record whose footprint contains p; [] when there is none.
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


func _curb_z(x: float, north: bool) -> float:
	var line := CURB_N if north else CURB_S
	if x <= line[0].x:
		return line[0].y
	for i in range(1, line.size()):
		if x <= line[i].x:
			return lerpf(line[i - 1].y, line[i].y, (x - line[i - 1].x) / (line[i].x - line[i - 1].x))
	return line[line.size() - 1].y


## True when a footprint (world centre, half extents along X/Z) is fully behind the curb, outside
## every building, and clear of existing street furniture.
func _sidewalk_ok(c: Vector3, half: Vector2, north: bool) -> bool:
	var curb := _curb_z(c.x, north)
	if HawthorneBelmontNightlife.hero_blocks(Rect2(c.x - half.x, c.z - half.y, half.x * 2.0, half.y * 2.0)):
		return false      # would stand on a hero plaza or its stairs
	if north and c.z + half.y > curb - CURB_MARGIN:
		return false
	if not north and c.z - half.y < curb + CURB_MARGIN:
		return false
	for o in _obstacles:
		if absf(o.x - c.x) < half.x + 0.3 and absf(o.y - c.z) < half.y + 0.3:
			return false
	return true


## World XZ box around a local rectangle: x0..x1 along the facade, z0..z1 out from it (negative = into the building).
func _area(f: Transform3D, x0: float, x1: float, z0: float, z1: float) -> Rect2:
	var a := f * Vector3(x0, 0.0, z0)
	var b := f * Vector3(x1, 0.0, z1)
	return Rect2(a.x, a.z, b.x - a.x, b.z - a.z).abs()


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


func _street_cell(p: Vector3, patio: bool = false) -> Batch:
	var cell := Vector2i(int(floor(p.x / STREET_CELL)), int(floor(p.z / STREET_CELL)))
	var key := "%s_%d_%d" % ["Patio" if patio else "Street", cell.x, cell.y]
	if not _cells.has(key):
		var o := Vector3((cell.x + 0.5) * STREET_CELL, p.y, (cell.y + 0.5) * STREET_CELL)
		_cells[key] = _new_batch(key, Transform3D(Basis.IDENTITY, o), PATIO_CULL if patio else SIGN_CULL, _street_paint)
	return _cells[key]


## Draw into the street cell that owns this facade, with `frame` as the local frame. `patio`: small sidewalk pieces,
## which share a batch with the shorter draw distance.
func _use_street(frame: Transform3D, patio: bool = false) -> void:
	_b = _street_cell(frame.origin, patio)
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


func _gball(p: Vector3, s: Vector3, col: Color, k: float = 1.0) -> void:
	_piece("gball", Transform3D(Basis.from_scale(s), p), col, Color(k, 0.0, 0.0))


func _glass(p: Vector3, s: Vector3, rot: Basis = Basis.IDENTITY) -> void:
	_piece("glass", Transform3D(rot * Basis.from_scale(s), p), Color.WHITE, Color(0, 0, 0))


## Collider for open_shells(), in suite space. Enforces a 2.0m obstacle-free entry foyer inside the door.
func _solid(p: Vector3, s: Vector3) -> void:
	var xf := _t * Transform3D(Basis.IDENTITY, p)
	if _bounded:
		var box := xf * AABB(-s * 0.5, s)
		var foyer := AABB(Vector3(_door_x - DOOR_W * 0.5 - 0.20, 0.0, -2.05), Vector3(DOOR_W + 0.40, 2.40, 1.85))
		if box.intersects(foyer):
			return
	_solids.append([xf, s])


## Run `draw` with the local frame moved to p and turned by yaw.
func _at(p: Vector3, yaw: float, draw: Callable) -> void:
	var saved := _t
	_t = _t * Transform3D(Basis(Vector3.UP, yaw), p)
	draw.call()
	_t = saved


## Raised lettering, centred on p, facing local +Z, fitted into max_w x cap_h (per line).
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
		push_warning("HawthorneRealBusinesses: no glyphs for " + label)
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
# STOREFRONT SIGNS & SIDEWALK
# =============================================================================

func _build_shop(shop: Dictionary) -> void:
	var n: Vector3 = shop["n"]
	var x: float = shop["x"]
	var z: float = shop["z"]
	# V16 hero landmarks (shell_cut / shell_cuts + 1.5 m) bring their own storefronts. The box covers the sign board, the
	# neon blade beside it and the display case; decks and heaters are tested one by one in _sidewalk_ok()
	var reach := maxf(float(shop["w"]) * 0.5 + 0.40, 3.25)
	if HawthorneBelmontNightlife.hero_blocks(_area(_facade_frame(x, z, n, 0.0), -reach, reach, -0.3, 1.8)):
		stats["hero_skipped"] += 1
		return
	var obb := _obb_at(Vector2(x - n.x * 1.5, z - n.z * 1.5), 0.3)
	if obb.is_empty():
		push_warning("HawthorneRealBusinesses: no building behind %s, skipped" % shop["name"])
		return
	var frame := _facade_frame(x, z, n, _wd.sample_height(x, z))
	stats["businesses"] += 1
	_use_street(frame)
	# On low buildings the sign has to stand clear of the eave, which overhangs the wall by 0.42 m
	var eave := float(obb[6]) - (0.6 if obb.size() == 7 else 0.0) - frame.origin.y
	_build_sign(shop, 0.47 if eave < float(shop["y"]) + float(shop["h"]) * 0.5 + 0.1 else 0.0)
	if String(shop.get("goods", "")) != "":
		_build_window_display(String(shop["goods"]), float(shop.get("display_z", 0.0)))
	_build_sidewalk(shop, frame)
	if shop.has("suite"):
		var sx: float = shop.get("suite_x", x)
		var street := _facade_frame(sx, z, n, _wd.sample_height(sx, z))
		var room: Dictionary = SUITES[String(shop["suite"])]
		var half_w := float(room["w"]) * 0.5
		if HawthorneBelmontNightlife.hero_blocks(_area(street, -half_w, half_w, -float(room["d"]), 0.0)):
			stats["hero_skipped"] += 1
		else:
			_build_suite(String(shop["suite"]), street, obb)


func _build_sign(shop: Dictionary, out: float) -> void:
	var w: float = shop["w"]
	var h: float = shop["h"]
	var c := Vector3(0.0, shop["y"], 0.17 + out)
	var board: Color = shop["board"]
	var ink: Color = shop["ink"]
	var face := c.z + 0.155
	if out > 0.0:
		for e: float in [-0.4, 0.4]:
			_box(Vector3(w * e, c.y - h * 0.5 + 0.06, out * 0.5 + 0.02), Vector3(0.05, 0.05, out + 0.04), BLACK, 0.0, 0.4, 0.5)
	if shop.get("oval", false):
		var lay := Basis(Vector3.RIGHT, PI * 0.5)
		_piece("cyl", Transform3D(Basis(Vector3(w + 0.2, 0, 0), Vector3(0, 0, 0.26), Vector3(0, -h - 0.2, 0)), c), Color(0.10, 0.48, 0.55), Color(0.5, 0, 0))
		_piece("cyl", Transform3D(Basis(Vector3(w, 0, 0), Vector3(0, 0, 0.30), Vector3(0, -h, 0)), c), board, Color(0.5, 0, 0))
		_cyl(Vector3(0.0, c.y - h * 0.5, 0.08), 0.05, 0.16, BLACK, 0.5, 0.5, lay)
		_text(shop["name"], Vector3(0.0, c.y, face), h * 0.26, w * 0.78, ink, 0.42)
	else:
		_box(c, Vector3(w + 0.14, h + 0.12, 0.24), board.darkened(0.45), 0.0, 0.5)
		_box(c, Vector3(w, h, 0.30), board, 0.0, 0.55)
		if shop.has("accent"):
			_box(c + Vector3(-w * 0.38, 0, 0.004), Vector3(w * 0.24, h, 0.30), shop["accent"], 0.0, 0.5)
			_text(shop["name"], Vector3(w * 0.12, c.y, face), h * 0.62, w * 0.66, ink, 0.42)
		else:
			_text(shop["name"], Vector3(0.0, c.y, face), h * 0.66, w - 0.5, ink, 0.42)
		# Gooseneck lamps over the board
		var lamps := maxi(2, int(w / 2.4))
		for i in range(lamps):
			var lx := (float(i) + 0.5) / lamps * w - w * 0.5
			_box(Vector3(lx, c.y + h * 0.5 + 0.20, 0.34 + out), Vector3(0.03, 0.03, 0.55), BLACK, 0.0, 0.4, 0.6)
			_cyl(Vector3(lx, c.y + h * 0.5 + 0.15, 0.60 + out), 0.10, 0.09, BLACK, 0.4, 0.6)
			_gcyl(Vector3(lx, c.y + h * 0.5 + 0.10, 0.60 + out), 0.07, 0.02, WARM, 1.2)
	stats["signs"] += 1

	var neon: String = shop.get("neon", "")
	if neon != "":
		# Projecting neon blade beside the board, bottom edge above 2.6 m
		var bx := w * 0.5 + 0.30
		var by := maxf(float(shop["y"]), 2.90)
		var bz := 0.70 + out
		_box(Vector3(bx, by, bz), Vector3(0.10, 0.52, 1.18), BLACK, 0.0, 0.4, 0.3)
		_box(Vector3(bx - 0.10, by, 0.17 + out), Vector3(0.22, 0.08, 0.08), BLACK)
		for s: float in [-1.0, 1.0]:
			_text(neon, Vector3(bx + s * 0.06, by, bz), 0.24, 1.02, ink if ink.s > 0.25 else Color(1.0, 0.25, 0.2), 1.0, s * PI * 0.5)
			for e: float in [-0.22, 0.22]:
				_gbox(Vector3(bx + s * 0.06, by + e, bz), Vector3(0.02, 0.02, 1.08), ink, 0.8)
		stats["neon_signs"] += 1


## Glass display case against the wall, left of centre, with three lit shelves.
func _build_window_display(goods: String, z_offset: float = 0.0) -> void:
	_at(Vector3(0.0, 0.0, z_offset), 0.0, func() -> void:
		var w := 2.5
		var d := 0.42
		var cx := -2.0
		_box(Vector3(cx, 0.24, d * 0.5), Vector3(w, 0.48, d), WOOD, 1.0)
		_box(Vector3(cx, 2.14, d * 0.5), Vector3(w, 0.08, d), WOOD, 1.0)
		_box(Vector3(cx, 1.28, 0.21), Vector3(w - 0.1, 1.64, 0.02), Color(0.86, 0.80, 0.68))
		for sx: float in [-1.0, 1.0]:
			_box(Vector3(cx + sx * (w * 0.5 - 0.03), 1.28, d * 0.5), Vector3(0.06, 1.64, d), WOOD, 1.0)
		_gbox(Vector3(cx, 2.08, d - 0.06), Vector3(w - 0.2, 0.025, 0.03), WARM, 1.1)
		for s in range(3):
			var y := 0.50 + 0.52 * s
			_box(Vector3(cx, y, 0.31), Vector3(w - 0.12, 0.025, 0.18), OAK, 1.0)
			var x := cx - w * 0.5 + 0.18
			while x < cx + w * 0.5 - 0.18:
				x += _display_item(goods, Vector3(x, y + 0.013, 0.31))
		_glass(Vector3(cx, 1.28, d - 0.01), Vector3(w - 0.1, 1.64, 0.012))
	)
	stats["window_displays"] += 1


## One shelf item standing at p; returns the spacing to the next one.
func _display_item(goods: String, p: Vector3) -> float:
	var c: Color = BOOK_COLORS[_rng.randi() % BOOK_COLORS.size()]
	match goods:
		"bottles":
			var h := _rng.randf_range(0.20, 0.28)
			_gcyl(p + Vector3(0, h * 0.5, 0), 0.035, h, c.lightened(0.25), 0.30)
			_cyl(p + Vector3(0, h + 0.04, 0), 0.013, 0.08, BLACK)
			return 0.13
		"shoes":
			for s: float in [-0.05, 0.05]:
				_box(p + Vector3(s, 0.02, 0), Vector3(0.08, 0.04, 0.17), Color(0.92, 0.91, 0.88))
				_box(p + Vector3(s, 0.07, -0.02), Vector3(0.075, 0.08, 0.12), c)
			return 0.32
		"games":
			_box(p + Vector3(0, 0.10, 0), Vector3(0.14, 0.19, 0.03), c, 0.0, 0.35)
			_gbox(p + Vector3(0, 0.11, 0.017), Vector3(0.10, 0.10, 0.004), c.lightened(0.45), 0.5)
			return 0.18
	var k := _rng.randi() % 3
	if k == 0:
		_cyl(p + Vector3(0, 0.07, 0), 0.05, 0.14, c.lightened(0.2), 0.3)
	elif k == 1:
		_box(p + Vector3(0, 0.10, 0), Vector3(0.15, 0.20, 0.02), c.lightened(0.15))
	else:
		_ball(p + Vector3(0, 0.07, 0), Vector3(0.13, 0.14, 0.13), c.lightened(0.25), 0.3)
	return 0.24


func _build_sidewalk(shop: Dictionary, frame: Transform3D) -> void:
	_use_street(frame, true)
	var n: Vector3 = shop["n"]
	var north := n.z > 0.5
	var has_suite := shop.has("suite")
	var suite_door := float(SUITES[String(shop["suite"])]["door"]) if has_suite and SUITES.has(String(shop["suite"])) else 999.0
	if shop.has("deck"):
		var len := 4.0
		var dep := 1.25
		var dx := float(shop["deck"])
		var c := frame * Vector3(dx, 0.0, 0.10 + dep * 0.5)
		var door_ok := (not has_suite) or absf(dx - suite_door) >= len * 0.5 + DOOR_W * 0.5 + 0.45
		if door_ok and _sidewalk_ok(c, Vector2(len * 0.5, dep * 0.5), north):
			_build_deck(dx, len, dep)
			street_points.append([shop["name"] + " deck", c, Vector2(len * 0.5, dep * 0.5)])
			stats["decks"] += 1
		else:
			stats["street_props_skipped"] += 1
	if shop.get("heater", false):
		for hx: float in [3.6, 4.4, -4.6, 2.9, -3.6]:
			if has_suite and absf(hx - suite_door) < DOOR_W * 0.5 + 1.25:
				continue
			var hc := frame * Vector3(hx, 0.0, 0.75)
			if _sidewalk_ok(hc, Vector2(0.42, 0.42), north):
				_build_heater(Vector3(hx, 0.17, 0.75))
				street_points.append([shop["name"] + " heater", hc, Vector2(0.42, 0.42)])
				stats["heaters"] += 1
				return
		stats["street_props_skipped"] += 1


func _build_heater(p: Vector3) -> void:
	_cyl(p + Vector3(0, 0.22, 0), 0.21, 0.44, STEEL, 0.3, 0.8)
	_cyl(p + Vector3(0, 1.05, 0), 0.035, 1.3, STEEL, 0.3, 0.8)
	_gcyl(p + Vector3(0, 1.80, 0), 0.10, 0.24, Color(1.0, 0.32, 0.06), 1.1)
	_cyl(p + Vector3(0, 1.95, 0), 0.40, 0.035, STEEL, 0.25, 0.9)
	_cyl(p + Vector3(0, 1.99, 0), 0.20, 0.05, STEEL, 0.25, 0.9)


func _build_deck(cx: float, len: float, dep: float) -> void:
	var zc := 0.10 + dep * 0.5
	_box(Vector3(cx, 0.17, zc), Vector3(len, 0.16, dep), Color(0.50, 0.34, 0.20), 4.0, 0.8)
	# Planter rail along the street edge, open at the ends
	_box(Vector3(cx, 0.48, zc + dep * 0.5 - 0.11), Vector3(len, 0.46, 0.20), Color(0.40, 0.25, 0.13), 1.0, 0.8)
	var i := 0
	while i < int(len / 0.24):
		var px := cx - len * 0.5 + 0.14 + 0.24 * i
		_ball(Vector3(px, 0.78, zc + dep * 0.5 - 0.11), Vector3(0.28, _rng.randf_range(0.22, 0.36), 0.18), Color(0.16, 0.36, 0.13))
		if i % 2 == 0:
			_ball(Vector3(px, 0.93, zc + dep * 0.5 - 0.09), Vector3(0.09, 0.09, 0.09), Color(0.86, 0.24, 0.34))
		i += 1
	for s: float in [-1.0, 1.0]:
		_at(Vector3(cx + s * len * 0.25, 0.25, 0.52), 0.0, func() -> void:
			_table(0.30, 0.74, OAK)
			_stool(Vector3(-0.58, 0, 0), 0.46, BLACK)
			_stool(Vector3(0.58, 0, 0), 0.46, BLACK))


func _build_murals() -> void:
	# [wall x, z centre, normal x, width, height]: both walls are painted in the 2025 Street View set
	var mural := -1       # the style goes with the wall, whichever walls are left out
	for spec: Array in [[-340.2, -174.2, -1.0, 9.6, 2.4], [52.6, -180.4, 1.0, 12.0, 3.0]]:
		mural += 1
		var n := Vector3(spec[2], 0, 0)
		if _obb_at(Vector2(float(spec[0]) - n.x * 1.5, float(spec[1])), 0.3).is_empty():
			continue
		var wall := _facade_frame(float(spec[0]), float(spec[1]), n, 0.0)
		if HawthorneBelmontNightlife.hero_blocks(_area(wall, -float(spec[3]) * 0.5, float(spec[3]) * 0.5, 0.0, 0.3)):
			stats["hero_skipped"] += 1
			continue
		var q := QuadMesh.new()
		q.size = Vector2(spec[3], spec[4])
		var mi := MeshInstance3D.new()
		mi.name = "Mural_%d" % mural
		mi.mesh = q
		mi.material_override = _mural_mats[mural]
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = SIGN_CULL
		mi.visibility_range_end_margin = 12.0
		var g := _wd.sample_height(spec[0], spec[1])
		mi.transform = _facade_frame(float(spec[0]) + n.x * 0.24, spec[1], n, g + float(spec[4]) * 0.5 + 0.25)
		add_child(mi)
		stats["murals"] += 1


## Fred Meyer's Chavez wall: brick base, pale green band, green and orange panels above.
func _build_fred_meyer_panels() -> void:
	var z := -172.0
	var i := 0
	while z > -236.0:
		var f := _facade_frame(-53.4, z, Vector3(1, 0, 0), _wd.sample_height(-53.4, z))
		if HawthorneBelmontNightlife.hero_blocks(_area(f, -3.5, 3.95, 0.0, 0.3)):
			z -= 7.0
			i += 1
			continue
		_use_street(f)
		_box(Vector3(0, 0.45, 0.12), Vector3(7.0, 0.90, 0.24), Color(0.42, 0.20, 0.13), 3.0, 0.8)
		_box(Vector3(0, 1.62, 0.11), Vector3(6.0, 1.36, 0.22), Color(0.66, 0.72, 0.42))
		_box(Vector3(0, 3.72, 0.11), Vector3(6.0, 2.70, 0.22), Color(0.90, 0.48, 0.22) if i % 3 == 0 else Color(0.45, 0.50, 0.20))
		_box(Vector3(3.5, 3.0, 0.11), Vector3(0.9, 4.2, 0.22), Color(0.84, 0.81, 0.73))
		z -= 7.0
		i += 1


# =============================================================================
# SUITES (WALK-IN INTERIORS)
# =============================================================================

func _build_suite(key: String, street: Transform3D, obb: Array) -> void:
	var s: Dictionary = SUITES[key]
	var w: float = s["w"]
	var d: float = s["d"]
	# Shrink until the back corners are inside the building's rotated footprint
	for _i in range(40):
		var ok := true
		for sx: float in [-1.0, 1.0]:
			var c := street * Vector3(sx * w * 0.5, 0, -d)
			var l := _to_obb(obb, Vector2(c.x, c.z))
			if absf(l.x) > float(obb[2]) * 0.5 - 0.1 or absf(l.y) > float(obb[3]) * 0.5 - 0.1:
				ok = false
		if ok:
			break
		w -= 0.1
		d -= 0.2
	# Floor sits above the terrain everywhere (PlayerController clamps feet to terrain + 0.14)
	var fy := -INF
	for ix in range(5):
		for iz in range(7):
			var p := street * Vector3((ix / 4.0 - 0.5) * w, 0, -d * iz / 6.0)
			fy = maxf(fy, _wd.sample_height(p.x, p.z) + 0.15)
	var frame := street
	frame.origin.y = fy
	var h: float = float(s["ceil"]) - 0.06 - fy
	var ow := w - 0.7
	var oh := minf(h - 0.12, 2.75)
	var door := float(s["door"])

	# Dynamic terrain-matched smooth entry ramp from sidewalk up to shop floor fy
	var door_world := street * Vector3(door, 0.0, 0.90)
	var front_y := _wd.sample_height(door_world.x, door_world.z)
	var ramp_drop := maxf(0.18, fy - front_y + 0.08)
	var north := street.basis.z.z > 0.5
	var avail_sw := maxf(1.10, absf(_curb_z(door_world.x, north) - street.origin.z) - CURB_MARGIN)
	var ramp_len := clampf(ramp_drop / tan(deg_to_rad(14.0)), 1.15, minf(2.05, avail_sw))

	# Room shell: visible from as far as the sign, so an opened storefront never looks hollow
	_b = _new_batch("Shell_" + key, frame, SIGN_CULL, _room_paint)
	_t = Transform3D.IDENTITY
	_bounded = false
	_door_x = door
	_solids = []
	var wall: Color = s["wall"]
	_box(Vector3(0, -0.05, -d * 0.5 - 0.02), Vector3(w, 0.10, d - 0.04), s["floor"], s["floor_pat"], 0.45 if float(s["floor_pat"]) != 5.0 else 0.95)
	_box(Vector3(0, h + 0.02, -d * 0.5 - 0.14), Vector3(w, 0.05, d - 0.28), Color(0.80, 0.76, 0.68), 0.0, 0.95)
	_box(Vector3(0, h * 0.5, -d + 0.04), Vector3(w, h, 0.08), wall)
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(sx * (w * 0.5 - 0.04), h * 0.5, -d * 0.5 - 0.14), Vector3(0.08, h, d - 0.28), wall)
		_box(Vector3(sx * (w * 0.5 - 0.09), 0.50, -d * 0.5 - 0.16), Vector3(0.03, 1.0, d - 0.34), WOOD.darkened(0.15), 1.0)
		_box(Vector3(sx * (w * 0.5 + ow * 0.5) * 0.5, h * 0.5, -0.31), Vector3((w - ow) * 0.5, h, 0.06), wall)
	_box(Vector3(0, (h + oh) * 0.5, -0.31), Vector3(ow, h - oh, 0.06), wall)
	_build_storefront(ow, oh, door, ramp_len, ramp_drop)

	_b = _new_batch("Interior_" + key, frame, INTERIOR_CULL, _room_paint)
	_room = AABB(Vector3(-w * 0.5, -0.001, -d), Vector3(w, h + 0.002, d - 0.30)).grow(0.001)
	_bounded = true
	match String(s["kind"]):
		"theater": _fill_theater(w, d, h)
		"books": _fill_books(w, d, h)
		"pub": _fill_pub(s, w, d, h)
		"cafe": _fill_cafe(s, w, d, h)
		"vintage": _fill_vintage(s, w, d, h)
		"records": _fill_records(s, w, d, h)
	_bounded = false
	_t = Transform3D.IDENTITY

	var n_lights := 3 if d > 20.0 else 2
	for i in range(n_lights):
		_add_light(frame * Vector3(0, h - 0.5, -d * (i + 0.5) / n_lights), 2.4 if key != "bagdad" else 5.0, maxf(w, d / n_lights) * 0.66 + 1.5)
	# Interior ReflectionProbe stops exterior blue sky-ambient from bleeding through roofs into walk-in shops!
	var probe := ReflectionProbe.new()
	probe.name = "InteriorProbe_" + key
	probe.transform = frame * Transform3D(Basis.IDENTITY, Vector3(0.0, h * 0.5, -d * 0.5))
	probe.size = Vector3(w + 0.4, h + 0.4, d + 0.4)
	probe.interior = true
	probe.ambient_mode = ReflectionProbe.AMBIENT_COLOR
	probe.ambient_color = Color(0.26, 0.21, 0.16)
	probe.ambient_color_energy = 0.36
	probe.intensity = 0.55
	probe.update_mode = ReflectionProbe.UPDATE_ONCE
	add_child(probe)
	suite_info[key] = {"frame": frame, "w": w, "d": d, "h": h, "ow": ow, "oh": oh, "door": door, "ramp_len": ramp_len, "ramp_drop": ramp_drop, "solids": _solids}
	stats["interiors"] += 1


func _add_light(p: Vector3, peak: float, radius: float) -> void:
	var l := OmniLight3D.new()
	l.position = p
	l.light_color = Color(1.0, 0.80, 0.56)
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
	var dh := minf(2.26, oh - 0.10)
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(sx * (ow * 0.5 - 0.04), oh * 0.5, -0.17), Vector3(0.08, oh, 0.34), metal, 0.0, 0.4, 0.3)
		_box(Vector3(door + sx * (DOOR_W * 0.5 + 0.04), oh * 0.5, z), Vector3(0.08, oh, 0.12), metal, 0.0, 0.4, 0.3)
	_box(Vector3(0, oh - 0.05, -0.17), Vector3(ow, 0.10, 0.34), metal, 0.0, 0.4, 0.3)
	_box(Vector3(door, dh + 0.03, z), Vector3(DOOR_W, 0.06, 0.10), metal, 0.0, 0.4, 0.3)
	if oh - dh > 0.18:
		_glass(Vector3(door, (dh + 0.06 + oh - 0.10) * 0.5, z), Vector3(DOOR_W, oh - dh - 0.16, 0.015))
	# Glazed runs either side of the generous >= 1.80m unobstructed doorway
	for run: Vector2 in [Vector2(-ow * 0.5 + 0.08, door - DOOR_W * 0.5 - 0.08), Vector2(door + DOOR_W * 0.5 + 0.08, ow * 0.5 - 0.08)]:
		var rw := run.y - run.x
		if rw < 0.3:
			continue
		var mid := (run.x + run.y) * 0.5
		_box(Vector3(mid, 0.22, z), Vector3(rw, 0.44, 0.14), WOOD.darkened(0.3), 1.0)
		_box(Vector3(mid, dh + 0.03, z), Vector3(rw, 0.05, 0.10), metal, 0.0, 0.4, 0.3)
		var panes := maxi(1, int(round(rw / 1.9)))
		for i in range(1, panes):
			_box(Vector3(run.x + rw * i / panes, oh * 0.5 + 0.2, z), Vector3(0.05, oh - 0.4, 0.10), metal, 0.0, 0.4, 0.3)
		_glass(Vector3(mid, (0.44 + oh - 0.1) * 0.5, z), Vector3(rw, oh - 0.54, 0.015))
		_solid(Vector3(mid, oh * 0.5, z), Vector3(maxf(0.10, rw - 0.04), oh, 0.14))
	# Door leaf swung flush out of the doorway path against the right glass panel
	var leaf_h := dh - 0.05
	_at(Vector3(door + DOOR_W * 0.5 + 0.02, 0, -0.22), deg_to_rad(86.0), func() -> void:
		_glass(Vector3(0.68, leaf_h * 0.5, 0), Vector3(1.20, leaf_h - 0.22, 0.02))
		for e: float in [0.05, 1.31]:
			_box(Vector3(e, leaf_h * 0.5, 0), Vector3(0.09, leaf_h, 0.05), metal, 0.0, 0.4, 0.3)
		for e: float in [0.08, leaf_h - 0.06]:
			_box(Vector3(0.68, e, 0), Vector3(1.30, 0.12, 0.05), metal, 0.0, 0.4, 0.3)
		_cyl(Vector3(1.20, 1.05, 0.06), 0.015, 0.5, BRASS, 0.3, 0.9))
	# Smooth concrete threshold ramp bridging interior floor down to sidewalk grade
	var r_in := 0.25
	var r_run := ramp_len + r_in
	var slope := atan2(ramp_drop, r_run)
	var diag := sqrt(r_run * r_run + ramp_drop * ramp_drop)
	var r_rot := Basis(Vector3.RIGHT, slope)
	var top_mid := Vector3(door, -ramp_drop * 0.5, 0.5 * (ramp_len - r_in))
	_box(top_mid - r_rot.y * 0.04, Vector3(DOOR_W + 0.24, 0.08, diag + 0.08), Color(0.50, 0.49, 0.46), 0.0, 0.9, 0.0, r_rot)


# --- Furniture (all at the current local frame, standing on y = 0) ---

func _stool(p: Vector3, seat: float, col: Color) -> void:
	_cyl(p + Vector3(0, 0.02, 0), 0.17, 0.03, STEEL, 0.3, 0.8)
	_cyl(p + Vector3(0, seat * 0.5, 0), 0.025, seat - 0.06, STEEL, 0.3, 0.8)
	_cyl(p + Vector3(0, seat, 0), 0.17, 0.07, col, 0.4)


func _table(r: float, h: float, col: Color) -> void:
	_cyl(Vector3(0, 0.02, 0), r * 0.55, 0.03, BLACK, 0.4, 0.5)
	_cyl(Vector3(0, h * 0.5, 0), 0.035, h - 0.06, BLACK, 0.4, 0.5)
	_cyl(Vector3(0, h, 0), r, 0.04, col, 0.35)


func _chair(p: Vector3, yaw: float, col: Color) -> void:
	_at(p, yaw, func() -> void:
		_box(Vector3(0, 0.45, 0), Vector3(0.40, 0.04, 0.40), col, 1.0)
		_box(Vector3(0, 0.76, 0.19), Vector3(0.40, 0.32, 0.03), col, 1.0)
		for lx: float in [-0.17, 0.17]:
			_box(Vector3(lx, 0.22, -0.17), Vector3(0.035, 0.44, 0.035), col.darkened(0.3))
			_box(Vector3(lx, 0.45, 0.18), Vector3(0.035, 0.90, 0.035), col.darkened(0.3)))


func _bistro_set(p: Vector3, col: Color) -> void:
	_at(p, _rng.randf_range(-0.3, 0.3), func() -> void:
		_table(0.36, 0.75, col)
		_chair(Vector3(0, 0, 0.58), 0.0, col.darkened(0.2))
		_chair(Vector3(0, 0, -0.58), PI, col.darkened(0.2))
		_cyl(Vector3(0.12, 0.81, 0.08), 0.04, 0.08, Color(0.95, 0.94, 0.90), 0.3)
		_gcyl(Vector3(-0.10, 0.80, -0.04), 0.028, 0.06, WARM, 0.8)
		_solid(Vector3(0, 0.4, 0), Vector3(0.6, 0.8, 0.6)))


func _pendant(p: Vector3, drop: float, col: Color) -> void:
	_cyl(p + Vector3(0, -drop * 0.5, 0), 0.008, drop, BLACK)
	_cyl(p + Vector3(0, -drop - 0.03, 0), 0.06, 0.06, BLACK, 0.4, 0.5)
	_cyl(p + Vector3(0, -drop - 0.10, 0), 0.17, 0.09, col, 0.4)
	_gball(p + Vector3(0, -drop - 0.17, 0), Vector3(0.13, 0.13, 0.13), WARM, 1.5)


## Framed poster on a wall; the frame's local +Z looks into the room.
func _poster(p: Vector3, yaw: float, w: float, h: float) -> void:
	var a: Color = BOOK_COLORS[_rng.randi() % BOOK_COLORS.size()]
	var b: Color = BOOK_COLORS[_rng.randi() % BOOK_COLORS.size()].lightened(0.25)
	var style := _rng.randi() % 3
	_at(p, yaw, func() -> void:
		_box(Vector3.ZERO, Vector3(w + 0.07, h + 0.07, 0.03), BLACK, 0.0, 0.3)
		_box(Vector3(0, 0, 0.012), Vector3(w, h, 0.02), a)
		_box(Vector3(0, -h * 0.36, 0.014), Vector3(w * 0.8, h * 0.10, 0.02), b)
		if style == 0:
			_cyl(Vector3(0, h * 0.10, 0.018), minf(w, h) * 0.32, 0.012, b, 0.6, 0.0, Basis(Vector3.RIGHT, PI * 0.5))
		elif style == 1:
			for i in range(4):
				_box(Vector3((i - 1.5) * w * 0.2, h * 0.08, 0.014), Vector3(w * 0.1, h * (0.25 + 0.1 * i), 0.02), b)
		else:
			_box(Vector3(0, h * 0.12, 0.014), Vector3(w * 0.5, w * 0.5, 0.02), b, 0.0, 0.6, 0.0, Basis(Vector3.BACK, PI * 0.25)))


func _ficus(p: Vector3, h: float) -> void:
	_cyl(p + Vector3(0, 0.18, 0), 0.19, 0.36, Color(0.72, 0.38, 0.24), 0.8)
	_cyl(p + Vector3(0, h * 0.4, 0), 0.025, h * 0.6, Color(0.34, 0.24, 0.15))
	for i in range(16):
		var a := i * 2.4
		var t := i / 16.0
		_ball(p + Vector3(cos(a) * 0.24 * (1.1 - t), h * (0.48 + 0.42 * t), sin(a) * 0.24 * (1.1 - t)),
				Vector3(0.24, 0.15, 0.24), Color(0.10, 0.30, 0.10).lightened(_rng.randf() * 0.12))


## Bar along local X, customers on +Z, back-bar on -Z (total depth about 2.4 m).
func _bar(length: float, wood: Color, stool_col: Color, taps: int, deco: bool) -> void:
	_box(Vector3(0, 0.52, 0), Vector3(length, 1.04, 0.55), wood, 1.0, 0.4)
	_box(Vector3(0, 1.08, 0.04), Vector3(length + 0.1, 0.07, 0.72), wood.lightened(0.12), 1.0, 0.12)
	_cyl(Vector3(0, 0.20, 0.42), 0.022, length, BRASS, 0.25, 0.9, Basis(Vector3.BACK, PI * 0.5))
	var panels := maxi(2, int(length / 0.9))
	for i in range(panels):
		var px := ((i + 0.5) / panels - 0.5) * length
		if deco:
			for k in range(3):
				_box(Vector3(px + (k - 1) * 0.11, 0.55, 0.282), Vector3(0.035, 0.66 - absf(k - 1.0) * 0.18, 0.02), BRASS, 0.0, 0.3, 0.9)
		else:
			_box(Vector3(px, 0.55, 0.282), Vector3(length / panels - 0.16, 0.70, 0.02), wood.lightened(0.07), 1.0, 0.4)
	for i in range(int(length / 0.72)):
		_stool(Vector3((i + 0.5) * 0.72 - int(length / 0.72) * 0.36, 0, 0.78), 0.74, stool_col)
	# Draft tower
	var tw := taps * 0.11
	for e: float in [-1.0, 1.0]:
		_cyl(Vector3(e * tw * 0.42, 1.27, -0.06), 0.035, 0.32, BRASS, 0.2, 1.0)
	_cyl(Vector3(0, 1.44, -0.06), 0.05, tw + 0.1, BRASS, 0.2, 1.0, Basis(Vector3.BACK, PI * 0.5))
	for i in range(taps):
		var tx := (i - (taps - 1) * 0.5) * 0.11
		_cyl(Vector3(tx, 1.40, 0.02), 0.012, 0.10, STEEL, 0.2, 1.0)
		_box(Vector3(tx, 1.58, -0.03), Vector3(0.035, 0.19, 0.03), BOOK_COLORS[i % BOOK_COLORS.size()])
	# Pint glasses
	for i in range(int(length)):
		_gcyl(Vector3((i + 0.3) - length * 0.5, 1.19, 0.18), 0.04, 0.14, Color(0.95, 0.62, 0.14), 0.25)
	# Back-bar: cabinet, mirror, lit bottle shelves
	_box(Vector3(0, 0.45, -1.42), Vector3(length, 0.90, 0.45), wood, 1.0, 0.4)
	_box(Vector3(0, 1.55, -1.61), Vector3(length, 1.24, 0.03), Color(0.30, 0.34, 0.36), 0.0, 0.08, 0.9)
	_box(Vector3(0, 2.22, -1.48), Vector3(length, 0.12, 0.34), wood, 1.0, 0.4)
	for s in range(3):
		var y := 0.96 + 0.40 * s
		_gbox(Vector3(0, y - 0.022, -1.46), Vector3(length - 0.1, 0.014, 0.26), Color(1.0, 0.66, 0.30), 0.55)
		_box(Vector3(0, y, -1.46), Vector3(length - 0.06, 0.025, 0.28), wood.lightened(0.1), 1.0)
		var x := -length * 0.5 + 0.12
		while x < length * 0.5 - 0.1:
			var bh := _rng.randf_range(0.18, 0.25)
			var bc := Color.from_hsv(_rng.randf(), 0.65, 0.85) if _rng.randf() < 0.5 else Color(0.85, 0.46, 0.14)
			_gcyl(Vector3(x, y + 0.012 + bh * 0.5, -1.46), 0.034, bh, bc, 0.42)
			_cyl(Vector3(x, y + bh + 0.045, -1.46), 0.012, 0.07, BLACK)
			x += 0.105
	_solid(Vector3(0, 0.56, 0.0), Vector3(length, 1.12, 0.7))
	_solid(Vector3(0, 1.1, -1.42), Vector3(length, 2.2, 0.45))


## Booth: two facing benches with a table between, opening toward local +X.
func _booth(vinyl: Color) -> void:
	for s: float in [-1.0, 1.0]:
		_box(Vector3(0, 0.22, s * 0.72), Vector3(1.20, 0.44, 0.46), WOOD, 1.0)
		_box(Vector3(0, 0.47, s * 0.70), Vector3(1.18, 0.10, 0.46), vinyl, 0.0, 0.3)
		_box(Vector3(0, 0.82, s * 0.90), Vector3(1.18, 0.66, 0.10), vinyl, 0.0, 0.3)
		for i in range(4):
			_box(Vector3((i - 1.5) * 0.29, 0.84, s * 0.845), Vector3(0.24, 0.56, 0.03), vinyl.lightened(0.07), 0.0, 0.3)
		_solid(Vector3(0, 0.55, s * 0.78), Vector3(1.2, 1.1, 0.4))
	_cyl(Vector3(0, 0.36, 0), 0.04, 0.72, STEEL, 0.3, 0.8)
	_box(Vector3(0, 0.75, 0), Vector3(1.10, 0.05, 0.62), OAK, 1.0, 0.25)
	_box(Vector3(0, 0.75, 0), Vector3(1.12, 0.03, 0.64), STEEL, 0.0, 0.2, 0.9)
	_cyl(Vector3(-0.44, 0.85, 0.10), 0.025, 0.15, Color(0.78, 0.08, 0.06), 0.3)
	_cyl(Vector3(-0.44, 0.85, 0.0), 0.025, 0.15, Color(0.92, 0.74, 0.10), 0.3)
	_solid(Vector3(0, 0.4, 0), Vector3(1.1, 0.8, 0.6))


func _pool_table() -> void:
	_box(Vector3(0, 0.66, 0), Vector3(2.54, 0.26, 1.40), MAHOGANY, 1.0, 0.3)
	_box(Vector3(0, 0.795, 0), Vector3(2.26, 0.02, 1.12), Color(0.04, 0.36, 0.20), 0.0, 0.95)
	for s: float in [-1.0, 1.0]:
		_box(Vector3(0, 0.82, s * 0.63), Vector3(2.54, 0.07, 0.14), MAHOGANY, 1.0, 0.25)
		_box(Vector3(s * 1.20, 0.82, 0), Vector3(0.14, 0.07, 1.40), MAHOGANY, 1.0, 0.25)
		for e: float in [-1.0, 1.0]:
			_box(Vector3(s * 1.0, 0.27, e * 0.5), Vector3(0.16, 0.54, 0.16), MAHOGANY, 1.0)
			_cyl(Vector3(s * 1.10, 0.862, e * 0.54), 0.055, 0.008, BLACK)
	for i in range(10):
		_ball(Vector3(-0.5 + (i % 4) * 0.06, 0.835, (i / 4.0 - 1.0) * 0.09), Vector3.ONE * 0.057, BOOK_COLORS[i % BOOK_COLORS.size()], 0.1)
	_ball(Vector3(0.6, 0.835, 0.05), Vector3.ONE * 0.057, Color(0.96, 0.95, 0.90), 0.1)
	_cyl(Vector3(0.95, 0.87, 0.15), 0.012, 1.3, OAK, 0.3, 0.0, Basis(Vector3.BACK, PI * 0.5))
	# Lamp bar over the table
	_box(Vector3(0, 1.84, 0), Vector3(1.5, 0.14, 0.30), Color(0.06, 0.30, 0.16), 0.0, 0.3)
	_gbox(Vector3(0, 1.76, 0), Vector3(1.42, 0.02, 0.24), WARM, 1.3)
	_solid(Vector3(0, 0.45, 0), Vector3(2.5, 0.9, 1.4))


## Bookcase 1.0 m wide, 0.3 m deep, books facing local +Z.
func _bookcase(h: float) -> void:
	for s: float in [-1.0, 1.0]:
		_box(Vector3(s * 0.48, h * 0.5, 0), Vector3(0.035, h, 0.30), OAK, 1.0)
	_box(Vector3(0, h * 0.5, -0.14), Vector3(0.96, h, 0.015), OAK.darkened(0.25), 1.0)
	_box(Vector3(0, h - 0.02, 0), Vector3(1.0, 0.04, 0.31), OAK, 1.0)
	var rows := int((h - 0.14) / 0.34)
	for r in range(rows):
		var y := 0.10 + r * (h - 0.14) / rows
		_box(Vector3(0, y, 0), Vector3(0.94, 0.025, 0.28), OAK, 1.0)
		var x := -0.45
		while x < 0.40:
			var bw := _rng.randf_range(0.028, 0.065)
			var bh := _rng.randf_range(0.17, 0.25)
			if _rng.randf() > 0.06:
				_box(Vector3(x + bw * 0.5, y + 0.013 + bh * 0.5, 0.02), Vector3(bw - 0.003, bh, 0.19),
						BOOK_COLORS[_rng.randi() % BOOK_COLORS.size()].lightened(_rng.randf() * 0.15))
			x += bw
	_solid(Vector3(0, h * 0.5, 0), Vector3(1.0, h, 0.3))


func _armchair(p: Vector3, yaw: float, col: Color) -> void:
	_at(p, yaw, func() -> void:
		_box(Vector3(0, 0.24, 0), Vector3(0.76, 0.34, 0.72), col, 0.0, 0.85)
		_box(Vector3(0, 0.68, 0.30), Vector3(0.76, 0.62, 0.16), col, 0.0, 0.85)
		for s: float in [-1.0, 1.0]:
			_box(Vector3(s * 0.34, 0.50, 0), Vector3(0.13, 0.26, 0.70), col.darkened(0.1), 0.0, 0.85)
		_box(Vector3(0, 0.44, -0.04), Vector3(0.54, 0.10, 0.56), col.lightened(0.1), 0.0, 0.9)
		_solid(Vector3(0, 0.4, 0), Vector3(0.76, 0.8, 0.72)))


func _register_desk(length: float, wood: Color) -> void:
	_box(Vector3(0, 0.48, 0), Vector3(length, 0.96, 0.62), wood, 1.0)
	_box(Vector3(0, 0.98, 0), Vector3(length + 0.08, 0.05, 0.70), wood.lightened(0.12), 1.0, 0.25)
	_box(Vector3(0.2, 1.05, 0), Vector3(0.34, 0.10, 0.34), BLACK, 0.0, 0.3)
	_box(Vector3(0.2, 1.24, -0.04), Vector3(0.34, 0.26, 0.03), BLACK, 0.0, 0.2)
	_gbox(Vector3(0.2, 1.24, -0.058), Vector3(0.30, 0.21, 0.006), Color(0.45, 0.70, 0.95), 0.6)
	for i in range(5):
		_box(Vector3(-0.35, 1.02 + i * 0.03, 0.05), Vector3(0.17, 0.028, 0.23), BOOK_COLORS[i])
	_solid(Vector3(0, 0.5, 0), Vector3(length, 1.0, 0.65))


func _garment_rack(length: float) -> void:
	for s: float in [-1.0, 1.0]:
		_cyl(Vector3(s * length * 0.5, 0.76, 0), 0.018, 1.50, STEEL, 0.25, 0.9)
		_box(Vector3(s * length * 0.5, 0.03, 0), Vector3(0.05, 0.04, 0.55), STEEL, 0.0, 0.3, 0.9)
	_cyl(Vector3(0, 1.50, 0), 0.016, length, STEEL, 0.25, 0.9, Basis(Vector3.BACK, PI * 0.5))
	var x := -length * 0.5 + 0.08
	while x < length * 0.5 - 0.06:
		var c := Color.from_hsv(_rng.randf(), _rng.randf_range(0.25, 0.75), _rng.randf_range(0.25, 0.85))
		var gl := _rng.randf_range(0.60, 1.0)
		_box(Vector3(x, 1.47, 0), Vector3(0.012, 0.05, 0.34), OAK)
		_box(Vector3(x, 1.43 - gl * 0.5, 0), Vector3(0.045, gl, 0.42), c, 0.0, 0.95)
		_box(Vector3(x, 1.34, 0), Vector3(0.04, 0.18, 0.54), c.darkened(0.1), 0.0, 0.95)
		x += 0.068
	_solid(Vector3(0, 0.75, 0), Vector3(length, 1.5, 0.45))


func _mannequin(p: Vector3, yaw: float) -> void:
	var c := Color.from_hsv(_rng.randf(), 0.6, 0.7)
	var skin := Color(0.88, 0.84, 0.78)
	_at(p, yaw, func() -> void:
		_cyl(Vector3(0, 0.02, 0), 0.20, 0.03, STEEL, 0.3, 0.8)
		for s: float in [-1.0, 1.0]:
			_cyl(Vector3(s * 0.08, 0.44, 0), 0.055, 0.82, c.darkened(0.45), 0.9)
			_cyl(Vector3(s * 0.23, 1.08, 0), 0.04, 0.52, c, 0.9)
		_ball(Vector3(0, 0.88, 0), Vector3(0.34, 0.28, 0.24), c.darkened(0.3), 0.9)
		_ball(Vector3(0, 1.16, 0), Vector3(0.40, 0.56, 0.25), c, 0.9)
		_cyl(Vector3(0, 1.44, 0), 0.05, 0.12, skin, 0.4)
		_ball(Vector3(0, 1.60, 0), Vector3(0.18, 0.25, 0.21), skin, 0.4)
		_solid(Vector3(0, 0.8, 0), Vector3(0.45, 1.6, 0.4)))


## LP flip-bin: length along local X, browsed from both sides.
func _record_bin(length: float) -> void:
	_box(Vector3(0, 0.34, 0), Vector3(length - 0.1, 0.68, 0.60), WOOD.darkened(0.2), 1.0)
	_box(Vector3(0, 0.70, 0), Vector3(length, 0.04, 0.80), OAK, 1.0)
	for s: float in [-1.0, 1.0]:
		_box(Vector3(0, 0.82, s * 0.39), Vector3(length, 0.22, 0.025), OAK, 1.0)
	var cols := maxi(1, int(length / 0.38))
	for c in range(cols + 1):
		_box(Vector3((float(c) / cols - 0.5) * (length - 0.02), 0.82, 0), Vector3(0.02, 0.22, 0.78), OAK, 1.0)
	var lean := Basis(Vector3.RIGHT, -0.22)
	for c in range(cols):
		for i in range(14):
			_box(Vector3(((c + 0.5) / cols - 0.5) * length, 0.89, -0.32 + i * 0.046), Vector3(0.315, 0.315, 0.008),
					Color.from_hsv(_rng.randf(), _rng.randf_range(0.2, 0.8), _rng.randf_range(0.3, 0.95)), 0.0, 0.35, 0.0, lean)
	_solid(Vector3(0, 0.5, 0), Vector3(length, 1.0, 0.8))


func _rug(p: Vector3, w: float, l: float) -> void:
	_box(p + Vector3(0, 0.006, 0), Vector3(w, 0.012, l), Color(0.45, 0.10, 0.10), 5.0, 1.0)
	_box(p + Vector3(0, 0.009, 0), Vector3(w * 0.72, 0.012, l * 0.78), Color(0.10, 0.18, 0.34), 5.0, 1.0)
	_box(p + Vector3(0, 0.012, 0), Vector3(w * 0.40, 0.012, l * 0.46), Color(0.66, 0.46, 0.18), 5.0, 1.0)


func _neon_wall(label: String, p: Vector3, yaw: float, cap: float, max_w: float, col: Color) -> void:
	_text(label, p, cap, max_w, col, 1.0, yaw)


func _pendant_grid(w: float, d: float, h: float, nx: int, nz: int, col: Color) -> void:
	var drop := clampf(h - 2.35, 0.08, 1.6)
	for ix in range(nx):
		for iz in range(nz):
			_pendant(Vector3(((ix + 0.5) / nx - 0.5) * w * 0.9, h - 0.01, -0.6 - (iz + 0.5) / nz * (d - 1.2)), drop, col)


# --- Room layouts: x across the facade, z = -depth ---

func _fill_theater(w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var split := 11.5
	# Lobby pub: Art Deco bar on the left, tables on the right
	_at(Vector3(-hw + 1.85, 0, -6.2), PI * 0.5, func() -> void: _bar(7.6, MAHOGANY, Color(0.50, 0.06, 0.09), 10, true))
	for i in range(3):
		_bistro_set(Vector3(4.2, 0, -2.4 - i * 2.5), OAK)
		_bistro_set(Vector3(7.4, 0, -3.2 - i * 2.5), OAK)
	for i in range(5):
		_poster(Vector3(hw - 0.11, 2.1, -1.8 - i * 1.9), -PI * 0.5, 0.75, 1.1)
	_neon_wall("BAGDAD PUB", Vector3(-hw + 0.12, 2.95, -6.2), PI * 0.5, 0.42, 5.0, Color(1.0, 0.55, 0.14))
	# Proscenium partition with a 3.4 m opening, so the screen shows from the street
	for s: float in [-1.0, 1.0]:
		_box(Vector3(s * (1.7 + (hw - 1.78) * 0.5), h * 0.5, -split), Vector3(hw - 1.8, h - 0.02, 0.22), Color(0.52, 0.16, 0.15))
		_solid(Vector3(s * (1.7 + (hw - 1.7) * 0.5), h * 0.5, -split), Vector3(hw - 1.7, h, 0.22))
		_box(Vector3(s * 1.82, 1.6, -split), Vector3(0.24, 3.2, 0.32), BRASS, 0.0, 0.35, 0.7)
		for i in range(2):
			_poster(Vector3(s * (3.6 + i * 2.6), 1.9, -split + 0.14), 0.0, 1.0, 1.5)
	_box(Vector3(0, (h + 3.2) * 0.5, -split), Vector3(3.5, h - 3.22, 0.22), Color(0.52, 0.16, 0.15))
	_box(Vector3(0, 3.22, -split), Vector3(3.9, 0.18, 0.34), BRASS, 0.0, 0.35, 0.7)
	_text("NOW SHOWING", Vector3(0, 3.75, -split + 0.14), 0.42, 3.0, Color(1.0, 0.74, 0.30))
	# Auditorium: two blocks with a centre aisle
	var velvet := Color(0.36, 0.03, 0.08)
	var per_block := int((hw - 1.9) / 0.60)
	var rows := 10
	stats["theater_seats"] = rows * per_block * 2
	for r in range(rows):
		var z := -split - 2.6 - r * 1.15
		for s: float in [-1.0, 1.0]:
			for i in range(per_block):
				var x := s * (1.15 + i * 0.60)
				_box(Vector3(x, 0.44, z), Vector3(0.50, 0.12, 0.46), velvet, 0.0, 0.95)
				_box(Vector3(x, 0.78, z + 0.25), Vector3(0.52, 0.62, 0.11), velvet.lightened(0.05), 0.0, 0.95)
				_box(Vector3(x + s * 0.30, 0.44, z + 0.04), Vector3(0.05, 0.40, 0.44), MAHOGANY, 1.0)
				_cyl(Vector3(x, 0.20, z), 0.03, 0.38, BLACK, 0.4, 0.6)
			_gbox(Vector3(s * 0.84, 0.06, z), Vector3(0.03, 0.05, 0.10), WARM, 0.5)
			_solid(Vector3(s * (1.15 + (per_block - 1) * 0.30), 0.5, z + 0.1), Vector3(per_block * 0.60, 1.0, 0.5))
	# Moorish side walls: gilt pilasters with sconces
	for s: float in [-1.0, 1.0]:
		for i in range(5):
			var z := -split - 2.2 - i * 3.2
			_box(Vector3(s * (hw - 0.20), h * 0.5, z), Vector3(0.22, h - 0.1, 0.5), Color(0.52, 0.32, 0.14), 0.0, 0.5, 0.3)
			_box(Vector3(s * (hw - 0.24), h - 0.5, z), Vector3(0.32, 0.3, 0.7), BRASS, 0.0, 0.35, 0.8)
			_gcyl(Vector3(s * (hw - 0.40), 2.3, z), 0.07, 0.26, Color(1.0, 0.58, 0.24), 0.7)
	# Stage, screen, curtains
	_box(Vector3(0, 0.30, -d + 0.95), Vector3(w - 0.4, 0.60, 1.6), MAHOGANY, 1.0)
	_solid(Vector3(0, 0.30, -d + 0.95), Vector3(w - 0.4, 0.60, 1.6))
	var sh := minf(h - 1.1, 4.6)
	_gbox(Vector3(0, 0.80 + sh * 0.5, -d + 0.20), Vector3(12.0, sh, 0.04), Color(0.92, 0.95, 1.0), 1.1, Basis.IDENTITY, 1.0)
	_box(Vector3(0, 0.80 + sh * 0.5, -d + 0.14), Vector3(12.5, sh + 0.35, 0.05), BLACK)
	for s: float in [-1.0, 1.0]:
		for i in range(9):
			_cyl(Vector3(s * (6.5 + i * 0.34), h * 0.5 + 0.28, -d + 0.45), 0.17, h - 0.62, velvet.lightened(0.06 * (i % 2)), 0.9)
	_pendant_grid(w, split, h, 4, 2, BRASS)


func _fill_books(w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var ch := minf(2.25, h - 0.05)
	var n := 0
	for i in range(int(d - 2.4)):
		for s: float in [-1.0, 1.0]:
			_at(Vector3(s * (hw - 0.28), 0, -2.0 - i), -s * PI * 0.5, func() -> void: _bookcase(ch))
			n += 1
	for i in range(int(w - 0.6)):
		_at(Vector3(-hw + 0.95 + i, 0, -d + 0.28), 0.0, func() -> void: _bookcase(ch))
		n += 1
	# Two back-to-back aisle runs in the rear half
	for s: float in [-1.0, 1.0]:
		for i in range(5):
			for f: float in [-1.0, 1.0]:
				_at(Vector3(s * 1.45 + f * 0.155, 0, -9.0 - i), f * PI * 0.5, func() -> void: _bookcase(1.75))
				n += 1
	stats["bookcases"] = n
	# New-arrival tables
	for p: Vector3 in [Vector3(-1.6, 0, -4.0), Vector3(1.6, 0, -4.0), Vector3(-1.6, 0, -6.6)]:
		_at(p, 0.0, func() -> void:
			_box(Vector3(0, 0.72, 0), Vector3(1.20, 0.06, 1.60), OAK, 1.0, 0.35)
			for lx: float in [-0.5, 0.5]:
				for lz: float in [-0.7, 0.7]:
					_box(Vector3(lx, 0.35, lz), Vector3(0.08, 0.70, 0.08), OAK, 1.0)
			for ix in range(4):
				for iz in range(5):
					var c: Color = BOOK_COLORS[_rng.randi() % BOOK_COLORS.size()]
					var stack := 1 + _rng.randi() % 4
					for k in range(stack):
						_box(Vector3((ix - 1.5) * 0.28, 0.77 + k * 0.032, (iz - 2) * 0.30), Vector3(0.17, 0.03, 0.24), c.lightened(0.04 * k))
			_solid(Vector3(0, 0.4, 0), Vector3(1.2, 0.8, 1.6)))
	_at(Vector3(hw - 1.85, 0, -1.35), PI, func() -> void: _register_desk(2.0, OAK))
	_armchair(Vector3(2.0, 0, -6.9), 0.5, Color(0.16, 0.30, 0.26))
	_armchair(Vector3(0.7, 0, -7.3), -0.4, Color(0.42, 0.16, 0.12))
	_neon_wall("POWELL'S", Vector3(0, minf(h - 0.25, 2.3), -d + 0.47), 0.0, 0.26, 2.4, Color(1.0, 0.20, 0.14))
	_pendant_grid(w, d, h, 2, 5, Color(0.10, 0.24, 0.18))


func _fill_pub(s: Dictionary, w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var accent: Color = s["accent"]
	_at(Vector3(-hw + 1.85, 0, -d * 0.5 + 0.5), PI * 0.5, func() -> void: _bar(d - 5.0, MAHOGANY, Color(0.60, 0.05, 0.05), 13, false))
	_neon_wall(s["neon"], Vector3(-hw + 0.13, minf(h - 0.45, 2.85), -d * 0.5 + 0.5), PI * 0.5, 0.38, 4.6, accent)
	for i in range(4):
		_at(Vector3(hw - 0.78, 0, -2.1 - i * 2.05), PI, func() -> void: _booth(Color(0.62, 0.05, 0.06)))
		_poster(Vector3(hw - 0.11, 1.85, -2.1 - i * 2.05), -PI * 0.5, 0.62, 0.85)
	_at(Vector3(1.9, 0, -d + 2.5), 0.0, _pool_table)
	_poster(Vector3(0.2, 1.9, -d + 0.11), 0.0, 0.9, 0.7)
	_poster(Vector3(1.6, 1.9, -d + 0.11), 0.0, 0.9, 0.7)
	_neon_wall("COLD BEER", Vector3(3.6, 1.95, -d + 0.11), 0.0, 0.34, 1.7, Color(0.20, 0.72, 1.0))
	# Jukebox by the door
	_at(Vector3(-hw + 0.75, 0, -0.95), PI * 0.5, func() -> void:
		_box(Vector3(0, 0.60, 0), Vector3(0.80, 1.20, 0.50), MAHOGANY, 1.0, 0.3)
		_gcyl(Vector3(0, 1.20, 0), 0.40, 0.48, accent, 0.5, Basis(Vector3.RIGHT, PI * 0.5))
		_gbox(Vector3(0, 0.85, 0.256), Vector3(0.60, 0.34, 0.01), WARM, 0.7)
		for e: float in [-0.33, 0.33]:
			_gbox(Vector3(e, 0.60, 0.256), Vector3(0.05, 1.0, 0.015), Color(0.2, 0.8, 1.0), 0.8)
		_solid(Vector3(0, 0.7, 0), Vector3(0.8, 1.4, 0.5)))
	for i in range(2):
		_at(Vector3(0.6, 0, -3.2 - i * 2.6), 0.0, func() -> void:
			_table(0.34, 1.05, OAK)
			for a in range(3):
				_stool(Vector3(cos(a * TAU / 3.0), 0, sin(a * TAU / 3.0)) * 0.62, 0.74, Color(0.60, 0.05, 0.05))
			_gcyl(Vector3(0.1, 1.14, 0.06), 0.04, 0.14, Color(0.95, 0.62, 0.14), 0.3))
	_pendant_grid(w, d, h, 3, 4, accent.darkened(0.5))


func _fill_cafe(s: Dictionary, w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var z0 := -d + 2.5
	# Service counter across the back: pastry case, espresso machine, till
	_at(Vector3(-1.0, 0, z0), 0.0, func() -> void:
		var l := w - 3.4
		_box(Vector3(0, 0.48, 0), Vector3(l, 0.96, 0.66), OAK, 1.0)
		_box(Vector3(0, 0.99, 0), Vector3(l + 0.08, 0.06, 0.76), Color(0.86, 0.85, 0.82), 0.0, 0.2)
		_solid(Vector3(0, 0.6, 0), Vector3(l, 1.2, 0.7))
		# Pastry case
		var px := -l * 0.5 + 1.05
		_box(Vector3(px, 1.66, 0), Vector3(1.7, 0.04, 0.60), BLACK, 0.0, 0.3)
		for sh in range(2):
			_box(Vector3(px, 1.04 + sh * 0.28, 0), Vector3(1.64, 0.015, 0.54), Color(0.85, 0.85, 0.86), 0.0, 0.1)
			for i in range(11):
				for r in range(2):
					var c := Color(0.80, 0.52, 0.24).lerp(Color(0.44, 0.22, 0.10), _rng.randf())
					_ball(Vector3(px - 0.72 + i * 0.145, 1.085 + sh * 0.28, -0.13 + r * 0.24), Vector3(0.12, 0.08, 0.14), c, 0.5)
		_gbox(Vector3(px, 1.625, 0.20), Vector3(1.6, 0.02, 0.04), Color(1.0, 0.86, 0.62), 1.3)
		for e: float in [-0.84, 0.84]:
			_glass(Vector3(px + e, 1.34, 0), Vector3(0.012, 0.62, 0.58))
		_glass(Vector3(px, 1.34, 0.29), Vector3(1.68, 0.62, 0.012))
		# Two-group espresso machine, grinder, cups
		var ex := l * 0.5 - 1.15
		_box(Vector3(ex, 1.26, -0.04), Vector3(0.86, 0.34, 0.50), Color(0.74, 0.10, 0.08), 0.0, 0.2, 0.3)
		_box(Vector3(ex, 1.06, -0.02), Vector3(0.90, 0.08, 0.54), STEEL, 0.0, 0.2, 0.95)
		_box(Vector3(ex, 1.45, -0.04), Vector3(0.90, 0.04, 0.54), STEEL, 0.0, 0.2, 0.95)
		for g: float in [-0.22, 0.22]:
			_cyl(Vector3(ex + g, 1.20, -0.33), 0.045, 0.06, STEEL, 0.2, 0.95)
			_cyl(Vector3(ex + g, 1.17, -0.42), 0.014, 0.18, BLACK, 0.4, 0.0, Basis(Vector3.RIGHT, PI * 0.5))
		for i in range(7):
			_cyl(Vector3(ex - 0.36 + i * 0.12, 1.51, -0.02), 0.04, 0.07, Color(0.95, 0.94, 0.90), 0.3)
		_cyl(Vector3(ex + 0.70, 1.14, 0), 0.08, 0.24, BLACK, 0.3)
		_cyl(Vector3(ex + 0.70, 1.34, 0), 0.09, 0.16, Color(0.34, 0.18, 0.08), 0.4)
		_box(Vector3(ex - 0.95, 1.16, 0), Vector3(0.30, 0.24, 0.05), BLACK, 0.0, 0.2)
		_gbox(Vector3(ex - 0.95, 1.16, -0.03), Vector3(0.26, 0.19, 0.01), Color(0.5, 0.75, 0.95), 0.6))
	# Chalkboard menu hanging over the counter
	var bh := 1.15
	var by := h - 0.14 - bh * 0.5
	_box(Vector3(-1.0, by, -d + 0.13), Vector3(3.0, bh, 0.05), OAK, 1.0)
	_box(Vector3(-1.0, by, -d + 0.15), Vector3(2.86, bh - 0.12, 0.05), Color(0.06, 0.08, 0.07), 0.0, 0.95)
	_text(s["menu"], Vector3(-1.0, by, -d + 0.20), 0.13, 2.5, Color(0.96, 0.95, 0.88), 0.35)
	_box(Vector3(-1.0, 0.45, -d + 0.36), Vector3(w - 3.4, 0.90, 0.48), OAK, 1.0)
	for i in range(14):
		_cyl(Vector3(-1.0 - (w - 3.9) * 0.5 + i * (w - 3.9) / 13.0, 1.0, -d + 0.36), 0.06, 0.20, BOOK_COLORS[i % BOOK_COLORS.size()], 0.5)
	# Seating (strictly keeping >= 2.1m entry foyer directly inside the door unobstructed!)
	var sets := 0
	var zt := -2.35
	while zt > z0 + 2.0:
		var x := -hw + 1.1
		while x < hw - 0.7:
			var dx_door := absf(x - float(s["door"]))
			if (zt > -3.1 and dx_door < 2.20) or dx_door <= 1.45:
				x += 1.85
				continue
			_bistro_set(Vector3(x, 0, zt), OAK)
			sets += 1
			x += 1.85
		zt -= 2.1
	stats["cafe_sets"] = int(stats.get("cafe_sets", 0)) + sets
	_ficus(Vector3(-hw + 0.5, 0, -0.85), minf(h - 0.35, 2.0))
	_ficus(Vector3(hw - 0.5, 0, -0.85), minf(h - 0.35, 2.0))
	_ficus(Vector3(hw - 0.6, 0, -d + 0.6), minf(h - 0.35, 2.0))
	for i in range(4):
		_poster(Vector3(hw - 0.11, 1.65, -2.0 - i * 2.2), -PI * 0.5, 0.8, 0.6)
		_poster(Vector3(-hw + 0.11, 1.65, -2.0 - i * 2.2), PI * 0.5, 0.6, 0.8)
	_neon_wall(s["neon"], Vector3(hw - 1.5, minf(h - 0.45, 2.0), -d + 0.12), 0.0, 0.26, 1.7, Color(1.0, 0.42, 0.20))
	_pendant_grid(w, d, h, 3, 3, Color(0.12, 0.12, 0.13))


func _fill_vintage(s: Dictionary, w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	for x: float in [-5.4, -4.0, 4.0, 5.4]:
		_mannequin(Vector3(x, 0, -0.95), 0.0)
	var racks := 0
	for iz in range(4):
		for s2: float in [-1.0, 1.0]:
			_at(Vector3(s2 * 3.5, 0, -3.0 - iz * 1.9), 0.0, func() -> void: _garment_rack(3.0))
			racks += 1
	for i in range(3):
		_at(Vector3(-hw + 0.42, 0, -4.0 - i * 3.0), PI * 0.5, func() -> void: _garment_rack(2.4))
		racks += 1
	stats["garment_racks"] = racks
	# Shelving of shoes, hats and bags along the right wall
	for i in range(4):
		_at(Vector3(hw - 0.30, 0, -3.2 - i * 2.4), -PI * 0.5, func() -> void:
			for sh in range(4):
				_box(Vector3(0, 0.30 + sh * 0.44, 0), Vector3(2.1, 0.03, 0.32), OAK, 1.0)
				for k in range(7):
					var c := Color.from_hsv(_rng.randf(), 0.5, 0.6)
					var p := Vector3(-0.9 + k * 0.3, 0.315 + sh * 0.44, 0)
					if (k + sh) % 3 == 0:
						_cyl(p + Vector3(0, 0.01, 0), 0.12, 0.02, c, 0.9)
						_cyl(p + Vector3(0, 0.07, 0), 0.07, 0.11, c, 0.9)
					elif (k + sh) % 3 == 1:
						for e: float in [-0.05, 0.05]:
							_box(p + Vector3(e, 0.05, 0), Vector3(0.075, 0.10, 0.24), c, 0.0, 0.4)
					else:
						_box(p + Vector3(0, 0.09, 0), Vector3(0.22, 0.17, 0.12), c, 0.0, 0.5)
			for e: float in [-1.05, 1.05]:
				_box(Vector3(e, 0.85, 0), Vector3(0.04, 1.70, 0.32), OAK, 1.0)
			_solid(Vector3(0, 0.85, 0), Vector3(2.1, 1.7, 0.32)))
	_rug(Vector3(0, 0, -5.4), 2.6, 4.6)
	_armchair(Vector3(0.1, 0, -6.9), 0.0, Color(0.70, 0.42, 0.10))
	_at(Vector3(-3.4, 0, -d + 1.5), 0.0, func() -> void: _record_bin(2.6))
	_at(Vector3(2.4, 0, -d + 1.5), PI, func() -> void: _register_desk(2.6, WOOD))
	for i in range(6):
		_poster(Vector3(-5.2 + i * 1.6, 1.75, -d + 0.11), 0.0, 0.7, 0.95)
	_neon_wall(s["neon"], Vector3(5.1, 1.9, -d + 0.12), 0.0, 0.36, 2.6, Color(1.0, 0.06, 0.08))
	_pendant_grid(w, d, h, 4, 4, Color(0.55, 0.10, 0.10))


func _fill_records(s: Dictionary, w: float, d: float, h: float) -> void:
	var hw := w * 0.5
	var bins := 0
	for i in range(4):
		for x: float in [-hw + 0.62, hw - 0.62]:
			_at(Vector3(x, 0, -3.4 - i * 2.5), PI * 0.5, func() -> void: _record_bin(2.3))
			bins += 1
	for i in range(3):
		_at(Vector3(0, 0, -4.4 - i * 2.7), PI * 0.5, func() -> void: _record_bin(2.3))
		bins += 1
	stats["record_bins"] = bins
	# Collectible LPs displayed on both walls
	for side: float in [-1.0, 1.0]:
		for r in range(3):
			for i in range(24):
				var c := Color.from_hsv(_rng.randf(), 0.6, 0.8)
				var p := Vector3(side * (hw - 0.11), 1.45 + r * 0.38, -2.4 - i * 0.44)
				_box(p, Vector3(0.02, 0.32, 0.32), c, 0.0, 0.35)
				_box(p + Vector3(-side * 0.012, 0.02, 0), Vector3(0.01, 0.15, 0.15), c.lightened(0.5), 0.0, 0.35)
	_at(Vector3(-0.8, 0, -d + 1.9), PI, func() -> void: _register_desk(3.0, WOOD))
	# Listening turntable
	_at(Vector3(-1.6, 1.01, -d + 1.9), 0.0, func() -> void:
		_box(Vector3(0, 0.05, 0), Vector3(0.44, 0.09, 0.36), BLACK, 0.0, 0.3)
		_cyl(Vector3(-0.04, 0.105, 0), 0.15, 0.012, Color(0.02, 0.02, 0.02), 0.15)
		_cyl(Vector3(-0.04, 0.113, 0), 0.05, 0.006, Color(0.95, 0.60, 0.10), 0.4))
	_rug(Vector3(0, 0, -1.9), 1.6, 2.0)
	_mannequin(Vector3(-hw + 0.6, 0, -0.95), 0.0)
	_at(Vector3(hw - 1.0, 0, -1.0), 0.0, func() -> void: _garment_rack(1.3))
	for i in range(4):
		_poster(Vector3(-2.7 + i * 1.0, 1.7, -d + 0.11), 0.0, 0.7, 1.0)
	_neon_wall(s["neon"], Vector3(1.4 + 0.9, 2.45, -d + 0.12), 0.0, 0.34, 1.9, Color(1.0, 0.72, 0.10))
	_pendant_grid(w, d, h, 2, 5, Color(0.10, 0.10, 0.12))


# =============================================================================
# OPENING THE BUILDING SHELLS
# =============================================================================

## Cuts each suite's room and storefront out of the building meshes under `world_root`, and replaces the solid
## building boxes held by `streamer` with boxes around the rooms. Changes loaded resources only,
## nothing on disk. Returns {"shells_cut", "triangles_cut", "colliders_opened"}.
func open_shells(world_root: Node, streamer: CollisionStreamer = null) -> Dictionary:
	var res := {"shells_cut": 0, "triangles_cut": 0, "colliders_opened": 0}
	if suite_info.is_empty():
		return res
	var cut_suites: Dictionary = {}
	if world_root != null:
		for node in world_root.find_children("*", "MeshInstance3D", true, false):
			var mi := node as MeshInstance3D
			var nm := String(mi.name)
			var is_roof := nm.contains("InnerRoof") or nm.contains("ChunkRoof")
			if not (is_roof or nm.contains("InnerWall") or nm.contains("InnerGlass") or nm.contains("ChunkWall")):
				continue
			var boxes: Array = []     # [suite key, mesh space -> suite space, AABB in suite space, AABB in mesh space]
			var inv := mi.global_transform.affine_inverse()
			var bounds := mi.mesh.get_aabb()
			for key: String in suite_info:
				var si: Dictionary = suite_info[key]
				var w: float = si["w"]
				var h: float = si["h"]
				var ow: float = si["ow"]
				var oh: float = si["oh"]
				# The room itself: roof soffits and neighbours' side porches reach into it
				var holes: Array[AABB] = [AABB(Vector3(-w * 0.5, -0.02, -float(si["d"])), Vector3(w, h + 0.03, float(si["d"]) - 0.32))]
				if not is_roof:
					# The storefront opening, and any stock stoop or canopy standing in front of it
					holes.append(AABB(Vector3(-ow * 0.5, -0.45, -0.62), Vector3(ow, oh + 0.45, 2.1)))
					holes.append(AABB(Vector3(-ow * 0.5 - 0.6, oh - 0.01, 0.12), Vector3(ow + 1.2, 1.2, 1.5)))
				var local: Transform3D = inv * (si["frame"] as Transform3D)
				for hole in holes:
					if bounds.intersects(local * hole):
						boxes.append([key, local.affine_inverse(), hole, local * hole])
			if boxes.is_empty():
				continue
			var removed := _cut_mesh(mi, boxes, cut_suites)
			res["triangles_cut"] += removed
	res["shells_cut"] = cut_suites.size()
	if streamer != null:
		res["colliders_opened"] = _open_colliders(streamer)
	print("  HawthorneRealBusinesses: opened %d storefronts (%d wall triangles clipped), %d building colliders hollowed" % [
		res["shells_cut"], res["triangles_cut"], res["colliders_opened"]])
	if res["shells_cut"] < suite_info.size():
		push_warning("HawthorneRealBusinesses.open_shells: only %d of %d storefronts were cut" % [res["shells_cut"], suite_info.size()])
	return res


## Rebuilds the mesh without the parts inside any box. Returns the number of triangles clipped.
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
			# Each corner: [mesh-space position, weights of the three source vertices]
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
		arr[Mesh.ARRAY_INDEX] = keep
		if keep.is_empty():
			# Keep the surface slot so per-surface overrides still line up
			arr[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 0, 0])
		var at := out.get_surface_count()
		out.add_surface_from_arrays(src.surface_get_primitive_type(s), arr)
		out.surface_set_material(at, src.surface_get_material(s))
		if src is ArrayMesh:
			out.surface_set_name(at, (src as ArrayMesh).surface_get_name(s))
	if total > 0:
		mi.mesh = out
	return total


## Convex polygon minus a box (an AABB after `to_box`). Returns the outside polygons, or [poly] itself
## when the two do not overlap.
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
				return [poly]       # Entirely outside this plane: untouched
			if o.size() >= 3:
				outside.append(o)
			inside = n
			if inside.size() < 3:
				return [poly]
	return outside


## Adds clipped polygons to the vertex arrays, interpolating every attribute that is present.
func _append_pieces(arr: Array, keep: PackedInt32Array, pieces: Array) -> void:
	var count := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	var strides: Dictionary = {}     # channel -> values per vertex (0 = one typed vector per vertex)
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
					# Tangents and packed customs: flat walls share them, so copy the first corner's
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
	walls.name = "HawthorneSuiteWalls"
	walls.collision_layer = 2
	walls.collision_mask = 0
	add_child(walls)
	var floors := StaticBody3D.new()
	floors.name = "HawthorneSuiteFloors"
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
	# Cells already streamed in still hold the solid boxes: drop them and let the streamer rebuild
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
		var rlen: float = float(si.get("ramp_len", 1.25))
		var rdrop: float = float(si.get("ramp_drop", 0.28))
		var y_crest := 0.02
		var r_crest_z := 0.12   # Crest sits 12cm OUTSIDE floor slab edge so capsule NEVER snags on floor lip!
		var slope := atan2(rdrop + y_crest, rlen)
		var diag := sqrt(rlen * rlen + (rdrop + y_crest) * (rdrop + y_crest))
		var r_rot := Basis(Vector3.RIGHT, slope)
		var top_mid := Vector3(door, 0.5 * (y_crest - rdrop), r_crest_z + rlen * 0.5)
		# Clear any colliding tree trunks, streetlight poles or hydrants blocking the storefront door!
		var door_wpos := f * Vector3(door, 0.0, 0.2)
		var out_n := f.basis.z.normalized()
		if streamer.has_method("clear_props_near"):
			streamer.clear_props_near(door_wpos, 2.5, true)
			streamer.clear_props_near(door_wpos + out_n * 1.4, 2.1, true)
		_shape(floors, f * Transform3D(Basis.IDENTITY, Vector3(0, -0.15, -d * 0.5)), Vector3(w, 0.30, d))
		_shape(floors, f * Transform3D(r_rot, top_mid - r_rot.y * 0.12), Vector3(DOOR_W + 0.36, 0.24, diag + 0.14))
		_shape(floors, f * Transform3D(Basis.IDENTITY, Vector3(door, y_crest - 0.10, -0.08)), Vector3(DOOR_W + 0.36, 0.20, 0.48))
		_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(0, h + 0.1, -d * 0.5)), Vector3(w, 0.2, d))
		_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(0, h * 0.5, -d)), Vector3(w, h, 0.2))
		_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(0, (h + oh) * 0.5, -0.15)), Vector3(w, h - oh, 0.3))
		for s: float in [-1.0, 1.0]:
			_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(s * w * 0.5, h * 0.5, -d * 0.5)), Vector3(0.2, h, d))
			_shape(walls, f * Transform3D(Basis.IDENTITY, Vector3(s * (w + ow) * 0.25, h * 0.5, -0.15)), Vector3((w - ow) * 0.5, h, 0.3))
		for so: Array in si["solids"]:
			_shape(walls, f * (so[0] as Transform3D), so[1])
	return opened


## Room rectangle projected +0.65m past street facade in OBB local space so no front sliver blocks the doorway.
func _suite_hole(r: Array) -> Array:
	var hu := float(r[2]) * 0.5
	var hv := float(r[3]) * 0.5
	for key: String in suite_info:
		var si: Dictionary = suite_info[key]
		var f: Transform3D = si["frame"]
		var lo := Vector2(INF, INF)
		var hi := Vector2(-INF, -INF)
		for sx: float in [-0.5, 0.5]:
			for z: float in [0.65, -float(si["d"])]:
				var c := f * Vector3(sx * float(si["w"]), 0, z)
				var l := _to_obb(r, Vector2(c.x, c.z))
				lo = lo.min(l)
				hi = hi.max(l)
		if minf(hi.x, hu) - maxf(lo.x, -hu) > 0.5 and minf(hi.y, hv) - maxf(lo.y, -hv) > 0.5:
			return [lo.x, hi.x, lo.y, hi.y, f.origin.y + float(si["h"])]
	return []


## Solid boxes filling the building around and above the room. Slivers under 0.6 m are left out: on
## the street side they would block the doorway, elsewhere the room's own walls cover them.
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
		[u0, u1, v0, v1, float(hole[4]) + 0.2, y1],
	]:
		var size := Vector3(float(b[1]) - float(b[0]), float(b[5]) - float(b[4]), float(b[3]) - float(b[2]))
		if size.x < 0.6 or size.z < 0.6 or size.y < 0.1:
			continue
		var rot := Basis(Vector3.UP, float(r[4]))
		var c := Vector3((float(b[0]) + float(b[1])) * 0.5, 0, (float(b[2]) + float(b[3])) * 0.5)
		_shape(body, Transform3D(rot, Vector3(float(r[0]), (float(b[4]) + float(b[5])) * 0.5, float(r[1])) + rot * c), size)


func _shape(body: StaticBody3D, xf: Transform3D, size: Vector3) -> void:
	var cs := CollisionShape3D.new()
	var bs := BoxShape3D.new()
	bs.size = size
	cs.shape = bs
	cs.transform = xf
	body.add_child(cs)
