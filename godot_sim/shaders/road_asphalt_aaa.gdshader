shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// V7 AAA ZERO-REPETITION WEATHERED PORTLAND ASPHALT SHADER
// Eliminates visible tile repetition completely via rotated dual-scale world-space sampling,
// large-scale asphalt patchwork variation, tar-sealed crack veins, and organic PNW rain puddles!

uniform sampler2D asphalt_alb : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D asphalt_nor : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D asphalt_rgh : hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform vec3 road_tint : source_color = vec3(0.68, 0.70, 0.73);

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

	float dry_rgh = clamp(rgh_t * 0.88 + 0.10, 0.48, 0.94);
	dry_rgh = mix(dry_rgh, 0.24, tar_mask * 0.7);
	float wet_rgh = mix(0.32, 0.04, puddle_mask);

	ALBEDO = col;
	NORMAL_MAP = mix(nor, vec3(0.5, 0.5, 1.0), puddle_mask * 0.85);
	NORMAL_MAP_DEPTH = mix(0.95, 0.20, puddle_mask);
	ROUGHNESS = mix(dry_rgh, wet_rgh, wetness);
	METALLIC = mix(0.02, 0.22 * puddle_mask + 0.06, wetness);
}
