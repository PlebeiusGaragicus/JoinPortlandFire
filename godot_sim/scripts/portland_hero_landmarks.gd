class_name PortlandHeroLandmarks
extends Node3D
## V15-C2 HAWTHORNE FRED MEYER HERO COMPLEX (3805 SE Hawthorne Blvd)
##
## Mounts v15_fred_meyer_hero.glb in world coordinates and clears everything the old placeholder left behind:
##   - shell, glass, roof and AI facade triangles of 1S1E01AD-22600-B1 / -B2 (and the lot kiosk) from the city GLBs,
##     including GLBs that stream in after this node is set up
##   - the painted-on panels and old sign of HawthorneRealBusinesses
##   - the OSM aisle ribbons that crossed bare grass where the parking lot belongs (clipped exactly at the kerb)
##   - fences and shrubs scattered on the parcel, and the one 107 x 83 m box collider of CollisionStreamer
## Then adds parked cars, trees, colliders, lot lighting and the night response of the signs.
##
## The layout (cars, trees, poles, solids) is read from the FM_Markers empties inside the GLB, so the model built by
## scripts/build_v15_fred_meyer_hero.py is the only place that defines it.
##
## Usage, after HawthorneRealBusinesses and PortlandLandmarksV11 exist:
##   var hero_landmarks := PortlandHeroLandmarks.new()
##   add_child(hero_landmarks)
##   hero_landmarks.setup(world_data, weather_ctrl)

const HERO_GLB := "res://assets_v4/v15_fred_meyer_hero.glb"
const SHELL_GLBS: Array[String] = ["buildings_inner_v4.glb", "buildings_inner_roofs_v4.glb", "ai_city_facades_v10.glb", "ai_hero_facades_v9.glb"]
const ROADS_GLB := "roads_v7_seamless.glb"
const PARKING_SCRIPT := "portland_parking_lots.gd"
const WALKS_GLB := "pbot_sidewalks_v4.glb"

const LAYER_FLOOR := 1
const LAYER_WALL := 2
const LAYER_VEHICLE := 4
const LAYER_PROP := 16

const HERO_CULL_M := 1200.0
const DETAIL_CULL_M := 420.0
const CAR_CULL_M := 260.0
const TREE_NEAR_M := 75.0
const TREE_FAR_M := 600.0
const LIGHT_FADE_M := 110.0
const ENTRY_RAMP_M := 1.35

# World XZ. Rect2(x, z, width, depth)
const STORE_RECT := Rect2(-160.9, -257.55, 107.55, 89.6)
const LOT_RECT := Rect2(-160.35, -317.5, 99.15, 60.2)
## Old walls stood on the footprint and their eaves reached 2.4 m past it. No other building is this close.
const SHELL_CUTS: Array[Rect2] = [Rect2(-163.7, -258.3, 113.2, 92.8), Rect2(-159.6, -312.2, 6.7, 5.6)]
## The lot with the podium, the SE 38th and SE Chavez driveways, the SE Madison driveway
const ROAD_CUTS: Array[Rect2] = [Rect2(-160.5, -318.7, 102.1, 150.2), Rect2(-163.5, -265.6, 3.0, 9.1), Rect2(-58.4, -266.6, 1.1, 8.7), Rect2(-124.9, -322.4, 13.0, 3.7)]
const WALK_CUTS: Array[Rect2] = [Rect2(-63.1, -241.8, 9.75, 21.0)]
const CLUTTER_RECT := Rect2(-160.3, -319.3, 102.0, 151.2)
## Shop-front pieces of HawthorneRealBusinesses that hung on the old walls
const PANEL_RECT := Rect2(-101.0, -240.0, 48.4, 73.5)
## Centres of the three streamed boxes replaced here: main store, lot-side annex, kiosk
## Anything above head height on or inside the old walls: lit windows, sconces, gutters, signs.
const OLD_WALL_RECT := Rect2(-161.5, -258.1, 108.75, 90.75)
const OLD_OBBS: Array[Vector2] = [Vector2(-107.1, -209.7), Vector2(-74.0, -252.4), Vector2(-156.2, -310.0)]

## [glb, share, half width, length, height, native_finish]
const CAR_MODELS: Array = [
	["res://assets_v4/v15_car_subaru_outback.glb",   0.23, 0.94, 4.86, 1.68, false],
	["res://assets_v4/v15_car_toyota_prius.glb",     0.20, 0.89, 4.60, 1.43, false],
	["res://assets_v4/v15_car_honda_crv.glb",        0.18, 0.93, 4.69, 1.69, false],
	["res://assets_v4/v15_car_rivian_r1s.glb",       0.12, 1.04, 5.10, 1.87, false],
	["res://assets_v4/v15_car_ford_f150.glb",        0.10, 1.02, 5.88, 1.96, false],
	["res://assets_v4/v15_car_sprinter_van.glb",     0.03, 1.01, 5.93, 2.62, false],
	["res://assets_v4/v15_car_tesla_modely.glb",     0.08, 0.96, 4.75, 1.62, false],
	["res://assets_v4/v15_car_tesla_cybertruck.glb", 0.04, 1.02, 5.68, 1.79, true],
	["res://assets_v4/v15_car_tesla_cybercab.glb",   0.02, 0.94, 4.35, 1.44, true],
]
const CAR_COLOURS: Array[Color] = [
	Color(0.80, 0.81, 0.82), Color(0.80, 0.81, 0.82), Color(0.46, 0.48, 0.50), Color(0.46, 0.48, 0.50), Color(0.16, 0.17, 0.18),
	Color(0.035, 0.037, 0.04), Color(0.035, 0.037, 0.04), Color(0.05, 0.11, 0.22), Color(0.14, 0.24, 0.36), Color(0.36, 0.035, 0.035),
	Color(0.10, 0.17, 0.13), Color(0.48, 0.43, 0.34), Color(0.24, 0.12, 0.07),
]
const MAPLE_NEAR := "res://assets_v4/v10_tree_bigleaf_maple.glb"
const MAPLE_FAR := "res://assets_v4/tree_pnw_maple_oak.glb"
const CHERRY := "res://assets_v4/v10_tree_flowering_cherry.glb"

var hero: Node3D = null
var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController
var _rng := RandomNumberGenerator.new()
var _sign_mats: Array[StandardMaterial3D] = []
var _window_mats: Array[StandardMaterial3D] = []
var _lights: Array[Light3D] = []
var _night := -1.0
var _tick := 0.0
var _awaiting_facades := false
var _awaiting_parking := false
var _clipped: Dictionary = {}          # original road mesh -> the same mesh without our lot


func setup(wd: WorldData, wx: WeatherLightingController) -> void:
	if hero != null or wd == null:
		return
	var scene := load(HERO_GLB) as PackedScene if ResourceLoader.exists(HERO_GLB) else null
	if scene == null:
		push_warning("PortlandHeroLandmarks: %s missing, the old Fred Meyer stays" % HERO_GLB)
		return
	var t0 := Time.get_ticks_msec()
	_wd = wd
	_wx = wx
	_rng.seed = 3805
	name = "PortlandHeroLandmarks"
	for key: String in ["shell_triangles_removed", "road_triangles_clipped", "panel_pieces_hidden", "clutter_hidden", "wall_pieces_hidden", "drive_chunks_patched", "generic_lot_triangles_clipped", "generic_lot_items_removed", "old_colliders_removed",
			"parked_cars", "trees", "wall_shapes", "floor_shapes", "prop_shapes", "lights", "triangles", "surfaces"]:
		stats[key] = 0

	hero = scene.instantiate() as Node3D
	hero.name = "FredMeyer_Hawthorne"
	add_child(hero)
	_dress_hero()
	_read_markers()
	_clear_old_world()
	_patch_drive_surface()
	_build_lights()
	_apply_night(true)
	stats["setup_ms"] = Time.get_ticks_msec() - t0
	print("  PortlandHeroLandmarks: Hawthorne Fred Meyer, %d triangles, %d parked cars, %d trees | %d old shell triangles and %d colliders removed, %d road triangles clipped, ground error %.3f m, %d ms" % [
		stats["triangles"], stats["parked_cars"], stats["trees"], stats["shell_triangles_removed"], stats["old_colliders_removed"],
		stats["road_triangles_clipped"], stats["ground_error_m"], stats["setup_ms"]])


## Footprint, lot, entrances and apparatus positions, in world metres.
func get_fred_meyer_bounds() -> Dictionary:
	var g := func(x: float, z: float) -> Vector3: return Vector3(x, _wd.sample_height(x, z) + 0.10 if _wd else 49.7, z)
	return {
		"name": "Fred Meyer Hawthorne", "address": "3805 SE Hawthorne Blvd",
		"store": STORE_RECT, "parking_lot": LOT_RECT,
		"aabb": AABB(Vector3(-163.9, 48.0, -322.5), Vector3(115.7, 15.0, 160.2)),
		"center": g.call(-107.1, -243.0),
		"entrance_hawthorne": g.call(-88.0, -166.6), "entrance_lot": g.call(-71.7, -259.0), "entrance_roof_deck": Vector3(-109.0, 54.3, -204.2),
		"fire_lane": [g.call(-122.0, -262.2), g.call(-66.0, -262.2)], "driveway_chavez": g.call(-58.5, -262.5),
		"driveway_38th": g.call(-162.0, -261.5), "driveway_madison": g.call(-120.5, -320.0), "roof_deck_y": 54.3, "roof_y": 60.35,
	}


func get_landmark_stats() -> Dictionary:
	return stats.duplicate(true)


func _process(delta: float) -> void:
	_tick += delta
	if _tick >= 0.5:
		_tick = 0.0
		_apply_night(false)


# =============================================================================
# MODEL
# =============================================================================

func _dress_hero() -> void:
	for n in hero.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		var ground := mi.name.begins_with("FM_Lot") or mi.name.begins_with("FM_Deck")
		mi.layers = 1
		mi.visibility_range_end = HERO_CULL_M if not mi.name.begins_with("FM_Garden") else DETAIL_CULL_M
		mi.visibility_range_end_margin = 40.0
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF if ground else GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		for s in range(mi.mesh.get_surface_count()):
			stats["surfaces"] += 1
			stats["triangles"] += (mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_INDEX] as PackedInt32Array).size() / 3
			var mat := mi.mesh.surface_get_material(s) as StandardMaterial3D
			if mat == null:
				continue
			mat.vertex_color_use_as_albedo = true      # the store colours are vertex colours, in linear space
			mat.vertex_color_is_srgb = false
			if mat.resource_name == "FM_Emissive" and not _sign_mats.has(mat):
				_sign_mats.append(mat)
			elif mat.resource_name == "FM_Storefront" and not _window_mats.has(mat):
				_window_mats.append(mat)
			elif mat.resource_name == "FM_GlassClear":
				mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	if _wx:
		_wx.register_wet_materials_in_tree(hero)


func _read_markers() -> void:
	var root := hero.find_child("FM_Markers", true, false) as Node3D
	stats["ground_error_m"] = 0.0
	if root == null:
		push_warning("PortlandHeroLandmarks: FM_Markers missing, no cars or colliders")
		return
	var walls := _body("FredMeyer_Walls", LAYER_WALL)
	var floors := _body("FredMeyer_Floors", LAYER_FLOOR)
	var ramps := _body("FredMeyer_Ramp", LAYER_FLOOR | LAYER_WALL)
	var props := _body("FredMeyer_Props", LAYER_PROP)
	var cars: Dictionary = {"L": [], "D": []}
	var trees: Dictionary = {"maple": [], "cherry": []}
	for c in root.get_children():
		var m := c as Node3D
		if m == null:
			continue
		var xf := m.global_transform
		var size := xf.basis.get_scale()
		var pose := xf.orthonormalized()
		var kind := String(m.name).get_slice("_", 0)
		match kind:
			"BOX", "OBOX":
				_box(walls, pose, size)
				stats["wall_shapes"] += 1
			"FLOOR":
				_box(floors, pose, size)
				stats["floor_shapes"] += 1
			"RAMP":
				_box(ramps, pose, size)
				stats["floor_shapes"] += 1
			"SILL":
				_entry_ramp(floors, pose, size.x)
			"BOLLARD":
				_cylinder(props, pose.origin, 0.10, 1.05)
			"POLE":
				_cylinder(props, pose.origin, 0.18, size.y)
			"CORRAL":
				_box(props, pose, size)
				stats["prop_shapes"] += 1
			"TREE":
				(trees[String(m.name).get_slice("_", 1)] as Array).append([pose, size.y])
				_cylinder(props, pose.origin, 0.20, 3.5)
			"CAR":
				var lot := String(m.name).contains("_L")
				(cars["L" if lot else "D"] as Array).append(pose)
				if lot:      # the model is draped on the DEM at build time: prove it still matches
					var err := absf(pose.origin.y - _wd.sample_height(pose.origin.x, pose.origin.z) - 0.10)
					stats["ground_error_m"] = maxf(stats["ground_error_m"], err)
	root.queue_free()
	_park_cars(cars)
	_plant_trees(trees)


func _body(label: String, layer: int) -> StaticBody3D:
	var b := StaticBody3D.new()
	b.name = label
	b.collision_layer = layer
	b.collision_mask = 0
	add_child(b)
	return b


func _box(body: StaticBody3D, pose: Transform3D, size: Vector3) -> void:
	var shape := BoxShape3D.new()
	shape.size = size
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.transform = pose
	body.add_child(cs)


func _cylinder(body: StaticBody3D, foot: Vector3, radius: float, height: float) -> void:
	var shape := CylinderShape3D.new()
	shape.radius = radius
	shape.height = height
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.position = foot + Vector3(0.0, height * 0.5, 0.0)
	body.add_child(cs)
	stats["prop_shapes"] += 1


## Invisible wedge from the terrain up to a lobby floor, so a boot never catches on the slab edge. +z points outside.
func _entry_ramp(body: StaticBody3D, sill: Transform3D, width: float) -> void:
	var foot := sill * Vector3(0.0, 0.0, ENTRY_RAMP_M)
	var rise := sill.origin.y - _wd.sample_height(foot.x, foot.z)
	if rise < 0.02:
		return
	var slope := atan2(rise, ENTRY_RAMP_M)
	var tilt := Basis(Vector3.RIGHT, slope)
	var mid := Vector3(0.0, -rise * 0.5, ENTRY_RAMP_M * 0.5) - tilt.y * 0.12
	_box(body, sill * Transform3D(tilt, mid), Vector3(width, 0.24, Vector2(rise, ENTRY_RAMP_M).length() + 0.06))
	stats["floor_shapes"] += 1


# =============================================================================
# PARKED CARS
# =============================================================================

func _park_cars(groups: Dictionary) -> void:
	var body := _body("FredMeyer_ParkedCars", LAYER_VEHICLE)
	var kits: Array = []
	for spec: Array in CAR_MODELS:
		kits.append(_car_kit(spec[0]))
	for g: String in groups:
		var picks: Array = []
		for i in range(CAR_MODELS.size()):
			picks.append([])
		var centre := Vector3.ZERO
		for pose: Transform3D in groups[g]:
			centre += pose.origin / float((groups[g] as Array).size())
		for pose: Transform3D in groups[g]:
			var r := _rng.randf()
			var k := 0
			while k < CAR_MODELS.size() - 1 and r > float(CAR_MODELS[k][1]):
				r -= float(CAR_MODELS[k][1])
				k += 1
			if (kits[k] as Array).is_empty():
				k = 0
				while k < kits.size() and (kits[k] as Array).is_empty():
					k += 1
				if k >= kits.size():
					continue
			var native_finish := bool(CAR_MODELS[k][5]) if CAR_MODELS[k].size() > 5 else false
			var tint := Color.WHITE if native_finish else CAR_COLOURS[_rng.randi() % CAR_COLOURS.size()]
			(picks[k] as Array).append([pose, tint])
			var spec: Array = CAR_MODELS[k]
			_box(body, pose * Transform3D(Basis.IDENTITY, Vector3(0.0, float(spec[4]) * 0.5, 0.0)), Vector3(float(spec[2]) * 2.0, spec[4], spec[3]))
			stats["parked_cars"] += 1
		for k in range(picks.size()):
			if (picks[k] as Array).is_empty():
				continue
			for part in range(2):              # 0 painted panels, tinted per car; 1 everything else
				var mesh: Mesh = kits[k][part]
				if mesh == null:
					continue
				_batch("Cars_%s_%d_%d" % [g, k, part], mesh, picks[k], centre, part == 0, 0.0, CAR_CULL_M, GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)


## [painted mesh, rest mesh]. Preserves full V16 PBR textures/UVs while allowing per-car MultiMesh clearcoat tinting.
func _car_kit(path: String) -> Array:
	var scene := load(path) as PackedScene if ResourceLoader.exists(path) else null
	if scene == null:
		return []
	var root := scene.instantiate()
	var paint_st := SurfaceTool.new()
	paint_st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var paint_mat: StandardMaterial3D = null
	var rest_buckets: Dictionary = {}   # mat_key -> {"st": SurfaceTool, "mat": Material}
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.name.begins_with("Airbag"):
			continue
		var xf := Transform3D.IDENTITY
		var at: Node = mi
		while at is Node3D:
			xf = (at as Node3D).transform * xf
			at = at.get_parent()
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(s) as StandardMaterial3D
			var label := mat.resource_name if mat else ""
			var arr := mi.mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var normals: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
			var uvs: Variant = arr[Mesh.ARRAY_TEX_UV]
			var has_uv := uvs is PackedVector2Array and (uvs as PackedVector2Array).size() == verts.size()
			var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
			var is_paint := label.begins_with("BodyPaint") or label == "Car_Paint"
			var st: SurfaceTool
			if is_paint:
				st = paint_st
				if paint_mat == null:
					paint_mat = mat
			else:
				var mkey := label if not label.is_empty() else ("mat_%d" % s)
				if not rest_buckets.has(mkey):
					var bst := SurfaceTool.new()
					bst.begin(Mesh.PRIMITIVE_TRIANGLES)
					var dup_mat := mat.duplicate() as StandardMaterial3D if mat else StandardMaterial3D.new()
					var nl := mkey.to_lower()
					if "glass" in nl and not ("headlight" in nl or "taillight" in nl):
						dup_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
						dup_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
					rest_buckets[mkey] = {"st": bst, "mat": dup_mat}
				st = rest_buckets[mkey]["st"]
			if idx.is_empty():
				for i in range(verts.size()):
					if has_uv:
						st.set_uv((uvs as PackedVector2Array)[i])
					st.set_normal((xf.basis * normals[i]).normalized())
					st.add_vertex(xf * verts[i])
			else:
				for i: int in idx:
					if has_uv:
						st.set_uv((uvs as PackedVector2Array)[i])
					st.set_normal((xf.basis * normals[i]).normalized())
					st.add_vertex(xf * verts[i])
	root.free()
	var pm := paint_mat.duplicate() as StandardMaterial3D if paint_mat else StandardMaterial3D.new()
	pm.resource_name = "FM_CarPaint"
	pm.vertex_color_use_as_albedo = true
	pm.metallic = clampf(pm.metallic, 0.25, 0.85)
	pm.roughness = clampf(pm.roughness, 0.14, 0.34)
	pm.clearcoat_enabled = true
	pm.clearcoat = 0.85
	pm.clearcoat_roughness = 0.06
	paint_st.index()
	var rest_surfaces: Array = []
	for mkey in rest_buckets:
		var bst: SurfaceTool = rest_buckets[mkey]["st"]
		bst.index()
		rest_surfaces.append([bst.commit_to_arrays(), rest_buckets[mkey]["mat"]])
	var rest := _with_lods(rest_surfaces)
	return [_with_lods([[paint_st.commit_to_arrays(), pm]]), rest]


func _with_lods(surfaces: Array) -> ArrayMesh:
	var im := ImporterMesh.new()
	for s: Array in surfaces:
		var v: Variant = (s[0] as Array)[Mesh.ARRAY_VERTEX]
		if v != null and not (v as PackedVector3Array).is_empty():
			im.add_surface(Mesh.PRIMITIVE_TRIANGLES, s[0], [], {}, s[1])
	if im.get_surface_count() == 0:
		return null
	im.generate_lods(25.0, 60.0, [])
	return im.get_mesh()


## items: [[Transform3D, Color], ...] in world space. The node sits at `centre`, which visibility ranges measure from.
func _batch(label: String, mesh: Mesh, items: Array, centre: Vector3, tinted: bool, begin: float, end: float, shadows: int) -> void:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = tinted
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		var xf: Transform3D = items[i][0]
		xf.origin -= centre
		mm.set_instance_transform(i, xf)
		if tinted:
			mm.set_instance_color(i, items[i][1])
	var mmi := MultiMeshInstance3D.new()
	mmi.name = label
	mmi.multimesh = mm
	mmi.position = centre
	mmi.layers = 1
	mmi.cast_shadow = shadows as GeometryInstance3D.ShadowCastingSetting
	mmi.visibility_range_begin = begin
	mmi.visibility_range_begin_margin = 6.0 if begin > 0.0 else 0.0
	mmi.visibility_range_end = end
	mmi.visibility_range_end_margin = 6.0 if begin <= 0.0 and end < 100.0 else 20.0
	add_child(mmi)


# =============================================================================
# TREES
# =============================================================================

## Same meshes as the street trees, so MultiMeshWorldBuilder's wind and wetness reach these too.
func _plant_trees(kinds: Dictionary) -> void:
	for kind: String in kinds:
		var near := _first_mesh(MAPLE_NEAR if kind == "maple" else CHERRY)
		var far := _first_mesh(MAPLE_FAR) if kind == "maple" else near
		if near == null or far == null:
			continue
		var cells: Dictionary = {}
		for t: Array in kinds[kind]:
			var p: Vector3 = (t[0] as Transform3D).origin
			var key := Vector2i(floori(p.x / 36.0), floori(p.z / 36.0))
			if not cells.has(key):
				cells[key] = []
			(cells[key] as Array).append(t)
			stats["trees"] += 1
		for key: Vector2i in cells:
			var centre := Vector3.ZERO
			for t: Array in cells[key]:
				centre += (t[0] as Transform3D).origin / float((cells[key] as Array).size())
			var tag := "%s_%d_%d" % [kind, key.x, key.y]
			if near == far:
				_batch("Tree_" + tag, near, _sized(cells[key], near), centre, false, 0.0, TREE_FAR_M * 0.5, GeometryInstance3D.SHADOW_CASTING_SETTING_ON)
				continue
			_batch("TreeNear_" + tag, near, _sized(cells[key], near), centre, false, 0.0, TREE_NEAR_M, GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
			_batch("TreeFar_" + tag, far, _sized(cells[key], far), centre, false, TREE_NEAR_M, TREE_FAR_M, GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
			_batch("TreeShade_" + tag, far, _sized(cells[key], far), centre, false, 0.0, 120.0, GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY)


func _sized(items: Array, mesh: Mesh) -> Array:
	var h := maxf(mesh.get_aabb().end.y, 1.0)
	var out: Array = []
	for t: Array in items:
		var xf: Transform3D = t[0]
		out.append([Transform3D(xf.basis.scaled(Vector3.ONE * float(t[1]) / h), xf.origin), Color.WHITE])
	return out


func _first_mesh(path: String) -> Mesh:
	var scene := load(path) as PackedScene if ResourceLoader.exists(path) else null
	if scene == null:
		return null
	var root := scene.instantiate()
	var found := root.find_children("*", "MeshInstance3D", true, false)
	var mesh: Mesh = (found[0] as MeshInstance3D).mesh if not found.is_empty() else ((root as MeshInstance3D).mesh if root is MeshInstance3D else null)
	root.free()
	return mesh


# =============================================================================
# CLEARING THE PLACEHOLDER
# =============================================================================

func _clear_old_world() -> void:
	if not is_inside_tree():
		push_warning("PortlandHeroLandmarks: add_child() before setup(), nothing of the old store was removed")
		return
	var facades_seen := false
	var parking_seen := false
	var stack: Array[Node] = [get_tree().root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n == self:
			continue
		if _handle_city_node(n):
			facades_seen = facades_seen or n.scene_file_path.contains("facades")
			continue
		if _is_parking(n):
			parking_seen = _clear_generic_lot(n)
			continue
		if n is CollisionStreamer:
			_release_old_colliders(n as CollisionStreamer)
			continue
		if n is MultiMeshWorldBuilder:
			stats["clutter_hidden"] += _hide_instances(n, CLUTTER_RECT, -INF)
			continue
		if n is MultiMeshInstance3D:
			stats["clutter_hidden"] += _hide_in(n as MultiMeshInstance3D, CLUTTER_RECT, -INF)
			stats["wall_pieces_hidden"] += _hide_in(n as MultiMeshInstance3D, OLD_WALL_RECT, 50.0)
		if n is HawthorneRealBusinesses:
			stats["panel_pieces_hidden"] += _hide_instances(n, PANEL_RECT, 49.0)
			_cut_tree(n, [PANEL_RECT], false)
			continue
		stack.append_array(n.get_children())
	# Both may arrive later, while the player is already walking
	_awaiting_facades = not facades_seen
	_awaiting_parking = not parking_seen
	if _awaiting_facades or _awaiting_parking:
		get_tree().node_added.connect(_on_node_added)


func _exit_tree() -> void:
	_awaiting_facades = false
	_awaiting_parking = false
	_stop_waiting()


func _stop_waiting() -> void:
	if not _awaiting_facades and not _awaiting_parking and get_tree().node_added.is_connected(_on_node_added):
		get_tree().node_added.disconnect(_on_node_added)


func _on_node_added(n: Node) -> void:
	if SHELL_GLBS.has(n.scene_file_path.get_file()) or _is_parking(n):
		_finish_late_node.call_deferred(n)


func _finish_late_node(n: Node) -> void:
	if not is_instance_valid(n) or not n.is_inside_tree() or not is_inside_tree():
		return
	if _is_parking(n):
		if _awaiting_parking and _clear_generic_lot(n):
			_awaiting_parking = false
	else:
		_handle_city_node(n)
		if n.scene_file_path.contains("facades"):
			_awaiting_facades = false
	_stop_waiting()


static func _is_parking(n: Node) -> bool:
	var script := n.get_script() as Script
	return script != null and script.resource_path.get_file() == PARKING_SCRIPT


## PortlandParkingLots leaves out the store block but still paints the lot north of it. Takes its asphalt, cars, poles and
## walk mesh out of our ground. False when it has not been set up yet.
func _clear_generic_lot(lots: Node) -> bool:
	if not bool(lots.get("_ready_ok")):
		return false
	stats["generic_lot_triangles_clipped"] += _cut_tree(lots, ROAD_CUTS, true)
	for list: String in ["_cars", "_poles"]:
		var items: Array = lots.get(list)
		for i in range(items.size() - 1, -1, -1):
			var at: Vector3 = items[i]["pos"]
			if CLUTTER_RECT.has_point(Vector2(at.x, at.z)):
				items.remove_at(i)
				stats["generic_lot_items_removed"] += 1
	var walk: Array = lots.get("_walk")
	var faces: Array = lots.get("_walk_faces")
	var trees: Array = lots.get("_walk_tm")
	for i in range(walk.size()):
		var lo: Array = walk[i]["lo"]
		var hi: Array = walk[i]["hi"]
		if not _touches(Rect2(float(lo[0]), float(lo[2]), float(hi[0]) - float(lo[0]), float(hi[2]) - float(lo[2])), ROAD_CUTS):
			continue
		var old: PackedVector3Array = lots.call("_faces_of", i)      # waits for the decoder thread
		var kept := PackedVector3Array()
		for t in range(0, old.size() - 2, 3):
			for poly: PackedVector3Array in _outside(old[t], old[t + 1], old[t + 2], ROAD_CUTS):
				for k in range(1, poly.size() - 1):
					for w: Vector3 in [poly[0], poly[k], poly[k + 1]]:
						kept.append(old[t] * w.x + old[t + 1] * w.y + old[t + 2] * w.z)
		faces[i] = kept
		trees[i] = null
	# Its colliders are keyed by list position: let it stream them again
	var bodies: Dictionary = lots.get("_bodies")
	for b: Node in bodies.values():
		b.queue_free()
	bodies.clear()
	lots.set("_last_cam", Vector3(INF, INF, INF))
	return true


func _handle_city_node(n: Node) -> bool:
	var file := n.scene_file_path.get_file()
	if file.is_empty():
		return false
	if SHELL_GLBS.has(file):
		stats["shell_triangles_removed"] += _cut_tree(n, SHELL_CUTS, false)
	elif file == ROADS_GLB:
		stats["road_triangles_clipped"] += _cut_tree(n, ROAD_CUTS, true)
	elif file == WALKS_GLB:
		_cut_tree(n, WALK_CUTS, true)
	else:
		return false
	return true


func _cut_tree(root: Node, rects: Array[Rect2], exact: bool) -> int:
	var n := 0
	var list := root.find_children("*", "MeshInstance3D", true, false)
	if root is MeshInstance3D:
		list.append(root)
	for m in list:
		n += _cut_mesh(m as MeshInstance3D, rects, exact)
	return n


static func _touches(box: Rect2, rects: Array[Rect2]) -> bool:
	for r in rects:
		if r.intersects(box, true):
			return true
	return false


## Removes what lies inside the rectangles (world XZ). exact: triangles are cut at the edge. Otherwise a triangle goes as a
## whole when its middle is inside. Returns how many triangles were touched.
func _cut_mesh(mi: MeshInstance3D, rects: Array[Rect2], exact: bool) -> int:
	if mi.mesh == null:
		return 0
	var xf := mi.global_transform
	var bounds := xf * mi.mesh.get_aabb()
	if not _touches(Rect2(bounds.position.x, bounds.position.z, bounds.size.x, bounds.size.z), rects):
		return 0
	var out := ArrayMesh.new()
	var overrides: Array[Material] = []
	var touched := 0
	for s in range(mi.mesh.get_surface_count()):
		var arr := mi.mesh.surface_get_arrays(s)
		var world: PackedVector3Array = xf * (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array)
		var idx := PackedInt32Array()
		if arr[Mesh.ARRAY_INDEX] != null:
			idx = arr[Mesh.ARRAY_INDEX]
		if idx.is_empty():
			idx.resize(world.size())
			for i in range(world.size()):
				idx[i] = i
		var keep := PackedInt32Array()
		var pieces: Array = []               # [ia, ib, ic, convex polygon in barycentric weights]
		var hits := 0
		for t in range(0, idx.size() - 2, 3):
			var a := world[idx[t]]
			var b := world[idx[t + 1]]
			var c := world[idx[t + 2]]
			var hit := false
			if exact:
				var lo := Vector2(minf(a.x, minf(b.x, c.x)), minf(a.z, minf(b.z, c.z)))
				var hi := Vector2(maxf(a.x, maxf(b.x, c.x)), maxf(a.z, maxf(b.z, c.z)))
				hit = _touches(Rect2(lo, hi - lo), rects)
				if hit:
					for poly: PackedVector3Array in _outside(a, b, c, rects):
						pieces.append([idx[t], idx[t + 1], idx[t + 2], poly])
			else:
				var mid := (a + b + c) / 3.0
				for r in rects:
					hit = hit or r.has_point(Vector2(mid.x, mid.z))
			if hit:
				hits += 1
			else:
				keep.append(idx[t])
				keep.append(idx[t + 1])
				keep.append(idx[t + 2])
		touched += hits
		if hits > 0:
			_append_pieces(arr, keep, pieces)
		if keep.is_empty():
			continue
		arr[Mesh.ARRAY_INDEX] = keep
		out.add_surface_from_arrays(mi.mesh.surface_get_primitive_type(s), arr)
		var at := out.get_surface_count() - 1
		out.surface_set_material(at, mi.mesh.surface_get_material(s))
		overrides.append(mi.get_surface_override_material(s))
	if touched == 0:
		return 0
	if exact:
		_clipped[mi.mesh] = out
	if out.get_surface_count() == 0:
		mi.visible = false
		return touched
	mi.mesh = out
	for s in range(overrides.size()):
		mi.set_surface_override_material(s, overrides[s])
	return touched


## The parts of a triangle that lie outside every rectangle.
static func _outside(a: Vector3, b: Vector3, c: Vector3, rects: Array[Rect2]) -> Array:
	var open: Array = [PackedVector3Array([Vector3.RIGHT, Vector3.UP, Vector3.BACK])]
	for r in rects:
		var next: Array = []
		for poly: PackedVector3Array in open:
			var inner := poly
			for side in range(4):
				var d := PackedFloat32Array()          # > 0 on the outer side of this edge
				for w in inner:
					var p := a * w.x + b * w.y + c * w.z
					d.append([r.position.x - p.x, p.x - r.end.x, r.position.y - p.z, p.z - r.end.y][side])
				var away := _half(inner, d, 1.0)
				if away.size() >= 3:
					next.append(away)
				inner = _half(inner, d, -1.0)
				if inner.size() < 3:
					break
		open = next
	return open


static func _half(poly: PackedVector3Array, d: PackedFloat32Array, side: float) -> PackedVector3Array:
	var out := PackedVector3Array()
	var solid := false
	for i in range(poly.size()):
		var j := (i + 1) % poly.size()
		var di := d[i] * side
		var dj := d[j] * side
		if di >= 0.0:
			out.append(poly[i])
			solid = solid or di > 0.0001
		if (di > 0.0 and dj < 0.0) or (di < 0.0 and dj > 0.0):
			out.append(poly[i].lerp(poly[j], di / (di - dj)))
	return out if solid else PackedVector3Array()


## Adds clipped polygons to a surface, blending every vertex attribute it has.
static func _append_pieces(arr: Array, keep: PackedInt32Array, pieces: Array) -> void:
	if pieces.is_empty():
		return
	var old := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	for ch in range(Mesh.ARRAY_MAX):
		if ch == Mesh.ARRAY_INDEX or arr[ch] == null:
			continue
		var data: Variant = arr[ch]
		var stride: int = int(data.size()) / old
		if stride < 1:
			continue
		for p: Array in pieces:
			for w: Vector3 in (p[3] as PackedVector3Array):
				for k in range(stride):
					var va: Variant = data[int(p[0]) * stride + k]
					if ch == Mesh.ARRAY_TANGENT and k == 3:
						data.append(va)                # handedness is a sign, not something to blend
					else:
						data.append(va * w.x + data[int(p[1]) * stride + k] * w.y + data[int(p[2]) * stride + k] * w.z)
		arr[ch] = data
	var at := old
	for p: Array in pieces:
		var n := (p[3] as PackedVector3Array).size()
		for i in range(1, n - 1):
			keep.append(at)
			keep.append(at + i)
			keep.append(at + i + 1)
		at += n


## Tyre heights come from WorldData's own copy of the road mesh: give it the clipped chunks and our asphalt.
func _patch_drive_surface() -> void:
	_wd._read_roads()
	for i in range(_wd._road_meshes.size()):
		if _clipped.has(_wd._road_meshes[i]):
			_wd._road_meshes[i] = _clipped[_wd._road_meshes[i]]
			_wd._road_tris[i] = null
			stats["drive_chunks_patched"] += 1
	_clipped.clear()
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for r: Rect2 in ROAD_CUTS:
		var z1 := minf(r.end.y, -257.3)              # the store itself is not a road
		var nx := maxi(1, ceili(r.size.x / 1.5))
		var nz := maxi(1, ceili((z1 - r.position.y) / 1.5))
		for ix in range(nx):
			for iz in range(nz):
				var q: Array[Vector3] = []
				for c: Vector2 in [Vector2(0, 0), Vector2(1, 0), Vector2(1, 1), Vector2(0, 1)]:
					var x := r.position.x + r.size.x * (ix + c.x) / nx
					var z := r.position.y + (z1 - r.position.y) * (iz + c.y) / nz
					q.append(Vector3(x, _wd.sample_height(x, z) + 0.10, z))
				for k: int in [0, 1, 2, 0, 2, 3]:
					st.add_vertex(q[k])
	var lot := st.commit()
	_wd._road_meshes.append(lot)
	_wd._road_boxes.append(lot.get_aabb())
	_wd._road_xf.append(Transform3D.IDENTITY)
	_wd._road_tris.append(null)
	_wd._road_chunk(_wd._road_meshes.size() - 1)


func _hide_instances(root: Node, rect: Rect2, min_y: float) -> int:
	var hidden := 0
	for n in root.find_children("*", "MultiMeshInstance3D", true, false):
		hidden += _hide_in(n as MultiMeshInstance3D, rect, min_y)
	return hidden


## Shrinks MultiMesh instances standing in the rectangle to nothing. (A headless run reads every transform back as zero.)
func _hide_in(mmi: MultiMeshInstance3D, rect: Rect2, min_y: float) -> int:
	if mmi.multimesh == null or mmi.multimesh.transform_format != MultiMesh.TRANSFORM_3D or mmi.multimesh.instance_count == 0:
		return 0
	var xf := mmi.global_transform
	var box := xf * mmi.multimesh.get_aabb()
	if not rect.intersects(Rect2(box.position.x, box.position.z, box.size.x, box.size.z), true):
		return 0
	var hidden := 0
	for i in range(mmi.multimesh.instance_count):
		var t := mmi.multimesh.get_instance_transform(i)
		var p := xf * t.origin
		if p.y >= min_y and rect.has_point(Vector2(p.x, p.z)) and t.basis.x.length_squared() > 0.000001:
			mmi.multimesh.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * 0.00001), t.origin))
			hidden += 1
	return hidden


## The single streamed box would wall off the lobbies, the ramp and the roof deck. Same hand-over as HawthorneRealBusinesses.
func _release_old_colliders(streamer: CollisionStreamer) -> void:
	for cell: Vector2i in streamer._cell_obbs:
		var kept: Array = []
		for r: Array in streamer._cell_obbs[cell]:
			var old := false
			for c in OLD_OBBS:
				old = old or Vector2(float(r[0]), float(r[1])).distance_to(c) < 0.6
			if not old:
				kept.append(r)
		var gone := (streamer._cell_obbs[cell] as Array).size() - kept.size()
		if gone == 0:
			continue
		stats["old_colliders_removed"] += gone
		streamer._cell_obbs[cell] = kept
		if streamer._loaded_cells.has(cell):
			var node: Node3D = streamer._loaded_cells[cell]
			streamer._loaded_cells.erase(cell)
			if is_instance_valid(node):
				node.queue_free()
			streamer._last_cell = Vector2i(999999, 999999)


# =============================================================================
# NIGHT
# =============================================================================

func _build_lights() -> void:
	for p: Vector2 in [Vector2(-142.2, -287.6), Vector2(-120.2, -286.5), Vector2(-96.6, -302.0), Vector2(-96.6, -271.0), Vector2(-79.2, -289.8)]:
		var s := SpotLight3D.new()
		s.position = Vector3(p.x, _wd.sample_height(p.x, p.y) + 8.0, p.y)
		s.rotation.x = -PI * 0.5
		s.spot_range = 20.0
		s.spot_angle = 64.0
		s.spot_attenuation = 0.8
		s.light_color = Color(0.93, 0.96, 1.0)
		s.set_meta("energy", 5.0)
		_add_light(s)
	for e: Array in [[Vector3(-88.0, 52.6, -170.2), 9.0], [Vector3(-71.7, 52.8, -256.4), 10.0], [Vector3(-71.7, 52.9, -259.2), 8.0]]:
		var o := OmniLight3D.new()
		o.position = e[0]
		o.omni_range = e[1]
		o.light_color = Color(1.0, 0.86, 0.66)
		o.set_meta("energy", 2.0)
		_add_light(o)


func _add_light(l: Light3D) -> void:
	l.shadow_enabled = false
	l.distance_fade_enabled = true
	l.distance_fade_begin = LIGHT_FADE_M
	l.distance_fade_length = 30.0
	l.visible = false
	add_child(l)
	_lights.append(l)
	stats["lights"] += 1


func _apply_night(force: bool) -> void:
	var night := clampf(_wx.night_factor, 0.0, 1.0) if _wx else 0.0
	if not force and absf(night - _night) < 0.01:
		return
	_night = night
	for m in _sign_mats:
		m.emission_energy_multiplier = lerpf(0.30, 2.6, night)
	for m in _window_mats:
		m.emission_energy_multiplier = lerpf(0.22, 1.5, night)
	for l in _lights:
		l.visible = night > 0.15
		l.light_energy = float(l.get_meta("energy")) * smoothstep(0.15, 0.7, night)
