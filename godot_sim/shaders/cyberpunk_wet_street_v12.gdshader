shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_disabled, shadows_disabled, fog_disabled;

// NEON-ATMOSPHERE CYBERPUNK RAINY-NIGHT WET STREET REFLECTIONS (Apple M2 Metal 4.0 + WebGL2 safe!):
//   - Rich Schlick grazing Fresnel reflections separating mirror-smooth standing rainwater puddles
//     from damp micro-aggregate asphalt along Hawthorne, Belmont, Division & SE Cesar E. Chavez Blvd
//   - Subtle expanding concentric capillary raindrop ripples in wet asphalt puddles that both glint
//     and organically perturb stretched neon / sodium / strobe reflection ribbons during rain
//   - Crisp warm amber sodium streetlamps, cyan-magenta storefront filaments, and dual red/blue Code-3
//     emergency strobe specular streaks stretching cleanly toward the viewer
// Runs on Forward+ and gl_compatibility (WebGL2): zero depth/screen texture fetches, lean ALU.
//
// Mesh: flat 2 x 2 quad (local x, z in -1..1), scaled per MultiMesh instance.
// COLOR: rgb = linear neon colour, a = brightness.
// INSTANCE_CUSTOM: r = phase, g = strobe-only amount (1 = dark unless the lightbar flashes),
//                  b = wet response (1 road, lower on concrete), a = multi-colour accent amount.

uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float fog_density = 0.00004;

// Engine 9 lightbar. strength is the envelope; the shader derives crimson/blue-white Code-3 double flash & sweep.
uniform vec3 strobe_world_pos = vec3(0.0, -9999.0, 0.0);
uniform float strobe_strength : hint_range(0.0, 4.0) = 0.0;
uniform float strobe_phase : hint_range(0.0, 1.0) = 0.0;      // 0 .. 0.5 crimson, 0.5 .. 1 Code-3 blue/white
uniform vec3 strobe_red : source_color = vec3(1.0, 0.10, 0.07);
uniform vec3 strobe_white : source_color = vec3(1.0, 0.96, 0.92);
uniform vec3 strobe_blue : source_color = vec3(0.08, 0.44, 1.0);
uniform float strobe_reach_m = 68.0;

uniform vec3 neon_magenta : source_color = vec3(1.0, 0.12, 0.68);
uniform vec3 neon_cyan : source_color = vec3(0.08, 0.88, 1.0);
uniform vec3 neon_amber : source_color = vec3(1.0, 0.66, 0.16);
uniform vec3 neon_sodium : source_color = vec3(1.0, 0.45, 0.10);

uniform float intensity = 0.094;
uniform float wet_gain = 1.88;
uniform float streak_gain : hint_range(0.0, 3.0) = 1.28;
uniform float streak_stretch : hint_range(0.0, 1.5) = 0.66;   // extra length along the view direction
uniform float streak_shift_m : hint_range(0.0, 6.0) = 2.4;    // slide toward the camera
uniform float iridescence : hint_range(0.0, 1.0) = 0.16;
uniform float fade_start_m = 140.0;
uniform float fade_end_m = 190.0;

varying vec2 v_disc;
varying vec2 v_world;
varying float v_ground_y;
varying vec2 v_streak;             // metres across / along the view direction
varying flat vec3 v_color;
varying flat vec4 v_params;        // phase, strobe-only amount, wet response, accent
varying flat vec4 v_gain;          // neon, strobe, wet, distance detail
varying flat vec2 v_view_local;

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

vec3 neon_palette(float h) {
	vec3 c = mix(neon_magenta, neon_cyan, step(0.28, h));
	c = mix(c, neon_amber, step(0.54, h));
	return mix(c, neon_sodium, step(0.78, h));
}

// Same double burst per half cycle as NightCityAtmosphere._double_flash_pulse()
float double_flash(float phase) {
	float h = fract(phase * 2.0) * 0.5;
	float v = mix(1.0, 0.12, step(0.11, h));
	v = mix(v, 0.94, step(0.19, h));
	v = mix(v, 0.16, step(0.32, h));
	return mix(v, 0.04, step(0.44, h));
}

// Expanding concentric capillary raindrop splash ripples in standing puddles.
// Returns vec2(specular_ring_glint, signed_ripple_slope_for_reflection_warp).
vec2 rain_ripple(vec2 p, float cell, float rate, float salt) {
	vec2 g = p / cell;
	vec2 id = floor(g);
	float h = hash21(id + salt);
	float clock = TIME * rate * (0.84 + 0.32 * h) + h * 17.0;
	float age = fract(clock);
	float drop = mod(floor(clock), 61.0);
	vec2 jitter = vec2(hash21(id + drop + salt), hash21(id.yx + drop * 1.7 + salt)) - 0.5;
	vec2 delta = g - id - 0.5 - jitter * 0.38;
	float r = length(delta);

	// Primary expanding crest + two trailing concentric capillary rings
	float d1 = r - age * 0.34;
	float d2 = r - age * 0.22;
	float d3 = r - age * 0.12;
	float env = (1.0 - age) * (1.0 - age) * smoothstep(0.0, 0.055, age) * step(h, 0.34 + 0.66 * rain_intensity);

	float glint = (exp(-(d1 * d1) * 950.0) + 0.58 * exp(-(d2 * d2) * 1150.0) + 0.28 * exp(-(d3 * d3) * 1400.0)) * env;
	// Signed horizontal wave slope perturbs wet puddle reflection ribbons as rings expand!
	float wave_slope = (sin(clamp(d1 * 38.0, -3.14159, 3.14159)) * exp(-(d1 * d1) * 280.0)
		+ 0.45 * sin(clamp(d2 * 44.0, -3.14159, 3.14159)) * exp(-(d2 * d2) * 340.0)) * env;
	return vec2(glint, wave_slope * sign(delta.x + 1e-4));
}

void vertex() {
	vec3 origin = MODEL_MATRIX[3].xyz;
	vec2 scale = max(vec2(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[2].xyz)), vec2(0.001));
	v_params = vec4(INSTANCE_CUSTOM.r * 6.2831853, INSTANCE_CUSTOM.g, INSTANCE_CUSTOM.b, INSTANCE_CUSTOM.a);
	v_disc = VERTEX.xz;
	v_color = COLOR.rgb;

	// Horizontal view direction in the quad's own axes
	vec2 to_cam = CAMERA_POSITION_WORLD.xz - origin.xz;
	float horiz = length(to_cam);
	vec2 view_w = to_cam / max(horiz, 0.01);
	vec2 ax_x = normalize(MODEL_MATRIX[0].xz + vec2(1e-5, 0.0));
	vec2 ax_z = normalize(MODEL_MATRIX[2].xz + vec2(0.0, 1e-5));
	vec2 dir = normalize(vec2(dot(view_w, ax_x), dot(view_w, ax_z)) + vec2(1e-5, 0.0));
	v_view_local = dir;

	float wet = smoothstep(0.18, 0.42, wetness);
	vec2 m = v_disc * scale;
	float along = dot(m, dir);
	v_streak = vec2(dot(m, vec2(-dir.y, dir.x)), along);

	// Wet road pools pull into elongated reflections toward the viewer (affine in road plane).
	float pull = wet * smoothstep(4.5, 25.0, horiz) * smoothstep(0.5, 1.0, v_params.z);
	m += dir * pull * (along * streak_stretch + streak_shift_m);
	VERTEX.xz = m / scale;
	vec3 world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_world = world.xz;
	v_ground_y = world.y;

	float cam_dist = distance(origin, CAMERA_POSITION_WORLD);
	float reach = (1.0 - smoothstep(fade_start_m, fade_end_m, cam_dist)) * exp(-cam_dist * fog_density);
	// Night carries the glow. Daylight only shows a faint trace on soaked ground, and nothing when dry.
	float presence = max(smoothstep(0.08, 0.50, night_factor), 0.26 * smoothstep(0.30, 0.75, wetness));
	presence *= max(smoothstep(0.08, 0.20, wetness), smoothstep(0.15, 0.22, night_factor));
	float neon = intensity * COLOR.a * presence * mix(1.0, wet_gain, wet) * reach * (1.0 - v_params.y);

	float s_dist = distance(origin.xz, strobe_world_pos.xz);
	float s_near = 1.0 - smoothstep(strobe_reach_m * 0.48, strobe_reach_m, s_dist);
	float strobe = strobe_strength * s_near * smoothstep(0.12, 0.44, wetness) * reach;

	v_gain = vec4(neon, strobe, wet, 1.0 - smoothstep(16.0, 64.0, cam_dist));
	if (neon < 0.0004 && strobe < 0.002) {
		VERTEX = vec3(0.0);                   // Collapse: dry daylight and faded pools cost no fragments
	}
}

void fragment() {
	float wet = v_gain.z;
	float wet_resp = wet * v_params.z;
	float detail = v_gain.w;
	float edge = smoothstep(0.0, 0.34, 1.0 - dot(v_disc, v_disc));
	float ndv = clamp(abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0);
	float one_minus = max(1.0 - ndv, 0.0001);
	// Physical Schlick grazing Fresnel (steep mirror surge at shallow street camera angles!)
	float grazing = pow(one_minus, 3.3);
	float grazing_mirror = pow(one_minus, 4.6);

	// 1. Standing rainwater puddles vs damp micro-aggregate asphalt breakup
	float macro_n = 0.58 * vnoise(v_world * 0.36) + 0.42 * vnoise(v_world * 1.12 + 7.3);
	float macro = smoothstep(0.24, 0.74, macro_n);
	float puddle = smoothstep(0.44, 0.78, macro_n) * wet_resp;
	float grain = mix(0.5, vnoise(v_world * 15.0), detail);
	float spark = pow(max(grain, 0.0001), 2.5);
	float glint = mix(0.58, mix(0.24, 1.48, spark), detail);
	// Smooth mirror puddles dampen aggregate grain while amplifying sharp grazing reflection!
	float agg_glint = mix(glint, 1.06 + 0.22 * spark, puddle * 0.72);
	float breakup = mix(0.26, 1.0, macro) * agg_glint;

	float fresnel = mix(0.18, 1.65, grazing) * mix(0.45, 1.0, wet);
	float puddle_fresnel = mix(0.28, 2.05, grazing_mirror) * wet_resp;

	// 2. Expanding concentric raindrop ripples in wet puddles (computed early to warp streaks!)
	float ring_glint = 0.0;
	float ripple_warp = 0.0;
	if (rain_intensity > 0.08 && detail > 0.01) {
		float rain_env = smoothstep(0.08, 0.30, rain_intensity) * detail * wet_resp;
		vec2 r1 = rain_ripple(v_world, 0.44, 1.52, 3.1);
		vec2 r2 = rain_ripple(v_world.yx + 0.37, 0.72, 1.14, 27.4);
		float puddle_bias = mix(0.24, 1.0, puddle);
		ring_glint = (r1.x + 0.78 * r2.x) * rain_env * puddle_bias;
		ripple_warp = (r1.y + 0.65 * r2.y) * rain_env * puddle_bias;
	}

	// 3. Soft anisotropic bounce pool + crisp mirror-puddle reflection ribbons
	vec2 side = vec2(-v_view_local.y, v_view_local.x);
	vec2 aniso = vec2(dot(v_disc, side) * 1.48, dot(v_disc, v_view_local) * 0.62);
	float core = exp(-dot(aniso, aniso) * 3.1);

	float wobble = (vnoise(v_world * 1.7 + vec2(TIME * 0.44, -TIME * 0.30)) - 0.5) * mix(0.92, 0.46, puddle)
			+ (grain - 0.5) * 0.28 * detail * (1.0 - puddle * 0.65)
			+ ripple_warp * 0.58;
	float lane = v_streak.x / 0.74 + wobble * wet_resp + v_params.x;
	float lane_id = floor(lane);
	float lane_d = lane - lane_id - 0.5;
	float lane_h = hash21(vec2(lane_id, floor(v_params.x * 31.0)));
	float trail = smoothstep(0.28, 0.76, vnoise(vec2(lane_id * 7.3 + v_params.x, v_streak.y * 0.52 - TIME * 0.38)));
	float ladder = 0.76 + 0.24 * sin(v_streak.y * 5.4 + wobble * 9.5 - TIME * 2.2) * detail;

	// Broad damp-asphalt reflection lane + razor-crisp high-contrast specular filament inside standing puddles
	float broad_lane = exp(-(lane_d * lane_d) * 14.0);
	float crisp_filament = exp(-(lane_d * lane_d) * 52.0) * (0.35 + 0.65 * puddle);
	float streak = (broad_lane * 0.78 + crisp_filament * 0.62) * (0.34 + 0.66 * lane_h) * (0.26 + 0.74 * trail) * ladder;
	float lateral = exp(-(aniso.x * aniso.x) * 1.55);
	streak *= lateral * wet_resp * streak_gain * mix(0.42, 1.08, grazing);

	vec3 lane_color = mix(v_color, neon_palette(fract(lane_h * 7.13 + v_params.x)), 0.74 * v_params.w);
	vec3 neon_base = v_color * core * breakup * fresnel;
	vec3 neon_streaks = lane_color * streak * mix(0.55, 1.08, agg_glint) * mix(fresnel, puddle_fresnel, puddle * 0.65);
	vec3 neon = (neon_base + neon_streaks) * v_gain.x;

	// 4. Engine 9 & Code-3 Red/Blue Emergency Strobe Specular Streaks across wet asphalt
	vec3 strobe = vec3(0.0);
	if (v_gain.y > 0.001) {
		vec2 to_light = strobe_world_pos.xz - v_world;
		vec2 to_cam = CAMERA_POSITION_WORLD.xz - v_world;
		float l_len = max(length(to_light), 0.05);
		vec3 l = normalize(vec3(to_light.x, max(strobe_world_pos.y - v_ground_y, 1.35), to_light.y));
		vec3 v = normalize(vec3(to_cam.x, max(CAMERA_POSITION_WORLD.y - v_ground_y, 0.4), to_cam.y));
		vec3 h_vec = l + v;
		vec2 slope = h_vec.xz / max(h_vec.y, 0.05);
		vec2 fwd = normalize(to_cam + vec2(1e-4, 0.0));
		float s_lat = dot(slope, vec2(-fwd.y, fwd.x)) + wobble * 0.14 + ripple_warp * 0.10;
		float s_lon = dot(slope, fwd);
		// Elongated wet-asphalt reflection mirror + sharp standing-puddle specular blade
		float mirror_broad = exp(-(s_lat * s_lat) * 28.0 - (s_lon * s_lon) * 1.9);
		float mirror_crisp = exp(-(s_lat * s_lat) * 95.0 - (s_lon * s_lon) * 1.2) * (0.35 + 0.65 * puddle);
		float bounce = exp(-(l_len * l_len) / 115.0) * 0.34;

		float ang = strobe_phase * 6.2831853;
		float sweep = 0.62 + 0.38 * dot(to_light / l_len, vec2(cos(ang), sin(ang)));
		float flash = double_flash(strobe_phase);
		// Alternating blazing Pierce crimson-red & electric Code-3 cobalt-blue/white emergency strobes!
		float is_blue_half = step(0.5, strobe_phase);
		vec3 code3_blue = mix(strobe_blue, strobe_white, 0.28);
		vec3 s_color = mix(strobe_red, code3_blue, is_blue_half);
		// Hot white specular core on peak flash in standing puddles
		s_color = mix(s_color, strobe_white, mirror_crisp * flash * 0.22);

		float strobe_shape = (mirror_broad * mix(0.48, 1.32, grazing) + mirror_crisp * mix(0.55, 1.65, grazing_mirror) + bounce);
		strobe = s_color * strobe_shape * sweep * flash
				* v_gain.y * mix(0.46, 1.22, macro) * agg_glint * mix(0.60, 1.0, v_params.z) * 0.66;
	}

	// 5. Thin-film oil slick iridescence in scattered wet puddles, strongest at grazing angles
	float film_mask = smoothstep(0.56, 0.80, vnoise(v_world * 0.31 + 41.7)) * wet_resp * iridescence;
	float film_t = vnoise(v_world * 0.90 + 13.1) * 2.4 + (1.0 - ndv) * 1.5;
	vec3 film = 0.5 + 0.5 * cos(6.2831853 * (film_t + vec3(0.0, 0.33, 0.67)));

	vec3 lit = neon + strobe;
	// Concentric raindrop ripple rings catch surrounding neon, sodium & Code-3 strobe light!
	lit += ring_glint * (lit * 2.15 + v_color * v_gain.x * 0.40 + strobe * 0.85);
	lit += film * film_mask * (dot(lit, vec3(0.30, 0.55, 0.15)) * 2.1 + v_gain.x * core * 0.48);
	lit *= edge;

	// Saturation-preserving soft knee keeps sodium amber, cyan/magenta & red/blue Code-3 vivid under ACES/AgX
	ALBEDO = lit / (vec3(1.0) + lit * 0.38);
}
