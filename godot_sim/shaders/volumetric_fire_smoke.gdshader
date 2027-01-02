shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;

// V18 VOLUMETRIC FIRE, CARBON SMOKE & STEAM (Godot 4.8 Forward+ Metal)
//   mode  0 = licking flames (Planck ramp, soot tips)   1 = turbulent carbon smoke   2 = white steam / water mist
//   shape 0 = upright flame card    1 = CPU-placed puff    2 = stateless plume puff (drawn oldest first)
//         3 = ray-marched room volume (ceiling smoke layer you can duck under)
// A puff is a ball, not a disc: its noise is read on the front of the sphere, billows are folded FBM, and two more taps
// towards the sun give Beer-Lambert self-shadowing. Every tap comes from one small tileable 3D texture: three for the shape,
// and the two for light only where something is visible. The room volume costs one to two taps per step.
// Smoke reads by its soot: pale and idle = wispy moisture, brown = oily pyrolyzate, dark = opaque hydrocarbon, white = steam.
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
varying flat vec2 v_read;    // reading smoke: x = carbon black 0..1, y = idle, translucent moisture 0..1
varying flat vec3 v_centre;  // middle of the puff, world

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

// Henyey-Greenstein scaled so that isotropic scattering is 1
float hg(float c, float g) {
	float k = 1.0 + g * g - 2.0 * g * c;
	return (1.0 - g * g) / max(k * sqrt(max(k, 1e-4)), 1e-4);
}

// Forward lobe for the silver lining against the sun, weak back lobe so front-lit smoke is not flat
float phase_dual(float c) {
	return min(mix(hg(c, -0.25), hg(c, 0.60), 0.60), 3.0);
}

// Light from the seat of the fire scattered up through the bellies of the smoke that face it
vec3 fire_glow(vec3 p, vec3 n) {
	vec3 da = glow_a.xyz - p;
	vec3 db = glow_b.xyz - p;
	float a2 = dot(da, da);
	float b2 = dot(db, db);
	float fa = 0.60 + 0.60 * dot(n, da) / sqrt(a2 + 0.04);
	float fb = 0.60 + 0.60 * dot(n, db) / sqrt(b2 + 0.04);
	float g = glow_a.w * max(fa, 0.08) / (1.0 + a2 * 0.28) + glow_b.w * max(fb, 0.08) / (1.0 + b2 * 0.10);
	return vec3(1.0, 0.27, 0.03) * g * glow_gain;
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
	return exp(-inside * layer_density * 0.30);
}

void vertex() {
	v_data = vec4(0.0);
	v_light = vec3(0.0, 1.0, 0.0);
	v_smoke = vec4(mix(smoke_rgb, WOOD_ALBEDO, wood_smoke_ratio), steam_fraction);
	v_turb = turbulence;
	v_read = vec2(0.0);
	v_centre = vec3(0.0);
	float wood = wood_smoke_ratio;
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
				wood = clamp(h.z, 0.0, 1.0);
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
		v_centre = (INV_VIEW_MATRIX * vec4(vc, 1.0)).xyz;
		float lum = dot(v_smoke.rgb, vec3(0.2126, 0.7152, 0.0722));
		float carbon = (1.0 - smoothstep(0.045, 0.15, lum)) * (1.0 - v_smoke.a);
		float idle = smoothstep(0.12, 0.35, lum) * (1.0 - smoothstep(0.15, 0.55, v_turb)) * (1.0 - wood) * (1.0 - v_smoke.a);
		v_read = vec2(carbon, idle);
		POSITION = PROJECTION_MATRIX * vec4(vp, 1.0);
	}
}

void fragment() {
	float depth = textureLod(depth_tex, SCREEN_UV, 0.0).r;
	depth = max(depth, 1e-6);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	depth = depth * 2.0 - 1.0;
#endif
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, depth, 1.0);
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
			float y = p.y + (n - 0.5) * 0.60;
			float den = layer_density * smoothstep(layer_bottom - 0.10, layer_bottom + 0.16, y) * (0.35 + 0.8 * n + 0.5 * billow(n)) + haze_below;
			den *= clamp((scene_len - t.x - (float(i) + 0.5) * dt) / max(soft_m * 0.3, 0.01), 0.0, 1.0);
			float a = 1.0 - exp(-den * dt);
			vec3 pw = cam + to_world * (p - o);
			vec3 lit = smoke_rgb * ambient_rgb * 0.16 + fire_glow(pw, vec3(0.0, -0.4, 0.0)) * 0.075 * (0.45 + 1.05 * n);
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
		float fade = smoothstep(0.0, near_soft, vp.z - scene_v.z);
		fade *= smoothstep(0.25, mode == 0 ? 0.9 : 1.6, -vp.z);
		if (fade <= 0.0 || strength <= 0.003) {
			discard;
		}

		if (mode == 0) {
			float h = 1.0 - UV.y;
			bool floating = strength > 1.5;
			strength = floating ? strength - 2.0 : strength;
			float x = UV.x * 2.0 - 1.0;
			// Hot gas speeds up as it climbs, so whatever it carries is drawn out the more the higher it gets
			float climb = (1.0 - exp(-1.1 * h)) * 0.909;
			vec3 p = vec3(UV.x * v_size.x * 0.34 + seed, climb * v_size.y * 0.27, seed * 0.37 + clock * 0.11);
			float n0 = vol(p * vec3(0.8, 0.7, 1.0) + vec3(0.37, -clock * 0.43, 0.21));
			float n1 = vol(p - vec3(0.0, clock * 0.62, 0.0));
			// Eddies roll up both edges: the lower octaves push the finer ones sideways and up, more so towards the tips
			x += (n1 - 0.5) * (0.30 + 1.55 * h) + (n0 - 0.5) * 1.10 * h;
			vec3 curl = vec3((n1 - 0.5) * 0.34, (n0 - 0.5) * 0.28, 0.0) * (0.5 + h);
			float n2 = vol(p * vec3(2.3, 1.7, 2.0) + curl + vec3(0.0, -clock * 1.45, 0.0));
			float n3 = vol(p * vec3(5.3, 3.1, 3.0) + curl * 2.0 - vec3(0.0, clock * 2.9, 0.0));
			float n = n1 * 0.38 + n2 * 0.38 + (1.0 - abs(2.0 * n3 - 1.0)) * 0.18 + 0.02;
			float width = mix(0.92, 0.20, pow(h, 0.85)) * smoothstep(-0.03, 0.10, h);
			float body = 1.0 - abs(x) / max(width, 0.02);
			// Noise eats the card from the tip down; a weak fire only keeps short tongues
			float heat = body * 0.90 + (n - 0.5) * 2.9 - h * (1.25 - 0.60 * strength) + 0.28 * strength;
			// Tips neck down, let go and burn out in the air
			heat -= h * h * 1.9 * (1.0 - smoothstep(0.32, 0.56, n0));
			float rim = smoothstep(0.0, 0.07, UV.x) * smoothstep(1.0, 0.93, UV.x) * smoothstep(0.0, 0.10, UV.y);
			float burn = smoothstep(0.02, 0.26, heat * rim);
			// What the tip could not burn leaves it as a wisp of soot
			float soot = smoothstep(-0.55, -0.02, heat) * rim * (1.0 - burn) * smoothstep(0.30, 0.85, h) * (0.25 + 0.35 * strength);
			if (floating) {
				float root = smoothstep(0.02, 0.50, h + (n1 - 0.5) * 0.9);
				burn *= root;
				soot *= root;
			}
			fade *= layer_transmittance(cam, v_world);
			float kelvin01 = clamp(heat * 0.64, 0.0, 1.06);
			rgb = black_body(kelvin01, energy * (0.62 + 0.38 * strength)) * burn;
			rgb += vec3(0.020, 0.017, 0.015) * (ambient_rgb + sun_rgb * 0.5) * soot;
			rgb *= fade;
			// A thin flame is nearly clear, and only a deep, hot one hides what is behind it
			alpha = (burn * mix(0.62, 0.96, smoothstep(0.05, 0.45, kelvin01)) + soot) * fade;
		} else {
			vec2 q = UV * 2.0 - 1.0;
			q.y = -q.y;
			float r = length(q);
			if (r > 1.0) {
				discard;
			}
			float steam = mode == 1 ? v_smoke.a : 1.0;
			float turb = mode == 1 ? v_turb : 0.45;
			float carbon = v_read.x;
			float ball = sqrt(max(1.0 - r * r, 0.0));
			float boil = clock * (mode == 1 ? 0.035 : 0.09);
			// On the sphere, and spreading with age: billows swell outwards from the middle of the puff
			float swell = 0.34 - 0.08 * v_data.z;
			vec3 p = vec3(q * swell, ball * swell * 0.6) + vec3(seed, seed, seed * 0.61 + boil);
			float n1 = vol(p);
			vec3 curl = vec3(-q.y, q.x, 0.0) * (n1 - 0.5) * (0.20 + 0.55 * turb);
			float n2 = vol(p * 2.7 + curl + vec3(0.0, 0.0, -boil * 1.8));
			float n3 = vol(p * 5.9 + curl * 1.8 + vec3((n2 - 0.5) * 0.35, 0.0, boil * 2.4));
			// Folds smaller than two pixels would only shimmer
			n3 = mix(n3, 0.5, smoothstep(0.02, 0.07, fwidth(r)));
			float folds = billow(n2) * 0.64 + billow(n3) * 0.36;
			float soft = n1 * 0.60 + n2 * 0.28 + n3 * 0.12;
			float n = mix(soft, n1 * 0.48 + folds * 0.52 - 0.03, 0.35 + 0.60 * turb);
			float edge = r + (0.52 - mix(n, soft, 0.75)) * mix(1.85, 2.45, turb);    // the soft part keeps creases from cracking the rim
			float cover = smoothstep(1.0, mix(0.30, 0.55, carbon), edge) * smoothstep(1.0, 0.80, r);
			if (mode == 2) {
				cover *= min(pow(ball, 3.2) * 1.35, 1.0);
			}
			if (cover < 0.004) {
				discard;
			}

			// Beer-Lambert towards the sun: what is left of the ball on that side, times the smoke two taps find there
			vec3 sun_l = normalize(v_light + vec3(0.0, 0.0, 1e-4));
			float s1 = vol(p + sun_l * 0.07);
			float s2 = vol(p + sun_l * 0.18);
			vec3 normal = vec3(q, ball);
			vec3 at = normal * 0.80;
			float b = dot(at, sun_l);
			float path = sqrt(max(b * b + 1.0 - dot(at, at), 0.0)) - b;
			float thick = clamp(0.15 + (s1 * 0.6 + s2 * 0.4 - 0.32) * 2.2, 0.05, 1.6);
			float od = path * thick * mix(3.4, 1.3, steam);
			// The second term stands in for multiple scattering, which only pale smoke has much of
			float many = mix(0.22, 0.56, smoothstep(0.05, 0.60, dot(v_smoke.rgb, vec3(0.3333))) * (1.0 - steam) + steam);
			float beer = (1.0 - many) * exp(-od) + many * exp(-0.22 * od);
			float relief = clamp(1.0 + (n1 - s1) * 3.4 + (folds - 0.62) * (0.9 + 0.5 * turb), 0.30, 1.75);
			vec3 ray = normalize(v_world - cam);
			float ph = mix(1.0, phase_dual(dot(ray, sun_dir)), 0.75);
			float sky = (0.60 + 0.40 * clamp(q.y * 0.6 + 0.5, 0.0, 1.0)) * mix(0.55, 1.12, smoothstep(0.25, 0.85, folds));
			vec3 light = ambient_rgb * sky + sun_rgb * beer * relief * ph * mix(1.35, 1.15, steam);
			// Firelight comes through the folds that are thin and face the fire
			vec3 out_n = (v_world - v_centre) / max(v_size.x * 0.5, 0.05) - ray * ball;
			vec3 glow = fire_glow(v_world, out_n) * (0.25 + 1.25 * n * n);
			if (mode == 1) {
				vec3 tint = v_smoke.rgb * (0.70 + 0.60 * n) * mix(1.0, 1.7, v_data.z * (1.0 - 0.6 * carbon));
				rgb = mix(tint, STEAM_ALBEDO * (0.84 + 0.24 * n), steam) * light + glow * mix(0.24, 0.12, steam);
				alpha = cover * clamp(strength, 0.0, 1.0) * mix(1.0, 0.80, steam);
				alpha *= mix(1.0, 0.25 + 0.95 * n * n, v_read.y);
			} else {
				rgb = STEAM_ALBEDO * (0.84 + 0.24 * n) * light + glow * 0.16;
				alpha = cover * strength * (0.60 + 0.55 * n);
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
