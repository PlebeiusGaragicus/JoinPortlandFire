shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

// V8 LAURELHURST PARK POND WATER (Godot 4.8 Forward+ Metal)
//   - Two counter-scrolling procedural wave layers (wind waves + micro-ripples)
//   - Expanding raindrop rings once rain_intensity > 0.05
//   - Schlick Fresnel mix of deep emerald water and sky tint, over real sky / probe / SSR reflections
// Opaque on purpose: SSR only resolves on opaque surfaces.
// Numerics: hash noise without sin(), every pow() base clamped to >= 0, every divide guarded.
//
// Mesh contract (laurelhurst_cinematic_vfx.gd): VERTEX is pond-local metres, UV2.x = metres to shore.

uniform float rain_intensity : hint_range(0.0, 1.0) = 0.0;
uniform vec2 wind_dir = vec2(0.6, -0.8);
uniform float wind_strength : hint_range(0.0, 1.0) = 0.25;
uniform vec3 deep_emerald_water : source_color = vec3(0.045, 0.125, 0.098);
uniform vec3 shallow_water : source_color = vec3(0.205, 0.225, 0.130);
uniform vec3 sky_reflection_tint : source_color = vec3(0.42, 0.55, 0.66);
uniform float water_roughness : hint_range(0.0, 1.0) = 0.06;
uniform float water_specular : hint_range(0.0, 1.0) = 0.85;
uniform float wave_height : hint_range(0.0, 1.0) = 0.30;

varying vec2 pond_xz;
varying float shore_m;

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

// Value noise with analytic gradient: returns d/dx, d/dy (quintic fade, so the slope is smooth too).
vec2 noise_grad(vec2 p) {
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
	vec2 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	float k = a - b - c + d;
	return du * (vec2(b - a, c - a) + k * u.yx);
}

// One drop per cell per cycle; the ring stays inside its cell so no neighbour lookups are needed.
vec2 rain_rings(vec2 p, float cell, float t, float seed, float density) {
	vec2 q = p / cell;
	vec2 id = floor(q);
	vec2 f = q - id - 0.5;
	float h = hash21(id + seed);
	float clock = t * (0.85 + 0.5 * h) + h * 17.0;
	float cycle = floor(clock);
	float age = clock - cycle;
	vec2 salt = vec2(mod(cycle, 61.0) * 7.13, mod(cycle, 53.0) * 3.77) + seed;
	if (hash21(id + salt + 19.7) > density) {
		return vec2(0.0);
	}
	vec2 d = f - (hash22(id + salt) - 0.5) * 0.30;
	float r = length(d);
	float x = (r - age * 0.24) / 0.042;
	float slope = -2.0 * x * exp(-min(x * x, 30.0));
	float fade = (1.0 - age) * (1.0 - age) * smoothstep(0.0, 0.08, age);
	return d / max(r, 0.001) * slope * fade;
}

void vertex() {
	pond_xz = VERTEX.xz;
	shore_m = UV2.x;
}

void fragment() {
	float dist = length(VERTEX);
	vec2 wd = wind_dir / max(length(wind_dir), 0.001);
	vec2 wx = vec2(-wd.y, wd.x);
	// Wind-aligned space: crests run across the wind
	vec2 p = vec2(dot(pond_xz, wd), dot(pond_xz, wx));
	float calm = smoothstep(0.0, 5.0, shore_m);        // banks shelter the margins
	float wind = mix(0.35, 1.0, wind_strength);

	// Layer 1: broad wind waves
	vec2 g1 = noise_grad(p * vec2(0.62, 0.30) - vec2(TIME * 0.34, TIME * 0.05)) * vec2(0.62, 0.30);
	// Layer 2: micro-ripples, two octaves scrolling at a different angle and speed
	vec2 g2 = noise_grad(p * vec2(2.7, 1.7) - vec2(TIME * 0.85, -TIME * 0.31)) * 0.62;
	g2 += noise_grad(p.yx * vec2(5.3, 6.1) + vec2(TIME * 0.57, -TIME * 1.10)).yx * 0.42;

	float near_f = 1.0 / (1.0 + dist * 0.022);         // tame slopes before they alias
	vec2 slope_w = (g1 * 0.55 + g2 * 0.34 * near_f) * wave_height * wind * mix(0.35, 1.0, calm);
	vec2 slope = wd * slope_w.x + wx * slope_w.y;

	float rain = smoothstep(0.05, 0.15, rain_intensity) * rain_intensity;
	if (rain > 0.0 && dist < 70.0) {
		float density = mix(0.30, 0.95, clamp(rain_intensity, 0.0, 1.0));
		vec2 rr = rain_rings(pond_xz, 0.55, TIME * 1.25, 3.1, density);
		rr += rain_rings(pond_xz + 0.21, 0.37, TIME * 1.55, 41.7, density) * 0.8;
		rr += rain_rings(pond_xz.yx + 0.47, 0.83, TIME * 0.95, 87.3, density);
		slope += rr * 0.30 * (1.0 - smoothstep(35.0, 70.0, dist));
	}

	vec3 n_world = normalize(vec3(-slope.x, 1.0, -slope.y));
	NORMAL = normalize((VIEW_MATRIX * vec4(n_world, 0.0)).xyz);

	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fresnel = 0.02 + 0.98 * pow(clamp(1.0 - ndv, 0.0, 1.0), 5.0);

	float depth_f = smoothstep(0.0, 6.0, shore_m);
	vec3 body = mix(shallow_water, deep_emerald_water, depth_f);
	// The tint is damped because true reflections arrive through the specular lobe below
	ALBEDO = mix(body, sky_reflection_tint * 0.30, clamp(fresnel, 0.0, 1.0));
	METALLIC = 0.0;
	SPECULAR = water_specular;
	// Distant sub-pixel ripples and rain-broken water read as a slightly wider highlight
	ROUGHNESS = clamp(water_roughness + smoothstep(40.0, 260.0, dist) * 0.10 + rain * 0.07, 0.04, 1.0);
	AO = 1.0;
}
