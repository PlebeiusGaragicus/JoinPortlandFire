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
const MAX_SPOTS: int = 3
const WISPS: int = 3
const SPOT_GAP_M: float = 2.2
const TOOL_RANGE_M: float = 1.8
const WATER_RANGE_M: float = 1.7
const EXPOSED_RANGE_M: float = 0.9
const STEAM_SEC: float = 2.6
const OVERHAUL_BONUS: int = 250
## Share of a hot spot that one blow rakes out while it is still behind the board; twice that once it is open.
const TOOL_BITE: Dictionary = {"ny_hook": 0.60, "pike_pole": 0.60, "fire_axe": 0.55, "flathead_axe": 0.55, "halligan": 0.50}

const AIR_SHADER := "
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
	vec2 q = UV * 2.0 - 1.0;
	float body = (1.0 - q.x * q.x) * (1.0 - q.y * q.y);
	ALBEDO = vec3(0.86, 0.92, 0.96) * daylight;
	ALPHA = clamp(body * v_alpha, 0.0, 1.0);
}
"

const SPOT_SHADER := "
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled, skip_vertex_transform;
// INSTANCE_CUSTOM = kind (0 ember patch on the surface, 1 wisp), seed, heat 0..1, steam 0..1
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
		float size = length(MODEL_MATRIX[0].xyz) * mix(0.35, 1.25, v_age);
		float sway = sin(TIME * 0.9 + v_data.y * 40.0) * 0.10 * v_age;
		vec3 centre = MODEL_MATRIX[3].xyz + vec3(sway, length(MODEL_MATRIX[1].xyz) * v_age, sway * 0.6);
		vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), CAMERA_POSITION_WORLD - centre) + vec3(1e-5));
		p = centre + right * VERTEX.x * size + vec3(0.0, VERTEX.y * size * 1.5, 0.0);
	}
	VERTEX = (VIEW_MATRIX * vec4(p, 1.0)).xyz;
}
void fragment() {
	vec2 q = UV * 2.0 - 1.0;
	float seed = v_data.y * 37.0;
	float r = length(q);
	if (v_data.x < 0.5) {
		float n = noise(q * 3.2 + seed) * 0.65 + noise(q * 8.0 - seed) * 0.35;
		float body = 1.0 - smoothstep(0.15, 0.95, r + (n - 0.5) * 0.75);
		float breath = 0.78 + 0.22 * sin(TIME * 2.3 + seed) * (0.6 + 0.4 * sin(TIME * 5.1 + seed * 2.0));
		float core = smoothstep(0.45, 1.0, body * (0.6 + 0.7 * n) * breath);
		ALBEDO = mix(vec3(1.05, 0.085, 0.012), vec3(2.60, 0.90, 0.16), core);
		ALPHA = clamp(body * breath * v_data.z * 0.80 * smoothstep(1.0, 0.8, r), 0.0, 1.0);
	} else {
		float n = noise(q * 2.0 + vec2(seed, seed + TIME * -0.35)) * 0.6 + noise(q * 4.5 + vec2(seed, TIME * -0.6)) * 0.4;
		float body = (1.0 - smoothstep(0.25, 1.0, r)) * smoothstep(0.25, 0.75, n);
		float life = smoothstep(0.0, 0.15, v_age) * (1.0 - smoothstep(0.45, 1.0, v_age));
		ALBEDO = mix(vec3(0.34, 0.32, 0.31), vec3(0.90, 0.92, 0.94), v_data.w) * daylight;
		ALPHA = clamp(body * life * (0.38 * v_data.z + 0.70 * v_data.w), 0.0, 1.0);
	}
}
"

var world_data: WorldData = null
var fire_engine: Node = null
var destructible: Node = null
var audio_manager: Node = null
var tic_controller: Node = null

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
var _overhauling: bool = false
var _overhaul_address: String = ""
var _handled_address: String = ""                # this fire has had its overhaul, or was cleared away
var _overhaul_sec: float = 0.0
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
	if _fan == null:
		_build_fan()
		_build_airflow()
		_build_spot_mesh()


## TacticalToolsController: hot spots then show in the FLIR K65 without further wiring. Pass null to disconnect.
func set_tic_controller(tic: Node) -> void:
	_forget_tic_sources()
	tic_controller = tic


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


func _on_structure_ignited(_address: String, _pos: Vector3) -> void:
	_drop_overhaul()
	_handled_address = ""
	_purge_address = ""


## Stows the fan and removes every hot spot. Emits nothing.
func clear_all() -> void:
	_handled_address = str(_status().get("address", ""))
	_drop_overhaul()
	_stow_fan()
	_last_report = {}


func _drop_overhaul() -> void:
	_forget_tic_sources()
	_spots.clear()
	_overhauling = false
	_overhaul_address = ""
	_overhaul_sec = 0.0
	if _spot_mesh != null:
		_spot_mesh.visible = false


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
	return {
		"deployed": _fan_out, "working": _fan_working, "pos": _fan.global_position if _fan_out else Vector3.ZERO, "dir": _fan_dir,
		"rpm": _rpm, "purge_pct": _purge * 100.0, "smoke_cleared": _smoke_cleared,
	}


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
		_purge = minf(_purge + dt / PURGE_SEC, 1.0)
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


func get_overhaul_status() -> Dictionary:
	return {"active": _overhauling, "address": _overhaul_address, "total": _spots.size(), "remaining": get_remaining_hotspots(),
		"elapsed_sec": _overhaul_sec}


## Filled in by the last overhaul_complete: {"address", "hotspots", "seconds", "bonus_points"}.
func get_last_overhaul_report() -> Dictionary:
	return _last_report


## Same "pos", "temp_c" and "name" keys as the victim signatures, for the spots that are still hot.
func get_overhaul_heat_signatures() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for s in _spots:
		var heat := float(s["heat"])
		if heat > 0.0:
			out.append({
				"pos": s["pos"], "temp_c": lerpf(120.0, HOTSPOT_C, heat) + 6.0 * sin(_clock * 2.3 + float(s["seed"]) * 9.0), "name": s["name"],
				"kind": "overhaul_hotspot", "surface": s["kind"], "concealed": not bool(s["exposed"]),
			})
	return out


## Axe, halligan, pike pole or New York hook landing at pos. Returns {"hit", "extinguished", "remaining", "label"}.
func on_tool_hit(pos: Vector3, tool_id: String) -> Dictionary:
	var out := {"hit": false, "extinguished": false, "remaining": get_remaining_hotspots(), "label": ""}
	if not _overhauling or not TOOL_BITE.has(tool_id):
		return out
	var best := -1
	var best_d := TOOL_RANGE_M
	for i in range(_spots.size()):
		var d := (_spots[i]["pos"] as Vector3).distance_to(pos)
		if float(_spots[i]["heat"]) > 0.0 and d <= best_d:
			best_d = d
			best = i
	if best < 0:
		return out
	_refresh_exposure()                                  # this very blow may have opened the wall
	out["hit"] = true
	out["extinguished"] = _cool(best, float(TOOL_BITE[tool_id]) * (2.0 if bool(_spots[best]["exposed"]) else 1.0))
	out["remaining"] = get_remaining_hotspots()
	out["label"] = "HOT SPOT OVERHAULED — %d LEFT" % int(out["remaining"]) if out["extinguished"] else "HOT SPOT OPENED — HIT IT AGAIN"
	return out


## Water landing at pos. Call it every frame the stream lands.
func on_water_hit(pos: Vector3, psi: float, dt: float) -> Dictionary:
	var out := {"hit": false, "extinguished": false, "remaining": get_remaining_hotspots()}
	if not _overhauling or psi < 8.0 or dt <= 0.0:
		return out
	for i in range(_spots.size()):
		if not _overhauling:
			break                                        # that was the last one, and a listener may have cleared everything
		var d := (_spots[i]["pos"] as Vector3).distance_to(pos)
		if float(_spots[i]["heat"]) <= 0.0 or d > WATER_RANGE_M:
			continue
		out["hit"] = true
		var rate := clampf(psi / 100.0, 0.2, 1.6) * (1.6 if bool(_spots[i]["exposed"]) else 0.55) * (1.0 - 0.5 * d / WATER_RANGE_M)
		_spots[i]["steam"] = maxf(float(_spots[i]["steam"]), 0.6)
		if _cool(i, rate * dt):
			out["extinguished"] = true
	out["remaining"] = get_remaining_hotspots()
	return out


## Returns true when this put the spot out.
func _cool(i: int, amount: float) -> bool:
	var s := _spots[i]
	s["heat"] = float(s["heat"]) - amount
	if float(s["heat"]) > 0.02:
		return false
	s["heat"] = 0.0
	s["steam"] = 1.0
	_soak(s["pos"], 2.4)
	_sync_tic()
	var left := get_remaining_hotspots()
	if left == 0:
		_overhauling = false
		_soak(s["pos"], INF)
		_last_report = {"address": _overhaul_address, "hotspots": _spots.size(), "seconds": _overhaul_sec, "bonus_points": OVERHAUL_BONUS}
	hotspot_extinguished.emit(left)
	if left == 0:
		overhaul_complete.emit(str(_last_report.get("address", _overhaul_address)))
	return true


# ----------------------------------------------------------------------------- placing them

func _place_spots(info: Dictionary) -> void:
	var half: Vector2 = info["half"]
	var count := 2 if half.x * half.y * 4.0 < 28.0 else 3
	var overhead := _candidates(info, true)
	var walls := _candidates(info, false)
	for k in range(count):
		var lists: Array = [overhead, walls] if k % 2 == 0 else [walls, overhead]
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
		pick.merge({"name": "Hot Spot %s (%s)" % ["ABC"[k], "Ceiling" if pick["kind"] == "ceiling" else "Wall"],
			"heat": 1.0, "steam": 0.0, "exposed": false, "seed": _rng.randf()})
		_spots.append(pick)


## No usable cell or wall came back: one spot on the ceiling over the middle of the room, or the overhaul could never end.
func _place_fallback_spot(info: Dictionary) -> void:
	var at: Vector3 = (info["frame"] as Transform3D).origin
	at.y = float(info["ceiling_y"]) - 0.015
	_spots.append({"name": "Hot Spot A (Ceiling)", "pos": at, "normal": Vector3.DOWN, "kind": "ceiling", "score": 0.0,
		"heat": 1.0, "steam": 0.0, "exposed": false, "seed": _rng.randf()})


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
		mm.set_instance_transform(n, Transform3D(b * Basis.from_scale(Vector3.ONE * (1.15 if open else 0.85)), at))
		mm.set_instance_custom_data(n, Color(0.0, s["seed"], clampf(heat * (1.0 if open else 0.72), 0.0, 1.0), steam))
		n += 1
		var overhead: bool = s["kind"] == "ceiling"
		for k in range(WISPS):
			# Under a ceiling the smoke hangs below the boards instead of climbing through them
			var from := at + normal * 0.16 + (Vector3.DOWN * 0.40 if overhead else Vector3.ZERO)
			mm.set_instance_transform(n, Transform3D(Basis.from_scale(Vector3(0.42, 0.28 if overhead else 1.05, 0.42)), from))
			mm.set_instance_custom_data(n, Color(1.0, fmod(float(s["seed"]) + float(k) / WISPS, 1.0), heat, steam))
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
		tic_controller.call("register_heat_source", "overhaul_%d" % i, s["pos"], s["temp_c"], 0.6, "room_fire", s["concealed"])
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
	if _spots.is_empty():
		return
	if _overhauling:
		_overhaul_sec += dt
	for s in _spots:
		s["steam"] = maxf(float(s["steam"]) - dt / STEAM_SEC, 0.0)
	_draw_spots()


func _slow_tick() -> void:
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
	if _fan_out or not _spots.is_empty():
		var night: Variant = fire_engine.get("_night") if fire_engine != null and is_instance_valid(fire_engine) else null
		var daylight := lerpf(1.0, 0.30, clampf(float(night), 0.0, 1.0)) if night != null else 1.0
		_air_mat.set_shader_parameter("daylight", daylight)
		_spot_mat.set_shader_parameter("daylight", daylight)
