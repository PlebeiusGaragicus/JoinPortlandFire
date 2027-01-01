shader_type spatial;
render_mode blend_mix, cull_back;

// V12 PROGRESSIVE FIRE DAMAGE: drywall, trim, studs, joists, roof deck and doors.
//   char_amount  0 = sound, 1 = burned to alligator char
//   ember_heat   0 = cold, 1 = cracks glowing orange
//   wetness      0 = dry, 1 = soaked: dark, glossy (roughness 0.22), steaming while it still holds heat
// The three levels apply to the whole surface. destructible_structure.gd also supplies state_map, a top-down map of
// the building whose RGB scales them per spot, so one material covers every board. Framing takes its char level per
// member from INSTANCE_CUSTOM.x instead. INSTANCE_CUSTOM = char, strike damage, seed, occlusion.
// destructible_structure.gd swaps "cull_back" for "cull_disabled" to get the two-sided version.

uniform float char_amount : hint_range(0.0, 1.0) = 0.0;
uniform float ember_heat : hint_range(0.0, 1.0) = 0.0;
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform vec4 base_color : source_color = vec4(0.93, 0.91, 0.86, 1.0);

uniform bool is_wood = false;               // grain and block char, otherwise painted gypsum board
uniform bool painted_wood = false;          // doors: grain along Y and hardly visible
uniform float base_roughness : hint_range(0.0, 1.0) = 0.93;
uniform float relief : hint_range(0.0, 2.0) = 1.0;

uniform sampler2D state_map : filter_linear, repeat_disable, hint_default_white;
uniform mat4 to_assembly = mat4(1.0);
uniform vec4 state_area = vec4(1e6, 1e6, 2e6, 2e6);   // half size, mapped size
uniform vec3 state_levels = vec3(1.0, 100.0, 0.0);    // storeys, storey height, base
uniform float height_fade : hint_range(0.0, 1.0) = 0.0;   // 1 = scorching fades from the ceiling to the floor

const float WET_ROUGHNESS = 0.22;

varying vec3 v_local;                       // metres from the centre of the member
varying vec3 v_world;
varying vec3 v_face;
varying flat vec3 v_size;
varying flat vec4 v_state;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
vec2 hash2(vec2 p) { return fract(sin(vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)))) * 43758.5453); }

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

float fbm(vec2 p) { return 0.5 * vnoise(p) + 0.3 * vnoise(p * 2.1 + 7.3) + 0.2 * vnoise(p * 4.3 + 1.7); }

// Distance to the nearest cell border: thin lines for cracks and char blocks
float cell_edge(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	float a = 8.0;
	float b = 8.0;
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 g = vec2(float(x), float(y));
			float d = length(g + hash2(i + g) - f);
			if (d < a) {
				b = a;
				a = d;
			} else if (d < b) {
				b = d;
			}
		}
	}
	return b - a;
}

vec2 flat_uv(vec3 p, vec3 n) {
	vec3 a = abs(n);
	return a.y > a.x && a.y > a.z ? p.xz : (a.x > a.z ? p.zy : p.xy);
}

vec3 glow(float crack, float level, vec2 uv) {
	float pulse = 0.65 + 0.35 * sin(TIME * 2.3 + 9.0 * vnoise(uv * 2.0)) * (0.6 + 0.4 * vnoise(uv * 3.0 + TIME * 0.7));
	// Dull crimson in the cooler cracks, cherry red where it is hottest
	return mix(vec3(0.85, 0.06, 0.012), vec3(0.95, 0.14, 0.015), clamp(level * pulse, 0.0, 1.0)) * crack * level * pulse;
}

// Char, ember and wet levels at a point
vec3 surface_state(vec3 world) {
	vec3 p = (to_assembly * vec4(world, 1.0)).xyz;
	float lv = clamp(floor((p.y - state_levels.z - 0.06) / state_levels.y), 0.0, state_levels.x - 1.0);
	float up = clamp((p.y - state_levels.z - lv * state_levels.y) / 2.6, 0.0, 1.0);
	vec2 uv = (p.xz + state_area.xy) / state_area.zw;
	// Ragged edges between map cells. Height is mixed in because xz alone is constant up a wall, which leaves vertical bands.
	vec2 jp = world.xz * 2.4 + world.y * vec2(1.9, -1.5);
	uv += (vec2(fbm(jp), fbm(jp + 17.3)) - 0.5) * 0.035;
	float half_row = 0.5 / float(textureSize(state_map, 0).y);
	uv.y = clamp((lv + clamp(uv.y, 0.0, 1.0)) / state_levels.x, lv / state_levels.x + half_row, (lv + 1.0) / state_levels.x - half_row);
	vec3 s = textureLod(state_map, uv, 0.0).rgb * vec3(char_amount, ember_heat, wetness);
	// Rooms opened beyond the mapped area are neither wet nor glowing
	vec2 past = abs(p.xz) - state_area.xy;
	s.yz *= 1.0 - smoothstep(0.5, 1.2, max(past.x, past.y));
	s.xy *= mix(1.0, mix(0.30, 1.0, smoothstep(0.0, 0.85, up)), height_fade);
	return s;
}

void vertex() {
	vec3 sc = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	v_local = VERTEX * sc;
	v_size = sc;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_face = NORMAL;
	v_state = INSTANCE_CUSTOM;
}

void fragment() {
	vec3 state = surface_state(v_world);
	float ember = state.y;
	float wet = clamp(state.z, 0.0, 1.0);
	float charred = 0.0;                    // how far this pixel has turned to char
	float height = 0.0;                     // metres, for the relief
	float rough = base_roughness;
	vec3 col;
	vec3 emit = vec3(0.0);
	vec2 uv;

	if (is_wood) {
		// Grain runs along the longest side of each member
		vec3 p = v_local + v_state.z * 7.0;
		vec3 nf = abs(v_face);
		if (painted_wood || (v_size.y > v_size.x && v_size.y > v_size.z)) {
			uv = nf.y > 0.5 ? p.xz : (nf.x > 0.5 ? p.yz : p.yx);
		} else if (v_size.x > v_size.z) {
			uv = nf.x > 0.5 ? p.zy : (nf.y > 0.5 ? p.xz : p.xy);
		} else {
			uv = nf.z > 0.5 ? p.xy : (nf.x > 0.5 ? p.zy : p.zx);
		}
	} else {
		uv = flat_uv(v_world, normalize((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz));
	}
	float px = max(length(dFdx(uv)), length(dFdy(uv)));       // metres per pixel
	float detail = 1.0 - smoothstep(0.004, 0.016, px);        // relief fades out before it can shimmer

	if (is_wood) {
		float ring = fbm(vec2(uv.x * 1.6, uv.y * 42.0) + fbm(uv * vec2(1.2, 7.0)) * 2.2);
		float fine = mix(vnoise(vec2(uv.x * 9.0, uv.y * 180.0)), 0.5, smoothstep(0.25, 0.9, px * 180.0));
		float bare = painted_wood ? 0.0 : 1.0;
		col = base_color.rgb * mix(1.0, mix(0.62, 1.12, ring) * (0.90 + 0.16 * fine), mix(0.05, 1.0, bare));
		col *= mix(vec3(1.0), vec3(1.06, 0.97, 0.88), v_state.z);
		float knot = smoothstep(0.10, 0.02, length((fract(uv * vec2(0.9, 4.0) + v_state.z) - 0.5) * vec2(1.1, 0.25)));
		col = mix(col, base_color.rgb * vec3(0.34, 0.24, 0.18), knot * 0.7 * bare);
		float level = clamp(v_state.x + state.x, 0.0, 1.0);
		if (level > 0.004) {
			float heat = clamp(level * 1.6 + (fbm(uv * vec2(3.0, 9.0)) - 0.5) * 0.8 * smoothstep(0.0, 0.2, level), 0.0, 1.4);
			float block = cell_edge(uv * vec2(20.0, 30.0) + (vec2(fbm(uv * 8.0), fbm(uv * 8.0 + 5.0)) - 0.5) * 1.6);
			charred = smoothstep(0.35, 0.8, heat);
			col = mix(col, col * vec3(0.42, 0.30, 0.22), smoothstep(0.05, 0.4, heat));
			col = mix(col, mix(vec3(0.008), vec3(0.055, 0.052, 0.050), smoothstep(0.02, 0.30, block)), charred);
			height = smoothstep(0.0, 0.34, block) * charred * 0.003;
			float fissure = 1.0 - smoothstep(0.0, 0.12, block);
			float hot = ember * smoothstep(0.18, 0.72, level) * smoothstep(0.35, 0.85, heat) * smoothstep(0.28, 0.62, fbm(uv * 2.8 + 2.0));
			emit = glow(fissure, hot * 2.4, uv) + vec3(0.45, 0.06, 0.005) * hot * 0.4;
		}
	} else {
		float paint = 1.0 - step(0.25, COLOR.r);
		float kraft = step(0.75, COLOR.r);
		float grain = fbm(uv * 38.0);
		col = base_color.rgb * (0.97 + 0.05 * fbm(uv * 1.3)) * (0.985 + 0.03 * grain);
		col = mix(col, vec3(0.90, 0.89, 0.86) * (0.82 + 0.25 * grain), step(0.25, COLOR.r));
		col = mix(col, vec3(0.34, 0.20, 0.10) * (0.75 + 0.5 * fbm(uv * vec2(9.0, 30.0))), kraft);
		col = mix(col, vec3(0.86, 0.85, 0.81), COLOR.g);
		vec2 warp = vec2(0.0);
		if (v_state.y > 0.10 || state.x > 0.004) {
			warp = vec2(fbm(uv * 5.0), fbm(uv * 5.0 + 9.1)) - 0.5;
		}
		// Struck but still up: cracks fading out from the middle of the sheet, chalk dust around them
		if (v_state.y > 0.10 && paint > 0.5) {
			float e = cell_edge(uv * 4.2 + warp * 1.3 + v_state.z * 20.0);
			float reach = 1.0 - smoothstep(0.25, 0.62, length(v_local / max(v_size, vec3(0.3))) + warp.x * 0.35);
			float struck = smoothstep(0.10, 0.45, v_state.y) * reach;
			col = mix(col, vec3(0.80, 0.79, 0.76), struck * 0.35 * smoothstep(0.35, 0.0, e));
			col = mix(col, vec3(0.16, 0.14, 0.12), struck * (1.0 - smoothstep(0.0, 0.045, e)) * 0.9);
		}
		// Heat: tan, brown, black, then embers in scattered cracks
		float level = clamp(state.x, 0.0, 1.0);
		if (level > 0.004) {
			float heat = clamp(level * 1.55 + (fbm(uv * 2.6) - 0.5) * 0.9 * smoothstep(0.0, 0.25, level), 0.0, 1.4);
			col = mix(col, vec3(0.42, 0.26, 0.12), smoothstep(0.08, 0.45, heat) * 0.85);
			if (heat > 0.42) {
				float e = cell_edge(uv * 18.0 + warp * 3.5 + 3.0);
				charred = smoothstep(0.42, 0.95, heat);
				col = mix(col, vec3(0.022, 0.020, 0.018) * (0.5 + grain) * (0.55 + 1.1 * smoothstep(0.0, 0.25, e)), charred);
				height = smoothstep(0.0, 0.20, e) * charred * 0.002;
				float patches = smoothstep(0.42, 0.64, fbm(uv * 1.9 + 4.0) + 0.18 * smoothstep(0.65, 1.0, level));
				float hot = ember * smoothstep(0.30, 0.90, level) * smoothstep(0.55, 1.05, heat) * patches;
				// Hairline cracks: never thinner than a pixel, dimmed to match, so they cannot sparkle at a distance
				float width = 0.008 + 0.022 * fbm(uv * 11.0);
				float drawn = max(width, px * 18.0);
				emit = glow((1.0 - smoothstep(0.0, drawn, e)) * width / drawn, hot * 1.85, uv) + vec3(0.35, 0.04, 0.004) * hot * 0.38;
			}
		}
	}
	rough = mix(rough, 0.95, charred);

	// Relief from screen-space derivatives of the height: no tangents and no extra noise samples
	vec3 dpx = dFdx(VERTEX);
	vec3 dpy = dFdy(VERTEX);
	float dhx = dFdx(height);
	float dhy = dFdy(height);
	vec3 r1 = cross(dpy, NORMAL);
	vec3 r2 = cross(NORMAL, dpx);
	float det = dot(dpx, r1);
	vec3 slope = sign(det) * (dhx * r1 + dhy * r2) / max(abs(det), 1e-12);
	slope *= min(1.0, 1.2 / max(length(slope), 1e-4));        // no spikes at the quad edges
	NORMAL = normalize(NORMAL - slope * relief * detail * (1.0 - 0.45 * wet));

	// Water: patchy until it is soaked, then an even dark gloss
	if (wet > 0.004) {
		float soaked = smoothstep(0.0, 0.55, wet * 1.35 + (fbm(uv * 6.0) - 0.5) * 0.5 * (1.0 - wet));
		col *= mix(1.0, mix(0.72, 0.50, charred), soaked);
		rough = mix(rough, WET_ROUGHNESS, soaked);
		// Vapour crawling over char that is still warm
		float vapour = fbm(vec2(uv.x * 3.0, uv.y * 2.2 - TIME * 0.55) + fbm(uv * 2.0 + TIME * 0.21));
		col = mix(col, vec3(0.62, 0.65, 0.68), soaked * charred * smoothstep(0.48, 0.80, vapour) * (0.07 + 0.45 * clamp(ember, 0.0, 1.0)));
		emit *= 1.0 - 0.85 * soaked;
		SPECULAR = mix(is_wood ? 0.3 : 0.25, 0.55, soaked);
	} else {
		SPECULAR = is_wood ? 0.3 : 0.25;
	}

	ALBEDO = col;
	ROUGHNESS = rough;
	EMISSION = emit;
	AO = v_state.w > 0.0 ? v_state.w : 1.0;                   // no instance data on single meshes
	AO_LIGHT_AFFECT = is_wood ? 0.6 : 0.5;
}
