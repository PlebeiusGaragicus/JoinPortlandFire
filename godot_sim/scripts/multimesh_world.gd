class_name MultiMeshWorldBuilder
extends Node3D
## V6 60 FPS SPATIAL-CHUNKED GPU MULTIMESH WORLD BUILDER:
##   - 2-Tier Spatial-Chunked PNW Urban Forest (Full 3D Branching Trees 0-580m + 18-tri Distant LOD 560-2200m!)
##   - ~4,500 Lush 3D PNW Grass Tufts along Curbs, Planting Strips, Bioswales & Front Yards (culled @ 72m!)
##   - 848 Razor-Smooth PBOT Cobra-Head LED Streetlights & 320 Portland Water Bureau Fire Hydrants!
##   - Official PortlandMaps PBOT Signs (STOP, Speed 20, Ped/Bike, Green Street-Name), TriMet Bus Stop Poles,
##     Portland Staple Bike Racks, Traffic Signal Cantilever Gantries & NW Natural Gas Shutoff Meters!

const TREE_CHUNK_SIZE: float = 70.0
## Station 9 lot (world X/Z). Trees rooted in here put their canopy through the brick walls into the bays.
const ST9_TREE_EXCLUSION := Rect2(-27.0, -18.5, 32.5, 29.0)   # x -27.0..+5.5, z -18.5..+10.5
const PROP_CHUNK_SIZE: float = 180.0
const GRASS_CHUNK_SIZE: float = 90.0

const AERIAL_CLUTTER_SCALE: float = 0.55   ## Tier 1: signs, fences & yard clutter draw to this share of their normal range

var trees_nodes: Array[Node3D] = []        ## Every tree chunk (all three tiers below), for layer toggles
var tree_hi_nodes: Array[Node3D] = []      ## 0-118 m hero trees
var tree_mid_nodes: Array[Node3D] = []     ## 118-420 m mid-detail trees
var tree_lod_nodes: Array[Node3D] = []     ## 420-2300 m 18-tri trees
var streetlights_nodes: Array[Node3D] = []
var hydrants_nodes: Array[Node3D] = []
var furniture_nodes: Array[Node3D] = []
var grass_nodes: Array[Node3D] = []
var foliage_shaders: Array[ShaderMaterial] = []
var aerial_lod_tier: int = 0
var _aerial_hidden: Dictionary = {}        # Node3D -> visibility to restore
var _aerial_ranges: Dictionary = {}        # GeometryInstance3D -> [begin, begin_margin, end, end_margin] to restore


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
			if is_grass or "needle" in nm or "leaf" in nm or "leaves" in nm or "fir" in nm or "foliage" in nm or "maple" in nm or "grass" in nm or "shrub" in nm or "hydrangea" in nm or "flower" in nm or "arborvitae" in nm or "chainlink" in nm:
				sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
				sm.alpha_scissor_threshold = 0.36 if is_grass else 0.38
				sm.alpha_antialiasing_mode = BaseMaterial3D.ALPHA_ANTIALIASING_ALPHA_TO_COVERAGE
				sm.alpha_antialiasing_edge = 0.30
				sm.cull_mode = BaseMaterial3D.CULL_DISABLED
				if not ("chainlink" in nm):
					sm.backlight_enabled = true
					sm.backlight = Color(0.32, 0.50, 0.18)
				sm.roughness = 0.66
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
		# Godot measures visibility_range to the chunk AABB center -> pad BOTH begin (>0) and end equally
		# so consecutive LOD tiers hand off cleanly with ZERO double-draw overlap and ZERO near popping!
		var half_diag := chunk_size * 0.72
		mmi.visibility_range_begin = (vis_begin + half_diag) if vis_begin > 0.0 else 0.0
		mmi.visibility_range_begin_margin = fade_margin if vis_begin > 0.0 else 0.0
		mmi.visibility_range_end = vis_end + half_diag
		mmi.visibility_range_end_margin = fade_margin
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mmi)
		out_arr.append(mmi)


## Edits the shared array in place, so trunk colliders and the destruction index lose the same trees.
## Species and MultiMesh slots go by row number: the last row fills each gap so every other tree keeps its own.
func _drop_station9_trees(rows: Array) -> int:
	var dropped := 0
	for i in range(rows.size() - 1, -1, -1):
		if ST9_TREE_EXCLUSION.has_point(Vector2(float(rows[i][0]), float(rows[i][2]))):
			rows[i] = rows[-1]
			rows.pop_back()
			dropped += 1
	return dropped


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
	var st9_dropped := _drop_station9_trees(conifers) + _drop_station9_trees(broadleaves)
	print("  MultiMeshWorldBuilder: %d trees removed from the Station 9 lot" % st9_dropped)

	var fir_tf := func(t):
		# Real towering Portland Douglas Firs & Western Red Cedars (12-28m tall!)
		var s := clampf(float(t[3]) / 13.0, 0.72, 2.35)
		return Transform3D(Basis(Vector3.UP, float(t[4])).scaled(Vector3(s, s, s)), Vector3(float(t[0]), float(t[1]), float(t[2])))
	var maple_tf := func(t):
		# Grand overarching Portland Bigleaf Maples, Birches & Elms (9-20m canopy!)
		var s := clampf(float(t[3]) / 9.8, 0.70, 2.05)
		return Transform3D(Basis(Vector3.UP, float(t[4])).scaled(Vector3(s, s, s)), Vector3(float(t[0]), float(t[1]), float(t[2])))
	var yaw_tf := func(p):
		return Transform3D(Basis(Vector3.UP, float(p[3])), Vector3(float(p[0]), float(p[1]), float(p[2])))
	var yaw_scale_tf := func(p):
		var sc := float(p[4]) if p.size() > 4 else 1.0
		return Transform3D(Basis(Vector3.UP, float(p[3])).scaled(Vector3(sc, sc, sc)), Vector3(float(p[0]), float(p[1]), float(p[2])))
	var grass_tf := func(g):
		var s := float(g[3])
		return Transform3D(Basis(Vector3.UP, float(g[4])).scaled(Vector3(s, s * 0.95, s)), Vector3(float(g[0]), float(g[1]), float(g[2])))

	# 1. V10 AAA 2-TIER SPATIAL-CHUNKED PACIFIC NORTHWEST URBAN FOREST (Douglas Fir, Bigleaf Maple, Oregon Oak & Flowering Cherry w/ Backlit SSS Wind Sway!)
	var fol_sh := load("res://shaders/foliage_wind_sss.gdshader") as Shader
	var apply_v10 := func(m: Mesh, h: float, bl: Color):
		if fol_sh == null or m.get_surface_count() < 2:
			_polish_foliage_mesh(m)
			return
		var sm := m.surface_get_material(1) as StandardMaterial3D
		if sm == null:
			_polish_foliage_mesh(m)
			return
		var sh := ShaderMaterial.new()
		sh.shader = fol_sh
		if sm.albedo_texture: sh.set_shader_parameter("albedo_tex", sm.albedo_texture)
		if sm.normal_texture: sh.set_shader_parameter("normal_tex", sm.normal_texture)
		if sm.roughness_texture: sh.set_shader_parameter("roughness_tex", sm.roughness_texture)
		sh.set_shader_parameter("canopy_height", h)
		sh.set_shader_parameter("backlight_color", bl)
		m.surface_set_material(1, sh)
		foliage_shaders.append(sh)

	# 3-TIER SPATIAL-CHUNKED URBAN FOREST (70m chunks, ZERO tier overlap, ~10x fewer triangles for 40-55 FPS!):
	#   Tier 1 (0..115m):   V10 Botanical Hero Trees (3.4K-4.0K tris, backlit SSS wind-sway, SHADOWS ON, Layer 1)
	#   Tier 2 (115..420m): Crisp Mid-Detail PNW Trees (700 tris, shadows OFF, Layer 8 -> skipped by mirrors!)
	#   Tier 3 (420..2300m): Lightweight Far Skyline Forest LOD (18 tris, shadows OFF, Layer 8)
	var fir_hi := _extract_first_mesh("res://assets_v4/v10_tree_douglas_fir.glb")
	var fir_mid := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir.glb")
	if fir_mid:
		fir_mid = fir_mid.duplicate() as Mesh; _polish_foliage_mesh(fir_mid)
	if fir_hi:
		fir_hi = fir_hi.duplicate() as Mesh; apply_v10.call(fir_hi, 14.0, Color(0.56, 0.84, 0.22))
		_spawn_chunked_multimesh("MM_Fir_Hi", fir_hi, conifers, TREE_CHUNK_SIZE, 0.0, 118.0, 16.0, true, 1, fir_tf, tree_hi_nodes)
		if fir_mid:
			_spawn_chunked_multimesh("MM_Fir_Mid", fir_mid, conifers, TREE_CHUNK_SIZE, 118.0, 420.0, 22.0, false, 8, fir_tf, tree_mid_nodes)
	elif fir_mid:
		_spawn_chunked_multimesh("MM_Fir_Hi", fir_mid, conifers, TREE_CHUNK_SIZE, 0.0, 420.0, 22.0, true, 1, fir_tf, tree_mid_nodes)

	var fir_lod := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir_lod.glb")
	if fir_lod:
		fir_lod = fir_lod.duplicate() as Mesh; _polish_foliage_mesh(fir_lod)
		_spawn_chunked_multimesh("MM_Fir_LOD", fir_lod, conifers, 180.0, 420.0, 2300.0, 40.0, false, 8, fir_tf, tree_lod_nodes)

	var b_split := [[], [], []]
	for bi in range(broadleaves.size()):
		b_split[0 if (bi % 10) < 5 else (1 if (bi % 10) < 8 else 2)].append(broadleaves[bi])
	var maple_mid := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak.glb")
	if maple_mid:
		maple_mid = maple_mid.duplicate() as Mesh; _polish_foliage_mesh(maple_mid)
	var v10_broad_ok := false
	for spec in [
		["MM_Maple_Hi",  "res://assets_v4/v10_tree_bigleaf_maple.glb",    b_split[0], 10.5, Color(0.68, 0.88, 0.22)],
		["MM_Oak_Hi",    "res://assets_v4/v10_tree_oregon_oak.glb",       b_split[1], 10.0, Color(0.64, 0.82, 0.20)],
		["MM_Cherry_Hi", "res://assets_v4/v10_tree_flowering_cherry.glb", b_split[2],  8.8, Color(1.00, 0.58, 0.70)],
	]:
		var tm := _extract_first_mesh(spec[1])
		if tm:
			v10_broad_ok = true
			tm = tm.duplicate() as Mesh
			apply_v10.call(tm, spec[3], spec[4])
			_spawn_chunked_multimesh(spec[0], tm, spec[2], TREE_CHUNK_SIZE, 0.0, 115.0, 16.0, true, 1, maple_tf, tree_hi_nodes)
	if v10_broad_ok and maple_mid:
		_spawn_chunked_multimesh("MM_Broad_Mid", maple_mid, broadleaves, TREE_CHUNK_SIZE, 115.0, 410.0, 22.0, false, 8, maple_tf, tree_mid_nodes)
	elif maple_mid:
		_spawn_chunked_multimesh("MM_Maple_Hi", maple_mid, broadleaves, TREE_CHUNK_SIZE, 0.0, 410.0, 22.0, true, 1, maple_tf, tree_mid_nodes)

	var maple_lod := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak_lod.glb")
	if maple_lod:
		maple_lod = maple_lod.duplicate() as Mesh; _polish_foliage_mesh(maple_lod)
		_spawn_chunked_multimesh("MM_Maple_LOD", maple_lod, broadleaves, 180.0, 410.0, 2100.0, 40.0, false, 8, maple_tf, tree_lod_nodes)

	trees_nodes.append_array(tree_hi_nodes)
	trees_nodes.append_array(tree_mid_nodes)
	trees_nodes.append_array(tree_lod_nodes)

	# 2. LUSH 3D PNW GRASS TUFTS ALONG CURBS, PLANTING STRIPS, BIOSWALES & FRONT YARDS (Culled @ 95m!)
	var grass_m := _extract_first_mesh("res://assets_v4/grass_tuft_pnw.glb")
	if grass_m:
		grass_m = grass_m.duplicate() as Mesh; _polish_foliage_mesh(grass_m, true)
		_spawn_chunked_multimesh("MM_GrassTufts", grass_m, data.get("grass_tufts", []), GRASS_CHUNK_SIZE, 0.0, 95.0, 18.0, false, 1, grass_tf, grass_nodes)

	# 3. OFFICIAL PBOT COBRA-HEAD LED STREETLIGHTS (WITH SHADOWS!), PGE POWER POLES (WITH SHADOWS!) & FIRE HYDRANTS!
	var sl_mesh := _extract_first_mesh("res://assets_v4/pbot_streetlight_led.glb")
	if sl_mesh:
		_spawn_chunked_multimesh("MM_PBOT_Lights", sl_mesh, data.get("streetlights", []), PROP_CHUNK_SIZE, 0.0, 440.0, 40.0, true, 1, yaw_tf, streetlights_nodes)

	var pole_mesh := _extract_first_mesh("res://assets_v4/power_pole_pge.glb")
	if pole_mesh:
		_spawn_chunked_multimesh("MM_PGE_PowerPoles", pole_mesh, data.get("power_poles", []), PROP_CHUNK_SIZE, 0.0, 520.0, 40.0, true, 1, yaw_tf, furniture_nodes)

	var hyd_mesh := _extract_first_mesh("res://assets_v4/fire_hydrant_real.glb")
	if hyd_mesh:
		var hyd_tf := func(h): return Transform3D(Basis.IDENTITY, Vector3(float(h[0]), float(h[1]), float(h[2])))
		_spawn_chunked_multimesh("MM_Hydrants", hyd_mesh, data.get("hydrants_3d", []), PROP_CHUNK_SIZE, 0.0, 260.0, 30.0, true, 1, hyd_tf, hydrants_nodes)

	var sign_yaw_tf := func(p):
		# PBOT sign rotation convention faces +90° relative to sign plate normal -> align cleanly facing oncoming drivers!
		return Transform3D(Basis(Vector3.UP, float(p[3]) + PI * 0.5), Vector3(float(p[0]), float(p[1]), float(p[2])))

	# 4. OFFICIAL PORTLAND PBOT SIGNS, TRIMET POLES, BIKE RACKS, GAS METERS, ELECTRIC METERS & WATER METERS!
	# (Note: Static MM_TrafficSignals removed — replaced by live Red/Yellow/Green + Opticom TrafficSignalController!)
	var street_specs := [
		["MM_Sign_STOP",       "res://assets_v4/pbot_sign_stop.glb",            "signs_stop",       240.0, true,  true,  true],
		["MM_Sign_Speed20",    "res://assets_v4/pbot_sign_speed20.glb",         "signs_speed20",    220.0, true,  false, true],
		["MM_Sign_PedBike",    "res://assets_v4/pbot_sign_pedbike.glb",         "signs_pedbike",    220.0, true,  false, true],
		["MM_Sign_StreetName", "res://assets_v4/pbot_sign_streetname.glb",      "signs_streetname", 260.0, true,  false, false],
		["MM_TriMet_Poles",    "res://assets_v4/trimet_bus_stop_pole.glb",      "trimet_poles",     280.0, true,  true,  false],
		["MM_BikeRacks",       "res://assets_v4/pbot_bike_rack_staple.glb",     "bike_racks",       190.0, false, false, false],
		["MM_NWN_GasMeters",   "res://assets_v4/utility_gas_meter_nwn.glb",     "gas_meters",       150.0, false, false, false],
		["MM_PGE_ElecMeters",  "res://assets_v4/utility_electric_meter.glb",    "electric_meters",  150.0, false, false, false],
		["MM_PWB_WaterMeters", "res://assets_v4/water_meter_box.glb",           "water_meters",     130.0, false, false, false],
	]
	for sp in street_specs:
		var m := _extract_first_mesh(sp[1])
		if m:
			m = m.duplicate() as Mesh
			if sp[4]: _polish_alpha_sign_mesh(m)
			var tf_fn: Callable = sign_yaw_tf if bool(sp[6]) else yaw_tf
			_spawn_chunked_multimesh(sp[0], m, data.get(sp[2], []), PROP_CHUNK_SIZE, 0.0, float(sp[3]), 25.0, bool(sp[5]), 1, tf_fn, furniture_nodes)

	# 5. V8 1:1 STREET-VIEW YARD MICRO-DETAILS (Bushes, Flowers, Boxwood Hedges, Arborvitae, Bark Dust, Red Picket Fence, Red Lattice Arbor, Cedar/Wire/Chainlink Fences & Mossy Stone Walls!)
	var yard_specs := [
		["MM_PNW_Bushes",       "res://assets_v4/bush_pnw_shrub.glb",         "bushes",             210.0, true,  true],
		["MM_Flowers_White",    "res://assets_v4/flower_white_hydrangea.glb", "flowers_white",      185.0, true,  true],
		["MM_Flowers_Color",    "res://assets_v4/flower_pnw_blooms.glb",      "flowers_color",      175.0, true,  false],
		["MM_Hedge_Boxwood",    "res://assets_v4/hedge_boxwood_row.glb",      "hedges_boxwood",     220.0, false, true],
		["MM_Hedge_Arborvitae", "res://assets_v4/hedge_arborvitae.glb",       "hedges_arborvitae",  240.0, true,  true],
		["MM_BarkDust_Beds",    "res://assets_v4/bark_mulch_bed.glb",         "bark_beds",          175.0, false, false],
		["MM_Fence_PicketRed",  "res://assets_v4/fence_picket_red.glb",       "fences_picket_red",  230.0, false, true],
		["MM_Arbor_LatticeRed", "res://assets_v4/arbor_lattice_red.glb",      "arbors_red",         230.0, false, true],
		["MM_Fence_CedarWire",  "res://assets_v4/fence_cedar_wire.glb",       "fences_cedar_wire",  220.0, false, true],
		["MM_Fence_CedarPriv",  "res://assets_v4/fence_wood_cedar.glb",       "fences_cedar",       240.0, false, true],
		["MM_Fence_Chainlink",  "res://assets_v4/fence_chainlink.glb",        "fences_chainlink",   200.0, true,  false],
		["MM_RetainingWalls",   "res://assets_v4/retaining_wall_stone.glb",   "retaining_walls",    230.0, false, true],
	]
	for ys in yard_specs:
		var ym := _extract_first_mesh(ys[1])
		if ym:
			ym = ym.duplicate() as Mesh
			if ys[4]: _polish_foliage_mesh(ym, false)
			_spawn_chunked_multimesh(ys[0], ym, data.get(ys[2], []), 160.0, 0.0, float(ys[3]), 25.0, bool(ys[5]), 1, yaw_scale_tf, furniture_nodes)

	print("  MultiMeshWorldBuilder V8: %d tree, %d grass, %d light, %d hydrant, %d street+yard+pole chunks (SHADOWS ON)!" % [
		trees_nodes.size(), grass_nodes.size(), streetlights_nodes.size(), hydrants_nodes.size(), furniture_nodes.size()
	])
	return data


# =============================================================================
# AERIAL (GOD-MODE) LOD
# =============================================================================

## 0 = full ground detail, 1 = medium altitude, 2 = high altitude. Always starts from the ground state, so any order
## of tiers restores exactly. Driven by AerialLODOptimizer.
func set_aerial_lod_tier(tier: int) -> void:
	_restore_ground_detail()
	aerial_lod_tier = clampi(tier, 0, 2)
	if aerial_lod_tier == 0:
		return

	_aerial_hide(grass_nodes)
	_aerial_hide(hydrants_nodes)
	if aerial_lod_tier == 1:
		if not tree_mid_nodes.is_empty():
			_aerial_hide(tree_hi_nodes)
			_promote(tree_mid_nodes)
			# Mid and far chunks differ in size, so their hand-off leaves a treeless ring that only shows from the air.
			# Start the far trees early enough that the two tiers always overlap.
			var mid_end := INF
			for n in tree_mid_nodes:
				mid_end = minf(mid_end, (n as GeometryInstance3D).visibility_range_end)
			var chunk_reach := (TREE_CHUNK_SIZE + 180.0) * 0.72
			for n in tree_lod_nodes:
				var g := n as GeometryInstance3D
				_remember_range(g)
				g.visibility_range_begin = minf(g.visibility_range_begin, maxf(0.0, mid_end - chunk_reach))
		for n in furniture_nodes:
			var g := n as GeometryInstance3D
			_remember_range(g)
			g.visibility_range_end *= AERIAL_CLUTTER_SCALE
	else:
		_aerial_hide(furniture_nodes)
		if not tree_lod_nodes.is_empty():
			_aerial_hide(tree_hi_nodes)
			_aerial_hide(tree_mid_nodes)
			_promote(tree_lod_nodes)
			for n in tree_lod_nodes:                              # 9.2K trees x 18 tris: cheap enough to never cull
				(n as GeometryInstance3D).visibility_range_end = 0.0


## Re-applies the tier if a layer toggle made hidden chunks visible again. Cheap enough to call on a timer.
func refresh_aerial_lod() -> void:
	for group: Array[Node3D] in [grass_nodes, hydrants_nodes, tree_hi_nodes, tree_mid_nodes, furniture_nodes]:
		if not group.is_empty() and _aerial_hidden.has(group[0]) and group[0].visible:
			for n in group:
				_aerial_hidden[n] = true
				n.visible = false


func _restore_ground_detail() -> void:
	# The far trees are never hidden here, so they carry the current state of the user's tree-layer toggle
	var trees_on := tree_lod_nodes.is_empty() or tree_lod_nodes[0].visible
	for n: Node3D in _aerial_hidden:
		n.visible = _aerial_hidden[n]
	if not _aerial_hidden.is_empty() and not trees_on:
		for n in trees_nodes:
			n.visible = false
	_aerial_hidden.clear()
	for g: GeometryInstance3D in _aerial_ranges:
		var r: Array = _aerial_ranges[g]
		g.visibility_range_begin = r[0]
		g.visibility_range_begin_margin = r[1]
		g.visibility_range_end = r[2]
		g.visibility_range_end_margin = r[3]
	_aerial_ranges.clear()


func _aerial_hide(nodes: Array[Node3D]) -> void:
	for n in nodes:
		_aerial_hidden[n] = n.visible
		n.visible = false


## Draw from the camera outwards instead of from the tier's normal start distance.
func _promote(nodes: Array[Node3D]) -> void:
	for n in nodes:
		var g := n as GeometryInstance3D
		_remember_range(g)
		g.visibility_range_begin = 0.0
		g.visibility_range_begin_margin = 0.0


func _remember_range(g: GeometryInstance3D) -> void:
	if not _aerial_ranges.has(g):
		_aerial_ranges[g] = [g.visibility_range_begin, g.visibility_range_begin_margin, g.visibility_range_end, g.visibility_range_end_margin]
