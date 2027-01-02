shader_type spatial;
render_mode blend_mix, unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled;

// V15S INTERIOR SMOKE LAYER: one compartment (room or attic) as a ray-marched oriented box
//
// Mesh: unit BoxMesh scaled to room_half * 2. room_from_world maps the world to the box centre (rotation + translation only).
// Heights are metres ABOVE THE COMPARTMENT FLOOR, as in the physics telemetry: 1.65 m standing room, 1.08 m crawl
// space, 0.35 m in a starved room about to backdraft. Thin haze starts at the lower of the two planes, thick smoke at
// the higher one; send the same value twice for a single sharp edge.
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
uniform float temp_upper_c = 20.0;          // ceiling glow from 450 C, flame tongues from 500 C, full rollover at 620 C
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

vec3 black_body(float heat) {
	vec3 c = mix(vec3(0.26, 0.012, 0.0), vec3(1.38, 0.16, 0.008), smoothstep(0.0, 0.28, heat));
	c = mix(c, vec3(2.15, 0.60, 0.045), smoothstep(0.22, 0.56, heat));
	c = mix(c, vec3(2.90, 1.38, 0.28), smoothstep(0.52, 0.84, heat));
	return mix(c, vec3(3.65, 2.48, 1.12), smoothstep(0.82, 1.12, heat));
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

	// Only march the part of the ray that can hold smoke
	float lowest = haze_below > 0.002 ? -room_half.y : max(thin_y - 0.45, -room_half.y);
	vec2 span = box_hit(o, d, vec3(-room_half.x, lowest, -room_half.z), room_half);
	span.x = max(span.x, 0.0);
	span.y = min(span.y, scene_len);
	if (span.y <= span.x) {
		discard;
	}

	int count = clamp(steps, 1, MAX_STEPS);
	float len = span.y - span.x;
	float jit = 0.25 + 0.5 * ign(FRAGCOORD.xy);
	float glow_t = smoothstep(420.0, 600.0, temp_upper_c) * rollover_gain * (1.0 - steam_fraction);
	float flame_t = smoothstep(480.0, 600.0, temp_upper_c) * rollover_gain * (1.0 - steam_fraction);
	// When the neutral plane sinks to the floor, smoke banks solidly down to 0.0 m
	float floor_bank = 1.0 - smoothstep(0.02, 0.45, neutral_plane_y);
	vec3 alb = mix(mix(smoke_rgb, WOOD_ALBEDO, wood_smoke_ratio), STEAM_ALBEDO, steam_fraction);
	float wave = mix(0.30, 0.62, turbulence);
	vec3 rgb = vec3(0.0);
	float trans = 1.0;

	for (int i = 0; i < MAX_STEPS; i++) {
		if (i >= count || trans < 0.015) {
			break;
		}
		// Short steps near the eye, where dense smoke decides the picture
		float f0 = float(i) / float(count);
		float f1 = float(i + 1) / float(count);
		float t0 = len * f0 * mix(f0, 1.0, 0.35);
		float t1 = len * f1 * mix(f1, 1.0, 0.35);
		float seg = t1 - t0;
		float tp = span.x + mix(t0, t1, jit);
		vec3 p = o + d * tp;

		vec3 uvw = p * vec3(0.31, 0.62, 0.31) + flow_phase;
		vec4 n4 = noise4(uvw);
		vec3 w = (n4.gba * 2.0 - 1.0) * turbulence * 0.10;
		float n = noise4(uvw + w).r;
		float n2 = noise4(uvw * 3.0 + w * 1.7).r;
		float mixn = n * 0.68 + n2 * 0.32;

		float y = p.y + (n - 0.5) * wave - vent_lift(p.xz, inlet) - vent_lift(p.xz, roof_vent);
		float thick = smoothstep(thick_y - 0.16, thick_y + 0.22, y);
		float thin = smoothstep(thin_y - 0.16, thin_y + 0.22, y);
		// Bank solidly down to the floor when the plane is at ground level (starved / vent-limited room)
		thick = max(thick, floor_bank);
		thin = max(thin, floor_bank);
		float layer = mix(thin * 0.15, 1.0, thick);
		float sig = layer_density * layer * (0.35 + 1.3 * mixn) * mix(1.0, 0.55, steam_fraction) + haze_below;
		sig *= clamp((scene_len - span.x - 0.5 * (t0 + t1)) / max(soft_m, 0.001), 0.0, 1.0);

		// Rollover: fire tongues running along the ceiling inside the smoke
		float below_ceiling = room_half.y - p.y;
		float sig_f = 0.0;
		float ember = 0.0;
		vec3 hot = vec3(0.0);
		if (flame_t > 0.001 && below_ceiling < 1.15) {
			float r1 = noise4(vec3(p.x * 0.28 - roll_phase, p.y * 0.9, p.z * 0.28) + w).r;
			float tongue = smoothstep(0.50, 0.72, r1 * 0.62 + n2 * 0.38 + 0.16 * flame_t);
			tongue *= (1.0 - smoothstep(0.20, 1.10, below_ceiling)) * flame_t;
			sig_f = tongue * 2.6;
			ember = smoothstep(0.38, 0.68, r1) * flame_t;       // firelight that soaks down through the layer
			hot = black_body(clamp(0.25 + 0.75 * tongue + (n2 - 0.5) * 0.6, 0.0, 1.1)) * flame_energy;
		}

		vec3 lit = alb * ambient_rgb * 0.16;
		lit += fire_glow(cam + rd * tp, sig) * mix(0.055, 0.12, steam_fraction) * (0.35 + 1.25 * n * n);
		// Warm HDR ceiling rollover glow kicks in hard at >= 600 C for that flashover belly-glow
		lit += FIRE_TINT * layer * exp(-below_ceiling * 1.1) * (glow_t * 0.22 * (0.4 + n) + ember * 0.48);
		lit += FIRE_TINT * glow_t * flame_energy * 0.045 * layer * exp(-below_ceiling * 1.6);

		float total = sig + sig_f;
		float a = 1.0 - exp(-total * seg);
		rgb += (lit * sig + hot * sig_f) / max(total, 1e-4) * a * trans;
		trans *= 1.0 - a;
	}

	float alpha = 1.0 - trans;
	if (alpha < 0.002) {
		discard;
	}
	ALBEDO = rgb / alpha;
	ALPHA = clamp(alpha, 0.0, 1.0);
}
