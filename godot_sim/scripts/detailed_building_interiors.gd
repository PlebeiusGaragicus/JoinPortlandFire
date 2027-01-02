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
##   - V12 lived-in layer: framed wall art, window curtains, counter appliances, glowing TVs and bedside lamps.
##     DECOR_PARTS lists the extra MultiMeshes (8 for the whole district, no lights, no shadows, no extra nodes).

const PLAN_RES_PATH := "res://data/interior_floorplans.json"
const PLAN_REPO_PATH := "../data/interior_floorplans.json"   # relative to the project folder
const FURNITURE_KIT_PATH := "res://assets_v4/v16_photoreal_furniture_kit.glb"

const CLAMP_FRACTION: float = 0.40
const CULL_DISTANCE: float = 38.0
const FADE_START: float = 30.0
const DECOR_CULL_DISTANCE: float = 38.0
const DECOR_FADE_START: float = 30.0
const EXTERIOR_STEP_CULL_DISTANCE: float = 85.0
const EXTERIOR_STEP_FADE_START: float = 72.0
const EXTERIOR_STEP_MIN_ELEV: float = 0.12
const EXTERIOR_STEP_MAX_RISER: float = 0.18
const EXTERIOR_STEP_TREAD: float = 0.34
const EXTERIOR_STOOP_DEPTH: float = 0.36
const CULL_HYSTERESIS: float = 4.0
const REFRESH_INTERVAL: float = 0.25
const REFRESH_MOVE_M: float = 2.5      # streaming is re-evaluated only after the camera moved this far; buildings load that much earlier
const RENDER_LAYER: int = 8            # visible to player/cab/chase cameras, skipped by the mirrors
const WALL_THICKNESS: float = 0.12
const BASEBOARD_HEIGHT: float = 0.14
const DOOR_HEAD_HEIGHT: float = 2.28
const MIN_INTERIOR_DOOR_W: float = 1.25
const FLOOR_LIFT: float = 0.004       # avoids coplanar faces with the rendered floor slab
const RAMP_LIFT: float = 0.05
const STAIR_FOOT_GAP: float = 0.12     # the unfurnished strip along the front wall adds to this
const MIN_STAIR_WIDTH: float = 1.25
const MIN_STAIR_RUN: float = 2.80
const MAX_STEP_HEIGHT: float = 0.20    # strictly <= 0.22m smooth climbable steps
const DOOR_SWING_CLEAR: float = 0.72
const FRONT_DOOR_HALF_WIDTH: float = 0.95   # 1.90m wide clear entry foyer (>= 1.8m)
const FRONT_DOOR_CLEAR_DEPTH: float = 1.90  # 1.90m deep clear entry foyer (>= 1.8m)
const LAMP_LIGHT_COUNT: int = 6
const LAMP_LIGHT_RADIUS: float = 32.0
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
	"rug": ["Rugs"], "rug_small": ["Rugs"], "runner": ["Rugs"], "tv_console": ["TVs", "TVScreens"],
	"floor_lamp": ["FloorLamps", "LampShades"], "bookshelf": ["Bookshelves"], "console_table": ["ConsoleTables"],
	"dining_table": ["DiningTables"], "cafe_table": ["CafeTables"], "chair": ["Chairs"], "stool": ["Stools"],
	"counter": ["KitchenCounters", "CoffeeMakers", "Microwaves", "KettleToasters"], "sink": ["KitchenSinks", "SinkFixtures"], "upper": ["UpperCabinets"], "island": ["KitchenIslands"],
	"fridge": ["Fridges"], "stove": ["Stoves", "StoveKettles"], "bed": ["Beds", "Mattresses", "Blankets"],
	"nightstand": ["Nightstands", "TableLamps", "LampShades"], "dresser": ["Dressers"], "desk": ["Desks"], "bathtub": ["Bathtubs"],
	"vanity": ["Vanities", "VanityTops"], "toilet": ["Toilets"], "washer_dryer": ["WasherDryers"],
	"utility_shelf": ["UtilityShelves"], "classroom_table": ["ClassroomTables"],
	"exhibit_case": ["ExhibitCases"], "vintage_desk": ["VintageDesks"], "hose_rack": ["HoseRacks"],
}

## Archetypes added by the V12 lived-in layer: one extra draw call each while a furnished building is near.
const DECOR_PARTS: Array[String] = ["WallArt", "Curtains", "CoffeeMakers", "Microwaves", "KettleToasters", "StoveKettles", "TVScreens", "TableLamps"]
## Listed in PARTS so that smashing the furniture also removes what stands on it, but _dress_piece() decides which
## pieces really get one.
const OPTIONAL_PARTS: Array[String] = ["CoffeeMakers", "Microwaves", "KettleToasters", "StoveKettles", "TVScreens", "TableLamps"]
const COUNTER_TOPS: Array[String] = ["CoffeeMakers", "Microwaves", "KettleToasters"]
## Hung on walls. Hidden while DestructibleStructureManager has replaced the walls they hang on.
const WALL_HUNG_PARTS: Array[String] = ["WallArt", "Curtains"]
const ART_ROOMS: Array[String] = ["living", "hall", "studio", "dining", "den", "bedroom", "shop"]
const ART_SIZES: Array[Vector2] = [Vector2(1.10, 0.66), Vector2(0.58, 0.80), Vector2(0.84, 0.58), Vector2(0.64, 0.64), Vector2(0.46, 0.62)]
const ART_DEPTH: float = 0.032
const ART_CENTER_Y: float = 1.60
const ART_TILES: int = 8
## Furniture tall enough to hide or touch a picture hung at ART_CENTER_Y.
const TALL_PIECES: Array[String] = ["bookshelf", "utility_shelf", "fridge", "tv_console", "floor_lamp", "stove", "vanity", "bathtub", "exhibit_case", "hose_rack", "sink", "counter"]
const WINDOW_WALL_INSET: float = 0.12   # glass plane to inner drywall, from build_v4_pbr_world.py
const CURTAIN_DEPTH: float = 0.10
const CURTAIN_HALF_SPAN: float = 1.26   # rod half-length in window half-widths
## World XZ of the few windows where a wall step or slab edge right beside the glass would cut through the curtain.
const CURTAIN_SKIP: Array[Vector2] = [Vector2(136.74, 81.24), Vector2(-51.67, 50.14), Vector2(-93.25, -71.29)]
const NIGHTSTAND_TOP: float = 0.5525
const BEDSIDE_OFFSET := Vector2(-0.09, -0.05)
const BEDSIDE_SHADE_SCALE: float = 0.62

const STRUCTURE_PARTS: Array[String] = ["DrywallWalls", "WoodTrim", "StairSteps", "ExteriorSteps"]

const TINTS: Dictionary = {
	"Sofas": [Color(0.40, 0.45, 0.50), Color(0.56, 0.50, 0.42), Color(0.30, 0.40, 0.36), Color(0.50, 0.32, 0.24), Color(0.62, 0.60, 0.56)],
	"Loveseats": [Color(0.56, 0.50, 0.42), Color(0.36, 0.42, 0.52), Color(0.46, 0.50, 0.38)],
	"Armchairs": [Color(0.62, 0.40, 0.24), Color(0.30, 0.42, 0.44), Color(0.60, 0.56, 0.48)],
	"Rugs": [Color(0.62, 0.30, 0.26), Color(0.32, 0.42, 0.54), Color(0.66, 0.58, 0.44), Color(0.36, 0.46, 0.38)],
	"Blankets": [Color(0.30, 0.40, 0.56), Color(0.52, 0.56, 0.46), Color(0.66, 0.42, 0.34), Color(0.74, 0.70, 0.62)],
	"KitchenCounters": [Color(0.94, 0.93, 0.89), Color(0.62, 0.43, 0.27), Color(0.50, 0.58, 0.54)],
	"DiningTables": [Color(0.66, 0.46, 0.28), Color(0.48, 0.31, 0.19), Color(0.74, 0.58, 0.40)],
	"WallArt": [Color(0.10, 0.10, 0.11), Color(0.50, 0.33, 0.19), Color(0.90, 0.89, 0.86), Color(0.72, 0.56, 0.28), Color(0.28, 0.17, 0.10)],
	"Curtains": [Color(0.86, 0.82, 0.74), Color(0.42, 0.50, 0.56), Color(0.50, 0.56, 0.44), Color(0.68, 0.44, 0.34), Color(0.74, 0.74, 0.76)],
	"CoffeeMakers": [Color(1.0, 1.0, 1.0), Color(0.90, 0.42, 0.36), Color(0.72, 0.80, 0.84)],
	"KettleToasters": [Color(1.0, 1.0, 1.0), Color(0.66, 0.82, 0.80), Color(0.94, 0.56, 0.44)],
	"StoveKettles": [Color(0.92, 0.93, 0.95), Color(0.78, 0.22, 0.18), Color(0.30, 0.46, 0.52), Color(0.90, 0.72, 0.30)],
	"TableLamps": [Color(0.90, 0.88, 0.82), Color(0.34, 0.50, 0.54), Color(0.66, 0.40, 0.28), Color(0.44, 0.52, 0.42)],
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
	var walk: Rect2 = Rect2()
	var seed_id: int = 0
	var stories: int = 1
	var rooms: PackedStringArray = PackedStringArray()
	var buffers: Dictionary = {}                      # archetype -> PackedFloat32Array
	var solids: Array[Dictionary] = []                # {"xf": Transform3D, "size": Vector3, "layer": int}
	var lamps: PackedVector3Array = PackedVector3Array()
	var aabb: AABB = AABB()
	var footprints: Array[Dictionary] = []            # {"part": String, "rect": Rect2}
	var dropped: PackedStringArray = PackedStringArray()
	var doors_local: Array[Vector2] = []              # real visible doors in building local XZ
	var foyer_zones: Array[Rect2] = []                # >= 1.8m x 1.8m clear entry foyer rects
	var stairs_info: Array[Dictionary] = []           # per-flight geometry for verification & mesh cutting
	var body: Node3D = null
	var size: Vector2 = Vector2.ZERO                  # OBB lu x lv
	var floor_ys: PackedFloat32Array = PackedFloat32Array()
	var has_partitions: bool = false
	var exterior_steps_count: int = 0                 # Wave P1-C: visible exterior architectural entry steps


var interiors: Array[Interior] = []
var stats: Dictionary = {}

var _wd: WorldData = null
var _wx: WeatherLightingController = null
var _collision_streamer: Node = null
var _mmis: Dictionary = {}                 # archetype -> MultiMeshInstance3D
var _active: Dictionary = {}               # index -> true (buildings within CULL_DISTANCE = 38 m)
var _decor_active: Dictionary = {}         # index -> true (buildings within DECOR_CULL_DISTANCE = 38 m)
var _exterior_active: Dictionary = {}      # index -> true (buildings within EXTERIOR_STEP_CULL_DISTANCE = 85 m)
var _shade_mat: StandardMaterial3D = null
var _tv_mat: ShaderMaterial = null
var _glb_kit: Dictionary = {}              # archetype String -> Mesh (sculpted V16 PBR kit)
var _glb_mat_main: StandardMaterial3D = null
var _glb_mat_decor: StandardMaterial3D = null
var _lamp_lights: Array[OmniLight3D] = []
var _stairwell_cuts: Array[Dictionary] = [] # {"frame": Transform3D, "well": Rect2, "floor_y": float}
var _tick: float = 0.0
var _last_night: float = -1.0
var _refresh_cam: Vector3 = Vector3.INF    # camera position of the last streaming pass


# ------------------------------------------------------------------------------ setup

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary) -> void:
	name = "DetailedBuildingInteriors"
	_wd = wd
	_wx = wx
	_collision_streamer = _find_collision_streamer()
	interiors.clear()
	_stairwell_cuts.clear()
	_active.clear()
	_decor_active.clear()
	_exterior_active.clear()
	_refresh_cam = Vector3.INF
	var plan := _load_plan()
	var templates: Dictionary = plan.get("templates", {})

	const V16_HERO_SKIP_BIDS := {
		"1S1E01DA-8500-B1": "res://assets_v4/v16_hero_chase_bank.glb",
		"1S1E01AD-22500-B1": "res://assets_v4/v16_hero_jiffy_lube.glb",
		"1S1E01DA-8600-B1": "res://assets_v4/v16_hero_hawthorne_theatre.glb",
		"1S1E01DA-12300-B1": "res://assets_v4/v16_hero_bagdad_theater.glb",
		"1S1E01AD-23600-B2": "res://assets_v4/v16_hero_powells_block.glb",
		"1S1E01AD-23600-B1": "res://assets_v4/v16_hero_powells_block.glb",
		"1S1E01AD-23600-B3": "res://assets_v4/v16_hero_powells_block.glb",
		"1S1E01AD-23600-B4": "res://assets_v4/v16_hero_powells_block.glb",
		"1S1E01AD-23600-B5": "res://assets_v4/v16_hero_powells_block.glb",
		"1S1E01DA-12200-B1": "res://assets_v4/v16_hero_nicks_rudys.glb",
		"1S1E01AC-2800-B1": "res://assets_v4/v16_hero_game_exchange.glb",
		"1S1E01DD-13000-B1": "res://assets_v4/v16_hero_toms_bar.glb",
		"1S1E01AD-4500-B1": "res://assets_v4/v16_hero_belmont_library.glb",
		# Wave 3C Belmont, Stark, Burnside & Gas Station Hero Landmarks
		"1S1E01AA-6700-B1": "res://assets_v4/v16_hero_gas_arco_belmont.glb",
		"1S1E01AA-12900-B2": "res://assets_v4/v16_hero_gas_shell_stark.glb",
		"1S1E01AA-12900-B1": "res://assets_v4/v16_hero_gas_shell_stark.glb",
		"1S1E12AA-17600-B1": "res://assets_v4/v16_hero_gas_76_division.glb",
		"1S1E12AA-17600-B2": "res://assets_v4/v16_hero_gas_76_division.glb",
		"1S2E06BB-9702-B3": "res://assets_v4/v16_hero_horse_brass.glb",
		"1S1E01AB-20000-B2": "res://assets_v4/v16_hero_avalon_theatre.glb",
		"1S2E06BB-13400-B1": "res://assets_v4/v16_hero_movie_madness.glb",
		"1S1E01AB-23100-B3": "res://assets_v4/v16_hero_hmart_belmont.glb",
		"1S2E06BB-2000-B1": "res://assets_v4/v16_hero_belmont_station.glb",
		"1N1E36CC-5300-B1": "res://assets_v4/v16_hero_goodfoot_babydoll.glb",
		"1N1E36CC-5400-B1": "res://assets_v4/v16_hero_goodfoot_babydoll.glb",
		"1N1E36CB-4700-B1": "res://assets_v4/v16_hero_laurelhurst_theater.glb",
		"1N1E36CD-20200-B1": "res://assets_v4/v16_hero_music_millennium.glb",
	}

	# Collect geometric cut rects of all V16 hero landmarks that actually exist on disk so NO residential
	# walk-in interior (beds, sofas, etc.) can EVER spawn inside Jiffy Lube, Chase, schools, or any hero!
	var hero_cut_rects: Array[Rect2] = []
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var glb_p := String(spec.get("glb", ""))
		if glb_p.is_empty() or not ResourceLoader.exists(glb_p):
			continue
		if spec.has("shell_cuts"):
			for c: Rect2 in spec["shell_cuts"]:
				hero_cut_rects.append(c.grow(1.5))
		elif spec.has("shell_cut"):
			hero_cut_rects.append((spec["shell_cut"] as Rect2).grow(1.5))

	for w in instances_dict.get("walkin_colliders", []):
		if typeof(w) != TYPE_ARRAY or (w as Array).size() < 8:
			continue
		var wpt := Vector2(float(w[0]), float(w[1]))
		var inside_hero := false
		for hr: Rect2 in hero_cut_rects:
			if hr.has_point(wpt):
				inside_hero = true
				break
		if inside_hero:
			continue
		var rec := _record_for_walkin(w, plan.get("buildings", []))
		var bid := String(rec.get("id", ""))
		if V16_HERO_SKIP_BIDS.has(bid) and ResourceLoader.exists(String(V16_HERO_SKIP_BIDS[bid])):
			continue
		_add_interior(rec, templates, w)
	for s in plan.get("shells", []):
		if typeof(s) == TYPE_DICTIONARY:
			_add_interior(s, templates)

	var host := get_parent()
	if host != null:
		_hang_curtains(host.get_node_or_null("Portland_FMA9_V5_World"))
	_load_furniture_kit()
	_build_multimeshes()
	_build_lamp_lights()

	# Automatically cut real open stairwell holes out of loaded buildings_inner_v4.glb upper floor slabs!
	var cut_res := {"stairwells_cut": 0, "triangles_cut": 0}
	var parent := get_parent()
	if parent != null:
		var world_root := parent.get_node_or_null("Portland_FMA9_V5_World")
		if world_root != null:
			cut_res = cut_stairwell_openings(world_root)

	_collect_stats()
	stats["stairwells_cut"] = cut_res["stairwells_cut"]
	stats["stairwell_triangles_cut"] = cut_res["triangles_cut"]
	stats["glb_archetypes"] = _glb_kit.size()
	var origin := Vector3(0.0, wd.st9_z0 if wd != null else 48.6, 0.0)
	_refresh(_camera_position(origin))
	_update_night(true)
	print("  DetailedBuildingInteriors: %d buildings, %d rooms, %d stairs (%d mesh stairwells cut, %d landing colliders), %d elevated walk-in exterior staircases (%d steps), %d furniture pieces, %d wall panels in %d MultiMeshes (%d V16 GLB archetypes)" % [
		stats["buildings"], stats["rooms"], stats["stairs"], stats["stairwells_cut"], stats["stair_landing_colliders"],
		stats["exterior_entry_stairs"], stats["exterior_entry_steps"], stats["furniture"], stats["wall_panels"], _mmis.size(), _glb_kit.size()
	])


func _find_collision_streamer() -> Node:
	var p := get_parent()
	if p == null:
		return null
	for c in p.get_children():
		if c.has_method("get_walkin_entry_spec"):
			return c
	return null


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
	## The planned record for this collider, or a clean fallback record matching build_v4_pbr_world doors.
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
	var wu := maxf(hu, lu * 0.48 - 0.14)
	var wv := maxf(hv, lv * 0.48 - 0.14)
	# Match build_v4_pbr_world.py exact front door placement (first bay wi == 0 along longest edge +Z)
	var n_w := clampi(int(lu / 4.2), 1, 4)
	var tc := 0.5 / float(n_w)
	var real_dx := -lu * 0.5 + lu * tc
	return {
		"id": "", "address": "", "stories": stories, "gx": gx, "gz": gz, "lu": lu, "lv": lv, "yaw": float(w[4]),
		"template": "portland_foursquare_2story" if stories >= 2 else "craftsman_bungalow_1story",
		"fit_rect": [-hu, -hv, hu, hv], "walk_rect": [-wu, -wv, wu, wv],
		"floor_y": _estimate_floors(float(w[5]), float(w[6]), stories), "y_eave": float(w[6]),
		"doors": [[0.0, lv * 0.5], [real_dx, lv * 0.5]],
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
	var walk: Rect2
	var floor_y: float
	var blocked: Array[Rect2] = []          # walls, door swings, stairs, foyers, existing furniture
	var clear_corridors: Array[Rect2] = []  # foyers: partition walls carve doorway openings
	var stair_corridors: Array[Rect2] = []  # stair shafts & landings: full floor-to-ceiling openings (NO header!)
	var occupied: Array[Dictionary] = []    # {"rect": Rect2, "id": String}
	var placed: Dictionary = {}             # id -> {"pos": Vector2, "yaw": float}
	var room_items: Array[Dictionary] = []  # pieces of the current room: {"key", "pos", "yaw", "rect"}
	var tall: Array[Rect2] = []             # TALL_PIECES footprints on this floor
	var panels: Array[Dictionary] = []      # {"rect": Rect2, "along_x": bool}: floor-to-ceiling wall panels
	var room_rects: Array[Dictionary] = []  # {"name": String, "rect": Rect2}
	var counters: int = 0                   # counters placed in the current room


func _real_doors_for_record(rec: Dictionary, lu: float, lv: float) -> Array[Vector2]:
	## Returns the real visible doors for this building (skipping legacy center placeholder doors[0] when doors[1] exists).
	var raw: Array = rec.get("doors", [])
	var out: Array[Vector2] = []
	if raw.size() >= 2:
		for i in range(1, raw.size()):
			out.append(Vector2(float(raw[i][0]), float(raw[i][1])))
	elif raw.size() == 1:
		out.append(Vector2(float(raw[0][0]), float(raw[0][1])))
	elif not str(rec.get("template", "")).ends_with("_shell") and not str(rec.get("template", "")).begins_with("historic_") and not str(rec.get("template", "")).begins_with("cesar_"):
		var n_w := clampi(int(lu / 4.2), 1, 4)
		var tc := 0.5 / float(n_w)
		out.append(Vector2(-lu * 0.5 + lu * tc, lv * 0.5))
	return out


func _add_interior(rec: Dictionary, templates: Dictionary, walkin_raw: Array = []) -> void:
	var lu := float(rec.get("lu", 0.0))
	var lv := float(rec.get("lv", 0.0))
	if lu < 2.0 or lv < 2.0:
		return
	var limit := Rect2(-lu * CLAMP_FRACTION, -lv * CLAMP_FRACTION, lu * CLAMP_FRACTION * 2.0, lv * CLAMP_FRACTION * 2.0)
	var fit := _rect_from(rec.get("fit_rect", [])).intersection(limit)
	if fit.size.x < 1.8 or fit.size.y < 1.8:
		fit = limit
	if fit.size.x < 1.6 or fit.size.y < 1.6:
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

	var floor_ys: Array = rec.get("floor_y", [])
	if floor_ys.is_empty():
		return

	var it := Interior.new()
	it.label = str(rec.get("address", ""))
	it.template = tname if templates.has(tname) else "built_in"
	it.fit = fit
	it.stories = floor_ys.size()
	it.seed_id = absi(int(float(rec["gx"]) * 37.0) + int(float(rec["gz"]) * 91.0))
	it.frame = Transform3D(Basis(Vector3.UP, float(rec["yaw"])), Vector3(float(rec["gx"]), 0.0, float(rec["gz"])))
	it.radius = 0.5 * Vector2(lu, lv).length()
	it.size = Vector2(lu, lv)
	for fy in floor_ys:
		it.floor_ys.append(float(fy))
	it.center = it.frame.origin + Vector3.UP * (float(floor_ys[0]) + 1.4)

	# Full interior walkable deck rect (flush to exterior walls with zero fall-through gap)
	var full_inner := Rect2(-lu * 0.5 + 0.14, -lv * 0.5 + 0.14, lu - 0.28, lv - 0.28)
	var walk := _rect_from(rec.get("walk_rect", rec.get("fit_rect", [])))
	if not walk.has_area():
		walk = full_inner
	else:
		walk = walk.merge(fit).intersection(full_inner)
	it.walk = walk

	var real_doors := _real_doors_for_record(rec, lu, lv)
	it.doors_local = real_doors
	for d in real_doors:
		it.foyer_zones.append(_front_door_clearance(d, lu, lv, fit))

	# Map template floor definitions by 1-based level so we handle EVERY story (1..N),
	# including multi-story buildings whose template only defines Floor 1!
	var tmpl_floors: Dictionary = {}
	for fl in tmpl.get("floors", []):
		tmpl_floors[int(fl.get("level", 1))] = fl

	var prev_stair: Dictionary = {}
	for level in range(1, floor_ys.size() + 1):
		var fl: Dictionary = tmpl_floors.get(level, {})
		var c := Ctx.new()
		c.interior = it
		c.fit = fit
		c.walk = walk
		c.floor_y = float(floor_ys[level - 1]) + FLOOR_LIFT
		var ceiling := float(rec.get("ceiling_y", float(rec.get("y_eave", c.floor_y + 2.8)) - 0.10))
		if level < floor_ys.size():
			ceiling = float(floor_ys[level])
		var height := clampf(ceiling - c.floor_y - 0.01, 2.2, 6.0)

		if level == 1:
			for o in rec.get("obstacles", []):
				c.blocked.append(_rect_from(o))
			for foy in it.foyer_zones:
				c.blocked.append(foy)
				c.clear_corridors.append(foy)
		elif not prev_stair.is_empty():
			var incoming_well: Rect2 = prev_stair["well"]
			var landing_clear: Rect2 = prev_stair["top_landing"]
			c.blocked.append(incoming_well.grow(0.10))
			c.blocked.append(landing_clear)
			c.stair_corridors.append(incoming_well.grow(0.06))
			c.stair_corridors.append(landing_clear)
			_build_upper_floor(c, walk, incoming_well, prev_stair, fl.get("walls", []))

		# Build stairs up to next story whenever this building has another story above!
		var next_stair: Dictionary = {}
		if level < floor_ys.size():
			var rise := float(floor_ys[level]) - c.floor_y
			if fl.has("stairs"):
				next_stair = _build_stairs(c, fl["stairs"], rise, level, it.foyer_zones)
			if next_stair.is_empty():
				next_stair = _build_auto_stairs(c, rise, level, it.foyer_zones, prev_stair)
			if not next_stair.is_empty():
				var sw: Rect2 = next_stair["well"]
				var bot_l: Rect2 = next_stair["bot_landing"]
				c.blocked.append(sw.grow(0.08))
				c.blocked.append(bot_l)
				c.stair_corridors.append(sw.grow(0.06))
				c.stair_corridors.append(bot_l)
				it.stairs_info.append(next_stair)

		if not fl.is_empty():
			for wl in fl.get("walls", []):
				if _meets_min_rect(wl, fit):
					_build_wall(c, wl, height)
			for rm in fl.get("rooms", []):
				if _meets_min_rect(rm, fit):
					_furnish_room(c, rm)
			_hang_wall_art(c)
		else:
			# Coherent clean empty floor plan for upper stories not in template (2-story & 3-story walk-ins!)
			_build_clean_empty_upper_plan(c, height, level)

		prev_stair = next_stair

	# Wave P1-C: Visible matching architectural exterior entry steps for every elevated walk-in building
	# (interior floor > 0.12m above exterior sidewalk/DEM, matched 1:1 to CollisionStreamer's threshold ramp!)
	if not walkin_raw.is_empty() and not it.floor_ys.is_empty():
		_build_exterior_entry_steps(it, walkin_raw, rec)

	it.has_partitions = it.buffers.has("DrywallWalls")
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
	## Strict >= 1.90m x 1.90m obstacle-free foyer zone directly inside every street/rear door!
	var d_pz := absf(lv * 0.5 - door.y)
	var d_mz := absf(-lv * 0.5 - door.y)
	var d_px := absf(lu * 0.5 - door.x)
	var d_mx := absf(-lu * 0.5 - door.x)
	var min_d := minf(minf(d_pz, d_mz), minf(d_px, d_mx))
	var hw := FRONT_DOOR_HALF_WIDTH
	var dep := FRONT_DOOR_CLEAR_DEPTH
	if min_d == d_pz or min_d == d_mz:
		var cx := clampf(door.x, fit.position.x + 0.55, fit.end.x - 0.55)
		var z0 := fit.end.y - dep if min_d == d_pz else fit.position.y
		return Rect2(cx - hw, z0, hw * 2.0, dep)
	var cz := clampf(door.y, fit.position.y + 0.55, fit.end.y - 0.55)
	var x0 := fit.end.x - dep if min_d == d_px else fit.position.x
	return Rect2(x0, cz - hw, dep, hw * 2.0)


func _build_wall(c: Ctx, wl: Dictionary, height: float) -> void:
	var a: Vector2
	var b: Vector2
	if wl.has("m"):
		a = Vector2(float(wl["m"][0]), float(wl["m"][1]))
		b = Vector2(float(wl["m"][2]), float(wl["m"][3]))
	else:
		a = c.fit.position + Vector2(float(wl["from"][0]), float(wl["from"][1])) * c.fit.size
		b = c.fit.position + Vector2(float(wl["to"][0]), float(wl["to"][1])) * c.fit.size
	# Ensure a -> b runs in positive coordinate order so _span_rect works consistently
	var along_x := absf(b.x - a.x) > absf(b.y - a.y)
	if (along_x and b.x < a.x) or (not along_x and b.y < a.y):
		var tmp := a
		a = b
		b = tmp
	var length := a.distance_to(b)
	if length < 0.3:
		return

	# Collect all door openings (enforcing >= 1.25m clear width!) plus automatic cutouts for foyers & full-height stair shafts!
	# Each entry: [start, end, full_height_bool]
	var raw_gaps: Array[Array] = []
	for d in wl.get("doors", []):
		var want_w := maxf(float(d["w"]), MIN_INTERIOR_DOOR_W)
		if want_w >= length - 0.14:
			raw_gaps.append([0.0, length, false])
			continue
		var mid := clampf(float(d["at"]) * length, want_w * 0.5 + 0.08, length - want_w * 0.5 - 0.08)
		raw_gaps.append([mid - want_w * 0.5, mid + want_w * 0.5, false])

	# Never allow a partition wall to block any entry foyer, stairwell shaft, or stair landing!
	var wall_rect := _span_rect(a, along_x, 0.0, length, WALL_THICKNESS * 0.5)
	for corr_pair in [[c.clear_corridors, false], [c.stair_corridors, true]]:
		var corr_list: Array = corr_pair[0]
		var full_h: bool = corr_pair[1]
		for corr in corr_list:
			if not wall_rect.intersects(corr):
				continue
			var inter := wall_rect.intersection(corr)
			var g0: float
			var g1: float
			if along_x:
				g0 = clampf(inter.position.x - a.x - 0.18, 0.0, length)
				g1 = clampf(inter.end.x - a.x + 0.18, 0.0, length)
			else:
				g0 = clampf(inter.position.y - a.y - 0.18, 0.0, length)
				g1 = clampf(inter.end.y - a.y + 0.18, 0.0, length)
			if g1 - g0 < MIN_INTERIOR_DOOR_W and length >= MIN_INTERIOR_DOOR_W:
				var gmid := clampf(0.5 * (g0 + g1), MIN_INTERIOR_DOOR_W * 0.5, length - MIN_INTERIOR_DOOR_W * 0.5)
				g0 = gmid - MIN_INTERIOR_DOOR_W * 0.5
				g1 = gmid + MIN_INTERIOR_DOOR_W * 0.5
			raw_gaps.append([g0, g1, full_h])

	# Sort & merge overlapping or closely spaced gaps so zero narrow floating stubs remain
	raw_gaps.sort_custom(func(p: Array, q: Array) -> bool: return float(p[0]) < float(q[0]))
	var gaps: Array[Array] = []
	for g in raw_gaps:
		if gaps.is_empty() or float(g[0]) > float(gaps[-1][1]) + 0.18:
			gaps.append([float(g[0]), float(g[1]), bool(g[2])])
		else:
			gaps[-1][1] = maxf(float(gaps[-1][1]), float(g[1]))
			gaps[-1][2] = bool(gaps[-1][2]) or bool(g[2])

	var cursor := 0.0
	for g in gaps:
		var gx0: float = g[0]
		var gx1: float = g[1]
		var no_header: bool = g[2]
		if gx0 - cursor >= 0.16:
			_wall_panel(c, a, along_x, cursor, gx0, 0.0, height)
		var is_full_open := no_header or (gx0 <= 0.05 and gx1 >= length - 0.05)
		if not is_full_open and height > DOOR_HEAD_HEIGHT + 0.05:
			_wall_panel(c, a, along_x, gx0, gx1, DOOR_HEAD_HEIGHT, height)
		if not is_full_open:
			_door_casing(c, a, along_x, Vector2(gx0, gx1))
		var swing := _span_rect(a, along_x, gx0, gx1, DOOR_SWING_CLEAR)
		c.blocked.append(swing)
		cursor = gx1
	if length - cursor >= 0.16:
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
		c.panels.append({"rect": r, "along_x": along_x})
		_emit_box(c, "WoodTrim", r.grow(0.015).intersection(c.fit), 0.0, BASEBOARD_HEIGHT, Color(0.93, 0.92, 0.88))


func _door_casing(c: Ctx, a: Vector2, along_x: bool, g: Vector2) -> void:
	var half := WALL_THICKNESS * 0.5 + 0.02
	var col := Color(0.93, 0.92, 0.88)
	for s in [g.x - 0.07, g.y]:
		_emit_box(c, "WoodTrim", _span_rect(a, along_x, s, s + 0.07, half).intersection(c.fit), 0.0, DOOR_HEAD_HEIGHT, col)
	_emit_box(c, "WoodTrim", _span_rect(a, along_x, g.x - 0.10, g.y + 0.10, half).intersection(c.fit),
		DOOR_HEAD_HEIGHT, DOOR_HEAD_HEIGHT + 0.11, col)


func _build_stairs(c: Ctx, st: Dictionary, rise: float, level: int, foyers: Array[Rect2]) -> Dictionary:
	## Straight flight along Z: bottom step near front (+Z), top landing towards back (-Z).
	## Guarantees open stairwell >= 1.25m x 2.80m, step rise <= 0.20m, smooth Jolt ramp & clear top landing!
	var hall := _resolve_rect({"rect": st["room"]}, c.fit)
	if rise < 1.8:
		c.interior.dropped.append("stairs")
		return {}
	var width := clampf(maxf(MIN_STAIR_WIDTH, float(st.get("width", MIN_STAIR_WIDTH))), MIN_STAIR_WIDTH, maxf(MIN_STAIR_WIDTH, hall.size.x - 0.10))
	var x1 := hall.end.x - WALL_THICKNESS * 0.5 - 0.02
	var x0 := x1 - width
	# Ensure top landing clears Level 2 hall wall (at ~0.36 * fit.size.y) by >= 0.80m AND slope stays <= 42 deg!
	var min_z_top := c.fit.position.y + 0.36 * c.fit.size.y + 0.80
	var max_z_bot := minf(c.walk.end.y - 0.62, hall.end.y + 0.65)
	var want_run := maxf(MIN_STAIR_RUN, rise * 1.18)
	var run_len := clampf(want_run, MIN_STAIR_RUN, maxf(MIN_STAIR_RUN, max_z_bot - min_z_top))
	var z_bot := minf(hall.end.y - STAIR_FOOT_GAP, max_z_bot)
	if z_bot - run_len < min_z_top:
		z_bot = minf(max_z_bot, min_z_top + run_len)
	var z_top := z_bot - run_len
	if z_top < c.walk.position.y + 0.78:
		z_top = c.walk.position.y + 0.78
		z_bot = minf(c.walk.end.y - 0.55, z_top + want_run)
		run_len = z_bot - z_top
	# Ensure gentle climbable slope <= 43 deg (strictly < 54 deg Jolt floor_max_angle)
	var min_slope_run := rise * 1.08
	if run_len < min_slope_run and (c.walk.end.y - c.walk.position.y) >= min_slope_run + 1.35:
		z_top = maxf(c.walk.position.y + 0.70, z_bot - min_slope_run)
		z_bot = minf(c.walk.end.y - 0.58, z_top + min_slope_run)
		run_len = z_bot - z_top
	if run_len < 2.2:
		return {}
	# Verify stairs don't block a front door foyer; if they do, fall back to auto-stair placement
	var well := Rect2(x0, z_top, width, run_len)
	for foy in foyers:
		if well.intersects(foy):
			return {}
	return _emit_stair_flight_z(c, x0, x1, z_top, z_bot, rise, level, true)


func _build_auto_stairs(c: Ctx, rise: float, level: int, foyers: Array[Rect2], prev_stair: Dictionary) -> Dictionary:
	## Places a coherent, wide (>= 1.25m x >= 2.80m), smoothly climbable (<= 43 deg) staircase for ANY
	## multi-story walk-in building (apartments, 2-story craftsmans, tall storefronts, carriage houses, 3-story!).
	if rise < 1.8:
		return {}
	var w_inner := c.walk.grow(-0.22)
	var avoid: Array[Rect2] = []
	avoid.append_array(foyers)
	if not prev_stair.is_empty():
		avoid.append((prev_stair["well"] as Rect2).grow(0.35))

	var target_run := maxf(MIN_STAIR_RUN, rise * 1.18)

	# Option A: Straight flight along Z (bottom near +Z, ascending toward -Z) when depth fits gentle slope + landings
	if w_inner.size.y >= maxf(4.40, rise * 1.08 + 1.35) and w_inner.size.x >= 2.40:
		var width := clampf(1.30, MIN_STAIR_WIDTH, minf(1.50, w_inner.size.x * 0.34))
		var run_len := clampf(target_run, MIN_STAIR_RUN, w_inner.size.y - 1.40)
		var z_bot := w_inner.end.y - 0.72
		var z_top := z_bot - run_len
		var candidates_x: Array[float] = [
			w_inner.end.x - width,
			w_inner.position.x,
			c.fit.position.x + c.fit.size.x * 0.52,
			c.fit.position.x + c.fit.size.x * 0.20,
		]
		for cx0 in candidates_x:
			var x0 := clampf(cx0, w_inner.position.x, w_inner.end.x - width)
			var well := Rect2(x0, z_top, width, run_len)
			var test := well.grow_individual(0.10, 0.70, 0.10, 0.65)
			var ok := true
			for av in avoid:
				if test.intersects(av):
					ok = false
					break
			if ok:
				var rail_left := (x0 - w_inner.position.x) > (w_inner.end.x - (x0 + width))
				return _emit_stair_flight_z(c, x0, x0 + width, z_top, z_bot, rise, level, rail_left)

	# Option B: Straight flight along X (bottom near +X, ascending toward -X) for shallow/wide 2-story buildings or tall ceilings!
	if w_inner.size.x >= maxf(4.10, rise * 1.08 + 1.25) and w_inner.size.y >= 2.20:
		var width := clampf(1.25, MIN_STAIR_WIDTH, minf(1.45, w_inner.size.y * 0.44))
		var run_len := clampf(target_run, MIN_STAIR_RUN, w_inner.size.x - 1.25)
		var x_bot := w_inner.end.x - 0.64
		var x_top := x_bot - run_len
		var candidates_z: Array[float] = [
			w_inner.position.y,
			w_inner.end.y - width,
		]
		for cz0 in candidates_z:
			var z0 := clampf(cz0, w_inner.position.y, w_inner.end.y - width)
			var well := Rect2(x_top, z0, run_len, width)
			var test := well.grow_individual(0.70, 0.10, 0.65, 0.10)
			var ok := true
			for av in avoid:
				if test.intersects(av):
					ok = false
					break
			if ok:
				var rail_south := (z0 - w_inner.position.y) < (w_inner.end.y - (z0 + width))
				return _emit_stair_flight_x(c, x_top, x_bot, z0, z0 + width, rise, level, rail_south)

	# Final fallback (guaranteed gentle climbable stair along the longer axis)
	if w_inner.size.x >= w_inner.size.y:
		var width := minf(MIN_STAIR_WIDTH, w_inner.size.y * 0.48)
		var run_len := clampf(target_run, minf(MIN_STAIR_RUN, w_inner.size.x - 1.05), maxf(2.6, w_inner.size.x - 1.05))
		var x_top := w_inner.position.x + 0.52
		return _emit_stair_flight_x(c, x_top, x_top + run_len, w_inner.position.y, w_inner.position.y + width, rise, level, true)
	var fw := minf(MIN_STAIR_WIDTH, w_inner.size.x * 0.48)
	var fr := clampf(target_run, minf(MIN_STAIR_RUN, w_inner.size.y - 1.05), maxf(2.6, w_inner.size.y - 1.05))
	var zt := w_inner.position.y + 0.52
	return _emit_stair_flight_z(c, w_inner.end.x - fw, w_inner.end.x, zt, zt + fr, rise, level, true)


func _emit_stair_flight_z(c: Ctx, x0: float, x1: float, z_top: float, z_bot: float, rise: float, level: int, rail_left: bool) -> Dictionary:
	var width := x1 - x0
	var run_len := z_bot - z_top
	var steps := maxi(12, ceili(rise / MAX_STEP_HEIGHT))
	var tread := run_len / float(steps)
	var step_h := rise / float(steps)
	var oak := Color(0.62, 0.43, 0.27)
	var white := Color(0.93, 0.92, 0.88)
	var rail_x := x0 if rail_left else (x1 - 0.04)
	for i in range(steps):
		var z1 := z_bot - float(i) * tread
		var y1 := rise * float(i + 1) / float(steps) - 0.012
		var y0 := maxf(0.0, y1 - 0.36)
		_emit_box(c, "StairSteps", Rect2(x0, z1 - tread, width, tread), y0, y1, oak if i % 2 == 0 else oak.darkened(0.06))
	for i in range(0, steps, 2):
		var pz := z_bot - (float(i) + 0.5) * tread
		var py := rise * float(i + 1) / float(steps)
		_emit_box(c, "WoodTrim", Rect2(rail_x, pz - 0.02, 0.04, 0.04), py, py + 0.88, white)
	# Continuous snag-free Layer-1 sloped ramp + top & bottom landing slab colliders!
	# Top crest overlaps 3cm past well_cut (z_top - 0.05) onto the flush top landing slab -> ZERO gap or lip!
	var upper_y := c.floor_y + rise + FLOOR_LIFT
	var y_bot := c.floor_y - 0.015
	var y_top := upper_y + 0.012
	var eff_rise := y_top - y_bot
	var z_crest := z_top - 0.08
	var z_foot_col := z_bot + 0.04
	var eff_run := z_foot_col - z_crest
	var angle := atan2(eff_rise, eff_run)
	var ramp_len := Vector2(eff_rise, eff_run).length()
	var ramp_thick := 0.18
	var mid := Vector3(0.5 * (x0 + x1), 0.5 * (y_bot + y_top), 0.5 * (z_crest + z_foot_col))
	var ramp_basis := Basis(Vector3.RIGHT, angle)
	var local := Transform3D(ramp_basis, mid - ramp_basis.y * (ramp_thick * 0.5))
	c.interior.solids.append({"xf": c.interior.frame * local, "size": Vector3(width + 0.04, ramp_thick, ramp_len + 0.04), "layer": 1})

	# Flush Layer-1 top landing slab bridging cleanly from ramp crest across upper-floor stairwell cutout
	var lx0 := maxf(c.walk.position.x, x0 - 0.05)
	var lx1 := minf(c.walk.end.x, x1 + 0.05)
	var top_l_z0 := maxf(c.walk.position.y, z_top - 0.90)
	var top_l_z1 := z_top - 0.04
	if lx1 - lx0 > 0.20 and top_l_z1 - top_l_z0 > 0.12:
		var top_slab_r := Rect2(lx0, top_l_z0, lx1 - lx0, top_l_z1 - top_l_z0)
		var top_mid := top_slab_r.get_center()
		var top_local := Transform3D(Basis.IDENTITY, Vector3(top_mid.x, upper_y - 0.09, top_mid.y))
		c.interior.solids.append({"xf": c.interior.frame * top_local, "size": Vector3(top_slab_r.size.x, 0.18, top_slab_r.size.y), "layer": 1})

	# Flush Layer-1 bottom landing slab eliminating any seam dip at the stair foot
	var bot_l_z0 := z_bot - 0.06
	var bot_l_z1 := minf(c.walk.end.y, z_bot + 0.80)
	if lx1 - lx0 > 0.20 and bot_l_z1 - bot_l_z0 > 0.12:
		var bot_slab_r := Rect2(lx0, bot_l_z0, lx1 - lx0, bot_l_z1 - bot_l_z0)
		_add_solid(c, bot_slab_r, -0.16, 0.0, 1)

	var well := Rect2(x0, z_top, width, run_len)
	return {
		"level": level,
		"axis": "Z",
		"well": well,
		"top_landing": Rect2(x0 - 0.04, z_top - 1.05, width + 0.08, 1.08),
		"bot_landing": Rect2(x0 - 0.04, z_bot - 0.03, width + 0.08, 1.05),
		"bot_local": Vector3(0.5 * (x0 + x1), c.floor_y, minf(c.walk.end.y - 0.42, z_bot + 0.50)),
		"top_local": Vector3(0.5 * (x0 + x1), upper_y, maxf(c.walk.position.y + 0.42, z_top - 0.48)),
		"floor_y": c.floor_y,
		"upper_y": upper_y,
		"width": width,
		"run_len": run_len,
		"step_h": step_h,
		"exit_edge": "N",
	}


func _emit_stair_flight_x(c: Ctx, x_top: float, x_bot: float, z0: float, z1: float, rise: float, level: int, rail_south: bool) -> Dictionary:
	var width := z1 - z0
	var run_len := x_bot - x_top
	var steps := maxi(12, ceili(rise / MAX_STEP_HEIGHT))
	var tread := run_len / float(steps)
	var step_h := rise / float(steps)
	var oak := Color(0.62, 0.43, 0.27)
	var white := Color(0.93, 0.92, 0.88)
	var rail_z := (z1 - 0.04) if rail_south else z0
	for i in range(steps):
		var sx1 := x_bot - float(i) * tread
		var y1 := rise * float(i + 1) / float(steps) - 0.012
		var y0 := maxf(0.0, y1 - 0.36)
		_emit_box(c, "StairSteps", Rect2(sx1 - tread, z0, tread, width), y0, y1, oak if i % 2 == 0 else oak.darkened(0.06))
	for i in range(0, steps, 2):
		var px := x_bot - (float(i) + 0.5) * tread
		var py := rise * float(i + 1) / float(steps)
		_emit_box(c, "WoodTrim", Rect2(px - 0.02, rail_z, 0.04, 0.04), py, py + 0.88, white)
	# Continuous snag-free Layer-1 sloped ramp + top & bottom landing slab colliders ascending along -X!
	var upper_y := c.floor_y + rise + FLOOR_LIFT
	var y_bot := c.floor_y - 0.015
	var y_top := upper_y + 0.012
	var eff_rise := y_top - y_bot
	var x_crest := x_top - 0.08
	var x_foot_col := x_bot + 0.04
	var eff_run := x_foot_col - x_crest
	var angle := atan2(eff_rise, eff_run)
	var ramp_len := Vector2(eff_rise, eff_run).length()
	var ramp_thick := 0.18
	var mid := Vector3(0.5 * (x_crest + x_foot_col), 0.5 * (y_bot + y_top), 0.5 * (z0 + z1))
	var ramp_basis := Basis(Vector3.BACK, -angle)
	var local := Transform3D(ramp_basis, mid - ramp_basis.y * (ramp_thick * 0.5))
	c.interior.solids.append({"xf": c.interior.frame * local, "size": Vector3(ramp_len + 0.04, ramp_thick, width + 0.04), "layer": 1})

	# Flush Layer-1 top landing slab bridging cleanly across upper-floor stairwell cutout
	var lz0 := maxf(c.walk.position.y, z0 - 0.05)
	var lz1 := minf(c.walk.end.y, z1 + 0.05)
	var top_l_x0 := maxf(c.walk.position.x, x_top - 0.90)
	var top_l_x1 := x_top - 0.04
	if lz1 - lz0 > 0.20 and top_l_x1 - top_l_x0 > 0.12:
		var top_slab_r := Rect2(top_l_x0, lz0, top_l_x1 - top_l_x0, lz1 - lz0)
		var top_mid := top_slab_r.get_center()
		var top_local := Transform3D(Basis.IDENTITY, Vector3(top_mid.x, upper_y - 0.09, top_mid.y))
		c.interior.solids.append({"xf": c.interior.frame * top_local, "size": Vector3(top_slab_r.size.x, 0.18, top_slab_r.size.y), "layer": 1})

	# Flush Layer-1 bottom landing slab eliminating any seam dip at the stair foot
	var bot_l_x0 := x_bot - 0.06
	var bot_l_x1 := minf(c.walk.end.x, x_bot + 0.80)
	if lz1 - lz0 > 0.20 and bot_l_x1 - bot_l_x0 > 0.12:
		var bot_slab_r := Rect2(bot_l_x0, lz0, bot_l_x1 - bot_l_x0, lz1 - lz0)
		_add_solid(c, bot_slab_r, -0.16, 0.0, 1)

	var well := Rect2(x_top, z0, run_len, width)
	return {
		"level": level,
		"axis": "X",
		"well": well,
		"top_landing": Rect2(x_top - 1.05, z0 - 0.04, 1.08, width + 0.08),
		"bot_landing": Rect2(x_bot - 0.03, z0 - 0.04, 1.05, width + 0.08),
		"bot_local": Vector3(minf(c.walk.end.x - 0.42, x_bot + 0.50), c.floor_y, 0.5 * (z0 + z1)),
		"top_local": Vector3(maxf(c.walk.position.x + 0.42, x_top - 0.48), upper_y, 0.5 * (z0 + z1)),
		"floor_y": c.floor_y,
		"upper_y": upper_y,
		"width": width,
		"run_len": run_len,
		"step_h": step_h,
		"exit_edge": "W",
	}


## Wave P1-C: Builds visible architectural exterior entry steps (top stoop, concrete/timber risers +
## treads, and solid cheek stringers reaching all the way down to local DEM) for every walk-in building
## whose interior floor sits > 0.12 m above exterior sidewalk/DEM, matched 1:1 to CollisionStreamer's
## Layer-1 threshold ramp so there are zero "invisible ramps into floating doors"!
func _build_exterior_entry_steps(it: Interior, w: Array, rec: Dictionary) -> void:
	var spec: Dictionary = {}
	if _collision_streamer != null and is_instance_valid(_collision_streamer) and _collision_streamer.has_method("get_walkin_entry_spec"):
		spec = _collision_streamer.call("get_walkin_entry_spec", w)
	else:
		spec = _fallback_walkin_entry_spec(it, w, rec)
	if spec.is_empty() or not bool(spec.get("has_steps", false)):
		return

	var n_steps: int = int(spec.get("n_steps", 0))
	if n_steps <= 0:
		return
	var floor_y: float = float(spec.get("floor_y", it.floor_ys[0]))
	var step_h: float = float(spec.get("step_h", 0.16))
	var tread_d: float = maxf(0.30, float(spec.get("tread_d", EXTERIOR_STEP_TREAD)))
	var stoop_out: float = float(spec.get("stoop_out", EXTERIOR_STOOP_DEPTH))
	var door_w: float = float(spec.get("door_w", 1.70))
	var dem_near: float = float(spec.get("dem_near", floor_y - 0.20))
	var dem_foot: float = float(spec.get("dem_foot", dem_near))
	var door_wpos: Vector3 = spec.get("door_wpos", it.center)
	var out_dir: Vector3 = spec.get("out_dir", Vector3(0.0, 0.0, 1.0))
	var face_basis: Basis = spec.get("face_basis", Basis.IDENTITY)

	var step_w: float = door_w + 0.40
	var is_residential := not (it.template.contains("store") or it.template.contains("shop") or it.template.contains("cafe") or it.template.contains("apartment"))
	var use_timber := is_residential and (it.seed_id % 3 == 1)
	var base_col := Color(0.64, 0.63, 0.60) if not use_timber else Color(0.56, 0.55, 0.52)
	var tread_col := Color(0.71, 0.70, 0.67) if not use_timber else Color(0.46, 0.29, 0.17)
	var cheek_col := Color(0.58, 0.57, 0.54)

	var door_origin := Vector3(door_wpos.x, 0.0, door_wpos.z)
	var door_xf := Transform3D(face_basis, door_origin)

	# 1. Top landing stoop slab (extends from -0.08m inside doorframe out to +stoop_out, buried solidly below DEM!)
	var stoop_z0 := -0.08
	var stoop_z1 := stoop_out
	var stoop_len := stoop_z1 - stoop_z0
	var stoop_top := floor_y - 0.004
	var stoop_bot := minf(dem_near, dem_foot) - 0.26
	var stoop_h := maxf(0.24, stoop_top - stoop_bot)
	var stoop_local := Transform3D(
		Basis.from_scale(Vector3(step_w, stoop_h, stoop_len)),
		Vector3(0.0, 0.5 * (stoop_top + stoop_bot), 0.5 * (stoop_z0 + stoop_z1))
	)
	_emit(it, "ExteriorSteps", door_xf * stoop_local, base_col)
	# Crisp top stoop cap/nosing plate
	var cap_local := Transform3D(
		Basis.from_scale(Vector3(step_w + 0.03, 0.042, stoop_len + 0.025)),
		Vector3(0.0, stoop_top - 0.021, 0.5 * (stoop_z0 + stoop_z1) + 0.012)
	)
	_emit(it, "ExteriorSteps", door_xf * cap_local, tread_col)

	# 2. Stepped architectural risers + treads descending cleanly all the way down to local DEM!
	for si in range(n_steps):
		var sz0 := stoop_out + float(si) * tread_d
		var sz1 := sz0 + tread_d
		var sz_mid := 0.5 * (sz0 + sz1)
		var s_top := floor_y - float(si + 1) * step_h
		var sample_pt := door_origin + out_dir * sz_mid
		var s_dem := dem_foot
		if _wd != null:
			s_dem = minf(s_dem, _wd.sample_height(sample_pt.x, sample_pt.z))
		var s_bot := s_dem - 0.24
		var s_h := maxf(0.16, s_top - s_bot)
		var riser_local := Transform3D(
			Basis.from_scale(Vector3(step_w, s_h, tread_d + 0.02)),
			Vector3(0.0, 0.5 * (s_top + s_bot), sz_mid)
		)
		_emit(it, "ExteriorSteps", door_xf * riser_local, base_col.darkened(0.03 if si % 2 == 1 else 0.0))
		# Crisp projecting architectural tread slab with 2cm bullnose overhang
		var tread_local := Transform3D(
			Basis.from_scale(Vector3(step_w + 0.03, 0.042, tread_d + 0.035)),
			Vector3(0.0, s_top - 0.021, sz_mid + 0.015)
		)
		_emit(it, "ExteriorSteps", door_xf * tread_local, tread_col if si % 2 == 0 else tread_col.darkened(0.04))

	# 3. Flanking solid concrete cheek stringer curbs along left & right sides of the stair flight
	var total_z1 := stoop_out + float(n_steps) * tread_d
	var cheek_len := total_z1 - stoop_z0
	var cheek_mid_z := 0.5 * (stoop_z0 + total_z1)
	var cheek_top := floor_y - step_h * 0.45
	var cheek_bot := minf(dem_near, dem_foot) - 0.26
	var cheek_h := maxf(0.22, cheek_top - cheek_bot)
	for sgn: float in [-1.0, 1.0]:
		var cheek_x := sgn * (step_w * 0.5 + 0.05)
		var cheek_local := Transform3D(
			Basis.from_scale(Vector3(0.10, cheek_h, cheek_len)),
			Vector3(cheek_x, 0.5 * (cheek_top + cheek_bot), cheek_mid_z)
		)
		_emit(it, "ExteriorSteps", door_xf * cheek_local, cheek_col)

	it.exterior_steps_count = n_steps


func _fallback_walkin_entry_spec(it: Interior, w: Array, _rec: Dictionary) -> Dictionary:
	if _wd == null or it.doors_local.is_empty():
		return {}
	var lu := float(w[2])
	var lv := float(w[3])
	var yaw := float(w[4])
	var floor_y := float(it.floor_ys[0])
	var rd: Vector2 = it.doors_local[0]
	var d_pz := absf(lv * 0.5 - rd.y)
	var d_mz := absf(-lv * 0.5 - rd.y)
	var d_px := absf(lu * 0.5 - rd.x)
	var d_mx := absf(-lu * 0.5 - rd.x)
	var min_d := minf(minf(d_pz, d_mz), minf(d_px, d_mx))
	var face_yaw := 0.0
	var out_local := Vector3(0.0, 0.0, 1.0)
	var door_edge := Vector3(rd.x, floor_y, lv * 0.5)
	if min_d == d_mz:
		face_yaw = PI; out_local = Vector3(0.0, 0.0, -1.0); door_edge = Vector3(rd.x, floor_y, -lv * 0.5)
	elif min_d == d_px:
		face_yaw = PI * 0.5; out_local = Vector3(1.0, 0.0, 0.0); door_edge = Vector3(lu * 0.5, floor_y, rd.y)
	elif min_d == d_mx:
		face_yaw = -PI * 0.5; out_local = Vector3(-1.0, 0.0, 0.0); door_edge = Vector3(-lu * 0.5, floor_y, rd.y)
	var basis_r := Basis(Vector3.UP, yaw)
	var origin_xz := Vector3(float(w[0]), 0.0, float(w[1]))
	var door_wpos := origin_xz + basis_r * (Vector3(rd.x, floor_y, rd.y) if min_d > 0.35 else door_edge)
	var out_dir := (basis_r * out_local).normalized()
	var face_basis := basis_r * Basis(Vector3.UP, face_yaw)
	var dem_near := _wd.sample_height(door_wpos.x + out_dir.x * 0.55, door_wpos.z + out_dir.z * 0.55)
	var dem_mid := _wd.sample_height(door_wpos.x + out_dir.x * 1.45, door_wpos.z + out_dir.z * 1.45)
	var raw_rise := floor_y - minf(dem_near, dem_mid)
	if raw_rise <= EXTERIOR_STEP_MIN_ELEV:
		return {"has_steps": false}
	var n_steps := clampi(ceili(raw_rise / 0.175), 1, 6)
	var tread_d := EXTERIOR_STEP_TREAD
	var stoop_out := EXTERIOR_STOOP_DEPTH
	var foot_pt := door_wpos + out_dir * (stoop_out + float(n_steps) * tread_d)
	var dem_foot := _wd.sample_height(foot_pt.x, foot_pt.z)
	var rise := floor_y - minf(dem_foot, dem_mid)
	if rise > float(n_steps) * EXTERIOR_STEP_MAX_RISER and n_steps < 7:
		n_steps = clampi(ceili(rise / 0.175), n_steps + 1, 7)
		foot_pt = door_wpos + out_dir * (stoop_out + float(n_steps) * tread_d)
		dem_foot = _wd.sample_height(foot_pt.x, foot_pt.z)
	var step_h := clampf((floor_y - minf(dem_foot, dem_mid)) / float(n_steps), 0.06, EXTERIOR_STEP_MAX_RISER)
	return {
		"has_steps": true, "n_steps": n_steps, "step_h": step_h, "tread_d": tread_d,
		"stoop_out": stoop_out, "door_w": 1.70, "floor_y": floor_y,
		"dem_near": dem_near, "dem_foot": dem_foot,
		"door_wpos": door_wpos, "out_dir": out_dir, "face_basis": face_basis,
	}


func _build_upper_floor(c: Ctx, walk: Rect2, well: Rect2, stair_info: Dictionary, _level_walls: Array) -> void:
	## Builds Floor 2/3 from 3-4 clean non-overlapping rectangular deck panels strictly around `well`,
	## registers the exact stairwell mesh cutout for buildings_inner_v4.glb, frames the open shaft,
	## and adds sturdy wooden safety handrails along all open (non-exit) stairwell edges!
	var well_cut := well.grow(0.05)
	var pieces: Array[Rect2] = [
		Rect2(walk.position.x, walk.position.y, well_cut.position.x - walk.position.x, walk.size.y),
		Rect2(well_cut.end.x, walk.position.y, walk.end.x - well_cut.end.x, walk.size.y),
		Rect2(well_cut.position.x, walk.position.y, well_cut.size.x, well_cut.position.y - walk.position.y),
		Rect2(well_cut.position.x, well_cut.end.y, well_cut.size.x, walk.end.y - well_cut.end.y),
	]
	var ceiling_col := Color(0.92, 0.90, 0.86)
	for r in pieces:
		if r.size.x > 0.04 and r.size.y > 0.04:
			_add_solid(c, r, -0.18, 0.0, 1)
			# Underside ceiling panel around stairwell cutout (no solid ceiling over open stairwell shaft!)
			var vis_r := r.intersection(c.walk)
			if vis_r.size.x > 0.05 and vis_r.size.y > 0.05:
				_emit_box(c, "DrywallWalls", vis_r, -0.18, -0.14, ceiling_col)

	# Register visual mesh cutout for buildings_inner_v4.glb Floor 2/3 hardwood plane!
	_stairwell_cuts.append({
		"frame": c.interior.frame,
		"well": well_cut,
		"floor_y": c.floor_y,
	})

	# Architectural oak rim framing lining the 4 edges of the open stairwell shaft
	var rim_col := Color(0.56, 0.38, 0.22)
	var rim_t := 0.05
	for rim in [
		Rect2(well_cut.position.x - rim_t, well_cut.position.y, rim_t, well_cut.size.y),
		Rect2(well_cut.end.x, well_cut.position.y, rim_t, well_cut.size.y),
		Rect2(well_cut.position.x - rim_t, well_cut.position.y - rim_t, well_cut.size.x + rim_t * 2.0, rim_t),
		Rect2(well_cut.position.x - rim_t, well_cut.end.y, well_cut.size.x + rim_t * 2.0, rim_t),
	]:
		_emit_box(c, "WoodTrim", rim, -0.18, 0.015, rim_col)

	# Wooden safety handrail + balusters along every open non-exit edge (skip edges flush with outer wall)
	var white := Color(0.93, 0.92, 0.88)
	var exit_edge := str(stair_info.get("exit_edge", "N"))
	var rails: Array[Rect2] = []
	if exit_edge != "W" and well_cut.position.x - walk.position.x > 0.25:
		rails.append(Rect2(well_cut.position.x - 0.05, well_cut.position.y, 0.05, well_cut.size.y))
	if exit_edge != "E" and walk.end.x - well_cut.end.x > 0.25:
		rails.append(Rect2(well_cut.end.x, well_cut.position.y, 0.05, well_cut.size.y))
	if exit_edge != "N" and well_cut.position.y - walk.position.y > 0.25:
		rails.append(Rect2(well_cut.position.x, well_cut.position.y - 0.05, well_cut.size.x, 0.05))
	if exit_edge != "S" and walk.end.y - well_cut.end.y > 0.25:
		rails.append(Rect2(well_cut.position.x, well_cut.end.y, well_cut.size.x, 0.05))
	for r in rails:
		_emit_box(c, "WoodTrim", r, 0.88, 0.94, white)
		_add_solid(c, r, 0.0, 0.94, 2)
		var n := maxi(2, roundi(maxf(r.size.x, r.size.y) / 0.24))
		for i in range(n + 1):
			var p: Vector2 = r.position + Vector2(maxf(r.size.x - 0.05, 0.0), maxf(r.size.y - 0.05, 0.0)) * (float(i) / float(n))
			_emit_box(c, "WoodTrim", Rect2(p, Vector2(0.03, 0.03)), 0.0, 0.88, white)


func _build_clean_empty_upper_plan(c: Ctx, height: float, level: int) -> void:
	## Clean, logical empty upper-story floor plan with wide >= 1.30m open doorways for every
	## multi-story building whose template does not define an upper story!
	var pfx := "Floor %d " % level
	if c.fit.size.x >= 7.0 and c.fit.size.y >= 5.2:
		# Central corridor + 2 spacious upper rooms, automatically clipped clear of stairwell & landings!
		var walls: Array[Dictionary] = [
			{"from": [0.0, 0.48], "to": [1.0, 0.48], "doors": [{"at": 0.28, "w": 1.35}, {"at": 0.72, "w": 1.35}]},
			{"from": [0.50, 0.0], "to": [0.50, 0.48], "doors": [{"at": 0.50, "w": 1.30}]},
		]
		for wl in walls:
			_build_wall(c, wl, height)
		c.interior.rooms.append(pfx + "Landing Hall")
		c.interior.rooms.append(pfx + "North Suite")
		c.interior.rooms.append(pfx + "South Suite")
	elif c.fit.size.x >= 5.5 and c.fit.size.y >= 4.2:
		var walls: Array[Dictionary] = [
			{"from": [0.50, 0.0], "to": [0.50, 1.0], "doors": [{"at": 0.50, "w": 1.35}]},
		]
		for wl in walls:
			_build_wall(c, wl, height)
		c.interior.rooms.append(pfx + "West Room")
		c.interior.rooms.append(pfx + "East Room")
	else:
		c.interior.rooms.append(pfx + "Open Loft")


func _furnish_room(c: Ctx, rm: Dictionary) -> void:
	var full := _resolve_rect(rm, c.fit)
	if full.size.x < 0.8 or full.size.y < 0.8:
		return
	var inner := full.grow(-(WALL_THICKNESS * 0.5 + 0.02)).intersection(c.fit)
	c.interior.rooms.append(str(rm.get("name", "Room")))
	c.room_rects.append({"name": str(rm.get("name", "Room")), "rect": full})
	c.placed.clear()
	c.room_items.clear()
	c.counters = 0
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
	_lay_missing_rugs(c, inner)


func _lay_missing_rugs(c: Ctx, inner: Rect2) -> void:
	## Every coffee table and bed stands on a rug. Templates already place most of them.
	for piece in c.room_items.duplicate():
		var key: String = piece["key"]
		if key != "coffee_table" and key != "bed":
			continue
		var covered := false
		for other in c.room_items:
			if str(other["key"]).begins_with("rug") and (other["rect"] as Rect2).intersects(piece["rect"]):
				covered = true
				break
		if covered:
			continue
		var yaw: float = piece["yaw"]
		var rug := "rug" if key == "coffee_table" else "rug_small"
		var ext := _footprint_rect(Vector2.ZERO, yaw, FOOTPRINT[rug]).size * 0.5
		if ext.x * 2.0 > inner.size.x or ext.y * 2.0 > inner.size.y:
			continue
		var pos: Vector2 = piece["pos"]
		if key == "bed":
			pos += _rotate(Vector2(0.0, 0.95), yaw)
		_commit(c, rug, pos.clamp(inner.position + ext, inner.end - ext), yaw, "")


func _hang_wall_art(c: Ctx) -> void:
	## Frames flush on both faces of the partition walls, clear of door swings, stairs, foyers and tall furniture.
	var n := 0
	for pi in range(c.panels.size()):
		var wall: Rect2 = c.panels[pi]["rect"]
		var along_x: bool = c.panels[pi]["along_x"]
		var length := wall.size.x if along_x else wall.size.y
		for side: float in [-1.0, 1.0]:
			var usable := length - 0.30                               # door casings take 0.10 at each end
			var count := clampi(int(usable / 1.55), 1, 3)
			for k in range(count):
				var h := absi(c.interior.seed_id * 7 + pi * 31 + k * 13 + (5 if side > 0.0 else 0) + int(c.floor_y * 3.0))
				for attempt in range(ART_SIZES.size()):
					var pick := (h + attempt) % ART_SIZES.size()
					var dims := ART_SIZES[pick]
					if dims.x > usable / float(count) - (0.16 if count > 1 else 0.0):
						continue
					var at := 0.15 + usable * (float(k) + 0.5) / float(count)
					var mid := (wall.position + Vector2(at, wall.size.y * 0.5)) if along_x else (wall.position + Vector2(wall.size.x * 0.5, at))
					var out := Vector2(0.0, side) if along_x else Vector2(side, 0.0)
					var face := mid + out * (WALL_THICKNESS * 0.5)
					var ext := Vector2(dims.x, ART_DEPTH) if along_x else Vector2(ART_DEPTH, dims.x)
					var r := Rect2(face + out * (ART_DEPTH * 0.5) - ext * 0.5, ext)
					if not _art_fits(c, r, face + out * 0.25):
						continue
					var yaw := atan2(out.x, out.y)
					var local := Transform3D(Basis(Vector3.UP, yaw) * Basis.from_scale(Vector3(dims.x, dims.y, 1.0)),
						Vector3(face.x, c.floor_y + ART_CENTER_Y, face.y))
					# Landscapes use the first half of the atlas, upright posters the second
					@warning_ignore("integer_division")
					var tile := (h / 3) % 4 + (0 if dims.x > dims.y else 4)
					var tint: Color = TINTS["WallArt"][(h + n) % (TINTS["WallArt"] as Array).size()]
					_emit(c.interior, "WallArt", c.interior.frame * local, tint, (float(tile) + 0.5) / float(ART_TILES))
					c.interior.footprints.append({"part": "WallArt", "rect": r, "y": c.floor_y, "y0": ART_CENTER_Y - dims.y * 0.5})
					n += 1
					break


func _art_fits(c: Ctx, r: Rect2, room_pt: Vector2) -> bool:
	var test := r.grow(-0.002)
	if not c.fit.encloses(r):
		return false
	for b in c.blocked:
		if b.intersects(test):
			return false
	for b in c.tall:
		if b.grow(0.03).intersects(test):
			return false
	for room in c.room_rects:
		if (room["rect"] as Rect2).has_point(room_pt):
			var nm := str(room["name"]).to_lower()
			for want in ART_ROOMS:
				if nm.contains(want):
					return true
			return false
	return false


func _hang_curtains(world_root: Node) -> void:
	## One curtain pair per real window of the walk-in buildings, read from the glass panes of buildings_inner_v4.glb.
	if world_root == null or interiors.is_empty():
		return
	var cells: Dictionary = {}
	for i in range(interiors.size()):
		var o := interiors[i].frame.origin
		var reach := interiors[i].radius + 0.5
		for cx in range(floori((o.x - reach) / 16.0), floori((o.x + reach) / 16.0) + 1):
			for cz in range(floori((o.z - reach) / 16.0), floori((o.z + reach) / 16.0) + 1):
				var cell := Vector2i(cx, cz)
				if not cells.has(cell):
					cells[cell] = PackedInt32Array()
				var ids: PackedInt32Array = cells[cell]
				ids.append(i)
				cells[cell] = ids
	var seen: Dictionary = {}
	for node in world_root.find_children("*InnerGlass*", "MeshInstance3D", true, false):
		var mi := node as MeshInstance3D
		if mi.mesh == null:
			continue
		var xf: Transform3D = mi.global_transform if mi.is_inside_tree() else mi.transform
		for s in range(mi.mesh.get_surface_count()):
			var arr := mi.mesh.surface_get_arrays(s)
			var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
			for t in range(0, idx.size() - 2, 3):
				# A pane is split along its diagonal, so either triangle spans the whole window
				var a := v[idx[t]]
				var b := v[idx[t + 1]]
				var d := v[idx[t + 2]]
				var lo := a.min(b).min(d)
				var hi := a.max(b).max(d)
				var mid := xf * ((lo + hi) * 0.5)
				var cell := Vector2i(floori(mid.x / 16.0), floori(mid.z / 16.0))
				if not cells.has(cell):
					continue
				var key := Vector3i((mid * 20.0).round())
				if seen.has(key):
					continue
				seen[key] = true
				# Ends of the pane in plan: the two corners furthest apart
				var p := xf * a
				var q := xf * b
				var w := xf * d
				if Vector2(p.x - q.x, p.z - q.z).length_squared() < Vector2(p.x - w.x, p.z - w.z).length_squared():
					q = w
				for i in cells[cell]:
					if _curtain_window(interiors[i], p, q, mid, hi.y - lo.y, cells[cell]):
						break


func _curtain_window(it: Interior, p: Vector3, q: Vector3, mid: Vector3, height: float, nearby: PackedInt32Array) -> bool:
	var inv := it.frame.affine_inverse()
	var c3 := inv * mid
	var c := Vector2(c3.x, c3.z)
	# Own panes sit 0.12 inside the outer wall face; anything further out belongs to the house next door
	if absf(c.x) > it.size.x * 0.5 - 0.02 or absf(c.y) > it.size.y * 0.5 - 0.02:
		return false
	var a3 := inv * p
	var b3 := inv * q
	var run := Vector2(b3.x - a3.x, b3.z - a3.z)
	var half := run.length() * 0.5
	if half < 0.25 or height < 0.6:
		return false
	# Only windows that look straight into the furnished rectangle: there the inward side is certain
	for skip in CURTAIN_SKIP:
		if Vector2(mid.x, mid.z).distance_to(skip) < 0.4:
			return false
	var along_x := absf(run.x) > absf(run.y)
	if minf(absf(run.x), absf(run.y)) > 0.08 * run.length():
		return false
	var inward := Vector2(0.0, signf(it.walk.get_center().y - c.y)) if along_x else Vector2(signf(it.walk.get_center().x - c.x), 0.0)
	var gap := 0.0
	if along_x:
		gap = (it.walk.position.y - c.y) if inward.y > 0.0 else (c.y - it.walk.end.y)
		if c.x < it.walk.position.x or c.x > it.walk.end.x:
			return false
	else:
		gap = (it.walk.position.x - c.x) if inward.x > 0.0 else (c.x - it.walk.end.x)
		if c.y < it.walk.position.y or c.y > it.walk.end.y:
			return false
	if gap > 0.9 or gap < -0.08:                                  # negative: the wall steps in here, so its ends may be hidden
		return false
	var level := -1
	for i in range(it.floor_ys.size()):
		if mid.y > it.floor_ys[i]:
			level = i
	if level < 0:
		return false
	var bottom := maxf(mid.y - height * 0.5 - 0.14, it.floor_ys[level] + 0.10)
	var top := mid.y + height * 0.5 + 0.10
	var wall := c + inward * WINDOW_WALL_INSET
	var ext := Vector2(half * CURTAIN_HALF_SPAN, CURTAIN_DEPTH * 0.5) if along_x else Vector2(CURTAIN_DEPTH * 0.5, half * CURTAIN_HALF_SPAN)
	var r := Rect2(wall + inward * (CURTAIN_DEPTH * 0.5) - ext, ext * 2.0)
	if level == 0:
		for d in it.doors_local:
			if r.intersects(Rect2(d - Vector2.ONE * FRONT_DOOR_HALF_WIDTH, Vector2.ONE * FRONT_DOOR_HALF_WIDTH * 2.0)):
				return false
		for foy in it.foyer_zones:
			if r.intersects(foy):
				return false
	for st in it.stairs_info:
		if absi(int(st["level"]) - 1 - level) <= 1 and r.intersects((st["well"] as Rect2).grow(0.02)):
			return false
	for f in it.footprints:
		if f["part"] == "DrywallWalls" and absf(float(f["y"]) - it.floor_ys[level]) < 0.1 and float(f["y0"]) > -0.1 and r.intersects(f["rect"]):
			return false
	# Follow the pane itself: footprints are not perfectly square to their bounding box
	var face := Vector2(-run.y, run.x).normalized()
	if face.dot(inward) < 0.0:
		face = -face
	wall = c + face * WINDOW_WALL_INSET
	# Some footprints overlap the house next door, whose wall then stands in front of this window
	for i in nearby:
		var other := interiors[i]
		if other == it:
			continue
		var to_other := other.frame.affine_inverse() * it.frame
		for e: float in [-1.0, 0.0, 1.0]:
			var edge := c + run * 0.5 * CURTAIN_HALF_SPAN * e + face * 0.55
			var o := to_other * Vector3(edge.x, 0.0, edge.y)
			if absf(o.x) < other.size.x * 0.5 + 0.05 and absf(o.z) < other.size.y * 0.5 + 0.05:
				return false
	var yaw := atan2(face.x, face.y)
	var local := Transform3D(Basis(Vector3.UP, yaw) * Basis.from_scale(Vector3(half, top - bottom, 1.0)), Vector3(wall.x, bottom, wall.y))
	_emit(it, "Curtains", it.frame * local, _tint("Curtains", it.seed_id, 0))
	it.footprints.append({"part": "Curtains", "rect": r, "y": it.floor_ys[level], "y0": bottom - it.floor_ys[level]})
	return true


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
		if part in OPTIONAL_PARTS or (key == "nightstand" and part == "LampShades"):
			continue
		_emit(c.interior, part, c.interior.frame * local, _tint(part, c.interior.seed_id, c.interior.rooms.size()))
	_dress_piece(c, key, local)
	var rect := _footprint_rect(pos, yaw, fp)
	c.interior.footprints.append({"part": key, "rect": rect, "y": c.floor_y})
	c.room_items.append({"key": key, "pos": pos, "yaw": yaw, "rect": rect})
	if key in TALL_PIECES:
		c.tall.append(rect)
	if key == "floor_lamp":
		c.interior.lamps.append(c.interior.frame * Vector3(pos.x, c.floor_y + 1.45, pos.y))


func _dress_piece(c: Ctx, key: String, local: Transform3D) -> void:
	## Small things that live on a piece of furniture. They share its origin, so they disappear with it when it is smashed.
	var it := c.interior
	match key:
		"counter":
			if c.counters < COUNTER_TOPS.size():
				var part := COUNTER_TOPS[(c.counters + it.seed_id) % COUNTER_TOPS.size()]
				_emit(it, part, it.frame * local, _tint(part, it.seed_id, 0))
			c.counters += 1
		"stove":
			if it.seed_id % 4 != 0:
				_emit(it, "StoveKettles", it.frame * local, _tint("StoveKettles", it.seed_id, 0))
		"tv_console":
			# Alpha carries the channel. A few sets are switched off (below 0.1)
			var ch := fposmod(float(it.seed_id) * 0.137 + float(it.rooms.size()) * 0.31, 1.0)
			_emit(it, "TVScreens", it.frame * local, Color.WHITE, 0.05 if it.seed_id % 6 == 0 else 0.15 + 0.8 * ch)
		"nightstand":
			_emit(it, "TableLamps", it.frame * local, _tint("TableLamps", it.seed_id, 0))
			# The floor-lamp shade, scaled down: no extra archetype, same night glow
			var shade := local * Transform3D(Basis.from_scale(Vector3.ONE * BEDSIDE_SHADE_SCALE),
				Vector3(BEDSIDE_OFFSET.x, NIGHTSTAND_TOP + 0.17 - 1.32 * BEDSIDE_SHADE_SCALE, BEDSIDE_OFFSET.y))
			_emit(it, "LampShades", it.frame * shade, Color.WHITE)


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


func _emit(it: Interior, part: String, xf: Transform3D, col: Color, alpha: float = 1.0) -> void:
	if not it.buffers.has(part):
		it.buffers[part] = PackedFloat32Array()
	var buf: PackedFloat32Array = it.buffers[part]
	var b := xf.basis
	var o := xf.origin
	buf.append_array(PackedFloat32Array([
		b.x.x, b.y.x, b.z.x, o.x,
		b.x.y, b.y.y, b.z.y, o.y,
		b.x.z, b.y.z, b.z.z, o.z,
		col.r, col.g, col.b, alpha,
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


func _is_decor_part(part: String) -> bool:
	return part == "LampShades" or part in DECOR_PARTS


func _refresh(cam: Vector3) -> void:
	if _refresh_cam != Vector3.INF and cam.distance_squared_to(_refresh_cam) < REFRESH_MOVE_M * REFRESH_MOVE_M:
		return
	_refresh_cam = cam
	var changed := false
	for i in range(interiors.size()):
		var it := interiors[i]
		# The camera can come REFRESH_MOVE_M closer before the next pass: load early, the materials still hide what is too far
		var d := cam.distance_to(it.center) - it.radius - REFRESH_MOVE_M
		var was := _active.has(i)
		var now := d < CULL_DISTANCE + (CULL_HYSTERESIS if was else 0.0)
		var was_decor := _decor_active.has(i)
		var now_decor := d < DECOR_CULL_DISTANCE + (CULL_HYSTERESIS if was_decor else 0.0)
		var was_ext := _exterior_active.has(i)
		var now_ext := d < EXTERIOR_STEP_CULL_DISTANCE + (CULL_HYSTERESIS if was_ext else 0.0)
		if now != was:
			changed = true
			if now:
				_active[i] = true
				_spawn_solids(it)
			else:
				_active.erase(i)
				if is_instance_valid(it.body):
					it.body.queue_free()
				it.body = null
		if now_decor != was_decor:
			changed = true
			if now_decor:
				_decor_active[i] = true
			else:
				_decor_active.erase(i)
		if now_ext != was_ext:
			changed = true
			if now_ext:
				_exterior_active[i] = true
			else:
				_exterior_active.erase(i)
	if changed:
		_upload()


func _part_cull_distance(part: String) -> float:
	if part == "ExteriorSteps":
		return EXTERIOR_STEP_CULL_DISTANCE
	return DECOR_CULL_DISTANCE if _is_decor_part(part) else CULL_DISTANCE


func _upload() -> void:
	for part in _mmis:
		var part_name := str(part)
		var src_active: Dictionary = _exterior_active if part_name == "ExteriorSteps" else (_decor_active if _is_decor_part(part_name) else _active)
		var data := PackedFloat32Array()
		var part_bounds := AABB()
		for i in src_active:
			var it := interiors[i]
			if it.buffers.has(part) and not _walls_taken(it, part_name):
				var buf: PackedFloat32Array = it.buffers[part]
				if not buf.is_empty():
					data.append_array(buf)
					part_bounds = it.aabb if part_bounds.size == Vector3.ZERO else part_bounds.merge(it.aabb)
		var mmi: MultiMeshInstance3D = _mmis[part]
		var n := data.size() / FLOATS_PER_INSTANCE
		mmi.visible = n > 0
		if n == 0:
			continue
		if mmi.multimesh.instance_count != n:
			mmi.multimesh.instance_count = n
		mmi.multimesh.buffer = data
		mmi.custom_aabb = part_bounds
		# The engine measures to the centre of the merged bounds: add their reach, or a home at the edge of the set would pop out
		mmi.visibility_range_end = _part_cull_distance(part_name) + 3.0 + part_bounds.size.length() * 0.5


func _walls_taken(it: Interior, part: String) -> bool:
	# DestructibleStructureManager empties the partition buffer while it draws its own, thicker and breakable walls
	return it.has_partitions and part in WALL_HUNG_PARTS and (it.buffers["DrywallWalls"] as PackedFloat32Array).is_empty()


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
	if _tv_mat != null:
		_tv_mat.set_shader_parameter("glow", lerpf(0.30, 1.9, smoothstep(0.08, 0.75, n)))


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


# ------------------------------------------------------------------------------ stairwell mesh cutouts

## Clips exact open stairwell shaft holes out of horizontal upper-floor hardwood slabs in
## buildings_inner_v4.glb (in memory only, zero disk edits) so climbing stairs never passes
## through a solid visible Floor 2/3 plane!
func cut_stairwell_openings(world_root: Node) -> Dictionary:
	var res := {"stairwells_cut": 0, "triangles_cut": 0}
	if world_root == null or _stairwell_cuts.is_empty():
		return res
	var cut_ids: Dictionary = {}
	for node in world_root.find_children("*", "MeshInstance3D", true, false):
		var mi := node as MeshInstance3D
		if mi.mesh == null:
			continue
		var nm := String(mi.name)
		if not nm.contains("InnerWall"):
			continue
		var mi_xf: Transform3D = mi.global_transform if mi.is_inside_tree() else mi.transform
		var inv := mi_xf.affine_inverse()
		var bounds := mi.mesh.get_aabb()
		var boxes: Array = []
		for idx in range(_stairwell_cuts.size()):
			var sc: Dictionary = _stairwell_cuts[idx]
			var well: Rect2 = sc["well"]
			var fy: float = sc["floor_y"]
			var hole := AABB(Vector3(well.position.x, fy - 0.16, well.position.y), Vector3(well.size.x, 0.32, well.size.y))
			var local: Transform3D = inv * (sc["frame"] as Transform3D)
			var mesh_bb := local * hole
			if bounds.intersects(mesh_bb):
				boxes.append([idx, local.affine_inverse(), hole, mesh_bb])
		if boxes.is_empty():
			continue
		res["triangles_cut"] += _cut_stairwell_mesh(mi, boxes, cut_ids)
	res["stairwells_cut"] = cut_ids.size()
	return res


func _cut_stairwell_mesh(mi: MeshInstance3D, boxes: Array, cut_ids: Dictionary) -> int:
	var src := mi.mesh
	var out := ArrayMesh.new()
	var total := 0
	for s in range(src.get_surface_count()):
		var arr := src.surface_get_arrays(s)
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
		var keep := PackedInt32Array()
		var pieces: Array = []
		for i in range(0, idx.size(), 3):
			var a := v[idx[i]]
			var b := v[idx[i + 1]]
			var c := v[idx[i + 2]]
			# Only cut horizontal floor slabs; never touch vertical walls or trim
			var fn := (b - a).cross(c - a)
			var fn_len := fn.length()
			if fn_len < 1e-6 or absf(fn.y) < 0.75 * fn_len:
				keep.append(idx[i]); keep.append(idx[i + 1]); keep.append(idx[i + 2])
				continue
			var tri := AABB(a, Vector3.ZERO).expand(b).expand(c)
			var whole: Array = [[a, Vector3(1, 0, 0)], [b, Vector3(0, 1, 0)], [c, Vector3(0, 0, 1)]]
			var parts: Array = [whole]
			for bx: Array in boxes:
				if not (bx[3] as AABB).intersects(tri.grow(0.002)):
					continue
				var next: Array = []
				for part: Array in parts:
					var cut := _subtract_box_poly(part, bx[1], bx[2])
					if cut.size() != 1 or not is_same(cut[0], part):
						cut_ids[bx[0]] = true
					next.append_array(cut)
				parts = next
			if parts.size() == 1 and is_same(parts[0], whole):
				keep.append(idx[i]); keep.append(idx[i + 1]); keep.append(idx[i + 2])
				continue
			total += 1
			for part: Array in parts:
				pieces.append([idx[i], idx[i + 1], idx[i + 2], part])
		if not pieces.is_empty() or keep.size() != idx.size():
			_append_clipped_pieces(arr, keep, pieces)
		arr[Mesh.ARRAY_INDEX] = keep if not keep.is_empty() else PackedInt32Array([0, 0, 0])
		var at := out.get_surface_count()
		out.add_surface_from_arrays(src.surface_get_primitive_type(s), arr)
		out.surface_set_material(at, src.surface_get_material(s))
		if src is ArrayMesh:
			out.surface_set_name(at, (src as ArrayMesh).surface_get_name(s))
	if total > 0:
		mi.mesh = out
	return total


func _subtract_box_poly(poly: Array, to_box: Transform3D, box: AABB) -> Array:
	var outside: Array = []
	var inside := poly
	for axis in range(3):
		for side: float in [-1.0, 1.0]:
			var lim: float = box.end[axis] if side > 0.0 else box.position[axis]
			var o: Array = []
			var n: Array = []
			var any_out := false
			var any_in := false
			for i in range(inside.size()):
				var p: Array = inside[i]
				var q: Array = inside[(i + 1) % inside.size()]
				var dp: float = ((to_box * (p[0] as Vector3))[axis] - lim) * side
				var dq: float = ((to_box * (q[0] as Vector3))[axis] - lim) * side
				if dp > 0.0:
					any_out = any_out or dp > 1e-4
					o.append(p)
				else:
					any_in = any_in or dp < -1e-4
					n.append(p)
				if (dp > 0.0) != (dq > 0.0):
					var t := dp / (dp - dq)
					var m: Array = [(p[0] as Vector3).lerp(q[0], t), (p[1] as Vector3).lerp(q[1], t)]
					o.append(m)
					n.append(m)
			if not any_out:
				continue
			if not any_in:
				return [poly]
			if o.size() >= 3:
				outside.append(o)
			inside = n
			if inside.size() < 3:
				return [poly]
	return outside


func _append_clipped_pieces(arr: Array, keep: PackedInt32Array, pieces: Array) -> void:
	var count := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	var strides: Dictionary = {}
	for ch in range(Mesh.ARRAY_MAX):
		if ch == Mesh.ARRAY_INDEX or arr[ch] == null:
			continue
		var typed: bool = arr[ch] is PackedVector3Array or arr[ch] is PackedVector2Array or arr[ch] is PackedColorArray
		strides[ch] = 0 if typed else int(arr[ch].size() / count)
	for pc: Array in pieces:
		var part: Array = pc[3]
		for corner: Array in part:
			var wt: Vector3 = corner[1]
			for ch: int in strides:
				var data: Variant = arr[ch]
				if strides[ch] == 0:
					data.append(data[pc[0]] * wt.x + data[pc[1]] * wt.y + data[pc[2]] * wt.z)
				else:
					for k in range(int(strides[ch])):
						data.append(data[int(pc[0]) * int(strides[ch]) + k])
				arr[ch] = data
		for i in range(1, part.size() - 1):
			keep.append(count)
			keep.append(count + i)
			keep.append(count + i + 1)
		count += part.size()


# ------------------------------------------------------------------------------ reporting

func _collect_stats() -> void:
	var rooms := 0
	var furniture := 0
	var panels := 0
	var stairs := 0
	var exterior_entry_stairs := 0
	var exterior_entry_steps := 0
	var by_part: Dictionary = {}
	var by_template: Dictionary = {}
	for it in interiors:
		rooms += it.rooms.size()
		stairs += it.stairs_info.size()
		if it.exterior_steps_count > 0:
			exterior_entry_stairs += 1
			exterior_entry_steps += it.exterior_steps_count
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
		"buildings": interiors.size(), "rooms": rooms, "stairs": stairs,
		"stair_landing_colliders": stairs * 2,
		"exterior_entry_stairs": exterior_entry_stairs,
		"exterior_entry_steps": exterior_entry_steps,
		"furniture": furniture, "wall_panels": panels,
		"instances_by_archetype": by_part, "buildings_by_template": by_template,
	}


# ------------------------------------------------------------------------------ meshes & materials

func _load_furniture_kit() -> void:
	## Loads sculpted V16 PBR furniture archetypes from v16_photoreal_furniture_kit.glb by exact
	## node name, preserving MultiMesh instance_color tinting and distance fade. Falls back to
	## procedural meshes for any archetype missing from the GLB (e.g. walls, curtains, wall art).
	_glb_kit.clear()
	_glb_mat_main = null
	_glb_mat_decor = null
	var root: Node = null
	if ResourceLoader.exists(FURNITURE_KIT_PATH):
		var sc := load(FURNITURE_KIT_PATH) as PackedScene
		if sc != null:
			root = sc.instantiate()
	elif FileAccess.file_exists(FURNITURE_KIT_PATH):
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		var abs_path := ProjectSettings.globalize_path(FURNITURE_KIT_PATH)
		if doc.append_from_file(abs_path, state) == OK:
			root = doc.generate_scene(state)
	if root == null:
		return
	var base_mat: StandardMaterial3D = null
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		var nm := String(mi.name)
		_glb_kit[nm] = mi.mesh
		if base_mat == null and mi.mesh.get_surface_count() > 0:
			var sm := mi.mesh.surface_get_material(0) as StandardMaterial3D
			if sm != null:
				base_mat = sm
	# Always free() immediately (never queue_free()) so zero orphan nodes linger in the scene tree.
	root.free()
	if base_mat != null:
		_glb_mat_main = _configure_glb_material(base_mat, false, false)
		_glb_mat_decor = _configure_glb_material(base_mat, true, false)


func _configure_glb_material(src: StandardMaterial3D, is_decor: bool, is_shade: bool) -> StandardMaterial3D:
	var m := src.duplicate() as StandardMaterial3D
	m.resource_name = "Int_V16_GLB_" + ("Shade" if is_shade else ("Decor" if is_decor else "Main"))
	# MultiMesh instance_color multiplies the neutral-light GLB PBR albedo cleanly per home.
	m.vertex_color_use_as_albedo = true
	m.vertex_color_is_srgb = true
	m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_DITHER
	m.distance_fade_min_distance = DECOR_CULL_DISTANCE if is_decor else CULL_DISTANCE
	m.distance_fade_max_distance = DECOR_FADE_START if is_decor else FADE_START
	if is_shade:
		m.emission_enabled = true
		m.emission = Color(1.0, 0.74, 0.44)
		m.emission_energy_multiplier = 0.0
	return m


func _build_multimeshes() -> void:
	var used: Dictionary = {}
	for it in interiors:
		for part in it.buffers:
			used[part] = true
	for part in used:
		var part_name := str(part)
		var mesh: Mesh = null
		var mat_override: Material = null
		if _glb_kit.has(part_name):
			mesh = _glb_kit[part_name] as Mesh
			if part_name == "TVScreens":
				mat_override = _decor_material("TVScreens")
			elif part_name == "LampShades" and _glb_mat_decor != null:
				var shade_m := _configure_glb_material(_glb_mat_decor, true, true)
				_shade_mat = shade_m
				mat_override = shade_m
			elif _is_decor_part(part_name) and _glb_mat_decor != null:
				mat_override = _glb_mat_decor
			elif _glb_mat_main != null:
				mat_override = _glb_mat_main
		if mesh == null:
			mesh = _make_mesh(part_name)
		if mesh == null:
			push_warning("DetailedBuildingInteriors: no mesh for " + part_name)
			continue
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.mesh = mesh
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "MM_Int_" + part_name
		mmi.multimesh = mm
		if mat_override != null:
			mmi.material_override = mat_override
		mmi.layers = (1 | RENDER_LAYER) if part_name == "ExteriorSteps" else RENDER_LAYER
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		# Per-archetype distance culling (38 m furniture, walls and decor, 85 m exterior steps); _upload() adds the reach of the bounds
		mmi.visibility_range_end = _part_cull_distance(part_name) + 3.0
		mmi.visibility_range_end_margin = 6.0
		mmi.visible = false
		add_child(mmi)
		_mmis[part] = mmi


func _material(part: String) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.resource_name = "Int_" + part
	m.vertex_color_use_as_albedo = true
	m.vertex_color_is_srgb = true
	m.roughness = 0.72
	# Per-pixel dither fade: <= 38 m for decor and interiors, <= 85 m for exterior steps
	var is_decor := _is_decor_part(part)
	var is_ext := part == "ExteriorSteps"
	m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_DITHER
	m.distance_fade_min_distance = EXTERIOR_STEP_CULL_DISTANCE if is_ext else (DECOR_CULL_DISTANCE if is_decor else CULL_DISTANCE)
	m.distance_fade_max_distance = EXTERIOR_STEP_FADE_START if is_ext else (DECOR_FADE_START if is_decor else FADE_START)
	match part:
		"ExteriorSteps":
			m.roughness = 0.84
			m.metallic = 0.0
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
		"Curtains":
			m.roughness = 0.97
			m.backlight_enabled = true
			m.backlight = Color(0.22, 0.20, 0.17)
		"Microwaves", "KettleToasters", "StoveKettles", "CoffeeMakers", "TableLamps":
			m.metallic = 0.10
			m.roughness = 0.32
		"LampShades":
			m.emission_enabled = true
			m.emission = Color(1.0, 0.74, 0.44)
			m.emission_energy_multiplier = 0.0
			_shade_mat = m
		"DiningTables", "CafeTables", "Desks", "Dressers", "VintageDesks", "CoffeeTables", "StairSteps":
			m.roughness = 0.48
	if part == "Rugs":
		m.albedo_texture = _weave_texture()
		m.uv1_triplanar = true
		m.uv1_scale = Vector3.ONE * 9.0
	return m


func _weave_texture() -> ImageTexture:
	## Tileable over-under yarn pattern, close to white so the rug colours stay as they are.
	var n := 32
	var img := Image.create_empty(n, n, true, Image.FORMAT_RGB8)
	for y in range(n):
		for x in range(n):
			@warning_ignore("integer_division")
			var over := (x / 4 + y / 4) % 2 == 0
			var t := float(y % 4 if over else x % 4) / 3.0
			var l := 0.74 + 0.26 * sin(PI * (0.15 + 0.7 * t)) - (0.07 if over else 0.0)
			img.set_pixel(x, y, Color(l, l, l))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


const FADE_GLSL := """
void dither_fade(vec2 frag, float dist) {
	float keep = 1.0 - smoothstep(fade_start, fade_end, dist);
	if (keep < 0.999 && fract(52.9829189 * fract(dot(frag, vec2(0.06711056, 0.00583715)))) >= keep) {
		discard;
	}
}
"""

const ART_SHADER := """
shader_type spatial;
uniform sampler2D atlas : source_color, filter_linear_mipmap, repeat_disable;
uniform float fade_start = 58.0;
uniform float fade_end = 68.0;
varying vec2 lp;
varying vec2 dims;
varying float front;
varying flat float tile;
%s
void vertex() {
	lp = VERTEX.xy;
	dims = vec2(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz));
	front = step(0.5, NORMAL.z);
	tile = floor(COLOR.a * 8.0);
}
void fragment() {
	dither_fade(FRAGCOORD.xy, length(VERTEX));
	vec2 e = (0.5 - abs(lp)) * dims;
	float d = min(e.x, e.y);
	float mat_w = mod(tile, 3.0) < 0.5 ? 0.0 : 0.055;
	vec3 col = pow(COLOR.rgb, vec3(2.2)) * (0.80 + 0.35 * smoothstep(0.0, 0.012, d));
	ROUGHNESS = 0.42;
	if (front > 0.5 && d > 0.026) {
		ROUGHNESS = 0.55;
		col = vec3(0.80, 0.78, 0.72) * (0.72 + 0.28 * smoothstep(0.026, 0.034, d));
		if (d > 0.026 + mat_w) {
			vec2 uv = lp * dims / (dims - 2.0 * (0.026 + mat_w)) + 0.5;
			uv = clamp(vec2(uv.x, 1.0 - uv.y), 0.012, 0.988);
			col = texture(atlas, (uv + vec2(mod(tile, 4.0), floor(tile / 4.0))) / vec2(4.0, 2.0)).rgb;
			ROUGHNESS = 0.24;
		}
	}
	ALBEDO = col;
	SPECULAR = 0.4;
}
"""

const TV_SHADER := """
shader_type spatial;
render_mode unshaded;
uniform float glow = 0.3;
uniform float fade_start = 58.0;
uniform float fade_end = 68.0;
varying vec2 uv_tv;
varying flat float channel;
%s
float hash(float n) { return fract(sin(n * 91.345) * 47453.5453); }
void vertex() {
	uv_tv = vec2(VERTEX.x / 1.22 + 0.5, (VERTEX.y - 0.54) / 0.69);
	channel = COLOR.a;
}
void fragment() {
	dither_fade(FRAGCOORD.xy, length(VERTEX));
	if (channel < 0.1) {
		ALBEDO = vec3(0.006, 0.007, 0.009);
	} else {
		// Hard cuts every few seconds, slow pans inside each shot: reads as a broadcast through a window
		float t = TIME * (0.16 + 0.10 * channel) + channel * 61.0;
		float shot = floor(t);
		float f = fract(t);
		float a = hash(shot + channel * 17.0);
		float b = hash(shot * 1.7 + 3.1);
		vec3 sky = mix(vec3(0.10, 0.22, 0.46), vec3(0.62, 0.40, 0.24), a);
		vec3 ground = mix(vec3(0.05, 0.16, 0.07), vec3(0.16, 0.10, 0.14), b);
		float horizon = 0.34 + 0.24 * b + 0.03 * sin(uv_tv.x * 9.0 + f * 2.0 + a * 6.0);
		vec3 col = mix(ground, sky * (0.55 + 0.6 * uv_tv.y), smoothstep(horizon - 0.02, horizon + 0.02, uv_tv.y));
		vec2 who = uv_tv - vec2(0.30 + 0.40 * a + 0.10 * (f - 0.5), 0.40);
		float person = smoothstep(0.02, 0.0, length(who * vec2(1.5, 1.0) - vec2(0.0, 0.20)) - 0.10)
			+ smoothstep(0.02, 0.0, length(who * vec2(1.0, 0.8) + vec2(0.0, 0.16)) - 0.20);
		col = mix(col, mix(vec3(0.60, 0.42, 0.32), vec3(0.16, 0.20, 0.36), step(who.y, 0.10)), clamp(person, 0.0, 1.0) * step(0.35, b));
		if (channel > 0.5 && uv_tv.y < 0.16 && uv_tv.y > 0.06 && uv_tv.x > 0.05 && uv_tv.x < 0.72) {
			col = mix(vec3(0.60, 0.05, 0.05), vec3(0.85), step(0.55, hash(floor(uv_tv.x * 44.0) + shot)) * step(abs(uv_tv.y - 0.11), 0.018));
		}
		float flick = 0.94 + 0.06 * sin(TIME * 9.0 + channel * 40.0) * hash(floor(TIME * 12.0) + channel);
		vec2 edge = smoothstep(vec2(0.0), vec2(0.02), uv_tv) * smoothstep(vec2(0.0), vec2(0.02), 1.0 - uv_tv);
		ALBEDO = col * glow * flick * edge.x * edge.y;
	}
}
"""


func _decor_material(part: String) -> Material:
	if part != "WallArt" and part != "TVScreens":
		return _material(part)
	var sh := Shader.new()
	sh.code = (ART_SHADER if part == "WallArt" else TV_SHADER) % FADE_GLSL
	var m := ShaderMaterial.new()
	m.resource_name = "Int_" + part
	m.shader = sh
	m.set_shader_parameter("fade_start", DECOR_FADE_START)
	m.set_shader_parameter("fade_end", DECOR_CULL_DISTANCE)
	if part == "WallArt":
		m.set_shader_parameter("atlas", _art_atlas())
	else:
		_tv_mat = m
	return m


func _art_atlas() -> ImageTexture:
	## 4 x 2 tiles. Top row: wide Oregon landscapes. Bottom row: upright posters.
	var n := 80
	var img := Image.create_empty(n * 4, n * 2, true, Image.FORMAT_RGB8)
	for tile in range(ART_TILES):
		@warning_ignore("integer_division")
		var oy := tile / 4 * n
		var ox := tile % 4 * n
		for y in range(n):
			for x in range(n):
				img.set_pixel(ox + x, oy + y, _art_pixel(tile, (float(x) + 0.5) / float(n), (float(y) + 0.5) / float(n)))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func _firs(u: float, count: float, seed_v: float) -> float:
	# Height of a saw-toothed conifer skyline at u, 0..1
	var i := floorf(u * count)
	var f := absf(fposmod(u * count, 1.0) - 0.5) * 2.0
	return (0.55 + 0.45 * absf(sin(i * 12.99 + seed_v))) * (1.0 - f)


func _art_pixel(tile: int, u: float, v: float) -> Color:
	var up := 1.0 - v
	match tile:
		0:  # Mount Hood at dusk
			var col := Color(0.98, 0.72, 0.46).lerp(Color(0.34, 0.42, 0.66), smoothstep(0.35, 1.0, up))
			var peak := 0.80 - absf(u - 0.56) * 1.15 + 0.03 * sin(u * 46.0)
			if up < peak:
				col = Color(0.95, 0.90, 0.92) if up > 0.52 + 0.05 * sin(u * 38.0) else Color(0.38, 0.40, 0.56)
				if u > 0.56:
					col = col.darkened(0.18)
			if up < 0.24 + 0.12 * _firs(u, 22.0, 1.0):
				col = Color(0.08, 0.16, 0.16)
			return col
		1:  # Haystack Rock
			var col := Color(0.90, 0.84, 0.72).lerp(Color(0.48, 0.66, 0.74), smoothstep(0.4, 1.0, up))
			if up < 0.42:
				col = Color(0.28, 0.48, 0.54).lerp(Color(0.80, 0.84, 0.80), 0.5 + 0.5 * sin(up * 130.0 + sin(u * 14.0) * 2.0) - 0.35)
			if up > 0.36 and up < 0.36 + 0.44 * exp(-pow((u - 0.38) / 0.15, 4.0)) + 0.16 * exp(-pow((u - 0.66) / 0.04, 2.0)):
				col = Color(0.20, 0.20, 0.22)
			if up < 0.16 + 0.03 * sin(u * 5.0):
				col = Color(0.78, 0.68, 0.52)
			return col
		2:  # Coast Range in the mist
			var col := Color(0.88, 0.90, 0.88)
			for k in range(5):
				var fk := float(k)
				if up < 0.80 - 0.16 * fk + 0.06 * sin(u * (5.0 + 2.0 * fk) + fk * 2.1) + 0.05 * _firs(u, 16.0 + 5.0 * fk, fk):
					col = Color(0.74, 0.80, 0.80).lerp(Color(0.07, 0.17, 0.15), fk / 4.0)
			return col
		3:  # St. Johns Bridge
			var col := Color(0.96, 0.80, 0.58).lerp(Color(0.52, 0.62, 0.72), up)
			if up < 0.24:
				col = Color(0.34, 0.46, 0.54).lightened(0.12 * absf(sin(up * 90.0)))
			if up < 0.30 + 0.08 * _firs(u, 26.0, 4.0) and (u < 0.16 or u > 0.84):
				col = Color(0.14, 0.24, 0.20)
			var green := Color(0.22, 0.42, 0.36)
			var x := absf(u - 0.5)
			var cable := 0.46 + 3.6 * x * x if x < 0.27 else 0.72 - 0.95 * (x - 0.27)
			if absf(up - 0.42) < 0.014 or absf(up - cable) < 0.011:
				col = green
			if up > 0.42 and up < cable and fposmod(u * 30.0, 1.0) < 0.16:
				col = green
			if absf(x - 0.27) < 0.022 and up > 0.14 and up < 0.80 - absf(x - 0.27) * 2.0:
				col = green.darkened(0.2)
			return col
		4:  # Mid-century abstract
			var col := Color(0.93, 0.88, 0.78)
			if Vector2(u - 0.36, v - 0.34).length() < 0.22:
				col = Color(0.84, 0.40, 0.22)
			if Vector2(u - 0.62, v - 0.56).length() < 0.25:
				col = Color(0.18, 0.38, 0.42) if col.g > 0.6 else Color(0.34, 0.18, 0.16)
			if absf(Vector2(u - 0.5, v - 0.98).length() - 0.34) < 0.04:
				col = Color(0.88, 0.68, 0.28)
			return col
		5:  # Portland rose
			var d := Vector2(u - 0.5, v - 0.40)
			var r := d.length()
			var col := Color(0.95, 0.92, 0.84)
			if absf(u - 0.5 - 0.03 * sin(v * 9.0)) < 0.014 and v > 0.5 and v < 0.92:
				col = Color(0.20, 0.38, 0.22)
			if Vector2((u - 0.62) * 0.7, (v - 0.74) * 1.5).length() < 0.07:
				col = Color(0.24, 0.44, 0.26)
			if r < 0.25 + 0.02 * sin(d.angle() * 7.0):
				col = Color(0.72, 0.10, 0.16).lightened(0.22 * (0.5 + 0.5 * sin(r * 88.0 + d.angle() * 2.0)))
			return col
		6:  # Topographic trail map
			var h := sin(u * 6.0 + 1.0) * cos(v * 5.0) + 0.6 * sin(u * 11.0 - v * 7.0)
			var col := Color(0.88, 0.90, 0.80).lerp(Color(0.58, 0.72, 0.54), clampf(h * 0.5 + 0.5, 0.0, 1.0))
			if fposmod(h * 5.0, 1.0) < 0.16:
				col = Color(0.50, 0.40, 0.28)
			if absf(v - 0.5 - 0.16 * sin(u * 5.0)) < 0.014:
				col = Color(0.24, 0.50, 0.70)
			return col
		_:  # Douglas fir against the moon
			var col := Color(0.10, 0.16, 0.26).lerp(Color(0.24, 0.34, 0.44), v)
			if Vector2(u - 0.5, v - 0.36).length() < 0.24:
				col = Color(0.95, 0.90, 0.74)
			var width := 0.05 + 0.26 * fposmod((v - 0.14) * 6.0, 1.0) * clampf((v - 0.05) * 1.2, 0.0, 1.0)
			if (v > 0.14 and v < 0.84 and absf(u - 0.5) < width) or (v >= 0.84 and v < 0.92 and absf(u - 0.5) < 0.025) or v >= 0.92:
				col = Color(0.04, 0.10, 0.09)
			return col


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
		"DrywallWalls", "WoodTrim", "StairSteps", "ExteriorSteps":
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
			# Woven field with borders, top face 0.015 above the floor, and knotted fringe on both short ends
			g.box(0, 0.005, 0, 2.50, 0.010, 1.80, white)
			g.box(0, 0.006, 0, 2.36, 0.011, 1.66, Color(1.0, 0.96, 0.88))
			g.box(0, 0.007, 0, 2.20, 0.012, 1.50, white.darkened(0.22))
			for i in range(5):
				g.box(-0.84 + 0.42 * float(i), 0.0085, 0, 0.16, 0.013, 1.10, white.darkened(0.02 if i % 2 == 0 else 0.42))
			for s in [-1.0, 1.0]:
				for i in range(16):
					g.box(s * 1.272, 0.003, -0.84 + 0.112 * float(i), 0.05, 0.006, 0.035, Color(1.0, 0.95, 0.84))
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
							# Gaps between the books hold a pot, a stack or a small framed photo
							var gx := -0.40 + 0.08 * float(k)
							match (k + sh) % 3:
								0: g.cylinder(gx, sy + 0.015, 0.03, 0.026, 0.09, 8, Color(0.80, 0.52, 0.36), 0.034)
								1: g.box(gx, sy + 0.05, 0.04, 0.066, 0.07, 0.17, Color(0.30, 0.42, 0.46))
								_: g.box(gx, sy + 0.085, 0.05, 0.068, 0.14, 0.014, Color(0.90, 0.88, 0.80))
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
		"WallArt":
			g.box(0, 0, ART_DEPTH * 0.5, 1, 1, ART_DEPTH, white)
		"Curtains":
			# Unit window: glass spans x -1..1, scaled by its half-width. Pleated panels hang beside the glass on a rod
			for s in [-1.0, 1.0]:
				for k in range(7):
					var fold := 0.0 if k % 2 == 0 else 0.022
					g.box(s * (0.74 + 0.072 * float(k)), 0.485, 0.040 + fold, 0.074, 0.97, 0.030, white if k % 2 == 1 else white.darkened(0.16))
				g.box(s * 1.235, 0.978, 0.052, 0.05, 0.030, 0.045, wood.darkened(0.3))
				g.box(s * 1.19, 0.978, 0.022, 0.03, 0.024, 0.044, dark)
			g.box(0, 0.978, 0.052, 2.42, 0.014, 0.020, wood.darkened(0.3))
		"CoffeeMakers":
			# Counter top is at 0.90; wall cabinets start at 1.44
			g.box(0, 0.915, -0.09, 0.20, 0.03, 0.27, dark)
			g.box(0, 1.06, -0.18, 0.20, 0.27, 0.09, Color(0.24, 0.24, 0.26))
			g.box(0, 1.20, -0.09, 0.20, 0.08, 0.27, Color(0.30, 0.30, 0.32))
			g.box(0, 1.20, 0.047, 0.09, 0.03, 0.004, Color(0.30, 0.62, 0.54))
			g.cylinder(0, 0.93, -0.06, 0.068, 0.10, 12, Color(0.13, 0.07, 0.04), 0.060)
			g.cylinder(0, 1.03, -0.06, 0.060, 0.04, 12, Color(0.70, 0.74, 0.76), 0.046)
			g.box(0, 1.00, 0.028, 0.018, 0.10, 0.03, dark)
			for s in [-1.0, 1.0]:
				g.cylinder(s * 0.19, 0.90, 0.06 - 0.04 * s, 0.038, 0.09, 10, Color(0.94, 0.90, 0.82) if s > 0.0 else Color(0.36, 0.50, 0.56))
		"Microwaves":
			g.box(0, 1.045, -0.10, 0.50, 0.28, 0.34, Color(0.80, 0.81, 0.83))
			g.box(-0.055, 1.045, 0.073, 0.36, 0.24, 0.008, dark)
			g.box(-0.055, 1.045, 0.078, 0.27, 0.16, 0.003, Color(0.05, 0.05, 0.06))
			g.box(0.185, 1.045, 0.073, 0.10, 0.24, 0.006, Color(0.16, 0.16, 0.17))
			g.box(0.185, 1.13, 0.077, 0.075, 0.032, 0.003, Color(0.24, 0.80, 0.62))
			g.box(0.118, 1.045, 0.088, 0.014, 0.20, 0.016, steel)
			for s in [-1.0, 1.0]:
				g.box(s * 0.20, 0.9025, -0.10, 0.04, 0.005, 0.28, dark)
		"KettleToasters":
			# Two-slot toaster beside an electric kettle
			g.box(0.13, 1.00, -0.10, 0.27, 0.18, 0.16, steel)
			g.box(0.13, 0.907, -0.10, 0.25, 0.014, 0.14, dark)
			for z in [-0.13, -0.07]:
				g.box(0.13, 1.091, z, 0.20, 0.003, 0.026, dark)
			g.box(0.272, 1.03, -0.10, 0.014, 0.02, 0.04, dark)
			g.cylinder(-0.15, 0.90, -0.09, 0.080, 0.02, 14, dark)
			g.cylinder(-0.15, 0.92, -0.09, 0.076, 0.19, 14, white.darkened(0.08), 0.056)
			g.cylinder(-0.15, 1.11, -0.09, 0.050, 0.018, 12, dark, 0.030)
			g.box(-0.245, 1.03, -0.09, 0.020, 0.15, 0.026, dark)
			g.box(-0.228, 1.10, -0.09, 0.05, 0.018, 0.026, dark)
			g.box(-0.085, 1.085, -0.09, 0.045, 0.022, 0.030, white.darkened(0.15))
		"StoveKettles":
			# Seated on the rear-left burner (top at 0.917)
			g.cylinder(-0.18, 0.917, -0.16, 0.092, 0.07, 16, white, 0.088)
			g.cylinder(-0.18, 0.987, -0.16, 0.088, 0.045, 16, white, 0.034)
			g.cylinder(-0.18, 1.032, -0.16, 0.014, 0.022, 8, dark)
			g.box(-0.085, 0.995, -0.16, 0.07, 0.022, 0.024, white.darkened(0.1))
			for s in [-1.0, 1.0]:
				g.box(-0.18 + s * 0.064, 1.055, -0.16, 0.010, 0.10, 0.016, dark)
			g.box(-0.18, 1.108, -0.16, 0.138, 0.016, 0.022, dark)
		"TVScreens":
			# 4 mm in front of the dark glass of the "TVs" mesh
			g.box(0, 0.885, -0.021, 1.22, 0.69, 0.004, white)
		"TableLamps":
			g.cylinder(BEDSIDE_OFFSET.x, NIGHTSTAND_TOP, BEDSIDE_OFFSET.y, 0.050, 0.014, 14, wood.darkened(0.2))
			g.cylinder(BEDSIDE_OFFSET.x, NIGHTSTAND_TOP + 0.014, BEDSIDE_OFFSET.y, 0.034, 0.06, 14, white, 0.060)
			g.cylinder(BEDSIDE_OFFSET.x, NIGHTSTAND_TOP + 0.074, BEDSIDE_OFFSET.y, 0.060, 0.07, 14, white, 0.018)
			g.cylinder(BEDSIDE_OFFSET.x, NIGHTSTAND_TOP + 0.144, BEDSIDE_OFFSET.y, 0.008, 0.14, 8, Color(0.72, 0.56, 0.28))
		_:
			return null
	return g.commit(_decor_material(part))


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
