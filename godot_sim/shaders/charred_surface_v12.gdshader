shader_type spatial;
render_mode blend_mix, cull_back;

// V12 / NEON-OVERHAUL PROGRESSIVE FIRE DAMAGE: drywall, trim, studs, joists, roof deck and doors.
//   char_amount  0 = sound, 1 = deep blistered alligator-scale charcoal cracking
//   ember_heat   0 = cold, 1 = breathing orange-red incandescent ember fissures deep in char cracks
//   wetness      0 = dry, 1 = rapidly quenched wet steaming black charcoal (roughness 0.22)
// The three levels apply to the whole surface. destructible_structure.gd also supplies state_map, a top-down map of
// the building whose RGB scales them per spot, so one material covers every board. Framing takes its char level per
// member from INSTANCE_CUSTOM.x instead. INSTANCE_CUSTOM = char, strike damage, seed, occlusion.
// destructible_structure.gd swaps "cull_back" for "cull_disabled" to get the two-sided version.

uniform float char_amount : hint_range(0.0, 1.0) = 0.0;
uniform float ember_heat : hint_range(0.0, 1.0) = 0.0;
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform vec4 base_color : source_color = vec4(0.93, 0.91, 0.86, 1.0);

uniform bool is_wood = false;               // grain and alligatoring block char, otherwise painted gypsum board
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
	return mix(
		mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
		mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x),
		f.y
	);
}

float fbm(vec2 p) {
	return 0.5 * vnoise(p) + 0.3 * vnoise(p * 2.1 + vec2(7.3, 4.1)) + 0.2 * vnoise(p * 4.3 + vec2(1.7, 9.2));
}

// Distance to the nearest Voronoi cell border: crisp polygonal alligator-scale fissures and gypsum cracks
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

// Subtle breathing orange-red incandescent ember glow deep inside alligator char fissures
vec3 glow(float crack, float level, vec2 uv) {
	float draft = vnoise(uv * 2.2 + vec2(TIME * 0.24, -TIME * 0.38));
	float slow_breath = 0.5 + 0.5 * sin(TIME * 1.95 + 8.5 * vnoise(uv * 1.8));
	float flicker = 0.72 + 0.28 * vnoise(uv * 4.5 + vec2(TIME * 0.65, -TIME * 0.85));
	float pulse = (0.58 + 0.42 * slow_breath * mix(0.70, 1.24, draft)) * flicker;
	float energy = clamp(level * pulse, 0.0, 1.6);
	vec3 c_crimson = vec3(0.78, 0.055, 0.008);
	vec3 c_orange  = vec3(1.62, 0.270, 0.024);
	vec3 c_core    = vec3(2.40, 0.680, 0.085);
	vec3 col = mix(c_crimson, c_orange, smoothstep(0.05, 0.65, energy));
	col = mix(col, c_core, smoothstep(0.65, 1.35, energy));
	return col * crack * level * pulse;
}

// Char, ember and wet levels at a point
vec3 surface_state(vec3 world) {
	vec3 p = (to_assembly * vec4(world, 1.0)).xyz;
	float lv = clamp(floor((p.y - state_levels.z - 0.06) / state_levels.y), 0.0, state_levels.x - 1.0);
	float up = clamp((p.y - state_levels.z - lv * state_levels.y) / 2.6, 0.0, 1.0);
	vec2 uv = (p.xz + state_area.xy) / state_area.zw;
	// Ragged edges between map cells. Height is mixed in because xz alone is constant up a wall, which leaves vertical bands.
	vec2 jp = world.xz * 2.4 + world.y * vec2(1.9, -1.5);
	uv += (vec2(fbm(jp), fbm(jp + vec2(17.3, 11.7))) - vec2(0.5)) * 0.035;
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
		vec3 p = v_local + vec3(v_state.z * 7.0);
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
		float ring = fbm(vec2(uv.x * 1.6, uv.y * 42.0) + vec2(fbm(uv * vec2(1.2, 7.0)) * 2.2));
		float fine = mix(vnoise(vec2(uv.x * 9.0, uv.y * 180.0)), 0.5, smoothstep(0.25, 0.9, px * 180.0));
		float bare = painted_wood ? 0.0 : 1.0;
		col = base_color.rgb * mix(1.0, mix(0.62, 1.12, ring) * (0.90 + 0.16 * fine), mix(0.05, 1.0, bare));
		col *= mix(vec3(1.0), vec3(1.06, 0.97, 0.88), v_state.z);
		float knot = smoothstep(0.10, 0.02, length((fract(uv * vec2(0.9, 4.0) + vec2(v_state.z)) - vec2(0.5)) * vec2(1.1, 0.25)));
		col = mix(col, base_color.rgb * vec3(0.34, 0.24, 0.18), knot * 0.7 * bare);
		float level = clamp(v_state.x + state.x, 0.0, 1.0);
		if (level > 0.004) {
			float heat = clamp(level * 1.65 + (fbm(uv * vec2(3.0, 9.0)) - 0.5) * 0.80 * smoothstep(0.0, 0.20, level), 0.0, 1.45);
			// Dual-scale anisotropic alligator-scale charcoal cracking (shrinkage splits across & along wood grain)
			vec2 g_warp = (vec2(fbm(uv * 7.5), fbm(uv * 7.5 + vec2(5.3, 2.7))) - vec2(0.5)) * 1.45;
			float scale_edge = cell_edge(uv * vec2(21.0, 33.0) + g_warp);
			float micro_edge = 1.0;
			float micro_pit = 0.0;
			charred = smoothstep(0.30, 0.78, heat);
			if (charred > 0.04 && detail > 0.04) {
				micro_edge = cell_edge(uv * vec2(46.0, 74.0) + g_warp * 1.85 + vec2(11.4, 3.8));
				micro_pit = vnoise(uv * 92.0 + g_warp) * 0.35;
			}
			// Pyrolysis scorch progression: amber-brown -> dark mahogany -> blistered alligator charcoal
			col = mix(col, col * vec3(0.46, 0.30, 0.18), smoothstep(0.04, 0.32, heat));
			col = mix(col, col * vec3(0.16, 0.10, 0.07), smoothstep(0.24, 0.52, heat));

			float plate_dome = smoothstep(0.03, 0.26, scale_edge);
			float ridge_ash = smoothstep(0.18, 0.34, scale_edge) * smoothstep(0.58, 0.92, fbm(uv * 16.0)) * (1.0 - smoothstep(0.0, 0.25, wet));
			float micro_seam = smoothstep(0.0, 0.12, micro_edge);
			vec3 char_fissure_col = vec3(0.005, 0.005, 0.006);
			vec3 char_plate_col = vec3(0.046, 0.044, 0.042) * (0.84 + 0.30 * micro_seam) * (1.0 - 0.22 * micro_pit);
			char_plate_col = mix(char_plate_col, vec3(0.115, 0.112, 0.108), ridge_ash * 0.42);
			col = mix(col, mix(char_fissure_col, char_plate_col, plate_dome), charred);

			// Deep blistered alligator-scale relief (cupped carbon plates separated by sharp shrinkage valleys)
			float dome_h = smoothstep(0.015, 0.28, scale_edge) * (0.80 + 0.20 * micro_seam) - micro_pit * 0.14;
			height = max(dome_h, 0.0) * charred * 0.0056;

			// Breathing incandescent orange-red ember glow strictly deep inside alligator char fissures
			float fissure_w = max(0.095, px * 24.0);
			float fissure = (1.0 - smoothstep(0.0, fissure_w, scale_edge)) * (0.095 / fissure_w);
			float micro_w = max(0.055, px * 42.0);
			float micro_fissure = (1.0 - smoothstep(0.0, micro_w, micro_edge)) * (0.055 / micro_w) * detail;
			float inner_wall = (1.0 - smoothstep(0.02, 0.20, scale_edge)) * 0.22;
			float pocket_mask = smoothstep(0.24, 0.64, fbm(uv * 2.7 + vec2(2.0, 5.1)) + 0.16 * smoothstep(0.65, 1.0, level));
			float hot = ember * smoothstep(0.16, 0.70, level) * smoothstep(0.32, 0.82, heat) * pocket_mask;
			emit = glow(clamp(fissure + micro_fissure * 0.42, 0.0, 1.25), hot * 2.35, uv)
				+ vec3(0.55, 0.085, 0.008) * hot * inner_wall;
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
			warp = vec2(fbm(uv * 5.0), fbm(uv * 5.0 + vec2(9.1, 3.4))) - vec2(0.5);
		}
		// Struck but still up: cracks fading out from the middle of the sheet, chalk dust around them
		if (v_state.y > 0.10 && paint > 0.5) {
			float e = cell_edge(uv * 4.2 + warp * 1.3 + vec2(v_state.z * 20.0));
			float reach = 1.0 - smoothstep(0.25, 0.62, length(v_local / max(v_size, vec3(0.3))) + warp.x * 0.35);
			float struck = smoothstep(0.10, 0.45, v_state.y) * reach;
			col = mix(col, vec3(0.80, 0.79, 0.76), struck * 0.35 * smoothstep(0.35, 0.0, e));
			col = mix(col, vec3(0.16, 0.14, 0.12), struck * (1.0 - smoothstep(0.0, 0.045, e)) * 0.9);
		}
		// Heat: tan, brown, black blistered paper, then glowing ember fissures behind burned-through drywall
		float level = clamp(state.x, 0.0, 1.0);
		if (level > 0.004) {
			float heat = clamp(level * 1.55 + (fbm(uv * 2.6) - 0.5) * 0.90 * smoothstep(0.0, 0.25, level), 0.0, 1.4);
			col = mix(col, vec3(0.42, 0.26, 0.12), smoothstep(0.08, 0.45, heat) * 0.85);
			if (heat > 0.40) {
				float e = cell_edge(uv * 19.0 + warp * 3.5 + vec2(3.0, 1.7));
				charred = smoothstep(0.40, 0.92, heat);
				vec3 blister_col = vec3(0.020, 0.018, 0.017) * (0.55 + grain) * (0.50 + 1.15 * smoothstep(0.0, 0.24, e));
				col = mix(col, blister_col, charred);
				height = smoothstep(0.0, 0.22, e) * charred * 0.0028;
				float patches = smoothstep(0.40, 0.64, fbm(uv * 1.9 + vec2(4.0, 2.3)) + 0.18 * smoothstep(0.65, 1.0, level));
				float hot = ember * smoothstep(0.28, 0.88, level) * smoothstep(0.52, 1.02, heat) * patches;
				// Hairline cracks: never thinner than a pixel, dimmed to match, so they cannot sparkle at a distance
				float width = 0.010 + 0.024 * fbm(uv * 11.0);
				float drawn = max(width, px * 18.0);
				emit = glow((1.0 - smoothstep(0.0, drawn, e)) * (width / drawn), hot * 1.95, uv)
					+ vec3(0.38, 0.055, 0.006) * hot * 0.30;
			}
		}
	}
	rough = mix(rough, is_wood ? 0.92 : 0.95, charred);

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
	NORMAL = normalize(NORMAL - slope * relief * detail * (1.0 - 0.35 * wet));

	// Water quenching: rapidly dims glowing fissures into slick wet steaming black charcoal
	if (wet > 0.004) {
		float soaked = smoothstep(0.0, 0.48, wet * 1.40 + (fbm(uv * 6.0) - 0.5) * 0.45 * (1.0 - wet));
		float quench = smoothstep(0.0, 0.36, wet * 1.55);
		col *= mix(1.0, mix(0.70, 0.38, charred), soaked);
		rough = mix(rough, WET_ROUGHNESS, soaked);
		// Rapid ember quench into steaming black charcoal
		emit *= pow(max(1.0 - 0.96 * quench, 0.0), 2.0);
		// Rising steam vapour drifting across freshly soaked hot charcoal
		float vapour = fbm(vec2(uv.x * 3.2, uv.y * 2.4 - TIME * 0.72) + vec2(fbm(uv * 2.1 + vec2(TIME * 0.18, -TIME * 0.25))));
		col = mix(col, vec3(0.64, 0.67, 0.70), soaked * charred * smoothstep(0.46, 0.78, vapour) * (0.10 + 0.56 * clamp(ember, 0.0, 1.0)));
		SPECULAR = mix(is_wood ? 0.32 : 0.25, 0.62, soaked);
	} else {
		SPECULAR = is_wood ? 0.32 : 0.25;
	}

	ALBEDO = col;
	ROUGHNESS = rough;
	EMISSION = emit;
	AO = v_state.w > 0.0 ? v_state.w : 1.0;                   // no instance data on single meshes
	AO_LIGHT_AFFECT = is_wood ? 0.6 : 0.5;
}
