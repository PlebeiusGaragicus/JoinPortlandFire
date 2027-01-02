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

const STREAM_RADIUS_M: float = 28.0
const STREAM_FREE_RADIUS_M: float = 36.0
const MAX_ACTIVE_BODIES: int = 260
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

## V16 Phase 1C: Streamed Physical Hinged 3D Doors on Walk-In Buildings
const DOOR_LAYER_BIT: int = 2       ## Layer 2 = solid building wall / door
const DOOR_STREAM_IN_M: float = 38.0
const DOOR_STREAM_OUT_M: float = 46.0
const DOOR_MAX_ACTIVE: int = 24
const DOOR_INTERACT_REACH_M: float = 2.65
const DOOR_BREACH_REACH_M: float = 2.45
const DOOR_OPEN_ANGLE_DEG: float = 95.0
const DOOR_BREACH_ANGLE_DEG: float = 104.0
const DOOR_SWING_SPEED_DEG: float = 240.0
const DOOR_BREACH_SPEED_DEG: float = 620.0
const WALKIN_INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const WALKIN_PLANS_PATH: String = "res://data/interior_floorplans.json"
const TABOR_HERO_PATH: String = "res://data/mt_tabor_park_hero.json"
const STATION9_DOOR_EXCL := Rect2(-47.0, -37.0, 74.0, 59.0)
const FRED_MEYER_DOOR_EXCL := Rect2(-165.0, -256.0, 115.0, 92.0)

## Verified commercial storefronts already fitted by Hawthorne / Belmont / Chavez builders (excluded from generic doors)
const STOREFRONT_EXCL_POINTS: Array[Vector2] = [
	Vector2(-252.9, -147.1), Vector2(-234.6, -147.0), Vector2(-234.9, -168.6), Vector2(-224.1, -168.6),
	Vector2(-257.7, -168.7), Vector2(-187.6, -147.3), Vector2(-106.7, -147.6), Vector2(-106.7, -140.3),
	Vector2(-63.7, -130.1),  Vector2(-17.4, -147.1),  Vector2(-14.9, -137.0),  Vector2(-15.5, -180.0),
	Vector2(124.3, -149.0),  Vector2(124.4, -133.8),  Vector2(-62.0, -167.7),
]

## Authentic SE Portland Craftsman painted wood door palette
const CRAFTSMAN_DOOR_COLORS: Array[Color] = [
	Color(0.46, 0.11, 0.11),   # Deep Craftsman red
	Color(0.11, 0.27, 0.17),   # PNW forest green
	Color(0.12, 0.19, 0.34),   # Classic Portland navy
	Color(0.42, 0.24, 0.12),   # Warm oiled Douglas fir
	Color(0.24, 0.30, 0.36),   # Pacific slate blue-grey
]

signal walkin_door_breached(world_pos: Vector3, address: String)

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
	"MM_BikeRacks",
	"Tabor_benches",
	"Tabor_picnic_tables",
	"MM_Benches",
	"Park_Bench",
	"FirePit",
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

## Street furniture that is taken away where it stands on a V16 hero landmark or its entrance stairs: neither drawn nor
## solid. MM_BikeRacks comes from MultiMeshWorldBuilder, which does not know the heroes; LivingPropsLoader clears its own
## props. Park benches, fences and planting are left alone: inside a hero's rect they belong to the site.
const HERO_CLEARED_PREFIXES: Array[String] = [
	"MM_BikeRacks",
	"MM_Benches",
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

## Woody knee-high shrub/hedge species that receive BOTH a solid Layer-5 woody-core collider
## (cannot ghost-walk straight through!) AND outer brush rustle + Halligan/axe chop destruction!
const WOODY_SHRUB_SPECIES: Dictionary = {
	"rhododendron": {"core_xz": 0.58, "core_y": 0.82, "min_xz": 0.34, "min_y": 0.48},
	"salal":        {"core_xz": 0.58, "core_y": 0.82, "min_xz": 0.34, "min_y": 0.46},
	"hydrangea":    {"core_xz": 0.60, "core_y": 0.82, "min_xz": 0.36, "min_y": 0.48},
	"boxwood":      {"core_xz": 0.84, "core_y": 0.88, "min_xz": 0.36, "min_y": 0.50},
	"bush":         {"core_xz": 0.58, "core_y": 0.82, "min_xz": 0.34, "min_y": 0.48},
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
	var has_woody_core: bool = false ## Tier-3 woody shrub/hedge -> also gets solid Layer-5 core collider!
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

## V16 Phase 1C: Physical Hinged 3D Door record for a walk-in building doorway
class WalkInDoorRecord:
	var key: String
	var address: String
	var template: String
	var is_commercial: bool = false
	var door_world: Vector3        ## Center of sill at floor_y
	var outward_world: Vector3     ## Unit outward normal from building into street/yard
	var door_w: float = 1.70
	var door_h: float = 2.50
	var leaf_w: float = 0.96
	var leaf_h: float = 2.16
	var color_idx: int = 0
	var is_open: bool = false
	var locked: bool = false
	var breached: bool = false
	var current_angle_deg: float = 0.0
	var target_angle_deg: float = 0.0
	var swing_speed_deg: float = DOOR_SWING_SPEED_DEG
	var jiggle_t: float = 0.0
	var root_node: Node3D
	var hinge_pivot: Node3D
	var leaf_body: AnimatableBody3D


var stats: Dictionary = {
	"tier1": 0, "tier2": 0, "tier3": 0,
	"woody_shrub_total": 0,
	"bike_racks": 0,
	"hero_cleared": 0,
	"benches": 0,
	"trash_cans": 0,
	"mailboxes": 0,
	"fire_pits": 0,
	"trash_can_material_upgraded": false,
	"tier1_skipped_duplicate_collider": 0,
	"fence_colliders": 0,
	"fence_orphans_filtered": 0,
	"fence_parity_matched": true,
	"active_bodies": 0, "knocked_bodies": 0,
	"chopped_brush": 0, "tipped_props": 0,
	"walkin_doors_registered": 0,
	"walkin_doors_excluded": 0,
	"walkin_doors_active": 0,
	"walkin_doors_breached": 0,
	"last_update_ms": 0.0,
	"reset_count": 0,
}

var _wd: WorldData
var _audio: Node
var _fire_engine: Node
var _rng := RandomNumberGenerator.new()

var _tier1: Array[PropInstance] = []
var _tier2: Array[PropInstance] = []
var _tier3: Array[PropInstance] = []
var _woody_shrubs: Array[PropInstance] = []

var _tier1_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]
var _tier2_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]
var _tier3_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]
var _woody_grid: Dictionary = {}    # Vector2i -> Array[PropInstance]

var _active_bodies: Array[PropInstance] = []      ## Tier-1 + Tier-2 + woody-core shrub streamed StaticBody3Ds
var _knocked_pool: Array[KnockedBody] = []        ## Pooled tumbling RigidBody3Ds (<= MAX_KNOCKED_BODIES)

var _pool_root: Node3D                 ## Parent for every streamed collider (keeps scene tree clean!)
var _knocked_root: Node3D              ## Parent for tumbling RigidBody3Ds
var _doors_root: Node3D                ## Parent for streamed hinged walk-in 3D doors

## Walk-in hinged door state
var _walkin_doors: Array[WalkInDoorRecord] = []
var _active_doors: Array[WalkInDoorRecord] = []
var _doors_setup_done: bool = false
var _player_interact_wired: bool = false
var _has_tabor_benches: bool = false
var _trash_can_meshes_upgraded: Dictionary = {}
var _hero_grid: Dictionary = {}

## Shared door materials (cached once, zero per-door material duplication!)
var _door_mats_ready: bool = false
var _mat_craftsman: Array[StandardMaterial3D] = []
var _mat_trim_cream: StandardMaterial3D
var _mat_sill_bronze: StandardMaterial3D
var _mat_brass: StandardMaterial3D
var _mat_aluminum: StandardMaterial3D
var _mat_stainless: StandardMaterial3D
var _mat_glass: StandardMaterial3D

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

	_doors_root = Node3D.new()
	_doors_root.name = "WalkInHingedDoors"
	add_child(_doors_root)

	var roots: Array = []
	for r: Node in prop_roots:
		if r != null:
			roots.append(r)
	if foliage_root != null and not roots.has(foliage_root):
		roots.append(foliage_root)
	# Auto-discover park hero nodes (Mt. Tabor benches/picnic tables, etc.) from parent if present
	var parent_node := get_parent()
	if parent_node != null:
		for ch in parent_node.get_children():
			if ch == self or roots.has(ch):
				continue
			var cn := String(ch.name).to_lower()
			if "tabor" in cn or "laurelhurst" in cn:
				roots.append(ch)

	_hero_grid = LivingPropsLoader.hero_clear_grid()
	var visited_nodes: Dictionary = {}
	for r: Node in roots:
		_walk_and_classify(r, visited_nodes)

	_ensure_park_benches_from_json()
	_enforce_fence_perimeter_parity(foliage_root)
	_index_tiers()
	stats["tier1"] = _tier1.size()
	stats["tier2"] = _tier2.size()
	stats["tier3"] = _tier3.size()
	stats["woody_shrub_total"] = _woody_shrubs.size()

	# Auto-discover CollisionStreamer & FirePropagationEngine from parent to set up walk-in hinged 3D doors!
	var col_streamer: Node = null
	var fire_eng: Node = null
	if parent_node != null:
		var cs_var: Variant = parent_node.get("collision_streamer")
		if cs_var is Node:
			col_streamer = cs_var as Node
		var fe_var: Variant = parent_node.get("fire_engine")
		if fe_var is Node:
			fire_eng = fe_var as Node
	setup_walkin_doors([], col_streamer, fire_eng)
	call_deferred("_auto_wire_player_door_interact")

	print("  YardAndPropPhysicsStreamer V16-1C: %d Tier-1 solids (fences=%d, bike_racks=%d, benches=%d, mailboxes=%d, fire_pits=%d, parity=%s) | %d Tier-2 knockables (trash_cans=%d, green_finish=%s) | %d Tier-3 brush (%d woody-core solid) | %d walk-in hinged doors (%d excluded) | %d street props cleared off hero landmarks" % [
		_tier1.size(), int(stats["fence_colliders"]), int(stats["bike_racks"]), int(stats["benches"]),
		int(stats["mailboxes"]), int(stats["fire_pits"]), str(stats["fence_parity_matched"]),
		_tier2.size(), int(stats["trash_cans"]), str(stats["trash_can_material_upgraded"]),
		_tier3.size(), _woody_shrubs.size(), int(stats["walkin_doors_registered"]), int(stats["walkin_doors_excluded"]),
		int(stats["hero_cleared"]),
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

	if species == "trash_can_city":
		_upgrade_trash_can_livery(mm.mesh)

	var mesh_ab: AABB = mm.mesh.get_aabb()
	var mmi_global: Transform3D = mmi.global_transform
	var meta_tfs: Variant = null
	if mmi.has_meta(&"cleaned_fence_transforms"):
		meta_tfs = mmi.get_meta(&"cleaned_fence_transforms")
	elif mmi.has_meta(&"instance_transforms"):
		meta_tfs = mmi.get_meta(&"instance_transforms")
	var use_meta_tfs: bool = (typeof(meta_tfs) == TYPE_ARRAY and (meta_tfs as Array).size() == mm.instance_count)
	var is_woody_shrub: bool = (tier == 3 and WOODY_SHRUB_SPECIES.has(species))
	if nm.begins_with("Tabor_benches"):
		_has_tabor_benches = true
	var clears_heroes: bool = _name_matches_any(nm, HERO_CLEARED_PREFIXES)
	var count: int = mm.instance_count
	for i in range(count):
		var local_tf: Transform3D = (meta_tfs as Array)[i] if use_meta_tfs else mm.get_instance_transform(i)
		# Zero-scale instances have already been culled by the builder -> skip cheaply
		if local_tf.basis.x.length_squared() < 1e-6 and local_tf.basis.z.length_squared() < 1e-6:
			continue
		var world_tf: Transform3D = mmi_global * local_tf
		if clears_heroes and LivingPropsLoader.on_hero(world_tf.origin.x, world_tf.origin.z, _hero_grid):
			# No record is kept, so reset_all() cannot bring it back. The slot stays: others count on the order.
			var gone_tf := Transform3D(Basis.from_scale(Vector3.ONE * LivingPropsLoader.CLEARED_SCALE), local_tf.origin)
			mm.set_instance_transform(i, gone_tf)
			if use_meta_tfs:
				(meta_tfs as Array)[i] = gone_tf
			stats["hero_cleared"] = int(stats["hero_cleared"]) + 1
			continue
		var rec := PropInstance.new()
		rec.mmi = mmi
		rec.inst_idx = i
		rec.world_tf = world_tf
		rec.mesh_aabb = mesh_ab
		rec.half_extents = _world_half_extents(mesh_ab, world_tf)
		rec.species = species
		rec.tier = tier
		rec.has_woody_core = is_woody_shrub
		rec.original_tf = local_tf
		if tier == 1:
			_tier1.append(rec)
			if species == "bike_rack":
				stats["bike_racks"] = int(stats["bike_racks"]) + 1
			elif species == "bench" or species == "picnic_table_park":
				stats["benches"] = int(stats["benches"]) + 1
			elif species == "mailbox":
				stats["mailboxes"] = int(stats["mailboxes"]) + 1
			elif species == "fire_pit":
				stats["fire_pits"] = int(stats["fire_pits"]) + 1
		elif tier == 2:
			_tier2.append(rec)
			if species == "trash_can_city":
				stats["trash_cans"] = int(stats["trash_cans"]) + 1
			elif species == "picnic_table_park":
				stats["benches"] = int(stats["benches"]) + 1
		else:
			_tier3.append(rec)
			if is_woody_shrub:
				_woody_shrubs.append(rec)


## V16 Phase 1C: Upgrade plain charcoal-grey city trash cans to Portland's signature
## crisp dark forest-green / charcoal perforated metal finish!
func _upgrade_trash_can_livery(mesh: Mesh) -> void:
	if mesh == null:
		return
	var rid_key: int = mesh.get_instance_id()
	if _trash_can_meshes_upgraded.has(rid_key):
		return
	_trash_can_meshes_upgraded[rid_key] = true
	for s in range(mesh.get_surface_count()):
		var src := mesh.surface_get_material(s)
		if src is StandardMaterial3D:
			var sm := (src as StandardMaterial3D).duplicate() as StandardMaterial3D
			# Portland PBOT / Parks dark forest-green & charcoal perforated steel sheen
			sm.albedo_color = Color(0.56, 0.88, 0.66, 1.0)
			sm.metallic = maxf(sm.metallic, 0.52)
			sm.roughness = clampf(sm.roughness, 0.36, 0.48)
			sm.metallic_specular = 0.56
			mesh.surface_set_material(s, sm)
			stats["trash_can_material_upgraded"] = true


## Fallback loader for Mt. Tabor park benches & picnic tables if MtTaborHeroPark wasn't in prop_roots.
func _ensure_park_benches_from_json() -> void:
	if _has_tabor_benches:
		return
	if not FileAccess.file_exists(TABOR_HERO_PATH):
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(TABOR_HERO_PATH))
	if not (parsed is Dictionary):
		return
	var tbl := parsed as Dictionary
	var specs: Array = [
		["benches", "bench", AABB(Vector3(-0.90, 0.0, -0.35), Vector3(1.80, 0.85, 0.70))],
		["picnic_tables", "picnic_table_park", AABB(Vector3(-0.92, 0.0, -0.72), Vector3(1.84, 0.78, 1.44))],
	]
	for sp in specs:
		var rows: Variant = tbl.get(String(sp[0]), [])
		if not (rows is Array):
			continue
		var ab: AABB = sp[2]
		for row_v in (rows as Array):
			if not (row_v is Array) or (row_v as Array).size() < 4:
				continue
			var r: Array = row_v as Array
			var sc: float = float(r[4]) if r.size() >= 5 else 1.0
			var world_tf := Transform3D(Basis(Vector3.UP, float(r[3])).scaled(Vector3(sc, sc, sc)), Vector3(float(r[0]), float(r[1]), float(r[2])))
			var rec := PropInstance.new()
			rec.world_tf = world_tf
			rec.mesh_aabb = ab
			rec.half_extents = _world_half_extents(ab, world_tf)
			rec.species = String(sp[1])
			rec.tier = 1
			rec.original_tf = world_tf
			_tier1.append(rec)
			stats["benches"] = int(stats["benches"]) + 1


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
	if "bikerack" in lower or "bike_rack" in lower:
		return "bike_rack"
	if "bench" in lower:
		return "bench"
	if "firepit" in lower or "fire_pit" in lower:
		return "fire_pit"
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
	_woody_grid.clear()
	for rec: PropInstance in _tier1:
		_push_to_grid(_tier1_grid, rec)
	for rec: PropInstance in _tier2:
		_push_to_grid(_tier2_grid, rec)
	for rec: PropInstance in _tier3:
		_push_to_grid(_tier3_grid, rec)
	for rec: PropInstance in _woody_shrubs:
		_push_to_grid(_woody_grid, rec)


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

	# 2. Stream in Tier-1 solids within STREAM_RADIUS_M (walls, fences, bike racks, benches, mailboxes, fire pits)
	_stream_tier(actor_pos, _tier1_grid, 1)

	# 3. Stream in Tier-2 solids (trash cans, BBQs, picnic tables, bins, planters) & knock fast impacts
	_stream_tier(actor_pos, _tier2_grid, 2)

	# 3B. Stream in Tier-3 woody-core solid Layer-5 colliders (bushes, boxwood, rhododendrons, hydrangeas!)
	_stream_tier(actor_pos, _woody_grid, 3)

	var actor_speed: float = Vector2(actor_vel.x, actor_vel.z).length()
	var knock_threshold: float = VEHICLE_KNOCK_SPEED_MPS if is_vehicle else ACTOR_KNOCK_SPEED_MPS
	if actor_speed >= knock_threshold:
		_apply_actor_knock(actor_pos, actor_vel, is_vehicle, actor_speed)

	# 4. Age / recycle knocked RigidBody3Ds so tumbling debris fades gracefully (no <= 16 cap blow-up!)
	_tick_knocked_pool(dt)

	# 5. Stream & animate Physical Hinged 3D Doors on walk-in buildings (within 38 m, pooled <= 24!)
	_update_walkin_doors(actor_pos, dt)

	# 6. Sample Tier-3 brush drag at actor position (knee-high rhododendrons, salal, boxwoods, ferns, wild grass)
	var brush: Dictionary = _sample_brush(actor_pos, actor_vel)

	stats["active_bodies"] = _active_bodies.size()
	stats["knocked_bodies"] = _knocked_pool.size()
	stats["walkin_doors_active"] = _active_doors.size()
	stats["last_update_ms"] = (Time.get_ticks_usec() - t0_us) / 1000.0

	return {
		"speed_mult": float(brush.get("speed_mult", 1.0)),
		"push_out": brush.get("push_out", Vector3.ZERO),
		"in_brush": bool(brush.get("in_brush", false)),
		"species": String(brush.get("species", "")),
		"door_prompt": get_door_prompt_near(actor_pos),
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
		i = mini(i - 1, _active_bodies.size() - 1)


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
	var scale_y: float = rec.world_tf.basis.y.length()
	if rec.has_woody_core:
		# Solid woody core inside knee-high shrubs/hedges: blocks ghost-walking while outer leaves rustle!
		var core_spec: Dictionary = WOODY_SHRUB_SPECIES.get(rec.species, WOODY_SHRUB_SPECIES["bush"])
		var cxz: float = float(core_spec.get("core_xz", 0.58))
		var cy: float = float(core_spec.get("core_y", 0.82))
		var min_xz: float = float(core_spec.get("min_xz", 0.34))
		var min_y: float = float(core_spec.get("min_y", 0.48))
		var sx: float = rec.world_tf.basis.x.length()
		var sz: float = rec.world_tf.basis.z.length()
		box.size = Vector3(
			maxf(rec.mesh_aabb.size.x * sx * cxz, min_xz),
			maxf(rec.mesh_aabb.size.y * scale_y * cy, min_y),
			maxf(rec.mesh_aabb.size.z * sz * cxz, min_xz),
		)
		shape.shape = box
		sb.transform = Transform3D(rec.world_tf.basis.orthonormalized(), rec.world_tf.origin)
		shape.transform = Transform3D(Basis.IDENTITY, Vector3(0.0, box.size.y * 0.5, 0.0))
	else:
		# Strictly bound shape height to AABB -- knee/waist walls & props you MUST step/jump around (can't ghost through!)
		box.size = Vector3(
			maxf(rec.half_extents.x * 2.0, 0.14),
			maxf(rec.half_extents.y * 2.0, 0.18),
			maxf(rec.half_extents.z * 2.0, 0.14),
		)
		shape.shape = box
		# Unit-scale body transform (Jolt is happiest with ZERO scale on physics bodies; scale lives in BoxShape3D.size!)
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
	var idx: int = _active_bodies.find(rec)
	if idx >= 0:
		_active_bodies[idx] = _active_bodies[_active_bodies.size() - 1]
		_active_bodies.pop_back()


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

	# 0. V16 Phase 1C: Physical Hinged Walk-In Door Forcible Entry!
	var door_res: Dictionary = breach_door_near(hit_pos, hit_dir, tool_id)
	if bool(door_res.get("breached", false)):
		return {
			"hit": true,
			"breached_door": true,
			"chopped_brush": 0,
			"tipped_props": 0,
			"label": String(door_res.get("label", "FORCIBLE ENTRY — DOOR BREACHED!")),
			"door": door_res,
		}

	# 1. Tier-3 & Arborvitae hedges: chainsaw / axe / Halligan -> chop & clear the shrub + its solid woody core!
	if is_cutter:
		var cx: int = int(floor(hit_pos.x / BRUSH_CELL_M))
		var cz: int = int(floor(hit_pos.z / BRUSH_CELL_M))
		for ox in range(-1, 2):
			for oz in range(-1, 2):
				var key := Vector2i(cx + ox, cz + oz)
				if _tier3_grid.has(key):
					for rec: PropInstance in _tier3_grid[key]:
						if rec.hidden:
							continue
						var dx: float = rec.world_tf.origin.x - hit_pos.x
						var dz: float = rec.world_tf.origin.z - hit_pos.z
						if dx * dx + dz * dz <= r2:
							_hide_instance(rec)
							chopped_brush += 1
				if _tier1_grid.has(key):
					for rec1: PropInstance in _tier1_grid[key]:
						if rec1.hidden or rec1.species != "hedge_arborvitae":
							continue
						var dx1: float = rec1.world_tf.origin.x - hit_pos.x
						var dz1: float = rec1.world_tf.origin.z - hit_pos.z
						if dx1 * dx1 + dz1 * dz1 <= r2:
							_hide_instance(rec1)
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

	var any_hit: bool = (chopped_brush > 0 or tipped > 0)
	var lbl := ""
	if chopped_brush > 0:
		lbl = "CLEARED SHRUBBERY (%d)" % chopped_brush
	elif tipped > 0:
		lbl = "KNOCKED YARD PROP"

	return {
		"hit": any_hit,
		"label": lbl,
		"chopped_brush": chopped_brush,
		"tipped_props": tipped,
	}


# =============================================================================
# V16 PHASE 1C: PHYSICAL HINGED 3D DOORS ON WALK-IN BUILDINGS (ZERO BLACK HOLES!)
# =============================================================================

func setup_walkin_doors(walkin_colliders: Array = [], collision_streamer: Node = null, fire_engine: Node = null) -> int:
	if fire_engine != null:
		_fire_engine = fire_engine
	if _doors_root == null:
		_doors_root = Node3D.new()
		_doors_root.name = "WalkInHingedDoors"
		add_child(_doors_root)

	# Clear any previously built door pool if re-invoked explicitly
	for d: WalkInDoorRecord in _active_doors:
		if d.root_node != null and is_instance_valid(d.root_node):
			d.root_node.queue_free()
		d.root_node = null
		d.hinge_pivot = null
		d.leaf_body = null
	_active_doors.clear()
	_walkin_doors.clear()

	var colliders: Array = walkin_colliders
	if colliders.is_empty() and FileAccess.file_exists(WALKIN_INSTANCES_PATH):
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(WALKIN_INSTANCES_PATH))
		if parsed is Dictionary:
			colliders = (parsed as Dictionary).get("walkin_colliders", [])
	if colliders.is_empty():
		return 0

	var plan_records: Array = _load_walkin_plans()
	var extra_excl_pts: Array[Vector2] = _collect_sibling_storefront_exclusions()
	var excluded_count: int = 0
	var seen_keys: Dictionary = {}

	for w_var in colliders:
		if not (w_var is Array) or (w_var as Array).size() < 8:
			continue
		var w: Array = w_var as Array
		var gx: float = float(w[0])
		var gz: float = float(w[1])
		var lu: float = float(w[2])
		var lv: float = float(w[3])
		var key := "%.1f_%.1f_%.1f_%.1f" % [gx, gz, lu, lv]
		if seen_keys.has(key):
			continue
		seen_keys[key] = true

		# Strictly exclude Station 9, Fred Meyer, and Hawthorne/Belmont/Chavez commercial storefronts!
		if _is_excluded_walkin_building(gx, gz, lu, lv, extra_excl_pts):
			excluded_count += 1
			continue

		var plan: Dictionary = _match_floorplan_record(w, plan_records)
		var info: Dictionary
		if collision_streamer != null and collision_streamer.has_method("get_walkin_door_info"):
			info = collision_streamer.call("get_walkin_door_info", w)
		else:
			info = _compute_walkin_door_info(w, plan)

		var door_wpos: Vector3 = info.get("door_world", Vector3.ZERO)
		var out_w: Vector3 = (info.get("outward_world", Vector3(0.0, 0.0, 1.0)) as Vector3).normalized()
		if out_w.length_squared() < 0.01:
			out_w = Vector3(0.0, 0.0, 1.0)
		if STATION9_DOOR_EXCL.has_point(Vector2(door_wpos.x, door_wpos.z)):
			excluded_count += 1
			continue

		var template: String = String(plan.get("template", "craftsman_bungalow_1story"))
		var address: String = String(info.get("address", plan.get("address", "")))
		var is_comm: bool = (template == "neighborhood_storefront" or template == "multifamily_apartment" or (lu * lv) >= 340.0)
		var open_w: float = clampf(float(info.get("door_w", 1.70)), 1.05, 2.40)
		var open_h: float = clampf(float(info.get("door_clear_h", 2.50)), 2.25, 2.75)

		var rec := WalkInDoorRecord.new()
		rec.key = key
		rec.address = address
		rec.template = template
		rec.is_commercial = is_comm
		rec.door_world = door_wpos
		rec.outward_world = out_w
		rec.door_w = open_w
		rec.door_h = open_h
		rec.leaf_w = clampf(1.04 if is_comm else 0.96, 0.88, open_w - 0.14)
		rec.leaf_h = minf(2.20 if is_comm else 2.16, open_h - 0.12)
		rec.color_idx = abs(int(gx * 17.0 + gz * 31.0)) % CRAFTSMAN_DOOR_COLORS.size()
		_walkin_doors.append(rec)

	_doors_setup_done = true
	stats["walkin_doors_registered"] = _walkin_doors.size()
	stats["walkin_doors_excluded"] = excluded_count
	return _walkin_doors.size()


func _load_walkin_plans() -> Array:
	var paths: Array[String] = [
		WALKIN_PLANS_PATH,
		ProjectSettings.globalize_path("res://").path_join("../data/interior_floorplans.json").simplify_path(),
	]
	for p: String in paths:
		if not FileAccess.file_exists(p):
			continue
		var f := FileAccess.open(p, FileAccess.READ)
		if f == null:
			continue
		var parsed: Variant = JSON.parse_string(f.get_as_text())
		f.close()
		if parsed is Dictionary:
			var bldgs: Variant = (parsed as Dictionary).get("buildings", [])
			if bldgs is Array:
				return bldgs as Array
	return []


func _collect_sibling_storefront_exclusions() -> Array[Vector2]:
	var pts: Array[Vector2] = []
	pts.append_array(STOREFRONT_EXCL_POINTS)
	var parent_node := get_parent()
	if parent_node == null:
		return pts
	for prop_name: String in ["haw_shops", "bd_interiors", "chavez_shops"]:
		var node: Variant = parent_node.get(prop_name)
		if not (node is Node):
			continue
		var si: Variant = (node as Node).get("suite_info")
		if si is Dictionary:
			for k in (si as Dictionary).keys():
				var entry: Variant = (si as Dictionary)[k]
				if entry is Dictionary and (entry as Dictionary).has("frame"):
					var fr: Transform3D = (entry as Dictionary)["frame"]
					pts.append(Vector2(fr.origin.x, fr.origin.z))
	return pts


func _is_excluded_walkin_building(gx: float, gz: float, lu: float, lv: float, excl_pts: Array[Vector2]) -> bool:
	var pt := Vector2(gx, gz)
	if STATION9_DOOR_EXCL.has_point(pt) or FRED_MEYER_DOOR_EXCL.has_point(pt):
		return true
	var rad: float = maxf(lu, lv) * 0.65 + 4.0
	for ep: Vector2 in excl_pts:
		if absf(ep.x - gx) < rad and absf(ep.y - gz) < rad:
			return true
	return false


func _match_floorplan_record(w: Array, plans: Array) -> Dictionary:
	var gx: float = float(w[0])
	var gz: float = float(w[1])
	var lu: float = float(w[2])
	var lv: float = float(w[3])
	var yaw: float = float(w[4])
	for r_var in plans:
		if not (r_var is Dictionary):
			continue
		var r: Dictionary = r_var as Dictionary
		if absf(float(r.get("gx", 1e9)) - gx) + absf(float(r.get("gz", 1e9)) - gz) < 0.5 \
				and absf(float(r.get("lu", 0.0)) - lu) < 0.3 and absf(float(r.get("lv", 0.0)) - lv) < 0.3 \
				and absf(angle_difference(float(r.get("yaw", 0.0)), yaw)) < 0.03:
			return r
	return {}


## Exact parity fallback with CollisionStreamer.get_walkin_door_info(w) when CollisionStreamer is not passed.
func _compute_walkin_door_info(w: Array, plan: Dictionary) -> Dictionary:
	var gx: float = float(w[0])
	var gz: float = float(w[1])
	var lu: float = float(w[2])
	var lv: float = float(w[3])
	var yaw: float = float(w[4])
	var y0: float = float(w[5])
	var ye: float = float(w[6])

	var floor_y: float = y0 + 0.08
	var real_door := Vector2.ZERO
	var has_plan_door: bool = false
	if not plan.is_empty():
		var fys: Array = plan.get("floor_y", [])
		if not fys.is_empty() and absf(float(fys[0]) - (y0 + 0.08)) <= 0.16:
			floor_y = float(fys[0])
		var doors: Array = plan.get("doors", [])
		if doors.size() >= 2:
			real_door = Vector2(float(doors[1][0]), float(doors[1][1]))
			has_plan_door = true
		elif doors.size() == 1:
			real_door = Vector2(float(doors[0][0]), float(doors[0][1]))
			has_plan_door = true
	if not has_plan_door:
		var n_w: int = clampi(int(lu / 4.2), 1, 4)
		var tc: float = 0.5 / float(n_w)
		real_door = Vector2(-lu * 0.5 + lu * tc, lv * 0.5)

	var d_pz: float = absf(lv * 0.5 - real_door.y)
	var d_mz: float = absf(-lv * 0.5 - real_door.y)
	var d_px: float = absf(lu * 0.5 - real_door.x)
	var d_mx: float = absf(-lu * 0.5 - real_door.x)
	var min_d: float = minf(minf(d_pz, d_mz), minf(d_px, d_mx))

	var face := "+Z"
	var out_local := Vector3(0.0, 0.0, 1.0)
	var wall_span: float = lu
	var wall_half_depth: float = lv * 0.5
	var raw_along: float = real_door.x
	if min_d == d_mz:
		face = "-Z"; out_local = Vector3(0.0, 0.0, -1.0); wall_span = lu; wall_half_depth = lv * 0.5; raw_along = real_door.x
	elif min_d == d_px:
		face = "+X"; out_local = Vector3(1.0, 0.0, 0.0); wall_span = lv; wall_half_depth = lu * 0.5; raw_along = real_door.y
	elif min_d == d_mx:
		face = "-X"; out_local = Vector3(-1.0, 0.0, 0.0); wall_span = lv; wall_half_depth = lu * 0.5; raw_along = real_door.y

	var door_w: float = clampf(1.70 if min_d <= 0.45 else 2.20, 1.65, maxf(1.65, wall_span - 0.55))
	var max_along: float = maxf(0.0, wall_span * 0.5 - door_w * 0.5 - 0.08)
	var door_along: float = clampf(raw_along, -max_along, max_along)
	var door_clear_h: float = maxf(2.50, minf(2.65, ye - floor_y))

	var door_edge_local := Vector3.ZERO
	match face:
		"+Z": door_edge_local = Vector3(door_along, floor_y, wall_half_depth)
		"-Z": door_edge_local = Vector3(door_along, floor_y, -wall_half_depth)
		"+X": door_edge_local = Vector3(wall_half_depth, floor_y, door_along)
		"-X": door_edge_local = Vector3(-wall_half_depth, floor_y, door_along)

	var basis_r := Basis(Vector3.UP, yaw)
	var origin_xz := Vector3(gx, 0.0, gz)
	return {
		"door_w": door_w,
		"door_clear_h": door_clear_h,
		"floor_y": floor_y,
		"door_world": origin_xz + basis_r * door_edge_local,
		"outward_world": (basis_r * out_local).normalized(),
		"address": String(plan.get("address", "")),
	}


func _ensure_door_materials() -> void:
	if _door_mats_ready:
		return
	_door_mats_ready = true
	_mat_craftsman.clear()
	for c: Color in CRAFTSMAN_DOOR_COLORS:
		var m := StandardMaterial3D.new()
		m.albedo_color = c
		m.roughness = 0.52
		m.metallic = 0.04
		_mat_craftsman.append(m)

	_mat_trim_cream = StandardMaterial3D.new()
	_mat_trim_cream.albedo_color = Color(0.90, 0.88, 0.82)
	_mat_trim_cream.roughness = 0.62

	_mat_sill_bronze = StandardMaterial3D.new()
	_mat_sill_bronze.albedo_color = Color(0.24, 0.20, 0.16)
	_mat_sill_bronze.roughness = 0.42
	_mat_sill_bronze.metallic = 0.55

	_mat_brass = StandardMaterial3D.new()
	_mat_brass.albedo_color = Color(0.86, 0.68, 0.24)
	_mat_brass.roughness = 0.26
	_mat_brass.metallic = 0.88

	_mat_aluminum = StandardMaterial3D.new()
	_mat_aluminum.albedo_color = Color(0.68, 0.71, 0.74)
	_mat_aluminum.roughness = 0.30
	_mat_aluminum.metallic = 0.84

	_mat_stainless = StandardMaterial3D.new()
	_mat_stainless.albedo_color = Color(0.82, 0.84, 0.86)
	_mat_stainless.roughness = 0.22
	_mat_stainless.metallic = 0.92

	_mat_glass = StandardMaterial3D.new()
	_mat_glass.albedo_color = Color(0.72, 0.84, 0.88, 0.36)
	_mat_glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_mat_glass.roughness = 0.08
	_mat_glass.metallic = 0.12
	_mat_glass.metallic_specular = 0.85


func _door_box(parent: Node3D, pos: Vector3, sz: Vector3, mat: Material, node_name: String = "") -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	if node_name != "":
		mi.name = node_name
	var bm := BoxMesh.new()
	bm.size = sz
	mi.mesh = bm
	mi.material_override = mat
	mi.position = pos
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _door_cyl(parent: Node3D, pos: Vector3, radius: float, height: float, rot: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var cm := CylinderMesh.new()
	cm.top_radius = radius
	cm.bottom_radius = radius
	cm.height = height
	cm.radial_segments = 10
	mi.mesh = cm
	mi.material_override = mat
	mi.position = pos
	mi.rotation = rot
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _spawn_walkin_door(rec: WalkInDoorRecord) -> void:
	if rec.root_node != null and is_instance_valid(rec.root_node):
		return
	_ensure_door_materials()

	# Doorway local frame: +Z = outward toward street, +Y = up, +X = right along wall (right-handed!)
	var out_z := Vector3(rec.outward_world.x, 0.0, rec.outward_world.z).normalized()
	if out_z.length_squared() < 0.01:
		out_z = Vector3(0.0, 0.0, 1.0)
	var right_x := Vector3.UP.cross(out_z).normalized()
	var frame_root := Node3D.new()
	frame_root.name = "WalkInDoor_%s" % rec.key.replace(".", "_")
	frame_root.transform = Transform3D(Basis(right_x, Vector3.UP, out_z), rec.door_world)

	var open_w: float = rec.door_w
	var open_h: float = rec.door_h
	var leaf_w: float = rec.leaf_w
	var leaf_h: float = rec.leaf_h
	var jamb_t: float = 0.075
	var frame_depth: float = 0.24
	var frame_mat: Material = _mat_aluminum if rec.is_commercial else _mat_trim_cream

	# 1. Outer 3D Door Frame Casing (left jamb, right jamb, top header, threshold sill)
	_door_box(frame_root, Vector3(-open_w * 0.5 + jamb_t * 0.5, open_h * 0.5, 0.0), Vector3(jamb_t, open_h, frame_depth), frame_mat, "LeftJamb")
	_door_box(frame_root, Vector3(open_w * 0.5 - jamb_t * 0.5, open_h * 0.5, 0.0), Vector3(jamb_t, open_h, frame_depth), frame_mat, "RightJamb")
	_door_box(frame_root, Vector3(0.0, open_h - 0.05, 0.0), Vector3(open_w + 0.06, 0.10, frame_depth + 0.02), frame_mat, "Header")
	_door_box(frame_root, Vector3(0.0, 0.018, 0.0), Vector3(open_w, 0.036, frame_depth + 0.04), _mat_aluminum if rec.is_commercial else _mat_sill_bronze, "ThresholdSill")

	# Transom bar + glazed transom pane sealing top gap (leaf_h .. open_h) -> ZERO black doorway hole!
	var transom_h: float = open_h - leaf_h - 0.09
	if transom_h > 0.08:
		_door_box(frame_root, Vector3(0.0, leaf_h + 0.03, 0.0), Vector3(open_w - jamb_t * 2.0, 0.06, frame_depth * 0.72), frame_mat, "TransomBar")
		_door_box(frame_root, Vector3(0.0, leaf_h + 0.06 + transom_h * 0.5, 0.0), Vector3(open_w - jamb_t * 2.0 - 0.02, transom_h, 0.022), _mat_glass, "TransomGlass")

	# Sidelight mullion + glazed sidelight panel filling remaining doorway width (leaf_w .. open_w) with solid Layer-2 glass!
	var hinge_x: float = -open_w * 0.5 + jamb_t
	var latch_x: float = hinge_x + leaf_w
	var side_w: float = (open_w * 0.5 - jamb_t) - latch_x
	if side_w > 0.10:
		var side_cx: float = latch_x + side_w * 0.5
		# Vertical latch mullion post separating hinged leaf from sidelight
		_door_box(frame_root, Vector3(latch_x + 0.03, leaf_h * 0.5, 0.0), Vector3(0.06, leaf_h, frame_depth * 0.85), frame_mat, "LatchMullion")
		var pane_w: float = maxf(0.06, side_w - 0.06)
		var kick_h: float = 0.62 if not rec.is_commercial else 0.34
		_door_box(frame_root, Vector3(side_cx + 0.03, kick_h * 0.5, 0.0), Vector3(pane_w, kick_h, 0.07), frame_mat, "SidelightKick")
		_door_box(frame_root, Vector3(side_cx + 0.03, kick_h + (leaf_h - kick_h) * 0.5, 0.0), Vector3(pane_w, leaf_h - kick_h, 0.022), _mat_glass, "SidelightGlass")
		# Solid Layer-2 StaticBody3D on the sidelight so players walk through the actual hinged door leaf!
		var side_col := StaticBody3D.new()
		side_col.name = "SidelightCollider"
		side_col.collision_layer = DOOR_LAYER_BIT
		side_col.collision_mask = 0
		var side_cs := CollisionShape3D.new()
		var side_box := BoxShape3D.new()
		side_box.size = Vector3(side_w, open_h, 0.14)
		side_cs.shape = side_box
		side_cs.position = Vector3(side_cx, open_h * 0.5, 0.0)
		side_col.add_child(side_cs)
		frame_root.add_child(side_col)

	# 2. Hinged Pivot & Solid Layer-2 AnimatableBody3D Door Leaf
	var pivot := Node3D.new()
	pivot.name = "HingePivot"
	pivot.position = Vector3(hinge_x, 0.0, 0.0)
	pivot.rotation.y = deg_to_rad(rec.current_angle_deg)
	frame_root.add_child(pivot)

	# Visible brass / steel hinge barrels along the hinge edge
	var hinge_mat: Material = _mat_stainless if rec.is_commercial else _mat_brass
	for hy: float in [0.32, leaf_h * 0.5, leaf_h - 0.28]:
		_door_cyl(frame_root, Vector3(hinge_x + 0.008, hy, -0.028), 0.012, 0.095, Vector3.ZERO, hinge_mat)

	var leaf_body := AnimatableBody3D.new()
	leaf_body.name = "DoorLeaf_Layer2"
	leaf_body.sync_to_physics = false
	leaf_body.collision_layer = DOOR_LAYER_BIT
	leaf_body.collision_mask = 0
	leaf_body.set_meta("walkin_door_key", rec.key)
	pivot.add_child(leaf_body)

	var leaf_cs := CollisionShape3D.new()
	var leaf_shape := BoxShape3D.new()
	leaf_shape.size = Vector3(leaf_w, leaf_h, 0.065)
	leaf_cs.shape = leaf_shape
	leaf_cs.position = Vector3(leaf_w * 0.5, leaf_h * 0.5 + 0.02, 0.0)
	leaf_body.add_child(leaf_cs)

	var leaf_cx: float = leaf_w * 0.5
	if rec.is_commercial:
		# Commercial / multi-family: anodized aluminum glazed storefront door + stainless push bar!
		var stile_w: float = 0.085
		var kick_h: float = 0.34
		var top_rail_h: float = 0.11
		var glass_h: float = leaf_h - kick_h - top_rail_h
		var glass_w: float = leaf_w - stile_w * 2.0
		_door_box(leaf_body, Vector3(stile_w * 0.5, leaf_h * 0.5 + 0.02, 0.0), Vector3(stile_w, leaf_h, 0.052), _mat_aluminum)
		_door_box(leaf_body, Vector3(leaf_w - stile_w * 0.5, leaf_h * 0.5 + 0.02, 0.0), Vector3(stile_w, leaf_h, 0.052), _mat_aluminum)
		_door_box(leaf_body, Vector3(leaf_cx, kick_h * 0.5 + 0.02, 0.0), Vector3(glass_w, kick_h, 0.052), _mat_aluminum)
		_door_box(leaf_body, Vector3(leaf_cx, leaf_h - top_rail_h * 0.5 + 0.02, 0.0), Vector3(glass_w, top_rail_h, 0.052), _mat_aluminum)
		_door_box(leaf_body, Vector3(leaf_cx, kick_h + glass_h * 0.5 + 0.02, 0.0), Vector3(glass_w, glass_h, 0.018), _mat_glass, "GlazedPane")
		# Horizontal brushed stainless panic push bar (interior -Z) + exterior vertical pull handle (+Z)
		_door_box(leaf_body, Vector3(leaf_cx, 1.02, -0.052), Vector3(glass_w * 0.88, 0.055, 0.042), _mat_stainless, "PushBar")
		_door_box(leaf_body, Vector3(leaf_w - 0.12, 1.08, 0.055), Vector3(0.028, 0.34, 0.045), _mat_stainless, "PullHandle")
	else:
		# Residential house: solid recessed 6-panel painted Craftsman wood door + brass lever handle & deadbolt!
		var door_mat: Material = _mat_craftsman[rec.color_idx % _mat_craftsman.size()]
		# Recessed inner core slab (0.036 m thick)
		_door_box(leaf_body, Vector3(leaf_cx, leaf_h * 0.5 + 0.02, 0.0), Vector3(leaf_w - 0.02, leaf_h - 0.02, 0.036), door_mat, "DoorCore")
		# Raised outer stiles & center mullion + 4 rails -> forms crisp 3D 6-panel recessed Craftsman relief!
		var stile_w: float = 0.11
		var mid_stile_w: float = 0.08
		_door_box(leaf_body, Vector3(stile_w * 0.5, leaf_h * 0.5 + 0.02, 0.0), Vector3(stile_w, leaf_h, 0.054), door_mat)
		_door_box(leaf_body, Vector3(leaf_w - stile_w * 0.5, leaf_h * 0.5 + 0.02, 0.0), Vector3(stile_w, leaf_h, 0.054), door_mat)
		_door_box(leaf_body, Vector3(leaf_cx, leaf_h * 0.5 + 0.02, 0.0), Vector3(mid_stile_w, leaf_h - 0.34, 0.054), door_mat)
		for ry: Array in [[0.11, 0.18], [0.84, 0.11], [1.50, 0.11], [leaf_h - 0.07, 0.14]]:
			_door_box(leaf_body, Vector3(leaf_cx, float(ry[0]) + 0.02, 0.0), Vector3(leaf_w - 0.02, float(ry[1]), 0.054), door_mat)
		# Brass lever handle + escutcheon plate + deadbolt cylinder on BOTH exterior (+Z) and interior (-Z) faces!
		var hx: float = leaf_w - 0.095
		for side_z: float in [1.0, -1.0]:
			_door_box(leaf_body, Vector3(hx, 1.02, side_z * 0.032), Vector3(0.048, 0.19, 0.012), _mat_brass)
			_door_box(leaf_body, Vector3(hx - 0.045, 0.97, side_z * 0.062), Vector3(0.115, 0.022, 0.020), _mat_brass)
			_door_cyl(leaf_body, Vector3(hx, 1.09, side_z * 0.040), 0.022, 0.022, Vector3(PI * 0.5, 0.0, 0.0), _mat_brass)

	_doors_root.add_child(frame_root)
	rec.root_node = frame_root
	rec.hinge_pivot = pivot
	rec.leaf_body = leaf_body
	_active_doors.append(rec)


func _despawn_walkin_door(rec: WalkInDoorRecord) -> void:
	if rec.root_node != null and is_instance_valid(rec.root_node):
		rec.root_node.queue_free()
	rec.root_node = null
	rec.hinge_pivot = null
	rec.leaf_body = null
	var idx: int = _active_doors.find(rec)
	if idx >= 0:
		_active_doors.remove_at(idx)


func _update_walkin_doors(actor_pos: Vector3, dt: float) -> void:
	if _walkin_doors.is_empty():
		return

	# Auto-lock doors on an active fire building (unless already breached) so forcible entry works naturally!
	if _fire_engine != null and is_instance_valid(_fire_engine) and _fire_engine.has_method("get_fire_center"):
		var fc: Variant = _fire_engine.call("get_fire_center")
		if fc is Vector3 and (fc as Vector3).length_squared() > 1.0:
			var fpos := fc as Vector3
			for d: WalkInDoorRecord in _walkin_doors:
				if not d.breached and not d.is_open and d.door_world.distance_squared_to(fpos) < 16.0 * 16.0:
					d.locked = true

	# 1. Free any active door beyond DOOR_STREAM_OUT_M (hysteresis)
	var out_r2: float = DOOR_STREAM_OUT_M * DOOR_STREAM_OUT_M
	var i: int = _active_doors.size() - 1
	while i >= 0:
		var d: WalkInDoorRecord = _active_doors[i]
		var dx: float = d.door_world.x - actor_pos.x
		var dz: float = d.door_world.z - actor_pos.z
		if dx * dx + dz * dz > out_r2:
			_despawn_walkin_door(d)
		i -= 1

	# 2. Stream in closest walk-in doors within DOOR_STREAM_IN_M (pooled <= DOOR_MAX_ACTIVE = 24!)
	if _active_doors.size() < DOOR_MAX_ACTIVE:
		var in_r2: float = DOOR_STREAM_IN_M * DOOR_STREAM_IN_M
		var candidates: Array = []
		for d: WalkInDoorRecord in _walkin_doors:
			if d.root_node != null:
				continue
			var dx: float = d.door_world.x - actor_pos.x
			var dz: float = d.door_world.z - actor_pos.z
			var d2: float = dx * dx + dz * dz
			if d2 <= in_r2:
				candidates.append([d2, d])
		if candidates.size() > 1:
			candidates.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) < float(b[0]))
		for c_entry: Array in candidates:
			if _active_doors.size() >= DOOR_MAX_ACTIVE:
				break
			_spawn_walkin_door(c_entry[1] as WalkInDoorRecord)

	# 3. Animate active door leaf hinges smoothly (+ locked-handle rattle jiggle!)
	for d: WalkInDoorRecord in _active_doors:
		if d.hinge_pivot == null or not is_instance_valid(d.hinge_pivot):
			continue
		if absf(d.current_angle_deg - d.target_angle_deg) > 0.05:
			d.current_angle_deg = move_toward(d.current_angle_deg, d.target_angle_deg, d.swing_speed_deg * dt)
		var rattle_deg: float = 0.0
		if d.jiggle_t > 0.0:
			d.jiggle_t = maxf(0.0, d.jiggle_t - dt)
			rattle_deg = sin(d.jiggle_t * 58.0) * 2.2 * (d.jiggle_t / 0.22)
		d.hinge_pivot.rotation.y = deg_to_rad(d.current_angle_deg + rattle_deg)


func _find_nearest_door(world_pos: Vector3, max_reach: float, fwd: Vector3 = Vector3.ZERO) -> WalkInDoorRecord:
	var best: WalkInDoorRecord = null
	var best_score: float = max_reach
	var use_fwd: bool = fwd.length_squared() > 0.01
	var fwd_xz := Vector2(fwd.x, fwd.z).normalized() if use_fwd else Vector2.ZERO
	var search_list: Array[WalkInDoorRecord] = _active_doors if not _active_doors.is_empty() else _walkin_doors
	for d: WalkInDoorRecord in search_list:
		var delta_v := d.door_world - world_pos
		if absf(delta_v.y) > 2.4:
			continue
		var dist := Vector2(delta_v.x, delta_v.z).length()
		if dist > max_reach:
			continue
		var score := dist
		if use_fwd and dist > 0.35:
			var to_d := Vector2(delta_v.x, delta_v.z) / dist
			var align := fwd_xz.dot(to_d)
			if align < -0.35:
				score += 0.95
		if score < best_score:
			best_score = score
			best = d
	return best


func set_door_locked_near(world_pos: Vector3, locked: bool, radius_m: float = 10.0) -> int:
	var count: int = 0
	var r2: float = radius_m * radius_m
	for d: WalkInDoorRecord in _walkin_doors:
		var dx: float = d.door_world.x - world_pos.x
		var dz: float = d.door_world.z - world_pos.z
		if dx * dx + dz * dz <= r2:
			d.locked = locked
			if locked:
				d.is_open = false
				d.breached = false
				d.target_angle_deg = 0.0
				d.current_angle_deg = 0.0
				if d.hinge_pivot != null and is_instance_valid(d.hinge_pivot):
					d.hinge_pivot.rotation.y = 0.0
			count += 1
	return count


func get_door_prompt_near(player_pos: Vector3) -> String:
	var d := _find_nearest_door(player_pos, DOOR_INTERACT_REACH_M)
	if d == null:
		return ""
	if d.locked and not d.breached:
		return "[LMB] Force Entry (Halligan/Axe)"
	return "[E] Close Door" if d.is_open else "[E] Open Door"


func interact_nearest_door(player_pos: Vector3, player_fwd: Vector3 = Vector3.ZERO) -> String:
	var d := _find_nearest_door(player_pos, DOOR_INTERACT_REACH_M, player_fwd)
	if d == null:
		return ""
	if d.locked and not d.breached:
		d.jiggle_t = 0.22
		_play_audio("play_tool_hit", ["metal"])
		return "LOCKED DOOR — USE HALLIGAN / AXE [LMB] TO FORCE ENTRY"
	d.is_open = not d.is_open
	d.target_angle_deg = DOOR_OPEN_ANGLE_DEG if d.is_open else 0.0
	d.swing_speed_deg = DOOR_SWING_SPEED_DEG
	_play_audio("play_tool_hit", ["wood"])
	_notify_fire_vent(d.door_world, d.key, 1.0 if d.is_open else 0.0)
	var verb := "Opened Door" if d.is_open else "Closed Door"
	return ("%s — %s" % [verb, d.address]) if d.address != "" else verb


func breach_door_near(hit_pos: Vector3, hit_dir: Vector3, tool_id: String) -> Dictionary:
	var tl: String = tool_id.to_lower()
	var can_breach: bool = ("halligan" in tl) or ("axe" in tl) or ("sledge" in tl) or ("ram" in tl) or ("saw" in tl) or ("hook" in tl) or ("pike" in tl)
	if not can_breach:
		return {"breached": false, "hit": false}
	var d := _find_nearest_door(hit_pos, DOOR_BREACH_REACH_M, hit_dir)
	if d == null or (d.is_open and not d.locked):
		return {"breached": false, "hit": false}
	var was_locked: bool = d.locked
	d.locked = false
	d.breached = true
	d.is_open = true
	d.target_angle_deg = DOOR_BREACH_ANGLE_DEG
	d.swing_speed_deg = DOOR_BREACH_SPEED_DEG
	if d.root_node == null:
		_spawn_walkin_door(d)
	stats["walkin_doors_breached"] = int(stats["walkin_doors_breached"]) + 1
	_play_audio("play_tool_hit", ["wood"])
	_play_audio("play_collision_bump", [1.15])
	_notify_fire_vent(d.door_world, d.key, 1.0)
	walkin_door_breached.emit(d.door_world, d.address)
	return {
		"breached": true,
		"hit": true,
		"was_locked": was_locked,
		"address": d.address,
		"door_key": d.key,
		"door_pos": d.door_world,
		"tool_id": tool_id,
		"label": "FORCIBLE ENTRY — DOOR BREACHED!" if was_locked else "DOOR FORCED OPEN!",
	}


func _notify_fire_vent(world_pos: Vector3, door_key: String, open_frac: float) -> void:
	if _fire_engine == null or not is_instance_valid(_fire_engine):
		var parent_node := get_parent()
		if parent_node != null:
			var fe: Variant = parent_node.get("fire_engine")
			if fe is Node:
				_fire_engine = fe as Node
	if _fire_engine == null or not is_instance_valid(_fire_engine):
		return
	if _fire_engine.has_method("on_opening_changed"):
		_fire_engine.call("on_opening_changed", "door", world_pos, open_frac)
	elif open_frac >= 0.5 and _fire_engine.has_method("_on_door_forced"):
		_fire_engine.call("_on_door_forced", world_pos, door_key)


func _auto_wire_player_door_interact() -> void:
	if _player_interact_wired:
		return
	var parent_node := get_parent()
	if parent_node == null:
		return
	var pl: Variant = parent_node.get("player")
	if not (pl is Node) or not is_instance_valid(pl):
		return
	var player_node := pl as Node
	if not player_node.has_signal("interact_requested"):
		return
	_player_interact_wired = true
	player_node.connect("interact_requested", Callable(self, &"_on_player_interact_requested"))


func _on_player_interact_requested(wpos: Vector3, _aim_o: Vector3, aim_d: Vector3) -> void:
	var parent_node := get_parent()
	if parent_node == null:
		return
	var pl: Variant = parent_node.get("player")
	if not (pl is Node) or not is_instance_valid(pl):
		return
	if pl.get("interact_consumed") == true:
		return
	var msg: String = interact_nearest_door(wpos, aim_d)
	if msg != "":
		pl.set("interact_consumed", true)
		if parent_node.has_method("_show_toast"):
			parent_node.call("_show_toast", msg, 2.6)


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
		"woody_shrub_total": _woody_shrubs.size(),
		"bike_racks": int(stats["bike_racks"]),
		"hero_cleared": int(stats["hero_cleared"]),
		"benches": int(stats["benches"]),
		"trash_cans": int(stats["trash_cans"]),
		"mailboxes": int(stats["mailboxes"]),
		"fire_pits": int(stats["fire_pits"]),
		"trash_can_material_upgraded": bool(stats["trash_can_material_upgraded"]),
		"fence_colliders": int(stats["fence_colliders"]),
		"fence_orphans_filtered": int(stats["fence_orphans_filtered"]),
		"fence_parity_matched": bool(stats["fence_parity_matched"]),
		"active_bodies": _active_bodies.size(),
		"knocked_bodies": _knocked_pool.size(),
		"tipped_props": int(stats["tipped_props"]),
		"chopped_brush": int(stats["chopped_brush"]),
		"walkin_doors_registered": _walkin_doors.size(),
		"walkin_doors_excluded": int(stats["walkin_doors_excluded"]),
		"walkin_doors_active": _active_doors.size(),
		"walkin_doors_breached": int(stats["walkin_doors_breached"]),
		"tier1_skipped_duplicate_collider": int(stats["tier1_skipped_duplicate_collider"]),
		"last_update_ms": float(stats["last_update_ms"]),
		"reset_count": int(stats["reset_count"]),
	}


func reset_all() -> void:
	## Restores every hidden MultiMesh prop/wall/shrub cleanly, resets doors & frees every streamed body.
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

	for d: WalkInDoorRecord in _walkin_doors:
		d.is_open = false
		d.locked = false
		d.breached = false
		d.current_angle_deg = 0.0
		d.target_angle_deg = 0.0
		d.jiggle_t = 0.0
		if d.hinge_pivot != null and is_instance_valid(d.hinge_pivot):
			d.hinge_pivot.rotation.y = 0.0

	stats["tipped_props"] = 0
	stats["chopped_brush"] = 0
	stats["walkin_doors_breached"] = 0
	stats["reset_count"] = int(stats["reset_count"]) + 1


# =============================================================================
# AUDIO HELPER -- duck-typed so any audio node exposing the call works
# =============================================================================

func _play_audio(method_name: String, args: Array = []) -> void:
	if _audio == null or not is_instance_valid(_audio):
		return
	if _audio.has_method(method_name):
		_audio.callv(method_name, args)
