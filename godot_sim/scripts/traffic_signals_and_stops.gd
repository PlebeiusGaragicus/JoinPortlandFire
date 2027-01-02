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

var _host: Node = null
var _builder: Node = null
var _rows: Array[Array] = []
var _first: PackedInt32Array = PackedInt32Array()       # index of each list's first sign
var _grid: Dictionary = {}                              # Vector2i -> PackedInt32Array of sign indices
var _broken: Dictionary = {}                            # sign index -> [[MultiMesh, slot, Transform3D]]
var _solid: StaticBody3D = null
var _batched_found: bool = false


## `host` is the node whose children are the world builders (main). `instances` = sim_v4_instances.json.
func setup(host: Node, instances: Dictionary) -> void:
	name = "TrafficSignalsAndStops"
	_host = host
	restore_all_broken_signs_and_shelters()
	_rows.clear()
	_first.clear()
	_grid.clear()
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


func get_sign_count() -> int:
	return 0 if _first.is_empty() else _first[-1] + _rows[-1].size()


## Finds the shelters. They may be built after this script, so it is safe to call again until they turn up.
func refresh() -> void:
	if _batched_found or not is_instance_valid(_host):
		return
	for n in _host.get_children():
		if n is MultiMeshWorldBuilder:
			_builder = n
		elif n is BelmontDivisionLife:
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
		elif n.name == &"Portland_FMA9_V5_World":
			for c in n.get_children():
				if c is Node3D and c.scene_file_path == SHELTER_PATH and shelter_index_of(c) < 0:
					var s := Shelter.new()
					s.node = c
					s.xf = (c as Node3D).global_transform.orthonormalized()
					shelters.append(s)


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
	_broken[index] = draws
	return {"ok": true, "index": index, "kind": SIGNS[_list_of(index)][2], "transform": get_sign_transform(index), "mesh": mesh}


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
