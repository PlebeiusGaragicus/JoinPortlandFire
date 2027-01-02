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
##
## V15-B3 WHOLE FALLING TREES, HYDRANT GEYSERS & BREAKAWAY STREET FURNITURE
## check_vehicle_impacts() call every frame for the driven rig: it looks a moment ahead, so posts, hydrants and trees give way
##                         before the hull reaches their colliders.
## interact()              [E] with the hydrant wrench shuts the curb valve of a sheared hydrant.
## Trees fall in one piece, pinned to their stump until they have tipped over, and then block the way until they are bucked.

signal prop_smashed(world_pos: Vector3, kind: String)
signal world_fire_started(world_pos: Vector3, kind: String)
signal world_fire_extinguished(world_pos: Vector3, kind: String)
signal tree_felled(pos: Vector3, road_blocked: bool)          ## when the crown hits the ground
## Where the trunk lies as it strikes: break -> crown tip. impact_vel: speed of the tip just before. Comes before tree_felled.
signal tree_impact_segment(base_pos: Vector3, tip_pos: Vector3, impact_vel: Vector3)
signal hydrant_sheared(pos: Vector3, addr: String)
signal street_prop_destroyed(kind: String, pos: Vector3, cost_usd: int)   ## kind e.g. "stop_sign", "bus_shelter"
signal ember_spot_ignited(source_pos: Vector3, spot_pos: Vector3, kind: String, wind_vec: Vector3)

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
const WIND_SPREAD_REACH_MAX: float = 9.5          # Extra downwind radiant/convective spread reach in strong Gorge winds
const WIND_EXPOSURE_PROBE_MAX: float = 16.0       # Downwind structure-exposure probe reach (e.g. Gorge East Wind -> west)
const EMBER_WIND_MIN_MPS: float = 2.4             # Minimum live wind speed (m/s) to loft firebrands downwind
const EMBER_SPOT_MIN_M: float = 5.5               # Minimum downwind ember spotting jump distance
const EMBER_SPOT_MAX_M: float = 28.0              # Maximum downwind spotting jump distance under strong wind gusts
const EMBER_SPOT_CONE_RAD: float = 0.44           # +/-25 deg downwind spotting plume half-angle
const EMBER_SPOT_COOLDOWN_S: float = 4.5          # Per-fire cooldown between downwind ember spot ignitions
const MAX_EMBER_SPOTS_PER_FIRE: int = 3           # Cap spots per source fire to respect MAX_FIRES 60-FPS budget
const STRUCTURE_EMBER_COOLDOWN_S: float = 6.0     # Cooldown for outbound embers lofted from an active structure fire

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
	"vent_saw": {"wood": 100.0, "foliage": 100.0, "plastic": 60.0, "fabric": 60.0, "glass": 50.0, "metal": 34.0, "vehicle": 34.0, "stone": 34.0},
	"pike_pole": {"wood": 36.0, "foliage": 34.0, "plastic": 38.0, "fabric": 42.0, "glass": 50.0, "metal": 34.0, "vehicle": 34.0, "stone": 34.0},
}
const MIN_DAMAGE: float = 34.0

## Preloaded, so this compiles before the editor has registered the new class name
const StreetRegistry := preload("res://scripts/traffic_signals_and_stops.gd")
const KIT_PATH: String = "res://assets_v4/v15_falling_tree_kit.glb"
const MAX_TREES: int = 8
const MAX_STUMPS: int = 24
const MAX_GEYSERS: int = 4
const MAX_LOOSE: int = 24
const SETTLE_TIME: float = 7.0
const LAYER_PROPS: int = 16
const LAYER_PLAYER: int = 8
const TREE_KG: float = 950.0
const LOG_KG: float = 65.0
const LOG_LEN: float = 1.6
const BARREL_KG: float = 115.0
const GEYSER_H: float = 12.0
const VALVE_CLOSE_TIME: float = 2.5
const VALVE_REACH: float = 3.2
const CUT_H: float = 0.50                 # where the trunk breaks, for a tree of scale 1

## Slowest speed (m/s) at which a vehicle takes a thing out. Kinds that are missing stand their ground.
const VEHICLE_MIN: Dictionary = {"tree": 6.5, "pole": 7.5, "hydrant": 4.5, "sign": 1.5, "shelter": 2.5, "trash": 1.5, "cone": 1.5, "mailbox": 2.5, "bench": 2.5,
	"furniture": 2.0, "planter": 2.5, "rack": 3.0, "meter": 3.0, "bicycle": 1.5, "cart": 1.5, "appliance": 2.5, "fence": 3.0, "bush": 3.0}
## These keep their shape and fly off whole; fences and bushes go to pieces.
const FLIES_WHOLE: Array[String] = ["sign", "trash", "cone", "mailbox", "bench", "furniture", "planter", "rack", "meter", "bicycle", "cart", "appliance"]
## Part of its speed a vehicle keeps
const SPEED_KEPT: Dictionary = {"tree": 0.62, "pole": 0.72, "hydrant": 0.85, "shelter": 0.80, "bench": 0.95, "planter": 0.95, "mailbox": 0.95, "fence": 0.96}
## A power pole is a 300 mm creosoted fir butt: Engine 9 and other heavy trucks cut it from VEHICLE_MIN["pole"], a car needs this
const POLE_MIN_CAR: float = 11.5
const HEAVY_KG: float = 7000.0
const ENGINE9_KG: float = 19500.0
const CAR_KG: float = 1700.0
const POLE_CUT_H: float = 0.45
const POLE_KG: float = 760.0                # eleven metres of fir with its crossarm and transformer
## What Engine 9's front end feels (kg, against a wall at 100,000). What is not here folds under the bumper and only scuffs it.
const CRASH_KG: Dictionary = {"tree": 12000.0, "pole": 9000.0, "shelter": 700.0, "hydrant": 420.0}
const COST_USD: Dictionary = {"tree": 4800, "hydrant": 9200, "shelter": 14500, "sign": 450, "mailbox": 1100, "bench": 1400, "trash": 350, "rack": 300,
	"meter": 1900, "bicycle": 700, "fence": 260, "bush": 90, "cone": 30, "planter": 180, "furniture": 400, "appliance": 2200, "cart": 150,
	"streetlight": 6500, "pole": 8200, "wall": 900, "camp": 250, "car": 28000}

const CEDAR := Color(0.55, 0.39, 0.25)
const BARN_RED := Color(0.52, 0.13, 0.10)
const LEAF := Color(0.20, 0.34, 0.13)
const STEEL := Color(0.56, 0.58, 0.60)

## Chunk sizes come from the script that cuts the chunks: a wrong one leaves the smashed prop standing.
const TREE: float = MultiMeshWorldBuilder.TREE_CHUNK_SIZE
const TREE_SHADOW: float = MultiMeshWorldBuilder.TREE_SHADOW_CHUNK_SIZE
const TREE_FAR: float = MultiMeshWorldBuilder.TREE_LOD_CHUNK_SIZE
const PROP: float = MultiMeshWorldBuilder.PROP_CHUNK_SIZE
const YARD: float = MultiMeshWorldBuilder.YARD_CHUNK_SIZE
const SMALL: float = MultiMeshWorldBuilder.SMALL_PROP_CHUNK_SIZE
const GROUND: float = MultiMeshWorldBuilder.GROUNDCOVER_CHUNK_SIZE
const SHRUB: float = MultiMeshWorldBuilder.SHRUB_CHUNK_SIZE
const SIGN: float = StreetRegistry.SIGN_CHUNK_M
const LIVING: float = 100.0              # LivingPropsLoader.chunk_size

## Every batched prop: [source, list, draws, kind, label, material, half size (x, height, z), flammability, placement, colour]
## draws = [[node prefix, chunk size in metres, split]]. They repeat what the script that draws the prop uses:
## MultiMeshWorldBuilder ("inst"), LivingPropsLoader ("living"), PortlandStreetCamps ("camps") and the two parks.
const SPECS: Array[Array] = [
	["inst", "fences_cedar", [["MM_Fence_CedarPriv", YARD, ""]], "fence", "WOOD FENCE", "wood", Vector3(1.23, 1.84, 0.06), 1.0, "scale", CEDAR],
	["inst", "fences_picket_red", [["MM_Fence_PicketRed", YARD, ""]], "fence", "PICKET FENCE", "wood", Vector3(1.22, 1.12, 0.06), 1.0, "scale", BARN_RED],
	["inst", "fences_cedar_wire", [["MM_Fence_CedarWire", YARD, ""]], "fence", "WIRE FENCE", "wood", Vector3(1.23, 1.08, 0.06), 0.8, "scale", CEDAR],
	["inst", "fences_chainlink", [["MM_Fence_Chainlink", YARD, ""]], "fence", "CHAIN-LINK FENCE", "metal", Vector3(1.21, 1.26, 0.05), 0.0, "scale", STEEL],
	["inst", "arbors_red", [["MM_Arbor_LatticeRed", YARD, ""]], "fence", "GARDEN ARBOR", "wood", Vector3(0.91, 2.33, 0.46), 1.0, "scale", BARN_RED],
	["inst", "retaining_walls", [["MM_RetainingWalls", YARD, ""]], "wall", "GARDEN WALL", "stone", Vector3(1.21, 0.56, 0.20), 0.0, "scale", Color(0.42, 0.42, 0.40)],
	["inst", "bushes", [["MM_PNW_Bushes", SHRUB, ""]], "bush", "BUSH", "foliage", Vector3(0.62, 1.10, 0.62), 0.7, "scale", LEAF],
	["inst", "flowers_white", [["MM_Flowers_White", GROUND, ""]], "bush", "HYDRANGEA", "foliage", Vector3(0.55, 1.00, 0.55), 0.5, "scale", LEAF],
	["inst", "flowers_color", [["MM_Flowers_Color", GROUND, ""]], "bush", "FLOWER BED", "foliage", Vector3(0.48, 0.74, 0.48), 0.5, "scale", LEAF],
	["inst", "hedges_boxwood", [["MM_Hedge_Boxwood", SHRUB, ""]], "bush", "BOXWOOD HEDGE", "foliage", Vector3(1.19, 0.88, 0.34), 0.7, "scale", LEAF],
	["inst", "hedges_arborvitae", [["MM_Hedge_Arborvitae", SHRUB, ""]], "bush", "ARBORVITAE", "foliage", Vector3(0.42, 1.80, 0.42), 1.1, "scale", LEAF],
	["inst", "conifers", [["MM_Fir_Hi", TREE, ""], ["MM_Fir_Mid", TREE, ""], ["MM_Fir_LOD", TREE_FAR, ""], ["MM_Fir_Shadow", TREE_SHADOW, ""]], "tree", "DOUGLAS FIR", "wood", Vector3(0.26, 4.0, 0.26), 0.4, "fir", Color(0.36, 0.25, 0.17)],
	["inst", "broadleaves", [["MM_Maple_Hi", TREE, "maple"], ["MM_Oak_Hi", TREE, "oak"], ["MM_Cherry_Hi", TREE, "cherry"], ["MM_Broad_Mid", TREE, ""], ["MM_Maple_LOD", TREE_FAR, ""], ["MM_Broad_Shadow", TREE_SHADOW, ""]], "tree", "STREET TREE", "wood", Vector3(0.28, 3.0, 0.28), 0.3, "maple", Color(0.38, 0.29, 0.21)],
	["inst", "streetlights", [["MM_PBOT_Lights", PROP, ""]], "streetlight", "STREETLIGHT", "metal", Vector3(0.16, 7.5, 0.16), 0.0, "yaw", STEEL],
	["inst", "power_poles", [["MM_PGE_PowerPoles", PROP, ""]], "pole", "POWER POLE", "wood", Vector3(0.18, 9.0, 0.18), 0.25, "yaw", Color(0.34, 0.25, 0.18)],
	["inst", "hydrants_3d", [["MM_Hydrants", YARD, ""]], "hydrant", "FIRE HYDRANT", "metal", Vector3(0.21, 0.90, 0.21), 0.0, "none", Color(0.78, 0.62, 0.12)],
	["inst", "signs_stop", [["MM_Sign_STOP", SIGN, ""]], "sign", "STOP SIGN", "metal", Vector3(0.38, 2.73, 0.05), 0.0, "sign", Color(0.68, 0.08, 0.08)],
	["inst", "signs_speed20", [["MM_Sign_Speed20", SIGN, ""]], "sign", "SPEED SIGN", "metal", Vector3(0.30, 2.68, 0.05), 0.0, "sign", Color(0.86, 0.86, 0.86)],
	["inst", "signs_pedbike", [["MM_Sign_PedBike", SIGN, ""]], "sign", "CROSSING SIGN", "metal", Vector3(0.38, 2.73, 0.05), 0.0, "sign", Color(0.82, 0.78, 0.10)],
	["inst", "signs_streetname", [["MM_Sign_StreetName", SIGN, ""]], "sign", "STREET SIGN", "metal", Vector3(0.30, 3.22, 0.05), 0.0, "yaw", Color(0.06, 0.36, 0.20)],
	["inst", "trimet_poles", [["MM_TriMet_Poles", SIGN, ""]], "sign", "BUS STOP SIGN", "metal", Vector3(0.22, 2.95, 0.05), 0.0, "yaw", Color(0.10, 0.28, 0.56)],
	["inst", "bike_racks", [["MM_BikeRacks", SMALL, ""]], "rack", "BIKE RACK", "metal", Vector3(0.39, 0.89, 0.05), 0.0, "yaw", STEEL],
	["inst", "gas_meters", [["MM_NWN_GasMeters", SMALL, ""]], "meter", "GAS METER", "metal", Vector3(0.28, 0.89, 0.28), 0.0, "yaw", STEEL],
	["inst", "electric_meters", [["MM_PGE_ElecMeters", SMALL, ""]], "meter", "ELECTRIC METER", "metal", Vector3(0.14, 3.1, 0.26), 0.0, "yaw", STEEL],
	["living", "bin_garbage_gray", [["LCP_bin_garbage_gray", LIVING, ""]], "trash", "GARBAGE BIN", "plastic", Vector3(0.31, 1.06, 0.36), 0.9, "scale", Color(0.30, 0.31, 0.32)],
	["living", "bin_recycle_blue", [["LCP_bin_recycle_blue", LIVING, ""]], "trash", "RECYCLING BIN", "plastic", Vector3(0.31, 1.06, 0.36), 0.9, "scale", Color(0.10, 0.25, 0.55)],
	["living", "bin_compost_green", [["LCP_bin_compost_green", LIVING, ""]], "trash", "COMPOST BIN", "plastic", Vector3(0.31, 1.06, 0.36), 0.8, "scale", Color(0.12, 0.36, 0.18)],
	["living", "trash_can_city", [["LCP_trash_can_city", LIVING, ""]], "trash", "TRASH CAN", "metal", Vector3(0.29, 1.02, 0.29), 0.8, "scale", Color(0.16, 0.20, 0.18)],
	["living", "mailbox_usps_blue", [["LCP_mailbox_usps_blue", LIVING, ""]], "mailbox", "USPS MAILBOX", "metal", Vector3(0.27, 1.25, 0.27), 0.0, "scale", Color(0.08, 0.16, 0.42)],
	["living", "mailbox_porch_post", [["LCP_mailbox_porch_post", LIVING, ""]], "mailbox", "MAILBOX", "wood", Vector3(0.12, 1.11, 0.40), 0.6, "scale", CEDAR],
	["living", "little_free_library", [["LCP_little_free_library", LIVING, ""]], "furniture", "LITTLE FREE LIBRARY", "wood", Vector3(0.35, 1.64, 0.26), 1.0, "scale", Color(0.30, 0.42, 0.50)],
	["living", "porch_chair_adirondack", [["LCP_porch_chair_adirondack", LIVING, ""]], "bench", "PORCH CHAIR", "wood", Vector3(0.39, 0.93, 0.42), 0.9, "scale", CEDAR],
	["living", "potted_plant_terracotta", [["LCP_potted_plant_terracotta", LIVING, ""]], "planter", "PLANTER", "stone", Vector3(0.30, 0.75, 0.30), 0.0, "scale", Color(0.60, 0.31, 0.19)],
	["living", "ac_condenser_unit", [["LCP_ac_condenser_unit", LIVING, ""]], "appliance", "AC UNIT", "metal", Vector3(0.38, 0.72, 0.38), 0.0, "scale", STEEL],
	["living", "picnic_table_park", [["LCP_picnic_table_park", LIVING, ""]], "bench", "PICNIC TABLE", "wood", Vector3(1.05, 0.76, 0.83), 0.8, "scale", CEDAR],
	["living", "cafe_table_umbrella", [["LCP_cafe_table_umbrella", LIVING, ""]], "furniture", "CAFE TABLE", "fabric", Vector3(0.80, 2.40, 0.80), 0.8, "scale", Color(0.52, 0.16, 0.12)],
	["living", "traffic_cone_orange", [["LCP_traffic_cone_orange", LIVING, ""]], "cone", "TRAFFIC CONE", "plastic", Vector3(0.19, 0.72, 0.19), 0.5, "scale", Color(0.90, 0.30, 0.05)],
	["living", "bbq_grill_charcoal", [["LCP_bbq_grill_charcoal", LIVING, ""]], "appliance", "BBQ GRILL", "metal", Vector3(0.34, 1.01, 0.30), 0.0, "scale", Color(0.08, 0.08, 0.09)],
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
	"v15_car_subaru_outback": ["car", "PARKED SUBARU", "vehicle", Vector3(0.94, 1.72, 2.43), 0.45, Color(0.18, 0.28, 0.16)],
	"v15_car_toyota_prius": ["car", "PARKED PRIUS", "vehicle", Vector3(0.90, 1.45, 2.28), 0.45, Color(0.22, 0.40, 0.54)],
	"v15_car_honda_crv": ["car", "PARKED CR-V", "vehicle", Vector3(0.95, 1.75, 2.35), 0.45, Color(0.45, 0.08, 0.08)],
	"v15_car_rivian_r1s": ["car", "PARKED RIVIAN", "vehicle", Vector3(1.02, 1.92, 2.55), 0.45, Color(0.76, 0.74, 0.70)],
	"v15_car_ford_f150": ["car", "PARKED F-150", "vehicle", Vector3(1.04, 1.98, 2.95), 0.45, Color(0.08, 0.14, 0.28)],
	"v15_car_sprinter_van": ["car", "DELIVERY VAN", "vehicle", Vector3(1.08, 2.68, 3.05), 0.45, Color(0.92, 0.92, 0.90)],
	"v15_ppb_interceptor": ["car", "POLICE CAR", "vehicle", Vector3(0.99, 1.82, 2.53), 0.45, Color(0.08, 0.09, 0.11)],
	"v15_car_tesla_cybertruck": ["car", "CYBERTRUCK", "vehicle", Vector3(1.02, 1.79, 2.84), 0.45, Color(0.80, 0.82, 0.84)],
	"v15_car_tesla_modely": ["car", "TESLA MODEL Y", "vehicle", Vector3(0.96, 1.62, 2.38), 0.45, Color(0.62, 0.05, 0.06)],
	"v15_car_tesla_cybercab": ["car", "TESLA CYBERCAB", "vehicle", Vector3(0.94, 1.44, 2.21), 0.45, Color(0.82, 0.73, 0.54)],
}

## High-durability 5-star EVs & thermal-runaway lithium-ion battery fire profiles:
## [max_hp, burn_duration_s, water_needed_mult, peak_temp_c]
const EV_VEHICLE_PROFILES: Dictionary = {
	"v15_car_tesla_cybertruck": [175.0, 360.0, 1.65, 1020.0],
	"v15_car_tesla_modely":     [135.0, 320.0, 1.50, 980.0],
	"v15_car_tesla_cybercab":   [130.0, 300.0, 1.45, 960.0],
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
	"car":       [0.055, 240.0, 2.3, 1.0, 1.5, 3.0],
	"fence":     [0.085, 62.0, 1.7, 0.25, 1.0, 1.0],
	"bush":      [0.140, 44.0, 1.6, 0.15, 0.9, 0.8],
	"tree":      [0.065, 55.0, 4.6, 0.30, 1.4, 1.9],
	"trash":     [0.120, 58.0, 1.5, 0.85, 0.9, 1.0],
	"camp":      [0.140, 64.0, 1.9, 0.9, 1.1, 1.2],
	"furniture": [0.100, 60.0, 1.5, 0.6, 1.0, 1.0],
	"debris":    [0.080, 50.0, 1.3, 0.4, 0.9, 1.0],
}
## Which fire profile a prop burns with, and the words callers may use for `kind`.
const FIRE_KIND: Dictionary = {
	"car": "car", "vehicle": "car", "parked_car": "car", "fence": "fence", "fences": "fence", "bush": "bush", "bushes": "bush", "shrub": "bush",
	"hedge": "bush", "flower": "bush", "tree": "tree", "trees": "tree", "fallen_tree": "tree", "pole": "tree", "trash": "trash", "trash_bin": "trash", "trash_bins": "trash",
	"bin": "trash", "dumpster": "trash", "cart": "trash", "cone": "trash", "camp": "camp", "tent": "camp", "encampment": "camp", "furniture": "furniture",
	"bench": "furniture", "benches": "furniture", "mailbox": "furniture", "sign": "furniture", "bicycle": "trash", "debris": "debris",
	"building": "building", "structure": "building", "house": "building",
}

## V16-1B: Real progressive pyrolysis -> combustion -> char -> ash lifecycle constants
const PYRO_STAGE_OFFGAS: int = 0             # 0.00-0.15: yellowing/shriveling + thick white-tan pyrolysis smoke
const PYRO_STAGE_FOLIAGE: int = 1            # 0.15-0.55: crown/branch flaming, foliage chars & burns away, rising embers
const PYRO_STAGE_TRUNK_CHAR: int = 2         # 0.55-0.90: foliage gone, trunk chars black with glowing ember fissures
const PYRO_STAGE_ASH_BED: int = 3            # 0.90-1.00: open flames die out (fuel <= 0.05), charred trunk + ash/coal bed
const PYRO_STAGE_NAMES: Array[String] = ["pyrolysis_offgas", "foliage_flaming", "limb_char_burn", "ember_trunk_ash"]
const PYRO_OFFGAS_END: float = 0.15
const PYRO_FOLIAGE_END: float = 0.55
const PYRO_CHAR_END: float = 0.90
const PYRO_FLAME_OUT_FUEL: float = 0.05
const TREE_BURN_MIN_S: float = 46.0
const TREE_BURN_MAX_S: float = 64.0
const MAX_TREE_REMNANTS: int = 16
const THERMAL_RADIANT_FRACTION: float = 0.35
const FIRE_PEAK_HRR_KW: Dictionary = {
	"tree": 1850.0, "car": 2400.0, "camp": 950.0, "fence": 820.0,
	"furniture": 760.0, "trash": 680.0, "bush": 540.0, "debris": 460.0,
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
	var max_hp: float = 100.0
	var model_id: String = ""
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
	var shelter: int = -1                    # index in traffic_signals_and_stops.gd
	var hidden_draws: bool = false           # true when a standing tree's MultiMesh was swapped for a burning tree mesh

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
	var fuel_remaining: float = 1.0          # 1.0 -> 0.0 physical fuel fraction
	var surface_temp_c: float = 120.0        # surface wood/fuel temperature in Celsius
	var pyrolysis_stage: int = 0             # 0=offgas, 1=foliage_flaming, 2=limb_char_burn, 3=ember_trunk_ash
	var burn_elapsed_s: float = 0.0
	var burn_duration_s: float = 55.0
	var char_ratio: float = 0.0              # 0.0 -> 1.0 monotonic charcoal progression
	var foliage_remaining: float = 1.0       # 1.0 -> 0.0 needles/leaves left on crown
	var ember_glow: float = 0.0              # 0.0 -> 1.0 glowing orange fissure intensity
	var ash_bed_factor: float = 0.0          # 0.0 -> 1.0 ground ash/coal bed growth
	var extinguished_by_water: bool = false
	var burnt_out: bool = false
	var age: float = 0.0
	var wet: float = 0.0                     # seconds since water stopped hitting it, counting down
	var prof: Array = []
	var target: Target = null
	var fallen_tree: FallenTree = null
	var burn_mesh: MeshInstance3D = null
	var own_burn_mesh: bool = false
	var base_mesh_scale: Vector3 = Vector3.ONE
	var base_mesh_y: float = 0.0
	var bark_mat: ShaderMaterial = null
	var foliage_mat: ShaderMaterial = null
	var ash_bed: MeshInstance3D = null
	var ash_mat: ShaderMaterial = null
	var seed_f: float = 0.0
	var building_dist: float = INF
	var building_heat: float = 0.0
	var building_done: bool = false
	var next_pop: float = INF
	var pops: int = 0
	var steam_debt: float = 0.0
	var ember_debt: float = 0.0
	var pyro_wisp_debt: float = 0.0
	var last_radiant_flux_1m: float = 0.0
	var ember_spots_spawned: int = 0
	var next_ember_spot_at: float = 0.0
	var downwind_building_pos: Vector3 = Vector3.ZERO
	var downwind_building_dist: float = INF

	func reach() -> float:
		return clampf(maxf(half.x, half.z), 0.5, 2.6)


## A felled tree. The body's origin is the break; the trunk runs up its +Y.
class FallenTree:
	extends RefCounted
	var body: RigidBody3D = null
	var visual: MeshInstance3D = null
	var base_scale: Vector3 = Vector3.ONE
	var hinge: PinJoint3D = null
	var trunk: CollisionShape3D = null
	var length: float = 8.0
	var radius: float = 0.3
	var crown: float = 1.5                   # radius that catches overhead wires
	var fir: bool = false
	var bark: Material = null
	var root: Vector3 = Vector3.ZERO
	var tip_vel: Vector3 = Vector3.ZERO      # of the crown tip, on the last tick nothing touched it
	var hp: float = 100.0
	var age: float = 0.0
	var landed: bool = false
	var since: float = 0.0                   # seconds since it landed
	var solid: bool = false
	var fire: Fire = null
	var heat: float = 0.0
	var heat_at: float = 0.0
	var charred: bool = false


class Geyser:
	extends RefCounted
	var pos: Vector3 = Vector3.ZERO
	var addr: String = ""
	var root: Node3D = null
	var mats: Array[ShaderMaterial] = []
	var columns: Array[MeshInstance3D] = []
	var sprays: Array[GPUParticles3D] = []
	var puddle: Decal = null
	var sound: AudioStreamPlayer3D = null
	var age: float = 0.0
	var closing: float = -1.0                # seconds since the valve was turned, -1 = open
	var flow: float = 0.0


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
var _engine9: Node3D = null
var _vehicle_crash: Node = null
var _utility_grid: PortlandUtilityGridAndDownedLines = null
var _bins_ctrl: Node = null
var _exposure_engine: Node = null
var _method_sig_cache: Dictionary = {}       # "id:method" -> Array[Dictionary]

# Fires
var _fires: Array[Fire] = []
var _burning: Dictionary = {}                # target key -> Fire
var _tree_remnants: Array[Dictionary] = []   # burnt-out/quenched trees + ash beds cooling down
var _next_fire: int = 1
var _spread_t: float = 0.0
var _visual_t: float = 0.0
var _env_t: float = 9.0
var _light_t: float = 9.0
var _wind: Vector3 = Vector3.ZERO
var _wind_xz: Vector3 = Vector3.ZERO
var _wind_speed_mps: float = 0.0
var _rain: float = 0.0
var _ember_spots_total: int = 0
var _last_ember_spot: Dictionary = {}
var _structure_ember_cd: float = 0.0
var _staged: Array[Target] = []              # cars placed by spawn_car_fire()

# Rendering
var _flame_mat: ShaderMaterial = null
var _smoke_mats: Array[ShaderMaterial] = []  # black, grey
var _pyro_smoke_mat: ShaderMaterial = null   # thick white-tan pyrolysis off-gassing & dying heat wisps
var _steam_mat: ShaderMaterial = null
var _flames: MultiMeshInstance3D = null
var _smoke: Array[MultiMeshInstance3D] = []
var _pyro_smoke: MultiMeshInstance3D = null
var _steam: MultiMeshInstance3D = null
var _flame_buf := PackedFloat32Array()
var _steam_buf := PackedFloat32Array()
var _puffs: Array[Dictionary] = []
var _puff_i: int = 0
var _puffs_live: int = 0
var _lights: Array[OmniLight3D] = []
var _light_fires: Array = []
var _char_shader: Shader = null
var _tree_bark_shader: Shader = null
var _tree_foliage_shader: Shader = null
var _ash_bed_shader: Shader = null
var _clear_glass: StandardMaterial3D = null
var _ember_emitters: Array[GPUParticles3D] = []
var _ember_i: int = 0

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

# Falling trees, geysers and breakaway props
var _street: StreetRegistry = null
var _kit: Dictionary = {}                    # node name -> Mesh
var _trees: Array[FallenTree] = []
var _last_tree_segment: Dictionary = {}
var _stumps: Array[StaticBody3D] = []
var _unarmed: Array = []                     # [body, shape node, layer, extra mask, earliest time] waiting for the hull on top of them to leave
var _geysers: Array[Geyser] = []
var _pole_cut: Mesh = null                   # the pole model cut off at POLE_CUT_H, and the one it was made from
var _pole_cut_of: Mesh = null
var _flanges: Array[Node3D] = []
var _loose: Array[Dictionary] = []           # {"body", "age", "armed", "freeze"}
var _standing: Array[Node3D] = []            # standalone props a vehicle can hit, refreshed every 3 s
var _standing_at: float = -INF
var _bursts: Dictionary = {}                 # "leaves", "glass" -> GPUParticles3D
var _column_shader: Shader = null
var _shelter_shader: Shader = null
var _spray_dot: Texture2D = null
var _puddle_imgs: Array[Image] = []
var _puddle_tex: Array[ImageTexture] = []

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
	var inst := instances_dict if not instances_dict.is_empty() else _load_json("res://data/sim_v4_instances.json")
	_build_index(inst)
	if _street == null:
		_street = StreetRegistry.new()
		add_child(_street)
	_street.setup(get_parent(), inst)
	if ResourceLoader.exists(KIT_PATH):
		ResourceLoader.load_threaded_request(KIT_PATH)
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
	var on_heroes := 0
	for si in range(SPECS.size()):
		var src_dict: Dictionary = sources.get(SPECS[si][0], {})
		var raw_rows: Variant = src_dict.get(SPECS[si][1], [])
		var rows: Array = raw_rows if typeof(raw_rows) == TYPE_ARRAY else []
		var parks: bool = SPECS[si][0] in ["tabor", "park"]
		_items.append(rows)
		var hero_grid := _hero_grid_for(SPECS[si][0], SPECS[si][1])
		for ri in range(rows.size()):
			if typeof(rows[ri]) != TYPE_ARRAY:
				continue
			var r: Array = rows[ri]
			if r.size() < 3:
				continue
			var rx := float(r[0])
			var ry := float(r[1])
			var rz := float(r[2])
			if not (is_finite(rx) and is_finite(ry) and is_finite(rz)):
				continue
			# Not drawn there, so nothing to hit or burn. The row itself stays: _draws_of() finds MultiMesh slots by row number
			if not hero_grid.is_empty() and LivingPropsLoader.on_hero(rx, rz, hero_grid):
				on_heroes += 1
				continue
			var p := Vector3(rx, ry, rz)
			if parks and r.size() > 5:
				p.y += float(r[5])                      # seats the prop on the ground that is drawn there
			var cell := Vector2i(floori(p.x / GRID), floori(p.z / GRID))
			if not _grid.has(cell):
				_grid[cell] = []
			(_grid[cell] as Array).append(_p_pos.size())
			_p_spec.append(si)
			_p_rec.append(ri)
			_p_pos.append(p)
	if on_heroes > 0:
		print("  WorldDestructionAndFire: %d props cleared off hero landmarks left out of the index" % on_heroes)


## Hero footprints (every shell_cut / shell_cuts) where the script that draws this list leaves its props out, grown by that
## script's own margin. Empty for lists that are drawn on hero sites too (fences, hedges, meters, parks, camps): what can be
## seen must stay breakable.
func _hero_grid_for(source: String, list: String) -> Dictionary:
	if source == "living":
		return LivingPropsLoader.hero_clear_grid()          # + 1.2 m
	if source == "inst" and MultiMeshWorldBuilder.HERO_GUARD.has(list):
		return LivingPropsLoader.hero_clear_grid(float(MultiMeshWorldBuilder.HERO_GUARD[list][0]))
	return {}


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
		elif n is PortlandUtilityGridAndDownedLines:
			_utility_grid = n
		elif n is Engine9Controller:
			_engine9 = n
		elif weather_ctrl == null and n is WeatherLightingController:
			weather_ctrl = n
		elif n.has_method("apply_radiant_heat") and n.has_method("cool_bins_at"):
			_bins_ctrl = n
		elif n.has_method("ignite_vegetation_at") and n.has_method("apply_water_cooling"):
			_exposure_engine = n
		elif n.has_method("apply_fire_damage_near") or (n.get_script() != null and str(n.get_script().resource_path).ends_with("vehicle_crash_physics.gd")):
			_vehicle_crash = n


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
			return float(r[4]) if r.size() > 4 else (float(r[3]) if r.size() > 3 else 0.0)
		"sign":
			return (float(r[3]) if r.size() > 3 else 0.0) + PI * 0.5
	return float(r[3]) if r.size() > 3 else 0.0


func _scale_of(placement: String, r: Array) -> float:
	match placement:
		"fir":
			return clampf((float(r[3]) if r.size() > 3 else 13.0) / 13.0, 0.72, 2.35)
		"maple":
			return clampf((float(r[3]) if r.size() > 3 else 9.8) / 9.8, 0.70, 2.05)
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
	if r.size() < 3:
		return Vector2i.ZERO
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
	if _street != null:
		_street.refresh()
		for i in range(_street.shelters.size()):
			var s := _street.shelters[i]
			if s.node == null and not s.broken and absf(s.xf.origin.x - p.x) <= r and absf(s.xf.origin.z - p.z) <= r:
				out.append(_shelter_target(i))
	return out


## A shelter out of BelmontDivisionLife's batches.
func _shelter_target(i: int) -> Target:
	var key := "b%d" % i
	if not _targets.has(key):
		var spec: Array = STANDALONE["trimet_bus_shelter"]
		var s := _street.shelters[i]
		var t := Target.new()
		t.key = key
		t.kind = spec[0]
		t.label = spec[1]
		t.mat = spec[2]
		t.half = spec[3]
		t.color = spec[5]
		t.xf = s.xf
		t.shelter = i
		t.draws = [[s.mm, s.slot, s.local_xf]]
		_targets[key] = t
	return _targets[key]


func _node_target(n: Node3D) -> Target:
	var key := "n%d" % n.get_instance_id()
	if _targets.has(key):
		return _targets[key]
	var model_id := n.scene_file_path.get_file().get_basename()
	var spec: Array = STANDALONE.get(model_id, [])
	if spec.is_empty():
		return null
	var t := Target.new()
	t.key = key
	t.model_id = model_id
	t.node = n
	t.rest = n.transform
	t.kind = spec[0]
	t.label = spec[1]
	t.mat = spec[2]
	t.half = spec[3]
	t.flam = spec[4]
	t.color = spec[5]
	if EV_VEHICLE_PROFILES.has(model_id):
		t.max_hp = float(EV_VEHICLE_PROFILES[model_id][0])
		t.hp = t.max_hp
	t.xf = n.global_transform.orthonormalized()
	if t.kind == "shelter" and _street != null:
		t.shelter = _street.shelter_index_of(n)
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

	var felled := _felled_at(ray, from, from + dir * length)
	if felled != null:
		return _hit_felled(felled, hit_pos if ray.is_empty() else ray["position"], dir, tool_id)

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
		last_label = str({"tree": "TIMBER!", "hydrant": "HYDRANT SHEARED!", "shelter": "SHELTER SHATTERED!"}.get(t.kind, "SMASHED %s!" % t.label))
		spawned = _smash(t, dir, true)
	else:
		last_label = "DAMAGED %s (%d%%)" % [t.kind.to_upper(), roundi(100.0 * t.hp / maxf(t.max_hp, 1.0))]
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


## `speed` is that of the vehicle that did it, 0 for a hand tool. `by_hand` is false when fire used it up.
func _smash(t: Target, dir: Vector3, by_hand: bool, speed: float = 0.0) -> int:
	if t.smashed:
		return 0
	var carried_tree_fire: Fire = _burning.get(t.key) if t.kind == "tree" else null
	if carried_tree_fire != null:
		_burning.erase(t.key)
		carried_tree_fire.target = null
	t.smashed = true
	t.hp = 0.0
	_draws_of(t)                                           # the meshes are needed after the prop is gone
	_remove(t)
	var at := t.xf.origin
	if by_hand and t.interior == null:
		street_prop_destroyed.emit(t.label.to_lower().replace(" ", "_"), at, int(COST_USD.get(t.kind, 200)))
	var whole := 0
	if t.kind == "tree":
		_fell_tree(t, dir, speed, carried_tree_fire)
		whole = 2
	elif t.kind == "hydrant":
		_shear_hydrant(t, dir, speed)
		whole = 2
	elif t.kind == "shelter":
		_break_shelter(t, dir, speed)
		whole = 1
	elif t.kind == "pole":
		_shear_pole(t, dir, speed)
		whole = 1
	elif speed > 0.0 and t.kind in FLIES_WHOLE:
		_knock_loose(t, dir, speed)
		whole = 1
	if whole > 0:
		prop_smashed.emit(at, t.kind)
		return whole
	var count := clampi(6 + int((t.half.x + t.half.z) * 2.0 + t.half.y * 0.7), 6, 12) if by_hand else 6
	var tint := t.color if by_hand else Color(0.05, 0.045, 0.04)
	var tall := minf(t.half.y, 2.6)
	for i in range(count):
		var mat := t.mat
		if mat == "vehicle":
			mat = ["metal", "glass", "plastic"][i % 3]
		elif mat == "foliage" and i % 3 == 0:
			mat = "stick"
		var c := tint if mat != "glass" else Color(0.72, 0.84, 0.86)
		var local := Vector3(_rng.randf_range(-0.8, 0.8) * t.half.x, _rng.randf_range(0.2, 0.95) * tall, _rng.randf_range(-0.8, 0.8) * t.half.z)
		_throw(mat, c, t.xf * local, dir * _rng.randf_range(0.6, 3.2) + Vector3(_rng.randf_range(-1.3, 1.3), _rng.randf_range(0.8, 3.2), _rng.randf_range(-1.3, 1.3)))
	_burst("dust", t.centre(), Vector3.UP, Color(0.62, 0.58, 0.52, 0.5) if by_hand else Color(0.12, 0.11, 0.10, 0.6), 18, 1.0)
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
	var sign_i := _street.sign_index(SPECS[_p_spec[t.prop_id]][1], _p_rec[t.prop_id]) if _street != null and t.prop_id >= 0 and t.kind == "sign" else -1
	if sign_i >= 0:
		_street.detach_sign(sign_i)
	elif t.shelter >= 0:
		_street.shatter_shelter_at(t.shelter)
	for e: Array in _draws_of(t):
		# Zero size where it stood, so the chunk keeps its bounds
		(e[0] as MultiMesh).set_instance_transform(int(e[1]), Transform3D(Basis.from_scale(Vector3.ZERO), (e[2] as Transform3D).origin))
	if t.kind in ["tree", "streetlight", "hydrant", "pole", "sign"] and t.prop_id >= 0:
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
	for table: Dictionary in [_streamer._cell_trunks, _streamer._cell_poles, _streamer._cell_hydrants, _streamer._cell_powerpoles,
			_streamer._cell_signposts, _streamer._cell_trafpoles]:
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
	f.fuel = f.burn_duration_s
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
	var model: String = ["v15_car_subaru_outback", "v15_car_toyota_prius", "v15_car_honda_crv", "v15_car_ford_f150"][_next_fire % 4]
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

	var best_fallen: FallenTree = null
	if want in ["auto", "tree"]:
		var best_fd := 4.5
		for ft in _trees:
			if ft.body == null or not is_instance_valid(ft.body) or ft.charred:
				continue
			var d := _fallen_tree_dist(ft, world_pos)
			if d < best_fd:
				best_fd = d
				best_fallen = ft
	if best_fallen != null:
		if best_fallen.fire != null and best_fallen.fire in _fires:
			best_fallen.fire.surface_temp_c = maxf(best_fallen.fire.surface_temp_c, 340.0)
			best_fallen.fire.intensity = minf(1.0, best_fallen.fire.intensity + 0.15)
			return _ignited(best_fallen.fire, true)
		var ft_fire := _start_fire(null, "tree", world_pos, true, best_fallen)
		world_fire_started.emit(ft_fire.pos, ft_fire.kind)
		return _ignited(ft_fire, false)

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
			if f.target == null and f.fallen_tree == null and f.pos.distance_to(world_pos) < 1.2:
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


func _start_fire(t: Target, kind: String, at: Vector3, forced: bool, ft: FallenTree = null) -> Fire:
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
	if kind == "car" and t != null and EV_VEHICLE_PROFILES.has(t.model_id):
		var ev_prof: Array = EV_VEHICLE_PROFILES[t.model_id]
		var custom_prof: Array = (FIRE["car"] as Array).duplicate()
		custom_prof[1] = float(ev_prof[1])                             # lithium-ion thermal-runaway burn duration
		custom_prof[5] = float(custom_prof[5]) * float(ev_prof[2])     # extra water needed to cool EV battery pack
		f.prof = custom_prof
	f.seed_f = _rng.randf() * 40.0
	if kind == "tree":
		f.burn_duration_s = lerpf(TREE_BURN_MIN_S, TREE_BURN_MAX_S, fposmod(f.seed_f * 0.37, 1.0))
	else:
		f.burn_duration_s = float(f.prof[1])
	f.fuel_remaining = 1.0
	f.fuel = f.burn_duration_s
	f.burn_elapsed_s = 0.0
	f.pyrolysis_stage = PYRO_STAGE_OFFGAS
	f.surface_temp_c = 145.0
	f.char_ratio = 0.0
	f.foliage_remaining = 1.0
	f.ember_glow = 0.0
	f.ash_bed_factor = 0.0
	f.intensity = 0.0 if kind != "car" else 0.16
	f.target = t
	f.fallen_tree = ft
	if ft != null and is_instance_valid(ft.body):
		f.label = "BURNING FALLEN TREE"
		f.xf = ft.body.global_transform
		f.pos = ft.body.global_transform * (Vector3.UP * ft.length * 0.45)
		f.half = Vector3(ft.radius * 2.2, ft.length, ft.radius * 2.2)
		ft.fire = f
		_setup_tree_burn_visual(f)
		_attach_ash_bed(f)
	elif t != null:
		f.label = "BURNING %s" % t.label
		f.pos = t.xf.origin
		f.xf = t.xf
		f.half = t.half
		_burning[t.key] = f
		if kind == "tree":
			_setup_tree_burn_visual(f)
		if kind != "car":
			_attach_ash_bed(f)
	else:
		f.label = "BURNING TREE" if kind == "tree" else "%s FIRE" % kind.to_upper()
		f.pos = at
		if world_data != null and absf(world_data.sample_height(at.x, at.z) - at.y) < 1.5:
			f.pos.y = world_data.sample_height(at.x, at.z)
		f.xf = Transform3D(Basis.IDENTITY, f.pos)
		if kind == "car":
			f.half = Vector3(0.9, 1.4, 2.2)
		elif kind == "tree":
			f.half = Vector3(0.32, 4.5, 0.32)
			_setup_tree_burn_visual(f)
		if kind != "car":
			_attach_ash_bed(f)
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
	if f.fallen_tree != null and f.fallen_tree.fire == f:
		f.fallen_tree.fire = null
		if f.char_ratio >= 0.85 or f.burnt_out:
			f.fallen_tree.charred = true
	if f.target != null:
		_burning.erase(f.target.key)
		f.target.heat = -2.0                              # soaked or burnt: slow to light again
		f.target.heat_at = _clock
		f.intensity = 0.0
		_update_char(f)
	else:
		f.intensity = 0.0
	if not report:
		# Hard reset / eviction: immediately free owned burn visuals & ash bed
		if f.own_burn_mesh and is_instance_valid(f.burn_mesh):
			f.burn_mesh.queue_free()
			f.burn_mesh = null
		if is_instance_valid(f.ash_bed):
			f.ash_bed.queue_free()
			f.ash_bed = null
	_visual_t = 1.0
	_light_t = 9.0
	if report:
		world_fire_extinguished.emit(f.pos, f.kind)


func get_active_world_fire_count() -> int:
	return _fires.size()


## For HUD and dispatch: [{"id", "kind", "label", "pos", "intensity", ...}].
func get_world_fires() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for f in _fires:
		out.append({
			"id": f.id, "kind": f.kind, "label": f.label, "pos": f.pos, "intensity": f.intensity,
			"fuel_remaining": f.fuel_remaining, "surface_temp_c": f.surface_temp_c,
			"pyrolysis_stage": f.pyrolysis_stage, "char_ratio": f.char_ratio,
			"burn_elapsed_s": f.burn_elapsed_s, "foliage_remaining": f.foliage_remaining,
		})
	return out


## V16-1B: Inspectable physical pyrolysis / charring states of all burning & burnt-out trees.
func get_burning_tree_states() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for f in _fires:
		if f.kind != "tree":
			continue
		out.append(_tree_state_dict(f))
	for rem: Dictionary in _tree_remnants:
		out.append({
			"fire_id": int(rem["fire_id"]),
			"kind": "tree",
			"is_fallen_tree": bool(rem["is_fallen_tree"]),
			"label": str(rem["label"]),
			"pos": rem["pos"],
			"fuel_remaining": float(rem["fuel_remaining"]),
			"surface_temp_c": float(rem["surface_temp_c"]),
			"pyrolysis_stage": int(rem["pyrolysis_stage"]),
			"pyrolysis_stage_name": PYRO_STAGE_NAMES[clampi(int(rem["pyrolysis_stage"]), 0, 3)],
			"burn_elapsed_s": float(rem["burn_elapsed_s"]),
			"burn_duration_s": float(rem["burn_duration_s"]),
			"char_ratio": float(rem["char_ratio"]),
			"foliage_remaining": float(rem["foliage_remaining"]),
			"ember_glow": float(rem["ember_glow"]),
			"ash_bed_factor": float(rem["ash_bed_factor"]),
			"intensity": 0.0,
			"flaming": false,
			"burnt_out": bool(rem["burnt_out"]),
			"extinguished_by_water": bool(rem["extinguished_by_water"]),
			"radiant_flux_1m_kw": 0.0,
		})
	return out


func _tree_state_dict(f: Fire) -> Dictionary:
	return {
		"fire_id": f.id,
		"kind": f.kind,
		"is_fallen_tree": f.fallen_tree != null,
		"label": f.label,
		"pos": f.pos,
		"fuel_remaining": f.fuel_remaining,
		"surface_temp_c": f.surface_temp_c,
		"pyrolysis_stage": f.pyrolysis_stage,
		"pyrolysis_stage_name": PYRO_STAGE_NAMES[clampi(f.pyrolysis_stage, 0, 3)],
		"burn_elapsed_s": f.burn_elapsed_s,
		"burn_duration_s": f.burn_duration_s,
		"char_ratio": f.char_ratio,
		"foliage_remaining": f.foliage_remaining,
		"ember_glow": f.ember_glow,
		"ash_bed_factor": f.ash_bed_factor,
		"intensity": f.intensity,
		"flaming": f.intensity > 0.03,
		"burnt_out": f.burnt_out,
		"extinguished_by_water": f.extinguished_by_water,
		"radiant_flux_1m_kw": f.last_radiant_flux_1m,
	}


# ============================================================================== fire behaviour

## Runs by itself every frame; also callable to fast-forward a scenario.
func step_fires(delta: float) -> void:
	if delta <= 0.0:
		return
	_read_weather()
	_structure_ember_cd = maxf(0.0, _structure_ember_cd - delta)
	var wind_mult := clampf(1.0 + _wind_speed_mps * 0.062, 1.0, 1.85)
	var rain_mult := 1.0 - 0.35 * _rain
	for f: Fire in _fires.duplicate():
		f.age += delta
		f.wet = maxf(0.0, f.wet - delta)
		if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
			f.xf = f.fallen_tree.body.global_transform
			f.pos = f.fallen_tree.body.global_transform * (Vector3.UP * f.fallen_tree.length * 0.45)
			_align_ash_bed_to_fire(f)

		if f.kind == "car":
			f.burn_elapsed_s += delta
			f.fuel -= delta * (0.35 + 0.65 * f.intensity)
			f.fuel_remaining = clampf(f.fuel / maxf(f.burn_duration_s, 1.0), 0.0, 1.0)
			f.char_ratio = maxf(f.char_ratio, clampf(1.0 - f.fuel_remaining, 0.0, 1.0))
			f.pyrolysis_stage = _stage_for_progress(1.0 - f.fuel_remaining)
			var car_peak_c := float(EV_VEHICLE_PROFILES[f.target.model_id][3]) if (f.target != null and EV_VEHICLE_PROFILES.has(f.target.model_id)) else 820.0
			f.surface_temp_c = lerpf(160.0, car_peak_c, f.intensity)
			if f.fuel <= 0.0:
				f.intensity -= delta * 0.12
				if f.intensity <= 0.03:
					_burn_out(f)
					continue
			elif f.wet <= 0.0:
				f.intensity = minf(1.0, f.intensity + delta * float(f.prof[0]) * (1.0 - 0.55 * _rain))
			if f.target != null and f.intensity > 0.45 and f.target.char_mats.is_empty():
				if not f.target.glass_gone:
					_break_car_glass(f.target, f.target.centre(), Vector3.UP)
				_char_car(f.target)
			if f.age >= f.next_pop and f.pops < 4:
				_pop_tire(f)
			if f.intensity > 0.55 and f.wet <= 0.0:
				f.ember_debt += delta * 1.4 * f.intensity
				if f.ember_debt >= 1.0:
					f.ember_debt -= 1.0
					_emit_rising_embers(f)
			continue

		# Real physical pyrolysis -> combustion -> char -> ash lifecycle for trees, bushes, fences & props
		var rate := (1.0 / maxf(f.burn_duration_s, 10.0)) * wind_mult * rain_mult
		if f.wet <= 0.0:
			f.burn_elapsed_s += delta
			f.fuel_remaining = maxf(0.0, f.fuel_remaining - delta * rate)
		else:
			# Water pauses fuel consumption and cools surface rapidly
			f.surface_temp_c = maxf(75.0, f.surface_temp_c - delta * 260.0)
			f.ember_glow = maxf(0.0, f.ember_glow - delta * 1.4)
		f.fuel = f.fuel_remaining * f.burn_duration_s
		var progress := clampf(1.0 - f.fuel_remaining, 0.0, 1.0)
		var stage := _stage_for_progress(progress)
		f.pyrolysis_stage = stage

		var target_temp := 20.0
		var target_intensity := 0.0
		match stage:
			PYRO_STAGE_OFFGAS:
				# 0.00-0.15: wood/foliage heats, needles yellow & shrivel, thick white-tan pyrolysis smoke pours off
				var s0 := clampf(progress / PYRO_OFFGAS_END, 0.0, 1.0)
				target_temp = lerpf(150.0, 345.0, s0)
				f.foliage_remaining = minf(f.foliage_remaining, lerpf(1.0, 0.92, s0))
				f.char_ratio = maxf(f.char_ratio, lerpf(0.0, 0.12, s0))
				f.ember_glow = lerpf(0.0, 0.12, s0)
				f.ash_bed_factor = maxf(f.ash_bed_factor, 0.05 * s0)
				# Thick white-tan pyrolysis smoke pours off BEFORE open flame erupts near Stage 1
				target_intensity = 0.0 if s0 < 0.85 else 0.14 * smoothstep(0.85, 1.0, s0)
			PYRO_STAGE_FOLIAGE:
				# 0.15-0.55: flames roar through crown, foliage chars black, shrinks/curls and burns away
				var s1 := clampf((progress - PYRO_OFFGAS_END) / (PYRO_FOLIAGE_END - PYRO_OFFGAS_END), 0.0, 1.0)
				target_temp = lerpf(640.0, 880.0, sin(s1 * PI * 0.85))
				f.foliage_remaining = minf(f.foliage_remaining, lerpf(0.92, 0.0, s1))
				f.char_ratio = maxf(f.char_ratio, lerpf(0.12, 0.62, s1))
				f.ember_glow = maxf(f.ember_glow, lerpf(0.25, 0.88, s1))
				f.ash_bed_factor = maxf(f.ash_bed_factor, lerpf(0.05, 0.35, s1))
				target_intensity = lerpf(0.48, 1.0, smoothstep(0.0, 0.35, s1)) * lerpf(1.0, 0.86, smoothstep(0.65, 1.0, s1))
			PYRO_STAGE_TRUNK_CHAR:
				# 0.55-0.90: foliage completely consumed; trunk & limbs matte charcoal black with pulsing glowing fissures
				var s2 := clampf((progress - PYRO_FOLIAGE_END) / (PYRO_CHAR_END - PYRO_FOLIAGE_END), 0.0, 1.0)
				target_temp = lerpf(760.0, 440.0, s2)
				f.foliage_remaining = 0.0
				f.char_ratio = maxf(f.char_ratio, lerpf(0.62, 0.96, s2))
				f.ember_glow = lerpf(0.96, 0.72, s2)
				f.ash_bed_factor = maxf(f.ash_bed_factor, lerpf(0.35, 0.90, s2))
				target_intensity = lerpf(0.84, 0.16, s2)
			_:
				# 0.90-1.00: open flames die out naturally (fuel_remaining <= 0.05), charred trunk + glowing ash/coal bed
				var s3 := clampf((progress - PYRO_CHAR_END) / (1.0 - PYRO_CHAR_END), 0.0, 1.0)
				target_temp = lerpf(420.0, 210.0, s3)
				f.foliage_remaining = 0.0
				f.char_ratio = maxf(f.char_ratio, lerpf(0.96, 1.0, s3))
				f.ember_glow = lerpf(0.72, 0.42, s3)
				f.ash_bed_factor = maxf(f.ash_bed_factor, lerpf(0.90, 1.0, s3))
				if f.fuel_remaining <= PYRO_FLAME_OUT_FUEL:
					target_intensity = 0.0
				else:
					target_intensity = 0.16 * clampf((f.fuel_remaining - PYRO_FLAME_OUT_FUEL) / (0.10 - PYRO_FLAME_OUT_FUEL), 0.0, 1.0)

		if f.wet <= 0.0:
			f.surface_temp_c = lerpf(f.surface_temp_c, target_temp, clampf(delta * 2.2, 0.0, 1.0))
			if f.fuel_remaining <= PYRO_FLAME_OUT_FUEL:
				f.intensity = 0.0
			else:
				f.intensity = lerpf(f.intensity, target_intensity * (1.0 - 0.35 * _rain), clampf(delta * 2.8, 0.0, 1.0))
		else:
			f.ember_glow = minf(f.ember_glow, 0.15)

		# Emit rising glowing orange embers during active Stage 1-2 combustion
		if stage in [PYRO_STAGE_FOLIAGE, PYRO_STAGE_TRUNK_CHAR] and f.intensity > 0.18 and f.wet <= 0.0:
			f.ember_debt += delta * (2.6 if stage == PYRO_STAGE_FOLIAGE else 1.5) * f.intensity
			if f.ember_debt >= 1.0:
				f.ember_debt -= 1.0
				_emit_rising_embers(f)
		# Emit faint dying heat wisps in Stage 3 once open flames have died out
		elif stage == PYRO_STAGE_ASH_BED and f.wet <= 0.0:
			f.pyro_wisp_debt += delta * 1.4
			if f.pyro_wisp_debt >= 1.0:
				f.pyro_wisp_debt -= 1.0
				_emit_dying_wisp(f.pos, f.half, f.fallen_tree)

		_update_tree_burn_visual(f)
		_update_prop_burn_scale(f)
		_update_ash_bed_visual(f)

		if f.fuel_remaining <= 0.0:
			f.intensity = 0.0
			f.burnt_out = true
			_burn_out(f)
			continue

	_step_tree_remnants(delta)
	_step_thermal_hazards(delta)
	_spread_t += delta
	while _spread_t >= SPREAD_TICK:
		_spread_t -= SPREAD_TICK
		_spread()


func _stage_for_progress(progress: float) -> int:
	if progress < PYRO_OFFGAS_END:
		return PYRO_STAGE_OFFGAS
	if progress < PYRO_FOLIAGE_END:
		return PYRO_STAGE_FOLIAGE
	if progress < PYRO_CHAR_END:
		return PYRO_STAGE_TRUNK_CHAR
	return PYRO_STAGE_ASH_BED


func _burn_out(f: Fire) -> void:
	var t := f.target
	f.intensity = 0.0
	f.pyrolysis_stage = PYRO_STAGE_ASH_BED if f.burnt_out else f.pyrolysis_stage
	if f.burnt_out:
		f.fuel_remaining = 0.0
		f.foliage_remaining = 0.0
		f.char_ratio = 1.0
		f.ash_bed_factor = 1.0
		_update_tree_burn_visual(f)
		_update_ash_bed_visual(f)
	if f.kind == "tree":
		_archive_tree_remnant(f)
	elif is_instance_valid(f.ash_bed):
		# Keep the dark grey ash/coal bed on the ground for burnt-out bushes/fences too
		_archive_ash_remnant(f)
	_end_fire(f, true)
	# Cars stay as burnt shells and trees stay as blackened charred trunks + ash beds; lighter props collapse to ash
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
	var has_wind := _wind_speed_mps > 0.25
	var wind_dir := (_wind_xz / _wind_speed_mps) if has_wind else Vector3.ZERO
	var wind_factor := clampf(_wind_speed_mps / 7.5, 0.0, 1.85)
	var downwind_extra := clampf(_wind_speed_mps * 0.72, 0.0, WIND_SPREAD_REACH_MAX)
	var damp := 1.0 - 0.6 * _rain
	for f: Fire in _fires.duplicate():
		if f.intensity <= SPREAD_MIN:
			continue
		var power := SPREAD_TICK * SPREAD_RATE * f.intensity * float(f.prof[4]) * damp
		var search_origin := f.pos + wind_dir * (downwind_extra * 0.48)
		var search_r := SPREAD_RADIUS + downwind_extra * 0.58 + 1.0
		for t in _things_near(search_origin, search_r):
			if t.flam <= 0.0 or t == f.target or _burning.has(t.key):
				continue
			var gap := _gap(t, f.pos)
			var to := Vector3(t.xf.origin.x - f.pos.x, 0.0, t.xf.origin.z - f.pos.z)
			var align := wind_dir.dot(to.normalized()) if (has_wind and to.length_squared() > 0.01) else 0.0
			var kind_reach_mult := 1.15 if f.kind in ["tree", "car", "camp"] else 0.95
			var eff_radius := SPREAD_RADIUS + clampf(align, 0.0, 1.0) * downwind_extra * kind_reach_mult
			eff_radius = maxf(SPREAD_RADIUS * 0.55, eff_radius - clampf(-align, 0.0, 1.0) * wind_factor * 1.35)
			if gap >= eff_radius:
				continue
			if _clock - t.heat_at > 12.0:
				t.heat = minf(t.heat, 0.0)                # it has cooled off since
			var dir_mult := clampf(1.0 + align * wind_factor * 1.45, 0.20, 3.25)
			t.heat += power * t.flam * pow(1.0 - gap / eff_radius, 1.35) * dir_mult
			t.heat_at = _clock
			if t.heat >= 1.0:
				var nf := _start_fire(t, str(FIRE_KIND.get(t.kind, "debris")), t.xf.origin, false)
				if nf == null:
					t.heat = 0.9                          # every slot is burning: it is next
				else:
					world_fire_started.emit(nf.pos, nf.kind)
		for ft in _trees:
			if ft.fire != null or ft.charred or ft.body == null or not is_instance_valid(ft.body):
				continue
			var fgap := _fallen_tree_dist(ft, f.pos)
			var fto := Vector3(ft.body.global_position.x - f.pos.x, 0.0, ft.body.global_position.z - f.pos.z)
			var falign := wind_dir.dot(fto.normalized()) if (has_wind and fto.length_squared() > 0.01) else 0.0
			var feff_r := maxf(SPREAD_RADIUS * 0.6, SPREAD_RADIUS + clampf(falign, 0.0, 1.0) * downwind_extra)
			if fgap >= feff_r:
				continue
			if _clock - ft.heat_at > 12.0:
				ft.heat = minf(ft.heat, 0.0)
			ft.heat += power * 0.55 * pow(1.0 - fgap / feff_r, 1.35) * clampf(1.0 + falign * wind_factor * 1.35, 0.25, 3.0)
			ft.heat_at = _clock
			if ft.heat >= 1.0:
				var ftf := _start_fire(null, "tree", ft.body.global_position, false, ft)
				if ftf != null:
					world_fire_started.emit(ftf.pos, ftf.kind)
		if is_instance_valid(_bins_ctrl) and _bins_ctrl.has_method("apply_radiant_heat"):
			var plume_pos := f.pos + wind_dir * clampf(_wind_speed_mps * 0.35, 0.0, 3.5)
			var hrr_kw := float(FIRE_PEAK_HRR_KW.get(f.kind, 650.0)) * f.intensity * (1.0 + wind_factor * 0.35)
			_bins_ctrl.call("apply_radiant_heat", plume_pos, hrr_kw, SPREAD_TICK)
		_spread_to_downwind_building(f, wind_dir, wind_factor, downwind_extra, power)
		if has_wind and _wind_speed_mps >= EMBER_WIND_MIN_MPS and _rain < 0.65:
			_try_downwind_ember_spot(f, wind_dir, wind_factor, damp)
	if has_wind and _wind_speed_mps >= EMBER_WIND_MIN_MPS and _rain < 0.65:
		_spread_structure_fire_embers(wind_dir, wind_factor, damp)


func _spread_to_downwind_building(f: Fire, wind_dir: Vector3, wind_factor: float, downwind_extra: float, power: float) -> void:
	if f.building_done or not is_instance_valid(destructible_mgr):
		return
	var nb_near: Dictionary = destructible_mgr.nearest_building(f.pos)
	var b_dist := float(nb_near.get("distance_m", f.building_dist))
	var b_center: Vector3 = nb_near.get("center", f.pos) as Vector3
	var b_target := f.pos
	if _wind_speed_mps > 0.4:
		var probe_max := clampf(4.0 + _wind_speed_mps * 0.95, 4.0, WIND_EXPOSURE_PROBE_MAX)
		for step_frac: float in [0.35, 0.70, 1.0]:
			var step_len := probe_max * step_frac
			var probe_pos := f.pos + wind_dir * step_len
			var nb_down: Dictionary = destructible_mgr.nearest_building(probe_pos)
			if not bool(nb_down.get("found", false)):
				continue
			var dc: Vector3 = nb_down["center"] as Vector3
			var d_probe := float(nb_down["distance_m"])
			var to_dc := Vector3(dc.x - f.pos.x, 0.0, dc.z - f.pos.z)
			var down_dot := wind_dir.dot(to_dc.normalized()) if to_dc.length_squared() > 0.04 else 0.0
			if down_dot > 0.30 and d_probe <= 3.5:
				# Building lies directly downwind along wind_dir (e.g. west of fire in Gorge East Wind)
				var est_dist := b_dist if dc.distance_to(b_center) < 1.0 else maxf(1.5, step_len + d_probe - 2.0)
				if est_dist < b_dist + downwind_extra * 0.95 or b_dist > SPREAD_RADIUS:
					b_dist = minf(est_dist, b_dist) if dc.distance_to(b_center) < 1.0 else est_dist
					b_center = dc
					b_target = probe_pos
				break
	f.downwind_building_pos = b_center
	f.downwind_building_dist = b_dist
	var to_b := Vector3(b_center.x - f.pos.x, 0.0, b_center.z - f.pos.z)
	var b_align := wind_dir.dot(to_b.normalized()) if (_wind_speed_mps > 0.25 and to_b.length_squared() > 0.04) else 0.0
	var b_eff_r := SPREAD_RADIUS + clampf(b_align, 0.0, 1.0) * downwind_extra * 1.15
	b_eff_r = maxf(SPREAD_RADIUS * 0.60, b_eff_r - clampf(-b_align, 0.0, 1.0) * wind_factor * 1.2)
	if b_dist >= b_eff_r:
		return
	var b_mult := clampf(1.0 + b_align * wind_factor * 1.40, 0.22, 3.10)
	f.building_heat += power * 0.42 * pow(1.0 - b_dist / b_eff_r, 1.35) * b_mult
	if f.building_heat >= 1.0 and is_instance_valid(fire_engine):
		f.building_done = true
		# One structure fire at a time: never restart the one the crew is already working on
		if not bool(fire_engine.get_fire_status()["active"]):
			_ignite_building(b_target, b_dist)


func _try_downwind_ember_spot(f: Fire, wind_dir: Vector3, wind_factor: float, damp: float) -> void:
	if _fires.size() >= MAX_FIRES or f.ember_spots_spawned >= MAX_EMBER_SPOTS_PER_FIRE:
		return
	if f.intensity < 0.42 or _clock < f.next_ember_spot_at:
		return
	if f.kind != "car" and f.pyrolysis_stage in [PYRO_STAGE_OFFGAS, PYRO_STAGE_ASH_BED]:
		return
	# Lofting probability scales with wind speed, fire height/HRR, and dryness
	var loft_prob := clampf(0.16 * wind_factor * f.intensity * damp * clampf(float(f.prof[2]) / 1.8, 0.65, 1.75), 0.0, 0.68)
	if _rng.randf() > loft_prob:
		return
	var loft_scale := clampf((_wind_speed_mps - 1.5) / 10.0, 0.18, 1.35) * clampf(float(f.prof[2]) / 2.2, 0.65, 1.65)
	var max_jump := clampf(EMBER_SPOT_MIN_M + 18.0 * loft_scale, EMBER_SPOT_MIN_M + 3.0, EMBER_SPOT_MAX_M)
	var jump_dist := _rng.randf_range(EMBER_SPOT_MIN_M, max_jump)
	var az_jitter := _rng.randf_range(-EMBER_SPOT_CONE_RAD, EMBER_SPOT_CONE_RAD)
	var spot_dir := wind_dir.rotated(Vector3.UP, az_jitter).normalized()
	var landing := f.pos + spot_dir * jump_dist
	if world_data != null:
		landing.y = world_data.sample_height(landing.x, landing.z)

	var best_t: Target = null
	var best_score := -1.0
	for t in _things_near(landing, 4.5):
		if t.flam <= 0.0 or t == f.target or _burning.has(t.key) or t.heat < -0.5:
			continue
		var d := Vector2(t.xf.origin.x - landing.x, t.xf.origin.z - landing.z).length()
		var score := t.flam * (1.0 - clampf(d / 4.8, 0.0, 0.9))
		if score > best_score:
			best_score = score
			best_t = t

	if best_t != null:
		if _clock - best_t.heat_at > 15.0:
			best_t.heat = minf(best_t.heat, 0.0)
		best_t.heat += (0.58 + 0.55 * wind_factor) * best_t.flam * damp
		best_t.heat_at = _clock
		if best_t.heat >= 1.0:
			var spot_kind := str(FIRE_KIND.get(best_t.kind, "debris"))
			var nf := _start_fire(best_t, spot_kind, best_t.xf.origin, false)
			if nf != null:
				f.ember_spots_spawned += 1
				f.next_ember_spot_at = _clock + EMBER_SPOT_COOLDOWN_S
				_ember_spots_total += 1
				_last_ember_spot = {
					"source_pos": f.pos, "spot_pos": nf.pos, "kind": nf.kind,
					"distance_m": f.pos.distance_to(nf.pos), "wind_vec": _wind,
				}
				_burst("sparks", nf.pos + Vector3.UP * 0.4, spot_dir + Vector3.UP * 0.6, Color(1.0, 0.55, 0.12), 18, 3.6)
				world_fire_started.emit(nf.pos, nf.kind)
				ember_spot_ignited.emit(f.pos, nf.pos, nf.kind, _wind)
		return

	# Check fallen trees in downwind landing zone
	for ft in _trees:
		if ft.fire != null or ft.charred or ft.body == null or not is_instance_valid(ft.body):
			continue
		if _fallen_tree_dist(ft, landing) < 4.0:
			ft.heat += (0.55 + 0.45 * wind_factor) * damp
			ft.heat_at = _clock
			if ft.heat >= 1.0:
				var ftf := _start_fire(null, "tree", ft.body.global_position, false, ft)
				if ftf != null:
					f.ember_spots_spawned += 1
					f.next_ember_spot_at = _clock + EMBER_SPOT_COOLDOWN_S
					_ember_spots_total += 1
					_last_ember_spot = {
						"source_pos": f.pos, "spot_pos": ftf.pos, "kind": "tree",
						"distance_m": f.pos.distance_to(ftf.pos), "wind_vec": _wind,
					}
					world_fire_started.emit(ftf.pos, ftf.kind)
					ember_spot_ignited.emit(f.pos, ftf.pos, "tree", _wind)
			return

	# Downwind structure exposure ember accumulation
	if not f.building_done and is_instance_valid(destructible_mgr) and is_instance_valid(fire_engine):
		var nb: Dictionary = destructible_mgr.nearest_building(landing)
		if bool(nb.get("found", false)) and float(nb["distance_m"]) < 3.5:
			f.building_heat += 0.32 * wind_factor * damp
			if f.building_heat >= 1.0 and not bool(fire_engine.get_fire_status()["active"]):
				f.building_done = true
				f.ember_spots_spawned += 1
				f.next_ember_spot_at = _clock + EMBER_SPOT_COOLDOWN_S
				_ember_spots_total += 1
				_last_ember_spot = {
					"source_pos": f.pos, "spot_pos": landing, "kind": "building",
					"distance_m": f.pos.distance_to(landing), "wind_vec": _wind,
				}
				_ignite_building(landing, float(nb["distance_m"]))
				ember_spot_ignited.emit(f.pos, landing, "building", _wind)


func _spread_structure_fire_embers(wind_dir: Vector3, wind_factor: float, damp: float) -> void:
	if _structure_ember_cd > 0.0 or _fires.size() >= MAX_FIRES or not is_instance_valid(fire_engine):
		return
	var st: Dictionary = fire_engine.get_fire_status()
	if not bool(st.get("active", false)):
		return
	var knockdown_pct := float(st.get("knockdown_pct", 0.0))
	var fire_str := clampf(1.0 - knockdown_pct / 100.0, 0.0, 1.0)
	if fire_str < 0.35:
		return
	var origin: Vector3 = fire_engine.get_fire_center()
	var prob := clampf(0.18 * wind_factor * fire_str * damp, 0.0, 0.55)
	if _rng.randf() > prob:
		return
	var jump_dist := _rng.randf_range(7.0, clampf(9.0 + _wind_speed_mps * 1.45, 11.0, EMBER_SPOT_MAX_M))
	var az := _rng.randf_range(-EMBER_SPOT_CONE_RAD, EMBER_SPOT_CONE_RAD)
	var spot_dir := wind_dir.rotated(Vector3.UP, az).normalized()
	var landing := origin + spot_dir * jump_dist
	if world_data != null:
		landing.y = world_data.sample_height(landing.x, landing.z)
	for t in _things_near(landing, 4.8):
		if t.flam <= 0.0 or _burning.has(t.key) or t.heat < -0.5:
			continue
		t.heat += (0.65 + 0.50 * wind_factor) * t.flam * damp
		t.heat_at = _clock
		if t.heat >= 1.0:
			var skind := str(FIRE_KIND.get(t.kind, "debris"))
			var nf := _start_fire(t, skind, t.xf.origin, false)
			if nf != null:
				_structure_ember_cd = STRUCTURE_EMBER_COOLDOWN_S
				_ember_spots_total += 1
				_last_ember_spot = {
					"source_pos": origin, "spot_pos": nf.pos, "kind": nf.kind,
					"distance_m": origin.distance_to(nf.pos), "wind_vec": _wind,
				}
				_burst("sparks", nf.pos + Vector3.UP * 0.4, spot_dir + Vector3.UP * 0.6, Color(1.0, 0.55, 0.12), 18, 3.6)
				world_fire_started.emit(nf.pos, nf.kind)
				ember_spot_ignited.emit(origin, nf.pos, nf.kind, _wind)
			return


func _read_weather() -> void:
	if not is_instance_valid(weather_ctrl):
		_wind = Vector3.ZERO
		_wind_xz = Vector3.ZERO
		_wind_speed_mps = 0.0
		_rain = 0.0
		return
	var live_v := Vector3.ZERO
	if weather_ctrl.has_method("get_live_wind_vector"):
		var raw_v: Variant = weather_ctrl.call("get_live_wind_vector")
		if raw_v is Vector3 and (raw_v as Vector3).is_finite():
			live_v = raw_v as Vector3
	elif weather_ctrl.has_method("get_wind_direction_xz"):
		var d2: Variant = weather_ctrl.call("get_wind_direction_xz")
		var mph_v: Variant = weather_ctrl.get("wind_speed_mph")
		var mph := float(mph_v) if mph_v != null else 0.0
		if d2 is Vector2:
			live_v = Vector3((d2 as Vector2).x, 0.0, (d2 as Vector2).y) * mph * 0.44704
	elif weather_ctrl.has_method("_get_wind_blow_xz"):
		var b: Vector2 = weather_ctrl.call("_get_wind_blow_xz")
		var mph_v: Variant = weather_ctrl.get("wind_speed_mph")
		var mph := float(mph_v) if mph_v != null else 0.0
		live_v = Vector3(b.x, 0.0, b.y) * mph * 0.44704
	_wind = live_v
	_wind_xz = Vector3(_wind.x, 0.0, _wind.z)
	_wind_speed_mps = _wind_xz.length()
	var r_val: Variant = weather_ctrl.get("rain_intensity")
	_rain = clampf(float(r_val) if r_val != null else 0.0, 0.0, 1.0)


func get_live_wind_vector() -> Vector3:
	_read_weather()
	return _wind


func get_wind_spread_telemetry() -> Dictionary:
	_read_weather()
	var dir_xz := (_wind_xz / _wind_speed_mps) if _wind_speed_mps > 0.05 else Vector3.ZERO
	return {
		"wind_vector": _wind,
		"wind_xz": _wind_xz,
		"wind_speed_mps": _wind_speed_mps,
		"downwind_dir": dir_xz,
		"rain_intensity": _rain,
		"active_fires": _fires.size(),
		"ember_spots_total": _ember_spots_total,
		"last_ember_spot": _last_ember_spot.duplicate(),
	}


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
		var gap := INF
		var at := f.pos
		if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
			var seg_a := f.fallen_tree.body.global_position
			var seg_b := f.fallen_tree.body.global_transform * (Vector3.UP * f.fallen_tree.length * 0.92)
			for i in range(path.size() - 1):
				var near := Geometry3D.get_closest_points_between_segments(seg_a, seg_b, path[i], path[i + 1])
				var d := near[0].distance_to(near[1])
				if d < gap:
					gap = d
					at = near[1]
		else:
			var centre := f.pos + Vector3.UP * minf(f.half.y * 0.45, 2.2)
			at = centre
			for i in range(path.size() - 1):
				var q := Geometry3D.get_closest_point_to_segment(centre, path[i], path[i + 1])
				var d := q.distance_to(centre)
				if d < gap:
					gap = d
					at = q
		var cover := clampf(1.0 - (gap - f.reach() * 0.75) / 1.1, 0.0, 1.0)
		if cover <= 0.0:
			continue
		f.wet = maxf(f.wet, 1.2)
		f.intensity = maxf(0.0, f.intensity - dt * 0.62 * power * cover / float(f.prof[5]))
		f.surface_temp_c = maxf(75.0, f.surface_temp_c - dt * 320.0 * power * cover)
		f.ember_glow = maxf(0.0, f.ember_glow - dt * 2.4 * power * cover)
		_update_tree_burn_visual(f)
		_update_ash_bed_visual(f)
		out["hit"] = true
		out["cooled"] += 1
		out["steam_pos"] = at
		if is_instance_valid(_bins_ctrl) and _bins_ctrl.has_method("cool_bins_at"):
			_bins_ctrl.call("cool_bins_at", at, 3.2, dt)
		f.steam_debt += dt * 16.0 * cover
		while f.steam_debt >= 1.0:
			f.steam_debt -= 1.0
			_steam_puff(at + Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(0.0, 0.5), _rng.randf_range(-0.5, 0.5)),
				Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(1.2, 2.4), _rng.randf_range(-0.5, 0.5)), _rng.randf_range(1.4, 2.4), 0.3, 1.5)
		if f.intensity <= 0.03 and (f.pyrolysis_stage != PYRO_STAGE_OFFGAS or f.surface_temp_c <= 115.0):
			out["extinguished"] += 1
			f.extinguished_by_water = true
			f.ember_glow = 0.0
			_update_tree_burn_visual(f)
			_update_ash_bed_visual(f)
			if f.kind == "tree":
				_archive_tree_remnant(f)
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
	_clear_tree_remnants()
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
		if t.smashed or t.shake > 0.0 or t.hidden_draws:
			for e: Array in t.draws:
				if is_instance_valid(e[0]):
					(e[0] as MultiMesh).set_instance_transform(int(e[1]), e[2])
			t.hidden_draws = false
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
	if _street != null:
		_street.restore_all_broken_signs_and_shelters()
	_clear_dynamics()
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
	_ember_spots_total = 0
	_last_ember_spot = {}
	_structure_ember_cd = 0.0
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
	if not _fires.is_empty() or not _tree_remnants.is_empty():
		step_fires(delta)
	elif is_instance_valid(fire_engine):
		_structure_ember_cd = maxf(0.0, _structure_ember_cd - delta)
		_spread_t += delta
		if _spread_t >= SPREAD_TICK:
			_spread_t = 0.0
			if bool(fire_engine.get_fire_status().get("active", false)):
				_read_weather()
				if _wind_speed_mps >= EMBER_WIND_MIN_MPS and _rain < 0.65:
					var wdir := _wind_xz / _wind_speed_mps
					_spread_structure_fire_embers(wdir, clampf(_wind_speed_mps / 7.5, 0.0, 1.85), 1.0 - 0.6 * _rain)
	if _fires.is_empty() and _tree_remnants.is_empty() and _puffs_live == 0 and not _flames.visible and (_pyro_smoke == null or not _pyro_smoke.visible):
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
	if _pyro_smoke_mat != null:
		_pyro_smoke_mat.set_shader_parameter("clock", _clock)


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


# ============================================================================== vehicles against the street

## Call every frame for Engine 9 (and for fast traffic, with is_engine9 = false). Everything the hull is about to run over
## gives way. Returns one {"kind", "label", "pos", "cost_usd", "speed_kept"} per thing hit; multiply the vehicle's speed by
## "speed_kept". Nothing is hit twice, so repeated calls are safe. `veh_mass_kg` decides whether a power pole shears; left out, it
## is Engine 9's or that of a car. Trees, poles and the like also wreck the front of Engine 9 (apply_crash_damage).
func check_vehicle_impacts(veh_pos: Vector3, veh_vel: Vector3, veh_radius: float = 1.6, is_engine9: bool = true, veh_mass_kg: float = 0.0) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var flat := Vector3(veh_vel.x, 0.0, veh_vel.z)
	var speed := flat.length()
	if speed < 1.5 or _street == null:
		return out
	var dir := flat / speed
	var half_len := 4.7 if is_engine9 else 2.3
	# The sweep reaches 0.12 s past the bumper: a static collider has to be gone before the hull touches it
	var a := veh_pos - dir * half_len * 0.6
	var b := veh_pos + dir * (maxf(0.0, half_len - veh_radius) + speed * 0.12)
	var mid := (a + b) * 0.5
	var reach := a.distance_to(b) * 0.5 + veh_radius + 1.4
	if _clock - _standing_at > 3.0:
		_find_standing()
	var near: Array[Target] = []
	for id in _props_near(mid, reach):
		if VEHICLE_MIN.has(SPECS[_p_spec[id]][3]):
			near.append(_prop_target(id))
	for n in _standing:
		if is_instance_valid(n) and absf(n.global_position.x - mid.x) < reach and absf(n.global_position.z - mid.z) < reach:
			near.append(_node_target(n))
	for i in range(_street.shelters.size()):
		var s := _street.shelters[i]
		if s.node == null and not s.broken and s.xf.origin.distance_to(mid) < reach:
			near.append(_shelter_target(i))
	for t in near:
		var needs := float(VEHICLE_MIN.get(t.kind, INF)) if t != null else INF
		if t != null and t.kind == "pole":
			needs = pole_shear_speed(veh_mass_kg if veh_mass_kg > 0.0 else (ENGINE9_KG if is_engine9 else CAR_KG))
		if t == null or t.smashed or speed < needs or absf(t.xf.origin.y - veh_pos.y) > 3.5:
			continue
		var at := Geometry3D.get_closest_point_to_segment(Vector3(t.xf.origin.x, veh_pos.y, t.xf.origin.z), a, b)
		if _gap(t, Vector3(at.x, t.xf.origin.y, at.z)) > veh_radius:
			continue
		var side := Vector3(t.xf.origin.x - at.x, 0.0, t.xf.origin.z - at.z) / veh_radius
		_impact(t.mat, t.color, t.xf.origin + Vector3.UP * minf(0.9, t.half.y * 0.6), dir)
		_smash(t, (dir + side * 0.35).normalized(), true, speed)
		if is_engine9 and CRASH_KG.has(t.kind):
			_hurt_engine9(t, veh_pos, dir, speed)
		out.append({"kind": t.kind, "label": t.label, "pos": t.xf.origin, "cost_usd": int(COST_USD.get(t.kind, 200)),
			"speed_kept": float(SPEED_KEPT.get(t.kind, 1.0))})
		if out.size() >= 6:                                 # the rest goes next frame
			break
	# Things already lying in the road get kicked along
	for l in _loose:
		var body: RigidBody3D = l["body"]
		if float(l["age"]) < 0.6 or body.global_position.distance_to(mid) > reach:
			continue
		if Geometry3D.get_closest_point_to_segment(body.global_position, a, b).distance_to(body.global_position) < veh_radius + 0.3:
			body.freeze = false
			if body.mass >= POLE_KG:                        # a pole only gets shoved along
				body.linear_velocity = dir * speed * 0.35
			else:
				body.linear_velocity = dir * speed * 1.05 + Vector3.UP * 1.2
				body.angular_velocity = Vector3.UP.cross(dir) * speed * 0.5
			l["age"] = 0.0
	return out


## Slowest speed (m/s) at which a vehicle of `mass_kg` shears a power pole.
static func pole_shear_speed(mass_kg: float) -> float:
	return float(VEHICLE_MIN["pole"]) if mass_kg >= HEAVY_KG else POLE_MIN_CAR


## For whatever finds out about a pole by running into it (a wreck that slides, Engine 9's own contacts): shears the power pole at
## `pos` if `vel` is enough for `mass_kg`. True if the pole went down; the caller then carries on through instead of bouncing off.
func strike_power_pole_near(pos: Vector3, vel: Vector3, mass_kg: float = CAR_KG) -> bool:
	var flat := Vector3(vel.x, 0.0, vel.z)
	var speed := flat.length()
	if _street == null or speed < pole_shear_speed(mass_kg):
		return false
	var best: Target = null
	var best_d := 0.9
	for id in _props_near(pos, 1.5):
		if SPECS[_p_spec[id]][3] != "pole":
			continue
		var t := _prop_target(id)
		var d := _gap(t, pos)
		if not t.smashed and d < best_d and absf(t.xf.origin.y - pos.y) < 5.0:
			best_d = d
			best = t
	if best == null:
		return false
	var dir := flat / speed
	_impact(best.mat, best.color, best.xf.origin + Vector3.UP * 0.9, dir)
	_smash(best, dir, true, speed)
	return true


## The staged tests sweep this past things with the rig parked streets away, so it has to be the one that did it.
func _hurt_engine9(t: Target, veh_pos: Vector3, dir: Vector3, speed: float) -> void:
	if not is_instance_valid(_engine9) or not _engine9.has_method("apply_crash_damage"):
		return
	if Vector2(_engine9.global_position.x - veh_pos.x, _engine9.global_position.z - veh_pos.z).length() > 3.0:
		return
	var at := Vector3(t.xf.origin.x, veh_pos.y + 0.9, t.xf.origin.z) - dir * minf(t.half.x, 0.3)
	_engine9.call("apply_crash_damage", speed, at, -dir, float(CRASH_KG[t.kind]), t.label)


func _find_standing() -> void:
	_standing_at = _clock
	_find_links()
	_street.refresh()
	_standing.clear()
	for parent in _car_parents:
		for n in parent.get_children():
			var spec: Array = STANDALONE.get(n.scene_file_path.get_file().get_basename(), [])
			if n is Node3D and not spec.is_empty() and VEHICLE_MIN.has(spec[0]):
				_standing.append(n)


# ============================================================================== kit

func _kit_mesh(part: String) -> Mesh:
	if _kit.is_empty():
		var root: Node = null
		if ResourceLoader.exists(KIT_PATH):
			var packed := (ResourceLoader.load_threaded_get(KIT_PATH) if ResourceLoader.load_threaded_get_status(KIT_PATH) != ResourceLoader.THREAD_LOAD_INVALID_RESOURCE
				else load(KIT_PATH)) as PackedScene
			root = packed.instantiate() if packed != null else null
		elif FileAccess.file_exists(KIT_PATH):                  # not imported yet
			var doc := GLTFDocument.new()
			var state := GLTFState.new()
			if doc.append_from_file(ProjectSettings.globalize_path(KIT_PATH), state) == OK:
				root = doc.generate_scene(state)
		if root == null:
			push_warning("WorldDestructionAndFire: missing " + KIT_PATH)
			_kit[""] = null
			return null
		for mi: MeshInstance3D in root.find_children("*", "MeshInstance3D", true, false):
			_kit[String(mi.name)] = mi.mesh
		root.free()
	return _kit.get(part)


func _kit_visual(part: String, size: Vector3) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = part
	mi.mesh = _kit_mesh(part)
	mi.scale = size
	return mi


func _kit_material(part: String, material_name: String) -> Material:
	var mesh := _kit_mesh(part)
	if mesh != null:
		for i in range(mesh.get_surface_count()):
			var m := mesh.surface_get_material(i)
			if m != null and m.resource_name == material_name:
				return m
	return null


## Overrides the surfaces whose kit material name starts with `prefix`.
func _dress(mi: MeshInstance3D, prefix: String, mat: Material) -> void:
	if mi.mesh == null or mat == null:
		return
	for i in range(mi.mesh.get_surface_count()):
		var m := mi.mesh.surface_get_material(i)
		if m != null and m.resource_name.begins_with(prefix):
			mi.set_surface_override_material(i, mat)


# ============================================================================== falling trees

func _fell_tree(t: Target, dir: Vector3, speed: float, carried_fire: Fire = null) -> void:
	while _trees.size() >= MAX_TREES:
		_drop_tree(_trees[0])
	var spec: Array = SPECS[_p_spec[t.prop_id]]
	var rec := _p_rec[t.prop_id]
	var fir: bool = spec[1] == "conifers"
	var s := _scale_of(spec[8], _items[_p_spec[t.prop_id]][rec])
	# The standing model (metres at scale 1) against the kit's: the trunk keeps its thickness where it breaks
	var stood := 14.0 if fir else (10.5 if _in_split("maple", rec) else (10.0 if _in_split("oak", rec) else 8.8))
	var k := s * (stood - 0.40) / (8.5 if fir else 7.2)
	var f := FallenTree.new()
	f.fir = fir
	f.root = t.xf.origin
	f.length = s * (stood - 0.40)
	f.radius = 0.23 * s
	f.crown = (1.1 if fir else 1.8) * s
	if not is_instance_valid(_utility_grid):
		_find_links()
	var push := Vector3(dir.x, 0.0, dir.z)
	push = push.normalized() if push.length_squared() > 1e-4 else Vector3.FORWARD

	# It falls in the bark and leaves it stood in: species, wind and rain wetness all carry over
	var leaf: Material = null
	f.bark = _kit_material("Falling_Conifer_Whole" if fir else "Falling_Deciduous_Whole", "V15_Bark_Fir" if fir else "V15_Bark_Maple")
	if not t.draws.is_empty():
		var hero: Mesh = (t.draws[0][0] as MultiMesh).mesh
		if hero != null and hero.get_surface_count() == 2 and hero.surface_get_material(1) is ShaderMaterial:
			f.bark = hero.surface_get_material(0)
			leaf = hero.surface_get_material(1)

	var stump := StaticBody3D.new()
	stump.name = "TreeStump_%d" % _stumps.size()
	stump.collision_layer = 0
	stump.collision_mask = 0
	stump.transform = t.xf
	var sm := _kit_visual("Tree_Stump_Jagged", Vector3.ONE * s)
	_dress(sm, "V15_Bark", f.bark)
	stump.add_child(sm)
	var sc := CollisionShape3D.new()
	var cyl := CylinderShape3D.new()
	cyl.radius = 0.32 * s
	cyl.height = 0.56 * s
	sc.shape = cyl
	sc.position.y = cyl.height * 0.5
	stump.add_child(sc)
	add_child(stump)
	_stumps.append(stump)
	_unarmed.append([stump, sc, LAYER_PROPS, 0, _clock + 3.0])   # whatever rammed the tree is still on its way over it
	if _stumps.size() > MAX_STUMPS:
		(_stumps.pop_front() as Node).queue_free()

	var body := RigidBody3D.new()
	body.name = "FallenTree_%d" % t.prop_id
	body.mass = TREE_KG
	body.collision_layer = LAYER_DEBRIS                      # tools reach it, hulls do not until it lies still
	body.collision_mask = 1 | LAYER_WALL
	body.continuous_cd = true
	body.contact_monitor = true
	body.max_contacts_reported = 4
	body.angular_damp = 0.12
	body.center_of_mass_mode = RigidBody3D.CENTER_OF_MASS_MODE_CUSTOM
	body.center_of_mass = Vector3(0.0, f.length * (0.36 if fir else 0.45), 0.0)
	var pm := PhysicsMaterial.new()
	pm.friction = 0.95
	pm.bounce = 0.16
	body.physics_material_override = pm
	body.set_meta("no_pickup", true)
	body.set_meta("display_name", "FALLEN TREE")
	var vis := _kit_visual("Falling_Conifer_Whole" if fir else "Falling_Deciduous_Whole", Vector3.ONE * k)
	vis.position.y = -0.16 * k                               # splinters reach down into the stump
	_dress(vis, "V15_Bark", f.bark)
	_dress(vis, "V15_Needles" if fir else "V15_Leaves", leaf)
	body.add_child(vis)
	f.visual = vis
	f.base_scale = Vector3.ONE * k
	f.trunk = CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = f.radius
	cap.height = f.length * 0.88
	f.trunk.shape = cap
	f.trunk.position.y = cap.height * 0.5
	body.add_child(f.trunk)
	# The crown's stiff middle. Twigs fold, so it is much thinner than it looks
	var crown := CollisionShape3D.new()
	var cc := CapsuleShape3D.new()
	cc.radius = (0.75 if fir else 1.25) * s
	cc.height = maxf(f.length * 0.48, cc.radius * 2.0)
	crown.shape = cc
	crown.position.y = f.length * (0.50 if fir else 0.66)
	body.add_child(crown)
	body.transform = Transform3D(t.xf.basis, t.xf.origin + Vector3.UP * CUT_H * s)
	add_child(body)
	f.body = body
	if is_inside_tree() and not _overlaps(crown, LAYER_WALL, [body.get_rid()]).is_empty():
		body.collision_mask = 1                              # it grew into a house: falling must not fling it out

	f.hinge = PinJoint3D.new()
	f.hinge.name = "Hinge_%d" % t.prop_id
	f.hinge.position = body.position
	add_child(f.hinge)
	f.hinge.node_a = f.hinge.get_path_to(stump)
	f.hinge.node_b = f.hinge.get_path_to(body)
	var tip := clampf(0.34 + speed * 0.035, 0.34, 0.95)
	body.angular_velocity = Vector3.UP.cross(push) * tip
	body.linear_velocity = body.angular_velocity.cross(Vector3.UP * body.center_of_mass.y)
	_trees.append(f)

	if carried_fire != null and carried_fire in _fires:
		if carried_fire.own_burn_mesh and is_instance_valid(carried_fire.burn_mesh):
			carried_fire.burn_mesh.queue_free()
			carried_fire.burn_mesh = null
			carried_fire.own_burn_mesh = false
		carried_fire.fallen_tree = f
		carried_fire.label = "BURNING FALLEN TREE"
		carried_fire.half = Vector3(f.radius * 2.2, f.length, f.radius * 2.2)
		f.fire = carried_fire
		_setup_tree_burn_visual(carried_fire)
		_update_tree_burn_visual(carried_fire)
		_align_ash_bed_to_fire(carried_fire)

	var hit := t.xf.origin + Vector3.UP * (CUT_H * s + 0.1)
	_burst("chips", hit, push + Vector3.UP * 0.4, Color(0.90, 0.74, 0.50), 24, 5.0)
	_burst("dust", hit, Vector3.UP, Color(0.62, 0.52, 0.40, 0.5), 14, 1.0)
	_big_burst("leaves", body.transform * Transform3D(Basis.IDENTITY, Vector3.UP * f.length * 0.6), Vector3(1.6, f.length * 0.25, 1.6), 0.35, LEAF)
	_play("timber", hit, 6.0, clampf(1.15 - 0.12 * s, 0.8, 1.1))


func _step_trees(delta: float) -> void:
	for f: FallenTree in _trees.duplicate():
		f.age += delta
		var up := f.body.global_basis.y.y
		if f.hinge != null and (up < 0.30 or f.age > 6.0):
			f.hinge.queue_free()                             # the last fibres let go
			f.hinge = null
		if not f.landed:
			_snag_wires(f, delta)
			if f.body.get_contact_count() == 0 or f.tip_vel == Vector3.ZERO:
				var arm := f.body.global_basis * (Vector3.UP * f.length - f.body.center_of_mass)
				f.tip_vel = f.body.linear_velocity + f.body.angular_velocity.cross(arm)
			if (up < 0.55 and f.body.get_contact_count() > 0) or f.age > 8.0:
				_land_tree(f)
			continue
		f.since += delta
		if not f.body.freeze and ((f.since > SETTLE_TIME and f.body.linear_velocity.length() < 0.4) or f.since > SETTLE_TIME * 2.0):
			if f.hinge != null:
				f.hinge.queue_free()
				f.hinge = null
			f.body.freeze = true


## Overhead lines in the way of a falling tree: they hold it back a little, stretch, and tear. `down` is the last look, as it lands.
func _snag_wires(f: FallenTree, delta: float, down: bool = false) -> void:
	if not is_instance_valid(_utility_grid):
		return
	var xf := f.body.global_transform
	var progress := 1.0 if down else minf(xf.basis.y.angle_to(Vector3.UP) / (PI * 0.5), PortlandUtilityGridAndDownedLines.SNAG_PROGRESS_MAX)
	if progress < PortlandUtilityGridAndDownedLines.SNAG_PROGRESS_MIN:
		return
	var snag := _utility_grid.check_falling_tree_wire_snag(xf.origin, xf * (Vector3.UP * f.length), f.crown, progress, f.body.angular_velocity.length())
	if snag["drag"] > 0.0:
		var keep := exp(-float(snag["drag"]) * delta)
		f.body.angular_velocity *= keep
		f.body.linear_velocity *= keep


func _land_tree(f: FallenTree) -> void:
	f.landed = true
	_snag_wires(f, 0.0, true)
	_unarmed.append([f.body, f.trunk, LAYER_VEHICLE | LAYER_PROPS, LAYER_VEHICLE, _clock])
	var crown := f.body.global_transform * Transform3D(Basis.IDENTITY, Vector3.UP * f.length * 0.62)
	_big_burst("leaves", crown, Vector3(1.8, f.length * 0.28, 1.8), 1.0, LEAF)
	for u: float in [0.25, 0.55, 0.85]:
		var at := f.body.global_transform * (Vector3.UP * f.length * u)
		_burst("dust", at, Vector3.UP, Color(0.55, 0.50, 0.42, 0.5), 20, 2.2)
		_burst("chips", at, Vector3.UP, Color(0.30, 0.21, 0.15) if f.fir else Color(0.36, 0.28, 0.20), 20, 3.6)
	for i in range(6):
		_throw("stick", Color(0.30, 0.21, 0.14), crown * Vector3(_rng.randf_range(-1, 1), _rng.randf_range(-0.3, 0.3) * f.length, _rng.randf_range(-1, 1)),
			Vector3(_rng.randf_range(-2.5, 2.5), _rng.randf_range(1.5, 4.0), _rng.randf_range(-2.5, 2.5)))
	_play("crown", crown.origin, 8.0, _rng.randf_range(0.88, 1.0))
	var tip := f.body.global_transform * (Vector3.UP * f.length)
	_last_tree_segment = {"base": f.root, "tip": tip, "radius": f.radius, "vel": f.tip_vel}
	tree_impact_segment.emit(f.root, tip, f.tip_vel)
	tree_felled.emit(f.root, _blocks_road(f))


## {base, tip, radius, vel} of the tree that struck the ground last, or {} when none has. Already set inside tree_felled.
func get_last_fallen_tree_segment() -> Dictionary:
	return _last_tree_segment.duplicate()


func _blocks_road(f: FallenTree) -> bool:
	if world_data == null:
		return false
	var a := f.body.global_position
	var b := f.body.global_transform * (Vector3.UP * f.length)
	var p := Vector2(a.x, a.z)
	var q := Vector2(b.x, b.z)
	# traffic_lanes leaves out most of Chavez
	if absf(a.z) < 1900.0 and minf(a.x, b.x) < world_data.chavez_x + 6.0 and maxf(a.x, b.x) > world_data.chavez_x - 6.0:
		return true
	for lane: Dictionary in world_data.traffic_lanes:
		var pts: Array = lane.get("pts", [])
		for i in range(pts.size() - 1):
			var c := Vector2(float(pts[i][0]), float(pts[i][1]))
			var d := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
			var near := Geometry2D.get_closest_points_between_segments(p, q, c, d)
			if near[0].distance_to(near[1]) < 2.0:
				return true
	return false


func _overlaps(shape: CollisionShape3D, mask: int, skip: Array[RID]) -> Array[Dictionary]:
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape.shape
	q.transform = shape.global_transform
	q.collision_mask = mask
	q.exclude = skip
	return get_world_3d().direct_space_state.intersect_shape(q, 8)


## A trunk or stump turns solid once neither the rig nor the firefighter stands in it; they would be stuck or shoved.
func _step_unarmed() -> void:
	for i in range(_unarmed.size() - 1, -1, -1):
		var e: Array = _unarmed[i]
		if not is_instance_valid(e[0]) or (e[0] as Node).is_queued_for_deletion():
			_unarmed.remove_at(i)
			continue
		if _clock < float(e[4]):
			continue
		var body := e[0] as PhysicsBody3D
		if _overlaps(e[1], LAYER_VEHICLE | LAYER_PLAYER, [body.get_rid()]).any(func(r: Dictionary) -> bool: return r["collider"] is CharacterBody3D):
			continue
		body.collision_layer = e[2]
		body.collision_mask |= int(e[3])
		for f in _trees:
			if f.body == body:
				f.solid = true
		_unarmed.remove_at(i)


func _felled_at(ray: Dictionary, from: Vector3, to: Vector3) -> FallenTree:
	for f in _trees:
		if not ray.is_empty():
			if ray["collider"] == f.body:
				return f
			continue
		var near := Geometry3D.get_closest_points_between_segments(from, to, f.body.global_position, f.body.global_transform * (Vector3.UP * f.length * 0.9))
		if near[0].distance_to(near[1]) < f.radius + 0.2:
			return f
	return null


func _hit_felled(f: FallenTree, at: Vector3, dir: Vector3, tool_id: String) -> Dictionary:
	var damage: float = (TOOL_DAMAGE.get(tool_id, {}) as Dictionary).get("wood", MIN_DAMAGE)
	f.hp = maxf(0.0, f.hp - damage)
	_impact("wood", Color(0.80, 0.64, 0.42), at, dir)
	var logs := 0
	if f.hp <= 0.0:
		logs = _buck(f)
		last_label = "TREE BUCKED INTO %d LOGS!" % logs
	else:
		last_label = "BUCKING FALLEN TREE (%d%%)" % roundi(100.0 - f.hp)
	return {"hit": true, "category": "prop", "kind": "fallen_tree", "label": last_label, "hp": f.hp, "smashed": logs > 0, "position": at,
		"material": "wood", "tool": tool_id, "damage": damage, "debris_spawned": logs}


## Cuts the trunk into logs where it lies. They are left loose for good: shove them aside or drive through them.
func _buck(f: FallenTree) -> int:
	var xf := f.body.global_transform
	var count := clampi(roundi(f.length * 0.8 / LOG_LEN), 3, 6)
	var pitch := maxf(f.length * 0.8 / count, LOG_LEN + 0.06)
	_drop_tree(f)
	var along := Basis(xf.basis.y, -xf.basis.x, xf.basis.z)          # the log's X runs up the trunk
	for i in range(count):
		var thick := f.radius / 0.20 * lerpf(1.05, 0.62, float(i) / count)
		var vis := _kit_visual("Bucked_Log_Segment", Vector3(1.0, thick, thick))
		_dress(vis, "V15_Bark", f.bark)
		var at := Transform3D(along, xf * (Vector3.UP * (pitch * (i + 0.5))))
		vis.position.y = -0.20 * thick
		var cyl := CylinderShape3D.new()
		cyl.radius = 0.19 * thick
		cyl.height = LOG_LEN
		var body := _loosen("BuckedLog", "LOG", vis, cyl, Transform3D(Basis(Vector3.BACK, PI * 0.5), Vector3.ZERO), at, LOG_KG, false)
		body.collision_mask |= LAYER_PROPS | LAYER_VEHICLE | LAYER_PLAYER
		body.linear_velocity = xf.basis.x * _rng.randf_range(-0.5, 0.5) + Vector3.UP * 0.5
		_burst("chips", at.origin, Vector3.UP, Color(0.92, 0.78, 0.54), 22, 3.4)
	_big_burst("leaves", xf * Transform3D(Basis.IDENTITY, Vector3.UP * f.length * 0.62), Vector3(1.8, f.length * 0.28, 1.8), 1.0, LEAF)
	_play("crunch", xf.origin, 4.0, 0.75)
	_play("rustle", xf * (Vector3.UP * f.length * 0.6), 4.0, 0.8)
	return count


func _drop_tree(f: FallenTree) -> void:
	_trees.erase(f)
	if f.fire != null:
		f.fire.fallen_tree = null
		f.fire.burn_mesh = null
		f.fire.fuel_remaining = minf(f.fire.fuel_remaining, 0.12)
		f.fire = null
	if f.hinge != null:
		f.hinge.queue_free()
	f.body.collision_layer = 0
	f.body.collision_mask = 0
	f.body.queue_free()


# ============================================================================== breakaway props

## Any loose body: `visual` and the collider share the space of `at`. The oldest makes room for the newest.
func _loosen(nm: String, label: String, visual: Node3D, shape: Shape3D, shape_xf: Transform3D, at: Transform3D, mass: float, settle: bool = true) -> RigidBody3D:
	while _loose.size() >= MAX_LOOSE:
		((_loose.pop_front() as Dictionary)["body"] as Node).queue_free()
	var b := RigidBody3D.new()
	b.name = nm
	b.mass = mass
	b.collision_layer = LAYER_DEBRIS
	b.collision_mask = 1 | LAYER_WALL | LAYER_DEBRIS
	b.continuous_cd = true
	b.angular_damp = 0.5
	var pm := PhysicsMaterial.new()
	pm.friction = 0.7
	pm.bounce = 0.28
	b.physics_material_override = pm
	b.set_meta("no_pickup", true)
	b.set_meta("display_name", label)
	b.add_child(visual)
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.transform = shape_xf
	b.add_child(cs)
	b.transform = at
	add_child(b, true)
	_loose.append({"body": b, "age": 0.0, "armed": false, "freeze": settle})
	return b


## The same for a model standing on its origin: the body sits at the middle of its box.
func _loosen_model(nm: String, label: String, visual: Node3D, box: AABB, at: Transform3D, mass: float) -> RigidBody3D:
	var mid := box.get_center()
	visual.position -= mid
	var shape := BoxShape3D.new()
	shape.size = box.size.max(Vector3.ONE * 0.06)
	return _loosen(nm, label, visual, shape, Transform3D.IDENTITY, at * Transform3D(Basis.IDENTITY, mid), mass)


func _fling(b: RigidBody3D, dir: Vector3, speed: float, lift: float) -> void:
	b.linear_velocity = dir * speed + Vector3.UP * lift
	b.angular_velocity = Vector3.UP.cross(dir) * minf(speed * 0.55, 9.0) + Vector3.UP * _rng.randf_range(-0.35, 0.35) * speed


func _knock_loose(t: Target, dir: Vector3, speed: float) -> void:
	var mass: float = {"sign": 24.0, "mailbox": 55.0, "bench": 70.0, "trash": 22.0, "cone": 4.0, "rack": 30.0, "bicycle": 14.0, "planter": 40.0,
		"meter": 35.0}.get(t.kind, 30.0)
	var visual: Node3D = null
	var box := AABB(Vector3(-t.half.x, 0.0, -t.half.z), Vector3(t.half.x * 2.0, t.half.y, t.half.z * 2.0))
	if t.label == "STOP SIGN":
		visual = _kit_visual("Breakaway_StopSign", Vector3.ONE)
	elif is_instance_valid(t.node):
		visual = t.node.duplicate(0) as Node3D
		visual.visible = true
		visual.transform = Transform3D(Basis.from_scale(t.rest.basis.get_scale()), Vector3.ZERO)
	elif not t.draws.is_empty():
		var mi := MeshInstance3D.new()
		mi.mesh = (t.draws[0][0] as MultiMesh).mesh
		mi.scale = (t.draws[0][2] as Transform3D).basis.get_scale()
		visual = mi
	else:
		return
	var body := _loosen_model("Breakaway_%s" % t.label.to_pascal_case(), t.label, visual, box, t.xf, mass)
	_fling(body, dir, speed * 1.12 + 0.8, 1.6 + speed * 0.16)
	_play({"metal": "clang", "stone": "thud", "glass": "glass"}.get(t.mat, "crunch"), t.xf.origin + Vector3.UP, 5.0, _rng.randf_range(0.8, 1.0))
	_burst("dust", t.xf.origin + Vector3.UP * 0.2, Vector3.UP, Color(0.62, 0.60, 0.56, 0.5), 12, 1.2)
	if t.mat == "metal":
		_burst("sparks", t.xf.origin + Vector3.UP * 0.15, dir, Color.WHITE, 22, 6.0)


## Cut off at the foot: a splintered stump stays, the rest goes over along `dir` with its crossarm and transformer, and the utility
## grid lets go of every wire that hung on it.
func _shear_pole(t: Target, dir: Vector3, speed: float) -> void:
	if not is_instance_valid(_utility_grid):
		_find_links()
	var push := Vector3(dir.x, 0.0, dir.z)
	push = push.normalized() if push.length_squared() > 1e-4 else Vector3.FORWARD
	var foot := t.xf.origin
	var wires: Dictionary = {}
	if is_instance_valid(_utility_grid):
		wires = _utility_grid.shear_pole(foot, push, speed)

	var whole: Mesh = (t.draws[0][0] as MultiMesh).mesh if not t.draws.is_empty() else null
	var timber: Material = whole.surface_get_material(0) if whole != null and whole.get_surface_count() > 0 else null
	var stump := StaticBody3D.new()                        # on no layer: it is too low to stop anyone and must not trap the rig
	stump.name = "PoleStump_%d" % t.prop_id
	stump.collision_layer = 0
	stump.collision_mask = 0
	stump.transform = t.xf
	var torn := _kit_visual("Tree_Stump_Jagged", Vector3(0.40, 0.80, 0.40))
	_dress(torn, "V15_Bark", timber)
	stump.add_child(torn)
	add_child(stump)
	_stumps.append(stump)
	if _stumps.size() > MAX_STUMPS:
		(_stumps.pop_front() as Node).queue_free()

	if whole != null:
		var top := maxf(whole.get_aabb().end.y, POLE_CUT_H + 2.0)
		var mid := Vector3(0.0, (top + POLE_CUT_H) * 0.5, 0.0)
		var visual := Node3D.new()
		visual.name = "ShearedPole"
		var mi := MeshInstance3D.new()
		mi.mesh = _cut_pole(whole)
		mi.position = -mid
		visual.add_child(mi)
		var end := _kit_visual("Tree_Stump_Jagged", Vector3(0.34, 0.75, 0.34))   # the other half of the break, splinters down
		_dress(end, "V15_Bark", timber)
		end.rotation.x = PI
		end.position = Vector3(0.0, POLE_CUT_H + 0.34, 0.0) - mid
		visual.add_child(end)
		var at := t.xf * Transform3D(Basis.IDENTITY, mid)
		for e: Array in wires.get("hardware", []):
			var bolted := MeshInstance3D.new()
			bolted.mesh = e[0]
			bolted.transform = at.affine_inverse() * (e[1] as Transform3D)
			visual.add_child(bolted)
		var shaft := CapsuleShape3D.new()
		shaft.radius = 0.17
		shaft.height = top - POLE_CUT_H
		var body := _loosen("ShearedPole_%d" % t.prop_id, "SHEARED POWER POLE", visual, shaft, Transform3D.IDENTITY, at, POLE_KG)
		body.angular_damp = 0.1
		for part: Array in [[Vector3(2.3, 0.16, 0.16), Vector3(0.0, 10.55, 0.0)], [Vector3(0.62, 1.0, 0.62), Vector3(0.0, 8.35, 0.32)]]:
			var cs := CollisionShape3D.new()                # crossarm and transformer, so it comes to rest propped on them
			var box := BoxShape3D.new()
			box.size = part[0]
			cs.shape = box
			cs.position = (part[1] as Vector3) - mid
			body.add_child(cs)
		if is_inside_tree() and not _overlaps(body.get_child(1) as CollisionShape3D, LAYER_WALL, [body.get_rid()]).is_empty():
			body.collision_mask = 1 | LAYER_DEBRIS          # it stood against a wall: the break must not fling it out
		# The bumper kicks the butt along, and the top goes over the same way
		var spin := clampf(0.55 + speed * 0.045, 0.55, 1.7)
		body.angular_velocity = Vector3.UP.cross(push) * spin + Vector3.UP * _rng.randf_range(-0.25, 0.25)
		body.linear_velocity = push * clampf(speed * 0.22, 0.0, 5.5) + Vector3.UP * minf(speed * 0.05, 0.9)

	var hit := foot + Vector3.UP * (POLE_CUT_H + 0.15)
	_burst("chips", hit, push + Vector3.UP * 0.5, Color(0.86, 0.68, 0.44), 24, 7.5)
	_burst("chips", hit + Vector3.UP * 0.5, Vector3.UP - push * 0.3, t.color.lightened(0.15), 24, 5.0)
	_burst("dust", hit, Vector3.UP, Color(0.50, 0.42, 0.33, 0.55), 20, 1.6)
	for i in range(9 if speed > 0.0 else 4):
		_throw("stick" if i % 3 == 0 else "wood", Color(0.80, 0.62, 0.40) if i % 2 == 0 else t.color,
			hit + Vector3(_rng.randf_range(-0.2, 0.2), _rng.randf_range(-0.2, 0.8), _rng.randf_range(-0.2, 0.2)),
			push * _rng.randf_range(0.2, 0.75) * speed + Vector3(_rng.randf_range(-2.4, 2.4), _rng.randf_range(1.5, 4.8), _rng.randf_range(-2.4, 2.4)))
	_play("crunch", hit, 8.0, _rng.randf_range(0.62, 0.74))
	_play("timber", hit + Vector3.UP * 2.0, 7.0, _rng.randf_range(0.92, 1.05))
	if bool(wires.get("energized", false)):
		var can := foot + Vector3.UP * 8.4                  # the transformer lets go of its oil in the flash
		_burst("sparks", can, Vector3.DOWN + push * 0.5, Color(0.72, 0.88, 1.0), 24, 9.0)
		_burst("dust", can, Vector3.DOWN, Color(0.05, 0.045, 0.04, 0.85), 24, 2.4)
		_play("pop", can, 9.0, _rng.randf_range(0.7, 0.82))


## The pole model without what is left in the ground.
func _cut_pole(whole: Mesh) -> Mesh:
	if _pole_cut != null and _pole_cut_of == whole:
		return _pole_cut
	var am := ArrayMesh.new()
	for s in range(whole.get_surface_count()):
		var arr := whole.surface_get_arrays(s)
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		for i in range(v.size()):
			v[i].y = maxf(v[i].y, POLE_CUT_H)
		arr[Mesh.ARRAY_VERTEX] = v
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		am.surface_set_material(s, whole.surface_get_material(s))
	_pole_cut = am
	_pole_cut_of = whole
	return am


## Glass end blown out and the frame leaning over. The bend is in the shader because the model is a single mesh.
const SHELTER_SHADER: String = """
shader_type spatial;
render_mode cull_disabled;
uniform sampler2D albedo_tex : source_color, hint_default_white;
uniform vec4 tint : source_color = vec4(1.0);
uniform vec2 bend = vec2(0.0);
varying vec3 lp;
varying float nx;
void vertex() {
	lp = VERTEX;
	nx = abs(NORMAL.x);
	float h = VERTEX.y / 2.55;
	VERTEX.xz += bend * h * h;
	VERTEX.y -= dot(bend, bend) * h * h * 0.25 + 0.10 * h * sin(VERTEX.x * 2.3) * length(bend);
}
void fragment() {
	if (lp.x > 1.150 && lp.x < 1.235 && abs(lp.z) < 0.57 && lp.y > 0.22 && lp.y < 1.88 && nx > 0.6) { discard; }
	ALBEDO = texture(albedo_tex, UV).rgb * tint.rgb;
	METALLIC = 0.55;
	ROUGHNESS = 0.45;
}
"""


func _break_shelter(t: Target, dir: Vector3, speed: float) -> void:
	var mesh: Mesh = null
	if not t.draws.is_empty():
		mesh = (t.draws[0][0] as MultiMesh).mesh
	elif is_instance_valid(t.node):
		for m: MeshInstance3D in t.node.find_children("*", "MeshInstance3D", true, false):
			mesh = m.mesh
	var glass := t.xf * Transform3D(Basis.IDENTITY, Vector3(1.19, 1.05, 0.0))
	_big_burst("glass", glass, Vector3(0.05, 0.8, 0.55), 1.0, Color(0.82, 0.93, 0.95), dir * minf(speed, 8.0) * 0.5)
	for i in range(12):
		_throw("glass", Color(0.72, 0.84, 0.86), glass * Vector3(0.0, _rng.randf_range(-0.7, 0.8), _rng.randf_range(-0.5, 0.5)),
			dir * _rng.randf_range(0.4, 0.9) * maxf(speed, 2.0) + Vector3(_rng.randf_range(-1.5, 1.5), _rng.randf_range(0.5, 3.0), _rng.randf_range(-1.5, 1.5)))
	_play("glass", glass.origin, 7.0, 0.85)
	_play("clang", t.xf.origin + Vector3.UP * 1.5, 5.0, 0.62)
	if mesh == null:
		return
	var vis := MeshInstance3D.new()
	vis.name = "BentFrame"
	vis.mesh = mesh
	var m := ShaderMaterial.new()
	if _shelter_shader == null:
		_shelter_shader = Shader.new()
		_shelter_shader.code = SHELTER_SHADER
	m.shader = _shelter_shader
	var was := mesh.surface_get_material(0) as BaseMaterial3D
	if was != null:
		m.set_shader_parameter("albedo_tex", was.albedo_texture)
		m.set_shader_parameter("tint", was.albedo_color)
	var local := t.xf.basis.inverse() * dir
	m.set_shader_parameter("bend", Vector2(local.x, local.z) * clampf(0.25 + speed * 0.05, 0.25, 0.75))
	vis.material_override = m
	var body := _loosen_model("Breakaway_BusShelter", "BUS SHELTER", vis, AABB(Vector3(-1.38, 0.0, -0.84), Vector3(2.76, 2.45, 1.68)), t.xf, 210.0)
	body.linear_velocity = dir * speed * 0.55 + Vector3.UP * minf(speed * 0.12, 1.6)
	body.angular_velocity = Vector3.UP.cross(dir) * minf(0.5 + speed * 0.14, 2.4) + Vector3.UP * _rng.randf_range(-0.6, 0.6)
	_burst("sparks", t.xf.origin + Vector3.UP * 0.1, dir, Color.WHITE, 24, 6.0)


func _step_loose(delta: float) -> void:
	for l in _loose:
		var b: RigidBody3D = l["body"]
		if b.freeze:
			continue
		var age := float(l["age"]) + delta
		l["age"] = age
		if not l["armed"] and age > 0.5:                      # clear of the bumper that launched it
			l["armed"] = true
			b.collision_mask |= LAYER_VEHICLE | LAYER_PROPS
		if l["freeze"] and age > SETTLE_TIME and (b.linear_velocity.length() < 0.5 or age > SETTLE_TIME * 2.0):
			b.freeze = true


# ============================================================================== hydrant geysers

const COLUMN_SHADER: String = """
shader_type spatial;
render_mode blend_mix, cull_disabled, depth_draw_never, shadows_disabled, specular_schlick_ggx;
uniform float flow = 1.0;
uniform float core = 0.0;
varying float h;
float cell(vec2 p) { p.x = mod(p.x, 8.0); return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
float noise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(cell(i), cell(i + vec2(1.0, 0.0)), f.x), mix(cell(i + vec2(0.0, 1.0)), cell(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	h = clamp(VERTEX.y / 12.0 + 0.5, 0.0, 1.0);
	float churn = noise(vec2(UV.x * 8.0, h * 7.0 - TIME * 6.0));
	VERTEX.xz *= mix(1.0, 0.55 + 0.9 * churn, h);
	VERTEX.xz += vec2(sin(TIME * 7.0 - h * 9.0), cos(TIME * 5.7 - h * 8.0)) * 0.16 * h * h;
	VERTEX.y = h * 12.0 * flow * (0.97 + 0.03 * sin(TIME * 11.0));
}
void fragment() {
	// Foam torn into long streaks, racing upwards and slowing towards the crest
	float rise = TIME * 7.5 - h * h * 1.5;
	float streak = noise(vec2(UV.x * 8.0, h * 10.0 - rise)) * 0.6 + noise(vec2(UV.x * 16.0, h * 26.0 - rise * 2.2)) * 0.4;
	float foam = smoothstep(0.28, 0.72, streak + h * 0.28 + core * 0.15);
	float facing = abs(dot(NORMAL, VIEW));
	ALBEDO = mix(vec3(0.42, 0.72, 0.80), vec3(0.95, 0.98, 1.0), foam);
	EMISSION = ALBEDO * 0.05;
	ROUGHNESS = mix(0.08, 0.6, foam);
	SPECULAR = 0.6;
	float body = mix(0.34, 0.92, foam) * mix(0.35, 1.0, smoothstep(0.0, 0.6, facing));
	float ragged = 1.0 - smoothstep(0.70, 1.0, h + (streak - 0.5) * 0.45);
	ALPHA = clamp(body * ragged * mix(0.75, 1.0, core) * smoothstep(0.0, 0.15, flow), 0.0, 1.0);
}
"""


func _shear_hydrant(t: Target, dir: Vector3, speed: float) -> void:
	var at := t.xf.origin
	var flat := Vector3(dir.x, 0.0, dir.z)
	flat = flat.normalized() if flat.length_squared() > 1e-4 else Vector3.FORWARD
	var flange := _kit_visual("Hydrant_Flange_Broken", Vector3.ONE)
	flange.position = at + Vector3.DOWN * 0.03
	add_child(flange, true)
	_flanges.append(flange)
	var body := _loosen_model("Hydrant_Barrel", "FIRE HYDRANT", _kit_visual("Hydrant_Barrel_Flying", Vector3.ONE),
		AABB(Vector3(-0.20, 0.0, -0.20), Vector3(0.40, 0.88, 0.40)), Transform3D(t.xf.basis, at + Vector3.UP * 0.16), BARREL_KG)
	# The water throws it as much as the bumper does
	_fling(body, flat, maxf(speed * 1.1, 4.0), 5.0 + speed * 0.15)
	body.angular_velocity += Vector3(_rng.randf_range(-3, 3), _rng.randf_range(-5, 5), _rng.randf_range(-3, 3))
	_play("clang", at + Vector3.UP * 0.4, 8.0, 0.7)
	_play("pop", at, 6.0, 0.8)
	_burst("sparks", at + Vector3.UP * 0.1, flat, Color.WHITE, 24, 7.0)
	_burst("chips", at + Vector3.UP * 0.1, Vector3.UP, Color(0.66, 0.64, 0.60), 24, 5.0)
	var addr := world_data.find_nearest_street(at.x, at.z) if world_data != null else ""
	_open_geyser(at, addr)
	hydrant_sheared.emit(at, addr)


func _open_geyser(at: Vector3, addr: String) -> void:
	if get_active_geyser_count() >= MAX_GEYSERS:
		for g in _geysers:
			if g.closing < 0.0:
				_drop_geyser(g)                               # the main only has pressure for so many
				break
	var g := Geyser.new()
	g.pos = at
	g.addr = addr
	g.root = Node3D.new()
	g.root.name = "HydrantGeyser"
	g.root.position = at + Vector3.UP * 0.10
	add_child(g.root, true)
	if _column_shader == null:
		_column_shader = Shader.new()
		_column_shader.code = COLUMN_SHADER
	for core in range(2):
		var mesh := CylinderMesh.new()
		mesh.height = GEYSER_H
		mesh.bottom_radius = 0.07 if core == 1 else 0.10
		mesh.top_radius = 0.34 if core == 1 else 0.85
		mesh.radial_segments = 20
		mesh.rings = 16
		mesh.cap_top = false
		mesh.cap_bottom = false
		var m := ShaderMaterial.new()
		m.shader = _column_shader
		m.render_priority = 1 + core
		m.set_shader_parameter("core", float(core))
		m.set_shader_parameter("flow", 0.0)
		var mi := MeshInstance3D.new()
		mi.name = "Column_%d" % core
		mi.mesh = mesh
		mi.material_override = m
		mi.layers = RENDER_LAYER
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.custom_aabb = AABB(Vector3(-2, 0, -2), Vector3(4, GEYSER_H + 1.0, 4))
		g.root.add_child(mi)
		g.mats.append(m)
		g.columns.append(mi)
	# Up at 15.3 m/s (12 m high) and down again 6 - 8 m out
	g.sprays.append(_spray("Fountain", 800, 3.1, 0.0, 15.3, 9.5, -9.8, Vector2(0.075, 0.42), Color(0.86, 0.95, 1.0, 0.62), true))
	g.sprays.append(_spray("Crest", 70, 2.6, GEYSER_H * 0.86, 3.4, 75.0, -4.5, Vector2(1.5, 1.5), Color(0.93, 0.97, 1.0, 0.30), false))
	g.sprays.append(_spray("Mist", 44, 5.5, GEYSER_H * 0.55, 1.5, 180.0, -0.35, Vector2(4.2, 4.2), Color(0.90, 0.95, 1.0, 0.13), false))
	for e in g.sprays:
		g.root.add_child(e)
		e.emitting = true
	_wait_for_bake()
	if _puddle_tex.is_empty():
		for img in _puddle_imgs:
			_puddle_tex.append(ImageTexture.create_from_image(img))
	g.puddle = Decal.new()
	g.puddle.name = "Runoff"
	g.puddle.texture_albedo = _puddle_tex[0]
	g.puddle.texture_orm = _puddle_tex[1]
	g.puddle.size = Vector3(1.5, 1.6, 1.5)
	g.puddle.upper_fade = 0.02
	g.puddle.lower_fade = 0.02
	g.puddle.normal_fade = 0.4
	g.root.add_child(g.puddle)
	if sound_enabled:
		g.sound = AudioStreamPlayer3D.new()
		g.sound.name = "Roar"
		g.sound.stream = _wavs["geyser"]
		g.sound.unit_size = 11.0
		g.sound.max_distance = 170.0
		g.sound.volume_db = -60.0
		g.root.add_child(g.sound)
		if g.sound.is_inside_tree():
			g.sound.play(_rng.randf() * 2.0)
	_geysers.append(g)


func _spray(nm: String, amount: int, life: float, height: float, speed: float, spread: float, gravity: float, size: Vector2, color: Color,
		streaks: bool) -> GPUParticles3D:
	var pm := _burst_material(gravity, spread)
	pm.direction = Vector3.UP
	pm.emission_sphere_radius = 0.07 if streaks else 0.5
	pm.initial_velocity_min = speed * (0.80 if streaks else 0.3)
	pm.initial_velocity_max = speed
	pm.color = color
	var ramp := GradientTexture1D.new()
	ramp.gradient = Gradient.new()
	ramp.gradient.offsets = PackedFloat32Array([0.0, 0.12, 0.7, 1.0])
	ramp.gradient.colors = PackedColorArray([Color(1, 1, 1, 0.5 if streaks else 0.0), Color.WHITE, Color(1, 1, 1, 0.75), Color(1, 1, 1, 0)])
	pm.color_ramp = ramp
	if not streaks:
		pm.angle_min = -180.0
		pm.angle_max = 180.0
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.vertex_color_use_as_albedo = true
	m.albedo_texture = _spray_dot
	m.roughness = 0.5
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	if not streaks:
		m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		m.proximity_fade_enabled = true
		m.proximity_fade_distance = 0.8
	var q := QuadMesh.new()
	q.size = size
	q.material = m
	var e := GPUParticles3D.new()
	e.name = nm
	e.amount = amount
	e.lifetime = life
	e.randomness = 0.3
	e.process_material = pm
	e.draw_pass_1 = q
	e.position.y = height
	if streaks:
		e.transform_align = GPUParticles3D.TRANSFORM_ALIGN_Z_BILLBOARD_Y_TO_VELOCITY
	e.visibility_aabb = AABB(Vector3(-12, -height - 2.0, -12), Vector3(24, GEYSER_H + 8.0, 24))
	e.layers = RENDER_LAYER
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return e


func _step_geysers(delta: float) -> void:
	for g: Geyser in _geysers.duplicate():
		g.age += delta
		if g.closing < 0.0:
			g.flow = minf(1.0, g.flow + delta * 2.6)
		else:
			g.closing += delta
			g.flow = 1.0 - smoothstep(0.0, 1.0, g.closing / VALVE_CLOSE_TIME)
		var on := g.flow > 0.02
		for i in range(g.columns.size()):
			g.columns[i].visible = on
			g.mats[i].set_shader_parameter("flow", g.flow)
		for e in g.sprays:
			e.emitting = on
			e.amount_ratio = clampf(g.flow, 0.05, 1.0)
		if on:                                                # less pressure, lower arc
			var v := 15.3 * sqrt(g.flow)
			var pm := g.sprays[0].process_material as ParticleProcessMaterial
			if absf(pm.initial_velocity_max - v) > 0.05:
				pm.initial_velocity_min = v * 0.8
				pm.initial_velocity_max = v
			g.sprays[1].position.y = GEYSER_H * 0.86 * g.flow
			g.sprays[2].position.y = GEYSER_H * 0.55 * g.flow
		if g.sound != null:
			g.sound.volume_db = linear_to_db(maxf(g.flow, 0.001)) + 7.0
			g.sound.pitch_scale = 0.82 + 0.18 * g.flow
			if not on and g.sound.playing:
				g.sound.stop()
		var wide := 1.5 + 12.0 * (1.0 - exp(-minf(g.age, 90.0) / 9.0))
		if g.closing < 0.0 or g.closing < VALVE_CLOSE_TIME:
			g.puddle.size = Vector3(wide, 1.6, wide)
		else:
			g.puddle.modulate.a = clampf(1.0 - (g.closing - VALVE_CLOSE_TIME) / 45.0, 0.0, 1.0)
			if g.puddle.modulate.a <= 0.0:
				_drop_geyser(g)


func _drop_geyser(g: Geyser) -> void:
	_geysers.erase(g)
	g.root.queue_free()


## [E]. With the hydrant wrench in hand next to a sheared hydrant, turns the curb valve. Returns {"consumed", "msg"}; without the
## wrench nothing is consumed and "msg" says what is missing.
func interact(world_pos: Vector3, _aim_dir: Vector3, tool_id: String) -> Dictionary:
	var g := _geyser_near(world_pos, VALVE_REACH)
	if g == null:
		return {"consumed": false, "msg": ""}
	if tool_id != "hydrant_wrench":
		return {"consumed": false, "msg": "GET THE HYDRANT WRENCH TO SHUT THE CURB VALVE"}
	g.closing = 0.0
	if is_instance_valid(audio_mgr):
		audio_mgr.play_hydrant_wrench()
	return {"consumed": true, "msg": "CURB VALVE CLOSING: %s" % g.addr if not g.addr.is_empty() else "CURB VALVE CLOSING"}


func _geyser_near(p: Vector3, reach: float) -> Geyser:
	var best: Geyser = null
	for g in _geysers:
		var d := Vector2(g.pos.x - p.x, g.pos.z - p.z).length()
		if g.closing < 0.0 and d < reach and absf(g.pos.y - p.y) < 3.0:
			reach = d
			best = g
	return best


## Geysers still running with an open valve.
func get_active_geyser_count() -> int:
	var n := 0
	for g in _geysers:
		n += int(g.closing < 0.0)
	return n


func get_fallen_tree_count() -> int:
	return _trees.size()


func get_breakaway_count() -> int:
	return _loose.size()


func _physics_process(delta: float) -> void:
	if not _trees.is_empty():
		_step_trees(delta)
	if not _unarmed.is_empty():
		_step_unarmed()
	if not _loose.is_empty():
		_step_loose(delta)
	if not _geysers.is_empty():
		_step_geysers(delta)


func _clear_dynamics() -> void:
	_last_tree_segment = {}
	while not _trees.is_empty():
		_drop_tree(_trees[0])
	while not _geysers.is_empty():
		_drop_geyser(_geysers[0])
	for l in _loose:
		(l["body"] as Node).queue_free()
	for n: Node3D in _stumps + _flanges:
		n.queue_free()
	_loose.clear()
	_stumps.clear()
	_flanges.clear()
	_unarmed.clear()


# ------------------------------------------------------------------------------ their particles and sounds

func _build_big_bursts(dot: Texture2D) -> void:
	_spray_dot = dot
	for type: String in ["leaves", "glass"]:
		var leafy := type == "leaves"
		var pm := _burst_material(-2.4 if leafy else -9.8, 180.0 if leafy else 70.0)
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.initial_velocity_min = 0.6
		pm.initial_velocity_max = 5.0 if leafy else 4.5
		pm.damping_min = 1.2 if leafy else 0.0
		pm.damping_max = 2.4 if leafy else 0.2
		pm.angular_velocity_min = -420.0
		pm.angular_velocity_max = 420.0
		pm.particle_flag_rotate_y = true
		if leafy:
			pm.turbulence_enabled = true
			pm.turbulence_noise_strength = 0.8
		var m := StandardMaterial3D.new()
		m.vertex_color_use_as_albedo = true
		m.cull_mode = BaseMaterial3D.CULL_DISABLED
		m.roughness = 0.85 if leafy else 0.05
		m.metallic = 0.0 if leafy else 0.6
		var mesh := PrismMesh.new()
		mesh.size = Vector3(0.13, 0.11, 0.006) if leafy else Vector3(0.045, 0.04, 0.006)
		mesh.material = m
		var e := _emitter("Burst_" + type, pm, mesh, 4.0 if leafy else 1.5)
		e.amount = 260
		e.explosiveness = 0.85 if leafy else 0.98
		e.visibility_aabb = AABB(Vector3(-16, -16, -16), Vector3(32, 32, 32))
		_bursts[type] = e


func _big_burst(type: String, at: Transform3D, extents: Vector3, share: float, color: Color, drift: Vector3 = Vector3.ZERO) -> void:
	var e: GPUParticles3D = _bursts.get(type)
	if e == null:
		return
	var pm := e.process_material as ParticleProcessMaterial
	pm.emission_box_extents = extents
	pm.color = color
	var local := at.basis.orthonormalized().inverse() * (drift + Vector3.UP * 0.5)
	pm.direction = local.normalized()
	e.amount_ratio = share
	e.global_transform = at.orthonormalized()
	e.restart()


func _bake_v15(rng: RandomNumberGenerator) -> void:
	# Fibres letting go one by one, then the trunk
	var cracks: Array = [[0.0, 0.006, 1.0, 0.9], [0.01, 0.05, 0.7, 0.3]]
	for i in range(34):
		var u := rng.randf()
		cracks.append([0.05 + 1.5 * sqrt(u), rng.randf_range(0.003, 0.018), rng.randf_range(0.2, 0.55) + 0.45 * u, rng.randf_range(0.35, 0.9)])
	cracks.append([1.58, 0.09, 1.3, 0.3])
	_wavs["timber"] = _wav(_mix(rng, 2.2, cracks, [[96.0, 3.0, 0.20, 0.1], [131.0, 4.0, 0.16, 0.5], [70.0, 7.0, 0.8, 1.58]]))
	var crash: Array = [[0.0, 0.05, 1.3, 0.12], [0.0, 0.35, 0.7, 0.55], [0.05, 0.6, 0.35, 0.9]]
	for i in range(44):
		crash.append([0.9 * pow(rng.randf(), 1.6), rng.randf_range(0.004, 0.03), rng.randf_range(0.2, 0.7), rng.randf_range(0.4, 1.0)])
	_wavs["crown"] = _wav(_mix(rng, 2.0, crash, [[46.0, 6.0, 1.3, 0.0], [71.0, 9.0, 0.7, 0.0]]))

	# Water main: a broad roar with a hiss on top, the end folded over the start
	var n := int(2.8 * SAMPLE_RATE)
	var fold := int(0.3 * SAMPLE_RATE)
	var roar := PackedFloat32Array()
	roar.resize(n + fold)
	var a := 0.0
	var b := 0.0
	var c := 0.0
	for i in range(roar.size()):
		var white := rng.randf_range(-1.0, 1.0)
		a += (white - a) * 0.05
		b += (white - b) * 0.30
		c += (absf(white) - 0.5 - c) * 0.0008
		roar[i] = (a * 2.3 + b * 0.55 + (white - b) * 0.16) * (1.0 + c * 6.0)
	for i in range(fold):                                    # equal power: the two ends are unrelated noise
		var u := float(i) / float(fold) * PI * 0.5
		roar[i] = roar[n + i] * cos(u) + roar[i] * sin(u)
	roar.resize(n)
	var w := _wav(roar, false)
	w.loop_mode = AudioStreamWAV.LOOP_FORWARD
	w.loop_end = n
	_wavs["geyser"] = w

	# Runoff: dark wet asphalt with a ragged edge; the ORM makes it a mirror
	var fn := FastNoiseLite.new()
	fn.seed = 12
	fn.frequency = 0.022
	var size := 128
	var alb := Image.create(size, size, false, Image.FORMAT_RGBA8)
	var orm := Image.create(size, size, false, Image.FORMAT_RGBA8)
	for y in range(size):
		for x in range(size):
			var p := Vector2(x - size * 0.5 + 0.5, y - size * 0.5 + 0.5) / (size * 0.5)
			var edge := p.length() + fn.get_noise_2d(x, y) * 0.34
			var cover := 1.0 - smoothstep(0.66, 0.86, edge)
			cover *= 1.0 - smoothstep(0.90, 1.0, p.length())
			alb.set_pixel(x, y, Color(0.045, 0.055, 0.065, cover * 0.62))
			orm.set_pixel(x, y, Color(1.0, 0.04, 0.0, cover))
	alb.generate_mipmaps()
	orm.generate_mipmaps()
	_puddle_imgs = [alb, orm]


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
	_build_big_bursts(dot)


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

const CHAR_SHADER: String = """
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
"""

## V16-1B: Progressive tree trunk & limb charring from bark -> scorched brown -> matte charcoal black with pulsing orange ember fissures.
const TREE_BARK_CHAR_SHADER: String = """
shader_type spatial;
render_mode blend_mix, cull_back;
uniform sampler2D albedo_tex : source_color, hint_default_white;
uniform vec4 base_color : source_color = vec4(0.36, 0.26, 0.18, 1.0);
uniform float char_ratio : hint_range(0.0, 1.0) = 0.0;
uniform float ember_glow : hint_range(0.0, 1.0) = 0.0;
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
varying vec3 lp;
void vertex() {
	lp = VERTEX;
}
void fragment() {
	vec3 tex = texture(albedo_tex, UV).rgb * base_color.rgb;
	float n = texture(noise_vol, lp * 0.75).r;
	float fine = texture(noise_vol, lp * 3.1 + vec3(0.4, 0.2, 0.7)).r;
	float crack_n = abs(texture(noise_vol, lp * 5.2 + vec3(1.3, 0.8, 2.1)).r - 0.5);
	float fissure = 1.0 - smoothstep(0.0, 0.085, crack_n);
	float heat = clamp(char_ratio * 1.45 + (n - 0.5) * 0.45 * smoothstep(0.0, 0.2, char_ratio), 0.0, 1.4);
	float scorch = smoothstep(0.05, 0.45, heat);
	float black = smoothstep(0.38, 0.92, heat);
	vec3 col = mix(tex, tex * vec3(0.38, 0.25, 0.16), scorch);
	vec3 charcoal = vec3(0.05, 0.045, 0.04) * (0.68 + 0.55 * fine) * (1.0 - 0.55 * fissure);
	col = mix(col, charcoal, black);
	float pulse = 0.65 + 0.35 * sin(TIME * 3.2 + n * 11.0 + lp.y * 2.5);
	float hot = ember_glow * smoothstep(0.25, 0.85, char_ratio) * (1.0 - 0.90 * wetness);
	float coal_pocket = smoothstep(0.45, 0.78, fine) * black;
	vec3 glow_col = mix(vec3(1.10, 0.22, 0.02), vec3(2.45, 0.72, 0.08), clamp(hot * pulse, 0.0, 1.0));
	vec3 emit = glow_col * hot * pulse * (fissure * 2.1 + coal_pocket * 0.45);
	float rough = mix(0.86, 0.97, black);
	if (wetness > 0.01) {
		col *= mix(1.0, 0.62, wetness);
		rough = mix(rough, 0.28, wetness);
	}
	ALBEDO = col;
	ROUGHNESS = rough;
	METALLIC = 0.0;
	EMISSION = emit;
}
"""

## V16-1B: Progressive foliage yellowing -> shriveling -> charring black -> glowing burn edge -> burning away to invisible.
const TREE_FOLIAGE_CHAR_SHADER: String = """
shader_type spatial;
render_mode blend_mix, cull_disabled;
uniform sampler2D albedo_tex : source_color, hint_default_white;
uniform vec4 base_color : source_color = vec4(0.60, 0.62, 0.58, 1.0);
uniform float yellowing : hint_range(0.0, 1.0) = 0.0;
uniform float consume : hint_range(0.0, 1.0) = 0.0;
uniform float ember_glow : hint_range(0.0, 1.0) = 0.0;
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
varying vec3 lp;
void vertex() {
	lp = VERTEX;
	float shrink = clamp(yellowing * 0.08 + consume * 0.48, 0.0, 0.55);
	VERTEX.xz *= (1.0 - shrink);
	VERTEX.y -= (yellowing * 0.06 + consume * 0.35) * smoothstep(0.5, 4.0, VERTEX.y);
}
void fragment() {
	if (consume >= 0.995) {
		discard;
	}
	vec4 tex = texture(albedo_tex, UV);
	float n = texture(noise_vol, lp * 0.65 + vec3(0.2, 0.5, 0.1)).r;
	float burn_front = n - consume * 1.18 + 0.09;
	if (tex.a < 0.45 || burn_front < 0.0) {
		discard;
	}
	vec3 green = tex.rgb * base_color.rgb;
	vec3 yellow_dry = mix(green, vec3(0.52, 0.40, 0.13) * (0.75 + 0.5 * n), yellowing);
	float char_edge = 1.0 - smoothstep(0.0, 0.24, burn_front);
	float scorch_edge = 1.0 - smoothstep(0.0, 0.46, burn_front);
	vec3 col = mix(yellow_dry, vec3(0.22, 0.14, 0.07), scorch_edge * smoothstep(0.0, 0.15, consume));
	col = mix(col, vec3(0.04, 0.036, 0.032), char_edge * smoothstep(0.0, 0.10, consume));
	float rim = (1.0 - smoothstep(0.0, 0.085, burn_front)) * smoothstep(0.02, 0.15, consume) * ember_glow;
	float pulse = 0.72 + 0.28 * sin(TIME * 5.0 + n * 14.0);
	ALBEDO = col;
	ROUGHNESS = mix(0.75, 0.96, char_edge);
	EMISSION = vec3(2.5, 0.68, 0.08) * rim * pulse;
	ALPHA = tex.a;
	ALPHA_SCISSOR_THRESHOLD = 0.45;
}
"""

## V16-1B: Dark grey ash & glowing orange coal bed left beneath burnt-out trees and props.
const ASH_BED_SHADER: String = """
shader_type spatial;
render_mode blend_mix, cull_disabled, depth_draw_never, shadows_disabled;
uniform float ash_factor : hint_range(0.0, 1.0) = 0.0;
uniform float ember_glow : hint_range(0.0, 1.0) = 0.0;
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
void fragment() {
	vec2 q = UV * 2.0 - 1.0;
	float n = texture(noise_vol, vec3(q * 1.6, 0.35)).r;
	float fine = texture(noise_vol, vec3(q * 5.4, 0.72)).r;
	float r = length(q) + (n - 0.5) * 0.38;
	float mask = (1.0 - smoothstep(0.55, 0.96, r)) * ash_factor;
	if (mask < 0.01) {
		discard;
	}
	vec3 ash_col = mix(vec3(0.04, 0.038, 0.036), vec3(0.14, 0.135, 0.13), smoothstep(0.25, 0.75, fine));
	float core = 1.0 - smoothstep(0.12, 0.78, r);
	float pulse = 0.62 + 0.38 * sin(TIME * 2.4 + n * 9.0 + fine * 5.0);
	float coals = smoothstep(0.46, 0.76, fine) * core * ember_glow * (1.0 - 0.92 * wetness);
	ALBEDO = ash_col * mix(1.0, 0.55, wetness);
	ROUGHNESS = mix(0.95, 0.35, wetness);
	EMISSION = mix(vec3(1.15, 0.20, 0.02), vec3(2.35, 0.62, 0.06), coals) * coals * pulse;
	ALPHA = clamp(mask * 0.92, 0.0, 0.95);
}
"""


func _ensure_tree_burn_shaders() -> void:
	if _tree_bark_shader == null:
		_tree_bark_shader = Shader.new()
		_tree_bark_shader.code = TREE_BARK_CHAR_SHADER
	if _tree_foliage_shader == null:
		_tree_foliage_shader = Shader.new()
		_tree_foliage_shader.code = TREE_FOLIAGE_CHAR_SHADER
	if _ash_bed_shader == null:
		_ash_bed_shader = Shader.new()
		_ash_bed_shader.code = ASH_BED_SHADER


func _noise_volume() -> Texture3D:
	if _flame_mat != null:
		var v: Variant = _flame_mat.get_shader_parameter("noise_vol")
		if v is Texture3D:
			return v
	if is_instance_valid(fire_engine):
		var v2: Variant = fire_engine.get("_noise")
		if v2 is Texture3D:
			return v2
	return null


func _fallen_tree_dist(ft: FallenTree, p: Vector3) -> float:
	var a := ft.body.global_position
	var b := ft.body.global_transform * (Vector3.UP * ft.length * 0.95)
	var q := Geometry3D.get_closest_point_to_segment(p, a, b)
	return maxf(0.0, q.distance_to(p) - ft.radius)


func _setup_tree_burn_visual(f: Fire) -> void:
	_ensure_tree_burn_shaders()
	var noise := _noise_volume()
	var mi: MeshInstance3D = null
	var fir := true
	if f.fallen_tree != null and is_instance_valid(f.fallen_tree.visual):
		mi = f.fallen_tree.visual
		f.own_burn_mesh = false
		f.base_mesh_scale = f.fallen_tree.base_scale
		f.base_mesh_y = mi.position.y
		fir = f.fallen_tree.fir
	elif f.target != null and f.target.kind == "tree" and f.target.prop_id >= 0:
		var spec: Array = SPECS[_p_spec[f.target.prop_id]]
		var rec := _p_rec[f.target.prop_id]
		fir = spec[1] == "conifers"
		var s := _scale_of(spec[8], _items[_p_spec[f.target.prop_id]][rec])
		var stood := 14.0 if fir else (10.5 if _in_split("maple", rec) else (10.0 if _in_split("oak", rec) else 8.8))
		var k := s * (stood - 0.40) / (8.5 if fir else 7.2)
		# Hide the green static MultiMesh instance while we draw the progressively charring tree
		for e: Array in _draws_of(f.target):
			if is_instance_valid(e[0]):
				(e[0] as MultiMesh).set_instance_transform(int(e[1]), Transform3D(Basis.from_scale(Vector3.ZERO), (e[2] as Transform3D).origin))
		f.target.hidden_draws = true
		mi = _kit_visual("Falling_Conifer_Whole" if fir else "Falling_Deciduous_Whole", Vector3.ONE * k)
		if mi.mesh != null:
			mi.name = "BurningTree_%d" % f.id
			mi.transform = Transform3D(f.target.xf.basis * Basis.from_scale(Vector3.ONE * k), f.target.xf.origin)
			mi.layers = RENDER_LAYER
			add_child(mi)
			f.own_burn_mesh = true
			f.base_mesh_scale = Vector3.ONE * k
			f.base_mesh_y = mi.position.y
	else:
		# Synthetic/standalone tree fire (also used in headless verification)
		mi = _kit_visual("Falling_Conifer_Whole", Vector3.ONE)
		if mi.mesh != null:
			mi.name = "BurningTree_%d" % f.id
			mi.transform = f.xf
			mi.layers = RENDER_LAYER
			add_child(mi)
			f.own_burn_mesh = true
			f.base_mesh_scale = Vector3.ONE
			f.base_mesh_y = mi.position.y

	f.burn_mesh = mi
	if mi == null or mi.mesh == null:
		return
	var bark_m := ShaderMaterial.new()
	bark_m.shader = _tree_bark_shader
	if noise != null:
		bark_m.set_shader_parameter("noise_vol", noise)
	var foliage_m := ShaderMaterial.new()
	foliage_m.shader = _tree_foliage_shader
	if noise != null:
		foliage_m.set_shader_parameter("noise_vol", noise)

	for s in range(mi.mesh.get_surface_count()):
		var orig := mi.mesh.surface_get_material(s)
		var nm := "" if orig == null else orig.resource_name
		var bm := orig as BaseMaterial3D
		if nm.begins_with("V15_Needles") or nm.begins_with("V15_Leaves"):
			if bm != null:
				if bm.albedo_texture != null:
					foliage_m.set_shader_parameter("albedo_tex", bm.albedo_texture)
				foliage_m.set_shader_parameter("base_color", bm.albedo_color)
			mi.set_surface_override_material(s, foliage_m)
		else:
			if bm != null and nm.begins_with("V15_Bark"):
				if bm.albedo_texture != null:
					bark_m.set_shader_parameter("albedo_tex", bm.albedo_texture)
				bark_m.set_shader_parameter("base_color", bm.albedo_color)
			mi.set_surface_override_material(s, bark_m)
	f.bark_mat = bark_m
	f.foliage_mat = foliage_m


func _attach_ash_bed(f: Fire) -> void:
	_ensure_tree_burn_shaders()
	var q := PlaneMesh.new()
	q.size = Vector2(1.0, 1.0)
	var m := ShaderMaterial.new()
	m.shader = _ash_bed_shader
	var noise := _noise_volume()
	if noise != null:
		m.set_shader_parameter("noise_vol", noise)
	m.set_shader_parameter("ash_factor", 0.0)
	m.set_shader_parameter("ember_glow", 0.0)
	var mi := MeshInstance3D.new()
	mi.name = "AshBed_%d" % f.id
	mi.mesh = q
	mi.material_override = m
	mi.layers = RENDER_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	add_child(mi)
	f.ash_bed = mi
	f.ash_mat = m
	_align_ash_bed_to_fire(f)


func _align_ash_bed_to_fire(f: Fire) -> void:
	if not is_instance_valid(f.ash_bed):
		return
	var at := f.pos
	var yaw := 0.0
	var sx := clampf(maxf(f.half.x, f.half.z) * 3.4, 1.8, 4.6)
	var sz := sx
	if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
		var a := f.fallen_tree.body.global_position
		var b := f.fallen_tree.body.global_transform * (Vector3.UP * f.fallen_tree.length * 0.85)
		at = (a + b) * 0.5
		var flat := Vector2(b.x - a.x, b.z - a.z)
		if flat.length_squared() > 0.04:
			yaw = atan2(flat.x, flat.y)
		sx = clampf(f.fallen_tree.radius * 7.5, 2.2, 4.5)
		sz = clampf(f.fallen_tree.length * 0.95, 3.6, 12.0)
	if world_data != null:
		var gy := world_data.sample_height(at.x, at.z)
		if absf(gy - at.y) < 3.5:
			at.y = gy
	f.ash_bed.transform = Transform3D(Basis(Vector3.UP, yaw) * Basis.from_scale(Vector3(sx, 1.0, sz)), at + Vector3.UP * 0.045)


func _update_tree_burn_visual(f: Fire) -> void:
	if f.kind != "tree":
		return
	var progress := clampf(1.0 - f.fuel_remaining, 0.0, 1.0)
	var yellowing := clampf(progress / PYRO_OFFGAS_END, 0.0, 1.0)
	var consume := clampf(1.0 - f.foliage_remaining, 0.0, 1.0)
	if f.pyrolysis_stage >= PYRO_STAGE_TRUNK_CHAR:
		consume = 1.0
	var wet01 := clampf(f.wet / 1.2, 0.0, 1.0)
	if f.bark_mat != null:
		f.bark_mat.set_shader_parameter("char_ratio", f.char_ratio)
		f.bark_mat.set_shader_parameter("ember_glow", f.ember_glow)
		f.bark_mat.set_shader_parameter("wetness", wet01)
	if f.foliage_mat != null:
		f.foliage_mat.set_shader_parameter("yellowing", yellowing)
		f.foliage_mat.set_shader_parameter("consume", consume)
		f.foliage_mat.set_shader_parameter("ember_glow", f.ember_glow)
	if is_instance_valid(f.burn_mesh):
		# Stage 2-3: charred trunk visibly slims/reduces into a blackened snag/log as outer wood consumes
		var char_shrink := smoothstep(0.55, 1.0, f.char_ratio)
		var radial := lerpf(1.0, 0.78, char_shrink)
		var axial := lerpf(1.0, 0.88, char_shrink)
		f.burn_mesh.scale = Vector3(f.base_mesh_scale.x * radial, f.base_mesh_scale.y * axial, f.base_mesh_scale.z * radial)


func _update_prop_burn_scale(f: Fire) -> void:
	if f.kind in ["tree", "car"] or f.target == null or f.target.prop_id < 0 or f.target.smashed:
		return
	# Batched bushes, fences, camp tents & props visibly shrink/slump as fuel consumes
	var shrink := lerpf(1.0, 0.42, clampf(1.0 - f.fuel_remaining, 0.0, 1.0))
	var sc_vec := Vector3(lerpf(1.0, 0.72, 1.0 - f.fuel_remaining), shrink, lerpf(1.0, 0.72, 1.0 - f.fuel_remaining))
	for e: Array in _draws_of(f.target):
		if is_instance_valid(e[0]):
			var base_xf: Transform3D = e[2]
			(e[0] as MultiMesh).set_instance_transform(int(e[1]), Transform3D(base_xf.basis.scaled(sc_vec), base_xf.origin))
	f.target.hidden_draws = true


func _update_ash_bed_visual(f: Fire) -> void:
	if not is_instance_valid(f.ash_bed) or f.ash_mat == null:
		return
	f.ash_bed.visible = f.ash_bed_factor > 0.02
	f.ash_mat.set_shader_parameter("ash_factor", f.ash_bed_factor)
	f.ash_mat.set_shader_parameter("ember_glow", f.ember_glow)
	f.ash_mat.set_shader_parameter("wetness", clampf(f.wet / 1.2, 0.0, 1.0))


func _archive_tree_remnant(f: Fire) -> void:
	while _tree_remnants.size() >= MAX_TREE_REMNANTS:
		var old: Dictionary = _tree_remnants.pop_front()
		if bool(old.get("own_mesh", false)) and is_instance_valid(old.get("mesh")):
			(old["mesh"] as Node).queue_free()
		if is_instance_valid(old.get("ash_bed")):
			(old["ash_bed"] as Node).queue_free()
	_tree_remnants.append({
		"fire_id": f.id,
		"is_fallen_tree": f.fallen_tree != null,
		"label": f.label,
		"pos": f.pos,
		"half": f.half,
		"fallen_tree": f.fallen_tree,
		"fuel_remaining": f.fuel_remaining,
		"surface_temp_c": f.surface_temp_c,
		"pyrolysis_stage": f.pyrolysis_stage,
		"burn_elapsed_s": f.burn_elapsed_s,
		"burn_duration_s": f.burn_duration_s,
		"char_ratio": f.char_ratio,
		"foliage_remaining": f.foliage_remaining,
		"ember_glow": f.ember_glow,
		"ash_bed_factor": f.ash_bed_factor,
		"burnt_out": f.burnt_out,
		"extinguished_by_water": f.extinguished_by_water,
		"mesh": f.burn_mesh,
		"own_mesh": f.own_burn_mesh,
		"bark_mat": f.bark_mat,
		"ash_bed": f.ash_bed,
		"ash_mat": f.ash_mat,
		"wisp_debt": 0.0,
	})
	# Hand ownership of meshes to remnant record so _end_fire() does not free them
	f.own_burn_mesh = false
	f.burn_mesh = null
	f.ash_bed = null


func _archive_ash_remnant(f: Fire) -> void:
	while _tree_remnants.size() >= MAX_TREE_REMNANTS:
		var old: Dictionary = _tree_remnants.pop_front()
		if bool(old.get("own_mesh", false)) and is_instance_valid(old.get("mesh")):
			(old["mesh"] as Node).queue_free()
		if is_instance_valid(old.get("ash_bed")):
			(old["ash_bed"] as Node).queue_free()
	_tree_remnants.append({
		"fire_id": f.id,
		"is_fallen_tree": false,
		"label": f.label,
		"pos": f.pos,
		"half": f.half,
		"fallen_tree": null,
		"fuel_remaining": 0.0,
		"surface_temp_c": f.surface_temp_c,
		"pyrolysis_stage": PYRO_STAGE_ASH_BED,
		"burn_elapsed_s": f.burn_elapsed_s,
		"burn_duration_s": f.burn_duration_s,
		"char_ratio": 1.0,
		"foliage_remaining": 0.0,
		"ember_glow": f.ember_glow,
		"ash_bed_factor": f.ash_bed_factor,
		"burnt_out": true,
		"extinguished_by_water": f.extinguished_by_water,
		"mesh": null,
		"own_mesh": false,
		"bark_mat": null,
		"ash_bed": f.ash_bed,
		"ash_mat": f.ash_mat,
		"wisp_debt": 0.0,
	})
	f.ash_bed = null


func _step_tree_remnants(delta: float) -> void:
	for rem: Dictionary in _tree_remnants:
		var glow := float(rem["ember_glow"])
		var temp := float(rem["surface_temp_c"])
		if glow > 0.001:
			glow = maxf(0.0, glow - delta * 0.028)
			rem["ember_glow"] = glow
			if rem["bark_mat"] is ShaderMaterial:
				(rem["bark_mat"] as ShaderMaterial).set_shader_parameter("ember_glow", glow)
			if rem["ash_mat"] is ShaderMaterial:
				(rem["ash_mat"] as ShaderMaterial).set_shader_parameter("ember_glow", glow)
		if temp > 24.0:
			temp = maxf(20.0, lerpf(temp, 20.0, clampf(delta * 0.06, 0.0, 1.0)))
			rem["surface_temp_c"] = temp
		if glow > 0.05 and not bool(rem["extinguished_by_water"]):
			rem["wisp_debt"] = float(rem["wisp_debt"]) + delta * glow * 1.1
			if float(rem["wisp_debt"]) >= 1.0:
				rem["wisp_debt"] = float(rem["wisp_debt"]) - 1.0
				_emit_dying_wisp(rem["pos"] as Vector3, rem["half"] as Vector3, rem.get("fallen_tree") as FallenTree)


func _clear_tree_remnants() -> void:
	for rem: Dictionary in _tree_remnants:
		if bool(rem.get("own_mesh", false)) and is_instance_valid(rem.get("mesh")):
			(rem["mesh"] as Node).queue_free()
		if is_instance_valid(rem.get("ash_bed")):
			(rem["ash_bed"] as Node).queue_free()
	_tree_remnants.clear()


func _emit_rising_embers(f: Fire) -> void:
	if _ember_emitters.is_empty():
		return
	var e := _ember_emitters[_ember_i]
	_ember_i = (_ember_i + 1) % _ember_emitters.size()
	var at := f.pos + Vector3.UP * minf(f.half.y * 0.45, 2.2)
	if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
		at = f.fallen_tree.body.global_transform * (Vector3.UP * f.fallen_tree.length * _rng.randf_range(0.2, 0.85))
	var pm := e.process_material as ParticleProcessMaterial
	var drift := _wind_xz * 0.68 + Vector3.UP * (2.5 + maxf(_wind.y, 0.0))
	pm.direction = drift.normalized()
	pm.gravity = Vector3(_wind_xz.x * 0.42, 1.35 + clampf(_wind.y * 0.3, -0.3, 0.9), _wind_xz.z * 0.42)
	pm.initial_velocity_min = 1.6 + _wind_speed_mps * 0.22
	pm.initial_velocity_max = 3.8 + _wind_speed_mps * 0.62
	e.amount_ratio = clampf(0.35 + 0.65 * f.intensity, 0.25, 1.0)
	e.global_position = at
	e.restart()


func _emit_dying_wisp(pos: Vector3, half: Vector3, ft: FallenTree) -> void:
	var at := pos + Vector3(_rng.randf_range(-0.6, 0.6), 0.25, _rng.randf_range(-0.6, 0.6))
	if ft != null and is_instance_valid(ft.body):
		at = ft.body.global_transform * (Vector3.UP * ft.length * _rng.randf_range(0.15, 0.80)) + Vector3.UP * 0.25
	elif half.y > 0.5:
		at.y += _rng.randf_range(0.1, minf(half.y * 0.5, 1.8))
	_steam_puff(at, Vector3(_rng.randf_range(-0.2, 0.2), _rng.randf_range(0.55, 1.15), _rng.randf_range(-0.2, 0.2)),
		_rng.randf_range(2.0, 3.2), 0.22, 0.95)


# ============================================================================== real thermal hazard wiring

func _closest_fire_point(f: Fire, target_pos: Vector3) -> Vector3:
	if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
		var a := f.fallen_tree.body.global_position
		var b := f.fallen_tree.body.global_transform * (Vector3.UP * f.fallen_tree.length * 0.95)
		return Geometry3D.get_closest_point_to_segment(target_pos, a, b)
	var base := f.pos
	var top := f.pos + Vector3.UP * clampf(f.half.y * 0.85, 0.6, 4.5)
	return Geometry3D.get_closest_point_to_segment(target_pos, base, top)


func _step_thermal_hazards(delta: float) -> void:
	if _fires.is_empty() or delta <= 0.0:
		return
	var has_player := is_instance_valid(_player)
	var player_pos := ((_player.global_position if _player.is_inside_tree() else _player.position) + Vector3.UP * 1.0) if has_player else Vector3.ZERO
	var has_engine9 := is_instance_valid(_engine9)
	var has_vcrash := is_instance_valid(_vehicle_crash) and _vehicle_crash.has_method("apply_fire_damage_near")
	var player_flux_total := 0.0
	var player_direct := false
	var player_max_temp := 20.0
	var player_src := Vector3.ZERO
	var e9_flux_total := 0.0
	var e9_direct := false
	var e9_max_temp := 20.0
	var e9_src := Vector3.ZERO
	var e9_points: Array[Vector3] = []
	if has_engine9:
		var exf := _engine9.global_transform if _engine9.is_inside_tree() else _engine9.transform
		var ep := exf.origin + Vector3.UP * 1.1
		var efwd := -exf.basis.z
		e9_points = [ep, ep + efwd * 3.6, ep - efwd * 3.6]

	for f in _fires:
		# Active flaming stages (Stage 1-2) emit intense radiant heat flux & direct flame contact
		var active_stage := f.pyrolysis_stage in [PYRO_STAGE_FOLIAGE, PYRO_STAGE_TRUNK_CHAR] or f.kind == "car"
		if not active_stage or f.intensity <= 0.05:
			f.last_radiant_flux_1m = 0.0
			continue
		var peak_hrr: float = float(FIRE_PEAK_HRR_KW.get(f.kind, 600.0))
		var stage_scale := 1.0 if f.pyrolysis_stage == PYRO_STAGE_FOLIAGE else 0.78
		var hrr_kw := peak_hrr * f.intensity * stage_scale
		f.last_radiant_flux_1m = (THERMAL_RADIANT_FRACTION * hrr_kw) / (4.0 * PI)
		var contact_r := (f.fallen_tree.radius + 1.45 if f.fallen_tree != null else clampf(maxf(f.half.x, f.half.z) + 1.15, 1.3, 2.5)) * clampf(0.55 + 0.45 * f.intensity, 0.55, 1.0)

		if has_player:
			var cp := _closest_fire_point(f, player_pos)
			var dist := cp.distance_to(player_pos)
			if dist < 14.0:
				var r_eff := maxf(dist, 0.75)
				var q := (THERMAL_RADIANT_FRACTION * hrr_kw) / (4.0 * PI * r_eff * r_eff)
				var direct := dist <= contact_r
				if direct:
					q += 18.0 * f.intensity
					player_direct = true
				if q > player_flux_total:
					player_src = cp
				player_flux_total += q
				player_max_temp = maxf(player_max_temp, lerpf(20.0, f.surface_temp_c, clampf(1.0 - dist / 10.0, 0.0, 1.0)))

		if has_engine9:
			var best_d := INF
			var best_cp := f.pos
			for pt in e9_points:
				var cp := _closest_fire_point(f, pt)
				var d := maxf(0.0, cp.distance_to(pt) - 1.25)  # account for Engine 9 hull half-width
				if d < best_d:
					best_d = d
					best_cp = cp
			if best_d < 14.0:
				var r_eff := maxf(best_d, 0.75)
				var q := (THERMAL_RADIANT_FRACTION * hrr_kw) / (4.0 * PI * r_eff * r_eff)
				var direct := best_d <= contact_r
				if direct:
					q += 20.0 * f.intensity
					e9_direct = true
				if q > e9_flux_total:
					e9_src = best_cp
				e9_flux_total += q
				e9_max_temp = maxf(e9_max_temp, lerpf(20.0, f.surface_temp_c, clampf(1.0 - best_d / 10.0, 0.0, 1.0)))

		if has_vcrash:
			var rad := 7.0 if f.fallen_tree == null else clampf(f.fallen_tree.length * 0.6 + 4.0, 7.0, 13.0)
			_call_thermal_method(_vehicle_crash, "apply_fire_damage_near", {
				"pos": f.pos, "flux": f.last_radiant_flux_1m, "temp": f.surface_temp_c,
				"hrr": hrr_kw, "radius": rad, "direct": true, "intensity": f.intensity,
				"delta": delta, "source": f.kind,
			})

	if has_player and (player_flux_total >= 1.5 or player_direct):
		if _player.has_method("apply_thermal_exposure"):
			_call_thermal_method(_player, "apply_thermal_exposure", {
				"pos": player_src, "flux": player_flux_total, "temp": player_max_temp,
				"direct": player_direct, "intensity": clampf(player_flux_total / 25.0, 0.0, 1.0),
				"delta": delta, "source": "world_fire",
			})
		elif "smoke_state" in _player:
			var ss: Dictionary = _player.get("smoke_state")
			if typeof(ss) == TYPE_DICTIONARY:
				var stress_gain := clampf(player_flux_total * 0.018 + (0.28 if player_direct else 0.0), 0.0, 1.0) * delta
				ss["thermal_stress"] = clampf(float(ss.get("thermal_stress", 0.0)) + stress_gain, 0.0, 1.0)

	if has_engine9 and (e9_flux_total >= 2.5 or e9_direct) and _engine9.has_method("apply_fire_damage"):
		_call_thermal_method(_engine9, "apply_fire_damage", {
			"pos": e9_src, "flux": e9_flux_total, "temp": e9_max_temp,
			"direct": e9_direct, "intensity": clampf(e9_flux_total / 25.0, 0.0, 1.0),
			"delta": delta, "source": "world_fire",
		})


## Signature-safe dynamic dispatcher so thermal hazard wiring stays compatible across sibling systems.
func _call_thermal_method(obj: Object, method_name: String, ctx: Dictionary) -> void:
	if obj == null or not is_instance_valid(obj) or not obj.has_method(method_name):
		return
	var cache_key := "%d:%s" % [obj.get_instance_id(), method_name]
	var sig: Array = _method_sig_cache.get(cache_key, [])
	if sig.is_empty():
		for m: Dictionary in obj.get_method_list():
			if str(m.get("name", "")) == method_name:
				sig = m.get("args", [])
				break
		_method_sig_cache[cache_key] = sig
	var argv: Array = []
	for a: Dictionary in sig:
		var aname := str(a.get("name", "")).to_lower()
		var atype := int(a.get("type", TYPE_NIL))
		if atype == TYPE_VECTOR3 or "pos" in aname or "origin" in aname:
			argv.append(ctx["pos"])
		elif atype == TYPE_BOOL or "direct" in aname or "flame" in aname or "contact" in aname:
			argv.append(bool(ctx["direct"]))
		elif atype == TYPE_STRING or "source" in aname or "kind" in aname or "cause" in aname:
			argv.append(str(ctx.get("source", "world_fire")))
		elif aname == "dt" or "delta" in aname:
			argv.append(float(ctx["delta"]))
		elif "temp" in aname:
			argv.append(float(ctx["temp"]))
		elif "rad" in aname or "range" in aname or "dist" in aname:
			argv.append(float(ctx.get("radius", 6.5)))
		elif "hrr" in aname:
			argv.append(float(ctx.get("hrr", 900.0)))
		elif "intens" in aname:
			argv.append(float(ctx["intensity"]))
		else:
			argv.append(float(ctx["flux"]))
	obj.callv(method_name, argv)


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
	_pyro_smoke_mat = make.call(1, 2, 1)
	_pyro_smoke_mat.set_shader_parameter("slots", SMOKE_SLOTS)
	_pyro_smoke_mat.set_shader_parameter("life", 7.5)
	_pyro_smoke_mat.set_shader_parameter("rise", Vector3(1.05, 4.6, 2.8))
	_pyro_smoke_mat.set_shader_parameter("puff_size", Vector3(0.45, 2.9, 0.78))
	_pyro_smoke_mat.set_shader_parameter("opacity", 0.80)
	_pyro_smoke_mat.set_shader_parameter("smoke_rgb", Vector3(0.68, 0.62, 0.49))
	_pyro_smoke_mat.set_shader_parameter("wood_smoke_ratio", 0.35)
	_pyro_smoke_mat.set_shader_parameter("soft_m", 0.5)

	var card := QuadMesh.new()
	card.size = Vector2.ONE
	card.center_offset = Vector3(0.0, 0.5, 0.0)
	var puff := QuadMesh.new()
	puff.size = Vector2.ONE
	_flames = _fire_mesh("WorldFire_Flames", MAX_FIRES * FLAMES_PER_FIRE, _flame_mat, card)
	_smoke = [_fire_mesh("WorldFire_BlackSmoke", MAX_FIRES * SMOKE_SLOTS, _smoke_mats[0], puff),
		_fire_mesh("WorldFire_GreySmoke", MAX_FIRES * SMOKE_SLOTS, _smoke_mats[1], puff)]
	_pyro_smoke = _fire_mesh("WorldFire_PyrolysisSmoke", MAX_FIRES * SMOKE_SLOTS, _pyro_smoke_mat, puff)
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
	_ensure_tree_burn_shaders()
	_clear_glass = StandardMaterial3D.new()
	_clear_glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
	_clear_glass.alpha_scissor_threshold = 0.5
	_clear_glass.albedo_color = Color(0.0, 0.0, 0.0, 0.0)

	# Pooled rising glowing orange embers shed by burning trees and wood props
	var eg := Gradient.new()
	eg.offsets = PackedFloat32Array([0.0, 0.5, 1.0])
	eg.colors = PackedColorArray([Color(1.0, 0.92, 0.55, 1.0), Color(1.0, 0.42, 0.08, 0.85), Color(0.6, 0.12, 0.02, 0.0)])
	var edot := GradientTexture2D.new()
	edot.gradient = eg
	edot.fill = GradientTexture2D.FILL_RADIAL
	edot.fill_from = Vector2(0.5, 0.5)
	edot.fill_to = Vector2(0.5, 0.0)
	edot.width = 24
	edot.height = 24
	var emat := StandardMaterial3D.new()
	emat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	emat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	emat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	emat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	emat.vertex_color_use_as_albedo = true
	emat.albedo_texture = edot
	emat.albedo_color = Color(3.6, 1.45, 0.25)
	var equad := QuadMesh.new()
	equad.size = Vector2(0.055, 0.055)
	equad.material = emat
	for i in range(2):
		var pm := _burst_material(1.35, 48.0)
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.emission_box_extents = Vector3(1.1, 0.7, 1.1)
		pm.turbulence_enabled = true
		pm.turbulence_noise_strength = 1.4
		pm.damping_min = 0.2
		pm.damping_max = 0.7
		var em := _emitter("WorldFire_Embers_%d" % i, pm, equad, 2.6)
		em.amount = 36
		em.explosiveness = 0.45
		em.visibility_aabb = AABB(Vector3(-8, -2, -8), Vector3(16, 16, 16))
		_ember_emitters.append(em)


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
	var mats: Array[ShaderMaterial] = [_flame_mat, _smoke_mats[0], _smoke_mats[1], _steam_mat]
	if _pyro_smoke_mat != null:
		mats.append(_pyro_smoke_mat)
	for m: ShaderMaterial in mats:
		m.set_shader_parameter("wind", _wind_xz)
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
	var pyro_count := 0
	var bounds := AABB()
	var has_bounds := false
	for fi in range(_fires.size()):
		var f := _fires[fi]
		var box := AABB(f.pos, Vector3.ZERO)
		bounds = box if not has_bounds else bounds.merge(box)
		has_bounds = true
		var size := pow(clampf(f.intensity, 0.0, 1.0), 0.6)
		var tall: float = f.prof[2]
		# Stage 2 progressive flame height drop as fuel depletes; Stage 3 open flames die out cleanly
		var stage_h_scale := 1.0
		if f.kind != "car":
			match f.pyrolysis_stage:
				PYRO_STAGE_OFFGAS:
					stage_h_scale = 0.25
				PYRO_STAGE_FOLIAGE:
					stage_h_scale = 1.05
				PYRO_STAGE_TRUNK_CHAR:
					var s2 := clampf((1.0 - f.fuel_remaining - PYRO_FOLIAGE_END) / (PYRO_CHAR_END - PYRO_FOLIAGE_END), 0.0, 1.0)
					stage_h_scale = lerpf(0.85, 0.28, s2)
				_:
					stage_h_scale = 0.0 if f.fuel_remaining <= PYRO_FLAME_OUT_FUEL else 0.18

		if f.intensity > 0.03 and stage_h_scale > 0.01:
			for k in range(FLAMES_PER_FIRE):
				var h1 := fposmod(sin(f.seed_f * 7.1 + float(k) * 12.9898) * 43758.5453, 1.0)
				var h2 := fposmod(sin(f.seed_f * 3.3 + float(k) * 78.233) * 24634.6345, 1.0)
				var local := Vector3((h1 * 2.0 - 1.0) * f.half.x * 0.8, 0.0, (h2 * 2.0 - 1.0) * f.half.z * 0.8)
				var w := clampf(tall * 0.62 * lerpf(0.55, 1.0, stage_h_scale), 0.55, 2.4)
				var strength := size * (0.72 + 0.28 * h2)
				var floating := 0.0
				var p := f.xf * local
				match f.kind:
					"car":
						if k < 4:                             # engine bay
							local = Vector3((h1 * 2.0 - 1.0) * 0.6, f.half.y * 0.48, -f.half.z * (0.45 + 0.4 * h2))
							floating = 2.0
						elif k < 6:                           # cabin, out of the broken windows
							local = Vector3((-1.0 if k == 4 else 1.0) * f.half.x * 0.7, f.half.y * 0.55, (h2 - 0.5) * 1.2)
							floating = 2.0
							strength *= clampf(f.age / 20.0, 0.0, 1.0)
						p = f.xf * local
					"tree":
						if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
							# Flames lick along the fallen trunk and into the burning crown
							var u := (float(k) + 0.5) / float(FLAMES_PER_FIRE)
							var along := f.fallen_tree.length * lerpf(0.12, 0.86 if f.pyrolysis_stage == PYRO_STAGE_FOLIAGE else 0.72, u)
							var side_r := f.fallen_tree.radius * (2.6 if f.pyrolysis_stage == PYRO_STAGE_FOLIAGE else 1.2)
							var trunk_pt := f.fallen_tree.body.global_transform * Vector3((h1 - 0.5) * side_r, along, (h2 - 0.5) * side_r)
							p = trunk_pt + Vector3.UP * 0.12
							floating = 0.0
						else:
							# Standing tree: Stage 1 roars through crown; Stage 2 drops to trunk & limbs
							var spread_r := 2.4 if f.pyrolysis_stage == PYRO_STAGE_FOLIAGE else 0.95
							local = Vector3((h1 - 0.5) * spread_r, f.half.y * (0.12 + 0.95 * float(k) / FLAMES_PER_FIRE), (h2 - 0.5) * spread_r) if k > 1 else Vector3.ZERO
							floating = 2.0 if k > 1 else 0.0
							p = f.xf * local
					"fence", "bush":
						local.y = f.half.y * 0.45 * h2 * clampf(f.fuel_remaining + 0.2, 0.2, 1.0)
						p = f.xf * local
				if strength < 0.03:
					continue
				var o := n * 16
				var h := tall * stage_h_scale * size * (0.65 + 0.5 * h1)
				var wind_lean := _wind_xz * clampf(0.032 * h, 0.0, 0.42)
				p += Vector3(wind_lean.x, 0.0, wind_lean.z)
				_flame_buf[o] = w; _flame_buf[o + 1] = 0.0; _flame_buf[o + 2] = 0.0; _flame_buf[o + 3] = p.x
				_flame_buf[o + 4] = 0.0; _flame_buf[o + 5] = h; _flame_buf[o + 6] = 0.0; _flame_buf[o + 7] = p.y
				_flame_buf[o + 8] = 0.0; _flame_buf[o + 9] = 0.0; _flame_buf[o + 10] = w; _flame_buf[o + 11] = p.z
				_flame_buf[o + 12] = h1 * 20.0 + float(k); _flame_buf[o + 13] = strength + floating; _flame_buf[o + 14] = 0.0; _flame_buf[o + 15] = 0.0
				n += 1

		# Stage 0: thick white-tan pyrolysis off-gassing BEFORE flames erupt! Stage 3: faint dying wisps.
		if f.kind != "car" and f.pyrolysis_stage == PYRO_STAGE_OFFGAS and _pyro_smoke != null:
			var pmm := _pyro_smoke.multimesh
			var p_str := lerpf(0.45, 0.95, clampf((1.0 - f.fuel_remaining) / PYRO_OFFGAS_END, 0.0, 1.0))
			var psrc := Transform3D(Basis.IDENTITY, f.pos + Vector3.UP * (0.5 if f.fallen_tree != null else minf(f.half.y, 3.0) * 0.45))
			for k in range(SMOKE_SLOTS):
				pmm.set_instance_transform(pyro_count, psrc)
				pmm.set_instance_custom_data(pyro_count, Color(float(k), float(f.id % 64) * 0.137, p_str, 0.72 + 0.25 * f.reach()))
				pyro_count += 1
		elif f.kind != "car" and f.pyrolysis_stage == PYRO_STAGE_ASH_BED and _pyro_smoke != null:
			var pmm := _pyro_smoke.multimesh
			var p_str := clampf(f.ember_glow * 0.35, 0.05, 0.30)
			var psrc := Transform3D(Basis.IDENTITY, f.pos + Vector3.UP * 0.35)
			for k in range(SMOKE_SLOTS):
				pmm.set_instance_transform(pyro_count, psrc)
				pmm.set_instance_custom_data(pyro_count, Color(float(k), float(f.id % 64) * 0.137, p_str, 0.45))
				pyro_count += 1
		else:
			# Active flaming smoke: black soot for cars/plastics/Stage 1 crown fire, dark grey for Stage 2 char
			var si := 0 if (float(f.prof[3]) > 0.5 or (f.kind == "tree" and f.pyrolysis_stage == PYRO_STAGE_FOLIAGE)) else 1
			var mm := _smoke[si].multimesh
			var src := Transform3D(Basis.IDENTITY, f.pos + Vector3.UP * (minf(f.half.y, 3.0) * 0.5 + tall * stage_h_scale * size * 0.45))
			if f.fallen_tree != null and is_instance_valid(f.fallen_tree.body):
				src.origin = f.pos + Vector3.UP * (0.8 + tall * stage_h_scale * size * 0.35)
			elif f.kind == "car":
				src.origin = f.xf * Vector3(0.0, f.half.y * 0.6, -f.half.z * 0.4) + Vector3.UP * tall * size * 0.4
			for k in range(SMOKE_SLOTS):
				mm.set_instance_transform(counts[si], src)
				mm.set_instance_custom_data(counts[si], Color(float(k), float(f.id % 64) * 0.137, maxf(size, 0.25), 0.75 + 0.3 * f.reach()))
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
	if _pyro_smoke != null:
		_pyro_smoke.visible = pyro_count > 0
		_pyro_smoke.multimesh.visible_instance_count = pyro_count
		if pyro_count > 0:
			_pyro_smoke.custom_aabb = bounds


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
			var glow_mats: Array[ShaderMaterial] = [_smoke_mats[0], _smoke_mats[1], _steam_mat]
			if _pyro_smoke_mat != null:
				glow_mats.append(_pyro_smoke_mat)
			for m: ShaderMaterial in glow_mats:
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
			var base_e := maxf(3.6 * f.intensity, 0.45 * f.ember_glow)
			l.light_energy = base_e * (0.82 + 0.12 * sin(t) + 0.10 * sin(t * 2.7 + 1.0))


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
	_bake_v15(rng)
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
