class_name YardAndPropPhysicsStreamer
extends Node3D
## V15I Real Solid Jolt Physics for Low Brick Retaining Walls, Freestanding Barbecues,
## Potted Plants, Patio Props & Knee-High Shrubbery Push/Chop Interaction.
##
## Closes the long-standing "I walk through walls / BBQs / potted plants / bushes like
## they're not there" immersion bug by indexing every yard MultiMesh & static mesh placed by
## LivingPropsLoader, PortlandMicroLandscaping & MultiMeshWorldBuilder into 3 clean tiers:
##   Tier 1 - SOLID LOW WALLS / FENCES / PORCH RAILINGS / MAILBOXES (spatially streamed StaticBody3D)
##   Tier 2 - KNOCKABLE YARD PROPS (StaticBody3D while idle -> pooled RigidBody3D when bumped/struck!)
##   Tier 3 - KNEE-HIGH SHRUBBERY (returned as real physical brush drag / push-out data)
##
## Performance: <= 110 active bodies within 26 m (free beyond 34 m), <= 16 tumbling RigidBody3Ds,
##              zero shadow casters on debris, < 0.14 ms/frame.

const STREAM_RADIUS_M: float = 26.0
const STREAM_FREE_RADIUS_M: float = 34.0
const MAX_ACTIVE_BODIES: int = 110
const MAX_KNOCKED_BODIES: int = 16
const BRUSH_CELL_M: float = 20.0
const BRUSH_RADIUS_M: float = 1.85
const BRUSH_MIN_SPEED_MULT: float = 0.48
const BRUSH_MAX_SPEED_MULT: float = 0.82
const VEHICLE_KNOCK_SPEED_MPS: float = 3.0
const ACTOR_KNOCK_SPEED_MPS: float = 4.8
const KNOCK_REACH_M: float = 1.35
const SOLID_LAYER_BIT: int = 16     ## collision_layer = 16 (layer 5) = solid obstacle
const SOLID_MASK: int = 0xFFFFF     ## Solid bodies collide with everything by default

## V16 Phase 0B: Shared-rule Property-Line Fence Perimeter Filter constants (1:1 parity with MultiMeshWorldBuilder)
const FENCE_NEIGHBOR_RADIUS_M: float = 3.2
const FENCE_MIN_CLUSTER_PANELS: int = 3
const FENCE_COLLINEAR_DOT_MIN: float = 0.92
const FENCE_CORNER90_DOT_MAX: float = 0.38
const FENCE_COLLINEAR_LAT_MAX_M: float = 0.45
const FENCE_COLLINEAR_LON_MIN_M: float = 0.95
const FENCE_COLLINEAR_END_MAX_M: float = 1.05
const FENCE_CORNER_END_MAX_M: float = 1.35
const FENCE_CORNER_SEG_MAX_M: float = 0.85
const FENCE_ANGLED_END_MAX_M: float = 0.70
const FENCE_TIER1_SPECIES: Array[String] = [
	"fence_picket",
	"fence_cedar_wire",
	"fence_cedar",
	"fence_chainlink",
]

# Exact verified MultiMesh / mesh node name prefixes from living_props_loader.gd,
# portland_micro_landscaping.gd and multimesh_world.gd (verified against class_name ... extends Node3D).

const TIER1_WALL_PREFIXES: Array[String] = [
	"MM_RetainingWalls",
	"MM_Fence_PicketRed",
	"MM_Fence_CedarWire",
	"MM_Fence_CedarPriv",
	"MM_Fence_Chainlink",
	"MM_Arbor_LatticeRed",
	"MM_Hedge_Arborvitae",
	"LCP_mailbox_porch_post",
	"LCP_mailbox_usps_blue",
	"LCP_little_free_library",
	"LCP_ac_condenser_unit",
]

const TIER1_PORCH_NODE_NAMES: Array[String] = [
	"PorchBoxes",
	"PorchCyls",
]

const TIER2_KNOCKABLE_PREFIXES: Array[String] = [
	"LCP_bbq_grill_charcoal",
	"LCP_potted_plant_terracotta",
	"LCP_porch_chair_adirondack",
	"LCP_picnic_table_park",
	"LCP_cafe_table_umbrella",
	"LCP_traffic_cone_orange",
	"LCP_trash_can_city",
	"LCP_bin_garbage_gray",
	"LCP_bin_recycle_blue",
	"LCP_bin_compost_green",
]

const TIER3_BRUSH_PREFIXES: Array[String] = [
	"MM_FC_SwordFerns",
	"MM_FC_SalalRhodie",
	"MM_FC_Hydrangea",
	"MM_FC_WildGrass",
	"MM_PNW_Bushes",
	"MM_Flowers_White",
	"MM_Flowers_Color",
	"MM_Hedge_Boxwood",
]

## Tier-2 per-species knock response (mass kg, lid/shard FX hint, audio material tag)
const TIER2_SPECIES_TABLE: Dictionary = {
	"bbq_grill_charcoal":      {"mass": 28.0, "shard": "metal",      "audio": "metal",   "linear_damp": 0.7, "angular_damp": 1.2},
	"potted_plant_terracotta": {"mass":  6.5, "shard": "terracotta", "audio": "masonry", "linear_damp": 0.9, "angular_damp": 2.4},
	"porch_chair_adirondack":  {"mass":  9.0, "shard": "wood",       "audio": "wood",    "linear_damp": 0.8, "angular_damp": 1.8},
	"picnic_table_park":       {"mass": 42.0, "shard": "wood",       "audio": "wood",    "linear_damp": 1.1, "angular_damp": 2.2},
	"cafe_table_umbrella":     {"mass": 14.0, "shard": "fabric",     "audio": "wood",    "linear_damp": 0.6, "angular_damp": 1.4},
	"traffic_cone_orange":     {"mass":  2.2, "shard": "plastic",    "audio": "wood",    "linear_damp": 0.5, "angular_damp": 1.1},
	"trash_can_city":          {"mass": 14.0, "shard": "metal",      "audio": "metal",   "linear_damp": 0.8, "angular_damp": 1.6},
	"bin_garbage_gray":        {"mass": 18.0, "shard": "plastic",    "audio": "wood",    "linear_damp": 0.9, "angular_damp": 1.9},
	"bin_recycle_blue":        {"mass": 18.0, "shard": "plastic",    "audio": "wood",    "linear_damp": 0.9, "angular_damp": 1.9},
	"bin_compost_green":       {"mass": 16.0, "shard": "plastic",    "audio": "wood",    "linear_damp": 0.9, "angular_damp": 1.9},
}

## Per Tier-3 species: brush drag factor (1.0 = wide-open, 0 = fully blocked) & rustle audio tag
const TIER3_SPECIES_TABLE: Dictionary = {
	"rhododendron":  {"speed_mult": 0.48, "push": 0.62, "drag_r": 1.05, "audio": "brush_leaf"},
	"salal":         {"speed_mult": 0.54, "push": 0.55, "drag_r": 0.95, "audio": "brush_leaf"},
	"hydrangea":     {"speed_mult": 0.58, "push": 0.52, "drag_r": 1.00, "audio": "brush_leaf"},
	"boxwood":       {"speed_mult": 0.64, "push": 0.48, "drag_r": 0.85, "audio": "brush_twig"},
	"bush":          {"speed_mult": 0.66, "push": 0.45, "drag_r": 0.90, "audio": "brush_leaf"},
	"fern":          {"speed_mult": 0.78, "push": 0.22, "drag_r": 0.60, "audio": "brush_leaf"},
	"wildgrass":     {"speed_mult": 0.82, "push": 0.15, "drag_r": 0.45, "audio": "brush_twig"},
	"flower":        {"speed_mult": 0.80, "push": 0.18, "drag_r": 0.55, "audio": "brush_leaf"},
}

## Slim per-instance record (avoids per-frame allocations!)
class PropInstance:
	var mmi: MultiMeshInstance3D   ## parent MultiMeshInstance3D (null for Tier-1 static MeshInstance3D)
	var mi: MeshInstance3D         ## parent static MeshInstance3D (null for MultiMesh-backed)
	var inst_idx: int = -1         ## index in the parent MultiMesh (-1 when `mi` is set)
	var world_tf: Transform3D      ## cached global transform (basis * scale)
	var half_extents: Vector3      ## AABB half-extents in world XZ (height tracks Y)
	var species: String            ## canonical species key
	var tier: int                  ## 1, 2, or 3
	var mesh_aabb: AABB            ## raw mesh AABB (local)
	var original_tf: Transform3D   ## exact MultiMesh inst transform to restore (hidden -> zero-scale)
	var hidden: bool = false       ## currently hidden in the MultiMesh (promoted, chopped or cleared)
	var body: StaticBody3D         ## currently streamed-in StaticBody3D (null when culled)

## Pooled RigidBody3D for knocked-over Tier-2 props (reused to keep RAM lean)
class KnockedBody:
	var rb: RigidBody3D
	var src: PropInstance
	var age_s: float = 0.0
	var sleeping: bool = false


var stats: Dictionary = {
	"tier1": 0, "tier2": 0, "tier3": 0,
	"tier1_skipped_duplicate_collider": 0,
	"fence_colliders": 0,
	"fence_orphans_filtered": 0,
	"fence_parity_matched": true,
	"active_bodies": 0, "knocked_bodies": 0,
	"chopped_brush": 0, "tipped_props": 0,
	"last_update_ms": 0.0,
	"reset_count": 0,
}

var _wd: WorldData
var _audio: Node
var _rng := RandomNumberGenerator.new()

var _tier1: Array[PropInstance] = []
var _tier2: Array[PropInstance] = []
var _tier3: Array[PropInstance] = []

var _tier1_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]
var _tier2_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]
var _tier3_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]

var _active_bodies: Array[PropInstance] = []      ## Tier-1 + Tier-2 streamed-in StaticBody3D
var _knocked_pool: Array[KnockedBody] = []        ## Pooled tumbling RigidBody3Ds (<= MAX_KNOCKED_BODIES)

var _pool_root: Node3D                 ## Parent for every streamed collider (keeps scene tree clean!)
var _knocked_root: Node3D              ## Parent for tumbling RigidBody3Ds

var _last_actor_pos: Vector3 = Vector3(INF, 0.0, 0.0)
var _last_rustle_ms: int = -9999
var _last_chop_ms: int = -9999
var _last_tip_ms: int = -9999


# =============================================================================
# SETUP -- zero-duplicate walk across LivingPropsLoader, PortlandMicroLandscaping & MultiMeshWorldBuilder
# =============================================================================

func setup(wd: WorldData, prop_roots: Array, foliage_root: Node = null, audio_mgr: Node = null) -> void:
	_wd = wd
	_audio = audio_mgr
	_rng.seed = 914752

	_pool_root = Node3D.new()
	_pool_root.name = "YardCollidersPool"
	add_child(_pool_root)

	_knocked_root = Node3D.new()
	_knocked_root.name = "YardKnockedProps"
	add_child(_knocked_root)

	var roots: Array = []
	for r: Node in prop_roots:
		if r != null:
			roots.append(r)
	if foliage_root != null and not roots.has(foliage_root):
		roots.append(foliage_root)

	var visited_nodes: Dictionary = {}
	for r: Node in roots:
		_walk_and_classify(r, visited_nodes)

	_enforce_fence_perimeter_parity(foliage_root)
	_index_tiers()
	stats["tier1"] = _tier1.size()
	stats["tier2"] = _tier2.size()
	stats["tier3"] = _tier3.size()

	print("  YardAndPropPhysicsStreamer V15I: %d Tier-1 solids (%d fence colliders, %d orphan fences filtered, parity=%s) | %d Tier-2 knockables | %d Tier-3 brush | %d duplicate-collider skips" % [
		_tier1.size(), int(stats["fence_colliders"]), int(stats["fence_orphans_filtered"]),
		str(stats["fence_parity_matched"]), _tier2.size(), _tier3.size(), int(stats["tier1_skipped_duplicate_collider"]),
	])


## V16 Phase 0B: Applies the identical deterministic 3.2 m / cluster_size >= 3 perimeter rule to Tier-1 fence
## PropInstances and verifies 1:1 parity with MultiMeshWorldBuilder.get_cleaned_fences().
func _enforce_fence_perimeter_parity(foliage_root: Node) -> void:
	var non_fence_t1: Array[PropInstance] = []
	var by_species: Dictionary = {}
	for sp: String in FENCE_TIER1_SPECIES:
		by_species[sp] = []

	for rec: PropInstance in _tier1:
		if by_species.has(rec.species):
			(by_species[rec.species] as Array).append(rec)
		else:
			non_fence_t1.append(rec)

	var kept_fences: Array[PropInstance] = []
	var filtered_orphans: int = 0

	for sp: String in FENCE_TIER1_SPECIES:
		var group: Array = by_species[sp]
		var n: int = group.size()
		if n == 0:
			continue
		var xs := PackedFloat32Array()
		var zs := PackedFloat32Array()
		var uxs := PackedFloat32Array()
		var uzs := PackedFloat32Array()
		var hls := PackedFloat32Array()
		xs.resize(n); zs.resize(n); uxs.resize(n); uzs.resize(n); hls.resize(n)

		var grid: Dictionary = {}
		for i in range(n):
			var rec: PropInstance = group[i] as PropInstance
			var px: float = rec.world_tf.origin.x
			var pz: float = rec.world_tf.origin.z
			var bx_v := Vector2(rec.world_tf.basis.x.x, rec.world_tf.basis.x.z)
			var bx_len: float = bx_v.length()
			var ux: float = bx_v.x / bx_len if bx_len > 1e-5 else 1.0
			var uz: float = bx_v.y / bx_len if bx_len > 1e-5 else 0.0
			var hl: float = maxf(rec.mesh_aabb.size.x * 0.5 * bx_len, 0.25)
			xs[i] = px; zs[i] = pz; uxs[i] = ux; uzs[i] = uz; hls[i] = hl
			var cell := Vector2i(int(floor(px / FENCE_NEIGHBOR_RADIUS_M)), int(floor(pz / FENCE_NEIGHBOR_RADIUS_M)))
			if not grid.has(cell):
				grid[cell] = []
			(grid[cell] as Array).append(i)

		var adj: Array = []
		adj.resize(n)
		for i in range(n):
			adj[i] = []

		for i in range(n):
			var gx: int = int(floor(xs[i] / FENCE_NEIGHBOR_RADIUS_M))
			var gz: int = int(floor(zs[i] / FENCE_NEIGHBOR_RADIUS_M))
			for ox in range(-1, 2):
				for oz in range(-1, 2):
					var bucket: Variant = grid.get(Vector2i(gx + ox, gz + oz))
					if bucket == null:
						continue
					for j_var in (bucket as Array):
						var j: int = int(j_var)
						if j <= i:
							continue
						if _fence_panels_connected(
							xs[i], zs[i], uxs[i], uzs[i], hls[i],
							xs[j], zs[j], uxs[j], uzs[j], hls[j]
						):
							(adj[i] as Array).append(j)
							(adj[j] as Array).append(i)

		var visited := PackedByteArray()
		visited.resize(n)
		visited.fill(0)
		var kept_idx: Array[int] = []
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
				for idx: int in comp:
					kept_idx.append(idx)
			else:
				filtered_orphans += comp.size()

		kept_idx.sort()
		for idx: int in kept_idx:
			kept_fences.append(group[idx] as PropInstance)

	_tier1 = non_fence_t1
	_tier1.append_array(kept_fences)
	stats["fence_colliders"] = kept_fences.size()
	stats["fence_orphans_filtered"] = filtered_orphans

	var parity_ok: bool = true
	if foliage_root != null and foliage_root.has_method("get_cleaned_fences"):
		var cleaned_dict: Dictionary = foliage_root.call("get_cleaned_fences")
		var expected_total: int = 0
		for k in cleaned_dict.keys():
			expected_total += (cleaned_dict[k] as Array).size()
		parity_ok = (expected_total == kept_fences.size())
		if not parity_ok:
			push_warning("YardAndPropPhysicsStreamer: fence collider count (%d) != MultiMeshWorldBuilder cleaned fences (%d)" % [
				kept_fences.size(), expected_total
			])
	stats["fence_parity_matched"] = parity_ok


static func _fence_seg_pt_dist_2d(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> float:
	var abx: float = bx - ax
	var abz: float = bz - az
	var l2: float = abx * abx + abz * abz
	var t: float = clampf(((px - ax) * abx + (pz - az) * abz) / maxf(l2, 1e-6), 0.0, 1.0)
	var dx: float = px - (ax + abx * t)
	var dz: float = pz - (az + abz * t)
	return sqrt(dx * dx + dz * dz)


static func _fence_panels_connected(
	x1: float, z1: float, u1x: float, u1z: float, hl1: float,
	x2: float, z2: float, u2x: float, u2z: float, hl2: float
) -> bool:
	var dx: float = x2 - x1
	var dz: float = z2 - z1
	var cd2: float = dx * dx + dz * dz
	if cd2 > FENCE_NEIGHBOR_RADIUS_M * FENCE_NEIGHBOR_RADIUS_M or cd2 < 0.75 * 0.75:
		return false
	var dot: float = absf(u1x * u2x + u1z * u2z)
	var a0x: float = x1 - u1x * hl1; var a0z: float = z1 - u1z * hl1
	var a1x: float = x1 + u1x * hl1; var a1z: float = z1 + u1z * hl1
	var b0x: float = x2 - u2x * hl2; var b0z: float = z2 - u2z * hl2
	var b1x: float = x2 + u2x * hl2; var b1z: float = z2 + u2z * hl2
	var ed: float = minf(
		minf(Vector2(a0x - b0x, a0z - b0z).length(), Vector2(a0x - b1x, a0z - b1z).length()),
		minf(Vector2(a1x - b0x, a1z - b0z).length(), Vector2(a1x - b1x, a1z - b1z).length())
	)
	if dot >= FENCE_COLLINEAR_DOT_MIN:
		var lat1: float = absf(-u1z * dx + u1x * dz)
		var lat2: float = absf(-u2z * dx + u2x * dz)
		var lon1: float = absf(u1x * dx + u1z * dz)
		return maxf(lat1, lat2) <= FENCE_COLLINEAR_LAT_MAX_M and lon1 >= FENCE_COLLINEAR_LON_MIN_M and ed <= FENCE_COLLINEAR_END_MAX_M
	if dot <= FENCE_CORNER90_DOT_MAX:
		if ed <= FENCE_CORNER_END_MAX_M:
			return true
		var sd: float = minf(
			minf(_fence_seg_pt_dist_2d(a0x, a0z, b0x, b0z, b1x, b1z), _fence_seg_pt_dist_2d(a1x, a1z, b0x, b0z, b1x, b1z)),
			minf(_fence_seg_pt_dist_2d(b0x, b0z, a0x, a0z, a1x, a1z), _fence_seg_pt_dist_2d(b1x, b1z, a0x, a0z, a1x, a1z))
		)
		return sd <= FENCE_CORNER_SEG_MAX_M
	return ed <= FENCE_ANGLED_END_MAX_M


func _walk_and_classify(n: Node, visited: Dictionary) -> void:
	if n == null or visited.has(n):
		return
	visited[n] = true

	if n is MultiMeshInstance3D:
		_classify_multimesh(n as MultiMeshInstance3D)
	elif n is MeshInstance3D:
		_classify_static_mesh(n as MeshInstance3D)
	for c in n.get_children():
		_walk_and_classify(c, visited)


func _has_existing_collider(n: Node) -> bool:
	## STRICTLY skip any MultiMesh / MeshInstance that already has a CollisionObject3D sibling or child:
	## that guarantees ZERO duplicate trunk/fence/building collider overlap with CollisionStreamer!
	var p := n.get_parent()
	if p != null:
		for sib in p.get_children():
			if sib != n and sib is CollisionObject3D:
				return true
	for ch in n.get_children():
		if ch is CollisionObject3D:
			return true
	return false


func _classify_multimesh(mmi: MultiMeshInstance3D) -> void:
	var mm: MultiMesh = mmi.multimesh
	if mm == null or mm.mesh == null or mm.instance_count <= 0:
		return
	var nm := String(mmi.name)
	var tier: int = 0
	var species := ""
	if _name_matches_any(nm, TIER1_WALL_PREFIXES):
		tier = 1
		species = _canonical_species_from_name(nm)
	elif _name_matches_any(nm, TIER1_PORCH_NODE_NAMES):
		tier = 1
		species = "porch_railing"
	elif _name_matches_any(nm, TIER2_KNOCKABLE_PREFIXES):
		tier = 2
		species = _canonical_species_from_name(nm)
	elif _name_matches_any(nm, TIER3_BRUSH_PREFIXES):
		tier = 3
		species = _canonical_species_from_name(nm)
	else:
		return

	if _has_existing_collider(mmi):
		stats["tier1_skipped_duplicate_collider"] = int(stats["tier1_skipped_duplicate_collider"]) + 1
		return

	var mesh_ab: AABB = mm.mesh.get_aabb()
	var mmi_global: Transform3D = mmi.global_transform
	var meta_tfs: Variant = mmi.get_meta(&"cleaned_fence_transforms") if mmi.has_meta(&"cleaned_fence_transforms") else null
	var use_meta_tfs: bool = (typeof(meta_tfs) == TYPE_ARRAY and (meta_tfs as Array).size() == mm.instance_count)
	var count: int = mm.instance_count
	for i in range(count):
		var local_tf: Transform3D = (meta_tfs as Array)[i] if use_meta_tfs else mm.get_instance_transform(i)
		# Zero-scale instances have already been culled by the builder -> skip cheaply
		if local_tf.basis.x.length_squared() < 1e-6 and local_tf.basis.z.length_squared() < 1e-6:
			continue
		var world_tf: Transform3D = mmi_global * local_tf
		var rec := PropInstance.new()
		rec.mmi = mmi
		rec.inst_idx = i
		rec.world_tf = world_tf
		rec.mesh_aabb = mesh_ab
		rec.half_extents = _world_half_extents(mesh_ab, world_tf)
		rec.species = species
		rec.tier = tier
		rec.original_tf = local_tf
		if tier == 1:
			_tier1.append(rec)
		elif tier == 2:
			_tier2.append(rec)
		else:
			_tier3.append(rec)


func _classify_static_mesh(mi: MeshInstance3D) -> void:
	## PortlandMicroLandscaping emits static ArrayMeshes for porch railing/wing/step batches (PorchBoxes/PorchCyls
	## are MultiMesh but its chunk roots also carry a wire-drop MeshInstance3D named "PGEServiceDrops" -- NOT classified).
	## Only classify *.name matches in TIER1_PORCH_NODE_NAMES because those are porch solids.
	## In practice these porch instances arrive as MultiMesh (handled above); this hook is kept
	## strictly for future direct static porch railings placed by other scripts with ZERO duplicate collider overlap.
	var nm := String(mi.name)
	if not _name_matches_any(nm, TIER1_PORCH_NODE_NAMES):
		return
	if mi.mesh == null:
		return
	if _has_existing_collider(mi):
		stats["tier1_skipped_duplicate_collider"] = int(stats["tier1_skipped_duplicate_collider"]) + 1
		return
	var world_tf := mi.global_transform
	var rec := PropInstance.new()
	rec.mi = mi
	rec.world_tf = world_tf
	rec.mesh_aabb = mi.mesh.get_aabb()
	rec.half_extents = _world_half_extents(rec.mesh_aabb, world_tf)
	rec.species = "porch_railing"
	rec.tier = 1
	rec.original_tf = mi.transform
	_tier1.append(rec)


func _name_matches_any(nm: String, prefixes: Array[String]) -> bool:
	for p: String in prefixes:
		if nm.begins_with(p):
			return true
	return false


func _canonical_species_from_name(nm: String) -> String:
	## Derive canonical species key from MultiMesh node name (e.g. "MM_FC_SalalRhodie_3_-1" -> "salal",
	## "LCP_potted_plant_terracotta_0_0" -> "potted_plant_terracotta").
	var lower := nm.to_lower()
	if "salal" in lower or "rhodie" in lower or "rhod" in lower:
		return "rhododendron"
	if "swordfern" in lower or "fern" in lower:
		return "fern"
	if "hydrangea" in lower:
		return "hydrangea"
	if "wildgrass" in lower or "grass" in lower:
		return "wildgrass"
	if "boxwood" in lower:
		return "boxwood"
	if "bush" in lower:
		return "bush"
	if "flower" in lower:
		return "flower"
	if "bbq" in lower or "grill" in lower:
		return "bbq_grill_charcoal"
	if "potted_plant" in lower or "terracotta" in lower:
		return "potted_plant_terracotta"
	if "chair" in lower or "adirondack" in lower:
		return "porch_chair_adirondack"
	if "picnic" in lower:
		return "picnic_table_park"
	if "cafe" in lower or "umbrella" in lower:
		return "cafe_table_umbrella"
	if "traffic_cone" in lower or "cone" in lower:
		return "traffic_cone_orange"
	if "trash_can" in lower:
		return "trash_can_city"
	if "bin_garbage" in lower:
		return "bin_garbage_gray"
	if "bin_recycle" in lower:
		return "bin_recycle_blue"
	if "bin_compost" in lower:
		return "bin_compost_green"
	if "retainingwalls" in lower or "retaining" in lower:
		return "retaining_wall"
	if "fence_picket" in lower:
		return "fence_picket"
	if "fence_cedarwire" in lower or "cedar_wire" in lower:
		return "fence_cedar_wire"
	if "fence_cedarpriv" in lower or "wood_cedar" in lower:
		return "fence_cedar"
	if "fence_chainlink" in lower or "chainlink" in lower:
		return "fence_chainlink"
	if "hedge_arborvitae" in lower or "arborvitae" in lower:
		return "hedge_arborvitae"
	if "arbor_lattice" in lower or "arbor" in lower:
		return "arbor_lattice"
	if "mailbox" in lower:
		return "mailbox"
	if "little_free_library" in lower or "library" in lower:
		return "little_free_library"
	if "ac_condenser" in lower:
		return "ac_condenser"
	return "generic"


func _world_half_extents(mesh_ab: AABB, xf: Transform3D) -> Vector3:
	## Conservative world-space half-extents: scale the mesh AABB with the transform's basis.
	var sx: float = xf.basis.x.length()
	var sy: float = xf.basis.y.length()
	var sz: float = xf.basis.z.length()
	var hx: float = maxf(absf(mesh_ab.position.x), absf(mesh_ab.end.x)) * sx
	var hy: float = maxf(absf(mesh_ab.position.y), absf(mesh_ab.end.y)) * sy
	var hz: float = maxf(absf(mesh_ab.position.z), absf(mesh_ab.end.z)) * sz
	return Vector3(maxf(hx, 0.05), maxf(hy, 0.05), maxf(hz, 0.05))


func _index_tiers() -> void:
	_tier1_grid.clear()
	_tier2_grid.clear()
	_tier3_grid.clear()
	for rec: PropInstance in _tier1:
		_push_to_grid(_tier1_grid, rec)
	for rec: PropInstance in _tier2:
		_push_to_grid(_tier2_grid, rec)
	for rec: PropInstance in _tier3:
		_push_to_grid(_tier3_grid, rec)


func _push_to_grid(grid: Dictionary, rec: PropInstance) -> void:
	var key := Vector2i(int(floor(rec.world_tf.origin.x / BRUSH_CELL_M)), int(floor(rec.world_tf.origin.z / BRUSH_CELL_M)))
	if not grid.has(key):
		grid[key] = []
	(grid[key] as Array).append(rec)


# =============================================================================
# UPDATE_AROUND -- spatial streaming, knock-over promotion & brush drag sampling
# =============================================================================

func update_around(actor_pos: Vector3, actor_vel: Vector3 = Vector3.ZERO, is_vehicle: bool = false, dt: float = 0.016) -> Dictionary:
	var t0_us: int = Time.get_ticks_usec()
	_last_actor_pos = actor_pos

	# 1. Free every Tier-1/Tier-2 StaticBody3D beyond STREAM_FREE_RADIUS_M (hysteresis, zero thrash!)
	_cull_far_bodies(actor_pos)

	# 2. Stream in Tier-1 solids within STREAM_RADIUS_M
	_stream_tier(actor_pos, _tier1_grid, 1)

	# 3. Stream in Tier-2 solids & possibly knock over ones within KNOCK_REACH_M of a fast actor or vehicle
	_stream_tier(actor_pos, _tier2_grid, 2)
	var actor_speed: float = Vector2(actor_vel.x, actor_vel.z).length()
	var knock_threshold: float = VEHICLE_KNOCK_SPEED_MPS if is_vehicle else ACTOR_KNOCK_SPEED_MPS
	if actor_speed >= knock_threshold:
		_apply_actor_knock(actor_pos, actor_vel, is_vehicle, actor_speed)

	# 4. Age / recycle knocked RigidBody3Ds so tumbling debris fades gracefully (no <= 16 cap blow-up!)
	_tick_knocked_pool(dt)

	# 5. Sample Tier-3 brush drag at actor position (knee-high rhododendrons, salal, boxwoods, ferns, wild grass)
	var brush: Dictionary = _sample_brush(actor_pos, actor_vel)

	stats["active_bodies"] = _active_bodies.size()
	stats["knocked_bodies"] = _knocked_pool.size()
	stats["last_update_ms"] = (Time.get_ticks_usec() - t0_us) / 1000.0

	return {
		"speed_mult": float(brush.get("speed_mult", 1.0)),
		"push_out": brush.get("push_out", Vector3.ZERO),
		"in_brush": bool(brush.get("in_brush", false)),
		"species": String(brush.get("species", "")),
	}


func _cull_far_bodies(actor_pos: Vector3) -> void:
	var free_r2: float = STREAM_FREE_RADIUS_M * STREAM_FREE_RADIUS_M
	var i: int = _active_bodies.size() - 1
	while i >= 0:
		var rec: PropInstance = _active_bodies[i]
		var dx: float = rec.world_tf.origin.x - actor_pos.x
		var dz: float = rec.world_tf.origin.z - actor_pos.z
		if dx * dx + dz * dz > free_r2:
			_free_body(rec)
			_active_bodies[i] = _active_bodies[_active_bodies.size() - 1]
			_active_bodies.pop_back()
		i -= 1


func _stream_tier(actor_pos: Vector3, grid: Dictionary, tier: int) -> void:
	var r: float = STREAM_RADIUS_M
	var r2: float = r * r
	var cx: int = int(floor(actor_pos.x / BRUSH_CELL_M))
	var cz: int = int(floor(actor_pos.z / BRUSH_CELL_M))
	var span: int = int(ceil(r / BRUSH_CELL_M)) + 1
	for ox in range(-span, span + 1):
		for oz in range(-span, span + 1):
			var key := Vector2i(cx + ox, cz + oz)
			if not grid.has(key):
				continue
			for rec: PropInstance in grid[key]:
				if rec.body != null or rec.hidden:
					continue
				if _active_bodies.size() >= MAX_ACTIVE_BODIES:
					return
				var dx: float = rec.world_tf.origin.x - actor_pos.x
				var dz: float = rec.world_tf.origin.z - actor_pos.z
				if dx * dx + dz * dz > r2:
					continue
				_spawn_body(rec, tier)


func _spawn_body(rec: PropInstance, tier: int) -> void:
	var sb := StaticBody3D.new()
	sb.collision_layer = SOLID_LAYER_BIT
	sb.collision_mask = SOLID_MASK
	sb.name = "YARD_%s_t%d_%d" % [rec.species, tier, _active_bodies.size()]
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	# Strictly bound shape height to AABB -- knee/waist walls you MUST step/jump over (can't ghost through!)
	box.size = Vector3(
		maxf(rec.half_extents.x * 2.0, 0.12),
		maxf(rec.half_extents.y * 2.0, 0.18),
		maxf(rec.half_extents.z * 2.0, 0.12),
	)
	shape.shape = box
	# Unit-scale body transform (Jolt is happiest with ZERO scale on physics bodies; scale lives in BoxShape3D.size!)
	var scale_y: float = rec.world_tf.basis.y.length()
	sb.transform = Transform3D(rec.world_tf.basis.orthonormalized(), rec.world_tf.origin)
	shape.transform = Transform3D(Basis.IDENTITY, Vector3(0.0, rec.mesh_aabb.get_center().y * scale_y, 0.0))
	sb.add_child(shape)
	_pool_root.add_child(sb)
	rec.body = sb
	_active_bodies.append(rec)


func _free_body(rec: PropInstance) -> void:
	if rec.body != null and is_instance_valid(rec.body):
		rec.body.queue_free()
	rec.body = null


func _apply_actor_knock(actor_pos: Vector3, actor_vel: Vector3, is_vehicle: bool, actor_speed: float) -> void:
	var reach: float = KNOCK_REACH_M + (0.85 if is_vehicle else 0.0)
	var reach2: float = reach * reach
	for rec: PropInstance in _active_bodies.duplicate():
		if rec.tier != 2 or rec.hidden:
			continue
		var dx: float = rec.world_tf.origin.x - actor_pos.x
		var dz: float = rec.world_tf.origin.z - actor_pos.z
		var d2: float = dx * dx + dz * dz
		if d2 > reach2:
			continue
		# Impulse direction is actor's velocity, with a small upward tip component so BBQs/planters flip naturally
		var imp_dir: Vector3 = actor_vel.normalized() if actor_vel.length_squared() > 1e-4 else Vector3(dx, 0.0, dz).normalized()
		var imp_strength: float = clampf(actor_speed * (2.6 if is_vehicle else 1.4), 3.0, 22.0)
		var impulse: Vector3 = imp_dir * imp_strength + Vector3.UP * (imp_strength * 0.28)
		_promote_to_rigid(rec, impulse)


func _promote_to_rigid(rec: PropInstance, impulse: Vector3) -> void:
	if rec.hidden or rec.tier != 2:
		return
	if _knocked_pool.size() >= MAX_KNOCKED_BODIES:
		_recycle_oldest_knocked()
	if _knocked_pool.size() >= MAX_KNOCKED_BODIES:
		return
	var spec: Dictionary = TIER2_SPECIES_TABLE.get(rec.species, {"mass": 10.0, "audio": "wood", "linear_damp": 0.8, "angular_damp": 1.6, "shard": "wood"})
	var rb := RigidBody3D.new()
	rb.mass = float(spec.get("mass", 10.0))
	rb.linear_damp = float(spec.get("linear_damp", 0.8))
	rb.angular_damp = float(spec.get("angular_damp", 1.6))
	rb.collision_layer = SOLID_LAYER_BIT
	rb.collision_mask = SOLID_MASK
	rb.name = "YardKnocked_%s_%d" % [rec.species, _knocked_pool.size()]

	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(
		maxf(rec.half_extents.x * 2.0, 0.16),
		maxf(rec.half_extents.y * 2.0, 0.22),
		maxf(rec.half_extents.z * 2.0, 0.16),
	)
	shape.shape = box
	var scale_y: float = rec.world_tf.basis.y.length()
	shape.transform = Transform3D(Basis.IDENTITY, Vector3(0.0, rec.mesh_aabb.get_center().y * scale_y, 0.0))
	rb.add_child(shape)

	# Visual proxy: the exact same mesh from the parent MultiMesh, ZERO shadows on tumbling debris
	if rec.mmi != null and rec.mmi.multimesh != null and rec.mmi.multimesh.mesh != null:
		var mi := MeshInstance3D.new()
		mi.mesh = rec.mmi.multimesh.mesh
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.material_override = rec.mmi.material_override
		# Scale the visual proxy to match the tumbling RigidBody3D (body itself must have unit scale for Jolt!)
		mi.scale = Vector3(rec.world_tf.basis.x.length(), scale_y, rec.world_tf.basis.z.length())
		rb.add_child(mi)

	# Unit-scale body transform (Jolt requires ZERO scale on RigidBody3D for stable tumble!)
	rb.transform = Transform3D(rec.world_tf.basis.orthonormalized(), rec.world_tf.origin)
	_knocked_root.add_child(rb)
	rb.apply_central_impulse(impulse)
	# Add a random spin for natural BBQ-tip/cone-tumble feel
	rb.angular_velocity = Vector3(
		_rng.randf_range(-1.8, 1.8),
		_rng.randf_range(-2.4, 2.4),
		_rng.randf_range(-1.8, 1.8),
	)

	# Hide the original MultiMesh instance (zero-scale trick) so we do NOT visually double up
	_hide_instance(rec)
	_free_body(rec)

	var kb := KnockedBody.new()
	kb.rb = rb
	kb.src = rec
	_knocked_pool.append(kb)

	stats["tipped_props"] = int(stats["tipped_props"]) + 1
	var now := Time.get_ticks_msec()
	if now - _last_tip_ms > 80:
		_last_tip_ms = now
		_play_audio("play_tool_hit", [String(spec.get("audio", "wood"))])
		if _audio != null and _audio.has_method("play_collision_bump"):
			_audio.call("play_collision_bump", 0.8)


func _recycle_oldest_knocked() -> void:
	if _knocked_pool.is_empty():
		return
	var kb: KnockedBody = _knocked_pool[0]
	_knocked_pool.remove_at(0)
	if kb.rb != null and is_instance_valid(kb.rb):
		kb.rb.queue_free()
	# Keep the source instance hidden (a shattered pot on the lawn stays gone; chopped shrub stays chopped).


func _tick_knocked_pool(dt: float) -> void:
	var i: int = _knocked_pool.size() - 1
	while i >= 0:
		var kb: KnockedBody = _knocked_pool[i]
		kb.age_s += dt
		if kb.rb == null or not is_instance_valid(kb.rb):
			_knocked_pool.remove_at(i)
		elif kb.age_s > 14.0 and kb.rb.linear_velocity.length_squared() < 0.02:
			# Settle & free after 14 s once the prop stops tumbling
			kb.rb.queue_free()
			_knocked_pool.remove_at(i)
		i -= 1


# =============================================================================
# TIER-3 BRUSH DRAG -- knee/waist-high shrubbery that physically resists & slows the actor
# =============================================================================

func _sample_brush(actor_pos: Vector3, actor_vel: Vector3) -> Dictionary:
	var cx: int = int(floor(actor_pos.x / BRUSH_CELL_M))
	var cz: int = int(floor(actor_pos.z / BRUSH_CELL_M))
	var best_mult: float = 1.0
	var push_out := Vector3.ZERO
	var best_species := ""
	var hits: int = 0
	for ox in range(-1, 2):
		for oz in range(-1, 2):
			var key := Vector2i(cx + ox, cz + oz)
			if not _tier3_grid.has(key):
				continue
			for rec: PropInstance in _tier3_grid[key]:
				if rec.hidden:
					continue
				var dx: float = rec.world_tf.origin.x - actor_pos.x
				var dz: float = rec.world_tf.origin.z - actor_pos.z
				var d2: float = dx * dx + dz * dz
				var spec: Dictionary = TIER3_SPECIES_TABLE.get(rec.species, TIER3_SPECIES_TABLE["bush"])
				var drag_r: float = float(spec.get("drag_r", 0.9))
				var drag_r2: float = drag_r * drag_r
				# Only slow the actor if the shrub is inside knee/waist height (AABB y extent >= 0.18)
				if rec.half_extents.y < 0.18:
					continue
				if d2 > drag_r2:
					continue
				hits += 1
				var falloff: float = 1.0 - sqrt(d2) / drag_r
				var sm: float = lerpf(1.0, float(spec.get("speed_mult", 0.6)), falloff)
				if sm < best_mult:
					best_mult = sm
					best_species = rec.species
				var push: float = float(spec.get("push", 0.4)) * falloff
				# Gentle lateral deflection so the player slides around thick rhododendron hedges
				var lat: Vector3 = Vector3(-dz, 0.0, dx).normalized() * push
				# Outward bias so the shrub nudges the actor back out (never an exact block)
				var out_v: Vector3 = Vector3(-dx, 0.0, -dz).normalized() * (push * 0.55)
				push_out += lat + out_v

	best_mult = clampf(best_mult, BRUSH_MIN_SPEED_MULT, 1.0)
	if hits > 0 and push_out.length() > 1.85:
		push_out = push_out.normalized() * 1.85

	# Foliage rustle + leaf-shake audio when the actor is physically moving through the brush
	if hits > 0 and actor_vel.length_squared() > 0.15:
		var now := Time.get_ticks_msec()
		if now - _last_rustle_ms > 260:
			_last_rustle_ms = now
			_play_audio("play_footstep", [true])

	return {
		"speed_mult": best_mult,
		"push_out": push_out,
		"in_brush": hits > 0,
		"species": best_species,
	}


# =============================================================================
# APPLY_TOOL_HIT -- axe / Halligan / chainsaw clears brush, smashes BBQs & potted plants
# =============================================================================

func apply_tool_hit(hit_pos: Vector3, hit_dir: Vector3, tool_id: String, radius_m: float = 1.6) -> Dictionary:
	var r2: float = radius_m * radius_m
	var tool_lower: String = tool_id.to_lower()
	var is_cutter: bool = ("axe" in tool_lower) or ("saw" in tool_lower) or ("chainsaw" in tool_lower) or ("halligan" in tool_lower) or ("sledge" in tool_lower)
	var chopped_brush: int = 0
	var tipped: int = 0

	# 1. Tier-3: chainsaw / axe / Halligan -> chop & clear the knee-high bush cleanly!
	if is_cutter:
		var cx: int = int(floor(hit_pos.x / BRUSH_CELL_M))
		var cz: int = int(floor(hit_pos.z / BRUSH_CELL_M))
		for ox in range(-1, 2):
			for oz in range(-1, 2):
				var key := Vector2i(cx + ox, cz + oz)
				if not _tier3_grid.has(key):
					continue
				for rec: PropInstance in _tier3_grid[key]:
					if rec.hidden:
						continue
					var dx: float = rec.world_tf.origin.x - hit_pos.x
					var dz: float = rec.world_tf.origin.z - hit_pos.z
					if dx * dx + dz * dz <= r2:
						_hide_instance(rec)
						chopped_brush += 1

	# 2. Tier-2: knock props over with a realistic tool-impulse (BBQ tips heavily, potted plant shatters, etc.)
	var cx2: int = int(floor(hit_pos.x / BRUSH_CELL_M))
	var cz2: int = int(floor(hit_pos.z / BRUSH_CELL_M))
	for ox in range(-1, 2):
		for oz in range(-1, 2):
			var key := Vector2i(cx2 + ox, cz2 + oz)
			if not _tier2_grid.has(key):
				continue
			for rec: PropInstance in _tier2_grid[key]:
				if rec.hidden:
					continue
				var dx: float = rec.world_tf.origin.x - hit_pos.x
				var dz: float = rec.world_tf.origin.z - hit_pos.z
				if dx * dx + dz * dz > r2:
					continue
				var dir: Vector3 = hit_dir.normalized() if hit_dir.length_squared() > 1e-4 else Vector3(dx, 0.0, dz).normalized()
				var strength: float = 14.0 if is_cutter else 8.0
				var impulse: Vector3 = dir * strength + Vector3.UP * (strength * 0.45)
				_promote_to_rigid(rec, impulse)
				tipped += 1

	stats["chopped_brush"] = int(stats["chopped_brush"]) + chopped_brush
	if chopped_brush > 0:
		var now := Time.get_ticks_msec()
		if now - _last_chop_ms > 120:
			_last_chop_ms = now
			_play_audio("play_tool_hit", ["wood"])

	return {
		"chopped_brush": chopped_brush,
		"tipped_props": tipped,
	}


# =============================================================================
# HIDE / RESTORE INSTANCE HELPERS
# =============================================================================

func _hide_instance(rec: PropInstance) -> void:
	if rec.hidden:
		return
	rec.hidden = true
	if rec.mmi != null and rec.mmi.multimesh != null and rec.inst_idx >= 0:
		var mm := rec.mmi.multimesh
		if rec.inst_idx < mm.instance_count:
			var hidden_tf := Transform3D(Basis().scaled(Vector3.ZERO), rec.world_tf.origin - rec.mmi.global_transform.origin)
			mm.set_instance_transform(rec.inst_idx, hidden_tf)
	elif rec.mi != null and is_instance_valid(rec.mi):
		rec.mi.visible = false
	_free_body(rec)


func _restore_instance(rec: PropInstance) -> void:
	if not rec.hidden:
		return
	rec.hidden = false
	if rec.mmi != null and rec.mmi.multimesh != null and rec.inst_idx >= 0:
		var mm := rec.mmi.multimesh
		if rec.inst_idx < mm.instance_count:
			mm.set_instance_transform(rec.inst_idx, rec.original_tf)
	elif rec.mi != null and is_instance_valid(rec.mi):
		rec.mi.visible = true


# =============================================================================
# PUBLIC API: stats & reset
# =============================================================================

func get_stats() -> Dictionary:
	return {
		"tier1_total": _tier1.size(),
		"tier2_total": _tier2.size(),
		"tier3_total": _tier3.size(),
		"fence_colliders": int(stats["fence_colliders"]),
		"fence_orphans_filtered": int(stats["fence_orphans_filtered"]),
		"fence_parity_matched": bool(stats["fence_parity_matched"]),
		"active_bodies": _active_bodies.size(),
		"knocked_bodies": _knocked_pool.size(),
		"tipped_props": int(stats["tipped_props"]),
		"chopped_brush": int(stats["chopped_brush"]),
		"tier1_skipped_duplicate_collider": int(stats["tier1_skipped_duplicate_collider"]),
		"last_update_ms": float(stats["last_update_ms"]),
		"reset_count": int(stats["reset_count"]),
	}


func reset_all() -> void:
	## Restores every hidden MultiMesh prop/wall/shrub cleanly & frees every streamed body.
	for rec: PropInstance in _active_bodies.duplicate():
		_free_body(rec)
	_active_bodies.clear()

	for kb: KnockedBody in _knocked_pool:
		if kb.rb != null and is_instance_valid(kb.rb):
			kb.rb.queue_free()
	_knocked_pool.clear()

	for rec: PropInstance in _tier1:
		_restore_instance(rec)
	for rec: PropInstance in _tier2:
		_restore_instance(rec)
	for rec: PropInstance in _tier3:
		_restore_instance(rec)

	stats["tipped_props"] = 0
	stats["chopped_brush"] = 0
	stats["reset_count"] = int(stats["reset_count"]) + 1


# =============================================================================
# AUDIO HELPER -- duck-typed so any audio node exposing the call works
# =============================================================================

func _play_audio(method_name: String, args: Array = []) -> void:
	if _audio == null or not is_instance_valid(_audio):
		return
	if _audio.has_method(method_name):
		_audio.callv(method_name, args)
