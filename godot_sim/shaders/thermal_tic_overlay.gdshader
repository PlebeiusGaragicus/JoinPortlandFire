shader_type canvas_item;

// V11-G3 / NEON-OVERHAUL: AUTHENTIC NFPA 1801 TI BASIC FLIR K65 THERMAL IMAGING CAMERA
// Reads live Metal framebuffer via Godot 4.8 hint_screen_texture (zero extra viewport passes!).
// Supports Fullscreen Thermal Visor (mode_pip = 0.0) and Handheld PIP Viewfinder (mode_pip = 1.0).
// Authentic NFPA 1801 TI Basic colorization:
//   20 - 150 C (0.00 - 0.52): High-contrast crisp monochrome white-hot grayscale (architecture + 37 C victims)
//  150 - 300 C (0.52 - 0.68): Translucent bright yellow thermal alert overlay preserving structural edges
//  300 - 450 C (0.68 - 0.84): Vivid glowing orange heat zone
//     > 450 C  (0.84 - 1.00): Intense crimson-red superheated gas / flame alert
// Includes VOx microbolometer grain, periodic auto-NUC shutter calibration pulse, FLIR FSX edge enhancement,
// and 8-slot 3D world heat-source projection (hidden attic/wall overhaul hotspots, flames, downed victims).

uniform sampler2D screen_tex : hint_screen_texture, filter_linear_mipmap;

// Each slot: (uv_x, uv_y, radius_uv, intensity_0_to_1) in full-screen [0..1] UV coordinates
uniform vec4 heat_spots[8];

// Source sub-rectangle inside screen_tex: (x0, y0, width, height)
// Fullscreen visor uses (0, 0, 1, 1); Handheld PIP uses centered aim window e.g. (0.24, 0.22, 0.52, 0.56)
uniform vec4 sample_rect = vec4(0.0, 0.0, 1.0, 1.0);
uniform float mode_pip : hint_range(0.0, 1.0) = 0.0;
uniform float aspect_ratio = 1.6667;
uniform float sensor_gain : hint_range(0.5, 2.0) = 1.0;
uniform float edge_enhance : hint_range(0.0, 1.0) = 0.62;
uniform float scanline_strength : hint_range(0.0, 0.25) = 0.055;
uniform float vignette_strength : hint_range(0.0, 0.8) = 0.34;
uniform float grain_strength : hint_range(0.0, 0.1) = 0.022;
uniform float hdr_linear_io : hint_range(0.0, 1.0) = 1.0;
uniform float nuc_pulse : hint_range(0.0, 1.0) = 0.0;
uniform float nuc_seed = 0.0;

vec3 to_srgb_approx(vec3 c) {
	return pow(max(c, vec3(0.0)), vec3(1.0 / 2.2));
}

vec3 to_linear_approx(vec3 c) {
	return pow(max(c, vec3(0.0)), vec3(2.2));
}

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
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

// Fast 2-octave upward-drifting thermal convection noise for organic heat plumes
float thermal_plume_noise(vec2 uv) {
	vec2 p = uv * vec2(aspect_ratio, 1.0) * 14.0 + vec2(0.0, TIME * 1.45);
	float n = vnoise(p) * 0.65 + vnoise(p * 2.15 + vec2(4.7, TIME * 1.9)) * 0.35;
	return n;
}

// Authentic NFPA 1801 TI Basic Fire-Service Palette:
//   0.00 - 0.52 (20-150 C):  High-contrast crisp monochrome white-hot grayscale (doorways, stairs, 37 C victims)
//   0.52 - 0.68 (150-300 C): Translucent bright yellow thermal alert overlay over grayscale detail
//   0.68 - 0.84 (300-450 C): Vivid glowing orange heat zone
//   0.84 - 1.00 (> 450 C):   Intense crimson-red superheated gas / flame alert
vec3 nfpa_fire_palette(float t, float detail_luma) {
	t = clamp(t, 0.0, 1.0);
	vec3 c_black  = vec3(0.032, 0.036, 0.042);
	vec3 c_dark   = vec3(0.165, 0.172, 0.180);
	vec3 c_mid    = vec3(0.560, 0.570, 0.585);
	vec3 c_whot   = vec3(0.985, 0.990, 0.995);
	vec3 c_yellow = vec3(1.000, 0.905, 0.110);
	vec3 c_amber  = vec3(1.000, 0.580, 0.045);
	vec3 c_orange = vec3(0.990, 0.310, 0.020);
	vec3 c_red    = vec3(0.920, 0.032, 0.028);
	vec3 c_peak   = vec3(1.000, 0.105, 0.065);

	if (t < 0.16) {
		return mix(c_black, c_dark, t / 0.16);
	} else if (t < 0.38) {
		return mix(c_dark, c_mid, (t - 0.16) / 0.22);
	} else if (t < 0.52) {
		return mix(c_mid, c_whot, (t - 0.38) / 0.14);
	} else if (t < 0.68) {
		// Translucent bright yellow NFPA 1801 alert overlay preserving underlying white-hot structural detail
		float u = (t - 0.52) / 0.16;
		vec3 under_mono = mix(vec3(0.82, 0.84, 0.86), c_whot, clamp(detail_luma, 0.0, 1.0));
		float overlay_a = mix(0.34, 0.95, smoothstep(0.0, 1.0, u));
		return mix(under_mono, c_yellow, overlay_a);
	} else if (t < 0.76) {
		return mix(c_yellow, c_amber, (t - 0.68) / 0.08);
	} else if (t < 0.84) {
		return mix(c_amber, c_orange, (t - 0.76) / 0.08);
	} else if (t < 0.93) {
		return mix(c_orange, c_red, (t - 0.84) / 0.09);
	}
	return mix(c_red, c_peak, (t - 0.93) / 0.07);
}

void fragment() {
	// Fullscreen visor uses hardware SCREEN_UV pixel-for-pixel; PIP maps UV into centered aim window
	vec2 pip_uv = sample_rect.xy + UV * sample_rect.zw;
	vec2 src_uv = clamp(mix(SCREEN_UV, pip_uv, mode_pip), vec2(0.001), vec2(0.999));

	// Sample live Metal framebuffer + 4-tap FLIR FSX edge-detail enhancement
	vec3 rgb_raw = texture(screen_tex, src_uv).rgb;
	vec3 rgb = mix(rgb_raw, to_srgb_approx(rgb_raw), hdr_linear_io);
	vec2 px = SCREEN_PIXEL_SIZE * mix(1.4, 2.2, mode_pip);
	float l_c = dot(rgb, vec3(0.299, 0.587, 0.114));
	vec3 s_l = texture(screen_tex, clamp(src_uv - vec2(px.x, 0.0), vec2(0.001), vec2(0.999))).rgb;
	vec3 s_r = texture(screen_tex, clamp(src_uv + vec2(px.x, 0.0), vec2(0.001), vec2(0.999))).rgb;
	vec3 s_u = texture(screen_tex, clamp(src_uv - vec2(0.0, px.y), vec2(0.001), vec2(0.999))).rgb;
	vec3 s_d = texture(screen_tex, clamp(src_uv + vec2(0.0, px.y), vec2(0.001), vec2(0.999))).rgb;
	float l_l = dot(mix(s_l, to_srgb_approx(s_l), hdr_linear_io), vec3(0.299, 0.587, 0.114));
	float l_r = dot(mix(s_r, to_srgb_approx(s_r), hdr_linear_io), vec3(0.299, 0.587, 0.114));
	float l_u = dot(mix(s_u, to_srgb_approx(s_u), hdr_linear_io), vec3(0.299, 0.587, 0.114));
	float l_d = dot(mix(s_d, to_srgb_approx(s_d), hdr_linear_io), vec3(0.299, 0.587, 0.114));
	float edge = abs(l_r - l_l) + abs(l_d - l_u);

	// Baseline cool microbolometer thermal signal:
	// Cool doorways, stairs & furniture stay strictly inside [0.04 .. 0.44] crisp monochrome white-hot grayscale
	float fsx_edge = clamp(edge * 1.65, 0.0, 0.24) * edge_enhance;
	float cool_t = 0.04 + pow(clamp(l_c, 0.0, 1.0), 0.82) * 0.34;
	cool_t = min(cool_t + fsx_edge, 0.485);

	// Detect visible orange/yellow flames & incandescent embers already in the Metal framebuffer
	float red_excess = clamp(rgb.r - max(rgb.b, 0.08), 0.0, 1.0);
	float warm_flame = smoothstep(0.26, 0.82, red_excess) * smoothstep(0.34, 0.92, rgb.r);
	float bright_core = smoothstep(0.74, 1.12, dot(rgb, vec3(0.55, 0.35, 0.10))) * smoothstep(0.15, 0.55, rgb.r - rgb.b * 0.85);
	float scene_fire_t = clamp(warm_flame * 0.56 + bright_core * 0.44, 0.0, 1.0);

	float thermal = max(cool_t, mix(cool_t, 0.96, scene_fire_t));

	// Evaluate up to 8 dynamic projected world heat sources (concealed attic/wall overhaul hotspots, flames, victims)
	vec2 p_uv = src_uv * vec2(aspect_ratio, 1.0);
	float plume_n = thermal_plume_noise(src_uv);
	float plume_hi = vnoise(p_uv * 28.0 + vec2(plume_n * 2.4, TIME * 2.35));
	// Multi-frequency organic convective warp so radiant drywall heat breaks out of symmetrical circles
	vec2 warp_vec = vec2(
		vnoise(p_uv * 11.5 + vec2(2.1, TIME * 1.15)) - 0.5,
		vnoise(p_uv * 11.5 + vec2(17.3, TIME * 1.45)) - 0.5
	) * 0.65 + vec2(
		vnoise(p_uv * 24.0 + vec2(7.9, TIME * 2.05)) - 0.5,
		vnoise(p_uv * 24.0 + vec2(31.4, TIME * 2.40)) - 0.5
	) * 0.35;

	float max_spot = 0.0;
	float max_fire_spot = 0.0;
	float sum_fire_spot = 0.0;
	for (int i = 0; i < 8; i++) {
		vec4 sp = heat_spots[i];
		if (sp.w <= 0.001 || sp.z <= 0.001) {
			continue;
		}
		vec2 d = (src_uv - sp.xy) * vec2(aspect_ratio, 1.0);
		float r = max(sp.z, 0.010);
		// Victims (< 0.515) stay crisp human silhouettes; fire/overhaul pockets (>= 0.52) get convective upward plume stretch
		float is_hot = step(0.515, sp.w);
		vec2 dw = d + warp_vec * (r * mix(0.18, 0.58, is_hot));
		dw.y *= mix(1.0, mix(0.76, 0.94, smoothstep(-r, r, dw.y)), is_hot);
		float dist2 = dot(dw, dw);
		if (dist2 > r * r * 7.5) {
			continue;
		}
		float turb = mix(1.0, mix(0.74, 1.26, plume_n * 0.65 + plume_hi * 0.35), is_hot);
		float eff_r2 = max(r * r * turb, 0.00005);
		float core_blob = exp(-dist2 / (eff_r2 * mix(0.52, 0.44, is_hot)));
		float halo_blob = exp(-dist2 / (eff_r2 * mix(1.65, 2.25, is_hot))) * mix(0.32, 0.46, is_hot);
		float contrib = clamp(core_blob * 0.92 + halo_blob, 0.0, 1.0) * sp.w;
		max_spot = max(max_spot, contrib);
		if (is_hot > 0.5) {
			max_fire_spot = max(max_fire_spot, contrib);
			sum_fire_spot += contrib * 0.22;
		}
	}

	// Keep 37 C warm victims strictly in pure peak white-hot grayscale (<= 0.512) while allowing >= 150 C fire/overhaul
	// pockets to sum & bloom through NFPA yellow -> orange -> crimson with 16"-OC structural joist cooling bands!
	float victim_spot = min(max_spot, 0.512);
	float raw_fire = clamp(max_fire_spot + min(sum_fire_spot, 0.20), 0.0, 1.0);
	float joist_band = 0.85 + 0.15 * sin(p_uv.x * 95.0 + p_uv.y * 18.0 + (plume_n - 0.5) * 0.50);
	float lap_band = 0.95 + 0.05 * sin(p_uv.y * 135.0 - p_uv.x * 8.0);
	float struct_blend = smoothstep(0.46, 0.72, raw_fire);
	float plume_mod = mix(0.91, 1.08, plume_n * 0.60 + plume_hi * 0.40);
	float fire_thermal = clamp(raw_fire * mix(1.0, joist_band * lap_band, struct_blend) * plume_mod, 0.0, 1.0);
	float spot_thermal = max(victim_spot, fire_thermal);

	// Blend scene cool thermal with projected hotspots + FLIR FSX architectural edge contrast
	float gained = thermal * sensor_gain;
	if (scene_fire_t < 0.05) {
		gained = min(gained, 0.505);
	}
	thermal = max(gained, spot_thermal);
	if (fire_thermal > 0.515) {
		thermal = clamp(thermal + fire_thermal * 0.10 * (1.0 - thermal), 0.0, 1.0);
	}
	float fsx_sign = mix(1.0, -0.50, smoothstep(0.54, 0.86, thermal));
	float fsx_delta = fsx_edge * 0.48 * fsx_sign;
	if (thermal < 0.515) {
		thermal = clamp(thermal + fsx_delta, 0.0, 0.514);
	} else {
		thermal = clamp(thermal + fsx_delta, 0.0, 1.0);
	}

	// Subtle 30Hz VOx microbolometer temporal grain + faint fixed-pattern column micro-banding (refreshed each NUC)
	float q_time = floor(TIME * 30.0);
	vec2 sensor_res = mix(vec2(320.0, 240.0), vec2(220.0, 165.0), mode_pip);
	vec2 grain_px = floor(UV * sensor_res);
	float grain = (hash21(grain_px + vec2(q_time * 0.17 + nuc_seed, q_time * 0.31)) - 0.5) * 2.0;
	float col_fpn = (hash21(vec2(grain_px.x, nuc_seed * 13.7 + 4.1)) - 0.5) * 0.45;
	float noise_delta = (grain + col_fpn) * grain_strength;
	if (thermal < 0.515) {
		thermal = clamp(thermal + noise_delta, 0.0, 0.514);
	} else {
		thermal = clamp(thermal + noise_delta, 0.0, 1.0);
	}

	// Map thermal scalar through authentic NFPA 1801 TI Basic Palette
	float detail_luma = clamp(l_c * 0.7 + fsx_edge * 2.2, 0.0, 1.0);
	vec3 col = nfpa_fire_palette(thermal, detail_luma);

	// Periodic FLIR K65 Auto-NUC (Non-Uniformity Correction) mechanical shutter flag calibration pulse
	if (nuc_pulse > 0.001) {
		// Brief vertical shutter flag wipe + flat-field reference flash
		float shutter_pos = smoothstep(0.0, 0.55, nuc_pulse);
		float flag_band = exp(-pow((UV.y - shutter_pos) * 14.0, 2.0));
		float settle = sin(clamp(nuc_pulse, 0.0, 1.0) * 3.1415927);
		vec3 flat_ref = vec3(0.36, 0.37, 0.39) + vec3(grain * 0.015);
		col = mix(col, flat_ref, settle * 0.62);
		col *= 1.0 - flag_band * settle * 0.42;
	}

	// Subtle crisp horizontal IR sensor scanlines
	float lines = mix(240.0, 140.0, mode_pip);
	float scan = 1.0 - scanline_strength * (0.5 + 0.5 * sin(UV.y * lines * 3.1415927));
	col *= scan;

	// Optical Germanium IR lens edge vignette
	vec2 vig_d = (UV - vec2(0.5)) * vec2(1.12, 1.0);
	float vig = 1.0 - smoothstep(0.32, 0.82, length(vig_d)) * vignette_strength;
	col *= vig;
	col = mix(col, to_linear_approx(col), hdr_linear_io);

	COLOR = vec4(col, 1.0);
}
