shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;

// V10 VOLUMETRIC FIRE, CARBON SMOKE & STEAM (Godot 4.8 Forward+ Metal)
//   mode  0 = licking flames (black-body ramp, hot core)   1 = turbulent carbon smoke   2 = white steam / water mist
//   shape 0 = upright flame card    1 = CPU-placed puff    2 = stateless plume puff (drawn oldest first)
//         3 = ray-marched room volume (ceiling smoke layer you can duck under)
// All FBM comes from one tileable 3D noise texture, so a puff costs 3 taps and the room volume one tap per step.
// Premultiplied output: flames add light while still covering a bright daytime background, smoke only covers.
// Everything is fed by fire_propagation_engine.gd; distance haze is applied here because fog is disabled.

uniform int mode : hint_range(0, 2) = 0;
uniform int shape : hint_range(0, 3) = 0;
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;

uniform float clock = 0.0;                  // simulation seconds
uniform vec3 wind = vec3(0.0);              // m/s, world space, blowing towards
uniform vec3 sun_dir = vec3(0.3, 0.8, 0.5); // towards the sun
uniform vec3 sun_rgb = vec3(1.0);           // linear radiance, already scaled by energy
uniform vec3 ambient_rgb = vec3(0.4);
uniform vec3 haze_rgb = vec3(0.6);
uniform float haze_density = 0.00004;
uniform float energy = 4.0;
uniform float soft_m = 0.5;                 // depth fade distance
uniform vec3 smoke_rgb = vec3(0.05);        // linear albedo of the soot

// Fire light picked up by smoke and steam: xyz position, w strength
uniform vec4 glow_a = vec4(0.0);
uniform vec4 glow_b = vec4(0.0);
uniform float glow_gain = 1.0;

// shape 2
uniform int slots = 64;
uniform float life = 40.0;
uniform vec3 rise = vec3(2.6, 30.0, 9.0);   // steady m/s, buoyant burst m, burst time constant s
uniform vec3 puff_size = vec3(2.2, 20.0, 0.8); // start radius, end radius, growth exponent
uniform float eject_m = 0.0;                // how far the puff is thrown along the source's outward axis
uniform float opacity = 0.9;
uniform float history[32];                  // emission strength at evenly spaced past times, newest first
uniform bool use_history = false;

// V15S reading smoke (modes 1 and 2, shapes 1 and 2). The defaults reproduce the look from before these existed
uniform bool use_vvdc_history = false;      // shape 2: each puff keeps the colour it left the building with
uniform vec4 history_rgba[32];              // spaced like history[]: linear albedo rgb, a = density multiplier
uniform vec4 history_params[32];            // x steam_fraction, y turbulence, z wood_smoke_ratio, w unused
uniform float steam_fraction : hint_range(0.0, 1.0) = 0.0;   // these three apply when use_vvdc_history is off
uniform float wood_smoke_ratio : hint_range(0.0, 1.0) = 0.0;
uniform float turbulence : hint_range(0.0, 1.0) = 0.0;
uniform float pulse_amp : hint_range(0.0, 1.0) = 0.0;
uniform float pulse_phase = 0.0;            // rad, integrated on the CPU
uniform float pulse_rate = 0.0;             // rad/s

// shape 3, also used to dim flames standing in the smoke layer
uniform mat4 room_from_world = mat4(1.0);
uniform vec3 room_half = vec3(1.0);
uniform float layer_bottom = 1.0;           // room-local y of the smoke interface
uniform float layer_density = 0.0;          // extinction per metre inside the layer
uniform float haze_below = 0.0;

varying flat vec4 v_data;    // seed, strength, age 0..1, full-screen flag
varying vec3 v_world;
varying vec2 v_size;         // card size in metres
varying flat vec3 v_light;   // xy = sun direction on the card, z = towards the viewer
varying flat vec4 v_smoke;   // rgb = linear albedo, a = steam fraction
varying flat float v_turb;

const vec3 STEAM_ALBEDO = vec3(0.86, 0.89, 0.92);
const vec3 WOOD_ALBEDO = vec3(0.305, 0.171, 0.076);

float hash11(float p) {
	p = fract(p * 0.1031);
	p *= p + 33.33;
	return fract(p * (p + p));
}

float vol(vec3 p) {
	return textureLod(noise_vol, p, 0.0).r;
}

vec3 black_body(float heat) {
	// True HDR Backdraft fire ramp: deep crimson edge -> incandescent orange -> molten gold -> white-hot core
	vec3 c = mix(vec3(0.26, 0.012, 0.0), vec3(1.38, 0.16, 0.008), smoothstep(0.0, 0.28, heat));
	c = mix(c, vec3(2.15, 0.60, 0.045), smoothstep(0.22, 0.56, heat));
	c = mix(c, vec3(2.90, 1.38, 0.28),  smoothstep(0.52, 0.84, heat));
	return mix(c, vec3(3.65, 2.48, 1.12), smoothstep(0.82, 1.12, heat));
}

vec3 fire_glow(vec3 p) {
	vec3 da = p - glow_a.xyz;
	vec3 db = p - glow_b.xyz;
	float g = glow_a.w / (1.0 + dot(da, da) * 0.28) + glow_b.w / (1.0 + dot(db, db) * 0.10);
	return vec3(1.0, 0.30, 0.045) * g * glow_gain;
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

float layer_transmittance(vec3 cam, vec3 p) {
	if (layer_density < 0.01) {
		return 1.0;
	}
	vec3 o = (room_from_world * vec4(cam, 1.0)).xyz;
	vec3 d = (room_from_world * vec4(p, 1.0)).xyz - o;
	float len = max(length(d), 1e-3);
	vec2 t = box_hit(o, d / len, vec3(-room_half.x, layer_bottom, -room_half.z), room_half);
	float inside = max(min(t.y, len) - max(t.x, 0.0), 0.0);
	return exp(-inside * layer_density * 0.20);
}

void vertex() {
	v_data = vec4(0.0);
	v_light = vec3(0.0, 1.0, 0.0);
	v_smoke = vec4(mix(smoke_rgb, WOOD_ALBEDO, wood_smoke_ratio), steam_fraction);
	v_turb = turbulence;
	vec3 origin = MODEL_MATRIX[3].xyz;
	vec3 cam = CAMERA_POSITION_WORLD;

	if (shape == 0) {
		float w = length(MODEL_MATRIX[0].xyz);
		float h = length(MODEL_MATRIX[1].xyz);
		vec3 to_cam = cam - origin;
		vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), to_cam + vec3(1e-4, 0.0, 0.0)));
		float up = VERTEX.y;
		vec3 lean = vec3(INSTANCE_CUSTOM.z, 0.0, INSTANCE_CUSTOM.w) * pow(max(up, 0.0), 0.75);
		lean += wind * 0.10 * up * up * h;
		v_world = origin + right * VERTEX.x * w + vec3(0.0, up * h, 0.0) + lean;
		v_size = vec2(w, h);
		v_data = vec4(INSTANCE_CUSTOM.x, INSTANCE_CUSTOM.y, 0.0, 0.0);
		// Use 3D distance so overhead attic flames directly above a pulled ceiling NEVER disappear!
		if (length(to_cam) < 0.75) {
			v_world = origin;
		}
		POSITION = PROJECTION_MATRIX * VIEW_MATRIX * vec4(v_world, 1.0);
	} else if (shape == 3) {
		vec3 lc = abs((room_from_world * vec4(cam, 1.0)).xyz);
		if (all(lessThan(lc, room_half + 0.35))) {
			// Camera in the room: one face becomes a full-screen quad at the near plane, the rest collapse
			v_data.w = 1.0;
			POSITION = NORMAL.z > 0.5 ? vec4(sign(VERTEX.xy), 1.0, 1.0) : vec4(0.0, 0.0, 1.0, 1.0);
		} else {
			v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
			POSITION = PROJECTION_MATRIX * VIEW_MATRIX * vec4(v_world, 1.0);
		}
	} else {
		float radius;
		float seed;
		float strength;
		float age01;
		vec3 centre = origin;
		if (shape == 1) {
			radius = length(MODEL_MATRIX[1].xyz);
			seed = INSTANCE_CUSTOM.x;
			age01 = INSTANCE_CUSTOM.y;
			strength = INSTANCE_CUSTOM.z;
		} else {
			// Slot n always holds the n-th oldest puff, so the far end is drawn first and nothing is re-sorted
			float gap = life / float(slots);
			float ticks = clock / gap + INSTANCE_CUSTOM.y;
			float older = float(slots - 1) - INSTANCE_CUSTOM.x;
			float age = (older + fract(ticks)) * gap;
			age01 = age / life;
			seed = hash11(mod(floor(ticks) - older, 977.0) + INSTANCE_CUSTOM.y * 61.0) * 40.0;
			strength = INSTANCE_CUSTOM.z;
			if (use_history) {
				float f = clamp(age01, 0.0, 1.0) * 30.99;
				int i = int(f);
				strength *= mix(history[i], history[i + 1], fract(f));
			}
			if (use_vvdc_history) {
				float f = clamp(age01, 0.0, 1.0) * 30.99;
				int i = int(f);
				vec4 c = mix(history_rgba[i], history_rgba[i + 1], fract(f));
				vec4 h = mix(history_params[i], history_params[i + 1], fract(f));
				v_smoke = vec4(mix(c.rgb, WOOD_ALBEDO, clamp(h.z, 0.0, 1.0)), clamp(h.x, 0.0, 1.0));
				v_turb = clamp(h.y, 0.0, 1.0);
				strength *= c.a;
			}
			// Puffs keep the pulse they left with; the plume smooths it out as it climbs
			float puff = sin(pulse_phase - pulse_rate * age) * pulse_amp * exp(-age / 6.0);
			strength *= 1.0 - 0.5 * (pulse_amp * exp(-age / 6.0) - puff);
			float burst = 1.0 - exp(-age / rise.z);
			centre += normalize(MODEL_MATRIX[0].xyz) * eject_m * (1.0 - exp(-age * 1.6));
			centre.y += (rise.x * age + rise.y * burst) * mix(0.72, 1.0, clamp(strength, 0.0, 1.0));
			centre += wind * age * (1.0 - 0.45 * exp(-age / 7.0));
			radius = mix(puff_size.x, puff_size.y, pow(age01, puff_size.z)) * INSTANCE_CUSTOM.w;
			radius *= 0.80 + 0.45 * hash11(seed * 3.7);
			radius *= 1.0 + 0.22 * puff;
			float sway = radius * 0.55;
			centre += vec3(sin(seed * 5.1 + age * 0.23), 0.35 * sin(seed * 9.7), cos(seed * 7.3 + age * 0.19)) * sway;
			strength *= smoothstep(0.0, 0.035, age01) * (1.0 - smoothstep(0.52, 1.0, age01)) * opacity;
		}
		float a = seed * 2.4 + (hash11(seed + 3.0) - 0.5) * age01 * 2.2;
		vec2 c = vec2(cos(a), sin(a));
		vec2 q = vec2(c.x * VERTEX.x - c.y * VERTEX.y, c.y * VERTEX.x + c.x * VERTEX.y) * 2.0 * radius;
		vec3 vc = (VIEW_MATRIX * vec4(centre, 1.0)).xyz;
		if (strength < 0.004) {
			q = vec2(0.0);
		}
		// Pull the card forward a little so it does not slice the wall its source sits on
		vec3 vp = vc + vec3(q, 0.0);
		vec3 sun_v = mat3(VIEW_MATRIX) * sun_dir;
		v_light = vec3(c.x * sun_v.x + c.y * sun_v.y, -c.y * sun_v.x + c.x * sun_v.y, sun_v.z);
		v_world = (INV_VIEW_MATRIX * vec4(vp, 1.0)).xyz;
		v_size = vec2(radius * 2.0);
		v_data = vec4(seed, strength, age01, 0.0);
		POSITION = PROJECTION_MATRIX * vec4(vp, 1.0);
	}
}

void fragment() {
	float depth = textureLod(depth_tex, SCREEN_UV, 0.0).r;
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, max(depth, 1e-6), 1.0);
	vec3 scene_v = sv.xyz / sv.w;
	vec3 cam = CAMERA_POSITION_WORLD;
	vec3 rgb = vec3(0.0);
	float alpha = 0.0;
	float seed = v_data.x;
	float strength = v_data.y;

	if (shape == 3) {
		if (v_data.w < 0.5 && !FRONT_FACING) {
			discard;
		}
		vec3 scene_w = (INV_VIEW_MATRIX * vec4(scene_v, 1.0)).xyz;
		vec3 o = (room_from_world * vec4(cam, 1.0)).xyz;
		vec3 d = (room_from_world * vec4(scene_w, 1.0)).xyz - o;
		float scene_len = length(d);
		d /= max(scene_len, 1e-4);
		// Only march the part of the ray that can hold smoke
		float lowest = haze_below > 0.002 ? -room_half.y : layer_bottom - 0.45;
		vec2 t = box_hit(o, d, vec3(-room_half.x, lowest, -room_half.z), room_half);
		t.x = max(t.x, 0.0);
		t.y = min(t.y, scene_len);
		if (t.y <= t.x) {
			discard;
		}
		const int STEPS = 9;
		float dt = (t.y - t.x) / float(STEPS);
		float jitter = fract(52.9829189 * fract(dot(FRAGCOORD.xy, vec2(0.06711056, 0.00583715))));
		mat3 to_world = transpose(mat3(room_from_world));
		float trans = 1.0;
		for (int i = 0; i < STEPS; i++) {
			vec3 p = o + d * (t.x + (float(i) + 0.38 + 0.24 * jitter) * dt);
			float n = vol(p * vec3(0.31, 0.62, 0.31) + vec3(clock * 0.045, -clock * 0.075, clock * 0.03));
			float y = p.y + (n - 0.5) * 0.85;
			float den = layer_density * smoothstep(layer_bottom - 0.22, layer_bottom + 0.30, y) * (0.45 + 1.1 * n) + haze_below;
			float a = 1.0 - exp(-den * dt);
			vec3 pw = cam + to_world * (p - o);
			vec3 lit = smoke_rgb * ambient_rgb * 0.16 + fire_glow(pw) * 0.055 * (0.45 + 1.05 * n);
			rgb += lit * a * trans;
			trans *= 1.0 - a;
			if (trans < 0.02) {
				break;
			}
		}
		alpha = 1.0 - trans;
	} else {
		vec3 vp = (VIEW_MATRIX * vec4(v_world, 1.0)).xyz;
		float near_soft = soft_m * (shape == 0 ? 1.0 : clamp(v_size.x * 0.25, 0.4, 3.0));
		float fade = clamp((vp.z - scene_v.z) / near_soft, 0.0, 1.0);
		fade *= smoothstep(0.25, mode == 0 ? 0.9 : 1.6, -vp.z);
		if (fade <= 0.0 || strength <= 0.003) {
			discard;
		}

		if (mode == 0) {
			float h = 1.0 - UV.y;
			bool floating = strength > 1.5;
			strength = floating ? strength - 2.0 : strength;
			float x = UV.x * 2.0 - 1.0;
			vec3 p = vec3(UV.x * v_size.x * 0.34 + seed, h * v_size.y * 0.21, seed * 0.37 + clock * 0.11);
			float n1 = vol(p - vec3(0.0, clock * 0.62, 0.0));
			x += (n1 - 0.5) * (0.35 + 1.55 * h);
			float n2 = vol(p * vec3(2.3, 1.9, 2.0) + vec3((n1 - 0.5) * 0.25, -clock * 1.55, 0.0));
			float n3 = vol(p * vec3(5.1, 3.9, 3.0) - vec3(0.0, clock * 3.1, 0.0));
			float n = n1 * 0.40 + n2 * 0.38 + n3 * 0.22;
			float width = mix(0.92, 0.20, pow(h, 0.85)) * smoothstep(-0.03, 0.10, h);
			float body = 1.0 - abs(x) / max(width, 0.02);
			// Noise eats the card from the tip down; a weak fire only keeps short tongues
			float heat = body * 0.95 + (n - 0.5) * 2.7 - h * (1.35 - 0.60 * strength) + 0.30 * strength;
			heat *= smoothstep(0.0, 0.07, UV.x) * smoothstep(1.0, 0.93, UV.x) * smoothstep(0.0, 0.10, UV.y);
			float cover = smoothstep(0.03, 0.34, heat);
			if (floating) {
				cover *= smoothstep(0.02, 0.50, h + (n1 - 0.5) * 0.9);
			}
			float trans = layer_transmittance(cam, v_world);
			rgb = black_body(clamp(heat, 0.0, 1.2)) * cover * energy * (0.40 + 0.60 * strength) * fade * trans;
			alpha = cover * fade * trans * 0.94;
		} else {
			vec2 q = UV * 2.0 - 1.0;
			q.y = -q.y;
			float r = length(q);
			if (r > 1.0) {
				discard;
			}
			float boil = clock * (mode == 1 ? 0.035 : 0.09);
			vec3 p = vec3(q * 0.30 + seed, seed * 0.61 + boil);
			float n1 = vol(p);
			float n2 = vol(p * 2.7 + vec3(0.0, -boil * 0.8, 0.0));
			float n = n1 * 0.62 + n2 * 0.38;
			float turb = mode == 1 ? v_turb : 0.0;
			if (turb > 0.01) {
				// Boiling: hard cauliflower folds. Only the amount follows turbulence, so the noise never jumps
				float n3 = vol(p * 5.3 + vec3((n1 - 0.5) * 0.3, -boil * 1.7, 0.0));
				n = mix(n, n * 0.62 + (1.0 - abs(2.0 * n3 - 1.0)) * 0.38, turb * 0.7);
			}
			// Same noise a step towards the sun: lit crowns, dark folds
			float ns = vol(p + vec3(v_light.xy * 0.085, 0.0)) * 0.62 + n2 * 0.38;
			float relief = clamp((n - ns) * (3.2 + 1.4 * turb), -0.5, 0.5);
			float ball = sqrt(max(1.0 - r * r, 0.0));
			float ndl = dot(vec3(q, ball), normalize(v_light + vec3(0.0, 0.0, 1e-4)));
			float cover = smoothstep(1.0, 0.25, r + (0.5 - n) * (mode == 1 ? 1.75 + 0.55 * turb : 2.0)) * smoothstep(1.0, 0.80, r);
			if (mode == 2) {
				cover *= pow(max(1.0 - r * r, 0.0), 2.3) * 1.25;
			}
			float sun = clamp(ndl * 0.42 + 0.34 + relief, 0.0, 1.0);
			vec3 light = ambient_rgb * (0.62 + 0.38 * clamp(q.y * 0.6 + 0.5, 0.0, 1.0) + relief * 0.5) + sun_rgb * sun;
			if (mode == 1) {
				float steam = v_smoke.a;
				alpha = cover * clamp(strength, 0.0, 1.0) * mix(1.0, 0.78, steam);
				vec3 soot = v_smoke.rgb * (0.60 + 0.85 * n) * mix(1.0, 1.9, v_data.z);
				rgb = mix(soot, STEAM_ALBEDO * (0.72 + 0.40 * n), steam) * light;
				rgb += fire_glow(v_world) * (0.30 + 1.1 * n * n) * 0.16;
			} else {
				alpha = cover * strength * (0.55 + 0.6 * n);
				rgb = vec3(0.86, 0.89, 0.92) * (0.72 + 0.40 * n) * light + fire_glow(v_world) * 0.22;
			}
			alpha = clamp(alpha * fade, 0.0, 1.0);
			float hz = 1.0 - exp(-length(vp) * haze_density);
			rgb = mix(rgb, haze_rgb, hz) * alpha;
		}
	}
	float a_out = clamp(alpha, 0.0, 1.0);
	ALBEDO = (a_out > 0.001) ? (rgb / a_out) : vec3(0.0);
	ALPHA = a_out;
}
