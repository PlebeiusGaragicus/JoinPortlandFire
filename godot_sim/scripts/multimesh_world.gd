class_name MultiMeshWorldBuilder
extends Node3D
## V6 60 FPS SPATIAL-CHUNKED GPU MULTIMESH WORLD BUILDER:
##   - 2-Tier Spatial-Chunked PNW Urban Forest (Full 3D Branching Trees 0-580m + 18-tri Distant LOD 560-2200m!)
##   - ~4,500 Lush 3D PNW Grass Tufts along Curbs, Planting Strips, Bioswales & Front Yards (culled @ 72m!)
##   - 848 Razor-Smooth PBOT Cobra-Head LED Streetlights & 320 Portland Water Bureau Fire Hydrants!
##   - Official PortlandMaps PBOT Signs (STOP, Speed 20, Ped/Bike, Green Street-Name), TriMet Bus Stop Poles,
##     Portland Staple Bike Racks, Traffic Signal Cantilever Gantries & NW Natural Gas Shutoff Meters!

const TREE_CHUNK_SIZE: float = 340.0
const PROP_CHUNK_SIZE: float = 420.0
const GRASS_CHUNK_SIZE: float = 120.0

var trees_nodes: Array[Node3D] = []
var streetlights_nodes: Array[Node3D] = []
var hydrants_nodes: Array[Node3D] = []
var furniture_nodes: Array[Node3D] = []
var grass_nodes: Array[Node3D] = []


func _extract_first_mesh(glb_path: String) -> Mesh:
	if not ResourceLoader.exists(glb_path):
		return null
	var sc := load(glb_path) as PackedScene
	if sc == null:
		return null
	var inst := sc.instantiate()
	var found := _find_mesh_recursive(inst)
	inst.queue_free()
	return found


func _find_mesh_recursive(n: Node) -> Mesh:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		return (n as MeshInstance3D).mesh
	for c in n.get_children():
		var m := _find_mesh_recursive(c)
		if m != null:
			return m
	return null


func _polish_foliage_mesh(mesh: Mesh, is_grass: bool = false) -> void:
	if mesh == null:
		return
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		if mat is StandardMaterial3D:
			var sm := mat.duplicate() as StandardMaterial3D
			var nm := sm.resource_name.to_lower()
			if is_grass or "needle" in nm or "leaf" in nm or "leaves" in nm or "fir" in nm or "foliage" in nm or "maple" in nm or "grass" in nm:
				sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
				sm.alpha_scissor_threshold = 0.38 if is_grass else 0.40
				sm.alpha_antialiasing_mode = BaseMaterial3D.ALPHA_ANTIALIASING_ALPHA_TO_COVERAGE
				sm.alpha_antialiasing_edge = 0.32
				sm.cull_mode = BaseMaterial3D.CULL_DISABLED
				sm.backlight_enabled = true
				sm.backlight = Color(0.28, 0.46, 0.16)
				sm.roughness = 0.68
				mesh.surface_set_material(s, sm)


func _polish_alpha_sign_mesh(mesh: Mesh) -> void:
	if mesh == null:
		return
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		if mat is StandardMaterial3D:
			var sm := mat.duplicate() as StandardMaterial3D
			if "signface" in sm.resource_name.to_lower():
				sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
				sm.alpha_scissor_threshold = 0.45
				sm.roughness = 0.28
				mesh.surface_set_material(s, sm)


func _spawn_chunked_multimesh(
	prefix: String, mesh: Mesh, items: Array, chunk_size: float,
	vis_begin: float, vis_end: float, fade_margin: float,
	cast_sh: bool, layer_mask: int, tf_builder: Callable, out_arr: Array[Node3D]
) -> void:
	if mesh == null or items.is_empty():
		return
	var buckets: Dictionary = {}
	for it in items:
		var gx := float(it[0])
		var gz := float(it[2])
		var key := Vector2i(int(floor(gx / chunk_size)), int(floor(gz / chunk_size)))
		if not buckets.has(key):
			buckets[key] = []
		buckets[key].append(tf_builder.call(it))

	for key in buckets.keys():
		var tfs: Array = buckets[key]
		if tfs.is_empty():
			continue
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = mesh
		mm.instance_count = tfs.size()
		for i in range(tfs.size()):
			mm.set_instance_transform(i, tfs[i])
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "%s_%d_%d" % [prefix, key.x, key.y]
		mmi.multimesh = mm
		mmi.layers = layer_mask
		mmi.visibility_range_begin = vis_begin
		mmi.visibility_range_begin_margin = fade_margin if vis_begin > 0.0 else 0.0
		mmi.visibility_range_end = vis_end
		mmi.visibility_range_end_margin = fade_margin
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mmi)
		out_arr.append(mmi)


func build_from_json(json_path: String = "res://data/sim_v4_instances.json") -> Dictionary:
	var f := FileAccess.open(json_path, FileAccess.READ)
	if f == null:
		push_warning("MultiMeshWorldBuilder: missing " + json_path)
		return {}
	var data = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(data) != TYPE_DICTIONARY:
		return {}

	var conifers: Array = data.get("conifers", [])
	var broadleaves: Array = data.get("broadleaves", [])

	var fir_tf := func(t):
		var s := clampf(float(t[3]) / 14.0, 0.55, 1.85)
		return Transform3D(Basis(Vector3.UP, float(t[4])).scaled(Vector3(s, s, s)), Vector3(float(t[0]), float(t[1]), float(t[2])))
	var maple_tf := func(t):
		var s := clampf(float(t[3]) / 10.5, 0.55, 1.65)
		return Transform3D(Basis(Vector3.UP, float(t[4])).scaled(Vector3(s, s, s)), Vector3(float(t[0]), float(t[1]), float(t[2])))
	var yaw_tf := func(p):
		return Transform3D(Basis(Vector3.UP, float(p[3])), Vector3(float(p[0]), float(p[1]), float(p[2])))
	var grass_tf := func(g):
		var s := float(g[3])
		return Transform3D(Basis(Vector3.UP, float(g[4])).scaled(Vector3(s, s * 0.95, s)), Vector3(float(g[0]), float(g[1]), float(g[2])))

	# 1. 2-TIER SPATIAL-CHUNKED PNW URBAN FOREST (Douglas Firs & Bigleaf Maples)
	var fir_hi := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir.glb")
	if fir_hi:
		fir_hi = fir_hi.duplicate() as Mesh; _polish_foliage_mesh(fir_hi)
		_spawn_chunked_multimesh("MM_Fir_Hi", fir_hi, conifers, TREE_CHUNK_SIZE, 0.0, 580.0, 35.0, false, 1, fir_tf, trees_nodes)
	var fir_lod := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir_lod.glb")
	if fir_lod:
		fir_lod = fir_lod.duplicate() as Mesh; _polish_foliage_mesh(fir_lod)
		_spawn_chunked_multimesh("MM_Fir_LOD", fir_lod, conifers, TREE_CHUNK_SIZE, 560.0, 2200.0, 45.0, false, 8, fir_tf, trees_nodes)

	var maple_hi := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak.glb")
	if maple_hi:
		maple_hi = maple_hi.duplicate() as Mesh; _polish_foliage_mesh(maple_hi)
		_spawn_chunked_multimesh("MM_Maple_Hi", maple_hi, broadleaves, TREE_CHUNK_SIZE, 0.0, 560.0, 35.0, false, 1, maple_tf, trees_nodes)
	var maple_lod := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak_lod.glb")
	if maple_lod:
		maple_lod = maple_lod.duplicate() as Mesh; _polish_foliage_mesh(maple_lod)
		_spawn_chunked_multimesh("MM_Maple_LOD", maple_lod, broadleaves, TREE_CHUNK_SIZE, 540.0, 2000.0, 45.0, false, 8, maple_tf, trees_nodes)

	# 2. LUSH 3D PNW GRASS TUFTS ALONG CURBS, PLANTING STRIPS, BIOSWALES & FRONT YARDS (Culled @ 85m!)
	var grass_m := _extract_first_mesh("res://assets_v4/grass_tuft_pnw.glb")
	if grass_m:
		grass_m = grass_m.duplicate() as Mesh; _polish_foliage_mesh(grass_m, true)
		_spawn_chunked_multimesh("MM_GrassTufts", grass_m, data.get("grass_tufts", []), GRASS_CHUNK_SIZE, 0.0, 92.0, 18.0, false, 1, grass_tf, grass_nodes)

	# 3. OFFICIAL PBOT COBRA-HEAD LED STREETLIGHTS & PORTLAND FIRE HYDRANTS!
	var sl_mesh := _extract_first_mesh("res://assets_v4/pbot_streetlight_led.glb")
	if sl_mesh:
		_spawn_chunked_multimesh("MM_PBOT_Lights", sl_mesh, data.get("streetlights", []), PROP_CHUNK_SIZE, 0.0, 420.0, 40.0, false, 1, yaw_tf, streetlights_nodes)

	var hyd_mesh := _extract_first_mesh("res://assets_v4/fire_hydrant_real.glb")
	if hyd_mesh:
		var hyd_tf := func(h): return Transform3D(Basis.IDENTITY, Vector3(float(h[0]), float(h[1]), float(h[2])))
		_spawn_chunked_multimesh("MM_Hydrants", hyd_mesh, data.get("hydrants_3d", []), PROP_CHUNK_SIZE, 0.0, 260.0, 30.0, false, 1, hyd_tf, hydrants_nodes)

	# 4. OFFICIAL PORTLAND PBOT SIGNS (STOP, SPEED 20, PED/BIKE, GREEN STREET-NAME), TRIMET POLES, BIKE RACKS, TRAFFIC SIGNALS & GAS METERS!
	var street_specs := [
		["MM_Sign_STOP",       "res://assets_v4/pbot_sign_stop.glb",            "signs_stop",       240.0, true],
		["MM_Sign_Speed20",    "res://assets_v4/pbot_sign_speed20.glb",         "signs_speed20",    220.0, true],
		["MM_Sign_PedBike",    "res://assets_v4/pbot_sign_pedbike.glb",         "signs_pedbike",    220.0, true],
		["MM_Sign_StreetName", "res://assets_v4/pbot_sign_streetname.glb",      "signs_streetname", 260.0, true],
		["MM_TriMet_Poles",    "res://assets_v4/trimet_bus_stop_pole.glb",      "trimet_poles",     280.0, true],
		["MM_BikeRacks",       "res://assets_v4/pbot_bike_rack_staple.glb",     "bike_racks",       190.0, false],
		["MM_TrafficSignals",  "res://assets_v4/pbot_traffic_signal_gantry.glb","signal_gantries",  460.0, false],
		["MM_NWN_GasMeters",   "res://assets_v4/utility_gas_meter_nwn.glb",     "gas_meters",       150.0, false],
	]
	for sp in street_specs:
		var m := _extract_first_mesh(sp[1])
		if m:
			m = m.duplicate() as Mesh
			if sp[4]: _polish_alpha_sign_mesh(m)
			_spawn_chunked_multimesh(sp[0], m, data.get(sp[2], []), PROP_CHUNK_SIZE, 0.0, float(sp[3]), 25.0, false, 1, yaw_tf, furniture_nodes)

	print("  MultiMeshWorldBuilder V6: %d tree, %d grass, %d light, %d hydrant, %d street-furniture chunks!" % [
		trees_nodes.size(), grass_nodes.size(), streetlights_nodes.size(), hydrants_nodes.size(), furniture_nodes.size()
	])
	return data
