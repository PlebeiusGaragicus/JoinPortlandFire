shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// V9 WORLD-SPACE TERRAIN DETAIL (grass / forest loam + moss / garden soil / scored concrete)
// The aerial photo covers the outer city at only ~2 m per pixel, so here it steers land cover, hue and brightness,
// while all close-up detail comes from world-space PBR layers. Each layer is sampled twice at unrelated rotations and
// scales and mixed by noise, so no tile grid shows from the street or from the air.
//
// Detail fades by on-screen pixel footprint towards each texture's mean color. That keeps the ground free of shimmer
// even when the detail textures are imported without mipmaps.

uniform sampler2D ortho_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D grass_alb : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D grass_nor : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D dirt_alb  : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D dirt_nor  : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D conc_alb  : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D conc_nor  : hint_normal,  filter_linear_mipmap_anisotropic, repeat_enable;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
// Detail tiles per metre. Values below min_detail_scale are raised to it, so the outer city matches the 400 m core.
uniform float uv_scale_detail = 0.30;
uniform float min_detail_scale = 0.30;
uniform float normal_strength : hint_range(0.0, 2.0) = 1.0;

// Linear-space mean colors of the three albedo textures (measured); detail is applied relative to these.
uniform vec3 grass_mean = vec3(0.3199, 0.2360, 0.1062);
uniform vec3 dirt_mean = vec3(0.0495, 0.0266, 0.0114);
uniform vec3 conc_mean = vec3(0.2165, 0.1781, 0.1362);

varying vec3 v_world_pos;
varying vec3 v_world_nrm;

const mat2 ROT37 = mat2(vec2(0.7986, 0.6018), vec2(-0.6018, 0.7986));
const mat2 ROT71 = mat2(vec2(0.3256, 0.9455), vec2(-0.9455, 0.3256));
const vec3 LUMA = vec3(0.299, 0.587, 0.114);

float hash21(vec2 p) {
	p = fract(p * vec2(0.12334, 0.45621));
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

// Two rotated octaves, range 0..1
float fbm2(vec2 p) {
	return 0.64 * vnoise(p) + 0.36 * vnoise(ROT37 * p * 2.13 + vec2(17.1, 31.7));
}

// Tangent-space XY in UV axes. Green is flipped because texture-up is -V.
vec2 unpack_slope(vec3 n) {
	vec2 s = n.xy * 2.0 - 1.0;
	return vec2(s.x, -s.y);
}

// One material layer: albedo relative to its mean in `rel`, world XZ bump in `bump`. Two unrelated placements of the
// texture are chosen by `pick`, and only the ones that contribute are sampled. Gradients are passed in explicitly so
// sampling inside branches stays well-defined.
void sample_layer(sampler2D alb, sampler2D nor, vec2 p, vec2 gx, vec2 gy, float s, float pick, vec3 mean_col,
		out vec3 rel, out vec2 bump) {
	rel = vec3(0.0);
	bump = vec2(0.0);
	if (pick < 0.995) {
		vec2 uv = p * s;
		rel += textureGrad(alb, uv, gx * s, gy * s).rgb * (1.0 - pick);
		bump += unpack_slope(textureGrad(nor, uv, gx * s, gy * s).rgb) * (1.0 - pick);
	}
	if (pick > 0.005) {
		float s2 = s * 0.71;
		vec2 uv = ROT37 * p * s2 + vec2(0.37, 0.71);
		vec2 rx = ROT37 * gx * s2;
		vec2 ry = ROT37 * gy * s2;
		rel += textureGrad(alb, uv, rx, ry).rgb * pick;
		bump += (unpack_slope(textureGrad(nor, uv, rx, ry).rgb) * ROT37) * pick;
	}
	rel /= mean_col;
}

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_world_nrm = MODEL_NORMAL_MATRIX * NORMAL;
}

void fragment() {
	vec2 p = v_world_pos.xz;
	vec3 wn = normalize(v_world_nrm);
	float cam_dist = length(CAMERA_POSITION_WORLD - v_world_pos);

	// Metres of ground per screen pixel (geometric mean of both screen axes)
	vec2 gx = dFdx(p);
	vec2 gy = dFdy(p);
	float footprint = sqrt(max(length(gx) * length(gy), 1e-10));
	float fine_k = 1.0 - smoothstep(0.025, 0.22, footprint);
	float mid_k = 1.0 - smoothstep(0.12, 1.10, footprint);

	// ---- World-space variation, from park-sized to clump-sized -----------------------------------------------------
	float n_park = vnoise(ROT37 * p * 0.0125 + vec2(3.7, 9.1));
	float n_lawn = fbm2(p * 0.066 + vec2(41.0, 7.0));
	float n_clump = fbm2(ROT71 * p * 0.47);
	float n_grit = 0.5;
	if (mid_k > 0.0) {
		n_grit = mix(0.5, vnoise(p * 2.9), mid_k);
	}

	// ---- Land cover from the aerial photo ---------------------------------------------------------------------------
	vec3 ortho = texture(ortho_tex, UV).rgb;
	float luma = dot(ortho, LUMA);
	float o_max = max(ortho.r, max(ortho.g, ortho.b));
	float o_min = min(ortho.r, min(ortho.g, ortho.b));
	float rel_sat = (o_max - o_min) / max(o_max, 0.001);
	float veg = (2.0 * ortho.g - ortho.r - ortho.b) / max(ortho.r + ortho.g + ortho.b, 0.001);
	float slope = clamp(1.0 - wn.y, 0.0, 1.0);

	// Noise on the thresholds gives soil and lawn crisp, irregular edges; paving gets only a trace of it
	float edge = (n_clump - 0.5) * 0.16 + (n_grit - 0.5) * 0.06;
	float flat_k = 1.0 - smoothstep(0.012, 0.050, slope);
	float w_conc = (1.0 - smoothstep(0.09, 0.19, rel_sat))
			* smoothstep(0.27, 0.46, luma + edge * 0.25)
			* (1.0 - smoothstep(0.03, 0.08, veg)) * flat_k;

	// Dark green photo areas and steep ground (Mt. Tabor, Laurelhurst bowls) read as conifer forest floor
	float canopy = (1.0 - smoothstep(0.045, 0.130, luma)) * smoothstep(-0.02, 0.05, veg);
	float steep = smoothstep(0.010, 0.060, slope + (n_lawn - 0.5) * 0.020);
	float forest = clamp(max(steep * 0.85, canopy * 0.65), 0.0, 1.0) * (1.0 - w_conc);

	float beds = smoothstep(0.58, 0.74, n_lawn + edge * 1.5) * 0.46;
	float shade_soil = (1.0 - smoothstep(0.04, 0.14, luma)) * 0.22;
	float loam = forest * smoothstep(0.36, 0.60, n_clump * 0.55 + n_lawn * 0.45) * 0.80;
	float w_dirt = clamp(max(beds + shade_soil, loam) * (1.0 - smoothstep(0.08, 0.20, veg) * 0.7), 0.0, 0.85);

	// ---- Detail layers ----------------------------------------------------------------------------------------------
	float s = max(uv_scale_detail, min_detail_scale);
	float pick = smoothstep(0.42, 0.58, n_clump * 0.6 + n_lawn * 0.4);

	vec3 w = vec3((1.0 - w_conc) * (1.0 - w_dirt), (1.0 - w_conc) * w_dirt, w_conc);
	vec3 g_rel = vec3(1.0);
	vec3 d_rel = vec3(1.0);
	vec3 c_rel = vec3(1.0);
	vec2 g_s = vec2(0.0);
	vec2 d_s = vec2(0.0);
	vec2 c_s = vec2(0.0);
	float g_mid = 1.0;
	if (fine_k > 0.0) {
		if (w.x > 0.004) {
			sample_layer(grass_alb, grass_nor, p, gx, gy, s, pick, grass_mean, g_rel, g_s);
			g_rel = mix(vec3(1.0), g_rel, fine_k);
		}
		if (w.y > 0.004) {
			sample_layer(dirt_alb, dirt_nor, p, gx, gy, s * 1.15, pick, dirt_mean, d_rel, d_s);
			d_rel = mix(vec3(1.0), d_rel, fine_k);
		}
		if (w.z > 0.004) {
			sample_layer(conc_alb, conc_nor, p, gx, gy, s * 0.90, pick, conc_mean, c_rel, c_s);
			c_rel = mix(vec3(1.0), c_rel, fine_k);
		}
	}
	if (mid_k > 0.0 && w.x > 0.004) {
		float sm = s * 0.137;
		vec3 m = textureGrad(grass_alb, ROT71 * p * sm + vec2(0.19, 0.83), ROT71 * gx * sm, ROT71 * gy * sm).rgb;
		g_mid = mix(1.0, dot(m / grass_mean, vec3(0.3333)), mid_k);
	}

	float g_h = dot(g_rel, vec3(0.3333));
	float d_h = dot(d_rel, vec3(0.3333));
	float c_h = dot(c_rel, vec3(0.3333));

	// Height-aware blend: blades overlap soil and concrete edges instead of cross-fading through them
	vec3 hw = w + clamp(vec3(g_h, d_h, c_h) - 1.0, vec3(-0.6), vec3(0.6)) * 0.35 * step(vec3(0.004), w);
	float top = max(hw.x, max(hw.y, hw.z)) - mix(0.50, 0.16, fine_k);
	hw = max(hw - vec3(top), vec3(0.0)) * step(vec3(0.004), w);
	w = hw / max(hw.x + hw.y + hw.z, 0.0001);

	// ---- Material colors (linear) -----------------------------------------------------------------------------------
	vec3 lawn = mix(vec3(0.058, 0.094, 0.027), vec3(0.096, 0.126, 0.043), smoothstep(0.30, 0.70, n_lawn));
	lawn = mix(lawn, vec3(0.150, 0.142, 0.062), smoothstep(0.58, 0.82, n_park) * 0.45);   // drier summer turf
	vec3 moss = mix(vec3(0.042, 0.070, 0.016), vec3(0.082, 0.104, 0.022), n_clump);
	vec3 green = mix(lawn, moss, forest * 0.85);
	// Keep the blade-to-blade contrast of the texture but only a little of its straw hue
	vec3 g_col = green * mix(vec3(g_h), g_rel, 0.30) * mix(1.0, g_mid, 0.45);

	vec3 soil = mix(vec3(0.056, 0.043, 0.030), vec3(0.038, 0.031, 0.021), forest);
	vec3 d_col = soil * mix(vec3(d_h), d_rel, 0.4) * (0.80 + 0.40 * n_clump);
	d_col = mix(d_col, moss * d_h, forest * smoothstep(0.50, 0.72, n_clump) * 0.55);

	vec3 c_col = vec3(0.140, 0.136, 0.127) * mix(vec3(c_h), c_rel, 0.5) * (0.86 + 0.28 * n_lawn);
	// Tooled control joints every 1.5 m, widened to at least a pixel and faded out before they can alias
	vec2 jd = abs(fract(p / 1.5) - 0.5) * 1.5;
	float joint_w = max(0.007, footprint * 0.7);
	float joint = (1.0 - smoothstep(joint_w * 0.5, joint_w, 0.75 - max(jd.x, jd.y))) * (0.007 / joint_w) * fine_k;
	c_col *= 1.0 - 0.55 * joint;

	vec3 detail = g_col * w.x + d_col * w.y + c_col * w.z;
	detail *= (0.90 + 0.20 * n_park) * (0.94 + 0.12 * n_grit);

	// ---- Tie back to the photo --------------------------------------------------------------------------------------
	// Nearby the photo only nudges brightness; from the air it takes over so blocks, lots and parks stay legible.
	float photo_gain = mix(clamp(0.74 + luma * 1.10, 0.74, 1.22), 1.0, w.z * 0.8);
	vec3 photo = ortho * mix(vec3(1.0), vec3(0.86, 1.04, 0.80), 1.0 - w_conc);
	float far_k = smoothstep(90.0, 750.0, cam_dist) * 0.58;
	vec3 alb = mix(detail * photo_gain, photo, far_k);

	float soak = wetness * (0.40 + 0.45 * w.y + 0.40 * w.z);
	alb *= 1.0 - 0.34 * soak;

	// ---- Normals: built in world space, so they do not depend on mesh tangents --------------------------------------
	vec2 bump = (g_s * 1.15 * w.x + d_s * 1.50 * w.y + c_s * 0.80 * w.z) * fine_k * normal_strength;
	vec3 wn_d = normalize(wn + vec3(bump.x, 0.0, bump.y));
	NORMAL = normalize((VIEW_MATRIX * vec4(wn_d, 0.0)).xyz);

	// ---- Surface ----------------------------------------------------------------------------------------------------
	float dry = w.x * 0.90 + w.y * 0.94 + w.z * 0.82;
	float wet = w.x * 0.48 + w.y * 0.36 + w.z * 0.22;
	ALBEDO = clamp(alb, vec3(0.0), vec3(1.0));
	ROUGHNESS = clamp(mix(dry, wet, wetness), 0.05, 1.0);
	METALLIC = 0.0;
	SPECULAR = mix(0.28, 0.50, max(w.z, wetness));
	AO = mix(1.0, clamp(0.55 + 0.45 * (g_h * w.x + d_h * w.y + w.z), 0.0, 1.0), 0.6 * fine_k);
	AO_LIGHT_AFFECT = 0.25;
}
