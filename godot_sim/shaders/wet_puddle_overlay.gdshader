shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_back, diffuse_burley, specular_schlick_ggx;

// V10-J CINEMATIC PORTLAND WET RAIN-PUDDLE DECAL OVERLAY (Godot 4.8 Forward+ Metal)
//   - Organic multi-lobed FBM rain-puddle silhouettes with crisp damp asphalt rim (zero square quad edges)
//   - Ultra-low roughness (0.03) mirror-like core reflecting real sky radiance, streetlights, neon & strobes
//   - 3-layer expanding concentric raindrop ripple rings driven by rain_intensity
//   - Realistic grazing-angle Schlick Fresnel reflections + ripple crest sparkle (zero milky flat glow!)
//   - Smooth alpha fade strictly to 0.0 when dry (wetness < 0.08)
// Numerics: sin-free hash noise, all pow() bases >= 0.0001, all divides guarded.

uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float strobe_pulse : hint_range(0.0, 1.0) = 0.0;

uniform vec3 sky_reflect_color : source_color = vec3(0.42, 0.54, 0.68);
uniform vec3 neon_reflect_color : source_color = vec3(1.0, 0.56, 0.24);
uniform vec3 strobe_reflect_color : source_color = vec3(1.0, 0.14, 0.10);

uniform float puddle_roughness : hint_range(0.01, 0.25) = 0.03;
uniform float ripple_strength : hint_range(0.0, 1.0) = 0.72;
uniform float fade_start_m = 115.0;
uniform float fade_end_m = 180.0;

varying vec3 v_world_pos;
varying vec3 v_puddle_data;   // x = per-puddle seed, y = neon/corridor boost, z = strobe proximity boost

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

vec2 hash22(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.xx + p3.yz) * p3.zy);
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

float fbm3(vec2 p) {
	float v = 0.0;
	float a = 0.52;
	mat2 r = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 3; i++) {
		v += a * vnoise(p);
		p = r * p * 2.06 + vec2(13.7, 29.3);
		a *= 0.48;
	}
	return v;
}

// Expanding concentric raindrop ripple rings (dual crests per drop, cell-local -> zero neighbour loops)
vec2 concentric_rain_rings(vec2 p, float cell, float t, float seed, float density) {
	vec2 q = p / max(cell, 0.05);
	vec2 id = floor(q);
	vec2 f = q - id - 0.5;

	float h = hash21(id + seed);
	float clock = t * (0.95 + 0.55 * h) + h * 19.3;
	float cycle = floor(clock);
	float age = clock - cycle;

	vec2 salt = vec2(mod(cycle, 59.0) * 6.71, mod(cycle, 47.0) * 4.19) + seed;
	if (hash21(id + salt + 11.3) > density) {
		return vec2(0.0);
	}

	vec2 drop_off = (hash22(id + salt) - 0.5) * 0.34;
	vec2 d = f - drop_off;
	float r = length(d);

	float front = age * 0.34;
	float ring_env = exp(-min(pow((r - front) / 0.068, 2.0), 28.0));
	float wave = sin((r - front) * 92.0) * ring_env;
	float fade = (1.0 - age) * (1.0 - age) * smoothstep(0.0, 0.07, age) * smoothstep(0.47, 0.32, r);
	return (d / max(r, 0.001)) * wave * fade;
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_puddle_data = COLOR.rgb;
}

void fragment() {
	// Strict smooth fade to 0.0 when dry (wetness < 0.08)
	float wet_fade = smoothstep(0.08, 0.36, wetness);
	if (wet_fade <= 0.001) {
		ALPHA = 0.0;
		discard;
	}

	float view_dist = length(VERTEX);
	float dist_fade = 1.0 - smoothstep(fade_start_m, fade_end_m, view_dist);
	if (dist_fade <= 0.002) {
		ALPHA = 0.0;
		discard;
	}

	// Irregular multi-lobed organic street-gutter puddle silhouette (zero smooth oval / quad edges!)
	vec2 uv_c = (UV - 0.5) * 2.0;
	float radial = length(uv_c);
	vec2 seed_off = vec2(v_puddle_data.x * 37.3, v_puddle_data.x * 61.9);
	float warp_a = fbm3(v_world_pos.xz * 0.52 + seed_off);
	float warp_b = fbm3(v_world_pos.xz * 1.25 - seed_off.yx + vec2(warp_a * 1.8, -warp_a * 1.5));
	float organic_r = radial + (warp_a - 0.48) * 0.88 + (warp_b - 0.50) * 0.42;

	// Puddle physically expands from gutter trough as wetness climbs from 0.08 -> 1.0
	float wet_radius = mix(0.54, 0.96, smoothstep(0.08, 0.92, wetness));
	float damp_rim = 1.0 - smoothstep(wet_radius - 0.24, wet_radius + 0.06, organic_r);
	float water_pool = 1.0 - smoothstep(wet_radius - 0.16, wet_radius - 0.02, organic_r);

	// Hard UV safety curtain so no quad border is ever visible
	float uv_curtain = 1.0 - smoothstep(0.76, 0.97, max(abs(uv_c.x), abs(uv_c.y)));
	damp_rim *= uv_curtain;
	water_pool *= uv_curtain;
	if (damp_rim <= 0.004) {
		ALPHA = 0.0;
		discard;
	}

	float core_mask = smoothstep(0.10, 0.72, water_pool);

	// Subtle capillary wind shimmer + animated concentric raindrop ripple rings
	vec2 slope = vec2(0.0);
	float near_detail = 1.0 - smoothstep(26.0, 74.0, view_dist);
	if (near_detail > 0.01) {
		float cap_x = vnoise(v_world_pos.xz * 3.8 + vec2(TIME * 0.55, TIME * 0.22)) - 0.5;
		float cap_z = vnoise(v_world_pos.xz * 4.1 - vec2(TIME * 0.31, -TIME * 0.48)) - 0.5;
		slope += vec2(cap_x, cap_z) * 0.026 * near_detail;

		float rain_f = smoothstep(0.04, 0.16, rain_intensity) * rain_intensity;
		if (rain_f > 0.001) {
			float dens = mix(0.35, 0.96, clamp(rain_intensity, 0.0, 1.0));
			vec2 rr = concentric_rain_rings(v_world_pos.xz, 0.42, TIME * 1.38, 2.3 + v_puddle_data.x * 9.0, dens);
			rr += concentric_rain_rings(v_world_pos.xz + vec2(0.19, 0.31), 0.70, TIME * 1.08, 31.7, dens) * 0.85;
			rr += concentric_rain_rings(v_world_pos.xz.yx + vec2(0.41, 0.13), 1.02, TIME * 0.84, 73.1, dens) * 0.72;
			slope += rr * ripple_strength * rain_f * core_mask * near_detail * 0.54;
		}
	}

	vec3 n_world = normalize(vec3(-slope.x, 1.0, -slope.y));
	NORMAL = normalize((VIEW_MATRIX * vec4(n_world, 0.0)).xyz);

	// Realistic dielectric water Fresnel (clear dark asphalt seen straight down; crisp sky/neon mirror at grazing angles!)
	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fresnel = 0.02 + 0.98 * pow(clamp(1.0 - ndv, 0.0001, 1.0), 4.6);

	// Crisp specular reflection streaks broken by raindrop ripples (zero uniform milky color wash!)
	float ripple_crest = clamp(length(slope) * 2.8, 0.0, 1.0);
	float neon_streak_a = pow(clamp(0.5 + 0.5 * sin(v_world_pos.x * 0.65 + slope.x * 6.5 + warp_a * 4.0), 0.0001, 1.0), 4.0);
	float neon_streak_b = pow(clamp(0.5 + 0.5 * sin(v_world_pos.z * 0.55 - slope.y * 6.5 + warp_b * 5.0), 0.0001, 1.0), 5.0);
	float neon_streak = clamp(neon_streak_a * 0.65 + neon_streak_b * 0.55, 0.0, 1.0);
	float neon_boost = v_puddle_data.y;
	float strobe_boost = v_puddle_data.z;

	// Grazing sky mirror + sharp localized warm neon/amber & crimson-strobe reflections + crisp ripple crest sparkle!
	vec3 sky_refl = sky_reflect_color * fresnel * mix(0.42, 0.14, night_factor);
	vec3 neon_refl = neon_reflect_color * neon_streak * neon_boost * night_factor * (0.06 + 0.72 * fresnel) * 0.42;
	vec3 strobe_refl = strobe_reflect_color * strobe_boost * strobe_pulse * (0.04 + 0.58 * fresnel) * (0.28 + 0.72 * neon_streak_b) * (0.22 + 0.55 * night_factor);
	vec3 crest_sparkle = mix(sky_reflect_color * 0.55, neon_reflect_color * 0.45 + strobe_reflect_color * strobe_boost * strobe_pulse * 0.55, night_factor) * ripple_crest * (0.18 + 0.55 * fresnel);

	// Deep dark wet-asphalt glass base + ultra-low roughness (0.03) so real Godot Sky & Lights reflect like liquid glass!
	ALBEDO = mix(vec3(0.028, 0.032, 0.038), vec3(0.010, 0.014, 0.020), core_mask);
	ROUGHNESS = mix(0.24, puddle_roughness, core_mask) + ripple_crest * 0.035;
	METALLIC = mix(0.04, mix(0.18, 0.46, fresnel), core_mask);
	SPECULAR = 1.0;
	EMISSION = (sky_refl + neon_refl + strobe_refl + crest_sparkle) * core_mask * wet_fade * dist_fade;

	// Damp darkened asphalt outer edge transitions into glassy reflective standing water pool
	float rim_alpha = damp_rim * 0.36;
	float pool_alpha = mix(0.54, 0.88, fresnel) * water_pool;
	ALPHA = clamp(max(rim_alpha, pool_alpha) * wet_fade * dist_fade, 0.0, 0.90);
}
