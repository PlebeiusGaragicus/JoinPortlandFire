shader_type spatial;
render_mode blend_mix, unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled;

// V18 INTERIOR SMOKE LAYER: one compartment (room or attic) as a ray-marched oriented box
//
// Mesh: unit BoxMesh scaled to room_half * 2. room_from_world maps the world to the box centre (rotation + translation only).
// Heights are metres ABOVE THE COMPARTMENT FLOOR, as in the physics telemetry: 1.65 m standing room, 1.08 m crawl
// space, 0.35 m in a starved room about to backdraft. Thin haze starts at the lower of the two planes, thick smoke at
// the higher one; send the same value twice for a single sharp edge.
// Every step is spent inside the layer: the clear air under it only holds thin haze and is solved in one go. That is what
// keeps the underside of the smoke crisp over a crouching firefighter.
// The march is clipped to the box and to scene depth, so no smoke leaves the walls and furniture stands in it properly.
// The CPU integrates the phases (wrapped 0..1 per axis). Output is straight alpha: never use blend_premul_alpha here.

const int MAX_STEPS = 16;

uniform sampler3D noise_tex : filter_linear, repeat_enable, hint_default_white; // RGBA8: R = FBM density, GBA = curl * 0.5 + 0.5. Unset = procedural
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;

uniform mat4 room_from_world = mat4(1.0);
uniform vec3 room_half = vec3(1.0);
uniform float neutral_plane_y = 1.65;       // m above the floor
uniform float layer_interface_y = 1.65;     // m above the floor
uniform float layer_density = 0.0;          // extinction inside the layer, 1/m
uniform float haze_below = 0.0;             // extinction under the layer, 1/m; keep at or below 0.06 for a clear crawl space
uniform vec3 smoke_rgb = vec3(0.05);        // linear albedo
uniform float wood_smoke_ratio : hint_range(0.0, 1.0) = 0.0;
uniform float steam_fraction : hint_range(0.0, 1.0) = 0.0;
uniform float turbulence : hint_range(0.0, 1.0) = 0.5;
uniform float temp_upper_c = 20.0;          // ceiling glow from 420 C, fingers of flame from 450 C, full rollover at 600 C
uniform float rollover_gain = 1.0;
uniform vec3 flow_phase = vec3(0.0);        // drift in noise tiles, each axis wrapped 0..1
uniform float roll_phase = 0.0;             // rollover travel along +X, wrapped 0..1
uniform vec4 inlet = vec4(0.0);             // room-local x, z of an open door or window, radius m, lift m
uniform vec4 roof_vent = vec4(0.0);         // room-local x, z of the roof cut, radius m, lift m
uniform int steps : hint_range(6, 16) = 14;
uniform float soft_m = 0.10;

uniform vec3 ambient_rgb = vec3(0.4);
uniform float flame_energy = 1.2;
uniform vec4 glow_a = vec4(0.0);            // xyz world, w strength
uniform vec4 glow_b = vec4(0.0);
uniform float glow_gain = 1.0;

varying vec3 v_world;
varying flat float v_procedural;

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

// Fresh air under an opening, or the pull of a roof cut, raises the smoke locally
float vent_lift(vec2 xz, vec4 vent) {
	vec2 d = xz - vent.xy;
	return vent.w * exp(-dot(d, d) / max(vent.z * vent.z, 0.01));
}

void vertex() {
	v_procedural = textureSize(noise_tex, 0).x < 8 ? 1.0 : 0.0;  // Godot's default white 3D texture is 4 texels wide
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec3 cam = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(v_world - cam);
	float depth = max(textureLod(depth_tex, SCREEN_UV, 0.0).r, 1e-6);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	depth = depth * 2.0 - 1.0;
#endif
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, depth, 1.0);
	float scene_len = length(sv.xyz / sv.w);

	vec3 o = (room_from_world * vec4(cam, 1.0)).xyz;
	vec3 d = mat3(room_from_world) * rd;
	float thin_y = min(neutral_plane_y, layer_interface_y) - room_half.y;
	float thick_y = max(neutral_plane_y, layer_interface_y) - room_half.y;

	float wave = mix(0.16, 0.44, turbulence);
	// The whole room holds haze; only what is above the lowest fold of the layer is marched
	float lowest = max(thin_y - 0.10 - 0.5 * wave, -room_half.y);
	vec2 room = box_hit(o, d, -room_half, room_half);
	room.x = max(room.x, 0.0);
	room.y = min(room.y, scene_len);
	if (room.y <= room.x) {
		discard;
	}
	vec2 span = box_hit(o, d, vec3(-room_half.x, lowest, -room_half.z), room_half);
	span.x = clamp(span.x, room.x, room.y);
	span.y = clamp(span.y, span.x, room.y);

	float dry = 1.0 - steam_fraction;
	float glow_t = smoothstep(420.0, 600.0, temp_upper_c) * rollover_gain * dry;
	float flame_t = clamp(smoothstep(440.0, 600.0, temp_upper_c) * rollover_gain, 0.0, 1.0) * dry;
	// When the neutral plane sinks to the floor, smoke banks solidly down to 0.0 m
	float floor_bank = 1.0 - smoothstep(0.02, 0.45, neutral_plane_y);
	vec3 alb = mix(mix(smoke_rgb, WOOD_ALBEDO, wood_smoke_ratio), STEAM_ALBEDO, steam_fraction);
	float deep = max(room_half.y - thick_y, 0.35);              // depth of the thick layer

	// Haze between the eye and the layer
	vec3 haze_lit = alb * ambient_rgb * 0.16 + fire_glow(cam + rd * mix(room.x, span.x, 0.6), haze_below) * 0.05;
	float trans = exp(-haze_below * (span.x - room.x));
	vec3 rgb = haze_lit * (1.0 - trans);

	int count = clamp(steps, 1, MAX_STEPS);
	float len = span.y - span.x;
	float jit = 0.38 + 0.24 * ign(FRAGCOORD.xy);

	for (int i = 0; i < MAX_STEPS; i++) {
		if (i >= count || trans < 0.02 || len < 0.001) {
			break;
		}
		// Short steps near the eye, where dense smoke decides the picture
		float f0 = float(i) / float(count);
		float f1 = float(i + 1) / float(count);
		float t0 = len * f0 * mix(f0, 1.0, 0.25);
		float t1 = len * f1 * mix(f1, 1.0, 0.25);
		float seg = t1 - t0;
		float tp = span.x + mix(t0, t1, jit);
		vec3 p = o + d * tp;

		vec3 uvw = p * vec3(0.31, 0.62, 0.31) + flow_phase;
		vec4 n4 = noise4(uvw);
		vec3 w = (n4.gba * 2.0 - 1.0) * (0.03 + 0.13 * turbulence);
		float n = n4.r;
		float n2 = noise4(uvw * 3.0 + w * 2.2).r;
		n2 = mix(0.5, n2, clamp(1.55 - seg * 1.3, 0.25, 1.0));      // a long step cannot resolve the small folds
		float folds = billow(n2);
		float body = n * 0.55 + mix(n2, folds, 0.35 + 0.5 * turbulence) * 0.45;

		// The underside hangs in rolls: sharp where it meets clear air, and never a flat sheet
		float y = p.y + (body - 0.5) * wave - vent_lift(p.xz, inlet) - vent_lift(p.xz, roof_vent);
		float thick = max(smoothstep(thick_y - 0.05, thick_y + 0.11, y), floor_bank);
		float thin = max(smoothstep(thin_y - 0.06, thin_y + 0.12, y), floor_bank);
		float layer = mix(thin * 0.15, 1.0, thick);
		float sig = layer_density * layer * (0.25 + 1.5 * body) * mix(1.0, 0.55, steam_fraction) + haze_below;

		// Rollover: fingers of flame run along the ceiling and dip through the layer to its underside, where the air is.
		// What they burn is soot, so they clear their own way through the smoke
		float below_ceiling = room_half.y - p.y;
		float sig_f = 0.0;
		float ember = 0.0;
		vec3 hot = vec3(0.0);
		if (flame_t > 0.01 && thin > 0.01) {
			float r1 = noise4(vec3(p.x * 0.24 - roll_phase, p.y * 0.45, p.z * 0.54) + w * 1.4).r;
			float lick = r1 * 0.68 + n2 * 0.32 + (folds - 0.6) * 0.10;
			float dip = below_ceiling / deep - (r1 - 0.45) * 1.1;
			float tongue = smoothstep(0.70 - 0.15 * flame_t, 0.86 - 0.15 * flame_t, lick);
			tongue *= (1.0 - smoothstep(0.75, 1.10, dip)) * smoothstep(0.0, 0.25, flame_t);
			ember = smoothstep(0.42, 0.66, r1) * flame_t;           // firelight that soaks down through the layer
			sig *= 1.0 - 0.90 * tongue;
			sig_f = tongue * 7.0;
			hot = black_body(clamp(0.08 + 0.36 * tongue + (lick - 0.60) * 1.6, 0.0, 1.0), flame_energy);
		}
		float soft = clamp((scene_len - span.x - 0.5 * (t0 + t1)) / max(soft_m, 0.001), 0.0, 1.0);
		sig *= soft;
		sig_f *= soft;

		vec3 lit = alb * ambient_rgb * 0.16 * (0.55 + 0.75 * folds);
		lit += fire_glow(cam + rd * tp, sig) * mix(0.036, 0.11, steam_fraction) * (0.20 + 1.35 * n * folds);
		// Warm light from the burning ceiling fills the folds of the belly
		lit += FIRE_TINT * layer * (0.30 + 0.90 * folds) * (glow_t * 0.045 * exp(-below_ceiling * 0.8)
			+ ember * flame_energy * 0.055 * exp(-below_ceiling * 0.6));

		float total = sig + sig_f;
		float a = 1.0 - exp(-total * seg);
		rgb += (lit * sig + hot * sig_f) / max(total, 1e-4) * a * trans;
		trans *= 1.0 - a;
	}
	// And the haze behind it
	float back = exp(-haze_below * (room.y - span.y));
	rgb += haze_lit * trans * (1.0 - back);
	trans *= back;

	float alpha = 1.0 - trans;
	if (alpha < 0.002) {
		discard;
	}
	ALBEDO = rgb / alpha;
	ALPHA = clamp(alpha, 0.0, 1.0);
}
