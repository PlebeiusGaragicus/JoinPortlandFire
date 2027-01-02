shader_type canvas_item;

// NEON-ATMOSPHERE CINEMA 3M SCOTT AV-3000 HT / MSA G1 FIRST-PERSON SCBA MASK VISOR
// Full-screen canvas_item overlay rendered OVER the 3D Metal 4.0 viewport.
// HDR-safe on BOTH Forward+ HDR 2D (Metal 4.0) AND Compatibility WebGL2 (no HDR):
//   procedural RGB overlays are clamped into [0..1] and converted cleanly to linear in HDR 2D,
//   while refracted screen_tex samples remain in native pipeline space (soft-knee capped, zero double-gamma!).
// Composites:
//   - Sculpted matte silicone AV-3000 HT facepiece perimeter with fine grain, bevel rim lighting,
//     anatomical dual-valve nose cup, and curved molded polycarbonate peripheral rim refraction + micro-dispersion
//   - Radiant convective heat-shimmer optical refraction when facing > 350 C flames / flashover (heat_shimmer)
//   - Real zero-visibility turbulent animated smoke veil (smoke_density, smoke_color, fire_glow)
//   - External frosted steam condensation (edge-biased, translucent over interior fire glow)
//   - Breath-synced inner polycarbonate condensation fogging pulsing smoothly near lower nose-cup periphery
//     on exhale and clearing partially on inhale, intensifying under exertion/heat (exhale_fog, breath_residual)
//   - Realistic carbon soot / ash particulate grime & 3 non-grid Voronoi raindrop/condensate droplet layers
//     with convex screen refraction & specular rim highlights
//   - Curved forearm-pivoted rubber-glove wipe arc ([V]) that squeegees steam, droplets & soot cleanly clear
//   - TIC dim flag attenuates smoke & heat shimmer inside fullscreen FLIR K65 TIC view (tic_dim)

uniform sampler2D screen_tex : hint_screen_texture, filter_linear_mipmap, repeat_disable;

uniform float smoke_density : hint_range(0.0, 1.0) = 0.0;
uniform vec3 smoke_color : source_color = vec3(0.075, 0.072, 0.067);
uniform float steam_fog : hint_range(0.0, 1.0) = 0.0;
uniform float droplet_wetness : hint_range(0.0, 1.0) = 0.0;
uniform float exhale_fog : hint_range(0.0, 1.0) = 0.0;
uniform float soot_amount : hint_range(0.0, 1.0) = 0.0;
uniform float wipe_progress : hint_range(0.0, 1.0) = 0.0;
uniform float fire_glow : hint_range(0.0, 1.0) = 0.0;
uniform float tic_dim : hint_range(0.0, 1.0) = 0.0;
uniform float aspect_ratio : hint_range(0.5, 3.0) = 1.6667;
// 0 on Compatibility WebGL2 (sRGB 2D), 1 on Forward+ HDR 2D (linear 2D) — keeps color writes visually identical
uniform float hdr_linear_io : hint_range(0.0, 1.0) = 1.0;

// Cinema additions (all default safely so legacy callers require zero changes)
uniform float heat_shimmer : hint_range(0.0, 1.0) = 0.0;
uniform float breath_residual : hint_range(0.0, 1.0) = 0.0;
uniform float wipe_retain_steam : hint_range(0.0, 1.0) = 0.15;
uniform float wipe_retain_soot : hint_range(0.0, 1.0) = 0.35;

// =============================================================================
// Hashing & noise (precision-safe on Apple Silicon Metal GPUs)
// =============================================================================
float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

vec2 hash22(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
	p3 += dot(p3, p3.yzx + 33.33);
	return fract(vec2((p3.x + p3.y) * p3.z, (p3.y + p3.z) * p3.x));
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
	for (int i = 0; i < 4; i++) {
		v += a * vnoise(p);
		p *= 2.03;
		a *= 0.5;
	}
	return v;
}

vec3 to_linear_approx(vec3 c) {
	return pow(max(c, vec3(0.0)), vec3(2.2));
}

vec3 soft_hdr_cap(vec3 c) {
	vec3 pos = max(c, vec3(0.0));
	vec3 excess = max(pos - vec3(1.15), vec3(0.0));
	return min(pos, vec3(1.15)) + excess / (vec3(1.0) + excess * 0.65);
}

// =============================================================================
// Facepiece & nose-cup silhouettes
// =============================================================================
// <0 inside the panoramic visor opening, >0 into the rubber perimeter frame
float visor_sdf(vec2 uv) {
	vec2 p = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);
	// Wide AV-3000 HT panoramic oval — slightly squashed vertical to match real visor aspect
	vec2 q = p / vec2(0.82, 0.60);
	return length(q) - 1.0;
}

// <0 inside the nose cup silhouette (rises from the bottom)
float nose_cup_sdf(vec2 uv) {
	vec2 p = (uv - vec2(0.5, 0.92)) * vec2(aspect_ratio, 1.0);
	p.y *= 1.20;
	float d = length(p / vec2(0.30, 0.18)) - 1.0;
	return d;
}

// Two mirrored inhalation-valve lozenges on the nose cup (subtle darker contour dimples)
float nose_cup_valve_depth(vec2 uv) {
	vec2 p = (uv - vec2(0.5, 0.955)) * vec2(aspect_ratio, 1.0);
	vec2 l = (p - vec2(-0.085, 0.018)) / vec2(0.048, 0.030);
	vec2 r = (p - vec2(0.085, 0.018)) / vec2(0.048, 0.030);
	float d = min(length(l), length(r));
	return smoothstep(1.2, 0.20, d);
}

// Curved forearm-pivoted rubber-glove wipe arc across the polycarbonate lens.
// Returns vec4(glove_body, trailing_clear_mask, squeegee_water_bead, post_wipe_sheen)
vec4 wipe_sweep_arc(vec2 uv, float t) {
	if (t <= 0.0001) {
		return vec4(0.0, 0.0, 0.0, 0.0);
	}
	vec2 p = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);
	// Ergonomic shoulder/elbow pivot below lower-right edge of visor
	vec2 pivot = vec2(0.28, 1.22);
	vec2 rel = p - pivot;
	float rad = length(rel);
	// Angle around pivot: 0 is straight up (rel.y < 0), negative = left, positive = right
	float ang = atan(rel.x, max(-rel.y, 0.001));

	// Smooth S-curve acceleration for natural gloved forearm sweep from right (+0.78 rad) to left (-0.98 rad)
	float ease = t * t * (3.0 - 2.0 * t);
	float sweep_ang = mix(0.78, -0.98, ease);
	float in_arc_band = smoothstep(0.60, 0.78, rad) * (1.0 - smoothstep(1.66, 1.88, rad));

	// Structured firefighting glove blade oriented along the sweep radius
	float d_ang = ang - sweep_ang;
	float arc_dist = abs(d_ang) * rad;
	float glove_len = smoothstep(0.64, 0.80, rad) * (1.0 - smoothstep(1.58, 1.72, rad));
	// Slightly tapered finger-edge profile so it reads as a thick gloved thumb/index ridge
	float width_profile = mix(0.115, 0.072, smoothstep(0.85, 1.60, rad));
	float glove = smoothstep(width_profile + 0.045, width_profile * 0.42, arc_dist) * glove_len;
	// Fade glove cleanly in/out at the extreme edges of the swing
	float swing_env = smoothstep(0.0, 0.08, t) * (1.0 - smoothstep(0.88, 1.0, t));
	glove *= swing_env;

	// Trailing cleared swath behind the curved glove edge (right of sweep_ang)
	float clear_edge = smoothstep(sweep_ang - 0.035, sweep_ang + 0.14, ang) * in_arc_band;

	// Thin beaded squeegee ridge pushed directly ahead of the glove's leading left edge
	float lead_off = (d_ang + 0.055) * rad;
	float squeegee = exp(-(lead_off * lead_off) * 950.0) * in_arc_band * swing_env;

	// Brief curved micro-film sheen just behind the rubber edge that evaporates rapidly
	float trail_lag = (ang - sweep_ang) * rad;
	float sheen = smoothstep(0.0, 0.06, trail_lag) * exp(-max(trail_lag, 0.0) * 5.5) * in_arc_band * (1.0 - t * 0.55);

	return vec4(clamp(glove, 0.0, 1.0), clamp(clear_edge, 0.0, 1.0), clamp(squeegee, 0.0, 1.0), clamp(sheen, 0.0, 1.0));
}

// =============================================================================
// Multi-scale jittered Voronoi droplet layer (zero grid pattern, Apple M2 lean)
// =============================================================================
void voronoi_drop_layer(
	vec2 uv_in,
	float cells_x,
	float jitter_amt,
	float size_min,
	float size_max,
	float scroll_speed,
	float time_val,
	out float out_intensity,
	out float out_rim,
	out vec2 out_refract,
	out float out_streak
) {
	float cells_y = max(1.0, cells_x / max(aspect_ratio, 0.5));
	vec2 grid = uv_in * vec2(cells_x, cells_y);
	vec2 gi = floor(grid);
	vec2 gf = fract(grid);

	float best_d = 9.0;
	vec2 best_diff = vec2(0.0);
	float best_radius = size_min;
	float best_run = 0.0;

	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 neighbor = vec2(float(x), float(y));
			vec2 cell_id = gi + neighbor;
			vec2 jitter_raw = hash22(cell_id);
			vec2 scatter = mix(vec2(0.08), vec2(0.92), jitter_raw);
			scatter = mix(vec2(0.5), scatter, jitter_amt);
			float h_run = hash21(cell_id + vec2(11.7, 7.3));
			float h_size = hash21(cell_id + vec2(3.17, 9.11));
			float run = fract(h_run + time_val * scroll_speed * (0.45 + h_size * 0.75));
			scatter.y = fract(scatter.y + run);
			vec2 point_pos = neighbor + scatter;
			vec2 diff = gf - point_pos;
			float d = length(diff);
			if (d < best_d) {
				best_d = d;
				best_diff = diff;
				best_radius = mix(size_min, size_max, h_size);
				best_run = run;
			}
		}
	}

	float norm_d = best_d / max(best_radius, 0.001);
	out_intensity = smoothstep(1.0, 0.16, norm_d);
	out_rim = smoothstep(1.06, 0.72, norm_d) - smoothstep(0.80, 0.40, norm_d);
	out_refract = best_diff * 0.028 * out_intensity;
	float axial_w = smoothstep(0.055, 0.0, abs(best_diff.x));
	float tail_w = smoothstep(0.90, 0.10, best_run) * smoothstep(0.02, 0.35, best_run);
	out_streak = axial_w * tail_w;
}

// =============================================================================
// Fragment
// =============================================================================
void fragment() {
	vec2 uv = UV;
	vec2 cen = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);

	float vs = visor_sdf(uv);
	float ns = nose_cup_sdf(uv);
	// Clear-zone SDF: <0 where the firefighter has a clear view (inside visor, outside nose cup)
	float clear_sdf = max(vs, -ns);
	float edge_soft = fwidth(clear_sdf) * 0.75 + 0.002;
	float rubber = smoothstep(-edge_soft, edge_soft, clear_sdf);
	float inside = 1.0 - rubber;

	// Molded polycarbonate optical rim zone (curved edge refraction & internal reflection band)
	float rim_outer = smoothstep(-0.115, -0.006, vs) * (1.0 - smoothstep(-0.006, 0.004, vs));
	float rim_band = smoothstep(-0.055, -0.008, vs) * (1.0 - smoothstep(-0.008, 0.003, vs));
	float nose_rim = smoothstep(0.055, 0.006, ns) * (1.0 - smoothstep(0.006, -0.003, ns));
	// Inner bevel highlight strip just inside the rubber's inner lip
	float inner_bevel = smoothstep(-0.028, 0.008, vs) * (1.0 - smoothstep(0.008, 0.052, vs));

	// -------------------- Sculpted matte silicone rubber facepiece + nose cup --------------------
	float grain_lo = vnoise(uv * 420.0);
	float grain_hi = vnoise(uv * 910.0);
	float grain = grain_lo * 0.6 + grain_hi * 0.4;
	vec3 rubber_col = vec3(0.045, 0.048, 0.054) + (grain - 0.5) * 0.028;

	vec3 warm_rim = vec3(0.42, 0.19, 0.08) * fire_glow;
	vec3 ambient_rim = vec3(0.11, 0.13, 0.16);
	rubber_col += inner_bevel * (warm_rim * 0.55 + ambient_rim * 0.55);

	float inner_shadow = smoothstep(0.028, -0.012, vs) * (1.0 - inside);
	rubber_col *= mix(1.0, 0.60, inner_shadow);

	float valve_d = nose_cup_valve_depth(uv);
	float in_nose = smoothstep(0.015, -0.015, ns) * rubber;
	rubber_col *= mix(1.0, 0.66, valve_d * in_nose);

	float nose_top_rim = smoothstep(0.022, -0.004, ns) * (1.0 - smoothstep(-0.004, -0.062, ns));
	rubber_col += nose_top_rim * in_nose * (vec3(0.09, 0.11, 0.14) + warm_rim * 0.46);
	rubber_col = clamp(rubber_col, vec3(0.0), vec3(1.0));
	vec3 rubber_out = mix(rubber_col, to_linear_approx(rubber_col), hdr_linear_io);

	vec3 final_rgb = rubber_out;
	float final_a = rubber;

	if (inside > 0.001) {
		float oval_r = length(cen / vec2(0.82, 0.60));
		vec2 radial_dir = cen / max(length(cen), 0.001);

		// Curved forearm-pivoted rubber-glove wipe arc
		vec4 wipe = wipe_sweep_arc(uv, wipe_progress);
		float wipe_clear = wipe.y;
		float steam_wipe_mult = mix(1.0, wipe_retain_steam, wipe_clear);
		float soot_wipe_mult = mix(1.0, wipe_retain_soot, wipe_clear);

		// -------------------- 1. Radiant Heat-Shimmer & Polycarbonate Rim Refraction --------------------
		float active_heat = heat_shimmer * (1.0 - tic_dim * 0.78);
		vec2 heat_off = vec2(0.0);
		if (active_heat > 0.004) {
			// Buoyant rising convective distortion waves (stronger in upper thermal layer)
			float thermal_zone = mix(0.62, 1.18, smoothstep(0.95, 0.08, uv.y));
			vec2 h_uv1 = uv * vec2(7.8, 4.4) + vec2(0.0, TIME * 5.6);
			vec2 h_uv2 = uv * vec2(15.5, 9.2) + vec2(sin(TIME * 2.1) * 0.35, TIME * 9.8);
			float hn1 = vnoise(h_uv1) - 0.5;
			float hn2 = vnoise(h_uv2) - 0.5;
			float wave_x = (hn1 * 0.72 + hn2 * 0.42 + 0.16 * sin(uv.y * 44.0 + TIME * 13.5));
			float wave_y = (hn2 * 0.55 - 0.18 * cos(uv.x * 26.0 + uv.y * 22.0 + TIME * 10.2));
			heat_off = vec2(wave_x, wave_y) * active_heat * thermal_zone * 0.0062;
		}

		// Curved thick polycarbonate peripheral rim bend (barrel distortion right near silicone gasket)
		float rim_refract_w = clamp(rim_outer * 0.85 + nose_rim * 0.55, 0.0, 1.0);
		vec2 rim_off = radial_dir * (rim_outer * 0.011 + nose_rim * 0.004);

		// -------------------- 2. Zero-Visibility Smoke Veil (interior, behind glass effects) --------------------
		vec2 sp = uv * vec2(aspect_ratio, 1.0) * 2.4;
		float sw_lo = fbm(sp + vec2(TIME * 0.17, TIME * 0.11));
		float sw_hi = fbm(sp * 3.05 + vec2(-TIME * 0.22, TIME * 0.17));
		float swirl = 0.70 + sw_lo * 0.55 + sw_hi * 0.28;
		float base_op = smoothstep(0.0, 0.90, smoke_density);
		float veil_op = clamp(base_op * clamp(swirl, 0.35, 1.25), 0.0, 1.0);
		veil_op *= (1.0 - tic_dim * 0.85);
		vec3 veil_rgb = clamp(smoke_color, vec3(0.0), vec3(1.0));
		veil_rgb = mix(veil_rgb, vec3(0.018, 0.015, 0.013), smoothstep(0.55, 0.95, smoke_density));
		veil_rgb += vec3(0.46, 0.21, 0.07) * fire_glow * clamp(sw_hi * 0.72 + 0.10, 0.0, 1.0);
		veil_rgb = clamp(veil_rgb, vec3(0.0), vec3(1.0));

		// -------------------- 3. External Steam Condensation (edge-biased frosted glass) --------------------
		float edge_bias = smoothstep(0.28, 1.04, oval_r);
		float upper_bias = smoothstep(0.10, -0.55, cen.y);
		float steam_spatial = clamp(0.28 + edge_bias * 0.80 + upper_bias * 0.48, 0.0, 1.6);
		float steam_n = fbm(uv * 3.15 + vec2(TIME * 0.06, TIME * 0.045));
		float steam_n2 = fbm(uv * 8.40 + vec2(-TIME * 0.10, TIME * 0.075));
		float steam_texture = clamp(0.55 + steam_n * 0.55 + steam_n2 * 0.28, 0.0, 1.4);
		float steam_mask = clamp(steam_fog * steam_spatial * steam_texture * steam_wipe_mult, 0.0, 1.0);
		vec3 steam_rgb = mix(vec3(0.76, 0.80, 0.85), vec3(0.94, 0.68, 0.46), fire_glow * 0.52);
		float steam_a = clamp(steam_mask * 0.42, 0.0, 0.62);

		// -------------------- 4. Refracting Raindrop & Condensate Droplets (3 Voronoi layers) --------------------
		float intensity_lg = 0.0; float rim_lg = 0.0; vec2 refract_lg = vec2(0.0); float streak_lg = 0.0;
		float intensity_md = 0.0; float rim_md = 0.0; vec2 refract_md = vec2(0.0); float streak_md = 0.0;
		float intensity_sm = 0.0; float rim_sm = 0.0; vec2 refract_sm = vec2(0.0); float streak_sm = 0.0;
		float wet = droplet_wetness;
		if (wet > 0.015) {
			voronoi_drop_layer(uv, 16.0, 0.90, 0.07, 0.16, 0.032, TIME,
				intensity_lg, rim_lg, refract_lg, streak_lg);
			voronoi_drop_layer(uv, 30.0, 0.92, 0.05, 0.12, 0.015, TIME * 1.18 + 11.7,
				intensity_md, rim_md, refract_md, streak_md);
			voronoi_drop_layer(uv, 64.0, 0.88, 0.04, 0.09, 0.004, TIME * 0.70 + 4.3,
				intensity_sm, rim_sm, refract_sm, streak_sm);
		}

		float wet_lg = smoothstep(0.10, 0.60, wet);
		float wet_md = smoothstep(0.06, 0.55, wet);
		float wet_sm = smoothstep(0.03, 0.45, wet);

		float drop_i = clamp(
			intensity_lg * wet_lg * 0.72
			+ intensity_md * wet_md * 0.46
			+ intensity_sm * wet_sm * 0.26,
			0.0, 1.0) * steam_wipe_mult;

		float drop_rim_sum = clamp(
			rim_lg * wet_lg * 0.98
			+ rim_md * wet_md * 0.66
			+ rim_sm * wet_sm * 0.36,
			0.0, 1.0) * steam_wipe_mult;

		vec2 drop_refract = (refract_lg * wet_lg * 0.58
			+ refract_md * wet_md * 0.36
			+ refract_sm * wet_sm * 0.18) * steam_wipe_mult;

		// -------------------- 5. Breath-Synced Inner Condensation (nose-cup periphery) --------------------
		// Dual sculpted warm exhalation lobes flanking the nose-cup bridge + soft perimeter fogging
		vec2 nose_l = (uv - vec2(0.41, 0.77)) * vec2(aspect_ratio, 1.0);
		vec2 nose_r = (uv - vec2(0.59, 0.77)) * vec2(aspect_ratio, 1.0);
		float lobe_l = smoothstep(1.02, 0.12, length(nose_l / vec2(0.24, 0.22)));
		float lobe_r = smoothstep(1.02, 0.12, length(nose_r / vec2(0.24, 0.22)));
		vec2 exp_p = (uv - vec2(0.5, 0.80)) * vec2(aspect_ratio, 1.0);
		float center_plume = smoothstep(1.08, 0.18, length(exp_p / vec2(0.38, 0.24))) * smoothstep(-0.14, 0.18, -exp_p.y);
		float breath_shape = clamp(max(center_plume, max(lobe_l, lobe_r) * 0.92), 0.0, 1.0);
		float breath_edge_halo = smoothstep(0.45, 0.98, oval_r) * smoothstep(0.35, 0.88, uv.y);

		float exhale_n = vnoise(uv * 9.5 + vec2(-TIME * 0.22, TIME * 0.38)) * 0.62
			+ vnoise(uv * 22.0 + vec2(TIME * 0.14, TIME * 0.24)) * 0.38;
		float micro_frost = 0.62 + 0.48 * exhale_n;
		float breath_pulse = exhale_fog * breath_shape * micro_frost;
		float breath_persist = breath_residual * clamp(breath_shape * 0.62 + breath_edge_halo * 0.58, 0.0, 1.0) * micro_frost;
		float breath = clamp((breath_pulse + breath_persist * 0.72) * mix(1.0, 0.28, wipe_clear), 0.0, 1.0);
		vec3 breath_rgb = mix(vec3(0.86, 0.90, 0.95), vec3(0.98, 0.78, 0.60), fire_glow * 0.38);
		float breath_a = clamp(breath * 0.50, 0.0, 0.64);

		// -------------------- 6. Carbon Soot & Ash Particulate Grime --------------------
		float corner_d = smoothstep(0.48, 1.04, oval_r);
		float soot_mottle = 0.55 + 0.45 * steam_n2;
		// Ash flecks clinging to damp visor corners & edges
		float ash_flecks = smoothstep(0.76, 0.92, vnoise(uv * vec2(125.0 * aspect_ratio, 125.0))) * smoothstep(0.20, 0.85, oval_r);
		float soot = clamp(soot_amount * (corner_d * 0.80 * soot_mottle + ash_flecks * 0.32) * soot_wipe_mult, 0.0, 1.0);
		vec3 soot_rgb = mix(vec3(0.036, 0.031, 0.027), vec3(0.16, 0.14, 0.12), ash_flecks * 0.45);
		float soot_a = clamp(soot * 0.84, 0.0, 0.92);

		// -------------------- 7. Native-Space Screen Refraction (Heat Shimmer + Rim + Droplets + Frost Blur) --------------------
		float blur_fog = clamp(breath * 0.65 + steam_mask * 0.55, 0.0, 1.0);
		float refract_w = clamp(
			max(max(active_heat * 0.95, rim_refract_w), max(drop_i * 0.88, blur_fog * 0.52)),
			0.0, 1.0);

		vec3 screen_sample = vec3(0.0);
		if (refract_w > 0.004) {
			vec2 total_uv = clamp(SCREEN_UV + heat_off - drop_refract - rim_off, vec2(0.002), vec2(0.998));
			float sample_lod = blur_fog * 2.2 * (1.0 - drop_i * 0.85);
			vec3 base_sc = textureLod(screen_tex, total_uv, sample_lod).rgb;

			// Subtle molded polycarbonate chromatic edge dispersion right at the curved rim flange
			if (rim_outer > 0.04) {
				vec2 ca_shift = radial_dir * rim_outer * 0.0032;
				float sc_r = textureLod(screen_tex, clamp(total_uv + ca_shift, vec2(0.002), vec2(0.998)), 0.0).r;
				float sc_b = textureLod(screen_tex, clamp(total_uv - ca_shift, vec2(0.002), vec2(0.998)), 0.0).b;
				base_sc = mix(base_sc, vec3(sc_r, base_sc.g, sc_b), rim_outer * 0.72);
			}
			screen_sample = soft_hdr_cap(base_sc);
		}

		// Clear water beads slightly wipe the frosted mist inside their footprint & sparkle with fire/sky specular!
		steam_a *= (1.0 - drop_i * 0.42);
		vec3 spec_highlight = vec3(0.58, 0.64, 0.72) + vec3(0.62, 0.32, 0.12) * fire_glow;
		vec3 drop_spec_srgb = clamp(spec_highlight * (drop_rim_sum * 0.92 + drop_i * drop_i * drop_i * 0.38), vec3(0.0), vec3(1.0));
		float drop_a = clamp(drop_i * 0.22 + drop_rim_sum * 0.56, 0.0, 0.72);

		// Vertical gravity-running condensate streaks
		float streak_total = clamp(streak_lg * wet_lg * 0.62 + streak_md * wet_md * 0.34, 0.0, 1.0);
		streak_total *= smoothstep(0.32, 0.86, wet) * steam_wipe_mult;
		vec3 streak_rgb = clamp(steam_rgb * 0.85 + vec3(0.18, 0.20, 0.23), vec3(0.0), vec3(1.0));
		float streak_a = clamp(streak_total * 0.24, 0.0, 0.34);

		// Curved rubber-glove leading silhouette + squeegee water bead + brief wiped sheen
		float glove_a = wipe.x;
		float glove_grain = vnoise(uv * 280.0);
		vec3 glove_rgb = clamp(vec3(0.055, 0.036, 0.025) + (glove_grain - 0.5) * 0.022 + warm_rim * 0.25, vec3(0.0), vec3(1.0));
		float squeegee_a = wipe.z * clamp(steam_fog + droplet_wetness * 0.9, 0.0, 1.0) * 0.52;
		vec3 squeegee_rgb = clamp(vec3(0.72, 0.78, 0.84) + vec3(0.45, 0.25, 0.12) * fire_glow, vec3(0.0), vec3(1.0));
		float wipe_sheen = wipe.w * clamp(steam_fog + droplet_wetness, 0.0, 1.0) * 0.12;

		// Peripheral polycarbonate internal-reflection rim sheen + subtle radiant heat-tint at flashover
		vec3 rim_sheen_col = (vec3(0.24, 0.30, 0.38) + vec3(0.55, 0.24, 0.09) * fire_glow) * (rim_band * 0.42 + nose_rim * 0.22);
		vec3 heat_edge_glow = vec3(0.48, 0.16, 0.04) * active_heat * active_heat * (0.04 + 0.12 * edge_bias);

		// -------------------- 8. Back-to-Front Layer Compositing (sRGB working space -> linear) --------------------
		vec3 lc = veil_rgb;
		float la = veil_op;

		// Soot & ash grime
		lc = mix(lc, soot_rgb, soot_a);
		la = la + soot_a * (1.0 - la);

		// Gravity streaks
		lc = mix(lc, streak_rgb, streak_a);
		la = la + streak_a * (1.0 - la);

		// External frosted steam condensation
		lc = mix(lc, steam_rgb, steam_a);
		la = la + steam_a * (1.0 - la);

		// Droplet specular highlights (droplet glass refraction comes straight from screen_sample!)
		lc = mix(lc, clamp(steam_rgb * 0.35 + drop_spec_srgb, vec3(0.0), vec3(1.0)), drop_a);
		la = la + drop_a * (1.0 - la);

		// Inner breath-synced condensation near lower nose-cup periphery
		lc = mix(lc, breath_rgb, breath_a);
		la = la + breath_a * (1.0 - la);

		// Squeegee bead & gloved hand silhouette
		lc = mix(lc, squeegee_rgb, squeegee_a);
		la = la + squeegee_a * (1.0 - la);
		lc = mix(lc, glove_rgb, glove_a);
		la = la + glove_a * (1.0 - la);

		// Add crisp polycarbonate rim sheen, post-wipe streak sheen & subtle radiant flashover rim tint
		lc = clamp(lc + rim_sheen_col + vec3(wipe_sheen) + heat_edge_glow, vec3(0.0), vec3(1.0));
		la = clamp(la + (rim_band * 0.12 + wipe_sheen * 0.65) * (1.0 - la), 0.0, 1.0);

		vec3 lc_out = mix(lc, to_linear_approx(lc), hdr_linear_io);

		// Exact native-space refraction merge:
		//   When refract_w == 0: out_a == la and out_rgb == lc_out (100% untouched HDR passthrough!)
		//   When refract_w > 0: blends native screen_sample behind lc_out without double-gamma!
		float interior_a = la + refract_w * (1.0 - la);
		vec3 interior_rgb = (lc_out * la + screen_sample * refract_w * (1.0 - la)) / max(interior_a, 0.0001);

		// Merge interior visor cleanly under matte silicone rubber facepiece (fringe-free straight alpha over)
		final_a = rubber + interior_a * (1.0 - rubber);
		final_rgb = (rubber_out * rubber + interior_rgb * interior_a * (1.0 - rubber)) / max(final_a, 0.0001);
	}

	COLOR = vec4(max(final_rgb, vec3(0.0)), clamp(final_a, 0.0, 1.0));
}
