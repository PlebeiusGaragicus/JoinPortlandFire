shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_disabled, shadows_disabled, fog_disabled;

// V10-N volumetric streetlamp light cone (one MultiMesh instance per PBOT cobra-head).
// Mesh: open truncated cone, lamp head at local y = 0, ground at local y = -cone_length.
// INSTANCE_CUSTOM: r = lamp colour (0 sodium amber .. 1 4000K LED), g = phase, b = brightness.
// Every edge fades to zero: the silhouette by Fresnel, both ends by height, the distance limit by
// fade_start_m / fade_end_m, and the near plane by camera distance.

uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float rain_fog_boost : hint_range(0.0, 1.0) = 0.0;
uniform float fog_density = 0.00004;          // Environment.fog_density, for matching extinction
uniform float intensity = 0.15;
uniform float cone_length = 8.2;
uniform float fade_start_m = 240.0;
uniform float fade_end_m = 340.0;

const vec3 SODIUM = vec3(1.0, 0.72, 0.34);
const vec3 LED_4000K = vec3(0.84, 0.92, 1.0);

varying vec3 v_local;
varying flat vec3 v_color;
varying flat float v_phase;

void vertex() {
	v_local = VERTEX;
	v_phase = INSTANCE_CUSTOM.g * 6.2831853;
	float cam_dist = distance(MODEL_MATRIX[3].xyz, CAMERA_POSITION_WORLD);
	float reach = (1.0 - smoothstep(fade_start_m, fade_end_m, cam_dist)) * exp(-cam_dist * fog_density);
	float night = smoothstep(0.08, 0.50, night_factor);
	float gain = intensity * INSTANCE_CUSTOM.b * night * reach * (1.0 + 1.6 * rain_fog_boost);
	v_color = mix(SODIUM, LED_4000K, INSTANCE_CUSTOM.r) * gain;
	if (gain < 0.0005) {
		VERTEX = vec3(0.0);                   // Collapse faded cones: no fragments at all
	}
}

void fragment() {
	float edge = pow(clamp(abs(dot(normalize(NORMAL), VIEW)), 0.0001, 1.0), 2.2);

	float t = clamp(-v_local.y / cone_length, 0.0, 1.0);
	float ends = smoothstep(0.0, 0.05, t) * smoothstep(0.0, 0.55, 1.0 - t);
	float falloff = mix(1.0, 0.30, sqrt(t));

	// Slow drifting mist, stronger in rain and fog; always within +/- 25 %
	float mist = sin(v_local.x * 1.7 + v_local.y * 0.9 + TIME * 0.35 + v_phase)
			* sin(v_local.z * 1.9 - v_local.y * 1.3 - TIME * 0.27 + v_phase * 1.7);
	mist = 1.0 + mist * mix(0.08, 0.25, rain_fog_boost);

	float near_fade = smoothstep(0.4, 4.5, length(VERTEX));
	ALBEDO = v_color * (edge * ends * falloff * mist * near_fade);
}
