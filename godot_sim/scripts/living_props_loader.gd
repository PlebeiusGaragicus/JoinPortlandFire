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
const FADE_MARGIN: float = 10.0
const CULL_MAX_M: float = 115.0           ## Ceiling for every chunk's visibility_range_end
const SHADOW_REACH_M: float = 45.0        ## Large props cast no shadow past this distance
const HERO_CLEAR_MARGIN_M: float = 1.2    ## Kept free around each hero's shell_cut: entrance walks and stairs
const HERO_CELL_M: float = 64.0

## Cleared props keep their MultiMesh slot, because WorldDestructionAndFire finds an instance by counting the JSON rows
## before it. Not exactly zero, so the basis stays invertible; YardAndPropPhysicsStreamer skips anything this small.
const CLEARED_SCALE: float = 0.00001

## [prop / JSON key / GLB name, draw distance in metres, casts directional shadows, render layer]
## The engine measures visibility_range_end to the chunk's centre, so a chunk ends at draw distance + its own radius.
## Only the large outdoor props (picnic tables, cafe umbrellas) cast shadows, and only within SHADOW_REACH_M.
const PROP_SPECS: Array[Array] = [
	["bin_garbage_gray",         45.0, false, 8],
	["bin_recycle_blue",         45.0, false, 8],
	["bin_compost_green",        45.0, false, 8],
	["trash_can_city",           58.0, false, 8],
	["mailbox_usps_blue",        58.0, false, 8],
	["mailbox_porch_post",       45.0, false, 8],
	["little_free_library",      58.0, false, 8],
	# V16: static statue dogs retired — LivingNPCs spawns 18-bone animated living dogs & cats!
	["porch_chair_adirondack",   45.0, false, 8],
	["potted_plant_terracotta",  45.0, false, 8],
	["ac_condenser_unit",        45.0, false, 8],
	["picnic_table_park",        75.0, true,  1],
	["cafe_table_umbrella",      75.0, true,  1],
	["traffic_cone_orange",      45.0, false, 8],
	["bbq_grill_charcoal",       45.0, false, 8],
]

@export var chunk_size: float = 100.0

var chunk_nodes: Array[MultiMeshInstance3D] = []
var instance_counts: Dictionary = {}
var hero_cleared: int = 0                 ## Props left out because they stood on a hero landmark or its entrance

var _hero_grid: Dictionary = {}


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
	_hero_grid = hero_clear_grid()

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
		var shown: int = _spawn_chunks(prop, mesh, items, float(spec[1]), bool(spec[2]), int(spec[3]))
		instance_counts[prop] = shown
		total += shown
	print("  LivingPropsLoader V8: %d props of %d kinds in %d chunks (%d cleared off hero landmarks)" % [
		total, instance_counts.size(), chunk_nodes.size(), hero_cleared])


## Footprints of all V16 hero landmarks (every non-empty shell_cut and shell_cuts), grown by `margin` and hashed into
## HERO_CELL_M squares: Vector2i -> Array of Rect2. The same rects PortlandMicroLandscaping keeps clear of;
## YardAndPropPhysicsStreamer uses this table too. Look points up with on_hero().
static func hero_clear_grid(margin: float = HERO_CLEAR_MARGIN_M) -> Dictionary:
	var grid: Dictionary = {}
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var cuts: Array = (spec.get("shell_cuts", []) as Array).duplicate()
		cuts.append(spec.get("shell_cut", Rect2()))
		for cut: Rect2 in cuts:
			if cut.size.x <= 0.0 or cut.size.y <= 0.0:
				continue
			var r := cut.grow(margin)
			for ix in range(floori(r.position.x / HERO_CELL_M), floori(r.end.x / HERO_CELL_M) + 1):
				for iz in range(floori(r.position.y / HERO_CELL_M), floori(r.end.y / HERO_CELL_M) + 1):
					var key := Vector2i(ix, iz)
					if not grid.has(key):
						grid[key] = []
					(grid[key] as Array).append(r)
	return grid


static func on_hero(x: float, z: float, grid: Dictionary) -> bool:
	var list: Variant = grid.get(Vector2i(floori(x / HERO_CELL_M), floori(z / HERO_CELL_M)))
	if list == null:
		return false
	for r: Rect2 in list:
		if r.has_point(Vector2(x, z)):
			return true
	return false


func _is_cleared(prop: String, item: Array) -> bool:
	var x := float(item[0])
	var z := float(item[2])
	# V16: keep Station 9's open rear drive-through Bay 1 rollout lane clear of stray cones!
	if prop == "traffic_cone_orange" and x >= 2.5 and x <= 16.5 and z >= -7.8 and z <= -1.4:
		return true
	if on_hero(x, z, _hero_grid):
		hero_cleared += 1
		return true
	return false


func clear() -> void:
	for node: MultiMeshInstance3D in chunk_nodes:
		node.queue_free()
	chunk_nodes.clear()
	instance_counts.clear()
	hero_cleared = 0


## Returns how many props are shown; the cleared ones only hold their place.
func _spawn_chunks(prop: String, mesh: Mesh, items: Array, reach: float, cast_shadows: bool, layer_mask: int = 8) -> int:
	var shown := 0
	var buckets: Dictionary = {}
	for item: Array in items:
		var key := Vector2i(floori(float(item[0]) / chunk_size), floori(float(item[2]) / chunk_size))
		if not buckets.has(key):
			buckets[key] = []
		(buckets[key] as Array).append(item)

	for key: Vector2i in buckets:
		var bucket: Array = buckets[key]
		var cleared: Array[bool] = []
		var bounds := AABB()
		var kept := 0
		for item: Array in bucket:
			var gone := _is_cleared(prop, item)
			cleared.append(gone)
			if gone:
				continue
			bounds = bounds.expand(_item_pos(item)) if kept > 0 else AABB(_item_pos(item), Vector3.ZERO)
			kept += 1
		if kept == 0:
			continue
		shown += kept
		var origin: Vector3 = bounds.get_center()

		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = mesh
		mm.instance_count = bucket.size()
		for i: int in bucket.size():
			if cleared[i]:
				mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * CLEARED_SCALE), Vector3.ZERO))
				continue
			var item: Array = bucket[i]
			var item_basis := Basis(Vector3.UP, float(item[3])).scaled(Vector3.ONE * float(item[4]))
			mm.set_instance_transform(i, Transform3D(item_basis, _item_pos(item) - origin))

		var mmi := MultiMeshInstance3D.new()
		mmi.name = "LCP_%s_%d_%d" % [prop, key.x, key.y]
		mmi.multimesh = mm
		mmi.position = origin
		mmi.layers = layer_mask
		var radius := bounds.size.length() * 0.5
		mmi.visibility_range_end = minf(reach + radius, CULL_MAX_M)
		mmi.visibility_range_end_margin = FADE_MARGIN
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mmi)
		chunk_nodes.append(mmi)
		if not cast_shadows:
			continue

		# The shadow comes from a second node with a shorter range. It shares the MultiMesh, so a prop that is knocked
		# over or smashed loses its shadow too. Its name must not start with "LCP_": other scripts look props up by that.
		var caster := MultiMeshInstance3D.new()
		caster.name = "LCPShadow_%s_%d_%d" % [prop, key.x, key.y]
		caster.multimesh = mm
		caster.position = origin
		caster.layers = layer_mask
		caster.visibility_range_end = minf(SHADOW_REACH_M + radius, CULL_MAX_M)
		caster.visibility_range_end_margin = FADE_MARGIN
		caster.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY
		add_child(caster)
		chunk_nodes.append(caster)
	return shown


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
