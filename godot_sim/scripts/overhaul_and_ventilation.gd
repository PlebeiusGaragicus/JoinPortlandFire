class_name OverhaulAndVentilationController
extends Node3D
## V13-B2 PPV BLOWER & POST-KNOCKDOWN OVERHAUL
##   - One 18" positive-pressure fan. Set it up facing the fire building within 14 m. Out of range, or aimed past the
##     building, it only idles.
##   - V15S: its air goes into the fire engine's gas model. It clears smoke only through real openings, and on a fire that
##     has not been knocked down it feeds the flames as well. "Smoke cleared" is measured, not timed.
##   - At 82 % knockdown 2-3 hot spots stay hidden in the walls and ceiling of the burned rooms. Two blows with a hook or axe, or
##     a second or two of water, put one out. Opening the wall or ceiling first makes both work about twice as fast or better.
##     The last one soaks the compartment, so what is left of the fire cannot grow back.
## Cost while in use: fan 2 draws, airflow 1, hot spots 1. No lights, shadows, particles or colliders.
##
## WIRING (main.gd): setup() once after the fire engine and destructible manager; interact() from [E]; on_tool_hit() after the
## destruction call; on_water_hit() with the impact that apply_water_stream() returns; clear_all() with the incident.

signal ppv_deployed(pos: Vector3, dir: Vector3)
signal smoke_cleared_by_ppv(address: String)
signal overhaul_started(address: String, hotspot_count: int)
signal hotspot_extinguished(remaining: int)
signal overhaul_complete(address: String)
signal overhaul_progress_changed(completion_pct: float, remaining: int, total: int)
signal vertical_vent_linked(world_pos: Vector3, area_m2: float, total_roof_area_m2: float)
signal hotspot_exposed(pos: Vector3, void_type: String, pocket_name: String, temp_c: float)
signal rekindle_warning(pos: Vector3, pocket_name: String, temp_c: float, risk_01: float)
signal hotspot_rekindled(pos: Vector3, pocket_name: String, temp_c: float)

const FAN_GLB := "res://assets_v4/v13_ppv_fan.glb"
const VFX_LAYER: int = 8                         # drawn by the player, cab and chase cameras; skipped by mirrors
const GROUND_MASK: int = 1
const WALL_MASK: int = 2
const SOLID_MASK: int = 2 | 4 | 16

const DEPLOY_DIST_M: float = 1.6
const PICKUP_RANGE_M: float = 2.2
const PPV_RANGE_M: float = 14.0
const PURGE_SEC: float = 15.0                    # only for a fire engine without set_ppv_airflow()
const PPV_FLOW_M3S: float = 6.5                  # 18" blower at full speed, about 13,800 CFM
const PPV_PRESSURE_PA: float = 35.0
const WORKING_FIRE_KW: float = 250.0
const CLEAR_SMOKE: float = 0.02                  # smoke level (density x depth) that counts as cleared
const FAN_RPM: float = 1800.0
const IDLE_RPM: float = 700.0
const SPOOL_SEC: float = 1.8
const AIM_ASSIST_DEG: float = 35.0               # swings the fan onto the doorway when it is set down roughly facing it
const STREAKS: int = 44

const KNOCKDOWN_PCT: float = 82.0
const AMBIENT_C: float = 22.0
const HOTSPOT_C: float = 390.0
const REKINDLE_TEMP_C: float = 180.0             # NFPA 921 / PF&R overhaul rule: pockets > 180 C un-cooled pose rekindle risk
const COLD_SAFE_TEMP_C: float = 90.0             # Verified cold pocket threshold (zero rekindle risk)
const REKINDLE_GRACE_SEC: float = 10.0           # Grace window after cooling/raking before >180 C pocket self-heats
const REKINDLE_IGNITE_TEMP_C: float = 365.0      # Un-cooled smoldering pocket flare-up threshold
const VOID_TYPES: Array[String] = ["attic_pocket", "pipe_chase", "void_space"]
const VOID_LABELS: Dictionary = {
	"attic_pocket": "Attic Pocket",
	"pipe_chase": "Pipe Chase",
	"void_space": "Void Space",
}
const MAX_SPOTS: int = 4
const WISPS: int = 3
const SPOT_GAP_M: float = 2.2
const TOOL_RANGE_M: float = 1.95
const PULL_EXPOSE_RANGE_M: float = 2.25          # NY Hook / Pike Pole reach to strip drywall & uncover concealed fire pockets
const WATER_RANGE_M: float = 1.7
const EXPOSED_RANGE_M: float = 0.95
const STEAM_SEC: float = 2.8
const OVERHAUL_BONUS: int = 250
const ROOF_VENT_AREA_M2: float = 1.48644864      # Exact 4x4 ft (1.2192m x 1.2192m) PF&R vertical roof ventilation cut
const DEBRIS_POOL: int = 96                      # Falling plaster/drywall dust drop + charred lath chunks + glowing ember puffs (1 draw)
const DEBRIS_GRAVITY: float = 9.8
const DUST_GRAVITY: float = 1.15                 # Slow billowing plaster/gypsum dust settle speed
## Share of a hot spot that one blow rakes out while concealed; NY Hook / Pike Pole first pull exposes + rakes cleanly.
const TOOL_BITE: Dictionary = {"ny_hook": 0.48, "pike_pole": 0.48, "fire_axe": 0.55, "flathead_axe": 0.55, "halligan": 0.50}
const PULL_TOOLS: Array[String] = ["ny_hook", "pike_pole"]

const AIR_SHADER := """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled, skip_vertex_transform;
// Mist streaks blown along local -Z. INSTANCE_CUSTOM = phase, angle, radius, speed (all 0..1)
uniform float reach = 8.0;
uniform float strength = 0.0;
uniform float daylight = 1.0;
varying flat float v_alpha;
void vertex() {
	float t = fract(TIME * mix(6.0, 10.0, INSTANCE_CUSTOM.w) / reach + INSTANCE_CUSTOM.x);
	float a = INSTANCE_CUSTOM.y * 6.2832 + t * 1.6;
	float r = mix(0.06, 0.22, INSTANCE_CUSTOM.z) * (1.0 + t * 3.2);
	vec3 centre = (MODEL_MATRIX * vec4(cos(a) * r, max(sin(a) * r, -0.30), -0.2 - t * reach, 1.0)).xyz;
	vec3 along = normalize(MODEL_MATRIX[2].xyz);
	vec3 side = normalize(cross(along, CAMERA_POSITION_WORLD - centre) + vec3(1e-5));
	vec3 p = centre + along * VERTEX.y * mix(0.45, 1.5, t) + side * VERTEX.x * mix(0.018, 0.13, t);
	VERTEX = (VIEW_MATRIX * vec4(p, 1.0)).xyz;
	v_alpha = strength * smoothstep(0.0, 0.08, t) * (1.0 - smoothstep(0.55, 1.0, t)) * mix(0.20, 0.09, t);
}
void fragment() {
	vec2 q = UV * 2.0 - vec2(1.0);
	float body = (1.0 - q.x * q.x) * (1.0 - q.y * q.y);
	ALBEDO = vec3(0.86, 0.92, 0.96) * daylight;
	ALPHA = clamp(body * v_alpha, 0.0, 1.0);
}
"""

const SPOT_SHADER := """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled, skip_vertex_transform;
// INSTANCE_CUSTOM = kind (0.0 concealed stain, 0.25 exposed alligator ember pocket, 1.0 smoke/steam wisp), seed, heat 0..1, steam 0..1
// Wisps are upright cards. Instance scale: x = size in metres, y = how far they rise
uniform float daylight = 1.0;
varying flat vec4 v_data;
varying flat float v_age;
float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}
float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_data = INSTANCE_CUSTOM;
	v_age = fract(TIME * 0.30 + v_data.y);
	vec3 p = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	if (v_data.x > 0.5) {
		float size = length(MODEL_MATRIX[0].xyz) * mix(0.35, 1.30, v_age);
		float sway = sin(TIME * 0.9 + v_data.y * 40.0) * 0.10 * v_age;
		vec3 centre = MODEL_MATRIX[3].xyz + vec3(sway, length(MODEL_MATRIX[1].xyz) * v_age, sway * 0.6);
		vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), CAMERA_POSITION_WORLD - centre) + vec3(1e-5));
		p = centre + right * VERTEX.x * size + vec3(0.0, VERTEX.y * size * 1.5, 0.0);
	}
	VERTEX = (VIEW_MATRIX * vec4(p, 1.0)).xyz;
}
void fragment() {
	vec2 q = UV * 2.0 - vec2(1.0);
	float seed = v_data.y * 37.0;
	float r = length(q);
	if (v_data.x < 0.5) {
		float exposed = smoothstep(0.10, 0.22, v_data.x);
		float n = noise(q * 3.4 + vec2(seed)) * 0.60 + noise(q * 9.5 - vec2(seed)) * 0.40;
		float crack = smoothstep(0.56, 0.88, noise(q * 14.0 + vec2(seed * 1.7, -seed * 0.9)));
		float body = 1.0 - smoothstep(0.14, 0.95, r + (n - 0.5) * 0.72);
		float breath = 0.74 + 0.26 * sin(TIME * 2.1 + seed) * (0.60 + 0.40 * sin(TIME * 4.8 + seed * 2.0));
		float quench = 1.0 - 0.82 * clamp(v_data.w, 0.0, 1.0);
		float core = smoothstep(0.36, 0.96, body * (0.52 + 0.65 * n + 0.48 * crack * exposed) * breath);
		vec3 char_col = vec3(0.035, 0.032, 0.030) * daylight;
		vec3 ember_col = mix(vec3(1.15, 0.10, 0.014), vec3(2.75, 0.92, 0.16), core);
		vec3 surface_col = mix(char_col, ember_col, clamp(mix(0.32, 1.0, exposed) * quench * (0.35 + 0.65 * crack), 0.0, 1.0));
		ALBEDO = surface_col;
		ALPHA = clamp(body * breath * v_data.z * mix(0.46, 0.88, exposed) * smoothstep(1.0, 0.78, r), 0.0, 1.0);
	} else {
		float n = noise(q * 2.0 + vec2(seed, seed + TIME * -0.35)) * 0.6 + noise(q * 4.5 + vec2(seed, TIME * -0.6)) * 0.4;
		float body = (1.0 - smoothstep(0.25, 1.0, r)) * smoothstep(0.25, 0.75, n);
		float life = smoothstep(0.0, 0.15, v_age) * (1.0 - smoothstep(0.45, 1.0, v_age));
		ALBEDO = mix(vec3(0.32, 0.30, 0.29), vec3(0.92, 0.94, 0.96), v_data.w) * daylight;
		ALPHA = clamp(body * life * (0.40 * v_data.z + 0.78 * v_data.w), 0.0, 1.0);
	}
}
"""

const DEBRIS_SHADER := """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, shadows_disabled, fog_disabled;
// INSTANCE_CUSTOM = kind (0.0 charred drywall/wood chunk, 0.5 plaster/drywall dust drop, 1.0 glowing ember puff), seed, heat 0..1, alpha 0..1
uniform float daylight = 1.0;
varying flat vec4 v_data;
void vertex() {
	v_data = INSTANCE_CUSTOM;
}
void fragment() {
	if (v_data.x > 0.75) {
		float flicker = 0.72 + 0.28 * sin(TIME * 14.0 + v_data.y * 51.0);
		vec3 ecol = mix(vec3(1.15, 0.14, 0.02), vec3(2.85, 0.96, 0.22), clamp(v_data.z * flicker, 0.0, 1.0));
		ALBEDO = ecol;
		ALPHA = clamp(v_data.w * flicker, 0.0, 1.0);
	} else if (v_data.x > 0.35) {
		float tint = mix(0.76, 0.90, v_data.y);
		vec3 plaster_dust = vec3(tint, tint * 0.97, tint * 0.92) * daylight;
		ALBEDO = plaster_dust;
		ALPHA = clamp(v_data.w * 0.58, 0.0, 0.72);
	} else {
		float soot = mix(0.04, 0.14, v_data.y);
		vec3 charred_chunk = vec3(soot, soot * 0.94, soot * 0.88) * daylight;
		vec3 warm_edge = vec3(1.25, 0.22, 0.03) * clamp(v_data.z, 0.0, 1.0) * 0.35;
		ALBEDO = charred_chunk + warm_edge;
		ALPHA = clamp(v_data.w, 0.0, 1.0);
	}
}
"""

var world_data: WorldData = null
var fire_engine: Node = null
var destructible: Node = null
var audio_manager: Node = null
var tic_controller: Node = null
var ladders_controller: Node = null

var _clock: float = 0.0
var _poll: float = 0.0
var _rng := RandomNumberGenerator.new()

var _fan: Node3D = null
var _blades: Node3D = null
var _airflow: MultiMeshInstance3D = null
var _air_mat: ShaderMaterial = null
var _fan_out: bool = false
var _fan_dir: Vector3 = Vector3.FORWARD
var _fan_working: bool = false                   # in range, aimed at the building, and there is a fire incident
var _rpm: float = 0.0
var _air_level: float = 0.0
var _purge: float = 0.0                          # 0..1
var _purge_from: float = 1.0                     # smoke fill when the purge began
var _purge_address: String = ""
var _smoke_cleared: bool = false

var _spots: Array[Dictionary] = []               # {"name", "pos", "normal", "kind", "heat", "steam", "exposed", "seed"}
var _spot_mesh: MultiMeshInstance3D = null
var _spot_mat: ShaderMaterial = null
var _debris_mesh: MultiMeshInstance3D = null
var _debris_mat: ShaderMaterial = null
var _debris: Array[Dictionary] = []              # {"pos", "vel", "rot", "spin", "scale", "floor_y", "life", "max_life", "ember", "heat", "seed"}
var _debris_cursor: int = 0
var _vertical_vents: Array[Dictionary] = []      # {"pos", "area_m2", "trenched"}
var _ladders_scanned: bool = false
var _overhauling: bool = false
var _overhaul_address: String = ""
var _handled_address: String = ""                # this fire has had its overhaul, or was cleared away
var _overhaul_sec: float = 0.0
var _last_completion_pct: float = 0.0
var _last_report: Dictionary = {}


# =============================================================================
# SETUP
# =============================================================================

func setup(wd: WorldData, fire_engine_ref: Node, destructible_mgr: Node, audio_mgr: Node = null) -> void:
	name = "OverhaulAndVentilation"
	world_data = wd
	fire_engine = fire_engine_ref
	destructible = destructible_mgr
	audio_manager = audio_mgr
	if fire_engine != null and fire_engine.has_signal("structure_ignited") \
			and not fire_engine.is_connected("structure_ignited", _on_structure_ignited):
		fire_engine.connect("structure_ignited", _on_structure_ignited)
	if destructible != null and is_instance_valid(destructible):
		if destructible.has_signal("ceiling_pulled") and not destructible.is_connected("ceiling_pulled", _on_ceiling_pulled):
			destructible.connect("ceiling_pulled", _on_ceiling_pulled)
		if destructible.has_signal("wall_breached") and not destructible.is_connected("wall_breached", _on_wall_breached):
			destructible.connect("wall_breached", _on_wall_breached)
	if _fan == null:
		_build_fan()
		_build_airflow()
		_build_spot_mesh()
		_build_debris_mesh()


## TacticalToolsController: hot spots then show in the FLIR K65 without further wiring. Pass null to disconnect.
func set_tic_controller(tic: Node) -> void:
	_forget_tic_sources()
	tic_controller = tic


## LaddersAndVentilationController: vertical roof cuts link straight into FirePropagationEngine's NIST roof-vent model.
func set_ladders_controller(ladders: Node) -> void:
	if ladders_controller != null and is_instance_valid(ladders_controller) \
			and ladders_controller.has_signal("roof_vent_cut") \
			and ladders_controller.is_connected("roof_vent_cut", _on_roof_vent_cut):
		ladders_controller.disconnect("roof_vent_cut", _on_roof_vent_cut)
	ladders_controller = ladders
	if ladders_controller != null and is_instance_valid(ladders_controller) \
			and ladders_controller.has_signal("roof_vent_cut") \
			and not ladders_controller.is_connected("roof_vent_cut", _on_roof_vent_cut):
		ladders_controller.connect("roof_vent_cut", _on_roof_vent_cut)


func _build_fan() -> void:
	_fan = Node3D.new()
	_fan.name = "PPV_Fan"
	_fan.visible = false
	add_child(_fan)
	var model := _load_model(FAN_GLB)
	if model == null:
		model = _fallback_fan()
	_fan.add_child(model)
	_blades = model.find_child("FanBlades", true, false) as Node3D
	for n in _fan.find_children("*", "GeometryInstance3D", true, false):
		var gi := n as GeometryInstance3D
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gi.layers = VFX_LAYER
		gi.visibility_range_end = 140.0


func _load_model(path: String) -> Node3D:
	if ResourceLoader.exists(path):
		var ps := load(path) as PackedScene
		if ps != null:
			return ps.instantiate() as Node3D
	if FileAccess.file_exists(path):                 # on disk but not imported yet
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(path, st) == OK:
			return doc.generate_scene(st) as Node3D
	return null


## Plain stand-in with the same size, axis and node names, also two draws.
func _fallback_fan() -> Node3D:
	var root := Node3D.new()
	var tube := CylinderMesh.new()
	tube.top_radius = 0.258
	tube.bottom_radius = 0.258
	tube.height = 0.21
	tube.cap_top = false
	tube.cap_bottom = false
	var box := BoxMesh.new()
	box.size = Vector3.ONE
	var lay := Basis(Vector3.RIGHT, PI * 0.5)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.append_from(tube, 0, Transform3D(lay, Vector3(0.0, 0.37, -0.045)))
	for b: Array in [[Vector3(0.0, 0.33, 0.20), Vector3(0.22, 0.36, 0.20)], [Vector3(-0.29, 0.37, 0.06), Vector3(0.03, 0.74, 0.03)],
			[Vector3(0.29, 0.37, 0.06), Vector3(0.03, 0.74, 0.03)], [Vector3(0.0, 0.72, 0.06), Vector3(0.58, 0.03, 0.03)],
			[Vector3(0.0, 0.03, -0.12), Vector3(0.58, 0.06, 0.04)], [Vector3(0.0, 0.03, 0.25), Vector3(0.58, 0.06, 0.04)]]:
		st.append_from(box, 0, Transform3D(Basis.from_scale(b[1]), b[0]))
	root.add_child(_plain_mesh("Body", st.commit(), Color(0.80, 0.08, 0.06)))
	st = SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for k in range(7):
		var turn := Basis(Vector3.BACK, TAU * float(k) / 7.0) * Basis(Vector3.RIGHT, deg_to_rad(33.0))
		st.append_from(box, 0, Transform3D(turn * Basis.from_scale(Vector3(0.20, 0.08, 0.008)), turn * Vector3(0.13, 0.0, 0.0)))
	var blades := _plain_mesh("FanBlades", st.commit(), Color(0.16, 0.16, 0.17))
	blades.position = Vector3(0.0, 0.37, -0.045)
	root.add_child(blades)
	return root


func _plain_mesh(nm: String, mesh: Mesh, col: Color) -> MeshInstance3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = 0.45
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	var mi := MeshInstance3D.new()
	mi.name = nm
	mi.mesh = mesh
	mi.material_override = m
	return mi


func _effect(nm: String, count: int, code: String, bounds: AABB, parent: Node3D) -> MultiMeshInstance3D:
	var sh := Shader.new()
	sh.code = code
	var mat := ShaderMaterial.new()
	mat.shader = sh
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = QuadMesh.new()
	mm.instance_count = count
	var mi := MultiMeshInstance3D.new()
	mi.name = nm
	mi.multimesh = mm
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	mi.layers = VFX_LAYER
	mi.custom_aabb = bounds
	mi.visibility_range_end = 110.0
	mi.visible = false
	parent.add_child(mi)
	return mi


func _build_airflow() -> void:
	_airflow = _effect("PPV_Airflow", STREAKS, AIR_SHADER, AABB(Vector3(-1.6, -0.6, -18.0), Vector3(3.2, 2.4, 18.5)), _fan)
	_airflow.position = Vector3(0.0, 0.37, 0.0)
	_air_mat = _airflow.material_override as ShaderMaterial
	_rng.seed = 1313
	for i in range(STREAKS):
		_airflow.multimesh.set_instance_transform(i, Transform3D.IDENTITY)
		_airflow.multimesh.set_instance_custom_data(i, Color(_rng.randf(), _rng.randf(), sqrt(_rng.randf()), _rng.randf()))


func _build_spot_mesh() -> void:
	_spot_mesh = _effect("Overhaul_HotSpots", MAX_SPOTS * (1 + WISPS), SPOT_SHADER, AABB(Vector3(-14, -6, -14), Vector3(28, 12, 28)), self)
	_spot_mat = _spot_mesh.material_override as ShaderMaterial


func _build_debris_mesh() -> void:
	var sh := Shader.new()
	sh.code = DEBRIS_SHADER
	_debris_mat = ShaderMaterial.new()
	_debris_mat.shader = sh
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	var bm := BoxMesh.new()
	bm.size = Vector3(1.0, 1.0, 1.0)
	mm.mesh = bm
	mm.instance_count = DEBRIS_POOL
	mm.visible_instance_count = 0
	_debris_mesh = MultiMeshInstance3D.new()
	_debris_mesh.name = "Overhaul_CharDebrisAndEmbers"
	_debris_mesh.multimesh = mm
	_debris_mesh.material_override = _debris_mat
	_debris_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_debris_mesh.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	_debris_mesh.layers = VFX_LAYER
	_debris_mesh.custom_aabb = AABB(Vector3(-18, -6, -18), Vector3(36, 16, 36))
	_debris_mesh.visibility_range_end = 90.0
	_debris_mesh.visible = false
	add_child(_debris_mesh)
	_debris.clear()
	for _i in range(DEBRIS_POOL):
		_debris.append({"life": 0.0, "max_life": 1.0, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "rot": Vector3.ZERO,
			"spin": Vector3.ZERO, "scale": Vector3.ONE * 0.04, "floor_y": 0.0, "ember": false, "dust": false, "heat": 0.0, "seed": 0.0})


func _on_structure_ignited(_address: String, _pos: Vector3) -> void:
	_drop_overhaul()
	_vertical_vents.clear()
	_handled_address = ""
	_purge_address = ""


## Stows the fan and removes every hot spot. Emits nothing.
func clear_all() -> void:
	_handled_address = str(_status().get("address", ""))
	_drop_overhaul()
	_vertical_vents.clear()
	_stow_fan()
	_last_report = {}


func _drop_overhaul() -> void:
	_forget_tic_sources()
	_spots.clear()
	_overhauling = false
	_overhaul_address = ""
	_overhaul_sec = 0.0
	_last_completion_pct = 0.0
	if _spot_mesh != null:
		_spot_mesh.visible = false
	if _debris_mesh != null:
		for d: Dictionary in _debris:
			d["life"] = 0.0
		_debris_mesh.multimesh.visible_instance_count = 0
		_debris_mesh.visible = false


func _stow_fan() -> void:
	_fan_out = false
	_fan_working = false
	_send_airflow()
	_rpm = 0.0
	_air_level = 0.0
	_purge = 0.0
	_purge_address = ""
	_smoke_cleared = false
	if _fan != null:
		_fan.visible = false
		_airflow.visible = false
	_fan_audio()


# =============================================================================
# FIRE ENGINE ACCESS
# =============================================================================

func _status() -> Dictionary:
	if fire_engine == null or not is_instance_valid(fire_engine) or not fire_engine.has_method("get_fire_status"):
		return {}
	return fire_engine.call("get_fire_status")


## A fire that is burning or has been put out but not cleared away yet.
func _is_incident(st: Dictionary) -> bool:
	return str(st.get("address", "")) != "" and (bool(st.get("active", false)) or bool(st.get("extinguished", false)))


func _compartment() -> Dictionary:
	if fire_engine == null or not is_instance_valid(fire_engine) or not fire_engine.has_method("get_active_compartment_info"):
		return {}
	return fire_engine.call("get_active_compartment_info")


func _flat_local(info: Dictionary, p: Vector3) -> Vector2:
	var l := (info["frame"] as Transform3D).affine_inverse() * p
	return Vector2(l.x, l.z)


## Horizontal distance from the building's outside walls, 0 inside.
func _building_distance(info: Dictionary, p: Vector3) -> float:
	var outer: Rect2 = info["outer"]
	var q := _flat_local(info, p)
	return q.distance_to(q.clamp(outer.position, outer.end))


## Whether air blown from p along dir meets the building.
func _blows_at_building(info: Dictionary, p: Vector3, dir: Vector3) -> bool:
	var outer: Rect2 = (info["outer"] as Rect2).grow(0.3)
	var a := _flat_local(info, p)
	if outer.has_point(a):
		return true
	var b := _flat_local(info, p + dir * (PPV_RANGE_M + 4.0))
	var c: Array[Vector2] = [outer.position, Vector2(outer.end.x, outer.position.y), outer.end, Vector2(outer.position.x, outer.end.y)]
	for i in range(4):
		if Geometry2D.segment_intersects_segment(a, b, c[i], c[(i + 1) % 4]) != null:
			return true
	return false


func _has_gas_model() -> bool:
	return fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("set_ppv_airflow")


## What the fan is pushing into the building right now; zero unless it is running, in range and aimed at it.
func _send_airflow() -> void:
	if _has_gas_model():
		var flow := PPV_FLOW_M3S * clampf(_rpm / FAN_RPM, 0.0, 1.0) if _fan_out and _fan_working else 0.0
		fire_engine.call("set_ppv_airflow", flow, PPV_PRESSURE_PA)


## Smoke left in the rooms, 0..1.
func _smoke_level() -> float:
	var v: Dictionary = fire_engine.call("get_vvdc_state") if fire_engine.has_method("get_vvdc_state") else {}
	return clampf(float(v.get("density", 0.0)) * float(v.get("smoke_fill", 1.0)), 0.0, 1.0)


## A working fire makes smoke as fast as the fan moves it, so nothing is "cleared" until it is knocked down.
func _still_burning() -> bool:
	return float(_status().get("hrr_kw", 0.0)) > WORKING_FIRE_KW


## For a fire engine without a gas model: this works on its smoke level and on the public `cells`. Smoke only ever goes down.
func _ventilate(smoke_cap: float, dt: float) -> void:
	if "_smoke_fill" in fire_engine:
		fire_engine.set("_smoke_fill", minf(float(fire_engine.get("_smoke_fill")), smoke_cap))
	if not "cells" in fire_engine:
		return
	var cool := 1.0 - exp(-dt * 0.20)
	for c: Dictionary in fire_engine.get("cells"):
		if int(c.get("layer", 0)) != 0:
			continue                                     # the attic has to be opened up; a fan at the door does not reach it
		var t := float(c["temp_c"])
		if t > AMBIENT_C:
			c["temp_c"] = lerpf(t, AMBIENT_C, cool * (0.25 if bool(c.get("burning", false)) else 1.0))


## Soaks everything within `radius`. An infinite radius covers the whole compartment.
func _soak(at: Vector3, radius: float) -> void:
	if fire_engine == null or not is_instance_valid(fire_engine) or not "cells" in fire_engine:
		return
	for c: Dictionary in fire_engine.get("cells"):
		if (c["pos"] as Vector3).distance_to(at) > radius:
			continue
		c["wetness"] = 1.0
		c["intensity"] = 0.0                             # the next simulation step takes it from here
		c["temp_c"] = minf(float(c["temp_c"]), 90.0)


# =============================================================================
# PPV FAN
# =============================================================================

## Sets the fan down in front of the player, or picks it up when they stand next to it.
## Returns {"ok", "consumed", "did": "deployed" | "picked_up" | "", "pos", "dir", "msg"}.
func deploy_or_pickup_ppv(player_pos: Vector3, aim_dir: Vector3) -> Dictionary:
	var out := {"ok": false, "consumed": false, "did": "", "pos": Vector3.ZERO, "dir": Vector3.ZERO, "msg": ""}
	if _fan == null:
		return out
	if _fan_out:
		out["pos"] = _fan.global_position
		out["dir"] = _fan_dir
		if not _near_fan(player_pos):
			out["msg"] = "PPV FAN ALREADY SET UP %.0f m AWAY" % player_pos.distance_to(_fan.global_position)
			return out
		_stow_fan()
		_sound("play_coupling_click")
		out.merge({"ok": true, "consumed": true, "did": "picked_up", "msg": "PPV FAN SHUT DOWN & STOWED"}, true)
		return out

	var flat := Vector3(aim_dir.x, 0.0, aim_dir.z)
	if flat.length_squared() < 1e-4:
		out["msg"] = "AIM AT THE DOORWAY TO SET UP THE PPV FAN"
		return out
	var dir := flat.normalized()
	var at := player_pos + dir * _free_distance(player_pos, dir)
	var ground := _ground(at, player_pos.y)
	at.y = ground["y"]
	dir = _aim_assist(at, dir)
	var up: Vector3 = ground["normal"]
	_fan_dir = dir
	_fan_out = true
	_rpm = 0.0
	_purge = 0.0
	_purge_address = ""
	_fan.global_transform = Transform3D(Basis.looking_at((dir - up * dir.dot(up)).normalized(), up), at)
	_fan.visible = true
	_check_fan_position()
	_sound("play_coupling_click")
	ppv_deployed.emit(at, dir)
	out.merge({"ok": true, "consumed": true, "did": "deployed", "pos": at, "dir": dir,
		"msg": "PPV FAN RUNNING — PRESSURIZING THE STRUCTURE" if _fan_working else "PPV FAN IDLING — FACE THE FIRE BUILDING WITHIN 14 m"}, true)
	return out


## [E] handler: acts only where get_prompt_for_player() offers something, so it never steals the key elsewhere.
func interact(player_pos: Vector3, aim_dir: Vector3) -> Dictionary:
	if not bool(get_prompt_for_player(player_pos)["found"]):
		return {"ok": false, "consumed": false, "did": "", "msg": ""}
	return deploy_or_pickup_ppv(player_pos, aim_dir)


func get_prompt_for_player(player_pos: Vector3) -> Dictionary:
	if _fan_out:
		if _near_fan(player_pos):
			return {"found": true, "prompt": "[E] Shut Down & Pick Up PPV Fan", "kind": "ppv_pickup"}
	elif _fan != null and _is_incident(_status()):
		var info := _compartment()
		if not info.is_empty():
			var d := _building_distance(info, player_pos)
			if d > 1.0 and d <= PPV_RANGE_M and absf(player_pos.y - float(info["floor_y"])) < 4.0:
				return {"found": true, "prompt": "[E] Set Up PPV Fan (Face the Doorway)", "kind": "ppv_deploy"}
	return {"found": false, "prompt": "", "kind": ""}


func get_ppv_status() -> Dictionary:
	var roof_area := _total_roof_vent_area()
	return {
		"deployed": _fan_out, "working": _fan_working, "pos": _fan.global_position if _fan_out else Vector3.ZERO, "dir": _fan_dir,
		"rpm": _rpm, "purge_pct": _purge * 100.0, "smoke_cleared": _smoke_cleared,
		"vertical_vents": _vertical_vents.size(), "roof_vent_area_m2": roof_area,
		"coordinated_vent": _fan_out and _fan_working and roof_area > 0.1,
	}


## Links a vertical roof ventilation cut directly into FirePropagationEngine's NIST roof-vent opening.
## Idempotent within 0.6 m so it safely cooperates with ladders_and_ventilation.gd without double-counting area.
func register_vertical_vent_cut(world_pos: Vector3, area_m2: float = ROOF_VENT_AREA_M2) -> Dictionary:
	var out := {"ok": false, "linked": false, "area_m2": 0.0, "total_roof_area_m2": _total_roof_vent_area(), "msg": ""}
	if area_m2 <= 0.0:
		return out
	for v: Dictionary in _vertical_vents:
		if (v["pos"] as Vector3).distance_to(world_pos) < 0.6:
			out["ok"] = true
			out["linked"] = true
			out["area_m2"] = float(v["area_m2"])
			out["msg"] = "Roof vent already linked to NIST zone model"
			return out
	var info := _compartment()
	var near_fire := not info.is_empty() and _is_incident(_status()) and _building_distance(info, world_pos) <= 3.5
	var rec := {"pos": world_pos, "area_m2": area_m2, "trenched": false}
	_vertical_vents.append(rec)
	if near_fire and fire_engine != null and is_instance_valid(fire_engine):
		if fire_engine.has_method("register_roof_ventilation"):
			fire_engine.call("register_roof_ventilation", world_pos, area_m2)
			out["linked"] = true
		elif "_smoke_fill" in fire_engine:
			fire_engine.set("_smoke_fill", float(fire_engine.get("_smoke_fill")) * 0.55)
			out["linked"] = true
	var total := _total_roof_vent_area()
	out["ok"] = true
	out["area_m2"] = area_m2
	out["total_roof_area_m2"] = total
	out["msg"] = "VERTICAL ROOF VENT LINKED (%.1f m² NIST EXHAUST)" % total if bool(out["linked"]) else "Roof vent recorded (no active compartment below)"
	if bool(out["linked"]):
		vertical_vent_linked.emit(world_pos, area_m2, total)
	return out


func get_ventilation_status() -> Dictionary:
	var ppv := get_ppv_status()
	ppv["smoke_level"] = _smoke_level() if _has_gas_model() else (1.0 - _purge)
	return ppv


func _total_roof_vent_area() -> float:
	var total := 0.0
	for v: Dictionary in _vertical_vents:
		total += float(v["area_m2"])
	return total


func _on_roof_vent_cut(world_pos: Vector3, _building_id: String) -> void:
	var cut_area := ROOF_VENT_AREA_M2
	if ladders_controller != null and is_instance_valid(ladders_controller) and ladders_controller.has_method("get_last_vent_area_m2"):
		var reported := float(ladders_controller.call("get_last_vent_area_m2"))
		if reported > 0.1:
			cut_area = reported
	register_vertical_vent_cut(world_pos, cut_area)


func _on_ceiling_pulled(world_pos: Vector3, _building_id: String) -> void:
	_spawn_plaster_dust_drop(world_pos, Vector3.DOWN, 14)
	_expose_pockets_near(world_pos, PULL_EXPOSE_RANGE_M, "ceiling")
	# Coordinated vertical + interior ventilation: pulling ceiling directly under a roof vent opens attic exhaust!
	for v: Dictionary in _vertical_vents:
		var vp: Vector3 = v["pos"]
		if Vector2(vp.x - world_pos.x, vp.z - world_pos.z).length() <= 3.5 and not bool(v["trenched"]):
			v["trenched"] = true
			if fire_engine != null and is_instance_valid(fire_engine) and "cells" in fire_engine:
				for c: Dictionary in fire_engine.get("cells"):
					if int(c.get("layer", 0)) == 1 and Vector2((c["pos"] as Vector3).x - world_pos.x, (c["pos"] as Vector3).z - world_pos.z).length() <= 3.2:
						c["open"] = true


func _on_wall_breached(world_pos: Vector3, _building_id: String) -> void:
	_spawn_plaster_dust_drop(world_pos, Vector3.UP * 0.15, 10)
	_expose_pockets_near(world_pos, PULL_EXPOSE_RANGE_M, "wall")


func _discover_ladders_controller() -> void:
	if _ladders_scanned or ladders_controller != null or not is_inside_tree():
		return
	_ladders_scanned = true
	var p := get_parent()
	if p == null:
		return
	for ch: Node in p.get_children():
		if ch != self and ch.has_signal("roof_vent_cut"):
			set_ladders_controller(ch)
			return


func _near_fan(p: Vector3) -> bool:
	return p.distance_to(_fan.global_position) <= PICKUP_RANGE_M


## Stops short of a wall or vehicle in front of the player.
func _free_distance(from: Vector3, dir: Vector3) -> float:
	var hit := _ray(from + Vector3.UP * 0.5, from + Vector3.UP * 0.5 + dir * (DEPLOY_DIST_M + 0.4), SOLID_MASK)
	if hit.is_empty():
		return DEPLOY_DIST_M
	return clampf(Vector2(hit["position"].x - from.x, hit["position"].z - from.z).length() - 0.4, 0.5, DEPLOY_DIST_M)


## Rendered pavement and porches can sit above the DEM, so a collider near the player's feet wins.
func _ground(at: Vector3, feet_y: float) -> Dictionary:
	var hit := _ray(Vector3(at.x, feet_y + 0.9, at.z), Vector3(at.x, feet_y - 2.5, at.z), GROUND_MASK)
	var y := feet_y
	var n := Vector3.UP
	if not hit.is_empty():
		y = (hit["position"] as Vector3).y
		n = hit["normal"]
	elif world_data != null:
		y = world_data.sample_height(at.x, at.z)
		n = world_data.sample_normal(at.x, at.z)
	return {"y": y, "normal": n if n.y > 0.88 else Vector3.UP}


func _aim_assist(from: Vector3, dir: Vector3) -> Vector3:
	var info := _compartment()
	if info.is_empty() or not _is_incident(_status()) or _building_distance(info, from) > PPV_RANGE_M:
		return dir
	var target := (info["frame"] as Transform3D).origin
	if destructible != null and is_instance_valid(destructible) and destructible.has_method("get_entry_door_near"):
		var door: Dictionary = destructible.call("get_entry_door_near", target)
		if bool(door["found"]):
			target = door["pos"]
	var to := Vector3(target.x - from.x, 0.0, target.z - from.z)
	if to.length() < 0.8 or dir.angle_to(to.normalized()) > deg_to_rad(AIM_ASSIST_DEG):
		return dir
	return to.normalized()


func _check_fan_position() -> void:
	_fan_working = false
	var st := _status()
	if not _fan_out or not _is_incident(st):
		return
	var info := _compartment()
	if info.is_empty():
		return
	var d := _building_distance(info, _fan.global_position)
	_fan_working = d <= PPV_RANGE_M and _blows_at_building(info, _fan.global_position, _fan_dir)
	if _fan_working:
		_air_mat.set_shader_parameter("reach", clampf(d + 2.5, 5.0, 16.0))


func _step_fan(dt: float) -> void:
	if not _fan_out:
		return
	_rpm = move_toward(_rpm, FAN_RPM if _fan_working else IDLE_RPM, FAN_RPM / SPOOL_SEC * dt)
	if _blades != null:
		# The governor hunts a little. At exactly 1,800 RPM seven blades would freeze into a pattern at 60 FPS
		_blades.rotate_object_local(Vector3.BACK, fmod(_rpm * (1.0 + 0.013 * sin(_clock * 1.7)) / 60.0 * TAU * dt, TAU))
	_air_level = move_toward(_air_level, 1.0 if _fan_working else 0.0, dt / 1.5)
	_airflow.visible = _air_level > 0.01
	_air_mat.set_shader_parameter("strength", _air_level)
	_fan_audio()
	_send_airflow()
	if not _fan_working:
		return

	var address := str(_status().get("address", ""))
	if address != _purge_address:
		_purge_address = address
		_purge = 0.0
		_smoke_cleared = false
		_purge_from = clampf(float(fire_engine.get("_smoke_fill")), 0.0, 1.0) if "_smoke_fill" in fire_engine else 1.0
		if _has_gas_model():
			_purge_from = _smoke_level()
	if _has_gas_model():
		var left := _smoke_level()
		_purge_from = maxf(_purge_from, left)
		# A fire that has only just started has made no smoke to clear yet
		if _purge_from > CLEAR_SMOKE and not _still_burning():
			_purge = clampf((_purge_from - left) / (_purge_from - CLEAR_SMOKE), 0.0, 1.0)
	else:
		var vent_boost := 1.45 if not _vertical_vents.is_empty() else 1.0
		_purge = minf(_purge + dt * vent_boost / PURGE_SEC, 1.0)
		_ventilate(_purge_from * (1.0 - _purge), dt)
	if _purge >= 1.0 and not _smoke_cleared:
		_smoke_cleared = true
		smoke_cleared_by_ppv.emit(address)


func _fan_audio() -> void:
	if audio_manager == null or not is_instance_valid(audio_manager) or not audio_manager.has_method("set_ppv_fan_audio"):
		return
	var dist := 999.0
	if _fan_out and is_inside_tree():
		var cam := get_viewport().get_camera_3d()
		dist = cam.global_position.distance_to(_fan.global_position) if cam != null else 10.0
	audio_manager.call("set_ppv_fan_audio", _fan_out, dist)


func _sound(method: String) -> void:
	if audio_manager != null and is_instance_valid(audio_manager) and audio_manager.has_method(method):
		audio_manager.call(method)


# =============================================================================
# OVERHAUL
# =============================================================================

## Hides hot spots in the burned compartment. Runs by itself at 82 % knockdown; calling it again during an overhaul changes nothing.
func start_overhaul_for_active_fire() -> Dictionary:
	if _overhauling:
		return {"ok": true, "address": _overhaul_address, "count": get_remaining_hotspots()}
	var st := _status()
	var info := _compartment()
	if _spot_mesh == null or not _is_incident(st) or info.is_empty():
		return {"ok": false, "address": "", "count": 0}
	_drop_overhaul()
	_overhaul_address = str(st["address"])
	_handled_address = _overhaul_address
	_overhauling = true
	_rng.seed = hash(_overhaul_address)
	_place_spots(info)
	if _spots.is_empty():
		_place_fallback_spot(info)
	_spot_mesh.global_position = (info["frame"] as Transform3D).origin
	_spot_mesh.visible = true
	if _debris_mesh != null:
		_debris_mesh.global_position = _spot_mesh.global_position
	_refresh_exposure()
	_draw_spots()
	_sync_tic()
	overhaul_started.emit(_overhaul_address, _spots.size())
	return {"ok": true, "address": _overhaul_address, "count": _spots.size()}


func is_overhaul_active() -> bool:
	return _overhauling


func get_remaining_hotspots() -> int:
	var n := 0
	for s in _spots:
		n += int(float(s["heat"]) > 0.0)
	return n


func get_overhaul_completion_pct() -> float:
	if _spots.is_empty():
		return 100.0 if (not _overhauling and not _last_report.is_empty()) else 0.0
	var rem_heat := 0.0
	var rem_count := 0
	for s: Dictionary in _spots:
		var h := clampf(float(s["heat"]), 0.0, 1.0)
		rem_heat += h
		if h > 0.0:
			rem_count += 1
	if rem_count == 0:
		return 100.0
	var pct := clampf((1.0 - rem_heat / float(_spots.size())) * 100.0, 0.0, 99.5)
	return pct


func get_overhaul_status() -> Dictionary:
	var rem := get_remaining_hotspots()
	var exposed_cnt := 0
	var rekindle_hazard_cnt := 0
	var max_rk_risk := 0.0
	var pockets: Array[Dictionary] = []
	for s: Dictionary in _spots:
		if bool(s["exposed"]):
			exposed_cnt += 1
		var h := float(s["heat"])
		var tc := float(s.get("temp_c", lerpf(AMBIENT_C, HOTSPOT_C, h) if h > 0.0 else AMBIENT_C))
		var rk := float(s.get("rekindle_risk", 0.0))
		if tc > REKINDLE_TEMP_C and h > 0.0:
			rekindle_hazard_cnt += 1
		max_rk_risk = maxf(max_rk_risk, rk)
		var tic_sig := compute_tic_signature(tc, bool(s["exposed"]), str(s.get("void_type", "attic_pocket")))
		pockets.append({
			"name": s["name"], "surface": s["kind"], "void_type": str(s.get("void_type", "attic_pocket")),
			"exposed": bool(s["exposed"]), "heat": h, "temp_c": tc,
			"tic_temp_c": float(tic_sig["tic_temp_c"]), "tic_signature": str(tic_sig["tic_signature"]),
			"wetness": float(s.get("wetness", 0.0)), "rekindle_risk": rk,
			"above_rekindle_threshold": tc > REKINDLE_TEMP_C and h > 0.0,
		})
	return {
		"active": _overhauling, "address": _overhaul_address, "total": _spots.size(), "remaining": rem,
		"extinguished": _spots.size() - rem, "exposed_count": exposed_cnt,
		"rekindle_hazard_count": rekindle_hazard_cnt, "max_rekindle_risk": max_rk_risk,
		"rekindle_threshold_c": REKINDLE_TEMP_C,
		"completion_pct": get_overhaul_completion_pct(), "elapsed_sec": _overhaul_sec, "pockets": pockets,
	}


## Summary of live rekindle risk across all overhaul voids (pockets left above 180 C un-cooled).
func get_rekindle_risk_summary() -> Dictionary:
	var count_hot := 0
	var max_temp := AMBIENT_C
	var max_risk := 0.0
	var worst_name := ""
	for s: Dictionary in _spots:
		var tc := float(s.get("temp_c", AMBIENT_C))
		var rk := float(s.get("rekindle_risk", 0.0))
		if float(s["heat"]) > 0.0 and tc > REKINDLE_TEMP_C:
			count_hot += 1
		if tc > max_temp:
			max_temp = tc
			worst_name = str(s["name"])
		max_risk = maxf(max_risk, rk)
	return {
		"hazard_count": count_hot,
		"max_temp_c": max_temp,
		"max_rekindle_risk": max_risk,
		"worst_pocket": worst_name,
		"rekindle_threshold_c": REKINDLE_TEMP_C,
		"safe": count_hot == 0,
	}


## Pure FLIR K65 TIC signature model for concealed vs exposed smoldering attic pockets, pipe chases & void spaces.
static func compute_tic_signature(temp_c: float, exposed: bool, void_type: String = "attic_pocket") -> Dictionary:
	if temp_c <= AMBIENT_C + 8.0:
		return {"hot": false, "tic_temp_c": AMBIENT_C, "radius_m": 0.4, "tic_signature": "AMBIENT_COLD", "rekindle_hazard": false}
	var tic_tc: float = temp_c
	var rad: float = 0.68
	var sig: String = "EXPOSED_SMOLDER_CORE"
	if not exposed:
		# Gypsum/lath-and-plaster conducts a softer, wider thermal bleed halo to the TIC before the void is pulled open
		tic_tc = clampf(AMBIENT_C + (temp_c - AMBIENT_C) * 0.58, AMBIENT_C + 15.0, 265.0)
		rad = 0.78 if void_type == "pipe_chase" else 0.95
		sig = "CONCEALED_PIPE_CHASE_BLEED" if void_type == "pipe_chase" else "CONCEALED_THERMAL_BLEED"
	else:
		# Opening a hot pocket exposes direct glowing embers (+oxygen flare) to the TIC lens
		tic_tc = temp_c + (45.0 if temp_c > REKINDLE_TEMP_C else 10.0)
		rad = 0.64 if void_type == "pipe_chase" else 0.70
		sig = "EXPOSED_SMOLDER_CORE"
	return {
		"hot": true,
		"tic_temp_c": tic_tc,
		"core_temp_c": temp_c,
		"radius_m": rad,
		"tic_signature": sig,
		"rekindle_hazard": temp_c > REKINDLE_TEMP_C,
	}


## Pure systematic overhaul rekindle physics: pockets left un-cooled above 180 C self-heat and risk flare-up!
## Pockets cooled below 180 C stabilize and cool down safely with zero rekindle risk.
static func step_hotspot_rekindle(temp_c: float, exposed: bool, wetness: float, idle_sec: float, dt: float) -> Dictionary:
	var dt_c: float = maxf(dt, 0.0)
	var wet: float = clampf(wetness, 0.0, 1.0)
	if temp_c <= REKINDLE_TEMP_C:
		var cooled_t: float = maxf(AMBIENT_C, temp_c - (1.8 + 4.5 * wet) * dt_c)
		return {
			"temp_c": cooled_t,
			"wetness": wet,
			"rekindle_risk": 0.0,
			"above_rekindle_threshold": false,
			"rekindled": false,
		}
	# Above 180 C: residual smoldering wood/insulation evaporates surface moisture and self-heats if left un-cooled
	var evap: float = 0.035 * clampf((temp_c - 100.0) / 200.0, 0.1, 2.0) * dt_c
	var new_wet: float = maxf(0.0, wet - evap)
	var new_temp: float = temp_c
	var risk: float = 0.0
	var rekindled: bool = false
	if new_wet >= 0.65:
		# Heavily soaked pockets cool down instead of rekindling
		new_temp = maxf(COLD_SAFE_TEMP_C, temp_c - 9.0 * new_wet * dt_c)
		risk = clampf((new_temp - REKINDLE_TEMP_C) / 300.0 * (1.0 - new_wet), 0.0, 0.15)
	else:
		var margin: float = clampf((temp_c - REKINDLE_TEMP_C) / (REKINDLE_IGNITE_TEMP_C - REKINDLE_TEMP_C), 0.06, 1.4)
		var oxy_mult: float = 1.65 if exposed else 1.0
		var heat_rate: float = (8.2 if exposed else 4.2) * (1.0 - new_wet * 0.85)
		if idle_sec >= REKINDLE_GRACE_SEC:
			new_temp = minf(HOTSPOT_C + 35.0, temp_c + heat_rate * dt_c)
		risk = clampf(margin * 0.42 + clampf(idle_sec / 35.0, 0.0, 0.65) * oxy_mult * (1.0 - new_wet * 0.7), 0.06, 1.0)
		rekindled = idle_sec >= REKINDLE_GRACE_SEC and new_temp >= REKINDLE_IGNITE_TEMP_C and risk >= 0.85
	return {
		"temp_c": new_temp,
		"wetness": new_wet,
		"rekindle_risk": risk,
		"above_rekindle_threshold": new_temp > REKINDLE_TEMP_C,
		"rekindled": rekindled,
	}


## Filled in by the last overhaul_complete: {"address", "hotspots", "seconds", "bonus_points", "completion_pct"}.
func get_last_overhaul_report() -> Dictionary:
	return _last_report


## Same "pos", "temp_c" and "name" keys as the victim signatures, for the spots that are still hot.
func get_overhaul_heat_signatures() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for s in _spots:
		var heat := float(s["heat"])
		if heat > 0.0:
			var exposed := bool(s["exposed"])
			var vtype := str(s.get("void_type", "attic_pocket"))
			var core_tc := float(s.get("temp_c", lerpf(AMBIENT_C, HOTSPOT_C, heat)))
			var sig := compute_tic_signature(core_tc, exposed, vtype)
			var flicker := 6.0 * sin(_clock * 2.3 + float(s["seed"]) * 9.0)
			out.append({
				"pos": s["pos"],
				"temp_c": float(sig["tic_temp_c"]) + flicker,
				"core_temp_c": core_tc,
				"radius_m": float(sig["radius_m"]),
				"name": s["name"],
				"kind": "overhaul_hotspot",
				"surface": s["kind"],
				"void_type": vtype,
				"tic_signature": str(sig["tic_signature"]),
				"rekindle_risk": float(s.get("rekindle_risk", 0.0)),
				"rekindle_hazard": bool(sig["rekindle_hazard"]),
				"concealed": not exposed,
			})
	return out


## Axe, halligan, pike pole or New York hook landing at pos. Returns {"hit", "extinguished", "exposed", "remaining", "completion_pct", "label", ...}.
func on_tool_hit(pos: Vector3, tool_id: String) -> Dictionary:
	var out := {"hit": false, "extinguished": false, "exposed": false, "dust_dropped": false,
		"void_type": "", "temp_c": AMBIENT_C, "rekindle_risk": 0.0,
		"remaining": get_remaining_hotspots(), "completion_pct": get_overhaul_completion_pct(), "label": ""}
	if not _overhauling or not TOOL_BITE.has(tool_id):
		return out
	var is_pull_tool := tool_id in PULL_TOOLS
	var reach := PULL_EXPOSE_RANGE_M if is_pull_tool else TOOL_RANGE_M
	var best := -1
	var best_d := reach
	for i in range(_spots.size()):
		var d := (_spots[i]["pos"] as Vector3).distance_to(pos)
		if float(_spots[i]["heat"]) > 0.0 and d <= best_d:
			best_d = d
			best = i
	if best < 0:
		return out
	_refresh_exposure()                                  # this very blow may have opened the wall/ceiling
	var spot := _spots[best]
	var was_exposed := bool(spot["exposed"])
	var vtype := str(spot.get("void_type", "attic_pocket"))
	var vlabel := str(VOID_LABELS.get(vtype, "Void Space")).to_upper()
	# Pulling plaster/drywall with New York Hook or Pike Pole cleanly strips & exposes hidden attic / pipe chase / void pockets!
	if not was_exposed and is_pull_tool:
		spot["exposed"] = true
		out["exposed"] = true
		out["dust_dropped"] = true
		_spawn_plaster_dust_drop(spot["pos"], spot["normal"], 18)
		_spawn_overhaul_debris(spot["pos"], spot["normal"], float(spot["heat"]), true)
		hotspot_exposed.emit(spot["pos"], vtype, str(spot["name"]), float(spot.get("temp_c", HOTSPOT_C)))
	else:
		if is_pull_tool:
			out["dust_dropped"] = true
			_spawn_plaster_dust_drop(spot["pos"], spot["normal"], 8)
		_spawn_overhaul_debris(spot["pos"], spot["normal"], float(spot["heat"]), false)
	out["hit"] = true
	spot["idle_sec"] = 0.0
	var bite := float(TOOL_BITE[tool_id])
	if bool(spot["exposed"]):
		bite = 0.85 if (was_exposed and is_pull_tool) else (bite * 2.0 if was_exposed else bite)
	out["extinguished"] = _cool(best, bite, 0.0)
	var rem := get_remaining_hotspots()
	var pct := get_overhaul_completion_pct()
	var cur_tc := float(spot.get("temp_c", AMBIENT_C))
	out["remaining"] = rem
	out["completion_pct"] = pct
	out["void_type"] = vtype
	out["temp_c"] = cur_tc
	out["rekindle_risk"] = float(spot.get("rekindle_risk", 0.0))
	if bool(out["extinguished"]):
		out["label"] = "OVERHAUL 100%% — ALL VOIDS COLD (<%.0f C)" % REKINDLE_TEMP_C if rem == 0 \
			else "%s OVERHAULED (%d%%) — %d LEFT" % [vlabel, roundi(pct), rem]
	elif bool(out["exposed"]):
		out["label"] = "PLASTER PULLED — SMOLDERING %s EXPOSED (%.0f C > 180 C REKINDLE RISK)! COOL OR RAKE" % [vlabel, cur_tc]
	else:
		out["label"] = "%s OPENED (%.0f C, %d%%) — COOL BELOW 180 C TO PREVENT REKINDLE" % [vlabel, cur_tc, roundi(pct)]
	_sync_tic()
	return out


## Water landing at pos. Call it every frame the stream lands.
func on_water_hit(pos: Vector3, psi: float, dt: float) -> Dictionary:
	var out := {"hit": false, "extinguished": false, "remaining": get_remaining_hotspots(), "completion_pct": get_overhaul_completion_pct()}
	if not _overhauling or psi < 8.0 or dt <= 0.0:
		return out
	for i in range(_spots.size()):
		if not _overhauling:
			break                                        # that was the last one, and a listener may have cleared everything
		var d := (_spots[i]["pos"] as Vector3).distance_to(pos)
		if float(_spots[i]["heat"]) <= 0.0 or d > WATER_RANGE_M:
			continue
		out["hit"] = true
		var exposed := bool(_spots[i]["exposed"])
		# Exposed ember pockets quench rapidly to steaming wet black charcoal; intact drywall blocks most water penetration
		var rate := clampf(psi / 100.0, 0.2, 1.6) * (1.85 if exposed else 0.45) * (1.0 - 0.5 * d / WATER_RANGE_M)
		var wet_add := clampf(psi / 100.0, 0.3, 1.5) * (1.35 if exposed else 0.28) * dt
		_spots[i]["idle_sec"] = 0.0
		_spots[i]["steam"] = maxf(float(_spots[i]["steam"]), 0.85 if exposed else 0.55)
		if _cool(i, rate * dt, wet_add):
			out["extinguished"] = true
			_spawn_overhaul_debris(_spots[i]["pos"], _spots[i]["normal"], 0.15, false)
	out["remaining"] = get_remaining_hotspots()
	out["completion_pct"] = get_overhaul_completion_pct()
	return out


## Returns true when this put the spot out (cooled safely below 180 C rekindle threshold).
func _cool(i: int, amount: float, wet_gain: float = 0.0) -> bool:
	var s := _spots[i]
	var new_heat := maxf(float(s["heat"]) - amount, 0.0)
	s["heat"] = new_heat
	s["wetness"] = clampf(float(s.get("wetness", 0.0)) + wet_gain, 0.0, 1.0)
	s["idle_sec"] = 0.0
	var new_tc := lerpf(AMBIENT_C, HOTSPOT_C, new_heat)
	s["temp_c"] = new_tc
	if new_tc <= REKINDLE_TEMP_C:
		s["rekindle_risk"] = 0.0
		s["rekindle_warned"] = false
	var pct := get_overhaul_completion_pct()
	if new_heat > 0.02:
		if absf(pct - _last_completion_pct) >= 1.0:
			_last_completion_pct = pct
			overhaul_progress_changed.emit(pct, get_remaining_hotspots(), _spots.size())
		return false
	s["heat"] = 0.0
	s["temp_c"] = minf(new_tc, 72.0)
	s["wetness"] = maxf(float(s["wetness"]), 0.85)
	s["rekindle_risk"] = 0.0
	s["rekindle_warned"] = false
	s["steam"] = 1.0
	_soak(s["pos"], 2.4)
	_sync_tic()
	var left := get_remaining_hotspots()
	_last_completion_pct = get_overhaul_completion_pct()
	overhaul_progress_changed.emit(_last_completion_pct, left, _spots.size())
	if left == 0:
		_overhauling = false
		_soak(s["pos"], INF)
		_last_report = {
			"address": _overhaul_address, "hotspots": _spots.size(), "seconds": _overhaul_sec,
			"bonus_points": OVERHAUL_BONUS, "completion_pct": 100.0, "rekindle_safe": true,
		}
	hotspot_extinguished.emit(left)
	if left == 0:
		overhaul_complete.emit(str(_last_report.get("address", _overhaul_address)))
	return true


func _expose_pockets_near(world_pos: Vector3, radius_m: float, surface_hint: String) -> void:
	if not _overhauling:
		return
	var changed := false
	for s: Dictionary in _spots:
		if bool(s["exposed"]) or float(s["heat"]) <= 0.0:
			continue
		if (s["pos"] as Vector3).distance_to(world_pos) <= radius_m:
			if surface_hint == "" or str(s["kind"]) == surface_hint or (s["pos"] as Vector3).distance_to(world_pos) <= 1.2:
				s["exposed"] = true
				changed = true
				_spawn_plaster_dust_drop(s["pos"], s["normal"], 16)
				_spawn_overhaul_debris(s["pos"], s["normal"], float(s["heat"]), true)
				hotspot_exposed.emit(s["pos"], str(s.get("void_type", "attic_pocket")), str(s["name"]), float(s.get("temp_c", HOTSPOT_C)))
	if changed:
		_sync_tic()


## Realistic falling plaster / gypsum drywall dust drop cloud when pulling ceilings, pipe chases or void spaces.
func _spawn_plaster_dust_drop(world_pos: Vector3, normal: Vector3, count: int = 16) -> void:
	if _debris_mesh == null:
		return
	var info := _compartment()
	var floor_y := float(info.get("floor_y", world_pos.y - 2.4))
	for _k in range(count):
		var d: Dictionary = _debris[_debris_cursor]
		_debris_cursor = (_debris_cursor + 1) % DEBRIS_POOL
		var spread := Vector3(_rng.randf_range(-0.48, 0.48), _rng.randf_range(-0.10, 0.08), _rng.randf_range(-0.48, 0.48))
		d["pos"] = world_pos + normal * 0.06 + spread
		d["vel"] = normal * _rng.randf_range(0.18, 0.65) + Vector3(_rng.randf_range(-0.52, 0.52), _rng.randf_range(-0.65, -0.10), _rng.randf_range(-0.52, 0.52))
		var sc := _rng.randf_range(0.08, 0.22)
		d["scale"] = Vector3(sc, sc * 0.75, sc)
		d["max_life"] = _rng.randf_range(1.9, 3.2)
		d["life"] = float(d["max_life"])
		d["rot"] = Vector3(_rng.randf_range(0.0, TAU), _rng.randf_range(0.0, TAU), _rng.randf_range(0.0, TAU))
		d["spin"] = Vector3(_rng.randf_range(-1.4, 1.4), _rng.randf_range(-1.4, 1.4), _rng.randf_range(-1.4, 1.4))
		d["floor_y"] = floor_y + 0.03
		d["ember"] = false
		d["dust"] = true
		d["heat"] = 0.0
		d["seed"] = _rng.randf()


func _spawn_overhaul_debris(world_pos: Vector3, normal: Vector3, heat: float, exposed_burst: bool) -> void:
	if _debris_mesh == null:
		return
	var info := _compartment()
	var floor_y := float(info.get("floor_y", world_pos.y - 2.4))
	var chunks := 9 if exposed_burst else 5
	var embers := 12 if (exposed_burst and heat > 0.1) else (6 if heat > 0.1 else 0)
	for k in range(chunks + embers):
		var d: Dictionary = _debris[_debris_cursor]
		_debris_cursor = (_debris_cursor + 1) % DEBRIS_POOL
		var is_ember := k >= chunks
		var spread := Vector3(_rng.randf_range(-0.32, 0.32), _rng.randf_range(-0.12, 0.12), _rng.randf_range(-0.32, 0.32))
		d["pos"] = world_pos + normal * 0.08 + spread
		if is_ember:
			d["vel"] = normal * _rng.randf_range(0.55, 1.55) + Vector3(_rng.randf_range(-0.75, 0.75), _rng.randf_range(0.15, 1.10), _rng.randf_range(-0.75, 0.75))
			d["scale"] = Vector3.ONE * _rng.randf_range(0.014, 0.032)
			d["max_life"] = _rng.randf_range(0.85, 1.75)
			d["heat"] = clampf(heat * _rng.randf_range(0.75, 1.15), 0.2, 1.0)
		else:
			d["vel"] = normal * _rng.randf_range(0.45, 1.35) + Vector3(_rng.randf_range(-0.85, 0.85), _rng.randf_range(-0.4, 0.45), _rng.randf_range(-0.85, 0.85))
			d["scale"] = Vector3(_rng.randf_range(0.045, 0.14), _rng.randf_range(0.012, 0.030), _rng.randf_range(0.045, 0.13))
			d["max_life"] = _rng.randf_range(2.2, 3.4)
			d["heat"] = clampf(heat * 0.65, 0.0, 0.85)
		d["life"] = float(d["max_life"])
		d["rot"] = Vector3(_rng.randf_range(0.0, TAU), _rng.randf_range(0.0, TAU), _rng.randf_range(0.0, TAU))
		d["spin"] = Vector3(_rng.randf_range(-6.5, 6.5), _rng.randf_range(-6.5, 6.5), _rng.randf_range(-6.5, 6.5))
		d["floor_y"] = floor_y + 0.018
		d["ember"] = is_ember
		d["dust"] = false
		d["seed"] = _rng.randf()


func _step_debris(dt: float) -> void:
	if _debris_mesh == null:
		return
	var mm := _debris_mesh.multimesh
	var origin := _debris_mesh.global_position
	var vis := 0
	for d: Dictionary in _debris:
		var life := float(d["life"])
		if life <= 0.0:
			continue
		life -= dt
		d["life"] = life
		if life <= 0.0:
			continue
		var p: Vector3 = d["pos"]
		var v: Vector3 = d["vel"]
		var is_ember := bool(d["ember"])
		var is_dust := bool(d.get("dust", false))
		var frac := clampf(life / maxf(float(d["max_life"]), 0.05), 0.0, 1.0)
		var sc: Vector3 = d["scale"] as Vector3
		if is_ember:
			v.y += 0.45 * dt
			v *= clampf(1.0 - dt * 1.4, 0.0, 1.0)
			p += v * dt + Vector3(sin(_clock * 5.2 + float(d["seed"]) * 30.0) * 0.16 * dt, 0.0, cos(_clock * 4.7 + float(d["seed"]) * 23.0) * 0.16 * dt)
		elif is_dust:
			# Gypsum / plaster dust settles gently and bills outward as it drops
			v.y -= DUST_GRAVITY * dt
			v.x *= clampf(1.0 - dt * 1.2, 0.0, 1.0)
			v.z *= clampf(1.0 - dt * 1.2, 0.0, 1.0)
			p += v * dt + Vector3(sin(_clock * 2.1 + float(d["seed"]) * 19.0) * 0.12 * dt, 0.0, cos(_clock * 1.8 + float(d["seed"]) * 27.0) * 0.12 * dt)
			var fy_d := float(d["floor_y"])
			if p.y <= fy_d:
				p.y = fy_d
				v.y = 0.0
			sc = sc * (1.0 + (1.0 - frac) * 1.85)
		else:
			v.y -= DEBRIS_GRAVITY * dt
			p += v * dt
			var fy := float(d["floor_y"])
			if p.y <= fy:
				p.y = fy
				v.x *= 0.45
				v.z *= 0.45
				v.y = -v.y * 0.18 if absf(v.y) > 0.6 else 0.0
				d["spin"] = (d["spin"] as Vector3) * 0.5
		d["pos"] = p
		d["vel"] = v
		var r: Vector3 = (d["rot"] as Vector3) + (d["spin"] as Vector3) * dt
		d["rot"] = r
		var alpha := smoothstep(0.0, 0.30, frac)
		var xf := Transform3D(Basis.from_euler(r) * Basis.from_scale(sc), p - origin)
		var kind_f := 1.0 if is_ember else (0.5 if is_dust else 0.0)
		mm.set_instance_transform(vis, xf)
		mm.set_instance_custom_data(vis, Color(kind_f, float(d["seed"]), float(d["heat"]) * frac, alpha))
		vis += 1
	mm.visible_instance_count = vis
	_debris_mesh.visible = vis > 0


# ----------------------------------------------------------------------------- placing them

func _place_spots(info: Dictionary) -> void:
	var half: Vector2 = info["half"]
	var area_m2: float = half.x * half.y * 4.0
	var count := 3 if area_m2 < 36.0 else 4
	var overhead := _candidates(info, true)
	var walls := _candidates(info, false)
	# Systematic PF&R void coverage: Attic Pocket (ceiling) -> Pipe Chase (vertical wall chase) -> Void Space (soffit/wall)
	var plan_voids: Array[String] = ["attic_pocket", "pipe_chase", "void_space", "attic_pocket"]
	for k in range(count):
		var vtype: String = plan_voids[k % plan_voids.size()]
		var prefer_overhead: bool = vtype == "attic_pocket"
		var lists: Array = [overhead, walls] if prefer_overhead else [walls, overhead]
		var pick: Dictionary = {}
		for gap: float in [SPOT_GAP_M, 1.2, 0.5]:
			for list: Array in lists:
				pick = _first_clear(list, gap)
				if not pick.is_empty():
					break
			if not pick.is_empty():
				break
		if pick.is_empty():
			break
		var vlabel: String = str(VOID_LABELS.get(vtype, "Void Space"))
		var start_tc: float = HOTSPOT_C + _rng.randf_range(-18.0, 22.0)
		pick.merge({
			"name": "Hot Spot %s (%s)" % ["ABCDEFGH"[k % 8], vlabel],
			"void_type": vtype,
			"heat": 1.0,
			"temp_c": start_tc,
			"wetness": 0.0,
			"steam": 0.0,
			"exposed": false,
			"idle_sec": 0.0,
			"rekindle_risk": 0.35,
			"rekindle_warned": false,
			"rekindled_count": 0,
			"seed": _rng.randf(),
		})
		_spots.append(pick)


## No usable cell or wall came back: one attic pocket on the ceiling over the middle of the room, or the overhaul could never end.
func _place_fallback_spot(info: Dictionary) -> void:
	var at: Vector3 = (info["frame"] as Transform3D).origin
	at.y = float(info["ceiling_y"]) - 0.015
	_spots.append({
		"name": "Hot Spot A (Attic Pocket)", "pos": at, "normal": Vector3.DOWN, "kind": "ceiling",
		"void_type": "attic_pocket", "score": 0.0, "heat": 1.0, "temp_c": HOTSPOT_C, "wetness": 0.0,
		"steam": 0.0, "exposed": false, "idle_sec": 0.0, "rekindle_risk": 0.35, "rekindle_warned": false,
		"rekindled_count": 0, "seed": _rng.randf(),
	})


func _first_clear(list: Array, gap: float) -> Dictionary:
	for c: Dictionary in list:
		if _spots.all(func(s: Dictionary) -> bool: return (s["pos"] as Vector3).distance_to(c["pos"]) >= gap):
			return c.duplicate()
	return {}


## Possible places, worst burned first: {"pos", "normal", "kind", "score"}. Surfaces that a ray confirms beat assumed ones.
func _candidates(info: Dictionary, overhead: bool) -> Array:
	var frame: Transform3D = info["frame"]
	var half: Vector2 = info["half"]
	var floor_y := float(info["floor_y"])
	var ceiling_y := float(info["ceiling_y"])
	var cells: Array = fire_engine.get("cells") if "cells" in fire_engine else []
	var out: Array = []
	for c: Dictionary in cells:
		if int(c.get("layer", 0)) != (1 if overhead else 0):
			continue
		var eye: Vector3 = c["pos"]
		eye.y = floor_y + 1.35
		var score := (1.0 - float(c.get("fuel", 1.0))) * 900.0 + float(c["temp_c"]) + _rng.randf_range(0.0, 60.0)
		if overhead:
			var at := Vector3(eye.x, ceiling_y - 0.015, eye.z)
			var hit := _ray(eye, Vector3(eye.x, ceiling_y + 0.25, eye.z), WALL_MASK)
			if _kind_of(hit) == "ceiling":
				at.y = (hit["position"] as Vector3).y - 0.015
				score += 2000.0
			out.append({"pos": at, "normal": Vector3.DOWN, "kind": "ceiling", "score": score})
			continue
		var l := frame.affine_inverse() * eye
		var side := Vector3(signf(l.x), 0.0, 0.0) if half.x - absf(l.x) < half.y - absf(l.z) else Vector3(0.0, 0.0, signf(l.z))
		if side == Vector3.ZERO:
			side = Vector3.RIGHT
		var away := frame.basis * side
		var room := (half.x - absf(l.x)) if side.x != 0.0 else (half.y - absf(l.z))
		var wall := _ray(eye, eye + away * (room + 0.4), WALL_MASK)
		if wall.is_empty():
			out.append({"pos": eye + away * maxf(room - 0.26, 0.1), "normal": -away, "kind": "wall", "score": score})
		elif not _kind_of(wall) in ["window", "door"] and absf((wall["normal"] as Vector3).y) < 0.3:
			out.append({"pos": (wall["position"] as Vector3) + (wall["normal"] as Vector3) * 0.015, "normal": wall["normal"], "kind": "wall", "score": score + 2000.0})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
	return out


func _kind_of(hit: Dictionary) -> String:
	if hit.is_empty() or not is_instance_valid(hit["collider"]):
		return ""
	return str((hit["collider"] as Object).get_meta("destructible_kind", ""))


func _ray(from: Vector3, to: Vector3, mask: int) -> Dictionary:
	if not is_inside_tree():
		return {}
	return get_world_3d().direct_space_state.intersect_ray(PhysicsRayQueryParameters3D.create(from, to, mask))


func _refresh_exposure() -> void:
	if destructible == null or not is_instance_valid(destructible) or not destructible.has_method("is_breached_near"):
		return
	for s in _spots:
		if not bool(s["exposed"]):
			s["exposed"] = bool(destructible.call("is_breached_near", s["pos"], EXPOSED_RANGE_M))


# ----------------------------------------------------------------------------- showing them

func _draw_spots() -> void:
	var mm := _spot_mesh.multimesh
	var n := 0
	for s in _spots:
		var heat := float(s["heat"])
		var steam := float(s["steam"])
		if heat <= 0.0 and steam <= 0.0:
			continue
		var normal: Vector3 = s["normal"]
		var open := bool(s["exposed"])
		# Once the board is off, the glow sits on the framing behind it
		var at := (s["pos"] as Vector3) - normal * (0.07 if open else 0.0) - _spot_mesh.global_position
		var b := Basis.looking_at(-normal, Vector3.FORWARD if absf(normal.y) > 0.9 else Vector3.UP)
		mm.set_instance_transform(n, Transform3D(b * Basis.from_scale(Vector3.ONE * (1.22 if open else 0.85)), at))
		mm.set_instance_custom_data(n, Color(0.25 if open else 0.0, s["seed"], clampf(heat * (1.0 if open else 0.68), 0.0, 1.0), steam))
		n += 1
		var overhead: bool = s["kind"] == "ceiling"
		for k in range(WISPS):
			# Under a ceiling the smoke hangs below the boards instead of climbing through them
			var from := at + normal * 0.16 + (Vector3.DOWN * 0.40 if overhead else Vector3.ZERO)
			mm.set_instance_transform(n, Transform3D(Basis.from_scale(Vector3(0.42, 0.28 if overhead else 1.05, 0.42)), from))
			mm.set_instance_custom_data(n, Color(1.0, fmod(float(s["seed"]) + float(k) / float(WISPS), 1.0), heat, steam))
			n += 1
	mm.visible_instance_count = n
	_spot_mesh.visible = n > 0


func _forget_tic_sources() -> void:
	if tic_controller != null and is_instance_valid(tic_controller) and tic_controller.has_method("unregister_heat_source"):
		for i in range(MAX_SPOTS):
			tic_controller.call("unregister_heat_source", "overhaul_%d" % i)


func _sync_tic() -> void:
	if tic_controller == null or not is_instance_valid(tic_controller) or not tic_controller.has_method("register_heat_source"):
		return
	_forget_tic_sources()
	var i := 0
	for s in get_overhaul_heat_signatures():
		var rad := float(s.get("radius_m", 0.88 if bool(s["concealed"]) else 0.68))
		tic_controller.call("register_heat_source", "overhaul_%d" % i, s["pos"], s["temp_c"], rad, "overhaul_hotspot", s["concealed"])
		i += 1


# =============================================================================
# TICK
# =============================================================================

func _process(delta: float) -> void:
	step(delta)


## One frame of work. Tests can call it directly.
func step(delta: float) -> void:
	if _fan == null:
		return
	var dt := minf(delta, 0.25)
	_clock += dt
	_poll += dt
	if _poll >= 0.25:
		_poll = 0.0
		_slow_tick()
	_step_fan(dt)
	_step_debris(dt)
	if _spots.is_empty():
		return
	if _overhauling:
		_overhaul_sec += dt
		_step_rekindle(dt)
	for s in _spots:
		s["steam"] = maxf(float(s["steam"]) - dt / STEAM_SEC, 0.0)
	_draw_spots()


func _step_rekindle(dt: float) -> void:
	for s: Dictionary in _spots:
		var h := float(s["heat"])
		if h <= 0.0:
			s["rekindle_risk"] = 0.0
			continue
		var idle := float(s.get("idle_sec", 0.0)) + dt
		s["idle_sec"] = idle
		var cur_tc := float(s.get("temp_c", lerpf(AMBIENT_C, HOTSPOT_C, h)))
		var rk := step_hotspot_rekindle(cur_tc, bool(s["exposed"]), float(s.get("wetness", 0.0)), idle, dt)
		var next_tc := float(rk["temp_c"])
		s["temp_c"] = next_tc
		s["wetness"] = float(rk["wetness"])
		var risk := float(rk["rekindle_risk"])
		s["rekindle_risk"] = risk
		if bool(rk["above_rekindle_threshold"]):
			s["heat"] = clampf((next_tc - AMBIENT_C) / (HOTSPOT_C - AMBIENT_C), 0.05, 1.0)
		if risk >= 0.65 and not bool(s.get("rekindle_warned", false)):
			s["rekindle_warned"] = true
			rekindle_warning.emit(s["pos"], str(s["name"]), next_tc, risk)
		if bool(rk["rekindled"]):
			s["idle_sec"] = REKINDLE_GRACE_SEC * 0.45
			s["rekindled_count"] = int(s.get("rekindled_count", 0)) + 1
			s["rekindle_warned"] = false
			_spawn_overhaul_debris(s["pos"], s["normal"], 1.0, true)
			_reheat_nearest_fire_cell(s["pos"], next_tc)
			hotspot_rekindled.emit(s["pos"], str(s["name"]), next_tc)


func _reheat_nearest_fire_cell(world_pos: Vector3, temp_c: float) -> void:
	if fire_engine == null or not is_instance_valid(fire_engine) or not ("cells" in fire_engine):
		return
	var best_c: Dictionary = {}
	var best_d := 3.5
	for c: Variant in fire_engine.get("cells"):
		if not (c is Dictionary):
			continue
		var cd := c as Dictionary
		var d := (cd["pos"] as Vector3).distance_to(world_pos)
		if d < best_d:
			best_d = d
			best_c = cd
	if not best_c.is_empty():
		best_c["temp_c"] = maxf(float(best_c.get("temp_c", AMBIENT_C)), temp_c)
		best_c["wetness"] = minf(float(best_c.get("wetness", 0.0)), 0.15)


func _slow_tick() -> void:
	_discover_ladders_controller()
	var st := _status()
	var address := str(st.get("address", ""))
	if address == "":
		_handled_address = ""
		if not _spots.is_empty():
			_drop_overhaul()                             # the incident was reset underneath us
	elif not _overhauling and address != _handled_address and _is_incident(st) and float(st.get("knockdown_pct", 0.0)) >= KNOCKDOWN_PCT:
		start_overhaul_for_active_fire()
	_check_fan_position()
	if _overhauling:
		_refresh_exposure()
		_sync_tic()
	if _fan_out or not _spots.is_empty() or (_debris_mesh != null and _debris_mesh.visible):
		var night: Variant = fire_engine.get("_night") if fire_engine != null and is_instance_valid(fire_engine) else null
		var daylight := lerpf(1.0, 0.30, clampf(float(night), 0.0, 1.0)) if night != null else 1.0
		_air_mat.set_shader_parameter("daylight", daylight)
		_spot_mat.set_shader_parameter("daylight", daylight)
		if _debris_mat != null:
			_debris_mat.set_shader_parameter("daylight", daylight)
