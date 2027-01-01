shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// V7/V11-G3 AAA ZERO-REPETITION WEATHERED PORTLAND ASPHALT SHADER
// Eliminates visible tile repetition completely via rotated dual-scale world-space sampling,
// large-scale asphalt patchwork variation, tar-sealed crack veins, organic PNW rain puddles,
// expanding concentric raindrop ripple rings, and Cyberpunk wet-asphalt emergency lightbar strobe reflections!

uniform sampler2D asphalt_alb : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D asphalt_nor : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D asphalt_rgh : hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform vec3 road_tint : source_color = vec3(0.68, 0.70, 0.73);

// V11-G3 Wet-Asphalt Emergency Lightbar Strobe Reflections (zero extra lights / zero shadow cost!)
uniform vec3 strobe_pos_a = vec3(0.0, -9999.0, 0.0);
uniform vec3 strobe_col_a = vec3(1.0, 0.12, 0.08);
uniform float strobe_energy_a = 0.0;
uniform vec3 strobe_pos_b = vec3(0.0, -9999.0, 0.0);
uniform vec3 strobe_col_b = vec3(0.10, 0.45, 1.0);
uniform float strobe_energy_b = 0.0;
uniform float rain_ripple_time = 0.0;

varying vec3 v_world_pos;

float hash21(vec2 p) {
	p = fract(p * vec2(127.1, 311.7));
	p += dot(p, p + 34.23);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x),
		f.y
	);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.5;
	mat2 r = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 4; i++) {
		v += a * vnoise(p);
		p = r * p * 2.03 + vec2(17.1, 31.7);
		a *= 0.5;
	}
	return v;
}

// Single-layer expanding concentric raindrop ring gradient in tangent XY
vec2 rain_ring_layer(vec2 wp, float scale, float t_rip, float salt) {
	vec2 gp = wp * scale;
	vec2 cell = floor(gp);
	vec2 fl = fract(gp) - 0.5;
	float h0 = hash21(cell + vec2(salt, salt * 1.7));
	float h1 = hash21(cell + vec2(salt * 2.3 + 19.1, salt + 7.4));
	float phase = fract(t_rip * (1.05 + 0.35 * h0) + h1);
	vec2 drop_c = (vec2(h0, h1) - 0.5) * 0.44;
	vec2 rv = fl - drop_c;
	float d = length(rv);
	float ring_r = phase * 0.44;
	float dr = d - ring_r;
	float env = (1.0 - phase) * smoothstep(0.0, 0.08, phase) * exp(-dr * dr * 380.0);
	float slope = sin(dr * 46.0) * env;
	return (rv / max(d, 0.002)) * slope;
}

// Elongated view-aligned anisotropic wet-asphalt emergency strobe reflection streak
vec3 eval_strobe_reflection(vec3 wpos, vec3 to_cam, vec3 s_pos, vec3 s_col, float s_energy,
		float wet, float puddle, vec2 micro_n, vec2 rip_n, float grain_glint) {
	if (s_energy <= 0.001) {
		return vec3(0.0);
	}
	vec3 to_light = s_pos - wpos;
	float horiz_d2 = dot(to_light.xz, to_light.xz);
	if (horiz_d2 > 3844.0) { // > 62m early out
		return vec3(0.0);
	}

	float d_horiz = sqrt(horiz_d2);
	float h_light = max(to_light.y, 1.35);
	vec3 V = normalize(to_cam);
	vec3 L = normalize(vec3(to_light.x, h_light, to_light.z));
	vec3 H = normalize(V + L);

	// Perturbed surface normal combining wet asphalt aggregate & raindrop ripples
	vec2 n_xz = micro_n * mix(0.24, 0.06, puddle) + rip_n * 0.28;
	vec3 N = normalize(vec3(n_xz.x, 1.0, n_xz.y));

	// Camera-aligned horizontal basis on road plane: narrow laterally, elongated toward camera!
	vec2 fwd_xz = normalize(V.xz + vec2(1e-5, 0.0));
	vec2 right_xz = vec2(-fwd_xz.y, fwd_xz.x);
	vec2 dh = H.xz - N.xz * H.y;
	float h_lat = dot(dh, right_xz);
	float h_lon = dot(dh, fwd_xz);

	float ax = mix(0.22, 0.048, puddle); // crisp narrow streak laterally
	float ay = mix(0.58, 0.24, puddle);  // stretched liquid shimmer down the wet street
	float aniso_e = (h_lat * h_lat) / (ax * ax) + (h_lon * h_lon) / (ay * ay);
	float streak = exp(-aniso_e * 1.35);

	// Broad wet-film bounce pool directly around the apparatus
	float pool = exp(-horiz_d2 / 145.0) * 0.36;

	// Grazing-angle Schlick Fresnel boosts mirror-like street reflections looking down the boulevard
	float ndv = clamp(V.y, 0.0, 1.0);
	float fresnel = mix(0.32, 1.85, pow(1.0 - ndv, 3.0));

	float atten = (1.0 / (1.0 + horiz_d2 * 0.011)) * (1.0 - smoothstep(34.0, 62.0, d_horiz));
	float wet_vis = smoothstep(0.15, 0.52, wet) * mix(0.45, 1.38, puddle);

	float shimmer = (streak * fresnel * 1.55 + pool * 0.70) * grain_glint * wet_vis * atten * s_energy;
	vec3 raw = s_col * shimmer;
	// Soft knee preserves jewel-rich crimson & cobalt under ACES tonemapping
	return raw / (vec3(1.0) + raw * 0.32);
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	// Dual non-aligned rotated world-space UVs completely eliminate tile repetition down long straight boulevards!
	vec2 p = v_world_pos.xz;
	vec2 uv_a = p * 0.24;
	mat2 rot37 = mat2(vec2(0.7986, -0.6018), vec2(0.6018, 0.7986));
	vec2 uv_b = (rot37 * p) * 0.092 + vec2(0.37, 0.61);
	mat2 rot71 = mat2(vec2(0.3256, -0.9455), vec2(0.9455, 0.3256));
	vec2 uv_c = (rot71 * p) * 0.036 + vec2(0.19, 0.83);

	// Blend 3 non-periodic scales using organic macro noise weights!
	float blend_ab = fbm(p * 0.065);
	float macro_patch = fbm(p * 0.024 + vec2(5.2, 1.7));   // 40m-scale asphalt repaving / aging zones!
	float med_wear    = fbm(p * 0.14  + vec2(9.1, 3.4));   // 7m-scale aggregate wear variation!

	vec3 alb_a = texture(asphalt_alb, uv_a).rgb;
	vec3 alb_b = texture(asphalt_alb, uv_b).rgb;
	vec3 alb_c = texture(asphalt_alb, uv_c).rgb;
	vec3 alb = mix(mix(alb_a, alb_b, smoothstep(0.25, 0.75, blend_ab)), alb_c, 0.22);

	vec3 nor_a = texture(asphalt_nor, uv_a).rgb;
	vec3 nor_b = texture(asphalt_nor, uv_b).rgb;
	vec3 nor = normalize(mix(nor_a, nor_b, 0.42));

	float rgh_t = mix(texture(asphalt_rgh, uv_a).r, texture(asphalt_rgh, uv_b).r, 0.42);

	// Realistic weathered Portland road variation: subtle darker repaved patches & lighter sun-aged aggregate!
	float patch_tone = mix(0.76, 1.14, smoothstep(0.22, 0.78, macro_patch));
	float wear_tone  = mix(0.88, 1.08, med_wear);
	vec3 col = alb * road_tint * patch_tone * wear_tone;

	// Subtle glossy dark tar-sealed crack repair lines (authentic Pacific NW street maintenance!)
	float crack_f = abs(fbm(p * 0.28 + vec2(3.1, 7.9)) - 0.50);
	float tar_mask = (1.0 - smoothstep(0.002, 0.013, crack_f)) * smoothstep(0.42, 0.65, macro_patch);
	col = mix(col, vec3(0.055, 0.058, 0.065), tar_mask * 0.68);

	// Organic rain puddles & damp asphalt variation (shines realistically with SSR in PNW Rain!)
	float puddle_n = fbm(p * 0.11 + vec2(12.4, 8.2));
	float puddle_mask = smoothstep(0.44, 0.68, puddle_n) * smoothstep(0.22, 0.85, wetness);
	col *= mix(1.0, 0.64, wetness * 0.55 + puddle_mask * 0.45);

	// Expanding concentric raindrop ripple rings in puddles when wetness > 0.45
	vec2 rip_grad = vec2(0.0);
	float ripple_vis = 0.0;
	vec3 to_cam = CAMERA_POSITION_WORLD - v_world_pos;
	float cam_dist = length(to_cam);
	if (wetness > 0.45 && puddle_mask > 0.04 && cam_dist < 46.0) {
		float t_rip = rain_ripple_time > 0.0001 ? rain_ripple_time : TIME;
		float dist_fade = 1.0 - smoothstep(18.0, 44.0, cam_dist);
		ripple_vis = smoothstep(0.45, 0.88, wetness) * puddle_mask * dist_fade;
		vec2 r1 = rain_ring_layer(p, 1.55, t_rip, 3.1);
		vec2 r2 = rain_ring_layer(p + vec2(0.41, 0.73), 2.35, t_rip + 0.52, 11.7);
		rip_grad = (r1 + r2 * 0.78) * ripple_vis;
	}

	float dry_rgh = clamp(rgh_t * 0.88 + 0.10, 0.48, 0.94);
	dry_rgh = mix(dry_rgh, 0.24, tar_mask * 0.7);
	float wet_rgh = mix(0.32, 0.04, puddle_mask);

	// Blend puddle flat normal with live expanding concentric raindrop ripples
	vec3 puddle_nor = normalize(vec3(0.5 + rip_grad.x * 0.34, 0.5 + rip_grad.y * 0.34, 1.0));
	vec3 final_nor = mix(nor, puddle_nor, puddle_mask * 0.85);

	// Cyberpunk wet-asphalt anisotropic emergency lightbar strobe reflections (Engine 9 + PPB/AMR!)
	vec3 strobe_emit = vec3(0.0);
	if (wetness > 0.15 && (strobe_energy_a > 0.001 || strobe_energy_b > 0.001)) {
		vec2 micro_n = (nor.xy - vec2(0.5)) * 2.0;
		float grain_glint = mix(0.52, 1.32, clamp(1.0 - rgh_t * 0.55 + puddle_mask * 0.35, 0.0, 1.0));
		strobe_emit += eval_strobe_reflection(
			v_world_pos, to_cam, strobe_pos_a, strobe_col_a, strobe_energy_a,
			wetness, puddle_mask, micro_n, rip_grad, grain_glint
		);
		strobe_emit += eval_strobe_reflection(
			v_world_pos, to_cam, strobe_pos_b, strobe_col_b, strobe_energy_b,
			wetness, puddle_mask, micro_n, rip_grad, grain_glint
		);
	}

	ALBEDO = col;
	NORMAL_MAP = clamp(final_nor, vec3(0.0), vec3(1.0));
	NORMAL_MAP_DEPTH = mix(0.95, mix(0.20, 0.56, ripple_vis), puddle_mask);
	ROUGHNESS = mix(dry_rgh, wet_rgh, wetness);
	METALLIC = mix(0.02, 0.22 * puddle_mask + 0.06, wetness);
	EMISSION = strobe_emit;
}
