extends Node3D
## PORTLAND FIRE STATION 9 & FMA 09 — V4 AAA SIMULATOR ORCHESTRATOR (Godot 4.8 Forward+ Metal)
## Ground-Up V4 Overhaul:
##   - Real Poly Haven 4K HDRI Skies + 12 Full 4-Map PBR Texture Sets (Brick, Wet Asphalt, Concrete, Siding, Oak, Shingles)
##   - Official PortlandMaps PBOT Sidewalks (681), ADA Curb Ramps (327), PBOT Cobra-Head Streetlights (851) & TriMet Stops
##   - 60 FPS GPU MultiMeshInstance3D: ~6,128 Realistic Alpha-Leaf-Card PNW Trees, 851 Streetlights & 320 3D Hydrants!
##   - Real 20K-Tri CC0 Models (ZERO tire/boot ground clipping): Pierce Fire Engine, TriMet #75 Bus, Tesla/Subaru/Sedan/SUV/Van,
##     Realistic Firefighters, Hanging Bunker Gear & Helmets inside Bay Lockers, Real Pedestrians & Cyclists!
##   - ZERO-CLIPPING PHYSICS: Clean explicit floors/walls/stair-ramp + separated collision layers + R = Instant Reset/Unstuck!

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var multimesh_world: MultiMeshWorldBuilder
var engine9: Engine9Controller
var player: PlayerController
var traffic_mgr: TrafficManager
var dispatch_mgr: DispatchManager
var hud: SimHUD

var world_root: Node3D
var bay1_door: Node3D
var bay1_open: bool = true
var bay1_base_y: float = 48.60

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
	print("=== Starting V4 AAA Portland Fire Station 9 & FMA 09 Simulator (Godot 4.8 Metal) ===")
	_capture_mode = "--capture-test" in OS.get_cmdline_user_args() or "--capture-test" in OS.get_cmdline_args()

	# 1. Load Runtime GIS / USGS DEM / OSM / Hydrants / BOEC Blocks / Dispatch Callouts
	world_data = WorldData.new()
	world_data.load_runtime("res://data/sim_runtime.json")
	bay1_base_y = world_data.st9_z0

	# 2. AAA HDRI Sky, Dynamic Weather, Wet Reflections & Pooled PBOT Streetlights
	weather_ctrl = WeatherLightingController.new()
	add_child(weather_ctrl)
	weather_ctrl.add_station9_practical_lights(world_data.st9_z0, world_data.chavez_x)

	# 3. Load PBR-Textured World, Official PBOT Sidewalks & Spatially Chunked Buildings
	world_root = Node3D.new()
	world_root.name = "Portland_FMA9_V4_World"
	add_child(world_root)
	_load_v4_pbr_world()

	# 4. 60 FPS GPU MultiMesh World (6,128 Alpha-Leaf-Card Trees, 851 PBOT Streetlights, 320 Real 3D Hydrants!)
	multimesh_world = MultiMeshWorldBuilder.new()
	add_child(multimesh_world)
	var v4_inst := multimesh_world.build_from_json("res://data/sim_v4_instances.json")
	for tn in multimesh_world.trees_nodes:
		nodes_trees.append(tn)
	if multimesh_world.hydrants_node:
		nodes_hydrants.append(multimesh_world.hydrants_node)
		multimesh_world.hydrants_node.visible = true   # Always show real 3D curb hydrants!
	weather_ctrl.set_pbot_streetlights(v4_inst.get("streetlights", []))

	# 5. Build ZERO-CLIPPING Clean Explicit Physics Colliders (Station 9 Floors/Walls/Stair Ramp + Clean Building Boxes!)
	_build_zero_clipping_physics(v4_inst.get("building_colliders", []))

	# 6. Populate Station 9 Bay Lockers, Hero Firefighters, Pedestrians, Bicycles, TriMet Shelter & Parked Real Cars!
	_populate_v4_hero_props_and_npcs()

	# 7. Interactive Bay 1 Overhead Glass Door
	_spawn_bay1_door()

	# 8. Spawn AAA Drivable Engine 9 (19,290-tri Pierce Exterior + Hollow Leather/Gauge/MDT Cockpit + Live Mirrors!)
	engine9 = Engine9Controller.new()
	engine9.world_data = world_data
	engine9.weather_ctrl = weather_ctrl
	engine9.position = Vector3(-22.2, world_data.st9_z0 + 0.08, -4.55)
	engine9.rotation.y = PI * 0.5
	add_child(engine9)

	# 9. Spawn Walkable 19,398-tri Player Firefighter on Station 9 Apron!
	player = PlayerController.new()
	player.world_data = world_data
	player.position = Vector3(-28.4, world_data.st9_z0 + 0.14, -7.8)
	player.look_yaw = deg_to_rad(-118.0)
	add_child(player)
	player.set_active(true)
	engine9.set_driven(false)

	# 10. Live Moving AI Real Traffic (TriMet #75 Bus, Tesla, Subaru, Sedan, SUV, Delivery Van & Real Cyclist!)
	traffic_mgr = TrafficManager.new()
	add_child(traffic_mgr)
	traffic_mgr.spawn_traffic(world_data, engine9)

	# 11. Emergency Dispatch Training Missions
	dispatch_mgr = DispatchManager.new()
	add_child(dispatch_mgr)
	dispatch_mgr.setup(world_data)

	# 12. Tactical HUD
	hud = SimHUD.new()
	add_child(hud)
	_wire_hud_signals()

	if _capture_mode:
		mouse_captured = false
		Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
		_run_v4_visual_verification()
	else:
		_set_mouse_capture(true)


func _load_glb_clean(path: String, parent: Node, vis_end: float = 0.0, layer_mask: int = 1, cast_sh: bool = true) -> Node3D:
	if not ResourceLoader.exists(path):
		push_warning("Missing V4 GLB: " + path)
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
			gi.visibility_range_end_margin = minf(vis_end * 0.15, 40.0)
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
		if "Isochrones" in nm or "Dispatch_Routes" in nm or "TargetHazards" in nm or "TrafficCalming" in nm:
			nodes_isochrones.append(n3)
			n3.visible = false
	for c in node.get_children():
		_collect_named_nodes(c)


func _load_v4_pbr_world() -> void:
	# 1. Poly Haven PBR-Textured Station 9 & Immediate Neighbors
	var hero := _load_glb_clean("res://assets_v4/station9_v4_pbr.glb", world_root, 0.0, 1)
	if hero: _collect_named_nodes(hero)

	# 2. 4km x 4km Terrain + Draped ESRI & 20cm/px Summer 2024 Ortho + Wet Cracked Asphalt Roads
	_load_glb_clean("res://assets_v4/terrain_roads_v4.glb", world_root, 0.0, 1)

	# 3. Official PortlandMaps PBOT Sidewalks (681) & ADA Curb Ramps (327)
	_load_glb_clean("res://assets_v4/pbot_sidewalks_v4.glb", world_root, 950.0, 1)

	# 4. 1,088 PBR-Textured Walk-In Core Buildings (420m radius) + Toggleable Shingled Roofs
	var b_in := _load_glb_clean("res://assets_v4/buildings_inner_v4.glb", world_root, 1100.0, 1)
	if b_in: _collect_named_nodes(b_in)
	var b_in_r := _load_glb_clean("res://assets_v4/buildings_inner_roofs_v4.glb", world_root, 1100.0, 1)
	if b_in_r: nodes_bldg_roofs.append(b_in_r)

	# 5. 16 Spatially Chunked Outer FMA 09 Buildings (Layer 8 = excluded from 220m mirrors + NO shadow pass -> HUGE FPS boost!)
	_load_glb_clean("res://assets_v4/buildings_outer_chunks_v4.glb", world_root, 2400.0, 8, false)
	var b_out_r := _load_glb_clean("res://assets_v4/buildings_outer_roofs_v4.glb", world_root, 2400.0, 8, false)
	if b_out_r: nodes_bldg_roofs.append(b_out_r)

	# 6. PBR Landmarks (1912 Belmont Firehouse, Mt. Tabor Gatehouses, Coe Circle)
	var land := _load_glb_clean("res://assets_v4/landmarks_v4.glb", world_root, 0.0, 1, true)
	if land: _collect_named_nodes(land)

	# 7. Tactical Overlays (Layer 8 = excluded from mirrors + NO shadows!)
	var tact := _load_glb_clean("res://assets_v4/tactical_v4.glb", world_root, 0.0, 8, false)
	if tact: _collect_named_nodes(tact)


func _add_box_col(body: StaticBody3D, pos: Vector3, size: Vector3, rot_deg: Vector3 = Vector3.ZERO) -> void:
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = size
	cs.shape = bx
	cs.position = pos
	cs.rotation_degrees = rot_deg
	body.add_child(cs)


func _build_zero_clipping_physics(bldg_colliders: Array) -> void:
	## Rock-solid, 100% NON-TRAPPING physics architecture:
	##   - Layer 1: Smooth flat Station 9 apron/floors + Floor 2 deck + smooth walkable Stair Ramp!
	##   - Layer 2: Clean solid Station 9 perimeter walls (with wide 4.4m Bay 1 openings!) + simple exterior building boxes!
	##   - ZERO overlapping terrain/road/ortho trimeshes!
	var z0 := world_data.st9_z0

	# --- LAYER 1: WALKABLE FLOORS & STAIR RAMP ---
	var floors := StaticBody3D.new()
	floors.name = "ZeroClip_Floors_Layer1"
	floors.collision_layer = 1
	floors.collision_mask = 0
	add_child(floors)

	# Wide flat concrete ground pad covering Station 9, apron, Chavez Blvd & immediate block (top = z0 + 0.08)
	_add_box_col(floors, Vector3(-12.0, z0 - 0.42, 0.0), Vector3(130.0, 1.0, 130.0))
	# Station 9 Floor 1 interior floor (top = z0 + 0.16)
	_add_box_col(floors, Vector3(-11.0, z0 - 0.34, -2.5), Vector3(30.0, 1.0, 24.0))
	# Station 9 Floor 2 interior crew quarters deck (top = z0 + 4.18, cut back cleanly for east staircase!)
	_add_box_col(floors, Vector3(-12.2, z0 + 4.08, 3.75), Vector3(26.2, 0.22, 8.9))
	_add_box_col(floors, Vector3(1.9, z0 + 4.08, 5.2), Vector3(2.5, 0.22, 6.0))
	# Smooth invisible walkable Stair Ramp bridging Floor 1 (X=-0.5) -> Floor 2 (X=+2.8) at Z=+0.2!
	_add_box_col(floors, Vector3(1.2, z0 + 2.15, 0.2), Vector3(5.2, 0.20, 1.4), Vector3(0.0, 0.0, 48.0))

	# --- LAYER 2: CLEAN SOLID WALLS (NEVER TRAPS PLAYER OR ENGINE 9!) ---
	var walls := StaticBody3D.new()
	walls.name = "ZeroClip_Walls_Layer2"
	walls.collision_layer = 2
	walls.collision_mask = 0
	add_child(walls)

	# Station 9 North bay exterior wall (Blender Y=+13.8 -> Godot Z=-13.8)
	_add_box_col(walls, Vector3(-7.2, z0 + 3.5, -13.8), Vector3(21.2, 7.0, 0.5))
	# Station 9 South living wing exterior wall (Blender Y=-8.3 -> Godot Z=+8.3)
	_add_box_col(walls, Vector3(-11.1, z0 + 3.9, 8.3), Vector3(28.8, 7.8, 0.5))
	# Station 9 West living wing front wall (Blender X=-25.3, Y in [-8.4..+0.9] -> Godot Z in [-0.9..+8.4])
	_add_box_col(walls, Vector3(-25.3, z0 + 3.9, 3.75), Vector3(0.5, 7.8, 9.3))
	# Station 9 East living wing rear wall (Blender X=+3.1)
	_add_box_col(walls, Vector3(3.1, z0 + 3.9, 3.75), Vector3(0.5, 7.8, 9.3))
	# Bay Hall <-> South Wing dividing wall (leaving wide 1.8m open doorway at X=-16.1!)
	_add_box_col(walls, Vector3(-6.0, z0 + 3.5, -1.0), Vector3(18.4, 7.0, 0.45))

	# Nearby neighborhood building clean solid boxes (skip buildings close to Chavez Blvd roadway so Engine 9 never snags!)
	for b in bldg_colliders:
		var bx := float(b[0]); var bz := float(b[1])
		var bsx := float(b[2]); var bsz := float(b[3])
		var y0 := float(b[4]); var y1 := float(b[5])
		if absf(bx - world_data.chavez_x) < 11.0:
			continue  # Never overlap Chavez Blvd lanes!
		if bsx < 2.0 or bsz < 2.0:
			continue
		# Inset slightly (0.88x) so sidewalks stay 100% clear!
		_add_box_col(walls, Vector3(bx, 0.5 * (y0 + y1), bz), Vector3(bsx * 0.88, maxf(3.0, y1 - y0), bsz * 0.88))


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


func _populate_v4_hero_props_and_npcs() -> void:
	## Place ALL our curated 20K-tri realistic CC0 assets cleanly at exact Y = floor/ground (ZERO clipping!):
	var z0 := world_data.st9_z0
	var cx := world_data.chavez_x
	var curb_e := cx + 7.0
	var curb_w := cx - 7.0

	# 1. STATION 9 BAY 1 — 10 REAL HANGING TURNOUT GEAR SETS + 10 REAL FIRE HELMETS FACING OUT INTO BAY!
	for i in range(10):
		var lx := -14.6 + float(i) * 1.12
		# Hanging bunker coat, red suspenders, pants & boots facing -Z (north into Bay 1!)
		_place_prop("res://assets_v4/firefighter_turnout.glb", Vector3(lx, z0 + 0.25, -1.60), 0.0, Vector3(0.84, 0.88, 0.84), world_root, 120.0)
		# Realistic red/black fire helmet with goggles resting cleanly on upper helmet shelf (Y = z0 + 1.75!)
		_place_prop("res://assets_v4/firefighter_helmet.glb", Vector3(lx, z0 + 1.75, -1.60), float((i % 3) - 1) * 15.0, Vector3(1.05, 1.05, 1.05), world_root, 120.0)

	# Fire extinguisher by Bay 1 doorway + Realistic Gym Bench Press in Fitness Room!
	_place_prop("res://assets_v4/fire_extinguisher.glb", Vector3(-16.6, z0 + 0.16, -1.65), 0.0, Vector3.ONE, world_root, 100.0)
	_place_prop("res://assets_v4/gym_bench_press.glb", Vector3(0.4, z0 + 0.16, 5.8), 90.0, Vector3.ONE, world_root, 120.0)

	# 2. REAL 19,140-TRI PIERCE BACKUP FIRE ENGINE IN BAY 2 + REAL AMR BOX AMBULANCE IN REAR YARD!
	_place_prop("res://assets_v4/engine_backup_pierce.glb", Vector3(-10.8, z0 + 0.16, -10.3), 90.0, Vector3(2.50 / 3.38, 3.00 / 4.11, 0.96), world_root, 400.0)
	_place_prop("res://assets_v4/amr_ambulance.glb", Vector3(11.8, z0 + 0.10, 4.6), 90.0, Vector3(2.42 / 2.74, 2.85 / 3.31, 0.96), world_root, 360.0)

	# 3. REALISTIC 19,800-TRI FIREFIGHTERS (Male & Female) ON APRON & INSIDE STATION 9 BAY!
	_place_prop("res://assets_v4/firefighter_male.glb",   Vector3(-25.8, z0 + 0.11, -6.5),  82.0, Vector3.ONE, world_root, 200.0) # Captain spotting Engine 9
	_place_prop("res://assets_v4/firefighter_female.glb", Vector3(-12.2, z0 + 0.16, -2.5),  10.0, Vector3.ONE, world_root, 180.0) # Firefighter checking turnout gear
	_place_prop("res://assets_v4/firefighter_male.glb",   Vector3(-16.2, z0 + 0.16, -6.4), 105.0, Vector3.ONE, world_root, 180.0) # Engineer stepping toward Engine 9

	# 4. REAL MODERN PARKED CARS IN CREW LOT & CESAR APARTMENTS (Tires at exact Y=floor, ZERO clipping!)
	_place_prop("res://assets_v4/car_green_subaru.glb", Vector3(13.5, z0 + 0.10, 2.2),  90.0, Vector3.ONE, world_root, 320.0)
	_place_prop("res://assets_v4/car_tesla_y.glb",      Vector3(13.5, z0 + 0.10, -0.6), 90.0, Vector3.ONE, world_root, 320.0)
	var cz_apt := world_data.sample_height(-3.0, -42.0) + 0.12
	_place_prop("res://assets_v4/car_white_suv.glb",    Vector3(5.5, cz_apt, -34.0),   -90.0, Vector3.ONE, world_root, 320.0)
	_place_prop("res://assets_v4/car_black_sedan.glb",  Vector3(5.5, cz_apt, -42.0),   -90.0, Vector3.ONE, world_root, 320.0)

	# 5. REALISTIC PORTLAND PEDESTRIANS, BICYCLES, TRIMET BUS SHELTER & STREET PROPS (EXACT Y=GROUND!)
	_place_prop("res://assets_v4/trimet_bus_shelter.glb", Vector3(curb_e + 1.5, z0 + 0.12, 13.5), 90.0, Vector3.ONE, world_root, 260.0)
	_place_prop("res://assets_v4/fire_hydrant_real.glb",  Vector3(curb_e + 0.65, z0 + 0.13, 9.2), 0.0, Vector3.ONE, world_root, 240.0)
	_place_prop("res://assets_v4/bicycle_commuter.glb",   Vector3(-25.8, z0 + 0.13, -0.8), 165.0, Vector3.ONE, world_root, 180.0)
	_place_prop("res://assets_v4/bicycle_mountain.glb",   Vector3(-26.3, z0 + 0.13,  0.1), 150.0, Vector3.ONE, world_root, 180.0)
	_place_prop("res://assets_v4/park_bench.glb",         Vector3(curb_w - 1.8, z0 + 0.13, -6.5), -90.0, Vector3.ONE, world_root, 200.0)

	# Realistic Portland Pedestrians strolling on sidewalks & crossing Chavez Blvd crosswalk!
	var peds := [
		["res://assets_v4/npc_woman_puffer.glb",  Vector3(cx + 2.2, z0 + 0.10, 0.8),     90.0],
		["res://assets_v4/npc_man_beanie.glb",    Vector3(cx - 1.6, z0 + 0.10, 1.1),    -90.0],
		["res://assets_v4/npc_woman_sweater.glb", Vector3(curb_e + 1.4, z0 + 0.13, 12.2), 75.0],
		["res://assets_v4/npc_man_jeans.glb",     Vector3(curb_e + 1.6, z0 + 0.13, -21.0), 180.0],
		["res://assets_v4/npc_man_beanie.glb",    Vector3(curb_w - 1.4, z0 + 0.13, -8.5),  0.0],
		["res://assets_v4/npc_woman_puffer.glb",  Vector3(curb_w - 1.4, z0 + 0.13, 14.5), 180.0],
	]
	for p in peds:
		_place_prop(p[0], p[1], p[2], Vector3.ONE, world_root, 220.0)


func _spawn_bay1_door() -> void:
	var door_sc := load("res://assets/station9_bay1_door.glb") as PackedScene
	if door_sc == null:
		return
	bay1_door = door_sc.instantiate() as Node3D
	bay1_door.position = Vector3(-17.47, bay1_base_y + (4.05 if bay1_open else 0.0), -4.55)
	world_root.add_child(bay1_door)


func _wire_hud_signals() -> void:
	hud.time_changed.connect(func(h: float): weather_ctrl.set_time_of_day(h))
	hud.auto_time_toggled.connect(func(on: bool): weather_ctrl.auto_time_cycle = on)
	hud.weather_selected.connect(func(idx: int): weather_ctrl.set_weather(idx as WeatherLightingController.Weather))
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
		"bay_door": bay1_open = not bay1_open
		"strobes": engine9.strobes_on = not engine9.strobes_on
		"siren": engine9.siren_audio.cycle_siren()
		"headlights": engine9.headlights_high = not engine9.headlights_high
		"dispatch": dispatch_mgr.trigger_next_callout()
		"flashlight":
			if player.is_active: player.toggle_flashlight()
		"reset":
			if engine9.is_driven: engine9.reset_to_clear_road()
			else: _teleport_to(1)


func _on_layer_toggled(key: String, vis: bool) -> void:
	var arr: Array[Node3D] = []
	match key:
		"st9_roof": arr = nodes_st9_roof
		"st9_f2": arr = nodes_st9_f2
		"bldg_roofs": arr = nodes_bldg_roofs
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
	player.is_god_mode = false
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
			player.is_god_mode = false
			player.set_active(true)
			player.global_position = Vector3(-28.4, z0 + 0.16, -7.8)
			player.look_yaw = deg_to_rad(-118.0); player.look_pitch = -0.04
		3:
			var bx := -376.0; var bz := -635.0
			player.is_god_mode = false; player.set_active(true)
			player.global_position = Vector3(bx - 16.0, world_data.sample_height(bx, bz) + 0.3, bz + 8.0)
			player.look_yaw = deg_to_rad(-65.0)
		4:
			var lx := -140.0; var lz := -1150.0
			player.is_god_mode = true; player.set_active(true)
			player.global_position = Vector3(lx, world_data.sample_height(lx, lz) + 18.0, lz + 45.0)
			player.look_yaw = 0.0; player.look_pitch = -0.25
		5:
			var tx := 1730.0; var tz := -80.0
			player.is_god_mode = true; player.set_active(true)
			player.global_position = Vector3(tx - 60.0, world_data.sample_height(tx, tz) + 28.0, tz + 60.0)
			player.look_yaw = deg_to_rad(80.0); player.look_pitch = -0.18
		6:
			var px := 720.0; var pz := -1710.0
			player.is_god_mode = true; player.set_active(true)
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
			KEY_R: _on_mode_action("reset")
			KEY_T: _on_mode_action("flashlight")
			KEY_C:
				if engine9.is_driven: engine9.reset_cab_look()
			KEY_E:
				if player.is_active and player.near_brass_fire_pole(): player.start_pole_slide()
			KEY_U: hud.toggle_drawer()
			KEY_F1: hud.set_hud_visible(not hud.hud_root.visible)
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


func _process(delta: float) -> void:
	if bay1_door:
		var target_y := bay1_base_y + (4.05 if bay1_open else 0.0)
		bay1_door.position.y = move_toward(bay1_door.position.y, target_y, 2.8 * delta)

	var act_cam := engine9.get_active_camera() if engine9.is_driven else player.get_active_camera()
	weather_ctrl.follow_camera_node = act_cam

	var actor_pos := engine9.global_position if engine9.is_driven else player.global_position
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
		prompt = "DRIVE: W/S or RT/LT  |  STEER: A/D or L-Stick  |  MIRRORS: Mouse/R-Stick (C=Center)  |  V/LB: 1P/3P  |  L: Strobes  |  H: Siren  |  R: Reset Road  |  F/Y: Exit"
	elif player.is_god_mode:
		mode_s = "GOD MODE FLY — 1P" if player.is_first_person else "GOD MODE FLY — 3P"
		spd = player.velocity.length() * 2.23694
		prompt = "GOD MODE FLY: WASD + Space/Ctrl  |  Scroll/Shift: Speed (6-260 m/s)  |  V/LB: 1P/3P  |  Tab/RB: Land  |  1-6: Fast Travel  |  F/Y: Drive Engine 9"
	else:
		mode_s = "FIREFIGHTER WALK — 1P" if player.is_first_person else "FIREFIGHTER WALK — 3P"
		spd = Vector2(player.velocity.x, player.velocity.z).length() * 2.23694
		var d_e9 := actor_pos.distance_to(engine9.global_position)
		if player.near_brass_fire_pole():
			prompt = "[E] SLIDE DOWN BRASS FIRE POLE INTO APPARATUS BAY!  |  V/LB: 1P/3P  |  Tab/RB: God Mode Fly"
		elif d_e9 < 9.0:
			prompt = "[F / Y] CLIMB INTO ENGINE 9 DRIVER SEAT  |  G: Bay 1 Door  |  V/LB: 1P/3P  |  Tab/RB: God Mode Fly  |  R: Reset Position"
		else:
			prompt = "WALK: WASD + Shift Sprint + Space Jump  |  F/Y: Drive Engine 9  |  V/LB: 1P/3P  |  Tab/RB: God Mode Fly  |  R: Reset  |  Esc: Cursor"

	var hyd := world_data.find_nearest_hydrant(actor_pos.x, actor_pos.z)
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
		"siren": engine9.siren_audio.get_siren_label(),
		"alt_m": actor_pos.y,
		"fly_speed": player.god_fly_speed,
		"fps": Engine.get_frames_per_second(),
		"dispatch": disp_state,
		"prompt": prompt,
		"show_crosshair": (not engine9.is_driven and player.is_first_person and mouse_captured),
	})


# =============================================================================
# AUTOMATED V4 AAA VISUAL & FPS VERIFICATION (--capture-test)
# =============================================================================

func _run_v4_visual_verification() -> void:
	var out_dir := "/Users/anon/Documents/Station9FMA/renders/godot_v4"
	DirAccess.make_dir_recursive_absolute(out_dir)
	# Wait 35 frames so Engine.get_frames_per_second() measures steady-state real FPS (not startup spike!)
	for _i in range(35):
		await get_tree().process_frame

	# SHOT 1: STREET-LEVEL DAYLIGHT HERO (HDRI Sky, PBR Station 9, Pierce Engine 9, TriMet #75 Bus, Tesla/Subaru, Cyclist, Branching Trees, Real Firefighters!)
	weather_ctrl.set_time_of_day(14.8)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	player.is_god_mode = true
	player.is_first_person = true
	player.global_position = Vector3(-44.5, world_data.st9_z0 + 3.2, -16.5)
	player.look_yaw = deg_to_rad(-122.0)
	player.look_pitch = -0.05
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V4_01_Hero_StreetLevel_HDRI.png", 12)

	# SHOT 2: ENGINE 9 DRIVER SEAT 1P — REAL PIERCE GAUGES + LEATHER DASH + BOEC MDT + LIVE WEST-COAST MIRRORS!
	engine9.is_first_person = true
	engine9.cab_look_yaw = deg_to_rad(10.0)
	engine9.cab_look_pitch = -0.06
	_enter_engine9()
	engine9.force_refresh_all_mirrors()
	await _wait_and_snap(out_dir + "/V4_02_Engine9_Cockpit_Gauges_Mirrors.png", 12)

	# SHOT 3: ENGINE 9 DRIVER SEAT GLANCING RIGHT -> MDT CAD + LIVE RIGHT MIRROR + OVERHEAD BACKUP CAMERA!
	engine9.cab_look_yaw = deg_to_rad(-32.0)
	engine9.cab_look_pitch = -0.05
	engine9.force_refresh_all_mirrors()
	await _wait_and_snap(out_dir + "/V4_03_Engine9_MDT_RightMirror.png", 10)

	# SHOT 4: STATION 9 BAY WALKTHROUGH (3RD-PERSON REAL FIREFIGHTER + 10 OPEN LOCKERS WITH 20K-TRI HANGING TURNOUT GEAR & HELMETS!)
	_exit_engine9()
	player.is_god_mode = false
	player.is_first_person = false
	player.global_position = Vector3(-9.5, world_data.st9_z0 + 0.18, -4.55)
	player.look_yaw = deg_to_rad(92.0)
	player.look_pitch = -0.05
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V4_04_Station9_Bay_RealLockers_Firefighters.png", 12)

	# SHOT 5: ENGINE 9 3RD-PERSON CHASE ROLLING OUT ONTO CHAVEZ BLVD IN GOLDEN SUNSET / TWILIGHT RAIN + DISPATCH ROUTE!
	var orig_p := engine9.position
	var orig_r := engine9.rotation
	engine9.position = Vector3(-31.8, world_data.st9_z0 + 0.08, -4.55)
	engine9.rotation.y = deg_to_rad(104.0)
	weather_ctrl.set_time_of_day(19.35)
	weather_ctrl.set_weather(WeatherLightingController.Weather.RAIN)
	engine9.strobes_on = true
	engine9.headlights_high = true
	engine9.is_first_person = false
	engine9.chase_orbit_yaw = deg_to_rad(-28.0)
	engine9.chase_orbit_pitch = -0.18
	_enter_engine9()
	dispatch_mgr.trigger_next_callout()
	await _wait_and_snap(out_dir + "/V4_05_Engine9_Pierce_3P_SunsetRain.png", 12)
	engine9.position = orig_p
	engine9.rotation = orig_r

	# SHOT 6: GOD-MODE FLY OVER PBR PORTLAND FMA 09 (Branching Alpha-Card Forest, PBOT Sidewalks, Streetlights & Cutaway Interiors!)
	weather_ctrl.set_time_of_day(15.2)
	weather_ctrl.set_weather(WeatherLightingController.Weather.CLEAR)
	dispatch_mgr.clear_callout()
	_exit_engine9()
	_on_layer_toggled("st9_roof", false)
	_on_layer_toggled("bldg_roofs", false)
	_on_layer_toggled("water_mains", true)
	player.is_god_mode = true
	player.is_first_person = true
	player.global_position = Vector3(-78.0, world_data.st9_z0 + 42.0, 44.0)
	player.look_yaw = deg_to_rad(-48.0)
	player.look_pitch = -0.42
	player.update_camera_and_mesh()
	await _wait_and_snap(out_dir + "/V4_06_GodMode_FMA9_PBR_BranchingTrees.png", 12)

	print("=== V4 AAA Verification Complete! Live FPS at finish: %d ===" % Engine.get_frames_per_second())
	get_tree().quit(0)


func _wait_and_snap(path: String, frames: int) -> void:
	for _i in range(max(frames, 24)):
		await get_tree().process_frame
	var img := get_viewport().get_texture().get_image()
	img.save_png(path)
	print("  Captured V4 Metal screenshot (%d FPS): %s" % [Engine.get_frames_per_second(), path])
