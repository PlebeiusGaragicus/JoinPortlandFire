class_name PNWStreetMicrodetail
extends Node3D
## V15H / WAVE 8B — Pacific Northwest Street Surface Storytelling, 10-School Crosswalk Network,
## Expanded PBOT Neighborhood Greenways & Asphalt Speed Humps
## (Godot 4.8 Metal 4.0 Forward+ & Compatibility safe, <= 12 draw calls, 0 shadow casters, setup < 220 ms)
##
## Dresses the Station 9 / FMA 09 4 km x 4 km street network with GPU-instanced surface storytelling:
##   0. PBOT Emerald-Green Bike Boxes & Sharrow Lanes (core arterials + 6 full Neighborhood Greenways!)
##   1. Glossy Tarred Asphalt Crack-Seals & PBOT Rectangular Utility Trench Repair Patches (~260-330)
##   2. Cast-Iron Curb Storm-Drain Catch-Basin Grates w/ damp runoff halos (~170-210 along gutters)
##   3. Clustered Fallen PNW Bigleaf Maple Leaves & Damp Sidewalk-Joint Moss (~680-820 along curbs/sidewalks/trees)
##   4. Wave 8B High-Visibility Fluorescent-Yellow Continental School Crosswalks, SCHOOL/XING Pavement
##      Legends & MUTCD S1-1 School-Zone Curb Signs fronting ALL 10 Wave 3D FMA 09 public schools!
##   5. Wave 8B Sculpted 3D PBOT Asphalt Speed Humps w/ White Directional Chevron Arrows along FMA 09's
##      iconic Neighborhood Greenways (SE Salmon, SE Lincoln/Harrison, SE Ankeny, SE 30th, SE 41st, SE 52nd)!
##
## Usage (main.gd):
##   var street_microdetail := PNWStreetMicrodetail.new()
##   add_child(street_microdetail)
##   street_microdetail.setup(world_data, weather_ctrl, v5_inst)

const SHADER_PATH: String = "res://shaders/pnw_asphalt_decal_v15.gdshader"
const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"

const LAYER_WORLD: int = 1
const WEATHER_SYNC_INTERVAL_S: float = 0.5
const VIS_CULL_CORE_M: float = 160.0
const VIS_CULL_CORRIDOR_M: float = 168.0
const VIS_CULL_OUTER_M: float = 180.0
const VIS_CULL_SCHOOL_M: float = 195.0
const VIS_FADE_MARGIN_M: float = 16.0

# Core SE Portland coverage window (Station 9, Chavez, Hawthorne, Belmont, Division & cross-streets)
const CORE_XMIN: float = -445.0
const CORE_XMAX: float = 265.0
const CORE_ZMIN: float = -705.0
const CORE_ZMAX: float = 705.0

# Full 4 km x 4 km FMA 09 building-exclusion indexing window (covers all 10 schools & 6 greenways)
const FMA_XMIN: float = -1900.0
const FMA_XMAX: float = 1720.0
const FMA_ZMIN: float = -2200.0
const FMA_ZMAX: float = 1950.0

const BLDG_CELL_M: float = 28.0
const DEDUPE_CELL_M: float = 16.0
const BLDG_MARGIN_M: float = 0.55
const HERO_ROAD_MARGIN_M: float = 0.65
const HERO_GUTTER_MARGIN_M: float = 0.90
const HERO_PLAZA_MARGIN_M: float = 2.45        # Keeps sidewalk moss & leaf drifts strictly off hero plazas, stairs & doorways!
const HERO_SIGN_MARGIN_M: float = 0.85

# Curated Eastside Portland food cart pod pads (keep tree-well leaves & sidewalk moss off pod courtyards!)
const FOOD_CART_POD_RECTS: Array[Rect2] = [
	Rect2(-757.8, -149.2, 11.6, 21.4),         # Hawthorne Cart Pod (SE 32nd & Hawthorne)
	Rect2(-189.2,  625.0, 17.4, 18.2),         # Division Night Market Pod (SE 37th & Division)
]

# Surface lift constants (strictly flat & cleanly above visible asphalt / gutter / sidewalk!)
const LIFT_SCHOOL_CROSSWALK_M: float = 0.018   # Wave 8B: exact +0.018 m above probed real asphalt!
const LIFT_GREENWAY_SHARROW_M: float = 0.022
const LIFT_BIKE_BOX_M: float = 0.030
const LIFT_TAR_CRACK_M: float = 0.024
const LIFT_UTILITY_PATCH_M: float = 0.025
const LIFT_STORM_DRAIN_M: float = 0.026
const LIFT_MAPLE_LEAVES_M: float = 0.027
const LIFT_SIDEWALK_MOSS_M: float = 0.026

# Mode IDs encoded into INSTANCE_CUSTOM.x (shared pnw_asphalt_decal_v15.gdshader)
const MODE_BIKE_BOX: float = 0.0
const MODE_TAR_PATCH: float = 1.0
const MODE_STORM_DRAIN: float = 2.0
const MODE_LEAF_MOSS: float = 3.0

# Mode IDs encoded into INSTANCE_CUSTOM.x (Wave 8B school crosswalk/legend decal shader)
const SCHOOL_MODE_BAR: float = 0.0
const SCHOOL_MODE_WORD_SCHOOL: float = 1.0
const SCHOOL_MODE_WORD_XING: float = 2.0

# Target instance caps
const MAX_BIKE_BOXES: int = 30
const MAX_GREENWAY_BIKE_BOXES: int = 44
const MAX_GREENWAY_SHARROWS: int = 265
const MAX_SPEED_HUMPS: int = 120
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

# Wave 8B: OSM & roads_v7_seamless.glb verified school-zone crossings fronting ALL 10 Wave 3D FMA 09 public schools!
# Format: {"school": String, "label": String, "cx": float, "cz": float, "dx": float, "dz": float, "hw": String, "leg_mode": int}
# leg_mode: 1 = place SCHOOL/XING upstream along +dir approach, -1 = along -dir approach, 2 = both approaches (when clear of intersections)
const SCHOOL_CROSSWALK_SPECS: Array[Dictionary] = [
	# 1. Sunnyside Environmental School (3421 SE Salmon St, X~-512, Z~-455)
	{"school": "sunnyside",   "label": "SE 34th @ Salmon",      "cx": -565.3, "cz": -418.0, "dx":  0.004, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	{"school": "sunnyside",   "label": "SE Salmon @ 34th",      "cx": -554.0, "cz": -408.3, "dx":  1.000, "dz":  0.005, "hw": "residential", "leg_mode":  1},
	{"school": "sunnyside",   "label": "SE 34th @ Taylor",      "cx": -564.9, "cz": -475.5, "dx": -0.005, "dz":  1.000, "hw": "residential", "leg_mode":  1},
	# 2. Richmond Elementary (2276 SE 41st Ave, X~190, Z~450)
	{"school": "richmond",    "label": "SE 41st @ Sherman",     "cx":  155.4, "cz":  485.0, "dx": -0.018, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	{"school": "richmond",    "label": "SE 41st @ Grant Ct",    "cx":  154.4, "cz":  430.5, "dx":  0.018, "dz":  1.000, "hw": "residential", "leg_mode":  1},
	{"school": "richmond",    "label": "SE 41st @ Lincoln",     "cx":  153.1, "cz":  298.5, "dx":  0.024, "dz":  1.000, "hw": "residential", "leg_mode":  1},
	# 3. Glencoe Elementary (825 SE 51st Ave, X~888, Z~-725)
	{"school": "glencoe",     "label": "SE Belmont @ 51st",     "cx":  921.0, "cz": -656.8, "dx": -1.000, "dz":  0.000, "hw": "tertiary",    "leg_mode":  1},
	{"school": "glencoe",     "label": "SE 51st @ Belmont",     "cx":  933.0, "cz": -668.5, "dx": -0.004, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	{"school": "glencoe",     "label": "SE Belmont @ 50th",     "cx":  879.0, "cz": -656.9, "dx":  1.000, "dz":  0.013, "hw": "tertiary",    "leg_mode":  1},
	# 4. Franklin High School (5405 SE Woodward St, X~1205, Z~940)
	{"school": "franklin",    "label": "SE 52nd @ Woodward",    "cx": 1040.3, "cz":  995.0, "dx":  0.008, "dz": -1.000, "hw": "tertiary",    "leg_mode":  1},
	{"school": "franklin",    "label": "SE Woodward @ 54th",    "cx": 1181.5, "cz": 1024.7, "dx": -1.000, "dz": -0.003, "hw": "residential", "leg_mode":  1},
	{"school": "franklin",    "label": "SE 52nd @ Division",    "cx": 1043.5, "cz":  605.5, "dx": -0.001, "dz":  1.000, "hw": "tertiary",    "leg_mode":  1},
	{"school": "franklin",    "label": "SE Division @ 52nd",    "cx": 1056.5, "cz":  591.7, "dx":  1.000, "dz":  0.001, "hw": "secondary",   "leg_mode":  1},
	# 5. Mt. Tabor Middle School (5800 SE Ash St, X~1433, Z~-1150)
	{"school": "mt_tabor",    "label": "SE Ash @ 58th",         "cx": 1414.5, "cz": -1222.8, "dx": -1.000, "dz":  0.004, "hw": "residential", "leg_mode":  1},
	{"school": "mt_tabor",    "label": "SE 57th @ Ash",         "cx": 1356.8, "cz": -1177.0, "dx": -0.002, "dz":  1.000, "hw": "residential", "leg_mode":  1},
	{"school": "mt_tabor",    "label": "SE Stark @ 58th",       "cx": 1425.0, "cz":  -957.9, "dx":  1.000, "dz":  0.003, "hw": "tertiary",    "leg_mode":  1},
	# 6. Laurelhurst School K-8 (840 NE 41st Ave, X~198, Z~-2056)
	{"school": "laurelhurst", "label": "NE 41st @ Royal Ct",    "cx":  107.4, "cz": -2017.5, "dx":  0.012, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	{"school": "laurelhurst", "label": "NE Royal Ct @ 41st",    "cx":  120.0, "cz": -2007.5, "dx":  0.990, "dz": -0.140, "hw": "residential", "leg_mode":  1},
	{"school": "laurelhurst", "label": "NE Laurelhurst @ 41st", "cx":  165.0, "cz": -2095.6, "dx":  0.981, "dz": -0.192, "hw": "residential", "leg_mode":  1},
	# 7. Hosford Middle School (2303 SE 28th Pl, X~-1188, Z~478)
	{"school": "hosford",     "label": "SE 28th Pl @ Lincoln",  "cx": -1124.1, "cz":  333.5, "dx": -0.001, "dz":  1.000, "hw": "residential", "leg_mode":  1},
	{"school": "hosford",     "label": "SE 28th Pl @ Grant",    "cx": -1123.9, "cz":  441.5, "dx":  0.006, "dz":  1.000, "hw": "residential", "leg_mode":  1},
	{"school": "hosford",     "label": "SE 28th Pl @ Sherman",  "cx": -1123.7, "cz":  483.0, "dx": -0.004, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	# 8. Atkinson Elementary (5800 SE Division St, X~1395, Z~640)
	{"school": "atkinson",    "label": "SE Division @ 58th",    "cx": 1438.0, "cz":  588.3, "dx": -1.000, "dz":  0.005, "hw": "secondary",   "leg_mode":  1},
	{"school": "atkinson",    "label": "SE Division @ 57th",    "cx": 1375.5, "cz":  588.7, "dx":  1.000, "dz": -0.002, "hw": "secondary",   "leg_mode":  1},
	# 9. Creston Elementary (4701 SE Bush St, X~643, Z~1660)
	{"school": "creston",     "label": "SE Powell @ 47th",      "cx":  622.5, "cz": 1450.1, "dx":  1.000, "dz":  0.006, "hw": "primary",     "leg_mode":  1},
	{"school": "creston",     "label": "SE 47th @ Powell",      "cx":  607.7, "cz": 1437.5, "dx": -0.049, "dz": -0.999, "hw": "residential", "leg_mode":  1},
	{"school": "creston",     "label": "SE Bush @ 48th",        "cx":  730.0, "cz": 1726.6, "dx":  1.000, "dz": -0.002, "hw": "residential", "leg_mode":  1},
	{"school": "creston",     "label": "SE 47th @ Francis",     "cx":  642.0, "cz": 1739.5, "dx": -0.010, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	# 10. da Vinci Arts Middle School (2508 NE Everett St, X~-1392, Z~-1554)
	{"school": "davinci",     "label": "NE Everett @ 26th",     "cx": -1334.0, "cz": -1595.9, "dx": -1.000, "dz": -0.006, "hw": "residential", "leg_mode":  1},
	{"school": "davinci",     "label": "NE 26th @ Everett",     "cx": -1321.6, "cz": -1608.0, "dx": -0.001, "dz": -1.000, "hw": "residential", "leg_mode":  1},
	{"school": "davinci",     "label": "NE Everett @ 24th",     "cx": -1478.0, "cz": -1596.6, "dx":  1.000, "dz":  0.006, "hw": "residential", "leg_mode":  1},
]

# Wave 8B: OSM-verified PBOT Neighborhood Greenway corridors across ALL 4 km x 4 km of FMA 09!
# Format: {"name": String, "hw": String, "humps": bool, "pts": [[x, z], ...]}
const GREENWAY_CORRIDORS: Array[Dictionary] = [
	# SE Salmon St Greenway (SE 20th -> SE 60th, Z~-410..-383)
	{"name": "SE Salmon St", "hw": "residential", "humps": true, "pts": [[-1807.5, -410.0], [-1239.9, -406.8]]},
	{"name": "SE Salmon St", "hw": "residential", "humps": true, "pts": [[-1228.6, -406.8], [-972.0, -405.9], [-963.3, -409.3], [-888.0, -409.5], [516.9, -405.5], [526.8, -403.2]]},
	{"name": "SE Salmon St", "hw": "residential", "humps": true, "pts": [[530.5, -444.6], [769.6, -443.9]]},
	{"name": "SE Salmon St", "hw": "residential", "humps": true, "pts": [[771.1, -401.8], [1006.9, -400.6]]},
	{"name": "SE Salmon St", "hw": "residential", "humps": true, "pts": [[1018.6, -400.6], [1083.4, -400.8]]},
	{"name": "SE Salmon St", "hw": "residential", "humps": true, "pts": [[1217.6, -367.0], [1459.1, -369.4], [1459.4, -375.4], [1465.4, -380.7], [1584.0, -383.1]]},
	# SE Lincoln St Greenway (SE 20th -> SE 60th, Z~321..285)
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[-1778.5, 320.5], [-1124.1, 321.0]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[-962.2, 250.4], [-943.8, 264.5], [-815.3, 265.4]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[-805.8, 265.1], [-715.0, 284.1], [-270.1, 285.5]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[-259.3, 285.5], [234.9, 286.6], [263.9, 294.2], [326.5, 294.2]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[335.0, 294.2], [959.7, 290.0]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[973.1, 289.9], [1231.0, 288.2]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[1240.9, 290.7], [1269.4, 292.6], [1276.3, 287.7], [1441.6, 286.8]]},
	{"name": "SE Lincoln St", "hw": "residential", "humps": true, "pts": [[1451.7, 286.4], [1608.1, 285.3]]},
	# SE Harrison St Greenway (SE 20th -> SE 50th, Z~239..207)
	{"name": "SE Harrison St", "hw": "residential", "humps": true, "pts": [[-1776.8, 239.2], [-1762.2, 241.4], [-969.4, 243.4]]},
	{"name": "SE Harrison St", "hw": "residential", "humps": true, "pts": [[-722.9, 202.2], [-573.2, 202.3], [-557.9, 206.0], [160.9, 207.4]]},
	{"name": "SE Harrison St", "hw": "residential", "humps": true, "pts": [[172.3, 207.4], [800.0, 209.5], [914.0, 207.6]]},
	# SE Ankeny St Greenway (SE 20th -> SE 39th / Chavez, Z~-1282..-1350)
	{"name": "SE Ankeny St", "hw": "residential", "humps": true, "pts": [[-1806.8, -1281.6], [-1247.5, -1278.8]]},
	{"name": "SE Ankeny St", "hw": "residential", "humps": true, "pts": [[-1167.5, -1277.7], [-741.0, -1275.0], [-731.1, -1280.5], [-716.0, -1280.4], [-711.3, -1277.0], [-566.7, -1276.4], [-519.4, -1289.3], [-499.5, -1291.5], [-476.5, -1288.7], [-435.3, -1276.8], [-419.0, -1276.8], [-308.4, -1293.2], [-168.0, -1334.3], [-124.2, -1344.2], [-53.5, -1349.8]]},
	# SE 30th Ave Greenway (X~-986..-958)
	{"name": "SE 30th Ave", "hw": "residential", "humps": true,  "pts": [[-986.8, -1351.9], [-978.5, -986.9], [-979.9, -963.6]]},
	{"name": "SE 30th Ave", "hw": "tertiary",    "humps": false, "pts": [[-971.0, -963.6], [-973.7, -653.2], [-971.5, -158.7]]},
	{"name": "SE 30th Ave", "hw": "residential", "humps": true,  "pts": [[-971.5, -158.7], [-966.4, 640.2], [-957.5, 655.6], [-957.9, 909.1]]},
	# SE 41st Ave Greenway (X~145..182)
	{"name": "SE 41st Ave", "hw": "residential", "humps": true,  "pts": [[182.0, -1378.3], [180.4, -964.8]]},
	{"name": "SE 41st Ave", "hw": "residential", "humps": true,  "pts": [[144.5, -957.7], [145.7, -745.8], [147.6, -741.2]]},
	{"name": "SE 41st Ave", "hw": "residential", "humps": true,  "pts": [[169.0, -485.7], [166.5, 202.1]]},
	{"name": "SE 41st Ave", "hw": "residential", "humps": true,  "pts": [[166.6, 213.5], [164.8, 286.9]]},
	{"name": "SE 41st Ave", "hw": "residential", "humps": true,  "pts": [[152.8, 286.9], [159.8, 650.7]]},
	{"name": "SE 41st Ave", "hw": "residential", "humps": true,  "pts": [[149.5, 650.7], [148.7, 967.5]]},
	# SE 52nd Ave Greenway & Bikeway (X~1007..1057)
	{"name": "SE 52nd Ave", "hw": "residential", "humps": true,  "pts": [[1018.9, -529.3], [1018.6, -400.6]]},
	{"name": "SE 52nd Ave", "hw": "residential", "humps": true,  "pts": [[1006.9, -400.6], [1013.5, -152.8]]},
	{"name": "SE 52nd Ave", "hw": "residential", "humps": true,  "pts": [[1034.5, -152.7], [1057.7, 289.8]]},
	{"name": "SE 52nd Ave", "hw": "residential", "humps": true,  "pts": [[1037.2, 290.1], [1042.4, 560.3], [1040.7, 583.9], [1043.5, 591.7]]},
	{"name": "SE 52nd Ave", "hw": "tertiary",    "humps": false, "pts": [[1043.5, 591.7], [1044.3, 703.0], [1040.6, 958.3], [1038.1, 1456.0]]},
	{"name": "SE 52nd Ave", "hw": "secondary",   "humps": false, "pts": [[1038.0, 1466.3], [1038.5, 1611.0]]},
	{"name": "SE 52nd Ave", "hw": "secondary",   "humps": false, "pts": [[1038.6, 1622.1], [1041.1, 1857.1]]},
]

# Major arterial intersection crossings along our 6 greenways where PBOT emerald-green bike boxes belong!
# [ix, iz, greenway_dir_x, greenway_dir_z, hw_class]
const GREENWAY_BIKEBOX_CROSSINGS: Array = [
	# SE Salmon St crossings (20th, 28th, 30th, 50th, 52nd)
	[-1794.0, -409.5, 1.0, 0.0, "residential"],
	[-1154.0, -406.5, 1.0, 0.0, "residential"],
	[ -972.0, -405.9, 1.0, 0.0, "residential"],
	[  867.5, -401.6, 1.0, 0.0, "residential"],
	[ 1012.0, -400.6, 1.0, 0.0, "residential"],
	# SE Lincoln St crossings (20th, 30th, 41st, 50th, 52nd)
	[-1776.0,  320.5, 1.0, 0.0, "residential"],
	[ -968.5,  250.4, 1.0, 0.0, "residential"],
	[  159.0,  286.9, 1.0, 0.0, "residential"],
	[  864.0,  290.5, 1.0, 0.0, "residential"],
	[ 1037.2,  290.1, 1.0, 0.0, "residential"],
	# SE Harrison St crossings (20th, 30th, Chavez, 50th)
	[-1776.0,  239.2, 1.0, 0.0, "residential"],
	[ -969.4,  243.4, 1.0, 0.0, "residential"],
	[  -31.4,  206.6, 1.0, 0.0, "residential"],
	[  860.0,  208.7, 1.0, 0.0, "residential"],
	# SE Ankeny St crossings (20th, 28th, 30th, Chavez)
	[-1800.0, -1281.5, 1.0, 0.0, "residential"],
	[-1167.5, -1277.7, 1.0, 0.0, "residential"],
	[ -984.5, -1276.6, 1.0, 0.0, "residential"],
	[  -53.5, -1349.8, 1.0, 0.0, "residential"],
	# SE 30th Ave crossings (Burnside, Stark, Belmont, Hawthorne, Division)
	[ -986.8, -1358.8, 0.0, 1.0, "residential"],
	[ -971.0,  -963.6, 0.0, 1.0, "tertiary"],
	[ -973.3,  -644.2, 0.0, 1.0, "tertiary"],
	[ -971.5,  -158.7, 0.0, 1.0, "residential"],
	[ -961.3,   649.1, 0.0, 1.0, "residential"],
	# SE 41st Ave crossings (Burnside, Stark, Hawthorne, Division)
	[  182.0, -1378.3, 0.0, 1.0, "residential"],
	[  180.4,  -961.3, 0.0, 1.0, "residential"],
	[  167.3,  -155.6, 0.0, 1.0, "residential"],
	[  154.5,   650.7, 0.0, 1.0, "residential"],
	# SE 52nd Ave crossings (Hawthorne, Division, Powell)
	[ 1024.0,  -152.8, 0.0, 1.0, "residential"],
	[ 1043.5,   591.7, 0.0, 1.0, "tertiary"],
	[ 1038.1,  1461.0, 0.0, 1.0, "secondary"],
]

# Wave 8B: Crisp High-Visibility Fluorescent-Yellow Portland School-Zone Crosswalk & SCHOOL/XING Legend Shader
# Metal 4.0 Forward+ & Compatibility safe (sin-free hash, depth_draw_never, cull_back, per-instance vertex collapse!)
const SCHOOL_DECAL_SHADER_CODE: String = """
shader_type spatial;
render_mode blend_mix, cull_back, depth_draw_never, diffuse_burley, specular_schlick_ggx;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float fade_start_m : hint_range(60.0, 240.0) = 148.0;
uniform float fade_end_m : hint_range(80.0, 260.0) = 195.0;
uniform float depth_bias_m : hint_range(0.0, 0.02) = 0.0030;

varying vec3 v_world_pos;
varying vec3 v_world_n;
varying float v_cam_dist;
varying flat vec4 v_custom;
varying flat vec4 v_tint;

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

float sd_box(vec2 p, vec2 ext) {
	vec2 q = abs(p) - ext;
	return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0);
}

float sd_seg(vec2 p, vec2 a, vec2 b) {
	vec2 pa = p - a;
	vec2 ba = b - a;
	float h = clamp(dot(pa, ba) / max(dot(ba, ba), 0.0001), 0.0, 1.0);
	return length(pa - ba * h);
}

// Crisp FHWA elongated stencil letter SDF in cell-local q = (u in -1..1, v in -1..1)
// Scale X slightly so vertical strokes read bold and balanced from windshield viewing angle.
float sd_letter(int code, vec2 q) {
	vec2 s = vec2(q.x * 0.62, q.y);
	float d = 10.0;
	if (code == 0) { // S
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2( 0.40,  0.84)));
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2(-0.40,  0.04)));
		d = min(d, sd_seg(s, vec2(-0.40,  0.04), vec2( 0.40, -0.04)));
		d = min(d, sd_seg(s, vec2( 0.40, -0.04), vec2( 0.40, -0.84)));
		d = min(d, sd_seg(s, vec2(-0.40, -0.84), vec2( 0.40, -0.84)));
	} else if (code == 1) { // C
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2( 0.40,  0.84)));
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2(-0.40, -0.84)));
		d = min(d, sd_seg(s, vec2(-0.40, -0.84), vec2( 0.40, -0.84)));
	} else if (code == 2) { // H
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2(-0.40, -0.84)));
		d = min(d, sd_seg(s, vec2( 0.40,  0.84), vec2( 0.40, -0.84)));
		d = min(d, sd_seg(s, vec2(-0.40,  0.00), vec2( 0.40,  0.00)));
	} else if (code == 3) { // O
		d = abs(sd_box(s, vec2(0.38, 0.82)));
	} else if (code == 4) { // L
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2(-0.40, -0.84)));
		d = min(d, sd_seg(s, vec2(-0.40, -0.84), vec2( 0.40, -0.84)));
	} else if (code == 5) { // X
		d = min(d, sd_seg(s, vec2(-0.42,  0.84), vec2( 0.42, -0.84)));
		d = min(d, sd_seg(s, vec2( 0.42,  0.84), vec2(-0.42, -0.84)));
	} else if (code == 6) { // I
		d = min(d, sd_seg(s, vec2( 0.00,  0.84), vec2( 0.00, -0.84)));
		d = min(d, sd_seg(s, vec2(-0.28,  0.84), vec2( 0.28,  0.84)));
		d = min(d, sd_seg(s, vec2(-0.28, -0.84), vec2( 0.28, -0.84)));
	} else if (code == 7) { // N
		d = min(d, sd_seg(s, vec2(-0.40, -0.84), vec2(-0.40,  0.84)));
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2( 0.40, -0.84)));
		d = min(d, sd_seg(s, vec2( 0.40, -0.84), vec2( 0.40,  0.84)));
	} else { // G
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2( 0.40,  0.84)));
		d = min(d, sd_seg(s, vec2(-0.40,  0.84), vec2(-0.40, -0.84)));
		d = min(d, sd_seg(s, vec2(-0.40, -0.84), vec2( 0.40, -0.84)));
		d = min(d, sd_seg(s, vec2( 0.40, -0.84), vec2( 0.40, -0.02)));
		d = min(d, sd_seg(s, vec2( 0.02, -0.02), vec2( 0.40, -0.02)));
	}
	return d - 0.145;
}

void vertex() {
	v_custom = INSTANCE_CUSTOM;
	v_tint = COLOR;
	vec3 by = MODEL_MATRIX[1].xyz;
	float len_y = max(length(by), 0.0001);
	v_world_n = by / len_y;
	vec3 inst_w = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float cam_dist = distance(inst_w, CAMERA_POSITION_WORLD);
	v_cam_dist = cam_dist;
	if (cam_dist > fade_end_m + 6.0) {
		VERTEX = vec3(0.0);
		v_world_pos = inst_w;
	} else {
		float poly_lift = depth_bias_m * clamp(cam_dist * 0.014, 0.0, 2.2);
		VERTEX += NORMAL * (poly_lift / len_y);
		v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	}
}

void fragment() {
	float px_uv = max(length(fwidth(UV)), 0.0008);
	float dist_fade = 1.0 - smoothstep(fade_start_m, fade_end_m, v_cam_dist);
	if (dist_fade <= 0.004) {
		ALPHA = 0.0;
		discard;
	}

	vec2 p = (UV - 0.5) * 2.0;
	vec2 wp = v_world_pos.xz;
	float mode_id = v_custom.x;
	float seed = v_custom.y;
	float wear = v_custom.w;
	vec2 seed_off = vec2(seed * 41.3, seed * 73.9);

	float wet = clamp(wetness, 0.0, 1.0);
	float night = clamp(night_factor, 0.0, 1.0);

	float mask = 0.0;
	float grit = vnoise(wp * 16.0 + seed_off);
	float chip = (vnoise(wp * 5.2 + seed_off) - 0.5) * 0.045;

	if (mode_id < 0.5) {
		// Continental high-visibility yellow crosswalk bar with subtle chamfered thermoplastic corners
		float d_bar = sd_box(p, vec2(0.86, 0.90)) - 0.04 + chip * 0.55;
		mask = 1.0 - smoothstep(-px_uv * 1.4, px_uv * 2.0 + 0.012, d_bar);
	} else if (mode_id < 1.5) {
		// SCHOOL pavement legend (lx = -p.x reads left->right for oncoming driver traveling +p.y!)
		float lx = -p.x;
		float ly = p.y;
		if (abs(lx) > 0.95 || abs(ly) > 0.88) {
			ALPHA = 0.0;
			discard;
		}
		float cell = (lx + 0.90) / 0.30; // 6 equal slots [0..6]
		int idx = int(floor(cell));
		if (idx < 0 || idx > 5) {
			ALPHA = 0.0;
			discard;
		}
		float u_loc = (fract(cell) - 0.5) * 2.35;
		float v_loc = ly / 0.82;
		int code = 0;
		if (idx == 0) { code = 0; }      // S
		else if (idx == 1) { code = 1; } // C
		else if (idx == 2) { code = 2; } // H
		else if (idx == 3) { code = 3; } // O
		else if (idx == 4) { code = 3; } // O
		else { code = 4; }               // L
		float d_l = sd_letter(code, vec2(u_loc, v_loc)) + chip * 0.35;
		mask = 1.0 - smoothstep(-px_uv * 2.0, px_uv * 3.0 + 0.025, d_l);
	} else {
		// XING pavement legend (4 equal slots)
		float lx = -p.x;
		float ly = p.y;
		if (abs(lx) > 0.86 || abs(ly) > 0.88) {
			ALPHA = 0.0;
			discard;
		}
		float cell = (lx + 0.80) / 0.40; // 4 slots [0..4]
		int idx = int(floor(cell));
		if (idx < 0 || idx > 3) {
			ALPHA = 0.0;
			discard;
		}
		float u_loc = (fract(cell) - 0.5) * 2.35;
		float v_loc = ly / 0.82;
		int code = 5;
		if (idx == 0) { code = 5; }      // X
		else if (idx == 1) { code = 6; } // I
		else if (idx == 2) { code = 7; } // N
		else { code = 8; }               // G
		float d_l = sd_letter(code, vec2(u_loc, v_loc)) + chip * 0.35;
		mask = 1.0 - smoothstep(-px_uv * 2.0, px_uv * 3.0 + 0.025, d_l);
	}

	if (mask <= 0.006) {
		ALPHA = 0.0;
		discard;
	}

	// Portland PBOT high-visibility school thermoplastic yellow (#F2D412 -> vibrant linear)
	vec3 school_yellow = vec3(0.88, 0.68, 0.025) * v_tint.rgb;
	// Subtle tire-scuff weathering across longitudinal driving lines
	float scuff = vnoise(wp * 2.8 - seed_off) * wear * 0.36;
	vec3 tire_dark = vec3(0.14, 0.14, 0.13);
	vec3 col = mix(school_yellow, tire_dark, scuff * 0.42);
	col *= mix(0.92, 1.07, grit);
	col *= mix(1.0, 0.74, wet);

	// Subtle glass-bead retroreflective visibility under streetlights at night (strictly non-blooming!)
	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float retro = (0.35 + 0.65 * pow(clamp(1.0 - ndv, 0.001, 1.0), 2.2)) * night * 0.12 * dist_fade;

	ALBEDO = col;
	ROUGHNESS = mix(mix(0.48, 0.64, scuff), mix(0.12, 0.22, scuff), wet);
	METALLIC = 0.0;
	SPECULAR = mix(0.55, 0.92, wet);
	EMISSION = school_yellow * retro;
	ALPHA = clamp(mask * mix(0.94, 0.72, scuff) * v_tint.a * dist_fade, 0.0, 0.96);
}
"""

# Wave 8B: MUTCD S1-1 Fluorescent Yellow-Green School-Zone Curb Sign Shader
# UV.y in [0..1] encodes part: <0.25 = galvanized post/backing, 0.25..0.75 = S1-1 pentagon face, >0.75 = lower arrow plaque
const SCHOOL_SIGN_SHADER_CODE: String = """
shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float fade_end_m : hint_range(80.0, 260.0) = 195.0;

varying vec2 v_uv;
varying float v_cam_dist;

float sd_seg(vec2 p, vec2 a, vec2 b) {
	vec2 pa = p - a;
	vec2 ba = b - a;
	float h = clamp(dot(pa, ba) / max(dot(ba, ba), 0.0001), 0.0, 1.0);
	return length(pa - ba * h);
}

void vertex() {
	v_uv = UV;
	vec3 inst_w = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_cam_dist = distance(inst_w, CAMERA_POSITION_WORLD);
	if (v_cam_dist > fade_end_m + 6.0) {
		VERTEX = vec3(0.0);
	}
}

void fragment() {
	float wet = clamp(wetness, 0.0, 1.0);
	float night = clamp(night_factor, 0.0, 1.0);
	// Official MUTCD Fluorescent Yellow-Green (#D4EE10 linear)
	vec3 fy_green = vec3(0.68, 0.86, 0.018);
	vec3 black_ink = vec3(0.025, 0.028, 0.032);
	vec3 galv_steel = vec3(0.46, 0.49, 0.52);

	if (v_uv.y < 0.24) {
		// Galvanized U-channel post & aluminum sign back
		ALBEDO = galv_steel * mix(1.0, 0.82, wet);
		ROUGHNESS = mix(0.44, 0.24, wet);
		METALLIC = 0.72;
		EMISSION = vec3(0.0);
	} else if (v_uv.y < 0.74) {
		// MUTCD S1-1 Pentagon Front Face: map to p in [-1..+1] x [-1..+1]
		vec2 p = vec2((v_uv.x - 0.5) * 2.0, ((v_uv.y - 0.25) / 0.48 - 0.5) * 2.0);
		// Outer black pentagon border inset
		float roof_line = 0.92 - abs(p.x) * 0.54;
		float edge_d = min(min(0.92 - abs(p.x), p.y + 0.92), roof_line - p.y);
		float border = (1.0 - smoothstep(0.05, 0.09, edge_d)) * step(0.01, edge_d);

		// Two walking school-children silhouettes (taller student left, smaller student right)
		float fig = 10.0;
		// Taller figure (left)
		fig = min(fig, length(p - vec2(-0.22,  0.34)) - 0.105);
		fig = min(fig, sd_seg(p, vec2(-0.22,  0.18), vec2(-0.22, -0.18)) - 0.075);
		fig = min(fig, sd_seg(p, vec2(-0.22, -0.18), vec2(-0.36, -0.64)) - 0.050);
		fig = min(fig, sd_seg(p, vec2(-0.22, -0.18), vec2(-0.08, -0.64)) - 0.050);
		fig = min(fig, sd_seg(p, vec2(-0.38,  0.02), vec2(-0.04,  0.10)) - 0.042);
		// Smaller figure (right)
		fig = min(fig, length(p - vec2( 0.24,  0.22)) - 0.090);
		fig = min(fig, sd_seg(p, vec2( 0.24,  0.08), vec2( 0.24, -0.22)) - 0.068);
		fig = min(fig, sd_seg(p, vec2( 0.24, -0.22), vec2( 0.12, -0.64)) - 0.046);
		fig = min(fig, sd_seg(p, vec2( 0.24, -0.22), vec2( 0.38, -0.64)) - 0.046);
		fig = min(fig, sd_seg(p, vec2( 0.08,  0.02), vec2( 0.40, -0.02)) - 0.038);

		float ink = max(border, 1.0 - smoothstep(-0.015, 0.02, fig));
		vec3 col = mix(fy_green, black_ink, clamp(ink, 0.0, 1.0));
		ALBEDO = col * mix(1.0, 0.86, wet);
		ROUGHNESS = mix(0.32, 0.14, wet);
		METALLIC = 0.04;
		EMISSION = fy_green * (1.0 - ink) * night * 0.14;
	} else {
		// Lower MUTCD W16-7P fluorescent yellow-green diagonal crosswalk arrow plaque
		vec2 p = vec2((v_uv.x - 0.5) * 2.0, ((v_uv.y - 0.76) / 0.22 - 0.5) * 2.0);
		float edge_d = min(0.92 - abs(p.x), 0.88 - abs(p.y));
		float border = (1.0 - smoothstep(0.06, 0.12, edge_d)) * step(0.01, edge_d);
		// Bold diagonal downward arrow pointing toward crosswalk
		float arr = sd_seg(p, vec2(0.36, 0.44), vec2(-0.34, -0.40)) - 0.11;
		arr = min(arr, sd_seg(p, vec2(-0.36, -0.42), vec2( 0.04, -0.42)) - 0.09);
		arr = min(arr, sd_seg(p, vec2(-0.36, -0.42), vec2(-0.36,  0.06)) - 0.09);
		float ink = max(border, 1.0 - smoothstep(-0.02, 0.03, arr));
		vec3 col = mix(fy_green, black_ink, clamp(ink, 0.0, 1.0));
		ALBEDO = col * mix(1.0, 0.86, wet);
		ROUGHNESS = mix(0.32, 0.14, wet);
		METALLIC = 0.04;
		EMISSION = fy_green * (1.0 - ink) * night * 0.14;
	}
}
"""

# Wave 8B: Sculpted 3D PBOT Neighborhood Greenway Asphalt Speed Hump w/ Crisp White Directional Chevrons
const SPEED_HUMP_SHADER_CODE: String = """
shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform float night_factor : hint_range(0.0, 1.0) = 0.0;
uniform float fade_end_m : hint_range(80.0, 240.0) = 178.0;

varying vec3 v_world_pos;
varying vec2 v_uv;
varying float v_cam_dist;
varying flat vec4 v_custom;

float hash21(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(
		mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
		mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
		u.y
	);
}

// Signed distance to upward-pointing solid isosceles chevron triangle (base at y=0, tip at y=h)
float sd_chevron(vec2 p, float half_w, float h) {
	p.x = abs(p.x);
	float d_bot = -p.y;
	vec2 e = vec2(-half_w, h);
	vec2 q = p - vec2(half_w, 0.0);
	float t = clamp(dot(q, e) / max(dot(e, e), 0.0001), 0.0, 1.0);
	vec2 closest = q - e * t;
	float sgn = (q.x * e.y - q.y * e.x > 0.0 && p.y >= 0.0) ? -1.0 : 1.0;
	if (p.y < 0.0) {
		return length(vec2(max(p.x - half_w, 0.0), -p.y));
	}
	return max(d_bot, sgn * length(closest));
}

void vertex() {
	v_uv = UV;
	v_custom = INSTANCE_CUSTOM;
	vec3 inst_w = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_cam_dist = distance(inst_w, CAMERA_POSITION_WORLD);
	if (v_cam_dist > fade_end_m + 6.0) {
		VERTEX = vec3(0.0);
		v_world_pos = inst_w;
	} else {
		v_world_pos = inst_w;
	}
}

void fragment() {
	float px_uv = max(length(fwidth(UV)), 0.0012);
	float wet = clamp(wetness, 0.0, 1.0);
	float night = clamp(night_factor, 0.0, 1.0);
	vec2 wp = v_world_pos.xz;
	float seed = v_custom.y;
	float wear = v_custom.w;

	float agg_c = vnoise(wp * 6.5 + vec2(seed * 31.0, seed * 57.0));
	float agg_f = vnoise(wp * 26.0 - vec2(seed * 19.0, 7.3));
	vec3 asph = vec3(0.072, 0.076, 0.082) * mix(0.84, 1.16, agg_c * 0.6 + agg_f * 0.4);

	// Official PBOT white speed-hump directional chevron markings on BOTH approaching faces!
	// Right-hand lane (traveling +Z -> local u in 0.14..0.44): twin chevrons pointing +V on approaching face (v in 0.10..0.46)
	// Opposite lane  (traveling -Z -> local u in 0.56..0.86): twin chevrons pointing -V on approaching face (v in 0.54..0.90)
	float chev_d = 10.0;
	// Right-hand lane (+Z approach): 2 side-by-side white triangles
	chev_d = min(chev_d, sd_chevron(vec2(v_uv.x - 0.24, v_uv.y - 0.13), 0.052, 0.30));
	chev_d = min(chev_d, sd_chevron(vec2(v_uv.x - 0.37, v_uv.y - 0.13), 0.052, 0.30));
	// Opposite lane (-Z approach): 2 side-by-side white triangles pointing toward -V
	chev_d = min(chev_d, sd_chevron(vec2(v_uv.x - 0.63, 0.87 - v_uv.y), 0.052, 0.30));
	chev_d = min(chev_d, sd_chevron(vec2(v_uv.x - 0.76, 0.87 - v_uv.y), 0.052, 0.30));

	float paint_m = (1.0 - smoothstep(-px_uv * 1.2, px_uv * 2.0 + 0.008, chev_d));
	// Tire scuff wear across wheel paths
	float scuff = vnoise(wp * 3.8 + vec2(seed * 23.0, 11.1)) * wear * 0.45;
	paint_m *= clamp(1.0 - scuff * 0.55, 0.45, 1.0);

	vec3 white_paint = vec3(0.84, 0.85, 0.82) * mix(0.92, 1.06, agg_f);
	vec3 col = mix(asph, white_paint, paint_m);
	col *= mix(1.0, 0.60, wet);

	float ndv = clamp(dot(NORMAL, VIEW), 0.0, 1.0);
	float fres = pow(clamp(1.0 - ndv, 0.001, 1.0), 3.2);
	vec3 sheen = vec3(0.95, 0.72, 0.42) * fres * wet * night * 0.10;
	vec3 paint_retro = white_paint * paint_m * night * 0.08;

	ALBEDO = col;
	ROUGHNESS = mix(mix(0.76, 0.52, paint_m), mix(0.16, 0.12, paint_m), wet);
	METALLIC = 0.0;
	SPECULAR = mix(0.45, 0.90, wet);
	EMISSION = sheen + paint_retro;
}
"""

const _P_WETNESS: StringName = &"wetness"
const _P_NIGHT_FACTOR: StringName = &"night_factor"

var _wd: WorldData = null
var _wx: WeatherLightingController = null
var _rng := RandomNumberGenerator.new()

var _shared_mat: ShaderMaterial = null
var _school_decal_mat: ShaderMaterial = null
var _school_sign_mat: ShaderMaterial = null
var _speed_hump_mat: ShaderMaterial = null
var _quad_mesh: ArrayMesh = null
var _school_sign_mesh: ArrayMesh = null
var _speed_hump_mesh: ArrayMesh = null
var _chunks: Array[MultiMeshInstance3D] = []

# Spatial indices (cleared after setup to minimize steady-state RAM!)
var _bldg_grid: Dictionary = {}        # Vector2i -> Array[Array] of [cx, cz, hx, hz, cos_y, sin_y]
var _hero_rects: Array[Rect2] = []     # Wave 3A-6 hero shell_cut(s)
var _hero_grid: Dictionary = {}        # Vector2i -> Array[Rect2] spatial lookup for O(1) hero overlap rejection
var _dedupe_grids: Dictionary = {}     # tag String -> Dictionary(Vector2i -> PackedVector2Array)
var _road_segs: Array[Dictionary] = [] # {"a": Vector2, "b": Vector2, "dir": Vector2, "len": float, "hw": String, "hrw": float, "z_tier": float, "prio": int, "name": String}
var _intersections: Array[Vector2] = []
var _buckets: Array[Array] = []        # 6 core district buckets -> Array of [Transform3D, Color, Color]
var _greenway_buckets: Array[Array] = [] # 2 regional greenway buckets (West/East) -> [Transform3D, Color, Color]
var _school_decal_items: Array = []    # [Transform3D, Color, Color] -> 1 MultiMesh draw call!
var _school_sign_items: Array = []     # [Transform3D, Color, Color] -> 1 MultiMesh draw call!
var _speed_hump_items: Array = []      # [Transform3D, Color, Color] -> 1 MultiMesh draw call!

var _is_setup: bool = false
var _weather_tick: float = 0.0
var _last_wetness: float = -1.0
var _last_night: float = -1.0

var _stats: Dictionary = {
	"bike_boxes": 0,
	"greenway_bike_boxes": 0,
	"greenway_sharrows": 0,
	"speed_humps": 0,
	"school_crosswalks": 0,
	"school_crosswalk_bars": 0,
	"school_legends": 0,
	"school_signs": 0,
	"schools_covered": 0,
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
	"rejected_hero_overlaps": 0,
	"rejected_off_asphalt": 0,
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
	_index_hero_rects()
	_index_buildings(inst)
	_collect_road_network()
	_collect_intersections(inst)

	# 1. Wave 8B High-Visibility Yellow School-Zone Crosswalks, SCHOOL/XING Legends & S1-1 Curb Signs (ALL 10 Schools!)
	_place_school_zone_crosswalks()
	# 2. PBOT Emerald-Green Bike Boxes & Sharrow Lanes (core intersections + 6 full Neighborhood Greenways + Speed Humps!)
	_place_pbot_bike_boxes()
	_place_greenway_sharrows_and_speed_humps()
	# 3. Tarred Asphalt Crack-Seals & PBOT Rectangular Utility Trench Repair Patches
	_place_tar_cracks_and_utility_patches()
	# 4. Cast-Iron Curb Storm-Drain Catch-Basin Grates in street gutters
	_place_curb_storm_drains()
	# 5. Clustered Fallen PNW Bigleaf Maple Leaves & Damp Sidewalk-Joint Moss
	_place_maple_leaves_and_sidewalk_moss(inst)

	_commit_multimeshes()
	_sync_weather_uniforms(true)

	# Release temporary build-time indices so steady-state memory stays tiny!
	_bldg_grid.clear()
	_hero_rects.clear()
	_hero_grid.clear()
	_dedupe_grids.clear()
	_road_segs.clear()
	_intersections.clear()
	_buckets.clear()
	_greenway_buckets.clear()
	_school_decal_items.clear()
	_school_sign_items.clear()
	_speed_hump_items.clear()

	_stats["tar_and_patches"] = int(_stats["tar_cracks"]) + int(_stats["utility_patches"])
	_stats["leaves_and_moss"] = int(_stats["maple_leaves"]) + int(_stats["sidewalk_moss"])
	_stats["total_instances"] = (
		int(_stats["bike_boxes"])
		+ int(_stats["greenway_bike_boxes"])
		+ int(_stats["greenway_sharrows"])
		+ int(_stats["speed_humps"])
		+ int(_stats["school_crosswalk_bars"])
		+ int(_stats["school_legends"])
		+ int(_stats["school_signs"])
		+ int(_stats["tar_and_patches"])
		+ int(_stats["storm_drains"])
		+ int(_stats["leaves_and_moss"])
	)
	_stats["setup_ms"] = Time.get_ticks_msec() - t0

	print("  [PASS] PNWStreetMicrodetail: %d school crosswalks (%d bars, %d SCHOOL/XING legends, %d S1-1 signs, %d/10 schools) | %d core + %d greenway bike boxes, %d sharrows, %d speed humps | %d tar/patches | %d drains | %d leaves/moss | %d total (%d draw calls, 0 shadows) in %d ms" % [
		int(_stats["school_crosswalks"]),
		int(_stats["school_crosswalk_bars"]),
		int(_stats["school_legends"]),
		int(_stats["school_signs"]),
		int(_stats["schools_covered"]),
		int(_stats["bike_boxes"]),
		int(_stats["greenway_bike_boxes"]),
		int(_stats["greenway_sharrows"]),
		int(_stats["speed_humps"]),
		int(_stats["tar_and_patches"]),
		int(_stats["storm_drains"]),
		int(_stats["leaves_and_moss"]),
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
	for mat: ShaderMaterial in [_shared_mat, _school_decal_mat, _school_sign_mat, _speed_hump_mat]:
		if mat != null:
			mat.set_shader_parameter(_P_WETNESS, w)
			mat.set_shader_parameter(_P_NIGHT_FACTOR, nf)
	_stats["wetness"] = w
	_stats["night_factor"] = nf


# =============================================================================
# SHARED RESOURCES & COMPACT MULTI-MESH BATCHING (<= 11 <= 12 DRAW CALLS!)
# =============================================================================

func _reset_stats() -> void:
	_stats["bike_boxes"] = 0
	_stats["greenway_bike_boxes"] = 0
	_stats["greenway_sharrows"] = 0
	_stats["speed_humps"] = 0
	_stats["school_crosswalks"] = 0
	_stats["school_crosswalk_bars"] = 0
	_stats["school_legends"] = 0
	_stats["school_signs"] = 0
	_stats["schools_covered"] = 0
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
	_stats["rejected_hero_overlaps"] = 0
	_stats["rejected_off_asphalt"] = 0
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

	# Wave 8B inline shaders (Metal 4.0 Forward+ & WebGL2 safe)
	var sch_sh := Shader.new()
	sch_sh.code = SCHOOL_DECAL_SHADER_CODE
	_school_decal_mat = ShaderMaterial.new()
	_school_decal_mat.shader = sch_sh
	_school_decal_mat.render_priority = -1
	_school_decal_mat.set_shader_parameter(_P_WETNESS, 0.16)
	_school_decal_mat.set_shader_parameter(_P_NIGHT_FACTOR, 0.0)

	var sign_sh := Shader.new()
	sign_sh.code = SCHOOL_SIGN_SHADER_CODE
	_school_sign_mat = ShaderMaterial.new()
	_school_sign_mat.shader = sign_sh
	_school_sign_mat.set_shader_parameter(_P_WETNESS, 0.16)
	_school_sign_mat.set_shader_parameter(_P_NIGHT_FACTOR, 0.0)

	var hump_sh := Shader.new()
	hump_sh.code = SPEED_HUMP_SHADER_CODE
	_speed_hump_mat = ShaderMaterial.new()
	_speed_hump_mat.shader = hump_sh
	_speed_hump_mat.set_shader_parameter(_P_WETNESS, 0.16)
	_speed_hump_mat.set_shader_parameter(_P_NIGHT_FACTOR, 0.0)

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

	_school_sign_mesh = _build_school_sign_mesh()
	_speed_hump_mesh = _build_speed_hump_mesh()


func _add_oriented_quad(
	verts: PackedVector3Array, norms: PackedVector3Array, uvs: PackedVector2Array, idx: PackedInt32Array,
	p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3,
	uv0: Vector2, uv1: Vector2, uv2: Vector2, uv3: Vector2,
	n_want: Vector3
) -> void:
	var base: int = verts.size()
	var n: Vector3 = (p2 - p0).cross(p1 - p0)
	var flip: bool = n.dot(n_want) < 0.0
	var n_out: Vector3 = n_want.normalized()
	verts.append(p0); verts.append(p1); verts.append(p2); verts.append(p3)
	norms.append(n_out); norms.append(n_out); norms.append(n_out); norms.append(n_out)
	uvs.append(uv0); uvs.append(uv1); uvs.append(uv2); uvs.append(uv3)
	if flip:
		idx.append(base); idx.append(base + 2); idx.append(base + 1)
		idx.append(base); idx.append(base + 3); idx.append(base + 2)
	else:
		idx.append(base); idx.append(base + 1); idx.append(base + 2)
		idx.append(base); idx.append(base + 2); idx.append(base + 3)


func _add_oriented_tri(
	verts: PackedVector3Array, norms: PackedVector3Array, uvs: PackedVector2Array, idx: PackedInt32Array,
	p0: Vector3, p1: Vector3, p2: Vector3,
	uv0: Vector2, uv1: Vector2, uv2: Vector2,
	n_want: Vector3
) -> void:
	var base: int = verts.size()
	var n: Vector3 = (p2 - p0).cross(p1 - p0)
	var flip: bool = n.dot(n_want) < 0.0
	var n_out: Vector3 = n_want.normalized()
	verts.append(p0); verts.append(p1); verts.append(p2)
	norms.append(n_out); norms.append(n_out); norms.append(n_out)
	uvs.append(uv0); uvs.append(uv1); uvs.append(uv2)
	if flip:
		idx.append(base); idx.append(base + 2); idx.append(base + 1)
	else:
		idx.append(base); idx.append(base + 1); idx.append(base + 2)


func _add_box_part(
	verts: PackedVector3Array, norms: PackedVector3Array, uvs: PackedVector2Array, idx: PackedInt32Array,
	cx: float, cy: float, cz: float, hx: float, hy: float, hz: float,
	u0: float, u1: float, v0: float, v1: float
) -> void:
	var x0: float = cx - hx; var x1: float = cx + hx
	var y0: float = cy - hy; var y1: float = cy + hy
	var z0: float = cz - hz; var z1: float = cz + hz
	var a0 := Vector2(u0, v0); var a1 := Vector2(u1, v0); var a2 := Vector2(u1, v1); var a3 := Vector2(u0, v1)
	_add_oriented_quad(verts, norms, uvs, idx, Vector3(x0, y0, z1), Vector3(x1, y0, z1), Vector3(x1, y1, z1), Vector3(x0, y1, z1), a0, a1, a2, a3, Vector3(0.0, 0.0, 1.0))
	_add_oriented_quad(verts, norms, uvs, idx, Vector3(x1, y0, z0), Vector3(x0, y0, z0), Vector3(x0, y1, z0), Vector3(x1, y1, z0), a0, a1, a2, a3, Vector3(0.0, 0.0, -1.0))
	_add_oriented_quad(verts, norms, uvs, idx, Vector3(x1, y0, z1), Vector3(x1, y0, z0), Vector3(x1, y1, z0), Vector3(x1, y1, z1), a0, a1, a2, a3, Vector3(1.0, 0.0, 0.0))
	_add_oriented_quad(verts, norms, uvs, idx, Vector3(x0, y0, z0), Vector3(x0, y0, z1), Vector3(x0, y1, z1), Vector3(x0, y1, z0), a0, a1, a2, a3, Vector3(-1.0, 0.0, 0.0))
	_add_oriented_quad(verts, norms, uvs, idx, Vector3(x0, y1, z1), Vector3(x1, y1, z1), Vector3(x1, y1, z0), Vector3(x0, y1, z0), a0, a1, a2, a3, Vector3.UP)


## Sculpted 3D Portland PBOT MUTCD S1-1 School-Zone Curb Sign:
## Galvanized U-channel post w/ ground-buried socket (-0.18 m) + fluorescent yellow-green pentagon sign (+Z face) + arrow plaque!
func _build_school_sign_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var idx := PackedInt32Array()

	# 1. Galvanized steel post (-0.18..2.65 m) + base socket collar (UV.y in 0.02..0.20 = steel)
	_add_box_part(verts, norms, uvs, idx, 0.0, 1.24, -0.028, 0.032, 1.42, 0.024, 0.05, 0.95, 0.04, 0.18)
	_add_box_part(verts, norms, uvs, idx, 0.0, 0.02, -0.028, 0.068, 0.10, 0.068, 0.05, 0.95, 0.04, 0.18)

	# 2. MUTCD S1-1 School Pentagon Board (width 0.76 m, base y=2.14, eaves y=2.66, apex y=2.92)
	var hw: float = 0.38
	var y_bot: float = 2.14
	var y_eave: float = 2.66
	var y_peak: float = 2.92
	var zf: float = 0.012
	var zb: float = -0.008

	# Front fluorescent yellow-green pentagon face (+Z, UV.y in 0.25..0.73)
	var uv_eave: float = 0.25 + (y_eave - y_bot) / (y_peak - y_bot) * 0.48
	_add_oriented_quad(
		verts, norms, uvs, idx,
		Vector3(-hw, y_bot, zf), Vector3(hw, y_bot, zf), Vector3(hw, y_eave, zf), Vector3(-hw, y_eave, zf),
		Vector2(0.0, 0.25), Vector2(1.0, 0.25), Vector2(1.0, uv_eave), Vector2(0.0, uv_eave),
		Vector3(0.0, 0.0, 1.0)
	)
	_add_oriented_tri(
		verts, norms, uvs, idx,
		Vector3(-hw, y_eave, zf), Vector3(hw, y_eave, zf), Vector3(0.0, y_peak, zf),
		Vector2(0.0, uv_eave), Vector2(1.0, uv_eave), Vector2(0.5, 0.73),
		Vector3(0.0, 0.0, 1.0)
	)
	# Aluminum back pentagon face (-Z, UV.y in 0.04..0.18 = galvanized)
	_add_oriented_quad(
		verts, norms, uvs, idx,
		Vector3(hw, y_bot, zb), Vector3(-hw, y_bot, zb), Vector3(-hw, y_eave, zb), Vector3(hw, y_eave, zb),
		Vector2(0.1, 0.05), Vector2(0.9, 0.05), Vector2(0.9, 0.16), Vector2(0.1, 0.16),
		Vector3(0.0, 0.0, -1.0)
	)
	_add_oriented_tri(
		verts, norms, uvs, idx,
		Vector3(hw, y_eave, zb), Vector3(-hw, y_eave, zb), Vector3(0.0, y_peak, zb),
		Vector2(0.9, 0.16), Vector2(0.1, 0.16), Vector2(0.5, 0.20),
		Vector3(0.0, 0.0, -1.0)
	)

	# 3. Lower W16-7P Crosswalk Arrow Plaque (width 0.58 m, y=1.78..2.08)
	var phw: float = 0.29
	var py0: float = 1.78
	var py1: float = 2.08
	_add_oriented_quad(
		verts, norms, uvs, idx,
		Vector3(-phw, py0, zf), Vector3(phw, py0, zf), Vector3(phw, py1, zf), Vector3(-phw, py1, zf),
		Vector2(0.0, 0.76), Vector2(1.0, 0.76), Vector2(1.0, 0.98), Vector2(0.0, 0.98),
		Vector3(0.0, 0.0, 1.0)
	)
	_add_oriented_quad(
		verts, norms, uvs, idx,
		Vector3(phw, py0, zb), Vector3(-phw, py0, zb), Vector3(-phw, py1, zb), Vector3(phw, py1, zb),
		Vector2(0.1, 0.05), Vector2(0.9, 0.05), Vector2(0.9, 0.16), Vector2(0.1, 0.16),
		Vector3(0.0, 0.0, -1.0)
	)

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = norms
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = idx
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return am


## Sculpted 3D PBOT Watts-Profile Parabolic Asphalt Speed Hump (6.5 m wide x 3.6 m long x 0.088 m crown)
## Tapered gutter drainage margins on both sides + anti-float skirt (-0.014 m) at edges!
func _build_speed_hump_mesh() -> ArrayMesh:
	var nx: int = 8
	var nz: int = 10
	var half_w: float = 3.25
	var half_l: float = 1.80
	var peak_h: float = 0.088

	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var idx := PackedInt32Array()

	var eval_y := func(u: float, v: float) -> float:
		var sx: float = absf(u * 2.0 - 1.0)
		var sz: float = absf(v * 2.0 - 1.0)
		# Smooth gutter taper near outer 18% of width so curbs drain cleanly
		var x_taper: float = 1.0 - smoothstep(0.76, 1.0, sx)
		# Parabolic Watts-profile crown along travel direction (z)
		var z_prof: float = pow(maxf(cos(sz * PI * 0.5), 0.0), 1.45)
		var h: float = peak_h * z_prof * x_taper
		# Tuck outer perimeter -0.014 m below road plane so edges NEVER float on hills
		if sx > 0.98 or sz > 0.98:
			return -0.014
		return maxf(h, 0.004)

	for iz in range(nz + 1):
		var v: float = float(iz) / float(nz)
		var z: float = lerpf(-half_l, half_l, v)
		for ix in range(nx + 1):
			var u: float = float(ix) / float(nx)
			var x: float = lerpf(-half_w, half_w, u)
			var y: float = float(eval_y.call(u, v))
			var du: float = 0.02
			var dv: float = 0.02
			var yx0: float = float(eval_y.call(maxf(u - du, 0.0), v))
			var yx1: float = float(eval_y.call(minf(u + du, 1.0), v))
			var yz0: float = float(eval_y.call(u, maxf(v - dv, 0.0)))
			var yz1: float = float(eval_y.call(u, minf(v + dv, 1.0)))
			var dx_m: float = maxf((minf(u + du, 1.0) - maxf(u - du, 0.0)) * (2.0 * half_w), 0.05)
			var dz_m: float = maxf((minf(v + dv, 1.0) - maxf(v - dv, 0.0)) * (2.0 * half_l), 0.05)
			var n := Vector3(-(yx1 - yx0) / dx_m, 1.0, -(yz1 - yz0) / dz_m).normalized()
			verts.append(Vector3(x, y, z))
			norms.append(n)
			uvs.append(Vector2(u, v))

	var stride: int = nx + 1
	for iz in range(nz):
		for ix in range(nx):
			var i00: int = iz * stride + ix
			var i10: int = i00 + 1
			var i01: int = i00 + stride
			var i11: int = i01 + 1
			# CW upward winding matching +Y normal (same convention as _quad_mesh!)
			idx.append(i00); idx.append(i10); idx.append(i11)
			idx.append(i00); idx.append(i11); idx.append(i01)

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = norms
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = idx
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return am


func _init_buckets() -> void:
	_buckets.clear()
	for _i in range(6):
		_buckets.append([])
	_greenway_buckets.clear()
	_greenway_buckets.append([]) # 0 = West FMA 09 (X < 0)
	_greenway_buckets.append([]) # 1 = East FMA 09 (X >= 0)
	_school_decal_items.clear()
	_school_sign_items.clear()
	_speed_hump_items.clear()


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


func _commit_item_batch(node_name: String, mesh: Mesh, mat: Material, items: Array, cull_m: float) -> int:
	if mat == null or mesh == null or items.is_empty():
		return 0
	var count: int = items.size()
	var csum := Vector3.ZERO
	for it: Array in items:
		var xf: Transform3D = it[0]
		csum += xf.origin
	var centroid: Vector3 = csum / float(count)

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = count

	for i in range(count):
		var it: Array = items[i]
		var xf: Transform3D = it[0]
		var loc_xf := Transform3D(xf.basis, xf.origin - centroid)
		mm.set_instance_transform(i, loc_xf)
		mm.set_instance_color(i, it[1] as Color)
		mm.set_instance_custom_data(i, it[2] as Color)

	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.position = centroid
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.layers = LAYER_WORLD
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visibility_range_end = cull_m
	mmi.visibility_range_end_margin = VIS_FADE_MARGIN_M
	mmi.extra_cull_margin = 4.0
	add_child(mmi)
	_chunks.append(mmi)
	return 1


func _commit_multimeshes() -> void:
	if _shared_mat == null or _quad_mesh == null:
		return
	var draw_count: int = 0
	# 1. Core 6 PNW micro-detail buckets (<= 6 draw calls)
	for bi in range(_buckets.size()):
		draw_count += _commit_item_batch(_bucket_name(bi), _quad_mesh, _shared_mat, _buckets[bi] as Array, _bucket_cull_m(bi))

	# 2. Expanded PBOT Neighborhood Greenway Bike Boxes & Sharrows (2 regional buckets: West & East)
	draw_count += _commit_item_batch("MM_PNW_Greenways_West", _quad_mesh, _shared_mat, _greenway_buckets[0] as Array, VIS_CULL_OUTER_M)
	draw_count += _commit_item_batch("MM_PNW_Greenways_East", _quad_mesh, _shared_mat, _greenway_buckets[1] as Array, VIS_CULL_OUTER_M)

	# 3. Wave 8B High-Visibility Yellow School-Zone Continental Crosswalks & SCHOOL/XING Pavement Legends (1 draw call)
	draw_count += _commit_item_batch("MM_PNW_SchoolCrosswalksAndLegends", _quad_mesh, _school_decal_mat, _school_decal_items, VIS_CULL_SCHOOL_M)

	# 4. Wave 8B MUTCD S1-1 Yellow School-Zone Curb Signs (1 draw call)
	draw_count += _commit_item_batch("MM_PNW_SchoolZoneSigns", _school_sign_mesh, _school_sign_mat, _school_sign_items, VIS_CULL_SCHOOL_M)

	# 5. Wave 8B 3D PBOT Neighborhood Greenway Asphalt Speed Humps w/ White Chevrons (1 draw call)
	draw_count += _commit_item_batch("MM_PNW_GreenwaySpeedHumps", _speed_hump_mesh, _speed_hump_mat, _speed_hump_items, VIS_CULL_OUTER_M)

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


func _index_hero_rects() -> void:
	_hero_rects.clear()
	_hero_grid.clear()
	var seen: Dictionary = {}
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var raw_rects: Array[Rect2] = []
		if spec.has("shell_cuts"):
			var cuts: Variant = spec["shell_cuts"]
			if cuts is Array:
				for r_v: Variant in (cuts as Array):
					if r_v is Rect2:
						raw_rects.append(r_v as Rect2)
		if spec.has("shell_cut") and spec["shell_cut"] is Rect2:
			raw_rects.append(spec["shell_cut"] as Rect2)
		for r: Rect2 in raw_rects:
			if r.size.x <= 0.0 or r.size.y <= 0.0:
				continue
			var key := "%.2f,%.2f,%.2f,%.2f" % [r.position.x, r.position.y, r.size.x, r.size.y]
			if seen.has(key):
				continue
			seen[key] = true
			_hero_rects.append(r)
			_insert_hero_grid_rect(r)
	for pr: Rect2 in FOOD_CART_POD_RECTS:
		_hero_rects.append(pr)
		_insert_hero_grid_rect(pr)


func _insert_hero_grid_rect(r: Rect2) -> void:
	var pad: float = HERO_PLAZA_MARGIN_M + 3.5
	var ix0: int = int(floor((r.position.x - pad) / BLDG_CELL_M))
	var ix1: int = int(floor((r.end.x + pad) / BLDG_CELL_M))
	var iz0: int = int(floor((r.position.y - pad) / BLDG_CELL_M))
	var iz1: int = int(floor((r.end.y + pad) / BLDG_CELL_M))
	for ix in range(ix0, ix1 + 1):
		for iz in range(iz0, iz1 + 1):
			var cell := Vector2i(ix, iz)
			if not _hero_grid.has(cell):
				_hero_grid[cell] = []
			(_hero_grid[cell] as Array).append(r)


func _is_inside_hero(gx: float, gz: float, margin: float = 0.5) -> bool:
	var pt := Vector2(gx, gz)
	var cell := Vector2i(int(floor(gx / BLDG_CELL_M)), int(floor(gz / BLDG_CELL_M)))
	if not _hero_grid.has(cell):
		return false
	var list: Array = _hero_grid[cell]
	for r: Rect2 in list:
		if r.grow(margin).has_point(pt):
			return true
	return false


func _is_box_overlapping_hero(
	cx: float, cz: float, right: Vector2, fwd: Vector2,
	half_w: float, half_l: float, margin: float
) -> bool:
	var ex: float = absf(right.x) * half_w + absf(fwd.x) * half_l
	var ez: float = absf(right.y) * half_w + absf(fwd.y) * half_l
	var box := Rect2(cx - ex, cz - ez, ex * 2.0, ez * 2.0)
	var ix0: int = int(floor((box.position.x - margin) / BLDG_CELL_M))
	var ix1: int = int(floor((box.end.x + margin) / BLDG_CELL_M))
	var iz0: int = int(floor((box.position.y - margin) / BLDG_CELL_M))
	var iz1: int = int(floor((box.end.y + margin) / BLDG_CELL_M))
	for ix in range(ix0, ix1 + 1):
		for iz in range(iz0, iz1 + 1):
			var cell := Vector2i(ix, iz)
			if not _hero_grid.has(cell):
				continue
			var list: Array = _hero_grid[cell]
			for r: Rect2 in list:
				if box.intersects(r.grow(margin), true):
					return true
	return false


func _is_box_overlapping_building(
	cx: float, cz: float, right: Vector2, fwd: Vector2,
	half_w: float, half_l: float, margin: float = BLDG_MARGIN_M
) -> bool:
	if _is_inside_building(cx, cz, margin):
		return true
	for sx: float in [-1.0, 1.0]:
		for sz: float in [-1.0, 1.0]:
			var px: float = cx + right.x * (sx * half_w) + fwd.x * (sz * half_l)
			var pz: float = cz + right.y * (sx * half_w) + fwd.y * (sz * half_l)
			if _is_inside_building(px, pz, margin):
				return true
	return false


func _index_buildings(inst: Dictionary) -> void:
	_bldg_grid.clear()
	var x0: float = FMA_XMIN
	var x1: float = FMA_XMAX
	var z0: float = FMA_ZMIN
	var z1: float = FMA_ZMAX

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
	var fwd: Vector2 = dir_2d.normalized()
	if fwd.length_squared() < 0.01:
		fwd = Vector2(0.0, 1.0)
	# Guaranteed right-handed upward (+Y) basis: b_x = (fwd.y, slope_x, -fwd.x), b_z = (fwd.x, slope_z, fwd.y)
	# => det(Basis(b_x, up, b_z)) > 0 ALWAYS, so CW quad passes cull_back from every orientation!
	var right := Vector2(fwd.y, -fwd.x)

	# Strictly validate full decal footprint off hero landmark shell_cuts (plazas, stairs, doorways) & buildings!
	var hero_margin: float = HERO_ROAD_MARGIN_M if surface_kind == "road" else (HERO_GUTTER_MARGIN_M if surface_kind == "gutter" else HERO_PLAZA_MARGIN_M)
	if _is_box_overlapping_hero(cx, cz, right, fwd, half_w, half_l, hero_margin):
		_stats["rejected_hero_overlaps"] = int(_stats["rejected_hero_overlaps"]) + 1
		return false
	if _is_box_overlapping_building(cx, cz, right, fwd, half_w, half_l, BLDG_MARGIN_M):
		_stats["rejected_building_overlaps"] = int(_stats["rejected_building_overlaps"]) + 1
		return false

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


func _probe_real_asphalt(gx: float, gz: float, z_tier: float, lat_frac: float) -> Dictionary:
	## Verifies (gx, gz) sits directly on real rendered asphalt geometry (roads_v7_seamless.glb / Station 9 street)!
	## On desktop, WorldData.sample_drive_height() and sample_walk_height() return the EXACT same asphalt triangle Y
	## when hitting real road geometry, and differ by ROAD_CLEARANCE_M (0.11 m) when off-asphalt!
	if not OS.has_feature("web") and _wd.has_method("sample_drive_height") and _wd.has_method("sample_walk_height"):
		var y_drive: float = _wd.sample_drive_height(gx, gz)
		var y_walk: float = _wd.sample_walk_height(gx, gz)
		if absf(y_drive - y_walk) < 0.002:
			return {"on_road": true, "y": y_walk}
		return {"on_road": false, "y": y_walk}
	return {"on_road": true, "y": _sample_surface_y(gx, gz, "road", z_tier, lat_frac)}


func _build_real_asphalt_decal_xf(
	cx: float, cz: float, dir_2d: Vector2, half_w: float, half_l: float,
	z_tier: float, lat_frac: float, lift_m: float, strict_all_corners: bool = true
) -> Dictionary:
	## Computes a flush right-handed Transform3D strictly verified on real asphalt triangles at +lift_m!
	var fwd: Vector2 = dir_2d.normalized()
	if fwd.length_squared() < 0.01:
		fwd = Vector2(0.0, 1.0)
	var right := Vector2(fwd.y, -fwd.x)

	if _is_box_overlapping_hero(cx, cz, right, fwd, half_w, half_l, HERO_ROAD_MARGIN_M):
		_stats["rejected_hero_overlaps"] = int(_stats["rejected_hero_overlaps"]) + 1
		return {}
	if _is_box_overlapping_building(cx, cz, right, fwd, half_w, half_l, BLDG_MARGIN_M):
		_stats["rejected_building_overlaps"] = int(_stats["rejected_building_overlaps"]) + 1
		return {}

	var hc: Dictionary = _probe_real_asphalt(cx, cz, z_tier, lat_frac)
	if not bool(hc["on_road"]):
		_stats["rejected_off_asphalt"] = int(_stats["rejected_off_asphalt"]) + 1
		return {}
	var y_c: float = float(hc["y"])

	var sx_probe: float = maxf(half_w * 0.92, 0.28)
	var sz_probe: float = maxf(half_l * 0.92, 0.45)

	var hr: Dictionary = _probe_real_asphalt(cx + right.x * sx_probe, cz + right.y * sx_probe, z_tier, lat_frac)
	var hl: Dictionary = _probe_real_asphalt(cx - right.x * sx_probe, cz - right.y * sx_probe, z_tier, lat_frac)
	var hf: Dictionary = _probe_real_asphalt(cx + fwd.x * sz_probe, cz + fwd.y * sz_probe, z_tier, lat_frac)
	var hb: Dictionary = _probe_real_asphalt(cx - fwd.x * sz_probe, cz - fwd.y * sz_probe, z_tier, lat_frac)

	if strict_all_corners:
		if not (bool(hr["on_road"]) and bool(hl["on_road"]) and bool(hf["on_road"]) and bool(hb["on_road"])):
			_stats["rejected_off_asphalt"] = int(_stats["rejected_off_asphalt"]) + 1
			return {}

	var y_r: float = float(hr["y"]) if bool(hr["on_road"]) else y_c
	var y_l: float = float(hl["y"]) if bool(hl["on_road"]) else y_c
	var y_f: float = float(hf["y"]) if bool(hf["on_road"]) else y_c
	var y_b: float = float(hb["y"]) if bool(hb["on_road"]) else y_c

	var slope_x: float = clampf((y_r - y_l) / (2.0 * sx_probe), -0.32, 0.32)
	var slope_z: float = clampf((y_f - y_b) / (2.0 * sz_probe), -0.32, 0.32)

	var b_x := Vector3(right.x, slope_x, right.y).normalized()
	var b_z := Vector3(fwd.x, slope_z, fwd.y).normalized()
	var up: Vector3 = b_z.cross(b_x).normalized()
	if up.y < 0.0:
		up = -up
	b_x = up.cross(b_z).normalized()
	if b_z.cross(b_x).y < 0.0:
		b_x = -b_x

	# Strictly flat +lift_m above real asphalt crown/slope with zero dipping or hovering!
	var y_top: float = maxf(y_c, maxf(0.5 * (y_l + y_r), 0.5 * (y_f + y_b))) + lift_m
	return {"xf": Transform3D(Basis(b_x * half_w, up, b_z * half_l), Vector3(cx, y_top, cz)), "y_road": y_c}


# =============================================================================
# 1A. WAVE 8B: HIGH-VISIBILITY YELLOW PORTLAND SCHOOL-ZONE CROSSWALKS,
#     SCHOOL / XING PAVEMENT LEGENDS & MUTCD S1-1 CURB SIGNS (ALL 10 SCHOOLS!)
# =============================================================================

func _place_school_zone_crosswalks() -> void:
	var schools_hit: Dictionary = {}
	for spec: Dictionary in SCHOOL_CROSSWALK_SPECS:
		var school_id: String = str(spec["school"])
		var cx: float = float(spec["cx"])
		var cz: float = float(spec["cz"])
		var raw_dir := Vector2(float(spec["dx"]), float(spec["dz"])).normalized()
		var hw: String = str(spec["hw"])
		var hrw: float = _road_half_width(hw)
		var z_tier: float = _road_z_tier(hw)
		var leg_mode: int = int(spec["leg_mode"])

		# Snap cleanly onto real traffic_lanes centerline when this road is an arterial/collector in WorldData!
		var snapped: Dictionary = _snap_to_traffic_lane(Vector2(cx, cz), raw_dir, 3.2)
		var center: Vector2 = snapped["pos"] as Vector2
		var dir: Vector2 = snapped["dir"] as Vector2
		var perp := Vector2(-dir.y, dir.x)

		# Verify crosswalk center hits real asphalt before emitting bars!
		var hc: Dictionary = _probe_real_asphalt(center.x, center.y, z_tier, 0.0)
		if not bool(hc["on_road"]):
			_stats["rejected_off_asphalt"] = int(_stats["rejected_off_asphalt"]) + 1
			continue

		# 1. High-visibility fluorescent-yellow continental crosswalk bars spanning strictly inside curb-to-curb asphalt
		var span_half: float = hrw - 1.15
		var n_bars: int = 10 if hrw >= 7.0 else (8 if hrw >= 5.8 else (7 if hrw >= 5.0 else 6))
		var bar_half_w: float = 0.27   # 0.54 m (21-24 in) official PBOT continental bar width
		var bar_half_l: float = 1.45   # 2.90 m (10 ft) official PBOT crosswalk stripe length
		var bars_placed: int = 0

		for bi in range(n_bars):
			var frac: float = 0.0 if n_bars <= 1 else (float(bi) / float(n_bars - 1) * 2.0 - 1.0)
			var lat_off: float = frac * span_half
			var bp: Vector2 = center + perp * lat_off
			var lat_frac: float = clampf(absf(lat_off) / maxf(hrw, 1.0), 0.0, 0.92)
			var res: Dictionary = _build_real_asphalt_decal_xf(
				bp.x, bp.y, dir, bar_half_w, bar_half_l, z_tier, lat_frac, LIFT_SCHOOL_CROSSWALK_M, true
			)
			if res.is_empty():
				continue
			var tone: float = _rng.randf_range(0.95, 1.04)
			var tint := Color(tone, tone, tone).srgb_to_linear()
			tint.a = 0.96
			var custom := Color(SCHOOL_MODE_BAR, _rng.randf(), 0.0, _rng.randf_range(0.20, 0.58))
			_school_decal_items.append([res["xf"] as Transform3D, tint, custom])
			bars_placed += 1

		if bars_placed < 3:
			continue

		_record_point("school_cw", center)
		_stats["school_crosswalks"] = int(_stats["school_crosswalks"]) + 1
		_stats["school_crosswalk_bars"] = int(_stats["school_crosswalk_bars"]) + bars_placed
		schools_hit[school_id] = true

		# 2. Fluorescent-yellow SCHOOL + XING pavement legends in approaching right-hand lane(s)
		# Note: in our spec, `dir` points INTO the block away from the adjacent intersection, so drivers
		# approaching the crosswalk from the block travel along `-dir`!
		var approach_dirs: Array[Vector2] = []
		if leg_mode >= 1:
			approach_dirs.append(-dir)
		if leg_mode <= -1 or leg_mode == 2:
			approach_dirs.append(dir)

		for ap_dir: Vector2 in approach_dirs:
			var driver_right := Vector2(-ap_dir.y, ap_dir.x)
			var lane_off: float = clampf(hrw * 0.46, 1.65, hrw - 1.55)
			var leg_hw: float = clampf(hrw * 0.30, 1.05, 1.32)
			var leg_hl: float = 1.32

			# Upstream order as driver approaches crosswalk: SCHOOL (15.8 m back) -> XING (11.2 m back) -> Crosswalk!
			var xing_p: Vector2 = center - ap_dir * 11.2 + driver_right * lane_off
			var school_p: Vector2 = center - ap_dir * 15.8 + driver_right * lane_off
			if _too_close("school_legend", xing_p, 6.5):
				continue

			var lat_f: float = clampf(lane_off / maxf(hrw, 1.0), 0.1, 0.85)
			var rx_res: Dictionary = _build_real_asphalt_decal_xf(
				xing_p.x, xing_p.y, ap_dir, leg_hw, leg_hl, z_tier, lat_f, LIFT_SCHOOL_CROSSWALK_M, true
			)
			if not rx_res.is_empty():
				var c_x := Color(1.0, 1.0, 1.0).srgb_to_linear()
				c_x.a = 0.95
				_school_decal_items.append([
					rx_res["xf"] as Transform3D,
					c_x,
					Color(SCHOOL_MODE_WORD_XING, _rng.randf(), 0.0, _rng.randf_range(0.18, 0.48)),
				])
				_record_point("school_legend", xing_p)
				_stats["school_legends"] = int(_stats["school_legends"]) + 1

			if not _too_close("school_legend", school_p, 5.2):
				var rs_res: Dictionary = _build_real_asphalt_decal_xf(
					school_p.x, school_p.y, ap_dir, leg_hw * 1.06, leg_hl, z_tier, lat_f, LIFT_SCHOOL_CROSSWALK_M, true
				)
				if not rs_res.is_empty():
					var c_s := Color(1.0, 1.0, 1.0).srgb_to_linear()
					c_s.a = 0.95
					_school_decal_items.append([
						rs_res["xf"] as Transform3D,
						c_s,
						Color(SCHOOL_MODE_WORD_SCHOOL, _rng.randf(), 0.0, _rng.randf_range(0.18, 0.48)),
					])
					_record_point("school_legend", school_p)
					_stats["school_legends"] = int(_stats["school_legends"]) + 1

		# 3. Official MUTCD S1-1 Yellow School-Zone Curb Signs flanking the crosswalk (strictly off asphalt, buildings & hero plazas!)
		for s_dir: Vector2 in [-dir, dir]:
			var driver_right := Vector2(-s_dir.y, s_dir.x)
			for curb_extra: float in [0.98, 0.72, 0.48]:
				var sp: Vector2 = center - s_dir * 2.8 + driver_right * (hrw + curb_extra)
				if _too_close("school_sign", sp, 13.0):
					break
				if _is_inside_hero(sp.x, sp.y, HERO_SIGN_MARGIN_M):
					_stats["rejected_hero_overlaps"] = int(_stats["rejected_hero_overlaps"]) + 1
					continue
				if _is_inside_building(sp.x, sp.y, 0.55):
					_stats["rejected_building_overlaps"] = int(_stats["rejected_building_overlaps"]) + 1
					continue
				# On desktop, ensure sign pole sits strictly OFF asphalt!
				if not OS.has_feature("web"):
					var ap_chk: Dictionary = _probe_real_asphalt(sp.x, sp.y, z_tier, 1.0)
					if bool(ap_chk["on_road"]):
						continue
				# Ground sign neatly at sidewalk/verge elevation using adjacent real road height + 0.14 m curb height!
				var y_road_ref: float = float(hc["y"])
				var y_dem: float = _sample_surface_y(sp.x, sp.y, "verge", z_tier, 1.0)
				var y_sign: float = y_dem if absf(y_dem - (y_road_ref + 0.14)) <= 0.25 else (y_road_ref + 0.14)
				# Face +Z pentagon front directly toward oncoming drivers (-s_dir)!
				var b_z := Vector3(-s_dir.x, 0.0, -s_dir.y).normalized()
				var b_x: Vector3 = Vector3.UP.cross(b_z).normalized()
				var xf_s := Transform3D(Basis(b_x, Vector3.UP, b_z), Vector3(sp.x, y_sign, sp.y))
				_school_sign_items.append([xf_s, Color(1.0, 1.0, 1.0, 1.0), Color(0.0, _rng.randf(), 0.0, 0.0)])
				_record_point("school_sign", sp)
				_stats["school_signs"] = int(_stats["school_signs"]) + 1
				break

	_stats["schools_covered"] = schools_hit.size()


func _snap_to_traffic_lane(p2: Vector2, nominal_dir: Vector2, max_snap_m: float) -> Dictionary:
	## Snaps a crosswalk center cleanly onto WorldData.traffic_lanes when an arterial/collector matches!
	var best_d2: float = max_snap_m * max_snap_m
	var best_q: Vector2 = p2
	var best_dir: Vector2 = nominal_dir
	for lane: Variant in _wd.traffic_lanes:
		if not (lane is Dictionary):
			continue
		var pts: Variant = (lane as Dictionary).get("pts", [])
		if not (pts is Array) or (pts as Array).size() < 2:
			continue
		var arr: Array = pts as Array
		for i in range(arr.size() - 1):
			var p0: Variant = arr[i]
			var p1: Variant = arr[i + 1]
			if not (p0 is Array) or not (p1 is Array) or (p0 as Array).size() < 2 or (p1 as Array).size() < 2:
				continue
			var a := Vector2(float(p0[0]), float(p0[1]))
			var b := Vector2(float(p1[0]), float(p1[1]))
			var seg_v := b - a
			if seg_v.length_squared() < 4.0:
				continue
			var sdir := seg_v.normalized()
			var dp: float = sdir.dot(nominal_dir)
			if absf(dp) < 0.85:
				continue
			var q: Vector2 = Geometry2D.get_closest_point_to_segment(p2, a, b)
			var d2: float = q.distance_squared_to(p2)
			if d2 < best_d2:
				best_d2 = d2
				best_q = q
				best_dir = sdir if dp >= 0.0 else -sdir
	return {"pos": best_q, "dir": best_dir.normalized()}


# =============================================================================
# 1B. WAVE 8B: EXPANDED PBOT NEIGHBORHOOD GREENWAY BIKE BOXES,
#     WHITE BICYCLE SHARROWS & 3D ASPHALT SPEED HUMPS W/ CHEVRONS!
# =============================================================================

func _near_any_greenway_crossing(p2: Vector2, min_dist: float) -> bool:
	if _near_any_intersection(p2, min_dist):
		return true
	var d2: float = min_dist * min_dist
	for row: Array in GREENWAY_BIKEBOX_CROSSINGS:
		var ix := Vector2(float(row[0]), float(row[1]))
		if ix.distance_squared_to(p2) < d2:
			return true
	return false


func _place_greenway_sharrows_and_speed_humps() -> void:
	# 1. Emerald-Green PBOT Bike Boxes at arterial crossings along all 6 Neighborhood Greenways
	for row: Array in GREENWAY_BIKEBOX_CROSSINGS:
		if int(_stats["greenway_bike_boxes"]) >= MAX_GREENWAY_BIKE_BOXES:
			break
		var ix := Vector2(float(row[0]), float(row[1]))
		var base_dir := Vector2(float(row[2]), float(row[3])).normalized()
		var hw: String = str(row[4])
		var hrw: float = _road_half_width(hw)
		var z_tier: float = _road_z_tier(hw)

		for sgn: float in [1.0, -1.0]:
			if int(_stats["greenway_bike_boxes"]) >= MAX_GREENWAY_BIKE_BOXES:
				break
			var travel_dir: Vector2 = base_dir * sgn
			var driver_right := Vector2(-travel_dir.y, travel_dir.x)
			var setback_m: float = 14.5 if hrw >= 5.2 else 12.6
			var lane_off: float = hrw - 2.05
			var pos2: Vector2 = ix - travel_dir * setback_m + driver_right * lane_off

			if ST9_KEEP_CLEAR_RECT.has_point(pos2):
				continue
			if _too_close("bike", pos2, 12.0) or _too_close("school_cw", pos2, 14.0) or _too_close("school_legend", pos2, 7.0):
				continue

			var lat_frac: float = clampf(lane_off / maxf(hrw, 1.0), 0.1, 0.90)
			var res: Dictionary = _build_real_asphalt_decal_xf(
				pos2.x, pos2.y, travel_dir, 1.55, 1.85, z_tier, lat_frac, LIFT_BIKE_BOX_M, true
			)
			if res.is_empty():
				continue
			var tint := Color(
				_rng.randf_range(0.93, 1.07),
				_rng.randf_range(0.95, 1.07),
				_rng.randf_range(0.93, 1.05)
			).srgb_to_linear()
			tint.a = 0.96
			var custom := Color(MODE_BIKE_BOX, _rng.randf(), _rng.randf_range(0.06, 0.40), _rng.randf_range(0.28, 0.76))
			var gbi: int = 0 if pos2.x < 0.0 else 1
			(_greenway_buckets[gbi] as Array).append([res["xf"] as Transform3D, tint, custom])
			_record_point("bike", pos2)
			_stats["greenway_bike_boxes"] = int(_stats["greenway_bike_boxes"]) + 1

	# 2. PBOT Neighborhood Greenway White Sharrows & 3D Parabolic Asphalt Speed Humps along all 6 corridors!
	var sharrow_side_toggle: int = 0
	for corr: Dictionary in GREENWAY_CORRIDORS:
		var pts: Array = corr["pts"] as Array
		var hw: String = str(corr["hw"])
		var allow_humps: bool = bool(corr["humps"])
		var hrw: float = _road_half_width(hw)
		var z_tier: float = _road_z_tier(hw)

		var sharrow_step: float = 68.0
		var hump_step: float = 138.0
		var next_sharrow: float = 24.0
		var next_hump: float = 48.0
		var cum: float = 0.0

		for i in range(pts.size() - 1):
			var p0: Array = pts[i] as Array
			var p1: Array = pts[i + 1] as Array
			var a := Vector2(float(p0[0]), float(p0[1]))
			var b := Vector2(float(p1[0]), float(p1[1]))
			var delta := b - a
			var seg_len: float = delta.length()
			if seg_len < 12.0:
				continue
			var dir := delta / seg_len
			var seg_end: float = cum + seg_len

			# --- Greenway Bicycle Sharrows ---
			while next_sharrow < seg_end and int(_stats["greenway_sharrows"]) < MAX_GREENWAY_SHARROWS:
				var t_s: float = clampf((next_sharrow - cum) / seg_len, 0.0, 1.0)
				var base_p: Vector2 = a.lerp(b, t_s)
				next_sharrow += sharrow_step
				sharrow_side_toggle += 1
				var travel_dir: Vector2 = dir if (sharrow_side_toggle % 2 == 0) else -dir
				var driver_right := Vector2(-travel_dir.y, travel_dir.x)
				var lane_off: float = clampf(hrw * 0.45, 1.55, hrw - 1.65)
				var pos2: Vector2 = base_p + driver_right * lane_off

				if ST9_KEEP_CLEAR_RECT.has_point(pos2):
					continue
				if _near_any_greenway_crossing(pos2, hrw + 15.0):
					continue
				if _too_close("bike", pos2, 22.0) or _too_close("school_cw", pos2, 16.0) or _too_close("school_legend", pos2, 10.0):
					continue

				var lat_f: float = clampf(lane_off / maxf(hrw, 1.0), 0.1, 0.85)
				var res: Dictionary = _build_real_asphalt_decal_xf(
					pos2.x, pos2.y, travel_dir, 0.96, 1.68, z_tier, lat_f, LIFT_GREENWAY_SHARROW_M, true
				)
				if res.is_empty():
					continue
				var tint := Color(
					_rng.randf_range(0.92, 1.06),
					_rng.randf_range(0.94, 1.06),
					_rng.randf_range(0.92, 1.05)
				).srgb_to_linear()
				tint.a = 0.95
				var custom := Color(MODE_BIKE_BOX, _rng.randf(), _rng.randf_range(0.62, 0.95), _rng.randf_range(0.24, 0.72))
				var gbi: int = 0 if pos2.x < 0.0 else 1
				(_greenway_buckets[gbi] as Array).append([res["xf"] as Transform3D, tint, custom])
				_record_point("bike", pos2)
				_stats["greenway_sharrows"] = int(_stats["greenway_sharrows"]) + 1

			# --- 3D PBOT Asphalt Speed Humps w/ White Chevron Arrows ---
			while allow_humps and next_hump < seg_end and int(_stats["speed_humps"]) < MAX_SPEED_HUMPS:
				var t_h: float = clampf((next_hump - cum) / seg_len, 0.0, 1.0)
				var hp: Vector2 = a.lerp(b, t_h)
				next_hump += hump_step

				if ST9_KEEP_CLEAR_RECT.has_point(hp):
					continue
				if _near_any_greenway_crossing(hp, hrw + 24.0):
					continue
				if _too_close("school_cw", hp, 20.0) or _too_close("school_legend", hp, 12.0) or _too_close("bike", hp, 11.0):
					continue
				if _too_close("speed_hump", hp, 95.0):
					continue

				# Probe center + 4 corners of the 6.5 m x 3.6 m hump strictly on real asphalt!
				var hres: Dictionary = _build_real_asphalt_decal_xf(
					hp.x, hp.y, dir, 3.05, 1.65, z_tier, 0.0, 0.002, true
				)
				if hres.is_empty():
					continue
				# Re-extract unit orientation (without half_w / half_l scaling, since _speed_hump_mesh is real-meter sized!)
				var raw_xf: Transform3D = hres["xf"] as Transform3D
				var bx_u: Vector3 = raw_xf.basis.x.normalized()
				var by_u: Vector3 = raw_xf.basis.y.normalized()
				var bz_u: Vector3 = raw_xf.basis.z.normalized()
				var hump_xf := Transform3D(Basis(bx_u, by_u, bz_u), raw_xf.origin)
				var custom_h := Color(0.0, _rng.randf(), 0.0, _rng.randf_range(0.22, 0.68))
				_speed_hump_items.append([hump_xf, Color(1.0, 1.0, 1.0, 1.0), custom_h])
				_record_point("speed_hump", hp)
				_stats["speed_humps"] = int(_stats["speed_humps"]) + 1

			cum = seg_end


# =============================================================================
# 1C. PBOT EMERALD-GREEN BIKE BOXES & SHARROW CONFLICT LANES (~24-30)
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

			# Keep Station 9 white KEEP CLEAR paint box, school zones & speed humps clean & unoccluded
			if ST9_KEEP_CLEAR_RECT.has_point(pos2):
				continue
			if _too_close("bike", pos2, 5.5) or _too_close("school_cw", pos2, 7.5) or _too_close("school_legend", pos2, 5.5) or _too_close("speed_hump", pos2, 6.0):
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
