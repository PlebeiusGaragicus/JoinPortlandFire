class_name PortlandMicroLandscaping
extends Node3D
## Wave 8B — City-Wide Southeast & Inner Northeast Portland Micro-Landscaping, ADA Tactile Domes & Hero Guards.
##
## Dresses up to ~1,180 residential & neighborhood lots across Core Station 9, Sunnyside, Richmond,
## Laurelhurst, Buckman & Mt. Tabor with authentic Portland streetscape micro-details:
##   1. Dark Oregon Cedar Bark-Dust Planting Beds & Street-Tree Root Wells (draped +0.035 m over DEM)
##   2. Concrete Driveway Aprons, Curb Cuts & Stepped Concrete Front Walks (zero asphalt overlap!)
##   3. Craftsman Porch Details: wooden & wrought-iron porch railings, porch steps, curbside mailboxes,
##      terracotta/cedar porch planters w/ PNW foliage, and brushed-brass embossed house-number plaques
##   4. Overhead PGE Utility Service Drops (pole-to-eave catenary triplex & weatherhead masts)
##   5. Official Portland PBOT Yellow ADA Truncated-Dome Tactile Ramps across ALL 9 major arterials
##      (Hawthorne, Belmont, Stark, Division, Burnside, Chavez, Powell, 28th, 50th), plus 1.52-3.04 m
##      concrete sidewalk expansion joints & weathered curb reveals!
##   6. Strict geometric exclusion against ALL `PortlandV16HeroLandmarks.HERO_SPECS` (`shell_cut` +
##      `shell_cuts` grown by 1.5 m) so ZERO residential micro-landscaping ever enters a Wave 3A-6 hero!
##
## Performance Guard:
##   - Strictly <= 38 batched MultiMesh / ArrayMesh draw calls (budget <= 40!)
##   - Zero shadow casters on ground mulch, concrete walks, ADA domes, expansion joints, curb reveals, wires & porch details
##   - Visibility cull: 125 m wires/ADA domes, 120 m curb reveals, 115 m expansion joints, 105 m walks/aprons, 90 m bark-dust, 85 m porch details
##   - Setup < 1.2 s!
##
## Usage (main.gd):
##     var micro_land := PortlandMicroLandscaping.new()
##     add_child(micro_land)
##     micro_land.setup(world_data, weather_ctrl, v5_inst)

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const OVERRIDES_REL_DIR: String = "../data/building_overrides"

const BARK_CULL_M: float = 90.0
const WALK_CULL_M: float = 105.0
const PORCH_CULL_M: float = 85.0
const WIRE_CULL_M: float = 125.0
const ADA_CULL_M: float = 125.0            ## V16/Wave 8B: ADA yellow tactile warning domes across 9 arterials
const JOINT_CULL_M: float = 115.0          ## Sidewalk concrete expansion joints
const CURB_REVEAL_CULL_M: float = 120.0    ## Weathered concrete curb reveals
const BARK_LIFT_M: float = 0.035
const WALK_LIFT_M: float = 0.044
const CURB_MARGIN_M: float = 0.35
const SIDEWALK_PANEL_M: float = 1.52       ## 5 ft standard Portland PBOT poured concrete panel spacing
const CURB_SECTION_M: float = 3.04         ## 10 ft standard Portland concrete curb pour spacing
const ADA_PAD_W: float = 1.20              ## Official PBOT 48 in x 24 in detectable warning panel
const ADA_PAD_D: float = 0.62
const ADA_PAD_H: float = 0.018
const ROAD_CELL_M: float = 64.0
const POLE_CELL_M: float = 48.0
const BARK_SKIP_CELL_M: float = 16.0
const BLDG_CELL_M: float = 48.0
const BLDG_OBB_MARGIN_M: float = 0.35      ## V16 Phase 1C: +0.35 m strict rotated-OBB clearance!
const HERO_EXCLUDE_MARGIN_M: float = 1.50  ## Wave 8B: +1.5 m strict exclusion envelope around ALL HERO_SPECS!
const PORCH_MIN_ELEV_M: float = 0.10       ## Wave P1-C: elevated doorway/porch threshold requiring stepped stairs
const PORCH_MAX_RISER_M: float = 0.18      ## Building-code max riser height (<= 0.18 m)
const PORCH_TREAD_DEPTH_M: float = 0.32    ## Generous tread depth (>= 0.30 m)
const PORCH_STOOP_DEPTH_M: float = 0.42    ## Solid top porch landing slab depth
const PORCH_STEP_WIDTH_M: float = 1.56     ## Full width of concrete/timber porch staircase
const PORCH_COLLIDER_CELL_M: float = 72.0  ## Spatial cell size for fallback Layer-1 porch stair StaticBody3Ds
const WALKIN_DOOR_CELL_M: float = 32.0     ## Spatial hash cell for walk-in doorway clear corridors
const QUAD_SPLIT_X: float = -36.0
const QUAD_SPLIT_Z: float = 0.0
const RAMP_INTERVAL_S: float = 0.6

const MAX_LOTS: int = 1180
const MAX_TREE_WELLS: int = 520
const POLE_ATTACH_H_M: float = 8.65       # Matches power_pole_pge.glb secondary neutral service spool
const TELECOM_ATTACH_H_M: float = 7.55    # Matches lower telecom/fiber lash height

# Station 9 hero apron & Fred Meyer exclusion zones
const STATION9_LOT := Rect2(-47.0, -37.0, 74.0, 59.0)
const STATION9_APRON_EXCLUDE := Rect2(-46.5, -18.5, 42.0, 34.0)
const STATION9_WIRE_CLEAR := Rect2(-46.5, -20.0, 64.0, 38.0)
const FRED_MEYER_LOT := Rect2(-165.0, -256.0, 115.0, 92.0)

## Wave 8B OSM-verified arterial backbones across ALL 9 major FMA 09 arterials:
## Chavez, Hawthorne, Belmont, Stark, Division, Burnside, Powell, 28th Ave & 50th Ave!
const ARTERIAL_BACKBONES: Array[Dictionary] = [
	{
		"name": "chavez", "hw": 7.35, "z_tier": 0.040,
		"pts": [
			[-64.0, -1730.0], [-53.1, -1431.9], [-55.0, -961.7], [-49.1, -654.7],
			[-48.1, -608.4], [-45.6, -486.1], [-44.3, -416.2], [-46.1, -357.1],
			[-46.2, -288.7], [-46.6, -226.6], [-41.9, -216.7], [-38.8, -156.2],
			[-37.0, -120.0], [-36.3, -22.5], [-31.4, 206.6], [-29.6, 286.0],
			[-28.4, 344.2], [-22.9, 650.9], [-22.3, 808.5], [-21.0, 1465.0],
		],
	},
	{
		"name": "hawthorne", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-1544.9, -160.3], [-972.4, -159.5], [-566.5, -157.7], [-413.3, -157.1],
			[-337.5, -157.1], [-271.6, -156.9], [-167.3, -156.5], [-125.6, -156.2],
			[-38.8, -156.2], [62.0, -155.7], [167.3, -155.6], [246.2, -155.4],
			[550.0, -154.9], [774.1, -153.8], [819.6, -152.2], [836.0, -142.7],
			[863.1, -153.3], [1216.3, -152.5],
		],
	},
	{
		"name": "belmont_w", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-1488.3, -647.5], [-1391.6, -642.4], [-1364.6, -645.8], [-1074.2, -643.4],
			[-887.5, -646.7], [-564.7, -646.6], [-360.0, -645.2], [-163.5, -644.4],
			[-86.4, -644.4], [-49.1, -654.7],
		],
	},
	{
		"name": "belmont_e", "hw": 5.35, "z_tier": 0.022,
		"pts": [
			[-49.1, -654.7], [-14.5, -659.6], [224.6, -659.0], [552.2, -657.9],
			[866.8, -658.2], [1186.9, -656.1], [1226.5, -674.8], [1588.7, -680.1],
		],
	},
	{
		"name": "stark", "hw": 5.35, "z_tier": 0.022,
		"pts": [
			[-1513.3, -965.6], [-1152.1, -964.5], [-971.0, -963.6], [-562.8, -962.5],
			[-65.0, -961.8], [144.5, -957.7], [482.6, -959.9], [805.8, -959.1],
			[1155.7, -958.6], [1561.3, -957.5],
		],
	},
	{
		"name": "division", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-1492.9, 648.0], [-1194.8, 648.7], [-961.3, 649.1], [-565.3, 649.8],
			[-350.0, 650.2], [-22.9, 650.9], [193.3, 650.9], [247.2, 634.9],
			[285.1, 600.9], [696.8, 593.9], [1043.5, 591.7], [1537.5, 587.4],
		],
	},
	{
		"name": "burnside", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[-1543.2, -1358.9], [-1166.5, -1359.8], [-986.8, -1359.3], [-437.7, -1358.5],
			[-303.6, -1377.5], [-193.8, -1412.0], [-137.4, -1425.3], [-53.1, -1431.9],
			[-3.4, -1429.1], [51.7, -1418.3], [152.7, -1389.7], [225.0, -1355.7],
			[260.8, -1346.9], [302.3, -1349.8], [374.6, -1377.9], [439.6, -1386.5],
			[529.2, -1385.7], [597.4, -1364.9], [676.7, -1362.2], [1157.3, -1361.0],
			[1563.6, -1359.0],
		],
	},
	{
		"name": "powell", "hw": 7.35, "z_tier": 0.040,
		"pts": [
			[-1540.0, 1338.0], [-1351.0, 1409.5], [-1162.0, 1434.5], [-1035.0, 1478.0],
			[-550.0, 1482.0], [-21.0, 1480.0], [170.0, 1460.5], [275.0, 1454.5],
			[608.5, 1455.2], [857.8, 1456.0], [1038.1, 1461.1], [1272.8, 1462.5],
			[1560.0, 1463.0],
		],
	},
	{
		"name": "ave_28th_n", "hw": 5.35, "z_tier": 0.022,
		"pts": [[-1161.7, -1785.0], [-1166.5, -1359.8], [-1171.7, -964.6]],
	},
	{
		"name": "ave_28th_s", "hw": 4.55, "z_tier": 0.012,
		"pts": [[-1152.1, -964.5], [-1153.4, -645.2], [-1155.7, -159.2]],
	},
	{
		"name": "ave_28th_div", "hw": 4.55, "z_tier": 0.012,
		"pts": [[-1194.8, 648.7], [-1192.6, 1424.7]],
	},
	{
		"name": "ave_50th_n", "hw": 4.55, "z_tier": 0.012,
		"pts": [[805.1, -1361.9], [805.8, -959.1]],
	},
	{
		"name": "ave_50th_mid", "hw": 4.55, "z_tier": 0.012,
		"pts": [[867.1, -656.9], [867.7, -401.9]],
	},
	{
		"name": "ave_50th_s", "hw": 6.15, "z_tier": 0.030,
		"pts": [
			[855.7, -152.8], [836.0, -142.7], [842.1, -126.0], [864.0, 297.2],
			[868.9, 559.7], [886.5, 625.5], [884.9, 988.6], [857.7, 1111.5], [857.8, 1452.6],
		],
	},
]

## Wave 8B expanded pedestrian corridors for concrete sidewalk expansion joints & curb reveals across
## Station 9, Sunnyside, Richmond, Laurelhurst, Buckman & Mt. Tabor!
## "joint_step": 1.52 m (5 ft) on dense core blocks, 3.04 m (10 ft) on outer extensions for lean GPU instance count.
const CORE_PED_CORRIDORS: Array[Dictionary] = [
	{
		"name": "hawthorne_core", "hw": 6.15, "z_tier": 0.030, "joint_step": 1.52,
		"pts": [
			[-413.3, -157.1], [-337.5, -157.1], [-271.6, -156.9], [-167.3, -156.5],
			[-125.6, -156.2], [-38.8, -156.2], [62.0, -155.7], [167.3, -155.6], [246.2, -155.4],
		],
	},
	{
		"name": "hawthorne_outer_w", "hw": 6.15, "z_tier": 0.030, "joint_step": 3.04,
		"pts": [[-1160.0, -159.2], [-972.4, -159.5], [-566.5, -157.7], [-413.3, -157.1]],
	},
	{
		"name": "hawthorne_outer_e", "hw": 6.15, "z_tier": 0.030, "joint_step": 3.04,
		"pts": [[246.2, -155.4], [550.0, -154.9], [774.1, -153.8], [863.1, -153.3]],
	},
	{
		"name": "chavez_core", "hw": 7.35, "z_tier": 0.040, "joint_step": 1.52,
		"pts": [
			[-49.1, -665.0], [-49.1, -654.7], [-48.1, -608.4], [-45.6, -486.1],
			[-44.3, -416.2], [-46.1, -357.1], [-46.2, -288.7], [-46.6, -226.6],
			[-41.9, -216.7], [-38.8, -156.2], [-37.0, -120.0], [-36.3, -22.5], [-34.4, 65.0],
		],
	},
	{
		"name": "chavez_outer_n", "hw": 7.35, "z_tier": 0.040, "joint_step": 3.04,
		"pts": [[-55.0, -961.7], [-49.1, -665.0]],
	},
	{
		"name": "chavez_outer_s", "hw": 7.35, "z_tier": 0.040, "joint_step": 3.04,
		"pts": [[-34.4, 65.0], [-31.4, 206.6], [-29.6, 286.0], [-22.9, 650.9]],
	},
	{
		"name": "belmont_corridor", "hw": 6.15, "z_tier": 0.030, "joint_step": 3.04,
		"pts": [[-973.0, -645.5], [-564.7, -646.6], [-163.5, -644.4], [-49.1, -654.7]],
	},
	{
		"name": "belmont_east", "hw": 5.35, "z_tier": 0.022, "joint_step": 3.04,
		"pts": [[-49.1, -654.7], [-14.5, -659.6], [552.2, -657.9], [933.0, -656.8]],
	},
	{
		"name": "division_corridor", "hw": 6.15, "z_tier": 0.030, "joint_step": 3.04,
		"pts": [
			[-1180.0, 648.7], [-565.3, 649.8], [-22.9, 650.9], [193.3, 650.9],
			[247.2, 634.9], [285.1, 600.9], [696.8, 593.9], [1043.5, 591.7],
		],
	},
	{
		"name": "stark_corridor", "hw": 5.35, "z_tier": 0.022, "joint_step": 3.04,
		"pts": [[-1152.1, -964.5], [-562.8, -962.5], [-65.0, -961.8], [144.5, -957.7], [558.0, -959.7]],
	},
	{
		"name": "burnside_laurelhurst", "hw": 6.15, "z_tier": 0.030, "joint_step": 3.04,
		"pts": [
			[-1166.5, -1359.8], [-437.7, -1358.5], [-303.6, -1377.5], [-193.8, -1412.0],
			[-53.1, -1431.9], [51.7, -1418.3], [152.7, -1389.7], [260.8, -1346.9],
		],
	},
]

# Core neighborhood coverage + Wave 8B 5-neighborhood balanced expansion (Sunnyside, Richmond, Laurelhurst, Buckman, Mt. Tabor!)
const CORE_SQUARE := Rect2(-265.0, -265.0, 440.0, 530.0)     # x in [-265..175], z in [-265..265]
const CHAVEZ_STRIP := Rect2(-115.0, -700.0, 145.0, 1400.0)   # x in [-115..30], z in [-700..700]
const SUNNYSIDE_RECT := Rect2(-960.0, -965.0, 920.0, 810.0)  # x in [-960..-40], z in [-965..-155]
const RICHMOND_RECT := Rect2(-320.0, -155.0, 1280.0, 920.0)  # x in [-320..960], z in [-155..765]
const LAURELHURST_RECT := Rect2(-780.0, -1760.0, 1400.0, 795.0) # x in [-780..620], z in [-1760..-965]
const BUCKMAN_RECT := Rect2(-1460.0, -1360.0, 680.0, 2000.0) # x in [-1460..-780], z in [-1360..640]
const MT_TABOR_RECT := Rect2(260.0, -1240.0, 1200.0, 1880.0) # x in [260..1460], z in [-1240..640]
const EXPANDED_ENVELOPE := Rect2(-1480.0, -1780.0, 2960.0, 2600.0)

# Compact verified OSM road network across core Station 9 / Hawthorne / Belmont / Division / Chavez:
# [ax, az, bx, bz, half_width]
const CORE_ROADS: Array[float] = [
	# SE Cesar E. Chavez Blvd
	-55.0, -961.7, -49.1, -654.7, 7.6,   -49.1, -654.7, -48.1, -608.4, 7.6,
	-48.1, -608.4, -45.6, -486.1, 7.6,   -45.6, -486.1, -44.3, -416.2, 7.6,
	-44.3, -416.2, -46.1, -357.1, 7.6,   -46.1, -357.1, -46.2, -288.7, 7.6,
	-46.2, -288.7, -46.6, -226.6, 7.6,   -46.6, -226.6, -41.9, -216.7, 7.6,
	-41.9, -216.7, -38.8, -156.2, 7.6,   -38.8, -156.2, -37.0, -120.0, 7.6,
	-37.0, -120.0, -36.3, -22.5, 7.6,    -36.3, -22.5, -31.4, 206.6, 7.6,
	-31.4, 206.6, -29.6, 286.0, 7.6,     -29.6, 286.0, -28.4, 344.2, 7.6,
	-28.4, 344.2, -22.9, 650.9, 7.6,     -22.9, 650.9, -22.3, 808.5, 7.6,
	# Major E-W arterials: Belmont, Hawthorne, Division
	-360.0, -645.2, -86.4, -644.4, 6.2,  -86.4, -644.4, -49.1, -654.7, 6.2,
	-49.1, -654.7, -14.5, -659.6, 5.4,   -14.5, -659.6, 224.6, -659.0, 5.4,
	-337.5, -157.1, -38.8, -156.2, 6.2,  -38.8, -156.2, 246.2, -155.4, 6.2,
	-350.0, 650.2, -22.9, 650.9, 6.2,    -22.9, 650.9, 207.6, 650.5, 6.2,
	# N-S neighborhood avenues (36th, 37th, 38th, 40th, 41st, 42nd)
	-337.5, -157.1, -339.4, 206.3, 4.55,
	-275.6, -725.0, -276.4, -249.3, 4.55, -276.4, -249.3, -271.6, -156.9, 4.55,
	-271.6, -156.9, -265.8, -89.9, 4.55,  -265.8, -89.9, -266.0, 126.1, 4.55,
	-266.0, 126.1, -264.6, 286.0, 4.55,   -264.6, 286.0, -263.6, 650.5, 4.55,
	-162.3, -724.0, -163.5, -644.4, 4.55, -163.5, -644.4, -164.8, -486.4, 4.55,
	-168.1, -407.7, -167.3, -156.5, 4.55, -125.6, -156.2, -125.0, 650.6, 4.55,
	-151.3, 650.6, -151.3, 888.1, 4.55,
	46.0, -725.0, 47.3, -659.3, 4.55,     90.7, -659.1, 90.6, -578.8, 4.55,
	63.3, -485.9, 62.0, -155.7, 4.55,     87.6, -155.6, 86.1, 207.1, 4.55,
	62.0, 419.6, 68.2, 650.7, 4.55,
	169.0, -485.7, 168.6, -192.1, 4.55,   168.6, -192.1, 166.7, -73.0, 4.55,
	166.7, -73.0, 166.5, 207.4, 4.55,     166.5, 207.4, 164.8, 286.9, 4.55,
	152.8, 286.9, 159.8, 650.7, 4.55,     149.5, 650.7, 148.7, 888.2, 4.55,
	# E-W neighborhood streets (Morrison -> Yamhill -> Taylor -> Salmon -> Main -> Madison -> Clay -> Market -> Mill -> Stephens -> Harrison -> Lincoln -> Grant -> Sherman -> Caruthers -> Ivon)
	-300.0, -724.6, -50.4, -724.6, 4.55,  -300.0, -565.8, -47.2, -565.3, 4.55,
	-47.5, -581.8, 227.6, -578.3, 4.55,   -300.0, -486.4, 169.0, -485.7, 4.55,
	-300.0, -408.0, 168.6, -406.9, 4.55,  -300.0, -328.0, 190.4, -327.3, 4.55,
	-300.0, -249.3, -168.4, -247.9, 4.55, -40.5, -248.0, 217.3, -248.3, 4.55,
	-265.8, -89.9, -169.5, -90.1, 4.55,   32.6, -87.4, 87.8, -90.4, 4.55,
	166.7, -73.0, 260.0, -72.8, 4.55,     -265.6, -22.2, -36.3, -22.5, 4.55,
	-266.2, 47.4, -125.8, 47.8, 4.55,     -266.0, 126.1, -32.8, 127.9, 4.55,
	-300.0, 206.3, 243.9, 207.3, 4.55,    -270.1, 285.5, 234.9, 286.9, 4.55,
	-28.4, 344.2, 254.8, 344.3, 4.55,     -300.0, 365.1, -125.0, 365.1, 4.55,
	-125.0, 420.7, 154.2, 419.8, 4.55,    -264.1, 442.0, -125.0, 441.4, 4.55,
	-264.0, 495.5, -125.0, 495.7, 4.55,   -25.1, 496.2, 155.6, 495.8, 4.55,
	-264.0, 571.8, -125.0, 572.3, 4.55,   -23.4, 572.7, 158.5, 572.8, 4.55,
	-151.2, 730.2, 150.0, 729.8, 4.55,
]

# Wave 8B OSM-verified residential street grid across Sunnyside, Richmond, Laurelhurst, Buckman & Mt. Tabor!
# Compact 4-float tuples [ax, az, bx, bz] (all standard residential half-width = 4.55 m, z_tier = 0.012)
const OUTER_NEIGHBORHOOD_ROADS: Array[float] = [
	-1322.6, -1759.0, -1321.6, -1595.8,   -1322.5, -1437.2, -1323.9, -1358.3,   -1228.7, -1758.9, -1240.6, -1685.0,
	-1240.6, -1685.0, -1242.5, -1541.9,   -1059.9, -1758.8, -1060.7, -1359.7,   -949.8, -1770.3, -951.4, -1359.1,
	-839.7, -1769.9, -841.3, -1358.7,   -729.0, -1787.2, -730.9, -1358.4,   75.7, -1754.5, 78.3, -1654.4,
	134.5, -1585.9, 145.2, -1514.0,   145.2, -1514.0, 178.5, -1423.8,   274.1, -1765.4, 274.8, -1597.1,
	274.8, -1597.1, 319.7, -1507.6,   335.5, -1444.6, 342.9, -1365.4,   393.7, -1753.0, 393.0, -1381.3,
	482.7, -1752.9, 482.6, -1386.7,   749.0, -1744.1, 752.8, -1605.9,   805.4, -1605.7, 805.1, -1361.9,
	945.4, -1763.1, 944.3, -1361.5,   1051.7, -1762.6, 1053.0, -1377.0,   1157.1, -1773.8, 1157.3, -1361.0,
	1248.9, -1761.9, 1247.3, -1360.7,   1323.0, -1761.8, 1321.3, -1360.4,   1411.1, -1761.4, 1407.6, -1360.2,
	1488.3, -1514.1, 1486.1, -1360.1,   -1483.4, -1438.2, -522.6, -1441.5,   -446.4, -1440.1, -361.7, -1449.9,
	-361.7, -1449.9, -186.7, -1499.5,   -186.7, -1499.5, -81.3, -1514.5,   -81.3, -1514.5, 283.7, -1512.9,
	574.3, -1462.9, 804.4, -1462.9,   862.0, -1446.6, 1151.1, -1445.9,   1163.7, -1439.3, 1322.0, -1438.9,
	-1164.3, -1521.6, -705.9, -1521.2,   -705.9, -1521.2, -578.8, -1545.7,   -378.0, -1527.9, -196.6, -1577.9,
	-196.6, -1577.9, -77.4, -1593.6,   -77.4, -1593.6, 292.0, -1592.6,   393.6, -1567.3, 574.6, -1566.9,
	574.4, -1528.1, 695.4, -1527.4,   804.9, -1525.2, 1156.9, -1525.5,   1163.2, -1515.5, 1322.1, -1515.2,
	1408.9, -1514.4, 1488.3, -1514.1,   -1482.7, -1596.7, -714.0, -1600.7,   -714.0, -1600.7, -647.1, -1616.5,
	574.6, -1605.3, 1157.0, -1604.7,   1163.9, -1591.3, 1367.5, -1591.0,   -1321.7, -1675.1, -1170.8, -1674.8,
	-1155.1, -1680.8, -730.4, -1679.1,   -730.4, -1679.1, -436.7, -1601.7,   -436.7, -1601.7, -340.7, -1617.9,
	-340.7, -1617.9, -201.4, -1658.9,   -201.4, -1658.9, -105.6, -1670.9,   -105.6, -1670.9, 294.3, -1671.1,
	294.3, -1671.1, 393.6, -1652.3,   574.1, -1685.7, 1156.7, -1684.2,   1156.8, -1660.3, 1366.4, -1659.3,
	-529.7, -1782.5, -525.9, -1683.4,   -525.9, -1683.4, -498.9, -1550.0,   -499.1, -1435.7, -499.9, -1357.7,
	-451.3, -1772.4, -445.9, -1690.0,   -445.9, -1690.0, -423.2, -1602.1,   -206.7, -1711.3, -165.4, -1630.7,
	-371.7, -1775.3, -368.3, -1703.3,   -353.2, -1645.3, -320.5, -1579.8,   -320.5, -1579.8, -274.2, -1523.4,
	233.6, -1513.4, 257.0, -1434.9,   257.0, -1434.9, 260.8, -1346.9,   -608.4, -1789.0, -604.6, -1644.5,
	-291.0, -1723.9, -266.5, -1643.1,   -1478.2, -160.0, -1477.1, 648.1,   -1391.6, -642.4, -1392.9, -357.1,
	-1400.6, -249.9, -1399.9, -163.2,   -1410.1, -150.6, -1408.7, 241.6,   -1411.6, 648.2, -1412.1, 806.7,
	-1323.9, -1358.3, -1324.8, -964.9,   -1311.0, -957.5, -1317.1, -645.8,   -1312.9, -637.8, -1314.1, -159.8,
	-1334.4, 95.8, -1334.9, 235.1,   -1345.6, 250.4, -1345.7, 640.6,   -1247.5, -1278.8, -1248.2, -964.8,
	-1232.0, -964.8, -1236.4, 95.7,   -1260.6, 95.8, -1258.8, 242.1,   -1273.9, 648.6, -1274.3, 789.1,
	-1152.1, -964.5, -1155.7, -159.2,   -1188.9, 95.7, -1189.2, 242.3,   -1194.8, 648.7, -1195.2, 788.8,
	-1123.8, 242.4, -1123.1, 640.7,   -1115.6, 656.2, -1115.7, 857.9,   -1059.2, -1163.8, -1061.1, -963.8,
	-1072.4, -956.4, -1078.1, 242.4,   -1046.4, 242.4, -1046.2, 429.5,   -1036.3, 649.0, -1036.7, 789.0,
	-986.8, -1351.9, -979.9, -963.6,   -971.5, -158.7, -966.4, 640.2,   -957.5, 655.6, -957.1, 789.1,
	-910.4, -1359.1, -902.9, -963.4,   -839.6, -1275.8, -830.0, -963.1,   -887.5, -646.7, -888.0, -409.5,
	-894.0, -327.2, -889.9, 484.1,   -877.7, 649.4, -878.0, 783.6,   -730.9, -1358.4, -731.1, -1280.5,
	-764.3, -1274.9, -753.6, -962.9,   -780.6, -838.8, -781.8, -409.1,   -809.8, -327.2, -813.5, 38.3,
	-812.2, 194.0, -806.4, 637.9,   -799.4, 655.9, -798.9, 789.5,   -731.8, -409.0, -731.8, -158.1,
	-722.9, -149.8, -723.5, 489.8,   -590.9, -1276.5, -672.8, -1117.2,   -672.0, -1053.0, -672.9, -408.8,
	-667.8, -324.6, -668.2, -157.9,   -644.1, -157.8, -643.4, 123.9,   -719.4, 649.6, -719.5, 822.8,
	-640.1, 649.7, -640.5, 797.0,   -562.8, -962.5, -564.4, 789.8,   -470.2, -1072.1, -470.5, -725.3,
	-457.7, -717.4, -459.4, -157.4,   -493.2, -157.5, -494.7, 205.8,   -487.8, 649.9, -488.9, 805.3,
	-413.3, -157.1, -411.1, 650.0,   -385.4, 650.2, -384.5, 815.6,   -350.8, -565.8, -351.6, -157.1,
	-337.5, -157.1, -339.4, 206.3,   -304.9, 650.4, -304.9, 803.0,   -274.4, -1072.2, -276.6, -166.9,
	-265.8, -89.9, -263.6, 650.5,   -225.8, 650.6, -226.4, 808.5,   -161.7, -962.2, -166.3, -486.4,
	-125.6, -156.2, -125.0, 650.6,   -151.3, 650.6, -151.0, 808.5,   90.7, -659.1, 90.6, -578.8,
	62.0, 419.6, 68.2, 650.7,   182.0, -1378.3, 180.4, -964.8,   144.5, -957.7, 147.6, -741.2,
	154.2, 344.3, 159.8, 650.7,   149.3, 659.2, 148.7, 808.9,   220.1, -960.6, 220.5, -667.4,
	227.7, -651.9, 227.5, -485.7,   246.2, -155.4, 243.9, 207.3,   243.9, 207.3, 254.6, 292.5,
	254.6, 292.5, 257.2, 588.4,   353.8, -960.2, 355.6, -658.3,   301.6, -310.6, 309.9, -155.3,
	325.6, -155.2, 322.3, 207.9,   322.3, 207.9, 330.7, 290.3,   330.7, 290.3, 331.8, 589.5,
	340.1, 603.1, 338.6, 809.0,   393.0, -1381.3, 393.3, -960.2,   410.3, -658.3, 402.6, 207.3,
	402.6, 207.3, 407.9, 596.2,   482.6, -1386.7, 483.3, 805.9,   558.0, -959.7, 556.3, -657.9,
	564.0, -444.4, 559.7, 595.0,   604.6, -959.6, 602.8, -657.7,   617.8, -657.7, 617.6, -590.4,
	643.8, -590.4, 643.5, -418.3,   638.4, -386.0, 646.4, -231.3,   642.2, -154.2, 636.4, 594.3,
	650.9, 594.2, 650.4, 837.1,   652.3, -1301.1, 651.5, -1066.7,   691.4, -959.3, 691.2, -590.4,
	704.8, -351.9, 707.9, -231.2,   722.1, -153.9, 717.9, 209.2,   709.1, 291.5, 712.2, 593.8,
	728.6, 593.6, 728.1, 809.8,   729.1, -1301.5, 730.0, -959.2,   765.1, -959.2, 763.8, -530.8,
	763.8, -530.8, 800.0, 209.5,   806.0, 593.1, 805.1, 806.5,   805.1, -1361.9, 805.8, -959.1,
	867.1, -656.9, 867.7, -401.9,   849.4, -402.0, 855.7, -152.8,   934.0, -758.0, 933.1, -656.8,
	942.9, -529.3, 942.6, -400.9,   927.8, -401.3, 934.3, -162.1,   942.8, -145.5, 966.1, 282.7,
	966.1, 282.7, 954.6, 348.1,   954.6, 348.1, 964.5, 601.7,   964.5, 601.7, 963.6, 849.0,
	944.3, -1361.5, 943.0, -958.9,   969.5, -958.8, 968.9, -795.9,   1018.9, -529.3, 1018.6, -400.6,
	1007.1, -393.8, 1013.5, -152.8,   1034.5, -152.7, 1057.7, 289.8,   1037.2, 290.1, 1043.5, 591.7,
	1053.5, -1342.1, 1053.8, -529.2,   1082.8, -529.1, 1091.8, -152.6,   1110.3, 289.0, 1116.5, 591.0,
	1132.8, -958.5, 1130.6, -528.9,   1127.8, -152.4, 1151.5, 288.2,   1192.4, 288.2, 1195.4, 590.3,
	1157.3, -1361.0, 1155.7, -958.6,   1205.5, -958.5, 1217.3, -401.4,   1217.3, -401.4, 1216.1, -131.8,
	1222.6, -120.7, 1237.8, 283.2,   1269.4, 292.6, 1274.2, 589.5,   1281.8, -1360.5, 1281.6, -1265.2,
	1290.2, -596.5, 1291.8, -465.5,   1303.6, -367.5, 1303.8, -247.5,   1307.7, -124.0, 1314.0, 287.5,
	1357.2, -1360.4, 1356.3, -958.1,   1365.8, -600.1, 1367.6, -466.6,   1380.9, -368.5, 1385.5, -128.5,
	1385.5, -128.5, 1398.3, 0.3,   1398.3, 0.3, 1398.3, 286.9,   1358.3, 286.7, 1362.9, 588.7,
	1412.6, -957.9, 1416.6, -679.5,   1459.1, -369.4, 1472.4, 286.2,   1447.0, 292.6, 1451.0, 588.2,
	-923.0, -726.9, -868.6, -801.8,   -839.6, -824.3, -766.4, -843.1,   -766.4, -843.1, -715.0, -883.2,
	-1232.5, -802.9, -1152.9, -802.8,   -1073.8, -802.6, -972.9, -802.5,   -972.8, -825.6, -868.6, -801.8,
	-780.7, -805.1, -51.9, -803.4,   145.4, -811.4, 484.0, -811.8,   484.0, -793.2, 557.7, -792.5,
	690.5, -801.3, 764.7, -801.0,   1208.2, -818.8, 1314.2, -820.0,   -1446.8, -1279.6, -1247.5, -1278.8,
	-1167.5, -1277.7, -566.7, -1276.4,   -566.7, -1276.4, -499.5, -1291.5,   -499.5, -1291.5, -419.0, -1276.8,
	-419.0, -1276.8, -308.4, -1293.2,   -308.4, -1293.2, -153.9, -1338.2,   -153.9, -1338.2, -64.4, -1349.9,
	-64.4, -1349.9, 2.7, -1345.4,   2.7, -1345.4, 120.2, -1314.2,   860.7, -1324.3, 944.1, -1324.4,
	1156.4, -1265.0, 1357.0, -1265.3,   -1483.6, -1201.3, -1176.2, -1203.2,   -1162.2, -1198.2, -1033.2, -1197.0,
	-54.4, -1230.8, 181.4, -1228.4,   181.4, -1228.4, 297.7, -1258.3,   297.7, -1258.3, 392.9, -1260.0,
	574.5, -1252.5, 651.6, -1252.8,   729.0, -1224.0, 805.3, -1224.1,   1156.0, -1190.0, 1356.8, -1189.1,
	1356.9, -1222.6, 1426.9, -1222.9,   -1476.5, 568.1, -1378.2, 569.6,   -1345.5, 570.0, -1278.9, 569.7,
	-1123.3, 570.7, -573.3, 572.0,   -558.3, 579.0, -464.9, 579.1,   -364.4, 571.1, -125.0, 572.3,
	-23.4, 572.7, 256.5, 573.7,   711.3, 515.8, 868.7, 514.9,   -1410.3, -62.7, -971.4, -62.0,
	166.7, -73.0, 562.8, -71.6,   785.3, -73.6, 895.3, -79.8,   -1479.2, 806.6, -1364.4, 806.7,
	-1314.3, 788.9, -817.4, 789.4,   -782.1, 789.6, -552.5, 789.9,   -552.5, 789.9, -474.0, 807.7,
	-474.0, 807.7, 795.4, 809.6,   815.2, 803.2, 892.0, 800.2,   892.0, 800.2, 1111.0, 800.2,
	-499.9, -1357.7, -499.5, -1291.5,   -566.4, 440.2, -125.0, 441.4,   -1476.6, 399.8, -1124.2, 400.5,
	-1124.0, 429.6, -967.3, 429.6,   -967.6, 375.9, -723.1, 375.6,   -723.1, 375.6, -566.6, 363.6,
	-566.6, 363.6, -125.0, 365.1,   -28.4, 344.2, 254.8, 344.3,   733.6, 363.1, 865.6, 362.4,
	-1477.3, 241.7, -969.4, 243.4,   -722.9, 202.2, 914.0, 207.6,   863.1, -153.3, 1216.3, -152.5,
	1222.6, -120.7, 1465.1, -133.1,   -151.2, 730.2, 650.5, 730.2,   805.5, 698.6, 1044.3, 697.5,
	1049.4, 710.1, 1132.3, 709.8,   -1477.2, 320.5, -1124.1, 321.0,   -943.8, 264.5, -801.2, 265.0,
	-801.2, 265.0, -715.0, 284.1,   -715.0, 284.1, 234.9, 286.6,   263.9, 294.2, 1151.5, 288.2,
	1151.5, 288.2, 1269.4, 292.6,   1276.3, 287.7, 1472.4, 286.2,   -1404.5, -249.9, -971.4, -248.4,
	-659.3, -251.2, -168.4, -247.9,   -40.5, -248.0, 217.3, -248.3,   217.3, -248.3, 305.0, -235.4,
	343.8, -247.4, 612.2, -246.6,   646.4, -231.3, 776.8, -231.3,   776.8, -231.3, 853.6, -245.1,
	853.6, -245.1, 1091.0, -243.7,   1216.4, -246.9, 1462.1, -250.4,   -1313.5, -328.9, -809.8, -327.2,
	-660.1, -328.9, -566.6, -329.7,   -566.6, -329.7, 190.4, -327.3,   230.1, -311.0, 301.6, -310.6,
	348.1, -327.1, 609.8, -326.3,   -1477.8, -33.8, -1410.0, -33.6,   -1409.2, 15.7, -970.9, 16.5,
	-971.2, -17.8, -493.4, -15.5,   788.7, -2.2, 902.0, -7.8,   792.6, 69.4, 905.7, 63.9,
	-1392.2, -704.5, -1313.5, -703.2,   -1313.6, -725.3, -1153.4, -724.2,   -1073.9, -723.3, -50.4, -724.6,
	147.6, -741.2, 484.0, -737.9,   690.7, -721.9, 764.6, -721.3,   934.0, -758.0, 1415.3, -757.0,
	-55.3, -1011.3, 393.0, -1008.3,   -1170.4, -1042.2, -1102.2, -1041.6,   -664.1, -1075.8, -274.4, -1072.2,
	-55.1, -1071.8, 393.0, -1070.3,   574.3, -1067.2, 728.7, -1066.3,   1155.3, -1037.1, 1356.5, -1036.3,
	45.9, -961.0, 47.3, -659.3,   -1487.5, -1121.7, -672.8, -1117.2,   -54.8, -1151.1, 196.3, -1150.2,
	237.8, -1157.1, 309.0, -1179.8,   309.0, -1179.8, 392.9, -1181.0,   1155.6, -1113.4, 1356.6, -1112.2,
	526.8, -403.2, 605.0, -402.7,   -1400.9, -407.8, 526.8, -403.2,   530.5, -444.6, 769.6, -443.9,
	771.1, -401.8, 1083.4, -400.8,   1217.6, -367.0, 1459.1, -369.4,   -1476.5, 489.4, -1277.0, 489.4,
	-1123.7, 494.9, -973.8, 494.5,   -959.5, 485.2, -889.9, 484.1,   -889.9, 484.1, -566.3, 489.4,
	-566.3, 508.2, -465.1, 509.5,   -364.7, 495.2, -125.0, 495.7,   255.5, 447.0, 867.1, 438.4,
	957.2, 441.2, 1272.5, 438.3,   1295.9, 438.2, 1361.8, 437.7,   -1400.3, 95.6, -970.6, 95.1,
	-970.4, 122.9, -891.7, 122.8,   -724.0, 123.8, -493.1, 124.4,   768.4, -464.2, 867.5, -465.0,
	-1477.7, -488.6, -564.9, -486.5,   -458.7, -487.0, -64.4, -486.2,   -45.6, -486.1, 483.0, -485.3,
	529.4, -517.7, 764.7, -517.5,   764.7, -517.5, 867.2, -529.8,   867.2, -529.8, 1214.5, -528.7,
	1215.7, -464.5, 1367.6, -466.6,   -1312.1, -883.4, -976.4, -881.1,   -672.4, -883.9, -53.4, -882.6,
	144.9, -885.2, 484.1, -884.9,   1005.1, -881.8, 1206.9, -880.8,   339.7, 659.7, 650.8, 660.4,
	-1400.1, -567.4, -47.2, -565.3,   -47.5, -581.8, 304.1, -578.8,   339.5, -564.6, 483.0, -564.1,
	529.4, -590.8, 763.8, -589.9,   1213.1, -593.6, 1451.1, -604.3,
]

const BARK_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}
void fragment() {
	vec2 p = v_world.xz;
	// Oregon dark cedar bark-dust organic shredded mulch texture
	float chip = vn(p * 11.5) * 0.55 + vn(p * 29.0 + vec2(4.2, 1.7)) * 0.30 + h21(floor(p * 34.0)) * 0.15;
	vec3 dry_col = mix(vec3(0.085, 0.048, 0.028), vec3(0.21, 0.115, 0.062), chip);
	vec3 col = dry_col * mix(1.0, 0.62, wetness);
	ALBEDO = col;
	ROUGHNESS = mix(0.95, 0.56, wetness);
	METALLIC = 0.0;
}
"""

const CONCRETE_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
varying vec2 v_uv;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_uv = UV;
}
void fragment() {
	vec2 p = v_world.xz;
	float grain = vn(p * 7.5) * 0.58 + vn(p * 26.0) * 0.28 + vn(vec2(v_uv.x * 48.0, v_uv.y * 5.0)) * 0.14;
	// Crisp 1.52 m (5 ft) poured-concrete expansion joints + troweled picture-frame edge reveal
	float panel_f = abs(fract(v_uv.y / 1.52) - 0.5);
	float joint_l = smoothstep(0.468, 0.495, panel_f);
	float edge_d = min(v_uv.x, 1.0 - v_uv.x);
	float edge_hi = smoothstep(0.0, 0.065, edge_d);
	float frame_line = smoothstep(0.014, 0.0, abs(edge_d - 0.085)) * 0.22;
	float panel_var = (h21(vec2(floor(v_uv.y / 1.52), floor(p.x * 0.25))) - 0.5) * 0.07;
	vec3 base = mix(vec3(0.57, 0.56, 0.53), vec3(0.71, 0.70, 0.67), grain) + vec3(panel_var);
	base *= mix(0.82, 1.0, edge_hi);
	base *= (1.0 - joint_l * 0.42 - frame_line);
	// Subtle PNW moss tint right at the outer concrete borders and joint seams
	float moss = ((1.0 - edge_hi) + joint_l * 0.35) * smoothstep(0.48, 0.84, vn(p * 3.4));
	base = mix(base, vec3(0.22, 0.29, 0.15), clamp(moss * 0.38, 0.0, 0.45));
	ALBEDO = base * mix(1.0, 0.70, wetness);
	ROUGHNESS = mix(0.88, 0.30, wetness);
	METALLIC = 0.0;
}
"""

const ADA_DOME_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_local;
varying vec3 v_world;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_local = VERTEX;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}
void fragment() {
	// Official Portland PBOT Safety Yellow #E8B71A (sRGB -> linear via source-like linear values)
	vec3 yellow = vec3(0.807, 0.474, 0.010);
	float stipple = vn(v_local.xz * 72.0) * 0.6 + vn(v_world.xz * 4.5) * 0.4;
	// Subtle darkening in the mat valleys between truncated domes & brighter wear on raised dome caps
	float dome_h = smoothstep(0.009, 0.0175, v_local.y);
	float bevel_ao = smoothstep(-0.004, 0.011, v_local.y);
	vec3 col = yellow * mix(0.84, 1.08, dome_h) * mix(0.76, 1.0, bevel_ao);
	col *= 0.94 + 0.12 * stipple;
	// Subtle tire/boot grime near outer pad rim
	float grime = smoothstep(0.55, 0.92, vn(v_world.xz * 5.2)) * (1.0 - dome_h * 0.65) * 0.18;
	col = mix(col, vec3(0.16, 0.14, 0.10), grime);
	ALBEDO = col * mix(1.0, 0.80, wetness);
	ROUGHNESS = mix(0.58, 0.20, wetness);
	METALLIC = 0.0;
}
"""

const SIDEWALK_JOINT_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 p = v_world.xz;
	float n = vn(p * 18.0) * 0.65 + vn(p * 48.0) * 0.35;
	// Deep scored concrete control-joint shadow groove with subtle PNW moss flecks
	vec3 groove = mix(vec3(0.13, 0.135, 0.13), vec3(0.24, 0.24, 0.225), n);
	float moss = smoothstep(0.62, 0.90, vn(p * 6.5 + v_c.r * 13.0)) * 0.42;
	groove = mix(groove, vec3(0.14, 0.21, 0.09), moss);
	ALBEDO = groove * mix(1.0, 0.65, wetness);
	ROUGHNESS = mix(0.94, 0.38, wetness);
	METALLIC = 0.0;
}
"""

const CURB_REVEAL_SHADER_CODE: String = """
shader_type spatial;
uniform float wetness = 0.0;
varying vec3 v_world;
varying vec3 v_local;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	v_local = VERTEX;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 p = v_world.xz;
	float grain = vn(p * 12.0) * 0.6 + vn(p * 34.0) * 0.4;
	float tone = mix(0.90, 1.08, v_c.r);
	// Weathered Portland poured-concrete curb cap with crisp dark edge reveal along gutter/verge faces
	vec3 conc = mix(vec3(0.50, 0.495, 0.475), vec3(0.66, 0.65, 0.625), grain) * tone;
	float edge_reveal = smoothstep(0.36, 0.49, abs(v_local.x));
	float end_joint = smoothstep(0.47, 0.50, abs(v_local.z));
	conc *= (1.0 - edge_reveal * 0.30 - end_joint * 0.48);
	float grime = smoothstep(0.58, 0.88, vn(p * 3.8)) * 0.16;
	conc = mix(conc, vec3(0.24, 0.27, 0.20), grime);
	ALBEDO = conc * mix(1.0, 0.72, wetness);
	ROUGHNESS = mix(0.90, 0.32, wetness);
	METALLIC = 0.0;
}
"""

const PROP_SHADER_CODE: String = """
shader_type spatial;
// INSTANCE_CUSTOM: r = roughness, g = metallic, b = pattern (1 = cedar wood, 2 = terracotta, 3 = brass)
varying vec3 v_p;
varying vec3 v_n;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	vec3 s = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	v_p = VERTEX * s;
	v_n = abs(NORMAL);
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 a = COLOR.rgb;
	vec2 q = v_n.y > 0.6 ? v_p.xz : (v_n.x > 0.6 ? v_p.zy : v_p.xy);
	int pat = int(v_c.b + 0.5);
	if (pat == 1) {
		a *= 0.78 + 0.30 * vn(vec2(q.x * 3.0, q.y * 36.0));
	} else if (pat == 2) {
		a *= 0.88 + 0.20 * vn(q * 18.0);
	}
	ALBEDO = a;
	ROUGHNESS = v_c.r;
	METALLIC = v_c.g;
}
"""

const COL_CEDAR := Color(0.46, 0.28, 0.15)
const COL_PORCH_CREAM := Color(0.88, 0.85, 0.78)
const COL_PORCH_SAGE := Color(0.38, 0.48, 0.40)
const COL_WROUGHT := Color(0.09, 0.10, 0.11)
const COL_CONC_STEP := Color(0.64, 0.63, 0.60)
const COL_TIMBER_STEP := Color(0.42, 0.27, 0.16)
const COL_TERRACOTTA := Color(0.68, 0.32, 0.18)
const COL_BRASS := Color(0.84, 0.66, 0.24)
const COL_MAIL_GREEN := Color(0.14, 0.30, 0.20)
const COL_MAIL_BLACK := Color(0.11, 0.12, 0.14)
const COL_MAIL_GALV := Color(0.68, 0.71, 0.74)
const COL_FLAG_RED := Color(0.84, 0.14, 0.12)
const COL_GALV_PIPE := Color(0.66, 0.68, 0.70)

const FOLIAGE_COLS: Array[Color] = [
	Color(0.16, 0.40, 0.16), Color(0.22, 0.46, 0.19), Color(0.13, 0.33, 0.17), Color(0.28, 0.48, 0.20),
]
const BLOOM_COLS: Array[Color] = [
	Color(0.88, 0.28, 0.42), Color(0.92, 0.76, 0.18), Color(0.56, 0.34, 0.78), Color(0.94, 0.92, 0.88),
]

var stats: Dictionary = {}

var _wd: WorldData
var _wx: WeatherLightingController
var _rng := RandomNumberGenerator.new()

var _road_grid: Dictionary = {}
var _all_road_segs: Array = []             # Full arterial + traffic_lanes + neighborhood segments: [ax, az, bx, bz, hw, is_arterial, z_tier]
var _all_road_grid: Dictionary = {}
var _driveway_curb_grid: Dictionary = {}   # Vector2i (16 m cell) -> PackedVector2Array for O(1) driveway-cut checks!
var _pole_grid: Dictionary = {}
var _existing_bark_grid: Dictionary = {}
var _bldg_grid: Dictionary = {}            # Vector2i -> Array of [cx, cz, hu, hv, cos_y, sin_y]
var _hero_exclude_rects: Array[Rect2] = [] # Wave 8B: ALL PortlandV16HeroLandmarks.HERO_SPECS shell_cut(s) grown by 1.5 m!
var _poles: Array = []
var _collision_streamer: Node = null

var _unit_box: BoxMesh
var _unit_cyl: CylinderMesh
var _unit_ball: SphereMesh
var _ada_dome_mesh: ArrayMesh
var _bark_mat: ShaderMaterial
var _conc_mat: ShaderMaterial
var _prop_mat: ShaderMaterial
var _ada_mat: ShaderMaterial
var _joint_mat: ShaderMaterial
var _curb_mat: ShaderMaterial
var _wire_mat: StandardMaterial3D
var _digit_mat: StandardMaterial3D
var _digit_cache: Dictionary = {}    # "0".."9" -> [verts, norms, idx, width]

var _quads: Array[QuadChunk] = []
var _digit_halves: Array[DigitBuf] = []   # 2 halves (North/South)
var _ada_items: Array = []                # [Transform3D, Color, Color custom] -> 1 MultiMesh draw call!
var _joint_items: Array = []              # [Transform3D, Color, Color custom] -> 1 MultiMesh draw call!
var _curb_items: Array = []               # [Transform3D, Color, Color custom] -> 1 MultiMesh draw call!
var _porch_step_items: Array = []         # [Transform3D, Color, Color custom] -> dedicated PorchSteps MultiMeshes (not PorchBoxes!)
var _fallback_porch_colliders: Dictionary = {}  # Vector2i -> Array of [Transform3D, Vector3] (when CollisionStreamer absent)
var _walkin_door_zones: Dictionary = {}   # Vector2i (32m cell) -> Array of [Vector2 door_2d, Vector2 out_2d, float half_w]
var _tick: float = 0.0
var _last_wet: float = -1.0


class MeshAccum:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var idx := PackedInt32Array()

	func add_quad(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, u0: float, u1: float, v0: float, v1: float) -> void:
		var base: int = verts.size()
		var n: Vector3 = (p2 - p0).cross(p1 - p0).normalized()
		if n.y < 0.0:
			n = -n
		verts.append(p0); verts.append(p1); verts.append(p2); verts.append(p3)
		norms.append(n); norms.append(n); norms.append(n); norms.append(n)
		uvs.append(Vector2(u0, v0)); uvs.append(Vector2(u1, v0))
		uvs.append(Vector2(u1, v1)); uvs.append(Vector2(u0, v1))
		idx.append(base); idx.append(base + 1); idx.append(base + 2)
		idx.append(base); idx.append(base + 2); idx.append(base + 3)

	func to_array_mesh() -> ArrayMesh:
		if verts.is_empty():
			return null
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = verts
		arr[Mesh.ARRAY_NORMAL] = norms
		arr[Mesh.ARRAY_TEX_UV] = uvs
		arr[Mesh.ARRAY_INDEX] = idx
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return am


class WireAccum:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()

	func add_catenary(p0: Vector3, p1: Vector3, sag_m: float, radius: float, segs: int) -> void:
		var dir: Vector3 = p1 - p0
		var h_len: float = Vector2(dir.x, dir.z).length()
		if h_len < 0.5:
			return
		var side: Vector3 = Vector3(-dir.z, 0.0, dir.x).normalized()
		var up := Vector3.UP
		# 3-sided triangular prism cross-section along catenary: clean from EVERY angle, ultra-lightweight!
		var ring_dirs: Array[Vector3] = [
			up,
			side * 0.866 - up * 0.5,
			-side * 0.866 - up * 0.5,
		]
		var base_start: int = verts.size()
		for i in range(segs + 1):
			var t: float = float(i) / float(segs)
			var sag: float = 4.0 * sag_m * t * (1.0 - t)
			var c: Vector3 = p0.lerp(p1, t) - Vector3(0.0, sag, 0.0)
			for rd: Vector3 in ring_dirs:
				verts.append(c + rd * radius)
				norms.append(rd)
		for i in range(segs):
			var r0: int = base_start + i * 3
			var r1: int = r0 + 3
			for k in range(3):
				var kn: int = (k + 1) % 3
				idx.append(r0 + k); idx.append(r1 + k); idx.append(r1 + kn)
				idx.append(r0 + k); idx.append(r1 + kn); idx.append(r0 + kn)

	func to_array_mesh() -> ArrayMesh:
		if verts.is_empty():
			return null
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = verts
		arr[Mesh.ARRAY_NORMAL] = norms
		arr[Mesh.ARRAY_INDEX] = idx
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return am


class DigitBuf:
	var label: String
	var origin: Vector3
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()

	func _init(p_label: String, p_origin: Vector3) -> void:
		label = p_label
		origin = p_origin


class QuadChunk:
	var label: String
	var origin: Vector3
	var bark := MeshAccum.new()
	var walk := MeshAccum.new()
	var wire := WireAccum.new()
	var boxes: Array = []   # [Transform3D, linear Color, custom Color]
	var cyls: Array = []
	var balls: Array = []

	func _init(p_label: String, p_origin: Vector3) -> void:
		label = p_label
		origin = p_origin


# =============================================================================
# SETUP & WETNESS SYNC
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if wd == null:
		push_warning("PortlandMicroLandscaping: WorldData missing")
		return
	if _wd != null:
		return
	_wd = wd
	_wx = wx
	_rng.seed = 9721409
	var t0: int = Time.get_ticks_msec()

	for key: String in [
		"lots_dressed", "bark_beds", "tree_wells", "front_walks", "driveway_aprons",
		"porch_railings", "porch_step_flights", "porch_steps", "porch_step_colliders",
		"mailboxes", "planters", "house_plaques", "service_drops",
		"ada_tactile_domes", "ada_intersections", "sidewalk_joints", "curb_reveals",
		"draw_calls", "streetscape_draw_calls", "prop_instances", "asphalt_overlaps", "setup_ms",
		"obb_rejected", "obb_rejected_bark", "obb_rejected_walks", "obb_rejected_railings",
		"obb_rejected_planters", "obb_rejected_mailboxes", "obb_rejected_streetscape",
		"hero_rects_indexed", "hero_rejected_lots", "hero_rejected_props",
	]:
		stats[key] = 0

	var inst: Dictionary = instances_dict
	if inst.is_empty():
		inst = _load_json_dict(INSTANCES_PATH)

	_find_collision_streamer()
	_index_walkin_door_zones(inst)
	_build_hero_exclude_rects()
	_build_streetscape_road_index()
	_build_road_grid()
	_build_bldg_grid(inst)
	_index_poles_and_existing_bark(inst)
	_build_resources()
	_init_chunks()

	var lots: Array = _collect_core_lots(inst)
	for lot: Dictionary in lots:
		_dress_lot(lot)

	_build_tree_root_wells(inst)
	_build_ada_tactile_domes(inst)
	_build_sidewalk_joints_and_curb_reveals()
	_commit_all()
	_digit_cache.clear()
	_bldg_grid.clear()
	_hero_exclude_rects.clear()
	_road_grid.clear()
	_all_road_segs.clear()
	_all_road_grid.clear()
	_driveway_curb_grid.clear()
	_ada_items.clear()
	_joint_items.clear()
	_curb_items.clear()
	_porch_step_items.clear()
	_fallback_porch_colliders.clear()
	_walkin_door_zones.clear()
	_apply_wetness(true)
	stats["setup_ms"] = Time.get_ticks_msec() - t0

	print("  PortlandMicroLandscaping: %d lots dressed | %d bark-dust beds (%d foundation + %d tree wells) | %d walks, %d aprons | %d railings, %d porch flights (%d steps, %d Layer-1 colliders), %d mailboxes, %d planters, %d plaques | %d ADA tactile domes (%d intersections), %d sidewalk joints, %d curb reveals | %d OBB-rejected | %d Hero-rejected (%d lots, %d props against %d HERO_SPECS rects) | %d PGE drops | %d draw calls (+%d streetscape) in %d ms" % [
		stats["lots_dressed"], stats["bark_beds"] + stats["tree_wells"], stats["bark_beds"], stats["tree_wells"],
		stats["front_walks"], stats["driveway_aprons"], stats["porch_railings"],
		stats["porch_step_flights"], stats["porch_steps"], stats["porch_step_colliders"],
		stats["mailboxes"], stats["planters"], stats["house_plaques"], stats["ada_tactile_domes"], stats["ada_intersections"],
		stats["sidewalk_joints"], stats["curb_reveals"], stats["obb_rejected"],
		int(stats["hero_rejected_lots"]) + int(stats["hero_rejected_props"]),
		stats["hero_rejected_lots"], stats["hero_rejected_props"], stats["hero_rects_indexed"],
		stats["service_drops"], stats["draw_calls"], stats["streetscape_draw_calls"], stats["setup_ms"],
	])


func _process(delta: float) -> void:
	_tick += delta
	if _tick >= RAMP_INTERVAL_S:
		_tick = 0.0
		_apply_wetness(false)


func _apply_wetness(force: bool) -> void:
	if _bark_mat == null:
		return
	var w: float = 0.0
	if _wx != null and is_instance_valid(_wx):
		var ri: Variant = _wx.get("rain_intensity")
		if typeof(ri) == TYPE_FLOAT or typeof(ri) == TYPE_INT:
			w = clampf(float(ri), 0.0, 1.0)
	if not force and absf(w - _last_wet) < 0.02:
		return
	_last_wet = w
	_bark_mat.set_shader_parameter("wetness", w)
	_conc_mat.set_shader_parameter("wetness", w)
	if _ada_mat != null:
		_ada_mat.set_shader_parameter("wetness", w)
	if _joint_mat != null:
		_joint_mat.set_shader_parameter("wetness", w)
	if _curb_mat != null:
		_curb_mat.set_shader_parameter("wetness", w)


# =============================================================================
# SPATIAL INDEXING & LOT SELECTION
# =============================================================================

func _load_json_dict(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	return parsed if parsed is Dictionary else {}


## Wave 8B: Explicit geometric exclusion envelope built directly from PortlandV16HeroLandmarks.HERO_SPECS
## (ALL non-empty shell_cut + shell_cuts grown by HERO_EXCLUDE_MARGIN_M = 1.5 m!) so ZERO residential
## walkways, mailboxes, bark-dust beds, planters, railings, plaques, or tree wells ever overlap any Wave 3A-6 hero!
func _build_hero_exclude_rects() -> void:
	_hero_exclude_rects.clear()
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var added_any: bool = false
		if spec.has("shell_cuts"):
			var cuts: Variant = spec["shell_cuts"]
			if cuts is Array:
				for r_v: Variant in (cuts as Array):
					if r_v is Rect2:
						var r: Rect2 = r_v as Rect2
						if r.size.x > 0.0 and r.size.y > 0.0:
							_hero_exclude_rects.append(r.grow(HERO_EXCLUDE_MARGIN_M))
							added_any = true
		if spec.has("shell_cut") and spec["shell_cut"] is Rect2:
			var r0: Rect2 = spec["shell_cut"] as Rect2
			if r0.size.x > 0.0 and r0.size.y > 0.0:
				var grown: Rect2 = r0.grow(HERO_EXCLUDE_MARGIN_M)
				if not added_any or not _hero_exclude_rects.has(grown):
					_hero_exclude_rects.append(grown)
	stats["hero_rects_indexed"] = _hero_exclude_rects.size()


func _is_in_hero_exclusion(p: Vector2) -> bool:
	for r: Rect2 in _hero_exclude_rects:
		if r.has_point(p):
			return true
	return false


func _is_strip_clear_of_hero(center: Vector2, u_dir: Vector2, v_dir: Vector2, width_u: float, depth_v: float) -> bool:
	if _is_in_hero_exclusion(center):
		return false
	var hu: float = width_u * 0.5
	var hv: float = depth_v * 0.5
	for su: float in [-1.0, 0.0, 1.0]:
		for sv: float in [-1.0, 1.0]:
			if _is_in_hero_exclusion(center + u_dir * (su * hu) + v_dir * (sv * hv)):
				return false
	return true


func _is_segment_clear_of_hero(a: Vector2, b: Vector2, tan_2d: Vector2, half_w: float) -> bool:
	var segs: int = maxi(2, int(ceil(a.distance_to(b) / 1.5)))
	for i in range(segs + 1):
		var c: Vector2 = a.lerp(b, float(i) / float(segs))
		if _is_in_hero_exclusion(c) or _is_in_hero_exclusion(c - tan_2d * half_w) or _is_in_hero_exclusion(c + tan_2d * half_w):
			return false
	return true


func _note_hero_reject() -> void:
	stats["hero_rejected_props"] = int(stats["hero_rejected_props"]) + 1


func _build_road_grid() -> void:
	## Indexes ALL _all_road_segs (CORE_ROADS + OUTER_NEIGHBORHOOD_ROADS + 9 ARTERIAL_BACKBONES + traffic_lanes)
	## with a generous +28 m lookup pad so EVERY residential lot across Sunnyside, Richmond, Laurelhurst,
	## Buckman & Mt. Tabor locates its exact front street!
	_road_grid.clear()
	for si in range(_all_road_segs.size()):
		var rec: Array = _all_road_segs[si]
		var ax: float = float(rec[0])
		var az: float = float(rec[1])
		var bx: float = float(rec[2])
		var bz: float = float(rec[3])
		var pad: float = float(rec[4]) + 28.0
		var ix0: int = int(floor((minf(ax, bx) - pad) / ROAD_CELL_M))
		var ix1: int = int(floor((maxf(ax, bx) + pad) / ROAD_CELL_M))
		var iz0: int = int(floor((minf(az, bz) - pad) / ROAD_CELL_M))
		var iz1: int = int(floor((maxf(az, bz) + pad) / ROAD_CELL_M))
		for ix in range(ix0, ix1 + 1):
			for iz in range(iz0, iz1 + 1):
				var key := Vector2i(ix, iz)
				if not _road_grid.has(key):
					_road_grid[key] = PackedInt32Array()
				var arr: PackedInt32Array = _road_grid[key]
				arr.append(si)
				_road_grid[key] = arr


func _nearest_road_info(p: Vector2) -> Dictionary:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best_clr: float = 999.0
	var best_q := p
	var best_hw: float = 4.55
	if _road_grid.has(key):
		var list: PackedInt32Array = _road_grid[key]
		for si: int in list:
			var rec: Array = _all_road_segs[si]
			var a := Vector2(float(rec[0]), float(rec[1]))
			var b := Vector2(float(rec[2]), float(rec[3]))
			var hw: float = float(rec[4])
			var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
			var clr: float = p.distance_to(q) - hw
			if clr < best_clr:
				best_clr = clr
				best_q = q
				best_hw = hw
	return {"clr": best_clr, "q": best_q, "hw": best_hw}


func road_clearance(p: Vector2) -> float:
	return float(_nearest_road_info(p)["clr"])


## V16 Phase 1C: Exact rotated-OBB spatial hash of ALL building_obbs + walkin_colliders (matches CollisionStreamer 1:1).
func _build_bldg_grid(inst: Dictionary) -> void:
	_bldg_grid.clear()
	for src_key: String in ["building_obbs", "walkin_colliders"]:
		for b: Variant in inst.get(src_key, []):
			if not (b is Array) or (b as Array).size() < 7:
				continue
			var cx: float = float(b[0])
			var cz: float = float(b[1])
			var hu: float = float(b[2]) * 0.5
			var hv: float = float(b[3]) * 0.5
			var yaw: float = float(b[4])
			var rec: Array = [cx, cz, hu, hv, cos(yaw), sin(yaw)]
			var reach: float = sqrt(hu * hu + hv * hv) + 2.5
			var x0: int = int(floor((cx - reach) / BLDG_CELL_M))
			var x1: int = int(floor((cx + reach) / BLDG_CELL_M))
			var z0: int = int(floor((cz - reach) / BLDG_CELL_M))
			var z1: int = int(floor((cz + reach) / BLDG_CELL_M))
			for gx in range(x0, x1 + 1):
				for gz in range(z0, z1 + 1):
					var k := Vector2i(gx, gz)
					if not _bldg_grid.has(k):
						_bldg_grid[k] = []
					(_bldg_grid[k] as Array).append(rec)


## Exact signed distance from 2D world point p (x, z) to nearest rotated building OBB wall (negative = inside).
func _min_building_dist(p: Vector2) -> float:
	var cell := Vector2i(int(floor(p.x / BLDG_CELL_M)), int(floor(p.y / BLDG_CELL_M)))
	var list: Variant = _bldg_grid.get(cell)
	if list == null:
		return 1e6
	var best_d: float = 1e6
	for rec: Array in list:
		var dx: float = p.x - float(rec[0])
		var dz: float = p.y - float(rec[1])
		var c: float = float(rec[4])
		var s: float = float(rec[5])
		var lx: float = dx * c - dz * s
		var lz: float = dx * s + dz * c
		var ex: float = absf(lx) - float(rec[2])
		var ez: float = absf(lz) - float(rec[3])
		var d: float = maxf(ex, ez) if (ex <= 0.0 and ez <= 0.0) else sqrt(maxf(ex, 0.0) * maxf(ex, 0.0) + maxf(ez, 0.0) * maxf(ez, 0.0))
		if d < best_d:
			best_d = d
	return best_d


func _is_clear_of_buildings(p: Vector2, margin: float = BLDG_OBB_MARGIN_M) -> bool:
	return _min_building_dist(p) >= margin


func _is_strip_clear_of_buildings(center: Vector2, u_dir: Vector2, v_dir: Vector2, width_u: float, depth_v: float, margin: float = BLDG_OBB_MARGIN_M) -> bool:
	if not _is_clear_of_buildings(center, margin):
		return false
	var hu: float = width_u * 0.5
	var hv: float = depth_v * 0.5
	for su: float in [-1.0, 0.0, 1.0]:
		for sv: float in [-1.0, 1.0]:
			if not _is_clear_of_buildings(center + u_dir * (su * hu) + v_dir * (sv * hv), margin):
				return false
	return true


func _is_segment_clear_of_buildings(a: Vector2, b: Vector2, tan_2d: Vector2, half_w: float, margin: float = BLDG_OBB_MARGIN_M) -> bool:
	var segs: int = maxi(2, int(ceil(a.distance_to(b) / 1.5)))
	for i in range(segs + 1):
		var c: Vector2 = a.lerp(b, float(i) / float(segs))
		if not _is_clear_of_buildings(c, margin):
			return false
		if not _is_clear_of_buildings(c - tan_2d * half_w, margin):
			return false
		if not _is_clear_of_buildings(c + tan_2d * half_w, margin):
			return false
	return true


func _note_obb_reject(bucket_key: String) -> void:
	stats["obb_rejected"] = int(stats["obb_rejected"]) + 1
	stats[bucket_key] = int(stats[bucket_key]) + 1


func _index_poles_and_existing_bark(inst: Dictionary) -> void:
	for p: Variant in inst.get("power_poles", []):
		if not (p is Array) or (p as Array).size() < 3:
			continue
		var gx: float = float(p[0])
		var gy: float = float(p[1])
		var gz: float = float(p[2])
		if gx < -1560.0 or gx > 1560.0 or gz < -1840.0 or gz > 1560.0:
			continue
		var idx: int = _poles.size()
		_poles.append(Vector3(gx, gy, gz))
		var key := Vector2i(int(floor(gx / POLE_CELL_M)), int(floor(gz / POLE_CELL_M)))
		if not _pole_grid.has(key):
			_pole_grid[key] = PackedInt32Array()
		var arr: PackedInt32Array = _pole_grid[key]
		arr.append(idx)
		_pole_grid[key] = arr

	for b: Variant in inst.get("bark_beds", []):
		if not (b is Array) or (b as Array).size() < 3:
			continue
		var bx: float = float(b[0])
		var bz: float = float(b[2])
		var key := Vector2i(int(floor(bx / BARK_SKIP_CELL_M)), int(floor(bz / BARK_SKIP_CELL_M)))
		if not _existing_bark_grid.has(key):
			_existing_bark_grid[key] = PackedVector2Array()
		var arr: PackedVector2Array = _existing_bark_grid[key]
		arr.append(Vector2(bx, bz))
		_existing_bark_grid[key] = arr


func _near_existing_bark(p: Vector2, min_d: float) -> bool:
	var cx: int = int(floor(p.x / BARK_SKIP_CELL_M))
	var cz: int = int(floor(p.y / BARK_SKIP_CELL_M))
	var min_d2: float = min_d * min_d
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var key := Vector2i(cx + dx, cz + dz)
			if not _existing_bark_grid.has(key):
				continue
			var pts: PackedVector2Array = _existing_bark_grid[key]
			for bp: Vector2 in pts:
				if p.distance_squared_to(bp) < min_d2:
					return true
	return false


func _find_nearest_pole(p: Vector2, max_dist: float) -> Vector3:
	var cx: int = int(floor(p.x / POLE_CELL_M))
	var cz: int = int(floor(p.y / POLE_CELL_M))
	var best_d2: float = max_dist * max_dist
	var best := Vector3(INF, 0.0, 0.0)
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var key := Vector2i(cx + dx, cz + dz)
			if not _pole_grid.has(key):
				continue
			var idxs: PackedInt32Array = _pole_grid[key]
			for idx: int in idxs:
				var pole: Vector3 = _poles[idx]
				var ddx: float = pole.x - p.x
				var ddz: float = pole.z - p.y
				var d2: float = ddx * ddx + ddz * ddz
				if d2 >= 16.0 and d2 < best_d2:
					best_d2 = d2
					best = pole
	return best


func _collect_core_lots(inst: Dictionary) -> Array:
	## Wave 8B neighborhood-balanced lot collector:
	## Keeps 100% full density across Core Station 9 + Chavez + Hawthorne, AND dresses cohesive residential
	## blocks across Sunnyside, Richmond, Laurelhurst, Buckman & Mt. Tabor with strict 1.5 m HERO_SPECS exclusion!
	var tier_core: Array = []
	var tier_sunnyside: Array = []
	var tier_richmond: Array = []
	var tier_laurelhurst: Array = []
	var tier_buckman: Array = []
	var tier_mttabor: Array = []

	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Variant in inst.get(key, []):
			if not (r is Array) or (r as Array).size() < 7:
				continue
			var cx: float = float(r[0])
			var cz: float = float(r[1])
			var pt := Vector2(cx, cz)
			if not EXPANDED_ENVELOPE.has_point(pt):
				continue
			var sx: float = float(r[2])
			var sz: float = float(r[3])
			var area: float = sx * sz
			if area < 34.0 or area > 2200.0:
				continue
			if STATION9_LOT.has_point(pt) or FRED_MEYER_LOT.has_point(pt):
				continue

			# Strict Wave 8B geometric exclusion against ALL PortlandV16HeroLandmarks.HERO_SPECS (+1.5 m)!
			var yaw: float = float(r[4])
			var u := Vector2(cos(yaw), -sin(yaw))
			var v := Vector2(sin(yaw), cos(yaw))
			if not _is_strip_clear_of_hero(pt, u, v, sx, sz):
				stats["hero_rejected_lots"] = int(stats["hero_rejected_lots"]) + 1
				continue

			var is_core: bool = CORE_SQUARE.has_point(pt) or CHAVEZ_STRIP.has_point(pt)
			# Outer neighborhoods prioritize authentic single-family residential blocks!
			if not is_core and (area >= 340.0 or maxf(sx, sz) > 22.0):
				continue

			var entry: Dictionary = {
				"cx": cx, "cz": cz, "sx": sx, "sz": sz,
				"yaw": yaw, "y0": float(r[5]), "y1": float(r[6]),
				"area": area, "is_core": is_core,
				"is_walkin": (key == "walkin_colliders"),
				"score": pt.distance_squared_to(Vector2(-36.0, 0.0)),
			}

			if is_core:
				tier_core.append(entry)
			elif LAURELHURST_RECT.has_point(pt):
				# Anchor around Laurelhurst Park / E Burnside / NE 39th-41st cohesive blocks
				entry["score"] = pt.distance_squared_to(Vector2(-120.0, -1380.0))
				tier_laurelhurst.append(entry)
			elif BUCKMAN_RECT.has_point(pt):
				# Anchor around SE 28th-30th / Hawthorne / Belmont / Stark / Ankeny blocks
				entry["score"] = pt.distance_squared_to(Vector2(-1060.0, -450.0))
				tier_buckman.append(entry)
			elif SUNNYSIDE_RECT.has_point(pt):
				# Anchor around Sunnyside Environmental / Hawthorne / Belmont / Salmon Greenway blocks
				entry["score"] = pt.distance_squared_to(Vector2(-520.0, -450.0))
				tier_sunnyside.append(entry)
			elif MT_TABOR_RECT.has_point(pt):
				# Anchor around Glencoe / Mt. Tabor Park west slope / SE 50th / Belmont / Hawthorne blocks
				entry["score"] = pt.distance_squared_to(Vector2(760.0, -420.0))
				tier_mttabor.append(entry)
			elif RICHMOND_RECT.has_point(pt):
				# Anchor around Richmond Elementary / SE 41st / Division / Lincoln Greenway blocks
				entry["score"] = pt.distance_squared_to(Vector2(240.0, 320.0))
				tier_richmond.append(entry)

	var by_score := func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["score"]) < float(b["score"])

	tier_core.sort_custom(by_score)
	tier_sunnyside.sort_custom(by_score)
	tier_richmond.sort_custom(by_score)
	tier_laurelhurst.sort_custom(by_score)
	tier_buckman.sort_custom(by_score)
	tier_mttabor.sort_custom(by_score)

	var out: Array = []
	var append_cap := func(src: Array, cap: int) -> void:
		var n: int = mini(src.size(), cap)
		for i in range(n):
			out.append(src[i])

	append_cap.call(tier_core, 470)
	append_cap.call(tier_sunnyside, 175)
	append_cap.call(tier_richmond, 175)
	append_cap.call(tier_laurelhurst, 120)
	append_cap.call(tier_buckman, 120)
	append_cap.call(tier_mttabor, 120)

	if out.size() > MAX_LOTS:
		out.resize(MAX_LOTS)
	return out


# =============================================================================
# RESOURCES & 4 QUADRANT CHUNKS (TOTAL <= 26 DRAW CALLS!)
# =============================================================================

func _build_resources() -> void:
	_unit_box = BoxMesh.new()
	_unit_cyl = CylinderMesh.new()
	_unit_cyl.top_radius = 0.5
	_unit_cyl.bottom_radius = 0.5
	_unit_cyl.height = 1.0
	_unit_cyl.radial_segments = 8
	_unit_cyl.rings = 1
	_unit_ball = SphereMesh.new()
	_unit_ball.radial_segments = 8
	_unit_ball.rings = 4

	var bs := Shader.new()
	bs.code = BARK_SHADER_CODE
	_bark_mat = ShaderMaterial.new()
	_bark_mat.shader = bs

	var cs := Shader.new()
	cs.code = CONCRETE_SHADER_CODE
	_conc_mat = ShaderMaterial.new()
	_conc_mat.shader = cs

	var ps := Shader.new()
	ps.code = PROP_SHADER_CODE
	_prop_mat = ShaderMaterial.new()
	_prop_mat.shader = ps

	var as_sh := Shader.new()
	as_sh.code = ADA_DOME_SHADER_CODE
	_ada_mat = ShaderMaterial.new()
	_ada_mat.shader = as_sh

	var js := Shader.new()
	js.code = SIDEWALK_JOINT_SHADER_CODE
	_joint_mat = ShaderMaterial.new()
	_joint_mat.shader = js

	var crs := Shader.new()
	crs.code = CURB_REVEAL_SHADER_CODE
	_curb_mat = ShaderMaterial.new()
	_curb_mat.shader = crs

	_ada_dome_mesh = _build_ada_dome_mesh()

	_wire_mat = StandardMaterial3D.new()
	_wire_mat.albedo_color = Color(0.045, 0.048, 0.055)
	_wire_mat.roughness = 0.72
	_wire_mat.metallic = 0.08

	_digit_mat = StandardMaterial3D.new()
	_digit_mat.albedo_color = Color(0.08, 0.06, 0.04)
	_digit_mat.roughness = 0.35
	_digit_mat.metallic = 0.30

	# Cache ONLY the 10 digits "0".."9" (~3 ms total!) so 400+ brass house-number plaques build instantaneously!
	var font_used: Font = ThemeDB.fallback_font
	if not OS.has_feature("web"):
		var sf := SystemFont.new()
		sf.font_names = PackedStringArray(["Helvetica Neue", "Arial", "sans-serif"])
		sf.font_weight = 700
		font_used = sf
	for d_idx in range(10):
		var ch: String = str(d_idx)
		var tm := TextMesh.new()
		tm.text = ch
		tm.font = font_used
		tm.font_size = 16
		tm.pixel_size = 0.0068
		tm.depth = 0.008
		tm.curve_step = 8.0
		var arr: Array = tm.get_mesh_arrays()
		var bb: AABB = tm.get_aabb()
		if not arr.is_empty():
			var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
			var ii: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
			_digit_cache[ch] = [v, nn, ii, bb.size.x, bb.get_center()]


func _init_chunks() -> void:
	# 5 tight neighborhood chunks (5 x 6 = 30 draw calls + 2 digit halves + 6 streetscape = <= 38 <= 40 draw calls!)
	_quads = [
		QuadChunk.new("MicroCore",             Vector3( -40.0, 50.0,    0.0)),
		QuadChunk.new("MicroSunnysideBuckman", Vector3(-780.0, 44.0, -450.0)),
		QuadChunk.new("MicroLaurelhurst",      Vector3( 100.0, 56.0,-1280.0)),
		QuadChunk.new("MicroRichmond",         Vector3( 260.0, 48.0,  380.0)),
		QuadChunk.new("MicroMtTabor",          Vector3( 780.0, 62.0, -320.0)),
	]
	_digit_halves = [
		DigitBuf.new("PlaqueDigitsNorth", Vector3(-36.0, 50.0, -480.0)),
		DigitBuf.new("PlaqueDigitsSouth", Vector3(-36.0, 48.0,  340.0)),
	]


func _quad_for(gx: float, gz: float) -> QuadChunk:
	var pt := Vector2(gx, gz)
	if CORE_SQUARE.has_point(pt) or CHAVEZ_STRIP.has_point(pt):
		return _quads[0]
	if gz < -960.0 and gx >= -780.0:
		return _quads[2]
	if gx < -220.0:
		return _quads[1]
	if gz >= 100.0:
		return _quads[3]
	return _quads[4]


func _push_box(q: QuadChunk, xf: Transform3D, col: Color, rough: float = 0.68, metal: float = 0.0, pat: float = 0.0) -> void:
	var loc := Transform3D(xf.basis, xf.origin - q.origin)
	q.boxes.append([loc, col.srgb_to_linear(), Color(rough, metal, pat)])
	stats["prop_instances"] += 1


func _push_cyl(q: QuadChunk, xf: Transform3D, col: Color, rough: float = 0.55, metal: float = 0.0, pat: float = 0.0) -> void:
	var loc := Transform3D(xf.basis, xf.origin - q.origin)
	q.cyls.append([loc, col.srgb_to_linear(), Color(rough, metal, pat)])
	stats["prop_instances"] += 1


func _push_ball(q: QuadChunk, xf: Transform3D, col: Color, rough: float = 0.78) -> void:
	var loc := Transform3D(xf.basis, xf.origin - q.origin)
	q.balls.append([loc, col.srgb_to_linear(), Color(rough, 0.0, 0.0)])
	stats["prop_instances"] += 1


# =============================================================================
# PER-LOT MICRO-LANDSCAPING & POLE-TO-EAVE SERVICE DROP
# =============================================================================

func _dress_lot(lot: Dictionary) -> void:
	var cx: float = float(lot["cx"])
	var cz: float = float(lot["cz"])
	var sx: float = float(lot["sx"])
	var sz: float = float(lot["sz"])
	var yaw: float = float(lot["yaw"])
	var y0: float = float(lot.get("y0", _wd.sample_height(cx, cz)))
	var y1: float = float(lot["y1"])
	var area: float = float(lot["area"])
	var is_walkin: bool = bool(lot.get("is_walkin", false))

	var pt := Vector2(cx, cz)
	var rinfo: Dictionary = _nearest_road_info(pt)
	var r_clr: float = float(rinfo["clr"])
	if r_clr > 36.0:
		return
	var r_q: Vector2 = rinfo["q"]
	var to_street := (r_q - pt).normalized()
	if to_street.length_squared() < 0.01:
		return

	# Find the exact rotated OBB face pointing toward the nearest street (zero per-lot array allocations!)
	var u := Vector2(cos(yaw), -sin(yaw))
	var v := Vector2(sin(yaw), cos(yaw))
	var du: float = u.dot(to_street)
	var dv: float = v.dot(to_street)
	var out_n: Vector2
	var half_depth: float
	var front_w: float
	if absf(du) >= absf(dv):
		out_n = u if du >= 0.0 else -u
		half_depth = sx * 0.5
		front_w = sz
	else:
		out_n = v if dv >= 0.0 else -v
		half_depth = sz * 0.5
		front_w = sx

	var tan_2d := Vector2(-out_n.y, out_n.x)    # tangent along front facade
	var wall_center := Vector2(cx + out_n.x * half_depth, cz + out_n.y * half_depth)
	var wall_clr: float = road_clearance(wall_center)
	if wall_clr < 0.85:
		return

	var q: QuadChunk = _quad_for(cx, cz)
	var is_residential: bool = area < 340.0 and front_w < 20.0
	var ground_y: float = _wd.sample_height(wall_center.x, wall_center.y)
	var facade_frame := Transform3D(
		Basis(Vector3(tan_2d.x, 0.0, tan_2d.y), Vector3.UP, Vector3(out_n.x, 0.0, out_n.y)),
		Vector3(wall_center.x, ground_y, wall_center.y)
	)

	# 1. DARK OREGON CEDAR BARK-DUST FOUNDATION PLANTING BEDS (draped +0.035m over DEM, strict +0.35m OBB & +1.5m HERO margin!)
	if wall_clr >= 2.05 and not _near_existing_bark(wall_center + out_n * 0.9, 1.4):
		var bed_d: float = clampf(minf(1.25, wall_clr - 1.50), 0.55, 1.25)
		if is_residential and front_w >= 6.5:
			# Split left & right of front porch walk so bark-dust frames the walkway cleanly!
			var side_w: float = maxf(1.5, (front_w - 2.40) * 0.5)
			for sgn: float in [-1.0, 1.0]:
				var strip_c: Vector2 = wall_center + tan_2d * (sgn * (1.20 + side_w * 0.5)) + out_n * (bed_d * 0.5 + BLDG_OBB_MARGIN_M + 0.02)
				if road_clearance(strip_c) >= CURB_MARGIN_M + bed_d * 0.5:
					if not _is_strip_clear_of_hero(strip_c, tan_2d, out_n, side_w, bed_d):
						_note_hero_reject()
					elif _is_strip_clear_of_buildings(strip_c, tan_2d, out_n, side_w, bed_d, BLDG_OBB_MARGIN_M):
						_add_draped_strip(q.bark, q.origin, strip_c, tan_2d, out_n, side_w, bed_d, BARK_LIFT_M, 2)
						stats["bark_beds"] += 1
					else:
						_note_obb_reject("obb_rejected_bark")
		else:
			var strip_w: float = clampf(front_w - 1.2, 2.2, 10.0)
			var strip_c: Vector2 = wall_center + out_n * (bed_d * 0.5 + BLDG_OBB_MARGIN_M + 0.02)
			if road_clearance(strip_c) >= CURB_MARGIN_M + bed_d * 0.5:
				if not _is_strip_clear_of_hero(strip_c, tan_2d, out_n, strip_w, bed_d):
					_note_hero_reject()
				elif _is_strip_clear_of_buildings(strip_c, tan_2d, out_n, strip_w, bed_d, BLDG_OBB_MARGIN_M):
					_add_draped_strip(q.bark, q.origin, strip_c, tan_2d, out_n, strip_w, bed_d, BARK_LIFT_M, 3)
					stats["bark_beds"] += 1
				else:
					_note_obb_reject("obb_rejected_bark")

	# 2. RESIDENTIAL CONCRETE FRONT WALK, STEPPED PORCH STAIRS (WITH LAYER-1 COLLIDERS), FLARED DRIVEWAY & CRAFTSMAN PORCH
	if is_residential:
		var lot_hash: int = abs(int(cx * 13.0 + cz * 7.0))

		# Craftsman porch steps (risers <= 0.18 m, treads >= 0.30 m, Layer-1 ramp + stoop collider),
		# railings (wood or wrought iron), planters & brass house-number plaque!
		var porch_foot_z: float = 0.96
		if wall_clr >= 1.95:
			porch_foot_z = _add_craftsman_porch(q, facade_frame, wall_center, out_n, tan_2d, front_w, lot_hash, cx, cz, y0, is_walkin)

		var walk_z0: float = maxf(0.96, porch_foot_z - 0.06)
		var walk_len: float = clampf(wall_clr - (walk_z0 + 0.85), 0.0, 11.5)
		if walk_len >= 1.15:
			var walk_start: Vector2 = wall_center + out_n * walk_z0
			var walk_end: Vector2 = walk_start + out_n * walk_len
			if road_clearance(walk_end) >= CURB_MARGIN_M:
				if not _is_segment_clear_of_hero(walk_start, walk_end, tan_2d, 0.575):
					_note_hero_reject()
				elif _is_segment_clear_of_buildings(walk_start, walk_end, tan_2d, 0.575, BLDG_OBB_MARGIN_M):
					_add_draped_walkway(q.walk, q.origin, walk_start, walk_end, tan_2d, 1.15)
					stats["front_walks"] += 1
				else:
					_note_obb_reject("obb_rejected_walks")

				# Curbside residential mailbox on cedar post tucked neatly beside front walk!
				var mb_p2: Vector2 = walk_end - out_n * 0.45 + tan_2d * 0.92
				if road_clearance(mb_p2) >= CURB_MARGIN_M + 0.25:
					if _is_in_hero_exclusion(mb_p2):
						_note_hero_reject()
					elif _is_clear_of_buildings(mb_p2, BLDG_OBB_MARGIN_M + 0.15):
						_add_mailbox(q, mb_p2, out_n)
						stats["mailboxes"] += 1
					else:
						_note_obb_reject("obb_rejected_mailboxes")

		# Flared concrete driveway apron & curb cut on ~68% of residential lots with clear side yard
		if wall_clr >= 4.2 and (lot_hash % 10) < 7:
			var drv_side: float = 1.0 if (lot_hash % 2 == 0) else -1.0
			var drv_off: float = drv_side * (front_w * 0.5 + 1.85)
			var drv_in: Vector2 = wall_center + tan_2d * drv_off + out_n * (BLDG_OBB_MARGIN_M + 0.05)
			var drv_clr: float = road_clearance(drv_in)
			if drv_clr >= 3.2 and drv_clr <= 15.0:
				var drv_len: float = drv_clr - 0.12
				var drv_curb: Vector2 = drv_in + out_n * drv_len
				if road_clearance(drv_curb) >= 0.05 and not STATION9_LOT.has_point(drv_curb):
					if not _is_segment_clear_of_hero(drv_in, drv_curb, tan_2d, 1.425):
						_note_hero_reject()
					elif _is_segment_clear_of_buildings(drv_in, drv_curb, tan_2d, 1.425, BLDG_OBB_MARGIN_M):
						_add_flared_driveway_apron(q.walk, q.origin, drv_in, drv_curb, tan_2d, out_n, 2.85)
						_record_driveway_curb(drv_curb)
						stats["driveway_aprons"] += 1
					else:
						_note_obb_reject("obb_rejected_walks")

	# 3. OVERHEAD PGE UTILITY SERVICE DROP (REAL POLE -> WEATHERHEAD EAVE!)
	var pole: Vector3 = _find_nearest_pole(pt, 36.0)
	if pole.x < 1e9:
		var to_pole := Vector2(pole.x - cx, pole.z - cz).normalized()
		# Closest face on the building's rotated OBB perimeter facing the pole
		var pu: float = u.dot(to_pole)
		var pv: float = v.dot(to_pole)
		var eave_n: Vector2
		var eave_d: float
		if absf(pu) >= absf(pv):
			eave_n = u if pu >= 0.0 else -u
			eave_d = sx * 0.5
		else:
			eave_n = v if pv >= 0.0 else -v
			eave_d = sz * 0.5
		var eave_2d := Vector2(cx + eave_n.x * (eave_d + 0.06), cz + eave_n.y * (eave_d + 0.06))
		var mid_2d := (eave_2d + Vector2(pole.x, pole.z)) * 0.5
		if not STATION9_WIRE_CLEAR.has_point(eave_2d) and not STATION9_WIRE_CLEAR.has_point(mid_2d):
			var span: float = eave_2d.distance_to(Vector2(pole.x, pole.z))
			if span >= 3.8 and span <= 34.0:
				var eave_g: float = _wd.sample_height(eave_2d.x, eave_2d.y)
				var pole_top := Vector3(pole.x, pole.y + POLE_ATTACH_H_M, pole.z)
				var eave_y: float = clampf(y1 - 0.35, eave_g + 3.4, pole.y + POLE_ATTACH_H_M - 0.35)
				var eave_pt := Vector3(eave_2d.x, eave_y, eave_2d.y)
				var sag: float = clampf(span * 0.030, 0.22, 0.78)
				q.wire.add_catenary(pole_top - q.origin, eave_pt - q.origin, sag, 0.025, 5)
				# Secondary lower fiber/coax drop on ~55% of lots
				if (abs(int(cx + cz)) % 11) < 6:
					var tel_p0 := Vector3(pole.x, pole.y + TELECOM_ATTACH_H_M, pole.z)
					var tel_p1 := Vector3(eave_2d.x, maxf(eave_g + 3.1, eave_y - 0.28), eave_2d.y)
					q.wire.add_catenary(tel_p0 - q.origin, tel_p1 - q.origin, sag * 1.15, 0.017, 5)
				# Galvanized weatherhead conduit riser mast on the eave (only if clear of overlapping neighbor OBBs & HERO_SPECS!)
				if _min_building_dist(eave_2d) >= 0.0 and not _is_in_hero_exclusion(eave_2d):
					_push_cyl(
						q,
						Transform3D(Basis.from_scale(Vector3(0.055, 0.56, 0.055)), eave_pt + Vector3(0.0, 0.08, 0.0)),
						COL_GALV_PIPE, 0.38, 0.78
					)
				stats["service_drops"] += 1

	stats["lots_dressed"] += 1


# =============================================================================
# TERRAIN-DRAPED MESH BUILDERS (ZERO Z-FIGHTING!)
# =============================================================================

func _sample_pt(p2: Vector2, lift: float, origin: Vector3) -> Vector3:
	return Vector3(p2.x, _wd.sample_height(p2.x, p2.y) + lift, p2.y) - origin


func _add_draped_strip(
	acc: MeshAccum, origin: Vector3, center: Vector2,
	u_dir: Vector2, v_dir: Vector2, width_u: float, depth_v: float,
	lift: float, segs_u: int
) -> void:
	var hu: float = width_u * 0.5
	var hv: float = depth_v * 0.5
	for i in range(segs_u):
		var t0: float = float(i) / float(segs_u)
		var t1: float = float(i + 1) / float(segs_u)
		var u0: float = lerpf(-hu, hu, t0)
		var u1: float = lerpf(-hu, hu, t1)
		var p00: Vector3 = _sample_pt(center + u_dir * u0 - v_dir * hv, lift, origin)
		var p10: Vector3 = _sample_pt(center + u_dir * u1 - v_dir * hv, lift, origin)
		var p11: Vector3 = _sample_pt(center + u_dir * u1 + v_dir * hv, lift, origin)
		var p01: Vector3 = _sample_pt(center + u_dir * u0 + v_dir * hv, lift, origin)
		acc.add_quad(p00, p10, p11, p01, t0, t1, 0.0, 1.0)


func _add_draped_walkway(acc: MeshAccum, origin: Vector3, start_2d: Vector2, end_2d: Vector2, tan_2d: Vector2, width: float) -> void:
	var total_len: float = start_2d.distance_to(end_2d)
	var segs: int = maxi(2, int(ceil(total_len / 1.8)))
	var hw: float = width * 0.5
	for i in range(segs):
		var t0: float = float(i) / float(segs)
		var t1: float = float(i + 1) / float(segs)
		var c0: Vector2 = start_2d.lerp(end_2d, t0)
		var c1: Vector2 = start_2d.lerp(end_2d, t1)
		var p00: Vector3 = _sample_pt(c0 - tan_2d * hw, WALK_LIFT_M, origin)
		var p10: Vector3 = _sample_pt(c0 + tan_2d * hw, WALK_LIFT_M, origin)
		var p11: Vector3 = _sample_pt(c1 + tan_2d * hw, WALK_LIFT_M, origin)
		var p01: Vector3 = _sample_pt(c1 - tan_2d * hw, WALK_LIFT_M, origin)
		acc.add_quad(p00, p10, p11, p01, 0.0, 1.0, t0 * total_len, t1 * total_len)


func _add_flared_driveway_apron(
	acc: MeshAccum, origin: Vector3, inner_2d: Vector2, curb_2d: Vector2,
	tan_2d: Vector2, out_n: Vector2, base_w: float
) -> void:
	var total_len: float = inner_2d.distance_to(curb_2d)
	var flare_len: float = minf(1.35, total_len * 0.35)
	var neck_2d: Vector2 = curb_2d - out_n * flare_len
	var hw: float = base_w * 0.5
	var hw_flare: float = hw + 0.72

	# Straight driveway approach ribbon
	var segs: int = maxi(2, int(ceil((total_len - flare_len) / 2.2)))
	for i in range(segs):
		var t0: float = float(i) / float(segs)
		var t1: float = float(i + 1) / float(segs)
		var c0: Vector2 = inner_2d.lerp(neck_2d, t0)
		var c1: Vector2 = inner_2d.lerp(neck_2d, t1)
		var p00: Vector3 = _sample_pt(c0 - tan_2d * hw, WALK_LIFT_M, origin)
		var p10: Vector3 = _sample_pt(c0 + tan_2d * hw, WALK_LIFT_M, origin)
		var p11: Vector3 = _sample_pt(c1 + tan_2d * hw, WALK_LIFT_M, origin)
		var p01: Vector3 = _sample_pt(c1 - tan_2d * hw, WALK_LIFT_M, origin)
		acc.add_quad(p00, p10, p11, p01, 0.0, 1.0, t0 * (total_len - flare_len), t1 * (total_len - flare_len))

	# Flared curb-cut trapezoid meeting the street gutter cleanly
	var f00: Vector3 = _sample_pt(neck_2d - tan_2d * hw, WALK_LIFT_M, origin)
	var f10: Vector3 = _sample_pt(neck_2d + tan_2d * hw, WALK_LIFT_M, origin)
	var f11: Vector3 = _sample_pt(curb_2d + tan_2d * hw_flare, WALK_LIFT_M * 0.72, origin)
	var f01: Vector3 = _sample_pt(curb_2d - tan_2d * hw_flare, WALK_LIFT_M * 0.72, origin)
	acc.add_quad(f00, f10, f11, f01, 0.0, 1.0, 0.0, flare_len)

	# Crisp PBOT concrete depressed-curb flare wing cheeks (left & right beveled concrete returns!)
	var wing_w: float = 0.24
	for sgn: float in [-1.0, 1.0]:
		var w_in_0: Vector2 = neck_2d + tan_2d * (sgn * hw)
		var w_in_1: Vector2 = curb_2d + tan_2d * (sgn * hw_flare)
		var w_out_0: Vector2 = neck_2d + tan_2d * (sgn * (hw + wing_w))
		var w_out_1: Vector2 = curb_2d + tan_2d * (sgn * (hw_flare + wing_w * 0.75))
		var q00: Vector3 = _sample_pt(w_in_0, WALK_LIFT_M, origin)
		var q10: Vector3 = _sample_pt(w_out_0, WALK_LIFT_M + 0.032, origin)
		var q11: Vector3 = _sample_pt(w_out_1, WALK_LIFT_M * 0.72 + 0.018, origin)
		var q01: Vector3 = _sample_pt(w_in_1, WALK_LIFT_M * 0.72, origin)
		if sgn > 0.0:
			acc.add_quad(q00, q10, q11, q01, 0.0, 0.16, 0.0, flare_len)
		else:
			acc.add_quad(q10, q00, q01, q11, 0.0, 0.16, 0.0, flare_len)


# =============================================================================
# CRAFTSMAN PORCH RAILINGS, STEPS, PLANTERS, MAILBOXES & BRASS PLAQUES
# =============================================================================

func _push_porch_step_box(world_xf: Transform3D, col: Color, rough: float = 0.88, pat: float = 0.0) -> void:
	_porch_step_items.append([world_xf, col.srgb_to_linear(), Color(rough, 0.0, pat)])
	stats["prop_instances"] += 1


func _register_porch_collider(world_pos: Vector3, xf: Transform3D, size: Vector3) -> void:
	stats["porch_step_colliders"] = int(stats["porch_step_colliders"]) + 1
	if _collision_streamer != null and is_instance_valid(_collision_streamer) and _collision_streamer.has_method("add_porch_step_collider"):
		_collision_streamer.call("add_porch_step_collider", world_pos, xf, size)
		return
	var key := Vector2i(int(floor(world_pos.x / PORCH_COLLIDER_CELL_M)), int(floor(world_pos.z / PORCH_COLLIDER_CELL_M)))
	if not _fallback_porch_colliders.has(key):
		_fallback_porch_colliders[key] = []
	(_fallback_porch_colliders[key] as Array).append([xf, size])


func _index_walkin_door_zones(inst: Dictionary) -> void:
	_walkin_door_zones.clear()
	for w: Variant in inst.get("walkin_colliders", []):
		if not (w is Array) or (w as Array).size() < 8:
			continue
		var door_2d: Vector2
		var out_2d: Vector2
		var half_w: float = 1.15
		if _collision_streamer != null and is_instance_valid(_collision_streamer) and _collision_streamer.has_method("get_walkin_door_info"):
			var info: Dictionary = _collision_streamer.call("get_walkin_door_info", w)
			var dw: Vector3 = info.get("real_door_world", info.get("door_world", Vector3.ZERO)) if float(info.get("inset_m", 0.0)) > 0.35 else info.get("door_world", Vector3.ZERO)
			var ow: Vector3 = info.get("outward_world", Vector3(0.0, 0.0, 1.0))
			door_2d = Vector2(dw.x, dw.z)
			out_2d = Vector2(ow.x, ow.z).normalized()
			half_w = float(info.get("door_w", 1.70)) * 0.5 + 0.40
		else:
			var gx: float = float(w[0])
			var gz: float = float(w[1])
			var lu: float = float(w[2])
			var lv: float = float(w[3])
			var yaw: float = float(w[4])
			var n_w: int = clampi(int(lu / 4.2), 1, 4)
			var lx: float = -lu * 0.5 + lu * (0.5 / float(n_w))
			var lz: float = lv * 0.5
			var cy: float = cos(yaw)
			var sy: float = sin(yaw)
			door_2d = Vector2(gx + lx * cy + lz * sy, gz - lx * sy + lz * cy)
			out_2d = Vector2(sy, cy).normalized()
		var key := Vector2i(int(floor(door_2d.x / WALKIN_DOOR_CELL_M)), int(floor(door_2d.y / WALKIN_DOOR_CELL_M)))
		if not _walkin_door_zones.has(key):
			_walkin_door_zones[key] = []
		(_walkin_door_zones[key] as Array).append([door_2d, out_2d, half_w])


func _overlaps_walkin_door(p: Vector2, pad: float = 0.0) -> bool:
	if _walkin_door_zones.is_empty():
		return false
	var cx: int = int(floor(p.x / WALKIN_DOOR_CELL_M))
	var cz: int = int(floor(p.y / WALKIN_DOOR_CELL_M))
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var list: Variant = _walkin_door_zones.get(Vector2i(cx + dx, cz + dz))
			if list == null:
				continue
			for rec: Array in (list as Array):
				var d2: Vector2 = rec[0]
				var o2: Vector2 = rec[1]
				var hw: float = float(rec[2]) + pad
				var rel: Vector2 = p - d2
				var along_out: float = rel.dot(o2)
				if along_out < -0.55 - pad or along_out > 2.85 + pad:
					continue
				var side_d: float = absf(rel.x * (-o2.y) + rel.y * o2.x)
				if side_d <= hw:
					return true
	return false


func _add_craftsman_porch(
	q: QuadChunk, f: Transform3D, wall_center: Vector2, out_n: Vector2, tan_2d: Vector2,
	front_w: float, lot_hash: int, cx: float, cz: float, y0: float, is_walkin: bool
) -> float:
	var iron_style: bool = (lot_hash % 3 == 0)
	var rail_col: Color = COL_WROUGHT if iron_style else (COL_PORCH_CREAM if (lot_hash % 2 == 0) else COL_CEDAR)
	var rail_metal: float = 0.72 if iron_style else 0.0
	var rail_rough: float = 0.36 if iron_style else 0.74
	var rail_pat: float = 0.0 if iron_style else 1.0

	var ground_y: float = f.origin.y
	# Authentic elevated Portland Craftsman/Foursquare porch floor height above local DEM grade
	var porch_top_y: float = clampf(maxf(ground_y + 0.32, y0 + 0.42), ground_y + 0.16, ground_y + 0.72)
	var stoop_z0: float = BLDG_OBB_MARGIN_M + 0.02
	var stoop_z1: float = stoop_z0 + PORCH_STOOP_DEPTH_M
	var z_foot: float = stoop_z1 + PORCH_TREAD_DEPTH_M * 2.0
	var dem_foot: float = _wd.sample_height((wall_center + out_n * z_foot).x, (wall_center + out_n * z_foot).y)
	var built_stairs: bool = false
	var stair_angle: float = 0.26

	# Skip generic fake-center porch stairs on walk-in buildings (DetailedBuildingInteriors + CollisionStreamer
	# build the exact architectural entry steps & Layer-1 threshold ramp at the real walk-in doorway!).
	var center_walkin_blocked: bool = is_walkin or _overlaps_walkin_door(wall_center + out_n * 0.90, 0.95)
	if not center_walkin_blocked:
		var walk_sample_p2: Vector2 = wall_center + out_n * (stoop_z1 + PORCH_TREAD_DEPTH_M)
		var dem_walk: float = minf(dem_foot, _wd.sample_height(walk_sample_p2.x, walk_sample_p2.y))
		var raw_rise: float = porch_top_y - dem_walk
		if raw_rise > PORCH_MIN_ELEV_M:
			var n_steps: int = clampi(ceili(raw_rise / 0.175), 1, 6)
			var stair_run: float = float(n_steps) * PORCH_TREAD_DEPTH_M
			z_foot = stoop_z1 + stair_run
			var foot_p2: Vector2 = wall_center + out_n * z_foot
			dem_foot = _wd.sample_height(foot_p2.x, foot_p2.y)
			var total_rise: float = porch_top_y - dem_foot
			if total_rise > float(n_steps) * PORCH_MAX_RISER_M and n_steps < 7:
				n_steps = clampi(ceili(total_rise / 0.175), n_steps + 1, 7)
				stair_run = float(n_steps) * PORCH_TREAD_DEPTH_M
				z_foot = stoop_z1 + stair_run
				foot_p2 = wall_center + out_n * z_foot
				dem_foot = _wd.sample_height(foot_p2.x, foot_p2.y)
				total_rise = porch_top_y - dem_foot

			var flight_mid_z: float = 0.5 * (stoop_z0 + z_foot)
			var flight_depth: float = z_foot - stoop_z0
			var flight_mid_p2: Vector2 = wall_center + out_n * flight_mid_z
			var stairs_clear: bool = (
				total_rise > PORCH_MIN_ELEV_M
				and road_clearance(foot_p2) >= CURB_MARGIN_M
				and _is_strip_clear_of_hero(flight_mid_p2, tan_2d, out_n, PORCH_STEP_WIDTH_M + 0.12, flight_depth + 0.12)
				and _is_strip_clear_of_buildings(flight_mid_p2, tan_2d, out_n, PORCH_STEP_WIDTH_M, flight_depth, BLDG_OBB_MARGIN_M)
				and not _overlaps_walkin_door(flight_mid_p2, 0.70)
			)
			if not stairs_clear:
				if not _is_strip_clear_of_hero(flight_mid_p2, tan_2d, out_n, PORCH_STEP_WIDTH_M + 0.12, flight_depth + 0.12):
					_note_hero_reject()
			else:
				var timber_steps: bool = (lot_hash % 4 == 1)
				var step_col: Color = COL_TIMBER_STEP if timber_steps else COL_CONC_STEP
				var step_rough: float = 0.78 if timber_steps else 0.88
				var step_pat: float = 1.0 if timber_steps else 0.0
				var step_h: float = clampf(total_rise / float(n_steps), 0.06, PORCH_MAX_RISER_M)

				# 1. Top porch stoop landing slab (grounded solidly below local DEM -> zero floating underside!)
				var stoop_mid_z: float = 0.5 * (stoop_z0 + stoop_z1)
				var stoop_p2: Vector2 = wall_center + out_n * stoop_mid_z
				var stoop_dem: float = minf(_wd.sample_height(stoop_p2.x, stoop_p2.y), minf(ground_y, dem_foot))
				var stoop_bot: float = stoop_dem - 0.24
				var stoop_h: float = maxf(0.24, porch_top_y - stoop_bot)
				var stoop_cy: float = 0.5 * (porch_top_y + stoop_bot) - ground_y
				_push_porch_step_box(
					f * Transform3D(Basis.from_scale(Vector3(PORCH_STEP_WIDTH_M, stoop_h, PORCH_STOOP_DEPTH_M)), Vector3(0.0, stoop_cy, stoop_mid_z)),
					step_col, step_rough, step_pat
				)

				# 2. Stepped concrete/timber risers & treads descending cleanly all the way down to local DEM!
				for si in range(n_steps):
					var sz0: float = stoop_z1 + float(si) * PORCH_TREAD_DEPTH_M
					var sz_mid: float = sz0 + PORCH_TREAD_DEPTH_M * 0.5
					var s_top_y: float = porch_top_y - float(si + 1) * step_h
					var s_p2: Vector2 = wall_center + out_n * sz_mid
					var s_dem: float = minf(_wd.sample_height(s_p2.x, s_p2.y), dem_foot)
					var s_bot_y: float = s_dem - 0.22
					var s_h: float = maxf(0.14, s_top_y - s_bot_y)
					var s_cy: float = 0.5 * (s_top_y + s_bot_y) - ground_y
					var s_w: float = PORCH_STEP_WIDTH_M - 0.04 * float(si) / maxf(1.0, float(n_steps))
					var s_tint: Color = step_col if (si % 2 == 0) else step_col.darkened(0.04)
					_push_porch_step_box(
						f * Transform3D(Basis.from_scale(Vector3(s_w, s_h, PORCH_TREAD_DEPTH_M + 0.02)), Vector3(0.0, s_cy, sz_mid)),
						s_tint, step_rough, step_pat
					)
				stats["porch_step_flights"] = int(stats["porch_step_flights"]) + 1
				stats["porch_steps"] = int(stats["porch_steps"]) + n_steps + 1

				# 3. CRITICAL: Streamed Layer-1 (collision_layer = 1, collision_mask = 0) solid stair colliders:
				#    2 ultra-lean BoxShape3Ds per stepped porch (top stoop slab + smooth sloped incline ramp)!
				var stoop_col_thick: float = 0.22
				var stoop_col_len: float = PORCH_STOOP_DEPTH_M + 0.14
				var stoop_col_local := Transform3D(
					Basis.IDENTITY,
					Vector3(0.0, (porch_top_y - stoop_col_thick * 0.5) - ground_y, stoop_mid_z - 0.04)
				)
				var stoop_col_xf: Transform3D = f * stoop_col_local
				_register_porch_collider(
					stoop_col_xf.origin, stoop_col_xf,
					Vector3(PORCH_STEP_WIDTH_M + 0.08, stoop_col_thick, stoop_col_len)
				)

				var ramp_y_top: float = porch_top_y + 0.006
				var ramp_y_bot: float = dem_foot - 0.025
				var ramp_rise: float = maxf(0.05, ramp_y_top - ramp_y_bot)
				stair_angle = atan2(ramp_rise, maxf(0.20, stair_run))
				var ramp_diag: float = sqrt(stair_run * stair_run + ramp_rise * ramp_rise)
				var ramp_thick: float = 0.20
				var ramp_basis_local := Basis(Vector3.RIGHT, stair_angle)
				var ramp_top_mid := Vector3(0.0, 0.5 * (ramp_y_top + ramp_y_bot) - ground_y, stoop_z1 + stair_run * 0.5)
				var ramp_local := Transform3D(ramp_basis_local, ramp_top_mid - ramp_basis_local.y * (ramp_thick * 0.5))
				var ramp_xf: Transform3D = f * ramp_local
				_register_porch_collider(
					ramp_xf.origin, ramp_xf,
					Vector3(PORCH_STEP_WIDTH_M + 0.04, ramp_thick, ramp_diag + 0.08)
				)
				built_stairs = true

	# Flanking porch newel posts & top/bottom handrails (grounded to local DEM & clear of walk-in doors!)
	var wing_w: float = clampf(front_w * 0.24, 0.85, 1.85)
	var rail_front_z: float = z_foot - 0.08 if built_stairs else 0.90
	var rail_back_z: float = stoop_z0 + 0.06
	var stoop_top_rel: float = porch_top_y - ground_y
	var foot_dem_rel: float = dem_foot - ground_y
	var any_rail: bool = false
	for sgn: float in [-1.0, 1.0]:
		var step_x: float = sgn * 0.82
		var p_front := f * Vector3(step_x, foot_dem_rel + 0.48, rail_front_z)
		var p_back := f * Vector3(step_x, stoop_top_rel + 0.48, rail_back_z)
		var p_wing_outer := f * Vector3(sgn * (0.84 + wing_w), stoop_top_rel + 0.48, rail_back_z)
		var p_wing_mid := f * Vector3(sgn * (0.84 + wing_w * 0.5), stoop_top_rel + 0.48, rail_back_z)
		var pf2 := Vector2(p_front.x, p_front.z)
		var pb2 := Vector2(p_back.x, p_back.z)
		var pm2 := Vector2(p_wing_mid.x, p_wing_mid.z)
		var po2 := Vector2(p_wing_outer.x, p_wing_outer.z)
		if _is_in_hero_exclusion(pf2) or _is_in_hero_exclusion(pb2) or _is_in_hero_exclusion(pm2) or _is_in_hero_exclusion(po2):
			_note_hero_reject()
			continue
		if _overlaps_walkin_door(pf2, 0.15) or _overlaps_walkin_door(pb2, 0.15) or _overlaps_walkin_door(pm2, 0.15) or _overlaps_walkin_door(po2, 0.15):
			continue
		if not (_is_clear_of_buildings(pf2, BLDG_OBB_MARGIN_M)
				and _is_clear_of_buildings(pb2, BLDG_OBB_MARGIN_M)
				and _is_clear_of_buildings(pm2, BLDG_OBB_MARGIN_M)
				and _is_clear_of_buildings(po2, BLDG_OBB_MARGIN_M)):
			_note_obb_reject("obb_rejected_railings")
			continue
		any_rail = true
		# Step-flank handrail posts (grounded below local DEM -> zero floating posts!) + pitched handrail
		var front_post_bot: float = minf(foot_dem_rel, 0.0) - 0.14
		var front_post_top: float = foot_dem_rel + 0.92
		var front_post_h: float = maxf(0.86, front_post_top - front_post_bot)
		var back_post_bot: float = minf(foot_dem_rel, 0.0) - 0.14
		var back_post_top: float = stoop_top_rel + 0.88
		var back_post_h: float = maxf(0.92, back_post_top - back_post_bot)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.08, front_post_h, 0.08)), Vector3(step_x, 0.5 * (front_post_top + front_post_bot), rail_front_z)), rail_col, rail_rough, rail_metal, rail_pat)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.08, back_post_h, 0.08)), Vector3(step_x, 0.5 * (back_post_top + back_post_bot), rail_back_z)), rail_col, rail_rough, rail_metal, rail_pat)
		var h_dz: float = maxf(0.25, rail_front_z - rail_back_z)
		var h_dy: float = back_post_top - front_post_top
		var hand_ang: float = atan2(h_dy, h_dz)
		var hand_len: float = sqrt(h_dz * h_dz + h_dy * h_dy) + 0.06
		var hand_rot := Basis(Vector3.RIGHT, hand_ang)
		_push_box(q, f * Transform3D(hand_rot * Basis.from_scale(Vector3(0.06, 0.055, hand_len)), Vector3(step_x, 0.5 * (front_post_top + back_post_top) - 0.04, 0.5 * (rail_front_z + rail_back_z))), rail_col, rail_rough, rail_metal, rail_pat)

		# Horizontal porch wing balustrade + balusters
		var wing_cx: float = sgn * (0.84 + wing_w * 0.5)
		var wing_top_y: float = stoop_top_rel + 0.82
		var wing_bot_y: float = stoop_top_rel + 0.16
		var wing_bal_h: float = maxf(0.45, wing_top_y - wing_bot_y)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(wing_w, 0.06, 0.07)), Vector3(wing_cx, wing_top_y, rail_back_z)), rail_col, rail_rough, rail_metal, rail_pat)
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(wing_w, 0.05, 0.06)), Vector3(wing_cx, wing_bot_y, rail_back_z)), rail_col, rail_rough, rail_metal, rail_pat)
		var n_bal: int = maxi(2, mini(4, int(wing_w / 0.40)))
		for bi in range(n_bal):
			var bx: float = sgn * (1.02 + float(bi) * (wing_w - 0.32) / maxf(1.0, float(n_bal - 1)))
			var bw := f * Vector3(bx, 0.5 * (wing_top_y + wing_bot_y), rail_back_z)
			var bw2 := Vector2(bw.x, bw.z)
			if _is_in_hero_exclusion(bw2) or _overlaps_walkin_door(bw2, 0.10) or not _is_clear_of_buildings(bw2, BLDG_OBB_MARGIN_M):
				continue
			if iron_style:
				_push_cyl(q, f * Transform3D(Basis.from_scale(Vector3(0.022, wing_bal_h, 0.022)), Vector3(bx, 0.5 * (wing_top_y + wing_bot_y), rail_back_z)), rail_col, rail_rough, rail_metal)
			else:
				_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.036, wing_bal_h, 0.036)), Vector3(bx, 0.5 * (wing_top_y + wing_bot_y), rail_back_z)), rail_col, rail_rough, 0.0, 1.0)
	if any_rail:
		stats["porch_railings"] += 1

	# Flanking terracotta or cedar porch planters with lush PNW fern/boxwood foliage & floral pops!
	var use_cedar_box: bool = (lot_hash % 2 == 1)
	var fol_col: Color = FOLIAGE_COLS[lot_hash % FOLIAGE_COLS.size()]
	var blm_col: Color = BLOOM_COLS[(lot_hash / 2) % BLOOM_COLS.size()]
	for sgn: float in [-1.0, 1.0]:
		var px: float = sgn * 1.12
		var pz: float = rail_front_z - 0.08
		var pl_w := f * Vector3(px, 0.25, pz)
		var pl2 := Vector2(pl_w.x, pl_w.z)
		if _is_in_hero_exclusion(pl2):
			_note_hero_reject()
			continue
		if _overlaps_walkin_door(pl2, 0.20):
			continue
		if not _is_clear_of_buildings(pl2, BLDG_OBB_MARGIN_M + 0.20):
			_note_obb_reject("obb_rejected_planters")
			continue
		var pl_dem_rel: float = _wd.sample_height(pl2.x, pl2.y) - ground_y
		if use_cedar_box:
			_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.36, 0.38, 0.36)), Vector3(px, pl_dem_rel + 0.19, pz)), COL_CEDAR, 0.78, 0.0, 1.0)
		else:
			_push_cyl(q, f * Transform3D(Basis.from_scale(Vector3(0.36, 0.36, 0.36)), Vector3(px, pl_dem_rel + 0.18, pz)), COL_TERRACOTTA, 0.80, 0.0, 2.0)
		_push_ball(q, f * Transform3D(Basis.from_scale(Vector3(0.42, 0.38, 0.42)), Vector3(px, pl_dem_rel + 0.48, pz)), fol_col, 0.76)
		if (lot_hash % 3) != 2:
			_push_ball(q, f * Transform3D(Basis.from_scale(Vector3(0.16, 0.14, 0.16)), Vector3(px + sgn * 0.05, pl_dem_rel + 0.62, pz + 0.04)), blm_col, 0.65)
		stats["planters"] += 1

	# Brushed-brass house-number plaque mounted cleanly beside the front door!
	var plaque_pos := Vector3(0.92, 1.62, 0.06)
	var plaque_w := f * plaque_pos
	if not _is_in_hero_exclusion(Vector2(plaque_w.x, plaque_w.z)):
		_push_box(q, f * Transform3D(Basis.from_scale(Vector3(0.36, 0.16, 0.024)), plaque_pos), COL_BRASS, 0.28, 0.86, 3.0)
		var addr_num: String = _portland_house_number(cx, cz)
		_stamp_house_digits(f, plaque_pos + Vector3(0.0, 0.0, 0.014), addr_num, cz)
		stats["house_plaques"] += 1

	return z_foot if built_stairs else 0.96


func _add_mailbox(q: QuadChunk, p2: Vector2, out_n: Vector2) -> void:
	var gy: float = _wd.sample_height(p2.x, p2.y)
	var tan_2d := Vector2(-out_n.y, out_n.x)
	var mf := Transform3D(
		Basis(Vector3(tan_2d.x, 0.0, tan_2d.y), Vector3.UP, Vector3(out_n.x, 0.0, out_n.y)),
		Vector3(p2.x, gy, p2.y)
	)
	# Cedar post + cross-arm
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.10, 1.06, 0.10)), Vector3(0.0, 0.53, 0.0)), COL_CEDAR, 0.82, 0.0, 1.0)
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.12, 0.06, 0.34)), Vector3(0.0, 1.04, 0.06)), COL_CEDAR, 0.82, 0.0, 1.0)
	# Classic arched-top USPS mailbox body (base + barrel top + red flag)
	var m_hash: int = abs(int(p2.x * 7.0 + p2.y * 11.0)) % 3
	var m_col: Color = COL_MAIL_BLACK if m_hash == 0 else (COL_MAIL_GREEN if m_hash == 1 else COL_MAIL_GALV)
	var m_metal: float = 0.75 if m_hash == 2 else 0.35
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.20, 0.14, 0.44)), Vector3(0.0, 1.14, 0.08)), m_col, 0.36, m_metal)
	var lay := Basis(Vector3.RIGHT, PI * 0.5)
	_push_cyl(q, mf * Transform3D(lay * Basis.from_scale(Vector3(0.20, 0.44, 0.14)), Vector3(0.0, 1.21, 0.08)), m_col, 0.36, m_metal)
	# Little red outgoing-mail flag on the side
	_push_box(q, mf * Transform3D(Basis.from_scale(Vector3(0.015, 0.11, 0.045)), Vector3(0.11, 1.22, 0.16)), COL_FLAG_RED, 0.42)


func _portland_house_number(cx: float, cz: float) -> String:
	# Authentic SE Portland block numbering anchored to Station 9 = 1706 SE 39th (z=0 -> 1700 block)
	var block: int = clampi(17 + int(round(cz / 78.0)), 6, 29)
	var lot_in_blk: int = abs(int(round(cz * 0.65))) % 45
	var num: int = block * 100 + lot_in_blk * 2 + (1 if cx < -36.0 else 0)
	return str(num)


func _stamp_house_digits(f: Transform3D, local_p: Vector3, text_num: String, gz: float) -> void:
	var db: DigitBuf = _digit_halves[0] if gz < QUAD_SPLIT_Z else _digit_halves[1]
	var total_w: float = 0.0
	var spacing: float = 0.012
	for i in range(text_num.length()):
		var ch: String = text_num.substr(i, 1)
		if _digit_cache.has(ch):
			total_w += float(_digit_cache[ch][3]) + spacing
	if total_w <= 0.0:
		return
	total_w -= spacing
	var cursor_x: float = -total_w * 0.5
	var base_xf: Transform3D = Transform3D(Basis.IDENTITY, -db.origin) * f * Transform3D(Basis.IDENTITY, local_p)
	for i in range(text_num.length()):
		var ch: String = text_num.substr(i, 1)
		if not _digit_cache.has(ch):
			continue
		var entry: Array = _digit_cache[ch]
		var dv: PackedVector3Array = entry[0]
		var dn: PackedVector3Array = entry[1]
		var di: PackedInt32Array = entry[2]
		var dw: float = float(entry[3])
		var dc: Vector3 = entry[4]
		var off := Vector3(cursor_x + dw * 0.5 - dc.x, -dc.y, 0.0)
		var g_xf: Transform3D = base_xf * Transform3D(Basis.IDENTITY, off)
		var v_base: int = db.verts.size()
		for vi in range(dv.size()):
			db.verts.append(g_xf * dv[vi])
			db.norms.append((g_xf.basis * dn[vi]).normalized())
		for ii: int in di:
			db.idx.append(v_base + ii)
		cursor_x += dw + spacing


# =============================================================================
# STREET-TREE DARK OREGON CEDAR BARK-DUST ROOT WELLS
# =============================================================================

func _build_tree_root_wells(inst: Dictionary) -> void:
	## Wave 8B: Expanded street-tree dark Oregon cedar bark-dust root wells across Core + all 5 neighborhoods!
	var count: int = 0
	var per_chunk_counts: Array[int] = [0, 0, 0, 0, 0]
	var per_chunk_caps: Array[int] = [210, 85, 75, 85, 65]
	for key: String in ["broadleaves", "conifers"]:
		for t: Variant in inst.get(key, []):
			if count >= MAX_TREE_WELLS:
				return
			if not (t is Array) or (t as Array).size() < 3:
				continue
			var tx: float = float(t[0])
			var tz: float = float(t[2])
			var pt := Vector2(tx, tz)
			if not EXPANDED_ENVELOPE.has_point(pt):
				continue
			if STATION9_LOT.has_point(pt) or FRED_MEYER_LOT.has_point(pt):
				continue
			var q: QuadChunk = _quad_for(tx, tz)
			var qi: int = _quads.find(q)
			if qi >= 0 and per_chunk_counts[qi] >= per_chunk_caps[qi]:
				continue
			var clr: float = road_clearance(pt)
			# Street-tree planting strip sits cleanly right behind the curb (0.85..5.0 m from asphalt!)
			if clr < 0.85 or clr > 5.0:
				continue
			if _near_existing_bark(pt, 1.5):
				continue
			var well_s: float = clampf(clr * 0.95, 1.15, 1.75)
			if not _is_strip_clear_of_hero(pt, Vector2(1.0, 0.0), Vector2(0.0, 1.0), well_s, well_s):
				_note_hero_reject()
				continue
			if not _is_strip_clear_of_buildings(pt, Vector2(1.0, 0.0), Vector2(0.0, 1.0), well_s, well_s, BLDG_OBB_MARGIN_M):
				_note_obb_reject("obb_rejected_bark")
				continue
			_add_draped_strip(q.bark, q.origin, pt, Vector2(1.0, 0.0), Vector2(0.0, 1.0), well_s, well_s, BARK_LIFT_M, 1)
			count += 1
			if qi >= 0:
				per_chunk_counts[qi] = per_chunk_counts[qi] + 1
			stats["tree_wells"] += 1


# =============================================================================
# COMMIT ALL BATCHES (STRICTLY <= 26 DRAW CALLS, ZERO SHADOW CASTERS!)
# =============================================================================

func _commit_all() -> void:
	for q: QuadChunk in _quads:
		var root := Node3D.new()
		root.name = q.label
		root.position = q.origin
		add_child(root)

		var bark_m: ArrayMesh = q.bark.to_array_mesh()
		if bark_m != null:
			_add_mesh_node(root, "BarkDustBeds", bark_m, _bark_mat, BARK_CULL_M)

		var walk_m: ArrayMesh = q.walk.to_array_mesh()
		if walk_m != null:
			_add_mesh_node(root, "WalksAndAprons", walk_m, _conc_mat, WALK_CULL_M)

		var wire_m: ArrayMesh = q.wire.to_array_mesh()
		if wire_m != null:
			_add_mesh_node(root, "PGEServiceDrops", wire_m, _wire_mat, WIRE_CULL_M)

		_add_mm_node(root, "PorchBoxes", _unit_box, q.boxes, PORCH_CULL_M)
		_add_mm_node(root, "PorchCyls", _unit_cyl, q.cyls, PORCH_CULL_M)
		_add_mm_node(root, "PlanterFoliage", _unit_ball, q.balls, PORCH_CULL_M)

	for db: DigitBuf in _digit_halves:
		if db.verts.is_empty():
			continue
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = db.verts
		arr[Mesh.ARRAY_NORMAL] = db.norms
		arr[Mesh.ARRAY_INDEX] = db.idx
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		var holder := Node3D.new()
		holder.name = db.label
		holder.position = db.origin
		add_child(holder)
		_add_mesh_node(holder, "Digits", am, _digit_mat, PORCH_CULL_M * 0.72)

	# Wave 8B Streetscape Details: split cleanly into North (Z < 0) & South (Z >= 0) halves for fast frustum culling
	# (strictly <= 6 streetscape draw calls, total <= 38 <= 40 draw calls, zero shadow casters!)
	var sc_root := Node3D.new()
	sc_root.name = "PortlandStreetscapeV16"
	add_child(sc_root)

	var ada_n: Array = []
	var ada_s: Array = []
	for it: Array in _ada_items:
		if ((it[0] as Transform3D).origin.z) < 0.0:
			ada_n.append(it)
		else:
			ada_s.append(it)
	if _add_streetscape_mm(sc_root, "ADA_TactileWarningDomes_North", _ada_dome_mesh, _ada_mat, ada_n, ADA_CULL_M):
		stats["streetscape_draw_calls"] += 1
	if _add_streetscape_mm(sc_root, "ADA_TactileWarningDomes_South", _ada_dome_mesh, _ada_mat, ada_s, ADA_CULL_M):
		stats["streetscape_draw_calls"] += 1

	var jnt_n: Array = []
	var jnt_s: Array = []
	for it: Array in _joint_items:
		if ((it[0] as Transform3D).origin.z) < 0.0:
			jnt_n.append(it)
		else:
			jnt_s.append(it)
	if _add_streetscape_mm(sc_root, "SidewalkExpansionJoints_North", _unit_box, _joint_mat, jnt_n, JOINT_CULL_M):
		stats["streetscape_draw_calls"] += 1
	if _add_streetscape_mm(sc_root, "SidewalkExpansionJoints_South", _unit_box, _joint_mat, jnt_s, JOINT_CULL_M):
		stats["streetscape_draw_calls"] += 1

	var crb_n: Array = []
	var crb_s: Array = []
	for it: Array in _curb_items:
		if ((it[0] as Transform3D).origin.z) < 0.0:
			crb_n.append(it)
		else:
			crb_s.append(it)
	if _add_streetscape_mm(sc_root, "SidewalkCurbReveals_North", _unit_box, _curb_mat, crb_n, CURB_REVEAL_CULL_M):
		stats["streetscape_draw_calls"] += 1
	if _add_streetscape_mm(sc_root, "SidewalkCurbReveals_South", _unit_box, _curb_mat, crb_s, CURB_REVEAL_CULL_M):
		stats["streetscape_draw_calls"] += 1

	# Wave P1-C: Dedicated batched PorchSteps MultiMeshes (North/South, NOT named PorchBoxes so
	# YardAndPropPhysicsStreamer keeps railings on Layer 5 while porch stairs walk smoothly on Layer 1!).
	if not _porch_step_items.is_empty():
		var steps_root := Node3D.new()
		steps_root.name = "PortlandPorchSteps"
		add_child(steps_root)
		var st_n: Array = []
		var st_s: Array = []
		for it: Array in _porch_step_items:
			if ((it[0] as Transform3D).origin.z) < 0.0:
				st_n.append(it)
			else:
				st_s.append(it)
		_add_streetscape_mm(steps_root, "PorchSteps_North", _unit_box, _prop_mat, st_n, PORCH_CULL_M)
		_add_streetscape_mm(steps_root, "PorchSteps_South", _unit_box, _prop_mat, st_s, PORCH_CULL_M)

	# Standalone fallback Layer-1 cell StaticBody3Ds when CollisionStreamer is not present in scene tree
	if not _fallback_porch_colliders.is_empty():
		var col_root := Node3D.new()
		col_root.name = "PorchStairColliders"
		add_child(col_root)
		for cell_k: Vector2i in _fallback_porch_colliders:
			var sb := StaticBody3D.new()
			sb.name = "PorchStepsCell_%d_%d" % [cell_k.x, cell_k.y]
			sb.collision_layer = 1
			sb.collision_mask = 0
			for rec: Array in (_fallback_porch_colliders[cell_k] as Array):
				var cs := CollisionShape3D.new()
				var bx := BoxShape3D.new()
				bx.size = rec[1]
				cs.shape = bx
				cs.transform = rec[0]
				sb.add_child(cs)
			col_root.add_child(sb)


func _add_streetscape_mm(parent: Node3D, node_name: String, mesh: Mesh, mat: Material, items: Array, cull: float) -> bool:
	if items.is_empty() or mesh == null:
		return false
	var csum := Vector3.ZERO
	for it: Array in items:
		csum += (it[0] as Transform3D).origin
	var center: Vector3 = csum / float(items.size())
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		var xf: Transform3D = items[i][0]
		xf.origin -= center
		mm.set_instance_transform(i, xf)
		mm.set_instance_color(i, items[i][1])
		mm.set_instance_custom_data(i, items[i][2])
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.position = center
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visibility_range_end = cull
	mmi.visibility_range_end_margin = minf(16.0, cull * 0.12)
	mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	parent.add_child(mmi)
	stats["draw_calls"] += 1
	return true


# =============================================================================
# V16 PHASE 3B: OFFICIAL PORTLAND PBOT ADA YELLOW TACTILE DOMES,
# 1.52 M (5 FT) CONCRETE SIDEWALK EXPANSION JOINTS & CURB REVEALS
# =============================================================================

func _find_collision_streamer() -> void:
	_collision_streamer = null
	var p: Node = get_parent()
	if p == null:
		return
	for c: Node in p.get_children():
		if c.has_method("sample_walkable_surface"):
			_collision_streamer = c
			return


func _hw_for_class(hw_str: String) -> float:
	match hw_str:
		"primary", "primary_link": return 7.35
		"secondary", "secondary_link": return 6.15
		"tertiary", "tertiary_link": return 5.35
		_: return 4.55


func _ztier_for_class(hw_str: String) -> float:
	match hw_str:
		"primary", "primary_link": return 0.040
		"secondary", "secondary_link": return 0.030
		"tertiary", "tertiary_link": return 0.022
		_: return 0.012


func _is_arterial_road_name(road_name: String) -> bool:
	var low: String = road_name.to_lower()
	return (
		("chavez" in low) or ("chávez" in low) or ("hawthorne" in low)
		or ("belmont" in low) or ("stark" in low) or ("division" in low)
		or ("burnside" in low) or ("powell" in low)
		or ("28th" in low) or ("50th" in low)
	)


func _push_all_road_seg(ax: float, az: float, bx: float, bz: float, hw: float, is_art: bool, z_tier: float) -> void:
	if absf(bx - ax) + absf(bz - az) < 1.0:
		return
	var si: int = _all_road_segs.size()
	_all_road_segs.append([ax, az, bx, bz, hw, is_art, z_tier])
	var pad: float = hw + 18.0
	var ix0: int = int(floor((minf(ax, bx) - pad) / ROAD_CELL_M))
	var ix1: int = int(floor((maxf(ax, bx) + pad) / ROAD_CELL_M))
	var iz0: int = int(floor((minf(az, bz) - pad) / ROAD_CELL_M))
	var iz1: int = int(floor((maxf(az, bz) + pad) / ROAD_CELL_M))
	for ix in range(ix0, ix1 + 1):
		for iz in range(iz0, iz1 + 1):
			var key := Vector2i(ix, iz)
			if not _all_road_grid.has(key):
				_all_road_grid[key] = PackedInt32Array()
			var arr: PackedInt32Array = _all_road_grid[key]
			arr.append(si)
			_all_road_grid[key] = arr


func _build_streetscape_road_index() -> void:
	_all_road_segs.clear()
	_all_road_grid.clear()
	# 1. Core residential & arterial segments
	var n_core: int = CORE_ROADS.size() / 5
	for i in range(n_core):
		var b: int = i * 5
		var hw: float = CORE_ROADS[b + 4]
		var is_art: bool = hw >= 5.35
		var zt: float = 0.040 if hw >= 7.0 else (0.030 if hw >= 6.0 else (0.022 if hw >= 5.0 else 0.012))
		_push_all_road_seg(CORE_ROADS[b], CORE_ROADS[b + 1], CORE_ROADS[b + 2], CORE_ROADS[b + 3], minf(hw, 7.35), is_art, zt)

	# 1B. Wave 8B OSM-verified outer residential street network (Sunnyside, Richmond, Laurelhurst, Buckman, Mt. Tabor)
	var n_outer: int = OUTER_NEIGHBORHOOD_ROADS.size() / 4
	for i in range(n_outer):
		var b: int = i * 4
		_push_all_road_seg(
			OUTER_NEIGHBORHOOD_ROADS[b], OUTER_NEIGHBORHOOD_ROADS[b + 1],
			OUTER_NEIGHBORHOOD_ROADS[b + 2], OUTER_NEIGHBORHOOD_ROADS[b + 3],
			4.55, false, 0.012
		)

	# 2. Verified 9-arterial backbones (Chavez, Hawthorne, Belmont, Stark, Division, Burnside, Powell, 28th, 50th!)
	for bb: Dictionary in ARTERIAL_BACKBONES:
		var pts: Array = bb["pts"]
		var hw: float = float(bb["hw"])
		var zt: float = float(bb["z_tier"])
		for j in range(pts.size() - 1):
			var p0: Array = pts[j]
			var p1: Array = pts[j + 1]
			_push_all_road_seg(float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1]), hw, true, zt)

	# 3. Real OSM/PBOT traffic_lanes from WorldData across ALL 9 major arterials in FMA 09!
	for lane: Variant in _wd.traffic_lanes:
		if not (lane is Dictionary):
			continue
		var d: Dictionary = lane as Dictionary
		var pts: Variant = d.get("pts", [])
		if not (pts is Array) or (pts as Array).size() < 2:
			continue
		var rname: String = str(d.get("name", ""))
		var hw_str: String = str(d.get("hw", "residential"))
		var hw: float = _hw_for_class(hw_str)
		var zt: float = _ztier_for_class(hw_str)
		var is_art: bool = _is_arterial_road_name(rname)
		var arr_pts: Array = pts as Array
		for j in range(arr_pts.size() - 1):
			var p0: Variant = arr_pts[j]
			var p1: Variant = arr_pts[j + 1]
			if not (p0 is Array) or not (p1 is Array) or (p0 as Array).size() < 2 or (p1 as Array).size() < 2:
				continue
			var ax: float = float(p0[0])
			var az: float = float(p0[1])
			var bx: float = float(p1[0])
			var bz: float = float(p1[1])
			if maxf(ax, bx) < -1640.0 or minf(ax, bx) > 1640.0 or maxf(az, bz) < -1880.0 or minf(az, bz) > 1580.0:
				continue
			_push_all_road_seg(ax, az, bx, bz, hw, is_art, zt)


## Signed distance from world point p to the nearest road asphalt edge across ALL arterials & traffic_lanes.
func _all_road_clearance(p: Vector2) -> float:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best: float = 999.0
	if not _all_road_grid.has(key):
		return best
	var list: PackedInt32Array = _all_road_grid[key]
	for si: int in list:
		var rec: Array = _all_road_segs[si]
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(
			p, Vector2(float(rec[0]), float(rec[1])), Vector2(float(rec[2]), float(rec[3]))
		)
		var clr: float = p.distance_to(q) - float(rec[4])
		if clr < best:
			best = clr
	return best


func _nearest_arterial_frame(p: Vector2, max_dist: float) -> Dictionary:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	if not _all_road_grid.has(key):
		return {}
	var best_d: float = max_dist
	var best_q := p
	var best_dir := Vector2(1.0, 0.0)
	var best_hw: float = 6.15
	var best_zt: float = 0.030
	var list: PackedInt32Array = _all_road_grid[key]
	for si: int in list:
		var rec: Array = _all_road_segs[si]
		if not bool(rec[5]):
			continue
		var a := Vector2(float(rec[0]), float(rec[1]))
		var b := Vector2(float(rec[2]), float(rec[3]))
		var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
		var d: float = p.distance_to(q)
		if d < best_d:
			var delta := b - a
			if delta.length_squared() < 0.01:
				continue
			best_d = d
			best_q = q
			best_dir = delta.normalized()
			best_hw = float(rec[4])
			best_zt = float(rec[6])
	if best_d >= max_dist:
		return {}
	return {"q": best_q, "dir": best_dir, "hw": best_hw, "z_tier": best_zt, "dist": best_d}


func _nearest_cross_street(p: Vector2, art_dir: Vector2, max_dist: float) -> Dictionary:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best_d: float = max_dist
	var best_dir := Vector2(-art_dir.y, art_dir.x)
	var best_hw: float = 4.55
	var found: bool = false
	if _all_road_grid.has(key):
		var list: PackedInt32Array = _all_road_grid[key]
		for si: int in list:
			var rec: Array = _all_road_segs[si]
			var a := Vector2(float(rec[0]), float(rec[1]))
			var b := Vector2(float(rec[2]), float(rec[3]))
			var delta := b - a
			if delta.length_squared() < 1.0:
				continue
			var sdir := delta.normalized()
			# Must be a crossing street (angle >= ~50 deg from arterial)
			if absf(sdir.dot(art_dir)) > 0.62:
				continue
			var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
			var d: float = p.distance_to(q)
			if d < best_d:
				best_d = d
				best_dir = sdir
				best_hw = float(rec[4])
				found = true
	return {"found": found, "dir": best_dir, "hw": best_hw}


## Exact PBOT sidewalk slab / curb top height (matches pbot_sidewalks_v4.glb & Station 9 flat sidewalks!).
func _sample_pbot_sidewalk_y(gx: float, gz: float, z_tier: float, is_curb: bool) -> float:
	var base: float = _wd.sample_height(gx, gz)
	var on_st9_flat: bool = gx >= -46.5 and gx <= -25.5 and gz >= -45.5 and gz <= 40.5
	var y_formula: float
	if on_st9_flat:
		y_formula = maxf(base, _wd.st9_z0 + 0.13)
	else:
		# Matches build_v6_pbot_roads_and_streetscape.py:
		# z_base_add = 0.015 + z_tier; sidewalk top = dem + z_base_add + 0.155; curb top = dem + z_base_add + 0.160
		y_formula = base + 0.015 + z_tier + (0.160 if is_curb else 0.155)
	if _collision_streamer != null and is_instance_valid(_collision_streamer):
		var y_walk: float = float(_collision_streamer.call("sample_walkable_surface", gx, gz, y_formula))
		if absf(y_walk - y_formula) <= 0.08:
			return y_walk
	return y_formula


func _surface_basis(gx: float, gz: float, x_dir_2d: Vector2) -> Basis:
	var up: Vector3 = _wd.sample_normal(gx, gz, 2.0)
	if up.y < 0.85:
		up = Vector3.UP
	var x_axis := Vector3(x_dir_2d.x, 0.0, x_dir_2d.y)
	x_axis = (x_axis - up * x_axis.dot(up)).normalized()
	var z_axis: Vector3 = x_axis.cross(up).normalized()
	return Basis(x_axis, up, z_axis)


## Sculpted 3D PBOT ADA Detectable Warning Panel (1.20 m x 0.62 m x 0.018 m):
## beveled mat with ground-buried anti-float skirt (-0.025 m) + 12x6 (72) raised 3D truncated-dome nubs!
func _build_ada_dome_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()

	var add_quad := func(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3) -> void:
		var base_i: int = verts.size()
		var n: Vector3 = (p2 - p0).cross(p1 - p0).normalized()
		verts.append(p0); verts.append(p1); verts.append(p2); verts.append(p3)
		norms.append(n); norms.append(n); norms.append(n); norms.append(n)
		idx.append(base_i); idx.append(base_i + 1); idx.append(base_i + 2)
		idx.append(base_i); idx.append(base_i + 2); idx.append(base_i + 3)

	var add_frustum := func(cx: float, cz: float, y0: float, y1: float, hx0: float, hz0: float, hx1: float, hz1: float) -> void:
		var b0 := Vector3(cx - hx0, y0, cz - hz0)
		var b1 := Vector3(cx + hx0, y0, cz - hz0)
		var b2 := Vector3(cx + hx0, y0, cz + hz0)
		var b3 := Vector3(cx - hx0, y0, cz + hz0)
		var t0 := Vector3(cx - hx1, y1, cz - hz1)
		var t1 := Vector3(cx + hx1, y1, cz - hz1)
		var t2 := Vector3(cx + hx1, y1, cz + hz1)
		var t3 := Vector3(cx - hx1, y1, cz + hz1)
		# Top face (+Y) and 4 beveled/sloped side faces (CCW outward)
		add_quad.call(t0, t1, t2, t3)
		add_quad.call(b0, b1, t1, t0)
		add_quad.call(b1, b2, t2, t1)
		add_quad.call(b2, b3, t3, t2)
		add_quad.call(b3, b0, t0, t3)

	# 1. Ground-buried perimeter skirt (-0.025..0.002) + beveled mat body (0.002..0.011)
	var hw: float = ADA_PAD_W * 0.5
	var hd: float = ADA_PAD_D * 0.5
	add_frustum.call(0.0, 0.0, -0.025, 0.011, hw, hd, hw - 0.018, hd - 0.018)

	# 2. 12 x 6 = 72 crisp raised 3D truncated-dome nubs (0.011 -> 0.018 m exact!)
	var cols: int = 12
	var rows: int = 6
	var span_x: float = ADA_PAD_W - 0.14
	var span_z: float = ADA_PAD_D - 0.12
	for ix in range(cols):
		var dx: float = -span_x * 0.5 + (float(ix) + 0.5) / float(cols) * span_x
		for iz in range(rows):
			var dz: float = -span_z * 0.5 + (float(iz) + 0.5) / float(rows) * span_z
			add_frustum.call(dx, dz, 0.011, ADA_PAD_H, 0.019, 0.019, 0.011, 0.011)

	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	arr[Mesh.ARRAY_INDEX] = idx
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return am


func _build_ada_tactile_domes(inst: Dictionary) -> void:
	_ada_items.clear()
	var intersections: Array = []   # [{pos: Vector2, dir: Vector2, hw: float, z_tier: float, cross_dir: Vector2, cross_hw: float}]
	var ix_grid: Dictionary = {}    # Vector2i (32 m cell) -> PackedVector2Array for O(1) intersection dedup!

	var try_add_ix := func(raw_p: Vector2) -> void:
		if raw_p.x < -1580.0 or raw_p.x > 1600.0 or raw_p.y < -1820.0 or raw_p.y > 1520.0:
			return
		var af: Dictionary = _nearest_arterial_frame(raw_p, 16.0)
		if af.is_empty():
			return
		var q: Vector2 = af["q"]
		var icx: int = int(floor(q.x / 32.0))
		var icz: int = int(floor(q.y / 32.0))
		for dx in range(-1, 2):
			for dz in range(-1, 2):
				var k := Vector2i(icx + dx, icz + dz)
				if not ix_grid.has(k):
					continue
				var pts_c: PackedVector2Array = ix_grid[k]
				for ex_p: Vector2 in pts_c:
					if q.distance_squared_to(ex_p) < 22.0 * 22.0:
						return
		var art_dir: Vector2 = af["dir"]
		var cs: Dictionary = _nearest_cross_street(q, art_dir, 18.0)
		var cdir: Vector2 = cs["dir"]
		# Orthogonalize cross-street normal cleanly for crisp corner geometry
		var perp := Vector2(-art_dir.y, art_dir.x)
		if absf(cdir.dot(perp)) < 0.75:
			cdir = perp
		else:
			cdir = perp if cdir.dot(perp) >= 0.0 else -perp
		var ck := Vector2i(icx, icz)
		var arr_k: PackedVector2Array = ix_grid.get(ck, PackedVector2Array())
		arr_k.append(q)
		ix_grid[ck] = arr_k
		intersections.append({
			"pos": q,
			"dir": art_dir,
			"hw": float(af["hw"]),
			"z_tier": float(af["z_tier"]),
			"cross_dir": cdir,
			"cross_hw": float(cs["hw"]),
		})

	# Source 1: Official signalized intersections (`signals` in sim_v4_instances.json)
	for s: Variant in inst.get("signals", []):
		if s is Array and (s as Array).size() >= 3:
			try_add_ix.call(Vector2(float(s[0]), float(s[2])))

	# Source 2: Signal gantries (`signal_gantries` — offset ~8.4 m NE from intersection center)
	for g: Variant in inst.get("signal_gantries", []):
		if g is Array and (g as Array).size() >= 3:
			try_add_ix.call(Vector2(float(g[0]) - 8.2, float(g[2]) + 8.2))

	# Source 3: Arterial x Cross-street intersections across ALL 9 major arterials + neighborhood grid!
	var art_segs: Array = []
	var all_n: int = _all_road_segs.size()
	for si in range(all_n):
		if bool(_all_road_segs[si][5]):
			art_segs.append(si)
	for ai: int in art_segs:
		var ra: Array = _all_road_segs[ai]
		var a0 := Vector2(float(ra[0]), float(ra[1]))
		var a1 := Vector2(float(ra[2]), float(ra[3]))
		var adir := (a1 - a0).normalized()
		var min_ax: float = minf(a0.x, a1.x) - 10.0
		var max_ax: float = maxf(a0.x, a1.x) + 10.0
		var min_az: float = minf(a0.y, a1.y) - 10.0
		var max_az: float = maxf(a0.y, a1.y) + 10.0
		var ix0: int = int(floor(min_ax / ROAD_CELL_M))
		var ix1: int = int(floor(max_ax / ROAD_CELL_M))
		var iz0: int = int(floor(min_az / ROAD_CELL_M))
		var iz1: int = int(floor(max_az / ROAD_CELL_M))
		var visited := {}
		for gx in range(ix0, ix1 + 1):
			for gz in range(iz0, iz1 + 1):
				var list: Variant = _all_road_grid.get(Vector2i(gx, gz))
				if list == null:
					continue
				for bi: int in (list as PackedInt32Array):
					if bi == ai or visited.has(bi):
						continue
					visited[bi] = true
					var rb: Array = _all_road_segs[bi]
					var b0 := Vector2(float(rb[0]), float(rb[1]))
					var b1 := Vector2(float(rb[2]), float(rb[3]))
					if maxf(b0.x, b1.x) < min_ax or minf(b0.x, b1.x) > max_ax:
						continue
					if maxf(b0.y, b1.y) < min_az or minf(b0.y, b1.y) > max_az:
						continue
					var bdir := (b1 - b0).normalized()
					if absf(adir.dot(bdir)) > 0.55:
						continue
					var hit: Variant = Geometry2D.segment_intersects_segment(a0, a1, b0, b1)
					if hit is Vector2:
						try_add_ix.call(hit as Vector2)
					else:
						# Catch T-intersections where cross-street terminates within 4.0 m of arterial centerline
						for end_pt: Vector2 in [b0, b1]:
							var q_end: Vector2 = Geometry2D.get_closest_point_to_segment(end_pt, a0, a1)
							if end_pt.distance_to(q_end) <= 4.0:
								try_add_ix.call(q_end)

	# Source 4: Arterial stop-controlled intersections (`signs_stop` approaching the 9 arterials)
	for st: Variant in inst.get("signs_stop", []):
		if st is Array and (st as Array).size() >= 3:
			try_add_ix.call(Vector2(float(st[0]), float(st[2])))

	stats["ada_intersections"] = intersections.size()

	var placed_grid: Dictionary = {}  # Vector2i (8 m cell) -> PackedVector2Array for O(1) pad dedup!
	var col_lin := Color(0.910, 0.718, 0.102).srgb_to_linear()

	for ix_rec: Dictionary in intersections:
		var center: Vector2 = ix_rec["pos"]
		var dir_a: Vector2 = ix_rec["dir"]
		var dir_b: Vector2 = ix_rec["cross_dir"]
		var hw_a: float = float(ix_rec["hw"])
		var hw_b: float = float(ix_rec["cross_hw"])
		var z_tier: float = float(ix_rec["z_tier"])

		for sa: float in [-1.0, 1.0]:
			for sb: float in [-1.0, 1.0]:
				# Two directional ADA curb-ramp warning pads per sidewalk corner:
				# Pad 0 faces across the arterial; Pad 1 faces across the cross-street!
				var candidates: Array = [
					[center + dir_a * (sb * (hw_b + 2.25)) + dir_b * (sa * (hw_a + 1.85)), dir_a, dir_b],
					[center + dir_a * (sb * (hw_b + 1.85)) + dir_b * (sa * (hw_a + 2.25)), dir_b, dir_a],
				]
				for cand: Array in candidates:
					var pad_c: Vector2 = cand[0]
					var u_dir: Vector2 = cand[1]
					var v_dir: Vector2 = cand[2]
					if STATION9_APRON_EXCLUDE.has_point(pad_c):
						continue

					# Strict asphalt-lane guard: center & all 4 corners must stay >= 0.40 m off ALL road asphalt!
					var on_asphalt: bool = false
					var hu: float = ADA_PAD_W * 0.5
					var hv: float = ADA_PAD_D * 0.5
					if _all_road_clearance(pad_c) < 0.40:
						on_asphalt = true
					else:
						for su: float in [-1.0, 1.0]:
							for sv: float in [-1.0, 1.0]:
								if _all_road_clearance(pad_c + u_dir * (su * hu) + v_dir * (sv * hv)) < 0.35:
									on_asphalt = true
									break
							if on_asphalt:
								break
					if on_asphalt:
						continue

					# Strict Phase 1C rotated-OBB building rejection (0 pads inside buildings!)
					if not _is_strip_clear_of_buildings(pad_c, u_dir, v_dir, ADA_PAD_W + 0.08, ADA_PAD_D + 0.08, BLDG_OBB_MARGIN_M):
						_note_obb_reject("obb_rejected_streetscape")
						continue

					# O(1) spatial dedup for skewed corners
					var pcx: int = int(floor(pad_c.x / 8.0))
					var pcz: int = int(floor(pad_c.y / 8.0))
					var dup: bool = false
					for dx in range(-1, 2):
						for dz in range(-1, 2):
							var pk := Vector2i(pcx + dx, pcz + dz)
							if not placed_grid.has(pk):
								continue
							var p_arr: PackedVector2Array = placed_grid[pk]
							for prev_p: Vector2 in p_arr:
								if pad_c.distance_squared_to(prev_p) < 1.25 * 1.25:
									dup = true
									break
							if dup:
								break
						if dup:
							break
					if dup:
						continue

					var y_sw: float = _sample_pbot_sidewalk_y(pad_c.x, pad_c.y, z_tier, false) + 0.004
					var b_surf: Basis = _surface_basis(pad_c.x, pad_c.y, u_dir)
					_ada_items.append([Transform3D(b_surf, Vector3(pad_c.x, y_sw, pad_c.y)), col_lin, Color(0.5, 0.0, 0.0)])
					var pk0 := Vector2i(pcx, pcz)
					var arr_p: PackedVector2Array = placed_grid.get(pk0, PackedVector2Array())
					arr_p.append(pad_c)
					placed_grid[pk0] = arr_p
					stats["ada_tactile_domes"] += 1


func _record_driveway_curb(p: Vector2) -> void:
	var key := Vector2i(int(floor(p.x / 16.0)), int(floor(p.y / 16.0)))
	var arr: PackedVector2Array = _driveway_curb_grid.get(key, PackedVector2Array())
	arr.append(p)
	_driveway_curb_grid[key] = arr


func _near_driveway_cut(p: Vector2, rad: float) -> bool:
	var cx: int = int(floor(p.x / 16.0))
	var cz: int = int(floor(p.y / 16.0))
	var r2: float = rad * rad
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			var key := Vector2i(cx + dx, cz + dz)
			if not _driveway_curb_grid.has(key):
				continue
			var pts: PackedVector2Array = _driveway_curb_grid[key]
			for dp: Vector2 in pts:
				if p.distance_squared_to(dp) < r2:
					return true
	return false


func _build_sidewalk_joints_and_curb_reveals() -> void:
	_joint_items.clear()
	_curb_items.clear()
	var joint_col := Color(0.22, 0.22, 0.21).srgb_to_linear()
	var curb_col := Color(0.62, 0.61, 0.58).srgb_to_linear()

	for corr: Dictionary in CORE_PED_CORRIDORS:
		var pts: Array = corr["pts"]
		var hw: float = float(corr["hw"])
		var z_tier: float = float(corr["z_tier"])
		var j_step: float = float(corr.get("joint_step", SIDEWALK_PANEL_M))
		var is_chavez: bool = String(corr["name"]).begins_with("chavez")

		for side: float in [-1.0, 1.0]:
			var dist_j: float = j_step * 0.5
			var dist_c: float = 1.52
			var cum_len: float = 0.0

			for i in range(pts.size() - 1):
				var a := Vector2(float(pts[i][0]), float(pts[i][1]))
				var b := Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))
				var delta := b - a
				var seg_len: float = delta.length()
				if seg_len < 0.5:
					continue
				var dir := delta / seg_len
				var side_n := Vector2(-dir.y, dir.x) * side
				var seg_end: float = cum_len + seg_len

				# 1. Transverse Portland concrete sidewalk expansion control joints
				while dist_j < seg_end:
					var t: float = clampf((dist_j - cum_len) / seg_len, 0.0, 1.0)
					var base_p: Vector2 = a.lerp(b, t)
					var on_st9_flat: bool = is_chavez and base_p.y >= -45.5 and base_p.y <= 40.5
					var sw_off: float = 8.55 if on_st9_flat else (hw + 2.34)
					var jc: Vector2 = base_p + side_n * sw_off
					dist_j += j_step

					if STATION9_APRON_EXCLUDE.has_point(jc):
						continue
					if _near_driveway_cut(jc, 2.6):
						continue
					var jw: float = 1.54
					var p_l: Vector2 = jc - side_n * (jw * 0.5)
					var p_r: Vector2 = jc + side_n * (jw * 0.5)
					if _all_road_clearance(jc) < 0.65 or _all_road_clearance(p_l) < 0.50 or _all_road_clearance(p_r) < 0.50:
						continue
					if not _is_strip_clear_of_buildings(jc, side_n, dir, jw + 0.08, 0.08, BLDG_OBB_MARGIN_M):
						_note_obb_reject("obb_rejected_streetscape")
						continue

					var yl: float = _sample_pbot_sidewalk_y(p_l.x, p_l.y, z_tier, false)
					var yr: float = _sample_pbot_sidewalk_y(p_r.x, p_r.y, z_tier, false)
					var ym: float = (yl + yr) * 0.5
					var b_j: Basis = _surface_basis(jc.x, jc.y, side_n)
					var xf_j := Transform3D(b_j * Basis.from_scale(Vector3(jw, 0.012, 0.032)), Vector3(jc.x, ym - 0.001, jc.y))
					var seed_j: float = fposmod(absf(jc.x * 0.13 + jc.y * 0.29), 1.0)
					_joint_items.append([xf_j, joint_col, Color(seed_j, 0.0, 0.0)])
					stats["sidewalk_joints"] += 1

				# 2. Weathered concrete curb reveal edging strips every 3.04 m (10 ft pours)
				while dist_c < seg_end:
					var t_c: float = clampf((dist_c - cum_len) / seg_len, 0.0, 1.0)
					var base_c: Vector2 = a.lerp(b, t_c)
					var on_st9_flat_c: bool = is_chavez and base_c.y >= -45.5 and base_c.y <= 40.5
					var curb_off: float = 7.65 if on_st9_flat_c else (hw + 0.44)
					var cc: Vector2 = base_c + side_n * curb_off
					dist_c += CURB_SECTION_M

					if STATION9_APRON_EXCLUDE.has_point(cc):
						continue
					if _near_driveway_cut(cc, 2.8):
						continue
					var clen: float = CURB_SECTION_M - 0.08
					var c_a: Vector2 = cc - dir * (clen * 0.48)
					var c_b: Vector2 = cc + dir * (clen * 0.48)
					if _all_road_clearance(cc) < 0.20 or _all_road_clearance(c_a) < 0.18 or _all_road_clearance(c_b) < 0.18:
						continue
					if not _is_strip_clear_of_buildings(cc, side_n, dir, 0.24, clen, BLDG_OBB_MARGIN_M):
						_note_obb_reject("obb_rejected_streetscape")
						continue

					var yc: float = _sample_pbot_sidewalk_y(cc.x, cc.y, z_tier, true)
					var b_c: Basis = _surface_basis(cc.x, cc.y, side_n)
					var xf_c := Transform3D(b_c * Basis.from_scale(Vector3(0.21, 0.014, clen)), Vector3(cc.x, yc - 0.001, cc.y))
					var tone_c: float = fposmod(absf(sin(cc.x * 12.9898 + cc.y * 78.233) * 43758.5453), 1.0)
					_curb_items.append([xf_c, curb_col, Color(tone_c, 0.0, 0.0)])
					stats["curb_reveals"] += 1

				cum_len = seg_end


func _add_mesh_node(parent: Node3D, node_name: String, mesh: Mesh, mat: Material, cull: float) -> void:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = cull
	mi.visibility_range_end_margin = minf(18.0, cull * 0.12)
	parent.add_child(mi)
	stats["draw_calls"] += 1


func _add_mm_node(parent: Node3D, node_name: String, mesh: Mesh, items: Array, cull: float) -> void:
	if items.is_empty():
		return
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		mm.set_instance_transform(i, items[i][0])
		mm.set_instance_color(i, items[i][1])
		mm.set_instance_custom_data(i, items[i][2])
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.multimesh = mm
	if DisplayServer.get_name() == "headless":
		var tfs: Array = []
		tfs.resize(items.size())
		for i in range(items.size()):
			tfs[i] = items[i][0]
		mmi.set_meta(&"instance_transforms", tfs)
	mmi.material_override = _prop_mat
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.visibility_range_end = cull
	mmi.visibility_range_end_margin = minf(14.0, cull * 0.12)
	mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	parent.add_child(mmi)
	stats["draw_calls"] += 1
