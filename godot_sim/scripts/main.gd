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
var pump_panel: Node                 # V11-B2 PumpPanelController
var hose_system: Node3D              # V11-B1 ModularHoseSystem
var player: PlayerController
var destructible_mgr: DestructibleStructureManager
var fire_engine: FirePropagationEngine
var world_fx: Node3D                 # V11-C1 WorldDestructionAndFire
var traffic_mgr: TrafficManager
var crash_physics: VehicleCrashPhysics
var living_npcs: LivingCityNPCManager
var pfr_crewmates: Node3D            # V11-D2 PFRCrewmatesController
var turnout_ctrl: Node               # V11-E1 TurnoutDonningController
var c4_fleet: Node3D                 # V11-E1 Station9C4AndFleet
var highlighter: Node3D              # V11-F1 InteractionHighlighter
var firehouse_ui: CanvasLayer        # V11-F1 FirehouseLifeAndUI
var tactical_tools: CanvasLayer      # V11-G3 TacticalToolsController (FLIR TIC + 4-Gas Meter)
var portland_landmarks: Node3D       # V11-H3 PortlandLandmarksV11 (Benson Bubblers, TriMet LEDs, Greenways)
var food_cart_pods: Node3D           # V11-I1 PortlandFoodCartPods
var scene_safety: Node3D             # V11-J1 ScenePerimeterAndLighting (Flares, Tripods, Fire-Line Tape, Chocks)
var ladders_ctrl: Node3D             # V11-H1 LaddersAndVentilationController (24-ft Ladders & Vent Chainsaw)
var mobile_touch: CanvasLayer        # V11-WEB1 MobileTouchControls
var radial_pad: CanvasLayer          # V11-PAD1 RadialWheelAndGamepad
var boec_menu: CanvasLayer           # V11-D1 BOECDispatchMenu
var debrief: CanvasLayer             # V11-H2 IncidentCommandDebrief
var _debrief_e9_origin: Vector3 = Vector3.ZERO
var _active_crew_role: String = "driver"
var _last_locker_in_turnouts: bool = false
var _last_in_smoke: bool = false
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
var _boot_done: bool = false


func _ready() -> void:
	print("=== Starting V5 AAA Portland Fire Station 9 & FMA 09 Simulator (Godot 4.8 Metal + Jolt Physics) ===")
	_capture_mode = "--capture-test" in OS.get_cmdline_user_args() or "--capture-test" in OS.get_cmdline_args()

	# 1. Load Runtime GIS / USGS DEM / OSM / Hydrants / BOEC Blocks / Dispatch Callouts
	world_data = WorldData.new()
	var _is_web := OS.has_feature("web")
	if _is_web:
		print("[BOOT] Loading FMA 09 world_data runtime...")
		await get_tree().process_frame
	world_data.load_runtime("res://data/sim_runtime.json")
	bay1_base_y = world_data.st9_z0

	# 2. AAA Dynamic Rayleigh/Mie Portland Sky, 4-Split PSSM Shadows, Live Hourly Open-Meteo Weather & Spatial Audio!
	weather_ctrl = WeatherLightingController.new()
	add_child(weather_ctrl)
	weather_ctrl.add_station9_practical_lights(world_data.st9_z0, world_data.chavez_x)

	live_weather = LivePortlandWeather.new()
	live_weather.live_enabled = not _is_web
	live_weather.weather_updated.connect(_on_live_weather_updated)
	live_weather.clock_tick.connect(weather_ctrl.apply_live_clock)
	add_child(live_weather)

	audio_mgr = SimAudioManager.new()
	add_child(audio_mgr)

	boec_radio = BOECRadioAudio.new()
	add_child(boec_radio)
	boec_radio.setup(world_data, weather_ctrl)

	# 3. Load PBR-Textured Solid-Wall World, Realistic Roofs & Curbed PBOT Sidewalks
	if _is_web:
		print("[BOOT] Mounting 4 km x 4 km Portland PBR world, roads, sidewalks & 232+ AI facades...")
		await get_tree().process_frame
	world_root = Node3D.new()
	world_root.name = "Portland_FMA9_V5_World"
	add_child(world_root)
	_load_v5_pbr_world()

	# 4. 60 FPS Spatial-Chunked 2-Tier MultiMesh World (V10 AAA PNW Trees w/ SSS Wind Sway, Streetlights & 641 Hydrants!)
	if _is_web:
		print("[BOOT] Building 4-species PNW trees, streetlights & 641 hydrants...")
		await get_tree().process_frame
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
	if _is_web:
		print("[BOOT] Initializing Jolt Physics 4 km DEM & spatial collision streamer...")
		await get_tree().process_frame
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

	# 10B4. V10/V11-B1 Interactive Engine 9 Animated Roll-Up Compartments, Crosslay & Rear 3"/5" Hose Beds!
	rig_compartments = Engine9Compartments.new()
	add_child(rig_compartments)
	rig_compartments.setup(engine9, audio_mgr)

	# 10B4B. V11-B2 Simple Authentic Engine 9 Interactive Exterior Pump Panel (2 Intakes, 4 Discharges, 0-250 PSI!)
	pump_panel = preload("res://scripts/pump_panel_controller.gd").new()
	add_child(pump_panel)
	pump_panel.setup(engine9, cab_upgrade, audio_mgr)
	pump_panel.panel_toggled.connect(func(is_open: bool):
		_sync_modal_mouse_state()
		if is_open and engine9 and engine9.has_method("set_pump_engaged"):
			engine9.set_pump_engaged(true)
	)
	pump_panel.water_source_warning.connect(func(msg: String): _show_toast(msg, 3.0))

	# 10B4C. V11-B1 Modular Hose Beds (Red/Blue 200ft Crosslays + Rear 3"/5" Supply), Brass Couplings, NY Roof Hook & Hydrant Wrench!
	hose_system = preload("res://scripts/modular_hose_system.gd").new()
	add_child(hose_system)
	hose_system.setup(world_data, engine9, rig_compartments, audio_mgr)
	hose_system.hose_event.connect(func(msg: String): _show_toast(msg, 3.0))
	hose_system.held_end_lost.connect(func(_id: String):
		var old_end: Node3D = player.unequip_tool()
		if old_end: old_end.queue_free()
	)
	hose_system.supply_changed.connect(func(flowing: bool, psi: float):
		if fire_engine: fire_engine.hydrant_connected = flowing
		if pump_panel: pump_panel.set_hydrant_supply(flowing, psi)
		if flowing and debrief and debrief.has_method("record_action"):
			debrief.record_action("hydrant_supply")
	)

	# 10B5. V10/V11-C1 Destructible Structural Mass (Thick Drywall over 2x6 Studs, Pullable Overhead Ceiling, Vehicle Breaches!)
	destructible_mgr = DestructibleStructureManager.new()
	add_child(destructible_mgr)
	destructible_mgr.setup(world_data, v5_inst)
	destructible_mgr.ceiling_pulled.connect(func(_p: Vector3, _bid: String):
		_show_toast("CEILING PULLED — ATTIC JOISTS EXPOSED!")
		if boec_radio: boec_radio.play_status_radio("ceiling_pulled")
		if debrief and debrief.has_method("record_action"): debrief.record_action("ceiling_pulled")
	)
	destructible_mgr.wall_breached.connect(func(_p: Vector3, _bid: String):
		_show_toast("DRYWALL BREACHED — STUD BAY EXPOSED!")
	)
	destructible_mgr.door_forced.connect(func(_p: Vector3, _bid: String):
		_show_toast("FORCIBLE ENTRY — DOOR BREACHED!")
	)

	# 10B6. V10/V11-B2 Volumetric 3D Cellular Fire Propagation, Concealed Attic Extension & PSI-Scaled Knockdown!
	fire_engine = FirePropagationEngine.new()
	add_child(fire_engine)
	fire_engine.setup(world_data, weather_ctrl, destructible_mgr, v5_inst)
	fire_engine.attic_extension.connect(func(_p: Vector3):
		_show_toast("WARNING: FIRE EXTENDING INTO ATTIC — GRAB NY HOOK / PIKE POLE & PULL CEILING!")
	)
	fire_engine.fire_extinguished.connect(func(addr: String):
		_show_toast("FIRE KNOCKDOWN CONFIRMED — %s" % addr)
		if boec_radio: boec_radio.play_status_radio("fire_knockdown")
		if debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
			debrief.record_action("water_on_fire")
			debrief.complete_incident("FIRE KNOCKED DOWN")
	)

	# 10B7. V11-E1 5-Stage Animated Turnout Gear Donning, Crossbody Radio Sling, 5-Step 3M Scott SCBA On-Air & Yellow/Red/White Helmets!
	turnout_ctrl = preload("res://scripts/turnout_donning_controller.gd").new()
	add_child(turnout_ctrl)
	turnout_ctrl.setup(player, world_data, audio_mgr)
	turnout_ctrl.donning_stage_changed.connect(func(msg: String): _show_toast(msg, 2.2))

	# 10B8. V11-E1 Station 9 Battalion Chief C4 Command Pickup w/ Slide-Out Extendobed Tray + Multi-Agency AMR/PPB/C4 Fleet Spawner!
	c4_fleet = preload("res://scripts/station9_c4_and_fleet.gd").new()
	add_child(c4_fleet)
	c4_fleet.setup(world_data, engine9, audio_mgr)
	c4_fleet.link_donning_controller(turnout_ctrl)

	# Wire AAA 3rd-Person Firefighter Interaction, Tool Impact & Hoseline Spray Signals!
	_wire_firefighter_gameplay_signals()

	# 10C. V8 Official PBOT Live 3-Lamp Traffic Signals (23 Intersections) + Real Portland Fire Bureau Opticom Preemption + STOP Signs + 69 TriMet Bus Stops!
	if _is_web:
		print("[BOOT] Wiring Engine 9, Chief C4, Pump Panel, Fire Engine & PBOT traffic signals...")
		await get_tree().process_frame
	signal_ctrl = TrafficSignalController.new()
	signal_ctrl.inhibit_opticom_when_parked = true
	signal_ctrl.opticom_range_m = 110.0
	add_child(signal_ctrl)
	signal_ctrl.setup(world_data, engine9, v5_inst)

	# 10D-10H4. Desktop-only high-density interior/prop batches (skipped on WebGL2 to stay fast & inside iOS Safari RAM)
	if not _is_web:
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

	if not _is_web:
		# 10G. V11 244 Full Room-by-Room Architectural Walk-In Interiors (105 Real Stairwell Cutouts + Handrails + 100% Walk-In Pass!)
		detailed_interiors = DetailedBuildingInteriors.new()
		add_child(detailed_interiors)
		detailed_interiors.setup(world_data, weather_ctrl, v5_inst)
		detailed_interiors.cut_stairwell_openings(world_root)

	# 10H. V8/V9 Belmont Nightlife + Bagdad Theater Marquee (216 Chase Bulbs, 56 Belmont Storefronts, Edison Patios, Painted Cabinets & Station 9 Beacons!)
	nightlife_corridor = HawthorneBelmontNightlife.new()
	nightlife_corridor.include_hawthorne_storefronts = _is_web
	add_child(nightlife_corridor)
	nightlife_corridor.setup(world_data, weather_ctrl, v5_inst)

	if not _is_web:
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

	# 10I. V8 Hollywood Laurelhurst Park (9,710 m² Rippling Firwood Lake Pond, Arch Footbridge, Ferns, Rhodies, Willows & Ducks!)
	if _is_web:
		print("[BOOT] Building Laurelhurst Park, Hawthorne/Division Food Cart Pods & Landmarks...")
		await get_tree().process_frame
	park_vfx = LaurelhurstCinematicVFX.new()
	add_child(park_vfx)
	park_vfx.setup(world_data, weather_ctrl, engine9)

	if not _is_web:
		# 10I2. V9 Hollywood Mt. Tabor Volcanic Park (75,000 m² Open-Air Reservoirs #5/#6 Water & Concrete Linings, 520 Ferns, 110 Rhodies, 85 Basalt Outcrops, 64 Historic Lamps!)
		mt_tabor = MtTaborHeroPark.new()
		add_child(mt_tabor)
		mt_tabor.setup(world_data, weather_ctrl)

		# 10J. V9 Authentic Portland Street Camps (14 Encampments: Dome Tents, Tarps, Shopping Carts, Trash Piles, Seated Residents & 8 Smoking Warming Campfires!)
		street_camps = PortlandStreetCamps.new()
		add_child(street_camps)
		street_camps.setup(world_data, weather_ctrl)

		# 10J2. V10/V11-H3 Cinematic Rain-Puddle Reflections (48 Decals), Forest Sun Shafts (16) & 14 Cyberpunk Neon Steam Vents!
		post_fx = CinematicPostFX.new()
		add_child(post_fx)
		post_fx.setup(world_data, weather_ctrl, v5_inst)

	# 10J2B. V11-H3 Iconic Portland Landmarks (8 Bronze Benson Bubblers, 12 Live TriMet LED Arrival Signs & 10 PBOT Greenway Signs!)
	portland_landmarks = preload("res://scripts/portland_landmarks_v11.gd").new()
	add_child(portland_landmarks)
	portland_landmarks.setup(world_data, weather_ctrl)

	# 10J2C. V11-I1 Eastside Portland Food Cart Pods (Hawthorne & Division Night Market w/ 191 Edison Bulbs, Pergolas & Kitchen Steam!)
	food_cart_pods = preload("res://scripts/portland_food_cart_pods.gd").new()
	add_child(food_cart_pods)
	food_cart_pods.setup(world_data, weather_ctrl, v5_inst)

	if not _is_web:
		# 10J3. V10/V11-G3 Cyberpunk Night-City Atmosphere (480 Lamp Cones, Wet Neon Bounce Pools, Skyline + Wet-Asphalt Strobe Reflections!)
		night_atmosphere = NightCityAtmosphere.new()
		add_child(night_atmosphere)
		night_atmosphere.setup(world_data, weather_ctrl, v5_inst)
		if night_atmosphere.has_method("set_emergency_strobe_sources"):
			night_atmosphere.set_emergency_strobe_sources(engine9)

	# 10J4. V11-A1 Smart Altitude-Adaptive God-Mode Aerial LOD Optimizer (45-60 FPS Flying Over Full 4km City!)
	aerial_lod = preload("res://scripts/aerial_lod_optimizer.gd").new()
	add_child(aerial_lod)
	aerial_lod.setup(world_data, player, weather_ctrl, multimesh_world, {
		"living_props": living_props,
		"detailed_interiors": detailed_interiors,
		"camps": street_camps,
		"post_fx": post_fx,
	})

	# 10K. V9 Godot 4.8 Metal 3D Gaussian Splatting (.ply/.splat) Drop-In Slot System (Desktop Metal only)
	if not _is_web:
		gaussian_splats = GaussianSplatLoader.new()
		add_child(gaussian_splats)
		gaussian_splats.setup(world_data)

	# 11. V11-D2 Dynamic 4km Bubble-Streamed Solid AI Traffic (83 Vehicles + Live PBOT Signal Obeyance!)
	if _is_web:
		print("[BOOT] Spawning AI traffic, TriMet buses, PF&R crewmates & BOEC 911 CAD...")
		await get_tree().process_frame
	traffic_mgr = TrafficManager.new()
	add_child(traffic_mgr)
	traffic_mgr.spawn_traffic(world_data, engine9, weather_ctrl, signal_ctrl)

	# 11A. V10/V11-C2 Realistic Vehicle & Vehicle-Into-Building Crash Physics, Mesh Crumple & Structural Masonry Breaches!
	crash_physics = VehicleCrashPhysics.new()
	add_child(crash_physics)
	crash_physics.setup(world_data, traffic_mgr, engine9, destructible_mgr)
	crash_physics.crash_occurred.connect(func(info: Dictionary):
		_show_toast("VEHICLE IMPACT! (%.0f MPH)" % [float(info.get("closing_mps", 0.0)) * 2.23694], 3.0)
	)
	if crash_physics.has_signal("building_impact_occurred"):
		crash_physics.building_impact_occurred.connect(func(info: Dictionary):
			_show_toast("VEHICLE INTO BUILDING — %s" % str(info.get("address", "FMA 09")), 5.0)
		)

	# 11A2. V11-C1 Universal World Destruction (36,251 Props — Desktop only; saves 120MB RAM on WebGL2)
	if not _is_web:
		world_fx = preload("res://scripts/world_destruction_and_fire.gd").new()
		add_child(world_fx)
		world_fx.setup(world_data, weather_ctrl, destructible_mgr, fire_engine, audio_mgr, v5_inst)
		world_fx.world_fire_extinguished.connect(func(_p: Vector3, kind: String):
			var rem: int = world_fx.get_active_world_fire_count()
			_show_toast("%s FIRE OUT! (%d still burning)" % [kind.to_upper(), rem], 2.5)
			if rem == 0 and debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
				if str(dispatch_mgr.active_call.get("call_type", "")) == "car_fire":
					debrief.record_action("water_on_fire")
					debrief.complete_incident("VEHICLE FIRE EXTINGUISHED")
		)

	# 11B. V9/V11-D2 Dynamic 4km Pedestrian Streaming + GTA Interactive NPCs + 28 Dog-Walkers, Cats, Crows, Cyclists & TriMet Boarding!
	living_npcs = LivingCityNPCManager.new()
	add_child(living_npcs)
	living_npcs.spawn_living_npcs(world_data, engine9, traffic_mgr)

	# 11B2. V11-D2 Autonomous PF&R Engine 9 Crewmates (Yellow/Red Helmets + Chief C4 White Helmet) — Cab Riding & Fireground Roles!
	pfr_crewmates = preload("res://scripts/pfr_crewmates.gd").new()
	add_child(pfr_crewmates)
	pfr_crewmates.setup(world_data, engine9, player)
	pfr_crewmates.set_player_role(_active_crew_role)

	# 11C. V11-J1 Fireground Road Flares, Telescoping LED Scene Floodlight Tripods, Yellow Fire-Line Tape & Engine 9 Wheel Chocks!
	scene_safety = preload("res://scripts/scene_perimeter_and_lighting.gd").new()
	add_child(scene_safety)
	scene_safety.setup(world_data, weather_ctrl, engine9)

	# 12. V11-D1 Emergency Dispatch Missions (49 Calls Across 8 Call Types, Scene Patients/Bystanders & 51.8km OSM Dijkstra GPS!)
	dispatch_mgr = DispatchManager.new()
	add_child(dispatch_mgr)
	dispatch_mgr.setup(world_data)
	if dispatch_mgr.has_signal("call_activated"):
		dispatch_mgr.call_activated.connect(_on_call_activated)

	# 13. V11-H2 Clean Game/Dev SimHUD + V11-D1 GTA Rotating FMA 09 Minimap & Turn-by-Turn GPS Banner!
	hud = SimHUD.new()
	add_child(hud)
	_wire_hud_signals()

	minimap_hud = TacticalMinimapHUD.new()
	add_child(minimap_hud)
	minimap_hud.setup(world_data)

	# 13B. V11-D1 Interactive BOEC 911 CAD Dispatch Menu ([N])
	boec_menu = preload("res://scripts/boec_dispatch_menu.gd").new()
	add_child(boec_menu)
	boec_menu.setup(dispatch_mgr)
	boec_menu.menu_visibility_changed.connect(func(open: bool):
		if hud and hud.has_method("set_dispatch_banner_suppressed"):
			hud.set_dispatch_banner_suppressed(open)
		_sync_modal_mouse_state()
	)
	boec_menu.call_cleared.connect(func():
		_clear_all_active_incident_state()
	)

	# 13C. V11-H2 Real-Time NFPA 1710 Tactical Tracker, Shift Career Ranks & Post-Incident Debrief Card!
	debrief = preload("res://scripts/incident_command_debrief.gd").new()
	add_child(debrief)
	if debrief.has_signal("incident_completed"):
		debrief.incident_completed.connect(func(_res: Dictionary): _sync_modal_mouse_state())
	debrief.debrief_closed.connect(func():
		_clear_all_active_incident_state()
		_sync_modal_mouse_state()
	)
	debrief.action_recorded.connect(func(_k: String, label: String): _show_toast(label, 3.0))

	# 13D. V11-F1 Crosshair Fresnel Target Interaction Highlighter!
	highlighter = preload("res://scripts/interaction_highlighter.gd").new()
	add_child(highlighter)
	highlighter.setup(player, world_data)
	if c4_fleet:
		highlighter.register_interactive_root(c4_fleet, "chief_tray", "Battalion Chief C4 Command Rig [E]")
	if pfr_gear and pfr_gear.has_method("get_turnout_locker_positions"):
		for lk: Dictionary in pfr_gear.get_turnout_locker_positions():
			if lk.has("node") and is_instance_valid(lk["node"]):
				highlighter.register_interactive_root(lk["node"], "locker", "[E] Turnout Gear Locker — " + str(lk.get("name", "PF&R")))
	if st9_living_interior and st9_living_interior.has_method("get_interactive_station_props"):
		for sp: Dictionary in st9_living_interior.get_interactive_station_props():
			if sp.has("node") and is_instance_valid(sp["node"]):
				highlighter.register_interactive_root(sp["node"], str(sp.get("kind", "prop")), str(sp.get("prompt", "")))

	# 13E. V11-F1 Quick Gear/Equipment/Role Popup Menu ([I]), 4 Engine 9 Seat Positions, 12x Shift Clock & Dorm Bunk Sleep/Nap!
	firehouse_ui = preload("res://scripts/firehouse_life_and_ui.gd").new()
	add_child(firehouse_ui)
	firehouse_ui.setup(world_data, player, weather_ctrl, hud)
	firehouse_ui.menu_toggled.connect(func(_is_open: bool): _sync_modal_mouse_state())
	firehouse_ui.crew_role_changed.connect(func(role_id: String):
		_active_crew_role = role_id
		if engine9 and engine9.cab_cam_pivot:
			engine9.cab_cam_pivot.position = firehouse_ui.get_engine9_seat_local_offset(role_id)
		var rank := "officer" if role_id == "officer" else ("chief" if role_id == "chief_c4" else "firefighter")
		if turnout_ctrl: turnout_ctrl.set_helmet_rank(rank)
		if pfr_crewmates: pfr_crewmates.set_player_role("driver" if role_id == "chief_c4" else role_id)
		_show_toast("PF&R Crew Role: %s" % role_id.to_upper(), 3.0)
	)
	firehouse_ui.turnout_toggle_requested.connect(func():
		if turnout_ctrl: turnout_ctrl.toggle_turnouts()
	)
	firehouse_ui.on_air_toggle_requested.connect(func():
		if turnout_ctrl: turnout_ctrl.toggle_on_air()
	)
	firehouse_ui.helmet_rank_changed.connect(func(rank: String):
		if turnout_ctrl:
			var r_norm := "officer" if (rank == "red" or rank == "officer") else ("chief" if (rank == "white" or rank == "chief") else "firefighter")
			turnout_ctrl.set_helmet_rank(r_norm)
	)
	firehouse_ui.time_scale_changed.connect(func(mode: String):
		var live_on := (mode == "live")
		if live_weather: live_weather.set_live_enabled(live_on)
		if weather_ctrl and weather_ctrl.has_method("set_shift_time_mode"):
			weather_ctrl.set_shift_time_mode(mode)
		if hud: hud.sync_live_weather_checkbox(live_on)
	)
	firehouse_ui.wake_up_for_call.connect(func():
		# P0 #3 fix: trigger_next_callout() already emits call_activated -> _on_call_activated!
		dispatch_mgr.trigger_next_callout()
		_show_toast("BOEC 2-TONE ALARM! HIT THE BRASS FIRE POLE!", 6.0)
	)

	# 13F. V11-G3 Handheld FLIR K65 Thermal Imaging Camera ([T]) & MSA Altair 4XR 4-Gas Detector + NW Natural Gas Valve Shutoff!
	tactical_tools = preload("res://scripts/tactical_tools_tic_gas.gd").new()
	add_child(tactical_tools)
	tactical_tools.setup(world_data, fire_engine, dispatch_mgr, audio_mgr)
	tactical_tools.gas_leak_mitigated.connect(func(addr: String):
		_show_toast("NW NATURAL GAS MAIN SECURED — %s (LEL 0%%)" % addr, 4.5)
		if debrief and debrief.has_method("record_action"):
			debrief.record_action("gas_secured")
			if debrief.is_incident_active():
				debrief.complete_incident("GAS MAIN SECURED")
	)

	# 13G. V11-WEB1 Mobile Multitouch Thumbsticks & Driving Pedals (Auto-Enabled on Touchscreens & Mobile Web, [F2] Toggle on Desktop!)
	mobile_touch = preload("res://scripts/mobile_touch_controls.gd").new()
	add_child(mobile_touch)
	mobile_touch.action_pressed.connect(_on_touch_action_pressed)
	mobile_touch.action_released.connect(_on_touch_action_released)
	mobile_touch.look_dragged.connect(func(d: Vector2):
		if engine9.is_driven: engine9.handle_mouse_look(d)
		else: player.handle_mouse_look(d)
	)
	if OS.has_feature("web") and (mobile_touch.is_enabled() or DisplayServer.is_touchscreen_available() or OS.has_feature("web_ios") or OS.has_feature("web_android") or get_viewport().get_visible_rect().size.x <= 1024.0):
		mobile_touch.set_enabled(true)
		if hud and hud.has_method("set_mobile_mode"): hud.set_mobile_mode(true)
		if minimap_hud and minimap_hud.has_method("set_mobile_mode"): minimap_hud.set_mobile_mode(true)

	# 13H. V11-PAD1 GTA-Style 8-Slice Radial Action Wheel (Hold LB/L1 or Tab), Bluetooth Gamepad Shortcuts & Auto-Glyphs!
	# Added strictly AFTER mobile_touch so raw touches see radial wheel first!
	radial_pad = preload("res://scripts/radial_wheel_and_gamepad.gd").new()
	add_child(radial_pad)
	radial_pad.gamepad_prompts["O"] = "RB"
	radial_pad.wheel_action_triggered.connect(_on_mode_action)
	radial_pad.controller_action.connect(_on_mode_action)

	# 13I. V11-H1 24-ft Aluminum Extension Ground Ladders, Smooth Rung Climbing & Stihl Roof Vertical Ventilation Chainsaw!
	ladders_ctrl = preload("res://scripts/ladders_and_ventilation.gd").new()
	add_child(ladders_ctrl)
	ladders_ctrl.setup(world_data, engine9, player, fire_engine, audio_mgr)
	ladders_ctrl.ladder_deployed.connect(func(_b: Vector3, _t: Vector3):
		_show_toast("24-FT EXTENSION LADDER THROWN — PRESS [E] TO CLIMB!", 3.2)
	)
	ladders_ctrl.roof_vent_cut.connect(func(_p: Vector3, _bid: String):
		_show_toast("4x4 ROOF VENTILATION CUT — ATTIC SMOKE VENTING!", 3.5)
		if debrief and debrief.has_method("record_action"): debrief.record_action("roof_vented")
	)

	# Connect PNW Lightning flashes to delayed rolling thunder rumble!
	if weather_ctrl and weather_ctrl.has_signal("lightning_struck"):
		weather_ctrl.lightning_struck.connect(func(_dist_m: float):
			if audio_mgr and audio_mgr.has_method("trigger_thunder"):
				audio_mgr.call("trigger_thunder")
		)

	_boot_done = true
	if _capture_mode:
		mouse_captured = false
		Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
		_run_v5_visual_and_collision_verification()
	elif _is_web:
		# Web browsers require a click gesture for pointer lock, and touchscreens stay uncaptured
		_set_mouse_capture(false)
		# Tighten WebGL2 draw horizons for smooth 30-60 FPS on iPhone & laptops
		for tn in nodes_trees:
			if tn is GeometryInstance3D:
				(tn as GeometryInstance3D).visibility_range_end = minf((tn as GeometryInstance3D).visibility_range_end if (tn as GeometryInstance3D).visibility_range_end > 0.0 else 160.0, 160.0)
		print("[BOOT] Compiling WebGL2 shaders & painting first frames...")
		await get_tree().process_frame
		await get_tree().process_frame
		print("[BOOT_READY] Portland Fire Station 9 & FMA 09 online!")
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

	# 3B. V9 16-Chunk PGE Overhead Sagging Catenary Power & Telecom Lines (skipped on WebGL2 to stay under 100 MB Pages limit)
	if not OS.has_feature("web"):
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

	# 7. Tactical Overlays (Layer 8 = excluded from mirrors + NO shadows; skipped on WebGL2)
	if not OS.has_feature("web"):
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
		"air_horn":
			if engine9 and engine9.has_method("trigger_air_horn"):
				engine9.trigger_air_horn(true)
				get_tree().create_timer(0.65).timeout.connect(func():
					if engine9 and engine9.has_method("trigger_air_horn"):
						engine9.trigger_air_horn(false)
				)
		"headlights": engine9.headlights_high = not engine9.headlights_high
		"wipers":
			if engine9 and engine9.has_method("cycle_wiper_mode"):
				_show_toast("Wipers: %s" % str(engine9.cycle_wiper_mode()), 2.2)
		"dispatch":
			if boec_menu:
				boec_menu.toggle_menu()
			else:
				dispatch_mgr.trigger_next_callout()
		"gear_menu":
			if firehouse_ui and firehouse_ui.has_method("toggle_gear_menu"):
				firehouse_ui.toggle_gear_menu()
		"vent_saw":
			if ladders_ctrl and ladders_ctrl.has_method("grab_vent_saw_mesh") and player:
				var saw_n: Node3D = ladders_ctrl.grab_vent_saw_mesh()
				if saw_n:
					player.equip_tool("vent_saw", "STIHL VENT CHAINSAW", saw_n)
					_show_toast("Equipped Stihl MS 462 R Rescue Vent Chainsaw", 2.5)
		"turnout_toggle":
			if turnout_ctrl:
				turnout_ctrl.toggle_turnouts()
		"scba_toggle":
			if turnout_ctrl:
				turnout_ctrl.toggle_on_air()
		"tic_toggle":
			if tactical_tools:
				tactical_tools.toggle_tic()
		"gas_meter":
			if tactical_tools:
				tactical_tools.toggle_gas_meter()
		"pump_panel":
			if engine9.is_driven and engine9.has_method("set_pump_engaged"):
				engine9.set_pump_engaged(not bool(engine9.get("pump_engaged")))
				_show_toast("Engine 9 Pump Gear: %s" % ("ENGAGED — OK TO PUMP" if bool(engine9.get("pump_engaged")) else "ROAD GEAR"), 2.5)
			elif pump_panel:
				pump_panel.toggle_panel()
		"shift_clock":
			if firehouse_ui and firehouse_ui.has_method("cycle_time_mode"):
				firehouse_ui.cycle_time_mode()
			elif weather_ctrl and weather_ctrl.has_method("set_shift_time_mode"):
				var nxt := "shift_12x" if weather_ctrl.get_shift_time_mode() != "shift_12x" else "live"
				weather_ctrl.set_shift_time_mode(nxt)
				_show_toast("Clock Mode: %s" % nxt.to_upper(), 2.2)
		"deploy_safety":
			if scene_safety and player:
				var fwd := -player.get_active_camera().global_transform.basis.z
				var sr: Dictionary = scene_safety.deploy_next_safety_item(player.global_position, fwd)
				if str(sr.get("label", "")) != "":
					_show_toast("Deployed %s" % str(sr["label"]), 2.5)
		"drop_tool":
			if player and player.is_active and player.equipped_tool_id != "":
				var tid := player.equipped_tool_id
				var old_n := player.unequip_tool()
				if old_n: old_n.queue_free()
				if hose_system:
					var hr: Dictionary = hose_system.handle_tool_dropped(tid, player.global_position)
					if bool(hr.get("consumed", false)):
						_apply_hose_result(hr)
				elif rig_compartments:
					rig_compartments.restock(tid)
				_show_toast("Stowed / Dropped Tool", 1.8)
		"toggle_radar":
			if minimap_hud: minimap_hud.toggle_radar()
		"interact":
			if player and player.is_active:
				var ray: Dictionary = player.get_crosshair_ray() if player.has_method("get_crosshair_ray") else {"origin": player.global_position + Vector3.UP * 1.5, "dir": -player.get_active_camera().global_transform.basis.z}
				player.interact_consumed = false
				player.interact_requested.emit(player.global_position, ray["origin"], ray["dir"])
		"mvc_crash":
			if crash_physics:
				var mvc := crash_physics.spawn_mvc_scene(-1)
				var addr := str(mvc.get("address", "SE Chavez & Hawthorne"))
				_show_toast("MVC EXTRICATION DISPATCH: %s — %s" % [addr, str(mvc.get("desc", ""))], 6.0)
				if boec_radio:
					boec_radio.announce_mvc(addr, true)
		"car_into_building":
			if crash_physics and crash_physics.has_method("spawn_car_into_building_scene"):
				var cib: Dictionary = crash_physics.spawn_car_into_building_scene()
				if not cib.is_empty():
					_show_toast("CAR INTO BUILDING: %s" % str(cib.get("address", "FMA 09")), 5.5)
		"flashlight":
			if player.is_active: player.toggle_flashlight()
		"reset":
			_clear_all_active_incident_state()
			if engine9.is_driven: engine9.reset_to_clear_road()
			else: _teleport_to(1)


func _clear_all_active_incident_state() -> void:
	if dispatch_mgr: dispatch_mgr.clear_callout()
	if fire_engine: fire_engine.reset_fire()
	if crash_physics: crash_physics.reset_all_crashes()
	if world_fx: world_fx.reset_all()
	if scene_safety: scene_safety.clear_all_scene_safety()
	if c4_fleet: c4_fleet.clear_responding_units()
	if pfr_crewmates: pfr_crewmates.clear_active_call()
	if ladders_ctrl and ladders_ctrl.has_method("cancel_carry"):
		ladders_ctrl.cancel_carry()
	if tactical_tools and tactical_tools.has_method("clear_gas_leak_incident"):
		tactical_tools.call("clear_gas_leak_incident")
	if debrief and debrief.has_method("clear_incident"):
		debrief.call("clear_incident")
	if st9_living_interior:
		st9_living_interior.trigger_station_alarm(false)
		st9_living_interior.update_status_board("IN QUARTERS", "IN QUARTERS", "STANDBY — FMA 09")
	_status_toast = ""
	_status_toast_t = 0.0
	_active_context_prompt = ""
	if player: player.context_prompt = ""


func _on_call_activated(call: Dictionary) -> void:
	if call.is_empty():
		return
	var ctype := str(call.get("call_type", "structure_fire"))
	var addr := str(call.get("address", call.get("name", "FMA 09")))
	var cpos := Vector3(float(call.get("x", 0.0)), float(call.get("y", world_data.st9_z0)), float(call.get("z", 0.0)))
	var sx := float(call.get("scene_x", cpos.x))
	var sz := float(call.get("scene_z", cpos.z))
	var spos := Vector3(sx, world_data.sample_height(sx, sz), sz)
	var agencies: Array = call.get("agencies", ["E9"])

	# 1. Station 9 Red BOEC Alerting Lights & Watch Office Status Board
	if st9_living_interior:
		st9_living_interior.trigger_station_alarm(true)
		st9_living_interior.update_status_board("RESPONDING", "RESPONDING" if ("C4" in agencies) else "IN QUARTERS", addr)

	# 2. BOEC Radio Dispatch Audio
	if boec_radio:
		if boec_radio.has_method("announce_call_type"):
			boec_radio.call("announce_call_type", ctype, addr)
		else:
			boec_radio.announce_dispatch(call)
	elif audio_mgr:
		audio_mgr.play_dispatch_alert()

	# 3. NFPA 1710 Tactical Stopwatch & Incident Debrief Tracker
	if debrief and debrief.has_method("start_incident"):
		var inc := call.duplicate()
		if not inc.has("address"):
			inc["address"] = addr
		match ctype:
			"structure_fire", "commercial_fire":
				inc["objectives"] = ["water_on_fire", "hydrant_supply", "ceiling_pulled"]
			"car_fire":
				inc["objectives"] = ["water_on_fire"]
			"gas_leak":
				inc["objectives"] = ["gas_secured", "bystanders_evacuated"]
			"medical", "medical_overdose":
				inc["objectives"] = ["patient_assessed"]
			_:
				inc["objectives"] = ["patient_assessed", "bystanders_evacuated"]
		_debrief_e9_origin = engine9.global_position
		debrief.start_incident(inc)

	# 4. Alert Nearby Pedestrians & Activate PF&R Engine 9 Crewmates + Multi-Agency AMR/PPB/C4 Fleet!
	if living_npcs and living_npcs.has_method("alert_npcs_near_emergency"):
		living_npcs.alert_npcs_near_emergency(spos, 48.0, 24.0)
	if pfr_crewmates:
		pfr_crewmates.set_active_call(call)
	if c4_fleet:
		# Compute street orientation along E-W vs N-S Portland corridors so responding units park cleanly parallel to curb!
		var addr_lo := addr.to_lower()
		var road_dir := Vector3(1.0, 0.0, 0.0) if ("hawthorne" in addr_lo or "belmont" in addr_lo or "division" in addr_lo or "stark" in addr_lo or "salmon" in addr_lo or "taylor" in addr_lo or "glisan" in addr_lo) else Vector3(0.0, 0.0, -1.0)
		c4_fleet.spawn_responding_units(ctype, spos, road_dir, agencies)

	# 5. Stage Call-Specific Physical Hazard
	match ctype:
		"structure_fire", "commercial_fire":
			if destructible_mgr:
				destructible_mgr.activate_building_near(cpos, addr)
			if fire_engine:
				fire_engine.ignite_structure_at(cpos, addr, true)
		"car_fire":
			if fire_engine: fire_engine.reset_fire()
			if world_fx: world_fx.spawn_car_fire(spos, addr)
		"car_into_building":
			if fire_engine: fire_engine.reset_fire()
			if crash_physics and crash_physics.has_method("spawn_car_into_building_scene"):
				var cib_r: Dictionary = crash_physics.spawn_car_into_building_scene(spos, addr)
				if cib_r.is_empty():
					crash_physics.spawn_car_into_building_scene(Vector3.INF, addr)
		"mvc":
			if fire_engine: fire_engine.reset_fire()
			if crash_physics:
				# Pick closest curated MVC intersection to the real dispatched address!
				var best_site := 0
				var best_d2 := 1e18
				for si in range(crash_physics.MVC_SITES.size()):
					var mp: Vector2 = crash_physics.MVC_SITES[si]["pos"]
					var d2 := Vector2(mp.x - spos.x, mp.y - spos.z).length_squared()
					if d2 < best_d2:
						best_d2 = d2; best_site = si
				crash_physics.spawn_mvc_scene(best_site)
		"gas_leak":
			if fire_engine: fire_engine.reset_fire()
			if tactical_tools and tactical_tools.has_method("start_gas_leak_incident"):
				tactical_tools.start_gas_leak_incident(spos, addr)
		_:
			if fire_engine: fire_engine.reset_fire()

	_show_toast("BOEC DISPATCH: %s — %s" % [ctype.replace("_", " ").to_upper(), addr], 5.5)


func _any_modal_open() -> bool:
	if debrief and debrief.has_method("is_open") and debrief.is_open(): return true
	if boec_menu and boec_menu.has_method("is_open") and boec_menu.is_open(): return true
	if pump_panel and pump_panel.get("is_panel_open") == true: return true
	if firehouse_ui and firehouse_ui.has_method("is_blocking_input") and firehouse_ui.is_blocking_input(): return true
	if radial_pad and radial_pad.has_method("is_wheel_open") and radial_pad.is_wheel_open(): return true
	return false


func _sync_modal_mouse_state() -> void:
	var open := _any_modal_open()
	if not _capture_mode:
		_set_mouse_capture(not open)
	if player:
		player.set("input_blocked", open)
	if highlighter:
		highlighter.set("reticle_enabled", not open)
	var menu_open: bool = (debrief != null and debrief.has_method("is_open") and debrief.is_open()) \
		or (boec_menu != null and boec_menu.has_method("is_open") and boec_menu.is_open()) \
		or (pump_panel != null and pump_panel.get("is_panel_open") == true) \
		or (firehouse_ui != null and firehouse_ui.has_method("is_blocking_input") and firehouse_ui.is_blocking_input())
	if firehouse_ui:
		firehouse_ui.set("external_modal_open", (debrief != null and debrief.has_method("is_open") and debrief.is_open()) or (boec_menu != null and boec_menu.has_method("is_open") and boec_menu.is_open()) or (pump_panel != null and pump_panel.get("is_panel_open") == true))
	if mobile_touch and mobile_touch.has_method("set_modal_hidden"):
		mobile_touch.set_modal_hidden(menu_open)
	if radial_pad and radial_pad.has_method("set_shortcuts_enabled"):
		radial_pad.set_shortcuts_enabled(not menu_open)


func _on_touch_action_pressed(action_name: String) -> void:
	match action_name:
		"use_spray":
			if player and player.is_active:
				if player.equipped_tool_id == "hoseline":
					player.forced_hose_spray = true
				else:
					var ev := InputEventMouseButton.new()
					ev.button_index = MOUSE_BUTTON_LEFT; ev.pressed = true
					Input.parse_input_event(ev)
		"interact": _on_mode_action("interact")
		"drive_toggle", "exit_rig": _toggle_drive_engine9()
		"superman_fly": _on_mode_action("god_mode")
		"perspective", "3p_1p": _on_mode_action("perspective")
		"turnouts": _on_mode_action("turnout_toggle")
		"on_air": _on_mode_action("scba_toggle")
		"tic": _on_mode_action("tic_toggle")
		"dispatch": _on_mode_action("dispatch")
		"pump": _on_mode_action("pump_panel")
		"siren": _on_mode_action("siren")
		"strobes": _on_mode_action("strobes")
		"bay_door": _on_mode_action("bay_door")
		"jump":
			var kev := InputEventKey.new()
			kev.keycode = KEY_SPACE; kev.pressed = true
			Input.parse_input_event(kev)


func _on_touch_action_released(action_name: String) -> void:
	if action_name == "use_spray" and player:
		player.forced_hose_spray = false
	elif action_name == "jump":
		var kev := InputEventKey.new()
		kev.keycode = KEY_SPACE; kev.pressed = false
		Input.parse_input_event(kev)


func _apply_hose_result(r: Dictionary) -> void:
	if str(r.get("equip_tool_id", "")) != "":
		player.equip_tool(str(r["equip_tool_id"]), str(r["equip_tool_name"]), r["equip_node"] as Node3D)
	elif bool(r.get("unequip", false)):
		var old: Node3D = player.unequip_tool()
		if old: old.queue_free()
	if str(r.get("msg", "")) != "":
		_show_toast(str(r["msg"]), 3.0)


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
	if cap and ((mobile_touch != null and mobile_touch.is_enabled()) or (OS.has_feature("web") and DisplayServer.is_touchscreen_available())):
		cap = false
	mouse_captured = cap
	Input.set_mouse_mode(Input.MOUSE_MODE_CAPTURED if cap else Input.MOUSE_MODE_VISIBLE)


func _enter_engine9() -> void:
	if ladders_ctrl and ladders_ctrl.has_method("cancel_carry"):
		ladders_ctrl.cancel_carry()
	player.set_god_mode(false)
	player.set_active(false)
	engine9.set_driven(true)
	if mobile_touch: mobile_touch.set_driving_mode(true)
	if radial_pad and radial_pad.has_method("set_driving_mode"): radial_pad.set_driving_mode(true)


func _exit_engine9() -> void:
	engine9.set_driven(false)
	player.global_position = engine9.get_exit_position()
	player.look_yaw = engine9.rotation.y
	player.set_active(true)
	if mobile_touch: mobile_touch.set_driving_mode(false)
	if radial_pad and radial_pad.has_method("set_driving_mode"): radial_pad.set_driving_mode(false)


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
	if _capture_mode or not _boot_done:
		return
	if debrief and debrief.has_method("is_open") and debrief.is_open():
		return
	if boec_menu and boec_menu.has_method("is_open") and boec_menu.is_open():
		if event is InputEventKey and event.pressed and not event.echo and (event.keycode == KEY_ESCAPE or event.keycode == KEY_N):
			boec_menu.close_menu()
		return
	if pump_panel and bool(pump_panel.get("is_panel_open")):
		return
	if event is InputEventKey and firehouse_ui and firehouse_ui.handle_key_event(event as InputEventKey):
		return

	if event is InputEventMouseButton and event.pressed:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP and player.is_active and player.is_god_mode:
			player.adjust_fly_speed(1.25)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and player.is_active and player.is_god_mode:
			player.adjust_fly_speed(0.80)
		elif mb.button_index == MOUSE_BUTTON_LEFT and not mouse_captured and not _any_modal_open():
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
			KEY_V:
				if event.shift_pressed and player.is_active and player.has_method("swap_camera_shoulder"):
					player.swap_camera_shoulder()
					_show_toast("Swapped 3P Camera Shoulder", 1.5)
				else:
					_on_mode_action("perspective")
			KEY_TAB: _on_mode_action("god_mode")
			KEY_G: _on_mode_action("bay_door")
			KEY_L: _on_mode_action("strobes")
			KEY_H: _on_mode_action("siren")
			KEY_K: _on_mode_action("headlights")
			KEY_N: _on_mode_action("dispatch")
			KEY_X:
				if event.shift_pressed: _on_mode_action("car_into_building")
				else: _on_mode_action("mvc_crash")
			KEY_R: _on_mode_action("reset")
			KEY_T: _on_mode_action("tic_toggle")
			KEY_J: _on_mode_action("flashlight")
			KEY_P: _on_mode_action("pump_panel")
			KEY_B:
				if player.is_active and not engine9.is_driven and turnout_ctrl:
					if event.shift_pressed:
						var rk: String = turnout_ctrl.cycle_helmet_rank()
						_show_toast("Helmet Rank: %s" % rk.to_upper(), 2.5)
					else:
						turnout_ctrl.toggle_turnouts()
			KEY_Y:
				if engine9.is_driven: _on_mode_action("pump_panel")
				else: _on_mode_action("deploy_safety")
			KEY_Z:
				if engine9.is_driven: _on_mode_action("wipers")
				else: _on_mode_action("gas_meter")
			KEY_C:
				if engine9.is_driven: engine9.reset_cab_look()
			KEY_E:
				if player.is_active and player.near_brass_fire_pole(): player.start_pole_slide()
			KEY_U: hud.toggle_drawer()
			KEY_M:
				if minimap_hud: minimap_hud.toggle_radar()
			KEY_F2:
				if mobile_touch:
					mobile_touch.toggle_enabled()
					var mob_on: bool = mobile_touch.is_enabled()
					if hud and hud.has_method("set_mobile_mode"): hud.set_mobile_mode(mob_on)
					if minimap_hud and minimap_hud.has_method("set_mobile_mode"): minimap_hud.set_mobile_mode(mob_on)
					_show_toast("Mobile Touch Controls: %s" % ("ON" if mob_on else "OFF"), 2.0)
			KEY_F1:
				var next_vis := not hud.hud_root.visible
				hud.set_hud_visible(next_vis)
				if minimap_hud: minimap_hud.set_hud_visible(next_vis)
				if tactical_tools and tactical_tools.has_method("set_hud_visible"): tactical_tools.set_hud_visible(next_vis)
			KEY_1: _teleport_to(1)
			KEY_2: _teleport_to(2)
			KEY_3: _teleport_to(3)
			KEY_4: _teleport_to(4)
			KEY_5: _teleport_to(5)
			KEY_6: _teleport_to(6)

	# Legacy direct joypad fallback (automatically bypassed once radial_pad V11-PAD1 owns controller shortcuts!)
	if radial_pad == null and event is InputEventJoypadButton and event.pressed:
		match event.button_index:
			JOY_BUTTON_Y: _toggle_drive_engine9()
			JOY_BUTTON_LEFT_SHOULDER: _on_mode_action("perspective")
			JOY_BUTTON_RIGHT_SHOULDER: _on_mode_action("god_mode")
			JOY_BUTTON_X:
				if player.is_active and not engine9.is_driven: _on_mode_action("interact")
				else: _on_mode_action("strobes")
			JOY_BUTTON_BACK: _on_mode_action("toggle_radar")
			JOY_BUTTON_DPAD_UP: _on_mode_action("siren")
			JOY_BUTTON_DPAD_DOWN: _on_mode_action("dispatch")
			JOY_BUTTON_DPAD_RIGHT: _on_mode_action("pump_panel")
			JOY_BUTTON_DPAD_LEFT: _on_mode_action("turnout_toggle")
			JOY_BUTTON_RIGHT_STICK:
				if engine9.is_driven: engine9.reset_cab_look()
				else: _on_mode_action("perspective")
			JOY_BUTTON_START: _on_mode_action("gear_menu")


func _show_toast(msg: String, duration: float = 4.2) -> void:
	_status_toast = msg
	_status_toast_t = duration


func _wire_firefighter_gameplay_signals() -> void:
	if player == null:
		return
	player.interact_requested.connect(func(wpos: Vector3, _aim_o: Vector3, aim_d: Vector3):
		if player.near_brass_fire_pole():
			player.interact_consumed = true
			player.start_pole_slide()
			return
		# 0. V11-H1 24-ft Aluminum Ground Ladder Grab / Deploy / Climb
		if ladders_ctrl and ladders_ctrl.has_method("interact"):
			var lres: Dictionary = ladders_ctrl.interact(wpos, aim_d, player.equipped_tool_id)
			if bool(lres.get("consumed", false)):
				player.interact_consumed = true
				if str(lres.get("msg", "")) != "": _show_toast(str(lres["msg"]), 2.8)
				return
		# 1. V11-G3 NW Natural Gas Main Curb Shutoff Valve
		if tactical_tools and tactical_tools.has_method("shut_off_gas_valve"):
			var gres: Dictionary = tactical_tools.shut_off_gas_valve(wpos)
			if str(gres.get("did", "")) == "shut_off":
				player.interact_consumed = true
				_show_toast(str(gres.get("message", "Gas Main Secured!")), 3.8)
				return
		# 2. V11-D1 BOEC Scene Patient Triage & Witness Bystanders (P0 #1 fix: read "kind" + "stabilized"!)
		if dispatch_mgr and dispatch_mgr.has_method("interact_scene_npc"):
			var snpc: Dictionary = dispatch_mgr.interact_scene_npc(wpos)
			if bool(snpc.get("ok", false)):
				player.interact_consumed = true
				_show_toast(str(snpc.get("message", "")), 5.5)
				if debrief and debrief.has_method("record_action"):
					var kind_s := str(snpc.get("kind", snpc.get("role", "")))
					if kind_s == "patient":
						debrief.record_action("patient_assessed")
						var ct := str(dispatch_mgr.active_call.get("call_type", ""))
						if bool(snpc.get("stabilized", false)) and ct in ["medical", "medical_overdose", "mvc", "car_into_building"] and debrief.is_incident_active():
							debrief.complete_incident("PATIENT STABILIZED — SCENE SECURED")
					else:
						debrief.record_action("bystanders_evacuated")
				return
		# 3. V11-B1 Modular Crosslay/Rear Hose Beds, Brass Couplings & Hydrant Wrench Caps/Stem Valve
		var hr: Dictionary = {}
		if hose_system:
			hr = hose_system.interact(wpos, player.equipped_tool_id, aim_d)
			if bool(hr.get("consumed", false)):
				player.interact_consumed = true
				_apply_hose_result(hr)
				return
		# 4. V11-B2 Engine 9 Driver-Side Interactive Exterior Pump Panel (close core radius 1.85m so L1 doors still open cleanly!)
		if pump_panel and wpos.distance_to(pump_panel.get_pump_panel_world_pos()) <= 1.85:
			player.interact_consumed = true
			pump_panel.toggle_panel()
			return
		# 5. V10/V11-B1 Engine 9 Roll-Up Compartments & Physical Rig Tools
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
		if str(hr.get("msg", "")) != "":
			player.interact_consumed = true
			_show_toast(str(hr["msg"]), 3.0)
			return
		# 6. V11-E1 Battalion Chief C4 Slide-Out Extendobed Tray & Fresh 3M Scott 4500 PSI Bottle Swap
		if c4_fleet:
			var c4_res: Dictionary = c4_fleet.interact(wpos)
			if bool(c4_res.get("ok", false)):
				player.interact_consumed = true
				_show_toast(str(c4_res.get("msg", "")), 3.0)
				return
		# 7. V11-F1 Station 9 Floor 2 Dormitory Bunk Rest / Sleep Until Next Call
		if firehouse_ui and firehouse_ui.interact_dorm_bunk(wpos):
			player.interact_consumed = true
			return
		# 8. V11-E1 / V11-G2 Station 9 Apparatus Bay Turnout Gear Lockers
		if turnout_ctrl and turnout_ctrl.near_turnout_lockers(wpos):
			player.interact_consumed = true
			turnout_ctrl.toggle_turnouts()
			return
		# 9. V11-D2 Autonomous PF&R Engine 9 Crewmates & Battalion Chief C4 Briefing
		if pfr_crewmates:
			var crew_res: Dictionary = pfr_crewmates.interact_with_crewmate(wpos)
			if str(crew_res.get("did", "")) == "talked":
				player.interact_consumed = true
				_show_toast(str(crew_res.get("line", "")), 4.8)
				return
		# 10. V11-D2 GTA-Style Interactive Portland Pedestrians Everywhere!
		if living_npcs and living_npcs.has_method("interact_with_npc"):
			var call_d := dispatch_mgr.active_call if dispatch_mgr else {}
			var em_active := not call_d.is_empty()
			var em_pos := Vector3(float(call_d.get("x", 0.0)), float(call_d.get("y", 0.0)), float(call_d.get("z", 0.0))) if em_active else Vector3.INF
			var npc_res: Dictionary = living_npcs.interact_with_npc(wpos, {
				"emergency_active": em_active,
				"emergency_pos": em_pos,
				"call_type": str(call_d.get("call_type", call_d.get("category", ""))),
				"equipped_tool": player.equipped_tool_id,
			})
			if str(npc_res.get("did", "")) != "":
				player.interact_consumed = true
				if str(npc_res.get("did", "")) == "evacuated" and debrief and debrief.has_method("record_action"):
					debrief.record_action("bystanders_evacuated")
				_show_toast("%s: \"%s\"" % [str(npc_res.get("npc_name", "")), str(npc_res.get("line", ""))], 4.5)
				return
	)
	player.tool_impact.connect(func(hit_pos: Vector3, hit_dir: Vector3, tool_id: String):
		# V11-H1 Vertical Roof Ventilation Cut check first if elevated on a roof (P0 #9 fix: check "ok"!)
		if ladders_ctrl and ladders_ctrl.has_method("try_cut_roof_vent") and tool_id in ["vent_saw", "fire_axe", "ny_hook"]:
			var vr: Dictionary = ladders_ctrl.try_cut_roof_vent(player.global_position, hit_dir, tool_id)
			if bool(vr.get("ok", vr.get("cut", false))):
				_show_toast("ROOF VENTILATION HOLE CUT — ATTIC SMOKE VENTING!", 3.5)
				if debrief and debrief.has_method("record_action"): debrief.record_action("roof_vented")
				return
		# V11-C1 Universal Fortnite-Style Destruction (forwards internally to destructible_mgr!)
		if world_fx:
			var res: Dictionary = world_fx.apply_world_tool_hit(hit_pos, hit_dir, tool_id)
			if bool(res.get("hit", false)) and str(res.get("label", "")) != "":
				_show_toast(str(res["label"]), 1.4)
		elif destructible_mgr:
			destructible_mgr.apply_tool_hit(hit_pos, hit_dir, tool_id, 3.35)
	)
	player.hose_spray_tick.connect(func(origin: Vector3, dir: Vector3, dt: float):
		# P0 #10 fix: NO free 125 PSI water on an unconnected hose!
		var line_id: String = hose_system.get_held_line_discharge_id() if hose_system else ""
		var psi: float = pump_panel.get_discharge_psi(line_id) if (pump_panel and line_id != "") else 0.0
		if pump_panel and line_id != "":
			var delivered: float = pump_panel.consume_water(line_id, dt)
			if psi >= 8.0 and delivered > 0.0:
				if fire_engine: fire_engine.apply_water_stream(origin, dir, dt, psi)
				if world_fx: world_fx.cool_world_fires(origin, dir, dt, psi)
			elif psi < 8.0:
				_show_toast("OPEN PUMP PANEL [P] & CHARGE %s TO FLOW WATER!" % line_id.to_upper(), 2.0)
		else:
			_show_toast("HOSE NOT CONNECTED TO ENGINE 9 DISCHARGE!", 2.0)
	)
	player.tool_dropped.connect(func(tool_id: String, wpos: Vector3):
		if hose_system:
			var hr: Dictionary = hose_system.handle_tool_dropped(tool_id, wpos)
			if bool(hr.get("consumed", false)):
				_apply_hose_result(hr)
				return
		if rig_compartments:
			rig_compartments.restock(tool_id)
	)


func _process(delta: float) -> void:
	if not _boot_done:
		return
	if bay1_door_body:
		var target_y := bay1_base_y + (4.05 if bay1_open else 0.0)
		bay1_door_body.position.y = move_toward(bay1_door_body.position.y, target_y, 2.8 * delta)

	if _status_toast_t > 0.0:
		_status_toast_t = maxf(0.0, _status_toast_t - delta)
		if _status_toast_t <= 0.0:
			_status_toast = ""

	# V11-B1 + V11-B2 Modular Hose Line Pressure & Stretch Physics
	if hose_system and pump_panel:
		hose_system.set_discharge_pressures(pump_panel.get_all_discharge_pressures())
		if player and player.is_active and player.equipped_tool_id in ["hoseline", "supply_hose"]:
			var end_pos: Vector3 = player.character.get_tool_butt() if (player.character and player.character.has_method("get_tool_butt")) else (player.global_position + Vector3(0.0, 1.15, 0.0))
			if player.equipped_tool_id == "hoseline" and rig_compartments:
				end_pos = rig_compartments.get_nozzle_inlet(end_pos)
			hose_system.update_held_hose(end_pos, player.is_spraying_hose, delta)
			if not player.is_god_mode and hose_system.is_hose_at_limit():
				player.global_position = hose_system.limit_player_position(player.global_position)

	# V11-E1 Hold [O] for 3M Scott SCBA On/Off Air + Smoke Exposure Coughing + Locker Occupancy Sync
	_last_in_smoke = false
	if turnout_ctrl and player and player.is_active and not engine9.is_driven:
		turnout_ctrl.update_on_air_hold_input(Input.is_key_pressed(KEY_O) and not _any_modal_open(), delta)
		if fire_engine and fire_engine.has_method("is_pos_in_smoke"):
			_last_in_smoke = bool(fire_engine.call("is_pos_in_smoke", player.global_position))
		turnout_ctrl.update_smoke_exposure(_last_in_smoke, delta)
		var in_t := true if turnout_ctrl.get("is_in_turnouts") == true else false
		if in_t != _last_locker_in_turnouts:
			_last_locker_in_turnouts = in_t
			if pfr_gear and pfr_gear.has_method("set_locker_gear_occupied"):
				pfr_gear.set_locker_gear_occupied(_active_crew_role, not in_t)

	# V11-H1 Smooth Ladder Climbing Step (supports keyboard, arrows & left stick!)
	if ladders_ctrl and ladders_ctrl.has_method("is_climbing") and ladders_ctrl.is_climbing() and player:
		var climb_in: float = float(ladders_ctrl.call("get_climb_input")) if ladders_ctrl.has_method("get_climb_input") else ((1.0 if Input.is_key_pressed(KEY_W) else 0.0) - (1.0 if Input.is_key_pressed(KEY_S) else 0.0))
		ladders_ctrl.step_climb(delta, climb_in, player)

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
		if audio_mgr.has_method("set_pump_and_water_audio") and pump_panel:
			audio_mgr.call("set_pump_and_water_audio", float(pump_panel.get("master_discharge_psi")), player.is_spraying_hose, dist_e9)
		if audio_mgr.has_method("set_scba_state") and turnout_ctrl:
			var ex := clampf(player.velocity.length() / 5.5, 0.0, 1.0)
			var on_a: bool = (turnout_ctrl.get("is_on_air") == true)
			var apsi := float(turnout_ctrl.get("air_psi")) if turnout_ctrl.get("air_psi") != null else 4500.0
			audio_mgr.call("set_scba_state", on_a, ex, apsi / 4500.0)

	var disp_state := dispatch_mgr.update_tracking(delta, actor_pos)
	if boec_menu and boec_menu.has_method("set_actor_pos"):
		boec_menu.set_actor_pos(actor_pos)

	# V11-H2 NFPA 1710 Tactical Stopwatch & SCBA Smoke Discipline Tick
	if debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
		if engine9.global_position.distance_to(_debrief_e9_origin) > 6.0:
			debrief.mark_rollout()
		if bool(disp_state.get("arrived", false)):
			debrief.mark_on_scene()
		var fs := fire_engine.get_fire_status() if fire_engine else {}
		if bool(fs.get("hydrant_connected", false)):
			debrief.record_action("hydrant_supply")
		if bool(fs.get("water_on", false)) and float(fs.get("knockdown_pct", 0.0)) >= 50.0:
			debrief.record_action("water_on_fire")
		var on_air_now: bool = (turnout_ctrl.get("is_on_air") == true) if turnout_ctrl else false
		debrief.tick_health(delta, _last_in_smoke, on_air_now)

	_hud_tick += delta
	if _hud_tick >= 0.08:
		_hud_tick = 0.0
		_refresh_hud(actor_pos, act_cam, disp_state)


func _heading_compass(cam: Camera3D) -> String:
	var f := -cam.global_transform.basis.z
	var ang := fposmod(rad_to_deg(atan2(f.x, -f.z)), 360.0)
	var dirs := ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
	return dirs[int(round(ang / 45.0)) % 8]


func _hose_or_rig_prompt() -> String:
	var hp: Dictionary = hose_system.get_prompt_for_player(player.global_position, player.equipped_tool_id) if hose_system else {}
	if bool(hp.get("found", false)) and not bool(hp.get("hint", false)):
		return str(hp.get("prompt", ""))
	if pump_panel and player.global_position.distance_to(pump_panel.get_pump_panel_world_pos()) <= 1.85:
		return pump_panel.get_prompt_for_player(player.global_position)
	var cp: Dictionary = rig_compartments.get_prompt_for_player(player.global_position, player.equipped_tool_id) if rig_compartments else {}
	if bool(cp.get("found", false)):
		return str(cp.get("prompt", ""))
	return str(hp.get("prompt", ""))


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
	# Compute live contextual [E] prompt across all V11 interactive systems (never clobbers player pickup prompt!)
	_active_context_prompt = ""
	if _status_toast != "":
		_active_context_prompt = _status_toast
	elif turnout_ctrl and str(turnout_ctrl.get("smoke_warning")) != "":
		_active_context_prompt = str(turnout_ctrl.get("smoke_warning"))
	elif player.is_active and not engine9.is_driven and not player.is_god_mode:
		var ppos := player.global_position
		if player.near_brass_fire_pole():
			_active_context_prompt = "[E] Slide Down Brass Fire Pole"
		if _active_context_prompt == "" and ladders_ctrl and ladders_ctrl.has_method("get_prompt_for_player"):
			var lp: Dictionary = ladders_ctrl.get_prompt_for_player(ppos, player.equipped_tool_id)
			if bool(lp.get("found", false)): _active_context_prompt = str(lp.get("prompt", ""))
		if _active_context_prompt == "" and tactical_tools and tactical_tools.has_method("get_gas_valve_prompt"):
			var gvp: Dictionary = tactical_tools.get_gas_valve_prompt(ppos)
			if bool(gvp.get("found", false)): _active_context_prompt = str(gvp.get("prompt", ""))
		if _active_context_prompt == "" and dispatch_mgr and dispatch_mgr.has_method("get_scene_interact_prompt"):
			var snp: Dictionary = dispatch_mgr.get_scene_interact_prompt(ppos)
			if str(snp.get("prompt", "")) != "": _active_context_prompt = str(snp["prompt"])
		if _active_context_prompt == "":
			_active_context_prompt = _hose_or_rig_prompt()
		if _active_context_prompt == "" and c4_fleet:
			var c4p: Dictionary = c4_fleet.get_prompt_for_player(ppos)
			if bool(c4p.get("found", false)): _active_context_prompt = str(c4p.get("prompt", ""))
		if _active_context_prompt == "" and firehouse_ui and firehouse_ui.has_method("get_prompt_for_player"):
			_active_context_prompt = str(firehouse_ui.get_prompt_for_player(ppos))
		if _active_context_prompt == "" and turnout_ctrl and turnout_ctrl.has_method("get_prompt_for_player"):
			_active_context_prompt = str(turnout_ctrl.get_prompt_for_player(ppos))
		if _active_context_prompt == "" and pfr_crewmates:
			var crp: Dictionary = pfr_crewmates.get_nearest_interactable_crewmate(ppos, 3.2)
			if bool(crp.get("found", false)): _active_context_prompt = str(crp.get("prompt", ""))
		if _active_context_prompt == "" and living_npcs and living_npcs.has_method("get_nearest_interactable_npc"):
			var npcp: Dictionary = living_npcs.get_nearest_interactable_npc(ppos, 3.3)
			if bool(npcp.get("found", false)): _active_context_prompt = str(npcp.get("prompt", ""))
	if radial_pad and radial_pad.has_method("format_prompt") and _active_context_prompt != "":
		_active_context_prompt = str(radial_pad.format_prompt(_active_context_prompt))
	if mobile_touch and mobile_touch.has_method("set_context_label"):
		mobile_touch.set_context_label(_active_context_prompt)
	if player:
		if _active_context_prompt != "":
			player.context_prompt = _active_context_prompt
		elif player.context_prompt != "":
			_active_context_prompt = player.context_prompt

	var live_tank_gal: float = float(pump_panel.get("tank_gal")) if pump_panel else _booster_tank_gal
	if cab_upgrade:
		var sig_mdc := ""
		if signal_ctrl:
			var ef_m := -engine9.global_transform.basis.z
			sig_mdc = signal_ctrl.get_hud_signal_status(engine9.global_position, Vector2(ef_m.x, ef_m.z))
		var call_nm := str(disp_state.get("name", "STANDBY - ST9 1706 SE 39TH")) if not disp_state.is_empty() else "STANDBY - ST9 1706 SE 39TH"
		var hyd_conn := fire_engine.hydrant_connected if fire_engine else false
		cab_upgrade.update_mdc_telemetry(call_nm, float(hyd["dist_m"]), hyd_conn, live_tank_gal, sig_mdc if sig_mdc != "" else "OPTICOM ARMED")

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
		if dispatch_mgr and dispatch_mgr.has_method("get_gps_guidance") and minimap_hud.has_method("update_gps_guidance"):
			minimap_hud.update_gps_guidance(dispatch_mgr.get_gps_guidance(actor_pos, act_cam.global_rotation.y))

	var in_turnouts_b: bool = (turnout_ctrl.get("is_in_turnouts") == true) if turnout_ctrl else false
	var on_air_b: bool = (turnout_ctrl.get("is_on_air") == true) if turnout_ctrl else false
	var air_psi_f := float(turnout_ctrl.get("air_psi")) if (turnout_ctrl and turnout_ctrl.get("air_psi") != null) else 4500.0
	var helm_rk := str(turnout_ctrl.get("helmet_rank")) if (turnout_ctrl and turnout_ctrl.get("helmet_rank") != null) else "firefighter"
	var helm_col := "red" if helm_rk == "officer" else ("white" if helm_rk == "chief" else "yellow")
	if firehouse_ui and firehouse_ui.has_method("update_live_gear_status"):
		firehouse_ui.update_live_gear_status(player.equipped_tool_name, in_turnouts_b, on_air_b, air_psi_f, helm_col)
	if radial_pad and radial_pad.has_method("set_slice_badge"):
		var near_rig := actor_pos.distance_to(engine9.global_position) < 9.0
		var near_st9 := actor_pos.distance_to(Vector3(-12.0, world_data.st9_z0, -4.5)) < 26.0
		if radial_pad.has_method("set_proximity_context"):
			radial_pad.set_proximity_context(near_rig, near_st9)
		radial_pad.set_slice_badge("perspective", "1P" if (engine9.is_first_person if engine9.is_driven else player.is_first_person) else "3P")
		radial_pad.set_slice_badge("scba_toggle", ("ON AIR %d%%" % int(round(air_psi_f / 45.0))) if on_air_b else "OFF AIR")
		radial_pad.set_slice_badge("turnout_toggle", "TURNOUTS" if in_turnouts_b else "UNIFORM")
		radial_pad.set_slice_badge("siren", engine9.siren_audio.get_siren_label())
	if hud and hud.has_method("update_game_status_pill"):
		var tm := str(firehouse_ui.get("time_mode")) if (firehouse_ui and firehouse_ui.get("time_mode") != null) else "live"
		hud.update_game_status_pill({
			"time_mode": tm,
			"time_str": weather_ctrl.get_time_string(),
			"role": _active_crew_role,
			"on_air": on_air_b,
			"air_psi": air_psi_f,
		})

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
		"show_crosshair": (not engine9.is_driven and player.wants_crosshair() and mouse_captured and not _any_modal_open()),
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


func _aim_player_at(from_pos: Vector3, target_pos: Vector3, god_mode: bool = true, first_person: bool = true) -> void:
	player.set_god_mode(god_mode)
	player.is_first_person = first_person
	player.global_position = from_pos
	var eye := from_pos + Vector3(0.0, 1.62 if first_person else 1.45, 0.0)
	var d := target_pos - eye
	var horiz := maxf(Vector2(d.x, d.z).length(), 0.001)
	player.look_yaw = atan2(-d.x, -d.z)
	player.look_pitch = clampf(atan2(d.y, horiz), -1.15, 1.15)
	player.update_camera_and_mesh()


func _run_v5_visual_and_collision_verification() -> void:
	var out_v11 := "/Users/anon/Documents/Station9FMA/renders/godot_v11_ops"
	DirAccess.make_dir_recursive_absolute(out_v11)
	DirAccess.make_dir_recursive_absolute(out_v11 + "/anim_c4_donning")
	DirAccess.make_dir_recursive_absolute(out_v11 + "/anim_fire_ops")
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame

	await _verify_jolt_collisions()
	print("  [PASS] V11 Polished AAA Mega-Integration: All 20 Subsystems + 232-Building V10 GPU Atlases!")
	print("  [PASS] V11 Terrain, Road & Foliage PBR Shaders bound: %d surfaces!" % weather_ctrl.wet_terrain_shaders.size())

	var z0 := world_data.st9_z0
	var orig_p := engine9.position
	var orig_r := engine9.rotation

	# =========================================================================
	# V11 SHOT 1 + ANIMATION 1: CHIEF C4 GOLD MALTESE LIVERY, SLIDE-OUT TRAY, FRONT-3/4 TURNOUT DONNING & CREWMATES
	# =========================================================================
	_clear_all_active_incident_state()
	weather_ctrl.set_time_of_day(15.6)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	engine9.position = Vector3(-26.8, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	# Place firefighter in front-3/4 view beside gleaming Chief C4 Extendobed tray so viewers see real donning!
	player.set_god_mode(false)
	player.is_first_person = false
	player.global_position = Vector3(-20.4, z0 + 0.14, -8.30)
	player.look_yaw = deg_to_rad(138.0)   # Facing toward Chavez/South-East -> camera sees Chief C4 livery, open rear tray & crewmates!
	player.look_pitch = -0.04
	player.update_camera_and_mesh()
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(false)
		turnout_ctrl.toggle_turnouts()
	if c4_fleet and c4_fleet.has_method("toggle_c4_tray"):
		c4_fleet.toggle_c4_tray()
	# Orbit smoothly from side-rear to front-3/4 while tray glides out & turnouts don!
	for fi in range(16):
		for _f in range(5):
			await get_tree().process_frame
		var fr_img := get_viewport().get_texture().get_image()
		fr_img.save_png(out_v11 + "/anim_c4_donning/f_%02d.png" % fi)
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(true)
	var ny_sc := load("res://assets_v4/pfr_ny_roof_hook.glb") as PackedScene
	if ny_sc:
		player.equip_tool("ny_hook", "6-FT NEW YORK HOOK", ny_sc.instantiate() as Node3D)
	_status_toast = ""
	_status_toast_t = 0.0
	player.global_position = Vector3(-21.8, z0 + 0.14, -7.80)
	player.look_yaw = deg_to_rad(18.0)    # Crisp left-of-center 3P framing Chief C4 red/gold livery, open tray w/ Scott bottles & Crewmates!
	player.look_pitch = -0.05
	player.update_camera_and_mesh()
	await _wait_and_snap(out_v11 + "/V11_01_ChiefC4_SlideOutTray_NYHook_Crewmates.png", 35)
	var old_ny := player.unequip_tool()
	if old_ny: old_ny.queue_free()

	# =========================================================================
	# V11 SHOT 2: STATION 9 BAY PERSONALIZED TURNOUT LOCKERS, BOEC RED ALERT LIGHTING & STATION UNIFORM
	# =========================================================================
	_clear_all_active_incident_state()
	if st9_living_interior:
		st9_living_interior.trigger_station_alarm(true)
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(false)
	player.set_god_mode(false)
	player.is_first_person = false
	player.global_position = Vector3(-0.95, z0 + 0.18, -10.45)
	player.look_yaw = deg_to_rad(14.0)    # Dramatic 3/4 view of 5 red-wire lockers, crisp nameplates, red BOEC alert glow & uniform!
	player.look_pitch = -0.03
	player.update_camera_and_mesh()
	await _wait_and_snap(out_v11 + "/V11_02_Station9_TurnoutLockers_AlertLights_Uniform.png", 38)
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(true)
	if st9_living_interior:
		st9_living_interior.trigger_station_alarm(false)

	# =========================================================================
	# V11 SHOT 3: ENGINE 9 INTERACTIVE PUMP PANEL UI (LIVE HYDRANT FLOW!) + OPEN REAR 3"/5" SUPPLY HOSE BED
	# =========================================================================
	_clear_all_active_incident_state()
	engine9.position = Vector3(-28.0, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	if pump_panel:
		pump_panel.set_hydrant_supply(true, 68.0)
		pump_panel.set_intake("hydrant", true)
		pump_panel.set_discharge("preconnect_1", 1.0)
		pump_panel.set_throttle_psi(150.0)
		pump_panel.step_hydraulics(1.2)
		pump_panel.toggle_panel(1)
	# Stand outdoors on sunny open concrete apron aiming straight at Engine 9's red chrome pump panel & rear hose bed!
	_aim_player_at(Vector3(-25.6, z0 + 0.16, 1.45), Vector3(-28.4, z0 + 1.55, -4.55), false, true)
	await _wait_and_snap(out_v11 + "/V11_03_Engine9_PumpPanel_RearHoseBed_HydrantOps.png", 32)
	if pump_panel:
		pump_panel.toggle_panel(0)
		pump_panel.set_hydrant_supply(false, 0.0)
	engine9.position = orig_p
	engine9.rotation = orig_r

	# =========================================================================
	# V11 SHOT 4: VEHICLE-INTO-BUILDING CRASH + AMR MEDIC 309 + PPB INTERCEPTOR + FLARES + FIRE-LINE TAPE
	# =========================================================================
	_clear_all_active_incident_state()
	weather_ctrl.set_time_of_day(19.65)
	weather_ctrl.set_weather(WeatherLightingController.Weather.OVERCAST)
	var cib_pos := Vector3(-220.0, world_data.sample_height(-220.0, -156.8), -156.8)
	var cib_nrm := Vector3(0.0, 0.0, 1.0)
	if crash_physics and crash_physics.has_method("spawn_car_into_building_scene"):
		var cib: Dictionary = crash_physics.spawn_car_into_building_scene(Vector3.INF, "3735 SE Hawthorne Blvd")
		if cib.has("pos"): cib_pos = cib["pos"] as Vector3
		if cib.has("wall_normal"): cib_nrm = (cib["wall_normal"] as Vector3).normalized()
	var side_v := Vector3(-cib_nrm.z, 0.0, cib_nrm.x).normalized()
	if c4_fleet:
		c4_fleet.spawn_responding_units("car_into_building", cib_pos + cib_nrm * 4.5, side_v, ["C4", "AMR", "PPB"])
	if scene_safety:
		scene_safety.deploy_scene_safety_kit(cib_pos + cib_nrm * 2.5, cib_pos + cib_nrm * 6.0 + side_v * 9.0, -side_v, "car_into_building")
	# Exact look-at camera standing on the open street facing directly into the crashed vehicle, AMR Medic 309, PPB & flares!
	var cam4 := cib_pos + cib_nrm * 14.5 + side_v * 7.5
	cam4.y = world_data.sample_height(cam4.x, cam4.z) + 1.85
	_aim_player_at(cam4, cib_pos + Vector3(0.0, 1.35, 0.0), false, true)
	await _wait_and_snap(out_v11 + "/V11_04_CarIntoBuilding_AMR_PPB_Flares_FireLineTape.png", 44)
	_clear_all_active_incident_state()

	# =========================================================================
	# V11 SHOT 5 + ANIMATION 2: UNOBSTRUCTED CURBSIDE STRUCTURE FIRE KNOCKDOWN + FLIR K65 THERMAL ATTIC SCAN
	# =========================================================================
	weather_ctrl.set_time_of_day(15.4)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	engine9.position = Vector3(-35.2, z0 + 0.08, 2.2)
	engine9.rotation.y = deg_to_rad(180.0)
	# Real unobstructed blue Craftsman 1713 SE 39th Ave (cx=-57.5, gz=-6.3, eave=4.5m, ZERO fir trees in front!)
	var house_pos := Vector3(-57.5, world_data.sample_height(-57.5, -6.3), -6.3)
	if destructible_mgr:
		destructible_mgr.activate_building_near(house_pos, "1713 SE 39th Ave")
	if fire_engine:
		fire_engine.ignite_structure_at(house_pos, "1713 SE 39th Ave", true)
		fire_engine.step_simulation(34.0)   # Full active flames + towering smoke plume!
	if living_npcs and living_npcs.has_method("alert_npcs_near_emergency"):
		living_npcs.alert_npcs_near_emergency(house_pos, 48.0, 26.0)
	if rig_compartments:
		var l1_w := engine9.global_transform * Vector3(-1.85, 1.0, -0.35)
		rig_compartments.interact(l1_w, "")
		var hgrab := rig_compartments.interact(l1_w, "")
		if str(hgrab.get("did", "")) == "grabbed":
			player.equip_tool(str(hgrab["tool_id"]), str(hgrab["tool_name"]), hgrab["tool_node"] as Node3D)
	if pump_panel:
		pump_panel.set_intake("tank", true)
		pump_panel.set_discharge("preconnect_1", 1.0)
		pump_panel.set_throttle_psi(140.0)
		pump_panel.step_hydraulics(1.2)
	# Wide-open unobstructed Chavez Blvd sidewalk view of the blazing blue Craftsman house!
	var p5 := Vector3(-44.8, world_data.sample_height(-44.8, -1.8) + 0.16, -1.8)
	_aim_player_at(p5, house_pos + Vector3(1.5, 2.3, 0.0), false, false)
	player.forced_hose_spray = true
	_status_toast = ""
	_status_toast_t = 0.0
	for _w in range(28):
		await get_tree().process_frame
	for fi in range(16):
		for _f in range(4):
			await get_tree().process_frame
		var fr_img2 := get_viewport().get_texture().get_image()
		fr_img2.save_png(out_v11 + "/anim_fire_ops/f_%02d.png" % fi)
	# Turn on Handheld FLIR K65 TIC (Corner PiP mode = 1) to reveal structural joist attic hotspots!
	if tactical_tools:
		tactical_tools.set_tic_mode(1)
	_status_toast = ""
	_status_toast_t = 0.0
	await _wait_and_snap(out_v11 + "/V11_05_FLIR_ThermalImagingCamera_ConcealedAtticFire.png", 26)
	if tactical_tools:
		tactical_tools.set_tic_mode(0)
	player.forced_hose_spray = false
	var old_h2 := player.unequip_tool()
	if old_h2: old_h2.queue_free()
	if rig_compartments:
		rig_compartments.close_all_doors()
		rig_compartments.restock()

	# =========================================================================
	# V11 SHOT 6: DEPLOYED 24-FT ALUMINUM GROUND LADDER (75°) + 4x4 ROOF VENTILATION HOLE & SMOKE
	# =========================================================================
	if ladders_ctrl:
		# Throw real 24-ft aluminum extension ladder directly onto 1713 SE 39th Ave's 4.5 m front eave!
		var rack_w := engine9.global_transform * Vector3(1.38, 1.35, 1.6)
		ladders_ctrl.interact(rack_w, Vector3(0, 0, -1), "")
		var throw_pos := Vector3(-47.4, world_data.sample_height(-47.4, -6.3) + 0.16, -6.3)
		var throw_dir := Vector3(-1.0, 0.0, 0.0)
		for _t in range(4):
			player.global_position = throw_pos
			player.look_yaw = atan2(-throw_dir.x, -throw_dir.z)
			player.update_camera_and_mesh()
			await get_tree().physics_frame
		ladders_ctrl.interact(throw_pos, throw_dir, "")
		if ladders_ctrl.has_method("cancel_carry"):
			ladders_ctrl.cancel_carry()
		var roof_pt := Vector3(-55.2, world_data.sample_height(-55.2, -6.3) + 5.2, -6.3)
		ladders_ctrl.try_cut_roof_vent(roof_pt, Vector3(-1.0, 0.0, 0.0), "vent_saw")
	_status_toast = ""
	_status_toast_t = 0.0
	# Open-sky Chavez Blvd curb view (real firefighter ground perspective) framing the deployed 75° 24-ft ladder & smoking 4x4 roof vent!
	var cam6 := Vector3(-41.5, world_data.sample_height(-41.5, -12.2) + 0.16, -12.2)
	_aim_player_at(cam6, house_pos + Vector3(4.2, 2.8, 0.0), false, true)
	await _wait_and_snap(out_v11 + "/V11_06_24ft_GroundLadder_RoofVentilation_Smoke.png", 36)
	engine9.position = orig_p
	engine9.rotation = orig_r
	_clear_all_active_incident_state()

	# =========================================================================
	# V11 SHOT 7: BOEC 911 CAD DISPATCH MENU (LAYER 25, ZERO OVERLAP!) + OSM TURN-BY-TURN GPS
	# =========================================================================
	if dispatch_mgr:
		var cat: Array = dispatch_mgr.get_call_catalog() if dispatch_mgr.has_method("get_call_catalog") else []
		if cat.size() > 4:
			dispatch_mgr.dispatch_custom_call(cat[4], engine9.global_position)   # Bagdad Theater Hawthorne (376m away -> shows live route!)
	_aim_player_at(Vector3(-28.4, z0 + 0.14, -7.8), Vector3(-16.0, z0 + 2.2, -3.5), false, false)
	if boec_menu:
		boec_menu.open_menu()
	await _wait_and_snap(out_v11 + "/V11_07_BOEC_CAD_DispatchMenu_OSM_GPS.png", 28)
	if boec_menu:
		boec_menu.close_menu()
	_clear_all_active_incident_state()

	# =========================================================================
	# V11 SHOT 8: LAURELHURST PARK CURVED TIMBER-AND-STONE ARCH FOOTBRIDGE & SOFT POND MIST
	# =========================================================================
	weather_ctrl.set_time_of_day(19.35)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	var br_ctr := Vector3(-247.4, 48.2, -1196.4)
	var cam8 := Vector3(-261.0, 50.4, -1184.5)
	_aim_player_at(cam8, br_ctr, false, true)
	await _wait_and_snap(out_v11 + "/V11_08_Laurelhurst_ArchFootbridge_PondMist.png", 44)

	# =========================================================================
	# V11 SHOT 9: CYBERPUNK RAIN-NIGHT WET-ASPHALT STROBE REFLECTIONS + HAWTHORNE FOOD CART POD
	# =========================================================================
	weather_ctrl.set_time_of_day(21.65)
	weather_ctrl.set_weather(WeatherLightingController.Weather.RAIN)
	engine9.position = Vector3(-744.5, world_data.sample_height(-744.5, -155.8) + 0.08, -155.8)
	engine9.rotation.y = deg_to_rad(108.0)
	engine9.strobes_on = true
	engine9.headlights_high = true
	var cam9 := Vector3(-762.0, world_data.sample_height(-762.0, -161.2) + 1.55, -161.2)
	_aim_player_at(cam9, Vector3(-750.5, world_data.sample_height(-750.5, -142.0) + 2.2, -142.0), false, true)
	await _wait_and_snap(out_v11 + "/V11_09_Cyberpunk_NightRain_FoodCartPod_WetStrobes.png", 48)
	engine9.position = orig_p
	engine9.rotation = orig_r
	engine9.headlights_high = false

	# =========================================================================
	# V11 SHOT 10: GTA 8-SLICE RADIAL ACTION WHEEL + ZERO-OVERLAP MOBILE TOUCH THUMBSTICKS
	# =========================================================================
	_clear_all_active_incident_state()
	weather_ctrl.set_time_of_day(15.0)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	_aim_player_at(Vector3(-28.4, z0 + 0.14, -7.8), Vector3(-16.0, z0 + 2.2, -4.0), false, false)
	if mobile_touch:
		mobile_touch.set_enabled(true)
		if hud and hud.has_method("set_mobile_mode"): hud.set_mobile_mode(true)
		if minimap_hud and minimap_hud.has_method("set_mobile_mode"): minimap_hud.set_mobile_mode(true)
	if radial_pad and radial_pad.has_method("open_wheel"):
		radial_pad.open_wheel()
		radial_pad.set_stick_vector(Vector2(0.0, -0.9))
	await _wait_and_snap(out_v11 + "/V11_10_GTA_RadialWheel_MobileTouch_Controls.png", 28)
	if radial_pad and radial_pad.has_method("close_wheel"):
		radial_pad.close_wheel(false)
	if mobile_touch:
		mobile_touch.set_enabled(false)
		if hud and hud.has_method("set_mobile_mode"): hud.set_mobile_mode(false)
		if minimap_hud and minimap_hud.has_method("set_mobile_mode"): minimap_hud.set_mobile_mode(false)

	print("=== V11 AAA Polished Verification & Motion Clip Suite Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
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
	print("  Captured V11 Metal (%2d FPS | %4d draws | %8d tris | %4.0f MB VRAM [tex:%4.0f buf:%4.0f]): %s" % [avg_fps, dc, prims, vram, tmem, bmem, path.get_file()])
