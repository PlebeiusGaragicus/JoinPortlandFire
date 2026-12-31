class_name DispatchManager
extends Node3D
## Live Firefighter FMA 09 Emergency Dispatch Training System!
## Press N (or click New Callout) to dispatch Engine 9 to a real Portland FMA 09
## school, hospital, care facility, gas station, or landmark with:
##   - Real 3D animated GPU Fire & Rising Smoke Plume + flickering firelight!
##   - Glowing 3D cyan route guidance corridor along FMA 09 streets!
##   - Live NFPA 1710 4-minute travel-time countdown & arrival scoring!

var world_data: WorldData
var active_call: Dictionary = {}
var elapsed_sec: float = 0.0
var arrived: bool = false
var call_idx: int = -1

var incident_root: Node3D
var fire_light: OmniLight3D
var route_mesh_inst: MeshInstance3D
var _flicker_t: float = 0.0


func setup(wd: WorldData) -> void:
	world_data = wd


func trigger_next_callout() -> Dictionary:
	if world_data == null or world_data.dispatch_targets.is_empty():
		return {}
	call_idx = (call_idx + 1) % world_data.dispatch_targets.size()
	active_call = world_data.dispatch_targets[call_idx]
	elapsed_sec = 0.0
	arrived = false
	_spawn_incident_fx(active_call)
	_build_route_ribbon(active_call)
	return active_call


func clear_callout() -> void:
	active_call = {}
	arrived = false
	if incident_root:
		incident_root.queue_free()
		incident_root = null
	if route_mesh_inst:
		route_mesh_inst.queue_free()
		route_mesh_inst = null


func _spawn_incident_fx(call: Dictionary) -> void:
	if incident_root:
		incident_root.queue_free()
	incident_root = Node3D.new()
	incident_root.name = "ActiveIncidentFX"
	var pos := Vector3(float(call["x"]), float(call["y"]) + 1.5, float(call["z"]))
	incident_root.position = pos
	add_child(incident_root)

	# 1. Animated Rising Flame Particles!
	var fire_p := GPUParticles3D.new()
	fire_p.amount = 140
	fire_p.lifetime = 1.25
	var fmat := ParticleProcessMaterial.new()
	fmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	fmat.emission_sphere_radius = 2.6
	fmat.direction = Vector3(0.0, 1.0, 0.0)
	fmat.spread = 18.0
	fmat.initial_velocity_min = 3.5
	fmat.initial_velocity_max = 7.5
	fmat.gravity = Vector3(0.0, 2.2, 0.0)
	fmat.scale_min = 1.2
	fmat.scale_max = 2.8
	fire_p.process_material = fmat

	var fsph := SphereMesh.new()
	fsph.radius = 0.7
	fsph.height = 1.4
	var fm := StandardMaterial3D.new()
	fm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	fm.albedo_color = Color(1.0, 0.36, 0.04)
	fm.emission_enabled = true
	fm.emission = Color(1.0, 0.42, 0.06)
	fm.emission_energy_multiplier = 4.2
	fsph.material = fm
	fire_p.draw_pass_1 = fsph
	incident_root.add_child(fire_p)

	# 2. Towering Dark Smoke Column (visible from across FMA 09 like real size-up!)
	var smoke_p := GPUParticles3D.new()
	smoke_p.position = Vector3(0.0, 4.0, 0.0)
	smoke_p.amount = 160
	smoke_p.lifetime = 5.5
	smoke_p.visibility_aabb = AABB(Vector3(-40, 0, -40), Vector3(80, 140, 80))
	var smat := ParticleProcessMaterial.new()
	smat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	smat.emission_sphere_radius = 3.2
	smat.direction = Vector3(0.22, 1.0, -0.10).normalized()
	smat.spread = 16.0
	smat.initial_velocity_min = 8.0
	smat.initial_velocity_max = 14.0
	smat.gravity = Vector3(0.4, 0.8, -0.2)
	smat.scale_min = 2.6
	smat.scale_max = 6.5
	smoke_p.process_material = smat

	var ssph := SphereMesh.new()
	ssph.radius = 1.2
	ssph.height = 2.4
	var sm := StandardMaterial3D.new()
	sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	sm.albedo_color = Color(0.10, 0.11, 0.12, 0.72)
	sm.roughness = 0.96
	ssph.material = sm
	smoke_p.draw_pass_1 = ssph
	incident_root.add_child(smoke_p)

	# 3. Flickering Orange Incident Glow Light + Tall Locator Beacon Beam
	fire_light = OmniLight3D.new()
	fire_light.position = Vector3(0.0, 6.0, 0.0)
	fire_light.light_color = Color(1.0, 0.38, 0.08)
	fire_light.light_energy = 24.0
	fire_light.omni_range = 55.0
	incident_root.add_child(fire_light)

	var beam := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.9
	cyl.bottom_radius = 2.2
	cyl.height = 140.0
	beam.mesh = cyl
	beam.position = Vector3(0.0, 70.0, 0.0)
	var bmat := StandardMaterial3D.new()
	bmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	bmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	bmat.albedo_color = Color(1.0, 0.22, 0.06, 0.22)
	beam.material_override = bmat
	incident_root.add_child(beam)


func _build_route_ribbon(call: Dictionary) -> void:
	if route_mesh_inst:
		route_mesh_inst.queue_free()
	var pts: Array = call.get("path", [])
	if pts.size() < 2 or world_data == null:
		return
	var im := ImmediateMesh.new()
	im.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(pts.size() - 1):
		var x0 := float(pts[i][0]); var z0 := float(pts[i][1])
		var x1 := float(pts[i + 1][0]); var z1 := float(pts[i + 1][1])
		var dx := x1 - x0; var dz := z1 - z0
		var seg := sqrt(dx * dx + dz * dz)
		if seg < 0.5:
			continue
		var nx := -dz / seg * 0.72
		var nz := dx / seg * 0.72
		var y0 := world_data.sample_height(x0, z0) + 0.48
		var y1 := world_data.sample_height(x1, z1) + 0.48
		var v0 := Vector3(x0 - nx, y0, z0 - nz)
		var v1 := Vector3(x0 + nx, y0, z0 + nz)
		var v2 := Vector3(x1 + nx, y1, z1 + nz)
		var v3 := Vector3(x1 - nx, y1, z1 - nz)
		im.surface_add_vertex(v0); im.surface_add_vertex(v1); im.surface_add_vertex(v2)
		im.surface_add_vertex(v0); im.surface_add_vertex(v2); im.surface_add_vertex(v3)
	im.surface_end()

	route_mesh_inst = MeshInstance3D.new()
	route_mesh_inst.name = "ActiveDispatchRoute"
	route_mesh_inst.mesh = im
	route_mesh_inst.layers = 8   # Excluded from 220m mirrors -> cleaner mirrors + faster FPS!
	route_mesh_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var rmat := StandardMaterial3D.new()
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	rmat.no_depth_test = false
	rmat.albedo_color = Color(0.10, 0.88, 1.0, 0.44)
	route_mesh_inst.material_override = rmat
	add_child(route_mesh_inst)


func update_tracking(delta: float, actor_pos: Vector3) -> Dictionary:
	if active_call.is_empty():
		return {}
	_flicker_t += delta
	if fire_light:
		fire_light.light_energy = 20.0 + sin(_flicker_t * 14.0) * 6.0 + cos(_flicker_t * 23.0) * 4.0

	var dist := Vector2(actor_pos.x - float(active_call["x"]), actor_pos.z - float(active_call["z"])).length()
	if not arrived:
		elapsed_sec += delta
		if dist < 48.0:
			arrived = true
	return {
		"name": active_call["name"],
		"category": active_call["category"],
		"dist_m": dist,
		"elapsed_sec": elapsed_sec,
		"eta_min": active_call["eta_min"],
		"arrived": arrived,
	}
