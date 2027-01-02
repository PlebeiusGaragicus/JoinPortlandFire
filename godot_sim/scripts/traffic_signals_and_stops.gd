class_name TrafficSignalsAndStops
extends Node3D
## V15-B3 BREAKAWAY SIGNS & TRIMET SHELTERS
##
## Registry of every PBOT sign post and TriMet shelter that can be knocked down. WorldDestructionAndFire owns one and does
## the physics; this script only knows where things stand, which MultiMesh slot draws them, and how to hide and restore
## them. Signal timing and the "what is ahead of me?" queries stay in TrafficSignalController.
##
## Sign indices run through SIGNS in order, so 0 .. stop_sign_count-1 are the STOP signs, numbered as in
## TrafficSignalController.query_stop_sign_ahead()["id"]. Shelters have their own numbering.

## [list in sim_v4_instances.json, MultiMesh prefix, kind, yaw offset]: placement as in MultiMeshWorldBuilder
const SIGNS: Array[Array] = [
	["signs_stop", "MM_Sign_STOP", "stop_sign", PI * 0.5],
	["signs_streetname", "MM_Sign_StreetName", "street_sign", 0.0],
	["signs_speed20", "MM_Sign_Speed20", "speed_sign", PI * 0.5],
	["signs_pedbike", "MM_Sign_PedBike", "crossing_sign", PI * 0.5],
	["trimet_poles", "MM_TriMet_Poles", "bus_stop_sign", 0.0],
]
const SIGN_CHUNK_M: float = 120.0             # street_specs in MultiMeshWorldBuilder.build_from_json()
const SHELTER_PATH: String = "res://assets_v4/trimet_bus_shelter.glb"
const SHELTER_HALF := Vector3(1.38, 2.55, 0.84)   # x and z half extents, y = height. Local -Z faces the road
const GRID_M: float = 12.0
const LAYER_PROPS: int = 16

const STREET_SIGN_LIST_IDX: int = 1
const BLADE_LOWER_Y: float = 3.06             # E-W street blade center height on 3.22 m PBOT post
const BLADE_UPPER_Y: float = 3.28             # N-S street blade center height (+0.22 m stacked vertically)
const BLADE_HEIGHT: float = 0.20              # Authentic 8-inch PBOT D3-1 extruded aluminum blade height
const BLADE_THICKNESS: float = 0.026
const BLADE_MIN_W: float = 0.86
const BLADE_MAX_W: float = 1.72
const BLADE_LABEL_CULL_M: float = 90.0
const BLADE_MM_CULL_M: float = 105.0          # Matches MM_Sign_StreetName pole visibility range
const BLADE_MM_FADE_M: float = 14.0
const BLADE_LABEL_POOL_SIZE: int = 18
const BLADE_FONT_SIZE: int = 40
const BLADE_PIXEL_SIZE: float = 0.0024
const PBOT_BLADE_GREEN := Color(0.02, 0.34, 0.17)
const PBOT_BLADE_BORDER := Color(0.94, 0.96, 0.93)
const PBOT_BLADE_ALUMINUM := Color(0.72, 0.74, 0.76)

const PBOT_BLADE_SHADER_CODE := """
shader_type spatial;
uniform vec3 blade_green : source_color = vec3(0.02, 0.34, 0.17);
uniform vec3 border_white : source_color = vec3(0.94, 0.96, 0.93);
uniform vec3 edge_aluminum : source_color = vec3(0.72, 0.74, 0.76);
varying vec3 v_local_pos;
varying vec3 v_local_norm;
varying float v_blade_w;
void vertex() {
	v_local_pos = VERTEX;
	v_local_norm = NORMAL;
	v_blade_w = max(INSTANCE_CUSTOM.x, 0.78);
}
void fragment() {
	if (abs(v_local_norm.z) > 0.5) {
		float half_w = v_blade_w * 0.5;
		float half_h = 0.10;
		float corner_r = 0.018;
		vec2 p = vec2(abs(v_local_pos.x) * v_blade_w, abs(v_local_pos.y));
		vec2 q = p - vec2(half_w - corner_r, half_h - corner_r);
		float sdf = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - corner_r;
		float border_mask = smoothstep(-0.0175, -0.0155, sdf) * (1.0 - smoothstep(-0.0045, -0.0028, sdf));
		ALBEDO = mix(blade_green, border_white, border_mask);
		METALLIC = 0.08;
		ROUGHNESS = mix(0.36, 0.24, border_mask);
		SPECULAR = 0.55;
	} else {
		ALBEDO = edge_aluminum;
		METALLIC = 0.75;
		ROUGHNESS = 0.35;
	}
}
"""


class Shelter:
	extends RefCounted
	var xf: Transform3D = Transform3D.IDENTITY     # world, origin at the base
	var mm: MultiMesh = null
	var slot: int = -1
	var local_xf: Transform3D = Transform3D.IDENTITY
	var node: Node3D = null                        # the hand-placed one at Station 9
	var shapes: Array[CollisionShape3D] = []
	var broken: bool = false


var stop_sign_count: int = 0
var shelters: Array[Shelter] = []
var street_sign_blade_count: int = 0

var _host: Node = null
var _builder: Node = null
var _world_data: WorldData = null
var _rows: Array[Array] = []
var _first: PackedInt32Array = PackedInt32Array()       # index of each list's first sign
var _grid: Dictionary = {}                              # Vector2i -> PackedInt32Array of sign indices
var _broken: Dictionary = {}                            # sign index -> [[MultiMesh, slot, Transform3D]]
var _solid: StaticBody3D = null
var _batched_found: bool = false
var _poles_cleaned: bool = false

# Real Portland PBOT 3D green street-name blades (batched MultiMesh + dynamic 90 m Label3D pool)
var _blades_root: Node3D = null
var _labels_root: Node3D = null
var _sign_font: Font = null
var _blade_shader_mat: ShaderMaterial = null
var _street_meta: Array[Dictionary] = []                # indexed by row in signs_streetname
var _label_pool: Array[Dictionary] = []                 # [{root, ew_f, ew_b, ns_f, ns_b, sign_row}]
var _last_pool_cam_pos: Vector3 = Vector3(1e9, 0.0, 1e9)
var _pool_refresh_accum: float = 0.0


## `host` is the node whose children are the world builders (main). `instances` = sim_v4_instances.json.
func setup(host: Node, instances: Dictionary, wd: WorldData = null) -> void:
	name = "TrafficSignalsAndStops"
	_host = host
	_world_data = _resolve_world_data(wd)
	restore_all_broken_signs_and_shelters()
	_clear_streetname_blades()
	_rows.clear()
	_first.clear()
	_grid.clear()
	_poles_cleaned = false
	var n := 0
	for spec in SIGNS:
		var rows: Array = instances.get(spec[0], [])
		_rows.append(rows)
		_first.append(n)
		for r: Array in rows:
			var cell := Vector2i(floori(float(r[0]) / GRID_M), floori(float(r[2]) / GRID_M))
			var ids: PackedInt32Array = _grid.get(cell, PackedInt32Array())
			ids.append(n)
			_grid[cell] = ids
			n += 1
	stop_sign_count = _rows[0].size()
	refresh()
	_build_streetname_blades()


func _process(delta: float) -> void:
	if _label_pool.is_empty():
		return
	_pool_refresh_accum += delta
	var vp := get_viewport()
	if vp == null:
		return
	var cam := vp.get_camera_3d()
	if cam == null:
		return
	var cam_pos := cam.global_position
	if _pool_refresh_accum >= 0.30 or cam_pos.distance_squared_to(_last_pool_cam_pos) >= 36.0:
		_pool_refresh_accum = 0.0
		_update_streetname_label_pool(cam_pos)


func _resolve_world_data(wd: WorldData) -> WorldData:
	if wd != null:
		return wd
	if is_instance_valid(_host):
		var hwd: Variant = _host.get("world_data")
		if hwd is WorldData:
			return hwd as WorldData
	var parent_node := get_parent()
	if is_instance_valid(parent_node):
		var pwd: Variant = parent_node.get("world_data")
		if pwd is WorldData:
			return pwd as WorldData
	return null


func get_sign_count() -> int:
	return 0 if _first.is_empty() else _first[-1] + _rows[-1].size()


## Finds the shelters and strips legacy generic blades from MM_Sign_StreetName poles.
func refresh() -> void:
	if not is_instance_valid(_host):
		return
	if not _batched_found or not is_instance_valid(_builder):
		for n in _host.get_children():
			if n is MultiMeshWorldBuilder:
				_builder = n
			elif not _batched_found and n is BelmontDivisionLife:
				for c in n.get_children():
					var mmi := c as MultiMeshInstance3D
					if mmi == null or mmi.multimesh == null or mmi.multimesh.mesh == null \
							or not mmi.multimesh.mesh.resource_path.begins_with(SHELTER_PATH):
						continue
					_batched_found = true
					for i in range(mmi.multimesh.instance_count):
						var at := mmi.multimesh.get_instance_transform(i)
						if not at.is_equal_approx(Transform3D.IDENTITY):          # headless keeps no instance data
							add_batched_shelter(mmi, i, at)
			elif not _batched_found and n.name == &"Portland_FMA9_V5_World":
				for c in n.get_children():
					if c is Node3D and c.scene_file_path == SHELTER_PATH and shelter_index_of(c) < 0:
						var s := Shelter.new()
						s.node = c
						s.xf = (c as Node3D).global_transform.orthonormalized()
						shelters.append(s)
	if not _poles_cleaned and is_instance_valid(_builder):
		_strip_legacy_streetname_blades()


## One shelter drawn by a MultiMesh. Those have no collision of their own, so they get it here. Returns its index.
func add_batched_shelter(mmi: MultiMeshInstance3D, slot: int, local_xf: Transform3D) -> int:
	var s := Shelter.new()
	s.mm = mmi.multimesh
	s.slot = slot
	s.local_xf = local_xf
	s.xf = (mmi.transform * local_xf).orthonormalized()
	if _solid == null:
		_solid = StaticBody3D.new()
		_solid.name = "TriMet_Shelter_Solid"
		_solid.collision_layer = LAYER_PROPS
		_solid.collision_mask = 0
		add_child(_solid)
	# Back rails, glass end and bench. The road side stays open
	for part: Array in [[Vector3(2.6, 1.9, 0.12), Vector3(0.0, 1.0, 0.70)], [Vector3(0.10, 1.9, 1.3), Vector3(1.22, 1.0, 0.05)],
			[Vector3(2.2, 0.50, 0.42), Vector3(0.0, 0.25, 0.42)]]:
		var cs := CollisionShape3D.new()
		var bx := BoxShape3D.new()
		bx.size = part[0]
		cs.shape = bx
		cs.transform = s.xf * Transform3D(Basis.IDENTITY, part[1])
		_solid.add_child(cs)
		s.shapes.append(cs)
	shelters.append(s)
	return shelters.size() - 1


func shelter_index_of(node: Node) -> int:
	for i in range(shelters.size()):
		if shelters[i].node == node:
			return i
	return -1


## Index of a sign from its JSON list and row, or -1 when the list holds no signs.
func sign_index(list: String, row: int) -> int:
	for li in range(_rows.size()):
		if SIGNS[li][0] == list and row >= 0 and row < _rows[li].size():
			return _first[li] + row
	return -1


## Nearest standing sign or shelter: {"found", "index", "kind", "pos", "transform", "distance", "is_shelter"}.
func find_nearest_breakable_sign_or_shelter(pos: Vector3, radius: float) -> Dictionary:
	refresh()
	var out := {"found": false, "index": -1, "kind": "", "pos": pos, "transform": Transform3D.IDENTITY, "distance": INF, "is_shelter": false}
	var best := radius
	for cx in range(floori((pos.x - radius) / GRID_M), floori((pos.x + radius) / GRID_M) + 1):
		for cz in range(floori((pos.z - radius) / GRID_M), floori((pos.z + radius) / GRID_M) + 1):
			for i: int in _grid.get(Vector2i(cx, cz), PackedInt32Array()):
				if _broken.has(i):
					continue
				var xf := get_sign_transform(i)
				var d := Vector2(xf.origin.x - pos.x, xf.origin.z - pos.z).length()
				if d <= best:
					best = d
					out.merge({"found": true, "index": i, "kind": SIGNS[_list_of(i)][2], "pos": xf.origin, "transform": xf,
						"distance": d, "is_shelter": false}, true)
	for i in range(shelters.size()):
		var s := shelters[i]
		if s.broken:
			continue
		var l := s.xf.affine_inverse() * pos
		var d := Vector2(maxf(absf(l.x) - SHELTER_HALF.x, 0.0), maxf(absf(l.z) - SHELTER_HALF.z, 0.0)).length()
		if d <= best:
			best = d
			out.merge({"found": true, "index": i, "kind": "bus_shelter", "pos": s.xf.origin, "transform": s.xf,
				"distance": d, "is_shelter": true}, true)
	return out


func _list_of(index: int) -> int:
	var li := SIGNS.size() - 1
	while li > 0 and index < _first[li]:
		li -= 1
	return li


func get_sign_transform(index: int) -> Transform3D:
	var li := _list_of(index)
	var r: Array = _rows[li][index - _first[li]]
	return Transform3D(Basis(Vector3.UP, float(r[3]) + float(SIGNS[li][3])), Vector3(float(r[0]), float(r[1]), float(r[2])))


## Takes a STOP sign off its base. Returns {"ok", "index", "kind", "transform", "mesh"}; "ok" is false when it is already down.
func detach_stop_sign(index: int) -> Dictionary:
	if index >= stop_sign_count:
		return _nothing(index)
	return detach_sign(index)


## The same for any sign in SIGNS.
func detach_sign(index: int) -> Dictionary:
	if index < 0 or index >= get_sign_count() or _broken.has(index):
		return _nothing(index)
	var draws: Array = []
	var mesh: Mesh = null
	var at := _slot_of(index)
	if not at.is_empty():
		var mm: MultiMesh = at[0]
		var was := mm.get_instance_transform(at[1])
		if was.is_equal_approx(Transform3D.IDENTITY):
			was = get_sign_transform(index)
		draws.append([mm, at[1], was])
		mesh = mm.mesh
		# Zero size where it stood, so the chunk keeps its bounds
		mm.set_instance_transform(at[1], Transform3D(Basis.from_scale(Vector3.ZERO), was.origin))
	var li := _list_of(index)
	if li == STREET_SIGN_LIST_IDX:
		var row := index - _first[li]
		if row >= 0 and row < _street_meta.size():
			var meta: Dictionary = _street_meta[row]
			for bd: Array in meta.get("blade_draws", []):
				var bmm: MultiMesh = bd[0]
				var bslot: int = int(bd[1])
				var bxf: Transform3D = bd[2]
				if is_instance_valid(bmm) and bslot >= 0 and bslot < bmm.instance_count:
					draws.append([bmm, bslot, bxf])
					bmm.set_instance_transform(bslot, Transform3D(Basis.from_scale(Vector3.ZERO), bxf.origin))
			for slot_dict: Dictionary in _label_pool:
				if int(slot_dict["sign_row"]) == row:
					slot_dict["sign_row"] = -1
					(slot_dict["root"] as Node3D).visible = false
	_broken[index] = draws
	return {"ok": true, "index": index, "kind": SIGNS[li][2], "transform": get_sign_transform(index), "mesh": mesh}


func is_sign_down(index: int) -> bool:
	return _broken.has(index)


func _nothing(index: int) -> Dictionary:
	return {"ok": false, "index": index, "kind": "", "transform": Transform3D.IDENTITY, "mesh": null}


## [MultiMesh, slot] that draws a sign. Chunks are filled in row order, so the slot is how many earlier rows share the chunk.
func _slot_of(index: int) -> Array:
	if not is_instance_valid(_builder):
		return []
	var li := _list_of(index)
	var rows := _rows[li]
	var row := index - _first[li]
	var cell := _chunk(rows[row])
	var mmi := _builder.get_node_or_null("%s_%d_%d" % [SIGNS[li][1], cell.x, cell.y]) as MultiMeshInstance3D
	if mmi == null:
		return []
	var slot := 0
	for i in range(row):
		if _chunk(rows[i]) == cell:
			slot += 1
	return [mmi.multimesh, slot] if slot < mmi.multimesh.instance_count else []


func _chunk(r: Array) -> Vector2i:
	return Vector2i(floori(float(r[0]) / SIGN_CHUNK_M), floori(float(r[2]) / SIGN_CHUNK_M))


## Takes a shelter out of the street. Frame and glass are one mesh in a shared batch, so the whole instance is hidden and the
## caller puts the bent, glassless frame in its place. Returns {"ok", "index", "kind", "transform", "mesh"}.
func shatter_shelter_at(index: int) -> Dictionary:
	if index < 0 or index >= shelters.size() or shelters[index].broken:
		return _nothing(index)
	var s := shelters[index]
	s.broken = true
	var mesh: Mesh = null
	if s.mm != null:
		mesh = s.mm.mesh
		s.mm.set_instance_transform(s.slot, Transform3D(Basis.from_scale(Vector3.ZERO), s.local_xf.origin))
	elif is_instance_valid(s.node):
		s.node.visible = false
		for m: MeshInstance3D in s.node.find_children("*", "MeshInstance3D", true, false):
			mesh = m.mesh
	for cs in s.shapes:
		cs.set_deferred("disabled", true)
	return {"ok": true, "index": index, "kind": "bus_shelter", "transform": s.xf, "mesh": mesh}


func restore_all_broken_signs_and_shelters() -> void:
	for i: int in _broken:
		for e: Array in _broken[i]:
			if is_instance_valid(e[0]):
				(e[0] as MultiMesh).set_instance_transform(int(e[1]), e[2])
	_broken.clear()
	_last_pool_cam_pos = Vector3(1e9, 0.0, 1e9)
	for s in shelters:
		if not s.broken:
			continue
		s.broken = false
		if s.mm != null:
			s.mm.set_instance_transform(s.slot, s.local_xf)
		elif is_instance_valid(s.node):
			s.node.visible = true
		for cs in s.shapes:
			cs.set_deferred("disabled", false)


func get_broken_count() -> int:
	var n := _broken.size()
	for s in shelters:
		n += int(s.broken)
	return n


# ==============================================================================
# REAL PORTLAND PBOT GREEN STREET-NAME BLADES (V16 PHASE 0B)
# ==============================================================================

func _clear_streetname_blades() -> void:
	if is_instance_valid(_blades_root):
		_blades_root.queue_free()
	_blades_root = null
	if is_instance_valid(_labels_root):
		_labels_root.queue_free()
	_labels_root = null
	_street_meta.clear()
	_label_pool.clear()
	street_sign_blade_count = 0
	_last_pool_cam_pos = Vector3(1e9, 0.0, 1e9)


## Replace legacy 2-surface pbot_sign_streetname.glb meshes (Surface 0 = steel pole, Surface 1 = fake baked blade)
## with a clean 1-surface galvanized steel pole + cross-blade mounting bracket + finial cap.
func _strip_legacy_streetname_blades() -> void:
	if not is_instance_valid(_builder):
		return
	var prefix: String = String(SIGNS[STREET_SIGN_LIST_IDX][1]) + "_"
	var chunks: Array[MultiMeshInstance3D] = []
	for c in _builder.get_children():
		if c is MultiMeshInstance3D and String(c.name).begins_with(prefix):
			var mmi := c as MultiMeshInstance3D
			if mmi.multimesh != null and mmi.multimesh.mesh != null:
				chunks.append(mmi)
	if chunks.is_empty():
		return
	_poles_cleaned = true
	var first_mesh := chunks[0].multimesh.mesh
	if first_mesh.get_surface_count() < 2:
		return
	var steel_mat := first_mesh.surface_get_material(0)
	if steel_mat == null:
		var sm := StandardMaterial3D.new()
		sm.albedo_color = Color(0.58, 0.60, 0.62)
		sm.metallic = 0.78
		sm.roughness = 0.36
		steel_mat = sm
	var clean_pole := _make_clean_pole_mesh(steel_mat)
	for mmi in chunks:
		mmi.multimesh.mesh = clean_pole


static func _make_clean_pole_mesh(steel_mat: Material) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var parts: Array[Array] = [
		[Vector3(0.055, 3.22, 0.055), Vector3(0.0, 1.61, 0.0)],     # Galvanized U-channel post
		[Vector3(0.068, 0.45, 0.068), Vector3(0.0, 3.165, 0.0)],    # Cross-blade riser collar
		[Vector3(0.14, 0.036, 0.042), Vector3(0.0, BLADE_LOWER_Y, 0.0)],  # Lower E-W clamp saddle
		[Vector3(0.042, 0.036, 0.14), Vector3(0.0, BLADE_UPPER_Y, 0.0)],  # Upper N-S clamp saddle
		[Vector3(0.080, 0.025, 0.080), Vector3(0.0, 3.40, 0.0)],    # Galvanized post finial cap
	]
	for part in parts:
		var bm := BoxMesh.new()
		bm.size = part[0] as Vector3
		st.append_from(bm, 0, Transform3D(Basis.IDENTITY, part[1] as Vector3))
	st.set_material(steel_mat)
	return st.commit()


func _ensure_blade_resources() -> void:
	if _sign_font == null:
		if not OS.has_feature("web"):
			var f := SystemFont.new()
			f.font_names = PackedStringArray(["Highway Gothic", "DIN Condensed", "Arial Narrow", "Helvetica Neue", "Arial", "sans-serif"])
			f.font_weight = 700
			f.generate_mipmaps = true
			_sign_font = f
		else:
			_sign_font = ThemeDB.fallback_font
	if _blade_shader_mat == null:
		var sh := Shader.new()
		sh.code = PBOT_BLADE_SHADER_CODE
		_blade_shader_mat = ShaderMaterial.new()
		_blade_shader_mat.shader = sh
		_blade_shader_mat.set_shader_parameter("blade_green", PBOT_BLADE_GREEN)
		_blade_shader_mat.set_shader_parameter("border_white", PBOT_BLADE_BORDER)
		_blade_shader_mat.set_shader_parameter("edge_aluminum", PBOT_BLADE_ALUMINUM)


func _measure_blade_width(text: String) -> float:
	if _sign_font == null:
		return clampf(float(text.length()) * 0.060 + 0.24, BLADE_MIN_W, BLADE_MAX_W)
	var raw_w := _sign_font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, BLADE_FONT_SIZE).x * BLADE_PIXEL_SIZE
	return clampf(raw_w + 0.26, BLADE_MIN_W, BLADE_MAX_W)


func _fit_label_pixel_size(text: String, blade_w: float) -> float:
	var max_text_w := blade_w - 0.18
	if _sign_font == null or max_text_w <= 0.1:
		return BLADE_PIXEL_SIZE
	var raw_w := _sign_font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, BLADE_FONT_SIZE).x * BLADE_PIXEL_SIZE
	if raw_w <= max_text_w or raw_w <= 1e-4:
		return BLADE_PIXEL_SIZE
	return BLADE_PIXEL_SIZE * (max_text_w / raw_w)


func _build_streetname_blades() -> void:
	if _rows.size() <= STREET_SIGN_LIST_IDX:
		return
	var rows: Array = _rows[STREET_SIGN_LIST_IDX]
	if rows.is_empty():
		return
	_ensure_blade_resources()

	_blades_root = Node3D.new()
	_blades_root.name = "PBOT_StreetName_Blades"
	add_child(_blades_root)

	var blade_mesh := BoxMesh.new()
	blade_mesh.size = Vector3(1.0, BLADE_HEIGHT, BLADE_THICKNESS)
	blade_mesh.material = _blade_shader_mat

	# Resolve real Portland PBOT [ew_street, ns_street] per sign post and bucket by 120 m spatial chunk
	var chunks: Dictionary = {}  # Vector2i -> Array[int] (row indices)
	var base_sign_idx: int = _first[STREET_SIGN_LIST_IDX]
	_street_meta.resize(rows.size())
	for i in range(rows.size()):
		var r: Array = rows[i]
		var pos := Vector3(float(r[0]), float(r[1]), float(r[2]))
		var pair: Array[String] = _world_data.get_intersection_street_pair(pos.x, pos.z) if _world_data != null \
				else PackedStringArray(["SE HAWTHORNE BLVD", "SE CESAR E CHAVEZ BLVD"]) as Array[String]
		var ew_name: String = pair[0] if pair.size() > 0 else "SE HAWTHORNE BLVD"
		var ns_name: String = pair[1] if pair.size() > 1 else "SE CESAR E CHAVEZ BLVD"
		var ew_w := _measure_blade_width(ew_name)
		var ns_w := _measure_blade_width(ns_name)
		_street_meta[i] = {
			"pos": pos,
			"ew_name": ew_name,
			"ns_name": ns_name,
			"ew_w": ew_w,
			"ns_w": ns_w,
			"sign_index": base_sign_idx + i,
			"blade_draws": [],
		}
		var cell := _chunk(r)
		if not chunks.has(cell):
			chunks[cell] = []
		(chunks[cell] as Array).append(i)

	# Create spatially chunked MultiMeshInstance3D batches (1-4 visible chunks in view = blazing fast FPS!)
	var rot_ns := Basis(Vector3.UP, PI * 0.5)
	for cell_key in chunks.keys():
		var cell: Vector2i = cell_key as Vector2i
		var row_ids: Array = chunks[cell]
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_custom_data = true
		mm.mesh = blade_mesh
		mm.instance_count = row_ids.size() * 2
		for k in range(row_ids.size()):
			var row_idx: int = int(row_ids[k])
			var meta: Dictionary = _street_meta[row_idx]
			var pos: Vector3 = meta["pos"] as Vector3
			var ew_w: float = float(meta["ew_w"])
			var ns_w: float = float(meta["ns_w"])
			# Lower blade: aligned E-W (long axis = World X, faces North & South)
			var xf_ew := Transform3D(Basis.from_scale(Vector3(ew_w, 1.0, 1.0)), pos + Vector3(0.0, BLADE_LOWER_Y, 0.0))
			# Upper blade: aligned N-S (rotated 90 deg, stacked +0.22 m, faces East & West)
			var xf_ns := Transform3D(rot_ns * Basis.from_scale(Vector3(ns_w, 1.0, 1.0)), pos + Vector3(0.0, BLADE_UPPER_Y, 0.0))
			var s_ew := k * 2
			var s_ns := k * 2 + 1
			mm.set_instance_transform(s_ew, xf_ew)
			mm.set_instance_custom_data(s_ew, Color(ew_w, 0.0, 0.0, 1.0))
			mm.set_instance_transform(s_ns, xf_ns)
			mm.set_instance_custom_data(s_ns, Color(ns_w, 0.0, 0.0, 1.0))
			(meta["blade_draws"] as Array).append([mm, s_ew, xf_ew])
			(meta["blade_draws"] as Array).append([mm, s_ns, xf_ns])
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "PBOT_Blades_%d_%d" % [cell.x, cell.y]
		mmi.multimesh = mm
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = BLADE_MM_CULL_M
		mmi.visibility_range_end_margin = BLADE_MM_FADE_M
		_blades_root.add_child(mmi)

	street_sign_blade_count = rows.size() * 2

	# Reusable pool of tightly visibility-culled (90 m) double-sided FHWA Label3D assemblies
	_labels_root = Node3D.new()
	_labels_root.name = "PBOT_StreetName_Labels"
	add_child(_labels_root)
	var face_off := BLADE_THICKNESS * 0.5 + 0.003
	for s_idx in range(BLADE_LABEL_POOL_SIZE):
		var slot_root := Node3D.new()
		slot_root.name = "StreetLabelSlot_%d" % s_idx
		slot_root.visible = false
		_labels_root.add_child(slot_root)
		var ew_f := _make_blade_label(slot_root, Vector3(0.0, BLADE_LOWER_Y, face_off), 0.0)
		var ew_b := _make_blade_label(slot_root, Vector3(0.0, BLADE_LOWER_Y, -face_off), PI)
		var ns_f := _make_blade_label(slot_root, Vector3(face_off, BLADE_UPPER_Y, 0.0), PI * 0.5)
		var ns_b := _make_blade_label(slot_root, Vector3(-face_off, BLADE_UPPER_Y, 0.0), -PI * 0.5)
		_label_pool.append({
			"root": slot_root,
			"ew_f": ew_f,
			"ew_b": ew_b,
			"ns_f": ns_f,
			"ns_b": ns_b,
			"sign_row": -1,
		})

	# Pre-populate immediately around Station 9 so first-frame views have crisp street blades
	var start_x := _world_data.chavez_x if _world_data != null else -36.03
	var start_y := _world_data.st9_z0 if _world_data != null else 48.60
	_update_streetname_label_pool(Vector3(start_x, start_y, 0.0))


func _make_blade_label(parent: Node3D, local_pos: Vector3, yaw: float) -> Label3D:
	var l := Label3D.new()
	l.font = _sign_font
	l.font_size = BLADE_FONT_SIZE
	l.outline_size = 0
	l.pixel_size = BLADE_PIXEL_SIZE
	l.modulate = Color(0.97, 0.98, 0.96)
	l.shaded = true
	l.double_sided = false
	l.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	l.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	l.visibility_range_end = BLADE_LABEL_CULL_M
	l.visibility_range_end_margin = 10.0
	l.position = local_pos
	l.rotation.y = yaw
	parent.add_child(l)
	return l


func _update_streetname_label_pool(cam_pos: Vector3) -> void:
	_last_pool_cam_pos = cam_pos
	if _street_meta.is_empty() or _label_pool.is_empty():
		return
	var r2 := BLADE_LABEL_CULL_M * BLADE_LABEL_CULL_M
	var base_idx: int = _first[STREET_SIGN_LIST_IDX]
	var end_idx: int = base_idx + _street_meta.size()
	var near: Array[Array] = []  # [dist_sq, row_idx]
	var min_cx := floori((cam_pos.x - BLADE_LABEL_CULL_M) / GRID_M)
	var max_cx := floori((cam_pos.x + BLADE_LABEL_CULL_M) / GRID_M)
	var min_cz := floori((cam_pos.z - BLADE_LABEL_CULL_M) / GRID_M)
	var max_cz := floori((cam_pos.z + BLADE_LABEL_CULL_M) / GRID_M)
	for cx in range(min_cx, max_cx + 1):
		for cz in range(min_cz, max_cz + 1):
			var ids: PackedInt32Array = _grid.get(Vector2i(cx, cz), PackedInt32Array())
			for idx: int in ids:
				if idx < base_idx or idx >= end_idx or _broken.has(idx):
					continue
				var row := idx - base_idx
				var p: Vector3 = _street_meta[row]["pos"] as Vector3
				var dx := p.x - cam_pos.x
				var dz := p.z - cam_pos.z
				var d2 := dx * dx + dz * dz
				if d2 <= r2:
					near.append([d2, row])
	near.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) < float(b[0]))
	var count := mini(near.size(), _label_pool.size())
	for i in range(count):
		var row: int = int(near[i][1])
		var slot: Dictionary = _label_pool[i]
		var slot_root := slot["root"] as Node3D
		if int(slot["sign_row"]) != row:
			var meta: Dictionary = _street_meta[row]
			var ew_name: String = String(meta["ew_name"])
			var ns_name: String = String(meta["ns_name"])
			var ew_px := _fit_label_pixel_size(ew_name, float(meta["ew_w"]))
			var ns_px := _fit_label_pixel_size(ns_name, float(meta["ns_w"]))
			slot_root.position = meta["pos"] as Vector3
			for lbl: Label3D in [slot["ew_f"] as Label3D, slot["ew_b"] as Label3D]:
				lbl.text = ew_name
				lbl.pixel_size = ew_px
			for lbl: Label3D in [slot["ns_f"] as Label3D, slot["ns_b"] as Label3D]:
				lbl.text = ns_name
				lbl.pixel_size = ns_px
			slot["sign_row"] = row
		slot_root.visible = true
	for i in range(count, _label_pool.size()):
		var slot: Dictionary = _label_pool[i]
		slot["sign_row"] = -1
		(slot["root"] as Node3D).visible = false
