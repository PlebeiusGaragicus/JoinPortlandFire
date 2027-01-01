shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_disabled, shadows_disabled, fog_disabled;

// V10-N neon bounce pool: soft additive glow on sidewalk / asphalt under a lit storefront.
// Mesh: flat 2 x 2 quad (local x, z in -1..1), scaled per MultiMesh instance.
// COLOR: rgb = linear neon colour, a = brightness.
// INSTANCE_CUSTOM: r = phase, g = emergency pulse amount, b = ripple amount (1 road, lower on concrete).

uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float road_wetness : hint_range(0.0, 1.0) = 0.16;
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float fog_density = 0.00004;
uniform float intensity = 0.22;
uniform float wet_gain = 2.2;
uniform float fade_start_m = 210.0;
uniform float fade_end_m = 300.0;

varying vec2 v_disc;
varying vec2 v_world;
varying flat vec3 v_color;
varying flat vec2 v_anim;      // phase, ripple amount
varying flat float v_wet;

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

void vertex() {
	v_disc = VERTEX.xz;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xz;
	v_anim = vec2(INSTANCE_CUSTOM.r * 6.2831853, INSTANCE_CUSTOM.b);
	v_wet = smoothstep(0.20, 0.32, road_wetness);

	float cam_dist = distance(MODEL_MATRIX[3].xyz, CAMERA_POSITION_WORLD);
	float reach = (1.0 - smoothstep(fade_start_m, fade_end_m, cam_dist)) * exp(-cam_dist * fog_density);
	float pulse = mix(1.0, 0.55 + 0.45 * sin(TIME * 3.4 + v_anim.x), INSTANCE_CUSTOM.g);
	float gain = intensity * COLOR.a * smoothstep(0.08, 0.50, night_factor)
			* mix(1.0, wet_gain, v_wet) * reach * pulse;
	v_color = COLOR.rgb * gain;
	if (reach * night_factor < 0.001) {
		VERTEX = vec3(0.0);
	}
}

void fragment() {
	float ripple = v_wet * v_anim.y;

	// Wet film: two crossing wave trains bend the glow and make it shimmer
	vec2 wave = vec2(
		sin(v_world.y * 5.3 + TIME * 1.7 + v_anim.x) + sin(dot(v_world, vec2(3.1, 7.9)) - TIME * 2.3),
		sin(v_world.x * 4.7 - TIME * 1.5 + v_anim.x) + sin(dot(v_world, vec2(8.3, -2.7)) + TIME * 2.0));
	vec2 q = v_disc + wave * 0.022 * ripple;

	float body = clamp(1.0 - dot(q, q), 0.0, 1.0);
	body = body * body * (0.55 + 0.45 * body);
	// The unbent disc masks the result, so a wave can never push light onto the quad's edge
	float mask = smoothstep(0.0, 0.22, 1.0 - dot(v_disc, v_disc));
	float shimmer = 1.0 + 0.11 * (wave.x + wave.y) * ripple;

	// Raindrop rings, one per 0.55 m cell
	vec2 g = v_world / 0.55;
	vec2 cell = floor(g);
	float seed = hash21(cell);
	float age = fract(TIME * 1.3 + seed);
	float ring_d = length(fract(g) - 0.5) - age * 0.42;
	float ring = exp(-ring_d * ring_d * 900.0) * (1.0 - age);
	float px = max(fwidth(g.x), fwidth(g.y));
	shimmer += ring * 1.3 * rain_intensity * ripple * (1.0 - smoothstep(0.08, 0.25, px));

	// Wet asphalt reflects more at grazing angles
	float graze = pow(clamp(1.0 - abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0), 3.0);
	float fresnel = 1.0 + 0.8 * graze * v_wet;

	ALBEDO = v_color * (body * mask * max(shimmer, 0.0) * fresnel);
}
