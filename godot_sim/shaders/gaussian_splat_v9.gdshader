shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, unshaded, shadows_disabled;

// 3D GAUSSIAN SPLATS (one MultiMesh instance = one Gaussian), driven by gaussian_splat_loader.gd.
//   MODEL_MATRIX     position + rotation * diag(sigma_x, sigma_y, sigma_z), i.e. one model unit = one sigma
//   INSTANCE_CUSTOM  vec4(r, g, b, opacity), colour in sRGB display space as trained
//   VERTEX.xy        quad corner in -1..1 (QuadMesh of size 2 x 2)
// The instances must already be ordered back to front: nothing here writes depth.

const float QUAD_SIGMA = 2.6;        // the quad reaches this many sigma from the centre
const float FALLOFF = 6.5;           // about QUAD_SIGMA squared, so r = 1 is the 2.6 sigma rim
const float EDGE_VALUE = 0.0387742;  // exp(-0.5 * FALLOFF), subtracted so the falloff ends at exactly zero
const float MIN_ALPHA = 0.012;
const float PIXEL_VARIANCE = 0.3;    // px^2 low-pass from the reference rasteriser, stops thin splats shimmering
const float MAX_RADIUS_PX = 1400.0;  // caps the fill cost of a splat right in front of the camera
const float MIN_VIEW_DEPTH = 0.08;   // metres

uniform float brightness : hint_range(0.0, 4.0) = 1.0;
// Pulls the depth test (not the picture) towards the camera, so a scanned wall wins over the modelled wall
// it coincides with instead of z-fighting it.
uniform float depth_bias_m : hint_range(0.0, 1.0) = 0.10;

varying vec2 v_local;
varying flat vec4 v_color;

vec3 srgb_to_linear(vec3 c) {
	c = clamp(c, vec3(0.0), vec3(1.0));
	return mix(pow((c + vec3(0.055)) / 1.055, vec3(2.4)), c / 12.92, lessThan(c, vec3(0.04045)));
}

void vertex() {
	v_local = VERTEX.xy;
	v_color = vec4(srgb_to_linear(INSTANCE_CUSTOM.rgb) * brightness, clamp(INSTANCE_CUSTOM.a, 0.0, 1.0));

	mat4 to_view = VIEW_MATRIX * MODEL_MATRIX;
	vec3 center = to_view[3].xyz;
	float depth = -center.z;

	if (depth < MIN_VIEW_DEPTH || v_color.a < MIN_ALPHA) {
		POSITION = vec4(0.0, 0.0, 2.0, 1.0);   // all four corners outside the clip volume
	} else {
		// Each ellipsoid axis projected to pixels with the perspective Jacobian at the centre.
		vec2 focal = vec2(PROJECTION_MATRIX[0][0], PROJECTION_MATRIX[1][1]) * VIEWPORT_SIZE * 0.5;
		vec2 slope = center.xy / depth;
		vec2 ax = focal * (to_view[0].xy + slope * to_view[0].z) / depth;
		vec2 ay = focal * (to_view[1].xy + slope * to_view[1].z) / depth;
		vec2 az = focal * (to_view[2].xy + slope * to_view[2].z) / depth;

		// Screen-space covariance [[a, b], [b, c]] and its closed-form eigen decomposition.
		float a = ax.x * ax.x + ay.x * ay.x + az.x * az.x + PIXEL_VARIANCE;
		float b = ax.x * ax.y + ay.x * ay.y + az.x * az.y;
		float c = ax.y * ax.y + ay.y * ay.y + az.y * az.y + PIXEL_VARIANCE;
		float mid = 0.5 * (a + c);
		float half_diff = 0.5 * (a - c);
		float spread = sqrt(half_diff * half_diff + b * b);
		float major = mid + spread;
		float minor = max(mid - spread, PIXEL_VARIANCE);

		// Of the two equivalent eigenvector forms, take the one that cannot cancel to zero.
		vec2 dir = vec2(1.0, 0.0);
		if (spread > 1e-5 * mid) {
			dir = half_diff >= 0.0 ? vec2(half_diff + spread, b) : vec2(b, spread - half_diff);
			dir = normalize(dir);
		}
		float major_px = min(QUAD_SIGMA * sqrt(major), MAX_RADIUS_PX);
		float minor_px = min(QUAD_SIGMA * sqrt(minor), MAX_RADIUS_PX);
		vec2 offset_px = dir * (v_local.x * major_px) + vec2(-dir.y, dir.x) * (v_local.y * minor_px);

		vec4 clip = PROJECTION_MATRIX * vec4(center, 1.0);
		float pull = min(depth_bias_m, 0.5 * depth);
		vec4 near_clip = PROJECTION_MATRIX * vec4(center * (1.0 - pull / depth), 1.0);
		clip.xy += offset_px / (VIEWPORT_SIZE * 0.5) * clip.w;
		clip.z = near_clip.z / near_clip.w * clip.w;
		POSITION = clip;
	}
}

void fragment() {
	float w = exp(-0.5 * dot(v_local, v_local) * FALLOFF);
	w = max(w - EDGE_VALUE, 0.0) / (1.0 - EDGE_VALUE);
	float alpha = v_color.a * w;
	if (alpha < MIN_ALPHA) {
		discard;
	}
	ALBEDO = v_color.rgb;
	ALPHA = alpha;
}
