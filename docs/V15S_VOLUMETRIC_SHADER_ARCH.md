# V15S: Volumetric "Reading Smoke" shader architecture

Target: Godot 4.8 Forward+ (Metal), Apple M2, 1600×960, MSAA 4×, at least 45 FPS. Written 2027-01-01.

**What has and hasn't been tested.** The pipeline facts in §1 were read from this repo and the installed 4.8 binary. The jet
trajectory and opacity maths was checked numerically on the CPU (§8). **No shader here has been compiled and no GPU time has been
measured**, because Godot was off limits for this task. Every millisecond figure is an estimate. Gate G0 (compile) and gate G1 (measure) in §9 come first.

---

## 0. Decisions

| # | Decision | Reason |
|---|---|---|
| D1 | **Raymarched boxes are the primary technique, indoors and outdoors.** | They work in every weather, resolve a 20 cm jet, and stop exactly at walls through the depth texture. |
| D2 | **`FogVolume` is an optional extra, used only when weather has already turned volumetric fog on.** | Weather keeps it off at midday, a froxel is about 1 m deep at 10 m, and forcing it on breaks the weather guard unless a hook is added (§1.2). |
| D3 | **All exterior openings share one MultiMesh of boxes: one draw call, up to 12 jets.** Parameters are in uniform arrays. | This replaces `Fire_VentSmoke`'s puffs (up to 150 overlapping cards). |
| D4 | **The CPU integrates phase (`phase += speed * dt`). Shaders never compute `clock * speed`.** | With `clock * speed`, any speed change teleports the whole noise field. Pulsing and knockdown change speed constantly. |
| D5 | **Each jet sample knows its age** (seconds since it left the opening). | Puffs, the black-to-white change and the backdraft front all travel outward from the opening with no particle state. |
| D6 | **Backdraft is an event on an ordinary jet slot,** not a separate effect. | No extra draw call or shader, so no pipeline-compile hitch at the worst moment. |
| D7 | **Keep the existing roof column puffs,** but give them VVDC colour. | A plume up to 300 m tall is the wrong shape for a raymarch. |
| D8 | **`blend_mix` with un-premultiplied output** (`ALBEDO = rgb / alpha`). Never `blend_premul_alpha`. | Matches `volumetric_fire_smoke.gdshader`. |

**Needed from the simulation:** today's engine has no oxygen or ventilation-limited state, so nothing can drive pumping smoke or a backdraft. The parallel physics spec adds it. §6 maps the two together and lists where they disagree.

---

## 1. The pipeline we have

### 1.1 Facts to design around

| Fact | Where | Consequence |
|---|---|---|
| The room smoke is already a raymarch: 9 steps, one 3D tap per step | `volumetric_fire_smoke.gdshader`, shape 3 | The interior is an upgrade. Reuse its vertex trick. |
| Noise is a 40³ single-channel `ImageTexture3D` baked at load | `_build_materials()` | Keep the recipe and raise it to 64³. |
| Vent and eave smoke is `VENT_SLOTS 15 × VENT_SOURCES 10` puffs, always the same soot colour | `_update_fire_visuals()` | This is why all smoke looks alike. Replace it. |
| `smoke_rgb` is rewritten every 0.5 s | `_update_environment()` | Remove those writes for VVDC-driven materials or the colours will flicker back. |
| VFX draw on layer 8. Mirrors use mask `1 \| 2`, but the Laurelhurst reflection probe uses `1 \| 8` | `engine9_controller.gd:576`, `laurelhurst_cinematic_vfx.gd:350` | Mirrors skip the raymarch. That probe would render it, so check its mask and update mode. |
| Desktop uses MSAA 4× and FXAA, with **no TAA** | `cinematic_post_fx.gd:496` | Ray jitter is never averaged over time. Keep it small and static. |
| Fire shaders already read `hint_depth_texture` | existing shader | We add no new depth-resolve requirement. |
| `_vent_mat` is read by another script | `world_destruction_and_fire.gd:2925` | Hide the vent MultiMesh but **do not delete `_vent_mat`**. |
| `main.gd` writes `_room_mat.haze_below` and `_smoke_fill` directly | `main.gd:3389`, `:3425` | Keep `_room_mat` and the `haze_below` uniform name. |
| Smoke never banks below 1.08 m | `CRAWL_CLEAR_M` | Smoke to the floor needs a deliberate exception (§5.3). |

**Resolution trap:** `NATIVE_PIXEL_BUDGET` is 3.69 MP and hiDPI is not disabled in `project.godot`. On a Retina display a "1600×960" window may
back onto 3200×1920, which renders about 4.1 MP at the 0.82 scale floor. That is 2.7× the pixels this budget assumes. Log the real viewport size with every timing.

### 1.2 Why `FogVolume` cannot carry this

1. **It is off when we need it.** `weather_lighting.gd:940` enables volumetric fog only for rain, fog, night or golden hour. A noon house fire would have no smoke.
2. **Forcing it on fights the weather code.** `apply_all()` compares `env.volumetric_fog_enabled` with its last applied value. A mismatch defeats its
   "nothing changed" early-out, so it redoes the full sweep and switches the fog off again. The physics spec's weather hook fixes this part (§6). `aerial_lod_optimizer.gd` and `mobile_perf_tier.gd` also turn it off.
3. **It is too coarse.** With a 64-slice buffer (the size in the Godot 4.0 announcement; confirm ours in project settings), 115 m length and detail spread 2,
   a slice is about **1.1 m deep at 10 m and 1.8 m at 30 m**. Interior smoke would bleed through walls. Eave jets would vanish or flicker, and the docs warn about thin volumes.
4. **It ghosts.** Temporal reprojection smears fast-moving volumes, which rules out pulsing and backdraft.

What it does add is flashlight and scene-light beams in haze. Use it for that alone.

---

## 2. Architecture

| Pass | Node | Priority | Draws | Status |
|---|---|---|---|---|
| Interior layer, neutral plane, rollover | `Fire_RoomSmoke` | 0 | 1 | new shader, same node |
| Attic void (only when a ceiling bay is open and the camera is within 25 m) | `Fire_AtticSmoke` | 0 | 0–1 | new, same shader |
| Roof column | `Fire_SmokeColumn` | 1 | 1 | existing |
| **All exterior jets, flow paths, backdraft** | `Fire_SmokeJets` | 2 | 1 | **new** |
| Flames | `Fire_Flames` | 3 | 1 | existing |
| Steam at the nozzle | `Fire_Steam` | 4 | 1 | existing |
| Embers | `Fire_Embers` | – | 1 | existing |
| | | | **≤ 7** | limit is 8 |

`Fire_VentSmoke` stays hidden on Forward+ and remains the fallback elsewhere.

**Known sorting limit:** flame cards (priority 3) draw over the jets. Fade a vent's outside flame cards by `1 - density01` when its smoke is dense; the jet shader draws its own embedded flame.

New files for the implementer:

```
godot_sim/shaders/smoke_common_v15s.gdshaderinc
godot_sim/shaders/smoke_jet_v15s.gdshader
godot_sim/shaders/smoke_interior_v15s.gdshader
godot_sim/shaders/smoke_fog_v15s.gdshader      # optional tier
godot_sim/scripts/smoke_vvdc_driver.gd
```

### Textures (about 0.4 MB in total)

| Uniform | Size | Contents |
|---|---|---|
| `noise_vol` | 64³ L8, 256 KB | The existing FBM recipe with `frequency = 0.069`, which keeps today's 4.4 features per tile |
| `curl_vol` | 32³ RGBA8, 128 KB | True curl of three noise potentials, stored as `v * 0.5 + 0.5` |

Baking the curl turns divergence-free swirl into one tap. Computing it live would take at least six. Bake once, then save to `user://` or ship as a `.res`:

```gdscript
static func bake_curl(n: int = 32) -> ImageTexture3D:
	var pot: Array[PackedByteArray] = []
	for c in range(3):
		var fn := FastNoiseLite.new()
		fn.seed = 901 + c * 77
		fn.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
		fn.frequency = 3.0 / float(n)
		fn.fractal_type = FastNoiseLite.FRACTAL_NONE
		var bytes := PackedByteArray()
		for img: Image in fn.get_seamless_image_3d(n, n, n):
			img.convert(Image.FORMAT_L8)
			bytes.append_array(img.get_data())
		pot.append(bytes)
	var at := func(c: int, x: int, y: int, z: int) -> float:
		return float(pot[c][posmod(z, n) * n * n + posmod(y, n) * n + posmod(x, n)]) / 255.0
	var curl := PackedVector3Array()
	var peak := 1e-5
	for z in range(n):
		for y in range(n):
			for x in range(n):
				var v := Vector3(
					(at.call(2, x, y + 1, z) - at.call(2, x, y - 1, z)) - (at.call(1, x, y, z + 1) - at.call(1, x, y, z - 1)),
					(at.call(0, x, y, z + 1) - at.call(0, x, y, z - 1)) - (at.call(2, x + 1, y, z) - at.call(2, x - 1, y, z)),
					(at.call(1, x + 1, y, z) - at.call(1, x - 1, y, z)) - (at.call(0, x, y + 1, z) - at.call(0, x, y - 1, z)))
				curl.append(v)
				peak = maxf(peak, maxf(absf(v.x), maxf(absf(v.y), absf(v.z))))
	var slices: Array[Image] = []
	for z in range(n):
		var b := PackedByteArray()
		b.resize(n * n * 4)
		for i in range(n * n):
			var v := curl[z * n * n + i] / peak * 0.5 + Vector3.ONE * 0.5
			b[i * 4] = int(v.x * 255.0)
			b[i * 4 + 1] = int(v.y * 255.0)
			b[i * 4 + 2] = int(v.z * 255.0)
			b[i * 4 + 3] = 255
		slices.append(Image.create_from_data(n, n, false, Image.FORMAT_RGBA8, b))
	var tex := ImageTexture3D.new()
	tex.create(Image.FORMAT_RGBA8, n, n, n, false, slices)
	return tex
```

---

## 3. Shader code

### 3.1 `smoke_common_v15s.gdshaderinc`

```glsl
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform sampler3D curl_vol : filter_linear, repeat_enable, hint_default_white;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;

uniform vec3 sun_dir = vec3(0.3, 0.8, 0.5);   // towards the sun, world
uniform vec3 sun_rgb = vec3(1.0);             // same values the engine already sends
uniform vec3 ambient_rgb = vec3(0.4);
uniform vec3 haze_rgb = vec3(0.6);
uniform float haze_density = 0.00004;
uniform float flame_energy = 1.2;             // the value _flame_mat "energy" gets
uniform vec4 glow_a = vec4(0.0);              // xyz world, w strength
uniform vec4 glow_b = vec4(0.0);
uniform float glow_gain = 1.0;

uniform mat4 room_from_world = mat4(1.0);
uniform vec3 room_half = vec3(1.0);
uniform float layer_bottom = 1.0;             // room-local y
uniform float layer_density = 0.0;            // extinction per metre

const vec3 STEAM_ALBEDO = vec3(0.86, 0.89, 0.92);

float vol(vec3 p) {
	return textureLod(noise_vol, p, 0.0).r;
}

vec3 swirl(vec3 p) {
	return textureLod(curl_vol, p, 0.0).rgb * 2.0 - 1.0;
}

float ign(vec2 px) {
	return fract(52.9829189 * fract(dot(px, vec2(0.06711056, 0.00583715))));
}

// Henyey-Greenstein scaled so that isotropic scattering is 1.0
float hg(float c, float g) {
	float k = 1.0 + g * g - 2.0 * g * c;
	return (1.0 - g * g) / max(k * sqrt(max(k, 1e-4)), 1e-4);
}

// Forward lobe for the silver lining, weak back lobe so front-lit smoke is not flat
float phase2(float c) {
	return min(mix(hg(c, -0.25), hg(c, 0.60), 0.60), 3.0);
}

vec3 black_body(float heat) {
	vec3 c = mix(vec3(0.26, 0.012, 0.0), vec3(1.38, 0.16, 0.008), smoothstep(0.0, 0.28, heat));
	c = mix(c, vec3(2.15, 0.60, 0.045), smoothstep(0.22, 0.56, heat));
	c = mix(c, vec3(2.90, 1.38, 0.28), smoothstep(0.52, 0.84, heat));
	return mix(c, vec3(3.65, 2.48, 1.12), smoothstep(0.82, 1.12, heat));
}

vec3 fire_glow(vec3 p) {
	vec3 da = p - glow_a.xyz;
	vec3 db = p - glow_b.xyz;
	float g = glow_a.w / (1.0 + dot(da, da) * 0.28) + glow_b.w / (1.0 + dot(db, db) * 0.10);
	return vec3(1.0, 0.30, 0.045) * g * glow_gain;
}

vec2 box_hit(vec3 o, vec3 d, vec3 lo, vec3 hi) {
	vec3 inv = 1.0 / (d + vec3(lessThan(abs(d), vec3(1e-5))) * 1e-4);
	vec3 a = (lo - o) * inv;
	vec3 b = (hi - o) * inv;
	vec3 mn = min(a, b);
	vec3 mx = max(a, b);
	return vec2(max(max(mn.x, mn.y), mn.z), min(min(mx.x, mx.y), mx.z));
}

// How much of something at p survives the room's smoke layer on its way to the camera
float layer_transmittance(vec3 cam, vec3 p, float k) {
	if (layer_density < 0.01) {
		return 1.0;
	}
	vec3 o = (room_from_world * vec4(cam, 1.0)).xyz;
	vec3 d = (room_from_world * vec4(p, 1.0)).xyz - o;
	float len = max(length(d), 1e-3);
	vec2 t = box_hit(o, d / len, vec3(-room_half.x, layer_bottom, -room_half.z), room_half);
	return exp(-max(min(t.y, len) - max(t.x, 0.0), 0.0) * layer_density * k);
}
```

`black_body`, `fire_glow` and `box_hit` are copied from the shipping shader, so they already compile on this machine.

### 3.2 `smoke_jet_v15s.gdshader`

**Jet space:** origin at the centre of the *exhaust part* of the opening, on the outer face. +X runs along the wall, +Y is up, +Z points outdoors.

**Centreline:** `c(t) = V t + ½ A t²`, with buoyancy and wind in `A`. One formula covers a lazy curl up a wall, a flat roaring jet and a backdraft.
Two Gauss-Newton steps find each sample's age `t`.

```glsl
shader_type spatial;
render_mode blend_mix, unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled;

#include "res://shaders/smoke_common_v15s.gdshaderinc"

const int MAX_JETS = 12;
const int MAX_STEPS = 24;

uniform vec4 jet_origin[12];   // xyz world, w yaw = atan(out.x, out.z)
uniform vec4 jet_lo[12];       // xyz box min (local m), w noise scale (tiles/m, constant per source)
uniform vec4 jet_hi[12];       // xyz box max (local m), w axial noise stretch (constant per source)
uniform vec4 jet_shape[12];    // half width, half height, start radius, spread per metre
uniform vec4 jet_vel[12];      // xyz exit velocity (local m/s), w max age (s)
uniform vec4 jet_acc[12];      // xyz buoyancy + wind (local m/s2), w extinction at the opening (1/m)
uniform vec4 jet_color[12];    // linear albedo rgb, w turbulence 0..1
uniform vec4 jet_phase[12];    // x flow 0..1, y boil 0..1, z pulse (rad), w intake 0..1
uniform vec4 jet_pulse[12];    // x amplitude 0..1, y rate (rad/s), z steam now 0..1, w steam change per second
uniform vec4 jet_event[12];    // x flame 0..1, y front age (s, 99 = steady), z head bulge, w firelight at the opening
uniform vec4 jet_intake[12];   // x strength 0..1, y intake height (m), z reach (m), w seed 0..1
uniform int steps = 20;

varying vec3 v_world;
varying flat int v_id;

struct JetPoint {
	float sigma;
	float q;
	float radius;
	float flame;
	float steam;
	float arc;
	float n_lo;
	float n_hi;
	vec2 off;
	vec3 uvw;
	vec3 tangent;
	vec3 side;
	vec3 up;
};

// Geometry only: no texture reads, so empty space stays cheap
JetPoint jet_locate(vec3 p, int j, out float age) {
	JetPoint s;
	vec3 vel = jet_vel[j].xyz;
	vec3 acc = jet_acc[j].xyz;
	float t_max = jet_vel[j].w;
	vec4 shape = jet_shape[j];
	float u = length(vel);
	float a = length(acc);
	float t = min(2.0 * length(p) / (u + sqrt(u * u + 2.0 * a * length(p)) + 1e-4), t_max);
	for (int i = 0; i < 2; i++) {
		vec3 v = vel + acc * t;
		vec3 c = vel * t + 0.5 * acc * t * t;
		t = clamp(t + dot(p - c, v) / max(dot(v, v), 1e-3), 0.0, t_max);
	}
	age = t;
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
	s.radius = r;
	s.q = length(max(abs(s.off) - shape.xy * 0.8, vec2(0.0))) / r;

	float dilute = (shape.x + shape.z) * (shape.y + shape.z) / max((shape.x + r) * (shape.y + r), 1e-4);
	float front = 1.0 - smoothstep(jet_event[j].y - 0.10, jet_event[j].y, t);
	s.sigma = jet_acc[j].w * pow(clamp(dilute, 0.0, 1.0), 0.6);
	s.sigma *= (1.0 - smoothstep(0.65, 1.0, t / t_max)) * front * smoothstep(-0.12, 0.05, p.z);
	s.sigma *= 1.0 - jet_pulse[j].x * (0.5 - 0.5 * puff);
	s.steam = clamp(jet_pulse[j].z - jet_pulse[j].w * t, 0.0, 1.0);   // older smoke is still black
	s.sigma *= mix(1.0, 0.38, s.steam);
	s.flame = jet_event[j].x;
	s.n_lo = 0.5;
	s.n_hi = 0.5;
	s.uvw = vec3(0.0);
	return s;
}

void jet_texture(inout JetPoint s, int j) {
	float turb = jet_color[j].w;
	float scale = jet_lo[j].w;
	s.uvw = vec3(s.off * scale, s.arc * scale * jet_hi[j].w - jet_phase[j].x) + jet_intake[j].w;
	vec3 w = swirl(s.uvw + vec3(0.0, jet_phase[j].y, 0.0)) * turb * 0.16;
	s.n_lo = vol(s.uvw + w);
	s.n_hi = vol(s.uvw * 3.0 + w * 1.7);                        // integer scale: the phase wraps without a seam
	float soft = s.n_lo * 0.65 + s.n_hi * 0.35;
	float billow = s.n_lo * 0.55 + (1.0 - abs(2.0 * s.n_hi - 1.0)) * 0.45;
	float n = mix(soft, billow, turb * 0.6);
	float body = 1.0 - s.q + (n - 0.5) * mix(0.5, 1.9, turb);
	s.sigma *= smoothstep(0.0, 0.55, body);
	s.flame *= smoothstep(0.48, 0.78, s.n_hi * 0.6 + s.n_lo * 0.4 + (1.0 - s.q) * 0.18);
}

void vertex() {
	v_id = int(INSTANCE_CUSTOM.x + 0.5);
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	int j = v_id;
	vec3 cam = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(v_world - cam);
	float depth = textureLod(depth_tex, SCREEN_UV, 0.0).r;
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, max(depth, 1e-6), 1.0);
	float scene_len = length(sv.xyz / sv.w);

	float cy = cos(jet_origin[j].w);
	float sy = sin(jet_origin[j].w);
	vec3 ax = vec3(cy, 0.0, -sy);
	vec3 az = vec3(sy, 0.0, cy);
	vec3 rel = cam - jet_origin[j].xyz;
	vec3 o = vec3(dot(rel, ax), rel.y, dot(rel, az));
	vec3 d = vec3(dot(rd, ax), rd.y, dot(rd, az));
	vec3 sun = vec3(dot(sun_dir, ax), sun_dir.y, dot(sun_dir, az));

	vec2 span = box_hit(o, d, jet_lo[j].xyz, jet_hi[j].xyz);
	span.x = max(span.x, 0.0);
	span.y = min(span.y, scene_len);
	if (span.y <= span.x) {
		discard;
	}

	float dt = (span.y - span.x) / float(steps);
	float t = span.x + dt * (0.25 + 0.5 * ign(FRAGCOORD.xy));
	float ph = phase2(dot(rd, sun_dir));
	vec4 intake = jet_intake[j];
	float half_w = jet_shape[j].x;
	float sill = -jet_shape[j].y;                               // neutral plane of the opening, local y
	vec3 rgb = vec3(0.0);
	float trans = 1.0;

	for (int i = 0; i < MAX_STEPS; i++) {
		if (i >= steps || t >= span.y || trans < 0.02) {
			break;
		}
		vec3 p = o + d * t;
		float age = 0.0;
		JetPoint s = jet_locate(p, j, age);

		// Cool air drawn in under the neutral plane, shown by thin wisps moving towards the opening
		float wisp = 0.0;
		if (intake.x > 0.01 && p.z > 0.0 && p.z < intake.z && p.y < sill && p.y > sill - intake.y && abs(p.x) < half_w + 0.35 * p.z) {
			float n = vol(vec3(p.x * 0.9, p.y * 1.3, p.z * 0.35 + jet_phase[j].w) + intake.w);
			float edge = smoothstep(0.0, 0.12, sill - p.y) * smoothstep(0.0, 0.12, p.y - sill + intake.y);
			wisp = intake.x * 0.9 * smoothstep(0.54, 0.76, n) * edge * (1.0 - p.z / intake.z);
		}

		if (s.q > 1.7 && wisp <= 0.0) {
			t += max(dt, (s.q - 1.7) * s.radius * 0.7);         // nothing here: skip ahead
			continue;
		}
		float seg = min(clamp(s.radius * 0.5, dt * 0.5, dt * 1.5), span.y - t);
		jet_texture(s, j);

		vec3 sun_j = vec3(dot(sun, s.side), dot(sun, s.up), dot(sun, s.tangent));
		float relief = clamp(1.0 + (s.n_lo - vol(s.uvw + sun_j * 0.10)) * 3.0, 0.35, 1.6);
		vec2 off_n = s.off / max(length(s.off), 0.05);
		float path = s.radius * clamp(0.9 - 0.9 * dot(off_n, sun_j.xy) * min(s.q, 1.0), 0.05, 1.8);
		float od = s.sigma * path * 0.5;
		float sun_t = 0.7 * exp(-od) + 0.3 * exp(-0.25 * od);   // second term stands in for multiple scattering
		float sky = mix(0.45, 1.0, clamp(s.q, 0.0, 1.0)) * (0.8 + 0.2 * off_n.y);

		vec3 alb = mix(jet_color[j].rgb, STEAM_ALBEDO, s.steam);
		vec3 lit = alb * (ambient_rgb * sky + sun_rgb * sun_t * relief * ph);
		lit += vec3(1.0, 0.30, 0.045) * jet_event[j].w * exp(-s.arc * 1.4) * (0.15 + 0.85 * s.n_lo * s.n_lo);
		lit += fire_glow(cam + rd * t) * 0.10 * s.n_lo;

		float sig_f = s.flame * s.sigma * 0.8;
		vec3 hot = black_body(clamp(1.05 - 0.55 * s.q + (s.n_hi - 0.5) * 0.7, 0.0, 1.15)) * flame_energy;
		float sig = s.sigma + sig_f + wisp;
		vec3 src = (lit * s.sigma + hot * sig_f + vec3(0.50) * (ambient_rgb + sun_rgb * 0.5) * wisp) / max(sig, 1e-4);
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
	rgb = mix(rgb, haze_rgb * alpha, hz);
	ALBEDO = rgb / alpha;
	ALPHA = clamp(alpha * layer_transmittance(cam, cam + rd * span.x, 0.8), 0.0, 1.0);
}
```

Points that are easy to break:

- **`cull_front` + `depth_test_disabled`** works with the camera inside or outside the box. With the depth test on, a wall behind the jet would reject the back faces and erase it.
- **No soft-particle fade is needed.** The last segment ends at scene depth, so walls and eaves cut the smoke at the right thickness.
- **Jitter is static and covers half a step.** An animated pattern would shimmer without TAA.
- **`jet_lo.w` and `jet_hi.w` must stay constant for a source's lifetime.** Changing either makes the noise jump.

### 3.3 `smoke_interior_v15s.gdshader`

```glsl
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;

#include "res://shaders/smoke_common_v15s.gdshaderinc"

const int MAX_STEPS = 16;

uniform int steps = 14;
uniform vec3 smoke_rgb = vec3(0.05);
uniform float haze_below = 0.0;
uniform float turbulence = 0.5;
uniform float steam_ratio = 0.0;
uniform float rollover = 0.0;              // 0..1, rises from about 450 C average room temperature
uniform vec3 drift = vec3(0.0);            // integrated on the CPU in noise tiles, each axis wrapped 0..1
uniform float roll_phase = 0.0;            // integrated, wrapped 0..1
uniform vec4 inlet = vec4(0.0);            // room-local x, z of the nearest open vent, radius m, lift m

varying vec3 v_world;
varying flat float v_full;

void vertex() {
	v_full = 0.0;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vec3 lc = abs((room_from_world * vec4(CAMERA_POSITION_WORLD, 1.0)).xyz);
	if (all(lessThan(lc, room_half + 0.35))) {
		v_full = 1.0;
		POSITION = NORMAL.z > 0.5 ? vec4(sign(VERTEX.xy), 1.0, 1.0) : vec4(0.0, 0.0, 1.0, 1.0);
	} else {
		POSITION = PROJECTION_MATRIX * VIEW_MATRIX * vec4(v_world, 1.0);
	}
}

void fragment() {
	if (v_full < 0.5 && !FRONT_FACING) {
		discard;
	}
	float depth = textureLod(depth_tex, SCREEN_UV, 0.0).r;
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, max(depth, 1e-6), 1.0);
	vec3 cam = CAMERA_POSITION_WORLD;
	vec3 scene_w = (INV_VIEW_MATRIX * vec4(sv.xyz / sv.w, 1.0)).xyz;
	vec3 o = (room_from_world * vec4(cam, 1.0)).xyz;
	vec3 d = (room_from_world * vec4(scene_w, 1.0)).xyz - o;
	float scene_len = length(d);
	d /= max(scene_len, 1e-4);

	float lowest = haze_below > 0.002 ? -room_half.y : layer_bottom - 0.45;
	vec2 span = box_hit(o, d, vec3(-room_half.x, lowest, -room_half.z), room_half);
	span.x = max(span.x, 0.0);
	span.y = min(span.y, scene_len);
	if (span.y <= span.x) {
		discard;
	}

	// Short steps near the eye, where dense smoke decides the picture
	float len = span.y - span.x;
	float jit = 0.25 + 0.5 * ign(FRAGCOORD.xy);
	mat3 to_world = transpose(mat3(room_from_world));
	vec3 alb = mix(smoke_rgb, STEAM_ALBEDO, steam_ratio);
	vec3 rgb = vec3(0.0);
	float trans = 1.0;

	for (int i = 0; i < MAX_STEPS; i++) {
		if (i >= steps || trans < 0.02) {
			break;
		}
		float f0 = float(i) / float(steps);
		float f1 = float(i + 1) / float(steps);
		float t0 = len * f0 * mix(f0, 1.0, 0.35);
		float t1 = len * f1 * mix(f1, 1.0, 0.35);
		float seg = t1 - t0;
		vec3 p = o + d * (span.x + mix(t0, t1, jit));

		vec3 uvw = p * vec3(0.31, 0.62, 0.31) + drift;
		vec3 w = swirl(uvw) * turbulence * 0.10;
		float n = vol(uvw + w);
		float n2 = vol(uvw * 3.0 + w * 1.7);
		float mixn = n * 0.68 + n2 * 0.32;

		vec2 to_in = p.xz - inlet.xy;
		float lift = inlet.w * exp(-dot(to_in, to_in) / max(inlet.z * inlet.z, 0.01));
		float edge = layer_bottom + lift;
		float y = p.y + (n - 0.5) * 0.55;
		float layer = smoothstep(edge - 0.16, edge + 0.22, y);
		float sig = layer_density * layer * (0.35 + 1.3 * mixn) * mix(1.0, 0.55, steam_ratio) + haze_below;

		// Rollover: tongues running along the ceiling inside the smoke
		float under = smoothstep(0.80, 0.10, room_half.y - p.y);
		float r1 = vol(vec3(p.x * 0.28 + roll_phase, p.y * 0.9, p.z * 0.28) + w);
		float tongue = smoothstep(0.50, 0.72, r1 * 0.62 + n2 * 0.38 + 0.16 * rollover) * under * rollover;
		float sig_f = tongue * 2.6;
		vec3 hot = black_body(clamp(0.25 + 0.75 * tongue + (n2 - 0.5) * 0.6, 0.0, 1.1)) * flame_energy;

		vec3 pw = cam + to_world * (p - o);
		vec3 lit = alb * ambient_rgb * 0.16 + fire_glow(pw) * mix(0.055, 0.12, steam_ratio) * (0.35 + 1.25 * n * n);
		lit += vec3(1.0, 0.26, 0.03) * rollover * layer * 0.10 * exp(-(room_half.y - p.y) * 1.6) * (0.4 + n);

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
```

`POSITION.z = 1.0` is the near plane because Forward+ uses reversed depth. The shipping shader does the same.

**Crouch payoff:** the neutral-plane band narrows from about 0.52 m to 0.38 m, and wave height drops from ±0.43 m to ±0.28 m. That gives a visible ceiling of smoke instead of a gradient.
Keep `haze_below` at or below `0.06` when the layer is above 1.2 m. Today's `0.11 * _smoke_fill` greys out the clear zone.

### 3.4 `smoke_fog_v15s.gdshader` (optional beams tier)

```glsl
shader_type fog;

uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform float layer_world_y = 2.0;
uniform float haze = 0.08;
uniform vec3 drift = vec3(0.0);
uniform vec3 smoke_albedo = vec3(0.30);

void fog() {
	float n = textureLod(noise_vol, WORLD_POSITION * 0.31 + drift, 0.0).r;
	float inside = clamp(-SDF / 1.2, 0.0, 1.0);          // fade over about one froxel so walls do not leak
	DENSITY = haze * inside * (0.5 + n) * smoothstep(layer_world_y - 0.6, layer_world_y + 0.6, WORLD_POSITION.y);
	ALBEDO = smoke_albedo;
}
```

- Use a box `FogVolume` sized to the compartment, with `visible = env.volumetric_fog_enabled and camera_distance < 20.0`. **Never write `env.volumetric_fog_enabled` from fire code.**
- The docs list `SDF` as `vec3`, but Godot 4.8's own `FogMaterial` shader uses it as a `float`, as above.

---

## 4. Light and colour

Absorption, scattering and firelight are integrated per step: `a = 1 - exp(-σ·Δs)`, then `rgb += source · a · T` and `T *= 1 - a`. All colours are **linear** and must be sent as `Vector4`, not as `source_color`.

| Smoke | Linear albedo | Approx. sRGB | Reads as |
|---|---|---|---|
| Incipient | `0.56, 0.58, 0.60` | 197, 200, 203 | pale grey-white |
| Wood pyrolysis | `0.305, 0.171, 0.076` | 150, 115, 78 | warm tan-brown |
| Fuel-rich | `0.018, 0.017, 0.017` | 36, 35, 35 | pitch black |
| Flashover | `0.030, 0.026, 0.024` | 48, 45, 43 | black with brown edges |
| Steam conversion | `0.86, 0.89, 0.92` | 238, 242, 246 | white |

Brown must survive ACES and a blue sky fill. If it reads grey in test V2, raise red before raising density.

---

## 5. VVDC driver contract

### 5.1 Inputs per opening (20 Hz; the simulation owns these)

```gdscript
{
	"id": int, "kind": "window" | "door" | "eave" | "gable" | "ridge" | "crack",
	"pos": Vector3, "out": Vector3, "half": Vector2,      # full opening, metres
	"open": float,                                        # 0 closed (seams only) .. 1
	"volume": float, "velocity_mps": float, "density": float,
	"color_rgb": Vector3, "turbulence": float, "steam_ratio": float,
	"pulse_amp": float, "pulse_hz": float,
	"neutral_frac": float,                                # share of the opening height that is intake, 0 = all exhaust
	"fire_glow": float, "flame": float,
}
```

Volume scales start radius and reach. It must not scale extinction, or a thin but large plume would turn black.

### 5.2 Presets

Extinction is at the opening. Reach is `z out / y up` with light wind.

| State | u m/s | buoy m/s² | max age s | r0 | spread | σ 1/m | turb | pulse amp @ Hz | reach m |
|---|---|---|---|---|---|---|---|---|---|
| Incipient wisp | 0.5 | 1.2 | 3.2 | 0.18 | 0.14 | 0.45 | 0.10 | 0 | 1.6 / 6.1 |
| Brown eave / gable / ridge push | 1.6 | 1.0 | 3.0 | 0.18 | 0.22 | 1.6 | 0.45 | 0.10 @ 0.3 | 4.8 / 4.5 |
| Pumping black | 4.5 | 2.2 | 1.5 | 0.22 | 0.30 | 7.0 | 1.0 | 0.75 @ 0.45 | 6.8 / 2.5 |
| Door / window flow path | 6.0 | 2.6 | 1.4 | 0.22 | 0.28 | 6.0 | 0.95 | 0.15 @ 1.1 | 8.4 / 2.5 |
| Steam conversion | 1.2 | 1.1 | 3.0 | 0.30 | 0.30 | 2.4 | 0.35 | 0 | 3.6 / 5.0 |
| Backdraft | 16.0 | 1.5 | 0.7 | 0.35 | 0.24 | 7.0 | 1.0 | 0 | 11.2 / 0.4 |

These are art-direction values chosen to read at 40 m. They are not measured fire data; I found no citable doorway velocities.

Noise scale and stretch, fixed per kind: windows and doors `0.30, 0.7`; eaves, gables and ridge `0.42, 0.7`; cracks `0.60, 0.8`.

### 5.3 Driver rules

```gdscript
# Every frame, per jet
var breath := sin(j.pulse_phase)
var u_now := j.u * (1.0 + 1.35 * j.pulse_amp * breath)      # below zero at high amplitude: smoke is drawn back in
j.pulse_phase = fposmod(j.pulse_phase + TAU * j.pulse_hz * delta, TAU)
j.flow = fposmod(j.flow + u_now * j.noise_scale * j.stretch * delta, 1.0)
j.boil = fposmod(j.boil + (0.03 + 0.14 * j.turbulence) * delta, 1.0)
j.intake_phase = fposmod(j.intake_phase + 1.6 * 0.35 * delta, 1.0)

var was := j.steam
j.steam = move_toward(j.steam, j.steam_target, delta / 2.5)  # the 2 to 3 second change
j.steam_rate = (j.steam - was) / maxf(delta, 1e-4)
```

- Send the **mean** `u` in `jet_vel`, smoothed over about 0.6 s. Only the phase sees `u_now`; otherwise the whole plume would stretch with each breath.
- **Bidirectional opening:** for height `H` and intake share `n`, the jet's half height is `(1 - n) * H / 2`, its origin sits `n * H / 2` above the opening's centre, and `jet_intake.y = n * H`. Use `n = 0.33`, reach 1.8 m.
- **Instance box:** sample `c(t)` at nine ages, grow each by `half + 1.7 * radius * (1 + bulge)`, and add the intake volume. Start `lo.z` at −0.15. Use a unit `BoxMesh`. Set the
  MultiMesh's `custom_aabb` to the union of all boxes, and `ignore_occlusion_culling = true`.
- **Instance order:** write instances **far to near** at 20 Hz. `INSTANCE_CUSTOM.x` holds the jet index, so the uniform arrays never need sorting.
- **Uniform arrays:** send all 12 entries as `PackedVector4Array` and limit drawing with `visible_instance_count`.
- **Closed openings:** use kind `crack` along the head and side seams, with half height 0.03 to 0.06 m.
- **Bank-down:** keep the 1.08 m crawl floor in survivable rooms. Allow 0.35 m only while a compartment is primed for backdraft. This is a gameplay change, so confirm it with the user.

### 5.4 Backdraft timeline (one jet slot)

| Time | Phase | Parameters |
|---|---|---|
| −2.0 to 0 s | **Breath in** | Flow speed −3 m/s. Front age falls from max to 0.12 s. Intake rises to 1.0 over the full opening. Room glow dims 40 %. |
| 0 s | Ignition | Front age 0, flame 1.0, bulge 1.4, backdraft preset. One omni-light flash with `light_volumetric_fog_energy = 0`. |
| 0 to 0.7 s | **Blast** | Front age rises to 0.7 s, so the fireball crosses 11 m. |
| 0.7 to 1.6 s | Mushroom | Flame falls to 0.25, bulge to 0.7, buoyancy rises to 5 m/s². |
| 1.6 to 5 s | Aftermath | Blend to the flow-path preset, with front age back at 99. |

Switch to the backdraft preset at 0 s, when the front hides the whole jet, so the change cannot be seen.

---

## 6. Fit with the physics spec

[`V15S_NIST_READING_SMOKE_SPEC.md`](V15S_NIST_READING_SMOKE_SPEC.md) was written in parallel. **It owns the fire physics:** oxygen, regimes, thresholds, door and window events. This document owns the shaders. Its `get_reading_smoke_telemetry()` and aperture events feed the §5.1 contract.

| Its regime | §5.2 preset |
|---|---|
| `INCIPIENT` | Incipient |
| `FUEL_LIMITED` | Blend from incipient to flow path by room temperature |
| `ATTIC_EAVE_PUSH` | Brown push, on eaves, gables and ridge only |
| `VENT_LIMITED` | Pumping, with `pulse_hz = puff_hz` (0.35–0.85) |
| `FLASHOVER` | Flow path, flame 0.35–0.6, rollover 1.0 |
| `BACKDRAFT` | §5.4 timeline. Its 1.5–3.0 s inrush sets the breath-in length. |
| `SUPPRESSION_STEAM` | Steam, with `steam_target = 1` |

Two current behaviours of `FirePropagationEngine` must change for any of this to appear:

- `_trigger_flashover()` opens **every** window, and a window also fails at intensity above 0.93. A sealed, starved room cannot form until the glass model replaces both.
- `_vents` holds windows only. The door has to be registered as an aperture.

### Where the two specs disagree (settle before coding)

| Topic | Physics spec §3 | This document | Recommendation |
|---|---|---|---|
| Exterior smoke | 180 puffs plus 32 intake puffs | 12 raymarched jets, one draw | **Jets.** Cut puffs cannot show a sharp neutral plane or a reversing flow. Keep puffs as the fallback. |
| `FogVolume` | Three volumes, on by default, using a `fire_volumetric_fog_requested` hook in weather | Optional, off by default | **Start off.** The hook correctly solves the weather-guard problem (§1.2, point 2) and is the right way to enable fog later. Froxel depth and wall bleed remain. |
| Fog cost | 0.42 ms | Not measured | Both are guesses. Measure the whole fog pass at noon, not just the volumes. |
| Backdraft | Separate fireball mesh | Event on a jet slot | **Jet slot**, for no first-use hitch. |
| Noise | One 32³ RGBA8 atlas | 64³ density plus 32³ curl | **This document**, for finer boil at 0.25 MB more. |
| Draw limit | 12, including water, puddles and sparks | 8, smoke and fire only | Compatible: they count different things. |
| File names | `volumetric_smoke_*.gdshader`, `volumetric_smoke_rig.gd` | `smoke_*_v15s.*` | Use the physics spec's names; its ownership table already assigns them. |

One correction to carry over: that spec calls `shader_type fog` "Forward+ / Mobile". The Godot docs say **Forward+ only**.

Smoke reading is a judgement, not a formula. Training sources warn that pulsing does not always mean backdraft and that colour alone cannot establish the risk. Debrief text should say "consistent with", never "proves".

---

## 7. Performance

### 7.1 Budget: 1.6 ms at 1.54 MP (estimates)

| Item | Worst-case screen cover | Samples per pixel | 3D taps | Estimate |
|---|---|---|---|---|
| Jets | 35 % | about 12 textured steps × 4 | 26 M | 0.7–0.9 ms |
| Interior, camera inside | 100 % | up to 14 × 4 | 86 M, less after early exit | 0.9–1.3 ms |
| Interior, seen from the street | 5 % | 9 × 4 | 3 M | under 0.1 ms |
| Column, existing | varies | puff overdraw | – | 0.2–0.4 ms |
| Optional fog shader | – | compute | – | 0.1 ms on top of fog already on |

Street and interior views rarely peak together: indoors, dense smoke hides most jets, though their boxes are still marched. **Skip drawing jets when the camera is inside and `layer_density > 2` with no open vent in view.**

MSAA 4× should not multiply cost, because shading runs once per pixel except on box edges. Overlapping boxes do multiply it, so keep boxes tight.

Memory: 0.4 MB of textures, about 2 KB of uniforms and under 2 KB of instances. The 4 MB limit is safe.

### 7.2 Quality steps

| Level | Jet steps | Interior steps | Used when |
|---|---|---|---|
| High | 20 | 14 | nearest jet within 45 m |
| Medium | 14 | 11 | 45–120 m, or smoke GPU time over 1.6 ms for 30 frames |
| Low | 8 | 9 | beyond 120 m, or frame rate under 45 |

Change level at most once every 2 s. Beyond 250 m, hide the jets and let the column carry the scene.

If G1 fails, cut in this order: interior steps to 11, interior `n2` tap shared with rollover only, jet relief tap off, then jets at half resolution in a `SubViewport`. The last is a real project with depth-aware upsampling, so avoid it.

### 7.3 Fallback (WebGL2, mobile)

Create the new nodes only when `RenderingServer.get_current_rendering_method() == "forward_plus"`. Elsewhere keep `Fire_VentSmoke` and drive `smoke_rgb`, `opacity`, `life` and `rise` from the same VVDC data, with pulsing applied to strength. Colour, speed and pulse still read, without the flow-path split.
One `_vent_mat` can hold only one `smoke_rgb`, so send the dominant opening's colour. `mobile_lite_main.gd` has no volumetrics and needs no change.

### 7.4 Metal and GDShader rules

- Sample with `textureLod(..., 0.0)` inside loops. Implicit derivatives are undefined there.
- Keep loop bounds constant and exit with `break`.
- Write no `int`/`float` mixing; GDShader does not convert implicitly.
- Write neither `DEPTH` nor `FOG`.
- Never read `INSTANCE_CUSTOM` in `fragment()`. Pass it through a `flat` varying.
- Uniform array sizes are literals (`[12]`) and must match `MAX_JETS`.
- Draw one hidden jet during the splash screen to avoid a first-use pipeline hitch.

---

## 8. Numeric check already done

A CPU port of the §3.2 geometry and extinction (mean noise, no lighting) ran against the §5.2 presets:

| Preset | Worst centreline fit error | Side-on opacity at 10 / 30 / 60 / 80 % of max age | Largest gap, 20 fixed steps vs 400 |
|---|---|---|---|
| Incipient | 0.015 m | 0.30 / 0.27 / 0.24 / 0.14 | 0.04 |
| Brown | < 0.001 m | 1.00 / 0.98 / 0.95 / 0.78 | 0.01 |
| Pumping | < 0.001 m | 1.00 / 1.00 / 1.00 / 0.96 | < 0.01 |
| Flow path | < 0.001 m | 1.00 / 1.00 / 0.99 / 0.95 | 0.01 |
| Steam | 0.001 m | 0.93 / 0.92 / 0.90 / 0.72 | 0.03 |
| Backdraft | < 0.001 m | 1.00 / 1.00 / 1.00 / 0.99 | < 0.01 |

Two Gauss-Newton steps are enough, wisps stay translucent and black smoke stays opaque. It does not test noise erosion, the adaptive step length, lighting or the GPU.

---

## 9. Build order and acceptance

| Gate | Work | Pass |
|---|---|---|
| G0 | Shaders and textures, one static jet | Zero shader errors in the log |
| G1 | 12 jets plus interior at worst case | Smoke ≤ 1.6 ms: difference in `RenderingServer.viewport_get_measured_render_time_gpu()` with smoke nodes on and off, 300-frame mean, real viewport size logged |
| G2 | Driver with preset hotkeys | V1–V4 pass with forced states |
| G3 | Physics spec telemetry, door aperture | V4–V5 happen through play |
| G4 | Water and backdraft events | V5–V6 pass |

### Visual checklist

Shoot each from the street at about 30 m and 1.7 m eye height, at **noon clear** and **night**, plus a 36-frame sequence over the listed duration.
Name them `v15s_<id>_<noon|night>_<frame>.png`. Add one interior pair, standing and crouched, for V2 and V4.

| ID | Shot | Sequence | Must be true |
|---|---|---|---|
| V1 | **Incipient** | 6 s | One opening only. Siding visible through the wisp. Smooth curls, no boiling. |
| V2 | **Brown eave / attic push** | 6 s | Eaves, gable and ridge all push. Clearly tan against sky and roof (red above blue by at least 25/255). Windows nearly clean. |
| V3 | **Pumping black** | 7 s, 3 breaths | Smoke visibly **reverses** into the seams each breath. Puffs travel outward. Core hides the wall. No flame visible. |
| V4 | **Door flow path to flashover** | 6 s | Dark jet in the top two-thirds, wisps moving **inward** in the bottom third, sharp line between. Rollover glows inside the smoke. |
| V5 | **Backdraft** | 4 s | At least 1.5 s of inward pull, then fire reaches 8–12 m in under 1 s with a mushroom head. No hitch over 33 ms. |
| V6 | **Water conversion** | 5 s | White starts **at the opening** and moves outward. Done in 2–3 s. Reach visibly shortens. No noise jump. |

Fail any shot showing: flat card edges, smoke through an intact wall, hard box edges, step banding, crawling grain, or exterior jets visible through a blacked-out room.

**Blind test:** show the six noon stills unlabelled to someone who reads smoke. At least five of six named correctly is the real acceptance test.

---

## 10. Open risks

1. **Shader compilation is untested** (G0). Likeliest trouble spots: the struct return with an `out` parameter, and `varying flat int`.
2. **Interior cost at Retina resolution.** At 4.1 MP the interior estimate becomes roughly 2.4–3.5 ms, over budget. Measure this first.
3. **MSAA edges.** Depth is resolved to one value per pixel, so thin foreground objects may show a one-pixel halo against dense smoke. The current room smoke should show the same.
4. **Overlapping jets** sort per box, not per sample. Neighbouring windows may show a faint order change as the camera moves.
5. **The flashlight does not light raymarched smoke,** because these shaders are unshaded. Only the optional fog tier gives beams.

## Sources

Repo: `fire_propagation_engine.gd`, `weather_lighting.gd`, `cinematic_post_fx.gd`, `aerial_lod_optimizer.gd`, `volumetric_fire_smoke.gdshader`. Engine: `FogMaterial` source text embedded in the installed Godot 4.8 binary.

- [Godot: fog shaders](https://docs.godotengine.org/en/stable/tutorials/shaders/shader_reference/fog_shader.html)
- [Godot: volumetric fog](https://docs.godotengine.org/en/stable/tutorials/3d/volumetric_fog.html)
- [Godot: fog volumes announcement](https://godotengine.org/article/fog-volumes-arrive-in-godot-4/)
- [Godot: spatial shaders](https://docs.godotengine.org/en/stable/tutorials/shaders/shader_reference/spatial_shader.html)
- [Dodson, The Art of Reading Smoke, Fire Engineering](https://www.fireengineering.com/firefighting/dave-dodson-the-art-of-reading-smoke/) (read as search extracts)
- [Backdraft, Wikipedia](https://en.wikipedia.org/wiki/Backdraft) (read as search extracts)
- [Backdraft and Smoke Explosion, Command Competence](https://commandcompetence.com/post/backdraft-and-smoke-explosion-part-6/) (read as search extracts)
