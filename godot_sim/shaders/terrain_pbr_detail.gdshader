shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// V6 AAA WORLD-SPACE MULTI-LAYER PBR TERRAIN SHADER (Grass + Damp Oregon Dirt/Mulch + Concrete Driveways!)
// Replaces blurry raw satellite photos up close with crisp 3D normal-mapped PNW lawns, rich soil/mulch,
// and textured driveways while preserving exact PortlandMaps parcel layout from Superman sky view!

uniform sampler2D ortho_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D grass_alb : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D grass_nor : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D dirt_alb  : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D dirt_nor  : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D conc_alb  : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D conc_nor  : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform float uv_scale_detail = 0.28;

varying vec3 v_world_pos;

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec3 ortho = texture(ortho_tex, UV).rgb;
	float luma = dot(ortho, vec3(0.299, 0.587, 0.114));

	// Dual-scale world-space meter UVs eliminate visible tiling completely!
	vec2 uv_near = v_world_pos.xz * uv_scale_detail;
	vec2 uv_far  = v_world_pos.xz * (uv_scale_detail * 0.23) + vec2(0.37, 0.71);
	float patch_n = vnoise(v_world_pos.xz * 0.09);
	float micro_n = vnoise(v_world_pos.xz * 0.55);

	// Classify real PortlandMaps ortho into Lush Pacific NW Green Grass vs Rich Dark Oregon Soil/Mulch vs Concrete Driveways!
	float sat = max(ortho.r, max(ortho.g, ortho.b)) - min(ortho.r, min(ortho.g, ortho.b));
	float is_pavement = smoothstep(0.08, 0.02, sat) * smoothstep(0.28, 0.52, luma);
	// Most non-pavement residential lots in Portland are lush green lawns + dark damp garden soil/mulch beds!
	float w_conc = clamp(is_pavement * 0.92, 0.0, 0.92);
	float veg_space = 1.0 - w_conc;
	float dirt_patch = smoothstep(0.56, 0.82, patch_n) * 0.65 + smoothstep(0.24, 0.10, luma) * 0.35;
	float w_dirt = clamp(veg_space * dirt_patch * 0.42, 0.0, 0.48);
	float w_grass = max(0.0, 1.0 - w_conc - w_dirt);

	// Sample real Poly Haven + procedural PBR detail albedos & normals (rich Pacific NW emerald lawn + dark Oregon loam!)
	vec3 g_raw = mix(texture(grass_alb, uv_near).rgb, texture(grass_alb, uv_far).rgb, 0.38);
	vec3 g_col = g_raw * vec3(0.58, 0.94, 0.46) * (0.88 + 0.24 * patch_n);
	vec3 d_col = mix(texture(dirt_alb,  uv_near * 1.15).rgb, texture(dirt_alb, uv_far).rgb, 0.35) * vec3(0.88, 0.82, 0.76);
	vec3 c_col = mix(texture(conc_alb,  uv_near * 0.90).rgb, texture(conc_alb, uv_far).rgb, 0.35) * vec3(0.76, 0.77, 0.76);

	vec3 g_n = texture(grass_nor, uv_near).rgb;
	vec3 d_n = texture(dirt_nor,  uv_near * 1.15).rgb;
	vec3 c_n = texture(conc_nor,  uv_near * 0.90).rgb;

	vec3 detail_alb = g_col * w_grass + d_col * w_dirt + c_col * w_conc;
	// Modulate cleanly with real Portland aerial luminance so real lot shadows, gardens & walkways read accurately!
	vec3 macro_tint = vec3(clamp(0.72 + luma * 0.62, 0.62, 1.18));
	vec3 close_col = detail_alb * macro_tint * (0.92 + 0.16 * micro_n);

	float cam_dist = length(CAMERA_POSITION_WORLD - v_world_pos);
	float close_blend = 1.0 - smoothstep(55.0, 320.0, cam_dist);

	// Blend crisp PBR Grass/Dirt/Concrete close up -> rich lush PNW aerial mosaic from Superman sky view!
	vec3 far_col = mix(ortho * vec3(0.86, 1.04, 0.82), detail_alb * macro_tint, 0.62);
	vec3 final_alb = mix(far_col, close_col, close_blend);
	// Wet rain darkens damp dirt, grass, and concrete realistically!
	final_alb *= mix(1.0, 0.74, wetness * (0.45 + 0.55 * w_dirt + 0.45 * w_conc));

	vec3 blended_nor = normalize(g_n * w_grass + d_n * w_dirt + c_n * w_conc);

	ALBEDO = final_alb;
	NORMAL_MAP = blended_nor;
	NORMAL_MAP_DEPTH = mix(0.35, 1.15, close_blend);
	float base_rough = w_grass * 0.86 + w_dirt * 0.92 + w_conc * 0.80;
	ROUGHNESS = mix(base_rough, 0.18 + 0.25 * w_grass, wetness);
	METALLIC = mix(0.0, 0.10 * w_conc, wetness);
}
