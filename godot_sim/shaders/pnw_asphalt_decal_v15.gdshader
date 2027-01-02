shader_type spatial;
render_mode blend_mix, cull_back, depth_draw_never, diffuse_burley, specular_schlick_ggx;

// V15H-PNW-ROAD-MICRODETAIL — Pacific Northwest Street Surface Storytelling & Micro-Weathering Shader
// Godot 4.8 Metal 4.0 Forward+ & Compatibility (WebGL2) safe. Zero blend_premul_alpha, zero screen/depth textures.
//
// Encodes 4 authentic SE Portland street surface storytelling modes via INSTANCE_CUSTOM.x:
//   Mode 0 (< 0.5)  : PBOT Emerald-Green Bike Boxes & Green-Backed Sharrow Conflict Patches w/ tire-scuff wear
//   Mode 1 (0.5..1.5): Glossy Rubberized Tarred Asphalt Crack-Seal Webs & PBOT Rectangular Utility Trench Patches
//   Mode 2 (1.5..2.5): Cast-Iron Curb Storm-Drain Catch-Basin Grates w/ slotted vault depth & damp runoff halo
//   Mode 3 (>= 2.5) : Clustered Fallen PNW Bigleaf Maple Leaves (5-lobed) & Damp Sidewalk-Joint Cushion Moss
//
// Per-instance channels:
//   COLOR           : linear RGB tint modulation, A = overall opacity multiplier
//   INSTANCE_CUSTOM : x = mode (0..3), y = unique seed (0..1), z = sub-mode variant (0..1), w = wear / density (0..1)

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float fade_start_m : hint_range(40.0, 220.0) = 128.0;
uniform float fade_end_m : hint_range(60.0, 240.0) = 172.0;
uniform float depth_bias_m : hint_range(0.0, 0.04) = 0.0055;
uniform vec3 night_sheen_color : source_color = vec3(1.0, 0.66, 0.30);

varying vec3 v_world_pos;
varying vec3 v_world_n;
varying vec3 v_world_t;
varying vec3 v_world_b;
varying float v_cam_dist;
varying flat vec4 v_custom;
varying flat vec4 v_tint;

// --- Sin-free Metal / WebGL2 precision-safe noise primitives ---

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

vec2 hash22(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.xx + p3.yz) * p3.zy);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

float fbm3(vec2 p) {
	float acc = 0.0;
	float amp = 0.52;
	mat2 rot = mat2(vec2(0.80, -0.60), vec2(0.60, 0.80));
	for (int i = 0; i < 3; i++) {
		acc += amp * vnoise(p);
		p = rot * p * 2.05 + vec2(13.7, 29.1);
		amp *= 0.48;
	}
	return acc;
}

// --- 2D Signed Distance Field Primitives ---

float sd_box(vec2 p, vec2 ext) {
	vec2 q = abs(p) - ext;
	return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0);
}

float sd_segment(vec2 p, vec2 a, vec2 b) {
	vec2 pa = p - a;
	vec2 ba = b - a;
	float h = clamp(dot(pa, ba) / max(dot(ba, ba), 0.0001), 0.0, 1.0);
	return length(pa - ba * h);
}

float sd_ring(vec2 p, vec2 c, float rad, float stroke) {
	return abs(length(p - c) - rad) - stroke;
}

// Crisp procedural MUTCD / PBOT bicycle pictogram + sharrow chevrons (oriented traveling toward +y)
float eval_pbot_bike_symbol(vec2 p, bool is_sharrow, float aa) {
	// Shift bike lower when paired with sharrow chevrons
	vec2 bp = p - vec2(0.0, is_sharrow ? -0.18 : -0.05);
	float sc = is_sharrow ? 0.86 : 1.00;
	bp /= sc;

	// Wheels aligned along travel axis (+y = front wheel, -y = rear wheel; bottom rests toward +x)
	float d = sd_ring(bp, vec2(0.09, -0.22), 0.135, 0.022);
	d = min(d, sd_ring(bp, vec2(0.09,  0.22), 0.135, 0.022));

	// Diamond bicycle frame: rear hub -> bottom bracket -> seat post -> head tube -> fork -> handlebars
	vec2 hub_r = vec2(0.09, -0.22);
	vec2 hub_f = vec2(0.09,  0.22);
	vec2 bb    = vec2(0.07, -0.03);
	vec2 seat  = vec2(-0.14, -0.11);
	vec2 head  = vec2(-0.13,  0.14);
	vec2 bar_l = vec2(-0.22,  0.18);
	vec2 bar_r = vec2(-0.19,  0.24);
	vec2 sad_a = vec2(-0.19, -0.17);
	vec2 sad_b = vec2(-0.18, -0.05);

	float tube = 0.021;
	d = min(d, sd_segment(bp, hub_r, bb) - tube);
	d = min(d, sd_segment(bp, hub_r, seat) - tube);
	d = min(d, sd_segment(bp, bb, seat) - tube);
	d = min(d, sd_segment(bp, bb, head) - tube);
	d = min(d, sd_segment(bp, seat, head) - tube);
	d = min(d, sd_segment(bp, hub_f, head) - tube);
	d = min(d, sd_segment(bp, head, bar_l) - tube);
	d = min(d, sd_segment(bp, bar_l, bar_r) - tube * 0.9);
	d = min(d, sd_segment(bp, sad_a, sad_b) - tube * 1.15);

	// Forward chevrons (2 MUTCD sharrow chevrons or 1 bike-box directional arrow)
	if (is_sharrow) {
		float c1 = min(
			sd_segment(p, vec2(-0.34, 0.30), vec2(0.0, 0.50)),
			sd_segment(p, vec2( 0.34, 0.30), vec2(0.0, 0.50))
		) - 0.044;
		float c2 = min(
			sd_segment(p, vec2(-0.34, 0.52), vec2(0.0, 0.72)),
			sd_segment(p, vec2( 0.34, 0.52), vec2(0.0, 0.72))
		) - 0.044;
		d = min(d, min(c1, c2));
	} else {
		float arr = min(
			sd_segment(p, vec2(-0.24, 0.42), vec2(0.0, 0.62)),
			sd_segment(p, vec2( 0.24, 0.42), vec2(0.0, 0.62))
		) - 0.038;
		arr = min(arr, sd_segment(p, vec2(0.0, 0.36), vec2(0.0, 0.58)) - 0.032);
		d = min(d, arr);
	}

	return 1.0 - smoothstep(-aa, aa * 1.8, d);
}

// 5-lobed Pacific NW Bigleaf Maple (Acer macrophyllum) silhouette + veins + contact shadow
vec4 eval_maple_leaf(vec2 lp, float ang, float rad, float aa) {
	float ca = cos(ang);
	float sa = sin(ang);
	vec2 q = vec2(lp.x * ca - lp.y * sa, lp.x * sa + lp.y * ca) / max(rad, 0.02);

	float r = length(q);
	if (r > 1.38) {
		return vec4(0.0);
	}

	float theta = (r > 0.001) ? atan(q.x, q.y) : 0.0;
	// Classic 5-pointed palmate Bigleaf Maple lobe harmonic contour
	float lobe = 0.56
		+ 0.24 * cos(theta * 5.0)
		+ 0.10 * cos(theta * 10.0 - 0.25)
		+ 0.09 * cos(theta * 2.0);
	// Indented basal sinus at stem attachment (q.y < -0.15)
	float base_cut = smoothstep(-0.52, -0.04, q.y + abs(q.x) * 0.42);
	float leaf_rad = lobe * mix(0.28, 1.0, base_cut);
	float d_blade = r - leaf_rad;

	// Slender maple petiole stem extending from base
	float d_stem = sd_segment(q, vec2(0.0, -0.16), vec2(0.04, -0.92)) - 0.042;
	float d_leaf = min(d_blade, d_stem);

	float feather = max(aa / max(rad, 0.02), 0.045);
	float mask = 1.0 - smoothstep(-feather, feather * 1.3, d_leaf);
	float shadow = (1.0 - smoothstep(-0.04, 0.26, d_leaf - 0.05)) * (1.0 - mask * 0.65);

	// Palmate radiating leaf veins + curled rim gradient
	float palm_veins = pow(clamp(1.0 - abs(sin(theta * 2.5)), 0.0001, 1.0), 8.0) * smoothstep(0.06, 0.35, r) * (1.0 - smoothstep(0.55, 0.92, r));
	float rim_curl = smoothstep(0.35, 0.95, r / max(leaf_rad, 0.12));
	return vec4(mask, palm_veins, rim_curl, shadow);
}

void vertex() {
	v_custom = INSTANCE_CUSTOM;
	v_tint = COLOR;

	// Reconstruct world-space orthonormal tangent frame from instance transform
	vec3 bx = MODEL_MATRIX[0].xyz;
	vec3 by = MODEL_MATRIX[1].xyz;
	vec3 bz = MODEL_MATRIX[2].xyz;
	float len_x = max(length(bx), 0.0001);
	float len_y = max(length(by), 0.0001);
	float len_z = max(length(bz), 0.0001);
	v_world_t = bx / len_x;
	v_world_n = by / len_y;
	v_world_b = bz / len_z;

	vec3 inst_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float cam_dist = distance(inst_world, CAMERA_POSITION_WORLD);
	v_cam_dist = cam_dist;

	// Mode-specific far fade cutoff for vertex-stage early collapse (zero fragment cost past cull!)
	float mode_id = INSTANCE_CUSTOM.x;
	float mode_far = (mode_id < 1.5) ? fade_end_m : ((mode_id < 2.5) ? (fade_end_m - 14.0) : (fade_end_m - 18.0));
	if (cam_dist > mode_far + 6.0) {
		VERTEX = vec3(0.0);
		v_world_pos = inst_world;
	} else {
		// Gentle distance-scaled normal bias (emulates GPU polygon_offset: +0.001 m close up, prevents grazing Z-fighting at 150 m!)
		float poly_lift = depth_bias_m * clamp(cam_dist * 0.018, 0.15, 2.6);
		VERTEX += NORMAL * (poly_lift / len_y);
		v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	}
}

void fragment() {
	// Compute screen-space UV derivative BEFORE any branch or discard (100% clean on Metal & WebGL2!)
	float px_uv = max(length(fwidth(UV)), 0.0006);

	float mode_id = v_custom.x;
	float seed = v_custom.y;
	float variant = v_custom.z;
	float wear = v_custom.w;

	float mode_far = (mode_id < 1.5) ? fade_end_m : ((mode_id < 2.5) ? (fade_end_m - 14.0) : (fade_end_m - 18.0));
	float mode_near = max(mode_far - max(fade_end_m - fade_start_m, 24.0), 40.0);
	float dist_fade = 1.0 - smoothstep(mode_near, mode_far, v_cam_dist);
	if (dist_fade <= 0.003 || v_tint.a <= 0.003) {
		ALPHA = 0.0;
		discard;
	}

	vec2 uv = UV;
	vec2 p = (uv - 0.5) * 2.0;   // -1..+1 centered decal coordinates
	vec2 wp = v_world_pos.xz;
	vec2 seed_off = vec2(seed * 53.7, seed * 89.3);

	float wet = clamp(wetness, 0.0, 1.0);
	float night = clamp(night_factor, 0.0, 1.0);
	float near_detail = 1.0 - smoothstep(24.0, 72.0, v_cam_dist);

	// Soft UV edge curtain guarantees ZERO rectangular quad edge artifacts in every mode
	float uv_curtain = 1.0 - smoothstep(0.84, 0.985, max(abs(p.x), abs(p.y)));

	vec3 alb = vec3(0.05);
	float rgh = 0.65;
	float met = 0.0;
	float spec = 0.50;
	float alpha = 0.0;
	vec2 n_slope = vec2(0.0);
	float wet_sheen_mask = 0.0;

	// =========================================================================
	// MODE 0: PBOT EMERALD-GREEN BIKE BOXES & SHARROW CONFLICT PATCHES
	// =========================================================================
	if (mode_id < 0.5) {
		bool is_sharrow = (variant >= 0.5);
		float edge_chip = (fbm3(wp * 2.6 + seed_off) - 0.5) * 0.038;
		vec2 box_ext = is_sharrow ? vec2(0.82, 0.88) : vec2(0.88, 0.86);
		float d_box = sd_box(p, box_ext) + edge_chip;
		float box_mask = 1.0 - smoothstep(-px_uv * 1.4, px_uv * 2.4 + 0.014, d_box);

		if (box_mask <= 0.004) {
			ALPHA = 0.0;
			discard;
		}

		// Crisp white stop-bar / perimeter border + procedural PBOT white bicycle pictogram
		float border_m = 0.0;
		if (!is_sharrow) {
			float front_bar = (1.0 - smoothstep(0.0, 0.016, abs(p.y - 0.78) - 0.068)) * step(abs(p.x), 0.86);
			float rear_bar  = (1.0 - smoothstep(0.0, 0.016, abs(p.y + 0.80) - 0.042)) * step(abs(p.x), 0.86);
			float side_line = (1.0 - smoothstep(0.0, 0.014, abs(abs(p.x) - 0.84) - 0.030)) * step(abs(p.y), 0.84);
			border_m = clamp(max(max(front_bar, rear_bar), side_line), 0.0, 1.0);
		} else {
			// Dashed white conflict-zone side borders on green sharrow lane
			float dash = step(0.32, fract(uv.y * 3.0 + 0.15));
			float side_d = (1.0 - smoothstep(0.0, 0.015, abs(abs(p.x) - 0.76) - 0.038)) * dash * step(abs(p.y), 0.86);
			border_m = side_d;
		}

		float bike_sym = eval_pbot_bike_symbol(p, is_sharrow, max(px_uv * 1.4, 0.008));
		float white_mask = clamp(max(border_m, bike_sym), 0.0, 1.0) * box_mask;

		// Authentic Portland twin vehicle wheel-track tire-scuff wear & aggregate punch-through!
		float tl_u = (p.x + 0.40) / 0.21;
		float tr_u = (p.x - 0.40) / 0.21;
		float track_l = exp(-min(tl_u * tl_u, 16.0));
		float track_r = exp(-min(tr_u * tr_u, 16.0));
		float wheel_tracks = clamp(track_l + track_r, 0.0, 1.0);

		float grit = fbm3(wp * 4.8 + seed_off);
		float fine_grit = vnoise(wp * 22.0 + seed_off);
		float scuff_noise = smoothstep(0.28, 0.78, grit * 0.72 + fine_grit * 0.28);
		float wear_amt = clamp(wheel_tracks * (0.36 + 0.52 * wear) * scuff_noise + (1.0 - grit) * 0.14 * wear, 0.0, 0.82);

		// Iconic PBOT muted bright emerald-jade thermoplastic + weathered white MMA stencil
		vec3 emerald = vec3(0.056, 0.345, 0.195) * v_tint.rgb;
		vec3 white_paint = vec3(0.84, 0.85, 0.81);
		vec3 paint_col = mix(emerald, white_paint, white_mask);

		// Dark tire-rubber smudge & mineral anti-skid bead grain
		vec3 tire_smudge = vec3(0.11, 0.12, 0.13);
		paint_col = mix(paint_col, tire_smudge, wheel_tracks * (0.18 + 0.24 * wear) * (0.4 + 0.6 * fine_grit));
		paint_col *= mix(0.90, 1.08, fine_grit);
		paint_col *= mix(1.0, 0.67, wet);

		// Micro-grit glass-bead normal texture
		float gx = (vnoise(wp * 26.0 + vec2(0.15, 0.0)) - fine_grit) * 0.14 * near_detail;
		float gy = (vnoise(wp * 26.0 + vec2(0.0, 0.15)) - fine_grit) * 0.14 * near_detail;
		n_slope = vec2(gx, gy);

		alb = paint_col;
		rgh = mix(mix(0.56, 0.72, wear_amt), mix(0.11, 0.19, wear_amt), wet);
		met = 0.0;
		spec = mix(0.46, 0.90, wet);
		// Asphalt pokes naturally through worn tire tracks via feathered alpha drop!
		alpha = box_mask * uv_curtain * mix(0.90, 0.42, wear_amt) * (1.0 - 0.14 * (1.0 - grit) * step(0.15, wear));
		wet_sheen_mask = box_mask * (1.0 - wear_amt * 0.5) * 0.55;
	}

	// =========================================================================
	// MODE 1: TARRED ASPHALT CRACK-SEAL WEBS & UTILITY TRENCH REPAIR PATCHES
	// =========================================================================
	else if (mode_id < 1.5) {
		if (variant < 0.55) {
			// --- Sub-mode 1A: Snaking Rubberized Bitumen Tar Crack-Seal Ribbon + Branching Vein ---
			float w_a = fbm3(wp * 0.62 + seed_off) - 0.5;
			float w_b = vnoise(wp * 2.1 - seed_off.yx) - 0.5;
			float main_center = w_a * 0.62 + w_b * 0.18;
			float dx_main = p.x - main_center;

			// Longitudinal taper so crack ends feather organically before quad border
			float len_env = smoothstep(-0.92, -0.58, p.y) * smoothstep(0.92, 0.58, p.y);

			// Secondary forked tributary crack splitting naturally off the main seam
			float branch_side = (seed > 0.5) ? 1.0 : -1.0;
			float branch_y0 = (seed - 0.5) * 0.45;
			float branch_t = p.y - branch_y0;
			float branch_center = main_center + branch_side * max(branch_t, 0.0) * 0.72 + w_b * 0.16;
			float dx_branch = p.x - branch_center;
			float branch_env = smoothstep(0.0, 0.12, branch_t) * smoothstep(0.76, 0.34, branch_t);

			float bead_w = mix(0.042, 0.072, wear) * (0.78 + 0.42 * vnoise(wp * 3.4 + seed_off));
			float aa_c = max(px_uv * 1.4, 0.012);

			float d_main = abs(dx_main) / max(bead_w, 0.015);
			float d_br   = abs(dx_branch) / max(bead_w * 0.78, 0.012);

			float tar_main = (1.0 - smoothstep(0.68, 1.08 + aa_c * 4.0, d_main)) * len_env;
			float tar_br   = (1.0 - smoothstep(0.68, 1.10 + aa_c * 4.0, d_br)) * branch_env * 0.92;
			float tar_core = clamp(max(tar_main, tar_br), 0.0, 1.0);

			// Subtle crumbled aggregate dust lip flanking the hot-poured tar ribbon
			float lip_main = (1.0 - smoothstep(1.0, 2.35, d_main)) * len_env;
			float lip_br   = (1.0 - smoothstep(1.0, 2.25, d_br)) * branch_env;
			float crumble_lip = clamp(max(lip_main, lip_br), 0.0, 1.0) * (1.0 - tar_core);

			float total_m = clamp(tar_core + crumble_lip * 0.42, 0.0, 1.0) * uv_curtain;
			if (total_m <= 0.004) {
				ALPHA = 0.0;
				discard;
			}

			// Raised glossy tar bead curvature normal -> catches sharp sunlight & streetlight highlights!
			float use_br = step(tar_main, tar_br);
			float signed_d = mix(dx_main, dx_branch, use_br) / max(bead_w, 0.02);
			float bead_curve = clamp(signed_d, -1.0, 1.0) * tar_core * 0.48 * near_detail;
			float tar_ripple = (vnoise(wp * 14.0 + seed_off) - 0.5) * 0.14 * near_detail;
			n_slope = vec2(bead_curve + tar_ripple, tar_ripple * 0.8);

			vec3 tar_col = vec3(0.014, 0.015, 0.018) * v_tint.rgb;
			vec3 dust_col = vec3(0.11, 0.115, 0.122) * mix(1.0, 0.58, wet);
			alb = mix(dust_col, tar_col, smoothstep(0.15, 0.65, tar_core));
			// Rubberized tar stays noticeably glossy even dry, turning mirror-slick in PNW rain!
			rgh = mix(mix(0.78, 0.23, tar_core), mix(0.24, 0.045, tar_core), wet);
			met = 0.0;
			spec = mix(mix(0.32, 0.72, tar_core), 1.0, wet);
			alpha = clamp(tar_core * 0.94 + crumble_lip * 0.36, 0.0, 0.94) * uv_curtain;
			wet_sheen_mask = tar_core * 1.15;
		} else {
			// --- Sub-mode 1B: PBOT Saw-Cut Rectangular Utility Trench Repair Patch ---
			float saw_jit = (fbm3(wp * 2.4 + seed_off) - 0.5) * 0.028;
			vec2 patch_ext = vec2(0.74, 0.78);
			float d_rect = sd_box(p, patch_ext) + saw_jit;

			float inner_mask = 1.0 - smoothstep(-0.015, 0.024 + px_uv, d_rect);
			// Thick squeegee rubberized tar perimeter seal around the entire utility cut
			float tar_w = 0.048 + 0.026 * fbm3(wp * 3.8 + seed_off);
			float seam_band = 1.0 - smoothstep(tar_w * 0.55, tar_w * 1.35 + px_uv, abs(d_rect));
			float outer_halo = (1.0 - smoothstep(0.0, 0.14, d_rect)) * (1.0 - inner_mask);

			float patch_vis = clamp(max(inner_mask, seam_band) + outer_halo * 0.35, 0.0, 1.0) * uv_curtain;
			if (patch_vis <= 0.004) {
				ALPHA = 0.0;
				discard;
			}

			// Coarser freshly-rolled utility cold-patch aggregate texture
			float agg_coarse = fbm3(wp * 6.5 + seed_off);
			float agg_fine = vnoise(wp * 28.0 - seed_off);
			float roller_band = 0.94 + 0.06 * sin(p.x * 16.0 + agg_coarse * 3.0);

			vec3 patch_asph = vec3(0.052, 0.056, 0.062) * v_tint.rgb * mix(0.84, 1.16, agg_coarse * 0.65 + agg_fine * 0.35) * roller_band;
			// Optional subtle PBOT/PWB weathered utility locate paint tick on ~22% of patches
			if (variant > 0.88) {
				float tick_d = sd_segment(p, vec2(-0.52, 0.44), vec2(-0.20, 0.44)) - 0.028;
				float tick_m = (1.0 - smoothstep(-0.01, 0.02, tick_d)) * smoothstep(0.25, 0.72, agg_coarse) * 0.55;
				vec3 loc_col = (seed > 0.5) ? vec3(0.10, 0.36, 0.72) : vec3(0.82, 0.64, 0.08);
				patch_asph = mix(patch_asph, loc_col, tick_m);
			}
			patch_asph *= mix(1.0, 0.56, wet);

			vec3 tar_seam_col = vec3(0.013, 0.014, 0.017);
			alb = mix(patch_asph, tar_seam_col, seam_band * 0.92);

			// Subtle recessed saw-cut bevel + coarse aggregate normal
			vec2 edge_raw = vec2(sign(p.x) * step(abs(p.y) - patch_ext.y, abs(p.x) - patch_ext.x),
				sign(p.y) * step(abs(p.x) - patch_ext.x, abs(p.y) - patch_ext.y));
			vec2 edge_dir = edge_raw / max(length(edge_raw), 0.0001);
			float agg_nx = (vnoise(wp * 28.0 + vec2(0.12, 0.0)) - agg_fine) * 0.24 * near_detail;
			float agg_ny = (vnoise(wp * 28.0 + vec2(0.0, 0.12)) - agg_fine) * 0.24 * near_detail;
			n_slope = edge_dir * seam_band * 0.26 * near_detail + vec2(agg_nx, agg_ny);

			float dry_r = mix(0.68, 0.22, seam_band);
			float wet_r = mix(0.13, 0.045, seam_band);
			rgh = mix(dry_r, wet_r, wet);
			met = 0.0;
			spec = mix(mix(0.42, 0.76, seam_band), 0.96, wet);
			alpha = clamp(inner_mask * mix(0.82, 0.92, wear) + seam_band * 0.94 + outer_halo * 0.28, 0.0, 0.94) * uv_curtain;
			wet_sheen_mask = max(seam_band * 1.15, inner_mask * 0.60);
		}
	}

	// =========================================================================
	// MODE 2: CAST-IRON CURB STORM-DRAIN CATCH-BASIN GRATES
	// =========================================================================
	else if (mode_id < 2.5) {
		// Grate housing occupies central 60% so organic damp gutter runoff halo feathers smoothly around it!
		vec2 gp = p / vec2(0.62, 0.58);
		float d_frame = sd_box(gp, vec2(1.0, 1.0));
		float in_frame = 1.0 - smoothstep(-0.02, 0.04 + px_uv, d_frame);

		// Organic damp gutter runoff stain elongated along the curb (local Z / p.y)
		float stain_n = fbm3(wp * 2.2 + seed_off);
		float halo_r = length(vec2(p.x * 1.12, p.y * 0.92)) + (stain_n - 0.5) * 0.36;
		float runoff_halo = (1.0 - smoothstep(0.54, 0.94, halo_r)) * uv_curtain;

		if (max(in_frame, runoff_halo) <= 0.004) {
			ALPHA = 0.0;
			discard;
		}

		// Heavy cast-iron outer rim + 8 anti-aliased parallel intake slots + center tie rib
		float d_inner = sd_box(gp, vec2(0.82, 0.78));
		float is_rim = in_frame * smoothstep(-0.03, 0.03, d_inner);
		float in_opening = 1.0 - smoothstep(-0.02, 0.02, d_inner);

		// 7 slotted drainage openings running across the gutter (local X = gp.x, length along curb = gp.y)
		float bar_phase = gp.y * 4.5;
		float bar_cell = abs(fract(bar_phase + 0.5) - 0.5);
		float bar_aa = max(px_uv * 6.5, 0.035);
		float is_bar = 1.0 - smoothstep(0.18 - bar_aa, 0.22 + bar_aa, bar_cell);
		float is_cross_rib = 1.0 - smoothstep(0.07, 0.11, abs(gp.x));
		float iron_mask = clamp(max(is_rim, in_opening * max(is_bar, is_cross_rib)), 0.0, 1.0);
		float void_mask = clamp(in_opening * (1.0 - iron_mask), 0.0, 1.0);

		// Oxidized dark cast-iron + damp rust patina + occasional trapped soggy gutter leaves
		float rust_n = fbm3(wp * 9.5 + seed_off);
		float rust_m = smoothstep(0.46, 0.78, rust_n + variant * 0.24) * iron_mask;
		vec3 iron_col = mix(vec3(0.068, 0.072, 0.078), vec3(0.19, 0.085, 0.038), rust_m * 0.78) * v_tint.rgb;
		// Subtle metallic wear highlight along top crowns of grate bars
		float bar_crown = (1.0 - smoothstep(0.0, 0.18, bar_cell)) * is_bar * in_opening;
		iron_col *= mix(0.88, 1.24, bar_crown);
		iron_col *= mix(1.0, 0.68, wet);

		vec3 vault_col = vec3(0.005, 0.006, 0.008);
		vec3 damp_halo_col = mix(vec3(0.042, 0.044, 0.046), vec3(0.022, 0.025, 0.028), wet) * mix(0.85, 1.15, stain_n);

		// 1-2 stray damp leaves caught against the upstream edge of the storm grate
		float debris_m = 0.0;
		if (variant > 0.35) {
			vec4 dl = eval_maple_leaf(p - vec2(0.06, -0.52 + seed * 0.18), seed * 6.2831, 0.20, px_uv);
			debris_m = dl.x * 0.90;
		}
		vec3 debris_col = vec3(0.32, 0.17, 0.055) * mix(1.0, 0.62, wet);

		vec3 col = damp_halo_col;
		col = mix(col, vault_col, void_mask);
		col = mix(col, iron_col, iron_mask);
		col = mix(col, debris_col, debris_m);

		// Beveled bar normals for crisp specular catchlights under sun, streetlamps & strobes
		float bar_grad = sin(bar_phase * 6.2831853) * is_bar * in_opening * 0.42 * near_detail;
		float rim_grad_x = sign(gp.x) * is_rim * 0.24 * near_detail;
		n_slope = vec2(rim_grad_x, bar_grad);

		alb = col;
		float iron_rgh = mix(mix(0.42, 0.58, rust_m), mix(0.11, 0.24, rust_m), wet);
		float halo_rgh = mix(0.55, 0.08, wet);
		rgh = mix(mix(halo_rgh, 0.96, void_mask), iron_rgh, iron_mask);
		rgh = mix(rgh, mix(0.68, 0.14, wet), debris_m);
		met = iron_mask * mix(0.72, 0.24, rust_m) * (1.0 - debris_m);
		spec = mix(mix(0.50, 0.06, void_mask), mix(0.78, 0.98, wet), iron_mask);

		float halo_a = runoff_halo * mix(0.34, 0.62, wet) * (0.65 + 0.35 * stain_n);
		float grate_a = max(in_frame * 0.96, debris_m * 0.92);
		alpha = clamp(max(halo_a, grate_a), 0.0, 0.96) * uv_curtain;
		wet_sheen_mask = max(iron_mask * 0.95, runoff_halo * 0.65);
	}

	// =========================================================================
	// MODE 3: FALLEN PNW BIGLEAF MAPLE LEAVES & DAMP SIDEWALK-JOINT MOSS
	// =========================================================================
	else {
		if (variant < 0.62) {
			// --- Sub-mode 3A: Clustered Fallen PNW Bigleaf Maple Leaves (7 layered 5-lobed leaves) ---
			vec3 leaf_col_acc = vec3(0.0);
			float leaf_mask_acc = 0.0;
			float shadow_acc = 0.0;
			vec2 leaf_slope = vec2(0.0);

			int n_leaves = (wear > 0.45) ? 7 : 5;
			for (int i = 0; i < 7; i++) {
				if (i >= n_leaves) {
					break;
				}
				float fi = float(i);
				vec2 h_pos = hash22(vec2(seed * 97.1 + fi * 13.7, fi * 29.3 + variant * 41.0));
				float h_ang = hash21(vec2(fi * 17.3 + seed * 43.1, variant * 71.0));
				float h_col = hash21(vec2(fi * 31.9 + variant * 19.0, seed * 67.3));

				// Distribute naturally into an organic drifted cluster (denser near center/curb edge)
				float r_off = sqrt(max(h_pos.x, 0.0)) * 0.58;
				float a_off = h_pos.y * 6.2831853;
				vec2 c_pos = vec2(cos(a_off), sin(a_off)) * r_off;
				float l_rad = mix(0.20, 0.34, fract(h_ang * 3.7));
				float l_ang = h_ang * 6.2831853;

				vec4 lf = eval_maple_leaf(p - c_pos, l_ang, l_rad, px_uv);
				shadow_acc = max(shadow_acc, lf.w);
				if (lf.x > 0.01) {
					// Rich PNW autumn palette: golden ochre -> warm amber -> burnt russet -> damp mahogany
					vec3 c_ochre   = vec3(0.66, 0.43, 0.085);
					vec3 c_amber   = vec3(0.58, 0.27, 0.065);
					vec3 c_russet  = vec3(0.44, 0.145, 0.048);
					vec3 c_mahog   = vec3(0.23, 0.115, 0.048);
					vec3 l_rgb = mix(c_ochre, c_amber, smoothstep(0.0, 0.38, h_col));
					l_rgb = mix(l_rgb, c_russet, smoothstep(0.35, 0.72, h_col));
					l_rgb = mix(l_rgb, c_mahog, smoothstep(0.68, 1.0, h_col));

					// Darken along veins & dried curled tips
					float spot_n = vnoise((p - c_pos) * 14.0 + vec2(fi * 5.1, seed * 11.0));
					l_rgb *= mix(0.84, 1.12, spot_n);
					l_rgb = mix(l_rgb, l_rgb * 0.56, lf.y * 0.65);
					l_rgb = mix(l_rgb, l_rgb * 0.74, lf.z * 0.40);

					// Top leaf layers over earlier leaves cleanly
					leaf_col_acc = mix(leaf_col_acc, l_rgb, lf.x);
					vec2 d_curl = p - c_pos;
					vec2 curl_dir = d_curl / max(length(d_curl), 0.0001);
					leaf_slope = mix(leaf_slope, curl_dir * lf.z * 0.32 + vec2(lf.y * 0.18), lf.x);
					leaf_mask_acc = max(leaf_mask_acc, lf.x);
				}
			}

			// Soft damp leaf-tannin stain / contact AO under the leaf cluster
			float stain_env = shadow_acc * 0.46;
			float final_a = max(leaf_mask_acc * 0.94, stain_env) * uv_curtain;
			if (final_a <= 0.004) {
				ALPHA = 0.0;
				discard;
			}

			vec3 tannin_shadow = vec3(0.032, 0.028, 0.022);
			vec3 wet_leaf_col = leaf_col_acc * v_tint.rgb * mix(1.0, 0.58, wet);
			alb = mix(tannin_shadow, wet_leaf_col, smoothstep(0.08, 0.55, leaf_mask_acc));
			n_slope = leaf_slope * near_detail;
			// Wet maple leaves turn slick & glistening in Portland rain!
			rgh = mix(mix(0.85, 0.68, leaf_mask_acc), mix(0.32, 0.12, leaf_mask_acc), wet);
			met = 0.0;
			spec = mix(0.36, 0.90, wet) * (0.4 + 0.6 * leaf_mask_acc);
			alpha = final_a;
			wet_sheen_mask = leaf_mask_acc * 0.88;
		} else {
			// --- Sub-mode 3B: Damp Pacific NW Sidewalk-Joint Cushion Moss ---
			float j_meander = (fbm3(wp * 2.2 + seed_off) - 0.5) * 0.16;
			float y_joint = p.y - j_meander;
			float x_env = smoothstep(-0.92, -0.52, p.x) * smoothstep(0.92, 0.52, p.x);

			// Scalloped organic moss colonies swelling along the concrete expansion joint
			float colony_n = fbm3(wp * 3.8 + seed_off);
			float tuft_n   = vnoise(wp * 24.0 - seed_off);
			float micro_n  = vnoise(wp * 54.0 + seed_off.yx);

			float moss_w = mix(0.18, 0.54, colony_n * 0.72 + wear * 0.28) * x_env;
			float d_moss = abs(y_joint) - moss_w;
			float moss_mask = (1.0 - smoothstep(-0.08, 0.10, d_moss)) * smoothstep(0.24, 0.58, colony_n + 0.22 * x_env);

			// Crisp dark concrete expansion joint hairline & damp moisture border
			float joint_line = (1.0 - smoothstep(0.015, 0.055, abs(y_joint))) * x_env;
			float damp_border = (1.0 - smoothstep(moss_w * 0.85, moss_w + 0.26, abs(y_joint))) * x_env;

			float vis_m = max(moss_mask * 0.92, max(joint_line * 0.52, damp_border * mix(0.18, 0.36, wet))) * uv_curtain;
			if (vis_m <= 0.004) {
				ALPHA = 0.0;
				discard;
			}

			// Velvety bryophyte moss color: deep PNW forest emerald base -> bright sunlit olive-chartreuse cushion tips!
			float cushion_h = clamp((1.0 - abs(y_joint) / max(moss_w, 0.08)) * 0.6 + tuft_n * 0.4, 0.0, 1.0);
			vec3 moss_deep = vec3(0.055, 0.155, 0.038);
			vec3 moss_mid  = vec3(0.125, 0.265, 0.058);
			vec3 moss_tip  = vec3(0.255, 0.375, 0.088);
			vec3 moss_col = mix(moss_deep, moss_mid, smoothstep(0.15, 0.62, cushion_h));
			moss_col = mix(moss_col, moss_tip, smoothstep(0.55, 0.92, cushion_h * 0.7 + micro_n * 0.4));
			moss_col *= v_tint.rgb * mix(1.0, 0.66, wet);

			vec3 crack_col = vec3(0.028, 0.032, 0.026);
			vec3 damp_conc = vec3(0.12, 0.13, 0.115) * mix(1.0, 0.62, wet);

			vec3 col = mix(damp_conc, crack_col, joint_line);
			col = mix(col, moss_col, smoothstep(0.12, 0.62, moss_mask));

			float tx = (vnoise(wp * 24.0 + vec2(0.12, 0.0) - seed_off) - tuft_n) * 0.45 * moss_mask * near_detail;
			float ty = (vnoise(wp * 24.0 + vec2(0.0, 0.12) - seed_off) - tuft_n) * 0.45 * moss_mask * near_detail;
			n_slope = vec2(tx, ty);

			alb = col;
			rgh = mix(mix(0.84, 0.93, moss_mask), mix(0.26, 0.46, moss_mask), wet);
			met = 0.0;
			spec = mix(0.24, 0.56, wet);
			alpha = vis_m;
			wet_sheen_mask = max(damp_border * 0.40, moss_mask * 0.18);
		}
	}

	// World-space normal perturbation transformed into Godot view space
	vec3 n_world = normalize(v_world_n - v_world_t * n_slope.x - v_world_b * n_slope.y);
	NORMAL = normalize((VIEW_MATRIX * vec4(n_world, 0.0)).xyz);

	// Subtle physically-grounded grazing Fresnel wet night sheen under distant Portland streetlights
	// (Zero glow when dry; stays tightly capped so ACES/AgX never blooms!)
	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fresnel = pow(clamp(1.0 - ndv, 0.0001, 1.0), 4.0);
	float night_wet = smoothstep(0.22, 0.85, wet) * smoothstep(0.12, 0.78, night);
	vec3 night_glint = night_sheen_color * fresnel * night_wet * wet_sheen_mask * 0.14 * dist_fade;

	ALBEDO = alb;
	ROUGHNESS = clamp(rgh, 0.04, 0.98);
	METALLIC = clamp(met, 0.0, 0.85);
	SPECULAR = clamp(spec, 0.04, 1.0);
	EMISSION = night_glint;
	ALPHA = clamp(alpha * v_tint.a * dist_fade, 0.0, 0.96);
}
