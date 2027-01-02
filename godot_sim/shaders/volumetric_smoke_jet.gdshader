shader_type spatial;
render_mode blend_mix, unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled;

// V18 VOLUMETRIC SMOKE JETS: every eave, soffit, gable, ridge, window, door and crack in ONE MultiMesh draw (max 12 jets)
//
// Mesh: unit BoxMesh. Instance transform = the jet's box in the world. INSTANCE_CUSTOM.x = jet index into the arrays.
// Jet space: origin at the centre of the EXHAUST part of the opening on the outer face, +X along the wall, +Y up,
//   +Z outdoors. Centreline c(t) = V t + 0.5 A t^2, where t is the smoke's age since it left the opening.
// Write instances far to near. Boxes must hold c(t) plus 1.7 radii, including the wind bend (see bend_accel).
// The CPU integrates every phase (phase += speed * dt, wrapped 0..1), so a speed change or a reversal never jumps.
// A negative flow speed draws the smoke back into the opening: that is the "breathing" of a vent-limited fire.
// cull_front + no depth test = correct from inside the plume. Walls cut it through the depth texture instead.
// The first solid step is bisected back to the face of the smoke, so few steps still give crisp billows. From there two taps
// towards the sun give Beer-Lambert self-shadowing.
// Output is straight alpha (ALBEDO = rgb / alpha). Never use blend_premul_alpha here.

const int MAX_STEPS = 20;
const int HISTORY_SLOTS = 32;
const float FACE = 0.8;                       // 1/m, where a plume starts to look solid

uniform sampler3D noise_tex : filter_linear, repeat_enable, hint_default_white; // RGBA8: R = FBM density, GBA = curl * 0.5 + 0.5. Unset = procedural
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;

uniform vec4 jet_origin[12];   // xyz world, w yaw = atan(out.x, out.z)
uniform vec4 jet_lo[12];       // xyz box min (jet space, m), w noise tiles per metre (constant for a source's lifetime)
uniform vec4 jet_hi[12];       // xyz box max (jet space, m), w noise stretch along the jet (constant for a source's lifetime)
uniform vec4 jet_shape[12];    // half width, half height, start radius, spread per metre
uniform vec4 jet_vel[12];      // xyz MEAN exit velocity (jet space, m/s), w max age (s)
uniform vec4 jet_acc[12];      // xyz buoyancy and entrainment drag (jet space, m/s2, no wind), w extinction at the opening (1/m)
uniform vec4 jet_color[12];    // linear albedo rgb, w turbulence 0..1 (used where history is off)
uniform vec4 jet_phase[12];    // x flow_phase 0..1, y boil 0..1, z pulse (rad), w intake 0..1
uniform vec4 jet_pulse[12];    // x pulse_amp 0..1, y pulse rate (rad/s), z steam_fraction 0..1 (history off), w wind share 0..1
uniform vec4 jet_event[12];    // x backdraft_heat 0..1, y front age (s, 99 = steady), z head bulge, w firelight at the opening
uniform vec4 jet_intake[12];   // x strength 0..1, y intake height (m), z reach (m), w seed 0..1
uniform vec4 jet_mix[12];      // x zone (0 room, 1 attic), y history weight 0..1, z open air 0..1 (1 = ridge, no wall behind), w tan smoke sucked back in 0..1

// VVDC history per zone. Slot 0 = now, slot k = history_lag + (k - 1) * history_dt seconds ago
uniform vec4 history_rgba[32];         // room: linear albedo rgb, a = density multiplier (1 = as jet_acc.w)
uniform vec4 history_params[32];       // room: x steam_fraction, y turbulence, z wood_smoke_ratio, w fire heat carried out
uniform vec4 history_rgba_attic[32];
uniform vec4 history_params_attic[32];
uniform float history_dt = 0.25;
uniform float history_lag = 0.25;      // seconds since the last push, 0..history_dt

uniform int steps : hint_range(5, 20) = 18;   // ceiling; the shader lowers it for short rays and with distance
uniform float soft_m = 0.12;           // fade against walls, roofs and ground
uniform vec3 wind_vec = vec3(0.0);     // m/s, world space, blowing towards
uniform float ground_y = -100000.0;    // smoke thins out just above this height, or the ground would slice it into stripes
uniform float wind_response = 0.28;    // 1/s, how fast smoke picks up the wind

uniform vec3 sun_dir = vec3(0.3, 0.8, 0.5);   // towards the sun, world
uniform vec3 sun_rgb = vec3(1.0);
uniform vec3 ambient_rgb = vec3(0.4);
uniform vec3 haze_rgb = vec3(0.6);
uniform float haze_density = 0.00004;
uniform float flame_energy = 1.2;
uniform vec4 glow_a = vec4(0.0);              // xyz world, w strength
uniform vec4 glow_b = vec4(0.0);
uniform float glow_gain = 1.0;

// Room smoke between the camera and a jet seen through a window
uniform mat4 room_from_world = mat4(1.0);
uniform vec3 room_half = vec3(1.0);
uniform float layer_interface_y = 1.65;       // m above the room floor
uniform float layer_density = 0.0;            // 1/m, 0 = off

varying vec3 v_world;
varying flat int v_id;
varying flat float v_procedural;
varying flat vec4 v_bound_a;    // spheres around four stretches of the plume (jet space, w = radius)
varying flat vec4 v_bound_b;
varying flat vec4 v_bound_c;
varying flat vec4 v_bound_d;

struct JetPoint {
	float sigma;
	float q;         // 0 in the core, 1 at the nominal edge
	float radius;
	float flame;
	float steam;
	float turb;
	float carried;   // density multiplier from the history
	float heat;      // fire heat the smoke carried out with it
	float arc;       // metres travelled
	float n_lo;
	float n_hi;
	vec3 albedo;
	vec2 off;
	vec3 uvw;
	vec3 tangent;
	vec3 side;
	vec3 up;
};

const vec3 STEAM_ALBEDO = vec3(0.94, 0.965, 0.985);
const vec3 WOOD_ALBEDO = vec3(0.36, 0.23, 0.13);
const vec3 FIRE_TINT = vec3(1.0, 0.28, 0.035);

vec4 hash_cell(vec3 i) {
	i = mod(i, 6.0);
	vec4 q = fract(i.xyzx * vec4(0.1031, 0.1030, 0.0973, 0.1099));
	q += dot(q, q.wzxy + 33.33);
	return fract((q.xxyz + q.yzzw) * q.zywx);
}

// Stand-in with the same layout and the same period of 1 as noise_tex. Slower: meant for tests and missing textures
vec4 noise_procedural(vec3 p) {
	p *= 6.0;
	vec3 i = floor(p);
	vec3 f = p - i;
	f = f * f * (3.0 - 2.0 * f);
	vec4 a = mix(hash_cell(i), hash_cell(i + vec3(1.0, 0.0, 0.0)), f.x);
	vec4 b = mix(hash_cell(i + vec3(0.0, 1.0, 0.0)), hash_cell(i + vec3(1.0, 1.0, 0.0)), f.x);
	vec4 c = mix(hash_cell(i + vec3(0.0, 0.0, 1.0)), hash_cell(i + vec3(1.0, 0.0, 1.0)), f.x);
	vec4 d = mix(hash_cell(i + vec3(0.0, 1.0, 1.0)), hash_cell(i + vec3(1.0, 1.0, 1.0)), f.x);
	return mix(mix(a, b, f.y), mix(c, d, f.y), f.z);
}

vec4 noise4(vec3 p) {
	if (v_procedural > 0.5) {
		return noise_procedural(p);
	}
	return textureLod(noise_tex, p, 0.0);
}

// Interleaved gradient noise. Static on purpose: the project has no TAA to average an animated pattern
float ign(vec2 px) {
	return fract(52.9829189 * fract(dot(px, vec2(0.06711056, 0.00583715))));
}

// Folded noise: round lobes with sharp creases between them, the cauliflower head of a turbulent plume
float billow(float n) {
	return sqrt(abs(2.0 * n - 1.0));
}

// Glowing soot from 900 K (crimson tips) over 1400 K (amber) and 2000 K (gold) to 2800 K (ignition core).
// Hue: Planck spectra through the CIE 1931 observer in linear sRGB, fitted as green/red = exp(0.616 - 3895 / T).
// Level: real radiance spans seven decades over this range, so it is exposed like film, with a shoulder that holds every
// core between 3.0 and 6.5 whatever energy the caller sends. There the film layers bleed into each other, towards white.
vec3 black_body(float heat, float gain) {
	float kelvin = mix(900.0, 2800.0, heat);
	vec3 c = vec3(1.0, exp(0.616 - 3895.0 / kelvin), max(kelvin - 1950.0, 0.0) * 0.00014);
	c = mix(c, vec3(1.0, 0.78, 0.46), 0.80 * smoothstep(0.66, 1.06, heat));
	float level = (0.05 + 1.80 * heat) * gain;
	float over = max(level - 3.0, 0.0);
	return c * (min(level, 3.0) + 3.5 * (1.0 - exp(-over / 3.5)));
}

// Firelight scattered inside the smoke. The soot between p and the fire dims and reddens it
vec3 fire_glow(vec3 p, float sigma) {
	vec3 da = p - glow_a.xyz;
	vec3 db = p - glow_b.xyz;
	float a2 = dot(da, da);
	float b2 = dot(db, db);
	float ta = exp(-min(sigma * 0.10 * sqrt(a2), 1.6));
	float tb = exp(-min(sigma * 0.10 * sqrt(b2), 1.6));
	float g = glow_a.w * ta / (1.0 + a2 * 0.28) + glow_b.w * tb / (1.0 + b2 * 0.10);
	return FIRE_TINT * g * glow_gain;
}

// Distances along the ray where it enters and leaves a box (y > x when it hits)
vec2 box_hit(vec3 o, vec3 d, vec3 lo, vec3 hi) {
	vec3 inv = 1.0 / (d + vec3(lessThan(abs(d), vec3(1e-5))) * 1e-4);
	vec3 a = (lo - o) * inv;
	vec3 b = (hi - o) * inv;
	vec3 mn = min(a, b);
	vec3 mx = max(a, b);
	return vec2(max(max(mn.x, mn.y), mn.z), min(min(mx.x, mx.y), mx.z));
}

// Henyey-Greenstein scaled so that isotropic scattering is 1
float hg(float c, float g) {
	float k = 1.0 + g * g - 2.0 * g * c;
	return (1.0 - g * g) / max(k * sqrt(max(k, 1e-4)), 1e-4);
}

// Forward lobe for the silver lining, weak back lobe so front-lit smoke is not flat
float phase_dual(float c) {
	return min(mix(hg(c, -0.25), hg(c, 0.60), 0.60), 3.0);
}

float layer_transmittance(vec3 cam, vec3 p) {
	if (layer_density < 0.01) {
		return 1.0;
	}
	vec3 o = (room_from_world * vec4(cam, 1.0)).xyz;
	vec3 d = (room_from_world * vec4(p, 1.0)).xyz - o;
	float len = max(length(d), 1e-3);
	vec2 t = box_hit(o, d / len, vec3(-room_half.x, layer_interface_y - room_half.y, -room_half.z), room_half);
	return exp(-max(min(t.y, len) - max(t.x, 0.0), 0.0) * layer_density * 0.8);
}

// Buoyancy plus wind. Smoke against a wall may be pressed flat but never blown through it.
// The CPU must use this same formula when it sizes the box.
vec3 bend_accel(int j, vec3 wind_local) {
	vec3 a = jet_acc[j].xyz + wind_local * wind_response * jet_pulse[j].w;
	float wall_limit = -1.6 * max(jet_vel[j].z, 0.0) / max(jet_vel[j].w, 0.1);
	a.z = mix(max(a.z, wall_limit), a.z, jet_mix[j].z);
	return a;
}

// Acceleration that lengthens the path. Drag against the way out shortens it, so it must not fatten the plume.
// The CPU must use this same formula too.
float arc_accel(vec3 acc) {
	return length(vec3(acc.xy, max(acc.z, 0.0)));
}

// Sphere that holds all visible smoke aged f0..f1 of the jet's life
vec4 bound_sphere(int j, vec3 acc, float f0, float f1) {
	vec3 vel = jet_vel[j].xyz;
	vec4 shape = jet_shape[j];
	float ta = max(jet_vel[j].w, 0.1) * f0;
	float tb = max(jet_vel[j].w, 0.1) * f1;
	vec3 a = vel * ta + 0.5 * acc * ta * ta;
	vec3 b = vel * tb + 0.5 * acc * tb * tb;
	float arc = length(vel) * tb + 0.5 * arc_accel(acc) * tb * tb;
	float r = (shape.z + shape.w * arc) * (1.0 + 0.25 * jet_pulse[j].x) * (1.0 + max(jet_event[j].z, 0.0));
	float sag = 0.125 * length(acc) * (tb - ta) * (tb - ta);
	return vec4((a + b) * 0.5, 0.5 * distance(a, b) + sag + 1.55 * r + length(shape.xy));
}

// Grows span so that it covers the part of the ray inside the sphere
vec2 cover_sphere(vec2 span, vec3 o, vec3 d, vec4 ball) {
	vec3 m = ball.xyz - o;
	float mid = dot(m, d);
	float h = ball.w * ball.w - dot(m, m) + mid * mid;
	if (h <= 0.0) {
		return span;
	}
	h = sqrt(h);
	return vec2(min(span.x, mid - h), max(span.y, mid + h));
}

// Everything about the smoke at p except noise and history. t = its age, from the solve in fragment()
JetPoint jet_locate(vec3 p, int j, vec3 acc, float t) {
	JetPoint s;
	vec3 vel = jet_vel[j].xyz;
	float t_max = max(jet_vel[j].w, 0.1);
	vec4 shape = jet_shape[j];
	float u = length(vel);
	float a = arc_accel(acc);
	vec3 o = p - (vel * t + 0.5 * acc * t * t);
	s.tangent = normalize(vel + acc * t + vec3(0.0, 0.0, 1e-4));
	s.side = normalize(vec3(1.0, 0.0, 0.0) - s.tangent * s.tangent.x + vec3(0.0, 1e-4, 0.0));
	s.up = cross(s.tangent, s.side);
	s.off = vec2(dot(o, s.side), dot(o, s.up));
	s.arc = u * t + 0.5 * a * t * t;

	float puff = sin(jet_phase[j].z - jet_pulse[j].y * t);      // a puff keeps the phase it left with
	float head = (t - jet_event[j].y) / max(0.22 * t_max, 0.01);
	float r = shape.z + shape.w * s.arc;
	r *= 1.0 + 0.25 * jet_pulse[j].x * puff;
	r *= 1.0 + jet_event[j].z * exp(-head * head);
	s.radius = max(r, 0.02);
	s.q = length(max(abs(s.off) - shape.xy * 0.8, vec2(0.0))) / s.radius;

	float dilute = (shape.x + shape.z) * (shape.y + shape.z) / max((shape.x + r) * (shape.y + r), 1e-4);
	float front = 1.0 - smoothstep(jet_event[j].y - 0.10, jet_event[j].y, t);
	s.sigma = jet_acc[j].w * pow(clamp(dilute, 0.0, 1.0), 0.6);
	s.sigma *= (1.0 - smoothstep(0.65, 1.0, t / t_max)) * front;
	// Widen the dense core envelope near the opening so eave and window jets read boldly from 25–45 m out
	s.sigma *= 1.0 + 0.55 * exp(-s.arc * 0.55);
	s.sigma *= mix(smoothstep(-0.12, 0.05, p.z), 1.0, jet_mix[j].z);
	s.sigma *= 1.0 - jet_pulse[j].x * (0.5 - 0.5 * puff);
	s.flame = jet_event[j].x;
	s.steam = 0.0;
	s.turb = 0.0;
	s.carried = 1.0;
	s.heat = 0.0;
	s.n_lo = 0.5;
	s.n_hi = 0.5;
	s.albedo = vec3(0.0);
	s.uvw = vec3(0.0);
	return s;
}

// What the fire was making when this smoke left: water on the fire turns the jet white from the opening outwards
void jet_history(inout JetPoint s, int j, float age) {
	s.albedo = jet_color[j].rgb;
	s.turb = jet_color[j].w;
	s.steam = jet_pulse[j].z;
	float weight = jet_mix[j].y;
	if (weight > 0.001) {
		float lag = max(history_lag, 1e-3);
		float f = age < lag ? age / lag : 1.0 + (age - lag) / max(history_dt, 1e-3);
		f = clamp(f, 0.0, float(HISTORY_SLOTS - 1) - 0.001);
		int i = int(f);
		float k = f - float(i);
		vec4 c;
		vec4 h;
		if (jet_mix[j].x > 0.5) {
			c = mix(history_rgba_attic[i], history_rgba_attic[i + 1], k);
			h = mix(history_params_attic[i], history_params_attic[i + 1], k);
		} else {
			c = mix(history_rgba[i], history_rgba[i + 1], k);
			h = mix(history_params[i], history_params[i + 1], k);
		}
		s.albedo = mix(s.albedo, mix(c.rgb, WOOD_ALBEDO, clamp(h.z, 0.0, 1.0)), weight);
		s.carried = mix(1.0, max(c.a, 0.35 * s.flame), weight);    // fire brings its own soot
		s.steam = mix(s.steam, h.x, weight);
		s.turb = mix(s.turb, h.y, weight);
		s.heat = h.w * weight;
	}
	s.steam = clamp(s.steam, 0.0, 1.0);
	s.turb = clamp(s.turb, 0.0, 1.0);
	s.albedo = mix(s.albedo, STEAM_ALBEDO, s.steam);
	s.sigma *= s.carried * mix(1.0, 0.45, s.steam);
}

// stride = ray step in metres. Folds finer than the ray can resolve fade out instead of turning into stipple
void jet_texture(inout JetPoint s, int j, float stride) {
	float scale = jet_lo[j].w;
	s.uvw = vec3(s.off * scale, s.arc * scale * jet_hi[j].w - jet_phase[j].x) + jet_intake[j].w;
	vec4 base = noise4(s.uvw);
	float ragged = mix(0.7, 2.1, s.turb);
	if (1.0 - s.q + (base.r * 0.62 - 0.11) * ragged < 0.0) {     // empty whatever the finer octave says
		s.sigma = 0.0;
		return;
	}
	// The curl field folds the finer octave over the coarse one: eddies, not blobs
	vec3 w = (base.gba * 2.0 - 1.0) * mix(0.05, 0.20, s.turb);
	s.n_lo = base.r;
	s.n_hi = noise4(s.uvw * 2.0 + w + vec3(0.0, jet_phase[j].y, 0.0)).r;   // integer scale: the phase wraps without a seam
	s.n_hi = mix(0.5, s.n_hi, clamp(1.9 - stride * scale * 6.0, 0.25, 1.0));
	float soft = s.n_lo * 0.65 + s.n_hi * 0.35;
	float folds = s.n_lo * 0.58 + billow(s.n_hi) * 0.42 - 0.02;
	float n = mix(soft, folds, 0.25 + s.turb * 0.55);
	float body = 1.0 - s.q + (n - 0.5) * ragged;
	s.sigma *= smoothstep(0.0, mix(0.50, 0.24, s.turb), body);
	// A little flame is a few pockets deep in the smoke, a lot of it is a fireball with soot between the lobes.
	// It burns where smoke and fresh air meet, so it runs along the folds
	float pockets = s.n_hi * 0.50 + s.n_lo * 0.50 + (1.0 - s.q) * 0.16;
	s.flame *= smoothstep(0.76 - 0.30 * s.flame, 0.94 - 0.24 * s.flame, pockets);
}

// Smoke at p. age = its age there, from jet_age()
JetPoint jet_sample(vec3 p, int j, vec3 acc, float age, float stride) {
	JetPoint s = jet_locate(p, j, acc, age);
	if (s.q > 1.55 || s.sigma < 0.01) {
		s.sigma = 0.0;
		return s;
	}
	jet_history(s, j, age);
	jet_texture(s, j, stride);
	return s;
}

// Density alone at a point close to one that is already known
float jet_density(vec3 p, int j, vec3 acc, float age, float stride, float turb, float thin) {
	JetPoint s = jet_locate(p, j, acc, age);
	if (s.q > 1.55) {
		return 0.0;
	}
	s.sigma *= thin;
	s.turb = turb;
	jet_texture(s, j, stride);
	return s.sigma;
}

// One Gauss-Newton step towards the age of the nearest point on the centreline
float jet_age_step(vec3 p, vec3 vel, vec3 acc, float t_max, float age) {
	vec3 v = vel + acc * age;
	vec3 c = (vel + 0.5 * acc * age) * age;
	return clamp(age + dot(p - c, v) / max(dot(v, v), 1e-3), 0.0, t_max);
}

void vertex() {
	v_id = clamp(int(INSTANCE_CUSTOM.x + 0.5), 0, 11);
	v_procedural = textureSize(noise_tex, 0).x < 8 ? 1.0 : 0.0;  // Godot's default white 3D texture is 4 texels wide
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float cy = cos(jet_origin[v_id].w);
	float sy = sin(jet_origin[v_id].w);
	vec3 acc = bend_accel(v_id, vec3(cy * wind_vec.x - sy * wind_vec.z, wind_vec.y, sy * wind_vec.x + cy * wind_vec.z));
	v_bound_a = bound_sphere(v_id, acc, 0.0, 0.2);
	v_bound_b = bound_sphere(v_id, acc, 0.2, 0.45);
	v_bound_c = bound_sphere(v_id, acc, 0.45, 0.72);
	v_bound_d = bound_sphere(v_id, acc, 0.72, 1.0);
}

void fragment() {
	int j = v_id;
	vec3 cam = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(v_world - cam);
	float depth = max(textureLod(depth_tex, SCREEN_UV, 0.0).r, 1e-6);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	depth = depth * 2.0 - 1.0;
#endif
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, depth, 1.0);
	float scene_len = length(sv.xyz / sv.w);

	float cy = cos(jet_origin[j].w);
	float sy = sin(jet_origin[j].w);
	vec3 ax = vec3(cy, 0.0, -sy);
	vec3 az = vec3(sy, 0.0, cy);
	vec3 rel = cam - jet_origin[j].xyz;
	vec3 o = vec3(dot(rel, ax), rel.y, dot(rel, az));
	vec3 d = vec3(dot(rd, ax), rd.y, dot(rd, az));
	vec3 sun = vec3(dot(sun_dir, ax), sun_dir.y, dot(sun_dir, az));
	vec3 acc = bend_accel(j, vec3(dot(wind_vec, ax), wind_vec.y, dot(wind_vec, az)));
	vec3 lo = jet_lo[j].xyz;
	vec3 hi = jet_hi[j].xyz;

	// Most of the box is empty air: march only where the plume can be
	vec2 reach = vec2(1e6, -1e6);
	reach = cover_sphere(reach, o, d, v_bound_a);
	reach = cover_sphere(reach, o, d, v_bound_b);
	reach = cover_sphere(reach, o, d, v_bound_c);
	reach = cover_sphere(reach, o, d, v_bound_d);
	vec4 intake = jet_intake[j];
	float sill = -jet_shape[j].y;                               // neutral plane of the opening
	if (intake.x > 0.01) {
		vec3 half_in = vec3(jet_shape[j].x + 0.35 * intake.z, 0.5 * intake.y, 0.5 * intake.z);
		reach = cover_sphere(reach, o, d, vec4(0.0, sill - half_in.y, half_in.z, length(half_in)));
	}
	vec2 span = box_hit(o, d, lo, hi);
	span.x = max(max(span.x, reach.x), 0.0);
	span.y = min(span.y, reach.y);
	span.y = min(span.y, scene_len);
	if (span.y <= span.x) {
		discard;
	}

	// Short rays and distant plumes need fewer steps: full count within 6 m, 55 % beyond 32 m
	float most = float(clamp(steps, 5, MAX_STEPS)) * mix(1.0, 0.55, smoothstep(6.0, 32.0, span.x));
	int count = int(clamp(ceil((span.y - span.x) / 0.22), 4.0, most));
	float jit = 0.45 + 0.10 * ign(FRAGCOORD.xy);
	float t = span.x;
	float mu = dot(rd, sun_dir);
	float ph = phase_dual(mu);
	float powder_mix = 0.5 - 0.35 * mu;                         // the powder effect fades when looking into the sun
	vec3 rgb = vec3(0.0);
	float trans = 1.0;

	// Per-jet constants for the cheap test that rejects empty steps
	vec3 vel = jet_vel[j].xyz;
	float t_max = max(jet_vel[j].w, 0.1);
	float speed = length(vel);
	float pull = arc_accel(acc);
	float grow = (1.0 + 0.25 * jet_pulse[j].x) * (1.0 + max(jet_event[j].z, 0.0)) * 1.55;
	float core = length(jet_shape[j].xy) * 0.8;

	float last = t;                                             // last place known to be clear
	bool outside = true;
	float flicker = 0.90 + 0.10 * sin(jet_phase[j].y * 75.398 + intake.w * 40.0);

	for (int i = 0; i < MAX_STEPS; i++) {
		if (i >= count || t >= span.y || trans < 0.03) {
			break;
		}
		// Steps saved in empty space are spent in the smoke, and the last step always reaches the end of the span
		float rest = (span.y - t) / float(count - i);
		if (!outside && i < count - 1) {
			rest *= 0.55;                                           // inside the smoke the first half metre decides the picture
		}
		float tp = t + rest * jit;
		vec3 p = o + d * tp;
		// Age of the nearest point on the centreline: a close first guess, then two Gauss-Newton steps
		float dist = length(p);
		float age = min(2.0 * dist / (speed + sqrt(speed * speed + 2.0 * pull * dist) + 1e-4), t_max);
		age = jet_age_step(p, vel, acc, t_max, age);
		age = jet_age_step(p, vel, acc, t_max, age);
		float gap = distance(p, vel * age + 0.5 * acc * age * age) - core;
		gap -= (jet_shape[j].z + jet_shape[j].w * (speed * age + 0.5 * pull * age * age)) * grow;

		// Air drawn in under the neutral plane: thin streaks that speed up towards the opening. Before a backdraft they
		// are broad, tan and heavy, because the building is swallowing its own smoke
		float wisp = 0.0;
		float tan_in = jet_mix[j].w;
		if (intake.x > 0.01 && p.z > 0.0 && p.z < intake.z && p.y < sill && p.y > sill - intake.y && abs(p.x) < jet_shape[j].x + 0.35 * p.z) {
			float near = 1.0 - p.z / intake.z;
			float squeeze = mix(0.55, 1.0, near);
			vec4 warp = noise4(vec3(p.x * 0.35, p.y * 0.35, p.z * 0.18 + jet_phase[j].w) + intake.w);
			vec3 st = vec3(p.x * 1.1, p.y * 1.5, 0.0) * squeeze + (warp.gba - 0.5) * 0.30;
			float n = noise4(vec3(st.xy, p.z * mix(0.35, 0.22, tan_in) + jet_phase[j].w) + intake.w).r;
			float edge = smoothstep(0.0, 0.14, sill - p.y) * smoothstep(0.0, 0.20, p.y - sill + intake.y);
			wisp = intake.x * mix(0.45, 3.4, tan_in) * smoothstep(0.52, 0.74, n) * edge * near * (2.0 - near);
		}

		if (gap > 0.0 && wisp <= 0.0) {
			last = t;
			t += max(rest, gap * 0.7);
			continue;
		}
		float seg = min(rest, span.y - t);
		JetPoint s = jet_sample(p, j, acc, age, seg);
		if (outside && wisp <= 0.0 && s.sigma > FACE) {
			// Find the face of the smoke between here and the last clear point, then read it just under the skin. A secant
			// on top of the bisection keeps the result smooth from pixel to pixel, so nothing is left to dither
			float a0 = last;
			float b0 = tp;
			float da = 0.0;
			float db = s.sigma;
			float thin = mix(1.0, 0.45, s.steam) * s.carried;
			for (int k = 0; k < 2; k++) {
				float m = 0.5 * (a0 + b0);
				vec3 pm = o + d * m;
				float dm = jet_density(pm, j, acc, jet_age_step(pm, vel, acc, t_max, age), seg, s.turb, thin);
				if (dm > FACE) {
					b0 = m;
					db = dm;
				} else {
					a0 = m;
					da = dm;
				}
			}
			t = max(mix(a0, b0, clamp((FACE - da) / max(db - da, 1e-3), 0.0, 1.0)), t - rest);
			seg = min(rest, span.y - t);
			tp = t + min(0.35 * seg, 0.22);
			p = o + d * tp;
			age = jet_age_step(p, vel, acc, t_max, age);
			s = jet_sample(p, j, acc, age, seg);
			outside = false;
		}
		if (s.sigma < 0.01 && wisp <= 0.0) {
			last = tp;
			t += seg;
			continue;
		}

		// Soft contact with the scene, and no hard face if the plume outgrows its box
		vec3 room_left = min(hi - p, vec3(p.xy - lo.xy, 1.0));
		float fade = smoothstep(0.0, 0.25, min(min(room_left.x, room_left.y), room_left.z));
		fade *= clamp((scene_len - t - seg * 0.5) / max(soft_m, 0.001), 0.0, 1.0);
		float clear = smoothstep(0.0, 0.80, p.y + jet_origin[j].y - ground_y);
		fade *= clear * clear * clear;                              // cubed: this smoke is opaque at a twentieth of its density
		s.sigma *= fade;
		wisp *= fade;

		// Beer-Lambert towards the sun: the analytic way out of the round plume, times the smoke two taps find along it
		vec3 sun_j = vec3(dot(sun, s.side), dot(sun, s.up), dot(sun, s.tangent));
		float s1 = s.n_lo;
		float s2 = s.n_lo;
		if (trans * s.sigma * seg * (1.0 - s.flame) > 0.05) {       // thin wisps and open flame show no relief
			s1 = noise4(s.uvw + sun_j * 0.055).r;
			s2 = noise4(s.uvw + sun_j * 0.15).r;
		}
		vec2 off_n = s.off / max(length(s.off), 0.05);
		float path = s.radius * clamp(0.9 - 0.9 * dot(off_n, sun_j.xy) * min(s.q, 1.0), 0.05, 1.8);
		float od = min(s.sigma, 6.0) * path * clamp(0.10 + (s1 * 0.6 + s2 * 0.4 - 0.30) * 1.5, 0.03, 1.2);
		// The second term stands in for multiple scattering, which only pale smoke has much of
		float many = mix(0.16, 0.50, smoothstep(0.05, 0.60, s.albedo.g));
		float beer = (1.0 - many) * exp(-od) + many * exp(-0.22 * od);
		float powder = 1.0 - 0.55 * exp(-2.0 * od);
		float sun_t = beer * mix(1.0, powder * 1.3, powder_mix);
		float crease = smoothstep(0.15, 0.75, billow(s.n_hi));
		float relief = clamp(1.0 + (s.n_lo - s1) * 4.0, 0.30, 1.8) * mix(0.62, 1.16, crease);
		float sky = mix(0.42, 1.0, clamp(s.q, 0.0, 1.0)) * (0.74 + 0.26 * off_n.y) * mix(0.60, 1.10, crease);

		vec3 lit = s.albedo * (ambient_rgb * sky + sun_rgb * sun_t * relief * ph);
		float pocket = (0.15 + 0.85 * s.n_lo * s.n_lo) * (1.25 - 0.5 * crease);    // glow shows through the thin folds
		pocket *= (1.15 - 0.45 * off_n.y) * flicker;                 // and from below, where the fire is
		lit += FIRE_TINT * pocket * jet_event[j].w * exp(-s.arc * 1.0);
		lit += FIRE_TINT * pocket * s.heat * 0.5 * exp(-s.arc * 0.40) * (1.0 - s.steam);
		lit += FIRE_TINT * pocket * jet_event[j].x * 0.30 * exp(-s.arc * 0.18);
		lit += fire_glow(cam + rd * tp, s.sigma) * 0.13 * s.n_lo;

		// Burning pockets, hottest in the core. What burns no longer hides the flame behind it
		float fire = clamp(s.flame, 0.0, 1.0);
		float soot = s.sigma * (1.0 - 0.85 * fire);
		float sig_f = fire * clamp(s.sigma, 0.0, 9.0);
		vec3 hot = black_body(clamp(0.06 + 0.66 * fire * (1.0 - 0.45 * s.q) + (s.n_lo * 0.5 + s.n_hi * 0.5 - 0.5) * 1.15, 0.0, 1.06), flame_energy);
		float sig = soot + sig_f + wisp;
		vec3 air = mix(vec3(0.5), vec3(0.44, 0.35, 0.18), tan_in) * (ambient_rgb + sun_rgb * 0.5);
		vec3 src = (lit * soot + hot * sig_f + air * wisp) / max(sig, 1e-4);
		float a = 1.0 - exp(-sig * seg);
		rgb += src * a * trans;
		trans *= 1.0 - a;
		t += seg;
	}

	float alpha = 1.0 - trans;
	if (alpha < 0.002) {
		discard;
	}
	float hz = 1.0 - exp(-span.x * haze_density);
	ALBEDO = mix(rgb / alpha, haze_rgb, hz);
	ALPHA = clamp(alpha * layer_transmittance(cam, cam + rd * span.x), 0.0, 1.0);
}
