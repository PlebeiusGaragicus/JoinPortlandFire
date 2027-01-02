shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, specular_schlick_ggx;

// NEON-ATMOSPHERE ENGINE 9 PIERCE WET WINDSHIELD (Apple M2 Metal 4.0 optimized):
//   - Multi-layer static micro-droplets + gravity-sliding rain rivulets with Plateau-Rayleigh trail beads
//   - Convex inverted-lens refraction + dreamy mip-bokeh internal caustics that catch warm sodium
//     streetlamps and red/blue Code-3 emergency strobes dramatically at night
//   - Crisp dual-blade wiper sweep clearing with squeegee bow-wave, evaporating micro-film sheen,
//     and staggered physical re-beading (mist -> medium drops -> sliding rivulets) right behind the blade
// All drop math runs in metres on the glass (x right, y DOWN) so beads stay circular at any aspect.
// Zero pow() on negative bases, zero dynamic loops, zero unguarded divides.

uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float wiper_angle = 0.0;          // live pivot rotation.z (radians, 0 = blade straight up)
uniform float wiper_side = -1.0;          // -1 left pane, +1 right pane (decorrelates the drop pattern)
uniform float time_elapsed = 0.0;

// Wiper motion is angle = wiper_sweep * sin(wiper_phase), giving an exact closed-form sweep age
// with zero history textures.
uniform float wiper_phase = 0.0;          // radians
uniform float wiper_rate = 3.6;           // radians per second
uniform float wiper_run_time = 0.0;       // seconds since the wipers started (ignores strokes before that)
uniform float wiper_idle_time = 0.0;      // seconds since the wipers parked
uniform float wiper_sweep = 0.8028515;    // 46 degrees
uniform float reaccumulate_time = 1.2;

// Geometry supplied by engine9_controller.gd from the actual 3D pane and wiper arms.
uniform vec2 pane_size = vec2(1.10, 0.94);
uniform vec2 wiper_pivot_uv = vec2(0.467, 1.0585);
uniform vec2 blade_reach = vec2(0.24, 0.68); // inner / outer radius of the rubber, metres

uniform sampler2D screen_tex : hint_screen_texture, filter_linear_mipmap, repeat_disable;

varying vec3 v_right;
varying vec3 v_up;

float hash21(vec2 p) {
	p = fract(p * vec2(0.1031, 0.1130));
	p += dot(p, p.yx + 33.33);
	return fract((p.x + p.y) * p.x * 7.13);
}

vec2 hash22(vec2 p) {
	vec3 q = fract(vec3(p.x, p.y, p.x) * vec3(0.1031, 0.1030, 0.0973));
	q += dot(q, q.yzx + 33.33);
	return fract((q.xx + q.yz) * q.zy);
}

// Stationary rain beads. Returns xy = hemispherical surface slope, z = coverage.
// rot (cos, sin) rotates each grid so layers never align with the pane or one another.
vec3 bead_layer(vec2 p, vec2 rot, float cell, float rmin, float rmax, float density, float acc, float px, float seed) {
	vec2 q = vec2(rot.x * p.x - rot.y * p.y, rot.y * p.x + rot.x * p.y);
	vec2 g = q / cell + vec2(seed * 37.0 + 100.0, seed * 91.0 + 100.0);
	vec2 id = floor(g);
	vec2 f = fract(g) - 0.5;
	vec2 h = hash22(id);

	// Each bead lands, sits for several seconds, then refreshes elsewhere in its cell.
	float life = time_elapsed * mix(0.06, 0.17, h.x) + h.y * 7.0;
	float epoch = mod(floor(life), 64.0);
	float ph = fract(life);
	vec2 h2 = hash22(id + vec2(epoch * 17.0, epoch * 5.0 + 211.0));
	vec2 h3 = hash22(id + vec2(epoch * 3.0 + 57.0, epoch * 11.0));

	float r = mix(rmin, rmax, h2.x * h2.x);
	r *= smoothstep(0.0, 0.05, ph) * (1.0 - smoothstep(0.92, 1.0, ph));
	r *= step(h3.x, density);
	// Beads pop back organically one by one as fresh rain strikes freshly wiped glass
	r *= smoothstep(h3.y * 0.72, h3.y * 0.72 + 0.24, acc);

	vec2 c = (vec2(h2.y, fract(h3.x * 41.7 + h3.y)) - 0.5) * (1.0 - 2.3 * rmax);
	vec2 e = f - c;
	vec2 d = vec2(rot.x * e.x + rot.y * e.y, (rot.x * e.y - rot.y * e.x) * 0.88); // slightly gravity-sagged
	float aa = 0.75 * px / cell;
	float dist = length(d);
	float m = (1.0 - smoothstep(r - aa, r + aa, dist)) * smoothstep(0.0, 0.05, r);
	vec2 unit_slope = clamp(d / max(r, 0.001), vec2(-1.0), vec2(1.0));
	// Slightly steeper gravity-sag curvature near the bottom meniscus of each bead
	unit_slope.y += 0.14 * m;
	return vec3(clamp(unit_slope, vec2(-1.0), vec2(1.0)) * m, m);
}

// Gravity-sliding rain rivulets with stick-slip surge & coalesced Plateau-Rayleigh mini-beads along the trail.
// Returns xy = slope, z = teardrop + mini-bead coverage, w = wet-rivulet trail coverage.
vec4 runner_layer(vec2 p, vec2 cell, float density, float acc_run, float px, float seed) {
	float gx = p.x / cell.x + seed * 13.0 + 50.0;
	float col = floor(gx);
	vec2 hc = hash22(vec2(col, seed * 29.0 + 7.0));

	// Stick-slip slide: strictly downward, accelerating and pausing like real glass rivulets.
	float v = mix(0.028, 0.108, hc.x);
	float slide = v * (time_elapsed + 0.48 * sin(time_elapsed * 2.1 + hc.y * TAU));
	float gy = (p.y - slide) / cell.y + hc.y * 23.0;
	float row = floor(gy);
	float fy = fract(gy);
	vec2 h = hash22(vec2(col + 19.0, mod(row, 512.0) + 3.0));

	// Capillary path depends on absolute glass Y so the trail tracks the head precisely.
	float path = 0.5 + (hc.y - 0.5) * 0.36
		+ 0.11 * sin(p.y * 29.0 + hc.x * 40.0)
		+ 0.055 * sin(p.y * 71.0 + hc.y * 17.0);
	float on = step(h.x, density) * smoothstep(h.y * 0.55, h.y * 0.55 + 0.35, acc_run);
	float r = mix(0.0044, 0.0084, h.y);
	float yc = 0.86;
	float dx = (fract(gx) - path) * cell.x;
	float dy = (fy - yc) * cell.y;

	// Bulbous sagging teardrop head with stretched upper tail
	vec2 d = vec2(dx, dy * (dy < 0.0 ? 0.52 : 0.94));
	float drop = (1.0 - smoothstep(r - 0.75 * px, r + 0.75 * px, length(d))) * on;

	float up = clamp(fy / yc, 0.0, 1.0); // 1 at head, 0 at far tail
	float tw = r * mix(0.20, 0.64, up);
	float trail_core = (1.0 - smoothstep(tw - 0.75 * px, tw + 0.75 * px, abs(dx))) * step(fy, yc) * up * on;

	// Coalesced mini-beads left behind along the rivulet path (Plateau-Rayleigh breakup)
	float bead_cell = 0.022;
	float by = p.y / bead_cell + hc.x * 17.0;
	float bid = floor(by);
	float bfy = fract(by) - 0.5;
	float bh = hash21(vec2(col * 3.7 + seed, bid));
	float b_rad = r * mix(0.26, 0.48, bh);
	vec2 bd = vec2(dx, bfy * bead_cell * 0.85);
	float mini_bead = (1.0 - smoothstep(b_rad - 0.75 * px, b_rad + 0.75 * px, length(bd)))
		* step(fy, yc - 0.04) * step(0.32, bh) * smoothstep(0.08, 0.55, up) * on;

	float trail = trail_core * (0.58 + 0.42 * sin(p.y * 420.0 + hc.x * 50.0));
	float head_and_beads = max(drop, mini_bead * 0.88);

	vec2 slope = clamp(d / max(r, 0.001), vec2(-1.0), vec2(1.0)) * drop;
	vec2 mini_slope = clamp(bd / max(b_rad, 0.0008), vec2(-1.0), vec2(1.0)) * mini_bead * (1.0 - drop);
	slope += mini_slope * 0.85;
	slope.x += clamp(dx / max(tw, 0.0005), -1.0, 1.0) * trail * (1.0 - head_and_beads) * 0.62;
	return vec4(clamp(slope, vec2(-1.0), vec2(1.0)), head_and_beads, trail * (1.0 - head_and_beads));
}

void vertex() {
	v_right = normalize((MODELVIEW_MATRIX * vec4(1.0, 0.0, 0.0, 0.0)).xyz);
	v_up = normalize((MODELVIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz);
}

void fragment() {
	vec2 p = UV * pane_size;
	float px = max(length(fwidth(p)) * 0.7071, 0.00005); // metres of glass per screen pixel
	float wet = smoothstep(0.04, 0.12, rain_intensity);
	float rain = clamp(rain_intensity, 0.0, 1.0);
	float seed = wiper_side > 0.0 ? 2.0 : 1.0;

	// --- 1. DUAL-BLADE WIPER SWEEP: exact closed-form seconds since rubber crossed this pixel ---
	vec2 rel = p - wiper_pivot_uv * pane_size;
	float r = length(rel);
	float theta = atan(-rel.x, max(-rel.y, 0.0001)); // matches Node3D.rotation.z sign convention
	float cross_a = asin(clamp(theta / max(wiper_sweep, 0.01), -1.0, 1.0));
	float age_a = mod(wiper_phase - cross_a, TAU);
	float age_b = mod(wiper_phase - (PI - cross_a), TAU);
	float age = min(age_a, age_b) / max(wiper_rate, 0.1);
	float stroked = step(age, wiper_run_time);

	float edge = 0.0045;
	float half_blade = 0.016 / max(r, 0.05);
	float in_radius = smoothstep(blade_reach.x - edge, blade_reach.x + edge, r)
			* (1.0 - smoothstep(blade_reach.y - edge, blade_reach.y + edge, r));
	float in_angle = 1.0 - smoothstep(wiper_sweep + half_blade, wiper_sweep + half_blade + 0.012, abs(theta));
	float swept = in_radius * in_angle * stroked;
	float total_age = age + wiper_idle_time;
	float acc = mix(1.0, smoothstep(0.0, max(reaccumulate_time, 0.05), total_age), swept);

	// Staggered physical re-beading right behind the rubber blade:
	// micro-mist lands first, medium drops rebuild next, heavy gravity rivulets form last!
	float acc_mist = mix(1.0, smoothstep(0.04, 0.62, acc), swept);
	float acc_bead = mix(1.0, smoothstep(0.22, 0.94, acc), swept);
	float acc_run = mix(1.0, smoothstep(0.46, 1.0, acc), swept);

	// --- 2. MULTI-LAYER MICRO-DROPLETS & GRAVITY-SLIDING RAIN RIVULETS ---
	vec3 mist = bead_layer(p, vec2(0.8829, 0.4695), 0.0118, 0.08, 0.21, 0.28 + 0.52 * rain, acc_mist, px, seed);
	vec3 mist_b = bead_layer(p, vec2(0.7314, -0.6820), 0.0158, 0.07, 0.20, 0.25 + 0.50 * rain, acc_mist, px, seed + 11.0);
	mist = mist_b.z > mist.z ? mist_b : mist;
	vec3 beads = bead_layer(p, vec2(0.9563, -0.2924), 0.0265, 0.09, 0.29, 0.17 + 0.54 * rain, acc_bead, px, seed + 4.0);
	vec4 run_a = runner_layer(p, vec2(0.050, 0.30), 0.13 + 0.52 * rain, acc_run, px, seed);
	vec4 run_b = runner_layer(p + vec2(0.021, 0.0), vec2(0.081, 0.42), 0.09 + 0.44 * rain, acc_run, px, seed + 8.0);

	vec2 slope = mist.xy;
	slope = mix(slope, beads.xy, beads.z);
	slope = mix(slope, run_b.xy, max(run_b.z, run_b.w));
	slope = mix(slope, run_a.xy, max(run_a.z, run_a.w));
	float drops = max(max(mist.z * 0.82, beads.z), max(run_a.z, run_b.z));
	float trails = max(run_a.w, run_b.w);

	// Freshly wiped glass is squeaky clear (~1.5% trace) then re-beads smoothly over reaccumulate_time
	float keep = mix(0.015, 1.0, acc);
	drops *= mix(0.02, 1.0, acc_mist);
	trails *= keep;

	// Squeegee bow-wave carried on the moving blade + brief evaporating micro-film trail + outer arc water ridge
	float blade_active = 1.0 - step(0.001, wiper_idle_time);
	float blade_d = abs(theta - wiper_angle) * r;
	float squeegee = (1.0 - smoothstep(0.012, 0.028, blade_d)) * in_radius * stroked * blade_active;
	// Brief ultra-thin evaporating rubber-sweep micro-sheen directly behind the moving blade (0..0.22 s)
	float evap_trail = exp(-age * 11.0) * smoothstep(0.0, 0.025, age) * swept * blade_active;
	float micro_streak = 0.65 + 0.35 * sin(r * 190.0 + seed * 5.0);
	float wipe_film = evap_trail * micro_streak * 0.14 * (0.45 + 0.55 * rain);
	// Accumulated outer water bead ridge along blade_reach.y
	float ridge_d = (r - blade_reach.y) / 0.0048;
	float ridge = exp(-(ridge_d * ridge_d)) * in_angle * stroked * exp(-wiper_idle_time * 0.75);
	float film = max(max(squeegee * 0.28, ridge * 0.26), wipe_film) * (0.42 + 0.58 * rain) + 0.018 * rain * keep;

	float alpha = max(max(drops * 0.92, trails * 0.45), film) * wet;

	// --- 3. NIGHT-AWARE CONVEX LENS OPTICS: SODIUM LAMPS & RED/BLUE CODE-3 STROBE REFRACTION ---
	float bulge = clamp(dot(slope, slope), 0.0, 1.0);
	vec2 lens_uv = clamp(SCREEN_UV - slope * vec2(0.082, 0.132), vec2(0.002), vec2(0.998));
	vec3 scene = textureLod(screen_tex, lens_uv, 0.0).rgb;
	// Soft mip-bokeh caustic tap slightly biased upward to catch overhead sodium lamps & roof Code-3 strobes!
	vec2 caustic_uv = clamp(SCREEN_UV - slope * vec2(0.048, 0.075) + vec2(0.0, -0.012), vec2(0.002), vec2(0.998));
	vec3 bokeh = textureLod(screen_tex, caustic_uv, 1.8).rgb;

	// Infer ambient darkness cleanly from bokeh luminance (zero extra uniforms required!)
	float bg_luma = dot(bokeh, vec3(0.2126, 0.7152, 0.0722));
	float night_w = 1.0 - smoothstep(0.08, 0.34, bg_luma);

	// Detect bright high-chroma HDR light peaks (warm amber sodium lamps, red/blue Code-3 strobes, neon)
	float peak_max = max(scene.r, max(scene.g, scene.b));
	float peak_min = min(scene.r, min(scene.g, scene.b));
	float chroma = clamp((peak_max - peak_min) / max(peak_max, 0.05), 0.0, 1.0);
	vec3 hdr_flare = max(scene - vec3(0.32), vec3(0.0)) * (0.45 + 0.95 * chroma);
	vec3 bokeh_flare = max(bokeh - vec3(0.20), vec3(0.0)) * (0.35 + 0.85 * night_w);

	// Physical hemispherical lens rim & bottom-meniscus internal caustic crescent
	float top_glint = smoothstep(0.32, 0.84, dot(slope, vec2(-0.42, -0.91))) * drops;
	float bottom_caustic = smoothstep(0.28, 0.88, dot(slope, vec2(0.18, 0.98))) * drops;
	float rim_dark = 1.0 - 0.42 * smoothstep(0.46, 1.0, bulge);
	float edge_fresnel = smoothstep(0.40, 0.96, bulge) * max(drops, trails * 0.65);

	// Subtle Code-3 red/blue + sodium warm-tint grazing glint along curved droplets & wiper film at night
	float strobe_alt = smoothstep(-0.2, 0.2, sin(time_elapsed * 14.5 + wiper_side * 1.4));
	vec3 code3_tint = mix(vec3(1.0, 0.14, 0.09), vec3(0.12, 0.46, 1.0), strobe_alt);
	vec3 sodium_tint = vec3(1.0, 0.68, 0.26);
	float scene_red_blue = smoothstep(0.25, 0.85, max(bokeh.r - bokeh.g * 0.65, bokeh.b - bokeh.g * 0.55));
	vec3 night_rim_col = mix(sodium_tint * 0.26, code3_tint * 0.55, scene_red_blue);

	vec3 cool = mix(vec3(0.88, 0.95, 1.0), vec3(0.95, 0.96, 1.0), night_w);
	vec3 caustic_glow = (hdr_flare * (0.58 + 0.85 * bottom_caustic) + bokeh_flare * (0.42 + 0.60 * top_glint)) * drops;
	vec3 film_sheen = (bokeh * 0.32 + night_rim_col * 0.22 * night_w) * (wipe_film * 2.4 + squeegee * 0.85 + ridge * 0.70);

	// Perturb PBR NORMAL strongly so Godot's real 3D Code-3 strobes, headlights & streetlights sparkle via Schlick-GGX!
	vec3 n = normalize(NORMAL + (v_right * slope.x - v_up * slope.y) * 0.86);
	NORMAL = n;
	ALBEDO = vec3(0.05, 0.07, 0.10);
	METALLIC = 0.0;
	ROUGHNESS = mix(0.022, 0.095, clamp(trails + wipe_film * 2.0, 0.0, 1.0) * (1.0 - drops));
	SPECULAR = 1.0;

	vec3 refracted_out = scene * cool * (rim_dark * 0.54 + top_glint * 0.36)
		+ caustic_glow * (0.52 + 0.48 * night_w)
		+ night_rim_col * (edge_fresnel * 0.26 + top_glint * 0.34) * night_w
		+ film_sheen;
	// Soft HDR knee so brilliant headlights/strobes sparkle richly without blowing out ACES/AgX bloom
	EMISSION = refracted_out / (vec3(1.0) + max(refracted_out - vec3(1.2), vec3(0.0)) * 0.35);
	ALPHA = rain_intensity < 0.04 ? 0.0 : clamp(alpha * 0.58, 0.0, 0.66);
}
