class_name PortlandV16HeroLandmarks
extends Node3D
## V16 PHASE 3 ARCHITECTURAL HERO LANDMARKS CONTROLLER (9 Hawthorne, Cesar Chavez & Division Heroes)
##
## Mounts all 9 V16 Phase 3 architectural hero GLBs 1:1 in Godot world meters (+X east, +Y up, +Z south)
## at Vector3.ZERO, gracefully skipping any GLB not yet present on disk so old buildings remain intact
## until their hero replacement lands.
##
## For each loaded hero landmark, this controller:
##   1. Configures LOD visibility range (900 m / 40 m margin), linear vertex-color albedo on vertex-colored
##      surfaces, double-sided transparent glass, wet-weather material registration, and emissive night glow.
##   2. Reads the GLB's *_Markers empty hierarchy to build exact Jolt StaticBody3D colliders:
##        - BOX_* / OBOX_*    -> Layer 2 wall colliders (BoxShape3D)
##        - FLOOR_* / STAIR_* / STEP_* / SILL_* -> Layer 1 walkable floor / stair / vestibule / bay colliders
##        - RAMP_*            -> Layer 1 ramp colliders (never Layer 2: wall probes must not read a ramp as a wall)
##        - BOLLARD_* / POLE_*-> Layer 16 cylinder prop colliders
##        - PROP_* / CORRAL_* -> Layer 16 box prop colliders
##      and frees the markers node cleanly afterward.
##   2b. Builds <node_name>_AutoWalkFloors: one Layer 1 ConcavePolygonShape3D holding every visible stair tread, stoop,
##      landing, porch, deck, platform and raised plaza the markers missed, plus the low risers in front of them, so the
##      firefighter stands on (and steps up) every hero staircase instead of clipping into hollow stair meshes.
##      run_stair_physics_audit() verifies the result against the visual mesh with rays and capsule sweeps.
##   3. Removes overlapping old generic shell/roof/AI-facade triangles (including late-streaming GLBs),
##      hides overlapping procedural storefront plaques/signs/windows inside loaded hero footprints,
##      and removes matching old CollisionStreamer building colliders so new markers own physics cleanly.
##
## Usage (after corridor detail & city shell nodes exist):
##   var v16_heroes := PortlandV16HeroLandmarks.new()
##   add_child(v16_heroes)
##   v16_heroes.setup(world_data, weather_ctrl)

const LAYER_FLOOR := 1
const LAYER_WALL := 2
const LAYER_PROP := 16

const HERO_CULL_M := 900.0
const HERO_CULL_MARGIN := 40.0
const ENTRY_RAMP_M := 1.35
const OBB_MATCH_RADIUS_M := 0.85

# --- Automatic walkable-surface colliders ---
const AUTO_WALK_MIN_AREA := 0.015         ## m². Smaller slivers (bevels, trim) never become colliders
const AUTO_WALK_TREAD_NY := 0.50          ## Up-facing from here: tread, ramp, landing. |ny| below it: riser candidate
const AUTO_WALK_BELOW_M := 0.20           ## Walkable band around the DEM: gy - 0.20 ..
const AUTO_WALK_ABOVE_M := 2.60           ## .. gy + 2.60
const AUTO_WALK_RISER_TOP_M := 2.20       ## Vertical faces topping out above gy + 2.20 are facade, not stairs
const AUTO_WALK_RISER_MIN_TOP_M := 0.05   ## Tops at the DEM add nothing the terrain collider does not already stop
const AUTO_WALK_RISER_MAX_M := 0.45       ## Tallest exposed riser / porch skirt (top minus the surface in front of it)
const AUTO_WALK_LINK_M := 0.08            ## A riser's top must meet a tread within this height
const AUTO_WALK_COVER_BELOW_M := 0.10     ## A marker box already owns surfaces inside it, down to 0.10 under it ...
const AUTO_WALK_COVER_ABOVE_M := 0.06     ## ... and up to 0.06 over its top (tighter than 0.10, so it stays inside the audit tolerance)
const AUTO_WALK_WALL_INSET_M := 0.02      ## This far inside a BOX_ wall volume a surface is hidden and skipped
const AUTO_WALK_OBB_CELL := 4.0           ## m, grid cell for the marker lookup
const AUTO_WALK_SUPPORT_CELL := 1.0       ## m, grid cell for the riser -> tread lookup
const AUTO_WALK_SKIP_WORDS: Array[String] = [
	"glass", "canopy", "awning", "roof", "foliage", "tree", "bush", "hedge", "shrub", "ivy", "vine", "leaf", "leaves",
	"grass", "garden", "plant", "sign", "neon", "marquee", "emissive", "lamp", "interior", "window", "wire", "cable",
	"flag", "curtain", "antenna", "decal", "cutout", "chainlink", "mural",
]
## Atlas names mix both ("RoofGround", "TrimInterior", "AwningTerrazzo", "RoofAndWalks"): these keep a surface walkable.
const AUTO_WALK_KEEP_WORDS: Array[String] = [
	"ground", "terrazzo", "plaza", "pavement", "paving", "stair", "step", "deck", "floor", "porch", "walk",
	"platform", "landing", "trim", "site", "concrete",
]

# --- Stair physics audit ---
const AUDIT_TOL_M := 0.06                 ## Layer 1 hit must be this close to the visual walkable top
const AUDIT_STEP_M := 0.05                ## Spacing of the sweep samples
const AUDIT_SAMPLES_PER_HERO := 24        ## Elevated tread centroids kept per hero for the audit
const AUDIT_CAPSULE_R := 0.28             ## Same capsule as the player controller
const AUDIT_CAPSULE_H := 1.80
const AUDIT_DROP_M := 0.40                ## Capsule drop starts this far above the visual top
const AUDIT_RISER_LIFT_M := 0.10          ## Riser sweep: capsule foot this far above the sidewalk
const AUDIT_MAX_FAILURES := 64
## Key stair / entrance sites. "sweeps" run sidewalk -> door threshold (world XZ); every site is also checked on the
## elevated tread centroids recorded when its AutoWalkFloors were built.
const AUDIT_SITES: Array[Dictionary] = [
	{
		"id": "hawthorne_theatre",
		"label": "Hawthorne Theatre SE 39th Ave entrance",
		"sweeps": [
			[Vector2(-47.62, -134.40), Vector2(-49.90, -134.40)],
			[Vector2(-47.62, -136.20), Vector2(-49.90, -136.20)],
			[Vector2(-47.62, -137.90), Vector2(-49.90, -137.90)],
		],
	},
	{
		"id": "hawthorne_theatre",
		"label": "Hawthorne Theatre Hawthorne Blvd plaza steps",
		"sweeps": [
			[Vector2(-61.40, -147.82), Vector2(-61.40, -142.92)],
			[Vector2(-60.50, -147.82), Vector2(-60.50, -142.92)],
		],
	},
	{"id": "game_exchange", "label": "Game Exchange"},
	{"id": "nicks_rudys", "label": "Nick's Coney Island / Rudy's"},
	{"id": "bagdad_theater", "label": "McMenamins Bagdad Theater"},
	{"id": "belmont_library", "label": "Belmont Library"},
	{"id": "sunnyside_school", "label": "Sunnyside Environmental School"},
	{"id": "franklin_high", "label": "Franklin High School"},
	{"id": "taborspace", "label": "TaborSpace"},
	{"id": "laurelhurst_park_hero", "label": "Laurelhurst Park 1914 Pavilion"},
	{"id": "mt_tabor_architecture", "label": "Mt. Tabor Gatehouse #5 & park architecture"},
	{"id": "belmont_firehouse", "label": "Belmont Firehouse"},
]

const SHELL_GLBS: Array[String] = [
	"buildings_inner_v4.glb",
	"buildings_inner_roofs_v4.glb",
	"buildings_outer_chunks_v4.glb",
	"buildings_outer_roofs_v4.glb",
	"ai_city_facades_v10.glb",
	"ai_hero_facades_v9.glb",
	"landmarks_v4.glb",
]

const PANEL_NODE_NAMES: Array[String] = [
	"HawthorneRealBusinesses",
	"PortlandLandmarksV11",
	"ChavezCorridorDetails",
	"DivisionCorridorDetails",
	"ChavezRealBusinessesAndInteriors",
	"BelmontDivisionLife",
	"BelmontDivisionInteriors",
	"HawthorneBelmontNightlife",
]

## All 9 V16 Phase 3 hero landmark specifications (world-space XZ Rect2(x, z, width, depth)).
const HERO_SPECS: Array[Dictionary] = [
	{
		"id": "chase_bank",
		"name": "Chase Bank",
		"node_name": "Hero_ChaseBank",
		"address": "3902 SE Hawthorne Blvd",
		"bldg_id": "1S1E01DA-8500-B1",
		"glb": "res://assets_v4/v16_hero_chase_bank.glb",
		"markers": "Chase_Markers",
		"shell_cut": Rect2(-26.5, -148.8, 23.2, 23.8),
		"old_obbs": [Vector2(-14.9, -137.0)],
	},
	{
		"id": "jiffy_lube",
		"name": "Jiffy Lube",
		"node_name": "Hero_JiffyLube",
		"address": "1440 SE Cesar E Chavez Blvd",
		"bldg_id": "1S1E01AD-22500-B1",
		"glb": "res://assets_v4/v16_hero_jiffy_lube.glb",
		"markers": "JiffyLube_Markers",
		"shell_cut": Rect2(-22.8, -192.2, 14.8, 24.5),
		"old_obbs": [Vector2(-15.5, -179.9)],
	},
	{
		"id": "hawthorne_theatre",
		"name": "Hawthorne Theatre",
		"node_name": "Hero_HawthorneTheatre",
		"address": "3862 SE Hawthorne Blvd",
		"bldg_id": "1S1E01DA-8600-B1",
		"glb": "res://assets_v4/v16_hero_hawthorne_theatre.glb",
		"markers": "HawthorneTheatre_Markers",
		"shell_cut": Rect2(-79.8, -145.6, 32.2, 31.2),
		"old_obbs": [Vector2(-63.7, -130.1)],
	},
	{
		"id": "bagdad_theater",
		"name": "McMenamins Bagdad Theater & Pub",
		"node_name": "Hero_BagdadTheater",
		"address": "3702 SE Hawthorne Blvd",
		"bldg_id": "1S1E01DA-12300-B1",
		"glb": "res://assets_v4/v16_hero_bagdad_theater.glb",
		"markers": "Bagdad_Markers",
		"shell_cut": Rect2(-261.0, -153.0, 32.5, 58.0),
		"old_obbs": [Vector2(-244.8, -121.9)],
	},
	{
		"id": "powells_block",
		"name": "Powell's Books & 3709-3747 SE Hawthorne North Block",
		"node_name": "Hero_PowellsBlock",
		"address": "3709-3747 SE Hawthorne Blvd",
		"bldg_id": "1S1E01AD-23600-B2",
		"glb": "res://assets_v4/v16_hero_powells_block.glb",
		"markers": "PowellsBlock_Markers",
		"shell_cut": Rect2(-272.0, -211.5, 81.6, 44.6),
		"old_obbs": [
			Vector2(-256.1, -180.9),
			Vector2(-235.9, -189.2),
			Vector2(-224.3, -189.2),
			Vector2(-212.1, -189.1),
			Vector2(-198.8, -186.6),
		],
	},
	{
		"id": "nicks_rudys",
		"name": "Nick's Famous Coney Island & Rudy's Barbershop",
		"node_name": "Hero_NicksRudys",
		"address": "3730-3746 SE Hawthorne Blvd",
		"bldg_id": "1S1E01DA-12200-B1",
		"glb": "res://assets_v4/v16_hero_nicks_rudys.glb",
		"markers": "NicksRudys_Markers",
		"shell_cut": Rect2(-231.5, -149.0, 54.8, 36.5),
		"old_obbs": [Vector2(-204.4, -130.8)],
	},
	{
		"id": "game_exchange",
		"name": "Hawthorne Game Exchange",
		"node_name": "Hero_GameExchange",
		"address": "1428 SE 36th Ave / 3615-3623 SE Hawthorne Blvd",
		"bldg_id": "1S1E01AC-2800-B1",
		"glb": "res://assets_v4/v16_hero_game_exchange.glb",
		"markers": "GameExchange_Markers",
		"shell_cut": Rect2(-347.8, -197.8, 43.2, 32.0),
		"old_obbs": [Vector2(-326.2, -181.8)],
	},
	{
		"id": "toms_bar",
		"name": "Tom's Restaurant & Bar",
		"node_name": "Hero_TomsBar",
		"address": "3871 SE Division St",
		"bldg_id": "1S1E01DD-13000-B1",
		"glb": "res://assets_v4/v16_hero_toms_bar.glb",
		"markers": "TomsBar_Markers",
		"shell_cut": Rect2(-56.4, 604.6, 22.2, 37.0),
		"old_obbs": [Vector2(-45.3, 623.1)],
	},
	{
		"id": "belmont_library",
		"name": "Belmont Library",
		"node_name": "Hero_BelmontLibrary",
		"address": "1038 SE Cesar E Chavez Blvd",
		"bldg_id": "1S1E01AD-4500-B1",
		"glb": "res://assets_v4/v16_hero_belmont_library.glb",
		"markers": "BelmontLibrary_Markers",
		"shell_cut": Rect2(-37.8, -533.5, 23.0, 34.8),
		"old_obbs": [Vector2(-26.3, -516.1)],
	},
	# --- WAVE 3C: BELMONT, STARK, BURNSIDE & PORTLAND GAS STATIONS (11 BESPOKE HEROES) ---
	{
		"id": "gas_arco_belmont",
		"name": "ARCO & Food Mart",
		"node_name": "Hero_GasArcoBelmont",
		"address": "3840 SE Belmont St",
		"bldg_id": "1S1E01AA-6700-B1",
		"glb": "res://assets_v4/v16_hero_gas_arco_belmont.glb",
		"markers": "ArcoBelmont_Markers",
		"shell_cut": Rect2(-81.6, -637.4, 24.8, 26.8),
		"old_obbs": [Vector2(-69.1, -624.0)],
	},
	{
		"id": "gas_shell_stark",
		"name": "Shell & Jacksons Food Mart",
		"node_name": "Hero_GasShellStark",
		"address": "3840 SE Stark St",
		"bldg_id": "1S1E01AA-12900-B2",
		"glb": "res://assets_v4/v16_hero_gas_shell_stark.glb",
		"markers": "ShellStark_Markers",
		"shell_cut": Rect2(-110.2, -952.4, 34.0, 27.2),
		"old_obbs": [Vector2(-84.6, -942.4), Vector2(-105.0, -936.8)],
	},
	{
		"id": "gas_76_division",
		"name": "76 Gas & Division St Food Mart",
		"node_name": "Hero_Gas76Division",
		"address": "2505 SE Cesar E Chavez Blvd",
		"bldg_id": "1S1E12AA-17600-B1",
		"glb": "res://assets_v4/v16_hero_gas_76_division.glb",
		"markers": "Gas76Division_Markers",
		"shell_cut": Rect2(-59.4, 672.5, 22.4, 18.7),
		"old_obbs": [Vector2(-44.6, 683.4), Vector2(-56.0, 677.3)],
	},
	{
		"id": "horse_brass",
		"name": "The Horse Brass Pub & Old Belmont Square",
		"node_name": "Hero_HorseBrass",
		"address": "4520-4534 SE Belmont St",
		"bldg_id": "1S2E06BB-9702-B3",
		"glb": "res://assets_v4/v16_hero_horse_brass.glb",
		"markers": "HorseBrass_Markers",
		"shell_cut": Rect2(512.0, -651.5, 36.5, 25.0),
		"old_obbs": [Vector2(530.4, -638.5)],
	},
	{
		"id": "avalon_theatre",
		"name": "Avalon Theatre & Wunderland Nickel Arcade",
		"node_name": "Hero_AvalonTheatre",
		"address": "3433-3451 SE Belmont St",
		"bldg_id": "1S1E01AB-20000-B2",
		"glb": "res://assets_v4/v16_hero_avalon_theatre.glb",
		"markers": "AvalonTheatre_Markers",
		"shell_cut": Rect2(-509.5, -690.0, 46.0, 36.0),
		"old_obbs": [Vector2(-486.4, -672.5)],
	},
	{
		"id": "movie_madness",
		"name": "Movie Madness Video & More",
		"node_name": "Hero_MovieMadness",
		"address": "4320 SE Belmont St",
		"bldg_id": "1S2E06BB-13400-B1",
		"glb": "res://assets_v4/v16_hero_movie_madness.glb",
		"markers": "MovieMadness_Markers",
		"shell_cut": Rect2(386.0, -651.4, 17.2, 39.6),
		"old_obbs": [Vector2(394.7, -631.2)],
	},
	{
		"id": "hmart_belmont",
		"name": "H Mart Belmont (1929 Belmont Dairy)",
		"node_name": "Hero_HMartBelmont",
		"address": "3301 SE Belmont St",
		"bldg_id": "1S1E01AB-23100-B3",
		"glb": "res://assets_v4/v16_hero_hmart_belmont.glb",
		"markers": "HMartBelmont_Markers",
		"shell_cut": Rect2(-666.0, -687.5, 62.5, 31.7),
		"old_obbs": [Vector2(-634.8, -671.6)],
	},
	{
		"id": "belmont_station",
		"name": "Belmont Station Biercafe & Bottle Shop",
		"node_name": "Hero_BelmontStation",
		"address": "4500 SE Stark St",
		"bldg_id": "1S2E06BB-2000-B1",
		"glb": "res://assets_v4/v16_hero_belmont_station.glb",
		"markers": "BelmontStation_Markers",
		"shell_cut": Rect2(487.2, -954.4, 17.4, 30.4),
		"old_obbs": [Vector2(496.3, -938.4)],
	},
	{
		"id": "goodfoot_babydoll",
		"name": "The Goodfoot Pub & Baby Doll Pizza",
		"node_name": "Hero_GoodfootBabyDoll",
		"address": "2821-2845 SE Stark St",
		"bldg_id": "1N1E36CC-5300-B1",
		"glb": "res://assets_v4/v16_hero_goodfoot_babydoll.glb",
		"markers": "GoodfootBabyDoll_Markers",
		"shell_cut": Rect2(-1134.0, -1005.0, 46.0, 33.0),
		"old_obbs": [Vector2(-1095.8, -988.6), Vector2(-1117.5, -989.0)],
	},
	{
		"id": "laurelhurst_theater",
		"name": "Laurelhurst Theater & Pub",
		"node_name": "Hero_LaurelhurstTheater",
		"address": "2735 E Burnside St",
		"bldg_id": "1N1E36CB-4700-B1",
		"glb": "res://assets_v4/v16_hero_laurelhurst_theater.glb",
		"markers": "LaurelhurstTheater_Markers",
		"shell_cut": Rect2(-1196.0, -1428.3, 20.4, 55.8),
		"old_obbs": [Vector2(-1185.8, -1400.4)],
	},
	{
		"id": "music_millennium",
		"name": "Music Millennium",
		"node_name": "Hero_MusicMillennium",
		"address": "3158 E Burnside St",
		"bldg_id": "1N1E36CD-20200-B1",
		"glb": "res://assets_v4/v16_hero_music_millennium.glb",
		"markers": "MusicMillennium_Markers",
		"shell_cut": Rect2(-770.8, -1347.5, 30.6, 24.7),
		"old_obbs": [Vector2(-755.5, -1335.0)],
	},
	# --- Wave 3D: Safeway Hawthorne, TaborSpace, All 10 FMA 09 Public Schools & 3 Grocery Anchors ---
	{
		"id": "safeway_hawthorne",
		"name": "Safeway on Hawthorne",
		"node_name": "Hero_SafewayHawthorne",
		"address": "2800 SE Hawthorne Blvd",
		"bldg_id": "1S1E01CB-200-B1",
		"glb": "res://assets_v4/v16_hero_safeway_hawthorne.glb",
		"markers": "SafewayHawthorne_Markers",
		"shell_cut": Rect2(-1230.0, -154.0, 101.5, 73.0),
		"old_obbs": [Vector2(-1183.0, -115.6)],
	},
	{
		"id": "taborspace",
		"name": "TaborSpace / Mt. Tabor Presbyterian Church",
		"node_name": "Hero_TaborSpace",
		"address": "5441 SE Belmont St",
		"bldg_id": "1S2E06AB-11800-B1",
		"glb": "res://assets_v4/v16_hero_taborspace.glb",
		"markers": "TaborSpace_Markers",
		"shell_cut": Rect2(1152.0, -725.5, 52.5, 60.5),
		"old_obbs": [Vector2(1177.7, -696.2)],
	},
	{
		"id": "sunnyside_school",
		"name": "Sunnyside Environmental School",
		"node_name": "Hero_SunnysideSchool",
		"address": "3421 SE Salmon St",
		"bldg_id": "1S1E01AC-16200-B1",
		"glb": "res://assets_v4/v16_hero_sunnyside_school.glb",
		"markers": "SunnysideSchool_Markers",
		"shell_cut": Rect2(-558.5, -503.0, 91.5, 86.0),
		"old_obbs": [Vector2(-543.7, -496.7), Vector2(-512.9, -448.7), Vector2(-497.2, -488.7)],
	},
	{
		"id": "richmond_school",
		"name": "Richmond Elementary School (Japanese Immersion)",
		"node_name": "Hero_RichmondSchool",
		"address": "2276 SE 41st Ave",
		"bldg_id": "1S2E06CC-19500-B3",
		"glb": "res://assets_v4/v16_hero_richmond_school.glb",
		"markers": "RichmondSchool_Markers",
		"shell_cut": Rect2(161.0, 403.0, 58.5, 95.0),
		"old_obbs": [Vector2(212.0, 423.0), Vector2(204.5, 416.3), Vector2(179.5, 422.5), Vector2(189.9, 465.5)],
	},
	{
		"id": "glencoe_school",
		"name": "Glencoe Elementary School",
		"node_name": "Hero_GlencoeSchool",
		"address": "825 SE 51st Ave",
		"bldg_id": "1S2E06BA-1800-B1",
		"glb": "res://assets_v4/v16_hero_glencoe_school.glb",
		"markers": "GlencoeSchool_Markers",
		"shell_cut": Rect2(856.0, -779.0, 63.0, 108.5),
		"old_obbs": [Vector2(898.3, -674.8), Vector2(887.5, -724.7)],
	},
	{
		"id": "franklin_high",
		"name": "Franklin High School Campus",
		"node_name": "Hero_FranklinHigh",
		"address": "5405 SE Woodward St",
		"bldg_id": "1S2E07AB-200-B16",
		"glb": "res://assets_v4/v16_hero_franklin_high.glb",
		"markers": "FranklinHigh_Markers",
		"shell_cut": Rect2(1133.5, 872.0, 145.0, 137.0),
		"shell_cuts": [Rect2(1133.5, 872.0, 145.0, 137.0), Rect2(1064.0, 972.0, 70.0, 37.0), Rect2(1261.0, 719.0, 31.0, 78.0)],
		"old_obbs": [Vector2(1276.7, 758.6), Vector2(1265.3, 933.6), Vector2(1207.9, 945.0)],
	},
	{
		"id": "mt_tabor_middle",
		"name": "Mt. Tabor Middle School",
		"node_name": "Hero_MtTaborMiddle",
		"address": "5800 SE Ash St",
		"bldg_id": "1S2E06AA-100-B1",
		"glb": "res://assets_v4/v16_hero_mt_tabor_middle.glb",
		"markers": "MtTaborMiddle_Markers",
		"shell_cut": Rect2(1372.5, -1204.0, 121.0, 108.5),
		"old_obbs": [Vector2(1433.2, -1149.2)],
	},
	{
		"id": "laurelhurst_school",
		"name": "Laurelhurst School (K-8)",
		"node_name": "Hero_LaurelhurstSchool",
		"address": "840 NE 41st Ave",
		"bldg_id": "1N2E31BC-16400-B1",
		"glb": "res://assets_v4/v16_hero_laurelhurst_school.glb",
		"markers": "LaurelhurstSchool_Markers",
		"shell_cut": Rect2(137.5, -2089.0, 121.0, 64.5),
		"old_obbs": [Vector2(184.4, -2056.3), Vector2(245.5, -2048.2)],
	},
	{
		"id": "hosford_middle",
		"name": "Hosford Middle School",
		"node_name": "Hero_HosfordMiddle",
		"address": "2303 SE 28th Pl",
		"bldg_id": "1S1E01CC-4900-B1",
		"glb": "res://assets_v4/v16_hero_hosford_middle.glb",
		"markers": "HosfordMiddle_Markers",
		"shell_cut": Rect2(-1243.0, 417.0, 111.0, 124.0),
		"old_obbs": [Vector2(-1190.8, 478.0), Vector2(-1215.4, 463.0), Vector2(-1139.4, 471.0)],
	},
	{
		"id": "atkinson_school",
		"name": "Atkinson Elementary School",
		"node_name": "Hero_AtkinsonSchool",
		"address": "5800 SE Division St",
		"bldg_id": "1S2E06DD-5800-B1",
		"glb": "res://assets_v4/v16_hero_atkinson_school.glb",
		"markers": "AtkinsonSchool_Markers",
		"shell_cut": Rect2(1324.5, 596.0, 139.0, 87.5),
		"old_obbs": [Vector2(1394.8, 641.9)],
	},
	{
		"id": "creston_school",
		"name": "Creston Elementary School",
		"node_name": "Hero_CrestonSchool",
		"address": "4701 SE Bush St",
		"bldg_id": "1S2E07BC-11800-B1",
		"glb": "res://assets_v4/v16_hero_creston_school.glb",
		"markers": "CrestonSchool_Markers",
		"shell_cut": Rect2(569.5, 1603.0, 147.0, 114.5),
		"old_obbs": [Vector2(642.2, 1658.4)],
	},
	{
		"id": "davinci_school",
		"name": "da Vinci Arts Middle School",
		"node_name": "Hero_DaVinciSchool",
		"address": "2508 NE Everett St",
		"bldg_id": "1N1E36CB-6200-B4",
		"glb": "res://assets_v4/v16_hero_davinci_school.glb",
		"markers": "DaVinciSchool_Markers",
		"shell_cut": Rect2(-1440.5, -1586.0, 95.5, 64.0),
		"old_obbs": [Vector2(-1394.1, -1551.1), Vector2(-1351.4, -1532.7)],
	},
	{
		"id": "new_seasons_hawthorne",
		"name": "New Seasons Market Hawthorne",
		"node_name": "Hero_NewSeasonsHawthorne",
		"address": "4034 SE Hawthorne Blvd",
		"bldg_id": "1S2E06CB-1000-B1",
		"glb": "res://assets_v4/v16_hero_new_seasons_hawthorne.glb",
		"markers": "NewSeasonsHawthorne_Markers",
		"shell_cut": Rect2(90.0, -152.5, 67.5, 35.5),
		"old_obbs": [Vector2(124.4, -133.8)],
	},
	{
		"id": "whole_foods_burnside",
		"name": "Whole Foods Market Burnside",
		"node_name": "Hero_WholeFoodsBurnside",
		"address": "2825 E Burnside St",
		"bldg_id": "1N1E36CB-3400-B1",
		"glb": "res://assets_v4/v16_hero_whole_foods_burnside.glb",
		"markers": "WholeFoodsBurnside_Markers",
		"shell_cut": Rect2(-1161.5, -1436.5, 51.0, 66.5),
		"old_obbs": [Vector2(-1149.1, -1403.1), Vector2(-1127.8, -1403.0)],
	},
	{
		"id": "safeway_powell",
		"name": "Safeway on Powell",
		"node_name": "Hero_SafewayPowell",
		"address": "3940 SE Powell Blvd",
		"bldg_id": "1S2E07BC-100-B1",
		"glb": "res://assets_v4/v16_hero_safeway_powell.glb",
		"markers": "SafewayPowell_Markers",
		"shell_cut": Rect2(-8.5, 1488.5, 78.0, 64.0),
		"old_obbs": [Vector2(26.9, 1520.4)],
	},
	# --- Wave 4: Complete SE Division St Corridor ("Restaurant Row", SE 20th -> SE 51st + TriMet FX2 BRT) ---
	{
		"id": "div_salt_straw_block",
		"name": "3333-3377 SE Division (Blue Star, St. Honore, Salt & Straw, Ava Gene's)",
		"node_name": "Hero_DivSaltStrawBlock",
		"address": "3333-3377 SE Division St",
		"bldg_id": "1S1E01CD-24100-B2",
		"glb": "res://assets_v4/v16_hero_div_salt_straw_block.glb",
		"markers": "DivSaltStraw_Markers",
		"shell_cut": Rect2(-667.5, 616.0, 33.7, 24.5),
		"shell_cuts": [Rect2(-698.85, 616.0, 27.35, 24.2), Rect2(-667.5, 616.0, 33.7, 24.5), Rect2(-606.4, 609.2, 32.1, 31.2)],
		"old_obbs": [Vector2(-650.7, 628.3), Vector2(-685.3, 628.2), Vector2(-590.4, 624.9)],
	},
	{
		"id": "div_lauretta_block",
		"name": "Lauretta Jean's, Wellspent Market & 33rd-34th SE Division South",
		"node_name": "Hero_DivLaurettaBlock",
		"address": "3330-3402 SE Division St",
		"bldg_id": "1S1E12AB-8400-B1",
		"glb": "res://assets_v4/v16_hero_div_lauretta_block.glb",
		"markers": "DivLauretta_Markers",
		"shell_cut": Rect2(-559.8, 657.0, 16.8, 26.0),
		"shell_cuts": [Rect2(-690.0, 657.0, 39.7, 24.8), Rect2(-632.8, 657.0, 28.4, 20.2), Rect2(-600.0, 670.2, 21.1, 13.9), Rect2(-559.8, 657.0, 16.8, 26.0)],
		"old_obbs": [Vector2(-670.4, 669.6), Vector2(-618.6, 666.9), Vector2(-551.4, 670.7), Vector2(-589.4, 677.2)],
	},
	{
		"id": "div_bollywood_block",
		"name": "Bollywood Theater, D-Street Village & 30th-31st SE Division",
		"node_name": "Hero_DivBollywoodBlock",
		"address": "3010 SE Division St",
		"bldg_id": "1S1E12BA-6000-B1",
		"glb": "res://assets_v4/v16_hero_div_bollywood_block.glb",
		"markers": "DivBollywood_Markers",
		"shell_cut": Rect2(-950.6, 656.7, 62.2, 31.5),
		"shell_cuts": [Rect2(-950.6, 656.7, 62.2, 31.5), Rect2(-960.0, 620.5, 24.3, 18.4), Rect2(-879.1, 610.3, 32.2, 29.0)],
		"old_obbs": [Vector2(-863.0, 625.0), Vector2(-953.0, 629.6), Vector2(-919.5, 672.5), Vector2(-941.1, 630.2)],
	},
	{
		"id": "div_crossing_32nd",
		"name": "Division Crossing & 31st-33rd SE Division Mixed-Use",
		"node_name": "Hero_DivCrossing32nd",
		"address": "3100-3241 SE Division St",
		"bldg_id": "1S1E12BA-4600-B1",
		"glb": "res://assets_v4/v16_hero_div_crossing_32nd.glb",
		"markers": "DivCrossing32_Markers",
		"shell_cut": Rect2(-875.45, 656.5, 65.45, 24.0),
		"shell_cuts": [Rect2(-875.45, 656.5, 65.45, 24.0), Rect2(-791.85, 657.4, 15.9, 29.5), Rect2(-846.5, 615.9, 30.0, 23.4), Rect2(-802.2, 617.5, 15.39, 22.0), Rect2(-786.81, 619.3, 37.9, 21.2)],
		"old_obbs": [Vector2(-842.7, 668.5), Vector2(-768.0, 630.0), Vector2(-838.6, 627.5), Vector2(-783.9, 672.1), Vector2(-823.9, 627.8), Vector2(-794.4, 628.5)],
	},
	{
		"id": "div_cibo_block",
		"name": "Cibo Wood-Fired Pizza & Tomorrow Theater Block",
		"node_name": "Hero_DivCiboBlock",
		"address": "3519-3542 SE Division St",
		"bldg_id": "1S1E01DC-10000-B1",
		"glb": "res://assets_v4/v16_hero_div_cibo_block.glb",
		"markers": "DivCibo_Markers",
		"shell_cut": Rect2(-454.0, 608.8, 32.4, 31.7),
		"shell_cuts": [Rect2(-454.0, 608.8, 32.4, 31.7), Rect2(-431.1, 657.4, 36.7, 24.4)],
		"old_obbs": [Vector2(-412.7, 669.6), Vector2(-437.8, 624.7)],
	},
	{
		"id": "div_37th_plaza",
		"name": "37th & Division Plaza (Collage, Pinolo Gelato, Harlow)",
		"node_name": "Hero_Div37thPlaza",
		"address": "3701-3725 SE Division St",
		"bldg_id": "1S1E01DD-17200-B2",
		"glb": "res://assets_v4/v16_hero_div_37th_plaza.glb",
		"markers": "Div37Plaza_Markers",
		"shell_cut": Rect2(-255.2, 576.5, 23.8, 64.1),
		"shell_cuts": [Rect2(-255.2, 576.5, 23.8, 64.1), Rect2(-232.0, 609.3, 26.4, 31.3)],
		"old_obbs": [Vector2(-242.0, 608.5), Vector2(-224.6, 630.9), Vector2(-210.4, 617.3), Vector2(-221.3, 613.4), Vector2(-212.0, 633.2)],
	},
	{
		"id": "div_reel_m_inn",
		"name": "Reel M Inn Tavern & Langlitz Leathers Block",
		"node_name": "Hero_DivReelMInn",
		"address": "2430-2443 SE Division St",
		"bldg_id": "1S1E12BB-6700-B1",
		"glb": "res://assets_v4/v16_hero_div_reel_m_inn.glb",
		"markers": "DivReelMInn_Markers",
		"shell_cut": Rect2(-1438.9, 656.1, 17.3, 31.0),
		"shell_cuts": [Rect2(-1438.9, 656.1, 17.3, 31.0), Rect2(-1450.9, 665.4, 9.6, 14.8), Rect2(-1413.9, 609.1, 12.7, 30.4)],
		"old_obbs": [Vector2(-1446.1, 672.8), Vector2(-1430.2, 671.8), Vector2(-1407.5, 624.3)],
	},
	{
		"id": "div_new_seasons_7corners",
		"name": "New Seasons Market Seven Corners",
		"node_name": "Hero_DivNewSeasons7C",
		"address": "1954 SE Division St",
		"bldg_id": "1S1E11AB-100-B1",
		"glb": "res://assets_v4/v16_hero_div_new_seasons_7corners.glb",
		"markers": "DivNewSeasons7C_Markers",
		"shell_cut": Rect2(-1888.8, 654.8, 41.2, 78.8),
		"old_obbs": [Vector2(-1868.1, 694.2)],
	},
	{
		"id": "div_woodsman_block",
		"name": "The Woodsman Tavern, Market & Stumptown Coffee",
		"node_name": "Hero_DivWoodsmanBlock",
		"address": "4525-4537 SE Division St",
		"bldg_id": "1S2E06CC-12500-B1",
		"glb": "res://assets_v4/v16_hero_div_woodsman_block.glb",
		"markers": "DivWoodsman_Markers",
		"shell_cut": Rect2(519.8, 554.4, 31.4, 31.4),
		"shell_cuts": [Rect2(519.8, 554.4, 31.4, 31.4), Rect2(520.3, 606.3, 17.6, 19.7)],
		"old_obbs": [Vector2(529.1, 616.1), Vector2(535.5, 570.1)],
	},
	{
		"id": "div_fx2_stations",
		"name": "TriMet FX2-Division Rapid Transit Stations (12 Platforms)",
		"node_name": "Hero_DivFX2Stations",
		"address": "SE Division St (20th to 51st Ave)",
		"bldg_id": "TRIMET-FX2-DIV",
		"glb": "res://assets_v4/v16_hero_div_fx2_stations.glb",
		"markers": "DivFX2Stations_Markers",
		"shell_cut": Rect2(-540.0, 648.0, 0.0, 0.0),
		"shell_cuts": [],
		"old_obbs": [],
	},
	# --- Wave 5: Complete SE Hawthorne Blvd Remaining Historic Blocks (SE 20th -> SE 51st) ---
	{
		"id": "haw_apizza_porqueno",
		"name": "Zach's Shack, Por Que No?, Apizza Scholls & Bar of the Gods (46th-48th)",
		"node_name": "Hero_HawApizzaPorQueNo",
		"address": "4601-4807 SE Hawthorne Blvd",
		"bldg_id": "1S2E06BD-27900-B1",
		"glb": "res://assets_v4/v16_hero_haw_apizza_porqueno.glb",
		"markers": "HawApizzaBlock_Markers",
		"shell_cut": Rect2(677.25, -196.10, 92.25, 31.70),
		"shell_cuts": [
			Rect2(566.90, -182.80, 11.40, 17.60),
			Rect2(577.50, -185.30, 10.90, 20.10),
			Rect2(587.30, -200.30, 20.30, 35.20),
			Rect2(618.20, -182.25, 10.25, 16.50),
			Rect2(627.75, -191.55, 50.25, 26.40),
			Rect2(677.25, -196.10, 92.25, 31.70),
		],
		"old_obbs": [
			Vector2(572.6, -174.0), Vector2(582.8, -175.2), Vector2(597.6, -182.7),
			Vector2(623.3, -174.0), Vector2(655.1, -178.5), Vector2(723.3, -180.3),
		],
	},
	{
		"id": "haw_spaceroom_quarterworld",
		"name": "Space Room Lounge, QuarterWorld Arcade & Sapphire Hotel (48th-51st)",
		"node_name": "Hero_HawSpaceRoomQW",
		"address": "4800-5018 SE Hawthorne Blvd",
		"bldg_id": "1S2E06CA-12500-B1",
		"glb": "res://assets_v4/v16_hero_haw_spaceroom_quarterworld.glb",
		"markers": "HawSpaceRoomQW_Markers",
		"shell_cut": Rect2(727.2, -145.4, 19.1, 19.9),
		"shell_cuts": [
			Rect2(727.2, -145.4, 19.1, 19.9),
			Rect2(741.3, -196.1, 28.4, 31.8),
			Rect2(849.7, -144.4, 31.9, 19.8),
			Rect2(784.2, -145.5, 31.8, 30.3),
			Rect2(784.7, -192.4, 30.6, 26.4),
			Rect2(815.9, -192.8, 30.4, 28.2),
		],
		"old_obbs": [
			Vector2(736.7, -135.4), Vector2(865.6, -134.5), Vector2(800.1, -130.3),
			Vector2(800.0, -179.2), Vector2(831.1, -178.7),
		],
	},
	{
		"id": "haw_waffle_friedegg",
		"name": "Fried Egg I'm In Love, Red Light, Waffle Window & 1929 Douglas Bldg",
		"node_name": "Hero_HawWaffleFriedEgg",
		"address": "3525-3632 SE Hawthorne Blvd",
		"bldg_id": "1S1E01DB-7400-B1",
		"glb": "res://assets_v4/v16_hero_haw_waffle_friedegg.glb",
		"markers": "HawWaffleFriedEgg_Markers",
		"shell_cut": Rect2(-367.5, -148.3, 23.8, 31.2),
		"shell_cuts": [
			Rect2(-453.3, -196.95, 31.0, 28.7),
			Rect2(-423.1, -197.3, 16.4, 29.1),
			Rect2(-407.2, -210.6, 19.0, 42.5),
			Rect2(-403.3, -148.5, 15.4, 21.8),
			Rect2(-388.3, -148.1, 12.6, 25.9),
			Rect2(-375.9, -147.9, 8.4, 26.6),
			Rect2(-367.5, -148.3, 23.8, 31.2),
			Rect2(-331.6, -148.0, 27.9, 18.9),
			Rect2(-305.0, -148.0, 30.0, 31.0),
		],
		"old_obbs": [
			Vector2(-437.8, -182.6), Vector2(-414.9, -182.8), Vector2(-397.7, -189.4),
			Vector2(-395.6, -137.6), Vector2(-382.0, -135.2), Vector2(-371.7, -134.6),
			Vector2(-355.6, -132.7), Vector2(-317.6, -138.5), Vector2(-290.0, -132.5),
		],
	},
	{
		"id": "haw_cubo_bazi_32nd",
		"name": "El Cubo de Cuba, Bazi Bierbrasserie, Mud Bay & Tov Coffee Bus (31st-33rd)",
		"node_name": "Hero_HawCuboBazi",
		"address": "3106-3212 SE Hawthorne Blvd",
		"bldg_id": "1S1E01CA-4800-B2",
		"glb": "res://assets_v4/v16_hero_haw_cubo_bazi_32nd.glb",
		"markers": "HawCuboBazi_Markers",
		"shell_cut": Rect2(-883.40, -148.30, 13.25, 15.85),
		"shell_cuts": [
			Rect2(-883.40, -148.30, 13.25, 15.85),
			Rect2(-853.75, -148.60, 20.90, 31.20),
			Rect2(-853.85, -117.75, 7.40, 8.05),
			Rect2(-861.00, -113.00, 7.30, 10.90),
			Rect2(-833.25, -148.55, 10.40, 31.15),
			Rect2(-805.40, -148.85, 35.60, 31.45),
			Rect2(-770.30, -145.75, 11.95, 15.70),
			Rect2(-800.40, -118.30, 14.60, 19.90),
			Rect2(-848.00, -190.35, 10.80, 20.20),
			Rect2(-834.45, -193.20, 14.60, 22.75),
			Rect2(-792.70, -186.00, 18.45, 8.65),
		],
		"old_obbs": [
			Vector2(-876.8, -140.4), Vector2(-843.3, -133.0), Vector2(-828.0, -133.0),
			Vector2(-787.6, -133.1), Vector2(-842.6, -180.3), Vector2(-827.1, -181.8),
			Vector2(-783.5, -181.7),
		],
	},
	{
		"id": "haw_common_grounds_43rd",
		"name": "Common Grounds Coffeehouse, Taborly Wines & 43rd Hawthorne Block",
		"node_name": "Hero_HawCommonGrounds",
		"address": "4300-4351 SE Hawthorne Blvd",
		"bldg_id": "1S2E06BC-18500-B1",
		"glb": "res://assets_v4/v16_hero_haw_common_grounds_43rd.glb",
		"markers": "HawCommonGrounds_Markers",
		"shell_cut": Rect2(345.6, -197.9, 11.8, 31.1),
		"shell_cuts": [
			Rect2(317.1, -196.7, 19.8, 30.6),
			Rect2(345.6, -197.9, 11.8, 31.1),
			Rect2(358.4, -201.7, 9.7, 35.0),
			Rect2(374.5, -196.2, 12.0, 29.4),
			Rect2(387.8, -192.4, 13.8, 25.4),
			Rect2(330.7, -146.0, 16.2, 17.9),
		],
		"old_obbs": [
			Vector2(327.0, -181.4), Vector2(351.5, -182.3), Vector2(363.2, -184.2),
			Vector2(380.5, -181.5), Vector2(394.7, -179.7), Vector2(338.8, -137.0),
		],
	},
	{
		"id": "haw_jam_22nd_gateway",
		"name": "Jam on Hawthorne, 1928 Santa Barbara & Caldwell Apts & 7-Eleven (20th-23rd)",
		"node_name": "Hero_HawJam22nd",
		"address": "1930-2239 SE Hawthorne Blvd",
		"bldg_id": "1S1E02AD-22500-B1",
		"glb": "res://assets_v4/v16_hero_haw_jam_22nd_gateway.glb",
		"markers": "HawJam22nd_Markers",
		"shell_cut": Rect2(-1646.8, -217.6, 61.2, 46.8),
		"shell_cuts": [
			Rect2(-1646.8, -217.6, 61.2, 46.8),
			Rect2(-1741.7, -150.5, 28.5, 26.8),
			Rect2(-1698.2, -151.0, 29.7, 23.7),
			Rect2(-1840.6, -161.3, 25.9, 24.4),
		],
		"old_obbs": [
			Vector2(-1616.2, -194.2), Vector2(-1727.5, -137.1),
			Vector2(-1683.3, -139.2), Vector2(-1827.6, -149.1),
		],
	},
	# --- Wave 6: Belmont, Burnside, Glisan, Powell Gas Stations, Parks, Lone Fir & Providence Hospital (16 GLBs) ---
	{
		"id": "belmont_firehouse",
		"name": "Historic Belmont Firehouse Museum (1912 Engine 9)",
		"node_name": "Hero_BelmontFirehouse",
		"address": "900 SE 35th Ave",
		"bldg_id": "1S1E01AB-9000-B1",
		"glb": "res://assets_v4/v16_hero_belmont_firehouse.glb",
		"markers": "BelmontFirehouse_Markers",
		"shell_cut": Rect2(-449.6, -637.8, 28.6, 11.8),
		"shell_cuts": [Rect2(-449.6, -637.8, 28.6, 11.8)],
		"old_obbs": [Vector2(-435.3, -631.9)],
	},
	{
		"id": "belmont_33rd_row",
		"name": "SE Belmont 33rd Row (Los Punales, Laughing Planet, Bar Loon, Aalto, Belmont Inn)",
		"node_name": "Hero_Belmont33rdRow",
		"address": "3300-3357 SE Belmont St",
		"bldg_id": "1S1E01AB-22600-B1",
		"glb": "res://assets_v4/v16_hero_belmont_33rd_row.glb",
		"markers": "Belmont33Row_Markers",
		"shell_cut": Rect2(-665.20, -639.60, 35.10, 19.80),
		"shell_cuts": [
			Rect2(-665.20, -639.60, 35.10, 19.80),
			Rect2(-629.90, -639.75, 16.20, 15.98),
			Rect2(-614.20, -637.10, 10.10, 29.50),
			Rect2(-604.10, -637.50, 13.30, 21.00),
			Rect2(-588.50, -637.50, 15.30, 22.50),
			Rect2(-604.60, -676.57, 31.40, 20.90),
		],
		"old_obbs": [
			Vector2(-659.0, -630.7), Vector2(-648.0, -629.6), Vector2(-636.6, -629.9),
			Vector2(-621.5, -631.6), Vector2(-609.2, -622.3), Vector2(-580.9, -626.2),
			Vector2(-588.9, -666.4),
		],
	},
	{
		"id": "belmont_42nd_44th",
		"name": "Slappy Cakes, 42nd-43rd Belmont Mixed-Use & Tabor Bread",
		"node_name": "Hero_Belmont4244",
		"address": "4246-4438 SE Belmont St",
		"bldg_id": "1S2E06BB-12800-B1",
		"glb": "res://assets_v4/v16_hero_belmont_42nd_44th.glb",
		"markers": "Belmont4244_Markers",
		"shell_cut": Rect2(281.42, -650.8, 29.5, 31.4),
		"shell_cuts": [
			Rect2(281.42, -650.8, 29.5, 31.4),
			Rect2(281.0, -630.9, 0.42, 11.5),
			Rect2(281.0, -650.8, 0.42, 0.72),
			Rect2(311.8, -651.0, 40.6, 35.1),
			Rect2(458.1, -651.1, 17.5, 18.8),
		],
		"old_obbs": [Vector2(295.9, -635.1), Vector2(332.1, -633.5), Vector2(466.8, -641.7)],
	},
	{
		"id": "belmont_bare_bones",
		"name": "Bare Bones Cafe & Bar, 29th Belmont Corner & Plaid Pantry 2983",
		"node_name": "Hero_BelmontBareBones",
		"address": "2900-2983 SE Belmont St",
		"bldg_id": "1S1E01BA-18100-B1",
		"glb": "res://assets_v4/v16_hero_belmont_bare_bones.glb",
		"markers": "BelmontBareBones_Markers",
		"shell_cut": Rect2(-1067.9, -635.9, 17.0, 31.3),
		"shell_cuts": [
			Rect2(-1067.9, -635.9, 17.0, 31.3),
			Rect2(-1066.5, -683.4, 14.0, 29.6),
			Rect2(-1020.1, -682.2, 33.1, 25.3),
		],
		"old_obbs": [Vector2(-1059.4, -620.2), Vector2(-1059.5, -668.6), Vector2(-1003.6, -669.5)],
	},
	{
		"id": "gas_astro_powell",
		"name": "Astro Gas & Self-Service Car Wash (Powell)",
		"node_name": "Hero_GasAstroPowell",
		"address": "3911 SE Powell Blvd",
		"bldg_id": "1S1E12AD-8200-B2",
		"glb": "res://assets_v4/v16_hero_gas_astro_powell.glb",
		"markers": "GasAstroPowell_Markers",
		"shell_cut": Rect2(-3.8, 1416.0, 14.5, 42.2),
		"shell_cuts": [Rect2(-3.8, 1416.0, 14.5, 42.2), Rect2(24.9, 1437.4, 5.6, 7.9)],
		"old_obbs": [Vector2(3.5, 1437.1), Vector2(27.7, 1441.4)],
	},
	{
		"id": "gas_chevron_powell",
		"name": "Powell Chevron & ExtraMile (57th & Powell)",
		"node_name": "Hero_GasChevronPowell",
		"address": "5727 SE Powell Blvd",
		"bldg_id": "1S2E07AD-19400-B1",
		"glb": "res://assets_v4/v16_hero_gas_chevron_powell.glb",
		"markers": "GasChevronPowell_Markers",
		"shell_cut": Rect2(1472.7, 1431.0, 12.2, 16.2),
		"shell_cuts": [Rect2(1472.7, 1431.0, 12.2, 16.2), Rect2(1464.8, 1418.2, 7.1, 5.1)],
		"old_obbs": [Vector2(1478.8, 1439.1), Vector2(1468.4, 1420.8)],
	},
	{
		"id": "gas_76_burnside",
		"name": "76 Gas & Rocket Store (20th & E Burnside)",
		"node_name": "Hero_Gas76Burnside",
		"address": "2020 E Burnside St",
		"bldg_id": "1N1E35DD-1500-B1",
		"glb": "res://assets_v4/v16_hero_gas_76_burnside.glb",
		"markers": "Gas76Burnside_Markers",
		"shell_cut": Rect2(-1794.0, -1334.8, 31.7, 11.2),
		"shell_cuts": [Rect2(-1794.0, -1334.8, 31.7, 11.2), Rect2(-1789.1, -1313.5, 17.8, 15.2)],
		"old_obbs": [Vector2(-1778.1, -1329.2), Vector2(-1780.2, -1305.9)],
	},
	{
		"id": "gas_glisan_pair",
		"name": "NE Glisan Gas Stations (Shell 5820 & 76 KC's 6007)",
		"node_name": "Hero_GasGlisanPair",
		"address": "5820 & 6007 NE Glisan St",
		"bldg_id": "1N2E31DA-9900-B1",
		"glb": "res://assets_v4/v16_hero_gas_glisan_pair.glb",
		"markers": "GasGlisanPair_Markers",
		"shell_cut": Rect2(1437.6, -1750.2, 9.8, 16.3),
		"shell_cuts": [
			Rect2(1437.6, -1750.2, 9.8, 16.3),
			Rect2(1425.0, -1730.4, 22.1, 13.8),
			Rect2(1592.5, -1792.5, 15.2, 17.6),
			Rect2(1591.5, -1803.9, 18.9, 11.6),
		],
		"old_obbs": [
			Vector2(1442.5, -1742.1), Vector2(1436.0, -1723.4),
			Vector2(1600.1, -1783.7), Vector2(1601.0, -1798.1),
		],
	},
	{
		"id": "east_burnside_tabor",
		"name": "Tabor Tavern & QFC Burnside Market (53rd-56th)",
		"node_name": "Hero_EastBurnsideTabor",
		"address": "5325-5544 E Burnside St",
		"bldg_id": "1N2E31DB-16100-B1",
		"glb": "res://assets_v4/v16_hero_east_burnside_tabor.glb",
		"markers": "EastBurnsideTabor_Markers",
		"shell_cut": Rect2(1221.6, -1351.2, 51.6, 65.5),
		"shell_cuts": [Rect2(1084.6, -1386.0, 19.6, 15.0), Rect2(1221.6, -1351.2, 51.6, 65.5)],
		"old_obbs": [Vector2(1094.2, -1378.5)],
	},
	{
		"id": "burnside_22nd_25th",
		"name": "East Burnside Restaurant Row (Heart, Screen Door, Matador, Tusk)",
		"node_name": "Hero_Burnside2225",
		"address": "2211-2448 E Burnside St",
		"bldg_id": "1N1E36CC-20900-B1",
		"glb": "res://assets_v4/v16_hero_burnside_22nd_25th.glb",
		"markers": "Burnside2225_Markers",
		"shell_cut": Rect2(-1518.9, -1396.6, 13.3, 24.6),
		"shell_cuts": [
			Rect2(-1643.8, -1399.7, 53.2, 27.8),
			Rect2(-1518.9, -1396.6, 13.3, 24.6),
			Rect2(-1485.6, -1347.9, 45.3, 28.15),
			Rect2(-1425.95, -1347.9, 31.5, 27.91),
			Rect2(-1431.5, -1347.3, 5.65, 9.8),
		],
		"old_obbs": [
			Vector2(-1617.2, -1385.8), Vector2(-1512.2, -1384.3), Vector2(-1462.9, -1333.6),
			Vector2(-1410.4, -1333.7), Vector2(-1428.4, -1342.4),
		],
	},
	{
		"id": "se28th_kens_laurelhurst_mkt",
		"name": "Ken's Artisan Pizza, Cheese & Crack / Sunrose & Laurelhurst Market",
		"node_name": "Hero_SE28thLaurelhurst",
		"address": "304 SE 28th Ave / 3155 E Burnside St",
		"bldg_id": "1N1E36CC-4100-B1",
		"glb": "res://assets_v4/v16_hero_28th_kens_laurelhurst_mkt.glb",
		"markers": "SE28thLaurelhurst_Markers",
		"shell_cut": Rect2(-1162.3, -1111.4, 31.7, 16.2),
		"shell_cuts": [
			Rect2(-1162.3, -1111.4, 31.7, 16.2),
			Rect2(-1160.8, -1350.2, 24.15, 62.6),
			Rect2(-771.3, -1402.75, 19.9, 15.05),
		],
		"old_obbs": [Vector2(-1146.4, -1103.3), Vector2(-1148.4, -1318.9), Vector2(-761.4, -1395.2)],
	},
	{
		"id": "mt_tabor_architecture",
		"name": "Mt. Tabor Park Historic Architecture (1911 Gatehouses, Visitor Center & Amphitheater)",
		"node_name": "Hero_MtTaborArch",
		"address": "SE 60th Ave & Salmon St (Mt. Tabor Park)",
		"bldg_id": "1S2E05-100-B18",
		"glb": "res://assets_v4/v16_hero_mt_tabor_architecture.glb",
		"markers": "MtTaborArch_Markers",
		"shell_cut": Rect2(1934.6, -120.3, 13.3, 17.3),
		"shell_cuts": [
			Rect2(1934.6, -120.3, 13.3, 17.3),
			Rect2(1639.8, -80.5, 12.0, 12.2),
			Rect2(1811.9, -84.5, 16.6, 15.2),
			Rect2(2036.2, -593.6, 13.2, 14.0),
			Rect2(2070.3, -576.1, 12.4, 9.5),
			Rect2(1633.0, -81.6, 11.1, 15.2),
			Rect2(1831.0, -81.6, 11.0, 15.2),
			Rect2(1914.5, -153.5, 14.5, 127.0),
		],
		"old_obbs": [
			Vector2(1941.2, -111.8), Vector2(1645.8, -74.4), Vector2(1820.2, -76.9),
			Vector2(2042.8, -586.5), Vector2(2076.5, -571.7),
		],
	},
	{
		"id": "laurelhurst_park_hero",
		"name": "Laurelhurst Park 1914 Pavilion, Stone Entrance Pillars & Overlook",
		"node_name": "Hero_LaurelhurstPark",
		"address": "SE Cesar E Chavez Blvd & Stark St",
		"bldg_id": "1N1E36D-100-B1",
		"glb": "res://assets_v4/v16_hero_laurelhurst_park_hero.glb",
		"markers": "LaurelhurstPark_Markers",
		"shell_cut": Rect2(-301.2, -1284.8, 19.2, 9.2),
		"shell_cuts": [Rect2(-301.2, -1284.8, 19.2, 9.2)],
		"old_obbs": [Vector2(-291.6, -1279.9)],
	},
	{
		"id": "lone_fir_cemetery",
		"name": "Historic Lone Fir Pioneer Cemetery (1855 Gates, Macleay Mausoleum & Soldiers Monument)",
		"node_name": "Hero_LoneFirCemetery",
		"address": "2115 SE Morrison St (SE 20th-26th)",
		"bldg_id": "1S1E02-101-B1",
		"glb": "res://assets_v4/v16_hero_lone_fir_cemetery.glb",
		"markers": "LoneFirCemetery_Markers",
		"shell_cut": Rect2(-1594.2, -787.8, 8.7, 7.0),
		"shell_cuts": [Rect2(-1594.2, -787.8, 8.7, 7.0)],
		"old_obbs": [Vector2(-1589.8, -784.3)],
	},
	{
		"id": "plaid_pantries",
		"name": "Portland Plaid Pantry Corner Markets Kit (4 FMA 09 Stores)",
		"node_name": "Hero_PlaidPantries",
		"address": "5007 Division / 3330 Powell / 2429 26th / 2730 Glisan",
		"bldg_id": "1S2E06CD-21200-B1",
		"glb": "res://assets_v4/v16_hero_plaid_pantries.glb",
		"markers": "PlaidPantries_Markers",
		"shell_cut": Rect2(880.8, 552.2, 19.4, 15.2),
		"shell_cuts": [
			Rect2(880.8, 552.2, 19.4, 15.2),
			Rect2(-669.2, 1565.3, 20.1, 16.2),
			Rect2(-1378.5, 607.7, 13.9, 31.8),
			Rect2(-1199.8, -1731.7, 17.7, 14.0),
		],
		"old_obbs": [
			Vector2(890.5, 559.8), Vector2(-658.9, 1573.0),
			Vector2(-1371.6, 623.6), Vector2(-1190.9, -1724.8),
		],
	},
	{
		"id": "providence_hospital",
		"name": "Providence Portland Medical Center (ED Ambulance Bay & Helipad)",
		"node_name": "Hero_ProvidenceHospital",
		"address": "4805 NE Glisan St",
		"bldg_id": "1N2E31BD-3500-B1",
		"glb": "res://assets_v4/v16_hero_providence_hospital.glb",
		"markers": "ProvidenceHospital_Markers",
		"shell_cut": Rect2(592.30, -2004.90, 153.20, 198.80),
		"shell_cuts": [
			Rect2(592.30, -2004.90, 153.20, 198.80),
			Rect2(651.00, -2012.90, 13.10, 8.00),
			Rect2(651.40, -2014.40, 14.20, 0.36),
			Rect2(745.50, -1971.60, 80.10, 130.00),
			Rect2(825.60, -1914.80, 101.10, 73.20),
			Rect2(777.80, -1841.60, 130.30, 55.00),
		],
		"old_obbs": [Vector2(759.9, -1909.8), Vector2(842.9, -1813.1)],
	},
]

var heroes: Dictionary = {}            # landmark_id -> Node3D
var stats: Dictionary = {}

var _setup_done := false
var _wd: WorldData
var _wx: WeatherLightingController
var _active_shell_cuts: Array[Rect2] = []
var _active_old_obbs: Array[Vector2] = []
var _hero_aabbs: Dictionary = {}       # landmark_id -> AABB
var _sign_mats: Array[Dictionary] = [] # [{mat: StandardMaterial3D, base: float}]
var _window_mats: Array[Dictionary] = []
var _seen_mat_ids: Dictionary = {}     # instance_id -> true
var _processed_nodes: Dictionary = {}  # instance_id -> true
var _watched_parent: Node = null
var _listening_tree := false
var _night := -1.0
var _tick := 0.0
# Marker volumes of the hero being mounted, read by _build_auto_walk_colliders()
var _cur_marker_root: Node = null
var _cur_floor_pose: Array[Transform3D] = []   # FLOOR_ / RAMP_ / STAIR_ / STEP_ boxes and SILL_ entry ramps
var _cur_floor_half: PackedVector3Array = PackedVector3Array()
var _cur_wall_pose: Array[Transform3D] = []    # BOX_ / OBOX_
var _cur_wall_half: PackedVector3Array = PackedVector3Array()
var _audit_samples: Dictionary = {}    # landmark_id -> PackedVector3Array, elevated tread centroids (visual top)
var _audit_support: Dictionary = {}    # landmark_id -> PackedVector3Array, visual walkable triangles along the AUDIT_SITES sweeps


func setup(wd: WorldData, wx: WeatherLightingController) -> void:
	if _setup_done or wd == null:
		return
	_setup_done = true
	var t0 := Time.get_ticks_msec()
	_wd = wd
	_wx = wx
	name = "PortlandV16HeroLandmarks"

	stats = {
		"total_specs": HERO_SPECS.size(),
		"loaded_count": 0,
		"skipped_count": 0,
		"loaded_landmarks": [] as Array[String],
		"skipped_landmarks": [] as Array[String],
		"triangles": 0,
		"surfaces": 0,
		"wall_shapes": 0,
		"floor_shapes": 0,
		"prop_shapes": 0,
		"auto_walk_tris": 0,
		"auto_walk_risers": 0,
		"auto_walk_bodies": 0,
		"auto_walk_ms": 0.0,
		"sign_materials": 0,
		"window_materials": 0,
		"shell_triangles_removed": 0,
		"panel_pieces_hidden": 0,
		"panel_triangles_removed": 0,
		"wall_pieces_hidden": 0,
		"old_colliders_removed": 0,
		"per_landmark": {},
		"setup_ms": 0,
	}

	for spec: Dictionary in HERO_SPECS:
		_mount_landmark(spec)

	if not _active_shell_cuts.is_empty():
		_clear_old_world()
		_connect_late_listeners()

	_apply_night(true)
	stats["sign_materials"] = _sign_mats.size()
	stats["window_materials"] = _window_mats.size()
	stats["setup_ms"] = Time.get_ticks_msec() - t0

	print("  PortlandV16HeroLandmarks: %d/%d heroes mounted (%d tris, %d wall/%d floor/%d prop colliders, %d auto-walk stair/floor tris incl. %d risers in %d bodies, %.0f ms) | %d shell tris, %d panel pieces (%d tris), %d wall pieces, %d old colliders cleared, %d ms" % [
		stats["loaded_count"],
		stats["total_specs"],
		stats["triangles"],
		stats["wall_shapes"],
		stats["floor_shapes"],
		stats["prop_shapes"],
		stats["auto_walk_tris"],
		stats["auto_walk_risers"],
		stats["auto_walk_bodies"],
		stats["auto_walk_ms"],
		stats["shell_triangles_removed"],
		stats["panel_pieces_hidden"],
		stats["panel_triangles_removed"],
		stats["wall_pieces_hidden"],
		stats["old_colliders_removed"],
		stats["setup_ms"],
	])


func get_landmark_stats() -> Dictionary:
	return stats.duplicate(true)


## Returns world-space bounds, cut rects, centers, and load state keyed by landmark id.
func get_hero_bounds() -> Dictionary:
	var out: Dictionary = {}
	for spec: Dictionary in HERO_SPECS:
		var id: String = spec["id"]
		var cut: Rect2 = spec["shell_cut"]
		var cx := cut.position.x + cut.size.x * 0.5
		var cz := cut.position.y + cut.size.y * 0.5
		var gy := _wd.sample_height(cx, cz) if _wd != null else 49.5
		var loaded := heroes.has(id)
		var box: AABB = _hero_aabbs[id] if _hero_aabbs.has(id) else AABB(
			Vector3(cut.position.x, gy - 1.0, cut.position.y),
			Vector3(cut.size.x, 12.0, cut.size.y)
		)
		var obbs_copy: Array[Vector2] = []
		for o: Vector2 in spec["old_obbs"]:
			obbs_copy.append(o)
		out[id] = {
			"id": id,
			"name": spec["name"],
			"address": spec["address"],
			"bldg_id": spec["bldg_id"],
			"glb": spec["glb"],
			"loaded": loaded,
			"shell_cut": cut,
			"old_obbs": obbs_copy,
			"center": Vector3(cx, gy, cz),
			"aabb": box,
		}
	return out


func _process(delta: float) -> void:
	if _sign_mats.is_empty() and _window_mats.is_empty():
		return
	_tick += delta
	if _tick >= 0.5:
		_tick = 0.0
		_apply_night(false)


func _exit_tree() -> void:
	_disconnect_late_listeners()
	heroes.clear()
	_active_shell_cuts.clear()
	_active_old_obbs.clear()
	_hero_aabbs.clear()
	_audit_samples.clear()
	_audit_support.clear()
	_cur_marker_root = null
	_sign_mats.clear()
	_window_mats.clear()
	_seen_mat_ids.clear()
	_processed_nodes.clear()
	_wd = null
	_wx = null


# =============================================================================
# HERO MOUNTING, MATERIALS & COLLIDERS
# =============================================================================

func _mount_landmark(spec: Dictionary) -> void:
	var id: String = spec["id"]
	var glb_path: String = spec["glb"]
	var per: Dictionary = {
		"name": spec["name"],
		"glb": glb_path,
		"loaded": false,
		"triangles": 0,
		"surfaces": 0,
		"wall_shapes": 0,
		"floor_shapes": 0,
		"prop_shapes": 0,
		"auto_walk_tris": 0,
		"auto_walk_risers": 0,
		"markers_found": false,
	}
	if not ResourceLoader.exists(glb_path):
		stats["skipped_count"] += 1
		(stats["skipped_landmarks"] as Array[String]).append(id)
		stats["per_landmark"][id] = per
		return

	var scene := load(glb_path) as PackedScene
	if scene == null:
		push_warning("PortlandV16HeroLandmarks: failed to load %s, keeping existing shell" % glb_path)
		stats["skipped_count"] += 1
		(stats["skipped_landmarks"] as Array[String]).append(id)
		stats["per_landmark"][id] = per
		return

	var inst := scene.instantiate() as Node3D
	if inst == null:
		push_warning("PortlandV16HeroLandmarks: root of %s is not a Node3D" % glb_path)
		stats["skipped_count"] += 1
		(stats["skipped_landmarks"] as Array[String]).append(id)
		stats["per_landmark"][id] = per
		return

	inst.name = spec["node_name"]
	inst.position = Vector3.ZERO
	add_child(inst)

	heroes[id] = inst
	per["loaded"] = true
	stats["loaded_count"] += 1
	(stats["loaded_landmarks"] as Array[String]).append(id)
	if spec.has("shell_cuts"):
		for c: Rect2 in spec["shell_cuts"]:
			_active_shell_cuts.append(c)
	else:
		_active_shell_cuts.append(spec["shell_cut"] as Rect2)
	for obb_center: Vector2 in spec["old_obbs"]:
		_active_old_obbs.append(obb_center)

	_dress_hero(inst, id, per)
	_read_markers(inst, spec, per)
	_build_auto_walk_colliders(inst, spec, per)
	stats["per_landmark"][id] = per


func _dress_hero(hero_node: Node3D, id: String, per: Dictionary) -> void:
	var meshes: Array[Node] = hero_node.find_children("*", "MeshInstance3D", true, false)
	if hero_node is MeshInstance3D:
		meshes.append(hero_node)

	var has_aabb := false
	var combined_aabb := AABB()

	for n in meshes:
		var mi := n as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		mi.layers = 1
		mi.visibility_range_end = HERO_CULL_M
		mi.visibility_range_end_margin = HERO_CULL_MARGIN

		var mi_aabb := mi.global_transform * mi.mesh.get_aabb()
		if not has_aabb:
			combined_aabb = mi_aabb
			has_aabb = true
		else:
			combined_aabb = combined_aabb.merge(mi_aabb)

		for s in range(mi.mesh.get_surface_count()):
			var arr := mi.mesh.surface_get_arrays(s)
			var tri_count := 0
			if arr.size() > Mesh.ARRAY_INDEX and arr[Mesh.ARRAY_INDEX] is PackedInt32Array and not (arr[Mesh.ARRAY_INDEX] as PackedInt32Array).is_empty():
				tri_count = (arr[Mesh.ARRAY_INDEX] as PackedInt32Array).size() / 3
			elif arr.size() > Mesh.ARRAY_VERTEX and arr[Mesh.ARRAY_VERTEX] is PackedVector3Array:
				tri_count = (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size() / 3
			per["surfaces"] += 1
			per["triangles"] += tri_count
			stats["surfaces"] += 1
			stats["triangles"] += tri_count

			var has_vcol := (
				arr.size() > Mesh.ARRAY_COLOR
				and arr[Mesh.ARRAY_COLOR] is PackedColorArray
				and not (arr[Mesh.ARRAY_COLOR] as PackedColorArray).is_empty()
			)

			var mat := mi.get_surface_override_material(s) as StandardMaterial3D
			if mat == null:
				mat = mi.mesh.surface_get_material(s) as StandardMaterial3D
			if mat == null:
				continue

			if has_vcol:
				mat.vertex_color_use_as_albedo = true
				mat.vertex_color_is_srgb = false

			var mat_name_l := mat.resource_name.to_lower()
			if "glass" in mat_name_l:
				mat.cull_mode = BaseMaterial3D.CULL_DISABLED

			_register_night_material(mat, mat_name_l)

	if has_aabb:
		_hero_aabbs[id] = combined_aabb

	if _wx != null:
		_wx.register_wet_materials_in_tree(hero_node)


func _register_night_material(mat: StandardMaterial3D, mat_name_l: String) -> void:
	var mid := mat.get_instance_id()
	if _seen_mat_ids.has(mid):
		return

	var is_sign_name := (
		"emissive" in mat_name_l
		or "sign" in mat_name_l
		or "neon" in mat_name_l
		or "marquee" in mat_name_l
	)
	var is_window_name := (
		"window" in mat_name_l
		or "storefront" in mat_name_l
		or "interior" in mat_name_l
	)
	var has_emission := mat.emission_enabled or mat.emission_texture != null

	if not has_emission and not is_sign_name:
		return

	if mat.emission_texture != null and not mat.emission_enabled:
		mat.emission_enabled = true

	var base_energy := clampf(mat.emission_energy_multiplier, 0.5, 3.0) if mat.emission_energy_multiplier > 0.05 else 1.0
	_seen_mat_ids[mid] = true

	if is_window_name and not is_sign_name:
		_window_mats.append({"mat": mat, "base": base_energy})
	else:
		_sign_mats.append({"mat": mat, "base": base_energy})


func _read_markers(hero_node: Node3D, spec: Dictionary, per: Dictionary) -> void:
	_cur_marker_root = null
	_cur_floor_pose.clear()
	_cur_floor_half.clear()
	_cur_wall_pose.clear()
	_cur_wall_half.clear()
	var markers_name: String = spec["markers"]
	var root := hero_node.find_child(markers_name, true, false) as Node3D
	if root == null:
		for candidate in hero_node.find_children("*_Markers", "Node3D", true, false):
			root = candidate as Node3D
			break
	if root == null:
		push_warning("PortlandV16HeroLandmarks: %s missing in %s, no hero colliders spawned" % [markers_name, spec["glb"]])
		return

	per["markers_found"] = true
	_cur_marker_root = root
	var prefix: String = spec["node_name"]
	var walls := _make_body(prefix + "_Walls", LAYER_WALL)
	var floors := _make_body(prefix + "_Floors", LAYER_FLOOR)
	var ramps := _make_body(prefix + "_Ramps", LAYER_FLOOR)      # Layer 1 only: wall detection must never see a stair ramp as a wall
	var props := _make_body(prefix + "_Props", LAYER_PROP)

	for child in root.get_children():
		var m := child as Node3D
		if m == null:
			continue
		var xf := m.global_transform
		var size := xf.basis.get_scale().abs()
		var pose := xf.orthonormalized()
		var kind := String(m.name).get_slice("_", 0).to_upper()

		match kind:
			"BOX", "OBOX":
				if _add_box_shape(walls, pose, size):
					per["wall_shapes"] += 1
					stats["wall_shapes"] += 1
					_cur_wall_pose.append(pose)
					_cur_wall_half.append(size * 0.5)
			"FLOOR", "STAIR", "STAIRS", "STEP", "STEPS":
				if _add_box_shape(floors, pose, size):
					per["floor_shapes"] += 1
					stats["floor_shapes"] += 1
					_record_floor_obb(pose, size)
			"RAMP":
				if _add_box_shape(ramps, pose, size):
					per["floor_shapes"] += 1
					stats["floor_shapes"] += 1
					_record_floor_obb(pose, size)
			"SILL":
				var entry := _entry_ramp_box(pose, size.x)
				if not entry.is_empty():
					var e_pose: Transform3D = entry[0]
					var e_size: Vector3 = entry[1]
					if _add_box_shape(floors, e_pose, e_size):
						per["floor_shapes"] += 1
						stats["floor_shapes"] += 1
						_record_floor_obb(e_pose, e_size)
			"BOLLARD":
				var b_rad := 0.10 if (absf(size.x - 1.0) < 0.02 and absf(size.z - 1.0) < 0.02) else clampf(maxf(size.x, size.z) * 0.5, 0.06, 0.35)
				var b_h := 1.05 if absf(size.y - 1.0) < 0.02 else clampf(size.y, 0.30, 2.20)
				_add_cylinder_shape(props, pose.origin, b_rad, b_h)
				per["prop_shapes"] += 1
				stats["prop_shapes"] += 1
			"POLE":
				var p_rad := 0.18 if (absf(size.x - 1.0) < 0.02 and absf(size.z - 1.0) < 0.02) else clampf(maxf(size.x, size.z) * 0.5, 0.10, 0.65)
				var p_h := clampf(size.y, 1.0, 18.0) if size.y > 0.25 else 4.5
				_add_cylinder_shape(props, pose.origin, p_rad, p_h)
				per["prop_shapes"] += 1
				stats["prop_shapes"] += 1
			"PROP", "CORRAL":
				if _add_box_shape(props, pose, size):
					per["prop_shapes"] += 1
					stats["prop_shapes"] += 1

	for body: StaticBody3D in [walls, floors, ramps, props]:
		if body.get_child_count() > 0:
			add_child(body)
		else:
			body.free()

	root.queue_free()


func _make_body(label: String, layer: int) -> StaticBody3D:
	var b := StaticBody3D.new()
	b.name = label
	b.collision_layer = layer
	b.collision_mask = 0
	return b


func _add_box_shape(body: StaticBody3D, pose: Transform3D, size: Vector3) -> bool:
	if size.x < 0.005 or size.y < 0.005 or size.z < 0.005:
		return false
	var shape := BoxShape3D.new()
	shape.size = size
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.transform = pose
	body.add_child(cs)
	return true


func _add_cylinder_shape(body: StaticBody3D, foot: Vector3, radius: float, height: float) -> void:
	var shape := CylinderShape3D.new()
	shape.radius = radius
	shape.height = height
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.position = foot + Vector3(0.0, height * 0.5, 0.0)
	body.add_child(cs)


func _record_floor_obb(pose: Transform3D, size: Vector3) -> void:
	if size.x < 0.005 or size.y < 0.005 or size.z < 0.005:
		return
	_cur_floor_pose.append(pose)
	_cur_floor_half.append(size * 0.5)


## Pose and size of the sloped box that carries a SILL_ marker down to the sidewalk, or [] when no ramp is needed.
func _entry_ramp_box(sill: Transform3D, width: float) -> Array:
	if _wd == null or width < 0.05:
		return []
	var foot := sill * Vector3(0.0, 0.0, ENTRY_RAMP_M)
	var rise := sill.origin.y - _wd.sample_height(foot.x, foot.z)
	if rise < 0.02:
		return []
	var slope := atan2(rise, ENTRY_RAMP_M)
	var tilt := Basis(Vector3.RIGHT, slope)
	var mid := Vector3(0.0, -rise * 0.5, ENTRY_RAMP_M * 0.5) - tilt.y * 0.12
	return [sill * Transform3D(tilt, mid), Vector3(width, 0.24, Vector2(rise, ENTRY_RAMP_M).length() + 0.06)]


# =============================================================================
# AUTOMATIC WALKABLE-SURFACE COLLIDERS (stairs, stoops, landings, decks, plazas the markers missed)
# =============================================================================

## Packs every visible walkable surface of the hero that no marker covers into one Layer 1 ConcavePolygonShape3D:
##   (a) up-facing treads, ramps, landings, porches, decks, platforms and raised plazas in the gy-0.20 .. gy+2.60 band, and
##   (b) the vertical risers / skirts between such a tread and the lower surface in front of it (<= 0.45 m exposed), so a
##       walking capsule meets the riser and _try_step_up() lifts it instead of sliding into hollow stair geometry.
## Skips non-walkable meshes and materials (glass, canopies, roofs, foliage, signs, interiors ...), triangles hidden inside a
## BOX_ wall volume and triangles an explicit FLOOR_ / RAMP_ / STAIR_ / STEP_ / SILL_ box already owns.
func _build_auto_walk_colliders(hero_node: Node3D, spec: Dictionary, per: Dictionary) -> void:
	var id: String = spec["id"]
	per["auto_walk_tris"] = 0
	per["auto_walk_risers"] = 0
	if not _hero_aabbs.has(id):
		_clear_marker_volumes()
		return
	var t0 := Time.get_ticks_usec()
	var box: AABB = _hero_aabbs[id]
	var base_y := box.position.y

	# Height band of the ground under the hero, so whole meshes far above the walkable band cost nothing
	var band_lo := INF
	var band_hi := -INF
	for ix in 5:
		for iz in 5:
			var g := _ground_y(box.position.x + box.size.x * 0.25 * float(ix), box.position.z + box.size.z * 0.25 * float(iz), base_y)
			band_lo = minf(band_lo, g)
			band_hi = maxf(band_hi, g)
	var slack := 3.0 + 0.04 * maxf(box.size.x, box.size.z)      # DEM relief between the samples
	band_lo -= AUTO_WALK_BELOW_M + slack
	band_hi += AUTO_WALK_ABOVE_M + slack

	var floor_inv: Array[Transform3D] = []
	var floor_grid: Dictionary = {}
	for i in _cur_floor_pose.size():
		floor_inv.append(_cur_floor_pose[i].affine_inverse())
		_grid_add(floor_grid, _obb_rect(_cur_floor_pose[i], _cur_floor_half[i]), i, AUTO_WALK_OBB_CELL)
	var wall_inv: Array[Transform3D] = []
	var wall_grid: Dictionary = {}
	for i in _cur_wall_pose.size():
		wall_inv.append(_cur_wall_pose[i].affine_inverse())
		_grid_add(wall_grid, _obb_rect(_cur_wall_pose[i], _cur_wall_half[i]), i, AUTO_WALK_OBB_CELL)

	var sweep_rects: Array[Rect2] = []
	for site: Dictionary in AUDIT_SITES:
		if String(site["id"]) != id:
			continue
		for sw: Array in site.get("sweeps", []):
			var sa: Vector2 = sw[0]
			var sb: Vector2 = sw[1]
			sweep_rects.append(Rect2(sa, Vector2.ZERO).expand(sb).grow(0.6))

	var faces := PackedVector3Array()
	var riser_tris := PackedVector3Array()
	var riser_nrm := PackedVector3Array()
	var sup := PackedVector3Array()          # Every elevated up-facing triangle, any size: what a riser may lead up to
	var sup_grid: Dictionary = {}
	var audit_sup := PackedVector3Array()
	var audit_cands := PackedVector3Array()
	var marker_root: Node = _cur_marker_root if is_instance_valid(_cur_marker_root) else null

	for n in hero_node.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi == null or mi.mesh == null or not mi.is_visible_in_tree():
			continue
		if marker_root != null and marker_root.is_ancestor_of(mi):
			continue
		if _auto_walk_skip_node(mi, hero_node):
			continue
		var xf := mi.global_transform
		var mbox := xf * mi.mesh.get_aabb()
		if mbox.position.y > band_hi or mbox.end.y < band_lo:
			continue
		var nxf := Transform3D(xf.basis.inverse().transposed(), Vector3.ZERO)
		var amesh := mi.mesh as ArrayMesh
		for s in mi.mesh.get_surface_count():
			if amesh != null and amesh.surface_get_primitive_type(s) != Mesh.PRIMITIVE_TRIANGLES:
				continue
			var mat := mi.get_active_material(s)
			if mat != null:
				if _auto_walk_skip_name(mat.resource_name):
					continue
				var bm := mat as BaseMaterial3D
				if bm != null and (bm.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA or bm.transparency == BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS):
					continue                                      # Blended glass and chain link
			var arr := mi.mesh.surface_get_arrays(s)
			if arr.size() < Mesh.ARRAY_MAX or not (arr[Mesh.ARRAY_VERTEX] is PackedVector3Array):
				continue
			var wv: PackedVector3Array = xf * (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array)
			var wn := PackedVector3Array()
			if arr[Mesh.ARRAY_NORMAL] is PackedVector3Array and (arr[Mesh.ARRAY_NORMAL] as PackedVector3Array).size() == wv.size():
				wn = nxf * (arr[Mesh.ARRAY_NORMAL] as PackedVector3Array)
			var idx := PackedInt32Array()
			if arr[Mesh.ARRAY_INDEX] is PackedInt32Array:
				idx = arr[Mesh.ARRAY_INDEX]
			var indexed := not idx.is_empty()
			var has_n := not wn.is_empty()
			var tri_n: int = (idx.size() if indexed else wv.size()) / 3
			for t in tri_n:
				var i0 := t * 3
				var i1 := i0 + 1
				var i2 := i0 + 2
				if indexed:
					i0 = idx[i0]
					i1 = idx[i1]
					i2 = idx[i2]
				var a := wv[i0]
				var b := wv[i1]
				var c := wv[i2]
				var mid := (a + b + c) / 3.0
				if mid.y < band_lo or mid.y > band_hi:
					continue
				var cr := (c - a).cross(b - a)                    # Godot's front face is clockwise
				var dbl := cr.length()
				if dbl < 0.0002:
					continue
				var nrm := cr / dbl
				var flip := has_n and (wn[i0] + wn[i1] + wn[i2]).dot(nrm) < 0.0
				if flip:
					nrm = -nrm                                    # The shading normals know which side is seen
				var area := dbl * 0.5
				var up := nrm.y >= AUTO_WALK_TREAD_NY
				if not up and (absf(nrm.y) >= AUTO_WALK_TREAD_NY or area < AUTO_WALK_MIN_AREA):
					continue                                      # Ceilings, soffits, slivers
				var gy := _ground_y(mid.x, mid.z, base_y)
				if mid.y < gy - AUTO_WALK_BELOW_M or mid.y > gy + AUTO_WALK_ABOVE_M:
					continue
				if _in_obbs(mid, wall_grid, wall_inv, _cur_wall_half, -AUTO_WALK_WALL_INSET_M, -AUTO_WALK_WALL_INSET_M, -AUTO_WALK_WALL_INSET_M):
					continue                                      # Hidden inside a solid wall volume
				if flip:                                          # Wound so the physics front face is the visible one
					var sw_v := b
					b = c
					c = sw_v
				if up:
					var rel := mid.y - gy
					if rel >= 0.04:
						_grid_add(sup_grid, _tri_rect(a, b, c), sup.size() / 3, AUTO_WALK_SUPPORT_CELL)
						sup.append(a)
						sup.append(b)
						sup.append(c)
					if area < AUTO_WALK_MIN_AREA:
						continue
					if not sweep_rects.is_empty() and _rect_hits_any(_tri_rect(a, b, c), sweep_rects):
						audit_sup.append(a)
						audit_sup.append(b)
						audit_sup.append(c)
					if rel >= 0.06 and rel <= 1.60 and nrm.y >= 0.90 and area >= 0.05:
						audit_cands.append(mid)
					if _in_obbs(mid, floor_grid, floor_inv, _cur_floor_half, 0.02, AUTO_WALK_COVER_BELOW_M, AUTO_WALK_COVER_ABOVE_M):
						continue                                  # An explicit marker box already carries it
					faces.append(a)
					faces.append(b)
					faces.append(c)
				else:
					var top := maxf(a.y, maxf(b.y, c.y))
					if top > gy + AUTO_WALK_RISER_TOP_M or top < gy + AUTO_WALK_RISER_MIN_TOP_M:
						continue
					if _in_obbs(mid, floor_grid, floor_inv, _cur_floor_half, 0.02, AUTO_WALK_COVER_BELOW_M, AUTO_WALK_COVER_ABOVE_M):
						continue
					riser_tris.append(a)
					riser_tris.append(b)
					riser_tris.append(c)
					riser_nrm.append(nrm)

	# Keep only real risers: a tread at their top on one side, a lower tread or the ground within 0.45 m on the other
	var risers_kept := 0
	for r in riser_nrm.size():
		var ra := riser_tris[r * 3]
		var rb := riser_tris[r * 3 + 1]
		var rc := riser_tris[r * 3 + 2]
		var top := maxf(ra.y, maxf(rb.y, rc.y))
		var rmid := (ra + rb + rc) / 3.0
		var tp := Vector3(rmid.x, top, rmid.z)                    # On the top edge, inside the triangle's span
		var out := Vector3(riser_nrm[r].x, 0.0, riser_nrm[r].z).normalized()
		if _riser_links(tp, out, top, sup, sup_grid, base_y) or _riser_links(tp, -out, top, sup, sup_grid, base_y):
			faces.append(ra)
			faces.append(rb)
			faces.append(rc)
			risers_kept += 1

	var n_tris: int = faces.size() / 3
	if n_tris > 0:
		var shape := ConcavePolygonShape3D.new()
		shape.backface_collision = true                          # Hollow stair shells stay solid from either side
		shape.set_faces(faces)
		var body := _make_body(String(spec["node_name"]) + "_AutoWalkFloors", LAYER_FLOOR)
		var cs := CollisionShape3D.new()
		cs.shape = shape
		if is_inside_tree():
			cs.transform = global_transform.affine_inverse()      # Faces are in world space
		body.add_child(cs)
		add_child(body)
		stats["auto_walk_bodies"] += 1
	per["auto_walk_tris"] = n_tris
	per["auto_walk_risers"] = risers_kept
	stats["auto_walk_tris"] += n_tris
	stats["auto_walk_risers"] += risers_kept
	_audit_samples[id] = _pick_evenly(audit_cands, AUDIT_SAMPLES_PER_HERO)
	if not audit_sup.is_empty():
		_audit_support[id] = audit_sup
	stats["auto_walk_ms"] += float(Time.get_ticks_usec() - t0) / 1000.0
	_clear_marker_volumes()


func _clear_marker_volumes() -> void:
	_cur_marker_root = null
	_cur_floor_pose.clear()
	_cur_floor_half.clear()
	_cur_wall_pose.clear()
	_cur_wall_half.clear()


func _ground_y(x: float, z: float, fallback: float) -> float:
	return _wd.sample_height(x, z) if _wd != null else fallback


## A riser counts when, at its top edge, the tread it leads up to lies on the `back` side and the surface it rises from
## (a lower tread, or the ground) lies on the other side, no more than AUTO_WALK_RISER_MAX_M below.
func _riser_links(tp: Vector3, back: Vector3, top: float, sup: PackedVector3Array, grid: Dictionary, base_y: float) -> bool:
	var upper := false
	for d: float in [0.06, 0.15]:
		if _support_between(tp + back * d, top - AUTO_WALK_LINK_M, top + AUTO_WALK_LINK_M, sup, grid):
			upper = true
			break
	if not upper:
		return false
	for d: float in [0.06, 0.15]:
		var q := tp - back * d
		var g := _ground_y(q.x, q.z, base_y)
		if g >= top - AUTO_WALK_RISER_MAX_M and g <= top - 0.03:
			return true
		if _support_between(q, top - AUTO_WALK_RISER_MAX_M, top - 0.03, sup, grid):
			return true
	return false


static func _support_between(q: Vector3, lo: float, hi: float, sup: PackedVector3Array, grid: Dictionary) -> bool:
	var key := Vector2i(floori(q.x / AUTO_WALK_SUPPORT_CELL), floori(q.z / AUTO_WALK_SUPPORT_CELL))
	if not grid.has(key):
		return false
	for si: int in grid[key]:
		var y := _tri_y_at(sup[si * 3], sup[si * 3 + 1], sup[si * 3 + 2], q.x, q.z)
		if not is_nan(y) and y >= lo and y <= hi:
			return true
	return false


## Height of triangle abc above (px, pz), or NAN when the point lies outside it in plan.
static func _tri_y_at(a: Vector3, b: Vector3, c: Vector3, px: float, pz: float) -> float:
	var v0x := b.x - a.x
	var v0z := b.z - a.z
	var v1x := c.x - a.x
	var v1z := c.z - a.z
	var den := v0x * v1z - v1x * v0z
	if absf(den) < 1e-9:
		return NAN
	var v2x := px - a.x
	var v2z := pz - a.z
	var u := (v2x * v1z - v1x * v2z) / den
	var v := (v0x * v2z - v2x * v0z) / den
	if u < -1e-4 or v < -1e-4 or u + v > 1.0001:
		return NAN
	return a.y + u * (b.y - a.y) + v * (c.y - a.y)


## Inside any of the grid's boxes? pad widens the footprint; below / above widen the box under its bottom / over its top.
## Negative values shrink it ("strictly inside").
static func _in_obbs(p: Vector3, grid: Dictionary, inv: Array[Transform3D], half: PackedVector3Array, pad: float, below: float, above: float) -> bool:
	var key := Vector2i(floori(p.x / AUTO_WALK_OBB_CELL), floori(p.z / AUTO_WALK_OBB_CELL))
	if not grid.has(key):
		return false
	for i: int in grid[key]:
		var l := inv[i] * p
		var h := half[i]
		if absf(l.x) <= h.x + pad and absf(l.z) <= h.z + pad and l.y >= -h.y - below and l.y <= h.y + above:
			return true
	return false


static func _grid_add(grid: Dictionary, r: Rect2, idx: int, cell: float) -> void:
	var x0 := floori(r.position.x / cell)
	var x1 := floori(r.end.x / cell)
	var z0 := floori(r.position.y / cell)
	var z1 := floori(r.end.y / cell)
	if (x1 - x0 + 1) * (z1 - z0 + 1) > 20000:
		return                                                    # Pathologically large: not worth the memory
	for gx in range(x0, x1 + 1):
		for gz in range(z0, z1 + 1):
			var key := Vector2i(gx, gz)
			if grid.has(key):
				(grid[key] as Array).append(idx)
			else:
				grid[key] = [idx]


static func _obb_rect(pose: Transform3D, half: Vector3) -> Rect2:
	var w := pose * AABB(-half, half * 2.0)
	return Rect2(w.position.x, w.position.z, w.size.x, w.size.z).grow(0.05)


static func _tri_rect(a: Vector3, b: Vector3, c: Vector3) -> Rect2:
	var x0 := minf(a.x, minf(b.x, c.x))
	var z0 := minf(a.z, minf(b.z, c.z))
	return Rect2(x0, z0, maxf(a.x, maxf(b.x, c.x)) - x0, maxf(a.z, maxf(b.z, c.z)) - z0)


static func _rect_hits_any(r: Rect2, rects: Array[Rect2]) -> bool:
	for o: Rect2 in rects:
		if r.intersects(o, true):
			return true
	return false


static func _pick_evenly(src: PackedVector3Array, k: int) -> PackedVector3Array:
	if src.size() <= k:
		return src
	var out := PackedVector3Array()
	for i in k:
		out.append(src[int(float(i) * float(src.size()) / float(k))])
	return out


## Non-walkable by name (the mesh or any parent up to the hero root).
func _auto_walk_skip_node(mi: Node, hero_node: Node) -> bool:
	var n: Node = mi
	while n != null and n != hero_node:
		if _auto_walk_skip_name(String(n.name)):
			return true
		n = n.get_parent()
	return false


static func _auto_walk_skip_name(s: String) -> bool:
	if s.is_empty():
		return false
	var l := s.to_lower().replace("street", "").replace("flagstone", "").replace("design", "")
	var hit := false
	for w: String in AUTO_WALK_SKIP_WORDS:
		if l.contains(w):
			hit = true
			break
	if not hit:
		return false
	for w: String in AUTO_WALK_KEEP_WORDS:
		if l.contains(w):
			return false
	return true


# =============================================================================
# STAIR PHYSICS AUDIT
# =============================================================================

## Deterministic stair / entrance physics audit. Call it from _physics_process (at least one physics frame after setup(),
## so the new bodies are in the space) with get_world_3d().direct_space_state. For every AUDIT_SITES hero it
##   - walks each sidewalk -> door-threshold sweep every AUDIT_STEP_M: a downward Layer 1 ray must land within AUDIT_TOL_M
##     of the visual walkable top, and a player-sized capsule dropped from AUDIT_DROP_M above must stop on it (never fall
##     through, never sink more than AUDIT_TOL_M below it);
##   - casts that capsule horizontally from the sidewalk toward the door just above the sidewalk: where the sweep climbs,
##     it must meet a riser instead of sliding into the stair (the Hawthorne Theatre 39th Ave bug);
##   - repeats the ray + capsule drop on up to AUDIT_SAMPLES_PER_HERO elevated tread centroids recorded at build time.
## Returns {ok, samples, ray_hits, pass_through, out_of_tolerance, capsule_pass_through, capsule_sunk,
##          capsule_start_overlap, riser_checks, riser_pass_through, skipped_no_visual, max_abs_err, tolerance_m,
##          sites: {label: {...}}, failures: [{site, kind, at, err}]}.
func run_stair_physics_audit(space_state: PhysicsDirectSpaceState3D) -> Dictionary:
	var report := {
		"ok": false,
		"samples": 0,
		"ray_hits": 0,
		"pass_through": 0,
		"out_of_tolerance": 0,
		"capsule_pass_through": 0,
		"capsule_sunk": 0,
		"capsule_start_overlap": 0,
		"riser_checks": 0,
		"riser_pass_through": 0,
		"skipped_no_visual": 0,
		"max_abs_err": 0.0,
		"tolerance_m": AUDIT_TOL_M,
		"sites": {},
		"failures": [],
	}
	if space_state == null:
		report["error"] = "no PhysicsDirectSpaceState3D"
		return report
	var ray := PhysicsRayQueryParameters3D.new()
	ray.collision_mask = LAYER_FLOOR
	ray.hit_back_faces = true
	ray.hit_from_inside = false
	var cap := CapsuleShape3D.new()
	cap.radius = AUDIT_CAPSULE_R
	cap.height = AUDIT_CAPSULE_H
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = cap
	q.collision_mask = LAYER_FLOOR

	for site: Dictionary in AUDIT_SITES:
		var id: String = site["id"]
		var label: String = site["label"]
		var sr := {
			"id": id,
			"loaded": heroes.has(id),
			"samples": 0,
			"pass_through": 0,
			"out_of_tolerance": 0,
			"capsule_fail": 0,
			"riser_checks": 0,
			"riser_pass_through": 0,
			"max_abs_err": 0.0,
		}
		report["sites"][label] = sr
		if not heroes.has(id):
			continue
		for sw: Array in site.get("sweeps", []):
			var p0: Vector2 = sw[0]
			var p1: Vector2 = sw[1]
			var steps := maxi(1, ceili(p0.distance_to(p1) / AUDIT_STEP_M))
			var hi := -INF
			for k in steps + 1:
				var p := p0.lerp(p1, float(k) / float(steps))
				var vis := _audit_visual_top(id, p)
				if is_nan(vis):
					report["skipped_no_visual"] += 1
					continue
				hi = maxf(hi, vis)
				_audit_point(space_state, ray, q, Vector3(p.x, vis, p.y), label, report, sr)
			var start_y := _audit_visual_top(id, p0)
			if is_nan(start_y) and _wd != null:
				start_y = _wd.sample_height(p0.x, p0.y)
			if not is_nan(start_y) and hi > start_y + AUDIT_RISER_LIFT_M + 0.04:
				_audit_riser(space_state, q, Vector3(p0.x, start_y, p0.y), Vector3(p1.x - p0.x, 0.0, p1.y - p0.y), label, report, sr)
		var samples: PackedVector3Array = _audit_samples.get(id, PackedVector3Array())
		for s: Vector3 in samples:
			_audit_point(space_state, ray, q, s, label, report, sr)

	report["ok"] = (
		int(report["samples"]) > 0
		and int(report["pass_through"]) == 0
		and int(report["out_of_tolerance"]) == 0
		and int(report["capsule_pass_through"]) == 0
		and int(report["capsule_sunk"]) == 0
		and int(report["riser_pass_through"]) == 0
	)
	return report


## Highest visual walkable surface recorded for the audit sweeps of `id` above world (p.x, p.y), or NAN.
func _audit_visual_top(id: String, p: Vector2) -> float:
	if not _audit_support.has(id):
		return NAN
	var sup: PackedVector3Array = _audit_support[id]
	var best := -INF
	for i in range(0, sup.size() - 2, 3):
		var y := _tri_y_at(sup[i], sup[i + 1], sup[i + 2], p.x, p.y)
		if not is_nan(y) and y > best:
			best = y
	return best if best > -INF else NAN


func _audit_point(space: PhysicsDirectSpaceState3D, ray: PhysicsRayQueryParameters3D, q: PhysicsShapeQueryParameters3D, top: Vector3, label: String, report: Dictionary, sr: Dictionary) -> void:
	report["samples"] += 1
	sr["samples"] += 1
	ray.from = top + Vector3.UP * 0.5
	ray.to = top + Vector3.DOWN * 1.5
	var hit := space.intersect_ray(ray)
	if hit.is_empty():
		report["pass_through"] += 1
		sr["pass_through"] += 1
		_audit_fail(report, label, "ray_pass_through", top, NAN)
	else:
		report["ray_hits"] += 1
		var err := (hit["position"] as Vector3).y - top.y
		report["max_abs_err"] = maxf(float(report["max_abs_err"]), absf(err))
		sr["max_abs_err"] = maxf(float(sr["max_abs_err"]), absf(err))
		if absf(err) > AUDIT_TOL_M:
			report["out_of_tolerance"] += 1
			sr["out_of_tolerance"] += 1
			_audit_fail(report, label, "ray_out_of_tolerance", top, err)

	var drop := AUDIT_DROP_M + 1.0
	q.transform = Transform3D(Basis.IDENTITY, top + Vector3.UP * (AUDIT_DROP_M + AUDIT_CAPSULE_H * 0.5))
	q.motion = Vector3.DOWN * drop
	var frac := space.cast_motion(q)
	if frac.size() < 2:
		return
	if frac[0] <= 0.0 and frac[1] <= 0.0:
		report["capsule_start_overlap"] += 1                     # Something solid overhead: inconclusive, not a failure
	elif frac[1] >= 1.0:
		report["capsule_pass_through"] += 1
		sr["capsule_fail"] += 1
		_audit_fail(report, label, "capsule_pass_through", top, NAN)
	else:
		var foot := top.y + AUDIT_DROP_M - drop * frac[0]
		if foot < top.y - AUDIT_TOL_M:
			report["capsule_sunk"] += 1
			sr["capsule_fail"] += 1
			_audit_fail(report, label, "capsule_sunk", top, foot - top.y)


## The walking capsule, moved from the sidewalk toward the door just above the sidewalk, must hit the stair.
func _audit_riser(space: PhysicsDirectSpaceState3D, q: PhysicsShapeQueryParameters3D, foot: Vector3, run: Vector3, label: String, report: Dictionary, sr: Dictionary) -> void:
	report["riser_checks"] += 1
	sr["riser_checks"] += 1
	q.transform = Transform3D(Basis.IDENTITY, foot + Vector3.UP * (AUDIT_RISER_LIFT_M + AUDIT_CAPSULE_H * 0.5))
	q.motion = run
	var frac := space.cast_motion(q)
	if frac.size() < 2:
		return
	if frac[0] <= 0.0 and frac[1] <= 0.0:
		report["capsule_start_overlap"] += 1
	elif frac[1] >= 1.0:
		report["riser_pass_through"] += 1
		sr["riser_pass_through"] += 1
		_audit_fail(report, label, "riser_pass_through", foot, NAN)


func _audit_fail(report: Dictionary, label: String, kind: String, at: Vector3, err: float) -> void:
	var list: Array = report["failures"]
	if list.size() < AUDIT_MAX_FAILURES:
		list.append({"site": label, "kind": kind, "at": at, "err": err})


# =============================================================================
# SHELL CLIPPING, PANEL HIDING & COLLIDER HANDOVER
# =============================================================================

func _clear_old_world() -> void:
	if not is_inside_tree():
		push_warning("PortlandV16HeroLandmarks: call add_child() before setup(), old shells were not clipped")
		return
	var stack: Array[Node] = [get_tree().root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n == self or not is_instance_valid(n):
			continue
		if _process_world_node(n):
			continue
		stack.append_array(n.get_children())


func _process_world_node(n: Node) -> bool:
	var nid := n.get_instance_id()
	if _processed_nodes.has(nid):
		return true

	var file := n.scene_file_path.get_file()
	if not file.is_empty() and SHELL_GLBS.has(file):
		_processed_nodes[nid] = true
		if file == "landmarks_v4.glb" and heroes.has("belmont_firehouse"):
			for legacy_name: String in ["Landmark_Historic_Station_9_Belmont_1912", "Landmark_Historic_Station_9_Roof_Removable"]:
				var legacy_node := n.find_child(legacy_name, true, false) as Node3D
				if legacy_node != null:
					legacy_node.visible = false
					legacy_node.queue_free()
					stats["wall_pieces_hidden"] += 1
		stats["shell_triangles_removed"] += _cut_tree(n, _active_shell_cuts)
		return true

	if n is CollisionStreamer:
		_processed_nodes[nid] = true
		_release_old_colliders(n as CollisionStreamer)
		return true

	if _is_panel_owner(n):
		_processed_nodes[nid] = true
		_clear_panels_in_tree(n)
		return true

	if n is NightCityLifeController or n is InteriorAndStreetLife or n is DetailedBuildingInteriors:
		_processed_nodes[nid] = true
		stats["wall_pieces_hidden"] += _hide_instances_in_rects(n, _active_shell_cuts, -INF)
		if n is DetailedBuildingInteriors:
			stats["panel_triangles_removed"] += _cut_tree(n, _active_shell_cuts)
		return true

	return false


func _connect_late_listeners() -> void:
	if not is_inside_tree():
		return
	var p := get_parent()
	if p != null and not p.child_entered_tree.is_connected(_on_late_node_added):
		p.child_entered_tree.connect(_on_late_node_added)
		_watched_parent = p
	var tree := get_tree()
	if tree != null and not tree.node_added.is_connected(_on_late_node_added):
		tree.node_added.connect(_on_late_node_added)
		_listening_tree = true


func _disconnect_late_listeners() -> void:
	if is_instance_valid(_watched_parent) and _watched_parent.child_entered_tree.is_connected(_on_late_node_added):
		_watched_parent.child_entered_tree.disconnect(_on_late_node_added)
	_watched_parent = null
	if _listening_tree:
		var tree := get_tree()
		if tree != null and tree.node_added.is_connected(_on_late_node_added):
			tree.node_added.disconnect(_on_late_node_added)
		_listening_tree = false


func _on_late_node_added(n: Node) -> void:
	if n == self or _active_shell_cuts.is_empty():
		return
	var file := n.scene_file_path.get_file()
	if (not file.is_empty() and SHELL_GLBS.has(file)) or _is_panel_owner(n) or n is CollisionStreamer or n is NightCityLifeController or n is InteriorAndStreetLife or n is DetailedBuildingInteriors:
		_finish_late_node.call_deferred(n)


func _finish_late_node(n: Node) -> void:
	if not is_inside_tree() or not is_instance_valid(n) or not n.is_inside_tree():
		return
	_process_world_node(n)


static func _is_panel_owner(n: Node) -> bool:
	if (
		n is HawthorneRealBusinesses
		or n is PortlandLandmarksV11
		or n is ChavezRealBusinessesAndInteriors
		or n is BelmontDivisionLife
		or n is BelmontDivisionInteriors
		or n is HawthorneBelmontNightlife
	):
		return true
	return PANEL_NODE_NAMES.has(String(n.name))


func _clear_panels_in_tree(root: Node) -> void:
	stats["panel_pieces_hidden"] += _hide_instances_in_rects(root, _active_shell_cuts, -INF)
	stats["panel_triangles_removed"] += _cut_tree(root, _active_shell_cuts)
	for lbl_node in root.find_children("*", "Label3D", true, false):
		var lbl := lbl_node as Label3D
		if lbl != null and lbl.visible:
			var gp := lbl.global_position
			if _point_in_any_rect(Vector2(gp.x, gp.z), _active_shell_cuts):
				lbl.visible = false
				stats["panel_pieces_hidden"] += 1
	for light_node in root.find_children("*", "Light3D", true, false):
		var l := light_node as Light3D
		if l != null and l.visible:
			var gp := l.global_position
			if _point_in_any_rect(Vector2(gp.x, gp.z), _active_shell_cuts):
				l.visible = false
				stats["panel_pieces_hidden"] += 1


func _cut_tree(root: Node, rects: Array[Rect2]) -> int:
	var removed := 0
	var meshes: Array[Node] = root.find_children("*", "MeshInstance3D", true, false)
	if root is MeshInstance3D:
		meshes.append(root)
	for m in meshes:
		removed += _cut_mesh(m as MeshInstance3D, rects)
	return removed


static func _touches(box: Rect2, rects: Array[Rect2]) -> bool:
	for r in rects:
		if r.intersects(box, true):
			return true
	return false


static func _point_in_any_rect(pt: Vector2, rects: Array[Rect2]) -> bool:
	for r in rects:
		if r.has_point(pt):
			return true
	return false


## Removes triangles whose world-space XZ centroid falls inside any loaded hero's shell_cut Rect2.
func _cut_mesh(mi: MeshInstance3D, rects: Array[Rect2]) -> int:
	if mi == null or mi.mesh == null or not mi.visible or mi.mesh.get_surface_count() == 0:
		return 0
	var xf := mi.global_transform
	var bounds := xf * mi.mesh.get_aabb()
	if not _touches(Rect2(bounds.position.x, bounds.position.z, bounds.size.x, bounds.size.z), rects):
		return 0

	var out := ArrayMesh.new()
	var overrides: Array[Material] = []
	var touched := 0

	var am := mi.mesh as ArrayMesh
	for s in range(mi.mesh.get_surface_count()):
		var prim_type: Mesh.PrimitiveType = am.surface_get_primitive_type(s) if am != null else Mesh.PRIMITIVE_TRIANGLES
		var arr := mi.mesh.surface_get_arrays(s)
		var mat := mi.mesh.surface_get_material(s)
		var surf_name: String = am.surface_get_name(s) if am != null else ""
		var ov_mat := mi.get_surface_override_material(s)

		if prim_type != Mesh.PRIMITIVE_TRIANGLES or arr.size() <= Mesh.ARRAY_VERTEX or not (arr[Mesh.ARRAY_VERTEX] is PackedVector3Array):
			out.add_surface_from_arrays(prim_type, arr)
			var keep_idx := out.get_surface_count() - 1
			out.surface_set_material(keep_idx, mat)
			out.surface_set_name(keep_idx, surf_name)
			overrides.append(ov_mat)
			continue

		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		if verts.is_empty():
			continue
		var world: PackedVector3Array = xf * verts
		var idx := PackedInt32Array()
		if arr.size() > Mesh.ARRAY_INDEX and arr[Mesh.ARRAY_INDEX] is PackedInt32Array:
			idx = arr[Mesh.ARRAY_INDEX]
		if idx.is_empty():
			idx.resize(world.size())
			for i in range(world.size()):
				idx[i] = i

		var keep := PackedInt32Array()
		var hits := 0
		for t in range(0, idx.size() - 2, 3):
			var mid := (world[idx[t]] + world[idx[t + 1]] + world[idx[t + 2]]) / 3.0
			if _point_in_any_rect(Vector2(mid.x, mid.z), rects):
				hits += 1
			else:
				keep.append(idx[t])
				keep.append(idx[t + 1])
				keep.append(idx[t + 2])

		touched += hits
		if keep.is_empty():
			continue
		arr[Mesh.ARRAY_INDEX] = keep
		out.add_surface_from_arrays(prim_type, arr)
		var at := out.get_surface_count() - 1
		out.surface_set_material(at, mat)
		out.surface_set_name(at, surf_name)
		overrides.append(ov_mat)

	if touched == 0:
		return 0
	if out.get_surface_count() == 0:
		mi.visible = false
		return touched
	mi.mesh = out
	for s in range(overrides.size()):
		mi.set_surface_override_material(s, overrides[s])
	return touched


func _hide_instances_in_rects(root: Node, rects: Array[Rect2], min_y: float) -> int:
	var hidden := 0
	var mmis: Array[Node] = root.find_children("*", "MultiMeshInstance3D", true, false)
	if root is MultiMeshInstance3D:
		mmis.append(root)
	for n in mmis:
		hidden += _hide_in(n as MultiMeshInstance3D, rects, min_y)
	return hidden


## Shrinks MultiMesh instances standing inside any loaded hero's shell_cut Rect2 to zero scale.
func _hide_in(mmi: MultiMeshInstance3D, rects: Array[Rect2], min_y: float) -> int:
	if mmi == null or mmi.multimesh == null or mmi.multimesh.transform_format != MultiMesh.TRANSFORM_3D or mmi.multimesh.instance_count == 0:
		return 0
	var xf := mmi.global_transform
	var hidden := 0
	for i in range(mmi.multimesh.instance_count):
		var t := mmi.multimesh.get_instance_transform(i)
		if t.basis.x.length_squared() <= 0.000001:
			continue
		var p := xf * t.origin
		if p.y >= min_y and _point_in_any_rect(Vector2(p.x, p.z), rects):
			mmi.multimesh.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * 0.00001), t.origin))
			hidden += 1
	return hidden


## Removes old CollisionStreamer building OBB / walk-in entries matching loaded hero landmarks so
## our exact *_Markers colliders replace them without overlapping invisible boxes.
func _release_old_colliders(streamer: CollisionStreamer) -> void:
	if streamer == null or _active_old_obbs.is_empty():
		return

	if streamer.has_method("add_exclusion_rect"):
		for cut: Rect2 in _active_shell_cuts:
			streamer.call("add_exclusion_rect", cut)

	var dirty_cells: Dictionary = {}
	for dict_prop: String in ["_cell_obbs", "_cell_walkins"]:
		var cell_map: Variant = streamer.get(dict_prop)
		if not (cell_map is Dictionary):
			continue
		var cells := cell_map as Dictionary
		for cell: Vector2i in cells:
			var records: Array = cells[cell]
			var kept: Array = []
			for rec in records:
				if typeof(rec) != TYPE_ARRAY or (rec as Array).size() < 2:
					kept.append(rec)
					continue
				var center := Vector2(float(rec[0]), float(rec[1]))
				var matched := _point_in_any_rect(center, _active_shell_cuts)
				if not matched:
					for old_c: Vector2 in _active_old_obbs:
						if center.distance_to(old_c) < 1.5:
							matched = true
							break
				if not matched:
					kept.append(rec)
			var gone := records.size() - kept.size()
			if gone > 0:
				stats["old_colliders_removed"] += gone
				cells[cell] = kept
				dirty_cells[cell] = true

	if dirty_cells.is_empty():
		return
	var loaded_var: Variant = streamer.get("_loaded_cells")
	if loaded_var is Dictionary:
		var loaded := loaded_var as Dictionary
		for cell: Vector2i in dirty_cells:
			if loaded.has(cell):
				var node: Node = loaded[cell]
				loaded.erase(cell)
				if is_instance_valid(node):
					node.queue_free()
		streamer.set("_last_cell", Vector2i(999999, 999999))


# =============================================================================
# NIGHT LIGHTING RESPONSE
# =============================================================================

func _apply_night(force: bool) -> void:
	var night := clampf(_wx.night_factor, 0.0, 1.0) if _wx != null else 0.0
	if not force and absf(night - _night) < 0.01:
		return
	_night = night
	var sign_scale := lerpf(0.30, 2.60, night)
	var win_scale := lerpf(0.22, 1.50, night)
	for entry: Dictionary in _sign_mats:
		var mat: StandardMaterial3D = entry["mat"]
		if is_instance_valid(mat):
			mat.emission_energy_multiplier = float(entry["base"]) * sign_scale
	for entry: Dictionary in _window_mats:
		var mat: StandardMaterial3D = entry["mat"]
		if is_instance_valid(mat):
			mat.emission_energy_multiplier = float(entry["base"]) * win_scale
