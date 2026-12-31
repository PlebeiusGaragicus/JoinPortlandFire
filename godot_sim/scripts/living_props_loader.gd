class_name LivingPropsLoader
extends Node3D
## V8 LIVING CITY PROPS: chunked GPU MultiMesh loader for the 16 Portland neighborhood props placed by
## scripts/build_v8_living_city_props.py (roll-carts, trash cans, mailboxes, Little Free Libraries, dogs,
## porch chairs, planters, AC units, picnic tables, cafe sets, traffic cones & kettle grills).
##
## Usage:
##   var props := LivingPropsLoader.new()
##   add_child(props)
##   props.build_from_json()

const ASSET_DIR: String = "res://assets_v4/"
const FADE_MARGIN: float = 12.0

## [prop / JSON key / GLB name, cull distance in metres, casts directional shadows]
const PROP_SPECS: Array[Array] = [
	["bin_garbage_gray",        180.0, true],
	["bin_recycle_blue",        180.0, true],
	["bin_compost_green",       180.0, true],
	["trash_can_city",          190.0, true],
	["mailbox_usps_blue",       220.0, true],
	["mailbox_porch_post",      160.0, true],
	["little_free_library",     220.0, true],
	["dog_golden_retriever",    170.0, true],
	["dog_labrador_black",      170.0, true],
	["porch_chair_adirondack",  170.0, true],
	["potted_plant_terracotta", 140.0, false],
	["ac_condenser_unit",       150.0, true],
	["picnic_table_park",       240.0, true],
	["cafe_table_umbrella",     240.0, true],
	["traffic_cone_orange",     160.0, false],
	["bbq_grill_charcoal",      150.0, true],
]

@export var chunk_size: float = 240.0

var chunk_nodes: Array[MultiMeshInstance3D] = []
var instance_counts: Dictionary = {}


func build_from_json(json_path: String = "res://data/living_city_props.json") -> void:
	clear()
	if not FileAccess.file_exists(json_path):
		push_warning("LivingPropsLoader: missing " + json_path)
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(json_path))
	if not parsed is Dictionary:
		push_warning("LivingPropsLoader: invalid JSON in " + json_path)
		return
	var table: Dictionary = parsed

	var total: int = 0
	for spec: Array in PROP_SPECS:
		var prop: String = spec[0]
		var items: Array = table.get(prop, [])
		if items.is_empty():
			continue
		var mesh: Mesh = _load_mesh(ASSET_DIR + prop + ".glb")
		if mesh == null:
			push_warning("LivingPropsLoader: no mesh for " + prop + " (run the Godot import first)")
			continue
		_spawn_chunks(prop, mesh, items, float(spec[1]), bool(spec[2]))
		instance_counts[prop] = items.size()
		total += items.size()
	print("  LivingPropsLoader V8: %d props of %d kinds in %d chunks" % [total, instance_counts.size(), chunk_nodes.size()])


func clear() -> void:
	for node: MultiMeshInstance3D in chunk_nodes:
		node.queue_free()
	chunk_nodes.clear()
	instance_counts.clear()


func _spawn_chunks(prop: String, mesh: Mesh, items: Array, cull_dist: float, cast_shadows: bool) -> void:
	var buckets: Dictionary = {}
	for item: Array in items:
		var key := Vector2i(floori(float(item[0]) / chunk_size), floori(float(item[2]) / chunk_size))
		if not buckets.has(key):
			buckets[key] = []
		(buckets[key] as Array).append(item)

	for key: Vector2i in buckets:
		var bucket: Array = buckets[key]
		var bounds := AABB(_item_pos(bucket[0]), Vector3.ZERO)
		for item: Array in bucket:
			bounds = bounds.expand(_item_pos(item))
		var origin: Vector3 = bounds.get_center()

		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = mesh
		mm.instance_count = bucket.size()
		for i: int in bucket.size():
			var item: Array = bucket[i]
			var item_basis := Basis(Vector3.UP, float(item[3])).scaled(Vector3.ONE * float(item[4]))
			mm.set_instance_transform(i, Transform3D(item_basis, _item_pos(item) - origin))

		var mmi := MultiMeshInstance3D.new()
		mmi.name = "LCP_%s_%d_%d" % [prop, key.x, key.y]
		mmi.multimesh = mm
		mmi.position = origin
		# Godot measures visibility range to the CENTRE of the chunk's AABB. Adding the chunk radius guarantees a
		# prop never vanishes while the camera is within cull_dist of it, even when standing at the chunk's edge.
		mmi.visibility_range_end = cull_dist + bounds.size.length() * 0.5
		mmi.visibility_range_end_margin = FADE_MARGIN
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mmi)
		chunk_nodes.append(mmi)


func _item_pos(item: Array) -> Vector3:
	return Vector3(float(item[0]), float(item[1]), float(item[2]))


func _load_mesh(path: String) -> Mesh:
	if not ResourceLoader.exists(path):
		return null
	var scene := load(path) as PackedScene
	if scene == null:
		return null
	var root: Node = scene.instantiate()
	var mesh: Mesh = null
	var stack: Array[Node] = [root]
	while mesh == null and not stack.is_empty():
		var node: Node = stack.pop_back()
		if node is MeshInstance3D:
			mesh = (node as MeshInstance3D).mesh
		stack.append_array(node.get_children())
	root.free()
	return mesh
