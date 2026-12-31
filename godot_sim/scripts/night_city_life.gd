class_name NightCityLifeController
extends Node3D
## Night-city atmosphere: curb & driveway parked cars, lit Craftsman windows + porch sconces,
## 6 pooled warm porch lights and golden-hour dust motes.
##
## Usage:  var n := NightCityLifeController.new(); add_child(n); n.setup(world_data, weather_ctrl, v5_inst)
##
## wd.traffic_lanes only carries primary/secondary/tertiary arterials (which also carry live AI
## traffic), so residential curb lines come from RESIDENTIAL_CENTERLINES below: the same
## data/osm_fma9.json ways that roads_v7_seamless.glb was built from, in Godot (x, z) metres,
## simplified to 0.25 m. Any "residential" lane later added to wd.traffic_lanes is merged in too.

const RES_HALF_ROAD: float = 4.55          # Matches build_v6 residential curb-to-curb half width
const CURB_OFFSET: float = 3.1
const MIN_CAR_SPACING: float = 14.0
const CAR_CULL_DIST: float = 260.0
const GLOW_PEAK_ENERGY: float = 3.4
const PORCH_LIGHT_COUNT: int = 6
const PORCH_LIGHT_ENERGY: float = 2.4
const HOME_TARGET: int = 92
const MOTE_LAYER_MASK: int = 8             # Seen by player/cab/chase cameras, NOT by mirrors (cull 1|2)
const BUILDINGS_GLB: String = "res://assets_v4/buildings_inner_v4.glb"
const STATION_GLB: String = "res://assets_v4/station9_v4_pbr.glb"
const ROADS_GLB: String = "res://assets_v4/roads_v7_seamless.glb"
const TERRAIN_GLB: String = "res://assets_v4/terrain_roads_v4.glb"
const GROUND_CELL: float = 8.0

# [glb, half_width, half_length, height, spawn weight] measured from the GLB AABBs
const CAR_MODELS: Dictionary = {
	"tesla":  ["res://assets_v4/car_tesla_y.glb",        0.98, 2.38, 1.71, 0.19],
	"subaru": ["res://assets_v4/car_green_subaru.glb",   1.13, 2.34, 2.04, 0.19],
	"sedan":  ["res://assets_v4/car_black_sedan.glb",    1.03, 2.41, 1.56, 0.20],
	"suv":    ["res://assets_v4/car_white_suv.glb",      1.05, 2.36, 1.57, 0.20],
	"hatch":  ["res://assets_v4/car_teal_hatchback.glb", 1.07, 2.23, 1.74, 0.18],
	"van":    ["res://assets_v4/car_delivery_van.glb",   1.63, 2.95, 3.67, 0.04],
}

# [street, car quota, anchor x, anchor z] — cars fill outward from each anchor
const CURB_PLAN: Array = [
	["SE 40th Ave",     9,   75.0,  -40.0],
	["SE 38th Ave",     8, -145.0,  -30.0],
	["SE Madison St",   5,  -30.0, -243.0],
	["SE Main St",      5,  -30.0, -320.0],
	["SE Salmon St",    4,  -40.0, -407.0],
	["SE Taylor St",    4,  -40.0, -487.0],
	["SE Yamhill St",   4,  -40.0, -573.0],
	["SE Stephens St",  2,  -90.0,  126.0],
	["SE Harrison St",  3,  -20.0,  205.0],
	["SE 37th Ave",     3, -270.0,  -60.0],
	["SE Washington St",3,  -60.0, -884.0],   # Laurelhurst Park blocks from here north
	["SE Oak St",       4, -120.0, -1071.0],
	["SE 37th Ave",     3, -272.0, -960.0],
]

# Hand-built Station 9 neighbours (no walkin_colliders entry): Rect2(x, z, w, d)
const NEIGHBOR_BLOCKS: Array = [
	Rect2(-27.8, -68.4, 40.4, 11.4),   # Cesar Apartments north wing
	Rect2(-27.8, -53.8, 12.6, 29.5),   # Cesar Apartments west wing
	Rect2( 10.0, -53.4, 12.4, 35.0),   # Cesar Apartments east wing
	Rect2(-17.4,  18.6, 18.4,  8.9),   # 1722 SE 39th sage Craftsman
]

# Residential centerlines per street: flat [x, z, x, z, ...] polylines
const RESIDENTIAL_CENTERLINES: Dictionary = {
	"NE 41st Ave": [[182.0, -1378.3, 181.5, -1391.8, 180.0, -1411.4]],
	"NE 43rd Ave": [[342.9, -1365.4, 340.1, -1375.2, 340.3, -1399.8, 339.5, -1412.8]],
	"NE Floral Pl": [[-499.9, -1357.7, -499.8, -1369.4]],
	"NE Laurelhurst Pl": [[-232.4, -1399.1, -233.6, -1411.1]],
	"NE Meikle Pl": [[260.8, -1346.9, 260.7, -1395.2, 260.0, -1407.7]],
	"SE 33rd Ave": [[-590.9, -1276.5, -596.5, -1264.1, -613.6, -1229.7]],
	"SE 34th Ave": [[-562.8, -962.5, -564.0, -882.7, -564.1, -804.0, -563.7, -725.5], [-566.5, -157.7, -566.2, 15.7, -566.7, 124.0, -566.1, 204.1, -566.6, 363.6], [-563.7, -725.5, -565.3, -401.5, -566.6, -329.7, -566.9, -250.5, -566.5, -157.7]],
	"SE 35th Ave": [[-470.2, -1072.1, -470.2, -962.3, -470.7, -883.3, -470.5, -725.3], [-493.2, -157.5, -493.4, -15.5, -493.1, 124.4, -494.7, 205.8], [-459.1, -408.3, -460.3, -250.1, -459.4, -157.4], [-458.7, -487.0, -459.1, -408.3], [-457.9, -725.2, -458.7, -487.0]],
	"SE 35th Pl": [[-413.3, -157.1, -413.5, -88.8, -411.2, 292.6, -412.4, 364.8]],
	"SE 36th Ave": [[-350.8, -565.8, -352.1, -408.1, -352.0, -328.4, -351.6, -321.8, -352.4, -249.6, -351.6, -157.1], [-337.5, -157.1, -337.5, -125.6], [-337.5, -125.6, -337.3, 21.6, -339.4, 206.3]],
	"SE 37th Ave": [[-274.4, -1072.2, -274.1, -961.8, -275.6, -486.6, -276.7, -407.9, -276.4, -255.0, -275.9, -249.3], [-271.6, -156.9, -267.5, -147.3, -265.8, -89.9, -265.6, -22.2, -266.2, 47.4, -266.0, 126.1, -264.6, 206.5, -264.7, 280.1], [-264.6, 290.9, -263.7, 365.4], [-276.2, -209.9, -276.6, -166.9, -271.6, -156.9], [-275.9, -249.3, -276.2, -209.9]],
	"SE 38th Ave": [[-125.6, -156.2, -126.2, -22.5, -125.3, 127.5, -125.0, 420.7], [-168.1, -407.7, -168.4, -247.9, -167.3, -156.5], [-161.7, -962.2, -162.2, -882.1, -163.4, -803.3, -162.3, -796.2, -162.3, -724.0, -163.5, -644.4, -162.6, -633.8, -162.6, -573.1, -164.8, -556.6, -164.3, -495.7, -166.3, -486.4]],
	"SE 40th Ave": [[90.7, -659.1, 90.6, -578.8], [63.3, -485.9, 62.0, -155.7], [87.6, -155.6, 87.8, -90.4, 86.1, 207.1]],
	"SE 41st Ave": [[144.5, -957.7, 145.7, -745.8, 146.5, -742.8, 147.6, -741.2], [169.0, -485.7, 168.6, -406.9, 168.9, -248.2, 168.6, -192.1, 168.3, -167.2, 166.9, -145.4, 166.7, -73.0], [182.0, -1378.3, 180.4, -964.8], [166.6, 213.5, 164.8, 286.9], [154.2, 419.8, 154.3, 427.0], [167.2, 202.1, 167.2, 202.1], [144.5, -964.6, 144.5, -961.5], [180.4, -961.3, 180.4, -957.6], [152.8, 286.9, 154.2, 344.3, 154.2, 419.8], [166.7, -73.0, 166.5, 202.1], [144.5, -961.5, 144.5, -957.7], [180.4, -964.8, 180.4, -961.3]],
	"SE 42nd Ave": [[246.2, -155.4, 243.9, 207.3], [220.1, -960.6, 221.1, -739.0], [221.1, -739.0, 219.8, -731.3, 220.5, -667.4, 227.7, -651.9, 227.5, -485.7], [254.2, 207.3, 254.6, 292.5], [254.6, 292.5, 255.1, 392.9], [217.3, -248.3, 218.3, -234.9]],
	"SE 43rd Ave": [[353.8, -960.2, 353.3, -941.9, 353.9, -928.9, 355.6, -658.3], [301.6, -310.6, 305.0, -235.4, 310.2, -168.6, 309.9, -155.3], [329.7, 207.9, 330.7, 290.3], [325.6, -155.2, 322.3, 207.9]],
	"SE Alder Ct": [[46.3, -812.1, 78.6, -812.1]],
	"SE Alder St": [[145.4, -811.4, 354.8, -811.3], [-570.3, -804.1, -470.6, -804.3, -163.4, -803.3, -51.9, -803.4]],
	"SE Ankeny St": [[-243.6, -1310.6, -211.3, -1320.2, -168.0, -1334.3, -153.9, -1338.2, -124.2, -1344.2, -109.9, -1346.4, -82.0, -1349.0, -64.4, -1349.9, -53.5, -1349.8], [-53.5, -1349.8, -29.0, -1348.9, -12.5, -1347.4, 2.7, -1345.4, 17.0, -1342.7, 31.9, -1339.3, 46.0, -1335.3, 75.0, -1325.6, 89.8, -1321.2, 104.8, -1317.4, 120.2, -1314.2, 137.3, -1311.3, 152.5, -1309.5, 181.8, -1308.3], [-447.1, -1279.1, -435.3, -1276.8, -428.2, -1276.3, -419.0, -1276.8, -402.1, -1279.4, -364.3, -1283.1, -348.7, -1285.4, -326.3, -1289.4, -308.4, -1293.2], [-590.9, -1276.5, -566.7, -1276.4, -560.5, -1277.0, -548.6, -1279.7, -528.3, -1286.9, -519.4, -1289.3, -511.4, -1290.6, -499.5, -1291.5, -491.5, -1291.3, -483.1, -1290.1, -476.5, -1288.7, -447.1, -1279.1], [-308.4, -1293.2, -243.6, -1310.6]],
	"SE Ash St": [[-54.4, -1230.8, 181.4, -1228.4, 193.5, -1229.4, 207.6, -1231.4, 217.5, -1233.8, 229.0, -1237.6, 254.5, -1247.9, 269.4, -1252.6, 283.2, -1255.9, 297.7, -1258.3, 312.3, -1259.7]],
	"SE Clay St": [[-265.8, -89.9, -169.5, -90.1], [166.7, -73.0, 324.8, -72.8], [32.6, -87.4, 87.8, -90.4]],
	"SE Floral Pl": [[-499.9, -1357.7, -499.5, -1291.5]],
	"SE Grant Ct": [[-125.0, 420.7, -26.9, 419.9, 154.2, 419.8]],
	"SE Grant St": [[-28.4, 344.2, 254.8, 344.3], [-566.6, 363.6, -412.4, 364.8, -263.7, 365.4, -125.0, 365.1]],
	"SE Harrison St": [[-573.2, 202.3, -557.9, 206.0, -411.7, 205.3, -339.4, 206.3, -125.4, 206.9, -31.4, 206.6, 160.9, 207.4], [172.3, 207.4, 243.9, 207.3, 333.2, 207.9]],
	"SE Laurelhurst Pl": [[-232.4, -1399.1, -232.8, -1388.0, -233.7, -1378.6, -235.9, -1368.3, -238.6, -1359.9, -242.0, -1351.4, -247.8, -1340.4, -265.5, -1315.9, -271.0, -1303.2]],
	"SE Lincoln St": [[2.2, 286.5, -19.4, 285.7, -29.6, 286.0], [-602.5, 284.9, -479.1, 285.2, -420.9, 286.0, -270.1, 285.5], [335.0, 294.2, 345.3, 294.1], [326.5, 294.2, 263.9, 294.2, 254.6, 292.5, 239.4, 287.0, 234.9, 286.6, 164.8, 286.9], [-62.9, 286.1, -39.4, 286.4, -29.6, 286.0], [-259.3, 285.5, -62.9, 286.1], [-270.1, 284.8, -270.1, 284.8], [331.3, 290.3, 331.3, 290.3], [152.8, 286.9, 2.2, 286.5], [164.8, 286.9, 152.8, 286.9]],
	"SE Madison St": [[-572.2, -250.5, -275.9, -249.3, -168.4, -247.9], [218.3, -234.9, 305.0, -235.4], [-40.5, -248.0, 217.3, -248.3]],
	"SE Main St": [[-572.0, -329.7, -459.8, -329.4, -352.0, -328.4, -77.0, -326.9, 56.3, -327.6, 62.6, -326.6, 190.4, -327.3, 201.7, -324.2, 222.3, -312.6, 230.1, -311.0, 301.6, -310.6, 319.4, -310.9, 327.4, -313.9, 343.0, -325.5, 348.1, -327.1]],
	"SE Market St": [[-265.6, -22.2, -36.3, -22.5], [-566.2, -16.7, -493.4, -15.5]],
	"SE Mill St": [[-266.2, 47.4, -125.8, 47.8]],
	"SE Morrison Ct": [[46.8, -739.2, 79.8, -739.3]],
	"SE Morrison St": [[147.6, -741.2, 151.3, -738.8, 157.6, -738.2, 221.1, -739.0], [221.1, -739.0, 355.1, -738.4], [-570.8, -725.5, -563.7, -725.5], [-563.7, -725.5, -275.0, -724.8, -162.3, -724.0, -50.4, -724.6]],
	"SE Oak Ct": [[-55.3, -1011.3, 180.6, -1009.3]],
	"SE Oak St": [[-530.3, -1072.3, -274.4, -1072.2], [-55.1, -1071.8, 180.8, -1070.9]],
	"SE Peacock Lane": [[45.9, -961.0, 45.8, -893.0, 47.3, -659.3]],
	"SE Pine St": [[-54.8, -1151.1, 181.1, -1149.6, 196.3, -1150.2, 209.5, -1151.5, 222.1, -1153.4, 237.8, -1157.1, 253.0, -1162.0, 281.1, -1173.3, 295.0, -1177.3, 309.0, -1179.8, 322.7, -1180.9]],
	"SE Salmon St": [[-572.1, -408.4, -459.1, -408.3], [-459.1, -408.3, -44.5, -407.4], [168.6, -406.9, 333.8, -405.8], [-44.5, -407.4, 168.6, -406.9]],
	"SE Stephens St": [[-266.0, 126.1, -125.3, 127.5, -32.8, 127.9], [-566.7, 124.0, -493.1, 124.4]],
	"SE Taylor St": [[169.0, -485.7, 227.5, -485.7], [-458.7, -487.0, -64.4, -486.2], [-571.7, -486.5, -564.9, -486.5], [-45.6, -486.1, 169.0, -485.7], [-64.4, -486.2, -45.6, -486.1]],
	"SE Washington Ct": [[45.8, -885.0, 77.7, -885.0]],
	"SE Washington St": [[144.9, -885.2, 354.0, -885.0], [-564.0, -882.7, -470.7, -883.3, -162.2, -882.1, -53.4, -882.6]],
	"SE Yamhill St": [[-47.5, -581.8, 13.0, -581.4, 27.6, -579.3, 227.6, -578.3, 304.1, -578.8, 313.5, -578.5, 319.7, -576.8, 329.2, -569.1, 335.0, -565.8, 339.5, -564.6, 345.1, -564.1], [-571.2, -566.1, -47.2, -565.3]],
}

var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController
var _rng := RandomNumberGenerator.new()

var _car_scenes: Dictionary = {}          # key -> PackedScene
var _car_body: StaticBody3D
var _car_positions: Array[Vector2] = []
var _pending_cars: Array = []             # Cars awaiting grounding: {model, pos, dir, road, tint}
var _keepout: Array = []                  # [a: Vector2, b: Vector2, street: String, clearance: float]
var _hydrant_xz: Array[Vector2] = []
var _obstacle_xz: PackedVector2Array = PackedVector2Array()   # Tree trunks, light poles, sign posts

var _glow_xforms: Array[Transform3D] = []
var _glow_mat: StandardMaterial3D
var _glow_mmi: MultiMeshInstance3D
var _porch_points: Array[Vector3] = []
var _porch_lights: Array[OmniLight3D] = []
var _motes: GPUParticles3D

var _glow_ramp: float = -1.0
var _pool_tick: float = 1.0
var _last_cam_pos := Vector3(1e9, 1e9, 1e9)


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary) -> void:
	if wd == null or wx == null:
		push_warning("NightCityLifeController: WorldData / WeatherLightingController missing")
		return
	if _wd != null:
		return   # Already built
	_wd = wd
	_wx = wx
	_rng.seed = 9092025
	_build_parked_cars(instances_dict)
	_build_windows_and_porches(instances_dict)
	_build_glow_multimesh()
	_build_porch_light_pool()
	_build_dust_motes()
	_apply_night_ramp()
	print("  NightCityLife: %d curb cars + %d driveway cars | %d homes, %d lit windows, %d porch sconces, %d neighbour windows | %d glow quads in 1 MultiMesh" % [
		stats.get("curb_cars", 0), stats.get("driveway_cars", 0), stats.get("homes", 0),
		stats.get("lit_windows", 0), stats.get("sconces", 0), stats.get("neighbor_windows", 0),
		_glow_xforms.size()])


# =============================================================================
# PARKED CARS
# =============================================================================

func _build_parked_cars(instances_dict: Dictionary) -> void:
	for key: String in CAR_MODELS:
		var path: String = CAR_MODELS[key][0]
		if ResourceLoader.exists(path):
			var sc := load(path) as PackedScene
			if sc:
				_car_scenes[key] = sc
	stats["curb_cars"] = 0
	stats["driveway_cars"] = 0
	stats["curb_by_street"] = {}
	if _car_scenes.is_empty():
		push_warning("NightCityLifeController: no parked car GLBs found")
		return

	_car_body = StaticBody3D.new()
	_car_body.name = "NightLife_ParkedCars_Layer3"
	_car_body.collision_layer = 4
	_car_body.collision_mask = 0
	add_child(_car_body)

	for h in instances_dict.get("hydrants_3d", []):
		_hydrant_xz.append(Vector2(float(h[0]), float(h[2])))
	for h in _wd.hydrants:
		_hydrant_xz.append(Vector2(float(h[0]), float(h[1])))

	for list_name: String in ["conifers", "broadleaves", "streetlights", "signs_stop", "signs_speed20", "signs_pedbike", "signs_streetname", "trimet_poles", "bike_racks"]:
		for r in instances_dict.get(list_name, []):
			_obstacle_xz.append(Vector2(float(r[0]), float(r[2])))

	var streets := _collect_streets()
	_build_keepout(streets)

	_place_driveway_cars()

	var last_model := ""
	for plan in CURB_PLAN:
		var street: String = plan[0]
		var quota: int = plan[1]
		var anchor := Vector2(plan[2], plan[3])
		if not streets.has(street):
			continue
		# Candidate curb slots every 3 m on both kerbs, nearest-to-anchor first (with natural gaps)
		var cands: Array = []
		for line: PackedVector2Array in streets[street]:
			var total := _line_length(line)
			var s := 3.0
			while s < total - 3.0:
				var p := _point_at(line, s)
				if p.distance_to(anchor) < 260.0:
					for side: float in [-1.0, 1.0]:
						cands.append([p.distance_to(anchor) + _rng.randf() * 45.0, line, s, side])
				s += 3.0
		cands.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])

		var placed := 0
		for c in cands:
			if placed >= quota:
				break
			var model := _pick_model(last_model)
			if model == "":
				break
			if _try_place_curb_car(street, c[1], c[2], c[3], model):
				placed += 1
				last_model = model
		var by_street: Dictionary = stats["curb_by_street"]
		by_street[street] = int(by_street.get(street, 0)) + placed
		stats["curb_cars"] = int(stats["curb_cars"]) + placed
	_ground_and_spawn_cars()


func _collect_streets() -> Dictionary:
	var streets: Dictionary = {}   # name -> Array[PackedVector2Array]
	for nm: String in RESIDENTIAL_CENTERLINES:
		var lines: Array = []
		for flat: Array in RESIDENTIAL_CENTERLINES[nm]:
			var line := PackedVector2Array()
			for i in range(0, flat.size() - 1, 2):
				line.append(Vector2(float(flat[i]), float(flat[i + 1])))
			lines.append(line)
		streets[nm] = lines
	for lane in _wd.traffic_lanes:
		if str(lane.get("hw", "")) != "residential":
			continue
		var nm := str(lane.get("name", "")).replace("Southeast ", "SE ").replace("Avenue", "Ave").replace("Street", "St")
		if streets.has(nm):
			continue
		var line := PackedVector2Array()
		for p in lane.get("pts", []):
			line.append(Vector2(float(p[0]), float(p[1])))
		streets[nm] = [line]
	return streets


func _build_keepout(streets: Dictionary) -> void:
	# Cross streets: corner + crosswalk clearance. Arterials (incl. Chavez & all AI traffic): wider.
	for nm: String in streets:
		for line: PackedVector2Array in streets[nm]:
			for i in range(line.size() - 1):
				_keepout.append([line[i], line[i + 1], nm, RES_HALF_ROAD + 5.4])
	var area := Rect2(-660.0, -1480.0, 1060.0, 1980.0)
	for lane in _wd.traffic_lanes:
		var hw := str(lane.get("hw", ""))
		if hw == "residential":
			continue
		var clearance := 12.8 if hw == "primary" else (11.6 if hw == "secondary" else 10.8)
		var pts: Array = lane.get("pts", [])
		for i in range(pts.size() - 1):
			var a := Vector2(float(pts[i][0]), float(pts[i][1]))
			var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
			if area.has_point(a) or area.has_point(b):
				_keepout.append([a, b, "", clearance])


func _line_length(line: PackedVector2Array) -> float:
	var total := 0.0
	for i in range(line.size() - 1):
		total += line[i].distance_to(line[i + 1])
	return total


func _point_at(line: PackedVector2Array, s: float) -> Vector2:
	var left := maxf(s, 0.0)
	for i in range(line.size() - 1):
		var seg := line[i].distance_to(line[i + 1])
		if left <= seg and seg > 0.001:
			return line[i].lerp(line[i + 1], left / seg)
		left -= seg
	return line[line.size() - 1]


func _pick_model(avoid: String) -> String:
	var total := 0.0
	for key: String in _car_scenes:
		if key != avoid:
			total += float(CAR_MODELS[key][4])
	var r := _rng.randf() * total
	for key: String in _car_scenes:
		if key == avoid:
			continue
		r -= float(CAR_MODELS[key][4])
		if r <= 0.0:
			return key
	return "" if _car_scenes.is_empty() else str(_car_scenes.keys()[0])


func _try_place_curb_car(street: String, line: PackedVector2Array, s: float, side: float, model: String) -> bool:
	var half_w: float = CAR_MODELS[model][1]
	var half_l: float = CAR_MODELS[model][2]
	var p := _point_at(line, s)
	var back := _point_at(line, s - half_l)
	var front := _point_at(line, s + half_l)
	if back.distance_to(front) < half_l * 1.9 or p.distance_to((back + front) * 0.5) > 0.22:
		return false   # Street end or tight bend
	var dir := (front - back).normalized() * side   # Right-hand traffic: nose follows its own lane
	var right := Vector2(-dir.y, dir.x)
	var offset := minf(CURB_OFFSET, RES_HALF_ROAD - half_w - 0.12)   # Wide van tucks inward, never over the curb
	var pos := p + right * offset

	for q: Vector2 in [pos, pos + dir * half_l, pos - dir * half_l]:
		if absf(q.x - _wd.chavez_x) <= 10.5:
			return false
		if q.x > -70.0 and q.x < 45.0 and q.y > -62.0 and q.y < 62.0:
			return false   # Station 9 pad
	for other in _car_positions:
		if other.distance_to(pos) < MIN_CAR_SPACING:
			return false
	for hyd in _hydrant_xz:
		if hyd.distance_to(pos) < 5.0:
			return false   # No parking beside a hydrant
	for seg in _keepout:
		if seg[2] == street:
			continue
		if Geometry2D.get_closest_point_to_segment(pos, seg[0], seg[1]).distance_to(pos) < float(seg[3]):
			return false

	for ob in _obstacle_xz:
		var rel := ob - pos
		if absf(rel.dot(dir)) < half_l + 0.35 and absf(rel.dot(right)) < half_w + 0.35:
			return false   # A trunk or post would poke through the bodywork

	var yawed := dir.rotated(deg_to_rad(_rng.randf_range(-1.0, 1.0)))
	_queue_car(model, pos, yawed, true, Color.WHITE)
	return true


func _place_driveway_cars() -> void:
	# May 2025 Street View, seen from SE Chavez (39th):
	#   1734 — maroon minivan side-on in the front yard, nose south
	#   1800 — dark SUV + dark hatchback side by side, nose-in on the shared north driveway
	var specs := [
		["suv",   Vector2(-20.4, 37.9), Vector2(0.0, 1.0), Color(0.24, 0.035, 0.05)],
		["suv",   Vector2(-20.9, 45.55), Vector2(1.0, 0.0), Color(0.23, 0.24, 0.27)],
		["hatch", Vector2(-20.6, 48.15), Vector2(1.0, 0.0), Color(0.20, 0.22, 0.24)],
	]
	for sp in specs:
		if _car_scenes.has(sp[0]):
			_queue_car(sp[0], sp[1], sp[2], false, sp[3])
			stats["driveway_cars"] = int(stats["driveway_cars"]) + 1


func _queue_car(model: String, pos: Vector2, dir: Vector2, on_road: bool, tint: Color) -> void:
	_pending_cars.append({"model": model, "pos": pos, "dir": dir, "road": on_road, "tint": tint})
	_car_positions.append(pos)


func _wheel_points(car: Dictionary) -> Array[Vector2]:
	var half_w: float = CAR_MODELS[car["model"]][1]
	var half_l: float = CAR_MODELS[car["model"]][2]
	var pos: Vector2 = car["pos"]
	var dir: Vector2 = car["dir"]
	var right := Vector2(-dir.y, dir.x)
	var ax := half_l * 0.64
	var tr := minf(half_w * 0.80, 0.95)
	return [pos + dir * ax - right * tr, pos + dir * ax + right * tr, pos - dir * ax - right * tr, pos - dir * ax + right * tr]


func _ground_and_spawn_cars() -> void:
	# The 22 m DEM grid is off from the rendered asphalt by up to ~25 cm, so stand every tyre on
	# the real road / terrain triangles (DEM + 4 cm only if a wheel misses the mesh).
	var road_pts: Array[Vector2] = []
	var yard_pts: Array[Vector2] = []
	for car in _pending_cars:
		(road_pts if car["road"] else yard_pts).append_array(_wheel_points(car))
	var road_y := _sample_mesh_heights(ROADS_GLB, road_pts)
	var yard_y := _sample_mesh_heights(TERRAIN_GLB, yard_pts)

	var ri := 0
	var yi := 0
	var missed := 0
	for car in _pending_cars:
		var wheels: Array[Vector3] = []
		for q in _wheel_points(car):
			var h: float = -1e9
			if car["road"]:
				h = road_y[ri]
				ri += 1
			else:
				h = yard_y[yi]
				yi += 1
			if h < -1e8:
				h = _wd.sample_height(q.x, q.y) + 0.04
				missed += 1
			wheels.append(Vector3(q.x, h, q.y))
		_spawn_car(car["model"], car["pos"], wheels, car["tint"])
	_pending_cars.clear()
	stats["wheels_on_dem_fallback"] = missed


func _sample_mesh_heights(glb: String, points: Array[Vector2]) -> PackedFloat32Array:
	var best := PackedFloat32Array()
	best.resize(points.size())
	best.fill(-1e9)
	if points.is_empty() or not ResourceLoader.exists(glb):
		return best
	var scene := load(glb) as PackedScene
	if scene == null:
		return best
	var near: Dictionary = {}   # Cell of a triangle's first vertex -> wheel indices within reach
	var dem := PackedFloat32Array()
	dem.resize(points.size())
	for i in range(points.size()):
		dem[i] = _wd.sample_height(points[i].x, points[i].y)
		var c := Vector2i(int(floor(points[i].x / GROUND_CELL)), int(floor(points[i].y / GROUND_CELL)))
		for dx in range(-2, 3):
			for dz in range(-2, 3):
				var k := c + Vector2i(dx, dz)
				if not near.has(k):
					near[k] = []
				near[k].append(i)
	var root := scene.instantiate()
	_raster_mesh_heights(root, Transform3D.IDENTITY, points, near, dem, best)
	root.free()
	return best


func _raster_mesh_heights(node: Node, parent_xf: Transform3D, points: Array[Vector2], near: Dictionary, dem: PackedFloat32Array, best: PackedFloat32Array) -> void:
	var xf := parent_xf
	if node is Node3D:
		xf = parent_xf * (node as Node3D).transform
	if node is MeshInstance3D and (node as MeshInstance3D).mesh:
		var mesh := (node as MeshInstance3D).mesh
		for s in range(mesh.get_surface_count()):
			var arrays := mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = xf * (arrays[Mesh.ARRAY_VERTEX] as PackedVector3Array)
			var idx: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
			for i in range(0, idx.size() - 2, 3):
				var a := verts[idx[i]]
				var k := Vector2i(int(floor(a.x / GROUND_CELL)), int(floor(a.z / GROUND_CELL)))
				if not near.has(k):
					continue
				var b := verts[idx[i + 1]]
				var c := verts[idx[i + 2]]
				var e0 := Vector2(b.x - a.x, b.z - a.z)
				var e1 := Vector2(c.x - a.x, c.z - a.z)
				var den := e0.cross(e1)
				if absf(den) < 1e-6:
					continue   # Vertical curb / skirt faces
				for w: int in near[k]:
					var d := points[w] - Vector2(a.x, a.z)
					var u := d.cross(e1) / den
					var v := e0.cross(d) / den
					if u < -0.001 or v < -0.001 or u + v > 1.001:
						continue
					var y := a.y + u * (b.y - a.y) + v * (c.y - a.y)
					if y > best[w] and absf(y - dem[w]) < 1.5:
						best[w] = y
	for child in node.get_children():
		_raster_mesh_heights(child, xf, points, near, dem, best)


func _spawn_car(model: String, pos: Vector2, wheels: Array[Vector3], tint: Color) -> void:
	var half_w: float = CAR_MODELS[model][1]
	var half_l: float = CAR_MODELS[model][2]
	var height: float = CAR_MODELS[model][3]
	# Hill pitch + cross slope from the four contact heights (wheels: FL, FR, RL, RR)
	var fwd := ((wheels[0] + wheels[1]) - (wheels[2] + wheels[3])).normalized()
	var rgt := (wheels[1] + wheels[3]) - (wheels[0] + wheels[2])
	rgt = (rgt - fwd * rgt.dot(fwd)).normalized()
	var z_axis := -fwd
	var basis_c := Basis(rgt, z_axis.cross(rgt), z_axis)   # Model nose is -Z
	var y := (wheels[0].y + wheels[1].y + wheels[2].y + wheels[3].y) * 0.25 + 0.005
	var xf := Transform3D(basis_c, Vector3(pos.x, y, pos.y))

	var inst := (_car_scenes[model] as PackedScene).instantiate() as Node3D
	inst.transform = xf
	_configure_car_visuals(inst, tint)
	add_child(inst)

	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	var body_w := minf(half_w * 2.0 - 0.14, 2.6)   # Trim the wing mirrors off the solid hull
	bx.size = Vector3(body_w, height * 0.94, half_l * 2.0 - 0.06)
	cs.shape = bx
	cs.transform = xf * Transform3D(Basis.IDENTITY, Vector3(0.0, bx.size.y * 0.5 + 0.02, 0.0))
	_car_body.add_child(cs)


func _configure_car_visuals(node: Node, tint: Color) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.visibility_range_end = CAR_CULL_DIST
		gi.visibility_range_end_margin = 20.0
	if tint != Color.WHITE and node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh:
			for i in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(i)
				if mat is BaseMaterial3D:
					var dup := mat.duplicate() as BaseMaterial3D
					dup.albedo_color = dup.albedo_color * tint
					mi.set_surface_override_material(i, dup)
	for c in node.get_children():
		_configure_car_visuals(c, tint)


# =============================================================================
# LIT WINDOWS + PORCH SCONCES (read from the real building meshes, so they line up)
# =============================================================================

func _build_windows_and_porches(instances_dict: Dictionary) -> void:
	stats["homes"] = 0
	stats["lit_windows"] = 0
	stats["sconces"] = 0
	stats["neighbor_windows"] = 0
	_light_station_neighbors()

	var walkins: Array = instances_dict.get("walkin_colliders", [])
	if walkins.is_empty() or not ResourceLoader.exists(BUILDINGS_GLB):
		return
	var scene := load(BUILDINGS_GLB) as PackedScene
	if scene == null:
		return

	# Rank homes by closeness to Station 9, SE Chavez, SE 40th and Hawthorne
	var ranked: Array = []
	for w in walkins:
		var x := float(w[0])
		var z := float(w[1])
		var score := minf(Vector2(x, z).length(), absf(x - _wd.chavez_x) + 0.35 * absf(z))
		score = minf(score, absf(x - 75.0) + 0.45 * absf(z))
		score = minf(score, absf(z + 156.0) + 0.40 * absf(x - _wd.chavez_x))
		ranked.append([score, w])
	ranked.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])

	var root := scene.instantiate()
	var panes: Dictionary = {}     # 32 m cell -> Array of [center, normal, width, height, y0, y1]
	var trim_meshes: Array = []    # [Mesh, surface, Transform3D]
	_scan_building_meshes(root, Transform3D.IDENTITY, panes, trim_meshes)

	var homes: Array = []
	var wanted_y: Dictionary = {}  # door-casing heights (cm) -> true
	for r in ranked:
		if homes.size() >= HOME_TARGET:
			break
		var w: Array = r[1]
		var mine := _panes_in_footprint(panes, w)
		if mine.is_empty():
			continue
		var ground_y0 := 1e9
		var ground_y1 := 0.0
		for g in mine:
			if float(g[4]) < ground_y0:
				ground_y0 = g[4]
				ground_y1 = g[5]
		var casing_y := ground_y1 + 0.11   # Front-door top casing height used by the building generator
		var cm := int(round(casing_y * 100.0))
		for k in range(cm - 1, cm + 2):
			wanted_y[k] = true
		homes.append({"w": w, "panes": mine, "g0": ground_y0, "g1": ground_y1, "casing": casing_y})

	var casing_pts := _collect_casing_points(trim_meshes, wanted_y)
	root.free()

	for h in homes:
		_light_home(h, casing_pts)
	stats["homes"] = homes.size()


func _scan_building_meshes(node: Node, parent_xf: Transform3D, panes: Dictionary, trim_meshes: Array) -> void:
	var xf := parent_xf
	if node is Node3D:
		xf = parent_xf * (node as Node3D).transform
	if node is MeshInstance3D and (node as MeshInstance3D).mesh:
		var mesh := (node as MeshInstance3D).mesh
		for s in range(mesh.get_surface_count()):
			var mat := (node as MeshInstance3D).get_active_material(s)
			if mat == null:
				continue
			if mat.resource_name == "V4_Bldg_Glass":
				_extract_panes(mesh.surface_get_arrays(s), xf, panes)
			elif mat.resource_name == "V5_Bldg_WindowTrim":
				var bb := xf * mesh.get_aabb()
				if bb.intersects(AABB(Vector3(-270.0, -100.0, -270.0), Vector3(540.0, 400.0, 540.0))):
					trim_meshes.append([mesh, s, xf])
	for c in node.get_children():
		_scan_building_meshes(c, xf, panes, trim_meshes)


func _extract_panes(arrays: Array, xf: Transform3D, panes: Dictionary) -> void:
	var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var norms: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var idx: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
	# Each window = 12 indices: outward quad first, then its inward twin
	for i in range(0, idx.size() - 11, 12):
		var lo := Vector3(1e9, 1e9, 1e9)
		var hi := -lo
		for k in range(6):
			var q := xf * verts[idx[i + k]]
			lo = lo.min(q)
			hi = hi.max(q)
		var c := (lo + hi) * 0.5
		if absf(c.x) > 270.0 or absf(c.z) > 270.0:
			continue
		var n := (xf.basis * norms[idx[i]]).normalized()
		var key := Vector2i(int(floor(c.x / 32.0)), int(floor(c.z / 32.0)))
		if not panes.has(key):
			panes[key] = []
		panes[key].append([c, n, Vector2(hi.x - lo.x, hi.z - lo.z).length(), hi.y - lo.y, lo.y, hi.y])


func _footprint_local(w: Array, p: Vector3) -> Vector3:
	var rel := Vector3(p.x - float(w[0]), 0.0, p.z - float(w[1]))
	return Basis(Vector3.UP, float(w[4])).inverse() * rel


func _panes_in_footprint(panes: Dictionary, w: Array) -> Array:
	var out: Array = []
	var reach := Vector2(float(w[2]), float(w[3])).length() * 0.5 + 1.0
	var x0 := int(floor((float(w[0]) - reach) / 32.0))
	var x1 := int(floor((float(w[0]) + reach) / 32.0))
	var z0 := int(floor((float(w[1]) - reach) / 32.0))
	var z1 := int(floor((float(w[1]) + reach) / 32.0))
	var y_min := float(w[5]) - 1.0
	var y_max := float(w[6]) + 1.0
	for cx in range(x0, x1 + 1):
		for cz in range(z0, z1 + 1):
			for g in panes.get(Vector2i(cx, cz), []):
				var c: Vector3 = g[0]
				if c.y < y_min or c.y > y_max:
					continue
				var l := _footprint_local(w, c)
				if absf(l.x) <= float(w[2]) * 0.5 + 0.2 and absf(l.z) <= float(w[3]) * 0.5 + 0.2:
					out.append(g)
	return out


func _collect_casing_points(trim_meshes: Array, wanted_y: Dictionary) -> Dictionary:
	var out: Dictionary = {}   # 32 m cell -> Array[Vector3]
	for tm in trim_meshes:
		var arrays: Array = (tm[0] as Mesh).surface_get_arrays(tm[1])
		var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var xf: Transform3D = tm[2]
		for v in verts:
			var p := xf * v
			if not wanted_y.has(int(round(p.y * 100.0))):
				continue
			var key := Vector2i(int(floor(p.x / 32.0)), int(floor(p.z / 32.0)))
			if not out.has(key):
				out[key] = []
			out[key].append(p)
	return out


## Returns [wall-face centre, outward normal, half width] of the front door, or [] if not found.
func _find_front_door(home: Dictionary, casing_pts: Dictionary) -> Array:
	var w: Array = home["w"]
	var casing_y: float = home["casing"]
	var hx := float(w[2]) * 0.5
	var hz := float(w[3]) * 0.5
	var reach := Vector2(hx, hz).length() + 1.0
	var pts: Array[Vector3] = []
	for cx in range(int(floor((float(w[0]) - reach) / 32.0)), int(floor((float(w[0]) + reach) / 32.0)) + 1):
		for cz in range(int(floor((float(w[1]) - reach) / 32.0)), int(floor((float(w[1]) + reach) / 32.0)) + 1):
			for p: Vector3 in casing_pts.get(Vector2i(cx, cz), []):
				if absf(p.y - casing_y) > 0.006:
					continue
				var l := _footprint_local(w, p)
				if absf(l.x) <= hx + 0.35 and absf(l.z) <= hz + 0.35:
					pts.append(p)
	if pts.size() < 4:
		return []
	# One casing only (guards against an overlapping neighbour at the same height)
	var first := pts[0]
	var box: Array[Vector3] = []
	var mid := Vector3.ZERO
	for p in pts:
		if p.distance_to(first) < 2.2:
			box.append(p)
			mid += p
	mid /= float(box.size())
	var l_mid := _footprint_local(w, mid)
	var local_n := Vector3(0.0, 0.0, signf(l_mid.z)) if absf(l_mid.z) / maxf(hz, 0.1) >= absf(l_mid.x) / maxf(hx, 0.1) else Vector3(signf(l_mid.x), 0.0, 0.0)
	var n := Basis(Vector3.UP, float(w[4])) * local_n
	var tangent := Vector3.UP.cross(n)
	var t_min := 1e9
	var t_max := -1e9
	var d_max := -1e9
	for p in box:
		var rel := p - mid
		t_min = minf(t_min, rel.dot(tangent))
		t_max = maxf(t_max, rel.dot(tangent))
		d_max = maxf(d_max, rel.dot(n))
	var face := mid + tangent * ((t_min + t_max) * 0.5) + n * (d_max - 0.07)
	return [face, n, clampf((t_max - t_min) * 0.5, 0.4, 1.0)]


func _light_home(home: Dictionary, casing_pts: Dictionary) -> void:
	var w: Array = home["w"]
	var mine: Array = home["panes"]
	var g0: float = home["g0"]
	# Big footprints and the Hawthorne frontage read as storefronts / apartment lobbies
	var storefront := float(w[2]) >= 26.0 or absf(float(w[1]) + 156.0) < 24.0
	var lit := 0
	var cap := 18 if storefront else 10
	_shuffle(mine)   # Seeded, so the same windows are lit every run
	mine.sort_custom(func(a: Array, b: Array) -> bool: return int(a[4] > g0 + 1.0) < int(b[4] > g0 + 1.0))
	for g in mine:
		if lit >= cap:
			break
		var ground: bool = float(g[4]) < g0 + 1.0
		var chance := (0.85 if ground else 0.35) if storefront else (0.62 if ground else 0.38)
		if lit >= 2 and _rng.randf() > chance:
			continue
		_add_window(g[0], g[1], g[2], g[3])
		lit += 1
	stats["lit_windows"] = int(stats["lit_windows"]) + lit

	var door := _find_front_door(home, casing_pts)
	if door.is_empty():
		return
	var face: Vector3 = door[0]
	var n: Vector3 = door[1]
	var half_door: float = door[2]
	var tangent := Vector3.UP.cross(n)
	var lamp := face + tangent * (half_door + 0.22) + n * 0.09
	lamp.y = float(home["g1"]) - 0.22
	_add_sconce(lamp, n)
	var porch := face + n * 0.85
	porch.y = float(home["g1"]) - 0.12
	_porch_points.append(porch)
	stats["sconces"] = int(stats["sconces"]) + 1


func _shuffle(arr: Array) -> void:
	for i in range(arr.size() - 1, 0, -1):
		var j := _rng.randi_range(0, i)
		var tmp = arr[i]
		arr[i] = arr[j]
		arr[j] = tmp


func _add_quad(center: Vector3, normal: Vector3, width: float, height: float) -> void:
	var n := Vector3(normal.x, 0.0, normal.z).normalized()
	var tangent := Vector3.UP.cross(n)
	_glow_xforms.append(Transform3D(Basis(tangent * width, Vector3.UP * height, n), center))


func _add_window(c: Vector3, n: Vector3, width: float, height: float) -> void:
	# Just proud of the recessed glass, still behind the white sash rail & casing
	_add_quad(c + n * 0.012, n, width * 0.97, height * 0.97)


func _add_sconce(pos: Vector3, n: Vector3) -> void:
	var tangent := Vector3.UP.cross(n)
	_add_quad(pos, n, 0.16, 0.28)
	_add_quad(pos + tangent * 0.08 - n * 0.045, tangent, 0.09, 0.28)
	_add_quad(pos - tangent * 0.08 - n * 0.045, -tangent, 0.09, 0.28)


func _light_station_neighbors() -> void:
	if not ResourceLoader.exists(STATION_GLB):
		return
	var scene := load(STATION_GLB) as PackedScene
	if scene == null:
		return
	var root := scene.instantiate()
	var found := _find_neighbor_glass(root, Transform3D.IDENTITY)
	root.free()
	if found.is_empty():
		return
	# 1722 SE 39th porch lamp beside the street-facing door
	var lamp := Vector3(-17.25, _wd.st9_z0 + 2.55, 23.0)   # West wall face is x = -17.2
	_add_sconce(lamp, Vector3(-1.0, 0.0, 0.0))
	_porch_points.append(lamp + Vector3(-0.8, 0.0, 0.0))
	stats["sconces"] = int(stats["sconces"]) + 1


func _find_neighbor_glass(node: Node, parent_xf: Transform3D) -> Array:
	var found: Array = []
	var xf := parent_xf
	if node is Node3D:
		xf = parent_xf * (node as Node3D).transform
	if node is MeshInstance3D and (node as MeshInstance3D).mesh and "Neighbors_Furnished" in node.name:
		var mesh := (node as MeshInstance3D).mesh
		for s in range(mesh.get_surface_count()):
			var mat := (node as MeshInstance3D).get_active_material(s)
			if mat == null or mat.resource_name != "St9_Clear_Architectural_Glass":
				continue
			var arrays := mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var idx: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
			for i in range(0, idx.size() - 35, 36):   # One box (36 indices) per window
				var lo := Vector3(1e9, 1e9, 1e9)
				var hi := -lo
				for k in range(36):
					var q := xf * verts[idx[i + k]]
					lo = lo.min(q)
					hi = hi.max(q)
				found.append(_light_neighbor_box((lo + hi) * 0.5, hi - lo))
	for c in node.get_children():
		found.append_array(_find_neighbor_glass(c, xf))
	return found


func _light_neighbor_box(c: Vector3, size: Vector3) -> bool:
	var ground := c.y < _wd.st9_z0 + 2.8
	if _rng.randf() > (0.75 if ground else 0.40):
		return false
	for block: Rect2 in NEIGHBOR_BLOCKS:
		if not block.has_point(Vector2(c.x, c.z)):
			continue
		var mid := block.get_center()
		var thin_x := size.x < size.z
		var n := Vector3(signf(c.x - mid.x), 0.0, 0.0) if thin_x else Vector3(0.0, 0.0, signf(c.z - mid.y))
		var width := size.z if thin_x else size.x
		_add_quad(c + n * ((size.x if thin_x else size.z) * 0.5 + 0.012), n, width * 0.96, size.y * 0.96)
		stats["neighbor_windows"] = int(stats["neighbor_windows"]) + 1
		return true
	return false


func _make_window_texture() -> ImageTexture:
	# Warm room falloff, drawn-back curtains, valance and a centre mullion
	var img := Image.create(32, 48, false, Image.FORMAT_RGB8)
	for y in range(48):
		var v := float(y) / 47.0
		for x in range(32):
			var u := float(x) / 31.0
			var lum := 0.62 + 0.38 * clampf(1.0 - Vector2(u - 0.5, v - 0.62).length() * 1.5, 0.0, 1.0)
			var curtain := 0.20 - 0.10 * clampf(v - 0.45, 0.0, 0.5) * 2.0
			if u < curtain or u > 1.0 - curtain:
				lum *= 0.52 + 0.10 * sin(u * 80.0)
			if v < 0.14:
				lum *= 0.62
			if absf(u - 0.5) < 0.035 or u < 0.04 or u > 0.96 or v > 0.96:
				lum *= 0.22
			img.set_pixel(x, y, Color(lum, lum, lum))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func _build_glow_multimesh() -> void:
	_glow_mat = StandardMaterial3D.new()
	_glow_mat.resource_name = "NightLife_WarmWindowGlow"
	_glow_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_glow_mat.albedo_color = Color(0.10, 0.07, 0.04, 0.0)
	_glow_mat.roughness = 0.25
	_glow_mat.emission_enabled = true
	_glow_mat.emission = Color(1.0, 0.80, 0.48)
	_glow_mat.emission_texture = _make_window_texture()
	_glow_mat.emission_operator = BaseMaterial3D.EMISSION_OP_MULTIPLY
	_glow_mat.emission_energy_multiplier = 0.0

	var quad := QuadMesh.new()
	quad.size = Vector2.ONE
	quad.material = _glow_mat
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = quad
	mm.instance_count = _glow_xforms.size()
	for i in range(_glow_xforms.size()):
		mm.set_instance_transform(i, _glow_xforms[i])
	_glow_mmi = MultiMeshInstance3D.new()
	_glow_mmi.name = "NightLife_Windows_Porches_MM"
	_glow_mmi.multimesh = mm
	_glow_mmi.layers = 1
	_glow_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_glow_mmi.visible = false
	add_child(_glow_mmi)


func _build_porch_light_pool() -> void:
	for i in range(PORCH_LIGHT_COUNT):
		var l := OmniLight3D.new()
		l.name = "NightLife_PorchLight_%d" % i
		l.light_color = Color(1.0, 0.74, 0.42)
		l.light_energy = 0.0
		l.omni_range = 10.0
		l.omni_attenuation = 1.3
		l.shadow_enabled = false
		l.visible = false
		add_child(l)
		_porch_lights.append(l)


# =============================================================================
# GOLDEN DUST / POLLEN MOTES
# =============================================================================

func _build_dust_motes() -> void:
	_motes = GPUParticles3D.new()
	_motes.name = "NightLife_SunMotes"
	_motes.amount = 140
	_motes.lifetime = 7.0
	_motes.preprocess = 7.0
	_motes.local_coords = false
	_motes.layers = MOTE_LAYER_MASK
	_motes.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_motes.visibility_aabb = AABB(Vector3(-16.0, -9.0, -16.0), Vector3(32.0, 18.0, 32.0))

	var fade := Gradient.new()
	fade.offsets = PackedFloat32Array([0.0, 0.2, 0.8, 1.0])
	fade.colors = PackedColorArray([Color(1, 1, 1, 0), Color(1, 1, 1, 1), Color(1, 1, 1, 1), Color(1, 1, 1, 0)])
	var fade_tex := GradientTexture1D.new()
	fade_tex.gradient = fade

	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pm.emission_box_extents = Vector3(11.0, 3.5, 11.0)
	pm.direction = Vector3(1.0, 0.1, 0.3).normalized()
	pm.spread = 180.0
	pm.initial_velocity_min = 0.04
	pm.initial_velocity_max = 0.22
	pm.gravity = Vector3(0.04, -0.012, 0.02)
	pm.scale_min = 0.5
	pm.scale_max = 1.4
	pm.color_ramp = fade_tex
	_motes.process_material = pm

	var soft := Gradient.new()
	soft.offsets = PackedFloat32Array([0.0, 0.45, 1.0])
	soft.colors = PackedColorArray([Color(1, 1, 1, 1), Color(1, 1, 1, 0.55), Color(1, 1, 1, 0)])
	var soft_tex := GradientTexture2D.new()
	soft_tex.gradient = soft
	soft_tex.width = 32
	soft_tex.height = 32
	soft_tex.fill = GradientTexture2D.FILL_RADIAL
	soft_tex.fill_from = Vector2(0.5, 0.5)
	soft_tex.fill_to = Vector2(1.0, 0.5)

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	mat.billboard_keep_scale = true
	mat.vertex_color_use_as_albedo = true
	mat.albedo_color = Color(1.0, 0.82, 0.48, 0.55)
	mat.albedo_texture = soft_tex
	mat.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA
	mat.distance_fade_min_distance = 0.7
	mat.distance_fade_max_distance = 2.2

	var quad := QuadMesh.new()
	quad.size = Vector2(0.024, 0.024)
	quad.material = mat
	_motes.draw_pass_1 = quad
	_motes.emitting = false
	_motes.visible = false
	add_child(_motes)


# =============================================================================
# PER-FRAME
# =============================================================================

func _apply_night_ramp() -> void:
	var ramp := smoothstep(0.15, 0.65, _wx.night_factor)
	if absf(ramp - _glow_ramp) < 0.002 and not (ramp == 0.0 and _glow_ramp != 0.0):
		return
	_glow_ramp = ramp
	if _glow_mat:
		_glow_mat.emission_energy_multiplier = GLOW_PEAK_ENERGY * ramp
		_glow_mat.albedo_color.a = ramp
	if _glow_mmi:
		_glow_mmi.visible = ramp > 0.0   # Fully off in daylight: zero draw calls
	_pool_tick = 1.0


func _update_porch_pool(cam_pos: Vector3) -> void:
	var near: Array = []
	if _glow_ramp > 0.0:
		for p in _porch_points:
			var d2 := p.distance_squared_to(cam_pos)
			if d2 < 8100.0:   # 90 m
				near.append([d2, p])
		near.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	for i in range(_porch_lights.size()):
		var l := _porch_lights[i]
		if i < near.size():
			l.global_position = near[i][1]
			l.light_energy = PORCH_LIGHT_ENERGY * _glow_ramp
			l.visible = true
		else:
			l.light_energy = 0.0
			l.visible = false


func _process(delta: float) -> void:
	if _wd == null or not is_instance_valid(_wx):
		return
	_apply_night_ramp()

	var cam: Node3D = null
	if is_instance_valid(_wx.follow_camera_node):
		cam = _wx.follow_camera_node
	else:
		cam = get_viewport().get_camera_3d()
	if cam == null or not cam.is_inside_tree():
		return
	var cam_pos := cam.global_position

	_pool_tick += delta
	if _pool_tick >= 0.4:
		_pool_tick = 0.0
		_update_porch_pool(cam_pos)

	if _motes:
		var sunny := _wx.weather == WeatherLightingController.Weather.CLEAR and _wx.night_factor < 0.15
		var jumped := cam_pos.distance_to(_last_cam_pos) > 14.0
		_last_cam_pos = cam_pos
		if sunny:
			_motes.global_position = cam_pos + Vector3(0.0, 0.6, 0.0)
			if not _motes.emitting or jumped:
				_motes.visible = true
				_motes.emitting = true
				_motes.restart()
		elif _motes.visible:
			_motes.emitting = false
			_motes.visible = false
