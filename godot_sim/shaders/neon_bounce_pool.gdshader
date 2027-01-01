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
uniform float intensity = 0.088;
uniform float wet_gain = 1.75;
uniform float fade_start_m = 210.0;
uniform float fade_end_m = 300.0;

varying vec2 v_disc;
varying vec2 v_world;
varying flat vec3 v_color;
varying flat vec2 v_anim;      // phase, ripple amount
varying flat float v_wet;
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

void vertex() {
	v_disc = VERTEX.xz;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xz;
	v_anim = vec2(INSTANCE_CUSTOM.r * 6.2831853, INSTANCE_CUSTOM.b);
	v_wet = smoothstep(0.20, 0.32, road_wetness);

	// Project horizontal view vector into quad-local XZ so anisotropic streaks align toward camera!
	vec2 to_cam_xz = CAMERA_POSITION_WORLD.xz - MODEL_MATRIX[3].xz;
	vec2 view_xz = normalize(to_cam_xz + vec2(1e-5, 0.0));
	vec2 ax_x = normalize(MODEL_MATRIX[0].xz + vec2(1e-5, 0.0));
	vec2 ax_z = normalize(MODEL_MATRIX[2].xz + vec2(1e-5, 0.0));
	v_view_local = normalize(vec2(dot(view_xz, ax_x), dot(view_xz, ax_z)) + vec2(1e-5, 0.0));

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

	// 1. View-aligned anisotropic wet-asphalt reflection streak (stretches toward camera!)
	vec2 v_dir = v_view_local;
	vec2 v_side = vec2(-v_dir.y, v_dir.x);
	vec2 aniso = vec2(dot(v_disc, v_side) * 1.48, dot(v_disc, v_dir) * 0.64);
	float core = exp(-dot(aniso, aniso) * 3.2);
	float edge_mask = smoothstep(0.0, 0.30, 1.0 - dot(v_disc, v_disc));

	// 2. Organic wet asphalt puddle & micro-aggregate breakup (eliminates solid painted ovals!)
	float puddle_macro = smoothstep(0.24, 0.74,
		0.58 * vnoise(v_world * 0.38) + 0.42 * vnoise(v_world * 1.15 + 7.3));
	float asphalt_grain = vnoise(v_world * 14.5) * 0.65 + vnoise(v_world * 34.0) * 0.35;
	float micro_glint = mix(0.22, 1.38, pow(clamp(asphalt_grain, 0.0001, 1.0), 2.3));
	float surface_breakup = mix(0.26, 1.0, puddle_macro) * micro_glint;

	// 3. Wet film wave shimmer + concentric raindrop rings
	vec2 wave = vec2(
		sin(v_world.y * 6.1 + TIME * 1.9 + v_anim.x),
		sin(v_world.x * 5.7 - TIME * 1.7 + v_anim.x));
	vec2 g = v_world / 0.52;
	float seed = hash21(floor(g));
	float age = fract(TIME * 1.35 + seed);
	float ring_d = length(fract(g) - 0.5) - age * 0.42;
	float ring = exp(-ring_d * ring_d * 850.0) * (1.0 - age) * rain_intensity * ripple;
	float px = max(fwidth(g.x), fwidth(g.y));
	float shimmer = (1.0 + 0.14 * (wave.x + wave.y) * ripple) + ring * 1.6 * (1.0 - smoothstep(0.08, 0.25, px));

	// 4. Grazing-angle Schlick Fresnel (subtle straight down, liquid neon mirror looking down-street!)
	float ndv = clamp(abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0);
	float fresnel = mix(0.20, 1.50, pow(1.0 - ndv, 3.4)) * mix(0.45, 1.0, v_wet);

	// 5. Soft per-channel saturation knee so cyan/red/amber stay jewel-saturated under ACES!
	vec3 raw = v_color * (core * edge_mask * surface_breakup * max(shimmer, 0.0) * fresnel);
	ALBEDO = raw / (vec3(1.0) + raw * 0.42);
}
