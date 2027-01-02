class_name NightCityAtmosphere
extends Node3D
## V10-N night atmosphere: volumetric streetlamp cones, neon bounce pools on wet ground, and the
## downtown Portland skyline with the West Hills on the western horizon.
##
## Usage:  var n := NightCityAtmosphere.new(); add_child(n); n.setup(world_data, weather_ctrl, v5_inst)
##         (without the instances dictionary, sim_v4_instances.json is read again)
## V12: the pools use cyberpunk_wet_street_v12.gdshader, which stretches them into multi-colour streaks on
## wet ground and mirrors the lightbar of the primary strobe source. That rig also gets headlight beam
## cones and steam wisps (one draw call each, no lights).
##
## Cones are hidden while night_factor < NIGHT_ON, pools while it is also dry, and both always below NIGHT_DRAW_MIN, so
## they cost no draw calls by day, rain included. The skyline stays visible by day as plain
## massing (one opaque draw call); its windows, glow dome, string lights and strobes are night only.
## Everything is on render layer 8, so Engine 9's mirrors (cull mask 1 | 2) skip it, and casts no shadow.
##
## Lamp heads: pbot_streetlight_led.glb has its lens at local (0, 8.29, -2.36). The cones use that point.
## Neon pools: Belmont rows repeat the facade order and sign colours of HawthorneBelmontNightlife;
## Hawthorne rows and the outer Belmont / Division rows are the real shops of the *_interiors scripts.
## Skyline: north-south positions and building heights are real (shifted 110 m north-south so the
## Hawthorne Bridge meets the street); the 4.5 km east-west distance is compressed to about 2.4 km.

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const CONE_SHADER: String = "res://shaders/volumetric_lamp_cone.gdshader"
const POOL_SHADER: String = "res://shaders/cyberpunk_wet_street_v12.gdshader"

const LAYER_NO_MIRRORS: int = 8
const NIGHT_ON: float = 0.08
const NIGHT_DRAW_MIN: float = 0.04          # Below this no cone or pool is drawn, whatever the weather
const UPDATE_INTERVAL: float = 0.25
const STROBE_UPDATE_INTERVAL: float = 1.0 / 30.0
const STROBE_OFF_POS: Vector3 = Vector3(0.0, -9999.0, 0.0)
const CHUNK_SIZE: float = 260.0

const MAX_CONES: int = 480
# V15-NIGHT-PERF-FIX tightened volumetric lamp-cone cull for `V15FG_04` night-rain 15 FPS cliff: shader
# fade 97..115 m with an 18 m chunk smooth margin; keeps the cinematic look near camera (0..97 m full
# cone glow) while hard-culling far cones that were stacking transparent overdraw on Apple M2 TBDR.
const CONE_RANGE: float = 115.0             # shader fade_end (individual cone fully gone past 115 m from camera)
# 105 m cells keep every chunk radius under ~64 m, so CONE_CULL_MAX fits without cutting lit cones. 180 m cells needed
# a 231 m range and drew twice as many cones, most of them already faded to nothing in the shader.
const CONE_CELL: float = 105.0
const CONE_CULL_MAX: float = 180.0          # Ceiling for the chunks' visibility_range_end
const CONE_FADE_MARGIN: float = 18.0        # Shader fade width
const CULL_HYSTERESIS: float = 4.0          # visibility_range_end_margin of cone and pool chunks
const LAMP_HEAD_Y: float = 8.25
const LAMP_HEAD_FORWARD: float = 2.36       # Along local -Z of the pole
const CONE_LENGTH: float = 8.2
const CONE_TOP_RADIUS: float = 0.28
const CONE_BOTTOM_RADIUS: float = 4.6
const CONE_SIDES: int = 32
const LAMP_MIN_SPACING: float = 2.5         # Twin records of one pole would double the light
const CORRIDOR_PRIORITY: float = 0.45       # Corridor lamps sort as if this much closer

const POOL_CULL_MAX: float = 210.0          # Ceiling for the chunks' visibility_range_end; real chunks end well below
const POOL_VIS_RANGE: float = 95.0          # V15-NIGHT-PERF-FIX shader fade_end — full Cyberpunk wet neon 0..95 m
const POOL_FADE_MARGIN: float = 15.0        # V15-NIGHT-PERF-FIX tight 15 m smooth fade (80..95 m shader)
const POOL_CELL: float = 80.0
const POOL_CELL_SHIFT_Z: float = 40.0       # Keeps Belmont (z = -650) cleanly inside its cell
const POOL_STREAK_MARGIN: float = 8.0       # The shader slides wet pools toward the camera
const POOL_WET_ON: float = 0.15
const POOL_LIFT: float = 0.035
const WALK_Y: float = 0.275                 # Clears the visible sidewalk (0.14 .. 0.27 above the DEM)
const ROAD_Y: float = 0.125                 # Clears the visible asphalt (0.01 .. 0.13 above the DEM)

## V16 3D Hero Landmark footprint: Tom's Restaurant & Bar (3871 SE Division St, v16_hero_toms_bar.glb)
## Kept strictly clear of sidewalk/building-overlapping flat pools; road-only reflection sits south on asphalt.
const TOMS_BAR_HERO_FOOTPRINT: Rect2 = Rect2(-56.4, 604.6, 22.2, 37.0)

## Areas whose streetlights are picked first: [x min, x max, z min, z max]
const LAMP_CORRIDORS: Array = [
	[-900.0, 620.0, -185.0, -132.0],        # Hawthorne
	[-900.0, 620.0, -685.0, -620.0],        # Belmont
	[-900.0, 400.0, 620.0, 680.0],          # Division
	[-85.0, -8.0, -1000.0, 1000.0],         # Chavez
]

## Major Eastside Portland intersections where cool 4400K LED crosswalk cones contrast against warm sodium poles
const _LED_CROSSWALK_NODES: Array = [
	Vector2(-38.0, -157.0),   # SE Chavez & Hawthorne
	Vector2(-41.0, -650.0),   # SE Chavez & Belmont
	Vector2(-28.0,  650.0),   # SE Chavez & Division
	Vector2(-235.0, -157.5),  # SE 37th & Hawthorne (Bagdad / Powell's crosswalk)
	Vector2(-300.0, -645.0),  # SE 34th & Belmont
	Vector2(-240.0,  650.5),  # SE 34th & Division
	Vector2(-36.5,   -5.0),   # Station 9 / SE Chavez apparatus crossing
]

const _BASE_POOL_NEON_AMBER := Color(1.0, 0.66, 0.16)
const _BASE_POOL_NEON_SODIUM := Color(1.0, 0.45, 0.10)
const _FIRE_POOL_ORANGE := Color(1.0, 0.36, 0.07)

## Street centerlines [x, z]; "hw" is the curb offset and "walk" the pool centre beyond the curb.
const STREETS: Dictionary = {
	"hawthorne": {"hw": 7.9, "walk": 1.5, "line": [[-700.0, -158.6], [-235.0, -157.7], [46.0, -156.9], [380.0, -155.7]]},
	"belmont": {"hw": 5.9, "walk": 1.9, "line": [[-887.5, -646.7], [-163.5, -644.4], [-86.4, -644.4],
		[-68.4, -648.3], [-49.1, -654.7], [-37.5, -658.1], [-14.5, -659.6], [224.6, -659.0], [1055.1, -656.2]]},
	"division": {"hw": 6.15, "walk": 2.5, "line": [[-961.3, 649.1], [-564.9, 649.8], [-79.5, 650.8], [207.6, 650.5],
		[219.3, 649.2], [233.0, 644.9], [247.2, 634.9], [260.8, 619.4], [271.3, 608.2], [285.1, 600.9],
		[302.9, 597.0], [696.8, 593.9]]},
}

const NEON: Dictionary = {
	"gold": Color(1.0, 0.54, 0.10),
	"amber": Color(1.0, 0.48, 0.08),
	"apricot": Color(1.0, 0.50, 0.22),
	"warm": Color(1.0, 0.72, 0.36),
	"edison": Color(1.0, 0.58, 0.22),
	"ruby": Color(1.0, 0.04, 0.10),
	"crimson": Color(1.0, 0.03, 0.06),
	"rose": Color(0.95, 0.10, 0.48),
	"teal": Color(0.02, 0.74, 0.88),
	"blue": Color(0.08, 0.34, 1.0),
	"emerald": Color(0.05, 0.88, 0.38),
}

## Pool rows: [x, side (-1 north, +1 south), half length along the street, colour, brightness = 1]
const HAWTHORNE_POOLS: Array = [
	[-252.9, 1, 7.5, "gold", 1.7], [-245.0, 1, 8.5, "ruby", 1.5], [-239.5, 1, 5.0, "gold", 1.2],   # Bagdad
	[-234.6, 1, 4.6, "teal"], [-234.9, -1, 6.5, "crimson", 1.5],                                # Backstage, Powell's
	[-224.1, -1, 3.8, "teal", 1.2], [-220.6, -1, 4.0, "amber", 1.2],                            # Fresh Pot
	[-257.7, -1, 4.2, "warm", 0.8], [-187.6, 1, 6.2, "ruby", 1.2], [-182.0, 1, 4.2, "amber"],   # Memento, Nick's
	[-78.0, -1, 6.5, "emerald", 1.1], [-62.0, -1, 7.5, "apricot", 1.3], [-46.5, -1, 6.5, "emerald", 1.1],   # Fred Meyer
	[-317.3, 1, 5.2, "amber"], [-355.7, 1, 6.8, "ruby", 1.3], [-371.6, 1, 4.6, "gold"],
	[-427.2, -1, 4.4, "rose"], [-412.1, -1, 4.2, "blue", 1.2], [-335.8, -1, 4.2, "teal"],
	[-295.5, -1, 4.6, "amber", 0.9], [-106.7, 1, 4.8, "emerald"], [-17.4, 1, 5.0, "ruby", 0.8],
	[124.3, 1, 7.0, "warm", 1.1], [210.9, -1, 5.8, "emerald", 1.1], [214.5, -1, 4.0, "amber"],
	[259.1, 1, 5.0, "crimson", 0.9], [380.4, -1, 5.0, "teal"], [-528.0, 1, 4.4, "warm", 0.8],
	[-584.1, 1, 5.0, "rose"], [-628.4, 1, 4.4, "gold", 0.8], [-651.6, -1, 5.2, "amber"], [-697.0, -1, 4.8, "gold", 1.2],
]
const BELMONT_POOLS: Array = [
	[-394.5, 1, 3.3, "amber"], [-386.2, -1, 5.2, "ruby"], [-385.3, 1, 4.7, "teal"], [-376.1, 1, 4.0, "emerald"],
	[-375.6, -1, 5.0, "emerald"], [-366.9, 1, 4.8, "rose"], [-363.3, -1, 5.0, "rose"], [-356.8, 1, 4.8, "amber"],
	[-351.1, -1, 5.2, "rose"], [-346.7, 1, 4.8, "teal"], [-340.3, -1, 3.7, "rose"], [-337.1, 1, 4.2, "amber"],
	[-331.4, -1, 4.0, "ruby"], [-329.1, 1, 4.0, "warm"], [-321.8, -1, 4.5, "amber"], [-320.3, 1, 4.9, "ruby"],
	[-309.9, -1, 5.2, "teal"], [-309.3, 1, 4.9, "emerald"], [-300.3, -1, 4.5, "emerald"], [-293.5, 1, 5.2, "rose"],
	[-289.0, -1, 5.2, "rose"], [-263.3, -1, 5.2, "amber"], [-259.2, 1, 5.2, "rose"], [-248.0, -1, 5.2, "teal"],
	[-244.4, 1, 4.5, "rose"], [-233.1, -1, 4.6, "amber"], [-232.9, 1, 5.0, "ruby"], [-224.0, 1, 4.5, "warm"],
	[-223.3, -1, 4.5, "amber"], [-214.0, -1, 4.2, "ruby"], [-213.2, 1, 4.2, "teal"], [-201.7, -1, 5.2, "emerald"],
	[-186.7, 1, 5.2, "emerald"], [-186.6, -1, 5.2, "rose"], [-148.7, 1, 5.2, "rose"], [-136.8, 1, 5.2, "amber"],
	[-135.4, -1, 5.2, "rose"], [-126.3, 1, 5.2, "teal"], [-114.4, 1, 4.5, "rose"], [-105.6, -1, 5.2, "amber"],
	[-105.0, 1, 5.2, "ruby"], [-90.2, -1, 5.2, "warm"], [-8.7, -1, 5.2, "amber"], [2.9, -1, 5.2, "ruby"],
	[22.1, -1, 5.2, "teal"], [59.6, 1, 5.2, "emerald"], [61.8, -1, 5.2, "emerald"], [75.0, -1, 5.2, "rose"],
	[90.4, -1, 5.2, "rose"], [112.7, -1, 5.2, "amber"], [117.2, 1, 5.2, "rose"], [128.1, 1, 5.0, "teal"],
	[138.1, 1, 5.2, "rose"], [148.3, 1, 5.2, "amber"], [148.8, -1, 5.2, "ruby"], [178.3, 1, 5.2, "warm"],
	# Real verified SE Belmont shops west and east of the nightlife strip:
	# Foxtrot (3244), H Mart (3301 W), Laughing Planet (3320), Bar Loon (3326), H Mart Food Hall (3301 E),
	# Belmont Inn (3357), Aalto Lounge (3356), Anansi Beat (3409), Avalon Theatre (3451), Movie Madness (4320), Horse Brass Pub (4534)
	[-709.0, 1, 4.0, "amber"], [-648.0, -1, 6.0, "ruby", 1.1], [-636.6, 1, 4.6, "apricot"],
	[-621.5, 1, 4.8, "amber"], [-618.0, -1, 5.2, "emerald"], [-589.0, -1, 4.8, "ruby"], [-580.9, 1, 4.8, "warm"],
	[-543.1, -1, 5.0, "emerald", 0.8], [-487.2, -1, 6.4, "rose", 1.4], [394.7, 1, 5.4, "ruby"], [536.5, 1, 5.8, "gold", 1.1],
]
## Division frontages within 11.5 m of the centerline: warm Edison pools where the dining parklets stand.
const DIVISION_POOLS: Array = [
	[-518.8, 1, 5.5, "edison"], [-437.9, -1, 5.5, "edison"], [-412.6, 1, 5.5, "edison"], [-383.7, -1, 5.5, "edison"],
	[-361.4, 1, 5.5, "edison"], [-343.3, -1, 5.5, "edison"], [-340.0, 1, 5.5, "edison"], [-323.2, 1, 5.5, "edison"],
	[-313.2, -1, 5.5, "edison"], [-288.4, -1, 5.5, "edison"], [-258.4, 1, 5.5, "edison"], [-242.0, -1, 5.5, "edison"],
	[-224.7, -1, 5.3, "edison"], [-203.6, 1, 5.5, "edison"], [-166.0, 1, 5.5, "edison"], [-125.6, 1, 5.5, "edison"],
	[-102.2, -1, 5.5, "edison"], [1.5, 1, 5.5, "edison"], [29.4, -1, 5.5, "edison"], [87.9, 1, 5.3, "edison"],
	[115.6, -1, 5.5, "edison"], [123.5, 1, 5.5, "edison"], [169.6, 1, 5.5, "edison"], [204.6, -1, 5.5, "edison"],
	[309.0, 1, 5.5, "edison"], [346.3, -1, 3.4, "edison"], [355.7, 1, 5.5, "edison"], [378.4, 1, 5.5, "edison"],
	# Real verified SE Division shops: Bollywood Theater (3010), OK Chicken & Khao Soi (3226), Salt & Straw (3345),
	# Ava Gene's (3377), Lauretta Jean's (3402), Division Wines (3564), Pine State Biscuits (3640)
	[-919.5, 1, 5.2, "ruby"], [-767.4, 1, 4.6, "amber"], [-643.1, -1, 5.0, "rose"], [-590.4, -1, 4.4, "warm"],
	[-551.4, 1, 4.6, "apricot"], [-351.5, 1, 4.0, "ruby", 0.8], [-244.1, 1, 5.0, "ruby"],
]
## Station 9 apron, on the flat pad: [x, z, half x, half z, colour, brightness, strobe-only amount]
const APRON_POOLS: Array = [
	[-28.0, -4.55, 6.0, 3.3, "warm", 1.5, 0.0],        # Bay 1 door
	[-27.0, -10.3, 5.0, 2.7, "warm", 1.1, 0.0],        # Bay 2 door
	[-25.0, 0.2, 3.2, 2.2, "apricot", 0.9, 0.0],       # Lobby
	[-29.5, -6.8, 4.5, 4.4, "crimson", 0.55, 1.0],
	[-25.5, -1.6, 3.6, 3.2, "crimson", 0.40, 1.0],
]

## SE Chavez curb lanes either side of the station: sodium and LED streetlight glow, and the surface the
## strobes streak along. [z, side (-1 west, +1 east), half length along the street, colour, brightness]
const CHAVEZ_POOLS: Array = [
	[-122.0, 1, 7.0, "amber", 0.8], [-98.0, -1, 6.5, "teal", 0.7], [-76.0, 1, 7.0, "rose", 0.7],
	[-52.0, -1, 6.5, "amber", 0.8], [-31.0, 1, 6.5, "gold", 0.9], [-14.0, -1, 7.0, "teal", 0.8],
	[10.0, 1, 6.5, "amber", 0.8], [25.0, -1, 6.5, "rose", 0.7], [46.0, 1, 7.0, "gold", 0.8],
	[70.0, -1, 6.5, "teal", 0.7], [94.0, 1, 7.0, "amber", 0.8], [118.0, -1, 6.5, "rose", 0.7],
]
const CHAVEZ_LANE: float = 4.6              # Pool centre from the centerline; the curb is at 7.35
const CHAVEZ_LINE: Array = [[-216.7, -41.9], [-166.6, -39.7], [-145.8, -38.0], [-120.0, -37.0], [-22.5, -36.3], [460.0, -26.1]]   # [z, x]

# Engine 9 beams and steam, in the rig's own frame (-Z forward, +X officer side)
const HEADLIGHT_L: Vector3 = Vector3(-0.96, 1.15, -4.62)
const HEADLIGHT_R: Vector3 = Vector3(0.96, 1.15, -4.62)
const BEAM_LENGTH: float = 24.0
const BEAM_HIGH_SCALE: float = 1.35
const BEAM_START_RADIUS: float = 0.13
const BEAM_END_RADIUS: float = 3.1
const BEAM_SIDES: int = 24
const BEAM_PITCH_DEG: float = -2.2
const BEAM_TOE_DEG: float = 1.6             # Turned inward, so the two cones cross about 34 m ahead
const ENGINE_FX_RANGE: float = 220.0
const STEAM_RANGE: float = 90.0
const STEAM_GRILLE_PUFFS: int = 12
const STEAM_EXHAUST_PUFFS: int = 10
const STEAM_GRILLE: Vector3 = Vector3(0.0, 1.05, -4.78)
const STEAM_EXHAUST: Vector3 = Vector3(1.28, 0.45, 0.70)
const STEAM_RAIN_ON: float = 0.15

# Skyline surface kinds (UV2.x of the skyline mesh) and glow kinds (UV2.x of the glow mesh)
const K_WINDOWS: float = 0.0
const K_PLAIN: float = 1.0
const K_CROWN: float = 2.0
const K_HILL: float = 3.0
const K_RIVER: float = 4.0
const G_DOME: float = 0.0
const G_STROBE: float = 1.0
const G_STRING: float = 2.0
const BANK_Y: float = 4.0
const DECK_Y: float = 20.0
const SKYLINE_TRI_BUDGET: int = 900

const SKYLINE_CODE: String = """
shader_type spatial;
render_mode cull_back, diffuse_lambert, specular_disabled, fog_disabled;
// UV = metres along the wall / up; UV2 = (kind, seed)
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float window_energy = 3.2;
varying flat vec2 v_kind;
float h21(vec2 p) {
	vec3 q = fract(vec3(p.xyx) * 0.1031);
	q += dot(q, q.yzx + 33.33);
	return fract((q.x + q.y) * q.z);
}
float band(float f, float lo, float hi, float w) {
	return smoothstep(lo - w, lo + w, f) * (1.0 - smoothstep(hi - w, hi + w, f));
}
void vertex() {
	v_kind = UV2;
}
void fragment() {
	vec3 base = COLOR.rgb;
	vec3 glow = vec3(0.0);
	float night = smoothstep(0.08, 0.60, night_factor);
	if (v_kind.x < 0.5) {
		// Office windows: two floors per cell, blended to their average before they can alias
		vec2 g = UV / vec2(6.5, 7.8);
		vec2 fw = fwidth(g);
		float detail = 1.0 - smoothstep(0.45, 1.0, max(fw.x, fw.y));
		vec2 id = floor(g);
		vec2 f = fract(g);
		float win = band(f.x, 0.14, 0.86, max(fw.x * 0.5, 0.02)) * band(f.y, 0.20, 0.82, max(fw.y * 0.5, 0.02));
		float h = h21(id + v_kind.y * 57.0);
		float ratio = 0.30 + 0.28 * fract(v_kind.y * 7.31);
		float lit = step(h, ratio) * (0.45 + 0.9 * h21(id + 19.7));
		vec3 tint = mix(vec3(1.0, 0.74, 0.42), vec3(0.80, 0.90, 1.0), step(0.72, h21(id + 41.3)));
		vec3 average = vec3(0.95, 0.78, 0.55) * ratio * 0.40;
		glow = mix(average, tint * win * lit, detail) * window_energy;
		base *= mix(0.80, 1.0 - 0.45 * win, detail);
	} else if (v_kind.x < 1.5) {
		glow = vec3(0.0);
	} else if (v_kind.x < 2.5) {
		glow = base * 1.5;
	} else if (v_kind.x < 3.5) {
		// Scattered house lights on the West Hills
		vec2 g = UV / vec2(17.0, 11.0);
		vec2 d = (fract(g) - 0.5) * vec2(17.0, 11.0);
		float on = step(h21(floor(g)), 0.10) * (0.4 + 0.6 * h21(floor(g) + 7.7));
		glow = vec3(1.0, 0.70, 0.38) * on * exp(-dot(d, d) * 0.16) * 0.9;
	} else {
		// City light smeared down the Willamette
		float streak = h21(vec2(floor(UV.x / 9.0), 3.0));
		glow = vec3(1.0, 0.62, 0.30) * streak * streak * 0.14;
	}
	ALBEDO = mix(base, vec3(0.045, 0.036, 0.052), 0.38 * night);
	ROUGHNESS = 0.85;
	EMISSION = glow * night;
}
"""

const GLOW_CODE: String = """
shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_disabled, shadows_disabled, fog_disabled;
// UV2 = (kind, phase); kind 0 horizon dome, 1 aviation strobe, 2 bridge string lights
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float fog_density = 0.00004;
uniform float cloud_cover = 0.3;
varying flat vec2 v_kind;
varying float v_reach;
void vertex() {
	v_kind = UV2;
	v_reach = exp(-distance((MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz, CAMERA_POSITION_WORLD) * min(fog_density, 0.00024))
			* smoothstep(0.08, 0.60, night_factor);
}
void fragment() {
	float a;
	if (v_kind.x < 0.5) {
		float side = max(1.0 - UV.x * UV.x, 0.0);
		float up = clamp(UV.y, 0.0, 1.0);
		a = side * side * exp(-up * 3.0) * (1.0 - up) * (1.0 - up) * smoothstep(-0.12, 0.05, UV.y);
		a *= 0.78 * (1.0 + 0.75 * cloud_cover);      // Low Portland clouds catch downtown amber-violet skyglow
	} else if (v_kind.x < 1.5) {
		// Red beacon, 30 flashes a minute, never fully dark
		float blink = smoothstep(0.35, 0.95, sin(TIME * 3.1415927 + v_kind.y * 6.2831853));
		float r2 = dot(UV, UV);
		a = max(exp(-r2 * 7.0) - 0.001, 0.0) * (0.12 + 2.4 * blink);
	} else {
		float g = UV.x / 11.0;
		float dx = (fract(g) - 0.5) * 11.0;
		float dots = exp(-dx * dx * 0.22);
		float detail = 1.0 - smoothstep(0.35, 0.9, fwidth(g));
		a = mix(0.34, dots, detail) * exp(-UV.y * UV.y * 5.0) * 1.1;
	}
	ALBEDO = COLOR.rgb * (a * v_reach);
}
"""

const BEAM_CODE: String = """
shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_disabled, shadows_disabled, fog_disabled;
// UV.y = 0 at the lamp, 1 at the far end; UV2.x = lamp phase
uniform float beam_strength : hint_range(0.0, 2.0) = 0.0;
uniform float rain_scatter : hint_range(0.0, 1.0) = 0.0;
uniform float length_scale = 1.0;
uniform vec3 beam_color : source_color = vec3(0.86, 0.94, 1.0);
varying vec3 v_local;
void vertex() {
	VERTEX.z = mix(VERTEX.z, VERTEX.z * length_scale, UV.y);
	v_local = VERTEX;
	if (beam_strength < 0.002) {
		VERTEX = vec3(0.0);
	}
}
void fragment() {
	float t = clamp(UV.y, 0.0, 1.0);
	float ndv = clamp(abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0);
	float edge = pow(ndv, 2.6);
	float axial = smoothstep(0.0, 0.05, t) * pow(max(1.0 - t, 0.0001), 1.7) * exp(-t * 1.9);
	float halo = exp(-t * 26.0) * ndv * 0.8;
	// Falling rain and slow dust drifting through the light
	float dust = sin(v_local.x * 2.3 + v_local.z * 0.9 + TIME * 0.7 + UV2.x)
			* sin(v_local.y * 2.9 - v_local.z * 0.6 - TIME * 0.5);
	float rain = sin(v_local.z * 5.1 + v_local.x * 3.7 + UV2.x * 3.0) * sin(v_local.y * 3.2 + TIME * 15.0 + v_local.z * 1.7);
	float scatter = 1.0 + 0.12 * dust + 0.30 * rain * rain_scatter * smoothstep(0.04, 0.25, t);
	// Dissolve into the road instead of cutting a hard line through it, and around the camera
	float ground = smoothstep(0.02, 0.75, v_local.y);
	float near_fade = smoothstep(0.6, 4.5, length(VERTEX));
	ALBEDO = beam_color * ((edge * axial + halo) * max(scatter, 0.0) * ground * near_fade * beam_strength * 0.13);
}
"""

const STEAM_CODE: String = """
shader_type spatial;
render_mode blend_mix, depth_draw_never, unshaded, cull_disabled, shadows_disabled, world_vertex_coords;
// VERTEX = emitter point, UV = corner, COLOR = (seed, 0 grille / 1 exhaust, size, rate)
uniform float steam_strength : hint_range(0.0, 1.0) = 0.0;
uniform vec3 drift_velocity = vec3(0.0);      // wind minus rig velocity, m/s
uniform vec3 steam_color : source_color = vec3(0.80, 0.85, 0.90);
uniform float fade_end_m = 90.0;
varying vec2 v_corner;
varying vec2 v_puff;                          // alpha, seed
float h21(vec2 p) {
	vec3 q = fract(vec3(p.xyx) * 0.1031);
	q += dot(q, q.yzx + 33.33);
	return fract((q.x + q.y) * q.z);
}
float vn(vec2 p) {
	vec2 i = floor(p);
	vec2 f = p - i;
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	float seed = COLOR.r;
	float life = mix(2.9, 2.1, COLOR.g);
	float age = fract(TIME / life * mix(0.8, 1.15, COLOR.a) + seed);
	float t = age * life;
	vec3 centre = VERTEX + drift_velocity * t * mix(0.55, 0.85, age);
	centre.y += t * mix(0.34, 0.46, COLOR.g);
	centre.xz += vec2(sin(seed * 41.0 + t * 1.3), cos(seed * 29.0 + t * 1.1)) * 0.10 * t;
	float size = COLOR.b * mix(0.30, 1.35, sqrt(age));
	float spin = seed * 6.2831853 + t * 0.35;
	vec2 c = mat2(vec2(cos(spin), sin(spin)), vec2(-sin(spin), cos(spin))) * (UV - 0.5) * 2.0 * size;
	float cam_dist = distance(centre, CAMERA_POSITION_WORLD);
	v_corner = (UV - 0.5) * 2.0;
	v_puff.x = steam_strength * smoothstep(0.0, 0.16, age) * (1.0 - age) * (1.0 - age)
			* smoothstep(1.0, 3.2, cam_dist) * (1.0 - smoothstep(fade_end_m * 0.6, fade_end_m, cam_dist));
	v_puff.y = seed * 53.0;
	VERTEX = v_puff.x < 0.001 ? vec3(0.0) : centre + INV_VIEW_MATRIX[0].xyz * c.x + INV_VIEW_MATRIX[1].xyz * c.y;
}
void fragment() {
	float r2 = dot(v_corner, v_corner);
	float billow = vn(v_corner * 1.9 + v_puff.y + vec2(0.0, -TIME * 0.30)) * 0.65 + vn(v_corner * 4.3 - v_puff.y) * 0.35;
	float body = max(exp(-r2 * 3.0) - 0.05, 0.0) * smoothstep(0.22, 0.78, billow);
	ALBEDO = steam_color;
	ALPHA = clamp(body * v_puff.x * 0.55, 0.0, 0.34);
}
"""

var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController
var _cones_root: Node3D
var _pools_root: Node3D
var _skyline_glow: MeshInstance3D
var _cone_mat: ShaderMaterial
var _pool_mat: ShaderMaterial
var _sky_mat: ShaderMaterial
var _glow_mat: ShaderMaterial
var _pool_items: Array = []         # [Transform3D, Color, Color]
var _tri_count: int = 0
var _tick: float = 0.0
var _has_last_state: bool = false
var _last_s_night: float = -1.0
var _last_s_wetness: float = -1.0
var _last_s_rain: float = -1.0
var _last_s_boost: float = -1.0
var _last_s_density: float = -1.0
var _last_s_cloud: float = -1.0

# Pre-cached StringName uniform keys (zero per-frame allocations!)
const _P_NIGHT_FACTOR: StringName = &"night_factor"
const _P_FOG_DENSITY: StringName = &"fog_density"
const _P_WETNESS: StringName = &"wetness"
const _P_RAIN_INTENSITY: StringName = &"rain_intensity"
const _P_RAIN_FOG_BOOST: StringName = &"rain_fog_boost"
const _P_CLOUD_COVER: StringName = &"cloud_cover"
const _P_STROBE_WORLD_POS: StringName = &"strobe_world_pos"
const _P_STROBE_STRENGTH: StringName = &"strobe_strength"
const _P_STROBE_PHASE: StringName = &"strobe_phase"
const _P_STROBE_POS_A: StringName = &"strobe_pos_a"
const _P_STROBE_COL_A: StringName = &"strobe_col_a"
const _P_STROBE_ENERGY_A: StringName = &"strobe_energy_a"
const _P_STROBE_POS_B: StringName = &"strobe_pos_b"
const _P_STROBE_COL_B: StringName = &"strobe_col_b"
const _P_STROBE_ENERGY_B: StringName = &"strobe_energy_b"
const _P_RAIN_RIPPLE_TIME: StringName = &"rain_ripple_time"
const _P_BEAM_STRENGTH: StringName = &"beam_strength"
const _P_RAIN_SCATTER: StringName = &"rain_scatter"
const _P_LENGTH_SCALE: StringName = &"length_scale"
const _P_STEAM_STRENGTH: StringName = &"steam_strength"
const _P_STEAM_COLOR: StringName = &"steam_color"
const _P_DRIFT_VELOCITY: StringName = &"drift_velocity"
const _P_NEON_AMBER: StringName = &"neon_amber"
const _P_NEON_SODIUM: StringName = &"neon_sodium"
const _P_WET_GAIN: StringName = &"wet_gain"
const _P_STREAK_GAIN: StringName = &"streak_gain"

# V11-G3 Wet-Asphalt Emergency Lightbar Strobe Reflections (30 Hz, zero per-frame allocations)
var _asphalt_mats: Array[ShaderMaterial] = []
var _strobe_primary: Node3D = null
var _strobe_secondary: Node3D = null
var _strobe_sources_explicit: bool = false
var _strobe_tick: float = 0.0
var _strobe_phase_t: float = 0.0
var _rain_ripple_t: float = 0.0
var _source_scan_t: float = 0.0
var _strobe_pos_a: Vector3 = STROBE_OFF_POS
var _strobe_col_a: Vector3 = Vector3(1.0, 0.12, 0.08)
var _strobe_energy_a: float = 0.0
var _strobe_pos_b: Vector3 = STROBE_OFF_POS
var _strobe_col_b: Vector3 = Vector3(0.10, 0.45, 1.0)
var _strobe_energy_b: float = 0.0
var _last_strobe_active: bool = false

# Dynamic Fire-Glow Wet-Pavement Orange Reflection & Atmospheric Warmth (zero extra lights / zero shadow casters!)
var _fire_engine_ref: Node = null
var _fire_override_ttl: float = 0.0
var _fire_world_pos: Vector3 = STROBE_OFF_POS
var _fire_glow_target: float = 0.0
var _fire_glow_level: float = 0.0
var _fire_backdraft_target: float = 0.0
var _fire_backdraft_level: float = 0.0
var _fire_flicker_t: float = 0.0
var _last_pool_fire_w: float = -1.0
var _last_pool_rain_night_w: float = -1.0

# V12-A4 Engine 9 beams and steam: children of the rig, so they follow its pitch, roll and steering
var _engine_fx_rig: Node3D = null
var _beam_node: MeshInstance3D = null
var _steam_node: MeshInstance3D = null
var _beam_mat: ShaderMaterial
var _steam_mat: ShaderMaterial
var _rig_last_pos: Vector3 = Vector3.ZERO
var _rig_velocity: Vector3 = Vector3.ZERO
var _rig_pos_valid: bool = false


func _exit_tree() -> void:
	## V15-NIGHT-PERF-FIX clean release of transparent lamp-cone & neon-pool MultiMesh chunks, Engine 9
	## headlight beam + steam nodes, and inline Shader/ShaderMaterial refs so no RIDs leak on teardown.
	if is_instance_valid(_cones_root):
		for c: Node in _cones_root.get_children():
			c.queue_free()
		_cones_root.queue_free()
		_cones_root = null
	if is_instance_valid(_pools_root):
		for c: Node in _pools_root.get_children():
			c.queue_free()
		_pools_root.queue_free()
		_pools_root = null
	if is_instance_valid(_skyline_glow):
		_skyline_glow.queue_free()
		_skyline_glow = null
	if is_instance_valid(_beam_node):
		_beam_node.queue_free()
		_beam_node = null
	if is_instance_valid(_steam_node):
		_steam_node.queue_free()
		_steam_node = null
	_pool_items.clear()
	_asphalt_mats.clear()
	_cone_mat = null
	_pool_mat = null
	_sky_mat = null
	_glow_mat = null
	_beam_mat = null
	_steam_mat = null
	_engine_fx_rig = null
	_strobe_primary = null
	_strobe_secondary = null
	_fire_engine_ref = null
	stats.clear()


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if wd == null or wx == null:
		push_warning("NightCityAtmosphere: WorldData / WeatherLightingController missing")
		return
	if _wd != null:
		return   # Already built
	_wd = wd
	_wx = wx
	name = "NightCityAtmosphere"

	var inst := instances_dict
	if inst.is_empty():
		inst = _load_instances()

	_cone_mat = _load_material(CONE_SHADER)
	_pool_mat = _load_material(POOL_SHADER)
	_sky_mat = _inline_material(SKYLINE_CODE)
	_glow_mat = _inline_material(GLOW_CODE)
	_beam_mat = _inline_material(BEAM_CODE)
	_steam_mat = _inline_material(STEAM_CODE)

	_build_lamp_cones(inst.get("streetlights", []))
	_build_neon_pools()
	_build_skyline()
	discover_asphalt_materials()
	_auto_discover_emergency_sources()
	_update_state(true)
	_update_emergency_strobes(0.0, true)

	print("  NightCityAtmosphere: %d lamp cones (%d LED, %d sodium) in %d chunks | %d neon pools (%d Hawthorne, %d Belmont, %d Division, %d Chavez, %d apron) in %d chunks | skyline %d towers, %d tris | %d wet-asphalt strobe mats" % [
		stats["cones"], stats["cones_led"], stats["cones_sodium"], stats["cone_chunks"],
		stats["pools"], stats["pools_hawthorne"], stats["pools_belmont"], stats["pools_division"],
		stats["pools_chavez"], stats["pools_apron"], stats["pool_chunks"], stats["towers"], stats["skyline_tris"],
		stats.get("asphalt_strobe_mats", 0)])


func set_emergency_strobe_sources(primary_node: Node3D, secondary_node: Node3D = null) -> void:
	## Bind primary (Engine 9 / Chief C4 red-white) and optional secondary (PPB / AMR blue-red)
	## emergency lightbar sources for real-time wet-asphalt strobe ground reflections!
	_strobe_primary = primary_node
	_strobe_secondary = secondary_node
	_strobe_sources_explicit = true
	if _asphalt_mats.is_empty():
		discover_asphalt_materials()
	_ensure_engine_fx()
	_update_engine_fx_state()
	_update_emergency_strobes(0.0, true)


func register_asphalt_material(mat: ShaderMaterial) -> void:
	if mat == null or mat.shader == null:
		return
	if not _asphalt_mats.has(mat):
		_asphalt_mats.append(mat)
		stats["asphalt_strobe_mats"] = _asphalt_mats.size()


func discover_asphalt_materials(search_root: Node = null) -> int:
	## Automatically discovers all ShaderMaterials using road_asphalt_aaa.gdshader from
	## WeatherLightingController.wet_terrain_shaders and optionally a scene subtree.
	if is_instance_valid(_wx):
		for sh_m: ShaderMaterial in _wx.wet_terrain_shaders:
			if sh_m != null and _is_asphalt_strobe_material(sh_m) and not _asphalt_mats.has(sh_m):
				_asphalt_mats.append(sh_m)

	var root_node := search_root
	if root_node == null and _asphalt_mats.is_empty():
		root_node = get_parent()
	if root_node != null and is_instance_valid(root_node):
		var stack: Array[Node] = [root_node]
		while not stack.is_empty():
			var cur: Node = stack.pop_back()
			if cur is MeshInstance3D:
				var mi := cur as MeshInstance3D
				if mi.mesh != null:
					for s in range(mi.mesh.get_surface_count()):
						var mat := mi.get_active_material(s)
						if mat is ShaderMaterial:
							var shm := mat as ShaderMaterial
							if _is_asphalt_strobe_material(shm) and not _asphalt_mats.has(shm):
								_asphalt_mats.append(shm)
			for c: Node in cur.get_children():
				stack.append(c)

	stats["asphalt_strobe_mats"] = _asphalt_mats.size()
	return _asphalt_mats.size()


func step_emergency_strobes(dt: float) -> Dictionary:
	_update_emergency_strobes(dt, true)
	return get_strobe_state()


func get_strobe_state() -> Dictionary:
	return {
		"pos_a": _strobe_pos_a,
		"col_a": _strobe_col_a,
		"energy_a": _strobe_energy_a,
		"pos_b": _strobe_pos_b,
		"col_b": _strobe_col_b,
		"energy_b": _strobe_energy_b,
		"rain_ripple_time": _rain_ripple_t,
		"asphalt_mat_count": _asphalt_mats.size(),
		"fire_glow_level": _fire_glow_level,
		"fire_backdraft_level": _fire_backdraft_level,
	}


func set_active_fire_glow(fire_pos: Vector3, intensity: float, backdraft_surge: float = 0.0) -> void:
	## Drives zero-cost dynamic wet-pavement orange fire reflection streaks and pool warmth
	## when a structure fire or backdraft burns nearby (zero extra lights or shadow casters!).
	_fire_world_pos = fire_pos
	_fire_glow_target = clampf(intensity, 0.0, 1.0)
	_fire_backdraft_target = clampf(backdraft_surge, 0.0, 1.0)
	_fire_override_ttl = 1.25


func get_fire_glow_state() -> Dictionary:
	return {
		"fire_pos": _fire_world_pos,
		"intensity": _fire_glow_level,
		"backdraft_surge": _fire_backdraft_level,
	}


func _poll_fire_scene_state() -> void:
	if _fire_override_ttl > 0.0:
		return
	if not is_instance_valid(_fire_engine_ref):
		var parent_node := get_parent()
		if parent_node != null and is_instance_valid(parent_node):
			_fire_engine_ref = parent_node.get_node_or_null("FirePropagationEngine")
	if not is_instance_valid(_fire_engine_ref) or not _fire_engine_ref.has_method(&"get_fire_status"):
		_fire_glow_target = 0.0
		_fire_backdraft_target = 0.0
		return
	var st_v: Variant = _fire_engine_ref.call(&"get_fire_status")
	if not (st_v is Dictionary):
		_fire_glow_target = 0.0
		_fire_backdraft_target = 0.0
		return
	var st := st_v as Dictionary
	if not bool(st.get("active", false)):
		_fire_glow_target = 0.0
		_fire_backdraft_target = 0.0
		return
	var f_pos := Vector3.ZERO
	if _fire_engine_ref.has_method(&"get_fire_center"):
		var c_v: Variant = _fire_engine_ref.call(&"get_fire_center")
		if c_v is Vector3:
			f_pos = c_v as Vector3
	var knock := clampf(float(st.get("knockdown_pct", 0.0)) / 100.0, 0.0, 1.0)
	var base_int := clampf(1.0 - knock, 0.0, 1.0)
	var bd_surge := 0.55 if bool(st.get("flashover", false)) else 0.0
	if _fire_engine_ref.has_method(&"get_vvdc_state"):
		var vv_v: Variant = _fire_engine_ref.call(&"get_vvdc_state")
		if vv_v is Dictionary:
			var vv := vv_v as Dictionary
			var fg := clampf(float(vv.get("fire_glow_intensity", base_int)), 0.0, 1.5)
			base_int = clampf(maxf(base_int * 0.72, fg * 0.85), 0.0, 1.0)
			var bds := String(vv.get("backdraft_stage", "NONE")).to_upper()
			if bds.contains("DEFLAG") or bds.contains("BLAST"):
				bd_surge = maxf(bd_surge, 1.0)
			elif bds.contains("POST") or bool(vv.get("flashover_active", false)):
				bd_surge = maxf(bd_surge, 0.68)
	# Proximity fade around active camera so distant fires never warm unrelated neighborhoods
	var prox := 1.0
	if is_instance_valid(_wx) and is_instance_valid(_wx.follow_camera_node):
		var cam_d := _wx.follow_camera_node.global_position.distance_to(f_pos)
		prox = 1.0 - smoothstep(26.0, 155.0, cam_d)
	_fire_world_pos = f_pos
	_fire_glow_target = base_int * prox
	_fire_backdraft_target = bd_surge * prox


func _is_asphalt_strobe_material(mat: ShaderMaterial) -> bool:
	if mat == null or mat.shader == null:
		return false
	var path := mat.shader.resource_path
	if "road_asphalt_aaa" in path:
		return true
	var code := mat.shader.code
	return not code.is_empty() and "strobe_energy_a" in code


func _process(delta: float) -> void:
	var dt := minf(delta, 0.1)
	_tick += dt
	if _tick >= UPDATE_INTERVAL:
		_tick = 0.0
		_update_state(false)

	# 30 Hz wet-asphalt emergency strobe & raindrop ripple uniform update (zero allocations)
	_strobe_tick += dt
	if _strobe_tick >= STROBE_UPDATE_INTERVAL:
		var step_dt := _strobe_tick
		_strobe_tick = 0.0
		if not _strobe_sources_explicit and not is_instance_valid(_strobe_primary):
			_source_scan_t += step_dt
			if _source_scan_t >= 2.0:
				_source_scan_t = 0.0
				_auto_discover_emergency_sources()
		_update_emergency_strobes(step_dt, false)
		_update_steam_drift(step_dt)


func _auto_discover_emergency_sources() -> void:
	var parent_node := get_parent()
	if parent_node == null or not is_instance_valid(parent_node):
		return
	if not is_instance_valid(_strobe_primary):
		var e9 := parent_node.get_node_or_null("Engine9_Drivable") as Node3D
		if e9 != null:
			_strobe_primary = e9


func _is_node_strobe_enabled(node: Node3D, night: float, rain: float) -> bool:
	if node == null or not is_instance_valid(node) or not node.visible:
		return false
	var flag: Variant = node.get("strobes_on")
	if typeof(flag) == TYPE_BOOL:
		return bool(flag)
	return night >= NIGHT_ON or rain > 0.15


func _double_flash_pulse(phase01: float) -> float:
	# Authentic LED Whelen double-burst strobe duty cycle inside a 0..0.5 half-period
	if phase01 < 0.11:
		return 1.0
	if phase01 < 0.19:
		return 0.12
	if phase01 < 0.32:
		return 0.94
	if phase01 < 0.44:
		return 0.16
	return 0.04


func _update_emergency_strobes(dt: float, force: bool) -> void:
	if _asphalt_mats.is_empty() and _pool_mat == null:
		return
	# A freed rig cannot be passed to the typed helper below
	if not is_instance_valid(_strobe_primary):
		_strobe_primary = null
	if not is_instance_valid(_strobe_secondary):
		_strobe_secondary = null
	var wetness := clampf(_wx.road_wetness, 0.0, 1.0) if is_instance_valid(_wx) else 0.0
	var night := clampf(_wx.night_factor, 0.0, 1.0) if is_instance_valid(_wx) else 0.0
	var rain := clampf(_wx.rain_intensity, 0.0, 1.0) if is_instance_valid(_wx) else 0.0

	_strobe_phase_t = fmod(_strobe_phase_t + dt, 1000.0)
	_fire_flicker_t = fmod(_fire_flicker_t + dt, 1000.0)
	if _fire_override_ttl > 0.0:
		_fire_override_ttl = maxf(0.0, _fire_override_ttl - dt)
	_fire_glow_level = move_toward(_fire_glow_level, _fire_glow_target, dt * (2.2 if _fire_glow_target > _fire_glow_level else 0.85))
	_fire_backdraft_level = move_toward(_fire_backdraft_level, _fire_backdraft_target, dt * (3.8 if _fire_backdraft_target > _fire_backdraft_level else 1.1))
	if wetness > 0.45:
		_rain_ripple_t = fmod(_rain_ripple_t + dt * lerpf(0.75, 1.35, rain), 1000.0)

	var energy_scale := lerpf(0.74, 2.08, maxf(night, rain * 0.76))
	var any_active := false
	var primary_active := wetness > 0.15 and _is_node_strobe_enabled(_strobe_primary, night, rain)
	var secondary_active := wetness > 0.15 and _is_node_strobe_enabled(_strobe_secondary, night, rain)
	var fire_wet_active := wetness > 0.12 and (_fire_glow_level > 0.03 or _fire_backdraft_level > 0.03) and _fire_world_pos != STROBE_OFF_POS

	# Primary A: Engine 9 / Chief C4 Whelen LED lightbar (driver-side crimson/white bank)
	if primary_active:
		var cyc_a := fmod(_strobe_phase_t * 3.25, 1.0)
		var is_red := cyc_a < 0.5
		var sub_a := cyc_a if is_red else (cyc_a - 0.5)
		var pulse_a := _double_flash_pulse(sub_a)
		var p_a := _strobe_primary.global_position if _strobe_primary.is_inside_tree() else _strobe_primary.position
		var lat_a := (-_strobe_primary.global_basis.x * 0.82) if (_strobe_primary.is_inside_tree() and not secondary_active and not fire_wet_active) else Vector3.ZERO
		_strobe_pos_a = p_a + lat_a + Vector3(0.0, 3.25, 0.0)
		_strobe_col_a = Vector3(1.0, 0.08, 0.04) if is_red else Vector3(1.0, 0.94, 0.88)
		_strobe_energy_a = (1.22 if is_red else 0.96) * pulse_a * energy_scale
		any_active = true
	else:
		_strobe_pos_a = STROBE_OFF_POS
		_strobe_energy_a = 0.0

	# Secondary B:
	#   1. Explicit PPB / AMR blue-red emergency unit when attached
	#   2. Dynamic structure-fire / backdraft molten-orange wet-pavement reflection bounce when burning nearby
	#   3. Engine 9 officer-side electric Code-3 cobalt-blue bank (creates crossing red/blue wet-street reflections!)
	if secondary_active:
		var cyc_b := fmod(_strobe_phase_t * 3.55 + 0.37, 1.0)
		var is_blue := cyc_b < 0.5
		var sub_b := cyc_b if is_blue else (cyc_b - 0.5)
		var pulse_b := _double_flash_pulse(sub_b)
		var p_b := _strobe_secondary.global_position if _strobe_secondary.is_inside_tree() else _strobe_secondary.position
		_strobe_pos_b = p_b + Vector3(0.0, 2.05, 0.0)
		_strobe_col_b = Vector3(0.06, 0.42, 1.0) if is_blue else Vector3(1.0, 0.08, 0.10)
		_strobe_energy_b = (1.22 if is_blue else 1.08) * pulse_b * energy_scale
		any_active = true
	elif fire_wet_active:
		var f_flick := 0.80 + 0.12 * sin(_fire_flicker_t * 7.4) + 0.08 * sin(_fire_flicker_t * 13.7 + 1.3)
		var f_eff := clampf(_fire_glow_level * (0.75 + 0.45 * night) + _fire_backdraft_level * 0.85, 0.0, 1.45)
		_strobe_pos_b = _fire_world_pos + Vector3(0.0, 3.1, 0.0)
		var bd_t := clampf(_fire_backdraft_level, 0.0, 1.0)
		_strobe_col_b = Vector3(1.0, lerpf(0.36, 0.58, bd_t), lerpf(0.07, 0.18, bd_t))
		_strobe_energy_b = f_eff * f_flick * lerpf(0.88, 1.55, maxf(night, rain * 0.55))
		any_active = true
	elif primary_active:
		# Opposite-phase Code-3 electric cobalt-blue bank on officer side of apparatus roof
		var cyc_blue := fmod(_strobe_phase_t * 3.25 + 0.5, 1.0)
		var is_cobalt := cyc_blue < 0.5
		var sub_blue := cyc_blue if is_cobalt else (cyc_blue - 0.5)
		var pulse_blue := _double_flash_pulse(sub_blue)
		var p_p := _strobe_primary.global_position if _strobe_primary.is_inside_tree() else _strobe_primary.position
		var lat_b := (_strobe_primary.global_basis.x * 0.82) if _strobe_primary.is_inside_tree() else Vector3(0.82, 0.0, 0.0)
		_strobe_pos_b = p_p + lat_b + Vector3(0.0, 3.25, 0.0)
		_strobe_col_b = Vector3(0.06, 0.44, 1.0) if is_cobalt else Vector3(0.38, 0.72, 1.0)
		_strobe_energy_b = (1.16 if is_cobalt else 0.72) * pulse_blue * energy_scale
		any_active = true
	else:
		_strobe_pos_b = STROBE_OFF_POS
		_strobe_energy_b = 0.0

	if not force and not any_active and not _last_strobe_active and wetness <= 0.45:
		return
	_last_strobe_active = any_active

	# The V12 pools mirror the primary lightbar only; the asphalt shader below also takes the secondary
	if _pool_mat != null and (force or any_active or (_pools_root != null and _pools_root.visible)):
		var lit := _strobe_pos_a != STROBE_OFF_POS
		_pool_mat.set_shader_parameter(_P_STROBE_WORLD_POS, _strobe_pos_a)
		_pool_mat.set_shader_parameter(_P_STROBE_STRENGTH, energy_scale if lit else 0.0)
		_pool_mat.set_shader_parameter(_P_STROBE_PHASE, fmod(_strobe_phase_t * 3.25, 1.0))

	for mat: ShaderMaterial in _asphalt_mats:
		if mat == null:
			continue
		mat.set_shader_parameter(_P_STROBE_POS_A, _strobe_pos_a)
		mat.set_shader_parameter(_P_STROBE_COL_A, _strobe_col_a)
		mat.set_shader_parameter(_P_STROBE_ENERGY_A, _strobe_energy_a)
		mat.set_shader_parameter(_P_STROBE_POS_B, _strobe_pos_b)
		mat.set_shader_parameter(_P_STROBE_COL_B, _strobe_col_b)
		mat.set_shader_parameter(_P_STROBE_ENERGY_B, _strobe_energy_b)
		mat.set_shader_parameter(_P_RAIN_RIPPLE_TIME, _rain_ripple_t)


func _update_state(force: bool) -> void:
	if not is_instance_valid(_wx) or _cones_root == null:
		return
	_poll_fire_scene_state()
	_ensure_engine_fx()
	_update_engine_fx_state()
	var night := clampf(_wx.night_factor, 0.0, 1.0)
	var rain := clampf(_wx.rain_intensity, 0.0, 1.0)
	var fire_w := clampf(maxf(_fire_glow_level, _fire_backdraft_level), 0.0, 1.0)
	var rain_night_w := clampf(night * smoothstep(0.18, 0.65, rain), 0.0, 1.0)
	# Same haze curve as WeatherLightingController.apply_all()
	var haze := pow(clampf(1.0 - inverse_lerp(350.0, 10000.0, _wx.visibility_m), 0.0, 1.0), 1.55)
	if not _wx.live_mode and _wx.weather == WeatherLightingController.Weather.HEAVY_FOG:
		haze = 1.0
	var boost := 1.0 - (1.0 - rain) * (1.0 - haze)
	var density: float = _wx.env.fog_density if _wx.env != null else 0.00004
	var density_scaled := density * 100.0
	var rw := _wx.road_wetness
	var cc := _wx.cloud_cover

	if not force and _has_last_state:
		if (
			absf(night - _last_s_night) <= 0.002
			and absf(rw - _last_s_wetness) <= 0.002
			and absf(rain - _last_s_rain) <= 0.002
			and absf(boost - _last_s_boost) <= 0.002
			and absf(density_scaled - _last_s_density) <= 0.002
			and absf(cc - _last_s_cloud) <= 0.002
			and absf(fire_w - _last_pool_fire_w) <= 0.015
			and absf(rain_night_w - _last_pool_rain_night_w) <= 0.015
		):
			return
	_has_last_state = true
	_last_s_night = night
	_last_s_wetness = rw
	_last_s_rain = rain
	_last_s_boost = boost
	_last_s_density = density_scaled
	_last_s_cloud = cc
	_last_pool_fire_w = fire_w
	_last_pool_rain_night_w = rain_night_w

	var on := night >= NIGHT_ON
	var wet := _effective_wetness()
	var daytime_dry := (night < 0.02 and wet < 0.05)
	_cones_root.visible = (not daytime_dry) and on
	_pools_root.visible = night >= NIGHT_DRAW_MIN and (on or wet > POOL_WET_ON)
	_skyline_glow.visible = (not daytime_dry) and on
	_sky_mat.set_shader_parameter(_P_NIGHT_FACTOR, night)
	if _pools_root.visible:
		_pool_mat.set_shader_parameter(_P_NIGHT_FACTOR, night)
		_pool_mat.set_shader_parameter(_P_FOG_DENSITY, density)
		_pool_mat.set_shader_parameter(_P_WETNESS, wet)
		_pool_mat.set_shader_parameter(_P_RAIN_INTENSITY, rain)
		_pool_mat.set_shader_parameter(_P_WET_GAIN, lerpf(1.88, 2.12, rain_night_w))
		_pool_mat.set_shader_parameter(_P_STREAK_GAIN, lerpf(1.28, 1.46, rain_night_w))
		_pool_mat.set_shader_parameter(_P_NEON_AMBER, _BASE_POOL_NEON_AMBER.lerp(_FIRE_POOL_ORANGE, fire_w * 0.42))
		_pool_mat.set_shader_parameter(_P_NEON_SODIUM, _BASE_POOL_NEON_SODIUM.lerp(_FIRE_POOL_ORANGE, fire_w * 0.36))
	if not on:
		return
	_cone_mat.set_shader_parameter(_P_NIGHT_FACTOR, night)
	_cone_mat.set_shader_parameter(_P_FOG_DENSITY, density)
	_cone_mat.set_shader_parameter(_P_RAIN_FOG_BOOST, boost)
	_glow_mat.set_shader_parameter(_P_NIGHT_FACTOR, night)
	_glow_mat.set_shader_parameter(_P_FOG_DENSITY, density)
	_glow_mat.set_shader_parameter(_P_CLOUD_COVER, clampf(cc, 0.0, 1.0))


## WeatherLightingController never lets road_wetness drop below 0.14, even on a dry clear day.
func _effective_wetness() -> float:
	if not is_instance_valid(_wx):
		return 0.0
	var rain := clampf(_wx.rain_intensity, 0.0, 1.0)
	if rain <= 0.02 and _wx.road_wetness <= 0.165:
		return 0.0
	return clampf(maxf(_wx.road_wetness, rain), 0.0, 1.0)


# =============================================================================
# SHARED HELPERS
# =============================================================================

func _load_instances() -> Dictionary:
	var f := FileAccess.open(INSTANCES_PATH, FileAccess.READ)
	if f == null:
		push_warning("NightCityAtmosphere: cannot open " + INSTANCES_PATH)
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if parsed is Dictionary:
		return parsed
	return {}


func _load_material(path: String) -> ShaderMaterial:
	var mat := ShaderMaterial.new()
	var shader := load(path) as Shader
	if shader == null:
		push_warning("NightCityAtmosphere: missing " + path)
	mat.shader = shader
	return mat


func _inline_material(code: String) -> ShaderMaterial:
	var shader := Shader.new()
	shader.code = code
	var mat := ShaderMaterial.new()
	mat.shader = shader
	return mat


func _hash01(x: float, z: float, salt: float) -> float:
	return fposmod(sin(x * 12.9898 + z * 78.233 + salt * 37.719) * 43758.5453, 1.0)


## Splits [Transform3D, Color, Color custom] items into `cell` metre squares, one MultiMesh each.
## Each chunk is culled at `reach` plus its own radius, and never beyond `cull_max`.
func _spawn_chunks(prefix: String, mesh: Mesh, mat: Material, items: Array, reach: float,
		use_colors: bool, parent: Node3D, cell: float = CHUNK_SIZE, shift_z: float = 0.0,
		cull_max: float = INF) -> int:
	var cells: Dictionary = {}
	for it: Array in items:
		var o: Vector3 = (it[0] as Transform3D).origin
		var key := Vector2i(floori(o.x / cell), floori((o.z + shift_z) / cell))
		if not cells.has(key):
			cells[key] = []
		cells[key].append(it)
	for key: Vector2i in cells:
		var list: Array = cells[key]
		var box := _items_bounds(list)
		var center := box.get_center()
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = use_colors
		mm.use_custom_data = true
		mm.mesh = mesh
		mm.instance_count = list.size()
		for i in range(list.size()):
			var xf: Transform3D = list[i][0]
			xf.origin -= center
			mm.set_instance_transform(i, xf)
			if use_colors:
				mm.set_instance_color(i, list[i][1])
			mm.set_instance_custom_data(i, list[i][2])
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "%s_%d_%d" % [prefix, key.x, key.y]
		mmi.multimesh = mm
		mmi.material_override = mat
		mmi.position = center
		mmi.layers = LAYER_NO_MIRRORS
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		# The range is measured to the chunk's AABB centre, so pad it by the chunk's radius. Each instance has
		# already faded to nothing at `reach` in the shader: no popping. The engine shows a chunk again at
		# end - margin, hence the added hysteresis.
		mmi.visibility_range_end = minf(reach + box.size.length() * 0.5 + CULL_HYSTERESIS, cull_max)
		mmi.visibility_range_end_margin = CULL_HYSTERESIS
		parent.add_child(mmi)
	return cells.size()


func _items_bounds(list: Array) -> AABB:
	var box := AABB((list[0][0] as Transform3D).origin, Vector3.ZERO)
	for it: Array in list:
		box = box.expand((it[0] as Transform3D).origin)
	return box


## Largest distance from a chunk's centre to one of its items, for the same cells _spawn_chunks() makes.
func _max_chunk_radius(items: Array, cell: float, shift_z: float) -> float:
	var cells: Dictionary = {}
	for it: Array in items:
		var o: Vector3 = (it[0] as Transform3D).origin
		var key := Vector2i(floori(o.x / cell), floori((o.z + shift_z) / cell))
		if not cells.has(key):
			cells[key] = []
		cells[key].append(it)
	var radius := 0.0
	for key: Vector2i in cells:
		radius = maxf(radius, _items_bounds(cells[key]).size.length() * 0.5)
	return radius


# =============================================================================
# 1. VOLUMETRIC STREETLAMP CONES
# =============================================================================

func _build_lamp_cones(lights: Array) -> void:
	_cones_root = Node3D.new()
	_cones_root.name = "LampCones"
	_cones_root.visible = false
	add_child(_cones_root)
	_cone_mat.set_shader_parameter("cone_length", CONE_LENGTH)
	_cone_mat.set_shader_parameter("fade_end_m", CONE_RANGE)

	var ranked: Array = []              # [score, x, y, z, yaw, in corridor]
	for p: Array in lights:
		var x := float(p[0])
		var z := float(p[2])
		var corridor := false
		for c: Array in LAMP_CORRIDORS:
			if x >= c[0] and x <= c[1] and z >= c[2] and z <= c[3]:
				corridor = true
				break
		var score := Vector2(x, z).length() * (CORRIDOR_PRIORITY if corridor else 1.0)
		ranked.append([score, x, float(p[1]), z, float(p[3]), corridor])
	ranked.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])

	var items: Array = []
	var heads := PackedVector2Array()
	var led_count := 0
	for r: Array in ranked:
		if items.size() >= MAX_CONES:
			break
		var x: float = r[1]
		var z: float = r[3]
		var yaw: float = r[4]
		var head := Vector3(x, float(r[2]) + LAMP_HEAD_Y, z) \
				+ Basis(Vector3.UP, yaw) * Vector3(0.0, 0.0, -LAMP_HEAD_FORWARD)
		var h2 := Vector2(head.x, head.z)
		var twin := false
		for q: Vector2 in heads:
			if q.distance_squared_to(h2) < LAMP_MIN_SPACING * LAMP_MIN_SPACING:
				twin = true
				break
		if twin:
			continue
		heads.append(h2)
		# Major Portland crosswalks & intersections glow crisp cool LED; residential & mid-block poles keep warm sodium-amber!
		var near_crosswalk := false
		for cwi in range(_LED_CROSSWALK_NODES.size()):
			var cw: Vector2 = _LED_CROSSWALK_NODES[cwi]
			var cdx := x - cw.x
			var cdz := z - cw.y
			if cdx * cdx + cdz * cdz < 1024.0:
				near_crosswalk = true
				break
		var led := near_crosswalk or (_hash01(x, z, 1.0) < (0.56 if r[5] else 0.28))
		if led:
			led_count += 1
		var tone := (0.90 if near_crosswalk else (0.86 if led else 0.0)) + 0.10 * _hash01(x, z, 2.0)
		var custom := Color(tone, _hash01(x, z, 3.0), 0.85 + 0.30 * _hash01(x, z, 4.0), 0.0)
		items.append([Transform3D(Basis(Vector3.UP, yaw), head), Color.WHITE, custom])

	stats["cones"] = items.size()
	stats["cones_led"] = led_count
	stats["cones_sodium"] = items.size() - led_count
	var cone_reach := CONE_RANGE
	_cone_mat.set_shader_parameter(&"fade_start_m", maxf(cone_reach - CONE_FADE_MARGIN, cone_reach * 0.72))
	_cone_mat.set_shader_parameter(&"fade_end_m", cone_reach)
	stats["cone_reach_m"] = cone_reach
	stats["cone_chunks"] = _spawn_chunks("Cones", _cone_mesh(), _cone_mat, items, cone_reach, false, _cones_root,
			CONE_CELL, 0.0, CONE_CULL_MAX)


## Open truncated cone hanging from y = 0, with exact smooth normals so the Fresnel edge is clean.
func _cone_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var normals := PackedVector3Array()
	var indices := PackedInt32Array()
	for i in range(CONE_SIDES + 1):
		var a := TAU * float(i) / float(CONE_SIDES)
		var dir := Vector3(cos(a), 0.0, sin(a))
		var n := (dir * CONE_LENGTH + Vector3.UP * (CONE_BOTTOM_RADIUS - CONE_TOP_RADIUS)).normalized()
		verts.append(dir * CONE_TOP_RADIUS)
		verts.append(dir * CONE_BOTTOM_RADIUS + Vector3.DOWN * CONE_LENGTH)
		normals.append(n)
		normals.append(n)
		if i < CONE_SIDES:
			var k := i * 2
			indices.append_array(PackedInt32Array([k, k + 1, k + 2, k + 1, k + 3, k + 2]))
	return _array_mesh(verts, normals, indices)


func _array_mesh(verts: PackedVector3Array, normals: PackedVector3Array, indices: PackedInt32Array) -> ArrayMesh:
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


# =============================================================================
# 2. NEON BOUNCE POOLS
# =============================================================================

func _build_neon_pools() -> void:
	_pools_root = Node3D.new()
	_pools_root.name = "NeonPools"
	_pools_root.visible = false
	add_child(_pools_root)

	stats["pools_hawthorne"] = _add_street_pools("hawthorne", HAWTHORNE_POOLS, 1.0)
	stats["pools_belmont"] = _add_street_pools("belmont", BELMONT_POOLS, 0.9)
	stats["pools_division"] = _add_street_pools("division", DIVISION_POOLS, 0.9, 0.45)
	# Road-only wet-asphalt reflection for Tom's Restaurant & Bar (3871 SE Division St, v16_hero_toms_bar.glb)
	# strictly south of the 3D hero building footprint (Z in [604.6..641.6]) on SE Division asphalt!
	_add_pool(-45.3, 647.8, 5.8, 3.6, ROAD_Y, "amber", 0.82, 0.0, 1.0, 0.55)
	stats["pools_division"] = int(stats["pools_division"]) + 1
	stats["pools_chavez"] = _add_chavez_pools()
	for p: Array in APRON_POOLS:
		# sample_height() already returns the top of the concrete pad here
		_add_pool(p[0], p[1], p[2], p[3], 0.0, p[4], p[5], p[6], 0.7, 0.25)
	stats["pools_apron"] = APRON_POOLS.size()

	var quad := _array_mesh(
		PackedVector3Array([Vector3(-1, 0, -1), Vector3(1, 0, -1), Vector3(1, 0, 1), Vector3(-1, 0, 1)]),
		PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP]),
		PackedInt32Array([0, 1, 2, 0, 2, 3]))
	stats["pools"] = _pool_items.size()
	# Pools fade out over 15 m in the shader (80..95 m); their chunks are culled at 95 m + streak + chunk radius.
	var pool_max_r := _max_chunk_radius(_pool_items, POOL_CELL, POOL_CELL_SHIFT_Z)
	var reach := POOL_VIS_RANGE
	var pool_hard_cull: float = minf(reach + POOL_STREAK_MARGIN + pool_max_r + CULL_HYSTERESIS, POOL_CULL_MAX)
	_pool_mat.set_shader_parameter(&"fade_start_m", maxf(reach - POOL_FADE_MARGIN, reach * 0.72))
	_pool_mat.set_shader_parameter(&"fade_end_m", reach)
	stats["pool_reach_m"] = reach
	stats["pool_hard_cull_m"] = pool_hard_cull
	stats["pool_chunks"] = _spawn_chunks("Pools", quad, _pool_mat, _pool_items, reach + POOL_STREAK_MARGIN, true,
			_pools_root, POOL_CELL, POOL_CELL_SHIFT_Z, POOL_CULL_MAX)
	for c: Node in _pools_root.get_children():
		(c as GeometryInstance3D).extra_cull_margin = POOL_STREAK_MARGIN
	_pool_items.clear()


## One pool on the sidewalk and one longer reflection on the asphalt per row. They are separate quads
## because the curb puts the two surfaces at different heights.
func _add_street_pools(street: String, rows: Array, gain: float, accent: float = 1.0) -> int:
	var spec: Dictionary = STREETS[street]
	var hw: float = spec["hw"]
	var before := _pool_items.size()
	for r: Array in rows:
		var x: float = r[0]
		var side := float(r[1])
		var half: float = r[2]
		var bright: float = gain * (float(r[4]) if r.size() > 4 else 1.0)
		var cz := _center_z(spec["line"], x)
		_add_pool(x, cz + side * (hw + float(spec["walk"])), half, 2.7, WALK_Y, r[3], bright * 0.55, 0.0, 0.45, accent * 0.5)
		_add_pool(x, cz + side * (hw - 3.2), half * 1.15, 4.6, ROAD_Y, r[3], bright * 0.72, 0.0, 1.0, accent)
	return _pool_items.size() - before


func _add_chavez_pools() -> int:
	for r: Array in CHAVEZ_POOLS:
		var z: float = r[0]
		# _center_z() interpolates the second column by the first, so it also serves [z, x] lines
		var x := _center_z(CHAVEZ_LINE, z) + float(r[1]) * CHAVEZ_LANE
		# The station pad is flat and sample_height() already returns its surface there
		var surface := 0.03 if z >= -18.0 and z <= 15.0 else ROAD_Y
		_add_pool(x, z, 2.6, r[2], surface, r[3], r[4], 0.0, 1.0, 0.8)
	return CHAVEZ_POOLS.size()


func _add_pool(x: float, z: float, half_x: float, half_z: float, surface: float, color_name: String,
		bright: float, pulse: float, ripple: float, accent: float = 0.0) -> void:
	# Guard against flat pools overlapping the 3D Tom's Restaurant & Bar hero building footprint
	if TOMS_BAR_HERO_FOOTPRINT.intersects(Rect2(x - half_x, z - half_z, half_x * 2.0, half_z * 2.0)):
		return
	var up := Vector3.UP if surface == 0.0 else _wd.sample_normal(x, z, 4.0)
	var right := (Vector3.RIGHT - up * up.x).normalized()
	var basis_ := Basis(right * half_x, up, right.cross(up) * half_z)
	var pos := Vector3(x, _wd.sample_height(x, z) + surface + POOL_LIFT, z)
	var col: Color = (NEON[color_name] as Color).srgb_to_linear()
	col.a = bright
	_pool_items.append([Transform3D(basis_, pos), col, Color(_hash01(x, z, 5.0), pulse, ripple, accent)])


func _center_z(line: Array, x: float) -> float:
	var prev: Array = line[0]
	if x <= prev[0]:
		return prev[1]
	for i in range(1, line.size()):
		var cur: Array = line[i]
		if x <= cur[0]:
			return lerpf(prev[1], cur[1], (x - float(prev[0])) / (float(cur[0]) - float(prev[0])))
		prev = cur
	return prev[1]


# =============================================================================
# 3. DOWNTOWN SKYLINE, BRIDGES & WEST HILLS
# =============================================================================

func _build_skyline() -> void:
	_tri_count = 0
	stats["towers"] = 0
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	_build_ground_and_hills(st)
	_build_towers(st)
	_build_bridges(st)
	_mesh_node("DowntownSkyline", st, _sky_mat)

	var glow := SurfaceTool.new()
	glow.begin(Mesh.PRIMITIVE_TRIANGLES)
	_build_glow(glow)
	_skyline_glow = _mesh_node("DowntownGlow", glow, _glow_mat)

	stats["skyline_tris"] = _tri_count
	if _tri_count > SKYLINE_TRI_BUDGET:
		push_warning("NightCityAtmosphere: skyline uses %d triangles" % _tri_count)


func _mesh_node(node_name: String, st: SurfaceTool, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = st.commit()
	mi.material_override = mat
	mi.layers = LAYER_NO_MIRRORS
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)
	return mi


func _tri(st: SurfaceTool, p: Array, uv: Array, n: Vector3, kind: Vector2, col: Color) -> void:
	# Godot front faces are clockwise: the winding cross product points away from the normal
	var a: Vector3 = p[0]
	var b: Vector3 = p[1]
	var c: Vector3 = p[2]
	var flip := (b - a).cross(c - a).dot(n) > 0.0
	for i: int in ([0, 2, 1] if flip else [0, 1, 2]):
		st.set_normal(n)
		st.set_color(col)
		st.set_uv(uv[i])
		st.set_uv2(kind)
		st.add_vertex(p[i])
	_tri_count += 1


func _quad(st: SurfaceTool, p: Array, uv: Array, n: Vector3, kind: Vector2, col: Color) -> void:
	_tri(st, [p[0], p[1], p[2]], [uv[0], uv[1], uv[2]], n, kind, col)
	_tri(st, [p[0], p[2], p[3]], [uv[0], uv[2], uv[3]], n, kind, col)


## Convex prism over `base` (x, z points); `taper` scales the top about the centre, 0 makes a pyramid.
func _prism(st: SurfaceTool, base: PackedVector2Array, y0: float, y1: float, taper: float,
		kind: float, seed_v: float, col: Color) -> void:
	var c := Vector2.ZERO
	for p: Vector2 in base:
		c += p
	c /= float(base.size())
	var k := Vector2(kind, seed_v)
	var lin := col.srgb_to_linear()
	var run := 0.0
	var top := PackedVector3Array()
	for p: Vector2 in base:
		var t := c + (p - c) * taper
		top.append(Vector3(t.x, y1, t.y))
	for i in range(base.size()):
		var j := (i + 1) % base.size()
		var a := Vector3(base[i].x, y0, base[i].y)
		var b := Vector3(base[j].x, y0, base[j].y)
		var w := a.distance_to(b)
		var n := (b - a).cross(((top[i] + top[j]) - (a + b)) * 0.5).normalized()
		var out := (a + b) * 0.5 - Vector3(c.x, y0, c.y)
		if n.dot(out) < 0.0:
			n = -n
		if taper <= 0.0:
			_tri(st, [a, b, top[i]], [Vector2(run, y0), Vector2(run + w, y0), Vector2(run + w * 0.5, y1)], n, k, lin)
		else:
			_quad(st, [a, b, top[j], top[i]],
				[Vector2(run, y0), Vector2(run + w, y0), Vector2(run + w, y1), Vector2(run, y1)], n, k, lin)
		run += w
	if taper > 0.0:
		var roof := Vector2(K_CROWN if kind == K_CROWN else K_PLAIN, seed_v)
		for i in range(1, base.size() - 1):
			_tri(st, [top[0], top[i], top[i + 1]], [Vector2.ZERO, Vector2.ZERO, Vector2.ZERO], Vector3.UP, roof, lin)


## Rectangle footprint: `w` runs north-south (the side that faces Station 9), `d` east-west.
func _rect(x: float, z: float, w: float, d: float, skew: float = 0.0) -> PackedVector2Array:
	return PackedVector2Array([
		Vector2(x + d * 0.5, z - w * 0.5 + skew), Vector2(x + d * 0.5, z + w * 0.5 + skew),
		Vector2(x - d * 0.5, z + w * 0.5 - skew), Vector2(x - d * 0.5, z - w * 0.5 - skew)])


func _ring(x: float, z: float, rx: float, rz: float, sides: int) -> PackedVector2Array:
	var out := PackedVector2Array()
	for i in range(sides):
		var a := TAU * (float(i) + 0.5) / float(sides)
		out.append(Vector2(x + cos(a) * rx, z + sin(a) * rz))
	return out


func _build_towers(st: SurfaceTool) -> void:
	var b := BANK_Y
	# Wells Fargo Center: 166 m white slab with a dark mechanical crown
	_prism(st, _rect(-2440, -339, 60, 34), b, b + 156, 1.0, K_WINDOWS, 0.13, Color(0.74, 0.74, 0.72))
	_prism(st, _rect(-2440, -339, 60, 34), b + 156, b + 166, 1.0, K_PLAIN, 0.13, Color(0.30, 0.30, 0.32))
	# U.S. Bancorp Tower "Big Pink": 163 m parallelogram of pink granite and copper glass
	_prism(st, _rect(-2420, -1206, 64, 38, 9), b, b + 156, 1.0, K_WINDOWS, 0.37, Color(0.74, 0.50, 0.46))
	_prism(st, _rect(-2420, -1206, 64, 38, 9), b + 156, b + 163, 1.0, K_CROWN, 0.37, Color(0.60, 0.26, 0.24))
	# KOIN Center: brick tiers stepping up to the lit pyramid, 155 m
	_prism(st, _rect(-2345, -217, 46, 46), b, b + 92, 1.0, K_WINDOWS, 0.61, Color(0.66, 0.38, 0.26))
	_prism(st, _rect(-2345, -217, 37, 37), b + 92, b + 114, 1.0, K_WINDOWS, 0.62, Color(0.66, 0.38, 0.26))
	_prism(st, _rect(-2345, -217, 29, 29), b + 114, b + 129, 1.0, K_WINDOWS, 0.63, Color(0.70, 0.42, 0.30))
	_prism(st, _rect(-2345, -217, 29, 29), b + 129, b + 155, 0.0, K_CROWN, 0.6, Color(0.62, 0.72, 0.80))
	# PacWest Center: 127 m silver tower with stepped shoulders
	_prism(st, _rect(-2450, -406, 30, 40), b, b + 127, 1.0, K_WINDOWS, 0.29, Color(0.66, 0.69, 0.73))
	_prism(st, _rect(-2450, -429, 16, 36), b, b + 112, 1.0, K_WINDOWS, 0.28, Color(0.62, 0.65, 0.70))
	_prism(st, _rect(-2450, -383, 16, 36), b, b + 99, 1.0, K_WINDOWS, 0.27, Color(0.62, 0.65, 0.70))
	# Fox Tower: 113 m, curved faces stepping back twice
	_prism(st, _ring(-2450, -762, 25, 30, 8), b, b + 88, 1.0, K_WINDOWS, 0.83, Color(0.68, 0.64, 0.58))
	_prism(st, _ring(-2456, -762, 19, 22, 8), b + 88, b + 113, 1.0, K_WINDOWS, 0.84, Color(0.56, 0.62, 0.68))
	# Park Avenue West: 153 m glass tower
	_prism(st, _rect(-2475, -800, 32, 36), b, b + 153, 1.0, K_WINDOWS, 0.47, Color(0.50, 0.58, 0.64))
	# 1000 Broadway: 88 m with its domed top
	_prism(st, _rect(-2465, -610, 40, 38), b, b + 78, 1.0, K_WINDOWS, 0.71, Color(0.66, 0.56, 0.54))
	_prism(st, _ring(-2465, -610, 18, 19, 6), b + 78, b + 88, 0.45, K_PLAIN, 0.71, Color(0.44, 0.42, 0.44))
	stats["towers"] = 7

	# Background blocks between the landmarks
	var count := 16
	for i in range(count):
		var f := float(i)
		var z := lerpf(-1420.0, 150.0, (f + 0.5) / float(count)) + 26.0 * (_hash01(f, 3.0, 6.0) - 0.5)
		var x := -2500.0 + 30.0 * (_hash01(f, 5.0, 7.0) - 0.5)
		var core := 1.0 - clampf(absf(z + 560.0) / 1100.0, 0.0, 1.0)
		var h := 26.0 + 58.0 * core * (0.55 + 0.45 * _hash01(f, 7.0, 8.0))
		var shade := 0.42 + 0.24 * _hash01(f, 9.0, 9.0)
		_prism(st, _rect(x, z, 42.0 + 26.0 * _hash01(f, 11.0, 10.0), 34.0), b, b + h, 1.0, K_WINDOWS,
				0.05 + 0.055 * f, Color(shade, shade * 0.97, shade * 0.93))
		stats["towers"] += 1


func _build_bridges(st: SurfaceTool) -> void:
	var steel := Color(0.24, 0.34, 0.30)
	# Hawthorne Bridge: deck and truss on the line of SE Hawthorne Blvd, 50 m vertical-lift towers
	_prism(st, _rect(-2249, -173, 16, 158), DECK_Y - 2.0, DECK_Y, 1.0, K_PLAIN, 0.0, steel)
	for side: float in [-1.0, 1.0]:
		_prism(st, _rect(-2249, -173 + side * 7.0, 1.2, 130), DECK_Y + 6.0, DECK_Y + 7.6, 1.0, K_PLAIN, 0.0, steel)
	for tx: float in [-2212.0, -2286.0]:
		for side: float in [-1.0, 1.0]:
			_prism(st, _rect(tx, -173 + side * 7.5, 2.6, 5.0), 0.0, DECK_Y + 38.0, 0.8, K_PLAIN, 0.0, steel)
		_prism(st, _rect(tx, -173, 18, 6), DECK_Y + 36.0, DECK_Y + 41.0, 1.0, K_PLAIN, 0.0, steel)
	# Burnside Bridge: bascule deck with four Italianate operator towers
	var stone := Color(0.62, 0.60, 0.54)
	_prism(st, _rect(-2249, -1350, 24, 158), DECK_Y - 3.0, DECK_Y, 1.0, K_PLAIN, 0.0, stone)
	for tx: float in [-2216.0, -2282.0]:
		for side: float in [-1.0, 1.0]:
			_prism(st, _rect(tx, -1350 + side * 13.5, 6, 6), 0.0, DECK_Y + 13.0, 1.0, K_PLAIN, 0.0, stone)
			_prism(st, _rect(tx, -1350 + side * 13.5, 7.5, 7.5), DECK_Y + 13.0, DECK_Y + 17.0, 0.0, K_PLAIN, 0.0, Color(0.46, 0.24, 0.18))


func _hill_y(z: float) -> float:
	var env_ := smoothstep(-2500.0, -1700.0, z) * (1.0 - smoothstep(500.0, 1700.0, z))
	return BANK_Y + env_ * (92.0 + 20.0 * sin(z * 0.0047 + 1.1) + 9.0 * sin(z * 0.0131))


func _build_ground_and_hills(st: SurfaceTool) -> void:
	var dark := Color(0.16, 0.18, 0.17).srgb_to_linear()
	var z0 := -2500.0
	var z1 := 1700.0
	# Willamette River, then the flat west bank
	_quad(st, [Vector3(-2172, 2, z0), Vector3(-2172, 2, z1), Vector3(-2325, 2, z1), Vector3(-2325, 2, z0)],
		[Vector2(z0, 0), Vector2(z1, 0), Vector2(z1, 150), Vector2(z0, 150)], Vector3.UP,
		Vector2(K_RIVER, 0), Color(0.12, 0.17, 0.20).srgb_to_linear())
	_quad(st, [Vector3(-2325, BANK_Y, z0), Vector3(-2325, BANK_Y, z1), Vector3(-2600, BANK_Y, z1), Vector3(-2600, BANK_Y, z0)],
		[Vector2.ZERO, Vector2.ZERO, Vector2.ZERO, Vector2.ZERO], Vector3.UP, Vector2(K_PLAIN, 0), dark)

	# West Hills: one ridge line with a face on each side
	var fir := Color(0.17, 0.25, 0.19).srgb_to_linear()
	var segs := 24
	for i in range(segs):
		var za := lerpf(z0, z1, float(i) / float(segs))
		var zb := lerpf(z0, z1, float(i + 1) / float(segs))
		var ya := _hill_y(za)
		var yb := _hill_y(zb)
		var crest_a := Vector3(-2650, ya, za)
		var crest_b := Vector3(-2650, yb, zb)
		var n := Vector3(0.80, 0.60, -(yb - ya) / (zb - za) * 0.60).normalized()
		_quad(st, [Vector3(-2600, BANK_Y, za), Vector3(-2600, BANK_Y, zb), crest_b, crest_a],
			[Vector2(za, 0), Vector2(zb, 0), Vector2(zb, yb), Vector2(za, ya)], n, Vector2(K_HILL, 0), fir)
		_quad(st, [crest_a, crest_b, Vector3(-2900, 0, zb), Vector3(-2900, 0, za)],
			[Vector2.ZERO, Vector2.ZERO, Vector2.ZERO, Vector2.ZERO], Vector3(-0.35, 0.94, 0.0), Vector2(K_PLAIN, 0), fir)

	for mast: Array in _masts():
		_prism(st, _rect(-2648, mast[0], 7, 7), _hill_y(mast[0]) - 3.0, mast[1], 0.25, K_PLAIN, 0.0, Color(0.58, 0.30, 0.26))


## West Hills broadcast towers: [z, top y]  (KGW, KOIN)
func _masts() -> Array:
	return [[-980.0, _hill_y(-980.0) + 118.0], [-560.0, _hill_y(-560.0) + 104.0]]


func _build_glow(st: SurfaceTool) -> void:
	# Amber horizon dome: a shallow arc between the towers and the hills
	var amber := Color(1.0, 0.60, 0.28).srgb_to_linear()
	var segs := 16
	for i in range(segs):
		var ua := lerpf(-1.0, 1.0, float(i) / float(segs))
		var ub := lerpf(-1.0, 1.0, float(i + 1) / float(segs))
		var a := Vector3(-2595.0 + 120.0 * ua * ua, 0.0, -600.0 + 1900.0 * ua)
		var b := Vector3(-2595.0 + 120.0 * ub * ub, 0.0, -600.0 + 1900.0 * ub)
		var lo := Vector3(0.0, -60.0, 0.0)
		var hi := Vector3(0.0, 600.0, 0.0)
		_quad(st, [a + lo, b + lo, b + hi, a + hi],
			[Vector2(ua, -0.12), Vector2(ub, -0.12), Vector2(ub, 1.0), Vector2(ua, 1.0)],
			Vector3.RIGHT, Vector2(G_DOME, 0), amber)

	# Aviation strobes: three per mast, one on each of the three tallest roofs
	var red := Color(1.0, 0.06, 0.03)
	var phase := 0.0
	for mast: Array in _masts():
		var foot := _hill_y(mast[0])
		for k: float in [1.0, 0.66, 0.33]:
			_sprite(st, Vector3(-2640, lerpf(foot, mast[1], k) + 1.0, mast[0]), 15.0 if k == 1.0 else 9.0, phase, red)
		phase += 0.5
	for roof: Array in [[-2420.0, 169.0, -339.0], [-2398.0, 169.0, -1206.0], [-2455.0, 159.0, -800.0]]:
		_sprite(st, Vector3(roof[0], roof[1], roof[2]), 8.0, phase, red)
		phase += 0.33

	# String lights. The bridges run toward the viewer, so their cross beams and towers carry lights too.
	var bulb := Color(1.0, 0.78, 0.46).srgb_to_linear()
	for side: float in [-1.0, 1.0]:
		_string(st, Vector3(-2172, DECK_Y + 8.5, -173 + side * 8.2), Vector3(-2326, DECK_Y + 8.5, -173 + side * 8.2), bulb)
		_string(st, Vector3(-2172, DECK_Y + 4.0, -1350 + side * 12.5), Vector3(-2326, DECK_Y + 4.0, -1350 + side * 12.5), bulb)
		_string(st, Vector3(-2208, DECK_Y, -173 + side * 7.5), Vector3(-2208, DECK_Y + 40.0, -173 + side * 7.5), bulb)
		_string(st, Vector3(-2212, DECK_Y, -1350 + side * 13.5), Vector3(-2212, DECK_Y + 15.0, -1350 + side * 13.5), bulb)
	_string(st, Vector3(-2208, DECK_Y + 42.5, -184), Vector3(-2208, DECK_Y + 42.5, -162), bulb)


## Soft square glow facing east.
func _sprite(st: SurfaceTool, c: Vector3, r: float, phase: float, col: Color) -> void:
	_quad(st, [c + Vector3(0, -r, -r), c + Vector3(0, -r, r), c + Vector3(0, r, r), c + Vector3(0, r, -r)],
		[Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)], Vector3.RIGHT, Vector2(G_STROBE, phase), col)


## Ribbon of bulbs from a to b, 5 m wide; the bulbs themselves are drawn by the shader.
func _string(st: SurfaceTool, a: Vector3, b: Vector3, col: Color) -> void:
	var along := (b - a).normalized()
	var wide := (Vector3.BACK if absf(along.y) > 0.5 else Vector3.UP) * 2.5
	var n := along.cross(wide).normalized()
	var l := a.distance_to(b)
	_quad(st, [a - wide, b - wide, b + wide, a + wide],
		[Vector2(0, -1), Vector2(l, -1), Vector2(l, 1), Vector2(0, 1)], n, Vector2(G_STRING, 0), col)


# =============================================================================
# 4. ENGINE 9 HEADLIGHT BEAMS & STEAM
# =============================================================================

## Attaches the beams and steam to the primary strobe source if it is a rig with headlights. Without one
## (or before its _ready() has built them) this does nothing and the next state update tries again.
func _ensure_engine_fx() -> void:
	if _beam_mat == null:
		return
	if is_instance_valid(_engine_fx_rig) and _engine_fx_rig == _strobe_primary and is_instance_valid(_beam_node):
		return
	if is_instance_valid(_beam_node):
		_beam_node.queue_free()
	if is_instance_valid(_steam_node):
		_steam_node.queue_free()
	_beam_node = null
	_steam_node = null
	_engine_fx_rig = null
	_rig_pos_valid = false
	if not is_instance_valid(_strobe_primary):
		return
	# Untyped reads: a freed object or a missing property must not raise an error here
	var lamp: Variant = _strobe_primary.get("headlight_l")
	if not is_instance_valid(lamp) or not lamp is Node3D:
		return
	var mount := (lamp as Node3D).get_parent() as Node3D
	if mount == null:
		return
	_engine_fx_rig = _strobe_primary

	_beam_node = _engine_fx_node("V12_HeadlightBeams", _beam_mesh(), _beam_mat, ENGINE_FX_RANGE, mount)
	var far_z := (HEADLIGHT_L.z - BEAM_LENGTH) * BEAM_HIGH_SCALE - 2.0
	_beam_node.custom_aabb = AABB(Vector3(-5.0, -4.0, far_z), Vector3(10.0, 9.0, -far_z - 4.0))
	_steam_node = _engine_fx_node("V12_EngineSteam", _steam_mesh(), _steam_mat, STEAM_RANGE, mount)
	_steam_node.custom_aabb = AABB(Vector3(-6.0, -1.0, -10.0), Vector3(12.0, 6.0, 20.0))
	_steam_mat.set_shader_parameter("fade_end_m", STEAM_RANGE - 6.0)
	stats["engine_fx_draw_calls"] = 2


func _engine_fx_node(node_name: String, mesh: Mesh, mat: Material, reach: float, mount: Node3D) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.material_override = mat
	mi.layers = LAYER_NO_MIRRORS
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = reach
	mi.visible = false
	mount.add_child(mi)
	return mi


## Both cones in one mesh, UV.y running from lamp to far end.
func _beam_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var normals := PackedVector3Array()
	var uvs := PackedVector2Array()
	var phases := PackedVector2Array()
	var indices := PackedInt32Array()
	for lamp: Vector3 in [HEADLIGHT_L, HEADLIGHT_R]:
		var toe := deg_to_rad(BEAM_TOE_DEG) * signf(lamp.x)
		var aim := Basis(Vector3.UP, toe) * Basis(Vector3.RIGHT, deg_to_rad(BEAM_PITCH_DEG))
		var first := verts.size()
		for i in range(BEAM_SIDES + 1):
			var a := TAU * float(i) / float(BEAM_SIDES)
			# Low beams are wider than tall
			var dir := Vector3(cos(a) * 1.25, sin(a) * 0.72, 0.0)
			var out := Vector3(cos(a) * 0.72, sin(a) * 1.25, 0.0).normalized()
			var n := aim * (out * BEAM_LENGTH + Vector3.BACK * (BEAM_END_RADIUS - BEAM_START_RADIUS)).normalized()
			verts.append(lamp + aim * (dir * BEAM_START_RADIUS))
			verts.append(lamp + aim * (dir * BEAM_END_RADIUS + Vector3.FORWARD * BEAM_LENGTH))
			for end: float in [0.0, 1.0]:
				normals.append(n)
				uvs.append(Vector2(float(i) / float(BEAM_SIDES), end))
				phases.append(Vector2(lamp.x * 1.9, 0.0))
			if i < BEAM_SIDES:
				var k := first + i * 2
				indices.append_array(PackedInt32Array([k, k + 1, k + 2, k + 1, k + 3, k + 2]))
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_TEX_UV2] = phases
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## Four coincident vertices per puff; the shader spreads them into a billboard.
func _steam_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var colors := PackedColorArray()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()
	for i in range(STEAM_GRILLE_PUFFS + STEAM_EXHAUST_PUFFS):
		var exhaust := i >= STEAM_GRILLE_PUFFS
		var f := float(i)
		var p := STEAM_EXHAUST if exhaust else STEAM_GRILLE
		if exhaust:
			p += Vector3(0.05, 0.05, 0.10) * (_hash01(f, 1.0, 11.0) - 0.5)
		else:
			p += Vector3(1.5 * (_hash01(f, 1.0, 12.0) - 0.5), 0.55 * (_hash01(f, 2.0, 13.0) - 0.5), 0.0)
		# Even spacing in age keeps the plume continuous
		var n := float(STEAM_EXHAUST_PUFFS if exhaust else STEAM_GRILLE_PUFFS)
		var seed_v := fposmod((f + 0.5 * _hash01(f, 3.0, 14.0)) / n, 1.0)
		var size := (0.34 if exhaust else 0.42) * (0.8 + 0.4 * _hash01(f, 4.0, 15.0))
		for uv: Vector2 in [Vector2(0, 0), Vector2(1, 0), Vector2(1, 1), Vector2(0, 1)]:
			verts.append(p)
			uvs.append(uv)
			colors.append(Color(seed_v, 1.0 if exhaust else 0.0, size, 0.5))
		var k := i * 4
		indices.append_array(PackedInt32Array([k, k + 1, k + 2, k, k + 2, k + 3]))
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_COLOR] = colors
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## Engine 9 has no headlight switch: low beams are always on and `headlights_high` adds high beams.
## A `headlights_on` property is honoured if the controller ever gets one.
func _update_engine_fx_state() -> void:
	if not is_instance_valid(_beam_node) or not is_instance_valid(_steam_node) or not is_instance_valid(_wx):
		return
	var night := clampf(_wx.night_factor, 0.0, 1.0)
	var rain := clampf(_wx.rain_intensity, 0.0, 1.0)
	var fog := clampf(1.0 - inverse_lerp(350.0, 6000.0, _wx.visibility_m), 0.0, 1.0)

	var switch: Variant = _engine_fx_rig.get("headlights_on")
	var lamps_on := bool(switch) if typeof(switch) == TYPE_BOOL else true
	var high_flag: Variant = _engine_fx_rig.get("headlights_high")
	var high := bool(high_flag) if typeof(high_flag) == TYPE_BOOL else false

	# Beams need darkness or something in the air to scatter from
	var dark := smoothstep(0.08, 0.45, night)
	var air := maxf(rain, fog * 0.8)
	var beam := maxf(dark * (0.55 + 0.45 * air), 0.30 * smoothstep(0.15, 0.7, air)) * (1.45 if high else 1.0)
	_beam_node.visible = lamps_on and beam > 0.01
	if _beam_node.visible:
		_beam_mat.set_shader_parameter(_P_BEAM_STRENGTH, beam)
		_beam_mat.set_shader_parameter(_P_RAIN_SCATTER, rain)
		_beam_mat.set_shader_parameter(_P_LENGTH_SCALE, BEAM_HIGH_SCALE if high else 1.0)

	var steam := maxf(smoothstep(STEAM_RAIN_ON, 0.45, rain), 0.55 * dark)
	_steam_node.visible = steam > 0.01
	if _steam_node.visible:
		_steam_mat.set_shader_parameter(_P_STEAM_STRENGTH, steam * (1.0 - smoothstep(4.0, 13.0, _rig_velocity.length())))
		# Unshaded, so dim it by hand: grey daylight -> streetlight-amber night -> fire-warm glow near active fire
		var base_steam := Color(0.78, 0.83, 0.88).lerp(Color(0.40, 0.33, 0.28), dark)
		var fire_warm := clampf(maxf(_fire_glow_level, _fire_backdraft_level), 0.0, 1.0)
		_steam_mat.set_shader_parameter(_P_STEAM_COLOR, base_steam.lerp(Color(0.95, 0.52, 0.24), fire_warm * 0.42))


## Puffs hang in the air while the rig drives on: 30 Hz, only while the steam is visible and near camera.
func _update_steam_drift(dt: float) -> void:
	if not is_instance_valid(_steam_node) or not _steam_node.visible or not _engine_fx_rig.is_inside_tree():
		_rig_pos_valid = false
		return
	var p := _engine_fx_rig.global_position
	if is_instance_valid(_wx) and is_instance_valid(_wx.follow_camera_node):
		var cp := _wx.follow_camera_node.global_position
		var dx := p.x - cp.x
		var dz := p.z - cp.z
		if (dx * dx + dz * dz) > (STEAM_RANGE + 15.0) * (STEAM_RANGE + 15.0):
			_rig_last_pos = p
			_rig_pos_valid = true
			return
	if _rig_pos_valid and dt > 0.0001:
		var v := (p - _rig_last_pos) / dt
		if v.length_squared() > 2500.0:
			v = Vector3.ZERO   # Teleported
		_rig_velocity = _rig_velocity.lerp(v, clampf(dt * 5.0, 0.0, 1.0))
	else:
		_rig_velocity = Vector3.ZERO
	_rig_last_pos = p
	_rig_pos_valid = true
	var wind_drift := Vector3(0.0, 0.0, 0.1)
	if is_instance_valid(_wx):
		var wv := _wx.get_live_wind_vector()
		var wh := Vector2(wv.x, wv.z)
		var wspd := clampf(wh.length() * 0.14, 0.05, 1.15)
		var wdir := wh.normalized() if wh.length_squared() > 0.0001 else Vector2(0.0, 1.0)
		wind_drift = Vector3(wdir.x * wspd, clampf(wv.y * 0.35, -0.08, 0.12), wdir.y * wspd)
	_steam_mat.set_shader_parameter(_P_DRIFT_VELOCITY, wind_drift - _rig_velocity)
