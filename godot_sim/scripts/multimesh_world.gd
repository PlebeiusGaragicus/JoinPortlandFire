class_name MultiMeshWorldBuilder
extends Node3D
## V6 60 FPS SPATIAL-CHUNKED GPU MULTIMESH WORLD BUILDER:
##   - 2-Tier Spatial-Chunked PNW Urban Forest (Full 3D Branching Trees 0-580m + 18-tri Distant LOD 560-2200m!)
##   - ~4,500 Lush 3D PNW Grass Tufts along Curbs, Planting Strips, Bioswales & Front Yards (culled @ 72m!)
##   - 848 Razor-Smooth PBOT Cobra-Head LED Streetlights & 320 Portland Water Bureau Fire Hydrants!
##   - Official PortlandMaps PBOT Signs (STOP, Speed 20, Ped/Bike, Green Street-Name), TriMet Bus Stop Poles,
##     Portland Staple Bike Racks, Traffic Signal Cantilever Gantries & NW Natural Gas Shutoff Meters!

const TREE_CHUNK_SIZE: float = 64.0
const TREE_SHADOW_CHUNK_SIZE: float = 95.0
const TREE_LOD_CHUNK_SIZE: float = 260.0
const TREE_HI_END_M: float = 50.0
const TREE_MID_BEGIN_M: float = 46.0
const TREE_MID_END_M: float = 230.0
const TREE_LOD_BEGIN_M: float = 215.0
const TREE_LOD_END_M: float = 1800.0
const TREE_SHADOW_END_M: float = 95.0
## Station 9 lot (world X/Z). Trees rooted in here put their canopy through the brick walls into the bays.
const ST9_TREE_EXCLUSION := Rect2(-27.0, -18.5, 32.5, 29.0)   # x -27.0..+5.5, z -18.5..+10.5
const PROP_CHUNK_SIZE: float = 160.0
const YARD_CHUNK_SIZE: float = 110.0
const SMALL_PROP_CHUNK_SIZE: float = 80.0
const GRASS_CHUNK_SIZE: float = 65.0
const CHUNK_RANGE_PAD_RATIO: float = 0.56

const AERIAL_CLUTTER_SCALE: float = 0.55   ## Tier 1: signs, fences & yard clutter draw to this share of their normal range

const BASE_WIND_STRENGTH: float = 0.35
const BASE_WIND_SPEED: float = 1.00
const BASE_WIND_DIR := Vector2(0.82, 0.57)
const WAKE_GRID_CELL_M: float = 28.0
const WAKE_DECAY_RATE: float = 1.85
const WET_POLL_INTERVAL_S: float = 0.25

# Pre-cached StringName uniform & metadata keys (zero per-frame allocations!)
const _P_WIND_STRENGTH: StringName = &"wind_strength"
const _P_WIND_SPEED: StringName = &"wind_speed"
const _P_WIND_DIR: StringName = &"wind_direction"
const _P_WETNESS: StringName = &"wetness"
const _P_DRY_RGH: StringName = &"dry_roughness"
const _P_NORMAL_DEPTH: StringName = &"normal_depth"
const _P_AO_STRENGTH: StringName = &"ao_strength"
const _P_BACKLIGHT_STRENGTH: StringName = &"backlight_strength"
const _P_ALBEDO_TINT: StringName = &"albedo_tint"
const _M_DRY_RGH: StringName = &"dry_roughness"
const _M_DRY_ALB: StringName = &"dry_albedo"
const _M_DRY_NS: StringName = &"dry_normal_scale"

var trees_nodes: Array[Node3D] = []        ## Every tree chunk (all tiers below), for layer toggles
var tree_hi_nodes: Array[Node3D] = []      ## 0-50 m (+pad ~86 m) hero trees (V10 backlit SSS, shadows delegated to mid proxy)
var tree_mid_nodes: Array[Node3D] = []     ## 46-230 m mid-detail trees (shadows OFF, layer 8)
var tree_shadow_nodes: Array[Node3D] = []  ## 0-95 m lightweight mid-LOD shadow-only tree proxies (5x fewer shadow tris!)
var tree_lod_nodes: Array[Node3D] = []     ## 215-1800 m 18-tri skyline trees (shadows ALWAYS OFF)
var streetlights_nodes: Array[Node3D] = []
var hydrants_nodes: Array[Node3D] = []
var furniture_nodes: Array[Node3D] = []
var grass_nodes: Array[Node3D] = []
var foliage_shaders: Array[ShaderMaterial] = []
var bark_materials: Array[StandardMaterial3D] = []
var wet_foliage_materials: Array[StandardMaterial3D] = []
var aerial_lod_tier: int = 0
var _aerial_hidden: Dictionary = {}        # Node3D -> visibility to restore
var _aerial_ranges: Dictionary = {}        # GeometryInstance3D -> [begin, begin_margin, end, end_margin] to restore

# V12-A5 Dynamic vehicle-wake foliage gust impulse & rain wetness sync state
var _foliage_shader_meta: Array[Dictionary] = []
var _foliage_density_grid: Dictionary = {} # Vector2i -> int (tree/hedge count per 28m cell)
var _wake_gust_strength: float = 0.0
var _wake_gust_dir: Vector2 = Vector2(0.82, 0.57)
var _wake_turbulence_phase: float = 0.0
var _last_gust_vehicle_pos: Vector3 = Vector3.ZERO
var _has_last_gust_pos: bool = false
var _wind_dirty: bool = false
var _wet_poll_accum: float = 0.0
var _last_synced_wetness: float = -1.0
var _base_wind_dir_norm: Vector2 = BASE_WIND_DIR.normalized()
var _last_wake_cell: Vector2i = Vector2i(999999, 999999)
var _last_wake_proximity: float = 0.34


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
					sm.backlight = Color(0.22, 0.38, 0.16)
				sm.roughness = 0.70
				mesh.surface_set_material(s, sm)
				if not ("chainlink" in nm):
					sm.set_meta("dry_roughness", sm.roughness)
					sm.set_meta("dry_albedo", sm.albedo_color)
					wet_foliage_materials.append(sm)
			elif "bark" in nm or "trunk" in nm or "wood" in nm or "stone" in nm or "moss" in nm:
				if "bark" in nm or "trunk" in nm:
					sm.roughness = clampf(maxf(sm.roughness, 0.84), 0.84, 0.96)
					sm.albedo_color = sm.albedo_color * Color(1.28, 1.25, 1.20)
				sm.set_meta("dry_roughness", sm.roughness)
				sm.set_meta("dry_albedo", sm.albedo_color)
				sm.set_meta("dry_normal_scale", sm.normal_scale)
				mesh.surface_set_material(s, sm)
				bark_materials.append(sm)


func _tune_lod_tree_foliage(mesh: Mesh, forest_backlight: Color, albedo_tint: Color) -> void:
	## Deepens 18-tri distant LOD tree canopies from bright lime-green to authentic PNW conifer & maple greens.
	if mesh == null:
		return
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		if mat is StandardMaterial3D:
			var sm := mat as StandardMaterial3D
			var nm := sm.resource_name.to_lower()
			if "foliage" in nm or "needle" in nm or "leaf" in nm or "leaves" in nm or "fir" in nm or "maple" in nm:
				sm.backlight_enabled = true
				sm.backlight = forest_backlight
				sm.albedo_color = albedo_tint if sm.albedo_texture != null else forest_backlight
				sm.roughness = 0.84
				sm.set_meta("dry_albedo", sm.albedo_color)
				sm.set_meta("dry_roughness", sm.roughness)


func _register_bark_surface(mesh: Mesh, surface_idx: int = 0) -> void:
	if mesh == null or surface_idx >= mesh.get_surface_count():
		return
	var mat := mesh.surface_get_material(surface_idx)
	if mat is StandardMaterial3D:
		var bm := mat.duplicate() as StandardMaterial3D
		var nm := bm.resource_name.to_lower()
		bm.metallic = 0.0
		if "bark" in nm or "trunk" in nm:
			bm.roughness = clampf(maxf(bm.roughness, 0.84), 0.84, 0.96)
			var lift := Color(1.42, 1.38, 1.32) if "conifer" in nm else Color(1.26, 1.24, 1.20)
			bm.albedo_color = bm.albedo_color * lift
		bm.set_meta("dry_roughness", clampf(bm.roughness, 0.72, 0.96))
		bm.set_meta("dry_albedo", bm.albedo_color)
		bm.set_meta("dry_normal_scale", bm.normal_scale)
		mesh.surface_set_material(surface_idx, bm)
		bark_materials.append(bm)


func _index_foliage_density(rows: Array) -> void:
	for row in rows:
		var key := Vector2i(int(floor(float(row[0]) / WAKE_GRID_CELL_M)), int(floor(float(row[2]) / WAKE_GRID_CELL_M)))
		_foliage_density_grid[key] = int(_foliage_density_grid.get(key, 0)) + 1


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
	cast_sh: bool, layer_mask: int, tf_builder: Callable, out_arr: Array[Node3D],
	pad_begin: bool = true, shadow_mode: int = -1, hard_vis_end: float = 0.0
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
		# Godot measures visibility_range to the chunk AABB center -> tight 0.56 pad + fade_margin
		# eliminates near-LOD range bloat (86 m vs 136 m!) while keeping handoffs 100% pop-free!
		var half_diag := chunk_size * CHUNK_RANGE_PAD_RATIO
		if vis_begin > 0.0:
			mmi.visibility_range_begin = (vis_begin + half_diag) if pad_begin else vis_begin
			mmi.visibility_range_begin_margin = fade_margin
		else:
			mmi.visibility_range_begin = 0.0
			mmi.visibility_range_begin_margin = 0.0
		mmi.visibility_range_end = hard_vis_end if hard_vis_end > 0.0 else (vis_end + half_diag)
		mmi.visibility_range_end_margin = fade_margin
		if shadow_mode >= 0:
			mmi.cast_shadow = shadow_mode as GeometryInstance3D.ShadowCastingSetting
		else:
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

	_foliage_density_grid.clear()
	_index_foliage_density(conifers)
	_index_foliage_density(broadleaves)
	_index_foliage_density(data.get("bushes", []))
	_index_foliage_density(data.get("hedges_boxwood", []))
	_index_foliage_density(data.get("hedges_arborvitae", []))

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
	var apply_v10 := func(m: Mesh, h: float, bl: Color, is_cherry: bool = false):
		_register_bark_surface(m, 0)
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
		sh.set_shader_parameter("dry_roughness", 0.84)
		sh.set_shader_parameter("normal_depth", 0.44)
		sh.set_shader_parameter("wind_strength", BASE_WIND_STRENGTH)
		sh.set_shader_parameter("wind_speed", BASE_WIND_SPEED)
		sh.set_shader_parameter("wind_direction", BASE_WIND_DIR.normalized())
		m.surface_set_material(1, sh)
		foliage_shaders.append(sh)
		_foliage_shader_meta.append({
			"mat": sh,
			"is_cherry": is_cherry,
			"base_backlight": 2.15,
			"base_dry_rgh": 0.84,
		})

	# 3-TIER SPATIAL-CHUNKED URBAN FOREST + LIGHTWEIGHT MID-LOD SHADOW PROXIES (V13-P3 Metal 4.0 45-60 FPS!):
	#   Tier 1 (0..50 m +pad ~86 m): V10 Botanical Hero Trees (3.4K-4.0K tris, backlit SSS, SHADOWS OFF -> 5x shadow cut!)
	#   Shadow Proxy (0..95 m):      712/824-tri Mid-LOD SHADOWS_ONLY proxies (cuts tree shadow tris by ~80%!)
	#   Tier 2 (46..230 m):          Crisp Mid-Detail PNW Trees (712-824 tris, SHADOWS OFF, Layer 8 -> skipped by mirrors!)
	#   Tier 3 (215..1800 m):        Lightweight Far Skyline Forest LOD (18 tris, 260m chunks, SHADOWS ALWAYS OFF, Layer 8)
	var fir_hi := _extract_first_mesh("res://assets_v4/v10_tree_douglas_fir.glb")
	var fir_mid := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir.glb")
	if fir_mid:
		fir_mid = fir_mid.duplicate() as Mesh; _polish_foliage_mesh(fir_mid)
	if fir_hi:
		fir_hi = fir_hi.duplicate() as Mesh; apply_v10.call(fir_hi, 14.0, Color(0.56, 0.84, 0.22), false)
		var fir_hi_cast_sh := (fir_mid == null)
		_spawn_chunked_multimesh("MM_Fir_Hi", fir_hi, conifers, TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, fir_hi_cast_sh, 1, fir_tf, tree_hi_nodes)
		if fir_mid:
			_spawn_chunked_multimesh("MM_Fir_Mid", fir_mid, conifers, TREE_CHUNK_SIZE, TREE_MID_BEGIN_M, TREE_MID_END_M, 14.0, false, 8, fir_tf, tree_mid_nodes)
			_spawn_chunked_multimesh("MM_Fir_Shadow", fir_mid, conifers, TREE_SHADOW_CHUNK_SIZE, 0.0, TREE_SHADOW_END_M, 0.0, true, 1, fir_tf, tree_shadow_nodes, false, GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY, TREE_SHADOW_END_M + 45.0)
	elif fir_mid:
		_spawn_chunked_multimesh("MM_Fir_Hi", fir_mid, conifers, TREE_CHUNK_SIZE, 0.0, TREE_MID_END_M, 14.0, true, 1, fir_tf, tree_mid_nodes)

	var fir_lod := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir_lod.glb")
	if fir_lod:
		fir_lod = fir_lod.duplicate() as Mesh; _polish_foliage_mesh(fir_lod)
		_tune_lod_tree_foliage(fir_lod, Color(0.14, 0.27, 0.15), Color(0.70, 0.80, 0.86))
		_spawn_chunked_multimesh("MM_Fir_LOD", fir_lod, conifers, TREE_LOD_CHUNK_SIZE, TREE_LOD_BEGIN_M, TREE_LOD_END_M, 24.0, false, 8, fir_tf, tree_lod_nodes, false)

	var b_split := [[], [], []]
	for bi in range(broadleaves.size()):
		b_split[0 if (bi % 10) < 5 else (1 if (bi % 10) < 8 else 2)].append(broadleaves[bi])
	var maple_mid := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak.glb")
	if maple_mid:
		maple_mid = maple_mid.duplicate() as Mesh; _polish_foliage_mesh(maple_mid)
	var v10_broad_ok := false
	var broad_hi_cast_sh := (maple_mid == null)
	for spec in [
		["MM_Maple_Hi",  "res://assets_v4/v10_tree_bigleaf_maple.glb",    b_split[0], 10.5, Color(0.68, 0.88, 0.22), false],
		["MM_Oak_Hi",    "res://assets_v4/v10_tree_oregon_oak.glb",       b_split[1], 10.0, Color(0.64, 0.82, 0.20), false],
		["MM_Cherry_Hi", "res://assets_v4/v10_tree_flowering_cherry.glb", b_split[2],  8.8, Color(1.00, 0.58, 0.70), true],
	]:
		var tm := _extract_first_mesh(spec[1])
		if tm:
			v10_broad_ok = true
			tm = tm.duplicate() as Mesh
			apply_v10.call(tm, spec[3], spec[4], bool(spec[5]))
			_spawn_chunked_multimesh(spec[0], tm, spec[2], TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, broad_hi_cast_sh, 1, maple_tf, tree_hi_nodes)
	if v10_broad_ok and maple_mid:
		_spawn_chunked_multimesh("MM_Broad_Mid", maple_mid, broadleaves, TREE_CHUNK_SIZE, TREE_MID_BEGIN_M, TREE_MID_END_M, 14.0, false, 8, maple_tf, tree_mid_nodes)
		_spawn_chunked_multimesh("MM_Broad_Shadow", maple_mid, broadleaves, TREE_SHADOW_CHUNK_SIZE, 0.0, TREE_SHADOW_END_M, 0.0, true, 1, maple_tf, tree_shadow_nodes, false, GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY, TREE_SHADOW_END_M + 45.0)
	elif maple_mid:
		_spawn_chunked_multimesh("MM_Maple_Hi", maple_mid, broadleaves, TREE_CHUNK_SIZE, 0.0, TREE_MID_END_M, 14.0, true, 1, maple_tf, tree_mid_nodes)

	var maple_lod := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak_lod.glb")
	if maple_lod:
		maple_lod = maple_lod.duplicate() as Mesh; _polish_foliage_mesh(maple_lod)
		_tune_lod_tree_foliage(maple_lod, Color(0.19, 0.31, 0.16), Color(0.76, 0.82, 0.84))
		_spawn_chunked_multimesh("MM_Maple_LOD", maple_lod, broadleaves, TREE_LOD_CHUNK_SIZE, TREE_LOD_BEGIN_M, TREE_LOD_END_M, 24.0, false, 8, maple_tf, tree_lod_nodes, false)

	trees_nodes.append_array(tree_hi_nodes)
	trees_nodes.append_array(tree_mid_nodes)
	trees_nodes.append_array(tree_shadow_nodes)
	trees_nodes.append_array(tree_lod_nodes)

	# 2. LUSH 3D PNW GRASS TUFTS ALONG CURBS, PLANTING STRIPS, BIOSWALES & FRONT YARDS (Tightened cull ~72m, shadows OFF, layer 8!)
	var grass_m := _extract_first_mesh("res://assets_v4/grass_tuft_pnw.glb")
	if grass_m:
		grass_m = grass_m.duplicate() as Mesh; _polish_foliage_mesh(grass_m, true)
		_spawn_chunked_multimesh("MM_GrassTufts", grass_m, data.get("grass_tufts", []), GRASS_CHUNK_SIZE, 0.0, 36.0, 10.0, false, 8, grass_tf, grass_nodes)

	# 3. OFFICIAL PBOT COBRA-HEAD LED STREETLIGHTS (WITH SHADOWS!), PGE POWER POLES (WITH SHADOWS!) & FIRE HYDRANTS!
	var sl_mesh := _extract_first_mesh("res://assets_v4/pbot_streetlight_led.glb")
	if sl_mesh:
		_spawn_chunked_multimesh("MM_PBOT_Lights", sl_mesh, data.get("streetlights", []), PROP_CHUNK_SIZE, 0.0, 195.0, 20.0, true, 1, yaw_tf, streetlights_nodes)

	var pole_mesh := _extract_first_mesh("res://assets_v4/power_pole_pge.glb")
	if pole_mesh:
		_spawn_chunked_multimesh("MM_PGE_PowerPoles", pole_mesh, data.get("power_poles", []), PROP_CHUNK_SIZE, 0.0, 210.0, 20.0, true, 1, yaw_tf, furniture_nodes)

	var hyd_mesh := _extract_first_mesh("res://assets_v4/fire_hydrant_real.glb")
	if hyd_mesh:
		var hyd_tf := func(h): return Transform3D(Basis.IDENTITY, Vector3(float(h[0]), float(h[1]), float(h[2])))
		_spawn_chunked_multimesh("MM_Hydrants", hyd_mesh, data.get("hydrants_3d", []), YARD_CHUNK_SIZE, 0.0, 85.0, 14.0, false, 1, hyd_tf, hydrants_nodes)

	var sign_yaw_tf := func(p):
		# PBOT sign rotation convention faces +90° relative to sign plate normal -> align cleanly facing oncoming drivers!
		return Transform3D(Basis(Vector3.UP, float(p[3]) + PI * 0.5), Vector3(float(p[0]), float(p[1]), float(p[2])))

	# 4. OFFICIAL PORTLAND PBOT SIGNS, TRIMET POLES, BIKE RACKS, GAS METERS, ELECTRIC METERS & WATER METERS!
	# (Note: Static MM_TrafficSignals removed — replaced by live Red/Yellow/Green + Opticom TrafficSignalController!)
	# [name, glb, json_key, vis_end, alpha_sign, cast_sh, sign_yaw, chunk_size, layer_mask]
	var street_specs := [
		["MM_Sign_STOP",       "res://assets_v4/pbot_sign_stop.glb",            "signs_stop",       105.0, true,  false, true,  120.0, 1],
		["MM_Sign_Speed20",    "res://assets_v4/pbot_sign_speed20.glb",         "signs_speed20",     95.0, true,  false, true,  120.0, 1],
		["MM_Sign_PedBike",    "res://assets_v4/pbot_sign_pedbike.glb",         "signs_pedbike",     95.0, true,  false, true,  120.0, 1],
		["MM_Sign_StreetName", "res://assets_v4/pbot_sign_streetname.glb",      "signs_streetname", 105.0, true,  false, false, 120.0, 1],
		["MM_TriMet_Poles",    "res://assets_v4/trimet_bus_stop_pole.glb",      "trimet_poles",     115.0, true,  false, false, 120.0, 1],
		["MM_BikeRacks",       "res://assets_v4/pbot_bike_rack_staple.glb",     "bike_racks",        48.0, false, false, false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_NWN_GasMeters",   "res://assets_v4/utility_gas_meter_nwn.glb",     "gas_meters",        38.0, false, false, false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_PGE_ElecMeters",  "res://assets_v4/utility_electric_meter.glb",    "electric_meters",   38.0, false, false, false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_PWB_WaterMeters", "res://assets_v4/water_meter_box.glb",           "water_meters",      32.0, false, false, false, SMALL_PROP_CHUNK_SIZE, 8],
	]
	for sp in street_specs:
		var m := _extract_first_mesh(sp[1])
		if m:
			m = m.duplicate() as Mesh
			if sp[4]: _polish_alpha_sign_mesh(m)
			var tf_fn: Callable = sign_yaw_tf if bool(sp[6]) else yaw_tf
			var cs: float = float(sp[7])
			var fm: float = 10.0 if cs <= SMALL_PROP_CHUNK_SIZE else 14.0
			_spawn_chunked_multimesh(sp[0], m, data.get(sp[2], []), cs, 0.0, float(sp[3]), fm, bool(sp[5]), int(sp[8]), tf_fn, furniture_nodes)

	# 5. V8 1:1 STREET-VIEW YARD MICRO-DETAILS (Tightened Station 9 draw budget; micro-clutter on layer 8!)
	# [name, glb, json_key, vis_end, is_foliage, cast_sh, chunk_size, layer_mask]
	var yard_specs := [
		["MM_PNW_Bushes",       "res://assets_v4/bush_pnw_shrub.glb",         "bushes",             42.0, true,  false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_Flowers_White",    "res://assets_v4/flower_white_hydrangea.glb", "flowers_white",      36.0, true,  false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_Flowers_Color",    "res://assets_v4/flower_pnw_blooms.glb",      "flowers_color",      36.0, true,  false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_Hedge_Boxwood",    "res://assets_v4/hedge_boxwood_row.glb",      "hedges_boxwood",     42.0, false, false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_Hedge_Arborvitae", "res://assets_v4/hedge_arborvitae.glb",       "hedges_arborvitae",  75.0, true,  false, YARD_CHUNK_SIZE,       1],
		["MM_BarkDust_Beds",    "res://assets_v4/bark_mulch_bed.glb",         "bark_beds",          36.0, false, false, SMALL_PROP_CHUNK_SIZE, 8],
		["MM_Fence_PicketRed",  "res://assets_v4/fence_picket_red.glb",       "fences_picket_red",  72.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Arbor_LatticeRed", "res://assets_v4/arbor_lattice_red.glb",      "arbors_red",         75.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Fence_CedarWire",  "res://assets_v4/fence_cedar_wire.glb",       "fences_cedar_wire",  65.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Fence_CedarPriv",  "res://assets_v4/fence_wood_cedar.glb",       "fences_cedar",       82.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Fence_Chainlink",  "res://assets_v4/fence_chainlink.glb",        "fences_chainlink",   65.0, true,  false, YARD_CHUNK_SIZE,       1],
		["MM_RetainingWalls",   "res://assets_v4/retaining_wall_stone.glb",   "retaining_walls",    82.0, false, false, YARD_CHUNK_SIZE,       1],
	]
	for ys in yard_specs:
		var ym := _extract_first_mesh(ys[1])
		if ym:
			ym = ym.duplicate() as Mesh
			if ys[4]:
				_polish_foliage_mesh(ym, false)
			elif String(ys[0]) == "MM_RetainingWalls" or String(ys[0]) == "MM_BarkDust_Beds":
				_register_bark_surface(ym, 0)
			var ycs: float = float(ys[6])
			var yfm: float = 10.0 if ycs <= SMALL_PROP_CHUNK_SIZE else 14.0
			_spawn_chunked_multimesh(ys[0], ym, data.get(ys[2], []), ycs, 0.0, float(ys[3]), yfm, bool(ys[5]), int(ys[7]), yaw_scale_tf, furniture_nodes)

	print("  MultiMeshWorldBuilder V13: %d tree (%d shadow proxies), %d grass, %d light, %d hydrant, %d street+yard+pole chunks | %d foliage shaders, %d wet bark/moss mats" % [
		trees_nodes.size(), tree_shadow_nodes.size(), grass_nodes.size(), streetlights_nodes.size(), hydrants_nodes.size(), furniture_nodes.size(),
		foliage_shaders.size(), bark_materials.size(),
	])
	return data


# =============================================================================
# V12-A5 DYNAMIC VEHICLE-WAKE FOLIAGE GUST IMPULSE & PNW RAIN WETNESS RESPONSE
# =============================================================================

func apply_vehicle_wind_gust(world_pos: Vector3, speed_mps: float) -> void:
	## Boosts multi-frequency Oregon wind sway & rustle turbulence on `foliage_shaders`
	## when Engine 9 (or responding apparatus) roars past trees & hedges. Smoothly decays in _process().
	var spd := absf(speed_mps)
	if _has_last_gust_pos:
		var dx := world_pos.x - _last_gust_vehicle_pos.x
		var dz := world_pos.z - _last_gust_vehicle_pos.z
		var d2 := dx * dx + dz * dz
		if d2 > 0.0025 and d2 < 1600.0:
			var inv_d := 1.0 / sqrt(d2)
			_wake_gust_dir = _wake_gust_dir.lerp(Vector2(dx * inv_d, dz * inv_d), 0.35).normalized()
	_last_gust_vehicle_pos = world_pos
	_has_last_gust_pos = true

	if spd < 2.2 or foliage_shaders.is_empty():
		return

	# O(1) cached spatial check of nearby PNW canopy & hedge density in a 3x3 neighborhood (~84m x 84m), zero allocations!
	var cx := int(floor(world_pos.x / WAKE_GRID_CELL_M))
	var cz := int(floor(world_pos.z / WAKE_GRID_CELL_M))
	var cell := Vector2i(cx, cz)
	var proximity := _last_wake_proximity
	if cell != _last_wake_cell:
		_last_wake_cell = cell
		var nearby := 0
		var ox := -1
		while ox <= 1:
			var oz := -1
			while oz <= 1:
				nearby += int(_foliage_density_grid.get(Vector2i(cx + ox, cz + oz), 0))
				oz += 1
			ox += 1
		proximity = clampf(0.34 + float(nearby) * 0.11, 0.34, 1.0)
		_last_wake_proximity = proximity

	# Aerodynamic slipstream scales smoothly from ~6 mph (2.5 m/s) up to Code 3 speed (~48 mph / 21.5 m/s)
	var speed_norm := clampf((spd - 2.2) / 19.0, 0.0, 1.0)
	var impulse := (speed_norm * speed_norm * 0.65 + speed_norm * 0.35) * proximity
	if impulse > 0.005:
		_wake_gust_strength = clampf(maxf(_wake_gust_strength, impulse), 0.0, 1.0)
		_wind_dirty = true
		_push_foliage_wind_uniforms()


func apply_rain_wetness(wetness: float) -> void:
	## Public hook to synchronize PNW foliage canopies, deeply furrowed mossy bark, hedges & grass
	## to Portland rain wetness (0..1) so trees look authentically damp and lush without turning plastic.
	var w := clampf(wetness, 0.0, 1.0)
	for sh: ShaderMaterial in foliage_shaders:
		if sh != null:
			sh.set_shader_parameter(_P_WETNESS, w)
	_apply_rain_wetness_internal(w)


func _process(delta: float) -> void:
	if _wake_gust_strength > 0.0001 or _wind_dirty:
		_wake_turbulence_phase += delta * (6.2 + _wake_gust_strength * 5.8)
		_wake_gust_strength *= exp(-WAKE_DECAY_RATE * delta)
		if _wake_gust_strength < 0.002:
			_wake_gust_strength = 0.0
			_wind_dirty = false
		_push_foliage_wind_uniforms()

	# Periodically mirror WeatherLightingController's `wetness` uniform onto bark, moss, hedges & foliage sheen
	if not foliage_shaders.is_empty():
		_wet_poll_accum += delta
		if _wet_poll_accum >= WET_POLL_INTERVAL_S:
			_wet_poll_accum = 0.0
			var raw_w: Variant = foliage_shaders[0].get_shader_parameter(_P_WETNESS)
			var cur_w: float = float(raw_w) if raw_w != null else 0.0
			if absf(cur_w - _last_synced_wetness) > 0.015:
				_apply_rain_wetness_internal(cur_w)


func _push_foliage_wind_uniforms() -> void:
	if foliage_shaders.is_empty():
		return
	var g := _wake_gust_strength
	var flutter := sin(_wake_turbulence_phase) * 0.14 * g + cos(_wake_turbulence_phase * 1.73) * 0.08 * g
	var w_strength := clampf(BASE_WIND_STRENGTH + g * 1.38 + flutter * 0.45, 0.0, 2.35)
	var w_speed := clampf(BASE_WIND_SPEED + g * 1.48 + flutter, 0.1, 2.85)
	var w_dir := _base_wind_dir_norm.lerp(_wake_gust_dir, g * 0.72).normalized()
	for sh: ShaderMaterial in foliage_shaders:
		if sh != null:
			sh.set_shader_parameter(_P_WIND_STRENGTH, w_strength)
			sh.set_shader_parameter(_P_WIND_SPEED, w_speed)
			sh.set_shader_parameter(_P_WIND_DIR, w_dir)


func _apply_rain_wetness_internal(raw_wetness: float) -> void:
	var w := clampf(raw_wetness, 0.0, 1.0)
	_last_synced_wetness = w
	# WeatherLightingController floors dry Portland road_wetness around 0.14..0.16 -> keep dry days crisp!
	var eff_wet := clampf((w - 0.16) / 0.82, 0.0, 1.0)

	# 1. Hero V10 PNW canopy ShaderMaterials (damp lush saturation + micro-normal relief, zero harsh plastic glare!)
	var cherry_tint := Color(lerpf(1.0, 1.02, eff_wet), lerpf(1.0, 0.96, eff_wet), lerpf(1.0, 0.99, eff_wet), 1.0)
	var green_tint := Color(lerpf(1.0, 0.93, eff_wet), lerpf(1.0, 1.05, eff_wet), lerpf(1.0, 0.94, eff_wet), 1.0)
	var nd_val := lerpf(0.44, 0.66, eff_wet)
	var ao_val := lerpf(0.42, 0.52, eff_wet)
	for meta: Dictionary in _foliage_shader_meta:
		var sh: ShaderMaterial = meta["mat"]
		if sh == null:
			continue
		var is_cherry: bool = bool(meta["is_cherry"])
		var base_bl: float = float(meta["base_backlight"])
		var base_rgh: float = float(meta["base_dry_rgh"])
		sh.set_shader_parameter(_P_DRY_RGH, lerpf(base_rgh, 0.70, eff_wet))
		sh.set_shader_parameter(_P_NORMAL_DEPTH, nd_val)
		sh.set_shader_parameter(_P_AO_STRENGTH, ao_val)
		sh.set_shader_parameter(_P_BACKLIGHT_STRENGTH, lerpf(base_bl, base_bl * 0.68, eff_wet))
		sh.set_shader_parameter(_P_ALBEDO_TINT, cherry_tint if is_cherry else green_tint)

	# 2. Deeply furrowed mossy PNW bark & stone walls (rich damp darkening + satin sheen, roughness strictly >= 0.46!)
	var bark_r_mul := lerpf(1.0, 0.72, eff_wet)
	var bark_g_mul := lerpf(1.0, 0.76, eff_wet)
	var bark_b_mul := lerpf(1.0, 0.70, eff_wet)
	var bark_spec := lerpf(0.22, 0.36, eff_wet)
	var bark_ns_mul := lerpf(1.0, 1.24, eff_wet)
	for bm: StandardMaterial3D in bark_materials:
		if bm == null:
			continue
		var dry_rgh: float = float(bm.get_meta(_M_DRY_RGH, 0.88))
		var dry_alb: Color = bm.get_meta(_M_DRY_ALB, Color.WHITE)
		var dry_ns: float = float(bm.get_meta(_M_DRY_NS, 1.0))
		bm.metallic = 0.0
		bm.roughness = lerpf(dry_rgh, clampf(dry_rgh * 0.62, 0.52, 0.64), eff_wet)
		bm.metallic_specular = bark_spec
		bm.normal_scale = dry_ns * bark_ns_mul
		bm.albedo_color = Color(dry_alb.r * bark_r_mul, dry_alb.g * bark_g_mul, dry_alb.b * bark_b_mul, dry_alb.a)

	# 3. Mid-tier canopies, PNW grass tufts, bushes & hedges (lush damp leaves, matte enough to avoid night streetlight glare!)
	var fol_r_mul := lerpf(1.0, 0.72, eff_wet)
	var fol_g_mul := lerpf(1.0, 0.79, eff_wet)
	var fol_b_mul := lerpf(1.0, 0.70, eff_wet)
	var fol_spec := lerpf(0.20, 0.26, eff_wet)
	for fm: StandardMaterial3D in wet_foliage_materials:
		if fm == null:
			continue
		var dry_rgh: float = float(fm.get_meta(_M_DRY_RGH, 0.70))
		var dry_alb: Color = fm.get_meta(_M_DRY_ALB, Color.WHITE)
		fm.metallic = 0.0
		fm.roughness = lerpf(dry_rgh, clampf(dry_rgh * 0.85, 0.60, 0.72), eff_wet)
		fm.metallic_specular = fol_spec
		fm.albedo_color = Color(dry_alb.r * fol_r_mul, dry_alb.g * fol_g_mul, dry_alb.b * fol_b_mul, dry_alb.a)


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
	_aerial_hide(tree_shadow_nodes)
	if aerial_lod_tier == 1:
		if not tree_mid_nodes.is_empty():
			_aerial_hide(tree_hi_nodes)
			_promote(tree_mid_nodes)
			# Mid and far chunks differ in size, so their hand-off leaves a treeless ring that only shows from the air.
			# Start the far trees early enough that the two tiers always overlap.
			var mid_end := INF
			for n in tree_mid_nodes:
				mid_end = minf(mid_end, (n as GeometryInstance3D).visibility_range_end)
			var chunk_reach := (TREE_CHUNK_SIZE + TREE_LOD_CHUNK_SIZE) * CHUNK_RANGE_PAD_RATIO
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
			if not tree_mid_nodes.is_empty():
				# Keep mid-detail trees visible right beneath the aerial camera (0..240 m) so foreground
				# trees stay lush instead of swapping to 18-tri cones, handing off to LOD at 225 m!
				for n in tree_mid_nodes:
					var g := n as GeometryInstance3D
					_remember_range(g)
					g.visibility_range_begin = 0.0
					g.visibility_range_begin_margin = 0.0
					g.visibility_range_end = 240.0
					g.visibility_range_end_margin = 15.0
				for n in tree_lod_nodes:
					var g := n as GeometryInstance3D
					_remember_range(g)
					g.visibility_range_begin = 225.0
					g.visibility_range_begin_margin = 15.0
					g.visibility_range_end = 0.0
					g.visibility_range_end_margin = 0.0
			else:
				_promote(tree_lod_nodes)
				for n in tree_lod_nodes:                              # 9.2K trees x 18 tris: cheap enough to never cull
					(n as GeometryInstance3D).visibility_range_end = 0.0


## Re-applies the tier if a layer toggle made hidden chunks visible again. Cheap enough to call on a timer.
func refresh_aerial_lod() -> void:
	_refresh_aerial_group(grass_nodes)
	_refresh_aerial_group(hydrants_nodes)
	_refresh_aerial_group(tree_hi_nodes)
	_refresh_aerial_group(tree_mid_nodes)
	_refresh_aerial_group(tree_shadow_nodes)
	_refresh_aerial_group(furniture_nodes)


func _refresh_aerial_group(group: Array[Node3D]) -> void:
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
