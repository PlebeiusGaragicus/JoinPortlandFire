class_name PortlandBinsAndDumpsters
extends Node3D
## V15G Authentic Portland Residential Curby Bins & Commercial Business Dumpsters.
##
## Places:
##   - Residential curbside triples (Trash + Recycle + yellow Curby glass bin) beside every
##     core SE Portland house (~550-850 lots).
##   - Commercial 3-yd steel dumpsters (~140-240) along business service edges on Hawthorne,
##     Belmont, Division, Chavez, Powell & Stark.
##
## Never on road asphalt, inside buildings, blocking doorways, on the Station 9 apron, or within 1.5 m of a V16 hero landmark.
##
## Live Radiant-Heat Exposure API (for RadiantHeatExposureEngine & FirePropagationEngine):
##   apply_radiant_heat(fire_pos, hrr_kw, delta) -> Array[Dictionary]
##   cool_bins_at(water_pos, radius_m, delta)    -> int
##   knock_bins_near(vehicle_pos, vehicle_vel, radius_m)
##   get_stats() -> Dictionary
##   reset_all()
##
## Performance:
##   - 1 MultiMesh per bin type and 64 m tile, so only the tiles around the camera draw, + 1 for slumped bins
##     (a visibility range is measured to the centre of the node's box: one city-wide MultiMesh would vanish everywhere
##     but in the middle of town, and leave its colliders behind)
##   - Shadows OFF, every tile culled at 115 m from its middle; tiles are 64 m, so a bin is drawn to at least 70 m
##   - Setup about 0.25 s, plus up to 0.2 s where WorldData has not yet read the road mesh
##
## Ground contact:
##   Every kit mesh stands on y = 0. The DEM fit made in setup() is refined against the real Layer-1 colliders (terrain,
##   slabs, ramps) once physics runs. A knocked bin becomes a RigidBody3D whose convex hull comes from the very mesh it
##   draws, so what touches the ground is what you see touching it.

const KIT_PATH: String = "res://assets_v4/v15_portland_bins_dumpsters.glb"
const BUSINESSES_PATH: String = "res://data/portland_v15_businesses.json"
const PARKING_POIS_PATH: String = "res://data/osm_parking_and_pois.json"
const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"

const MESH_NAME_TRASH: String   = "Bin_Trash_DarkGreen"
const MESH_NAME_RECYCLE: String = "Bin_Recycle_LightBlue"
const MESH_NAME_GLASS: String   = "Bin_Glass_Curby"
const MESH_NAME_MELTED: String  = "Bin_Melted_Slumped"
const MESH_NAME_DUMPSTER: String = "Dumpster_Commercial_3yd"

const TYPE_TRASH: int    = 0
const TYPE_RECYCLE: int  = 1
const TYPE_GLASS: int    = 2
const TYPE_DUMPSTER: int = 3
const N_INTACT_TYPES: int = 4

const BIN_CULL_M: float = 115.0
const BIN_CULL_MARGIN_M: float = 12.0
const TILE_M: float = 64.0

const RADIANT_MAX_M: float = 22.0
const MELT_THRESHOLD_KWM2: float = 4.5
const IGNITE_THRESHOLD_KWM2: float = 12.0
const COOL_RATE: float = 1.8          # melt_progress units per second of direct water
const HEAT_RATE: float = 0.35         # base melt_progress units per second at threshold
const MAX_BURNING_BINS: int = 8

# V15 SOLID + PUSH-OVER PHYSICS STREAMING: within 26 m every bin is a Layer-5 StaticBody3D, released past 34 m.
# Hard cap 80 active colliders -> zero FPS cost on 2,349 residential bins + 230 dumpsters city-wide.
const COLLIDER_STREAM_M: float = 26.0
const COLLIDER_FREE_M: float = 34.0
const MAX_ACTIVE_COLLIDERS: int = 80
const PUSH_CONTACT_M: float = 0.85        # capsule-to-bin centre distance that starts a tip-over
const PUSH_MIN_SPEED_MPS: float = 0.6     # walking / running speed that tips small bins
const PUSH_MAX_SPEED_MPS: float = 15.0    # faster than any runner: a teleport or a camera cut, not a shove
const TUMBLE_LAYER: int = 16
const TUMBLE_MASK: int = 1 | 2 | 4 | 16   # terrain + buildings + vehicles + other props
const GROUND_MASK: int = 1

# The melted kit mesh is a slumped cart; a crate leaves a much smaller puddle.
const SLUMP_SCALE: Array[Vector3] = [Vector3(1.04, 0.72, 1.06), Vector3(1.04, 0.72, 1.06), Vector3(0.84, 0.30, 0.58)]

# Rigid-body properties by bin type: 65-gal carts with a little rubbish in them, a Curby crate, an empty 3-yd steel box.
const BIN_MASS_KG: Array[float] = [16.0, 16.0, 7.0, 210.0]
const BIN_FRICTION: float = 0.72
const BIN_BOUNCE: float = 0.08
const BIN_LINEAR_DAMP: float = 0.35
const BIN_ANGULAR_DAMP: float = 0.85
# Jolt only resolves overlap reliably while it is shallower than the hull margin. Below its own 2 cm of slop, a cart lying on
# the 22 m terrain triangles now and then gets its contact normal flipped and is pushed down through the ground.
const HULL_MARGIN_M: float = 0.03
const HULL_DIRECTIONS: int = 420
const SPAWN_CLEARANCE_M: float = 0.02
const SINK_TOLERANCE_M: float = 0.03
const REST_GAP_M: float = 0.04            # a bin only freezes with its lowest point this close to the ground
const REST_SPEED_MPS: float = 0.08
const REST_SPIN_RPS: float = 0.15
const REST_TIME_S: float = 1.2
const MAX_BASE_TILT_DEG: float = 14.0     # steeper or more uneven than this and the bin stands upright on the high side
const MAX_BASE_UNEVEN_M: float = 0.04
const GROUND_SWEEP_PER_TICK: int = 90     # city-wide refinement of the DEM fit, finished within about half a second

# Engine 9's hull, for knock_bins_near(): half width, half length, and the speed that shifts a steel dumpster.
const VEHICLE_HALF_W: float = 1.30
const VEHICLE_HALF_L: float = 4.75
const DUMPSTER_KNOCK_MPS: float = 3.0

const STATION9_LOT := Rect2(-47.0, -37.0, 74.0, 59.0)
const FRED_MEYER_LOT := Rect2(-165.0, -256.0, 115.0, 92.0)
const CORE_SQUARE := Rect2(-340.0, -900.0, 600.0, 1700.0)

# Short corridor/road segments we will not cross. [ax, az, bx, bz, half_width].
const CORE_ROADS: Array[float] = [
	# SE Cesar E. Chavez Blvd
	-55.0, -961.7, -22.3, 808.5, 7.6,
	# Hawthorne / Belmont / Division / Stark / Powell east-west arterials
	-2000.0, -645.0, 2000.0, -645.0, 6.2,
	-2000.0, -157.0, 2000.0, -157.0, 6.2,
	-2000.0,  650.0, 2000.0,  650.0, 6.2,
	-2000.0, -1100.0, 2000.0, -1100.0, 6.8,  # Powell
	-2000.0, 1050.0, 2000.0, 1050.0, 6.2,    # Woodstock
]

class BinInstance:
	var index: int = -1                    # position in _bins
	var bin_type: int
	var pos: Vector3                       # where the base is now; follows the body once knocked over
	var yaw: float
	var mm: MultiMesh = null               # the tile MultiMesh that draws it while intact
	var mm_index: int = -1                 # its slot there
	var slumped_mm_index: int = -1         # slot in the melted MultiMesh (once swapped in)
	var melt_progress: float = 0.0
	var is_burning: bool = false
	var is_slumped: bool = false
	var is_knocked: bool = false
	var body: RigidBody3D = null           # set while the bin is knocked over; its MultiMesh slot is then hidden
	var original_basis: Basis = Basis()    # yaw + the slope it stands on
	var home_pos: Vector3                  # where reset_all() puts it back


var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController = null
var _rng := RandomNumberGenerator.new()
var _t0_ms: int = 0

var _bins: Array[BinInstance] = []
var _meshes: Array[Mesh] = []              # intact meshes by type (4) + melted (index 4)
var _melted_mm: MultiMesh = null
var _melted_node: MultiMeshInstance3D = null

# Live burning-bin accounting (for the <=8 cap and smoke particles).
var _burning_indices: Array[int] = []

# Spatial grid of building footprints (OBB) for doorway/apron blocking checks.
var _building_grid: Dictionary = {}
const BUILDING_CELL_M: float = 48.0
var _building_obbs := PackedFloat32Array() # 7 per building: cx, cz, half x, half z, cos yaw, sin yaw, corner radius

# Kit geometry by bin type, read from the meshes themselves
var _mesh_aabb: Array[AABB] = []
var _hull_points: Array[PackedVector3Array] = []   # extreme vertices only
var _hull_shapes: Array[ConvexPolygonShape3D] = []
var _foot_rects: Array[Rect2] = []                 # local XZ rectangle of the vertices that touch the ground
var _occupied: Dictionary = {}                     # Vector2i(2 m cell) -> Array of Vector3(x, z, radius), setup only

# Solid-collision streaming & push-over physics (V15)
var _static_collider_body: StaticBody3D = null   # Single parent for up to MAX_ACTIVE_COLLIDERS streamed bin shapes
var _active_bin_shapes: Dictionary = {}          # bin_idx -> CollisionShape3D currently on _static_collider_body
var _tumbled_bins: Dictionary = {}               # bin_idx -> RigidBody3D that has been tipped
var _tumble_still_s: Dictionary = {}             # bin_idx -> seconds at rest, only for bodies that are not frozen yet
var _shared_bin_box_shapes: Array = []           # BoxShape3D per bin type (4 intact, no slump)
var _bin_physics_material: PhysicsMaterial = null
var _ground_cursor: int = 0                      # next bin of the city-wide ground sweep
var _restream: bool = true
var _last_actor_pos: Vector3 = Vector3(INF, 0.0, INF)
var _pusher_prev_pos: Vector3 = Vector3(INF, 0.0, INF)


# =============================================================================
# SETUP
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController = null, instances_data: Dictionary = {}) -> void:
	if wd == null:
		push_warning("PortlandBinsAndDumpsters: WorldData missing")
		return
	if _wd != null:
		return
	_wd = wd
	_wx = wx
	_rng.seed = 991_201
	_t0_ms = Time.get_ticks_msec()

	for key: String in [
		"residential_clusters", "trash_bins", "recycle_bins", "glass_bins",
		"dumpsters", "rejected_on_road", "rejected_in_building", "rejected_on_apron",
		"rejected_overlap", "rejected_on_hero", "melting", "burning", "slumped", "knocked", "draw_calls", "setup_ms",
	]:
		stats[key] = 0

	var inst: Dictionary = instances_data
	if inst.is_empty():
		inst = _load_json(INSTANCES_PATH)
	var businesses_doc: Dictionary = _load_json(BUSINESSES_PATH)
	var businesses: Array = businesses_doc.get("businesses", [])

	_build_building_grid(inst)
	_load_kit_meshes()
	_read_kit_geometry()
	_init_melted_pool()

	var residential_items: Array[Array] = []        # Array of [type, Transform3D]
	_plan_residential_clusters(inst, residential_items)
	var dumpster_items: Array[Array] = []
	_plan_dumpsters(businesses, dumpster_items)

	var counts: Array[int] = [0, 0, 0, 0]
	for row: Array in residential_items:
		counts[row[0]] += 1
	for row: Array in dumpster_items:
		counts[row[0]] += 1

	_build_tiles(residential_items + dumpster_items)
	_occupied.clear()

	# Melted slot buffer: reserve headroom for many simultaneous meltings across the city. Unused slots render nothing.
	_melted_mm.instance_count = maxi(256, counts[TYPE_TRASH] / 16)
	for i in range(_melted_mm.instance_count):
		_melted_mm.set_instance_transform(i, Transform3D(Basis().scaled(Vector3.ZERO), Vector3.ZERO))

	stats["trash_bins"] = counts[TYPE_TRASH]
	stats["recycle_bins"] = counts[TYPE_RECYCLE]
	stats["glass_bins"] = counts[TYPE_GLASS]
	stats["dumpsters"] = counts[TYPE_DUMPSTER]
	stats["residential_clusters"] = int(min(counts[TYPE_TRASH], counts[TYPE_RECYCLE], counts[TYPE_GLASS]))
	stats["setup_ms"] = Time.get_ticks_msec() - _t0_ms

	print("  PortlandBinsAndDumpsters: %d residential clusters (%d trash + %d recycle + %d glass Curby) + %d commercial 3-yd dumpsters | %d kept off hero landmarks | %d MultiMesh tiles | setup %d ms" % [
		stats["residential_clusters"], stats["trash_bins"], stats["recycle_bins"], stats["glass_bins"],
		stats["dumpsters"], stats["rejected_on_hero"], stats["draw_calls"], stats["setup_ms"],
	])


func _load_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var txt := f.get_as_text()
	f.close()
	var parsed: Variant = JSON.parse_string(txt)
	return parsed if parsed is Dictionary else {}


func _load_kit_meshes() -> void:
	var names: Array[String] = [
		MESH_NAME_TRASH, MESH_NAME_RECYCLE, MESH_NAME_GLASS, MESH_NAME_DUMPSTER, MESH_NAME_MELTED,
	]
	_meshes.resize(names.size())
	var scene: PackedScene = null
	if ResourceLoader.exists(KIT_PATH):
		scene = load(KIT_PATH)
	if scene == null:
		push_warning("PortlandBinsAndDumpsters: kit not found at " + KIT_PATH + " -- using fallback cubes")
		for i in range(names.size()):
			_meshes[i] = _fallback_box_for_type(i)
		return
	var root: Node = scene.instantiate()
	var found: Dictionary = {}
	_collect_mesh_nodes(root, found)
	for i in range(names.size()):
		var m: Mesh = found.get(names[i], null)
		if m == null:
			push_warning("PortlandBinsAndDumpsters: mesh " + names[i] + " not in GLB; fallback used")
			_meshes[i] = _fallback_box_for_type(i)
		else:
			_meshes[i] = m
	root.free()


func _collect_mesh_nodes(node: Node, out: Dictionary) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh != null:
			out[node.name] = mi.mesh
	for c in node.get_children():
		_collect_mesh_nodes(c, out)


func _fallback_box_for_type(type_idx: int) -> Mesh:
	var bx := BoxMesh.new()
	match type_idx:
		TYPE_TRASH, TYPE_RECYCLE:
			bx.size = Vector3(0.60, 1.04, 0.70)
		TYPE_GLASS:
			bx.size = Vector3(0.54, 0.36, 0.40)
		TYPE_DUMPSTER:
			bx.size = Vector3(1.85, 1.32, 1.38)
		N_INTACT_TYPES:
			bx.size = Vector3(0.66, 0.74, 0.76)
		_:
			bx.size = Vector3(0.60, 1.00, 0.70)
	# A BoxMesh is centred on its origin; the kit stands on it.
	var st := SurfaceTool.new()
	st.append_from(bx, 0, Transform3D(Basis(), Vector3(0.0, bx.size.y * 0.5, 0.0)))
	return st.commit()


func _read_kit_geometry() -> void:
	# The exact hull of a detailed cart has more corners than Jolt needs. A direction fan keeps the ones that stick out.
	var dirs: Array[Vector3] = []
	for k in range(HULL_DIRECTIONS):
		var y: float = 1.0 - 2.0 * (float(k) + 0.5) / float(HULL_DIRECTIONS)
		var a: float = float(k) * 2.399963
		dirs.append(Vector3(cos(a) * sqrt(1.0 - y * y), y, sin(a) * sqrt(1.0 - y * y)))
	_bin_physics_material = PhysicsMaterial.new()
	_bin_physics_material.friction = BIN_FRICTION
	_bin_physics_material.bounce = BIN_BOUNCE
	for t in range(N_INTACT_TYPES):
		var seen: Dictionary = {}
		for v: Vector3 in _meshes[t].get_faces():
			seen[v] = true
		var verts := PackedVector3Array(seen.keys())
		var box := AABB(verts[0], Vector3.ZERO)
		for v: Vector3 in verts:
			box = box.expand(v)
		var corners: PackedVector3Array = _meshes[t].create_convex_shape(true, false).points
		var keep: Dictionary = {}
		for d: Vector3 in dirs:
			var best: Vector3 = corners[0]
			for v: Vector3 in corners:
				if v.dot(d) > best.dot(d):
					best = v
			keep[best] = true
		var foot := Rect2()
		var first := true
		for v: Vector3 in verts:
			if v.y > box.position.y + 0.02:
				continue
			foot = Rect2(v.x, v.z, 0.0, 0.0) if first else foot.expand(Vector2(v.x, v.z))
			first = false
		var hull := ConvexPolygonShape3D.new()
		hull.points = PackedVector3Array(keep.keys())
		hull.margin = HULL_MARGIN_M
		_mesh_aabb.append(box)
		_hull_points.append(hull.points)
		_hull_shapes.append(hull)
		_foot_rects.append(foot)
		var bx := BoxShape3D.new()
		bx.size = box.size
		_shared_bin_box_shapes.append(bx)


func _new_mm_node(node_name: String, mesh: Mesh) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = mesh
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.multimesh = mm
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mmi)
	stats["draw_calls"] += 1
	return mmi


func _init_melted_pool() -> void:
	_melted_node = _new_mm_node("MeltedSlumpedMM", _meshes[N_INTACT_TYPES])
	_melted_mm = _melted_node.multimesh
	_melted_node.visible = false            # until something melts


## Registers every planned [type, Transform3D] and hands each type and tile its own MultiMesh.
func _build_tiles(items: Array[Array]) -> void:
	var tiles: Dictionary = {}              # Vector3i(type, tile x, tile z) -> Array of BinInstance
	for row: Array in items:
		var bi: BinInstance = _register_bin(row[0], row[1] as Transform3D)
		var key := Vector3i(bi.bin_type, floori(bi.pos.x / TILE_M), floori(bi.pos.z / TILE_M))
		if not tiles.has(key):
			tiles[key] = []
		(tiles[key] as Array).append(bi)
	var names: Array[String] = ["TrashMM", "RecycleMM", "GlassCurbyMM", "DumpsterMM"]
	for key: Vector3i in tiles:
		var mmi := _new_mm_node("%s_%d_%d" % [names[key.x], key.y, key.z], _meshes[key.x])
		mmi.multimesh.instance_count = (tiles[key] as Array).size()
		mmi.visibility_range_end = BIN_CULL_M
		mmi.visibility_range_end_margin = BIN_CULL_MARGIN_M
		mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
		for bi: BinInstance in tiles[key]:
			bi.mm = mmi.multimesh
			bi.mm_index = (tiles[key] as Array).find(bi)
			_set_intact_transform(bi)


# =============================================================================
# SPATIAL INDEX & ROAD / BUILDING / APRON GUARDS
# =============================================================================

func _build_building_grid(inst: Dictionary) -> void:
	_building_obbs.clear()
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Variant in inst.get(key, []):
			if not (r is Array) or (r as Array).size() < 5:
				continue
			var cx: float = float(r[0])
			var cz: float = float(r[1])
			var sx: float = float(r[2])
			var sz: float = float(r[3])
			var pad: float = maxf(sx, sz) * 0.71 + 2.0      # half-diagonal
			var ix0: int = int(floor((cx - pad) / BUILDING_CELL_M))
			var ix1: int = int(floor((cx + pad) / BUILDING_CELL_M))
			var iz0: int = int(floor((cz - pad) / BUILDING_CELL_M))
			var iz1: int = int(floor((cz + pad) / BUILDING_CELL_M))
			var idx: int = _building_obbs.size()
			var yaw: float = float(r[4])
			_building_obbs.append_array([cx, cz, sx * 0.5, sz * 0.5, cos(yaw), sin(yaw), Vector2(sx, sz).length() * 0.5 + 0.5])
			for ix in range(ix0, ix1 + 1):
				for iz in range(iz0, iz1 + 1):
					var k := Vector2i(ix, iz)
					if not _building_grid.has(k):
						_building_grid[k] = PackedInt32Array()
					var arr: PackedInt32Array = _building_grid[k]
					arr.append(idx)
					_building_grid[k] = arr


func _point_inside_building(p: Vector2, inset: float = 0.10) -> bool:
	# Positive `inset` tightens the footprint, negative grows it. Same yaw convention as CollisionStreamer: Basis(UP, yaw).
	var k := Vector2i(int(floor(p.x / BUILDING_CELL_M)), int(floor(p.y / BUILDING_CELL_M)))
	if not _building_grid.has(k):
		return false
	var idxs: PackedInt32Array = _building_grid[k]
	for i: int in idxs:
		var dx: float = p.x - _building_obbs[i]
		var dz: float = p.y - _building_obbs[i + 1]
		var far: float = _building_obbs[i + 6]
		if absf(dx) > far or absf(dz) > far:
			continue
		var cs: float = _building_obbs[i + 4]
		var sn: float = _building_obbs[i + 5]
		if absf(dx * cs - dz * sn) <= _building_obbs[i + 2] - inset and absf(dx * sn + dz * cs) <= _building_obbs[i + 3] - inset:
			return true
	return false


func _road_clearance(p: Vector2) -> float:
	var best: float = 999.0
	var n_segs: int = CORE_ROADS.size() / 5
	for si in range(n_segs):
		var base: int = si * 5
		var a := Vector2(CORE_ROADS[base], CORE_ROADS[base + 1])
		var b := Vector2(CORE_ROADS[base + 2], CORE_ROADS[base + 3])
		var hw: float = CORE_ROADS[base + 4]
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
		var clr: float = p.distance_to(q) - hw
		if clr < best:
			best = clr
	return best


## Why a bin of this type cannot stand here, as the stats key to count it under, or "" when its whole footprint is clear.
func _footprint_blocker(bin_type: int, p: Vector2, yaw: float) -> String:
	var box: AABB = _mesh_aabb[bin_type]
	var basis := Basis(Vector3.UP, yaw)
	box = box.grow(0.05)
	var pts: Array[Vector2] = [p]
	var steps: Array[float] = [0.0, 1.0]
	if bin_type == TYPE_DUMPSTER:
		steps = [0.0, 0.5, 1.0]
	for fx: float in steps:
		for fz: float in steps:
			var w: Vector3 = basis * Vector3(box.position.x + box.size.x * fx, 0.0, box.position.z + box.size.z * fz)
			pts.append(p + Vector2(w.x, w.z))
	for q: Vector2 in pts:
		if STATION9_LOT.has_point(q) or FRED_MEYER_LOT.has_point(q):
			return "rejected_on_apron"
		if HawthorneBelmontNightlife.hero_blocks(Rect2(q, Vector2.ZERO)):
			return "rejected_on_hero"
		if _road_clearance(q) < 0.30:
			return "rejected_on_road"
		if _point_inside_building(q, -0.02):
			return "rejected_in_building"
	return ""


## The arterial table behind _road_clearance() misses the side streets; the drawn road mesh has them all. Checks a
## 3 x 3 grid over a rectangle centred on `p`.
func _rect_on_road(p: Vector2, along: Vector2, half_along: float, half_across: float) -> bool:
	var across := Vector2(-along.y, along.x)
	for i: float in [-1.0, 0.0, 1.0]:
		for k: float in [-1.0, 0.0, 1.0]:
			var q: Vector2 = p + along * (half_along * i) + across * (half_across * k)
			if absf(_wd.sample_walk_height(q.x, q.y) - _wd.sample_height(q.x, q.y)) > 0.001:
				return true
	return false


func _spot_taken(p: Vector2, radius: float) -> bool:
	var c := Vector2i(floori(p.x / 2.0), floori(p.y / 2.0))
	for ix in range(c.x - 1, c.x + 2):
		for iz in range(c.y - 1, c.y + 2):
			for o: Vector3 in _occupied.get(Vector2i(ix, iz), []):
				if Vector2(o.x, o.y).distance_to(p) < o.z + radius:
					return true
	return false


func _take_spot(p: Vector2, radius: float) -> void:
	var c := Vector2i(floori(p.x / 2.0), floori(p.y / 2.0))
	if not _occupied.has(c):
		_occupied[c] = []
	(_occupied[c] as Array).append(Vector3(p.x, p.y, radius))


# =============================================================================
# PLACEMENT
# =============================================================================

func _plan_residential_clusters(inst: Dictionary, out: Array[Array]) -> void:
	var lots: Array = []
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Variant in inst.get(key, []):
			if not (r is Array) or (r as Array).size() < 5:
				continue
			var cx: float = float(r[0])
			var cz: float = float(r[1])
			var sx: float = float(r[2])
			var sz: float = float(r[3])
			var area: float = sx * sz
			if area < 34.0 or area > 420.0:
				continue
			var pt := Vector2(cx, cz)
			if not CORE_SQUARE.has_point(pt):
				continue
			if STATION9_LOT.has_point(pt) or FRED_MEYER_LOT.has_point(pt):
				continue
			if HawthorneBelmontNightlife.hero_blocks(Rect2(pt, Vector2.ZERO)):
				stats["rejected_on_hero"] += 1
				continue                        # a landmark has replaced this building
			var yaw: float = float(r[4])
			# Pick the building face nearest a street so the curbside cluster reads as "out for collection".
			var closest_street_vec := _vector_to_nearest_street(pt)
			if closest_street_vec == Vector2.ZERO:
				continue
			lots.append({"cx": cx, "cz": cz, "sx": sx, "sz": sz, "yaw": yaw, "dir": closest_street_vec})
	# Deterministic sort: closest to Station 9 first so those lots get coverage first.
	lots.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var da: float = Vector2(a["cx"], a["cz"]).length_squared()
		var db: float = Vector2(b["cx"], b["cz"]).length_squared()
		return da < db)

	var max_lots: int = 820
	if lots.size() > max_lots:
		lots.resize(max_lots)

	for lot: Dictionary in lots:
		_place_residential_cluster(lot, out)


func _vector_to_nearest_street(p: Vector2) -> Vector2:
	var best_dist: float = 999.0
	var best_vec := Vector2.ZERO
	var n_segs: int = CORE_ROADS.size() / 5
	for si in range(n_segs):
		var base: int = si * 5
		var a := Vector2(CORE_ROADS[base], CORE_ROADS[base + 1])
		var b := Vector2(CORE_ROADS[base + 2], CORE_ROADS[base + 3])
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
		var d: float = p.distance_to(q)
		if d < best_dist and d > 0.01:
			best_dist = d
			best_vec = (q - p).normalized()
	if best_dist > 120.0:
		return Vector2.ZERO
	return best_vec


func _place_residential_cluster(lot: Dictionary, out: Array[Array]) -> void:
	var cx: float = float(lot["cx"])
	var cz: float = float(lot["cz"])
	var sx: float = float(lot["sx"])
	var sz: float = float(lot["sz"])
	var yaw: float = float(lot["yaw"])
	var dir: Vector2 = lot["dir"]

	# Project the OBB face toward the street.
	var u := Vector2(cos(yaw), -sin(yaw))
	var v := Vector2(sin(yaw), cos(yaw))
	var du: float = u.dot(dir)
	var dv: float = v.dot(dir)
	var out_n: Vector2
	var half_depth: float
	var tan_2d: Vector2
	if absf(du) >= absf(dv):
		out_n = u if du >= 0.0 else -u
		half_depth = sx * 0.5
		tan_2d = Vector2(-out_n.y, out_n.x)
	else:
		out_n = v if dv >= 0.0 else -v
		half_depth = sz * 0.5
		tan_2d = Vector2(-out_n.y, out_n.x)

	# Cluster sits ~0.9 m out from the house, beside the driveway / side-yard. Where a neighbour, a porch or a street is in
	# the way it slides along the wall or a little further out, and all three bins have to fit.
	var bin_yaw: float = atan2(-out_n.x, -out_n.y)   # the kit faces local -Z, so this turns the fronts to the street
	var jitter_t: float = (_rng.randf() - 0.5) * 0.25
	var yaw_jitter: float = (_rng.randf() - 0.5) * 0.12
	var types: Array[int] = [TYPE_TRASH, TYPE_RECYCLE, TYPE_GLASS]
	var along: Array[float] = [-0.76, 0.02, 0.76]
	var yaws: Array[float] = [bin_yaw + yaw_jitter, bin_yaw - yaw_jitter * 0.9, bin_yaw + yaw_jitter * 0.6]
	var first_blocker: String = ""
	for d_out: float in [0.90, 0.65, 1.50, 2.20]:
		for slide: float in [0.0, 1.6, -1.6, 3.2, -3.2]:
			var center_2d: Vector2 = Vector2(cx, cz) + out_n * (half_depth + d_out) + tan_2d * (slide + jitter_t)
			var blocker: String = ""
			for i in range(3):
				var p: Vector2 = center_2d + tan_2d * along[i]
				if _spot_taken(p, 0.42):
					blocker = "rejected_overlap"
				else:
					blocker = _footprint_blocker(types[i], p, yaws[i])
				if blocker != "":
					break
			if blocker == "" and _rect_on_road(center_2d, tan_2d, 1.20, 0.55):
				blocker = "rejected_on_road"
			if blocker != "":
				if first_blocker == "":
					first_blocker = blocker
				continue
			for i in range(3):
				var p: Vector2 = center_2d + tan_2d * along[i]
				out.append([types[i], _fit_to_ground(types[i], p, yaws[i], false)])
			for i in range(3):
				_take_spot(center_2d + tan_2d * along[i], 0.42)
			return
	stats[first_blocker] += 1


func _plan_dumpsters(businesses: Array, out: Array[Array]) -> void:
	var placed_count: int = 0
	var dumpster_cap: int = 230
	var placed_cells: Dictionary = {}
	var cell_m: float = 11.0

	for b: Variant in businesses:
		if not (b is Dictionary):
			continue
		var bx: float = float(b.get("x", 9999.0))
		var bz: float = float(b.get("z", 9999.0))
		if absf(bx) > 1700.0 or absf(bz) > 1500.0:
			continue
		var cat: String = str(b.get("category", ""))
		var prefer: bool = cat in ["restaurant", "grocery", "retail", "bar", "cafe", "bakery", "fuel",
								   "auto", "school", "office", "health", "entertainment", "community", "bank"]
		if not prefer:
			if _rng.randf() > 0.55:
				continue

		var pt := Vector2(bx, bz)
		var street_vec: Vector2 = _vector_to_nearest_street(pt)
		if street_vec == Vector2.ZERO:
			continue
		var behind_n: Vector2 = -street_vec
		var tan_2d: Vector2 = Vector2(-behind_n.y, behind_n.x)
		var lateral: float = (_rng.randf() - 0.5) * 3.5

		# Try successively larger "behind-the-shop" offsets so we clear the footprint of every building size.
		var yaw: float = atan2(-street_vec.x, -street_vec.y)
		var placed := false
		var cand := Vector2.ZERO
		var first_blocker: String = ""
		for d_back: float in [4.5, 7.0, 9.5, 12.0, 15.5, 19.0]:
			for slide: float in [0.0, 3.0, -3.0]:
				cand = pt + behind_n * d_back + tan_2d * (lateral + slide)
				var blocker: String = "rejected_overlap" if _spot_taken(cand, 1.2) else _footprint_blocker(TYPE_DUMPSTER, cand, yaw)
				if blocker == "" and _rect_on_road(cand, tan_2d, 1.05, 0.80):
					blocker = "rejected_on_road"
				if blocker == "":
					placed = true
					break
				if first_blocker == "":
					first_blocker = blocker
			if placed:
				break
		if not placed:
			stats[first_blocker] += 1
			continue

		var cell_key := Vector2i(int(floor(cand.x / cell_m)), int(floor(cand.y / cell_m)))
		if placed_cells.has(cell_key):
			continue
		placed_cells[cell_key] = true

		_take_spot(cand, 1.2)
		out.append([TYPE_DUMPSTER, _fit_to_ground(TYPE_DUMPSTER, cand, yaw, false)])
		placed_count += 1
		if placed_count >= dumpster_cap:
			break


## Seats a bin on the ground under its own feet: base flat on a slope, or upright on the high side where the ground steps.
## `solid` measures the Layer-1 colliders, which only exist once physics runs; otherwise, or where no ray lands, the DEM.
func _fit_to_ground(bin_type: int, p: Vector2, yaw: float, solid: bool) -> Transform3D:
	var foot: Rect2 = _foot_rects[bin_type]
	var upright := Basis(Vector3.UP, yaw)
	var c: Array[Vector3] = []
	for corner: Vector2 in [foot.position, Vector2(foot.end.x, foot.position.y), foot.end, Vector2(foot.position.x, foot.end.y)]:
		var w: Vector3 = upright * Vector3(corner.x, 0.0, corner.y)
		w.x += p.x
		w.z += p.y
		w.y = _wd.sample_height(w.x, w.z)
		if solid:
			var hit: Dictionary = _ground_ray(w, 1.5, 2.5)
			if not hit.is_empty():
				w.y = (hit["position"] as Vector3).y
		c.append(w)
	var n: Vector3 = (c[2] - c[0]).cross(c[1] - c[3]).normalized()
	if n.y < 0.0:
		n = -n
	var uneven: float = absf((c[0].y + c[2].y) - (c[1].y + c[3].y)) * 0.5
	var base_y: float = _mesh_aabb[bin_type].position.y
	if uneven > MAX_BASE_UNEVEN_M or n.y < cos(deg_to_rad(MAX_BASE_TILT_DEG)):
		var top: float = maxf(maxf(c[0].y, c[1].y), maxf(c[2].y, c[3].y))
		return Transform3D(upright, Vector3(p.x, top - base_y, p.y))
	var mid: Vector3 = (c[0] + c[1] + c[2] + c[3]) * 0.25
	var y: float = mid.y - (n.x * (p.x - mid.x) + n.z * (p.y - mid.z)) / n.y
	return Transform3D(Basis(Quaternion(Vector3.UP, n)) * upright, Vector3(p.x, y, p.y) - n * base_y)


func _ground_ray(from: Vector3, up: float, down: float) -> Dictionary:
	if not is_inside_tree():
		return {}
	var space := get_world_3d().direct_space_state
	if space == null:
		return {}
	return space.intersect_ray(PhysicsRayQueryParameters3D.create(from + Vector3.UP * up, from + Vector3.DOWN * down, GROUND_MASK))


## Re-seats a standing bin on the colliders. Cheap, and a no-op for anything that has been knocked over or has melted.
func _settle_standing_bin(bi: BinInstance) -> void:
	if bi.is_knocked or bi.is_slumped:
		return
	var xf: Transform3D = _fit_to_ground(bi.bin_type, Vector2(bi.home_pos.x, bi.home_pos.z), bi.yaw, true)
	if xf.origin.distance_squared_to(bi.pos) < 1e-6 and xf.basis.y.distance_squared_to(bi.original_basis.y) < 1e-6:
		return
	bi.pos = xf.origin
	bi.home_pos = xf.origin
	bi.original_basis = xf.basis
	_set_intact_transform(bi)


func _register_bin(bin_type: int, xf: Transform3D) -> BinInstance:
	var bi := BinInstance.new()
	bi.index = _bins.size()
	bi.bin_type = bin_type
	bi.pos = xf.origin
	bi.home_pos = xf.origin
	bi.yaw = atan2(xf.basis.z.x, xf.basis.z.z)
	bi.original_basis = xf.basis
	_bins.append(bi)
	return bi


# =============================================================================
# RADIANT HEAT / FIRE EXPOSURE API
# =============================================================================

func apply_radiant_heat(fire_pos: Vector3, hrr_kw: float, delta: float) -> Array[Dictionary]:
	var events: Array[Dictionary] = []
	if _bins.is_empty() or hrr_kw <= 0.0 or delta <= 0.0:
		return events
	var max_dist2: float = RADIANT_MAX_M * RADIANT_MAX_M
	var four_pi: float = 4.0 * PI
	for i in range(_bins.size()):
		var bi: BinInstance = _bins[i]
		var dp: Vector3 = bi.pos - fire_pos
		var d2: float = dp.length_squared()
		if d2 > max_dist2 or d2 < 0.04:
			continue
		var d: float = sqrt(d2)
		# q''(d) = 0.35 * HRR_kw / (4 pi d^2), in kW/m^2
		var q: float = 0.35 * hrr_kw / maxf(four_pi * d2, 1e-3)
		if q < MELT_THRESHOLD_KWM2:
			continue
		# Dumpsters are steel -> do not melt; only the HDPE roll-carts/Curby bin do.
		if bi.bin_type == TYPE_DUMPSTER:
			continue
		var prev: float = bi.melt_progress
		var exposure: float = (q - MELT_THRESHOLD_KWM2) / maxf(IGNITE_THRESHOLD_KWM2 - MELT_THRESHOLD_KWM2, 0.01)
		var rate: float = HEAT_RATE + clampf(exposure, 0.0, 2.5) * 0.85
		bi.melt_progress = clampf(bi.melt_progress + rate * delta, 0.0, 1.0)
		_refresh_bin_visual(bi, q)
		if prev < 0.15 and bi.melt_progress >= 0.15:
			events.append({"bin_index": i, "stage": "warping", "melt": bi.melt_progress, "q": q})
			stats["melting"] += 1
		if prev < 0.60 and bi.melt_progress >= 0.60:
			events.append({"bin_index": i, "stage": "slumped", "melt": bi.melt_progress, "q": q})
			stats["slumped"] += 1
		if prev < 0.95 and bi.melt_progress >= 0.95 and q >= IGNITE_THRESHOLD_KWM2 and _burning_indices.size() < MAX_BURNING_BINS:
			bi.is_burning = true
			_burning_indices.append(i)
			events.append({"bin_index": i, "stage": "ignited", "melt": bi.melt_progress, "q": q})
			stats["burning"] += 1
	return events


func cool_bins_at(water_pos: Vector3, radius_m: float = 3.0, delta: float = 0.05) -> int:
	var r2: float = radius_m * radius_m
	var n: int = 0
	var surviving_burning: Array[int] = []
	for i in range(_bins.size()):
		var bi: BinInstance = _bins[i]
		if (bi.pos - water_pos).length_squared() > r2:
			continue
		if bi.melt_progress <= 0.0 and not bi.is_burning:
			continue
		bi.melt_progress = maxf(0.0, bi.melt_progress - COOL_RATE * delta)
		if bi.is_burning and bi.melt_progress < 0.80:
			bi.is_burning = false
		n += 1
		_refresh_bin_visual(bi, 0.0)
	for idx: int in _burning_indices:
		if _bins[idx].is_burning:
			surviving_burning.append(idx)
	_burning_indices = surviving_burning
	return n


## Engine 9 (or anything its size) driving through: every bin under `radius_m` of its centre, or touched by its hull, is
## thrown clear as a rigid body. Returns how many went over for the first time.
func knock_bins_near(vehicle_pos: Vector3, vehicle_vel: Vector3, radius_m: float = 2.6) -> int:
	if not is_inside_tree():
		return 0
	var vel := Vector3(vehicle_vel.x, 0.0, vehicle_vel.z)
	var speed: float = vel.length()
	var fwd: Vector3 = vel / speed if speed > 0.2 else Vector3.ZERO
	var n: int = 0
	for bi: BinInstance in _bins:
		var dp: Vector3 = bi.pos - vehicle_pos
		if absf(dp.x) > 8.0 or absf(dp.z) > 8.0 or absf(dp.y) > 3.0 or bi.is_slumped:
			continue
		dp.y = 0.0
		var steel: bool = bi.bin_type == TYPE_DUMPSTER
		if steel and speed < DUMPSTER_KNOCK_MPS:
			continue
		var reach: float = 1.0 if steel else 0.45
		var ahead: float = dp.dot(fwd)
		var side: Vector3 = dp - fwd * ahead
		var touching: bool = fwd != Vector3.ZERO and absf(ahead) < VEHICLE_HALF_L + reach + speed * 0.05 \
			and side.length() < VEHICLE_HALF_W + reach
		if not touching and (steel or bi.is_knocked or dp.length() > radius_m):
			continue
		# Along with the vehicle and out of its way, or straight off it when it is barely moving.
		var dir: Vector3 = dp if fwd == Vector3.ZERO else fwd + side.normalized() * 0.55
		var launch: float = clampf(speed * 1.1, 1.6, 12.0) * (0.45 if steel else 1.0)
		if bi.is_knocked:
			if bi.body.linear_velocity.dot(fwd) < speed * 0.5:
				_launch_bin(bi, dir, launch)
			continue
		_tumble_bin(bi, dir, launch)
		n += 1
	return n


func reset_all() -> void:
	# Despawn any tumbled RigidBody3D bins before we restore intact MultiMesh slots.
	for rb: RigidBody3D in _tumbled_bins.values():
		if is_instance_valid(rb):
			rb.free()
	_tumbled_bins.clear()
	_tumble_still_s.clear()
	for bi: BinInstance in _bins:
		bi.melt_progress = 0.0
		bi.is_burning = false
		bi.is_knocked = false
		bi.body = null
		bi.pos = bi.home_pos
		_refresh_bin_visual(bi, 0.0)
	_burning_indices.clear()
	_restream = true
	stats["melting"] = 0
	stats["slumped"] = 0
	stats["burning"] = 0
	stats["knocked"] = 0


func get_stats() -> Dictionary:
	return stats.duplicate()


# =============================================================================
# VISUAL SWAP (intact MultiMesh slot <-> slumped MultiMesh slot)
# =============================================================================

func _refresh_bin_visual(bi: BinInstance, heat_flux_kw: float) -> void:
	var slump_mm: MultiMesh = _melted_mm
	var want_slumped: bool = bi.melt_progress >= 0.60 and bi.bin_type != TYPE_DUMPSTER
	if want_slumped and not bi.is_slumped:
		_release_bin_shape(bi.index)
		if bi.body != null:                 # a knocked-over cart melts where it lies
			bi.body.freeze = true
			bi.body.collision_layer = 0
			bi.body.visible = false
			_tumble_still_s.erase(bi.index)
		# Claim a slot in the melted pool.
		var slot: int = _find_free_slump_slot(slump_mm)
		if slot < 0:
			# Pool exhausted: fall back to just collapsing the intact slot (keeps the bin off-screen).
			_hide_intact_slot(bi)
			bi.is_slumped = true
			return
		bi.slumped_mm_index = slot
		var xf_slump := Transform3D(bi.original_basis, bi.pos)
		if bi.body != null:
			xf_slump = _fit_to_ground(bi.bin_type, Vector2(bi.pos.x, bi.pos.z), bi.yaw, true)
		xf_slump.basis = xf_slump.basis.scaled_local(SLUMP_SCALE[bi.bin_type])
		slump_mm.set_instance_transform(slot, xf_slump)
		_melted_node.visible = true
		_hide_intact_slot(bi)
		bi.is_slumped = true
		return

	if not want_slumped and bi.is_slumped:
		# Restore the intact slot.
		if bi.slumped_mm_index >= 0:
			slump_mm.set_instance_transform(bi.slumped_mm_index, Transform3D(Basis().scaled(Vector3.ZERO), Vector3.ZERO))
			bi.slumped_mm_index = -1
		bi.is_slumped = false
		_restream = true
		if bi.body != null:
			bi.body.visible = true
			bi.body.collision_layer = TUMBLE_LAYER
			_wake_bin(bi)
		_set_intact_transform(bi)
		return

	if bi.is_slumped:
		return

	_set_intact_transform(bi)


func _set_intact_transform(bi: BinInstance) -> void:
	if bi.body != null:                     # the rigid body draws it; showing the slot too would stand it back up
		_hide_intact_slot(bi)
		return
	# Warp/droop the intact roll-cart as it melts from 0 .. 0.60. It leans by shearing, so the base stays flat on the ground.
	var t: float = clampf(bi.melt_progress / 0.60, 0.0, 1.0)
	var basis: Basis = bi.original_basis.scaled_local(Vector3(lerpf(1.0, 1.10, t), lerpf(1.0, 0.85, t), lerpf(1.0, 1.10, t)))
	var lean := Vector3(-cos(bi.yaw * 1.7), 0.0, sin(bi.yaw * 1.7))
	basis.y += lean * basis.y.length() * tan(deg_to_rad(14.0)) * t
	bi.mm.set_instance_transform(bi.mm_index, Transform3D(basis, bi.pos))


func _hide_intact_slot(bi: BinInstance) -> void:
	bi.mm.set_instance_transform(bi.mm_index, Transform3D(Basis().scaled(Vector3.ZERO), bi.pos))


func _find_free_slump_slot(slump_mm: MultiMesh) -> int:
	for i in range(slump_mm.instance_count):
		var xf: Transform3D = slump_mm.get_instance_transform(i)
		if xf.basis.x.length_squared() < 1e-6:
			return i
	# Grow the pool on demand if we run out.
	var old: int = slump_mm.instance_count
	slump_mm.instance_count = old + 32
	for i in range(old, old + 32):
		slump_mm.set_instance_transform(i, Transform3D(Basis().scaled(Vector3.ZERO), Vector3.ZERO))
	return old


# =============================================================================
# V15 SOLID COLLISION STREAMING + PUSH-OVER PHYSICS
# =============================================================================

func _ensure_static_collider_body() -> void:
	if _static_collider_body != null and is_instance_valid(_static_collider_body):
		return
	_static_collider_body = StaticBody3D.new()
	_static_collider_body.name = "BinColliders_Layer5"
	_static_collider_body.collision_layer = TUMBLE_LAYER
	_static_collider_body.collision_mask = 0
	add_child(_static_collider_body)


func _actor_world_pos() -> Vector3:
	var vp := get_viewport()
	if vp != null:
		var cam := vp.get_camera_3d()
		if cam != null and is_instance_valid(cam):
			return cam.global_position
	var p := _player_node()
	return p.global_position if p != null else Vector3(INF, 0.0, INF)


func _player_node() -> Node3D:
	return get_tree().get_first_node_in_group(&"touch_player") as Node3D


## The feet that can shove a bin. The chase camera trails metres behind them, so it only stands in where there is no player.
func _pusher_feet() -> Vector3:
	var p := _player_node()
	if p != null:
		return p.global_position if p.is_visible_in_tree() else Vector3(INF, 0.0, INF)
	var eye := _actor_world_pos()
	return eye - Vector3(0.0, 1.65, 0.0)


func _physics_process(delta: float) -> void:
	if _bins.is_empty():
		return
	_sweep_ground()
	_tick_tumbled(delta)

	var actor := _actor_world_pos()
	if actor.x != INF:
		if _restream or _last_actor_pos.distance_to(actor) > 1.0:
			_restream = false
			_stream_bin_colliders(actor)
			_last_actor_pos = actor

	# Push-over triggers only when the firefighter is actually moving.
	var feet := _pusher_feet()
	if feet.x != INF and _pusher_prev_pos.x != INF and delta > 0.0:
		_process_push_over(feet, (feet - _pusher_prev_pos) / delta)
	_pusher_prev_pos = feet


## Refines the DEM fit of every bin against the Layer-1 colliders, a slice per tick, starting on the first tick.
func _sweep_ground() -> void:
	if _ground_cursor >= _bins.size():
		return
	var stop: int = mini(_ground_cursor + GROUND_SWEEP_PER_TICK, _bins.size())
	while _ground_cursor < stop:
		_settle_standing_bin(_bins[_ground_cursor])
		_ground_cursor += 1


func _release_bin_shape(idx: int) -> void:
	# Freed at once: a shape that outlived this call would overlap the rigid body taking its place and fling it.
	if _active_bin_shapes.has(idx):
		(_active_bin_shapes[idx] as CollisionShape3D).free()
		_active_bin_shapes.erase(idx)


func _stream_bin_colliders(actor: Vector3) -> void:
	_ensure_static_collider_body()
	var free2: float = COLLIDER_FREE_M * COLLIDER_FREE_M
	# 1) Release bins that have drifted past the free radius.
	for idx: int in _active_bin_shapes.keys():
		var dp: Vector3 = _bins[idx].pos - actor
		if dp.x * dp.x + dp.z * dp.z > free2:
			_release_bin_shape(idx)

	# 2) Add new near colliders up to the hard cap.
	var budget: int = MAX_ACTIVE_COLLIDERS - _active_bin_shapes.size()
	if budget <= 0:
		return
	var active2: float = COLLIDER_STREAM_M * COLLIDER_STREAM_M
	var candidates: Array = []
	for bi: BinInstance in _bins:
		if bi.is_slumped or bi.is_knocked or _active_bin_shapes.has(bi.index):
			continue
		var dp: Vector3 = bi.pos - actor
		var d2: float = dp.x * dp.x + dp.z * dp.z
		if d2 <= active2:
			candidates.append([d2, bi.index])
	candidates.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) < float(b[0]))
	for n in range(mini(budget, candidates.size())):
		var bi: BinInstance = _bins[int(candidates[n][1])]
		_settle_standing_bin(bi)            # ramps and slabs stream in with the buildings, after the first sweep
		var cs := CollisionShape3D.new()
		cs.shape = _shared_bin_box_shapes[bi.bin_type]
		cs.transform = Transform3D(bi.original_basis, bi.pos) * Transform3D(Basis(), _mesh_aabb[bi.bin_type].get_center())
		_static_collider_body.add_child(cs)
		_active_bin_shapes[bi.index] = cs


func _process_push_over(feet: Vector3, velocity: Vector3) -> void:
	velocity.y = 0.0
	var speed: float = velocity.length()
	if speed < PUSH_MIN_SPEED_MPS or speed > PUSH_MAX_SPEED_MPS:
		return
	for idx: int in _active_bin_shapes.keys() + _tumbled_bins.keys():
		var bi: BinInstance = _bins[idx]
		if bi.bin_type == TYPE_DUMPSTER or bi.is_slumped:
			continue
		var at: Vector3 = _bin_center(bi)
		var dp: Vector3 = at - feet
		if dp.y < -0.5 or dp.y > 1.8:       # on a roof or a porch above it
			continue
		dp.y = 0.0
		if dp.length_squared() > PUSH_CONTACT_M * PUSH_CONTACT_M or dp.dot(velocity) <= 0.0:
			continue
		if bi.is_knocked:                   # already down: a boot slides it along
			if bi.body.linear_velocity.length() < 0.5:
				_wake_bins_near(bi.pos)
				_wake_bin(bi)
				bi.body.apply_central_impulse(dp.normalized() * minf(speed * 0.5, 1.6) * bi.body.mass)
		else:
			_tip_bin_to_rigidbody(idx, feet, speed)


func _bin_center(bi: BinInstance) -> Vector3:
	var c: Vector3 = _mesh_aabb[bi.bin_type].get_center()
	return bi.body.global_transform * c if bi.body != null else bi.pos + bi.original_basis * c


## A firefighter shoulders a bin over, away from `actor`.
func _tip_bin_to_rigidbody(idx: int, actor: Vector3, actor_speed: float) -> void:
	var bi: BinInstance = _bins[idx]
	if not bi.is_knocked:
		_tumble_bin(bi, bi.pos - actor, clampf(actor_speed * 0.7, 1.0, 3.5))


## Swaps a standing bin for a RigidBody3D in exactly the same place and sends it over towards `dir`.
## The body's origin is the base of the bin, like the mesh; the hull carries the real centre of mass.
func _tumble_bin(bi: BinInstance, dir: Vector3, speed: float) -> void:
	_settle_standing_bin(bi)
	_release_bin_shape(bi.index)

	var rb := RigidBody3D.new()
	rb.name = "TumbledBin_%d" % bi.index
	rb.collision_layer = TUMBLE_LAYER
	rb.collision_mask = TUMBLE_MASK
	rb.mass = BIN_MASS_KG[bi.bin_type]
	rb.physics_material_override = _bin_physics_material
	rb.linear_damp = BIN_LINEAR_DAMP
	rb.angular_damp = BIN_ANGULAR_DAMP
	rb.continuous_cd = true
	rb.freeze_mode = RigidBody3D.FREEZE_MODE_STATIC
	var col := CollisionShape3D.new()
	col.shape = _hull_shapes[bi.bin_type]
	rb.add_child(col)
	var mi := MeshInstance3D.new()
	mi.mesh = _meshes[bi.bin_type]
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = BIN_CULL_M
	mi.visibility_range_end_margin = BIN_CULL_MARGIN_M
	rb.add_child(mi)
	rb.transform = Transform3D(bi.original_basis, bi.pos + Vector3.UP * SPAWN_CLEARANCE_M)
	add_child(rb)

	bi.body = rb
	bi.is_knocked = true
	_tumbled_bins[bi.index] = rb
	_hide_intact_slot(bi)
	stats["knocked"] += 1
	_launch_bin(bi, dir, speed)


func _launch_bin(bi: BinInstance, dir: Vector3, speed: float) -> void:
	_wake_bins_near(bi.pos)
	_wake_bin(bi)
	dir.y = 0.0
	dir = dir.normalized() if dir.length_squared() > 1e-4 else Vector3.FORWARD
	var steel: bool = bi.bin_type == TYPE_DUMPSTER
	var lift: float = 0.0 if steel else minf(0.25 * speed, 1.2)
	bi.body.linear_velocity = dir * speed + Vector3.UP * lift
	# Over its leading edge. A cart needs about 2 rad/s to pass its balance point; a dumpster only slews.
	var topple: float = 0.0 if steel else clampf(3.2 + speed * 0.35, 3.2, 7.0)
	bi.body.angular_velocity = Vector3.UP.cross(dir) * topple + Vector3.UP * _rng.randf_range(-0.8, 0.8)


func _wake_bin(bi: BinInstance) -> void:
	bi.body.freeze = false
	bi.body.sleeping = false
	_tumble_still_s[bi.index] = 0.0


## Anything lying against a bin that is about to move may have been leaning on it.
func _wake_bins_near(p: Vector3) -> void:
	for idx: int in _tumbled_bins.keys():
		var bi: BinInstance = _bins[idx]
		if bi.body.freeze and not bi.is_slumped and bi.pos.distance_squared_to(p) < 4.0:
			_wake_bin(bi)


## Keeps every moving bin above the ground, and freezes it in the pose it came to rest in.
## Runs after the last physics step has reached the nodes and before the frame is drawn, so a correction is never seen late.
func _tick_tumbled(delta: float) -> void:
	for idx: int in _tumble_still_s.keys():
		var bi: BinInstance = _bins[idx]
		var rb: RigidBody3D = bi.body
		var gap: float = _ground_gap(bi)
		if gap < -SINK_TOLERANCE_M:
			rb.global_position.y -= gap
			rb.linear_velocity.y = maxf(rb.linear_velocity.y, 0.0)
			gap = 0.0
		var c: Vector3 = _bin_center(bi)
		bi.pos = Vector3(c.x, _lowest_y(bi) - gap, c.z)
		if rb.linear_velocity.length() > REST_SPEED_MPS or rb.angular_velocity.length() > REST_SPIN_RPS:
			_tumble_still_s[idx] = 0.0
			continue
		_tumble_still_s[idx] = float(_tumble_still_s[idx]) + delta
		if float(_tumble_still_s[idx]) < REST_TIME_S:
			continue
		if gap > REST_GAP_M and not _touches_ground(bi):
			# Propped on a car or another bin. Whatever holds it up can leave, so it stays live and awake until it is down.
			rb.can_sleep = false
			_tumble_still_s[idx] = 0.0
			continue
		if gap < 0.0:                       # the solver tolerates up to 2 cm of overlap; the eye does not
			rb.global_position.y -= gap
		rb.can_sleep = true
		rb.freeze = true
		_tumble_still_s.erase(idx)


## Whether any corner rests on Layer 1. A bin lying across the edge of a slab does, though its lowest corner hangs clear.
func _touches_ground(bi: BinInstance) -> bool:
	var xf: Transform3D = bi.body.global_transform
	for v: Vector3 in _hull_points[bi.bin_type]:
		if not _ground_ray(xf * v, REST_GAP_M, REST_GAP_M).is_empty():
			return true
	return false


func _lowest_y(bi: BinInstance) -> float:
	var xf: Transform3D = bi.body.global_transform
	var low: float = INF
	for v: Vector3 in _hull_points[bi.bin_type]:
		low = minf(low, (xf * v).y)
	return low


## Height of the bin's deepest point over the ground straight below it; negative when it is in the ground.
func _ground_gap(bi: BinInstance) -> float:
	var xf: Transform3D = bi.body.global_transform
	# On a slope the deepest point is not the lowest one, so measure against the plane under the middle first.
	var c: Vector3 = _bin_center(bi)
	var hit: Dictionary = _ground_ray(c, 0.5, 6.0)
	var n: Vector3 = hit["normal"] if not hit.is_empty() else Vector3.UP
	var deep := Vector3.ZERO
	var best: float = INF
	for v: Vector3 in _hull_points[bi.bin_type]:
		var w: Vector3 = xf * v
		var d: float = w.dot(n)
		if d < best:
			best = d
			deep = w
	var dem: float = _wd.sample_height(deep.x, deep.z)
	hit = _ground_ray(deep, 1.0, 6.0)
	if hit.is_empty():
		# Nothing below: either right through the terrain, or there is no collider here at all.
		return deep.y - dem
	var ground: float = (hit["position"] as Vector3).y
	if ground - deep.y > 0.35 and ground - dem > 0.35:
		return 0.0                          # poking into the side of a raised slab; the solver pushes it back out
	return deep.y - ground
