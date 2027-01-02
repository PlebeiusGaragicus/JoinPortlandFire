class_name InteriorFurniturePhysics
extends Node3D
## V15I interior furniture collision + breakable destruction physics.
## Mirrors every bed, couch, dining table, kitchen counter, TV, lamp and chair
## drawn by DetailedBuildingInteriors and wraps the closest ones around the
## player with real solid Jolt StaticBody3D obstacles (layer 5 props) so the
## firefighter can no longer walk through living rooms, and so axe / Halligan
## swings and backdraft blasts splinter the matching piece with pooled
## RigidBody3D debris plus procedural shatter audio.
##
## Zero-cost automatic extraction: the layout is read straight from the live
## MultiMesh buffers that DetailedBuildingInteriors already built, so there is
## no second source of furniture data to keep in sync.

const CELL_M: float = 24.0                # 24 m spatial hash cell
const STREAM_IN_R: float = 22.0           # spawn colliders within this bubble
const STREAM_OUT_R: float = 28.0          # release colliders past this bubble
const MAX_BODIES: int = 90                # hard cap on live collider bodies
const MAX_DEBRIS: int = 24                # hard cap on pooled debris RigidBodies
const SPARK_POOL_SIZE: int = 4            # pooled blue-white TV flash lights
const SFX_POOL_SIZE: int = 6              # pooled 3D audio voices
const PROP_LAYER: int = 16                # Layer 5: player + tactile probes feel it
const FLOATS_PER_INSTANCE: int = 16       # 3x4 transform + colour (matches DetailedBuildingInteriors)
const MATCH_EPS: float = 0.06             # origin tolerance when zeroing live MM instances
const SPARK_DURATION: float = 0.18
const SAMPLE_RATE: int = 22050
const DEBRIS_LIFE: float = 4.6            # seconds before pooled debris is resleeved
const BLAST_IMPULSE: float = 5.2          # base impulse scale for blast/collapse throws

## MultiMesh suffix -> behavioural kind. The key is the `MM_Int_<part>` suffix
## used by DetailedBuildingInteriors._build_multimeshes() at line 1708.
const KIND_BY_PART: Dictionary = {
	"TVs": "tv",
	"Microwaves": "appliance", "CoffeeMakers": "appliance",
	"KettleToasters": "appliance", "StoveKettles": "appliance",
	"Fridges": "appliance", "Stoves": "appliance",
	"FloorLamps": "lamp", "TableLamps": "lamp",
	"Sofas": "seat", "Loveseats": "seat", "Armchairs": "seat",
	"Chairs": "seat", "Stools": "seat",
	"DiningTables": "table", "CafeTables": "table", "CoffeeTables": "table",
	"Desks": "table", "VintageDesks": "table", "ClassroomTables": "table",
	"ConsoleTables": "table", "Nightstands": "table",
	"Beds": "bed",
	"KitchenCounters": "cabinet", "KitchenIslands": "cabinet",
	"UpperCabinets": "cabinet", "Bookshelves": "cabinet",
	"UtilityShelves": "cabinet", "Dressers": "cabinet",
	"KitchenSinks": "cabinet", "ExhibitCases": "cabinet",
	"HoseRacks": "cabinet", "Vanities": "cabinet",
	"Bathtubs": "cabinet", "Toilets": "appliance",
	"WasherDryers": "appliance",
}

const NOUN_BY_PART: Dictionary = {
	"TVs": "TV", "Microwaves": "MICROWAVE",
	"CoffeeMakers": "COFFEE MAKER", "KettleToasters": "TOASTER",
	"StoveKettles": "KETTLE", "Fridges": "FRIDGE", "Stoves": "STOVE",
	"FloorLamps": "FLOOR LAMP", "TableLamps": "BEDSIDE LAMP",
	"Sofas": "COUCH", "Loveseats": "LOVESEAT", "Armchairs": "ARMCHAIR",
	"Chairs": "CHAIR", "Stools": "STOOL",
	"DiningTables": "DINING TABLE", "CafeTables": "CAFE TABLE",
	"CoffeeTables": "COFFEE TABLE", "Desks": "DESK",
	"VintageDesks": "DESK", "ClassroomTables": "CLASSROOM TABLE",
	"ConsoleTables": "CONSOLE TABLE", "Nightstands": "NIGHTSTAND",
	"Beds": "BED",
	"KitchenCounters": "KITCHEN COUNTER", "KitchenIslands": "KITCHEN ISLAND",
	"UpperCabinets": "UPPER CABINET", "Bookshelves": "BOOKSHELF",
	"UtilityShelves": "UTILITY SHELF", "Dressers": "DRESSER",
	"KitchenSinks": "KITCHEN SINK", "ExhibitCases": "EXHIBIT CASE",
	"HoseRacks": "HOSE RACK", "Vanities": "VANITY",
	"Bathtubs": "BATHTUB", "Toilets": "TOILET",
	"WasherDryers": "WASHER",
}

const VERB_BY_KIND: Dictionary = {
	"tv": "SMASHED", "appliance": "KNOCKED OUT",
	"lamp": "SHATTERED", "seat": "SPLINTERED",
	"table": "SPLINTERED", "bed": "FLIPPED",
	"cabinet": "BROKE INTO",
}

## How many hits the piece absorbs before it breaks (large soft / boxed pieces take 2).
const HIT_LIMIT: Dictionary = {
	"tv": 1, "appliance": 1, "lamp": 1, "seat": 1,
	"table": 1, "bed": 2, "cabinet": 2,
}

## Extra parts hidden together with the primary piece (they share the same
## instance transform origin, placed by DetailedBuildingInteriors._dress_piece).
const PAIRED_PARTS: Dictionary = {
	"TVs": ["TVScreens"],
	"Beds": ["Mattresses", "Blankets"],
	"FloorLamps": ["LampShades"],
	"TableLamps": ["LampShades"],
	"Vanities": ["VanityTops"],
	"KitchenCounters": ["CoffeeMakers", "Microwaves", "KettleToasters"],
	"KitchenSinks": ["SinkFixtures"],
	"Stoves": ["StoveKettles"],
	"Nightstands": ["TableLamps", "LampShades"],
}

## Number and colour of pooled debris shards spawned per kind.
const DEBRIS_COUNT: Dictionary = {
	"tv": 7, "appliance": 4, "lamp": 5, "seat": 5,
	"table": 6, "bed": 4, "cabinet": 6,
}

const DEBRIS_COLOR: Dictionary = {
	"tv": Color(0.07, 0.08, 0.10),
	"appliance": Color(0.78, 0.80, 0.84),
	"lamp": Color(0.94, 0.90, 0.78),
	"seat": Color(0.58, 0.38, 0.22),
	"table": Color(0.50, 0.34, 0.21),
	"bed": Color(0.90, 0.88, 0.82),
	"cabinet": Color(0.50, 0.40, 0.28),
}

const SFX_BY_KIND: Dictionary = {
	"tv": "tv_shatter",
	"appliance": "metal_clatter",
	"lamp": "glass_ceramic",
	"seat": "wood_splinter",
	"table": "wood_splinter",
	"bed": "thud_soft",
	"cabinet": "wood_splinter",
}


class FurnitureItem:
	extends RefCounted
	var kind: String = ""
	var part: String = ""
	var interior_ref: Object = null      # DetailedBuildingInteriors.Interior
	var interior_index: int = 0
	var inst_index: int = 0              # instance index inside interior.buffers[part]
	var original_xf: Transform3D = Transform3D.IDENTITY
	var mesh_aabb: AABB = AABB()
	var world_center: Vector3 = Vector3.ZERO
	var obb_size: Vector3 = Vector3.ONE
	var tint_color: Color = Color.WHITE
	var hits: int = 0
	var broken: bool = false
	var body: StaticBody3D = null
	var active: bool = false
	var paired: PackedStringArray = PackedStringArray()


var _items: Array = []                    # FurnitureItem list
var _cells: Dictionary = {}               # Vector2i -> PackedInt32Array
var _active_set: Dictionary = {}          # item_idx -> true (live StaticBody3D)
var _interiors_root: Node3D = null
var _mm_nodes: Dictionary = {}            # "Sofas" -> MultiMeshInstance3D
var _audio_mgr: Node = null

var _debris_holder: Node3D = null
var _pool: Array = []                     # RigidBody3D pool
var _pool_until: PackedFloat32Array       # resleep time per pooled debris body
var _next_pool_i: int = 0

var _spark_holder: Node3D = null
var _spark_pool: Array = []               # OmniLight3D pool
var _spark_expiry: PackedFloat32Array
var _next_spark_i: int = 0

var _sfx_holder: Node3D = null
var _sfx_pool: Array = []                 # AudioStreamPlayer3D pool
var _sfx_streams: Dictionary = {}         # name -> AudioStreamWAV
var _next_sfx_i: int = 0

var _clock: float = 0.0
var _last_actor: Vector3 = Vector3(INF, INF, INF)

var _rng: RandomNumberGenerator = RandomNumberGenerator.new()


# ------------------------------------------------------------------ setup

func setup(interiors_root: Node3D, audio_mgr: Node = null) -> void:
	name = "InteriorFurniturePhysics"
	_interiors_root = interiors_root
	_audio_mgr = audio_mgr
	_rng.randomize()
	_items.clear()
	_cells.clear()
	_active_set.clear()
	_mm_nodes.clear()
	if interiors_root == null:
		push_warning("InteriorFurniturePhysics: no interiors_root supplied")
		return

	for child in interiors_root.get_children():
		var mmi := child as MultiMeshInstance3D
		if mmi == null:
			continue
		var nm := String(mmi.name)
		if nm.begins_with("MM_Int_"):
			_mm_nodes[nm.substr(7)] = mmi

	var interiors_list: Variant = interiors_root.get("interiors")
	if typeof(interiors_list) != TYPE_ARRAY:
		push_warning("InteriorFurniturePhysics: interiors_root has no .interiors list")
		return
	var arr := interiors_list as Array
	for i in range(arr.size()):
		var it: Object = arr[i]
		if it == null:
			continue
		var buffers_var: Variant = it.get("buffers")
		if typeof(buffers_var) != TYPE_DICTIONARY:
			continue
		var buffers := buffers_var as Dictionary
		for part_var in buffers:
			var part := String(part_var)
			if not KIND_BY_PART.has(part):
				continue
			var mmi: MultiMeshInstance3D = _mm_nodes.get(part, null) as MultiMeshInstance3D
			if mmi == null or mmi.multimesh == null or mmi.multimesh.mesh == null:
				continue
			var mesh_aabb: AABB = _mesh_bounds(mmi.multimesh.mesh)
			if mesh_aabb.size.length_squared() < 0.0001:
				continue
			var raw_buf: Variant = buffers[part]
			if typeof(raw_buf) != TYPE_PACKED_FLOAT32_ARRAY:
				continue
			var buf: PackedFloat32Array = raw_buf
			@warning_ignore("integer_division")
			var n := buf.size() / FLOATS_PER_INSTANCE
			for inst in range(n):
				_ingest(it, i, part, inst, buf, mesh_aabb)

	_build_grid()
	_build_debris_pool()
	_build_spark_pool()
	_build_sfx_pool()
	_bake_sfx_samples()
	set_process(true)
	print("  InteriorFurniturePhysics: %d furniture items across %d cells, %d MultiMesh archetypes indexed" % [
		_items.size(), _cells.size(), _mm_nodes.size()
	])


func _mesh_bounds(mesh: Mesh) -> AABB:
	## Exact local AABB extraction compatible with both procedural ArrayMeshes and imported/runtime GLB meshes.
	var bb: AABB = mesh.get_aabb()
	if bb.size.length_squared() >= 0.0001:
		return bb
	var have := false
	for s in range(mesh.get_surface_count()):
		var arr := mesh.surface_get_arrays(s)
		if arr.size() <= Mesh.ARRAY_VERTEX or arr[Mesh.ARRAY_VERTEX] == null:
			continue
		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		for v in verts:
			if not have:
				bb = AABB(v, Vector3.ZERO)
				have = true
			else:
				bb = bb.expand(v)
	return bb


func _ingest(it: Object, it_idx: int, part: String, inst: int, buf: PackedFloat32Array, mesh_aabb: AABB) -> void:
	var base := inst * FLOATS_PER_INSTANCE
	if base + 15 >= buf.size():
		return
	# Row-major 3x4 packed by DetailedBuildingInteriors._emit() at line 1340.
	var b := Basis(
		Vector3(buf[base + 0], buf[base + 4], buf[base + 8]),
		Vector3(buf[base + 1], buf[base + 5], buf[base + 9]),
		Vector3(buf[base + 2], buf[base + 6], buf[base + 10]),
	)
	var origin := Vector3(buf[base + 3], buf[base + 7], buf[base + 11])
	if b.x.length_squared() < 0.0001 and b.y.length_squared() < 0.0001:
		return   # zeroed entry (already smashed in a prior session state)
	var sc := b.get_scale().abs()
	var xf := Transform3D(b, origin)
	var local_center := mesh_aabb.position + mesh_aabb.size * 0.5
	var world_center := xf * local_center
	var item := FurnitureItem.new()
	item.kind = KIND_BY_PART[part]
	item.part = part
	item.interior_ref = it
	item.interior_index = it_idx
	item.inst_index = inst
	item.original_xf = xf
	item.mesh_aabb = mesh_aabb
	item.world_center = world_center
	item.obb_size = Vector3(
		maxf(mesh_aabb.size.x * sc.x, 0.12),
		maxf(mesh_aabb.size.y * sc.y, 0.12),
		maxf(mesh_aabb.size.z * sc.z, 0.12),
	)
	item.tint_color = Color(
		clampf(buf[base + 12], 0.05, 1.0),
		clampf(buf[base + 13], 0.05, 1.0),
		clampf(buf[base + 14], 0.05, 1.0),
	)
	item.paired = PAIRED_PARTS.get(part, PackedStringArray()) as PackedStringArray
	_items.append(item)


func _build_grid() -> void:
	_cells.clear()
	for i in range(_items.size()):
		var k := _cell_key(_items[i].world_center)
		var arr: PackedInt32Array = _cells.get(k, PackedInt32Array()) as PackedInt32Array
		arr.append(i)
		_cells[k] = arr


func _cell_key(p: Vector3) -> Vector2i:
	return Vector2i(int(floorf(p.x / CELL_M)), int(floorf(p.z / CELL_M)))


# ------------------------------------------------------------------ streaming

func update_around(actor_pos: Vector3) -> void:
	_last_actor = actor_pos
	if _items.is_empty():
		return

	var to_drop: Array = []
	for idx in _active_set:
		var item = _items[idx]
		if item.broken or actor_pos.distance_to(item.world_center) > STREAM_OUT_R:
			_despawn_body(item)
			to_drop.append(idx)
	for idx in to_drop:
		_active_set.erase(idx)

	var ck := _cell_key(actor_pos)
	var r_cells := int(ceilf(STREAM_OUT_R / CELL_M)) + 1
	var spawn_candidates: Array = []
	for cx in range(-r_cells, r_cells + 1):
		for cz in range(-r_cells, r_cells + 1):
			var k := Vector2i(ck.x + cx, ck.y + cz)
			if not _cells.has(k):
				continue
			var arr: PackedInt32Array = _cells[k] as PackedInt32Array
			for idx in arr:
				if _active_set.has(idx):
					continue
				var item = _items[idx]
				if item.broken:
					continue
				var d := actor_pos.distance_to(item.world_center)
				if d > STREAM_IN_R:
					continue
				spawn_candidates.append({"i": idx, "d": d})
	spawn_candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["d"]) < float(b["d"]))
	for c in spawn_candidates:
		if _active_set.size() >= MAX_BODIES:
			break
		var idx: int = int(c["i"])
		var item = _items[idx]
		_spawn_body(item)
		_active_set[idx] = true


func _spawn_body(item) -> void:
	if item.body != null and is_instance_valid(item.body):
		return
	var sb := StaticBody3D.new()
	sb.name = "FurnBody_" + item.part
	sb.collision_layer = PROP_LAYER
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = item.obb_size
	cs.shape = bx
	sb.add_child(cs)
	add_child(sb)
	# Orthonormalized orientation at exact world_center keeps Jolt BoxShape3D 1:1 with sculpted GLB bounds.
	sb.global_transform = Transform3D(item.original_xf.basis.orthonormalized(), item.world_center)
	item.body = sb
	item.active = true


func _despawn_body(item) -> void:
	if item.body != null and is_instance_valid(item.body):
		item.body.queue_free()
	item.body = null
	item.active = false


# ------------------------------------------------------------------ destruction

func apply_tool_hit(hit_pos: Vector3, hit_dir: Vector3, tool_id: String, radius_m: float = 1.65) -> Dictionary:
	var has_dir := hit_dir.length_squared() > 0.001
	var fwd := hit_dir.normalized() if has_dir else Vector3.ZERO
	var best = null
	var best_score := INF
	for idx in _active_set:
		var item = _items[idx]
		if item.broken:
			continue
		var d := hit_pos.distance_to(item.world_center)
		if d > radius_m:
			continue
		var score := d
		if has_dir:
			var v: Vector3 = item.world_center - hit_pos
			var l: float = v.length()
			if l > 0.01:
				var dotv := fwd.dot(v / l)
				if dotv < -0.2:
					continue   # strictly behind the swinger
				score -= 0.4 * dotv
		if score < best_score:
			best_score = score
			best = item
	if best == null:
		return {"hit": false}
	# Axe / Halligan / maul all destroy; pushes (hand, foot) only dent.
	var is_destroyer := tool_id in ["axe", "halligan", "maul", "saw", "pike_pole", "sledge", "chainsaw"]
	best.hits += 1
	var limit := int(HIT_LIMIT.get(best.kind, 1))
	if not is_destroyer and best.kind in ["cabinet", "bed", "seat", "table"]:
		# Bare-hand shoves never break wood / upholstery; they just bump the piece.
		return {
			"hit": true, "kind": best.kind,
			"label": "BUMPED %s" % NOUN_BY_PART.get(best.part, "FURNITURE"),
			"broken": false,
		}
	if best.hits < limit:
		return {
			"hit": true, "kind": best.kind,
			"label": "%s %s" % ["DENTED", NOUN_BY_PART.get(best.part, "FURNITURE")],
			"broken": false,
		}
	return _destroy(best, hit_dir)


func apply_blast_or_collapse(origin: Vector3, radius_m: float = 5.5) -> int:
	var hits := 0
	# Break every active piece inside the blast bubble, then throw some debris.
	var victims: Array = []
	for idx in _active_set:
		var item = _items[idx]
		if item.broken:
			continue
		if origin.distance_to(item.world_center) <= radius_m:
			victims.append(item)
	# Also sweep the spatial grid for nearby intact (non-streamed) pieces so chairs
	# in the next room over still fly when a backdraft blows the wall out.
	var ck := _cell_key(origin)
	var r_cells := int(ceilf(radius_m / CELL_M)) + 1
	var seen: Dictionary = {}
	for v in victims:
		seen[v] = true
	for cx in range(-r_cells, r_cells + 1):
		for cz in range(-r_cells, r_cells + 1):
			var k := Vector2i(ck.x + cx, ck.y + cz)
			if not _cells.has(k):
				continue
			var arr: PackedInt32Array = _cells[k] as PackedInt32Array
			for idx in arr:
				var item = _items[idx]
				if item.broken or seen.has(item):
					continue
				if origin.distance_to(item.world_center) <= radius_m:
					victims.append(item)
					seen[item] = true
	for item in victims:
		var v: Vector3 = item.world_center - origin
		var l: float = v.length()
		var dir: Vector3 = v / l if l > 0.001 else Vector3.UP
		# Blast-scaled outward direction so the destroyed piece tumbles the right way.
		_destroy(item, dir * BLAST_IMPULSE)
		hits += 1
	return hits


func _destroy(item, dir: Vector3) -> Dictionary:
	item.broken = true
	_despawn_body(item)
	_hide_visual(item)
	_spawn_debris(item, dir)
	_emit_kind_effect(item, dir)
	if _active_set.has(_item_index(item)):
		_active_set.erase(_item_index(item))
	var label := "%s %s!" % [
		VERB_BY_KIND.get(item.kind, "BROKE"),
		NOUN_BY_PART.get(item.part, "FURNITURE"),
	]
	return {
		"hit": true, "kind": item.kind,
		"label": label, "broken": true,
		"position": item.world_center,
	}


func _item_index(item) -> int:
	# Linear scan: only called on destroy, so cost is trivial.
	for i in range(_items.size()):
		if _items[i] == item:
			return i
	return -1


# ------------------------------------------------------------------ visual hide / restore

func _hide_visual(item) -> void:
	# 1. Permanently zero the transform in the interior buffer so future
	#    _upload() calls from DetailedBuildingInteriors keep the piece hidden.
	_zero_buffer_entry(item.interior_ref, item.part, item.inst_index)
	# 2. Also hide the live MultiMesh instance right now (the camera may not
	#    move again soon, so we don't rely on a reupload).
	_zero_live_mm_matching(item.part, item.original_xf)
	# 3. Paired props (TV screen, mattress, lampshade) share the origin: hide them too.
	for paired in item.paired:
		_zero_paired(item.interior_ref, String(paired), item.original_xf)


func _zero_buffer_entry(it: Object, part: String, inst_index: int) -> void:
	if it == null:
		return
	var buffers_var: Variant = it.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	if not buffers.has(part):
		return
	var buf: PackedFloat32Array = buffers[part] as PackedFloat32Array
	var base := inst_index * FLOATS_PER_INSTANCE
	if base + 11 >= buf.size():
		return
	for k in range(12):
		buf[base + k] = 0.0
	buffers[part] = buf
	it.set("buffers", buffers)


func _zero_live_mm_matching(part: String, xf: Transform3D, eps: float = MATCH_EPS) -> void:
	var mmi: MultiMeshInstance3D = _mm_nodes.get(part, null) as MultiMeshInstance3D
	if mmi == null or mmi.multimesh == null:
		return
	var mm := mmi.multimesh
	var count := mm.instance_count
	var target := xf.origin
	var eps_sq := eps * eps
	for i in range(count):
		var t := mm.get_instance_transform(i)
		if t.origin.distance_squared_to(target) < eps_sq:
			mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3.ZERO))
			return


func _zero_paired(it: Object, part: String, xf: Transform3D) -> void:
	# Paired props (TVScreens, Mattresses, Blankets, LampShades, VanityTops,
	# SinkFixtures, StoveKettles, TableLamps, counter appliances) share the parent's
	# origin (or for bedside LampShades, sit within ~0.18 m of the nightstand origin).
	var eps := 0.24 if part == "LampShades" else MATCH_EPS
	if it == null:
		return
	var buffers_var: Variant = it.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	if not buffers.has(part):
		_zero_live_mm_matching(part, xf, eps)
		return
	var buf: PackedFloat32Array = buffers[part] as PackedFloat32Array
	var target := xf.origin
	var eps_sq := eps * eps
	var n := buf.size() / FLOATS_PER_INSTANCE
	var changed := false
	for inst in range(n):
		var base := inst * FLOATS_PER_INSTANCE
		var o := Vector3(buf[base + 3], buf[base + 7], buf[base + 11])
		if o.distance_squared_to(target) < eps_sq:
			for k in range(12):
				buf[base + k] = 0.0
			changed = true
	if changed:
		buffers[part] = buf
		it.set("buffers", buffers)
	_zero_live_mm_matching(part, xf, eps)


func _restore_visual(item) -> void:
	if item.interior_ref == null:
		return
	var buffers_var: Variant = item.interior_ref.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	_restore_buffer(buffers, item.part, item.inst_index, item.original_xf)
	for paired in item.paired:
		# Paired entries can't be restored without the original paired transforms,
		# which we don't store. The paired pieces stay gone; this is fine because
		# reset_all() is only meant for debug / dev flows.
		pass
	item.interior_ref.set("buffers", buffers)


func _restore_buffer(buffers: Dictionary, part: String, inst_index: int, xf: Transform3D) -> void:
	if not buffers.has(part):
		return
	var buf: PackedFloat32Array = buffers[part] as PackedFloat32Array
	var base := inst_index * FLOATS_PER_INSTANCE
	if base + 11 >= buf.size():
		return
	var b := xf.basis
	var o := xf.origin
	buf[base + 0] = b.x.x; buf[base + 1] = b.y.x; buf[base + 2] = b.z.x; buf[base + 3] = o.x
	buf[base + 4] = b.x.y; buf[base + 5] = b.y.y; buf[base + 6] = b.z.y; buf[base + 7] = o.y
	buf[base + 8] = b.x.z; buf[base + 9] = b.y.z; buf[base + 10] = b.z.z; buf[base + 11] = o.z
	buffers[part] = buf


# ------------------------------------------------------------------ debris pool

func _build_debris_pool() -> void:
	if _debris_holder != null and is_instance_valid(_debris_holder):
		_debris_holder.queue_free()
	_debris_holder = Node3D.new()
	_debris_holder.name = "FurnitureDebrisPool"
	add_child(_debris_holder)
	_pool.clear()
	_pool_until = PackedFloat32Array()
	for i in range(MAX_DEBRIS):
		var rb := RigidBody3D.new()
		rb.name = "Debris_%d" % i
		rb.collision_layer = PROP_LAYER
		rb.collision_mask = 1               # world
		rb.gravity_scale = 1.0
		rb.mass = 2.0
		rb.linear_damp = 1.4
		rb.angular_damp = 1.8
		rb.can_sleep = true
		rb.sleeping = true
		rb.freeze = true
		rb.visible = false
		var cs := CollisionShape3D.new()
		var bx := BoxShape3D.new()
		bx.size = Vector3(0.18, 0.12, 0.18)
		cs.shape = bx
		rb.add_child(cs)
		var mi := MeshInstance3D.new()
		mi.name = "DebrisMesh"
		var mesh := BoxMesh.new()
		mesh.size = Vector3(0.18, 0.12, 0.18)
		mi.mesh = mesh
		var mat := StandardMaterial3D.new()
		mat.albedo_color = Color(0.5, 0.4, 0.3)
		mat.roughness = 0.85
		mi.set_surface_override_material(0, mat)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		rb.add_child(mi)
		_debris_holder.add_child(rb)
		_pool.append(rb)
		_pool_until.append(0.0)


func _spawn_debris(item, dir: Vector3) -> void:
	var n := int(DEBRIS_COUNT.get(item.kind, 4))
	var base_col: Color = DEBRIS_COLOR.get(item.kind, Color(0.5, 0.4, 0.3))
	var col: Color = base_col.lerp(item.tint_color, 0.65) if item.tint_color != Color.WHITE else base_col
	var throw := dir
	if throw.length() < 0.001:
		throw = Vector3(_rng.randf_range(-1.0, 1.0), 0.6, _rng.randf_range(-1.0, 1.0))
	else:
		throw = throw.normalized()
	var mid: Vector3 = item.world_center + Vector3.UP * (item.obb_size.y * 0.35)
	for k in range(n):
		var rb: RigidBody3D = _pool[_next_pool_i]
		_pool_until[_next_pool_i] = _clock + DEBRIS_LIFE
		_next_pool_i = (_next_pool_i + 1) % _pool.size()
		# Size varies by kind: TV shards are thinner, wood legs are longer, cushions squarer.
		var shard_size := _shard_size(item.kind, k)
		_set_debris_mesh(rb, shard_size, col)
		rb.freeze = true
		rb.sleeping = true
		rb.visible = true
		var off := Vector3(
			_rng.randf_range(-0.4, 0.4),
			_rng.randf_range(0.02, 0.5),
			_rng.randf_range(-0.4, 0.4),
		) * clampf(item.obb_size.length() * 0.35, 0.2, 1.2)
		rb.global_transform = Transform3D(
			Basis.from_euler(Vector3(
				_rng.randf_range(-PI, PI),
				_rng.randf_range(-PI, PI),
				_rng.randf_range(-PI, PI),
			)),
			mid + off,
		)
		rb.freeze = false
		rb.sleeping = false
		var impulse := (throw + Vector3.UP * 0.4 + Vector3(
			_rng.randf_range(-0.6, 0.6),
			_rng.randf_range(0.0, 0.6),
			_rng.randf_range(-0.6, 0.6),
		)) * _rng.randf_range(1.1, 2.4)
		rb.linear_velocity = impulse
		rb.angular_velocity = Vector3(
			_rng.randf_range(-6.0, 6.0),
			_rng.randf_range(-6.0, 6.0),
			_rng.randf_range(-6.0, 6.0),
		)


func _shard_size(kind: String, k: int) -> Vector3:
	match kind:
		"tv":
			if k < 3:
				# Dark shattered glass shards: thin and wide
				return Vector3(
					_rng.randf_range(0.10, 0.22),
					0.010,
					_rng.randf_range(0.10, 0.22),
				)
			# Cracked plastic / wood casing
			return Vector3(
				_rng.randf_range(0.10, 0.22),
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.03, 0.09),
			)
		"appliance":
			return Vector3(
				_rng.randf_range(0.08, 0.18),
				_rng.randf_range(0.06, 0.12),
				_rng.randf_range(0.08, 0.18),
			)
		"lamp":
			if k < 2:
				# Bulb glass shards
				return Vector3(0.05, 0.010, 0.05)
			return Vector3(
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.06, 0.18),
				_rng.randf_range(0.04, 0.10),
			)
		"table", "cabinet":
			# Wooden planks / legs
			return Vector3(
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.18, 0.42),
			)
		"seat":
			if k % 2 == 0:
				# Cushion chunks
				return Vector3(
					_rng.randf_range(0.18, 0.30),
					_rng.randf_range(0.10, 0.18),
					_rng.randf_range(0.18, 0.30),
				)
			# Splintered frame sticks
			return Vector3(
				_rng.randf_range(0.04, 0.08),
				_rng.randf_range(0.04, 0.08),
				_rng.randf_range(0.18, 0.38),
			)
		"bed":
			return Vector3(
				_rng.randf_range(0.26, 0.42),
				_rng.randf_range(0.08, 0.14),
				_rng.randf_range(0.26, 0.42),
			)
		_:
			return Vector3(0.14, 0.10, 0.14)


func _set_debris_mesh(rb: RigidBody3D, size: Vector3, col: Color) -> void:
	var cs := rb.get_child(0) as CollisionShape3D
	var mi := rb.get_child(1) as MeshInstance3D
	if cs != null:
		var bx := cs.shape as BoxShape3D
		if bx != null:
			bx.size = size
	if mi != null:
		var mesh := mi.mesh as BoxMesh
		if mesh != null:
			mesh.size = size
		var mat := mi.get_surface_override_material(0) as StandardMaterial3D
		if mat == null:
			mat = StandardMaterial3D.new()
			mi.set_surface_override_material(0, mat)
		mat.albedo_color = col
		mat.metallic = 0.1 if col.r > 0.7 and col.g > 0.7 else 0.0


func _return_debris(rb: RigidBody3D) -> void:
	rb.freeze = true
	rb.sleeping = true
	rb.linear_velocity = Vector3.ZERO
	rb.angular_velocity = Vector3.ZERO
	rb.visible = false


# ------------------------------------------------------------------ spark pool (TV electric pop)

func _build_spark_pool() -> void:
	if _spark_holder != null and is_instance_valid(_spark_holder):
		_spark_holder.queue_free()
	_spark_holder = Node3D.new()
	_spark_holder.name = "FurnitureSparkPool"
	add_child(_spark_holder)
	_spark_pool.clear()
	_spark_expiry = PackedFloat32Array()
	for i in range(SPARK_POOL_SIZE):
		var l := OmniLight3D.new()
		l.name = "Spark_%d" % i
		l.light_color = Color(0.72, 0.84, 1.0)
		l.light_energy = 0.0
		l.omni_range = 6.5
		l.omni_attenuation = 1.6
		l.shadow_enabled = false
		l.visible = false
		_spark_holder.add_child(l)
		_spark_pool.append(l)
		_spark_expiry.append(0.0)


func _pop_spark(at: Vector3) -> void:
	if _spark_pool.is_empty():
		return
	var l: OmniLight3D = _spark_pool[_next_spark_i]
	_spark_expiry[_next_spark_i] = _clock + SPARK_DURATION
	_next_spark_i = (_next_spark_i + 1) % _spark_pool.size()
	l.global_position = at
	l.light_energy = 4.5
	l.visible = true


# ------------------------------------------------------------------ audio

func _build_sfx_pool() -> void:
	if _sfx_holder != null and is_instance_valid(_sfx_holder):
		_sfx_holder.queue_free()
	_sfx_holder = Node3D.new()
	_sfx_holder.name = "FurnitureSFXPool"
	add_child(_sfx_holder)
	_sfx_pool.clear()
	for i in range(SFX_POOL_SIZE):
		var p := AudioStreamPlayer3D.new()
		p.name = "FSFX_%d" % i
		p.unit_size = 6.0
		p.max_distance = 60.0
		p.attenuation_model = AudioStreamPlayer3D.ATTENUATION_INVERSE_DISTANCE
		_sfx_holder.add_child(p)
		_sfx_pool.append(p)


func _bake_sfx_samples() -> void:
	_sfx_streams.clear()
	_sfx_streams["tv_shatter"] = _bake_wav(_render_tv_shatter())
	_sfx_streams["glass_ceramic"] = _bake_wav(_render_glass_ceramic())
	_sfx_streams["wood_splinter"] = _bake_wav(_render_wood_splinter())
	_sfx_streams["metal_clatter"] = _bake_wav(_render_metal_clatter())
	_sfx_streams["thud_soft"] = _bake_wav(_render_thud_soft())


func _bake_wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SAMPLE_RATE
	wav.stereo = false
	wav.loop_mode = AudioStreamWAV.LOOP_DISABLED
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var s := clampf(samples[i], -1.0, 1.0)
		var v := int(roundf(s * 32767.0))
		bytes[i * 2 + 0] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav


func _rng_noise(rng: RandomNumberGenerator) -> float:
	return rng.randf_range(-1.0, 1.0)


func _render_tv_shatter() -> PackedFloat32Array:
	# Short electrical pop + bright glass burst + shower of dry rings.
	var rng := RandomNumberGenerator.new()
	rng.seed = 991
	var dur := 0.82
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	# Electrical crack envelope (first 40 ms)
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		# Initial zap
		if t < 0.04:
			var env := exp(-t * 90.0)
			s += env * (0.7 * sin(TAU * 1800.0 * t) + 0.5 * _rng_noise(rng))
		# Bright shattered-glass burst
		if t < 0.20:
			var env2 := exp(-t * 14.0)
			s += env2 * 0.85 * _rng_noise(rng)
		# Shower of ringing shards falling
		if t > 0.05 and t < 0.78:
			var env3 := exp(-(t - 0.05) * 3.8)
			s += env3 * 0.45 * _rng_noise(rng) * (0.5 + 0.5 * sin(TAU * 3200.0 * t))
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_glass_ceramic() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 317
	var dur := 0.70
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		if t < 0.18:
			var env := exp(-t * 12.0)
			s += env * 0.9 * _rng_noise(rng)
		if t < 0.6:
			var env2 := exp(-t * 4.0)
			s += env2 * 0.4 * _rng_noise(rng) * sin(TAU * (2400.0 + 600.0 * sin(t * 20.0)) * t)
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_wood_splinter() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 131
	var dur := 0.60
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	# Hard click + resonant board cracks + short tail
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		if t < 0.008:
			s += 0.95 * _rng_noise(rng)
		if t < 0.14:
			var env := exp(-t * 20.0)
			s += env * (0.6 * sin(TAU * 220.0 * t) + 0.35 * sin(TAU * 420.0 * t))
		if t < 0.5:
			var env2 := exp(-t * 6.5)
			s += env2 * 0.35 * _rng_noise(rng)
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_metal_clatter() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 449
	var dur := 0.68
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	var hits: PackedFloat32Array = PackedFloat32Array()
	for k in range(7):
		hits.append(rng.randf_range(0.0, 0.55))
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		for h in hits:
			var dt := t - h
			if dt > 0.0 and dt < 0.14:
				var env := exp(-dt * 36.0)
				s += env * (0.65 * sin(TAU * (1800.0 + 420.0 * sin(dt * 160.0)) * dt) + 0.25 * _rng_noise(rng))
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_thud_soft() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 73
	var dur := 0.50
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		if t < 0.20:
			var env := exp(-t * 16.0)
			s += env * (0.9 * sin(TAU * 92.0 * t) + 0.35 * _rng_noise(rng))
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _play_sfx(nm: String, at: Vector3, volume_db: float = -2.0) -> void:
	if not _sfx_streams.has(nm) or _sfx_pool.is_empty():
		return
	var p: AudioStreamPlayer3D = _sfx_pool[_next_sfx_i]
	_next_sfx_i = (_next_sfx_i + 1) % _sfx_pool.size()
	p.stop()
	p.stream = _sfx_streams[nm]
	p.volume_db = volume_db
	p.pitch_scale = 0.9 + _rng.randf_range(0.0, 0.25)
	p.global_position = at
	p.play()


func _emit_kind_effect(item, dir: Vector3) -> void:
	var sfx := String(SFX_BY_KIND.get(item.kind, "wood_splinter"))
	_play_sfx(sfx, item.world_center, -2.0)
	if item.kind == "tv":
		_pop_spark(item.world_center + Vector3(0.0, item.obb_size.y * 0.3, 0.0))
		_play_sfx("glass_ceramic", item.world_center, -6.0)
	elif item.kind == "lamp":
		_pop_spark(item.world_center + Vector3(0.0, item.obb_size.y * 0.5, 0.0))
	# Outbound audio-manager broadcast so main.gd / HUD haptic layer can react.
	if _audio_mgr != null and is_instance_valid(_audio_mgr) and _audio_mgr.has_method("on_furniture_destroyed"):
		_audio_mgr.call("on_furniture_destroyed", item.kind, item.part, item.world_center)


# ------------------------------------------------------------------ reset + tick

func reset_all() -> void:
	for item in _items:
		if item.broken:
			_restore_visual(item)
		item.broken = false
		item.hits = 0
		if item.body != null and is_instance_valid(item.body):
			item.body.queue_free()
		item.body = null
		item.active = false
	_active_set.clear()
	for rb in _pool:
		if is_instance_valid(rb):
			_return_debris(rb)
	for i in range(_spark_pool.size()):
		var l: OmniLight3D = _spark_pool[i]
		if is_instance_valid(l):
			l.visible = false
			l.light_energy = 0.0
		_spark_expiry[i] = 0.0
	if _last_actor.x != INF:
		update_around(_last_actor)


func _process(delta: float) -> void:
	_clock += delta
	# Spark fade
	for i in range(_spark_pool.size()):
		var l: OmniLight3D = _spark_pool[i]
		if not is_instance_valid(l) or not l.visible:
			continue
		var left := _spark_expiry[i] - _clock
		if left <= 0.0:
			l.visible = false
			l.light_energy = 0.0
		else:
			l.light_energy = clampf(left / SPARK_DURATION, 0.0, 1.0) * 4.5
	# Debris resleep once their life expires AND they have settled
	for i in range(_pool.size()):
		if _pool_until[i] <= 0.0:
			continue
		if _clock >= _pool_until[i]:
			var rb: RigidBody3D = _pool[i]
			if is_instance_valid(rb):
				_return_debris(rb)
			_pool_until[i] = 0.0


# ------------------------------------------------------------------ introspection (for main.gd HUD / debug)

func active_body_count() -> int:
	return _active_set.size()


func total_item_count() -> int:
	return _items.size()


func broken_count() -> int:
	var n := 0
	for item in _items:
		if item.broken:
			n += 1
	return n
