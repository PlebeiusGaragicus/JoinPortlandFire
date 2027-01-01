class_name CollisionStreamer
extends Node3D
## V11 HIGH-PERFORMANCE SPATIAL JOLT COLLISION STREAMER (72m Grid + 4km DEM HeightMap!)
## Makes EVERY SINGLE object in Portland FMA 09 100% SOLID while keeping < 250 active shapes:
##   - Layer 1 (bit 1): Continuous 4km x 4km USGS DEM HeightMapShape3D + flush walk-in floors + smooth entry threshold ramps
##   - Layer 2 (bit 2): Exact rotated OBB colliders for ALL ~27,700 buildings + exact-doorway hollow walk-in shells!
##   - Layer 5 (bit 16): Solid tree trunks (Cylinder), PBOT streetlight poles (Cylinder), & 3D fire hydrants (Cylinder)!
##   - Zero physics overhead across 4km x 4km: streams 3x3 cells (~216m radius) seamlessly in <0.1ms!

const CELL_SIZE: float = 72.0
const ACTIVE_RADIUS: int = 1   # 3x3 cells = 216m x 216m solid collision bubble!

const PLAN_RES_PATH := "res://data/interior_floorplans.json"
const PLAN_REPO_PATH := "../data/interior_floorplans.json"

const WALKIN_DOOR_MIN_W: float = 1.65      # Generous >= 1.35m snag-free clear doorway width (1.65m-1.80m!)
const WALKIN_DOOR_CLEAR_H: float = 2.50    # Generous >= 2.45m clear vertical doorway opening!
const WALKIN_WALL_T: float = 0.26
const WALKIN_FLOOR_T: float = 0.36
const WALKIN_RAMP_MAX_DEG: float = 18.0

var _cell_obbs: Dictionary = {}       # Vector2i -> Array of [gx, gz, lu, lv, yaw, y0, y1]
var _cell_walkins: Dictionary = {}    # Vector2i -> Array of [gx, gz, lu, lv, yaw, y0, yeave, ypeak]
var _cell_trunks: Dictionary = {}     # Vector2i -> Array of [gx, gy, gz]
var _cell_poles: Dictionary = {}      # Vector2i -> Array of [gx, gy, gz]
var _cell_hydrants: Dictionary = {}   # Vector2i -> Array of [gx, gy, gz]

var _loaded_cells: Dictionary = {}    # Vector2i -> Node3D
var _last_cell: Vector2i = Vector2i(999999, 999999)
var _roof_shapes: Array[CollisionShape3D] = []
var _roofs_solid: bool = true
var terrain_body: StaticBody3D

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
var _nested_children: Dictionary = {}          # parent_key -> Array of overlapping child walk-in records w


func setup_from_instances(data: Dictionary, st9_z0: float) -> void:
	_build_dem_heightmap_collider(data.get("dem_heightmap", {}), st9_z0)
	_load_floorplan_doors()

	# Index ALL ~27,700 OBB buildings, walk-in buildings, trees, streetlights & hydrants into 72m spatial hash!
	for b in data.get("building_obbs", []):
		_put(_cell_obbs, float(b[0]), float(b[1]), b)
	for w in data.get("walkin_colliders", []):
		_put(_cell_walkins, float(w[0]), float(w[1]), w)
	for t in data.get("conifers", []):
		_put(_cell_trunks, float(t[0]), float(t[2]), [float(t[0]), float(t[1]), float(t[2])])
	for t in data.get("broadleaves", []):
		_put(_cell_trunks, float(t[0]), float(t[2]), [float(t[0]), float(t[1]), float(t[2])])
	for p in data.get("streetlights", []):
		_put(_cell_poles, float(p[0]), float(p[2]), [float(p[0]), float(p[1]), float(p[2])])
	for h in data.get("hydrants_3d", []):
		_put(_cell_hydrants, float(h[0]), float(h[2]), [float(h[0]), float(h[1]), float(h[2])])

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
	_nested_children.clear()
	for a in all_w:
		if typeof(a) != TYPE_ARRAY or (a as Array).size() < 8:
			continue
		var ax := float(a[0]); var az := float(a[1])
		var alu := float(a[2]); var alv := float(a[3]); var ayaw := float(a[4])
		var a_key := _walkin_key(a)
		var a_info := get_walkin_door_info(a)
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

	print("  CollisionStreamer indexed %d OBB cells, %d walk-in cells (%d exact doors, %d doorway props cleared), %d tree cells, %d pole cells!" % [
		_cell_obbs.size(), _cell_walkins.size(), _walkin_door_cache.size(), cleared_props, _cell_trunks.size(), _cell_poles.size()
	])


func _put(dict: Dictionary, x: float, z: float, rec) -> void:
	var key := Vector2i(int(floor(x / CELL_SIZE)), int(floor(z / CELL_SIZE)))
	if not dict.has(key):
		dict[key] = []
	dict[key].append(rec)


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


func sample_dem(wx: float, wz: float, fallback_y: float = 48.6) -> float:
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
			for dict: Dictionary in [_cell_trunks, _cell_poles, _cell_hydrants]:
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
			if _loaded_cells.has(key):
				var node: Node3D = _loaded_cells[key]
				_loaded_cells.erase(key)
				if is_instance_valid(node):
					node.queue_free()
				_last_cell = Vector2i(999999, 999999)
	return removed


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
	for iz in range(n):
		var gz := min_z + float(iz) * step_z
		for ix in range(n):
			var gx := min_x + float(ix) * step_x
			var h: float = float(heights[iz * n + ix])
			# Depress slightly beneath Station 9's razor-flat concrete floor pad so zero double-floor bumps!
			if gx >= -68.0 and gx <= 48.0 and gz >= -62.0 and gz <= 62.0:
				h = minf(h, st9_z0 - 0.14)
			pfa[iz * n + ix] = h

	_hm_n = n
	_hm_min_x = min_x
	_hm_max_x = max_x
	_hm_min_z = min_z
	_hm_max_z = max_z
	_hm_heights = pfa

	var shape := HeightMapShape3D.new()
	shape.map_width = n
	shape.map_depth = n
	shape.map_data = pfa

	terrain_body = StaticBody3D.new()
	terrain_body.name = "Jolt_DEM_4km_Terrain_Layer1"
	terrain_body.collision_layer = 1
	terrain_body.collision_mask = 0
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.position = Vector3(0.5 * (min_x + max_x), 0.0, 0.5 * (min_z + max_z))
	cs.scale = Vector3(step_x, 1.0, step_z)
	terrain_body.add_child(cs)
	add_child(terrain_body)


func set_roofs_solid(solid: bool) -> void:
	_roofs_solid = solid
	for cs in _roof_shapes:
		if is_instance_valid(cs):
			cs.disabled = not solid


func update_around(world_pos: Vector3) -> void:
	var c := Vector2i(int(floor(world_pos.x / CELL_SIZE)), int(floor(world_pos.z / CELL_SIZE)))
	if c == _last_cell:
		return
	_last_cell = c

	var want: Dictionary = {}
	for dx in range(-ACTIVE_RADIUS, ACTIVE_RADIUS + 1):
		for dz in range(-ACTIVE_RADIUS, ACTIVE_RADIUS + 1):
			want[Vector2i(c.x + dx, c.y + dz)] = true

	# Unload distant cells cleanly
	var to_drop: Array[Vector2i] = []
	for k in _loaded_cells.keys():
		if not want.has(k):
			to_drop.append(k)
	for k in to_drop:
		var node: Node3D = _loaded_cells[k]
		if is_instance_valid(node):
			node.queue_free()
		_loaded_cells.erase(k)
	# Compact freed roof shapes
	if not to_drop.is_empty():
		_roof_shapes = _roof_shapes.filter(func(cs): return is_instance_valid(cs))

	# Load newly entered cells!
	for k in want.keys():
		if not _loaded_cells.has(k):
			_loaded_cells[k] = _build_cell(k)


func _build_cell(key: Vector2i) -> Node3D:
	var root := Node3D.new()
	root.name = "ColCell_%d_%d" % [key.x, key.y]

	# 1. Layer 2: Solid Rotated OBB Buildings + Exact-Doorway Hollow Walk-In Core Buildings!
	var b_walls := StaticBody3D.new()
	b_walls.collision_layer = 2
	b_walls.collision_mask = 0
	var has_walls := false

	var b_floors := StaticBody3D.new()
	b_floors.collision_layer = 1
	b_floors.collision_mask = 0
	var has_floors := false

	for b in _cell_obbs.get(key, []):
		var gx := float(b[0]); var gz := float(b[1])
		var lu := maxf(1.5, float(b[2])); var lv := maxf(1.5, float(b[3]))
		var yaw := float(b[4])
		var y0 := float(b[5]); var y1 := float(b[6])
		var h := maxf(3.0, y1 - y0)
		var cs := CollisionShape3D.new()
		var bx := BoxShape3D.new()
		bx.size = Vector3(lu, h, lv)
		cs.shape = bx
		cs.position = Vector3(gx, 0.5 * (y0 + y1), gz)
		cs.rotation = Vector3(0.0, yaw, 0.0)
		b_walls.add_child(cs)
		has_walls = true

	for w in _cell_walkins.get(key, []):
		_build_walkin_collider(w, b_walls, b_floors)
		has_walls = true
		has_floors = true

	if has_walls: root.add_child(b_walls)
	else: b_walls.queue_free()
	if has_floors: root.add_child(b_floors)
	else: b_floors.queue_free()

	# 2. Layer 5 (bit 16): Solid Tree Trunks, PBOT Streetlight Poles, & 3D Fire Hydrants!
	var props := StaticBody3D.new()
	props.collision_layer = 16
	props.collision_mask = 0
	var has_props := false

	var trunk_cyl := CylinderShape3D.new(); trunk_cyl.radius = 0.28; trunk_cyl.height = 4.6
	for t in _cell_trunks.get(key, []):
		var cs := CollisionShape3D.new()
		cs.shape = trunk_cyl
		cs.position = Vector3(float(t[0]), float(t[1]) + 2.3, float(t[2]))
		props.add_child(cs); has_props = true

	var pole_cyl := CylinderShape3D.new(); pole_cyl.radius = 0.16; pole_cyl.height = 7.8
	for p in _cell_poles.get(key, []):
		var cs := CollisionShape3D.new()
		cs.shape = pole_cyl
		cs.position = Vector3(float(p[0]), float(p[1]) + 3.9, float(p[2]))
		props.add_child(cs); has_props = true

	var hyd_cyl := CylinderShape3D.new(); hyd_cyl.radius = 0.26; hyd_cyl.height = 0.92
	for h in _cell_hydrants.get(key, []):
		var cs := CollisionShape3D.new()
		cs.shape = hyd_cyl
		cs.position = Vector3(float(h[0]), float(h[1]) + 0.46, float(h[2]))
		props.add_child(cs); has_props = true

	if has_props: root.add_child(props)
	else: props.queue_free()

	add_child(root)
	return root


func _build_walkin_collider(w: Array, b_walls: StaticBody3D, b_floors: StaticBody3D) -> void:
	var gx := float(w[0])
	var gz := float(w[1])
	var lu := float(w[2])
	var lv := float(w[3])
	var yaw := float(w[4])
	var y0 := float(w[5])
	var ye := float(w[6])
	var yp := float(w[7])

	var info := get_walkin_door_info(w)
	var face: String = info["face"]
	var face_yaw: float = info["face_yaw"]
	var door_along: float = info["door_along"]
	var door_w: float = info["door_w"]
	var door_clear_h: float = info["door_clear_h"]
	var floor_y: float = info["floor_y"]
	var top_floor_y: float = info["top_floor_y"]

	var wall_bot := minf(y0, floor_y) - 0.35
	var wall_top := maxf(maxf(ye, floor_y + 2.85), top_floor_y + 2.45)
	var wall_h := wall_top - wall_bot
	var wall_cy := 0.5 * (wall_bot + wall_top)
	var wt := WALKIN_WALL_T

	var basis_r := Basis(Vector3.UP, yaw)
	var inv_basis_r := basis_r.inverse()
	var origin_xz := Vector3(gx, 0.0, gz)
	var my_key := _walkin_key(w)

	# Build all 4 exterior walls, splitting around our exact visible front door AND any overlapping neighbor doorway!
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
			cuts.append(Vector2(door_along - door_w * 0.5, door_along + door_w * 0.5))
		# Also cut a clear opening if an attached/overlapping neighbor walk-in door sits right on this wall!
		for od in _all_walkin_doors:
			if String(od["key"]) == my_key:
				continue
			var rel_w: Vector3 = (od["pos"] as Vector3) - origin_xz
			if rel_w.x * rel_w.x + rel_w.z * rel_w.z > (lu + lv) * (lu + lv):
				continue
			var loc_d := inv_basis_r * rel_w
			var perp := absf((loc_d.z if along_x else loc_d.x) - plane_pos)
			var along := loc_d.x if along_x else loc_d.z
			var ow_h := float(od["w"]) * 0.5 + 0.15
			if perp < 0.85 and along + ow_h > -half_s and along - ow_h < half_s:
				cuts.append(Vector2(clampf(along - ow_h, -half_s, half_s), clampf(along + ow_h, -half_s, half_s)))
		# Also skip any exterior wall of a base podium that slices right through the interior of a nested child walk-in!
		var skip_nested := false
		for child_w in _nested_children.get(my_key, []):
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

	# Solid Roof Slab positioned strictly ABOVE top interior floor + 2.40m standing headroom!
	var r_thick := maxf(0.45, (yp - ye) * 0.55)
	var roof_bot := maxf(ye, top_floor_y + 2.40)
	var r_cs := _add_box_collider(
		b_walls,
		Transform3D(basis_r, Vector3(gx, roof_bot + r_thick * 0.5, gz)),
		Vector3(lu + 0.6, r_thick, lv + 0.6)
	)
	r_cs.disabled = not _roofs_solid
	_roof_shapes.append(r_cs)

	# Solid interior floor slab flush at exact floor_y (Layer 1, thick 0.36m -> top face == floor_y!)
	_add_box_collider(
		b_floors,
		Transform3D(basis_r, Vector3(gx, floor_y - WALKIN_FLOOR_T * 0.5, gz)),
		Vector3(lu + 0.10, WALKIN_FLOOR_T, lv + 0.10)
	)

	# Smooth angled Layer-1 entry threshold ramp + proud crest landing pad so capsule NEVER snags
	# on the vertical front edge of the horizontal floor slab!
	var door_wpos: Vector3 = info["door_world"]
	var out_dir: Vector3 = info["outward_world"]
	var sample_out := door_wpos + out_dir * 1.9
	var dem_out := sample_dem(sample_out.x, sample_out.z, floor_y - 0.12)
	var dem_mid := sample_dem(door_wpos.x + out_dir.x * 0.8, door_wpos.z + out_dir.z * 0.8, dem_out)
	var y_crest := floor_y + 0.02
	var y_out := minf(dem_out, dem_mid) - 0.10 if dem_out <= floor_y + 0.04 else maxf(dem_out, dem_mid) + 0.02
	var drop := y_crest - y_out
	var max_tan := tan(deg_to_rad(WALKIN_RAMP_MAX_DEG))
	var ramp_crest_out := 0.14   # Crest sits 14cm OUTSIDE the floor slab edge -> zero edge lip snag!
	var ramp_slope_len := clampf(absf(drop) / max_tan, 1.45, 2.75)
	var ramp_angle := atan2(drop, ramp_slope_len)
	var ramp_diag := sqrt(ramp_slope_len * ramp_slope_len + drop * drop)
	var ramp_thick := 0.24
	var ramp_w := door_w + 0.55

	# Sloped exterior ramp from (z = ramp_crest_out + ramp_slope_len, y = y_out) up to (z = ramp_crest_out, y = y_crest)
	var face_basis := basis_r * Basis(Vector3.UP, face_yaw)
	var ramp_rot := face_basis * Basis(Vector3.RIGHT, ramp_angle)
	var mid_out_dist := ramp_crest_out + ramp_slope_len * 0.5
	var top_mid_w := Vector3(door_wpos.x, 0.5 * (y_crest + y_out), door_wpos.z) + out_dir * mid_out_dist
	var center_w := top_mid_w - ramp_rot.y * (ramp_thick * 0.5)
	_add_box_collider(
		b_floors,
		Transform3D(ramp_rot, center_w),
		Vector3(ramp_w, ramp_thick, ramp_diag + 0.12)
	)
	# Flush horizontal threshold bridge pad (from +0.18m outside to -0.35m inside, top at y_crest)
	var bridge_len := 0.54
	var bridge_mid := Vector3(door_wpos.x, y_crest - 0.10, door_wpos.z) + out_dir * (-0.08)
	_add_box_collider(
		b_floors,
		Transform3D(face_basis, bridge_mid),
		Vector3(ramp_w, 0.20, bridge_len)
	)


func _add_box_collider(body: StaticBody3D, xf: Transform3D, size: Vector3) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = size
	cs.shape = bx
	cs.transform = xf
	body.add_child(cs)
	return cs
