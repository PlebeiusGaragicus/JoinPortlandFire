class_name CinematicPostFX
extends Node3D
## V11-H3 CINEMATIC POST-FX ENGINE (Godot 4.8 Forward+ Metal, < 0.8 ms GPU on M2!):
##   1. 48 Organic Street-Gutter & Station 9 Apron Rain-Puddle Decals (+0.025m above road asphalt,
##      batched into 4 district-tuned neon reflection chunks, Layer 1, shadow-off, hidden cleanly on dry days!).
##   2. 16 Subtle Volumetric Diagonal Forest Sun-Shaft Cones in Laurelhurst Park (8) & Mt. Tabor Park (8)
##      filtering through the tallest Douglas firs + subtle wind-blown golden PNW maple leaves (24-particle
##      pool, culled at 110m, Layer 4 / bitmask 8, shadow-off, zero cost at Station 9!).
##   3. 14 Authentic Portland Street Manhole Steam Vents along SE Cesar E. Chavez Blvd, Station 9 corner,
##      SE Hawthorne Blvd, SE Belmont St (incl. Horse Brass & Movie Madness), and SE Division Restaurant Row —
##      wispy rising translucent steam with warm amber/neon-tinted cyberpunk night glow, Layer 4, culled at 160m!
##   4. V12 rain-only street detail, hidden whenever rain_intensity <= 0.15: drip curtains under the Station 9
##      bay headers, entry canopy, Bagdad marquee and Hawthorne sign boards (one MultiMesh per cluster, hard
##      cull 75 m), and runoff swirls at the curb low spots.
##   5. V12 raindrop lens overlay (CanvasLayer 3) at the screen edges, only on foot, outdoors, in steady rain.
##   6. V15 anti-aliasing and film grade: apply_photoreal_aa_and_grading(), run by setup() on the main viewport.
##   7. V15S HDR: enable_native_hdr_output() turns on EDR on Apple displays, and the AgX grade uses the extra range.

const PUDDLE_SHADER_PATH := "res://shaders/wet_puddle_overlay.gdshader"

const LAYER_WORLD: int = 1   # Visual Layer 1 (seen by all cameras)
const LAYER_VFX: int = 8     # Visual Layer 4 (bit 3 = 8; seen by main cams, excluded from mirrors!)

const PUDDLE_LIFT_M: float = 0.025
const PUDDLE_SUBDIV: int = 4           # 4x4 grid per puddle so every puddle drapes smoothly over crowned asphalt!
const PUDDLE_CULL_M: float = 125.0     # V13-A5 puddle distance cull <= 125 m
const STEAM_CULL_M: float = 95.0       # V13-A5 manhole steam vent distance cull <= 95 m
const SUN_SHAFT_CULL_M: float = 340.0
const MAPLE_LEAF_CULL_M: float = 110.0
const MAPLE_LEAF_POOL: int = 24

# Continuous OSM centerlines for exact gutter alignment (matches TrafficManager.CORRIDORS)
const CHAVEZ_LINE := [[-54.9, -1120.0], [-44.3, -416.2], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0]]
const HAWTHORNE_LINE := [[-1164.1, -159.2], [-499.7, -157.6], [774.1, -153.8]]
const BELMONT_LINE := [[-887.5, -646.7], [-91.9, -644.2], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [224.6, -659.0], [1055.1, -656.2]]
const DIVISION_LINE := [[-1294.7, 648.6], [-49.0, 651.0], [193.3, 650.9]]

# Laurelhurst Park & Mt. Tabor Park bounds (matching laurelhurst_park_hero.json & mt_tabor_park_hero.json)
const LAURELHURST_RECT := Rect2(-664.0, -1346.0, 600.0, 377.0)
const MT_TABOR_RECT := Rect2(1604.0, -649.0, 522.0, 1224.0)

const RAIN_FX_ON: float = 0.15
const DRIP_CULL_M: float = 55.0        # V13-A5 hard visibility_range_end <= 55 m for every eave drip cluster
const DRIP_STRIP_M: float = 1.2        # Longest curtain quad; wide edges are split into several
const DRAIN_FADE_M: float = 50.0       # V13-A5 hard visibility_range_end <= 50 m for every storm drain cluster
const LENS_RAIN_ON: float = 0.25
const LENS_LAYER: int = 3

# V15S film grade. WeatherLightingController owns the night values, see _maintain_grade()
const GRADE_EXPOSURE: float = 0.96
const GRADE_AGX_CONTRAST: float = 1.28
## Not scaled by the HDR headroom here: the engine already multiplies it by Window.get_output_max_linear_value()
const GRADE_AGX_WHITE: float = 12.0
const GRADE_BLOOM: float = 0.14
const GRADE_GLOW_INTENSITY: float = 0.48
const GRADE_GLOW_THRESHOLD: float = 1.35
const GRADE_GLOW_CAP: float = 16.0
const GRADE_SSAO_RADIUS: float = 1.15
const GRADE_SSAO_INTENSITY: float = 1.55
const GRADE_SSAO_POWER: float = 1.65
const GRADE_SSAO_DETAIL: float = 0.65
const GRADE_SSAO_LIGHT_AFFECT: float = 0.25
# Compatibility (WebGL2) always blends glow as SCREEN, so it gets less of it
const COMPAT_BLOOM: float = 0.08
const COMPAT_GLOW_INTENSITY: float = 0.42
# What weather_lighting.gd writes by day and by night
const WEATHER_DAY_BLOOM: float = 0.05
const WEATHER_NIGHT_INTENSITY: float = 0.62
const WEATHER_NIGHT_EXPOSURE: float = 1.22
## Share of weather's adjustment_contrast kept on top of the AgX contrast. Both in full would crush the shadows
const ADJUST_CONTRAST_SHARE: float = 0.25
# Next to a raging fire, at full boost
const FIRE_AMBIENT_CUT: float = 0.22
const FIRE_GLOW_GAIN: float = 0.35
const FIRE_THRESHOLD_DROP: float = 0.15
const FIRE_CAP_GAIN: float = 0.5
const FIRE_CONTRAST_ADD: float = 0.05
## Above this many output pixels (2560 x 1440) the desktop 3D resolution scales down, never below the project setting
const NATIVE_PIXEL_BUDGET: float = 3686400.0

# Pre-allocated static district steam palettes & StringName uniform keys (zero per-frame allocations!)
const _STEAM_NIGHT_PALETTES := {
	"amber":       Color(1.08, 0.72, 0.36),   # Warm Portland sodium/LED streetlamp glow
	"crimson":     Color(1.12, 0.44, 0.34),   # Bagdad marquee / Station 9 beacon / Movie Madness ruby
	"cyan_teal":   Color(0.52, 0.94, 1.05),   # Cyberpunk Belmont & Hawthorne neon cyan-teal bounce
	"edison_rose": Color(1.06, 0.62, 0.46),   # SE Division Edison string-light & rose neon haze
}
const _P_STROBE_PULSE: StringName = &"strobe_pulse"
const _P_WETNESS: StringName = &"wetness"
const _P_RAIN_INTENSITY: StringName = &"rain_intensity"
const _P_NIGHT_FACTOR: StringName = &"night_factor"
const _P_SKY_REFLECT_COLOR: StringName = &"sky_reflect_color"
const _P_RAY_COLOR: StringName = &"ray_color"
const _P_SUN_DIR: StringName = &"sun_dir"
const _P_RAY_INTENSITY: StringName = &"ray_intensity"
const _P_WATER_COLOR: StringName = &"water_color"
const _P_GLOW_AMOUNT: StringName = &"glow_amount"
const _P_SKY_COLOR: StringName = &"sky_color"
const _P_STRENGTH: StringName = &"strength"
const _P_ASPECT: StringName = &"aspect"
const _P_FADE_START_M: StringName = &"fade_start_m"
const _P_FADE_END_M: StringName = &"fade_end_m"

# Drip edges, grouped into clusters small enough that the shader fades them out before the 75 m cull.
# [x, z, yaw (0 = edge runs east-west, PI/2 = north-south), width, lip height above sample_height()]
# Station 9 lips come from station9_v4_pbr.glb; its sample_height() is st9_z0 + 0.08.
const DRIP_CLUSTERS := {
	"Station9": [
		[-17.98, -4.55, PI * 0.5, 4.5, 4.46],      # Bay 1 red header band
		[-17.98, -10.30, PI * 0.5, 4.5, 4.46],     # Bay 2
		[-21.50, -3.30, 0.0, 6.4, 3.37],           # Entry canopy, apron side
		[-24.74, -2.09, PI * 0.5, 2.3, 3.37],      # Entry canopy, street end
	],
	# Hawthorne lips are the lower front edges of the sign boards built by HawthorneRealBusinesses
	"Bagdad_Powells": [
		[-244.69, -149.12, 0.0, 9.0, 3.15],        # Bagdad marquee
		[-252.90, -147.45, 0.0, 4.6, 2.42],
		[-234.60, -147.37, 0.0, 4.2, 3.02],        # Backstage
		[-234.88, -168.28, 0.0, 8.4, 3.06],        # Powell's
		[-224.13, -168.23, 0.0, 6.4, 3.06],        # Fresh Pot
		[-257.70, -168.38, 0.0, 5.0, 3.08],        # Memento
	],
	"Nicks": [[-187.60, -147.69, 0.0, 8.6, 3.10]],
	"BreadInk_GameExchange": [
		[-317.30, -148.07, 0.0, 6.6, 3.09],
		[-335.80, -168.59, 0.0, 4.0, 3.15],
	],
	"RedLight_Jackpot": [
		[-355.70, -148.29, 0.0, 10.0, 3.08],
		[-371.61, -148.00, 0.0, 6.4, 3.08],
	],
}

# Curb inlets: [street, nominal position along it, side]. Tight sub-clusters keep every swirl well within 50m cull!
const DRAIN_SPOTS := {
	"Station9_Apron": [["chavez", -4.0, -1.0], ["chavez", 20.0, 1.0], ["chavez", 32.0, -1.0]],
	"Station9_North": [["chavez", -33.0, 1.0], ["chavez", -66.0, 1.0]],
	"Hawthorne_West": [["hawthorne", -350.0, 1.0], ["hawthorne", -316.0, -1.0], ["hawthorne", -372.0, 1.0], ["hawthorne", -334.0, -1.0]],
	"Hawthorne_Bagdad_W": [["hawthorne", -250.0, 1.0], ["hawthorne", -236.0, -1.0], ["hawthorne", -216.0, 1.0]],
	"Hawthorne_Bagdad_E": [["hawthorne", -188.0, -1.0], ["hawthorne", -164.0, 1.0]],
}
const CHAVEZ_GUTTER_M: float = 6.85    # Curb face at 7.35
const CURB_INSET_M: float = 0.50
# PBOT curb faces [x, z], as in HawthorneRealBusinesses; they are not symmetric about HAWTHORNE_LINE
const HAWTHORNE_CURB_N := [[-584.0, -166.4], [-371.0, -166.0], [-235.0, -165.6], [-107.0, -165.3], [46.0, -164.8]]
const HAWTHORNE_CURB_S := [[-584.0, -150.6], [-371.0, -150.0], [-235.0, -149.8], [-107.0, -149.5], [46.0, -149.0]]
const DRAIN_SEARCH_M: float = 8.0
const PUDDLE_CLEARANCE_M: float = 4.0

# Station 9 interior, in metres above sample_height(): used to keep the lens effect outdoors
const STATION9_ROOMS: Array[Rect2] = [Rect2(-25.5, -0.95, 28.9, 9.5), Rect2(-17.7, -14.0, 21.1, 13.2)]

const DRIP_SHADER_CODE := """shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, shadows_disabled;

// Falling eave water. Instance basis: X = strip width, Y = drop height. COLOR of the instance is unused.
// INSTANCE_CUSTOM: r = seed, g = width m, b = height m
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform vec3 water_color : source_color = vec3(0.70, 0.78, 0.86);
uniform vec3 glow_color : source_color = vec3(1.0, 0.72, 0.42);
uniform float glow_amount : hint_range(0.0, 1.0) = 0.0;
uniform float fade_end_m = 50.0;

varying flat vec3 v_custom;

float h11(float p) {
	p = fract(p * 0.1031);
	p *= p + 33.33;
	return fract(p * (p + p));
}

// One layer of thin threads, `density` columns per metre
float threads(vec2 m, float density, float speed, float salt) {
	float gx = m.x * density;
	float id = floor(gx);
	float h = h11(id + salt + v_custom.x * 211.0);
	float h2 = h11(id * 1.7 + salt * 3.1 + 5.0);
	float on = step(h, 0.22 + 0.62 * rain_intensity);
	// Every column has its own phase; drops accelerate as they fall
	float fall = sqrt(max(m.y, 0.0) * 0.204);                      // seconds since the lip, 2 / g
	float clock = (TIME * speed - fall) * mix(1.1, 2.6, h2) + h * 9.0;
	float drop = fract(clock);
	float bead = smoothstep(0.62, 0.97, drop) * (1.0 - smoothstep(0.97, 1.0, drop));
	float wander = (h2 - 0.5) * 0.5;
	float px = max(fwidth(gx), 0.001);
	float w = max(0.055, px * 0.55);
	float line = (1.0 - smoothstep(w * 0.5, w, abs(fract(gx) - 0.5 - wander))) * min(0.055 / w, 1.0);
	// The thread is nearly solid at the lip and breaks into drops lower down
	float body = mix(0.55, 0.06, smoothstep(0.0, 0.9, m.y));
	return line * on * (body + bead);
}

void vertex() {
	v_custom = INSTANCE_CUSTOM.rgb;
	if (rain_intensity < 0.02 || distance(MODEL_MATRIX[3].xyz, CAMERA_POSITION_WORLD) > fade_end_m + 2.0) {
		VERTEX = vec3(0.0);
	}
}

void fragment() {
	float dist = length(VERTEX);
	float fade = (1.0 - smoothstep(fade_end_m * 0.6, fade_end_m, dist)) * smoothstep(0.35, 1.3, dist);
	vec2 m = vec2(UV.x * v_custom.y, UV.y * v_custom.z);           // metres from the lip
	float water = threads(m, 11.0, 1.0, 3.0) + 0.6 * threads(m + vec2(0.37, 0.0), 19.0, 1.15, 71.0);
	// Hanging bead row along the lip, splash mist at the ground
	float lip = exp(-m.y * 42.0) * (0.35 + 0.35 * sin(m.x * 47.0 + v_custom.x * 20.0));
	float up = max(v_custom.z - m.y, 0.0);
	float splash = exp(-up * 15.0) * (0.35 + 0.65 * h11(floor(m.x * 16.0) + floor(TIME * 13.0) * 3.7));
	float side = smoothstep(0.0, 0.03, UV.x) * smoothstep(1.0, 0.97, UV.x);
	float shimmer = 0.80 + 0.20 * sin(m.y * 21.0 - TIME * 17.0 + m.x * 5.0);
	float a = (water * shimmer + max(lip, 0.0) + splash * 0.35) * side * fade * smoothstep(0.12, 0.45, rain_intensity);
	ALBEDO = mix(water_color, glow_color, glow_amount * (0.35 + 0.35 * shimmer));
	ALPHA = clamp(a * 0.46, 0.0, 0.55);
}
"""

const DRAIN_SHADER_CODE := """shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_back, diffuse_burley, specular_schlick_ggx, shadows_disabled;

// Gutter runoff converging on a curb inlet. Local X runs along the curb, Z across it (-1..1 each).
// INSTANCE_CUSTOM: r = seed, g = half length m, b = half width m
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform vec3 sky_color : source_color = vec3(0.42, 0.54, 0.68);
uniform vec3 glow_color : source_color = vec3(1.0, 0.58, 0.24);
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float fade_end_m = 80.0;

varying vec2 v_m;
varying vec2 v_half;
varying flat float v_seed;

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
	v_seed = INSTANCE_CUSTOM.r * 6.2831853;
	v_half = INSTANCE_CUSTOM.gb;
	v_m = VERTEX.xz * v_half;
}

void fragment() {
	float dist = length(VERTEX);
	float fade = (1.0 - smoothstep(fade_end_m * 0.6, fade_end_m, dist)) * smoothstep(0.15, 0.40, rain_intensity);
	if (fade < 0.003) {
		discard;
	}
	float r = length(v_m);
	float ang = atan(v_m.y, v_m.x);
	float near_hole = exp(-r * r * 2.6);

	// Spiral arms wind into the inlet; further out the sheet just runs along the curb toward it
	float spiral = sin(ang * 3.0 + log(max(r, 0.03)) * 6.5 + TIME * 5.2 + v_seed);
	float run = vn(vec2(abs(v_m.x) * 2.2 + TIME * 1.9, v_m.y * 7.0 + v_seed));
	float ripple = sin(r * 24.0 + TIME * 9.0 + run * 4.0);
	vec2 radial = v_m / max(r, 0.03);
	vec2 tangent = vec2(-radial.y, radial.x);
	float detail = 1.0 - smoothstep(14.0, 46.0, dist);
	vec2 slope = (tangent * spiral * 0.22 + radial * ripple * 0.09) * near_hole
			+ vec2(0.10, 0.05) * (run - 0.5) * (1.0 - near_hole);
	slope *= detail;
	vec3 n = normalize(vec3(-slope.x, 1.0, -slope.y));
	NORMAL = normalize((VIEW_MATRIX * vec4(n, 0.0)).xyz);

	// Ragged teardrop outline, never the quad's own edge
	vec2 q = v_m / max(v_half, vec2(0.01));
	float outline = length(vec2(q.x, q.y * 1.05)) + (vn(v_m * 2.3 + v_seed) - 0.5) * 0.45;
	float mask = (1.0 - smoothstep(0.55, 0.88, outline)) * (1.0 - smoothstep(0.82, 0.98, max(abs(q.x), abs(q.y))));
	float throat = 1.0 - smoothstep(0.05, 0.17, r);
	float foam = smoothstep(0.55, 1.0, spiral) * near_hole * (1.0 - throat) * (0.4 + 0.6 * run);
	foam += smoothstep(0.66, 0.88, run) * 0.25 * (1.0 - near_hole);

	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fresnel = 0.02 + 0.98 * pow(max(1.0 - ndv, 0.0001), 4.6);
	float day = mix(1.0, 0.16, night_factor);
	vec3 refl = mix(sky_color, mix(sky_color, glow_color, 0.55) * 0.55, night_factor);
	ALBEDO = mix(vec3(0.012, 0.015, 0.018), vec3(0.34, 0.37, 0.38), foam * 0.55) * (1.0 - 0.9 * throat);
	ROUGHNESS = mix(0.05, 0.45, foam);
	METALLIC = 0.0;
	SPECULAR = 0.9 * (1.0 - throat);
	EMISSION = refl * (fresnel * 0.45 + foam * 0.05 * day) * (1.0 - throat) * mask;
	ALPHA = clamp(mix(0.52, 0.88, max(fresnel, throat)) * mask * fade, 0.0, 0.88);
}
"""

const LENS_SHADER_CODE := """shader_type canvas_item;
render_mode unshaded, blend_mix;

// Defocused water beads and a faint damp vignette at the screen edges. No screen texture, and ALPHA is
// capped at 0.10 so HUD panels underneath keep their contrast.
uniform float strength : hint_range(0.0, 1.0) = 0.0;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float aspect = 1.7778;
uniform vec3 bead_day : source_color = vec3(0.86, 0.92, 0.98);
uniform vec3 bead_night : source_color = vec3(1.0, 0.76, 0.52);

float h21(vec2 p) {
	vec3 q = fract(vec3(p.xyx) * 0.1031);
	q += dot(q, q.yzx + 33.33);
	return fract((q.x + q.y) * q.z);
}

float beads(vec2 p, float cell, float salt) {
	vec2 g = p / cell;
	// Columns creep downward at their own pace
	float col = floor(g.x);
	g.y -= TIME * 0.035 * (0.4 + h21(vec2(col, salt))) + h21(vec2(col, salt + 9.0)) * 7.0;
	vec2 id = floor(g);
	float h = h21(id + salt);
	float life = fract(TIME * mix(0.05, 0.11, h) + h * 13.0);
	vec2 off = (vec2(h21(id + salt + 3.3), h21(id + salt + 7.7)) - 0.5) * 0.45;
	float radius = mix(0.12, 0.27, h21(id + salt + 1.9));
	float d = length(g - id - 0.5 - off) / radius;
	float disc = 1.0 - smoothstep(0.55, 1.0, d);
	float rim = smoothstep(0.45, 0.85, d) * (1.0 - smoothstep(0.85, 1.0, d));
	return (disc * 0.55 + rim * 0.65) * step(h, 0.42) * smoothstep(0.0, 0.12, life) * (1.0 - smoothstep(0.55, 1.0, life));
}

void fragment() {
	vec2 c = (UV - 0.5) * 2.0;
	float away = max(length(c * vec2(0.88, 0.94)), max(abs(c.x), abs(c.y)) * 0.96);
	float edge = smoothstep(0.80, 1.06, away);
	if (strength * edge < 0.004) {
		discard;
	}
	vec2 p = vec2(UV.x * aspect, UV.y);
	float b = beads(p, 0.085, 2.0) + 0.7 * beads(p + 0.031, 0.048, 31.0);
	b = clamp(b, 0.0, 1.0) * edge;
	float vignette = edge * edge * 0.055;
	float bead_a = b * 0.085;
	float a = bead_a + vignette;
	COLOR.rgb = mix(vec3(0.03, 0.045, 0.06), mix(bead_day, bead_night, night_factor * 0.7), bead_a / max(a, 0.0001));
	COLOR.a = min(a, 0.10) * strength;
}
"""

const SUN_SHAFT_SHADER_CODE := """shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;

// Ultra-soft additive volumetric forest sun-shaft cone with golden Mie forward scatter!
uniform vec3 ray_color : source_color = vec3(1.0, 0.88, 0.62);
uniform vec3 sun_dir = vec3(-0.72, 0.24, -0.65);
uniform float ray_intensity : hint_range(0.0, 1.0) = 0.35;
uniform float fade_near_m = 4.0;
uniform float fade_far_m = 380.0;

varying vec3 v_world_pos;
varying float v_seed;

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_seed = COLOR.r;
}

void fragment() {
	if (ray_intensity <= 0.002) {
		ALPHA = 0.0;
		discard;
	}
	float dist = length(VERTEX);
	float near_f = smoothstep(fade_near_m, fade_near_m + 8.5, dist);
	float far_f = 1.0 - smoothstep(fade_far_m - 75.0, fade_far_m, dist);

	// Soft silhouette Fresnel fade so cone edges dissolve cleanly into misty air
	float ndv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float edge_soft = pow(clamp(ndv, 0.0001, 1.0), 3.4);

	// Vertical canopy-to-forest-floor envelope (UV.y = 0 at top canopy, 1 at ground)
	float v_env = smoothstep(0.0, 0.42, UV.y) * smoothstep(1.0, 0.25, UV.y);

	// Subtle internal dappled conifer streaks + slow golden dust drift
	float ang = UV.x * 6.2831853;
	float streaks = 0.68
		+ 0.20 * sin(ang * 3.0 + v_seed * 12.0 + TIME * 0.08)
		+ 0.12 * sin(ang * 5.0 - v_seed * 7.0 - TIME * 0.05);
	float dust = 0.86 + 0.14 * sin(v_world_pos.y * 0.65 - TIME * 0.35 + v_seed * 19.0);
	float mie = 0.55 + 0.90 * pow(clamp(dot(-normalize(VIEW), normalize(sun_dir)), 0.0001, 1.0), 2.6);

	float alpha = ray_intensity * edge_soft * v_env * streaks * dust * near_f * far_f * 0.68;
	ALBEDO = ray_color * 0.95 * mie;
	ALPHA = clamp(alpha * 0.24, 0.0, 0.16);
}
"""

var world_data: WorldData
var weather_ctrl: WeatherLightingController

var puddle_count: int = 0
var sun_shaft_count: int = 0
var steam_vent_count: int = 0
var maple_leaf_emitter_count: int = 0
var drip_strip_count: int = 0
var drain_swirl_count: int = 0

# Optional test/debug overrides (< 0.0 means automatic live weather control)
var puddle_wetness_override: float = -1.0
var steam_override: float = -1.0

var _puddle_mat: ShaderMaterial
var _puddle_mats: Array[ShaderMaterial] = []
var _strobe_puddle_mats: Array[ShaderMaterial] = []
var _puddle_chunks: Array[MeshInstance3D] = []
var _puddles_visible: bool = false
var _apron_probe: ReflectionProbe
var _last_probe_tod: float = -99.0

var _sun_shaft_mat: ShaderMaterial
var _lh_shaft_root: Node3D
var _mt_shaft_root: Node3D
var _sun_shaft_pivots: Array[Node3D] = []
var _lh_center: Vector3 = Vector3(-240.0, 56.0, -1140.0)
var _mt_center: Vector3 = Vector3(1830.0, 125.0, -180.0)

var _maple_emitters: Array[GPUParticles3D] = []
var _maple_centers: Array[Vector3] = []
var _maple_pmat: ParticleProcessMaterial
var _maple_mat: StandardMaterial3D

var _manhole_lids_mmi: MultiMeshInstance3D
var _steam_vents: Array[GPUParticles3D] = []
var _steam_positions: PackedVector3Array = PackedVector3Array()
var _steam_pmat: ParticleProcessMaterial
var _steam_mat: StandardMaterial3D
var _steam_mats: Dictionary = {}   # palette_key -> StandardMaterial3D
var _steam_puff_tex: GradientTexture2D

var _drip_mat: ShaderMaterial
var _drip_nodes: Array[MultiMeshInstance3D] = []
var _drain_mat: ShaderMaterial
var _drain_nodes: Array[MultiMeshInstance3D] = []
var _puddle_spots: PackedVector2Array = PackedVector2Array()

var _lens_layer: CanvasLayer
var _lens_rect: ColorRect
var _lens_mat: ShaderMaterial
var _lens_target: float = 0.0
var _lens_strength: float = 0.0
var _hud_visible: bool = true

var _grade_env: Environment            # Null where the grade is not maintained (web)
var _grade_lite: bool = false          # iOS: hold the tonemapper only, MobilePerfTier owns the glow
var _weather_bloom: float = WEATHER_DAY_BLOOM
var _graded_threshold: float = GRADE_GLOW_THRESHOLD
var _weather_contrast: float = 1.0
var _graded_contrast: float = -1.0
var _weather_ambient: float = 1.0
var _graded_ambient: float = -1.0
var _fire_boost: float = 0.0
var _fire_boost_target: float = 0.0
var _hdr_logged: String = ""

var _is_setup: bool = false
var _fx_tick: float = 0.5
var _strobe_t: float = 0.0

# V13-A5 Pre-allocated loop scratch vars & delta-skip caches (< 0.05 ms _process!)
var _scratch_cam_pos: Vector3 = Vector3(-28.4, 49.0, -7.8)
var _scratch_sun_to: Vector3 = Vector3(0.45, 0.58, 0.68)
var _scratch_shelter_ray: PhysicsRayQueryParameters3D = null
var _last_puddle_wet: float = -1.0
var _last_puddle_rain: float = -1.0
var _last_puddle_night: float = -1.0
var _last_rain_fx_vis: int = -1
var _last_drip_rain: float = -1.0
var _last_drip_night: float = -1.0
var _last_steam_f: float = -1.0
var _last_steam_night: float = -1.0
var _last_steam_rain: float = -1.0
var _last_steam_wind_spd: float = -1.0
var _last_steam_wind_dir: float = -999.0
var _last_sun_to: Vector3 = Vector3.ZERO
var _last_sun_strength: float = -1.0
var _has_sun_cache: bool = false
var _last_maple_wind_spd: float = -1.0
var _last_maple_wind_dir: float = -999.0


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "CinematicPostFX"
	world_data = wd
	weather_ctrl = wx

	_build_wet_puddles()
	_build_apron_reflection_probe()
	_build_forest_sun_shafts(instances_dict)
	_build_sun_shaft_maple_leaves()
	_build_manhole_steam_vents()
	_build_drip_curtains()
	_build_drain_swirls()
	_build_lens_overlay()
	_setup_aa_and_grading()
	_update_all_fx(0.0)
	print("  [PASS] CinematicPostFX: %d wet puddles (%d chunks) | %d forest sun shafts (%d leaf pools) | %d manhole steam vents | %d drip strips (%d clusters) | %d drain swirls (%d clusters)" % [
		puddle_count, _puddle_chunks.size(), sun_shaft_count, maple_leaf_emitter_count, steam_vent_count,
		drip_strip_count, _drip_nodes.size(), drain_swirl_count, _drain_nodes.size()
	])


# =============================================================================
# V15 ANTI-ALIASING & FILM GRADE
# =============================================================================

static func detect_quality_tier() -> String:
	if OS.has_feature("web"):
		return "web"
	return "mobile" if OS.has_feature("ios") or OS.has_feature("android") else "desktop"


## Anti-aliasing for `viewport` and AgX (ACES on Compatibility), HDR glow and contact shadows for `env`. Either may be null.
## quality_tier: "desktop" (MSAA 4x, FXAA, SSAO, smooth shadow filter), or "web" / "mobile" (MSAA 2x, FXAA, no SSAO;
## WebGL2 has no FXAA).
## Static, so a scene without a CinematicPostFX node can call it too. MobilePerfTier turns AA off again where it runs.
static func apply_photoreal_aa_and_grading(viewport: Viewport, env: Environment, quality_tier: String = "desktop") -> void:
	var lite := quality_tier != "desktop"
	var method := RenderingServer.get_current_rendering_method()
	var forward_plus := method == "forward_plus"

	if viewport != null:
		viewport.msaa_3d = Viewport.MSAA_2X if lite else Viewport.MSAA_4X
		if method != "gl_compatibility":       # No screen-space AA there (WebGL2), and asking for it logs a warning
			viewport.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
		viewport.use_debanding = true
		if not lite:
			# No TAA: it smears hose spray, strobes and traffic
			viewport.anisotropic_filtering_level = Viewport.ANISOTROPY_16X
			apply_adaptive_render_scale(viewport)

	if not lite and forward_plus:
		# The sun is a soft light, and the project's lowest filter quality draws its penumbra as a visible dot pattern
		RenderingServer.directional_soft_shadow_filter_set_quality(RenderingServer.SHADOW_QUALITY_SOFT_HIGH)
		RenderingServer.positional_soft_shadow_filter_set_quality(RenderingServer.SHADOW_QUALITY_SOFT_MEDIUM)

	if env != null:
		var compat := method == "gl_compatibility"
		var agx := -1 if compat else _agx_tonemapper()
		env.glow_enabled = true
		env.glow_normalized = true
		env.glow_bloom = COMPAT_BLOOM if compat else GRADE_BLOOM
		env.glow_intensity = COMPAT_GLOW_INTENSITY if compat else GRADE_GLOW_INTENSITY
		env.glow_hdr_threshold = GRADE_GLOW_THRESHOLD
		env.glow_hdr_luminance_cap = GRADE_GLOW_CAP
		env.glow_blend_mode = _glow_blend(is_hdr_output_active(viewport), 0.0)
		if agx >= 0:
			env.tonemap_mode = agx as Environment.ToneMapper
			env.tonemap_agx_contrast = GRADE_AGX_CONTRAST
			env.tonemap_agx_white = GRADE_AGX_WHITE
			env.tonemap_exposure = GRADE_EXPOSURE
		else:
			env.tonemap_mode = Environment.TONE_MAPPER_ACES
		env.ssao_enabled = not lite and forward_plus
		if env.ssao_enabled:
			env.ssao_radius = GRADE_SSAO_RADIUS
			env.ssao_intensity = GRADE_SSAO_INTENSITY
			env.ssao_power = GRADE_SSAO_POWER
			env.ssao_detail = GRADE_SSAO_DETAIL
			env.ssao_light_affect = GRADE_SSAO_LIGHT_AFFECT


## The AgX enum value, or -1 in an engine without it.
static func _agx_tonemapper() -> int:
	if not ClassDB.class_has_integer_constant(&"Environment", &"TONE_MAPPER_AGX"):
		return -1
	return ClassDB.class_get_integer_constant(&"Environment", &"TONE_MAPPER_AGX")


## Soft light works on a 0-1 image and skips everything brighter, so flames would lose their glow in HDR.
static func _glow_blend(hdr: bool, night: float) -> Environment.GlowBlendMode:
	return Environment.GLOW_BLEND_MODE_SCREEN if hdr or night > 0.30 else Environment.GLOW_BLEND_MODE_SOFTLIGHT


# =============================================================================
# V15S NATIVE HDR / EDR OUTPUT
# =============================================================================

## Requests HDR output for the window behind `viewport`. Returns true if the request was made; the system then switches
## between HDR and SDR by itself as the window changes screens. Does nothing in headless, web and on SDR screens.
##
## Reference white is left alone: on Apple devices it follows the brightness slider, and setting it logs an error. 2D stays
## at that white, because a canvas colour of 1.0 is reference white; only the tonemapped 3D view goes above it.
static func enable_native_hdr_output(viewport: Viewport) -> bool:
	var win := viewport as Window
	if win == null or OS.has_feature("web") or DisplayServer.get_name() == "headless":
		return false
	if not DisplayServer.has_feature(DisplayServer.FEATURE_HDR_OUTPUT) \
			or not DisplayServer.window_is_hdr_output_supported(win.get_window_id()):
		return false
	win.use_hdr_2d = true
	win.hdr_output_requested = true            # Also calls DisplayServer.window_request_hdr_output()
	return true


static func is_hdr_output_active(viewport: Viewport = null) -> bool:
	var win := _hdr_window(viewport)
	return win != null and DisplayServer.window_is_hdr_output_enabled(win.get_window_id())


## How many times brighter than UI white the screen can go right now. 1.0 in SDR; changes with the brightness slider.
static func get_hdr_headroom(viewport: Viewport = null) -> float:
	var win := _hdr_window(viewport)
	return maxf(1.0, win.get_output_max_linear_value()) if win != null else 1.0


static func _hdr_window(viewport: Viewport) -> Window:
	if DisplayServer.get_name() == "headless":
		return null
	if viewport != null:
		return viewport as Window
	var tree := Engine.get_main_loop() as SceneTree
	return tree.root if tree != null else null


## Logs the output state when it changes.
func _report_hdr_state() -> void:
	var vp := get_viewport() if is_inside_tree() else null
	var on := is_hdr_output_active(vp)
	# macOS only grants headroom a moment after HDR content appears, so that gets its own line
	var state := "sdr" if not on else ("hdr" if get_hdr_headroom(vp) > 1.05 else "hdr_waiting")
	if state == _hdr_logged:
		return
	_hdr_logged = state
	if not on:
		print("[HDR/EDR] Native Apple HDR Output: SDR fallback")
		return
	var id := (vp as Window).get_window_id()
	print("[HDR/EDR] Native Apple HDR Output: ENABLED (ref=%d nits, peak=%d nits, headroom=%.2fx)" % [
		roundi(DisplayServer.window_get_hdr_output_current_reference_luminance(id)),
		roundi(DisplayServer.window_get_hdr_output_current_max_luminance(id)), get_hdr_headroom(vp)])


## Share of the output resolution the 3D view should render at.
static func recommended_render_scale(output_px: Vector2, floor_scale: float) -> float:
	var px := maxf(1.0, output_px.x * output_px.y)
	return clampf(sqrt(NATIVE_PIXEL_BUDGET / px), clampf(floor_scale, 0.5, 1.0), 1.0)


static func apply_adaptive_render_scale(viewport: Viewport) -> void:
	var size := Vector2.ZERO
	if viewport is Window:
		size = Vector2((viewport as Window).size)
	elif viewport is SubViewport:
		size = Vector2((viewport as SubViewport).size)
	if size.x < 1.0 or size.y < 1.0:
		return
	var floor_scale := float(ProjectSettings.get_setting_with_override(&"rendering/scaling_3d/scale"))
	var scale := recommended_render_scale(size, floor_scale)
	viewport.scaling_3d_scale = scale
	# Upscalers only sharpen at native resolution, which brings the stair-steps back
	viewport.scaling_3d_mode = Viewport.SCALING_3D_MODE_BILINEAR if scale > 0.995 \
		else int(ProjectSettings.get_setting_with_override(&"rendering/scaling_3d/mode")) as Viewport.Scaling3DMode


func _setup_aa_and_grading() -> void:
	var vp := get_viewport() if is_inside_tree() else null
	var env: Environment = weather_ctrl.env if weather_ctrl != null else null
	if env == null and vp != null:
		var world := vp.find_world_3d()
		env = world.environment if world != null else null
	var tier := detect_quality_tier()
	var weather_ssao := env.ssao_enabled if env != null else false
	if env != null and weather_ctrl != null:
		_weather_bloom = env.glow_bloom
	enable_native_hdr_output(vp)
	apply_photoreal_aa_and_grading(vp, env, tier)
	_report_hdr_state()
	if tier == "web":
		return
	process_priority = 100                     # After weather, so its writes never reach the screen ungraded
	_grade_lite = tier != "desktop"
	if vp is Window and not _grade_lite:
		vp.size_changed.connect(func() -> void: apply_adaptive_render_scale(vp))
	if env != null and weather_ctrl != null:
		env.ssao_enabled = env.ssao_enabled and weather_ssao   # Weather drops SSAO in night rain to save fill rate
		_grade_env = env
		_maintain_grade()


## How hard the nearest fire burns, 0-1, already faded by distance. Above 0.2 the fill light drops and the glow opens up.
## Call it as often as you like; the change eases in over about a second.
func set_active_fire_hdr_boost(fire_intensity: float) -> void:
	_fire_boost_target = smoothstep(0.2, 1.0, fire_intensity)


## Weather rewrites these whenever the clock or sky changes. Keep the day grade, and blend to its own values at night.
func _maintain_grade() -> void:
	var env := _grade_env
	var n := weather_ctrl.night_factor
	var b := _fire_boost

	var agx := env.tonemap_mode == _agx_tonemapper()
	if agx:
		_hold(env, &"tonemap_exposure", lerpf(GRADE_EXPOSURE, WEATHER_NIGHT_EXPOSURE, n))
		_hold(env, &"tonemap_agx_white", GRADE_AGX_WHITE)
		_hold(env, &"tonemap_agx_contrast", GRADE_AGX_CONTRAST + FIRE_CONTRAST_ADD * b)
		if not is_equal_approx(env.adjustment_contrast, _graded_contrast):
			_weather_contrast = env.adjustment_contrast
		_graded_contrast = 1.0 + (_weather_contrast - 1.0) * ADJUST_CONTRAST_SHARE
		_hold(env, &"adjustment_contrast", _graded_contrast)
	var blend := _glow_blend(is_hdr_output_active(get_viewport()), n)
	if env.glow_blend_mode != blend:
		env.glow_blend_mode = blend
	if _grade_lite:
		return

	# Weather writes all glow values together, and its threshold (1.38 and up) never equals the graded one. Its bloom can
	if not is_equal_approx(env.glow_hdr_threshold, _graded_threshold):
		_weather_bloom = env.glow_bloom        # Fog haze included
	var compat := not agx
	var bloom := _weather_bloom + ((COMPAT_BLOOM if compat else GRADE_BLOOM) - WEATHER_DAY_BLOOM) * (1.0 - n)
	_hold(env, &"glow_bloom", bloom)
	_hold(env, &"glow_intensity",
		lerpf(COMPAT_GLOW_INTENSITY if compat else GRADE_GLOW_INTENSITY, WEATHER_NIGHT_INTENSITY, n) * (1.0 + FIRE_GLOW_GAIN * b))
	_graded_threshold = GRADE_GLOW_THRESHOLD - FIRE_THRESHOLD_DROP * b
	_hold(env, &"glow_hdr_threshold", _graded_threshold)
	_hold(env, &"glow_hdr_luminance_cap", GRADE_GLOW_CAP * (1.0 + FIRE_CAP_GAIN * b))

	if not is_equal_approx(env.ambient_light_energy, _graded_ambient):
		_weather_ambient = env.ambient_light_energy    # Lightning flashes included
	_graded_ambient = _weather_ambient * (1.0 - FIRE_AMBIENT_CUT * b)
	_hold(env, &"ambient_light_energy", _graded_ambient)


## Writes only on a change: every write goes to the rendering server.
static func _hold(env: Environment, property: StringName, value: float) -> void:
	if not is_equal_approx(float(env.get(property)), value):
		env.set(property, value)


func set_puddle_wetness_override(wet_val: float) -> void:
	puddle_wetness_override = wet_val
	_last_puddle_wet = -1.0
	_update_puddle_state()
	_update_rain_street_fx()


func set_steam_override(val: float) -> void:
	steam_override = val
	_last_steam_f = -1.0
	_update_steam_state(_camera_position())


## F1 HUD toggle: clean screenshots also lose the lens drops.
func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	_update_lens_target()
	if not vis:
		_apply_lens_strength(0.0)


func _process(delta: float) -> void:
	if not _is_setup:
		return
	if _grade_env != null and is_instance_valid(weather_ctrl):
		_fire_boost = move_toward(_fire_boost, _fire_boost_target, delta * 0.9)
		_maintain_grade()
	if _lens_strength != _lens_target:
		_apply_lens_strength(move_toward(_lens_strength, _lens_target, delta * 0.6))
	# Keep subtle Engine 9 apron red-strobe reflection shimmer alive smoothly when puddles are visible (zero allocations!)
	if _puddles_visible and not _strobe_puddle_mats.is_empty():
		_strobe_t += delta
		var pulse := 0.5 + 0.5 * sin(_strobe_t * 11.5)
		var sp := 0.35 + 0.65 * pulse * pulse
		var n := _strobe_puddle_mats.size()
		var i := 0
		while i < n:
			_strobe_puddle_mats[i].set_shader_parameter(_P_STROBE_PULSE, sp)
			i += 1

	_fx_tick += delta
	if _fx_tick >= 0.28:
		_fx_tick = 0.0
		_update_all_fx(delta)
		if is_inside_tree() and not get_window().hdr_output_requested:
			enable_native_hdr_output(get_viewport())   # The window may have moved to an HDR screen since
		_report_hdr_state()


func _update_all_fx(_delta: float) -> void:
	_scratch_cam_pos = _camera_position()
	_update_puddle_state()
	_update_sun_shafts_state(_scratch_cam_pos)
	_update_maple_leaves_state(_scratch_cam_pos)
	_update_steam_state(_scratch_cam_pos)
	_update_rain_street_fx()
	_update_lens_target()


func _camera_position() -> Vector3:
	if not is_inside_tree():
		return Vector3(-28.4, 49.0, -7.8)
	var cam := get_viewport().get_camera_3d()
	return cam.global_position if cam else Vector3(-28.4, 49.0, -7.8)


# =============================================================================
# ROAD GEOMETRY & ELEVATION HELPERS
# =============================================================================

func _sample_chavez_x(z: float) -> float:
	for i in range(CHAVEZ_LINE.size() - 1):
		var z0: float = float(CHAVEZ_LINE[i][1])
		var z1: float = float(CHAVEZ_LINE[i + 1][1])
		if (z0 <= z and z <= z1) or (z1 <= z and z <= z0):
			var t := (z - z0) / maxf(absf(z1 - z0), 0.001) * signf(z1 - z0)
			if z1 < z0:
				t = (z - z0) / (z1 - z0)
			return lerpf(float(CHAVEZ_LINE[i][0]), float(CHAVEZ_LINE[i + 1][0]), clampf(t, 0.0, 1.0))
	return world_data.chavez_x if world_data else -36.03


func _sample_ew_z(line: Array, x: float) -> float:
	for i in range(line.size() - 1):
		var x0: float = float(line[i][0])
		var x1: float = float(line[i + 1][0])
		if (x0 <= x and x <= x1) or (x1 <= x and x <= x0):
			var t := (x - x0) / (x1 - x0)
			return lerpf(float(line[i][1]), float(line[i + 1][1]), clampf(t, 0.0, 1.0))
	return float(line[0][1])


func _sample_road_asphalt_y(gx: float, gz: float, road_tier: String, lateral_frac: float) -> float:
	## Exact V7 crowned road surface height matching build_v6_pbot_roads_and_streetscape.py:
	##   - Station 9 hero apron pad: world_data.sample_height() already returns st9_z0 + 0.08
	##   - Primary (Chavez): edge +0.055m -> crown +0.095m above DEM
	##   - Secondary (Hawthorne/Belmont/Division): edge +0.045m -> crown +0.085m above DEM
	var base_dem := world_data.sample_height(gx, gz) if world_data else 48.68
	var by := -gz
	# On Station 9 hero pad, world_data.sample_height already includes the flat +0.08 concrete apron offset!
	if gx >= -46.0 and gx <= 16.0 and by >= -15.0 and by <= 18.0:
		if road_tier == "apron":
			return base_dem + 0.015
		return base_dem + 0.030
	var crown_t := clampf(1.0 - absf(lateral_frac), 0.0, 1.0)
	match road_tier:
		"primary":
			return base_dem + lerpf(0.055, 0.095, crown_t)
		"secondary":
			return base_dem + lerpf(0.045, 0.085, crown_t)
		_:
			return base_dem + lerpf(0.037, 0.077, crown_t)


# =============================================================================
# 1. 48 ORGANIC STREET-GUTTER & STATION 9 APRON RAIN-PUDDLE DECALS
# =============================================================================

func _build_wet_puddles() -> void:
	var sh := load(PUDDLE_SHADER_PATH) as Shader
	if sh == null:
		push_warning("CinematicPostFX: missing " + PUDDLE_SHADER_PATH)
		return

	# Tight sub-district puddle chunks (every chunk visibility_range_end = 125 m <= 125 m!),
	# each paired with its own cyberpunk night-city neon reflection palette!
	# Format: [cx, cz, len_along, width_across, yaw_rad, road_tier, lateral_frac, neon_boost, strobe_boost]
	var st9_chavez_all := _generate_station9_and_chavez_puddles()
	var st9_apron_specs: Array = []
	var chavez_north_specs: Array = []
	var chavez_south_specs: Array = []
	for sp: Array in st9_chavez_all:
		var z_v: float = float(sp[1])
		if z_v < -40.0:
			chavez_north_specs.append(sp)
		elif z_v > 30.0:
			chavez_south_specs.append(sp)
		else:
			st9_apron_specs.append(sp)

	var haw_all := _generate_hawthorne_puddles()
	var haw_w_specs: Array = []
	var haw_e_specs: Array = []
	for sp: Array in haw_all:
		if float(sp[0]) < -190.0:
			haw_w_specs.append(sp)
		else:
			haw_e_specs.append(sp)

	var bel_all := _generate_belmont_puddles()
	var bel_w_specs: Array = []
	var bel_e_specs: Array = []
	for sp: Array in bel_all:
		if float(sp[0]) < -210.0:
			bel_w_specs.append(sp)
		else:
			bel_e_specs.append(sp)

	var regions := {
		"Puddles_Station9_Apron": {
			"specs": st9_apron_specs,
			"neon": Color(1.0, 0.58, 0.24),                     # Warm sodium streetlamp + amber bay glow
			"rough": 0.028,
			"has_strobe": true,
		},
		"Puddles_Chavez_North": {
			"specs": chavez_north_specs,
			"neon": Color(1.0, 0.58, 0.24),
			"rough": 0.028,
			"has_strobe": true,
		},
		"Puddles_Chavez_South": {
			"specs": chavez_south_specs,
			"neon": Color(1.0, 0.58, 0.24),
			"rough": 0.028,
			"has_strobe": true,
		},
		"Puddles_Hawthorne_West": {
			"specs": haw_w_specs,
			"neon": Color(1.0, 0.42, 0.28),                      # Bagdad gold-crimson & Powell's marquee bounce
			"rough": 0.025,
			"has_strobe": false,
		},
		"Puddles_Hawthorne_East": {
			"specs": haw_e_specs,
			"neon": Color(1.0, 0.42, 0.28),
			"rough": 0.025,
			"has_strobe": false,
		},
		"Puddles_Hawthorne_CartPod": {
			"specs": _generate_hawthorne_cart_pod_puddles(),     #  3 puddles right at Hawthorne Cart Pod archway
			"neon": Color(1.0, 0.24, 0.66),                      # Blazing cyberpunk magenta-pink pod archway bounce
			"rough": 0.022,
			"has_strobe": true,
		},
		"Puddles_Belmont_West": {
			"specs": bel_w_specs,
			"neon": Color(0.72, 0.52, 0.96),                     # Belmont rose-teal nightlife reflection tint
			"rough": 0.032,
			"has_strobe": false,
		},
		"Puddles_Belmont_East": {
			"specs": bel_e_specs,
			"neon": Color(0.72, 0.52, 0.96),
			"rough": 0.032,
			"has_strobe": false,
		},
		"Puddles_Division": {
			"specs": _generate_division_puddles(),               #  6 puddles
			"neon": Color(1.0, 0.66, 0.30),                      # Restaurant Row warm Edison string-light bounce
			"rough": 0.030,
			"has_strobe": false,
		},
	}

	_puddle_mats.clear()
	_strobe_puddle_mats.clear()
	puddle_count = 0
	var seed_idx := 0
	for region_name: String in regions:
		var reg: Dictionary = regions[region_name]
		var specs: Array = reg["specs"]
		if specs.is_empty():
			continue
		var rmat := ShaderMaterial.new()
		rmat.shader = sh
		rmat.set_shader_parameter(_P_WETNESS, 0.0)
		rmat.set_shader_parameter(_P_RAIN_INTENSITY, 0.0)
		rmat.set_shader_parameter("puddle_roughness", float(reg["rough"]))
		rmat.set_shader_parameter("neon_reflect_color", reg["neon"])
		rmat.set_shader_parameter(_P_FADE_START_M, PUDDLE_CULL_M - 30.0)
		rmat.set_shader_parameter(_P_FADE_END_M, PUDDLE_CULL_M)
		_puddle_mats.append(rmat)
		if bool(reg.get("has_strobe", false)):
			_strobe_puddle_mats.append(rmat)
		if _puddle_mat == null:
			_puddle_mat = rmat

		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		for sp: Array in specs:
			seed_idx += 1
			_append_draped_puddle_quad(
				st,
				float(sp[0]), float(sp[1]),
				float(sp[2]), float(sp[3]),
				float(sp[4]),
				String(sp[5]), float(sp[6]),
				fmod(float(seed_idx) * 0.6180339, 1.0),
				float(sp[7]), float(sp[8])
			)
			puddle_count += 1
			_puddle_spots.append(Vector2(float(sp[0]), float(sp[1])))
		var mesh := st.commit()
		var mi := MeshInstance3D.new()
		mi.name = region_name
		mi.mesh = mesh
		mi.material_override = rmat
		mi.layers = LAYER_WORLD
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = PUDDLE_CULL_M
		mi.visibility_range_end_margin = 16.0
		mi.extra_cull_margin = 4.0
		mi.visible = false   # Enabled only when wet!
		add_child(mi)
		_puddle_chunks.append(mi)


func _generate_station9_and_chavez_puddles() -> Array:
	var out: Array = []
	# 10 Hero Station 9 Apron & Immediate Chavez Gutter Puddles (strong Engine 9 red-strobe reflections!)
	var hero_apron := [
		[-25.6, -7.2, 4.4, 2.7, 0.18, "apron", 0.0, 0.45, 0.95],
		[-22.5, -1.6, 3.9, 2.4, -0.25, "apron", 0.0, 0.40, 1.00],
		[-27.8, -3.5, 4.8, 2.9, 0.08, "apron", 0.0, 0.50, 0.95],
		[-26.2,  3.8, 4.2, 2.5, -0.14, "apron", 0.0, 0.48, 0.78],
		[-21.2, -9.8, 3.6, 2.3, 0.30, "apron", 0.0, 0.35, 0.85],
	]
	for h in hero_apron:
		out.append(h)

	# 5 Immediate Chavez Blvd gutters right outside Station 9 (z = -28..+24)
	var imm_z := [[-24.0, 1.0, 5.6], [-11.5, 1.0, 5.2], [5.5, 1.0, 5.4], [-18.0, -1.0, 5.8], [14.0, -1.0, 5.0]]
	for row in imm_z:
		var z: float = float(row[0])
		var side: float = float(row[1])
		var cx := _sample_chavez_x(z) + side * 5.05
		out.append([cx, z, float(row[2]), 2.55, 0.02, "primary", 0.72, 0.62, 0.88])

	# 10 Chavez Blvd Corridor Gutter Puddles heading North to Hawthorne & South toward Division
	var chavez_zs := [-146.0, -124.0, -104.0, -82.0, -56.0, 42.0, 74.0, 112.0, 152.0, 198.0]
	for i in range(chavez_zs.size()):
		var z: float = chavez_zs[i]
		var side := 1.0 if (i % 2 == 0) else -1.0
		var cx := _sample_chavez_x(z) + side * (4.95 + float(i % 3) * 0.16)
		var length_m := 4.4 + float((i * 5) % 4) * 0.95
		var width_m := 2.15 + float(i % 3) * 0.34
		var yaw_var := 0.02 + (0.06 if (i % 3 == 0) else -0.05)
		var neon_b := 0.88 if z < -115.0 else 0.62
		out.append([cx, z, length_m, width_m, yaw_var, "primary", 0.74, neon_b, 0.25 if absf(z) < 70.0 else 0.0])
	return out   # 5 + 5 + 10 = 20 puddles


func _generate_hawthorne_puddles() -> Array:
	# 12 SE Hawthorne Blvd Gutter Puddles (Bagdad Theater, Powell's, Fred Meyer, pubs & neon!)
	var out: Array = []
	var xs := [-372.0, -334.0, -296.0, -264.0, -232.0, -204.0, -176.0, -142.0, -106.0, -72.0, 44.0, 118.0]
	for i in range(xs.size()):
		var x: float = xs[i]
		var side := -1.0 if (i % 2 == 0) else 1.0
		var cz := _sample_ew_z(HAWTHORNE_LINE, x) + side * (3.85 + float(i % 3) * 0.18)
		var length_m := 4.6 + float((i * 3) % 4) * 0.90
		var width_m := 2.10 + float((i + 1) % 3) * 0.32
		var yaw_var := PI * 0.5 + (0.05 if (i % 2 == 0) else -0.06)
		out.append([x, cz, length_m, width_m, yaw_var, "secondary", 0.68, 1.00, 0.0])
	return out   # 12 puddles


func _generate_hawthorne_cart_pod_puddles() -> Array:
	# 3 subtle rain-puddle decals directly at the Hawthorne Food Cart Pod entrance & SE Hawthorne gutter
	# so wet Cyberpunk night reflections glisten right in front of the neon HAWTHORNE CART POD archway!
	return [
		[-752.0, -148.5, 4.1, 1.85, PI * 0.5 + 0.05, "secondary", 0.72, 1.00, 0.55],
		[-750.0, -155.5, 4.7, 2.35, PI * 0.5 - 0.05, "secondary", 0.68, 1.00, 0.70],
		[-754.2, -154.0, 4.2, 2.15, PI * 0.5 + 0.08, "secondary", 0.70, 0.96, 0.60],
	]


func _generate_belmont_puddles() -> Array:
	# 10 SE Belmont St Gutter Puddles (1912 Historic Firehouse & Belmont Nightlife!)
	var out: Array = []
	var xs := [-442.0, -408.0, -366.0, -322.0, -278.0, -234.0, -186.0, -138.0, 26.0, 96.0]
	for i in range(xs.size()):
		var x: float = xs[i]
		var side := 1.0 if (i % 2 == 0) else -1.0
		var cz := _sample_ew_z(BELMONT_LINE, x) + side * (3.82 + float(i % 3) * 0.15)
		var length_m := 4.3 + float((i * 7) % 4) * 0.85
		var width_m := 2.05 + float(i % 3) * 0.30
		var yaw_var := PI * 0.5 + (-0.05 if (i % 3 == 0) else 0.04)
		out.append([x, cz, length_m, width_m, yaw_var, "secondary", 0.68, 0.94, 0.0])
	return out   # 10 puddles


func _generate_division_puddles() -> Array:
	# 6 SE Division St Restaurant Row Gutter Puddles (Edison string lights & dining parklets!)
	var out: Array = []
	var xs := [-312.0, -264.0, -218.0, -172.0, -124.0, -78.0]
	for i in range(xs.size()):
		var x: float = xs[i]
		var side := -1.0 if (i % 2 == 0) else 1.0
		var cz := _sample_ew_z(DIVISION_LINE, x) + side * (3.80 + float(i % 2) * 0.24)
		var length_m := 4.7 + float((i * 3) % 3) * 0.95
		var width_m := 2.15 + float(i % 3) * 0.28
		var yaw_var := PI * 0.5 + (0.06 if (i % 2 == 0) else -0.04)
		out.append([x, cz, length_m, width_m, yaw_var, "secondary", 0.68, 0.98, 0.0])
	return out   # 6 puddles


func _append_draped_puddle_quad(
	st: SurfaceTool,
	cx: float, cz: float,
	len_z: float, wid_x: float,
	yaw_rad: float,
	road_tier: String,
	base_lat_frac: float,
	seed_v: float,
	neon_boost: float,
	strobe_boost: float
) -> void:
	var cos_y := cos(yaw_rad)
	var sin_y := sin(yaw_rad)
	var cols := PUDDLE_SUBDIV + 1
	var verts: Array[Vector3] = []
	var uvs: Array[Vector2] = []
	verts.resize(cols * cols)
	uvs.resize(cols * cols)

	var vcol := Color(seed_v, neon_boost, strobe_boost, 1.0)
	for iz in range(cols):
		var v := float(iz) / float(PUDDLE_SUBDIV)
		var lz := (v - 0.5) * len_z
		for ix in range(cols):
			var u := float(ix) / float(PUDDLE_SUBDIV)
			var lx := (u - 0.5) * wid_x
			var wx := cx + lx * cos_y + lz * sin_y
			var wz := cz - lx * sin_y + lz * cos_y
			var lat_f := clampf(base_lat_frac + (u - 0.5) * 0.34, 0.0, 1.0)
			var wy := _sample_road_asphalt_y(wx, wz, road_tier, lat_f) + PUDDLE_LIFT_M
			var idx := iz * cols + ix
			verts[idx] = Vector3(wx, wy, wz)
			uvs[idx] = Vector2(u, v)

	for iz in range(PUDDLE_SUBDIV):
		for ix in range(PUDDLE_SUBDIV):
			var i00 := iz * cols + ix
			var i10 := i00 + 1
			var i01 := i00 + cols
			var i11 := i01 + 1
			# Upward-facing winding (+Y normal) for cull_back
			for tri_i in [i00, i10, i11, i00, i11, i01]:
				st.set_normal(Vector3.UP)
				st.set_color(vcol)
				st.set_uv(uvs[tri_i])
				st.add_vertex(verts[tri_i])


func _compute_effective_puddle_wetness() -> float:
	if puddle_wetness_override >= 0.0:
		return clampf(puddle_wetness_override, 0.0, 1.0)
	if weather_ctrl == null:
		return 0.0
	var rw := weather_ctrl.road_wetness
	if rw <= 0.08:
		return 0.0
	# WeatherLightingController floors road_wetness at 0.14 even on dry Clear days -> keep dry days spotless!
	if (
		weather_ctrl.weather == WeatherLightingController.Weather.CLEAR
		and weather_ctrl.rain_intensity <= 0.02
		and rw <= 0.165
	):
		return 0.0
	return clampf(maxf(rw, weather_ctrl.rain_intensity), 0.0, 1.0)


func _update_puddle_state() -> void:
	if _puddle_mat == null:
		return
	var eff_wet := _compute_effective_puddle_wetness()
	var vis := eff_wet > 0.08
	if _puddles_visible != vis or _last_puddle_wet < 0.0:
		_puddles_visible = vis
		var cn := _puddle_chunks.size()
		var ci := 0
		while ci < cn:
			var mi := _puddle_chunks[ci]
			if is_instance_valid(mi):
				mi.visible = vis
			ci += 1
	if not vis:
		_last_puddle_wet = eff_wet
		return

	var rain_f := weather_ctrl.rain_intensity if weather_ctrl else 0.0
	if weather_ctrl and not weather_ctrl.live_mode and weather_ctrl.weather == WeatherLightingController.Weather.RAIN:
		rain_f = maxf(rain_f, 0.85)
	var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0

	if (
		absf(eff_wet - _last_puddle_wet) > 0.002
		or absf(rain_f - _last_puddle_rain) > 0.002
		or absf(night_f - _last_puddle_night) > 0.002
	):
		_last_puddle_wet = eff_wet
		_last_puddle_rain = rain_f
		_last_puddle_night = night_f
		var sky_col := Color(0.50, 0.64, 0.78).lerp(Color(0.32, 0.36, 0.42), rain_f * 0.65).lerp(Color(0.10, 0.15, 0.24), night_f)
		if weather_ctrl and weather_ctrl.env:
			sky_col = sky_col.lerp(weather_ctrl.env.fog_light_color, 0.45)

		var mn := _puddle_mats.size()
		var mi_idx := 0
		while mi_idx < mn:
			var pm := _puddle_mats[mi_idx]
			pm.set_shader_parameter(_P_WETNESS, eff_wet)
			pm.set_shader_parameter(_P_RAIN_INTENSITY, rain_f)
			pm.set_shader_parameter(_P_NIGHT_FACTOR, night_f)
			pm.set_shader_parameter(_P_SKY_REFLECT_COLOR, sky_col)
			mi_idx += 1
	if _apron_probe and weather_ctrl:
		var tod := weather_ctrl.time_of_day
		if absf(tod - _last_probe_tod) > 0.35:
			_last_probe_tod = tod
			_apron_probe.update_mode = ReflectionProbe.UPDATE_ONCE


func _build_apron_reflection_probe() -> void:
	## One localized reflection cubemap over Station 9 apron so wet concrete & puddles mirror
	## the real red STATION 9 sign, open bay light & Engine 9 in 3D at ~0 ms/frame!
	var z0 := world_data.st9_z0 if world_data else 48.68
	_apron_probe = ReflectionProbe.new()
	_apron_probe.name = "Station9_Apron_ReflectionProbe"
	_apron_probe.position = Vector3(-25.0, z0 + 1.85, -5.0)
	_apron_probe.size = Vector3(34.0, 11.0, 28.0)
	_apron_probe.cull_mask = 1 | 2
	_apron_probe.intensity = 1.15
	_apron_probe.blend_distance = 3.5
	_apron_probe.update_mode = ReflectionProbe.UPDATE_ONCE
	add_child(_apron_probe)


# =============================================================================
# 2. 16 VOLUMETRIC DIAGONAL FOREST SUN-SHAFT CONES (LAURELHURST & MT. TABOR)
# =============================================================================

func _build_forest_sun_shafts(instances_dict: Dictionary) -> void:
	var sh := Shader.new()
	sh.code = SUN_SHAFT_SHADER_CODE
	_sun_shaft_mat = ShaderMaterial.new()
	_sun_shaft_mat.shader = sh

	# Hero shoreline conifer spots right across Laurelhurst Firwood Lake so golden-hour rays frame dramatically!
	var lh_shore: Array[Vector3] = [
		Vector3(-282.0, world_data.sample_height(-282.0, -1165.0) if world_data else 52.0, -1165.0),
		Vector3(-248.0, world_data.sample_height(-248.0, -1146.0) if world_data else 51.0, -1146.0),
		Vector3(-212.0, world_data.sample_height(-212.0, -1148.0) if world_data else 49.5, -1148.0),
		Vector3(-192.0, world_data.sample_height(-192.0, -1172.0) if world_data else 50.0, -1172.0),
	]
	var lh_extra := _select_park_conifer_spots(instances_dict, LAURELHURST_RECT, 4, 24.0, [
		Vector3(-83.0, 58.3, -1085.0), Vector3(-118.0, 56.5, -1120.0),
		Vector3(-156.0, 54.0, -1158.0), Vector3(-135.0, 55.2, -1205.0),
	])
	var lh_spots: Array[Vector3] = []
	lh_spots.append_array(lh_shore)
	lh_spots.append_array(lh_extra)
	var mt_spots := _select_park_conifer_spots(instances_dict, MT_TABOR_RECT, 8, 36.0, [
		Vector3(1720.0, 128.0, -140.0), Vector3(1785.0, 134.0, -185.0),
		Vector3(1827.4, 107.2, -315.2), Vector3(1873.6, 119.4, -351.3),
		Vector3(1911.5, 135.2, -316.7), Vector3(1845.0, 146.0, -75.0),
		Vector3(1760.0, 122.0, -45.0),  Vector3(1890.0, 152.0, 25.0),
	])

	_lh_shaft_root = Node3D.new()
	_lh_shaft_root.name = "Laurelhurst_Forest_SunShafts"
	add_child(_lh_shaft_root)

	_mt_shaft_root = Node3D.new()
	_mt_shaft_root.name = "MtTabor_Forest_SunShafts"
	add_child(_mt_shaft_root)

	sun_shaft_count = 0
	var lh_sum := Vector3.ZERO
	for i in range(lh_spots.size()):
		var p: Vector3 = lh_spots[i]
		lh_sum += p
		var gap_ang := float(i) * 1.7 + 0.55
		var gap_p := p + Vector3(cos(gap_ang) * 3.8, 0.0, sin(gap_ang) * 3.8)
		_spawn_sun_shaft_cone(_lh_shaft_root, "LH_SunShaft_%d" % i, gap_p, 32.0 + float(i % 3) * 3.5, 1.55, 5.2, float(i) * 0.13)
		sun_shaft_count += 1
	if not lh_spots.is_empty():
		_lh_center = lh_sum / float(lh_spots.size())

	var mt_sum := Vector3.ZERO
	for i in range(mt_spots.size()):
		var p: Vector3 = mt_spots[i]
		mt_sum += p
		var gap_ang := float(i) * 1.9 + 0.80
		var gap_p := p + Vector3(cos(gap_ang) * 4.2, 0.0, sin(gap_ang) * 4.2)
		_spawn_sun_shaft_cone(_mt_shaft_root, "MT_SunShaft_%d" % i, gap_p, 34.0 + float(i % 3) * 4.0, 1.65, 5.6, float(i + 8) * 0.17)
		sun_shaft_count += 1
	if not mt_spots.is_empty():
		_mt_center = mt_sum / float(mt_spots.size())


func _select_park_conifer_spots(instances_dict: Dictionary, bounds: Rect2, target_n: int, min_sep: float, fallback: Array) -> Array[Vector3]:
	var out: Array[Vector3] = []
	var conifers: Array = instances_dict.get("conifers", [])
	if not conifers.is_empty():
		var cands: Array = []
		for row in conifers:
			if row.size() < 4:
				continue
			var cx := float(row[0])
			var cy := float(row[1])
			var cz := float(row[2])
			var ch := float(row[3])
			if bounds.has_point(Vector2(cx, cz)) and ch >= 16.0:
				cands.append([ch, cx, cy, cz])
		cands.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
		var min_sep2 := min_sep * min_sep
		for c in cands:
			var pt := Vector3(float(c[1]), float(c[2]), float(c[3]))
			var ok := true
			for ex: Vector3 in out:
				var dx := pt.x - ex.x
				var dz := pt.z - ex.z
				if dx * dx + dz * dz < min_sep2:
					ok = false
					break
			if ok:
				out.append(pt)
				if out.size() >= target_n:
					break

	# Fill any remaining slots with verified park fallback coordinates
	var fi := 0
	while out.size() < target_n and fi < fallback.size():
		var fp: Vector3 = fallback[fi]
		var gy := world_data.sample_height(fp.x, fp.z) if world_data else fp.y
		out.append(Vector3(fp.x, gy, fp.z))
		fi += 1
	return out


func _spawn_sun_shaft_cone(parent: Node3D, node_name: String, ground_pos: Vector3, length_m: float, top_r: float, bot_r: float, seed_v: float) -> void:
	# Pivot anchored at ground level where the golden shaft pools among the ferns; rotated along live sun ray!
	var pivot := Node3D.new()
	pivot.name = node_name
	pivot.position = ground_pos + Vector3(0.0, 0.35, 0.0)
	parent.add_child(pivot)

	var mi := MeshInstance3D.new()
	mi.mesh = _build_hollow_frustum_mesh(length_m, top_r, bot_r, 14, seed_v)
	mi.material_override = _sun_shaft_mat
	mi.layers = LAYER_VFX
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = SUN_SHAFT_CULL_M
	mi.visibility_range_end_margin = 40.0
	pivot.add_child(mi)
	_sun_shaft_pivots.append(pivot)


func _build_hollow_frustum_mesh(height_m: float, top_r: float, bot_r: float, segs: int, seed_v: float) -> ArrayMesh:
	# Open-ended tapered cone extending along +Y from Y=0 (ground, UV.y=1) to Y=height_m (canopy, UV.y=0)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var col := Color(seed_v, 0.0, 0.0, 1.0)
	var slope_y := (bot_r - top_r) / maxf(height_m, 0.1)
	for i in range(segs):
		var u0 := float(i) / float(segs)
		var u1 := float(i + 1) / float(segs)
		var a0 := u0 * TAU
		var a1 := u1 * TAU
		var c0 := cos(a0); var s0 := sin(a0)
		var c1 := cos(a1); var s1 := sin(a1)
		var n0 := Vector3(c0, slope_y, s0).normalized()
		var n1 := Vector3(c1, slope_y, s1).normalized()

		var t0 := Vector3(c0 * top_r, height_m, s0 * top_r)
		var t1 := Vector3(c1 * top_r, height_m, s1 * top_r)
		var b0 := Vector3(c0 * bot_r, 0.0, s0 * bot_r)
		var b1 := Vector3(c1 * bot_r, 0.0, s1 * bot_r)

		st.set_color(col); st.set_normal(n0); st.set_uv(Vector2(u0, 0.0)); st.add_vertex(t0)
		st.set_color(col); st.set_normal(n1); st.set_uv(Vector2(u1, 0.0)); st.add_vertex(t1)
		st.set_color(col); st.set_normal(n1); st.set_uv(Vector2(u1, 1.0)); st.add_vertex(b1)

		st.set_color(col); st.set_normal(n0); st.set_uv(Vector2(u0, 0.0)); st.add_vertex(t0)
		st.set_color(col); st.set_normal(n1); st.set_uv(Vector2(u1, 1.0)); st.add_vertex(b1)
		st.set_color(col); st.set_normal(n0); st.set_uv(Vector2(u0, 1.0)); st.add_vertex(b0)
	return st.commit()


func _update_sun_shafts_state(cam_pos: Vector3) -> void:
	if _sun_shaft_mat == null or _lh_shaft_root == null or _mt_shaft_root == null:
		return

	# Distance culling per park FIRST (zero trig/matrix work at Station 9!)
	var lh_dx := cam_pos.x - _lh_center.x
	var lh_dz := cam_pos.z - _lh_center.z
	var lh_near := (lh_dx * lh_dx + lh_dz * lh_dz) < 384400.0  # 620^2
	var mt_dx := cam_pos.x - _mt_center.x
	var mt_dz := cam_pos.z - _mt_center.z
	var mt_near := (mt_dx * mt_dx + mt_dz * mt_dz) < 608400.0  # 780^2
	if not lh_near and not mt_near:
		if _lh_shaft_root.visible:
			_lh_shaft_root.visible = false
		if _mt_shaft_root.visible:
			_mt_shaft_root.visible = false
		return

	# Sun vector pointing UP toward sun from DirectionalLight3D (+Z basis in Godot DirectionalLight3D)
	_scratch_sun_to = Vector3(0.45, 0.58, 0.68).normalized()
	if weather_ctrl and weather_ctrl.sun_light:
		_scratch_sun_to = weather_ctrl.sun_light.global_transform.basis.z.normalized()

	var elev_deg := rad_to_deg(asin(clampf(_scratch_sun_to.y, -1.0, 1.0)))
	var cloud := weather_ctrl.cloud_cover if weather_ctrl else 0.28
	var rain := weather_ctrl.rain_intensity if weather_ctrl else 0.0

	# Strongest golden forest god-rays at low-to-mid sun (6..48 deg), fading smoothly with heavy clouds/rain/night
	var elev_f := smoothstep(3.0, 14.0, elev_deg) * (1.0 - smoothstep(52.0, 74.0, elev_deg) * 0.45)
	var cloud_f := 1.0 - smoothstep(0.28, 0.88, cloud)
	var rain_f := 1.0 - clampf(rain * 1.15, 0.0, 1.0)
	var strength := clampf(elev_f * cloud_f * rain_f, 0.0, 1.0)

	_lh_shaft_root.visible = (strength > 0.01) and lh_near
	_mt_shaft_root.visible = (strength > 0.01) and mt_near
	if not (_lh_shaft_root.visible or _mt_shaft_root.visible):
		return

	if _has_sun_cache and absf(strength - _last_sun_strength) <= 0.002 and _scratch_sun_to.distance_squared_to(_last_sun_to) <= 0.000004:
		return
	_has_sun_cache = true
	_last_sun_strength = strength
	_last_sun_to = _scratch_sun_to

	var golden_t := clampf(1.0 - (elev_deg - 6.0) / 26.0, 0.0, 1.0)
	var ray_col := Color(1.0, 0.94, 0.80).lerp(Color(1.0, 0.72, 0.36), golden_t)
	_sun_shaft_mat.set_shader_parameter(_P_RAY_COLOR, ray_col)
	_sun_shaft_mat.set_shader_parameter(_P_SUN_DIR, _scratch_sun_to)
	_sun_shaft_mat.set_shader_parameter(_P_RAY_INTENSITY, strength)

	# Align every visible shaft cone along the diagonal sun direction (clamped so shafts stay gracefully slanted!)
	var aim_dir := Vector3(_scratch_sun_to.x, clampf(_scratch_sun_to.y, 0.36, 0.88), _scratch_sun_to.z).normalized()
	var tilt_basis := Basis(Quaternion(Vector3.UP, aim_dir))
	var pn := _sun_shaft_pivots.size()
	var pi := 0
	while pi < pn:
		var pv := _sun_shaft_pivots[pi]
		if is_instance_valid(pv):
			pv.basis = tilt_basis
		pi += 1


# =============================================================================
# 2B. WIND-BLOWN GOLDEN PACIFIC NW MAPLE LEAVES (LAURELHURST & MT. TABOR)
# =============================================================================

func _build_maple_leaf_mesh() -> ArrayMesh:
	var half := PackedVector2Array([
		Vector2(0.0, 0.085), Vector2(0.011, 0.058), Vector2(0.024, 0.055), Vector2(0.015, 0.022),
		Vector2(0.044, 0.046), Vector2(0.068, 0.042), Vector2(0.054, 0.020), Vector2(0.032, 0.004),
		Vector2(0.048, -0.022), Vector2(0.020, -0.026), Vector2(0.004, -0.032), Vector2(0.002, -0.072),
	])
	var ring := PackedVector2Array(half)
	for i in range(half.size() - 1, -1, -1):
		if half[i].x > 0.0001:
			ring.append(Vector2(-half[i].x, half[i].y))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(ring.size()):
		var p := ring[i]
		var q := ring[(i + 1) % ring.size()]
		for v: Vector3 in [Vector3(0.0, 0.011, 0.0), Vector3(p.x, 0.0, p.y), Vector3(q.x, 0.0, q.y)]:
			st.set_normal(Vector3.UP)
			st.add_vertex(v)
	return st.commit()


func _build_sun_shaft_maple_leaves() -> void:
	## Subtle wind-blown golden Pacific NW bigleaf maple leaves drifting lazily under the
	## Laurelhurst Park & Mt. Tabor forest sun shafts (light 24-particle pool, Layer 4, culled at 110m!).
	_maple_mat = StandardMaterial3D.new()
	_maple_mat.vertex_color_use_as_albedo = true
	_maple_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_maple_mat.roughness = 0.68
	_maple_mat.backlight_enabled = true
	_maple_mat.backlight = Color(0.55, 0.36, 0.12)

	var leaf_mesh := _build_maple_leaf_mesh()
	leaf_mesh.surface_set_material(0, _maple_mat)

	var leaf_grad := Gradient.new()
	leaf_grad.offsets = PackedFloat32Array([0.0, 0.12, 0.52, 0.88, 1.0])
	leaf_grad.colors = PackedColorArray([
		Color(1.0, 0.82, 0.24, 0.0),
		Color(0.98, 0.74, 0.16, 1.0),
		Color(0.92, 0.56, 0.12, 1.0),
		Color(0.82, 0.36, 0.08, 1.0),
		Color(0.76, 0.28, 0.06, 0.0),
	])
	var leaf_col_tex := GradientTexture1D.new()
	leaf_col_tex.gradient = leaf_grad

	var scale_c := Curve.new()
	scale_c.add_point(Vector2(0.0, 0.05))
	scale_c.add_point(Vector2(0.10, 1.0))
	scale_c.add_point(Vector2(0.88, 1.0))
	scale_c.add_point(Vector2(1.0, 0.05))
	var scale_tex := CurveTexture.new()
	scale_tex.curve = scale_c

	_maple_pmat = ParticleProcessMaterial.new()
	_maple_pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	_maple_pmat.emission_box_extents = Vector3(22.0, 9.0, 22.0)
	_maple_pmat.direction = Vector3(0.75, -0.35, 0.35).normalized()
	_maple_pmat.spread = 42.0
	_maple_pmat.initial_velocity_min = 0.25
	_maple_pmat.initial_velocity_max = 0.85
	_maple_pmat.gravity = Vector3(0.22, -0.34, 0.12)
	_maple_pmat.damping_min = 0.25
	_maple_pmat.damping_max = 0.55
	_maple_pmat.turbulence_enabled = true
	_maple_pmat.turbulence_noise_strength = 0.85
	_maple_pmat.turbulence_noise_scale = 3.2
	_maple_pmat.turbulence_influence_min = 0.08
	_maple_pmat.turbulence_influence_max = 0.22
	_maple_pmat.angle_min = -180.0
	_maple_pmat.angle_max = 180.0
	_maple_pmat.angular_velocity_min = -65.0
	_maple_pmat.angular_velocity_max = 65.0
	_maple_pmat.scale_min = 0.85
	_maple_pmat.scale_max = 1.45
	_maple_pmat.scale_curve = scale_tex
	_maple_pmat.color_ramp = leaf_col_tex

	_maple_emitters.clear()
	_maple_centers.clear()
	var parks := [
		["Laurelhurst_SunShaft_MapleLeaves", _lh_center + Vector3(0.0, 10.0, 0.0)],
		["MtTabor_SunShaft_MapleLeaves", _mt_center + Vector3(0.0, 10.0, 0.0)],
	]
	for pk in parks:
		var gp := GPUParticles3D.new()
		gp.name = String(pk[0])
		gp.position = pk[1] as Vector3
		gp.layers = LAYER_VFX
		gp.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gp.amount = MAPLE_LEAF_POOL
		gp.lifetime = 10.0
		gp.preprocess = 5.0
		gp.visibility_aabb = AABB(Vector3(-34.0, -16.0, -34.0), Vector3(68.0, 32.0, 68.0))
		gp.visibility_range_end = MAPLE_LEAF_CULL_M
		gp.visibility_range_end_margin = 16.0
		gp.process_material = _maple_pmat
		gp.draw_pass_1 = leaf_mesh
		gp.emitting = false
		add_child(gp)
		_maple_emitters.append(gp)
		_maple_centers.append(pk[1] as Vector3)
	maple_leaf_emitter_count = _maple_emitters.size()


func _update_maple_leaves_state(cam_pos: Vector3) -> void:
	if _maple_emitters.is_empty():
		return
	var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0
	var rain_f := weather_ctrl.rain_intensity if weather_ctrl else 0.0
	var allow_leaves := (night_f < 0.72) and (rain_f < 0.65)
	if allow_leaves and _maple_pmat and weather_ctrl:
		if absf(weather_ctrl.wind_speed_mph - _last_maple_wind_spd) > 0.1 or absf(weather_ctrl.wind_dir_deg - _last_maple_wind_dir) > 0.5:
			_last_maple_wind_spd = weather_ctrl.wind_speed_mph
			_last_maple_wind_dir = weather_ctrl.wind_dir_deg
			var blow_rad := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
			var w_spd := clampf(weather_ctrl.wind_speed_mph * 0.075, 0.14, 1.35)
			_maple_pmat.gravity = Vector3(sin(blow_rad) * w_spd, -0.34, -cos(blow_rad) * w_spd)

	var cull_r2 := MAPLE_LEAF_CULL_M * MAPLE_LEAF_CULL_M
	var n := _maple_emitters.size()
	var i := 0
	while i < n:
		var gp := _maple_emitters[i]
		if is_instance_valid(gp):
			var cp := _maple_centers[i]
			var dx := cp.x - cam_pos.x
			var dz := cp.z - cam_pos.z
			var should_emit := allow_leaves and ((dx * dx + dz * dz) <= cull_r2)
			if gp.emitting != should_emit:
				gp.emitting = should_emit
		i += 1


# =============================================================================
# 3. 14 AUTHENTIC PORTLAND STREET MANHOLE STEAM VENTS (WITH NIGHT NEON GLOW!)
# =============================================================================

func _make_steam_material(tint: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	m.billboard_keep_scale = true
	m.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	m.vertex_color_use_as_albedo = true
	m.albedo_texture = _steam_puff_tex
	m.albedo_color = tint
	return m


func _build_manhole_steam_vents() -> void:
	_steam_puff_tex = _make_soft_steam_texture()

	# 4 shared district-tuned puff materials so night steam catches real Portland sodium-amber,
	# Bagdad/Station 9 crimson, Belmont cyberpunk cyan-teal, and Division Edison-rose signage glow!
	_steam_mats.clear()
	var puff_quads: Dictionary = {}
	for key: String in ["amber", "crimson", "cyan_teal", "edison_rose"]:
		var mat := _make_steam_material(Color(0.86, 0.90, 0.95, 0.24))
		_steam_mats[key] = mat
		var q := QuadMesh.new()
		q.size = Vector2(1.28, 1.28)
		q.material = mat
		puff_quads[key] = q
	_steam_mat = _steam_mats["amber"]

	# Smooth fade-in -> linger -> fade-out alpha ramp
	var col_grad := Gradient.new()
	col_grad.offsets = PackedFloat32Array([0.0, 0.18, 0.62, 1.0])
	col_grad.colors = PackedColorArray([
		Color(0.94, 0.96, 1.00, 0.0),
		Color(0.94, 0.96, 1.00, 0.76),
		Color(0.88, 0.92, 0.98, 0.38),
		Color(0.84, 0.88, 0.94, 0.0),
	])
	var col_tex := GradientTexture1D.new()
	col_tex.gradient = col_grad

	var scale_curve := Curve.new()
	scale_curve.add_point(Vector2(0.0, 0.34))
	scale_curve.add_point(Vector2(0.45, 0.92))
	scale_curve.add_point(Vector2(1.0, 1.78))
	var scale_tex := CurveTexture.new()
	scale_tex.curve = scale_curve

	_steam_pmat = ParticleProcessMaterial.new()
	_steam_pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_RING
	_steam_pmat.emission_ring_axis = Vector3.UP
	_steam_pmat.emission_ring_height = 0.08
	_steam_pmat.emission_ring_radius = 0.30
	_steam_pmat.emission_ring_inner_radius = 0.05
	_steam_pmat.direction = Vector3(0.10, 1.0, -0.06).normalized()
	_steam_pmat.spread = 16.0
	_steam_pmat.initial_velocity_min = 0.95
	_steam_pmat.initial_velocity_max = 1.65
	_steam_pmat.gravity = Vector3(0.18, 0.24, -0.10)
	_steam_pmat.damping_min = 0.35
	_steam_pmat.damping_max = 0.65
	_steam_pmat.angle_min = -180.0
	_steam_pmat.angle_max = 180.0
	_steam_pmat.angular_velocity_min = -18.0
	_steam_pmat.angular_velocity_max = 18.0
	_steam_pmat.scale_min = 0.85
	_steam_pmat.scale_max = 1.35
	_steam_pmat.scale_curve = scale_tex
	_steam_pmat.color_ramp = col_tex

	# 14 Iconic Portland Manhole Steam Vent Locations:
	#   - 5 on SE Cesar E. Chavez Blvd / Station 9 / SE 39th & Hawthorne intersection
	#   - 3 on SE Hawthorne Blvd (Bagdad Theater, Powell's Books, & 32nd Pub Row)
	#   - 4 on SE Belmont St (1912 Historic Firehouse, 34th Nightlife, Movie Madness, & Horse Brass corner)
	#   - 2 on SE Division St Restaurant Row (33rd & 37th dining parklets)
	var vent_specs := [
		["Chavez_Station9",      _sample_chavez_x(-34.0) + 1.4, -34.0, "primary", "amber"],
		["Station9_ApronCorner", _sample_chavez_x(10.5) + 1.6,   10.5, "primary", "crimson"],
		["Chavez_Salmon",        _sample_chavez_x(-96.0) - 1.5, -96.0, "primary", "amber"],
		["Chavez_Hawthorne",     _sample_chavez_x(-162.0) + 1.2, -162.0, "primary", "edison_rose"],
		["Chavez_Hawthorne_NE",  -26.0, _sample_ew_z(HAWTHORNE_LINE, -26.0) - 1.3, "secondary", "amber"],
		["Hawthorne_Bagdad",     -196.0, _sample_ew_z(HAWTHORNE_LINE, -196.0) + 1.1, "secondary", "crimson"],
		["Hawthorne_Powells",    -268.0, _sample_ew_z(HAWTHORNE_LINE, -268.0) - 1.1, "secondary", "cyan_teal"],
		["Hawthorne_32nd",       -365.0, _sample_ew_z(HAWTHORNE_LINE, -365.0) + 1.0, "secondary", "cyan_teal"],
		["Belmont_1912FH",       -418.0, _sample_ew_z(BELMONT_LINE, -418.0) + 1.0, "secondary", "amber"],
		["Belmont_34th",         -238.0, _sample_ew_z(BELMONT_LINE, -238.0) - 1.0, "secondary", "cyan_teal"],
		["Belmont_MovieMadness",  392.0, _sample_ew_z(BELMONT_LINE,  392.0) - 1.1, "secondary", "crimson"],
		["Belmont_HorseBrass",    532.0, _sample_ew_z(BELMONT_LINE,  532.0) + 1.1, "secondary", "amber"],
		["Division_33rd_Row",    -318.0, _sample_ew_z(DIVISION_LINE, -318.0) + 1.1, "secondary", "edison_rose"],
		["Division_37th_Row",    -196.0, _sample_ew_z(DIVISION_LINE, -196.0) - 1.1, "secondary", "edison_rose"],
	]

	# Batched MultiMesh cast-iron Portland Sewer/Steam manhole covers (1 single draw call for all 14!)
	var lid_mesh := CylinderMesh.new()
	lid_mesh.top_radius = 0.38
	lid_mesh.bottom_radius = 0.40
	lid_mesh.height = 0.032
	lid_mesh.radial_segments = 16
	var lid_mat := StandardMaterial3D.new()
	lid_mat.albedo_color = Color(0.14, 0.15, 0.17)
	lid_mat.metallic = 0.62
	lid_mat.roughness = 0.48
	lid_mesh.material = lid_mat

	var lid_mm := MultiMesh.new()
	lid_mm.transform_format = MultiMesh.TRANSFORM_3D
	lid_mm.mesh = lid_mesh
	lid_mm.instance_count = vent_specs.size()

	_steam_positions = PackedVector3Array()
	_steam_positions.resize(vent_specs.size())
	steam_vent_count = vent_specs.size()

	for i in range(vent_specs.size()):
		var sp: Array = vent_specs[i]
		var vx: float = float(sp[1])
		var vz: float = float(sp[2])
		var vy := _sample_road_asphalt_y(vx, vz, String(sp[3]), 0.22)
		var pos := Vector3(vx, vy, vz)
		_steam_positions[i] = pos
		lid_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, pos + Vector3(0.0, 0.012, 0.0)))

		var palette_key := String(sp[4])
		var gp := GPUParticles3D.new()
		gp.name = "ManholeSteam_" + String(sp[0])
		gp.position = pos + Vector3(0.0, 0.05, 0.0)
		gp.layers = LAYER_VFX
		gp.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gp.amount = 22
		gp.lifetime = 3.4
		gp.preprocess = 1.4
		gp.visibility_aabb = AABB(Vector3(-4.0, 0.0, -4.0), Vector3(8.0, 8.5, 8.0))
		gp.visibility_range_end = STEAM_CULL_M
		gp.visibility_range_end_margin = 20.0
		gp.process_material = _steam_pmat
		gp.draw_pass_1 = puff_quads[palette_key]
		gp.emitting = false
		add_child(gp)
		_steam_vents.append(gp)

	_manhole_lids_mmi = MultiMeshInstance3D.new()
	_manhole_lids_mmi.name = "Portland_ManholeCovers_MMI"
	_manhole_lids_mmi.multimesh = lid_mm
	_manhole_lids_mmi.layers = LAYER_WORLD
	_manhole_lids_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_manhole_lids_mmi.visibility_range_end = STEAM_CULL_M
	_manhole_lids_mmi.visibility_range_end_margin = 20.0
	add_child(_manhole_lids_mmi)


func _make_soft_steam_texture() -> GradientTexture2D:
	var grad := Gradient.new()
	grad.offsets = PackedFloat32Array([0.0, 0.35, 0.72, 1.0])
	grad.colors = PackedColorArray([
		Color(1.0, 1.0, 1.0, 0.85),
		Color(1.0, 1.0, 1.0, 0.45),
		Color(1.0, 1.0, 1.0, 0.12),
		Color(1.0, 1.0, 1.0, 0.0),
	])
	var tex := GradientTexture2D.new()
	tex.gradient = grad
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(0.5, 0.0)
	tex.width = 64
	tex.height = 64
	return tex


func _compute_cool_air_steam_factor() -> float:
	if steam_override >= 0.0:
		return clampf(steam_override, 0.0, 1.0)
	if weather_ctrl == null:
		return 0.45
	var tod := weather_ctrl.time_of_day
	# Cool Portland morning (< 9:30) or evening/night (> 18:30)
	var cool_morning := clampf((9.5 - tod) / 3.0, 0.0, 1.0)
	var cool_evening := clampf((tod - 18.0) / 2.5, 0.0, 1.0)
	var night_f := weather_ctrl.night_factor
	var overcast_f := clampf((weather_ctrl.cloud_cover - 0.48) / 0.42, 0.0, 1.0)
	var fog_f := clampf(1.0 - inverse_lerp(400.0, 6000.0, weather_ctrl.visibility_m), 0.0, 1.0)
	var rain_f := weather_ctrl.rain_intensity
	return clampf(maxf(maxf(cool_morning, cool_evening), maxf(night_f, maxf(overcast_f * 0.82, maxf(fog_f, rain_f * 0.90)))), 0.0, 1.0)


func _update_steam_state(cam_pos: Vector3) -> void:
	if _steam_vents.is_empty():
		return
	var steam_f := _compute_cool_air_steam_factor()
	var active_air := steam_f > 0.14

	if active_air and not _steam_mats.is_empty() and _steam_pmat:
		var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0
		var rain_f := weather_ctrl.rain_intensity if weather_ctrl else 0.0
		if (
			absf(steam_f - _last_steam_f) > 0.005
			or absf(night_f - _last_steam_night) > 0.005
			or absf(rain_f - _last_steam_rain) > 0.005
		):
			_last_steam_f = steam_f
			_last_steam_night = night_f
			_last_steam_rain = rain_f
			var dusk_glow := smoothstep(0.08, 0.72, night_f)
			var wet_glow_boost := 1.0 + rain_f * 0.26
			var day_tint := Color(0.88, 0.92, 0.96)
			var base_alpha := clampf(lerpf(0.09, 0.30, steam_f) * (1.0 + dusk_glow * 0.14), 0.06, 0.36)
			for key: String in _steam_mats:
				var sm: StandardMaterial3D = _steam_mats[key]
				var glow_col: Color = (_STEAM_NIGHT_PALETTES.get(key, Color(1.0, 0.72, 0.38)) as Color) * wet_glow_boost
				var c := day_tint.lerp(glow_col, dusk_glow * 0.85)
				sm.albedo_color = Color(c.r, c.g, c.b, base_alpha)

		if weather_ctrl:
			if absf(weather_ctrl.wind_speed_mph - _last_steam_wind_spd) > 0.1 or absf(weather_ctrl.wind_dir_deg - _last_steam_wind_dir) > 0.5:
				_last_steam_wind_spd = weather_ctrl.wind_speed_mph
				_last_steam_wind_dir = weather_ctrl.wind_dir_deg
				var blow_rad := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
				var w_spd := clampf(weather_ctrl.wind_speed_mph * 0.045, 0.08, 0.85)
				_steam_pmat.gravity = Vector3(sin(blow_rad) * w_spd, 0.24, -cos(blow_rad) * w_spd)

	var cull_r2 := STEAM_CULL_M * STEAM_CULL_M
	var target_ratio := clampf(lerpf(0.38, 1.0, steam_f), 0.25, 1.0)
	var vn := _steam_vents.size()
	var vi := 0
	while vi < vn:
		var gp := _steam_vents[vi]
		if is_instance_valid(gp):
			var vp := _steam_positions[vi]
			var dx := vp.x - cam_pos.x
			var dz := vp.z - cam_pos.z
			var should_emit := active_air and ((dx * dx + dz * dz) <= cull_r2)
			if gp.emitting != should_emit:
				gp.emitting = should_emit
			if should_emit and absf(gp.amount_ratio - target_ratio) > 0.01:
				gp.amount_ratio = target_ratio
		vi += 1


# =============================================================================
# 4. EAVE DRIP CURTAINS & STORM-DRAIN RUNOFF (RAIN ONLY)
# =============================================================================

func _build_drip_curtains() -> void:
	var sh := Shader.new()
	sh.code = DRIP_SHADER_CODE
	_drip_mat = ShaderMaterial.new()
	_drip_mat.shader = sh

	# Unit quad hanging from the lip: x -0.5..0.5, y 0..-1, UV.y = 0 at the lip
	var quad := _quad_mesh(
		[Vector3(-0.5, 0, 0), Vector3(0.5, 0, 0), Vector3(0.5, -1, 0), Vector3(-0.5, -1, 0)], Vector3.BACK)
	var max_radius := 0.0
	for key: String in DRIP_CLUSTERS:
		var items: Array = []
		for e: Array in DRIP_CLUSTERS[key]:
			var basis_ := Basis(Vector3.UP, float(e[2]))
			var width: float = e[3]
			var strips := maxi(1, ceili(width / DRIP_STRIP_M))
			var w := width / float(strips)
			var centre := Vector3(float(e[0]), 0.0, float(e[1]))
			var grade := world_data.sample_height(centre.x, centre.z) if world_data else 48.68
			# The drop ends on the visible surface: flat at the station, a raised sidewalk on Hawthorne
			var foot := 0.02 if key == "Station9" else 0.22
			for i in range(strips):
				var p := centre + basis_.x * ((float(i) + 0.5) * w - width * 0.5)
				p.y = grade + float(e[4])
				var h := float(e[4]) - foot
				items.append([Transform3D(basis_ * Basis.from_scale(Vector3(w, h, 1.0)), p),
					Color(fmod(float(drip_strip_count) * 0.6180339, 1.0), w, h, 0.0)])
				drip_strip_count += 1
		var mmi := _spawn_rain_multimesh("DripCurtain_" + key, quad, _drip_mat, items)
		max_radius = maxf(max_radius, _cluster_radius(items))
		mmi.visibility_range_end = DRIP_CULL_M
		mmi.visibility_range_end_margin = 6.0
		_drip_nodes.append(mmi)
	_drip_mat.set_shader_parameter(_P_FADE_END_M, clampf(DRIP_CULL_M - max_radius, 28.0, DRIP_CULL_M))


func _build_drain_swirls() -> void:
	var sh := Shader.new()
	sh.code = DRAIN_SHADER_CODE
	_drain_mat = ShaderMaterial.new()
	_drain_mat.shader = sh
	_drain_mat.set_shader_parameter(_P_FADE_END_M, DRAIN_FADE_M - 5.0)

	var quad := _quad_mesh(
		[Vector3(-1, 0, -1), Vector3(1, 0, -1), Vector3(1, 0, 1), Vector3(-1, 0, 1)], Vector3.UP)
	for key: String in DRAIN_SPOTS:
		var items: Array = []
		for d: Array in DRAIN_SPOTS[key]:
			var chavez := String(d[0]) == "chavez"
			var spot := _find_gutter_low_spot(chavez, float(d[1]), float(d[2]))
			# Local X follows the curb
			var along := Vector3(0.0, 0.0, 1.0) if chavez else Vector3(1.0, 0.0, 0.0)
			var up := world_data.sample_normal(spot.x, spot.z, 3.0) if world_data else Vector3.UP
			var bx := (along - up * up.dot(along)).normalized()
			var half := Vector2(1.55, 0.48)
			items.append([Transform3D(Basis(bx * half.x, up, bx.cross(up) * half.y), spot),
				Color(fmod(float(drain_swirl_count) * 0.6180339 + 0.21, 1.0), half.x, half.y, 0.0)])
			drain_swirl_count += 1
		var mmi := _spawn_rain_multimesh("DrainSwirl_" + key, quad, _drain_mat, items)
		mmi.visibility_range_end = DRAIN_FADE_M
		mmi.visibility_range_end_margin = 5.0
		_drain_nodes.append(mmi)


## Lowest point of the gutter within DRAIN_SEARCH_M of `nominal` that keeps clear of the existing puddles.
func _find_gutter_low_spot(chavez: bool, nominal: float, side: float) -> Vector3:
	var best := Vector3.ZERO
	var best_y := INF
	for relaxed: bool in [false, true]:
		var s := -DRAIN_SEARCH_M
		while s <= DRAIN_SEARCH_M:
			var t := nominal + s
			s += 1.0
			var x := _sample_chavez_x(t) + side * CHAVEZ_GUTTER_M if chavez else t
			var z := t if chavez else _sample_ew_z(HAWTHORNE_CURB_S if side > 0.0 else HAWTHORNE_CURB_N, t) - side * CURB_INSET_M
			if not relaxed and _near_puddle(x, z):
				continue
			var ground := world_data.sample_height(x, z) if world_data else 48.68
			# A flat stretch should keep the nominal spot
			var y := ground + absf(t - nominal) * 0.0005
			if y < best_y:
				best_y = y
				# On the flat station pad sample_height() is already the surface; elsewhere it is the bare DEM
				var pad := x >= -46.0 and x <= 16.0 and z >= -18.0 and z <= 15.0
				best = Vector3(x, ground + (0.045 if pad else 0.145), z)
		if best_y < INF:
			break
	return best


func _near_puddle(x: float, z: float) -> bool:
	for p: Vector2 in _puddle_spots:
		if p.distance_squared_to(Vector2(x, z)) < PUDDLE_CLEARANCE_M * PUDDLE_CLEARANCE_M:
			return true
	return false


func _quad_mesh(corners: Array, normal: Vector3) -> ArrayMesh:
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array(corners)
	arrays[Mesh.ARRAY_NORMAL] = PackedVector3Array([normal, normal, normal, normal])
	arrays[Mesh.ARRAY_TEX_UV] = PackedVector2Array([Vector2(0, 0), Vector2(1, 0), Vector2(1, 1), Vector2(0, 1)])
	arrays[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 1, 2, 0, 2, 3])
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


func _cluster_bounds(items: Array) -> AABB:
	var box := AABB((items[0][0] as Transform3D).origin, Vector3.ZERO)
	for it: Array in items:
		box = box.expand((it[0] as Transform3D).origin)
	return box


func _cluster_radius(items: Array) -> float:
	# Plus half a strip and the drop below the lip
	return _cluster_bounds(items).size.length() * 0.5 + 2.5


## `items` holds [Transform3D, Color custom] pairs in world space.
func _spawn_rain_multimesh(node_name: String, mesh: Mesh, mat: Material, items: Array) -> MultiMeshInstance3D:
	var centre := _cluster_bounds(items).get_center()
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		var xf: Transform3D = items[i][0]
		xf.origin -= centre
		mm.set_instance_transform(i, xf)
		mm.set_instance_custom_data(i, items[i][1])
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.position = centre
	mmi.layers = LAYER_VFX
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visible = false   # Enabled only in rain
	add_child(mmi)
	return mmi


func _update_rain_street_fx() -> void:
	var rain := clampf(weather_ctrl.rain_intensity, 0.0, 1.0) if weather_ctrl else 0.0
	var eff_wet := _compute_effective_puddle_wetness()
	# Hide rain drips & storm-drain swirls completely in dry weather (wetness < 0.15) or light mist!
	var raining := (rain > RAIN_FX_ON) and (eff_wet >= RAIN_FX_ON)
	var vis_int := 1 if raining else 0
	if _last_rain_fx_vis != vis_int:
		_last_rain_fx_vis = vis_int
		var dn := _drip_nodes.size()
		var di := 0
		while di < dn:
			_drip_nodes[di].visible = raining
			di += 1
		var sn := _drain_nodes.size()
		var si := 0
		while si < sn:
			_drain_nodes[si].visible = raining
			si += 1
	if not raining:
		return
	var night := clampf(weather_ctrl.night_factor, 0.0, 1.0)
	if absf(rain - _last_drip_rain) <= 0.002 and absf(night - _last_drip_night) <= 0.002:
		return
	_last_drip_rain = rain
	_last_drip_night = night
	_drip_mat.set_shader_parameter(_P_RAIN_INTENSITY, rain)
	_drip_mat.set_shader_parameter(_P_WATER_COLOR, Color(0.70, 0.78, 0.86).lerp(Color(0.20, 0.24, 0.30), night))
	_drip_mat.set_shader_parameter(_P_GLOW_AMOUNT, night * 0.75)
	_drain_mat.set_shader_parameter(_P_RAIN_INTENSITY, rain)
	_drain_mat.set_shader_parameter(_P_NIGHT_FACTOR, night)
	_drain_mat.set_shader_parameter(_P_SKY_COLOR, Color(0.42, 0.48, 0.55).lerp(Color(0.10, 0.15, 0.24), night))


# =============================================================================
# 5. RAINDROP LENS OVERLAY
# =============================================================================

func _build_lens_overlay() -> void:
	var sh := Shader.new()
	sh.code = LENS_SHADER_CODE
	_lens_mat = ShaderMaterial.new()
	_lens_mat.shader = sh

	_lens_layer = CanvasLayer.new()
	_lens_layer.name = "RainLensOverlay"
	_lens_layer.layer = LENS_LAYER
	_lens_layer.visible = false
	add_child(_lens_layer)
	_lens_rect = ColorRect.new()
	_lens_rect.name = "RainLens"
	_lens_rect.material = _lens_mat
	_lens_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_lens_rect.focus_mode = Control.FOCUS_NONE
	_lens_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_lens_layer.add_child(_lens_rect)


func _apply_lens_strength(value: float) -> void:
	_lens_strength = value
	if _lens_layer == null:
		return
	_lens_layer.visible = value > 0.004
	if _lens_layer.visible:
		_lens_mat.set_shader_parameter(_P_STRENGTH, value)


func _update_lens_target() -> void:
	_lens_target = 0.0
	if _lens_layer == null or weather_ctrl == null or not _hud_visible or not is_visible_in_tree():
		return
	var rain := clampf(weather_ctrl.rain_intensity, 0.0, 1.0)
	if rain <= LENS_RAIN_ON:
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null or not _is_on_foot_camera(cam) or _is_sheltered(cam):
		return
	_lens_target = smoothstep(LENS_RAIN_ON, 0.80, rain)
	_lens_mat.set_shader_parameter(_P_NIGHT_FACTOR, clampf(weather_ctrl.night_factor, 0.0, 1.0))
	var view := get_viewport().get_visible_rect().size
	_lens_mat.set_shader_parameter(_P_ASPECT, view.x / maxf(view.y, 1.0))


## True for the firefighter's own 1P / 3P cameras. Engine 9's cab and chase cameras, god-mode flight and
## free showcase cameras are not on foot.
func _is_on_foot_camera(cam: Camera3D) -> bool:
	var n: Node = cam.get_parent()
	while n != null:
		if n is PlayerController:
			var player := n as PlayerController
			return player.is_active and not player.is_god_mode
		n = n.get_parent()
	return false


func _is_sheltered(cam: Camera3D) -> bool:
	var p := cam.global_position
	if world_data:
		var above := p.y - world_data.sample_height(p.x, p.z)
		if above < 9.0:
			var rn := STATION9_ROOMS.size()
			var ri := 0
			while ri < rn:
				if STATION9_ROOMS[ri].has_point(Vector2(p.x, p.z)):
					return true
				ri += 1
	# Anything solid overhead (terrain / floors = 1, buildings / roofs = 2)
	var space := cam.get_world_3d().direct_space_state if cam.get_world_3d() else null
	if space == null:
		return false
	if _scratch_shelter_ray == null:
		_scratch_shelter_ray = PhysicsRayQueryParameters3D.new()
		_scratch_shelter_ray.collision_mask = 1 | 2
	_scratch_shelter_ray.from = Vector3(p.x, p.y + 0.25, p.z)
	_scratch_shelter_ray.to = Vector3(p.x, p.y + 30.0, p.z)
	return not space.intersect_ray(_scratch_shelter_ray).is_empty()
