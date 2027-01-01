shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_back, shadows_disabled, fog_disabled;

// V10-N volumetric streetlamp light cone (one MultiMesh instance per PBOT cobra-head).
// Soft feathery Blade Runner / Cyberpunk volumetric mist cone (single-sided cull_back + depth fade + pow 3.8 Fresnel).

uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float rain_fog_boost : hint_range(0.0, 1.0) = 0.0;
uniform float fog_density = 0.00004;          // Environment.fog_density, for matching extinction
uniform float intensity = 0.055;
uniform float cone_length = 8.2;
uniform float fade_start_m = 200.0;
uniform float fade_end_m = 320.0;

// Rich cinematic Cyberpunk palette: deep warm sodium amber vs moody rain-cool LED
const vec3 SODIUM    = vec3(1.00, 0.54, 0.16);
const vec3 LED_4000K = vec3(0.58, 0.82, 1.00);

varying vec3 v_local;
varying flat vec3 v_color;
varying flat float v_phase;

void vertex() {
	v_local = VERTEX;
	v_phase = INSTANCE_CUSTOM.g * 6.2831853;
	float cam_dist = distance(MODEL_MATRIX[3].xyz, CAMERA_POSITION_WORLD);
	float reach = (1.0 - smoothstep(fade_start_m, fade_end_m, cam_dist)) * exp(-cam_dist * min(fog_density, 0.00035));
	float night = smoothstep(0.08, 0.50, night_factor);
	float gain = intensity * INSTANCE_CUSTOM.b * night * reach * (1.0 + 0.95 * rain_fog_boost);
	v_color = mix(SODIUM, LED_4000K, INSTANCE_CUSTOM.r) * gain;
	if (gain < 0.0005) {
		VERTEX = vec3(0.0);                   // Collapse faded cones: no fragments at all
	}
}

void fragment() {
	// 1. Soft depth-buffer intersection fade so cones never slice harshly into buildings/ground
	float raw_d = textureLod(depth_tex, SCREEN_UV, 0.0).r;
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, max(raw_d, 1e-6), 1.0);
	float scene_z = sv.z / sv.w;
	float soft_depth = clamp((VERTEX.z - scene_z) / 1.4, 0.0, 1.0);

	// 2. Steep Fresnel rim dissolution (pow 3.8 eliminates hard paper-megaphone cone silhouette!)
	float ndv = clamp(abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0);
	float edge = pow(ndv, 3.8);

	// 3. Smooth inverse-square axial falloff + soft apex transition
	float t = clamp(-v_local.y / cone_length, 0.0, 1.0);
	float apex = smoothstep(0.0, 0.22, t);
	float base = pow(clamp(1.0 - t, 0.0001, 1.0), 1.85);
	float axial = apex * base * exp(-t * 2.2);

	// 4. Concentrated warm Mie scatter halo right near the lamp head
	float lamp_halo = exp(-t * 9.5) * pow(ndv, 1.8) * 1.45;

	// 5. Animated diagonal rain-curtain shimmer passing through the beam
	float drift = sin(v_local.x * 2.4 + v_local.y * 1.6 + TIME * 1.8 + v_phase)
			* sin(v_local.z * 2.7 - v_local.y * 2.1 - TIME * 2.6 + v_phase * 1.7);
	float rain_shimmer = 1.0 + drift * mix(0.06, 0.34, rain_fog_boost);

	float near_fade = smoothstep(0.8, 5.5, length(VERTEX));
	float vol = (edge * axial + lamp_halo) * rain_shimmer * near_fade * soft_depth;
	ALBEDO = v_color * vol;
}
