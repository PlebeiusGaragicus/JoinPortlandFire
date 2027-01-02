class_name VolumetricSmokePlume
extends Node3D
## The backdraft you can see: smoke sucked back in, the fireball, its pressure ring, burning rollover and the steam tower.
##
## VolumetricSmokeRig ray-marches the steady smoke at each opening. This adds what leaves the opening and lives on by itself.
## Every puff carries its own heat: it starts as white-hot flame, cools through orange and ends as a black-brown cloud, so a
## fireball turns into its own smoke instead of being swapped for it. As the jet stalls its head rolls up into a vortex ring:
## fire climbs through the middle, spreads over the top and comes down the outside, and a collar of soot turns with it.
##
##   plume.setup(noise)                                          # the engine's tileable 3D noise
##   plume.bind(opening, ground_y)                               # new fire; also warms up the pipelines
##   plume.begin_inrush(pos, out, w, h, seconds)
##   plume.detonate(pos, out, w, h, reach_m, strength)           # strength 0..1
##   plume.side_burst(pos, out, w, h)                            # every other opening the blast comes out of
##   plume.roll(pos, out, w, h) / plume.steam(pos, out, w, h, strength)         # one puff each
##   plume.update(delta, surge, steam, fire_glow, wind, camera)  # every frame
##
## Cost: two draw calls and one unshadowed light. Pools are fixed and nothing is allocated per frame. The embers run
## entirely in their vertex shader. Random numbers come from a fixed seed, so a filmed blast repeats take after take.

enum Kind { INRUSH, FIRE, RING, ROLL, STEAM, COLLAR, AIR }

const CAP: int = 160
const STRIDE: int = 20                          # 12 transform, 4 colour, 4 custom
const EMBERS: int = 360
const EMBER_LIFE: float = 5.2                   # last ember out, seconds after the blast
const VFX_LAYER: int = 8
const MAX_DT: float = 0.1
const WARM_FRAMES: int = 4

const FIRE_PUFFS: int = 50
const FIRE_SEC: float = 0.75                    # the jet is fed this long, most of it in the first quarter
const RING_PUFFS: int = 20
const COLLAR_PUFFS: int = 18                    # soot rolling round the rim of the fireball
const FASCIA_PUFFS: int = 7                     # fire curling up from under the eave over the opening
const JET_DRAG: float = 2.0                     # 1/s; exit speed over drag is how far a puff gets
const LIFT: float = 9.0                         # m/s2 on a puff at full heat
const INRUSH_RATE: float = 20.0                 # puffs per second
const AIR_RATE: float = 16.0                    # streaks of clear air per second
const STEAM_LIFT: float = 3.1                   # m/s2; with its drag a knockdown tower climbs at about 3.6 m/s

const FLASH_PEAK: float = 60.0                  # lights the street out to FLASH_RANGE for a third of a second
const FLASH_TAIL: float = 15.0
const FLASH_RANGE: float = 62.0
const FLASH_SEC: float = 4.5

const PUFF_SHADER := """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
// One camera-facing puff that is flame, soot or steam depending on its own heat.
// Transform: column 0 = velocity (m/s, stretches the puff along its path), column 1 = radius on y, column 2 = extra stretch
// on x and translucency on y, column 3 = centre.
// COLOR = soot albedo (linear) and opacity. INSTANCE_CUSTOM = seed, heat, steam, age 0..1

uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest, repeat_disable;
uniform float clock = 0.0;
uniform vec3 sun_dir = vec3(0.3, 0.8, 0.5);
uniform vec3 sun_rgb = vec3(1.0);
uniform vec3 ambient_rgb = vec3(0.4);
uniform vec3 haze_rgb = vec3(0.6);
uniform float haze_density = 0.00004;
uniform float energy = 3.5;
uniform vec4 mouth_glow = vec4(0.0);        // xyz the burning opening, w firelight it throws on the smoke above it
uniform vec4 flash = vec4(0.0);             // xyz heart of the fireball, w light
uniform float floor_y = -100000.0;          // height of the ground: seen at a low angle, depth alone fades a puff too abruptly

varying flat vec4 v_data;
varying flat vec4 v_soot;
varying flat vec3 v_sun;                    // towards the sun in the card's own axes, z = towards the viewer
varying flat vec3 v_up;
varying flat float v_radius;
varying flat float v_clear;                 // 1 = a streak of air that only bends the light a little
varying flat vec3 v_centre;
varying vec2 v_q;
varying vec3 v_world;

const vec3 STEAM_ALBEDO = vec3(0.90, 0.93, 0.96);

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

void vertex() {
	v_data = INSTANCE_CUSTOM;
	v_soot = COLOR;
	v_radius = MODEL_MATRIX[1].y;
	v_clear = MODEL_MATRIX[2].y;
	v_centre = MODEL_MATRIX[3].xyz;
	mat3 to_view = mat3(VIEW_MATRIX);
	vec3 centre = (VIEW_MATRIX * vec4(MODEL_MATRIX[3].xyz, 1.0)).xyz;
	vec2 going = (to_view * MODEL_MATRIX[0].xyz).xy;
	float pace = length(going);
	vec2 along = normalize(going + vec2(0.0, 0.05));
	vec2 across = vec2(along.y, -along.x);
	v_q = VERTEX.xy * 2.0;
	float size = v_soot.a < 0.003 ? 0.0 : v_radius;
	vec3 at = centre;
	at.xy += (across * v_q.x + along * v_q.y * (1.0 + min(pace * 0.045, 0.75) + MODEL_MATRIX[2].x)) * size;
	vec3 sun_v = to_view * sun_dir;
	vec3 up_v = to_view * vec3(0.0, 1.0, 0.0);
	v_sun = vec3(dot(across, sun_v.xy), dot(along, sun_v.xy), sun_v.z);
	v_up = vec3(dot(across, up_v.xy), dot(along, up_v.xy), up_v.z);
	v_world = (INV_VIEW_MATRIX * vec4(at, 1.0)).xyz;
	POSITION = PROJECTION_MATRIX * vec4(at, 1.0);
}

void fragment() {
	float r = length(v_q);
	if (r > 1.0) {
		discard;
	}
	float seed = v_data.x;
	float heat = v_data.y;
	float steam = v_data.z;
	float depth = textureLod(depth_tex, SCREEN_UV, 0.0).r;
	depth = max(depth, 1e-6);
#if CURRENT_RENDERER == RENDERER_COMPATIBILITY
	depth = depth * 2.0 - 1.0;
#endif
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, depth, 1.0);
	float scene_z = sv.z / sv.w;
	float here_z = (VIEW_MATRIX * vec4(v_world, 1.0)).z;
	// Fade into walls and ground, and thin out around a camera standing in the cloud
	float fade = smoothstep(0.0, clamp(v_radius * 0.6, 0.25, 1.7), here_z - scene_z);
	fade *= smoothstep(0.3, 0.9 + v_radius * 0.7, -here_z);
	fade *= smoothstep(0.0, 0.12 + v_radius * 0.40, v_world.y - floor_y);
	if (fade <= 0.0) {
		discard;
	}

	float a = seed * 2.4;
	mat2 turn = mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a)));
	float ball = sqrt(max(1.0 - r * r, 0.0));
	// On the front of a sphere, spreading with age: billows well up in the middle and roll off over the sides
	float swell = 0.36 - 0.08 * v_data.w;
	vec3 p = vec3(turn * v_q * swell, ball * swell * 0.6) + vec3(seed, seed, seed * 0.61 + clock * 0.10);
	float n1 = vol(p);
	vec2 spin = turn * vec2(-v_q.y, v_q.x);
	vec3 curl = vec3(spin * (n1 - 0.5) * 0.55, 0.0);
	float n2 = vol(p * 2.7 + curl + vec3(0.0, 0.0, -clock * 0.17));
	float n3 = vol(p * 5.9 + curl * 1.8 + vec3(0.0, (n2 - 0.5) * 0.35, clock * 0.23));
	n3 = mix(n3, 0.5, smoothstep(0.02, 0.07, fwidth(r)));   // folds under two pixels would only shimmer
	float folds = billow(n2) * 0.62 + billow(n3) * 0.38;
	float soft = n1 * 0.60 + n2 * 0.28 + n3 * 0.12;
	float n = mix(n1 * 0.48 + folds * 0.52 - 0.03, soft, 0.20 * steam);

	float edge = r + (0.52 - mix(n, soft, 0.78)) * mix(2.55, 2.05, steam);
	float cover = smoothstep(1.0, 0.44, edge) * smoothstep(1.0, 0.78, r);
	if (cover < 0.004) {
		discard;
	}
	// Flame: hottest in the core, torn open by the noise. As the puff cools it reddens, and only its deepest folds still glow
	float lobe = n1 * 0.62 + soft * 0.18 + folds * 0.20;    // broad lobes: fire is smoother than the soot it leaves
	float h = heat * (1.10 - 0.40 * r * r) + (lobe - 0.53) * (0.90 + 1.70 * heat) - 0.10;
	float burn = smoothstep(0.06, 0.34, h) * smoothstep(0.03, 0.26, heat);
	vec3 rgb = vec3(0.0);
	if (burn < 0.98) {                                      // the heart of a fireball needs no sunlight
		// Beer-Lambert towards the sun: what is left of the ball on that side, times the smoke two taps find there
		vec3 sun_c = normalize(v_sun + vec3(0.0, 0.0, 1e-4));
		vec3 sun_n = vec3(turn * sun_c.xy, sun_c.z);
		float s1 = vol(p + sun_n * 0.07);
		float s2 = vol(p + sun_n * 0.18);
		vec3 normal = vec3(v_q, ball);
		vec3 at = normal * 0.80;
		float b = dot(at, sun_c);
		float path = sqrt(max(b * b + 1.0 - dot(at, at), 0.0)) - b;
		float od = path * clamp(0.15 + (s1 * 0.6 + s2 * 0.4 - 0.32) * 2.2, 0.05, 1.6) * mix(3.4, 1.3, steam);
		// The second term stands in for multiple scattering, which pale smoke and steam have most of
		float many = mix(mix(0.22, 0.50, smoothstep(0.05, 0.40, v_soot.g)), 0.60, steam);
		float beer = (1.0 - many) * exp(-od) + many * exp(-0.22 * od);
		float relief = clamp(1.0 + (n1 - s1) * 3.4 + (folds - 0.62) * 1.3, 0.30, 1.75);
		vec3 ray = normalize(v_world - CAMERA_POSITION_WORLD);
		float ph = mix(1.0, phase_dual(dot(ray, sun_dir)), 0.75);
		float sky = (0.60 + 0.40 * clamp(dot(normal, v_up) * 0.6 + 0.5, 0.0, 1.0)) * mix(0.55, 1.12, smoothstep(0.25, 0.85, folds));
		vec3 albedo = mix(v_soot.rgb * (0.70 + 0.60 * n), STEAM_ALBEDO * (0.84 + 0.24 * n), steam);
		rgb = albedo * (ambient_rgb * sky + sun_rgb * beer * relief * ph * mix(1.35, 1.15, steam));

		// Firelight from the opening below and from the fireball, strongest in the thin folds facing it
		vec3 out_n = (v_world - v_centre) / max(v_radius, 0.05) - ray * ball;
		vec3 dm = mouth_glow.xyz - v_world;
		vec3 df = flash.xyz - v_world;
		float m2 = dot(dm, dm);
		float f2 = dot(df, df);
		float lit = mouth_glow.w * max(0.55 + 0.55 * dot(out_n, dm) / sqrt(m2 + 0.04), 0.06) / (1.0 + m2 * 0.09);
		lit += flash.w * max(0.60 + 0.60 * dot(out_n, df) / sqrt(f2 + 0.04), 0.10) / (1.0 + f2 * 0.035);
		rgb += vec3(1.0, 0.27, 0.03) * lit * (0.10 + 1.25 * n * n) * mix(1.0, 0.40, steam);
	}
	rgb = mix(rgb, black_body(clamp(h * 0.74, 0.0, 1.06), energy * (0.80 + 0.35 * folds)), burn);

	float hz = 1.0 - exp(here_z * haze_density);
	ALBEDO = mix(rgb, haze_rgb, hz);
	ALPHA = clamp(cover * v_soot.a * fade * (1.0 + 0.25 * burn), 0.0, 1.0);
	ALPHA *= mix(1.0, smoothstep(0.50, 0.78, n1 * 0.5 + folds * 0.5) * 0.7, v_clear);      // thin strands
}
"""

const EMBER_SHADER := """
shader_type spatial;
render_mode blend_add, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
// Burning debris thrown out by the blast. The whole flight is a closed formula of the time since ignition.
// INSTANCE_CUSTOM = four random numbers

uniform float burst_age = 99.0;
uniform vec3 burst_pos = vec3(0.0);
uniform vec3 burst_out = vec3(0.0, 0.0, 1.0);
uniform float burst_reach = 12.0;
uniform float ground_y = 0.0;
uniform vec3 wind = vec3(0.0);

varying flat float v_glow;
varying flat float v_cool;

vec3 flight(vec4 k, float t) {
	vec3 side = vec3(burst_out.z, 0.0, -burst_out.x);
	vec3 dir = normalize(burst_out + side * (k.x - 0.5) * 1.5 + vec3(0.0, k.y * 1.05 - 0.10, 0.0));
	float speed = burst_reach * (0.7 + 1.9 * k.z * k.z);
	float drag = mix(1.9, 0.9, step(0.55, k.w));
	float gone = (1.0 - exp(-drag * t)) / drag;
	vec3 p = burst_pos + side * (k.w - 0.5) * 0.8 + dir * speed * gone;
	// Light flakes ride the hot gas up, heavy brands arc over and fall
	float light = 1.0 - step(0.55, k.w);
	p.y += mix(-3.9 * t * t, 1.5 * t * min(t, 1.6), light);
	p += wind * 0.6 * max(t - 0.4, 0.0) * mix(0.4, 1.0, light);
	p += vec3(sin(t * 3.1 + k.x * 40.0), 0.5 * sin(t * 4.3 + k.y * 40.0), cos(t * 2.7 + k.z * 40.0)) * 0.45 * min(t, 1.5) * light;
	p.y = max(p.y, ground_y + 0.03);
	return p;
}

void vertex() {
	vec4 k = INSTANCE_CUSTOM;
	float t = burst_age - 0.35 * k.y * k.w;
	float life = 1.2 + 3.0 * fract(k.x * 7.3 + k.z * 3.1);
	float on = step(0.0, t) * step(t, life);
	float a = clamp(t / life, 0.0, 1.0);
	vec3 p = flight(k, max(t, 0.0));
	vec3 back = flight(k, max(t - 0.03, 0.0));
	vec3 c = (VIEW_MATRIX * vec4(p, 1.0)).xyz;
	vec2 trail = c.xy - (VIEW_MATRIX * vec4(back, 1.0)).xy;
	vec2 along = normalize(trail + vec2(0.0, 1e-4));
	float width = (0.020 + 0.042 * k.z * k.z) * on * (1.0 - 0.5 * a);
	c.xy += along * VERTEX.y * (width + length(trail) * on) + vec2(along.y, -along.x) * VERTEX.x * width;
	float gust = 0.75 + 0.25 * sin(burst_age * 31.0 + k.x * 90.0);
	v_glow = 13.0 * (1.0 - a) * (1.0 - 0.75 * a) * gust;
	v_cool = a;
	POSITION = PROJECTION_MATRIX * vec4(c, 1.0);
}

void fragment() {
	float f = max(1.0 - length(UV * 2.0 - 1.0), 0.0);
	// Cools from 2300 K to 1000 K, in the same Planck hue as the flames
	float kelvin = mix(2300.0, 1000.0, v_cool);
	ALBEDO = vec3(1.0, exp(0.616 - 3895.0 / kelvin), max(kelvin - 1950.0, 0.0) * 0.00014) * v_glow;
	ALPHA = f * f;
}
"""

var puff_mat: ShaderMaterial = null
var ember_mat: ShaderMaterial = null

var _puffs: MultiMeshInstance3D = null
var _embers: MultiMeshInstance3D = null
var _flash: OmniLight3D = null
var _buf: PackedFloat32Array = PackedFloat32Array()
var _rng := RandomNumberGenerator.new()

# One puff per slot. A slot with no life left is free; the ring index simply overwrites the oldest
var _kind: PackedInt32Array = PackedInt32Array()
var _pos: PackedVector3Array = PackedVector3Array()
var _vel: PackedVector3Array = PackedVector3Array()
var _soot: PackedVector3Array = PackedVector3Array()
var _age: PackedFloat32Array = PackedFloat32Array()
var _life: PackedFloat32Array = PackedFloat32Array()
var _r0: PackedFloat32Array = PackedFloat32Array()
var _r1: PackedFloat32Array = PackedFloat32Array()
var _rad: PackedFloat32Array = PackedFloat32Array()
var _heat: PackedFloat32Array = PackedFloat32Array()
var _cool: PackedFloat32Array = PackedFloat32Array()      # 1/s
var _dense: PackedFloat32Array = PackedFloat32Array()
var _alpha: PackedFloat32Array = PackedFloat32Array()
var _white: PackedFloat32Array = PackedFloat32Array()
var _seed: PackedFloat32Array = PackedFloat32Array()
var _long: PackedFloat32Array = PackedFloat32Array()      # extra stretch along the path
var _clear: PackedFloat32Array = PackedFloat32Array()     # 1 = a strand of air, not smoke
var _order: PackedInt32Array = PackedInt32Array()
var _far: PackedFloat32Array = PackedFloat32Array()
var _next: int = 0
var _live: int = 0

var _mouth: Vector3 = Vector3.ZERO
var _out: Vector3 = Vector3.BACK
var _side: Vector3 = Vector3.RIGHT
var _w: float = 0.9
var _h: float = 2.0
var _ground_y: float = 0.0
var _reach: float = 12.0
var _strength: float = 0.5
var _inrush_sec: float = 0.0                    # 0 = no inrush running
var _inrush_t: float = 0.0
var _inrush_debt: float = 0.0
var _air_debt: float = 0.0
var _blast_t: float = 99.0                      # seconds since ignition
var _fire_sent: int = FIRE_PUFFS
var _cloud: Vector3 = Vector3.ZERO              # middle of the fireball
var _rim: float = 1.0                           # m, its radius
var _warm: int = 0


# =============================================================================
# SETUP
# =============================================================================

func setup(noise: Texture3D) -> void:
	if _puffs != null:
		return
	top_level = true                            # puffs are written in world space
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE
	puff_mat = _material(PUFF_SHADER, 3)
	puff_mat.set_shader_parameter("noise_vol", noise)
	ember_mat = _material(EMBER_SHADER, 5)

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.use_custom_data = true
	mm.mesh = quad
	mm.instance_count = CAP
	mm.visible_instance_count = 0
	_puffs = _instance("Backdraft_Puffs", mm, puff_mat)
	_buf.resize(CAP * STRIDE)

	var em := MultiMesh.new()
	em.transform_format = MultiMesh.TRANSFORM_3D
	em.use_custom_data = true
	em.mesh = quad
	em.instance_count = EMBERS
	_rng.seed = 1909
	for i in range(EMBERS):
		em.set_instance_transform(i, Transform3D.IDENTITY)
		em.set_instance_custom_data(i, Color(_rng.randf(), _rng.randf(), _rng.randf(), _rng.randf()))
	_embers = _instance("Backdraft_Embers", em, ember_mat)

	_flash = OmniLight3D.new()
	_flash.name = "Backdraft_StreetFlash"
	_flash.top_level = true
	_flash.omni_range = FLASH_RANGE
	_flash.omni_attenuation = 1.0
	_flash.light_energy = 0.0
	_flash.light_specular = 0.6
	_flash.light_volumetric_fog_energy = 0.35   # the flash must light the street, not white out the fog
	_flash.shadow_enabled = false
	_flash.visible = false
	add_child(_flash)

	_kind.resize(CAP)
	_pos.resize(CAP)
	_vel.resize(CAP)
	_soot.resize(CAP)
	for a: PackedFloat32Array in [_age, _life, _r0, _r1, _rad, _heat, _cool, _dense, _alpha, _white, _seed, _long, _clear, _far]:
		a.resize(CAP)
	_order.resize(CAP)
	for i in range(CAP):
		_order[i] = i


func _material(code: String, priority: int) -> ShaderMaterial:
	var sh := Shader.new()
	sh.code = code
	var m := ShaderMaterial.new()
	m.shader = sh
	m.render_priority = priority
	return m


func _instance(nm: String, mm: MultiMesh, mat: ShaderMaterial) -> MultiMeshInstance3D:
	var gi := MultiMeshInstance3D.new()
	gi.name = nm
	gi.multimesh = mm
	gi.material_override = mat
	gi.layers = VFX_LAYER
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	gi.ignore_occlusion_culling = true
	gi.visible = false
	add_child(gi)
	return gi


## Ready for a new fire. Draws both meshes at zero size for a few frames, so their pipelines are built now and not in the
## frame the room blows up.
func bind(near: Vector3, ground_y: float) -> void:
	clear()
	if _puffs == null:
		return
	_mouth = near
	_ground_y = ground_y
	puff_mat.set_shader_parameter("floor_y", ground_y)
	_set_bounds(near)
	_warm = WARM_FRAMES


func clear() -> void:
	if _puffs == null:
		return
	_life.fill(0.0)
	_live = 0
	_inrush_sec = 0.0
	_blast_t = 99.0
	_fire_sent = FIRE_PUFFS
	_puffs.visible = false
	_embers.visible = false
	_flash.visible = false
	_flash.light_energy = 0.0
	puff_mat.set_shader_parameter("flash", Vector4.ZERO)
	ember_mat.set_shader_parameter("burst_age", 99.0)


func _set_bounds(at: Vector3) -> void:
	var box := AABB(at - Vector3(60.0, 8.0, 60.0), Vector3(120.0, 70.0, 120.0))
	_puffs.custom_aabb = box
	_embers.custom_aabb = box


func _aim(pos: Vector3, out: Vector3, w: float, h: float) -> void:
	_out = Vector3(out.x, 0.0, out.z).normalized()
	if _out == Vector3.ZERO:
		_out = Vector3.BACK
	_side = _out.cross(Vector3.UP)
	_mouth = pos + _out * 0.15
	_w = w
	_h = h
	_set_bounds(pos)


# =============================================================================
# EVENTS
# =============================================================================

## Air rushes in and takes the smoke hanging outside with it. Ends in detonate().
func begin_inrush(pos: Vector3, out: Vector3, w: float, h: float, seconds: float) -> void:
	if _puffs == null:
		return
	_aim(pos, out, w, h)
	_rng.seed = 2011
	_inrush_sec = maxf(seconds, 0.1)
	_inrush_t = 0.0
	_inrush_debt = 0.0
	_air_debt = 0.0
	for _i in range(18):
		_add_inrush()


func detonate(pos: Vector3, out: Vector3, w: float, h: float, reach_m: float, strength: float) -> void:
	if _puffs == null:
		return
	_aim(pos, out, w, h)
	_rng.seed = 2017
	_inrush_sec = 0.0
	_reach = reach_m
	_strength = clampf(strength, 0.0, 1.0)
	_blast_t = 0.0
	_fire_sent = 0
	_cloud = _mouth
	_rim = 1.0
	# The pressure wave comes first: smoke flung out flat along the wall all round the opening
	for i in range(RING_PUFFS):
		var turn := TAU * (float(i) + _rng.randf_range(-0.3, 0.3)) / RING_PUFFS
		var radial := _side * cos(turn) + Vector3.UP * (sin(turn) * 0.8 + 0.12)
		_add(Kind.RING, _mouth + _side * (cos(turn) * w * 0.45) + Vector3.UP * (sin(turn) * h * 0.45) + _out * 0.3,
			radial * _rng.randf_range(8.0, 12.5) + _out * _rng.randf_range(3.5, 7.0),
			_rng.randf_range(3.4, 5.0), 0.45, _rng.randf_range(2.1, 3.2), _rng.randf_range(0.20, 0.46), 3.2, 0.94)
	# The soot that will roll round the head of the fireball starts as a collar on the jet itself
	for i in range(COLLAR_PUFFS):
		_add(Kind.COLLAR, _mouth + _out * 0.2, _out * (_reach * 0.5), _rng.randf_range(4.4, 6.2), 0.45, _rng.randf_range(1.5, 2.1),
			_rng.randf_range(0.34, 0.62), _rng.randf_range(0.7, 1.1), 0.96)
		_seed[(_next + CAP - 1) % CAP] = (float(i) + _rng.randf() * 0.5) / COLLAR_PUFFS * 40.0     # its place on the ring
	# Rollover at the eave: burning gas shoots up the wall, catches under the soffit and curls out over the fascia
	for i in range(FASCIA_PUFFS):
		var f := (float(i) + _rng.randf()) / FASCIA_PUFFS - 0.5
		_add(Kind.ROLL, _mouth + _side * f * (w + 3.6) + Vector3.UP * (h * 0.5 + _rng.randf_range(0.10, 0.45)) + _out * 0.15,
			_out * _rng.randf_range(2.4, 4.2) + _side * f * 3.0 + Vector3.UP * _rng.randf_range(0.2, 1.1),
			_rng.randf_range(2.6, 3.8), 0.40, _rng.randf_range(1.2, 1.8), _rng.randf_range(0.80, 1.0), _rng.randf_range(0.8, 1.3), 0.90)
	ember_mat.set_shader_parameter("burst_pos", _mouth)
	ember_mat.set_shader_parameter("burst_out", _out)
	ember_mat.set_shader_parameter("burst_reach", reach_m)
	ember_mat.set_shader_parameter("ground_y", _ground_y)


## A window going with the blast: a short tongue of fire and the smoke behind it. Skipped once the pool is nearly full, so
## that a room with a dozen windows cannot eat its own fireball.
func side_burst(pos: Vector3, out: Vector3, w: float, h: float) -> void:
	if _puffs == null or _live > CAP - 24:
		return
	var flat := Vector3(out.x, 0.0, out.z).normalized()
	var along := flat.cross(Vector3.UP)
	for i in range(6):
		var fire := i < 3
		_add(Kind.FIRE if fire else Kind.RING,
			pos + flat * 0.2 + along * _rng.randf_range(-0.4, 0.4) * w + Vector3.UP * _rng.randf_range(-0.3, 0.4) * h,
			flat * _rng.randf_range(5.0, 10.0) + along * _rng.randf_range(-2.0, 2.0) + Vector3.UP * _rng.randf_range(0.4, 2.4),
			_rng.randf_range(2.2, 3.6), 0.35, _rng.randf_range(1.2, 1.9), _rng.randf_range(0.95, 1.1) if fire else 0.4,
			_rng.randf_range(1.2, 2.0), 0.9)


## One puff of burning black smoke rolling out of the top of an opening.
func roll(pos: Vector3, out: Vector3, w: float, h: float) -> void:
	if _puffs == null:
		return
	var along := out.cross(Vector3.UP)
	_add(Kind.ROLL, pos + out * 0.25 + along * _rng.randf_range(-0.35, 0.35) * w + Vector3.UP * h * _rng.randf_range(0.20, 0.42),
		out * _rng.randf_range(2.4, 4.4) + along * _rng.randf_range(-0.8, 0.8) + Vector3.UP * _rng.randf_range(1.2, 2.2),
		_rng.randf_range(3.0, 4.4), 0.62, _rng.randf_range(1.9, 2.9), _rng.randf_range(0.52, 0.86), _rng.randf_range(0.9, 1.8), 0.88)


## One puff of the steam tower. strength 0..1
func steam(pos: Vector3, out: Vector3, w: float, h: float, strength: float) -> void:
	if _puffs == null:
		return
	var along := out.cross(Vector3.UP)
	_add(Kind.STEAM, pos + out * 0.3 + along * _rng.randf_range(-0.4, 0.4) * w + Vector3.UP * h * _rng.randf_range(0.0, 0.42),
		out * _rng.randf_range(1.8, 3.6) + along * _rng.randf_range(-0.9, 0.9) + Vector3.UP * _rng.randf_range(1.4, 2.6),
		_rng.randf_range(6.5, 9.0), 0.60, lerpf(2.6, 5.2, strength) * _rng.randf_range(0.8, 1.15), 0.0, 1.0, lerpf(0.45, 0.78, strength))


func _add(kind: int, pos: Vector3, vel: Vector3, life: float, r0: float, r1: float, heat: float, cool: float, dense: float) -> void:
	var i := _next
	_next = (_next + 1) % CAP
	_live += 1                                  # an estimate until _move() counts them
	_kind[i] = kind
	_pos[i] = pos
	_vel[i] = vel
	_age[i] = 0.0
	_life[i] = life
	_r0[i] = r0
	_r1[i] = r1
	_rad[i] = r0
	_heat[i] = heat
	_cool[i] = cool
	_dense[i] = dense
	_alpha[i] = 0.0
	_white[i] = 1.0 if kind == Kind.STEAM else 0.0
	_seed[i] = _rng.randf() * 40.0
	_long[i] = 0.0
	_clear[i] = 0.0
	var mix := _rng.randf()
	_soot[i] = Vector3(0.026, 0.023, 0.022).lerp(Vector3(0.072, 0.047, 0.030), mix * mix)
	if kind == Kind.INRUSH:
		_soot[i] = Vector3(0.46, 0.34, 0.15).lerp(Vector3(0.27, 0.20, 0.12), mix)      # pyrolyzate: acrid yellow to brown
	elif kind == Kind.AIR:
		_soot[i] = Vector3(0.52, 0.53, 0.52)
		_clear[i] = 1.0
	elif kind == Kind.COLLAR:
		_soot[i] = Vector3(0.022, 0.020, 0.019).lerp(Vector3(0.040, 0.030, 0.023), mix)


func _add_inrush() -> void:
	## Somewhere in the half dome in front of the opening, denser towards the top where the smoke had been hanging.
	var turn := _rng.randf_range(-1.25, 1.25)
	var d := _rng.randf_range(1.8, 5.2)
	var at := _mouth + (_out * cos(turn) + _side * sin(turn)) * d
	at.y = maxf(_mouth.y + _rng.randf_range(-0.55, 0.75) * _h + d * 0.16, _ground_y + 0.35)
	_add(Kind.INRUSH, at, Vector3.ZERO, 3.0, _rng.randf_range(0.65, 1.00), _rng.randf_range(1.2, 1.9), 0.0, 1.0, _rng.randf_range(0.56, 0.80))


func _add_air() -> void:
	## Clear air is only seen by what it drags along: long pale strands, low in front of the opening, all bound for its foot.
	var turn := _rng.randf_range(-0.9, 0.9)
	var d := _rng.randf_range(2.6, 5.6)
	var at := _mouth + (_out * cos(turn) + _side * sin(turn)) * d
	at.y = maxf(_mouth.y + _rng.randf_range(-0.50, 0.05) * _h, _ground_y + 0.25)
	_add(Kind.AIR, at, Vector3.ZERO, 2.2, _rng.randf_range(0.35, 0.55), _rng.randf_range(0.5, 0.8), 0.0, 1.0, _rng.randf_range(0.5, 0.8))


func _add_fire() -> void:
	## The gas that leaves first is thrown furthest and is the leanest and hottest; what follows is rich, slow and sooty.
	var late := float(_fire_sent) / FIRE_PUFFS
	_fire_sent += 1
	var dir := (_out + _side * _rng.randf_range(-0.27, 0.27) + Vector3.UP * _rng.randf_range(-0.09, 0.20)).normalized()
	var throw_m := _reach * lerpf(0.90, 0.28, late) * _rng.randf_range(0.82, 1.0)
	_add(Kind.FIRE, _mouth + _side * _rng.randf_range(-0.4, 0.4) * _w + Vector3.UP * _rng.randf_range(-0.35, 0.42) * _h,
		dir * throw_m * JET_DRAG, _rng.randf_range(3.2, 5.4), _rng.randf_range(0.40, 0.65),
		_rng.randf_range(1.7, 2.9) * lerpf(0.9, 1.15, _strength), _rng.randf_range(0.86, 1.10) - 0.10 * late,
		_rng.randf_range(0.70, 1.45), 0.94)


# =============================================================================
# FRAME
# =============================================================================

## surge 0..1: suction during the inrush. steam 0..1: how white the building's smoke has gone. fire_glow 0..1.5.
func update(delta: float, surge: float, steam_mix: float, fire_glow: float, wind: Vector3, camera: Vector3) -> void:
	if _puffs == null or delta <= 0.0:
		return
	delta = minf(delta, MAX_DT)
	_blast_t = minf(_blast_t + delta, 99.0)
	if _live == 0 and _warm == 0 and _inrush_sec <= 0.0 and _blast_t > EMBER_LIFE + 0.2:
		if _puffs.visible or _embers.visible or _flash.visible:
			_puffs.visible = false
			_embers.visible = false
			_flash.visible = false
		return
	if _inrush_sec > 0.0:
		_inrush_t += delta
		if _inrush_t < _inrush_sec * 0.70:
			_inrush_debt += delta * INRUSH_RATE
			while _inrush_debt >= 1.0:
				_inrush_debt -= 1.0
				_add_inrush()
			_air_debt += delta * AIR_RATE
			while _air_debt >= 1.0:
				_air_debt -= 1.0
				_add_air()
		elif _inrush_t > _inrush_sec + 1.0:
			_inrush_sec = 0.0                     # called off: nothing ignited
	if _fire_sent < FIRE_PUFFS:
		var due := int(ceilf(FIRE_PUFFS * (1.0 - exp(-5.5 * _blast_t / FIRE_SEC)) * 1.005))
		while _fire_sent < mini(due, FIRE_PUFFS):
			_add_fire()
		if _blast_t > FIRE_SEC * 1.5:
			_fire_sent = FIRE_PUFFS
	_move(delta, surge, steam_mix, wind)
	_draw(camera)
	_light(fire_glow)


func _move(delta: float, surge: float, steam_mix: float, wind: Vector3) -> void:
	var slow := exp(-JET_DRAG * delta)
	var slow_up := exp(-0.85 * delta)
	var hurry := smoothstep(0.0, 1.0, _inrush_t / maxf(_inrush_sec, 0.1)) if _inrush_sec > 0.0 else 1.0
	var spin := 8.5 * exp(-_blast_t / 1.7)        # the cap of the fireball turns itself inside out like a smoke ring
	var turned := 5.2 * (1.0 - exp(-_blast_t / 1.9))    # rad, how far the soot collar has turned round its own core
	var spread := 0.0
	var middle := Vector3.ZERO
	var count := 0
	_live = 0
	for i in range(CAP):
		if _life[i] <= 0.0:
			_far[i] = -1.0
			continue
		var age := _age[i] + delta
		var a := age / _life[i]
		if a >= 1.0:
			_life[i] = 0.0
			_far[i] = -1.0
			continue
		_age[i] = age
		_live += 1
		var kind := _kind[i]
		var vel := _vel[i]
		var pos := _pos[i]
		var s := _seed[i]
		if kind == Kind.COLLAR:
			# Rides on the rim of the fireball: round the ring by its seed, and in through the bottom, up, out over the top
			var round_it := s / 40.0 * TAU + age * 0.35
			var turn_over := turned + sin(s * 7.7) * 0.8 - 1.4
			var tube := _rim * 0.42 * (0.75 + 0.25 * sin(s * 3.3))
			var wide := _rim * 0.95 - tube * cos(turn_over)
			var want := _cloud + (_side * cos(round_it) + _out * sin(round_it)) * wide + Vector3.UP * (tube * sin(turn_over) + _rim * 0.30)
			want.y = maxf(want.y, _ground_y + _rad[i] * 0.45)
			var next := pos.lerp(want, 1.0 - exp(-delta * lerpf(4.0, 9.0, minf(age * 2.0, 1.0))))
			_vel[i] = (next - pos) / delta * 0.5
			_pos[i] = next
			_heat[i] *= exp(-_cool[i] * delta) * (1.0 - minf(steam_mix * 3.0 * delta, 1.0))
			_rad[i] = lerpf(_r0[i], _r1[i], 1.0 - exp(-age / 0.7)) * lerpf(0.75, 1.25, clampf(_rim / 4.5, 0.0, 1.0))
			_alpha[i] = _dense[i] * smoothstep(0.04, 0.35, age) * (1.0 - smoothstep(0.45, 1.0, a))
			_white[i] = minf(_white[i] + steam_mix * 0.9 * delta, 1.0)
			continue
		if kind == Kind.INRUSH or kind == Kind.AIR:
			# Sink flow: the closer to the opening the faster, in gulps, curling round the axis as it goes down the hole
			var low := 0.3 if kind == Kind.INRUSH else 0.12
			var gap := _mouth + _side * sin(s * 3.1) * _w * 0.3 + Vector3.UP * (sin(s * 5.7) * low - (0.0 if kind == Kind.INRUSH else 0.25)) * _h - pos
			var d := maxf(gap.length(), 0.01)
			var pull := (0.12 + 1.15 * surge) * lerpf(1.6, 6.5, hurry) * (0.55 + 2.4 / (0.8 + d))
			if kind == Kind.AIR:
				pull = pull * 1.35 + 0.8
			var aim := gap / d
			var eddy := (aim.cross(Vector3.UP) * sin(s * 4.3 + age * 3.0) + Vector3.UP * cos(s * 2.9 + age * 3.4)) * 0.34 * smoothstep(0.6, 2.5, d)
			vel = vel.lerp((aim + eddy) * pull, 1.0 - exp(-delta * 7.0))
			pos += vel * delta
			_long[i] = clampf(vel.length() * 0.20, 0.0, 1.5) if kind == Kind.INRUSH else 1.2 + clampf(vel.length() * 0.35, 0.0, 2.6)
			if d < 0.35:
				_life[i] = 0.0
				_far[i] = -1.0
				_live -= 1
				continue
			_rad[i] = lerpf(_r0[i], _r1[i], minf(a * 2.0, 1.0)) * lerpf(0.45, 1.0, smoothstep(0.3, 2.6, d))
			_alpha[i] = _dense[i] * smoothstep(0.0, 0.10, a) * smoothstep(0.3, 1.3, d) * (1.0 - smoothstep(0.7, 1.0, a))
		else:
			var hot := _heat[i] * exp(-_cool[i] * delta)
			_heat[i] = hot
			# The jet keeps its line while it is fast; buoyancy takes over as it slows and curls it up into the cap
			var lift := LIFT * (0.16 + 0.84 * minf(hot, 1.0)) * smoothstep(0.05, 0.75, age)
			if kind == Kind.STEAM:
				lift = STEAM_LIFT
			elif kind == Kind.ROLL:
				lift = 3.4 + 2.5 * hot
			vel.x = wind.x * 0.5 + (vel.x - wind.x * 0.5) * slow
			vel.z = wind.z * 0.5 + (vel.z - wind.z * 0.5) * slow
			vel.y = vel.y * slow_up + lift * delta
			var drift := vel
			var churn := 0.9 if kind != Kind.STEAM else 0.35
			drift.x += sin(s * 5.1 + age * 2.3) * churn
			drift.y += sin(s * 9.7 + age * 1.9) * churn * 0.6
			drift.z += cos(s * 7.3 + age * 2.1) * churn
			if kind == Kind.FIRE:
				middle += pos
				count += 1
				spread += (pos - _cloud).length_squared()
				if spin > 0.05:
					var off := pos - _cloud
					var away := Vector2(off.x, off.z).length() + 0.05
					var high := clampf(off.y / 2.2, -1.0, 1.0)
					drift.x += off.x / away * high * spin * 0.6
					drift.z += off.z / away * high * spin * 0.6
					drift.y += spin * clampf(1.0 - away / 2.4, -0.7, 1.0)
			pos += drift * delta
			var grow := 1.0 - exp(-age / (0.55 if kind == Kind.FIRE or kind == Kind.RING else 1.9))
			var rad := lerpf(_r0[i], _r1[i], grow) + 0.16 * age
			_rad[i] = rad
			var floor_y := _ground_y + rad * 0.45
			if pos.y < floor_y:
				pos.y = floor_y
				vel.y = maxf(vel.y, 0.0)
			_alpha[i] = _dense[i] * smoothstep(0.0, 0.05, a) * (1.0 - smoothstep(0.42, 1.0, a))
			if kind != Kind.STEAM and steam_mix > 0.05:
				_white[i] = minf(_white[i] + steam_mix * 0.9 * delta, 1.0)     # water flashes in the smoke still hanging there
				_heat[i] = hot * (1.0 - minf(steam_mix * 3.0 * delta, 1.0))
		_vel[i] = vel
		_pos[i] = pos
	if count > 0:
		_cloud = middle / float(count)
		_rim = lerpf(_rim, clampf(sqrt(spread / float(count)) * 1.25 + 0.9, 1.0, 6.5), 1.0 - exp(-delta * 6.0))


func _draw(camera: Vector3) -> void:
	if _warm > 0:
		_warm -= 1
		if _live == 0:
			_buf.fill(0.0)
			_puffs.multimesh.buffer = _buf
			_puffs.multimesh.visible_instance_count = 1
			_puffs.visible = true
			_embers.visible = true
			return
	_embers.visible = _blast_t < EMBER_LIFE
	if _embers.visible:
		ember_mat.set_shader_parameter("burst_age", _blast_t)
	_puffs.visible = _live > 0
	if _live == 0:
		return
	# Far to near. The order hardly changes from one frame to the next, which is what insertion sort is good at
	for i in range(CAP):
		if _life[i] > 0.0:
			_far[i] = camera.distance_squared_to(_pos[i])
	for k in range(1, CAP):
		var who := _order[k]
		var key := _far[who]
		var j := k - 1
		while j >= 0 and _far[_order[j]] < key:
			_order[j + 1] = _order[j]
			j -= 1
		_order[j + 1] = who
	for n in range(_live):
		var i := _order[n]
		var o := n * STRIDE
		var p := _pos[i]
		var v := _vel[i]
		var c := _soot[i]
		_buf[o] = v.x
		_buf[o + 1] = 0.0
		_buf[o + 2] = _long[i]
		_buf[o + 3] = p.x
		_buf[o + 4] = v.y
		_buf[o + 5] = _rad[i]
		_buf[o + 6] = _clear[i]
		_buf[o + 7] = p.y
		_buf[o + 8] = v.z
		_buf[o + 9] = 0.0
		_buf[o + 10] = 1.0
		_buf[o + 11] = p.z
		_buf[o + 12] = c.x
		_buf[o + 13] = c.y
		_buf[o + 14] = c.z
		_buf[o + 15] = _alpha[i]
		_buf[o + 16] = _seed[i]
		_buf[o + 17] = _heat[i]
		_buf[o + 18] = _white[i]
		_buf[o + 19] = _age[i] / _life[i]
	_puffs.multimesh.visible_instance_count = _live
	_puffs.multimesh.buffer = _buf


func _light(fire_glow: float) -> void:
	var t := _blast_t
	var e := 0.0
	if t < FLASH_SEC:
		e = FLASH_PEAK * lerpf(0.8, 1.15, _strength) * (1.0 - exp(-t / 0.03)) * exp(-t / 0.30) + FLASH_TAIL * exp(-t / 1.1)
		e *= 1.0 - smoothstep(FLASH_SEC * 0.7, FLASH_SEC, t)
		_flash.light_color = Color(1.0, 0.62, 0.28).lerp(Color(1.0, 0.40, 0.09), smoothstep(0.0, 0.5, t))
		_flash.global_position = _mouth + _out * (_reach * 0.42 * (1.0 - exp(-2.2 * t))) + Vector3.UP * (1.6 + 2.4 * minf(t, 2.0))
		puff_mat.set_shader_parameter("flash", Vector4(_cloud.x, _cloud.y, _cloud.z, minf(e * 0.03, 1.1)))
	elif _inrush_sec > 0.0:
		# The first flame deep inside, just before everything else joins it
		e = 7.0 * smoothstep(0.80, 1.0, _inrush_t / _inrush_sec)
		_flash.light_color = Color(1.0, 0.36, 0.07)
		_flash.global_position = _mouth - _out * 0.9
	_flash.light_energy = e
	_flash.visible = e > 0.02
	if _live > 0:
		puff_mat.set_shader_parameter("mouth_glow", Vector4(_mouth.x, _mouth.y + _h * 0.35, _mouth.z, fire_glow * 1.5))


## Live counts for tests and the performance overlay.
func get_plume_stats() -> Dictionary:
	return {"puffs": _live, "capacity": CAP, "embers": EMBERS if _blast_t < EMBER_LIFE else 0, "flash_energy": _flash.light_energy if _flash != null else 0.0,
		"blast_age_s": _blast_t, "draw_calls": int(_puffs != null and _puffs.visible) + int(_embers != null and _embers.visible)}
