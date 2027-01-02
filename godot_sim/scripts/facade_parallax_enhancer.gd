class_name FacadeParallaxEnhancer
extends Node

## V15H FACADE PARALLAX ENHANCER
## ----------------------------------------------------------------------------
## Upgrades the 927-1,000+ photographic Portland AI facades in
## ai_city_facades_v10.glb (AIChunk_* MeshInstance3D surfaces) with the
## parallax_city_facade_v15.gdshader 3D interior parallax + rain-streaked wet
## glass Fresnel shader.
##
## Smart, 1:1 material replacement:
##   * Walks any AIChunk_* subtree the caller hands in.
##   * Extracts each surface's existing StandardMaterial3D albedo + normal.
##   * Wraps them cleanly into a ShaderMaterial pointing at the new shader.
##   * Preserves the mesh's original UVs and every MeshInstance3D's
##     visibility_range_end / visibility_range_end_margin.
##   * Adds ZERO extra draw calls -- one replacement material per original
##     surface, identical geometry.
##   * If a surface lacks both an albedo and a normal texture, it is left
##     untouched (graceful fallback).
##
## Continuous weather sync: apply_to_world() takes a WeatherLightingController
## and updates night_factor / wetness / rain_intensity / fog_density on every
## upgraded material every 0.25 s.

const PARALLAX_SHADER_PATH: String = "res://shaders/parallax_city_facade_v15.gdshader"
const CHUNK_NAME_PREFIX: String = "AIChunk_"
const UPDATE_INTERVAL: float = 0.25

var _materials: Array[ShaderMaterial] = []
var _weather_ctrl: Node = null
var _accum: float = 0.0


## One-shot static upgrade. Returns the number of surfaces upgraded.
## Optional weather_ctrl is read once to seed uniforms; use apply_to_world()
## for continuous updates.
static func upgrade_facade_tree(root: Node, weather_ctrl: Node = null) -> int:
	if root == null:
		return 0
	var shader: Shader = _load_shader()
	if shader == null:
		return 0
	var materials: Array[ShaderMaterial] = []
	var count: int = _walk_and_upgrade(root, shader, materials, false)
	if weather_ctrl != null:
		_push_weather(materials, weather_ctrl)
	return count


## Instance-mode upgrade: caches every material it creates and updates
## night_factor / wetness / rain_intensity / fog_density from wx every 0.25 s.
## Returns the number of surfaces upgraded.
func apply_to_world(world_root: Node3D, wx: Node) -> int:
	_weather_ctrl = wx
	_materials.clear()
	if world_root == null:
		return 0
	var shader: Shader = _load_shader()
	if shader == null:
		return 0
	var count: int = _walk_and_upgrade(world_root, shader, _materials, false)
	if _weather_ctrl != null:
		_push_weather(_materials, _weather_ctrl)
	set_process(_weather_ctrl != null and count > 0)
	return count


func _process(delta: float) -> void:
	_accum += delta
	if _accum < UPDATE_INTERVAL:
		return
	_accum = 0.0
	if _weather_ctrl == null or _materials.is_empty():
		return
	_push_weather(_materials, _weather_ctrl)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

static func _load_shader() -> Shader:
	if not ResourceLoader.exists(PARALLAX_SHADER_PATH):
		push_warning("FacadeParallaxEnhancer: shader missing at " + PARALLAX_SHADER_PATH)
		return null
	var s: Shader = load(PARALLAX_SHADER_PATH) as Shader
	if s == null:
		push_warning("FacadeParallaxEnhancer: shader failed to load at " + PARALLAX_SHADER_PATH)
	return s


static func _walk_and_upgrade(node: Node, shader: Shader, out: Array[ShaderMaterial], in_ai_chunk: bool) -> int:
	if node == null:
		return 0
	var here: bool = in_ai_chunk or String(node.name).begins_with(CHUNK_NAME_PREFIX)
	var count: int = 0
	if here and node is MeshInstance3D:
		count += _upgrade_mesh_instance(node as MeshInstance3D, shader, out)
	for c in node.get_children():
		count += _walk_and_upgrade(c, shader, out, here)
	return count


static func _upgrade_mesh_instance(mi: MeshInstance3D, shader: Shader, out: Array[ShaderMaterial]) -> int:
	var mesh: Mesh = mi.mesh
	if mesh == null:
		return 0
	var surf_count: int = mesh.get_surface_count()
	var upgraded: int = 0
	for i in surf_count:
		var existing: Material = mi.get_surface_override_material(i)
		if existing == null:
			existing = mesh.surface_get_material(i)
		# Already upgraded -- track, don't duplicate.
		if existing is ShaderMaterial:
			var sm_existing: ShaderMaterial = existing as ShaderMaterial
			if sm_existing.shader == shader:
				if not out.has(sm_existing):
					out.append(sm_existing)
			continue
		if existing == null or not (existing is StandardMaterial3D):
			continue
		var std: StandardMaterial3D = existing as StandardMaterial3D
		var albedo_tex: Texture2D = std.albedo_texture
		var normal_tex: Texture2D = std.normal_texture
		if albedo_tex == null and normal_tex == null:
			continue  # Graceful fallback: leave original material in place.
		var sm: ShaderMaterial = ShaderMaterial.new()
		sm.shader = shader
		if albedo_tex != null:
			sm.set_shader_parameter("albedo_tex", albedo_tex)
		if normal_tex != null:
			sm.set_shader_parameter("normal_tex", normal_tex)
		sm.set_shader_parameter("night_factor", 0.0)
		sm.set_shader_parameter("wetness", 0.0)
		sm.set_shader_parameter("rain_intensity", 0.0)
		sm.set_shader_parameter("fog_density", 0.0)
		mi.set_surface_override_material(i, sm)
		out.append(sm)
		upgraded += 1
	return upgraded


static func _push_weather(materials: Array[ShaderMaterial], wx: Node) -> void:
	if wx == null or materials.is_empty():
		return
	var night: float = _wx_float(wx, "night_factor", 0.0)
	var wet: float = _wx_float(wx, "road_wetness", 0.0)
	var rain: float = _wx_float(wx, "rain_intensity", 0.0)
	var cloud: float = _wx_float(wx, "cloud_cover", 0.0)
	var fog: float = clamp(cloud * 0.45, 0.0, 1.0)
	for m in materials:
		if m == null:
			continue
		m.set_shader_parameter("night_factor", clamp(night, 0.0, 1.0))
		m.set_shader_parameter("wetness", clamp(wet, 0.0, 1.0))
		m.set_shader_parameter("rain_intensity", clamp(rain, 0.0, 1.0))
		m.set_shader_parameter("fog_density", fog)


static func _wx_float(wx: Node, prop: String, default_val: float) -> float:
	if wx == null:
		return default_val
	if not (prop in wx):
		return default_val
	var v: Variant = wx.get(prop)
	if typeof(v) == TYPE_FLOAT or typeof(v) == TYPE_INT:
		return float(v)
	return default_val
