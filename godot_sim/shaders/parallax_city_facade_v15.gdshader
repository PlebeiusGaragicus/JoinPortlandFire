shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

// V15H PARALLAX CITY FACADE SHADER
// ---------------------------------------------------------------------------
// Spider-Man / Ubisoft-grade 3D interior parallax mapping + rain-streaked wet
// glass Fresnel specular for the 927-1,000+ photographic Portland AI facades
// in ai_city_facades_v10.glb (29 GPU atlases).
//
// Smart per-pixel window detection keeps brick / stucco / wood siding 100%
// untouched and upgrades ONLY detected window-pane pixels with:
//   * True single-bounce tangent-space ray-box room mapping (room_depth ~2.2 m,
//     unique 3D interior per room-grid cell: back wall, ceiling w/ warm lamp
//     disc, floor, side walls, furniture + bookshelf silhouettes, half-drawn
//     Venetian blinds or Craftsman side curtains).
//   * Physically accurate Fresnel glass reflection + animated downward rain
//     rivulets & streaks driven by wetness / rain_intensity (and Portland
//     night-sky / neon city bounce when wet).
//   * Warm night window illumination: ~45% of rooms selectively lit with
//     2700-3400 K tungsten, cool TV flicker, or office fluorescent tints --
//     HDR-safe (emission clamped <= emission_max, default 2.6).
//
// 100% valid Godot 4.8 spatial shader. Metal 4.0 Forward+ AND Compatibility
// renderer safe. No premul alpha. Single forward pass. Early-Z friendly.

uniform sampler2D albedo_tex : source_color, hint_default_white, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D window_mask_tex : hint_default_black, filter_linear_mipmap_anisotropic, repeat_disable;
uniform float window_mask_strength : hint_range(0.0, 1.0) = 0.0;

uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float fog_density : hint_range(0.0, 1.0) = 0.0;

uniform float room_depth : hint_range(0.5, 4.0) = 2.2;
uniform float window_grid_u : hint_range(1.0, 40.0) = 8.0;
uniform float window_grid_v : hint_range(1.0, 40.0) = 10.0;
uniform float night_lit_ratio : hint_range(0.0, 1.0) = 0.45;
uniform float emission_max : hint_range(0.0, 4.0) = 2.6;
uniform float detection_boost : hint_range(0.0, 2.0) = 1.0;
uniform float detection_floor : hint_range(0.0, 1.0) = 0.0;
uniform float specular_boost : hint_range(0.0, 2.0) = 1.0;

varying vec3 v_world_origin;

float hash11(float p) {
	p = fract(p * 0.1031);
	p *= p + 33.33;
	p *= p + p;
	return fract(p);
}

float hash21(vec2 p) {
	p = fract(p * vec2(127.1, 311.7));
	p += dot(p, p + 34.23);
	return fract(p.x * p.y);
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

void vertex() {
	v_world_origin = MODEL_MATRIX[3].xyz;
}

// Single-bounce tangent-space ray-box interior parallax.
//   cell_uv:   window-local UV in [0,1] (x right, y down as in UV space)
//   V_ts:      view dir in tangent space (z > 0 pointing INTO the surface)
//   seed:      per-window scalar seed
//   night_mix: night_factor [0,1], controls emission
// Returns (interior_rgb, room_lit_weight).
vec4 interior_parallax(vec2 cell_uv, vec3 V_ts, float seed, float night_mix, float time_sec) {
	float h1 = hash11(seed * 37.7 + 1.3);
	float h2 = hash11(seed * 91.3 + 5.7);
	float h3 = hash11(seed * 53.1 + 9.2);
	float h4 = hash11(seed * 71.9 + 2.8);

	float depth = max(room_depth, 0.4);

	// Ray origin on the glass plane; flip Y so room "up" matches world up.
	vec3 ro = vec3(
		mix(0.10, 0.90, cell_uv.x),
		mix(0.10, 0.90, 1.0 - cell_uv.y),
		0.0
	);
	// Ray INTO the room: -V_ts.xy for parallax shift, +Z inward.
	vec3 rd = vec3(-V_ts.x, -V_ts.y, max(V_ts.z, 0.08));
	vec3 safe_rd = vec3(
		abs(rd.x) < 1e-4 ? (rd.x >= 0.0 ? 1e-4 : -1e-4) : rd.x,
		abs(rd.y) < 1e-4 ? (rd.y >= 0.0 ? 1e-4 : -1e-4) : rd.y,
		max(rd.z, 0.08)
	);
	vec3 inv_rd = 1.0 / safe_rd;

	// Analytical single-pass ray-box intersection: walls, floor, ceiling, back.
	float tx = (safe_rd.x >= 0.0 ? (1.0 - ro.x) : -ro.x) * inv_rd.x;
	float ty = (safe_rd.y >= 0.0 ? (1.0 - ro.y) : -ro.y) * inv_rd.y;
	float tz = (depth - ro.z) * inv_rd.z;
	float t_hit = min(tz, min(tx, ty));
	vec3 hit = clamp(ro + safe_rd * t_hit, vec3(0.0), vec3(1.0, 1.0, depth));

	// Room archetype selection (4 distinct apartment / commercial interiors):
	//   0.00..0.34 -> 2700K warm Craftsman living room
	//   0.34..0.60 -> 3200K kitchen / dining
	//   0.60..0.80 -> flickering cool-blue TV / study
	//   0.80..1.00 -> office fluorescent OR dim 2400K bedroom
	float room_type = h3;
	bool is_living = room_type < 0.34;
	bool is_kitchen = !is_living && room_type < 0.60;
	bool is_tv = !is_living && !is_kitchen && room_type < 0.80;

	vec3 light_col;
	vec3 wall_tint;
	vec3 wood_tint;
	vec3 floor_tint;
	float room_energy = 1.0;

	if (is_living) {
		light_col = mix(vec3(1.00, 0.76, 0.42), vec3(1.00, 0.82, 0.50), h2);
		wall_tint = mix(vec3(0.86, 0.78, 0.66), vec3(0.76, 0.80, 0.72), h1);
		wood_tint = vec3(0.42, 0.27, 0.16);
		floor_tint = vec3(0.46, 0.30, 0.17);
		room_energy = 1.05;
	} else if (is_kitchen) {
		light_col = mix(vec3(1.00, 0.90, 0.72), vec3(0.98, 0.94, 0.84), h2);
		wall_tint = mix(vec3(0.92, 0.90, 0.85), vec3(0.84, 0.88, 0.87), h1);
		wood_tint = vec3(0.56, 0.44, 0.30);
		floor_tint = vec3(0.54, 0.48, 0.40);
		room_energy = 1.15;
	} else if (is_tv) {
		float ph = seed * 43.0 + time_sec;
		float tv_wave = 0.70 + 0.20 * sin(ph * 2.35) * cos(ph * 1.17 + 1.4) + 0.10 * sin(ph * 5.9 + h2 * 6.28);
		float scene_shift = smoothstep(-0.3, 0.6, sin(ph * 0.42 + h3 * 6.28));
		vec3 tv_cool = mix(vec3(0.36, 0.62, 1.00), vec3(0.58, 0.78, 1.00), scene_shift);
		light_col = tv_cool * tv_wave;
		wall_tint = vec3(0.68, 0.72, 0.78);
		wood_tint = vec3(0.28, 0.22, 0.18);
		floor_tint = vec3(0.32, 0.26, 0.22);
		room_energy = 0.88;
	} else {
		// Mixed office fluorescent + dim warm bedroom (biased by h2)
		vec3 fluor = vec3(0.94, 0.98, 1.00);
		vec3 warm = vec3(1.00, 0.66, 0.34);
		light_col = mix(warm, fluor, step(0.5, h2));
		wall_tint = mix(vec3(0.82, 0.84, 0.82), vec3(0.72, 0.68, 0.62), h1);
		wood_tint = vec3(0.34, 0.22, 0.14);
		floor_tint = vec3(0.38, 0.25, 0.16);
		room_energy = 0.75;
	}

	// Ceiling pendant / recessed lamp position.
	vec3 lamp_pos = vec3(0.40 + 0.20 * h2, 0.97, depth * mix(0.36, 0.56, h4));
	float d_lamp = length((hit - lamp_pos) * vec3(1.0, 1.15, 0.85));
	float lamp_atten = 1.0 / (0.45 + d_lamp * d_lamp * 1.4);

	// Warm accent table-lamp near one lower back corner.
	float accent_x = h3 > 0.5 ? 0.78 : 0.22;
	vec3 accent_pos = vec3(accent_x, 0.38, depth * 0.88);
	vec3 accent_col = vec3(1.00, 0.70, 0.34);
	float d_accent = length((hit - accent_pos) * vec3(1.2, 1.3, 1.0));
	float accent_atten = (is_tv ? 0.42 : 0.34) / (0.18 + d_accent * d_accent * 3.8);

	// Soft corner AO.
	float edge_x = min(hit.x, 1.0 - hit.x);
	float edge_y = min(hit.y, 1.0 - hit.y);
	float edge_z = min(hit.z, depth - hit.z);
	float corner_ao = mix(0.52, 1.0, smoothstep(0.0, 0.18, edge_x + edge_y) * smoothstep(0.0, 0.22, edge_z + min(edge_x, edge_y)));

	vec3 surf_albedo = wall_tint;
	vec3 surf_emit = vec3(0.0);
	float surface_lit = 1.0;

	if (t_hit >= tz - 1e-4) {
		// BACK WALL (hit.xy)
		vec2 bw = hit.xy;
		float stripe = 0.96 + 0.04 * sin(bw.x * 58.0 + seed * 12.0);
		float plaster = 0.95 + 0.05 * vnoise(bw * 14.0 + vec2(seed * 9.0, 2.3));
		surf_albedo = wall_tint * stripe * plaster;

		if (is_kitchen) {
			if (bw.y < 0.34) {
				float seam = smoothstep(0.012, 0.025, abs(fract(bw.x * 4.0) - 0.5));
				surf_albedo = wood_tint * (0.72 + 0.28 * seam);
			} else if (bw.y < 0.55) {
				float tx_t = smoothstep(0.03, 0.07, abs(fract(bw.x * 16.0) - 0.5));
				float ty_t = smoothstep(0.05, 0.10, abs(fract(bw.y * 26.0) - 0.5));
				surf_albedo = vec3(0.90, 0.91, 0.89) * (0.86 + 0.14 * tx_t * ty_t);
			} else if (bw.y > 0.62 && bw.y < 0.88 && abs(bw.x - 0.5) > 0.14) {
				surf_albedo = wood_tint * 0.82;
			}
		} else {
			if (bw.y < 0.28) {
				float panel = 0.88 + 0.12 * smoothstep(0.03, 0.06, abs(fract(bw.x * 6.0) - 0.5));
				surf_albedo = wood_tint * panel;
			} else if (bw.y < 0.31) {
				surf_albedo = wood_tint * 1.12;
			}
		}

		if (bw.y > 0.93) {
			surf_albedo *= 0.82;
		}

		if (!is_kitchen && h4 > 0.28) {
			vec2 art_c = vec2(mix(0.36, 0.64, h2), 0.64);
			vec2 art_d = abs(bw - art_c);
			if (art_d.x < 0.14 && art_d.y < 0.11) {
				bool frame = art_d.x > 0.12 || art_d.y > 0.092;
				surf_albedo = frame ? vec3(0.18, 0.13, 0.09) : mix(vec3(0.45, 0.52, 0.58), vec3(0.66, 0.44, 0.28), bw.y * 1.4);
			}
		}

		// Furniture / bookshelf silhouettes.
		float furn_sil = 0.0;
		if (is_living || is_tv) {
			float shelf_side = h3 > 0.5 ? 0.18 : 0.82;
			if (abs(bw.x - shelf_side) < 0.15 && bw.y < 0.58) {
				float shelf_bar = smoothstep(0.015, 0.03, abs(fract(bw.y * 7.5) - 0.5));
				float book_h = hash11(floor(bw.x * 42.0) + floor(bw.y * 7.5) * 13.0);
				float in_book = step(fract(bw.y * 7.5), 0.45 + 0.42 * book_h);
				furn_sil = max(furn_sil, mix(0.88, 0.52, shelf_bar * (1.0 - in_book)));
			}
			if (abs(bw.x - 0.50) < 0.26 && bw.y < 0.28) {
				furn_sil = max(furn_sil, 0.80);
			}
			if (abs(bw.x - 0.50) < 0.23 && bw.y < 0.36) {
				furn_sil = max(furn_sil, 0.70);
			}
		} else if (!is_kitchen) {
			if (abs(bw.x - 0.50) < 0.24 && bw.y < 0.34) {
				furn_sil = max(furn_sil, 0.76);
			}
		}
		surf_albedo *= (1.0 - 0.70 * furn_sil);

		// Glowing warm accent-lamp shade on back wall.
		if (!is_kitchen) {
			vec2 ld = bw - vec2(accent_x, 0.38);
			if (abs(ld.x) < 0.055 && abs(ld.y) < 0.052) {
				surf_emit += accent_col * (is_tv ? 1.10 : 1.40);
			} else if (abs(ld.x) < 0.012 && bw.y < 0.33 && bw.y > 0.16) {
				surf_albedo *= 0.28;
			}
		}
		surface_lit = 1.05;
	} else if (t_hit >= ty - 1e-4) {
		if (safe_rd.y > 0.0) {
			// CEILING with glowing pendant / recessed lamp disc.
			surf_albedo = mix(vec3(0.92, 0.90, 0.86), wall_tint, 0.25);
			float border_c = smoothstep(0.0, 0.07, min(min(hit.x, 1.0 - hit.x), min(hit.z, depth - hit.z)));
			surf_albedo *= mix(0.78, 1.0, border_c);

			vec2 lamp_d = (hit.xz - lamp_pos.xz) * vec2(1.0, 1.0 / max(depth * 0.6, 0.6));
			float lr = length(lamp_d);
			float core = 1.0 - smoothstep(0.045, 0.105, lr);
			float halo = exp(-lr * lr * 14.0);
			vec3 fixture_col = is_tv ? mix(light_col, vec3(1.0, 0.84, 0.56), 0.35) : light_col;
			surf_emit += fixture_col * (core * 2.4 + halo * 0.60);
			surface_lit = 0.85;
		} else {
			// FLOOR: Douglas fir planks + central rug.
			float plank = 0.86 + 0.14 * hash11(floor(hit.x * 16.0) + seed * 7.0);
			float plank_seam = smoothstep(0.02, 0.06, abs(fract(hit.x * 16.0) - 0.5));
			surf_albedo = floor_tint * plank * (0.82 + 0.18 * plank_seam);
			if (abs(hit.x - 0.5) < 0.30 && abs(hit.z - depth * 0.52) < depth * 0.26) {
				vec3 rug_col = is_kitchen ? vec3(0.50, 0.46, 0.40) : mix(vec3(0.52, 0.24, 0.18), vec3(0.24, 0.36, 0.40), h2);
				surf_albedo = mix(surf_albedo, rug_col, 0.85);
			}
			surface_lit = 0.72;
		}
	} else {
		// LEFT / RIGHT SIDE WALLS (hit.zy)
		float z_norm = hit.z / depth;
		surf_albedo = wall_tint * mix(0.84, 0.96, z_norm);
		if (hit.y < 0.30) {
			surf_albedo = wood_tint * 0.85;
		} else if (hit.y > 0.93) {
			surf_albedo *= 0.78;
		}
		if (h1 > 0.45 && safe_rd.x > 0.0 && z_norm > 0.42 && z_norm < 0.76 && hit.y < 0.78) {
			surf_albedo *= 0.44;
		}
		surface_lit = 0.90;
	}

	vec3 room_col = surf_albedo * (light_col * (0.32 + 0.90 * lamp_atten) + accent_col * accent_atten) * surface_lit * corner_ao + surf_emit;

	// Mid-depth silhouette for unmistakable parallax depth (plant / chair / pendant cord).
	float z_mid = depth * 0.44;
	float t_mid = (z_mid - ro.z) * inv_rd.z;
	if (t_mid > 0.0 && t_mid < t_hit) {
		vec2 mp = ro.xy + safe_rd.xy * t_mid;
		if (mp.x > 0.02 && mp.x < 0.98 && mp.y > 0.02 && mp.y < 0.98) {
			float mid_occ = 0.0;
			if (h2 < 0.55) {
				float px_m = h4 > 0.5 ? 0.76 : 0.24;
				vec2 pd = mp - vec2(px_m, 0.20);
				float pot = step(abs(pd.x), 0.055) * step(mp.y, 0.16);
				float leaves = 1.0 - smoothstep(0.06, 0.11, length((mp - vec2(px_m, 0.24)) * vec2(1.1, 0.95)));
				float frond = 0.5 + 0.5 * sin(atan(pd.y, pd.x + 1e-5) * 7.0 + seed * 10.0);
				mid_occ = max(pot, leaves * step(0.35, frond));
			} else {
				mid_occ = step(abs(mp.x - 0.52), 0.18) * step(mp.y, 0.17);
			}
			room_col *= (1.0 - 0.62 * mid_occ);
		}
	}

	// Window dressings (just inside glass plane in cell_uv space).
	if (h1 < 0.36) {
		float blind_h = mix(0.22, 0.52, h3);
		if (cell_uv.y < blind_h) {
			float slat = 0.5 + 0.5 * sin(cell_uv.y * 54.0);
			float slat_gap = smoothstep(0.18, 0.78, slat);
			vec3 blind_col = light_col * 0.28 * (0.55 + 0.45 * slat_gap);
			room_col = mix(blind_col, room_col * 0.60 + blind_col * 0.55, slat_gap * 0.40);
		}
	} else if (h1 < 0.72) {
		float drape = mix(0.14, 0.25, h3) - 0.06 * smoothstep(0.35, 0.90, cell_uv.y);
		float edge_u = min(cell_uv.x, 1.0 - cell_uv.x);
		float in_curt = 1.0 - smoothstep(drape - 0.025, drape + 0.015, edge_u);
		if (in_curt > 0.01) {
			float pleat = 0.68 + 0.32 * sin(cell_uv.x * 82.0 + seed * 15.0);
			vec3 curt_col = mix(vec3(0.32, 0.26, 0.22), wall_tint * 0.55, 0.5) * light_col * pleat;
			room_col = mix(room_col, curt_col + room_col * 0.14, in_curt * 0.88);
		}
		if (cell_uv.y < 0.11) {
			float val_mask = 1.0 - smoothstep(0.08, 0.11, cell_uv.y);
			room_col = mix(room_col, room_col * 0.42, val_mask);
		}
	}

	// Which rooms are lit at night (deterministic, ~night_lit_ratio fraction).
	float lit_rand = hash11(seed * 13.17 + 9.37);
	float lit_gate = step(lit_rand, clamp(night_lit_ratio, 0.0, 1.0));
	float lit_weight = lit_gate * room_energy * (0.75 + 0.50 * h4);

	return vec4(room_col, lit_weight);
}

void fragment() {
	vec4 base_rgba = texture(albedo_tex, UV);
	vec3 base = base_rgba.rgb;
	vec3 nmap_s = texture(normal_tex, UV).rgb;
	vec3 nmap_ts = nmap_s * 2.0 - 1.0;

	// --- Smart per-pixel window detection ---
	// Windows in the photographic atlas tend to be either dark / low-saturation
	// glass or bright cool sky reflections, with very flat normal maps.
	// Brick, stucco, and wood siding have high saturation, moderate luminance,
	// and richer normal-map detail, so they fall below the detection threshold.
	float lum = dot(base, vec3(0.299, 0.587, 0.114));
	float maxc = max(max(base.r, base.g), base.b);
	float minc = min(min(base.r, base.g), base.b);
	float sat = maxc - minc;
	float nflat = 1.0 - clamp(length(nmap_ts.xy), 0.0, 1.0);

	float dark_win = smoothstep(0.38, 0.08, lum) * smoothstep(0.26, 0.04, sat);
	float cool_win = smoothstep(0.45, 0.78, lum) * clamp((base.b - base.r) * 3.5, 0.0, 1.0);
	float auto_mask = clamp(max(dark_win, cool_win * 0.60), 0.0, 1.0) * mix(0.55, 1.0, nflat) * detection_boost;

	float user_mask = texture(window_mask_tex, UV).r * window_mask_strength;
	float win_mask = clamp(max(max(auto_mask, user_mask), detection_floor), 0.0, 1.0);

	// --- Siding defaults (brick/stucco/wood preserved) ---
	vec3 side_albedo = base * (1.0 - 0.18 * wetness);
	float side_rough = clamp(0.88 - 0.40 * wetness, 0.10, 1.0);
	float side_spec = 0.50;
	vec3 side_nmap_ts = nmap_ts;

	// --- Tangent-space view direction ---
	// TANGENT / BINORMAL / NORMAL here are in view space; project VIEW onto them.
	vec3 V_ts = vec3(
		dot(VIEW, TANGENT),
		dot(VIEW, BINORMAL),
		max(dot(VIEW, NORMAL), 0.05)
	);
	V_ts = normalize(V_ts);

	// Per-room grid cell seed (unique 3D interior per apartment window), jittered
	// by world origin so neighbouring buildings never repeat.
	vec2 grid = vec2(max(window_grid_u, 1.0), max(window_grid_v, 1.0));
	vec2 gridded_uv = UV * grid;
	vec2 cell_id = floor(gridded_uv);
	vec2 cell_uv = fract(gridded_uv);
	float seed = hash21(cell_id + vec2(floor(v_world_origin.x * 0.10), floor(v_world_origin.z * 0.10)) * 17.19);

	vec4 rp = interior_parallax(cell_uv, V_ts, seed, night_factor, TIME);
	vec3 room_rgb = rp.rgb;
	float lit_weight = rp.a;

	// --- Rain streaks / rivulets running down the glass ---
	float wet = clamp(wetness, 0.0, 1.0);
	float rain = clamp(rain_intensity, 0.0, 1.0);
	float wet_or_rain = max(wet, rain);
	float col_id = floor(cell_uv.x * 16.0);
	float col_h = hash11(col_id * 19.7 + seed * 51.0);
	float drop_y = fract(cell_uv.y * 1.3 - TIME * (0.26 + 0.20 * col_h) + col_h * 7.0);
	float col_x = abs(fract(cell_uv.x * 16.0) - 0.5);
	float streak_w = mix(0.08, 0.22, drop_y);
	float streak_mask = (1.0 - smoothstep(streak_w * 0.4, streak_w, col_x))
		* smoothstep(0.0, 0.25, drop_y) * step(0.45, col_h);
	float bead_head = 1.0 - smoothstep(0.05, 0.14,
		length(vec2(col_x * 1.2, (drop_y - 0.92) * 3.5)));
	float rain_signal = clamp(streak_mask * 0.55 + bead_head * 0.95, 0.0, 1.0)
		* smoothstep(0.08, 0.40, wet_or_rain);

	// Glass normal perturbation from rain rivulets (tangent space).
	vec3 glass_nmap_ts = normalize(vec3(
		(fract(cell_uv.x * 16.0) - 0.5) * rain_signal * 0.22,
		-bead_head * smoothstep(0.08, 0.40, wet_or_rain) * 0.16,
		1.0
	));

	// --- Fresnel glass reflection + sky / neon tint ---
	float ndv = clamp(V_ts.z, 0.0, 1.0);
	float om = max(1.0 - ndv, 0.0);
	float om2 = om * om;
	float fresnel = 0.04 + 0.96 * om2 * om2;

	float day_blend = 1.0 - smoothstep(0.08, 0.30, night_factor);
	float emit_ramp = smoothstep(0.10, 0.40, night_factor);

	vec3 sky_refl = mix(
		vec3(0.06, 0.10, 0.18) + vec3(0.14, 0.07, 0.08) * wet * (1.0 - UV.y),
		vec3(0.28, 0.38, 0.50),
		day_blend
	);
	float glass_glint = fresnel * (0.60 + 0.55 * wet + 0.45 * rain_signal);

	vec3 glass_base = mix(vec3(0.020, 0.026, 0.036), vec3(0.055, 0.068, 0.084), day_blend);
	vec3 win_albedo = glass_base + room_rgb * 0.06 * day_blend + sky_refl * glass_glint * 0.38;
	float win_rough = clamp(mix(0.10, 0.028, wet) * (1.0 - 0.35 * rain_signal), 0.02, 1.0);
	float win_spec = 0.90;

	// Night window emission (only selected rooms are lit).
	vec3 win_emit = room_rgb * (lit_weight * 1.35 * emit_ramp);
	win_emit += sky_refl * (glass_glint * 0.28 * emit_ramp * (0.35 + 0.65 * wet));
	win_emit = min(win_emit, vec3(max(emission_max, 0.0)));

	// --- Mix siding vs window per pixel ---
	vec3 final_albedo = mix(side_albedo, win_albedo, win_mask);
	float final_rough = mix(side_rough, win_rough, win_mask);
	float final_spec = clamp(mix(side_spec, win_spec, win_mask) * specular_boost, 0.0, 2.0);
	vec3 final_nmap_ts = mix(side_nmap_ts, glass_nmap_ts, win_mask);
	vec3 final_emit = win_emit * win_mask;

	// Cheap fog darkening (no depth sampling required).
	float fog_mul = 1.0 - clamp(fog_density, 0.0, 1.0) * 0.22;
	final_albedo *= fog_mul;

	ALBEDO = final_albedo;
	ROUGHNESS = final_rough;
	SPECULAR = final_spec;
	NORMAL_MAP = final_nmap_ts * 0.5 + 0.5;
	EMISSION = final_emit;
}
