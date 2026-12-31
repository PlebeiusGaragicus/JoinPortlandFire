shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, specular_schlick_ggx;

// ENGINE 9 WET WINDSHIELD: refracting rain beads + gravity runners + wiper-synchronised clearing.
// One quad per split-windshield half. All drop maths is in metres on the glass (x right, y DOWN), so
// drops stay round whatever the pane aspect. No pow(), no dynamic loops, no unguarded divides.

uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform float wiper_angle = 0.0;          // live pivot rotation.z (radians, 0 = blade straight up)
uniform float wiper_side = -1.0;          // -1 left pane, +1 right pane (decorrelates the drop pattern)
uniform float time_elapsed = 0.0;

// Wiper motion is angle = wiper_sweep * sin(wiper_phase), so the time since the blade last crossed any
// pixel has an exact closed form and needs no history texture.
uniform float wiper_phase = 0.0;          // radians
uniform float wiper_rate = 3.6;           // radians per second
uniform float wiper_run_time = 0.0;       // seconds since the wipers started (ignores strokes before that)
uniform float wiper_idle_time = 0.0;      // seconds since the wipers parked
uniform float wiper_sweep = 0.8028515;    // 46 degrees
uniform float reaccumulate_time = 1.2;

// Geometry, supplied by engine9_controller.gd from the actual 3D pane and wiper arms.
uniform vec2 pane_size = vec2(1.10, 0.94);
uniform vec2 wiper_pivot_uv = vec2(0.467, 1.0585);
uniform vec2 blade_reach = vec2(0.24, 0.68); // inner / outer radius of the rubber, metres

uniform sampler2D screen_tex : hint_screen_texture, filter_linear, repeat_disable;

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

// Stationary beads. Returns xy = outward surface slope, z = coverage.
// rot (cos, sin) turns the cell grid so its rows never line up with the pane or with the other layers.
vec3 bead_layer(vec2 p, vec2 rot, float cell, float rmin, float rmax, float density, float acc, float px, float seed) {
	vec2 q = vec2(rot.x * p.x - rot.y * p.y, rot.y * p.x + rot.x * p.y);
	vec2 g = q / cell + vec2(seed * 37.0 + 100.0, seed * 91.0 + 100.0);
	vec2 id = floor(g);
	vec2 f = fract(g) - 0.5;
	vec2 h = hash22(id);

	// Each bead lands, sits for several seconds, then is replaced by a new one elsewhere in its cell.
	float life = time_elapsed * mix(0.06, 0.17, h.x) + h.y * 7.0;
	float epoch = mod(floor(life), 64.0);
	float ph = fract(life);
	vec2 h2 = hash22(id + vec2(epoch * 17.0, epoch * 5.0 + 211.0));
	vec2 h3 = hash22(id + vec2(epoch * 3.0 + 57.0, epoch * 11.0));

	float r = mix(rmin, rmax, h2.x * h2.x);
	r *= smoothstep(0.0, 0.05, ph) * (1.0 - smoothstep(0.92, 1.0, ph));
	r *= step(h3.x, density);
	r *= smoothstep(h3.y * 0.75, h3.y * 0.75 + 0.25, acc); // beads return one by one after a wipe

	vec2 c = (vec2(h2.y, fract(h3.x * 41.7 + h3.y)) - 0.5) * (1.0 - 2.3 * rmax);
	vec2 e = f - c;
	vec2 d = vec2(rot.x * e.x + rot.y * e.y, (rot.x * e.y - rot.y * e.x) * 0.90); // back to glass axes, slightly tall
	float aa = 0.75 * px / cell;
	float m = (1.0 - smoothstep(r - aa, r + aa, length(d))) * smoothstep(0.0, 0.06, r);
	return vec3(clamp(d / max(r, 0.001), vec2(-1.0), vec2(1.0)) * m, m);
}

// Heavy drops running down the glass. xy = slope, z = drop coverage, w = wet-trail coverage.
vec4 runner_layer(vec2 p, vec2 cell, float density, float px, float seed) {
	float gx = p.x / cell.x + seed * 13.0 + 50.0;
	float col = floor(gx);
	vec2 hc = hash22(vec2(col, seed * 29.0 + 7.0));

	// Stick-slip slide: always downward, but surging and hesitating like real water on glass.
	float v = mix(0.025, 0.095, hc.x);
	float slide = v * (time_elapsed + 0.45 * sin(time_elapsed * 2.0 + hc.y * TAU));
	float gy = (p.y - slide) / cell.y + hc.y * 23.0;
	float row = floor(gy);
	float fy = fract(gy);
	vec2 h = hash22(vec2(col + 19.0, mod(row, 512.0) + 3.0));

	// The path depends on absolute glass height so the trail lies exactly where the drop has been.
	float path = 0.5 + (hc.y - 0.5) * 0.35 + 0.10 * sin(p.y * 31.0 + hc.x * 40.0) + 0.05 * sin(p.y * 73.0 + hc.y * 17.0);
	float on = step(h.x, density);
	float r = mix(0.0042, 0.0078, h.y);
	float yc = 0.86;
	float dx = (fract(gx) - path) * cell.x;
	float dy = (fy - yc) * cell.y;

	vec2 d = vec2(dx, dy * (dy < 0.0 ? 0.55 : 0.90)); // teardrop: tail stretched upward
	float drop = (1.0 - smoothstep(r - 0.75 * px, r + 0.75 * px, length(d))) * on;

	float up = clamp(fy / yc, 0.0, 1.0);              // 1 at the drop, 0 at the far end of its trail
	float tw = r * mix(0.22, 0.62, up);
	float trail = (1.0 - smoothstep(tw - 0.75 * px, tw + 0.75 * px, abs(dx))) * step(fy, yc) * up * on;
	trail *= 0.65 + 0.35 * sin(p.y * 420.0 + hc.x * 50.0);

	vec2 slope = clamp(d / max(r, 0.001), vec2(-1.0), vec2(1.0)) * drop;
	slope.x += clamp(dx / max(tw, 0.0005), -1.0, 1.0) * trail * (1.0 - drop) * 0.6;
	return vec4(slope, drop, trail * (1.0 - drop));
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

	// --- WIPER: seconds since the rubber last crossed this pixel ---
	vec2 rel = p - wiper_pivot_uv * pane_size;
	float r = length(rel);
	float theta = atan(-rel.x, max(-rel.y, 0.0001)); // same sign convention as Node3D.rotation.z
	float cross_a = asin(clamp(theta / max(wiper_sweep, 0.01), -1.0, 1.0));
	float age_a = mod(wiper_phase - cross_a, TAU);
	float age_b = mod(wiper_phase - (PI - cross_a), TAU);
	float age = min(age_a, age_b) / max(wiper_rate, 0.1);
	float stroked = step(age, wiper_run_time);

	float edge = 0.005;
	float half_blade = 0.016 / max(r, 0.05);
	float in_radius = smoothstep(blade_reach.x - edge, blade_reach.x + edge, r)
			* (1.0 - smoothstep(blade_reach.y - edge, blade_reach.y + edge, r));
	float in_angle = 1.0 - smoothstep(wiper_sweep + half_blade, wiper_sweep + half_blade + 0.012, abs(theta));
	float swept = in_radius * in_angle * stroked;
	float acc = mix(1.0, smoothstep(0.0, max(reaccumulate_time, 0.05), age + wiper_idle_time), swept);

	// --- WATER ---
	vec3 mist = bead_layer(p, vec2(0.8829, 0.4695), 0.0125, 0.08, 0.20, 0.26 + 0.50 * rain, acc, px, seed);
	vec3 mist_b = bead_layer(p, vec2(0.7314, -0.6820), 0.0163, 0.07, 0.19, 0.24 + 0.50 * rain, acc, px, seed + 11.0);
	mist = mist_b.z > mist.z ? mist_b : mist;
	vec3 beads = bead_layer(p, vec2(0.9563, -0.2924), 0.0270, 0.09, 0.28, 0.16 + 0.52 * rain, acc, px, seed + 4.0);
	vec4 run_a = runner_layer(p, vec2(0.052, 0.31), 0.12 + 0.50 * rain, px, seed);
	vec4 run_b = runner_layer(p + vec2(0.021, 0.0), vec2(0.083, 0.43), 0.08 + 0.42 * rain, px, seed + 8.0);

	vec2 slope = mist.xy;
	slope = mix(slope, beads.xy, beads.z);
	slope = mix(slope, run_b.xy, max(run_b.z, run_b.w));
	slope = mix(slope, run_a.xy, max(run_a.z, run_a.w));
	float drops = max(max(mist.z * 0.80, beads.z), max(run_a.z, run_b.z));
	float trails = max(run_a.w, run_b.w);

	// Freshly wiped glass keeps 8% of its water, then refills over reaccumulate_time.
	float keep = mix(0.08, 1.0, acc);
	drops *= keep;
	trails *= keep;

	// Thin sheet of water carried on the moving blade, and the ridge it leaves at the end of its reach.
	float blade_d = abs(theta - wiper_angle) * r;
	float squeegee = (1.0 - smoothstep(0.016, 0.030, blade_d)) * in_radius * stroked * (1.0 - step(0.001, wiper_idle_time));
	float ridge_d = (r - blade_reach.y) / 0.0045;
	float ridge = exp(-ridge_d * ridge_d) * in_angle * stroked * exp(-wiper_idle_time * 0.8);
	float film = max(squeegee * 0.22, ridge * 0.20) * (0.4 + 0.6 * rain) + 0.025 * rain * keep;

	float alpha = max(max(drops * 0.90, trails * 0.42), film) * wet;

	// --- OPTICS: a drop is a tiny convex lens, so it shows the scene behind it upside-down ---
	float bulge = clamp(dot(slope, slope), 0.0, 1.0);
	vec2 lens_uv = clamp(SCREEN_UV - slope * vec2(0.075, 0.120), vec2(0.002), vec2(0.998));
	vec3 scene = textureLod(screen_tex, lens_uv, 0.0).rgb;
	float glint = smoothstep(0.35, 0.80, dot(slope, vec2(-0.45, -0.89))) * drops;
	float rim = 1.0 - 0.45 * smoothstep(0.45, 1.0, bulge);
	vec3 cool = vec3(0.86, 0.94, 1.0);

	vec3 n = normalize(NORMAL + (v_right * slope.x - v_up * slope.y) * 0.72);
	NORMAL = n;
	ALBEDO = vec3(0.06, 0.08, 0.11);
	METALLIC = 0.0;
	ROUGHNESS = 0.03;
	SPECULAR = 0.90;
	EMISSION = scene * cool * (rim * 0.52 + glint * 0.34);
	ALPHA = rain_intensity < 0.04 ? 0.0 : clamp(alpha * 0.56, 0.0, 0.62);
}
