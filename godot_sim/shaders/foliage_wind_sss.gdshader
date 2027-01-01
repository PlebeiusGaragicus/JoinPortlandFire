shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled, diffuse_burley, specular_schlick_ggx;

// V10 AAA PACIFIC NORTHWEST FOLIAGE SHADER (Godot 4.8 Forward+ Metal 4.0)
//   - Crisp alpha-to-coverage (ALPHA_ANTIALIASING_EDGE = 0.30) + ALPHA_SCISSOR_THRESHOLD = 0.42
//   - Multi-frequency Oregon wind sway (canopy cantilever + bough wave + leaf-tip flutter)
//     driven by TIME, MultiMesh world position, vertex height, and UV2.x flutter weights
//   - Physical backlit sun subsurface scattering (BACKLIGHT transmittance) so Portland sunlight
//     glows warmly emerald/gold through maples, oaks & firs and luminous sakura-pink through cherries
//   - Per-instance & per-cluster color/tone diversity (UV2.y + instance hash)
//   - Wet rain gloss darkening synced with WeatherLightingController.wet_terrain_shaders (`wetness`)
//
// Mesh Attribute Convention (exported by scripts/build_v10_hero_trees.py):
//   COLOR.rgb = Neutral greyscale baked canopy Ambient Occlusion (safe for StandardMaterial3D too!)
//   COLOR.a   = Subsurface transmittance mask (thin sunlit perimeter -> thicker inner boughs)
//   UV2.x     = Wind flutter weight (0.0 anchored trunk/stems -> 1.0 outer foliage tips)
//   UV2.y     = Per-cluster botanical hue/warmth seed (0.0..1.0)

uniform sampler2D albedo_tex    : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D normal_tex    : hint_normal,  filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D roughness_tex : hint_default_white, filter_linear_mipmap_anisotropic, repeat_disable;

uniform vec4  albedo_tint        : source_color = vec4(1.0, 1.0, 1.0, 1.0);
uniform float alpha_scissor      : hint_range(0.05, 0.95) = 0.42;
uniform float alpha_aa_edge      : hint_range(0.0, 0.95)  = 0.30;
uniform float normal_depth       : hint_range(0.0, 2.0)   = 0.42;
uniform float dry_roughness      : hint_range(0.45, 0.98) = 0.80;
uniform float ao_strength        : hint_range(0.0, 1.0)   = 0.42;

// Multi-frequency Oregon wind sway
uniform float wind_strength      : hint_range(0.0, 2.5)   = 0.35;
uniform float wind_speed         : hint_range(0.1, 3.0)   = 1.00;
uniform vec2  wind_direction     = vec2(0.82, 0.57);
uniform float canopy_height      : hint_range(1.0, 30.0)  = 11.0;

// Backlit sun subsurface scattering (transmittance)
uniform vec3  backlight_color    : source_color = vec3(0.68, 0.88, 0.22);
uniform float backlight_strength : hint_range(0.0, 3.0)   = 2.15;

// Per-tree & per-cluster botanical color variation
uniform vec3  hue_shift_warm     : source_color = vec3(1.07, 1.02, 0.89);
uniform vec3  hue_shift_cool     : source_color = vec3(0.92, 1.02, 1.04);
uniform float variation_strength : hint_range(0.0, 1.0)   = 0.34;

// Rain wetness darkening & wet specular gloss (matches weather_ctrl.wet_terrain_shaders!)
uniform float wetness            : hint_range(0.0, 1.0)   = 0.0;

varying float v_inst_hash;
varying float v_ao;
varying float v_cluster_var;
varying float v_sss_mask;
varying float v_height_norm;

float hash_vec3(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.x + p.y) * p.z);
}

void vertex() {
	vec3 inst_origin = MODEL_MATRIX[3].xyz;
	vec3 world_pos   = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float h_inst     = hash_vec3(floor(inst_origin * 2.0) * 0.5);

	// Graceful fallback if mesh lacks UV2 (default UV2 == (0,0) -> infer flutter from UV.y!)
	float has_uv2    = step(0.0001, UV2.x + UV2.y);
	float flut_w     = mix(smoothstep(0.10, 0.95, UV.y), clamp(UV2.x, 0.0, 1.0), has_uv2);
	float clust_seed = mix(fract(VERTEX.x * 3.17 + VERTEX.z * 5.23), UV2.y, has_uv2);

	v_inst_hash   = h_inst;
	v_ao          = COLOR.r;
	v_cluster_var = clust_seed;
	v_sss_mask    = clamp(COLOR.a, 0.45, 1.0);

	float h_norm = clamp(VERTEX.y / max(canopy_height, 1.0), 0.0, 1.45);
	v_height_norm = h_norm;

	if (wind_strength > 0.001) {
		vec2 wdir  = normalize(wind_direction + vec2(1e-5, 0.0));
		vec2 wperp = vec2(-wdir.y, wdir.x);
		float t = TIME * wind_speed;
		float tree_phase = h_inst * 6.2831853 + dot(inst_origin.xz, wdir) * 0.09;

		// Slow rolling Pacific NW gust envelope across the urban forest canopy
		float gust = 0.62 + 0.38 * sin(t * 0.44 + dot(inst_origin.xz, wdir) * 0.038);

		// 1. Primary whole-canopy cantilever sway (strictly anchored at Y = 0.000)
		float sway_w    = pow(clamp(h_norm, 0.0, 1.35), 1.65);
		float sway_a    = sin(t * 1.08 + tree_phase) * 0.65 + sin(t * 0.51 + tree_phase * 1.73) * 0.35;
		float sway_disp = sway_a * sway_w * gust * 0.36;

		// 2. Secondary bough rocking wave propagating through limbs
		float uv_tip     = smoothstep(0.12, 0.96, UV.y);
		float bough_w    = smoothstep(0.10, 0.85, h_norm) * mix(0.35, 1.0, flut_w);
		float bough_wave = sin(t * 2.25 + dot(world_pos.xz, wdir) * 0.42 + world_pos.y * 0.35 + tree_phase);
		float bough_perp = cos(t * 1.85 + dot(world_pos.xz, wperp) * 0.48 + tree_phase * 1.3);

		// 3. Fine high-frequency leaf-tip flutter (pinned at twig stems, crisp at outer tips)
		float tip_w      = smoothstep(0.06, 0.42, h_norm) * flut_w * mix(0.35, 1.0, uv_tip);
		float flut_phase = world_pos.x * 2.3 + world_pos.z * 1.9 + world_pos.y * 1.4 + clust_seed * 6.2831853;
		float flut_x     = sin(t * 4.70 + flut_phase) * 0.072 * tip_w;
		float flut_y     = cos(t * 5.40 + flut_phase * 1.27) * 0.050 * tip_w;
		float flut_z     = sin(t * 4.15 - flut_phase * 0.83) * 0.072 * tip_w;

		vec2 horiz_world =
			wdir  * (sway_disp + bough_wave * bough_w * 0.13 * gust) +
			wperp * (bough_perp * bough_w * 0.08 * gust) +
			vec2(flut_x, flut_z) * gust;

		float vert_world = flut_y * gust - abs(sway_disp) * 0.08 * sway_w;
		vec3 disp_world  = vec3(horiz_world.x, vert_world, horiz_world.y) * wind_strength;

		// Transform world-space wind displacement cheaply into local mesh space (uniform tree scale: transpose / s^2!)
		mat3 m3 = mat3(MODEL_MATRIX);
		float s2 = max(dot(m3[0], m3[0]), 0.0001);
		VERTEX += (transpose(m3) * disp_world) / s2;
	}
}

void fragment() {
	vec4 tex_alb = texture(albedo_tex, UV);
	float tex_rgh = texture(roughness_tex, UV).r;
	vec3 tex_nor = texture(normal_tex, UV).rgb;

	// Crisp alpha-scissor + hardware MSAA alpha-to-coverage anti-aliased botanical edges
	ALPHA = tex_alb.a * albedo_tint.a;
	ALPHA_SCISSOR_THRESHOLD = alpha_scissor;
	ALPHA_ANTIALIASING_EDGE = alpha_aa_edge;

	// Natural per-tree + per-branch hue/brightness variation & canopy crown sunlit gradient
	float var_mix     = fract(v_inst_hash * 1.6180339 + v_cluster_var * 0.52);
	vec3 tone_shift   = mix(hue_shift_cool, hue_shift_warm, var_mix);
	float tree_bright = mix(0.92, 1.08, fract(v_inst_hash * 4.173));
	float crown_sun   = mix(0.92, 1.07, smoothstep(0.18, 0.92, v_height_norm));

	vec3 col = tex_alb.rgb * albedo_tint.rgb;
	col *= mix(vec3(1.0), tone_shift * tree_bright, variation_strength) * crown_sun;

	// Wet Pacific NW rain gloss darkening + rich damp saturation boost
	float luma = dot(col, vec3(0.299, 0.587, 0.114));
	col = mix(vec3(luma), col, 1.0 + wetness * 0.18);
	col *= mix(1.0, 0.65, wetness);

	// Canopy interior Ambient Occlusion (volumetric depth without crushing outer conifers to black!)
	float canopy_ao = mix(1.0, clamp(v_ao, 0.64, 1.0), ao_strength);

	// Physical Backlit Sun Subsurface Scattering (keep conifer needles lush emerald, not pitch black!)
	float c_max     = max(tex_alb.r, max(tex_alb.g, tex_alb.b));
	float c_min     = min(tex_alb.r, min(tex_alb.g, tex_alb.b));
	float chroma    = c_max - c_min;
	float tex_luma  = dot(tex_alb.rgb, vec3(0.299, 0.587, 0.114));
	float blade_mask = clamp(smoothstep(0.03, 0.15, chroma) + smoothstep(0.42, 0.68, tex_luma), 0.52, 1.0);
	vec3 sss_tint   = mix(col * 1.25, backlight_color * (0.50 + 0.85 * tex_luma), 0.62);

	// Realistic botanical surface response: soft matte-waxy leaves when dry (zero cold plastic sky mirror!),
	// transitioning smoothly to rain-slicked glossy sheen when Portland rain falls!
	float base_rgh = clamp(mix(dry_roughness - 0.10, dry_roughness + 0.10, tex_rgh), 0.68, 0.94);

	ALBEDO = col;
	NORMAL_MAP = tex_nor;
	NORMAL_MAP_DEPTH = normal_depth;
	ROUGHNESS = mix(base_rgh, 0.62, wetness);
	METALLIC = 0.0;
	SPECULAR = mix(0.20, 0.24, wetness);
	AO = canopy_ao;
	AO_LIGHT_AFFECT = 0.50;
	BACKLIGHT = sss_tint * backlight_strength * blade_mask * v_sss_mask * mix(0.74, 1.0, canopy_ao);
}
