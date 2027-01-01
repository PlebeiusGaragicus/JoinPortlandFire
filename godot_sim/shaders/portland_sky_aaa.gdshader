shader_type sky;

// V11-I3 AAA PHYSICALLY INSPIRED PACIFIC NORTHWEST SKY, VOLUMETRIC FBM CLOUDS & STORM LIGHTNING
// Built for Portland Fire Station 9 & FMA 09 (Godot 4.8 Forward+ Metal, Apple M2 optimized)
// Features:
//   - Crisp Portland cerulean zenith & pale-blue horizon Rayleigh/Mie atmosphere
//   - Rich Pacific NW golden-hour crimson/amber horizon scatter (~05:30-07:30 / 18:30-20:30)
//   - Crisp Cyberpunk indigo-teal urban night skyglow reflecting downtown Portland along -X (West)
//   - Subtle crisp starfield & realistic crescent/gibbous/full lunar disc with maria on clear nights
//   - Physical HDR solar disk + Mie forward-scattering aureole around LIGHT0_DIRECTION
//   - Continuous multi-octave domain-warped FBM cumulus/overcast/rainstorm clouds
//     with directional self-shadowing, silver-lining edges, shaded undersides & seamless horizon fade
//   - Electric blue-white Pacific NW thunderstorm sheet-lightning illuminating cloud underbellies
//   - Damp Pacific NW forest/earth ground hemisphere bounce for photorealistic IBL

uniform float cloud_cover : hint_range(0.0, 1.0) = 0.28;
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform vec2 wind_offset = vec2(0.0, 0.0);
uniform float fog_haze : hint_range(0.0, 1.0) = 0.0;
uniform float sky_energy : hint_range(0.1, 2.5) = 1.0;
uniform vec3 sun_dir_fallback = vec3(-0.45, 0.65, 0.61);
uniform vec3 moon_dir = vec3(-0.42, 0.67, 0.61);
uniform float lightning_flash : hint_range(0.0, 1.0) = 0.0;
uniform vec2 lightning_dir = vec2(-0.78, -0.32);
uniform float moon_phase : hint_range(0.0, 1.0) = 0.72;

// Precision-safe hashes (zero sin() banding on Apple Silicon Metal GPUs)
float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float hash31(vec3 p3) {
	p3 = fract(p3 * 0.1031);
	p3 += dot(p3, p3.zyx + 31.32);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm5(vec2 p) {
	float v = 0.0;
	float amp = 0.50;
	mat2 rot = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 5; i++) {
		v += amp * vnoise(p);
		p = rot * p * 2.04 + vec2(13.7, 29.3);
		amp *= 0.50;
	}
	return v;
}

float fbm3(vec2 p) {
	float v = 0.0;
	float amp = 0.52;
	mat2 rot = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 3; i++) {
		v += amp * vnoise(p);
		p = rot * p * 2.12 + vec2(7.3, 19.1);
		amp *= 0.48;
	}
	return v;
}

// Evaluates volumetric-look multi-octave cumulus & layered PNW stratus density
float eval_cloud_density(vec2 uv, float cover, float rain, float t) {
	if (cover <= 0.01) {
		return 0.0;
	}
	// Gentle organic domain warp so clouds billow rather than tiling
	vec2 warp = vec2(
		fbm3(uv * 0.42 + vec2(t * 0.010, -t * 0.007)),
		fbm3(uv * 0.42 + vec2(5.4 - t * 0.008, 2.8 + t * 0.009))
	) - 0.5;

	vec2 q = uv + warp * mix(0.62, 0.38, cover);
	float base_shape = fbm5(q * 0.72);

	// Billowy cumulus cauliflower ridges (stronger in fair-weather cumulus, softer in stratus)
	float detail = fbm3(q * 2.15 + vec2(t * 0.014, -t * 0.011));
	float billow = 1.0 - abs(detail * 2.0 - 1.0);
	float puff = mix(base_shape, base_shape * 0.74 + billow * 0.26, 1.0 - cover * 0.48);

	// Secondary high-deck layered stratus fill for authentic moody PNW overcast/rain
	float stratus = fbm3(uv * 0.34 + warp * 0.25 + vec2(11.2, 4.7));
	float combined = mix(puff, max(puff, stratus * 0.88 + 0.14), smoothstep(0.52, 0.96, cover));

	// Coverage threshold maps 0.0 -> clear, 0.35 -> puffy fair-weather cumulus, 0.80 -> overcast, 1.0 -> thick storm
	float thresh = mix(0.84, 0.18, pow(max(cover, 0.0001), 0.88));
	float softness = mix(0.15, 0.28, cover * 0.75 + rain * 0.25);
	float dens = smoothstep(thresh, thresh + softness, combined);

	// Thick storm stratus fills gaps evenly when rain_intensity is high
	float storm_fill = smoothstep(0.75, 1.0, cover) * (0.28 + rain * 0.48);
	dens = clamp(dens + storm_fill * (0.55 + 0.45 * stratus), 0.0, 1.0);
	return dens;
}

// High-altitude wispy Pacific NW cirrus streaks
float eval_cirrus(vec2 uv, float cover, float t) {
	float cirrus_vis = smoothstep(0.06, 0.32, cover) * (1.0 - smoothstep(0.68, 0.94, cover));
	if (cirrus_vis <= 0.001) {
		return 0.0;
	}
	vec2 cuv = uv * vec2(0.32, 0.68) + vec2(t * 0.004, t * 0.002);
	float w = fbm3(cuv + vec2(fbm3(cuv * 1.4), 0.0) * 0.55);
	return smoothstep(0.54, 0.82, w) * cirrus_vis * 0.42;
}

// Crisp procedural starry night sky (disabled in cubemap pass to prevent IBL specular noise)
vec3 eval_stars(vec3 dir, float night_w, float city_suppress, float t) {
	if (night_w <= 0.05 || dir.y <= 0.04) {
		return vec3(0.0);
	}
	vec3 star_acc = vec3(0.0);
	float low_scint = mix(0.22, 0.42, 1.0 - smoothstep(0.08, 0.48, dir.y));
	// Layer 1: brighter primary magnitude stars with realistic B/A/G/K spectral tints
	vec3 cell1 = floor(dir * 205.0);
	float h1 = hash31(cell1);
	if (h1 > 0.9942) {
		vec3 center1 = normalize(cell1 + 0.5);
		float d1 = length(dir - center1) * 205.0;
		float twinkle = (1.0 - low_scint) + low_scint * sin(t * (1.5 + fract(h1 * 97.3) * 3.0) + h1 * 62.8);
		float mag1 = smoothstep(0.9942, 1.0, h1);
		float b1 = (1.0 - smoothstep(0.03, 0.38, d1)) * twinkle * (0.45 + 1.55 * mag1);
		float spec = fract(h1 * 43.1);
		vec3 tint1 = mix(vec3(0.74, 0.87, 1.0), vec3(1.0, 0.90, 0.72), spec);
		star_acc += tint1 * b1 * 1.85;
	}
	// Layer 2: crisp faint background pinpoints
	vec3 cell2 = floor(dir * 390.0);
	float h2 = hash31(cell2 + 19.7);
	if (h2 > 0.9958) {
		vec3 center2 = normalize(cell2 + 0.5);
		float d2 = length(dir - center2) * 390.0;
		float b2 = (1.0 - smoothstep(0.06, 0.44, d2)) * smoothstep(0.9958, 1.0, h2);
		star_acc += vec3(0.76, 0.86, 1.0) * b2 * 1.05;
	}
	float horizon_att = smoothstep(0.05, 0.36, dir.y) * (1.0 - city_suppress * 0.65);
	return star_acc * night_w * horizon_att;
}

// Realistic crescent / gibbous / full lunar disc with subtle maria & earthshine (zero cost outside lunar cone)
vec3 eval_moon_disc(vec3 dir, vec3 m_dir, float moon_dot, float phase) {
	if (moon_dot < 0.9982) {
		return vec3(0.0);
	}
	vec3 m_up = abs(m_dir.y) < 0.95 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
	vec3 m_right = normalize(cross(m_up, m_dir));
	vec3 m_ortho_up = cross(m_dir, m_right);

	// Photographic lunar angular radius (~0.95 deg so crescent & maria read crisply in sky)
	float m_rad = 0.0168;
	vec2 m_uv = vec2(dot(dir, m_right), dot(dir, m_ortho_up)) / m_rad;
	float m_r2 = dot(m_uv, m_uv);
	if (m_r2 >= 1.0) {
		return vec3(0.0);
	}

	float m_z = sqrt(max(1.0 - m_r2, 0.0));
	vec3 m_n = vec3(m_uv.x, m_uv.y, m_z);

	// Phase angle: 0.0 = new, 0.25 = crisp crescent, 0.5 = quarter, 1.0 = full moon
	float p_clamped = clamp(phase, 0.04, 1.0);
	float phase_ang = (1.0 - p_clamped) * 3.14159265;
	vec3 phase_l = normalize(vec3(sin(phase_ang), 0.20 * sin(phase_ang), cos(phase_ang)));

	float ndl = dot(m_n, phase_l);
	float lit_side = smoothstep(-0.07, 0.20, ndl);
	float earthshine = 0.065;

	// Subtle lunar maria highlands/basins (2 cheap vnoise taps only inside tiny lunar disc)
	float maria_a = vnoise(m_uv * 2.65 + vec2(1.7, -0.9));
	float maria_b = vnoise(m_uv * 5.80 + vec2(-2.3, 3.1));
	float maria = mix(0.68, 1.08, smoothstep(0.28, 0.76, maria_a * 0.68 + maria_b * 0.32));

	float limb_aa = 1.0 - smoothstep(0.88, 1.0, m_r2);
	float limb_dark = mix(0.80, 1.0, pow(max(m_z, 0.0001), 0.35));

	vec3 moon_lit_col = vec3(0.94, 0.96, 1.00) * maria * limb_dark * 3.6;
	vec3 moon_dark_col = vec3(0.26, 0.34, 0.48) * maria;
	return mix(moon_dark_col * earthshine, moon_lit_col, lit_side) * limb_aa;
}

void sky() {
	vec3 dir = normalize(EYEDIR);
	vec3 sun_dir = (LIGHT0_ENABLED && length(LIGHT0_DIRECTION) > 0.1)
		? normalize(LIGHT0_DIRECTION)
		: normalize(sun_dir_fallback);
	vec3 m_dir = normalize(moon_dir);

	float view_y = dir.y;
	float sun_y = sun_dir.y;
	float sun_dot = dot(dir, sun_dir);
	float moon_dot = dot(dir, m_dir);

	// Smooth solar elevation phase weights (no pow() on negative bases for Metal safety!)
	float day_t = smoothstep(-0.04, 0.24, sun_y);
	float sunset_d = (sun_y - 0.060) / 0.165;
	float sunset_t = exp(-(sunset_d * sunset_d));
	// Broad Pacific NW golden-hour scatter window (~05:30-07:30 / 18:30-20:30, zero impact at midday!)
	float golden_d = (sun_y - 0.165) / 0.155;
	float golden_t = exp(-(golden_d * golden_d)) * smoothstep(-0.03, 0.06, sun_y);
	float twilight_t = smoothstep(-0.22, -0.02, sun_y) * (1.0 - smoothstep(-0.02, 0.14, sun_y));
	float night_t = 1.0 - smoothstep(-0.16, 0.04, sun_y);

	// Azimuth alignment with sun for warm golden/crimson horizon glow
	vec2 dir_xz = normalize(dir.xz + vec2(1e-5, 0.0));
	vec2 sun_xz = normalize(sun_dir.xz + vec2(1e-5, 0.0));
	float sun_azim_align = clamp(dot(dir_xz, sun_xz) * 0.5 + 0.5, 0.0001, 1.0);
	float sun_side = pow(sun_azim_align, 2.3);
	float sun_tight = pow(sun_azim_align, 5.2);

	// Western horizon alignment (-X = Downtown Portland skyline & West Hills!)
	vec2 pdx_west_dir = normalize(vec2(-0.97, -0.24));
	float west_raw = clamp(dot(dir_xz, pdx_west_dir), 0.0, 1.0);
	float west_dome = pow(max(west_raw, 0.0001), 2.1);
	float west_core = pow(max(west_raw, 0.0001), 4.6);

	// Sheet-lightning azimuth localization
	vec2 l_dir = normalize(lightning_dir + vec2(1e-5, 0.0));
	float l_align = clamp(dot(dir_xz, l_dir) * 0.5 + 0.5, 0.0001, 1.0);
	float l_focus = 0.34 + 0.66 * pow(l_align, 2.5);
	float l_core = pow(l_align, 4.8);

	// --- 1. PHYSICALLY INSPIRED PACIFIC NW RAYLEIGH / MIE ATMOSPHERE ---
	float up_y = clamp(view_y, 0.0, 1.0);
	float inv_up = max(1.0 - up_y, 0.0001);
	float h_grad = pow(inv_up, 2.8);
	float h_band = pow(inv_up, 5.4);
	float h_tight = pow(inv_up, 8.6);

	// Clear Portland cerulean-blue zenith -> sunlit pale-blue horizon
	vec3 day_zenith = vec3(0.095, 0.315, 0.780);
	vec3 day_mid    = vec3(0.235, 0.535, 0.905);
	vec3 day_horiz  = vec3(0.660, 0.825, 0.965);
	vec3 col_day = mix(day_zenith, day_mid, smoothstep(0.0, 0.58, h_grad));
	col_day = mix(col_day, day_horiz, h_grad * 0.72 + h_tight * 0.28);

	// Subtle warm golden-hour amber scatter infused into lower sky during ~18:30-19:30 / 06:30-07:30
	vec3 gold_scatter = mix(vec3(0.88, 0.56, 0.42), vec3(1.26, 0.66, 0.26), sun_side);
	col_day = mix(col_day, gold_scatter, golden_t * (h_band * 0.42 + h_tight * 0.30) * (0.35 + 0.65 * sun_side) * (1.0 - cloud_cover * 0.45));

	// Rich Pacific NW golden-hour crimson / molten-amber sunset & sunrise palette
	vec3 set_zenith  = vec3(0.068, 0.125, 0.365);
	vec3 set_alpen   = vec3(0.460, 0.185, 0.340);  // Anti-solar violet-rose Belt of Venus
	vec3 set_crimson = vec3(1.180, 0.275, 0.205);  // Deep PNW crimson-coral horizon scatter
	vec3 set_amber   = vec3(1.360, 0.575, 0.190);  // Molten golden-amber solar horizon band
	vec3 set_mid_col = mix(set_alpen, set_crimson, 0.32 + 0.68 * sun_side);
	vec3 set_horiz   = mix(set_crimson, set_amber, 0.30 + 0.70 * sun_side);
	vec3 col_sunset  = mix(set_zenith, set_mid_col, pow(inv_up, 2.0));
	col_sunset = mix(col_sunset, set_horiz, h_band * 0.78 + h_tight * 0.22);
	col_sunset += vec3(0.48, 0.16, 0.05) * sun_tight * h_tight;

	// Civil / nautical twilight with crimson-indigo transition
	vec3 twi_zenith = vec3(0.016, 0.032, 0.102);
	vec3 twi_horiz  = mix(vec3(0.072, 0.088, 0.175), vec3(0.560, 0.195, 0.175), sun_side);
	vec3 col_twi = mix(twi_zenith, twi_horiz, pow(inv_up, 2.7));

	// Crisp Cyberpunk indigo-teal Portland night sky + western downtown skyline glow (-X)
	float urban_bounce = 1.0 + cloud_cover * 0.48 + rain_intensity * 0.36;
	vec3 ngt_zenith     = vec3(0.011, 0.020, 0.056);
	vec3 ngt_east_horiz = vec3(0.034, 0.050, 0.094);
	vec3 pdx_teal_glow  = vec3(0.052, 0.185, 0.265) * urban_bounce;
	vec3 pdx_neon_base  = vec3(0.145, 0.078, 0.185) * urban_bounce;
	vec3 ngt_horiz      = mix(ngt_east_horiz, pdx_teal_glow, west_dome * 0.78) + pdx_neon_base * west_core * 0.42;
	vec3 col_night      = mix(ngt_zenith, ngt_east_horiz, pow(inv_up, 2.6));
	// Sculpted western skyline glow dome rising cleanly above the West Hills along -X
	col_night += pdx_teal_glow * west_dome * pow(inv_up, 3.8) * 0.85;
	col_night += pdx_neon_base * west_core * h_tight * 0.55;

	// Blend base clear atmosphere smoothly across full 24h cycle
	vec3 atmo = col_night;
	atmo = mix(atmo, col_twi, twilight_t);
	atmo = mix(atmo, col_day, day_t);
	atmo = mix(atmo, col_sunset, sunset_t * (0.82 - cloud_cover * 0.26));

	// Horizon color reference (used for seamless cloud horizon fade & ground horizon stitch)
	vec3 day_horiz_warm = mix(day_horiz, gold_scatter, golden_t * 0.58 * (0.35 + 0.65 * sun_side) * (1.0 - cloud_cover * 0.45));
	vec3 clear_horiz_ref = ngt_horiz;
	clear_horiz_ref = mix(clear_horiz_ref, twi_horiz, twilight_t);
	clear_horiz_ref = mix(clear_horiz_ref, day_horiz_warm, day_t);
	clear_horiz_ref = mix(clear_horiz_ref, set_horiz, sunset_t * (0.82 - cloud_cover * 0.26));

	// Overcast / storm / fog atmospheric desaturation (keeps crisp blue on clear days!)
	float overcast_atmo = smoothstep(0.48, 0.96, cloud_cover);
	vec3 pnw_gray_day = mix(vec3(0.46, 0.51, 0.57), vec3(0.24, 0.27, 0.31), rain_intensity);
	vec3 pnw_gray_set = vec3(0.48, 0.28, 0.26) * (1.0 - rain_intensity * 0.42);
	vec3 pnw_gray_ngt = mix(vec3(0.032, 0.044, 0.078), vec3(0.056, 0.138, 0.195), west_dome * 0.72);
	vec3 overcast_col = mix(pnw_gray_ngt, pnw_gray_day, day_t);
	overcast_col = mix(overcast_col, pnw_gray_set, sunset_t * 0.58);

	float haze_mix = clamp(overcast_atmo * 0.62 + rain_intensity * 0.32 + fog_haze * 0.78, 0.0, 0.94);
	atmo = mix(atmo, overcast_col * mix(0.84, 1.06, h_grad), haze_mix);
	vec3 horiz_ref = mix(clear_horiz_ref, overcast_col * 1.06, haze_mix);

	// Atmospheric electric blue-white storm sheet-lightning pulse
	if (lightning_flash > 0.001) {
		float l_sky_env = smoothstep(-0.02, 0.14, view_y);
		vec3 l_atmo_col = mix(vec3(0.42, 0.66, 1.15), vec3(0.80, 0.92, 1.24), l_core * lightning_flash);
		float l_str = lightning_flash * l_focus * (0.26 + 0.34 * rain_intensity + 0.22 * night_t);
		atmo += l_atmo_col * l_str * l_sky_env;
		horiz_ref += vec3(0.40, 0.62, 1.08) * lightning_flash * l_focus * (0.24 + 0.22 * rain_intensity);
	}

	// --- 2. PHYSICAL SOLAR DISK + MIE FORWARD-SCATTERING AUREOLE ---
	vec3 sun_col = mix(vec3(1.0, 0.96, 0.88), vec3(1.0, 0.44, 0.16), clamp(sunset_t * 0.94 + golden_t * 0.35, 0.0, 1.0));
	if (LIGHT0_ENABLED && LIGHT0_ENERGY > 0.08) {
		sun_col = mix(sun_col, LIGHT0_COLOR, 0.42);
	}
	float sun_above = smoothstep(-0.03, 0.04, sun_y);
	float sun_clear_vis = (1.0 - smoothstep(0.68, 0.96, cloud_cover)) * (1.0 - rain_intensity * 0.85) * (1.0 - fog_haze * 0.78);
	float sun_dot_pos = max(sun_dot, 0.0001);
	float moon_dot_pos = max(moon_dot, 0.0001);

	if (view_y > -0.02 && sun_above > 0.001) {
		float mie_wide = pow(sun_dot_pos, 6.0) * (0.18 + sunset_t * 0.44 + golden_t * 0.20);
		float mie_mid  = pow(sun_dot_pos, 48.0) * (0.55 + sunset_t * 0.50);
		float mie_core = pow(sun_dot_pos, 650.0) * 2.8;
		float disk_peak = AT_CUBEMAP_PASS ? 5.5 : 18.0;
		float sun_disk = smoothstep(0.99982, 0.99996, sun_dot) * disk_peak;
		float horizon_clip = smoothstep(-0.01, 0.025, view_y);
		atmo += sun_col * (mie_wide * 0.74 + (mie_mid + mie_core) * sun_clear_vis) * sun_above * horizon_clip;
		atmo += sun_col * sun_disk * sun_clear_vis * sun_above * horizon_clip;
	}

	// Crisp starry night sky & realistic crescent/full lunar disc + moonlight halo
	if (view_y > 0.0 && night_t > 0.02) {
		float moon_vis = (1.0 - cloud_cover * 0.78) * (1.0 - fog_haze * 0.85) * night_t;
		float phase_bright = 0.28 + 0.72 * clamp(moon_phase, 0.0, 1.0);
		float moon_halo = (pow(moon_dot_pos, 18.0) * 0.14 + pow(moon_dot_pos, 180.0) * 0.36) * phase_bright;
		atmo += vec3(0.62, 0.78, 1.0) * moon_halo * moon_vis;
		if (AT_CUBEMAP_PASS) {
			float moon_ib_disk = smoothstep(0.99975, 0.99993, moon_dot) * 1.2 * phase_bright;
			atmo += vec3(0.70, 0.82, 1.0) * moon_ib_disk * moon_vis;
		} else {
			float moon_disc_vis = (1.0 - smoothstep(0.45, 0.92, cloud_cover)) * (1.0 - fog_haze * 0.88) * night_t;
			atmo += eval_moon_disc(dir, m_dir, moon_dot, moon_phase) * moon_disc_vis;
			float star_clear = (1.0 - smoothstep(0.24, 0.78, cloud_cover)) * (1.0 - fog_haze * 0.90);
			float moon_glare = smoothstep(0.992, 0.9992, moon_dot) * phase_bright;
			float city_suppress = clamp(west_dome * pow(inv_up, 2.2) + moon_glare, 0.0, 1.0);
			atmo += eval_stars(dir, night_t * star_clear, city_suppress, TIME);
		}
	}

	// --- 3. CONTINUOUS VOLUMETRIC-LOOK MULTI-OCTAVE FBM CLOUDS ---
	vec3 sky_col = atmo;
	if (view_y > 0.0 && cloud_cover > 0.01) {
		// Curved spherical cloud shell projection (eliminates horizon stretching & seam artifacts!)
		float curved_y = max(view_y, 0.001) + 0.125 * pow(inv_up, 2.4);
		vec2 dome_uv = dir.xz / curved_y;
		vec2 cloud_uv = dome_uv * 0.78 + wind_offset;

		// High wispy cirrus layer (ignites crimson/amber at sunset/golden hour!)
		float cirrus = eval_cirrus(dome_uv * 0.95 + wind_offset * 0.45, cloud_cover, TIME);
		if (cirrus > 0.002) {
			vec3 cirrus_col = mix(vec3(0.07, 0.11, 0.19), vec3(0.96, 0.98, 1.0), day_t);
			cirrus_col = mix(cirrus_col, vec3(1.22, 0.50, 0.30), clamp(sunset_t * 0.90 + golden_t * 0.38, 0.0, 1.0));
			float cirrus_fade = smoothstep(0.02, 0.24, view_y);
			sky_col = mix(sky_col, cirrus_col, cirrus * cirrus_fade * (1.0 - fog_haze * 0.7));
		}

		// Main volumetric cumulus / layered PNW overcast / rainstorm deck
		float dens = eval_cloud_density(cloud_uv, cloud_cover, rain_intensity, TIME);
		if (dens > 0.002) {
			// Two directional optical-depth samples toward sun for true volumetric top/underside contrast!
			vec2 sun_proj = normalize(sun_dir.xz + vec2(1e-5, 0.0)) * mix(0.28, 0.12, clamp(sun_y, 0.0, 1.0));
			float d1 = eval_cloud_density(cloud_uv + sun_proj * 0.18, cloud_cover, rain_intensity, TIME);
			float d2 = eval_cloud_density(cloud_uv + sun_proj * 0.46, cloud_cover, rain_intensity, TIME);
			float optical_depth = d1 * 0.62 + d2 * 0.38;

			// Beer-Lambert sunlight transmittance + silver-lining powder scatter
			float shadow_k = mix(2.15, 3.65, rain_intensity * 0.7 + smoothstep(0.65, 1.0, cloud_cover) * 0.3);
			float direct_lit = exp(-optical_depth * shadow_k);
			float powder = 1.0 - exp(-dens * 2.5);
			float silver_lining = (pow(sun_dot_pos, 7.0) * 0.45 + pow(sun_dot_pos, 32.0) * 0.68)
				* (1.0 - dens * 0.55) * sun_above * (1.0 - rain_intensity * 0.72);

			// Lit cloud tops & sunlit warm edges
			vec3 c_top_day = mix(vec3(1.06, 1.05, 1.03), vec3(0.76, 0.79, 0.83), smoothstep(0.62, 0.98, cloud_cover));
			c_top_day = mix(c_top_day, vec3(0.46, 0.49, 0.54), rain_intensity * 0.82);
			c_top_day = mix(c_top_day, vec3(1.18, 0.82, 0.56), golden_t * 0.45 * (1.0 - rain_intensity * 0.70));
			vec3 c_top_set = mix(vec3(1.36, 0.62, 0.30), vec3(0.64, 0.36, 0.32), rain_intensity * 0.72);
			vec3 c_top_twi = vec3(0.36, 0.22, 0.34);
			vec3 c_top_ngt = vec3(0.048, 0.070, 0.122) + vec3(0.07, 0.095, 0.15) * pow(moon_dot_pos, 8.0) * (0.35 + 0.65 * moon_phase);

			vec3 cloud_lit_col = c_top_ngt;
			cloud_lit_col = mix(cloud_lit_col, c_top_twi, twilight_t);
			cloud_lit_col = mix(cloud_lit_col, c_top_day, day_t);
			cloud_lit_col = mix(cloud_lit_col, c_top_set, sunset_t * 0.90);

			// Realistic darker shaded cloud undersides (brooding storm slate + western Cyberpunk teal city bounce at night!)
			vec3 c_base_day = mix(vec3(0.44, 0.52, 0.64), vec3(0.30, 0.34, 0.40), smoothstep(0.55, 0.95, cloud_cover));
			c_base_day = mix(c_base_day, vec3(0.14, 0.16, 0.20), rain_intensity * 0.88);
			vec3 c_base_set = mix(vec3(0.34, 0.18, 0.28), vec3(0.18, 0.12, 0.17), rain_intensity * 0.72);
			vec3 pdx_cloud_bounce = mix(vec3(0.024, 0.038, 0.068), vec3(0.062, 0.158, 0.215), west_dome * (0.45 + 0.55 * h_grad));
			pdx_cloud_bounce += vec3(0.078, 0.042, 0.095) * west_core * (0.35 + 0.65 * h_grad);
			vec3 c_base_ngt = mix(vec3(0.022, 0.034, 0.062), pdx_cloud_bounce, cloud_cover * (0.50 + 0.50 * h_grad));

			vec3 cloud_shade_col = c_base_ngt;
			cloud_shade_col = mix(cloud_shade_col, c_base_set, max(twilight_t * 0.72, sunset_t * 0.88));
			cloud_shade_col = mix(cloud_shade_col, c_base_day, day_t * (1.0 - sunset_t * 0.55));

			// Combine underside ambient + self-shadowed top illumination + sunlit silver/crimson rim!
			float lit_weight = clamp(direct_lit * mix(0.55, 1.15, powder) * (0.28 + 0.72 * clamp(sun_y * 2.4 + 0.35, 0.0, 1.0)), 0.0, 1.0);
			float underside_ao = mix(1.0, 0.66, dens * (0.55 + 0.45 * rain_intensity));
			vec3 cloud_col = mix(cloud_shade_col * underside_ao, cloud_lit_col, lit_weight);
			cloud_col += sun_col * silver_lining * 0.88;

			// Electric blue-white Pacific NW thunderstorm sheet-lightning underbelly glow!
			if (lightning_flash > 0.001) {
				float fissure = (0.42 + 0.92 * (1.0 - dens * 0.50)) * smoothstep(0.05, 0.52, dens);
				float underbelly = lightning_flash * (0.46 + 0.84 * l_focus + 1.10 * l_core * (1.0 - optical_depth * 0.55)) * fissure;
				vec3 bolt_col = mix(vec3(0.48, 0.74, 1.22), vec3(0.92, 0.97, 1.30), l_core * lightning_flash);
				cloud_col += bolt_col * underbelly * (0.72 + 0.58 * rain_intensity + 0.38 * night_t);
			}

			// Atmospheric aerial perspective & 100% seamless horizon fade
			float dist_fade = smoothstep(0.005, 0.20, view_y);
			float alpha = clamp(dens * mix(0.92, 0.98, rain_intensity) * smoothstep(0.0, 0.11, view_y), 0.0, 0.98);
			cloud_col = mix(horiz_ref, cloud_col, dist_fade * (1.0 - fog_haze * 0.72));
			sky_col = mix(sky_col, cloud_col, alpha);
		}
	}

	// --- 4. LUSH DAMP PACIFIC NW GROUND HEMISPHERE BOUNCE (FOR PHOTOREALISTIC IBL) ---
	if (view_y < 0.0) {
		float down_t = clamp(-view_y, 0.0, 1.0);
		vec3 gnd_day   = mix(vec3(0.135, 0.168, 0.118), vec3(0.085, 0.102, 0.095), rain_intensity * 0.65 + cloud_cover * 0.25);
		vec3 gnd_set   = vec3(0.105, 0.072, 0.058);
		vec3 gnd_night = vec3(0.010, 0.016, 0.026);
		vec3 gnd_col = mix(gnd_night, gnd_day, day_t);
		gnd_col = mix(gnd_col, gnd_set, sunset_t * 0.68);
		gnd_col = mix(gnd_col, horiz_ref * 0.72, fog_haze * 0.75);
		if (lightning_flash > 0.001) {
			gnd_col += vec3(0.09, 0.14, 0.24) * lightning_flash;
		}

		// Seamless stitch right at horizon (view_y == 0.0 matches horiz_ref identically!)
		sky_col = mix(horiz_ref, gnd_col, smoothstep(0.0, 0.22, down_t));
	}

	COLOR = max(sky_col * sky_energy, vec3(0.0));
}
