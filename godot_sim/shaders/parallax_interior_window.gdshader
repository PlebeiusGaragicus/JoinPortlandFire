shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

// V12-A3 HOLLYWOOD CYBERPUNK PORTLAND — SINGLE-PASS 3D INTERIOR PARALLAX WINDOW SHADER
// 100% compatible with Godot 4.8 Apple Silicon Metal 4.0 Forward+ AND WebGL2 (gl_compatibility).
// - True single-pass analytical ray-box 3D room intersection in tangent space (VIEW -> TANGENT/BINORMAL/NORMAL)
// - Per-instance INSTANCE_CUSTOM = vec4(seed, lit_weight, room_type, night_boost)
// - 4 authentic Portland residential interiors: 2700K Craftsman living room, 3200K kitchen/dining,
//   animated flickering cool-blue TV/study room, and intimate 2400K hallway/bedroom
// - Ceiling pendant/recessed lamp disc, wainscoting, wallpaper, framed art, furniture/bookshelf/lamp silhouettes,
//   mid-room foreground parallax silhouette, optional venetian blinds or draped curtains, Craftsman muntins,
//   and exterior wet rain-streaked glass Fresnel specular reflection.

uniform float night_factor : hint_range(0.0, 1.0) = 0.85;
uniform float wetness : hint_range(0.0, 1.0) = 0.20;
uniform float time_sec = 0.0;
uniform float emission_strength : hint_range(0.0, 6.0) = 2.65;
uniform float room_depth_min : hint_range(0.8, 3.0) = 1.40;
uniform float room_depth_max : hint_range(0.8, 3.5) = 2.20;

varying vec4 v_custom;
varying vec2 v_win_size;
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
	v_custom = INSTANCE_CUSTOM;
	float sx = length(MODEL_MATRIX[0].xyz);
	float sy = length(MODEL_MATRIX[1].xyz);
	v_win_size = vec2(max(sx, 0.25), max(sy, 0.25));
	v_world_origin = MODEL_MATRIX[3].xyz;
}

void fragment() {
	// --- 1. Unpack per-instance room parameters (with deterministic fallback if INSTANCE_CUSTOM unset) ---
	vec4 inst = v_custom;
	if (inst.g <= 0.001 && inst.a <= 0.001) {
		float fseed = hash21(floor(v_world_origin.xz * 2.0) + vec2(floor(v_world_origin.y), 13.7));
		inst = vec4(fseed, 0.85, hash11(fseed * 19.3 + 4.1), 1.0);
	}
	float seed = fract(inst.r);
	float lit_weight = clamp(inst.g, 0.18, 1.15);
	float room_type = fract(inst.b);
	float night_boost = clamp(inst.a, 0.55, 1.45);

	float h1 = hash11(seed * 37.7 + 1.3);
	float h2 = hash11(seed * 91.3 + 5.7);
	float h3 = hash11(seed * 53.1 + 9.2);
	float h4 = hash11(seed * 71.9 + 2.8);

	// --- 2. Tangent-space ray setup using TANGENT, BINORMAL, NORMAL ---
	// Guarantee ts_up aligns with world +Y in view space across both Metal 4.0 and WebGL2.
	vec3 ts_right = normalize(TANGENT);
	vec3 ts_out = normalize(NORMAL);
	vec3 world_up_vs = normalize((VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
	float binorm_sign = dot(BINORMAL, world_up_vs) >= 0.0 ? 1.0 : -1.0;
	vec3 ts_up = normalize(BINORMAL) * binorm_sign;

	float vx = dot(VIEW, ts_right);
	float vy = dot(VIEW, ts_up);
	float vz = max(dot(VIEW, ts_out), 0.08);

	float aspect = clamp(v_win_size.x / v_win_size.y, 0.55, 2.35);
	float room_depth = mix(room_depth_min, room_depth_max, h1);

	// Window aperture sits slightly inset inside the virtual room box [0,1] x [0,1] x [0,room_depth]
	vec3 ro = vec3(
		mix(0.11, 0.89, UV.x),
		mix(0.10, 0.90, 1.0 - UV.y),
		0.0
	);
	// Ray going INTO the room (-VIEW in tangent space, +z inward)
	vec3 rd = vec3(-vx / aspect, -vy, vz);
	vec3 safe_rd = vec3(
		abs(rd.x) < 1e-4 ? (rd.x >= 0.0 ? 1e-4 : -1e-4) : rd.x,
		abs(rd.y) < 1e-4 ? (rd.y >= 0.0 ? 1e-4 : -1e-4) : rd.y,
		max(rd.z, 0.08)
	);
	vec3 inv_rd = 1.0 / safe_rd;

	// Analytical single-pass ray-box intersection against room walls, floor, ceiling, and back wall
	float tx = (safe_rd.x >= 0.0 ? (1.0 - ro.x) : -ro.x) * inv_rd.x;
	float ty = (safe_rd.y >= 0.0 ? (1.0 - ro.y) : -ro.y) * inv_rd.y;
	float tz = (room_depth - ro.z) * inv_rd.z;
	float t_hit = min(tz, min(tx, ty));
	vec3 hit = clamp(ro + safe_rd * t_hit, vec3(0.0), vec3(1.0, 1.0, room_depth));

	// --- 3. Select room archetype lighting & Craftsman palette ---
	// 0.00..0.36: Warm 2700K Living Room
	// 0.36..0.64: Cozy 3200K Kitchen / Dining
	// 0.64..0.84: Flickering Cool-Blue TV / Study Room
	// 0.84..1.00: Dim 2400K Hallway / Bedroom
	bool is_living = room_type < 0.36;
	bool is_kitchen = !is_living && room_type < 0.64;
	bool is_tv = !is_living && !is_kitchen && room_type < 0.84;

	vec3 light_col;
	vec3 wall_tint;
	vec3 wood_tint;
	vec3 floor_tint;
	float room_energy = 1.0;

	if (is_living) {
		light_col = mix(vec3(1.00, 0.76, 0.42), vec3(1.00, 0.82, 0.50), h2);
		wall_tint = mix(vec3(0.86, 0.78, 0.66), vec3(0.76, 0.80, 0.72), h3); // cream plaster / Portland Craftsman sage
		wood_tint = vec3(0.42, 0.27, 0.16);
		floor_tint = vec3(0.46, 0.30, 0.17);
		room_energy = 1.05;
	} else if (is_kitchen) {
		light_col = mix(vec3(1.00, 0.90, 0.72), vec3(0.98, 0.94, 0.84), h2);
		wall_tint = mix(vec3(0.92, 0.90, 0.85), vec3(0.84, 0.88, 0.87), h3);
		wood_tint = vec3(0.56, 0.44, 0.30);
		floor_tint = vec3(0.54, 0.48, 0.40);
		room_energy = 1.18;
	} else if (is_tv) {
		// Smooth cinematic multi-harmonic TV screen flicker (never harsh strobing)
		float ph = seed * 43.0 + time_sec;
		float tv_wave = 0.72 + 0.18 * sin(ph * 2.35) * cos(ph * 1.17 + 1.4) + 0.10 * sin(ph * 5.9 + h2 * 6.28);
		float scene_shift = smoothstep(-0.3, 0.6, sin(ph * 0.42 + h3 * 6.28));
		vec3 tv_cool = mix(vec3(0.36, 0.62, 1.00), vec3(0.58, 0.78, 1.00), scene_shift);
		light_col = tv_cool * tv_wave;
		wall_tint = vec3(0.68, 0.72, 0.78);
		wood_tint = vec3(0.28, 0.22, 0.18);
		floor_tint = vec3(0.32, 0.26, 0.22);
		room_energy = 0.88;
	} else {
		light_col = mix(vec3(1.00, 0.66, 0.32), vec3(0.98, 0.72, 0.40), h2);
		wall_tint = mix(vec3(0.76, 0.68, 0.60), vec3(0.68, 0.64, 0.62), h3);
		wood_tint = vec3(0.34, 0.22, 0.14);
		floor_tint = vec3(0.38, 0.25, 0.16);
		room_energy = 0.62;
	}

	// Lamp fixture position on ceiling (x in 0.38..0.62, z around mid-room)
	vec3 lamp_pos = vec3(0.40 + 0.20 * h2, 0.98, room_depth * mix(0.36, 0.56, h4));
	// Secondary warm table/accent lamp near lower back corner (even adds warm contrast in TV room!)
	float accent_x = h3 > 0.5 ? 0.78 : 0.22;
	vec3 accent_pos = vec3(accent_x, 0.38, room_depth * 0.88);
	vec3 accent_col = vec3(1.00, 0.70, 0.34);

	// Distance-based soft interior lighting + room corner ambient occlusion
	float d_lamp = length((hit - lamp_pos) * vec3(1.0, 1.15, 0.85));
	float lamp_atten = 1.0 / (0.45 + d_lamp * d_lamp * 1.35);
	float d_accent = length((hit - accent_pos) * vec3(1.2, 1.3, 1.0));
	float accent_atten = (is_tv ? 0.42 : 0.34) / (0.18 + d_accent * d_accent * 3.8);

	float edge_x = min(hit.x, 1.0 - hit.x);
	float edge_y = min(hit.y, 1.0 - hit.y);
	float edge_z = min(hit.z, room_depth - hit.z);
	float corner_ao = mix(0.48, 1.0, smoothstep(0.0, 0.18, edge_x + edge_y) * smoothstep(0.0, 0.22, edge_z + min(edge_x, edge_y)));

	// --- 4. Shade the hit room surface (Back wall, Ceiling, Floor, Side walls) ---
	vec3 surf_albedo = wall_tint;
	vec3 surf_emit = vec3(0.0);
	float surface_lit = 1.0;

	if (t_hit >= tz - 1e-4) {
		// BACK WALL (hit.xy)
		vec2 bw = hit.xy;
		// Subtle Craftsman vertical wallpaper stripes / warm plaster grain
		float stripe = 0.96 + 0.04 * sin(bw.x * 58.0 + seed * 12.0);
		float plaster = 0.95 + 0.05 * vnoise(bw * 14.0 + vec2(seed * 9.0, 2.3));
		surf_albedo = wall_tint * stripe * plaster;

		// Lower wood wainscoting & dado rail (living / hallway) OR tiled backsplash & cabinets (kitchen)
		if (is_kitchen) {
			if (bw.y < 0.36) {
				// Lower kitchen cabinets + subtle drawer seams
				float seam = smoothstep(0.012, 0.025, abs(fract(bw.x * 4.0) - 0.5));
				surf_albedo = wood_tint * (0.72 + 0.28 * seam);
			} else if (bw.y < 0.56) {
				// Subtle subway tile backsplash
				float tx_t = smoothstep(0.03, 0.07, abs(fract(bw.x * 16.0) - 0.5));
				float ty_t = smoothstep(0.05, 0.10, abs(fract(bw.y * 26.0) - 0.5));
				surf_albedo = vec3(0.90, 0.91, 0.89) * (0.86 + 0.14 * tx_t * ty_t);
			} else if (bw.y > 0.62 && bw.y < 0.88 && abs(bw.x - 0.5) > 0.14) {
				// Upper flanking kitchen wall cabinets
				surf_albedo = wood_tint * 0.82;
			}
		} else {
			if (bw.y < 0.30) {
				float panel = 0.88 + 0.12 * smoothstep(0.03, 0.06, abs(fract(bw.x * 6.0) - 0.5));
				surf_albedo = wood_tint * panel;
			} else if (bw.y < 0.33) {
				surf_albedo = wood_tint * 1.12; // dado rail highlight
			}
		}

		// Crown molding along top of back wall
		if (bw.y > 0.93) {
			surf_albedo *= 0.82;
		}

		// Framed artwork / mirror on upper back wall (varied by seed)
		if (!is_kitchen && h4 > 0.28) {
			vec2 art_c = vec2(mix(0.36, 0.64, h2), 0.64);
			vec2 art_d = abs(bw - art_c);
			if (art_d.x < 0.14 && art_d.y < 0.11) {
				bool frame = art_d.x > 0.12 || art_d.y > 0.092;
				surf_albedo = frame ? vec3(0.18, 0.13, 0.09) : mix(vec3(0.45, 0.52, 0.58), vec3(0.66, 0.44, 0.28), bw.y * 1.4);
			}
		}

		// Dark furniture / bookshelf / couch / table-lamp silhouettes on lower back wall
		float furn_sil = 0.0;
		if (is_living || is_tv) {
			// Bookshelf on one side with irregular book tops
			float shelf_side = h3 > 0.5 ? 0.18 : 0.82;
			if (abs(bw.x - shelf_side) < 0.15 && bw.y < 0.58) {
				float shelf_bar = smoothstep(0.015, 0.03, abs(fract(bw.y * 7.5) - 0.5));
				float book_h = hash11(floor(bw.x * 42.0) + floor(bw.y * 7.5) * 13.0);
				float in_book = step(fract(bw.y * 7.5), 0.45 + 0.42 * book_h);
				furn_sil = max(furn_sil, mix(0.88, 0.52, shelf_bar * (1.0 - in_book)));
			}
			// Sofa / credenza silhouette across lower center
			if (abs(bw.x - 0.50) < 0.26 && bw.y < 0.28) {
				furn_sil = max(furn_sil, 0.82);
			}
			if (abs(bw.x - 0.50) < 0.23 && bw.y < 0.36) {
				furn_sil = max(furn_sil, 0.72);
			}
		} else if (!is_kitchen) {
			// Bedroom headboard / dresser silhouette
			if (abs(bw.x - 0.50) < 0.24 && bw.y < 0.34) {
				furn_sil = max(furn_sil, 0.78);
			}
		}
		surf_albedo *= (1.0 - 0.74 * furn_sil);

		// Glowing warm table-lamp shade silhouette on back wall
		if (!is_kitchen) {
			vec2 ld = bw - vec2(accent_x, 0.38);
			if (abs(ld.x) < 0.055 && abs(ld.y) < 0.052) {
				surf_emit += accent_col * (is_tv ? 1.15 : 1.45);
			} else if (abs(ld.x) < 0.012 && bw.y < 0.33 && bw.y > 0.16) {
				surf_albedo *= 0.25; // lamp base stem
			}
		}
		surface_lit = 1.05;
	} else if (t_hit >= ty - 1e-4) {
		if (safe_rd.y > 0.0) {
			// CEILING (hit.xz) with glowing warm recessed / pendant lamp disc!
			surf_albedo = mix(vec3(0.92, 0.90, 0.86), wall_tint, 0.25);
			float border_c = smoothstep(0.0, 0.07, min(min(hit.x, 1.0 - hit.x), min(hit.z, room_depth - hit.z)));
			surf_albedo *= mix(0.76, 1.0, border_c);

			vec2 lamp_d = (hit.xz - lamp_pos.xz) * vec2(1.0, 1.0 / max(room_depth * 0.6, 0.6));
			float lr = length(lamp_d);
			float fixture_core = 1.0 - smoothstep(0.045, 0.105, lr);
			float fixture_halo = exp(-lr * lr * 14.0);
			vec3 fixture_col = is_tv ? mix(light_col, vec3(1.0, 0.84, 0.56), 0.35) : light_col;
			surf_emit += fixture_col * (fixture_core * 2.6 + fixture_halo * 0.65);
			surface_lit = 0.85;
		} else {
			// FLOOR (hit.xz) — Douglas fir hardwood planks + warm area rug
			float plank = 0.86 + 0.14 * hash11(floor(hit.x * 16.0) + seed * 7.0);
			float plank_seam = smoothstep(0.02, 0.06, abs(fract(hit.x * 16.0) - 0.5));
			surf_albedo = floor_tint * plank * (0.82 + 0.18 * plank_seam);
			// Central woven rug
			if (abs(hit.x - 0.5) < 0.30 && abs(hit.z - room_depth * 0.52) < room_depth * 0.26) {
				vec3 rug_col = is_kitchen ? vec3(0.50, 0.46, 0.40) : mix(vec3(0.52, 0.24, 0.18), vec3(0.24, 0.36, 0.40), h2);
				surf_albedo = mix(surf_albedo, rug_col, 0.85);
			}
			surface_lit = 0.72;
		}
	} else {
		// LEFT / RIGHT SIDE WALLS (hit.zy)
		float z_norm = hit.z / room_depth;
		surf_albedo = wall_tint * mix(0.84, 0.96, z_norm);
		if (hit.y < 0.30) {
			surf_albedo = wood_tint * 0.85;
		} else if (hit.y > 0.93) {
			surf_albedo *= 0.78;
		}
		// Subtle doorway / alcove silhouette on one side wall
		if (h1 > 0.45 && safe_rd.x > 0.0 && z_norm > 0.42 && z_norm < 0.76 && hit.y < 0.78) {
			surf_albedo *= 0.42;
		}
		surface_lit = 0.90;
	}

	// Combine interior illumination
	vec3 room_col = surf_albedo * (light_col * (0.34 + 0.92 * lamp_atten) + accent_col * accent_atten) * surface_lit * corner_ao + surf_emit;

	// --- 5. Mid-depth foreground parallax silhouette (z = 0.44 * room_depth) ---
	// Shifts at an intermediate parallax speed relative to the back wall for unmistakable 3D depth!
	float z_mid = room_depth * 0.44;
	float t_mid = (z_mid - ro.z) * inv_rd.z;
	if (t_mid > 0.0 && t_mid < t_hit) {
		vec2 mp = ro.xy + safe_rd.xy * t_mid;
		if (mp.x > 0.02 && mp.x < 0.98 && mp.y > 0.02 && mp.y < 0.98) {
			// Potted plant / chair-back / hanging pendant cord silhouette depending on seed
			float mid_occ = 0.0;
			if (h2 < 0.55) {
				// Potted houseplant near lower window corner
				float px_m = h4 > 0.5 ? 0.76 : 0.24;
				vec2 pd = mp - vec2(px_m, 0.20);
				float pot = step(abs(pd.x), 0.055) * step(mp.y, 0.16);
				float leaves = 1.0 - smoothstep(0.06, 0.11, length((mp - vec2(px_m, 0.24)) * vec2(1.1, 0.95)));
				float frond = 0.5 + 0.5 * sin(atan(pd.y, pd.x + 1e-5) * 7.0 + seed * 10.0);
				mid_occ = max(pot, leaves * step(0.35, frond));
			} else {
				// Dining table edge / backrest silhouette at lower mid-room
				mid_occ = step(abs(mp.x - 0.52), 0.18) * step(mp.y, 0.17);
			}
			room_col *= (1.0 - 0.68 * mid_occ);
		}
	}

	// --- 6. Window Dressings (Half-drawn Venetian Blinds OR Draped Curtains) + Craftsman Muntins ---
	// Blinds & curtains live just inside the glass plane
	float blind_mode = h1;
	if (blind_mode < 0.36) {
		// Half-drawn venetian blinds covering upper portion of window
		float blind_h = mix(0.20, 0.54, h3);
		if (UV.y < blind_h) {
			float slat = 0.5 + 0.5 * sin(UV.y * v_win_size.y * 54.0);
			float slat_gap = smoothstep(0.18, 0.78, slat);
			vec3 blind_col = light_col * 0.26 * (0.55 + 0.45 * slat_gap);
			room_col = mix(blind_col, room_col * 0.55 + blind_col * 0.65, slat_gap * 0.38);
		}
	} else if (blind_mode < 0.78) {
		// Soft pleated Craftsman side curtains framing left and right edges
		float drape = mix(0.14, 0.25, h3) - 0.06 * smoothstep(0.35, 0.90, UV.y);
		float edge_u = min(UV.x, 1.0 - UV.x);
		float in_curt = 1.0 - smoothstep(drape - 0.025, drape + 0.015, edge_u);
		if (in_curt > 0.01) {
			float pleat = 0.68 + 0.32 * sin(UV.x * 82.0 + seed * 15.0);
			vec3 curt_col = mix(vec3(0.32, 0.26, 0.22), wall_tint * 0.55, 0.5) * light_col * pleat;
			room_col = mix(room_col, curt_col + room_col * 0.14, in_curt * 0.90);
		}
		// Subtle top valance
		if (UV.y < 0.11) {
			float val_mask = 1.0 - smoothstep(0.08, 0.11, UV.y);
			room_col = mix(room_col, room_col * 0.40, val_mask);
		}
	}

	// Crisp Portland Craftsman double-hung window muntins & sash frame bars (aspect-correct!)
	float border_x = 0.036 / aspect;
	float border_y = 0.034;
	float muntin = 0.0;
	// Outer sash frame
	if (UV.x < border_x || UV.x > 1.0 - border_x || UV.y < border_y || UV.y > 1.0 - border_y) {
		muntin = 1.0;
	}
	// Horizontal meeting rail (double-hung sash divider at ~48% height)
	if (abs(UV.y - 0.48) < 0.022) {
		muntin = 1.0;
	}
	// Upper sash Craftsman vertical muntin bars (3-over-1 or 2-over-1 based on seed)
	if (UV.y < 0.48) {
		float cols = h4 > 0.42 ? 3.0 : 2.0;
		float gx = fract(UV.x * cols);
		float bar_w = 0.020 * cols / aspect;
		if (UV.x > 0.08 && UV.x < 0.92 && (gx < bar_w || gx > 1.0 - bar_w)) {
			muntin = max(muntin, 0.92);
		}
	}
	// Slight ambient vignette near window frame reveal
	float frame_vig = smoothstep(0.0, 0.08, min(min(UV.x, 1.0 - UV.x), min(UV.y, 1.0 - UV.y)));
	room_col *= mix(0.68, 1.0, frame_vig);
	room_col = mix(room_col, vec3(0.03, 0.028, 0.026), muntin * 0.94);

	// --- 7. Exterior Wet Rain-Streaked Glass & Fresnel Specular Reflection ---
	float wet = clamp(wetness, 0.0, 1.0);
	vec2 glass_m = UV * v_win_size;
	// Procedural vertical raindrop rivulets running slowly down the glass
	float col_id = floor(glass_m.x * 16.0);
	float col_h = hash11(col_id * 19.7 + seed * 51.0);
	float drop_y = fract(glass_m.y * 1.4 - time_sec * (0.28 + 0.22 * col_h) + col_h * 7.0);
	float col_x = abs(fract(glass_m.x * 16.0) - 0.5);
	float streak_w = mix(0.08, 0.22, drop_y);
	float streak_mask = (1.0 - smoothstep(streak_w * 0.4, streak_w, col_x)) * smoothstep(0.0, 0.25, drop_y) * step(0.45, col_h);
	float bead_head = 1.0 - smoothstep(0.05, 0.14, length(vec2(col_x * 1.2, (drop_y - 0.92) * 3.5)));
	float rain_signal = clamp(streak_mask * 0.55 + bead_head * 0.95, 0.0, 1.0) * smoothstep(0.10, 0.45, wet);

	// Subtle glass normal perturbation from raindrop streaks
	vec3 glass_n = normalize(
		ts_out
		+ ts_right * ((fract(glass_m.x * 16.0) - 0.5) * rain_signal * 0.24)
		- ts_up * (bead_head * smoothstep(0.10, 0.45, wet) * 0.18)
	);
	NORMAL = mix(glass_n, ts_out, muntin);

	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float om = max(1.0 - ndv, 0.0);
	float om2 = om * om;
	float fresnel = 0.04 + 0.96 * (om2 * om2);

	// Daylight vs twilight/night smooth response:
	// At night_factor < 0.15, smoothly dims interior emission so windows read as realistic glossy tinted glass.
	float emit_ramp = smoothstep(0.10, 0.38, night_factor);
	float day_blend = 1.0 - smoothstep(0.08, 0.28, night_factor);

	// Exterior sky / Cyberpunk wet-street Fresnel reflection tint on the glass pane
	vec3 sky_refl = mix(
		vec3(0.07, 0.11, 0.19) + vec3(0.14, 0.07, 0.09) * wet * (1.0 - UV.y), // damp Portland night sky + warm/neon city bounce
		vec3(0.28, 0.38, 0.50),                                                // Pacific NW daytime sky tint
		day_blend
	);
	float glass_glint = fresnel * (1.0 - muntin * 0.85) * (0.65 + 0.55 * wet + 0.45 * rain_signal);

	// Final PBR outputs (opaque spatial, early-Z friendly, Metal 4.0 + WebGL2 safe)
	vec3 base_glass = mix(vec3(0.020, 0.026, 0.036), vec3(0.045, 0.058, 0.074), day_blend);
	ALBEDO = mix(base_glass + room_col * 0.08 * day_blend + sky_refl * glass_glint * 0.45, vec3(0.05, 0.05, 0.05), muntin);
	ROUGHNESS = mix(mix(0.09, 0.028, wet) * (1.0 - 0.35 * rain_signal), 0.68, muntin);
	METALLIC = mix(0.12 + 0.10 * wet, 0.0, muntin);
	SPECULAR = mix(0.88, 0.25, muntin);

	// Warm/cool interior parallax glow + subtle wet Fresnel reflection shimmer at night
	vec3 final_emit = room_col * (lit_weight * room_energy * night_boost * emission_strength * emit_ramp);
	final_emit += sky_refl * (glass_glint * 0.32 * emit_ramp * (0.35 + 0.65 * wet));
	EMISSION = final_emit;
}
