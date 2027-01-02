class_name BelmontDivisionLife
extends Node3D
## SE Division "Restaurant Row", SE Belmont / SE Stark streetscape details and city-wide TriMet shelter polish.
##
## Usage:  var n := BelmontDivisionLife.new(); add_child(n); n.setup(world_data, weather_ctrl, v5_inst)
##         Call it after the other street-life nodes so their props can be avoided.
##
## Street positions are the OSM centerlines embedded at the bottom of this file (wd.traffic_lanes has no
## Division between x = -1195 and 21). Ground heights are read from the visible sidewalk / terrain / road
## meshes, and storefronts are snapped to the real building walls.
## All props are chunked MultiMeshes; only the terrain-draped street murals are single meshes.

# Render tiers: [chunk size, visibility_range_end]. A range is measured to the middle of a chunk, so the short one needs
# small chunks: in a 240 m chunk a 115 m range would hide props right beside the camera.
const TIER_DETAIL: int = 0                 # parklets, window boxes, timetables, planters, bike corrals
const TIER_STREET: int = 1                 # awnings, signs, shelters, RRFBs
const TIERS: Array = [[80.0, 115.0], [160.0, 190.0]]
const MURAL_CULL: float = 190.0
const BULB_NIGHT_MIN: float = 0.05         # below this night_factor the Edison bulbs are not drawn at all
const RAMP_INTERVAL: float = 0.5

const CHAVEZ: int = 0
const HAWTHORNE: int = 1
const BELMONT: int = 2
const DIVISION: int = 3
const STARK: int = 4

const STOP_COUNT: int = 24
const PARKLET_COUNT: int = 18
const PARKLET_LEN: float = 5.4
const PARKLET_DEPTH: float = 2.0
const PARKLET_INNER: float = 9.35          # from the Division centerline (sidewalk ends at 9.29)
const DIV_X_MIN: float = -520.0
const DIV_X_MAX: float = 380.0

const GROUND_MESHES: Array[String] = ["res://assets_v4/terrain_roads_v4.glb", "res://assets_v4/pbot_sidewalks_v4.glb"]
const ROAD_MESHES: Array[String] = ["res://assets_v4/roads_v7_seamless.glb"]
const WALL_MESHES: Array[String] = ["res://assets_v4/buildings_inner_v4.glb", "res://assets_v4/buildings_outer_chunks_v4.glb"]
const SHELTER_PATH: String = "res://assets_v4/trimet_bus_shelter.glb"

# glow material -> [day energy, night energy, albedo factor]
const GLOW: Dictionary = {
	"bulb": [0.5, 5.0, 0.6],
	"sign": [0.55, 3.2, 0.5],
	"window": [0.12, 1.25, 0.35],
	"panel": [0.4, 2.2, 0.55],
	"heater": [0.25, 3.0, 0.4],
}

# Verified SE Division St businesses: name and address are in data/osm_parking_and_pois.json and in at least one
# independent web source (audited 2027-01-01). Facades without a match here get no storefront, so never add
# a placeholder name. belmont_division_interiors.gd already hangs signs at x = -351.5 (covers 3572-3574) and
# x = -244 (covers 3636-3652), so those are left out.
# [fascia name, sub sign, icon ("" = none), neon color, awning stripe color, world x, side (-1 north, +1 south)]
const SHOPS: Array = [
	["ALL AROUND AUTOMOTIVE", "AUTO REPAIR", "", Color(0.45, 0.85, 1.0), Color(0.07, 0.30, 0.45), -518.0, 1.0],   # 3434 SE Division St
	["CIBO", "WOOD-FIRED PIZZA", "pizza", Color(1.0, 0.66, 0.12), Color(0.10, 0.40, 0.22), -430.0, -1.0],   # 3539 SE Division St
	["TOMORROW THEATER", "PAM CUT", "", Color(0.75, 0.50, 1.0), Color(0.34, 0.18, 0.44), -414.0, 1.0],   # 3530 SE Division St
	["BETTER DAYS CAFE", "COFFEE", "ring", Color(1.0, 0.82, 0.50), Color(0.62, 0.10, 0.08), -394.0, -1.0],   # 3551 SE Division St
	["CAT'S PAW SALOON", "BAR", "ring", Color(1.0, 0.56, 0.20), Color(0.30, 0.18, 0.09), -369.0, -1.0],   # 3565 SE Division St
	["ATLAS PIZZA", "PIZZA", "pizza", Color(1.0, 0.66, 0.12), Color(0.10, 0.40, 0.22), -361.0, 1.0],   # 3570 SE Division St
	["ST. SALVAGE", "VINTAGE", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), -341.0, 1.0],   # 3576 SE Division St
	["ROGUE BARBER COLLECTIVE", "BARBERS", "", Color(0.45, 0.85, 1.0), Color(0.07, 0.30, 0.45), -335.0, 1.0],   # 3580 SE Division St
	["FUMERIE", "PARFUMERIE", "", Color(0.75, 0.50, 1.0), Color(0.34, 0.18, 0.44), -326.0, 1.0],   # 3584 SE Division St
	["1919", "BAR", "ring", Color(1.0, 0.56, 0.20), Color(0.30, 0.18, 0.09), -319.0, 1.0],   # 3588 SE Division St
	["CARTER & ROSE", "CERAMICS", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), -315.0, -1.0],   # 3601 SE Division St
	["CHAYO", "TACOS", "ring", Color(1.0, 0.82, 0.50), Color(0.62, 0.10, 0.08), -308.0, -1.0],   # 3605 SE Division St
	["BROTHERS CANNABIS", "DISPENSARY", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), -300.0, -1.0],   # 3609 SE Division St
	["MARY JANE'S HOUSE OF GLASS", "GLASS", "", Color(0.75, 0.50, 1.0), Color(0.34, 0.18, 0.44), -291.0, -1.0],   # 3619 SE Division St
	["REALLY GOOD STUFF", "VINTAGE", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), -278.0, -1.0],   # 3629 SE Division St
	["ARTIFACT", "CREATIVE RECYCLE", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), -274.0, 1.0],   # 3630 SE Division St
	["SOMEDAY", "BAR", "ring", Color(1.0, 0.56, 0.20), Color(0.30, 0.18, 0.09), -262.0, 1.0],   # 3634 SE Division St
	["COLLAGE", "CRAFT SUPPLIES", "", Color(0.75, 0.50, 1.0), Color(0.34, 0.18, 0.44), -249.0, -1.0],   # 3701 SE Division St
	["PINOLO GELATO", "GELATO", "cone", Color(1.0, 0.45, 0.65), Color(0.86, 0.32, 0.46), -237.0, -1.0],   # 3707 SE Division St
	["HARLOW", "CAFE & JUICE BAR", "ring", Color(1.0, 0.82, 0.50), Color(0.62, 0.10, 0.08), -225.0, -1.0],   # 3715 SE Division St
	["DIVISION DO IT BEST HARDWARE", "HARDWARE", "", Color(0.45, 0.85, 1.0), Color(0.07, 0.30, 0.45), -202.0, 1.0],   # 3734 SE Division St
	["LITTLE BIG BURGER", "BURGERS", "ring", Color(1.0, 0.82, 0.50), Color(0.62, 0.10, 0.08), -115.0, 1.0],   # 3810 SE Division St
	["TRAVEL FELIZ", "TRAVEL", "", Color(0.45, 0.85, 1.0), Color(0.07, 0.30, 0.45), -86.0, 1.0],   # 3836 SE Division St
	["TIBET A GIFT", "GIFTS", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), -70.0, 1.0],   # 3848 SE Division St
	["VILLAGE MERCHANTS", "CONSIGNMENT", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), 124.0, -1.0],   # 4035 SE Division St
	["SCKAVONE'S", "RESTAURANT", "ring", Color(1.0, 0.82, 0.50), Color(0.62, 0.10, 0.08), 159.0, 1.0],   # 4100 SE Division St
	["THE TROPICAL HUT", "FISH & REPTILES", "", Color(0.45, 1.0, 0.75), Color(0.12, 0.42, 0.40), 166.0, 1.0],   # 4106 SE Division St
	["CERTI-CLEAN", "DRY CLEANERS", "", Color(0.45, 0.85, 1.0), Color(0.07, 0.30, 0.45), 179.0, 1.0],   # 4118 SE Division St
	["MARINO ADRIATIC CAFE", "COFFEE", "ring", Color(1.0, 0.82, 0.50), Color(0.62, 0.10, 0.08), 196.0, -1.0],   # 4129 SE Division St
	["PORTLAND EYE CARE", "OPTOMETRY", "", Color(0.45, 0.85, 1.0), Color(0.07, 0.30, 0.45), 212.0, -1.0],   # 4133 SE Division St
	["DAVID SCHLICKER STAINED GLASS", "STUDIO", "", Color(0.75, 0.50, 1.0), Color(0.34, 0.18, 0.44), 354.0, 1.0],   # 4310 SE Division St
]
const SHOP_X_SLACK: float = 2.5            # OSM points may sit this far outside their building's frontage
const MIN_BAY: float = 3.6

const LINE_LABELS: Array[String] = ["75 CHÁVEZ", "14 HAWTHORNE", "15 BELMONT", "2 DIVISION", "15 STARK"]

var stats: Dictionary = {}
var prop_points: PackedVector3Array = PackedVector3Array()   # shelter, parklet, post, planter & corral bases

var _wd: WorldData
var _wx: WeatherLightingController

var _road_grid: Dictionary = {}     # Vector2i (32 m) -> Array of segment indices
var _segs: Array = []               # [Vector2 a, Vector2 b, float half_width, int street (-1 = side)]
var _bld_grid: Dictionary = {}      # Vector2i (32 m) -> Array of footprint dictionaries
var _rects: Array = []
var _keep_grid: Dictionary = {}     # Vector2i (8 m) -> Array of Vector3(x, z, radius)

var _g_pts: PackedVector2Array = PackedVector2Array()     # ground height queries
var _g_y: PackedFloat32Array = PackedFloat32Array()
var _r_pts: PackedVector2Array = PackedVector2Array()     # road-surface height queries
var _r_y: PackedFloat32Array = PackedFloat32Array()
var _footprints: PackedVector2Array = PackedVector2Array()  # every off-road ground sample, for the self-check

var _meshes: Dictionary = {}
var _mats: Dictionary = {}
var _glow_mats: Dictionary = {}
var _batches: Dictionary = {}
var _tier: int = TIER_STREET               # render tier that _inst() currently adds to
var _bulb_nodes: Array[MultiMeshInstance3D] = []

var _tick: float = 0.0
var _last_ramp: float = -1.0


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary) -> void:
	if wd == null or wx == null:
		push_warning("BelmontDivisionLife: WorldData / WeatherLightingController missing")
		return
	if _wd != null:
		return
	_wd = wd
	_wx = wx
	var t0: int = Time.get_ticks_msec()
	for key: String in ["storefronts", "awnings", "signs", "window_boxes", "parklets", "bistro_tables",
			"heat_lamps", "edison_bulbs", "stops", "shelters", "timetables", "rrfb_crossings", "rrfb_beacons",
			"murals", "planters", "bike_corrals", "bikes", "road_overlaps", "hero_skipped", "multimeshes", "instances"]:
		stats[key] = 0

	_build_roads()
	_collect_buildings(instances_dict)
	_collect_keepouts(instances_dict)
	_build_resources()

	# 1. Plan everything in 2D, then read all heights from the visible meshes in one pass.
	var facades: Array = _plan_facades()
	var stops: Array = _plan_stops(instances_dict)
	var parklets: Array = _plan_parklets(facades)
	var crossings: Array = _plan_rrfbs(instances_dict)
	var murals: Array = _plan_murals(instances_dict)
	var planters: Array = _plan_planters(murals)
	var corrals: Array = _plan_corrals()

	_g_y = _probe_heights(GROUND_MESHES, _g_pts)
	# One pass over the road GLB serves both the murals and the concrete footpaths it also contains.
	var road_y: PackedFloat32Array = _probe_heights(ROAD_MESHES, _g_pts + _r_pts)
	for i in range(_g_y.size()):
		_g_y[i] = maxf(_g_y[i], road_y[i])
	_r_y = road_y.slice(_g_y.size())
	_snap_facades(facades)

	# 2. Build.
	_tier = TIER_STREET
	_build_storefronts(facades)
	_build_stops(stops)
	_build_rrfbs(crossings)
	_build_murals(murals)
	_tier = TIER_DETAIL
	_build_parklets(parklets)
	_build_planters(planters)
	_build_corrals(corrals)
	_commit_batches()
	_apply_ramp(true)

	for p: Vector2 in _footprints:
		if _road_clearance(p, false) < 0.0:
			stats["road_overlaps"] += 1

	print("  BelmontDivisionLife: %d Division storefronts (%d awnings, %d signs, %d window boxes) | %d parklets, %d tables, %d heaters, %d Edison bulbs" % [
		stats["storefronts"], stats["awnings"], stats["signs"], stats["window_boxes"], stats["parklets"],
		stats["bistro_tables"], stats["heat_lamps"], stats["edison_bulbs"]])
	print("  BelmontDivisionLife: %d TriMet stops (%d shelters, %d timetables) | %d RRFB crossings (%d beacons) | %d murals, %d planters, %d corrals, %d bikes" % [
		stats["stops"], stats["shelters"], stats["timetables"], stats["rrfb_crossings"], stats["rrfb_beacons"],
		stats["murals"], stats["planters"], stats["bike_corrals"], stats["bikes"]])
	print("  BelmontDivisionLife: %d MultiMeshes, %d instances | %d awnings & storefronts kept off hero landmarks | %d of %d ground samples on asphalt | built in %d ms" % [
		stats["multimeshes"], stats["instances"], stats["hero_skipped"], stats["road_overlaps"], _footprints.size(), Time.get_ticks_msec() - t0])


func _process(delta: float) -> void:
	_tick += delta
	if _tick < RAMP_INTERVAL:
		return
	_tick = 0.0
	_apply_ramp(false)


func _apply_ramp(force: bool) -> void:
	if not is_instance_valid(_wx):
		return
	var k: float = clampf(_wx.night_factor, 0.0, 1.0)
	if not force and absf(k - _last_ramp) < 0.005:
		return
	_last_ramp = k
	for key: String in _glow_mats:
		var spec: Array = GLOW[key]
		var m: ShaderMaterial = _glow_mats[key]
		m.set_shader_parameter("energy", lerpf(spec[0], spec[1], k))
	var flash: ShaderMaterial = _mats.get("flash")
	if flash != null:
		flash.set_shader_parameter("energy", lerpf(2.5, 5.0, k))
	for node in _bulb_nodes:
		node.visible = k >= BULB_NIGHT_MIN


# =============================================================================
# ROADS, BUILDINGS, KEEP-OUTS
# =============================================================================

func _build_roads() -> void:
	var sets: Array = [[SEG_CHAVEZ, CHAVEZ], [SEG_HAWTHORNE, HAWTHORNE], [SEG_BELMONT, BELMONT],
			[SEG_DIVISION, DIVISION], [SEG_STARK, STARK], [SEG_SIDE, -1]]
	for entry: Array in sets:
		var data: Array = entry[0]
		for i in range(0, data.size(), 5):
			var a := Vector2(data[i], data[i + 1])
			var b := Vector2(data[i + 2], data[i + 3])
			var hw: float = data[i + 4]
			var idx: int = _segs.size()
			_segs.append([a, b, hw, entry[1]])
			var pad: float = hw + 16.0
			for cx in range(floori((minf(a.x, b.x) - pad) / 32.0), floori((maxf(a.x, b.x) + pad) / 32.0) + 1):
				for cz in range(floori((minf(a.y, b.y) - pad) / 32.0), floori((maxf(a.y, b.y) + pad) / 32.0) + 1):
					var key := Vector2i(cx, cz)
					if not _road_grid.has(key):
						_road_grid[key] = []
					_road_grid[key].append(idx)


## Smallest distance from p to any asphalt edge (negative = on the road). With `sidewalks` set, public
## streets are widened by that much so cross-street sidewalks stay clear too.
func _road_clearance(p: Vector2, sidewalks: bool, extra: float = 0.0) -> float:
	var best: float = 99.0
	for idx: int in _road_grid.get(Vector2i(floori(p.x / 32.0), floori(p.y / 32.0)), []):
		var s: Array = _segs[idx]
		var hw: float = s[2]
		var d: float = p.distance_to(Geometry2D.get_closest_point_to_segment(p, s[0], s[1])) - hw
		if sidewalks and hw > 3.0:
			d -= extra
		best = minf(best, d)
	return best


## Nearest point on one named street: {q, t (unit, pointing +x / +z), hw, d} or {} when none is near.
func _on_street(street: int, p: Vector2) -> Dictionary:
	var best: Dictionary = {}
	var best_d: float = 60.0
	for idx: int in _road_grid.get(Vector2i(floori(p.x / 32.0), floori(p.y / 32.0)), []):
		var s: Array = _segs[idx]
		if int(s[3]) != street:
			continue
		var a: Vector2 = s[0]
		var b: Vector2 = s[1]
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
		var d: float = p.distance_to(q)
		if d < best_d and a.distance_squared_to(b) > 0.25:
			best_d = d
			var t: Vector2 = (b - a).normalized()
			if (street == CHAVEZ and t.y < 0.0) or (street != CHAVEZ and t.x < 0.0):
				t = -t
			best = {"q": q, "t": t, "hw": float(s[2]), "d": d}
	return best


## Centerline of an east-west street at world x.
func _line_at_x(street: int, x: float) -> Dictionary:
	for s: Array in _segs:
		if int(s[3]) != street:
			continue
		var a: Vector2 = s[0]
		var b: Vector2 = s[1]
		if x < minf(a.x, b.x) or x > maxf(a.x, b.x) or absf(b.x - a.x) < 0.5:
			continue
		var t: Vector2 = (b - a).normalized()
		if t.x < 0.0:
			t = -t
		return {"q": Vector2(x, lerpf(a.y, b.y, (x - a.x) / (b.x - a.x))), "t": t, "hw": float(s[2])}
	return {}


func _collect_buildings(inst: Dictionary) -> void:
	# building_obbs: [gx, gz, lu, lv, yaw, y0, y1]; walkin_colliders: [..., y0, y_eave, y_peak]
	for key: String in ["building_obbs", "walkin_colliders"]:
		for b: Array in inst.get(key, []):
			var c := Vector2(float(b[0]), float(b[1]))
			if c.x < -1250.0 or c.x > 1150.0 or c.y < -1150.0 or c.y > 1250.0:
				continue
			var yaw: float = float(b[4])
			var r: Dictionary = {
				"c": c,
				"u": Vector2(cos(yaw), -sin(yaw)),
				"v": Vector2(sin(yaw), cos(yaw)),
				"hu": float(b[2]) * 0.5,
				"hv": float(b[3]) * 0.5,
				"top": float(b[6]) - (0.9 if key == "building_obbs" else 0.0),   # OBB y1 includes roof rise
			}
			_rects.append(r)
			var rad: float = Vector2(r["hu"], r["hv"]).length() + 2.0
			for cx in range(floori((c.x - rad) / 32.0), floori((c.x + rad) / 32.0) + 1):
				for cz in range(floori((c.y - rad) / 32.0), floori((c.y + rad) / 32.0) + 1):
					var k := Vector2i(cx, cz)
					if not _bld_grid.has(k):
						_bld_grid[k] = []
					_bld_grid[k].append(r)


func _in_building(p: Vector2, margin: float = 0.0) -> bool:
	for r: Dictionary in _bld_grid.get(Vector2i(floori(p.x / 32.0), floori(p.y / 32.0)), []):
		var d: Vector2 = p - (r["c"] as Vector2)
		if absf(d.dot(r["u"])) < float(r["hu"]) + margin and absf(d.dot(r["v"])) < float(r["hv"]) + margin:
			return true
	return false


func _keep(p: Vector2, radius: float) -> void:
	var key := Vector2i(floori(p.x / 8.0), floori(p.y / 8.0))
	if not _keep_grid.has(key):
		_keep_grid[key] = []
	_keep_grid[key].append(Vector3(p.x, p.y, radius))


func _blocked(p: Vector2, radius: float) -> bool:
	var cx: int = floori(p.x / 8.0)
	var cz: int = floori(p.y / 8.0)
	for i in range(-1, 2):
		for j in range(-1, 2):
			for k: Vector3 in _keep_grid.get(Vector2i(cx + i, cz + j), []):
				if p.distance_to(Vector2(k.x, k.y)) < k.z + radius:
					return true
	return false


func _collect_keepouts(inst: Dictionary) -> void:
	var radii: Dictionary = {
		"conifers": 0.6, "broadleaves": 0.45, "streetlights": 0.3, "power_poles": 0.3, "signals": 0.6,
		"hydrants_3d": 0.5, "trimet_poles": 0.25, "signs_stop": 0.25, "signs_speed20": 0.25,
		"signs_pedbike": 0.25, "signs_streetname": 0.25, "bike_racks": 0.6, "bushes": 0.5,
		"hedges_boxwood": 0.8, "hedges_arborvitae": 0.6, "fences_picket_red": 0.8, "fences_cedar_wire": 0.8,
		"fences_cedar": 0.8, "fences_chainlink": 0.8, "retaining_walls": 0.8,
	}
	for key: String in radii:
		for p: Array in inst.get(key, []):
			_keep(Vector2(float(p[0]), float(p[2])), radii[key])
	var path: String = "res://data/living_city_props.json"
	if FileAccess.file_exists(path):
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
		if parsed is Dictionary:
			for key: String in parsed:
				for p: Array in parsed[key]:
					_keep(Vector2(float(p[0]), float(p[2])), 1.0 if key == "cafe_table_umbrella" else 0.5)
	# Hawthorne/Belmont cafe patios, A-frames and cabinets from the sibling nightlife node.
	if get_parent() != null:
		for sib: Node in get_parent().get_children():
			if sib is HawthorneBelmontNightlife:
				for p3: Vector3 in (sib as HawthorneBelmontNightlife).prop_points:
					_keep(Vector2(p3.x, p3.z), 0.5)
	# The hand-placed Station 9 shelter in main.gd.
	_keep(Vector2(_wd.chavez_x + 7.35 + 1.5, 13.5), 2.0)
	# Reserve the 12 dedicated V16 TriMet FX2-Division BRT station platforms so parklets/planters/corrals never overlap them.
	if ResourceLoader.exists("res://assets_v4/v16_hero_div_fx2_stations.glb"):
		for fx2_pt: Vector2 in [
			Vector2(-1855.6, 651.8), Vector2(-1866.0, 638.7),
			Vector2(-1315.0, 651.9), Vector2(-1372.7, 641.8),
			Vector2(-940.4, 653.1),  Vector2(-945.0, 643.7),
			Vector2(-536.0, 653.5),  Vector2(-598.0, 645.7),
			Vector2(25.6, 656.3),    Vector2(-52.4, 643.3),
			Vector2(988.5, 596.2),   Vector2(947.3, 584.7),
		]:
			for dx: float in [-8.0, -4.0, 0.0, 4.0, 8.0]:
				_keep(Vector2(fx2_pt.x + dx, fx2_pt.y), 2.6)


## World XZ bounds of a length x depth rectangle (length along t, centred on c).
func _area(c: Vector2, t: Vector2, n: Vector2, length: float, depth: float) -> Rect2:
	var half: Vector2 = (t * length * 0.5).abs() + (n * depth * 0.5).abs()
	return Rect2(c - half, half * 2.0)


## True when a len x depth rectangle (len along t, centred on c) is free of hero landmarks, asphalt, buildings and props.
func _rect_free(c: Vector2, t: Vector2, n: Vector2, length: float, depth: float, side_margin: float,
		bld_margin: float = 0.15, prop_radius: float = 0.35) -> bool:
	if HawthorneBelmontNightlife.hero_blocks(_area(c, t, n, length, depth)):
		return false
	var nu: int = maxi(1, ceili(length / 0.8))
	var nv: int = maxi(1, ceili(depth / 0.8))
	for i in range(nu + 1):
		for j in range(nv + 1):
			var p: Vector2 = c + t * (length * (float(i) / nu - 0.5)) + n * (depth * (float(j) / nv - 0.5))
			if _road_clearance(p, true, side_margin) < 0.05 or _in_building(p, bld_margin) or _blocked(p, prop_radius):
				return false
	return true


func _claim_rect(c: Vector2, t: Vector2, n: Vector2, length: float, depth: float) -> void:
	var nu: int = maxi(1, ceili(length / 0.8))
	for i in range(nu + 1):
		for j in range(3):
			var p: Vector2 = c + t * (length * (float(i) / nu - 0.5)) + n * (depth * (float(j) * 0.5 - 0.5))
			_footprints.append(p)
			_keep(p, 0.35)
	prop_points.append(Vector3(c.x, _wd.sample_height(c.x, c.y), c.y))


func _ask(p: Vector2) -> int:
	_g_pts.append(p)
	return _g_pts.size() - 1


func _gy(i: int) -> float:
	var p: Vector2 = _g_pts[i]
	var h: float = _wd.sample_height(p.x, p.y)
	var y: float = _g_y[i]
	return y if absf(y - h) < 2.0 else h


# =============================================================================
# PLANNING
# =============================================================================

func _plan_facades() -> Array:
	var out: Array = []
	var fronts: Array = []
	for side: float in [-1.0, 1.0]:        # -1 = north side of Division, +1 = south side
		var cands: Array = []
		for r: Dictionary in _rects:
			var c: Vector2 = r["c"]
			if c.x < DIV_X_MIN - 20.0 or c.x > DIV_X_MAX + 20.0 or c.y < 560.0 or c.y > 690.0:
				continue
			var u: Vector2 = r["u"]
			var v: Vector2 = r["v"]
			var n := Vector2.ZERO
			var half: float = 0.0
			var width: float = 0.0
			for face: Array in [[u, r["hu"], r["hv"]], [-u, r["hu"], r["hv"]], [v, r["hv"], r["hu"]], [-v, r["hv"], r["hu"]]]:
				var fn: Vector2 = face[0]
				if fn.y * -side > 0.88:
					n = fn
					half = float(face[1])
					width = float(face[2]) * 2.0
			if n == Vector2.ZERO or width < 4.5:
				continue
			var fc: Vector2 = c + n * half
			if fc.x < DIV_X_MIN or fc.x > DIV_X_MAX:
				continue
			var line: Dictionary = _on_street(DIVISION, fc)
			if line.is_empty():
				continue
			var q: Vector2 = line["q"]
			var gap: float = (fc.y - q.y) * side
			if gap < 7.0 or gap > 20.0:
				continue
			if absf(fc.x - _chavez_x(fc.y)) < 13.0 + minf(width, 9.0) * 0.5:
				continue
			if _in_building(fc + n * 1.3) or float(r["top"]) - _wd.sample_height(fc.x, fc.y) < 2.8:
				continue
			cands.append({"pos": fc, "n": n, "width": width, "gap": gap, "side": side, "top": float(r["top"])})
		cands.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["gap"] < b["gap"])
		var taken: Array[Vector2] = []
		for f: Dictionary in cands:
			var fp: Vector2 = f["pos"]
			var hw: float = minf(float(f["width"]), 9.0) * 0.5
			var clash: bool = false
			for iv: Vector2 in taken:
				if minf(fp.x + hw, iv.y) - maxf(fp.x - hw, iv.x) > 0.5:
					clash = true
					break
			if clash:
				continue
			taken.append(Vector2(fp.x - hw, fp.x + hw))
			fronts.append(f)
	out = _assign_shops(fronts)
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return (a["pos"] as Vector2).x < (b["pos"] as Vector2).x)
	return out


## Splits building fronts into one bay per verified shop that stands there; fronts without a shop are dropped.
func _assign_shops(fronts: Array) -> Array:
	var by_front: Dictionary = {}              # front index -> Array of SHOPS rows, west to east
	for shop: Array in SHOPS:
		var best: int = -1
		var best_d: float = SHOP_X_SLACK
		for i in range(fronts.size()):
			var f: Dictionary = fronts[i]
			if float(f["side"]) != float(shop[6]):
				continue
			var d: float = maxf(0.0, absf((f["pos"] as Vector2).x - float(shop[5])) - float(f["width"]) * 0.5)
			if d < best_d:
				best_d = d
				best = i
		if best >= 0:
			if not by_front.has(best):
				by_front[best] = []
			by_front[best].append(shop)
	var out: Array = []
	for i: int in by_front:
		var f: Dictionary = fronts[i]
		var fp: Vector2 = f["pos"]
		var n: Vector2 = f["n"]
		var t := Vector2(absf(n.y), -n.x * signf(n.y))      # along the wall, pointing east
		var half: float = float(f["width"]) * 0.5
		var shops: Array = by_front[i]
		shops.sort_custom(func(a: Array, b: Array) -> bool: return float(a[5]) < float(b[5]))
		var at: Array[float] = []
		for shop: Array in shops:
			at.append(clampf((float(shop[5]) - fp.x) / maxf(t.x, 0.1), -half, half))
		for k in range(shops.size()):
			var lo: float = -half if k == 0 else (at[k - 1] + at[k]) * 0.5
			var hi: float = half if k == shops.size() - 1 else (at[k] + at[k + 1]) * 0.5
			var w: float = minf(hi - lo, 9.0)
			if w < MIN_BAY:
				continue
			var bay_pos: Vector2 = fp + t * clampf(at[k], lo + w * 0.5, hi - w * 0.5)
			if _in_v16_hero(bay_pos):
				stats["hero_skipped"] += 1
				continue
			var bay: Dictionary = f.duplicate()
			bay["pos"] = bay_pos
			bay["width"] = w
			bay["shop"] = shops[k]
			bay["gq"] = _ask(bay_pos + n * 0.8)
			out.append(bay)
	return out


func _in_v16_hero(p: Vector2) -> bool:
	return HawthorneBelmontNightlife.hero_blocks(HawthorneBelmontNightlife.footprint(p, 0.9))      # 2.4 m in all


func _chavez_x(z: float) -> float:
	var line: Dictionary = _on_street(CHAVEZ, Vector2(_wd.chavez_x, z))
	if line.is_empty():
		return _wd.chavez_x
	return (line["q"] as Vector2).x


func _plan_stops(inst: Dictionary) -> Array:
	var has_fx2_hero: bool = ResourceLoader.exists("res://assets_v4/v16_hero_div_fx2_stations.glb")
	var fx2_pts: Array[Vector2] = [
		Vector2(-1855.6, 651.8), Vector2(-1866.0, 638.7),
		Vector2(-1315.0, 651.9), Vector2(-1372.7, 641.8),
		Vector2(-940.4, 653.1),  Vector2(-945.0, 643.7),
		Vector2(-536.0, 653.5),  Vector2(-598.0, 645.7),
		Vector2(25.6, 656.3),    Vector2(-52.4, 643.3),
		Vector2(988.5, 596.2),   Vector2(947.3, 584.7),
	]
	var found: Array = []
	for s: Array in inst.get("trimet_stops", []):
		var p := Vector2(float(s[0]), float(s[2]))
		var best: Dictionary = {}
		for street in range(5):
			var line: Dictionary = _on_street(street, p)
			if not line.is_empty() and float(line["d"]) < 16.0 and (best.is_empty() or float(line["d"]) < float(best["d"])):
				best = line
				best["street"] = street
		if best.is_empty():
			continue
		if has_fx2_hero and int(best["street"]) == DIVISION:
			var skip_fx2 := false
			for fp: Vector2 in fx2_pts:
				if p.distance_to(fp) < 28.0:
					skip_fx2 = true
					break
			if skip_fx2:
				continue
		best["pos"] = p
		found.append(best)
	found.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return (a["pos"] as Vector2).length_squared() < (b["pos"] as Vector2).length_squared())
	found.resize(mini(found.size(), STOP_COUNT))

	var slides: Array[float] = [0.0, 3.0, -3.0, 6.0, -6.0, 9.0, -9.0, 12.0, -12.0, 16.0, -16.0]
	for st: Dictionary in found:
		stats["stops"] += 1
		var street: int = st["street"]
		var t0: Vector2 = st["t"]
		var side: float = 1.0 if ((st["pos"] as Vector2) - (st["q"] as Vector2)).dot(Vector2(-t0.y, t0.x)) >= 0.0 else -1.0
		var anchor: float = 0.0
		for s: float in slides:
			var f: Dictionary = _kerb_frame(street, (st["q"] as Vector2) + t0 * s, side)
			if f.is_empty():
				continue
			var t: Vector2 = f["t"]
			var n: Vector2 = f["n"]
			var c: Vector2 = (f["q"] as Vector2) + n * (float(f["hw"]) + 2.38)
			if _rect_free(c, t, n, 2.9, 1.75, 1.45, 0.05, 0.2):
				_claim_rect(c, t, n, 2.8, 1.65)
				st["shelter"] = {"c": c, "t": t, "n": n, "gq": _ask(c)}
				anchor = s
				break
		# Timetable box: beside the shelter, or on the kerb strip where the frontage is too tight.
		for off: float in [1.9, 1.2, 0.85]:
			if st.has("box"):
				break
			for ds: float in [2.1, -2.1, 3.5, -3.5, 5.0, -5.0, 8.0, -8.0, 11.0, -11.0]:
				var f: Dictionary = _kerb_frame(street, (st["q"] as Vector2) + t0 * (anchor + ds), side)
				if f.is_empty():
					continue
				var t: Vector2 = f["t"]
				var n: Vector2 = f["n"]
				var c: Vector2 = (f["q"] as Vector2) + n * (float(f["hw"]) + off)
				if _rect_free(c, t, n, 0.2, 0.6, 0.6, 0.05, 0.1):
					_claim_rect(c, t, n, 0.16, 0.6)
					st["box"] = {"c": c, "t": t, "n": n, "gq": _ask(c)}
					break
	return found


func _kerb_frame(street: int, p: Vector2, side: float) -> Dictionary:
	var line: Dictionary = _on_street(street, p)
	if line.is_empty():
		return {}
	var t: Vector2 = line["t"]
	line["n"] = Vector2(-t.y, t.x) * side      # unit normal, away from the road
	return line


func _plan_parklets(facades: Array) -> Array:
	var cands: Array = []
	var x: float = DIV_X_MIN
	while x <= DIV_X_MAX:
		var line: Dictionary = _line_at_x(DIVISION, x)
		if not line.is_empty() and absf(x - _chavez_x((line["q"] as Vector2).y)) > 18.0:
			for side: float in [-1.0, 1.0]:
				var t: Vector2 = line["t"]
				var n: Vector2 = Vector2(-t.y, t.x) * side
				var c: Vector2 = (line["q"] as Vector2) + n * (PARKLET_INNER + PARKLET_DEPTH * 0.5)
				var score: float = 99.0
				for f: Dictionary in facades:
					if float(f["side"]) == side:
						score = minf(score, absf((f["pos"] as Vector2).x - x))
				cands.append({"c": c, "t": t, "n": n, "side": side, "score": score})
		x += 1.0
	cands.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		if not is_equal_approx(a["score"], b["score"]):
			return a["score"] < b["score"]
		return (a["c"] as Vector2).x < (b["c"] as Vector2).x)

	var out: Array = []
	for spacing: float in [24.0, 14.0, 8.0]:
		for p: Dictionary in cands:
			if out.size() >= PARKLET_COUNT:
				break
			var c: Vector2 = p["c"]
			var near: bool = false
			for o: Dictionary in out:
				var same: bool = float(o["side"]) == float(p["side"])
				if c.distance_to(o["c"]) < (spacing if same else spacing * 0.5):
					near = true
					break
			var t: Vector2 = p["t"]
			var n: Vector2 = p["n"]
			if near or not _rect_free(c, t, n, PARKLET_LEN, PARKLET_DEPTH, 3.1, 0.2, 0.4):
				continue
			_claim_rect(c, t, n, PARKLET_LEN, PARKLET_DEPTH)
			var q: Array[int] = []
			for sx: float in [-0.5, 0.0, 0.5]:
				for sz: float in [-0.5, 0.5]:
					q.append(_ask(c + t * (PARKLET_LEN * sx) + n * (PARKLET_DEPTH * sz)))
			p["gq"] = q
			p["walk"] = _ask(c - n * (PARKLET_DEPTH * 0.5 + 0.7))
			out.append(p)
	return out


## Intersections of one corridor with public side streets: [{pos, cross_hw}].
func _junctions(street: int, x_min: float, x_max: float) -> Array:
	var out: Array = []
	for a: Array in _segs:
		if int(a[3]) != -1 or float(a[2]) < 4.0:
			continue
		var a0: Vector2 = a[0]
		var a1: Vector2 = a[1]
		if maxf(a0.x, a1.x) < x_min or minf(a0.x, a1.x) > x_max or a0.distance_to(a1) < 0.5:
			continue
		var ext: Vector2 = (a1 - a0).normalized() * 1.5
		for idx: int in _road_grid.get(Vector2i(floori((a0.x + a1.x) / 64.0), floori((a0.y + a1.y) / 64.0)), []):
			var b: Array = _segs[idx]
			if int(b[3]) != street:
				continue
			var hit: Variant = Geometry2D.segment_intersects_segment(a0 - ext, a1 + ext, b[0], b[1])
			if hit == null:
				continue
			var p: Vector2 = hit
			if p.x < x_min or p.x > x_max:
				continue
			var dup: bool = false
			for o: Dictionary in out:
				if p.distance_to(o["pos"]) < 25.0:
					dup = true
					break
			if not dup:
				out.append({"pos": p, "cross_hw": float(a[2])})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return (a["pos"] as Vector2).length_squared() < (b["pos"] as Vector2).length_squared())
	return out


func _unsignalised(p: Vector2, inst: Dictionary) -> bool:
	if absf(p.x - _chavez_x(p.y)) < 40.0:
		return false
	for s: Array in inst.get("signals", []):
		if p.distance_to(Vector2(float(s[0]), float(s[2]))) < 40.0:
			return false
	return true


func _spaced(p: Vector2, list: Array, gap: float) -> bool:
	for o: Dictionary in list:
		if p.distance_to(o["pos"]) < gap:
			return false
	return true


func _plan_rrfbs(inst: Dictionary) -> Array:
	var out: Array = []
	for street: int in [HAWTHORNE, BELMONT, DIVISION]:
		var picked: Array = []
		for j: Dictionary in _junctions(street, -700.0, 560.0):
			if picked.size() >= 4:
				break
			var p: Vector2 = j["pos"]
			if not _unsignalised(p, inst) or not _spaced(p, picked, 120.0):
				continue
			var reach: float = float(j["cross_hw"]) + 1.4
			for s: float in [-reach, reach, -reach - 1.5, reach + 1.5, -reach - 3.0, reach + 3.0]:
				var posts: Array = []
				for side: float in [-1.0, 1.0]:
					var f: Dictionary = _kerb_frame(street, p + Vector2(s, 0.0), side)
					if f.is_empty():
						continue
					for off: float in [0.95, 0.75, 1.25]:
						var c: Vector2 = (f["q"] as Vector2) + (f["n"] as Vector2) * (float(f["hw"]) + off)
						if _road_clearance(c, false) > 0.6 and not _in_building(c, 0.2) and not _blocked(c, 0.15) \
								and not HawthorneBelmontNightlife.hero_blocks(HawthorneBelmontNightlife.footprint(c, 0.35)):
							posts.append({"c": c, "t": f["t"], "n": f["n"]})
							break
				if posts.size() == 2:
					for post: Dictionary in posts:
						_claim_rect(post["c"], post["t"], post["n"], 0.16, 0.16)
						post["gq"] = _ask(post["c"])
					j["posts"] = posts
					picked.append(j)
					break
		out.append_array(picked)
	return out


func _plan_murals(inst: Dictionary) -> Array:
	var out: Array = []
	for spec: Array in [[STARK, 3], [BELMONT, 3]]:      # [street, murals]
		var picked: int = 0
		for j: Dictionary in _junctions(spec[0], -1050.0, 900.0):
			if picked >= int(spec[1]):
				break
			var p: Vector2 = j["pos"]
			if int(spec[0]) == BELMONT and p.x > -230.0 and p.x < 130.0:
				continue    # "outer" Belmont only
			if not _unsignalised(p, inst) or not _spaced(p, out, 130.0):
				continue
			j["street"] = spec[0]
			var radius: float = minf(float(j["cross_hw"]) - 0.35, 4.3)
			j["radius"] = radius
			var q: Array[int] = []
			for ring in range(7):
				for s in range(48):
					var a: float = TAU * s / 48.0
					_r_pts.append(p + Vector2(cos(a), sin(a)) * (radius * ring / 6.0))
					q.append(_r_pts.size() - 1)
			j["rq"] = q
			out.append(j)
			picked += 1
	return out


func _plan_planters(murals: Array) -> Array:
	var out: Array = []
	for m: Dictionary in murals:
		var line: Dictionary = _on_street(m["street"], m["pos"])
		if line.is_empty():
			continue
		var t: Vector2 = line["t"]
		var perp := Vector2(-t.y, t.x)
		for sx: float in [-1.0, 1.0]:
			for sz: float in [-1.0, 1.0]:
				for extra: float in [1.4, 2.4, 3.6]:
					var c: Vector2 = (m["pos"] as Vector2) + t * sx * (float(m["cross_hw"]) + extra) + perp * sz * (float(line["hw"]) + 1.1)
					if _rect_free(c, t, perp * sz, 1.3, 0.55, 0.5, 0.15, 0.15):
						_claim_rect(c, t, perp * sz, 1.2, 0.5)
						out.append({"c": c, "t": t, "n": perp * sz, "gq": _ask(c), "hue": out.size()})
						break
	return out


func _plan_corrals() -> Array:
	var out: Array = []
	for street: int in [STARK, BELMONT]:
		var cands: Array = []
		var x: float = -800.0
		while x <= 650.0:
			var line: Dictionary = _line_at_x(street, x)
			x += 6.0
			if line.is_empty() or (street == BELMONT and x > -230.0 and x < 130.0):
				continue
			for side: float in [-1.0, 1.0]:
				var t: Vector2 = line["t"]
				var n: Vector2 = Vector2(-t.y, t.x) * side
				var c: Vector2 = (line["q"] as Vector2) + n * (float(line["hw"]) + 3.95)
				cands.append({"pos": c, "t": t, "n": n})
		cands.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
			return (a["pos"] as Vector2).length_squared() < (b["pos"] as Vector2).length_squared())
		var picked: Array = []
		for k: Dictionary in cands:
			if picked.size() >= 6:
				break
			var c: Vector2 = k["pos"]
			var n: Vector2 = k["n"]
			if not _spaced(c, picked, 55.0) or not _rect_free(c, k["t"], n, 2.6, 1.3, 1.5, 0.15, 0.3):
				continue
			var fronts: bool = false      # only where there is a building to serve
			for d: float in [3.0, 6.0, 9.0, 12.0]:
				if _in_building(c + n * d):
					fronts = true
					break
			if not fronts:
				continue
			_claim_rect(c, k["t"], n, 2.5, 1.2)
			k["gq"] = _ask(c)
			picked.append(k)
		out.append_array(picked)
	return out


# =============================================================================
# MESH PROBES
# =============================================================================

## Triangle soup, in world space, of every mesh in a GLB whose bounds reach one of `points`.
func _faces_of(path: String, points: PackedVector2Array) -> Array:
	var out: Array = []
	if not ResourceLoader.exists(path):
		return out
	var packed: PackedScene = load(path) as PackedScene
	if packed == null:
		return out
	var root: Node = packed.instantiate()
	var stack: Array = [[root, Transform3D.IDENTITY]]
	while not stack.is_empty():
		var item: Array = stack.pop_back()
		var node: Node = item[0]
		var xf: Transform3D = item[1]
		if node is Node3D:
			xf = xf * (node as Node3D).transform
		if node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
			var mesh: Mesh = (node as MeshInstance3D).mesh
			var box: AABB = xf * mesh.get_aabb()
			var reach := Rect2(box.position.x, box.position.z, box.size.x, box.size.z).grow(4.0)
			for p: Vector2 in points:
				if not reach.has_point(p):
					continue
				var faces: PackedVector3Array = mesh.get_faces()
				if not xf.is_equal_approx(Transform3D.IDENTITY):
					faces = xf * faces
				out.append(faces)
				break
		for child: Node in node.get_children():
			stack.append([child, xf])
	root.free()
	return out


## Coarse 16 m "is anything asked near here" bitmap, so most triangles are rejected after one lookup.
## `ring` x 16 m must cover the longest triangle edge that matters (first vertex is the only one tested).
func _hot_map(points: PackedVector2Array, ring: int) -> PackedByteArray:
	var hot := PackedByteArray()
	hot.resize(256 * 256)
	for p: Vector2 in points:
		var cx: int = floori(p.x / 16.0) + 128
		var cz: int = floori(p.y / 16.0) + 128
		for i in range(maxi(cx - ring, 0), mini(cx + ring + 1, 256)):
			for j in range(maxi(cz - ring, 0), mini(cz + ring + 1, 256)):
				hot[j * 256 + i] = 1
	return hot


## Highest upward-facing surface of the given meshes under each point (-1e9 where there is none).
func _probe_heights(paths: Array[String], points: PackedVector2Array) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	out.resize(points.size())
	out.fill(-1e9)
	if points.is_empty():
		return out
	var cells: Dictionary = {}
	for i in range(points.size()):
		var key := Vector2i(floori(points[i].x / 4.0), floori(points[i].y / 4.0))
		if not cells.has(key):
			cells[key] = []
		cells[key].append(i)
	var hot: PackedByteArray = _hot_map(points, 2)      # ground and road edges are < 28 m
	for path: String in paths:
		for faces: PackedVector3Array in _faces_of(path, points):
			for f in range(0, faces.size() - 2, 3):
				var a: Vector3 = faces[f]
				var hx: int = clampi(floori(a.x / 16.0) + 128, 0, 255)
				var hz: int = clampi(floori(a.z / 16.0) + 128, 0, 255)
				if hot[hz * 256 + hx] == 0:
					continue
				var b: Vector3 = faces[f + 1]
				var c: Vector3 = faces[f + 2]
				var den: float = (b.z - c.z) * (a.x - c.x) + (c.x - b.x) * (a.z - c.z)
				if absf(den) < 1e-6:
					continue
				for cx in range(floori(minf(a.x, minf(b.x, c.x)) / 4.0), floori(maxf(a.x, maxf(b.x, c.x)) / 4.0) + 1):
					for cz in range(floori(minf(a.z, minf(b.z, c.z)) / 4.0), floori(maxf(a.z, maxf(b.z, c.z)) / 4.0) + 1):
						for i: int in cells.get(Vector2i(cx, cz), []):
							var p: Vector2 = points[i]
							var l1: float = ((b.z - c.z) * (p.x - c.x) + (c.x - b.x) * (p.y - c.z)) / den
							var l2: float = ((c.z - a.z) * (p.x - c.x) + (a.x - c.x) * (p.y - c.z)) / den
							if l1 < -0.001 or l2 < -0.001 or l1 + l2 > 1.001:
								continue
							var y: float = l1 * a.y + l2 * b.y + (1.0 - l1 - l2) * c.y
							if y > out[i]:
								out[i] = y
	return out


## Move each storefront onto the wall that is really there (footprint boxes overshoot L-shapes).
func _snap_facades(facades: Array) -> void:
	var rays: Array = []          # [origin, direction, height, best_t, top of the wall hit]
	var cells: Dictionary = {}
	var origins := PackedVector2Array()
	var y_lo: float = 1e9
	var y_hi: float = -1e9
	for f: Dictionary in facades:
		var n: Vector2 = f["n"]
		var t := Vector2(n.y, -n.x)
		var h: float = _gy(f["gq"]) + 1.8
		f["rays"] = rays.size()
		f["rays_h"] = h
		for s: float in [-0.3, 0.0, 0.3]:
			var o: Vector2 = (f["pos"] as Vector2) + t * (minf(float(f["width"]), 9.0) * s) + n * 3.0
			for d in range(0, 12):
				var q: Vector2 = o - n * float(d)
				var key := Vector2i(floori(q.x / 4.0), floori(q.y / 4.0))
				if not cells.has(key):
					cells[key] = {}
				cells[key][rays.size()] = true
			origins.append(o)
			rays.append([o, -n, h, 99.0, -1e9])
			y_lo = minf(y_lo, h)
			y_hi = maxf(y_hi, h)
	if rays.is_empty():
		return
	var hot: PackedByteArray = _hot_map(origins, 3)
	for path: String in WALL_MESHES:
		for faces: PackedVector3Array in _faces_of(path, origins):
			for i in range(0, faces.size() - 2, 3):
				var a: Vector3 = faces[i]
				var hx: int = clampi(floori(a.x / 16.0) + 128, 0, 255)
				var hz: int = clampi(floori(a.z / 16.0) + 128, 0, 255)
				if hot[hz * 256 + hx] == 0:
					continue
				var b: Vector3 = faces[i + 1]
				var c: Vector3 = faces[i + 2]
				var lo: float = minf(a.y, minf(b.y, c.y))
				var hi: float = maxf(a.y, maxf(b.y, c.y))
				if lo > y_hi or hi < y_lo or hi - lo < 0.5:
					continue
				var seen: Dictionary = {}
				for cx in range(floori(minf(a.x, minf(b.x, c.x)) / 4.0), floori(maxf(a.x, maxf(b.x, c.x)) / 4.0) + 1):
					for cz in range(floori(minf(a.z, minf(b.z, c.z)) / 4.0), floori(maxf(a.z, maxf(b.z, c.z)) / 4.0) + 1):
						for r: int in cells.get(Vector2i(cx, cz), {}):
							seen[r] = true
				for r: int in seen:
					var ray: Array = rays[r]
					var h: float = ray[2]
					if h < lo or h > hi:
						continue
					var cut := PackedVector2Array()
					for edge: Array in [[a, b], [b, c], [c, a]]:
						var e0: Vector3 = edge[0]
						var e1: Vector3 = edge[1]
						if (e0.y - h) * (e1.y - h) <= 0.0 and absf(e1.y - e0.y) > 1e-5:
							var k: float = (h - e0.y) / (e1.y - e0.y)
							cut.append(Vector2(lerpf(e0.x, e1.x, k), lerpf(e0.z, e1.z, k)))
					if cut.size() < 2:
						continue
					var o: Vector2 = ray[0]
					var d: Vector2 = ray[1]
					var e: Vector2 = cut[cut.size() - 1] - cut[0]
					var den: float = d.cross(e)
					if absf(den) < 1e-6:
						continue
					var tt: float = (cut[0] - o).cross(e) / den
					var u: float = (cut[0] - o).cross(d) / den
					if tt >= 0.0 and tt < float(ray[3]) and u >= -0.01 and u <= 1.01:
						ray[3] = tt
						ray[4] = hi

	var kept: Array = []
	for f: Dictionary in facades:
		var i0: int = f["rays"]
		var ts: Array[float] = [rays[i0][3], rays[i0 + 1][3], rays[i0 + 2][3]]
		var near: float = minf(ts[0], minf(ts[1], ts[2]))
		var far: float = maxf(ts[0], maxf(ts[1], ts[2]))
		if far > 11.0 or far - near > 0.9:
			continue     # no continuous wall here
		var n: Vector2 = f["n"]
		var gap: float = float(f["gap"]) + (3.0 - near) * absf(n.y)
		if gap < 7.0:
			continue
		f["pos"] = (f["pos"] as Vector2) + n * (3.0 - near)
		f["gap"] = gap
		# Footprint tops include roof rise; hang signs from the real wall instead.
		f["top"] = minf(float(f["top"]), minf(float(rays[i0][4]), minf(float(rays[i0 + 1][4]), float(rays[i0 + 2][4]))))
		if float(f["top"]) - (float(f["rays_h"]) - 1.8) < 3.1:
			continue
		kept.append(f)
	facades.clear()
	facades.append_array(kept)


# =============================================================================
# RESOURCES & BATCHING
# =============================================================================

func _build_resources() -> void:
	var box := BoxMesh.new()
	box.size = Vector3.ONE
	_meshes["box"] = box
	for spec: Array in [["cyl", 0.5, 0.5, 10], ["cone", 0.5, 0.0, 10], ["tri", 0.5, 0.5, 3]]:
		var m := CylinderMesh.new()
		m.bottom_radius = spec[1]
		m.top_radius = spec[2]
		m.height = 1.0
		m.radial_segments = spec[3]
		m.rings = 1
		_meshes[spec[0]] = m
	var ball := SphereMesh.new()
	ball.radius = 0.5
	ball.height = 1.0
	ball.radial_segments = 8
	ball.rings = 4
	_meshes["ball"] = ball
	var torus := TorusMesh.new()
	torus.inner_radius = 0.42
	torus.outer_radius = 0.5
	torus.rings = 16
	torus.ring_segments = 5
	_meshes["torus"] = torus

	var paint := StandardMaterial3D.new()
	paint.vertex_color_use_as_albedo = true
	paint.vertex_color_is_srgb = true
	paint.roughness = 0.8
	_mats["paint"] = paint

	var glow := Shader.new()
	glow.code = """
shader_type spatial;
uniform float energy = 0.5;
uniform float albedo_factor = 0.4;
void fragment() {
	vec3 c = pow(COLOR.rgb, vec3(2.2));
	ALBEDO = c * albedo_factor;
	EMISSION = c * energy;
	ROUGHNESS = 0.35;
}
"""
	for key: String in GLOW:
		var m := ShaderMaterial.new()
		m.shader = glow
		m.set_shader_parameter("albedo_factor", GLOW[key][2])
		_glow_mats[key] = m
		_mats[key] = m

	# RRFB: the two bars alternate, each giving a double blink (under 3 flashes per second).
	var flash := Shader.new()
	flash.code = """
shader_type spatial;
uniform float energy = 3.0;
varying float v_phase;
void vertex() {
	v_phase = INSTANCE_CUSTOM.r;
}
void fragment() {
	float cyc = fract(TIME * 1.2 + v_phase * 0.5);
	float on = step(cyc, 0.5) * step(fract(cyc * 4.0), 0.6);
	vec3 c = pow(COLOR.rgb, vec3(2.2));
	ALBEDO = c * 0.25;
	EMISSION = c * energy * on;
}
"""
	var fm := ShaderMaterial.new()
	fm.shader = flash
	_mats["flash"] = fm


func _text(s: String, height: float) -> TextMesh:
	var key: String = "text:%s:%.2f" % [s, height]
	if not _meshes.has(key):
		var m := TextMesh.new()
		m.text = s
		m.font_size = 48
		m.pixel_size = height / 48.0
		m.depth = 0.012
		m.curve_step = 2.0
		_meshes[key] = m
	return _meshes[key]


func _inst(mesh: Variant, mat: String, xf: Transform3D, col: Color, phase: float = 0.0) -> void:
	var m: Mesh = mesh if mesh is Mesh else _meshes[mesh]
	var size: float = TIERS[_tier][0]
	var ck := Vector2i(floori(xf.origin.x / size), floori(xf.origin.z / size))
	var key: String = "%d_%d_%d_%d_%s" % [_tier, ck.x, ck.y, m.get_instance_id(), mat]
	if not _batches.has(key):
		_batches[key] = {"mesh": m, "mat": mat, "tier": _tier, "chunk": ck, "xf": [], "col": [], "phase": []}
	var b: Dictionary = _batches[key]
	b["xf"].append(xf)
	b["col"].append(col)
	b["phase"].append(phase)


## Local frame on the ground: X along the street, Y up, Z = `n` (the prop's "front" axis).
func _frame(p: Vector2, y: float, n: Vector2) -> Transform3D:
	return Transform3D(Basis(Vector3(n.y, 0.0, -n.x), Vector3.UP, Vector3(n.x, 0.0, n.y)), Vector3(p.x, y, p.y))


## Primitive of the given size at local position `at` inside frame `f`.
func _part(f: Transform3D, mesh: Variant, at: Vector3, size: Vector3, col: Color, mat: String = "paint",
		rot: Basis = Basis.IDENTITY, phase: float = 0.0) -> void:
	_inst(mesh, mat, Transform3D(f.basis * rot * Basis.from_scale(size), f * at), col, phase)


func _commit_batches() -> void:
	for key: String in _batches:
		var b: Dictionary = _batches[key]
		var ck: Vector2i = b["chunk"]
		var size: float = TIERS[b["tier"]][0]
		var origin := Vector3((ck.x + 0.5) * size, _wd.st9_z0, (ck.y + 0.5) * size)
		var xfs: Array = b["xf"]
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.use_custom_data = true
		mm.mesh = b["mesh"]
		mm.instance_count = xfs.size()
		for i in range(xfs.size()):
			var xf: Transform3D = xfs[i]
			xf.origin -= origin
			mm.set_instance_transform(i, xf)
			mm.set_instance_color(i, b["col"][i])
			mm.set_instance_custom_data(i, Color(b["phase"][i], 0.0, 0.0, 0.0))
		var mmi := MultiMeshInstance3D.new()
		mmi.multimesh = mm
		mmi.position = origin
		if b["mat"] != "native":
			mmi.material_override = _mats[b["mat"]]
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = TIERS[b["tier"]][1]
		mmi.visibility_range_end_margin = 12.0
		add_child(mmi)
		if b["mat"] == "bulb":
			_bulb_nodes.append(mmi)
		stats["multimeshes"] += 1
		stats["instances"] += xfs.size()
	_batches.clear()


# =============================================================================
# DIVISION RESTAURANT ROW
# =============================================================================

func _build_storefronts(facades: Array) -> void:
	var dark := Color(0.09, 0.09, 0.10)
	var wood := Color(0.40, 0.25, 0.13)
	var cream := Color(0.94, 0.90, 0.80)
	var warm := Color(1.0, 0.74, 0.40)
	var i: int = 0
	for fc: Dictionary in facades:
		var shop: Array = fc["shop"]
		var neon: Color = shop[3]
		var stripe: Color = shop[4]
		var n: Vector2 = fc["n"]
		var g: float = _gy(fc["gq"])
		var f: Transform3D = _frame(fc["pos"], g, n)
		var w: float = minf(float(fc["width"]), 9.0)
		var rise: float = float(fc["top"]) - g
		var reach: float = float(fc["gap"]) - 6.7      # how far anything may project toward the road
		i += 1
		stats["storefronts"] += 1

		# Glowing windows with planter boxes, either side of a dim doorway.
		var panes: Array[Vector2] = []             # (centre x, width)
		if w >= 6.4:
			var ww: float = minf((w - 2.4) * 0.5, 2.8)
			panes = [Vector2(-0.85 - ww * 0.5, ww), Vector2(0.85 + ww * 0.5, ww)]
			_part(f, "box", Vector3(0.0, 1.15, 0.05), Vector3(1.05, 2.25, 0.05), dark)
			_part(f, "box", Vector3(0.0, 1.35, 0.085), Vector3(0.70, 1.55, 0.02), warm.darkened(0.25), "window")
		else:
			panes = [Vector2(0.0, w - 1.4)]
		for pane: Vector2 in panes:
			_part(f, "box", Vector3(pane.x, 1.55, 0.045), Vector3(pane.y + 0.16, 1.62, 0.05), dark)
			_part(f, "box", Vector3(pane.x, 1.55, 0.085), Vector3(pane.y, 1.46, 0.02), warm, "window")
			_part(f, "box", Vector3(pane.x, 1.55, 0.105), Vector3(0.05, 1.46, 0.015), dark)
			_tier = TIER_DETAIL
			_part(f, "box", Vector3(pane.x, 0.66, 0.17), Vector3(pane.y + 0.1, 0.24, 0.24), wood)
			_part(f, "box", Vector3(pane.x, 0.83, 0.17), Vector3(pane.y, 0.14, 0.18), Color(0.16, 0.36, 0.14))
			var blooms: int = int(pane.y / 0.28)
			for k in range(blooms):
				var bx: float = pane.x - pane.y * 0.5 + 0.18 + k * 0.28
				var petal: Color = [Color(0.95, 0.32, 0.44), Color(0.98, 0.80, 0.22), Color(0.92, 0.92, 0.96)][(k + i) % 3]
				_part(f, "ball", Vector3(bx, 0.92, 0.19 + 0.04 * (k % 2)), Vector3.ONE * 0.11, petal)
			_tier = TIER_STREET
			stats["window_boxes"] += 1

		# Striped awning.
		var aw_h: float = minf(2.85, rise - 0.75)
		var depth: float = minf(1.15, reach)
		var wall_t := Vector2(n.y, -n.x)
		if depth >= 0.3 and HawthorneBelmontNightlife.hero_blocks(_area((fc["pos"] as Vector2) + n * (depth * 0.5), wall_t, n, w - 0.4, depth)):
			stats["hero_skipped"] += 1
		elif depth >= 0.3:
			var drop: float = depth * 0.36
			var aw: float = w - 0.4
			var count: int = maxi(3, int(aw / 0.42))
			var sw: float = aw / count
			var tilt := Basis(Vector3.RIGHT, atan2(drop, depth))
			for k in range(count):
				var col: Color = stripe if k % 2 == 0 else cream
				var sx: float = -aw * 0.5 + sw * (k + 0.5)
				_part(f, "box", Vector3(sx, aw_h - drop * 0.5, depth * 0.5 + 0.05), Vector3(sw, 0.045, Vector2(depth, drop).length()), col, "paint", tilt)
				_part(f, "box", Vector3(sx, aw_h - drop - 0.07, depth + 0.05), Vector3(sw * 0.94, 0.15, 0.025), col)
			stats["awnings"] += 1

		# Fascia sign.
		var sign_y: float = minf(3.38, rise - 0.28)
		var label: TextMesh = _text(shop[0], 0.38)
		var label_w: float = label.get_aabb().size.x
		var board: float = minf(w - 0.3, label_w + 0.5)
		var fit: float = minf(1.0, (board - 0.2) / maxf(label_w, 0.01))
		_part(f, "box", Vector3(0.0, sign_y, 0.06), Vector3(board, 0.50, 0.08), dark)
		_part(f, label, Vector3(0.0, sign_y, 0.12), Vector3(fit, fit, 1.0), neon, "sign")
		_part(f, "box", Vector3(0.0, sign_y - 0.25, 0.10), Vector3(board, 0.035, 0.035), neon, "sign")
		stats["signs"] += 1
		# Small lettering on the left window.
		var sub: TextMesh = _text(shop[1], 0.19)
		var sub_y: float = minf(2.08, aw_h - maxf(depth, 0.0) * 0.36 - 0.32)      # below the valance
		var sub_fit: float = minf(1.0, (panes[0].y - 0.2) / maxf(sub.get_aabb().size.x, 0.01))
		_part(f, "box", Vector3(panes[0].x, sub_y, 0.11), Vector3(sub.get_aabb().size.x * sub_fit + 0.16, 0.27, 0.01), dark)
		_part(f, sub, Vector3(panes[0].x, sub_y, 0.125), Vector3(sub_fit, sub_fit, 1.0), neon.lightened(0.25), "sign")
		stats["signs"] += 1

		if shop[2] != "" and reach >= 0.85 and rise >= 3.4:
			_build_icon(f, shop[2], Vector3(w * 0.5 - 0.15, 3.05, 0.45), neon)
			stats["signs"] += 1


## Projecting blade icon, flat in the plane across the sidewalk so walkers can read it.
func _build_icon(f: Transform3D, kind: String, at: Vector3, neon: Color) -> void:
	var dark := Color(0.12, 0.11, 0.11)
	var side := Basis(Vector3.FORWARD, PI * 0.5)       # cylinder axis -> local X
	_part(f, "box", Vector3(at.x, at.y + 0.42, at.z * 0.5), Vector3(0.05, 0.05, at.z + 0.1), dark)
	match kind:
		"cone":
			_part(f, "cone", at + Vector3(0.0, -0.20, 0.0), Vector3(0.28, 0.48, 0.28), Color(0.93, 0.66, 0.30), "sign", Basis(Vector3.RIGHT, PI))
			_part(f, "ball", at + Vector3(0.0, 0.12, 0.0), Vector3.ONE * 0.32, neon, "sign")
			_part(f, "ball", at + Vector3(0.0, 0.33, 0.0), Vector3.ONE * 0.25, Color(0.98, 0.94, 0.82), "sign")
		"bowl":
			_part(f, "box", at + Vector3(0.0, -0.14, 0.0), Vector3(0.08, 0.24, 0.52), neon, "sign")
			_part(f, "box", at + Vector3(0.0, 0.02, 0.0), Vector3(0.09, 0.06, 0.66), Color(0.98, 0.92, 0.75), "sign")
			for k in range(3):
				_part(f, "box", at + Vector3(0.0, 0.17, -0.15 + k * 0.15), Vector3(0.05, 0.22, 0.04), Color(1.0, 0.82, 0.38), "sign")
		"pizza":
			_part(f, "tri", at, Vector3(0.72, 0.07, 0.72), Color(1.0, 0.72, 0.22), "sign", side)
			for k in range(3):
				_part(f, "ball", at + Vector3(0.0, [0.10, -0.08, -0.06][k], [0.0, -0.10, 0.11][k]), Vector3(0.11, 0.10, 0.10), Color(0.85, 0.10, 0.06), "sign")
		_:
			_part(f, "cyl", at, Vector3(0.62, 0.05, 0.62), dark, "paint", side)
			_part(f, "torus", at, Vector3(0.68, 0.68, 0.68), neon, "sign", side)
			_part(f, "ball", at, Vector3(0.09, 0.22, 0.22), neon.lightened(0.3), "sign")


func _build_parklets(parklets: Array) -> void:
	var plank_a := Color(0.52, 0.35, 0.19)
	var plank_b := Color(0.44, 0.28, 0.15)
	var timber := Color(0.34, 0.21, 0.11)
	var iron := Color(0.10, 0.11, 0.12)
	var leaf := Color(0.17, 0.38, 0.15)
	var bulb_col := Color(1.0, 0.76, 0.42)
	var idx: int = 0
	for p: Dictionary in parklets:
		var lo: float = 1e9
		var hi: float = -1e9
		for q: int in p["gq"]:
			lo = minf(lo, _gy(q))
			hi = maxf(hi, _gy(q))
		var top: float = minf(maxf(hi, _gy(p["walk"])) + 0.04, lo + 0.75)
		# Local +Z points away from the road.
		var f: Transform3D = _frame(p["c"], top, p["n"])
		var hl: float = PARKLET_LEN * 0.5
		var hd: float = PARKLET_DEPTH * 0.5
		var skirt: float = top - lo + 0.25
		_part(f, "box", Vector3(0.0, -skirt * 0.5 - 0.02, 0.0), Vector3(PARKLET_LEN, skirt, PARKLET_DEPTH), timber.darkened(0.25))
		for k in range(8):
			_part(f, "box", Vector3(0.0, 0.0, -hd + 0.125 + k * 0.25), Vector3(PARKLET_LEN, 0.04, 0.235), plank_a if k % 2 == 0 else plank_b)
		# Rails on the road side and both ends; the building side stays open.
		for k in range(5):
			_part(f, "box", Vector3(-hl + 0.06 + k * (PARKLET_LEN - 0.12) / 4.0, 0.47, -hd + 0.06), Vector3(0.09, 0.94, 0.09), timber)
		for y: float in [0.62, 0.92]:
			_part(f, "box", Vector3(0.0, y, -hd + 0.06), Vector3(PARKLET_LEN, 0.07, 0.07), timber)
			for sx: float in [-1.0, 1.0]:
				_part(f, "box", Vector3(sx * (hl - 0.06), y, -0.2), Vector3(0.07, 0.07, PARKLET_DEPTH - 0.4), timber)
		for sx: float in [-1.0, 0.0, 1.0]:
			_part(f, "box", Vector3(sx * 1.75, 0.22, -hd + 0.22), Vector3(1.3, 0.40, 0.26), plank_b)
			for k in range(5):
				var lx: float = sx * 1.75 - 0.48 + k * 0.24
				_part(f, "ball", Vector3(lx, 0.50, -hd + 0.22), Vector3(0.30, 0.26, 0.26), leaf)
				if k % 2 == 0:
					_part(f, "ball", Vector3(lx, 0.63, -hd + 0.20), Vector3.ONE * 0.10, SHOPS[(idx + k) % SHOPS.size()][3])
		# Bistro tables and chairs.
		for tx: float in [-1.55, 0.05, 1.65]:
			_part(f, "cyl", Vector3(tx, 0.40, 0.18), Vector3(0.06, 0.74, 0.06), iron)
			_part(f, "cyl", Vector3(tx, 0.04, 0.18), Vector3(0.38, 0.04, 0.38), iron)
			_part(f, "cyl", Vector3(tx, 0.78, 0.18), Vector3(0.66, 0.035, 0.66), Color(0.82, 0.80, 0.76))
			_part(f, "cyl", Vector3(tx + 0.08, 0.86, 0.12), Vector3(0.07, 0.11, 0.07), Color(1.0, 0.70, 0.32), "heater")
			for s: float in [-1.0, 1.0]:
				var cx: float = tx + s * 0.48
				var seat: Color = SHOPS[idx % SHOPS.size()][4]
				_part(f, "box", Vector3(cx, 0.46, 0.18), Vector3(0.34, 0.05, 0.36), seat)
				_part(f, "box", Vector3(cx + s * 0.16, 0.70, 0.18), Vector3(0.045, 0.44, 0.36), seat)
				for lx: float in [-0.14, 0.14]:
					for lz: float in [-0.15, 0.15]:
						_part(f, "box", Vector3(cx + lx, 0.23, 0.18 + lz), Vector3(0.035, 0.44, 0.035), iron)
			stats["bistro_tables"] += 1
		# Patio heat lamp.
		var hx: float = 0.88
		var hz: float = hd - 0.28
		_part(f, "cyl", Vector3(hx, 0.22, hz), Vector3(0.40, 0.42, 0.40), iron)
		_part(f, "cyl", Vector3(hx, 1.22, hz), Vector3(0.07, 1.60, 0.07), Color(0.55, 0.56, 0.58))
		_part(f, "cyl", Vector3(hx, 2.10, hz), Vector3(0.20, 0.26, 0.20), Color(1.0, 0.40, 0.08), "heater")
		_part(f, "cone", Vector3(hx, 2.32, hz), Vector3(0.78, 0.16, 0.78), Color(0.55, 0.56, 0.58))
		stats["heat_lamps"] += 1
		# Edison strings: perimeter plus a zig-zag overhead.
		var posts: Array[Vector3] = []
		for k in range(3):
			for sz: float in [-1.0, 1.0]:
				var at := Vector3((k - 1) * (hl - 0.06), 0.0, sz * (hd - 0.06))
				_part(f, "box", at + Vector3(0.0, 1.35, 0.0), Vector3(0.08, 2.70, 0.08), timber)
				posts.append(at + Vector3(0.0, 2.68, 0.0))
		for run: Array in [[0, 2], [2, 4], [1, 3], [3, 5], [0, 1], [4, 5], [0, 3], [3, 4]]:
			var a: Vector3 = posts[run[0]]
			var b: Vector3 = posts[run[1]]
			var bulbs: int = maxi(3, int(a.distance_to(b) / 0.48))
			var prev: Vector3 = a
			for k in range(1, bulbs + 1):
				var u: float = float(k) / bulbs
				var at: Vector3 = a.lerp(b, u) + Vector3(0.0, -0.22 * 4.0 * u * (1.0 - u), 0.0)
				var wa: Vector3 = f * prev
				var wb: Vector3 = f * at
				var dir: Vector3 = wb - wa
				var x_axis: Vector3 = dir.cross(Vector3.UP).normalized()
				var wire := Basis(x_axis * 0.012, x_axis.cross(dir.normalized()) * 0.012, dir)
				_inst("box", "paint", Transform3D(wire, (wa + wb) * 0.5), iron)
				if k < bulbs:
					_part(f, "ball", at + Vector3(0.0, -0.06, 0.0), Vector3(0.085, 0.11, 0.085), bulb_col, "bulb")
					stats["edison_bulbs"] += 1
				prev = at
		stats["parklets"] += 1
		idx += 1


# =============================================================================
# TRIMET STOPS
# =============================================================================

func _shelter_mesh() -> Dictionary:
	if not ResourceLoader.exists(SHELTER_PATH):
		push_warning("BelmontDivisionLife: missing " + SHELTER_PATH)
		return {}
	var packed: PackedScene = load(SHELTER_PATH) as PackedScene
	if packed == null:
		return {}
	var root: Node = packed.instantiate()
	var found: Array[Node] = root.find_children("*", "MeshInstance3D", true, false)
	if root is MeshInstance3D:
		found.push_front(root)
	var out: Dictionary = {}
	if not found.is_empty():
		var mi: MeshInstance3D = found[0]
		var xf: Transform3D = mi.transform
		var par: Node = mi.get_parent()
		while par != null and par is Node3D:
			xf = (par as Node3D).transform * xf
			par = par.get_parent()
		out = {"mesh": mi.mesh, "xf": xf}
	root.free()
	return out


func _build_stops(stops: Array) -> void:
	var shelter: Dictionary = _shelter_mesh()
	var dark := Color(0.08, 0.10, 0.14)
	var amber := Color(1.0, 0.68, 0.18)
	var blue := Color(0.04, 0.20, 0.45)
	for st: Dictionary in stops:
		if st.has("shelter") and not shelter.is_empty():
			var s: Dictionary = st["shelter"]
			# The model's open front is local -Z, so +Z points away from the road.
			_inst(shelter["mesh"], "native", _frame(s["c"], _gy(s["gq"]), s["n"]) * (shelter["xf"] as Transform3D), Color.WHITE)
			stats["shelters"] += 1
		if not st.has("box"):
			continue
		_tier = TIER_DETAIL
		var bx: Dictionary = st["box"]
		var g: float = _gy(bx["gq"])
		var street: int = st["street"]
		var post: Transform3D = _frame(bx["c"], g, bx["t"])
		_part(post, "cyl", Vector3(0.0, 0.70, 0.0), Vector3(0.09, 1.45, 0.09), Color(0.35, 0.37, 0.40))
		_part(post, "box", Vector3(0.0, 1.70, 0.0), Vector3(0.62, 0.82, 0.10), dark)
		_part(post, "box", Vector3(0.0, 2.14, 0.0), Vector3(0.64, 0.10, 0.14), blue)
		# Both faces read along the sidewalk.
		for face: float in [1.0, -1.0]:
			var f: Transform3D = _frame(bx["c"], g, (bx["t"] as Vector2) * face)
			_part(f, "box", Vector3(0.0, 1.68, 0.056), Vector3(0.54, 0.70, 0.01), amber.darkened(0.12), "panel")
			_part(f, _text("TriMet", 0.12), Vector3(0.0, 1.93, 0.07), Vector3.ONE, dark)
			var label: TextMesh = _text(LINE_LABELS[street], 0.09)
			var fit: float = minf(1.0, 0.50 / maxf(label.get_aabb().size.x, 0.01))
			_part(f, label, Vector3(0.0, 1.78, 0.07), Vector3(fit, fit, 1.0), dark)
			for row in range(6):
				_part(f, "box", Vector3(-0.12, 1.66 - row * 0.055, 0.064), Vector3(0.22, 0.016, 0.004), dark)
				_part(f, "box", Vector3(0.14, 1.66 - row * 0.055, 0.064), Vector3(0.16, 0.016, 0.004), dark)
		_tier = TIER_STREET
		stats["timetables"] += 1


# =============================================================================
# RRFBs, MURALS, PLANTERS, BIKE CORRALS
# =============================================================================

func _build_rrfbs(crossings: Array) -> void:
	var pole := Color(0.45, 0.47, 0.50)
	var yellow := Color(0.86, 0.95, 0.10)       # fluorescent yellow-green school / pedestrian sheeting
	var black := Color(0.04, 0.04, 0.04)
	var diamond := Basis(Vector3.BACK, PI * 0.25)
	for j: Dictionary in crossings:
		for post: Dictionary in j["posts"]:
			var g: float = _gy(post["gq"])
			var f: Transform3D = _frame(post["c"], g, post["t"])   # faces along the street
			_part(f, "cyl", Vector3(0.0, 1.45, 0.0), Vector3(0.11, 3.0, 0.11), pole)
			_part(f, "box", Vector3(0.0, 2.62, 0.0), Vector3(0.64, 0.64, 0.10), black, "paint", diamond)
			_part(f, "box", Vector3(0.0, 2.62, 0.0), Vector3(0.58, 0.58, 0.12), yellow, "paint", diamond)
			_part(f, "box", Vector3(0.0, 2.05, 0.0), Vector3(0.70, 0.17, 0.14), black)
			_part(f, "box", Vector3(0.09, 1.10, 0.0), Vector3(0.12, 0.17, 0.13), Color(0.95, 0.78, 0.05))
			for face: float in [1.0, -1.0]:
				var z: float = face * 0.065
				_part(f, "ball", Vector3(0.02, 2.82, z), Vector3(0.09, 0.09, 0.02), black)
				_part(f, "box", Vector3(0.0, 2.67, z), Vector3(0.07, 0.19, 0.015), black, "paint", Basis(Vector3.BACK, -0.18))
				for leg: float in [-1.0, 1.0]:
					_part(f, "box", Vector3(leg * 0.055, 2.49, z), Vector3(0.05, 0.22, 0.015), black, "paint", Basis(Vector3.BACK, leg * 0.42))
				_part(f, "box", Vector3(0.0, 2.65, z), Vector3(0.24, 0.035, 0.014), black, "paint", Basis(Vector3.BACK, 0.35))
				for bar: float in [0.0, 1.0]:
					_part(f, "box", Vector3((bar * 2.0 - 1.0) * face * 0.20, 2.05, face * 0.08), Vector3(0.22, 0.10, 0.03),
							Color(1.0, 0.66, 0.04), "flash", Basis.IDENTITY, bar)
			stats["rrfb_beacons"] += 1
		stats["rrfb_crossings"] += 1


## Flat neighbourhood "intersection repair" painting, draped on the road mesh (paint only, no collision).
func _build_murals(murals: Array) -> void:
	var palettes: Array = [
		[Color(0.96, 0.70, 0.10), Color(0.86, 0.26, 0.18), Color(0.08, 0.52, 0.56), Color(0.94, 0.90, 0.78)],
		[Color(0.90, 0.36, 0.52), Color(0.30, 0.22, 0.56), Color(0.98, 0.66, 0.16), Color(0.86, 0.92, 0.90)],
		[Color(0.24, 0.62, 0.28), Color(0.06, 0.34, 0.62), Color(0.96, 0.82, 0.24), Color(0.94, 0.88, 0.80)],
	]
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	mat.vertex_color_is_srgb = true
	mat.roughness = 0.9
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	var idx: int = 0
	for m: Dictionary in murals:
		var pal: Array = palettes[idx % palettes.size()]
		var petals: int = [8, 12, 6][idx % 3]
		@warning_ignore("integer_division")
		var petal_w: int = 24 / petals      # half a petal, in sectors
		var center: Vector2 = m["pos"]
		var ys := PackedFloat32Array()
		for q: int in m["rq"]:
			var p: Vector2 = _r_pts[q]
			var h: float = _wd.sample_height(p.x, p.y)
			ys.append((_r_y[q] if absf(_r_y[q] - h) < 2.0 else h + 0.1) + 0.014)
		var origin := Vector3(center.x, ys[0], center.y)
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		for ring in range(6):
			for s in range(48):
				var wave: int = int(floor(float(s) / (48.0 / petals)))
				var col: Color
				match ring:
					0:
						col = pal[0]
					1:
						col = pal[3]
					2, 3:
						col = pal[1] if wave % 2 == 0 else pal[2]
					4:
						col = pal[2] if posmod(s - petal_w, 48) < petal_w else pal[0]
					_:
						col = pal[1]
				var ids: Array[int] = [ring * 48 + s, (ring + 1) * 48 + s, (ring + 1) * 48 + (s + 1) % 48, ring * 48 + (s + 1) % 48]
				for tri: int in [0, 1, 2, 0, 2, 3]:
					var p: Vector2 = _r_pts[m["rq"][ids[tri]]]
					st.set_color(col)
					st.set_normal(Vector3.UP)
					st.add_vertex(Vector3(p.x, ys[ids[tri]], p.y) - origin)
		var mi := MeshInstance3D.new()
		mi.mesh = st.commit()
		mi.material_override = mat
		mi.position = origin
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = MURAL_CULL
		mi.visibility_range_end_margin = 12.0
		add_child(mi)
		stats["murals"] += 1
		idx += 1


func _build_planters(planters: Array) -> void:
	var paints: Array[Color] = [Color(0.08, 0.50, 0.54), Color(0.82, 0.30, 0.20), Color(0.92, 0.66, 0.12), Color(0.40, 0.24, 0.56)]
	for p: Dictionary in planters:
		var f: Transform3D = _frame(p["c"], _gy(p["gq"]), p["n"])
		var hue: int = p["hue"]
		var body: Color = paints[hue % 4]
		_part(f, "box", Vector3(0.0, 0.20, 0.0), Vector3(1.2, 0.56, 0.48), body)
		_part(f, "box", Vector3(0.0, 0.50, 0.0), Vector3(1.28, 0.07, 0.56), Color(0.40, 0.25, 0.13))
		for k in range(4):
			_part(f, "box", Vector3(-0.42 + k * 0.28, 0.22, 0.0), Vector3(0.13, 0.13, 0.50), paints[(hue + k + 1) % 4], "paint", Basis(Vector3.BACK, PI * 0.25))
			_part(f, "ball", Vector3(-0.42 + k * 0.28, 0.65, 0.0), Vector3(0.34, 0.32, 0.34), Color(0.18, 0.40, 0.16))
			_part(f, "ball", Vector3(-0.36 + k * 0.26, 0.80, 0.05 - 0.10 * (k % 2)), Vector3.ONE * 0.11, paints[(hue + k + 2) % 4].lightened(0.2))
		stats["planters"] += 1


func _build_corrals(corrals: Array) -> void:
	var wood := Color(0.46, 0.30, 0.16)
	var tyre := Color(0.05, 0.05, 0.05)
	var idx: int = 0
	for k: Dictionary in corrals:
		var f: Transform3D = _frame(k["pos"], _gy(k["gq"]), k["n"])
		for sx: float in [-1.2, 1.2]:
			_part(f, "box", Vector3(sx, 0.40, 0.0), Vector3(0.14, 0.92, 0.14), wood.darkened(0.2))
		for y: float in [0.18, 0.62]:
			_part(f, "box", Vector3(0.0, y, 0.0), Vector3(2.4, 0.09, 0.07), wood)
		for i in range(6):
			_part(f, "box", Vector3(-0.9 + i * 0.36, 0.36, 0.0), Vector3(0.07, 0.68, 0.10), wood)
		# Two bikes leaning in the rack, wheels across the rail.
		var flat := Basis(Vector3.BACK, PI * 0.5)       # torus axis -> local X
		for b in range(1 + (idx % 2)):
			var bx: float = -0.54 + b * 1.08
			var paint: Color = [Color(0.75, 0.10, 0.10), Color(0.06, 0.36, 0.62), Color(0.10, 0.48, 0.24), Color(0.90, 0.62, 0.06)][(idx + b) % 4]
			for wz: float in [-0.38, 0.38]:
				_part(f, "torus", Vector3(bx, 0.34, wz), Vector3(0.66, 0.55, 0.66), tyre, "paint", flat)
				_part(f, "box", Vector3(bx, 0.48, wz * 0.62), Vector3(0.03, 0.44, 0.03), paint, "paint", Basis(Vector3.RIGHT, -signf(wz) * 0.55))
			_part(f, "box", Vector3(bx, 0.68, -0.02), Vector3(0.035, 0.035, 0.46), paint)
			_part(f, "box", Vector3(bx, 0.76, -0.19), Vector3(0.09, 0.04, 0.22), tyre)
			_part(f, "box", Vector3(bx, 0.82, 0.22), Vector3(0.40, 0.03, 0.04), tyre)
			stats["bikes"] += 1
		stats["bike_corrals"] += 1
		idx += 1


# =============================================================================
# OSM CENTERLINES (generated from data/osm_fma9.json): ax, az, bx, bz, asphalt half-width
# =============================================================================

const SEG_CHAVEZ: Array[float] = [
	-55.2,-991.6,-55.0,-961.7,7.35, -55.0,-961.7,-54.4,-929.3,7.35, -54.8,-1151.1,-55.2,-991.6,7.35,
	-54.4,-929.3,-49.1,-654.7,7.35, -50.8,-279.4,-46.6,-226.6,7.35, -49.1,-654.7,-48.6,-633.0,7.35,
	-48.6,-633.0,-48.1,-608.4,7.35, -48.1,-608.4,-45.6,-486.1,7.35, -46.6,-226.6,-41.9,-216.7,7.35,
	-46.4,-326.9,-46.2,-301.8,7.35, -46.2,-301.8,-46.0,-288.7,7.35, -46.1,-357.1,-46.4,-326.9,7.35,
	-46.0,-288.7,-50.8,-279.4,7.35, -45.6,-486.1,-44.3,-416.2,7.35, -44.3,-416.2,-46.1,-357.1,7.35,
	-42.0,-279.6,-46.0,-288.7,7.35, -41.9,-216.7,-40.6,-189.1,7.35, -41.9,-216.7,-38.6,-227.1,7.35,
	-41.8,-260.1,-42.0,-279.6,7.35, -40.6,-189.1,-39.7,-166.6,7.35, -39.7,-166.6,-38.8,-156.2,7.35,
	-38.8,-156.2,-38.0,-145.8,7.35, -38.6,-227.1,-41.8,-260.1,7.35, -38.0,-145.8,-37.0,-120.0,7.35,
	-37.0,-120.0,-36.3,-22.5,7.35, -36.3,-22.5,-31.4,206.6,7.35, -31.4,206.6,-29.6,286.0,7.35,
	-29.6,286.0,-28.6,336.6,7.35, -28.6,336.6,-28.4,344.2,7.35, -28.4,344.2,-24.6,532.9,7.35,
	-24.6,532.9,-23.5,564.1,7.35, -23.5,564.1,-23.2,617.7,7.35, -23.3,641.0,-22.9,650.9,7.35,
	-23.2,617.7,-23.3,641.0,7.35, -22.9,650.9,-22.6,693.3,7.35, -22.7,1046.7,-22.8,1283.9,7.35,
	-22.6,693.3,-22.0,729.7,7.35, -22.5,888.2,-22.3,967.5,7.35, -22.4,852.4,-22.5,888.2,7.35,
	-22.3,765.9,-22.3,808.5,7.35, -22.3,967.5,-22.7,1046.7,7.35, -22.3,808.5,-22.4,852.4,7.35,
	-22.0,729.7,-22.3,765.9,7.35,
]
const SEG_HAWTHORNE: Array[float] = [
	-1155.7,-159.2,-1235.4,-160.1,6.15, -1076.6,-159.0,-1155.7,-159.2,6.15, -971.5,-158.7,-1076.6,-159.0,6.15,
	-811.1,-158.1,-971.5,-158.7,6.15, -566.5,-157.7,-811.1,-158.1,6.15, -413.3,-157.1,-566.5,-157.7,6.15,
	-380.3,-157.1,-413.3,-157.1,6.15, -351.6,-157.1,-380.3,-157.1,6.15, -337.5,-157.1,-351.6,-157.1,6.15,
	-271.6,-156.9,-337.5,-157.1,6.15, -271.6,-156.9,-80.8,-156.1,6.15, -80.8,-156.1,-38.8,-156.2,6.15,
	-38.8,-156.2,-10.2,-156.0,6.15, -10.2,-156.0,6.2,-156.0,6.15, 6.2,-156.0,21.4,-155.9,6.15,
	21.4,-155.9,62.0,-155.7,6.15, 62.0,-155.7,288.6,-155.4,6.15, 288.6,-155.4,309.9,-155.3,6.15,
	309.9,-155.3,325.6,-155.2,6.15, 325.6,-155.2,350.7,-155.1,6.15, 350.7,-155.1,409.2,-154.8,6.15,
	409.2,-154.8,423.0,-154.8,6.15, 423.0,-154.8,482.9,-154.5,6.15, 482.9,-154.5,500.4,-154.5,6.15,
	500.4,-154.5,563.0,-154.2,6.15, 563.0,-154.2,620.6,-154.2,6.15, 620.6,-154.2,642.2,-154.2,6.15,
	642.2,-154.2,680.2,-154.1,6.15, 680.2,-154.1,701.0,-154.0,6.15, 701.0,-154.0,722.1,-153.9,6.15,
	722.1,-153.9,756.6,-153.8,6.15, 756.6,-153.8,779.8,-153.6,6.15, 779.8,-153.6,813.2,-153.3,6.15,
	813.2,-153.3,819.6,-152.2,6.15, 819.6,-152.2,826.8,-149.7,6.15, 826.8,-149.7,836.0,-142.7,6.15,
	836.0,-142.7,850.8,-151.5,4.55, 850.8,-151.5,855.7,-152.8,4.55, 855.7,-152.8,863.1,-153.3,4.55,
	863.1,-153.3,938.9,-153.1,4.55, 938.9,-153.1,1013.5,-152.8,4.55, 1013.5,-152.8,1034.5,-152.7,4.55,
	1034.5,-152.7,1216.3,-152.5,4.55,
]
const SEG_BELMONT: Array[float] = [
	-1239.6,-644.6,-1153.8,-644.2,6.15, -1153.8,-644.2,-1074.2,-643.4,6.15, -1074.2,-643.4,-980.3,-643.5,6.15,
	-980.3,-643.5,-949.4,-646.1,6.15, -949.4,-646.1,-942.2,-646.3,6.15, -942.2,-646.3,-887.5,-646.7,6.15,
	-887.5,-646.7,-163.5,-644.4,6.15, -163.5,-644.4,-123.4,-644.3,6.15, -123.4,-644.3,-86.4,-644.4,6.15,
	-86.4,-644.4,-81.9,-644.8,6.15, -81.9,-644.8,-76.3,-645.9,6.15, -76.3,-645.9,-68.4,-648.3,6.15,
	-68.4,-648.3,-49.1,-654.7,6.15, -49.1,-654.7,-37.5,-658.1,5.35, -37.5,-658.1,-30.4,-658.8,5.35,
	-30.4,-658.8,-14.5,-659.6,5.35, -14.5,-659.6,224.6,-659.0,5.35, 224.6,-659.0,1055.1,-656.2,5.35,
	1055.1,-656.2,1186.9,-656.1,5.35,
]
const SEG_DIVISION: Array[float] = [
	-1349.7,648.4,-1194.8,648.7,6.15, -1194.8,648.7,-1172.2,648.8,6.15, -1172.2,648.8,-1145.5,648.8,6.15,
	-1145.5,648.8,-1119.0,648.9,6.15, -1119.0,648.9,-1031.9,649.0,6.15, -1031.9,649.0,-961.3,649.1,6.15,
	-961.3,649.1,-877.7,649.4,6.15, -877.7,649.4,-564.9,649.8,6.15, -564.9,649.8,-79.5,650.8,6.15,
	-79.5,650.8,-60.5,650.9,6.15, -60.5,650.9,-22.9,650.9,6.15, -22.9,650.9,20.8,650.8,6.15,
	20.8,650.8,149.5,650.7,6.15, 149.5,650.7,159.8,650.7,6.15, 159.8,650.7,193.3,650.9,6.15,
	193.3,650.9,207.6,650.5,6.15, 207.6,650.5,219.3,649.2,6.15, 219.3,649.2,227.0,647.2,6.15,
	227.0,647.2,233.0,644.9,6.15, 233.0,644.9,242.0,639.4,6.15, 242.0,639.4,247.2,634.9,6.15,
	247.2,634.9,260.8,619.4,6.15, 260.8,619.4,271.3,608.2,6.15, 271.3,608.2,278.5,603.7,6.15,
	278.5,603.7,285.1,600.9,6.15, 285.1,600.9,294.5,598.3,6.15, 294.5,598.3,302.9,597.0,6.15,
	302.9,597.0,696.8,593.9,6.15, 696.8,593.9,712.2,593.8,6.15, 712.2,593.8,728.6,593.6,6.15,
	728.6,593.6,833.3,592.8,6.15, 833.3,592.8,864.9,592.4,6.15, 864.9,592.4,877.3,592.7,6.15,
	877.3,592.7,931.2,592.2,6.15, 931.2,592.2,1043.5,591.7,6.15, 1043.5,591.7,1082.9,591.4,6.15,
	1082.9,591.4,1274.2,589.5,6.15,
]
const SEG_STARK: Array[float] = [
	-1232.0,-964.8,-1171.7,-964.6,5.35, -1171.7,-964.6,-1152.1,-964.5,5.35, -1152.1,-964.5,-1080.1,-963.8,5.35,
	-1080.1,-963.8,-979.9,-963.6,5.35, -979.9,-963.6,-753.6,-962.9,5.35, -753.6,-962.9,-268.2,-961.8,5.35,
	-268.2,-961.8,-161.7,-962.2,5.35, -161.7,-962.2,-55.0,-961.7,5.35, -55.0,-961.7,104.8,-960.8,5.35,
	104.8,-960.8,144.5,-957.7,5.35, 144.5,-964.6,104.8,-960.8,5.35, 144.5,-957.7,180.4,-957.6,5.35,
	180.4,-957.6,220.1,-960.6,5.35, 180.4,-964.8,144.5,-964.6,5.35, 220.1,-960.6,180.4,-964.8,5.35,
	220.1,-960.6,393.3,-960.2,5.35, 393.3,-960.2,730.0,-959.2,5.35, 730.0,-959.2,765.1,-959.2,5.35,
	765.1,-959.2,1054.3,-958.7,5.35, 1054.3,-958.7,1132.8,-958.5,5.35,
]
const SEG_SIDE: Array[float] = [
	-1194.8,648.7,-1195.3,710.5,4.55, -1188.9,626.4,-1188.9,648.8,2.60, -1172.2,627.5,-1172.2,648.8,2.60,
	-1170.4,-1042.2,-1171.7,-964.6,5.35, -1155.5,-209.2,-1155.7,-159.2,4.55, -1152.9,-802.8,-1155.9,-248.9,4.55,
	-1152.1,-964.5,-1152.1,-881.7,4.55, -1145.3,626.5,-1145.5,648.8,2.60, -1131.9,-124.6,-1126.9,-131.3,2.60,
	-1130.6,-964.5,-1130.5,-946.6,2.60, -1126.9,-131.3,-1127.2,-159.1,2.60, -1124.4,-94.3,-1124.1,-127.4,2.60,
	-1124.1,-127.4,-1126.9,-131.3,2.60, -1123.3,570.7,-1123.1,640.7,4.55, -1123.1,640.7,-1119.0,648.9,4.55,
	-1119.0,648.9,-1115.6,656.2,4.55, -1118.7,-129.6,-1126.9,-131.3,2.60, -1118.6,-651.7,-1119.2,-643.9,2.60,
	-1118.2,-677.1,-1118.6,-651.7,2.60, -1115.6,656.2,-1115.7,788.8,4.55, -1077.2,-169.8,-1076.6,-159.0,4.55,
	-1076.6,-159.0,-1076.3,-149.1,4.55, -1076.4,-129.5,-1118.7,-129.6,2.60, -1076.3,-149.1,-1076.7,-61.6,4.55,
	-1075.9,-248.3,-1077.2,-169.8,4.55, -1073.8,-802.6,-1074.4,-573.1,4.55, -1072.4,-963.8,-1072.7,-881.7,4.55,
	-1060.0,-1119.3,-1061.1,-963.8,4.55, -1055.9,626.8,-1056.1,648.9,2.60, -1054.2,625.6,-1055.9,626.8,2.60,
	-1041.9,-92.8,-1041.8,-125.4,2.60, -1036.3,625.5,-1054.2,625.6,2.60, -1036.3,649.0,-1036.7,789.0,4.55,
	-1031.4,-158.9,-1032.0,-113.8,2.60, -1030.7,-938.3,-1029.9,-963.7,2.60, -1025.9,-635.1,-1025.7,-643.4,2.60,
	-1025.5,-607.9,-1025.9,-635.1,2.60, -1013.4,-933.9,-970.9,-934.3,2.60, -1008.2,-144.0,-1008.4,-158.9,2.60,
	-1006.3,-142.7,-1008.2,-144.0,2.60, -993.7,-660.0,-993.8,-643.4,2.60, -982.1,-1118.8,-978.5,-986.9,4.55,
	-979.9,-981.2,-979.9,-963.6,4.55, -978.5,-986.9,-979.9,-981.2,4.55, -973.7,-653.2,-973.3,-644.2,5.35,
	-973.6,-660.0,-993.7,-660.0,2.60, -973.3,-644.2,-972.7,-635.7,5.35, -972.8,-825.6,-973.7,-653.2,5.35,
	-972.7,-635.7,-972.0,-487.4,5.35, -972.6,-611.5,-953.6,-611.0,2.60, -972.5,-566.7,-47.2,-565.3,4.55,
	-971.7,-327.3,-971.5,-158.7,5.35, -971.6,-142.3,-1006.3,-142.7,2.60, -971.5,-158.7,-971.2,-9.1,4.55,
	-971.0,-963.6,-971.0,-874.3,5.35, -967.6,375.9,-966.4,640.2,4.55, -966.4,640.2,-961.3,649.1,4.55,
	-961.3,649.1,-957.5,655.6,4.55, -957.5,655.6,-957.1,789.1,4.55, -953.6,-611.0,-947.2,-612.6,2.60,
	-947.2,-612.6,-931.7,-612.8,2.60, -940.5,-158.6,-940.2,-124.7,2.60, -940.2,-124.7,-942.0,-122.5,2.60,
	-931.7,-612.8,-927.6,-614.0,2.60, -927.9,-610.7,-926.3,-612.9,2.60, -927.6,-614.0,-924.6,-616.0,2.60,
	-926.3,-612.9,-923.7,-618.3,2.60, -923.7,-618.3,-921.8,-624.0,2.60, -922.4,-646.5,-921.8,-624.0,2.60,
	-921.9,-627.8,-899.7,-627.9,2.60, -921.0,-957.1,-921.1,-963.4,2.60, -919.3,-953.9,-921.0,-957.1,2.60,
	-916.4,-950.4,-919.3,-953.9,2.60, -910.2,-947.2,-916.4,-950.4,2.60, -905.9,-1118.4,-902.9,-963.4,4.55,
	-898.7,-943.5,-910.2,-947.2,2.60, -894.0,-167.7,-892.1,-158.6,4.55, -894.0,-327.2,-894.0,-167.7,4.55,
	-892.1,-158.6,-891.2,-17.0,4.55, -887.6,-940.5,-898.7,-943.5,2.60, -887.5,-646.7,-888.0,-409.5,4.55,
	-885.3,617.1,-885.1,649.3,2.60, -877.7,649.4,-877.6,684.9,4.55, -877.6,679.4,-870.8,679.3,2.60,
	-877.4,-939.7,-887.6,-940.5,2.60, -870.8,679.3,-857.0,679.2,2.60, -865.3,-666.9,-865.0,-646.7,2.60,
	-863.2,-125.2,-872.3,-123.0,2.60, -861.1,-158.4,-860.7,-127.4,2.60, -860.7,-127.4,-863.2,-125.2,2.60,
	-857.0,679.2,-824.6,679.2,2.60, -842.5,-619.0,-842.2,-646.6,2.60, -834.3,-1118.0,-830.0,-963.1,4.55,
	-824.6,679.2,-807.1,679.1,2.60, -812.8,-149.7,-812.6,-17.1,4.55, -811.1,-158.1,-812.8,-149.7,4.55,
	-809.8,-327.2,-809.4,-168.3,4.55, -809.4,-168.3,-811.1,-158.1,4.55, -808.0,489.8,-806.4,637.9,4.55,
	-807.1,679.1,-799.3,677.1,2.60, -806.4,637.9,-805.3,642.5,4.55, -805.3,642.5,-799.4,655.9,4.55,
	-799.4,655.9,-798.9,789.5,4.55, -794.8,-943.3,-877.4,-939.7,2.60, -794.8,-943.3,-784.0,-927.2,2.60,
	-788.5,-945.0,-794.8,-943.3,2.60, -784.2,-948.3,-788.5,-945.0,2.60, -782.1,-952.6,-784.2,-948.3,2.60,
	-781.4,-963.0,-782.1,-952.6,2.60, -781.3,-646.4,-780.9,-566.4,4.55, -780.6,-838.8,-781.3,-646.4,4.55,
	-764.3,-1274.9,-753.6,-962.9,4.55, -763.9,-181.2,-763.7,-158.1,2.60, -756.7,-653.6,-757.0,-646.2,2.60,
	-756.7,617.9,-780.8,617.8,2.60, -756.1,649.5,-756.1,641.0,2.60, -756.1,641.0,-756.0,620.2,2.60,
	-756.0,618.8,-756.7,617.9,2.60, -756.0,620.2,-756.0,618.8,2.60, -755.9,-658.6,-756.7,-653.6,2.60,
	-739.2,662.2,-739.1,649.5,2.60, -738.3,-658.8,-738.0,-646.2,2.60, -737.7,663.6,-739.2,662.2,2.60,
	-735.2,663.6,-737.7,663.6,2.60, -732.2,-241.4,-731.8,-158.1,4.55, -731.7,663.6,-735.2,663.6,2.60,
	-729.1,-659.0,-755.9,-658.6,2.60, -722.8,-158.0,-724.3,-17.1,4.55, -719.4,649.6,-719.4,789.8,4.55,
	-719.4,663.7,-731.7,663.6,2.60, -718.9,-657.0,-729.1,-659.0,2.60, -718.0,-646.2,-717.8,-652.6,2.60,
	-717.8,-652.6,-718.9,-657.0,2.60, -697.1,-934.3,-697.4,-962.9,2.60, -672.8,-725.8,-672.7,-566.3,4.55,
	-672.5,-804.5,-51.9,-803.4,4.55, -672.0,-1053.0,-671.9,-954.8,4.55, -671.9,-954.8,-672.9,-804.5,4.55,
	-668.2,-157.9,-667.1,-234.0,4.55, -644.1,-157.8,-645.4,-16.7,4.55, -640.1,649.7,-641.0,966.0,4.55,
	-617.3,649.8,-617.3,614.1,2.60, -617.0,-188.2,-624.7,-201.1,2.60, -616.4,-157.8,-617.0,-188.2,2.60,
	-612.5,-189.0,-608.0,-189.0,2.60, -608.0,-189.0,-605.9,-187.7,2.60, -605.9,-187.7,-605.5,-157.8,2.60,
	-598.5,-191.7,-566.6,-191.9,2.60, -594.7,649.9,-594.4,665.0,2.60, -591.0,-126.9,-591.0,-157.8,2.60,
	-584.7,-178.5,-566.5,-178.7,2.60, -579.6,-126.6,-602.2,-127.2,2.60, -575.4,-128.1,-579.6,-126.6,2.60,
	-566.9,-250.5,-566.5,-157.7,4.55, -566.5,-157.7,-566.2,15.7,4.55, -566.4,-128.3,-575.4,-128.1,2.60,
	-566.1,609.7,-566.0,641.1,4.55, -566.0,641.1,-564.9,649.8,4.55, -564.4,789.8,-563.7,656.6,4.55,
	-563.7,-725.5,-565.3,-401.5,4.55, -563.7,656.6,-564.9,649.8,4.55, -562.8,-962.5,-564.0,-882.7,4.55,
	-522.5,-645.5,-522.4,-611.2,2.60, -520.5,649.9,-520.0,664.5,2.60, -503.1,-190.5,-502.1,-189.4,2.60,
	-502.8,-196.9,-503.1,-190.5,2.60, -502.1,-189.4,-459.7,-189.2,2.60, -500.3,683.1,-499.8,649.9,2.60,
	-493.2,-157.5,-493.4,-15.5,4.55, -487.8,649.9,-487.2,684.5,4.55, -487.2,684.5,-500.3,683.1,2.60,
	-470.2,-1072.1,-470.2,-962.3,4.55, -470.2,-962.3,-470.7,-883.3,4.55, -460.3,-250.1,-459.4,-157.4,4.55,
	-459.1,-408.3,-44.5,-407.4,4.55, -458.7,-487.0,-64.4,-486.2,4.55, -457.9,-725.2,-458.7,-487.0,4.55,
	-454.4,-125.9,-431.5,-126.4,2.60, -447.3,-655.9,-458.2,-657.2,2.60, -440.7,-653.8,-447.3,-655.9,2.60,
	-440.7,-645.3,-440.7,-653.8,2.60, -431.5,-126.4,-426.2,-129.3,2.60, -426.2,-129.3,-413.4,-129.2,2.60,
	-413.3,-157.1,-413.5,-88.8,4.55, -412.4,364.8,-411.1,650.0,4.55, -385.4,650.2,-384.5,808.1,4.55,
	-384.9,967.2,148.7,967.5,4.55, -380.0,-173.7,-380.3,-157.1,2.60, -373.3,-208.3,-373.0,-177.8,2.60,
	-373.0,-177.8,-380.0,-173.7,2.60, -371.2,-961.9,-371.7,-882.9,2.60, -352.4,-249.6,-351.6,-157.1,4.55,
	-352.0,-328.4,-77.0,-326.9,4.55, -337.5,-157.1,-337.5,-125.6,4.55, -337.5,-125.6,-337.3,21.6,4.55,
	-337.5,-125.6,-310.3,-125.3,2.60, -333.2,-677.0,-333.6,-645.0,2.60, -304.9,650.4,-304.9,803.0,4.55,
	-304.4,1045.6,-30.1,1045.9,4.55, -299.4,808.4,-50.4,808.4,4.55, -276.6,-166.9,-271.6,-156.9,4.55,
	-276.2,-209.9,-276.6,-166.9,4.55, -274.4,-1072.2,-274.1,-961.8,4.55, -274.1,-961.8,-275.6,-486.6,4.55,
	-271.6,-156.9,-267.5,-147.3,4.55, -267.5,-147.3,-265.8,-89.9,4.55, -266.2,650.5,-266.0,682.9,2.60,
	-266.0,682.9,-264.8,684.5,2.60, -265.6,-22.2,-36.3,-22.5,4.55, -264.1,442.0,-263.6,650.5,4.55,
	-259.3,285.5,-62.9,286.1,4.55, -225.8,650.6,-226.5,967.3,4.55, -177.1,650.6,-176.8,685.5,2.60,
	-168.4,-247.9,-167.3,-156.5,4.55, -167.3,628.2,-167.4,650.6,2.60, -164.5,-156.5,-164.5,-118.4,2.60,
	-163.5,-644.4,-162.6,-633.8,4.55, -162.6,-633.8,-162.6,-573.1,4.55, -162.3,-724.0,-163.5,-644.4,4.55,
	-162.3,-724.0,-50.4,-724.6,4.55, -162.2,-882.1,-53.4,-882.6,4.55, -161.7,-962.2,-162.2,-882.1,4.55,
	-156.7,-238.9,-156.6,-181.7,2.60, -156.6,-181.7,-154.7,-178.2,2.60, -154.7,-178.2,-151.6,-176.0,2.60,
	-151.6,-176.0,-143.3,-176.0,2.60, -151.3,650.6,-150.8,888.1,4.55, -151.2,730.2,-22.0,729.7,4.55,
	-150.8,888.1,-22.5,888.2,4.55, -149.4,-307.9,-73.7,-307.8,2.60, -143.3,-176.0,-143.3,-229.1,2.60,
	-125.8,-125.8,-88.5,-125.8,2.60, -125.6,-156.2,-126.2,-22.5,4.55, -125.4,206.9,-31.4,206.6,4.55,
	-125.3,127.5,-125.0,650.6,4.55, -125.3,127.5,-32.8,127.9,4.55, -125.0,420.7,-26.9,419.9,4.55,
	-118.5,1124.7,153.2,1126.0,4.55, -108.8,-229.1,-108.8,-176.0,2.60, -108.8,-176.0,-143.3,-176.0,2.60,
	-101.2,-850.7,-82.3,-850.8,2.60, -98.2,-961.9,-97.7,-947.3,2.60, -97.7,-947.3,-89.9,-947.3,2.60,
	-93.5,-928.4,-68.6,-928.4,2.60, -93.5,-934.0,-90.0,-934.0,2.60, -93.5,-940.3,-90.0,-940.3,2.60,
	-93.4,-947.2,-93.5,-928.4,2.60, -91.4,-363.6,-77.1,-363.5,2.60, -90.0,-934.0,-74.6,-933.9,2.60,
	-90.0,-940.3,-74.6,-940.0,2.60, -89.9,-947.3,-74.6,-947.1,2.60, -88.5,-125.8,-86.1,-128.2,2.60,
	-86.6,-603.7,-48.0,-603.8,2.60, -86.4,-644.4,-86.6,-603.7,2.60, -86.1,-128.2,-86.0,-156.2,2.60,
	-80.5,-839.2,-86.7,-837.9,2.60, -78.5,-365.9,-77.1,-363.5,2.60, -78.5,-367.3,-78.5,-365.9,2.60,
	-78.4,-372.0,-78.5,-367.3,2.60, -78.4,-377.4,-78.4,-372.0,2.60, -77.1,-363.5,-77.0,-326.9,2.60,
	-77.0,-326.9,56.3,-327.6,4.55, -76.3,-407.5,-76.0,-379.4,2.60, -76.0,-379.4,-78.4,-377.4,2.60,
	-76.0,-379.4,-74.5,-376.9,2.60, -75.7,-654.6,-74.1,-646.5,2.60, -75.1,-674.9,-75.7,-654.6,2.60,
	-75.0,-839.6,-80.5,-839.2,2.60, -74.6,-933.9,-68.7,-933.9,2.60, -74.6,-366.2,-77.1,-363.5,2.60,
	-74.6,-940.0,-68.8,-940.0,2.60, -74.6,-367.2,-74.6,-366.2,2.60, -74.6,-947.1,-68.9,-947.0,2.60,
	-74.6,-372.0,-74.6,-367.2,2.60, -74.5,-376.9,-74.6,-372.0,2.60, -73.7,-307.8,-69.9,-306.2,2.60,
	-72.5,-839.7,-75.0,-839.6,2.60, -70.8,-839.7,-72.5,-839.7,2.60, -69.9,-306.2,-67.8,-302.9,2.60,
	-68.9,-947.0,-68.6,-928.4,2.60, -68.8,-937.9,-54.6,-938.0,2.60, -68.4,-648.3,-67.1,-629.7,2.60,
	-67.8,-302.9,-68.2,-262.4,2.60, -67.5,-838.8,-70.8,-839.7,2.60, -67.1,-629.7,-48.5,-629.5,2.60,
	-66.4,-803.4,-67.5,-838.8,2.60, -64.4,-486.2,-64.4,-477.6,2.60, -64.4,-486.2,-45.6,-486.1,4.55,
	-63.6,637.5,-63.1,587.8,2.60, -63.1,587.8,-38.9,587.3,2.60, -63.0,650.9,-63.6,637.5,2.60,
	-62.9,286.1,-39.4,286.4,4.55, -62.8,269.1,-62.9,286.1,2.60, -62.6,-591.1,-63.0,-565.3,2.60,
	-58.1,261.6,-62.8,269.1,2.60, -55.3,-1011.3,180.6,-1009.3,4.55, -55.1,-1071.8,393.0,-1070.3,4.55,
	-52.8,256.8,-58.1,261.6,2.60, -52.8,-847.5,3.9,-847.5,2.60, -51.1,-758.1,3.0,-759.2,2.60,
	-50.7,-738.5,-9.4,-738.9,2.60, -50.4,808.4,-22.3,808.5,4.55, -49.7,-262.6,-149.6,-262.3,2.60,
	-49.4,-675.7,-75.1,-674.9,2.60, -49.3,295.0,-48.7,298.1,2.60, -49.2,286.3,-49.3,295.0,2.60,
	-49.0,661.5,-49.0,651.0,2.60, -48.7,298.1,-40.7,298.2,2.60, -48.2,663.2,-49.0,661.5,2.60,
	-47.9,-601.4,29.3,-601.7,2.60, -47.7,-591.7,-62.6,-591.1,2.60, -47.5,-581.8,13.0,-581.4,4.55,
	-46.1,665.8,-48.2,663.2,2.60, -45.6,-486.1,169.0,-485.7,4.55, -44.5,-407.4,168.6,-406.9,4.55,
	-44.5,-725.0,-50.4,-724.6,2.60, -43.8,697.8,-43.5,670.9,2.60, -43.5,670.9,-46.1,665.8,2.60,
	-43.5,670.9,-22.8,671.1,2.60, -41.3,-203.7,-30.4,-203.9,2.60, -40.5,-248.0,217.3,-248.3,4.55,
	-39.4,286.4,-29.6,286.0,4.55, -38.9,587.3,-23.3,587.8,2.60, -36.3,-23.6,-19.5,-22.6,2.60,
	-32.5,143.1,29.5,143.2,2.60, -31.4,206.6,160.9,207.4,4.55, -30.4,-203.9,-27.6,-201.3,2.60,
	-30.2,257.3,-52.8,256.8,2.60, -30.1,1045.9,-22.7,1046.7,4.55, -28.4,344.2,254.8,344.3,4.55,
	-27.6,-201.3,-27.5,-196.8,2.60, -27.5,-196.8,-26.8,-177.4,2.60, -27.0,-183.3,-20.2,-183.3,2.60,
	-26.9,-179.5,-20.2,-179.6,2.60, -26.9,419.9,154.2,419.8,4.55, -26.8,-177.4,-25.5,-175.9,2.60,
	-26.0,-285.2,-26.2,-248.1,2.60, -25.5,-175.9,-20.2,-175.9,2.60, -25.4,-559.5,-25.8,-581.7,2.60,
	-25.2,-643.1,-24.8,-601.5,2.60, -25.1,496.2,155.6,495.8,4.55, -25.0,-623.8,29.1,-624.0,2.60,
	-23.4,572.7,158.5,572.8,4.55, -23.3,599.7,-63.2,599.5,2.60, -23.0,-696.3,-22.8,-659.3,2.60,
	-22.7,1046.7,-15.8,1047.4,4.55, -22.5,698.0,-43.8,697.8,2.60, -22.5,888.2,338.9,888.1,4.55,
	-22.0,729.7,339.1,729.8,4.55, -20.2,-175.9,-8.8,-175.8,2.60, -20.2,-179.6,-8.8,-179.7,2.60,
	-20.2,-183.3,-8.8,-183.2,2.60, -19.5,-22.6,6.8,-22.6,2.60, -19.4,285.7,-29.6,286.0,4.55,
	-16.4,-643.1,-16.3,-659.5,2.60, -15.8,1047.4,152.1,1048.2,4.55, -15.4,-119.3,-15.6,-96.0,2.60,
	-15.3,-7.9,-35.9,-7.6,2.60, -14.2,143.1,-13.9,96.4,2.60, -13.9,96.4,14.3,96.5,2.60, -10.2,-197.1,-27.5,-196.8,2.60,
	-9.3,-725.5,-44.5,-725.0,2.60, -8.8,-175.8,-3.4,-175.7,2.60, -8.8,-179.7,-3.4,-179.8,2.60,
	-8.8,-183.2,-3.4,-183.2,2.60, -7.3,-124.1,-7.2,-131.6,2.60, -7.2,-131.6,-7.2,-142.5,2.60,
	-7.2,-142.5,-7.1,-143.6,2.60, -7.1,-143.6,-5.9,-145.7,2.60, -7.0,-195.3,-10.2,-197.1,2.60,
	-6.7,-121.9,-7.3,-124.1,2.60, -6.4,-22.5,-6.6,-48.7,2.60, -5.9,-145.7,-6.3,-156.0,2.60, -5.4,-96.1,-36.9,-95.9,2.60,
	-4.8,572.7,-3.3,650.9,2.60, -4.7,-193.0,-7.0,-195.3,2.60, -4.6,-118.4,-4.0,-125.9,2.60,
	-4.5,-143.4,-5.9,-145.7,2.60, -4.5,-142.5,-4.5,-143.4,2.60, -4.2,-131.6,-4.5,-142.5,2.60,
	-4.0,-97.7,-5.4,-96.1,2.60, -4.0,-125.9,-4.2,-131.6,2.60, -4.0,-110.2,-4.0,-97.7,2.60, -3.5,539.3,19.4,539.1,2.60,
	-3.4,-189.4,-4.7,-193.0,2.60, -3.4,-183.2,-3.4,-189.4,2.60, -3.3,-156.0,-3.4,-183.2,2.60,
	-3.2,572.7,-3.5,539.3,2.60, -1.8,-113.4,-6.7,-121.9,2.60, -1.8,-113.4,-4.0,-110.2,2.60,
	-1.1,-902.5,-1.1,-961.3,2.60, 0.6,96.4,0.5,143.2,2.60, 1.8,-836.4,-52.6,-836.0,2.60, 2.2,286.5,-19.4,285.7,4.55,
	3.3,-720.0,-50.3,-719.4,2.60, 4.0,-156.0,3.6,-117.1,2.60, 4.8,496.0,4.8,532.9,2.60, 4.8,532.9,-24.6,532.9,2.60,
	9.9,808.7,-22.3,808.5,4.55, 9.9,808.7,338.6,809.0,4.55, 11.6,160.4,0.5,143.2,2.60, 16.6,-200.9,16.9,-155.9,2.60,
	21.1,-643.1,21.2,-659.4,2.60, 21.4,-155.9,21.2,-139.5,2.60, 29.0,-643.1,-25.2,-643.1,2.60,
	29.3,-601.7,29.0,-643.1,2.60, 30.1,681.5,63.4,681.8,2.60, 30.2,669.0,30.1,681.5,2.60, 44.3,650.8,44.1,669.2,2.60,
	45.8,-893.0,47.3,-659.3,4.55, 45.9,-961.0,45.8,-893.0,4.55, 63.3,-485.9,62.0,-155.7,4.55,
	63.4,681.8,63.5,669.3,2.60, 63.5,669.3,30.2,669.0,2.60, 63.6,495.7,68.2,650.7,4.55, 83.0,-675.2,83.1,-659.2,2.60,
	87.6,-155.6,87.8,-90.4,4.55, 90.3,-156.2,90.3,-155.6,2.60, 90.4,-192.1,90.3,-156.2,2.60,
	90.7,-659.1,90.6,-578.8,4.55, 100.1,622.2,100.6,650.7,2.60, 109.2,-202.5,109.7,-155.6,2.60,
	144.0,-186.9,144.0,-190.2,2.60, 144.5,-964.6,144.5,-961.5,4.55, 144.5,-961.5,144.5,-957.7,4.55,
	144.5,-957.7,145.7,-745.8,4.55, 149.5,650.7,148.6,729.8,4.55, 152.8,286.9,2.2,286.5,4.55,
	158.5,572.8,159.8,650.7,4.55, 159.4,612.9,240.1,612.6,2.60, 159.5,619.7,140.9,619.7,2.60,
	164.8,-659.0,164.7,-639.6,2.60, 166.8,-124.7,199.0,-124.1,2.60, 166.9,-145.4,166.7,-73.0,4.55,
	168.3,-167.2,166.9,-145.4,4.55, 168.6,-192.1,168.3,-167.2,4.55, 180.4,-964.8,180.4,-961.3,4.55,
	180.4,-961.3,180.4,-957.6,4.55, 180.5,-939.8,180.4,-957.6,2.60, 182.0,-1378.3,180.4,-964.8,4.55,
	189.5,-155.5,188.5,-190.3,2.60, 199.0,-124.1,201.2,-126.4,2.60, 201.2,-126.4,201.2,-155.5,2.60,
	218.3,-234.9,222.0,-167.4,2.60, 219.8,-731.3,220.5,-667.4,4.55, 220.1,-960.6,221.1,-739.0,4.55,
	220.5,-667.4,227.7,-651.9,4.55, 222.0,-167.4,223.2,-155.5,2.60, 227.7,-651.9,227.5,-485.7,4.55,
	240.1,573.5,240.1,612.6,2.60, 240.1,612.6,248.4,612.8,2.60, 242.0,639.4,261.4,649.2,2.60,
	246.2,-155.4,243.9,207.3,4.55, 248.4,612.8,255.4,614.1,2.60, 255.4,614.1,260.8,619.4,2.60,
	256.5,573.7,257.2,588.4,4.55, 257.2,588.4,258.4,592.6,4.55, 258.4,592.6,260.3,596.0,4.55,
	260.3,596.0,265.0,601.8,4.55, 261.4,649.2,261.9,661.4,2.60, 261.4,649.2,289.6,644.6,2.60,
	261.9,661.4,323.0,661.7,2.60, 265.0,601.8,271.3,608.2,4.55, 276.8,-111.9,277.1,-121.7,2.60,
	290.4,578.2,290.8,591.3,2.60, 290.8,591.3,292.7,598.8,2.60, 305.0,-235.4,310.2,-168.6,4.55,
	310.2,-168.6,309.9,-155.3,4.55, 312.0,-938.5,312.2,-930.8,2.60, 312.2,-930.8,314.8,-927.7,2.60,
	314.7,-942.1,312.0,-938.5,2.60, 314.8,-927.7,353.9,-928.9,2.60, 325.6,-155.2,322.3,207.9,4.55,
	330.6,445.9,331.8,589.5,4.55, 331.8,589.5,336.0,596.9,4.55, 336.0,596.9,340.1,603.1,4.55,
	339.0,-165.9,337.6,-189.0,2.60, 339.0,-155.2,339.0,-165.9,2.60, 340.1,603.1,338.6,809.0,4.55,
	353.3,-941.9,314.7,-942.1,2.60, 353.3,-941.9,353.9,-928.9,4.55, 353.8,-960.2,353.3,-941.9,4.55,
	353.9,-928.9,355.6,-658.3,4.55, 355.6,-658.3,359.0,-647.1,2.60, 359.0,-647.1,359.1,-616.1,2.60,
	380.2,-622.9,380.1,-658.3,2.60, 387.0,-658.3,386.9,-696.2,2.60, 393.0,-1008.3,393.3,-960.2,4.55,
	404.3,-143.9,404.3,-72.4,4.55, 406.0,445.1,407.9,596.2,4.55, 409.2,-154.8,404.3,-143.9,4.55,
	410.3,-658.3,409.2,-154.8,4.55, 440.2,-639.1,453.0,-639.0,2.60, 440.3,-658.1,440.2,-639.1,2.60,
	444.2,-194.6,444.1,-154.7,2.60, 453.0,-639.0,453.1,-658.1,2.60, 454.4,-695.0,454.9,-658.1,2.60,
	481.0,299.2,484.0,595.6,4.55, 481.9,-247.1,482.4,-164.0,4.55, 482.4,-164.0,483.4,-145.6,4.55,
	483.4,-145.6,483.5,-121.9,4.55, 483.5,-121.9,483.6,284.7,4.55, 483.5,-121.9,497.3,-121.8,2.60,
	483.7,-657.9,483.0,-564.1,4.55, 484.0,595.6,483.8,660.1,4.55, 484.1,-884.9,483.7,-657.9,4.55,
	485.0,-959.9,484.1,-884.9,4.55, 485.0,-978.2,520.3,-978.1,2.60, 485.3,-1179.9,485.0,-959.9,4.55,
	492.3,-993.7,485.1,-994.1,2.60, 495.7,-992.8,492.3,-993.7,2.60, 497.3,-121.8,498.6,-123.8,2.60,
	498.6,-123.8,499.0,-138.3,2.60, 499.0,-138.3,500.7,-140.1,2.60, 500.1,-991.0,495.7,-992.8,2.60,
	500.7,-140.1,528.1,-140.0,2.60, 508.7,-683.1,508.4,-657.9,2.60, 511.7,-183.6,511.6,-200.7,2.60,
	511.8,-175.0,511.7,-183.6,2.60, 511.9,-154.4,511.8,-175.0,2.60, 512.0,-140.1,511.9,-154.4,2.60,
	519.8,-991.0,500.1,-991.0,2.60, 520.3,-978.1,523.0,-978.8,2.60, 522.0,-990.5,519.8,-991.0,2.60,
	523.0,-978.8,524.5,-981.2,2.60, 523.8,-989.0,522.0,-990.5,2.60, 524.5,-981.2,524.6,-987.3,2.60,
	524.6,-987.3,523.8,-989.0,2.60, 540.3,-122.0,562.9,-122.0,2.60, 552.2,-657.9,552.2,-649.4,2.60,
	552.2,-626.3,552.2,-622.5,2.60, 552.2,-649.4,552.2,-626.3,2.60, 556.7,292.4,559.7,595.0,4.55,
	557.7,-792.5,556.3,-657.9,4.55, 558.0,-959.7,557.7,-792.5,4.55, 562.0,-246.9,563.0,-154.2,4.55,
	563.0,-154.2,562.2,207.8,4.55, 572.6,-988.1,572.8,-959.7,5.35, 573.9,-1007.0,572.6,-988.1,5.35,
	604.6,-959.6,602.8,-657.7,4.55, 604.7,-657.7,604.1,-621.2,2.60, 610.1,-154.2,610.3,-180.7,2.60,
	610.3,-180.7,605.1,-189.9,2.60, 617.8,-657.7,617.6,-590.4,4.55, 620.6,-154.2,620.6,-129.7,2.60,
	620.6,-129.7,642.0,-129.7,2.60, 632.6,292.0,636.4,594.3,4.55, 642.2,-154.2,639.8,83.9,4.55,
	644.8,-657.6,645.1,-673.7,2.60, 645.1,-673.7,690.8,-673.7,2.60, 650.9,594.2,650.3,804.1,4.55,
	674.5,-673.7,674.8,-657.4,2.60, 690.5,-801.3,691.2,-590.4,4.55, 690.9,-637.1,711.3,-636.7,2.60,
	691.4,-959.3,690.5,-801.3,4.55, 696.9,608.6,696.8,593.9,2.60, 702.2,-694.1,701.9,-668.2,2.60,
	710.7,608.6,696.9,608.6,2.60, 710.7,608.6,712.2,593.8,2.60, 711.3,515.8,712.4,585.6,4.55,
	711.3,-636.7,710.9,-657.2,2.60, 712.4,585.6,712.2,593.8,4.55, 720.4,610.5,710.7,608.6,2.60,
	722.1,-153.9,717.9,209.2,4.55, 728.6,593.6,727.7,1003.8,4.55, 728.7,623.8,754.4,623.9,2.60,
	728.7,-1066.3,730.0,-959.2,4.55, 728.7,610.6,720.4,610.5,2.60, 736.6,516.0,736.4,593.6,2.60,
	740.5,-931.7,765.0,-931.9,2.60, 742.2,-657.1,743.6,-636.8,2.60, 743.6,-636.8,764.2,-636.9,2.60,
	751.5,-110.9,751.6,-123.0,2.60, 764.4,-656.9,763.8,-589.9,4.55, 765.0,-937.1,778.7,-937.1,2.60,
	765.1,-959.2,764.4,-656.9,4.55, 776.5,-244.4,778.2,-163.8,4.55, 778.2,-163.8,779.8,-153.6,4.55,
	778.7,-941.9,793.2,-941.8,2.60, 778.7,-937.1,778.7,-941.9,2.60, 779.8,-153.6,781.1,-146.6,4.55,
	781.1,-146.6,785.3,-73.6,4.55, 793.2,-941.8,793.0,-959.1,2.60, 804.5,-1090.2,805.8,-959.1,4.55,
	805.9,625.8,827.6,625.7,2.60, 806.0,593.1,805.1,806.5,4.55, 827.1,-95.2,825.7,-133.6,2.60,
	836.0,-142.7,839.4,-137.3,6.15, 839.1,-953.4,843.1,-944.8,2.60, 839.3,-959.1,839.1,-953.4,2.60,
	839.4,-137.3,841.2,-132.1,6.15, 841.2,-132.1,842.1,-126.0,6.15, 842.1,-126.0,863.5,290.5,6.15,
	842.6,-117.8,874.8,-119.1,2.60, 843.1,-944.8,846.3,-929.4,2.60, 843.1,-944.8,906.8,-945.0,2.60,
	846.3,-929.4,846.5,-910.1,2.60, 853.6,-245.1,855.7,-152.8,4.55, 864.4,-1002.5,863.7,-959.0,2.60,
	867.1,-656.9,867.7,-401.9,4.55, 868.7,510.1,868.9,559.7,6.15, 868.9,559.7,871.3,576.4,6.15,
	871.3,576.4,873.9,584.5,6.15, 873.9,584.5,877.3,592.7,6.15, 877.3,592.7,883.2,606.0,6.15,
	883.2,606.0,885.0,612.3,6.15, 885.0,612.3,886.1,618.7,6.15, 886.1,618.7,886.4,628.0,6.15,
	897.6,576.1,871.3,576.4,2.60, 899.3,579.0,897.6,576.1,2.60, 899.7,592.5,899.3,579.0,2.60,
	906.8,-945.0,906.8,-958.9,2.60, 906.8,-945.0,907.0,-929.2,2.60, 907.0,-929.2,846.3,-929.4,2.60,
	925.8,697.7,926.4,592.3,2.60, 927.8,-401.3,934.3,-162.1,4.55, 932.9,-700.1,933.1,-656.8,4.55,
	932.9,-958.9,933.4,-916.4,2.60, 934.3,-162.1,938.9,-153.1,4.55, 938.9,-153.1,942.8,-145.5,4.55,
	942.8,-145.5,945.3,-80.5,4.55, 943.3,-1147.2,943.0,-958.9,4.55, 943.7,-121.8,905.9,-119.4,2.60,
	959.4,553.4,962.6,580.2,4.55, 962.6,580.2,964.5,601.7,4.55, 964.5,601.7,963.7,697.6,4.55,
	969.5,-940.1,993.6,-940.3,2.60, 969.5,-958.8,968.9,-795.9,4.55, 971.7,-656.7,971.8,-602.5,4.55,
	981.7,-958.8,981.7,-1010.1,2.60, 1011.4,-244.3,1013.5,-152.8,4.55, 1011.8,-1001.7,1011.6,-958.8,2.60,
	1034.5,-152.7,1038.5,-67.6,4.55, 1040.7,583.9,1043.5,591.7,4.55, 1040.7,573.1,1040.7,583.9,4.55,
	1041.0,526.7,1042.4,560.3,4.55, 1042.4,560.3,1040.7,573.1,4.55, 1043.5,591.7,1043.0,645.1,5.35,
	1043.5,591.7,1046.4,583.7,4.55, 1046.1,574.1,1042.4,560.3,4.55, 1046.4,583.7,1046.1,574.1,4.55,
	1053.2,-967.1,1055.4,-950.2,4.55, 1053.5,-1342.1,1053.2,-967.1,4.55, 1054.9,-760.1,1055.1,-656.2,4.55,
	1055.1,-656.2,1053.8,-529.2,4.55, 1055.4,-950.2,1055.4,-881.8,4.55, 1070.9,-676.3,1071.7,-674.4,2.60,
	1071.7,-674.4,1104.2,-674.7,2.60, 1071.9,-689.4,1070.9,-676.3,2.60, 1073.0,-691.0,1071.9,-689.4,2.60,
	1091.0,-243.7,1091.8,-152.6,4.55,
]
