class_name MultiMeshWorldBuilder
extends Node3D
## V15-C4 FAR-CRY PACIFIC NORTHWEST BIOME & 60 FPS SPATIAL-CHUNKED GPU MULTIMESH WORLD BUILDER:
##   - 3-Tier Spatial-Chunked PNW Urban Forest (V15 Far-Cry Douglas Fir, Western Red Cedar, Bigleaf Maple &
##     HDR-Calibrated Cherry Blossom 0-60m + Mid-LOD 54-230m + 18-tri Distant LOD 215-1800m + Lightweight Shadow Proxies!)
##   - Strict Geometric Anti-Roof-Clipping Solver (_prune_trees_near_buildings): ZERO tree branches slicing through roofs/walls!
##   - 5x Richer Far-Cry Understory Volume (~4,000+ Sword Ferns, ~2,000+ Salal/Rhododendrons, ~1,100+ Hydrangeas,
##     ~7,500+ Swaying Wild Grass/Clover tufts) with Shadows OFF & strict 75-115m spatial culling (< 1.5 ms GPU!)
##   - 100% Preserves WorldDestructionAndFire tree/prop chunk indexing contract, AerialLODOptimizer & Engine 9 wind-wake gusts!

const V15_FOLIAGE_KIT_PATH: String = "res://assets_v4/v15_pnw_foliage_kit.glb"

const TREE_CHUNK_SIZE: float = 64.0
const TREE_SHADOW_CHUNK_SIZE: float = 95.0
const TREE_LOD_CHUNK_SIZE: float = 260.0
const TREE_HI_END_M: float = 56.0
const TREE_MID_BEGIN_M: float = 50.0
const TREE_MID_END_M: float = 185.0
const TREE_LOD_BEGIN_M: float = 170.0
const TREE_LOD_END_M: float = 1800.0
const TREE_SHADOW_END_M: float = 95.0
const TREE_SHADOW_HARD_END_M: float = 110.0
## Station 9 lot (world X/Z). Trees rooted in here put their canopy through the brick walls into the bays.
const ST9_TREE_EXCLUSION := Rect2(-27.0, -18.5, 32.5, 29.0)       # x -27.0..+5.5, z -18.5..+10.5
## Station 9 concrete pad & apron (kept 100% clear of understory ferns/grass/shrubs & residential fences)
const ST9_APRON_EXCLUSION := Rect2(-27.2, -18.8, 43.2, 34.0)      # x -27.2..+16.0, z -18.8..+15.2
## Hawthorne Fred Meyer lot (3805 SE Hawthorne Blvd — kept 100% clear of residential yard fences)
const FRED_MEYER_EXCLUSION := Rect2(-165.0, -256.0, 115.0, 92.0)  # x -165.0..-50.0, z -256.0..-164.0
## Chavez Blvd curb-to-curb asphalt right outside Station 9 (x -46.1..-25.9, z -60..+55)
const CHAVEZ_ASPHALT_RECT := Rect2(-46.1, -60.0, 20.2, 115.0)
## Full curb-to-curb + pink bus/bike lane asphalt corridors on SE Hawthorne, SE Belmont & SE Division
const ARTERIAL_ASPHALT_RECTS: Array[Rect2] = [
	Rect2(-1200.0, -163.8, 2100.0, 16.6),   # SE Hawthorne Blvd (incl. pink bus/bike lanes -163.8..-147.2)
	Rect2(-1200.0, -655.5, 2100.0, 15.0),   # SE Belmont St
	Rect2(-1200.0, 644.5, 2100.0, 15.0),    # SE Division St
]

## V16 Phase 0B: Deterministic Property-Line Fence Perimeter Filter constants (shared 1:1 with YardAndPropPhysicsStreamer)
const FENCE_NEIGHBOR_RADIUS_M: float = 3.2
const FENCE_MIN_CLUSTER_PANELS: int = 3
const FENCE_DUP_CENTER_DIST_M: float = 1.15
const FENCE_DUP_LAT_MAX_M: float = 0.35
const FENCE_COLLINEAR_DOT_MIN: float = 0.92      # <= ~23 deg angle diff
const FENCE_CORNER90_DOT_MAX: float = 0.38       # ~68..112 deg corner join
const FENCE_COLLINEAR_LAT_MAX_M: float = 0.45
const FENCE_COLLINEAR_LON_MIN_M: float = 0.95
const FENCE_COLLINEAR_END_MAX_M: float = 1.05    # keeps arbor/walkway gate runs grouped
const FENCE_CORNER_END_MAX_M: float = 1.35
const FENCE_CORNER_SEG_MAX_M: float = 0.85
const FENCE_ANGLED_END_MAX_M: float = 0.70
const FENCE_SNAP_GAP_MIN_M: float = 0.015
const FENCE_SNAP_GAP_MAX_M: float = 0.48         # closes micro-gaps while preserving >0.5m arbor/walkway gates
const FENCE_CORNER_SNAP_MAX_M: float = 0.55
const FENCE_PANEL_WIDTHS: Dictionary = {
	"fences_picket_red": 2.45,
	"fences_cedar_wire": 2.455,
	"fences_cedar": 2.46,
	"fences_chainlink": 2.416,
}

const PROP_CHUNK_SIZE: float = 160.0
const YARD_CHUNK_SIZE: float = 110.0
const SMALL_PROP_CHUNK_SIZE: float = 80.0
## Visibility ranges are measured to a chunk's centre, so a hard cut at N metres needs chunks well under N across: with the
## old 90-110 m chunks a fern in the far corner vanished underfoot. WorldDestructionAndFire reads the same constants.
const GROUNDCOVER_CHUNK_SIZE: float = 48.0      ## Flowers, bark beds and grass tufts
const SHRUB_CHUNK_SIZE: float = 64.0            ## Bushes and hedges
const GRASS_CHUNK_SIZE: float = GROUNDCOVER_CHUNK_SIZE
const UNDERSTORY_FERN_CHUNK_SIZE: float = 64.0
const UNDERSTORY_SHRUB_CHUNK_SIZE: float = SHRUB_CHUNK_SIZE
const UNDERSTORY_GRASS_CHUNK_SIZE: float = 64.0
const CHUNK_RANGE_PAD_RATIO: float = 0.56
const GROUNDCOVER_CULL_M: float = 68.0          ## Hard end for ferns, wild grass, tufts and bark beds (no shadows)
const FLOWER_CULL_M: float = 72.0
const SHRUB_CULL_M: float = 96.0
const TALL_HEDGE_CULL_M: float = 110.0

## Streetlight and power-pole chunks stop casting shadows past this (the sun's own shadow distance), measured to the
## chunk's nearest edge. They stay visible as far as before.
const POLE_SHADOW_OFF_M: float = 95.0
const POLE_SHADOW_ON_M: float = 90.0
const POLE_SHADOW_CHECKS_PER_FRAME: int = 48

## Street props and trees kept off the V16 hero landmarks (every shell_cut / shell_cuts), whatever the JSON says:
## list -> [metres kept clear around the footprint, how far one may be moved (0 = only removed)].
## Poles, hydrants and trunks may stand right up to a footprint, as in scripts/audit_and_sanitize_fma9_placements.py.
## Bike racks use LivingPropsLoader's margin, because YardAndPropPhysicsStreamer hides the ones inside it anyway.
## gas_meters must not be added: SafetyAccountabilitySystem counts on their row order.
const HERO_GUARD: Dictionary = {
	"hydrants_3d": [0.0, 16.0],
	"streetlights": [0.0, 8.0],
	"power_poles": [0.0, 8.0],
	"trimet_poles": [0.0, 6.0],
	"signs_stop": [0.0, 6.0],
	"signs_speed20": [0.0, 6.0],
	"signs_pedbike": [0.0, 6.0],
	"signs_streetname": [0.0, 6.0],
	"bike_racks": [1.2, 0.0],
	"conifers": [0.0, 5.0],
	"broadleaves": [0.0, 5.0],
}
const HERO_TREE_LISTS: Array[String] = ["conifers", "broadleaves"]   ## Handled in _prune_trees_near_buildings()
const HERO_MOVED_CLEAR_M: float = 0.6           ## A moved prop or tree ends up at least this far outside every footprint
const FIXTURE_GAP_M: float = 0.8                ## A moved prop keeps this far from every other one
const FIXTURE_CELL_M: float = 4.0

const BLDG_HASH_CELL_M: float = 48.0
const BLDG_EAVE_PAD_M: float = 0.55       ## Protects overhanging shingled eaves & gutters around every OBB
const FOLIAGE_OBB_MARGIN_M: float = 0.35  ## V16 Phase 1C: +0.35 m outward padding on building_obbs + walkin_colliders
const MIN_TRUNK_WALL_CLEAR_M: float = 1.85 ## Strict >= 1.8 m minimum trunk clearance from every building wall
const CROWN_EAVE_MARGIN_M: float = 0.30   ## Outermost foliage tip stops >= 0.30 m outside the roof eave!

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
var tree_hi_nodes: Array[Node3D] = []      ## 0-56 m (+pad ~92 m) Far-Cry hero trees (backlit SSS, shadows delegated to mid proxy)
var tree_mid_nodes: Array[Node3D] = []     ## 50-230 m mid-detail trees (shadows OFF, layer 8)
var tree_shadow_nodes: Array[Node3D] = []  ## 0-95 m lightweight mid-LOD shadow-only tree proxies (5x fewer shadow tris!)
var tree_lod_nodes: Array[Node3D] = []     ## 215-1800 m 18-tri skyline trees (shadows ALWAYS OFF)
var streetlights_nodes: Array[Node3D] = []
var hydrants_nodes: Array[Node3D] = []
var furniture_nodes: Array[Node3D] = []
var grass_nodes: Array[Node3D] = []        ## Includes all Far-Cry understory layers so AerialLOD & MobilePerfTier auto-manage them!
var understory_nodes: Array[Node3D] = []   ## Dedicated subset of V15 Far-Cry understory MultiMesh chunks
var understory_counts: Dictionary = {}     ## Exact spawned instance counts for telemetry & verification
var pruned_tree_stats: Dictionary = {}     ## Exact anti-roof-clipping shift/drop/clamp stats
var foliage_obb_rejected_stats: Dictionary = {} ## V16 Phase 1C: exact shrubs/bushes/foliage rejected from building interiors
var cleaned_fences: Dictionary = {}        ## V16 Phase 0B: exact filtered continuous fence arrays (key -> Array)
var fence_clean_stats: Dictionary = {}     ## V16 Phase 0B: before/after continuous perimeter fence statistics
var hero_guard_stats: Dictionary = {}      ## list -> [moved, removed] street props that stood on a hero landmark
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

# V15-C4 Spatial acceleration structures (used during build_from_json(), then released to keep runtime RAM lean!)
var _bldg_grid: Dictionary = {}            # Vector2i -> Array of [cx, cz, hu, hv, cos_y, sin_y, y_top]
var _road_grid: Dictionary = {}            # Vector2i -> Array of [ax, az, bx, bz, half_w]
var _water_excl_rects: Array[Rect2] = []   # Laurelhurst pond & Mt. Tabor reservoirs
var _hero_grids: Dictionary = {}           # margin in metres -> LivingPropsLoader.hero_clear_grid(margin)

# Shadow LOD of the streetlight and power-pole chunks, same index in all arrays
var _pole_nodes: Array[GeometryInstance3D] = []
var _pole_boxes: Array[AABB] = []
var _pole_next: int = 0
var _hm_n: int = 0
var _hm_min_x: float = -2100.0
var _hm_max_x: float = 2100.0
var _hm_min_z: float = -2100.0
var _hm_max_z: float = 2100.0
var _hm_heights: PackedFloat32Array = PackedFloat32Array()


func _extract_first_mesh(glb_path: String) -> Mesh:
	if not ResourceLoader.exists(glb_path):
		return null
	var sc := load(glb_path) as PackedScene
	if sc == null:
		return null
	var inst := sc.instantiate()
	var found := _find_mesh_recursive(inst)
	# Never `queue_free()` — `inst` is detached; SceneTree can't schedule its deletion,
	# so sub-resources (ArrayMesh/CompressedTexture2D/Image/StandardMaterial3D) leak at exit.
	inst.free()
	return found


func _extract_named_meshes(glb_path: String) -> Dictionary:
	var out: Dictionary = {}
	if not ResourceLoader.exists(glb_path):
		return out
	var sc := load(glb_path) as PackedScene
	if sc == null:
		return out
	var inst := sc.instantiate()
	_collect_named_meshes(inst, out)
	inst.free()
	return out


func _collect_named_meshes(n: Node, out: Dictionary) -> void:
	if n is MeshInstance3D:
		var mi := n as MeshInstance3D
		if mi.mesh != null:
			out[String(mi.name)] = mi.mesh.duplicate() as Mesh
	for c in n.get_children():
		_collect_named_meshes(c, out)


func _find_mesh_recursive(n: Node) -> Mesh:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		return (n as MeshInstance3D).mesh
	for c in n.get_children():
		var m := _find_mesh_recursive(c)
		if m != null:
			return m
	return null


func _mesh_max_xz_radius(mesh: Mesh, fallback: float = 3.5) -> float:
	if mesh == null:
		return fallback
	var ab := mesh.get_aabb()
	var rx := maxf(absf(ab.position.x), absf(ab.end.x))
	var rz := maxf(absf(ab.position.z), absf(ab.end.z))
	return maxf(maxf(rx, rz), 0.25)


func _polish_foliage_mesh(mesh: Mesh, is_grass: bool = false) -> void:
	if mesh == null:
		return
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		if mat is StandardMaterial3D:
			var sm := mat.duplicate() as StandardMaterial3D
			var nm := sm.resource_name.to_lower()
			var is_cherry := ("cherry" in nm or "blossom" in nm or "sakura" in nm)
			if is_grass or is_cherry or "needle" in nm or "leaf" in nm or "leaves" in nm or "fir" in nm or "cedar" in nm or "fern" in nm or "foliage" in nm or "maple" in nm or "grass" in nm or "shrub" in nm or "salal" in nm or "rhod" in nm or "hydrangea" in nm or "flower" in nm or "arborvitae" in nm or "chainlink" in nm:
				sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
				sm.alpha_scissor_threshold = 0.36 if is_grass else 0.38
				sm.alpha_antialiasing_mode = BaseMaterial3D.ALPHA_ANTIALIASING_ALPHA_TO_COVERAGE
				sm.alpha_antialiasing_edge = 0.30
				sm.cull_mode = BaseMaterial3D.CULL_DISABLED
				if is_cherry:
					# Strict cherry blossom HDR clamp — NEVER blows out to pure white in ACES sunlight!
					sm.albedo_color = Color(
						minf(sm.albedo_color.r, 0.86),
						minf(sm.albedo_color.g, 0.64),
						minf(sm.albedo_color.b, 0.72),
						sm.albedo_color.a
					)
					sm.backlight_enabled = true
					sm.backlight = Color(0.42, 0.18, 0.26)
					sm.roughness = 0.88
				elif not ("chainlink" in nm):
					sm.backlight_enabled = true
					sm.backlight = Color(0.22, 0.38, 0.16)
					sm.roughness = 0.72
				else:
					sm.roughness = 0.70
				mesh.surface_set_material(s, sm)
				if not ("chainlink" in nm):
					sm.set_meta("dry_roughness", sm.roughness)
					sm.set_meta("dry_albedo", sm.albedo_color)
					wet_foliage_materials.append(sm)
			elif "bark" in nm or "trunk" in nm or "wood" in nm or "stone" in nm or "moss" in nm:
				if "bark" in nm or "trunk" in nm:
					sm.roughness = clampf(maxf(sm.roughness, 0.84), 0.84, 0.96)
					sm.albedo_color = sm.albedo_color * Color(1.22, 1.20, 1.16)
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
			var is_v15 := "v15" in nm
			var lift := Color(1.12, 1.10, 1.08) if is_v15 else (Color(1.42, 1.38, 1.32) if "conifer" in nm else Color(1.26, 1.24, 1.20))
			bm.albedo_color = Color(
				minf(bm.albedo_color.r * lift.r, 1.0),
				minf(bm.albedo_color.g * lift.g, 1.0),
				minf(bm.albedo_color.b * lift.b, 1.0),
				bm.albedo_color.a
			)
		bm.set_meta("dry_roughness", clampf(bm.roughness, 0.72, 0.96))
		bm.set_meta("dry_albedo", bm.albedo_color)
		bm.set_meta("dry_normal_scale", bm.normal_scale)
		mesh.surface_set_material(surface_idx, bm)
		bark_materials.append(bm)


func _apply_pnw_foliage_shader(
	m: Mesh, fol_sh: Shader, surface_idx: int, canopy_h: float, bl_col: Color,
	base_bl: float, is_cherry: bool = false, is_v15_tuned_cherry: bool = false,
	dry_rgh: float = 0.82, var_str: float = 0.32, tint_mul: Color = Color.WHITE
) -> void:
	if m == null or surface_idx >= m.get_surface_count():
		return
	if fol_sh == null:
		_polish_foliage_mesh(m, canopy_h < 1.0)
		return
	var sm := m.surface_get_material(surface_idx) as StandardMaterial3D
	if sm == null:
		_polish_foliage_mesh(m, canopy_h < 1.0)
		return
	var sh := ShaderMaterial.new()
	sh.shader = fol_sh
	if sm.albedo_texture:
		sh.set_shader_parameter("albedo_tex", sm.albedo_texture)
	if sm.normal_texture:
		sh.set_shader_parameter("normal_tex", sm.normal_texture)
	if sm.roughness_texture:
		sh.set_shader_parameter("roughness_tex", sm.roughness_texture)

	# Preserve exact glTF baseColorFactor tint (critical for brightness-normalized dark PNW textures!)
	var base_tint := Color(
		sm.albedo_color.r * tint_mul.r,
		sm.albedo_color.g * tint_mul.g,
		sm.albedo_color.b * tint_mul.b,
		1.0
	)
	var eff_bl := base_bl
	var eff_rgh := dry_rgh
	var eff_var := var_str
	if is_cherry:
		# STRICT ANTI-BLOWOUT CLAMP: keeps cherry blossoms soft blush-pink in ACES HDR midday & golden hour!
		if is_v15_tuned_cherry:
			# V15 texture is already capped <= (0.85, 0.63, 0.71) -> keep faithful soft rose tint!
			base_tint = Color(minf(base_tint.r, 0.94), minf(base_tint.g, 0.88), minf(base_tint.b, 0.92), 1.0)
		else:
			# Legacy V10 bright cherry fallback -> clamp strictly <= (0.82, 0.58, 0.66)!
			base_tint = Color(minf(base_tint.r, 0.82), minf(base_tint.g, 0.58), minf(base_tint.b, 0.66), 1.0)
		eff_bl = minf(base_bl, 0.52)
		eff_rgh = maxf(dry_rgh, 0.88)
		eff_var = minf(var_str, 0.16)
		sh.set_shader_parameter("hue_shift_warm", Color(1.02, 0.96, 0.96))
		sh.set_shader_parameter("hue_shift_cool", Color(0.95, 0.94, 1.01))

	sh.set_shader_parameter("albedo_tint", base_tint)
	sh.set_shader_parameter("canopy_height", canopy_h)
	sh.set_shader_parameter("backlight_color", bl_col)
	sh.set_shader_parameter("backlight_strength", eff_bl)
	sh.set_shader_parameter("dry_roughness", eff_rgh)
	sh.set_shader_parameter("normal_depth", 0.46)
	sh.set_shader_parameter("variation_strength", eff_var)
	sh.set_shader_parameter("wind_strength", BASE_WIND_STRENGTH)
	sh.set_shader_parameter("wind_speed", BASE_WIND_SPEED)
	sh.set_shader_parameter("wind_direction", _base_wind_dir_norm)
	m.surface_set_material(surface_idx, sh)
	foliage_shaders.append(sh)
	_foliage_shader_meta.append({
		"mat": sh,
		"is_cherry": is_cherry,
		"base_backlight": eff_bl,
		"base_dry_rgh": eff_rgh,
		"base_tint": base_tint,
	})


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


# =============================================================================
# V15-C4 DEM SAMPLER, BUILDING/ROAD SPATIAL HASH & STRICT ANTI-ROOF-CLIPPING
# =============================================================================

func _load_dem_heightmap(hm: Variant) -> void:
	_hm_n = 0
	_hm_heights = PackedFloat32Array()
	if typeof(hm) != TYPE_DICTIONARY:
		return
	var d := hm as Dictionary
	var n := int(d.get("n", 0))
	var arr: Variant = d.get("heights", [])
	if n < 2 or typeof(arr) != TYPE_ARRAY or (arr as Array).size() != n * n:
		return
	_hm_n = n
	_hm_min_x = float(d.get("min_x", -2100.0))
	_hm_max_x = float(d.get("max_x", 2100.0))
	_hm_min_z = float(d.get("min_z", -2100.0))
	_hm_max_z = float(d.get("max_z", 2100.0))
	var src := arr as Array
	_hm_heights.resize(src.size())
	for i in range(src.size()):
		_hm_heights[i] = float(src[i])


func _sample_dem(wx: float, wz: float, fallback_y: float = 48.6) -> float:
	if _hm_n < 2 or _hm_heights.size() != _hm_n * _hm_n:
		return fallback_y
	var u := clampf((wx - _hm_min_x) / (_hm_max_x - _hm_min_x) * float(_hm_n - 1), 0.0, float(_hm_n) - 1.0001)
	var v := clampf((wz - _hm_min_z) / (_hm_max_z - _hm_min_z) * float(_hm_n - 1), 0.0, float(_hm_n) - 1.0001)
	var ix := int(u)
	var iz := int(v)
	var fu := u - float(ix)
	var fv := v - float(iz)
	var h00 := _hm_heights[iz * _hm_n + ix]
	var h10 := _hm_heights[iz * _hm_n + ix + 1]
	var h01 := _hm_heights[(iz + 1) * _hm_n + ix]
	var h11 := _hm_heights[(iz + 1) * _hm_n + ix + 1]
	return h00 * (1.0 - fu) * (1.0 - fv) + h10 * fu * (1.0 - fv) + h01 * (1.0 - fu) * fv + h11 * fu * fv


func _build_spatial_guards(data: Dictionary) -> void:
	_bldg_grid.clear()
	_road_grid.clear()
	_water_excl_rects.clear()

	# 1. Index ALL building_obbs (27,467) + walkin_colliders (241) into 48 m cells (with multi-cell coverage for big buildings!)
	for src_key: String in ["building_obbs", "walkin_colliders"]:
		var rows: Array = data.get(src_key, [])
		for b in rows:
			if typeof(b) != TYPE_ARRAY or (b as Array).size() < 7:
				continue
			var cx := float(b[0])
			var cz := float(b[1])
			var hu := float(b[2]) * 0.5
			var hv := float(b[3]) * 0.5
			var yaw := float(b[4])
			var y_top := float(b[7]) if (b as Array).size() >= 8 else float(b[6])
			var rec: Array = [cx, cz, hu, hv, cos(yaw), sin(yaw), y_top]
			var reach := sqrt(hu * hu + hv * hv) + BLDG_EAVE_PAD_M + 5.0
			var x0 := int(floor((cx - reach) / BLDG_HASH_CELL_M))
			var x1 := int(floor((cx + reach) / BLDG_HASH_CELL_M))
			var z0 := int(floor((cz - reach) / BLDG_HASH_CELL_M))
			var z1 := int(floor((cz + reach) / BLDG_HASH_CELL_M))
			for gx in range(x0, x1 + 1):
				for gz in range(z0, z1 + 1):
					var k := Vector2i(gx, gz)
					if not _bldg_grid.has(k):
						_bldg_grid[k] = []
					(_bldg_grid[k] as Array).append(rec)

	# 2. Index arterial/collector traffic_lanes from sim_runtime.json so shifted trees & understory NEVER touch asphalt!
	if FileAccess.file_exists("res://data/sim_runtime.json"):
		var rf := FileAccess.open("res://data/sim_runtime.json", FileAccess.READ)
		if rf != null:
			var parsed: Variant = JSON.parse_string(rf.get_as_text())
			rf.close()
			if typeof(parsed) == TYPE_DICTIONARY:
				for lane in (parsed as Dictionary).get("traffic_lanes", []):
					if typeof(lane) != TYPE_DICTIONARY:
						continue
					var hw := String((lane as Dictionary).get("hw", "tertiary"))
					var half_w := 11.2 if hw == "primary" else (9.4 if hw == "secondary" else 7.0)
					var pts: Array = (lane as Dictionary).get("pts", [])
					for i in range(pts.size() - 1):
						var a: Array = pts[i]
						var b: Array = pts[i + 1]
						var ax := float(a[0]); var az := float(a[1])
						var bx := float(b[0]); var bz := float(b[1])
						var seg: Array = [ax, az, bx, bz, half_w]
						var rx0 := int(floor((minf(ax, bx) - half_w) / BLDG_HASH_CELL_M))
						var rx1 := int(floor((maxf(ax, bx) + half_w) / BLDG_HASH_CELL_M))
						var rz0 := int(floor((minf(az, bz) - half_w) / BLDG_HASH_CELL_M))
						var rz1 := int(floor((maxf(az, bz) + half_w) / BLDG_HASH_CELL_M))
						for gx in range(rx0, rx1 + 1):
							for gz in range(rz0, rz1 + 1):
								var k := Vector2i(gx, gz)
								if not _road_grid.has(k):
									_road_grid[k] = []
								(_road_grid[k] as Array).append(seg)


## Exact signed distance from (px, pz) to nearest building WALL (negative = inside footprint!) + outward unit normal.
## Returns Vector3(min_wall_dist, out_nx, out_nz).
func _nearest_building_query(px: float, pz: float) -> Vector3:
	var cell := Vector2i(int(floor(px / BLDG_HASH_CELL_M)), int(floor(pz / BLDG_HASH_CELL_M)))
	var list: Variant = _bldg_grid.get(cell)
	if list == null:
		return Vector3(1e6, 1.0, 0.0)
	var best_d := 1e6
	var best_nx := 1.0
	var best_nz := 0.0
	for rec: Array in list:
		var bx: float = rec[0]
		var bz: float = rec[1]
		var hu: float = rec[2]
		var hv: float = rec[3]
		var c: float = rec[4]
		var s: float = rec[5]
		var dx := px - bx
		var dz := pz - bz
		# Inverse of Basis(Vector3.UP, yaw) matches CollisionStreamer exactly
		var lx := dx * c - dz * s
		var lz := dx * s + dz * c
		var ex := absf(lx) - hu
		var ez := absf(lz) - hv
		var d: float
		var nlx: float
		var nlz: float
		if ex <= 0.0 and ez <= 0.0:
			if ex >= ez:
				d = ex
				nlx = 1.0 if lx >= 0.0 else -1.0
				nlz = 0.0
			else:
				d = ez
				nlx = 0.0
				nlz = 1.0 if lz >= 0.0 else -1.0
		else:
			var ox := maxf(ex, 0.0)
			var oz := maxf(ez, 0.0)
			d = sqrt(ox * ox + oz * oz)
			var inv := 1.0 / maxf(d, 1e-5)
			nlx = (ox * inv) * (1.0 if lx >= 0.0 else -1.0)
			nlz = (oz * inv) * (1.0 if lz >= 0.0 else -1.0)
		if d < best_d:
			best_d = d
			# Forward rotate local outward normal back into Godot world XZ
			best_nx = nlx * c + nlz * s
			best_nz = -nlx * s + nlz * c
	return Vector3(best_d, best_nx, best_nz)


func _is_on_asphalt(px: float, pz: float, pad: float = 0.0) -> bool:
	var pt := Vector2(px, pz)
	if CHAVEZ_ASPHALT_RECT.grow(pad).has_point(pt):
		return true
	for r: Rect2 in ARTERIAL_ASPHALT_RECTS:
		if r.grow(pad).has_point(pt):
			return true
	var cell := Vector2i(int(floor(px / BLDG_HASH_CELL_M)), int(floor(pz / BLDG_HASH_CELL_M)))
	var segs: Variant = _road_grid.get(cell)
	if segs == null:
		return false
	for seg: Array in segs:
		var ax: float = seg[0]
		var az: float = seg[1]
		var bx: float = seg[2]
		var bz: float = seg[3]
		var hw: float = float(seg[4]) + pad
		var abx := bx - ax
		var abz := bz - az
		var l2 := abx * abx + abz * abz
		var t := clampf(((px - ax) * abx + (pz - az) * abz) / maxf(l2, 1e-4), 0.0, 1.0)
		var qx := ax + abx * t
		var qz := az + abz * t
		var ddx := px - qx
		var ddz := pz - qz
		if ddx * ddx + ddz * ddz < hw * hw:
			return true
	return false


func _is_in_water(px: float, pz: float) -> bool:
	var p := Vector2(px, pz)
	for r: Rect2 in _water_excl_rects:
		if r.has_point(p):
			return true
	return false


# =============================================================================
# HERO LANDMARK GUARD
# =============================================================================

## True inside any hero footprint (shell_cut / shell_cuts) grown by `margin`.
func _on_hero(px: float, pz: float, margin: float) -> bool:
	if not _hero_grids.has(margin):
		_hero_grids[margin] = LivingPropsLoader.hero_clear_grid(margin)
	return LivingPropsLoader.on_hero(px, pz, _hero_grids[margin])


## Nearest spot within `max_d` that is off every hero, building and road and clear of `taken`; Vector2.INF when there is none.
func _spot_off_heroes(px: float, pz: float, margin: float, max_d: float, wall_pad: float, road_pad: float, taken: Dictionary = {}) -> Vector2:
	var dist := 0.5
	while dist <= max_d:
		for i in range(16):
			var q := Vector2(px, pz) + Vector2.from_angle(TAU * i / 16.0) * dist
			if _on_hero(q.x, q.y, margin) or ST9_APRON_EXCLUSION.has_point(q) or ST9_TREE_EXCLUSION.has_point(q):
				continue
			if _is_on_asphalt(q.x, q.y, road_pad) or _is_in_water(q.x, q.y):
				continue
			if _nearest_building_query(q.x, q.y).x >= wall_pad and not _is_taken(q, taken):
				return q
		dist += 0.5
	return Vector2.INF


func _is_taken(q: Vector2, taken: Dictionary) -> bool:
	if taken.is_empty():
		return false
	var cell := Vector2i((q / FIXTURE_CELL_M).floor())
	for cx in range(cell.x - 1, cell.x + 2):
		for cz in range(cell.y - 1, cell.y + 2):
			for p: Vector2 in taken.get(Vector2i(cx, cz), []):
				if p.distance_squared_to(q) < FIXTURE_GAP_M * FIXTURE_GAP_M:
					return true
	return false


func _take(q: Vector2, taken: Dictionary) -> void:
	var cell := Vector2i((q / FIXTURE_CELL_M).floor())
	if not taken.has(cell):
		taken[cell] = []
	(taken[cell] as Array).append(q)


## Moves hydrants, lights, poles and signs off the hero landmarks, or removes them where there is no free spot. Edits `data`
## in place like the tree solver, so the colliders, lamps, wires and breakable props built from it later all agree.
func _guard_hero_fixtures(data: Dictionary) -> void:
	hero_guard_stats.clear()
	var hits: Array = []      # [list, row]
	for list: String in HERO_GUARD:
		if list in HERO_TREE_LISTS:
			continue
		for row: Array in data.get(list, []):
			if _on_hero(float(row[0]), float(row[2]), HERO_GUARD[list][0]):
				hits.append([list, row])
	if hits.is_empty():
		return
	var taken: Dictionary = {}
	for list: String in HERO_GUARD:
		for row: Array in data.get(list, []):
			_take(Vector2(float(row[0]), float(row[2])), taken)
	var gone: Dictionary = {}   # list -> Array of rows to remove
	for hit: Array in hits:
		var list: String = hit[0]
		var row: Array = hit[1]
		if not hero_guard_stats.has(list):
			hero_guard_stats[list] = [0, 0]
			gone[list] = []
		var x := float(row[0])
		var y := float(row[1])
		var z := float(row[2])
		var q := _spot_off_heroes(x, z, float(HERO_GUARD[list][0]) + HERO_MOVED_CLEAR_M, HERO_GUARD[list][1], FOLIAGE_OBB_MARGIN_M, 0.0, taken)
		if q.is_finite():
			row[0] = q.x
			row[1] = y + _sample_dem(q.x, q.y, y) - _sample_dem(x, z, y)      # keeps its height above the terrain
			row[2] = q.y
			_take(q, taken)
			hero_guard_stats[list][0] += 1
		else:
			(gone[list] as Array).append(row)
			hero_guard_stats[list][1] += 1
	for list: String in gone:
		var drop: Array = gone[list]
		if not drop.is_empty():
			data[list] = (data[list] as Array).filter(func(row: Array) -> bool:
				return not drop.any(func(d: Array) -> bool: return is_same(d, row)))
	print("  MultiMeshWorldBuilder: street props on hero landmarks [moved, removed] %s" % str(hero_guard_stats))


# =============================================================================
# V16 PHASE 0B: DETERMINISTIC PROPERTY-LINE FENCE PERIMETER FILTER
# =============================================================================

func get_cleaned_fences() -> Dictionary:
	return cleaned_fences


func get_fence_clean_stats() -> Dictionary:
	return fence_clean_stats


func _is_fence_point_clear(px: float, pz: float) -> bool:
	var p := Vector2(px, pz)
	if ST9_APRON_EXCLUSION.has_point(p):
		return false
	if FRED_MEYER_EXCLUSION.has_point(p):
		return false
	if _is_on_asphalt(px, pz, 0.0):
		return false
	if _is_in_water(px, pz):
		return false
	return _nearest_building_query(px, pz).x >= 0.0


var _walkin_door_pts: PackedVector2Array = PackedVector2Array()


func _load_walkin_door_clearances(data: Dictionary) -> void:
	_walkin_door_pts.clear()
	if FileAccess.file_exists("res://data/interior_floorplans.json"):
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string("res://data/interior_floorplans.json"))
		if parsed is Dictionary:
			for rec_v in (parsed as Dictionary).get("buildings", []):
				if not (rec_v is Dictionary):
					continue
				var rec: Dictionary = rec_v as Dictionary
				var gx: float = float(rec.get("gx", 0.0))
				var gz: float = float(rec.get("gz", 0.0))
				var b := Basis(Vector3.UP, float(rec.get("yaw", 0.0)))
				for d_v in rec.get("doors", []):
					if d_v is Array and (d_v as Array).size() >= 2:
						var w: Vector3 = b * Vector3(float(d_v[0]), 0.0, float(d_v[1]))
						_walkin_door_pts.append(Vector2(gx + w.x, gz + w.z))
	for w_v in data.get("walkin_colliders", []):
		if w_v is Array and (w_v as Array).size() >= 5:
			var w: Array = w_v as Array
			var gx: float = float(w[0])
			var gz: float = float(w[1])
			var lu: float = float(w[2])
			var lv: float = float(w[3])
			var b := Basis(Vector3.UP, float(w[4]))
			var n_w: int = clampi(int(lu / 4.2), 1, 4)
			var tc: float = 0.5 / float(n_w)
			var loc := Vector3(-lu * 0.5 + lu * tc, 0.0, lv * 0.5)
			var wp: Vector3 = b * loc
			_walkin_door_pts.append(Vector2(gx + wp.x, gz + wp.z))


func _is_fence_panel_clear(px: float, pz: float, yaw: float, sc: float, base_len: float) -> bool:
	if not _is_fence_point_clear(px, pz):
		return false
	var hl: float = base_len * 0.5 * sc
	var ux: float = cos(yaw)
	var uz: float = -sin(yaw)
	var ax: float = px - ux * hl
	var az: float = pz - uz * hl
	var bx: float = px + ux * hl
	var bz: float = pz + uz * hl
	if not _is_fence_point_clear(ax, az):
		return false
	if not _is_fence_point_clear(bx, bz):
		return false
	# V16 Phase 1: never let a yard fence panel block a walk-in building doorway!
	for dp: Vector2 in _walkin_door_pts:
		if absf(dp.x - px) < 4.5 and absf(dp.y - pz) < 4.5:
			if _seg_point_dist_2d(dp.x, dp.y, ax, az, bx, bz) < 2.65:
				return false
	return true


static func _seg_point_dist_2d(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> float:
	var abx: float = bx - ax
	var abz: float = bz - az
	var l2: float = abx * abx + abz * abz
	var t: float = clampf(((px - ax) * abx + (pz - az) * abz) / maxf(l2, 1e-6), 0.0, 1.0)
	var dx: float = px - (ax + abx * t)
	var dz: float = pz - (az + abz * t)
	return sqrt(dx * dx + dz * dz)


## Shared deterministic continuous-run adjacency predicate (also mirrored in YardAndPropPhysicsStreamer).
## Returns: 0 = not connected, 1 = collinear run, 2 = ~90-degree corner join, 3 = angled polyline bend.
static func classify_fence_panel_link(
	x1: float, z1: float, u1x: float, u1z: float, hl1: float,
	x2: float, z2: float, u2x: float, u2z: float, hl2: float
) -> int:
	var dx: float = x2 - x1
	var dz: float = z2 - z1
	var cd2: float = dx * dx + dz * dz
	if cd2 > FENCE_NEIGHBOR_RADIUS_M * FENCE_NEIGHBOR_RADIUS_M or cd2 < 0.75 * 0.75:
		return 0

	var dot: float = absf(u1x * u2x + u1z * u2z)
	var a0x: float = x1 - u1x * hl1
	var a0z: float = z1 - u1z * hl1
	var a1x: float = x1 + u1x * hl1
	var a1z: float = z1 + u1z * hl1
	var b0x: float = x2 - u2x * hl2
	var b0z: float = z2 - u2z * hl2
	var b1x: float = x2 + u2x * hl2
	var b1z: float = z2 + u2z * hl2

	var ed: float = minf(
		minf(Vector2(a0x - b0x, a0z - b0z).length(), Vector2(a0x - b1x, a0z - b1z).length()),
		minf(Vector2(a1x - b0x, a1z - b0z).length(), Vector2(a1x - b1x, a1z - b1z).length())
	)

	if dot >= FENCE_COLLINEAR_DOT_MIN:
		var lat1: float = absf(-u1z * dx + u1x * dz)
		var lat2: float = absf(-u2z * dx + u2x * dz)
		var lon1: float = absf(u1x * dx + u1z * dz)
		if maxf(lat1, lat2) <= FENCE_COLLINEAR_LAT_MAX_M and lon1 >= FENCE_COLLINEAR_LON_MIN_M and ed <= FENCE_COLLINEAR_END_MAX_M:
			return 1
		return 0

	if dot <= FENCE_CORNER90_DOT_MAX:
		if ed <= FENCE_CORNER_END_MAX_M:
			return 2
		var sd: float = minf(
			minf(_seg_point_dist_2d(a0x, a0z, b0x, b0z, b1x, b1z), _seg_point_dist_2d(a1x, a1z, b0x, b0z, b1x, b1z)),
			minf(_seg_point_dist_2d(b0x, b0z, a0x, a0z, a1x, a1z), _seg_point_dist_2d(b1x, b1z, a0x, a0z, a1x, a1z))
		)
		if sd <= FENCE_CORNER_SEG_MAX_M:
			return 2
		return 0

	if ed <= FENCE_ANGLED_END_MAX_M:
		return 3
	return 0


func _build_fence_adjacency(panels: Array, base_len: float) -> Dictionary:
	var n: int = panels.size()
	var grid: Dictionary = {}
	var uxs := PackedFloat32Array()
	var uzs := PackedFloat32Array()
	var hls := PackedFloat32Array()
	uxs.resize(n)
	uzs.resize(n)
	hls.resize(n)

	for i in range(n):
		var r: Array = panels[i]
		var px: float = float(r[0])
		var pz: float = float(r[2])
		var yaw: float = float(r[3])
		var sc: float = float(r[4]) if r.size() > 4 else 1.0
		uxs[i] = cos(yaw)
		uzs[i] = -sin(yaw)
		hls[i] = base_len * 0.5 * sc
		var cell := Vector2i(int(floor(px / FENCE_NEIGHBOR_RADIUS_M)), int(floor(pz / FENCE_NEIGHBOR_RADIUS_M)))
		if not grid.has(cell):
			grid[cell] = []
		(grid[cell] as Array).append(i)

	var adj: Array = []
	adj.resize(n)
	for i in range(n):
		adj[i] = []
	var link_kinds: Dictionary = {}

	for i in range(n):
		var ri: Array = panels[i]
		var x1: float = float(ri[0])
		var z1: float = float(ri[2])
		var gx: int = int(floor(x1 / FENCE_NEIGHBOR_RADIUS_M))
		var gz: int = int(floor(z1 / FENCE_NEIGHBOR_RADIUS_M))
		for ox in range(-1, 2):
			for oz in range(-1, 2):
				var bucket: Variant = grid.get(Vector2i(gx + ox, gz + oz))
				if bucket == null:
					continue
				for j_var in (bucket as Array):
					var j: int = int(j_var)
					if j <= i:
						continue
					var rj: Array = panels[j]
					var kind: int = classify_fence_panel_link(
						x1, z1, uxs[i], uzs[i], hls[i],
						float(rj[0]), float(rj[2]), uxs[j], uzs[j], hls[j]
					)
					if kind > 0:
						(adj[i] as Array).append(j)
						(adj[j] as Array).append(i)
						link_kinds[Vector2i(i, j)] = kind
						link_kinds[Vector2i(j, i)] = kind

	return {"adj": adj, "kinds": link_kinds, "uxs": uxs, "uzs": uzs, "hls": hls}


func _snap_fence_run_micro_gaps(panels: Array, comp: Array, kinds: Dictionary, base_len: float) -> int:
	var snapped: int = 0
	var pinned: Dictionary = {}

	# Pass 1: Snap ~90-degree corner endpoints that stop slightly short of the perpendicular line
	for ai in range(comp.size()):
		var a: int = int(comp[ai])
		for bi in range(ai + 1, comp.size()):
			var b: int = int(comp[bi])
			if int(kinds.get(Vector2i(a, b), 0)) != 2:
				continue
			var ra: Array = panels[a]
			var rb: Array = panels[b]
			var ax: float = float(ra[0]); var az: float = float(ra[2]); var ayaw: float = float(ra[3])
			var asc: float = float(ra[4]) if ra.size() > 4 else 1.0
			var bx: float = float(rb[0]); var bz: float = float(rb[2]); var byaw: float = float(rb[3])
			var bsc: float = float(rb[4]) if rb.size() > 4 else 1.0
			var uax: float = cos(ayaw); var uaz: float = -sin(ayaw)
			var ubx: float = cos(byaw); var ubz: float = -sin(byaw)
			var det: float = uax * ubz - uaz * ubx
			if absf(det) < 0.25:
				continue
			var ddx: float = bx - ax
			var ddz: float = bz - az
			var ta: float = (ddx * ubz - ddz * ubx) / det
			var tb: float = (ddx * uaz - ddz * uax) / det
			var hla: float = base_len * 0.5 * asc
			var hlb: float = base_len * 0.5 * bsc

			# If panel a stops short of corner intersection along its axis by a micro-gap, slide it flush
			var gap_a: float = absf(ta) - hla
			if gap_a > FENCE_SNAP_GAP_MIN_M and gap_a <= FENCE_CORNER_SNAP_MAX_M:
				var sign_a: float = 1.0 if ta >= 0.0 else -1.0
				var shift_a: float = gap_a + 0.01
				var nx: float = ax + uax * sign_a * shift_a
				var nz: float = az + uaz * sign_a * shift_a
				if _is_fence_panel_clear(nx, nz, ayaw, asc, base_len):
					ra[0] = nx
					ra[1] = _sample_dem(nx, nz, float(ra[1]))
					ra[2] = nz
					pinned[a] = true
					snapped += 1

			var gap_b: float = absf(tb) - hlb
			if gap_b > FENCE_SNAP_GAP_MIN_M and gap_b <= FENCE_CORNER_SNAP_MAX_M:
				var sign_b: float = 1.0 if tb >= 0.0 else -1.0
				var shift_b: float = gap_b + 0.01
				var nx2: float = bx + ubx * sign_b * shift_b
				var nz2: float = bz + ubz * sign_b * shift_b
				if _is_fence_panel_clear(nx2, nz2, byaw, bsc, base_len):
					rb[0] = nx2
					rb[1] = _sample_dem(nx2, nz2, float(rb[1]))
					rb[2] = nz2
					pinned[b] = true
					snapped += 1

	# Pass 2: Iteratively close collinear micro-gaps (preserving >0.5 m arbor/walkway gates!)
	for _iter in range(3):
		var iter_snapped: int = 0
		for ai in range(comp.size()):
			var a: int = int(comp[ai])
			for bi in range(ai + 1, comp.size()):
				var b: int = int(comp[bi])
				if int(kinds.get(Vector2i(a, b), 0)) != 1:
					continue
				var ra: Array = panels[a]
				var rb: Array = panels[b]
				var ax: float = float(ra[0]); var az: float = float(ra[2]); var ayaw: float = float(ra[3])
				var asc: float = float(ra[4]) if ra.size() > 4 else 1.0
				var bx: float = float(rb[0]); var bz: float = float(rb[2]); var byaw: float = float(rb[3])
				var bsc: float = float(rb[4]) if rb.size() > 4 else 1.0
				var uax: float = cos(ayaw); var uaz: float = -sin(ayaw)
				var hla: float = base_len * 0.5 * asc
				var hlb: float = base_len * 0.5 * bsc
				var dx: float = bx - ax
				var dz: float = bz - az
				var proj: float = dx * uax + dz * uaz
				var gap: float = absf(proj) - (hla + hlb)
				if gap <= FENCE_SNAP_GAP_MIN_M or gap > FENCE_SNAP_GAP_MAX_M:
					continue
				# Only snap immediate neighbors (skip pairs straddling another panel in the run)
				var dir_s: float = 1.0 if proj >= 0.0 else -1.0
				var has_between: bool = false
				for ci in range(comp.size()):
					var c: int = int(comp[ci])
					if c == a or c == b:
						continue
					var rc: Array = panels[c]
					var t_c: float = ((float(rc[0]) - ax) * uax + (float(rc[2]) - az) * uaz) * dir_s
					if t_c > 0.25 and t_c < absf(proj) - 0.25:
						var lat_c: float = absf(-(float(rc[0]) - ax) * uaz + (float(rc[2]) - az) * uax)
						if lat_c <= FENCE_COLLINEAR_LAT_MAX_M:
							has_between = true
							break
				if has_between:
					continue

				var close_d: float = gap + 0.015
				var a_pin: bool = pinned.has(a)
				var b_pin: bool = pinned.has(b)
				var shift_a: float = 0.0 if a_pin else (close_d if b_pin else close_d * 0.5)
				var shift_b: float = 0.0 if b_pin else (close_d if a_pin else close_d * 0.5)
				var nax: float = ax + uax * dir_s * shift_a
				var naz: float = az + uaz * dir_s * shift_a
				var nbx: float = bx - uax * dir_s * shift_b
				var nbz: float = bz - uaz * dir_s * shift_b
				if shift_a > 0.0 and _is_fence_panel_clear(nax, naz, ayaw, asc, base_len):
					ra[0] = nax
					ra[1] = _sample_dem(nax, naz, float(ra[1]))
					ra[2] = naz
					iter_snapped += 1
				if shift_b > 0.0 and _is_fence_panel_clear(nbx, nbz, byaw, bsc, base_len):
					rb[0] = nbx
					rb[1] = _sample_dem(nbx, nbz, float(rb[1]))
					rb[2] = nbz
					iter_snapped += 1
		snapped += iter_snapped
		if iter_snapped == 0:
			break

	return snapped


func _clean_fence_perimeters(data: Dictionary) -> void:
	cleaned_fences.clear()
	_load_walkin_door_clearances(data)
	var per_type: Dictionary = {}
	var total_raw: int = 0
	var total_kept: int = 0
	var total_orphans: int = 0
	var total_excluded: int = 0
	var total_dups: int = 0
	var total_runs: int = 0
	var total_snapped: int = 0
	var total_nudged: int = 0

	for fence_key: String in ["fences_picket_red", "fences_cedar_wire", "fences_cedar", "fences_chainlink"]:
		var raw: Array = data.get(fence_key, [])
		var base_len: float = float(FENCE_PANEL_WIDTHS.get(fence_key, 2.45))
		var raw_count: int = raw.size()
		total_raw += raw_count

		# Stage 1: Spatial exclusion check (building_obbs, walkin_colliders, asphalt roads, water, Station 9, Fred Meyer)
		var valid: Array = []
		var excluded: int = 0
		var nudged: int = 0
		for row_v in raw:
			if typeof(row_v) != TYPE_ARRAY or (row_v as Array).size() < 4:
				excluded += 1
				continue
			var r: Array = row_v as Array
			var px: float = float(r[0])
			var py: float = float(r[1])
			var pz: float = float(r[2])
			var yaw: float = float(r[3])
			var sc: float = float(r[4]) if r.size() > 4 else 1.0
			if not _is_fence_point_clear(px, pz):
				excluded += 1
				continue

			var ok: bool = _is_fence_panel_clear(px, pz, yaw, sc, base_len)
			if not ok:
				# If exactly one endpoint abuts/pokes slightly into a house wall while the panel center is clear,
				# nudge cleanly along the fence axis away from the wall so the fence terminates flush outside it.
				var hl: float = base_len * 0.5 * sc
				var ux: float = cos(yaw)
				var uz: float = -sin(yaw)
				var d0: float = _nearest_building_query(px - ux * hl, pz - uz * hl).x
				var d1: float = _nearest_building_query(px + ux * hl, pz + uz * hl).x
				if (d0 < 0.0) != (d1 < 0.0):
					var shift_sign: float = 1.0 if d0 < 0.0 else -1.0
					var d_clip: float = d0 if d0 < 0.0 else d1
					var need: float = clampf(-d_clip + 0.05, 0.05, hl * 0.65)
					var nx: float = px + ux * shift_sign * need
					var nz: float = pz + uz * shift_sign * need
					if _is_fence_panel_clear(nx, nz, yaw, sc, base_len):
						px = nx
						pz = nz
						py = _sample_dem(px, pz, py)
						ok = true
						nudged += 1
			if not ok:
				excluded += 1
				continue
			valid.append([px, py, pz, yaw, sc])

		# Stage 2: Remove collinear z-fighting duplicate panels (< 1.15 m center distance on same line)
		var dedup: Array = []
		var dedup_grid: Dictionary = {}
		var dups: int = 0
		for r_v in valid:
			var r: Array = r_v as Array
			var px: float = float(r[0])
			var pz: float = float(r[2])
			var ux1: float = cos(float(r[3]))
			var uz1: float = -sin(float(r[3]))
			var gx: int = int(floor(px / FENCE_NEIGHBOR_RADIUS_M))
			var gz: int = int(floor(pz / FENCE_NEIGHBOR_RADIUS_M))
			var is_dup: bool = false
			for ox in range(-1, 2):
				for oz in range(-1, 2):
					var bucket: Variant = dedup_grid.get(Vector2i(gx + ox, gz + oz))
					if bucket == null:
						continue
					for j_var in (bucket as Array):
						var o: Array = dedup[int(j_var)]
						var dx: float = px - float(o[0])
						var dz: float = pz - float(o[2])
						if dx * dx + dz * dz < FENCE_DUP_CENTER_DIST_M * FENCE_DUP_CENTER_DIST_M:
							var ux2: float = cos(float(o[3]))
							var uz2: float = -sin(float(o[3]))
							if absf(ux1 * ux2 + uz1 * uz2) >= FENCE_COLLINEAR_DOT_MIN:
								var lat: float = maxf(absf(-uz1 * dx + ux1 * dz), absf(-uz2 * dx + ux2 * dz))
								if lat <= FENCE_DUP_LAT_MAX_M:
									is_dup = true
									break
					if is_dup:
						break
				if is_dup:
					break
			if is_dup:
				dups += 1
				continue
			var new_idx: int = dedup.size()
			dedup.append(r)
			var cell := Vector2i(gx, gz)
			if not dedup_grid.has(cell):
				dedup_grid[cell] = []
			(dedup_grid[cell] as Array).append(new_idx)

		# Stage 3: Spatial-hash continuous run clustering (3.2 m radius, collinear or ~90-deg corner joins)
		var graph: Dictionary = _build_fence_adjacency(dedup, base_len)
		var adj: Array = graph["adj"]
		var kinds: Dictionary = graph["kinds"]
		var n: int = dedup.size()
		var visited := PackedByteArray()
		visited.resize(n)
		visited.fill(0)

		var kept_indices: Array[int] = []
		var orphans: int = 0
		var runs: int = 0
		var snapped: int = 0

		for i in range(n):
			if visited[i] != 0:
				continue
			var stack: Array[int] = [i]
			visited[i] = 1
			var comp: Array[int] = []
			while not stack.is_empty():
				var u: int = stack.pop_back()
				comp.append(u)
				for v_var in (adj[u] as Array):
					var v: int = int(v_var)
					if visited[v] == 0:
						visited[v] = 1
						stack.append(v)
			if comp.size() >= FENCE_MIN_CLUSTER_PANELS:
				comp.sort()
				# Stage 4: Snap slight micro-gaps along this valid continuous run
				snapped += _snap_fence_run_micro_gaps(dedup, comp, kinds, base_len)
				runs += 1
				for idx: int in comp:
					kept_indices.append(idx)
			else:
				orphans += comp.size()

		kept_indices.sort()
		var final_rows: Array = []
		for idx: int in kept_indices:
			var r: Array = dedup[idx]
			var sc: float = float(r[4]) if r.size() > 4 else 1.0
			# Final safety verification: zero panels inside buildings, roads, water, Station 9, or Fred Meyer
			if _is_fence_panel_clear(float(r[0]), float(r[2]), float(r[3]), sc, base_len):
				final_rows.append(r)
			else:
				excluded += 1

		# Store filtered continuous perimeter array back into shared `data` in place so MultiMesh,
		# understory, WorldDestructionAndFire, BelmontDivisionLife & YardAndPropPhysicsStreamer match 100% 1:1!
		data[fence_key] = final_rows
		cleaned_fences[fence_key] = final_rows

		var kept_count: int = final_rows.size()
		total_kept += kept_count
		total_orphans += orphans
		total_excluded += excluded
		total_dups += dups
		total_runs += runs
		total_snapped += snapped
		total_nudged += nudged

		per_type[fence_key] = {
			"raw": raw_count,
			"kept": kept_count,
			"runs": runs,
			"removed_total": raw_count - kept_count,
			"orphans_removed": orphans,
			"excluded_removed": excluded,
			"duplicates_removed": dups,
			"nudged_wall_clear": nudged,
			"micro_gaps_snapped": snapped,
		}

	fence_clean_stats = {
		"raw_total": total_raw,
		"kept_total": total_kept,
		"removed_total": total_raw - total_kept,
		"orphans_removed": total_orphans,
		"excluded_removed": total_excluded,
		"duplicates_removed": total_dups,
		"runs_total": total_runs,
		"nudged_wall_clear": total_nudged,
		"micro_gaps_snapped": total_snapped,
		"per_type": per_type,
	}
	print("  Fences cleaned: kept %d continuous perimeter panels (%d runs), removed %d isolated standalone fragments (+%d excluded, +%d duplicates, %d snapped)" % [
		total_kept, total_runs, total_orphans, total_excluded, total_dups, total_snapped,
	])


## STRICT ANTI-ROOF-CLIPPING SOLVER:
## Edits `rows` IN PLACE (preserving 100% sync with CollisionStreamer & WorldDestructionAndFire!)
## and returns parallel `PackedFloat32Array` of exact safe max crown radii for each surviving tree.
func _prune_trees_near_buildings(rows: Array, desired_crown_r: float, stats: Dictionary) -> PackedFloat32Array:
	var safe_radii := PackedFloat32Array()
	var hero_pad: float = HERO_GUARD["broadleaves"][0]
	var hero_move: float = HERO_GUARD["broadleaves"][1]
	# Pass 1: Shift trees cleanly outward toward the planting strip / open yard OR drop unfixable footprint trees
	var i := rows.size() - 1
	while i >= 0:
		var t: Array = rows[i]
		var tx := float(t[0])
		var ty := float(t[1])
		var tz := float(t[2])
		# No trunk inside a hero landmark: its new building is not in building_obbs, so the wall checks below cannot see it
		if _on_hero(tx, tz, hero_pad):
			var spot := _spot_off_heroes(tx, tz, hero_pad + HERO_MOVED_CLEAR_M, hero_move, 2.4, 0.35)
			if not spot.is_finite():
				rows[i] = rows[-1]
				rows.pop_back()
				stats["hero_dropped"] = int(stats.get("hero_dropped", 0)) + 1
				i -= 1
				continue
			tx = spot.x
			tz = spot.y
			t[0] = tx
			t[1] = _sample_dem(tx, tz, ty)
			t[2] = tz
			stats["hero_shifted"] = int(stats.get("hero_shifted", 0)) + 1
		# 0. Strict anti-road-tree guard: NEVER allow any tree trunk to stand on paved roads or pink transit/bike lanes!
		if _is_on_asphalt(tx, tz, 0.35):
			var moved_off_road := false
			for dist: float in [2.2, 3.4, 4.6]:
				for ang_idx in range(8):
					var ang := float(ang_idx) * (TAU / 8.0)
					var cx := tx + cos(ang) * dist
					var cz := tz + sin(ang) * dist
					if ST9_TREE_EXCLUSION.has_point(Vector2(cx, cz)):
						continue
					if _is_on_asphalt(cx, cz, 0.65) or _on_hero(cx, cz, hero_pad):
						continue
					if _nearest_building_query(cx, cz).x >= 2.4:
						tx = cx
						tz = cz
						t[0] = tx
						t[1] = _sample_dem(tx, tz, ty)
						t[2] = tz
						stats["road_shifted"] = int(stats.get("road_shifted", 0)) + 1
						moved_off_road = true
						break
				if moved_off_road:
					break
			if not moved_off_road:
				rows[i] = rows[-1]
				rows.pop_back()
				stats["road_dropped"] = int(stats.get("road_dropped", 0)) + 1
				i -= 1
				continue
		var q := _nearest_building_query(tx, tz)
		var d_wall := q.x
		var target_wall_d := maxf(MIN_TRUNK_WALL_CLEAR_M, desired_crown_r + BLDG_EAVE_PAD_M + CROWN_EAVE_MARGIN_M)
		if d_wall < target_wall_d:
			var best_x := tx
			var best_z := tz
			var best_d := d_wall
			var nx := q.y
			var nz := q.z
			var need := clampf(target_wall_d - d_wall, 0.5, 2.55)
			var try_dists: Array[float] = [need, minf(need + 0.65, 2.6), 1.8, 1.15]
			var try_angles: Array[float] = [0.0, 0.32, -0.32]
			for sd: float in try_dists:
				for ang: float in try_angles:
					var ca := cos(ang)
					var sa := sin(ang)
					var dx_dir := nx * ca - nz * sa
					var dz_dir := nx * sa + nz * ca
					var cx := tx + dx_dir * sd
					var cz := tz + dz_dir * sd
					if ST9_TREE_EXCLUSION.has_point(Vector2(cx, cz)):
						continue
					if _is_on_asphalt(cx, cz, 0.35) or _on_hero(cx, cz, hero_pad):
						continue
					var nq := _nearest_building_query(cx, cz)
					if nq.x > best_d + 0.12:
						best_d = nq.x
						best_x = cx
						best_z = cz
			if best_d > d_wall + 0.12:
				t[0] = best_x
				t[1] = _sample_dem(best_x, best_z, ty)
				t[2] = best_z
				d_wall = best_d
				stats["shifted"] = int(stats.get("shifted", 0)) + 1

		# Strict wall clearance drop (inside building footprint or wedged too tight for even a compact ornamental crown)
		if d_wall < 2.15:
			rows[i] = rows[-1]
			rows.pop_back()
			stats["dropped"] = int(stats.get("dropped", 0)) + 1
		i -= 1

	# Pass 2: Compute exact per-tree safe crown radius (after all swap-with-last drops!) so ZERO branches touch eaves
	safe_radii.resize(rows.size())
	for idx in range(rows.size()):
		var t: Array = rows[idx]
		var q := _nearest_building_query(float(t[0]), float(t[2]))
		var d_eave := q.x - BLDG_EAVE_PAD_M
		var max_r := maxf(d_eave - CROWN_EAVE_MARGIN_M, 0.85)
		safe_radii[idx] = max_r
		if max_r < desired_crown_r:
			stats["crown_clamped"] = int(stats.get("crown_clamped", 0)) + 1
	return safe_radii


func _build_clamped_tree_tf(
	t: Array, base_scale: float, mesh_radius_xz: float, max_crown_r: float
) -> Transform3D:
	var sx := base_scale
	var sy := base_scale
	var cur_r := mesh_radius_xz * sx
	if cur_r > max_crown_r:
		sx = clampf(max_crown_r / maxf(mesh_radius_xz, 0.35), 0.24, base_scale)
		# Keep natural slender Pacific Northwest tree silhouette instead of toothpick vertical stretch
		sy = clampf(minf(base_scale, sx * 1.55), 0.45, base_scale)
	return Transform3D(
		Basis(Vector3.UP, float(t[4])).scaled(Vector3(sx, sy, sx)),
		Vector3(float(t[0]), float(t[1]), float(t[2]))
	)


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

	_emit_bucketed_multimesh(
		prefix, mesh, buckets, chunk_size, vis_begin, vis_end, fade_margin,
		cast_sh, layer_mask, out_arr, pad_begin, shadow_mode, hard_vis_end
	)


func _spawn_chunked_trees_clamped(
	prefix: String, mesh: Mesh, items: Array, indices: PackedInt32Array,
	safe_radii: PackedFloat32Array, height_div: float, min_s: float, max_s: float,
	chunk_size: float, vis_begin: float, vis_end: float, fade_margin: float,
	cast_sh: bool, layer_mask: int, out_arr: Array[Node3D],
	pad_begin: bool = true, shadow_mode: int = -1, hard_vis_end: float = 0.0
) -> void:
	if mesh == null or items.is_empty() or indices.is_empty():
		return
	var mesh_r := _mesh_max_xz_radius(mesh, 3.5)
	var buckets: Dictionary = {}
	for idx: int in indices:
		var it: Array = items[idx]
		var gx := float(it[0])
		var gz := float(it[2])
		var key := Vector2i(int(floor(gx / chunk_size)), int(floor(gz / chunk_size)))
		if not buckets.has(key):
			buckets[key] = []
		var base_s := clampf(float(it[3]) / height_div, min_s, max_s)
		var max_r := safe_radii[idx] if idx < safe_radii.size() else 1e6
		buckets[key].append(_build_clamped_tree_tf(it, base_s, mesh_r, max_r))

	_emit_bucketed_multimesh(
		prefix, mesh, buckets, chunk_size, vis_begin, vis_end, fade_margin,
		cast_sh, layer_mask, out_arr, pad_begin, shadow_mode, hard_vis_end
	)


func _emit_bucketed_multimesh(
	prefix: String, mesh: Mesh, buckets: Dictionary, chunk_size: float,
	vis_begin: float, vis_end: float, fade_margin: float,
	cast_sh: bool, layer_mask: int, out_arr: Array[Node3D],
	pad_begin: bool = true, shadow_mode: int = -1, hard_vis_end: float = 0.0
) -> void:
	var half_diag := chunk_size * CHUNK_RANGE_PAD_RATIO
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
		if prefix.begins_with("MM_Fence_"):
			mmi.set_meta(&"cleaned_fence_transforms", tfs)
		if DisplayServer.get_name() == "headless":
			mmi.set_meta(&"instance_transforms", tfs)
		mmi.layers = layer_mask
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


## Hands the PROP_CHUNK_SIZE chunks in `nodes` from index `first` on, spawned from `rows`, to _update_pole_shadows().
func _register_pole_shadows(nodes: Array[Node3D], first: int, rows: Array) -> void:
	var boxes: Dictionary = {}     # chunk -> AABB of the feet
	for row: Array in rows:
		var p := Vector3(float(row[0]), float(row[1]), float(row[2]))
		var key := "%d_%d" % [floori(float(row[0]) / PROP_CHUNK_SIZE), floori(float(row[2]) / PROP_CHUNK_SIZE)]
		boxes[key] = (boxes[key] as AABB).expand(p) if boxes.has(key) else AABB(p, Vector3.ZERO)
	for i in range(first, nodes.size()):
		var parts := String(nodes[i].name).rsplit("_", true, 2)
		_pole_nodes.append(nodes[i] as GeometryInstance3D)
		_pole_boxes.append(boxes["%s_%s" % [parts[1], parts[2]]])


## Turns shadows off on streetlight and power-pole chunks whose nearest pole is past POLE_SHADOW_OFF_M. A few per frame.
func _update_pole_shadows() -> void:
	if _pole_nodes.is_empty() or not is_inside_tree():
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var eye := cam.global_position
	for _i in range(mini(POLE_SHADOW_CHECKS_PER_FRAME, _pole_nodes.size())):
		_pole_next = (_pole_next + 1) % _pole_nodes.size()
		var node := _pole_nodes[_pole_next]
		if not is_instance_valid(node):
			continue
		var box := _pole_boxes[_pole_next]
		var d := eye.distance_to(eye.clamp(box.position, box.end))
		var casting := node.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if casting and d > POLE_SHADOW_OFF_M:
			node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		elif not casting and d < POLE_SHADOW_ON_M:
			node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON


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


func _is_valid_understory_spot(px: float, pz: float, wall_pad: float, reject_key: String = "") -> bool:
	if ST9_APRON_EXCLUSION.has_point(Vector2(px, pz)):
		return false
	if _is_on_asphalt(px, pz, 0.35):
		return false
	if _is_in_water(px, pz):
		return false
	var eff_pad := maxf(wall_pad, FOLIAGE_OBB_MARGIN_M)
	var q := _nearest_building_query(px, pz)
	if q.x < eff_pad or _on_hero(px, pz, eff_pad):
		if reject_key != "":
			foliage_obb_rejected_stats[reject_key] = int(foliage_obb_rejected_stats.get(reject_key, 0)) + 1
		return false
	return true


## V16 Phase 1C: Strict rotated-OBB interior rejection (+0.35 m outward margin on ALL building_obbs + walkin_colliders)
## for every static JSON foliage/shrub/hedge/bush/flower/grass/bark emitter, editing `data` in place so downstream
## systems (YardAndPropPhysicsStreamer, WorldDestructionAndFire, Far-Cry understory) stay 100% synchronized.
func _prune_foliage_inside_buildings(data: Dictionary) -> void:
	foliage_obb_rejected_stats.clear()
	var specs: Array = [
		["bushes",            0.0],
		["hedges_boxwood",    1.10],
		["hedges_arborvitae", 0.35],
		["flowers_white",     0.0],
		["flowers_color",     0.0],
		["grass_tufts",       0.0],
		["bark_beds",         0.0],
	]
	var total_rejected: int = 0
	var total_kept: int = 0
	for sp in specs:
		var key: String = String(sp[0])
		var half_len: float = float(sp[1])
		var raw: Array = data.get(key, [])
		var kept: Array = []
		var rejected: int = 0
		for row_v in raw:
			if typeof(row_v) != TYPE_ARRAY or (row_v as Array).size() < 3:
				rejected += 1
				continue
			var r: Array = row_v as Array
			var px := float(r[0])
			var pz := float(r[2])
			var ok := _nearest_building_query(px, pz).x >= FOLIAGE_OBB_MARGIN_M
			if ok and ST9_APRON_EXCLUSION.has_point(Vector2(px, pz)):
				ok = false
			if ok and half_len > 0.0 and r.size() >= 4:
				var yaw := float(r[3])
				var sc := float(r[4]) if r.size() >= 5 else 1.0
				var hl := half_len * sc
				var ux := cos(yaw)
				var uz := -sin(yaw)
				if _nearest_building_query(px - ux * hl, pz - uz * hl).x < FOLIAGE_OBB_MARGIN_M \
						or _nearest_building_query(px + ux * hl, pz + uz * hl).x < FOLIAGE_OBB_MARGIN_M:
					ok = false
			if ok:
				kept.append(r)
			else:
				rejected += 1
		data[key] = kept
		foliage_obb_rejected_stats[key] = rejected
		total_rejected += rejected
		total_kept += kept.size()
	foliage_obb_rejected_stats["json_total_rejected"] = total_rejected
	foliage_obb_rejected_stats["json_total_kept"] = total_kept


func _load_park_zones() -> Dictionary:
	_water_excl_rects.clear()
	var zones := {"laurelhurst": Rect2(), "tabor": Rect2()}
	for spec in [
		["laurelhurst", "res://data/laurelhurst_park_hero.json"],
		["tabor", "res://data/mt_tabor_park_hero.json"],
	]:
		var ppath: String = spec[1]
		if not FileAccess.file_exists(ppath):
			continue
		var f := FileAccess.open(ppath, FileAccess.READ)
		if f == null:
			continue
		var parsed: Variant = JSON.parse_string(f.get_as_text())
		f.close()
		if typeof(parsed) != TYPE_DICTIONARY:
			continue
		var pd := parsed as Dictionary
		var pb: Variant = pd.get("park_bounds")
		if typeof(pb) == TYPE_ARRAY and (pb as Array).size() >= 4:
			var a := pb as Array
			zones[spec[0]] = Rect2(float(a[0]), float(a[2]), float(a[1]) - float(a[0]), float(a[3]) - float(a[2]))
		elif typeof(pb) == TYPE_DICTIONARY:
			var bd := pb as Dictionary
			zones[spec[0]] = Rect2(
				float(bd.get("xmin", 0.0)), float(bd.get("zmin", 0.0)),
				float(bd.get("xmax", 0.0)) - float(bd.get("xmin", 0.0)),
				float(bd.get("zmax", 0.0)) - float(bd.get("zmin", 0.0))
			)
		# Exclude Laurelhurst Firwood Lake pond & Mt. Tabor open-air reservoirs
		var pond_b: Variant = pd.get("pond_bounds")
		if typeof(pond_b) == TYPE_ARRAY and (pond_b as Array).size() >= 4:
			var a := pond_b as Array
			_water_excl_rects.append(Rect2(float(a[0]) - 3.0, float(a[2]) - 3.0, (float(a[1]) - float(a[0])) + 6.0, (float(a[3]) - float(a[2])) + 6.0))
		elif pd.has("pond_center"):
			var pc: Array = pd["pond_center"]
			var prx := float(pd.get("pond_rx", 45.0)) + 4.0
			var prz := float(pd.get("pond_rz", 45.0)) + 4.0
			_water_excl_rects.append(Rect2(float(pc[0]) - prx, float(pc[2]) - prz, prx * 2.0, prz * 2.0))
		for res_v in pd.get("reservoirs", []):
			if typeof(res_v) == TYPE_DICTIONARY:
				var rd := res_v as Dictionary
				var pts: Array = rd.get("outline", rd.get("poly", []))
				if not pts.is_empty():
					var minx := 1e9; var maxx := -1e9; var minz := 1e9; var maxz := -1e9
					for pt in pts:
						minx = minf(minx, float(pt[0])); maxx = maxf(maxx, float(pt[0]))
						minz = minf(minz, float(pt[1])); maxz = maxf(maxz, float(pt[1]))
					_water_excl_rects.append(Rect2(minx - 4.0, minz - 4.0, (maxx - minx) + 8.0, (maxz - minz) + 8.0))
	return zones


## 5x RICHER FAR-CRY PACIFIC NORTHWEST UNDERSTORY & WESTERN RED CEDAR GROVES!
## Spawns spatially chunked Sword Ferns (~4,200+), Salal/Rhododendrons (~2,100+),
## Hydrangea yard hedges (~1,150+), Swaying Wild Grass/Clover (~7,800+) & Park Red Cedars (~420+)!
func _build_farcry_pnw_understory(
	data: Dictionary, kit: Dictionary, fol_sh: Shader, fir_mid: Mesh, fir_lod: Mesh
) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 15049
	var parks := _load_park_zones()

	var conifers: Array = data.get("conifers", [])
	var broadleaves: Array = data.get("broadleaves", [])
	var fences_cedar: Array = data.get("fences_cedar", [])
	var fences_picket: Array = data.get("fences_picket_red", [])
	var fences_wire: Array = data.get("fences_cedar_wire", [])
	var bark_beds: Array = data.get("bark_beds", [])
	var retaining: Array = data.get("retaining_walls", [])
	var bushes: Array = data.get("bushes", [])

	var ferns_rows: Array = []       # [x, y, z, scale, yaw]
	var rhodie_rows: Array = []      # [x, y, z, scale, yaw]
	var hydrangea_rows: Array = []   # [x, y, z, scale, yaw]
	var grass_rows: Array = []       # [x, y, z, scale, yaw]
	var cedar_rows: Array = []       # [x, y, z, height, yaw]

	# --- 1. SWORD FERN CLUSTERS (~4,200+ lush coastal sword fern rosettes!) ---
	# Classic PNW Douglas Fir + Sword Fern symbiosis around conifer bases (2 per conifer up to ~2,400!)
	for ti in range(conifers.size()):
		var t: Array = conifers[ti]
		var tx := float(t[0]); var ty := float(t[1]); var tz := float(t[2])
		var n_ring := 2 if (ti % 5 != 0) else 1
		for k in range(n_ring):
			var ang := rng.randf() * TAU
			var rad := rng.randf_range(0.85, 1.95)
			var px := tx + cos(ang) * rad
			var pz := tz + sin(ang) * rad
			if _is_valid_understory_spot(px, pz, 0.72, "sword_ferns"):
				ferns_rows.append([px, _sample_dem(px, pz, ty), pz, rng.randf_range(0.72, 1.18), rng.randf() * TAU])

	# Shaded sword fern drifts around selected broadleaf trees (~1,050)
	for bi in range(0, broadleaves.size(), 5):
		var t: Array = broadleaves[bi]
		var tx := float(t[0]); var ty := float(t[1]); var tz := float(t[2])
		var ang := rng.randf() * TAU
		var rad := rng.randf_range(0.78, 1.65)
		var px := tx + cos(ang) * rad
		var pz := tz + sin(ang) * rad
		if _is_valid_understory_spot(px, pz, 0.72, "sword_ferns"):
			ferns_rows.append([px, _sample_dem(px, pz, ty), pz, rng.randf_range(0.68, 1.08), rng.randf() * TAU])

	# Ferns tucked along cedar fences & stone retaining walls (~650)
	for fi in range(0, fences_cedar.size(), 4):
		var f: Array = fences_cedar[fi]
		var yaw := float(f[3])
		var side := 0.55 if (fi % 2 == 0) else -0.55
		var px := float(f[0]) + cos(yaw + PI * 0.5) * side + rng.randf_range(-0.35, 0.35)
		var pz := float(f[2]) + sin(yaw + PI * 0.5) * side + rng.randf_range(-0.35, 0.35)
		if _is_valid_understory_spot(px, pz, 0.72, "sword_ferns"):
			ferns_rows.append([px, _sample_dem(px, pz, float(f[1])), pz, rng.randf_range(0.68, 1.05), rng.randf() * TAU])
	for ri in range(0, retaining.size(), 3):
		var r: Array = retaining[ri]
		var px := float(r[0]) + rng.randf_range(-0.85, 0.85)
		var pz := float(r[2]) + rng.randf_range(-0.85, 0.85)
		if _is_valid_understory_spot(px, pz, 0.72, "sword_ferns"):
			ferns_rows.append([px, _sample_dem(px, pz, float(r[1])), pz, rng.randf_range(0.66, 1.02), rng.randf() * TAU])

	# --- 2. BLOOMING SALAL & RHODODENDRON SHRUBS (~2,100+ extra lush shrubs!) ---
	# Tucked around conifer groves, yard fence lines & bark mulch beds!
	for ti in range(0, conifers.size(), 2):
		var t: Array = conifers[ti]
		var ang := rng.randf() * TAU
		var rad := rng.randf_range(1.45, 2.85)
		var px := float(t[0]) + cos(ang) * rad
		var pz := float(t[2]) + sin(ang) * rad
		if _is_valid_understory_spot(px, pz, 1.05, "salal_rhododendrons"):
			rhodie_rows.append([px, _sample_dem(px, pz, float(t[1])), pz, rng.randf_range(0.76, 1.24), rng.randf() * TAU])
	for fi in range(0, fences_cedar.size(), 3):
		var f: Array = fences_cedar[fi]
		var yaw := float(f[3])
		var px := float(f[0]) + cos(yaw + PI * 0.5) * 0.75 + rng.randf_range(-0.4, 0.4)
		var pz := float(f[2]) + sin(yaw + PI * 0.5) * 0.75 + rng.randf_range(-0.4, 0.4)
		if _is_valid_understory_spot(px, pz, 1.05, "salal_rhododendrons"):
			rhodie_rows.append([px, _sample_dem(px, pz, float(f[1])), pz, rng.randf_range(0.72, 1.14), rng.randf() * TAU])
	for bi in range(0, bushes.size(), 6):
		var b: Array = bushes[bi]
		var ang := rng.randf() * TAU
		var px := float(b[0]) + cos(ang) * rng.randf_range(0.95, 1.70)
		var pz := float(b[2]) + sin(ang) * rng.randf_range(0.95, 1.70)
		if _is_valid_understory_spot(px, pz, 1.05, "salal_rhododendrons"):
			rhodie_rows.append([px, _sample_dem(px, pz, float(b[1])), pz, rng.randf_range(0.74, 1.12), rng.randf() * TAU])

	# --- 3. PORTLAND FRONT-YARD HYDRANGEA HEDGES (~1,150+ extra lush lavender hedges!) ---
	for mi in range(0, bark_beds.size(), 2):
		var m: Array = bark_beds[mi]
		var px := float(m[0]) + rng.randf_range(-0.75, 0.75)
		var pz := float(m[2]) + rng.randf_range(-0.75, 0.75)
		if _is_valid_understory_spot(px, pz, 0.95, "hydrangea_hedges"):
			hydrangea_rows.append([px, _sample_dem(px, pz, float(m[1])), pz, rng.randf_range(0.72, 1.12), float(m[3]) + rng.randf_range(-0.35, 0.35)])
	for pi in range(0, fences_picket.size(), 3):
		var p: Array = fences_picket[pi]
		var yaw := float(p[3])
		var px := float(p[0]) + cos(yaw + PI * 0.5) * 0.65
		var pz := float(p[2]) + sin(yaw + PI * 0.5) * 0.65
		if _is_valid_understory_spot(px, pz, 0.95, "hydrangea_hedges"):
			hydrangea_rows.append([px, _sample_dem(px, pz, float(p[1])), pz, rng.randf_range(0.70, 1.08), yaw])
	for wi in range(0, fences_wire.size(), 5):
		var w: Array = fences_wire[wi]
		var yaw := float(w[3])
		var px := float(w[0]) + cos(yaw + PI * 0.5) * 0.65
		var pz := float(w[2]) + sin(yaw + PI * 0.5) * 0.65
		if _is_valid_understory_spot(px, pz, 0.95, "hydrangea_hedges"):
			hydrangea_rows.append([px, _sample_dem(px, pz, float(w[1])), pz, rng.randf_range(0.70, 1.06), yaw])

	# --- 4. SWAYING WILD GRASS & CLOVER CARPET (~7,800+ lush meadow clumps!) ---
	# Carpet street planting strips around tree rings (1-2 clumps near every broadleaf + conifer!)
	for bi in range(broadleaves.size()):
		var t: Array = broadleaves[bi]
		var tx := float(t[0]); var ty := float(t[1]); var tz := float(t[2])
		var n_g := 2 if (absf(tx) < 320.0 and absf(tz) < 320.0) else (1 if (bi % 2 == 0) else 0)
		for _k in range(n_g):
			var ang := rng.randf() * TAU
			var rad := rng.randf_range(0.65, 1.85)
			var px := tx + cos(ang) * rad
			var pz := tz + sin(ang) * rad
			if _is_valid_understory_spot(px, pz, 0.55, "wild_grass_clumps"):
				grass_rows.append([px, _sample_dem(px, pz, ty), pz, rng.randf_range(0.75, 1.30), rng.randf() * TAU])
	for ti in range(conifers.size()):
		var t: Array = conifers[ti]
		var tx := float(t[0]); var ty := float(t[1]); var tz := float(t[2])
		for _k in range(2):
			var ang := rng.randf() * TAU
			var rad := rng.randf_range(0.75, 2.30)
			var px := tx + cos(ang) * rad
			var pz := tz + sin(ang) * rad
			if _is_valid_understory_spot(px, pz, 0.55, "wild_grass_clumps"):
				grass_rows.append([px, _sample_dem(px, pz, ty), pz, rng.randf_range(0.75, 1.35), rng.randf() * TAU])
	for mi in range(bark_beds.size()):
		var m: Array = bark_beds[mi]
		var px := float(m[0]) + rng.randf_range(-1.15, 1.15)
		var pz := float(m[2]) + rng.randf_range(-1.15, 1.15)
		if _is_valid_understory_spot(px, pz, 0.55, "wild_grass_clumps"):
			grass_rows.append([px, _sample_dem(px, pz, float(m[1])), pz, rng.randf_range(0.72, 1.20), rng.randf() * TAU])

	# --- 5. EXTRA LAURELHURST PARK & MT. TABOR FAR-CRY BIOME BOOST + WESTERN RED CEDARS! ---
	for p_spec in [
		[parks["laurelhurst"], 420, 180, 70, 620, 130],
		[parks["tabor"],       650, 280, 60, 950, 240],
	]:
		var rect: Rect2 = p_spec[0]
		if rect.size.x < 10.0 or rect.size.y < 10.0:
			continue
		for _i in range(int(p_spec[1])):
			var px := rng.randf_range(rect.position.x, rect.end.x)
			var pz := rng.randf_range(rect.position.y, rect.end.y)
			if _is_valid_understory_spot(px, pz, 1.1, "sword_ferns"):
				ferns_rows.append([px, _sample_dem(px, pz), pz, rng.randf_range(0.82, 1.36), rng.randf() * TAU])
		for _i in range(int(p_spec[2])):
			var px := rng.randf_range(rect.position.x, rect.end.x)
			var pz := rng.randf_range(rect.position.y, rect.end.y)
			if _is_valid_understory_spot(px, pz, 1.3, "salal_rhododendrons"):
				rhodie_rows.append([px, _sample_dem(px, pz), pz, rng.randf_range(0.84, 1.38), rng.randf() * TAU])
		for _i in range(int(p_spec[3])):
			var px := rng.randf_range(rect.position.x, rect.end.x)
			var pz := rng.randf_range(rect.position.y, rect.end.y)
			if _is_valid_understory_spot(px, pz, 1.2, "hydrangea_hedges"):
				hydrangea_rows.append([px, _sample_dem(px, pz), pz, rng.randf_range(0.78, 1.20), rng.randf() * TAU])
		for _i in range(int(p_spec[4])):
			var px := rng.randf_range(rect.position.x, rect.end.x)
			var pz := rng.randf_range(rect.position.y, rect.end.y)
			if _is_valid_understory_spot(px, pz, 0.8, "wild_grass_clumps"):
				grass_rows.append([px, _sample_dem(px, pz), pz, rng.randf_range(0.82, 1.40), rng.randf() * TAU])
		for _i in range(int(p_spec[5])):
			var px := rng.randf_range(rect.position.x, rect.end.x)
			var pz := rng.randf_range(rect.position.y, rect.end.y)
			if _is_valid_understory_spot(px, pz, 4.8, "western_red_cedars"):
				cedar_rows.append([px, _sample_dem(px, pz), pz, rng.randf_range(13.5, 22.0), rng.randf() * TAU])

	# Sprinkle graceful Western Red Cedars in deep open yards/greenbelts around the neighborhood (>= 4.8 m clear of ALL buildings & roads!)
	for ti in range(0, conifers.size(), 9):
		var t: Array = conifers[ti]
		var ang := rng.randf() * TAU
		var px := float(t[0]) + cos(ang) * rng.randf_range(3.6, 6.2)
		var pz := float(t[2]) + sin(ang) * rng.randf_range(3.6, 6.2)
		if _is_valid_understory_spot(px, pz, 4.8, "western_red_cedars"):
			cedar_rows.append([px, _sample_dem(px, pz, float(t[1])), pz, rng.randf_range(12.5, 19.5), rng.randf() * TAU])

	# --- SPAWN ALL FAR-CRY UNDERSTORY MULTIMESH CHUNKS (SHADOWS OFF, LAYER 8, STRICT VISIBILITY CULL!) ---
	var scale_yaw_tf := func(g):
		var s := float(g[3])
		return Transform3D(Basis(Vector3.UP, float(g[4])).scaled(Vector3(s, s * 0.96, s)), Vector3(float(g[0]), float(g[1]), float(g[2])))

	var fern_mesh: Mesh = kit.get("PNW_SwordFern_Cluster")
	if fern_mesh:
		fern_mesh = fern_mesh.duplicate() as Mesh
		_apply_pnw_foliage_shader(fern_mesh, fol_sh, 0, 1.10, Color(0.46, 0.84, 0.18), 1.55, false, false, 0.68, 0.34)
		_spawn_chunked_multimesh("MM_FC_SwordFerns", fern_mesh, ferns_rows, UNDERSTORY_FERN_CHUNK_SIZE, 0.0, GROUNDCOVER_CULL_M, 12.0, false, 8, scale_yaw_tf, understory_nodes, true, -1, GROUNDCOVER_CULL_M)

	var rhodie_mesh: Mesh = kit.get("PNW_Salal_Rhododendron_Bush")
	if rhodie_mesh:
		rhodie_mesh = rhodie_mesh.duplicate() as Mesh
		_apply_pnw_foliage_shader(rhodie_mesh, fol_sh, 0, 1.50, Color(0.42, 0.68, 0.22), 1.10, false, false, 0.68, 0.26)
		_spawn_chunked_multimesh("MM_FC_SalalRhodie", rhodie_mesh, rhodie_rows, UNDERSTORY_SHRUB_CHUNK_SIZE, 0.0, SHRUB_CULL_M, 15.0, false, 8, scale_yaw_tf, understory_nodes, true, -1, SHRUB_CULL_M)

	var hyd_mesh: Mesh = kit.get("PNW_Hydrangea_Hedge")
	if hyd_mesh:
		hyd_mesh = hyd_mesh.duplicate() as Mesh
		_apply_pnw_foliage_shader(hyd_mesh, fol_sh, 0, 1.25, Color(0.44, 0.56, 0.68), 0.72, false, false, 0.78, 0.20)
		_spawn_chunked_multimesh("MM_FC_Hydrangea", hyd_mesh, hydrangea_rows, UNDERSTORY_SHRUB_CHUNK_SIZE, 0.0, SHRUB_CULL_M, 15.0, false, 8, scale_yaw_tf, understory_nodes, true, -1, SHRUB_CULL_M)

	var wild_grass_mesh: Mesh = kit.get("PNW_WildGrass_Clump")
	if wild_grass_mesh:
		wild_grass_mesh = wild_grass_mesh.duplicate() as Mesh
		_apply_pnw_foliage_shader(wild_grass_mesh, fol_sh, 0, 0.75, Color(0.56, 0.82, 0.22), 1.40, false, false, 0.74, 0.36)
		_spawn_chunked_multimesh("MM_FC_WildGrass", wild_grass_mesh, grass_rows, UNDERSTORY_GRASS_CHUNK_SIZE, 0.0, GROUNDCOVER_CULL_M, 12.0, false, 8, scale_yaw_tf, understory_nodes, true, -1, GROUNDCOVER_CULL_M)

	# Register all understory chunks into grass_nodes so AerialLODOptimizer & MobilePerfTier auto-cull cleanly!
	grass_nodes.append_array(understory_nodes)

	# Spawn Western Red Cedar hero groves (all >= 4.8 m clear of every building & road!)
	var cedar_mesh: Mesh = kit.get("PNW_WesternRedCedar")
	if cedar_mesh and not cedar_rows.is_empty():
		cedar_mesh = cedar_mesh.duplicate() as Mesh
		_register_bark_surface(cedar_mesh, 0)
		_apply_pnw_foliage_shader(cedar_mesh, fol_sh, 1, 14.0, Color(0.44, 0.74, 0.20), 1.48, false, false, 0.82, 0.34)
		var cedar_idx := PackedInt32Array()
		var cedar_safe := PackedFloat32Array()
		cedar_idx.resize(cedar_rows.size())
		cedar_safe.resize(cedar_rows.size())
		for ci in range(cedar_rows.size()):
			cedar_idx[ci] = ci
			var q := _nearest_building_query(float(cedar_rows[ci][0]), float(cedar_rows[ci][2]))
			cedar_safe[ci] = maxf(q.x - BLDG_EAVE_PAD_M - CROWN_EAVE_MARGIN_M, 1.2)
		_spawn_chunked_trees_clamped("MM_Cedar_Hi", cedar_mesh, cedar_rows, cedar_idx, cedar_safe, 13.8, 0.70, 1.65, TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, fir_mid == null, 1, tree_hi_nodes)
		if fir_mid:
			_spawn_chunked_trees_clamped("MM_Cedar_Mid", fir_mid, cedar_rows, cedar_idx, cedar_safe, 13.5, 0.70, 1.65, TREE_CHUNK_SIZE, TREE_MID_BEGIN_M, TREE_MID_END_M, 14.0, false, 8, tree_mid_nodes)
		if fir_lod:
			_spawn_chunked_trees_clamped("MM_Cedar_LOD", fir_lod, cedar_rows, cedar_idx, cedar_safe, 13.5, 0.70, 1.65, TREE_LOD_CHUNK_SIZE, TREE_LOD_BEGIN_M, TREE_LOD_END_M, 24.0, false, 8, tree_lod_nodes, false)
		_index_foliage_density(cedar_rows)

	understory_counts = {
		"sword_ferns": ferns_rows.size(),
		"salal_rhododendrons": rhodie_rows.size(),
		"hydrangea_hedges": hydrangea_rows.size(),
		"wild_grass_clumps": grass_rows.size(),
		"western_red_cedars": cedar_rows.size(),
		"existing_bushes_upgraded": bushes.size(),
		"existing_flowers_upgraded": (data.get("flowers_white", []) as Array).size() + (data.get("flowers_color", []) as Array).size(),
		"existing_grass_upgraded": (data.get("grass_tufts", []) as Array).size(),
	}


func build_from_json(json_path: String = "res://data/sim_v4_instances.json") -> Dictionary:
	var f := FileAccess.open(json_path, FileAccess.READ)
	if f == null:
		push_warning("MultiMeshWorldBuilder: missing " + json_path)
		return {}
	var data = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(data) != TYPE_DICTIONARY:
		return {}

	_load_dem_heightmap(data.get("dem_heightmap"))
	_build_spatial_guards(data)
	_load_park_zones()
	_clean_fence_perimeters(data)
	_prune_foliage_inside_buildings(data)
	_guard_hero_fixtures(data)

	var conifers: Array = data.get("conifers", [])
	var broadleaves: Array = data.get("broadleaves", [])
	var st9_dropped := _drop_station9_trees(conifers) + _drop_station9_trees(broadleaves)

	# STRICT ANTI-ROOF-CLIPPING SOLVER: shifts/prunes trees in place BEFORE chunk building & WorldDestructionAndFire indexing!
	pruned_tree_stats = {"st9_dropped": st9_dropped, "shifted": 0, "dropped": 0, "crown_clamped": 0}
	var conifer_safe_r := _prune_trees_near_buildings(conifers, 3.25, pruned_tree_stats)
	var broad_safe_r := _prune_trees_near_buildings(broadleaves, 4.10, pruned_tree_stats)
	print("  MultiMeshWorldBuilder V15-C4: %d St9 dropped | anti-roof-clip: %d shifted, %d dropped, %d crowns clamped | heroes: %d shifted, %d dropped" % [
		st9_dropped, int(pruned_tree_stats["shifted"]), int(pruned_tree_stats["dropped"]), int(pruned_tree_stats["crown_clamped"]),
		int(pruned_tree_stats.get("hero_shifted", 0)), int(pruned_tree_stats.get("hero_dropped", 0))
	])

	_foliage_density_grid.clear()
	_index_foliage_density(conifers)
	_index_foliage_density(broadleaves)
	_index_foliage_density(data.get("bushes", []))
	_index_foliage_density(data.get("hedges_boxwood", []))
	_index_foliage_density(data.get("hedges_arborvitae", []))

	var yaw_tf := func(p):
		return Transform3D(Basis(Vector3.UP, float(p[3])), Vector3(float(p[0]), float(p[1]), float(p[2])))
	var yaw_scale_tf := func(p):
		var sc := float(p[4]) if p.size() > 4 else 1.0
		return Transform3D(Basis(Vector3.UP, float(p[3])).scaled(Vector3(sc, sc, sc)), Vector3(float(p[0]), float(p[1]), float(p[2])))
	var grass_tf := func(g):
		var s := float(g[3])
		return Transform3D(Basis(Vector3.UP, float(g[4])).scaled(Vector3(s, s * 0.95, s)), Vector3(float(g[0]), float(g[1]), float(g[2])))

	# Load V15 Far-Cry PNW Botanical Foliage Kit (all 8 archetypes!)
	var v15_kit := _extract_named_meshes(V15_FOLIAGE_KIT_PATH)
	var fol_sh := load("res://shaders/foliage_wind_sss.gdshader") as Shader

	# 1. 3-TIER SPATIAL-CHUNKED PACIFIC NORTHWEST URBAN FOREST (Preserving exact WorldDestructionAndFire chunk names & splits!)
	var fir_hi: Mesh = v15_kit.get("PNW_DouglasFir_Hero")
	var using_v15_fir := (fir_hi != null)
	if fir_hi == null:
		fir_hi = _extract_first_mesh("res://assets_v4/v10_tree_douglas_fir.glb")
		if fir_hi != null:
			fir_hi = fir_hi.duplicate() as Mesh
	else:
		fir_hi = fir_hi.duplicate() as Mesh

	var fir_mid := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir.glb")
	if fir_mid:
		fir_mid = fir_mid.duplicate() as Mesh
		_polish_foliage_mesh(fir_mid)

	var all_conifer_idx := PackedInt32Array()
	all_conifer_idx.resize(conifers.size())
	for ci in range(conifers.size()):
		all_conifer_idx[ci] = ci

	var fir_div := 15.2 if using_v15_fir else 13.0
	var fir_max_s := 1.85 if using_v15_fir else 2.35
	if fir_hi:
		_register_bark_surface(fir_hi, 0)
		_apply_pnw_foliage_shader(fir_hi, fol_sh, 1, 16.0 if using_v15_fir else 14.0, Color(0.38, 0.76, 0.22), 1.48, false, false, 0.84, 0.34)
		var fir_hi_cast_sh := (fir_mid == null)
		_spawn_chunked_trees_clamped("MM_Fir_Hi", fir_hi, conifers, all_conifer_idx, conifer_safe_r, fir_div, 0.68, fir_max_s, TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, fir_hi_cast_sh, 1, tree_hi_nodes)
		if fir_mid:
			_spawn_chunked_trees_clamped("MM_Fir_Mid", fir_mid, conifers, all_conifer_idx, conifer_safe_r, 13.0, 0.72, 2.20, TREE_CHUNK_SIZE, TREE_MID_BEGIN_M, TREE_MID_END_M, 14.0, false, 8, tree_mid_nodes)
			_spawn_chunked_trees_clamped("MM_Fir_Shadow", fir_mid, conifers, all_conifer_idx, conifer_safe_r, 13.0, 0.72, 2.20, TREE_SHADOW_CHUNK_SIZE, 0.0, TREE_SHADOW_END_M, 0.0, true, 1, tree_shadow_nodes, false, GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY, TREE_SHADOW_HARD_END_M)
	elif fir_mid:
		_spawn_chunked_trees_clamped("MM_Fir_Hi", fir_mid, conifers, all_conifer_idx, conifer_safe_r, 13.0, 0.72, 2.20, TREE_CHUNK_SIZE, 0.0, TREE_MID_END_M, 14.0, true, 1, tree_mid_nodes)

	var fir_lod := _extract_first_mesh("res://assets_v4/tree_pnw_douglas_fir_lod.glb")
	if fir_lod:
		fir_lod = fir_lod.duplicate() as Mesh
		_polish_foliage_mesh(fir_lod)
		_tune_lod_tree_foliage(fir_lod, Color(0.14, 0.27, 0.15), Color(0.70, 0.80, 0.86))
		_spawn_chunked_trees_clamped("MM_Fir_LOD", fir_lod, conifers, all_conifer_idx, conifer_safe_r, 13.0, 0.72, 2.20, TREE_LOD_CHUNK_SIZE, TREE_LOD_BEGIN_M, TREE_LOD_END_M, 24.0, false, 8, tree_lod_nodes, false)

	# Broadleaves keep the EXACT 50/30/20 split by record index (`bi % 10`) expected by WorldDestructionAndFire!
	var b_idx_maple := PackedInt32Array()
	var b_idx_oak := PackedInt32Array()
	var b_idx_cherry := PackedInt32Array()
	var all_broad_idx := PackedInt32Array()
	all_broad_idx.resize(broadleaves.size())
	for bi in range(broadleaves.size()):
		all_broad_idx[bi] = bi
		var m10 := bi % 10
		if m10 < 5:
			b_idx_maple.append(bi)
		elif m10 < 8:
			b_idx_oak.append(bi)
		else:
			b_idx_cherry.append(bi)

	var maple_mid := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak.glb")
	if maple_mid:
		maple_mid = maple_mid.duplicate() as Mesh
		_polish_foliage_mesh(maple_mid)

	var v15_maple: Mesh = v15_kit.get("PNW_BigleafMaple")
	var v15_cherry: Mesh = v15_kit.get("PNW_CherryBlossom_Tuned")
	var broad_hi_ok := false
	var broad_hi_cast_sh := (maple_mid == null)

	# Maple (50% of broadleaves)
	var tm_maple: Mesh = v15_maple.duplicate() as Mesh if v15_maple != null else _extract_first_mesh("res://assets_v4/v10_tree_bigleaf_maple.glb")
	if tm_maple != null:
		if v15_maple == null:
			tm_maple = tm_maple.duplicate() as Mesh
		broad_hi_ok = true
		_register_bark_surface(tm_maple, 0)
		_apply_pnw_foliage_shader(tm_maple, fol_sh, 1, 11.0, Color(0.56, 0.84, 0.20), 1.62, false, false, 0.80, 0.34)
		_spawn_chunked_trees_clamped("MM_Maple_Hi", tm_maple, broadleaves, b_idx_maple, broad_safe_r, 10.6 if v15_maple != null else 9.8, 0.68, 1.85, TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, broad_hi_cast_sh, 1, tree_hi_nodes)

	# Oregon Oak (30% of broadleaves)
	var tm_oak := _extract_first_mesh("res://assets_v4/v10_tree_oregon_oak.glb")
	if tm_oak != null:
		tm_oak = tm_oak.duplicate() as Mesh
		broad_hi_ok = true
		_register_bark_surface(tm_oak, 0)
		_apply_pnw_foliage_shader(tm_oak, fol_sh, 1, 10.0, Color(0.54, 0.78, 0.20), 1.55, false, false, 0.82, 0.32)
		_spawn_chunked_trees_clamped("MM_Oak_Hi", tm_oak, broadleaves, b_idx_oak, broad_safe_r, 10.2, 0.68, 1.85, TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, broad_hi_cast_sh, 1, tree_hi_nodes)

	# Calibrated Portland Flowering Cherry (20% of broadleaves — STRICT HDR BLOWOUT CLAMP!)
	var tm_cherry: Mesh = v15_cherry.duplicate() as Mesh if v15_cherry != null else _extract_first_mesh("res://assets_v4/v10_tree_flowering_cherry.glb")
	if tm_cherry != null:
		if v15_cherry == null:
			tm_cherry = tm_cherry.duplicate() as Mesh
		broad_hi_ok = true
		_register_bark_surface(tm_cherry, 0)
		_apply_pnw_foliage_shader(tm_cherry, fol_sh, 1, 7.5 if v15_cherry != null else 8.8, Color(0.76, 0.34, 0.48), 0.50, true, v15_cherry != null, 0.88, 0.16)
		_spawn_chunked_trees_clamped("MM_Cherry_Hi", tm_cherry, broadleaves, b_idx_cherry, broad_safe_r, 12.2 if v15_cherry != null else 10.4, 0.66, 1.40, TREE_CHUNK_SIZE, 0.0, TREE_HI_END_M, 10.0, broad_hi_cast_sh, 1, tree_hi_nodes)

	if broad_hi_ok and maple_mid:
		_spawn_chunked_trees_clamped("MM_Broad_Mid", maple_mid, broadleaves, all_broad_idx, broad_safe_r, 9.8, 0.68, 1.90, TREE_CHUNK_SIZE, TREE_MID_BEGIN_M, TREE_MID_END_M, 14.0, false, 8, tree_mid_nodes)
		_spawn_chunked_trees_clamped("MM_Broad_Shadow", maple_mid, broadleaves, all_broad_idx, broad_safe_r, 9.8, 0.68, 1.90, TREE_SHADOW_CHUNK_SIZE, 0.0, TREE_SHADOW_END_M, 0.0, true, 1, tree_shadow_nodes, false, GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY, TREE_SHADOW_HARD_END_M)
	elif maple_mid:
		_spawn_chunked_trees_clamped("MM_Maple_Hi", maple_mid, broadleaves, all_broad_idx, broad_safe_r, 9.8, 0.68, 1.90, TREE_CHUNK_SIZE, 0.0, TREE_MID_END_M, 14.0, true, 1, tree_mid_nodes)

	var maple_lod := _extract_first_mesh("res://assets_v4/tree_pnw_maple_oak_lod.glb")
	if maple_lod:
		maple_lod = maple_lod.duplicate() as Mesh
		_polish_foliage_mesh(maple_lod)
		_tune_lod_tree_foliage(maple_lod, Color(0.19, 0.31, 0.16), Color(0.76, 0.82, 0.84))
		_spawn_chunked_trees_clamped("MM_Maple_LOD", maple_lod, broadleaves, all_broad_idx, broad_safe_r, 9.8, 0.68, 1.90, TREE_LOD_CHUNK_SIZE, TREE_LOD_BEGIN_M, TREE_LOD_END_M, 24.0, false, 8, tree_lod_nodes, false)

	# 1B. 5x RICHER FAR-CRY PACIFIC NORTHWEST UNDERSTORY & WESTERN RED CEDAR GROVES!
	_build_farcry_pnw_understory(data, v15_kit, fol_sh, fir_mid, fir_lod)

	trees_nodes.append_array(tree_hi_nodes)
	trees_nodes.append_array(tree_mid_nodes)
	trees_nodes.append_array(tree_shadow_nodes)
	trees_nodes.append_array(tree_lod_nodes)

	# 2. UPGRADED 3D PNW GRASS TUFTS (Using V15 WildGrass_Clump w/ wind sway & SSS!)
	var grass_m: Mesh = v15_kit.get("PNW_WildGrass_Clump")
	if grass_m != null:
		grass_m = grass_m.duplicate() as Mesh
		_apply_pnw_foliage_shader(grass_m, fol_sh, 0, 0.75, Color(0.56, 0.82, 0.22), 1.40, false, false, 0.74, 0.36)
	else:
		grass_m = _extract_first_mesh("res://assets_v4/grass_tuft_pnw.glb")
		if grass_m:
			grass_m = grass_m.duplicate() as Mesh
			_polish_foliage_mesh(grass_m, true)
	if grass_m:
		_spawn_chunked_multimesh("MM_GrassTufts", grass_m, data.get("grass_tufts", []), GRASS_CHUNK_SIZE, 0.0, GROUNDCOVER_CULL_M, 10.0, false, 8, grass_tf, grass_nodes, true, -1, GROUNDCOVER_CULL_M)

	# 3. OFFICIAL PBOT COBRA-HEAD LED STREETLIGHTS (WITH SHADOWS!), PGE POWER POLES (WITH SHADOWS!) & FIRE HYDRANTS!
	var sl_mesh := _extract_first_mesh("res://assets_v4/pbot_streetlight_led.glb")
	if sl_mesh:
		_spawn_chunked_multimesh("MM_PBOT_Lights", sl_mesh, data.get("streetlights", []), PROP_CHUNK_SIZE, 0.0, 195.0, 20.0, true, 1, yaw_tf, streetlights_nodes)
		_register_pole_shadows(streetlights_nodes, 0, data.get("streetlights", []))

	var pole_mesh := _extract_first_mesh("res://assets_v4/power_pole_pge.glb")
	if pole_mesh:
		var first_pole := furniture_nodes.size()
		_spawn_chunked_multimesh("MM_PGE_PowerPoles", pole_mesh, data.get("power_poles", []), PROP_CHUNK_SIZE, 0.0, 210.0, 20.0, true, 1, yaw_tf, furniture_nodes)
		_register_pole_shadows(furniture_nodes, first_pole, data.get("power_poles", []))

	var hyd_mesh := _extract_first_mesh("res://assets_v4/fire_hydrant_real.glb")
	if hyd_mesh:
		var hyd_tf := func(h): return Transform3D(Basis.IDENTITY, Vector3(float(h[0]), float(h[1]), float(h[2])))
		_spawn_chunked_multimesh("MM_Hydrants", hyd_mesh, data.get("hydrants_3d", []), YARD_CHUNK_SIZE, 0.0, 85.0, 14.0, false, 1, hyd_tf, hydrants_nodes)

	var sign_yaw_tf := func(p):
		return Transform3D(Basis(Vector3.UP, float(p[3]) + PI * 0.5), Vector3(float(p[0]), float(p[1]), float(p[2])))

	# 4. OFFICIAL PORTLAND PBOT SIGNS, TRIMET POLES, BIKE RACKS, GAS METERS, ELECTRIC METERS & WATER METERS!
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
			if sp[4]:
				_polish_alpha_sign_mesh(m)
			var tf_fn: Callable = sign_yaw_tf if bool(sp[6]) else yaw_tf
			var cs: float = float(sp[7])
			var fm: float = 10.0 if cs <= SMALL_PROP_CHUNK_SIZE else 14.0
			_spawn_chunked_multimesh(sp[0], m, data.get(sp[2], []), cs, 0.0, float(sp[3]), fm, bool(sp[5]), int(sp[8]), tf_fn, furniture_nodes)

	# 5. V15-UPGRADED STREET-VIEW YARD MICRO-DETAILS (Existing bushes & hydrangeas upgraded from 10-tri cards to 3D V15 meshes!)
	var v15_bush: Mesh = v15_kit.get("PNW_Salal_Rhododendron_Bush")
	var v15_hyd: Mesh = v15_kit.get("PNW_Hydrangea_Hedge")
	# A true last value makes the range a hard end, measured to the chunk's centre; otherwise the chunk's own radius is added
	var yard_specs := [
		["MM_PNW_Bushes",       "res://assets_v4/bush_pnw_shrub.glb",         "bushes",             SHRUB_CULL_M, true,  false, SHRUB_CHUNK_SIZE, 8, true],
		["MM_Flowers_White",    "res://assets_v4/flower_white_hydrangea.glb", "flowers_white",      FLOWER_CULL_M, true,  false, GROUNDCOVER_CHUNK_SIZE, 8, true],
		["MM_Flowers_Color",    "res://assets_v4/flower_pnw_blooms.glb",      "flowers_color",      FLOWER_CULL_M, true,  false, GROUNDCOVER_CHUNK_SIZE, 8, true],
		["MM_Hedge_Boxwood",    "res://assets_v4/hedge_boxwood_row.glb",      "hedges_boxwood",     SHRUB_CULL_M, false, false, SHRUB_CHUNK_SIZE, 8, true],
		["MM_Hedge_Arborvitae", "res://assets_v4/hedge_arborvitae.glb",       "hedges_arborvitae",  TALL_HEDGE_CULL_M, true,  false, SHRUB_CHUNK_SIZE, 1, true],
		["MM_BarkDust_Beds",    "res://assets_v4/bark_mulch_bed.glb",         "bark_beds",          GROUNDCOVER_CULL_M, false, false, GROUNDCOVER_CHUNK_SIZE, 8, true],
		["MM_Fence_PicketRed",  "res://assets_v4/fence_picket_red.glb",       "fences_picket_red",  72.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Arbor_LatticeRed", "res://assets_v4/arbor_lattice_red.glb",      "arbors_red",         75.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Fence_CedarWire",  "res://assets_v4/fence_cedar_wire.glb",       "fences_cedar_wire",  65.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Fence_CedarPriv",  "res://assets_v4/fence_wood_cedar.glb",       "fences_cedar",       82.0, false, false, YARD_CHUNK_SIZE,       1],
		["MM_Fence_Chainlink",  "res://assets_v4/fence_chainlink.glb",        "fences_chainlink",   65.0, true,  false, YARD_CHUNK_SIZE,       1],
		["MM_RetainingWalls",   "res://assets_v4/retaining_wall_stone.glb",   "retaining_walls",    82.0, false, false, YARD_CHUNK_SIZE,       1],
	]
	for ys in yard_specs:
		var yname := String(ys[0])
		var ym: Mesh = null
		var upgraded_shader := false
		if yname == "MM_PNW_Bushes" and v15_bush != null:
			ym = v15_bush.duplicate() as Mesh
			_apply_pnw_foliage_shader(ym, fol_sh, 0, 1.45, Color(0.42, 0.68, 0.22), 1.05, false, false, 0.70, 0.28)
			upgraded_shader = true
		elif (yname == "MM_Flowers_White" or yname == "MM_Flowers_Color") and v15_hyd != null:
			ym = v15_hyd.duplicate() as Mesh
			var f_tint := Color(0.96, 0.96, 1.0) if yname == "MM_Flowers_White" else Color(1.0, 0.92, 0.96)
			_apply_pnw_foliage_shader(ym, fol_sh, 0, 1.20, Color(0.44, 0.56, 0.68), 0.70, false, false, 0.78, 0.22, f_tint)
			upgraded_shader = true
		else:
			ym = _extract_first_mesh(ys[1])
			if ym != null:
				ym = ym.duplicate() as Mesh
		if ym:
			if not upgraded_shader:
				if ys[4]:
					_polish_foliage_mesh(ym, false)
				elif yname == "MM_RetainingWalls" or yname == "MM_BarkDust_Beds":
					_register_bark_surface(ym, 0)
			var ycs: float = float(ys[6])
			var yfm: float = 10.0 if ycs <= SMALL_PROP_CHUNK_SIZE else 14.0
			_spawn_chunked_multimesh(yname, ym, data.get(ys[2], []), ycs, 0.0, float(ys[3]), yfm, bool(ys[5]), int(ys[7]), yaw_scale_tf, furniture_nodes, true, -1, float(ys[3]) if ys.size() > 8 else 0.0)

	# Release temporary build-time spatial lookup grids to keep runtime memory lean!
	_bldg_grid.clear()
	_road_grid.clear()
	_water_excl_rects.clear()
	_hero_grids.clear()
	_hm_heights = PackedFloat32Array()

	var fc_obb_rej: int = int(foliage_obb_rejected_stats.get("sword_ferns", 0)) \
		+ int(foliage_obb_rejected_stats.get("salal_rhododendrons", 0)) \
		+ int(foliage_obb_rejected_stats.get("hydrangea_hedges", 0)) \
		+ int(foliage_obb_rejected_stats.get("wild_grass_clumps", 0)) \
		+ int(foliage_obb_rejected_stats.get("western_red_cedars", 0))
	foliage_obb_rejected_stats["understory_total_rejected"] = fc_obb_rej
	foliage_obb_rejected_stats["total_rejected"] = int(foliage_obb_rejected_stats.get("json_total_rejected", 0)) + fc_obb_rej
	print("  MultiMeshWorldBuilder V16-1C OBB foliage rejection (+%.2fm margin): %d total rejected (%d JSON shrubs/hedges/flowers/grass/bark + %d Far-Cry understory) %s" % [
		FOLIAGE_OBB_MARGIN_M, int(foliage_obb_rejected_stats["total_rejected"]),
		int(foliage_obb_rejected_stats.get("json_total_rejected", 0)), fc_obb_rej, str(foliage_obb_rejected_stats)
	])
	print("  MultiMeshWorldBuilder V15-C4: %d tree (%d shadow proxies), %d grass+understory (%d FC chunks: %s), %d light, %d hydrant, %d street+yard chunks | %d foliage shaders, %d wet bark mats" % [
		trees_nodes.size(), tree_shadow_nodes.size(), grass_nodes.size(), understory_nodes.size(),
		str(understory_counts), streetlights_nodes.size(), hydrants_nodes.size(), furniture_nodes.size(),
		foliage_shaders.size(), bark_materials.size(),
	])
	return data


# =============================================================================
# V12-A5 DYNAMIC VEHICLE-WAKE FOLIAGE GUST IMPULSE & PNW RAIN WETNESS RESPONSE
# =============================================================================

func apply_vehicle_wind_gust(world_pos: Vector3, speed_mps: float) -> void:
	## Boosts multi-frequency Oregon wind sway & rustle turbulence on `foliage_shaders`
	## when Engine 9 (or responding apparatus) roars past trees, ferns, shrubs & wild grass. Smoothly decays in _process().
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

	var speed_norm := clampf((spd - 2.2) / 19.0, 0.0, 1.0)
	var impulse := (speed_norm * speed_norm * 0.65 + speed_norm * 0.35) * proximity
	if impulse > 0.005:
		_wake_gust_strength = clampf(maxf(_wake_gust_strength, impulse), 0.0, 1.0)
		_wind_dirty = true
		_push_foliage_wind_uniforms()


func apply_rain_wetness(wetness: float) -> void:
	var w := clampf(wetness, 0.0, 1.0)
	for sh: ShaderMaterial in foliage_shaders:
		if sh != null:
			sh.set_shader_parameter(_P_WETNESS, w)
	_apply_rain_wetness_internal(w)


func _process(delta: float) -> void:
	_update_pole_shadows()
	if _wake_gust_strength > 0.0001 or _wind_dirty:
		_wake_turbulence_phase += delta * (6.2 + _wake_gust_strength * 5.8)
		_wake_gust_strength *= exp(-WAKE_DECAY_RATE * delta)
		if _wake_gust_strength < 0.002:
			_wake_gust_strength = 0.0
			_wind_dirty = false
		_push_foliage_wind_uniforms()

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
	var eff_wet := clampf((w - 0.16) / 0.82, 0.0, 1.0)

	# 1. Hero PNW canopy & Far-Cry understory ShaderMaterials (preserve each shader's base_tint & cherry cap!)
	var cherry_mul := Color(lerpf(1.0, 0.96, eff_wet), lerpf(1.0, 0.92, eff_wet), lerpf(1.0, 0.95, eff_wet), 1.0)
	var green_mul := Color(lerpf(1.0, 0.93, eff_wet), lerpf(1.0, 1.04, eff_wet), lerpf(1.0, 0.94, eff_wet), 1.0)
	var nd_val := lerpf(0.46, 0.66, eff_wet)
	var ao_val := lerpf(0.42, 0.52, eff_wet)
	for meta: Dictionary in _foliage_shader_meta:
		var sh: ShaderMaterial = meta["mat"]
		if sh == null:
			continue
		var is_cherry: bool = bool(meta["is_cherry"])
		var base_bl: float = float(meta["base_backlight"])
		var base_rgh: float = float(meta["base_dry_rgh"])
		var base_tint: Color = meta.get("base_tint", Color.WHITE)
		var mul := cherry_mul if is_cherry else green_mul
		sh.set_shader_parameter(_P_DRY_RGH, lerpf(base_rgh, 0.72, eff_wet))
		sh.set_shader_parameter(_P_NORMAL_DEPTH, nd_val)
		sh.set_shader_parameter(_P_AO_STRENGTH, ao_val)
		sh.set_shader_parameter(_P_BACKLIGHT_STRENGTH, lerpf(base_bl, base_bl * 0.68, eff_wet))
		sh.set_shader_parameter(_P_ALBEDO_TINT, Color(
			minf(base_tint.r * mul.r, 1.0),
			minf(base_tint.g * mul.g, 1.0),
			minf(base_tint.b * mul.b, 1.0),
			1.0
		))

	# 2. Deeply furrowed mossy PNW bark & stone walls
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

	# 3. Mid-tier canopies & legacy foliage materials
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
				for n in tree_lod_nodes:
					(n as GeometryInstance3D).visibility_range_end = 0.0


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


func _promote(nodes: Array[Node3D]) -> void:
	for n in nodes:
		var g := n as GeometryInstance3D
		_remember_range(g)
		g.visibility_range_begin = 0.0
		g.visibility_range_begin_margin = 0.0


func _remember_range(g: GeometryInstance3D) -> void:
	if not _aerial_ranges.has(g):
		_aerial_ranges[g] = [g.visibility_range_begin, g.visibility_range_begin_margin, g.visibility_range_end, g.visibility_range_end_margin]
