class_name PNWStreetMicrodetail
extends Node3D
## V15H-PNW-ROAD-MICRODETAIL — Pacific Northwest Street Surface Storytelling & Micro-Weathering Layer
## (Godot 4.8 Metal 4.0 Forward+ & Compatibility safe, <= 6 draw calls, 0 shadow casters, setup < 140 ms)
##
## Dresses the core Station 9 / SE Cesar Chavez / Hawthorne / Belmont / Division street network with
## 4 GPU-instanced surface micro-detail modes driven by `res://shaders/pnw_asphalt_decal_v15.gdshader`:
##   0. PBOT Emerald-Green Bike Boxes & Sharrow Lanes (~24-30 at real signalized intersections & greenways)
##   1. Glossy Tarred Asphalt Crack-Seals & PBOT Rectangular Utility Trench Repair Patches (~260-330)
##   2. Cast-Iron Curb Storm-Drain Catch-Basin Grates w/ damp runoff halos (~170-210 along gutters)
##   3. Clustered Fallen PNW Bigleaf Maple Leaves & Damp Sidewalk-Joint Moss (~680-820 along curbs/sidewalks/trees)
##
## Usage (main.gd):
##   var street_microdetail := PNWStreetMicrodetail.new()
##   add_child(street_microdetail)
##   street_microdetail.setup(world_data, weather_ctrl)

const SHADER_PATH: String = "res://shaders/pnw_asphalt_decal_v15.gdshader"
const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"

const LAYER_WORLD: int = 1
const WEATHER_SYNC_INTERVAL_S: float = 0.5
const VIS_CULL_CORE_M: float = 160.0
const VIS_CULL_CORRIDOR_M: float = 168.0
const VIS_CULL_OUTER_M: float = 175.0
const VIS_FADE_MARGIN_M: float = 16.0

# Core SE Portland coverage window (Station 9, Chavez, Hawthorne, Belmont, Division & cross-streets)
const CORE_XMIN: float = -445.0
const CORE_XMAX: float = 265.0
const CORE_ZMIN: float = -705.0
const CORE_ZMAX: float = 705.0

const BLDG_CELL_M: float = 24.0
const DEDUPE_CELL_M: float = 16.0
const BLDG_MARGIN_M: float = 0.55

# Surface lift constants (+0.022..0.032 m cleanly above visible road / gutter / sidewalk surface!)
const LIFT_BIKE_BOX_M: float = 0.030
const LIFT_TAR_CRACK_M: float = 0.024
const LIFT_UTILITY_PATCH_M: float = 0.025
const LIFT_STORM_DRAIN_M: float = 0.026
const LIFT_MAPLE_LEAVES_M: float = 0.027
const LIFT_SIDEWALK_MOSS_M: float = 0.026

# Mode IDs encoded into INSTANCE_CUSTOM.x
const MODE_BIKE_BOX: float = 0.0
const MODE_TAR_PATCH: float = 1.0
const MODE_STORM_DRAIN: float = 2.0
const MODE_LEAF_MOSS: float = 3.0

# Target instance caps (strictly calibrated to prompt budgets)
const MAX_BIKE_BOXES: int = 30
const MAX_TAR_CRACKS: int = 195
const MAX_UTILITY_PATCHES: int = 115
const MAX_STORM_DRAINS: int = 200
const MAX_MAPLE_LEAVES: int = 470
const MAX_SIDEWALK_MOSS: int = 310

# Station 9 hero building & Fred Meyer exclusion footprints (extra guarantee beyond building_obbs!)
const STATION9_BLDG_RECT := Rect2(-26.0, -14.5, 30.5, 24.0)
const FRED_MEYER_BLDG_RECT := Rect2(-163.0, -253.0, 108.0, 84.0)
# Station 9 white KEEP CLEAR & crosswalk zone on east Chavez lanes + apparatus bay driveway apron
const ST9_KEEP_CLEAR_RECT := Rect2(-36.2, -14.2, 7.6, 17.4)
const ST9_BAY_APRON_RECT := Rect2(-30.0, -15.5, 13.0, 27.5)

# Verified OSM arterial & greenway backbone polylines (fills the middle Chavez gap omitted by traffic_lanes!)
# Format: {"name": String, "hw": String, "pts": [[x, z], ...]}
const HERO_BACKBONE_ROADS: Array = [
	{
		"name": "SE Cesar E Chavez Blvd",
		"hw": "primary",
		"pts": [
			[-49.5, -690.0], [-49.1, -654.7], [-48.1, -608.4], [-45.6, -486.1],
			[-44.3, -416.2], [-46.1, -357.1], [-46.2, -288.7], [-46.6, -226.6],
			[-41.9, -216.7], [-38.8, -156.2], [-37.0, -120.0], [-36.3, -22.5],
			[-35.8, 28.0], [-33.6, 120.0], [-31.4, 206.6], [-29.6, 286.0],
			[-28.4, 344.2], [-25.4, 505.0], [-22.9, 650.9], [-22.6, 695.0],
		],
	},
	{
		"name": "SE Hawthorne Blvd",
		"hw": "secondary",
		"pts": [
			[-435.0, -158.2], [-337.5, -157.1], [-271.6, -156.9], [-167.3, -156.5],
			[-38.8, -156.2], [62.0, -155.7], [167.3, -156.0], [246.0, -155.4],
		],
	},
	{
		"name": "SE Belmont St",
		"hw": "secondary",
		"pts": [
			[-425.0, -645.4], [-275.0, -644.8], [-163.5, -644.4], [-86.4, -644.4],
			[-49.1, -654.7], [-14.5, -659.6], [90.7, -659.2], [224.6, -659.0],
		],
	},
	{
		"name": "SE Division St",
		"hw": "secondary",
		"pts": [
			[-410.0, 650.1], [-263.6, 650.5], [-151.3, 650.6], [-22.9, 650.9],
			[68.2, 650.7], [159.8, 650.7], [207.6, 650.5],
		],
	},
	{
		"name": "SE Taylor St Greenway",
		"hw": "residential",
		"pts": [[-300.0, -486.4], [-164.8, -486.4], [-45.6, -486.1], [63.3, -485.9], [169.0, -485.7]],
	},
	{
		"name": "SE Salmon St Greenway",
		"hw": "residential",
		"pts": [[-300.0, -408.0], [-168.1, -407.7], [-44.3, -407.2], [62.5, -407.0], [168.6, -406.9]],
	},
	{
		"name": "SE Main St",
		"hw": "residential",
		"pts": [[-300.0, -328.0], [-167.8, -327.8], [-46.1, -327.6], [62.2, -327.5], [168.6, -327.3]],
	},
	{
		"name": "SE Lincoln St Greenway",
		"hw": "residential",
		"pts": [[-270.1, 285.5], [-125.0, 285.8], [-29.6, 286.0], [86.0, 286.4], [164.8, 286.9]],
	},
	{
		"name": "SE Stephens St",
		"hw": "residential",
		"pts": [[-266.0, 126.1], [-125.2, 127.0], [-32.8, 127.9]],
	},
	{
		"name": "SE Market St",
		"hw": "residential",
		"pts": [[-265.6, -22.2], [-125.5, -22.3], [-36.3, -22.5]],
	},
	{
		"name": "SE 37th Ave",
		"hw": "residential",
		"pts": [[-275.6, -644.8], [-271.6, -156.9], [-265.8, -89.9], [-266.0, 126.1], [-264.6, 286.0], [-263.6, 650.5]],
	},
	{
		"name": "SE 42nd Ave",
		"hw": "residential",
		"pts": [[169.0, -485.7], [168.6, -156.0], [166.5, 207.4], [164.8, 286.9], [159.8, 650.7]],
	},
]

# Fallback verified core signalized intersections (used only if WorldData & JSON have none)
const FALLBACK_SIGNALS: Array = [
	[-38.6, -156.7],   # Chavez & Hawthorne
	[-48.9, -654.3],   # Chavez & Belmont
	[-24.5,  649.6],   # Chavez & Division
	[-45.1, -487.0],   # Chavez & Taylor Greenway
	[-46.4, -328.4],   # Chavez & Main/Salmon
	[-30.0,  285.9],   # Chavez & Lincoln Greenway
	[-271.9, -157.8],  # Hawthorne & 37th (Bagdad / Powell's)
	[-414.6, -158.3],  # Hawthorne & 34th
	[167.3, -156.3],   # Hawthorne & 42nd
]

const _P_WETNESS: StringName = &"wetness"
const _P_NIGHT_FACTOR: StringName = &"night_factor"

var _wd: WorldData = null
var _wx: WeatherLightingController = null
var _rng := RandomNumberGenerator.new()

var _shared_mat: ShaderMaterial = null
var _quad_mesh: ArrayMesh = null
var _chunks: Array[MultiMeshInstance3D] = []

# Spatial indices (cleared after setup to minimize steady-state RAM!)
var _bldg_grid: Dictionary = {}        # Vector2i -> Array[Array] of [cx, cz, hx, hz, cos_y, sin_y]
var _dedupe_grids: Dictionary = {}     # tag String -> Dictionary(Vector2i -> PackedVector2Array)
var _road_segs: Array[Dictionary] = [] # {"a": Vector2, "b": Vector2, "dir": Vector2, "len": float, "hw": String, "hrw": float, "z_tier": float, "prio": int, "name": String}
var _intersections: Array[Vector2] = []
var _buckets: Array[Array] = []        # 6 district buckets -> Array of [Transform3D, Color, Color]

var _is_setup: bool = false
var _weather_tick: float = 0.0
var _last_wetness: float = -1.0
var _last_night: float = -1.0

var _stats: Dictionary = {
	"bike_boxes": 0,
	"tar_cracks": 0,
	"utility_patches": 0,
	"tar_and_patches": 0,
	"storm_drains": 0,
	"maple_leaves": 0,
	"sidewalk_moss": 0,
	"leaves_and_moss": 0,
	"total_instances": 0,
	"draw_calls": 0,
	"shadow_casters": 0,
	"visibility_cull_m": VIS_CULL_CORRIDOR_M,
	"setup_ms": 0,
	"wetness": 0.16,
	"night_factor": 0.0,
	"rejected_building_overlaps": 0,
	"traffic_lanes_inspected": 0,
	"intersections_inspected": 0,
}


func setup(wd: WorldData, wx: WeatherLightingController = null, instances_dict: Dictionary = {}) -> void:
	if _is_setup:
		return
	if wd == null:
		push_warning("PNWStreetMicrodetail: WorldData is null; skipping setup.")
		return
	_is_setup = true
	name = "PNWStreetMicrodetail"
	_wd = wd
	_wx = wx
	_rng.seed = 9721415

	var t0: int = Time.get_ticks_msec()
	_reset_stats()

	var inst: Dictionary = instances_dict
	if inst.is_empty():
		inst = _load_instances_json(INSTANCES_PATH)

	_build_shared_resources()
	_init_buckets()
	_index_buildings(inst)
	_collect_road_network()
	_collect_intersections(inst)

	# 1. PBOT Emerald-Green Bike Boxes & Sharrow Lanes at signalized intersections & bikeways
	_place_pbot_bike_boxes()
	# 2. Tarred Asphalt Crack-Seals & PBOT Rectangular Utility Trench Repair Patches
	_place_tar_cracks_and_utility_patches()
	# 3. Cast-Iron Curb Storm-Drain Catch-Basin Grates in street gutters
	_place_curb_storm_drains()
	# 4. Clustered Fallen PNW Bigleaf Maple Leaves & Damp Sidewalk-Joint Moss
	_place_maple_leaves_and_sidewalk_moss(inst)

	_commit_multimeshes()
	_sync_weather_uniforms(true)

	# Release temporary build-time indices so steady-state memory stays tiny!
	_bldg_grid.clear()
	_dedupe_grids.clear()
	_road_segs.clear()
	_intersections.clear()
	_buckets.clear()

	_stats["tar_and_patches"] = int(_stats["tar_cracks"]) + int(_stats["utility_patches"])
	_stats["leaves_and_moss"] = int(_stats["maple_leaves"]) + int(_stats["sidewalk_moss"])
	_stats["total_instances"] = (
		int(_stats["bike_boxes"])
		+ int(_stats["tar_and_patches"])
		+ int(_stats["storm_drains"])
		+ int(_stats["leaves_and_moss"])
	)
	_stats["setup_ms"] = Time.get_ticks_msec() - t0

	print("  [PASS] PNWStreetMicrodetail: %d bike boxes | %d tar cracks + %d utility patches | %d storm drains | %d maple leaves + %d sidewalk moss | %d total (%d draw calls, 0 shadows) in %d ms" % [
		int(_stats["bike_boxes"]),
		int(_stats["tar_cracks"]),
		int(_stats["utility_patches"]),
		int(_stats["storm_drains"]),
		int(_stats["maple_leaves"]),
		int(_stats["sidewalk_moss"]),
		int(_stats["total_instances"]),
		int(_stats["draw_calls"]),
		int(_stats["setup_ms"]),
	])


func get_stats() -> Dictionary:
	return _stats.duplicate()


func _process(delta: float) -> void:
	if not _is_setup or _shared_mat == null:
		return
	_weather_tick += delta
	if _weather_tick >= WEATHER_SYNC_INTERVAL_S:
		_weather_tick = 0.0
		_sync_weather_uniforms(false)


# =============================================================================
# WEATHER SYNC (0.5 s cadence)
# =============================================================================

func _read_weather_wetness() -> float:
	if _wx == null or not is_instance_valid(_wx):
		return 0.16
	var w_val: Variant = _wx.get(&"wetness")
	if typeof(w_val) == TYPE_FLOAT or typeof(w_val) == TYPE_INT:
		return clampf(float(w_val), 0.0, 1.0)
	var rw_val: Variant = _wx.get(&"road_wetness")
	var ri_val: Variant = _wx.get(&"rain_intensity")
	var rw: float = float(rw_val) if (typeof(rw_val) == TYPE_FLOAT or typeof(rw_val) == TYPE_INT) else 0.16
	var ri: float = float(ri_val) if (typeof(ri_val) == TYPE_FLOAT or typeof(ri_val) == TYPE_INT) else 0.0
	return clampf(maxf(rw, ri), 0.0, 1.0)


func _read_weather_night() -> float:
	if _wx == null or not is_instance_valid(_wx):
		return 0.0
	var nf_val: Variant = _wx.get(&"night_factor")
	if typeof(nf_val) == TYPE_FLOAT or typeof(nf_val) == TYPE_INT:
		return clampf(float(nf_val), 0.0, 1.0)
	return 0.0


func _sync_weather_uniforms(force: bool) -> void:
	if _shared_mat == null:
		return
	var w: float = _read_weather_wetness()
	var nf: float = _read_weather_night()
	if not force and absf(w - _last_wetness) < 0.005 and absf(nf - _last_night) < 0.005:
		return
	_last_wetness = w
	_last_night = nf
	_shared_mat.set_shader_parameter(_P_WETNESS, w)
	_shared_mat.set_shader_parameter(_P_NIGHT_FACTOR, nf)
	_stats["wetness"] = w
	_stats["night_factor"] = nf


# =============================================================================
# SHARED RESOURCES & 6 SPATIAL DISTRICT BUCKETS (<= 6 <= 8 DRAW CALLS!)
# =============================================================================

func _reset_stats() -> void:
	_stats["bike_boxes"] = 0
	_stats["tar_cracks"] = 0
	_stats["utility_patches"] = 0
	_stats["tar_and_patches"] = 0
	_stats["storm_drains"] = 0
	_stats["maple_leaves"] = 0
	_stats["sidewalk_moss"] = 0
	_stats["leaves_and_moss"] = 0
	_stats["total_instances"] = 0
	_stats["draw_calls"] = 0
	_stats["shadow_casters"] = 0
	_stats["visibility_cull_m"] = VIS_CULL_CORRIDOR_M
	_stats["setup_ms"] = 0
	_stats["rejected_building_overlaps"] = 0
	_stats["traffic_lanes_inspected"] = 0
	_stats["intersections_inspected"] = 0


func _build_shared_resources() -> void:
	var sh := load(SHADER_PATH) as Shader
	if sh == null:
		push_warning("PNWStreetMicrodetail: missing shader " + SHADER_PATH)
		return
	_shared_mat = ShaderMaterial.new()
	_shared_mat.shader = sh
	_shared_mat.render_priority = -1   # Rain puddles, tire skids & fire smoke layer cleanly on top!
	_shared_mat.set_shader_parameter(_P_WETNESS, 0.16)
	_shared_mat.set_shader_parameter(_P_NIGHT_FACTOR, 0.0)
	_shared_mat.set_shader_parameter(&"fade_start_m", 126.0)
	_shared_mat.set_shader_parameter(&"fade_end_m", 172.0)

	# Unit flat quad in local XZ [-1..+1], Y = 0, strict Godot CW upward winding (+Y normal for cull_back!)
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = PackedVector3Array([
		Vector3(-1.0, 0.0, -1.0),
		Vector3( 1.0, 0.0, -1.0),
		Vector3( 1.0, 0.0,  1.0),
		Vector3(-1.0, 0.0,  1.0),
	])
	arrays[Mesh.ARRAY_NORMAL] = PackedVector3Array([
		Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP,
	])
	arrays[Mesh.ARRAY_TEX_UV] = PackedVector2Array([
		Vector2(0.0, 0.0), Vector2(1.0, 0.0), Vector2(1.0, 1.0), Vector2(0.0, 1.0),
	])
	arrays[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 1, 2, 0, 2, 3])
	_quad_mesh = ArrayMesh.new()
	_quad_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)


func _init_buckets() -> void:
	_buckets.clear()
	for _i in range(6):
		_buckets.append([])


func _bucket_index(gx: float, gz: float) -> int:
	if gz < -285.0:
		return 3   # Belmont / Taylor / North Chavez
	if gz < -105.0:
		return 1 if gx < -95.0 else 2   # Hawthorne West (Bagdad/37th) vs Hawthorne East / Chavez
	if gz <= 135.0:
		return 0   # Station 9 Hero Block & Immediate Chavez
	if gz <= 385.0:
		return 4   # Mid-South Chavez / Lincoln / Stephens
	return 5       # Division Restaurant Row & South Chavez


func _bucket_name(bi: int) -> String:
	match bi:
		0: return "MM_PNW_Micro_Station9"
		1: return "MM_PNW_Micro_HawthorneWest"
		2: return "MM_PNW_Micro_HawthorneEast"
		3: return "MM_PNW_Micro_BelmontNorth"
		4: return "MM_PNW_Micro_ChavezMidSouth"
		_: return "MM_PNW_Micro_DivisionSouth"


func _bucket_cull_m(bi: int) -> float:
	match bi:
		0, 4: return VIS_CULL_CORE_M
		1, 2: return VIS_CULL_CORRIDOR_M
		_: return VIS_CULL_OUTER_M


func _commit_multimeshes() -> void:
	if _shared_mat == null or _quad_mesh == null:
		return
	var draw_count: int = 0
	for bi in range(_buckets.size()):
		var items: Array = _buckets[bi]
		if items.is_empty():
			continue
		var count: int = items.size()
		# Compute centroid so per-instance origins stay tight in Float32 & Godot AABB culling stays razor-sharp!
		var csum := Vector3.ZERO
		for it: Array in items:
			var xf: Transform3D = it[0]
			csum += xf.origin
		var centroid: Vector3 = csum / float(count)

		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.use_custom_data = true
		mm.mesh = _quad_mesh
		mm.instance_count = count

		for i in range(count):
			var it: Array = items[i]
			var xf: Transform3D = it[0]
			var loc_xf := Transform3D(xf.basis, xf.origin - centroid)
			mm.set_instance_transform(i, loc_xf)
			mm.set_instance_color(i, it[1] as Color)
			mm.set_instance_custom_data(i, it[2] as Color)

		var mmi := MultiMeshInstance3D.new()
		mmi.name = _bucket_name(bi)
		mmi.position = centroid
		mmi.multimesh = mm
		mmi.material_override = _shared_mat
		mmi.layers = LAYER_WORLD
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = _bucket_cull_m(bi)
		mmi.visibility_range_end_margin = VIS_FADE_MARGIN_M
		mmi.extra_cull_margin = 4.0
		add_child(mmi)
		_chunks.append(mmi)
		draw_count += 1

	_stats["draw_calls"] = draw_count
	_stats["shadow_casters"] = 0


# =============================================================================
# DATA LOADING, BUILDING FOOTPRINT INDEX & ROAD NETWORK INSPECTION
# =============================================================================

func _load_instances_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var text: String = f.get_as_text()
	f.close()
	var parsed: Variant = JSON.parse_string(text)
	return parsed if parsed is Dictionary else {}


func _index_buildings(inst: Dictionary) -> void:
	_bldg_grid.clear()
	var x0: float = CORE_XMIN - 45.0
	var x1: float = CORE_XMAX + 45.0
	var z0: float = CORE_ZMIN - 45.0
	var z1: float = CORE_ZMAX + 45.0

	for key: String in ["building_obbs", "walkin_colliders"]:
		var rows: Variant = inst.get(key, [])
		if not (rows is Array):
			continue
		for r: Variant in (rows as Array):
			if not (r is Array) or (r as Array).size() < 5:
				continue
			var cx: float = float(r[0])
			if cx < x0 or cx > x1:
				continue
			var cz: float = float(r[1])
			if cz < z0 or cz > z1:
				continue
			var hx: float = maxf(float(r[2]) * 0.5, 0.75)
			var hz: float = maxf(float(r[3]) * 0.5, 0.75)
			var yaw: float = float(r[4])
			var rad: float = sqrt(hx * hx + hz * hz) + BLDG_MARGIN_M + 1.2
			var rec: Array = [cx, cz, hx, hz, cos(yaw), sin(yaw)]

			var ix0: int = int(floor((cx - rad) / BLDG_CELL_M))
			var ix1: int = int(floor((cx + rad) / BLDG_CELL_M))
			var iz0: int = int(floor((cz - rad) / BLDG_CELL_M))
			var iz1: int = int(floor((cz + rad) / BLDG_CELL_M))
			for ix in range(ix0, ix1 + 1):
				for iz in range(iz0, iz1 + 1):
					var cell := Vector2i(ix, iz)
					if not _bldg_grid.has(cell):
						_bldg_grid[cell] = []
					(_bldg_grid[cell] as Array).append(rec)


func _is_inside_building(gx: float, gz: float, margin: float = BLDG_MARGIN_M) -> bool:
	var pt := Vector2(gx, gz)
	if STATION9_BLDG_RECT.grow(margin).has_point(pt):
		return true
	if FRED_MEYER_BLDG_RECT.grow(margin).has_point(pt):
		return true
	var cell := Vector2i(int(floor(gx / BLDG_CELL_M)), int(floor(gz / BLDG_CELL_M)))
	if not _bldg_grid.has(cell):
		return false
	var list: Array = _bldg_grid[cell]
	for rec: Array in list:
		var dx: float = gx - float(rec[0])
		var dz: float = gz - float(rec[1])
		var c: float = float(rec[4])
		var s: float = float(rec[5])
		var lx: float = dx * c - dz * s
		var lz: float = dx * s + dz * c
		if absf(lx) <= float(rec[2]) + margin and absf(lz) <= float(rec[3]) + margin:
			return true
	return false


func _road_half_width(hw: String) -> float:
	match hw:
		"primary", "primary_link": return 7.35
		"secondary", "secondary_link": return 6.15
		"tertiary", "tertiary_link": return 5.35
		_: return 4.55


func _road_z_tier(hw: String) -> float:
	match hw:
		"primary", "primary_link": return 0.040
		"secondary", "secondary_link": return 0.030
		"tertiary", "tertiary_link": return 0.022
		_: return 0.012


func _road_priority(road_name: String, hw: String) -> int:
	var low: String = road_name.to_lower()
	if "chavez" in low or "chávez" in low:
		return 3
	if "hawthorne" in low or "belmont" in low or "division" in low:
		return 2
	if hw == "primary" or hw == "secondary":
		return 2
	if "taylor" in low or "salmon" in low or "lincoln" in low:
		return 1
	return 0


func _collect_road_network() -> void:
	_road_segs.clear()
	var lane_count: int = 0

	# 1. Read-only inspection of WorldData.traffic_lanes!
	var lanes: Array = _wd.traffic_lanes
	for lane: Variant in lanes:
		if not (lane is Dictionary):
			continue
		var d: Dictionary = lane as Dictionary
		var pts: Variant = d.get("pts", [])
		if not (pts is Array) or (pts as Array).size() < 2:
			continue
		lane_count += 1
		var rname: String = str(d.get("name", ""))
		var hw: String = str(d.get("hw", "residential"))
		_ingest_polyline(pts as Array, rname, hw, false)

	_stats["traffic_lanes_inspected"] = lane_count

	# 2. Merge verified SE Chavez / Hawthorne / Belmont / Division / Greenway backbone segments
	#    where traffic_lanes omits sections (e.g. middle SE Cesar Chavez past Station 9!)
	for br: Dictionary in HERO_BACKBONE_ROADS:
		_ingest_polyline(br["pts"] as Array, str(br["name"]), str(br["hw"]), true)


func _ingest_polyline(pts: Array, road_name: String, hw: String, skip_if_covered: bool) -> void:
	var hrw: float = _road_half_width(hw)
	var z_tier: float = _road_z_tier(hw)
	var prio: int = _road_priority(road_name, hw)
	var n: int = pts.size()
	for i in range(n - 1):
		var p0: Variant = pts[i]
		var p1: Variant = pts[i + 1]
		if not (p0 is Array) or not (p1 is Array) or (p0 as Array).size() < 2 or (p1 as Array).size() < 2:
			continue
		var a := Vector2(float(p0[0]), float(p0[1]))
		var b := Vector2(float(p1[0]), float(p1[1]))
		if maxf(a.x, b.x) < CORE_XMIN or minf(a.x, b.x) > CORE_XMAX:
			continue
		if maxf(a.y, b.y) < CORE_ZMIN or minf(a.y, b.y) > CORE_ZMAX:
			continue
		var delta := b - a
		var seg_len: float = delta.length()
		if seg_len < 4.0:
			continue
		var dir := delta / seg_len

		# Subdivide long segments into ~30 m spans so dedup & sampling stay uniform across blocks
		var sub_n: int = maxi(1, int(ceil(seg_len / 32.0)))
		for s in range(sub_n):
			var t0: float = float(s) / float(sub_n)
			var t1: float = float(s + 1) / float(sub_n)
			var sa: Vector2 = a.lerp(b, t0)
			var sb: Vector2 = a.lerp(b, t1)
			var mid: Vector2 = (sa + sb) * 0.5
			if mid.x < CORE_XMIN or mid.x > CORE_XMAX or mid.y < CORE_ZMIN or mid.y > CORE_ZMAX:
				continue
			if skip_if_covered and _is_segment_already_covered(mid, dir):
				continue
			_road_segs.append({
				"a": sa,
				"b": sb,
				"mid": mid,
				"dir": dir,
				"len": sa.distance_to(sb),
				"hw": hw,
				"hrw": hrw,
				"z_tier": z_tier,
				"prio": prio,
				"name": road_name,
			})


func _is_segment_already_covered(mid: Vector2, dir: Vector2) -> bool:
	for seg: Dictionary in _road_segs:
		var sm: Vector2 = seg["mid"]
		if sm.distance_squared_to(mid) < 169.0:   # within 13 m
			var sdir: Vector2 = seg["dir"]
			if absf(sdir.dot(dir)) > 0.88:
				return true
	return false


func _collect_intersections(inst: Dictionary) -> void:
	_intersections.clear()

	# 1. Read-only inspection of WorldData.signal_intersections (if present on WorldData)
	var wd_sigs: Variant = _wd.get(&"signal_intersections")
	if wd_sigs is Array:
		for item: Variant in (wd_sigs as Array):
			var p2 := _extract_xz(item)
			if p2 != Vector2.INF:
				_try_add_intersection(p2)

	# 2. Supplement with official PBOT signals from sim_v4_instances.json
	var raw_sigs: Variant = inst.get("signals", [])
	if raw_sigs is Array:
		for item: Variant in (raw_sigs as Array):
			if item is Array and (item as Array).size() >= 3:
				_try_add_intersection(Vector2(float(item[0]), float(item[2])))

	# 3. Fallback if neither source yielded core signals (e.g. standalone unit test)
	if _intersections.is_empty():
		for row: Array in FALLBACK_SIGNALS:
			_try_add_intersection(Vector2(float(row[0]), float(row[1])))

	_stats["intersections_inspected"] = _intersections.size()


func _extract_xz(item: Variant) -> Vector2:
	if item is Vector3:
		var v3: Vector3 = item as Vector3
		return Vector2(v3.x, v3.z)
	if item is Vector2:
		return item as Vector2
	if item is Array:
		var arr: Array = item as Array
		if arr.size() >= 3:
			return Vector2(float(arr[0]), float(arr[2]))
		if arr.size() == 2:
			return Vector2(float(arr[0]), float(arr[1]))
	if item is Dictionary:
		var d: Dictionary = item as Dictionary
		if d.has("pos"):
			return _extract_xz(d["pos"])
		if d.has("x") and d.has("z"):
			return Vector2(float(d["x"]), float(d["z"]))
	return Vector2.INF


func _try_add_intersection(p2: Vector2) -> void:
	if p2.x < CORE_XMIN - 15.0 or p2.x > CORE_XMAX + 15.0 or p2.y < CORE_ZMIN - 15.0 or p2.y > CORE_ZMAX + 15.0:
		return
	for existing: Vector2 in _intersections:
		if existing.distance_squared_to(p2) < 400.0:   # 20 m dedupe radius
			return
	_intersections.append(p2)


func _near_any_intersection(p2: Vector2, min_dist: float) -> bool:
	var d2: float = min_dist * min_dist
	for ix: Vector2 in _intersections:
		if ix.distance_squared_to(p2) < d2:
			return true
	return false


# =============================================================================
# SPATIAL DEDUP & EXACT SURFACE GROUNDING (sample_height + built surface lift)
# =============================================================================

func _too_close(tag: String, p2: Vector2, min_dist: float) -> bool:
	if not _dedupe_grids.has(tag):
		return false
	var grid: Dictionary = _dedupe_grids[tag]
	var cx: int = int(floor(p2.x / DEDUPE_CELL_M))
	var cz: int = int(floor(p2.y / DEDUPE_CELL_M))
	var r_cells: int = maxi(1, int(ceil(min_dist / DEDUPE_CELL_M)))
	var d2: float = min_dist * min_dist
	for dx in range(-r_cells, r_cells + 1):
		for dz in range(-r_cells, r_cells + 1):
			var key := Vector2i(cx + dx, cz + dz)
			if not grid.has(key):
				continue
			var pts: PackedVector2Array = grid[key]
			for q: Vector2 in pts:
				if q.distance_squared_to(p2) < d2:
					return true
	return false


func _record_point(tag: String, p2: Vector2) -> void:
	if not _dedupe_grids.has(tag):
		_dedupe_grids[tag] = {}
	var grid: Dictionary = _dedupe_grids[tag]
	var key := Vector2i(int(floor(p2.x / DEDUPE_CELL_M)), int(floor(p2.y / DEDUPE_CELL_M)))
	var pts: PackedVector2Array = grid.get(key, PackedVector2Array())
	pts.append(p2)
	grid[key] = pts


func _is_station9_flat_street(gx: float, gz: float) -> bool:
	return gx >= -46.0 and gx <= -26.0 and gz >= -45.5 and gz <= 40.5


func _sample_surface_y(gx: float, gz: float, surface_kind: String, z_tier: float, lat_frac: float) -> float:
	## Exact visible surface elevation grounded strictly via wd.sample_height(gx, gz):
	##   - Station 9 flat Chavez street: sample_height() already includes STREET_RISE/PAD_RISE
	##   - City roads (roads_v7_seamless.glb): edge = dem + 0.015 + z_tier, crown = dem + 0.055 + z_tier
	##   - PBOT gutter pan (pbot_sidewalks_v4.glb): dem + 0.030 + z_tier
	##   - PBOT sidewalk slab: dem + 0.175 + z_tier (Station 9 sidewalks: st9_z0 + 0.13)
	##   - Verge / tree well: dem + 0.150 + z_tier (or bare DEM off-corridor)
	var base: float = _wd.sample_height(gx, gz)
	if _is_station9_flat_street(gx, gz):
		if surface_kind == "sidewalk":
			return maxf(base, _wd.st9_z0 + 0.13)
		return maxf(base, _wd.st9_z0 + 0.06)

	match surface_kind:
		"road":
			var crown_t: float = clampf(1.0 - absf(lat_frac), 0.0, 1.0)
			return base + lerpf(0.015 + z_tier, 0.055 + z_tier, crown_t)
		"gutter":
			return base + 0.030 + z_tier
		"sidewalk":
			return base + 0.175 + z_tier
		"verge":
			return base + 0.150 + z_tier
		_:
			return base


func _push_decal(
	cx: float,
	cz: float,
	dir_2d: Vector2,
	half_w: float,
	half_l: float,
	surface_kind: String,
	z_tier: float,
	lat_frac: float,
	lift_m: float,
	mode_id: float,
	variant: float,
	wear: float,
	tint_srgb: Color,
	alpha_mult: float = 1.0
) -> bool:
	# Strictly validate off building footprints!
	if _is_inside_building(cx, cz, BLDG_MARGIN_M):
		_stats["rejected_building_overlaps"] = int(_stats["rejected_building_overlaps"]) + 1
		return false

	var fwd: Vector2 = dir_2d.normalized()
	if fwd.length_squared() < 0.01:
		fwd = Vector2(0.0, 1.0)
	# Guaranteed right-handed upward (+Y) basis: b_x = (fwd.y, slope_x, -fwd.x), b_z = (fwd.x, slope_z, fwd.y)
	# => det(Basis(b_x, up, b_z)) > 0 ALWAYS, so CW quad passes cull_back from every orientation!
	var right := Vector2(fwd.y, -fwd.x)

	var y_c: float = _sample_surface_y(cx, cz, surface_kind, z_tier, lat_frac)
	var sx_probe: float = maxf(half_w, 0.55)
	var sz_probe: float = maxf(half_l, 0.55)

	var y_r: float = _sample_surface_y(cx + right.x * sx_probe, cz + right.y * sx_probe, surface_kind, z_tier, lat_frac)
	var y_l: float = _sample_surface_y(cx - right.x * sx_probe, cz - right.y * sx_probe, surface_kind, z_tier, lat_frac)
	var y_f: float = _sample_surface_y(cx + fwd.x * sz_probe, cz + fwd.y * sz_probe, surface_kind, z_tier, lat_frac)
	var y_b: float = _sample_surface_y(cx - fwd.x * sz_probe, cz - fwd.y * sz_probe, surface_kind, z_tier, lat_frac)

	var slope_x: float = clampf((y_r - y_l) / (2.0 * sx_probe), -0.35, 0.35)
	var slope_z: float = clampf((y_f - y_b) / (2.0 * sz_probe), -0.35, 0.35)

	var b_x := Vector3(right.x, slope_x, right.y).normalized()
	var b_z := Vector3(fwd.x, slope_z, fwd.y).normalized()
	var up: Vector3 = b_z.cross(b_x).normalized()
	if up.y < 0.0:
		up = -up
	# Re-orthogonalize b_x cleanly in the surface tangent plane while keeping unit up & positive det
	b_x = up.cross(b_z).normalized()
	if b_z.cross(b_x).y < 0.0:
		b_x = -b_x

	# Lift above any subtle road crest across the decal footprint so edges NEVER dip below asphalt
	var y_top: float = maxf(y_c, maxf(0.5 * (y_l + y_r), 0.5 * (y_f + y_b))) + lift_m
	var xf := Transform3D(Basis(b_x * half_w, up, b_z * half_l), Vector3(cx, y_top, cz))

	var lin_col: Color = tint_srgb.srgb_to_linear()
	lin_col.a = clampf(alpha_mult, 0.0, 1.0)
	var seed_val: float = _rng.randf()
	var custom := Color(mode_id, seed_val, clampf(variant, 0.0, 1.0), clampf(wear, 0.0, 1.0))

	var bi: int = _bucket_index(cx, cz)
	(_buckets[bi] as Array).append([xf, lin_col, custom])
	return true


# =============================================================================
# 1. PBOT EMERALD-GREEN BIKE BOXES & SHARROW CONFLICT LANES (~24-30)
# =============================================================================

func _place_pbot_bike_boxes() -> void:
	for ix: Vector2 in _intersections:
		if int(_stats["bike_boxes"]) >= MAX_BIKE_BOXES:
			break
		# Skip Station 9 fire-bay preemption crosswalk so KEEP CLEAR stays spotless!
		if absf(ix.x - _wd.chavez_x) < 18.0 and absf(ix.y) < 30.0:
			continue

		var is_chavez: bool = absf(ix.x - _wd.chavez_x) < 28.0
		var is_major_ew: bool = (
			absf(ix.y - (-156.5)) < 18.0   # SE Hawthorne Blvd
			or absf(ix.y - (-654.0)) < 22.0 # SE Belmont St
			or absf(ix.y - 650.5) < 22.0    # SE Division St
		)
		var is_greenway: bool = (
			absf(ix.y - (-486.5)) < 18.0   # SE Taylor St Greenway
			or absf(ix.y - (-328.0)) < 18.0 # SE Main/Salmon
			or absf(ix.y - 286.0) < 18.0    # SE Lincoln St Greenway
		)

		# Approach descriptors: [travel_dir_2d, half_road_w, z_tier, is_sharrow]
		var approaches: Array = []
		if is_chavez and is_major_ew:
			# Major 4-way Portland arterial intersections (Chavez/Hawthorne, Chavez/Belmont, Chavez/Division)
			approaches = [
				[Vector2(0.0, -1.0), 7.35, 0.040, false],  # NB Chavez right curb lane
				[Vector2(0.0,  1.0), 7.35, 0.040, false],  # SB Chavez right curb lane
				[Vector2(1.0,  0.0), 6.15, 0.030, false],  # EB arterial bike box
				[Vector2(-1.0, 0.0), 6.15, 0.030, false],  # WB arterial bike box
			]
		elif is_chavez and is_greenway:
			# Neighborhood Greenway crossings across Chavez: 2 greenway bike boxes + 2 Chavez sharrow patches
			approaches = [
				[Vector2(1.0,  0.0), 4.55, 0.012, false],
				[Vector2(-1.0, 0.0), 4.55, 0.012, false],
				[Vector2(0.0, -1.0), 7.35, 0.040, true],
				[Vector2(0.0,  1.0), 7.35, 0.040, true],
			]
		else:
			# Commercial signalized intersections along Hawthorne/Belmont/Division (34th, 37th Bagdad, 42nd)
			approaches = [
				[Vector2(1.0,  0.0), 6.15, 0.030, false],
				[Vector2(-1.0, 0.0), 6.15, 0.030, false],
			]

		for ap: Array in approaches:
			if int(_stats["bike_boxes"]) >= MAX_BIKE_BOXES:
				break
			var travel_dir: Vector2 = ap[0]
			var hrw: float = float(ap[1])
			var z_tier: float = float(ap[2])
			var is_sharrow: bool = bool(ap[3])

			# Align heading gently with nearest real road segment heading if available
			var aligned_dir: Vector2 = _align_dir_to_nearest_road(ix, travel_dir)
			# Right-hand side of travel direction in Godot XZ (+X=East, +Z=South):
			#   travel (0,-1) North -> right is (+1, 0) East
			#   travel (0,+1) South -> right is (-1, 0) West
			#   travel (+1,0) East  -> right is (0, +1) South
			#   travel (-1,0) West  -> right is (0, -1) North
			var driver_right := Vector2(-aligned_dir.y, aligned_dir.x)

			# Place upstream of the crosswalk stop-bar in the approaching right-hand lane
			var setback_m: float = 15.2 if hrw >= 7.0 else (13.6 if hrw >= 5.8 else 12.2)
			var lane_offset_m: float = hrw - (2.15 if not is_sharrow else 1.75)
			var pos2: Vector2 = ix - aligned_dir * setback_m + driver_right * lane_offset_m

			if _too_close("bike", pos2, 9.0):
				continue

			var half_w: float = 1.65 if not is_sharrow else 1.05
			var half_l: float = 1.95 if not is_sharrow else 1.75
			var lat_frac: float = clampf(lane_offset_m / maxf(hrw, 1.0), 0.1, 0.92)
			var variant_v: float = _rng.randf_range(0.60, 0.95) if is_sharrow else _rng.randf_range(0.05, 0.42)
			var wear_v: float = _rng.randf_range(0.32, 0.84)
			var tint := Color(
				_rng.randf_range(0.92, 1.08),
				_rng.randf_range(0.94, 1.08),
				_rng.randf_range(0.92, 1.06)
			)

			if _push_decal(
				pos2.x, pos2.y, aligned_dir, half_w, half_l,
				"road", z_tier, lat_frac, LIFT_BIKE_BOX_M,
				MODE_BIKE_BOX, variant_v, wear_v, tint, 0.96
			):
				_record_point("bike", pos2)
				_stats["bike_boxes"] = int(_stats["bike_boxes"]) + 1


func _align_dir_to_nearest_road(ix: Vector2, nominal_dir: Vector2) -> Vector2:
	var best_d2: float = 625.0   # 25 m search radius
	var best_dir: Vector2 = nominal_dir
	for seg: Dictionary in _road_segs:
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(ix, seg["a"] as Vector2, seg["b"] as Vector2)
		var d2: float = q.distance_squared_to(ix)
		if d2 < best_d2:
			var sdir: Vector2 = seg["dir"]
			var dp: float = sdir.dot(nominal_dir)
			if absf(dp) > 0.72:
				best_d2 = d2
				best_dir = sdir if dp >= 0.0 else -sdir
	return best_dir.normalized()


# =============================================================================
# 2. TARRED ASPHALT CRACK-SEALS & PBOT UTILITY TRENCH REPAIR PATCHES (~280-310)
# =============================================================================

func _place_tar_cracks_and_utility_patches() -> void:
	# Sort segments so hero arterials (Chavez, Hawthorne, Belmont, Division) & Station 9 get richest density first!
	var ordered: Array[Dictionary] = _road_segs.duplicate()
	ordered.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var pa: int = int(a["prio"])
		var pb: int = int(b["prio"])
		if pa != pb:
			return pa > pb
		var ma: Vector2 = a["mid"]
		var mb: Vector2 = b["mid"]
		return ma.distance_squared_to(Vector2(-36.0, -30.0)) < mb.distance_squared_to(Vector2(-36.0, -30.0))
	)

	for seg: Dictionary in ordered:
		var cracks_done: bool = int(_stats["tar_cracks"]) >= MAX_TAR_CRACKS
		var patches_done: bool = int(_stats["utility_patches"]) >= MAX_UTILITY_PATCHES
		if cracks_done and patches_done:
			break

		var a: Vector2 = seg["a"]
		var b: Vector2 = seg["b"]
		var dir: Vector2 = seg["dir"]
		var seg_len: float = float(seg["len"])
		var hrw: float = float(seg["hrw"])
		var z_tier: float = float(seg["z_tier"])
		var prio: int = int(seg["prio"])
		var side_n := Vector2(-dir.y, dir.x)

		# Higher weathering density on major SE Portland bus/fire arterials (Chavez, Hawthorne, Belmont, Division)
		var step_m: float = 13.5 if prio >= 3 else (17.5 if prio == 2 else (24.0 if prio == 1 else 34.0))
		var dist: float = _rng.randf_range(3.0, minf(step_m * 0.7, seg_len))
		while dist < seg_len - 2.5:
			var t: float = dist / maxf(seg_len, 0.01)
			var base_p: Vector2 = a.lerp(b, t)
			dist += step_m * _rng.randf_range(0.75, 1.30)

			# Decide tar crack vs rectangular PBOT utility trench repair patch (~63% cracks / ~37% utility patches)
			var want_patch: bool = (not patches_done) and (cracks_done or _rng.randf() < 0.37)
			if want_patch and int(_stats["utility_patches"]) >= MAX_UTILITY_PATCHES:
				want_patch = false
			if not want_patch and int(_stats["tar_cracks"]) >= MAX_TAR_CRACKS:
				if int(_stats["utility_patches"]) < MAX_UTILITY_PATCHES:
					want_patch = true
				else:
					break

			var max_lat: float = maxf(hrw - (1.85 if want_patch else 1.35), 0.6)
			var lat: float = _rng.randf_range(-max_lat, max_lat)
			var pos2: Vector2 = base_p + side_n * lat

			# Keep Station 9 white KEEP CLEAR paint box clean & unoccluded
			if ST9_KEEP_CLEAR_RECT.has_point(pos2):
				continue
			if _too_close("bike", pos2, 5.5):
				continue
			if _too_close("tar_patch", pos2, 5.2 if want_patch else 4.2):
				continue

			var lat_frac: float = clampf(absf(lat) / maxf(hrw, 1.0), 0.0, 0.95)

			if want_patch:
				# PBOT saw-cut rectangular street utility repair patch (longitudinal or transverse utility cut!)
				var transverse: bool = _rng.randf() < 0.34
				var patch_dir: Vector2 = side_n if transverse else dir
				var half_w: float = _rng.randf_range(0.80, 1.35) if not transverse else _rng.randf_range(0.70, 1.10)
				var half_l: float = _rng.randf_range(1.25, 2.35) if not transverse else minf(_rng.randf_range(1.30, 2.10), hrw * 0.45)
				var variant_v: float = _rng.randf_range(0.60, 0.96)
				var wear_v: float = _rng.randf_range(0.25, 0.92)
				var tone: float = _rng.randf_range(0.82, 1.18)
				var tint := Color(tone * 0.98, tone, tone * 1.03)
				if _push_decal(
					pos2.x, pos2.y, patch_dir, half_w, half_l,
					"road", z_tier, lat_frac, LIFT_UTILITY_PATCH_M,
					MODE_TAR_PATCH, variant_v, wear_v, tint, 0.95
				):
					_record_point("tar_patch", pos2)
					_stats["utility_patches"] = int(_stats["utility_patches"]) + 1
			else:
				# Glossy rubberized tar crack-seal web / fissure ribbon
				var ang_jit: float = _rng.randf_range(-0.34, 0.34)
				var crack_dir: Vector2 = dir.rotated(ang_jit)
				var half_w: float = _rng.randf_range(0.68, 1.15)
				var half_l: float = _rng.randf_range(1.80, 3.10)
				var variant_v: float = _rng.randf_range(0.05, 0.48)
				var wear_v: float = _rng.randf_range(0.22, 0.90)
				var tone: float = _rng.randf_range(0.85, 1.15)
				var tint := Color(tone, tone, tone * 1.02)
				if _push_decal(
					pos2.x, pos2.y, crack_dir, half_w, half_l,
					"road", z_tier, lat_frac, LIFT_TAR_CRACK_M,
					MODE_TAR_PATCH, variant_v, wear_v, tint, 0.96
				):
					_record_point("tar_patch", pos2)
					_stats["tar_cracks"] = int(_stats["tar_cracks"]) + 1


# =============================================================================
# 3. CAST-IRON CURB STORM-DRAIN CATCH-BASIN GRATES (~170-200)
# =============================================================================

func _place_curb_storm_drains() -> void:
	# Priority hero storm drains right along Station 9 & immediate SE Chavez gutters first!
	var st9_drains: Array = [
		[-38.0, 1.0], [-21.5, 1.0], [16.5, 1.0], [33.5, 1.0],
		[-34.0, -1.0], [-14.0, -1.0], [12.0, -1.0], [30.0, -1.0],
	]
	for sd: Array in st9_drains:
		if int(_stats["storm_drains"]) >= MAX_STORM_DRAINS:
			break
		var gz: float = float(sd[0])
		var side: float = float(sd[1])
		# Station 9 hero curb sits at chavez_x +/- 7.0 m; nestle grate right against curb lip!
		var gx: float = _wd.chavez_x + side * 6.62
		var p2 := Vector2(gx, gz)
		if _too_close("drain", p2, 12.0):
			continue
		var tint := Color(_rng.randf_range(0.90, 1.10), _rng.randf_range(0.90, 1.08), _rng.randf_range(0.88, 1.06))
		if _push_decal(
			gx, gz, Vector2(0.0, 1.0), 0.42, 0.68,
			"gutter", 0.040, 0.96, LIFT_STORM_DRAIN_M,
			MODE_STORM_DRAIN, _rng.randf_range(0.18, 0.86), _rng.randf_range(0.3, 0.9), tint, 0.96
		):
			_record_point("drain", p2)
			_stats["storm_drains"] = int(_stats["storm_drains"]) + 1

	# Distribute along curbs of Chavez, Hawthorne, Belmont, Division & core traffic_lanes
	var ordered: Array[Dictionary] = _road_segs.duplicate()
	ordered.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return int(a["prio"]) > int(b["prio"])
	)

	var side_toggle: int = 0
	for seg: Dictionary in ordered:
		if int(_stats["storm_drains"]) >= MAX_STORM_DRAINS:
			break
		var a: Vector2 = seg["a"]
		var b: Vector2 = seg["b"]
		var dir: Vector2 = seg["dir"]
		var seg_len: float = float(seg["len"])
		var hrw: float = float(seg["hrw"])
		var z_tier: float = float(seg["z_tier"])
		var prio: int = int(seg["prio"])
		var side_n := Vector2(-dir.y, dir.x)

		var step_m: float = 28.0 if prio >= 2 else (38.0 if prio == 1 else 52.0)
		var dist: float = _rng.randf_range(6.0, minf(step_m * 0.8, seg_len))
		while dist < seg_len - 4.0 and int(_stats["storm_drains"]) < MAX_STORM_DRAINS:
			var t: float = dist / maxf(seg_len, 0.01)
			var mid_p: Vector2 = a.lerp(b, t)
			dist += step_m * _rng.randf_range(0.82, 1.24)
			side_toggle += 1
			var side_s: float = 1.0 if (side_toggle % 2 == 0) else -1.0

			# Nestle grate right inside concrete gutter pan (just inside curb face at hrw + 0.34!)
			var gutter_off: float = hrw - 0.14
			var pos2: Vector2 = mid_p + side_n * (side_s * gutter_off)

			# Keep drains clear of intersection crosswalk corners & driveways
			if _near_any_intersection(pos2, hrw + 7.5):
				continue
			if _too_close("drain", pos2, 18.0):
				continue

			var tint := Color(_rng.randf_range(0.88, 1.12), _rng.randf_range(0.88, 1.10), _rng.randf_range(0.88, 1.08))
			if _push_decal(
				pos2.x, pos2.y, dir, 0.42, 0.70,
				"gutter", z_tier, 0.96, LIFT_STORM_DRAIN_M,
				MODE_STORM_DRAIN, _rng.randf_range(0.12, 0.92), _rng.randf_range(0.25, 0.95), tint, 0.96
			):
				_record_point("drain", pos2)
				_stats["storm_drains"] = int(_stats["storm_drains"]) + 1


# =============================================================================
# 4. FALLEN PNW BIGLEAF MAPLE LEAVES & DAMP SIDEWALK-JOINT MOSS (~720-780)
# =============================================================================

func _place_maple_leaves_and_sidewalk_moss(inst: Dictionary) -> void:
	# 4A. Curb-gutter & sidewalk-edge Bigleaf Maple leaf drifts + Sidewalk expansion-joint moss!
	var ordered: Array[Dictionary] = _road_segs.duplicate()
	ordered.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var pa: int = int(a["prio"])
		var pb: int = int(b["prio"])
		if pa != pb:
			return pa > pb
		var ma: Vector2 = a["mid"]
		var mb: Vector2 = b["mid"]
		return ma.distance_squared_to(Vector2(-36.0, -20.0)) < mb.distance_squared_to(Vector2(-36.0, -20.0))
	)

	var gutter_leaf_cap: int = 330
	for seg: Dictionary in ordered:
		var leaves_full: bool = int(_stats["maple_leaves"]) >= gutter_leaf_cap
		var moss_full: bool = int(_stats["sidewalk_moss"]) >= MAX_SIDEWALK_MOSS
		if leaves_full and moss_full:
			break

		var a: Vector2 = seg["a"]
		var b: Vector2 = seg["b"]
		var dir: Vector2 = seg["dir"]
		var seg_len: float = float(seg["len"])
		var hrw: float = float(seg["hrw"])
		var z_tier: float = float(seg["z_tier"])
		var prio: int = int(seg["prio"])
		var side_n := Vector2(-dir.y, dir.x)

		# Walk both sides of each street segment placing organic maple leaf drifts & mossy sidewalk joints
		var leaf_step: float = 12.5 if prio >= 3 else (15.5 if prio == 2 else (20.0 if prio == 1 else 28.0))
		var moss_step: float = 13.5 if prio >= 3 else (17.5 if prio == 2 else (22.0 if prio == 1 else 30.0))

		for side_s: float in [-1.0, 1.0]:
			# --- Maple Leaf Gutter & Verge-Edge Drifts ---
			if int(_stats["maple_leaves"]) < gutter_leaf_cap:
				var d_l: float = _rng.randf_range(2.0, minf(leaf_step * 0.85, seg_len))
				while d_l < seg_len - 2.0 and int(_stats["maple_leaves"]) < gutter_leaf_cap:
					var t_l: float = d_l / maxf(seg_len, 0.01)
					var base_l: Vector2 = a.lerp(b, t_l)
					d_l += leaf_step * _rng.randf_range(0.68, 1.38)

					var in_gutter: bool = _rng.randf() < 0.64
					var lat_off: float = (hrw - _rng.randf_range(0.18, 0.42)) if in_gutter else (hrw + _rng.randf_range(1.65, 2.55))
					var surf_k: String = "gutter" if in_gutter else "sidewalk"
					var pos2: Vector2 = base_l + side_n * (side_s * lat_off)

					if _near_any_intersection(pos2, hrw + 4.8):
						continue
					if _too_close("leaf_moss", pos2, 2.2):
						continue

					var rot_dir: Vector2 = dir.rotated(_rng.randf_range(-0.9, 0.9))
					var hw_l: float = _rng.randf_range(0.55, 0.95)
					var hl_l: float = _rng.randf_range(0.70, 1.25)
					var tint := Color(
						_rng.randf_range(0.88, 1.14),
						_rng.randf_range(0.84, 1.10),
						_rng.randf_range(0.78, 1.04)
					)
					if _push_decal(
						pos2.x, pos2.y, rot_dir, hw_l, hl_l,
						surf_k, z_tier, 0.96, LIFT_MAPLE_LEAVES_M,
						MODE_LEAF_MOSS, _rng.randf_range(0.05, 0.56), _rng.randf_range(0.35, 0.98), tint, 0.95
					):
						_record_point("leaf_moss", pos2)
						_stats["maple_leaves"] = int(_stats["maple_leaves"]) + 1

			# --- Damp Pacific NW Sidewalk Expansion-Joint Moss ---
			if int(_stats["sidewalk_moss"]) < MAX_SIDEWALK_MOSS:
				var d_m: float = _rng.randf_range(3.0, minf(moss_step * 0.85, seg_len))
				while d_m < seg_len - 2.5 and int(_stats["sidewalk_moss"]) < MAX_SIDEWALK_MOSS:
					var t_m: float = d_m / maxf(seg_len, 0.01)
					var base_m: Vector2 = a.lerp(b, t_m)
					d_m += moss_step * _rng.randf_range(0.72, 1.35)

					# Sidewalk slab sits at hrw + 1.54 .. hrw + 3.14 (Station 9 sidewalks at chavez_x +/- 7.8..9.6)
					var on_st9_sw: bool = _is_station9_flat_street(base_m.x, base_m.y)
					var sw_off: float = _rng.randf_range(7.75, 9.15) if on_st9_sw else (hrw + _rng.randf_range(1.75, 2.85))
					var pos2: Vector2 = base_m + side_n * (side_s * sw_off)

					if ST9_BAY_APRON_RECT.has_point(pos2):
						continue
					if _near_any_intersection(pos2, hrw + 5.2):
						continue
					if _too_close("leaf_moss", pos2, 2.0):
						continue

					# 65% transverse expansion-joint seam across sidewalk, 35% longitudinal inner curb/edge seam!
					# Note: shader joint runs along local X (half_w) and thickness along local Z (half_l).
					var transverse: bool = _rng.randf() < 0.65
					var moss_dir: Vector2 = dir if transverse else side_n
					var hw_m: float = _rng.randf_range(0.55, 0.78) if transverse else _rng.randf_range(0.68, 1.18)
					var hl_m: float = _rng.randf_range(0.22, 0.36) if transverse else _rng.randf_range(0.24, 0.38)
					var tint := Color(
						_rng.randf_range(0.84, 1.12),
						_rng.randf_range(0.90, 1.16),
						_rng.randf_range(0.82, 1.08)
					)
					if _push_decal(
						pos2.x, pos2.y, moss_dir, hw_m, hl_m,
						"sidewalk", z_tier, 1.0, LIFT_SIDEWALK_MOSS_M,
						MODE_LEAF_MOSS, _rng.randf_range(0.66, 0.96), _rng.randf_range(0.30, 0.95), tint, 0.94
					):
						_record_point("leaf_moss", pos2)
						_stats["sidewalk_moss"] = int(_stats["sidewalk_moss"]) + 1

	# 4B. Fallen Bigleaf Maple Leaf Drifts directly around real broadleaf street-tree wells!
	var trees: Variant = inst.get("broadleaves", [])
	if trees is Array and int(_stats["maple_leaves"]) < MAX_MAPLE_LEAVES:
		var tree_list: Array = trees as Array
		var stride: int = maxi(1, tree_list.size() / 420)
		var ti: int = 0
		while ti < tree_list.size() and int(_stats["maple_leaves"]) < MAX_MAPLE_LEAVES:
			var row: Variant = tree_list[ti]
			ti += stride
			if not (row is Array) or (row as Array).size() < 3:
				continue
			var tx: float = float(row[0])
			var tz: float = float(row[2])
			if tx < CORE_XMIN or tx > CORE_XMAX or tz < CORE_ZMIN or tz > CORE_ZMAX:
				continue

			# Offset 0.9..1.9 m from trunk base so leaves ring the tree well naturally
			var ang: float = _rng.randf_range(0.0, TAU)
			var rad: float = _rng.randf_range(0.95, 1.95)
			var px: float = tx + cos(ang) * rad
			var pz: float = tz + sin(ang) * rad
			var pos2 := Vector2(px, pz)
			if _too_close("leaf_moss", pos2, 2.2):
				continue

			# Check if tree sits in a road planting verge/sidewalk vs yard so elevation matches seamlessly!
			var road_info: Dictionary = _nearest_road_surface_for_tree(pos2)
			var surf_k: String = str(road_info["kind"])
			var z_tier: float = float(road_info["z_tier"])
			if surf_k == "road":
				# Never dump tree-well leaves into middle of active driving lanes; keep to verge/gutter/ground!
				continue

			var rand_dir := Vector2(cos(ang + 0.7), sin(ang + 0.7))
			var hw_t: float = _rng.randf_range(0.68, 1.15)
			var hl_t: float = _rng.randf_range(0.68, 1.15)
			var tint := Color(
				_rng.randf_range(0.90, 1.14),
				_rng.randf_range(0.84, 1.08),
				_rng.randf_range(0.76, 1.02)
			)
			if _push_decal(
				px, pz, rand_dir, hw_t, hl_t,
				surf_k, z_tier, 0.98, LIFT_MAPLE_LEAVES_M,
				MODE_LEAF_MOSS, _rng.randf_range(0.04, 0.56), _rng.randf_range(0.45, 1.0), tint, 0.95
			):
				_record_point("leaf_moss", pos2)
				_stats["maple_leaves"] = int(_stats["maple_leaves"]) + 1


func _nearest_road_surface_for_tree(p2: Vector2) -> Dictionary:
	var best_d: float = 999.0
	var best_hrw: float = 4.55
	var best_z_tier: float = 0.012
	for seg: Dictionary in _road_segs:
		var mid: Vector2 = seg["mid"]
		if mid.distance_squared_to(p2) > 1600.0:   # fast 40 m reject
			continue
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(p2, seg["a"] as Vector2, seg["b"] as Vector2)
		var d: float = q.distance_to(p2)
		if d < best_d:
			best_d = d
			best_hrw = float(seg["hrw"])
			best_z_tier = float(seg["z_tier"])

	if best_d < best_hrw - 0.35:
		return {"kind": "road", "z_tier": best_z_tier}
	if best_d < best_hrw + 0.42:
		return {"kind": "gutter", "z_tier": best_z_tier}
	if best_d < best_hrw + 1.58:
		return {"kind": "verge", "z_tier": best_z_tier}
	if best_d < best_hrw + 3.20:
		return {"kind": "sidewalk", "z_tier": best_z_tier}
	return {"kind": "ground", "z_tier": 0.0}
