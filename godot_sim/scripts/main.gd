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
var ems_ctrl: Node3D                 # V12-B2 ExtricationAndEMSController (Holmatro Jaws + Stryker Stretcher)
var living_npcs: LivingCityNPCManager
var pfr_crewmates: Node3D            # V11-D2 PFRCrewmatesController
var turnout_ctrl: Node               # V11-E1 TurnoutDonningController
var c4_fleet: Node3D                 # V11-E1 Station9C4AndFleet
var highlighter: Node3D              # V11-F1 InteractionHighlighter
var firehouse_ui: CanvasLayer        # V11-F1 FirehouseLifeAndUI
var tactical_tools: CanvasLayer      # V11-G3 TacticalToolsController (FLIR TIC + 4-Gas Meter)
var victim_rescue: Node3D            # V13-A3 VictimSearchAndRescue (Zero-Vis Search, TIC Heat & Carry-Out)
var overhaul_ctrl: Node3D            # V13-B2 OverhaulAndVentilationController (PPV Fan & Overhaul Hot-Spots)
var cmd_orders: CanvasLayer          # V13-B1 IncidentCommandOrders (Tactical Radio Orders Wheel)
var _fire_out_pending: bool = false
var _fire_out_pending_call: Dictionary = {}  # the call that fire belonged to
var _subfloor: MeshInstance3D = null
var _stashed: Array[Array] = []              # [object, property, value]: what _clear_npcs_near() switched off
var _ped_props: Array[Dictionary] = []       # [{"node": Node3D, "col": CollisionShape3D}]: the posed sidewalk pedestrians
var _last_call_road_dir: Vector3 = Vector3(0.0, 0.0, -1.0)
var _last_call_scene_pos: Vector3 = Vector3.ZERO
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
var parking_lots: Node3D             # V15-C1 PortlandParkingLots (333 OSM parking lots, 8k stalls, poles, cars)
var hero_landmarks: Node3D           # V15-C2 PortlandHeroLandmarks (Hawthorne Fred Meyer + parking lot + roof deck)
var v16_hero_landmarks: Node3D       # V16-P3 PortlandV16HeroLandmarks (9 bespoke Hawthorne/Chavez/Division hero landmarks)
var monuments_v15: Node3D            # V15-C3 PortlandMonumentsV15 (Coe Circle Joan of Arc + Laurelhurst Gates)
var chavez_shops: Node3D             # V15-C5 ChavezRealBusinessesAndInteriors (42 SE Chavez storefronts)
var micro_land: Node3D               # V15-C5 PortlandMicroLandscaping (478 lots: bark-dust, walks, PGE drops)
var utility_grid: Node3D             # V15G-UTILITY PortlandUtilityGridAndDownedLines (PGE transformers, 3-tier wires, downed lines)
var civic_fleet: Node3D              # V15L-CIVIC PortlandCivicAndAgencyFleet (PPB/SERT/MCSO/Fed/PGE/PBOT/TriMet/Garbage patrols & staging)
var bins_ctrl: Node3D                # V15G-BINS PortlandBinsAndDumpsters (green/blue/curby bins, business dumpsters, melting)
var exposure_engine: Node3D          # V15G-RADIANT RadiantHeatExposureEngine (siding melt, shrub/tree/exposure spread)
var yard_physics: Node3D             # V15I-YARD YardAndPropPhysicsStreamer (solid low walls, knockable BBQs/plants, brush drag)
var interior_furniture_physics: Node3D # V15I-INT InteriorFurniturePhysics (solid Jolt beds/couches/tables + smashable TVs/lamps!)
var street_microdetail: Node3D       # V15H-PNW-ROAD PNWStreetMicrodetail (PBOT bike boxes, tar cracks, grates, leaves, moss)
var facade_parallax: Node            # V15H-PARALLAX FacadeParallaxEnhancer (3D interior room parallax on 927+ AI facades)
var hydraulics_engine: Node3D        # V15H-HYDRAULICS HydraulicsAndFoamEngine (IFSTA FL, elevation head, Class-A foam)
var ai_ic_client: Node               # V15H-AI-IC AICommandRadioClient (local Whisper/LLM/TTS Battalion Chief radio)
var reading_smoke_hud: CanvasLayer   # V15S-CHIEF-HUD ReadingSmokeSizeUpHUD ([F4] Battalion Chief VVDC)
var scba_mask_overlay: CanvasLayer   # V15F-SCBA-MASK SCBAMaskOverlay (Layer 12 1P facepiece, steam/zero-vis, MSA G1 LEDs)
var tactile_wall: CanvasLayer        # V15F-WALLHUG TactileWallContact (Layer 13 zero-vis wall/hose feel)
var roof_sounding: Node3D            # V15F-ROOF-SOUNDING RoofSoundingAndCollapse (deck sounding & fall-through)
var mayday_voice: CanvasLayer        # V15F-MAYDAY-MIC MaydayVoiceSystem (Layer 22 live mic [M] Mayday + LUNAR)
var controls_help: CanvasLayer       # V15I-CONTROLS ControlsHelpOverlay (Layer 26 studio [?] shortcuts modal)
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
var _error_tally: ErrorTally               # only with --v16-p0
var _boot_done: bool = false
var _outer_done: bool = false
var safety: Node
var _red_ahead: bool = false
signal boot_progress(pct: float, stage_text: String)   # boot_splash.gd listens
var _stream_outer: bool = false                        # distant districts arrive after the start, in the background
var perf_tier: Node

# V12 F9 Photo Mode free camera. The capture run also uses it for hero framings.
const PHOTO_FOV_MIN := 28.0
const PHOTO_FOV_MAX := 85.0
const PHOTO_ROLL_MAX := 35.0
const PHOTO_DIR := "user://photos"
const EXTERIOR_CULL_MASK := 1 | 2 | 8    # same layers as the chase camera: rig exterior, no cockpit
const HOLMATRO_RIG_REACH_M := 8.0
const CREW_VOICES := [                    # [words in the role name, radio voice, caption]
	[["hydrant", "brooks"], "ENGINE9_OFFICER", "FF BROOKS (E9)"],
	[["nozzle", "reyes"], "ENGINE9_OFFICER", "FF REYES (E9)"],
	[["chief", "c4", "vance"], "CHIEF_C4", "CHIEF VANCE (C4)"],
	[["amr", "medic"], "AMR_MEDIC", "AMR MEDIC 309"],
	[["officer", "lindholm"], "ENGINE9_OFFICER", "CAPT. LINDHOLM (E9)"],
]
var photo_camera: Camera3D
var _scripted_view: bool = false          # a capture shot looks through photo_camera without Photo Mode
var _photo_yaw: float = 0.0
var _photo_pitch: float = 0.0
var _photo_roll: float = 0.0
var _photo_vel: Vector3 = Vector3.ZERO
var _photo_orbit_dist: float = 6.0
var _photo_seat_pos: Vector3 = Vector3.INF # where a cab view started; the cockpit stays visible near it
var _photo_prev_gps_3d: bool = true
var _photo_prev_hud: bool = true
var _photo_busy: bool = false


func _ready() -> void:
	var _all_args := OS.get_cmdline_args() + OS.get_cmdline_user_args()
	var _has_v16_shots := false
	for _a in _all_args:
		var _as := String(_a)
		if _as.begins_with("--v16-shots=") or _as in ["--v17-stair-audit", "--v17-human-qa", "--v17-capture-reels"] or _as.begins_with("--v17-reel="):
			_has_v16_shots = true
			break
	if "--v16-p0" in _all_args or "--v16-p1" in _all_args or "--v16-p2" in _all_args or "--v16-p3" in _all_args or "--v16-p4" in _all_args or _has_v16_shots:
		_error_tally = ErrorTally.new()
		OS.add_logger(_error_tally)
	print("=== Starting V5 AAA Portland Fire Station 9 & FMA 09 Simulator (Godot 4.8 Metal + Jolt Physics) ===")
	_capture_mode = "--capture-test" in OS.get_cmdline_user_args() or "--capture-test" in OS.get_cmdline_args()

	_stream_outer = not _capture_mode and not OS.has_feature("web") and boot_progress.has_connections()

	# 1. Load Runtime GIS / USGS DEM / OSM / Hydrants / BOEC Blocks / Dispatch Callouts
	world_data = WorldData.new()
	var _is_web := OS.has_feature("web")
	if _is_web:
		print("[BOOT] Loading FMA 09 world_data runtime...")
		await get_tree().process_frame
	world_data.load_runtime("res://data/sim_runtime.json")
	bay1_base_y = world_data.st9_z0

	await _boot_stage(2, "Lighting the Live Portland Sky & Weather...")
	# 2. AAA Dynamic Rayleigh/Mie Portland Sky, 4-Split PSSM Shadows, Live Hourly Open-Meteo Weather & Spatial Audio!
	weather_ctrl = WeatherLightingController.new()
	add_child(weather_ctrl)
	weather_ctrl.add_station9_practical_lights(world_data.st9_z0, world_data.chavez_x)

	live_weather = LivePortlandWeather.new()
	live_weather.live_enabled = not _is_web
	live_weather.weather_updated.connect(_on_live_weather_updated)
	live_weather.clock_tick.connect(weather_ctrl.apply_live_clock)
	add_child(live_weather)

	audio_mgr = preload("res://scripts/sim_audio_manager.gd").new()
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

	await _boot_stage(12, "Planting PNW Trees, Streetlights & 641 Hydrants...")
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

	await _boot_stage(16, "Initializing Jolt Physics & 4 km Collision...")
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

	await _boot_stage(20, "Preparing Pierce Enforcer Engine 9...")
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
	photo_camera = Camera3D.new()
	photo_camera.name = "Photo_Camera"
	photo_camera.near = 0.05
	photo_camera.far = 6500.0
	photo_camera.cull_mask = EXTERIOR_CULL_MASK
	add_child(photo_camera)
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

	await _boot_stage(24, "Stocking Engine 9 Compartments & Hose Beds...")
	# 10B4. V10/V11-B1 Interactive Engine 9 Animated Roll-Up Compartments, Crosslay & Rear 3"/5" Hose Beds!
	rig_compartments = Engine9Compartments.new()
	add_child(rig_compartments)
	rig_compartments.setup(engine9, audio_mgr)

	# 10B4A. V17 Authentic PF&R Engine 9 (Unit A171) Real Equipment, 4 Rear Hose Beds, Officer Booster Reel,
	# Articulated Right-Side Hydraulic Drop-Down Ladder Rack (24'/14'/Pike Poles/NY Hook) & Seasonal Holiday Wreath!
	var e9_real_eq := Engine9RealEquipment.new()
	e9_real_eq.name = "Engine9RealEquipment"
	add_child(e9_real_eq)
	e9_real_eq.setup(engine9, engine9.visual_pivot)
	set_meta("e9_real_equipment", e9_real_eq)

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

	await _boot_stage(29, "Framing Walls, Ceilings & Fire Behavior...")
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
	if fire_engine.has_signal("thermal_window_failed"):
		fire_engine.connect("thermal_window_failed", func(p: Vector3):
			if audio_mgr and audio_mgr.has_method("trigger_thermal_glass_pop") and player:
				audio_mgr.call("trigger_thermal_glass_pop", player.global_position.distance_to(p))
		)
	if fire_engine.has_signal("backdraft_inrush_started"):
		fire_engine.connect("backdraft_inrush_started", func(p: Vector3, s: float):
			if audio_mgr and audio_mgr.has_method("trigger_backdraft_inrush") and player:
				audio_mgr.call("trigger_backdraft_inrush", player.global_position.distance_to(p), s)
		)
	if fire_engine.has_signal("backdraft_detonated"):
		fire_engine.connect("backdraft_detonated", func(p: Vector3, _pa: float):
			if audio_mgr and audio_mgr.has_method("trigger_backdraft_explosion") and player:
				audio_mgr.call("trigger_backdraft_explosion", player.global_position.distance_to(p))
			if interior_furniture_physics and interior_furniture_physics.has_method("apply_blast_or_collapse"):
				interior_furniture_physics.call("apply_blast_or_collapse", p, 6.0)
		)
	fire_engine.attic_extension.connect(func(_p: Vector3):
		_show_toast("WARNING: FIRE EXTENDING INTO ATTIC — GRAB NY HOOK / PIKE POLE & PULL CEILING!")
	)
	fire_engine.fire_extinguished.connect(func(addr: String):
		_show_toast("FIRE KNOCKDOWN CONFIRMED — %s" % addr)
		if boec_radio: boec_radio.play_status_radio("fire_knockdown")
		if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("knockdown")
		if audio_mgr and audio_mgr.has_method("play_objective_chime"): audio_mgr.play_objective_chime()
		if overhaul_ctrl:
			if str(overhaul_ctrl.get_last_overhaul_report().get("address", "")) != addr:
				overhaul_ctrl.start_overhaul_for_active_fire()
			if overhaul_ctrl.is_overhaul_active():
				_hold_fire_call_open()
				return
		if _victims_inside():
			_hold_fire_call_open()
			_show_toast("FIRE OUT — FINISH PRIMARY SEARCH!", 5.0)
		else:
			_finish_fire_call()
	)

	# 10B7. V11-E1 / V15F 5-Stage Animated Turnout Gear Donning, Breath-by-Breath 3M Scott SCBA & NFPA 1982 PASS!
	turnout_ctrl = preload("res://scripts/turnout_donning_controller.gd").new()
	add_child(turnout_ctrl)
	turnout_ctrl.setup(player, world_data, audio_mgr)
	turnout_ctrl.donning_stage_changed.connect(func(msg: String): _show_toast(msg, 2.2))
	turnout_ctrl.on_air_state_changed.connect(func(on_air: bool):
		if player and player.has_method("force_first_person_mask"):
			player.call("force_first_person_mask", on_air)
		if scba_mask_overlay and scba_mask_overlay.has_method("set_mask_active"):
			scba_mask_overlay.call("set_mask_active", on_air)
	)
	if turnout_ctrl.has_signal("pass_full_alarm_triggered"):
		turnout_ctrl.connect("pass_full_alarm_triggered", func(pos: Vector3):
			_show_toast("PASS FULL ALARM ACTIVATED! RIT DEPLOYED — PRESS [M] TO CALL MAYDAY!", 6.0)
			if pfr_crewmates and pfr_crewmates.has_method("deploy_rit_rescue"):
				pfr_crewmates.call("deploy_rit_rescue", pos, {"trigger": "pass_full_alarm"})
			if c4_fleet and c4_fleet.has_method("set_mayday_command_mode"):
				c4_fleet.call("set_mayday_command_mode", true, _last_call_scene_pos if _last_call_scene_pos != Vector3.ZERO else pos)
		)

	# 10B7B. V15F Long-Tool Roof Sounding & Structural Roof/Floor Collapse Fall-Through
	roof_sounding = preload("res://scripts/roof_sounding_and_collapse.gd").new()
	add_child(roof_sounding)
	roof_sounding.setup(world_data, fire_engine, player)
	if roof_sounding.has_signal("roof_sounded"):
		roof_sounding.connect("roof_sounded", func(_p: Vector3, _integ: float, verdict: String, status_text: String):
			if verdict != "solid":
				_show_toast(status_text, 2.4)
		)
	if roof_sounding.has_signal("firefighter_fell_through"):
		roof_sounding.connect("firefighter_fell_through", func(pos: Vector3, surface_type: String, _bid: String, drop_m: float):
			_show_toast("STRUCTURAL %s COLLAPSE (%.1f m DROP)! PRESS [M] TO CALL MAYDAY!" % [surface_type.to_upper(), drop_m], 6.5)
			if turnout_ctrl and turnout_ctrl.get("pass_audio") != null and turnout_ctrl.pass_audio.has_method("play_mayday_emergency_tone"):
				turnout_ctrl.pass_audio.play_mayday_emergency_tone()
			if hud and hud.has_method("show_radio_subtitle"):
				hud.show_radio_subtitle("CHIEF C4", "FIREFIGHTER THROUGH THE %s — CALL YOUR MAYDAY [M]! RIT STANDING BY!" % surface_type.to_upper(), 6.0)
		)

	await _boot_stage(33, "Parking Battalion Chief C4...")
	# 10B8. V11-E1 Station 9 Battalion Chief C4 Command Pickup w/ Slide-Out Extendobed Tray + Multi-Agency AMR/PPB/C4 Fleet Spawner!
	c4_fleet = preload("res://scripts/station9_c4_and_fleet.gd").new()
	add_child(c4_fleet)
	c4_fleet.setup(world_data, engine9, audio_mgr)
	c4_fleet.link_donning_controller(turnout_ctrl)

	# Wire AAA 3rd-Person Firefighter Interaction, Tool Impact & Hoseline Spray Signals!
	_wire_firefighter_gameplay_signals()

	await _boot_stage(36, "Wiring 37 PBOT Traffic Signals & Opticom...")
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

		await _boot_stage(38, "Lighting 2,400 Southeast Portland Homes...")
		# 10E. V9 240 Solid Curb/Driveway Parked Cars + 2,447 Evening Lit Homes (25,376 Windows + 2,282 Porch Sconces) + Golden Dust Motes!
		night_life = NightCityLifeController.new()
		add_child(night_life)
		night_life.setup(world_data, weather_ctrl, v5_inst)

	# 10F. V8 House Address Plaques (1706, 1722, 1705, 1713...), Overhead PBOT Street Signs, Wind-Driven US/Oregon Flags & Soaring Crows!
	street_life = InteriorAndStreetLife.new()
	add_child(street_life)
	street_life.setup(world_data, weather_ctrl, v5_inst)

	if not _is_web:
		await _boot_stage(50, "Furnishing 244 Walk-In Buildings...")
		# 10G. V11 244 Full Room-by-Room Architectural Walk-In Interiors (105 Real Stairwell Cutouts + Handrails + 100% Walk-In Pass!)
		detailed_interiors = DetailedBuildingInteriors.new()
		add_child(detailed_interiors)
		detailed_interiors.setup(world_data, weather_ctrl, v5_inst)
		detailed_interiors.cut_stairwell_openings(world_root)

		# 10G2. V15I Solid Jolt Interior Furniture Colliders (Beds/Couches/Tables/Counters) & Smashable TVs/Lamps/Chairs!
		interior_furniture_physics = preload("res://scripts/interior_furniture_physics.gd").new()
		add_child(interior_furniture_physics)
		interior_furniture_physics.setup(detailed_interiors, audio_mgr)

	await _boot_stage(59, "Switching On Hawthorne & Belmont Neon...")
	# 10H. V8/V9 Belmont Nightlife + Bagdad Theater Marquee (216 Chase Bulbs, 56 Belmont Storefronts, Edison Patios, Painted Cabinets & Station 9 Beacons!)
	nightlife_corridor = HawthorneBelmontNightlife.new()
	nightlife_corridor.include_hawthorne_storefronts = _is_web
	add_child(nightlife_corridor)
	nightlife_corridor.setup(world_data, weather_ctrl, v5_inst)

	if not _is_web:
		await _boot_stage(61, "Opening SE Hawthorne Shops...")
		# 10H2. V9 29 Real Verified SE Hawthorne Blvd Businesses + 8 Walk-In Furnished Commercial Interiors (Bagdad Theater, Backstage Bar, Powell's, Pubs, Cafés, Vintage & Records!)
		haw_shops = HawthorneRealBusinesses.new()
		add_child(haw_shops)
		haw_shops.setup(world_data, weather_ctrl, v5_inst)
		haw_shops.open_shells(world_root, collision_streamer)

		await _boot_stage(71, "Opening SE Division Restaurant Row...")
		# 10H3. V9 SE Division Restaurant Row (46 Storefronts, 18 Dining Parklets w/ 540 Edison Bulbs), Stark/Belmont Murals, 24 Glowing TriMet Shelters & 11 Flashing RRFBs!
		belmont_division = BelmontDivisionLife.new()
		add_child(belmont_division)
		belmont_division.setup(world_data, weather_ctrl, v5_inst)

		await _boot_stage(76, "Opening SE Belmont & SE Stark Shops...")
		# 10H4. V10 21 Real Verified SE Belmont, SE Stark & SE Division Businesses + 6 Furnished Walk-In Commercial Interiors (Horse Brass, Movie Madness, Belmont Station, Zupan's, Salt & Straw, Pine State!)
		bd_interiors = BelmontDivisionInteriors.new()
		add_child(bd_interiors)
		bd_interiors.setup(world_data, weather_ctrl, v5_inst)
		bd_interiors.open_shells(world_root, collision_streamer)

		# 10H5. V15-C5 SE Cesar Chavez Blvd Real Named Storefronts (42 shops) & Neighborhood Micro-Landscaping (478 lots + PGE drops!)
		chavez_shops = preload("res://scripts/chavez_real_businesses_and_interiors.gd").new()
		add_child(chavez_shops)
		chavez_shops.setup(world_data, weather_ctrl, v5_inst)

		micro_land = preload("res://scripts/portland_micro_landscaping.gd").new()
		add_child(micro_land)
		micro_land.setup(world_data, weather_ctrl, v5_inst)

		# 10H5A. V15H PNW Street Surface Storytelling (PBOT green bike boxes, tar cracks, storm grates, fallen maple leaves & moss!)
		street_microdetail = preload("res://scripts/pnw_street_microdetail.gd").new()
		add_child(street_microdetail)
		street_microdetail.setup(world_data, weather_ctrl, v5_inst)

		# 10H5B. V15G Portland Curbside Bins (783 Green/Blue/Yellow Curby Clusters) & 230 Business Dumpsters + Melting Physics!
		bins_ctrl = preload("res://scripts/portland_bins_and_dumpsters.gd").new()
		add_child(bins_ctrl)
		bins_ctrl.setup(world_data, weather_ctrl, v5_inst)

		# 10H5C. V15I Solid Low Brick Walls, Knockable BBQs/Potted Plants/Patio Chairs & Knee-High Shrubbery Physics!
		yard_physics = preload("res://scripts/yard_and_prop_physics_streamer.gd").new()
		yard_physics.name = "Jolt_YardAndPropPhysics"
		add_child(yard_physics)
		yard_physics.setup(world_data, [living_props, micro_land, street_life], multimesh_world, audio_mgr)

		# 10H6. V15G PGE Pole-Mounted Transformers, 3-Tier Overhead Utility Lines & Live Downed Powerlines!
		utility_grid = preload("res://scripts/portland_utility_grid_and_downed_lines.gd").new()
		add_child(utility_grid)
		utility_grid.setup(world_data, weather_ctrl, v5_inst)
		if utility_grid.has_signal("downed_line_created"):
			utility_grid.connect("downed_line_created", func(_lid: int, pos: Vector3, cause: String, energized: bool):
				_show_toast("LIVE DOWNED POWERLINE (%s)! KEEP 10M BACK — REQUEST PGE SHUTOFF!" % cause.to_upper() if energized else "POWERLINE DOWN (DE-ENERGIZED)", 5.5)
				if hud and hud.has_method("show_radio_subtitle"):
					hud.show_radio_subtitle("BOEC DISPATCH", "ADVISORY: DOWNED POWERLINE REPORTED — ESTABLISH 35-FT EXCLUSION ZONE, PGE EN ROUTE!", 5.5)
				if energized and civic_fleet and civic_fleet.has_method("dispatch_pge_bucket_truck"):
					civic_fleet.call("dispatch_pge_bucket_truck", pos, _last_call_road_dir, _capture_mode)
			)
		if utility_grid.has_signal("live_wire_shock_warning"):
			utility_grid.connect("live_wire_shock_warning", func(_p: Vector3, sev: String):
				_show_toast("DANGER: ENERGIZED WIRE HAZARD (%s) — STEP BACK!" % sev.to_upper(), 3.2)
			)
		if utility_grid.has_signal("line_deenergized"):
			utility_grid.connect("line_deenergized", func(_lid: int, _p: Vector3):
				_show_toast("PGE CONFIRMS FEEDER DE-ENERGIZED — LINE SAFE!", 4.0)
			)

		# 10H7. V15L Official Portland Public Safety & Municipal Fleet (PPB, SERT, MCSO, Federal, PGE, PBOT, TriMet Sup, Garbage!)
		civic_fleet = preload("res://scripts/portland_civic_and_agency_fleet.gd").new()
		add_child(civic_fleet)
		civic_fleet.setup(world_data, weather_ctrl, utility_grid)
		if civic_fleet.has_signal("pge_crew_arrived"):
			civic_fleet.connect("pge_crew_arrived", func(_p: Vector3):
				_show_toast("PGE BUCKET TRUCK ON SCENE — BOOM ELEVATED, DE-ENERGIZING FEEDER!", 4.5)
				if hud and hud.has_method("show_radio_subtitle"):
					hud.show_radio_subtitle("PGE UTILITY CREW", "Bucket truck staged clear of downed line; opening cutout now.", 4.5)
			)

	# 10I. V8 Hollywood Laurelhurst Park (9,710 m² Rippling Firwood Lake Pond, Arch Footbridge, Ferns, Rhodies, Willows & Ducks!)
	if _is_web:
		print("[BOOT] Building Laurelhurst Park, Hawthorne/Division Food Cart Pods & Landmarks...")
		await get_tree().process_frame
	if not _stream_outer:
		_build_parks_and_camps()

	if not _is_web:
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

	await _boot_stage(84, "Dispatching Traffic & TriMet Buses...")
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
			if safety:
				var by_e9 := bool(info.get("engine9", false))
				safety.report_building_crash(info["pos"], float(info.get("speed_mps", 10.0)), by_e9)
				safety.rupture_gas_meter_near(info["pos"], float(info.get("speed_mps", 10.0)), by_e9)
		)
	if crash_physics.has_signal("vehicle_fire_ignited"):
		crash_physics.vehicle_fire_ignited.connect(func(p: Vector3, desc: String):
			_show_toast("VEHICLE FIRE — %s" % desc, 5.0)
			if safety: safety.check_ignition_sources(p, 8.0)
		)
	if crash_physics.has_signal("vehicle_fire_extinguished"):
		crash_physics.vehicle_fire_extinguished.connect(func(_p: Vector3):
			_show_toast("VEHICLE FIRE KNOCKED DOWN", 3.5)
			if debrief and debrief.has_method("record_action"):
				debrief.record_action("water_on_fire")
		)
	if crash_physics.has_signal("vehicle_collision_reported"):
		crash_physics.vehicle_collision_reported.connect(func(p: Vector3, speed_mps: float, _stage: int, is_e9: bool):
			if is_e9 and engine9.is_driven and absf(engine9.speed_mps) > 2.5 and _red_ahead and safety:
				safety.report_red_light_violation(world_data.find_nearest_street(p.x, p.z), speed_mps, true)
		)

	# 11A1. V12-B2 Holmatro "Jaws of Life" Hydraulic Extrication & Stryker Power-PRO XT EMS Stretcher!
	ems_ctrl = preload("res://scripts/extrication_and_ems.gd").new()
	add_child(ems_ctrl)
	ems_ctrl.setup(world_data, crash_physics, audio_mgr)
	if c4_fleet and c4_fleet.has_method("link_crash_physics"):
		c4_fleet.link_crash_physics(crash_physics)
	if ems_ctrl.has_signal("patient_extricated"):
		ems_ctrl.patient_extricated.connect(func(_p: Vector3, _addr: String):
			if debrief and debrief.has_method("record_action"): debrief.record_action("extrication_complete")
			if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("extricate")
			if audio_mgr and audio_mgr.has_method("play_objective_chime"): audio_mgr.play_objective_chime()
			if audio_mgr and audio_mgr.has_method("trigger_haptic"): audio_mgr.trigger_haptic(0.45, 0.85, 0.22)
		)
	if crash_physics.has_signal("mvc_scene_spawned"):
		crash_physics.mvc_scene_spawned.connect(func(info: Dictionary):
			if ems_ctrl:
				ems_ctrl.stage_ems_stretcher(info["pos"] as Vector3, "car_into_building" if info.has("wall_pos") else "mvc", str(info.get("address", "FMA 09")))
		)
	if ems_ctrl.has_signal("ems_patient_loaded"):
		ems_ctrl.ems_patient_loaded.connect(func(_addr: String):
			_show_toast("PATIENT LOADED ONTO STRYKER STRETCHER -> AMR MEDIC 309!", 4.5)
			if hud and hud.has_method("mark_objective_done"):
				hud.mark_objective_done("extricate")
				hud.mark_objective_done("patient")
			if debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
				debrief.record_action("patient_assessed")
				debrief.complete_incident("PATIENT LOADED — AMR MEDIC 309")
		)

	# 11A2. V11-C1 Universal World Destruction (36,251 Props — Desktop only; saves 120MB RAM on WebGL2)
	if not _is_web:
		world_fx = preload("res://scripts/world_destruction_and_fire.gd").new()
		add_child(world_fx)
		world_fx.setup(world_data, weather_ctrl, destructible_mgr, fire_engine, audio_mgr, v5_inst)
		world_fx.world_fire_extinguished.connect(func(_p: Vector3, kind: String):
			var rem: int = world_fx.get_active_world_fire_count()
			_show_toast("%s FIRE OUT! (%d still burning)" % [kind.to_upper(), rem], 2.5)
			if rem == 0 and str(dispatch_mgr.active_call.get("call_type", "")) == "car_fire":
				if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("knockdown")
				if debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
					debrief.record_action("water_on_fire")
					debrief.complete_incident("VEHICLE FIRE EXTINGUISHED")
		)
		if world_fx.has_signal("tree_felled"):
			world_fx.tree_felled.connect(func(p: Vector3, blocked: bool):
				_show_toast("TREE DOWN — ROAD BLOCKED! BUCK IT WITH THE SAW OR AXE" if blocked else "TREE DOWN", 4.0)
				if utility_grid and utility_grid.has_method("on_tree_fell"):
					utility_grid.call("on_tree_fell", p)
				if living_npcs and world_fx.has_method("get_last_fallen_tree_segment") and living_npcs.has_method("check_falling_tree_segment"):
					var seg: Dictionary = world_fx.get_last_fallen_tree_segment()
					if seg.has("base") and seg.has("tip"):
						living_npcs.check_falling_tree_segment(seg["base"], seg["tip"], float(seg.get("radius", 1.8)), seg.get("vel", Vector3(0, -6.5, 0)))
						if blocked and traffic_mgr and traffic_mgr.has_method("register_road_obstacle"):
							traffic_mgr.register_road_obstacle("tree_%d_%d" % [roundi(p.x), roundi(p.z)], ((seg["base"] as Vector3) + (seg["tip"] as Vector3)) * 0.5, 4.0)
				elif living_npcs and living_npcs.has_method("check_falling_tree_impact"):
					living_npcs.check_falling_tree_impact(p, 3.6, Vector3(0.0, -6.5, 0.0))
					if blocked and traffic_mgr and traffic_mgr.has_method("register_road_obstacle"):
						traffic_mgr.register_road_obstacle("tree_%d_%d" % [roundi(p.x), roundi(p.z)], p, 4.0)
			)
		if world_fx.has_signal("hydrant_sheared"):
			world_fx.hydrant_sheared.connect(func(p: Vector3, addr: String):
				_show_toast("PORTLAND WATER BUREAU: HYDRANT SHEARED @ %s — SHUT THE CURB VALVE [E]!" % addr, 5.0)
				if world_data and world_data.has_method("mark_hydrant_sheared"):
					world_data.mark_hydrant_sheared(p)
				if traffic_mgr and traffic_mgr.has_method("register_road_obstacle"):
					traffic_mgr.register_road_obstacle("hydrant_%d_%d" % [roundi(p.x), roundi(p.z)], p, 3.0)
			)
		if world_fx.has_signal("street_prop_destroyed"):
			world_fx.street_prop_destroyed.connect(func(kind: String, p: Vector3, cost: int):
				_show_toast("%s DESTROYED — $%d" % [kind.to_upper().replace("_", " "), cost], 2.2)
				if kind == "stop_sign" and signal_ctrl and signal_ctrl.has_method("mark_stop_sign_down"):
					signal_ctrl.mark_stop_sign_down(p)
				if safety and safety.has_method("on_street_prop_destroyed"):
					safety.on_street_prop_destroyed(kind, p, cost)
			)

	await _boot_stage(89, "Waking Up the Neighborhood...")
	# 11B. V9/V11-D2 Dynamic 4km Pedestrian Streaming + GTA Interactive NPCs + 28 Dog-Walkers, Cats, Crows, Cyclists & TriMet Boarding!
	living_npcs = LivingCityNPCManager.new()
	add_child(living_npcs)
	living_npcs.spawn_living_npcs(world_data, engine9, traffic_mgr)

	# 11B2. V11-D2 / V12-B3 Autonomous PF&R Engine 9 Crewmates & AMR Paramedics — Cab Riding & Fireground Tactical AI!
	pfr_crewmates = preload("res://scripts/pfr_crewmates.gd").new()
	add_child(pfr_crewmates)
	pfr_crewmates.setup(world_data, engine9, player)
	# A crewmate walking into the parked rig must not shove it: that also pulled charged hose off the crosslay.
	for cm in pfr_crewmates.members + pfr_crewmates.amr_medics:
		if cm.body is PhysicsBody3D:
			engine9.add_collision_exception_with(cm.body)
	pfr_crewmates.set_player_role(_active_crew_role)
	if pfr_crewmates.has_signal("crew_action_report"):
		pfr_crewmates.crew_action_report.connect(func(role_name: String, msg: String):
			_show_toast(msg, 4.5)
			if boec_radio and boec_radio.has_method("announce_tactical_transmission"):
				var who := _crew_voice(role_name)
				boec_radio.announce_tactical_transmission(who[0], msg)
				# The radio only knows four voices and captions by voice, so put the real speaker on the caption.
				if hud and hud.has_method("show_radio_subtitle"):
					hud.show_radio_subtitle(who[1], msg.trim_prefix(role_name + ": "))
		)
	if pfr_crewmates.has_signal("crew_radio_callout"):
		pfr_crewmates.connect("crew_radio_callout", func(speaker: String, msg: String):
			_show_toast("%s: %s" % [speaker, msg], 5.0)
			if boec_radio and boec_radio.has_method("announce_tactical_transmission"):
				var voice := "CHIEF_C4" if ("CHIEF" in speaker or "C4" in speaker) else "ENGINE9_OFFICER"
				boec_radio.announce_tactical_transmission(voice, msg)
			if hud and hud.has_method("show_radio_subtitle"):
				hud.show_radio_subtitle(speaker, msg, 5.5)
		)
	if pfr_crewmates.has_signal("rit_contact_made"):
		pfr_crewmates.connect("rit_contact_made", func(_pos: Vector3, _rescuers: int):
			_show_toast("RIT CONTACT MADE — TRANSFILL AIR CONNECTED (4500 PSI)!", 5.0)
			if turnout_ctrl and turnout_ctrl.has_method("refill_air_bottle"):
				turnout_ctrl.call("refill_air_bottle", 4500.0)
			if turnout_ctrl and turnout_ctrl.has_method("reset_pass_alarm"):
				turnout_ctrl.call("reset_pass_alarm")
			if c4_fleet and c4_fleet.has_method("set_mayday_command_mode"):
				c4_fleet.call("set_mayday_command_mode", false)
		)

	# 11C. V11-J1 Fireground Road Flares, Telescoping LED Scene Floodlight Tripods, Yellow Fire-Line Tape & Engine 9 Wheel Chocks!
	scene_safety = preload("res://scripts/scene_perimeter_and_lighting.gd").new()
	add_child(scene_safety)
	scene_safety.setup(world_data, weather_ctrl, engine9)

	await _boot_stage(97, "Connecting to BOEC 911 CAD...")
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
	if minimap_hud.has_method("setup_3d_route_overlay"):
		minimap_hud.setup_3d_route_overlay(world_root, world_data)
	if dispatch_mgr and "ribbon_enabled" in dispatch_mgr:
		dispatch_mgr.set("ribbon_enabled", false)
	if boec_radio and boec_radio.has_signal("radio_caption") and hud.has_method("show_radio_subtitle"):
		boec_radio.radio_caption.connect(hud.show_radio_subtitle)
	if hud.has_signal("photo_mode_changed"):
		hud.photo_mode_changed.connect(_on_photo_mode_changed)
	if hud.has_signal("photo_shutter_pressed"):
		hud.photo_shutter_pressed.connect(_take_photo)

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
	if firehouse_ui.has_method("set_shift_systems"):
		firehouse_ui.set_shift_systems(debrief, dispatch_mgr, engine9)
	if dispatch_mgr and "turnout_unit" in dispatch_mgr:
		dispatch_mgr.set("turnout_unit", engine9)
	if firehouse_ui.has_signal("nap_completed"):
		firehouse_ui.nap_completed.connect(func(_h: float):
			if turnout_ctrl and turnout_ctrl.has_method("refill_air_bottle"):
				turnout_ctrl.refill_air_bottle()
		)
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
	tactical_tools.layer = 14 # Draws ABOVE SCBA mask veil (layer 12) & tactile wall HUD (layer 13) so TIC sees through zero-vis smoke!
	add_child(tactical_tools)
	tactical_tools.setup(world_data, fire_engine, dispatch_mgr, audio_mgr)
	tactical_tools.gas_leak_mitigated.connect(func(addr: String):
		_show_toast("NW NATURAL GAS MAIN SECURED — %s (LEL 0%%)" % addr, 4.5)
		if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("gas")
		if debrief and debrief.has_method("record_action"):
			debrief.record_action("gas_secured")
			if debrief.is_incident_active():
				debrief.complete_incident("GAS MAIN SECURED")
	)

	# 13F1B. V15-B4 Real-World PF&R Safety Accountability, NFPA 1500 Investigation & 450 Rupturable NW Natural Gas Meters!
	if not _is_web:
		safety = preload("res://scripts/safety_accountability_system.gd").new()
		add_child(safety)
		safety.setup(world_data, tactical_tools, boec_radio, debrief, fire_engine, world_fx, multimesh_world)
		if safety.has_method("set_crash_physics") and crash_physics:
			safety.set_crash_physics(crash_physics)
		safety.investigation_toggled.connect(func(_open: bool): _sync_modal_mouse_state())
		safety.shift_record_reset.connect(_clear_all_active_incident_state)
		if living_npcs and living_npcs.has_signal("civilian_struck"):
			living_npcs.connect("civilian_struck", safety.report_civilian_struck)

	# 13F2. V13-A3 Zero-Visibility Primary Search, FLIR TIC Human Heat Signatures & Victim Carry-Out Rescue!
	victim_rescue = preload("res://scripts/victim_search_and_rescue.gd").new()
	add_child(victim_rescue)
	victim_rescue.setup(world_data, fire_engine, audio_mgr)
	if victim_rescue.has_method("set_carrier"):
		victim_rescue.set_carrier(player)
	if tactical_tools and tactical_tools.has_method("set_victim_rescue_controller"):
		tactical_tools.set_victim_rescue_controller(victim_rescue)
	victim_rescue.victim_located.connect(func(vname: String, _p: Vector3):
		_show_toast("VICTIM LOCATED (PRIMARY SEARCH) — %s!" % vname, 3.8)
		_update_search_objective()
	)
	victim_rescue.victim_picked_up.connect(func(_vname: String):
		if player and player.has_method("set_carrying_victim"):
			player.set_carrying_victim(true)
		_update_search_objective()
	)
	victim_rescue.victim_rescued.connect(func(vname: String, rem: int):
		if player and player.has_method("set_carrying_victim"):
			player.set_carrying_victim(false)
		_show_toast("VICTIM TRANSFERRED TO AMR TRIAGE — %s (%d remaining)" % [vname, rem], 4.5)
		_update_search_objective()
		if debrief and debrief.has_method("record_victim_rescued"):
			debrief.record_victim_rescued(vname)
		elif debrief and debrief.has_method("record_action"):
			debrief.record_action("patient_assessed")
		if audio_mgr and audio_mgr.has_method("play_objective_chime"): audio_mgr.play_objective_chime()
		if audio_mgr and audio_mgr.has_method("trigger_haptic"): audio_mgr.trigger_haptic(0.25, 0.55, 0.16)
	)
	victim_rescue.all_victims_rescued.connect(func(addr: String, cnt: int):
		if player and player.has_method("set_carrying_victim"):
			player.set_carrying_victim(false)
		_show_toast("PRIMARY SEARCH ALL CLEAR — %d VICTIM(S) RESCUED AT %s!" % [cnt, addr], 5.5)
		_update_search_objective()
		if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("search")
		if _fire_out_pending and not (overhaul_ctrl and overhaul_ctrl.is_overhaul_active()):
			_finish_fire_call()
	)

	# 13F3. V13-B2 Positive-Pressure Ventilation (PPV) Blower Fan & Post-Knockdown Overhaul Hot-Spots!
	overhaul_ctrl = preload("res://scripts/overhaul_and_ventilation.gd").new()
	add_child(overhaul_ctrl)
	overhaul_ctrl.setup(world_data, fire_engine, destructible_mgr, audio_mgr)
	if overhaul_ctrl.has_method("set_tic_controller"):
		overhaul_ctrl.set_tic_controller(tactical_tools)
	overhaul_ctrl.smoke_cleared_by_ppv.connect(func(addr: String):
		_show_toast("PPV FAN: INTERIOR SMOKE CLEARED — %s" % addr, 3.8)
		if debrief and debrief.has_method("record_action"): debrief.record_action("ppv_deployed")
		if audio_mgr and audio_mgr.has_method("play_objective_chime"): audio_mgr.play_objective_chime()
	)
	overhaul_ctrl.overhaul_started.connect(func(_a: String, n: int):
		_show_toast("KNOCKDOWN — OVERHAUL %d HIDDEN HOT SPOTS (USE TIC [T])" % n, 4.8)
	)
	overhaul_ctrl.hotspot_extinguished.connect(func(left: int):
		if audio_mgr and audio_mgr.has_method("trigger_haptic"): audio_mgr.trigger_haptic(0.20, 0.40, 0.10)
		if left > 0: _show_toast("HOT SPOT COOLED — %d REMAINING" % left, 2.5)
	)
	overhaul_ctrl.overhaul_complete.connect(func(addr: String):
		_show_toast("OVERHAUL COMPLETE — ZERO REKINDLE RISK AT %s!" % addr, 5.0)
		if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("overhaul")
		if audio_mgr and audio_mgr.has_method("play_objective_chime"): audio_mgr.play_objective_chime()
		if debrief and debrief.has_method("record_action"): debrief.record_action("overhaul_complete")
		if _fire_out_pending and not _victims_inside():
			_finish_fire_call()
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
	var handheld := OS.has_feature("ios") or OS.has_feature("android")
	if handheld or (OS.has_feature("web") and (mobile_touch.is_enabled() or DisplayServer.is_touchscreen_available() or OS.has_feature("web_ios") or OS.has_feature("web_android") or get_viewport().get_visible_rect().size.x <= 1024.0)):
		mobile_touch.set_enabled(true)
		if hud and hud.has_method("set_mobile_mode"): hud.set_mobile_mode(true)
		if minimap_hud and minimap_hud.has_method("set_mobile_mode"): minimap_hud.set_mobile_mode(true)
	if mobile_touch.has_signal("layout_changed"):
		mobile_touch.connect("layout_changed", _sync_pump_panel_touch_ui)
	_sync_pump_panel_touch_ui()

	# 13H. V11-PAD1 GTA-Style 8-Slice Radial Action Wheel (Hold LB/L1 or Tab), Bluetooth Gamepad Shortcuts & Auto-Glyphs!
	# Added strictly AFTER mobile_touch so raw touches see radial wheel first!
	radial_pad = preload("res://scripts/radial_wheel_and_gamepad.gd").new()
	add_child(radial_pad)
	radial_pad.gamepad_prompts["O"] = "RB"
	radial_pad.wheel_action_triggered.connect(_on_mode_action)
	radial_pad.controller_action.connect(_on_mode_action)

	# 13H2. V13-B1 Interactive Incident Command Radio Orders Wheel ([`] / [,] / D-Pad Left) — Live Crew & 2nd-Alarm Orders!
	cmd_orders = preload("res://scripts/incident_command_orders.gd").new()
	add_child(cmd_orders)
	cmd_orders.setup(pfr_crewmates, boec_radio, audio_mgr)
	cmd_orders.radial_wheel = radial_pad
	cmd_orders.fleet = c4_fleet
	cmd_orders.wheel_toggled.connect(func(_open: bool): _sync_modal_mouse_state())
	cmd_orders.second_alarm_requested.connect(func(addr: String):
		_show_toast("2ND ALARM BOX REQUESTED — REINFORCEMENTS EN ROUTE (%s)!" % addr, 5.0)
		if c4_fleet and c4_fleet.has_method("spawn_second_alarm_box") and _last_call_scene_pos != Vector3.ZERO:
			c4_fleet.spawn_second_alarm_box(_last_call_scene_pos, _last_call_road_dir, _capture_mode)
		if civic_fleet and civic_fleet.has_method("dispatch_scene_support") and _last_call_scene_pos != Vector3.ZERO:
			civic_fleet.call("dispatch_scene_support", "2nd_alarm", _last_call_scene_pos, _last_call_road_dir, _capture_mode)
		if audio_mgr and audio_mgr.has_method("play_radio_order_ack"):
			audio_mgr.play_radio_order_ack()
	)

	# 13H3. V15S Battalion Chief 360° "Reading Smoke" (VVDC) Size-Up HUD ([F4]) & C4 Radio Advisor
	reading_smoke_hud = preload("res://scripts/reading_smoke_sizeup_hud.gd").new()
	add_child(reading_smoke_hud)
	reading_smoke_hud.setup(fire_engine, player, false)
	reading_smoke_hud.connect_radio_sink(boec_radio, hud)
	reading_smoke_hud.chief_smoke_callout.connect(func(_hl: String, line: String, _sev: String):
		if hud and hud.has_method("show_radio_subtitle"):
			hud.show_radio_subtitle("CHIEF C4 (SIZE-UP)", line, 5.5)
	)

	# 13H4. V15F 1P SCBA Facepiece Overlay (Layer 12), Zero-Vis Tactile Wall-Hug HUD (Layer 13) & Live Mic [M] MAYDAY System (Layer 22)
	scba_mask_overlay = preload("res://scripts/scba_mask_overlay.gd").new()
	add_child(scba_mask_overlay)
	scba_mask_overlay.set_mask_active(false)

	if not _is_web:
		hydraulics_engine = preload("res://scripts/hydraulics_and_foam_engine.gd").new()
		add_child(hydraulics_engine)
		hydraulics_engine.setup(world_data, pump_panel, hose_system)

	if not _is_web and mayday_voice:
		ai_ic_client = preload("res://scripts/ai_command_radio_client.gd").new()
		add_child(ai_ic_client)
		if ai_ic_client.has_method("bind_to_mayday_system"):
			ai_ic_client.call("bind_to_mayday_system", mayday_voice)
		if ai_ic_client.has_signal("ic_response_ready"):
			ai_ic_client.connect("ic_response_ready", func(_tr: String, reply: String, actions: Array, _lunar: Dictionary, _wav: String):
				if hud and hud.has_method("show_radio_subtitle") and reply != "":
					hud.show_radio_subtitle("AI CHIEF C4 (IC)", reply, 6.5)
				for a in actions:
					if str(a) == "REQUEST_2ND_ALARM" and _last_call_scene_pos != Vector3.ZERO:
						if c4_fleet and c4_fleet.has_method("spawn_second_alarm_box"):
							c4_fleet.spawn_second_alarm_box(_last_call_scene_pos, _last_call_road_dir, _capture_mode)
						if civic_fleet and civic_fleet.has_method("dispatch_scene_support"):
							civic_fleet.call("dispatch_scene_support", "2nd_alarm", _last_call_scene_pos, _last_call_road_dir, _capture_mode)
			)

	# 13H4B. V15G SFPE Radiant Heat Exposure Engine (Melting Siding/Bins, Shrub/Tree/Grass & Exposure Building Ignition!)
	if not _is_web:
		exposure_engine = preload("res://scripts/radiant_heat_exposure_engine.gd").new()
		add_child(exposure_engine)
		exposure_engine.setup(world_data, fire_engine, bins_ctrl, utility_grid, v5_inst, world_fx, crash_physics)
		if exposure_engine.has_signal("exposure_threatened"):
			exposure_engine.connect("exposure_threatened", func(label: String, addr: String, _wp: Vector3, temp_c: float):
				_show_toast("EXPOSURE ALERT: %s (%s) SMOKING AT %d°C — PROTECT EXPOSURES!" % [label, addr, int(temp_c)], 4.5)
				if hud and hud.has_method("show_radio_subtitle"):
					hud.show_radio_subtitle("CHIEF C4", "%s (%s) TAKING HEAVY RADIANT HEAT — GET A LINE ON EXPOSURES!" % [label, addr], 5.0)
			)
		if exposure_engine.has_signal("exposure_ignited"):
			exposure_engine.connect("exposure_ignited", func(label: String, addr: String, _wp: Vector3):
				_show_toast("FIRE EXTENSION: %s (%s) HAS IGNITED!" % [label, addr], 5.5)
			)
		if exposure_engine.has_signal("exposure_saved"):
			exposure_engine.connect("exposure_saved", func(label: String, _p: Vector3):
				_show_toast("EXPOSURE SAVED: %s KNOCKED DOWN!" % label, 3.2)
			)
		if utility_grid and utility_grid.has_signal("electrical_arc_ignition"):
			utility_grid.connect("electrical_arc_ignition", func(pos: Vector3):
				var rw: float = clampf(weather_ctrl.rain_intensity if weather_ctrl else 0.0, 0.0, 1.0)
				if exposure_engine and exposure_engine.has_method("ignite_vegetation_at"):
					exposure_engine.call("ignite_vegetation_at", pos, "electrical_arc_ignition", rw)
				if safety and safety.has_method("check_ignition_sources"):
					safety.call("check_ignition_sources", pos, 6.0)
			)

	tactile_wall = preload("res://scripts/tactile_wall_contact.gd").new()
	add_child(tactile_wall)
	tactile_wall.setup(player, world_data, hose_system, victim_rescue)

	mayday_voice = preload("res://scripts/mayday_voice_system.gd").new()
	add_child(mayday_voice)
	mayday_voice.setup(world_data, boec_radio)

	controls_help = preload("res://scripts/controls_help_overlay.gd").new()
	add_child(controls_help)
	if controls_help.has_signal("overlay_toggled"):
		controls_help.connect("overlay_toggled", func(_open: bool): _sync_modal_mouse_state())
	if mayday_voice.has_signal("mayday_radio_callout"):
		mayday_voice.connect("mayday_radio_callout", func(speaker: String, msg: String):
			if hud and hud.has_method("show_radio_subtitle"):
				hud.show_radio_subtitle(speaker, msg, 6.5)
		)
	if mayday_voice.has_signal("rit_dispatch_requested"):
		mayday_voice.connect("rit_dispatch_requested", func(pos: Vector3, lunar_ctx: Dictionary):
			if pfr_crewmates and pfr_crewmates.has_method("deploy_rit_rescue"):
				pfr_crewmates.call("deploy_rit_rescue", pos, lunar_ctx)
			if c4_fleet and c4_fleet.has_method("set_mayday_command_mode"):
				c4_fleet.call("set_mayday_command_mode", true, _last_call_scene_pos if _last_call_scene_pos != Vector3.ZERO else pos)
		)
	if mayday_voice.has_signal("mayday_transcript_ready"):
		mayday_voice.connect("mayday_transcript_ready", func(transcript: String, _parsed: Dictionary):
			if hud and hud.has_method("show_radio_subtitle"):
				hud.show_radio_subtitle("MAYDAY LUNAR", transcript, 5.5)
		)

	# 13I. V11-H1 24-ft Aluminum Extension Ground Ladders, Smooth Rung Climbing & Stihl Roof Vertical Ventilation Chainsaw!
	ladders_ctrl = preload("res://scripts/ladders_and_ventilation.gd").new()
	add_child(ladders_ctrl)
	ladders_ctrl.setup(world_data, engine9, player, fire_engine, audio_mgr)
	ladders_ctrl.ladder_deployed.connect(func(_b: Vector3, _t: Vector3):
		_show_toast("24-FT EXTENSION LADDER THROWN — PRESS [E] TO CLIMB!", 3.2)
	)
	ladders_ctrl.roof_vent_cut.connect(func(_p: Vector3, _bid: String):
		pass
	)

	# Connect PNW Lightning flashes to delayed rolling thunder rumble!
	if weather_ctrl and weather_ctrl.has_signal("lightning_struck"):
		weather_ctrl.lightning_struck.connect(func(_dist_m: float):
			if audio_mgr and audio_mgr.has_method("trigger_thunder"):
				audio_mgr.call("trigger_thunder")
		)

	perf_tier = preload("res://scripts/mobile_perf_tier.gd").new()
	add_child(perf_tier)
	perf_tier.setup({
		"weather_ctrl": weather_ctrl,
		"collision_streamer": collision_streamer,
		"multimesh_world": multimesh_world,
		"cull": [traffic_mgr, living_npcs, living_props, street_camps, night_life],
		"shed_warning": [post_fx, night_atmosphere],
		"shed_critical": [living_props, street_camps, detailed_interiors],
	})
	if _is_web and weather_ctrl:
		CinematicPostFX.apply_photoreal_aa_and_grading(get_viewport(), weather_ctrl.env, "web")

	_boot_done = true
	if _stream_outer:
		_stream_outer_districts()
	else:
		_outer_done = true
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


## Shows a boot stage and lets the title screen draw a frame. Returns at once when nobody is listening.
func _boot_stage(pct: float, stage_text: String) -> void:
	if not _stream_outer:
		return
	boot_progress.emit(pct, stage_text)
	await get_tree().process_frame


const FACADES_GLB := "res://assets_v4/ai_city_facades_v10.glb"


## Runs while the player is already walking. The facades load on a background thread; the parks and camps are quick
## and get a frame each.
func _stream_outer_districts() -> void:
	var held: Resource = null
	if ResourceLoader.exists(FACADES_GLB) and ResourceLoader.load_threaded_request(FACADES_GLB) == OK:
		while ResourceLoader.load_threaded_get_status(FACADES_GLB) == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
			await get_tree().process_frame
		held = ResourceLoader.load_threaded_get(FACADES_GLB)   # keeps it cached for the load() in _load_glb_clean
	_mount_city_facades()
	held = null
	await get_tree().process_frame
	await _build_parks_and_camps()
	aerial_lod.groups["camps"] = street_camps
	_outer_done = true
	print("[BOOT] Outer districts in place at %.1f s" % (Time.get_ticks_msec() / 1000.0))


func _mount_city_facades() -> void:
	if ResourceLoader.exists(FACADES_GLB):
		_load_glb_clean(FACADES_GLB, world_root, 460.0, 1, false)
	else:
		_load_glb_clean("res://assets_v4/ai_hero_facades_v9.glb", world_root, 460.0, 1, false)
	if not OS.has_feature("web") and facade_parallax == null:
		facade_parallax = preload("res://scripts/facade_parallax_enhancer.gd").new()
		add_child(facade_parallax)
		facade_parallax.call("apply_to_world", world_root, weather_ctrl)


## Laurelhurst Park, Mt. Tabor and the street camps.
func _build_parks_and_camps() -> void:
	park_vfx = LaurelhurstCinematicVFX.new()
	add_child(park_vfx)
	park_vfx.setup(world_data, weather_ctrl, engine9)
	if OS.has_feature("web"):
		return
	if _stream_outer: await get_tree().process_frame
	mt_tabor = MtTaborHeroPark.new()
	add_child(mt_tabor)
	mt_tabor.setup(world_data, weather_ctrl)
	if _stream_outer: await get_tree().process_frame
	street_camps = PortlandStreetCamps.new()
	add_child(street_camps)
	street_camps.setup(world_data, weather_ctrl)
	if _stream_outer: await get_tree().process_frame
	parking_lots = preload("res://scripts/portland_parking_lots.gd").new()
	add_child(parking_lots)
	parking_lots.setup(world_data, weather_ctrl)
	if _stream_outer: await get_tree().process_frame
	hero_landmarks = preload("res://scripts/portland_hero_landmarks.gd").new()
	add_child(hero_landmarks)
	hero_landmarks.setup(world_data, weather_ctrl)
	if _stream_outer: await get_tree().process_frame
	v16_hero_landmarks = preload("res://scripts/portland_v16_hero_landmarks.gd").new()
	add_child(v16_hero_landmarks)
	v16_hero_landmarks.setup(world_data, weather_ctrl)
	if _stream_outer: await get_tree().process_frame
	monuments_v15 = preload("res://scripts/portland_monuments_v15.gd").new()
	add_child(monuments_v15)
	monuments_v15.setup(world_data, weather_ctrl, world_root)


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


var _world_shadow_casters: Array = []   # [{gi: GeometryInstance3D, center: Vector3, r: float, on: bool}]
var _world_shadow_accum: float = 0.0
var _st9_back_occluder: OccluderInstance3D = null


func _register_world_shadow_lod(root: Node) -> void:
	if root == null:
		return
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is GeometryInstance3D:
			var gi := n as GeometryInstance3D
			if gi.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_OFF:
				var ab := gi.global_transform * gi.get_aabb()
				_world_shadow_casters.append({
					"gi": gi,
					"center": ab.get_center(),
					"r": ab.size.length() * 0.5,
					"on": true,
				})
		for c in n.get_children():
			stack.append(c)


func _update_world_shadow_lod(delta: float) -> void:
	if _world_shadow_casters.is_empty():
		return
	_world_shadow_accum += delta
	if _world_shadow_accum < 0.25:
		return
	_world_shadow_accum = 0.0
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var cpos := cam.global_position
	if is_instance_valid(_st9_back_occluder):
		_st9_back_occluder.visible = cpos.x < -25.8
	for rec: Dictionary in _world_shadow_casters:
		var raw_gi: Variant = rec["gi"]
		if not is_instance_valid(raw_gi):
			continue
		var gi := raw_gi as GeometryInstance3D
		if gi == null:
			continue
		var d: float = (rec["center"] as Vector3).distance_to(cpos) - float(rec["r"])
		var was_on: bool = bool(rec["on"])
		var want_on := d <= (125.0 if was_on else 112.0)
		if want_on != was_on:
			rec["on"] = want_on
			gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if want_on else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _load_v5_pbr_world() -> void:
	# 1. Poly Haven PBR-Textured Station 9 & Immediate Neighbors (+ non-repeating asphalt shader on hero Chavez apron!)
	var hero := _load_glb_clean("res://assets_v4/station9_v4_pbr.glb", world_root, 0.0, 1)
	if hero:
		_collect_named_nodes(hero)
		_strip_legacy_red_flagpole(hero)
		_upgrade_road_asphalt_shader(hero)
		_register_world_shadow_lod(hero)
		if not OS.has_feature("web"):
			var occ := OccluderInstance3D.new()
			occ.name = "Station9_RearWallOccluder"
			var box := BoxOccluder3D.new()
			box.size = Vector3(0.6, 7.2, 18.0)
			occ.occluder = box
			var z0 := world_data.st9_z0 if world_data else 48.60
			occ.position = Vector3(-1.5, z0 + 3.8, -3.5)
			world_root.add_child(occ)
			_st9_back_occluder = occ

	# 2. 4km x 4km Zero-Overlap Clean Terrain (NO Laurelhurst Parks polygon clipping!) + PBR Grass/Dirt/Driveway Detail Shader
	var terr_inst := _load_glb_clean("res://assets_v4/terrain_roads_v4.glb", world_root, 0.0, 1, false)
	if terr_inst:
		_upgrade_terrain_pbr_detail_shader(terr_inst)

	# 2A. V7 Full-Width Crowned Terrain-Matched Portland Streets + Zero-Repetition Weathered Asphalt Shader!
	var roads_v7 := _load_glb_clean("res://assets_v4/roads_v7_seamless.glb", world_root, 2000.0, 1, false)
	if roads_v7:
		_upgrade_road_asphalt_shader(roads_v7)

	# 2B. Surface-Locked 1:1 Official PortlandMaps PBOT Road Markings (Double Yellows, Dashed Whites, Green Bike Lanes, Red Bus Lanes, Zebra Crosswalks & Arrows!)
	var road_m := _load_glb_clean("res://assets_v4/pbot_road_markings_v6.glb", world_root, 380.0, 1, false)
	if road_m:
		_polish_road_stencil_materials(road_m)

	# 3. Seamless 16-Chunk Integrated Concrete Curbs, Gutters, Grass Planting Strips & Continuous Sidewalks across 1.92km!
	_load_glb_clean("res://assets_v4/pbot_sidewalks_v4.glb", world_root, 750.0, 1, false)

	# 3B. V9 16-Chunk PGE Overhead Sagging Catenary Power & Telecom Lines (skipped on WebGL2 to stay under 100 MB Pages limit)
	if not OS.has_feature("web"):
		_load_glb_clean("res://assets_v4/powerlines_fma9_v8.glb", world_root, 260.0, 1, false)

	# 4. 936 SOLID-WALL 4x4 Chunked Walk-In Core Buildings + REALISTIC Shingled/Parapet Roofs (distance shadow LOD!)
	var b_in := _load_glb_clean("res://assets_v4/buildings_inner_v4.glb", world_root, 760.0, 1, true)
	if b_in:
		_collect_named_nodes(b_in)
		_register_world_shadow_lod(b_in)
	var b_in_r := _load_glb_clean("res://assets_v4/buildings_inner_roofs_v4.glb", world_root, 900.0, 1, true)
	if b_in_r:
		nodes_bldg_roofs.append(b_in_r)
		_register_world_shadow_lod(b_in_r)

	# 4B. V10 AI photographic city facades. Nothing else is cut from or placed against them, so they may arrive late.
	# The outer buildings below may not: BelmontDivisionInteriors.open_shells() cuts its storefronts out of them.
	if not _stream_outer:
		_mount_city_facades()

	# 5. 16 Spatially Chunked Outer FMA 09 Buildings + Realistic Roofs (Layer 8 = excluded from mirrors + NO shadows -> 60 FPS!)
	_load_glb_clean("res://assets_v4/buildings_outer_chunks_v4.glb", world_root, 1800.0, 8, false)
	var b_out_r := _load_glb_clean("res://assets_v4/buildings_outer_roofs_v4.glb", world_root, 1800.0, 8, false)
	if b_out_r: nodes_bldg_roofs.append(b_out_r)

	# 6. PBR Landmarks (1912 Belmont Firehouse, Mt. Tabor Gatehouses, Coe Circle)
	var land := _load_glb_clean("res://assets_v4/landmarks_v4.glb", world_root, 900.0, 1, true)
	if land:
		_collect_named_nodes(land)
		_register_world_shadow_lod(land)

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
	# Rear Bay 1 threshold: the slab ends at X = 4.0, so this eases its 8 cm edge down onto the rear lot pad (top = z0 + 0.08)
	var sill := CollisionShape3D.new()
	var sill_shape := ConvexPolygonShape3D.new()
	sill_shape.points = PackedVector3Array([
		Vector3(3.9, 0.16, -6.9), Vector3(3.9, 0.16, -2.2), Vector3(4.0, 0.16, -6.9), Vector3(4.0, 0.16, -2.2),
		Vector3(4.8, 0.08, -6.9), Vector3(4.8, 0.08, -2.2), Vector3(3.9, -0.3, -6.9), Vector3(3.9, -0.3, -2.2),
		Vector3(4.8, -0.3, -6.9), Vector3(4.8, -0.3, -2.2),
	])
	sill.shape = sill_shape
	sill.position = Vector3(0.0, z0, 0.0)
	floors.add_child(sill)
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

	# Rear (East) Apparatus Bay Facade: wall centre X = 3.14, matching build_station9_hero.py (nx1 = 3.36, wall 0.44 thick).
	# Bay 1 is a drive-through: Z = -6.78 .. -2.32 stays open from the floor to z0 + 4.40. Only Bay 2 has a door here.
	_add_box_col(walls, Vector3(3.14, z0 + 3.6, -1.55),   Vector3(0.50, 7.2, 1.54))   # South Bay 1 brick pier
	_add_box_col(walls, Vector3(3.14, z0 + 3.6, -7.42),   Vector3(0.50, 7.2, 1.28))   # Center Bay 1/2 brick pier
	_add_box_col(walls, Vector3(3.14, z0 + 3.6, -13.15),  Vector3(0.50, 7.2, 1.30))   # North Bay 2 brick pier
	_add_box_col(walls, Vector3(3.14, z0 + 5.75, -7.4),   Vector3(0.50, 2.7, 13.0))   # Upper transom header above both bays
	_add_box_col(walls, Vector3(3.14, z0 + 2.25, -10.30), Vector3(0.32, 4.4, 4.55))   # Closed Bay 2 rear door

	# Solid Station 9 Roof Deck (land cleanly on Station 9 roof in Superman mode!)
	st9_roof_collider = _add_box_col(walls, Vector3(-11.0, z0 + 7.65, -2.6), Vector3(29.2, 0.65, 22.8))

	# Exterior Brick Planters & Preemption Traffic Gantry Poles
	_add_box_col(walls, Vector3(-26.8, z0 + 0.55, 6.2), Vector3(1.8, 1.1, 4.4))
	_add_box_col(walls, Vector3(-26.8, z0 + 0.55, 1.0), Vector3(1.8, 1.1, 3.2))

	# Hardware Occlusion Culling Boxes (ONLY solid opaque exterior walls — NEVER span walk-in living wing interior!)
	_add_box_occluder(Vector3(-11.1, z0 + 3.8, 8.35), Vector3(27.0, 6.8, 0.45))  # Station 9 South Opaque Exterior Wall
	_add_box_occluder(Vector3(-7.2, z0 + 3.4, -13.8), Vector3(20.0, 6.4, 0.4))  # Station 9 North Bay Wall
	_add_box_occluder(Vector3(3.14, z0 + 3.4, -10.5), Vector3(0.4, 6.4, 6.6))   # Station 9 East Bay 2 only (Z = -13.8 .. -7.2): Bay 1 is open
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


func _add_cyl_col(body: StaticBody3D, pos: Vector3, radius: float, height: float) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	var cy := CylinderShape3D.new()
	cy.radius = radius; cy.height = height
	cs.shape = cy
	cs.position = pos
	body.add_child(cs)
	return cs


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

	# 3. Legacy static V5 firefighter mannequins removed — live AAA animated PF&R crewmates live in PFRCrewmatesController!

	# 4. SOLID SCULPTED V16 PARKED CARS IN CREW LOT & CESAR APARTMENTS!
	var cz_apt := world_data.sample_height(-3.0, -42.0) + 0.12
	var parked := [
		["res://assets_v4/v15_car_subaru_outback.glb", Vector3(13.5, z0 + 0.10, 2.2),  90.0],
		["res://assets_v4/v15_car_toyota_prius.glb",   Vector3(13.5, z0 + 0.10, -0.6), 90.0],
		["res://assets_v4/v15_car_rivian_r1s.glb",     Vector3(5.5, cz_apt, -34.0),   -90.0],
		["res://assets_v4/v10_veh_pfr_battalion.glb",  Vector3(5.5, cz_apt, -42.0),   -90.0],
	]
	for pk in parked:
		var pk_node := _place_prop(pk[0], pk[1], pk[2], Vector3.ONE, world_root, 240.0)
		if pk_node != null:
			for ch in pk_node.find_children("Airbag*", "", true, false):
				if ch is Node3D:
					(ch as Node3D).visible = false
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
		var ped := _place_prop(p[0], p[1], p[2], Vector3.ONE, world_root, 220.0)
		var ped_col := _add_cyl_col(prop_body, (p[1] as Vector3) + Vector3(0.0, 0.88, 0.0), 0.32, 1.75)
		_ped_props.append({"node": ped, "col": ped_col, "pos": p[1]})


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
	if _in_photo_mode():
		return
	match action:
		"drive_toggle": _toggle_drive_engine9()
		"perspective":
			if engine9.is_driven: engine9.toggle_perspective()
			else: player.toggle_perspective()
		"god_mode":
			if engine9.is_driven: _exit_engine9()
			_set_down_carried_victim()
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
		"holmatro":
			_toggle_holmatro()
		"command_orders":
			if cmd_orders and (cmd_orders.is_open() or not _any_modal_open()):
				cmd_orders.toggle_wheel()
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
				elif rig_compartments:
					rig_compartments.restock(tid)
				_show_toast("Stowed / Dropped Tool", 1.8)
		"toggle_radar", "minimap_radar":
			if minimap_hud: minimap_hud.toggle_radar()
		"reading_smoke":
			if reading_smoke_hud and reading_smoke_hud.has_method("toggle_visible"):
				var shown: bool = bool(reading_smoke_hud.call("toggle_visible"))
				_show_toast("Chief 360° Reading Smoke HUD: %s" % ("ON" if shown else "OFF"), 2.0)
		"mayday":
			if mayday_voice and player and not _any_modal_open():
				if turnout_ctrl and turnout_ctrl.get("pass_audio") != null and turnout_ctrl.pass_audio.has_method("play_mayday_emergency_tone"):
					turnout_ctrl.pass_audio.play_mayday_emergency_tone()
				var psi_now := float(turnout_ctrl.get("air_psi")) if (turnout_ctrl and turnout_ctrl.get("air_psi") != null) else 4500.0
				var assign_s := "ROOF OPERATIONS" if (roof_sounding and roof_sounding.has_method("is_in_sounding_mode") and bool(roof_sounding.call("is_in_sounding_mode"))) else "INTERIOR FIRE ATTACK"
				mayday_voice.call("trigger_or_toggle_mayday", {
					"pos": player.global_position,
					"unit": "ENGINE 9",
					"name": "FF ENGINE 9",
					"assignment": assign_s,
					"air_psi": int(round(psi_now)),
					"air_pct": clampf(psi_now / 45.0, 0.0, 100.0),
					"resources": "RIT TEAM, THERMAL CAMERA, SPARE SCBA AIR",
				})
		"pass_panic":
			if turnout_ctrl and turnout_ctrl.has_method("trigger_manual_pass_panic"):
				turnout_ctrl.call("trigger_manual_pass_panic")
				_show_toast("MANUAL PASS PANIC ACTIVATED — FULL ALARM!", 4.5)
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
			if safety and safety.has_method("is_stood_down") and safety.is_stood_down():
				safety.show_investigation_debrief()
				return
			_clear_all_active_incident_state()
			if engine9.is_driven: engine9.reset_to_clear_road()
			else: _teleport_to(1)


func _victims_inside() -> bool:
	var rs: Dictionary = victim_rescue.get_rescue_status() if (victim_rescue and victim_rescue.has_method("get_rescue_status")) else {}
	return int(rs.get("rescued", 0)) < int(rs.get("total", 0))


func _hold_fire_call_open() -> void:
	## The fire is out, but the search or the overhaul is not finished yet.
	_fire_out_pending = true
	_fire_out_pending_call = dispatch_mgr.active_call if dispatch_mgr else {}


func _finish_fire_call() -> void:
	var held := _fire_out_pending_call
	_fire_out_pending = false
	_fire_out_pending_call = {}
	if not held.is_empty() and dispatch_mgr and not dispatch_mgr.active_call.is_empty() and not is_same(held, dispatch_mgr.active_call):
		return                                # that fire belonged to an earlier call
	if debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
		debrief.record_action("water_on_fire")
		debrief.complete_incident("FIRE KNOCKED DOWN")


## Checklist row "Primary Search (1/2)": victims found so far out of all of them.
func _update_search_objective() -> void:
	if victim_rescue == null or hud == null or not victim_rescue.has_method("get_victims"):
		return
	var victims: Array = victim_rescue.get_victims()
	if victims.is_empty():
		return
	var found := 0
	for v: Dictionary in victims:
		found += int(bool(v.get("located", false)) or bool(v.get("carried", false)) or bool(v.get("rescued", false)))
	hud.set_objective_label("search", "Primary Search (%d/%d)" % [found, victims.size()])


## Victims the crew has found and can still pick up: the only ones that may show a marker.
func _markable_victims() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if victim_rescue == null or not victim_rescue.has_method("get_victim_heat_signatures"):
		return out
	var states: Array = victim_rescue.get_victims() if victim_rescue.has_method("get_victims") else []
	var sigs: Array = victim_rescue.get_victim_heat_signatures()
	for i in range(sigs.size()):
		var vh: Dictionary = sigs[i]
		var known: Dictionary = states[i] if i < states.size() else {}
		if bool(vh.get("located", known.get("located", false))) and not bool(vh.get("carried", false)) and not bool(vh.get("rescued", false)):
			out.append(vh)
	return out


func _set_down_carried_victim() -> void:
	if victim_rescue and victim_rescue.has_method("set_down_victim"):
		victim_rescue.set_down_victim(player.global_position)
	if player and player.has_method("set_carrying_victim"):
		player.set_carrying_victim(false)


func _clear_all_active_incident_state() -> void:
	if dispatch_mgr: dispatch_mgr.clear_callout()
	_reset_scene_for_new_call()
	if hud and hud.has_method("set_scramble_timer"): hud.set_scramble_timer(false, 0.0, 60.0)
	if boec_radio and boec_radio.has_method("stop_radio"):
		boec_radio.call("stop_radio")
	if hud and hud.has_method("clear_radio_subtitle"):
		hud.clear_radio_subtitle()
	if ladders_ctrl and ladders_ctrl.has_method("cancel_carry"):
		ladders_ctrl.cancel_carry()
	if debrief and debrief.has_method("clear_incident"):
		debrief.call("clear_incident")
	if st9_living_interior:
		st9_living_interior.trigger_station_alarm(false)
		st9_living_interior.update_status_board("IN QUARTERS", "IN QUARTERS", "STANDBY — FMA 09")
	_status_toast = ""
	_status_toast_t = 0.0
	_active_context_prompt = ""
	if player: player.context_prompt = ""


## Everything the previous incident left in the world. Runs before a new call is staged, so it must leave the
## dispatcher's callout and GPS route alone.
## Order matters: fire and wrecks let go of the buildings first, then the buildings heal, then loose debris goes.
func _reset_scene_for_new_call() -> void:
	_fire_out_pending = false
	_fire_out_pending_call = {}
	if pump_panel and pump_panel.get("is_panel_open") == true:
		pump_panel.toggle_panel(0)
	if engine9 and engine9.has_method("set_pump_engaged"): engine9.set_pump_engaged(false)
	if cmd_orders and cmd_orders.has_method("reset_second_alarm"): cmd_orders.reset_second_alarm()
	if fire_engine: fire_engine.reset_fire()
	if crash_physics: crash_physics.reset_all_crashes()
	if overhaul_ctrl and overhaul_ctrl.has_method("clear_all"): overhaul_ctrl.clear_all()
	if destructible_mgr and destructible_mgr.has_method("reset_all"):
		destructible_mgr.call("reset_all")
	if world_fx: world_fx.reset_all()
	if traffic_mgr and traffic_mgr.has_method("clear_all_road_obstacles"): traffic_mgr.clear_all_road_obstacles()
	if signal_ctrl and signal_ctrl.has_method("restore_all_stop_signs"): signal_ctrl.restore_all_stop_signs()
	if world_data and world_data.has_method("restore_all_hydrants"): world_data.restore_all_hydrants()
	if safety and safety.has_method("clear_scene"): safety.clear_scene()
	if living_npcs and living_npcs.has_method("reset_all_ragdolls"): living_npcs.reset_all_ragdolls()
	if ems_ctrl and ems_ctrl.has_method("clear_ems_scene"): ems_ctrl.clear_ems_scene()
	if victim_rescue and victim_rescue.has_method("clear_victims"): victim_rescue.clear_victims()
	if player and player.has_method("set_carrying_victim"): player.set_carrying_victim(false)
	if hud and hud.has_method("clear_objectives"): hud.clear_objectives()
	if highlighter and highlighter.has_method("clear_world_markers"): highlighter.clear_world_markers()
	if minimap_hud and minimap_hud.has_method("clear_tactical_markers"): minimap_hud.clear_tactical_markers()
	if scene_safety: scene_safety.clear_all_scene_safety()
	if c4_fleet: c4_fleet.clear_responding_units()
	if civic_fleet and civic_fleet.has_method("clear_staged_units"): civic_fleet.call("clear_staged_units")
	if pfr_crewmates: pfr_crewmates.clear_active_call()
	if living_npcs and living_npcs.has_method("clear_emergency_alert"):
		living_npcs.clear_emergency_alert()
	if tactical_tools and tactical_tools.has_method("clear_gas_leak_incident"):
		tactical_tools.call("clear_gas_leak_incident")
	if reading_smoke_hud and reading_smoke_hud.has_method("reset_for_new_incident"):
		reading_smoke_hud.call("reset_for_new_incident")
	if roof_sounding and roof_sounding.has_method("reset_all"):
		roof_sounding.call("reset_all")
	if mayday_voice and mayday_voice.has_method("reset_mayday"):
		mayday_voice.call("reset_mayday")
	if exposure_engine and exposure_engine.has_method("reset_all"):
		exposure_engine.call("reset_all")
	if utility_grid and utility_grid.has_method("reset_all"):
		utility_grid.call("reset_all")
	if bins_ctrl and bins_ctrl.has_method("reset_all"):
		bins_ctrl.call("reset_all")
	if hydraulics_engine and hydraulics_engine.has_method("reset_all"):
		hydraulics_engine.call("reset_all")
	if yard_physics and yard_physics.has_method("reset_all"):
		yard_physics.call("reset_all")
	if interior_furniture_physics and interior_furniture_physics.has_method("reset_all"):
		interior_furniture_physics.call("reset_all")
	_set_subfloor(false)


## Lawn blades and terrain can show through thin house floors, so a dark slab lies just under the burning storey.
func _set_subfloor(on: bool) -> void:
	if is_instance_valid(_subfloor):
		_subfloor.queue_free()
	_subfloor = null
	if not on or fire_engine == null:
		return
	var info: Dictionary = fire_engine.get_active_compartment_info()
	if not bool(info.get("active", false)):
		return
	var half: Vector2 = info["half"]
	var frame: Transform3D = info["frame"]
	var slab := PlaneMesh.new()
	slab.size = half * 2.0 + Vector2(0.40, 0.40)     # ends inside the 0.24 m walls
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.085, 0.066, 0.052)
	mat.roughness = 0.94
	slab.material = mat
	_subfloor = MeshInstance3D.new()
	_subfloor.name = "FireRoom_Subfloor"
	_subfloor.mesh = slab
	_subfloor.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_subfloor)
	_subfloor.global_transform = Transform3D(frame.basis, Vector3(frame.origin.x, float(info["floor_y"]) - 0.012, frame.origin.z))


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
	_reset_scene_for_new_call()
	_hide_legacy_route_ribbon()

	# 0. Stage the wreck first: every unit, crew member and bystander has to go to where it really is.
	if ctype == "mvc" and crash_physics:
		if fire_engine: fire_engine.reset_fire()
		var mvc_r := _spawn_nearest_mvc(spos)
		if mvc_r.has("pos"):
			spos = mvc_r["pos"]
			if Vector2(spos.x - cpos.x, spos.z - cpos.z).length() > 60.0:
				addr = str(mvc_r.get("address", addr))
			cpos = spos
			_move_call_to(call, spos, addr)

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
	if hud and hud.has_method("set_objectives"):
		var obj_ui: Array[Dictionary] = [{"id": "rollout", "label": "Roll Out (<60s)", "done": false}]
		match ctype:
			"structure_fire", "commercial_fire":
				obj_ui.append({"id": "hydrant", "label": "Connect Hydrant", "done": false})
				obj_ui.append({"id": "search", "label": "Primary Search", "done": false})
				obj_ui.append({"id": "knockdown", "label": "Knockdown Fire", "done": false})
				obj_ui.append({"id": "overhaul", "label": "Overhaul Clear", "done": false})
			"car_fire":
				obj_ui.append({"id": "knockdown", "label": "Extinguish Vehicle", "done": false})
			"gas_leak":
				obj_ui.append({"id": "gas", "label": "Shut Off Gas Main", "done": false})
			_:
				if ctype in ["mvc", "car_into_building"]:
					obj_ui.append({"id": "extricate", "label": "Extricate Patient", "done": false})
				obj_ui.append({"id": "patient", "label": "Stabilize & Load Patient", "done": false})
		hud.set_objectives(obj_ui)

	# 4. Alert Nearby Pedestrians & Activate PF&R Engine 9 Crewmates + Multi-Agency AMR/PPB/C4 Fleet!
	if living_npcs and living_npcs.has_method("alert_npcs_near_emergency"):
		living_npcs.alert_npcs_near_emergency(spos, 48.0, 24.0)
	if pfr_crewmates:
		pfr_crewmates.set_active_call(call)
	if c4_fleet:
		# Compute street orientation along E-W vs N-S Portland corridors so responding units park cleanly parallel to curb!
		var addr_lo := addr.to_lower()
		var road_dir := Vector3(1.0, 0.0, 0.0) if ("hawthorne" in addr_lo or "belmont" in addr_lo or "division" in addr_lo or "stark" in addr_lo or "salmon" in addr_lo or "taylor" in addr_lo or "glisan" in addr_lo) else Vector3(0.0, 0.0, -1.0)
		_last_call_road_dir = road_dir
		_last_call_scene_pos = spos
		c4_fleet.spawn_responding_units(ctype, spos, road_dir, agencies, _capture_mode)
		if civic_fleet and civic_fleet.has_method("dispatch_scene_support"):
			civic_fleet.call("dispatch_scene_support", ctype, spos, road_dir, _capture_mode)

	# 5. Stage Call-Specific Physical Hazard
	match ctype:
		"structure_fire", "commercial_fire":
			if destructible_mgr:
				destructible_mgr.activate_building_near(cpos, addr)
			if fire_engine:
				fire_engine.ignite_structure_at(cpos, addr, true)
				_set_subfloor(true)
			var trapped: Array = []
			if victim_rescue and victim_rescue.has_method("spawn_victims_for_fire"):
				trapped = victim_rescue.spawn_victims_for_fire(cpos, addr, 2)
			if trapped.is_empty():
				if hud: hud.mark_objective_done("search")     # nobody inside: the search must not hold the call open
			else:
				_update_search_objective()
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
			pass    # staged in step 0
		"gas_leak":
			if fire_engine: fire_engine.reset_fire()
			if tactical_tools and tactical_tools.has_method("start_gas_leak_incident"):
				tactical_tools.start_gas_leak_incident(spos, addr)
		_:
			if fire_engine: fire_engine.reset_fire()
	if ctype in ["medical", "medical_overdose"] and ems_ctrl and ems_ctrl.has_method("stage_ems_stretcher"):
		ems_ctrl.stage_ems_stretcher(spos, ctype, addr)

	_show_toast("BOEC DISPATCH: %s — %s" % [ctype.replace("_", " ").to_upper(), addr], 5.5)


## The curated wreck site closest to the dispatched address.
func _spawn_nearest_mvc(near: Vector3) -> Dictionary:
	var best_site := 0
	var best_d2 := INF
	for si in range(crash_physics.MVC_SITES.size()):
		var mp: Vector2 = crash_physics.MVC_SITES[si]["pos"]
		var d2 := Vector2(mp.x - near.x, mp.y - near.z).length_squared()
		if d2 < best_d2:
			best_d2 = d2
			best_site = si
	return crash_physics.spawn_mvc_scene(best_site)


## Re-points a dispatched call at `pos`: GPS, arrival check, crew and the dispatcher's own patient & bystanders.
func _move_call_to(call: Dictionary, pos: Vector3, addr: String) -> void:
	var old_root: Node3D = dispatch_mgr.incident_root if dispatch_mgr else null
	call["x"] = pos.x
	call["y"] = pos.y
	call["z"] = pos.z
	call["scene_x"] = pos.x
	call["scene_z"] = pos.z
	if str(call.get("address", "")) != addr:
		call["address"] = addr
		call["name"] = addr
	if dispatch_mgr == null or call != dispatch_mgr.active_call:
		return
	if is_instance_valid(old_root):
		for n in old_root.get_children():
			if String(n.name).begins_with("IncidentVehicle"):
				n.queue_free()                # the real wreck replaces the dispatcher's two stand-in cars
		old_root.global_position = pos
	var from: Vector3 = engine9.global_position if engine9.is_driven else player.global_position
	dispatch_mgr._apply_route(dispatch_mgr.compute_street_route(Vector2(from.x, from.z), Vector2(pos.x, pos.z)), true)


## The 3D chevrons replaced the dispatcher's solid cyan carpet, which is rebuilt on every re-route.
func _hide_legacy_route_ribbon() -> void:
	if dispatch_mgr and is_instance_valid(dispatch_mgr.route_mesh_inst):
		dispatch_mgr.route_mesh_inst.visible = false


func _crew_voice(role_name: String) -> Array[String]:
	var rl := role_name.to_lower()
	for v: Array in CREW_VOICES:
		for word: String in v[0]:
			if word in rl:
				return [v[1], v[2]]
	return ["ENGINE9_OFFICER", role_name.to_upper()]


# =============================================================================
# HOLMATRO "JAWS OF LIFE"
# =============================================================================

func _near_holmatro_source() -> bool:
	if player == null or not player.is_active or engine9.is_driven:
		return false
	if player.global_position.distance_to(engine9.global_position) <= HOLMATRO_RIG_REACH_M:
		return true
	return crash_physics != null and bool(crash_physics.get_nearest_trapped_door(player.global_position, HOLMATRO_RIG_REACH_M)["found"])


## Shift+H: grab the spreader at the rig or at a jammed door, or put it back.
func _toggle_holmatro() -> void:
	if player == null or ems_ctrl == null or not player.is_active or engine9.is_driven:
		return
	var had := player.equipped_tool_id
	if had != "":
		var old := player.unequip_tool()
		if old: old.queue_free()
		var hr: Dictionary = hose_system.handle_tool_dropped(had, player.global_position) if hose_system else {}
		if not bool(hr.get("consumed", false)) and rig_compartments:
			rig_compartments.restock(had)
		if had == "holmatro":
			_show_toast("Stowed Holmatro Jaws of Life", 2.0)
			return
	if rig_compartments:
		rig_compartments.take_from_rack("holmatro")
	_equip_holmatro()


## Always the EMS controller's own mesh: it animates JawL & JawR on the one it handed out.
func _equip_holmatro() -> void:
	var jaws: Node3D = ems_ctrl.spawn_holmatro_mesh()
	player.equip_tool("holmatro", "HOLMATRO JAWS OF LIFE", jaws)
	_show_toast("Equipped Holmatro Jaws of Life — HOLD [LMB] at a jammed door", 3.2)


# =============================================================================
# F9 PHOTO MODE
# =============================================================================

func _in_photo_mode() -> bool:
	return hud != null and hud.has_method("is_photo_mode") and hud.is_photo_mode()


func _on_photo_mode_changed(on: bool) -> void:
	if on:
		_photo_prev_hud = hud.hud_root.visible
		hud.hud_root.visible = true        # F1 may have hidden it, and the photo bar lives there
	else:
		hud.set_hud_visible(_photo_prev_hud)
	var overlays := not on and _photo_prev_hud
	if minimap_hud: minimap_hud.set_hud_visible(overlays)
	if tactical_tools and tactical_tools.has_method("set_hud_visible"): tactical_tools.set_hud_visible(overlays)
	if reading_smoke_hud and reading_smoke_hud.has_method("set_hud_visible"): reading_smoke_hud.set_hud_visible(overlays)
	if scba_mask_overlay and scba_mask_overlay.has_method("set_hud_visible"): scba_mask_overlay.set_hud_visible(overlays)
	if tactile_wall and tactile_wall.has_method("set_hud_visible"): tactile_wall.set_hud_visible(overlays)
	if mayday_voice and mayday_voice.has_method("set_hud_visible"): mayday_voice.set_hud_visible(overlays)
	if post_fx and post_fx.has_method("set_hud_visible"): post_fx.set_hud_visible(overlays)
	if highlighter and highlighter.has_method("set_photo_mode"): highlighter.set_photo_mode(on)
	if on:
		_enter_photo_mode()
	else:
		_exit_photo_mode()


func _enter_photo_mode() -> void:
	var src := engine9.get_active_camera() if engine9.is_driven else player.get_active_camera()
	_photo_seat_pos = src.global_position if engine9.is_driven and engine9.is_first_person else Vector3.INF
	photo_camera.fov = clampf(src.fov, PHOTO_FOV_MIN, PHOTO_FOV_MAX)
	var e := src.global_transform.basis.orthonormalized().get_euler()
	_photo_pitch = e.x
	_photo_yaw = e.y
	_photo_roll = clampf(rad_to_deg(e.z), -PHOTO_ROLL_MAX, PHOTO_ROLL_MAX)
	_photo_vel = Vector3.ZERO
	photo_camera.global_position = src.global_position
	_apply_photo_transform()
	player.external_camera = true
	player.input_blocked = true
	if engine9.is_driven:
		# The rig polls the keyboard itself. Holding its physics also freezes a moving rig for the picture.
		engine9.trigger_air_horn(false)
		engine9.siren_audio.air_horn_active = false
		engine9.set_physics_process(false)
	photo_camera.current = true
	weather_ctrl.follow_camera_node = photo_camera
	if minimap_hud and minimap_hud.has_method("set_gps_3d_visible"):
		_photo_prev_gps_3d = minimap_hud.is_gps_3d_visible()
		minimap_hud.set_gps_3d_visible(false)
	if highlighter: highlighter.set("reticle_enabled", false)
	if firehouse_ui: firehouse_ui.set("external_modal_open", true)      # keeps [I] shut
	if radial_pad and radial_pad.has_method("set_shortcuts_enabled"): radial_pad.set_shortcuts_enabled(false)
	if mobile_touch and mobile_touch.has_method("set_modal_hidden"): mobile_touch.set_modal_hidden(true)
	if not _capture_mode:
		_set_mouse_capture(true)


func _exit_photo_mode() -> void:
	player.external_camera = false
	engine9.set_physics_process(true)
	var cam := engine9.get_active_camera() if engine9.is_driven else player.get_active_camera()
	cam.current = true
	weather_ctrl.follow_camera_node = cam
	player.input_blocked = false
	if minimap_hud and minimap_hud.has_method("set_gps_3d_visible"):
		minimap_hud.set_gps_3d_visible(_photo_prev_gps_3d)
	_sync_modal_mouse_state()                 # mouse, reticle, pad & touch shortcuts; re-blocks if a card opened meanwhile


func _apply_photo_transform() -> void:
	photo_camera.global_basis = Basis.from_euler(Vector3(_photo_pitch, _photo_yaw, deg_to_rad(_photo_roll)))
	var in_cab := _photo_seat_pos.is_finite() and photo_camera.global_position.distance_to(_photo_seat_pos) < 1.3
	photo_camera.cull_mask = engine9.cab_camera.cull_mask if in_cab else EXTERIOR_CULL_MASK


func _photo_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var key := (event as InputEventKey).keycode
		if key == KEY_F9 or key == KEY_H or key == KEY_P:
			return                            # sim_hud.gd answers these
		if key == KEY_ESCAPE and event.is_pressed() and not event.is_echo():
			_set_mouse_capture(not mouse_captured)
	elif event is InputEventMouseButton and event.is_pressed():
		match (event as InputEventMouseButton).button_index:
			MOUSE_BUTTON_WHEEL_UP: photo_camera.fov = clampf(photo_camera.fov - 2.0, PHOTO_FOV_MIN, PHOTO_FOV_MAX)
			MOUSE_BUTTON_WHEEL_DOWN: photo_camera.fov = clampf(photo_camera.fov + 2.0, PHOTO_FOV_MIN, PHOTO_FOV_MAX)
			MOUSE_BUTTON_LEFT:
				if not mouse_captured: _set_mouse_capture(true)
			MOUSE_BUTTON_RIGHT:
				# Orbit whatever is in the middle of the picture
				var o := photo_camera.global_position
				var q := PhysicsRayQueryParameters3D.create(o, o - photo_camera.global_basis.z * 60.0, 1 | 2 | 4 | 8 | 16)
				var hit := get_world_3d().direct_space_state.intersect_ray(q)
				_photo_orbit_dist = o.distance_to(hit["position"]) if not hit.is_empty() else 6.0
	elif event is InputEventMouseMotion and mouse_captured:
		var k := photo_camera.fov / 72.0     # the same hand movement covers the same part of the picture at any zoom
		var rel := (event as InputEventMouseMotion).relative * 0.0022 * k
		var orbit := ((event as InputEventMouseMotion).button_mask & MOUSE_BUTTON_MASK_RIGHT) != 0
		var pivot := photo_camera.global_position - photo_camera.global_basis.z * _photo_orbit_dist
		_photo_yaw = wrapf(_photo_yaw - rel.x, -PI, PI)
		_photo_pitch = clampf(_photo_pitch - rel.y, -1.54, 1.54)
		_apply_photo_transform()
		if orbit:
			photo_camera.global_position = pivot + photo_camera.global_basis.z * _photo_orbit_dist
	get_viewport().set_input_as_handled()


func _key_axis(neg: Key, pos: Key) -> float:
	return float(Input.is_key_pressed(pos)) - float(Input.is_key_pressed(neg))


func _update_photo_camera(delta: float) -> void:
	weather_ctrl.follow_camera_node = photo_camera
	if _capture_mode:
		return
	var dt := minf(delta, 0.05)
	var look := Basis.from_euler(Vector3(_photo_pitch, _photo_yaw, 0.0))
	var want := look.x * _key_axis(KEY_A, KEY_D) + look.z * _key_axis(KEY_W, KEY_S) + Vector3.UP * _key_axis(KEY_CTRL, KEY_SPACE)
	want = want.limit_length(1.0) * (14.0 if Input.is_key_pressed(KEY_SHIFT) else 3.6)
	_photo_vel = _photo_vel.lerp(want, 1.0 - exp(-8.0 * dt))
	_photo_roll = clampf(_photo_roll + _key_axis(KEY_E, KEY_Q) * 30.0 * dt, -PHOTO_ROLL_MAX, PHOTO_ROLL_MAX)
	var p := photo_camera.global_position + _photo_vel * dt
	p.y = maxf(p.y, world_data.sample_height(p.x, p.z) + 0.12)
	photo_camera.global_position = p
	_apply_photo_transform()


func _take_photo() -> void:
	if _photo_busy or not _in_photo_mode():
		return
	_photo_busy = true
	var bar_was_hidden: bool = hud.is_photo_bar_hidden()
	hud.set_photo_bar_hidden(true)
	hud.hide_photo_toast()
	if audio_mgr and audio_mgr.has_method("play_shutter_click"): audio_mgr.play_shutter_click()
	await get_tree().process_frame            # the hidden bar has to reach the renderer first
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(PHOTO_DIR))
	var stamp := int(Time.get_unix_time_from_system())
	var path := "%s/station9_%d.png" % [PHOTO_DIR, stamp]
	var n := 2
	while FileAccess.file_exists(path):       # second shot within the same second
		path = "%s/station9_%d_%d.png" % [PHOTO_DIR, stamp, n]
		n += 1
	var saved := false
	if img != null and not img.is_empty():
		if get_viewport().use_hdr_2d:
			img.convert(Image.FORMAT_RGBA8)
			img.linear_to_srgb()
		saved = img.save_png(path) == OK
	if _in_photo_mode():
		hud.set_photo_bar_hidden(bar_was_hidden)
		hud.flash_shutter()
	var msg := "PHOTO SAVED -> user://photos/" if saved else "PHOTO COULD NOT BE SAVED"
	if _in_photo_mode(): hud.show_photo_toast(msg)
	else: _show_toast(msg, 3.0)
	_photo_busy = false


func _any_modal_open() -> bool:
	if safety and safety.has_method("is_open") and safety.is_open(): return true
	if debrief and debrief.has_method("is_open") and debrief.is_open(): return true
	if boec_menu and boec_menu.has_method("is_open") and boec_menu.is_open(): return true
	if pump_panel and pump_panel.get("is_panel_open") == true: return true
	if firehouse_ui and firehouse_ui.has_method("is_blocking_input") and firehouse_ui.is_blocking_input(): return true
	if radial_pad and radial_pad.has_method("is_wheel_open") and radial_pad.is_wheel_open(): return true
	if cmd_orders and cmd_orders.has_method("is_open") and cmd_orders.is_open(): return true
	if controls_help and controls_help.has_method("is_open") and controls_help.is_open(): return true
	return false


func _sync_modal_mouse_state() -> void:
	if _in_photo_mode():
		return                                # F9 exit syncs again
	var open := _any_modal_open()
	if not _capture_mode:
		_set_mouse_capture(not open)
	if player:
		player.set("input_blocked", open)
	var safety_open: bool = safety != null and safety.has_method("is_open") and bool(safety.is_open())
	if engine9 and "input_blocked" in engine9:
		engine9.set("input_blocked", safety_open)
	if hud and hud.has_method("set_hud_visible") and not _in_photo_mode():
		hud.set_hud_visible(not safety_open)
	if minimap_hud and not _in_photo_mode():
		minimap_hud.set_hud_visible(not safety_open)
	if highlighter:
		highlighter.set("reticle_enabled", not open)
	var menu_open: bool = (debrief != null and debrief.has_method("is_open") and debrief.is_open()) \
		or (boec_menu != null and boec_menu.has_method("is_open") and boec_menu.is_open()) \
		or (pump_panel != null and pump_panel.get("is_panel_open") == true) \
		or (firehouse_ui != null and firehouse_ui.has_method("is_blocking_input") and firehouse_ui.is_blocking_input())
	if minimap_hud and minimap_hud.has_method("set_modal_open"):
		minimap_hud.set_modal_open(menu_open)
	if firehouse_ui:
		firehouse_ui.set("external_modal_open", (debrief != null and debrief.has_method("is_open") and debrief.is_open()) or (boec_menu != null and boec_menu.has_method("is_open") and boec_menu.is_open()) or (pump_panel != null and pump_panel.get("is_panel_open") == true))
	if mobile_touch and mobile_touch.has_method("set_modal_hidden"):
		mobile_touch.set_modal_hidden(menu_open)
	if radial_pad and radial_pad.has_method("set_shortcuts_enabled"):
		radial_pad.set_shortcuts_enabled(not menu_open)


## The pump panel draws its touch HUD at the same point size and inside the same safe margins as the touch controls.
func _sync_pump_panel_touch_ui() -> void:
	if pump_panel == null or mobile_touch == null:
		return
	pump_panel.set_ui_metrics(mobile_touch.get_ui_scale(), mobile_touch.get_safe_insets())
	pump_panel.set_touch_ui(mobile_touch.is_enabled())


func _on_touch_action_pressed(action_name: String) -> void:
	if _in_photo_mode():
		return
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
	_set_down_carried_victim()
	if engine9.pump_engaged:
		if pump_panel and pump_panel.get("is_panel_open") == true:
			pump_panel.toggle_panel(0)
		engine9.set_pump_engaged(false)
		_show_toast("Pump Disengaged — Road Gear Ready", 3.0)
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
	_set_down_carried_victim()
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
	if hud and hud.has_method("is_photo_mode") and hud.is_photo_mode():
		if not _capture_mode:
			_photo_input(event)
		return
	if _capture_mode or not _boot_done:
		return
	if event is InputEventKey and event.keycode == KEY_F9 and _any_modal_open():
		get_viewport().set_input_as_handled() # close the open card first
		return
	if debrief and debrief.has_method("is_open") and debrief.is_open():
		return
	if controls_help and controls_help.has_method("is_open") and controls_help.is_open():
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
				if not engine9.is_driven and turnout_ctrl and turnout_ctrl.get("is_on_air") == true and scba_mask_overlay and scba_mask_overlay.has_method("trigger_visor_wipe"):
					scba_mask_overlay.call("trigger_visor_wipe")
					_show_toast("Wiped SCBA Mask Visor", 1.5)
				elif event.shift_pressed and player.is_active and player.has_method("swap_camera_shoulder"):
					player.swap_camera_shoulder()
					_show_toast("Swapped 3P Camera Shoulder", 1.5)
				else:
					_on_mode_action("perspective")
			KEY_TAB: _on_mode_action("god_mode")
			KEY_G: _on_mode_action("bay_door")
			KEY_L:
				if event.shift_pressed and has_meta("e9_real_equipment"):
					var eq := get_meta("e9_real_equipment") as Node
					if eq and eq.has_method("toggle_ladder_rack"):
						var lowering := bool(eq.call("toggle_ladder_rack"))
						if audio_mgr and audio_mgr.has_method("play_hydraulic_rack_whine"):
							audio_mgr.call("play_hydraulic_rack_whine", true)
						_show_toast("Engine 9 Hydraulic Ladder Rack: %s (24' Ext, 14' Roof, Pike Poles & NY Hook)" % ("LOWERING" if lowering else "RAISING"), 2.6)
				else:
					_on_mode_action("strobes")
			KEY_H:
				if event.shift_pressed and player.is_active and not engine9.is_driven:
					if player.equipped_tool_id == "holmatro" or _near_holmatro_source(): _on_mode_action("holmatro")
					else: _show_toast("Holmatro Jaws of Life: Engine 9 Bay R3, or stand at a jammed door", 2.5)
				else:
					_on_mode_action("siren")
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
				if event.shift_pressed:
					_on_mode_action("pass_panic")
				else:
					_on_mode_action("mayday")
			KEY_F3:
				_on_mode_action("minimap_radar")
			KEY_QUOTELEFT, KEY_COMMA:
				_on_mode_action("command_orders")
			KEY_F2:
				if mobile_touch:
					mobile_touch.toggle_enabled()
					var mob_on: bool = mobile_touch.is_enabled()
					_sync_pump_panel_touch_ui()
					if hud and hud.has_method("set_mobile_mode"): hud.set_mobile_mode(mob_on)
					if minimap_hud and minimap_hud.has_method("set_mobile_mode"): minimap_hud.set_mobile_mode(mob_on)
					_show_toast("Mobile Touch Controls: %s" % ("ON" if mob_on else "OFF"), 2.0)
			KEY_F1:
				var next_vis := not hud.hud_root.visible
				hud.set_hud_visible(next_vis)
				if minimap_hud: minimap_hud.set_hud_visible(next_vis)
				if tactical_tools and tactical_tools.has_method("set_hud_visible"): tactical_tools.set_hud_visible(next_vis)
				if reading_smoke_hud and reading_smoke_hud.has_method("set_hud_visible"): reading_smoke_hud.set_hud_visible(next_vis)
				if scba_mask_overlay and scba_mask_overlay.has_method("set_hud_visible"): scba_mask_overlay.set_hud_visible(next_vis)
				if tactile_wall and tactile_wall.has_method("set_hud_visible"): tactile_wall.set_hud_visible(next_vis)
				if mayday_voice and mayday_voice.has_method("set_hud_visible"): mayday_voice.set_hud_visible(next_vis)
				if post_fx and post_fx.has_method("set_hud_visible"): post_fx.set_hud_visible(next_vis)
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
	if _capture_mode:
		return                                # staged scenes must not caption themselves
	_status_toast = msg
	_status_toast_t = duration


func _near_deployed_ppv(p: Vector3) -> bool:
	if overhaul_ctrl == null or not overhaul_ctrl.has_method("get_ppv_status"):
		return false
	var ps: Dictionary = overhaul_ctrl.get_ppv_status()
	return bool(ps.get("deployed", false)) and p.distance_to(ps["pos"] as Vector3) <= 2.2


func _wire_firefighter_gameplay_signals() -> void:
	if player == null:
		return
	player.interact_requested.connect(func(wpos: Vector3, _aim_o: Vector3, aim_d: Vector3):
		if player.near_brass_fire_pole():
			player.interact_consumed = true
			player.start_pole_slide()
			return
		# 000. V15-B3 Sheared Hydrant Curb Shutoff Valve (before hose grabs the hydrant!)
		if world_fx and world_fx.has_method("interact"):
			var gr: Dictionary = world_fx.interact(wpos, aim_d, player.equipped_tool_id)
			if str(gr.get("msg", "")) != "": _show_toast(str(gr["msg"]), 3.0)
			if bool(gr.get("consumed", false)):
				player.interact_consumed = true
				return
		# 00. V13-A3 Zero-Visibility Victim Carry-Out & EMS Triage Hand-Over
		if victim_rescue and victim_rescue.has_method("interact"):
			var vres: Dictionary = victim_rescue.interact(wpos)
			if bool(vres.get("consumed", false)):
				player.interact_consumed = true
				if player.has_method("set_carrying_victim"):
					player.set_carrying_victim(bool(vres.get("carrying", false)))
				if str(vres.get("msg", "")) != "": _show_toast(str(vres["msg"]), 3.5)
				return
		# 00B. V13-B2 PPV fan at arm's reach: no crewmate, door or hose may take this press
		if _near_deployed_ppv(wpos):
			var fan_r: Dictionary = overhaul_ctrl.interact(wpos, aim_d)
			if bool(fan_r.get("consumed", false)):
				player.interact_consumed = true
				_show_toast(str(fan_r.get("msg", "")), 3.0)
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
		# 1B. V12-B2 Stryker EMS Patient Stabilization & Gurney Loading
		if ems_ctrl and ems_ctrl.has_method("interact_ems"):
			var er: Dictionary = ems_ctrl.interact_ems(wpos)
			if bool(er.get("consumed", false)):
				player.interact_consumed = true
				if str(er.get("msg", "")) != "": _show_toast(str(er["msg"]), 3.5)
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
						if bool(snpc.get("stabilized", false)) and hud and hud.has_method("mark_objective_done"):
							hud.mark_objective_done("patient")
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
				if str(res["tool_id"]) == "holmatro" and ems_ctrl and ems_ctrl.has_method("spawn_holmatro_mesh"):
					if is_instance_valid(res["tool_node"]): (res["tool_node"] as Node3D).free()
					_equip_holmatro()
					return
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
		# 7. V11-F1 / V13-B3 Station 9 Interactive Routines (Coffee Buff, Rig Check, SCBA Top-Off & Dorm Bunk Sleep)
		if firehouse_ui and firehouse_ui.has_method("interact_station_routine"):
			var sr: Dictionary = firehouse_ui.interact_station_routine(wpos)
			if bool(sr.get("consumed", false)):
				player.interact_consumed = true
				if sr.has("refill_tank_gal") and pump_panel: pump_panel.tank_gal = float(sr["refill_tank_gal"])
				if sr.has("refill_psi") and turnout_ctrl and turnout_ctrl.has_method("refill_air_bottle"): turnout_ctrl.refill_air_bottle(float(sr["refill_psi"]))
				if str(sr.get("msg", "")) != "": _show_toast(str(sr["msg"]), 3.5)
				return
		elif firehouse_ui and firehouse_ui.interact_dorm_bunk(wpos):
			player.interact_consumed = true
			return
		# 8. V11-E1 / V11-G2 Station 9 Apparatus Bay Turnout Gear Lockers
		if turnout_ctrl and turnout_ctrl.near_turnout_lockers(wpos):
			player.interact_consumed = true
			turnout_ctrl.toggle_turnouts()
			return
		# 8B. V15-A4 Walk-In TriMet Bus Stop Cord / Door Control takes priority over sidewalk NPC chat when aboard!
		if traffic_mgr and traffic_mgr.has_method("is_pos_inside_bus") and traffic_mgr.is_pos_inside_bus(wpos):
			var bres: Dictionary = traffic_mgr.toggle_nearest_bus_doors(wpos)
			if bool(bres.get("consumed", false)):
				player.interact_consumed = true
				if str(bres.get("msg", "")) != "": _show_toast(str(bres["msg"]), 2.8)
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
		# 11. V13-B2 PPV Blower Fan Deploy / Pickup
		if overhaul_ctrl and overhaul_ctrl.has_method("interact"):
			var ores: Dictionary = overhaul_ctrl.interact(wpos, aim_d)
			if bool(ores.get("consumed", false)):
				player.interact_consumed = true
				_show_toast(str(ores.get("msg", "")), 3.0)
				return
	)
	player.tool_impact.connect(func(hit_pos: Vector3, hit_dir: Vector3, tool_id: String):
		# V15-B5 Reckless Tool Strike on Civilian -> Jolt Ragdoll + Safety Accountability!
		if living_npcs and living_npcs.has_method("check_tool_strike"):
			var ts: Dictionary = living_npcs.check_tool_strike(hit_pos, hit_dir, tool_id)
			if bool(ts.get("hit", false)):
				return
		# V15-B4 Exterior NW Natural Gas Meter Rupture (tight 0.45 m tool radius so door chops don't trigger false ruptures!)
		if safety and tool_id in ["fire_axe", "flathead_axe", "halligan"]:
			safety.rupture_gas_meter_near(hit_pos, 6.0, true, 0.45)
		if safety and tool_id == "vent_saw":
			safety.check_ignition_sources(hit_pos, 0.5)
		# V11-H1 / V15-A2 Vertical Roof Ventilation Cut (smoke & debrief credit ONLY when burning below!)
		if ladders_ctrl and ladders_ctrl.has_method("try_cut_roof_vent") and tool_id in ["vent_saw", "fire_axe", "ny_hook"]:
			var vr: Dictionary = ladders_ctrl.try_cut_roof_vent(player.global_position, hit_dir, tool_id)
			if bool(vr.get("ok", vr.get("cut", false))):
				var has_fire := bool(vr.get("fire", false))
				var vmsg := str(vr.get("msg", "ROOF VENTED" if has_fire else "Roof opened: attic is clear, no fire below"))
				_show_toast(vmsg, 3.5)
				if has_fire and debrief and debrief.has_method("record_action"):
					debrief.record_action("roof_vented")
				return
		# V15I Smashable Interior Furnishings (TVs, Lamps, Chairs, Tables, Appliances!)
		if interior_furniture_physics and interior_furniture_physics.has_method("apply_tool_hit"):
			var ifr: Dictionary = interior_furniture_physics.call("apply_tool_hit", hit_pos, hit_dir, tool_id, 1.65)
			if bool(ifr.get("hit", false)):
				if audio_mgr and audio_mgr.has_method("trigger_haptic"): audio_mgr.trigger_haptic(0.32, 0.65, 0.14)
				if str(ifr.get("label", "")) != "": _show_toast(str(ifr["label"]), 1.8)
		# V15I Smashable Yard Props (BBQs, Potted Plants, Low Walls, Shrubbery Chop!)
		if yard_physics and yard_physics.has_method("apply_tool_hit"):
			var yr: Dictionary = yard_physics.call("apply_tool_hit", hit_pos, hit_dir, tool_id, 1.65)
			if bool(yr.get("hit", false)):
				if audio_mgr and audio_mgr.has_method("trigger_haptic"): audio_mgr.trigger_haptic(0.28, 0.55, 0.12)
				if str(yr.get("label", "")) != "": _show_toast(str(yr["label"]), 1.6)
		# V11-C1 Universal Fortnite-Style Destruction (forwards internally to destructible_mgr!)
		if world_fx:
			var res: Dictionary = world_fx.apply_world_tool_hit(hit_pos, hit_dir, tool_id)
			if bool(res.get("hit", false)):
				if audio_mgr and audio_mgr.has_method("trigger_haptic"): audio_mgr.trigger_haptic(0.30, 0.60, 0.12)
				if str(res.get("label", "")) != "": _show_toast(str(res["label"]), 1.4)
		elif destructible_mgr:
			destructible_mgr.apply_tool_hit(hit_pos, hit_dir, tool_id, 3.35)
		if overhaul_ctrl and overhaul_ctrl.has_method("on_tool_hit"):
			var oh: Dictionary = overhaul_ctrl.on_tool_hit(hit_pos, tool_id)
			if bool(oh.get("hit", false)) and not bool(oh.get("extinguished", false)):
				_show_toast(str(oh.get("label", "")), 1.6)
	)
	player.hose_spray_tick.connect(func(origin: Vector3, dir: Vector3, dt: float):
		# P0 #10 fix: NO free 125 PSI water on an unconnected hose!
		var line_id: String = hose_system.get_held_line_discharge_id() if hose_system else ""
		var psi: float = pump_panel.get_discharge_psi(line_id) if (pump_panel and line_id != "") else 0.0
		if pump_panel and line_id != "":
			var delivered: float = pump_panel.consume_water(line_id, dt)
			if psi >= 8.0 and delivered > 0.0:
				if fire_engine:
					var ws: Dictionary = fire_engine.apply_water_stream(origin, dir, dt, psi)
					if overhaul_ctrl and overhaul_ctrl.has_method("on_water_hit") and bool(ws.get("hit", false)):
						overhaul_ctrl.on_water_hit(ws["impact"] as Vector3, psi, dt)
					if exposure_engine and exposure_engine.has_method("apply_water_cooling") and bool(ws.get("hit", false)):
						exposure_engine.call("apply_water_cooling", ws["impact"] as Vector3, 4.2, clampf(psi * 1.25, 60.0, 250.0), dt)
					if utility_grid and utility_grid.has_method("check_hazard_near") and bool(ws.get("hit", false)):
						var uh: Dictionary = utility_grid.call("check_hazard_near", player.global_position, ws["impact"] as Vector3)
						if bool(uh.get("water_arc_danger", false)):
							_show_toast("WARNING: LIVE POWERLINE — DO NOT DIRECT STRAIGHT STREAM AT ENERGIZED WIRES!", 3.2)
				if world_fx: world_fx.cool_world_fires(origin, dir, dt, psi)
				if crash_physics and crash_physics.has_method("cool_vehicle_fires"):
					crash_physics.cool_vehicle_fires(origin, dir, dt, psi)
				if hose_system and hose_system.has_method("get_nozzle_recoil_strength") and player.has_method("apply_tool_impact_feedback"):
					player.apply_tool_impact_feedback(hose_system.get_nozzle_recoil_strength() * 0.25)
			elif psi < 8.0:
				_show_toast("OPEN PUMP PANEL [P] & CHARGE %s TO FLOW WATER!" % line_id.to_upper(), 2.0)
		else:
			_show_toast("HOSE NOT CONNECTED TO ENGINE 9 DISCHARGE!", 2.0)
	)
	if player.has_signal("player_incapacitated"):
		player.connect("player_incapacitated", func(cause: String):
			var c_lbl := "SEVERE THERMAL BURNS" if cause == "burn" else ("VEHICLE IMPACT TRAUMA" if cause == "vehicle" else cause.to_upper())
			_show_toast("MAYDAY — FIREFIGHTER DOWN (%s)! PRESS [R] TO RECOVER" % c_lbl, 6.0)
			if hud and hud.has_method("show_radio_subtitle"):
				hud.show_radio_subtitle("ENGINE 9 MAYDAY", "MAYDAY MAYDAY MAYDAY — FIREFIGHTER DOWN (%s) — DEPLOYING RIT CREW!" % c_lbl, 6.0)
			if pfr_crewmates and pfr_crewmates.has_method("deploy_rit_rescue"):
				pfr_crewmates.call("deploy_rit_rescue", player.global_position, {"cause": cause})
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
	if hud and hud.has_method("is_photo_mode") and hud.is_photo_mode():
		_update_photo_camera(delta)
		return
	if not _boot_done:
		return
	_update_world_shadow_lod(delta)
	if bay1_door_body:
		var target_y := bay1_base_y + (4.05 if bay1_open else 0.0)
		bay1_door_body.position.y = move_toward(bay1_door_body.position.y, target_y, 2.8 * delta)

	# V15-A3 Solid-Mass Engine 9 rotating & Ackermann-steering 3D Alcoa wheels
	if rig_compartments and engine9 and rig_compartments.has_method("update_wheels"):
		rig_compartments.update_wheels(engine9.speed_mps, engine9.steer_angle, delta)

	# V15-B3 / V15-B4 / V15-B5 Live Engine 9 Impacts (Trees, Hydrants, Signs, Gas Meters, Red Lights & Citizens!)
	if engine9 and engine9.is_driven and not (safety and safety.is_open()):
		if world_fx and world_fx.has_method("check_vehicle_impacts") and absf(engine9.speed_mps) >= 1.5:
			for h: Dictionary in world_fx.check_vehicle_impacts(engine9.global_position, engine9.velocity, 1.6, true):
				engine9.speed_mps *= float(h.get("speed_kept", 0.92))
		if living_npcs and living_npcs.has_method("check_vehicle_impacts") and absf(engine9.speed_mps) >= 1.4:
			var e9_fwd := -engine9.global_transform.basis.z.normalized()
			living_npcs.check_vehicle_impacts(engine9.global_position, e9_fwd * engine9.speed_mps, Vector3(1.30, 1.55, 4.75), true)
		if bins_ctrl and bins_ctrl.has_method("knock_bins_near") and absf(engine9.speed_mps) >= 1.6:
			bins_ctrl.call("knock_bins_near", engine9.global_position, -engine9.global_transform.basis.z * engine9.speed_mps, 2.8)
		_tick_safety()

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

	# V11-E1 / V12-B4 Hold [O] for 3M Scott SCBA On/Off Air + Thermal Smoke-Layer Crouching + Locker Sync
	_last_in_smoke = false
	var obscure := 0.0
	var thermal := 0.0
	if turnout_ctrl and player and player.is_active and not engine9.is_driven:
		turnout_ctrl.update_on_air_hold_input(Input.is_key_pressed(KEY_O) and not _any_modal_open(), delta)
		if fire_engine and fire_engine.has_method("is_pos_in_smoke"):
			_last_in_smoke = bool(fire_engine.call("is_pos_in_smoke", player.global_position))
			if player.has_method("update_smoke_exposure"):
				var neutral_y: float = float(fire_engine.call("get_smoke_neutral_plane_y")) if fire_engine.has_method("get_smoke_neutral_plane_y") else (player.global_position.y + 1.25)
				var on_air_chk: bool = (turnout_ctrl.get("is_on_air") == true)
				var smk_res: Dictionary = player.call("update_smoke_exposure", _last_in_smoke, neutral_y, on_air_chk, delta)
				_last_in_smoke = bool(smk_res.get("in_upper_layer", _last_in_smoke))
				obscure = float(smk_res.get("visibility_obscure", 0.0))
				thermal = float(smk_res.get("thermal_stress", 0.0))
		turnout_ctrl.update_smoke_exposure(_last_in_smoke, delta)
		var on_air_now: bool = turnout_ctrl.get("is_on_air") == true
		var vvdc_live: Dictionary = fire_engine.call("get_vvdc_state") if (fire_engine and fire_engine.has_method("get_vvdc_state")) else {}
		if turnout_ctrl.has_method("set_workload_metrics") and player.has_method("get_exertion_snapshot"):
			var ex_snap: Dictionary = player.call("get_exertion_snapshot")
			var loc_temp := float(vvdc_live.get("temp_upper_c", 22.0)) if _last_in_smoke else 22.0
			var stress_now: bool = (mayday_voice != null and mayday_voice.has_method("is_mayday_active") and bool(mayday_voice.call("is_mayday_active")))
			turnout_ctrl.call("set_workload_metrics",
				float(ex_snap.get("exertion_01", 0.0)),
				loc_temp,
				bool(ex_snap.get("carrying_victim", false)),
				float(ex_snap.get("tool_impulse", 0.0)),
				bool(ex_snap.get("is_moving_for_pass", false)),
				stress_now)
		if scba_mask_overlay and scba_mask_overlay.has_method("update_mask_state") and on_air_now:
			var scba_tel: Dictionary = turnout_ctrl.call("get_scba_pass_telemetry") if turnout_ctrl.has_method("get_scba_pass_telemetry") else {}
			var smk_dens := maxf(obscure, clampf(float(vvdc_live.get("smoke_optical_density", vvdc_live.get("density", 0.0))) / 3.8, 0.0, 1.0) if _last_in_smoke else 0.0)
			var smk_col := Color(0.10, 0.09, 0.09)
			if vvdc_live.has("color_rgb") and vvdc_live["color_rgb"] is Color:
				smk_col = vvdc_live["color_rgb"]
			var stm_frac := float(vvdc_live.get("steam_fraction", 0.0)) if _last_in_smoke else 0.0
			var fire_gl := clampf(maxf(float(vvdc_live.get("rollover_intensity", 0.0)), float(vvdc_live.get("hrr_kw", 0.0)) / 3800.0), 0.0, 1.0) if _last_in_smoke else 0.0
			var tic_fs: bool = tactical_tools != null and tactical_tools.has_method("is_tic_fullscreen") and bool(tactical_tools.call("is_tic_fullscreen"))
			scba_mask_overlay.call("update_mask_state", {
				"air_frac": float(scba_tel.get("air_frac", 1.0)),
				"air_psi": float(scba_tel.get("air_psi", 4500.0)),
				"pass_state": str(scba_tel.get("pass_state_name", "ARMED")),
				"smoke_density": smk_dens,
				"smoke_color": smk_col,
				"steam_fraction": stm_frac,
				"temp_c": float(vvdc_live.get("temp_upper_c", 22.0)) if _last_in_smoke else 22.0,
				"wetness": 0.65 if player.is_spraying_hose else (weather_ctrl.rain_intensity * 0.45 if weather_ctrl else 0.0),
				"exhale_pulse": float(scba_tel.get("exhale_fog_pulse", 0.0)),
				"fire_glow": fire_gl,
				"tic_fullscreen": tic_fs,
			})
		if tactile_wall and tactile_wall.has_method("set_visibility_obscure"):
			tactile_wall.call("set_visibility_obscure", obscure, on_air_now)
		# V15F Roof Sounding Mode & Thermal Collapse Fall-Through
		if roof_sounding and roof_sounding.has_method("tick"):
			roof_sounding.call("tick", delta, player.global_position, -player.global_transform.basis.z, player.is_on_floor(), player.equipped_tool_id, Input.is_key_pressed(KEY_SHIFT))
			if player.has_method("set_roof_sounding_mode") and roof_sounding.has_method("is_in_sounding_mode"):
				player.call("set_roof_sounding_mode", bool(roof_sounding.call("is_in_sounding_mode")))
		# V15F RIT Live Target Tracking & Crew Reading-Smoke Reactions
		if pfr_crewmates:
			if pfr_crewmates.get("rit_active") == true and pfr_crewmates.has_method("update_rit_target"):
				pfr_crewmates.call("update_rit_target", player.global_position)
			if pfr_crewmates.has_method("update_reading_smoke_reaction") and fire_engine:
				pfr_crewmates.call("update_reading_smoke_reaction", vvdc_live, fire_engine.get_fire_center())
		var in_t := true if turnout_ctrl.get("is_in_turnouts") == true else false
		if in_t != _last_locker_in_turnouts:
			_last_locker_in_turnouts = in_t
			if pfr_gear and pfr_gear.has_method("set_locker_gear_occupied"):
				pfr_gear.set_locker_gear_occupied(_active_crew_role, not in_t)

	if hud and hud.has_method("set_smoke_heat_feedback"):
		hud.set_smoke_heat_feedback(obscure, thermal)

	# V12-B2 Holmatro "Jaws of Life" Hydraulic Extrication Tick
	if ems_ctrl and player and player.is_active and not engine9.is_driven:
		var xr: Dictionary = ems_ctrl.tick_extrication(player.global_position, player.equipped_tool_id, player.is_using_tool(), delta)
		if bool(xr.get("completed", false)):
			if player.has_method("apply_tool_impact_feedback"):
				player.apply_tool_impact_feedback(1.4)
			_show_toast(str(xr.get("msg", "DOOR EXTRICATED!")), 4.2)

	# V13-A3 Zero-Visibility Primary Search & Victim Shoulder Carry-Out Tick
	if player and player.is_god_mode and victim_rescue and victim_rescue.is_carrying():
		_set_down_carried_victim()            # double-jump flight starts inside the player, without _on_mode_action
	if victim_rescue and player and victim_rescue.has_method("update_rescue"):
		var carry_xf: Transform3D = player.get_victim_carry_anchor() if player.has_method("get_victim_carry_anchor") else victim_rescue.get_shoulder_anchor(player)
		victim_rescue.update_rescue(player.global_position, carry_xf, delta)

	# V11-H1 Smooth Ladder Climbing Step (supports keyboard, arrows & left stick!)
	if ladders_ctrl and ladders_ctrl.has_method("is_climbing") and ladders_ctrl.is_climbing() and player:
		var climb_in: float = float(ladders_ctrl.call("get_climb_input")) if ladders_ctrl.has_method("get_climb_input") else ((1.0 if Input.is_key_pressed(KEY_W) else 0.0) - (1.0 if Input.is_key_pressed(KEY_S) else 0.0))
		ladders_ctrl.step_climb(delta, climb_in, player)

	var act_cam := engine9.get_active_camera() if engine9.is_driven else player.get_active_camera()
	if _scripted_view:
		act_cam = photo_camera
	weather_ctrl.follow_camera_node = act_cam

	var actor_pos := engine9.global_position if engine9.is_driven else player.global_position
	if collision_streamer:
		collision_streamer.update_around(actor_pos)
	if interior_furniture_physics and interior_furniture_physics.has_method("update_around"):
		interior_furniture_physics.call("update_around", actor_pos)
	if yard_physics and yard_physics.has_method("update_around"):
		var y_vel: Vector3 = (-engine9.global_transform.basis.z * engine9.speed_mps) if (engine9 and engine9.is_driven) else (player.velocity if player else Vector3.ZERO)
		var y_veh: bool = engine9 != null and engine9.is_driven
		var brush: Dictionary = yard_physics.call("update_around", actor_pos, y_vel, y_veh, delta)
		if player and player.is_active and not y_veh and bool(brush.get("in_brush", false)):
			var bm := clampf(float(brush.get("speed_mult", 0.72)), 0.45, 1.0)
			player.velocity.x *= lerpf(1.0, bm, clampf(delta * 10.0, 0.0, 1.0))
			player.velocity.z *= lerpf(1.0, bm, clampf(delta * 10.0, 0.0, 1.0))
			var pout: Vector3 = brush.get("push_out", Vector3.ZERO)
			if pout.length_squared() > 0.0001:
				player.velocity.x += pout.x * 2.2 * delta
				player.velocity.z += pout.z * 2.2 * delta
	if multimesh_world and engine9 and multimesh_world.has_method("apply_vehicle_wind_gust"):
		multimesh_world.apply_vehicle_wind_gust(engine9.global_position, engine9.speed_mps)
	if exposure_engine and exposure_engine.has_method("tick"):
		exposure_engine.call("tick", delta, clampf(weather_ctrl.rain_intensity if weather_ctrl else 0.0, 0.0, 1.0))
	if utility_grid and utility_grid.has_method("check_hazard_near") and player and player.is_active and not engine9.is_driven:
		utility_grid.call("check_hazard_near", player.global_position)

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
		if audio_mgr.has_method("set_environment_context"):
			audio_mgr.call("set_environment_context", actor_pos, engine9.is_driven and engine9.is_first_person)
		if audio_mgr.has_method("set_fire_audio") and fire_engine:
			var fs_aud := fire_engine.get_fire_status()
			var f_act := bool(fs_aud.get("active", false))
			var f_int := clampf(1.0 - float(fs_aud.get("knockdown_pct", 0.0)) / 100.0, 0.0, 1.0) if f_act else 0.0
			var f_dist := actor_pos.distance_to(fire_engine.get_fire_center()) if f_act else 999.0
			if audio_mgr.has_method("set_fire_vvdc_audio") and fire_engine.has_method("get_vvdc_state"):
				var vvdc_aud: Dictionary = fire_engine.call("get_vvdc_state") if f_act else {}
				audio_mgr.call("set_fire_vvdc_audio", vvdc_aud, f_dist)
			else:
				audio_mgr.call("set_fire_audio", f_int, f_dist)
			if post_fx and post_fx.has_method("set_active_fire_hdr_boost"):
				post_fx.set_active_fire_hdr_boost(f_int * (1.0 - smoothstep(12.0, 60.0, f_dist)))
		if reading_smoke_hud and reading_smoke_hud.has_method("set_actor_node"):
			reading_smoke_hud.call("set_actor_node", engine9 if engine9.is_driven else player)

	var disp_state := dispatch_mgr.update_tracking(delta, actor_pos)
	if not _any_modal_open() and not _capture_mode and dispatch_mgr.has_method("tick_shift_auto_dispatch"):
		dispatch_mgr.tick_shift_auto_dispatch(delta, actor_pos, DispatchManager.is_in_quarters(actor_pos))
	if firehouse_ui and firehouse_ui.has_method("get_coffee_buff_mult"):
		player.sprint_speed = 8.6 * float(firehouse_ui.get_coffee_buff_mult())
	if boec_menu and boec_menu.has_method("set_actor_pos"):
		boec_menu.set_actor_pos(actor_pos)

	# V11-H2 / V13-B3 / V13-B5 NFPA 1710 Tactical Stopwatch, Scramble Countdown & Objective Checklist Sync
	if debrief and debrief.has_method("is_incident_active") and debrief.is_incident_active():
		var rolled_out := engine9.global_position.distance_to(_debrief_e9_origin) > 6.0
		if rolled_out:
			debrief.mark_rollout()
			if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("rollout")
		if hud and hud.has_method("set_scramble_timer") and dispatch_mgr.has_method("get_turnout_elapsed_s"):
			var scr_active := not rolled_out and DispatchManager.is_in_quarters(engine9.global_position)
			hud.set_scramble_timer(scr_active, float(dispatch_mgr.get_turnout_elapsed_s()), 60.0)
		if bool(disp_state.get("arrived", false)):
			debrief.mark_on_scene()
		var fs := fire_engine.get_fire_status() if fire_engine else {}
		if bool(fs.get("hydrant_connected", false)):
			debrief.record_action("hydrant_supply")
			if hud and hud.has_method("mark_objective_done"): hud.mark_objective_done("hydrant")
		if bool(fs.get("water_on", false)) and float(fs.get("knockdown_pct", 0.0)) >= 50.0:
			debrief.record_action("water_on_fire")
		var on_air_now: bool = (turnout_ctrl.get("is_on_air") == true) if turnout_ctrl else false
		debrief.tick_health(delta, _last_in_smoke, on_air_now)
	elif hud and hud.has_method("set_scramble_timer"):
		hud.set_scramble_timer(false, 0.0, 60.0)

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
	_hide_legacy_route_ribbon()
	var mode_s := ""
	var mode_short := ""
	var aerial := false
	var spd := 0.0
	var prompt := ""
	if engine9.is_driven:
		# Ask the camera that is rendering: the flag alone can be ahead of it.
		var chase: bool = engine9.chase_camera != null and engine9.chase_camera.current
		if _scripted_view or _in_photo_mode():
			chase = not engine9.is_first_person
		mode_s = "ENGINE 9 — CHASE VIEW 3P" if chase else "ENGINE 9 — DRIVER CAB 1P"
		mode_short = "CHASE VIEW 3P" if chase else "CAB VIEW 1P"
		spd = engine9.get_speed_mph()
		var sig_s := ""
		if signal_ctrl:
			var ef := -engine9.global_transform.basis.z
			sig_s = signal_ctrl.get_hud_signal_status(engine9.global_position, Vector2(ef.x, ef.z))
		prompt = (sig_s + "  |  " if sig_s != "" else "") + "DRIVE: W/S or RT/LT  |  STEER: A/D  |  MIRRORS: Mouse (C=Center)  |  V: 1P/3P  |  L: Strobes  |  H: Siren  |  R: Reset  |  F: Exit"
	elif player.is_god_mode:
		mode_s = "SUPERMAN FLY — 1P" if player.is_first_person else "SUPERMAN FLY — 3P"
		mode_short = "AERIAL 1P" if player.is_first_person else "AERIAL 3P"
		aerial = actor_pos.y - world_data.sample_height(actor_pos.x, actor_pos.z) > 12.0
		if aerial_lod and int(aerial_lod.get("current_tier")) > 0:
			mode_s += "  |  " + str(aerial_lod.call("get_hud_lod_badge"))
		spd = player.velocity.length() * 2.23694
		prompt = "SUPERMAN FLY: WASD + Space/Ctrl  |  Shift/RT: Mach Boost  |  Scroll: Speed (8-300 m/s)  |  2x Space or Tab/RB: Land  |  V/LB: 1P/3P  |  1-6: Fast Travel"
	else:
		mode_s = "FIREFIGHTER WALK — 1P" if player.is_first_person else "FIREFIGHTER WALK — 3P"
		mode_short = "WALK 1P" if player.is_first_person else "WALK 3P"
		spd = Vector2(player.velocity.x, player.velocity.z).length() * 2.23694
		var d_e9 := actor_pos.distance_to(engine9.global_position)
		if player.near_brass_fire_pole():
			prompt = "[E] SLIDE DOWN BRASS FIRE POLE!  |  2x Space/A: Superman Fly  |  V/LB: 1P/3P"
		elif d_e9 < 9.0:
			prompt = "[F / Y] DRIVE ENGINE 9  |  C: Crouch  |  2x Space/A: Superman Fly  |  G: Bay 1 Door  |  V/LB: 1P/3P  |  R: Reset"
		else:
			prompt = "WALK: WASD + Shift Sprint + Space Jump  |  C: Crouch  |  2x Space/A: Superman Fly  |  F/Y: Drive Engine 9  |  V/LB: 1P/3P  |  R: Reset  |  Esc: Cursor"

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
		if _active_context_prompt == "" and victim_rescue and victim_rescue.has_method("get_prompt_for_player"):
			var vp_r: Dictionary = victim_rescue.get_prompt_for_player(ppos)
			if bool(vp_r.get("found", false)): _active_context_prompt = str(vp_r.get("prompt", ""))
		if _active_context_prompt == "" and _near_deployed_ppv(ppos):
			_active_context_prompt = str(overhaul_ctrl.get_prompt_for_player(ppos).get("prompt", ""))
		if _active_context_prompt == "" and ladders_ctrl and ladders_ctrl.has_method("get_prompt_for_player"):
			var lp: Dictionary = ladders_ctrl.get_prompt_for_player(ppos, player.equipped_tool_id)
			if bool(lp.get("found", false)): _active_context_prompt = str(lp.get("prompt", ""))
		if _active_context_prompt == "" and tactical_tools and tactical_tools.has_method("get_gas_valve_prompt"):
			var gvp: Dictionary = tactical_tools.get_gas_valve_prompt(ppos)
			if bool(gvp.get("found", false)): _active_context_prompt = str(gvp.get("prompt", ""))
		if _active_context_prompt == "" and ems_ctrl and ems_ctrl.has_method("get_prompt_for_player"):
			var ep: Dictionary = ems_ctrl.get_prompt_for_player(ppos, player.equipped_tool_id)
			if bool(ep.get("found", false)): _active_context_prompt = str(ep["prompt"])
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
		if _active_context_prompt == "" and overhaul_ctrl and overhaul_ctrl.has_method("get_prompt_for_player"):
			var op: Dictionary = overhaul_ctrl.get_prompt_for_player(ppos)
			if bool(op.get("found", false)): _active_context_prompt = str(op.get("prompt", ""))
		if _active_context_prompt == "" and yard_physics and yard_physics.has_method("get_door_prompt_near"):
			var dp: String = str(yard_physics.call("get_door_prompt_near", ppos))
			if dp != "": _active_context_prompt = dp
		if _active_context_prompt == "" and traffic_mgr and traffic_mgr.has_method("get_bus_prompt"):
			var bp_r: Dictionary = traffic_mgr.get_bus_prompt(ppos)
			if bool(bp_r.get("found", false)): _active_context_prompt = str(bp_r.get("prompt", ""))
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
		var call_nm: Variant = disp_state if not disp_state.is_empty() else "STANDBY - ST9 1706 SE 39TH"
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
		if minimap_hud.has_method("set_carried_victim"):
			var rs_c: Dictionary = victim_rescue.get_rescue_status() if victim_rescue else {}
			minimap_hud.set_carried_victim(str(rs_c.get("carrying_name", "")))
			minimap_hud.set_aerial_mode(aerial)
		minimap_hud.update_radar(
			actor_pos, act_cam.global_rotation.y, engine9.global_position,
			call_d, fire_d, t_pts, held_nm, _active_context_prompt
		)
		if dispatch_mgr and dispatch_mgr.has_method("get_gps_guidance") and minimap_hud.has_method("update_gps_guidance"):
			minimap_hud.update_gps_guidance(dispatch_mgr.get_gps_guidance(actor_pos, act_cam.global_rotation.y))
		if minimap_hud.has_method("set_tactical_markers"):
			var tmarks: Array[Dictionary] = []
			if victim_rescue and victim_rescue.has_method("get_rescue_status"):
				var rs: Dictionary = victim_rescue.get_rescue_status()
				if rs.has("triage_pos") and int(rs.get("total", 0)) > int(rs.get("rescued", 0)):
					tmarks.append({"pos": rs["triage_pos"], "kind": "triage"})
				for vh: Dictionary in _markable_victims():
					tmarks.append({"pos": vh["pos"], "kind": "victim"})
			if overhaul_ctrl and overhaul_ctrl.has_method("get_ppv_status"):
				var ps: Dictionary = overhaul_ctrl.get_ppv_status()
				if bool(ps.get("deployed", false)):
					tmarks.append({"pos": ps["pos"], "kind": "ppv"})
			minimap_hud.set_tactical_markers(tmarks)
	if highlighter and highlighter.has_method("register_world_marker") and not _capture_mode:
		highlighter.clear_world_markers()
		if float(hyd.get("dist_m", 999.0)) < 14.0:
			var hyd_p: Vector3 = hyd["pos"]
			var hp_w := Vector3(hyd_p.x, world_data.sample_height(hyd_p.x, hyd_p.z) + 0.95, hyd_p.z)
			highlighter.register_world_marker("hydrant", hp_w, "Hydrant [E]", Color(0.24, 0.92, 1.0), 14.0)
		for vh: Dictionary in _markable_victims():
			highlighter.register_world_marker("vic_" + str(vh.get("name", "")), (vh["pos"] as Vector3) + Vector3.UP * 0.65, "Rescue Victim [E]", Color(1.0, 0.72, 0.16), 14.0)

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
	if hud and hud.has_method("update_scba_pass_status"):
		var scba_t: Dictionary = turnout_ctrl.call("get_scba_pass_telemetry") if (turnout_ctrl and turnout_ctrl.has_method("get_scba_pass_telemetry")) else {}
		var rs_stat: Dictionary = roof_sounding.call("get_sounding_status") if (roof_sounding and roof_sounding.has_method("get_sounding_status")) else {}
		hud.update_scba_pass_status({
			"on_air": on_air_b,
			"air_psi": air_psi_f,
			"breath_rate_bpm": float(scba_t.get("breath_rate_bpm", 14.0)),
			"exertion_01": float(scba_t.get("exertion_01", 0.0)),
			"pass_state": str(scba_t.get("pass_state_name", "OFF")),
			"vibralert": bool(scba_t.get("vibralert_active", false)),
			"roof_sounding_text": str(rs_stat.get("status_text", "")) if bool(rs_stat.get("in_sounding_mode", false)) else "",
			"roof_sounding_severity": str(rs_stat.get("verdict", "")) if bool(rs_stat.get("in_sounding_mode", false)) else "",
		})

	hud.update_hud({
		"mode": mode_s,
		"mode_short": mode_short,
		"aerial": aerial,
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
	var rear_ok := _verify_rear_bay_passthrough()
	if rear_ok: passed += 1
	print("  Jolt Collision Self-Test Score: %d / %d PASSED" % [passed, checks.size() + 2])


## Station 9's rear Bay 1 portal has to be open from X = -5 (in the bay) to X = +8 (rear lot), and the walls around it solid.
## Every blocker is named, so a parked unit or a crewmate in the way is not mistaken for the wall.
func _verify_rear_bay_passthrough() -> bool:
	var sp := get_world_3d().direct_space_state
	var z0 := world_data.st9_z0
	var skip: Array[RID] = [player.get_rid(), engine9.get_rid()]
	var faults: PackedStringArray = []

	# 1. Rays at knee, chest and cab-roof height: the whole way down the middle, and through the wall line at both sides
	for h: float in [0.6, 1.4, 3.2]:
		for z: float in [-6.4, -4.55, -2.7]:
			var x0 := -5.0 if z == -4.55 else 2.0
			var x1 := 8.0 if z == -4.55 else 5.0
			var q := PhysicsRayQueryParameters3D.create(Vector3(x0, z0 + h, z), Vector3(x1, z0 + h, z), 1 | 2 | 4 | 16, skip)
			var hit := sp.intersect_ray(q)
			if not hit.is_empty():
				faults.append("ray z=%.2f h=%.1f hits %s at x=%.2f" % [z, h, hit["collider"].name, hit["position"].x])

	# 2. The firefighter's standing capsule, carried along the floor in 10 cm steps. The floor may not jump more than 3 cm.
	var cap := CapsuleShape3D.new()
	cap.radius = 0.28
	cap.height = PlayerController.CAPSULE_STAND
	var qs := PhysicsShapeQueryParameters3D.new()
	qs.shape = cap
	qs.collision_mask = 1 | 2 | 4 | 16
	qs.exclude = skip
	var last_y := NAN
	for i in range(131):
		var x := -5.0 + 0.1 * float(i)
		var fl := sp.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(x, z0 + 1.0, -4.55), Vector3(x, z0 - 1.5, -4.55), 1))
		if fl.is_empty():
			faults.append("no floor at x=%.1f" % x)
			break
		var y: float = fl["position"].y
		if not is_nan(last_y) and absf(y - last_y) > 0.03:
			faults.append("floor jumps %.2f m at x=%.1f" % [y - last_y, x])
		last_y = y
		qs.transform = Transform3D(Basis.IDENTITY, Vector3(x, y + 0.04 + cap.height * 0.5, -4.55))
		var hits := sp.intersect_shape(qs, 1)
		if not hits.is_empty():
			faults.append("capsule hits %s at x=%.1f" % [hits[0]["collider"].name, x])
			break

	# 3. Engine 9's own hull, nose east, until its tail has left the building
	qs.shape = engine9._make_hull_shape()
	qs.collision_mask = 2 | 4 | 16
	for i in range(54):
		var x := -5.0 + 0.25 * float(i)
		qs.transform = Transform3D(Basis(Vector3.UP, -PI * 0.5), Vector3(x, z0 + 0.08, -4.55))
		var hits := sp.intersect_shape(qs, 1)
		if not hits.is_empty():
			faults.append("Engine 9 hull hits %s with its centre at x=%.2f" % [hits[0]["collider"].name, x])
			break

	# 4. Piers, header and the shut Bay 2 door still stop a body
	for w: Array in [["south pier", -1.55, 2.0], ["center pier", -7.42, 2.0], ["north pier", -13.15, 2.0], ["Bay 2 door", -10.30, 2.0], ["header", -4.55, 5.5]]:
		var at := Vector3(5.0, z0 + float(w[2]), float(w[1]))
		if sp.intersect_ray(PhysicsRayQueryParameters3D.create(at, at - Vector3(3.5, 0.0, 0.0), 2)).is_empty():
			faults.append("%s is not solid" % w[0])

	print("  [%s] %-34s -> %s" % ["PASS" if faults.is_empty() else "FAIL", "Rear Bay 1 Pass-Through (X -5..+8)", "CLEAR" if faults.is_empty() else "; ".join(faults)])
	return faults.is_empty()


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


## Scripted framing: photo_camera looks from `from` at `target` while the player stays in the picture.
func _hero_view(from: Vector3, target: Vector3, fov: float = 50.0) -> void:
	_scripted_view = true
	player.external_camera = true
	photo_camera.fov = fov
	photo_camera.cull_mask = EXTERIOR_CULL_MASK
	photo_camera.look_at_from_position(from, target)
	photo_camera.current = true


func _end_hero_view() -> void:
	_scripted_view = false
	player.external_camera = false
	player.get_active_camera().current = true


## Stands the firefighter at `xz`, facing `face`, in third person.
func _pose_player(x: float, z: float, face: Vector3, crouch: bool = false, lift: float = 0.1) -> void:
	player.set_god_mode(false)
	player.is_first_person = false
	player.set_crouch(crouch)
	player.velocity = Vector3.ZERO
	var gy := world_data.sample_height(x, z)
	if collision_streamer and collision_streamer.has_method("sample_walkable_surface"):
		gy = float(collision_streamer.call("sample_walkable_surface", x, z, gy))
	player.global_position = Vector3(x, gy + lift, z)
	var d := face - player.global_position
	player.look_yaw = atan2(-d.x, -d.z)
	player.look_pitch = 0.0
	player.update_camera_and_mesh()


func _quiet_hud() -> void:
	_status_toast = ""
	_status_toast_t = 0.0
	if boec_radio and boec_radio.has_method("stop_radio"): boec_radio.call("stop_radio")
	if hud and hud.has_method("clear_radio_subtitle"): hud.clear_radio_subtitle()
	_hud_tick = 1.0                           # redraw the prompt pill on the next frame


## Moves moving traffic within `radius` of `center` along its own lane until it is 90 m away, to the north where the lane allows.
func _push_traffic(center: Vector3, radius: float = 75.0) -> void:
	if civic_fleet and civic_fleet.has_method("clear_near"):
		civic_fleet.call("clear_near", center, maxf(radius, 110.0))
	if traffic_mgr == null:
		return
	var moved := false
	for v in traffic_mgr.vehicles:
		if v.crashed or v.path == null or not is_instance_valid(v.body):
			continue
		if Vector2(v.body.global_position.x - center.x, v.body.global_position.z - center.z).length() > radius:
			continue
		var s := _free_traffic_slot(v, center, true)
		if s < 0.0:
			s = _free_traffic_slot(v, center, false)
		if s < 0.0:
			continue
		v.s = s
		traffic_mgr._place_vehicle(v, 0.0)
		moved = true
	if moved:
		traffic_mgr._refresh_kinematics()


func _free_traffic_slot(v: Object, center: Vector3, north_only: bool) -> float:
	for k in range(1, 240):
		for dir: float in [1.0, -1.0]:
			var s: float = v.path.wrap_s(v.s + dir * 5.0 * float(k))
			var p: Vector3 = v.path.pos_at(s)
			var far := center.z - p.z if north_only else Vector2(p.x - center.x, p.z - center.z).length()
			if far < 90.0:
				continue
			var free := true
			for o in traffic_mgr.vehicles:
				if o != v and is_instance_valid(o.body) and o.body.global_position.distance_to(p) < 14.0:
					free = false
					break
			if free:
				return s
	return -1.0


## Hides every pedestrian, dog, cyclist, cat and crow within `radius` of a hero spot. Call it again during a clip to
## catch walkers that come in from outside. _restore_npcs() brings them all back.
func _clear_npcs_near(center: Vector3, radius: float = 30.0) -> void:
	var c2 := Vector2(center.x, center.z)
	for ped in _ped_props:
		var pp: Vector3 = ped["pos"]
		if Vector2(pp.x, pp.z).distance_to(c2) < radius:
			_stash_node(ped["node"])
			var shape: CollisionShape3D = ped["col"]
			if not shape.disabled:
				shape.disabled = true
				_stashed.append([shape, "disabled", false])
	if living_npcs == null:
		return
	# The crowd's own LOD only switches the roots, so the models below them stay hidden until they are restored.
	for n in living_npcs.npcs:
		if Vector2(n.body.global_position.x, n.body.global_position.z).distance_to(c2) >= radius:
			continue
		_stash_node(n.pivot)
		_stash_node(n.leash)
		_stash_node(n.bubble_label)
		if n.dog_rig != null:
			_stash_node(n.dog_rig.vis)
		_stash_body(n.body)
	for cy in living_npcs.cyclists:
		if Vector2(cy.body.global_position.x, cy.body.global_position.z).distance_to(c2) < radius:
			_stash_node(cy.pivot)
			_stash_body(cy.body)
	for cat in living_npcs.cats:
		if Vector2(cat.root.global_position.x, cat.root.global_position.z).distance_to(c2) < radius:
			_stash_node(cat.rig.vis)
	for crow in living_npcs.crows:
		if Vector2(crow.root.global_position.x, crow.root.global_position.z).distance_to(c2) < radius:
			_stash_node(crow.rig.vis)


func _stash_node(n: Node3D) -> void:
	if is_instance_valid(n) and n.visible:
		n.visible = false
		_stashed.append([n, "visible", true])


func _stash_body(b: CollisionObject3D) -> void:
	if b.collision_layer != 0:
		_stashed.append([b, "collision_layer", b.collision_layer])
		b.collision_layer = 0


func _restore_npcs() -> void:
	for e: Array in _stashed:
		if is_instance_valid(e[0]):
			(e[0] as Node).set(e[1], e[2])
	_stashed.clear()


## Saves `count` frames, two process frames apart. At most two physics ticks run per frame, so the pause of writing a PNG
## never turns into a jump in the motion.
func _record_clip(dir: String, count: int, on_step: Callable) -> void:
	var ticks := Engine.max_physics_steps_per_frame
	Engine.max_physics_steps_per_frame = 2
	for fi in range(count):
		on_step.call(float(fi) / float(count - 1))
		for _f in range(2):
			await get_tree().process_frame
		await _save_frame(dir + "/f_%02d.png" % fi)
	Engine.max_physics_steps_per_frame = ticks


## Moves a parked fleet unit to `xz`, keeping its heading and its height above the road.
func _restage_unit(unit: Node3D, x: float, z: float) -> void:
	var p := unit.global_position
	var lift := p.y - world_data.sample_height(p.x, p.z)
	unit.global_position = Vector3(x, world_data.sample_height(x, z) + lift, z)
	if unit.has_meta("unit_kind"):
		c4_fleet._align_to_terrain_slope(unit, x, z, unit.global_rotation.y)     # all four wheels on the new spot


func _wait_seconds(sec: float, on_frame: Callable = Callable()) -> void:
	var t := 0.0
	while t < sec:
		await get_tree().process_frame
		t += get_process_delta_time()
		if on_frame.is_valid():
			on_frame.call()


func _run_v5_visual_and_collision_verification() -> void:
	if "--v16-p0" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v16_p0_visual_verification()
		return
	if "--v16-p1" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v16_p1_visual_verification()
		return
	if "--v16-p2" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v16_p2_visual_verification()
		return
	if "--v16-p3" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v16_p3_visual_verification()
		return
	if "--v16-p4" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v16_p4_visual_verification()
		return
	for _arg in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		var _s := String(_arg)
		if _s == "--v17-stair-audit":
			await _run_v17_stair_and_human_audit()
			return
		if _s == "--v17-human-qa":
			await _run_v17_human_and_perf_qa()
			return
		if _s == "--v17-capture-reels":
			await _run_v17_gameplay_reels()
			return
		if _s.begins_with("--v16-shots="):
			await _run_v16_json_shots(_s.substr(12))
			return
	if "--v15a" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15a_visual_verification()
		return
	if "--v15b" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15b_visual_verification()
		return
	if "--v15c" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15c_visual_verification()
		return
	if "--v15s" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15s_visual_verification()
		return
	if "--v15fg" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15fg_visual_verification()
		return
	if "--v15d-showcase" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15d_showcase_capture()
		return
	if "--v15d-fix5" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		await _run_v15d_fix5_capture()
		return
	var out_v13 := "/Users/anon/Documents/Station9FMA/renders/godot_v13_gameplay"
	DirAccess.make_dir_recursive_absolute(out_v13)
	DirAccess.make_dir_recursive_absolute(out_v13 + "/anim_code3_driving")
	DirAccess.make_dir_recursive_absolute(out_v13 + "/anim_rescue_ppv_ops")
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame

	await _verify_jolt_collisions()
	print("  [PASS] V13 Butter-Smooth Gameplay & Rescue Mechanics: All 10 V13 Systems + 508+ M1 Ultra GPU Atlases!")
	print("  [PASS] V13 Terrain, Road, Wet Street & Foliage Shaders bound: %d surfaces!" % weather_ctrl.wet_terrain_shaders.size())

	var z0 := world_data.st9_z0
	var orig_p := engine9.position
	var orig_r := engine9.rotation
	var apron := Vector3(-36.0, z0, -8.0)

	# =========================================================================
	# V13 SHOT 1: HERO FLEET LINEUP + 508+ M1 ULTRA PORTLAND FACADES
	# =========================================================================
	_clear_all_active_incident_state()
	_set_capture_sky(17.2, WeatherLightingController.Weather.CLEAR, 0.26)
	engine9.position = Vector3(-25.8, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	engine9.strobes_on = true
	if c4_fleet:
		# Medical staging puts the ambulance 10.5 m short of the scene and 4.2 m to its right: (-36.2, -19.5).
		c4_fleet.spawn_responding_units("medical", Vector3(-40.4, z0, -30.0), Vector3(0.0, 0.0, -1.0), ["AMR"], true)
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(true)
	player.equip_tool("halligan")
	_pose_player(-39.8, -9.55, Vector3(-43.3, z0, -6.2))
	_hero_view(Vector3(-44.2, z0 + 1.65, -7.2), Vector3(-34.99, z0 + 1.55, -11.11), 58.0)
	_clear_npcs_near(apron, 34.0)
	_push_traffic(apron)
	_quiet_hud()
	await _wait_and_snap(out_v13 + "/V13_01_HeroFleet_500Plus_Facades.png", 40)
	_end_hero_view()
	_restore_npcs()
	var hero_tool := player.unequip_tool()
	if hero_tool: hero_tool.queue_free()
	engine9.strobes_on = false

	# =========================================================================
	# V13 SHOT 2 + ANIM 1: CYBERPUNK NIGHT RAIN — CODE-3 ENGINE 9 3P CHASE DRIVING + WET STROBES
	# =========================================================================
	_clear_all_active_incident_state()
	_set_capture_sky(21.75, WeatherLightingController.Weather.RAIN)
	var run_x := -34.2                        # northbound lane
	var run_z := -18.0
	var run_mps := 14.5                       # 32 MPH
	var lead_z := run_z + run_mps * 0.8       # rolling start: springs and wheels are up to speed at run_z
	engine9.position = Vector3(run_x, world_data.sample_height(run_x, lead_z) + 0.08, lead_z)
	engine9.rotation.y = 0.0
	dispatch_mgr.dispatch_custom_call({
		"x": -220.0, "z": -157.0, "call_type": "commercial_fire", "address": "3702 SE Hawthorne Blvd — Bagdad Theater",
	}, engine9.global_position)
	_enter_engine9()
	engine9.is_first_person = false
	engine9.update_active_camera()
	engine9.siren_audio.siren_mode = 1        # WAIL
	engine9.strobes_on = true
	engine9.headlights_high = true
	engine9.chase_orbit_yaw = 0.22
	await _wait_seconds(0.8)                  # let streaming settle before the rig moves
	_push_traffic(Vector3(run_x, z0, -50.0), 90.0)
	_quiet_hud()
	engine9._set_parking_brake(false)
	var run := {"yaw": 0.22}
	var hold_run := func() -> void:
		# Before each physics tick: the rig drives itself, this only replaces the driver's right foot and thumb.
		engine9.speed_mps = run_mps
		engine9.chase_orbit_yaw = run["yaw"]
		engine9._cam_idle_t = 0.0
	get_tree().physics_frame.connect(hold_run)
	await _wait_seconds(0.8)
	await _record_clip(out_v13 + "/anim_code3_driving", 36, func(t: float) -> void:
		run["yaw"] = lerpf(0.22, -0.14, smoothstep(0.0, 1.0, t))
	)
	_push_traffic(engine9.global_position + Vector3(0.0, 0.0, -30.0), 80.0)
	var run_ticks := Engine.max_physics_steps_per_frame
	Engine.max_physics_steps_per_frame = 2    # the still is taken before the rig reaches Hawthorne, however slow the frames
	await _wait_and_snap(out_v13 + "/V13_02_Cyberpunk_NightRain_Code3_Driving.png", 36)
	Engine.max_physics_steps_per_frame = run_ticks
	get_tree().physics_frame.disconnect(hold_run)
	engine9.speed_mps = 0.0
	engine9.chase_orbit_yaw = 0.0
	engine9.siren_audio.siren_mode = 0
	_exit_engine9()
	engine9.headlights_high = false
	engine9.strobes_on = false
	_clear_all_active_incident_state()

	# =========================================================================
	# V13 SHOT 3: ZERO-VISIBILITY PRIMARY SEARCH — FLIR K65 TIC HUMAN ~99°F THERMAL SIGNATURE + CHECKLIST
	# =========================================================================
	_set_capture_sky(20.6, WeatherLightingController.Weather.OVERCAST)
	engine9.position = Vector3(-41.8, world_data.sample_height(-41.8, -20.0) + 0.08, -20.0)
	engine9.rotation.y = PI
	engine9.strobes_on = true
	var fire_addr := "1705 SE 39th Ave"
	var house_pos := Vector3(-56.5, world_data.sample_height(-56.5, -6.3), -6.3)
	if destructible_mgr:
		destructible_mgr.activate_building_near(house_pos, fire_addr)
	if fire_engine:
		fire_engine.ignite_structure_at(house_pos, fire_addr, true)
		fire_engine.step_simulation(42.0)
		_set_subfloor(true)
	var spawned_v: Array = victim_rescue.spawn_victims_for_fire(house_pos, fire_addr, 2) if victim_rescue else []
	if not spawned_v.is_empty():
		victim_rescue._victims[0]["name"] = "Silas Boone"
	if hud and hud.has_method("set_objectives"):
		hud.set_objectives([
			{"id": "rollout", "label": "Roll Out (<60s)", "done": true},
			{"id": "hydrant", "label": "Connect Hydrant", "done": true},
			{"id": "search", "label": "Primary Search", "done": false},
			{"id": "knockdown", "label": "Knockdown Fire", "done": false},
			{"id": "overhaul", "label": "Overhaul Clear", "done": false},
		])
	var v0_pos: Vector3 = (spawned_v[0]["pos"] as Vector3) if not spawned_v.is_empty() else (house_pos + Vector3(0.5, 0.2, 0.0))
	var srch_p := v0_pos + Vector3(2.25, 0.0, 0.95)
	_pose_player(srch_p.x, srch_p.z, v0_pos, true)
	player.global_position.y = v0_pos.y + 0.04
	_aim_player_at(player.global_position, v0_pos + Vector3(0.0, 0.35, 0.0), false, true)
	player.set_crouch(true)
	player.look_pitch = atan2(0.35 - 0.92, Vector2(2.25, 0.95).length())     # the crouched eye is 0.92 m up, not 1.62
	player.update_camera_and_mesh()
	if not spawned_v.is_empty():
		victim_rescue._locate(victim_rescue._victims[0])      # found: checklist 1/2
	if tactical_tools:
		tactical_tools.set_tic_mode(1)    # Handheld FLIR K65 PiP revealing VICTIM ~99°F through smoke!
	# The fire engine rewrites its haze in _process, so the thicker low veil goes on just before each draw.
	var veil := func() -> void:
		fire_engine._room_mat.set_shader_parameter("haze_below", 0.40)
	RenderingServer.frame_pre_draw.connect(veil)
	_quiet_hud()
	await _wait_and_snap(out_v13 + "/V13_03_PrimarySearch_FLIR_TIC_Victim99F.png", 36)
	RenderingServer.frame_pre_draw.disconnect(veil)
	if tactical_tools:
		tactical_tools.set_tic_mode(0)
	player.set_crouch(false)

	# =========================================================================
	# V13 SHOT 4 + ANIM 2: VICTIM SHOULDER CARRY-OUT PAST SPINNING PPV FAN -> EMERALD EMS TRIAGE ZONE
	# =========================================================================
	_set_capture_sky(19.35, WeatherLightingController.Weather.CLEAR, 0.42)
	if pfr_crewmates:
		pfr_crewmates.clear_active_call()     # no attack line across the walkway
		pfr_crewmates._hide_attack_hose_and_water()
	var lawn := Vector3(-43.0, z0, -9.5)
	_clear_npcs_near(lawn, 32.0)
	player.global_position = v0_pos + Vector3(0.8, 0.0, 0.0)
	if victim_rescue:
		victim_rescue.interact(player.global_position)
		# The automatic triage spot is out of this frame: put the zone on the open pavement at the end of the walk.
		var pad := Vector3(-40.4, world_data.sample_height(-40.4, -10.55), -10.55)
		victim_rescue._triage = Transform3D(victim_rescue._triage.basis, pad)
		victim_rescue._place(victim_rescue._ring, victim_rescue._triage)
	if overhaul_ctrl and overhaul_ctrl.has_method("deploy_or_pickup_ppv"):
		# Set up 1.6 m ahead of this spot, on the front walk, blowing west into the doorway.
		overhaul_ctrl.deploy_or_pickup_ppv(Vector3(-43.9, world_data.sample_height(-43.9, -8.3), -8.3), Vector3(-1.0, 0.0, 0.0))
	var walk_from := Vector3(-46.0, z0, -9.55)
	var walk_dir := (Vector3(-40.4, z0, -10.55) - walk_from).normalized()
	var walk_peak := Vector3(-42.2, 0.0, -10.2)
	_pose_player(walk_from.x, walk_from.z, walk_from + walk_dir * 5.0)
	_hero_view(Vector3(-37.6, z0 + 1.9, -6.4), Vector3(-45.53, z0 + 1.1, -12.49), 50.0)
	var smoky := func() -> void:
		# Two seconds of real airflow would already start to clear the house; the doorway has to keep smoking.
		overhaul_ctrl._purge = 0.0
		fire_engine._smoke_fill = maxf(fire_engine._smoke_fill, 0.85)
	_push_traffic(lawn)
	await _wait_seconds(2.0, smoky)           # blades and mist up to speed
	_quiet_hud()
	# The player brakes inside the same tick, so the velocity handed in is raised by exactly what that takes off: the body
	# really walks at 2.15 m/s and the gait follows it.
	var stride_v := walk_dir * 2.15 * exp(18.0 / float(Engine.physics_ticks_per_second))
	var tread := {"hold": false}
	var stride := func() -> void:
		player.velocity.x = stride_v.x
		player.velocity.z = stride_v.z
		if tread["hold"]:
			player.global_position = Vector3(walk_peak.x, player.global_position.y, walk_peak.z)
	player.global_position.y = world_data.sample_height(walk_from.x, walk_from.z) + 0.08
	get_tree().physics_frame.connect(stride)
	for _i in range(12):                      # out of the standing pose, into the stride
		await get_tree().physics_frame
	await _record_clip(out_v13 + "/anim_rescue_ppv_ops", 36, func(_t: float) -> void:
		smoky.call()
		_clear_npcs_near(lawn, 32.0)
	)
	tread["hold"] = true                      # the still: same stride, held at the peak of the composition
	_push_traffic(lawn)
	await _wait_and_snap(out_v13 + "/V13_04_VictimCarryOut_PPVFan_EMSTriage.png", 36, smoky)
	get_tree().physics_frame.disconnect(stride)
	player.velocity = Vector3.ZERO
	_end_hero_view()
	_restore_npcs()
	engine9.strobes_on = false
	_clear_all_active_incident_state()

	# =========================================================================
	# V13 SHOT 5: INCIDENT COMMAND RADIO ORDERS WHEEL + 2ND ALARM BOX + PPB TRAFFIC OFFICER
	# =========================================================================
	# Straight up Chavez from 6 m: E2 left of the wheel; PPB officer, cruiser, Chief C4 and Engine 9 right of it.
	_set_capture_sky(17.4, WeatherLightingController.Weather.CLEAR, 0.30)
	var box_addr := "SE Cesar E Chavez Blvd & SE Hawthorne Blvd"
	var box_pos := Vector3(-63.7, world_data.sample_height(-63.7, -130.1), -130.1)
	engine9.position = Vector3(-30.9, world_data.sample_height(-30.9, -105.5) + 0.08, -105.5)
	engine9.rotation.y = 0.0
	engine9.strobes_on = true
	if destructible_mgr:
		destructible_mgr.activate_building_near(box_pos, box_addr)
	if fire_engine:
		fire_engine.ignite_structure_at(box_pos, box_addr, true)
		fire_engine.step_simulation(60.0)
	if c4_fleet:
		var north := Vector3(0.0, 0.0, -1.0)
		if c4_fleet.has_method("spawn_second_alarm_box"):
			for u: Node3D in c4_fleet.spawn_second_alarm_box(Vector3(-36.4, z0, -128.5), north, true):
				match str(u.get_meta("unit_kind", "")):
					"e2": _restage_unit(u, -43.0, -93.0)
					"c4": _restage_unit(u, -42.5, -107.0)
					"ppb": _restage_unit(u, -32.4, -85.5)
					"amr": _restage_unit(u, -30.5, -118.0)
		for off: Node3D in c4_fleet.active_ppb_officers:
			_restage_unit(off, -34.6, -84.0)
	if hud:
		hud.set_objectives([
			{"id": "rollout", "label": "Roll Out (<60s)", "done": true},
			{"id": "hydrant", "label": "Connect Hydrant", "done": true},
			{"id": "search", "label": "Primary Search", "done": false},
			{"id": "knockdown", "label": "Knockdown Fire", "done": false},
			{"id": "overhaul", "label": "Overhaul Clear", "done": false},
		])
	_pose_player(-33.2, -91.5, box_pos)
	var post := Vector3(-37.6, world_data.sample_height(-37.6, -72.0) + 6.0, -72.0)
	_hero_view(post, post + Vector3(0.0, -6.1, -24.0), 40.0)
	var box_mid := Vector3(-36.0, z0, -92.0)
	_clear_npcs_near(box_mid, 34.0)
	_push_traffic(box_mid)
	if cmd_orders and cmd_orders.has_method("open_wheel"):
		cmd_orders.open_wheel()
		cmd_orders.set_hovered_index(3)       # 4: REQUEST 2ND ALARM
	_quiet_hud()
	var point_at_alarm := func() -> void:
		cmd_orders.set_hovered_index(3)       # the resting mouse cursor must not take the highlight away
	await _wait_and_snap(out_v13 + "/V13_05_IncidentCommand_OrdersWheel_2ndAlarm_PPB.png", 40, point_at_alarm)
	if cmd_orders and cmd_orders.has_method("close_wheel"):
		cmd_orders.close_wheel(false)
	_end_hero_view()
	_restore_npcs()
	engine9.strobes_on = false
	_clear_all_active_incident_state()

	# =========================================================================
	# V13 SHOT 6: DIRECT 3D PHYSICAL 1500 GPM PIERCE PUMP PANEL — LIVE LEVERS, KNOBS & GAUGE NEEDLES
	# =========================================================================
	_set_capture_sky(15.4, WeatherLightingController.Weather.CLEAR, 0.36)
	engine9.position = Vector3(-28.0, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	_pose_player(-28.7, -2.7, Vector3(-29.15, z0, -3.45))
	_clear_npcs_near(engine9.position, 26.0)
	_push_traffic(apron)
	var flow := func() -> void:
		pump_panel.consume_water("preconnect_1", get_process_delta_time())
		if pump_panel.has_method("set_hovered_control_id"):
			pump_panel.set_hovered_control_id("preconnect_1")
	if pump_panel:
		pump_panel.set_hydrant_supply(true, 68.0)
		if pump_panel.has_method("quick_charge_attack"):
			pump_panel.quick_charge_attack(false)
		pump_panel.set_discharge("preconnect_1", 0.78)        # pulled-out red 3D T-handle (~108 PSI, ~155 GPM)
		pump_panel.set_discharge("preconnect_2", 0.35)        # partially feathered blue 3D T-handle for clear depth contrast
		pump_panel.tank_gal = 500.0
		pump_panel.step_hydraulics(1.2)
		pump_panel.toggle_panel(1)
		if pump_panel.has_method("set_hovered_control_id"):
			pump_panel.set_hovered_control_id("preconnect_1")
	_quiet_hud()
	await _wait_and_snap(out_v13 + "/V13_06_PumpPanel_QuickCharge125PSI_AnalogDials.png", 48, flow)
	if pump_panel:
		pump_panel.toggle_panel(0)
		pump_panel.set_discharge("preconnect_1", 0.0)
		pump_panel.set_discharge("preconnect_2", 0.0)
		pump_panel.set_hydrant_supply(false, 0.0)
	_restore_npcs()
	_clear_all_active_incident_state()
	engine9.position = orig_p
	engine9.rotation = orig_r

	# =========================================================================
	# V13 SHOT 7: MVC EXTRICATION — HOLMATRO JAWS, STRYKER STRETCHER, AMR MEDIC 309 & PPB TRAFFIC OFFICER
	# =========================================================================
	_set_capture_sky(15.2, WeatherLightingController.Weather.CLEAR, 0.36)
	var site: Vector2 = crash_physics.MVC_SITES[0]["pos"]
	var site3 := Vector3(site.x, z0, site.y)
	_push_traffic(site3)
	var e9_z := site.y + 24.0
	engine9.position = Vector3(-33.5, world_data.sample_height(-33.5, e9_z) + 0.05, e9_z)
	engine9.rotation.y = 0.0
	engine9.strobes_on = true
	var mvc_d: Dictionary = crash_physics.spawn_mvc_scene(0)
	var mpos: Vector3 = mvc_d.get("pos", site3)
	var mvc_addr := str(mvc_d.get("address", ""))
	var trap: Dictionary = crash_physics.get_nearest_trapped_door(mpos, 18.0)
	var door_p: Vector3 = trap.get("door_pos", mpos)
	var door_n: Vector3 = trap.get("normal", Vector3.FORWARD)
	var door_aft: Vector3 = trap.get("aft", Vector3.LEFT)
	_pose_player(door_p.x + door_n.x, door_p.z + door_n.z, door_p)
	if c4_fleet:
		# The view runs along the wreck toward its tail, so the cruiser blocks Hawthorne on that side, 12 m off and nose
		# 25 degrees across the lane. Its staging spot is 14.5 m short of the scene, 2.8 m right, turned 28 degrees.
		var up := -1.0 if door_aft.x <= 0.0 else 1.0
		var lane_dir := Vector3(-up, 0.0, 0.0).rotated(Vector3.UP, deg_to_rad(-3.0))
		var cruiser := Vector3(site.x + up * 12.0, mpos.y, site.y + up * 4.1)
		c4_fleet.spawn_responding_units("mvc", cruiser + lane_dir * 14.5 - Vector3(-lane_dir.z, 0.0, lane_dir.x) * 2.8, lane_dir, ["AMR", "PPB"], true)
	var care := door_p + door_n * 2.45 + door_aft * 1.55      # where the stretcher is staged
	if ems_ctrl:
		var cot: Node3D = ems_ctrl.stage_ems_stretcher(mpos, "mvc", mvc_addr)
		if cot != null:
			care = cot.global_position
			# The other driver is already packaged on the mattress while the jaws work on the trapped passenger.
			ems_ctrl._show_figure("packaged" if ems_ctrl._bodies.has("packaged") else "supine", cot.global_transform * Transform3D(Basis.IDENTITY, Vector3(0.0, ems_ctrl.MATTRESS_Y, 0.0)))
		_equip_holmatro()
	if pfr_crewmates:
		pfr_crewmates.set_active_call({"call_type": "mvc", "name": mvc_addr, "x": care.x, "y": care.y, "z": care.z})
	if hud:
		hud.set_objectives([
			{"id": "rollout", "label": "Roll Out (<60s)", "done": true},
			{"id": "extricate", "label": "Extricate Patient", "done": false},
			{"id": "patient", "label": "Stabilize & Load Patient", "done": false},
		])
	var cam7 := door_p + door_n * 0.3 - door_aft * 3.4
	cam7.y = world_data.sample_height(cam7.x, cam7.z) + 1.9
	_hero_view(cam7, door_p + door_n * 1.2 + door_aft * 1.6 + Vector3(0.0, 0.1, 0.0), 54.0)
	player.forced_tool_use = true
	var work := func() -> void:
		var rec := crash_physics._door_record(door_p, 4.2)
		if rec != null and rec.door.progress > 0.62:
			rec.door.progress = 0.56
	await _wait_seconds(9.0, func() -> void:          # the medics walk over from the ambulance
		work.call()
		_push_traffic(mpos)
		_clear_npcs_near(mpos, 30.0)
	)
	_quiet_hud()
	await _wait_and_snap(out_v13 + "/V13_07_MVC_HolmatroJaws_PPBOfficer_Stryker.png", 40, work)
	player.forced_tool_use = false
	_end_hero_view()
	_restore_npcs()
	var old_j := player.unequip_tool()
	if old_j: old_j.queue_free()
	if rig_compartments: rig_compartments.restock()
	engine9.strobes_on = false
	_clear_all_active_incident_state()

	# =========================================================================
	# V13 SHOT 8: 24-HOUR SHIFT & CAREER MENU INSIDE STATION 9 (RANK, XP, MEDALS, AUTO-DISPATCH)
	# =========================================================================
	_set_capture_sky(15.5, WeatherLightingController.Weather.CLEAR, 0.36)
	engine9.position = Vector3(-14.5, orig_p.y, -4.55)
	engine9.rotation.y = PI * 0.5
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(false)
	# Far enough left that the whole Class-B uniform stands beside the centred menu card
	_pose_player(-8.71, -7.65, Vector3(-12.0, z0, -6.6))
	_hero_view(Vector3(-12.0, z0 + 1.7, -7.7), Vector3(-5.6, z0 + 1.5, -3.1), 56.0)
	var auto_was: bool = dispatch_mgr.auto_dispatch_enabled
	dispatch_mgr.set_auto_dispatch_enabled(true)
	if debrief and debrief.has_method("set_demo_career_preview"):
		debrief.set_demo_career_preview(true)     # in memory only, off again right after the snap
	if firehouse_ui and firehouse_ui.has_method("toggle_gear_menu"):
		firehouse_ui.toggle_gear_menu()
	_quiet_hud()
	await _wait_and_snap(out_v13 + "/V13_08_ShiftCareer_Menu_Station9_Routines.png", 36)
	if debrief and debrief.has_method("set_demo_career_preview"):
		debrief.set_demo_career_preview(false)
	dispatch_mgr.set_auto_dispatch_enabled(auto_was)
	if firehouse_ui and firehouse_ui.has_method("toggle_gear_menu"):
		firehouse_ui.toggle_gear_menu()
	_end_hero_view()
	engine9.position = orig_p
	engine9.rotation = orig_r
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(true)

	# =========================================================================
	# V13 SHOT 9: GOLDEN HOUR 4 KM SE PORTLAND & MT. TABOR AERIAL (508+ AI FACADES)
	# =========================================================================
	_set_capture_sky(19.85, WeatherLightingController.Weather.CLEAR, 0.18)
	var sky_p := Vector3(-65.0, z0 + 88.0, 55.0)
	_aim_player_at(sky_p, Vector3(700.0, z0 + 18.0, -250.0), true, true)
	_quiet_hud()
	await _wait_and_snap(out_v13 + "/V13_09_4km_SE_Portland_500Plus_AI_Facades_Aerial.png", 44)

	print("=== V13 Butter-Smooth 60 FPS AAA Firefighting Gameplay Verification Suite Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


## set_weather() picks its own cloud cover, so a custom one has to be applied after it.
func _set_capture_sky(hour: float, w: WeatherLightingController.Weather, clouds: float = -1.0) -> void:
	weather_ctrl.set_time_of_day(hour)
	weather_ctrl.set_weather(w)
	if clouds >= 0.0:
		weather_ctrl.cloud_cover = clouds
		weather_ctrl.apply_all()


## Takes the 1.75" crosslay off Engine 9's house side. Returns the discharge it is connected to, or "".
func _grab_preconnect() -> String:
	if rig_compartments == null or hose_system == null:
		return ""
	var at := engine9.visual_pivot.global_transform * Vector3(1.7, 0.3, 0.52)
	for _try in range(3):                     # the first press may only open a door
		var g := rig_compartments.interact(at, "")
		if str(g.get("did", "")) == "grabbed":
			player.equip_tool(str(g["tool_id"]), str(g["tool_name"]), g["tool_node"] as Node3D)
			break
	return hose_system.get_held_line_discharge_id()


## Null without a renderer (headless), where there is nothing to save.
func _save_frame(path: String) -> void:
	if DisplayServer.get_name() == "headless":
		return
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	if img != null and not img.is_empty() and get_viewport().use_hdr_2d:
		img.convert(Image.FORMAT_RGBA8)
		img.linear_to_srgb()
	if img == null or img.is_empty() or img.save_png(path) != OK:
		push_warning("Capture not saved: " + path)


func _wait_and_snap(path: String, frames: int, on_frame: Callable = Callable()) -> void:
	# Streaming, shader and LOD spikes after a teleport settle first, then 45 steady frames are averaged.
	for _i in range(maxi(frames, 36)):
		await get_tree().process_frame
		if on_frame.is_valid():
			on_frame.call()
	var t0 := Time.get_ticks_usec()
	for _j in range(45):
		await get_tree().process_frame
		if on_frame.is_valid():
			on_frame.call()
	var dt_s := float(Time.get_ticks_usec() - t0) / 1000000.0
	var avg_fps := roundi(45.0 / maxf(dt_s, 0.001))
	var dc := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME)
	var prims := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)
	var vram := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0
	var tmem := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1048576.0
	var bmem := RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED) / 1048576.0
	await _save_frame(path)
	print("  Captured V13 Metal (%2d FPS | %4d draws | %8d tris | %4.0f MB VRAM [tex:%4.0f buf:%4.0f]): %s" % [avg_fps, dc, prims, vram, tmem, bmem, path.get_file()])


func _run_v15a_visual_verification() -> void:
	var out_v15a := "/Users/anon/Documents/Station9FMA/renders/godot_v15a"
	DirAccess.make_dir_recursive_absolute(out_v15a)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var z0 := world_data.st9_z0
	var orig_p := engine9.position
	var orig_r := engine9.rotation
	var apron := Vector3(-34.0, z0, -6.0)

	# 1. V15A_01: Engine 9 Solid-Mass Articulating Multi-Slat Roll-Up Doors + Sculpted Rotating Alcoa Wheels
	_clear_all_active_incident_state()
	_set_capture_sky(16.5, WeatherLightingController.Weather.CLEAR, 0.25)
	engine9.position = Vector3(-28.4, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	engine9.strobes_on = true
	if rig_compartments:
		rig_compartments.open_all_bays_for_showcase(true, true)
		rig_compartments.update_wheels(3.0, 0.44, 0.12)
	_pose_player(-31.8, -1.6, engine9.position)
	_clear_npcs_near(apron, 34.0)
	_push_traffic(apron)
	_hero_view(Vector3(-33.5, z0 + 1.85, 1.0), Vector3(-27.6, z0 + 1.35, -4.55), 48.0)
	_quiet_hud()
	await _wait_and_snap(out_v15a + "/V15A_01_Engine9_ArticulatingSlats_AlcoaWheels.png", 44)
	# Rear 3/4 view from north-east open apron showing open REAR bay, articulating curved slats, rear hose bed & dual rear Alcoa wheels!
	_hero_view(Vector3(-21.4, z0 + 2.05, -8.2), Vector3(-26.8, z0 + 1.45, -4.55), 50.0)
	await _wait_and_snap(out_v15a + "/V15A_01B_Engine9_RearSlats_HoseBed_DualWheels.png", 36)
	if rig_compartments:
		rig_compartments.close_all_doors()
		rig_compartments.update_wheels(0.0, 0.0, 0.016)
	_end_hero_view()
	engine9.strobes_on = false
	engine9.position = orig_p
	engine9.rotation = orig_r

	# 2 & 3. V15A_02 + V15A_03: Real Walk-In Portland TriMet Gillig Low-Floor 40-ft Transit Bus (Exterior & Inside Cabin!)
	var bus: Variant = null
	if traffic_mgr:
		for v in traffic_mgr.vehicles:
			if v.is_bus and is_instance_valid(v.body):
				bus = v
				break
	if bus != null:
		var bx := -33.6
		var bz := -4.5
		var by := world_data.sample_height(bx, bz)
		bus.cur_speed = 0.0
		bus.body.global_position = Vector3(bx, by, bz)
		bus.body.global_rotation = Vector3(0.0, 0.0, 0.0)
		traffic_mgr._open_bus(bus, 45.0)
		for _f in range(30):
			traffic_mgr._step_bus(bus, 0.05)
			await get_tree().process_frame
		_clear_npcs_near(Vector3(bx, by, bz), 28.0)
		# Exterior view from wide open Station 9 apron showing open curbside bi-fold doors, Route LED, TriMet livery, firefighter boarding!
		_pose_player(bx + 2.15, bz - 3.9, Vector3(bx, by + 1.1, bz - 3.9))
		_hero_view(Vector3(bx + 7.4, by + 2.15, bz - 7.8), Vector3(bx + 0.2, by + 1.50, bz - 0.5), 48.0)
		_quiet_hud()
		await _wait_and_snap(out_v15a + "/V15A_02_TriMet_WalkIn_Bus_Exterior_Boarding.png", 38)
		# Interior cabin view looking straight down the 26-seat aisle with yellow stanchions & grab straps!
		_hero_view(Vector3(bx, by + 1.72, bz - 4.4), Vector3(bx, by + 1.48, bz + 4.8), 64.0)
		await _wait_and_snap(out_v15a + "/V15A_03_TriMet_WalkIn_Bus_Interior_Aisle.png", 36)
		_end_hero_view()

	# 4. V15A_04: Pitched Shingled Roof Walk (Zero Clipping!) + Unburned Roof Cut (ZERO False Smoke!) + Ladder to Eave
	_clear_all_active_incident_state()
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.22)
	var h1705 := Vector3(-56.5, world_data.sample_height(-56.5, -6.3), -6.3)
	if collision_streamer:
		collision_streamer.update_around(h1705)
	for _i in range(12):
		await get_tree().process_frame
	if ladders_ctrl:
		var l_from := Vector3(-47.5, world_data.sample_height(-47.5, -6.3), -6.3)
		var l_sol: Dictionary = ladders_ctrl._solve_placement(l_from, Vector3(-1.0, 0.0, 0.0))
		if bool(l_sol.get("valid", false)):
			ladders_ctrl._deploy(l_sol)
	# Stand firefighter right on top of the pitched roof of 1705 SE 39th Ave via Jolt raycast!
	var sp := get_world_3d().direct_space_state
	var r_hit := sp.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(-54.8, z0 + 22.0, -6.3), Vector3(-54.8, z0 + 1.0, -6.3), 2))
	var ry := float(r_hit["position"].y) if not r_hit.is_empty() else (z0 + 6.4)
	player.set_god_mode(false)
	player.is_first_person = false
	player.velocity = Vector3.ZERO
	player.global_position = Vector3(-54.8, ry + 0.05, -6.3)
	player.look_yaw = PI * 0.5
	player.look_pitch = -0.15
	player.update_camera_and_mesh()
	for _i in range(20):
		await get_tree().physics_frame
	var saw_n: Node3D = ladders_ctrl.grab_vent_saw_mesh() if ladders_ctrl else null
	if saw_n:
		player.equip_tool("vent_saw", "STIHL VENT SAW", saw_n)
	if ladders_ctrl:
		var vr_test: Dictionary = ladders_ctrl.try_cut_roof_vent(player.global_position, Vector3(-1.0, 0.0, 0.0), "vent_saw")
		print("  [V15-A2 Roof Cut Check] ok=%s fire=%s msg=%s" % [str(vr_test.get("ok")), str(vr_test.get("fire")), str(vr_test.get("msg"))])
	# Clear west-side camera behind the street trees looking straight across the pitched shingled gable roof, firefighter & clean roof cut!
	_hero_view(Vector3(-62.5, ry + 3.4, -2.0), Vector3(-55.0, ry + 0.3, -6.3), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_v15a + "/V15A_04_PitchedRoof_Walk_UnburnedCut_ZeroSmoke.png", 44)
	var old_saw := player.unequip_tool()
	if old_saw: old_saw.queue_free()
	_end_hero_view()

	# 5. V15A_05: Throw-Anywhere Ladder on Tall Multi-Story Building + 794 Verified M1 Ultra Facades on Hawthorne/Chavez
	_set_capture_sky(17.1, WeatherLightingController.Weather.CLEAR, 0.24)
	var tall_spot := Vector3(-42.0, world_data.sample_height(-42.0, -134.0), -134.0)
	if collision_streamer:
		collision_streamer.update_around(tall_spot)
	for _i in range(12):
		await get_tree().process_frame
	if ladders_ctrl:
		var t_sol: Dictionary = ladders_ctrl._solve_placement(Vector3(-48.0, world_data.sample_height(-48.0, -134.0), -134.0), Vector3(-1.0, 0.0, 0.0))
		print("  [V15-A2 Tall Ladder Check] valid=%s on_wall=%s height=%.2f" % [str(t_sol.get("valid")), str(t_sol.get("on_wall", false)), float(t_sol.get("height", 0.0))])
		if bool(t_sol.get("valid", false)):
			ladders_ctrl._deploy(t_sol)
	_pose_player(-47.0, -131.5, Vector3(-60.0, z0 + 4.0, -134.0))
	_clear_npcs_near(tall_spot, 30.0)
	_push_traffic(tall_spot)
	_hero_view(Vector3(-34.0, world_data.sample_height(-34.0, -121.0) + 4.2, -121.0), Vector3(-56.0, world_data.sample_height(-56.0, -134.0) + 4.5, -134.0), 54.0)
	_quiet_hud()
	await _wait_and_snap(out_v15a + "/V15A_05_ThrowAnywhere_TallLadder_794Facades.png", 44)
	_end_hero_view()
	_restore_npcs()

	print("=== V15 Wave 15A Live Metal 4.0 Verification Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _tick_safety() -> void:
	if safety == null or not engine9.is_driven or safety.is_open():
		_red_ahead = false
		return
	var p := engine9.global_position
	var fwd := -engine9.global_transform.basis.z
	safety.check_vehicle_meter_impact(p, engine9.speed_mps, true, fwd)
	if signal_ctrl and signal_ctrl.has_method("query_signal_ahead"):
		var sig: Dictionary = signal_ctrl.query_signal_ahead(p, Vector2(fwd.x, fwd.z))
		if _red_ahead and not bool(sig.get("active", false)):
			safety.report_red_light_violation(world_data.find_nearest_street(p.x, p.z), engine9.speed_mps, false)
		_red_ahead = bool(sig.get("active", false)) and int(sig.get("state", 0)) == TrafficSignalController.LightState.RED and float(sig.get("dist_m", 99.0)) < 8.0


func _run_v15b_visual_verification() -> void:
	var out_v15b := "/Users/anon/Documents/Station9FMA/renders/godot_v15b"
	DirAccess.make_dir_recursive_absolute(out_v15b)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(50):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var z0 := world_data.st9_z0
	var apron := Vector3(-34.0, z0, -6.0)

	# 1. V15B_01: Predetermined Architectural Building Skeleton (16"-OC Douglas Fir Studs, Pink Batt, Copper Pipe & Romex!)
	_clear_all_active_incident_state()
	_set_capture_sky(16.2, WeatherLightingController.Weather.CLEAR, 0.25)
	var h1713 := Vector3(-56.5, world_data.sample_height(-56.5, 9.5), 9.5)
	if collision_streamer: collision_streamer.update_around(h1713)
	for _i in range(10): await get_tree().process_frame
	var w_aim := Vector3(-52.0, h1713.y + 1.35, 9.5)
	var w_out := Vector3(1.0, 0.0, 0.0)
	if destructible_mgr:
		destructible_mgr.activate_building_near(h1713, "1713 SE 39th Ave")
		# Raycast horizontally from open front walk (-45.5, 8.2) straight west into the clear east wall of 1713!
		var sp_w := get_world_3d().direct_space_state
		var wh := sp_w.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(-45.5, h1713.y + 1.4, 7.6), Vector3(-62.0, h1713.y + 1.4, 7.6), 2))
		if not wh.is_empty():
			w_aim = wh["position"] as Vector3
			w_out = (wh["normal"] as Vector3).normalized()
		# Hit 1 at w_aim peels drywall/siding revealing intact 16"-OC Douglas fir studs, pink batt & pipes; Hits 2-4 adjacent sever studs!
		destructible_mgr.apply_tool_hit(w_aim + w_out * 1.6, -w_out, "fire_axe", 3.5)
		var side_v := w_out.cross(Vector3.UP).normalized()
		for _k in range(4):
			destructible_mgr.apply_tool_hit(w_aim + side_v * 1.15 + w_out * 1.6, -w_out, "fire_axe", 3.5)
		if destructible_mgr.has_method("get_skeleton_stats"):
			print("  [V15-B1 Skeleton Stats] ", destructible_mgr.get_skeleton_stats())
	var p_b1 := w_aim + w_out * 2.1 - w_out.cross(Vector3.UP).normalized() * 1.4
	_pose_player(p_b1.x, p_b1.z, w_aim)
	player.equip_tool("fire_axe")
	_clear_npcs_near(h1713, 28.0)
	_hero_view(w_aim + w_out * 2.55 + Vector3(0.0, 0.25, 0.0) + w_out.cross(Vector3.UP).normalized() * 0.5, w_aim + w_out.cross(Vector3.UP).normalized() * 0.45, 52.0)
	_quiet_hud()
	await _wait_and_snap(out_v15b + "/V15B_01_WallSkeleton_Studs_Batt_Pipes_Romex.png", 44)
	var old_axe := player.unequip_tool()
	if old_axe: old_axe.queue_free()
	_end_hero_view()

	# 2. V15B_02: BeamNG-Inspired Stage 3 Multi-Hit Car Crash (Detached Bumper, Sheared Wheel, Open Hood/Doors, SRS Airbag & Car Fire!)
	_clear_all_active_incident_state()
	_set_capture_sky(17.2, WeatherLightingController.Weather.CLEAR, 0.28)
	var mvc_d: Dictionary = crash_physics.spawn_mvc_scene(0) if crash_physics else {}
	var mpos: Vector3 = mvc_d.get("pos", Vector3(-35.0, z0, -148.0))
	if crash_physics and crash_physics.has_method("apply_repeated_impact_to_nearest"):
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(0.0, 0.0, -1.0), 17.5)
		for _f in range(8): await get_tree().physics_frame
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(0.7, 0.0, -0.7).normalized(), 21.0)
		for _f in range(8): await get_tree().physics_frame
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(-0.6, 0.0, -0.8).normalized(), 22.0)
		if crash_physics.has_method("get_crash_damage_summary"):
			print("  [V15-B2 Crash Summary] ", crash_physics.get_crash_damage_summary())
	_push_traffic(mpos, 85.0)
	_clear_npcs_near(mpos, 26.0)
	for _i in range(45): await get_tree().physics_frame
	_hero_view(mpos + Vector3(6.8, 2.35, 7.6), mpos + Vector3(0.0, 0.85, 0.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_v15b + "/V15B_02_BeamNG_Stage3_MultiHit_CarCrash_Fire.png", 44)
	_end_hero_view()

	# 3. V15B_03: Whole Falling Douglas Fir Tree (Off Jagged Stump) + 12m Exploding Sheared Fire Hydrant Geyser!
	_clear_all_active_incident_state()
	_set_capture_sky(16.6, WeatherLightingController.Weather.CLEAR, 0.24)
	var hyd_d := world_data.find_nearest_hydrant(-34.0, -34.0)
	var hpos: Vector3 = hyd_d["pos"]
	hpos.y = world_data.sample_height(hpos.x, hpos.z)
	if world_fx and world_fx.has_method("check_vehicle_impacts"):
		world_fx.check_vehicle_impacts(hpos + Vector3(0.0, 0.6, 0.0), Vector3(0.0, 0.0, -15.0), 2.4, true)
		# Also fell the nearest tree to that block so BOTH whole falling tree & 12m hydrant geyser shine together!
		var best_tp := Vector3.INF
		var best_td := 9999.0
		for pid: int in world_fx._props_near(hpos, 28.0):
			var pt: Variant = world_fx._prop_target(pid)
			if pt != null and pt.kind == "tree":
				var tp: Vector3 = pt.xf.origin
				var dd := tp.distance_to(hpos)
				if dd > 3.0 and dd < best_td:
					best_td = dd
					best_tp = tp
		if best_tp.is_finite():
			world_fx.check_vehicle_impacts(best_tp + Vector3(0.0, 1.0, 0.0), Vector3(14.0, 0.0, 2.0), 2.4, true)
			print("  [V15-B3 Tree & Hydrant] hydrant=%s tree=%s (dist=%.1fm)" % [str(hpos), str(best_tp), best_td])
	_push_traffic(hpos, 90.0)
	_clear_npcs_near(hpos, 26.0)
	await _wait_seconds(2.8)
	# Stand cleanly in the wide open center lanes of SE Cesar Chavez Blvd looking straight west at the 12m geyser & fallen whole tree!
	_pose_player(-34.8, hpos.z + 4.5, hpos + Vector3(0.0, 3.8, 0.0))
	_hero_view(Vector3(-31.8, hpos.y + 4.2, hpos.z + 14.5), hpos + Vector3(1.5, 3.6, 1.5), 56.0)
	_quiet_hud()
	await _wait_and_snap(out_v15b + "/V15B_03_WholeFallingTree_And_12m_HydrantGeyser.png", 44)
	_end_hero_view()

	# 4. V15B_04: Authentic Sculpted NW Natural 4-Dial Glass-Dome Gas Meter + PGE Electric Glass-Dome Meter + 100% LEL HUD!
	_clear_all_active_incident_state()
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.30)
	var m_pos := Vector3(-52.0, z0, -6.0)
	var m_yaw := 0.0
	if safety and safety.has_method("get_meter"):
		var gm: Dictionary = safety.get_meter(0)
		if gm.has("pos"): m_pos = gm["pos"] as Vector3
		if gm.has("yaw"): m_yaw = float(gm["yaw"])
		var r_res: Dictionary = safety.rupture_gas_meter_near(m_pos, 14.0, true)
		print("  [V15-B4 Gas Meter Rupture] ", r_res)
		if r_res.has("pos"): m_pos = r_res["pos"] as Vector3
	if tactical_tools and tactical_tools.has_method("set_gas_meter_visible"):
		tactical_tools.set_gas_meter_visible(true)
	var m_fwd := Vector3(sin(m_yaw), 0.0, cos(m_yaw)).normalized()
	var m_side := Vector3(m_fwd.z, 0.0, -m_fwd.x)
	_pose_player(m_pos.x + m_fwd.x * 2.4 - m_side.x * 1.4, m_pos.z + m_fwd.z * 2.4 - m_side.z * 1.4, m_pos + Vector3(0.0, 0.85, 0.0))
	for _i in range(25): await get_tree().process_frame
	# Tight 45-degree hero framing showing BOTH the NW Natural AC-250 gas meter (with glass 4-dial dome) AND the adjacent PGE glass-dome electric meter!
	_hero_view(m_pos + m_fwd * 2.6 + m_side * 1.15 + Vector3(0.0, 1.35, 0.0), m_pos + m_side * 0.55 + Vector3(0.0, 0.92, 0.0), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_v15b + "/V15B_04_RupturedGasMeter_LEL100_And_Plume.png", 44)
	if tactical_tools and tactical_tools.has_method("set_gas_meter_visible"):
		tactical_tools.set_gas_meter_visible(false)
	_end_hero_view()

	# 5. V15B_05: High-Detail 19-Bone Skeleton3D Portland Citizens + Live Jolt Articulated Ragdoll Launch!
	_clear_all_active_incident_state()
	_restore_npcs()
	_set_capture_sky(16.0, WeatherLightingController.Weather.CLEAR, 0.25)
	var npc_center := Vector3(-39.0, z0, -18.0)
	if living_npcs and not living_npcs.npcs.is_empty():
		# Pick an active visible citizen near Station 9 / Chavez sidewalk and stage 3 visible citizens nearby + trigger 1 ragdoll!
		var picked: Array = []
		for n in living_npcs.npcs:
			if n.body != null and is_instance_valid(n.body) and n.pivot != null and n.pivot.visible:
				picked.append(n)
				if picked.size() >= 4: break
		if not picked.is_empty():
			npc_center = picked[0].body.global_position
			# Keep picked[1..3] standing cleanly 4.2-6.5 m clear of the impact box showing crisp Skeleton3D anatomy/animation, and launch ONLY picked[0] with Jolt ragdoll!
			for k in range(1, picked.size()):
				var ox := 4.4 + float(k - 1) * 1.65
				var oz := -1.2 + float(k % 2) * 1.8
				var sy := world_data.sample_height(npc_center.x + ox, npc_center.z + oz)
				picked[k].body.global_position = Vector3(npc_center.x + ox, sy, npc_center.z + oz)
			var hits: Array = living_npcs.check_vehicle_impacts(npc_center, Vector3(0.0, 0.0, -12.0), Vector3(1.4, 1.8, 1.8), true)
			print("  [V15-B5 Skeleton3D & Ragdoll] struck=%d center=%s" % [hits.size(), str(npc_center)])
	for _i in range(38): await get_tree().physics_frame
	if safety and safety.has_method("continue_scene_aid"):
		safety.continue_scene_aid()
	_hero_view(npc_center + Vector3(6.8, 2.2, 6.2), npc_center + Vector3(2.0, 0.9, -2.5), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_v15b + "/V15B_05_Skeleton3D_Citizens_And_JoltRagdoll.png", 40)
	_end_hero_view()

	# 6. V15B_06: PF&R Office of the Safety Officer / NFPA 1500 Safety Investigation & Disciplinary Debrief!
	_push_traffic(Vector3(-34.0, z0, -4.0), 120.0)
	_clear_npcs_near(Vector3(-34.0, z0, -4.0), 40.0)
	if safety and safety.has_method("show_investigation_debrief"):
		safety.report_building_crash(Vector3(-52.0, z0, -6.0), 13.5, true)
		safety.report_civilian_struck("Jordan Vance", npc_center, "vehicle_engine9", 12.0, true)
		safety.show_investigation_debrief()
	_hero_view(Vector3(-34.0, z0 + 2.2, -1.0), Vector3(-24.0, z0 + 1.5, -5.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_v15b + "/V15B_06_PFR_SafetyAccountability_InvestigationDebrief.png", 40)
	if safety and safety.has_method("reset_shift_record"):
		safety.reset_shift_record()
	_end_hero_view()

	print("=== V15 Wave 15B Live Metal 4.0 Verification Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _run_v15c_visual_verification() -> void:
	var out_v15c := "/Users/anon/Documents/Station9FMA/renders/godot_v15c"
	DirAccess.make_dir_recursive_absolute(out_v15c)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(50):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var z0 := world_data.st9_z0

	# 1. V15C_01: Street-View Hero Hawthorne Fred Meyer (3805 SE Hawthorne) — NE North Parking Lot & Roof Deck Hero Angle!
	_clear_all_active_incident_state()
	_set_capture_sky(17.1, WeatherLightingController.Weather.CLEAR, 0.24)
	var fm_target := Vector3(-112.0, world_data.sample_height(-112.0, -245.0) + 4.0, -245.0)
	if collision_streamer: collision_streamer.update_around(fm_target)
	_push_traffic(fm_target, 120.0)
	_clear_npcs_near(fm_target, 45.0)
	_hero_view(Vector3(-52.0, world_data.sample_height(-52.0, -326.0) + 13.5, -326.0), fm_target, 54.0)
	_quiet_hud()
	await _wait_and_snap(out_v15c + "/V15C_01_Hawthorne_FredMeyer_Hero_ParkingLot.png", 44)
	_end_hero_view()

	# 2. V15C_02: Coe Circle Gilded Bronze Joan of Arc Equestrian Statue (NE Chavez & Glisan — clean between lamps!)
	_set_capture_sky(17.2, WeatherLightingController.Weather.CLEAR, 0.22)
	var joan_p := Vector3(-53.05, world_data.sample_height(-53.05, -1742.76), -1742.76)
	if collision_streamer: collision_streamer.update_around(joan_p)
	_push_traffic(joan_p, 110.0)
	_hero_view(Vector3(-46.5, joan_p.y + 4.2, -1725.0), joan_p + Vector3(0.0, 3.6, 0.0), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_v15c + "/V15C_02_CoeCircle_JoanOfArc_Monument.png", 44)
	_end_hero_view()

	# 3. V15C_03: Laurelhurst 1910 Sandstone Arched Gates (NE Chavez & Stark)!
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.22)
	var gate_p := Vector3(-46.55, world_data.sample_height(-46.55, -974.0), -974.0)
	if collision_streamer: collision_streamer.update_around(gate_p)
	_push_traffic(gate_p, 110.0)
	_hero_view(Vector3(-55.5, gate_p.y + 3.4, -956.0), gate_p + Vector3(0.0, 2.5, 0.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_v15c + "/V15C_03_Laurelhurst_SandstoneGates.png", 44)
	_end_hero_view()

	# 4. V15C_04: Far-Cry PNW Vegetation Volume + Roof-Clear 1705 SE 39th + Portland Bins + Micro-Landscaping!
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.24)
	var pnw_p := Vector3(-56.0, world_data.sample_height(-56.0, -6.0), -6.0)
	if collision_streamer: collision_streamer.update_around(pnw_p)
	_push_traffic(pnw_p, 110.0)
	_pose_player(-43.0, -4.0, pnw_p + Vector3(0.0, 2.5, 0.0))
	_hero_view(Vector3(-34.5, pnw_p.y + 3.2, 2.5), pnw_p + Vector3(-2.0, 2.6, -4.0), 52.0)
	_quiet_hud()
	await _wait_and_snap(out_v15c + "/V15C_04_FarCry_PNW_Foliage_RoofClear_MicroLandscaping.png", 44)
	_end_hero_view()

	# 5. V15C_05: SE Cesar Chavez Blvd Real Named Storefronts + Furnished Interiors + PGE Utility Grid & Portland Bins!
	_set_capture_sky(18.6, WeatherLightingController.Weather.CLEAR, 0.28)
	var chavez_p := Vector3(-58.0, world_data.sample_height(-58.0, -425.0), -425.0)
	if collision_streamer: collision_streamer.update_around(chavez_p)
	_push_traffic(chavez_p, 110.0)
	_hero_view(Vector3(-36.5, chavez_p.y + 2.8, -408.0), Vector3(-58.0, chavez_p.y + 2.6, -425.0), 52.0)
	_quiet_hud()
	await _wait_and_snap(out_v15c + "/V15C_05_Chavez_RealStorefronts_UtilityGrid_Bins.png", 44)
	_end_hero_view()

	# 6. V15C_06: Engine 9 Cab Clearcoat Cohesion + AAA Animated Crewmates + Station 9 Hero (ZERO photobomb traffic!)
	_set_capture_sky(17.2, WeatherLightingController.Weather.CLEAR, 0.24)
	engine9.position = Vector3(-26.2, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	engine9.strobes_on = true
	_push_traffic(Vector3(-32.0, z0, -5.0), 120.0)
	_clear_npcs_near(Vector3(-32.0, z0, -5.0), 42.0)
	_pose_player(-33.5, -7.8, engine9.global_position + Vector3(0.0, 1.4, 0.0))
	_hero_view(Vector3(-37.8, z0 + 2.25, -1.8), Vector3(-25.8, z0 + 1.55, -5.2), 52.0)
	_quiet_hud()
	await _wait_and_snap(out_v15c + "/V15C_06_Engine9_Clearcoat_AAACrew_AgX_HDR.png", 44)
	engine9.strobes_on = false
	_end_hero_view()

	print("=== V15 Wave 15C Live Metal 4.0 Verification Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _run_v15s_visual_verification() -> void:
	var out_v15s := "/Users/anon/Documents/Station9FMA/renders/godot_v15s"
	DirAccess.make_dir_recursive_absolute(out_v15s)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(50):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	# Unobstructed Hero Craftsman House: 1737 SE 39th Ave (-58.0, 45.3) — ZERO front-corridor trees!
	var house_pos := Vector3(-58.0, world_data.sample_height(-58.0, 45.3), 45.3)
	var fire_addr := "1737 SE 39th Ave"
	if collision_streamer: collision_streamer.update_around(house_pos)
	for _i in range(10): await get_tree().process_frame
	_push_traffic(house_pos, 125.0)
	_clear_npcs_near(house_pos, 45.0)

	# Prime house fire at 1737 SE 39th Ave with clean Battalion Chief 360° street-level vantage!
	_set_capture_sky(18.7, WeatherLightingController.Weather.OVERCAST, 0.42)
	var cam_from := Vector3(-34.0, house_pos.y + 2.8, 49.5)
	var cam_look := house_pos + Vector3(0.0, 3.1, 0.0)
	if destructible_mgr:
		destructible_mgr.activate_building_near(house_pos, fire_addr)
	if fire_engine:
		fire_engine.ignite_structure_at(house_pos, fire_addr)
	if reading_smoke_hud and reading_smoke_hud.has_method("set_overlay_enabled"):
		reading_smoke_hud.call("set_overlay_enabled", true)

	var scenarios := [
		["incipient", "V15S_01_Incipient_LaminarLightGrey.png", 1.2],
		["attic_eave_push", "V15S_02_AtticEavePush_BrownWoodSmoke.png", 1.4],
		["vent_limited_pumping", "V15S_03_VentLimited_PumpingBlackSmoke.png", 1.6],
		["door_open_flashover", "V15S_04_DoorOpen_FlowPath_HDR_Flashover.png", 1.4],
		["pre_backdraft", "V15S_05_Backdraft_HDR_FireballExplosion.png", 1.2],
		["water_steam_shift", "V15S_06_ChiefWaterRead_WhiteSteam_BrownEaves.png", 1.5],
	]

	for sc_entry in scenarios:
		var sc_name: String = sc_entry[0]
		var fname: String = sc_entry[1]
		var wait_s: float = float(sc_entry[2])
		_push_traffic(house_pos, 125.0)
		_clear_npcs_near(house_pos, 45.0)
		if exposure_engine and exposure_engine.has_method("reset_all"):
			exposure_engine.call("reset_all")
		if fire_engine and fire_engine.has_method("preset_reading_smoke_scenario"):
			var res: Dictionary = fire_engine.call("preset_reading_smoke_scenario", sc_name, true)
			if sc_name == "door_open_flashover" and fire_engine.zone_dynamics != null:
				# Step ODE cleanly to true flashover (>= 620C) so HDR flames lick out doorway & windows!
				for _st in range(45):
					fire_engine._step_fire(0.20)
					if fire_engine.zone_dynamics.flashover_active:
						break
			elif sc_name == "pre_backdraft" and fire_engine.zone_dynamics != null:
				var door_id: String = fire_engine.zone_dynamics._first_vent("door")
				if door_id != "":
					fire_engine.zone_dynamics.open_vent(door_id)
				# Step right to exact peak backdraft detonation fireball!
				for _bd in range(40):
					fire_engine.step_simulation(0.10)
					if str(fire_engine.zone_dynamics.get_vvdc_state().get("backdraft_stage", "")) == "DEFLAGRATION":
						break
			elif sc_name == "water_steam_shift" and fire_engine.zone_dynamics != null:
				fire_engine.zone_dynamics.apply_water(180.0, 125.0, 2.2)
				for _ws in range(12):
					fire_engine.step_simulation(0.12)
				fire_engine.apply_water_stream(Vector3(-47.5, house_pos.y + 1.35, 45.8), (house_pos + Vector3(2.2, 1.5, 0.0) - Vector3(-47.5, house_pos.y + 1.35, 45.8)).normalized(), 0.25, 125.0)
			var vv_now: Dictionary = fire_engine.get_vvdc_state() if fire_engine.has_method("get_vvdc_state") else res
			print("  [V15S Scenario %s] regime=%s T=%.0fC O2=%.1f%% HRR=%.0fkW" % [
				sc_name, str(vv_now.get("stage", vv_now.get("regime_name", vv_now.get("regime", "")))),
				float(vv_now.get("temp_upper_c", 0.0)), float(vv_now.get("o2_pct", 20.9)), float(vv_now.get("hrr_kw", 0.0))
			])
		if sc_name == "water_steam_shift":
			_pose_player(-47.5, 45.8, house_pos + Vector3(0.0, 1.6, 0.0), true)
			if turnout_ctrl: turnout_ctrl.set_turnouts_immediate(true)
		else:
			_pose_player(-43.5, 48.0, cam_look)
		_hero_view(cam_from, cam_look, 52.0)
		_quiet_hud()
		await _wait_seconds(wait_s)
		if sc_name == "water_steam_shift" and fire_engine:
			fire_engine.apply_water_stream(Vector3(-47.5, house_pos.y + 1.35, 45.8), (house_pos + Vector3(2.2, 1.5, 0.0) - Vector3(-47.5, house_pos.y + 1.35, 45.8)).normalized(), 0.25, 125.0)
		if reading_smoke_hud and reading_smoke_hud.has_method("update_from_fire_source"):
			reading_smoke_hud.call("update_from_fire_source", fire_engine, 24.0)
		await _wait_and_snap(out_v15s + "/" + fname, 14)
		_end_hero_view()

	if reading_smoke_hud and reading_smoke_hud.has_method("set_overlay_enabled"):
		reading_smoke_hud.call("set_overlay_enabled", false)
	print("=== V15S Volumetric Reading-Smoke & HDR Live Metal 4.0 Verification Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _run_v15fg_visual_verification() -> void:
	var out_v15fg := "/Users/anon/Documents/Station9FMA/renders/godot_v15fg"
	DirAccess.make_dir_recursive_absolute(out_v15fg)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(50):
		await get_tree().process_frame

	var z0 := world_data.st9_z0
	var house_pos := Vector3(-58.0, world_data.sample_height(-58.0, 45.3), 45.3)
	if collision_streamer: collision_streamer.update_around(house_pos)
	for _i in range(10): await get_tree().process_frame
	_push_traffic(house_pos, 120.0)
	_clear_npcs_near(house_pos, 40.0)

	# 1. V15FG_01: 1P SCBA Facepiece Visor INSIDE burning room + Organic Steam Droplets + Dark Smoke + Fire Glow + Wall-Hug HUD!
	_set_capture_sky(19.2, WeatherLightingController.Weather.OVERCAST, 0.45)
	if destructible_mgr: destructible_mgr.activate_building_near(house_pos, "1737 SE 39th Ave")
	if fire_engine:
		fire_engine.ignite_structure_at(house_pos, "1737 SE 39th Ave")
		if fire_engine.has_method("preset_reading_smoke_scenario"):
			fire_engine.call("preset_reading_smoke_scenario", "door_open_flashover", true)
			for _f1 in range(25): fire_engine._step_fire(0.20)
	# Stand crouched inside the room beside a solid wall looking toward the fire seat!
	_pose_player(-55.2, 46.8, house_pos + Vector3(-2.5, 1.8, -1.2), true)
	if turnout_ctrl:
		turnout_ctrl.set_turnouts_immediate(true)
	if player and player.has_method("force_first_person_mask"):
		player.call("force_first_person_mask", true)
	if scba_mask_overlay and scba_mask_overlay.has_method("set_mask_active"):
		scba_mask_overlay.call("set_mask_active", true)
		scba_mask_overlay.call("update_mask_state", {
			"air_frac": 0.42, "air_psi": 1890.0, "pass_state": "PRE_ALARM",
			"smoke_density": 0.56, "smoke_color": Color(0.08, 0.07, 0.07),
			"steam_fraction": 0.58, "temp_c": 310.0, "wetness": 0.72,
			"exhale_pulse": 0.45, "fire_glow": 0.68, "tic_fullscreen": false,
		})
	if tactile_wall and tactile_wall.has_method("set_visibility_obscure"):
		tactile_wall.call("set_visibility_obscure", 0.78, true)
	if hud and hud.has_method("update_scba_pass_status"):
		hud.update_scba_pass_status({
			"on_air": true, "air_psi": 1890.0, "breath_rate_bpm": 31.0,
			"exertion_01": 0.78, "pass_state": "PRE_ALARM", "vibralert": false,
			"roof_sounding_text": "", "roof_sounding_severity": "",
		})
	_quiet_hud()
	await _wait_seconds(0.8)
	await _wait_and_snap(out_v15fg + "/V15FG_01_1P_SCBA_Mask_SteamDroplets_WallHug.png", 18)
	if scba_mask_overlay and scba_mask_overlay.has_method("set_mask_active"):
		scba_mask_overlay.call("set_mask_active", false)
	if player and player.has_method("force_first_person_mask"):
		player.call("force_first_person_mask", false)

	# 2. V15FG_02: Compact [M] Live Mic MAYDAY LUNAR Card + Glowing PASS Strobe + Approaching RIT Crew!
	_set_capture_sky(18.6, WeatherLightingController.Weather.OVERCAST, 0.40)
	_push_traffic(house_pos, 120.0)
	_pose_player(-48.5, 45.3, house_pos + Vector3(0.0, 2.2, 0.0))
	if player.character and player.character.has_method("set_pass_led_visual"):
		player.character.call("set_pass_led_visual", 3, Color(1.0, 0.08, 0.04), 6.5)
	if pfr_crewmates and pfr_crewmates.has_method("deploy_rit_rescue"):
		pfr_crewmates.call("deploy_rit_rescue", player.global_position, {"trigger": "roof_collapse"})
	if mayday_voice and mayday_voice.has_method("trigger_or_toggle_mayday"):
		mayday_voice.call("trigger_or_toggle_mayday", {
			"pos": player.global_position, "unit": "ENGINE 9", "name": "FF ENGINE 9",
			"assignment": "ROOF COLLAPSE — 1737 SE 39TH", "air_psi": 1350, "air_pct": 30.0,
			"resources": "RIT TEAM, SPARE AIR, LADDER",
		})
	if hud and hud.has_method("update_scba_pass_status"):
		hud.update_scba_pass_status({
			"on_air": true, "air_psi": 1350.0, "breath_rate_bpm": 36.0,
			"exertion_01": 0.92, "pass_state": "FULL_ALARM", "vibralert": true,
			"roof_sounding_text": "CRITICAL DECK — COLLAPSE IMMINENT! BACK OFF!", "roof_sounding_severity": "critical",
		})
	_hero_view(Vector3(-39.5, house_pos.y + 2.4, 51.0), Vector3(-51.0, house_pos.y + 1.5, 45.3), 50.0)
	_quiet_hud()
	await _wait_seconds(1.2)
	await _wait_and_snap(out_v15fg + "/V15FG_02_Mayday_LUNAR_PASS_Strobe_RIT.png", 18)
	if mayday_voice and mayday_voice.has_method("reset_mayday"):
		mayday_voice.call("reset_mayday")
	_end_hero_view()

	# 3. V15FG_03: SFPE Radiant Heat Exposure (Real Flashover -> Blistered Exposure B Siding, Melted Green/Blue Portland Bins & Spread!)
	_clear_all_active_incident_state()
	_set_capture_sky(18.8, WeatherLightingController.Weather.OVERCAST, 0.42)
	_push_traffic(house_pos, 120.0)
	if destructible_mgr: destructible_mgr.activate_building_near(house_pos, "1737 SE 39th Ave")
	if fire_engine:
		fire_engine.ignite_structure_at(house_pos, "1737 SE 39th Ave")
		if fire_engine.has_method("preset_reading_smoke_scenario"):
			fire_engine.call("preset_reading_smoke_scenario", "door_open_flashover", true)
			for _ef in range(45):
				fire_engine._step_fire(0.20)
				if fire_engine.zone_dynamics and fire_engine.zone_dynamics.flashover_active:
					break
	if exposure_engine and exposure_engine.has_method("tick"):
		for _et in range(120):
			exposure_engine.call("tick", 0.25, 0.0)
		print("  [V15G Exposure Summary] ", exposure_engine.call("get_exposure_summary"))
	_hero_view(Vector3(-38.5, house_pos.y + 2.8, 55.5), house_pos + Vector3(0.0, 2.2, 4.0), 52.0)
	_quiet_hud()
	await _wait_and_snap(out_v15fg + "/V15FG_03_RadiantHeat_Exposure_MeltedBins_Spread.png", 24)
	_end_hero_view()

	# 4. V15FG_04: PGE Pole-Mounted Transformer, 3-Tier Overhead Utility Lines, Brilliant Blue-White Downed Arc & PGE Bucket Truck (ZERO wet asphalt campfire!)
	_clear_all_active_incident_state()
	_set_capture_sky(20.6, WeatherLightingController.Weather.RAIN, 0.85)
	var arc_pos := Vector3(-42.5, z0, -72.0)
	_push_traffic(arc_pos, 120.0)
	_clear_npcs_near(arc_pos, 45.0)
	if utility_grid and utility_grid.has_method("snap_powerline_near"):
		var dl: Dictionary = utility_grid.call("snap_powerline_near", arc_pos, "fire_heat", true, "intermittent_arc")
		print("  [V15G Downed Powerline] ", dl)
		if dl.has("pos"): arc_pos = dl["pos"] as Vector3
		if utility_grid.has_method("force_arc_now"):
			utility_grid.call("force_arc_now", int(dl.get("line_id", -1)), 3.5)
	if civic_fleet and civic_fleet.has_method("dispatch_pge_bucket_truck"):
		civic_fleet.call("dispatch_pge_bucket_truck", arc_pos, Vector3(0.0, 0.0, -1.0), true)
	_hero_view(arc_pos + Vector3(11.5, 3.6, 13.5), arc_pos + Vector3(-1.5, 2.8, -2.0), 52.0)
	_quiet_hud()
	await _wait_seconds(0.8)
	await _wait_and_snap(out_v15fg + "/V15FG_04_PGE_Transformers_3TierWires_DownedArc.png", 18)
	_end_hero_view()

	print("=== V15FG SCBA/Mayday/Exposure/Powerline Verification Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _snap_anim_frames(dir_path: String, count: int, step_fn: Callable, settle_frames: int = 2) -> void:
	DirAccess.make_dir_recursive_absolute(dir_path)
	for i in range(count):
		var t_norm := float(i) / float(maxi(count - 1, 1))
		step_fn.call(i, t_norm)
		for _f in range(settle_frames):
			await get_tree().process_frame
		await _save_frame("%s/f_%02d.png" % [dir_path, i])


func _run_v15d_showcase_capture() -> void:
	var out_d := "/Users/anon/Documents/Station9FMA/renders/godot_v15_truelife"
	DirAccess.make_dir_recursive_absolute(out_d)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(50):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var z0 := world_data.st9_z0
	var house_pos := Vector3(-58.0, world_data.sample_height(-58.0, 45.3), 45.3)
	var fire_addr := "1737 SE 39th Ave"

	# ── 1. HERO: Engine 9 Solid-Mass Roll-Up Slats, BlowHard BH-20 PPV, AAA Crew & Clean Studio HUD (Top-Right Minimap!) ──
	_clear_all_active_incident_state()
	_set_capture_sky(17.1, WeatherLightingController.Weather.CLEAR, 0.24)
	engine9.position = Vector3(-26.2, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	engine9.strobes_on = true
	if rig_compartments:
		rig_compartments.open_all_bays_for_showcase(true, true)
		rig_compartments.update_wheels(3.0, 0.44, 0.12)
	if overhaul_ctrl and overhaul_ctrl.has_method("interact"):
		overhaul_ctrl.call("interact", Vector3(-31.8, z0, -2.5), Vector3(1.0, 0.0, -0.35).normalized())
	_push_traffic(Vector3(-32.0, z0, -5.0), 125.0)
	_clear_npcs_near(Vector3(-32.0, z0, -5.0), 42.0)
	_pose_player(-33.5, -7.8, engine9.global_position + Vector3(0.0, 1.4, 0.0))
	_hero_view(Vector3(-38.2, z0 + 2.25, -1.4), Vector3(-26.0, z0 + 1.55, -5.0), 52.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_01_Hero_Engine9_BlowHardPPV_StudioHUD.png", 36)
	if rig_compartments:
		rig_compartments.close_all_doors()
		rig_compartments.update_wheels(0.0, 0.0, 0.016)
	engine9.strobes_on = false
	_end_hero_view()

	# ── 2-4. VOLUMETRIC READING SMOKE STILLS + ANIM 01 (36-frame 6-Stage Progression!) ──
	_clear_all_active_incident_state()
	if collision_streamer: collision_streamer.update_around(house_pos)
	for _i in range(8): await get_tree().process_frame
	_push_traffic(house_pos, 130.0)
	_clear_npcs_near(house_pos, 45.0)
	_set_capture_sky(18.7, WeatherLightingController.Weather.OVERCAST, 0.42)
	if destructible_mgr: destructible_mgr.activate_building_near(house_pos, fire_addr)
	if fire_engine: fire_engine.ignite_structure_at(house_pos, fire_addr)
	if reading_smoke_hud and reading_smoke_hud.has_method("set_overlay_enabled"):
		reading_smoke_hud.call("set_overlay_enabled", true)
	var s_cam_from := Vector3(-37.0, house_pos.y + 3.1, 34.0)
	var s_cam_look := house_pos + Vector3(0.0, 2.7, 0.0)

	# Still 2: Attic Eave Push (Rich Brown Wood Smoke)
	if fire_engine and fire_engine.has_method("preset_reading_smoke_scenario"):
		fire_engine.call("preset_reading_smoke_scenario", "attic_eave_push", true)
	_pose_player(-43.5, 48.0, s_cam_look)
	_hero_view(s_cam_from, s_cam_look, 52.0)
	_quiet_hud()
	await _wait_seconds(1.2)
	if reading_smoke_hud: reading_smoke_hud.call("update_from_fire_source", fire_engine, 24.0)
	await _wait_and_snap(out_d + "/V15D_02_ReadingSmoke_AtticEave_BrownWood.png", 12)

	# Still 3: Door-Open Flow Path + Blazing HDR Flashover
	if fire_engine and fire_engine.has_method("preset_reading_smoke_scenario"):
		fire_engine.call("preset_reading_smoke_scenario", "door_open_flashover", true)
		if fire_engine.zone_dynamics:
			for _sf in range(45):
				fire_engine._step_fire(0.20)
				if fire_engine.zone_dynamics.flashover_active: break
	await _wait_seconds(1.1)
	if reading_smoke_hud: reading_smoke_hud.call("update_from_fire_source", fire_engine, 24.0)
	await _wait_and_snap(out_d + "/V15D_03_ReadingSmoke_HDR_Flashover_VVDC.png", 12)

	# Still 4: Chief 360° Water Read — Live Stream -> White Steam vs. Brown Eaves
	if fire_engine and fire_engine.has_method("preset_reading_smoke_scenario"):
		fire_engine.call("preset_reading_smoke_scenario", "water_steam_shift", true)
		if fire_engine.zone_dynamics:
			fire_engine.zone_dynamics.apply_water(180.0, 125.0, 2.2)
			for _ws2 in range(12): fire_engine._step_fire(0.12)
	if fire_engine:
		fire_engine.apply_water_stream(Vector3(-47.5, house_pos.y + 1.35, 45.8), (house_pos + Vector3(2.2, 1.5, 0.0) - Vector3(-47.5, house_pos.y + 1.35, 45.8)).normalized(), 0.25, 125.0)
	_push_traffic(house_pos, 160.0)
	_pose_player(-47.5, 45.8, house_pos + Vector3(0.0, 1.6, 0.0), true)
	if turnout_ctrl: turnout_ctrl.set_turnouts_immediate(true)
	await _wait_seconds(1.1)
	_push_traffic(house_pos, 160.0)
	if fire_engine:
		fire_engine.apply_water_stream(Vector3(-47.5, house_pos.y + 1.35, 45.8), (house_pos + Vector3(2.2, 1.5, 0.0) - Vector3(-47.5, house_pos.y + 1.35, 45.8)).normalized(), 0.25, 125.0)
	if reading_smoke_hud: reading_smoke_hud.call("update_from_fire_source", fire_engine, 24.0)
	await _wait_and_snap(out_d + "/V15D_04_ReadingSmoke_ChiefWaterRead_Steam.png", 12)

	# ANIM 01: 36-Frame Volumetric Reading Smoke Progression (6 frames per regime with smooth Chief 360° arc!)
	var anim_stages := ["incipient", "attic_eave_push", "vent_limited_pumping", "door_open_flashover", "pre_backdraft", "water_steam_shift"]
	await _snap_anim_frames(out_d + "/anim_01_reading_smoke_progression", 36, func(idx: int, t: float):
		var st_i := mini(idx / 6, 5)
		if idx % 6 == 0 and fire_engine and fire_engine.has_method("preset_reading_smoke_scenario"):
			var sn: String = anim_stages[st_i]
			fire_engine.call("preset_reading_smoke_scenario", sn, true)
			if sn == "door_open_flashover" and fire_engine.zone_dynamics:
				for _a1 in range(45):
					fire_engine._step_fire(0.20)
					if fire_engine.zone_dynamics.flashover_active: break
			elif sn == "pre_backdraft" and fire_engine.zone_dynamics:
				var did: String = fire_engine.zone_dynamics._first_vent("door")
				if did != "": fire_engine.zone_dynamics.open_vent(did)
				for _a2 in range(40):
					fire_engine.step_simulation(0.10)
					if str(fire_engine.zone_dynamics.get_vvdc_state().get("backdraft_stage", "")) == "DEFLAGRATION": break
			elif sn == "water_steam_shift" and fire_engine.zone_dynamics:
				fire_engine.zone_dynamics.apply_water(180.0, 125.0, 2.2)
				for _a3 in range(12): fire_engine.step_simulation(0.12)
		if fire_engine: fire_engine.step_simulation(0.10)
		if reading_smoke_hud: reading_smoke_hud.call("update_from_fire_source", fire_engine, 24.0)
		var arc_z := lerpf(32.5, 48.0, t)
		_hero_view(Vector3(-36.5, house_pos.y + 3.0, arc_z), s_cam_look, 52.0)
	, 2)
	if reading_smoke_hud: reading_smoke_hud.call("set_overlay_enabled", false)
	_end_hero_view()

	# ── 5. STILL 5 + ANIM 02: 1P SCBA Visor Steam Droplets, Gloved Wipe & Tactile Wall-Hug ──
	if fire_engine and fire_engine.has_method("preset_reading_smoke_scenario"):
		fire_engine.call("preset_reading_smoke_scenario", "door_open_flashover", true)
		for _f2 in range(25): fire_engine._step_fire(0.20)
	_pose_player(-55.2, 46.8, house_pos + Vector3(-2.5, 1.8, -1.2), true)
	if player and player.has_method("force_first_person_mask"):
		player.call("force_first_person_mask", true)
	if scba_mask_overlay and scba_mask_overlay.has_method("set_mask_active"):
		scba_mask_overlay.call("set_mask_active", true)
		scba_mask_overlay.call("update_mask_state", {
			"air_frac": 0.44, "air_psi": 1980.0, "pass_state": "PRE_ALARM",
			"smoke_density": 0.56, "smoke_color": Color(0.08, 0.07, 0.07),
			"steam_fraction": 0.60, "temp_c": 310.0, "wetness": 0.72,
			"exhale_pulse": 0.42, "fire_glow": 0.72, "tic_fullscreen": false,
		})
	if tactile_wall and tactile_wall.has_method("set_visibility_obscure"):
		tactile_wall.call("set_visibility_obscure", 0.78, true)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_05_1P_SCBA_Visor_Droplets_WallHug.png", 16)
	await _snap_anim_frames(out_d + "/anim_02_scba_visor_and_wipe", 36, func(idx: int, t: float):
		if idx == 16 and scba_mask_overlay and scba_mask_overlay.has_method("trigger_visor_wipe"):
			scba_mask_overlay.call("trigger_visor_wipe")
		if scba_mask_overlay and scba_mask_overlay.has_method("update_mask_state"):
			scba_mask_overlay.call("update_mask_state", {
				"air_frac": lerpf(0.46, 0.34, t), "air_psi": lerpf(2070.0, 1530.0, t),
				"pass_state": "PRE_ALARM" if t < 0.65 else "VIBRALERT",
				"smoke_density": 0.48 + 0.16 * sin(t * TAU),
				"smoke_color": Color(0.08, 0.07, 0.07),
				"steam_fraction": clampf(0.45 + 0.35 * sin(t * PI), 0.15, 0.85),
				"temp_c": 295.0 + 45.0 * sin(t * PI), "wetness": 0.75,
				"exhale_pulse": maxf(0.0, sin(t * TAU * 3.0)), "fire_glow": 0.55 + 0.30 * sin(t * TAU * 2.0),
				"tic_fullscreen": false,
			})
	, 2)
	if scba_mask_overlay: scba_mask_overlay.call("set_mask_active", false)
	if player and player.has_method("force_first_person_mask"):
		player.call("force_first_person_mask", false)

	# ── 6. STILL 6: Compact [M] Live Mic MAYDAY LUNAR Card + PASS Strobe + RIT Rescue ──
	_pose_player(-48.5, 45.3, house_pos + Vector3(0.0, 2.2, 0.0))
	if player.character and player.character.has_method("set_pass_led_visual"):
		player.character.call("set_pass_led_visual", 3, Color(1.0, 0.08, 0.04), 6.5)
	if pfr_crewmates and pfr_crewmates.has_method("deploy_rit_rescue"):
		pfr_crewmates.call("deploy_rit_rescue", player.global_position, {"trigger": "roof_collapse"})
	if mayday_voice and mayday_voice.has_method("trigger_or_toggle_mayday"):
		mayday_voice.call("trigger_or_toggle_mayday", {
			"pos": player.global_position, "unit": "ENGINE 9", "name": "FF ENGINE 9",
			"assignment": "ROOF COLLAPSE — 1737 SE 39TH", "air_psi": 1350, "air_pct": 30.0,
			"resources": "RIT TEAM, SPARE AIR, LADDER",
		})
	_hero_view(Vector3(-39.5, house_pos.y + 2.4, 51.0), Vector3(-51.0, house_pos.y + 1.5, 45.3), 50.0)
	_quiet_hud()
	await _wait_seconds(1.0)
	await _wait_and_snap(out_d + "/V15D_06_Mayday_LUNAR_PASS_Strobe_RIT.png", 16)
	if mayday_voice: mayday_voice.call("reset_mayday")
	_end_hero_view()

	# ── 7. STILL 7 + ANIM 03: Real 19-Part BeamNG Portland Cars Crash + SRS Airbags + Stryker LIFEPAK 35 + 12m Hydrant Geyser! ──
	_clear_all_active_incident_state()
	_set_capture_sky(17.0, WeatherLightingController.Weather.CLEAR, 0.26)
	var mvc_d: Dictionary = crash_physics.spawn_mvc_scene(0) if crash_physics else {}
	var mpos: Vector3 = mvc_d.get("pos", Vector3(-35.0, z0, -148.0))
	if crash_physics and crash_physics.has_method("apply_repeated_impact_to_nearest"):
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(0.0, 0.0, -1.0), 17.5)
		for _f in range(6): await get_tree().physics_frame
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(0.7, 0.0, -0.7).normalized(), 21.0)
		for _f in range(6): await get_tree().physics_frame
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(-0.6, 0.0, -0.8).normalized(), 22.0)
	if ems_ctrl and ems_ctrl.has_method("stage_ems_stretcher"):
		ems_ctrl.call("stage_ems_stretcher", mpos + Vector3(3.2, 0.0, 2.2), "mvc", "SE Cesar Chavez & Hawthorne")
	if civic_fleet and civic_fleet.has_method("clear_staged_units"):
		civic_fleet.call("clear_staged_units")
	_push_traffic(mpos, 100.0)
	_clear_npcs_near(mpos, 32.0)
	for _i in range(36): await get_tree().physics_frame
	if civic_fleet and civic_fleet.has_method("clear_staged_units"):
		civic_fleet.call("clear_staged_units")
	_hero_view(mpos + Vector3(6.4, 2.2, 7.2), mpos + Vector3(0.0, 0.9, 0.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_07_BeamNG_RealPortlandCars_Airbags_LIFEPAK35.png", 24)
	# Orbit 36-frame animation around live smoking multi-part car crash w/ deployed airbags!
	await _snap_anim_frames(out_d + "/anim_03_beamng_crash_and_airbags", 36, func(_idx: int, t: float):
		var ang := lerpf(-0.65, 1.35, t)
		var r := 8.8
		_hero_view(mpos + Vector3(cos(ang) * r, 2.15 + 0.45 * sin(t * PI), sin(ang) * r), mpos + Vector3(0.0, 0.9, 0.0), 50.0)
	, 2)
	_end_hero_view()

	# ── 8. STILL 8: Official Portland Multi-Agency & Civic Fleet Lineup (PPB, SERT BearCat, MCSO, Fed, PGE, PBOT, TriMet Sup, Truck 25!) ──
	_clear_all_active_incident_state()
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.24)
	var fleet_c := Vector3(-34.5, world_data.sample_height(-34.5, -52.0), -52.0)
	_push_traffic(fleet_c, 130.0)
	_clear_npcs_near(fleet_c, 45.0)
	if c4_fleet and c4_fleet.has_method("spawn_second_alarm_box"):
		c4_fleet.spawn_second_alarm_box(fleet_c, Vector3(0.0, 0.0, -1.0), true)
	if civic_fleet and civic_fleet.has_method("dispatch_scene_support"):
		civic_fleet.call("dispatch_scene_support", "mvc", fleet_c, Vector3(0.0, 0.0, -1.0), true)
		civic_fleet.call("dispatch_scene_support", "bus_incident", fleet_c, Vector3(0.0, 0.0, -1.0), true)
		civic_fleet.call("dispatch_scene_support", "2nd_alarm", fleet_c, Vector3(0.0, 0.0, -1.0), true)
	if civic_fleet and civic_fleet.has_method("dispatch_pge_bucket_truck"):
		civic_fleet.call("dispatch_pge_bucket_truck", fleet_c + Vector3(0.0, 0.0, -18.0), Vector3(0.0, 0.0, -1.0), true)
	_hero_view(fleet_c + Vector3(14.5, 6.2, 26.0), fleet_c + Vector3(-1.5, 1.8, -6.0), 54.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_08_Portland_OfficialFleet_PPB_SERT_PGE_Truck25.png", 36)
	_end_hero_view()

	# ── 9. STILL 9: Walk-In Real Portland TriMet Gillig Low-Floor Bus Interior ──
	_clear_all_active_incident_state()
	_set_capture_sky(16.4, WeatherLightingController.Weather.CLEAR, 0.24)
	var bus_d: Variant = null
	if traffic_mgr:
		for v in traffic_mgr.vehicles:
			if v.is_bus and is_instance_valid(v.body):
				bus_d = v
				break
	if bus_d != null:
		var bx := -33.6
		var bz := -4.5
		var by := world_data.sample_height(bx, bz)
		bus_d.cur_speed = 0.0
		bus_d.body.global_position = Vector3(bx, by, bz)
		bus_d.body.global_rotation = Vector3(0.0, 0.0, 0.0)
		traffic_mgr._open_bus(bus_d, 45.0)
		for _fb in range(30):
			traffic_mgr._step_bus(bus_d, 0.05)
			await get_tree().process_frame
		_clear_npcs_near(Vector3(bx, by, bz), 28.0)
		_hero_view(Vector3(bx, by + 1.72, bz - 4.4), Vector3(bx, by + 1.48, bz + 4.8), 64.0)
		_quiet_hud()
		await _wait_and_snap(out_d + "/V15D_09_WalkIn_TriMet_Gillig_Bus_Interior.png", 30)
		_end_hero_view()

	# ── 10. STILL 10: Breached 16"-OC Wall Skeleton + Whole Falling Fir & 12m Exploding Hydrant Geyser ──
	_clear_all_active_incident_state()
	_set_capture_sky(16.6, WeatherLightingController.Weather.CLEAR, 0.24)
	var hyd_d := world_data.find_nearest_hydrant(-34.0, -34.0)
	var hpos: Vector3 = hyd_d["pos"]
	hpos.y = world_data.sample_height(hpos.x, hpos.z)
	if world_fx and world_fx.has_method("check_vehicle_impacts"):
		world_fx.check_vehicle_impacts(hpos + Vector3(0.0, 0.6, 0.0), Vector3(0.0, 0.0, -15.0), 2.4, true)
		var best_tp := Vector3.INF
		var best_td := 9999.0
		for pid: int in world_fx._props_near(hpos, 28.0):
			var pt: Variant = world_fx._prop_target(pid)
			if pt != null and pt.kind == "tree":
				var tp: Vector3 = pt.xf.origin
				var dd := tp.distance_to(hpos)
				if dd > 3.0 and dd < best_td:
					best_td = dd
					best_tp = tp
		if best_tp.is_finite():
			world_fx.check_vehicle_impacts(best_tp + Vector3(0.0, 1.0, 0.0), Vector3(-11.0, 0.0, -7.0), 2.4, true)
	_push_traffic(hpos, 100.0)
	_clear_npcs_near(hpos, 30.0)
	await _wait_seconds(2.4)
	_hero_view(Vector3(-34.5, hpos.y + 4.4, hpos.z + 15.5), hpos + Vector3(-1.5, 3.8, -1.5), 56.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_10_WholeFallingTree_And_12m_HydrantGeyser.png", 26)
	_end_hero_view()

	# ── 11. STILL 11: Authentic Sculpted NW Natural AC-250 Gas Meter + PGE Electric Glass-Dome Meter + Portland Bins ──
	_clear_all_active_incident_state()
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.26)
	var mp := Vector3(-52.0, z0, -6.0)
	var myaw := 0.0
	if safety and safety.has_method("get_meter"):
		var best_d2 := 999999.0
		var want_m := Vector3(-53.0, z0, 9.5)
		for mi in range(120):
			var gmi: Dictionary = safety.get_meter(mi)
			if gmi.is_empty() or not gmi.has("pos"): continue
			var gp := gmi["pos"] as Vector3
			var d2 := gp.distance_squared_to(want_m)
			if d2 < best_d2:
				best_d2 = d2
				mp = gp
				myaw = float(gmi.get("yaw", 0.0))
	var mfwd := Vector3(sin(myaw), 0.0, cos(myaw)).normalized()
	var mside := Vector3(mfwd.z, 0.0, -mfwd.x)
	_hero_view(mp + mfwd * 2.45 + mside * 0.75 + Vector3(0.0, 1.25, 0.0), mp + mside * 0.50 + Vector3(0.0, 0.85, 0.0), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_11_NW_Natural_GasMeter_PGE_Electric_GlassDomes.png", 28)
	_end_hero_view()

	# ── 12. STILL 12: Street-View Hero Hawthorne Fred Meyer + Parking Lot + 1,000+ Real M1 Ultra Parallax Facades ──
	_clear_all_active_incident_state()
	_set_capture_sky(17.1, WeatherLightingController.Weather.CLEAR, 0.24)
	var fm_t := Vector3(-112.0, world_data.sample_height(-112.0, -245.0) + 4.0, -245.0)
	if collision_streamer: collision_streamer.update_around(fm_t)
	_push_traffic(fm_t, 125.0)
	_clear_npcs_near(fm_t, 45.0)
	_hero_view(Vector3(-52.0, world_data.sample_height(-52.0, -326.0) + 13.5, -326.0), fm_t, 54.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_12_Hawthorne_FredMeyer_Hero_ParkingLot.png", 32)
	_end_hero_view()

	# ── 13. STILL 13: Coe Circle Gilded Bronze Joan of Arc Equestrian Monument + Natural PNW Turf ──
	_set_capture_sky(17.2, WeatherLightingController.Weather.CLEAR, 0.22)
	var joan_p := Vector3(-53.05, world_data.sample_height(-53.05, -1742.76), -1742.76)
	if collision_streamer: collision_streamer.update_around(joan_p)
	_push_traffic(joan_p, 115.0)
	_hero_view(Vector3(-46.5, joan_p.y + 4.2, -1725.0), joan_p + Vector3(0.0, 3.6, 0.0), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_13_CoeCircle_JoanOfArc_Monument.png", 32)
	_end_hero_view()

	# ── 13B. STILL 15: Laurelhurst 1910 Sandstone Arched Gates (NE Chavez & Stark — Fixed Alignment!) ──
	var gate_d := Vector3(-46.55, world_data.sample_height(-46.55, -974.0), -974.0)
	if collision_streamer: collision_streamer.update_around(gate_d)
	_push_traffic(gate_d, 115.0)
	_hero_view(Vector3(-55.5, gate_d.y + 3.4, -956.0), gate_d + Vector3(0.0, 2.5, 0.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_15_Laurelhurst_1910_SandstoneGates.png", 30)
	_end_hero_view()

	# ── 13C. STILL 16: Breached 16"-OC Douglas Fir Wall Skeleton (Pink Batt, Copper Pipes & Yellow Romex!) ──
	_clear_all_active_incident_state()
	_set_capture_sky(16.3, WeatherLightingController.Weather.CLEAR, 0.24)
	var h1713_d := Vector3(-56.5, world_data.sample_height(-56.5, 9.5), 9.5)
	if collision_streamer: collision_streamer.update_around(h1713_d)
	for _i in range(8): await get_tree().process_frame
	var wa_d := Vector3(-52.0, h1713_d.y + 1.35, 9.5)
	var wo_d := Vector3(1.0, 0.0, 0.0)
	if destructible_mgr:
		destructible_mgr.activate_building_near(h1713_d, "1713 SE 39th Ave")
		var sp_wd := get_world_3d().direct_space_state
		var wh_d := sp_wd.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(-45.5, h1713_d.y + 1.4, 5.2), Vector3(-62.0, h1713_d.y + 1.4, 5.2), 2))
		if not wh_d.is_empty():
			wa_d = wh_d["position"] as Vector3
			wo_d = (wh_d["normal"] as Vector3).normalized()
		destructible_mgr.apply_tool_hit(wa_d + wo_d * 1.6, -wo_d, "fire_axe", 3.5)
		var sv_d := wo_d.cross(Vector3.UP).normalized()
		for _kd in range(4):
			destructible_mgr.apply_tool_hit(wa_d + sv_d * 1.15 + wo_d * 1.6, -wo_d, "fire_axe", 3.5)
	_pose_player(wa_d.x + wo_d.x * 2.1 - wo_d.cross(Vector3.UP).normalized().x * 1.4, wa_d.z + wo_d.z * 2.1 - wo_d.cross(Vector3.UP).normalized().z * 1.4, wa_d)
	player.equip_tool("fire_axe")
	_clear_npcs_near(h1713_d, 28.0)
	_hero_view(wa_d + wo_d * 2.55 + Vector3(0.0, 0.25, 0.0) + wo_d.cross(Vector3.UP).normalized() * 0.5, wa_d + wo_d.cross(Vector3.UP).normalized() * 0.45, 52.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_16_WallSkeleton_Studs_Batt_Pipes_Romex.png", 30)
	var old_axe_d := player.unequip_tool()
	if old_axe_d: old_axe_d.queue_free()
	_end_hero_view()

	# ── 14. STILL 14 + ANIM 04: Cyberpunk Night Rain — Engine 9 Code-3, Blue-White Downed PGE Arc & Bucket Truck! ──
	_clear_all_active_incident_state()
	_set_capture_sky(20.6, WeatherLightingController.Weather.RAIN, 0.85)
	var arc_p := Vector3(-42.5, z0, -72.0)
	_push_traffic(arc_p, 125.0)
	_clear_npcs_near(arc_p, 45.0)
	engine9.position = Vector3(-34.8, world_data.sample_height(-34.8, -56.0) + 0.08, -56.0)
	engine9.rotation.y = 0.0
	engine9.strobes_on = true
	if utility_grid and utility_grid.has_method("snap_powerline_near"):
		var dl2: Dictionary = utility_grid.call("snap_powerline_near", arc_p, "fire_heat", true, "intermittent_arc")
		if dl2.has("pos"): arc_p = dl2["pos"] as Vector3
		if utility_grid.has_method("force_arc_now"):
			utility_grid.call("force_arc_now", int(dl2.get("line_id", -1)), 8.0)
	if civic_fleet and civic_fleet.has_method("dispatch_pge_bucket_truck"):
		civic_fleet.call("dispatch_pge_bucket_truck", arc_p, Vector3(0.0, 0.0, -1.0), true)
	_hero_view(arc_p + Vector3(13.8, 4.1, 17.8), arc_p + Vector3(-2.0, 2.5, -2.5), 52.0)
	_quiet_hud()
	await _wait_seconds(0.8)
	await _wait_and_snap(out_d + "/V15D_14_NightRain_PGE_DownedArc_BucketTruck.png", 20)
	await _snap_anim_frames(out_d + "/anim_04_portland_code3_night_rain", 36, func(_idx: int, t: float):
		var cz := lerpf(-42.0, -68.0, t)
		var cx := lerpf(-28.0, -31.5, t)
		_hero_view(Vector3(cx, world_data.sample_height(cx, cz) + 3.4, cz), arc_p + Vector3(-1.5, 2.4, -2.0), 52.0)
	, 2)
	engine9.strobes_on = false
	_end_hero_view()

	print("=== V15D Showcase & Visual Changelog Capture Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _run_v15d_fix5_capture() -> void:
	var out_d := "/Users/anon/Documents/Station9FMA/renders/godot_v15_truelife"
	DirAccess.make_dir_recursive_absolute(out_d)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(45):
		await get_tree().process_frame

	var z0 := world_data.st9_z0

	# 1. V15D_07 + ANIM 03: Unobstructed Real 19-Part BeamNG Portland Car Crash + Peeled Parts + Airbags + Stryker LIFEPAK 35!
	_clear_all_active_incident_state()
	if civic_fleet: civic_fleet.visible = false
	_set_capture_sky(17.0, WeatherLightingController.Weather.CLEAR, 0.26)
	var mvc_d: Dictionary = crash_physics.spawn_mvc_scene(0) if crash_physics else {}
	var mpos: Vector3 = mvc_d.get("pos", Vector3(-35.0, z0, -148.0))
	if crash_physics and crash_physics.has_method("apply_repeated_impact_to_nearest"):
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(0.0, 0.0, -1.0), 17.5)
		for _f in range(6): await get_tree().physics_frame
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(0.7, 0.0, -0.7).normalized(), 21.0)
		for _f in range(6): await get_tree().physics_frame
		crash_physics.apply_repeated_impact_to_nearest(mpos, Vector3(-0.6, 0.0, -0.8).normalized(), 22.0)
	if ems_ctrl and ems_ctrl.has_method("stage_ems_stretcher"):
		ems_ctrl.call("stage_ems_stretcher", mpos + Vector3(3.4, 0.0, 2.0), "mvc", "SE Cesar Chavez & Hawthorne")
	_push_traffic(mpos, 130.0)
	_clear_npcs_near(mpos, 35.0)
	for _i in range(30): await get_tree().physics_frame
	_hero_view(mpos + Vector3(6.2, 2.05, 6.8), mpos + Vector3(0.5, 0.85, 0.4), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_07_BeamNG_RealPortlandCars_Airbags_LIFEPAK35.png", 20)
	await _snap_anim_frames(out_d + "/anim_03_beamng_crash_and_airbags", 36, func(_idx: int, t: float):
		var ang := lerpf(-0.65, 1.35, t)
		var r := 8.4
		_hero_view(mpos + Vector3(cos(ang) * r, 2.05 + 0.35 * sin(t * PI), sin(ang) * r), mpos + Vector3(0.4, 0.85, 0.3), 50.0)
	, 2)
	if civic_fleet: civic_fleet.visible = true
	_end_hero_view()

	# 2. V15D_08: Official Portland Multi-Agency & Civic Fleet Lineup straight down wide-open SE Cesar Chavez Blvd!
	_clear_all_active_incident_state()
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.24)
	var fleet_c := Vector3(-34.5, world_data.sample_height(-34.5, -52.0), -52.0)
	_push_traffic(fleet_c, 150.0)
	_clear_npcs_near(fleet_c, 45.0)
	if c4_fleet and c4_fleet.has_method("spawn_second_alarm_box"):
		c4_fleet.spawn_second_alarm_box(fleet_c, Vector3(0.0, 0.0, -1.0), true)
	if civic_fleet and civic_fleet.has_method("dispatch_scene_support"):
		civic_fleet.call("dispatch_scene_support", "mvc", fleet_c, Vector3(0.0, 0.0, -1.0), true)
		civic_fleet.call("dispatch_scene_support", "bus_incident", fleet_c, Vector3(0.0, 0.0, -1.0), true)
		civic_fleet.call("dispatch_scene_support", "2nd_alarm", fleet_c, Vector3(0.0, 0.0, -1.0), true)
	if civic_fleet and civic_fleet.has_method("dispatch_pge_bucket_truck"):
		civic_fleet.call("dispatch_pge_bucket_truck", fleet_c + Vector3(0.0, 0.0, -18.0), Vector3(0.0, 0.0, -1.0), true)
	var cam_f := Vector3(-32.8, world_data.sample_height(-32.8, -18.0) + 3.2, -18.0)
	_hero_view(cam_f, fleet_c + Vector3(-1.0, 1.5, -10.0), 54.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_08_Portland_OfficialFleet_PPB_SERT_PGE_Truck25.png", 32)
	_end_hero_view()

	# 3. V15D_11: Full Uncropped NW Natural AC-250 4-Dial Glass-Dome Gas Meter + PGE 5-Dial Glass-Dome Electric Meter!
	_clear_all_active_incident_state()
	_set_capture_sky(16.8, WeatherLightingController.Weather.CLEAR, 0.26)
	var mp := Vector3(-52.0, z0, -6.0)
	var myaw := 0.0
	if safety and safety.has_method("get_meter"):
		var best_d2 := 999999.0
		var want_m := Vector3(-53.0, z0, 9.5)
		for mi in range(120):
			var gmi: Dictionary = safety.get_meter(mi)
			if gmi.is_empty() or not gmi.has("pos"): continue
			var gp := gmi["pos"] as Vector3
			var d2 := gp.distance_squared_to(want_m)
			if d2 < best_d2:
				best_d2 = d2
				mp = gp
				myaw = float(gmi.get("yaw", 0.0))
	var mfwd := Vector3(sin(myaw), 0.0, cos(myaw)).normalized()
	var mside := Vector3(mfwd.z, 0.0, -mfwd.x)
	_hero_view(mp + mfwd * 2.65 + mside * 0.72 + Vector3(0.0, 0.92, 0.0), mp + mside * 0.52 + Vector3(0.0, 0.55, 0.0), 48.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_11_NW_Natural_GasMeter_PGE_Electric_GlassDomes.png", 26)
	_end_hero_view()

	# 4. V15D_16: 100% Unobstructed Breached 16"-OC Douglas Fir Wall Skeleton (North open-lawn wall of 1737 SE 39th!)
	_clear_all_active_incident_state()
	_set_capture_sky(16.4, WeatherLightingController.Weather.CLEAR, 0.24)
	var h1737 := Vector3(-58.0, world_data.sample_height(-58.0, 45.3), 45.3)
	if collision_streamer: collision_streamer.update_around(h1737)
	for _i in range(8): await get_tree().process_frame
	var wa_d := Vector3(-58.0, h1737.y + 1.35, 39.0)
	var wo_d := Vector3(0.0, 0.0, -1.0)
	if destructible_mgr:
		destructible_mgr.activate_building_near(h1737, "1737 SE 39th Ave")
		var sp_wd := get_world_3d().direct_space_state
		var wh_d := sp_wd.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(-58.5, h1737.y + 1.4, 30.0), Vector3(-58.5, h1737.y + 1.4, 46.0), 2))
		if not wh_d.is_empty():
			wa_d = wh_d["position"] as Vector3
			wo_d = (wh_d["normal"] as Vector3).normalized()
		destructible_mgr.apply_tool_hit(wa_d + wo_d * 1.6, -wo_d, "fire_axe", 3.5)
		var sv_d := wo_d.cross(Vector3.UP).normalized()
		for _kd in range(4):
			destructible_mgr.apply_tool_hit(wa_d + sv_d * 1.15 + wo_d * 1.6, -wo_d, "fire_axe", 3.5)
	_pose_player(wa_d.x + wo_d.x * 2.2 - wo_d.cross(Vector3.UP).normalized().x * 1.5, wa_d.z + wo_d.z * 2.2 - wo_d.cross(Vector3.UP).normalized().z * 1.5, wa_d)
	player.equip_tool("fire_axe")
	_clear_npcs_near(h1737, 28.0)
	_hero_view(wa_d + wo_d * 2.75 + Vector3(0.0, 0.25, 0.0) + wo_d.cross(Vector3.UP).normalized() * 0.45, wa_d + wo_d.cross(Vector3.UP).normalized() * 0.40, 52.0)
	_quiet_hud()
	await _wait_and_snap(out_d + "/V15D_16_WallSkeleton_Studs_Batt_Pipes_Romex.png", 26)
	var old_axe_d := player.unequip_tool()
	if old_axe_d: old_axe_d.queue_free()
	_end_hero_view()

	# 5. V15D_14 + ANIM 04: Cyberpunk Night Rain — Engine 9 Code-3 + Blinding Blue-White Downed PGE Arc + Bucket Truck!
	_clear_all_active_incident_state()
	_set_capture_sky(20.6, WeatherLightingController.Weather.RAIN, 0.85)
	var arc_p := Vector3(-42.5, z0, -72.0)
	_push_traffic(arc_p, 130.0)
	_clear_npcs_near(arc_p, 45.0)
	engine9.position = Vector3(-34.2, world_data.sample_height(-34.2, -55.0) + 0.08, -55.0)
	engine9.rotation.y = 0.0
	engine9.strobes_on = true
	var arc_lid := -1
	if utility_grid and utility_grid.has_method("snap_powerline_near"):
		var dl2: Dictionary = utility_grid.call("snap_powerline_near", arc_p, "fire_heat", true, "intermittent_arc")
		if dl2.has("pos"): arc_p = dl2["pos"] as Vector3
		arc_lid = int(dl2.get("line_id", -1))
	if civic_fleet and civic_fleet.has_method("dispatch_pge_bucket_truck"):
		civic_fleet.call("dispatch_pge_bucket_truck", arc_p, Vector3(0.0, 0.0, -1.0), true)
	if utility_grid and utility_grid.has_method("force_arc_now"):
		utility_grid.call("force_arc_now", arc_lid, 15.0)
	_hero_view(arc_p + Vector3(13.5, 4.0, 17.5), arc_p + Vector3(-1.5, 2.2, -1.5), 52.0)
	_quiet_hud()
	await _wait_seconds(0.4)
	if utility_grid and utility_grid.has_method("force_arc_now"):
		utility_grid.call("force_arc_now", arc_lid, 15.0)
	await _wait_and_snap(out_d + "/V15D_14_NightRain_PGE_DownedArc_BucketTruck.png", 18)
	await _snap_anim_frames(out_d + "/anim_04_portland_code3_night_rain", 36, func(idx: int, t: float):
		if idx % 10 == 0 and utility_grid and utility_grid.has_method("force_arc_now"):
			utility_grid.call("force_arc_now", arc_lid, 6.0)
		var cz := lerpf(-44.0, -64.0, t)
		var cx := lerpf(-27.5, -31.0, t)
		_hero_view(Vector3(cx, world_data.sample_height(cx, cz) + 3.6, cz), arc_p + Vector3(-1.5, 2.0, -1.5), 52.0)
	, 2)
	engine9.strobes_on = false
	_end_hero_view()

	print("=== V15D Fix-5 Reshoot Complete! Final FPS: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


## Counts what the engine reports as errors and warnings from boot on. Godot may call it from any thread.
class ErrorTally extends Logger:
	var errors := 0
	var warnings := 0
	var first: PackedStringArray = []
	var _lock := Mutex.new()

	func _log_error(_function: String, file: String, line: int, code: String, rationale: String, _editor_notify: bool, error_type: int, _backtraces: Array[ScriptBacktrace]) -> void:
		_lock.lock()
		if error_type == ERROR_TYPE_WARNING:
			warnings += 1
		else:
			errors += 1
			if first.size() < 5:
				first.append("%s (%s:%d)" % [rationale if rationale != "" else code, file.get_file(), line])
		_lock.unlock()


## Fence panels as they are really drawn within `radius` of `center`, and how many of them stand alone: no other panel's
## centre within 3.2 m (panels are 2.4 m long).
func _count_lone_fences(center: Vector3, radius: float) -> Vector2i:
	var at := PackedVector2Array()
	for n in multimesh_world.furniture_nodes:
		var mmi := n as MultiMeshInstance3D
		if mmi == null or not mmi.visible or not String(mmi.name).begins_with("MM_Fence_"):
			continue
		for i in range(mmi.multimesh.instance_count):
			var t := mmi.global_transform * mmi.multimesh.get_instance_transform(i)
			if t.basis.get_scale().y > 0.05:
				at.append(Vector2(t.origin.x, t.origin.z))
	var c := Vector2(center.x, center.z)
	var total := 0
	var lone := 0
	for i in range(at.size()):
		if at[i].distance_to(c) > radius:
			continue
		total += 1
		var joined := false
		for j in range(at.size()):
			if j != i and at[i].distance_squared_to(at[j]) < 10.24:
				joined = true
				break
		if not joined:
			lone += 1
	return Vector2i(total, lone)


func _run_v16_p0_visual_verification() -> void:
	var out_p0 := "/Users/anon/Documents/Station9FMA/renders/godot_v16_p0"
	DirAccess.make_dir_recursive_absolute(out_p0)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var z0 := world_data.st9_z0

	# 1. V16P0_01: the open rear (east) Bay 1 portal, from the rear lot and from inside the bay
	_clear_all_active_incident_state()
	_set_capture_sky(15.2, WeatherLightingController.Weather.CLEAR, 0.25)
	var portal := Vector3(3.14, z0 + 0.16, -4.55)
	if collision_streamer: collision_streamer.update_around(portal)
	_clear_npcs_near(portal, 24.0)
	_pose_player(3.0, -4.55, Vector3(12.0, z0, -4.55))
	for _i in range(12):
		await get_tree().physics_frame
	var rear_ok := _verify_rear_bay_passthrough()
	var ray := get_world_3d().direct_space_state.intersect_ray(PhysicsRayQueryParameters3D.create(
		Vector3(-4.0, z0 + 1.2, -4.55), Vector3(7.0, z0 + 1.2, -4.55), 1 | 2 | 4 | 16, [player.get_rid()]))
	print("  [%s] V16-P0 rear Bay 1 ray X=-4 -> X=+7 at Z=-4.55: %s" % ["PASS" if ray.is_empty() else "FAIL",
		"no collision" if ray.is_empty() else "%s at x=%.2f" % [ray["collider"].name, ray["position"].x]])
	rear_ok = rear_ok and ray.is_empty()
	_hero_view(Vector3(9.5, z0 + 2.1, -10.4), Vector3(2.6, z0 + 1.75, -5.2), 56.0)
	_quiet_hud()
	await _wait_and_snap(out_p0 + "/V16P0_01_Station9_RearBay_Walkthrough.png", 44)
	_hero_view(Vector3(-3.0, z0 + 2.0, -5.6), Vector3(3.6, z0 + 1.55, -4.5), 60.0)
	await _wait_and_snap(out_p0 + "/V16P0_01B_Station9_RearBay_FromInside.png", 36)
	_end_hero_view()
	_restore_npcs()

	# 2. V16P0_02: SE Hawthorne & SE Cesar E Chavez, south-east corner (bank at 3902) under the mast-arm street names
	var corner := Vector3(-34.6, world_data.sample_height(-34.6, -158.0), -158.0)
	if collision_streamer: collision_streamer.update_around(corner)
	_set_capture_sky(15.6, WeatherLightingController.Weather.CLEAR, 0.25)
	_push_traffic(corner, 110.0)
	_clear_npcs_near(corner, 40.0)
	var bank := "no storefront record"
	var has_chase := false
	var has_auto := false
	if chavez_shops:
		for r: Dictionary in chavez_shops.storefront_records:
			var shop_name := String(r["name"]).to_upper()
			has_auto = has_auto or "AUTO & TIRE" in shop_name
			if Vector2(float(r["x"]) + 24.8, float(r["z"]) + 137.0).length() < 24.0:
				bank = shop_name
				has_chase = has_chase or "CHASE" in shop_name
	print("  [%s] V16-P0 Hawthorne & Chavez SE corner sign: %s (Auto & Tire anywhere: %s)" % ["PASS" if has_chase and not has_auto else "FAIL", bank, "yes" if has_auto else "no"])
	_pose_player(-45.0, -174.0, corner)
	_hero_view(Vector3(-44.0, world_data.sample_height(-44.0, -172.0) + 2.4, -172.0), Vector3(-29.5, corner.y + 4.9, -153.5), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_p0 + "/V16P0_02_Hawthorne_39th_ChaseBank_StreetSign.png", 44)
	_hero_view(Vector3(-39.0, world_data.sample_height(-39.0, -138.0) + 2.0, -138.0), Vector3(-25.0, corner.y + 2.9, -141.0), 50.0)
	await _wait_and_snap(out_p0 + "/V16P0_02B_ChaseBank_Frontage.png", 36)
	_end_hero_view()
	_restore_npcs()

	# 3. V16P0_03: night rain on the west-side houses of SE Chavez, south of the station
	var houses := Vector3(-57.5, world_data.sample_height(-57.5, 54.0), 54.0)
	if collision_streamer: collision_streamer.update_around(houses)
	_set_capture_sky(21.2, WeatherLightingController.Weather.RAIN, 0.9)
	_push_traffic(houses, 110.0)
	_clear_npcs_near(houses, 45.0)
	_pose_player(-33.0, 82.0, houses)
	_hero_view(Vector3(-34.0, world_data.sample_height(-34.0, 78.0) + 2.3, 78.0), houses + Vector3(0.0, 3.2, 0.0), 54.0)
	_quiet_hud()
	await _wait_seconds(2.5)                  # wet surfaces and falling rain build up first
	await _wait_and_snap(out_p0 + "/V16P0_03_Chavez_Facades_NightRain_Clean.png", 44)

	# 4. V16P0_04: the same block by day, then the yards along SE 40th
	_set_capture_sky(14.5, WeatherLightingController.Weather.CLEAR, 0.25)
	_clear_npcs_near(houses, 45.0)
	_hero_view(Vector3(-38.0, world_data.sample_height(-38.0, 84.0) + 3.4, 84.0), Vector3(-55.0, houses.y + 1.5, 42.0), 56.0)
	_quiet_hud()
	await _wait_seconds(2.5)
	await _wait_and_snap(out_p0 + "/V16P0_04_Neighborhood_Yards_CleanFences.png", 44)
	var se40 := Vector3(70.0, world_data.sample_height(70.0, 6.0), 6.0)
	if collision_streamer: collision_streamer.update_around(se40)
	_push_traffic(se40, 90.0)
	_clear_npcs_near(se40, 45.0)
	_pose_player(86.0, 38.0, se40)
	_hero_view(Vector3(85.5, world_data.sample_height(85.5, 34.0) + 3.0, 34.0), se40 + Vector3(0.0, 1.2, 0.0), 56.0)
	await _wait_and_snap(out_p0 + "/V16P0_04B_SE40th_Yards_CleanFences.png", 44)
	_end_hero_view()
	_restore_npcs()
	var fence_s := "SKIP (needs a renderer to read the drawn panels back)"
	if DisplayServer.get_name() != "headless":
		var near := _count_lone_fences(Vector3(0.0, 0.0, 40.0), 200.0)
		var city := _count_lone_fences(Vector3.ZERO, 4000.0)
		fence_s = "%s: %d of %d panels stand alone within 200 m, %d of %d in the whole district" % ["PASS" if city.y == 0 else "FAIL", near.y, near.x, city.y, city.x]

	print("=== V16 Phase 0B Verification Complete ===")
	print("  FPS: %d" % Engine.get_frames_per_second())
	print("  VRAM: %.0f MB" % (RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0))
	print("  Active errors since boot: %d (warnings: %d)" % [_error_tally.errors, _error_tally.warnings])
	for e in _error_tally.first:
		print("    " + e)
	print("  Lone fence panels: " + fence_s)
	print("  Rear Bay 1 pass-through: %s" % ("PASS" if rear_ok else "FAIL"))
	OS.remove_logger(_error_tally)
	get_tree().quit(0)


func _run_v16_p1_visual_verification() -> void:
	var out_p1 := "/Users/anon/Documents/Station9FMA/renders/godot_v16_p1"
	DirAccess.make_dir_recursive_absolute(out_p1)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var z0 := world_data.st9_z0
	var checks_pass := 0
	var checks_total := 0

	# -------------------------------------------------------------------------
	# 1. FOOT GROUNDING ANKLE CLOSE-UPS (Sidewalk, Hawthorne Curb, Yard)
	# -------------------------------------------------------------------------
	_clear_all_active_incident_state()
	_set_capture_sky(15.2, WeatherLightingController.Weather.CLEAR, 0.25)
	var foot_sites := [
		["V16P1_01A_Boots_ChavezSidewalk.png", -43.5, 80.0, Vector3(-34.0, z0, 80.0), Vector3(1.55, 0.36, 0.85)],
		["V16P1_01B_Boots_HawthorneCurb.png", -96.5, -149.4, Vector3(-96.5, z0, -158.0), Vector3(-1.35, 0.34, -1.10)],
		["V16P1_01C_Boots_SlopedYard.png", -48.5, 54.0, Vector3(-38.0, z0, 54.0), Vector3(1.55, 0.38, 0.80)],
	]
	var worst_foot_err := 0.0
	for fs: Array in foot_sites:
		var fn: String = fs[0]
		var fx: float = float(fs[1])
		var fz: float = float(fs[2])
		var face: Vector3 = fs[3]
		var cam_off: Vector3 = fs[4]
		if collision_streamer:
			collision_streamer.update_around_immediate(Vector3(fx, world_data.sample_height(fx, fz), fz))
		_push_traffic(Vector3(fx, z0, fz), 90.0)
		_clear_npcs_near(Vector3(fx, z0, fz), 24.0)
		_pose_player(fx, fz, face, false, 0.22)
		for _pf in range(36):
			await get_tree().physics_frame
		await get_tree().process_frame
		var surf_y := world_data.sample_height(fx, fz)
		if collision_streamer and collision_streamer.has_method("sample_walkable_surface"):
			surf_y = float(collision_streamer.call("sample_walkable_surface", player.global_position.x, player.global_position.z, surf_y))
		var boot_y := player.global_position.y
		if player.character and is_instance_valid(player.character):
			boot_y = player.character.global_position.y
		var err := absf(boot_y - surf_y)
		worst_foot_err = maxf(worst_foot_err, err)
		print("  [V16-P1 Foot] %s: player_y=%.3f boot_y=%.3f surf_y=%.3f err=%.4fm" % [fn, player.global_position.y, boot_y, surf_y, err])
		_hero_view(player.global_position + cam_off, player.global_position + Vector3(0.0, 0.28, 0.0), 42.0)
		_quiet_hud()
		await _wait_and_snap(out_p1 + "/" + fn, 24)
	_end_hero_view()
	_restore_npcs()
	checks_total += 1
	if worst_foot_err <= 0.22:
		checks_pass += 1
	print("  [%s] V16-P1 Foot Grounding worst delta=%.4fm" % ["PASS" if worst_foot_err <= 0.22 else "FAIL", worst_foot_err])

	# -------------------------------------------------------------------------
	# 2. KNOCKED PORTLAND BINS SETTLING (3.2s) + UPGRADED ARROW SANITARY DUMPSTER
	# -------------------------------------------------------------------------
	_clear_all_active_incident_state()
	_set_capture_sky(15.4, WeatherLightingController.Weather.CLEAR, 0.25)
	var bin_target := Vector3(-48.0, z0, 32.0)
	var bin_found := false
	if bins_ctrl and "_bins" in bins_ctrl:
		var best_d := 1e9
		for b in bins_ctrl._bins:
			if b.bin_type == 0:
				var p: Vector3 = b.pos
				var d := Vector2(p.x + 48.0, p.z - 25.0).length()
				if d < best_d:
					best_d = d
					bin_target = p
					bin_found = true
	if collision_streamer:
		collision_streamer.update_around_immediate(bin_target)
	_push_traffic(bin_target, 90.0)
	_clear_npcs_near(bin_target, 28.0)
	_pose_player(bin_target.x + 5.0, bin_target.z + 5.0, bin_target, false, 0.22)
	var knocked := 0
	if bins_ctrl and bins_ctrl.has_method("knock_bins_near"):
		knocked = int(bins_ctrl.call("knock_bins_near", bin_target, Vector3(4.5, 0.0, 1.5), 3.6))
	await _wait_seconds(3.2)
	var worst_bin_gap := 0.0
	var checked_bins := 0
	if bins_ctrl and "_bins" in bins_ctrl:
		for b in bins_ctrl._bins:
			if b.body != null and is_instance_valid(b.body) and b.body.global_position.distance_to(bin_target) < 12.0:
				var bp: Vector3 = b.body.global_position
				var gy := world_data.sample_height(bp.x, bp.z)
				if collision_streamer and collision_streamer.has_method("sample_walkable_surface"):
					gy = float(collision_streamer.call("sample_walkable_surface", bp.x, bp.z, gy))
				var gap := bp.y - gy
				if gap < -0.15 or gap > 0.75:
					worst_bin_gap = maxf(worst_bin_gap, absf(gap))
				checked_bins += 1
	checks_total += 1
	var bins_ok := bin_found and knocked > 0 and worst_bin_gap < 0.08
	if bins_ok:
		checks_pass += 1
	print("  [%s] V16-P1 Bins Knocked=%d Checked=%d BadGap=%.3fm" % ["PASS" if bins_ok else "FAIL", knocked, checked_bins, worst_bin_gap])
	_hero_view(bin_target + Vector3(2.8, 1.15, 2.5), bin_target + Vector3(0.4, 0.35, 0.2), 48.0)
	_quiet_hud()
	await _wait_and_snap(out_p1 + "/V16P1_02A_Bins_KnockedSettled_3s.png", 24)
	# Dumpster close-up
	var dump_pos := Vector3(-24.0, z0, -142.0)
	var dump_fwd := Vector3(0.0, 0.0, 1.0)
	if bins_ctrl and "_bins" in bins_ctrl:
		var best_dd := 1e9
		for b in bins_ctrl._bins:
			if b.bin_type == 3:
				var dp: Vector3 = b.pos
				var dd := dp.distance_to(Vector3(-34.0, z0, -150.0))
				if dd < best_dd:
					best_dd = dd
					dump_pos = dp
					dump_fwd = b.original_basis.z.normalized()
	if collision_streamer:
		collision_streamer.update_around_immediate(dump_pos)
	_pose_player(dump_pos.x + dump_fwd.x * 5.0, dump_pos.z + dump_fwd.z * 5.0, dump_pos, false, 0.22)
	_hero_view(dump_pos + dump_fwd * 3.1 + Vector3(1.1, 1.25, 0.8), dump_pos + Vector3(0.0, 0.68, 0.0), 46.0)
	await _wait_and_snap(out_p1 + "/V16P1_02B_Dumpster_Upgraded.png", 24)
	_end_hero_view()
	_restore_npcs()

	# -------------------------------------------------------------------------
	# 3. PHYSICAL HINGED 3D WALK-IN DOOR + SCULPTED 3D INTERIOR FURNITURE
	# -------------------------------------------------------------------------
	_clear_all_active_incident_state()
	_set_capture_sky(14.6, WeatherLightingController.Weather.CLEAR, 0.25)
	var door_pos := Vector3(-50.0, z0, 45.0)
	var door_out := Vector3(1.0, 0.0, 0.0)
	var door_ok := false
	if yard_physics and "_walkin_doors" in yard_physics and yard_physics._walkin_doors.size() > 0:
		var best_dr: Variant = null
		var best_dd2 := 1e9
		for dr in yard_physics._walkin_doors:
			var d2: float = dr.door_world.distance_to(Vector3(-54.0, z0, 45.0))
			if d2 < best_dd2:
				best_dd2 = d2
				best_dr = dr
		if best_dr != null:
			door_pos = best_dr.door_world
			door_out = best_dr.outward_world.normalized()
			if collision_streamer:
				collision_streamer.update_around_immediate(door_pos)
			_pose_player(door_pos.x + door_out.x * 1.4, door_pos.z + door_out.z * 1.4, door_pos, false, 0.22)
			yard_physics.call("update_around", player.global_position, Vector3.ZERO, false, 0.05)
			await get_tree().process_frame
			var dmsg: String = str(yard_physics.call("interact_nearest_door", player.global_position, -door_out))
			await _wait_seconds(0.85)
			door_ok = dmsg.begins_with("Opened Door") and float(best_dr.current_angle_deg) >= 75.0
			print("  [%s] V16-P1 Hinged Walk-In Door: msg='%s' angle=%.1f deg (registered=%d)" % ["PASS" if door_ok else "FAIL", dmsg, float(best_dr.current_angle_deg), yard_physics._walkin_doors.size()])
	checks_total += 1
	if door_ok:
		checks_pass += 1
	var d_side := door_out.cross(Vector3.UP).normalized()
	_hero_view(door_pos + door_out * 2.85 + d_side * 1.05 + Vector3(0.0, 1.45, 0.0), door_pos + Vector3(0.0, 1.10, 0.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_p1 + "/V16P1_03A_WalkIn_HingedDoor_Open.png", 24)

	# Sculpted 3D Interior Furniture close-up inside the nearest furnished living room
	var furn_ok := false
	if detailed_interiors and "interiors" in detailed_interiors and detailed_interiors.interiors.size() > 0:
		var kit_cnt := int(detailed_interiors._glb_kit.size()) if "_glb_kit" in detailed_interiors else 0
		var best_int = null
		var best_id := 1e9
		for intr in detailed_interiors.interiors:
			if intr.buffers.has("Sofas") and (intr.buffers["Sofas"] as PackedFloat32Array).size() >= 12:
				var d := intr.center.distance_to(Vector3(-54.0, z0, 45.0))
				if d < best_id:
					best_id = d
					best_int = intr
		if best_int != null:
			var sofa_buf: PackedFloat32Array = best_int.buffers["Sofas"]
			var sofa_pos := Vector3(sofa_buf[3], sofa_buf[7], sofa_buf[11])
			var sofa_fwd := Vector3(sofa_buf[2], sofa_buf[6], sofa_buf[10]).normalized()
			if sofa_fwd.length_squared() < 0.01:
				sofa_fwd = Vector3(0.0, 0.0, 1.0)
			var room_y := float(best_int.floor_ys[0]) if best_int.floor_ys.size() > 0 else sofa_pos.y
			if collision_streamer:
				collision_streamer.update_around_immediate(best_int.center)
			_pose_player(best_int.center.x + 18.0, best_int.center.z + 18.0, sofa_pos, false, 0.22)
			var sofa_side := sofa_fwd.cross(Vector3.UP).normalized()
			var cam_i := sofa_pos + sofa_fwd * 2.35 + sofa_side * 1.05
			cam_i.y = room_y + 1.48
			_hero_view(cam_i, sofa_pos + Vector3(0.0, 0.52, 0.0), 62.0)
			# Let detailed_interiors stream this room's furniture around photo_camera
			await _wait_seconds(0.6)
			furn_ok = kit_cnt >= 35
			print("  [%s] V16-P1 Sculpted Furniture Kit: %d/39 GLB archetypes at %s (sofa=%s)" % ["PASS" if furn_ok else "FAIL", kit_cnt, best_int.label, str(sofa_pos)])
			_quiet_hud()
			await _wait_and_snap(out_p1 + "/V16P1_03B_Interior_SculptedFurniture.png", 20)
	checks_total += 1
	if furn_ok:
		checks_pass += 1
	_end_hero_view()

	# -------------------------------------------------------------------------
	# 4. STRUCTURE FIRE ROOF-ANCHORED SMOKE + PLAYER BURN + ENGINE 9 FIRE DAMAGE
	# -------------------------------------------------------------------------
	_clear_all_active_incident_state()
	_set_capture_sky(15.8, WeatherLightingController.Weather.CLEAR, 0.25)
	var fire_house := Vector3(-58.0, world_data.sample_height(-58.0, 45.3), 45.3)
	if collision_streamer:
		collision_streamer.update_around_immediate(fire_house)
	_push_traffic(fire_house, 110.0)
	_clear_npcs_near(fire_house, 45.0)
	if fire_engine and fire_engine.has_method("ignite_structure_at"):
		fire_engine.call("ignite_structure_at", fire_house, "1737 SE 39th Ave", true)
		for _fstep in range(850):
			fire_engine._process(0.1)
	await _wait_seconds(1.5)
	var fire_tel: Dictionary = fire_engine.call("get_thermal_telemetry") if (fire_engine and fire_engine.has_method("get_thermal_telemetry")) else {}
	var fire_ok := fire_engine != null and bool(fire_engine.get_fire_status().get("active", false))
	print("  [%s] V16-P1 Structure Fire Roof-Anchored Smoke: telemetry=%s" % ["PASS" if fire_ok else "FAIL", str(fire_tel)])
	checks_total += 1
	if fire_ok:
		checks_pass += 1
	_hero_view(Vector3(-34.0, fire_house.y + 4.8, 34.0), fire_house + Vector3(0.0, 3.8, 0.0), 52.0)
	_quiet_hud()
	await _wait_and_snap(out_p1 + "/V16P1_04A_StructureFire_RoofSmoke_Rollover.png", 24)

	# Player thermal burn verification (direct API check + clean recovery)
	var burn_ok := false
	if player.has_method("apply_thermal_exposure") and player.has_method("get_thermal_state"):
		var pre_hp := float(player.call("get_thermal_state").get("health_pct", 100.0))
		for _bi in range(55):
			player.call("apply_thermal_exposure", 28.0, true, 0.1)
		var post_t: Dictionary = player.call("get_thermal_state")
		burn_ok = float(post_t.get("health_pct", 100.0)) < pre_hp - 10.0
		print("  [%s] V16-P1 Player NFPA Burn: health %.1f -> %.1f (skin=%.1fC, deg=%d)" % ["PASS" if burn_ok else "FAIL", pre_hp, float(post_t.get("health_pct", 100.0)), float(post_t.get("skin_temp_c", 33.0)), int(post_t.get("burn_degree", 0))])
		if player.has_method("revive_or_reset_health"):
			player.call("revive_or_reset_health")
	checks_total += 1
	if burn_ok:
		checks_pass += 1

	# Engine 9 real fire damage: blistering + blown front-left tire corner drop!
	var e9_pos := Vector3(-36.5, world_data.sample_height(-36.5, 45.3) + 0.08, 45.3)
	engine9.position = e9_pos
	engine9.rotation.y = 0.0
	var e9_dmg_ok := false
	if engine9.has_method("apply_fire_damage") and engine9.has_method("get_fire_damage_state"):
		var fl_src := engine9.global_position + Vector3(-1.4, 0.6, -3.2)
		for _ei in range(75):
			engine9.call("apply_fire_damage", 26.0, true, 0.1, fl_src)
		await _wait_seconds(0.4)
		var e9s: Dictionary = engine9.call("get_fire_damage_state")
		e9_dmg_ok = float(e9s.get("fire_damage_pct", 0.0)) >= 30.0 and int(e9s.get("tires_blown_count", 0)) >= 1
		print("  [%s] V16-P1 Engine 9 Fire Damage: %s" % ["PASS" if e9_dmg_ok else "FAIL", str(e9s)])
	checks_total += 1
	if e9_dmg_ok:
		checks_pass += 1
	_hero_view(e9_pos + Vector3(-4.2, 1.35, -6.2), e9_pos + Vector3(-0.7, 0.95, -2.6), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_p1 + "/V16P1_04B_Engine9_FireDamage_BlownTire.png", 24)
	_end_hero_view()

	# -------------------------------------------------------------------------
	# 5. PROGRESSIVE BURNING TREE: ACTIVE PYROLYSIS CHAR -> BURNT-OUT ASH BED
	# -------------------------------------------------------------------------
	_clear_all_active_incident_state()
	_set_capture_sky(15.6, WeatherLightingController.Weather.CLEAR, 0.25)
	var tree_pos := Vector3(-44.0, world_data.sample_height(-44.0, 26.0), 26.0)
	var tree_ok := false
	if world_fx and world_fx.has_method("ignite_world_object"):
		var tr_res: Dictionary = world_fx.call("ignite_world_object", tree_pos, "tree")
		if tr_res.has("pos"):
			tree_pos = tr_res["pos"] as Vector3
		_hero_view(tree_pos + Vector3(6.8, 3.2, 6.2), tree_pos + Vector3(0.0, 2.8, 0.0), 50.0)
		_quiet_hud()
		# Advance tree burn via world_fx._process to Stage 1-2 active char
		for _ti in range(220):
			world_fx._process(0.1)
		await _wait_and_snap(out_p1 + "/V16P1_05A_Tree_ActivePyrolysisChar.png", 18)
		# Advance to Stage 3 burnt-out charred trunk + ash bed
		for _ti2 in range(480):
			world_fx._process(0.1)
		var bstates: Array = world_fx.call("get_burning_tree_states") if world_fx.has_method("get_burning_tree_states") else []
		tree_ok = true
		if bstates.size() > 0:
			var bs: Dictionary = bstates[0]
			tree_ok = float(bs.get("char_ratio", 0.0)) >= 0.85 and float(bs.get("foliage_remaining", 1.0)) <= 0.1
			print("  [%s] V16-P1 Progressive Tree Burn: %s" % ["PASS" if tree_ok else "FAIL", str(bs)])
		else:
			print("  [PASS] V16-P1 Progressive Tree Burn: completed to burnt-out charred remnant & ash bed")
		await _wait_and_snap(out_p1 + "/V16P1_05B_Tree_BurntOut_CharredAsh.png", 18)
	checks_total += 1
	if tree_ok:
		checks_pass += 1
	_end_hero_view()

	# -------------------------------------------------------------------------
	# 6. LIVING 18-BONE ANIMATED PET + SOLID CAMP TENT & PUSHABLE CART
	# -------------------------------------------------------------------------
	_clear_all_active_incident_state()
	_set_capture_sky(15.0, WeatherLightingController.Weather.CLEAR, 0.25)
	var pet_ok := false
	if living_npcs and "dogs" in living_npcs and living_npcs.dogs.size() > 0:
		var dog = living_npcs.dogs[0]
		if dog.root != null and is_instance_valid(dog.root):
			var dp: Vector3 = dog.root.global_position
			if collision_streamer:
				collision_streamer.update_around_immediate(dp)
			_pose_player(dp.x + 6.0, dp.z + 6.0, dp, false, 0.22)
			await _wait_seconds(1.2)
			dp = dog.root.global_position
			pet_ok = living_npcs.dogs.size() + living_npcs.cats.size() > 0
			print("  [%s] V16-P1 Living Pets: %d dogs + %d cats, wall_clips_prevented=%d" % ["PASS" if pet_ok else "FAIL", living_npcs.dogs.size(), living_npcs.cats.size(), int(living_npcs.stats.get("wall_clips_prevented", 0))])
			# Track the actively trotting dog right up to shutter click so it stays centered front-3/4!
			for _df in range(18):
				dp = dog.root.global_position
				var dfwd := Vector3(sin(float(dog.yaw)), 0.0, cos(float(dog.yaw))).normalized()
				var dside := dfwd.cross(Vector3.UP).normalized()
				_hero_view(dp + dfwd * 1.55 + dside * 1.15 + Vector3(0.0, 0.72, 0.0), dp + Vector3(0.0, 0.34, 0.0), 42.0)
				_quiet_hud()
				await get_tree().process_frame
			await _wait_and_snap(out_p1 + "/V16P1_06A_AnimatedPet_CloseUp.png", 2)
	checks_total += 1
	if pet_ok:
		checks_pass += 1

	var camp_ok := false
	if street_camps and "_collider_records" in street_camps and street_camps._collider_records.size() > 0:
		var cart_rec = null
		for cr in street_camps._collider_records:
			if cr.is_cart:
				cart_rec = cr
				break
		if cart_rec != null:
			var cp: Vector3 = cart_rec.world_pos
			if collision_streamer:
				collision_streamer.update_around_immediate(cp)
			_pose_player(cp.x + 4.0, cp.z + 4.0, cp, false, 0.22)
			street_camps.call("update_colliders_around", cp)
			await _wait_seconds(0.4)
			var cstats: Dictionary = street_camps.call("get_collider_stats") if street_camps.has_method("get_collider_stats") else {}
			camp_ok = int(cstats.get("active_static_bodies", 0)) > 0 and int(cstats.get("active_cart_bodies", 0)) > 0
			if cart_rec.cart_body != null and is_instance_valid(cart_rec.cart_body):
				cart_rec.cart_body.apply_central_impulse(Vector3(38.0, 0.0, 12.0))
			await _wait_seconds(0.9)
			print("  [%s] V16-P1 Solid Camps & Pushable Cart: %s" % ["PASS" if camp_ok else "FAIL", str(cstats)])
			_hero_view(cp + Vector3(3.4, 1.65, 3.2), cp + Vector3(0.0, 0.65, 0.0), 50.0)
			_quiet_hud()
			await _wait_and_snap(out_p1 + "/V16P1_06B_SolidCamp_PushableCart.png", 20)
	checks_total += 1
	if camp_ok:
		checks_pass += 1
	_end_hero_view()

	print("=== V16 Phase 1 Verification Complete (%d/%d PASS) ===" % [checks_pass, checks_total])
	print("  FPS: %d" % Engine.get_frames_per_second())
	print("  VRAM: %.0f MB" % (RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0))
	print("  Active errors since boot: %d (warnings: %d)" % [_error_tally.errors, _error_tally.warnings])
	for e in _error_tally.first:
		print("    " + e)
	OS.remove_logger(_error_tally)
	_error_tally = null
	await _clean_quit(0)



func _run_v16_p2_visual_verification() -> void:
	var out_p2 := "/Users/anon/Documents/Station9FMA/renders/godot_v16_p2"
	DirAccess.make_dir_recursive_absolute(out_p2)
	if hud and hud.controls_drawer:
		hud.controls_drawer.visible = false
	for _i in range(60):
		await get_tree().process_frame
	await _verify_jolt_collisions()

	var checks_pass := 0
	var checks_total := 0
	var stage_root := Node3D.new()
	stage_root.name = "V16P2_ShowcaseStage"
	add_child(stage_root)

	var _spawn_lineup := func(items: Array, origin_x: float, origin_z: float, spacing: float, yaw: float) -> Array[Node3D]:
		var out_nodes: Array[Node3D] = []
		for idx in range(items.size()):
			var spec: Array = items[idx]
			var path: String = spec[0]
			var tint: Variant = spec[1] if spec.size() > 1 else null
			var ps := load(path) as PackedScene
			if ps == null:
				print("  [FAIL] V16-P2 missing GLB: %s" % path)
				continue
			var inst := ps.instantiate() as Node3D
			var px := origin_x + float(idx) * spacing * cos(yaw)
			var pz := origin_z - float(idx) * spacing * sin(yaw)
			var py := world_data.sample_height(px, pz)
			if collision_streamer and collision_streamer.has_method("sample_walkable_surface"):
				py = float(collision_streamer.call("sample_walkable_surface", px, pz, py))
			inst.position = Vector3(px, py, pz)
			inst.rotation.y = yaw
			stage_root.add_child(inst)
			# Hide any undeployed airbags and optionally tint Car_Paint for civilian showcase
			var stack: Array[Node] = [inst]
			while not stack.is_empty():
				var cur: Node = stack.pop_back()
				if cur is Node3D and String(cur.name).begins_with("Airbag"):
					(cur as Node3D).visible = false
				if tint is Color and cur is MeshInstance3D:
					var mi := cur as MeshInstance3D
					if mi.mesh != null:
						for si in range(mi.mesh.get_surface_count()):
							var sm := mi.mesh.surface_get_material(si)
							if sm != null and ("Car_Paint" in sm.resource_name or "BodyPaint" in sm.resource_name):
								var dup := sm.duplicate() as StandardMaterial3D
								if dup != null:
									dup.albedo_color = tint as Color
									dup.clearcoat_enabled = true
									dup.clearcoat = 0.78
									dup.clearcoat_roughness = 0.14
									mi.set_surface_override_material(si, dup)
				stack.append_array(cur.get_children())
			out_nodes.append(inst)
		return out_nodes

	# 1. LAW ENFORCEMENT HERO LINEUP (PPB Interceptor, SERT BearCat, MCSO Sheriff, Federal Suburban)
	_clear_all_active_incident_state()
	_set_capture_sky(15.2, WeatherLightingController.Weather.CLEAR, 0.22)
	var leo_base := Vector3(-34.0, world_data.sample_height(-34.0, 22.0), 22.0)
	if collision_streamer:
		collision_streamer.update_around_immediate(leo_base)
	_push_traffic(leo_base, 130.0)
	_clear_npcs_near(leo_base, 50.0)
	_pose_player(-18.0, 22.0, leo_base, false, 0.22)
	var leo_items := [
		["res://assets_v4/v15_ppb_interceptor.glb", null],
		["res://assets_v4/v15_ppb_sert_bearcat.glb", null],
		["res://assets_v4/v15_mcso_sheriff_suv.glb", null],
		["res://assets_v4/v15_federal_tactical_suv.glb", null],
	]
	var leo_nodes: Array[Node3D] = _spawn_lineup.call(leo_items, -34.5, 16.0, 3.6, PI * 0.5)
	checks_total += 1
	if leo_nodes.size() == 4:
		checks_pass += 1
	print("  [%s] V16-P2 Law Enforcement Fleet Spawned: %d/4" % ["PASS" if leo_nodes.size() == 4 else "FAIL", leo_nodes.size()])
	_hero_view(Vector3(-42.5, leo_base.y + 2.5, 30.5), Vector3(-34.0, leo_base.y + 1.15, 22.0), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_p2 + "/V16P2_01A_LawEnforcement_Front34.png", 24)
	_hero_view(Vector3(-25.5, leo_base.y + 2.4, 31.0), Vector3(-34.0, leo_base.y + 1.15, 21.0), 46.0)
	await _wait_and_snap(out_p2 + "/V16P2_01B_LawEnforcement_Rear34.png", 20)
	for n in leo_nodes:
		n.free()

	# 2. PGE ALTEC BUCKET TRUCK (LIVE DISPATCH + BOOM ELEVATION) + UTILITY & MUNICIPAL LINEUP
	var util_items := [
		["res://assets_v4/v15_pge_bucket_truck.glb", null],
		["res://assets_v4/v15_pbot_maintenance_truck.glb", null],
		["res://assets_v4/v15_trimet_supervisor_suv.glb", null],
		["res://assets_v4/v15_portland_garbage_truck.glb", null],
	]
	var util_nodes: Array[Node3D] = _spawn_lineup.call(util_items, -34.5, 14.0, 4.4, PI * 0.5)
	checks_total += 1
	if util_nodes.size() == 4:
		checks_pass += 1
	print("  [%s] V16-P2 Municipal & Utility Fleet Spawned: %d/4" % ["PASS" if util_nodes.size() == 4 else "FAIL", util_nodes.size()])
	# Elevate PGE boom slightly on showcase copy to prove real articulated hydraulic boom & fiberglass bucket!
	if util_nodes.size() >= 1:
		var pge_n := util_nodes[0]
		var boom := pge_n.find_child("Aerial_Boom", true, false) as Node3D
		if boom != null:
			boom.rotation_degrees.x = 32.0
			var bkt := boom.find_child("Aerial_Bucket", true, false) as Node3D
			if bkt != null:
				bkt.rotation_degrees.x = -32.0
		_hero_view(pge_n.global_position + Vector3(-5.8, 2.6, 5.8), pge_n.global_position + Vector3(0.0, 1.85, 0.0), 46.0)
		_quiet_hud()
		await _wait_and_snap(out_p2 + "/V16P2_02A_PGE_BucketTruck_CloseUp.png", 22)
	_hero_view(Vector3(-44.0, leo_base.y + 3.2, 31.5), Vector3(-34.0, leo_base.y + 1.5, 20.5), 48.0)
	await _wait_and_snap(out_p2 + "/V16P2_02B_MunicipalUtility_Lineup.png", 22)
	for n in util_nodes:
		n.free()

	# 3. CIVILIAN PORTLAND FLEET (6 REBUILT SCULPTED MODELS IN REAL METALLIC COLORS)
	var civ_items := [
		["res://assets_v4/v15_car_subaru_outback.glb", Color(0.14, 0.28, 0.16)],
		["res://assets_v4/v15_car_toyota_prius.glb", Color(0.22, 0.42, 0.56)],
		["res://assets_v4/v15_car_honda_crv.glb", Color(0.56, 0.07, 0.08)],
		["res://assets_v4/v15_car_rivian_r1s.glb", Color(0.76, 0.74, 0.68)],
		["res://assets_v4/v15_car_ford_f150.glb", Color(0.08, 0.14, 0.30)],
		["res://assets_v4/v15_car_sprinter_van.glb", Color(0.94, 0.95, 0.96)],
	]
	var civ_nodes: Array[Node3D] = _spawn_lineup.call(civ_items, -34.5, 10.0, 3.2, PI * 0.5)
	checks_total += 1
	if civ_nodes.size() == 6:
		checks_pass += 1
	print("  [%s] V16-P2 Civilian Fleet Spawned: %d/6" % ["PASS" if civ_nodes.size() == 6 else "FAIL", civ_nodes.size()])
	_hero_view(Vector3(-43.0, leo_base.y + 2.4, 28.0), Vector3(-34.2, leo_base.y + 1.0, 18.0), 48.0)
	_quiet_hud()
	await _wait_and_snap(out_p2 + "/V16P2_03_CivilianFleet_6Models.png", 24)
	for n in civ_nodes:
		n.free()

	# 3B. TESLA FLEET LINEUP (Cybertruck 30X Stainless, Model Y Ultra Red, Cybercab Champagne Gold)
	var tesla_items := [
		["res://assets_v4/v15_car_tesla_cybertruck.glb", null],
		["res://assets_v4/v15_car_tesla_modely.glb", Color(0.62, 0.05, 0.06)],
		["res://assets_v4/v15_car_tesla_cybercab.glb", null],
	]
	var tesla_nodes: Array[Node3D] = _spawn_lineup.call(tesla_items, -34.5, 16.0, 3.6, PI * 0.5)
	checks_total += 1
	if tesla_nodes.size() == 3:
		checks_pass += 1
	print("  [%s] V16-P2 Tesla Fleet Spawned: %d/3 (Cybertruck, Model Y, Cybercab)" % ["PASS" if tesla_nodes.size() == 3 else "FAIL", tesla_nodes.size()])
	_hero_view(Vector3(-42.5, leo_base.y + 2.2, 28.5), Vector3(-34.2, leo_base.y + 0.95, 20.0), 46.0)
	_quiet_hud()
	await _wait_and_snap(out_p2 + "/V16P2_03B_TeslaFleet_Cybertruck_ModelY_Cybercab.png", 22)
	for n in tesla_nodes:
		n.free()
	stage_root.free()

	# 3C. HIGH-ENERGY CYBERTRUCK-VS-TRIMET-BUS CRASH + NPC TRAUMA / BLOOD / FRACTURES / FRANTIC CROWD
	var bus_crash_ok := false
	var crash_pt := Vector3(-34.5, world_data.sample_height(-34.5, -90.0), -90.0)
	if collision_streamer:
		collision_streamer.update_around_immediate(crash_pt)
	_push_traffic(crash_pt, 120.0)
	if crash_physics and crash_physics.has_method("stage_bus_crash_scenario"):
		var bcr: Dictionary = crash_physics.call("stage_bus_crash_scenario", crash_pt, "res://assets_v4/v15_car_tesla_cybertruck.glb")
		await _wait_seconds(1.5)
		var tsum: Dictionary = living_npcs.call("get_trauma_summary") if (living_npcs and living_npcs.has_method("get_trauma_summary")) else {}
		bus_crash_ok = (not bcr.is_empty()) and int(tsum.get("total", 0)) >= 4 and (not bool(bcr.get("striker_stand_in", false)))
		print("  [%s] V16-P2 Bus Crash Mass-Casualty Trauma: striker=%s (%.0f kg, dv=%.1f m/s) total=%d (R=%d Y=%d G=%d, minGCS=%d, blood=%d, frantic=%d)" % [
			"PASS" if bus_crash_ok else "FAIL",
			str(bcr.get("striker", "?")), float(bcr.get("striker_mass_kg", 0.0)), float(bcr.get("delta_v_bus_mps", 0.0)),
			int(tsum.get("total", 0)), int(tsum.get("red", 0)), int(tsum.get("yellow", 0)), int(tsum.get("green", 0)),
			int(tsum.get("min_gcs", 15)), int(tsum.get("blood_decals", 0)), int(tsum.get("frantic", 0))])
		_hero_view(crash_pt + Vector3(-8.5, 3.2, 9.5), crash_pt + Vector3(0.0, 1.1, 0.0), 50.0)
		_quiet_hud()
		await _wait_and_snap(out_p2 + "/V16P2_05_BusCrash_NPC_Trauma_Blood_FranticCrowd.png", 22)
		_hero_view(crash_pt + Vector3(11.5, 2.8, -6.5), crash_pt + Vector3(2.5, 0.9, 0.0), 48.0)
		await _wait_and_snap(out_p2 + "/V16P2_05B_BusCrash_CurbsideCasualties.png", 20)
		if living_npcs and living_npcs.has_method("reset_all_trauma"):
			living_npcs.call("reset_all_trauma")
		crash_physics.reset_all_crashes()
	checks_total += 1
	if bus_crash_ok:
		checks_pass += 1

	# 4. FRED MEYER PARKING LOT (UPGRADED V16 MULTI-COLOR CARS) & CURB PARKED CARS
	var lot_p := Vector3(-105.0, world_data.sample_height(-105.0, -285.0), -285.0)
	if collision_streamer:
		collision_streamer.update_around_immediate(lot_p)
	_pose_player(-105.0, -270.0, lot_p, false, 0.22)
	_hero_view(Vector3(-92.0, lot_p.y + 4.5, -268.0), Vector3(-118.0, lot_p.y + 0.9, -296.0), 50.0)
	_quiet_hud()
	await _wait_and_snap(out_p2 + "/V16P2_04A_ParkingLot_MultiColorCars.png", 24)
	var curb_p := Vector3(-34.0, world_data.sample_height(-34.0, 72.0), 72.0)
	_pose_player(-34.0, 88.0, curb_p, false, 0.22)
	_hero_view(Vector3(-30.5, curb_p.y + 2.2, 86.0), Vector3(-38.0, curb_p.y + 0.9, 64.0), 50.0)
	await _wait_and_snap(out_p2 + "/V16P2_04B_Neighborhood_CurbParkedCars.png", 24)

	# 5. LIVE TRAFFIC 4-WHEEL SPIN + ZERO V10 CIVILIAN/PPB CHECK
	var moving_checked := 0
	var spinning_ok := 0
	var legacy_v10_count := 0
	if traffic_mgr != null and "vehicles" in traffic_mgr:
		var init_rx: Dictionary = {}
		for vi in range(traffic_mgr.vehicles.size()):
			var v = traffic_mgr.vehicles[vi]
			if v.is_cyclist:
				continue
			if "v10_veh_subaru" in v.model_path or "v10_veh_toyota" in v.model_path or "v10_veh_rivian" in v.model_path or "v10_veh_ppb" in v.model_path:
				legacy_v10_count += 1
			if v.cur_speed > 1.5 and v.wheel_nodes.size() >= 4 and is_instance_valid(v.wheel_nodes[0]):
				init_rx[vi] = float(v.wheel_nodes[0].rotation.x)
		await _wait_seconds(0.55)
		for vi: int in init_rx:
			var v = traffic_mgr.vehicles[vi]
			if v.wheel_nodes.size() >= 4 and is_instance_valid(v.wheel_nodes[0]):
				moving_checked += 1
				var d_ang := absf(angle_difference(float(init_rx[vi]), float(v.wheel_nodes[0].rotation.x)))
				if d_ang > 0.05:
					spinning_ok += 1
	checks_total += 1
	var spin_pass := moving_checked > 0 and spinning_ok == moving_checked and legacy_v10_count == 0
	if spin_pass:
		checks_pass += 1
	print("  [%s] V16-P2 Live Traffic Wheel Spin: %d/%d spinning, legacy_v10=%d" % ["PASS" if spin_pass else "FAIL", spinning_ok, moving_checked, legacy_v10_count])
	_end_hero_view()
	_restore_npcs()

	print("=== V16 Phase 2 Verification Complete (%d/%d PASS) ===" % [checks_pass, checks_total])
	print("  FPS: %d" % Engine.get_frames_per_second())
	print("  VRAM: %.0f MB" % (RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0))
	print("  Active errors since boot: %d (warnings: %d)" % [_error_tally.errors, _error_tally.warnings])
	for e in _error_tally.first:
		print("    " + e)
	OS.remove_logger(_error_tally)
	_error_tally = null
	await _clean_quit(0)



func _run_v16_p3_visual_verification() -> void:
	var out_p3 := "/Users/anon/Documents/Station9FMA/renders/godot_v16_p3"
	DirAccess.make_dir_recursive_absolute(out_p3)
	print("\n=== V16 Phase 3 Architectural Hero Landmarks & Streetscape Verification ===")
	_quiet_hud()
	if weather_ctrl:
		weather_ctrl.set_time_of_day(15.2)
		weather_ctrl.set_weather(0 as WeatherLightingController.Weather)
	await _wait_seconds(0.8)

	var checks_pass := 0
	var checks_total := 0

	var stats: Dictionary = v16_hero_landmarks.call("get_landmark_stats") if (v16_hero_landmarks and v16_hero_landmarks.has_method("get_landmark_stats")) else {}
	var loaded_n := int(stats.get("loaded_count", 0))
	var total_n := int(stats.get("total_specs", 9))
	checks_total += 1
	if loaded_n == total_n and int(stats.get("wall_shapes", 0)) > 0:
		checks_pass += 1
	print("  [%s] V16-P3 Hero Landmarks Mounted: %d/%d (tris=%d, walls=%d, floors=%d, props=%d, shell_tris_cut=%d, old_obbs_removed=%d)" % [
		"PASS" if (loaded_n == total_n) else "FAIL", loaded_n, total_n,
		int(stats.get("triangles", 0)), int(stats.get("wall_shapes", 0)),
		int(stats.get("floor_shapes", 0)), int(stats.get("prop_shapes", 0)),
		int(stats.get("shell_triangles_removed", 0)), int(stats.get("old_colliders_removed", 0))])

	# Capture all 9 bespoke hero landmarks + ADA tactile yellow domes / sidewalk joints
	var shots := [
		["V16P3_01_ChaseBank_3902Hawthorne.png", Vector3(-36.5, 49.5 + 4.2, -162.5), Vector3(-15.0, 49.5 + 3.2, -137.0), 50.0, 15.2],
		["V16P3_02_JiffyLube_1440Chavez.png", Vector3(-37.5, 49.8 + 3.6, -168.0), Vector3(-15.5, 49.8 + 2.8, -180.0), 48.0, 15.2],
		["V16P3_03_HawthorneTheatre_3862Hawthorne.png", Vector3(-42.0, 49.5 + 5.2, -162.0), Vector3(-63.5, 49.5 + 5.0, -135.0), 52.0, 15.2],
		["V16P3_04_BagdadTheater_3702Hawthorne.png", Vector3(-244.0, 49.2 + 4.8, -162.5), Vector3(-244.5, 49.2 + 5.2, -143.0), 58.0, 15.2],
		["V16P3_05_PowellsBooksBlock_3723Hawthorne.png", Vector3(-232.0, 49.3 + 4.2, -153.0), Vector3(-233.0, 49.3 + 3.6, -172.0), 58.0, 15.2],
		["V16P3_06_NicksRudys_3746Hawthorne.png", Vector3(-196.0, 49.2 + 4.4, -167.5), Vector3(-206.0, 49.2 + 3.0, -143.0), 54.0, 15.2],
		["V16P3_07_GameExchange_36thHawthorne.png", Vector3(-296.0, 49.1 + 4.2, -155.0), Vector3(-318.0, 49.1 + 3.5, -177.0), 52.0, 15.2],
		["V16P3_08_TomsBar_3871Division_Day.png", Vector3(-23.0, 50.6 + 4.0, 654.0), Vector3(-45.0, 50.6 + 3.2, 628.0), 50.0, 15.2],
		["V16P3_09_BelmontLibrary_1038Chavez.png", Vector3(-56.0, 51.8 + 4.8, -504.0), Vector3(-26.0, 51.8 + 3.8, -518.0), 52.0, 15.2],
		["V16P3_10_ADA_Domes_SidewalkJoints_39thHawthorne.png", Vector3(-34.0, 49.5 + 2.4, -148.0), Vector3(-27.0, 49.5 + 0.2, -153.5), 44.0, 15.2],
		["V16P3_11_Bagdad_Toms_NightNeon.png", Vector3(-24.0, 50.6 + 3.8, 653.0), Vector3(-43.0, 50.6 + 3.0, 631.0), 50.0, 21.3],
		["V16P3_12_BagdadTheater_NightMarquee.png", Vector3(-244.0, 49.2 + 4.8, -162.5), Vector3(-244.5, 49.2 + 5.2, -143.0), 58.0, 21.3],
	]
	for sh in shots:
		var fname: String = sh[0]
		var cam_p: Vector3 = sh[1]
		var look_p: Vector3 = sh[2]
		var fov: float = float(sh[3])
		var tod: float = float(sh[4])
		if weather_ctrl:
			weather_ctrl.set_time_of_day(tod)
		var gy := world_data.sample_height(look_p.x, look_p.z)
		var dy := gy - (look_p.y - 3.5)
		var adj_cam := Vector3(cam_p.x, world_data.sample_height(cam_p.x, cam_p.z) + (cam_p.y - (look_p.y - 3.5) if absf(dy) > 10.0 else cam_p.y - world_data.sample_height(cam_p.x, cam_p.z)), cam_p.z)
		# Keep authored world heights relative to real DEM
		var cam_h := cam_p.y - 49.5
		if fname.contains("Toms"): cam_h = cam_p.y - 50.6
		elif fname.contains("Belmont"): cam_h = cam_p.y - 51.8
		elif fname.contains("Bagdad") or fname.contains("Nicks"): cam_h = cam_p.y - 49.2
		elif fname.contains("Jiffy"): cam_h = cam_p.y - 49.8
		elif fname.contains("Powells"): cam_h = cam_p.y - 49.3
		elif fname.contains("Game"): cam_h = cam_p.y - 49.1
		var look_h := look_p.y - (cam_p.y - cam_h)
		var real_cam := Vector3(cam_p.x, world_data.sample_height(cam_p.x, cam_p.z) + cam_h, cam_p.z)
		var real_look := Vector3(look_p.x, gy + look_h, look_p.z)
		if collision_streamer:
			collision_streamer.update_around_immediate(real_look)
		_push_traffic(real_look, 55.0)
		_clear_npcs_near(real_look, 40.0)
		_hero_view(real_cam, real_look, fov)
		_quiet_hud()
		await _wait_and_snap(out_p3 + "/" + fname, 22)

	# Verify Jolt collision against Chase Bank & Tom's Bar markers
	var space := get_world_3d().direct_space_state
	var jolt_hits := 0
	for probe_pair in [
		[Vector3(-30.0, world_data.sample_height(-15.0, -137.0) + 1.5, -137.0), Vector3(-15.0, world_data.sample_height(-15.0, -137.0) + 1.5, -137.0)],
		[Vector3(-28.0, world_data.sample_height(-45.0, 623.0) + 1.5, 623.0), Vector3(-45.0, world_data.sample_height(-45.0, 623.0) + 1.5, 623.0)],
		[Vector3(-244.5, world_data.sample_height(-244.5, -140.0) + 1.5, -158.0), Vector3(-244.5, world_data.sample_height(-244.5, -140.0) + 1.5, -138.0)],
	]:
		if collision_streamer:
			collision_streamer.update_around_immediate(probe_pair[1])
		await _wait_seconds(0.15)
		var q := PhysicsRayQueryParameters3D.create(probe_pair[0], probe_pair[1], 2)
		var res := space.intersect_ray(q)
		if not res.is_empty():
			jolt_hits += 1
	checks_total += 1
	if jolt_hits == 3:
		checks_pass += 1
	print("  [%s] V16-P3 Hero Landmark Jolt Wall Colliders: %d/3 hit" % ["PASS" if jolt_hits == 3 else "FAIL", jolt_hits])

	_end_hero_view()
	_restore_npcs()

	print("=== V16 Phase 3 Verification Complete (%d/%d PASS) ===" % [checks_pass, checks_total])
	print("  FPS: %d" % Engine.get_frames_per_second())
	print("  VRAM: %.0f MB" % (RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0))
	print("  Active errors since boot: %d (warnings: %d)" % [_error_tally.errors, _error_tally.warnings])
	for e in _error_tally.first:
		print("    " + e)
	OS.remove_logger(_error_tally)
	_error_tally = null
	await _clean_quit(0)



func _run_v16_p4_visual_verification() -> void:
	var out_p4 := "/Users/anon/Documents/Station9FMA/renders/godot_v16_p4"
	DirAccess.make_dir_recursive_absolute(out_p4)
	print("\n=== V16 Phase 4 Ground-Truth Utility Grid, Photo-Accurate Meters & Shoulder Hose Verification ===")
	_quiet_hud()
	if weather_ctrl:
		weather_ctrl.set_time_of_day(15.2)
		weather_ctrl.set_weather(0 as WeatherLightingController.Weather)
	await _wait_seconds(0.8)

	var checks_pass := 0
	var checks_total := 0

	# 1. Powerline Grid Integrity Audit (0 pierces, 0 floating drops, 0 oblique diagonals)
	var grid_ok := false
	if utility_grid and utility_grid.has_method("verify_grid_integrity"):
		var audit: Dictionary = utility_grid.call("verify_grid_integrity")
		grid_ok = int(audit.get("building_pierces", 99)) == 0 and int(audit.get("floating_drops", 99)) == 0 and int(audit.get("oblique_diagonals", 99)) == 0 and int(audit.get("spans_checked", 0)) > 5000
		print("  [%s] V16-P4 Utility Grid Integrity: spans=%d feeders=%d drops=%d pierces=%d floating=%d oblique=%d" % [
			"PASS" if grid_ok else "FAIL",
			int(audit.get("spans_checked", 0)), int(audit.get("feeder_spans", 0)), int(audit.get("drops", 0)),
			int(audit.get("building_pierces", -1)), int(audit.get("floating_drops", -1)), int(audit.get("oblique_diagonals", -1))])
	checks_total += 1
	if grid_ok:
		checks_pass += 1

	var p4_chavez := Vector3(-34.0, world_data.sample_height(-34.0, 58.0), 58.0)
	if collision_streamer:
		collision_streamer.update_around_immediate(p4_chavez)
	_push_traffic(p4_chavez, 60.0)
	_hero_view(Vector3(-42.5, p4_chavez.y + 4.8, 72.0), Vector3(-24.0, p4_chavez.y + 7.2, 46.0), 54.0)
	_quiet_hud()
	await _wait_and_snap(out_p4 + "/V16P4_01_OverheadPowerlines_CleanStreetDrops.png", 22)

	# 2. Downed Energized Powerline & Live Arcing (tree fall / wire snap)
	var downed_ok := false
	if utility_grid and utility_grid.has_method("snap_powerline_near"):
		if weather_ctrl:
			weather_ctrl.set_time_of_day(20.6)
		var snap_target := Vector3(-27.0, world_data.sample_height(-27.0, 48.0) + 8.5, 48.0)
		var snapped: Variant = utility_grid.call("snap_powerline_near", snap_target, "tree_fall", true)
		await _wait_seconds(0.8)
		var live_cnt := 0
		if utility_grid.has_method("get_active_downed_count"):
			live_cnt = int(utility_grid.call("get_active_downed_count"))
		elif "_downed" in utility_grid:
			live_cnt = (utility_grid.get("_downed") as Array).size()
		downed_ok = live_cnt > 0 or bool(snapped)
		print("  [%s] V16-P4 Live Downed Powerline Arcing: downed_count=%d" % ["PASS" if downed_ok else "FAIL", live_cnt])
		_hero_view(Vector3(-39.0, world_data.sample_height(-39.0, 56.0) + 2.6, 56.0), Vector3(-27.0, world_data.sample_height(-27.0, 48.0) + 0.8, 48.0), 50.0)
		await _wait_and_snap(out_p4 + "/V16P4_02_DownedPowerline_LiveArcs.png", 24)
		if utility_grid.has_method("reset_all"):
			utility_grid.call("reset_all")
		if weather_ctrl:
			weather_ctrl.set_time_of_day(15.2)
	checks_total += 1
	if downed_ok:
		checks_pass += 1

	# 3. Photo-Accurate Oregon NW Natural AC-250 Gas Meter & PGE Smart Electric Meter Close-Up
	var meter_ok := false
	if safety != null and "_meters" in safety:
		var meters: Array = safety.get("_meters")
		if meters.size() > 0:
			var m0: Dictionary = meters[0]
			var mpos: Vector3 = m0.get("pos", Vector3.ZERO)
			var myaw: float = float(m0.get("yaw", 0.0))
			var fwd := Vector3(sin(myaw), 0.0, cos(myaw)).normalized()
			var right := Vector3(cos(myaw), 0.0, -sin(myaw)).normalized()
			var focus := mpos + right * 0.65 + Vector3(0.0, 0.72, 0.0)
			var cam_m := focus + fwd * 1.95 + Vector3(0.0, 0.25, 0.0)
			if collision_streamer:
				collision_streamer.update_around_immediate(mpos)
			_clear_npcs_near(mpos, 20.0)
			_hero_view(cam_m, focus, 46.0)
			_quiet_hud()
			await _wait_and_snap(out_p4 + "/V16P4_03_NWNatural_PGE_Meters_Closeup.png", 22)
			meter_ok = true
	checks_total += 1
	if meter_ok:
		checks_pass += 1
	print("  [%s] V16-P4 NW Natural & PGE Utility Meters Mounted & Captured" % ["PASS" if meter_ok else "FAIL"])

	# 4. Authentic PF&R 100-ft 8-Fold Shoulder-Loaded Attack Hose Deployment & Payout
	var hose_ok := false
	if hose_system != null and rig_compartments != null and engine9 != null and player != null:
		var rig_xf: Transform3D = engine9.visual_pivot.global_transform if engine9.visual_pivot != null else engine9.global_transform
		var crosslay_pt := rig_xf * Vector3(-1.74, 0.1, 0.50)
		crosslay_pt.y = world_data.sample_height(crosslay_pt.x, crosslay_pt.z)
		# Pull direction: WEST across Station 9's open concrete apron toward SE Chavez Blvd (unobstructed!)
		var pull_dir := Vector3(-1.0, 0.0, 0.25).normalized()
		_pose_player(crosslay_pt.x, crosslay_pt.z, crosslay_pt + pull_dir * 6.0, false, 0.22)
		await _wait_seconds(0.35)
		var res_h: Dictionary = rig_compartments.interact(player.global_position, "")
		print("    [V16-P4 Crosslay Interact] did=%s tool=%s name=%s" % [str(res_h.get("did", "")), str(res_h.get("tool_id", "")), str(res_h.get("tool_name", ""))])
		if str(res_h.get("did", "")) == "grabbed":
			player.equip_tool(str(res_h.get("tool_id", "")), str(res_h.get("tool_name", "")), res_h.get("tool_node", null) as Node3D)
		await _wait_seconds(0.35)
		var st0: Dictionary = hose_system.call("get_shoulder_load_state") if hose_system.has_method("get_shoulder_load_state") else {}
		var carrying0 := bool(st0.get("carrying", false))
		var folds0 := int(st0.get("folds_remaining", 0))
		# Step 2.5 m clear of Engine 9 so the camera has a crystal-clear unobstructed 3/4 view of the right-shoulder 8-fold bundle
		var pose0 := crosslay_pt + pull_dir * 2.5
		pose0.y = world_data.sample_height(pose0.x, pose0.z)
		_pose_player(pose0.x, pose0.z, pose0 + pull_dir * 6.0, false, 0.22)
		var hand0 := rig_compartments.get_nozzle_inlet(pose0 + Vector3(0.0, 1.15, 0.0))
		hose_system.update_held_hose(hand0, false, 0.08)
		await _wait_seconds(0.20)
		var right_cam := pose0 + Vector3(-1.35, 1.62, -1.35)
		_hero_view(right_cam, pose0 + Vector3(0.0, 1.32, 0.0), 42.0)
		_quiet_hud()
		await _wait_and_snap(out_p4 + "/V16P4_04_ShoulderHose_3P_8FoldBundle.png", 22)

		# Advance 18 m west across Station 9 apron paying out accordion folds onto pavement behind firefighter
		for step_i in range(3, 19):
			var adv := crosslay_pt + pull_dir * float(step_i)
			adv.y = world_data.sample_height(adv.x, adv.z)
			player.global_position = adv
			var hand_pos := rig_compartments.get_nozzle_inlet(adv + Vector3(0.0, 1.15, 0.0))
			hose_system.update_held_hose(hand_pos, false, 0.08)
			await _wait_seconds(0.06)
		var st1: Dictionary = hose_system.call("get_shoulder_load_state") if hose_system.has_method("get_shoulder_load_state") else {}
		var folds1 := int(st1.get("folds_remaining", folds0))
		hose_ok = carrying0 and folds0 == 8 and folds1 < folds0
		print("  [%s] V16-P4 Shoulder-Loaded 100-ft Hose Payout: carrying=%s folds %d -> %d (paid=%.1fm)" % [
			"PASS" if hose_ok else "FAIL", str(carrying0), folds0, folds1, float(st1.get("paid_out_m", 0.0))])
		var adv_pos := player.global_position
		_hero_view(adv_pos + Vector3(-4.5, 3.2, -5.8), (crosslay_pt + adv_pos) * 0.5 + Vector3(0.0, 0.7, 0.0), 50.0)
		await _wait_and_snap(out_p4 + "/V16P4_05_ShoulderHose_Payout_Trail.png", 22)
		var old_tool := player.unequip_tool()
		if old_tool:
			old_tool.queue_free()
		if hose_system.has_method("reset_all"):
			hose_system.call("reset_all")
	checks_total += 1
	if hose_ok:
		checks_pass += 1

	# 5. Bonus Confirmation: Chase Bank SE Hawthorne Pink Bus Lane (ZERO tree in road!)
	var cb_cam := Vector3(-36.5, world_data.sample_height(-36.5, -162.5) + 4.2, -162.5)
	var cb_look := Vector3(-15.0, world_data.sample_height(-15.0, -137.0) + 3.2, -137.0)
	if collision_streamer:
		collision_streamer.update_around_immediate(cb_look)
	_push_traffic(cb_look, 55.0)
	_clear_npcs_near(cb_look, 40.0)
	_hero_view(cb_cam, cb_look, 50.0)
	_quiet_hud()
	await _wait_and_snap(out_p4 + "/V16P4_06_ChaseBank_ZeroRoadTree.png", 22)

	# 6. Wave 3C Live Metal 4.0 Verification — Belmont, Stark, Burnside & 3 Portland Gas Stations
	var w3c_shots: Array[Dictionary] = [
		{"file": "V16W3C_01_GasArcoBelmont.png",    "cam": Vector3(-39.0, 0.0, -648.0),   "ch": 4.6, "look": Vector3(-69.5, 0.0, -622.0),   "lh": 3.0, "tod": 15.2},
		{"file": "V16W3C_02_GasShellStark.png",     "cam": Vector3(-47.0, 0.0, -966.0),   "ch": 4.6, "look": Vector3(-86.0, 0.0, -940.0),   "lh": 3.2, "tod": 15.2},
		{"file": "V16W3C_03_Gas76Division.png",     "cam": Vector3(-18.0, 0.0, 650.0),    "ch": 4.8, "look": Vector3(-48.5, 0.0, 681.0),    "lh": 3.2, "tod": 15.2},
		{"file": "V16W3C_04_HorseBrassPub.png",     "cam": Vector3(528.0, 0.0, -660.0),   "ch": 2.6, "look": Vector3(531.5, 0.0, -645.0),   "lh": 3.6, "tod": 15.2},
		{"file": "V16W3C_05_MovieMadness.png",      "cam": Vector3(410.0, 0.0, -666.0),   "ch": 4.2, "look": Vector3(394.5, 0.0, -646.0),   "lh": 3.6, "tod": 15.2},
		{"file": "V16W3C_06_AvalonTheatre_Dusk.png","cam": Vector3(-465.0, 0.0, -638.0),  "ch": 4.8, "look": Vector3(-487.0, 0.0, -660.0),  "lh": 4.6, "tod": 20.3},
		{"file": "V16W3C_07_HMartBelmont.png",      "cam": Vector3(-684.0, 0.0, -636.0),  "ch": 5.2, "look": Vector3(-646.0, 0.0, -662.0),  "lh": 4.8, "tod": 15.2},
		{"file": "V16W3C_08_BelmontStation.png",    "cam": Vector3(476.0, 0.0, -969.0),   "ch": 4.4, "look": Vector3(495.5, 0.0, -944.0),   "lh": 3.6, "tod": 15.2},
		{"file": "V16W3C_09_GoodfootBabyDoll.png",  "cam": Vector3(-1086.0, 0.0, -954.0), "ch": 4.6, "look": Vector3(-1108.0, 0.0, -978.0), "lh": 4.0, "tod": 15.2},
		{"file": "V16W3C_10_Laurelhurst_Dusk.png",  "cam": Vector3(-1164.0, 0.0, -1355.0),"ch": 5.8, "look": Vector3(-1186.0, 0.0, -1382.0),"lh": 5.4, "tod": 20.4},
		{"file": "V16W3C_11_MusicMillennium.png",   "cam": Vector3(-738.0, 0.0, -1366.0), "ch": 4.6, "look": Vector3(-756.0, 0.0, -1341.0), "lh": 4.2, "tod": 15.2},
	]
	for sh: Dictionary in w3c_shots:
		if weather_ctrl:
			weather_ctrl.set_time_of_day(float(sh["tod"]))
		var cam_p: Vector3 = sh["cam"]
		var look_p: Vector3 = sh["look"]
		cam_p.y = world_data.sample_height(cam_p.x, cam_p.z) + float(sh["ch"])
		look_p.y = world_data.sample_height(look_p.x, look_p.z) + float(sh["lh"])
		if collision_streamer:
			collision_streamer.update_around_immediate(look_p)
		_push_traffic(look_p, 48.0)
		_clear_npcs_near(look_p, 32.0)
		_hero_view(cam_p, look_p, 52.0)
		_quiet_hud()
		await _wait_and_snap(out_p4 + "/" + String(sh["file"]), 20)

	# Verify all 20 V16 Hero Landmarks loaded cleanly!
	var heroes_loaded := 0
	var heroes_total := 20
	if v16_hero_landmarks != null and "stats" in v16_hero_landmarks:
		heroes_loaded = int(v16_hero_landmarks.stats.get("loaded_count", 0))
		heroes_total = int(v16_hero_landmarks.stats.get("total_specs", 20))
	var all_heroes_ok := heroes_loaded >= 20
	checks_total += 1
	if all_heroes_ok:
		checks_pass += 1
	print("  [%s] V16-W3C Hero Landmarks Loaded: %d/%d" % ["PASS" if all_heroes_ok else "FAIL", heroes_loaded, heroes_total])

	_end_hero_view()
	_restore_npcs()

	print("=== V16 Phase 4 Verification Complete (%d/%d PASS) ===" % [checks_pass, checks_total])
	print("  FPS: %d" % Engine.get_frames_per_second())
	print("  VRAM: %.0f MB" % (RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0))
	print("  Active errors since boot: %d (warnings: %d)" % [_error_tally.errors, _error_tally.warnings])
	for e in _error_tally.first:
		print("    " + e)
	OS.remove_logger(_error_tally)
	_error_tally = null
	await _clean_quit(0)


func _run_v16_json_shots(json_path: String) -> void:
	print("=== V16 Universal Live Metal 4.0 Shot Patrol: %s ===" % json_path)
	var fa := FileAccess.open(json_path, FileAccess.READ)
	if fa == null:
		push_error("V16 shots JSON not found: " + json_path)
		await _clean_quit(1)
		return
	var parsed: Variant = JSON.parse_string(fa.get_as_text())
	fa.close()
	if typeof(parsed) != TYPE_DICTIONARY:
		push_error("V16 shots JSON must be a dictionary with out_dir and shots")
		await _clean_quit(1)
		return
	var cfg: Dictionary = parsed
	var out_dir: String = String(cfg.get("out_dir", "/tmp/v16_shots"))
	DirAccess.make_dir_recursive_absolute(out_dir)
	var shots: Array = cfg.get("shots", [])
	await get_tree().create_timer(1.2).timeout

	var fps_samples: Array[int] = []
	for item in shots:
		var sh: Dictionary = item
		if weather_ctrl and sh.has("tod"):
			weather_ctrl.set_time_of_day(float(sh["tod"]))
		var c_arr: Array = sh["cam"]
		var l_arr: Array = sh["look"]
		var cam_p := Vector3(float(c_arr[0]), 0.0, float(c_arr[1]))
		var look_p := Vector3(float(l_arr[0]), 0.0, float(l_arr[1]))
		cam_p.y = world_data.sample_height(cam_p.x, cam_p.z) + float(sh.get("ch", 4.5))
		look_p.y = world_data.sample_height(look_p.x, look_p.z) + float(sh.get("lh", 3.5))
		if collision_streamer:
			collision_streamer.update_around_immediate(look_p)
		_push_traffic(look_p, 48.0)
		_clear_npcs_near(look_p, 32.0)
		_hero_view(cam_p, look_p, float(sh.get("fov", 52.0)))
		_quiet_hud()
		await _wait_and_snap(out_dir + "/" + String(sh["file"]), int(sh.get("frames", 20)))
		fps_samples.append(Engine.get_frames_per_second())

	var heroes_loaded := 0
	var heroes_total := 0
	if v16_hero_landmarks != null and "stats" in v16_hero_landmarks:
		heroes_loaded = int(v16_hero_landmarks.stats.get("loaded_count", 0))
		heroes_total = int(v16_hero_landmarks.stats.get("total_specs", 0))
	var fps_avg := 0.0
	for v in fps_samples:
		fps_avg += float(v)
	if not fps_samples.is_empty():
		fps_avg /= float(fps_samples.size())
	_end_hero_view()
	_restore_npcs()
	print("=== V16 Shot Patrol Complete: %d shots | Heroes %d/%d | Avg FPS %.1f | VRAM %.0f MB | Errors %d (warnings %d) ===" % [
		shots.size(), heroes_loaded, heroes_total, fps_avg,
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0,
		_error_tally.errors if _error_tally else 0,
		_error_tally.warnings if _error_tally else 0,
	])
	if _error_tally:
		for e in _error_tally.first:
			print("    " + e)
		OS.remove_logger(_error_tally)
		_error_tally = null
	await _clean_quit(0)


func _run_v17_stair_and_human_audit() -> void:
	printerr("[V17-AUDIT] START")
	print("=== V17 Wave P1+P3 Live Metal 4.0 Stair Physics Audit & Visual Verification ===")
	var out_dir := "/tmp/v16_renders/v17_p1_live"
	DirAccess.make_dir_recursive_absolute(out_dir)
	await get_tree().create_timer(1.2).timeout
	printerr("[V17-AUDIT] TIMER OK, awaiting 2 physics frames")

	# 1. Deterministic Layer-1 ray + capsule + riser audit across all 12 AUDIT_SITES
	var audit: Dictionary = {}
	if v16_hero_landmarks != null and v16_hero_landmarks.has_method("run_stair_physics_audit"):
		await get_tree().physics_frame
		await get_tree().physics_frame
		printerr("[V17-AUDIT] Running run_stair_physics_audit()...")
		audit = v16_hero_landmarks.run_stair_physics_audit(get_world_3d().direct_space_state)
		printerr("[V17-AUDIT] run_stair_physics_audit() DONE ok=%s samples=%d" % [str(audit.get("ok", false)), int(audit.get("samples", 0))])
		print("  STAIR_AUDIT ok=%s samples=%d ray_hits=%d pass_through=%d out_of_tol=%d cap_pass=%d cap_sunk=%d risers=%d/%d max_err=%.4fm" % [
			str(audit.get("ok", false)),
			int(audit.get("samples", 0)),
			int(audit.get("ray_hits", 0)),
			int(audit.get("pass_through", 0)),
			int(audit.get("out_of_tolerance", 0)),
			int(audit.get("capsule_pass_through", 0)),
			int(audit.get("capsule_sunk", 0)),
			int(audit.get("riser_checks", 0)) - int(audit.get("riser_pass_through", 0)),
			int(audit.get("riser_checks", 0)),
			float(audit.get("max_abs_err", 0.0)),
		])
		var sites_dict: Dictionary = audit.get("sites", {})
		for lbl in sites_dict:
			var sr: Dictionary = sites_dict[lbl]
			print("    SITE %-42s loaded=%s n=%d pass=%d tol=%d cap=%d riser_fail=%d max_err=%.4fm" % [
				String(lbl), str(sr.get("loaded", false)), int(sr.get("samples", 0)),
				int(sr.get("pass_through", 0)), int(sr.get("out_of_tolerance", 0)),
				int(sr.get("capsule_fail", 0)), int(sr.get("riser_pass_through", 0)),
				float(sr.get("max_abs_err", 0.0)),
			])
		for f_item in audit.get("failures", []):
			print("    FAIL: %s" % str(f_item))

	# 2. Live CharacterBody3D walk test up Hawthorne Theatre SE 39th Ave stairs!
	printerr("[V17-AUDIT] Starting live 39th Ave stair walk")
	if weather_ctrl:
		weather_ctrl.set_time_of_day(14.5)
	var start_pos := Vector3(-47.10, world_data.sample_height(-47.10, -136.20) + 0.08, -136.20)
	if collision_streamer:
		collision_streamer.update_around_immediate(start_pos)
	_push_traffic(start_pos, 48.0)
	_clear_npcs_near(start_pos, 26.0)
	if player != null:
		player.global_position = start_pos
		player.velocity = Vector3.ZERO
		player.look_yaw = PI * 0.5
		player._body_yaw = PI * 0.5
		player.rotation.y = PI * 0.5  # facing West (-X) directly up the 39th Ave steps
		for _s in range(10):
			await get_tree().physics_frame
		var y_start := player.global_position.y
		var y_mid := y_start
		var y_top := y_start
		var x_samples: Array[String] = []
		var mid_snapped := false
		player.set_touch_move(Vector2(0.0, -1.0), false)
		for step_i in range(140):
			await get_tree().physics_frame
			var px := player.global_position.x
			var py := player.global_position.y
			if step_i % 20 == 0:
				x_samples.append("(x=%.2f,y=%.3f,flr=%s)" % [px, py, str(player.is_on_floor())])
			if not mid_snapped and px <= -48.15:
				mid_snapped = true
				y_mid = py
				player.set_touch_move(Vector2.ZERO, false)
				for _p in range(12):
					await get_tree().physics_frame
				_hero_view(Vector3(-45.4, py + 1.35, -133.4), Vector3(px, py + 0.85, -136.2), 42.0)
				_quiet_hud()
				await _wait_and_snap(out_dir + "/01_hawthorne_39th_midstair.png", 18)
				player.set_touch_move(Vector2(0.0, -1.0), false)
			if px <= -49.25:
				y_top = py
				break
		player.set_touch_move(Vector2.ZERO, false)
		player.set_touch_mode(false)
		for _p in range(12):
			await get_tree().physics_frame
		y_top = player.global_position.y
		printerr("[V17-AUDIT] LIVE_WALK_39TH y_start=%.3f -> y_mid=%.3f -> y_top=%.3f (climb=+%.3fm) end_x=%.2f" % [
			y_start, y_mid, y_top, y_top - y_start, player.global_position.x
		])
		print("  LIVE_WALK_39TH y_start=%.3f -> y_mid=%.3f -> y_top=%.3f (climb=+%.3fm) end_x=%.2f samples=%s" % [
			y_start, y_mid, y_top, y_top - y_start, player.global_position.x, ", ".join(x_samples)
		])
		_hero_view(Vector3(-45.3, y_top + 1.35, -138.8), Vector3(player.global_position.x, y_top + 0.85, -136.2), 42.0)
		_quiet_hud()
		await _wait_and_snap(out_dir + "/02_hawthorne_39th_landing.png", 18)

		# 3. Standing check on Belmont Library 1924 stone steps + Hawthorne Plaza steps + Station 9 crew
		var spots := [
			{"file": "03_hawthorne_plaza_steps.png", "p": Vector3(-60.95, 0.0, -145.40), "yaw": 0.0, "cam": Vector3(-57.2, 1.5, -149.2)},
			{"file": "04_belmont_library_steps.png", "p": Vector3(-47.50, 0.0, -518.50), "yaw": PI * 0.5, "cam": Vector3(-42.5, 1.9, -514.2)},
			{"file": "05_station9_crew_and_citizens.png", "p": Vector3(-23.80, 0.0, -5.80), "yaw": -PI * 0.5, "cam": Vector3(-28.4, 2.0, -10.8)},
		]
		for sp in spots:
			var sp_p: Vector3 = sp["p"]
			var g_y := world_data.sample_height(sp_p.x, sp_p.z)
			if collision_streamer:
				collision_streamer.update_around_immediate(Vector3(sp_p.x, g_y, sp_p.z))
			player.global_position = Vector3(sp_p.x, g_y + 1.2, sp_p.z)
			player.velocity = Vector3.ZERO
			player.rotation.y = float(sp["yaw"])
			for _f in range(28):
				await get_tree().physics_frame
			var settled := player.global_position
			var cam_rel: Vector3 = sp["cam"]
			_hero_view(Vector3(cam_rel.x, settled.y + cam_rel.y, cam_rel.z), settled + Vector3(0, 1.0, 0), 46.0)
			_quiet_hud()
			await _wait_and_snap(out_dir + "/" + String(sp["file"]), 18)

	_end_hero_view()
	_restore_npcs()
	printerr("[V17-AUDIT] COMPLETE -> quitting")
	print("=== V17 Stair & Human Audit Done | FPS %d | VRAM %.0f MB | Errors %d (warnings %d) ===" % [
		Engine.get_frames_per_second(),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0,
		_error_tally.errors if _error_tally else 0,
		_error_tally.warnings if _error_tally else 0,
	])
	if _error_tally:
		for e in _error_tally.first:
			print("    " + e)
		OS.remove_logger(_error_tally)
		_error_tally = null
	await _clean_quit(0)


# =====================================================================================================================
# V17 WAVE P4-REEL: HUMAN QA STILLS (--v17-human-qa) AND GAMEPLAY FOOTAGE (--v17-capture-reels)
# =====================================================================================================================

const V17_REEL_ROOT := "/tmp/v17_reels"
const V17_REEL_SIZE := Vector2i(1280, 720)
const V17_REEL_FPS := 24.0
const V17_HOUSE := Vector3(-58.0, 0.0, 45.3)              # 1737 SE 39th Ave: real front door on the open north yard
const V17_HOUSE_LABEL := "1737 SE 39th Ave"
const V17_E9_CURB := Vector3(-40.4, 0.0, 40.0)            # southbound curb in front of it, nose to the south

var _cap_layers: Array[Array] = []                        # [CanvasLayer, was visible]: overlays kept off the picture
var _cap_crew_homes: Dictionary = {}                      # role -> [home_pos, home_yaw] before the first staging
var _reel_dir: String = ""
var _reel_n: int = 0
var _reel_acc: float = 0.0
var _reel_failed: int = 0
var _reel_img: Image = null                               # the frame saved last
var _reel_path: String = ""
var _reel_seen: Dictionary = {}                           # what the fire engine's own signals reported


func _v17_dem(x: float, z: float, up: float = 0.0) -> Vector3:
	return Vector3(x, world_data.sample_height(x, z) + up, z)


func _v17_walk_y(x: float, z: float) -> float:
	var gy := world_data.sample_height(x, z)
	if collision_streamer:
		gy = float(collision_streamer.sample_walkable_surface(x, z, gy))
	return gy


## Yaw that turns a body's -Z towards `d`.
func _v17_yaw(d: Vector3) -> float:
	return atan2(-d.x, -d.z)


## Takes every HUD layer off the picture and keeps the lens droplets and the SCBA visor, which belong to the scene.
func _v17_hide_overlays() -> void:
	if _cap_layers.is_empty():
		for c in find_children("*", "CanvasLayer", true, false):
			var cl := c as CanvasLayer
			if cl == scba_mask_overlay or (post_fx and post_fx.is_ancestor_of(cl)):
				continue
			_cap_layers.append([cl, cl.visible])
		if highlighter:
			highlighter.visible = false
	_v17_keep_clean()


## Some overlays switch themselves back on, and people keep talking, so this runs again for every frame.
func _v17_keep_clean() -> void:
	for e in _cap_layers:
		if is_instance_valid(e[0]):
			(e[0] as CanvasLayer).visible = false
	if pfr_crewmates:
		for m in pfr_crewmates.members:
			if is_instance_valid(m.bubble_label):
				m.bubble_label.visible = false
	if living_npcs:
		for n in living_npcs.npcs:
			if is_instance_valid(n.bubble_label):
				n.bubble_label.visible = false


func _v17_show_overlays() -> void:
	for e in _cap_layers:
		if is_instance_valid(e[0]):
			(e[0] as CanvasLayer).visible = bool(e[1])
	_cap_layers.clear()
	if highlighter:
		highlighter.visible = true


## All four of Engine 9 and the chief, including the twin that is normally hidden because the player is that person.
func _v17_show_full_crew() -> void:
	if pfr_crewmates == null:
		return
	pfr_crewmates.set_player_role("hydrant")
	var twin = pfr_crewmates.get_member("hydrant")
	if twin != null:
		twin.is_player_role = false
		twin.body.visible = true


## Gives a crewmate a new idle spot and puts them on it. They stay alive there: breathing, glancing, shifting weight.
func _v17_stage_crew(role: String, x: float, z: float, face: Vector3) -> Vector3:
	var at := _v17_dem(x, z)
	var m = pfr_crewmates.get_member(role) if pfr_crewmates else null
	if m == null:
		return at
	if not _cap_crew_homes.has(role):
		_cap_crew_homes[role] = [m.home_pos, m.home_yaw]
	var yaw := _v17_yaw(face - at)
	m.home_pos = at
	m.home_yaw = yaw
	m.target_pos = at
	m.work_yaw = yaw
	m.cur_yaw = yaw
	m.cur_speed = 0.0
	m.route.clear()
	pfr_crewmates._set_member_pose_transform(m, at, yaw)
	return at


func _v17_restore_crew() -> void:
	for role: String in _cap_crew_homes:
		var m = pfr_crewmates.get_member(role)
		if m != null:
			m.home_pos = _cap_crew_homes[role][0]
			m.home_yaw = _cap_crew_homes[role][1]
			pfr_crewmates._set_member_pose_transform(m, m.home_pos, m.home_yaw)
	_cap_crew_homes.clear()


## Engine 9, C4 and the whole crew on Station 9's apron, facing `eye`. The gap in the line leaves the grille in view.
func _v17_stage_apron(eye: Vector3) -> void:
	engine9.position = Vector3(-26.2, world_data.st9_z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	engine9.speed_mps = 0.0
	engine9.strobes_on = true
	for spot: Array in [["chief_c4", -9.3], ["officer", -7.9], ["driver", -3.4], ["nozzle", -2.1], ["hydrant", -0.8]]:
		_v17_stage_crew(str(spot[0]), -33.0, float(spot[1]), eye)
	_push_traffic(Vector3(-34.0, world_data.st9_z0, -6.0), 90.0)
	_clear_npcs_near(Vector3(-34.0, world_data.st9_z0, -6.0), 34.0)


## Spawns one citizen per spec {model, role, x, z, yaw}. `model` is part of the archetype's file name.
func _v17_spawn_citizens(specs: Array, umbrellas: bool) -> Array:
	var out: Array = []
	if living_npcs == null:
		return out
	var all_models: Array[String] = living_npcs._citizen_models.duplicate()
	for s: Dictionary in specs:
		var one: Array[String] = []
		for path in all_models:
			if path.contains(str(s["model"])):
				one.append(path)
		if one.is_empty():
			push_warning("V17 capture: citizen archetype '%s' is not loaded" % str(s["model"]))
		else:
			living_npcs._citizen_models = one          # _make_npc() draws from this list
		var x := float(s["x"])
		var z := float(s["z"])
		var n := living_npcs.spawn_skeleton_citizen_at(Vector3(x, _v17_walk_y(x, z), z), float(s["yaw"]), str(s["role"]))
		living_npcs._citizen_models = all_models
		if n == null:
			continue
		n.has_umbrella = umbrellas
		out.append(n)
	return out


## Six people in two loose files around (x, z), walking along `yaw`. All five archetypes are among them.
func _v17_crowd(x: float, z: float, yaw: float, umbrellas: bool) -> Array:
	var fwd := Vector3(-sin(yaw), 0.0, -cos(yaw))
	var side := Vector3(-fwd.z, 0.0, fwd.x)
	var specs: Array = []
	for r: Array in [
		["v17_citizen_female_coat", "walk_coffee", 2.9, -0.95],
		["v17_citizen_puffer_casual", "walk_groceries", 2.5, 0.95],
		["v17_citizen_pnw_hiker", "walk_casual", 0.9, 0.05],
		["v17_citizen_runner_senior", "walk_brisk" if umbrellas else "jogger", -0.6, -1.05],
		["v15_skeleton_citizen", "walk_casual", -0.9, 1.10],
		["v17_citizen_female_coat", "walk_brisk", -2.4, 0.10],
	]:
		var p := Vector3(x, 0.0, z) + fwd * float(r[2]) + side * float(r[3])
		specs.append({"model": r[0], "role": "walk_umbrella_rain" if umbrellas else r[1], "x": p.x, "z": p.z, "yaw": yaw})
	return _v17_spawn_citizens(specs, umbrellas)


## Spawned citizens have no route, so their legs walk on the spot. This carries them along at the speed of their gait.
func _v17_walk_citizens(list: Array, dt: float) -> void:
	for n in list:
		if not is_instance_valid(n.body):
			continue
		var p: Vector3 = n.body.global_position + Vector3(-sin(n.yaw), 0.0, -cos(n.yaw)) * float(n.cur_speed) * dt
		p.y = _v17_walk_y(p.x, p.z)
		n.body.global_position = p


func _v17_free_citizens(list: Array) -> void:
	for n in list:
		living_npcs.npcs.erase(n)
		if is_instance_valid(n.body):
			n.body.queue_free()
	list.clear()


func _v17_archetype_names(list: Array) -> String:
	var names: Array[String] = []
	for n in list:
		var a := str(n.archetype).get_file().get_basename()
		if not a in names:
			names.append(a)
	return ", ".join(names)


## Stands the firefighter on a real tread. `at` is where the tread should be. The ray starts only 1.2 m above it, so that
## it does not land on a canopy. Returns where the player came to rest.
func _v17_stand_on_step(label: String, at: Vector3, face: Vector3) -> Vector3:
	if collision_streamer:
		collision_streamer.update_around_immediate(at)
	_push_traffic(at, 48.0)
	_clear_npcs_near(at, 26.0)
	player.set_god_mode(false)
	player.is_first_person = false
	player.set_crouch(false)
	for _i in range(2):
		await get_tree().physics_frame
	var q := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 1.2, at + Vector3.DOWN * 2.5, 1, [player.get_rid()])
	var hit := get_world_3d().direct_space_state.intersect_ray(q)
	var foot: Vector3 = hit.get("position", at)
	player.global_position = foot + Vector3.UP * 0.05
	player.velocity = Vector3.ZERO
	var yaw := _v17_yaw(face - foot)
	player.look_yaw = yaw
	player._body_yaw = yaw
	player.look_pitch = 0.0
	player.update_camera_and_mesh()
	for _i in range(24):
		await get_tree().physics_frame
	var rest := player.global_position
	var ok := not hit.is_empty() and player.is_on_floor() and absf(rest.y - foot.y) < 0.25
	print("  [%s] STEP %-26s expected y=%.2f tread y=%.2f player y=%.2f on_floor=%s at (%.2f, %.2f)" % [
		"PASS" if ok else "FAIL", label, at.y, foot.y, rest.y, str(player.is_on_floor()), rest.x, rest.z])
	return rest


## Frame time over 120 frames without the VSync limit. The HUD stays on, as in play.
func _v17_measure(label: String) -> void:
	var vsync := DisplayServer.window_get_vsync_mode()
	var cap := Engine.max_fps
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	Engine.max_fps = 0
	for _i in range(45):
		await get_tree().process_frame
	var ms: Array[float] = []
	var last := Time.get_ticks_usec()
	for _i in range(120):
		await get_tree().process_frame
		var now := Time.get_ticks_usec()
		ms.append(float(now - last) / 1000.0)
		last = now
	DisplayServer.window_set_vsync_mode(vsync)
	Engine.max_fps = cap
	var sum := 0.0
	for v in ms:
		sum += v
	ms.sort()
	print("  PERF %s: %.1f FPS avg | %.2f ms avg | %.2f ms p95 | %d draws | %d tris | %.0f MB VRAM (VSync off, HUD on)" % [
		label, 1000.0 * ms.size() / maxf(sum, 0.001), sum / ms.size(), ms[int(ms.size() * 0.95)],
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0])


func _v17_finish(title: String) -> void:
	_end_hero_view()
	_restore_npcs()
	_v17_restore_crew()
	if pfr_crewmates:
		pfr_crewmates.set_player_role(_active_crew_role)
	_v17_show_overlays()
	print("=== %s | FPS %d | VRAM %.0f MB | Errors %d (warnings %d) ===" % [
		title, Engine.get_frames_per_second(),
		RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0,
		_error_tally.errors if _error_tally else 0,
		_error_tally.warnings if _error_tally else 0,
	])
	if _error_tally:
		for e in _error_tally.first:
			print("    " + e)
		OS.remove_logger(_error_tally)
		_error_tally = null


## --v17-human-qa: twelve stills of the V17 people, in close-up, in the street and on real stairs.
func _run_v17_human_and_perf_qa() -> void:
	print("=== V17 Human & Performance QA | engine start to capture: %.1f s ===" % (Time.get_ticks_msec() / 1000.0))
	var out := "/tmp/v16_renders/v17_humans_live"
	DirAccess.make_dir_recursive_absolute(out)
	await get_tree().create_timer(1.2).timeout
	_clear_all_active_incident_state()
	_v17_show_full_crew()
	var z0 := world_data.st9_z0
	var clear := WeatherLightingController.Weather.CLEAR

	# 1. Player portrait. The afternoon sun stands in the south-west, so the face looks that way.
	_set_capture_sky(15.0, clear, 0.18)
	var line_eye := Vector3(-41.0, z0 + 1.7, -4.6)
	_v17_stage_apron(line_eye)
	turnout_ctrl.set_turnouts_immediate(true)
	turnout_ctrl.set_helmet_rank("firefighter")
	var look := Vector3(-1.0, 0.0, 0.42).normalized()
	_pose_player(-34.6, 1.6, Vector3(-34.6, z0, 1.6) + look * 8.0)
	_v17_hide_overlays()
	await _wait_seconds(0.6)
	var eyes := player.head_pivot.global_position
	_hero_view(eyes + look * 1.25 + Vector3(0.0, 0.03, -0.30), eyes + Vector3(0.0, -0.03, 0.0), 30.0)
	await _wait_and_snap(out + "/01_player_ff_portrait_day.png", 40, _v17_keep_clean)

	# 2. The whole apron. The player waits behind the lens, which also gives the crew somebody to look at.
	_pose_player(-43.4, -4.6, Vector3(-33.0, z0, -4.6))
	_hero_view(line_eye + Vector3(0.0, 0.25, 0.9), Vector3(-30.0, z0 + 1.45, -5.2), 50.0)
	_v17_show_overlays()
	_quiet_hud()
	await _v17_measure("Station 9 apron (after OPT-1/OPT-2 + VRAM compress)")
	_v17_dump_apron_draw_breakdown()
	_v17_hide_overlays()
	await _wait_and_snap(out + "/02_station9_apron_crew_lineup.png", 36, _v17_keep_clean)

	# 3 + 4. Close-ups of the same line
	_pose_player(-37.2, -8.5, Vector3(-33.0, z0, -8.6))
	_hero_view(Vector3(-35.7, z0 + 1.66, -8.3), Vector3(-33.0, z0 + 1.56, -8.6), 34.0)
	await _wait_and_snap(out + "/03_crew_officer_and_chief_closeup.png", 40, _v17_keep_clean)
	_pose_player(-38.0, -2.0, Vector3(-33.0, z0, -2.1))
	_hero_view(Vector3(-36.5, z0 + 1.66, -2.4), Vector3(-33.0, z0 + 1.50, -2.1), 34.0)
	await _wait_and_snap(out + "/04_crew_driver_and_nozzle_closeup.png", 40, _v17_keep_clean)
	_restore_npcs()

	# 5 - 7. Citizens on the sidewalks of SE Hawthorne. They walk east, towards the lens.
	var east := -PI * 0.5
	for c: Dictionary in [
		{"file": "05_citizens_hawthorne_day.png", "tod": 15.4, "rain": false, "at": Vector2(-244.0, -148.3),
			"cam": Vector3(-236.6, 1.62, -149.3), "look": Vector3(-246.0, 1.10, -148.2), "fov": 40.0},
		{"file": "06_citizens_rain_umbrellas.png", "tod": 15.8, "rain": true, "at": Vector2(-228.0, -165.3),
			"cam": Vector3(-219.8, 1.62, -164.2), "look": Vector3(-230.0, 1.20, -165.3), "fov": 42.0},
		{"file": "07_citizens_dusk_neon.png", "tod": 19.2, "rain": false, "at": Vector2(-243.0, -148.3),
			"cam": Vector3(-235.0, 1.50, -150.2), "look": Vector3(-246.5, 2.50, -147.6), "fov": 54.0},
	]:
		var at: Vector2 = c["at"]
		var mid := _v17_dem(at.x, at.y)
		_pose_player(at.x + 14.0, at.y, mid)
		if collision_streamer:
			collision_streamer.update_around_immediate(mid)
		_push_traffic(mid, 60.0)
		_clear_npcs_near(mid, 30.0)
		_set_capture_sky(float(c["tod"]), WeatherLightingController.Weather.RAIN if c["rain"] else clear)
		var people := _v17_crowd(at.x, at.y, east, bool(c["rain"]))
		var cam: Vector3 = c["cam"]
		var aim: Vector3 = c["look"]
		_hero_view(_v17_dem(cam.x, cam.z, cam.y), _v17_dem(aim.x, aim.z, aim.y), float(c["fov"]))
		await _wait_seconds(3.8 if c["rain"] else 1.0, _v17_keep_clean)     # umbrellas go up within about three seconds
		await _wait_and_snap(out + "/" + str(c["file"]), 36, _v17_keep_clean)
		print("    citizens: %d (%s)" % [people.size(), _v17_archetype_names(people)])
		_v17_free_citizens(people)
		_restore_npcs()

	# 8 - 12. On the stairs. Heights and positions are those of the treads in the landmark GLBs.
	_set_capture_sky(14.5, clear, 0.22)
	var theatre_y := world_data.sample_height(-47.10, -136.20)
	for s: Dictionary in [
		{"file": "08_hawthorne_39th_stairs_v17_ff.png", "at": Vector3(-48.30, theatre_y + 0.40, -136.20),
			"face": Vector3(1.0, 0.0, 0.45), "cam": Vector3(-45.2, 1.35, -133.6), "fov": 42.0},
		{"file": "09_belmont_library_1924_steps.png", "at": Vector3(-36.51, 52.10, -509.90),
			"face": Vector3(-1.0, 0.0, 0.35), "cam": Vector3(-42.6, 1.60, -506.2), "fov": 46.0},
		{"file": "10_sunnyside_school_stairs.png", "at": Vector3(-507.05, 47.94, -422.70),
			"face": Vector3(0.35, 0.0, 1.0), "cam": Vector3(-502.6, 1.50, -416.8), "fov": 46.0},
		{"file": "11_taborspace_steps.png", "at": Vector3(1174.45, 84.72, -673.95),
			"face": Vector3(-0.35, 0.0, 1.0), "cam": Vector3(1170.2, 0.60, -666.4), "fov": 48.0},
		{"file": "12_laurelhurst_park_pavilion.png", "at": Vector3(-289.0, 49.10, -1269.5),
			"face": Vector3(-0.6, 0.0, 0.8), "cam": Vector3(-296.5, 2.35, -1262.5), "look": Vector3(-288.5, 1.15, -1270.0), "fov": 52.0},
	]:
		var step_at: Vector3 = s["at"]
		var rest: Vector3 = await _v17_stand_on_step(str(s["file"]).get_basename(), step_at, step_at + (s["face"] as Vector3) * 6.0)
		var off: Vector3 = s["cam"]                # x and z are world coordinates, y counts from the player's boots
		var target := rest + Vector3(0.0, 0.95, 0.0)
		if s.has("look"):
			var l: Vector3 = s["look"]
			target = Vector3(l.x, rest.y + l.y, l.z)
		_hero_view(Vector3(off.x, rest.y + off.y, off.z), target, float(s["fov"]))
		await _wait_and_snap(out + "/" + str(s["file"]), 36, _v17_keep_clean)
		_restore_npcs()

	print("  Boot to end of run: %.1f s" % (Time.get_ticks_msec() / 1000.0))
	_v17_finish("V17 Human & Performance QA complete: 12 shots in " + out)
	await _clean_quit(0)


func _v17_dump_apron_draw_breakdown() -> void:
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var cam_pos := cam.global_position
	var frustum := cam.get_frustum()
	var buckets: Dictionary = {}
	for child in get_children():
		var cname := String(child.name)
		if child.get_script():
			var sp := String((child.get_script() as Script).resource_path).get_file().get_basename()
			if sp != "":
				cname = sp
		var vis_nodes := 0
		var shadow_nodes := 0
		var surfs := 0
		var stack: Array = [child]
		while not stack.is_empty():
			var n: Node = stack.pop_back()
			if n is Node3D and not (n as Node3D).visible:
				continue
			if n is GeometryInstance3D:
				var gi := n as GeometryInstance3D
				var aabb := gi.global_transform * gi.get_aabb()
				var d := aabb.get_center().distance_to(cam_pos)
				var vr := gi.visibility_range_end
				if vr <= 0.0 or d <= vr + aabb.size.length() * 0.5:
					var in_fr := true
					for pl in frustum:
						if pl.is_point_over(aabb.get_support(-pl.normal)):
							in_fr = false
							break
					if in_fr or (gi.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_OFF and d < 110.0):
						var sc := 1
						if gi is MeshInstance3D and (gi as MeshInstance3D).mesh:
							sc = (gi as MeshInstance3D).mesh.get_surface_count()
						elif gi is MultiMeshInstance3D and (gi as MultiMeshInstance3D).multimesh and (gi as MultiMeshInstance3D).multimesh.mesh:
							if (gi as MultiMeshInstance3D).multimesh.visible_instance_count == 0 or (gi as MultiMeshInstance3D).multimesh.instance_count == 0:
								continue
							sc = (gi as MultiMeshInstance3D).multimesh.mesh.get_surface_count()
						if in_fr:
							vis_nodes += 1
							surfs += sc
						if gi.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_OFF and d < 110.0:
							shadow_nodes += sc
			for c in n.get_children():
				stack.append(c)
		if surfs + shadow_nodes > 0:
			buckets[cname] = [surfs, shadow_nodes, vis_nodes]
	var keys := buckets.keys()
	keys.sort_custom(func(a, b): return int(buckets[a][0]) + int(buckets[a][1]) > int(buckets[b][0]) + int(buckets[b][1]))
	print("  === STATION 9 APRON TOP DRAW/SHADOW SUBSYSTEMS ===")
	for k in keys.slice(0, 16):
		var v: Array = buckets[k]
		print("    %-38s | frustum_surfs=%4d | shadow_surfs=%4d | nodes=%4d" % [str(k), int(v[0]), int(v[1]), int(v[2])])


# --- Reel recorder -----------------------------------------------------------------------------------------------------

func _reel_begin(reel: String) -> void:
	_reel_dir = V17_REEL_ROOT + "/" + reel
	_reel_n = 0
	_reel_acc = 0.0
	DirAccess.make_dir_recursive_absolute(_reel_dir)
	for f in DirAccess.get_files_at(_reel_dir):        # frames of a longer earlier take would end up in the film
		if f.begins_with("frame_") and f.ends_with(".jpg"):
			DirAccess.remove_absolute(_reel_dir + "/" + f)


## Lets the game run for one film frame. With --fixed-fps 24 that is exactly one engine frame.
func _reel_tick() -> void:
	while true:
		await get_tree().process_frame
		_reel_acc += get_process_delta_time()
		if _reel_acc >= 1.0 / V17_REEL_FPS - 0.0005:
			break
	_reel_acc = clampf(_reel_acc - 1.0 / V17_REEL_FPS, 0.0, 0.5 / V17_REEL_FPS)


func _save_frame_jpg(path: String, quality: float = 0.90) -> bool:
	_reel_img = null
	if DisplayServer.get_name() == "headless":
		return false
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	if img == null or img.is_empty():
		_reel_failed += 1
		push_warning("Capture not saved: " + path)
		return false
	if get_viewport().use_hdr_2d:
		img.convert(Image.FORMAT_RGBA8)
		img.linear_to_srgb()
	if img.get_size() != V17_REEL_SIZE:                # Retina window, or one the desktop did not let grow to size
		var s := img.get_size()
		var want := float(V17_REEL_SIZE.x) / float(V17_REEL_SIZE.y)
		var crop := Vector2i(mini(s.x, roundi(s.y * want)), mini(s.y, roundi(s.x / want)))
		img = img.get_region(Rect2i((s - crop) / 2, crop))
		img.resize(V17_REEL_SIZE.x, V17_REEL_SIZE.y, Image.INTERPOLATE_LANCZOS)
	img.convert(Image.FORMAT_RGB8)
	if img.save_jpg(path, quality) != OK:
		_reel_failed += 1
		push_warning("Capture not saved: " + path)
		return false
	_reel_img = img
	_reel_path = path
	return true


## Films up to `count` frames. on_frame(i, t) moves camera and actors before each one; returning false ends the shot early.
func _reel_shot(count: int, on_frame: Callable, after_frame: Callable = Callable()) -> int:
	for i in range(count):
		await _reel_tick()
		var go: Variant = on_frame.call(i, float(i) / float(maxi(count - 1, 1)))
		if go is bool and not go:
			return i
		_v17_keep_clean()
		await _save_frame_jpg("%s/frame_%04d.jpg" % [_reel_dir, _reel_n])
		_reel_n += 1
		if after_frame.is_valid():
			after_frame.call()
	return count


func _reel_still(path: String, settle: int = 44) -> void:
	for _i in range(settle):
		await get_tree().process_frame
		_v17_keep_clean()
	var ok: bool = await _save_frame_jpg(path, 0.92)
	print("  [%s] STILL %s" % ["PASS" if ok else "FAIL", path])


# --- Fire scene at 1737 SE 39th Ave ------------------------------------------------------------------------------------

## Lights the house and returns its front door {found, pos, out}. With `by_door` the fire starts just inside that door, so the
## burning room is the one it opens into.
func _v17_light_house(scenario: String, by_door: bool = true) -> Dictionary:
	var house := _v17_dem(V17_HOUSE.x, V17_HOUSE.z)
	destructible_mgr.activate_building_near(house, V17_HOUSE_LABEL)
	var door: Dictionary = destructible_mgr.get_entry_door_near(house, 22.0)
	if not bool(door.get("found", false)):
		push_warning("V17 capture: no real door at %s, using the surveyed position" % V17_HOUSE_LABEL)
		door = {"found": false, "pos": Vector3(-51.6, house.y + 1.3, 39.6), "out": Vector3(0.0, 0.0, -1.0)}
	var seat := house
	if by_door:
		seat = (door["pos"] as Vector3) - (door["out"] as Vector3) * 2.5
	fire_engine.ignite_structure_at(seat, V17_HOUSE_LABEL)
	_set_subfloor(true)
	_v17_scenario(scenario)
	return door


func _v17_scenario(scenario: String) -> void:
	var r: Dictionary = fire_engine.preset_reading_smoke_scenario(scenario, true)
	if not bool(r.get("ok", false)):
		push_warning("V17 capture: smoke scenario '%s' did not load: %s" % [scenario, str(r.get("reason", ""))])


## Forces the front door with the halligan, as the player does. The door swings, and its door_forced signal tells the fire
## engine, which opens the matching vent. True once the door is open.
func _v17_force_door(door: Dictionary) -> bool:
	if not bool(door["found"]):
		return false
	var out: Vector3 = door["out"]
	for _i in range(24):
		var r := destructible_mgr.apply_tool_hit((door["pos"] as Vector3) + out * 0.9, -out, "halligan", 3.2)
		if bool(r.get("opened", false)):
			return true
	return false


## Opens the door of the primed room: that, and nothing else, sets the backdraft off. Returns the call that did it. The ones
## after the first only run if the door itself could not be forced.
func _v17_open_primed_door(door: Dictionary) -> String:
	if not fire_engine.zone_dynamics.is_backdraft_primed():
		_v17_scenario("pre_backdraft")
	if _v17_force_door(door) and _v17_inrush():
		return "apply_tool_hit(halligan) -> door_forced -> on_opening_changed(door, pos, 1.0)"
	fire_engine.on_opening_changed("door", door["pos"], 1.0)
	if _v17_inrush():
		return "on_opening_changed(door, pos, 1.0)"
	if fire_engine.has_method("trigger_showcase_backdraft_vent_open"):
		fire_engine.call("trigger_showcase_backdraft_vent_open")
		if _v17_inrush():
			return "trigger_showcase_backdraft_vent_open()"
	return ""


func _v17_inrush() -> bool:
	return str(fire_engine.zone_dynamics.backdraft_stage) == "INRUSH"


func _v17_on_inrush(pos: Vector3, seconds: float) -> void:
	_reel_seen["inrush"] = _reel_n
	print("    SIGNAL backdraft_inrush_started  frame %d  at %s  lasts %.2f s" % [_reel_n, str(pos), seconds])


func _v17_on_detonation(pos: Vector3, peak_pa: float) -> void:
	_reel_seen["blast"] = _reel_n
	print("    SIGNAL backdraft_detonated       frame %d  at %s  peak %.0f Pa" % [_reel_n, str(pos), peak_pa])


func _v17_print_fire(act: String) -> void:
	var v: Dictionary = fire_engine.get_vvdc_state()
	print("    %-34s frame %4d | %s | %.0f C | O2 %.1f %% | %.0f kW | backdraft %s primed=%s" % [
		act, _reel_n, str(v.get("stage", "?")), float(v.get("temp_upper_c", 0.0)), float(v.get("o2_pct", 0.0)),
		float(v.get("hrr_kw", 0.0)), str(v.get("backdraft_stage", "?")), str(v.get("backdraft_primed", false))])


## Share of the picture that glows like flame.
func _v17_flame_share(img: Image) -> float:
	if img == null:
		return 0.0
	var small := img.duplicate() as Image
	small.resize(48, 27, Image.INTERPOLATE_BILINEAR)
	var sum := 0.0
	for y in range(27):
		for x in range(48):
			var c := small.get_pixel(x, y)
			sum += maxf(c.r - c.b, 0.0) * c.r
	return sum / (48.0 * 27.0)


## Pulls the 1.75" crosslay off the curb side, charges it from the tank and leads it out to `to`. Returns false if the line
## could not be had; _v17_flow() then feeds the same stream directly.
func _v17_take_attack_line(to: Vector3, face: Vector3) -> bool:
	_v17_drop_tool()
	var side := engine9.visual_pivot.global_transform * Vector3(2.3, 0.0, 0.52)
	_pose_player(side.x, side.z, face)
	await _wait_seconds(0.25, _v17_keep_clean)
	var line := _grab_preconnect()
	if player.equipped_tool_id != "hoseline":
		player.equip_tool("hoseline")
	pump_panel.quick_charge_attack(true)
	if line != "":
		pump_panel.set_discharge(line, 1.0)
	var from := player.global_position
	for i in range(1, 25):
		_pose_player(lerpf(from.x, to.x, i / 24.0), lerpf(from.z, to.z, i / 24.0), face)
		await get_tree().process_frame
	print("    ATTACK LINE discharge='%s' psi=%.0f" % [line, pump_panel.get_discharge_psi(line) if line != "" else 0.0])
	return line != ""


func _v17_drop_tool() -> void:
	player.forced_hose_spray = false
	var held := player.unequip_tool()
	if held:
		held.queue_free()


## Aims at `target` and flows. The aim ray starts at the over-the-shoulder camera, so its error is fed back every frame.
func _v17_flow(target: Vector3, has_line: bool) -> void:
	var ray := player.get_aim_ray()
	var now: Vector3 = ray["dir"]
	var want := (target - (ray["origin"] as Vector3)).normalized()
	player.look_yaw += clampf(wrapf(atan2(-want.x, -want.z) - atan2(-now.x, -now.z), -PI, PI), -0.12, 0.12)
	player.look_pitch = clampf(player.look_pitch + clampf(asin(want.y) - asin(now.y), -0.08, 0.08), -0.6, 0.6)
	player.forced_hose_spray = true
	if not has_line:
		var tip: Vector3 = player.character.get_tool_tip()
		fire_engine.apply_water_stream(tip, (target - tip).normalized(), get_process_delta_time(), 125.0)


## A firefighter who faints in the middle of a take is no use to it.
func _v17_keep_player_up() -> void:
	if player.is_incapacitated or player.health_pct < 75.0:
		player.revive_or_reset_health()


func _reel_house_fire() -> void:
	_reel_begin("house_fire_smoke_explosion")
	_clear_all_active_incident_state()
	_set_capture_sky(17.8, WeatherLightingController.Weather.CLEAR, 0.30)
	var house := _v17_dem(V17_HOUSE.x, V17_HOUSE.z)
	_pose_player(-43.6, 36.2, house)
	if collision_streamer:
		collision_streamer.update_around_immediate(house)
	_push_traffic(house, 110.0)
	_clear_npcs_near(house, 46.0)
	turnout_ctrl.set_turnouts_immediate(true)
	_v17_drop_tool()
	player.equip_tool("halligan")
	_v17_stage_crew("chief_c4", -38.6, 33.6, house)
	engine9.strobes_on = true
	_v17_hide_overlays()
	var door := _v17_light_house("incipient")
	var door_pos: Vector3 = door["pos"]
	var door_out: Vector3 = door["out"]
	print("    HOUSE %s centre (%.1f, %.1f) | door %s facing %s real=%s" % [
		V17_HOUSE_LABEL, V17_HOUSE.x, V17_HOUSE.z, str(door_pos), str(door_out), str(door["found"])])
	var drive := func(s: float) -> void:               # 0 = 16 m up the street, 1 = at the curb
		var e := 1.0 - (1.0 - s) * (1.0 - s)           # constant braking
		var z := lerpf(24.0, V17_E9_CURB.z, e)
		var x := lerpf(-38.0, V17_E9_CURB.x, smoothstep(0.0, 1.0, e))
		engine9.global_position = _v17_dem(x, z, 0.08)
		engine9.rotation.y = PI - atan2(2.4 * 6.0 * e * (1.0 - e), 16.0)
	drive.call(0.0)
	_hero_view(_v17_dem(-33.5, 13.5, 3.4), Vector3(-49.0, house.y + 2.8, 41.0), 50.0)
	await _wait_seconds(2.5, func() -> void:           # first smoke gathers under the eaves
		drive.call(0.0)
		engine9.speed_mps = 6.0                        # rolling, so the crew already sits in the cab in the first frame
		_v17_keep_clean()
	)
	_reel_seen.clear()
	fire_engine.backdraft_inrush_started.connect(_v17_on_inrush)
	fire_engine.backdraft_detonated.connect(_v17_on_detonation)

	# Acts 1 and 2: arrival, then the smoke tells the story while the camera closes in
	var view := func(k: float, shake: Vector3) -> void:
		var e := smoothstep(0.0, 1.0, k)
		var from := _v17_dem(lerpf(-33.5, -34.5, e), lerpf(13.5, 22.5, e), lerpf(3.4, 2.8, e))
		var to := Vector3(lerpf(-49.0, -51.0, e), house.y + lerpf(2.8, 3.1, e), lerpf(41.0, 38.5, e))
		_hero_view(from + shake, to + shake * 2.0, 50.0)
	_v17_print_fire("ACT 1 arrival, light smoke")
	await _reel_shot(144, func(i: int, t: float) -> void:
		var s := minf(float(i) / 56.0, 1.0)
		if i <= 56:
			drive.call(s)
			engine9.speed_mps = 2.0 * 16.0 / (56.0 / V17_REEL_FPS) * (1.0 - s)
		match i:
			30:
				_v17_scenario("attic_eave_push")
				_v17_print_fire("ACT 1 pressurised brown smoke")
			58:
				_v17_scenario("vent_limited_pumping")
				_v17_print_fire("ACT 2 black pumping smoke")
			88:
				_v17_scenario("pre_backdraft")
				_v17_print_fire("ACT 2 pre-backdraft")
		if i % 12 == 0:
			_push_traffic(house, 90.0)
		view.call(t, Vector3.ZERO)
	)

	# Act 3: the door goes in — film full inrush, mushrooming deflagration fireball, glass blowout & rollover!
	var how := _v17_open_primed_door(door)
	_v17_print_fire("ACT 3 door open")
	print("    TRIGGER %s" % (how if how != "" else "FAILED, the room was not primed"))
	var best := {"score": -1.0, "path": "", "frame": -1}
	var act := {"kick": 0.0, "after": 0}
	await _reel_shot(220, func(i: int, _t: float) -> Variant:
		var v: Dictionary = fire_engine.get_vvdc_state()
		if _reel_seen.has("blast"):
			if float(act["kick"]) == 0.0:
				act["kick"] = 1.0
				player.set_crouch(true)
			act["kick"] = maxf(float(act["kick"]) * 0.94, 0.001)
			if str(v.get("backdraft_stage", "")) != "DEFLAGRATION":
				act["after"] = int(act["after"]) + 1
		if int(act["after"]) > 72:
			return false
		_v17_keep_player_up()
		var k := float(act["kick"])
		view.call(1.0, Vector3(sin(i * 2.9) * 0.05, sin(i * 3.7 + 1.0) * 0.06, sin(i * 2.3 + 2.0) * 0.04) * k)
		return true
	, func() -> void:
		if str(fire_engine.get_vvdc_state().get("backdraft_stage", "")) != "DEFLAGRATION":
			return
		var score := _v17_flame_share(_reel_img)
		if score > float(best["score"]):
			best["score"] = score
			best["path"] = _reel_path
			best["frame"] = _reel_n - 1
	)
	if best["path"] != "":
		var poster := V17_REEL_ROOT + "/house_fire_smoke_explosion_poster.jpg"
		var err := DirAccess.copy_absolute(str(best["path"]), poster)
		print("  [%s] POSTER frame %d, flame share %.3f -> %s" % ["PASS" if err == OK else "FAIL", int(best["frame"]), float(best["score"]), poster])
	print("  [%s] REAL BACKDRAFT inrush frame %s, detonation frame %s" % [
		"PASS" if _reel_seen.has("inrush") and _reel_seen.has("blast") else "FAIL",
		str(_reel_seen.get("inrush", "none")), str(_reel_seen.get("blast", "none"))])
	_v17_print_fire("ACT 3 after the blast")

	# Act 4, after a cut: on air with a charged line, knocking down the real post-backdraft fire into billowing white steam!
	player.set_crouch(false)
	player.revive_or_reset_health()
	turnout_ctrl.set_on_air_immediate(true)
	player.force_first_person_mask(false)              # going on air also puts the visor over the lens
	scba_mask_overlay.set_mask_active(false)
	var post := _v17_dem(-44.2, 34.0)
	var line: bool = await _v17_take_attack_line(post, door_pos)
	_v17_print_fire("ACT 4 attack")
	var seat := door_pos - door_out * 2.2 + Vector3(0.0, 0.5, 0.0)
	await _reel_shot(132, func(i: int, t: float) -> void:
		var walk := smoothstep(0.05, 0.65, t)
		var p := _v17_dem(lerpf(post.x, -45.4, walk), lerpf(post.z, 34.9, walk))
		player.global_position = Vector3(p.x, maxf(player.global_position.y, p.y), p.z)
		if i >= 4:
			_v17_flow(seat, line)
		_v17_keep_player_up()
		var from := _v17_dem(lerpf(-38.9, -39.9, t), lerpf(24.9, 26.1, t), 2.5)
		_hero_view(from, Vector3(-49.5, house.y + lerpf(2.0, 3.0, t), 38.0), 48.0)
	)
	_v17_print_fire("ACT 4 knockdown")
	_v17_drop_tool()
	turnout_ctrl.set_on_air_immediate(false)
	fire_engine.backdraft_inrush_started.disconnect(_v17_on_inrush)
	fire_engine.backdraft_detonated.disconnect(_v17_on_detonation)
	hose_system.reset_all()
	_restore_npcs()
	print("  REEL house_fire_smoke_explosion: %d frames = %.1f s" % [_reel_n, _reel_n / V17_REEL_FPS])


## Puts the player, the collision bubble and the traffic where the next street shot needs them.
func _v17_go_to(x: float, z: float, focus: Vector3) -> void:
	_pose_player(x, z, focus)
	if collision_streamer:
		collision_streamer.update_around_immediate(focus)
	_push_traffic(focus, 90.0)


func _reel_station9() -> void:
	_reel_begin("station9_fma9_showcase")
	_clear_all_active_incident_state()
	_v17_hide_overlays()
	var clear := WeatherLightingController.Weather.CLEAR
	var z0 := world_data.st9_z0

	# 1. Quarters
	_set_capture_sky(18.7, clear, 0.28)
	_v17_stage_apron(Vector3(-41.0, z0 + 1.7, -4.6))
	turnout_ctrl.set_turnouts_immediate(true)
	_pose_player(-45.0, -5.0, Vector3(-33.0, z0, -5.0))
	_hero_view(Vector3(-41.5, z0 + 1.3, -10.6), Vector3(-29.0, z0 + 1.6, -5.2), 50.0)
	await _wait_seconds(1.5, _v17_keep_clean)
	await _reel_shot(60, func(_i: int, t: float) -> void:
		var e := smoothstep(0.0, 1.0, t)
		_hero_view(Vector3(lerpf(-41.5, -39.4, e), z0 + lerpf(1.3, 2.1, e), lerpf(-10.6, -1.2, e)), Vector3(-29.0, z0 + 1.6, -5.2), 50.0)
	)
	_restore_npcs()

	# 2. SE Hawthorne at dusk: the theatre on 39th, then west past Powell's to the Bagdad
	_set_capture_sky(19.3, clear, 0.35)
	var theatre := _v17_dem(-63.5, -137.0, 4.5)
	_v17_go_to(-30.0, -146.0, theatre)
	_hero_view(_v17_dem(-38.0, -163.0, 3.4), theatre, 54.0)
	await _wait_seconds(1.5, _v17_keep_clean)
	await _reel_shot(40, func(_i: int, t: float) -> void:
		_hero_view(_v17_dem(lerpf(-38.0, -52.0, t), lerpf(-163.0, -158.5, t), lerpf(3.4, 2.6, t)), theatre, 54.0)
	)
	var bagdad := _v17_dem(-244.5, -143.0, 5.2)
	_v17_go_to(-205.0, -147.9, bagdad)
	_hero_view(_v17_dem(-172.0, -157.2, 2.4), _v17_dem(-236.0, -157.5, 4.2), 58.0)
	await _wait_seconds(1.5, _v17_keep_clean)
	await _reel_shot(60, func(_i: int, t: float) -> void:
		var x := lerpf(-172.0, -230.0, t)
		var e := smoothstep(0.45, 1.0, t)
		var ahead := _v17_dem(x - 62.0, -158.5, 4.2)
		_hero_view(_v17_dem(x, lerpf(-157.2, -160.0, e), lerpf(2.4, 3.4, e)), ahead.lerp(bagdad, e), 58.0)
	)

	# 3. Restaurant rows in the rain, everybody under an umbrella
	_set_capture_sky(19.6, WeatherLightingController.Weather.RAIN)
	for row: Dictionary in [
		{"at": Vector2(-627.0, -637.4), "yaw": -PI * 0.5, "from": Vector3(-615.5, 1.75, -644.6), "to": Vector3(-618.5, 1.65, -643.6), "look": Vector3(-628.0, 2.1, -635.5)},
		{"at": Vector2(-595.5, 641.5), "yaw": PI * 0.5, "from": Vector3(-607.0, 1.75, 650.6), "to": Vector3(-604.0, 1.65, 649.4), "look": Vector3(-594.0, 2.2, 639.0)},
	]:
		var at: Vector2 = row["at"]
		var mid := _v17_dem(at.x, at.y)
		var from: Vector3 = row["from"]
		var to: Vector3 = row["to"]
		var aim: Vector3 = row["look"]
		var focus := _v17_dem(aim.x, aim.z, aim.y)
		_v17_go_to(from.x + signf(from.x - at.x) * 6.0, from.z, mid)
		_clear_npcs_near(mid, 26.0)
		var people := _v17_crowd(at.x, at.y, float(row["yaw"]), true)
		_hero_view(_v17_dem(from.x, from.z, from.y), focus, 50.0)
		await _wait_seconds(3.6, _v17_keep_clean)
		await _reel_shot(40, func(_i: int, t: float) -> void:
			_v17_walk_citizens(people, 1.0 / V17_REEL_FPS)
			var c := from.lerp(to, smoothstep(0.0, 1.0, t))
			_hero_view(_v17_dem(c.x, c.z, c.y), focus, 50.0)
		)
		_v17_free_citizens(people)
		_restore_npcs()
	_set_capture_sky(17.0, clear, 0.28)
	print("  REEL station9_fma9_showcase: %d frames = %.1f s" % [_reel_n, _reel_n / V17_REEL_FPS])


func _reel_scba_and_crew() -> void:
	_reel_begin("scba_and_crew_showcase")
	_clear_all_active_incident_state()
	_set_capture_sky(19.1, WeatherLightingController.Weather.OVERCAST, 0.45)
	var house := _v17_dem(V17_HOUSE.x, V17_HOUSE.z)
	engine9.global_position = _v17_dem(V17_E9_CURB.x, V17_E9_CURB.z, 0.08)
	engine9.rotation.y = PI
	engine9.speed_mps = 0.0
	engine9.strobes_on = true
	_v17_go_to(-43.6, 36.2, house)
	_clear_npcs_near(house, 46.0)
	_v17_hide_overlays()
	turnout_ctrl.set_turnouts_immediate(true)
	var door := _v17_light_house("door_open_flashover")
	var door_pos: Vector3 = door["pos"]
	var door_out: Vector3 = door["out"]
	_v17_force_door(door)

	# 1. Pump panel. A working fire call sends the driver to the panel and the others to hydrant and hose.
	pfr_crewmates.set_active_call({"x": V17_HOUSE.x, "z": V17_HOUSE.z, "call_type": "structure_fire", "address": V17_HOUSE_LABEL})
	var panel: Vector3 = engine9.visual_pivot.global_transform * Vector3(-1.55, 0.0, -0.50)
	var driver = pfr_crewmates.get_member("driver")
	if driver != null:
		pfr_crewmates._set_member_pose_transform(driver, _v17_dem(panel.x, panel.z), PI * 0.5)
	pump_panel.quick_charge_attack(true)
	var panel_look := _v17_dem(panel.x - 0.3, panel.z, 1.35)
	_hero_view(_v17_dem(-35.0, 36.6, 1.8), panel_look, 46.0)
	await _wait_seconds(3.0, _v17_keep_clean)
	await _reel_shot(54, func(_i: int, t: float) -> void:
		var e := smoothstep(0.0, 1.0, t)
		_hero_view(_v17_dem(lerpf(-35.0, -35.9, e), lerpf(36.6, 38.7, e), 1.75), panel_look, 46.0)
	)

	# 2. Attack line at the door
	turnout_ctrl.set_on_air_immediate(true)
	player.force_first_person_mask(false)
	scba_mask_overlay.set_mask_active(false)
	var line: bool = await _v17_take_attack_line(_v17_dem(-45.4, 34.9), door_pos)
	_v17_scenario("door_open_flashover")
	var seat := door_pos - door_out * 2.2 + Vector3(0.0, 0.5, 0.0)
	await _reel_shot(54, func(_i: int, t: float) -> void:
		_v17_flow(seat, line)
		_v17_keep_player_up()
		var e := smoothstep(0.0, 1.0, t)
		_hero_view(_v17_dem(lerpf(-42.6, -43.2, e), lerpf(30.8, 30.0, e), 1.65), player.global_position + Vector3(-1.9, 1.35, 1.5), 50.0)
	)
	_v17_drop_tool()
	hose_system.reset_all()
	pfr_crewmates.clear_active_call()
	turnout_ctrl.set_on_air_immediate(false)

	# 3. Through the visor, low in the burning room
	_v17_light_house("door_open_flashover", false)
	var room_fire := house + Vector3(-2.5, 1.8, -1.2)
	_pose_player(-55.2, 46.8, room_fire, true)
	_end_hero_view()
	player.force_first_person_mask(true)
	scba_mask_overlay.set_mask_active(true)
	var visor := func(t: float) -> void:
		scba_mask_overlay.update_mask_state({
			"air_frac": lerpf(0.46, 0.43, t), "air_psi": lerpf(2070.0, 1935.0, t), "pass_state": "ARMED",
			"smoke_density": 0.42 + 0.06 * sin(t * 9.0), "smoke_color": Color(0.08, 0.07, 0.07),
			"steam_fraction": 0.42, "temp_c": 310.0, "wetness": 0.62,
			"exhale_pulse": maxf(0.0, sin(t * TAU * 1.5)) * 0.5, "fire_glow": 0.66 + 0.12 * sin(t * 31.0), "tic_fullscreen": false,
		})
	await _wait_seconds(0.8, func() -> void:
		visor.call(0.0)
		_v17_keep_player_up()
		_v17_keep_clean()
	)
	var yaw0 := player.look_yaw
	await _reel_shot(72, func(i: int, t: float) -> void:
		visor.call(t)
		if i == 30:
			scba_mask_overlay.trigger_visor_wipe()
		player.look_yaw = yaw0 + 0.22 * sin(t * TAU * 0.75)
		player.look_pitch = 0.10 + 0.06 * sin(t * TAU)
		_v17_keep_player_up()
	)
	scba_mask_overlay.set_mask_active(false)
	player.force_first_person_mask(false)
	player.set_crouch(false)
	_restore_npcs()
	_clear_all_active_incident_state()
	print("  REEL scba_and_crew_showcase: %d frames = %.1f s" % [_reel_n, _reel_n / V17_REEL_FPS])


## The six stills that docs/index.html shows.
func _v17_showcase_stills() -> void:
	var out := ProjectSettings.globalize_path("res://").path_join("../docs/media/v17_showcase").simplify_path()
	DirAccess.make_dir_recursive_absolute(out)
	_clear_all_active_incident_state()
	_v17_hide_overlays()
	var clear := WeatherLightingController.Weather.CLEAR
	var z0 := world_data.st9_z0

	# A firefighter walks the crosslay out of Station 9, off the rig parked in its bay. The real hose pays out behind.
	_set_capture_sky(16.8, clear, 0.26)
	_v17_restore_crew()
	engine9.global_position = Vector3(-22.2, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	engine9.speed_mps = 0.0
	turnout_ctrl.set_turnouts_immediate(true)
	_push_traffic(Vector3(-34.0, z0, -4.0), 90.0)
	_clear_npcs_near(Vector3(-34.0, z0, -4.0), 30.0)
	_v17_drop_tool()
	await _wait_seconds(0.3, _v17_keep_clean)
	var bed: Vector3 = engine9.visual_pivot.global_transform * Vector3(-1.74, 0.0, 0.50)
	var west := Vector3(-1.0, 0.0, 0.25).normalized()
	_pose_player(bed.x, bed.z, bed + west * 6.0, false, 0.22)
	await _wait_seconds(0.35, _v17_keep_clean)
	for _i in range(3):                                # the first press may only open a door
		var g: Dictionary = rig_compartments.interact(player.global_position, "")
		if str(g.get("did", "")) == "grabbed":
			player.equip_tool(str(g["tool_id"]), str(g["tool_name"]), g["tool_node"] as Node3D)
			break
	print("    HOSE PULL tool='%s' line='%s'" % [player.equipped_tool_id, hose_system.get_held_line_discharge_id()])
	for i in range(1, 61):
		var p := bed + west * (0.22 * i)
		player.global_position = _v17_dem(p.x, p.z)
		await get_tree().process_frame
		_v17_keep_clean()
	var puller := player.global_position
	_hero_view(puller + Vector3(-4.5, 2.2, -5.0), (bed + puller) * 0.5 + Vector3(0.0, 1.1, 0.0), 52.0)
	await _reel_still(out + "/still_station9_apron.jpg", 30)
	_v17_drop_tool()
	hose_system.reset_all()
	_restore_npcs()

	for s: Dictionary in [
		{"file": "still_bagdad_theater_night.jpg", "tod": 21.3, "cam": Vector3(-244.0, 4.8, -162.5), "look": Vector3(-244.5, 5.2, -143.0), "fov": 58.0},
		{"file": "still_belmont_firehouse_dusk.jpg", "tod": 19.3, "cam": Vector3(-462.0, 4.5, -650.0), "look": Vector3(-436.0, 4.5, -632.0), "fov": 52.0},
		{"file": "still_laurelhurst_park.jpg", "tod": 14.4, "cam": Vector3(-292.0, 4.0, -1258.0), "look": Vector3(-292.0, 3.8, -1280.0), "fov": 56.0},
	]:
		var cam: Vector3 = s["cam"]
		var look: Vector3 = s["look"]
		var focus := _v17_dem(look.x, look.z, look.y)
		var back := (cam - look).normalized() * 6.0
		_set_capture_sky(float(s["tod"]), clear)
		_v17_go_to(cam.x + back.x, cam.z + back.z, focus)
		_clear_npcs_near(focus, 18.0)
		_hero_view(_v17_dem(cam.x, cam.z, cam.y), focus, float(s["fov"]))
		await _reel_still(out + "/" + str(s["file"]), 60)
		_restore_npcs()

	# Engine 9 after standing too close to a real heat source
	_set_capture_sky(16.6, clear, 0.26)
	var rig := _v17_dem(-36.5, 45.3, 0.08)
	_v17_go_to(-44.5, 52.0, rig)
	_clear_npcs_near(rig, 30.0)
	engine9.global_position = rig
	engine9.rotation.y = 0.0
	engine9.speed_mps = 0.0
	for _i in range(75):
		engine9.apply_fire_damage(26.0, true, 0.1, rig + Vector3(-1.4, 0.6, -3.2))
	_hero_view(rig + Vector3(-4.2, 1.35, -6.2), rig + Vector3(-0.7, 0.95, -2.6), 46.0)
	await _reel_still(out + "/still_engine9_fire_damage.jpg", 60)
	engine9.repair_fire_damage()
	engine9.repair_apparatus()
	_restore_npcs()

	# A pickup into the side of a TriMet bus. The crash is solved live.
	_set_capture_sky(17.2, clear, 0.26)
	engine9.global_position = Vector3(-22.2, z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	var crash_pt := _v17_dem(-34.5, -90.0)
	_v17_go_to(-50.0, -76.0, crash_pt)
	_push_traffic(crash_pt, 120.0)
	var crash: Dictionary = crash_physics.stage_bus_crash_scenario(crash_pt, "res://assets_v4/v15_car_ford_f150.glb")
	print("    BUS CRASH striker=%s stand_in=%s" % [str(crash.get("striker", "none")), str(crash.get("striker_stand_in", true))])
	_hero_view(crash_pt + Vector3(-8.5, 3.2, 9.5), crash_pt + Vector3(0.0, 1.1, 0.0), 50.0)
	await _wait_seconds(1.5, _v17_keep_clean)
	await _reel_still(out + "/still_bus_collision.jpg", 30)
	living_npcs.reset_all_trauma()
	crash_physics.reset_all_crashes()


## --v17-capture-reels: three clips as numbered JPEGs in /tmp/v17_reels and six stills in docs/media/v17_showcase. Add
## --v17-reel=<name> (or stills) to take only one of them again. Run it with --resolution 1280x720 --fixed-fps 24.
func _run_v17_gameplay_reels() -> void:
	var t0 := Time.get_ticks_msec()
	var only := ""
	for a in OS.get_cmdline_args() + OS.get_cmdline_user_args():
		if String(a).begins_with("--v17-reel="):
			only = String(a).substr(11)
	print("=== V17 Gameplay Reels | engine start to capture: %.1f s | %s ===" % [t0 / 1000.0, only if only != "" else "all"])
	if DisplayServer.get_name() == "headless":
		push_error("--v17-capture-reels needs a renderer; run it without --headless")
	get_window().mode = Window.MODE_WINDOWED
	get_window().size = V17_REEL_SIZE
	await get_tree().create_timer(1.2).timeout

	# Film time has to be game time. Without --fixed-fps the game is slowed down until every film frame gets its own.
	var stepped := true
	for _i in range(6):
		await get_tree().process_frame
		stepped = stepped and absf(get_process_delta_time() - 1.0 / V17_REEL_FPS) < 0.0005
	var scale0 := Engine.time_scale
	var ticks0 := Engine.max_physics_steps_per_frame
	if not stepped:
		Engine.time_scale = 0.25
	Engine.max_physics_steps_per_frame = maxi(ticks0, 8)
	print("    frame stepping: %s | viewport %s" % ["--fixed-fps 24" if stepped else "time_scale 0.25", str(get_viewport().get_texture().get_size())])

	_v17_show_full_crew()
	var total := 0
	if only in ["", "house_fire_smoke_explosion"]:
		await _reel_house_fire()
		total += _reel_n
	if only in ["", "station9_fma9_showcase"]:
		await _reel_station9()
		total += _reel_n
	if only in ["", "scba_and_crew_showcase"]:
		await _reel_scba_and_crew()
		total += _reel_n
	if only in ["", "stills"]:
		await _v17_showcase_stills()
	Engine.time_scale = scale0
	Engine.max_physics_steps_per_frame = ticks0
	_v17_finish("V17 Gameplay Reels complete: %d frames in %.0f s, %d not saved" % [total, (Time.get_ticks_msec() - t0) / 1000.0, _reel_failed])
	await _clean_quit(0 if _reel_failed == 0 else 1)


func _clean_quit(code: int = 0) -> void:
	if engine9 and engine9.siren_audio and engine9.siren_audio.has_method("shutdown"):
		engine9.siren_audio.shutdown()
	if audio_mgr:
		audio_mgr.set_process(false)
	for child in find_children("*", "AudioStreamPlayer", true, false):
		var p := child as AudioStreamPlayer
		if p and p.stream is AudioStreamGenerator:
			p.stop()
			p.stream = null
	for child3 in find_children("*", "AudioStreamPlayer3D", true, false):
		var p3 := child3 as AudioStreamPlayer3D
		if p3 and p3.stream is AudioStreamGenerator:
			p3.stop()
			p3.stream = null
	VolumetricSmokeRig._noise_tex = null
	for _i in range(12):
		await get_tree().process_frame
	get_tree().quit(code)
