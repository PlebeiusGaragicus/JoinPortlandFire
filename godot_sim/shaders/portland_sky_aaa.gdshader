shader_type sky;

// V8 AAA PHYSICALLY INSPIRED PACIFIC NORTHWEST SKY & VOLUMETRIC-LOOK FBM CLOUDS
// Built for Portland Fire Station 9 & FMA 09 (Godot 4.8 Forward+ Metal)
// Features:
//   - Crisp Portland cerulean zenith & pale-blue horizon Rayleigh/Mie atmosphere
//   - Authentic Pacific NW golden-amber / coral sunset & deep indigo twilight
//   - Starry navy night sky with subtle moonlight halo
//   - Physical HDR solar disk + Mie forward-scattering aureole around LIGHT0_DIRECTION
//   - Continuous multi-octave domain-warped FBM cumulus/overcast/rainstorm clouds
//     with directional self-shadowing, silver-lining edges, shaded undersides & seamless horizon fade
//   - Damp Pacific NW forest/earth ground hemisphere bounce for photorealistic IBL

uniform float cloud_cover : hint_range(0.0, 1.0) = 0.28;
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform vec2 wind_offset = vec2(0.0, 0.0);
uniform float fog_haze : hint_range(0.0, 1.0) = 0.0;
uniform float sky_energy : hint_range(0.1, 2.5) = 1.0;
uniform vec3 sun_dir_fallback = vec3(-0.45, 0.65, 0.61);
uniform vec3 moon_dir = vec3(-0.42, 0.67, 0.61);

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
	float thresh = mix(0.84, 0.18, pow(cover, 0.88));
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
vec3 eval_stars(vec3 dir, float night_w, float t) {
	if (night_w <= 0.05 || dir.y <= 0.04) {
		return vec3(0.0);
	}
	vec3 star_acc = vec3(0.0);
	// Layer 1: brighter primary stars
	vec3 cell1 = floor(dir * 210.0);
	float h1 = hash31(cell1);
	if (h1 > 0.9945) {
		vec3 center1 = normalize(cell1 + 0.5);
		float d1 = length(dir - center1) * 210.0;
		float twinkle = 0.72 + 0.28 * sin(t * (1.6 + fract(h1 * 97.3) * 2.8) + h1 * 62.8);
		float b1 = smoothstep(0.42, 0.04, d1) * twinkle * smoothstep(0.9945, 1.0, h1);
		vec3 tint1 = mix(vec3(0.80, 0.88, 1.0), vec3(1.0, 0.92, 0.78), fract(h1 * 43.1));
		star_acc += tint1 * b1 * 2.1;
	}
	// Layer 2: subtle faint background stars
	vec3 cell2 = floor(dir * 380.0);
	float h2 = hash31(cell2 + 19.7);
	if (h2 > 0.996) {
		vec3 center2 = normalize(cell2 + 0.5);
		float d2 = length(dir - center2) * 380.0;
		float b2 = smoothstep(0.48, 0.08, d2) * smoothstep(0.996, 1.0, h2);
		star_acc += vec3(0.75, 0.84, 0.98) * b2 * 0.95;
	}
	float horizon_att = smoothstep(0.05, 0.34, dir.y);
	return star_acc * night_w * horizon_att;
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
	float sunset_d = (sun_y - 0.055) / 0.155;
	float sunset_t = exp(-(sunset_d * sunset_d));
	float twilight_t = smoothstep(-0.22, -0.02, sun_y) * (1.0 - smoothstep(-0.02, 0.14, sun_y));
	float night_t = 1.0 - smoothstep(-0.16, 0.04, sun_y);

	// Azimuth alignment with sun for warm western sunset horizon glow
	vec2 dir_xz = normalize(dir.xz + vec2(1e-5, 0.0));
	vec2 sun_xz = normalize(sun_dir.xz + vec2(1e-5, 0.0));
	float sun_azim_align = clamp(dot(dir_xz, sun_xz) * 0.5 + 0.5, 0.0001, 1.0);
	float sun_side = pow(sun_azim_align, 2.4);

	// --- 1. PHYSICALLY INSPIRED PACIFIC NW RAYLEIGH / MIE ATMOSPHERE ---
	float up_y = clamp(view_y, 0.0, 1.0);
	float inv_up = max(1.0 - up_y, 0.0001);
	float h_grad = pow(inv_up, 2.8);
	float h_tight = pow(inv_up, 8.2);

	// Clear Portland cerulean-blue zenith -> sunlit pale-blue horizon
	vec3 day_zenith = vec3(0.095, 0.315, 0.780);
	vec3 day_mid    = vec3(0.235, 0.535, 0.905);
	vec3 day_horiz  = vec3(0.660, 0.825, 0.965);
	vec3 col_day = mix(day_zenith, day_mid, smoothstep(0.0, 0.58, h_grad));
	col_day = mix(col_day, day_horiz, h_grad * 0.72 + h_tight * 0.28);

	// Golden-amber / coral Pacific NW sunset palette
	vec3 set_zenith = vec3(0.075, 0.145, 0.375);
	vec3 set_anti_h = vec3(0.450, 0.315, 0.425);
	vec3 set_sun_h  = vec3(1.180, 0.485, 0.205);
	vec3 set_coral  = vec3(1.020, 0.385, 0.265);
	vec3 set_horiz  = mix(set_anti_h, mix(set_coral, set_sun_h, sun_side), 0.35 + 0.65 * sun_side);
	vec3 col_sunset = mix(set_zenith, set_horiz, pow(inv_up, 2.1));

	// Civil / nautical twilight
	vec3 twi_zenith = vec3(0.018, 0.036, 0.105);
	vec3 twi_horiz  = mix(vec3(0.095, 0.105, 0.185), vec3(0.440, 0.215, 0.185), sun_side);
	vec3 col_twi = mix(twi_zenith, twi_horiz, pow(inv_up, 2.8));

	// Deep rain-indigo Cyberpunk Portland night sky + warm sodium-violet urban horizon light-pollution glow
	vec3 ngt_zenith = vec3(0.014, 0.024, 0.052);
	vec3 ngt_horiz  = vec3(0.072, 0.054, 0.068);
	vec3 col_night = mix(ngt_zenith, ngt_horiz, pow(inv_up, 2.8));

	// Blend base clear atmosphere smoothly across full 24h cycle
	vec3 atmo = col_night;
	atmo = mix(atmo, col_twi, twilight_t);
	atmo = mix(atmo, col_day, day_t);
	atmo = mix(atmo, col_sunset, sunset_t * (0.78 - cloud_cover * 0.28));

	// Horizon color reference (used for seamless cloud horizon fade & ground horizon stitch)
	vec3 clear_horiz_ref = ngt_horiz;
	clear_horiz_ref = mix(clear_horiz_ref, twi_horiz, twilight_t);
	clear_horiz_ref = mix(clear_horiz_ref, day_horiz, day_t);
	clear_horiz_ref = mix(clear_horiz_ref, set_horiz, sunset_t * (0.78 - cloud_cover * 0.28));

	// Overcast / storm / fog atmospheric desaturation (keeps crisp blue on clear days!)
	float overcast_atmo = smoothstep(0.48, 0.96, cloud_cover);
	vec3 pnw_gray_day = mix(vec3(0.46, 0.51, 0.57), vec3(0.24, 0.27, 0.31), rain_intensity);
	vec3 pnw_gray_set = vec3(0.42, 0.32, 0.28) * (1.0 - rain_intensity * 0.45);
	vec3 pnw_gray_ngt = vec3(0.044, 0.040, 0.058);
	vec3 overcast_col = mix(pnw_gray_ngt, pnw_gray_day, day_t);
	overcast_col = mix(overcast_col, pnw_gray_set, sunset_t * 0.55);

	float haze_mix = clamp(overcast_atmo * 0.62 + rain_intensity * 0.32 + fog_haze * 0.78, 0.0, 0.94);
	atmo = mix(atmo, overcast_col * mix(0.84, 1.06, h_grad), haze_mix);
	vec3 horiz_ref = mix(clear_horiz_ref, overcast_col * 1.06, haze_mix);

	// --- 2. PHYSICAL SOLAR DISK + MIE FORWARD-SCATTERING AUREOLE ---
	vec3 sun_col = mix(vec3(1.0, 0.96, 0.88), vec3(1.0, 0.52, 0.18), clamp(sunset_t * 0.92, 0.0, 1.0));
	if (LIGHT0_ENABLED && LIGHT0_ENERGY > 0.08) {
		sun_col = mix(sun_col, LIGHT0_COLOR, 0.45);
	}
	float sun_above = smoothstep(-0.03, 0.04, sun_y);
	float sun_clear_vis = (1.0 - smoothstep(0.68, 0.96, cloud_cover)) * (1.0 - rain_intensity * 0.85) * (1.0 - fog_haze * 0.78);
	float sun_dot_pos = max(sun_dot, 0.0001);
	float moon_dot_pos = max(moon_dot, 0.0001);

	if (view_y > -0.02 && sun_above > 0.001) {
		float mie_wide = pow(sun_dot_pos, 6.0) * (0.18 + sunset_t * 0.36);
		float mie_mid  = pow(sun_dot_pos, 48.0) * (0.55 + sunset_t * 0.45);
		float mie_core = pow(sun_dot_pos, 650.0) * 2.8;
		float disk_peak = AT_CUBEMAP_PASS ? 5.5 : 18.0;
		float sun_disk = smoothstep(0.99982, 0.99996, sun_dot) * disk_peak;
		float horizon_clip = smoothstep(-0.01, 0.025, view_y);
		atmo += sun_col * (mie_wide * 0.72 + (mie_mid + mie_core) * sun_clear_vis) * sun_above * horizon_clip;
		atmo += sun_col * sun_disk * sun_clear_vis * sun_above * horizon_clip;
	}

	// Subtle starry night sky & cool silver moonlight glow
	if (view_y > 0.0 && night_t > 0.02) {
		float moon_vis = (1.0 - cloud_cover * 0.78) * (1.0 - fog_haze * 0.85) * night_t;
		float moon_halo = pow(moon_dot_pos, 18.0) * 0.14 + pow(moon_dot_pos, 220.0) * 0.38;
		float moon_disk = smoothstep(0.99975, 0.99993, moon_dot) * (AT_CUBEMAP_PASS ? 1.2 : 3.2);
		atmo += vec3(0.62, 0.76, 1.0) * (moon_halo + moon_disk) * moon_vis;
		if (!AT_CUBEMAP_PASS) {
			float star_clear = (1.0 - smoothstep(0.25, 0.80, cloud_cover)) * (1.0 - fog_haze * 0.9);
			atmo += eval_stars(dir, night_t * star_clear, TIME);
		}
	}

	// --- 3. CONTINUOUS VOLUMETRIC-LOOK MULTI-OCTAVE FBM CLOUDS ---
	vec3 sky_col = atmo;
	if (view_y > 0.0 && cloud_cover > 0.01) {
		// Curved spherical cloud shell projection (eliminates horizon stretching & seam artifacts!)
		float curved_y = max(view_y, 0.001) + 0.125 * pow(inv_up, 2.4);
		vec2 dome_uv = dir.xz / curved_y;
		vec2 cloud_uv = dome_uv * 0.78 + wind_offset;

		// High wispy cirrus layer (tinted warmly at sunset!)
		float cirrus = eval_cirrus(dome_uv * 0.95 + wind_offset * 0.45, cloud_cover, TIME);
		if (cirrus > 0.002) {
			vec3 cirrus_col = mix(vec3(0.08, 0.11, 0.18), vec3(0.96, 0.98, 1.0), day_t);
			cirrus_col = mix(cirrus_col, vec3(1.15, 0.60, 0.36), sunset_t * 0.85);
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
			float silver_lining = (pow(sun_dot_pos, 7.0) * 0.45 + pow(sun_dot_pos, 32.0) * 0.65)
				* (1.0 - dens * 0.55) * sun_above * (1.0 - rain_intensity * 0.72);

			// Lit cloud tops & sunlit warm edges
			vec3 c_top_day = mix(vec3(1.06, 1.05, 1.03), vec3(0.76, 0.79, 0.83), smoothstep(0.62, 0.98, cloud_cover));
			c_top_day = mix(c_top_day, vec3(0.46, 0.49, 0.54), rain_intensity * 0.82);
			vec3 c_top_set = mix(vec3(1.25, 0.68, 0.38), vec3(0.58, 0.40, 0.34), rain_intensity * 0.75);
			vec3 c_top_twi = vec3(0.32, 0.24, 0.34);
			vec3 c_top_ngt = vec3(0.055, 0.072, 0.115) + vec3(0.07, 0.09, 0.14) * pow(moon_dot_pos, 8.0);

			vec3 cloud_lit_col = c_top_ngt;
			cloud_lit_col = mix(cloud_lit_col, c_top_twi, twilight_t);
			cloud_lit_col = mix(cloud_lit_col, c_top_day, day_t);
			cloud_lit_col = mix(cloud_lit_col, c_top_set, sunset_t * 0.88);

			// Realistic darker shaded cloud undersides (cool PNW sky-slate in day, dark brooding slate in storm!)
			vec3 c_base_day = mix(vec3(0.44, 0.52, 0.64), vec3(0.30, 0.34, 0.40), smoothstep(0.55, 0.95, cloud_cover));
			c_base_day = mix(c_base_day, vec3(0.14, 0.16, 0.20), rain_intensity * 0.88);
			vec3 c_base_set = mix(vec3(0.28, 0.20, 0.28), vec3(0.16, 0.13, 0.17), rain_intensity * 0.75);
			vec3 c_base_ngt = mix(vec3(0.026, 0.036, 0.058), vec3(0.098, 0.066, 0.060), cloud_cover * (0.45 + 0.55 * h_grad));

			vec3 cloud_shade_col = c_base_ngt;
			cloud_shade_col = mix(cloud_shade_col, c_base_set, max(twilight_t * 0.7, sunset_t * 0.85));
			cloud_shade_col = mix(cloud_shade_col, c_base_day, day_t * (1.0 - sunset_t * 0.55));

			// Combine underside ambient + self-shadowed top illumination + sunlit silver rim!
			float lit_weight = clamp(direct_lit * mix(0.55, 1.15, powder) * (0.28 + 0.72 * clamp(sun_y * 2.4 + 0.35, 0.0, 1.0)), 0.0, 1.0);
			// Underside is darkest in thick dense cloud centers (gives unmistakable 3D puffiness!)
			float underside_ao = mix(1.0, 0.66, dens * (0.55 + 0.45 * rain_intensity));
			vec3 cloud_col = mix(cloud_shade_col * underside_ao, cloud_lit_col, lit_weight);
			cloud_col += sun_col * silver_lining * 0.85;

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
		vec3 gnd_set   = vec3(0.095, 0.075, 0.058);
		vec3 gnd_night = vec3(0.010, 0.014, 0.020);
		vec3 gnd_col = mix(gnd_night, gnd_day, day_t);
		gnd_col = mix(gnd_col, gnd_set, sunset_t * 0.65);
		gnd_col = mix(gnd_col, horiz_ref * 0.72, fog_haze * 0.75);

		// Seamless stitch right at horizon (view_y == 0.0 matches horiz_ref identically!)
		sky_col = mix(horiz_ref, gnd_col, smoothstep(0.0, 0.22, down_t));
	}

	COLOR = max(sky_col * sky_energy, vec3(0.0));
}
