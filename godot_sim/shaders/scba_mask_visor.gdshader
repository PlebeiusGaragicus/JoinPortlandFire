shader_type canvas_item;

// V15F AUTHENTIC 3M SCOTT AV-3000 HT / MSA G1 FIRST-PERSON SCBA MASK VISOR
// Full-screen canvas_item overlay rendered OVER the 3D Metal viewport.
// HDR-safe on BOTH Forward+ HDR 2D (Metal 4.0) AND Compatibility WebGL2 (no HDR):
//   every RGB write is clamped into [0..1] so nothing blooms out of the linear pipeline.
// Composites (V15F polish — FIXES V15FG_01):
//   - Sculpted matte silicone/rubber AV-3000 HT facepiece perimeter with fine grain,
//     directional bevel rim lighting (warm fire backscatter + cool ambient), and
//     anatomical contoured nose-cup with dual inhalation-valve indentations
//   - Slight optical polycarbonate curvature vignette + faint edge sheen
//   - Real zero-visibility turbulent animated smoke veil (smoke_density, smoke_color,
//     fire_glow) that darkens toward deep charcoal/soot with warm amber backscatter,
//     staying visible OVER/UNDER the external condensation for proper depth layering
//   - External frosted steam condensation concentrated at the visor periphery & upper
//     dome (edge-biased), translucent so interior fire glow and smoke still read through
//   - 3 jittered multi-scale Voronoi water-droplet/mist layers (large gravity beads,
//     medium random droplets, fine micro-condensation) with refractive screen warp +
//     specular rim highlights — ZERO uniform grid pattern
//   - Transient breath exhalation warm mist rising above the nose cup (exhale_fog)
//   - Gradual carbon soot darkening at visor corners (soot_amount)
//   - Sweeping gloved-hand wipe arc that cuts through external steam & droplets
//   - TIC dim flag lowers the smoke veil inside fullscreen TIC view (tic_dim)

uniform sampler2D screen_tex : hint_screen_texture, filter_linear;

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

// =============================================================================
// Hashing & noise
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
	// Sculpted lower-center nose cup, wider at top and rounding down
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

// Gloved-hand wipe path: right-to-left shallow arc. Returns vec2(leading_glove, trailing_clear)
vec2 wipe_sweep(vec2 uv, float t) {
	if (t <= 0.0001) {
		return vec2(0.0, 0.0);
	}
	vec2 p = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);
	float cx = mix(0.95, -0.95, t);
	float cy = -0.03 + sin(t * 3.1415927) * 0.10;
	vec2 cp = p - vec2(cx, cy);
	// Curved glove blade — broader than a line, oriented nearly vertical with slight tilt
	cp.x *= 0.55;
	float glove = smoothstep(0.28, 0.07, length(cp));
	// Trailing clear region sweeps from right to left behind the glove
	float trail_x = mix(0.95, -0.95, clamp(t - 0.10, 0.0, 1.0));
	float clear_amt = smoothstep(trail_x + 0.04, trail_x - 0.22, p.x);
	return vec2(clamp(glove, 0.0, 1.0), clamp(clear_amt, 0.0, 1.0));
}

// =============================================================================
// Multi-scale jittered Voronoi droplet layer (replaces the old uniform-grid lookup).
// Produces non-repeating organic droplets with per-cell random size, vertical
// gravity running, specular rim, and screen-space refraction offset.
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
	float best_axial = 1.0;

	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 neighbor = vec2(float(x), float(y));
			vec2 cell_id = gi + neighbor;
			vec2 jitter_raw = hash22(cell_id);
			// Remap jitter into a strong non-grid window [0.08..0.92]
			vec2 scatter = mix(vec2(0.08), vec2(0.92), jitter_raw);
			scatter = mix(vec2(0.5), scatter, jitter_amt);
			float h_run = hash21(cell_id + vec2(11.7, 7.3));
			float h_size = hash21(cell_id + vec2(3.17, 9.11));
			float run = fract(h_run + time_val * scroll_speed * (0.45 + h_size * 0.75));
			// Vertical gravity scroll — advances the droplet downward over time
			scatter.y = fract(scatter.y + run);
			vec2 point_pos = neighbor + scatter;
			vec2 diff = gf - point_pos;
			float d = length(diff);
			if (d < best_d) {
				best_d = d;
				best_diff = diff;
				best_radius = mix(size_min, size_max, h_size);
				best_run = run;
				best_axial = scatter.x;
			}
		}
	}

	float norm_d = best_d / max(best_radius, 0.001);
	out_intensity = smoothstep(1.0, 0.18, norm_d);
	out_rim = smoothstep(1.06, 0.72, norm_d) - smoothstep(0.80, 0.42, norm_d);
	out_refract = best_diff * 0.026 * out_intensity;
	// Streak is present only when the droplet has started running (run > 0.4)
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
	// Soft polycarbonate rim glow band (just inside the oval edge)
	float rim_band = smoothstep(-0.060, -0.010, vs) * (1.0 - smoothstep(-0.010, 0.002, vs));
	// Inner bevel highlight strip just inside the rubber's inner lip
	float inner_bevel = smoothstep(-0.028, 0.008, vs) * (1.0 - smoothstep(0.008, 0.052, vs));

	// ---------- Composed output ----------
	vec3 rgb = vec3(0.0);
	float a = 0.0;

	// -------------------- Sculpted matte silicone rubber facepiece + nose cup --------------------
	// Base dark charcoal rubber (0.035..0.075 band) with multi-scale grain so it never reads as flat #000000
	float grain_lo = vnoise(uv * 420.0);
	float grain_hi = vnoise(uv * 910.0);
	float grain = grain_lo * 0.6 + grain_hi * 0.4;
	vec3 rubber_col = vec3(0.045, 0.048, 0.054);
	rubber_col += (grain - 0.5) * 0.028;
	// Directional bevel rim lighting — catches warm fire backscatter + cool ambient wash
	vec3 warm_rim = vec3(0.38, 0.18, 0.08) * fire_glow;
	vec3 ambient_rim = vec3(0.10, 0.12, 0.14);
	rubber_col += inner_bevel * (warm_rim * 0.50 + ambient_rim * 0.55);
	// Darker shadow where rubber meets the clear visor (inner well)
	float inner_shadow = smoothstep(0.028, -0.012, vs) * (1.0 - inside);
	rubber_col *= mix(1.0, 0.62, inner_shadow);
	// Anatomical dual inhalation-valve lozenge indentations on the nose cup
	float valve_d = nose_cup_valve_depth(uv);
	float in_nose = smoothstep(0.015, -0.015, ns) * rubber;
	rubber_col *= mix(1.0, 0.68, valve_d * in_nose);
	// Subtle upper nose-cup bevel highlight — reads the fire glow + sky ambient
	float nose_top_rim = smoothstep(0.020, -0.004, ns) * (1.0 - smoothstep(-0.004, -0.060, ns));
	rubber_col += nose_top_rim * in_nose * (vec3(0.08, 0.10, 0.12) + warm_rim * 0.40);
	rubber_col = clamp(rubber_col, vec3(0.0), vec3(1.0));

	rgb = mix(rgb, rubber_col, rubber);
	a = max(a, rubber);

	if (inside > 0.001) {
		// Gloved wipe sweep
		vec2 wipe = wipe_sweep(uv, wipe_progress);
		float wipe_clear = wipe.y;

		// -------------------- Zero-visibility smoke veil (INSIDE, behind condensation) --------------------
		vec2 sp = uv * vec2(aspect_ratio, 1.0) * 2.4;
		float sw_lo = fbm(sp + vec2(TIME * 0.17, TIME * 0.11));
		float sw_hi = fbm(sp * 3.05 + vec2(-TIME * 0.22, TIME * 0.17));
		float swirl = 0.70 + sw_lo * 0.55 + sw_hi * 0.28;
		// Drive smoke opacity DIRECTLY by smoke_density with a steep ramp toward near-pitch-black at 0.90+
		float base_op = smoothstep(0.0, 0.90, smoke_density);
		float veil_op = clamp(base_op * clamp(swirl, 0.35, 1.25), 0.0, 1.0);
		// TIC fullscreen dims smoke inside the visor so thermal cuts through
		veil_op *= (1.0 - tic_dim * 0.85);
		// Darker charcoal/soot body at high density (no more milky-white veil)
		vec3 veil_rgb = clamp(smoke_color, vec3(0.0), vec3(1.0));
		veil_rgb = mix(veil_rgb, vec3(0.018, 0.015, 0.013), smoothstep(0.55, 0.95, smoke_density));
		// Warm amber ember backscatter — swirling and organic when nearby fire
		veil_rgb += vec3(0.44, 0.20, 0.07) * fire_glow * clamp(sw_hi * 0.70 + 0.10, 0.0, 1.0);
		veil_rgb = clamp(veil_rgb, vec3(0.0), vec3(1.0));

		// -------------------- External steam condensation (edge-biased frosted glass) --------------------
		// Biased strongly toward the visor periphery and upper dome so the center stays translucent
		// enough for fire glow / smoke depth to read through until smoke_density >= 0.90.
		float oval_r = length(cen / vec2(0.82, 0.60));
		float edge_bias = smoothstep(0.30, 1.05, oval_r);
		float upper_bias = smoothstep(0.10, -0.55, cen.y);
		float steam_spatial = clamp(0.28 + edge_bias * 0.80 + upper_bias * 0.48, 0.0, 1.6);
		float steam_n = fbm(uv * 3.15 + vec2(TIME * 0.06, TIME * 0.045));
		float steam_n2 = fbm(uv * 8.40 + vec2(-TIME * 0.10, TIME * 0.075));
		float steam_texture = clamp(0.55 + steam_n * 0.55 + steam_n2 * 0.28, 0.0, 1.4);
		float steam_mask = steam_fog * steam_spatial * steam_texture;
		steam_mask *= (1.0 - 0.92 * wipe_clear);
		steam_mask = clamp(steam_mask, 0.0, 1.0);
		// Slight warm tint where fire backlights the fog — keeps the mask from reading as flat white milk
		vec3 steam_rgb = mix(vec3(0.76, 0.80, 0.84), vec3(0.92, 0.68, 0.46), fire_glow * 0.50);
		float steam_a = clamp(steam_mask * 0.42, 0.0, 0.62);

		// -------------------- Crystal-clear refracting water droplets (3 non-grid Voronoi layers) --------------------
		float intensity_lg; float rim_lg; vec2 refract_lg; float streak_lg;
		float intensity_md; float rim_md; vec2 refract_md; float streak_md;
		float intensity_sm; float rim_sm; vec2 refract_sm; float streak_sm;
		voronoi_drop_layer(uv, 16.0, 0.90, 0.07, 0.16, 0.032, TIME,
			intensity_lg, rim_lg, refract_lg, streak_lg);
		voronoi_drop_layer(uv, 30.0, 0.92, 0.05, 0.12, 0.015, TIME * 1.18 + 11.7,
			intensity_md, rim_md, refract_md, streak_md);
		voronoi_drop_layer(uv, 64.0, 0.88, 0.04, 0.09, 0.004, TIME * 0.70 + 4.3,
			intensity_sm, rim_sm, refract_sm, streak_sm);

		float wet = droplet_wetness;
		float wet_lg = smoothstep(0.10, 0.60, wet);
		float wet_md = smoothstep(0.06, 0.55, wet);
		float wet_sm = smoothstep(0.03, 0.45, wet);

		float drop_i = clamp(
			intensity_lg * wet_lg * 0.70
			+ intensity_md * wet_md * 0.45
			+ intensity_sm * wet_sm * 0.25,
			0.0, 1.0);
		drop_i *= (1.0 - 0.95 * wipe_clear);

		float drop_rim_sum = clamp(
			rim_lg * wet_lg * 0.95
			+ rim_md * wet_md * 0.65
			+ rim_sm * wet_sm * 0.35,
			0.0, 1.0);
		drop_rim_sum *= (1.0 - 0.95 * wipe_clear);

		vec2 total_refract = refract_lg * wet_lg * 0.55
			+ refract_md * wet_md * 0.35
			+ refract_sm * wet_sm * 0.18;
		vec3 refracted_raw = texture(screen_tex, clamp(SCREEN_UV - total_refract, vec2(0.0015), vec2(0.9985))).rgb;
		vec3 refracted = clamp(refracted_raw, vec3(0.0), vec3(1.5));

		// Clear water beads slightly wipe the frosted micro-mist inside their footprint & catch crisp bright highlights!
		steam_a *= (1.0 - drop_i * 0.38);
		vec3 spec_highlight = vec3(0.55, 0.60, 0.65) + vec3(0.55, 0.30, 0.12) * fire_glow;
		vec3 drop_rgb = clamp(
			mix(refracted, steam_rgb, 0.25)
			+ spec_highlight * (drop_rim_sum * 0.85 + pow(drop_i, 3.0) * 0.35),
			vec3(0.0), vec3(1.0));
		float drop_a = clamp(drop_i * 0.28 + drop_rim_sum * 0.52, 0.0, 0.72);

		// Subtle vertical gravity-running condensate streaks
		float streak_total = clamp(
			streak_lg * wet_lg * 0.60
			+ streak_md * wet_md * 0.32,
			0.0, 1.0);
		streak_total *= smoothstep(0.35, 0.88, wet);
		streak_total *= (1.0 - 0.95 * wipe_clear);
		vec3 streak_rgb = clamp(mix(refracted, steam_rgb, 0.35) + vec3(0.18, 0.20, 0.22), vec3(0.0), vec3(1.0));
		float streak_a = clamp(streak_total * 0.26, 0.0, 0.35);

		// -------------------- Exhale breath condensation (rising above nose cup) --------------------
		vec2 exp_p = (uv - vec2(0.5, 0.80)) * vec2(aspect_ratio, 1.0);
		float exp_d = length(exp_p / vec2(0.34, 0.20));
		float rise = smoothstep(1.05, 0.20, exp_d) * smoothstep(-0.10, 0.20, -exp_p.y);
		float exhale_n = fbm(uv * 6.5 + vec2(-TIME * 0.45, TIME * 0.60));
		float breath = exhale_fog * rise * clamp(0.55 + exhale_n * 0.55, 0.0, 1.1);
		breath = clamp(breath, 0.0, 1.0);
		vec3 breath_rgb = vec3(0.90, 0.91, 0.93);
		float breath_a = clamp(breath * 0.55, 0.0, 1.0);

		// -------------------- Soot grime at visor corners --------------------
		float corner_d = smoothstep(0.55, 1.05, oval_r);
		float soot = clamp(soot_amount * corner_d * 0.78, 0.0, 1.0);
		vec3 soot_rgb = vec3(0.040, 0.034, 0.028);
		float soot_a = clamp(soot * 0.85, 0.0, 1.0);

		// -------------------- Polycarbonate peripheral sheen --------------------
		float sheen = rim_band * 0.10;

		// -------------------- Layer compositing (back-to-front standard alpha over) --------------------
		// Smoke (farthest, interior fire smoke)
		vec3 lc = veil_rgb;
		float la = veil_op;
		// Soot
		lc = mix(lc, soot_rgb, soot_a);
		la = la + soot_a * (1.0 - la);
		// Gravity streaks (on the outside glass, behind discrete droplets)
		lc = mix(lc, streak_rgb, streak_a);
		la = la + streak_a * (1.0 - la);
		// External steam condensation (frosted milky layer on the outside of the glass)
		lc = mix(lc, steam_rgb, steam_a);
		la = la + steam_a * (1.0 - la);
		// Beaded droplets (in front of the condensation)
		lc = mix(lc, drop_rgb, drop_a);
		la = la + drop_a * (1.0 - la);
		// Breath on interior
		lc = mix(lc, breath_rgb, breath_a);
		la = la + breath_a * (1.0 - la);
		// Gloved hand leading silhouette
		float glove_a = clamp(wipe.x, 0.0, 1.0);
		vec3 glove_rgb = vec3(0.045, 0.030, 0.022);
		lc = mix(lc, glove_rgb, glove_a);
		la = la + glove_a * (1.0 - la);

		// Clamp + add subtle polycarbonate sheen
		lc = clamp(lc + vec3(sheen), vec3(0.0), vec3(1.0));
		la = clamp(la, 0.0, 1.0);

		// Merge interior overlay under rubber mask
		rgb = mix(lc, rgb, rubber);
		a = mix(la, 1.0, rubber);
	}

	// HDR-safe final clamp. In HDR 2D mode the 2D canvas is linear, so convert from our
	// working sRGB-ish space so the visual result matches Compatibility (sRGB) output.
	rgb = clamp(rgb, vec3(0.0), vec3(1.0));
	a = clamp(a, 0.0, 1.0);
	vec3 out_rgb = mix(rgb, to_linear_approx(rgb), hdr_linear_io);
	COLOR = vec4(out_rgb, a);
}
