shader_type canvas_item;

// V11-G3 AUTHENTIC NFPA 1801 TI BASIC PLUS FIRE-SERVICE THERMAL IMAGING CAMERA (FLIR K65 / MSA)
// Reads live Metal framebuffer via Godot 4.8 hint_screen_texture (zero extra viewport passes!)
// Supports both Fullscreen Thermal Visor (mode_pip = 0.0) and Handheld PIP Viewfinder (mode_pip = 1.0).
// Projects up to 8 dynamic 3D world heat sources (concealed attic fires behind drywall, room flames,
// downed warm patients through thick black smoke, burning vehicles) directly through walls & smoke!

uniform sampler2D screen_tex : hint_screen_texture, filter_linear_mipmap;

// Each slot: (uv_x, uv_y, radius_uv, intensity_0_to_1) in full-screen [0..1] UV coordinates
uniform vec4 heat_spots[8];

// Source sub-rectangle inside screen_tex: (x0, y0, width, height)
// Fullscreen visor uses (0, 0, 1, 1); Handheld PIP uses centered aim window e.g. (0.24, 0.22, 0.52, 0.56)
uniform vec4 sample_rect = vec4(0.0, 0.0, 1.0, 1.0);
uniform float mode_pip : hint_range(0.0, 1.0) = 0.0;
uniform float aspect_ratio = 1.6667;
uniform float sensor_gain : hint_range(0.5, 2.0) = 1.0;
uniform float edge_enhance : hint_range(0.0, 1.0) = 0.58;
uniform float scanline_strength : hint_range(0.0, 0.25) = 0.065;
uniform float vignette_strength : hint_range(0.0, 0.8) = 0.34;
uniform float grain_strength : hint_range(0.0, 0.1) = 0.020;
uniform float hdr_linear_io : hint_range(0.0, 1.0) = 1.0;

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

// Fast 2-octave upward-drifting thermal convection noise for organic heat blooms
float thermal_plume_noise(vec2 uv) {
	vec2 p = uv * vec2(aspect_ratio, 1.0) * 14.0 + vec2(0.0, TIME * 1.45);
	float n = vnoise(p) * 0.65 + vnoise(p * 2.15 + vec2(4.7, TIME * 1.9)) * 0.35;
	return n;
}

// Authentic NFPA 1801 TI Basic Plus Fire-Service Palette:
//   0.00 - 0.14 : Cold deep IR blue-charcoal
//   0.14 - 0.48 : Crisp microbolometer white-hot grayscale (cool architectural surfaces)
//   0.48 - 0.58 : Bright white-hot thermal highlight (warm patients ~98F, heated drywall ~300-480F)
//   0.58 - 0.72 : NFPA Yellow (500F+)
//   0.72 - 0.86 : NFPA Blazing Orange (750F+)
//   0.86 - 1.00 : NFPA Saturated Crimson-Red (1000F+)
vec3 nfpa_fire_palette(float t) {
	t = clamp(t, 0.0, 1.0);
	vec3 c_cold   = vec3(0.025, 0.045, 0.105);
	vec3 c_slate  = vec3(0.140, 0.175, 0.245);
	vec3 c_mid    = vec3(0.490, 0.525, 0.575);
	vec3 c_whot   = vec3(0.920, 0.940, 0.960);
	vec3 c_cream  = vec3(1.000, 0.975, 0.780);
	vec3 c_yellow = vec3(1.000, 0.880, 0.100);
	vec3 c_orange = vec3(1.000, 0.380, 0.020);
	vec3 c_red    = vec3(0.920, 0.035, 0.030);
	vec3 c_peak   = vec3(1.000, 0.110, 0.070);

	if (t < 0.14) {
		return mix(c_cold, c_slate, t / 0.14);
	} else if (t < 0.32) {
		return mix(c_slate, c_mid, (t - 0.14) / 0.18);
	} else if (t < 0.48) {
		return mix(c_mid, c_whot, (t - 0.32) / 0.16);
	} else if (t < 0.58) {
		return mix(c_whot, c_cream, (t - 0.48) / 0.10);
	} else if (t < 0.72) {
		return mix(c_cream, c_yellow, (t - 0.58) / 0.14);
	} else if (t < 0.86) {
		return mix(c_yellow, c_orange, (t - 0.72) / 0.14);
	} else if (t < 0.96) {
		return mix(c_orange, c_red, (t - 0.86) / 0.10);
	}
	return mix(c_red, c_peak, (t - 0.96) / 0.04);
}

void fragment() {
	// Fullscreen visor uses hardware SCREEN_UV pixel-for-pixel; PIP maps UV into centered aim window
	vec2 pip_uv = sample_rect.xy + UV * sample_rect.zw;
	vec2 src_uv = clamp(mix(SCREEN_UV, pip_uv, mode_pip), vec2(0.001), vec2(0.999));

	// Sample live Metal framebuffer + 4-tap FLIR FSX edge-detail enhancement (convert linear HDR 2D -> sRGB for thermal luma!)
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

	// Convert scene RGB into baseline cool microbolometer thermal signal:
	// Cool surfaces sit cleanly in [0.07 .. 0.44] grayscale/slate; visible fire/embers push into [0.58 .. 0.94]
	float fsx_edge = clamp(edge * 1.45, 0.0, 0.24) * edge_enhance;
	float cool_t = 0.07 + pow(clamp(l_c, 0.0, 1.0), 0.85) * 0.36;
	cool_t += fsx_edge;

	// Detect visible orange/yellow flames & incandescent embers already in the Metal framebuffer
	float red_excess = clamp(rgb.r - max(rgb.b, 0.08), 0.0, 1.0);
	float warm_flame = smoothstep(0.28, 0.82, red_excess) * smoothstep(0.35, 0.92, rgb.r);
	float bright_core = smoothstep(0.74, 1.12, dot(rgb, vec3(0.55, 0.35, 0.10))) * smoothstep(0.15, 0.55, rgb.r - rgb.b * 0.85);
	float scene_fire_t = clamp(warm_flame * 0.56 + bright_core * 0.44, 0.0, 1.0);

	float thermal = max(cool_t, mix(cool_t, 0.94, scene_fire_t));

	// Evaluate up to 8 dynamic projected world heat sources (concealed attic fires, flames, warm patients!)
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
	float sum_spot = 0.0;
	for (int i = 0; i < 8; i++) {
		vec4 sp = heat_spots[i];
		if (sp.w <= 0.001 || sp.z <= 0.001) {
			continue;
		}
		vec2 d = (src_uv - sp.xy) * vec2(aspect_ratio, 1.0);
		float r = max(sp.z, 0.010);
		// Anisotropic upward convection plume stretch & organic wall-bleed distortion
		vec2 dw = d + warp_vec * (r * 0.58);
		dw.y *= mix(0.76, 0.94, smoothstep(-r, r, dw.y));
		float dist2 = dot(dw, dw);
		if (dist2 > r * r * 7.5) {
			continue;
		}
		// Multi-frequency thermal turbulence modulates the halo so hotspots read as live radiant heat
		float turb = mix(0.72, 1.28, plume_n * 0.65 + plume_hi * 0.35);
		float eff_r2 = max(r * r * turb, 0.00005);
		float core_blob = exp(-dist2 / (eff_r2 * 0.44));
		float halo_blob = exp(-dist2 / (eff_r2 * 2.25)) * 0.46;
		float contrib = clamp(core_blob * 0.92 + halo_blob, 0.0, 1.0) * sp.w;
		max_spot = max(max_spot, contrib);
		sum_spot += contrib * 0.24;
	}

	// Merge dynamic hotspots & modulate with authentic 16"-OC structural joist/rafter cooling bands:
	// Solid Douglas fir rafters stay cooler than glowing drywall/sheathing cavities between them!
	float raw_spot = clamp(max_spot + min(sum_spot, 0.22), 0.0, 1.0);
	float joist_band = 0.84 + 0.16 * sin(p_uv.x * 95.0 + p_uv.y * 18.0 + (plume_n - 0.5) * 0.50);
	float lap_band = 0.95 + 0.05 * sin(p_uv.y * 135.0 - p_uv.x * 8.0);
	float struct_blend = smoothstep(0.42, 0.72, raw_spot);
	float plume_mod = mix(0.90, 1.08, plume_n * 0.60 + plume_hi * 0.40);
	float spot_thermal = clamp(raw_spot * mix(1.0, joist_band * lap_band, struct_blend) * plume_mod, 0.0, 1.0);

	// Soft smooth blend in halo, hard hot dominance in core + FLIR FSX architectural edge contrast
	thermal = max(thermal * sensor_gain, spot_thermal);
	thermal = clamp(thermal + spot_thermal * 0.12 * (1.0 - thermal), 0.0, 1.0);
	float fsx_sign = mix(1.0, -0.55, smoothstep(0.55, 0.88, thermal));
	thermal = clamp(thermal + fsx_edge * 0.48 * fsx_sign, 0.0, 1.0);

	// Subtle 30Hz VOx microbolometer grain (FPN noise)
	float q_time = floor(TIME * 30.0);
	vec2 grain_px = floor(UV * mix(vec2(320.0, 240.0), vec2(220.0, 165.0), mode_pip));
	float grain = (hash21(grain_px + vec2(q_time * 0.17, q_time * 0.31)) - 0.5) * 2.0;
	thermal = clamp(thermal + grain * grain_strength, 0.0, 1.0);

	// Map thermal scalar through authentic NFPA 1801 Fire-Service Palette
	vec3 col = nfpa_fire_palette(thermal);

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
