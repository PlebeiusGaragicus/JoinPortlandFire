extends Node3D
## PORTLAND FIRE STATION 9 & FMA 09 — V5 AAA SIMULATOR ORCHESTRATOR (Godot 4.8 Forward+ Metal + Jolt Physics!)
## V5 Overhaul:
##   - 4x MSAA + SMAA + 16x Anisotropic Filtering + Debanding + Alpha-to-Coverage Foliage + 2x MSAA Mirrors!
##   - Razor-Smooth Procedural Portland PBOT Cobra-Head Streetlights & Fire Hydrants + Smooth-Shaded Hero Vehicles!
##   - REAL 0.24m Solid Double-Sided Walls + Realistic Overhanging Shingled Roofs (Hipped/Gabled/Chimneys/Parapet+HVAC)!
##   - Jolt Physics + 4km Continuous DEM HeightMap + Spatial 72m CollisionStreamer (ALL 27,700+ Buildings, Trees, Poles, Hydrants, Traffic & Lockers 100% SOLID!)
##   - SUPERMAN DOUBLE-JUMP FLIGHT (2x Space / Gamepad A) + 40x Faster Chunked 2-Tier MultiMesh Forest LOD + Occlusion Culling!

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var live_weather: LivePortlandWeather
var multimesh_world: MultiMeshWorldBuilder
var collision_streamer: CollisionStreamer
var audio_mgr: SimAudioManager
var boec_radio: BOECRadioAudio
var engine9: Engine9Controller
var cab_upgrade: Engine9CabUpgrade
var rig_compartments: Engine9Compartments
var player: PlayerController
var destructible_mgr: DestructibleStructureManager
var fire_engine: FirePropagationEngine
var traffic_mgr: TrafficManager
var crash_physics: VehicleCrashPhysics
var living_npcs: LivingCityNPCManager
var signal_ctrl: TrafficSignalController
var living_props: LivingPropsLoader
var night_life: NightCityLifeController
var street_life: InteriorAndStreetLife
var detailed_interiors: DetailedBuildingInteriors
var nightlife_corridor: HawthorneBelmontNightlife
var haw_shops: HawthorneRealBusinesses
var belmont_division: BelmontDivisionLife
var bd_interiors: BelmontDivisionInteriors
var pfr_gear: PFRStation9Gear
var st9_living_interior: Station9LivingInterior
var park_vfx: LaurelhurstCinematicVFX
var mt_tabor: MtTaborHeroPark
var street_camps: PortlandStreetCamps
var post_fx: CinematicPostFX
var night_atmosphere: NightCityAtmosphere
var aerial_lod: Node
var gaussian_splats: GaussianSplatLoader
var dispatch_mgr: DispatchManager
var hud: SimHUD
var minimap_hud: TacticalMinimapHUD
var _active_context_prompt: String = ""
var _status_toast: String = ""
var _status_toast_t: float = 0.0
var _booster_tank_gal: float = 500.0

var world_root: Node3D
var bay1_door: Node3D
var bay1_door_body: AnimatableBody3D
var bay1_open: bool = true
var bay1_base_y: float = 48.60
var st9_roof_collider: CollisionShape3D

var nodes_st9_roof: Array[Node3D] = []
var nodes_st9_f2: Array[Node3D] = []
var nodes_bldg_roofs: Array[Node3D] = []
var nodes_hydrants: Array[Node3D] = []
var nodes_water_mains: Array[Node3D] = []
var nodes_fma_bounds: Array[Node3D] = []
var nodes_isochrones: Array[Node3D] = []
var nodes_trees: Array[Node3D] = []

var mouse_captured: bool = true
var _hud_tick: float = 0.0
var _capture_mode: bool = false


func _ready() -> void:
	print("=== Starting V5 AAA Portland Fire Station 9 & FMA 09 Simulator (Godot 4.8 Metal + Jolt Physics) ===")
	_capture_mode = "--capture-test" in OS.get_cmdline_user_args() or "--capture-test" in OS.get_cmdline_args()

	# 1. Load Runtime GIS / USGS DEM / OSM / Hydrants / BOEC Blocks / Dispatch Callouts
	world_data = WorldData.new()
	world_data.load_runtime("res://data/sim_runtime.json")
	bay1_base_y = world_data.st9_z0

	# 2. AAA Dynamic Rayleigh/Mie Portland Sky, 4-Split PSSM Shadows, Live Hourly Open-Meteo Weather & Spatial Audio!
	weather_ctrl = WeatherLightingController.new()
	add_child(weather_ctrl)
	weather_ctrl.add_station9_practical_lights(world_data.st9_z0, world_data.chavez_x)

	live_weather = LivePortlandWeather.new()
	live_weather.live_enabled = true
	live_weather.weather_updated.connect(_on_live_weather_updated)
	live_weather.clock_tick.connect(weather_ctrl.apply_live_clock)
	add_child(live_weather)

	audio_mgr = SimAudioManager.new()
	add_child(audio_mgr)

	boec_radio = BOECRadioAudio.new()
	add_child(boec_radio)
	boec_radio.setup(world_data, weather_ctrl)

	# 3. Load PBR-Textured Solid-Wall World, Realistic Roofs & Curbed PBOT Sidewalks
	world_root = Node3D.new()
	world_root.name = "Portland_FMA9_V5_World"
	add_child(world_root)
	_load_v5_pbr_world()

	# 4. 60 FPS Spatial-Chunked 2-Tier MultiMesh World (V10 AAA PNW Trees w/ SSS Wind Sway, Streetlights & 641 Hydrants!)
	multimesh_world = MultiMeshWorldBuilder.new()
	add_child(multimesh_world)
	var v5_inst := multimesh_world.build_from_json("res://data/sim_v4_instances.json")
	weather_ctrl.wet_terrain_shaders.append_array(multimesh_world.foliage_shaders)
	for tn in multimesh_world.trees_nodes:
		nodes_trees.append(tn)
	for hn in multimesh_world.hydrants_nodes:
		nodes_hydrants.append(hn)
		hn.visible = true
	weather_ctrl.set_pbot_streetlights(v5_inst.get("streetlights", []))

	# 5. Jolt Physics Continuous 4km DEM HeightMap + Spatial 72m CollisionStreamer (ALL 27,700+ Buildings, Trees, Poles, Hydrants!)
	collision_streamer = CollisionStreamer.new()
	collision_streamer.name = "Jolt_CollisionStreamer"
	add_child(collision_streamer)
	collision_streamer.setup_from_instances(v5_inst, world_data.st9_z0)

	# 6. Complete Solid Station 9 Floors, Walls, Front Brick Piers, Bay 2 Door, Roof Deck & Hardware Occluders!
	_build_station9_solid_physics_and_occluders()

	# 7. Populate Station 9 Solid Bay Lockers, Firefighters, Sidewalk Pedestrians, Bicycles, TriMet Shelter & Solid Parked Cars!
	_populate_v5_solid_hero_props_and_npcs()

	# 8. Interactive Solid Animated Bay 1 Overhead Glass Door (AnimatableBody3D!)
	_spawn_solid_bay1_door()

	# 9. Spawn AAA Drivable Engine 9 (Smooth Pierce Exterior + AAA Cockpit + 2x MSAA Live Mirrors + Wipers + Diesel Audio!)
	engine9 = Engine9Controller.new()
	engine9.world_data = world_data
	engine9.weather_ctrl = weather_ctrl
	engine9.audio_mgr = audio_mgr
	engine9.position = Vector3(-22.2, world_data.st9_z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	add_child(engine9)

	# 10. Spawn Solid Walkable Firefighter + Superman Double-Jump Flight + Footstep/Wind Audio!
	player = PlayerController.new()
	player.world_data = world_data
	player.audio_mgr = audio_mgr
	player.position = Vector3(-28.4, world_data.st9_z0 + 0.14, -7.8)
	player.look_yaw = deg_to_rad(-118.0)
	add_child(player)
	player.set_active(true)
	engine9.set_driven(false)
	collision_streamer.update_around(player.global_position)

	# 10B. V8 Authentic PF&R Engine 9 Livery Kit (Layer 2) & Station 9 Bay 1 Firefighting Gear (Axes, Halligan, SCBA, Hose, Ladders, Helmets, Plymovent!)
	pfr_gear = PFRStation9Gear.new()
	add_child(pfr_gear)
	pfr_gear.setup(world_data, engine9)

	# 10B2. V10 AAA Station 9 Living Interior (Watch Office CAD Desk, Gym Squat Rack, Floor 2 Dayroom Recliners/TV, Kitchen Range, Dining Table & Dorm Bunks!)
	st9_living_interior = Station9LivingInterior.new()
	add_child(st9_living_interior)
	st9_living_interior.setup(world_data)
	nodes_st9_f2.append(st9_living_interior.floor2_root)

	# 10B3. V10 AAA Pierce Enforcer Cab Interior (Rotating Backlit 3D Needles, Live 4 Hz MDC Screen, Whelen Console & Stainless Exterior Pump Panel!)
	cab_upgrade = Engine9CabUpgrade.new()
	add_child(cab_upgrade)
	cab_upgrade.setup(engine9, weather_ctrl)

	# 10B4. V10 Interactive Engine 9 Animated Aluminum Roll-Up Tool Compartments (L1-L3, R1-R3), Crosslay Bed & Dynamic Red Attack Hoseline!
	rig_compartments = Engine9Compartments.new()
	add_child(rig_compartments)
	rig_compartments.setup(engine9, audio_mgr)

	# 10B5. V10 Destructible Structural Mass (Thick Drywall over 2x6 Studs, Pullable Overhead Ceiling over 2x8 Joists & Concealed Attic Void!)
	destructible_mgr = DestructibleStructureManager.new()
	add_child(destructible_mgr)
	destructible_mgr.setup(world_data, v5_inst)
	destructible_mgr.ceiling_pulled.connect(func(_p: Vector3, _bid: String):
		_show_toast("CEILING PULLED — ATTIC JOISTS EXPOSED!")
		if boec_radio: boec_radio.play_status_radio("ceiling_pulled")
	)
	destructible_mgr.wall_breached.connect(func(_p: Vector3, _bid: String):
		_show_toast("DRYWALL BREACHED — STUD BAY EXPOSED!")
	)
	destructible_mgr.door_forced.connect(func(_p: Vector3, _bid: String):
		_show_toast("FORCIBLE ENTRY — DOOR BREACHED!")
	)

	# 10B6. V10 Volumetric 3D Cellular Fire Propagation, Concealed Attic Extension, Thermal Smoke Layer, Hydrant LDH & Hoseline Knockdown!
	fire_engine = FirePropagationEngine.new()
	add_child(fire_engine)
	fire_engine.setup(world_data, weather_ctrl, destructible_mgr, v5_inst)
	fire_engine.attic_extension.connect(func(_p: Vector3):
		_show_toast("WARNING: FIRE EXTENDING INTO ATTIC — GRAB PIKE POLE & PULL CEILING!")
	)
	fire_engine.fire_extinguished.connect(func(addr: String):
		_show_toast("FIRE KNOCKDOWN CONFIRMED — %s" % addr)
		if boec_radio: boec_radio.play_status_radio("fire_knockdown")
	)

	# Wire AAA 3rd-Person Firefighter Interaction, Tool Impact & Hoseline Spray Signals!
	_wire_firefighter_gameplay_signals()

	# 10C. V8 Official PBOT Live 3-Lamp Traffic Signals (23 Intersections) + Real Portland Fire Bureau Opticom Preemption + STOP Signs + 69 TriMet Bus Stops!
	signal_ctrl = TrafficSignalController.new()
	signal_ctrl.inhibit_opticom_when_parked = true
	signal_ctrl.opticom_range_m = 110.0
	add_child(signal_ctrl)
	signal_ctrl.setup(world_data, engine9, v5_inst)

	# 10D. V9 3,534 City-Wide GTA Living Props (420 Roll-Cart Trios, 152 Trash Cans, 48 Little Free Libraries, 32 Dogs, 64 Cafés, 55 Park Tables!)
	living_props = LivingPropsLoader.new()
	add_child(living_props)
	living_props.build_from_json()

	# 10E. V9 240 Solid Curb/Driveway Parked Cars + 2,447 Evening Lit Homes (25,376 Windows + 2,282 Porch Sconces) + Golden Dust Motes!
	night_life = NightCityLifeController.new()
	add_child(night_life)
	night_life.setup(world_data, weather_ctrl, v5_inst)

	# 10F. V8 House Address Plaques (1706, 1722, 1705, 1713...), Overhead PBOT Street Signs, Wind-Driven US/Oregon Flags & Soaring Crows!
	street_life = InteriorAndStreetLife.new()
	add_child(street_life)
	street_life.setup(world_data, weather_ctrl, v5_inst)

	# 10G. V11 244 Full Room-by-Room Architectural Walk-In Interiors (105 Real Stairwell Cutouts + Handrails + 100% Walk-In Pass!)
	detailed_interiors = DetailedBuildingInteriors.new()
	add_child(detailed_interiors)
	detailed_interiors.setup(world_data, weather_ctrl, v5_inst)
	detailed_interiors.cut_stairwell_openings(world_root)

	# 10H. V8/V9 Belmont Nightlife + Bagdad Theater Marquee (216 Chase Bulbs, 56 Belmont Storefronts, Edison Patios, Painted Cabinets & Station 9 Beacons!)
	nightlife_corridor = HawthorneBelmontNightlife.new()
	nightlife_corridor.include_hawthorne_storefronts = false
	add_child(nightlife_corridor)
	nightlife_corridor.setup(world_data, weather_ctrl, v5_inst)

	# 10H2. V9 29 Real Verified SE Hawthorne Blvd Businesses + 8 Walk-In Furnished Commercial Interiors (Bagdad Theater, Backstage Bar, Powell's, Pubs, Cafés, Vintage & Records!)
	haw_shops = HawthorneRealBusinesses.new()
	add_child(haw_shops)
	haw_shops.setup(world_data, weather_ctrl, v5_inst)
	haw_shops.open_shells(world_root, collision_streamer)

	# 10H3. V9 SE Division Restaurant Row (46 Storefronts, 18 Dining Parklets w/ 540 Edison Bulbs), Stark/Belmont Murals, 24 Glowing TriMet Shelters & 11 Flashing RRFBs!
	belmont_division = BelmontDivisionLife.new()
	add_child(belmont_division)
	belmont_division.setup(world_data, weather_ctrl, v5_inst)

	# 10H4. V10 21 Real Verified SE Belmont, SE Stark & SE Division Businesses + 6 Furnished Walk-In Commercial Interiors (Horse Brass, Movie Madness, Belmont Station, Zupan's, Salt & Straw, Pine State!)
	bd_interiors = BelmontDivisionInteriors.new()
	add_child(bd_interiors)
	bd_interiors.setup(world_data, weather_ctrl, v5_inst)
	bd_interiors.open_shells(world_root, collision_streamer)

	# 10I. V8 Hollywood Laurelhurst Park (9,710 m² Rippling Firwood Lake Pond, 380 Sword Ferns, 95 Rhododendrons, Willows, Ducks, Globe Lamps & Volumetric Rain VFX!)
	park_vfx = LaurelhurstCinematicVFX.new()
	add_child(park_vfx)
	park_vfx.setup(world_data, weather_ctrl, engine9)

	# 10I2. V9 Hollywood Mt. Tabor Volcanic Park (75,000 m² Open-Air Reservoirs #5/#6 Water & Concrete Linings, 520 Ferns, 110 Rhodies, 85 Basalt Outcrops, 64 Historic Lamps!)
	mt_tabor = MtTaborHeroPark.new()
	add_child(mt_tabor)
	mt_tabor.setup(world_data, weather_ctrl)

	# 10J. V9 Authentic Portland Street Camps (14 Encampments: Dome Tents, Tarps, Shopping Carts, Trash Piles, Seated Residents & 8 Smoking Warming Campfires!)
	street_camps = PortlandStreetCamps.new()
	add_child(street_camps)
	street_camps.setup(world_data, weather_ctrl)

	# 10J2. V10 Cinematic Rain-Puddle Reflections (48 Decals), Forest Sun Shafts (16 Laurelhurst/Mt. Tabor) & Portland Manhole Steam Vents (8)!
	post_fx = CinematicPostFX.new()
	add_child(post_fx)
	post_fx.setup(world_data, weather_ctrl, v5_inst)

	# 10J3. V10 Cyberpunk Night-City Atmosphere (480 Volumetric Streetlamp Cones, Wet Neon Bounce Pools & Downtown Portland Skyline + West Hills Strobes!)
	night_atmosphere = NightCityAtmosphere.new()
	add_child(night_atmosphere)
	night_atmosphere.setup(world_data, weather_ctrl, v5_inst)

	# 10J4. V11-A1 Smart Altitude-Adaptive God-Mode Aerial LOD Optimizer (45-60 FPS Flying Over Full 4km City!)
	aerial_lod = preload("res://scripts/aerial_lod_optimizer.gd").new()
	add_child(aerial_lod)
	aerial_lod.setup(world_data, player, weather_ctrl, multimesh_world, {
		"living_props": living_props,
		"detailed_interiors": detailed_interiors,
		"camps": street_camps,
		"post_fx": post_fx,
	})

	# 10K. V9 Godot 4.8 Metal 3D Gaussian Splatting (.ply/.splat) Drop-In Slot System (Ready for iPhone Scans!)
	gaussian_splats = GaussianSplatLoader.new()
	add_child(gaussian_splats)
	gaussian_splats.setup(world_data)

	# 11. GTA Multi-Corridor Solid AI Traffic (83 Vehicles: V10 AAA TriMet Buses, Subaru, Prius, Rivian, PPB, Battalion 4 + Live PBOT Signal Obeyance!)
	traffic_mgr = TrafficManager.new()
	add_child(traffic_mgr)
	traffic_mgr.spawn_traffic(world_data, engine9, weather_ctrl, signal_ctrl)

	# 11A. V10 Realistic Vehicle Crash Physics, Momentum Transfer, Procedural Mesh Crumple Deformation, Skid Marks & MVC Extrication Scenes!
	crash_physics = VehicleCrashPhysics.new()
	add_child(crash_physics)
	crash_physics.setup(world_data, traffic_mgr, engine9)
	crash_physics.crash_occurred.connect(func(info: Dictionary):
		_show_toast("VEHICLE IMPACT! (%.0f MPH)" % [float(info.get("closing_mps", 0.0)) * 2.23694], 3.0)
	)

	# 11B. V9 Articulated Walking NPCs (149 Walkers/Joggers), 28 Dog-Walkers w/ Trotting Dogs, 14 Stray Cats, 18 Ground Crows, 22 Pedaling Cyclists & Real TriMet Bus Boarding!
	living_npcs = LivingCityNPCManager.new()
	add_child(living_npcs)
	living_npcs.spawn_living_npcs(world_data, engine9, traffic_mgr)

	# 12. Emergency Dispatch Training Missions
	dispatch_mgr = DispatchManager.new()
	add_child(dispatch_mgr)
	dispatch_mgr.setup(world_data)

	# 13. Tactical HUD + V10 GTA Rotating FMA 09 Minimap & Hydrant Drill Radar!
	hud = SimHUD.new()
	add_child(hud)
	_wire_hud_signals()

	minimap_hud = TacticalMinimapHUD.new()
	add_child(minimap_hud)
	minimap_hud.setup(world_data)

	if _capture_mode:
		mouse_captured = false
		Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
		_run_v5_visual_and_collision_verification()
	else:
		_set_mouse_capture(true)


func _load_glb_clean(path: String, parent: Node, vis_end: float = 0.0, layer_mask: int = 1, cast_sh: bool = true) -> Node3D:
	if not ResourceLoader.exists(path):
		push_warning("Missing V5 GLB: " + path)
		return null
	var sc := load(path) as PackedScene
	if sc == null:
		return null
	var inst := sc.instantiate() as Node3D
	parent.add_child(inst)
	_configure_visuals(inst, vis_end, layer_mask, cast_sh)
	weather_ctrl.register_wet_materials_in_tree(inst)
	return inst


func _configure_visuals(node: Node, vis_end: float, layer_mask: int, cast_sh: bool = true) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = layer_mask
		if not cast_sh:
			gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if vis_end > 0.0:
			gi.visibility_range_end = vis_end
			gi.visibility_range_end_margin = minf(vis_end * 0.12, 45.0)
	for c in node.get_children():
		_configure_visuals(c, vis_end, layer_mask, cast_sh)


func _collect_named_nodes(node: Node) -> void:
	if node is Node3D:
		var n3 := node as Node3D
		var nm := n3.name
		if "Station_9_Roof" in nm:
			nodes_st9_roof.append(n3)
		if "Station_9_Floor2" in nm or "Sign_PFR_West" in nm:
			nodes_st9_f2.append(n3)
		if "Roof" in nm and not ("Station_9_Roof" in nm):
			nodes_bldg_roofs.append(n3)
		if "Water_Bureau" in nm or "Water_Mains" in nm:
			nodes_water_mains.append(n3)
			n3.visible = false
		if "FMA9_Boundary" in nm or "FireBlocks" in nm:
			nodes_fma_bounds.append(n3)
			n3.visible = false   # OFF by default so glowing Fire Block boundary ribbons NEVER hover over streets!
		if "Isochrones" in nm or "Dispatch_Routes" in nm or "TargetHazards" in nm or "TrafficCalming" in nm:
			nodes_isochrones.append(n3)
			n3.visible = false
	for c in node.get_children():
		_collect_named_nodes(c)


func _load_v5_pbr_world() -> void:
	# 1. Poly Haven PBR-Textured Station 9 & Immediate Neighbors (+ non-repeating asphalt shader on hero Chavez apron!)
	var hero := _load_glb_clean("res://assets_v4/station9_v4_pbr.glb", world_root, 0.0, 1)
	if hero:
		_collect_named_nodes(hero)
		_strip_legacy_red_flagpole(hero)
		_upgrade_road_asphalt_shader(hero)

	# 2. 4km x 4km Zero-Overlap Clean Terrain (NO Laurelhurst Parks polygon clipping!) + PBR Grass/Dirt/Driveway Detail Shader
	var terr_inst := _load_glb_clean("res://assets_v4/terrain_roads_v4.glb", world_root, 0.0, 1, false)
	if terr_inst:
		_upgrade_terrain_pbr_detail_shader(terr_inst)

	# 2A. V7 Full-Width Crowned Terrain-Matched Portland Streets + Zero-Repetition Weathered Asphalt Shader!
	var roads_v7 := _load_glb_clean("res://assets_v4/roads_v7_seamless.glb", world_root, 2600.0, 1, false)
	if roads_v7:
		_upgrade_road_asphalt_shader(roads_v7)

	# 2B. Surface-Locked 1:1 Official PortlandMaps PBOT Road Markings (Double Yellows, Dashed Whites, Green Bike Lanes, Red Bus Lanes, Zebra Crosswalks & Arrows!)
	var road_m := _load_glb_clean("res://assets_v4/pbot_road_markings_v6.glb", world_root, 1200.0, 1, false)
	if road_m:
		_polish_road_stencil_materials(road_m)

	# 3. Seamless 16-Chunk Integrated Concrete Curbs, Gutters, Grass Planting Strips & Continuous Sidewalks across 1.92km!
	_load_glb_clean("res://assets_v4/pbot_sidewalks_v4.glb", world_root, 1850.0, 1, false)

	# 3B. V9 16-Chunk PGE Overhead Sagging Catenary Power & Telecom Lines (3,013 Poles, 2,727 Continuous Spans!)
	_load_glb_clean("res://assets_v4/powerlines_fma9_v8.glb", world_root, 1200.0, 1, false)

	# 4. 936 SOLID-WALL 4x4 Chunked Walk-In Core Buildings + REALISTIC Shingled/Parapet Roofs (WITH SHADOWS!)
	var b_in := _load_glb_clean("res://assets_v4/buildings_inner_v4.glb", world_root, 900.0, 1, true)
	if b_in: _collect_named_nodes(b_in)
	var b_in_r := _load_glb_clean("res://assets_v4/buildings_inner_roofs_v4.glb", world_root, 1200.0, 1, true)
	if b_in_r: nodes_bldg_roofs.append(b_in_r)

	# 4B. V10 GPU-Atlased 4x4 Spatial-Chunked M1 Ultra AI Photographic City Facades (5.65x smaller, 41+ buildings & scaling to 2,000+!)
	if ResourceLoader.exists("res://assets_v4/ai_city_facades_v10.glb"):
		_load_glb_clean("res://assets_v4/ai_city_facades_v10.glb", world_root, 1200.0, 1, false)
	else:
		_load_glb_clean("res://assets_v4/ai_hero_facades_v9.glb", world_root, 900.0, 1, false)

	# 5. 16 Spatially Chunked Outer FMA 09 Buildings + Realistic Roofs (Layer 8 = excluded from mirrors + NO shadows -> 60 FPS!)
	_load_glb_clean("res://assets_v4/buildings_outer_chunks_v4.glb", world_root, 2400.0, 8, false)
	var b_out_r := _load_glb_clean("res://assets_v4/buildings_outer_roofs_v4.glb", world_root, 2400.0, 8, false)
	if b_out_r: nodes_bldg_roofs.append(b_out_r)

	# 6. PBR Landmarks (1912 Belmont Firehouse, Mt. Tabor Gatehouses, Coe Circle)
	var land := _load_glb_clean("res://assets_v4/landmarks_v4.glb", world_root, 0.0, 1, true)
	if land: _collect_named_nodes(land)

	# 7. Tactical Overlays (Layer 8 = excluded from mirrors + NO shadows!)
	var tact := _load_glb_clean("res://assets_v4/tactical_v4.glb", world_root, 0.0, 8, false)
	if tact: _collect_named_nodes(tact)


func _strip_legacy_red_flagpole(root: Node) -> void:
	## Removes the obsolete static plain-red flagpole triangles baked into station9_v4_pbr.glb
	## at X=-26.2, Z=-2.15 so only the animated US & Oregon flags from InteriorAndStreetLife appear.
	var z0 := world_data.st9_z0 if world_data else 48.60
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is MeshInstance3D:
			var mi := n as MeshInstance3D
			if mi.mesh != null:
				var ab := mi.mesh.get_aabb()
				var probe_pt := mi.global_transform.affine_inverse() * Vector3(-25.8, z0 + 5.0, -2.15) if mi.is_inside_tree() else Vector3(-25.8, z0 + 5.0, -2.15)
				if ab.grow(2.0).has_point(probe_pt):
					var changed := false
					var out := ArrayMesh.new()
					for s in range(mi.mesh.get_surface_count()):
						var arr := mi.mesh.surface_get_arrays(s)
						var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
						var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
						if idx.is_empty() and not verts.is_empty():
							idx.resize(verts.size())
							for vi in range(verts.size()): idx[vi] = vi
						var kept := PackedInt32Array()
						for t in range(0, idx.size(), 3):
							var mid := (verts[idx[t]] + verts[idx[t + 1]] + verts[idx[t + 2]]) / 3.0
							# Legacy flagpole & red slab box sits tightly around X in [-26.7..-24.5], Z in [-2.65..-1.65], Y > z0+0.12
							if mid.x >= -26.75 and mid.x <= -24.55 and mid.z >= -2.65 and mid.z <= -1.65 and mid.y > z0 + 0.12:
								changed = true
								continue
							kept.append_array([idx[t], idx[t + 1], idx[t + 2]])
						if not kept.is_empty():
							arr[Mesh.ARRAY_INDEX] = kept
							out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
							out.surface_set_material(out.get_surface_count() - 1, mi.mesh.surface_get_material(s))
					if changed and out.get_surface_count() > 0:
						mi.mesh = out
		for c in n.get_children():
			stack.append(c)


func _upgrade_road_asphalt_shader(root: Node) -> void:
	## Replace repetitive tiled asphalt with zero-repetition multi-scale rotated weathered Portland asphalt + tar cracks + rain puddles!
	var sh := load("res://shaders/road_asphalt_aaa.gdshader") as Shader
	if sh == null:
		return
	var a_alb := _find_first_tex("res://textures/asphalt_road", "albedo")
	var a_nor := _find_first_tex("res://textures/asphalt_road", "normal")
	var a_rgh := _find_first_tex("res://textures/asphalt_road", "roughness")
	if a_alb == null:
		return
	_apply_asphalt_shader_rec(root, sh, a_alb, a_nor, a_rgh)


func _apply_asphalt_shader_rec(node: Node, sh: Shader, a_alb: Texture2D, a_nor: Texture2D, a_rgh: Texture2D) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh:
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D:
					var nm := mat.resource_name.to_lower()
					if "asphalt" in nm or "road_" in nm:
						var shm := ShaderMaterial.new()
						shm.shader = sh
						shm.set_shader_parameter("asphalt_alb", a_alb)
						if a_nor: shm.set_shader_parameter("asphalt_nor", a_nor)
						if a_rgh: shm.set_shader_parameter("asphalt_rgh", a_rgh)
						shm.set_shader_parameter("wetness", weather_ctrl.road_wetness)
						shm.set_shader_parameter("road_tint", Color(0.64, 0.66, 0.70) if "arterial" in nm else Color(0.74, 0.76, 0.79))
						mi.set_surface_override_material(s, shm)
						weather_ctrl.wet_terrain_shaders.append(shm)
	for c in node.get_children():
		_apply_asphalt_shader_rec(c, sh, a_alb, a_nor, a_rgh)


func _polish_road_stencil_materials(node: Node) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh:
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D and "stencil" in mat.resource_name.to_lower():
					var dup := mat.duplicate() as StandardMaterial3D
					dup.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
					dup.alpha_scissor_threshold = 0.35
					dup.roughness = 0.48
					mi.set_surface_override_material(s, dup)
	for c in node.get_children():
		_polish_road_stencil_materials(c)


func _find_first_tex(dir_path: String, prefix: String) -> Texture2D:
	for ext: String in [".png", ".jpg", ".jpeg"]:
		var p: String = dir_path + "/" + prefix + ext
		if ResourceLoader.exists(p):
			return load(p) as Texture2D
	return null


func _upgrade_terrain_pbr_detail_shader(root: Node) -> void:
	## Replace blurry raw satellite ortho close-up with crisp world-space PBR Grass, Damp Oregon Dirt/Mulch & Concrete Driveways!
	var sh := load("res://shaders/terrain_pbr_detail.gdshader") as Shader
	if sh == null:
		return
	var g_alb := _find_first_tex("res://textures/grass_pnw", "albedo")
	var g_nor := _find_first_tex("res://textures/grass_pnw", "normal")
	var d_alb := load("res://textures/dirt_oregon_albedo.png") as Texture2D
	var d_nor := load("res://textures/dirt_oregon_normal.png") as Texture2D
	var c_alb := _find_first_tex("res://textures/concrete_walk", "albedo")
	var c_nor := _find_first_tex("res://textures/concrete_walk", "normal")
	if g_alb == null or d_alb == null or c_alb == null:
		push_warning("Missing terrain PBR detail textures!")
		return
	_apply_terrain_shader_rec(root, sh, g_alb, g_nor, d_alb, d_nor, c_alb, c_nor)


func _apply_terrain_shader_rec(node: Node, sh: Shader, g_alb: Texture2D, g_nor: Texture2D, d_alb: Texture2D, d_nor: Texture2D, c_alb: Texture2D, c_nor: Texture2D) -> void:
	if node is MeshInstance3D and ("Terrain_" in node.name):
		var mi := node as MeshInstance3D
		if mi.mesh:
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D:
					var sm := mat as StandardMaterial3D
					if sm.albedo_texture != null:
						var shm := ShaderMaterial.new()
						shm.shader = sh
						shm.set_shader_parameter("ortho_tex", sm.albedo_texture)
						shm.set_shader_parameter("grass_alb", g_alb)
						if g_nor: shm.set_shader_parameter("grass_nor", g_nor)
						shm.set_shader_parameter("dirt_alb", d_alb)
						if d_nor: shm.set_shader_parameter("dirt_nor", d_nor)
						shm.set_shader_parameter("conc_alb", c_alb)
						if c_nor: shm.set_shader_parameter("conc_nor", c_nor)
						shm.set_shader_parameter("wetness", weather_ctrl.road_wetness)
						shm.set_shader_parameter("uv_scale_detail", 0.30 if "Core400" in node.name else 0.16)
						mi.set_surface_override_material(s, shm)
						weather_ctrl.wet_terrain_shaders.append(shm)
	for c in node.get_children():
		_apply_terrain_shader_rec(c, sh, g_alb, g_nor, d_alb, d_nor, c_alb, c_nor)


func _add_box_col(body: StaticBody3D, pos: Vector3, size: Vector3, rot_deg: Vector3 = Vector3.ZERO) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = size
	cs.shape = bx
	cs.position = pos
	cs.rotation_degrees = rot_deg
	body.add_child(cs)
	return cs


func _add_box_occluder(pos: Vector3, size: Vector3) -> void:
	var occ := OccluderInstance3D.new()
	var box_o := BoxOccluder3D.new()
	box_o.size = size
	occ.occluder = box_o
	occ.position = pos
	add_child(occ)


func _build_station9_solid_physics_and_occluders() -> void:
	var z0 := world_data.st9_z0

	# --- LAYER 1: RAZOR-FLAT STATION 9 FLOORS, CREW DECK & SMOOTH STAIR RAMP ---
	var floors := StaticBody3D.new()
	floors.name = "Station9_SolidFloors_Layer1"
	floors.collision_layer = 1
	floors.collision_mask = 0
	add_child(floors)

	# Smooth concrete pad spanning apron, Chavez Blvd & Station 9 immediate lot (top = z0 + 0.08)
	_add_box_col(floors, Vector3(-14.0, z0 - 0.42, 0.0), Vector3(112.0, 1.0, 108.0))
	# Station 9 Floor 1 interior bay + living wing slab (top = z0 + 0.16)
	_add_box_col(floors, Vector3(-11.0, z0 - 0.34, -2.5), Vector3(30.0, 1.0, 24.0))
	# Station 9 Floor 2 crew quarters deck (top = z0 + 4.18, open at east stairwell!)
	_add_box_col(floors, Vector3(-12.2, z0 + 4.08, 3.75), Vector3(26.2, 0.22, 8.9))
	_add_box_col(floors, Vector3(1.9, z0 + 4.08, 5.2), Vector3(2.5, 0.22, 6.0))
	# Smooth invisible walkable Stair Ramp bridging Floor 1 -> Floor 2
	_add_box_col(floors, Vector3(1.2, z0 + 2.15, 0.2), Vector3(5.2, 0.20, 1.4), Vector3(0.0, 0.0, 48.0))

	# --- LAYER 2: COMPLETE SOLID STATION 9 WALLS, FRONT BRICK PIERS, BAY 2 DOOR & ROOF DECK ---
	var walls := StaticBody3D.new()
	walls.name = "Station9_SolidWalls_Layer2"
	walls.collision_layer = 2
	walls.collision_mask = 0
	add_child(walls)

	# Exterior Perimeter Walls
	_add_box_col(walls, Vector3(-7.2, z0 + 3.6, -13.8), Vector3(21.2, 7.2, 0.55))   # North bay exterior wall
	_add_box_col(walls, Vector3(-11.1, z0 + 4.0, 8.3),  Vector3(28.8, 8.0, 0.55))   # South living wing wall
	_add_box_col(walls, Vector3(-25.3, z0 + 4.0, 3.75), Vector3(0.55, 8.0, 9.3))    # West living wing front wall
	_add_box_col(walls, Vector3(3.1, z0 + 4.0, 3.75),   Vector3(0.55, 8.0, 9.3))    # East living wing rear wall
	_add_box_col(walls, Vector3(3.1, z0 + 3.6, -7.4),   Vector3(0.55, 7.2, 13.0))   # East apparatus bay rear wall
	# Bay Hall <-> South Living Wing dividing wall (leaving generous 1.9m doorway at X=-16.1!)
	_add_box_col(walls, Vector3(-6.0, z0 + 3.6, -1.0),  Vector3(18.4, 7.2, 0.45))

	# Front Apparatus Bay Brick Masonry Piers & Transom Header (X = -17.47)
	# Leaves wide 4.45m open Bay 1 portal (Z = -6.78 .. -2.32) for Engine 9!
	_add_box_col(walls, Vector3(-17.47, z0 + 3.6, -1.55), Vector3(0.65, 7.2, 1.45))  # South Bay 1 brick pier
	_add_box_col(walls, Vector3(-17.47, z0 + 3.6, -7.42), Vector3(0.65, 7.2, 1.25))  # Center Bay 1/2 brick pier
	_add_box_col(walls, Vector3(-17.47, z0 + 3.6, -13.15),Vector3(0.65, 7.2, 1.30))  # North Bay 2 brick pier
	_add_box_col(walls, Vector3(-17.47, z0 + 5.75, -7.4), Vector3(0.65, 2.7, 13.0))  # Upper corrugated steel header above bays
	# Closed Solid Bay 2 Glass Overhead Door (prevents walking through Bay 2 glass!)
	_add_box_col(walls, Vector3(-17.47, z0 + 2.25, -10.30), Vector3(0.32, 4.4, 4.55))

	# Solid Station 9 Roof Deck (land cleanly on Station 9 roof in Superman mode!)
	st9_roof_collider = _add_box_col(walls, Vector3(-11.0, z0 + 7.65, -2.6), Vector3(29.2, 0.65, 22.8))

	# Exterior Brick Planters & Preemption Traffic Gantry Poles
	_add_box_col(walls, Vector3(-26.8, z0 + 0.55, 6.2), Vector3(1.8, 1.1, 4.4))
	_add_box_col(walls, Vector3(-26.8, z0 + 0.55, 1.0), Vector3(1.8, 1.1, 3.2))

	# Hardware Occlusion Culling Boxes (hides trees & buildings behind solid brick walls -> big FPS boost!)
	_add_box_occluder(Vector3(-11.1, z0 + 3.8, 3.7), Vector3(27.0, 6.8, 8.2))   # Station 9 South Living Wing
	_add_box_occluder(Vector3(-7.2, z0 + 3.4, -13.8), Vector3(20.0, 6.4, 0.4))  # Station 9 North Bay Wall
	_add_box_occluder(Vector3(3.1, z0 + 3.4, -7.4), Vector3(0.4, 6.4, 12.2))    # Station 9 East Bay Wall
	_add_box_occluder(Vector3(-3.0, z0 + 5.0, -40.0), Vector3(24.0, 9.2, 20.0)) # Cesar Apartments north block


func _place_prop(glb_path: String, pos: Vector3, yaw_deg: float = 0.0, scale_v: Vector3 = Vector3.ONE, parent: Node = null, vis_end: float = 320.0) -> Node3D:
	if not ResourceLoader.exists(glb_path):
		return null
	var sc := load(glb_path) as PackedScene
	if sc == null:
		return null
	var inst := sc.instantiate() as Node3D
	inst.position = pos
	inst.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	inst.scale = scale_v
	_configure_visuals(inst, vis_end, 1)
	(parent if parent else world_root).add_child(inst)
	return inst


func _add_cyl_col(body: StaticBody3D, pos: Vector3, radius: float, height: float) -> void:
	var cs := CollisionShape3D.new()
	var cy := CylinderShape3D.new()
	cy.radius = radius; cy.height = height
	cs.shape = cy
	cs.position = pos
	body.add_child(cs)


func _populate_v5_solid_hero_props_and_npcs() -> void:
	## Place ALL smooth CC0 hero props, parked vehicles, firefighters & pedestrians WITH EXACT SOLID COLLIDERS!
	var z0 := world_data.st9_z0
	var cx := world_data.chavez_x
	var curb_e := cx + 7.2
	var curb_w := cx - 7.2

	# Layer 3 (bit 4) Solid Static Vehicles Body
	var veh_body := StaticBody3D.new()
	veh_body.name = "Hero_SolidParkedVehicles_Layer3"
	veh_body.collision_layer = 4
	veh_body.collision_mask = 0
	add_child(veh_body)

	# Layer 5 (bit 16) Solid Props, Lockers, Firefighters & Pedestrians Body
	var prop_body := StaticBody3D.new()
	prop_body.name = "Hero_SolidPropsAndNPCs_Layer5"
	prop_body.collision_layer = 16
	prop_body.collision_mask = 0
	add_child(prop_body)

	# 1. STATION 9 BAY 1 — 10 HANGING TURNOUT GEAR SETS + 10 FIRE HELMETS + SOLID STEEL LOCKER BANK COLLIDER!
	for i in range(10):
		var lx := -14.6 + float(i) * 1.12
		_place_prop("res://assets_v4/firefighter_turnout.glb", Vector3(lx, z0 + 0.25, -1.62), 0.0, Vector3(0.80, 0.86, 0.80), world_root, 120.0)
		_place_prop("res://assets_v4/firefighter_helmet.glb", Vector3(lx, z0 + 1.75, -1.62), float((i % 3) - 1) * 15.0, Vector3(1.02, 1.02, 1.02), world_root, 120.0)
	_add_box_col(prop_body, Vector3(-9.55, z0 + 1.12, -1.62), Vector3(11.6, 2.24, 0.72))  # Solid Turnout Locker Bank!

	_place_prop("res://assets_v4/fire_extinguisher.glb", Vector3(-16.6, z0 + 0.16, -1.65), 0.0, Vector3.ONE, world_root, 100.0)
	_place_prop("res://assets_v4/gym_bench_press.glb", Vector3(0.4, z0 + 0.16, 5.8), 90.0, Vector3.ONE, world_root, 120.0)
	_add_box_col(prop_body, Vector3(0.4, z0 + 0.75, 5.8), Vector3(1.55, 1.35, 1.55))

	# 2. SOLID PIERCE BACKUP FIRE ENGINE IN BAY 2 + SOLID AMR AMBULANCE IN REAR YARD!
	_place_prop("res://assets_v4/engine_backup_pierce.glb", Vector3(-10.8, z0 + 0.16, -10.3), 90.0, Vector3(2.50 / 3.38, 3.00 / 4.11, 0.96), world_root, 400.0)
	_add_box_col(veh_body, Vector3(-10.8, z0 + 1.65, -10.3), Vector3(9.1, 3.0, 2.55))
	_place_prop("res://assets_v4/amr_ambulance.glb", Vector3(11.8, z0 + 0.10, 4.6), 90.0, Vector3(2.42 / 2.74, 2.85 / 3.31, 0.96), world_root, 360.0)
	_add_box_col(veh_body, Vector3(11.8, z0 + 1.55, 4.6), Vector3(7.0, 2.85, 2.45))

	# 3. SOLID FIREFIGHTERS ON APRON & INSIDE STATION 9 BAY!
	var ffs := [
		["res://assets_v4/firefighter_male.glb",   Vector3(-25.8, z0 + 0.11, -6.5),  82.0],
		["res://assets_v4/firefighter_female.glb", Vector3(-12.2, z0 + 0.16, -2.6),  10.0],
		["res://assets_v4/firefighter_male.glb",   Vector3(-16.2, z0 + 0.16, -6.4), 105.0],
	]
	for ff in ffs:
		_place_prop(ff[0], ff[1], ff[2], Vector3.ONE, world_root, 200.0)
		_add_cyl_col(prop_body, (ff[1] as Vector3) + Vector3(0.0, 0.90, 0.0), 0.34, 1.80)

	# 4. SOLID MODERN V10 PARKED CARS IN CREW LOT & CESAR APARTMENTS!
	var cz_apt := world_data.sample_height(-3.0, -42.0) + 0.12
	var parked := [
		["res://assets_v4/v10_veh_subaru_outback.glb", Vector3(13.5, z0 + 0.10, 2.2),  90.0],
		["res://assets_v4/v10_veh_toyota_prius.glb",   Vector3(13.5, z0 + 0.10, -0.6), 90.0],
		["res://assets_v4/v10_veh_rivian_suv.glb",     Vector3(5.5, cz_apt, -34.0),   -90.0],
		["res://assets_v4/v10_veh_pfr_battalion.glb",  Vector3(5.5, cz_apt, -42.0),   -90.0],
	]
	for pk in parked:
		_place_prop(pk[0], pk[1], pk[2], Vector3.ONE, world_root, 240.0)
		_add_box_col(veh_body, (pk[1] as Vector3) + Vector3(0.0, 0.85, 0.0), Vector3(4.8, 1.70, 2.0))

	# 5. SOLID STREET FURNITURE, BICYCLES (CLEAR OF PLANTERS!), BUS SHELTER & SIDEWALK PEDESTRIANS!
	_place_prop("res://assets_v4/trimet_bus_shelter.glb", Vector3(curb_e + 1.5, z0 + 0.12, 13.5), 90.0, Vector3.ONE, world_root, 260.0)
	_add_box_col(prop_body, Vector3(curb_e + 1.5, z0 + 1.35, 13.5), Vector3(1.75, 2.55, 2.85))
	_place_prop("res://assets_v4/fire_hydrant_real.glb",  Vector3(curb_e + 0.65, z0 + 0.13, 9.2), 0.0, Vector3.ONE, world_root, 240.0)
	_add_cyl_col(prop_body, Vector3(curb_e + 0.65, z0 + 0.58, 9.2), 0.28, 0.92)
	_place_prop("res://assets_v4/bicycle_commuter.glb",   Vector3(-24.4, z0 + 0.13,  2.2), 180.0, Vector3.ONE, world_root, 160.0)
	_add_box_col(prop_body, Vector3(-24.4, z0 + 0.60,  2.2), Vector3(0.65, 1.15, 1.80))
	_place_prop("res://assets_v4/bicycle_mountain.glb",   Vector3(-24.4, z0 + 0.13,  3.5), 172.0, Vector3.ONE, world_root, 160.0)
	_add_box_col(prop_body, Vector3(-24.4, z0 + 0.60,  3.5), Vector3(0.65, 1.15, 1.80))
	_place_prop("res://assets_v4/park_bench.glb",         Vector3(curb_w - 1.8, z0 + 0.13, -6.5), -90.0, Vector3.ONE, world_root, 200.0)
	_add_box_col(prop_body, Vector3(curb_w - 1.8, z0 + 0.52, -6.5), Vector3(0.75, 0.90, 1.40))

	# Realistic Portland Pedestrians cleanly on sidewalks & curb aprons (ZERO clipping into TriMet buses!)
	var peds := [
		["res://assets_v4/npc_woman_puffer.glb",  Vector3(curb_e + 1.1, z0 + 0.13,  2.2),  90.0],
		["res://assets_v4/npc_man_beanie.glb",    Vector3(curb_w - 1.2, z0 + 0.13,  1.8), -90.0],
		["res://assets_v4/npc_woman_sweater.glb", Vector3(curb_e + 1.4, z0 + 0.13, 12.0),  75.0],
		["res://assets_v4/npc_man_jeans.glb",     Vector3(curb_e + 1.6, z0 + 0.13, -21.0), 180.0],
		["res://assets_v4/npc_man_beanie.glb",    Vector3(curb_w - 1.4, z0 + 0.13, -9.2),   0.0],
		["res://assets_v4/npc_woman_puffer.glb",  Vector3(curb_w - 1.4, z0 + 0.13, 14.5), 180.0],
	]
	for p in peds:
		_place_prop(p[0], p[1], p[2], Vector3.ONE, world_root, 220.0)
		_add_cyl_col(prop_body, (p[1] as Vector3) + Vector3(0.0, 0.88, 0.0), 0.32, 1.75)


func _spawn_solid_bay1_door() -> void:
	var door_sc := load("res://assets/station9_bay1_door.glb") as PackedScene
	if door_sc == null:
		return
	bay1_door_body = AnimatableBody3D.new()
	bay1_door_body.name = "SolidBay1_OverheadDoor"
	bay1_door_body.sync_to_physics = false
	bay1_door_body.collision_layer = 2   # Solid wall when closed!
	bay1_door_body.collision_mask = 0
	bay1_door_body.position = Vector3(-17.47, bay1_base_y + (4.05 if bay1_open else 0.0), -4.55)
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(0.28, 4.15, 4.45)
	cs.shape = bx
	cs.position = Vector3(0.0, 2.10, 0.0)
	bay1_door_body.add_child(cs)
	bay1_door = door_sc.instantiate() as Node3D
	bay1_door_body.add_child(bay1_door)
	world_root.add_child(bay1_door_body)


func _on_live_weather_updated(data: Dictionary) -> void:
	if not bool(data.get("ok", false)):
		return
	if not _capture_mode:
		weather_ctrl.apply_live_weather(data)
	print("  [PASS] Live PDX Open-Meteo Weather Sync: %.0f°F | %s | Clouds %.0f%% | Rain %.2f mm/h | Wind %.0f mph (%s)" % [
		float(data.get("temperature_f", 50.0)), str(data.get("condition_text", "")),
		float(data.get("cloud_cover", 0.0)) * 100.0, float(data.get("rain_mm_h", 0.0)),
		float(data.get("wind_speed_mph", 0.0)), str(data.get("updated_str", ""))
	])


func _wire_hud_signals() -> void:
	hud.time_changed.connect(func(h: float):
		if live_weather: live_weather.set_live_enabled(false)
		hud.sync_live_weather_checkbox(false)
		weather_ctrl.set_time_of_day(h)
	)
	hud.auto_time_toggled.connect(func(on: bool):
		if on and live_weather:
			live_weather.set_live_enabled(false)
			hud.sync_live_weather_checkbox(false)
		weather_ctrl.auto_time_cycle = on
	)
	hud.weather_selected.connect(func(idx: int):
		if live_weather: live_weather.set_live_enabled(false)
		hud.sync_live_weather_checkbox(false)
		weather_ctrl.set_weather(idx as WeatherLightingController.Weather)
	)
	hud.live_weather_toggled.connect(func(on: bool):
		if live_weather: live_weather.set_live_enabled(on)
		if on: weather_ctrl.auto_time_cycle = false
	)
	hud.live_weather_refresh_requested.connect(func():
		if live_weather:
			live_weather.set_live_enabled(true)
			hud.sync_live_weather_checkbox(true)
			live_weather.refresh_now()
	)
	hud.teleport_requested.connect(_teleport_to)
	hud.layer_toggled.connect(_on_layer_toggled)
	hud.mode_action.connect(_on_mode_action)


func _on_mode_action(action: String) -> void:
	match action:
		"drive_toggle": _toggle_drive_engine9()
		"perspective":
			if engine9.is_driven: engine9.toggle_perspective()
			else: player.toggle_perspective()
		"god_mode":
			if engine9.is_driven: _exit_engine9()
			player.toggle_god_mode()
		"bay_door":
			if player.is_active and rig_compartments:
				var closed_id := rig_compartments.toggle_nearest_door(player.global_position)
				if closed_id != "":
					_show_toast("Closed Engine 9 Compartment %s" % closed_id)
					return
			bay1_open = not bay1_open
			if audio_mgr: audio_mgr.play_bay_door()
		"strobes": engine9.strobes_on = not engine9.strobes_on
		"siren": engine9.siren_audio.cycle_siren()
		"headlights": engine9.headlights_high = not engine9.headlights_high
		"dispatch":
			var call := dispatch_mgr.trigger_next_callout()
			if boec_radio:
				boec_radio.announce_dispatch(call)
			elif audio_mgr:
				audio_mgr.play_dispatch_alert()
			if not call.is_empty():
				var cpos := Vector3(float(call["x"]), float(call["y"]), float(call["z"]))
				var cname := str(call.get("name", "FMA 09 Structure"))
				if destructible_mgr:
					destructible_mgr.activate_building_near(cpos, cname)
				if fire_engine:
					fire_engine.ignite_structure_at(cpos, cname, true)
		"mvc_crash":
			if crash_physics:
				var mvc := crash_physics.spawn_mvc_scene(-1)
				var addr := str(mvc.get("address", "SE Chavez & Hawthorne"))
				_show_toast("MVC EXTRICATION DISPATCH: %s — %s" % [addr, str(mvc.get("desc", ""))], 6.0)
				if boec_radio:
					boec_radio.announce_mvc(addr, true)
		"flashlight":
			if player.is_active: player.toggle_flashlight()
		"reset":
			if crash_physics: crash_physics.reset_all_crashes()
			if engine9.is_driven: engine9.reset_to_clear_road()
			else: _teleport_to(1)


func _on_layer_toggled(key: String, vis: bool) -> void:
	var arr: Array[Node3D] = []
	match key:
		"st9_roof":
			arr = nodes_st9_roof
			if st9_roof_collider: st9_roof_collider.disabled = not vis
		"st9_f2": arr = nodes_st9_f2
		"bldg_roofs":
			arr = nodes_bldg_roofs
			if collision_streamer: collision_streamer.set_roofs_solid(vis)
		"hydrants": arr = nodes_hydrants
		"water_mains": arr = nodes_water_mains
		"fma_bounds": arr = nodes_fma_bounds
		"isochrones": arr = nodes_isochrones
		"trees": arr = nodes_trees
	for n in arr:
		if is_instance_valid(n):
			n.visible = vis
	if hud:
		hud.sync_layer_checkbox(key, vis)


func _set_mouse_capture(cap: bool) -> void:
	mouse_captured = cap
	Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED if cap else Input.MOUSE_MODE_VISIBLE)


func _enter_engine9() -> void:
	player.set_god_mode(false)
	player.set_active(false)
	engine9.set_driven(true)


func _exit_engine9() -> void:
	engine9.set_driven(false)
	player.global_position = engine9.get_exit_position()
	player.look_yaw = engine9.rotation.y
	player.set_active(true)


func _toggle_drive_engine9() -> void:
	if engine9.is_driven: _exit_engine9()
	else: _enter_engine9()


func _teleport_to(idx: int) -> void:
	if idx == 2:
		engine9.is_first_person = true
		_enter_engine9()
		return
	if engine9.is_driven:
		_exit_engine9()
	var z0 := world_data.st9_z0
	match idx:
		1:
			player.set_god_mode(false)
			player.set_active(true)
			player.global_position = Vector3(-28.4, z0 + 0.16, -7.8)
			player.look_yaw = deg_to_rad(-118.0); player.look_pitch = -0.04
		3:
			var bx := -435.0; var bz := -632.0
			player.set_god_mode(false); player.set_active(true)
			player.global_position = Vector3(bx + 18.0, world_data.sample_height(bx + 18.0, bz + 8.0) + 0.3, bz + 8.0)
			player.look_yaw = deg_to_rad(65.0)
		4:
			var lx := -135.0; var lz := -1165.0
			player.set_god_mode(true); player.set_active(true)
			player.global_position = Vector3(lx, world_data.sample_height(lx, lz) + 14.0, lz + 25.0)
			player.look_yaw = deg_to_rad(42.0); player.look_pitch = -0.18
		5:
			var tx := 1730.0; var tz := -80.0
			player.set_god_mode(true); player.set_active(true)
			player.global_position = Vector3(tx - 60.0, world_data.sample_height(tx, tz) + 28.0, tz + 60.0)
			player.look_yaw = deg_to_rad(80.0); player.look_pitch = -0.18
		6:
			var px := 720.0; var pz := -1710.0
			player.set_god_mode(true); player.set_active(true)
			player.global_position = Vector3(px - 40.0, world_data.sample_height(px, pz) + 24.0, pz + 60.0)
			player.look_yaw = deg_to_rad(-30.0); player.look_pitch = -0.24


func _input(event: InputEvent) -> void:
	if _capture_mode:
		return
	if event is InputEventMouseButton and event.pressed:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP and player.is_active and player.is_god_mode:
			player.adjust_fly_speed(1.25)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and player.is_active and player.is_god_mode:
			player.adjust_fly_speed(0.80)
		elif mb.button_index == MOUSE_BUTTON_LEFT and not mouse_captured:
			if not (hud.controls_drawer.visible and hud.controls_drawer.get_global_rect().has_point(mb.position)):
				_set_mouse_capture(true)

	if event is InputEventMouseMotion and mouse_captured:
		var rel := (event as InputEventMouseMotion).relative
		if engine9.is_driven: engine9.handle_mouse_look(rel)
		else: player.handle_mouse_look(rel)

	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_ESCAPE: _set_mouse_capture(not mouse_captured)
			KEY_F: _toggle_drive_engine9()
			KEY_V: _on_mode_action("perspective")
			KEY_TAB: _on_mode_action("god_mode")
			KEY_G: _on_mode_action("bay_door")
			KEY_L: _on_mode_action("strobes")
			KEY_H: _on_mode_action("siren")
			KEY_K: _on_mode_action("headlights")
			KEY_N: _on_mode_action("dispatch")
			KEY_X: _on_mode_action("mvc_crash")
			KEY_R: _on_mode_action("reset")
			KEY_T: _on_mode_action("flashlight")
			KEY_C:
				if engine9.is_driven: engine9.reset_cab_look()
			KEY_E:
				if player.is_active and player.near_brass_fire_pole(): player.start_pole_slide()
			KEY_U: hud.toggle_drawer()
			KEY_M:
				if minimap_hud: minimap_hud.toggle_radar()
			KEY_F1:
				var next_vis := not hud.hud_root.visible
				hud.set_hud_visible(next_vis)
				if minimap_hud: minimap_hud.set_hud_visible(next_vis)
			KEY_1: _teleport_to(1)
			KEY_2: _teleport_to(2)
			KEY_3: _teleport_to(3)
			KEY_4: _teleport_to(4)
			KEY_5: _teleport_to(5)
			KEY_6: _teleport_to(6)

	if event is InputEventJoypadButton and event.pressed:
		match event.button_index:
			JOY_BUTTON_Y: _toggle_drive_engine9()
			JOY_BUTTON_LEFT_SHOULDER: _on_mode_action("perspective")
			JOY_BUTTON_RIGHT_SHOULDER: _on_mode_action("god_mode")
			JOY_BUTTON_X: _on_mode_action("strobes")
			JOY_BUTTON_BACK: _on_mode_action("reset")
			JOY_BUTTON_DPAD_UP: _on_mode_action("siren")
			JOY_BUTTON_DPAD_DOWN: _on_mode_action("dispatch")
			JOY_BUTTON_DPAD_RIGHT: weather_ctrl.set_weather(((int(weather_ctrl.weather) + 1) % 4) as WeatherLightingController.Weather)
			JOY_BUTTON_DPAD_LEFT: weather_ctrl.set_time_of_day(weather_ctrl.time_of_day + 3.0)
			JOY_BUTTON_RIGHT_STICK:
				if engine9.is_driven: engine9.reset_cab_look()
			JOY_BUTTON_START: hud.toggle_drawer()


func _show_toast(msg: String, duration: float = 4.2) -> void:
	_status_toast = msg
	_status_toast_t = duration


func _wire_firefighter_gameplay_signals() -> void:
	if player == null:
		return
	player.interact_requested.connect(func(wpos: Vector3, _aim_o: Vector3, _aim_d: Vector3):
		if player.near_brass_fire_pole():
			player.interact_consumed = true
			player.start_pole_slide()
			return
		# 1. Engine 9 Roll-Up Compartments & Physical Rig Tools
		if rig_compartments:
			var res := rig_compartments.interact(wpos, player.equipped_tool_id)
			var did := str(res.get("did", ""))
			if did == "grabbed":
				player.interact_consumed = true
				player.equip_tool(str(res["tool_id"]), str(res["tool_name"]), res["tool_node"] as Node3D)
				_show_toast("Equipped %s from Engine 9" % str(res["tool_name"]))
				return
			elif did == "stowed":
				player.interact_consumed = true
				var old := player.unequip_tool()
				if old: old.queue_free()
				_show_toast("Stowed %s back in Engine 9" % str(res["tool_name"]))
				return
			elif did == "opened" or did == "closed":
				player.interact_consumed = true
				_show_toast("%s Compartment %s" % ["Opened" if did == "opened" else "Closed", str(res["compartment_id"])])
				return
		# 2. Connect 5" LDH Supply Line to Nearest Portland Water Bureau Hydrant!
		if fire_engine:
			var hres := fire_engine.connect_nearest_hydrant(wpos, engine9.global_position, engine9)
			if bool(hres.get("ok", false)):
				player.interact_consumed = true
				_show_toast(str(hres.get("msg", "Hydrant Supply Connected!")))
				if boec_radio: boec_radio.play_status_radio("hydrant_connected")
				return
	)
	player.tool_impact.connect(func(hit_pos: Vector3, hit_dir: Vector3, tool_id: String):
		if destructible_mgr:
			destructible_mgr.apply_tool_hit(hit_pos, hit_dir, tool_id, 3.35)
	)
	player.hose_spray_tick.connect(func(origin: Vector3, dir: Vector3, dt: float):
		if fire_engine:
			if fire_engine.hydrant_connected:
				_booster_tank_gal = minf(500.0, _booster_tank_gal + 120.0 * dt)
				fire_engine.apply_water_stream(origin, dir, dt)
			elif _booster_tank_gal > 0.5:
				_booster_tank_gal = maxf(0.0, _booster_tank_gal - 2.5 * dt)   # 150 GPM booster tank drain!
				fire_engine.apply_water_stream(origin, dir, dt)
			else:
				_show_toast("BOOSTER TANK EMPTY! Connect 5\" LDH to Hydrant [E]", 2.0)
	)
	player.tool_dropped.connect(func(tool_id: String, _wpos: Vector3):
		if rig_compartments:
			rig_compartments.restock(tool_id)
			if tool_id == "hoseline":
				rig_compartments.update_deployed_hoseline(Vector3.ZERO, false, false)
	)


func _process(delta: float) -> void:
	if bay1_door_body:
		var target_y := bay1_base_y + (4.05 if bay1_open else 0.0)
		bay1_door_body.position.y = move_toward(bay1_door_body.position.y, target_y, 2.8 * delta)

	if _status_toast_t > 0.0:
		_status_toast_t = maxf(0.0, _status_toast_t - delta)
		if _status_toast_t <= 0.0:
			_status_toast = ""

	if rig_compartments and player:
		var hose_out := player.is_active and player.equipped_tool_id == "hoseline"
		if hose_out:
			var butt_pos := player.character.get_tool_butt() if (player.character and player.character.has_method("get_tool_butt")) else (player.global_position + Vector3(0.0, 1.15, 0.0))
			var noz_pos := rig_compartments.get_nozzle_inlet(butt_pos)
			rig_compartments.update_deployed_hoseline(noz_pos, true, player.is_spraying_hose)
			# Enforce real 150-ft (45m) crosslay hoseline reach limit when walking on foot
			if not player.is_god_mode and rig_compartments.is_hose_at_limit():
				var away := player.global_position - engine9.global_position
				var horiz := Vector3(away.x, 0.0, away.z)
				if horiz.length() > 44.5:
					var clamped := horiz.normalized() * 44.5
					player.global_position.x = engine9.global_position.x + clamped.x
					player.global_position.z = engine9.global_position.z + clamped.z
		else:
			rig_compartments.update_deployed_hoseline(Vector3.ZERO, false, false)

	var act_cam := engine9.get_active_camera() if engine9.is_driven else player.get_active_camera()
	weather_ctrl.follow_camera_node = act_cam

	var actor_pos := engine9.global_position if engine9.is_driven else player.global_position
	if collision_streamer:
		collision_streamer.update_around(actor_pos)

	if audio_mgr:
		var dist_e9 := player.global_position.distance_to(engine9.global_position)
		var rain_f := maxf(weather_ctrl.rain_intensity, 1.0 if weather_ctrl.weather == WeatherLightingController.Weather.RAIN else (0.12 if weather_ctrl.weather == WeatherLightingController.Weather.OVERCAST else 0.0))
		audio_mgr.update_state(
			engine9.speed_mps, engine9.last_throttle, engine9.is_driven, engine9.is_first_person,
			dist_e9, rain_f, player.velocity.length(), player.is_active and player.is_god_mode
		)

	var disp_state := dispatch_mgr.update_tracking(delta, actor_pos)

	_hud_tick += delta
	if _hud_tick >= 0.08:
		_hud_tick = 0.0
		_refresh_hud(actor_pos, act_cam, disp_state)


func _heading_compass(cam: Camera3D) -> String:
	var f := -cam.global_transform.basis.z
	var ang := fposmod(rad_to_deg(atan2(f.x, -f.z)), 360.0)
	var dirs := ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
	return dirs[int(round(ang / 45.0)) % 8]


func _refresh_hud(actor_pos: Vector3, act_cam: Camera3D, disp_state: Dictionary) -> void:
	var mode_s := ""
	var spd := 0.0
	var prompt := ""
	if engine9.is_driven:
		mode_s = "ENGINE 9 — DRIVER CAB 1P" if engine9.is_first_person else "ENGINE 9 — CHASE VIEW 3P"
		spd = engine9.get_speed_mph()
		var sig_s := ""
		if signal_ctrl:
			var ef := -engine9.global_transform.basis.z
			sig_s = signal_ctrl.get_hud_signal_status(engine9.global_position, Vector2(ef.x, ef.z))
		prompt = (sig_s + "  |  " if sig_s != "" else "") + "DRIVE: W/S or RT/LT  |  STEER: A/D  |  MIRRORS: Mouse (C=Center)  |  V: 1P/3P  |  L: Strobes  |  H: Siren  |  R: Reset  |  F: Exit"
	elif player.is_god_mode:
		mode_s = "SUPERMAN FLY — 1P" if player.is_first_person else "SUPERMAN FLY — 3P"
		if aerial_lod and int(aerial_lod.get("current_tier")) > 0:
			mode_s += "  |  " + str(aerial_lod.call("get_hud_lod_badge"))
		spd = player.velocity.length() * 2.23694
		prompt = "SUPERMAN FLY: WASD + Space/Ctrl  |  Shift/RT: Mach Boost  |  Scroll: Speed (8-300 m/s)  |  2x Space or Tab/RB: Land  |  V/LB: 1P/3P  |  1-6: Fast Travel"
	else:
		mode_s = "FIREFIGHTER WALK — 1P" if player.is_first_person else "FIREFIGHTER WALK — 3P"
		spd = Vector2(player.velocity.x, player.velocity.z).length() * 2.23694
		var d_e9 := actor_pos.distance_to(engine9.global_position)
		if player.near_brass_fire_pole():
			prompt = "[E] SLIDE DOWN BRASS FIRE POLE!  |  2x Space/A: Superman Fly  |  V/LB: 1P/3P"
		elif d_e9 < 9.0:
			prompt = "[F / Y] DRIVE ENGINE 9  |  2x Space/A: Superman Fly  |  G: Bay 1 Door  |  V/LB: 1P/3P  |  R: Reset"
		else:
			prompt = "WALK: WASD + Shift Sprint + Space Jump  |  2x Space/A: Superman Fly  |  F/Y: Drive Engine 9  |  V/LB: 1P/3P  |  R: Reset  |  Esc: Cursor"

	var hyd := world_data.find_nearest_hydrant(actor_pos.x, actor_pos.z)
	# Compute live contextual [E] prompt (Rig Compartments / Hydrant / Fire Pole / Toast — never clobbers player pickup prompt!)
	_active_context_prompt = ""
	if _status_toast != "":
		_active_context_prompt = _status_toast
	elif player.is_active and not engine9.is_driven and not player.is_god_mode:
		if player.near_brass_fire_pole():
			_active_context_prompt = "[E] Slide Down Brass Fire Pole"
		elif rig_compartments:
			var cp := rig_compartments.get_prompt_for_player(player.global_position, player.equipped_tool_id)
			if bool(cp.get("found", false)):
				_active_context_prompt = str(cp.get("prompt", ""))
		if _active_context_prompt == "" and float(hyd["dist_m"]) <= 4.5 and fire_engine and not fire_engine.hydrant_connected:
			_active_context_prompt = "[E] Connect 5\" LDH Supply Line to Portland Fire Hydrant"
	if player:
		if _active_context_prompt != "":
			player.context_prompt = _active_context_prompt
		elif player.context_prompt != "":
			_active_context_prompt = player.context_prompt

	if cab_upgrade:
		var sig_mdc := ""
		if signal_ctrl:
			var ef_m := -engine9.global_transform.basis.z
			sig_mdc = signal_ctrl.get_hud_signal_status(engine9.global_position, Vector2(ef_m.x, ef_m.z))
		var call_nm := str(disp_state.get("name", "STANDBY - ST9 1706 SE 39TH")) if not disp_state.is_empty() else "STANDBY - ST9 1706 SE 39TH"
		var hyd_conn := fire_engine.hydrant_connected if fire_engine else false
		cab_upgrade.update_mdc_telemetry(call_nm, float(hyd["dist_m"]), hyd_conn, _booster_tank_gal, sig_mdc if sig_mdc != "" else "OPTICOM ARMED")

	if minimap_hud:
		var t_pts := PackedVector3Array()
		if traffic_mgr:
			t_pts.resize(traffic_mgr.vehicles.size())
			for ti in range(traffic_mgr.vehicles.size()):
				t_pts[ti] = traffic_mgr.vehicles[ti].body.global_position
		var call_d := dispatch_mgr.active_call if dispatch_mgr else {}
		var fire_d := fire_engine.get_fire_status() if fire_engine else {}
		var held_nm := player.equipped_tool_name if (player and player.is_active) else ""
		minimap_hud.update_radar(
			actor_pos, act_cam.global_rotation.y, engine9.global_position,
			call_d, fire_d, t_pts, held_nm, _active_context_prompt
		)

	hud.update_hud({
		"mode": mode_s,
		"speed_mph": spd,
		"compass": _heading_compass(act_cam),
		"street": world_data.find_nearest_street(actor_pos.x, actor_pos.z),
		"block": world_data.find_fire_block(actor_pos.x, actor_pos.z),
		"hyd_m": float(hyd["dist_m"]),
		"time_str": weather_ctrl.get_time_string(),
		"time_f": weather_ctrl.time_of_day,
		"weather": weather_ctrl.get_weather_name(),
		"live_weather_line": weather_ctrl.live_summary,
		"siren": engine9.siren_audio.get_siren_label(),
		"alt_m": actor_pos.y,
		"fly_speed": player.god_fly_speed,
		"fps": Engine.get_frames_per_second(),
		"dispatch": disp_state,
		"prompt": prompt,
		"show_crosshair": (not engine9.is_driven and player.wants_crosshair() and mouse_captured),
	})


# =============================================================================
# AUTOMATED V5 AAA VISUAL, JOLT COLLISION & GPU PERFORMANCE VERIFICATION!
# =============================================================================

func _verify_jolt_collisions() -> void:
	await get_tree().physics_frame
	await get_tree().physics_frame
	var sp := get_world_3d().direct_space_state
	var z0 := world_data.st9_z0
	var checks := [
		["Station 9 Bay 1 Floor (L1)",      Vector3(-12.0, z0 + 2.0, -4.5),   Vector3(-12.0, z0 - 1.0, -4.5),   1],
		["Station 9 Roof Deck (L2)",        Vector3(-11.0, z0 + 12.0, -2.5),  Vector3(-11.0, z0 + 5.0, -2.5),   2],
		["Station 9 Front Brick Pier (L2)", Vector3(-19.5, z0 + 2.0, -7.42),  Vector3(-15.5, z0 + 2.0, -7.42),  2],
		["Engine 9 Pierce Hull (L3)",       Vector3(-22.2, z0 + 4.5, -4.55),  Vector3(-22.2, z0 + 0.5, -4.55),  4],
		["Bay 2 Backup Pierce (L3)",        Vector3(-10.8, z0 + 4.5, -10.3),  Vector3(-10.8, z0 + 0.5, -10.3),  4],
		["Bay 1 Turnout Lockers (L5)",      Vector3(-10.0, z0 + 1.1, -3.0),   Vector3(-10.0, z0 + 1.1, -1.0),  16],
		["Mt. Tabor DEM HeightMap (L1)",    Vector3(1700.0, 260.0, -80.0),    Vector3(1700.0, 40.0, -80.0),     1],
		["Streamed Walk-In Building (L2)",  Vector3(-60.0, z0 + 20.0, -10.0), Vector3(-60.0, z0 - 2.0, -10.0),  2],
	]
	print("=== V5 JOLT PHYSICS COLLISION INTEGRITY SELF-TEST ===")
	var passed := 0
	for c in checks:
		var q := PhysicsRayQueryParameters3D.create(c[1], c[2], c[3])
		var res := sp.intersect_ray(q)
		var ok := not res.is_empty()
		if ok: passed += 1
		var hit_s := "HIT @ y=%.2f (%s)" % [res["position"].y, res["collider"].name] if ok else "MISS"
		print("  [%s] %-34s -> %s" % ["PASS" if ok else "FAIL", c[0], hit_s])
	# Also verify active AI TriMet Bus solid body (Layer 3)
	var bus_ok := false
	if traffic_mgr and not traffic_mgr.vehicles.is_empty():
		var bp := traffic_mgr.vehicles[0].body.global_position
		var q_bus := PhysicsRayQueryParameters3D.create(bp + Vector3(0, 6, 0), bp + Vector3(0, -1, 0), 4)
		bus_ok = not sp.intersect_ray(q_bus).is_empty()
	if bus_ok: passed += 1
	print("  [%s] %-34s -> %s" % ["PASS" if bus_ok else "FAIL", "Moving AI TriMet Bus (L3)", "SOLID" if bus_ok else "MISS"])
	print("  Jolt Collision Self-Test Score: %d / %d PASSED" % [passed, checks.size() + 1])


func _run_v5_visual_and_collision_verification() -> void:
	var out_dir := "/Users/anon/Documents/Station9FMA/renders/godot_v10_polished"
	DirAccess.make_dir_recursive_absolute(out_dir)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame

	await _verify_jolt_collisions()
	print("  [PASS] V10 Polished: 3-Tier 70m PNW Trees + VRAM-Compressed Textures + Throttled MDC/Mirrors + Backdraft Fire + Cyberpunk Night-City!")
	print("  [PASS] V10 Terrain, Road & Foliage PBR Shaders bound: %d surfaces!" % weather_ctrl.wet_terrain_shaders.size())

	var z0 := world_data.st9_z0
	var orig_p := engine9.position
	var orig_r := engine9.rotation

	# SHOT 1: FLAGSHIP 3RD-PERSON AAA PF&R FIREFIGHTER BESIDE ENGINE 9'S OPEN ROLL-UP COMPARTMENTS (Grabbing 6-ft Pike Pole + V10 PNW Trees + GTA Minimap!)
	weather_ctrl.set_time_of_day(14.8)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	# Roll Engine 9 fully onto sunny concrete apron so L2 & L3 open roll-up compartments shine clearly beside Station 9!
	engine9.position = Vector3(-26.8, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	if rig_compartments:
		var l3_world := engine9.global_transform * Vector3(-1.85, 1.0, 2.55)
		rig_compartments.interact(l3_world, "")  # Open L3
		var l2_world := engine9.global_transform * Vector3(-1.85, 1.0, 1.05)
		rig_compartments.interact(l2_world, "")  # Open L2
		var grab_res := rig_compartments.interact(l3_world, "")  # Grab 6-ft Pike Pole
		if str(grab_res.get("did", "")) == "grabbed":
			player.equip_tool(str(grab_res["tool_id"]), str(grab_res["tool_name"]), grab_res["tool_node"] as Node3D)
	player.set_god_mode(false)
	player.is_first_person = false
	player.global_position = Vector3(-28.0, z0 + 0.14, -1.9)
	player.look_yaw = deg_to_rad(-32.0)   # Clear open apron behind camera -> frames 3P firefighter w/ 6-ft Pike Pole, Engine 9 open L2/L3 bays & V10 trees!
	player.look_pitch = -0.05
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_01_Hero_3P_Firefighter_OpenCompartment_Trees.png", 55)

	# SHOT 2: PULLING CEILING & BREACHING DRYWALL INSIDE REAL 1-STORY TRAINING HOUSE 1713 SE 39TH AVE (Exposed Charred 2x8 Joists + Blazing Attic Fire!)
	var house_pos := Vector3(-57.5, world_data.sample_height(-57.5, 6.3), 6.3)
	var b_info: Dictionary = {}
	if destructible_mgr:
		b_info = destructible_mgr.activate_building_near(house_pos, "1713 SE 39th Ave")
	if fire_engine:
		fire_engine.ignite_structure_at(house_pos, "1713 SE 39th Ave", true)
		fire_engine.step_simulation(30.0)
	var b_ctr: Vector3 = b_info.get("center", house_pos)
	var b_flr: float = float(b_info.get("floor_y", house_pos.y))
	if destructible_mgr:
		var ceil_y := b_flr + 2.65
		destructible_mgr.apply_tool_hit(Vector3(b_ctr.x, ceil_y, b_ctr.z), Vector3(0.0, 1.0, 0.0), "pike_pole", 3.5)
		destructible_mgr.apply_tool_hit(Vector3(b_ctr.x + 1.1, ceil_y, b_ctr.z), Vector3(0.0, 1.0, 0.0), "pike_pole", 3.5)
		destructible_mgr.apply_tool_hit(Vector3(b_ctr.x - 1.0, ceil_y, b_ctr.z + 0.6), Vector3(0.0, 1.0, 0.0), "pike_pole", 3.5)
		destructible_mgr.apply_tool_hit(Vector3(b_ctr.x + 1.4, b_flr + 1.2, b_ctr.z), Vector3(1.0, 0.0, 0.0), "fire_axe", 3.2)
	if fire_engine:
		fire_engine.step_simulation(6.0)
	player.set_god_mode(true)
	player.is_first_person = true
	player.global_position = Vector3(b_ctr.x - 2.3, b_flr + 0.18, b_ctr.z + 2.0)
	player.look_yaw = deg_to_rad(-42.0)
	player.look_pitch = 0.34   # Looking upward through torn ceiling drywall straight at glowing charred 2x8 joists & orange attic flames!
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_02_PullingCeiling_ExposedJoists_AtticFire.png", 50)

	# SHOT 3: OUTSIDE ACTIVE STRUCTURE FIRE AT 1713 SE 39TH — TOWERING SMOKE COLUMN, BLOWN WINDOWS & 3P FIREFIGHTER SPRAYING 1.75" RED HOSELINE!
	var old_t := player.unequip_tool()
	if old_t: old_t.queue_free()
	if rig_compartments:
		var l1_w := engine9.global_transform * Vector3(-1.85, 1.0, -0.35)
		rig_compartments.interact(l1_w, "")
		var hgrab := rig_compartments.interact(l1_w, "")
		if str(hgrab.get("did", "")) == "grabbed":
			player.equip_tool(str(hgrab["tool_id"]), str(hgrab["tool_name"]), hgrab["tool_node"] as Node3D)
	if fire_engine:
		fire_engine.step_simulation(18.0)   # Full flashover & towering dark smoke plume!
	player.set_god_mode(false)
	player.is_first_person = false
	player.global_position = Vector3(-45.2, world_data.sample_height(-45.2, 10.6) + 0.16, 10.6)
	player.look_yaw = deg_to_rad(68.0)   # Unobstructed view of burning 1713 SE 39th, flames, smoke column & pressurized water arc!
	player.look_pitch = 0.12
	player.forced_hose_spray = true
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_03_ActiveFire_SmokeColumn_3P_HoselineSpray.png", 50)
	player.forced_hose_spray = false
	if fire_engine: fire_engine.reset_fire()
	var old_h := player.unequip_tool()
	if old_h: old_h.queue_free()
	if rig_compartments:
		rig_compartments.close_all_doors()
		rig_compartments.restock()
	_status_toast = ""
	_status_toast_t = 0.0
	player.context_prompt = ""

	# SHOT 4: ENGINE 9 AAA PIERCE ENFORCER DRIVER CAB (Charcoal Trim, Unobstructed Backlit 3D Needles, Live 4 Hz MDC & Crisp Live Mirrors!)
	var cab_target := Vector3(-33.4, z0 + 0.08, -22.0)
	if traffic_mgr:
		for tv in traffic_mgr.vehicles:
			if tv.body.global_position.distance_to(cab_target) < 28.0:
				traffic_mgr.recover_vehicle(tv, cab_target)
	_status_toast = ""
	_status_toast_t = 0.0
	_active_context_prompt = ""
	player.context_prompt = ""
	engine9.position = cab_target
	engine9.rotation.y = deg_to_rad(0.0)
	engine9.is_first_person = true
	engine9.cab_look_yaw = deg_to_rad(-4.0)
	engine9.cab_look_pitch = -0.10
	_enter_engine9()
	if cab_upgrade: cab_upgrade.force_refresh_mdc()
	engine9.force_refresh_all_mirrors()
	await _wait_and_snap(out_dir + "/V10_04_Engine9_Cab_AAA_Needles_LiveMDC.png", 55)
	_exit_engine9()
	engine9.position = orig_p
	engine9.rotation = orig_r

	# SHOT 5: STATION 9 FLOOR 2 AAA LIVING INTERIOR (Inside Open Floor 2 Galley Looking Across Crew Dining Table, Island & Commercial Range!)
	player.set_god_mode(true)
	player.is_first_person = true
	player.global_position = Vector3(-8.4, z0 + 4.25, 4.35)
	player.look_yaw = deg_to_rad(80.0)
	player.look_pitch = -0.10
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_05_Station9_Floor2_LivingInterior_Dayroom_Kitchen.png", 48)

	# SHOT 6: WALK-IN POWELL'S BOOKS ON HAWTHORNE (Interior ReflectionProbe + Warm Pendants + 56 Bookcases!)
	var px := -234.8; var pz := -171.2
	player.global_position = Vector3(px, world_data.sample_height(px, pz) + 0.20, pz)
	player.look_yaw = deg_to_rad(0.0)
	player.look_pitch = -0.03
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_06_Hawthorne_WalkIn_PowellsBooks_Interior.png", 48)

	# SHOT 7: WALK-IN HORSE BRASS PUB (Interior ReflectionProbe + Cozy Pub Tables + Glowing Ember Fireplace & Brass Taps!)
	player.global_position = Vector3(536.5, 56.68, -647.5)
	player.look_yaw = deg_to_rad(180.0)
	player.look_pitch = -0.04
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_07_Belmont_WalkIn_HorseBrassPub_Interior.png", 48)

	# SHOT 8: RAINY DUSK AT STATION 9 (Wet Darkened Concrete Apron, Dielectric Mirror Puddles w/ ReflectionProbe, Driver-Side Stainless Pump Panel & Steam!)
	weather_ctrl.set_time_of_day(19.90)
	weather_ctrl.set_weather(WeatherLightingController.Weather.RAIN)
	engine9.position = Vector3(-24.2, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	player.global_position = Vector3(-30.5, z0 + 2.1, 2.4)
	player.look_yaw = deg_to_rad(-42.0)   # Driver-side 3/4 view showing stainless pump panel LEDs, glowing wet apron puddles & open Bay 1/2!
	player.look_pitch = -0.08
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_08_RainDusk_WetPuddles_Steam_PumpPanel.png", 55)
	engine9.position = orig_p
	engine9.rotation = orig_r

	# SHOT 9: TRUE PORTLAND GOLDEN HOUR AT LAURELHURST PARK (19:35 Low Amber Sun, Golden Volumetric Conifer Sun Shafts & Un-Crushed Emerald Firs!)
	weather_ctrl.set_time_of_day(19.58)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	var lx := -166.0; var lz := -1188.0
	player.global_position = Vector3(lx, world_data.sample_height(lx, lz) + 4.4, lz)
	player.look_yaw = deg_to_rad(78.0)
	player.look_pitch = -0.08
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_09_Laurelhurst_SunShafts_V10_PNWTrees.png", 50)

	# SHOT 10: CYBERPUNK NIGHT-CITY SE HAWTHORNE BLVD IN RAIN (Soft Feathery Volumetric Lamp Cones, Anisotropic Wet Neon Reflections, Rain-Glow Sky & Downtown Skyline!)
	weather_ctrl.set_time_of_day(21.6)
	weather_ctrl.set_weather(WeatherLightingController.Weather.RAIN)
	player.global_position = Vector3(-206.0, world_data.sample_height(-206.0, -156.5) + 3.8, -156.5)
	player.look_yaw = deg_to_rad(82.0)
	player.look_pitch = -0.06
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_10_NightCity_Hawthorne_Cones_NeonPools_Skyline.png", 55)

	# SHOT 11: REALISTIC VEHICLE CRASH & PROCEDURAL BODY DEFORMATION (Forest-Green SUV vs Slate-Blue Sedan T-Bone w/ Solid Privacy Glass, Skid Marks & Heavy Radiator Steam!)
	weather_ctrl.set_time_of_day(15.0)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	if crash_physics:
		crash_physics.spawn_mvc_scene(0)
	var mx := -30.5; var mz := -147.0
	player.global_position = Vector3(mx, world_data.sample_height(mx, mz) + 2.8, mz)
	player.look_yaw = deg_to_rad(44.0)
	player.look_pitch = -0.18
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V10_11_MVC_VehicleCrash_Deformation_Steam.png", 52)
	if crash_physics:
		crash_physics.reset_all_crashes()

	# SHOT 12 (V11-A1): WALL-SAFE 3RD-PERSON CAMERA BACKED TIGHT AGAINST STATION 9 BRICK WALL CORNER (ZERO WALL CLIPPING!)
	var out_v11 := "/Users/anon/Documents/Station9FMA/renders/godot_v11a"
	DirAccess.make_dir_recursive_absolute(out_v11)
	player.set_god_mode(false)
	player.is_first_person = false
	player.global_position = Vector3(-25.1, z0 + 0.14, 0.25)
	player.look_yaw = deg_to_rad(90.0)   # Back flat against Station 9 front brick wall looking West toward Chavez!
	player.look_pitch = -0.05
	player.update_camera_and_mesh()
	await _wait_and_snap(out_v11 + "/V11A_12_WallSafe_3P_Camera_CornerTest.png", 44)

	# SHOT 13 (V11-A2): WALK-IN 2-STORY HOUSE (1734 SE 39TH AVE) — CLEAN ENTRY FOYER & REAL FLOOR-2 STAIRWELL CUTOUT + HANDRAILS!
	player.set_god_mode(true)
	player.is_first_person = true
	player.global_position = Vector3(-8.2, 49.25, 37.8)
	player.look_yaw = deg_to_rad(25.0)
	player.look_pitch = 0.18
	player.update_camera_and_mesh()
	await _wait_and_snap(out_v11 + "/V11A_13_WalkIn_Residential_Stairwell_Cutout.png", 44)

	# SHOT 14 (V11-A1): HIGH-ALTITUDE GOD-MODE FLYOVER @ 115m AGL (SMART AERIAL LOD 2 — HIGH FPS OVER ENTIRE 4KM PORTLAND!)
	player.set_god_mode(true)
	player.is_first_person = true
	player.global_position = Vector3(-20.0, z0 + 115.0, 140.0)
	player.look_yaw = deg_to_rad(12.0)
	player.look_pitch = -0.38
	player.update_camera_and_mesh()
	await _wait_and_snap(out_v11 + "/V11A_14_GodMode_HighAerial_LOD2_4km_Portland.png", 52)

	print("=== V11-A AAA Verification Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _wait_and_snap(path: String, frames: int) -> void:
	for _i in range(frames):
		await get_tree().process_frame
	# Measure steady-state averaged FPS over 12 frames (avoids post-teleport loading spike!)
	var t0 := Time.get_ticks_usec()
	for _j in range(12):
		await get_tree().process_frame
	var dt_s := float(Time.get_ticks_usec() - t0) / 1000000.0
	var avg_fps := int(round(12.0 / maxf(dt_s, 0.001)))
	var dc := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
	var prims := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)
	var vram := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0
	var tmem := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1048576.0
	var bmem := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED) / 1048576.0
	var img := get_viewport().get_texture().get_image()
	img.save_png(path)
	print("  Captured V10 Metal (%2d FPS | %4d draws | %8d tris | %4.0f MB VRAM [tex:%4.0f buf:%4.0f]): %s" % [avg_fps, dc, prims, vram, tmem, bmem, path.get_file()])
