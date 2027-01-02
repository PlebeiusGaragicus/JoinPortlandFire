class_name SCBAMaskOverlay
extends CanvasLayer
## NEON-ATMOSPHERE — Authentic First-Person 3M Scott AV-3000 HT SCBA Mask Visor Overlay.
## Renders a 3M Scott AV-3000 HT full-facepiece SCBA mask across the firefighter's FOV once On Air:
##   - Breath-synced inner polycarbonate condensation fogging pulsing smoothly near the lower nose-cup
##     periphery on exhale, clearing briskly on inhale, dynamically coupled to exertion, sprint, victim drag & heat stress
##   - Photorealistic translucent moisture/condensation beads (soft radial convex-lens highlight + subtle dark refractive
##     lower meniscus, varied organic sizes, clustered naturally near bottom/edges, ZERO bright uniform hollow vector rings)
##     keeping the central viewing cone crisp and dramatic over interior flames!
##   - Radiant heat-flux edge vignette + buoyant thermal shimmer (> 4.5 kW/m2 OSHA/NFPA turnout protective limit)
##     and intense flashover pre-warning (> 12 kW/m2) that drops dramatically when crouching below the smoke neutral plane!
##   - 33% NFPA 1981 / 3M Scott Vibralert end-of-service pneumatic HUD & mask tremor synced to inhalation bursts
##   - Curved forearm-pivoted rubber-glove wipe arc ([V]) + crisp Scott AV-3000 HT optical HUD LED light-pipe bar
##
## `layer = 12` — sits cleanly BELOW the FLIR K65 TIC overlay (so TIC cuts through zero-vis smoke/steam)
## and BELOW the tactile wall-contact (layer 13) & Mayday UI.

const SHADER_PATH: String = "res://shaders/scba_mask_visor.gdshader"

# ---- Steam/soot/droplet persistence timing -----------------------------------
const STEAM_RISE_PER_S: float = 1.15              # Steam builds rapidly in hot wet air
const STEAM_DECAY_PER_S: float = 1.0 / 13.5       # ~13.5 s full evaporation out of steam
const DROPLET_RISE_PER_S: float = 0.85
const DROPLET_DECAY_PER_S: float = 1.0 / 14.5
const SOOT_RISE_PER_S: float = 0.014
const SOOT_DECAY_PER_S: float = 0.0022
const EXHALE_DECAY_PER_S: float = 2.6

const STEAM_TRIGGER_FRACTION: float = 0.15
const HOT_STEAM_TEMP_C: float = 90.0
const HOT_STEAM_WETNESS: float = 0.20

const HEAT_SHIMMER_ONSET_C: float = 270.0
const HEAT_SHIMMER_STRONG_C: float = 350.0
const HEAT_SHIMMER_PEAK_C: float = 560.0

# ---- OSHA / NFPA 1971 Radiant Heat-Flux Visor Thresholds ---------------------
const FLUX_NFPA_LIMIT_KW_M2: float = 4.5          # > 4.5 kW/m2: turnout protective limit -> warm edge vignette + shimmer
const FLUX_FLASHOVER_WARN_KW_M2: float = 12.0     # > 12.0 kW/m2: flashover pre-warning -> intense pulsing edge alert
const FLUX_FLASHOVER_PEAK_KW_M2: float = 20.0     # >= 20 kW/m2: full flashover intensity

const WIPE_DURATION_S: float = 0.45
const WIPE_CLEAR_FRACTION: float = 0.85           # Single curved glove wipe clears 85% of steam + droplets
const WIPE_SOOT_CLEAR_FRACTION: float = 0.65      # Wipes loose ash/soot while keeping faint corner smudge

const HUD_STEAM_HINT_THRESHOLD: float = 0.35

# ---- Scott AV-3000 HT HUD LED & 33% Vibralert EoSTI look --------------------
const LED_STROBE_HZ: float = 3.5                  # Rapid low-air Vibralert / EoSTI flash
const PASS_ARMED_HZ: float = 1.0                  # Gentle ARMED heartbeat
const PASS_PRE_HZ: float = 2.0
const PASS_FULL_HZ: float = 4.0

const AIR_FRAC_GREEN_HI: float = 0.75
const AIR_FRAC_GREEN_MID: float = 0.50
const AIR_FRAC_AMBER_MID: float = 0.33            # 33% NFPA 1981 Vibralert EoSTI threshold (<= 1500 PSI)
const AIR_FRAC_CRIMSON_STROBE: float = 0.12

# ---- Photorealistic Inline Visor Shader (Metal 4.0 HDR 2D + WebGL2 Safe) -----
const VISOR_SHADER_CODE: String = """
shader_type canvas_item;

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
uniform float hdr_linear_io : hint_range(0.0, 1.0) = 1.0;

uniform float heat_shimmer : hint_range(0.0, 1.0) = 0.0;
uniform float heat_flux_vignette : hint_range(0.0, 1.0) = 0.0;
uniform float flashover_warn : hint_range(0.0, 1.0) = 0.0;
uniform float vibralert_tremor : hint_range(0.0, 1.0) = 0.0;
uniform float breath_residual : hint_range(0.0, 1.0) = 0.0;
uniform float wipe_retain_steam : hint_range(0.0, 1.0) = 0.15;
uniform float wipe_retain_soot : hint_range(0.0, 1.0) = 0.35;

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

float visor_sdf(vec2 uv) {
	vec2 p = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);
	vec2 q = p / vec2(0.82, 0.60);
	return length(q) - 1.0;
}

float nose_cup_sdf(vec2 uv) {
	vec2 p = (uv - vec2(0.5, 0.92)) * vec2(aspect_ratio, 1.0);
	p.y *= 1.20;
	return length(p / vec2(0.30, 0.18)) - 1.0;
}

float nose_cup_valve_depth(vec2 uv) {
	vec2 p = (uv - vec2(0.5, 0.955)) * vec2(aspect_ratio, 1.0);
	vec2 l = (p - vec2(-0.085, 0.018)) / vec2(0.048, 0.030);
	vec2 r = (p - vec2(0.085, 0.018)) / vec2(0.048, 0.030);
	float d = min(length(l), length(r));
	return smoothstep(1.2, 0.20, d);
}

vec4 wipe_sweep_arc(vec2 uv, float t) {
	if (t <= 0.0001) {
		return vec4(0.0, 0.0, 0.0, 0.0);
	}
	vec2 p = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);
	vec2 pivot = vec2(0.28, 1.22);
	vec2 rel = p - pivot;
	float rad = length(rel);
	float ang = atan(rel.x, max(-rel.y, 0.001));

	float ease = t * t * (3.0 - 2.0 * t);
	float sweep_ang = mix(0.78, -0.98, ease);
	float in_arc_band = smoothstep(0.60, 0.78, rad) * (1.0 - smoothstep(1.66, 1.88, rad));

	float d_ang = ang - sweep_ang;
	float arc_dist = abs(d_ang) * rad;
	float glove_len = smoothstep(0.64, 0.80, rad) * (1.0 - smoothstep(1.58, 1.72, rad));
	float width_profile = mix(0.115, 0.072, smoothstep(0.85, 1.60, rad));
	float glove = smoothstep(width_profile + 0.045, width_profile * 0.42, arc_dist) * glove_len;
	float swing_env = smoothstep(0.0, 0.08, t) * (1.0 - smoothstep(0.88, 1.0, t));
	glove *= swing_env;

	float clear_edge = smoothstep(sweep_ang - 0.035, sweep_ang + 0.14, ang) * in_arc_band;
	float lead_off = (d_ang + 0.055) * rad;
	float squeegee = exp(-(lead_off * lead_off) * 950.0) * in_arc_band * swing_env;
	float trail_lag = (ang - sweep_ang) * rad;
	float sheen = smoothstep(0.0, 0.06, trail_lag) * exp(-max(trail_lag, 0.0) * 5.5) * in_arc_band * (1.0 - t * 0.55);

	return vec4(clamp(glove, 0.0, 1.0), clamp(clear_edge, 0.0, 1.0), clamp(squeegee, 0.0, 1.0), clamp(sheen, 0.0, 1.0));
}

// Photorealistic translucent moisture beads:
//   - Organic cell sparsity + skewed natural droplet sizes + gravity teardrop sag
//   - Soft convex dome refraction + off-center upper-left radial specular glint + gentle internal caustic
//   - Subtle DARK refractive lower meniscus shadow (NEVER bright uniform hollow circular rings!)
void organic_moisture_beads(
	vec2 uv_in,
	float cells_x,
	float jitter_amt,
	float size_min,
	float size_max,
	float scroll_speed,
	float density_prob,
	float time_val,
	out float out_dome,
	out float out_spec,
	out float out_meniscus,
	out vec2 out_refract,
	out float out_streak
) {
	float cells_y = max(1.0, cells_x / max(aspect_ratio, 0.5));
	vec2 grid = uv_in * vec2(cells_x, cells_y);
	vec2 gi = floor(grid);
	vec2 gf = fract(grid);

	float best_nd = 9.0;
	vec2 best_n2 = vec2(0.0);
	float best_rad = size_min;
	float best_run = 0.0;
	float best_exists = 0.0;
	float best_seed = 0.0;

	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 neighbor = vec2(float(x), float(y));
			vec2 cell_id = gi + neighbor;
			float h_exist = hash21(cell_id + vec2(41.3, 19.7));
			if (h_exist > density_prob) {
				continue;
			}
			vec2 jitter_raw = hash22(cell_id);
			vec2 scatter = mix(vec2(0.12), vec2(0.88), jitter_raw);
			scatter = mix(vec2(0.5), scatter, jitter_amt);
			float h_run = hash21(cell_id + vec2(11.7, 7.3));
			float h_size = hash21(cell_id + vec2(3.17, 9.11));
			float run = fract(h_run + time_val * scroll_speed * (0.35 + h_size * 0.65));
			scatter.y = fract(scatter.y + run);
			vec2 point_pos = neighbor + scatter;
			vec2 diff = gf - point_pos;

			// Organic gravity teardrop sag (slightly taller, subtly fuller lower lobe)
			float sag_w = mix(1.08, 0.90, smoothstep(-0.16, 0.18, diff.y));
			vec2 shaped = vec2(diff.x * sag_w, diff.y * 0.84);
			float rad = mix(size_min, size_max, h_size * h_size);
			float nd = length(shaped) / max(rad, 0.001);
			if (nd < best_nd) {
				best_nd = nd;
				best_n2 = shaped / max(rad, 0.001);
				best_rad = rad;
				best_run = run;
				best_exists = 1.0;
				best_seed = h_size;
			}
		}
	}

	if (best_exists < 0.5 || best_nd >= 1.06) {
		out_dome = 0.0;
		out_spec = 0.0;
		out_meniscus = 0.0;
		out_refract = vec2(0.0);
		out_streak = 0.0;
		return;
	}

	// Organic edge irregularity + soft filled translucent convex dome
	float wobble = (vnoise(uv_in * 88.0 + vec2(best_seed * 19.3, 4.7)) - 0.5) * 0.14;
	float r_eff = clamp(best_nd + wobble, 0.0, 1.25);
	out_dome = smoothstep(1.0, 0.22, r_eff);

	// Soft off-center upper-left radial highlight + subtle internal lower warm caustic fill
	float spec_d = length(best_n2 - vec2(-0.30, -0.34));
	float spec_glint = smoothstep(0.54, 0.04, spec_d);
	float caustic_d = length(best_n2 - vec2(0.22, 0.34));
	float caustic_fill = smoothstep(0.68, 0.08, caustic_d) * 0.28;
	out_spec = clamp((spec_glint * 0.82 + caustic_fill) * out_dome, 0.0, 1.0);

	// Subtle DARK refractive lower meniscus crescent (grounded 3D liquid contact edge, never a bright white ring!)
	vec2 dir_n = best_n2 / max(length(best_n2), 0.0001);
	float lower_arc = clamp(dot(dir_n, vec2(0.16, 0.96)), 0.0, 1.0);
	float edge_band = smoothstep(0.46, 0.86, r_eff) * (1.0 - smoothstep(0.86, 1.04, r_eff));
	out_meniscus = clamp(edge_band * (0.24 + 0.76 * lower_arc), 0.0, 1.0);

	// Smooth convex-lens screen refraction
	out_refract = best_n2 * best_rad * 0.062 * out_dome;

	// Delicate trailing moisture trickle only above larger beads
	float axial_w = smoothstep(0.26, 0.0, abs(best_n2.x)) * step(best_n2.y, 0.0);
	float tail_w = smoothstep(0.88, 0.12, best_run) * smoothstep(0.05, 0.38, best_run);
	out_streak = axial_w * tail_w * smoothstep(0.55, 0.96, best_seed);
}

void fragment() {
	// 33% Vibralert pneumatic facepiece micro-tremor (subtle rattle on bezel/mask, never breaks center aim)
	vec2 vib_off = vec2(0.0);
	if (vibralert_tremor > 0.005) {
		float vx = sin(TIME * 178.0) * 0.65 + sin(TIME * 263.0 + 1.1) * 0.35;
		float vy = cos(TIME * 197.0 + 0.6) * 0.60 + sin(TIME * 241.0 + 2.3) * 0.40;
		vib_off = vec2(vx, vy) * vibralert_tremor * 0.0022;
	}

	vec2 uv = clamp(UV + vib_off, vec2(0.0), vec2(1.0));
	vec2 cen = (uv - vec2(0.5)) * vec2(aspect_ratio, 1.0);

	float vs = visor_sdf(uv);
	float ns = nose_cup_sdf(uv);
	float clear_sdf = max(vs, -ns);
	float edge_soft = fwidth(clear_sdf) * 0.75 + 0.002;
	float rubber = smoothstep(-edge_soft, edge_soft, clear_sdf);
	float inside = 1.0 - rubber;

	float rim_outer = smoothstep(-0.115, -0.006, vs) * (1.0 - smoothstep(-0.006, 0.004, vs));
	float rim_band = smoothstep(-0.055, -0.008, vs) * (1.0 - smoothstep(-0.008, 0.003, vs));
	float nose_rim = smoothstep(0.055, 0.006, ns) * (1.0 - smoothstep(0.006, -0.003, ns));
	float inner_bevel = smoothstep(-0.028, 0.008, vs) * (1.0 - smoothstep(0.008, 0.052, vs));

	// Sculpted matte silicone rubber facepiece + nose cup
	float grain_lo = vnoise(uv * 420.0);
	float grain_hi = vnoise(uv * 910.0);
	float grain = grain_lo * 0.6 + grain_hi * 0.4;
	vec3 rubber_col = vec3(0.045, 0.048, 0.054) + (grain - 0.5) * 0.028;

	vec3 warm_rim = vec3(0.42, 0.19, 0.08) * max(fire_glow, heat_flux_vignette * 0.75);
	vec3 ambient_rim = vec3(0.11, 0.13, 0.16);
	rubber_col += inner_bevel * (warm_rim * 0.58 + ambient_rim * 0.52);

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

		vec4 wipe = wipe_sweep_arc(uv, wipe_progress);
		float wipe_clear = wipe.y;
		float steam_wipe_mult = mix(1.0, wipe_retain_steam, wipe_clear);
		float soot_wipe_mult = mix(1.0, wipe_retain_soot, wipe_clear);

		// 1. Radiant Heat-Shimmer & Molded Polycarbonate Rim Refraction
		float active_heat = heat_shimmer * (1.0 - tic_dim * 0.78);
		vec2 heat_off = vec2(0.0);
		if (active_heat > 0.004) {
			// Buoyant rising convective heat waves (strongest near upper/outer edges, crisp center focus!)
			float thermal_zone = mix(0.55, 1.22, smoothstep(0.92, 0.06, uv.y));
			float center_calm = mix(0.58, 1.0, smoothstep(0.18, 0.72, oval_r));
			vec2 h_uv1 = uv * vec2(7.8, 4.4) + vec2(0.0, TIME * 5.8);
			vec2 h_uv2 = uv * vec2(15.5, 9.2) + vec2(sin(TIME * 2.2) * 0.35, TIME * 10.2);
			float hn1 = vnoise(h_uv1) - 0.5;
			float hn2 = vnoise(h_uv2) - 0.5;
			float wave_x = (hn1 * 0.72 + hn2 * 0.42 + 0.16 * sin(uv.y * 44.0 + TIME * 13.5));
			float wave_y = (hn2 * 0.55 - 0.18 * cos(uv.x * 26.0 + uv.y * 22.0 + TIME * 10.2));
			heat_off = vec2(wave_x, wave_y) * active_heat * thermal_zone * center_calm * 0.0064;
		}

		float rim_refract_w = clamp(rim_outer * 0.85 + nose_rim * 0.55, 0.0, 1.0);
		vec2 rim_off = radial_dir * (rim_outer * 0.011 + nose_rim * 0.004);

		// 2. Zero-Visibility Smoke Veil (interior, behind glass effects)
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

		// 3. External Steam Condensation (edge-biased frosted mist, crisp center sightline!)
		float edge_bias = smoothstep(0.36, 1.02, oval_r);
		float lower_edge_bias = smoothstep(0.48, 0.96, uv.y) * smoothstep(0.24, 0.85, oval_r);
		float upper_bias = smoothstep(0.06, -0.58, cen.y) * smoothstep(0.34, 0.92, oval_r);
		float steam_spatial = clamp(0.10 + edge_bias * 0.84 + upper_bias * 0.44 + lower_edge_bias * 0.36, 0.0, 1.45);
		float steam_n = fbm(uv * 3.15 + vec2(TIME * 0.06, TIME * 0.045));
		float steam_n2 = fbm(uv * 8.40 + vec2(-TIME * 0.10, TIME * 0.075));
		float steam_texture = clamp(0.52 + steam_n * 0.54 + steam_n2 * 0.26, 0.0, 1.35);
		float steam_mask = clamp(steam_fog * steam_spatial * steam_texture * steam_wipe_mult, 0.0, 1.0);
		vec3 steam_rgb = mix(vec3(0.76, 0.80, 0.85), vec3(0.94, 0.68, 0.46), fire_glow * 0.52);
		float steam_a = clamp(steam_mask * 0.38, 0.0, 0.56);

		// 4. Photorealistic Organic Moisture Beads (clustered bottom & outer edges, clear center!)
		float dome_lg = 0.0; float spec_lg = 0.0; float men_lg = 0.0; vec2 ref_lg = vec2(0.0); float str_lg = 0.0;
		float dome_md = 0.0; float spec_md = 0.0; float men_md = 0.0; vec2 ref_md = vec2(0.0); float str_md = 0.0;
		float dome_sm = 0.0; float spec_sm = 0.0; float men_sm = 0.0; vec2 ref_sm = vec2(0.0); float str_sm = 0.0;

		// Natural visor clustering: beads gather near bottom/nose-cup and outer rim while center stays crisp!
		float cluster_noise = 0.72 + 0.42 * vnoise(uv * 5.2 + vec2(2.1, 7.4));
		float drop_cluster = clamp(
			(smoothstep(0.32, 0.96, oval_r) * 0.88 + smoothstep(0.50, 0.96, uv.y) * 0.72) * cluster_noise,
			0.0, 1.0
		);
		float wet = droplet_wetness * drop_cluster;
		if (wet > 0.02) {
			organic_moisture_beads(uv, 15.0, 0.92, 0.08, 0.22, 0.026, 0.38, TIME,
				dome_lg, spec_lg, men_lg, ref_lg, str_lg);
			organic_moisture_beads(uv, 29.0, 0.94, 0.07, 0.19, 0.012, 0.46, TIME * 1.12 + 11.7,
				dome_md, spec_md, men_md, ref_md, str_md);
			organic_moisture_beads(uv, 58.0, 0.90, 0.06, 0.16, 0.003, 0.52, TIME * 0.65 + 4.3,
				dome_sm, spec_sm, men_sm, ref_sm, str_sm);
		}

		float wet_lg = smoothstep(0.14, 0.68, wet);
		float wet_md = smoothstep(0.08, 0.58, wet);
		float wet_sm = smoothstep(0.04, 0.48, wet);

		float drop_dome = clamp(
			dome_lg * wet_lg * 0.78
			+ dome_md * wet_md * 0.52
			+ dome_sm * wet_sm * 0.30,
			0.0, 1.0) * steam_wipe_mult;

		float drop_spec = clamp(
			spec_lg * wet_lg * 0.72
			+ spec_md * wet_md * 0.46
			+ spec_sm * wet_sm * 0.24,
			0.0, 1.0) * steam_wipe_mult;

		float drop_meniscus = clamp(
			men_lg * wet_lg * 0.68
			+ men_md * wet_md * 0.44
			+ men_sm * wet_sm * 0.24,
			0.0, 1.0) * steam_wipe_mult;

		vec2 drop_refract = (ref_lg * wet_lg * 0.65
			+ ref_md * wet_md * 0.40
			+ ref_sm * wet_sm * 0.20) * steam_wipe_mult;

		// 5. Breath-Synced Inner Condensation (nose-cup periphery, clears smoothly on inhale!)
		vec2 nose_l = (uv - vec2(0.41, 0.78)) * vec2(aspect_ratio, 1.0);
		vec2 nose_r = (uv - vec2(0.59, 0.78)) * vec2(aspect_ratio, 1.0);
		float lobe_l = smoothstep(1.02, 0.14, length(nose_l / vec2(0.24, 0.21)));
		float lobe_r = smoothstep(1.02, 0.14, length(nose_r / vec2(0.24, 0.21)));
		vec2 exp_p = (uv - vec2(0.5, 0.81)) * vec2(aspect_ratio, 1.0);
		float center_plume = smoothstep(1.06, 0.20, length(exp_p / vec2(0.36, 0.22))) * smoothstep(-0.14, 0.16, -exp_p.y);
		float breath_shape = clamp(max(center_plume, max(lobe_l, lobe_r) * 0.90), 0.0, 1.0);
		float breath_edge_halo = smoothstep(0.52, 0.98, oval_r) * smoothstep(0.42, 0.90, uv.y);

		float exhale_n = vnoise(uv * 9.5 + vec2(-TIME * 0.22, TIME * 0.38)) * 0.62
			+ vnoise(uv * 22.0 + vec2(TIME * 0.14, TIME * 0.24)) * 0.38;
		float micro_frost = 0.62 + 0.44 * exhale_n;
		float breath_pulse = exhale_fog * breath_shape * micro_frost;
		float breath_persist = breath_residual * clamp(breath_shape * 0.56 + breath_edge_halo * 0.58, 0.0, 1.0) * micro_frost;
		float breath = clamp((breath_pulse + breath_persist * 0.68) * mix(1.0, 0.28, wipe_clear), 0.0, 1.0);
		vec3 breath_rgb = mix(vec3(0.86, 0.90, 0.95), vec3(0.98, 0.78, 0.60), fire_glow * 0.38);
		float breath_a = clamp(breath * 0.46, 0.0, 0.58);

		// 6. Carbon Soot & Ash Grime (outer perimeter & corners, keeping center clear!)
		float corner_d = smoothstep(0.54, 1.04, oval_r);
		float soot_mottle = 0.55 + 0.45 * steam_n2;
		float ash_flecks = smoothstep(0.80, 0.94, vnoise(uv * vec2(125.0 * aspect_ratio, 125.0))) * smoothstep(0.42, 0.92, oval_r);
		float soot = clamp(soot_amount * (corner_d * 0.78 * soot_mottle + ash_flecks * 0.24) * soot_wipe_mult, 0.0, 1.0);
		vec3 soot_rgb = mix(vec3(0.036, 0.031, 0.027), vec3(0.14, 0.12, 0.10), ash_flecks * 0.42);
		float soot_a = clamp(soot * 0.80, 0.0, 0.88);

		// 7. Native-Space Screen Refraction (Heat Shimmer + Rim + Soft Water Beads + Frost Blur)
		float blur_fog = clamp(breath * 0.62 + steam_mask * 0.50, 0.0, 1.0);
		float refract_w = clamp(
			max(max(active_heat * 0.95, rim_refract_w), max(drop_dome * 0.92, blur_fog * 0.48)),
			0.0, 1.0);

		vec3 screen_sample = vec3(0.0);
		if (refract_w > 0.004) {
			vec2 total_uv = clamp(SCREEN_UV + heat_off - drop_refract - rim_off, vec2(0.002), vec2(0.998));
			float sample_lod = blur_fog * 2.1 * (1.0 - drop_dome * 0.88);
			vec3 base_sc = textureLod(screen_tex, total_uv, sample_lod).rgb;

			if (rim_outer > 0.04) {
				vec2 ca_shift = radial_dir * rim_outer * 0.0032;
				float sc_r = textureLod(screen_tex, clamp(total_uv + ca_shift, vec2(0.002), vec2(0.998)), 0.0).r;
				float sc_b = textureLod(screen_tex, clamp(total_uv - ca_shift, vec2(0.002), vec2(0.998)), 0.0).b;
				base_sc = mix(base_sc, vec3(sc_r, base_sc.g, sc_b), rim_outer * 0.72);
			}
			// Subtle dark refractive bottom-rim meniscus directly attenuates the refracted scene behind each bead!
			base_sc *= (1.0 - drop_meniscus * 0.34);
			screen_sample = soft_hdr_cap(base_sc);
		}

		// Water beads locally clear surrounding frost mist and catch soft directional specular highlights
		steam_a *= (1.0 - drop_dome * 0.55);
		vec3 spec_tint = vec3(0.62, 0.68, 0.76) + vec3(0.55, 0.28, 0.10) * fire_glow;
		vec3 bead_dark_tint = vec3(0.04, 0.05, 0.06);
		float meniscus_a = clamp(drop_meniscus * 0.30, 0.0, 0.36);
		float spec_a = clamp(drop_spec * 0.34, 0.0, 0.42);
		vec3 bead_spec_col = clamp(spec_tint, vec3(0.0), vec3(1.0));

		// Delicate gravity-running moisture streaks near lower/outer edges
		float streak_total = clamp(str_lg * wet_lg * 0.46 + str_md * wet_md * 0.24, 0.0, 1.0);
		streak_total *= smoothstep(0.38, 0.88, wet) * steam_wipe_mult;
		vec3 streak_rgb = clamp(steam_rgb * 0.82 + vec3(0.14, 0.16, 0.19), vec3(0.0), vec3(1.0));
		float streak_a = clamp(streak_total * 0.16, 0.0, 0.24);

		// Curved rubber-glove leading silhouette + squeegee water bead + brief wiped sheen
		float glove_a = wipe.x;
		float glove_grain = vnoise(uv * 280.0);
		vec3 glove_rgb = clamp(vec3(0.055, 0.036, 0.025) + (glove_grain - 0.5) * 0.022 + warm_rim * 0.25, vec3(0.0), vec3(1.0));
		float squeegee_a = wipe.z * clamp(steam_fog + droplet_wetness * 0.9, 0.0, 1.0) * 0.46;
		vec3 squeegee_rgb = clamp(vec3(0.72, 0.78, 0.84) + vec3(0.45, 0.25, 0.12) * fire_glow, vec3(0.0), vec3(1.0));
		float wipe_sheen = wipe.w * clamp(steam_fog + droplet_wetness, 0.0, 1.0) * 0.11;

		// 8. OSHA / NFPA Radiant Heat-Flux Edge Vignette (> 4.5 kW/m2) & Flashover Pre-Warning (> 12 kW/m2)
		float vig_ring = smoothstep(0.46, 1.02, oval_r);
		float heat_wave = 0.82 + 0.18 * sin(TIME * 4.8 + atan(cen.y, cen.x) * 5.0);
		float warn_pulse = 0.55 + 0.45 * sin(TIME * 7.8);
		float flux_vig_a = clamp(heat_flux_vignette * vig_ring * 0.44 * heat_wave, 0.0, 0.52) * (1.0 - tic_dim * 0.70);
		float flash_vig_a = clamp(flashover_warn * smoothstep(0.36, 1.00, oval_r) * (0.34 + 0.26 * warn_pulse), 0.0, 0.62) * (1.0 - tic_dim * 0.70);
		vec3 flux_vig_col = mix(vec3(0.86, 0.36, 0.06), vec3(0.98, 0.18, 0.04), clamp(flashover_warn * 0.85, 0.0, 1.0));

		// Peripheral polycarbonate internal-reflection rim sheen
		vec3 rim_sheen_col = (vec3(0.24, 0.30, 0.38) + vec3(0.55, 0.24, 0.09) * max(fire_glow, heat_flux_vignette * 0.8)) * (rim_band * 0.42 + nose_rim * 0.22);

		// 9. Back-to-Front Layer Compositing (sRGB working space -> linear)
		vec3 lc = veil_rgb;
		float la = veil_op;

		lc = mix(lc, soot_rgb, soot_a);
		la = la + soot_a * (1.0 - la);

		lc = mix(lc, streak_rgb, streak_a);
		la = la + streak_a * (1.0 - la);

		lc = mix(lc, steam_rgb, steam_a);
		la = la + steam_a * (1.0 - la);

		// Photorealistic bead shading: subtle dark lower meniscus first, then soft directional specular glint
		lc = mix(lc, bead_dark_tint, meniscus_a);
		la = la + meniscus_a * (1.0 - la);
		lc = mix(lc, bead_spec_col, spec_a);
		la = la + spec_a * (1.0 - la);

		// Inner breath-synced condensation near lower nose-cup periphery
		lc = mix(lc, breath_rgb, breath_a);
		la = la + breath_a * (1.0 - la);

		// Radiant heat-flux edge vignette (> 4.5 kW/m2) & flashover pre-warning (> 12 kW/m2)
		float total_heat_vig = clamp(max(flux_vig_a, flash_vig_a), 0.0, 0.68);
		lc = mix(lc, flux_vig_col, total_heat_vig);
		la = la + total_heat_vig * (1.0 - la);

		// Squeegee bead & gloved hand silhouette
		lc = mix(lc, squeegee_rgb, squeegee_a);
		la = la + squeegee_a * (1.0 - la);
		lc = mix(lc, glove_rgb, glove_a);
		la = la + glove_a * (1.0 - la);

		lc = clamp(lc + rim_sheen_col + vec3(wipe_sheen), vec3(0.0), vec3(1.0));
		la = clamp(la + (rim_band * 0.12 + wipe_sheen * 0.65) * (1.0 - la), 0.0, 1.0);

		vec3 lc_out = mix(lc, to_linear_approx(lc), hdr_linear_io);

		float interior_a = la + refract_w * (1.0 - la);
		vec3 interior_rgb = (lc_out * la + screen_sample * refract_w * (1.0 - la)) / max(interior_a, 0.0001);

		final_a = rubber + interior_a * (1.0 - rubber);
		final_rgb = (rubber_out * rubber + interior_rgb * interior_a * (1.0 - rubber)) / max(final_a, 0.0001);
	}

	COLOR = vec4(max(final_rgb, vec3(0.0)), clamp(final_a, 0.0, 1.0));
}
"""

# ---- Shader material & scene nodes ------------------------------------------
var _shader: Shader = null
var _mat: ShaderMaterial = null
var _visor_rect: ColorRect = null
var _hud: Control = null
var _hint_label: Label = null

# ---- Auto-discovered sibling references (optional zero-coupling telemetry) ---
var _sibling_player: Node = null
var _sibling_heat_eng: Node = null
var _sibling_turnout: Node = null
var _sibling_scan_cd: float = 0.0

# ---- Live public state ------------------------------------------------------
var _active: bool = false
var _hud_visible: bool = true

var _air_frac: float = 1.0
var _air_psi: float = 4500.0
var _pass_state: String = "OFF"
var _smoke_density: float = 0.0
var _smoke_color: Color = Color(0.075, 0.072, 0.067)
var _steam_fraction_input: float = 0.0
var _temp_c: float = 22.0
var _wetness: float = 0.0
var _exhale_pulse_input: float = 0.0
var _fire_glow: float = 0.0
var _tic_fullscreen: bool = false
var _exertion_input: float = -1.0
var _breath_bpm_input: float = -1.0
var _scba_rmv_input: float = -1.0
var _heat_flux_input: float = -1.0
var _heat_flux_override_age: float = INF
var _below_neutral_plane: bool = false
var _thermal_zone: String = "SAFE"
var _vibralert_override: int = -1                 # -1 = derive from air_frac <= 0.33, 0 = false, 1 = true

# ---- Persistent physical state (updated each frame) ------------------------
var _steam_fog: float = 0.0
var _droplets: float = 0.0
var _soot: float = 0.0
var _exhale: float = 0.0
var _breath_phase: float = 0.0
var _breath_residual: float = 0.0
var _effective_bpm: float = 14.0
var _effective_flux_kw_m2: float = 0.0
var _heat_shimmer: float = 0.0
var _heat_flux_vignette: float = 0.0
var _flashover_warn: float = 0.0
var _vibralert_tremor: float = 0.0
var _vibralert_hud_offset: Vector2 = Vector2.ZERO
var _vibralert_haptic_cd: float = 0.0
var _last_exhale_in: float = 0.0
var _wipe_progress: float = 0.0
var _wipe_timer: float = 0.0
var _wipe_pre_steam: float = 0.0
var _wipe_pre_droplets: float = 0.0
var _wipe_pre_soot: float = 0.0
var _clock: float = 0.0

var _is_setup: bool = false


# =============================================================================
# LIFECYCLE
# =============================================================================
func _init() -> void:
	layer = 12
	name = "SCBAMaskOverlay"


func _ready() -> void:
	if not _is_setup:
		_build_ui()
	_sync_visibility()
	set_process(true)


func _build_ui() -> void:
	# Embedded photorealistic shader (Metal 4.0 HDR 2D & WebGL2 safe; zero hollow circular droplet rings!)
	_shader = Shader.new()
	_shader.code = VISOR_SHADER_CODE

	_mat = ShaderMaterial.new()
	_mat.shader = _shader
	_mat.resource_local_to_scene = false

	# Fullscreen ColorRect running the visor shader
	_visor_rect = ColorRect.new()
	_visor_rect.name = "VisorShaderRect"
	_visor_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_visor_rect.color = Color.WHITE
	_visor_rect.material = _mat
	_visor_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_visor_rect)

	# Procedural Scott AV-3000 HT LED HUD overlay (sits ABOVE smoke/condensation so LEDs always read cleanly!)
	_hud = Control.new()
	_hud.name = "SCBAHud"
	_hud.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hud.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hud.draw.connect(_on_hud_draw)
	add_child(_hud)

	# [V] WIPE VISOR hint at the bottom edge (only when lens grime/steam/droplets obscure view)
	_hint_label = Label.new()
	_hint_label.name = "WipeHint"
	_hint_label.text = "[V] WIPE VISOR"
	_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hint_label.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	_hint_label.offset_left = -140
	_hint_label.offset_right = 140
	_hint_label.offset_top = -44
	_hint_label.offset_bottom = -18
	_hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_hint_label.add_theme_color_override("font_color", Color(0.86, 0.91, 1.0, 0.72))
	_hint_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.85))
	_hint_label.add_theme_constant_override("outline_size", 4)
	_hint_label.add_theme_font_size_override("font_size", 16)
	_hint_label.visible = false
	_hud.add_child(_hint_label)

	_push_uniforms()
	_is_setup = true


func _process(dt: float) -> void:
	_clock += dt
	_heat_flux_override_age += dt
	if not _active:
		if _hint_label != null:
			_hint_label.visible = false
		return

	_sync_sibling_physiology(dt)

	# Steam build/decay driven by real compartment physics
	var hot_steam: bool = _steam_fraction_input > STEAM_TRIGGER_FRACTION \
		or (_temp_c > HOT_STEAM_TEMP_C and _wetness > HOT_STEAM_WETNESS)
	if hot_steam:
		var rise: float = STEAM_RISE_PER_S * dt * (0.45 + _steam_fraction_input)
		_steam_fog = minf(1.0, _steam_fog + rise)
	else:
		_steam_fog = maxf(0.0, _steam_fog - STEAM_DECAY_PER_S * dt)

	# Droplets follow wetness input (hose spray or Portland rain)
	if _wetness > 0.20:
		_droplets = minf(1.0, _droplets + DROPLET_RISE_PER_S * dt * _wetness)
	else:
		_droplets = maxf(0.0, _droplets - DROPLET_DECAY_PER_S * dt)

	# Soot darkens slowly under heavy smoke exposure
	if _smoke_density > 0.35:
		_soot = minf(1.0, _soot + SOOT_RISE_PER_S * dt * _smoke_density)
	else:
		_soot = maxf(0.0, _soot - SOOT_DECAY_PER_S * dt)

	# Live radiant heat flux (posture-corrected when RadiantHeatExposureEngine / PlayerController drives it)
	_effective_flux_kw_m2 = _resolve_effective_heat_flux()

	# Breath-synced inner condensation fogging:
	# Smooth asymmetric respiration cycle (exhale blooms near lower nose cup, inhale clears briskly)
	# coupled dynamically to exertion, sprint, victim drag, and thermal heat stress.
	var flux_stress: float = smoothstep(FLUX_NFPA_LIMIT_KW_M2, FLUX_FLASHOVER_PEAK_KW_M2, _effective_flux_kw_m2)
	var temp_stress: float = smoothstep(45.0, 290.0, _temp_c)
	var thermal_stress: float = maxf(flux_stress, temp_stress * (0.35 if _below_neutral_plane else 1.0))
	var inferred_exertion: float = clampf(
		maxf(thermal_stress * 0.85, maxf(_fire_glow * 0.65, _smoke_density * 0.55)),
		0.10, 1.0)
	var exertion: float = clampf(_exertion_input, 0.0, 1.0) if _exertion_input >= 0.0 else inferred_exertion
	var bpm: float = clampf(_breath_bpm_input, 12.0, 44.0) if _breath_bpm_input > 0.0 else lerpf(14.5, 35.5, clampf(exertion * 0.85 + thermal_stress * 0.25, 0.0, 1.0))
	_effective_bpm = bpm

	# If external SCBA telemetry triggers a fresh exhale spike, phase-lock smoothly to exhale onset
	if _exhale_pulse_input > _last_exhale_in + 0.12:
		_breath_phase = 0.06
	_last_exhale_in = _exhale_pulse_input

	_breath_phase = fmod(_breath_phase + dt * (bpm / 60.0), 1.0)
	# Asymmetric physiological waveform: 0.00..0.54 exhale condensation bloom, 0.54..1.00 brisk dry-air inhale clearing
	var cycle_exhale: float = 0.0
	var is_inhaling_now: bool = _breath_phase >= 0.54
	if not is_inhaling_now:
		var u: float = _breath_phase / 0.54
		cycle_exhale = sin(u * PI) * (0.72 + 0.28 * u)
	else:
		var u_in: float = (_breath_phase - 0.54) / 0.46
		cycle_exhale = 0.04 * (1.0 - smoothstep(0.0, 0.35, u_in))

	var breath_amp: float = lerpf(0.20, 0.84, exertion) * (1.0 + thermal_stress * 0.24)
	var auto_exhale: float = clampf(cycle_exhale * breath_amp, 0.0, 1.0)
	var target_exhale: float = maxf(_exhale_pulse_input, auto_exhale)
	if target_exhale > _exhale:
		_exhale = move_toward(_exhale, target_exhale, dt * 5.0)
	else:
		# Clears noticeably faster during dry SCBA compressed-air inhalation
		var clear_rate: float = EXHALE_DECAY_PER_S * (1.45 if is_inhaling_now else 0.90)
		_exhale = maxf(target_exhale, _exhale - clear_rate * dt)

	# Warm residual condensation halo under heavy exertion & heat (clears down visibly on inhalation)
	var inhale_clear_dip: float = 1.0 - 0.42 * smoothstep(0.54, 0.86, _breath_phase)
	var residual_target: float = clampf((exertion * 0.38 + thermal_stress * 0.42 + _steam_fog * 0.22) * inhale_clear_dip, 0.0, 0.85)
	_breath_residual = move_toward(_breath_residual, residual_target, dt * (0.58 if residual_target > _breath_residual else 0.48))

	# Radiant heat-flux edge vignette (> 4.5 kW/m2 NFPA limit), flashover pre-warning (> 12 kW/m2) & thermal shimmer
	# Drops swiftly when crouching below the neutral plane so the player immediately feels the thermal relief!
	var heat_target: float = _compute_heat_shimmer_target()
	var vig_target: float = _compute_heat_flux_vignette_target()
	var flash_target: float = _compute_flashover_warn_target()
	_heat_shimmer = move_toward(_heat_shimmer, heat_target, dt * (2.6 if heat_target > _heat_shimmer else 3.8))
	_heat_flux_vignette = move_toward(_heat_flux_vignette, vig_target, dt * (2.8 if vig_target > _heat_flux_vignette else 4.2))
	_flashover_warn = move_toward(_flashover_warn, flash_target, dt * (3.2 if flash_target > _flashover_warn else 4.8))

	# 33% NFPA 1981 / 3M Scott Vibralert pneumatic end-of-service HUD & mask tremor (pulsed on inhalation!)
	_update_vibralert_tremor(dt, is_inhaling_now)

	# Curved rubber-glove wipe animation
	if _wipe_timer > 0.0:
		_wipe_timer = maxf(0.0, _wipe_timer - dt)
		_wipe_progress = clampf(1.0 - (_wipe_timer / WIPE_DURATION_S), 0.0, 1.0)
		if _wipe_timer <= 0.0:
			_wipe_progress = 0.0
			_wipe_pre_steam = 0.0
			_wipe_pre_droplets = 0.0
			_wipe_pre_soot = 0.0
	else:
		_wipe_progress = 0.0

	_push_uniforms()
	if _hud != null:
		_hud.queue_redraw()
	if _hint_label != null:
		var needs_wipe: bool = _steam_fog > HUD_STEAM_HINT_THRESHOLD or _droplets > 0.56 or _soot > 0.52
		_hint_label.visible = _hud_visible and needs_wipe


# =============================================================================
# PUBLIC API
# =============================================================================
func set_mask_active(active: bool) -> void:
	if _active == active:
		return
	_active = active
	_sync_visibility()
	if not active:
		_wipe_timer = 0.0
		_wipe_progress = 0.0
		_wipe_pre_steam = 0.0
		_wipe_pre_droplets = 0.0
		_wipe_pre_soot = 0.0
		_heat_shimmer = 0.0
		_heat_flux_vignette = 0.0
		_flashover_warn = 0.0
		_vibralert_tremor = 0.0
		_vibralert_hud_offset = Vector2.ZERO
		if _hint_label != null:
			_hint_label.visible = false
	elif _hud != null:
		_hud.queue_redraw()


func is_mask_active() -> bool:
	return _active


## Accepted keys (all optional):
##   air_frac (float 0..1), air_psi (float), pass_state (String: OFF|ARMED|PRE_ALARM|FULL_ALARM|VIBRALERT),
##   smoke_density (float 0..1), smoke_color (Color), steam_fraction (float 0..1), temp_c (float),
##   wetness (float 0..1), exhale_pulse (float 0..1), fire_glow (float 0..1), tic_fullscreen (bool),
##   exertion_01 (float 0..1), breath_rate_bpm (float), scba_rmv_lpm (float),
##   heat_flux_kw_m2 / effective_flux_kw_m2 (float), below_neutral_plane (bool),
##   thermal_zone (String), vibralert_active (bool)
func update_mask_state(params: Dictionary) -> void:
	if params.has("air_frac"):
		_air_frac = clampf(float(params["air_frac"]), 0.0, 1.0)
	if params.has("air_psi"):
		_air_psi = maxf(0.0, float(params["air_psi"]))
		if not params.has("air_frac"):
			_air_frac = clampf(_air_psi / 4500.0, 0.0, 1.0)
	if params.has("pass_state"):
		var ps: String = String(params["pass_state"]).to_upper()
		if ps == "OFF" or ps == "ARMED" or ps == "PRE_ALARM" or ps == "FULL_ALARM" or ps == "VIBRALERT":
			_pass_state = ps
	if params.has("smoke_density"):
		_smoke_density = clampf(float(params["smoke_density"]), 0.0, 1.0)
	if params.has("smoke_color"):
		var col_val: Variant = params["smoke_color"]
		if col_val is Color:
			_smoke_color = col_val
	if params.has("steam_fraction"):
		_steam_fraction_input = clampf(float(params["steam_fraction"]), 0.0, 1.0)
	if params.has("temp_c"):
		_temp_c = float(params["temp_c"])
	if params.has("wetness"):
		_wetness = clampf(float(params["wetness"]), 0.0, 1.0)
	if params.has("exhale_pulse"):
		_exhale_pulse_input = clampf(float(params["exhale_pulse"]), 0.0, 1.0)
	if params.has("fire_glow"):
		_fire_glow = clampf(float(params["fire_glow"]), 0.0, 1.0)
	if params.has("tic_fullscreen"):
		_tic_fullscreen = bool(params["tic_fullscreen"])
	if params.has("exertion_01"):
		_exertion_input = clampf(float(params["exertion_01"]), 0.0, 1.0)
	if params.has("breath_rate_bpm"):
		_breath_bpm_input = float(params["breath_rate_bpm"])
	if params.has("scba_rmv_lpm"):
		_scba_rmv_input = maxf(0.0, float(params["scba_rmv_lpm"]))
	if params.has("heat_flux_kw_m2"):
		_heat_flux_input = maxf(0.0, float(params["heat_flux_kw_m2"]))
		_heat_flux_override_age = 0.0
	elif params.has("effective_flux_kw_m2"):
		_heat_flux_input = maxf(0.0, float(params["effective_flux_kw_m2"]))
		_heat_flux_override_age = 0.0
	if params.has("below_neutral_plane"):
		_below_neutral_plane = bool(params["below_neutral_plane"])
	if params.has("thermal_zone"):
		_thermal_zone = String(params["thermal_zone"]).to_upper()
	if params.has("vibralert_active"):
		_vibralert_override = 1 if bool(params["vibralert_active"]) else 0

	# Keep instant radiant heat visuals responsive even on single-frame snapshots
	_effective_flux_kw_m2 = _resolve_effective_heat_flux()
	var h_target: float = _compute_heat_shimmer_target()
	if h_target > _heat_shimmer:
		_heat_shimmer = lerpf(_heat_shimmer, h_target, 0.5)
	var v_target: float = _compute_heat_flux_vignette_target()
	_heat_flux_vignette = lerpf(_heat_flux_vignette, v_target, 0.5)
	var f_target: float = _compute_flashover_warn_target()
	_flashover_warn = lerpf(_flashover_warn, f_target, 0.5)

	_push_uniforms()
	if _hud != null and _active:
		_hud.queue_redraw()


func trigger_visor_wipe() -> void:
	if not _active:
		return
	_wipe_pre_steam = maxf(_steam_fog, _wipe_pre_steam)
	_wipe_pre_droplets = maxf(_droplets, _wipe_pre_droplets)
	_wipe_pre_soot = maxf(_soot, _wipe_pre_soot)

	_wipe_timer = WIPE_DURATION_S
	_wipe_progress = 0.001
	_steam_fog = _steam_fog * (1.0 - WIPE_CLEAR_FRACTION)
	_droplets = _droplets * (1.0 - WIPE_CLEAR_FRACTION)
	_soot = _soot * (1.0 - WIPE_SOOT_CLEAR_FRACTION)
	_breath_residual = _breath_residual * 0.35
	_push_uniforms()


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	if _hud != null:
		_hud.visible = vis
	if _hint_label != null and not vis:
		_hint_label.visible = false


func get_mask_debug_state() -> Dictionary:
	return {
		"active": _active,
		"hud_visible": _hud_visible,
		"air_frac": _air_frac,
		"air_psi": _air_psi,
		"pass_state": _pass_state,
		"smoke_density": _smoke_density,
		"smoke_color": _smoke_color,
		"steam_fraction_input": _steam_fraction_input,
		"temp_c": _temp_c,
		"wetness": _wetness,
		"fire_glow": _fire_glow,
		"tic_fullscreen": _tic_fullscreen,
		"steam_fog": _steam_fog,
		"droplets": _droplets,
		"soot": _soot,
		"exhale": _exhale,
		"breath_residual": _breath_residual,
		"breath_rate_bpm": _effective_bpm,
		"scba_rmv_lpm": _scba_rmv_input,
		"heat_flux_kw_m2": _effective_flux_kw_m2,
		"heat_flux_vignette": _heat_flux_vignette,
		"flashover_warn": _flashover_warn,
		"below_neutral_plane": _below_neutral_plane,
		"thermal_zone": _thermal_zone,
		"heat_shimmer": _heat_shimmer,
		"vibralert_active": _is_vibralert_active(),
		"vibralert_tremor": _vibralert_tremor,
		"wipe_progress": _wipe_progress,
		"wipe_timer": _wipe_timer,
		"led_pressure_green": _led_pressure_green_count(),
		"led_pressure_amber": _led_pressure_amber_count(),
		"led_pressure_crimson": _is_crimson_alarm(),
		"perimeter_pulse": _is_perimeter_pulse(),
	}


# =============================================================================
# INTERNAL HELPERS & SIBLING PHYSIOLOGY COUPLING
# =============================================================================
func _sync_visibility() -> void:
	visible = _active
	if _visor_rect != null:
		_visor_rect.visible = _active
	if _hud != null:
		_hud.visible = _active and _hud_visible


func _sync_sibling_physiology(dt: float) -> void:
	_sibling_scan_cd -= dt
	if _sibling_scan_cd <= 0.0:
		_sibling_scan_cd = 0.5
		var p: Node = get_parent()
		if p != null:
			if not is_instance_valid(_sibling_heat_eng):
				var he: Variant = p.get("exposure_engine")
				_sibling_heat_eng = he as Node if (he is Node and is_instance_valid(he)) else p.get_node_or_null(^"RadiantHeatExposureEngine")
			if not is_instance_valid(_sibling_player):
				var pl: Variant = p.get("player")
				_sibling_player = pl as Node if (pl is Node and is_instance_valid(pl)) else p.get_node_or_null(^"Player_Firefighter")
			if not is_instance_valid(_sibling_turnout):
				var tc: Variant = p.get("turnout_ctrl")
				_sibling_turnout = tc as Node if (tc is Node and is_instance_valid(tc)) else p.get_node_or_null(^"TurnoutDonningController")

	# Pull live posture-corrected radiant flux & breathing cadence if caller didn't override this tick
	if _heat_flux_override_age > 0.20:
		if is_instance_valid(_sibling_heat_eng) and _sibling_heat_eng.has_method("get_firefighter_physiology"):
			var phys: Dictionary = _sibling_heat_eng.call("get_firefighter_physiology")
			if not phys.is_empty():
				_heat_flux_input = maxf(0.0, float(phys.get("effective_flux_kw_m2", 0.0)))
				_below_neutral_plane = bool(phys.get("below_neutral_plane", false))
				_thermal_zone = String(phys.get("thermal_zone", "SAFE")).to_upper()
				_exertion_input = clampf(float(phys.get("exertion_01", _exertion_input)), 0.0, 1.0)
				_breath_bpm_input = float(phys.get("breath_rate_bpm", _breath_bpm_input))
				_scba_rmv_input = float(phys.get("scba_rmv_lpm", _scba_rmv_input))
		elif is_instance_valid(_sibling_player):
			var eff_v: Variant = _sibling_player.get("effective_flux_kwm2")
			if eff_v != null:
				_heat_flux_input = maxf(0.0, float(eff_v))
			if _sibling_player.has_method("get_exertion_snapshot"):
				var exs: Dictionary = _sibling_player.call("get_exertion_snapshot")
				_exertion_input = clampf(float(exs.get("exertion_01", 0.0)), 0.0, 1.0)
			var bpm_v: Variant = _sibling_player.get("breath_rate_bpm")
			if bpm_v != null and float(bpm_v) > 1.0:
				_breath_bpm_input = float(bpm_v)
			var smk_v: Variant = _sibling_player.get("smoke_state")
			if smk_v is Dictionary:
				_below_neutral_plane = bool((smk_v as Dictionary).get("below_neutral_plane", false))


func _resolve_effective_heat_flux() -> float:
	if _heat_flux_input >= 0.0:
		return _heat_flux_input
	# Fallback physical estimate from ambient gas temp when driven standalone without heat_flux_kw_m2
	if _temp_c <= 65.0:
		return 0.0
	var tk: float = _temp_c + 273.15
	var ta: float = 293.15
	var q_gas: float = 0.65 * 5.67e-11 * maxf(0.0, tk * tk * tk * tk - ta * ta * ta * ta) + 0.014 * maxf(_temp_c - 60.0, 0.0)
	return q_gas * (0.20 if _below_neutral_plane else 1.0)


func _compute_heat_shimmer_target() -> float:
	if _tic_fullscreen:
		return 0.0
	var flux_shimmer: float = smoothstep(FLUX_NFPA_LIMIT_KW_M2, FLUX_FLASHOVER_WARN_KW_M2, _effective_flux_kw_m2) * 0.48 \
		+ smoothstep(FLUX_FLASHOVER_WARN_KW_M2, FLUX_FLASHOVER_PEAK_KW_M2, _effective_flux_kw_m2) * 0.52
	var temp_eff: float = _temp_c * (0.35 if _below_neutral_plane else 1.0)
	var pre_heat: float = smoothstep(HEAT_SHIMMER_ONSET_C, HEAT_SHIMMER_STRONG_C, temp_eff) * 0.26
	var high_heat: float = smoothstep(HEAT_SHIMMER_STRONG_C, HEAT_SHIMMER_PEAK_C, temp_eff) * 0.68
	var radiant_flame: float = smoothstep(0.58, 0.96, _fire_glow) * smoothstep(210.0, HEAT_SHIMMER_STRONG_C, temp_eff) * 0.30
	return clampf(maxf(flux_shimmer, pre_heat + high_heat + radiant_flame), 0.0, 1.0)


func _compute_heat_flux_vignette_target() -> float:
	if _tic_fullscreen:
		return 0.0
	# > 4.5 kW/m2 OSHA / NFPA protective limit onset, rising smoothly through 12+ kW/m2
	return clampf(smoothstep(FLUX_NFPA_LIMIT_KW_M2, FLUX_FLASHOVER_PEAK_KW_M2, _effective_flux_kw_m2), 0.0, 1.0)


func _compute_flashover_warn_target() -> float:
	if _tic_fullscreen:
		return 0.0
	# > 12.0 kW/m2 flashover pre-warning — drops dramatically when crouching below neutral plane!
	return clampf(smoothstep(FLUX_FLASHOVER_WARN_KW_M2, FLUX_FLASHOVER_PEAK_KW_M2, _effective_flux_kw_m2), 0.0, 1.0)


func _is_vibralert_active() -> bool:
	if _vibralert_override == 1:
		return true
	if _vibralert_override == 0:
		return false
	return _air_frac <= AIR_FRAC_AMBER_MID or _pass_state == "VIBRALERT"


func _update_vibralert_tremor(dt: float, is_inhaling_now: bool) -> void:
	_vibralert_haptic_cd = maxf(0.0, _vibralert_haptic_cd - dt)
	if not _is_vibralert_active():
		_vibralert_tremor = move_toward(_vibralert_tremor, 0.0, dt * 6.0)
		_vibralert_hud_offset = _vibralert_hud_offset.lerp(Vector2.ZERO, 1.0 - exp(-18.0 * dt))
		return

	var urgency: float = clampf(1.0 - (_air_frac / maxf(AIR_FRAC_AMBER_MID, 0.01)), 0.0, 1.0)
	# Real 3M Scott Vibralert pulses physically in the regulator on inhalation (with residual hum below 15% air)
	var inhale_env: float = 0.0
	if is_inhaling_now:
		var u_in: float = (_breath_phase - 0.54) / 0.46
		inhale_env = sin(clampf(u_in, 0.0, 1.0) * PI)
	var base_hum: float = 0.22 * smoothstep(0.18, 0.04, _air_frac)
	var target_tremor: float = clampf(maxf(inhale_env * lerpf(0.45, 1.0, urgency), base_hum), 0.0, 1.0)
	_vibralert_tremor = move_toward(_vibralert_tremor, target_tremor, dt * 8.5)

	var px_amp: float = lerpf(1.4, 3.6, urgency) * _vibralert_tremor
	_vibralert_hud_offset = Vector2(
		sin(_clock * 186.0) * px_amp,
		cos(_clock * 214.0 + 0.7) * px_amp * 0.78
	)

	# Subtle tactile gamepad buzz synced to Vibralert inhalation burst
	if inhale_env > 0.65 and _vibralert_haptic_cd <= 0.0:
		_vibralert_haptic_cd = 1.4
		var pads := Input.get_connected_joypads()
		if not pads.is_empty():
			Input.start_joy_vibration(pads[0], lerpf(0.14, 0.30, urgency), lerpf(0.10, 0.24, urgency), 0.14)


func _push_uniforms() -> void:
	if _mat == null:
		return
	var wiping: bool = _wipe_timer > 0.0
	var wipe_tail_blend: float = smoothstep(0.84, 1.0, _wipe_progress) if wiping else 1.0
	var shader_steam: float = lerpf(maxf(_steam_fog, _wipe_pre_steam), _steam_fog, wipe_tail_blend) if wiping else _steam_fog
	var shader_drop: float = lerpf(maxf(_droplets, _wipe_pre_droplets), _droplets, wipe_tail_blend) if wiping else _droplets
	var shader_soot: float = lerpf(maxf(_soot, _wipe_pre_soot), _soot, wipe_tail_blend) if wiping else _soot

	_mat.set_shader_parameter("smoke_density", _smoke_density)
	_mat.set_shader_parameter("smoke_color", Vector3(_smoke_color.r, _smoke_color.g, _smoke_color.b))
	_mat.set_shader_parameter("steam_fog", shader_steam)
	_mat.set_shader_parameter("droplet_wetness", shader_drop)
	_mat.set_shader_parameter("exhale_fog", _exhale)
	_mat.set_shader_parameter("soot_amount", shader_soot)
	_mat.set_shader_parameter("wipe_progress", _wipe_progress)
	_mat.set_shader_parameter("fire_glow", _fire_glow)
	_mat.set_shader_parameter("tic_dim", 1.0 if _tic_fullscreen else 0.0)
	_mat.set_shader_parameter("aspect_ratio", _current_aspect())
	_mat.set_shader_parameter("hdr_linear_io", _hdr_linear_io())
	_mat.set_shader_parameter("heat_shimmer", _heat_shimmer)
	_mat.set_shader_parameter("heat_flux_vignette", _heat_flux_vignette)
	_mat.set_shader_parameter("flashover_warn", _flashover_warn)
	_mat.set_shader_parameter("vibralert_tremor", _vibralert_tremor)
	_mat.set_shader_parameter("breath_residual", _breath_residual)
	_mat.set_shader_parameter("wipe_retain_steam", 1.0 - WIPE_CLEAR_FRACTION)
	_mat.set_shader_parameter("wipe_retain_soot", 1.0 - WIPE_SOOT_CLEAR_FRACTION)


func _current_aspect() -> float:
	var vp: Viewport = get_viewport()
	if vp == null:
		return 1.6667
	var sz: Vector2 = vp.get_visible_rect().size
	if sz.y < 0.5:
		return 1.6667
	return clampf(sz.x / sz.y, 0.5, 3.0)


func _hdr_linear_io() -> float:
	var vp: Viewport = get_viewport()
	if vp == null:
		return 1.0
	if vp.has_method("is_using_hdr_2d"):
		return 1.0 if vp.call("is_using_hdr_2d") else 0.0
	return 1.0


# ---- Scott AV-3000 HT / Air-Pak HUD LED state (4 green -> 2 green -> amber -> flashing red low-air) ----
func _led_pressure_green_count() -> int:
	if _air_frac > AIR_FRAC_GREEN_HI:
		return 4
	elif _air_frac > AIR_FRAC_GREEN_MID:
		return 2
	return 0


func _led_pressure_amber_count() -> int:
	if _air_frac > AIR_FRAC_GREEN_MID:
		return 0
	elif _air_frac > AIR_FRAC_AMBER_MID:
		return 1
	return 0


func _is_crimson_alarm() -> bool:
	return _air_frac <= AIR_FRAC_AMBER_MID


func _is_perimeter_pulse() -> bool:
	return _air_frac <= AIR_FRAC_CRIMSON_STROBE


func _draw_scott_led_bezel(center: Vector2, half_w: float, half_h: float) -> void:
	var rect := Rect2(center - Vector2(half_w, half_h), Vector2(half_w * 2.0, half_h * 2.0))
	var bg_col := Color(0.025, 0.028, 0.034, 0.78)
	var rim_col := Color(0.18, 0.21, 0.25, 0.50)
	_hud.draw_rect(rect, bg_col, true)
	_hud.draw_rect(rect, rim_col, false, 1.5)


func _draw_optical_led(center: Vector2, led_r: float, body_col: Color, glow_col: Color, smoke_scatter: float, is_lit: bool) -> void:
	var col_ring := Color(0.18, 0.21, 0.25, 0.72)
	var col_hot := Color(1.0, 1.0, 1.0, 0.78 if is_lit else 0.14)
	if is_lit and glow_col.a > 0.001:
		var outer_a: float = clampf(glow_col.a * (0.34 + 0.38 * smoke_scatter), 0.0, 0.55)
		var outer_r: float = led_r * (3.4 + 1.5 * smoke_scatter)
		_hud.draw_circle(center, outer_r, Color(glow_col.r, glow_col.g, glow_col.b, outer_a))
		_hud.draw_circle(center, led_r * 2.05, Color(glow_col.r, glow_col.g, glow_col.b, clampf(glow_col.a * 0.92, 0.0, 0.78)))
	_hud.draw_circle(center, led_r * 1.18, col_ring)
	_hud.draw_circle(center, led_r, body_col)
	if is_lit:
		_hud.draw_circle(center, led_r * 0.52, Color(minf(body_col.r + 0.35, 1.0), minf(body_col.g + 0.35, 1.0), minf(body_col.b + 0.35, 1.0), 0.85))
	_hud.draw_circle(center + Vector2(-led_r * 0.26, -led_r * 0.26), led_r * 0.34, col_hot)


# ---- Procedural Scott AV-3000 HT Heads-Up Display (HUD) LED Bar --------------
func _on_hud_draw() -> void:
	if not _active or _hud == null or not _hud_visible:
		return

	var vp_size: Vector2 = _hud.size
	if vp_size.x < 1.0 or vp_size.y < 1.0:
		vp_size = _hud.get_viewport_rect().size
	if vp_size.x < 1.0 or vp_size.y < 1.0:
		return

	var short_side: float = minf(vp_size.x, vp_size.y)
	var led_r: float = clampf(short_side * 0.0112, 5.2, 14.5)
	var spacing: float = led_r * 2.75
	var row_y: float = vp_size.y * 0.792
	var smoke_scatter: float = clampf(maxf(_smoke_density, _steam_fog * 0.85), 0.0, 1.0)
	var vib_off: Vector2 = _vibralert_hud_offset

	var green_ct: int = _led_pressure_green_count()
	var amber_ct: int = _led_pressure_amber_count()
	var crimson: bool = _is_crimson_alarm()
	var perimeter_pulse: bool = _is_perimeter_pulse()
	var vib_active: bool = _is_vibralert_active()

	# Crisp high-contrast Scott optical LED palette
	var col_green := Color(0.14, 0.98, 0.44, 0.99)
	var col_green_glow := Color(0.08, 0.88, 0.34, 0.56)
	var col_amber := Color(1.00, 0.74, 0.08, 0.99)
	var col_amber_glow := Color(1.00, 0.56, 0.04, 0.58)
	var col_crimson := Color(1.00, 0.12, 0.08, 1.00)
	var col_crimson_glow := Color(1.00, 0.05, 0.04, 0.68)
	var col_off := Color(0.08, 0.10, 0.12, 0.82)

	# Pressure LED cluster — LEFT of the nose cup (trembles authentically during 33% Vibralert!)
	var left_cx: float = vp_size.x * 0.34
	var left_origin := Vector2(left_cx, row_y) + vib_off
	_draw_scott_led_bezel(left_origin, spacing * 2.08, led_r * 1.82)

	var flash_phase: float = 0.5 + 0.5 * sin(_clock * TAU * LED_STROBE_HZ)
	var amber_pulse: float = 0.82 + 0.18 * (0.5 + 0.5 * sin(_clock * TAU * 1.25))
	for i in range(4):
		var cx: float = left_origin.x + (float(i) - 1.5) * spacing
		var center := Vector2(cx, left_origin.y)

		var body_color: Color = col_off
		var glow_color := Color(0.0, 0.0, 0.0, 0.0)
		var is_lit: bool = false

		if i < green_ct:
			body_color = col_green
			glow_color = col_green_glow
			is_lit = true
		elif i < amber_ct:
			body_color = Color(col_amber.r, col_amber.g, col_amber.b, col_amber.a * amber_pulse)
			glow_color = Color(col_amber_glow.r, col_amber_glow.g, col_amber_glow.b, col_amber_glow.a * amber_pulse)
			is_lit = true
		elif crimson and (i == 0 or (perimeter_pulse and i == 1)):
			var alt_phase: float = flash_phase if i == 0 else (1.0 - flash_phase)
			var lit: bool = alt_phase > 0.45
			body_color = col_crimson if lit else col_off
			glow_color = Color(col_crimson_glow.r, col_crimson_glow.g, col_crimson_glow.b, col_crimson_glow.a * alt_phase)
			is_lit = lit

		_draw_optical_led(center, led_r, body_color, glow_color, smoke_scatter, is_lit)

	# PASS / Vibralert status LED — RIGHT of the nose cup
	var right_cx: float = vp_size.x * 0.66
	var pass_center := Vector2(right_cx, row_y) + vib_off
	_draw_scott_led_bezel(pass_center, led_r * 2.15, led_r * 1.82)

	var pass_body: Color = col_off
	var pass_glow := Color(0.0, 0.0, 0.0, 0.0)
	var pass_lit: bool = false
	match _pass_state:
		"ARMED":
			var armed_phase: float = 0.48 + 0.52 * (0.5 + 0.5 * sin(_clock * TAU * PASS_ARMED_HZ))
			pass_body = Color(0.12, 0.95, 0.44, 0.98 * armed_phase)
			pass_glow = Color(0.08, 0.86, 0.36, 0.50 * armed_phase)
			pass_lit = true
		"PRE_ALARM":
			var pre_toggle: bool = fmod(_clock * PASS_PRE_HZ, 1.0) < 0.5
			pass_body = col_amber if pre_toggle else col_crimson
			pass_glow = col_amber_glow if pre_toggle else col_crimson_glow
			pass_lit = true
		"FULL_ALARM", "VIBRALERT":
			var full_toggle: bool = fmod(_clock * PASS_FULL_HZ, 1.0) < 0.5
			pass_body = col_crimson if full_toggle else col_amber
			pass_glow = col_crimson_glow if full_toggle else col_amber_glow
			pass_lit = true
		_:
			pass_body = col_off
			pass_glow = Color(0.0, 0.0, 0.0, 0.0)
			pass_lit = false

	_draw_optical_led(pass_center, led_r, pass_body, pass_glow, smoke_scatter, pass_lit)

	var font: Font = ThemeDB.fallback_font

	# 33% Vibralert end-of-service subtle regulator tremor arc + crisp EoSTI callout under pressure LEDs
	if vib_active:
		var vib_a: float = clampf(0.32 + 0.58 * maxf(_vibralert_tremor, flash_phase * 0.55), 0.0, 0.92)
		var vib_col := col_crimson.lerp(col_amber, 0.30 * (1.0 - _vibralert_tremor))
		vib_col.a = vib_a
		# Twin subtle vibrating bracket ticks flanking the pressure LED bezel
		var bx: float = spacing * 2.28
		var bh: float = led_r * 1.45
		_hud.draw_line(left_origin + Vector2(-bx, -bh), left_origin + Vector2(-bx, bh), vib_col, 2.2, true)
		_hud.draw_line(left_origin + Vector2(bx, -bh), left_origin + Vector2(bx, bh), vib_col, 2.2, true)
		if font != null:
			var vtxt: String = "VIBRALERT — LOW AIR (%d%%)" % int(round(_air_frac * 100.0))
			var vsz: Vector2 = font.get_string_size(vtxt, HORIZONTAL_ALIGNMENT_LEFT, -1, 11)
			_hud.draw_string(
				font,
				Vector2(left_origin.x - vsz.x * 0.5, left_origin.y + led_r * 3.15),
				vtxt,
				HORIZONTAL_ALIGNMENT_LEFT,
				-1,
				11,
				Color(1.0, 0.32, 0.16, clampf(0.65 + 0.35 * flash_phase, 0.0, 0.98))
			)

	# Flashover pre-warning diegetic visor prompt (> 12 kW/m2 — vanishes when crouching below neutral plane!)
	if _flashover_warn > 0.12 and not _tic_fullscreen and font != null:
		var w_pulse: float = 0.62 + 0.38 * (0.5 + 0.5 * sin(_clock * TAU * 2.4))
		var w_txt: String = "HIGH HEAT FLUX (%.1f kW/m2) — GET LOW [C]!" % _effective_flux_kw_m2 if not _below_neutral_plane else "FLASHOVER RADIANT HEAT (%.1f kW/m2)!" % _effective_flux_kw_m2
		var wsz: Vector2 = font.get_string_size(w_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 13)
		var wx: float = vp_size.x * 0.5 - wsz.x * 0.5
		var wy: float = vp_size.y * 0.165
		var wa: float = clampf(_flashover_warn * w_pulse, 0.0, 0.95)
		_hud.draw_rect(Rect2(wx - 12.0, wy - 15.0, wsz.x + 24.0, 22.0), Color(0.18, 0.02, 0.01, wa * 0.68), true)
		_hud.draw_string(font, Vector2(wx, wy), w_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Color(1.0, 0.42, 0.14, wa))

	# Low-air critical crimson visor perimeter pulse (< 12% air)
	if perimeter_pulse:
		var pulse_a: float = 0.14 + 0.24 * flash_phase
		var rim_color := Color(1.0, 0.06, 0.04, pulse_a)
		var cx: float = vp_size.x * 0.5 + vib_off.x * 0.5
		var cy: float = vp_size.y * 0.5 + vib_off.y * 0.5
		var rx: float = vp_size.x * 0.40
		var ry: float = vp_size.y * 0.38
		var points := PackedVector2Array()
		var segs: int = 72
		for j in range(segs + 1):
			var t: float = float(j) / float(segs) * TAU
			points.append(Vector2(cx + cos(t) * rx, cy + sin(t) * ry))
		_hud.draw_polyline(points, rim_color, clampf(short_side * 0.008, 2.0, 6.0), true)
