class_name DetailedBuildingInteriors
extends Node3D
## Room-by-room furnished interiors for the walk-in buildings around Station 9, the hand-built
## 1722 SE 39th / Cesar Apartments shells and the historic 1912 Belmont Firehouse.
##   - Layouts come from data/interior_floorplans.json (templates + per-building footprint fit).
##   - One MultiMesh per archetype for the whole district. Only buildings near the camera are
##     uploaded, so the cost is one draw per archetype however many buildings are furnished.
##   - Every wall and furniture footprint is checked against the building's fit rect, which lies
##     inside +-0.40 of the OBB and inside the real (often L-shaped) footprint.
##   - Partition walls, stairs and upper floors get streamed colliders. Furniture is visual only.

const PLAN_RES_PATH := "res://data/interior_floorplans.json"
const PLAN_REPO_PATH := "../data/interior_floorplans.json"   # relative to the project folder

const CLAMP_FRACTION: float = 0.40
const CULL_DISTANCE: float = 68.0
const FADE_START: float = 58.0
const CULL_HYSTERESIS: float = 6.0
const REFRESH_INTERVAL: float = 0.25
const RENDER_LAYER: int = 8            # visible to player/cab/chase cameras, skipped by the mirrors
const WALL_THICKNESS: float = 0.12
const BASEBOARD_HEIGHT: float = 0.14
const DOOR_HEAD_HEIGHT: float = 2.10
const FLOOR_LIFT: float = 0.004       # avoids coplanar faces with the rendered floor slab
const RAMP_LIFT: float = 0.06
const STAIR_FOOT_GAP: float = 0.35     # the unfurnished strip along the front wall adds to this
const DOOR_SWING_CLEAR: float = 0.62
const FRONT_DOOR_HALF_WIDTH: float = 1.1
const FRONT_DOOR_CLEAR_DEPTH: float = 1.0
const LAMP_LIGHT_COUNT: int = 6
const LAMP_LIGHT_RADIUS: float = 42.0
const FLOATS_PER_INSTANCE: int = 16    # 3x4 transform + colour

## Footprints [width along local X, depth along local Z]; every piece faces local +Z.
const FOOTPRINT: Dictionary = {
	"sofa": Vector2(2.30, 1.55), "loveseat": Vector2(1.60, 0.90), "armchair": Vector2(0.86, 0.86),
	"coffee_table": Vector2(1.05, 0.55), "rug": Vector2(2.60, 1.80), "rug_small": Vector2(1.70, 1.10),
	"runner": Vector2(2.20, 0.70), "tv_console": Vector2(1.50, 0.45), "floor_lamp": Vector2(0.42, 0.42),
	"bookshelf": Vector2(0.95, 0.34), "console_table": Vector2(1.00, 0.34),
	"dining_table": Vector2(1.50, 0.86), "cafe_table": Vector2(0.70, 0.70), "chair": Vector2(0.44, 0.48), "stool": Vector2(0.38, 0.38),
	"counter": Vector2(0.60, 0.62), "sink": Vector2(0.90, 0.62), "upper": Vector2(0.60, 0.34),
	"island": Vector2(1.60, 0.80), "fridge": Vector2(0.86, 0.74), "stove": Vector2(0.76, 0.66),
	"bed": Vector2(1.58, 2.10), "nightstand": Vector2(0.44, 0.40), "dresser": Vector2(1.20, 0.48),
	"desk": Vector2(1.25, 0.62), "bathtub": Vector2(1.55, 0.76), "vanity": Vector2(0.80, 0.50),
	"toilet": Vector2(0.42, 0.68), "washer_dryer": Vector2(1.36, 0.70), "utility_shelf": Vector2(1.10, 0.42),
	"classroom_table": Vector2(1.50, 0.70), "exhibit_case": Vector2(1.50, 0.70),
	"vintage_desk": Vector2(1.55, 0.80), "hose_rack": Vector2(1.90, 0.60),
}

## Item -> MultiMesh archetypes drawn at the same transform. Instance colour multiplies the whole
## mesh, so porcelain, steel and mirrors that must stay neutral are separate archetypes.
const PARTS: Dictionary = {
	"sofa": ["Sofas"], "loveseat": ["Loveseats"], "armchair": ["Armchairs"], "coffee_table": ["CoffeeTables"],
	"rug": ["Rugs"], "rug_small": ["Rugs"], "runner": ["Rugs"], "tv_console": ["TVs"],
	"floor_lamp": ["FloorLamps", "LampShades"], "bookshelf": ["Bookshelves"], "console_table": ["ConsoleTables"],
	"dining_table": ["DiningTables"], "cafe_table": ["CafeTables"], "chair": ["Chairs"], "stool": ["Stools"],
	"counter": ["KitchenCounters"], "sink": ["KitchenSinks", "SinkFixtures"], "upper": ["UpperCabinets"], "island": ["KitchenIslands"],
	"fridge": ["Fridges"], "stove": ["Stoves"], "bed": ["Beds", "Mattresses", "Blankets"],
	"nightstand": ["Nightstands"], "dresser": ["Dressers"], "desk": ["Desks"], "bathtub": ["Bathtubs"],
	"vanity": ["Vanities", "VanityTops"], "toilet": ["Toilets"], "washer_dryer": ["WasherDryers"],
	"utility_shelf": ["UtilityShelves"], "classroom_table": ["ClassroomTables"],
	"exhibit_case": ["ExhibitCases"], "vintage_desk": ["VintageDesks"], "hose_rack": ["HoseRacks"],
}

const STRUCTURE_PARTS: Array[String] = ["DrywallWalls", "WoodTrim", "StairSteps"]

const TINTS: Dictionary = {
	"Sofas": [Color(0.40, 0.45, 0.50), Color(0.56, 0.50, 0.42), Color(0.30, 0.40, 0.36), Color(0.50, 0.32, 0.24), Color(0.62, 0.60, 0.56)],
	"Loveseats": [Color(0.56, 0.50, 0.42), Color(0.36, 0.42, 0.52), Color(0.46, 0.50, 0.38)],
	"Armchairs": [Color(0.62, 0.40, 0.24), Color(0.30, 0.42, 0.44), Color(0.60, 0.56, 0.48)],
	"Rugs": [Color(0.62, 0.30, 0.26), Color(0.32, 0.42, 0.54), Color(0.66, 0.58, 0.44), Color(0.36, 0.46, 0.38)],
	"Blankets": [Color(0.30, 0.40, 0.56), Color(0.52, 0.56, 0.46), Color(0.66, 0.42, 0.34), Color(0.74, 0.70, 0.62)],
	"KitchenCounters": [Color(0.94, 0.93, 0.89), Color(0.62, 0.43, 0.27), Color(0.50, 0.58, 0.54)],
	"DiningTables": [Color(0.66, 0.46, 0.28), Color(0.48, 0.31, 0.19), Color(0.74, 0.58, 0.40)],
	"Dressers": [Color(0.56, 0.38, 0.24), Color(0.80, 0.78, 0.72), Color(0.42, 0.28, 0.18)],
}
## Pieces that must match another archetype's palette inside one home.
const TINT_LIKE: Dictionary = {
	"KitchenSinks": "KitchenCounters", "UpperCabinets": "KitchenCounters", "KitchenIslands": "KitchenCounters",
	"Vanities": "KitchenCounters", "Chairs": "DiningTables", "Stools": "DiningTables", "CoffeeTables": "DiningTables", "CafeTables": "DiningTables",
	"Beds": "Dressers", "Nightstands": "Dressers",
}

## Used only when interior_floorplans.json cannot be found.
const FALLBACK_TEMPLATE: Dictionary = {
	"min_rect": [0, 0], "fallback": "", "floors": [{"level": 1,
		"walls": [{"from": [0.62, 0.0], "to": [0.62, 1.0], "doors": [{"at": 0.62, "w": 0.95}]}],
		"rooms": [
			{"name": "Living Room", "rect": [0, 0.45, 0.62, 1], "items": [
				{"a": "sofa", "wall": "W", "at": 0.2, "id": "sofa"}, {"a": "rug", "rel": "sofa", "d": [0.2, 0.75], "yaw": 0, "attach": true},
				{"a": "coffee_table", "rel": "sofa", "d": [0.42, 0.72], "yaw": 0}, {"a": "tv_console", "wall": "E", "at": 0.9},
				{"a": "floor_lamp", "wall": "W", "at": 1.0}]},
			{"name": "Kitchen", "rect": [0, 0, 0.62, 0.45], "items": [
				{"run": ["fridge", "counter", "stove", "counter", "sink"], "wall": "N"}]},
			{"name": "Bedroom", "rect": [0.62, 0, 1, 1], "items": [
				{"a": "bed", "wall": "N", "at": 0.5, "id": "bed"}, {"a": "nightstand", "rel": "bed", "d": [1.04, -0.8], "yaw": 0},
				{"a": "dresser", "wall": "S", "at": 0.5}]}]}],
}


class Interior:
	extends RefCounted
	var label: String = ""
	var template: String = ""
	var center: Vector3 = Vector3.ZERO
	var radius: float = 8.0
	var frame: Transform3D = Transform3D.IDENTITY     # local XZ -> world, y = 0
	var fit: Rect2 = Rect2()
	var seed_id: int = 0
	var rooms: PackedStringArray = PackedStringArray()
	var buffers: Dictionary = {}                      # archetype -> PackedFloat32Array
	var solids: Array[Dictionary] = []                # {"xf": Transform3D, "size": Vector3, "layer": int}
	var lamps: PackedVector3Array = PackedVector3Array()
	var aabb: AABB = AABB()
	var footprints: Array[Dictionary] = []            # {"part": String, "rect": Rect2}
	var dropped: PackedStringArray = PackedStringArray()
	var body: Node3D = null


var interiors: Array[Interior] = []
var stats: Dictionary = {}

var _wx: WeatherLightingController = null
var _mmis: Dictionary = {}                 # archetype -> MultiMeshInstance3D
var _active: Dictionary = {}               # index -> true
var _shade_mat: StandardMaterial3D = null
var _lamp_lights: Array[OmniLight3D] = []
var _tick: float = 0.0
var _last_night: float = -1.0


# ------------------------------------------------------------------------------ setup

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary) -> void:
	name = "DetailedBuildingInteriors"
	_wx = wx
	var plan := _load_plan()
	var templates: Dictionary = plan.get("templates", {})

	for w in instances_dict.get("walkin_colliders", []):
		if typeof(w) != TYPE_ARRAY or (w as Array).size() < 8:
			continue
		var rec := _record_for_walkin(w, plan.get("buildings", []))
		_add_interior(rec, templates)
	for s in plan.get("shells", []):
		if typeof(s) == TYPE_DICTIONARY:
			_add_interior(s, templates)

	_build_multimeshes()
	_build_lamp_lights()
	_collect_stats()
	var origin := Vector3(0.0, wd.st9_z0 if wd != null else 48.6, 0.0)
	_refresh(_camera_position(origin))
	_update_night(true)
	print("  DetailedBuildingInteriors: %d buildings, %d rooms, %d furniture pieces, %d wall panels in %d MultiMeshes" % [
		stats["buildings"], stats["rooms"], stats["furniture"], stats["wall_panels"], _mmis.size()
	])


func _load_plan() -> Dictionary:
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
			return parsed
		push_warning("DetailedBuildingInteriors: invalid JSON in " + p)
	push_warning("DetailedBuildingInteriors: interior_floorplans.json not found, using the built-in layout")
	return {}


func _record_for_walkin(w: Array, records: Array) -> Dictionary:
	## The planned record for this collider, or a clamp-only record if the world was rebuilt since.
	var gx := float(w[0])
	var gz := float(w[1])
	var lu := float(w[2])
	var lv := float(w[3])
	for r in records:
		if absf(float(r["gx"]) - gx) + absf(float(r["gz"]) - gz) < 0.5 \
				and absf(float(r["lu"]) - lu) < 0.3 and absf(float(r["lv"]) - lv) < 0.3 \
				and absf(angle_difference(float(r["yaw"]), float(w[4]))) < 0.03:
			var rec: Dictionary = (r as Dictionary).duplicate()
			rec["y_eave"] = float(w[6])
			if absf(float(rec["floor_y"][0]) - float(w[5]) - 0.08) > 0.12:
				rec["floor_y"] = _estimate_floors(float(w[5]), float(w[6]), int(rec.get("stories", 1)))
			return rec
	var stories := clampi(roundi((float(w[6]) - float(w[5])) / 3.1), 1, 5)
	var hu := lu * CLAMP_FRACTION
	var hv := lv * CLAMP_FRACTION
	return {
		"id": "", "address": "", "stories": stories, "gx": gx, "gz": gz, "lu": lu, "lv": lv, "yaw": float(w[4]),
		"template": "portland_foursquare_2story" if stories >= 2 else "craftsman_bungalow_1story",
		"fit_rect": [-hu, -hv, hu, hv], "walk_rect": [-hu, -hv, hu, hv],
		"floor_y": _estimate_floors(float(w[5]), float(w[6]), stories), "y_eave": float(w[6]),
		"doors": [[0.0, lv * 0.5]],
	}


func _estimate_floors(y_bot: float, y_eave: float, stories: int) -> Array:
	# Same storey spacing the world builder uses for the rendered floor slabs
	var n := maxi(stories, 1)
	var sh := maxf(2.6, (y_eave - y_bot) / float(n))
	var out: Array = []
	for i in range(n):
		out.append(y_bot + float(i) * sh + 0.08)
	return out


# ------------------------------------------------------------------------------ layout solver

class Ctx:
	extends RefCounted
	var interior: Interior
	var fit: Rect2
	var floor_y: float
	var blocked: Array[Rect2] = []       # walls, door swings, stairs, existing furniture
	var occupied: Array[Dictionary] = [] # {"rect": Rect2, "id": String}
	var placed: Dictionary = {}          # id -> {"pos": Vector2, "yaw": float}


func _add_interior(rec: Dictionary, templates: Dictionary) -> void:
	var lu := float(rec.get("lu", 0.0))
	var lv := float(rec.get("lv", 0.0))
	if lu < 2.0 or lv < 2.0:
		return
	var limit := Rect2(-lu * CLAMP_FRACTION, -lv * CLAMP_FRACTION, lu * CLAMP_FRACTION * 2.0, lv * CLAMP_FRACTION * 2.0)
	var fit := _rect_from(rec.get("fit_rect", [])).intersection(limit)
	if fit.size.x < 2.2 or fit.size.y < 2.2:
		return

	var tname := str(rec.get("template", ""))
	var guard := 0
	while templates.has(tname) and guard < 4:
		var mr: Array = templates[tname].get("min_rect", [0, 0])
		var fb := str(templates[tname].get("fallback", ""))
		if fb.is_empty() or (fit.size.x >= float(mr[0]) - 0.01 and fit.size.y >= float(mr[1]) - 0.01):
			break
		tname = fb
		guard += 1
	var tmpl: Dictionary = templates.get(tname, FALLBACK_TEMPLATE)

	var it := Interior.new()
	it.label = str(rec.get("address", ""))
	it.template = tname if templates.has(tname) else "built_in"
	it.fit = fit
	it.seed_id = absi(int(float(rec["gx"]) * 37.0) + int(float(rec["gz"]) * 91.0))
	it.frame = Transform3D(Basis(Vector3.UP, float(rec["yaw"])), Vector3(float(rec["gx"]), 0.0, float(rec["gz"])))
	it.radius = 0.5 * Vector2(lu, lv).length()

	var floor_ys: Array = rec.get("floor_y", [])
	if floor_ys.is_empty():
		return
	it.center = it.frame.origin + Vector3.UP * (float(floor_ys[0]) + 1.4)
	var walk := _rect_from(rec.get("walk_rect", rec.get("fit_rect", [])))
	var well := Rect2()

	for fl in tmpl.get("floors", []):
		var level := int(fl.get("level", 1))
		if level > floor_ys.size():
			continue
		var c := Ctx.new()
		c.interior = it
		c.fit = fit
		c.floor_y = float(floor_ys[level - 1]) + FLOOR_LIFT
		var ceiling := float(rec.get("ceiling_y", float(rec.get("y_eave", c.floor_y + 2.8)) - 0.10))
		if level < floor_ys.size():
			ceiling = float(floor_ys[level])
		var height := clampf(ceiling - c.floor_y - 0.01, 2.2, 6.0)

		if level == 1:
			for o in rec.get("obstacles", []):
				c.blocked.append(_rect_from(o))
			for d in rec.get("doors", []):
				c.blocked.append(_front_door_clearance(Vector2(float(d[0]), float(d[1])), lu, lv, fit))
			if fl.has("stairs") and floor_ys.size() > 1:
				well = _build_stairs(c, fl["stairs"], float(floor_ys[1]) - c.floor_y)
				if well.has_area():
					c.blocked.append(well.grow_individual(0.0, 0.7, 0.0, 0.7).intersection(fit))
		elif well.has_area():
			c.blocked.append(well.grow_individual(0.08, 0.9, 0.0, 0.0).intersection(fit))
			_build_upper_floor(c, walk, well)

		for wl in fl.get("walls", []):
			if _meets_min_rect(wl, fit):
				_build_wall(c, wl, height)
		for rm in fl.get("rooms", []):
			if _meets_min_rect(rm, fit):
				_furnish_room(c, rm)
	interiors.append(it)


func _rect_from(a: Array) -> Rect2:
	if a.size() < 4:
		return Rect2()
	return Rect2(float(a[0]), float(a[1]), float(a[2]) - float(a[0]), float(a[3]) - float(a[1]))


func _resolve_rect(d: Dictionary, fit: Rect2) -> Rect2:
	if d.has("m"):
		return _rect_from(d["m"]).intersection(fit)
	var r: Array = d.get("rect", [0, 0, 1, 1])
	return Rect2(fit.position + Vector2(float(r[0]), float(r[1])) * fit.size,
		Vector2(float(r[2]) - float(r[0]), float(r[3]) - float(r[1])) * fit.size)


func _meets_min_rect(d: Dictionary, fit: Rect2) -> bool:
	var mr: Array = d.get("min_rect", [0, 0])
	if d.has("unless_rect"):
		var ur: Array = d["unless_rect"]
		if fit.size.x >= float(ur[0]) and fit.size.y >= float(ur[1]):
			return false
	return fit.size.x >= float(mr[0]) and fit.size.y >= float(mr[1])


func _front_door_clearance(door: Vector2, lu: float, lv: float, fit: Rect2) -> Rect2:
	# Keep the area just inside a street door free, whichever side of the house it is on
	var on_z := lv * 0.5 - absf(door.y) < lu * 0.5 - absf(door.x)
	var hw := FRONT_DOOR_HALF_WIDTH
	var dep := FRONT_DOOR_CLEAR_DEPTH
	if on_z:
		var z := fit.end.y - dep if door.y > 0.0 else fit.position.y
		return Rect2(door.x - hw, z, hw * 2.0, dep)
	var x := fit.end.x - dep if door.x > 0.0 else fit.position.x
	return Rect2(x, door.y - hw, dep, hw * 2.0)


func _build_wall(c: Ctx, wl: Dictionary, height: float) -> void:
	var a: Vector2
	var b: Vector2
	if wl.has("m"):
		a = Vector2(float(wl["m"][0]), float(wl["m"][1]))
		b = Vector2(float(wl["m"][2]), float(wl["m"][3]))
	else:
		a = c.fit.position + Vector2(float(wl["from"][0]), float(wl["from"][1])) * c.fit.size
		b = c.fit.position + Vector2(float(wl["to"][0]), float(wl["to"][1])) * c.fit.size
	var length := a.distance_to(b)
	if length < 0.3:
		return
	var along_x := absf(b.x - a.x) > absf(b.y - a.y)

	# Door openings as [start, end] distances from a, kept clear of the wall ends
	var gaps: Array[Vector2] = []
	for d in wl.get("doors", []):
		var dw := minf(float(d["w"]), length - 0.2)
		if dw < 0.75:
			continue
		var mid := clampf(float(d["at"]) * length, dw * 0.5 + 0.1, length - dw * 0.5 - 0.1)
		if gaps.is_empty() or mid - dw * 0.5 > gaps[-1].y + 0.2:
			gaps.append(Vector2(mid - dw * 0.5, mid + dw * 0.5))

	var cursor := 0.0
	for g in gaps:
		_wall_panel(c, a, along_x, cursor, g.x, 0.0, height)
		if height > DOOR_HEAD_HEIGHT + 0.05:
			_wall_panel(c, a, along_x, g.x, g.y, DOOR_HEAD_HEIGHT, height)
		_door_casing(c, a, along_x, g)
		var swing := _span_rect(a, along_x, g.x, g.y, DOOR_SWING_CLEAR)
		c.blocked.append(swing)
		cursor = g.y
	_wall_panel(c, a, along_x, cursor, length, 0.0, height)


func _span_rect(a: Vector2, along_x: bool, s0: float, s1: float, half: float) -> Rect2:
	if along_x:
		return Rect2(a.x + s0, a.y - half, s1 - s0, half * 2.0)
	return Rect2(a.x - half, a.y + s0, half * 2.0, s1 - s0)


func _wall_panel(c: Ctx, a: Vector2, along_x: bool, s0: float, s1: float, y0: float, y1: float) -> void:
	if s1 - s0 < 0.05 or y1 - y0 < 0.05:
		return
	var r := _span_rect(a, along_x, s0, s1, WALL_THICKNESS * 0.5).intersection(c.fit)
	if not r.has_area():
		return
	_emit_box(c, "DrywallWalls", r, y0, y1, Color.WHITE)
	_add_solid(c, r, y0, y1, 2)
	if y0 < 0.01:
		c.blocked.append(r)
		_emit_box(c, "WoodTrim", r.grow(0.015).intersection(c.fit), 0.0, BASEBOARD_HEIGHT, Color(0.93, 0.92, 0.88))


func _door_casing(c: Ctx, a: Vector2, along_x: bool, g: Vector2) -> void:
	var half := WALL_THICKNESS * 0.5 + 0.02
	var col := Color(0.93, 0.92, 0.88)
	for s in [g.x - 0.07, g.y]:
		_emit_box(c, "WoodTrim", _span_rect(a, along_x, s, s + 0.07, half).intersection(c.fit), 0.0, DOOR_HEAD_HEIGHT, col)
	_emit_box(c, "WoodTrim", _span_rect(a, along_x, g.x - 0.10, g.y + 0.10, half).intersection(c.fit),
		DOOR_HEAD_HEIGHT, DOOR_HEAD_HEIGHT + 0.11, col)


func _build_stairs(c: Ctx, st: Dictionary, rise: float) -> Rect2:
	## Straight flight along Z: bottom step near the front (+Z), top landing towards the back.
	var hall := _resolve_rect({"rect": st["room"]}, c.fit)
	var width := minf(float(st.get("width", 0.95)), hall.size.x * 0.46)
	var run_len := minf(hall.size.y - STAIR_FOOT_GAP, rise * 1.2)
	if width < 0.7 or rise < 2.0 or run_len < rise * 0.82:
		c.interior.dropped.append("stairs")
		return Rect2()
	var x1 := hall.end.x - WALL_THICKNESS * 0.5 - 0.02
	var x0 := x1 - width
	var z_top := hall.end.y - STAIR_FOOT_GAP - run_len
	var steps := maxi(10, roundi(rise / 0.19))
	var tread := run_len / float(steps)
	var oak := Color(0.62, 0.43, 0.27)
	for i in range(steps):
		var z1 := z_top + run_len - float(i) * tread
		var y1 := rise * float(i + 1) / float(steps) - 0.012
		var y0 := maxf(0.0, y1 - 0.42)
		_emit_box(c, "StairSteps", Rect2(x0, z1 - tread, width, tread), y0, y1, oak if i % 2 == 0 else oak.darkened(0.06))
	# Handrail posts on the open side
	for i in range(0, steps, 2):
		var pz := z_top + run_len - (float(i) + 0.5) * tread
		var py := rise * float(i + 1) / float(steps)
		_emit_box(c, "WoodTrim", Rect2(x0, pz - 0.02, 0.04, 0.04), py, py + 0.88, Color(0.93, 0.92, 0.88))

	# Smooth ramp collider, raised slightly above the upper slab edge. Flush, the player's capsule
	# touches that edge early with a steep normal, which counts as a wall and stops the climb.
	var angle := atan2(rise, run_len)
	var ramp_len := Vector2(rise, run_len).length()
	var mid := Vector3(0.5 * (x0 + x1), c.floor_y + rise * 0.5, z_top + run_len * 0.5)
	var ramp_basis := Basis(Vector3.RIGHT, angle)
	var local := Transform3D(ramp_basis, mid - ramp_basis.y * (0.08 - RAMP_LIFT) + ramp_basis.z * 0.08)
	c.interior.solids.append({"xf": c.interior.frame * local, "size": Vector3(width, 0.16, ramp_len + 0.16), "layer": 1})
	return Rect2(x0, z_top, width, run_len)


func _build_upper_floor(c: Ctx, walk: Rect2, well: Rect2) -> void:
	## Walkable upper slab around the stairwell. The visible slab is part of the building mesh.
	var pieces: Array[Rect2] = [
		Rect2(walk.position, Vector2(well.position.x - walk.position.x, walk.size.y)),
		Rect2(well.end.x, walk.position.y, walk.end.x - well.end.x, walk.size.y),
		Rect2(well.position.x, walk.position.y, well.size.x, well.position.y - walk.position.y),
		Rect2(well.position.x, well.end.y, well.size.x, walk.end.y - well.end.y),
	]
	for r in pieces:
		if r.size.x > 0.02 and r.size.y > 0.02:
			_add_solid(c, r, -0.16, 0.0, 1)
	# Guard rail along the open side and the foot end of the well
	var white := Color(0.93, 0.92, 0.88)
	var side := Rect2(well.position.x - 0.05, well.position.y, 0.05, well.size.y)
	var foot := Rect2(well.position.x, well.end.y, well.size.x, 0.05)
	for r in [side, foot]:
		_emit_box(c, "WoodTrim", r, 0.88, 0.94, white)
		_add_solid(c, r, 0.0, 0.94, 2)
		var n := maxi(2, roundi(maxf(r.size.x, r.size.y) / 0.22))
		for i in range(n + 1):
			var p: Vector2 = r.position + Vector2(maxf(r.size.x - 0.05, 0.0), maxf(r.size.y - 0.05, 0.0)) * (float(i) / float(n))
			_emit_box(c, "WoodTrim", Rect2(p, Vector2(0.03, 0.03)), 0.0, 0.88, white)


func _furnish_room(c: Ctx, rm: Dictionary) -> void:
	var full := _resolve_rect(rm, c.fit)
	if full.size.x < 0.8 or full.size.y < 0.8:
		return
	var inner := full.grow(-(WALL_THICKNESS * 0.5 + 0.02)).intersection(c.fit)
	c.interior.rooms.append(str(rm.get("name", "Room")))
	c.placed.clear()
	for item in rm.get("items", []):
		if item.has("run"):
			_place_run(c, inner, item)
		elif not _place_item(c, inner, item):
			if item.has("or"):
				var second: Dictionary = (item as Dictionary).duplicate()
				second["a"] = item["or"]
				if _place_item(c, inner, second):
					continue
			c.interior.dropped.append("%s/%s" % [rm.get("name", "Room"), item.get("a", "?")])


func _place_item(c: Ctx, inner: Rect2, item: Dictionary) -> bool:
	var key := str(item.get("a", ""))
	if not FOOTPRINT.has(key):
		return false
	if item.has("rel"):
		return _place_relative(c, inner, item, key)
	if item.has("c"):
		return _place_centered(c, inner, item, key)
	var sides: Array = [item.get("wall", "N")]
	sides.append_array(item.get("alt", []))
	for s in sides:
		var lane := _lane(inner, str(s), FOOTPRINT[key])
		if lane.is_empty():
			continue
		var span: float = lane["span"]
		var start := clampf(float(item.get("at", 0.5)), 0.0, 1.0) * span
		var step := 0.0
		while step <= span + 0.2:
			for t in ([start] if step == 0.0 else [start + step, start - step]):
				if t < -0.001 or t > span + 0.001:
					continue
				var pos: Vector2 = lane["origin"] + lane["dir"] * t
				if _try_commit(c, inner, key, pos, lane["yaw"], str(item.get("id", ""))):
					return true
			step += 0.2
	return false


func _lane(inner: Rect2, side: String, fp: Vector2) -> Dictionary:
	## Track of possible centre positions for a piece backed against one side of the room.
	var hw := fp.x * 0.5
	var hd := fp.y * 0.5
	var lane: Dictionary = {}
	match side:
		"N": lane = {"origin": Vector2(inner.position.x + hw, inner.position.y + hd), "dir": Vector2.RIGHT, "span": inner.size.x - fp.x, "yaw": 0.0}
		"S": lane = {"origin": Vector2(inner.position.x + hw, inner.end.y - hd), "dir": Vector2.RIGHT, "span": inner.size.x - fp.x, "yaw": PI}
		"W": lane = {"origin": Vector2(inner.position.x + hd, inner.position.y + hw), "dir": Vector2.DOWN, "span": inner.size.y - fp.x, "yaw": PI * 0.5}
		"E": lane = {"origin": Vector2(inner.end.x - hd, inner.position.y + hw), "dir": Vector2.DOWN, "span": inner.size.y - fp.x, "yaw": -PI * 0.5}
	if lane.is_empty() or float(lane["span"]) < 0.0:
		return {}
	return lane


func _place_centered(c: Ctx, inner: Rect2, item: Dictionary, key: String) -> bool:
	var want: Vector2 = inner.position + Vector2(float(item["c"][0]), float(item["c"][1])) * inner.size
	var id := str(item.get("id", ""))
	for turn in [0.0, 90.0]:
		var yaw := deg_to_rad(float(item.get("yaw", 0.0)) + float(turn))
		var ext := _footprint_rect(Vector2.ZERO, yaw, FOOTPRINT[key]).size * 0.5
		if ext.x * 2.0 > inner.size.x or ext.y * 2.0 > inner.size.y:
			continue
		for ring in range(0, 9):
			for k in range(1 if ring == 0 else 8):
				var off := Vector2.from_angle(TAU * float(k) / 8.0) * (0.22 * float(ring))
				var pos := (want + off).clamp(inner.position + ext, inner.end - ext)
				if _try_commit(c, inner, key, pos, yaw, id):
					return true
	return false


func _place_relative(c: Ctx, inner: Rect2, item: Dictionary, key: String) -> bool:
	var pid := str(item["rel"])
	if not c.placed.has(pid):
		return false
	var parent: Dictionary = c.placed[pid]
	var pyaw: float = parent["yaw"]
	var ppos: Vector2 = parent["pos"]
	var pos := ppos + _rotate(Vector2(float(item["d"][0]), float(item["d"][1])), pyaw)
	var yaw := pyaw + deg_to_rad(float(item.get("yaw", 0.0)))
	if bool(item.get("attach", false)):
		# Rugs may lie under furniture, so only the room outline matters
		var ext := _footprint_rect(Vector2.ZERO, yaw, FOOTPRINT[key]).size * 0.5
		if ext.x * 2.0 > inner.size.x or ext.y * 2.0 > inner.size.y:
			return false
		_commit(c, key, pos.clamp(inner.position + ext, inner.end - ext), yaw, "")
		return true
	return _try_commit(c, inner, key, pos, yaw, str(item.get("id", "")), pid)


func _place_run(c: Ctx, inner: Rect2, item: Dictionary) -> void:
	## Kitchen run: units side by side along one wall, stepping over doors and occupied spots.
	var side := str(item.get("wall", "N"))
	var length := inner.size.x if side == "N" or side == "S" else inner.size.y
	var reverse := bool(item.get("rev", false))
	var cursor := maxf(float(item.get("start", 0.0)) * length, float(item.get("gap", 0.0)))
	for k in item["run"]:
		var key := str(k)
		var fp: Vector2 = FOOTPRINT[key]
		var lane := _lane(inner, side, fp)
		if lane.is_empty():
			continue
		var t := cursor
		while t <= float(lane["span"]) + 0.001:
			var along := float(lane["span"]) - t if reverse else t
			var pos: Vector2 = lane["origin"] + lane["dir"] * along
			if _try_commit(c, inner, key, pos, lane["yaw"], ""):
				cursor = t + fp.x
				if bool(item.get("uppers", false)) and key == "counter":
					var back := (fp.y - (FOOTPRINT["upper"] as Vector2).y) * 0.5
					_commit(c, "upper", pos + _rotate(Vector2(0.0, -back), lane["yaw"]), lane["yaw"], "")
				break
			t += 0.1


func _rotate(v: Vector2, yaw: float) -> Vector2:
	# Same sense as Basis(Vector3.UP, yaw) acting on (x, 0, z)
	return Vector2(v.x * cos(yaw) + v.y * sin(yaw), -v.x * sin(yaw) + v.y * cos(yaw))


func _footprint_rect(pos: Vector2, yaw: float, fp: Vector2) -> Rect2:
	var quarter := absf(sin(yaw)) > 0.5
	var s := Vector2(fp.y, fp.x) if quarter else fp
	return Rect2(pos - s * 0.5, s)


func _try_commit(c: Ctx, inner: Rect2, key: String, pos: Vector2, yaw: float, id: String, ignore_id: String = "") -> bool:
	var r := _footprint_rect(pos, yaw, FOOTPRINT[key])
	if not inner.grow(0.002).encloses(r) or not c.fit.grow(0.002).encloses(r):
		return false
	var test := r.grow(-0.012)
	var is_flat := key == "runner" or key.begins_with("rug")
	if not is_flat:
		for b in c.blocked:
			if b.intersects(test):
				return false
		for o in c.occupied:
			if (ignore_id.is_empty() or o["id"] != ignore_id) and (o["rect"] as Rect2).intersects(test):
				return false
		c.occupied.append({"rect": r, "id": id})
	_commit(c, key, pos, yaw, id)
	return true


func _commit(c: Ctx, key: String, pos: Vector2, yaw: float, id: String) -> void:
	if not id.is_empty():
		c.placed[id] = {"pos": pos, "yaw": yaw}
	var fp: Vector2 = FOOTPRINT[key]
	var sc := Vector3.ONE
	if key == "rug_small" or key == "runner":
		var base: Vector2 = FOOTPRINT["rug"]
		sc = Vector3(fp.x / base.x, 1.0, fp.y / base.y)
	var lift := 0.006 if key == "rug_small" else 0.0
	var local := Transform3D(Basis(Vector3.UP, yaw) * Basis.from_scale(sc), Vector3(pos.x, c.floor_y + lift, pos.y))
	for part in PARTS[key]:
		_emit(c.interior, part, c.interior.frame * local, _tint(part, c.interior.seed_id, c.interior.rooms.size()))
	c.interior.footprints.append({"part": key, "rect": _footprint_rect(pos, yaw, fp), "y": c.floor_y})
	if key == "floor_lamp":
		c.interior.lamps.append(c.interior.frame * Vector3(pos.x, c.floor_y + 1.45, pos.y))


func _tint(part: String, seed_id: int, room_index: int) -> Color:
	var pal: Array = TINTS.get(str(TINT_LIKE.get(part, part)), [])
	if pal.is_empty():
		return Color.WHITE
	# Rugs and blankets vary by room; everything else matches across the home
	var shift := room_index if part == "Rugs" or part == "Blankets" else 0
	return pal[(seed_id + shift) % pal.size()]


func _emit_box(c: Ctx, part: String, r: Rect2, y0: float, y1: float, col: Color) -> void:
	if not r.has_area() or y1 <= y0:
		return
	var mid := r.get_center()
	var local := Transform3D(Basis.from_scale(Vector3(r.size.x, y1 - y0, r.size.y)), Vector3(mid.x, c.floor_y + 0.5 * (y0 + y1), mid.y))
	_emit(c.interior, part, c.interior.frame * local, col)
	c.interior.footprints.append({"part": part, "rect": r, "y": c.floor_y, "y0": y0})


func _add_solid(c: Ctx, r: Rect2, y0: float, y1: float, layer: int) -> void:
	var mid := r.get_center()
	var local := Transform3D(Basis.IDENTITY, Vector3(mid.x, c.floor_y + 0.5 * (y0 + y1), mid.y))
	c.interior.solids.append({"xf": c.interior.frame * local, "size": Vector3(r.size.x, y1 - y0, r.size.y), "layer": layer})


func _emit(it: Interior, part: String, xf: Transform3D, col: Color) -> void:
	if not it.buffers.has(part):
		it.buffers[part] = PackedFloat32Array()
	var buf: PackedFloat32Array = it.buffers[part]
	var b := xf.basis
	var o := xf.origin
	buf.append_array(PackedFloat32Array([
		b.x.x, b.y.x, b.z.x, o.x,
		b.x.y, b.y.y, b.z.y, o.y,
		b.x.z, b.y.z, b.z.z, o.z,
		col.r, col.g, col.b, 1.0,
	]))
	it.buffers[part] = buf
	var pad := AABB(o - Vector3(1.6, 0.5, 1.6), Vector3(3.2, 3.6, 3.2))
	it.aabb = pad if it.aabb.size == Vector3.ZERO else it.aabb.merge(pad)


# ------------------------------------------------------------------------------ streaming

func _process(delta: float) -> void:
	_tick += delta
	if _tick < REFRESH_INTERVAL or interiors.is_empty():
		return
	_tick = 0.0
	var cam := _camera_position(Vector3.INF)
	if cam == Vector3.INF:
		return
	_refresh(cam)
	_update_night(false)
	_update_lamp_lights(cam)


func _camera_position(fallback: Vector3) -> Vector3:
	if not is_inside_tree():
		return fallback
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp != null else null
	return cam.global_position if cam != null else fallback


func _refresh(cam: Vector3) -> void:
	var changed := false
	for i in range(interiors.size()):
		var it := interiors[i]
		var d := cam.distance_to(it.center) - it.radius
		var was := _active.has(i)
		var now := d < CULL_DISTANCE + (CULL_HYSTERESIS if was else 0.0)
		if now == was:
			continue
		changed = true
		if now:
			_active[i] = true
			_spawn_solids(it)
		else:
			_active.erase(i)
			if is_instance_valid(it.body):
				it.body.queue_free()
			it.body = null
	if changed:
		_upload()


func _upload() -> void:
	var bounds := AABB()
	for i in _active:
		var bb: AABB = interiors[i].aabb
		bounds = bb if bounds.size == Vector3.ZERO else bounds.merge(bb)
	for part in _mmis:
		var data := PackedFloat32Array()
		for i in _active:
			if interiors[i].buffers.has(part):
				data.append_array(interiors[i].buffers[part])
		var mmi: MultiMeshInstance3D = _mmis[part]
		var n := data.size() / FLOATS_PER_INSTANCE
		mmi.visible = n > 0
		if n == 0:
			continue
		if mmi.multimesh.instance_count != n:
			mmi.multimesh.instance_count = n
		mmi.multimesh.buffer = data
		mmi.custom_aabb = bounds


func _spawn_solids(it: Interior) -> void:
	if it.solids.is_empty():
		return
	var holder := Node3D.new()
	holder.name = "InteriorSolids"
	var bodies: Dictionary = {}
	for s in it.solids:
		var layer: int = s["layer"]
		if not bodies.has(layer):
			var sb := StaticBody3D.new()
			sb.collision_layer = layer
			sb.collision_mask = 0
			holder.add_child(sb)
			bodies[layer] = sb
		var cs := CollisionShape3D.new()
		var bx := BoxShape3D.new()
		bx.size = s["size"]
		cs.shape = bx
		cs.transform = s["xf"]
		(bodies[layer] as StaticBody3D).add_child(cs)
	it.body = holder
	add_child(holder)


# ------------------------------------------------------------------------------ night lighting

func _night() -> float:
	return clampf(_wx.night_factor, 0.0, 1.0) if is_instance_valid(_wx) else 0.0


func _update_night(force: bool) -> void:
	var n := _night()
	if _shade_mat == null or (not force and absf(n - _last_night) < 0.004):
		return
	_last_night = n
	_shade_mat.emission_energy_multiplier = lerpf(0.0, 2.2, smoothstep(0.08, 0.75, n))


func _build_lamp_lights() -> void:
	for i in range(LAMP_LIGHT_COUNT):
		var l := OmniLight3D.new()
		l.name = "InteriorLampGlow_%d" % i
		l.light_color = Color(1.0, 0.78, 0.52)
		l.light_energy = 0.0
		l.omni_range = 5.2
		l.omni_attenuation = 1.3
		l.shadow_enabled = false
		l.visible = false
		add_child(l)
		_lamp_lights.append(l)


func _update_lamp_lights(cam: Vector3) -> void:
	var energy := 1.7 * smoothstep(0.08, 0.75, _night())
	var near: Array[Dictionary] = []
	if energy > 0.02:
		for i in _active:
			for p in interiors[i].lamps:
				var d := cam.distance_to(p)
				if d < LAMP_LIGHT_RADIUS:
					near.append({"d": d, "p": p})
		near.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["d"] < b["d"])
	for i in range(_lamp_lights.size()):
		var l := _lamp_lights[i]
		l.visible = i < near.size()
		if l.visible:
			l.global_position = near[i]["p"]
			# Fade with distance so pooled lights never pop when they move to another lamp
			l.light_energy = energy * clampf((LAMP_LIGHT_RADIUS - float(near[i]["d"])) / 12.0, 0.0, 1.0)


# ------------------------------------------------------------------------------ reporting

func _collect_stats() -> void:
	var rooms := 0
	var furniture := 0
	var panels := 0
	var by_part: Dictionary = {}
	var by_template: Dictionary = {}
	for it in interiors:
		rooms += it.rooms.size()
		by_template[it.template] = int(by_template.get(it.template, 0)) + 1
		for f in it.footprints:
			if PARTS.has(f["part"]):
				furniture += 1
		for part in it.buffers:
			var n: int = (it.buffers[part] as PackedFloat32Array).size() / FLOATS_PER_INSTANCE
			by_part[part] = int(by_part.get(part, 0)) + n
			if part == "DrywallWalls":
				panels += n
	stats = {
		"buildings": interiors.size(), "rooms": rooms, "furniture": furniture, "wall_panels": panels,
		"instances_by_archetype": by_part, "buildings_by_template": by_template,
	}


# ------------------------------------------------------------------------------ meshes & materials

func _build_multimeshes() -> void:
	var used: Dictionary = {}
	for it in interiors:
		for part in it.buffers:
			used[part] = true
	for part in used:
		var mesh := _make_mesh(part)
		if mesh == null:
			push_warning("DetailedBuildingInteriors: no mesh for " + str(part))
			continue
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.mesh = mesh
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "MM_Int_" + str(part)
		mmi.multimesh = mm
		mmi.layers = RENDER_LAYER
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		mmi.visible = false
		add_child(mmi)
		_mmis[part] = mmi


func _material(part: String) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.resource_name = "Int_" + part
	m.vertex_color_use_as_albedo = true
	m.vertex_color_is_srgb = true
	m.roughness = 0.72
	# Per-pixel dither fade: fully visible up to FADE_START, gone at CULL_DISTANCE
	m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_DITHER
	m.distance_fade_min_distance = CULL_DISTANCE
	m.distance_fade_max_distance = FADE_START
	match part:
		"DrywallWalls":
			m.roughness = 0.94
			m.albedo_color = Color(0.93, 0.91, 0.86)
			var nrm := _texture("res://textures/plaster_wall/normal.jpg")
			if nrm != null:
				m.normal_enabled = true
				m.normal_texture = nrm
				m.normal_scale = 0.25
				m.uv1_triplanar = true
				m.uv1_world_triplanar = true
				m.uv1_scale = Vector3.ONE * 0.4
		"Fridges":
			m.metallic = 0.70
			m.roughness = 0.34
		"Stoves", "SinkFixtures":
			m.metallic = 0.25
			m.roughness = 0.36
		"Bathtubs", "Toilets", "WasherDryers", "VanityTops":
			m.roughness = 0.20
		"TVs", "ExhibitCases":
			m.roughness = 0.24
		"Sofas", "Loveseats", "Armchairs", "Rugs", "Blankets", "Mattresses", "HoseRacks":
			m.roughness = 0.95
		"LampShades":
			m.emission_enabled = true
			m.emission = Color(1.0, 0.74, 0.44)
			m.emission_energy_multiplier = 0.0
			_shade_mat = m
		"DiningTables", "CafeTables", "Desks", "Dressers", "VintageDesks", "CoffeeTables", "StairSteps":
			m.roughness = 0.48
	return m


func _texture(path: String) -> Texture2D:
	return load(path) as Texture2D if ResourceLoader.exists(path) else null


func _make_mesh(part: String) -> ArrayMesh:
	var g := Geo.new()
	var white := Color.WHITE
	var dark := Color(0.10, 0.10, 0.11)
	var steel := Color(0.74, 0.76, 0.78)
	var wood := Color(0.50, 0.34, 0.21)
	var granite := Color(0.20, 0.21, 0.22)
	var porcelain := Color(0.95, 0.95, 0.93)
	match part:
		"DrywallWalls", "WoodTrim", "StairSteps":
			g.box(0, 0, 0, 1, 1, 1, white)
		"Sofas":
			# L-shape: back along -Z, chaise at the -X end
			g.box(0, 0.24, -0.315, 2.26, 0.30, 0.90, white.darkened(0.12))
			g.box(-0.72, 0.24, 0.44, 0.82, 0.30, 0.62, white.darkened(0.12))
			g.box(0, 0.62, -0.66, 2.26, 0.50, 0.20, white)
			g.box(-1.06, 0.50, -0.02, 0.16, 0.26, 1.50, white.darkened(0.05))
			g.box(1.06, 0.50, -0.315, 0.16, 0.26, 0.90, white.darkened(0.05))
			g.box(-0.63, 0.46, 0.09, 0.70, 0.15, 1.28, white)
			g.box(0.05, 0.46, -0.20, 0.64, 0.15, 0.68, white)
			g.box(0.66, 0.46, -0.20, 0.62, 0.15, 0.68, white)
			g.box(-0.60, 0.66, -0.48, 0.44, 0.36, 0.14, white.darkened(0.18))
			g.box(0.64, 0.66, -0.48, 0.44, 0.36, 0.14, white.darkened(0.18))
			for x in [-1.05, 1.05]:
				g.box(x, 0.045, -0.68, 0.06, 0.09, 0.06, wood)
			g.box(-1.05, 0.045, 0.66, 0.06, 0.09, 0.06, wood)
		"Loveseats", "Armchairs":
			var hw := 0.78 if part == "Loveseats" else 0.41
			g.box(0, 0.25, 0, hw * 2.0, 0.28, 0.82, white.darkened(0.12))
			g.box(0, 0.60, -0.33, hw * 2.0, 0.56, 0.18, white)
			for s in [-1.0, 1.0]:
				g.box(s * (hw - 0.08), 0.48, 0.0, 0.16, 0.24, 0.82, white.darkened(0.05))
				g.box(s * (hw - 0.06), 0.055, 0.34, 0.06, 0.11, 0.06, wood)
				g.box(s * (hw - 0.06), 0.055, -0.34, 0.06, 0.11, 0.06, wood)
			if part == "Loveseats":
				g.box(-0.31, 0.45, 0.07, 0.61, 0.14, 0.62, white)
				g.box(0.31, 0.45, 0.07, 0.61, 0.14, 0.62, white)
			else:
				g.box(0, 0.45, 0.07, 0.50, 0.14, 0.62, white)
		"CoffeeTables":
			g.box(0, 0.40, 0, 1.05, 0.05, 0.55, white)
			g.box(0, 0.15, 0, 0.93, 0.03, 0.43, white.darkened(0.15))
			g.legs(0.46, 0.21, 0.38, 0.05, white.darkened(0.2))
			g.box(-0.22, 0.45, 0.04, 0.26, 0.05, 0.19, Color(0.36, 0.55, 0.66))
			g.cylinder(0.26, 0.425, -0.02, 0.05, 0.10, 10, Color(1.0, 0.98, 0.94))
		"Rugs":
			g.box(0, 0.006, 0, 2.60, 0.012, 1.80, white)
			g.box(0, 0.0075, 0, 2.40, 0.012, 1.60, Color(1.0, 0.96, 0.88))
			g.box(0, 0.009, 0, 2.22, 0.012, 1.42, white.darkened(0.22))
			for i in range(5):
				g.box(-0.84 + 0.42 * float(i), 0.0105, 0, 0.16, 0.012, 1.10, white.darkened(0.02 if i % 2 == 0 else 0.42))
		"TVs":
			g.box(0, 0.27, 0, 1.50, 0.38, 0.42, wood)
			g.box(-0.37, 0.27, 0.215, 0.70, 0.30, 0.012, wood.lightened(0.10))
			g.box(0.37, 0.27, 0.215, 0.70, 0.30, 0.012, wood.lightened(0.10))
			g.legs(0.68, 0.16, 0.09, 0.05, wood.darkened(0.3))
			g.box(0, 0.48, -0.04, 0.42, 0.03, 0.22, dark)
			g.box(0, 0.88, -0.05, 1.28, 0.74, 0.045, dark)
			g.box(0, 0.885, -0.026, 1.23, 0.69, 0.006, Color(0.025, 0.03, 0.04))
		"FloorLamps":
			g.cylinder(0, 0.0, 0, 0.15, 0.03, 14, dark)
			g.cylinder(0, 0.03, 0, 0.014, 1.32, 8, Color(0.52, 0.42, 0.24))
		"LampShades":
			g.cylinder(0, 1.32, 0, 0.20, 0.27, 16, Color(0.96, 0.90, 0.78), 0.14)
		"Bookshelves", "UtilityShelves":
			var bw := 0.95 if part == "Bookshelves" else 1.10
			var bd := 0.32 if part == "Bookshelves" else 0.42
			var col := wood if part == "Bookshelves" else Color(0.55, 0.57, 0.60)
			for s in [-1.0, 1.0]:
				g.box(s * (bw * 0.5 - 0.015), 0.95, 0, 0.03, 1.90, bd, col)
			g.box(0, 0.95, -bd * 0.5 + 0.01, bw, 1.90, 0.02, col.darkened(0.25))
			var spines := [Color(0.60, 0.22, 0.18), Color(0.22, 0.34, 0.48), Color(0.78, 0.70, 0.52), Color(0.26, 0.40, 0.30), Color(0.40, 0.30, 0.42), Color(0.86, 0.84, 0.78)]
			for sh in range(6):
				var sy := 0.05 + 0.37 * float(sh)
				g.box(0, sy, 0, bw - 0.04, 0.03, bd, col)
				if sh == 5:
					continue
				if part == "Bookshelves":
					for k in range(11):
						if (k * 5 + sh * 3) % 7 == 0:
							continue
						var bh := 0.20 + 0.02 * float((k * 3 + sh) % 5)
						g.box(-0.40 + 0.08 * float(k), sy + 0.015 + bh * 0.5, 0.0, 0.062, bh, 0.20, spines[(k + sh * 2) % spines.size()])
				else:
					for k in range(3):
						if (k + sh) % 4 != 3:
							g.box(-0.34 + 0.34 * float(k), sy + 0.12, 0.0, 0.26, 0.21, 0.32, spines[(k + sh) % spines.size()].lightened(0.25))
		"ConsoleTables":
			g.box(0, 0.76, 0, 1.00, 0.04, 0.34, wood)
			g.box(0, 0.68, 0, 0.92, 0.12, 0.28, wood.darkened(0.12))
			g.legs(0.46, 0.13, 0.74, 0.04, wood.darkened(0.2))
			g.cylinder(0.28, 0.78, 0, 0.07, 0.20, 10, Color(0.38, 0.52, 0.56), 0.045)
		"DiningTables":
			g.box(0, 0.735, 0, 1.50, 0.045, 0.86, white)
			g.box(0, 0.67, 0, 1.36, 0.09, 0.72, white.darkened(0.15))
			g.legs(0.66, 0.35, 0.71, 0.07, white.darkened(0.1))
			g.cylinder(0, 0.757, 0, 0.12, 0.07, 12, Color(0.92, 0.93, 0.95), 0.15)
		"CafeTables":
			g.cylinder(0, 0.72, 0, 0.35, 0.035, 20, white)
			g.cylinder(0, 0.03, 0, 0.035, 0.69, 10, dark)
			g.cylinder(0, 0.0, 0, 0.21, 0.03, 16, dark)
			g.cylinder(0.08, 0.755, 0.05, 0.04, 0.09, 10, Color(0.86, 0.88, 0.86))
		"ClassroomTables":
			g.box(0, 0.72, 0, 1.50, 0.035, 0.70, Color(0.80, 0.70, 0.54))
			g.legs(0.70, 0.30, 0.71, 0.035, dark)
			g.box(-0.36, 0.745, 0.06, 0.28, 0.012, 0.21, Color(0.94, 0.94, 0.92))
			g.box(0.36, 0.745, 0.06, 0.28, 0.012, 0.21, Color(0.82, 0.26, 0.20))
		"Chairs":
			g.box(0, 0.45, 0.01, 0.43, 0.04, 0.43, white)
			g.legs(0.18, 0.18, 0.44, 0.035, white.darkened(0.1))
			for s in [-1.0, 1.0]:
				g.box(s * 0.18, 0.70, -0.20, 0.035, 0.52, 0.035, white.darkened(0.1))
			for y in [0.64, 0.78, 0.92]:
				g.box(0, y, -0.20, 0.34, 0.07, 0.02, white)
		"Stools":
			g.box(0, 0.66, 0, 0.36, 0.05, 0.36, white)
			g.legs(0.15, 0.15, 0.64, 0.035, white.darkened(0.15))
			g.box(0, 0.24, 0.15, 0.30, 0.03, 0.03, dark)
			g.box(0, 0.24, -0.15, 0.30, 0.03, 0.03, dark)
		"KitchenCounters", "KitchenSinks":
			var cw := 0.60 if part == "KitchenCounters" else 0.90
			g.box(0, 0.05, -0.03, cw, 0.10, 0.52, dark)
			g.box(0, 0.48, -0.01, cw, 0.76, 0.56, white)
			g.box(0, 0.88, 0, cw, 0.04, 0.62, granite)
			g.box(0, 0.95, -0.30, cw, 0.10, 0.02, granite.lightened(0.1))
			if part == "KitchenCounters":
				g.box(0, 0.77, 0.275, cw - 0.04, 0.14, 0.014, white.darkened(0.07))
				g.box(0, 0.40, 0.275, cw - 0.04, 0.54, 0.014, white.darkened(0.07))
				g.box(0, 0.77, 0.29, 0.12, 0.014, 0.02, steel)
				g.box(0.20, 0.60, 0.29, 0.014, 0.12, 0.02, steel)
			else:
				for s in [-1.0, 1.0]:
					g.box(s * 0.215, 0.47, 0.275, 0.41, 0.70, 0.014, white.darkened(0.07))
					g.box(s * 0.05, 0.66, 0.29, 0.014, 0.12, 0.02, steel)
		"SinkFixtures":
			g.box(0, 0.902, 0.02, 0.62, 0.006, 0.42, steel)
			g.box(0, 0.906, 0.02, 0.56, 0.004, 0.36, steel.darkened(0.55))
			g.cylinder(0, 0.90, -0.23, 0.016, 0.26, 8, steel)
			g.box(0, 1.155, -0.15, 0.024, 0.024, 0.18, steel)
		"UpperCabinets":
			g.box(0, 1.80, 0, 0.60, 0.72, 0.32, white)
			for s in [-1.0, 1.0]:
				g.box(s * 0.145, 1.80, 0.163, 0.275, 0.68, 0.012, white.darkened(0.07))
				g.box(s * 0.03, 1.54, 0.176, 0.012, 0.10, 0.018, steel)
		"KitchenIslands":
			g.box(0, 0.05, 0, 1.42, 0.10, 0.56, dark)
			g.box(0, 0.48, 0, 1.48, 0.76, 0.60, white)
			g.box(0, 0.89, 0, 1.60, 0.05, 0.80, Color(0.62, 0.43, 0.27))
			for k in range(3):
				g.box(-0.49 + 0.49 * float(k), 0.48, -0.305, 0.45, 0.68, 0.014, white.darkened(0.07))
			g.cylinder(0.35, 0.915, 0, 0.11, 0.07, 12, Color(0.80, 0.40, 0.18), 0.14)
		"Fridges":
			g.box(0, 0.88, -0.03, 0.84, 1.76, 0.66, steel.darkened(0.12))
			g.box(-0.21, 1.21, 0.325, 0.41, 1.06, 0.05, steel)
			g.box(0.21, 1.21, 0.325, 0.41, 1.06, 0.05, steel)
			g.box(0, 0.36, 0.325, 0.83, 0.60, 0.05, steel)
			g.box(-0.04, 1.18, 0.36, 0.022, 0.60, 0.02, steel.lightened(0.4))
			g.box(0.04, 1.18, 0.36, 0.022, 0.60, 0.02, steel.lightened(0.4))
			g.box(0, 0.60, 0.36, 0.55, 0.022, 0.02, steel.lightened(0.4))
		"Stoves":
			g.box(0, 0.45, -0.01, 0.75, 0.90, 0.60, steel)
			g.box(0, 0.905, -0.01, 0.75, 0.012, 0.60, dark)
			for s in [-1.0, 1.0]:
				for z in [-0.16, 0.14]:
					g.cylinder(s * 0.18, 0.911, z, 0.095, 0.006, 14, Color(0.30, 0.12, 0.10))
			g.box(0, 1.00, -0.29, 0.75, 0.20, 0.05, steel.darkened(0.25))
			g.box(0, 1.01, -0.262, 0.20, 0.07, 0.006, Color(0.10, 0.36, 0.30))
			g.box(0, 0.48, 0.297, 0.60, 0.34, 0.012, dark)
			g.box(0, 0.74, 0.315, 0.62, 0.025, 0.025, steel.lightened(0.4))
			for k in range(4):
				g.box(-0.27 + 0.18 * float(k), 0.83, 0.30, 0.045, 0.045, 0.03, dark)
		"Beds":
			g.box(0, 0.22, 0.03, 1.56, 0.20, 2.02, white)
			g.box(0, 0.58, -1.02, 1.58, 1.10, 0.06, white)
			g.box(0, 0.80, -0.985, 1.34, 0.46, 0.02, white.darkened(0.12))
			g.box(0, 0.32, 1.02, 1.58, 0.44, 0.05, white)
			g.legs(0.74, 0.98, 0.13, 0.07, white.darkened(0.2))
		"Mattresses":
			g.box(0, 0.43, 0.01, 1.50, 0.24, 1.94, Color(0.95, 0.94, 0.91))
			for s in [-1.0, 1.0]:
				g.box(s * 0.36, 0.61, -0.72, 0.62, 0.13, 0.38, Color(0.98, 0.98, 0.96))
		"Blankets":
			g.box(0, 0.46, 0.32, 1.54, 0.22, 1.33, white)
			g.box(0, 0.475, -0.24, 1.545, 0.21, 0.24, white.darkened(0.25))
		"Nightstands":
			g.box(0, 0.30, 0, 0.44, 0.46, 0.38, white)
			g.box(0, 0.54, 0, 0.44, 0.025, 0.40, white.darkened(0.1))
			for y in [0.19, 0.41]:
				g.box(0, y, 0.193, 0.38, 0.19, 0.01, white.darkened(0.1))
				g.box(0, y, 0.198, 0.09, 0.015, 0.004, steel)
			g.legs(0.19, 0.16, 0.08, 0.04, white.darkened(0.2))
			g.box(0.08, 0.565, 0.02, 0.15, 0.03, 0.21, Color(0.36, 0.42, 0.62))
		"Dressers":
			g.box(0, 0.44, -0.01, 1.18, 0.76, 0.44, white)
			g.box(0, 0.835, 0, 1.20, 0.03, 0.48, white.darkened(0.1))
			for row in range(3):
				for s in [-1.0, 1.0]:
					var dy := 0.19 + 0.245 * float(row)
					g.box(s * 0.29, dy, 0.214, 0.55, 0.22, 0.014, white.darkened(0.08))
					g.box(s * 0.29, dy, 0.228, 0.14, 0.018, 0.014, steel.darkened(0.2))
			g.legs(0.54, 0.18, 0.07, 0.05, white.darkened(0.25))
			g.box(-0.32, 0.96, -0.12, 0.18, 0.22, 0.02, Color(0.72, 0.66, 0.52))
		"Desks", "VintageDesks":
			var vintage := part == "VintageDesks"
			var dw := 1.55 if vintage else 1.25
			var dd := 0.80 if vintage else 0.62
			var dc := Color(0.36, 0.20, 0.11) if vintage else Color(0.62, 0.45, 0.29)
			g.box(0, 0.74, 0, dw, 0.04, dd, dc)
			for s in [-1.0, 1.0]:
				g.box(s * (dw * 0.5 - 0.21), 0.37, 0, 0.38, 0.70, dd - 0.10, dc.darkened(0.08))
				for k in range(3):
					g.box(s * (dw * 0.5 - 0.21), 0.15 + 0.22 * float(k), dd * 0.5 - 0.045, 0.32, 0.19, 0.012, dc.lightened(0.07))
			if vintage:
				g.box(0, 0.762, 0.05, 0.62, 0.006, 0.42, Color(0.14, 0.30, 0.20))
				g.box(-0.48, 0.82, -0.18, 0.24, 0.12, 0.18, dark)
				g.cylinder(0.48, 0.76, -0.16, 0.055, 0.11, 12, Color(0.80, 0.60, 0.20), 0.02)
			else:
				g.box(0, 0.98, -0.16, 0.56, 0.34, 0.025, dark)
				g.box(0, 0.78, -0.17, 0.05, 0.10, 0.05, dark)
				g.box(0, 0.768, 0.08, 0.42, 0.016, 0.14, Color(0.80, 0.80, 0.82))
		"Bathtubs":
			g.box(0, 0.27, 0, 1.55, 0.54, 0.76, porcelain)
			g.box(0, 0.543, 0, 1.36, 0.006, 0.58, Color(0.72, 0.80, 0.84))
			g.box(0, 0.548, 0, 1.24, 0.004, 0.46, Color(0.56, 0.68, 0.74))
			g.box(-0.70, 0.62, 0, 0.05, 0.16, 0.05, steel)
			g.box(-0.63, 0.69, 0, 0.16, 0.03, 0.04, steel)
			g.box(-0.755, 1.20, 0, 0.02, 1.30, 0.02, steel)
			g.box(-0.69, 1.86, 0, 0.14, 0.03, 0.12, steel)
		"Vanities":
			g.box(0, 0.42, -0.01, 0.76, 0.78, 0.44, white)
			for s in [-1.0, 1.0]:
				g.box(s * 0.185, 0.42, 0.217, 0.35, 0.68, 0.012, white.darkened(0.08))
		"VanityTops":
			g.box(0, 0.83, 0, 0.80, 0.04, 0.50, porcelain)
			g.box(0, 0.853, 0.03, 0.44, 0.006, 0.30, Color(0.66, 0.72, 0.76))
			g.box(0, 0.93, -0.18, 0.03, 0.16, 0.03, steel)
			g.box(0, 1.00, -0.12, 0.03, 0.025, 0.14, steel)
			g.box(0, 1.55, -0.235, 0.66, 0.86, 0.022, wood)
			g.box(0, 1.55, -0.222, 0.58, 0.78, 0.008, Color(0.78, 0.86, 0.90))
		"Toilets":
			g.box(0, 0.19, 0.04, 0.24, 0.38, 0.42, porcelain)
			g.box(0, 0.40, 0.08, 0.38, 0.07, 0.48, porcelain)
			g.box(0, 0.62, -0.25, 0.40, 0.38, 0.17, porcelain)
			g.box(0, 0.825, -0.25, 0.42, 0.03, 0.18, porcelain.darkened(0.05))
			g.box(-0.13, 0.74, -0.155, 0.07, 0.02, 0.02, steel)
		"WasherDryers":
			for s in [-1.0, 1.0]:
				g.box(s * 0.34, 0.45, -0.01, 0.66, 0.90, 0.66, porcelain)
				g.box(s * 0.34, 0.82, 0.323, 0.62, 0.11, 0.012, Color(0.78, 0.80, 0.82))
				g.box(s * 0.34, 0.42, 0.323, 0.44, 0.44, 0.014, steel)
				g.box(s * 0.34, 0.42, 0.333, 0.32, 0.32, 0.012, dark)
		"ExhibitCases":
			g.box(0, 0.42, 0, 1.50, 0.84, 0.70, Color(0.34, 0.20, 0.11))
			g.box(0, 0.85, 0, 1.44, 0.02, 0.64, Color(0.48, 0.08, 0.08))
			for s in [-1.0, 1.0]:
				for z in [-1.0, 1.0]:
					g.box(s * 0.735, 1.10, z * 0.335, 0.025, 0.50, 0.025, Color(0.80, 0.62, 0.24))
			g.box(0, 1.36, 0, 1.50, 0.025, 0.70, Color(0.80, 0.62, 0.24))
			# Leather helmet, brass nozzle and a speaking trumpet on red velvet
			g.cylinder(-0.44, 0.86, 0, 0.19, 0.03, 14, dark)
			g.cylinder(-0.44, 0.89, 0, 0.13, 0.15, 14, Color(0.16, 0.12, 0.10), 0.07)
			g.cylinder(0.05, 0.86, 0, 0.07, 0.34, 12, Color(0.84, 0.64, 0.22), 0.03)
			g.cylinder(0.48, 0.86, 0, 0.10, 0.28, 12, Color(0.84, 0.64, 0.22), 0.025)
		"HoseRacks":
			var oak := Color(0.46, 0.30, 0.17)
			for s in [-1.0, 1.0]:
				g.box(s * 0.90, 1.05, 0, 0.09, 2.10, 0.09, oak)
				g.box(s * 0.90, 0.04, 0, 0.09, 0.08, 0.58, oak)
			for y in [1.98, 1.10]:
				g.box(0, y, 0, 1.80, 0.08, 0.08, oak)
			for k in range(7):
				var hx := -0.72 + 0.24 * float(k)
				var hc := Color(0.86, 0.82, 0.70) if k % 3 != 1 else Color(0.70, 0.24, 0.18)
				g.box(hx, 1.16, 0.06, 0.10, 1.66, 0.025, hc)
				g.box(hx, 1.16, -0.06, 0.10, 1.66, 0.025, hc.darkened(0.12))
				g.box(hx, 2.01, 0, 0.10, 0.025, 0.145, hc)
				g.cylinder(hx, 0.28, 0.06, 0.045, 0.10, 8, Color(0.82, 0.62, 0.22))
		_:
			return null
	return g.commit(_material(part))


class Geo:
	extends RefCounted
	## Accumulates flat-shaded boxes and low-poly cylinders into one vertex-coloured surface.
	var _v: PackedVector3Array = PackedVector3Array()
	var _n: PackedVector3Array = PackedVector3Array()
	var _c: PackedColorArray = PackedColorArray()
	var _i: PackedInt32Array = PackedInt32Array()

	func _quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3, n: Vector3, col: Color) -> void:
		# Corners in clockwise order seen from outside (Godot front face)
		var k := _v.size()
		_v.append_array([a, b, c, d])
		_n.append_array([n, n, n, n])
		_c.append_array([col, col, col, col])
		_i.append_array([k, k + 1, k + 2, k, k + 2, k + 3])

	func box(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, col: Color) -> void:
		var o := Vector3(cx, cy, cz)
		var h := Vector3(sx, sy, sz) * 0.5
		for axis in range(3):
			for s in [-1.0, 1.0]:
				var n := Vector3.ZERO
				n[axis] = s
				var u := Vector3.ZERO
				u[(axis + 1) % 3] = 1.0
				var w := n.cross(u)
				var mid := o + n * h
				var du := u * h
				var dw := w * h
				_quad(mid - du - dw, mid - du + dw, mid + du + dw, mid + du - dw, n, col)

	func legs(hx: float, hz: float, height: float, size: float, col: Color) -> void:
		for sx in [-1.0, 1.0]:
			for sz in [-1.0, 1.0]:
				box(sx * hx, height * 0.5, sz * hz, size, height, size, col)

	func cylinder(cx: float, y0: float, cz: float, r0: float, height: float, sides: int, col: Color, r1: float = -1.0) -> void:
		var top := r0 if r1 < 0.0 else r1
		var base := Vector3(cx, y0, cz)
		var up := Vector3(0.0, height, 0.0)
		for k in range(sides):
			var a0 := TAU * float(k) / float(sides)
			var a1 := TAU * float(k + 1) / float(sides)
			var d0 := Vector3(cos(a0), 0.0, sin(a0))
			var d1 := Vector3(cos(a1), 0.0, sin(a1))
			var n := (d0 + d1).normalized()
			_quad(base + d0 * r0, base + d0 * top + up, base + d1 * top + up, base + d1 * r0, n, col)
			for cap in [[base + up, top, Vector3.UP], [base, r0, Vector3.DOWN]]:
				var i := _v.size()
				var p: Vector3 = cap[0]
				var e0 := p + d0 * float(cap[1])
				var e1 := p + d1 * float(cap[1])
				_v.append_array([p, e0, e1])
				_n.append_array([cap[2], cap[2], cap[2]])
				_c.append_array([col, col, col])
				_i.append_array([i, i + 1, i + 2] if cap[2] == Vector3.UP else [i, i + 2, i + 1])

	func commit(mat: Material) -> ArrayMesh:
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = _v
		arr[Mesh.ARRAY_NORMAL] = _n
		arr[Mesh.ARRAY_COLOR] = _c
		arr[Mesh.ARRAY_INDEX] = _i
		var m := ArrayMesh.new()
		m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		m.surface_set_material(0, mat)
		return m
