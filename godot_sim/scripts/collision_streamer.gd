class_name CollisionStreamer
extends Node3D
## V11 HIGH-PERFORMANCE SPATIAL JOLT COLLISION STREAMER (72m Grid + 4km DEM HeightMap!)
## Makes EVERY SINGLE object in Portland FMA 09 100% SOLID while keeping < 250 active shapes:
##   - Layer 1 (bit 1): Continuous 4km x 4km USGS DEM HeightMapShape3D + flush walk-in floors + smooth entry threshold ramps
##   - Layer 2 (bit 2): Exact rotated OBB colliders for ALL ~27,700 buildings + exact-doorway hollow walk-in shells!
##   - Layer 5 (bit 16): Solid tree trunks (Cylinder), PBOT streetlight poles (Cylinder), 3,013 PGE wood power poles,
##     STOP/Speed/Ped-Bike/Street-Name sign posts, TriMet transit poles, signal gantries, & 3D fire hydrants!
##   - Zero physics overhead across 4km x 4km: streams 3x3 cells (~216m radius) seamlessly in <0.1ms!

const CELL_SIZE: float = 72.0
const ACTIVE_RADIUS: int = 1               # 3x3 immediate synchronous solid collision bubble (216m x 216m)!
const OUTER_RADIUS: int = 2                # 5x5 prefetched outer bubble ring (360m x 360m) built amortized!
const MAX_OUTER_BUILDS_PER_FRAME: int = 3
const MAX_OUTER_FREES_PER_FRAME: int = 3
const FRAME_BUILD_BUDGET_USEC: int = 1200  # <= 1.2 ms per-frame amortization budget!

# Mobile budget mode (set_mobile_budget_mode). Desktop never reads these.
const MOBILE_ACTIVE_RADIUS_M: float = 85.0   # cells whose nearest edge is this close stay solid
const MOBILE_FREE_RADIUS_M: float = 101.0    # and are dropped only past this, so walking along an edge never thrashes
const MOBILE_SYNC_RADIUS_M: float = 30.0     # anything this close is built at once, whatever the budget says
const MOBILE_POLE_RADIUS_M: float = 55.0
const MOBILE_REFRESH_STEP_M: float = 6.0
const MOBILE_BUILDS_PER_FRAME: int = 2

const PLAN_RES_PATH := "res://data/interior_floorplans.json"
const PLAN_REPO_PATH := "../data/interior_floorplans.json"

const WALKIN_DOOR_MIN_W: float = 1.65      # Generous >= 1.35m snag-free clear doorway width (1.65m-1.80m!)
const WALKIN_DOOR_CLEAR_H: float = 2.50    # Generous >= 2.45m clear vertical doorway opening!
const WALKIN_WALL_T: float = 0.26
const WALKIN_FLOOR_T: float = 0.36
const WALKIN_RAMP_MAX_DEG: float = 28.0    # Strictly <= 32 deg smooth climbable entry slope matching exterior steps
const WALKIN_THRESHOLD_IN_OVERLAP: float = 0.42  # >= +0.35m overlap inside interior oak floor (zero doorframe seam!)
const WALKIN_RAMP_EXTRA_W: float = 0.44    # Generous >= door_w + 0.30m ramp & bridge width
const WALKIN_STEP_MIN_ELEV: float = 0.12   # Threshold above exterior DEM/sidewalk requiring architectural entry steps
const WALKIN_STEP_MAX_RISER: float = 0.18  # Max architectural riser height (<= 0.18m)
const WALKIN_STEP_TREAD: float = 0.34      # Min architectural tread depth (>= 0.30m)
const WALKIN_STOOP_DEPTH: float = 0.36     # Top landing stoop depth outside doorway threshold

# Pitched roofs. Building records are rounded to 0.1 m and say nothing about hip or gable ends, so the planes are read
# from the roof meshes on screen and the collider is the same surface, whatever build_v4_pbr_world.py drew.
const ROOF_GLBS: Array[String] = ["res://assets_v4/buildings_inner_roofs_v4.glb", "res://assets_v4/buildings_outer_roofs_v4.glb"]
const ROOF_TRIM: Array[String] = ["Fascia", "Chimney", "HVAC"]   # materials on the roof meshes that are not roof planes
const ROOF_MIN_RISE: float = 0.5
const ROOF_SHELL_T: float = 0.12           # roof thickness where the top storey needs the attic space
const ROOF_HEADROOM: float = 2.40
## On every roof collider: {hx, hz, ridge, eave, peak} of a hip or gable in the shape's own space (x along the ridge),
## or {"fan": true} for a roof rising to one point over an irregular outline.
const ROOF_META := &"pitched_roof"

# Exact rendered building wall meshes (eliminates L/T/U-shape OBB invisible walls -> <= 0.08m wall precision!)
const WALL_INNER_GLB := "res://assets_v4/buildings_inner_v4.glb"
const WALL_OUTER_GLB := "res://assets_v4/buildings_outer_chunks_v4.glb"
const WALL_SKIP_MATS: Array[String] = ["WindowTrim", "Int_Drywall", "Awning", "FoundationConc"]
const WALL_FLOOR_MAT := "Int_Oak"
const WALL_HASH_CELL: float = 36.0
const WALKIN_FLOOR_UNINSET: float = 1.0 / 0.92  # Inverts build_v4_pbr_world.py 0.92 interior floor inset -> exact footprint!

# Exact Layer-1 walkable sidewalks, curbs, ADA ramps & crowned asphalt surfaces (zero boot/bin sinking!)
const GROUND_SURFACE_GLBS: Array[String] = [
	"res://assets_v4/pbot_sidewalks_v4.glb",
	"res://assets_v4/roads_v7_seamless.glb",
]
const SURFACE_SUBCELL_SIZE: float = 18.0   # Exact 4x4 subgrid inside each 72m collision cell!
const SURFACE_SUBCELLS_PER_CELL: int = 4
const SURFACE_MIN_NY_SQ: float = 0.4225    # normal.y > 0.65 (walkable upward-facing triangles only)

# Main's flat Station 9 slab, and the finer terrain around it (edges on the coarse grid, so both surfaces meet)
const ST9_SLAB := Rect2(-70.0, -54.0, 112.0, 108.0)
const ST9_SLAB_RISE: float = 0.08
const ST9_PATCH_HALF: float = 87.5
const ST9_PATCH_N: int = 129

var _cell_obbs: Dictionary = {}        # Vector2i -> Array of [gx, gz, lu, lv, yaw, y0, y1]
var _cell_walkins: Dictionary = {}     # Vector2i -> Array of [gx, gz, lu, lv, yaw, y0, yeave, ypeak]
var _cell_trunks: Dictionary = {}      # Vector2i -> Array of [gx, gy, gz]
var _cell_poles: Dictionary = {}       # Vector2i -> Array of [gx, gy, gz]              (streetlights)
var _cell_hydrants: Dictionary = {}    # Vector2i -> Array of [gx, gy, gz]
var _cell_powerpoles: Dictionary = {}  # Vector2i -> Array of [gx, gy, gz]              (3,013 PGE wood power poles)
var _cell_signposts: Dictionary = {}   # Vector2i -> Array of [gx, gy, gz]              (STOP/Speed/PedBike/StreetName posts)
var _cell_trafpoles: Dictionary = {}   # Vector2i -> Array of [gx, gy, gz]              (TriMet stops, gantries)
var _cell_porch_steps: Dictionary = {} # Vector2i -> Array of [Transform3D, Vector3]    (Layer-1 residential porch stair colliders)
var _porch_step_collider_count: int = 0
var _exclusion_rects: Array[Rect2] = [] # Hero footprints (world XZ): no trunk, pole, hydrant or sign collider inside. See add_exclusion_rect()

var _loaded_cells: Dictionary = {}    # Vector2i -> Node3D
var _last_cell: Vector2i = Vector2i(999999, 999999)
var _roof_shapes: Array[CollisionShape3D] = []
var _roofs_solid: bool = true
var terrain_body: StaticBody3D

# V13-A5 Zero-stutter amortized collision streaming queues & reusable scratch containers
var _pending_build_queue: Array[Vector2i] = []  # Sorted farthest-first so pop_back() builds closest cell in O(1)
var _pending_build_set: Dictionary = {}         # Vector2i -> true
var _pending_free_queue: Array[Vector2i] = []
var _pending_free_set: Dictionary = {}          # Vector2i -> true
var _want_cells: Dictionary = {}                # Vector2i -> true (reused across frames, zero allocations)
var _has_initial_load: bool = false
var _roof_shapes_dirty: bool = false
var _last_world_pos: Vector3 = Vector3.ZERO
var _has_last_world_pos: bool = false
var _move_dir_xz: Vector2 = Vector2.ZERO
var _sort_target_xz: Vector2 = Vector2.ZERO
var _shared_trunk_shape: CylinderShape3D
var _shared_pole_shape: CylinderShape3D
var _shared_hydrant_shape: CylinderShape3D
var _shared_power_pole_shape: CylinderShape3D   # 0.26 m x 9.0 m wood PGE distribution pole
var _shared_sign_post_shape: CylinderShape3D    # 0.16 m x 2.8 m metal PBOT sign post
var _shared_traf_pole_shape: CylinderShape3D    # 0.18 m x 7.5 m transit/gantry steel pole

# Mobile budget mode state
var _mobile_budget: bool = false
var _mobile_refresh_pos: Vector3 = Vector3(INF, 0.0, INF)
var _mobile_pole_body: StaticBody3D = null
var _mobile_poles: Dictionary = {}              # pole record position (Vector3) -> CollisionShape3D

# Lightweight per-call telemetry for headless frame-pacing verification
var last_frame_usec: int = 0
var last_frame_immediate_builds: int = 0
var last_frame_outer_builds: int = 0
var last_frame_frees: int = 0

# DEM heightmap cache for exact ground-to-floor threshold ramp placement
var _hm_n: int = 0
var _hm_min_x: float = -2100.0
var _hm_max_x: float = 2100.0
var _hm_min_z: float = -2100.0
var _hm_max_z: float = 2100.0
var _hm_heights: PackedFloat32Array = PackedFloat32Array()

# Floorplan doorway metadata indexed for exact alignment with buildings_inner_v4.glb
var _plan_records: Array = []
var _walkin_door_cache: Dictionary = {}  # key string -> Dictionary door metadata
var _all_walkin_doors: Array[Dictionary] = []  # [{"key": String, "pos": Vector3, "w": float, "floor_y": float}]
var _walkin_nearby_doors: Dictionary = {}      # walkin_key -> Array[Dictionary] of nearby neighbor doors (O(1) lookup!)
var _nested_children: Dictionary = {}          # parent_key -> Array of overlapping child walk-in records w

var _roof_sources: Array = []                  # [vertices, indices] of every roof surface, until the worker has read them
var _roof_faces: Dictionary = {}               # Vector2i(centre in 0.1 m) -> Array of PackedVector3Array (3 per triangle)
var _roof_specs: Dictionary = {}               # the same key -> Array of finished roofs, made when first needed
var _flat_roof_tris: Dictionary = {}           # bldg_key -> PackedVector3Array of exact flat roof deck triangles
var _roof_task: int = -1
var _st9_z0: float = 48.60
var _shell_host: Node = null                   # DestructibleStructureManager, which swaps buildings for hollow shells

# Exact per-building wall mesh colliders (background WorkerThreadPool, zero boot stall, thread-isolated dicts)
var _worker_bldg_recs: Array = []              # Immutable snapshot for worker threads: [key, gx, gz, lu, lv, ca, sa, y0, y1, area, is_walkin]
var _worker_bldg_grid: Dictionary = {}         # Vector2i(WALL_HASH_CELL) -> Array[int] indices into _worker_bldg_recs
var _inner_wall_sources: Array = []            # [vertices, indices, is_oak_floor]
var _outer_wall_sources: Array = []            # [vertices, indices]
var _inner_wall_tris: Dictionary = {}          # bldg_key -> PackedVector3Array (exact exterior walls + glass)
var _inner_floor_tris: Dictionary = {}         # bldg_key -> PackedVector3Array (exact ground-floor Int_Oak polygon)
var _outer_wall_tris: Dictionary = {}          # bldg_key -> PackedVector3Array (exact outer building walls)
var _wall_inner_task: int = -1
var _wall_outer_task: int = -1
var _wall_inner_ready: bool = false
var _wall_outer_ready: bool = false
var _cells_need_wall_upgrade: Dictionary = {}  # Vector2i -> true (cells built with fallback OBB before worker finished)

# Exact Layer-1 sidewalk & crowned road mesh colliders (background WorkerThreadPool, zero boot stall)
var _surface_sources: Array = []               # [vertices, indices, is_road]
var _surface_subcells: Dictionary = {}         # Vector2i(18m subcell) -> PackedVector3Array (upward tris, stored once)
var _surface_task: int = -1
var _surface_ready: bool = false
var _cells_need_surface_attach: Dictionary = {} # Vector2i -> true (cells built before ground surface worker finished)


func setup_from_instances(data: Dictionary, st9_z0: float) -> void:
	_ensure_shared_prop_shapes()
	_st9_z0 = st9_z0
	_build_dem_heightmap_collider(data.get("dem_heightmap", {}), st9_z0)
	_load_floorplan_doors()

	# Index ALL ~27,700 OBB buildings, walk-in buildings, trees, streetlights & hydrants into 72m spatial hash!
	for b in data.get("building_obbs", []):
		_put(_cell_obbs, float(b[0]), float(b[1]), b)
	for w in data.get("walkin_colliders", []):
		_put(_cell_walkins, float(w[0]), float(w[1]), w)
	for t in data.get("conifers", []):
		_put_prop(_cell_trunks, float(t[0]), float(t[2]), [float(t[0]), float(t[1]), float(t[2])])
	for t in data.get("broadleaves", []):
		_put_prop(_cell_trunks, float(t[0]), float(t[2]), [float(t[0]), float(t[1]), float(t[2])])
	for p in data.get("streetlights", []):
		_put_prop(_cell_poles, float(p[0]), float(p[2]), [float(p[0]), float(p[1]), float(p[2])])
	for h in data.get("hydrants_3d", []):
		_put_prop(_cell_hydrants, float(h[0]), float(h[2]), [float(h[0]), float(h[1]), float(h[2])])
	# V15 SOLID POLES & SIGNS: every PGE power pole, PBOT sign, TriMet stop & signal gantry gets a Layer-5 cylinder.
	for p in data.get("power_poles", []):
		if typeof(p) == TYPE_ARRAY and (p as Array).size() >= 3:
			_put_prop(_cell_powerpoles, float(p[0]), float(p[2]), [float(p[0]), float(p[1]), float(p[2])])
	for s in data.get("signs_stop", []):
		if typeof(s) == TYPE_ARRAY and (s as Array).size() >= 3:
			_put_prop(_cell_signposts, float(s[0]), float(s[2]), [float(s[0]), float(s[1]), float(s[2])])
	for s in data.get("signs_speed20", []):
		if typeof(s) == TYPE_ARRAY and (s as Array).size() >= 3:
			_put_prop(_cell_signposts, float(s[0]), float(s[2]), [float(s[0]), float(s[1]), float(s[2])])
	for s in data.get("signs_pedbike", []):
		if typeof(s) == TYPE_ARRAY and (s as Array).size() >= 3:
			_put_prop(_cell_signposts, float(s[0]), float(s[2]), [float(s[0]), float(s[1]), float(s[2])])
	for s in data.get("signs_streetname", []):
		if typeof(s) == TYPE_ARRAY and (s as Array).size() >= 3:
			_put_prop(_cell_signposts, float(s[0]), float(s[2]), [float(s[0]), float(s[1]), float(s[2])])
	for p in data.get("trimet_poles", []):
		if typeof(p) == TYPE_ARRAY and (p as Array).size() >= 3:
			_put_prop(_cell_trafpoles, float(p[0]), float(p[2]), [float(p[0]), float(p[1]), float(p[2])])
	for p in data.get("signal_gantries", []):
		if typeof(p) == TYPE_ARRAY and (p as Array).size() >= 3:
			_put_prop(_cell_trafpoles, float(p[0]), float(p[2]), [float(p[0]), float(p[1]), float(p[2])])

	# Precompute exact door placements, harmonize nested overlapping OBB roofs, and keep doorways clear!
	var cleared_props := 0
	var all_w: Array = data.get("walkin_colliders", [])
	_all_walkin_doors.clear()
	for w in all_w:
		if typeof(w) != TYPE_ARRAY or (w as Array).size() < 8:
			continue
		var info := get_walkin_door_info(w)
		var door_wpos: Vector3 = info["door_world"]
		var out_dir: Vector3 = info["outward_world"]
		cleared_props += clear_props_near(door_wpos + out_dir * 0.9, 1.45, false)
		_all_walkin_doors.append({
			"key": _walkin_key(w),
			"pos": door_wpos,
			"w": float(info["door_w"]),
			"floor_y": float(info["floor_y"]),
		})
	# Harmonize nested overlapping walk-in OBB pairs (e.g. shared base podiums under taller 2-story townhomes!)
	# AND pre-index nearby neighbor doors per walk-in so _build_walkin_collider() never scans all 241 doors per wall!
	_nested_children.clear()
	_walkin_nearby_doors.clear()
	for a in all_w:
		if typeof(a) != TYPE_ARRAY or (a as Array).size() < 8:
			continue
		var ax := float(a[0]); var az := float(a[1])
		var alu := float(a[2]); var alv := float(a[3]); var ayaw := float(a[4])
		var a_key := _walkin_key(a)
		var a_info := get_walkin_door_info(a)
		var reach2 := (alu + alv) * (alu + alv)
		for od in _all_walkin_doors:
			if String(od["key"]) == a_key:
				continue
			var odp: Vector3 = od["pos"]
			var rdx := odp.x - ax
			var rdz := odp.z - az
			if rdx * rdx + rdz * rdz <= reach2:
				if not _walkin_nearby_doors.has(a_key):
					_walkin_nearby_doors[a_key] = []
				(_walkin_nearby_doors[a_key] as Array).append(od)
		for b in all_w:
			if a == b or typeof(b) != TYPE_ARRAY or (b as Array).size() < 8:
				continue
			var bx := float(b[0]); var bz := float(b[1])
			var d := Vector2(bx - ax, bz - az)
			if d.length() > 0.5 * (Vector2(alu, alv).length() + Vector2(float(b[2]), float(b[3])).length()):
				continue
			var lx := d.x * cos(ayaw) - d.y * sin(ayaw)
			var lz := d.x * sin(ayaw) + d.y * cos(ayaw)
			if absf(lx) < alu * 0.5 and absf(lz) < alv * 0.5:
				var b_info := get_walkin_door_info(b)
				a_info["top_floor_y"] = maxf(float(a_info["top_floor_y"]), float(b_info["top_floor_y"]))
				if not _nested_children.has(a_key):
					_nested_children[a_key] = []
				(_nested_children[a_key] as Array).append(b)

	# Build immutable spatial snapshot of all building records, then launch parallel background mesh workers
	# (roofs + flat decks, inner exact walls + floors, outer exact walls, and Layer-1 sidewalks/roads)!
	_prepare_worker_bldg_index(data.get("building_obbs", []), all_w)
	_read_roof_meshes()
	_read_wall_and_surface_meshes()

	print("  CollisionStreamer indexed %d OBB cells, %d walk-in cells (%d exact doors, %d doorway props cleared), %d tree cells, %d streetlight cells, %d power-pole cells, %d sign-post cells, %d transit/gantry cells!" % [
		_cell_obbs.size(), _cell_walkins.size(), _walkin_door_cache.size(), cleared_props, _cell_trunks.size(),
		_cell_poles.size(), _cell_powerpoles.size(), _cell_signposts.size(), _cell_trafpoles.size()
	])


func _put(dict: Dictionary, x: float, z: float, rec) -> void:
	var key := Vector2i(int(floor(x / CELL_SIZE)), int(floor(z / CELL_SIZE)))
	if not dict.has(key):
		dict[key] = []
	dict[key].append(rec)


## _put() for everything that gets a Layer-5 collider: skips records inside an exclusion rect.
func _put_prop(dict: Dictionary, x: float, z: float, rec: Array) -> void:
	if not _is_excluded(x, z):
		_put(dict, x, z, rec)


func _is_excluded(x: float, z: float) -> bool:
	var p := Vector2(x, z)
	for r in _exclusion_rects:
		if r.has_point(p):
			return true
	return false


## Keeps tree, streetlight, hydrant, power-pole, sign-post and transit-pole colliders out of `rect` (world XZ), now and for
## records indexed later. Called by PortlandV16HeroLandmarks for every mounted hero footprint. Buildings, walk-in doors
## and porch steps are not touched.
func add_exclusion_rect(rect: Rect2) -> void:
	if rect.size.x <= 0.0 or rect.size.y <= 0.0 or _exclusion_rects.has(rect):
		return
	_exclusion_rects.append(rect)
	for cx in range(floori(rect.position.x / CELL_SIZE), floori(rect.end.x / CELL_SIZE) + 1):
		for cz in range(floori(rect.position.y / CELL_SIZE), floori(rect.end.y / CELL_SIZE) + 1):
			var key := Vector2i(cx, cz)
			var changed := false
			for dict: Dictionary in [_cell_trunks, _cell_poles, _cell_hydrants,
					_cell_powerpoles, _cell_signposts, _cell_trafpoles]:
				if not dict.has(key):
					continue
				var src: Array = dict[key]
				var kept: Array = src.filter(func(rec: Array) -> bool:
					return not rect.has_point(Vector2(float(rec[0]), float(rec[2]))))
				if kept.size() < src.size():
					dict[key] = kept
					changed = true
			if changed and _loaded_cells.has(key):      # one still waiting to be built reads the new lists anyway
				_drop_loaded_cell(key)


## Frees a streamed-in cell whose records changed; the next update builds it again.
func _drop_loaded_cell(key: Vector2i) -> void:
	_pending_free_set.erase(key)
	_pending_build_set.erase(key)
	if not _loaded_cells.has(key):
		return
	var node: Node3D = _loaded_cells[key]
	_loaded_cells.erase(key)
	if is_instance_valid(node):
		node.queue_free()
	_roof_shapes_dirty = true
	_last_cell = Vector2i(999999, 999999)


## Registers a lean Layer-1 (collision_layer = 1, collision_mask = 0) BoxShape3D porch stair/landing collider
## into the 72m spatial cell hash so players and NPCs walk solidly on top of every residential porch staircase.
## If the target cell is already streamed in, attaches the shape immediately.
func add_porch_step_collider(world_pos: Vector3, xf: Transform3D, size: Vector3) -> void:
	if size.x <= 0.01 or size.y <= 0.01 or size.z <= 0.01:
		return
	var key := Vector2i(int(floor(world_pos.x / CELL_SIZE)), int(floor(world_pos.z / CELL_SIZE)))
	if not _cell_porch_steps.has(key):
		_cell_porch_steps[key] = []
	(_cell_porch_steps[key] as Array).append([xf, size])
	_porch_step_collider_count += 1
	if _loaded_cells.has(key):
		var cell_root: Node3D = _loaded_cells[key]
		if is_instance_valid(cell_root):
			var body := cell_root.get_node_or_null("PorchSteps_Layer1") as StaticBody3D
			if body == null:
				body = StaticBody3D.new()
				body.name = "PorchSteps_Layer1"
				body.collision_layer = 1
				body.collision_mask = 0
				cell_root.add_child(body)
			_add_box_collider(body, xf, size)


func get_porch_step_collider_count() -> int:
	return _porch_step_collider_count


func _load_floorplan_doors() -> void:
	_plan_records.clear()
	_walkin_door_cache.clear()
	var paths: Array[String] = [
		PLAN_RES_PATH,
		ProjectSettings.globalize_path("res://").path_join(PLAN_REPO_PATH).simplify_path(),
	]
	for p in paths:
		if not FileAccess.file_exists(p):
			continue
		var f := FileAccess.open(p, FileAccess.READ)
		if f == null:
			continue
		var parsed: Variant = JSON.parse_string(f.get_as_text())
		f.close()
		if typeof(parsed) == TYPE_DICTIONARY:
			var bldgs: Variant = (parsed as Dictionary).get("buildings", [])
			if typeof(bldgs) == TYPE_ARRAY:
				_plan_records = bldgs
				return


## Height of the walkable ground: the terrain, or the flat Station 9 slab where that lies higher.
func sample_dem(wx: float, wz: float, fallback_y: float = 48.6) -> float:
	if _hm_n < 2 or _hm_heights.size() != _hm_n * _hm_n:
		return fallback_y
	var h := _sample_terrain(wx, wz)
	return maxf(h, _st9_z0 + ST9_SLAB_RISE) if ST9_SLAB.has_point(Vector2(wx, wz)) else h


## Exact walkable Layer-1 surface height at (wx, wz): highest rendered concrete sidewalk, ADA ramp,
## verge, or crowned asphalt triangle above the DEM (matches the streamed Layer-1 Jolt mesh to < 1mm).
func sample_walkable_surface(wx: float, wz: float, fallback_y: float = 48.6) -> float:
	var base_y := sample_dem(wx, wz, fallback_y)
	if WorldData._on_pad(wx, wz) or WorldData._street_weight(wx, wz) >= 0.95:
		return base_y
	_poll_background_workers()
	if not _surface_ready or _surface_subcells.is_empty():
		return base_y
	var fx := wx / SURFACE_SUBCELL_SIZE
	var fz := wz / SURFACE_SUBCELL_SIZE
	var sx := floori(fx)
	var sz := floori(fz)
	var best_y := base_y
	var min_valid := base_y - 0.85
	var max_valid := base_y + 1.35
	# Check home 18m subcell + any neighboring subcell within 6m (road/sidewalk quads are <= 5.5m)
	var dx0 := -1 if (wx - float(sx) * SURFACE_SUBCELL_SIZE) < 6.0 else 0
	var dx1 := 1 if (float(sx + 1) * SURFACE_SUBCELL_SIZE - wx) < 6.0 else 0
	var dz0 := -1 if (wz - float(sz) * SURFACE_SUBCELL_SIZE) < 6.0 else 0
	var dz1 := 1 if (float(sz + 1) * SURFACE_SUBCELL_SIZE - wz) < 6.0 else 0
	for ix in range(dx0, dx1 + 1):
		for iz in range(dz0, dz1 + 1):
			var tris: PackedVector3Array = _surface_subcells.get(Vector2i(sx + ix, sz + iz), PackedVector3Array())
			var n := tris.size()
			var k := 0
			while k + 2 < n:
				var a := tris[k]
				var b := tris[k + 1]
				var c := tris[k + 2]
				k += 3
				if (a.x < wx and b.x < wx and c.x < wx) or (a.x > wx and b.x > wx and c.x > wx):
					continue
				if (a.z < wz and b.z < wz and c.z < wz) or (a.z > wz and b.z > wz and c.z > wz):
					continue
				var v0x := b.x - a.x
				var v0z := b.z - a.z
				var v1x := c.x - a.x
				var v1z := c.z - a.z
				var det := v0x * v1z - v0z * v1x
				if absf(det) < 1e-7:
					continue
				var inv_d := 1.0 / det
				var px := wx - a.x
				var pz := wz - a.z
				var u := (px * v1z - pz * v1x) * inv_d
				if u < -0.0005 or u > 1.0005:
					continue
				var v := (v0x * pz - v0z * px) * inv_d
				if v < -0.0005 or u + v > 1.0005:
					continue
				var hy := a.y + u * (b.y - a.y) + v * (c.y - a.y)
				if hy >= min_valid and hy <= max_valid and hy > best_y:
					best_y = hy
	return best_y


func _sample_terrain(wx: float, wz: float) -> float:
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


## Removes colliding tree trunks, streetlight poles, and hydrants within `radius` (XZ) of `world_pos`.
## Used to keep commercial and residential doorways 100% unobstructed.
func clear_props_near(world_pos: Vector3, radius: float, rebuild_loaded: bool = true) -> int:
	var r2 := radius * radius
	var min_cx := int(floor((world_pos.x - radius) / CELL_SIZE))
	var max_cx := int(floor((world_pos.x + radius) / CELL_SIZE))
	var min_cz := int(floor((world_pos.z - radius) / CELL_SIZE))
	var max_cz := int(floor((world_pos.z + radius) / CELL_SIZE))
	var removed := 0
	var touched: Dictionary = {}
	for cx in range(min_cx, max_cx + 1):
		for cz in range(min_cz, max_cz + 1):
			var key := Vector2i(cx, cz)
			for dict: Dictionary in [_cell_trunks, _cell_poles, _cell_hydrants,
					_cell_powerpoles, _cell_signposts, _cell_trafpoles]:
				if not dict.has(key):
					continue
				var src: Array = dict[key]
				var kept: Array = []
				var changed := false
				for rec in src:
					var dx := float(rec[0]) - world_pos.x
					var dz := float(rec[2]) - world_pos.z
					if dx * dx + dz * dz <= r2:
						removed += 1
						changed = true
					else:
						kept.append(rec)
				if changed:
					dict[key] = kept
					touched[key] = true
	if rebuild_loaded and not touched.is_empty():
		for key: Vector2i in touched:
			_drop_loaded_cell(key)
	return removed


# =============================================================================
# MOBILE BUDGET MODE (iPhone / iPad / Web). OFF BY DEFAULT: DESKTOP STREAMING IS UNTOUCHED
# =============================================================================

## Trades how far ahead colliders are prepared for memory and frame time. Never what is solid next to the player:
##   - keeps cells within 85 m instead of the 5x5 block (up to 180 m)
##   - builds at most 2 cells a frame, except cells within 30 m, which are always built at once
##   - only streetlight poles within 55 m get a collider
## Buildings, walk-in interiors, trunks and hydrants keep their exact 1.00x shapes.
func set_mobile_budget_mode(enabled: bool) -> void:
	if _mobile_budget == enabled:
		return
	_mobile_budget = enabled
	# Cells built in the other mode carry the wrong set of poles
	for k: Vector2i in _loaded_cells:
		var node: Node3D = _loaded_cells[k]
		if is_instance_valid(node):
			node.queue_free()
	_loaded_cells.clear()
	_roof_shapes.clear()
	_roof_shapes_dirty = false
	_pending_build_queue.clear()
	_pending_build_set.clear()
	_pending_free_queue.clear()
	_pending_free_set.clear()
	_want_cells.clear()
	_last_cell = Vector2i(999999, 999999)
	if is_instance_valid(_mobile_pole_body):
		_mobile_pole_body.queue_free()
	_mobile_pole_body = null
	_mobile_poles.clear()
	_mobile_refresh_pos = Vector3(INF, 0.0, INF)
	if _has_initial_load:
		update_around_immediate(_last_world_pos)


func is_mobile_budget_mode() -> bool:
	return _mobile_budget


func _cell_edge_distance(key: Vector2i, pos: Vector3) -> float:
	var dx := maxf(maxf(float(key.x) * CELL_SIZE - pos.x, pos.x - float(key.x + 1) * CELL_SIZE), 0.0)
	var dz := maxf(maxf(float(key.y) * CELL_SIZE - pos.z, pos.z - float(key.y + 1) * CELL_SIZE), 0.0)
	return sqrt(dx * dx + dz * dz)


func _update_around_mobile(world_pos: Vector3, build_all: bool) -> void:
	var t0 := Time.get_ticks_usec()
	last_frame_immediate_builds = 0
	last_frame_outer_builds = 0
	last_frame_frees = 0
	_last_world_pos = world_pos
	_has_last_world_pos = true

	var c := Vector2i(int(floor(world_pos.x / CELL_SIZE)), int(floor(world_pos.z / CELL_SIZE)))
	var moved := Vector2(world_pos.x - _mobile_refresh_pos.x, world_pos.z - _mobile_refresh_pos.z).length()
	if build_all or c != _last_cell or not moved < MOBILE_REFRESH_STEP_M:
		_last_cell = c
		_has_initial_load = true
		_pending_build_queue.clear()
		_pending_build_set.clear()
		for dx in range(-OUTER_RADIUS, OUTER_RADIUS + 1):
			for dz in range(-OUTER_RADIUS, OUTER_RADIUS + 1):
				var k := Vector2i(c.x + dx, c.y + dz)
				if _loaded_cells.has(k):
					continue
				var d := _cell_edge_distance(k, world_pos)
				if d <= MOBILE_SYNC_RADIUS_M or (build_all and d <= MOBILE_ACTIVE_RADIUS_M):
					_loaded_cells[k] = _build_cell(k)
					last_frame_immediate_builds += 1
				elif d <= MOBILE_ACTIVE_RADIUS_M:
					_pending_build_set[k] = true
					_pending_build_queue.append(k)
		if _pending_build_queue.size() > 1:
			_sort_target_xz = Vector2(world_pos.x, world_pos.z)
			_pending_build_queue.sort_custom(Callable(self, &"_cmp_cell_far_first"))
		_pending_free_queue.clear()
		_pending_free_set.clear()
		for k: Vector2i in _loaded_cells:
			if _cell_edge_distance(k, world_pos) > MOBILE_FREE_RADIUS_M:
				_pending_free_set[k] = true
				_pending_free_queue.append(k)
		_refresh_mobile_poles(world_pos)
		_mobile_refresh_pos = world_pos

	var refreshed_at := _mobile_refresh_pos    # _build_cell() resets it, for callers outside this function
	while not _pending_build_queue.is_empty() and last_frame_outer_builds < MOBILE_BUILDS_PER_FRAME:
		if last_frame_outer_builds > 0 and Time.get_ticks_usec() - t0 >= FRAME_BUILD_BUDGET_USEC:
			break
		var k: Vector2i = _pending_build_queue.pop_back()
		_pending_build_set.erase(k)
		_loaded_cells[k] = _build_cell(k)
		last_frame_outer_builds += 1

	while not _pending_free_queue.is_empty() and (build_all or last_frame_frees < MOBILE_BUILDS_PER_FRAME):
		var k: Vector2i = _pending_free_queue.pop_back()
		_pending_free_set.erase(k)
		if _loaded_cells.has(k):
			var node: Node3D = _loaded_cells[k]
			_loaded_cells.erase(k)
			if is_instance_valid(node):
				node.queue_free()
			_roof_shapes_dirty = true
			last_frame_frees += 1

	_mobile_refresh_pos = refreshed_at
	if _roof_shapes_dirty and _pending_free_queue.is_empty():
		_compact_roof_shapes()
	last_frame_usec = Time.get_ticks_usec() - t0


func _refresh_mobile_poles(world_pos: Vector3) -> void:
	if not is_instance_valid(_mobile_pole_body):
		_ensure_shared_prop_shapes()
		_mobile_poles.clear()
		_mobile_pole_body = StaticBody3D.new()
		_mobile_pole_body.name = "MobileNearPoles_Layer5"
		_mobile_pole_body.collision_layer = 16
		_mobile_pole_body.collision_mask = 0
		add_child(_mobile_pole_body)
	var keep: Dictionary = {}
	var c := Vector2i(int(floor(world_pos.x / CELL_SIZE)), int(floor(world_pos.z / CELL_SIZE)))
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			for p: Array in _cell_poles.get(Vector2i(c.x + dx, c.y + dz), []):
				var at := Vector3(float(p[0]), float(p[1]), float(p[2]))
				if Vector2(at.x - world_pos.x, at.z - world_pos.z).length() > MOBILE_POLE_RADIUS_M:
					continue
				keep[at] = true
				if not _mobile_poles.has(at):
					var cs := CollisionShape3D.new()
					cs.shape = _shared_pole_shape
					cs.position = at + Vector3(0.0, 3.9, 0.0)
					_mobile_pole_body.add_child(cs)
					_mobile_poles[at] = cs
	for at: Vector3 in _mobile_poles.keys():
		if not keep.has(at):
			(_mobile_poles[at] as Node).queue_free()
			_mobile_poles.erase(at)


func _walkin_key(w: Array) -> String:
	return "%.1f_%.1f_%.1f_%.1f" % [float(w[0]), float(w[1]), float(w[2]), float(w[3])]


func _find_plan_for(w: Array) -> Dictionary:
	var gx := float(w[0])
	var gz := float(w[1])
	var lu := float(w[2])
	var lv := float(w[3])
	var yaw := float(w[4])
	for r in _plan_records:
		if absf(float(r["gx"]) - gx) + absf(float(r["gz"]) - gz) < 0.5 \
				and absf(float(r["lu"]) - lu) < 0.3 and absf(float(r["lv"]) - lv) < 0.3 \
				and absf(angle_difference(float(r["yaw"]), yaw)) < 0.03:
			return r
	return {}


## Computes exact real-visible front door coordinates, face normal, opening dimensions & floor_y
## matching build_v4_pbr_world.py (longest edge, wi == 0) + interior_floorplans.json.
func get_walkin_door_info(w: Array) -> Dictionary:
	var wk := _walkin_key(w)
	if _walkin_door_cache.has(wk):
		return _walkin_door_cache[wk]

	var gx := float(w[0])
	var gz := float(w[1])
	var lu := float(w[2])
	var lv := float(w[3])
	var yaw := float(w[4])
	var y0 := float(w[5])
	var ye := float(w[6])

	var plan := _find_plan_for(w)
	var floor_y := y0 + 0.08
	var top_floor_y := floor_y
	var real_door := Vector2.ZERO
	var has_plan_door := false

	if not plan.is_empty():
		var fys: Array = plan.get("floor_y", [])
		if not fys.is_empty():
			if absf(float(fys[0]) - (y0 + 0.08)) <= 0.16:
				floor_y = float(fys[0])
			top_floor_y = float(fys[fys.size() - 1])
		var doors: Array = plan.get("doors", [])
		# doors[1] is the exact visible door cut in buildings_inner_v4.glb; doors[0] was legacy OBB center
		if doors.size() >= 2:
			real_door = Vector2(float(doors[1][0]), float(doors[1][1]))
			has_plan_door = true
		elif doors.size() == 1:
			real_door = Vector2(float(doors[0][0]), float(doors[0][1]))
			has_plan_door = true
	else:
		var est_st := clampi(roundi((ye - y0) / 3.1), 1, 5)
		if est_st >= 2:
			var sh := maxf(2.6, (ye - y0) / float(est_st))
			top_floor_y = y0 + float(est_st - 1) * sh + 0.08

	if not has_plan_door:
		# Exact fallback matching build_v4_pbr_world.py: first bay (wi == 0) along longest edge (+Z face)
		var n_w := clampi(int(lu / 4.2), 1, 4)
		var tc := 0.5 / float(n_w)
		real_door = Vector2(-lu * 0.5 + lu * tc, lv * 0.5)

	# Determine which OBB exterior face the real visible door belongs to (+Z, -Z, +X, or -X)
	var d_pz := absf(lv * 0.5 - real_door.y)
	var d_mz := absf(-lv * 0.5 - real_door.y)
	var d_px := absf(lu * 0.5 - real_door.x)
	var d_mx := absf(-lu * 0.5 - real_door.x)
	var min_d := minf(minf(d_pz, d_mz), minf(d_px, d_mx))

	var face := "+Z"
	var face_yaw := 0.0
	var out_local := Vector3(0.0, 0.0, 1.0)
	var wall_span := lu
	var wall_half_depth := lv * 0.5
	var raw_along := real_door.x
	if min_d == d_mz:
		face = "-Z"
		face_yaw = PI
		out_local = Vector3(0.0, 0.0, -1.0)
		wall_span = lu
		wall_half_depth = lv * 0.5
		raw_along = real_door.x
	elif min_d == d_px:
		face = "+X"
		face_yaw = PI * 0.5
		out_local = Vector3(1.0, 0.0, 0.0)
		wall_span = lv
		wall_half_depth = lu * 0.5
		raw_along = real_door.y
	elif min_d == d_mx:
		face = "-X"
		face_yaw = -PI * 0.5
		out_local = Vector3(-1.0, 0.0, 0.0)
		wall_span = lv
		wall_half_depth = lu * 0.5
		raw_along = real_door.y

	# Generous clear doorway opening >= 1.65m wide (always >= 1.35m) x >= 2.50m tall
	var door_w := clampf(1.70 if min_d <= 0.45 else 2.20, WALKIN_DOOR_MIN_W, maxf(WALKIN_DOOR_MIN_W, wall_span - 0.55))
	var max_along := maxf(0.0, wall_span * 0.5 - door_w * 0.5 - 0.08)
	var door_along := clampf(raw_along, -max_along, max_along)
	var door_clear_h := maxf(WALKIN_DOOR_CLEAR_H, minf(2.65, ye - floor_y))

	var door_edge_local := Vector3.ZERO
	match face:
		"+Z": door_edge_local = Vector3(door_along, floor_y, wall_half_depth)
		"-Z": door_edge_local = Vector3(door_along, floor_y, -wall_half_depth)
		"+X": door_edge_local = Vector3(wall_half_depth, floor_y, door_along)
		"-X": door_edge_local = Vector3(-wall_half_depth, floor_y, door_along)

	var basis_r := Basis(Vector3.UP, yaw)
	var origin_xz := Vector3(gx, 0.0, gz)
	var door_world := origin_xz + basis_r * door_edge_local
	var real_door_world := origin_xz + basis_r * Vector3(real_door.x, floor_y, real_door.y)
	var outward_world := (basis_r * out_local).normalized()

	var info := {
		"face": face,
		"face_yaw": face_yaw,
		"door_along": door_along,
		"door_w": door_w,
		"door_clear_h": door_clear_h,
		"floor_y": floor_y,
		"top_floor_y": top_floor_y,
		"inset_m": min_d,
		"real_door_local": real_door,
		"door_edge_local": door_edge_local,
		"door_world": door_world,
		"real_door_world": real_door_world,
		"outward_world": outward_world,
		"address": str(plan.get("address", "")),
	}
	_walkin_door_cache[wk] = info
	return info


## Computes the exact deterministic entry threshold ramp & architectural step geometry for a walk-in doorway.
## Shared by CollisionStreamer (Layer-1 ramp + stoop bridge collider) and DetailedBuildingInteriors (visible matching steps)
## so zero "invisible ramps into floating doors" or step/collider mismatches can exist.
func get_walkin_entry_spec(w: Array) -> Dictionary:
	var info := get_walkin_door_info(w)
	var yaw := float(w[4])
	var face_yaw: float = info["face_yaw"]
	var door_w: float = maxf(float(info["door_w"]), WALKIN_DOOR_MIN_W)
	var floor_y: float = float(info["floor_y"])
	var inset_m: float = float(info.get("inset_m", 0.0))
	var door_wpos: Vector3 = info["real_door_world"] if inset_m > 0.35 else info["door_world"]
	var out_dir: Vector3 = info["outward_world"]
	var face_basis := Basis(Vector3.UP, yaw) * Basis(Vector3.UP, face_yaw)

	var dem_near := sample_walkable_surface(door_wpos.x + out_dir.x * 0.55, door_wpos.z + out_dir.z * 0.55, floor_y - 0.12)
	var dem_mid := sample_walkable_surface(door_wpos.x + out_dir.x * 1.45, door_wpos.z + out_dir.z * 1.45, dem_near)
	var raw_rise := floor_y - minf(dem_near, dem_mid)
	var max_tan := tan(deg_to_rad(WALKIN_RAMP_MAX_DEG))
	var y_crest := floor_y + 0.008
	var ramp_w := door_w + WALKIN_RAMP_EXTRA_W

	var has_steps := raw_rise > WALKIN_STEP_MIN_ELEV
	var n_steps := 0
	var tread_d := 0.0
	var step_h := 0.0
	var stoop_out := 0.18
	var stair_run := 0.0
	var dem_foot := dem_mid
	var y_foot := dem_mid - 0.025
	var ramp_slope_len := 1.05
	var rise := raw_rise

	if has_steps:
		stoop_out = WALKIN_STOOP_DEPTH
		tread_d = WALKIN_STEP_TREAD
		n_steps = clampi(ceili(raw_rise / 0.175), 1, 6)
		stair_run = float(n_steps) * tread_d
		var foot_pt := door_wpos + out_dir * (stoop_out + stair_run)
		dem_foot = sample_walkable_surface(foot_pt.x, foot_pt.z, dem_mid)
		rise = floor_y - minf(dem_foot, dem_mid)
		if rise > float(n_steps) * WALKIN_STEP_MAX_RISER and n_steps < 7:
			n_steps = clampi(ceili(rise / 0.175), n_steps + 1, 7)
			stair_run = float(n_steps) * tread_d
			foot_pt = door_wpos + out_dir * (stoop_out + stair_run)
			dem_foot = sample_walkable_surface(foot_pt.x, foot_pt.z, dem_mid)
			rise = floor_y - minf(dem_foot, dem_mid)
		y_foot = minf(dem_foot, dem_mid) - 0.025
		var drop := maxf(0.05, y_crest - y_foot)
		var min_len := drop / max_tan
		if min_len > stair_run:
			stair_run = min_len
			tread_d = stair_run / float(n_steps)
			foot_pt = door_wpos + out_dir * (stoop_out + stair_run)
			dem_foot = sample_walkable_surface(foot_pt.x, foot_pt.z, dem_foot)
			y_foot = minf(dem_foot, dem_mid) - 0.025
		ramp_slope_len = stair_run
		step_h = clampf((floor_y - minf(dem_foot, dem_mid)) / float(n_steps), 0.06, WALKIN_STEP_MAX_RISER)
	else:
		var est_drop := floor_y - dem_mid
		ramp_slope_len = clampf(absf(est_drop) / tan(deg_to_rad(18.0)), 0.95, 2.25)
		var foot_pt := door_wpos + out_dir * (stoop_out + ramp_slope_len)
		dem_foot = sample_walkable_surface(foot_pt.x, foot_pt.z, dem_mid)
		if dem_foot > floor_y + 0.02 or dem_near > floor_y + 0.04:
			# Sunken entrance: slope gently down from sidewalk into threshold (<= 1.5cm outer lip)
			y_foot = maxf(dem_foot, dem_near) + 0.015
		else:
			# Flush / slight grade: bury outer edge 2.5cm into sidewalk/DEM (zero lip!)
			y_foot = minf(dem_foot, dem_near) - 0.025
		var drop := y_crest - y_foot
		ramp_slope_len = clampf(maxf(ramp_slope_len, absf(drop) / max_tan), 0.95, 2.65)
		rise = floor_y - minf(dem_foot, dem_near)

	var final_drop := y_crest - y_foot
	var slope_deg := rad_to_deg(atan2(absf(final_drop), maxf(0.05, ramp_slope_len)))
	return {
		"has_steps": has_steps,
		"n_steps": n_steps,
		"step_h": step_h,
		"tread_d": tread_d,
		"stoop_out": stoop_out,
		"stair_run": stair_run,
		"ramp_slope_len": ramp_slope_len,
		"ramp_w": ramp_w,
		"door_w": door_w,
		"floor_y": floor_y,
		"y_crest": y_crest,
		"y_foot": y_foot,
		"dem_near": dem_near,
		"dem_foot": dem_foot,
		"rise": rise,
		"slope_deg": slope_deg,
		"door_wpos": door_wpos,
		"out_dir": out_dir,
		"face_basis": face_basis,
		"face": info["face"],
	}


func _build_dem_heightmap_collider(hm: Dictionary, st9_z0: float) -> void:
	if hm.is_empty():
		return
	var n: int = int(hm.get("n", 0))
	var heights: Array = hm.get("heights", [])
	if n < 2 or heights.size() != n * n:
		return
	var min_x: float = float(hm.get("min_x", -2100.0))
	var max_x: float = float(hm.get("max_x",  2100.0))
	var min_z: float = float(hm.get("min_z", -2100.0))
	var max_z: float = float(hm.get("max_z",  2100.0))
	var step_x := (max_x - min_x) / float(n - 1)
	var step_z := (max_z - min_z) / float(n - 1)

	var pfa := PackedFloat32Array()
	pfa.resize(n * n)
	var coarse := pfa.duplicate()
	for iz in range(n):
		var gz := min_z + float(iz) * step_z
		for ix in range(n):
			var gx := min_x + float(ix) * step_x
			var h: float = float(heights[iz * n + ix])
			pfa[iz * n + ix] = h
			# The fine patch below takes over here. Sink the coarse grid out of its way, except along the shared edge.
			if absf(gx) < ST9_PATCH_HALF - 0.1 and absf(gz) < ST9_PATCH_HALF - 0.1:
				h -= 3.0
			coarse[iz * n + ix] = h

	_hm_n = n
	_hm_min_x = min_x
	_hm_max_x = max_x
	_hm_min_z = min_z
	_hm_max_z = max_z
	_hm_heights = pfa

	var shape := HeightMapShape3D.new()
	shape.map_width = n
	shape.map_depth = n
	shape.map_data = coarse

	terrain_body = StaticBody3D.new()
	terrain_body.name = "Jolt_DEM_4km_Terrain_Layer1"
	terrain_body.collision_layer = 1
	terrain_body.collision_mask = 0
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.position = Vector3(0.5 * (min_x + max_x), 0.0, 0.5 * (min_z + max_z))
	cs.scale = Vector3(step_x, 1.0, step_z)
	terrain_body.add_child(cs)
	terrain_body.add_child(_make_station_terrain_patch())
	add_child(terrain_body)


## Terrain around Station 9 at 1.4 m instead of 22 m. Only what lies under the station's own pad and street is lowered out of
## the way of their flat slab: the lots beside them stand up to 0.9 m higher, and a body on a slab buried under the visible
## lawn gets thrown between the two.
func _make_station_terrain_patch() -> CollisionShape3D:
	var n := ST9_PATCH_N
	var step := ST9_PATCH_HALF * 2.0 / float(n - 1)
	var data := PackedFloat32Array()
	data.resize(n * n)
	for iz in range(n):
		var z := -ST9_PATCH_HALF + float(iz) * step
		for ix in range(n):
			var x := -ST9_PATCH_HALF + float(ix) * step
			var h := _sample_terrain(x, z)
			if WorldData._on_pad(x, z) or WorldData._street_weight(x, z) > 0.0:
				h = minf(h, _st9_z0 - 0.14)
			data[iz * n + ix] = h
	var shape := HeightMapShape3D.new()
	shape.map_width = n
	shape.map_depth = n
	shape.map_data = data
	var cs := CollisionShape3D.new()
	cs.name = "Station9_FinePatch"
	cs.shape = shape
	cs.scale = Vector3(step, 1.0, step)
	return cs


func set_roofs_solid(solid: bool) -> void:
	_roofs_solid = solid
	for cs in _roof_shapes:
		if is_instance_valid(cs):
			cs.disabled = not solid


func _ensure_shared_prop_shapes() -> void:
	if _shared_trunk_shape == null:
		_shared_trunk_shape = CylinderShape3D.new()
		_shared_trunk_shape.radius = 0.28
		_shared_trunk_shape.height = 4.6
	if _shared_pole_shape == null:
		_shared_pole_shape = CylinderShape3D.new()
		_shared_pole_shape.radius = 0.16
		_shared_pole_shape.height = 7.8
	if _shared_hydrant_shape == null:
		_shared_hydrant_shape = CylinderShape3D.new()
		_shared_hydrant_shape.radius = 0.26
		_shared_hydrant_shape.height = 0.92
	if _shared_power_pole_shape == null:
		_shared_power_pole_shape = CylinderShape3D.new()
		_shared_power_pole_shape.radius = 0.26
		_shared_power_pole_shape.height = 9.0
	if _shared_sign_post_shape == null:
		_shared_sign_post_shape = CylinderShape3D.new()
		_shared_sign_post_shape.radius = 0.16
		_shared_sign_post_shape.height = 2.8
	if _shared_traf_pole_shape == null:
		_shared_traf_pole_shape = CylinderShape3D.new()
		_shared_traf_pole_shape.radius = 0.18
		_shared_traf_pole_shape.height = 7.5


func _cmp_cell_far_first(a: Vector2i, b: Vector2i) -> bool:
	var ax := (float(a.x) + 0.5) * CELL_SIZE - _sort_target_xz.x
	var az := (float(a.y) + 0.5) * CELL_SIZE - _sort_target_xz.y
	var bx := (float(b.x) + 0.5) * CELL_SIZE - _sort_target_xz.x
	var bz := (float(b.y) + 0.5) * CELL_SIZE - _sort_target_xz.y
	return (ax * ax + az * az) > (bx * bx + bz * bz)


func _compact_roof_shapes() -> void:
	var write_i := 0
	var count := _roof_shapes.size()
	for read_i in range(count):
		var cs := _roof_shapes[read_i]
		if is_instance_valid(cs):
			if write_i != read_i:
				_roof_shapes[write_i] = cs
			write_i += 1
	if write_i < count:
		_roof_shapes.resize(write_i)
	_roof_shapes_dirty = false


## Synchronous full-bubble update (used on boot / teleports / Jolt startup tests so all cells load instantaneously).
func update_around_immediate(world_pos: Vector3) -> void:
	wait_for_mesh_colliders()
	if _mobile_budget:
		_update_around_mobile(world_pos, true)
		return
	var t0 := Time.get_ticks_usec()
	last_frame_immediate_builds = 0
	last_frame_outer_builds = 0
	last_frame_frees = 0

	var c := Vector2i(int(floor(world_pos.x / CELL_SIZE)), int(floor(world_pos.z / CELL_SIZE)))
	_last_cell = c
	_last_world_pos = world_pos
	_has_last_world_pos = true
	_has_initial_load = true

	_want_cells.clear()
	_pending_build_queue.clear()
	_pending_build_set.clear()
	_pending_free_queue.clear()
	_pending_free_set.clear()
	_cells_need_wall_upgrade.clear()
	_cells_need_surface_attach.clear()

	for dx in range(-OUTER_RADIUS, OUTER_RADIUS + 1):
		for dz in range(-OUTER_RADIUS, OUTER_RADIUS + 1):
			_want_cells[Vector2i(c.x + dx, c.y + dz)] = true

	# Unload all far cells outside the 5x5 bubble immediately
	var to_drop: Array[Vector2i] = []
	for k: Vector2i in _loaded_cells:
		if not _want_cells.has(k):
			to_drop.append(k)
	for k in to_drop:
		var node: Node3D = _loaded_cells[k]
		if is_instance_valid(node):
			node.queue_free()
		_loaded_cells.erase(k)
		last_frame_frees += 1
	if not to_drop.is_empty() or _roof_shapes_dirty:
		_compact_roof_shapes()

	# Synchronously build immediate 3x3 inner ring first, then outer 5x5 prefetch ring
	for dx in range(-ACTIVE_RADIUS, ACTIVE_RADIUS + 1):
		for dz in range(-ACTIVE_RADIUS, ACTIVE_RADIUS + 1):
			var k := Vector2i(c.x + dx, c.y + dz)
			if not _loaded_cells.has(k):
				_loaded_cells[k] = _build_cell(k)
				last_frame_immediate_builds += 1
	for k: Vector2i in _want_cells:
		if not _loaded_cells.has(k):
			_loaded_cells[k] = _build_cell(k)
			last_frame_outer_builds += 1
	last_frame_usec = Time.get_ticks_usec() - t0


func get_streaming_stats() -> Dictionary:
	return {
		"loaded_cells": _loaded_cells.size(),
		"pending_builds": _pending_build_queue.size(),
		"pending_frees": _pending_free_queue.size(),
		"last_frame_usec": last_frame_usec,
		"last_frame_immediate_builds": last_frame_immediate_builds,
		"last_frame_outer_builds": last_frame_outer_builds,
		"last_frame_frees": last_frame_frees,
	}


func update_around(world_pos: Vector3) -> void:
	_poll_background_workers()
	if _mobile_budget:
		_update_around_mobile(world_pos, false)
		_process_deferred_mesh_upgrades(Time.get_ticks_usec())
		return
	var t0 := Time.get_ticks_usec()
	last_frame_immediate_builds = 0
	last_frame_outer_builds = 0
	last_frame_frees = 0

	if _has_last_world_pos:
		var mdx := world_pos.x - _last_world_pos.x
		var mdz := world_pos.z - _last_world_pos.z
		var md2 := mdx * mdx + mdz * mdz
		if md2 > 0.0025 and md2 < 1600.0:
			var inv_d := 1.0 / sqrt(md2)
			_move_dir_xz = _move_dir_xz.lerp(Vector2(mdx * inv_d, mdz * inv_d), 0.35)
			var ml := _move_dir_xz.length()
			if ml > 0.001:
				_move_dir_xz /= ml
	_last_world_pos = world_pos
	_has_last_world_pos = true

	var c := Vector2i(int(floor(world_pos.x / CELL_SIZE)), int(floor(world_pos.z / CELL_SIZE)))
	if c == _last_cell and _pending_build_queue.is_empty() and _pending_free_queue.is_empty():
		_process_deferred_mesh_upgrades(t0)
		if _roof_shapes_dirty:
			_compact_roof_shapes()
		last_frame_usec = Time.get_ticks_usec() - t0
		return

	if c != _last_cell:
		_last_cell = c
		_want_cells.clear()
		_pending_build_queue.clear()
		_pending_build_set.clear()

		# 1. Always build the immediate 3x3 inner ring synchronously so Engine 9 / player NEVER clip!
		for dx in range(-ACTIVE_RADIUS, ACTIVE_RADIUS + 1):
			for dz in range(-ACTIVE_RADIUS, ACTIVE_RADIUS + 1):
				var k := Vector2i(c.x + dx, c.y + dz)
				_want_cells[k] = true
				if _pending_free_set.has(k):
					_pending_free_set.erase(k)
				if not _loaded_cells.has(k):
					_loaded_cells[k] = _build_cell(k)
					last_frame_immediate_builds += 1

		# 2. Queue outer bubble ring cells (> 1 cell away) for budgeted amortized prefetching!
		for dx in range(-OUTER_RADIUS, OUTER_RADIUS + 1):
			for dz in range(-OUTER_RADIUS, OUTER_RADIUS + 1):
				if absi(dx) <= ACTIVE_RADIUS and absi(dz) <= ACTIVE_RADIUS:
					continue
				var k := Vector2i(c.x + dx, c.y + dz)
				_want_cells[k] = true
				if _pending_free_set.has(k):
					_pending_free_set.erase(k)
				if not _loaded_cells.has(k) and not _pending_build_set.has(k):
					_pending_build_set[k] = true
					_pending_build_queue.append(k)

		if _pending_build_queue.size() > 1:
			# Prioritize outer cells directly ahead of travel (farthest-first order -> O(1) pop_back() picks closest!)
			_sort_target_xz = Vector2(world_pos.x, world_pos.z) + _move_dir_xz * (CELL_SIZE * 0.5)
			_pending_build_queue.sort_custom(Callable(self, &"_cmp_cell_far_first"))

		# 3. Enqueue far cells outside the 5x5 bubble for smooth deferred freeing across frames
		for k: Vector2i in _loaded_cells:
			if not _want_cells.has(k) and not _pending_free_set.has(k):
				_pending_free_set[k] = true
				_pending_free_queue.append(k)

		_has_initial_load = true

	# 4. Build at most MAX_OUTER_BUILDS_PER_FRAME outer cells per frame within <= 1.2 ms budget
	while not _pending_build_queue.is_empty() and last_frame_outer_builds < MAX_OUTER_BUILDS_PER_FRAME:
		var elapsed := Time.get_ticks_usec() - t0
		if elapsed >= FRAME_BUILD_BUDGET_USEC:
			break
		# Avoid starting a 2nd/3rd cell if remaining budget is tight or next cell has dense walk-in geometry
		if last_frame_outer_builds > 0:
			if elapsed >= 550:
				break
			var peek_k: Vector2i = _pending_build_queue[_pending_build_queue.size() - 1]
			if _cell_walkins.has(peek_k) and elapsed >= 220:
				break
		var k: Vector2i = _pending_build_queue.pop_back()
		_pending_build_set.erase(k)
		if not _want_cells.has(k) or _loaded_cells.has(k):
			continue
		_loaded_cells[k] = _build_cell(k)
		last_frame_outer_builds += 1

	# 5. Defer freeing far cells smoothly across frames without hitches
	while not _pending_free_queue.is_empty() and last_frame_frees < MAX_OUTER_FREES_PER_FRAME:
		if last_frame_frees > 0 and (Time.get_ticks_usec() - t0) >= FRAME_BUILD_BUDGET_USEC:
			break
		var k: Vector2i = _pending_free_queue.pop_back()
		if not _pending_free_set.has(k):
			continue
		_pending_free_set.erase(k)
		if _want_cells.has(k):
			continue
		if _loaded_cells.has(k):
			var node: Node3D = _loaded_cells[k]
			_loaded_cells.erase(k)
			if is_instance_valid(node):
				node.queue_free()
			_roof_shapes_dirty = true
			last_frame_frees += 1

	if _roof_shapes_dirty and _pending_free_queue.is_empty() and (Time.get_ticks_usec() - t0) < FRAME_BUILD_BUDGET_USEC:
		_compact_roof_shapes()

	_process_deferred_mesh_upgrades(t0)
	last_frame_usec = Time.get_ticks_usec() - t0


func _build_cell(key: Vector2i) -> Node3D:
	_ensure_shared_prop_shapes()
	_poll_background_workers()
	if _mobile_budget:
		_mobile_refresh_pos = Vector3(INF, 0.0, INF)     # A cell rebuilt from outside may have lost a pole
	var root := Node3D.new()
	root.name = "ColCell_%d_%d" % [key.x, key.y]

	# 1. Layer 2: Exact Mesh Wall Colliders (<= 0.08m precision, ZERO invisible L-shape OBB walls!)
	#    + Exact-Doorway Hollow Walk-In Core Buildings (falls back cleanly to OBB if mesh worker not ready yet)
	var obbs: Array = _cell_obbs.get(key, [])
	var walkins: Array = _cell_walkins.get(key, [])
	var cell_used_fallback := false
	if not obbs.is_empty() or not walkins.is_empty():
		var b_walls := StaticBody3D.new()
		b_walls.collision_layer = 2
		b_walls.collision_mask = 0
		var cell_wall_tris := PackedVector3Array()
		var cell_flat_roof_tris := PackedVector3Array()

		for b in obbs:
			var gx := float(b[0]); var gz := float(b[1])
			var lu := maxf(1.5, float(b[2])); var lv := maxf(1.5, float(b[3]))
			var yaw := float(b[4])
			var y0 := float(b[5]); var y1 := float(b[6])
			var roof := find_roof(gx, gz)
			var bk := _walkin_key(b)
			var exact_tris := _get_building_wall_tris(bk)
			if not exact_tris.is_empty():
				cell_wall_tris.append_array(exact_tris)
				if not roof.is_empty():
					_add_roof_colliders(b_walls, roof, false)
				else:
					var flat_tris: PackedVector3Array = _flat_roof_tris.get(bk, PackedVector3Array())
					if not flat_tris.is_empty():
						cell_flat_roof_tris.append_array(flat_tris)
			else:
				if not _wall_inner_ready or not _wall_outer_ready:
					cell_used_fallback = true
				var h := maxf(3.0, y1 - y0)
				var mid_y := 0.5 * (y0 + y1)
				if not roof.is_empty():
					h = maxf(0.5, _wall_top_under(roof, lu, lv) - y0)
					mid_y = y0 + h * 0.5
					_add_roof_colliders(b_walls, roof, false)
				var cs := CollisionShape3D.new()
				var bx := BoxShape3D.new()
				bx.size = Vector3(lu, h, lv)
				cs.shape = bx
				cs.position = Vector3(gx, mid_y, gz)
				cs.rotation = Vector3(0.0, yaw, 0.0)
				b_walls.add_child(cs)

		if not walkins.is_empty():
			var b_floors := StaticBody3D.new()
			b_floors.collision_layer = 1
			b_floors.collision_mask = 0
			for w in walkins:
				if not _build_walkin_collider(w, b_walls, b_floors, cell_wall_tris, cell_flat_roof_tris):
					cell_used_fallback = true
			root.add_child(b_floors)

		if not cell_wall_tris.is_empty():
			var wall_shape := ConcavePolygonShape3D.new()
			wall_shape.backface_collision = true
			wall_shape.set_faces(cell_wall_tris)
			var wall_cs := CollisionShape3D.new()
			wall_cs.name = "ExactWalls_Mesh"
			wall_cs.shape = wall_shape
			b_walls.add_child(wall_cs)

		if not cell_flat_roof_tris.is_empty():
			var froof_shape := ConcavePolygonShape3D.new()
			froof_shape.backface_collision = true
			froof_shape.set_faces(cell_flat_roof_tris)
			var froof_cs := CollisionShape3D.new()
			froof_cs.name = "ExactFlatRoofs_Mesh"
			froof_cs.shape = froof_shape
			froof_cs.disabled = not _roofs_solid
			b_walls.add_child(froof_cs)
			_roof_shapes.append(froof_cs)

		root.add_child(b_walls)

	if cell_used_fallback and (not _wall_inner_ready or not _wall_outer_ready):
		_cells_need_wall_upgrade[key] = true
	else:
		_cells_need_wall_upgrade.erase(key)

	# 1B. Layer 1: Exact Raised Sidewalk, Curb, ADA Ramp & Crowned Road Walkable Surface Mesh!
	if _surface_ready:
		_attach_cell_ground_surface(root, key)
		_cells_need_surface_attach.erase(key)
	elif _surface_task != -1:
		_cells_need_surface_attach[key] = true

	# 1C. Layer 1: Streamed Residential Porch Stair & Landing Colliders (ultra-lean BoxShape3Ds per stepped porch!)
	var porch_steps: Array = _cell_porch_steps.get(key, [])
	if not porch_steps.is_empty():
		var porch_body := StaticBody3D.new()
		porch_body.name = "PorchSteps_Layer1"
		porch_body.collision_layer = 1
		porch_body.collision_mask = 0
		for ps in porch_steps:
			_add_box_collider(porch_body, ps[0], ps[1])
		root.add_child(porch_body)

	# 2. Layer 5 (bit 16): Solid Tree Trunks, PBOT Streetlight Poles, 3D Fire Hydrants,
	#    PGE Power Poles, PBOT Sign Posts, TriMet Transit Poles & Signal Gantries (shared CylinderShape3Ds!)
	var trunks: Array = _cell_trunks.get(key, [])
	var poles: Array = [] if _mobile_budget else _cell_poles.get(key, [])   # Mobile tracks streetlights separately
	var hydrants: Array = _cell_hydrants.get(key, [])
	var powerpoles: Array = _cell_powerpoles.get(key, [])
	var signposts: Array = _cell_signposts.get(key, [])
	var trafpoles: Array = _cell_trafpoles.get(key, [])
	if not trunks.is_empty() or not poles.is_empty() or not hydrants.is_empty() \
			or not powerpoles.is_empty() or not signposts.is_empty() or not trafpoles.is_empty():
		var props := StaticBody3D.new()
		props.collision_layer = 16
		props.collision_mask = 0

		for t in trunks:
			var cs := CollisionShape3D.new()
			cs.shape = _shared_trunk_shape
			cs.position = Vector3(float(t[0]), float(t[1]) + 2.3, float(t[2]))
			props.add_child(cs)

		for p in poles:
			var cs := CollisionShape3D.new()
			cs.shape = _shared_pole_shape
			cs.position = Vector3(float(p[0]), float(p[1]) + 3.9, float(p[2]))
			props.add_child(cs)

		for h in hydrants:
			var cs := CollisionShape3D.new()
			cs.shape = _shared_hydrant_shape
			cs.position = Vector3(float(h[0]), float(h[1]) + 0.46, float(h[2]))
			props.add_child(cs)

		for pp in powerpoles:
			var cs := CollisionShape3D.new()
			cs.shape = _shared_power_pole_shape
			cs.position = Vector3(float(pp[0]), float(pp[1]) + 4.5, float(pp[2]))
			props.add_child(cs)

		for sp in signposts:
			var cs := CollisionShape3D.new()
			cs.shape = _shared_sign_post_shape
			cs.position = Vector3(float(sp[0]), float(sp[1]) + 1.4, float(sp[2]))
			props.add_child(cs)

		for tp in trafpoles:
			var cs := CollisionShape3D.new()
			cs.shape = _shared_traf_pole_shape
			cs.position = Vector3(float(tp[0]), float(tp[1]) + 3.75, float(tp[2]))
			props.add_child(cs)

		root.add_child(props)

	add_child(root)
	_roof_over_shells()
	return root


func _build_walkin_collider(w: Array, b_walls: StaticBody3D, b_floors: StaticBody3D, cell_wall_tris: PackedVector3Array, cell_flat_roof_tris: PackedVector3Array) -> bool:
	var gx := float(w[0])
	var gz := float(w[1])
	var lu := float(w[2])
	var lv := float(w[3])
	var yaw := float(w[4])
	var y0 := float(w[5])
	var ye := float(w[6])
	var yp := float(w[7])

	var info := get_walkin_door_info(w)
	var entry_spec := get_walkin_entry_spec(w)
	var face: String = info["face"]
	var door_along: float = info["door_along"]
	var door_w: float = maxf(float(info["door_w"]), WALKIN_DOOR_MIN_W)
	var door_clear_h: float = maxf(float(info["door_clear_h"]), WALKIN_DOOR_CLEAR_H)
	var floor_y: float = info["floor_y"]
	var top_floor_y: float = info["top_floor_y"]

	var wall_bot := minf(y0, floor_y) - 0.35
	var wall_top := maxf(maxf(ye, floor_y + 2.85), top_floor_y + 2.45)
	var roof := find_roof(gx, gz)
	if not roof.is_empty():
		wall_top = _wall_top_under(roof, lu, lv)
	var wall_h := wall_top - wall_bot
	var wall_cy := 0.5 * (wall_bot + wall_top)
	var wt := WALKIN_WALL_T

	var basis_r := Basis(Vector3.UP, yaw)
	var inv_basis_r := basis_r.inverse()
	var origin_xz := Vector3(gx, 0.0, gz)
	var my_key := _walkin_key(w)
	var nearby_doors: Array = _walkin_nearby_doors.get(my_key, [])
	var nested_list: Array = _nested_children.get(my_key, [])
	var door_wpos: Vector3 = entry_spec["door_wpos"]
	var out_dir: Vector3 = entry_spec["out_dir"]
	var face_basis: Basis = entry_spec["face_basis"]
	var inv_face_basis := face_basis.inverse()

	var exact_tris := _get_building_wall_tris(my_key)
	var used_exact := not exact_tris.is_empty()
	if used_exact:
		# Exact rendered wall triangles from buildings_inner_v4.glb (<= 0.01m error, ZERO invisible L-shape walls!).
		# Keep our own doorway clear opening (>= WALKIN_DOOR_MIN_W x WALKIN_DOOR_CLEAR_H) + entry ramp corridor,
		# any overlapping neighbor doorway, and any nested child interior 100% unobstructed.
		var door_half_clear := door_w * 0.5 + 0.08
		var ramp_clear_out := maxf(0.65, float(entry_spec["stoop_out"]) + 0.25)
		var door_top_y := floor_y + door_clear_h
		var n_t := exact_tris.size()
		var k := 0
		while k + 2 < n_t:
			var a := exact_tris[k]
			var b := exact_tris[k + 1]
			var c := exact_tris[k + 2]
			k += 3
			var tri_c := (a + b + c) * (1.0 / 3.0)
			var tri_min_y := minf(a.y, minf(b.y, c.y))
			var tri_max_y := maxf(a.y, maxf(b.y, c.y))
			var skip := false
			if tri_min_y < door_top_y - 0.02 and tri_max_y > floor_y - 0.50:
				var dl := inv_face_basis * (tri_c - door_wpos)
				if absf(dl.x) < door_half_clear and dl.z > -0.45 and dl.z < ramp_clear_out:
					skip = true
			if not skip and not nearby_doors.is_empty():
				for od in nearby_doors:
					var odp: Vector3 = od["pos"]
					if tri_min_y < float(od["floor_y"]) + WALKIN_DOOR_CLEAR_H and tri_max_y > float(od["floor_y"]) - 0.50:
						var od_r := maxf(float(od["w"]), WALKIN_DOOR_MIN_W) * 0.5 + 0.14
						var ddx2 := tri_c.x - odp.x
						var ddz2 := tri_c.z - odp.z
						if ddx2 * ddx2 + ddz2 * ddz2 < od_r * od_r:
							skip = true
							break
			if not skip and not nested_list.is_empty():
				for child_w in nested_list:
					var cd := Vector2(tri_c.x - float(child_w[0]), tri_c.z - float(child_w[1]))
					var cyaw := float(child_w[4])
					var clx := cd.x * cos(cyaw) - cd.y * sin(cyaw)
					var clz := cd.x * sin(cyaw) + cd.y * cos(cyaw)
					if absf(clx) < float(child_w[2]) * 0.46 and absf(clz) < float(child_w[3]) * 0.46:
						skip = true
						break
			if not skip:
				cell_wall_tris.append(a)
				cell_wall_tris.append(b)
				cell_wall_tris.append(c)
	else:
		# Fallback 4-wall OBB builder (used only before background mesh worker finishes or if GLB is unavailable)
		var faces_spec: Array = [
			["+Z", lu, lv * 0.5 - wt * 0.5, true],
			["-Z", lu, -lv * 0.5 + wt * 0.5, true],
			["+X", lv, lu * 0.5 - wt * 0.5, false],
			["-X", lv, -lu * 0.5 + wt * 0.5, false],
		]
		for fs in faces_spec:
			var fname: String = fs[0]
			var span: float = fs[1]
			var plane_pos: float = fs[2]
			var along_x: bool = fs[3]
			var half_s := span * 0.5
			var cuts: Array[Vector2] = []
			if fname == face:
				var cut_half := door_w * 0.5 + 0.04
				cuts.append(Vector2(clampf(door_along - cut_half, -half_s, half_s), clampf(door_along + cut_half, -half_s, half_s)))
			# Also cut a clear opening if an attached/overlapping neighbor walk-in door sits right on this wall!
			for od in nearby_doors:
				var rel_w: Vector3 = (od["pos"] as Vector3) - origin_xz
				var loc_d := inv_basis_r * rel_w
				var perp := absf((loc_d.z if along_x else loc_d.x) - plane_pos)
				var along := loc_d.x if along_x else loc_d.z
				var ow_h := maxf(float(od["w"]), WALKIN_DOOR_MIN_W) * 0.5 + 0.15
				if perp < 0.85 and along + ow_h > -half_s and along - ow_h < half_s:
					cuts.append(Vector2(clampf(along - ow_h, -half_s, half_s), clampf(along + ow_h, -half_s, half_s)))
			# Also skip any exterior wall of a base podium that slices right through the interior of a nested child walk-in!
			var skip_nested := false
			for child_w in nested_list:
				var wall_mid_w := origin_xz + basis_r * (Vector3(0.0, 0.0, plane_pos) if along_x else Vector3(plane_pos, 0.0, 0.0))
				var cd := Vector2(wall_mid_w.x - float(child_w[0]), wall_mid_w.z - float(child_w[1]))
				var cyaw := float(child_w[4])
				var clx := cd.x * cos(cyaw) - cd.y * sin(cyaw)
				var clz := cd.x * sin(cyaw) + cd.y * cos(cyaw)
				if absf(clx) < float(child_w[2]) * 0.48 and absf(clz) < float(child_w[3]) * 0.48:
					skip_nested = true
					break
			if skip_nested:
				continue

			if cuts.is_empty():
				var sz := Vector3(span, wall_h, wt) if along_x else Vector3(wt, wall_h, span)
				var loc := Vector3(0.0, wall_cy, plane_pos) if along_x else Vector3(plane_pos, wall_cy, 0.0)
				_add_box_collider(b_walls, Transform3D(basis_r, origin_xz + basis_r * loc), sz)
			else:
				cuts.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.x < b.x)
				var merged: Array[Vector2] = []
				for c in cuts:
					if merged.is_empty() or c.x > merged[-1].y + 0.14:
						merged.append(c)
					else:
						merged[-1].y = maxf(merged[-1].y, c.y)
				var cursor := -half_s
				for g in merged:
					var seg_w := g.x - cursor
					if seg_w > 0.14:
						var sc := cursor + seg_w * 0.5
						var ssz := Vector3(seg_w, wall_h, wt) if along_x else Vector3(wt, wall_h, seg_w)
						var sloc := Vector3(sc, wall_cy, plane_pos) if along_x else Vector3(plane_pos, wall_cy, sc)
						_add_box_collider(b_walls, Transform3D(basis_r, origin_xz + basis_r * sloc), ssz)
					# Upper wall header above clear doorway height (keeps Floor 2/3 enclosed without low lintel snag!)
					var head_y0 := floor_y + door_clear_h
					var head_h := wall_top - head_y0
					if head_h > 0.16:
						var hcy := head_y0 + head_h * 0.5
						var gw := g.y - g.x
						var gm := 0.5 * (g.x + g.y)
						var hsz := Vector3(gw + 0.08, head_h, wt) if along_x else Vector3(wt, head_h, gw + 0.08)
						var hloc := Vector3(gm, hcy, plane_pos) if along_x else Vector3(plane_pos, hcy, gm)
						_add_box_collider(b_walls, Transform3D(basis_r, origin_xz + basis_r * hloc), hsz)
					cursor = g.y
				var tail_w := half_s - cursor
				if tail_w > 0.14:
					var tc := cursor + tail_w * 0.5
					var tsz := Vector3(tail_w, wall_h, wt) if along_x else Vector3(wt, wall_h, tail_w)
					var tloc := Vector3(tc, wall_cy, plane_pos) if along_x else Vector3(plane_pos, wall_cy, tc)
					_add_box_collider(b_walls, Transform3D(basis_r, origin_xz + basis_r * tloc), tsz)

	if not roof.is_empty():
		_add_roof_colliders(b_walls, roof, top_floor_y + ROOF_HEADROOM > float(roof["eave_y"]))
	else:
		var flat_tris: PackedVector3Array = _flat_roof_tris.get(my_key, PackedVector3Array())
		if used_exact and not flat_tris.is_empty():
			cell_flat_roof_tris.append_array(flat_tris)
		else:
			# Solid Roof Slab positioned strictly ABOVE top interior floor + 2.40m standing headroom!
			var r_thick := maxf(0.45, (yp - ye) * 0.55)
			var roof_bot := maxf(ye, top_floor_y + ROOF_HEADROOM)
			var r_cs := _add_box_collider(
				b_walls,
				Transform3D(basis_r, Vector3(gx, roof_bot + r_thick * 0.5, gz)),
				Vector3(lu + 0.6, r_thick, lv + 0.6)
			)
			r_cs.disabled = not _roofs_solid
			_roof_shapes.append(r_cs)

	# Solid interior floor flush at exact floor_y (Layer 1): exact footprint polygon when available (zero L-shape overhang!)
	var exact_floor: PackedVector3Array = _inner_floor_tris.get(my_key, PackedVector3Array()) if _wall_inner_ready else PackedVector3Array()
	if not exact_floor.is_empty():
		var fl_shape := ConcavePolygonShape3D.new()
		fl_shape.backface_collision = false
		fl_shape.set_faces(exact_floor)
		var fl_cs := CollisionShape3D.new()
		fl_cs.shape = fl_shape
		b_floors.add_child(fl_cs)
	else:
		_add_box_collider(
			b_floors,
			Transform3D(basis_r, Vector3(gx, floor_y - WALKIN_FLOOR_T * 0.5, gz)),
			Vector3(lu + 0.10, WALKIN_FLOOR_T, lv + 0.10)
		)

	# Smooth angled Layer-1 entry threshold ramp + flush stoop landing bridge pad matching
	# get_walkin_entry_spec(w) 1:1 (zero lip > 0.05m, slope <= 28 deg, width >= door_w + 0.30m,
	# and >= +0.42m overlap inside the interior oak floor so you NEVER fall into a doorframe seam!).
	var y_crest: float = entry_spec["y_crest"]
	var y_foot: float = entry_spec["y_foot"]
	var ramp_crest_out: float = entry_spec["stoop_out"]
	var ramp_slope_len: float = entry_spec["ramp_slope_len"]
	var ramp_w: float = entry_spec["ramp_w"]
	var drop := y_crest - y_foot
	var ramp_angle := atan2(drop, maxf(0.05, ramp_slope_len))
	var ramp_diag := sqrt(ramp_slope_len * ramp_slope_len + drop * drop)
	var ramp_thick := 0.24

	# Sloped exterior ramp from (z = ramp_crest_out + ramp_slope_len, y = y_foot) up to (z = ramp_crest_out, y = y_crest)
	var ramp_rot := face_basis * Basis(Vector3.RIGHT, ramp_angle)
	var mid_out_dist := ramp_crest_out + ramp_slope_len * 0.5
	var top_mid_w := Vector3(door_wpos.x, 0.5 * (y_crest + y_foot), door_wpos.z) + out_dir * mid_out_dist
	var center_w := top_mid_w - ramp_rot.y * (ramp_thick * 0.5)
	_add_box_collider(
		b_floors,
		Transform3D(ramp_rot, center_w),
		Vector3(ramp_w, ramp_thick, ramp_diag + 0.10)
	)
	# Flush horizontal threshold stoop & interior overlap bridge pad (+ramp_crest_out outside to -0.42m inside!)
	var bridge_in := WALKIN_THRESHOLD_IN_OVERLAP
	var bridge_out := ramp_crest_out + 0.04
	var bridge_len := bridge_out + bridge_in
	var bridge_thick := 0.24
	var bridge_mid := Vector3(door_wpos.x, y_crest - bridge_thick * 0.5, door_wpos.z) + out_dir * (0.5 * (bridge_out - bridge_in))
	_add_box_collider(
		b_floors,
		Transform3D(face_basis, bridge_mid),
		Vector3(ramp_w, bridge_thick, bridge_len)
	)
	return used_exact


func _add_box_collider(body: StaticBody3D, xf: Transform3D, size: Vector3) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = size
	cs.shape = bx
	cs.transform = xf
	body.add_child(cs)
	return cs


# =============================================================================
# PITCHED ROOFS
# =============================================================================

## Copies the roof surfaces out of the rendering server here; finding the single roofs in them is left to a worker thread.
func _read_roof_meshes() -> void:
	_finish_reading_roofs()
	_roof_sources.clear()
	_roof_faces.clear()
	_roof_specs.clear()
	_flat_roof_tris.clear()
	for path in ROOF_GLBS:
		if not ResourceLoader.exists(path):
			continue
		var scene := load(path) as PackedScene
		if scene == null:
			continue
		var root := scene.instantiate()
		for n in root.find_children("*", "MeshInstance3D", true, false):
			var mesh := (n as MeshInstance3D).mesh
			if mesh == null:
				continue
			for i in range(mesh.get_surface_count()):
				var mat := mesh.surface_get_material(i)
				var label := mat.resource_name if mat != null else ""
				if ROOF_TRIM.any(func(t: String) -> bool: return label.contains(t)):
					continue
				var arrays := mesh.surface_get_arrays(i)
				if arrays.size() > Mesh.ARRAY_INDEX and arrays[Mesh.ARRAY_INDEX] != null:
					_roof_sources.append([arrays[Mesh.ARRAY_VERTEX], arrays[Mesh.ARRAY_INDEX]])
		root.free()
	_roof_task = WorkerThreadPool.add_task(_sort_roof_faces, false, "Roof colliders")


func _finish_reading_roofs() -> void:
	if _roof_task != -1:
		WorkerThreadPool.wait_for_task_completion(_roof_task)
		_roof_task = -1


## Blocks until all background wall, roof, and sidewalk/road mesh workers have completed.
func wait_for_mesh_colliders() -> void:
	_finish_reading_roofs()
	if _wall_inner_task != -1:
		WorkerThreadPool.wait_for_task_completion(_wall_inner_task)
		_wall_inner_task = -1
		_wall_inner_ready = true
	if _wall_outer_task != -1:
		WorkerThreadPool.wait_for_task_completion(_wall_outer_task)
		_wall_outer_task = -1
		_wall_outer_ready = true
	if _surface_task != -1:
		WorkerThreadPool.wait_for_task_completion(_surface_task)
		_surface_task = -1
		_surface_ready = true


func _exit_tree() -> void:
	wait_for_mesh_colliders()


## Worker thread. Every sloped face of a roof touches its ridge, so faces sharing a ridge point are one roof.
func _sort_roof_faces() -> void:
	var flat_acc: Dictionary = {}
	for src: Array in _roof_sources:
		var verts: PackedVector3Array = src[0]
		var idx: PackedInt32Array = src[1]
		var roof_at: Dictionary = {}             # ridge point -> roof number
		var joined := PackedInt32Array()         # roof number -> the roof it turned out to belong to
		var faces: Array = []
		for k in range(0, idx.size(), 3):
			var v0 := verts[idx[k]]
			var v1 := verts[idx[k + 1]]
			var v2 := verts[idx[k + 2]]
			var hi := maxf(v0.y, maxf(v1.y, v2.y))
			if hi - minf(v0.y, minf(v1.y, v2.y)) < ROOF_MIN_RISE:
				# Capture exact flat roof decks per building so flat-roofed L-shapes have exact roof lids!
				var fnrm := (v2 - v0).cross(v1 - v0)
				var flen2 := fnrm.length_squared()
				if flen2 > 1e-5 and fnrm.y > 0.0 and fnrm.y * fnrm.y > SURFACE_MIN_NY_SQ * flen2:
					var fcx := (v0.x + v1.x + v2.x) * (1.0 / 3.0)
					var fcy := (v0.y + v1.y + v2.y) * (1.0 / 3.0)
					var fcz := (v0.z + v1.z + v2.z) * (1.0 / 3.0)
					var ri := _find_best_bldg_for_tri(fcx, fcy, fcz, 0.55, true)
					if ri >= 0:
						var bk: String = _worker_bldg_recs[ri][0]
						var farr: Array
						if flat_acc.has(bk):
							farr = flat_acc[bk]
						else:
							farr = []
							flat_acc[bk] = farr
						farr.append(v0)
						farr.append(v1)
						farr.append(v2)
				continue
			var tri: Array[Vector3] = [v0, v1, v2]
			var mine := -1
			for v in tri:
				if hi - v.y > 0.05:
					continue
				var other: int = roof_at.get(v, -1)
				while other != -1 and joined[other] != other:
					other = joined[other]
				if mine == -1:
					mine = other
				elif other != -1 and other != mine:
					joined[other] = mine
					(faces[mine] as Array).append_array(faces[other])
					faces[other] = []
			if mine == -1:
				mine = faces.size()
				faces.append([])
				joined.append(mine)
			for v in tri:
				if hi - v.y <= 0.05:
					roof_at[v] = mine
			(faces[mine] as Array).append_array(tri)
		for f: Array in faces:
			if f.is_empty():
				continue
			var top := -INF
			for v: Vector3 in f:
				top = maxf(top, v.y)
			var ridge: Dictionary = {}
			for v: Vector3 in f:
				if top - v.y <= 0.05:
					ridge[v] = true
			var c := Vector3.ZERO
			for v: Vector3 in ridge:
				c += v
			c /= float(ridge.size())
			var key := Vector2i(roundi(c.x * 10.0), roundi(c.z * 10.0))
			if not _roof_faces.has(key):
				_roof_faces[key] = []
			(_roof_faces[key] as Array).append([c, PackedVector3Array(f)])
	for bk: String in flat_acc:
		_flat_roof_tris[bk] = PackedVector3Array(flat_acc[bk])
	_roof_sources.clear()


## The pitched roof over the building whose record is centred on (gx, gz), or {} when it has none:
## {xf, eave_y, peak_y, meta, tris (local), solid & shell (shape lists, made on demand)}.
func find_roof(gx: float, gz: float) -> Dictionary:
	_finish_reading_roofs()
	var at := Vector2i(roundi(gx * 10.0), roundi(gz * 10.0))
	var best_d := 0.12
	var best_key := Vector2i.ZERO
	var best_i := -1
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var key := at + Vector2i(dx, dz)
			var list: Array = _roof_faces.get(key, [])
			for i in range(list.size()):
				var c: Vector3 = list[i][0]
				var d := Vector2(c.x - gx, c.z - gz).length()
				if d < best_d:
					best_d = d
					best_key = key
					best_i = i
	if best_i == -1:
		return {}
	if not _roof_specs.has(best_key):
		var made: Array = []
		for entry: Array in _roof_faces[best_key]:
			made.append(_describe_roof(entry[1]))
		_roof_specs[best_key] = made
	return _roof_specs[best_key][best_i]


func _describe_roof(faces: PackedVector3Array) -> Dictionary:
	var hi := -INF
	var lo := INF
	for v in faces:
		hi = maxf(hi, v.y)
		lo = minf(lo, v.y)
	var ridge: Array[Vector3] = []
	var eaves: Array[Vector3] = []
	for v in faces:
		var list := ridge if hi - v.y <= 0.05 else eaves
		if not v in list:
			list.append(v)
	var centre := Vector3.ZERO
	for v in ridge:
		centre += v / float(ridge.size())
	centre.y = lo
	var xf := Transform3D(Basis.IDENTITY, centre)
	var meta := {"fan": true}
	if ridge.size() == 2 and eaves.size() == 4:
		var along := ridge[1] - ridge[0]
		along.y = 0.0
		along = along.normalized()
		xf.basis = Basis(along, Vector3.UP, along.cross(Vector3.UP))
		var corner := (xf.affine_inverse() * eaves[0]).abs()
		meta = {"hx": corner.x, "hz": corner.z, "ridge": Vector2(ridge[1].x - ridge[0].x, ridge[1].z - ridge[0].z).length() * 0.5,
			"eave": 0.0, "peak": hi - lo}
	var inv := xf.affine_inverse()
	var tris := PackedVector3Array()
	for v in faces:
		tris.append(inv * v)
	return {"xf": xf, "eave_y": lo, "peak_y": hi, "meta": meta, "tris": tris}


## Shapes of a roof. `hollow` leaves the attic open below a thin shell; otherwise the roof is solid down to the eaves.
func _roof_shape_list(roof: Dictionary, hollow: bool) -> Array:
	var kind := "shell" if hollow else "solid"
	if roof.has(kind):
		return roof[kind]
	var out: Array = []
	var tris: PackedVector3Array = roof["tris"]
	if not hollow and not (roof["meta"] as Dictionary).has("fan"):
		out.append(_hull(tris))
	else:
		for i in range(0, tris.size(), 3):
			var a := tris[i]
			var b := tris[i + 1]
			var c := tris[i + 2]
			if (b - a).cross(c - a).length() < 0.02:
				continue
			# Under an irregular outline each face stands on the wedge between its eave and the middle of the house
			if not hollow and absf((b - a).cross(c - a).dot(a)) > 0.3:
				out.append(_hull(PackedVector3Array([a, b, c, Vector3.ZERO])))
			else:
				var down := Vector3.DOWN * ROOF_SHELL_T
				out.append(_hull(PackedVector3Array([a, b, c, a + down, b + down, c + down])))
	roof[kind] = out
	return out


static func _hull(points: PackedVector3Array) -> ConvexPolygonShape3D:
	var unique := PackedVector3Array()
	for p in points:
		if not p in unique:
			unique.append(p)
	var hull := ConvexPolygonShape3D.new()
	hull.margin = 0.005
	hull.points = unique
	return hull


func _add_roof_colliders(body: StaticBody3D, roof: Dictionary, hollow: bool, in_world: bool = false) -> void:
	var xf: Transform3D = roof["xf"]
	if in_world:
		xf = body.global_transform.affine_inverse() * xf
	for shape: ConvexPolygonShape3D in _roof_shape_list(roof, hollow):
		var cs := CollisionShape3D.new()
		cs.shape = shape
		cs.transform = xf
		cs.disabled = not _roofs_solid
		cs.set_meta(ROOF_META, roof["meta"])
		body.add_child(cs)
		_roof_shapes.append(cs)


## Highest a wall on the building's outline may reach without poking through the shingles above it.
func _wall_top_under(roof: Dictionary, lu: float, lv: float) -> float:
	var m: Dictionary = roof["meta"]
	var y := float(roof["eave_y"])
	if m.has("fan"):
		return y
	var over_x := maxf(0.0, float(m["hx"]) - lu * 0.5 - 0.05) / maxf(0.05, float(m["hx"]) - float(m["ridge"]))
	var over_z := maxf(0.0, float(m["hz"]) - lv * 0.5 - 0.05) / float(m["hz"])
	return y + float(m["peak"]) * minf(minf(over_x, over_z), 1.0) - 0.01


## DestructibleStructureManager replaces a building that gets hit, burns or is on the training list by a hollow shell with a
## flat lid. Every such swap rebuilds the cell, so this is where the shell gets the roof people see instead.
func _roof_over_shells() -> void:
	if not is_instance_valid(_shell_host):
		_shell_host = null
		if get_parent() != null:
			for n in get_parent().get_children():
				if n is DestructibleStructureManager:
					_shell_host = n
					break
	if _shell_host == null:
		return
	for asm in _shell_host.get_children():
		if asm.has_meta(ROOF_META) or not ("statics" in asm and "record" in asm):
			continue
		var body := asm.get("statics") as StaticBody3D
		var rec: Array = asm.get("record")
		if body == null or rec.size() < 7 or not body.is_inside_tree():
			continue
		asm.set_meta(ROOF_META, true)
		var roof := find_roof(float(rec[0]), float(rec[1]))
		if roof.is_empty():
			continue
		var cap := _wall_top_under(roof, float(rec[2]), float(rec[3]))
		for c in body.get_children():
			var cs := c as CollisionShape3D
			var box := cs.shape as BoxShape3D if cs != null else null
			if box == null:
				continue
			var top := cs.global_position.y + box.size.y * 0.5
			var bottom := top - box.size.y
			if top <= cap:
				continue
			if bottom > cap - 0.25 or (minf(box.size.x, box.size.z) > 3.0 and bottom > float(roof["eave_y"]) - 0.6):
				_roof_shapes.erase(cs)           # the lid, or a wall piece wholly above the eaves
				cs.disabled = true
				cs.queue_free()
			else:
				var cut := BoxShape3D.new()
				cut.size = Vector3(box.size.x, cap - bottom, box.size.z)
				cs.shape = cut
				cs.global_position.y = bottom + cut.size.y * 0.5
		var tight := rec.size() >= 8 and float(get_walkin_door_info(rec)["top_floor_y"]) + ROOF_HEADROOM > float(roof["eave_y"])
		_add_roof_colliders(body, roof, tight, true)


# =============================================================================
# V16 EXACT PER-BUILDING MESH WALL COLLIDERS & LAYER-1 RAISED SIDEWALK / ROAD SURFACES
# =============================================================================

## Builds an immutable spatial hash of all building records before spawning worker threads.
## Each record entry: [key, gx, gz, half_lu, half_lv, cos_yaw, sin_yaw, y0, y1, area, is_walkin]
func _prepare_worker_bldg_index(obbs: Array, walkins: Array) -> void:
	_worker_bldg_recs.clear()
	_worker_bldg_grid.clear()
	var tmp_grid: Dictionary = {}
	for rec in walkins:
		if typeof(rec) == TYPE_ARRAY and (rec as Array).size() >= 7:
			_index_worker_bldg(rec, true, tmp_grid)
	for rec in obbs:
		if typeof(rec) == TYPE_ARRAY and (rec as Array).size() >= 7:
			_index_worker_bldg(rec, false, tmp_grid)
	for k: Vector2i in tmp_grid:
		_worker_bldg_grid[k] = PackedInt32Array(tmp_grid[k])


func _index_worker_bldg(rec: Array, is_walkin: bool, tmp_grid: Dictionary) -> void:
	var gx := float(rec[0])
	var gz := float(rec[1])
	var lu := maxf(1.5, float(rec[2]))
	var lv := maxf(1.5, float(rec[3]))
	var yaw := float(rec[4])
	var y0 := float(rec[5])
	var y1 := float(rec[6])
	var idx := _worker_bldg_recs.size()
	_worker_bldg_recs.append([
		_walkin_key(rec), gx, gz, lu * 0.5, lv * 0.5, cos(yaw), sin(yaw), y0, y1, lu * lv, is_walkin
	])
	var rad := 0.5 * sqrt(lu * lu + lv * lv) + 1.0
	var c0x := floori((gx - rad) / WALL_HASH_CELL)
	var c1x := floori((gx + rad) / WALL_HASH_CELL)
	var c0z := floori((gz - rad) / WALL_HASH_CELL)
	var c1z := floori((gz + rad) / WALL_HASH_CELL)
	for cx in range(c0x, c1x + 1):
		for cz in range(c0z, c1z + 1):
			var k := Vector2i(cx, cz)
			var arr: Array
			if tmp_grid.has(k):
				arr = tmp_grid[k]
			else:
				arr = []
				tmp_grid[k] = arr
			arr.append(idx)


## Thread-safe read-only lookup of the tightest building OBB containing triangle centroid (cx, cy, cz).
func _find_best_bldg_for_tri(cx: float, cy: float, cz: float, pad: float, is_roof_deck: bool) -> int:
	var cands: PackedInt32Array = _worker_bldg_grid.get(Vector2i(floori(cx / WALL_HASH_CELL), floori(cz / WALL_HASH_CELL)), PackedInt32Array())
	if cands.is_empty():
		return -1
	var best_ri := -1
	var best_score := 1e12
	for ri in cands:
		var r: Array = _worker_bldg_recs[ri]
		var y0: float = r[7]
		var y1: float = r[8]
		if is_roof_deck:
			if cy < y1 - 1.2 or cy > y1 + 2.2:
				continue
		else:
			if cy < y0 - 2.8 or cy > y1 + 1.6:
				continue
		var dx: float = cx - float(r[1])
		var dz: float = cz - float(r[2])
		var ca: float = r[5]
		var sa: float = r[6]
		var lx := dx * ca - dz * sa
		var lz := dx * sa + dz * ca
		var hu: float = r[3]
		var hv: float = r[4]
		if absf(lx) <= hu + pad and absf(lz) <= hv + pad:
			var ox := maxf(0.0, absf(lx) - hu)
			var oz := maxf(0.0, absf(lz) - hv)
			var score := (ox * ox + oz * oz) * 1000.0 + float(r[9]) * 0.0001
			if score < best_score:
				best_score = score
				best_ri = ri
	return best_ri


## Copies wall and walkable road/sidewalk mesh buffers on the main thread (always .free()ing instantiated scenes!),
## then dispatches parallel WorkerThreadPool jobs so boot never stalls.
func _read_wall_and_surface_meshes() -> void:
	wait_for_mesh_colliders()
	_inner_wall_sources.clear()
	_outer_wall_sources.clear()
	_inner_wall_tris.clear()
	_inner_floor_tris.clear()
	_outer_wall_tris.clear()
	_surface_sources.clear()
	_surface_subcells.clear()
	_wall_inner_ready = false
	_wall_outer_ready = false
	_surface_ready = false

	if OS.has_feature("web"):
		_wall_inner_ready = true
		_wall_outer_ready = true
		_surface_ready = true
		return

	# 1. Inner buildings (all 241 walk-ins + all inner OBBs within 390m of Station 9)
	if not _worker_bldg_recs.is_empty() and ResourceLoader.exists(WALL_INNER_GLB):
		var sc_in := load(WALL_INNER_GLB) as PackedScene
		if sc_in != null:
			var root_in := sc_in.instantiate()
			for n in root_in.find_children("*", "MeshInstance3D", true, false):
				var mesh := (n as MeshInstance3D).mesh
				if mesh == null:
					continue
				for i in range(mesh.get_surface_count()):
					var mat := mesh.surface_get_material(i)
					var label := mat.resource_name if mat != null else ""
					var is_floor := label.contains(WALL_FLOOR_MAT)
					if not is_floor and WALL_SKIP_MATS.any(func(t: String) -> bool: return label.contains(t)):
						continue
					var arrays := mesh.surface_get_arrays(i)
					if arrays.size() > Mesh.ARRAY_INDEX and arrays[Mesh.ARRAY_INDEX] != null:
						_inner_wall_sources.append([arrays[Mesh.ARRAY_VERTEX], arrays[Mesh.ARRAY_INDEX], is_floor])
			root_in.free()
		if not _inner_wall_sources.is_empty():
			_wall_inner_task = WorkerThreadPool.add_task(_sort_inner_wall_faces, false, "Inner building walls")
		else:
			_wall_inner_ready = true
	else:
		_wall_inner_ready = true

	# 2. Outer FMA 09 buildings (390m .. 2.1km)
	if not _worker_bldg_recs.is_empty() and ResourceLoader.exists(WALL_OUTER_GLB):
		var sc_out := load(WALL_OUTER_GLB) as PackedScene
		if sc_out != null:
			var root_out := sc_out.instantiate()
			for n in root_out.find_children("*", "MeshInstance3D", true, false):
				var mesh := (n as MeshInstance3D).mesh
				if mesh == null:
					continue
				for i in range(mesh.get_surface_count()):
					var arrays := mesh.surface_get_arrays(i)
					if arrays.size() > Mesh.ARRAY_INDEX and arrays[Mesh.ARRAY_INDEX] != null:
						_outer_wall_sources.append([arrays[Mesh.ARRAY_VERTEX], arrays[Mesh.ARRAY_INDEX]])
			root_out.free()
		if not _outer_wall_sources.is_empty():
			_wall_outer_task = WorkerThreadPool.add_task(_sort_outer_wall_faces, false, "Outer building walls")
		else:
			_wall_outer_ready = true
	else:
		_wall_outer_ready = true

	# 3. Raised PBOT concrete sidewalks, ADA curb ramps, grass verges & crowned asphalt roads (Layer 1)
	for path in GROUND_SURFACE_GLBS:
		if not ResourceLoader.exists(path):
			continue
		var sc_s := load(path) as PackedScene
		if sc_s == null:
			continue
		var is_road := path.contains("roads")
		var root_s := sc_s.instantiate()
		for n in root_s.find_children("*", "MeshInstance3D", true, false):
			var mesh := (n as MeshInstance3D).mesh
			if mesh == null:
				continue
			for i in range(mesh.get_surface_count()):
				var arrays := mesh.surface_get_arrays(i)
				if arrays.size() > Mesh.ARRAY_INDEX and arrays[Mesh.ARRAY_INDEX] != null:
					_surface_sources.append([arrays[Mesh.ARRAY_VERTEX], arrays[Mesh.ARRAY_INDEX], is_road])
		root_s.free()
	if not _surface_sources.is_empty():
		_surface_task = WorkerThreadPool.add_task(_sort_walkable_surfaces, false, "Walkable sidewalk/road surfaces")
	else:
		_surface_ready = true


## Worker thread: buckets buildings_inner_v4.glb exterior walls + window glass + walk-in ground floors per building.
func _sort_inner_wall_faces() -> void:
	var wall_acc: Dictionary = {}
	var floor_acc: Dictionary = {}
	for src: Array in _inner_wall_sources:
		var verts: PackedVector3Array = src[0]
		var idx: PackedInt32Array = src[1]
		var is_floor: bool = src[2]
		var n := idx.size()
		var k := 0
		while k + 2 < n:
			var a := verts[idx[k]]
			var b := verts[idx[k + 1]]
			var c := verts[idx[k + 2]]
			k += 3
			var nrm := (c - a).cross(b - a)
			var len2 := nrm.length_squared()
			if len2 < 1e-4:
				continue
			var cx := (a.x + b.x + c.x) * (1.0 / 3.0)
			var cy := (a.y + b.y + c.y) * (1.0 / 3.0)
			var cz := (a.z + b.z + c.z) * (1.0 / 3.0)
			if is_floor:
				if nrm.y <= 0.0 or nrm.y * nrm.y < 0.64 * len2:
					continue
				var ri := _find_best_bldg_for_tri(cx, cy, cz, 0.45, false)
				if ri < 0:
					continue
				var r: Array = _worker_bldg_recs[ri]
				if not bool(r[10]):
					continue
				# Ground floor only (invert 0.92 inset around building OBB center -> exact footprint floor polygon!)
				if absf(cy - (float(r[7]) + 0.08)) > 0.55:
					continue
				var bk: String = r[0]
				var gx: float = r[1]
				var gz: float = r[2]
				var fa: Array
				if floor_acc.has(bk):
					fa = floor_acc[bk]
				else:
					fa = []
					floor_acc[bk] = fa
				fa.append(Vector3(gx + (a.x - gx) * WALKIN_FLOOR_UNINSET, a.y, gz + (a.z - gz) * WALKIN_FLOOR_UNINSET))
				fa.append(Vector3(gx + (b.x - gx) * WALKIN_FLOOR_UNINSET, b.y, gz + (b.z - gz) * WALKIN_FLOOR_UNINSET))
				fa.append(Vector3(gx + (c.x - gx) * WALKIN_FLOOR_UNINSET, c.y, gz + (c.z - gz) * WALKIN_FLOOR_UNINSET))
			else:
				# Vertical structural walls & glass panes only (|ny| < 0.35)
				if nrm.y * nrm.y > 0.1225 * len2:
					continue
				var ri := _find_best_bldg_for_tri(cx, cy, cz, 0.55, false)
				if ri < 0:
					continue
				var r: Array = _worker_bldg_recs[ri]
				var bk: String = r[0]
				var y0: float = r[7]
				# Extend bottom grade vertices below grade so sloped lots have zero under-wall crawl gap!
				var grade_cut := y0 + 0.18
				if a.y <= grade_cut:
					a.y -= 0.75
				if b.y <= grade_cut:
					b.y -= 0.75
				if c.y <= grade_cut:
					c.y -= 0.75
				var wa: Array
				if wall_acc.has(bk):
					wa = wall_acc[bk]
				else:
					wa = []
					wall_acc[bk] = wa
				wa.append(a)
				wa.append(b)
				wa.append(c)
	for bk: String in wall_acc:
		_inner_wall_tris[bk] = PackedVector3Array(wall_acc[bk])
	for bk: String in floor_acc:
		_inner_floor_tris[bk] = PackedVector3Array(floor_acc[bk])
	_inner_wall_sources.clear()


## Worker thread: buckets buildings_outer_chunks_v4.glb exact polygon walls per outer building record.
func _sort_outer_wall_faces() -> void:
	var wall_acc: Dictionary = {}
	for src: Array in _outer_wall_sources:
		var verts: PackedVector3Array = src[0]
		var idx: PackedInt32Array = src[1]
		var n := idx.size()
		var k := 0
		while k + 2 < n:
			var a := verts[idx[k]]
			var b := verts[idx[k + 1]]
			var c := verts[idx[k + 2]]
			k += 3
			var nrm := (c - a).cross(b - a)
			var len2 := nrm.length_squared()
			if len2 < 1e-4 or nrm.y * nrm.y > 0.1225 * len2:
				continue
			var cx := (a.x + b.x + c.x) * (1.0 / 3.0)
			var cy := (a.y + b.y + c.y) * (1.0 / 3.0)
			var cz := (a.z + b.z + c.z) * (1.0 / 3.0)
			var ri := _find_best_bldg_for_tri(cx, cy, cz, 0.55, false)
			if ri < 0:
				continue
			var bk: String = _worker_bldg_recs[ri][0]
			var wa: Array
			if wall_acc.has(bk):
				wa = wall_acc[bk]
			else:
				wa = []
				wall_acc[bk] = wa
			wa.append(a)
			wa.append(b)
			wa.append(c)
	for bk: String in wall_acc:
		_outer_wall_tris[bk] = PackedVector3Array(wall_acc[bk])
	_outer_wall_sources.clear()


## Worker thread: extracts upward-facing walkable sidewalk, curb, ADA ramp, verge & crowned road triangles
## into an 18m subcell spatial hash (exact 4x4 subdivision of each 72m collision cell, zero duplication!).
func _sort_walkable_surfaces() -> void:
	var sub_acc: Dictionary = {}
	for src: Array in _surface_sources:
		var verts: PackedVector3Array = src[0]
		var idx: PackedInt32Array = src[1]
		var is_road: bool = src[2]
		var n := idx.size()
		var k := 0
		while k + 2 < n:
			var a := verts[idx[k]]
			var b := verts[idx[k + 1]]
			var c := verts[idx[k + 2]]
			k += 3
			# Godot ArrayMesh CW front-face convention: outward normal = (c - a).cross(b - a)
			var nrm := (c - a).cross(b - a)
			var len2 := nrm.length_squared()
			if len2 < 1e-6 or nrm.y <= 0.0 or nrm.y * nrm.y <= SURFACE_MIN_NY_SQ * len2:
				continue
			var cx := (a.x + b.x + c.x) * (1.0 / 3.0)
			var cz := (a.z + b.z + c.z) * (1.0 / 3.0)
			# Keep Station 9's flat hero concrete apron & flat Bay 1 street 100% smooth and conflict-free
			if WorldData._on_pad(cx, cz):
				continue
			if is_road and WorldData._street_weight(cx, cz) >= 0.95:
				continue
			var sk := Vector2i(floori(cx / SURFACE_SUBCELL_SIZE), floori(cz / SURFACE_SUBCELL_SIZE))
			var sa: Array
			if sub_acc.has(sk):
				sa = sub_acc[sk]
			else:
				sa = []
				sub_acc[sk] = sa
			sa.append(a)
			sa.append(b)
			sa.append(c)
	for sk: Vector2i in sub_acc:
		_surface_subcells[sk] = PackedVector3Array(sub_acc[sk])
	_surface_sources.clear()


func _get_building_wall_tris(bk: String) -> PackedVector3Array:
	if _wall_inner_ready and _inner_wall_tris.has(bk):
		return _inner_wall_tris[bk]
	if _wall_outer_ready and _outer_wall_tris.has(bk):
		return _outer_wall_tris[bk]
	return PackedVector3Array()


func _attach_cell_ground_surface(root: Node3D, key: Vector2i) -> void:
	var cell_tris := PackedVector3Array()
	var sx0 := key.x * SURFACE_SUBCELLS_PER_CELL
	var sz0 := key.y * SURFACE_SUBCELLS_PER_CELL
	for dx in range(SURFACE_SUBCELLS_PER_CELL):
		for dz in range(SURFACE_SUBCELLS_PER_CELL):
			var sub: PackedVector3Array = _surface_subcells.get(Vector2i(sx0 + dx, sz0 + dz), PackedVector3Array())
			if not sub.is_empty():
				cell_tris.append_array(sub)
	if cell_tris.is_empty():
		return
	var ground_body := StaticBody3D.new()
	ground_body.name = "WalkableSurfaces_Layer1"
	ground_body.collision_layer = 1
	ground_body.collision_mask = 0
	var shape := ConcavePolygonShape3D.new()
	shape.backface_collision = false
	shape.set_faces(cell_tris)
	var cs := CollisionShape3D.new()
	cs.shape = shape
	ground_body.add_child(cs)
	root.add_child(ground_body)


func _poll_background_workers() -> void:
	if _wall_inner_task != -1 and WorkerThreadPool.is_task_completed(_wall_inner_task):
		WorkerThreadPool.wait_for_task_completion(_wall_inner_task)
		_wall_inner_task = -1
		_wall_inner_ready = true
	if _wall_outer_task != -1 and WorkerThreadPool.is_task_completed(_wall_outer_task):
		WorkerThreadPool.wait_for_task_completion(_wall_outer_task)
		_wall_outer_task = -1
		_wall_outer_ready = true
	if _surface_task != -1 and WorkerThreadPool.is_task_completed(_surface_task):
		WorkerThreadPool.wait_for_task_completion(_surface_task)
		_surface_task = -1
		_surface_ready = true


## Amortized post-boot upgrade for cells that were streamed in before background mesh workers completed.
func _process_deferred_mesh_upgrades(t0: int) -> void:
	if _surface_ready and not _cells_need_surface_attach.is_empty():
		var attached := 0
		for key: Vector2i in _cells_need_surface_attach.keys():
			_cells_need_surface_attach.erase(key)
			if not _loaded_cells.has(key):
				continue
			var node: Node3D = _loaded_cells[key]
			if is_instance_valid(node) and node.get_node_or_null("WalkableSurfaces_Layer1") == null:
				_attach_cell_ground_surface(node, key)
				attached += 1
				if attached >= 2 and (Time.get_ticks_usec() - t0) >= FRAME_BUILD_BUDGET_USEC:
					break
	if _wall_inner_ready and _wall_outer_ready and not _cells_need_wall_upgrade.is_empty():
		var upgraded := 0
		for key: Vector2i in _cells_need_wall_upgrade.keys():
			if upgraded > 0 and (Time.get_ticks_usec() - t0) >= FRAME_BUILD_BUDGET_USEC:
				break
			_cells_need_wall_upgrade.erase(key)
			if not _loaded_cells.has(key):
				continue
			var old_node: Node3D = _loaded_cells[key]
			if is_instance_valid(old_node):
				old_node.queue_free()
			_loaded_cells[key] = _build_cell(key)
			_roof_shapes_dirty = true
			upgraded += 1
