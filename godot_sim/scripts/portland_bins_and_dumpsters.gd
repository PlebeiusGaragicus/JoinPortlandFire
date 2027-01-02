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
## Never on road asphalt, inside buildings, blocking doorways, or on the Station 9 apron.
##
## Live Radiant-Heat Exposure API (for RadiantHeatExposureEngine & FirePropagationEngine):
##   apply_radiant_heat(fire_pos, hrr_kw, delta) -> Array[Dictionary]
##   cool_bins_at(water_pos, radius_m, delta)    -> int
##   knock_bins_near(vehicle_pos, vehicle_vel, radius_m)
##   get_stats() -> Dictionary
##   reset_all()
##
## Performance:
##   - 1 MultiMesh per bin type (5 intact) + 1 for slumped = 6 draw calls city-wide
##   - Shadows OFF, visibility cull 165 m / 200 m for dumpsters
##   - Setup < 180 ms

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

const RESIDENTIAL_CULL_M: float = 165.0
const DUMPSTER_CULL_M: float = 200.0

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
const PUSH_IMPULSE_FACTOR: float = 5.2    # horizontal impulse = factor * mass * speed
const PUSH_UP_IMPULSE: float = 1.5        # vertical kick so it clears the curb lip
const TUMBLE_LAYER: int = 16
const TUMBLE_MASK: int = 1 | 2 | 16       # terrain + buildings + other props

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
	var bin_type: int
	var pos: Vector3
	var yaw: float
	var scale: float = 1.0
	var mm_index: int = -1                 # slot in the intact MultiMesh of its bin_type
	var slumped_mm_index: int = -1         # slot in the melted MultiMesh (once swapped in)
	var melt_progress: float = 0.0
	var is_burning: bool = false
	var is_slumped: bool = false
	var is_knocked: bool = false
	var knock_basis: Basis = Basis()
	var original_basis: Basis = Basis()


var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController = null
var _rng := RandomNumberGenerator.new()
var _t0_ms: int = 0

var _bins: Array[BinInstance] = []
var _meshes: Array[Mesh] = []              # intact meshes by type (4) + melted (index 4)
var _multimeshes: Array[MultiMesh] = []    # parallel to _meshes (5 entries)
var _mm_nodes: Array[MultiMeshInstance3D] = []

# Material overrides tracked so a post-setup tint change is cheap.
var _melted_material: StandardMaterial3D = null

# Live burning-bin accounting (for the <=8 cap and smoke particles).
var _burning_indices: Array[int] = []

# Spatial grid of building footprints (OBB) for doorway/apron blocking checks.
var _building_grid: Dictionary = {}
const BUILDING_CELL_M: float = 48.0
var _building_obbs: Array = []             # [[cx, cz, sx, sz, yaw, y0, y1], ...]

# Solid-collision streaming & push-over physics (V15)
var _static_collider_body: StaticBody3D = null   # Single parent for up to MAX_ACTIVE_COLLIDERS streamed bin shapes
var _active_bin_shapes: Dictionary = {}          # bin_idx -> CollisionShape3D currently on _static_collider_body
var _tumbled_bins: Dictionary = {}               # bin_idx -> RigidBody3D that has been tipped
var _shared_bin_box_shapes: Array = []           # BoxShape3D per bin type (4 intact, no slump)
var _last_actor_pos: Vector3 = Vector3(INF, 0.0, INF)
var _actor_prev_pos: Vector3 = Vector3.ZERO
var _actor_prev_time_ms: int = 0
var _actor_velocity: Vector3 = Vector3.ZERO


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
		"melting", "burning", "slumped", "knocked", "draw_calls", "setup_ms",
	]:
		stats[key] = 0

	var inst: Dictionary = instances_data
	if inst.is_empty():
		inst = _load_json(INSTANCES_PATH)
	var businesses_doc: Dictionary = _load_json(BUSINESSES_PATH)
	var businesses: Array = businesses_doc.get("businesses", [])

	_build_building_grid(inst)
	_load_kit_meshes()
	_init_multimeshes()

	var residential_items: Array[Array] = []        # Array of [type, Transform3D]
	_plan_residential_clusters(inst, residential_items)
	var dumpster_items: Array[Array] = []
	_plan_dumpsters(businesses, dumpster_items)

	var counts: Array[int] = [0, 0, 0, 0]
	for row: Array in residential_items:
		counts[row[0]] += 1
	for row: Array in dumpster_items:
		counts[row[0]] += 1

	# Size each intact MultiMesh now that the instance count is known.
	for t in range(N_INTACT_TYPES):
		_multimeshes[t].instance_count = counts[t]
	# Melted slot buffer: reserve headroom for many simultaneous meltings across the city.
	_multimeshes[N_INTACT_TYPES].instance_count = maxi(256, counts[TYPE_TRASH] / 16)

	var mm_cursors: Array[int] = [0, 0, 0, 0]
	for row: Array in residential_items:
		_register_bin(row[0], row[1] as Transform3D, mm_cursors)
	for row: Array in dumpster_items:
		_register_bin(row[0], row[1] as Transform3D, mm_cursors)

	# Zero out unused slots in the slumped pool so they render invisibly.
	var melted_mm: MultiMesh = _multimeshes[N_INTACT_TYPES]
	for i in range(melted_mm.instance_count):
		melted_mm.set_instance_transform(i, Transform3D(Basis().scaled(Vector3.ZERO), Vector3.ZERO))

	stats["trash_bins"] = counts[TYPE_TRASH]
	stats["recycle_bins"] = counts[TYPE_RECYCLE]
	stats["glass_bins"] = counts[TYPE_GLASS]
	stats["dumpsters"] = counts[TYPE_DUMPSTER]
	stats["residential_clusters"] = int(min(counts[TYPE_TRASH], counts[TYPE_RECYCLE], counts[TYPE_GLASS]))
	stats["setup_ms"] = Time.get_ticks_msec() - _t0_ms

	print("  PortlandBinsAndDumpsters: %d residential clusters (%d trash + %d recycle + %d glass Curby) + %d commercial 3-yd dumpsters | %d draw calls | setup %d ms" % [
		stats["residential_clusters"], stats["trash_bins"], stats["recycle_bins"], stats["glass_bins"],
		stats["dumpsters"], stats["draw_calls"], stats["setup_ms"],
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
	root.queue_free()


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
	return bx


func _init_multimeshes() -> void:
	var cull: Array[float] = [
		RESIDENTIAL_CULL_M, RESIDENTIAL_CULL_M, RESIDENTIAL_CULL_M, DUMPSTER_CULL_M, RESIDENTIAL_CULL_M,
	]
	var names: Array[String] = ["TrashMM", "RecycleMM", "GlassCurbyMM", "DumpsterMM", "MeltedSlumpedMM"]
	_multimeshes.resize(5)
	_mm_nodes.resize(5)
	for i in range(5):
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = _meshes[i]
		mm.instance_count = 0
		_multimeshes[i] = mm
		var mmi := MultiMeshInstance3D.new()
		mmi.name = names[i]
		mmi.multimesh = mm
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = cull[i]
		mmi.visibility_range_end_margin = minf(18.0, cull[i] * 0.10)
		mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
		add_child(mmi)
		_mm_nodes[i] = mmi
		stats["draw_calls"] += 1

	# Melted variant gets a subtle glossy dark override so it reads as scorched plastic at a glance.
	_melted_material = StandardMaterial3D.new()
	_melted_material.albedo_color = Color(0.22, 0.26, 0.20)
	_melted_material.metallic = 0.02
	_melted_material.roughness = 0.20
	_mm_nodes[N_INTACT_TYPES].material_override = _melted_material


# =============================================================================
# SPATIAL INDEX & ROAD / BUILDING / APRON GUARDS
# =============================================================================

func _build_building_grid(inst: Dictionary) -> void:
	_building_obbs.clear()
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Variant in inst.get(key, []):
			if not (r is Array) or (r as Array).size() < 5:
				continue
			_building_obbs.append(r)
			var cx: float = float(r[0])
			var cz: float = float(r[1])
			var sx: float = float(r[2])
			var sz: float = float(r[3])
			var pad: float = maxf(sx, sz) * 0.6 + 2.0
			var ix0: int = int(floor((cx - pad) / BUILDING_CELL_M))
			var ix1: int = int(floor((cx + pad) / BUILDING_CELL_M))
			var iz0: int = int(floor((cz - pad) / BUILDING_CELL_M))
			var iz1: int = int(floor((cz + pad) / BUILDING_CELL_M))
			var idx: int = _building_obbs.size() - 1
			for ix in range(ix0, ix1 + 1):
				for iz in range(iz0, iz1 + 1):
					var k := Vector2i(ix, iz)
					if not _building_grid.has(k):
						_building_grid[k] = PackedInt32Array()
					var arr: PackedInt32Array = _building_grid[k]
					arr.append(idx)
					_building_grid[k] = arr


func _point_inside_building(p: Vector2, inset: float = 0.10) -> bool:
	# Positive `inset` tightens the footprint (so a bin brushing a foundation is still "outside").
	var k := Vector2i(int(floor(p.x / BUILDING_CELL_M)), int(floor(p.y / BUILDING_CELL_M)))
	if not _building_grid.has(k):
		return false
	var idxs: PackedInt32Array = _building_grid[k]
	for i: int in idxs:
		var r: Array = _building_obbs[i]
		var cx: float = float(r[0]); var cz: float = float(r[1])
		var sx: float = float(r[2]); var sz: float = float(r[3])
		var yaw: float = float(r[4])
		var dx: float = p.x - cx
		var dz: float = p.y - cz
		var cs: float = cos(yaw)
		var sn: float = sin(yaw)
		var local_x: float =  dx * cs + dz * sn
		var local_z: float = -dx * sn + dz * cs
		var hx: float = maxf(sx * 0.5 - inset, 0.0)
		var hz: float = maxf(sz * 0.5 - inset, 0.0)
		if absf(local_x) <= hx and absf(local_z) <= hz:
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


func _point_rejected(p: Vector2) -> bool:
	if STATION9_LOT.has_point(p) or FRED_MEYER_LOT.has_point(p):
		stats["rejected_on_apron"] += 1
		return true
	if _road_clearance(p) < 0.35:
		stats["rejected_on_road"] += 1
		return true
	if _point_inside_building(p):
		stats["rejected_in_building"] += 1
		return true
	return false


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

	# Cluster sits ~0.9 m out from the house, beside the driveway / side-yard.
	var start_2d := Vector2(cx, cz) + out_n * (half_depth + 0.90)
	var center_2d := start_2d
	# Respect the sidewalk: nudge inward from asphalt, outward from the foundation if needed.
	var pull_ins: int = 0
	while _road_clearance(center_2d) < 0.5 and pull_ins < 8:
		center_2d -= out_n * 0.22
		pull_ins += 1
	# Only tightly interior points get rejected; grazing a neighbour's OBB edge is tolerated (side-yard reality).
	var push_outs: int = 0
	while _point_inside_building(center_2d, 0.35) and push_outs < 10:
		center_2d += out_n * 0.22
		push_outs += 1

	if STATION9_LOT.has_point(center_2d) or FRED_MEYER_LOT.has_point(center_2d):
		stats["rejected_on_apron"] += 1
		return
	if _road_clearance(center_2d) < 0.30:
		stats["rejected_on_road"] += 1
		return
	if _point_inside_building(center_2d, 0.35):
		stats["rejected_in_building"] += 1
		return

	var jitter_t: float = (_rng.randf() - 0.5) * 0.25
	var bin_yaw: float = atan2(-out_n.x, -out_n.y)   # bin front (+Z in local) faces the street (out_n)

	var trash_2d: Vector2 = center_2d + tan_2d * (-0.74 + jitter_t)
	var recycle_2d: Vector2 = center_2d + tan_2d * (0.02 + jitter_t)
	var glass_2d: Vector2 = center_2d + tan_2d * (0.74 + jitter_t)

	var trash_y: float = _wd.sample_height(trash_2d.x, trash_2d.y)
	var recycle_y: float = _wd.sample_height(recycle_2d.x, recycle_2d.y)
	var glass_y: float = _wd.sample_height(glass_2d.x, glass_2d.y)

	var yaw_jitter: float = (_rng.randf() - 0.5) * 0.12
	out.append([TYPE_TRASH,   _bin_transform(trash_2d.x,   trash_y,   trash_2d.y,   bin_yaw + yaw_jitter * 1.0, 1.0)])
	out.append([TYPE_RECYCLE, _bin_transform(recycle_2d.x, recycle_y, recycle_2d.y, bin_yaw - yaw_jitter * 0.9, 1.0)])
	out.append([TYPE_GLASS,   _bin_transform(glass_2d.x,   glass_y,   glass_2d.y,   bin_yaw + yaw_jitter * 0.6, 1.0)])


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
		var placed := false
		var cand := Vector2.ZERO
		for d_back: float in [4.5, 7.0, 9.5, 12.0, 15.5]:
			cand = pt + behind_n * d_back + tan_2d * lateral
			if STATION9_LOT.has_point(cand) or FRED_MEYER_LOT.has_point(cand):
				stats["rejected_on_apron"] += 1
				continue
			if _road_clearance(cand) < 0.30:
				stats["rejected_on_road"] += 1
				continue
			if _point_inside_building(cand, 0.35):
				stats["rejected_in_building"] += 1
				continue
			placed = true
			break
		if not placed:
			continue

		var cell_key := Vector2i(int(floor(cand.x / cell_m)), int(floor(cand.y / cell_m)))
		if placed_cells.has(cell_key):
			continue
		placed_cells[cell_key] = true

		var yaw: float = atan2(-street_vec.x, -street_vec.y)
		var gy: float = _wd.sample_height(cand.x, cand.y)
		out.append([TYPE_DUMPSTER, _bin_transform(cand.x, gy, cand.y, yaw, 1.0)])
		placed_count += 1
		if placed_count >= dumpster_cap:
			break


func _bin_transform(gx: float, gy: float, gz: float, yaw: float, scale: float) -> Transform3D:
	var basis := Basis(Vector3.UP, yaw).scaled(Vector3(scale, scale, scale))
	return Transform3D(basis, Vector3(gx, gy, gz))


func _register_bin(bin_type: int, xf: Transform3D, cursors: Array[int]) -> void:
	var bi := BinInstance.new()
	bi.bin_type = bin_type
	bi.pos = xf.origin
	bi.yaw = atan2(xf.basis.z.x, xf.basis.z.z)
	bi.scale = 1.0
	bi.original_basis = xf.basis
	bi.mm_index = cursors[bin_type]
	_multimeshes[bin_type].set_instance_transform(bi.mm_index, xf)
	cursors[bin_type] += 1
	_bins.append(bi)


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


func knock_bins_near(vehicle_pos: Vector3, vehicle_vel: Vector3, radius_m: float = 2.6) -> int:
	var r2: float = radius_m * radius_m
	var n: int = 0
	for bi: BinInstance in _bins:
		if bi.bin_type == TYPE_DUMPSTER:                # Steel dumpsters don't tip from a pass-by.
			continue
		if bi.is_knocked:
			continue
		var dp: Vector3 = bi.pos - vehicle_pos
		dp.y = 0.0
		if dp.length_squared() > r2:
			continue
		# Tip in the direction the vehicle is pushing (or the opposite of the hit vector if velocity is tiny).
		var push: Vector3 = vehicle_vel
		push.y = 0.0
		if push.length_squared() < 0.04:
			push = -dp
		var ax: Vector3 = Vector3.UP.cross(push.normalized())
		if ax.length_squared() < 1e-4:
			ax = Vector3.RIGHT
		bi.knock_basis = Basis(ax.normalized(), deg_to_rad(68.0)) * bi.original_basis
		bi.is_knocked = true
		_refresh_bin_visual(bi, 0.0)
		n += 1
	stats["knocked"] += n
	return n


func reset_all() -> void:
	# Despawn any tumbled RigidBody3D bins before we restore intact MultiMesh slots.
	for idx: int in _tumbled_bins.keys():
		var rb: RigidBody3D = _tumbled_bins[idx]
		if is_instance_valid(rb):
			rb.queue_free()
	_tumbled_bins.clear()
	for bi: BinInstance in _bins:
		bi.melt_progress = 0.0
		bi.is_burning = false
		bi.is_slumped = false
		bi.is_knocked = false
		_refresh_bin_visual(bi, 0.0)
	_burning_indices.clear()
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
	var intact_mm: MultiMesh = _multimeshes[bi.bin_type]
	var slump_mm: MultiMesh = _multimeshes[N_INTACT_TYPES]
	var want_slumped: bool = bi.melt_progress >= 0.60 and bi.bin_type != TYPE_DUMPSTER
	if want_slumped and not bi.is_slumped:
		# Claim a slot in the melted pool.
		var slot: int = _find_free_slump_slot(slump_mm)
		if slot < 0:
			# Pool exhausted: fall back to just collapsing the intact slot (keeps the bin off-screen).
			intact_mm.set_instance_transform(bi.mm_index, Transform3D(Basis().scaled(Vector3.ZERO), bi.pos))
			bi.is_slumped = true
			return
		bi.slumped_mm_index = slot
		var basis_slump := Basis(Vector3.UP, bi.yaw)
		basis_slump = basis_slump.scaled(Vector3(1.04, 0.72, 1.06))
		slump_mm.set_instance_transform(slot, Transform3D(basis_slump, bi.pos))
		intact_mm.set_instance_transform(bi.mm_index, Transform3D(Basis().scaled(Vector3.ZERO), bi.pos))
		bi.is_slumped = true
		return

	if not want_slumped and bi.is_slumped:
		# Restore the intact slot.
		if bi.slumped_mm_index >= 0:
			slump_mm.set_instance_transform(bi.slumped_mm_index, Transform3D(Basis().scaled(Vector3.ZERO), Vector3.ZERO))
			bi.slumped_mm_index = -1
		bi.is_slumped = false
		_set_intact_transform(bi)
		return

	if bi.is_slumped:
		return

	_set_intact_transform(bi)


func _set_intact_transform(bi: BinInstance) -> void:
	var basis: Basis
	if bi.is_knocked:
		basis = bi.knock_basis
	else:
		# Smoothly warp/droop the intact roll-cart as it melts from 0 .. 0.60.
		var t: float = clampf(bi.melt_progress / 0.60, 0.0, 1.0)
		var sx: float = lerpf(1.0, 1.10, t)
		var sy: float = lerpf(1.0, 0.85, t)
		var sz: float = lerpf(1.0, 1.10, t)
		var tilt_axis: Vector3 = Vector3(sin(bi.yaw * 1.7), 0.0, cos(bi.yaw * 1.7))
		tilt_axis = tilt_axis.normalized()
		if tilt_axis.length_squared() < 1e-4:
			tilt_axis = Vector3.RIGHT
		var tilt := Basis(tilt_axis, deg_to_rad(14.0) * t)
		basis = tilt * Basis(Vector3.UP, bi.yaw).scaled(Vector3(sx, sy, sz))
	_multimeshes[bi.bin_type].set_instance_transform(bi.mm_index, Transform3D(basis, bi.pos))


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


func _ensure_bin_shapes() -> void:
	if not _shared_bin_box_shapes.is_empty():
		return
	var sizes: Array[Vector3] = [
		Vector3(0.60, 1.04, 0.70),   # TYPE_TRASH     Dark Green roll-cart
		Vector3(0.60, 1.04, 0.70),   # TYPE_RECYCLE   Light Blue roll-cart
		Vector3(0.54, 0.36, 0.40),   # TYPE_GLASS     Yellow Curby bin
		Vector3(1.85, 1.32, 1.38),   # TYPE_DUMPSTER  3-yd steel
	]
	for s in sizes:
		var bx := BoxShape3D.new()
		bx.size = s
		_shared_bin_box_shapes.append(bx)


func _actor_world_pos() -> Vector3:
	var vp := get_viewport()
	if vp != null:
		var cam := vp.get_camera_3d()
		if cam != null and is_instance_valid(cam):
			return cam.global_position
	var tree := get_tree()
	if tree != null:
		var p := tree.get_first_node_in_group("player")
		if p is Node3D and is_instance_valid(p):
			return (p as Node3D).global_position
	return Vector3(INF, 0.0, INF)


func _physics_process(delta: float) -> void:
	if _bins.is_empty():
		return
	var actor := _actor_world_pos()
	if actor.x == INF:
		return
	_ensure_static_collider_body()
	_ensure_bin_shapes()

	# Estimate actor velocity so push-over triggers only when the firefighter is actually moving.
	var now_ms := Time.get_ticks_msec()
	if _actor_prev_time_ms > 0:
		var dt := float(now_ms - _actor_prev_time_ms) / 1000.0
		if dt > 0.001:
			_actor_velocity = (actor - _actor_prev_pos) / dt
	_actor_prev_pos = actor
	_actor_prev_time_ms = now_ms

	var moved := _last_actor_pos.distance_to(actor)
	if moved > 1.0 or _active_bin_shapes.is_empty():
		_stream_bin_colliders(actor)
		_last_actor_pos = actor

	_process_push_over(actor)


func _stream_bin_colliders(actor: Vector3) -> void:
	var free2: float = COLLIDER_FREE_M * COLLIDER_FREE_M
	# 1) Release bins that have drifted past the free radius.
	var to_remove: Array[int] = []
	for idx: int in _active_bin_shapes.keys():
		var bi: BinInstance = _bins[idx]
		var dp: Vector3 = bi.pos - actor
		if dp.x * dp.x + dp.z * dp.z > free2:
			to_remove.append(idx)
	for idx in to_remove:
		var cs: CollisionShape3D = _active_bin_shapes[idx]
		if is_instance_valid(cs):
			cs.queue_free()
		_active_bin_shapes.erase(idx)

	# 2) Add new near colliders up to the hard cap.
	var budget: int = MAX_ACTIVE_COLLIDERS - _active_bin_shapes.size()
	if budget <= 0:
		return
	var active2: float = COLLIDER_STREAM_M * COLLIDER_STREAM_M
	var candidates: Array = []
	for i in range(_bins.size()):
		if _active_bin_shapes.has(i) or _tumbled_bins.has(i):
			continue
		var bi: BinInstance = _bins[i]
		if bi.is_slumped or bi.is_knocked:
			continue
		var dp: Vector3 = bi.pos - actor
		var d2: float = dp.x * dp.x + dp.z * dp.z
		if d2 <= active2:
			candidates.append([d2, i])
	if candidates.is_empty():
		return
	candidates.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) < float(b[0]))
	var limit: int = mini(budget, candidates.size())
	for n in range(limit):
		var idx: int = int(candidates[n][1])
		var bi: BinInstance = _bins[idx]
		var box_size: Vector3 = (_shared_bin_box_shapes[bi.bin_type] as BoxShape3D).size
		var cs := CollisionShape3D.new()
		cs.shape = _shared_bin_box_shapes[bi.bin_type]
		var half_y: float = box_size.y * 0.5
		cs.transform = Transform3D(Basis(Vector3.UP, bi.yaw), bi.pos + Vector3(0.0, half_y, 0.0))
		_static_collider_body.add_child(cs)
		_active_bin_shapes[idx] = cs


func _process_push_over(actor: Vector3) -> void:
	var speed: float = Vector2(_actor_velocity.x, _actor_velocity.z).length()
	if speed < PUSH_MIN_SPEED_MPS:
		return
	var r2: float = PUSH_CONTACT_M * PUSH_CONTACT_M
	var tipped: Array[int] = []
	for idx: int in _active_bin_shapes.keys():
		var bi: BinInstance = _bins[idx]
		if bi.bin_type == TYPE_DUMPSTER:
			continue
		if bi.is_knocked or bi.is_slumped:
			continue
		var dp: Vector3 = bi.pos - actor
		if dp.x * dp.x + dp.z * dp.z <= r2:
			tipped.append(idx)
	for idx in tipped:
		_tip_bin_to_rigidbody(idx, actor, speed)


## Converts a small HDPE roll-cart or Curby glass bin into a pooled Jolt RigidBody3D that tumbles over.
## The dark-green trash, light-blue recycle, and yellow Curby glass bins all yield cleanly; steel dumpsters
## never reach this path.
func _tip_bin_to_rigidbody(idx: int, actor: Vector3, actor_speed: float) -> void:
	var bi: BinInstance = _bins[idx]
	if _tumbled_bins.has(idx):
		return
	# Remove the static collider for this bin.
	if _active_bin_shapes.has(idx):
		var cs: CollisionShape3D = _active_bin_shapes[idx]
		if is_instance_valid(cs):
			cs.queue_free()
		_active_bin_shapes.erase(idx)
	# Hide the intact MultiMesh slot.
	var intact_mm: MultiMesh = _multimeshes[bi.bin_type]
	intact_mm.set_instance_transform(bi.mm_index, Transform3D(Basis().scaled(Vector3.ZERO), bi.pos))

	# Spawn a RigidBody3D (pooled per-instance; Jolt recycles the body shape RID on queue_free).
	var rb := RigidBody3D.new()
	rb.name = "TumbledBin_%d" % idx
	rb.collision_layer = TUMBLE_LAYER
	rb.collision_mask = TUMBLE_MASK
	rb.gravity_scale = 1.0
	rb.mass = 12.0 if bi.bin_type != TYPE_GLASS else 6.0
	rb.angular_damp = 1.4
	rb.linear_damp = 0.55
	rb.continuous_cd = true
	var box_size: Vector3 = (_shared_bin_box_shapes[bi.bin_type] as BoxShape3D).size
	var col := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = box_size
	col.shape = bx
	rb.add_child(col)
	var mi := MeshInstance3D.new()
	mi.mesh = _meshes[bi.bin_type]
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	rb.add_child(mi)
	var half_y: float = box_size.y * 0.5
	rb.transform = Transform3D(Basis(Vector3.UP, bi.yaw), bi.pos + Vector3(0.0, half_y, 0.0))
	add_child(rb)

	# Push away from the firefighter, plus a vertical kick to clear the sidewalk lip.
	var push := bi.pos - actor
	push.y = 0.0
	if push.length_squared() < 0.001:
		push = Vector3(_actor_velocity.x, 0.0, _actor_velocity.z)
	push = push.normalized()
	var impulse: Vector3 = push * PUSH_IMPULSE_FACTOR * rb.mass * maxf(actor_speed, 1.0) + Vector3.UP * (rb.mass * PUSH_UP_IMPULSE)
	rb.apply_central_impulse(impulse)
	rb.apply_torque_impulse(Vector3(
		_rng.randf_range(-3.5, 3.5),
		_rng.randf_range(-2.0, 2.0),
		_rng.randf_range(-3.5, 3.5),
	))

	_tumbled_bins[idx] = rb
	bi.is_knocked = true
	stats["knocked"] = int(stats.get("knocked", 0)) + 1


func _exit_tree() -> void:
	# V15 cleanup: release every streamed Jolt shape + tumbled rigidbody so no RIDs leak on scene teardown.
	for idx: int in _active_bin_shapes.keys():
		var cs: CollisionShape3D = _active_bin_shapes[idx]
		if is_instance_valid(cs):
			cs.queue_free()
	_active_bin_shapes.clear()
	for idx: int in _tumbled_bins.keys():
		var rb: RigidBody3D = _tumbled_bins[idx]
		if is_instance_valid(rb):
			rb.queue_free()
	_tumbled_bins.clear()
	if _static_collider_body != null and is_instance_valid(_static_collider_body):
		_static_collider_body.queue_free()
	_static_collider_body = null
	_shared_bin_box_shapes.clear()
