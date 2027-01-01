class_name WorldDestructionAndFire
extends Node3D
## V11-C1 UNIVERSAL WORLD DESTRUCTION & OUTDOOR FIRE
##
## apply_world_tool_hit()  swing any tool at anything. Buildings are forwarded to DestructibleStructureManager. Fences,
##                         signs, bins, benches, bushes, trees, poles, furniture and parked cars have 100 HP each.
## ignite_world_object()   lights a prop, a parked car or a building (buildings go to FirePropagationEngine).
## cool_world_fires()      call every frame the nozzle is open, next to FirePropagationEngine.apply_water_stream().
##
## Street props are drawn by chunked MultiMeshes owned by other scripts. They are indexed here straight from the JSON
## records those scripts read, and a smashed one is shrunk to nothing in the chunk that draws it. Positions never come
## from the GPU, so this also works headless. Nothing here costs frame time until something is hit or burning.

signal prop_smashed(world_pos: Vector3, kind: String)
signal world_fire_started(world_pos: Vector3, kind: String)
signal world_fire_extinguished(world_pos: Vector3, kind: String)

const MAX_FIRES: int = 12
const MAX_DEBRIS: int = 48
const DEBRIS_LIFE: float = 14.0
const MAX_DECALS: int = 16
const DECAL_LIFE: float = 25.0
const MAX_STAGED_CARS: int = 4

const SOLID_MASK: int = 1 | 2 | 4 | 16
const LAYER_WALL: int = 2
const LAYER_VEHICLE: int = 4
const LAYER_DEBRIS: int = 32             # not in the player's mask, so rubble never traps the player
const RENDER_LAYER: int = 8              # main cameras only, skipped by the mirrors
const GRID: float = 6.0

const SPREAD_TICK: float = 1.5
const SPREAD_RADIUS: float = 6.5
const SPREAD_MIN: float = 0.55
const SPREAD_RATE: float = 0.17

const FLAMES_PER_FIRE: int = 8
const SMOKE_SLOTS: int = 16
const STEAM_CAP: int = 48
const LIGHTS: int = 3
const LIGHT_RANGE: float = 160.0
const SAMPLE_RATE: int = 22050

## Damage per blow (34 - 50), by what the tool is made for.
const TOOL_DAMAGE: Dictionary = {
	"fire_axe": {"wood": 50.0, "foliage": 50.0, "plastic": 42.0, "fabric": 42.0, "glass": 50.0, "metal": 36.0, "vehicle": 38.0, "stone": 34.0},
	"flathead_axe": {"wood": 46.0, "foliage": 44.0, "plastic": 44.0, "fabric": 38.0, "glass": 50.0, "metal": 38.0, "vehicle": 40.0, "stone": 38.0},
	"halligan": {"wood": 38.0, "foliage": 34.0, "plastic": 44.0, "fabric": 36.0, "glass": 50.0, "metal": 50.0, "vehicle": 50.0, "stone": 40.0},
	"ny_hook": {"wood": 42.0, "foliage": 36.0, "plastic": 46.0, "fabric": 44.0, "glass": 50.0, "metal": 50.0, "vehicle": 50.0, "stone": 38.0},
	"pike_pole": {"wood": 36.0, "foliage": 34.0, "plastic": 38.0, "fabric": 42.0, "glass": 50.0, "metal": 34.0, "vehicle": 34.0, "stone": 34.0},
}
const MIN_DAMAGE: float = 34.0

const CEDAR := Color(0.55, 0.39, 0.25)
const BARN_RED := Color(0.52, 0.13, 0.10)
const LEAF := Color(0.20, 0.34, 0.13)
const STEEL := Color(0.56, 0.58, 0.60)

## Every batched prop: [source, list, draws, kind, label, material, half size (x, height, z), flammability, placement, colour]
## draws = [[node prefix, chunk size in metres, split]]. They repeat what the script that draws the prop uses:
## MultiMeshWorldBuilder ("inst"), LivingPropsLoader ("living"), PortlandStreetCamps ("camps") and the two parks.
const SPECS: Array[Array] = [
	["inst", "fences_cedar", [["MM_Fence_CedarPriv", 160.0, ""]], "fence", "WOOD FENCE", "wood", Vector3(1.23, 1.84, 0.06), 1.0, "scale", CEDAR],
	["inst", "fences_picket_red", [["MM_Fence_PicketRed", 160.0, ""]], "fence", "PICKET FENCE", "wood", Vector3(1.22, 1.12, 0.06), 1.0, "scale", BARN_RED],
	["inst", "fences_cedar_wire", [["MM_Fence_CedarWire", 160.0, ""]], "fence", "WIRE FENCE", "wood", Vector3(1.23, 1.08, 0.06), 0.8, "scale", CEDAR],
	["inst", "fences_chainlink", [["MM_Fence_Chainlink", 160.0, ""]], "fence", "CHAIN-LINK FENCE", "metal", Vector3(1.21, 1.26, 0.05), 0.0, "scale", STEEL],
	["inst", "arbors_red", [["MM_Arbor_LatticeRed", 160.0, ""]], "fence", "GARDEN ARBOR", "wood", Vector3(0.91, 2.33, 0.46), 1.0, "scale", BARN_RED],
	["inst", "retaining_walls", [["MM_RetainingWalls", 160.0, ""]], "wall", "GARDEN WALL", "stone", Vector3(1.21, 0.56, 0.20), 0.0, "scale", Color(0.42, 0.42, 0.40)],
	["inst", "bushes", [["MM_PNW_Bushes", 160.0, ""]], "bush", "BUSH", "foliage", Vector3(0.62, 1.10, 0.62), 0.7, "scale", LEAF],
	["inst", "flowers_white", [["MM_Flowers_White", 160.0, ""]], "bush", "HYDRANGEA", "foliage", Vector3(0.55, 1.00, 0.55), 0.5, "scale", LEAF],
	["inst", "flowers_color", [["MM_Flowers_Color", 160.0, ""]], "bush", "FLOWER BED", "foliage", Vector3(0.48, 0.74, 0.48), 0.5, "scale", LEAF],
	["inst", "hedges_boxwood", [["MM_Hedge_Boxwood", 160.0, ""]], "bush", "BOXWOOD HEDGE", "foliage", Vector3(1.19, 0.88, 0.34), 0.7, "scale", LEAF],
	["inst", "hedges_arborvitae", [["MM_Hedge_Arborvitae", 160.0, ""]], "bush", "ARBORVITAE", "foliage", Vector3(0.42, 1.80, 0.42), 1.1, "scale", LEAF],
	["inst", "conifers", [["MM_Fir_Hi", 70.0, ""], ["MM_Fir_Mid", 70.0, ""], ["MM_Fir_LOD", 180.0, ""]], "tree", "DOUGLAS FIR", "wood", Vector3(0.26, 4.0, 0.26), 0.4, "fir", Color(0.36, 0.25, 0.17)],
	["inst", "broadleaves", [["MM_Maple_Hi", 70.0, "maple"], ["MM_Oak_Hi", 70.0, "oak"], ["MM_Cherry_Hi", 70.0, "cherry"], ["MM_Broad_Mid", 70.0, ""], ["MM_Maple_LOD", 180.0, ""]], "tree", "STREET TREE", "wood", Vector3(0.28, 3.0, 0.28), 0.3, "maple", Color(0.38, 0.29, 0.21)],
	["inst", "streetlights", [["MM_PBOT_Lights", 180.0, ""]], "streetlight", "STREETLIGHT", "metal", Vector3(0.16, 7.5, 0.16), 0.0, "yaw", STEEL],
	["inst", "power_poles", [["MM_PGE_PowerPoles", 180.0, ""]], "pole", "POWER POLE", "wood", Vector3(0.18, 9.0, 0.18), 0.25, "yaw", Color(0.34, 0.25, 0.18)],
	["inst", "hydrants_3d", [["MM_Hydrants", 180.0, ""]], "hydrant", "FIRE HYDRANT", "metal", Vector3(0.21, 0.90, 0.21), 0.0, "none", Color(0.78, 0.62, 0.12)],
	["inst", "signs_stop", [["MM_Sign_STOP", 180.0, ""]], "sign", "STOP SIGN", "metal", Vector3(0.38, 2.73, 0.05), 0.0, "sign", Color(0.68, 0.08, 0.08)],
	["inst", "signs_speed20", [["MM_Sign_Speed20", 180.0, ""]], "sign", "SPEED SIGN", "metal", Vector3(0.30, 2.68, 0.05), 0.0, "sign", Color(0.86, 0.86, 0.86)],
	["inst", "signs_pedbike", [["MM_Sign_PedBike", 180.0, ""]], "sign", "CROSSING SIGN", "metal", Vector3(0.38, 2.73, 0.05), 0.0, "sign", Color(0.82, 0.78, 0.10)],
	["inst", "signs_streetname", [["MM_Sign_StreetName", 180.0, ""]], "sign", "STREET SIGN", "metal", Vector3(0.30, 3.22, 0.05), 0.0, "yaw", Color(0.06, 0.36, 0.20)],
	["inst", "trimet_poles", [["MM_TriMet_Poles", 180.0, ""]], "sign", "BUS STOP SIGN", "metal", Vector3(0.22, 2.95, 0.05), 0.0, "yaw", Color(0.10, 0.28, 0.56)],
	["inst", "bike_racks", [["MM_BikeRacks", 180.0, ""]], "rack", "BIKE RACK", "metal", Vector3(0.39, 0.89, 0.05), 0.0, "yaw", STEEL],
	["inst", "gas_meters", [["MM_NWN_GasMeters", 180.0, ""]], "meter", "GAS METER", "metal", Vector3(0.28, 0.89, 0.28), 0.0, "yaw", STEEL],
	["inst", "electric_meters", [["MM_PGE_ElecMeters", 180.0, ""]], "meter", "ELECTRIC METER", "metal", Vector3(0.14, 3.1, 0.26), 0.0, "yaw", STEEL],
	["living", "bin_garbage_gray", [["LCP_bin_garbage_gray", 240.0, ""]], "trash", "GARBAGE BIN", "plastic", Vector3(0.31, 1.06, 0.36), 0.9, "scale", Color(0.30, 0.31, 0.32)],
	["living", "bin_recycle_blue", [["LCP_bin_recycle_blue", 240.0, ""]], "trash", "RECYCLING BIN", "plastic", Vector3(0.31, 1.06, 0.36), 0.9, "scale", Color(0.10, 0.25, 0.55)],
	["living", "bin_compost_green", [["LCP_bin_compost_green", 240.0, ""]], "trash", "COMPOST BIN", "plastic", Vector3(0.31, 1.06, 0.36), 0.8, "scale", Color(0.12, 0.36, 0.18)],
	["living", "trash_can_city", [["LCP_trash_can_city", 240.0, ""]], "trash", "TRASH CAN", "metal", Vector3(0.29, 1.02, 0.29), 0.8, "scale", Color(0.16, 0.20, 0.18)],
	["living", "mailbox_usps_blue", [["LCP_mailbox_usps_blue", 240.0, ""]], "mailbox", "USPS MAILBOX", "metal", Vector3(0.27, 1.25, 0.27), 0.0, "scale", Color(0.08, 0.16, 0.42)],
	["living", "mailbox_porch_post", [["LCP_mailbox_porch_post", 240.0, ""]], "mailbox", "MAILBOX", "wood", Vector3(0.12, 1.11, 0.40), 0.6, "scale", CEDAR],
	["living", "little_free_library", [["LCP_little_free_library", 240.0, ""]], "furniture", "LITTLE FREE LIBRARY", "wood", Vector3(0.35, 1.64, 0.26), 1.0, "scale", Color(0.30, 0.42, 0.50)],
	["living", "porch_chair_adirondack", [["LCP_porch_chair_adirondack", 240.0, ""]], "bench", "PORCH CHAIR", "wood", Vector3(0.39, 0.93, 0.42), 0.9, "scale", CEDAR],
	["living", "potted_plant_terracotta", [["LCP_potted_plant_terracotta", 240.0, ""]], "planter", "PLANTER", "stone", Vector3(0.30, 0.75, 0.30), 0.0, "scale", Color(0.60, 0.31, 0.19)],
	["living", "ac_condenser_unit", [["LCP_ac_condenser_unit", 240.0, ""]], "appliance", "AC UNIT", "metal", Vector3(0.38, 0.72, 0.38), 0.0, "scale", STEEL],
	["living", "picnic_table_park", [["LCP_picnic_table_park", 240.0, ""]], "bench", "PICNIC TABLE", "wood", Vector3(1.05, 0.76, 0.83), 0.8, "scale", CEDAR],
	["living", "cafe_table_umbrella", [["LCP_cafe_table_umbrella", 240.0, ""]], "furniture", "CAFE TABLE", "fabric", Vector3(0.80, 2.40, 0.80), 0.8, "scale", Color(0.52, 0.16, 0.12)],
	["living", "traffic_cone_orange", [["LCP_traffic_cone_orange", 240.0, ""]], "cone", "TRAFFIC CONE", "plastic", Vector3(0.19, 0.72, 0.19), 0.5, "scale", Color(0.90, 0.30, 0.05)],
	["living", "bbq_grill_charcoal", [["LCP_bbq_grill_charcoal", 240.0, ""]], "appliance", "BBQ GRILL", "metal", Vector3(0.34, 1.01, 0.30), 0.0, "scale", Color(0.08, 0.08, 0.09)],
	["camps", "camp_dome_tent_blue", [["Camp_camp_dome_tent_blue", 160.0, ""]], "camp", "TENT", "fabric", Vector3(1.10, 1.25, 1.00), 1.2, "scale", Color(0.14, 0.28, 0.50)],
	["camps", "camp_dome_tent_green", [["Camp_camp_dome_tent_green", 160.0, ""]], "camp", "TENT", "fabric", Vector3(1.10, 1.25, 1.00), 1.2, "scale", Color(0.18, 0.34, 0.20)],
	["camps", "camp_tarp_shelter", [["Camp_camp_tarp_shelter", 160.0, ""]], "camp", "TARP SHELTER", "fabric", Vector3(1.40, 1.45, 1.10), 1.2, "scale", Color(0.16, 0.34, 0.58)],
	["camps", "camp_shopping_cart", [["Camp_camp_shopping_cart", 160.0, ""]], "cart", "SHOPPING CART", "metal", Vector3(0.29, 0.98, 0.47), 0.5, "scale", STEEL],
	["camps", "camp_trash_pile", [["Camp_camp_trash_pile", 160.0, ""]], "trash", "TRASH PILE", "fabric", Vector3(0.80, 0.58, 0.65), 1.3, "scale", Color(0.22, 0.22, 0.23)],
	["tabor", "benches", [["Tabor_benches", 180.0, ""]], "bench", "STONE BENCH", "stone", Vector3(0.90, 0.85, 0.35), 0.0, "scale", Color(0.48, 0.47, 0.44)],
	["tabor", "picnic_tables", [["Tabor_picnic_tables", 180.0, ""]], "bench", "PICNIC TABLE", "wood", Vector3(1.05, 0.76, 0.83), 0.8, "scale", CEDAR],
	["tabor", "trail_signs", [["Tabor_trail_signs", 180.0, ""]], "sign", "TRAIL SIGN", "wood", Vector3(0.45, 1.80, 0.10), 0.8, "scale", CEDAR],
	["tabor", "rhododendrons", [["Tabor_rhododendrons", 180.0, ""]], "bush", "RHODODENDRON", "foliage", Vector3(0.80, 1.40, 0.80), 0.6, "scale", LEAF],
	["park", "rhododendrons", [["Park_rhododendrons", 120.0, ""]], "bush", "RHODODENDRON", "foliage", Vector3(0.80, 1.40, 0.80), 0.6, "scale", LEAF],
]

## Props that are their own scene instance, by GLB name: [kind, label, material, half size, flammability, colour]
const STANDALONE: Dictionary = {
	"park_bench": ["bench", "PARK BENCH", "wood", Vector3(0.66, 0.86, 0.35), 0.8, CEDAR],
	"bicycle_commuter": ["bicycle", "BICYCLE", "metal", Vector3(0.30, 1.10, 0.77), 0.0, STEEL],
	"bicycle_mountain": ["bicycle", "BICYCLE", "metal", Vector3(0.30, 1.10, 0.77), 0.0, STEEL],
	"trimet_bus_shelter": ["shelter", "BUS SHELTER", "glass", Vector3(1.38, 2.55, 0.84), 0.0, Color(0.70, 0.80, 0.84)],
	"gym_bench_press": ["bench", "WEIGHT BENCH", "metal", Vector3(0.75, 1.20, 0.75), 0.0, STEEL],
	"fire_hydrant_real": ["hydrant", "FIRE HYDRANT", "metal", Vector3(0.21, 0.90, 0.21), 0.0, Color(0.78, 0.62, 0.12)],
	"v10_veh_subaru_outback": ["car", "PARKED CAR", "vehicle", Vector3(0.94, 1.72, 2.42), 0.45, Color(0.25, 0.30, 0.34)],
	"v10_veh_toyota_prius": ["car", "PARKED CAR", "vehicle", Vector3(0.90, 1.45, 2.28), 0.45, Color(0.62, 0.64, 0.66)],
	"v10_veh_rivian_suv": ["car", "PARKED CAR", "vehicle", Vector3(1.01, 1.86, 2.53), 0.45, Color(0.26, 0.34, 0.30)],
	"v10_veh_delivery_van": ["car", "DELIVERY VAN", "vehicle", Vector3(1.08, 2.65, 3.05), 0.45, Color(0.84, 0.84, 0.82)],
	"v10_veh_ppb_interceptor": ["car", "POLICE CAR", "vehicle", Vector3(0.98, 1.82, 2.50), 0.45, Color(0.10, 0.11, 0.13)],
}

## Interior pieces: [label, material, height, bottom, flammability]. Everything else uses the default.
const FURNITURE: Dictionary = {
	"sofa": ["SOFA", "fabric", 0.90, 0.0, 1.2], "loveseat": ["LOVESEAT", "fabric", 0.90, 0.0, 1.2], "armchair": ["ARMCHAIR", "fabric", 0.90, 0.0, 1.2],
	"bed": ["BED", "fabric", 0.80, 0.0, 1.2], "tv_console": ["TV", "glass", 1.20, 0.0, 0.6], "floor_lamp": ["LAMP", "metal", 1.60, 0.0, 0.4],
	"bookshelf": ["BOOKSHELF", "wood", 1.90, 0.0, 1.0], "fridge": ["FRIDGE", "metal", 1.80, 0.0, 0.0], "stove": ["STOVE", "metal", 0.95, 0.0, 0.0],
	"upper": ["CABINET", "wood", 0.75, 1.40, 0.8], "counter": ["COUNTER", "wood", 0.92, 0.0, 0.7], "sink": ["SINK", "stone", 0.95, 0.0, 0.0],
	"bathtub": ["BATHTUB", "stone", 0.60, 0.0, 0.0], "toilet": ["TOILET", "stone", 0.80, 0.0, 0.0], "washer_dryer": ["WASHER", "metal", 0.95, 0.0, 0.0],
	"exhibit_case": ["DISPLAY CASE", "glass", 1.20, 0.0, 0.0], "hose_rack": ["HOSE RACK", "metal", 1.60, 0.0, 0.3],
}
const FURNITURE_DEFAULT: Array = ["FURNITURE", "wood", 0.80, 0.0, 0.9]
const NOT_FURNITURE: Array[String] = ["rug", "rug_small", "runner"]

## Fire behaviour: growth per second, seconds of fuel, flame height, soot (0 grey, 1 black), heat given off, water needed
const FIRE: Dictionary = {
	"car":       [0.055, 420.0, 2.3, 1.0, 1.5, 3.0],
	"fence":     [0.085, 110.0, 1.7, 0.2, 1.0, 1.0],
	"bush":      [0.140, 60.0, 1.6, 0.1, 0.9, 0.8],
	"tree":      [0.050, 150.0, 4.6, 0.25, 1.4, 1.9],
	"trash":     [0.120, 130.0, 1.5, 0.85, 0.9, 1.0],
	"camp":      [0.140, 150.0, 1.9, 0.9, 1.1, 1.2],
	"furniture": [0.100, 120.0, 1.5, 0.6, 1.0, 1.0],
	"debris":    [0.080, 120.0, 1.3, 0.4, 0.9, 1.0],
}
## Which fire profile a prop burns with, and the words callers may use for `kind`.
const FIRE_KIND: Dictionary = {
	"car": "car", "vehicle": "car", "parked_car": "car", "fence": "fence", "fences": "fence", "bush": "bush", "bushes": "bush", "shrub": "bush",
	"hedge": "bush", "flower": "bush", "tree": "tree", "trees": "tree", "pole": "tree", "trash": "trash", "trash_bin": "trash", "trash_bins": "trash",
	"bin": "trash", "dumpster": "trash", "cart": "trash", "cone": "trash", "camp": "camp", "tent": "camp", "encampment": "camp", "furniture": "furniture",
	"bench": "furniture", "benches": "furniture", "mailbox": "furniture", "sign": "furniture", "bicycle": "trash", "debris": "debris",
	"building": "building", "structure": "building", "house": "building",
}


## Anything that can be smashed or burned, created the first time it is touched.
class Target:
	extends RefCounted
	var key: String = ""
	var kind: String = ""
	var label: String = ""
	var mat: String = "wood"
	var color: Color = Color.WHITE
	var half: Vector3 = Vector3.ONE          # x and z half extents, y = full height
	var xf: Transform3D = Transform3D.IDENTITY     # unscaled, origin at the base
	var flam: float = 0.0
	var hp: float = 100.0
	var heat: float = 0.0
	var heat_at: float = 0.0
	var smashed: bool = false
	var shake: float = 0.0
	var prop_id: int = -1                    # batched prop
	var draws: Array = []                    # [[MultiMesh, index, Transform3D]] once it has been looked up
	var streamed: Array = []                 # [[table, cell, record]] collider records taken out of CollisionStreamer
	var node: Node3D = null                  # standalone scene
	var rest: Transform3D = Transform3D.IDENTITY
	var shapes: Array[CollisionShape3D] = []
	var overrides: Array = []                # [MeshInstance3D, surface, material] to restore
	var char_mats: Array[ShaderMaterial] = []
	var glass_gone: bool = false
	var interior: RefCounted = null          # furniture
	var piece: Dictionary = {}
	var saved: Array = []                    # [[archetype, float offset, 16 floats]]
	var decals: Array[Decal] = []

	func centre() -> Vector3:
		return xf.origin + Vector3.UP * half.y * 0.5


class Fire:
	extends RefCounted
	var id: int = 0
	var kind: String = ""
	var label: String = ""
	var pos: Vector3 = Vector3.ZERO
	var xf: Transform3D = Transform3D.IDENTITY
	var half: Vector3 = Vector3(0.6, 0.6, 0.6)
	var intensity: float = 0.1
	var fuel: float = 60.0
	var age: float = 0.0
	var wet: float = 0.0                     # seconds since water stopped hitting it, counting down
	var prof: Array = []
	var target: Target = null
	var seed_f: float = 0.0
	var building_dist: float = INF
	var building_heat: float = 0.0
	var building_done: bool = false
	var next_pop: float = INF
	var pops: int = 0
	var steam_debt: float = 0.0

	func reach() -> float:
		return clampf(maxf(half.x, half.z), 0.5, 2.6)


var world_data: WorldData = null
var weather_ctrl: WeatherLightingController = null
var destructible_mgr: DestructibleStructureManager = null
var fire_engine: FirePropagationEngine = null
var audio_mgr: SimAudioManager = null
var sound_enabled: bool = true
var last_label: String = ""                  ## text of the latest hit, e.g. "DAMAGED FENCE (50%)"

var _rng := RandomNumberGenerator.new()
var _clock: float = 0.0

# Prop index
var _items: Array = []                       # one record list per SPECS row
var _p_spec: PackedInt32Array = PackedInt32Array()
var _p_rec: PackedInt32Array = PackedInt32Array()
var _p_pos: PackedVector3Array = PackedVector3Array()
var _grid: Dictionary = {}                   # Vector2i -> Array of prop ids
var _targets: Dictionary = {}                # key -> Target
var _shaking: Array[Target] = []
var _lamps_before: Array = []

# Other systems, found among our siblings
var _hosts: Array[Node] = []                 # scripts that own MultiMesh chunks
var _car_parents: Array[Node] = []           # nodes whose children are standalone props
var _solid_bodies: Array[StaticBody3D] = []
var _streamer: CollisionStreamer = null
var _interiors: DetailedBuildingInteriors = null
var _player: Node3D = null

# Fires
var _fires: Array[Fire] = []
var _burning: Dictionary = {}                # target key -> Fire
var _next_fire: int = 1
var _spread_t: float = 0.0
var _visual_t: float = 0.0
var _env_t: float = 9.0
var _light_t: float = 9.0
var _wind: Vector3 = Vector3.ZERO
var _rain: float = 0.0
var _staged: Array[Target] = []              # cars placed by spawn_car_fire()

# Rendering
var _flame_mat: ShaderMaterial = null
var _smoke_mats: Array[ShaderMaterial] = []  # black, grey
var _steam_mat: ShaderMaterial = null
var _flames: MultiMeshInstance3D = null
var _smoke: Array[MultiMeshInstance3D] = []
var _steam: MultiMeshInstance3D = null
var _flame_buf := PackedFloat32Array()
var _steam_buf := PackedFloat32Array()
var _puffs: Array[Dictionary] = []
var _puff_i: int = 0
var _puffs_live: int = 0
var _lights: Array[OmniLight3D] = []
var _light_fires: Array = []
var _char_shader: Shader = null
var _clear_glass: StandardMaterial3D = null

# Impact effects
var _bodies: Array[RigidBody3D] = []
var _body_i: int = 0
var _live: Dictionary = {}                   # RigidBody3D -> age
var _debris_mesh: Dictionary = {}
var _debris_mat: Dictionary = {}
var _chips: Array[GPUParticles3D] = []
var _sparks: Array[GPUParticles3D] = []
var _dust: Array[GPUParticles3D] = []
var _turn: Dictionary = {"chips": 0, "sparks": 0, "dust": 0}
var _decals: Array[Decal] = []
var _decal_i: int = 0
var _decal_age: PackedFloat32Array = PackedFloat32Array()
var _crack_img: Image = null
var _crack_tex: ImageTexture = null

# Sound
var _voices: Array[AudioStreamPlayer3D] = []
var _voice_i: int = 0
var _loops: Array[AudioStreamPlayer3D] = []
var _wavs: Dictionary = {}
var _bake_task: int = -1


# ============================================================================== setup

func setup(wd: WorldData, wx: WeatherLightingController, dest_mgr: DestructibleStructureManager, fire_eng: FirePropagationEngine,
		audio_ref: SimAudioManager = null, instances_dict: Dictionary = {}) -> void:
	name = "WorldDestructionAndFire"
	world_data = wd
	weather_ctrl = wx
	destructible_mgr = dest_mgr
	fire_engine = fire_eng
	audio_mgr = audio_ref
	_rng.seed = 1109
	_find_links()
	_build_index(instances_dict if not instances_dict.is_empty() else _load_json("res://data/sim_v4_instances.json"))
	_build_fire_visuals()
	_build_impact_effects()
	_build_audio()
	_bake_task = WorkerThreadPool.add_task(_bake)
	print("  WorldDestructionAndFire: %d breakable props indexed, %d fire slots, %d debris bodies" % [_p_pos.size(), MAX_FIRES, MAX_DEBRIS])


func _exit_tree() -> void:
	_wait_for_bake()


func _load_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if typeof(parsed) == TYPE_DICTIONARY else {}


func _build_index(inst: Dictionary) -> void:
	var camps := {}
	for camp: Dictionary in _load_json("res://data/portland_camps.json").get("camps", []):
		var props: Dictionary = camp.get("props", {})
		for k: String in props:
			if not camps.has(k):
				camps[k] = []
			(camps[k] as Array).append_array(props[k])
	var sources := {"inst": inst, "living": _load_json("res://data/living_city_props.json"), "camps": camps,
		"tabor": _load_json("res://data/mt_tabor_park_hero.json"), "park": _load_json("res://data/laurelhurst_park_hero.json")}
	_items.clear()
	_p_spec.clear()
	_p_rec.clear()
	_p_pos.clear()
	_grid.clear()
	for si in range(SPECS.size()):
		var rows: Array = (sources[SPECS[si][0]] as Dictionary).get(SPECS[si][1], [])
		var parks: bool = SPECS[si][0] in ["tabor", "park"]
		_items.append(rows)
		for ri in range(rows.size()):
			var r: Array = rows[ri]
			var p := Vector3(float(r[0]), float(r[1]), float(r[2]))
			if parks and r.size() > 5:
				p.y += float(r[5])                      # seats the prop on the ground that is drawn there
			var cell := Vector2i(floori(p.x / GRID), floori(p.z / GRID))
			if not _grid.has(cell):
				_grid[cell] = []
			(_grid[cell] as Array).append(_p_pos.size())
			_p_spec.append(si)
			_p_rec.append(ri)
			_p_pos.append(p)


## Siblings come and go in any order, so this runs again before every blow. It is a short loop.
func _find_links() -> void:
	var host := get_parent()
	if host == null:
		return
	_hosts.clear()
	_car_parents.clear()
	_solid_bodies.clear()
	for n in host.get_children():
		if n is MultiMeshWorldBuilder or n is LivingPropsLoader or n is PortlandStreetCamps or n is MtTaborHeroPark or n is LaurelhurstCinematicVFX:
			_hosts.append(n)
		elif n is NightCityLifeController:
			_car_parents.append(n)
			for c in n.get_children():
				if c is StaticBody3D:
					_solid_bodies.append(c)
		elif n.name == &"Portland_FMA9_V5_World":
			_car_parents.append(n)
		elif n is StaticBody3D and String(n.name).begins_with("Hero_Solid"):
			_solid_bodies.append(n)
		elif n is CollisionStreamer:
			_streamer = n
		elif n is DetailedBuildingInteriors:
			_interiors = n
		elif n is PlayerController:
			_player = n


# ============================================================================== finding things

func _prop_target(id: int) -> Target:
	var key := "p%d" % id
	if _targets.has(key):
		return _targets[key]
	var spec: Array = SPECS[_p_spec[id]]
	var r: Array = _items[_p_spec[id]][_p_rec[id]]
	var t := Target.new()
	t.key = key
	t.prop_id = id
	t.kind = spec[3]
	t.label = spec[4]
	t.mat = spec[5]
	t.flam = spec[7]
	t.color = spec[9]
	t.half = (spec[6] as Vector3) * _scale_of(spec[8], r)
	t.xf = Transform3D(Basis(Vector3.UP, _yaw_of(spec[8], r)), _p_pos[id])
	_targets[key] = t
	return t


func _yaw_of(placement: String, r: Array) -> float:
	match placement:
		"none":
			return 0.0
		"fir", "maple":
			return float(r[4])
		"sign":
			return float(r[3]) + PI * 0.5
	return float(r[3]) if r.size() > 3 else 0.0


func _scale_of(placement: String, r: Array) -> float:
	match placement:
		"fir":
			return clampf(float(r[3]) / 13.0, 0.72, 2.35)
		"maple":
			return clampf(float(r[3]) / 9.8, 0.70, 2.05)
		"scale":
			return float(r[4]) if r.size() > 4 else 1.0
	return 1.0


## The MultiMesh instances that draw one prop: [[MultiMesh, index, its transform]].
func _draws_of(t: Target) -> Array:
	if not t.draws.is_empty() or t.prop_id < 0:
		return t.draws
	var spec: Array = SPECS[_p_spec[t.prop_id]]
	var rows: Array = _items[_p_spec[t.prop_id]]
	var rec := _p_rec[t.prop_id]
	var sc := _scale_of(spec[8], rows[rec])
	for d: Array in spec[2]:
		var split: String = d[2]
		if not _in_split(split, rec):
			continue
		var size: float = d[1]
		var cell := _chunk(rows[rec], size)
		var nm := "%s_%d_%d" % [d[0], cell.x, cell.y]
		var node: MultiMeshInstance3D = null
		for h in _hosts:
			if is_instance_valid(h):
				node = h.get_node_or_null(nm) as MultiMeshInstance3D
				if node != null:
					break
		if node == null:
			continue
		# Chunks are filled in record order, so the index is how many earlier records share the chunk
		var at := 0
		for i in range(rec):
			if _in_split(split, i) and _chunk(rows[i], size) == cell:
				at += 1
		if at >= node.multimesh.instance_count:
			continue
		var xf := node.multimesh.get_instance_transform(at)
		if xf.is_equal_approx(Transform3D.IDENTITY):       # the headless renderer keeps no instance data
			xf = Transform3D(t.xf.basis.scaled(Vector3.ONE * sc), t.xf.origin - node.position)
		t.draws.append([node.multimesh, at, xf])
	return t.draws


func _chunk(r: Array, size: float) -> Vector2i:
	return Vector2i(floori(float(r[0]) / size), floori(float(r[2]) / size))


## MultiMeshWorldBuilder deals broadleaf trees out to three species by record number.
func _in_split(split: String, i: int) -> bool:
	match split:
		"maple":
			return i % 10 < 5
		"oak":
			return i % 10 >= 5 and i % 10 < 8
		"cherry":
			return i % 10 >= 8
	return true


func _props_near(p: Vector3, r: float) -> Array[int]:
	var out: Array[int] = []
	for cx in range(floori((p.x - r) / GRID), floori((p.x + r) / GRID) + 1):
		for cz in range(floori((p.z - r) / GRID), floori((p.z + r) / GRID) + 1):
			for id: int in _grid.get(Vector2i(cx, cz), []):
				var q := _p_pos[id]
				if (q.x - p.x) * (q.x - p.x) + (q.z - p.z) * (q.z - p.z) <= r * r:
					out.append(id)
	return out


func _standalone_near(p: Vector3, r: float) -> Array[Target]:
	var out: Array[Target] = []
	for t in _staged:
		if not t.smashed and t.xf.origin.distance_to(p) <= r:
			out.append(t)
	for parent in _car_parents:
		if not is_instance_valid(parent):
			continue
		for n in parent.get_children():
			var n3 := n as Node3D
			if n3 == null or n3.scene_file_path.is_empty():
				continue
			var at := n3.global_position
			if absf(at.x - p.x) > r or absf(at.z - p.z) > r:
				continue
			var t := _node_target(n3)
			if t != null and not t.smashed:
				out.append(t)
	return out


func _node_target(n: Node3D) -> Target:
	var key := "n%d" % n.get_instance_id()
	if _targets.has(key):
		return _targets[key]
	var spec: Array = STANDALONE.get(n.scene_file_path.get_file().get_basename(), [])
	if spec.is_empty():
		return null
	var t := Target.new()
	t.key = key
	t.node = n
	t.rest = n.transform
	t.kind = spec[0]
	t.label = spec[1]
	t.mat = spec[2]
	t.half = spec[3]
	t.flam = spec[4]
	t.color = spec[5]
	t.xf = n.global_transform.orthonormalized()
	for body in _solid_bodies:
		if not is_instance_valid(body):
			continue
		for c in body.get_children():
			var cs := c as CollisionShape3D
			if cs != null and Vector2(cs.global_position.x - t.xf.origin.x, cs.global_position.z - t.xf.origin.z).length() < 0.6 \
					and absf(cs.global_position.y - t.xf.origin.y) < 3.0:
				t.shapes.append(cs)
	_targets[key] = t
	return t


func _furniture_near(p: Vector3, r: float) -> Array[Target]:
	var out: Array[Target] = []
	if not is_instance_valid(_interiors):
		return out
	for ii in range(_interiors.interiors.size()):
		var it := _interiors.interiors[ii]
		if Vector2(it.center.x - p.x, it.center.z - p.z).length() > it.radius + r + 4.0 or not it.aabb.grow(r).has_point(p):
			continue
		for fi in range(it.footprints.size()):
			var f := it.footprints[fi]
			var part: String = f["part"]
			if not DetailedBuildingInteriors.PARTS.has(part) or part in NOT_FURNITURE:
				continue
			var rect: Rect2 = f["rect"]
			var mid := rect.get_center()
			var at := it.frame * Vector3(mid.x, float(f["y"]), mid.y)
			if absf(at.y - p.y) > 3.0 or Vector2(at.x - p.x, at.z - p.z).length() > r:
				continue
			var key := "f%d_%d" % [ii, fi]
			if not _targets.has(key):
				var spec: Array = FURNITURE.get(part, FURNITURE_DEFAULT)
				var t := Target.new()
				t.key = key
				t.kind = "furniture"
				t.label = spec[0] if FURNITURE.has(part) else part.to_upper().replace("_", " ")
				t.mat = spec[1]
				t.half = Vector3(rect.size.x * 0.5, spec[2], rect.size.y * 0.5)
				t.flam = spec[4]
				t.color = Color(0.50, 0.36, 0.24) if t.mat == "wood" else Color(0.50, 0.48, 0.46)
				t.xf = Transform3D(it.frame.basis.orthonormalized(), at + Vector3.UP * float(spec[3]))
				t.interior = it
				t.piece = f
				_targets[key] = t
			if not (_targets[key] as Target).smashed:
				out.append(_targets[key])
	return out


func _things_near(p: Vector3, r: float) -> Array[Target]:
	var out := _standalone_near(p, r)
	for id in _props_near(p, r):
		var t := _prop_target(id)
		if not t.smashed:
			out.append(t)
	return out


## Distance along the swing to a target's box, INF when it misses.
func _swing_hits(t: Target, from: Vector3, dir: Vector3, length: float, slack: float) -> float:
	var inv := t.xf.affine_inverse()
	var o := inv * from - Vector3(0.0, t.half.y * 0.5, 0.0)
	var d := inv.basis * dir
	var h := Vector3(t.half.x, t.half.y * 0.5, t.half.z) + Vector3.ONE * slack
	var near := 0.0
	var far := length
	for k in range(3):
		if absf(d[k]) < 1e-5:
			if absf(o[k]) > h[k]:
				return INF
			continue
		var a := (-h[k] - o[k]) / d[k]
		var b := (h[k] - o[k]) / d[k]
		near = maxf(near, minf(a, b))
		far = minf(far, maxf(a, b))
	return near if near <= far else INF


# ============================================================================== tools

## hit_pos and hit_dir as emitted by PlayerController.tool_impact. Returns {"hit", "category", "kind", "label", "hp",
## "smashed", "position", "material", "tool", "damage", "debris_spawned"}; building hits also carry every field of
## DestructibleStructureManager.apply_tool_hit(). category: "prop", "building", "surface" or "".
func apply_world_tool_hit(hit_pos: Vector3, hit_dir: Vector3, tool_id: String) -> Dictionary:
	var miss := {"hit": false, "category": "", "kind": "", "label": "", "hp": 0.0, "smashed": false, "position": hit_pos,
		"material": "", "tool": tool_id, "damage": 0.0, "debris_spawned": 0}
	if hit_dir.length_squared() < 1e-6:
		return miss
	_find_links()
	var dir := hit_dir.normalized()
	# The swing runs from the firefighter to a little past the tool. Without a player next to it, back up a step
	var back := 0.6
	if is_instance_valid(_player) and _player.global_position.distance_to(hit_pos) < 4.5:
		back = clampf((hit_pos - (_player.global_position + Vector3.UP * 1.2)).dot(dir), 0.3, 2.9)
	var from := hit_pos - dir * back
	var length := back + 0.75

	var ray: Dictionary = {}
	if is_inside_tree():
		ray = get_world_3d().direct_space_state.intersect_ray(PhysicsRayQueryParameters3D.create(from, from + dir * length, SOLID_MASK))
	var ray_d := INF if ray.is_empty() else from.distance_to(ray["position"])
	if not ray.is_empty() and _is_person(ray):
		return miss

	# A hook going up is after the ceiling, whatever stands on the floor
	if dir.y > 0.25 and tool_id in DestructibleStructureManager.HOOK_TOOLS:
		var up := _hit_building(hit_pos, dir, tool_id, 3.35)
		if not up.is_empty():
			return up

	var best: Target = null
	var best_d := INF
	var mid := from + dir * length * 0.5
	for t in _things_near(mid, length * 0.5 + 3.2) + _furniture_near(mid, length * 0.5 + 1.6):
		var d := _swing_hits(t, from, dir, length, 0.16)
		if d < best_d:
			best_d = d
			best = t
	var wall_first := not ray.is_empty() and ((ray["collider"] as CollisionObject3D).collision_layer & LAYER_WALL) != 0 and ray_d <= best_d + 0.05
	if best != null and not wall_first and best_d <= ray_d + 0.5:
		return _hit_target(best, from + dir * best_d, dir, tool_id)

	var wall := _hit_building(hit_pos - dir * minf(back, 0.35), dir, tool_id, 1.0)
	if not wall.is_empty():
		return wall
	if ray.is_empty():
		return miss
	return _hit_surface(ray, dir, tool_id, miss)


func _is_person(ray: Dictionary) -> bool:
	var body := ray["collider"] as CollisionObject3D
	if body == null:
		return false
	var up: Node = body
	while up != null:
		if up is LivingCityNPCManager or up is PlayerController:
			return true
		up = up.get_parent()
	if String(body.name).begins_with("Hero_SolidProps"):
		# Station crew and pedestrians share one body with the bench and the bus shelter; only they are tall cylinders
		var cs := body.shape_owner_get_owner(body.shape_find_owner(int(ray["shape"]))) as CollisionShape3D
		return cs != null and cs.shape is CylinderShape3D and (cs.shape as CylinderShape3D).height > 1.5
	return false


func _hit_building(from: Vector3, dir: Vector3, tool_id: String, reach: float) -> Dictionary:
	if not is_instance_valid(destructible_mgr):
		return {}
	var res := destructible_mgr.apply_tool_hit(from, dir, tool_id, reach)
	if not bool(res["hit"]):
		return {}
	var kind: String = res["kind"]
	var at: Vector3 = res["position"]
	var opened: bool = res["opened"]
	var mat := "stone" if kind in ["wall", "ceiling"] else ("glass" if kind == "window" else "wood")
	var left := clampf(float(res["integrity"]) * 100.0, 0.0, 100.0)
	var done: Dictionary = {"ceiling": "CEILING PULLED!", "wall": "WALL BREACHED!", "door": "DOOR FORCED!", "window": "WINDOW SMASHED!", "stud": "STUD SNAPPED!"}
	last_label = str(done.get(kind, "SMASHED!")) if opened else "DAMAGED %s (%d%%)" % [kind.to_upper(), roundi(left)]
	_burst("chips", at, -dir, Color(0.86, 0.84, 0.80) if kind != "door" else CEDAR, 16, 3.0)
	if tool_id in ["halligan", "ny_hook"] and kind in ["door", "stud"]:
		_burst("sparks", at, -dir, Color.WHITE, 14, 4.0)
	_play("thwack" if mat == "wood" else "thud", at, -3.0, _rng.randf_range(0.9, 1.1))
	if not opened and kind != "window":
		_stamp(at, -dir, 0.55, null)
	res.merge({"category": "building", "label": last_label, "hp": left, "smashed": opened, "material": mat, "debris_spawned": 0})
	return res


## A solid thing that does not break: road, station, another vehicle. It still answers the blow.
func _hit_surface(ray: Dictionary, dir: Vector3, tool_id: String, res: Dictionary) -> Dictionary:
	var at: Vector3 = ray["position"]
	var n: Vector3 = ray["normal"]
	if n.length_squared() < 0.5:
		n = -dir
	var layer: int = (ray["collider"] as CollisionObject3D).collision_layer
	var metal := (layer & LAYER_VEHICLE) != 0
	_burst("chips", at, n, Color(0.45, 0.43, 0.40), 10, 2.4)
	if metal or tool_id != "pike_pole":
		_burst("sparks", at, n, Color.WHITE, 12, 4.0)
	_play("clang" if metal else "thud", at, -4.0, _rng.randf_range(0.9, 1.15))
	_stamp(at, n, 0.35, null)
	last_label = ""
	res.merge({"hit": true, "category": "surface", "kind": "vehicle" if metal else "surface", "hp": 100.0, "position": at,
		"material": "metal" if metal else "stone"}, true)
	return res


func _hit_target(t: Target, at: Vector3, dir: Vector3, tool_id: String) -> Dictionary:
	var damage: float = (TOOL_DAMAGE.get(tool_id, {}) as Dictionary).get(t.mat, MIN_DAMAGE)
	t.hp = maxf(0.0, t.hp - damage)
	_impact(t.mat, t.color, at, dir)
	var spawned := 0
	if t.hp <= 0.0:
		last_label = "SMASHED %s!" % t.label
		spawned = _smash(t, dir, true)
	else:
		last_label = "DAMAGED %s (%d%%)" % [t.kind.to_upper(), roundi(t.hp)]
		t.shake = 1.0
		if not t in _shaking:
			_shaking.append(t)
		if t.mat != "foliage":
			_stamp(at, -dir, 0.45, t)
		if t.kind == "car" and not t.glass_gone:
			_break_car_glass(t, at, dir)
			spawned = 3
	return {"hit": true, "category": "prop", "kind": t.kind, "label": last_label, "hp": t.hp, "smashed": t.smashed, "position": at,
		"material": t.mat, "tool": tool_id, "damage": damage, "debris_spawned": spawned}


func _smash(t: Target, dir: Vector3, by_hand: bool) -> int:
	if t.smashed:
		return 0
	t.smashed = true
	t.hp = 0.0
	_remove(t)
	var at := t.xf.origin
	var count := clampi(6 + int((t.half.x + t.half.z) * 2.0 + t.half.y * 0.7), 6, 12) if by_hand else 6
	var tint := t.color if by_hand else Color(0.05, 0.045, 0.04)
	var tall := minf(t.half.y, 2.6)
	for i in range(count):
		var mat := t.mat
		if mat == "vehicle":
			mat = ["metal", "glass", "plastic"][i % 3]
		elif mat == "foliage" and i % 3 == 0:
			mat = "stick"
		elif t.kind == "shelter" and i % 2 == 0:
			mat = "metal"
		var c := tint if mat != "glass" else Color(0.72, 0.84, 0.86)
		var local := Vector3(_rng.randf_range(-0.8, 0.8) * t.half.x, _rng.randf_range(0.2, 0.95) * tall, _rng.randf_range(-0.8, 0.8) * t.half.z)
		_throw(mat, c, t.xf * local, dir * _rng.randf_range(0.6, 3.2) + Vector3(_rng.randf_range(-1.3, 1.3), _rng.randf_range(0.8, 3.2), _rng.randf_range(-1.3, 1.3)))
	_burst("dust", t.centre(), Vector3.UP, Color(0.62, 0.58, 0.52, 0.5) if by_hand else Color(0.12, 0.11, 0.10, 0.6), 18, 1.0)
	if t.kind == "hydrant":
		for i in range(14):
			_steam_puff(at + Vector3.UP * (0.5 + 0.28 * i), Vector3(_rng.randf_range(-0.8, 0.8), 5.0, _rng.randf_range(-0.8, 0.8)), 1.8, 0.25, 1.1)
		_play("hiss", at, 2.0, 0.8)
	if by_hand:
		_play({"metal": "clang", "vehicle": "clang", "glass": "glass", "foliage": "rustle", "stone": "thud"}.get(t.mat, "crunch"), at, 3.0, _rng.randf_range(0.72, 0.85))
	prop_smashed.emit(at, t.kind)
	return count


## Takes a prop out of the world: what is drawn, what is solid, and what hangs on it.
func _remove(t: Target) -> void:
	_shaking.erase(t)
	for d in t.decals:
		if is_instance_valid(d) and d.get_meta("owner_key", "") == t.key:
			d.visible = false
	t.decals.clear()
	for e: Array in _draws_of(t):
		# Zero size where it stood, so the chunk keeps its bounds
		(e[0] as MultiMesh).set_instance_transform(int(e[1]), Transform3D(Basis.from_scale(Vector3.ZERO), (e[2] as Transform3D).origin))
	if t.kind in ["tree", "streetlight", "hydrant"] and t.prop_id >= 0:
		_take_streamed_collider(t)
	if t.kind == "streetlight" and is_instance_valid(weather_ctrl):
		if _lamps_before.is_empty():
			_lamps_before = weather_ctrl.pbot_light_positions
		weather_ctrl.pbot_light_positions = weather_ctrl.pbot_light_positions.filter(func(l: Array) -> bool:
			return absf(float(l[0]) - t.xf.origin.x) + absf(float(l[2]) - t.xf.origin.z) > 0.1)
	if is_instance_valid(t.node):
		t.node.transform = t.rest
		t.node.visible = false
	for cs in t.shapes:
		if is_instance_valid(cs):
			cs.set_deferred("disabled", true)
	if t.interior != null:
		_remove_furniture(t)
	var f: Fire = _burning.get(t.key)
	if f != null:                                         # the pieces go on burning for a while
		_burning.erase(t.key)
		f.target = null
		f.fuel = minf(f.fuel, 14.0)


func _take_streamed_collider(t: Target) -> void:
	if not is_instance_valid(_streamer):
		return
	var p := t.xf.origin
	var cell := Vector2i(floori(p.x / CollisionStreamer.CELL_SIZE), floori(p.z / CollisionStreamer.CELL_SIZE))
	for table: Dictionary in [_streamer._cell_trunks, _streamer._cell_poles, _streamer._cell_hydrants]:
		var kept: Array = []
		for r: Array in table.get(cell, []):
			if absf(float(r[0]) - p.x) + absf(float(r[2]) - p.z) < 0.08:
				t.streamed.append([table, cell, r])
			else:
				kept.append(r)
		if table.has(cell):
			table[cell] = kept
	var loaded: Node = _streamer._loaded_cells.get(cell)
	if not is_instance_valid(loaded):
		return
	for body in loaded.get_children():
		if body is StaticBody3D and (body as StaticBody3D).collision_layer == 16:
			for c in body.get_children():
				var cs := c as CollisionShape3D
				if cs != null and absf(cs.position.x - p.x) + absf(cs.position.z - p.z) < 0.08:
					cs.set_deferred("disabled", true)


func _remove_furniture(t: Target) -> void:
	var it := t.interior as DetailedBuildingInteriors.Interior
	var parts: Array = DetailedBuildingInteriors.PARTS[t.piece["part"]]
	for part: String in parts:
		var buf: PackedFloat32Array = it.buffers.get(part, PackedFloat32Array())
		for o in range(0, buf.size(), DetailedBuildingInteriors.FLOATS_PER_INSTANCE):
			var q := Vector3(buf[o + 3], buf[o + 7], buf[o + 11])
			if Vector2(q.x - t.xf.origin.x, q.z - t.xf.origin.z).length() < 0.12 and absf(q.y - t.xf.origin.y) < 2.0 and buf[o + 5] != 0.0:
				t.saved.append([part, o, buf.slice(o, o + 16)])
				for k: int in [0, 1, 2, 4, 5, 6, 8, 9, 10]:
					buf[o + k] = 0.0
				break
		it.buffers[part] = buf
	if is_instance_valid(_interiors):
		_interiors._upload()


# ============================================================================== cars

func _car_surfaces(t: Target) -> Array:
	var out: Array = []
	var todo: Array[Node] = [t.node]
	while not todo.is_empty():
		var n: Node = todo.pop_back()
		todo.append_array(n.get_children())
		var mi := n as MeshInstance3D
		if mi != null and mi.mesh != null:
			for s in range(mi.mesh.get_surface_count()):
				var m := mi.get_active_material(s)
				var base := mi.mesh.surface_get_material(s)
				var nm := "" if base == null else base.resource_name.to_lower()
				out.append([mi, s, m, "glass" in nm or "window" in nm, nm])
	return out


func _break_car_glass(t: Target, at: Vector3, dir: Vector3) -> void:
	t.glass_gone = true
	if is_instance_valid(t.node):
		for e: Array in _car_surfaces(t):
			if e[3]:
				_override(t, e[0], e[1], _clear_glass)
	for i in range(3):
		_throw("glass", Color(0.72, 0.84, 0.86), at + Vector3.UP * 0.4, -dir * _rng.randf_range(0.5, 1.6) + Vector3(_rng.randf_range(-1, 1), 1.2, _rng.randf_range(-1, 1)))
	_play("glass", at, 1.0, _rng.randf_range(0.95, 1.1))


func _override(t: Target, mi: MeshInstance3D, surface: int, mat: Material) -> void:
	t.overrides.append([mi, surface, mi.get_surface_override_material(surface)])
	mi.set_surface_override_material(surface, mat)


## Swaps the paint for a shader that blackens the hood first and the rest of the body as the fire takes it.
func _char_car(t: Target) -> void:
	if not t.char_mats.is_empty() or not is_instance_valid(t.node):
		return
	for e: Array in _car_surfaces(t):
		if e[3]:
			continue
		var m := ShaderMaterial.new()
		m.shader = _char_shader
		var sm := e[2] as BaseMaterial3D
		m.set_shader_parameter("paint", sm.albedo_color if sm != null else Color(0.3, 0.3, 0.3))
		m.set_shader_parameter("metal", sm.metallic if sm != null else 0.3)
		m.set_shader_parameter("half_len", t.half.z)
		m.set_shader_parameter("noise_vol", _flame_mat.get_shader_parameter("noise_vol"))
		_override(t, e[0], e[1], m)
		t.char_mats.append(m)


## Stages a fully involved vehicle fire for a dispatch: takes the parked car nearest to world_pos, or brings one.
func spawn_car_fire(world_pos: Vector3, address: String = "") -> Dictionary:
	_find_links()
	var car: Target = null
	var best := 3.5
	for t in _standalone_near(world_pos, 3.5):
		var d := Vector2(t.xf.origin.x - world_pos.x, t.xf.origin.z - world_pos.z).length()
		if t.kind == "car" and d < best:
			best = d
			car = t
	var staged := car == null
	if staged:
		car = _stage_car(world_pos)
	var where := address
	if where.is_empty() and world_data != null:
		where = world_data.find_nearest_street(world_pos.x, world_pos.z)
	if not car.glass_gone:
		_break_car_glass(car, car.centre(), Vector3.UP)
	var f: Fire = _burning.get(car.key)
	var is_new := f == null
	if is_new:
		f = _start_fire(car, "car", car.xf.origin, true)
	f.label = "CAR FIRE"
	f.intensity = maxf(f.intensity, 0.85)
	f.age = maxf(f.age, 30.0)
	f.fuel = float(FIRE["car"][1])
	f.next_pop = f.age + _rng.randf_range(1.5, 3.0)
	_char_car(car)
	_update_char(f)
	if is_new:
		world_fire_started.emit(f.pos, "car")
	_visual_t = 1.0
	return {"ok": true, "kind": "car", "address": where, "pos": f.pos, "fire_id": f.id, "staged_vehicle": staged,
		"active_fires": _fires.size()}


func _stage_car(world_pos: Vector3) -> Target:
	while _staged.size() >= MAX_STAGED_CARS:
		_drop_staged(_staged[0])
	var model: String = ["v10_veh_subaru_outback", "v10_veh_toyota_prius"][_next_fire % 2]
	var spec: Array = STANDALONE[model]
	var half: Vector3 = spec[3]
	var at := world_pos
	if world_data != null:
		at.y = world_data.sample_height(at.x, at.z) + 0.06
	var xf := Transform3D(Basis(Vector3.UP, _street_yaw(at)), at)
	var t := Target.new()
	t.key = "s%d" % _next_fire
	t.kind = "car"
	t.label = "BURNT CAR"
	t.mat = "vehicle"
	t.half = half
	t.flam = spec[4]
	t.color = spec[5]
	t.xf = xf
	var path := "res://assets_v4/%s.glb" % model
	var sc := load(path) as PackedScene if ResourceLoader.exists(path) else null
	t.node = sc.instantiate() as Node3D if sc != null else Node3D.new()
	t.node.name = "BurningCar_%d" % _next_fire
	t.node.transform = xf
	add_child(t.node)
	t.rest = t.node.transform
	var body := StaticBody3D.new()
	body.name = "Solid"
	body.collision_layer = LAYER_VEHICLE
	body.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(half.x * 2.0 - 0.14, half.y * 0.94, half.z * 2.0 - 0.06)
	cs.shape = bx
	cs.position.y = bx.size.y * 0.5 + 0.02
	body.add_child(cs)
	t.node.add_child(body)
	t.shapes.append(cs)
	_staged.append(t)
	return t


func _drop_staged(t: Target) -> void:
	_staged.erase(t)
	_shaking.erase(t)
	var f: Fire = _burning.get(t.key)
	if f != null:
		_end_fire(f, false)
	if is_instance_valid(t.node):
		t.node.queue_free()


## Heading of the nearest street, so a staged car sits along the kerb.
func _street_yaw(p: Vector3) -> float:
	var best := INF
	var yaw := 0.0
	if world_data == null:
		return yaw
	var q := Vector2(p.x, p.z)
	for lane: Dictionary in world_data.traffic_lanes:
		var pts: Array = lane.get("pts", [])
		for i in range(pts.size() - 1):
			var a := Vector2(float(pts[i][0]), float(pts[i][1]))
			var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
			var d := Geometry2D.get_closest_point_to_segment(q, a, b).distance_squared_to(q)
			if d < best:
				best = d
				yaw = atan2(-(b.x - a.x), -(b.y - a.y))     # nose is -Z
	return yaw


func _update_char(f: Fire) -> void:
	if f.target == null or f.target.char_mats.is_empty():
		return
	var burnt := clampf(f.age / 45.0, 0.0, 1.0)
	for m in f.target.char_mats:
		m.set_shader_parameter("burnt", maxf(burnt, float(m.get_shader_parameter("burnt")) if m.get_shader_parameter("burnt") != null else 0.0))
		m.set_shader_parameter("ember", f.intensity)


# ============================================================================== ignition

## kind "auto" lights whatever is there: the building around the point, else the nearest flammable prop or car, else
## a building wall within 2 m, else a small debris fire. Naming a kind looks for that within 4 m first.
## Returns {"ok", "kind", "pos", "label", "fire_id", "handed_off", "already_burning", "active_fires", "reason"}.
func ignite_world_object(world_pos: Vector3, kind: String = "auto") -> Dictionary:
	_find_links()
	var want: String = "auto" if kind in ["auto", ""] else str(FIRE_KIND.get(kind.to_lower(), "debris"))
	var building := INF
	if is_instance_valid(destructible_mgr) and want in ["auto", "building"]:
		building = float(destructible_mgr.nearest_building(world_pos)["distance_m"])
	if want == "building" or (want == "auto" and building <= 0.05):
		return _ignite_building(world_pos, building)

	var best: Target = null
	var best_d := 2.6 if want == "auto" else 4.0
	for t in _things_near(world_pos, best_d + 2.6):
		if t.flam <= 0.0 or (want != "auto" and str(FIRE_KIND.get(t.kind, "debris")) != want):
			continue
		var d := _gap(t, world_pos)
		if d < best_d:
			best_d = d
			best = t
	if best == null and want == "auto" and building <= 2.0:
		return _ignite_building(world_pos, building)

	if best != null and _burning.has(best.key):
		var old: Fire = _burning[best.key]
		old.intensity = minf(1.0, old.intensity + 0.15)
		return _ignited(old, true)
	if best == null:
		for f in _fires:
			if f.target == null and f.pos.distance_to(world_pos) < 1.2:
				f.intensity = minf(1.0, f.intensity + 0.15)
				return _ignited(f, true)
	var fire := _start_fire(best, str(FIRE_KIND.get(best.kind, "debris")) if best != null else ("debris" if want == "auto" else want), world_pos, true)
	world_fire_started.emit(fire.pos, fire.kind)
	return _ignited(fire, false)


func _ignited(f: Fire, already: bool) -> Dictionary:
	return {"ok": true, "kind": f.kind, "pos": f.pos, "label": f.label, "fire_id": f.id, "handed_off": false,
		"already_burning": already, "active_fires": _fires.size(), "reason": ""}


func _ignite_building(world_pos: Vector3, dist: float) -> Dictionary:
	var out := {"ok": false, "kind": "building", "pos": world_pos, "label": "STRUCTURE FIRE", "fire_id": 0, "handed_off": false,
		"already_burning": false, "active_fires": _fires.size(), "reason": ""}
	if not is_instance_valid(fire_engine):
		out["reason"] = "no fire engine"
		return out
	if dist > 28.0:
		out["reason"] = "no building nearby"
		return out
	if bool(fire_engine.get_fire_status()["active"]) and fire_engine.get_fire_center().distance_to(world_pos) < 14.0:
		out.merge({"ok": true, "handed_off": true, "already_burning": true}, true)      # igniting again would restart it
		return out
	fire_engine.ignite_structure_at(world_pos, "", true)
	world_fire_started.emit(world_pos, "building")
	out.merge({"ok": true, "handed_off": true}, true)
	return out


## Horizontal gap between a point and a target's footprint.
func _gap(t: Target, p: Vector3) -> float:
	var l := t.xf.affine_inverse() * p
	return Vector2(maxf(absf(l.x) - t.half.x, 0.0), maxf(absf(l.z) - t.half.z, 0.0)).length()


func _start_fire(t: Target, kind: String, at: Vector3, forced: bool) -> Fire:
	if _fires.size() >= MAX_FIRES:
		if not forced:
			return null
		var weakest := _fires[0]
		for f in _fires:
			if f.intensity < weakest.intensity:
				weakest = f
		_end_fire(weakest, false)
	var f := Fire.new()
	f.id = _next_fire
	_next_fire += 1
	f.kind = kind
	f.prof = FIRE[kind]
	f.fuel = f.prof[1]
	f.intensity = 0.16
	f.seed_f = _rng.randf() * 40.0
	f.target = t
	if t != null:
		f.label = "BURNING %s" % t.label
		f.pos = t.xf.origin
		f.xf = t.xf
		f.half = t.half
		_burning[t.key] = f
	else:
		f.label = "%s FIRE" % kind.to_upper()
		f.pos = at
		if world_data != null and absf(world_data.sample_height(at.x, at.z) - at.y) < 1.5:
			f.pos.y = world_data.sample_height(at.x, at.z)
		f.xf = Transform3D(Basis.IDENTITY, f.pos)
		if kind == "car":
			f.half = Vector3(0.9, 1.4, 2.2)
	if kind == "car":
		f.next_pop = _rng.randf_range(14.0, 22.0)
	if is_instance_valid(destructible_mgr):
		f.building_dist = float(destructible_mgr.nearest_building(f.pos)["distance_m"])
	_fires.append(f)
	_visual_t = 1.0
	_light_t = 9.0
	_env_t = 9.0
	return f


## `report`: it went out, as against being cleared away.
func _end_fire(f: Fire, report: bool) -> void:
	_fires.erase(f)
	if f.target != null:
		_burning.erase(f.target.key)
		f.target.heat = -2.0                              # soaked or burnt: slow to light again
		f.target.heat_at = _clock
		f.intensity = 0.0
		_update_char(f)
	_visual_t = 1.0
	_light_t = 9.0
	if report:
		world_fire_extinguished.emit(f.pos, f.kind)


func get_active_world_fire_count() -> int:
	return _fires.size()


## For HUD and dispatch: [{"id", "kind", "label", "pos", "intensity"}].
func get_world_fires() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for f in _fires:
		out.append({"id": f.id, "kind": f.kind, "label": f.label, "pos": f.pos, "intensity": f.intensity})
	return out


# ============================================================================== fire behaviour

## Runs by itself every frame; also callable to fast-forward a scenario.
func step_fires(delta: float) -> void:
	for f: Fire in _fires.duplicate():
		f.age += delta
		f.wet = maxf(0.0, f.wet - delta)
		f.fuel -= delta * (0.35 + 0.65 * f.intensity)
		if f.fuel <= 0.0:
			f.intensity -= delta * 0.12
			if f.intensity <= 0.03:
				_burn_out(f)
				continue
		elif f.wet <= 0.0:
			f.intensity = minf(1.0, f.intensity + delta * float(f.prof[0]) * (1.0 - 0.55 * _rain))
		if f.kind == "car":
			if f.target != null and f.intensity > 0.45 and f.target.char_mats.is_empty():
				if not f.target.glass_gone:
					_break_car_glass(f.target, f.target.centre(), Vector3.UP)
				_char_car(f.target)
			if f.age >= f.next_pop and f.pops < 4:
				_pop_tire(f)
	_spread_t += delta
	while _spread_t >= SPREAD_TICK:
		_spread_t -= SPREAD_TICK
		_spread()


func _burn_out(f: Fire) -> void:
	var t := f.target
	_end_fire(f, true)
	# Cars stay as burnt shells and tree trunks stand; anything lighter is ash
	if t != null and not t.kind in ["car", "tree", "pole"]:
		_smash(t, Vector3.UP * 0.2, false)
	elif t != null:
		t.flam = 0.0


func _pop_tire(f: Fire) -> void:
	var side := Vector3(f.half.x if f.pops % 2 == 0 else -f.half.x, 0.3, (-0.6 if f.pops < 2 else 0.6) * f.half.z)
	var at := f.xf * side
	_play("pop", at, 6.0, _rng.randf_range(0.85, 1.05))
	_play("hiss", at, 0.0, _rng.randf_range(0.9, 1.1))
	_burst("sparks", at, f.xf.basis.x * signf(side.x), Color.WHITE, 22, 5.0)
	_steam_puff(at, f.xf.basis.x * signf(side.x) * 1.5, 1.2, 0.2, 0.8)
	f.pops += 1
	f.next_pop = f.age + _rng.randf_range(4.0, 11.0)


func _spread() -> void:
	_read_weather()
	var wind_dir := _wind.normalized()
	var gust := minf(_wind.length() / 6.0, 1.2)
	var damp := 1.0 - 0.6 * _rain
	for f: Fire in _fires.duplicate():
		if f.intensity <= SPREAD_MIN:
			continue
		var power := SPREAD_TICK * SPREAD_RATE * f.intensity * float(f.prof[4]) * damp
		for t in _things_near(f.pos, SPREAD_RADIUS + 1.0):
			if t.flam <= 0.0 or t == f.target or _burning.has(t.key):
				continue
			var gap := _gap(t, f.pos)
			if gap >= SPREAD_RADIUS:
				continue
			if _clock - t.heat_at > 12.0:
				t.heat = minf(t.heat, 0.0)                # it has cooled off since
			var to := t.xf.origin - f.pos
			to.y = 0.0
			var along := wind_dir.dot(to.normalized()) * gust
			t.heat += power * t.flam * pow(1.0 - gap / SPREAD_RADIUS, 1.5) * clampf(1.0 + along * 0.85, 0.2, 2.2)
			t.heat_at = _clock
			if t.heat >= 1.0:
				var nf := _start_fire(t, str(FIRE_KIND.get(t.kind, "debris")), t.xf.origin, false)
				if nf == null:
					t.heat = 0.9                          # every slot is burning: it is next
				else:
					world_fire_started.emit(nf.pos, nf.kind)
		if f.building_dist < SPREAD_RADIUS and not f.building_done and is_instance_valid(fire_engine):
			f.building_heat += power * 0.42 * pow(1.0 - f.building_dist / SPREAD_RADIUS, 1.5)
			if f.building_heat >= 1.0:
				f.building_done = true
				# One structure fire at a time: never restart the one the crew is already working on
				if not bool(fire_engine.get_fire_status()["active"]):
					_ignite_building(f.pos, f.building_dist)


func _read_weather() -> void:
	if not is_instance_valid(weather_ctrl):
		return
	var b := weather_ctrl._get_wind_blow_xz()
	_wind = Vector3(b.x, 0.0, b.y) * weather_ctrl.wind_speed_mph * 0.44704
	_rain = clampf(weather_ctrl.rain_intensity, 0.0, 1.0)


# ============================================================================== water

## The same stream FirePropagationEngine draws, tested against every outdoor fire. Returns {"hit", "cooled",
## "extinguished", "remaining", "knockdown_scale", "steam_pos"}.
func cool_world_fires(origin: Vector3, dir: Vector3, dt: float, nozzle_psi: float = 125.0) -> Dictionary:
	var out := {"hit": false, "cooled": 0, "extinguished": 0, "remaining": _fires.size(), "knockdown_scale": 0.0, "steam_pos": origin}
	if _fires.is_empty() or dt <= 0.0 or nozzle_psi < 8.0 or dir.length_squared() < 1e-6:
		return out
	var power := sqrt(minf(nozzle_psi, 250.0) / 100.0)
	out["knockdown_scale"] = power
	var ballistics: Vector2 = FirePropagationEngine.stream_ballistics(nozzle_psi)
	var launch_spd := ballistics.x
	var reach := ballistics.y
	if not _fires.any(func(f: Fire) -> bool: return f.pos.distance_to(origin) < reach + 4.0):
		return out
	var path := _stream_path(origin, dir.normalized() * launch_spd, reach)
	for f: Fire in _fires.duplicate():
		var centre := f.pos + Vector3.UP * minf(f.half.y * 0.45, 2.2)
		var gap := INF
		var at := centre
		for i in range(path.size() - 1):
			var q := Geometry3D.get_closest_point_to_segment(centre, path[i], path[i + 1])
			var d := q.distance_to(centre)
			if d < gap:
				gap = d
				at = q
		var cover := clampf(1.0 - (gap - f.reach() * 0.75) / 1.1, 0.0, 1.0)
		if cover <= 0.0:
			continue
		f.wet = 0.6
		f.intensity -= dt * 0.62 * power * cover / float(f.prof[5])
		out["hit"] = true
		out["cooled"] += 1
		out["steam_pos"] = at
		f.steam_debt += dt * 16.0 * cover
		while f.steam_debt >= 1.0:
			f.steam_debt -= 1.0
			_steam_puff(at + Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(0.0, 0.5), _rng.randf_range(-0.5, 0.5)),
				Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(1.2, 2.4), _rng.randf_range(-0.5, 0.5)), _rng.randf_range(1.4, 2.4), 0.3, 1.5)
		if f.intensity <= 0.03:
			out["extinguished"] += 1
			_play("hiss", f.pos + Vector3.UP * 0.5, 3.0, 1.0)
			for i in range(8):
				_steam_puff(f.xf * Vector3(_rng.randf_range(-1, 1) * f.half.x, minf(f.half.y, 1.6) * 0.6, _rng.randf_range(-1, 1) * f.half.z),
					Vector3(0.0, _rng.randf_range(0.8, 1.8), 0.0), 3.2, 0.4, 2.0)
			_end_fire(f, true)
	out["remaining"] = _fires.size()
	return out


## Ballistic arc, cut short where it meets a building.
func _stream_path(origin: Vector3, vel: Vector3, reach: float) -> PackedVector3Array:
	var path := PackedVector3Array([origin])
	var t_max := minf(reach / maxf(Vector2(vel.x, vel.z).length(), 0.01), (vel.y + sqrt(vel.y * vel.y + 2.0 * 9.8 * 14.0)) / 9.8)
	var space := get_world_3d().direct_space_state if is_inside_tree() else null
	var prev := origin
	for i in range(1, 9):
		var t := t_max * float(i) / 8.0
		var p := origin + vel * t + Vector3.DOWN * 4.9 * t * t
		if space != null:
			var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(prev, p, LAYER_WALL))
			if not hit.is_empty():
				path.append(hit["position"])
				return path
		path.append(p)
		prev = p
	return path


# ============================================================================== reset

## Puts out every fire and puts the street back together. Buildings are DestructibleStructureManager's own business.
func reset_all() -> void:
	for f: Fire in _fires.duplicate():
		_end_fire(f, false)
	while not _staged.is_empty():
		_drop_staged(_staged[0])
	for b in _bodies:
		_park(b)
	_live.clear()
	for d in _decals:
		d.visible = false
	for p in _puffs:
		p["life"] = 0.0
	var rooms_changed := false
	var cells: Dictionary = {}
	for key: String in _targets:
		var t: Target = _targets[key]
		if t.smashed or t.shake > 0.0:
			for e: Array in t.draws:
				if is_instance_valid(e[0]):
					(e[0] as MultiMesh).set_instance_transform(int(e[1]), e[2])
		if is_instance_valid(t.node):
			t.node.transform = t.rest
			t.node.visible = true
			for e: Array in t.overrides:
				if is_instance_valid(e[0]):
					(e[0] as MeshInstance3D).set_surface_override_material(int(e[1]), e[2])
		for cs in t.shapes:
			if is_instance_valid(cs):
				cs.set_deferred("disabled", false)
		for e: Array in t.streamed:
			if not (e[0] as Dictionary).has(e[1]):
				e[0][e[1]] = []
			(e[0][e[1]] as Array).append(e[2])
			cells[e[1]] = true
		for e: Array in t.saved:
			var it := t.interior as DetailedBuildingInteriors.Interior
			var buf: PackedFloat32Array = it.buffers[e[0]]
			var was: PackedFloat32Array = e[2]
			for k in range(16):
				buf[int(e[1]) + k] = was[k]
			it.buffers[e[0]] = buf
			rooms_changed = true
	_targets.clear()
	_burning.clear()
	_shaking.clear()
	if rooms_changed and is_instance_valid(_interiors):
		_interiors._upload()
	if is_instance_valid(_streamer):
		for cell: Vector2i in cells:
			var old: Node = _streamer._loaded_cells.get(cell)
			if is_instance_valid(old):
				old.queue_free()
				_streamer._loaded_cells[cell] = _streamer._build_cell(cell)
	if not _lamps_before.is_empty() and is_instance_valid(weather_ctrl):
		weather_ctrl.pbot_light_positions = _lamps_before
	_lamps_before = []
	_spread_t = 0.0
	last_label = ""


# ============================================================================== per frame

func _process(delta: float) -> void:
	if _flame_mat == null:
		return
	_clock += delta
	if not _shaking.is_empty():
		_update_shakes(delta)
	if not _live.is_empty():
		_update_debris(delta)
	for i in range(_decals.size()):
		if _decals[i].visible:
			_decal_age[i] += delta
			_decals[i].albedo_mix = clampf((DECAL_LIFE - _decal_age[i]) / 4.0, 0.0, 1.0)
			if _decal_age[i] > DECAL_LIFE:
				_decals[i].visible = false
	if not _fires.is_empty():
		step_fires(delta)
	if _fires.is_empty() and _puffs_live == 0 and not _flames.visible:
		return
	_env_t += delta
	if _env_t >= 0.5:
		_env_t = 0.0
		_update_environment()
		for f in _fires:
			_update_char(f)
	_visual_t += delta
	if _visual_t >= 0.05:
		_visual_t = 0.0
		_update_flames()
	_update_steam(delta)
	_update_lights(delta)
	for m: ShaderMaterial in [_flame_mat, _smoke_mats[0], _smoke_mats[1], _steam_mat]:
		m.set_shader_parameter("clock", _clock)


func _update_shakes(delta: float) -> void:
	for i in range(_shaking.size() - 1, -1, -1):
		var t := _shaking[i]
		t.shake = maxf(0.0, t.shake - delta * 3.2)
		var a := 0.055 * t.shake * t.shake * sin(t.shake * 34.0) * (0.35 if t.kind in ["tree", "pole", "streetlight", "car"] else 1.0)
		var lean := Basis(Vector3.RIGHT, a) * Basis(Vector3.BACK, a * 0.6)
		for e: Array in _draws_of(t):
			var xf: Transform3D = e[2]
			(e[0] as MultiMesh).set_instance_transform(int(e[1]), xf if t.shake <= 0.0 else Transform3D(lean * xf.basis, xf.origin))
		if is_instance_valid(t.node):
			t.node.transform = t.rest if t.shake <= 0.0 else Transform3D(lean * t.rest.basis, t.rest.origin)
		if t.shake <= 0.0:
			_shaking.remove_at(i)


# ============================================================================== debris

func _throw(mat: String, color: Color, at: Vector3, velocity: Vector3) -> void:
	# Ring: the oldest body is always the next to be reused
	var b: RigidBody3D
	if _bodies.size() < MAX_DEBRIS:
		b = _new_body()
		_bodies.append(b)
	else:
		b = _bodies[_body_i]
		_body_i = (_body_i + 1) % MAX_DEBRIS
	var mesh: Mesh = _debris_mesh.get(mat, _debris_mesh["wood"])
	var s := _rng.randf_range(0.7, 1.3)
	var size := mesh.get_aabb().size * s
	var cs := b.get_child(0) as CollisionShape3D
	(cs.shape as BoxShape3D).size = size.max(Vector3.ONE * 0.02)
	cs.disabled = false
	var mi := b.get_child(1) as MeshInstance3D
	mi.mesh = mesh
	mi.scale = Vector3.ONE * s
	mi.material_override = _debris_material(mat, color)
	b.mass = {"stone": 6.0, "metal": 2.5, "foliage": 0.15, "stick": 0.3, "fabric": 0.5, "glass": 0.3, "plastic": 0.6}.get(mat, 1.6)
	b.linear_damp = 2.2 if mat in ["foliage", "fabric"] else 0.15
	b.visible = true
	b.freeze = false
	b.sleeping = false
	b.global_transform = Transform3D(Basis.from_euler(Vector3(_rng.randf_range(-PI, PI), _rng.randf_range(-PI, PI), _rng.randf_range(-PI, PI))), at)
	b.linear_velocity = velocity
	b.angular_velocity = Vector3(_rng.randf_range(-8, 8), _rng.randf_range(-6, 6), _rng.randf_range(-8, 8))
	b.reset_physics_interpolation()
	_live[b] = 0.0


func _new_body() -> RigidBody3D:
	var b := RigidBody3D.new()
	b.name = "WorldDebris_%d" % _bodies.size()
	b.collision_layer = LAYER_DEBRIS
	b.collision_mask = 1 | 2 | 16 | LAYER_DEBRIS
	b.angular_damp = 0.6
	b.set_meta("no_pickup", true)                     # the pool takes it back, so it cannot be carried
	var pm := PhysicsMaterial.new()
	pm.friction = 0.8
	pm.bounce = 0.12
	b.physics_material_override = pm
	var cs := CollisionShape3D.new()
	cs.shape = BoxShape3D.new()
	b.add_child(cs)
	var mi := MeshInstance3D.new()
	mi.layers = RENDER_LAYER
	b.add_child(mi)
	add_child(b)
	return b


func _park(b: RigidBody3D) -> void:
	b.visible = false
	b.freeze = true
	(b.get_child(0) as CollisionShape3D).disabled = true


func _update_debris(delta: float) -> void:
	for b: RigidBody3D in _live.keys():
		var age: float = _live[b] + delta
		_live[b] = age
		if age > DEBRIS_LIFE:
			_park(b)
			_live.erase(b)
		elif age > DEBRIS_LIFE - 0.6:
			(b.get_child(1) as MeshInstance3D).scale = Vector3.ONE * maxf((DEBRIS_LIFE - age) / 0.6, 0.02)


func get_debris_count() -> int:
	return _live.size()


func _debris_material(mat: String, color: Color) -> StandardMaterial3D:
	var key := mat + color.to_html()
	if not _debris_mat.has(key):
		var m := StandardMaterial3D.new()
		m.albedo_color = color
		m.roughness = 0.85
		m.cull_mode = BaseMaterial3D.CULL_DISABLED
		if mat == "metal":
			m.metallic = 0.55
			m.roughness = 0.42
		elif mat == "glass":
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			m.albedo_color.a = 0.45
			m.roughness = 0.06
		elif mat == "stick":
			m.albedo_color = Color(0.30, 0.21, 0.14)
		_debris_mat[key] = m
	return _debris_mat[key]


# ============================================================================== impact effects

func _build_impact_effects() -> void:
	var box := func(size: Vector3) -> BoxMesh:
		var m := BoxMesh.new()
		m.size = size
		return m
	var shard := func(size: Vector3) -> PrismMesh:
		var m := PrismMesh.new()
		m.size = size
		m.left_to_right = 0.3
		return m
	_debris_mesh = {"wood": box.call(Vector3(0.78, 0.025, 0.12)), "stick": box.call(Vector3(0.40, 0.022, 0.022)), "metal": box.call(Vector3(0.36, 0.012, 0.26)),
		"plastic": shard.call(Vector3(0.30, 0.26, 0.016)), "foliage": shard.call(Vector3(0.22, 0.18, 0.04)), "glass": shard.call(Vector3(0.14, 0.12, 0.008)),
		"stone": box.call(Vector3(0.24, 0.16, 0.19)), "fabric": box.call(Vector3(0.50, 0.03, 0.38))}

	var chip := StandardMaterial3D.new()
	chip.vertex_color_use_as_albedo = true
	chip.roughness = 0.9
	chip.cull_mode = BaseMaterial3D.CULL_DISABLED
	var chip_mesh := PrismMesh.new()
	chip_mesh.size = Vector3(0.05, 0.035, 0.008)
	chip_mesh.material = chip
	for i in range(4):
		var pm := _burst_material(-9.0, 42.0)
		pm.angular_velocity_min = -500.0
		pm.angular_velocity_max = 500.0
		pm.particle_flag_rotate_y = true
		_chips.append(_emitter("Chips_%d" % i, pm, chip_mesh, 1.1))

	var g := Gradient.new()
	g.offsets = PackedFloat32Array([0.0, 0.5, 1.0])
	g.colors = PackedColorArray([Color(1, 1, 1, 1), Color(1, 1, 1, 0.5), Color(1, 1, 1, 0)])
	var dot := GradientTexture2D.new()
	dot.gradient = g
	dot.fill = GradientTexture2D.FILL_RADIAL
	dot.fill_from = Vector2(0.5, 0.5)
	dot.fill_to = Vector2(0.5, 0.0)
	dot.width = 32
	dot.height = 32
	for spec: Array in [["Sparks", _sparks, 0.030, 0.7], ["Dust", _dust, 0.75, 1.6]]:
		var m := StandardMaterial3D.new()
		m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.vertex_color_use_as_albedo = true
		m.albedo_texture = dot
		if spec[0] == "Sparks":
			m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			m.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
			m.albedo_color = Color(3.4, 1.7, 0.5)
		var q := QuadMesh.new()
		q.size = Vector2.ONE * float(spec[2])
		q.material = m
		for i in range(3):
			var pm := _burst_material(-7.0 if spec[0] == "Sparks" else -0.2, 50.0 if spec[0] == "Sparks" else 110.0)
			if spec[0] == "Dust":
				pm.damping_min = 0.8
				pm.damping_max = 1.6
				var fade := GradientTexture1D.new()
				fade.gradient = Gradient.new()
				fade.gradient.offsets = PackedFloat32Array([0.0, 0.12, 1.0])
				fade.gradient.colors = PackedColorArray([Color(1, 1, 1, 0), Color(1, 1, 1, 0.8), Color(1, 1, 1, 0)])
				pm.color_ramp = fade
			(spec[1] as Array[GPUParticles3D]).append(_emitter("%s_%d" % [spec[0], i], pm, q, float(spec[3])))

	for i in range(MAX_DECALS):
		var d := Decal.new()
		d.name = "Crack_%d" % i
		d.visible = false
		d.upper_fade = 0.1
		d.lower_fade = 0.1
		d.distance_fade_enabled = true
		d.distance_fade_begin = 30.0
		d.distance_fade_length = 8.0
		add_child(d)
		_decals.append(d)
	_decal_age.resize(MAX_DECALS)


func _burst_material(gravity: float, spread: float) -> ParticleProcessMaterial:
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = 0.06
	pm.spread = spread
	pm.gravity = Vector3(0.0, gravity, 0.0)
	pm.scale_min = 0.5
	pm.scale_max = 1.5
	return pm


func _emitter(nm: String, pm: ParticleProcessMaterial, mesh: Mesh, life: float) -> GPUParticles3D:
	var e := GPUParticles3D.new()
	e.name = nm
	e.emitting = false
	e.one_shot = true
	e.explosiveness = 0.95
	e.lifetime = life
	e.amount = 24
	e.process_material = pm
	e.draw_pass_1 = mesh
	e.visibility_aabb = AABB(Vector3(-4, -4, -4), Vector3(8, 8, 8))
	e.layers = RENDER_LAYER
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(e)
	return e


func _burst(type: String, at: Vector3, dir: Vector3, color: Color, amount: int, speed: float) -> void:
	var pool: Array[GPUParticles3D] = _chips if type == "chips" else (_sparks if type == "sparks" else _dust)
	if pool.is_empty():
		return
	var i: int = _turn[type]
	_turn[type] = (i + 1) % pool.size()
	var e := pool[i]
	var pm := e.process_material as ParticleProcessMaterial
	pm.direction = dir
	pm.color = color
	pm.initial_velocity_min = speed * 0.3
	pm.initial_velocity_max = speed
	e.amount_ratio = clampf(float(amount) / 24.0, 0.1, 1.0)     # changing `amount` would reallocate the buffer
	e.global_position = at
	e.restart()


func _impact(mat: String, color: Color, at: Vector3, dir: Vector3) -> void:
	match mat:
		"metal", "vehicle":
			_burst("sparks", at, -dir, Color.WHITE, 20, 5.0)
			_burst("chips", at, -dir, color, 8, 2.6)
			_play("clang", at, 0.0, _rng.randf_range(0.9, 1.15))
			if mat == "vehicle" and is_instance_valid(audio_mgr):
				audio_mgr.play_collision_bump(0.35)
		"foliage":
			_burst("chips", at, -dir + Vector3.UP * 0.6, color, 24, 2.8)
			_play("rustle", at, 0.0, _rng.randf_range(0.9, 1.15))
		"stone":
			_burst("chips", at, -dir, color, 16, 3.2)
			_burst("dust", at, -dir, Color(0.60, 0.58, 0.55, 0.4), 8, 0.7)
			_play("thud", at, 0.0, _rng.randf_range(0.95, 1.15))
		"plastic", "fabric":
			_burst("chips", at, -dir, color, 14, 2.8)
			_play("crunch", at, -1.0, _rng.randf_range(0.95, 1.2))
		"glass":
			_burst("chips", at, -dir, Color(0.80, 0.90, 0.92), 22, 3.0)
			_play("glass", at, 0.0, _rng.randf_range(0.95, 1.1))
		_:
			_burst("chips", at, -dir, color.lightened(0.25), 22, 3.4)
			_play("thwack", at, 1.0, _rng.randf_range(0.9, 1.12))


## Crack decal facing out of the surface. `owner` takes it along when it is smashed.
func _stamp(at: Vector3, normal: Vector3, size: float, owner: Target) -> void:
	_wait_for_bake()
	if _crack_tex == null:
		_crack_tex = ImageTexture.create_from_image(_crack_img)
	var d := _decals[_decal_i]
	_decal_age[_decal_i] = 0.0
	_decal_i = (_decal_i + 1) % MAX_DECALS
	d.texture_albedo = _crack_tex
	d.size = Vector3(size, 0.5, size)
	d.albedo_mix = 1.0
	var y := normal.normalized()
	var x := y.cross(Vector3.UP if absf(y.y) < 0.9 else Vector3.RIGHT).normalized()
	d.global_transform = Transform3D(Basis(x, y, x.cross(y)) * Basis(Vector3.UP, _rng.randf() * TAU), at)
	d.visible = true
	d.set_meta("owner_key", owner.key if owner != null else "")
	if owner != null:
		owner.decals.append(d)


# ============================================================================== fire visuals

const CHAR_SHADER: String = "
shader_type spatial;
uniform vec4 paint : source_color = vec4(0.3, 0.3, 0.3, 1.0);
uniform float metal = 0.3;
uniform float half_len = 2.4;
uniform float burnt = 0.0;
uniform float ember = 0.0;
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
varying vec3 lp;
void vertex() { lp = VERTEX; }
void fragment() {
	float n = texture(noise_vol, lp * 0.55).r;
	float fine = texture(noise_vol, lp * 2.3).r;
	// The hood (-Z) goes first and the tail last
	float front = 1.0 - (lp.z / half_len * 0.5 + 0.5);
	float c = smoothstep(0.0, 0.35, burnt * 1.55 - (1.0 - front) * 0.9 + (n - 0.5) * 0.7);
	vec3 rust = mix(vec3(0.030, 0.027, 0.025), vec3(0.20, 0.085, 0.04), smoothstep(0.55, 0.75, fine) * smoothstep(0.7, 1.0, burnt));
	ALBEDO = mix(paint.rgb, rust * (0.6 + 0.8 * fine), c);
	METALLIC = metal * (1.0 - c);
	ROUGHNESS = mix(0.35, 0.96, c);
	EMISSION = vec3(1.0, 0.22, 0.02) * c * ember * smoothstep(0.55, 0.95, front) * smoothstep(0.52, 0.70, fine) * 1.6;
}
"


func _build_fire_visuals() -> void:
	var shader := load("res://shaders/volumetric_fire_smoke.gdshader") as Shader
	# The fire engine already has the 3D noise on the GPU
	var noise: Texture3D = fire_engine.get("_noise") if is_instance_valid(fire_engine) else null
	if noise == null:
		var fn := FastNoiseLite.new()
		fn.seed = 39
		fn.frequency = 0.11
		fn.fractal_octaves = 3
		var slices := fn.get_seamless_image_3d(32, 32, 32)
		var tex := ImageTexture3D.new()
		tex.create(slices[0].get_format(), 32, 32, 32, false, slices)
		noise = tex
	var make := func(mode: int, shape: int, priority: int) -> ShaderMaterial:
		var m := ShaderMaterial.new()
		m.shader = shader
		m.render_priority = priority
		m.set_shader_parameter("mode", mode)
		m.set_shader_parameter("shape", shape)
		m.set_shader_parameter("noise_vol", noise)
		return m
	_flame_mat = make.call(0, 0, 3)
	_flame_mat.set_shader_parameter("energy", 1.45)
	_flame_mat.set_shader_parameter("soft_m", 0.3)
	_steam_mat = make.call(2, 1, 4)
	for black in range(2):
		var m: ShaderMaterial = make.call(1, 2, 1)
		m.set_shader_parameter("slots", SMOKE_SLOTS)
		m.set_shader_parameter("life", 11.0 if black == 0 else 8.0)
		m.set_shader_parameter("rise", Vector3(1.9, 11.0, 4.0) if black == 0 else Vector3(1.4, 5.5, 3.2))
		m.set_shader_parameter("puff_size", Vector3(0.55, 4.6, 0.75) if black == 0 else Vector3(0.40, 3.0, 0.75))
		m.set_shader_parameter("opacity", 0.95 if black == 0 else 0.62)
		m.set_shader_parameter("smoke_rgb", Vector3(0.022, 0.021, 0.021) if black == 0 else Vector3(0.20, 0.20, 0.20))
		m.set_shader_parameter("soft_m", 0.5)
		_smoke_mats.append(m)

	var card := QuadMesh.new()
	card.size = Vector2.ONE
	card.center_offset = Vector3(0.0, 0.5, 0.0)
	var puff := QuadMesh.new()
	puff.size = Vector2.ONE
	_flames = _fire_mesh("WorldFire_Flames", MAX_FIRES * FLAMES_PER_FIRE, _flame_mat, card)
	_smoke = [_fire_mesh("WorldFire_BlackSmoke", MAX_FIRES * SMOKE_SLOTS, _smoke_mats[0], puff),
		_fire_mesh("WorldFire_GreySmoke", MAX_FIRES * SMOKE_SLOTS, _smoke_mats[1], puff)]
	_steam = _fire_mesh("WorldFire_Steam", STEAM_CAP, _steam_mat, puff)
	_flame_buf.resize(MAX_FIRES * FLAMES_PER_FIRE * 16)
	_steam_buf.resize(STEAM_CAP * 16)
	for i in range(STEAM_CAP):
		_puffs.append({"life": 0.0, "age": 0.0, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "r0": 0.3, "r1": 1.0, "seed": 0.0})

	for i in range(LIGHTS):
		var l := OmniLight3D.new()
		l.name = "WorldFire_Light_%d" % i
		l.light_color = Color(1.0, 0.42, 0.10)
		l.light_energy = 0.0
		l.light_specular = 0.5
		l.omni_range = 11.0
		l.omni_attenuation = 1.15
		l.shadow_enabled = false
		l.visible = false
		add_child(l)
		_lights.append(l)

	_char_shader = Shader.new()
	_char_shader.code = CHAR_SHADER
	_clear_glass = StandardMaterial3D.new()
	_clear_glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
	_clear_glass.alpha_scissor_threshold = 0.5
	_clear_glass.albedo_color = Color(0.0, 0.0, 0.0, 0.0)


func _fire_mesh(nm: String, count: int, mat: Material, mesh: Mesh) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = count
	mm.visible_instance_count = 0
	var mmi := MultiMeshInstance3D.new()
	mmi.name = nm
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.layers = RENDER_LAYER
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	mmi.ignore_occlusion_culling = true
	mmi.visible = false
	add_child(mmi)
	return mmi


## Sun, sky and haze come from the fire engine's own smoke, so both kinds of fire are lit alike.
func _update_environment() -> void:
	_read_weather()
	var from: ShaderMaterial = fire_engine.get("_vent_mat") if is_instance_valid(fire_engine) else null
	for m: ShaderMaterial in [_flame_mat, _smoke_mats[0], _smoke_mats[1], _steam_mat]:
		m.set_shader_parameter("wind", _wind)
		if from != null:
			for p: String in ["sun_dir", "sun_rgb", "ambient_rgb", "haze_rgb", "haze_density"]:
				var v: Variant = from.get_shader_parameter(p)
				if v != null:
					m.set_shader_parameter(p, v)
	var night := weather_ctrl.night_factor if is_instance_valid(weather_ctrl) else 0.0
	_flame_mat.set_shader_parameter("energy", lerpf(1.45, 1.05, night))


func _update_flames() -> void:
	var n := 0
	var counts := [0, 0]
	var bounds := AABB()
	for fi in range(_fires.size()):
		var f := _fires[fi]
		var box := AABB(f.pos, Vector3.ZERO)
		bounds = box if fi == 0 else bounds.merge(box)
		var size := pow(clampf(f.intensity, 0.0, 1.0), 0.6)
		var tall: float = f.prof[2]
		for k in range(FLAMES_PER_FIRE):
			var h1 := fposmod(sin(f.seed_f * 7.1 + float(k) * 12.9898) * 43758.5453, 1.0)
			var h2 := fposmod(sin(f.seed_f * 3.3 + float(k) * 78.233) * 24634.6345, 1.0)
			var local := Vector3((h1 * 2.0 - 1.0) * f.half.x * 0.8, 0.0, (h2 * 2.0 - 1.0) * f.half.z * 0.8)
			var w := clampf(tall * 0.62, 0.7, 2.4)
			var strength := size * (0.72 + 0.28 * h2)
			var floating := 0.0
			match f.kind:
				"car":
					if k < 4:                             # engine bay
						local = Vector3((h1 * 2.0 - 1.0) * 0.6, f.half.y * 0.48, -f.half.z * (0.45 + 0.4 * h2))
						floating = 2.0
					elif k < 6:                           # cabin, out of the broken windows
						local = Vector3((-1.0 if k == 4 else 1.0) * f.half.x * 0.7, f.half.y * 0.55, (h2 - 0.5) * 1.2)
						floating = 2.0
						strength *= clampf(f.age / 20.0, 0.0, 1.0)
				"tree":
					# Climbs the trunk, then into the lower crown
					local = Vector3((h1 - 0.5) * 2.4, f.half.y * (0.15 + 1.1 * float(k) / FLAMES_PER_FIRE), (h2 - 0.5) * 2.4) if k > 1 else Vector3.ZERO
					floating = 2.0 if k > 1 else 0.0
					strength *= clampf(f.age / 8.0 - float(k) * 0.35, 0.0, 1.0)
				"fence", "bush":
					local.y = f.half.y * 0.45 * h2
			if strength < 0.03:
				continue
			var p := f.xf * local
			var o := n * 16
			var h := tall * size * (0.65 + 0.5 * h1)
			_flame_buf[o] = w; _flame_buf[o + 1] = 0.0; _flame_buf[o + 2] = 0.0; _flame_buf[o + 3] = p.x
			_flame_buf[o + 4] = 0.0; _flame_buf[o + 5] = h; _flame_buf[o + 6] = 0.0; _flame_buf[o + 7] = p.y
			_flame_buf[o + 8] = 0.0; _flame_buf[o + 9] = 0.0; _flame_buf[o + 10] = w; _flame_buf[o + 11] = p.z
			_flame_buf[o + 12] = h1 * 20.0 + float(k); _flame_buf[o + 13] = strength + floating; _flame_buf[o + 14] = 0.0; _flame_buf[o + 15] = 0.0
			n += 1
		# Petroleum and plastic smoke black, wood and leaves grey
		var si := 0 if float(f.prof[3]) > 0.5 else 1
		var mm := _smoke[si].multimesh
		var src := Transform3D(Basis.IDENTITY, f.pos + Vector3.UP * (minf(f.half.y, 3.0) * 0.5 + tall * size * 0.45))
		if f.kind == "car":
			src.origin = f.xf * Vector3(0.0, f.half.y * 0.6, -f.half.z * 0.4) + Vector3.UP * tall * size * 0.4
		for k in range(SMOKE_SLOTS):
			mm.set_instance_transform(counts[si], src)
			mm.set_instance_custom_data(counts[si], Color(float(k), float(f.id % 64) * 0.137, size, 0.75 + 0.3 * f.reach()))
			counts[si] += 1
	_flames.visible = n > 0
	_flames.multimesh.visible_instance_count = n
	bounds = bounds.grow(45.0)
	if n > 0:
		_flames.multimesh.buffer = _flame_buf
		_flames.custom_aabb = bounds
	for si in range(2):
		_smoke[si].visible = counts[si] > 0
		_smoke[si].multimesh.visible_instance_count = counts[si]
		if counts[si] > 0:
			_smoke[si].custom_aabb = bounds


func _steam_puff(at: Vector3, vel: Vector3, life: float, r0: float, r1: float) -> void:
	if _puffs.is_empty():
		return
	var p := _puffs[_puff_i]
	_puff_i = (_puff_i + 1) % STEAM_CAP
	p["life"] = life
	p["age"] = 0.0
	p["pos"] = at
	p["vel"] = vel
	p["r0"] = r0
	p["r1"] = r1
	p["seed"] = _rng.randf() * 40.0
	_puffs_live = maxi(_puffs_live, 1)


func _update_steam(delta: float) -> void:
	var n := 0
	var bounds := AABB()
	for k in range(STEAM_CAP):
		var p := _puffs[(_puff_i + k) % STEAM_CAP]
		if float(p["life"]) <= 0.0:
			continue
		var age := float(p["age"]) + delta
		p["age"] = age
		var a := age / float(p["life"])
		if a >= 1.0:
			p["life"] = 0.0
			continue
		var vel: Vector3 = (p["vel"] as Vector3) * exp(-delta * 1.1)
		vel.y += 0.5 * delta
		p["vel"] = vel
		var pos: Vector3 = (p["pos"] as Vector3) + (vel + _wind * 0.4 * a) * delta
		p["pos"] = pos
		var r := lerpf(float(p["r0"]), float(p["r1"]), sqrt(a))
		var o := n * 16
		_steam_buf[o] = r; _steam_buf[o + 1] = 0.0; _steam_buf[o + 2] = 0.0; _steam_buf[o + 3] = pos.x
		_steam_buf[o + 4] = 0.0; _steam_buf[o + 5] = r; _steam_buf[o + 6] = 0.0; _steam_buf[o + 7] = pos.y
		_steam_buf[o + 8] = 0.0; _steam_buf[o + 9] = 0.0; _steam_buf[o + 10] = r; _steam_buf[o + 11] = pos.z
		_steam_buf[o + 12] = p["seed"]; _steam_buf[o + 13] = a
		_steam_buf[o + 14] = smoothstep(0.0, 0.08, a) * (1.0 - smoothstep(0.3, 1.0, a)) * 0.6; _steam_buf[o + 15] = 1.0
		bounds = AABB(pos, Vector3.ZERO) if n == 0 else bounds.expand(pos)
		n += 1
	_puffs_live = n
	_steam.visible = n > 0
	_steam.multimesh.visible_instance_count = n
	if n > 0:
		_steam.multimesh.buffer = _steam_buf
		_steam.custom_aabb = bounds.grow(4.0)


## Three lights and three crackle loops follow the fires nearest to the camera.
func _update_lights(delta: float) -> void:
	_light_t += delta
	if _light_t >= 0.3:
		_light_t = 0.0
		var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
		var eye := cam.global_position if cam != null else Vector3.ZERO
		var order: Array = _fires.duplicate()
		order.sort_custom(func(a: Fire, b: Fire) -> bool: return a.pos.distance_squared_to(eye) < b.pos.distance_squared_to(eye))
		_light_fires = order.slice(0, LIGHTS)
		if cam != null:
			_light_fires = _light_fires.filter(func(f: Fire) -> bool: return f.pos.distance_to(eye) < LIGHT_RANGE)
		for i in range(2):
			var g := Vector4.ZERO
			if i < _light_fires.size():
				var f: Fire = _light_fires[i]
				g = Vector4(f.pos.x, f.pos.y + 1.2, f.pos.z, f.intensity * 3.0)
			for m: ShaderMaterial in [_smoke_mats[0], _smoke_mats[1], _steam_mat]:
				m.set_shader_parameter("glow_a" if i == 0 else "glow_b", g)
		_assign_loops()
	for i in range(LIGHTS):
		var l := _lights[i]
		l.visible = i < _light_fires.size()
		if l.visible:
			var f: Fire = _light_fires[i]
			var t := _clock * 9.0 + f.seed_f
			l.global_position = f.pos + Vector3(0.15 * sin(t * 0.7), minf(f.half.y, 2.5) + 0.7, 0.15 * cos(t * 0.9))
			l.omni_range = 7.0 + 2.2 * float(f.prof[2])
			l.light_energy = 3.6 * f.intensity * (0.82 + 0.12 * sin(t) + 0.10 * sin(t * 2.7 + 1.0))


# ============================================================================== sound

func _build_audio() -> void:
	if not sound_enabled:
		return
	for i in range(8):
		_voices.append(_player3d("WorldHit_%d" % i, 7.0, 90.0))
	for i in range(LIGHTS):
		_loops.append(_player3d("WorldFire_Crackle_%d" % i, 6.0, 80.0))


func _player3d(nm: String, unit: float, range_m: float) -> AudioStreamPlayer3D:
	var p := AudioStreamPlayer3D.new()
	p.name = nm
	p.unit_size = unit
	p.max_distance = range_m
	add_child(p)
	return p


func _play(sound: String, at: Vector3, volume_db: float, pitch: float) -> void:
	if _voices.is_empty() or not is_inside_tree():
		return
	_wait_for_bake()
	var p := _voices[_voice_i]
	_voice_i = (_voice_i + 1) % _voices.size()
	p.stream = _wavs[sound]
	p.global_position = at
	p.volume_db = volume_db
	p.pitch_scale = pitch
	p.play()


func _assign_loops() -> void:
	if _loops.is_empty():
		return
	_wait_for_bake()
	for i in range(_loops.size()):
		var p := _loops[i]
		if i >= _light_fires.size():
			if p.playing:
				p.stop()
			continue
		var f: Fire = _light_fires[i]
		p.global_position = f.pos + Vector3.UP * 0.8
		p.volume_db = linear_to_db(clampf(f.intensity, 0.05, 1.0)) + 1.0
		p.pitch_scale = 0.85 if f.kind in ["car", "tree"] else 1.05
		if not p.playing:
			p.stream = _wavs["crackle"]
			p.play(_rng.randf() * 2.0)


func _wait_for_bake() -> void:
	if _bake_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_bake_task)
		_bake_task = -1


## Worker thread: every sound is filtered noise bursts plus decaying tones, and one crack texture.
func _bake() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 41
	_wavs["thwack"] = _wav(_mix(rng, 0.34, [[0.0, 0.005, 1.0, 0.95], [0.003, 0.03, 0.8, 0.35], [0.08, 0.02, 0.2, 0.5]], [[190.0, 24.0, 0.8, 0.0], [410.0, 38.0, 0.35, 0.0], [88.0, 16.0, 0.5, 0.0]]))
	_wavs["thud"] = _wav(_mix(rng, 0.38, [[0.0, 0.008, 1.0, 0.7], [0.005, 0.05, 0.7, 0.15], [0.12, 0.03, 0.2, 0.3]], [[74.0, 14.0, 1.0, 0.0], [121.0, 20.0, 0.5, 0.0]]))
	_wavs["clang"] = _wav(_mix(rng, 0.9, [[0.0, 0.003, 1.0, 1.0], [0.004, 0.015, 0.5, 0.8]], [[523.0, 6.0, 0.5, 0.0], [1187.0, 7.5, 0.45, 0.0], [1940.0, 9.0, 0.32, 0.0], [2793.0, 12.0, 0.22, 0.0], [170.0, 15.0, 0.5, 0.0]]))
	var cracks: Array = []
	for i in range(18):
		cracks.append([rng.randf_range(0.0, 0.28), rng.randf_range(0.004, 0.022), rng.randf_range(0.3, 0.9), rng.randf_range(0.3, 0.8)])
	_wavs["crunch"] = _wav(_mix(rng, 0.6, cracks, [[110.0, 12.0, 0.4, 0.0]]))
	var leaves: Array = []
	for i in range(30):
		leaves.append([rng.randf_range(0.0, 0.34), rng.randf_range(0.008, 0.03), rng.randf_range(0.15, 0.5), rng.randf_range(0.6, 1.0)])
	_wavs["rustle"] = _wav(_mix(rng, 0.6, leaves, []))
	var rings: Array = []
	for i in range(26):
		rings.append([rng.randf_range(2300.0, 7600.0), rng.randf_range(14.0, 40.0), rng.randf_range(0.05, 0.2), absf(rng.randfn(0.0, 0.25))])
	_wavs["glass"] = _wav(_mix(rng, 1.0, [[0.0, 0.015, 0.9, 1.0], [0.02, 0.06, 0.4, 0.9]], rings))
	_wavs["hiss"] = _wav(_mix(rng, 1.6, [[0.0, 0.5, 0.8, 0.9], [0.02, 0.2, 0.5, 1.0]], []))
	_wavs["pop"] = _wav(_mix(rng, 0.5, [[0.0, 0.006, 1.0, 1.0], [0.002, 0.05, 0.9, 0.25]], [[62.0, 11.0, 1.0, 0.0], [140.0, 22.0, 0.5, 0.0]]))
	# Crackle loop: a low roar with snaps, the end folded over the start
	var n := int(3.2 * SAMPLE_RATE)
	var fold := int(0.2 * SAMPLE_RATE)
	var snaps: Array = []
	for i in range(70):
		snaps.append([rng.randf_range(0.0, 3.1), rng.randf_range(0.0012, 0.007), pow(rng.randf(), 2.0) * 0.9 + 0.08, rng.randf_range(0.4, 1.0)])
	var loop := _mix(rng, float(n + fold) / SAMPLE_RATE, snaps, [])
	var a := 0.0
	var b := 0.0
	for i in range(loop.size()):
		var white := rng.randf_range(-1.0, 1.0)
		a += (white - a) * 0.03
		b += (a - b) * 0.08
		loop[i] += (a * 1.1 + b * 2.4) * (0.8 + 0.2 * sin(TAU * float(i) / float(n) * 5.0))
	for i in range(fold):
		loop[i] = lerpf(loop[n + i], loop[i], float(i) / float(fold))
	loop.resize(n)
	var w := _wav(loop, false)
	w.loop_mode = AudioStreamWAV.LOOP_FORWARD
	w.loop_end = n
	_wavs["crackle"] = w
	_crack_img = _crack_image(rng)


## bursts: [start, decay time, gain, brightness 0..1]; tones: [hz, decay per second, gain, start]
func _mix(rng: RandomNumberGenerator, length: float, bursts: Array, tones: Array) -> PackedFloat32Array:
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	for b: Array in bursts:
		var i0 := int(float(b[0]) * SAMPLE_RATE)
		var decay := exp(-1.0 / (float(b[1]) * SAMPLE_RATE))
		var env := float(b[2])
		var lp := 0.0
		for i in range(i0, mini(n, i0 + int(float(b[1]) * SAMPLE_RATE * 6.0))):
			lp += (rng.randf_range(-1.0, 1.0) - lp) * float(b[3])
			mix[i] += lp * env
			env *= decay
	for t: Array in tones:
		var i0 := int(float(t[3]) * SAMPLE_RATE)
		var decay := exp(-float(t[1]) / SAMPLE_RATE)
		var env := float(t[2])
		var w := TAU * float(t[0]) / SAMPLE_RATE
		for i in range(i0, n):
			mix[i] += sin(w * float(i - i0)) * env
			env *= decay
			if env < 0.0008:
				break
	return mix


func _wav(mix: PackedFloat32Array, fade: bool = true) -> AudioStreamWAV:
	var peak := 0.001
	for s in mix:
		peak = maxf(peak, absf(s))
	var bytes := PackedByteArray()
	bytes.resize(mix.size() * 2)
	for i in range(mix.size()):
		var g := minf(1.0, float(mix.size() - i) / 400.0) if fade else 1.0
		bytes.encode_s16(i * 2, int(tanh(mix[i] / peak * 1.5) * 0.8 * g * 32767.0))
	var w := AudioStreamWAV.new()
	w.format = AudioStreamWAV.FORMAT_16_BITS
	w.mix_rate = SAMPLE_RATE
	w.data = bytes
	return w


## Radial cracks with a chipped centre.
func _crack_image(rng: RandomNumberGenerator) -> Image:
	var size := 64
	var img := Image.create(size, size, false, Image.FORMAT_RGBA8)
	img.fill(Color(0.06, 0.05, 0.045, 0.0))
	for arm in range(9):
		var p := Vector2(size, size) * 0.5
		var heading := TAU * float(arm) / 9.0 + rng.randf_range(-0.3, 0.3)
		var length := rng.randf_range(14.0, 30.0)
		for s in range(int(length * 2.0)):
			heading += rng.randf_range(-0.22, 0.22)
			p += Vector2.from_angle(heading) * 0.5
			var q := Vector2i(p)
			if q.x < 1 or q.y < 1 or q.x >= size - 1 or q.y >= size - 1:
				break
			var a := 0.95 * (1.0 - float(s) / (length * 2.0))
			img.set_pixelv(q, Color(0.06, 0.05, 0.045, maxf(a, img.get_pixelv(q).a)))
	for y in range(-7, 8):
		for x in range(-7, 8):
			var d := Vector2(x, y).length() + rng.randf_range(-1.6, 1.6)
			if d < 5.5:
				img.set_pixel(size / 2 + x, size / 2 + y, Color(0.10, 0.085, 0.07, clampf((5.5 - d) * 0.35, 0.0, 0.9)))
	img.generate_mipmaps()
	return img
