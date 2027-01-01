extends Node3D
## V12-PWA-MOBILE: Portland Fire Station 9 & FMA 09 — Ultra-Lean 60 FPS iPhone Lite WebGL2 Sandbox
##
## Engineered specifically for iOS Safari / Android Chrome PWA (< 140 MB Safari RAM, <= 22 MB .pck):
##   - Zero SystemFont, zero SubViewport, zero SSAO/SSR/VolumetricFog/Glow, zero blend_premul_alpha
##   - Standard GodotPhysics3D (CharacterBody3D + StaticBody3D) and WebGL2 gl_compatibility materials
##   - Real 1:1 Station 9 firehouse (auto-measured AABB ground datum -> flush at y = 0.0)
##   - Animated Bay 1 overhead roll-up door, curbside hydrants (68 PSI / 1,500 GPM), drivable Engine 9
##     w/ flashing strobes + SirenAudioSynthesizer, Chief C4 Command Rig w/ 1.45 m slide-out tray,
##     AMR Medic 309, animated TriMet Line 75 Bus, 6 Portland Craftsman houses (1713 SE 39th Ave live fire!)
##   - Full MobileTouchControls + PumpPanelController + RadialWheelAndGamepad + Day/Dusk/Night Rain cycle
##   - Turnouts, Scott SCBA On Air (4500 PSI), FLIR TIC thermal overlay, BOEC Dispatch & pressurized hose knockdown!

const CHAVEZ_X: float = -36.03
const WORLD_HALF_EXTENT: float = 126.0
const BAY1_DOOR_POS := Vector3(-17.47, 0.0, -4.55)
const BAY1_OPEN_HEIGHT: float = 4.05
const ENGINE9_SPAWN := Vector3(-22.2, 0.0, -4.55)
const CHIEF_C4_SPAWN := Vector3(-23.2, 0.0, -10.55)
const C4_TRAY_STOWED_Z: float = 1.79
const C4_TRAY_EXTEND_M: float = 1.45
const AMR_SPAWN := Vector3(-42.8, 0.0, -17.5)
const FIRE_TARGET_POS := Vector3(-57.5, 0.0, -6.3)  # 1713 SE 39th Ave — Classic Blue Craftsman
const PLAYER_SPAWN := Vector3(-28.4, 0.0, -7.8)

const WEATHER_DAY: int = 0
const WEATHER_DUSK: int = 1
const WEATHER_NIGHT_RAIN: int = 2
const WEATHER_NAMES: Array[String] = ["DAY", "DUSK", "NIGHT RAIN"]

const DOUBLE_TAP_FLY_MS: int = 380

# --- Core Scene Nodes ---
var world_root: Node3D
var env_node: WorldEnvironment
var sky_mat: ProceduralSkyMaterial
var sun_light: DirectionalLight3D

# --- Station 9 & Bay 1 ---
var station9_node: Node3D
var station9_ground_datum: float = 48.68
var bay1_door_body: AnimatableBody3D
var bay1_open: bool = true
var bay1_height: float = BAY1_OPEN_HEIGHT

# --- Vehicles & Fleet ---
var engine9_body: CharacterBody3D
var engine9_visual: Node3D
var engine9_speed: float = 0.0
var engine9_steer_angle: float = 0.0
var engine9_strobes_on: bool = false
var engine9_headlights_on: bool = true
var engine9_strobe_red_l: OmniLight3D
var engine9_strobe_wht_l: OmniLight3D
var engine9_strobe_mats: Array[StandardMaterial3D] = []
var engine9_headlight_l: OmniLight3D
var engine9_headlight_mats: Array[StandardMaterial3D] = []

var chief_c4_root: Node3D
var chief_c4_tray: Node3D
var chief_c4_worklight: OmniLight3D
var chief_c4_tray_open: bool = false
var chief_c4_tray_frac: float = 0.0

var amr_root: Node3D
var amr_strobe_l: OmniLight3D
var amr_strobe_mat: StandardMaterial3D

var trimet_bus_root: Node3D
var trimet_bus_z: float = -72.0

# --- Hydrants & LDH Supply ---
var hydrant_positions: Array[Vector3] = [
	Vector3(-28.4, 0.0, 2.2),
	Vector3(-44.4, 0.0, -1.8),
]
var hydrant_connected: bool = false
var hydrant_connected_idx: int = -1
var ldh_hose_mesh: MeshInstance3D

# --- Player & Camera ---
var player_body: CharacterBody3D
var player_model: Node3D
var player_camera: Camera3D
var player_cam_yaw: float = -1.22
var player_cam_pitch: float = -0.14
var player_vel: Vector3 = Vector3.ZERO
var player_first_person: bool = false
var player_flying: bool = false
var is_driving_engine9: bool = false
var _last_space_ms: int = -10000
var _walk_phase: float = 0.0
var _swing_timer: float = 0.0
var _mouse_dragging: bool = false

# Firefighter rig joints (optional — bound if hero_firefighter_pfr.glb loaded)
var _ff_pelvis: Node3D
var _ff_spine: Node3D
var _ff_hip_l: Node3D
var _ff_hip_r: Node3D
var _ff_knee_l: Node3D
var _ff_knee_r: Node3D
var _ff_sh_l: Node3D
var _ff_sh_r: Node3D
var _ff_el_l: Node3D
var _ff_el_r: Node3D
var _ff_helmet: Node3D
var _ff_scba: Node3D
var _ff_pass_led: Node3D
var _ff_tool_socket: Node3D
var _tool_nozzle: Node3D
var _tool_hook: Node3D
var _active_tool: int = 0  # 0 = 1.75" Water Nozzle, 1 = 6-ft NY Roof Hook

# --- Environment Materials (dynamic for Day / Dusk / Night Rain) ---
var _asphalt_mat: StandardMaterial3D
var _window_glow_mats: Array[StandardMaterial3D] = []
var _lamp_head_mat: StandardMaterial3D
var _street_lights: Array[OmniLight3D] = []
var _rain_mm: MultiMeshInstance3D
var _rain_drops: Array[Vector3] = []
var weather_mode: int = WEATHER_DAY

# --- Tactical Firefighting State ---
var turnouts_on: bool = true
var on_air: bool = false
var scba_psi: float = 4500.0
var tic_on: bool = false
var fire_active: bool = false
var fire_knockdown: float = 0.0  # 0..100
var fire_completed: bool = false
var _fire_root: Node3D
var _fire_cards: Array[Dictionary] = []
var _smoke_puffs: Array[Dictionary] = []
var _fire_light: OmniLight3D

# --- Pressurized Water Stream & Steam Pools (MultiMesh = 1 draw call each!) ---
var _water_mm: MultiMeshInstance3D
var _water_particles: Array[Dictionary] = []
var _water_spawn_accum: float = 0.0
var _steam_mm: MultiMeshInstance3D
var _steam_particles: Array[Dictionary] = []
var _spray_held_touch: bool = false
var _jump_held_touch: bool = false
var _gas_held_touch: bool = false
var _brake_held_touch: bool = false

# --- Integrated Reusable Subsystems ---
var touch_controls: MobileTouchControls
var pump_panel: PumpPanelController
var radial_wheel: RadialWheelAndGamepad
var siren_audio: SirenAudioSynthesizer

# --- Lightweight HUD & Tactical Overlays ---
var _hud_layer: CanvasLayer
var _lbl_mode: Label
var _lbl_stats: Label
var _btn_weather: Button
var _btn_wheel: Button
var _btn_tool: Button
var _prompt_panel: PanelContainer
var _lbl_prompt: Label
var _toast_panel: PanelContainer
var _lbl_toast: Label
var _toast_timer: float = 0.0

var _fire_bar_panel: PanelContainer
var _fire_bar_fill: ProgressBar
var _lbl_fire_status: Label

var _scba_overlay: Control
var _scba_bar: ProgressBar
var _lbl_scba_psi: Label

var _tic_overlay: Control
var _tic_box: Control
var _lbl_tic_temp: Label

# --- Timers & Boot ---
var _time: float = 0.0
var _boot_frames: int = 0
var _boot_ready_sent: bool = false
var _hud_accum: float = 0.0
var _fps_smooth: float = 60.0
var _context_action_id: String = ""


func _ready() -> void:
	print("[BOOT] Station 9 iPhone Lite WebGL2 starting (GodotPhysics3D + gl_compatibility)...")
	world_root = Node3D.new()
	world_root.name = "WorldRoot"
	add_child(world_root)

	_setup_lighting_and_sky()
	_build_ground_and_neighborhood()
	_load_station9_and_bay1()
	_spawn_hydrants()
	_spawn_engine9()
	_spawn_chief_c4()
	_spawn_amr_and_trimet()
	_spawn_fire_system()
	_spawn_water_and_steam_pools()
	_spawn_rain_pool()
	_spawn_player()
	_setup_subsystems_and_hud()
	_apply_weather_mode(WEATHER_DAY)

	var vp := get_viewport()
	if vp != null and not vp.size_changed.is_connected(_on_viewport_resized):
		vp.size_changed.connect(_on_viewport_resized)
	_on_viewport_resized()

	print("[BOOT] World assembled: Station 9 + Bay 1 + Engine 9 + Chief C4 + AMR + TriMet + 1713 SE 39th Ave")


# =============================================================================
# 1. LIGHTING, SKY & WEATHER (ZERO SSAO / SSR / VOLUMETRIC FOG / GLOW)
# =============================================================================

func _setup_lighting_and_sky() -> void:
	sky_mat = ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = Color(0.18, 0.44, 0.78)
	sky_mat.sky_horizon_color = Color(0.68, 0.80, 0.92)
	sky_mat.ground_bottom_color = Color(0.14, 0.16, 0.18)
	sky_mat.ground_horizon_color = Color(0.46, 0.54, 0.62)
	sky_mat.sun_angle_max = 18.0

	var sky := Sky.new()
	sky.sky_material = sky_mat

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.68
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.ssao_enabled = false
	env.ssr_enabled = false
	env.sdfgi_enabled = false
	env.volumetric_fog_enabled = false
	env.glow_enabled = false
	env.fog_enabled = true
	env.fog_light_color = Color(0.72, 0.80, 0.88)
	env.fog_density = 0.0022

	env_node = WorldEnvironment.new()
	env_node.name = "LiteEnvironment"
	env_node.environment = env
	add_child(env_node)

	sun_light = DirectionalLight3D.new()
	sun_light.name = "SunLight"
	sun_light.rotation_degrees = Vector3(-48.0, -34.0, 0.0)
	sun_light.light_color = Color(1.0, 0.96, 0.88)
	sun_light.light_energy = 1.25
	# Shadowless on WebGL2 mobile guarantees locked 60 FPS and saves ~25 MB shadow-atlas VRAM on iPhone!
	sun_light.shadow_enabled = not OS.has_feature("web")
	if sun_light.shadow_enabled:
		sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
		sun_light.directional_shadow_max_distance = 65.0
	add_child(sun_light)


func _apply_weather_mode(mode: int) -> void:
	weather_mode = posmod(mode, 3)
	var env := env_node.environment
	match weather_mode:
		WEATHER_DAY:
			sky_mat.sky_top_color = Color(0.16, 0.43, 0.78)
			sky_mat.sky_horizon_color = Color(0.68, 0.81, 0.93)
			sky_mat.ground_horizon_color = Color(0.45, 0.54, 0.62)
			sun_light.rotation_degrees = Vector3(-48.0, -34.0, 0.0)
			sun_light.light_color = Color(1.0, 0.96, 0.88)
			sun_light.light_energy = 1.25
			env.ambient_light_energy = 0.70
			env.fog_light_color = Color(0.70, 0.80, 0.90)
			env.fog_density = 0.0020
			if _asphalt_mat:
				_asphalt_mat.albedo_color = Color(0.20, 0.21, 0.23)
				_asphalt_mat.roughness = 0.86
				_asphalt_mat.metallic = 0.02
			_set_night_lights(0.0, false)
		WEATHER_DUSK:
			sky_mat.sky_top_color = Color(0.12, 0.16, 0.34)
			sky_mat.sky_horizon_color = Color(0.92, 0.48, 0.24)
			sky_mat.ground_horizon_color = Color(0.28, 0.20, 0.22)
			sun_light.rotation_degrees = Vector3(-16.0, -78.0, 0.0)
			sun_light.light_color = Color(1.0, 0.62, 0.34)
			sun_light.light_energy = 0.90
			env.ambient_light_energy = 0.42
			env.fog_light_color = Color(0.46, 0.32, 0.30)
			env.fog_density = 0.0034
			if _asphalt_mat:
				_asphalt_mat.albedo_color = Color(0.16, 0.17, 0.20)
				_asphalt_mat.roughness = 0.54
				_asphalt_mat.metallic = 0.08
			_set_night_lights(0.75, false)
		WEATHER_NIGHT_RAIN:
			sky_mat.sky_top_color = Color(0.02, 0.03, 0.08)
			sky_mat.sky_horizon_color = Color(0.08, 0.11, 0.20)
			sky_mat.ground_horizon_color = Color(0.04, 0.05, 0.08)
			sun_light.rotation_degrees = Vector3(-55.0, 35.0, 0.0)
			sun_light.light_color = Color(0.42, 0.58, 0.92)
			sun_light.light_energy = 0.24
			env.ambient_light_energy = 0.24
			env.fog_light_color = Color(0.07, 0.10, 0.18)
			env.fog_density = 0.0052
			if _asphalt_mat:
				# Glossy wet rain-soaked asphalt for neon & strobe reflections on iPhone!
				_asphalt_mat.albedo_color = Color(0.10, 0.12, 0.16)
				_asphalt_mat.roughness = 0.14
				_asphalt_mat.metallic = 0.22
			_set_night_lights(1.45, true)
			# Auto-enable Engine 9 headlights in Night Rain for instant cyberpunk ambience!
			engine9_headlights_on = true
			_sync_engine9_headlights()

	if _rain_mm:
		_rain_mm.visible = (weather_mode == WEATHER_NIGHT_RAIN)
	if _btn_weather:
		_btn_weather.text = "SKY: " + WEATHER_NAMES[weather_mode]


func _set_night_lights(strength: float, neon_rain: bool) -> void:
	for sl in _street_lights:
		if is_instance_valid(sl):
			sl.visible = strength > 0.05
			sl.light_energy = 2.6 * strength
			sl.light_color = Color(0.55, 0.82, 1.0) if neon_rain else Color(1.0, 0.82, 0.55)
	if _lamp_head_mat:
		_lamp_head_mat.emission_energy_multiplier = 0.2 + strength * 3.0
		_lamp_head_mat.emission = Color(0.62, 0.86, 1.0) if neon_rain else Color(1.0, 0.86, 0.58)
	for wm in _window_glow_mats:
		wm.emission_energy_multiplier = 0.12 + strength * 1.65


# =============================================================================
# 2. PROCEDURAL TEXTURES & 260m x 260m SE CHAVEZ BLVD NEIGHBORHOOD BLOCK
# =============================================================================

func _make_noise_texture(base_c: Color, var_amt: float, seed_val: int) -> ImageTexture:
	var img := Image.create(64, 64, false, Image.FORMAT_RGB8)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_val
	for y in range(64):
		for x in range(64):
			var n := rng.randf_range(-var_amt, var_amt)
			var c := Color(
				clampf(base_c.r + n, 0.0, 1.0),
				clampf(base_c.g + n, 0.0, 1.0),
				clampf(base_c.b + n, 0.0, 1.0)
			)
			img.set_pixel(x, y, c)
	return ImageTexture.create_from_image(img)


func _make_mat(col: Color, rough: float = 0.82, metal: float = 0.0, tex: Texture2D = null, uv_scale: Vector3 = Vector3.ONE) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	if tex != null:
		m.albedo_texture = tex
		m.uv1_scale = uv_scale
	return m


func _add_box(parent: Node3D, pos: Vector3, sz: Vector3, mat: Material, with_col: bool = false, col_layer: int = 2) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = sz
	mi.mesh = bm
	mi.material_override = mat
	mi.position = pos
	parent.add_child(mi)
	if with_col:
		var sb := StaticBody3D.new()
		sb.collision_layer = col_layer
		sb.collision_mask = 0
		sb.position = pos
		var cs := CollisionShape3D.new()
		var bs := BoxShape3D.new()
		bs.size = sz
		cs.shape = bs
		sb.add_child(cs)
		parent.add_child(sb)
	return mi


func _build_ground_and_neighborhood() -> void:
	var env_grp := Node3D.new()
	env_grp.name = "PortlandNeighborhood260m"
	world_root.add_child(env_grp)

	# Solid 260m x 260m ground collision plane flush at y = 0.0!
	var gnd_body := StaticBody3D.new()
	gnd_body.name = "GroundFloorCollider"
	gnd_body.collision_layer = 1
	gnd_body.collision_mask = 0
	var gnd_cs := CollisionShape3D.new()
	var gnd_box := BoxShape3D.new()
	gnd_box.size = Vector3(260.0, 1.0, 260.0)
	gnd_cs.shape = gnd_box
	gnd_cs.position = Vector3(-20.0, -0.5, 0.0)
	gnd_body.add_child(gnd_cs)
	env_grp.add_child(gnd_body)

	var grass_tex := _make_noise_texture(Color(0.24, 0.36, 0.20), 0.04, 901)
	var asphalt_tex := _make_noise_texture(Color(0.88, 0.89, 0.91), 0.06, 902)
	var concrete_tex := _make_noise_texture(Color(0.86, 0.85, 0.82), 0.04, 903)

	var grass_mat := _make_mat(Color(1.0, 1.0, 1.0), 0.94, 0.0, grass_tex, Vector3(32, 32, 1))
	_asphalt_mat = _make_mat(Color(0.20, 0.21, 0.23), 0.86, 0.02, asphalt_tex, Vector3(16, 48, 1))
	var concrete_mat := _make_mat(Color(0.76, 0.75, 0.72), 0.88, 0.0, concrete_tex, Vector3(10, 10, 1))
	var curb_mat := _make_mat(Color(0.68, 0.68, 0.66), 0.86)
	var yellow_mat := _make_mat(Color(0.95, 0.76, 0.14), 0.60)
	var white_mat := _make_mat(Color(0.92, 0.93, 0.95), 0.62)

	# 1. Base 260m x 260m grass terrain (y = -0.04 -> zero Z-fighting with Station 9 streetscape)
	_add_box(env_grp, Vector3(-20.0, -0.09, 0.0), Vector3(260.0, 0.10, 260.0), grass_mat, false)

	# 2. SE Cesar E Chavez Blvd (N-S arterial at x = -36.03, 14.4 m wide x 256 m long)
	_add_box(env_grp, Vector3(CHAVEZ_X, -0.028, 0.0), Vector3(14.4, 0.03, 256.0), _asphalt_mat, false)
	# Double yellow centerlines
	_add_box(env_grp, Vector3(CHAVEZ_X - 0.16, -0.011, 0.0), Vector3(0.13, 0.008, 252.0), yellow_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X + 0.16, -0.011, 0.0), Vector3(0.13, 0.008, 252.0), yellow_mat, false)

	# Dashed white lane lines (MultiMesh = 1 draw call!)
	var dash_mm := MultiMeshInstance3D.new()
	var dash_m := MultiMesh.new()
	dash_m.transform_format = MultiMesh.TRANSFORM_3D
	var dash_box := BoxMesh.new()
	dash_box.size = Vector3(0.13, 0.008, 3.0)
	dash_m.mesh = dash_box
	dash_m.instance_count = 64
	var d_idx := 0
	for side_x: float in [CHAVEZ_X - 3.6, CHAVEZ_X + 3.6]:
		for i in range(32):
			var dz := -116.0 + float(i) * 7.5
			dash_m.set_instance_transform(d_idx, Transform3D(Basis.IDENTITY, Vector3(side_x, -0.011, dz)))
			d_idx += 1
	dash_mm.multimesh = dash_m
	dash_mm.material_override = white_mat
	env_grp.add_child(dash_mm)

	# Curbs & sidewalks on East & West sides of Chavez Blvd
	_add_box(env_grp, Vector3(CHAVEZ_X - 7.35, 0.04, 0.0), Vector3(0.28, 0.14, 256.0), curb_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X + 7.35, 0.04, 0.0), Vector3(0.28, 0.14, 256.0), curb_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X - 8.85, 0.01, 0.0), Vector3(2.7, 0.06, 256.0), concrete_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X + 8.85, 0.01, 0.0), Vector3(2.7, 0.06, 256.0), concrete_mat, false)

	# Cross streets (SE Stephens St at z=-36, SE Mill St at z=+20) + outer block loop (SE 37th & SE 41st)
	var cross_mat := _asphalt_mat
	_add_box(env_grp, Vector3(-36.0, -0.030, -36.0), Vector3(130.0, 0.03, 9.6), cross_mat, false)
	_add_box(env_grp, Vector3(-36.0, -0.030, 20.0), Vector3(130.0, 0.03, 9.6), cross_mat, false)
	_add_box(env_grp, Vector3(-86.0, -0.032, -8.0), Vector3(9.6, 0.03, 120.0), cross_mat, false)
	_add_box(env_grp, Vector3(24.0, -0.032, -8.0), Vector3(9.6, 0.03, 120.0), cross_mat, false)

	# Continental white crosswalk bars at SE Stephens St & SE Mill St (1 MultiMesh)
	var xwalk_mm := MultiMeshInstance3D.new()
	var xwalk_m := MultiMesh.new()
	xwalk_m.transform_format = MultiMesh.TRANSFORM_3D
	var xw_box := BoxMesh.new()
	xw_box.size = Vector3(0.65, 0.01, 3.0)
	xwalk_m.mesh = xw_box
	xwalk_m.instance_count = 16
	var xw_i := 0
	for cz: float in [-29.8, 13.8]:
		for k in range(8):
			var cx := CHAVEZ_X - 5.6 + float(k) * 1.6
			xwalk_m.set_instance_transform(xw_i, Transform3D(Basis.IDENTITY, Vector3(cx, -0.008, cz)))
			xw_i += 1
	xwalk_mm.multimesh = xwalk_m
	xwalk_mm.material_override = white_mat
	env_grp.add_child(xwalk_mm)

	# Station 9 front concrete apron
	_add_box(env_grp, Vector3(-22.8, -0.018, -3.2), Vector3(12.2, 0.03, 24.0), concrete_mat, false)

	# 3. PBOT Streetlamps along Chavez Blvd (2 MultiMeshes + 4 strategic OmniLight3Ds for night reflections)
	_build_streetlamps(env_grp)

	# 4. Stylized PNW Douglas Firs & Street Maples (2 MultiMeshes = 2 draw calls!)
	_build_pnw_trees(env_grp)

	# 5. Six Colorful Portland Craftsman Houses (including 1713 SE 39th Ave burnable fire target!)
	_build_craftsman_houses(env_grp)


func _build_streetlamps(parent: Node3D) -> void:
	var pole_mat := _make_mat(Color(0.24, 0.27, 0.30), 0.48, 0.55)
	_lamp_head_mat = _make_mat(Color(0.95, 0.92, 0.84), 0.25, 0.1)
	_lamp_head_mat.emission_enabled = true
	_lamp_head_mat.emission = Color(1.0, 0.86, 0.58)
	_lamp_head_mat.emission_energy_multiplier = 0.25

	var lamp_positions: Array[Vector3] = []
	for z_val: float in [-82.0, -52.0, -24.0, 4.0, 32.0, 62.0]:
		lamp_positions.append(Vector3(CHAVEZ_X - 7.8, 0.0, z_val))
		lamp_positions.append(Vector3(CHAVEZ_X + 7.8, 0.0, z_val))

	var pole_mm := MultiMeshInstance3D.new()
	var pm := MultiMesh.new()
	pm.transform_format = MultiMesh.TRANSFORM_3D
	var pcyl := CylinderMesh.new()
	pcyl.top_radius = 0.08
	pcyl.bottom_radius = 0.12
	pcyl.height = 7.2
	pcyl.radial_segments = 6
	pm.mesh = pcyl
	pm.instance_count = lamp_positions.size()

	var head_mm := MultiMeshInstance3D.new()
	var hm := MultiMesh.new()
	hm.transform_format = MultiMesh.TRANSFORM_3D
	var hbox := BoxMesh.new()
	hbox.size = Vector3(1.4, 0.16, 0.34)
	hm.mesh = hbox
	hm.instance_count = lamp_positions.size()

	for i in range(lamp_positions.size()):
		var lp: Vector3 = lamp_positions[i]
		var arm_dir: float = 1.0 if lp.x < CHAVEZ_X else -1.0
		pm.set_instance_transform(i, Transform3D(Basis.IDENTITY, lp + Vector3(0.0, 3.6, 0.0)))
		hm.set_instance_transform(i, Transform3D(Basis.IDENTITY, lp + Vector3(arm_dir * 0.72, 7.15, 0.0)))

	pole_mm.multimesh = pm
	pole_mm.material_override = pole_mat
	parent.add_child(pole_mm)

	head_mm.multimesh = hm
	head_mm.material_override = _lamp_head_mat
	parent.add_child(head_mm)

	# Four real-time lights along the hero block for dramatic Dusk & Night Rain wet-asphalt reflections
	for light_p: Vector3 in [
		Vector3(CHAVEZ_X + 6.0, 6.8, -22.0),
		Vector3(CHAVEZ_X + 6.0, 6.8, 4.0),
		Vector3(CHAVEZ_X - 6.0, 6.8, -6.0),
		Vector3(-23.0, 5.2, -5.0),  # Station 9 front apron flood
	]:
		var ol := OmniLight3D.new()
		ol.position = light_p
		ol.omni_range = 24.0
		ol.light_energy = 0.0
		ol.visible = false
		parent.add_child(ol)
		_street_lights.append(ol)


func _build_pnw_trees(parent: Node3D) -> void:
	# Carefully placed around block perimeters — keeping clear sightlines between Station 9 & 1713 SE 39th Ave!
	var tree_coords: Array[Vector3] = [
		Vector3(-68.0, 0.0, -30.0), Vector3(-68.0, 0.0, -14.0), Vector3(-68.0, 0.0, 4.0),
		Vector3(-68.0, 0.0, 28.0), Vector3(-68.0, 0.0, 46.0), Vector3(-47.0, 0.0, -28.0),
		Vector3(-47.0, 0.0, 14.0), Vector3(-47.0, 0.0, 38.0), Vector3(-47.0, 0.0, -48.0),
		Vector3(-26.0, 0.0, 28.0), Vector3(-14.0, 0.0, 28.0), Vector3(-2.0, 0.0, 28.0),
		Vector3(10.0, 0.0, 24.0), Vector3(16.0, 0.0, 6.0), Vector3(16.0, 0.0, -14.0),
		Vector3(14.0, 0.0, -30.0), Vector3(-24.0, 0.0, -45.0), Vector3(-6.0, 0.0, -64.0),
		Vector3(-48.0, 0.0, -66.0), Vector3(-24.0, 0.0, -76.0), Vector3(-48.0, 0.0, 62.0),
		Vector3(-24.0, 0.0, 56.0), Vector3(-76.0, 0.0, -52.0), Vector3(-76.0, 0.0, 14.0),
	]
	var trunk_mat := _make_mat(Color(0.28, 0.20, 0.14), 0.92)
	var foliage_mat := _make_mat(Color(0.14, 0.30, 0.15), 0.88)

	var trunk_mm := MultiMeshInstance3D.new()
	var tm := MultiMesh.new()
	tm.transform_format = MultiMesh.TRANSFORM_3D
	var tcyl := CylinderMesh.new()
	tcyl.top_radius = 0.18
	tcyl.bottom_radius = 0.32
	tcyl.height = 4.6
	tcyl.radial_segments = 6
	tm.mesh = tcyl
	tm.instance_count = tree_coords.size()

	var crown_mm := MultiMeshInstance3D.new()
	var cm := MultiMesh.new()
	cm.transform_format = MultiMesh.TRANSFORM_3D
	var cone := CylinderMesh.new()
	cone.top_radius = 0.15
	cone.bottom_radius = 2.6
	cone.height = 8.4
	cone.radial_segments = 7
	cm.mesh = cone
	cm.instance_count = tree_coords.size()

	var rng := RandomNumberGenerator.new()
	rng.seed = 909
	for i in range(tree_coords.size()):
		var p: Vector3 = tree_coords[i]
		var sc := rng.randf_range(0.85, 1.35)
		var b := Basis.IDENTITY.scaled(Vector3(sc, sc, sc))
		tm.set_instance_transform(i, Transform3D(b, p + Vector3(0.0, 2.3 * sc, 0.0)))
		cm.set_instance_transform(i, Transform3D(b, p + Vector3(0.0, 7.2 * sc, 0.0)))

	trunk_mm.multimesh = tm
	trunk_mm.material_override = trunk_mat
	parent.add_child(trunk_mm)

	crown_mm.multimesh = cm
	crown_mm.material_override = foliage_mat
	parent.add_child(crown_mm)


func _build_craftsman_houses(parent: Node3D) -> void:
	var roof_mat := _make_mat(Color(0.20, 0.21, 0.24), 0.90)
	var trim_mat := _make_mat(Color(0.93, 0.91, 0.86), 0.78)
	var porch_mat := _make_mat(Color(0.56, 0.54, 0.50), 0.88)

	# [pos, yaw_deg, wall_color, address_label, is_hero_target]
	var specs: Array[Array] = [
		[FIRE_TARGET_POS, 0.0, Color(0.26, 0.42, 0.58), "1713 SE 39TH AVE", true],
		[Vector3(-57.5, 0.0, -22.5), 0.0, Color(0.38, 0.48, 0.36), "1705", false],
		[Vector3(-57.5, 0.0, 10.2), 0.0, Color(0.76, 0.58, 0.30), "1725", false],
		[Vector3(-57.5, 0.0, -49.5), 0.0, Color(0.64, 0.28, 0.24), "1625", false],
		[Vector3(-57.5, 0.0, 34.0), 0.0, Color(0.84, 0.78, 0.62), "1805", false],
		[Vector3(-12.5, 0.0, -50.0), -90.0, Color(0.22, 0.44, 0.46), "1618", false],
	]

	for sp in specs:
		var h_root := Node3D.new()
		h_root.position = sp[0]
		h_root.rotation_degrees.y = float(sp[1])
		parent.add_child(h_root)

		var wall_mat := _make_mat(sp[2], 0.84)
		var win_mat := _make_mat(Color(0.95, 0.84, 0.52), 0.22, 0.1)
		win_mat.emission_enabled = true
		win_mat.emission = Color(1.0, 0.82, 0.46)
		win_mat.emission_energy_multiplier = 0.18
		_window_glow_mats.append(win_mat)

		# Main 2-story Craftsman mass (solid collision!)
		_add_box(h_root, Vector3(0.0, 2.8, 0.0), Vector3(9.6, 5.6, 10.4), wall_mat, true, 2)
		# Sloped pitched roof (two clean angled planes via tilted boxes — zero custom geometry!)
		var roof_l := _add_box(h_root, Vector3(0.0, 6.45, -2.75), Vector3(10.6, 0.32, 6.4), roof_mat, false)
		roof_l.rotation_degrees.x = 28.0
		var roof_r := _add_box(h_root, Vector3(0.0, 6.45, 2.75), Vector3(10.6, 0.32, 6.4), roof_mat, false)
		roof_r.rotation_degrees.x = -28.0
		# Front Craftsman covered porch facing +X (toward Chavez Blvd)
		_add_box(h_root, Vector3(5.8, 0.35, 0.0), Vector3(2.4, 0.70, 7.6), porch_mat, true, 2)
		_add_box(h_root, Vector3(5.8, 3.15, 0.0), Vector3(2.8, 0.26, 8.0), roof_mat, false)
		for pz: float in [-3.4, -1.2, 1.2, 3.4]:
			_add_box(h_root, Vector3(6.75, 1.85, pz), Vector3(0.28, 2.4, 0.28), trim_mat, false)
		# Glowing front & upper Craftsman windows
		for wz: float in [-2.8, 2.8]:
			_add_box(h_root, Vector3(4.84, 1.9, wz), Vector3(0.12, 1.35, 1.5), win_mat, false)
			_add_box(h_root, Vector3(4.84, 4.3, wz), Vector3(0.12, 1.20, 1.35), win_mat, false)
		# Front door
		_add_box(h_root, Vector3(4.84, 1.5, 0.0), Vector3(0.14, 2.2, 1.05), trim_mat, false)

		# Hero address plaque on 1713 SE 39th Ave
		if bool(sp[4]):
			var lbl3d := Label3D.new()
			lbl3d.text = String(sp[3])
			lbl3d.position = Vector3(6.95, 3.55, 0.0)
			lbl3d.rotation_degrees.y = 90.0
			lbl3d.pixel_size = 0.008
			lbl3d.font_size = 38
			lbl3d.modulate = Color(1.0, 0.94, 0.72)
			lbl3d.outline_size = 6
			h_root.add_child(lbl3d)


# =============================================================================
# 3. STATION 9 HERO GLB (AUTO-MEASURED AABB DATUM -> FLUSH AT Y = 0.0) & BAY 1
# =============================================================================

func _measure_node_aabb(root_node: Node3D) -> AABB:
	var has_any := false
	var combined := AABB()
	var stack: Array[Node] = [root_node]
	var inv_root := root_node.transform.affine_inverse()
	while not stack.is_empty():
		var cur: Node = stack.pop_back()
		if cur is MeshInstance3D:
			var mi := cur as MeshInstance3D
			if mi.visible and mi.mesh != null:
				var local_aabb := mi.mesh.get_aabb()
				# Compute transform relative to root_node
				var rel_xform := Transform3D.IDENTITY
				var walker: Node = mi
				while walker != null and walker != root_node:
					if walker is Node3D:
						rel_xform = (walker as Node3D).transform * rel_xform
					walker = walker.get_parent()
				var corners: Array[Vector3] = [
					local_aabb.position,
					local_aabb.position + Vector3(local_aabb.size.x, 0, 0),
					local_aabb.position + Vector3(0, local_aabb.size.y, 0),
					local_aabb.position + Vector3(0, 0, local_aabb.size.z),
					local_aabb.position + Vector3(local_aabb.size.x, local_aabb.size.y, 0),
					local_aabb.position + Vector3(local_aabb.size.x, 0, local_aabb.size.z),
					local_aabb.position + Vector3(0, local_aabb.size.y, local_aabb.size.z),
					local_aabb.position + local_aabb.size,
				]
				for pt in corners:
					var tp := rel_xform * pt
					if not has_any:
						combined = AABB(tp, Vector3.ZERO)
						has_any = true
					else:
						combined = combined.expand(tp)
		for child in cur.get_children():
			stack.append(child)
	var _unused := inv_root
	return combined


func _load_station9_and_bay1() -> void:
	var st9_sc := load("res://assets/station9_hero.glb") as PackedScene
	if st9_sc != null:
		station9_node = st9_sc.instantiate() as Node3D
		station9_node.name = "Station9HeroGLB"
		world_root.add_child(station9_node)

		# Hide distant far-outlier NPC mesh (spanning -441..-634) so frustum culling stays ultra-tight
		var far_npcs := station9_node.find_child("NPC_Station9_Firefighters_and_Crew", true, false)
		if far_npcs != null and far_npcs is Node3D:
			(far_npcs as Node3D).visible = false

		# Auto-measure real GLB AABB and align ground apron plane cleanly to y = 0.0!
		# station9_hero.glb is baked in Portland DEM elevation: foundation skirts drop to ~46.31 m,
		# while the Bay 1 floor, front concrete apron, and SE Chavez Blvd asphalt sit at y = 48.68 m!
		var full_aabb := _measure_node_aabb(station9_node)
		station9_ground_datum = 48.68 if full_aabb.position.y > 20.0 else full_aabb.position.y
		station9_node.position.y = -station9_ground_datum
		print("[BOOT] Station 9 AABB min=(%.2f, %.2f, %.2f) max=(%.2f, %.2f, %.2f) -> shifted y=%.2fm (apron flush at y=0.00)" % [
			full_aabb.position.x, full_aabb.position.y, full_aabb.position.z,
			full_aabb.end.x, full_aabb.end.y, full_aabb.end.z, -station9_ground_datum
		])
	else:
		print("[BOOT] WARNING: station9_hero.glb missing — spawning fallback Station 9 bay box")
		_add_box(world_root, Vector3(-10.0, 4.0, -3.0), Vector3(16.0, 8.0, 18.0), _make_mat(Color(0.55, 0.22, 0.18)), true, 2)

	# Lightweight Station 9 exterior solid colliders (leaving Bay 1 doorway z=-6.75..-2.35 open!)
	var wall_body := StaticBody3D.new()
	wall_body.name = "Station9WallColliders"
	wall_body.collision_layer = 2
	wall_body.collision_mask = 0
	world_root.add_child(wall_body)
	var wall_boxes: Array[Array] = [
		[Vector3(3.6, 4.2, -3.0), Vector3(0.8, 8.4, 22.5)],     # East rear wall
		[Vector3(-11.0, 4.2, -14.0), Vector3(29.0, 8.4, 0.8)],  # North wall
		[Vector3(-11.0, 4.2, 8.4), Vector3(29.0, 8.4, 0.8)],    # South wall
		[Vector3(-25.4, 4.2, 3.8), Vector3(0.8, 8.4, 9.4)],     # West living wing facade
		[Vector3(-17.47, 6.2, -4.55), Vector3(0.7, 3.8, 4.8)],  # Header beam above Bay 1 door
	]
	for wb in wall_boxes:
		var cs := CollisionShape3D.new()
		var bs := BoxShape3D.new()
		bs.size = wb[1]
		cs.shape = bs
		cs.position = wb[0]
		wall_body.add_child(cs)

	# Animated Station 9 Bay 1 Overhead Roll-Up Door
	bay1_door_body = AnimatableBody3D.new()
	bay1_door_body.name = "Bay1OverheadDoor"
	bay1_door_body.sync_to_physics = false
	bay1_door_body.collision_layer = 2
	bay1_door_body.collision_mask = 0
	bay1_height = BAY1_OPEN_HEIGHT if bay1_open else 0.0
	bay1_door_body.position = Vector3(BAY1_DOOR_POS.x, bay1_height, BAY1_DOOR_POS.z)
	var d_cs := CollisionShape3D.new()
	var d_box := BoxShape3D.new()
	d_box.size = Vector3(0.28, 4.15, 4.45)
	d_cs.shape = d_box
	d_cs.position = Vector3(0.0, 2.10, 0.0)
	bay1_door_body.add_child(d_cs)

	var door_sc := load("res://assets/station9_bay1_door.glb") as PackedScene
	if door_sc != null:
		bay1_door_body.add_child(door_sc.instantiate())
	else:
		_add_box(bay1_door_body, Vector3(0.0, 2.1, 0.0), Vector3(0.18, 4.1, 4.3), _make_mat(Color(0.76, 0.16, 0.16)))
	world_root.add_child(bay1_door_body)


# =============================================================================
# 4. HYDRANTS, ENGINE 9, CHIEF C4 + TRAY, AMR MEDIC 309 & TRIMET LINE 75 BUS
# =============================================================================

func _spawn_hydrants() -> void:
	var hyd_sc := load("res://assets_v4/fire_hydrant_real.glb") as PackedScene
	var fallback_mat := _make_mat(Color(0.92, 0.72, 0.10), 0.45, 0.2)
	for i in range(hydrant_positions.size()):
		var hp: Vector3 = hydrant_positions[i]
		var holder := Node3D.new()
		holder.name = "FireHydrant_%d" % i
		holder.position = hp
		if hyd_sc != null:
			holder.add_child(hyd_sc.instantiate())
		else:
			_add_box(holder, Vector3(0.0, 0.45, 0.0), Vector3(0.32, 0.90, 0.32), fallback_mat)
		world_root.add_child(holder)

	# Yellow 5" LDH supply hose visual (shown when connected to Engine 9!)
	ldh_hose_mesh = MeshInstance3D.new()
	ldh_hose_mesh.name = "LDHSupplyHose"
	var hcyl := CylinderMesh.new()
	hcyl.top_radius = 0.075
	hcyl.bottom_radius = 0.075
	hcyl.height = 1.0
	hcyl.radial_segments = 8
	ldh_hose_mesh.mesh = hcyl
	ldh_hose_mesh.material_override = _make_mat(Color(0.96, 0.78, 0.10), 0.55)
	ldh_hose_mesh.visible = false
	world_root.add_child(ldh_hose_mesh)


func _spawn_engine9() -> void:
	engine9_body = CharacterBody3D.new()
	engine9_body.name = "Engine9Pierce"
	engine9_body.collision_layer = 4
	engine9_body.collision_mask = 1 | 2
	engine9_body.position = ENGINE9_SPAWN
	engine9_body.rotation.y = PI * 0.5  # Facing west (-X) toward Chavez Blvd
	world_root.add_child(engine9_body)

	var col := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(2.55, 3.2, 9.0)
	col.shape = bx
	col.position = Vector3(0.0, 1.65, 0.0)
	engine9_body.add_child(col)

	engine9_visual = Node3D.new()
	engine9_visual.name = "VisualPivot"
	engine9_body.add_child(engine9_visual)

	var e9_sc := load("res://assets_v4/engine9_exterior_pierce.glb") as PackedScene
	if e9_sc != null:
		engine9_visual.add_child(e9_sc.instantiate())
	else:
		_add_box(engine9_visual, Vector3(0.0, 1.6, 0.0), Vector3(2.5, 3.0, 9.2), _make_mat(Color(0.82, 0.10, 0.12), 0.35, 0.25))

	# Roof LED Lightbar Strobe Beacons + Real-time Wet-Street Flash Lights
	var red_mat := _make_mat(Color(1.0, 0.14, 0.14), 0.15)
	red_mat.emission_enabled = true
	red_mat.emission = Color(1.0, 0.12, 0.10)
	red_mat.emission_energy_multiplier = 0.0
	var wht_mat := _make_mat(Color(0.95, 0.98, 1.0), 0.15)
	wht_mat.emission_enabled = true
	wht_mat.emission = Color(0.92, 0.97, 1.0)
	wht_mat.emission_energy_multiplier = 0.0
	engine9_strobe_mats = [red_mat, wht_mat]

	_add_box(engine9_visual, Vector3(-0.75, 3.28, -3.55), Vector3(0.65, 0.16, 0.24), red_mat)
	_add_box(engine9_visual, Vector3(0.75, 3.28, -3.55), Vector3(0.65, 0.16, 0.24), wht_mat)
	_add_box(engine9_visual, Vector3(-0.95, 3.18, 4.45), Vector3(0.32, 0.18, 0.14), red_mat)
	_add_box(engine9_visual, Vector3(0.95, 3.18, 4.45), Vector3(0.32, 0.18, 0.14), wht_mat)

	engine9_strobe_red_l = OmniLight3D.new()
	engine9_strobe_red_l.position = Vector3(-0.9, 3.55, -3.5)
	engine9_strobe_red_l.light_color = Color(1.0, 0.12, 0.10)
	engine9_strobe_red_l.omni_range = 24.0
	engine9_strobe_red_l.light_energy = 0.0
	engine9_strobe_red_l.visible = false
	engine9_visual.add_child(engine9_strobe_red_l)

	engine9_strobe_wht_l = OmniLight3D.new()
	engine9_strobe_wht_l.position = Vector3(0.9, 3.55, -3.5)
	engine9_strobe_wht_l.light_color = Color(0.86, 0.94, 1.0)
	engine9_strobe_wht_l.omni_range = 22.0
	engine9_strobe_wht_l.light_energy = 0.0
	engine9_strobe_wht_l.visible = false
	engine9_visual.add_child(engine9_strobe_wht_l)

	# Dual Front Headlights
	var hl_mat := _make_mat(Color(1.0, 0.97, 0.86), 0.1)
	hl_mat.emission_enabled = true
	hl_mat.emission = Color(1.0, 0.96, 0.82)
	hl_mat.emission_energy_multiplier = 2.8
	engine9_headlight_mats = [hl_mat]
	_add_box(engine9_visual, Vector3(-0.92, 1.05, -4.68), Vector3(0.38, 0.20, 0.08), hl_mat)
	_add_box(engine9_visual, Vector3(0.92, 1.05, -4.68), Vector3(0.38, 0.20, 0.08), hl_mat)

	engine9_headlight_l = OmniLight3D.new()
	engine9_headlight_l.position = Vector3(0.0, 1.35, -7.2)
	engine9_headlight_l.light_color = Color(1.0, 0.95, 0.82)
	engine9_headlight_l.omni_range = 22.0
	engine9_headlight_l.light_energy = 2.2
	engine9_visual.add_child(engine9_headlight_l)
	_sync_engine9_headlights()


func _sync_engine9_headlights() -> void:
	var lit := engine9_headlights_on and (weather_mode != WEATHER_DAY or is_driving_engine9)
	if engine9_headlight_l:
		engine9_headlight_l.visible = lit
	for hm in engine9_headlight_mats:
		hm.emission_energy_multiplier = 3.2 if engine9_headlights_on else 0.1


func _spawn_chief_c4() -> void:
	chief_c4_root = Node3D.new()
	chief_c4_root.name = "ChiefC4CommandRig"
	chief_c4_root.position = CHIEF_C4_SPAWN
	chief_c4_root.rotation.y = PI * 0.5  # Parallel to Engine 9, facing west toward Chavez Blvd
	world_root.add_child(chief_c4_root)

	var c4_sc := load("res://assets_v4/v11_chief_c4_truck.glb") as PackedScene
	if c4_sc != null:
		chief_c4_root.add_child(c4_sc.instantiate())
	else:
		_add_box(chief_c4_root, Vector3(0.0, 1.05, 0.0), Vector3(2.0, 2.0, 5.8), _make_mat(Color(0.75, 0.10, 0.12)))

	# Solid vehicle collider
	var sb := StaticBody3D.new()
	sb.collision_layer = 4
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(2.05, 2.1, 5.8)
	cs.shape = bx
	cs.position = Vector3(0.0, 1.05, 0.0)
	sb.add_child(cs)
	chief_c4_root.add_child(sb)

	# Interactive 1.45 m Slide-Out Extendobed Command Tray
	chief_c4_tray = Node3D.new()
	chief_c4_tray.name = "ExtendobedTray"
	chief_c4_tray.position = Vector3(0.0, 0.782, C4_TRAY_STOWED_Z)
	chief_c4_root.add_child(chief_c4_tray)

	var tray_sc := load("res://assets_v4/v11_chief_c4_tray.glb") as PackedScene
	if tray_sc != null:
		chief_c4_tray.add_child(tray_sc.instantiate())
	else:
		_add_box(chief_c4_tray, Vector3(0.0, 0.35, 0.0), Vector3(1.4, 0.7, 1.9), _make_mat(Color(0.32, 0.35, 0.40)))

	chief_c4_worklight = OmniLight3D.new()
	chief_c4_worklight.position = Vector3(0.0, 1.95, 2.9)
	chief_c4_worklight.light_color = Color(1.0, 0.90, 0.72)
	chief_c4_worklight.omni_range = 6.5
	chief_c4_worklight.light_energy = 1.6
	chief_c4_worklight.visible = false
	chief_c4_root.add_child(chief_c4_worklight)


func _spawn_amr_and_trimet() -> void:
	# 1. AMR Multnomah County Medic 309
	amr_root = Node3D.new()
	amr_root.name = "AMRMedic309"
	amr_root.position = AMR_SPAWN
	amr_root.rotation_degrees.y = -12.0
	world_root.add_child(amr_root)

	var amr_sc := load("res://assets_v4/v11_amr_ambulance.glb") as PackedScene
	if amr_sc != null:
		amr_root.add_child(amr_sc.instantiate())
	else:
		_add_box(amr_root, Vector3(0.0, 1.35, 0.0), Vector3(2.3, 2.6, 6.6), _make_mat(Color(0.94, 0.94, 0.96)))

	var amr_sb := StaticBody3D.new()
	amr_sb.collision_layer = 4
	amr_sb.collision_mask = 0
	var amr_cs := CollisionShape3D.new()
	var amr_bx := BoxShape3D.new()
	amr_bx.size = Vector3(2.3, 2.7, 6.7)
	amr_cs.shape = amr_bx
	amr_cs.position = Vector3(0.0, 1.35, 0.0)
	amr_sb.add_child(amr_cs)
	amr_root.add_child(amr_sb)

	amr_strobe_mat = _make_mat(Color(1.0, 0.16, 0.12), 0.15)
	amr_strobe_mat.emission_enabled = true
	amr_strobe_mat.emission = Color(1.0, 0.18, 0.12)
	amr_strobe_mat.emission_energy_multiplier = 0.0
	_add_box(amr_root, Vector3(0.0, 2.80, -2.2), Vector3(1.6, 0.16, 0.22), amr_strobe_mat)

	amr_strobe_l = OmniLight3D.new()
	amr_strobe_l.position = Vector3(0.0, 3.1, -2.2)
	amr_strobe_l.light_color = Color(1.0, 0.22, 0.16)
	amr_strobe_l.omni_range = 18.0
	amr_strobe_l.light_energy = 0.0
	amr_strobe_l.visible = false
	amr_root.add_child(amr_strobe_l)

	# 2. Animated TriMet Line 75 Bus cruising Southbound along SE Cesar E Chavez Blvd
	trimet_bus_root = Node3D.new()
	trimet_bus_root.name = "TriMetLine75Bus"
	trimet_bus_root.position = Vector3(CHAVEZ_X - 3.6, 0.0, trimet_bus_z)
	trimet_bus_root.rotation.y = PI  # Facing +Z (Southbound on west side of Chavez Blvd)
	world_root.add_child(trimet_bus_root)

	var bus_sc := load("res://assets_v4/v10_veh_trimet_bus.glb") as PackedScene
	if bus_sc != null:
		trimet_bus_root.add_child(bus_sc.instantiate())
	else:
		_add_box(trimet_bus_root, Vector3(0.0, 1.5, 0.0), Vector3(2.5, 3.0, 11.8), _make_mat(Color(0.10, 0.36, 0.68)))


# =============================================================================
# 5. VOLUMETRIC MULTI-CARD FIRE, RISING SMOKE, WATER STREAM & STEAM POOLS
# =============================================================================

func _make_soft_puff_texture(core_c: Color, edge_c: Color) -> ImageTexture:
	var img := Image.create(32, 32, false, Image.FORMAT_RGBA8)
	for y in range(32):
		for x in range(32):
			var dx := (float(x) - 15.5) / 15.5
			var dy := (float(y) - 15.5) / 15.5
			var d := sqrt(dx * dx + dy * dy)
			var a := clampf(1.0 - d * d, 0.0, 1.0)
			a = a * a
			var c := edge_c.lerp(core_c, clampf(1.0 - d, 0.0, 1.0))
			c.a = a
			img.set_pixel(x, y, c)
	return ImageTexture.create_from_image(img)


func _spawn_fire_system() -> void:
	_fire_root = Node3D.new()
	_fire_root.name = "StructureFire_1713"
	_fire_root.position = FIRE_TARGET_POS + Vector3(4.9, 1.8, 0.0)
	_fire_root.visible = false
	world_root.add_child(_fire_root)

	var flame_tex := _make_soft_puff_texture(Color(1.0, 0.96, 0.55, 1.0), Color(0.98, 0.24, 0.04, 0.85))
	var flame_mat := StandardMaterial3D.new()
	flame_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	flame_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	flame_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	flame_mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	flame_mat.albedo_texture = flame_tex
	flame_mat.no_depth_test = false
	flame_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED

	var rng := RandomNumberGenerator.new()
	rng.seed = 1713
	var quad := QuadMesh.new()
	quad.size = Vector2(2.6, 3.6)

	for i in range(12):
		var mi := MeshInstance3D.new()
		mi.mesh = quad
		mi.material_override = flame_mat
		var base_p := Vector3(
			rng.randf_range(-1.4, 1.2),
			rng.randf_range(-0.4, 2.8),
			rng.randf_range(-3.6, 3.6)
		)
		mi.position = base_p
		_fire_root.add_child(mi)
		_fire_cards.append({
			"node": mi,
			"base": base_p,
			"phase": rng.randf_range(0.0, TAU),
			"scale": rng.randf_range(0.85, 1.45),
		})

	var smoke_tex := _make_soft_puff_texture(Color(0.14, 0.14, 0.16, 0.88), Color(0.24, 0.24, 0.26, 0.0))
	var smoke_mat := StandardMaterial3D.new()
	smoke_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	smoke_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	smoke_mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	smoke_mat.albedo_texture = smoke_tex
	smoke_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED

	var s_quad := QuadMesh.new()
	s_quad.size = Vector2(4.2, 4.2)
	for i in range(14):
		var sm := MeshInstance3D.new()
		sm.mesh = s_quad
		sm.material_override = smoke_mat
		_fire_root.add_child(sm)
		_smoke_puffs.append({
			"node": sm,
			"t": float(i) / 14.0,
			"ox": rng.randf_range(-2.0, 1.4),
			"oz": rng.randf_range(-3.2, 3.2),
		})

	_fire_light = OmniLight3D.new()
	_fire_light.position = Vector3(2.8, 2.2, 0.0)
	_fire_light.light_color = Color(1.0, 0.44, 0.12)
	_fire_light.omni_range = 28.0
	_fire_light.light_energy = 4.5
	_fire_root.add_child(_fire_light)


func _spawn_water_and_steam_pools() -> void:
	# 1. Pressurized arching water stream (48-slot pooled MultiMesh = 1 draw call!)
	var water_mat := StandardMaterial3D.new()
	water_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	water_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	water_mat.albedo_color = Color(0.76, 0.92, 1.0, 0.88)

	var w_sph := SphereMesh.new()
	w_sph.radius = 0.14
	w_sph.height = 0.28
	w_sph.radial_segments = 6
	w_sph.rings = 4

	var w_mm := MultiMesh.new()
	w_mm.transform_format = MultiMesh.TRANSFORM_3D
	w_mm.mesh = w_sph
	w_mm.instance_count = 48
	for i in range(48):
		w_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3(0, -100, 0)))
		_water_particles.append({"alive": false, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "life": 0.0})

	_water_mm = MultiMeshInstance3D.new()
	_water_mm.name = "WaterStreamPool"
	_water_mm.multimesh = w_mm
	_water_mm.material_override = water_mat
	world_root.add_child(_water_mm)

	# 2. White knockdown steam bursts (24-slot pooled MultiMesh = 1 draw call!)
	var steam_mat := StandardMaterial3D.new()
	steam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	steam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	steam_mat.albedo_color = Color(0.92, 0.96, 1.0, 0.56)

	var st_sph := SphereMesh.new()
	st_sph.radius = 0.72
	st_sph.height = 1.44
	st_sph.radial_segments = 6
	st_sph.rings = 4

	var st_mm := MultiMesh.new()
	st_mm.transform_format = MultiMesh.TRANSFORM_3D
	st_mm.mesh = st_sph
	st_mm.instance_count = 24
	for i in range(24):
		st_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3(0, -100, 0)))
		_steam_particles.append({"alive": false, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "life": 0.0, "max_life": 1.4})

	_steam_mm = MultiMeshInstance3D.new()
	_steam_mm.name = "SteamBurstPool"
	_steam_mm.multimesh = st_mm
	_steam_mm.material_override = steam_mat
	world_root.add_child(_steam_mm)


func _spawn_rain_pool() -> void:
	# Ultra-lightweight 120-streak MultiMesh rain volume following camera in NIGHT RAIN mode
	var rain_mat := StandardMaterial3D.new()
	rain_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rain_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rain_mat.albedo_color = Color(0.66, 0.80, 1.0, 0.42)

	var r_box := BoxMesh.new()
	r_box.size = Vector3(0.025, 0.85, 0.025)

	var r_mm := MultiMesh.new()
	r_mm.transform_format = MultiMesh.TRANSFORM_3D
	r_mm.mesh = r_box
	r_mm.instance_count = 120
	var rng := RandomNumberGenerator.new()
	rng.seed = 404
	for i in range(120):
		var off := Vector3(rng.randf_range(-16.0, 16.0), rng.randf_range(0.0, 16.0), rng.randf_range(-16.0, 16.0))
		_rain_drops.append(off)
		r_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, off))

	_rain_mm = MultiMeshInstance3D.new()
	_rain_mm.name = "NightRainPool"
	_rain_mm.multimesh = r_mm
	_rain_mm.material_override = rain_mat
	_rain_mm.visible = false
	world_root.add_child(_rain_mm)


# =============================================================================
# 6. 3RD-PERSON / 1ST-PERSON ARTICULATED PF&R FIREFIGHTER + CAMERA
# =============================================================================

func _spawn_player() -> void:
	player_body = CharacterBody3D.new()
	player_body.name = "FirefighterPlayer"
	player_body.collision_layer = 8
	player_body.collision_mask = 1 | 2 | 4
	player_body.position = PLAYER_SPAWN
	world_root.add_child(player_body)

	var cs := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.34
	cap.height = 1.78
	cs.shape = cap
	cs.position = Vector3(0.0, 0.89, 0.0)
	player_body.add_child(cs)

	player_model = Node3D.new()
	player_model.name = "FirefighterModel"
	player_body.add_child(player_model)

	var ff_sc := load("res://assets_v4/hero_firefighter_pfr.glb") as PackedScene
	if ff_sc != null:
		var inst := ff_sc.instantiate() as Node3D
		player_model.add_child(inst)
		_ff_pelvis = inst.find_child("Pelvis", true, false) as Node3D
		_ff_spine = inst.find_child("Spine", true, false) as Node3D
		_ff_hip_l = inst.find_child("HipL", true, false) as Node3D
		_ff_hip_r = inst.find_child("HipR", true, false) as Node3D
		_ff_knee_l = inst.find_child("KneeL", true, false) as Node3D
		_ff_knee_r = inst.find_child("KneeR", true, false) as Node3D
		_ff_sh_l = inst.find_child("ShoulderL", true, false) as Node3D
		_ff_sh_r = inst.find_child("ShoulderR", true, false) as Node3D
		_ff_el_l = inst.find_child("ElbowL", true, false) as Node3D
		_ff_el_r = inst.find_child("ElbowR", true, false) as Node3D
		_ff_helmet = inst.find_child("Helmet", true, false) as Node3D
		_ff_scba = inst.find_child("SCBA_Pack", true, false) as Node3D
		_ff_pass_led = inst.find_child("PASS_LED", true, false) as Node3D
		_ff_tool_socket = inst.find_child("ToolSocketR", true, false) as Node3D
	else:
		# Clean procedural fallback firefighter
		var coat_mat := _make_mat(Color(0.76, 0.64, 0.42), 0.78)
		var hel_mat := _make_mat(Color(0.92, 0.76, 0.14), 0.32)
		_add_box(player_model, Vector3(0.0, 0.95, 0.0), Vector3(0.46, 0.95, 0.28), coat_mat)
		_add_box(player_model, Vector3(0.0, 1.62, 0.0), Vector3(0.28, 0.26, 0.30), hel_mat)
		_ff_tool_socket = Node3D.new()
		_ff_tool_socket.position = Vector3(0.28, 1.05, -0.35)
		player_model.add_child(_ff_tool_socket)

	# Equip real PF&R Water Nozzle & 6-ft NY Roof Hook in ToolSocketR
	if _ff_tool_socket != null:
		var noz_sc := load("res://assets_v4/e9_water_nozzle.glb") as PackedScene
		if noz_sc != null:
			_tool_nozzle = noz_sc.instantiate() as Node3D
			_tool_nozzle.rotation_degrees = Vector3(-85.0, 0.0, 0.0)
			_ff_tool_socket.add_child(_tool_nozzle)
		var hook_sc := load("res://assets_v4/pfr_ny_roof_hook.glb") as PackedScene
		if hook_sc != null:
			_tool_hook = hook_sc.instantiate() as Node3D
			_tool_hook.rotation_degrees = Vector3(-78.0, 0.0, 0.0)
			_tool_hook.visible = false
			_ff_tool_socket.add_child(_tool_hook)

	player_model.rotation.y = player_cam_yaw

	player_camera = Camera3D.new()
	player_camera.name = "MainCamera"
	player_camera.fov = 66.0
	player_camera.near = 0.12
	player_camera.far = 320.0
	player_camera.current = true
	world_root.add_child(player_camera)


# =============================================================================
# 7. SUBSYSTEM WIRING (MOBILE TOUCH, PUMP PANEL, RADIAL WHEEL, SIREN, HUD)
# =============================================================================

func _setup_subsystems_and_hud() -> void:
	siren_audio = SirenAudioSynthesizer.new()
	add_child(siren_audio)

	pump_panel = PumpPanelController.new()
	add_child(pump_panel)
	pump_panel.panel_toggled.connect(_on_pump_panel_toggled)
	pump_panel.water_source_warning.connect(func(msg: String): _show_toast(msg, 2.8))

	touch_controls = MobileTouchControls.new()
	# Read touch controls directly via polling + signals so zero duplicate key events fire!
	touch_controls.inject_input_events = false
	add_child(touch_controls)
	touch_controls.action_pressed.connect(_on_touch_action_pressed)
	touch_controls.action_released.connect(_on_touch_action_released)
	touch_controls.set_pill_active("turnouts", turnouts_on)

	# Add RadialWheelAndGamepad AFTER MobileTouchControls per its contract
	radial_wheel = RadialWheelAndGamepad.new()
	add_child(radial_wheel)
	radial_wheel.wheel_action_triggered.connect(_on_radial_or_pad_action)
	radial_wheel.controller_action.connect(_on_radial_or_pad_action)

	_build_lite_hud()


func _make_hud_box(bg: Color, border: Color, radius: int = 10, pad: int = 6) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


func _build_lite_hud() -> void:
	_hud_layer = CanvasLayer.new()
	_hud_layer.name = "LiteHUD"
	_hud_layer.layer = 10
	add_child(_hud_layer)

	var root := Control.new()
	root.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hud_layer.add_child(root)

	# 1. SCBA Scott Air-Pak Visor Vignette & Air Bar (hidden unless ON AIR)
	_scba_overlay = Control.new()
	_scba_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_scba_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_overlay.visible = false
	root.add_child(_scba_overlay)

	var visor_frame := PanelContainer.new()
	visor_frame.set_anchors_preset(Control.PRESET_FULL_RECT)
	visor_frame.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var vf_sb := StyleBoxFlat.new()
	vf_sb.bg_color = Color(0.05, 0.14, 0.22, 0.10)
	vf_sb.border_color = Color(0.02, 0.04, 0.07, 0.72)
	vf_sb.set_border_width_all(18)
	visor_frame.add_theme_stylebox_override("panel", vf_sb)
	_scba_overlay.add_child(visor_frame)

	var scba_card := PanelContainer.new()
	scba_card.position = Vector2(14.0, 96.0)
	scba_card.custom_minimum_size = Vector2(198.0, 0.0)
	scba_card.mouse_filter = Control.MOUSE_FILTER_IGNORE
	scba_card.add_theme_stylebox_override("panel", _make_hud_box(Color(0.04, 0.10, 0.16, 0.84), Color(0.32, 0.88, 1.0, 0.65), 10, 7))
	_scba_overlay.add_child(scba_card)

	var scba_vb := VBoxContainer.new()
	scba_vb.add_theme_constant_override("separation", 3)
	scba_card.add_child(scba_vb)
	_lbl_scba_psi = Label.new()
	_lbl_scba_psi.text = "SCOTT SCBA: 4500 PSI"
	_lbl_scba_psi.add_theme_font_size_override("font_size", 11)
	_lbl_scba_psi.add_theme_color_override("font_color", Color(0.45, 0.94, 1.0))
	scba_vb.add_child(_lbl_scba_psi)
	_scba_bar = ProgressBar.new()
	_scba_bar.min_value = 0.0
	_scba_bar.max_value = 4500.0
	_scba_bar.value = 4500.0
	_scba_bar.show_percentage = false
	_scba_bar.custom_minimum_size = Vector2(0, 7)
	scba_vb.add_child(_scba_bar)

	# 2. Lightweight FLIR K65 TIC Thermal Overlay (NO SubViewport — zero extra GPU pass!)
	_tic_overlay = Control.new()
	_tic_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_tic_overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tic_overlay.visible = false
	root.add_child(_tic_overlay)

	var tic_tint := ColorRect.new()
	tic_tint.set_anchors_preset(Control.PRESET_FULL_RECT)
	tic_tint.color = Color(0.08, 0.12, 0.36, 0.28)
	tic_tint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tic_overlay.add_child(tic_tint)

	var tic_hdr := PanelContainer.new()
	tic_hdr.anchor_left = 0.5
	tic_hdr.anchor_right = 0.5
	tic_hdr.offset_left = -126.0
	tic_hdr.offset_right = 126.0
	tic_hdr.offset_top = 48.0
	tic_hdr.offset_bottom = 78.0
	tic_hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tic_hdr.add_theme_stylebox_override("panel", _make_hud_box(Color(0.06, 0.08, 0.18, 0.88), Color(1.0, 0.48, 0.18, 0.85), 8, 5))
	_tic_overlay.add_child(tic_hdr)

	_lbl_tic_temp = Label.new()
	_lbl_tic_temp.text = "FLIR K65 TIC  •  AMBIENT 64°F"
	_lbl_tic_temp.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_tic_temp.add_theme_font_size_override("font_size", 11)
	_lbl_tic_temp.add_theme_color_override("font_color", Color(1.0, 0.82, 0.36))
	tic_hdr.add_child(_lbl_tic_temp)

	_tic_box = PanelContainer.new()
	_tic_box.custom_minimum_size = Vector2(72.0, 72.0)
	_tic_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var tb_sb := StyleBoxFlat.new()
	tb_sb.bg_color = Color(1.0, 0.30, 0.08, 0.16)
	tb_sb.border_color = Color(1.0, 0.72, 0.16, 0.95)
	tb_sb.set_border_width_all(2)
	tb_sb.set_corner_radius_all(6)
	_tic_box.add_theme_stylebox_override("panel", tb_sb)
	_tic_box.visible = false
	_tic_overlay.add_child(_tic_box)

	# 3. Compact Top-Left Tactical Telemetry Pill (clear of MobileTouchControls top-right pills!)
	var top_left := VBoxContainer.new()
	top_left.position = Vector2(14.0, 12.0)
	top_left.add_theme_constant_override("separation", 6)
	top_left.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(top_left)

	var stat_card := PanelContainer.new()
	stat_card.mouse_filter = Control.MOUSE_FILTER_IGNORE
	stat_card.add_theme_stylebox_override("panel", _make_hud_box(Color(0.05, 0.08, 0.13, 0.82), Color(0.95, 0.30, 0.28, 0.55), 10, 7))
	top_left.add_child(stat_card)

	var stat_vb := VBoxContainer.new()
	stat_vb.add_theme_constant_override("separation", 2)
	stat_card.add_child(stat_vb)

	_lbl_mode = Label.new()
	_lbl_mode.text = "STATION 9 LITE  •  ON FOOT"
	_lbl_mode.add_theme_font_size_override("font_size", 12)
	_lbl_mode.add_theme_color_override("font_color", Color(0.98, 0.96, 0.92))
	stat_vb.add_child(_lbl_mode)

	_lbl_stats = Label.new()
	_lbl_stats.text = "0 MPH  |  60 FPS  |  125 PSI  |  500 GAL"
	_lbl_stats.add_theme_font_size_override("font_size", 10)
	_lbl_stats.add_theme_color_override("font_color", Color(0.68, 0.84, 0.96))
	stat_vb.add_child(_lbl_stats)

	var btn_row := HBoxContainer.new()
	btn_row.add_theme_constant_override("separation", 6)
	top_left.add_child(btn_row)

	_btn_weather = _make_hud_button("SKY: DAY", Color(0.10, 0.18, 0.30, 0.86), Color(0.42, 0.78, 1.0, 0.65))
	_btn_weather.pressed.connect(func(): _apply_weather_mode(weather_mode + 1))
	btn_row.add_child(_btn_weather)

	_btn_tool = _make_hud_button("TOOL: NOZZLE", Color(0.16, 0.14, 0.22, 0.86), Color(0.98, 0.78, 0.30, 0.62))
	_btn_tool.pressed.connect(_toggle_tool)
	btn_row.add_child(_btn_tool)

	_btn_wheel = _make_hud_button("WHEEL", Color(0.28, 0.08, 0.10, 0.86), Color(1.0, 0.42, 0.38, 0.68))
	_btn_wheel.pressed.connect(func():
		if radial_wheel.is_wheel_open():
			radial_wheel.close_wheel(false)
		else:
			radial_wheel.open_wheel()
	)
	btn_row.add_child(_btn_wheel)

	# 4. Structure Fire Knockdown Progress Card (visible when DISPATCH fire active)
	_fire_bar_panel = PanelContainer.new()
	_fire_bar_panel.anchor_left = 0.5
	_fire_bar_panel.anchor_right = 0.5
	_fire_bar_panel.offset_left = -165.0
	_fire_bar_panel.offset_right = 165.0
	_fire_bar_panel.offset_top = 12.0
	_fire_bar_panel.offset_bottom = 64.0
	_fire_bar_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_bar_panel.add_theme_stylebox_override("panel", _make_hud_box(Color(0.26, 0.05, 0.04, 0.88), Color(1.0, 0.42, 0.18, 0.88), 10, 7))
	_fire_bar_panel.visible = false
	root.add_child(_fire_bar_panel)

	var fb_vb := VBoxContainer.new()
	fb_vb.add_theme_constant_override("separation", 4)
	_fire_bar_panel.add_child(fb_vb)
	_lbl_fire_status = Label.new()
	_lbl_fire_status.text = "🔥 1713 SE 39TH AVE — KNOCKDOWN 0%"
	_lbl_fire_status.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_fire_status.add_theme_font_size_override("font_size", 11)
	_lbl_fire_status.add_theme_color_override("font_color", Color(1.0, 0.90, 0.65))
	fb_vb.add_child(_lbl_fire_status)
	_fire_bar_fill = ProgressBar.new()
	_fire_bar_fill.min_value = 0.0
	_fire_bar_fill.max_value = 100.0
	_fire_bar_fill.value = 0.0
	_fire_bar_fill.show_percentage = false
	_fire_bar_fill.custom_minimum_size = Vector2(0, 8)
	fb_vb.add_child(_fire_bar_fill)

	# 5. Bottom-Center Context Prompt & Toast Banner
	_prompt_panel = PanelContainer.new()
	_prompt_panel.anchor_left = 0.5
	_prompt_panel.anchor_right = 0.5
	_prompt_panel.anchor_top = 1.0
	_prompt_panel.anchor_bottom = 1.0
	_prompt_panel.offset_left = -210.0
	_prompt_panel.offset_right = 210.0
	_prompt_panel.offset_top = -54.0
	_prompt_panel.offset_bottom = -20.0
	_prompt_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_prompt_panel.add_theme_stylebox_override("panel", _make_hud_box(Color(0.05, 0.09, 0.14, 0.86), Color(1.0, 0.80, 0.28, 0.72), 16, 6))
	_prompt_panel.visible = false
	root.add_child(_prompt_panel)

	_lbl_prompt = Label.new()
	_lbl_prompt.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_prompt.add_theme_font_size_override("font_size", 12)
	_lbl_prompt.add_theme_color_override("font_color", Color(1.0, 0.96, 0.86))
	_prompt_panel.add_child(_lbl_prompt)

	_toast_panel = PanelContainer.new()
	_toast_panel.anchor_left = 0.5
	_toast_panel.anchor_right = 0.5
	_toast_panel.anchor_top = 1.0
	_toast_panel.anchor_bottom = 1.0
	_toast_panel.offset_left = -240.0
	_toast_panel.offset_right = 240.0
	_toast_panel.offset_top = -98.0
	_toast_panel.offset_bottom = -64.0
	_toast_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_toast_panel.add_theme_stylebox_override("panel", _make_hud_box(Color(0.06, 0.16, 0.12, 0.92), Color(0.28, 0.96, 0.58, 0.82), 14, 6))
	_toast_panel.visible = false
	root.add_child(_toast_panel)

	_lbl_toast = Label.new()
	_lbl_toast.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_lbl_toast.add_theme_font_size_override("font_size", 12)
	_lbl_toast.add_theme_color_override("font_color", Color(0.92, 1.0, 0.95))
	_toast_panel.add_child(_lbl_toast)


func _make_hud_button(txt: String, bg: Color, border: Color) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	b.custom_minimum_size = Vector2(0, 28)
	b.add_theme_font_size_override("font_size", 10)
	b.add_theme_color_override("font_color", Color(0.96, 0.98, 1.0))
	b.add_theme_stylebox_override("normal", _make_hud_box(bg, border, 12, 5))
	b.add_theme_stylebox_override("hover", _make_hud_box(bg.lightened(0.14), border.lightened(0.2), 12, 5))
	b.add_theme_stylebox_override("pressed", _make_hud_box(bg.darkened(0.12), Color.WHITE, 12, 5))
	return b


func _show_toast(msg: String, dur: float = 2.6) -> void:
	if _lbl_toast:
		_lbl_toast.text = msg
	if _toast_panel:
		_toast_panel.visible = true
	_toast_timer = dur


func _on_viewport_resized() -> void:
	# Keep PumpPanelController nicely scaled even on narrow iPhone portrait screens!
	if pump_panel == null:
		return
	var vp := get_viewport()
	if vp == null:
		return
	var vp_w := vp.get_visible_rect().size.x
	var ui_root := pump_panel.get_node_or_null("PumpPanel_UI_Root")
	if ui_root != null:
		for ch in ui_root.get_children():
			if ch is CenterContainer:
				for card in ch.get_children():
					if card is PanelContainer:
						(card as PanelContainer).custom_minimum_size = Vector2(minf(760.0, maxf(320.0, vp_w - 20.0)), 0.0)


# =============================================================================
# 8. INPUT & ACTION HANDLERS (KEYBOARD, MOUSE, TOUCH & GAMEPAD)
# =============================================================================

func _unhandled_input(event: InputEvent) -> void:
	if pump_panel != null and pump_panel.is_panel_open:
		return

	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			match ke.keycode:
				KEY_F2:
					var on := touch_controls.toggle_enabled()
					_show_toast("Mobile Touch Controls: " + ("ON" if on else "OFF"))
				KEY_F:
					_toggle_drive_engine9()
				KEY_E:
					_perform_context_interact()
				KEY_G:
					_toggle_bay1_door()
				KEY_V:
					_toggle_perspective()
				KEY_B:
					_toggle_turnouts()
				KEY_O:
					_toggle_on_air()
				KEY_Y:
					_toggle_tic()
				KEY_N:
					_trigger_dispatch_fire()
				KEY_P:
					pump_panel.toggle_panel()
				KEY_T:
					_apply_weather_mode(weather_mode + 1)
				KEY_H:
					_cycle_siren()
				KEY_L:
					_toggle_strobes()
				KEY_K:
					engine9_headlights_on = not engine9_headlights_on
					_sync_engine9_headlights()
					_show_toast("Engine 9 Headlights: " + ("ON" if engine9_headlights_on else "OFF"))
				KEY_1:
					_set_active_tool(0)
				KEY_2:
					_set_active_tool(1)
				KEY_SPACE:
					if not is_driving_engine9:
						var now := Time.get_ticks_msec()
						if now - _last_space_ms <= DOUBLE_TAP_FLY_MS:
							_last_space_ms = -10000
							_toggle_superman_fly()
						else:
							_last_space_ms = now
							if not player_flying and player_body.is_on_floor():
								player_vel.y = 6.4
		if ke.keycode == KEY_J:
			siren_audio.air_horn_active = ke.pressed
		return

	# Desktop mouse look (right-drag or left-drag when mobile touch preview isn't capturing mouse)
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_RIGHT:
			_mouse_dragging = mb.pressed
	elif event is InputEventMouseMotion and _mouse_dragging:
		var mm := event as InputEventMouseMotion
		player_cam_yaw -= mm.relative.x * 0.0045
		player_cam_pitch = clampf(player_cam_pitch - mm.relative.y * 0.0038, -1.15, 1.05)


func _on_touch_action_pressed(action_name: String) -> void:
	match action_name:
		"use_spray":
			_spray_held_touch = true
			if _active_tool == 1:
				_swing_timer = 0.36
		"interact":
			_perform_context_interact()
		"drive_toggle", "exit_rig":
			_toggle_drive_engine9()
		"jump":
			_jump_held_touch = true
			if not is_driving_engine9 and not player_flying and player_body.is_on_floor():
				player_vel.y = 6.4
		"superman_fly":
			_toggle_superman_fly()
		"3p_1p":
			_toggle_perspective()
		"turnouts":
			_toggle_turnouts()
		"on_air":
			_toggle_on_air()
		"tic":
			_toggle_tic()
		"dispatch":
			_trigger_dispatch_fire()
		"pump":
			pump_panel.toggle_panel()
		"drive_gas":
			_gas_held_touch = true
		"drive_brake":
			_brake_held_touch = true
		"siren":
			_cycle_siren()
		"strobes":
			_toggle_strobes()
		"bay_door":
			_toggle_bay1_door()


func _on_touch_action_released(action_name: String) -> void:
	match action_name:
		"use_spray":
			_spray_held_touch = false
		"jump":
			_jump_held_touch = false
		"drive_gas":
			_gas_held_touch = false
		"drive_brake":
			_brake_held_touch = false


func _on_radial_or_pad_action(action_id: String) -> void:
	match action_id:
		"interact": _perform_context_interact()
		"drive_toggle": _toggle_drive_engine9()
		"turnout_toggle": _toggle_turnouts()
		"scba_toggle": _toggle_on_air()
		"tic_toggle": _toggle_tic()
		"dispatch": _trigger_dispatch_fire()
		"pump_panel": pump_panel.toggle_panel()
		"perspective": _toggle_perspective()
		"bay_door": _toggle_bay1_door()
		"siren": _cycle_siren()
		"strobes": _toggle_strobes()
		"air_horn":
			siren_audio.air_horn_active = true
			get_tree().create_timer(0.65).timeout.connect(func(): siren_audio.air_horn_active = false)
		"headlights":
			engine9_headlights_on = not engine9_headlights_on
			_sync_engine9_headlights()
		"drop_tool", "gear_menu":
			_toggle_tool()
		"deploy_safety":
			_apply_weather_mode(weather_mode + 1)


func _on_pump_panel_toggled(is_open: bool) -> void:
	touch_controls.set_modal_hidden(is_open)
	touch_controls.set_pill_active("pump", is_open)
	radial_wheel.set_shortcuts_enabled(not is_open)


# =============================================================================
# 9. GAMEPLAY ACTIONS
# =============================================================================

func _toggle_drive_engine9() -> void:
	if is_driving_engine9:
		is_driving_engine9 = false
		engine9_speed = 0.0
		siren_audio.inside_cab = false
		var exit_pos := engine9_body.global_position + engine9_body.global_transform.basis.x * 2.5
		exit_pos.y = 0.05
		player_body.global_position = exit_pos
		player_body.visible = true
		player_vel = Vector3.ZERO
		touch_controls.set_driving_mode(false)
		radial_wheel.set_driving_mode(false)
		_show_toast("Dismounted Engine 9 — On Foot")
	else:
		var dist := player_body.global_position.distance_to(engine9_body.global_position)
		if dist > 9.0:
			_show_toast("Walk closer to Engine 9 to board (%.0fm away)" % dist)
			return
		is_driving_engine9 = true
		player_flying = false
		player_body.visible = false
		siren_audio.inside_cab = false
		player_cam_yaw = engine9_body.rotation.y
		player_cam_pitch = -0.18
		touch_controls.set_driving_mode(true)
		radial_wheel.set_driving_mode(true)
		_sync_engine9_headlights()
		_show_toast("Driving Engine 9 Pierce Enforcer — Use STEER / GAS / BRAKE!")


func _toggle_bay1_door() -> void:
	bay1_open = not bay1_open
	_show_toast("Station 9 Bay 1 Door: " + ("OPENING" if bay1_open else "CLOSING"))


func _toggle_chief_c4_tray() -> void:
	chief_c4_tray_open = not chief_c4_tray_open
	if chief_c4_tray_open:
		scba_psi = 4500.0
		_show_toast("Chief C4 Extendobed Tray EXTENDED (+1.45m) • SCBA Refilled to 4500 PSI!")
	else:
		_show_toast("Chief C4 Extendobed Tray STOWED")


func _toggle_perspective() -> void:
	player_first_person = not player_first_person
	touch_controls.set_pill_active("3p_1p", player_first_person)
	if player_model:
		player_model.visible = not player_first_person
	_show_toast("Camera: " + ("FIRST PERSON (1P)" if player_first_person else "THIRD PERSON (3P)"))


func _toggle_superman_fly() -> void:
	if is_driving_engine9:
		return
	player_flying = not player_flying
	player_vel.y = 3.5 if player_flying else 0.0
	_show_toast("Superman Aerial Flight: " + ("ENGAGED" if player_flying else "OFF"))


func _toggle_turnouts() -> void:
	turnouts_on = not turnouts_on
	touch_controls.set_pill_active("turnouts", turnouts_on)
	if _ff_helmet:
		_ff_helmet.visible = turnouts_on
	if _ff_scba:
		_ff_scba.visible = turnouts_on or on_air
	_show_toast("PF&R Bunker Turnouts: " + ("DONNED" if turnouts_on else "STATION UNIFORM"))


func _toggle_on_air() -> void:
	on_air = not on_air
	touch_controls.set_pill_active("on_air", on_air)
	if _scba_overlay:
		_scba_overlay.visible = on_air
	if _ff_scba:
		_ff_scba.visible = turnouts_on or on_air
	_show_toast("3M Scott Air-Pak SCBA: " + ("ON AIR (%d PSI)" % roundi(scba_psi) if on_air else "OFF AIR"))


func _toggle_tic() -> void:
	tic_on = not tic_on
	touch_controls.set_pill_active("tic", tic_on)
	if _tic_overlay:
		_tic_overlay.visible = tic_on
	_show_toast("FLIR K65 Thermal Imaging Camera: " + ("ACTIVE" if tic_on else "STOWED"))


func _toggle_tool() -> void:
	_set_active_tool(1 - _active_tool)


func _set_active_tool(idx: int) -> void:
	_active_tool = idx % 2
	if _tool_nozzle:
		_tool_nozzle.visible = (_active_tool == 0)
	if _tool_hook:
		_tool_hook.visible = (_active_tool == 1)
	if _btn_tool:
		_btn_tool.text = "TOOL: " + ("NOZZLE" if _active_tool == 0 else "NY HOOK")
	_show_toast("Equipped: " + ("1.75\" Fog/Attack Nozzle" if _active_tool == 0 else "6-ft PF&R NY Roof Hook"))


func _cycle_siren() -> void:
	var lbl := siren_audio.cycle_siren()
	touch_controls.set_pill_active("siren", siren_audio.siren_mode > 0)
	_show_toast("Engine 9 Siren: " + lbl)


func _toggle_strobes() -> void:
	engine9_strobes_on = not engine9_strobes_on
	touch_controls.set_pill_active("strobes", engine9_strobes_on)
	_show_toast("Emergency Lightbar Strobes: " + ("ON" if engine9_strobes_on else "OFF"))


func _trigger_dispatch_fire() -> void:
	fire_active = true
	fire_completed = false
	fire_knockdown = 0.0
	if _fire_root:
		_fire_root.visible = true
	if _fire_bar_panel:
		_fire_bar_panel.visible = true
	touch_controls.set_pill_active("dispatch", true)
	engine9_strobes_on = true
	touch_controls.set_pill_active("strobes", true)
	_show_toast("BOEC BOX ALARM: 1713 SE 39TH AVE — STRUCTURE FIRE ACROSS CHAVEZ BLVD!", 4.0)


func _update_context_prompt() -> void:
	_context_action_id = ""
	var label_txt := ""
	var touch_short := "ACT"

	if is_driving_engine9:
		if engine9_body.global_position.distance_to(BAY1_DOOR_POS) < 12.0:
			_context_action_id = "bay_door"
			label_txt = "[G] " + ("Close" if bay1_open else "Open") + " Station 9 Bay 1 Door"
	else:
		var p := player_body.global_position
		# 1. Curbside Fire Hydrants
		for i in range(hydrant_positions.size()):
			if p.distance_to(hydrant_positions[i]) < 3.4:
				_context_action_id = "hydrant_%d" % i
				if hydrant_connected and hydrant_connected_idx == i:
					label_txt = "[E] Disconnect 5\" LDH Hydrant Supply"
					touch_short = "UNHOOK LDH"
				else:
					label_txt = "[E] Connect Hydrant (68 PSI / 1,500 GPM)"
					touch_short = "HYDRANT"
				break

		# 2. Chief C4 Slide-Out Extendobed Tray (rear of Chief C4)
		if _context_action_id == "" and chief_c4_root != null:
			var rear_world := chief_c4_root.to_global(Vector3(0.0, 0.8, 2.8))
			if p.distance_to(rear_world) < 3.8:
				_context_action_id = "chief_c4_tray"
				label_txt = "[E] " + ("Stow" if chief_c4_tray_open else "Slide Out") + " Chief C4 Tray (+SCBA Refill)"
				touch_short = "C4 TRAY"

		# 3. Engine 9 Pump Panel (driver-side midship)
		if _context_action_id == "" and engine9_body != null:
			var pump_world := engine9_body.to_global(Vector3(-1.5, 1.1, -0.5))
			if p.distance_to(pump_world) < 3.2:
				_context_action_id = "pump_panel"
				label_txt = "[E / P] Operate Engine 9 1500 GPM Pump Panel"
				touch_short = "PUMP PANEL"

		# 4. Station 9 Bay 1 Overhead Door
		if _context_action_id == "" and p.distance_to(BAY1_DOOR_POS) < 5.0:
			_context_action_id = "bay_door"
			label_txt = "[E / G] " + ("Close" if bay1_open else "Open") + " Bay 1 Overhead Door"
			touch_short = "BAY DOOR"

	touch_controls.set_context_label(touch_short)
	radial_wheel.set_proximity_context(
		player_body.global_position.distance_to(engine9_body.global_position) < 6.0,
		engine9_body.global_position.distance_to(BAY1_DOOR_POS) < 16.0
	)
	if label_txt != "":
		_lbl_prompt.text = radial_wheel.format_prompt(label_txt)
		_prompt_panel.visible = true
	else:
		_prompt_panel.visible = false


func _perform_context_interact() -> void:
	_update_context_prompt()
	if _context_action_id.begins_with("hydrant_"):
		var idx := int(_context_action_id.substr(8))
		if hydrant_connected and hydrant_connected_idx == idx:
			hydrant_connected = false
			hydrant_connected_idx = -1
			pump_panel.set_hydrant_supply(false, 0.0)
			if ldh_hose_mesh:
				ldh_hose_mesh.visible = false
			_show_toast("Disconnected 5\" LDH Hydrant Supply")
		else:
			hydrant_connected = true
			hydrant_connected_idx = idx
			pump_panel.set_hydrant_supply(true, 68.0)
			pump_panel.set_intake("hydrant", true)
			_show_toast("HYDRANT CONNECTED — Pump Charged to 68 PSI / 1,500 GPM!", 3.2)
	elif _context_action_id == "chief_c4_tray":
		_toggle_chief_c4_tray()
	elif _context_action_id == "pump_panel":
		pump_panel.toggle_panel(1)
	elif _context_action_id == "bay_door":
		_toggle_bay1_door()
	else:
		# Handy fallback: if near Engine 9, open Pump Panel; otherwise toggle Bay 1
		if not is_driving_engine9 and player_body.global_position.distance_to(engine9_body.global_position) < 5.5:
			pump_panel.toggle_panel(1)
		else:
			_toggle_bay1_door()


# =============================================================================
# 10. MAIN FRAME LOOP (60 FPS MOBILE BUDGET)
# =============================================================================

func _process(delta: float) -> void:
	var dt := minf(delta, 0.05)
	_time += dt
	_fps_smooth = lerpf(_fps_smooth, 1.0 / maxf(delta, 0.001), 0.1)

	# Emit [BOOT_READY] after 2 rendered frames for the Linux dmesg boot console!
	if not _boot_ready_sent:
		_boot_frames += 1
		if _boot_frames >= 2:
			_boot_ready_sent = true
			print("[BOOT_READY] Station 9 iPhone Lite WebGL2 online — 60 FPS sandbox ready!")

	# Consume touch look drag & gamepad right-stick look
	var look_px := touch_controls.consume_look_delta()
	if look_px != Vector2.ZERO:
		player_cam_yaw -= look_px.x * 0.0052
		player_cam_pitch = clampf(player_cam_pitch - look_px.y * 0.0044, -1.15, 1.05)

	var pad := radial_wheel.get_gamepad_axes()
	var pad_look: Vector2 = pad["look_vec"]
	if pad_look != Vector2.ZERO:
		player_cam_yaw -= pad_look.x * 2.4 * dt
		player_cam_pitch = clampf(player_cam_pitch - pad_look.y * 1.9 * dt, -1.15, 1.05)

	# Step Bay 1 door, Chief C4 tray, TriMet bus, strobes, fire, water, steam, rain
	_step_bay1_and_c4(dt)
	_step_trimet_bus(dt)
	_step_strobes(dt)
	_step_ldh_hose()
	_step_fire_and_smoke(dt)
	_step_water_and_steam(dt, pad)
	_step_rain(dt)

	# Step SCBA air consumption when ON AIR
	if on_air and scba_psi > 0.0:
		scba_psi = maxf(0.0, scba_psi - 18.0 * dt)
		_scba_bar.value = scba_psi
		_lbl_scba_psi.text = "SCOTT SCBA: %d PSI" % roundi(scba_psi)
		if scba_psi <= 900.0:
			_lbl_scba_psi.add_theme_color_override("font_color", Color(1.0, 0.36, 0.28))
		else:
			_lbl_scba_psi.add_theme_color_override("font_color", Color(0.45, 0.94, 1.0))

	# Step Toast & TIC projection
	if _toast_timer > 0.0:
		_toast_timer -= dt
		if _toast_timer <= 0.0 and _toast_panel:
			_toast_panel.visible = false
	_step_tic_overlay()

	# Throttled 8 Hz HUD & context prompt refresh
	_hud_accum += dt
	if _hud_accum >= 0.12:
		_hud_accum = 0.0
		_update_context_prompt()
		_refresh_hud_text()


func _physics_process(delta: float) -> void:
	var dt := minf(delta, 0.05)
	if pump_panel != null and pump_panel.is_panel_open:
		_update_camera(dt)
		return

	var pad := radial_wheel.get_gamepad_axes()
	if is_driving_engine9:
		_step_engine9_drive(dt, pad)
	else:
		_step_player_move(dt, pad)
	_update_camera(dt)


func _step_player_move(dt: float, pad: Dictionary) -> void:
	var move_2d := Vector2.ZERO
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
		move_2d.y -= 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		move_2d.y += 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		move_2d.x -= 1.0
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		move_2d.x += 1.0

	var t_mv := touch_controls.get_move_vector()
	if t_mv.length() > 0.01:
		move_2d += t_mv
	var p_mv: Vector2 = pad["move_vec"]
	if p_mv.length() > 0.01:
		move_2d += p_mv
	if move_2d.length() > 1.0:
		move_2d = move_2d.normalized()

	var sprinting := Input.is_key_pressed(KEY_SHIFT) or touch_controls.is_sprinting() or bool(pad["sprint"])
	var yaw_basis := Basis(Vector3.UP, player_cam_yaw)
	var fwd := -yaw_basis.z
	var right := yaw_basis.x
	var wish_dir := (right * move_2d.x + fwd * (-move_2d.y))

	if player_flying:
		var fly_spd := 22.0 if sprinting else 12.0
		var v_up := 0.0
		if Input.is_key_pressed(KEY_SPACE) or _jump_held_touch:
			v_up += 1.0
		if Input.is_key_pressed(KEY_C) or Input.is_key_pressed(KEY_CTRL):
			v_up -= 1.0
		player_vel = player_vel.lerp(wish_dir * fly_spd + Vector3(0.0, v_up * 10.0, 0.0), 8.0 * dt)
		player_body.velocity = player_vel
		player_body.move_and_slide()
		player_body.position.y = clampf(player_body.position.y, 0.02, 46.0)
	else:
		var spd := 7.8 if sprinting else 4.6
		var horiz := wish_dir * spd
		player_vel.x = lerpf(player_vel.x, horiz.x, 12.0 * dt)
		player_vel.z = lerpf(player_vel.z, horiz.z, 12.0 * dt)
		if not player_body.is_on_floor():
			player_vel.y -= 18.0 * dt
		elif player_vel.y < 0.0:
			player_vel.y = -0.2
		player_body.velocity = player_vel
		player_body.move_and_slide()
		player_vel = player_body.velocity

	# Clamp inside the 260m neighborhood block
	player_body.position.x = clampf(player_body.position.x, -WORLD_HALF_EXTENT - 20.0, WORLD_HALF_EXTENT - 20.0)
	player_body.position.z = clampf(player_body.position.z, -WORLD_HALF_EXTENT, WORLD_HALF_EXTENT)

	# Rotate character toward movement or aim direction
	var spraying := _is_spraying_now(pad)
	var h_speed := Vector2(player_vel.x, player_vel.z).length()
	if spraying or player_first_person:
		player_model.rotation.y = lerp_angle(player_model.rotation.y, player_cam_yaw, 14.0 * dt)
	elif h_speed > 0.35:
		var target_yaw := atan2(-player_vel.x, -player_vel.z)
		player_model.rotation.y = lerp_angle(player_model.rotation.y, target_yaw, 11.0 * dt)

	_animate_firefighter_limbs(dt, h_speed, spraying)


func _animate_firefighter_limbs(dt: float, h_speed: float, spraying: bool) -> void:
	if _swing_timer > 0.0:
		_swing_timer = maxf(0.0, _swing_timer - dt)
	var moving := h_speed > 0.35 and not player_flying
	if moving:
		_walk_phase += dt * (4.6 + h_speed * 1.15)
	var sw := sin(_walk_phase) * clampf(h_speed / 5.0, 0.0, 1.15) if moving else 0.0
	if _ff_hip_l:
		_ff_hip_l.rotation.x = lerpf(_ff_hip_l.rotation.x, sw * 0.62, 12.0 * dt)
	if _ff_hip_r:
		_ff_hip_r.rotation.x = lerpf(_ff_hip_r.rotation.x, -sw * 0.62, 12.0 * dt)
	if _ff_knee_l:
		_ff_knee_l.rotation.x = lerpf(_ff_knee_l.rotation.x, maxf(0.0, -sw * 0.72), 12.0 * dt)
	if _ff_knee_r:
		_ff_knee_r.rotation.x = lerpf(_ff_knee_r.rotation.x, maxf(0.0, sw * 0.72), 12.0 * dt)
	if _ff_sh_l:
		var target_l := -0.75 if spraying else (-sw * 0.45)
		_ff_sh_l.rotation.x = lerpf(_ff_sh_l.rotation.x, target_l, 12.0 * dt)
	if _ff_sh_r:
		var swing_add := -sin(_swing_timer * PI / 0.36) * 1.35 if _swing_timer > 0.0 else 0.0
		var target_r := (-0.95 + clampf(player_cam_pitch * 0.6, -0.45, 0.45)) if spraying else (sw * 0.45 + swing_add)
		_ff_sh_r.rotation.x = lerpf(_ff_sh_r.rotation.x, target_r, 14.0 * dt)
	if _ff_el_r:
		_ff_el_r.rotation.x = lerpf(_ff_el_r.rotation.x, -0.42 if spraying else -0.18, 12.0 * dt)
	if _ff_el_l:
		_ff_el_l.rotation.x = lerpf(_ff_el_l.rotation.x, -0.48 if spraying else -0.18, 12.0 * dt)
	if _ff_spine:
		_ff_spine.rotation.x = lerpf(_ff_spine.rotation.x, 0.28 if player_flying else 0.0, 8.0 * dt)


func _step_engine9_drive(dt: float, pad: Dictionary) -> void:
	var drv := touch_controls.get_drive_inputs()
	var throttle := maxf(float(drv["throttle"]), float(pad["throttle"]))
	var brake := maxf(float(drv["brake"]), float(pad["brake"]))
	var steer := float(drv["steer"])
	if absf(float(pad["steer"])) > absf(steer):
		steer = float(pad["steer"])

	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP) or _gas_held_touch:
		throttle = 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN) or _brake_held_touch:
		brake = 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		steer = -1.0
	elif Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		steer = 1.0

	# Pierce Enforcer smooth diesel torque & air brakes
	if throttle > 0.05:
		engine9_speed = move_toward(engine9_speed, 21.0 * throttle, 8.2 * dt)
	elif brake > 0.05:
		if engine9_speed > 0.5:
			engine9_speed = move_toward(engine9_speed, 0.0, 14.5 * dt)
		else:
			engine9_speed = move_toward(engine9_speed, -7.5 * brake, 5.5 * dt)
	else:
		engine9_speed = move_toward(engine9_speed, 0.0, 4.2 * dt)

	engine9_steer_angle = lerpf(engine9_steer_angle, steer, 7.5 * dt)
	var speed_factor := clampf(absf(engine9_speed) / 3.8, 0.0, 1.0)
	var dir_sign := 1.0 if engine9_speed >= 0.0 else -1.0
	var yaw_rate := -engine9_steer_angle * 1.15 * speed_factor * dir_sign
	engine9_body.rotation.y += yaw_rate * dt

	var fwd := -engine9_body.global_transform.basis.z
	engine9_body.velocity = fwd * engine9_speed
	engine9_body.move_and_slide()
	engine9_body.position.y = 0.0
	engine9_body.position.x = clampf(engine9_body.position.x, -WORLD_HALF_EXTENT - 14.0, WORLD_HALF_EXTENT - 26.0)
	engine9_body.position.z = clampf(engine9_body.position.z, -WORLD_HALF_EXTENT + 6.0, WORLD_HALF_EXTENT - 6.0)

	# Subtle cab suspension roll & pitch
	if engine9_visual:
		var target_roll := engine9_steer_angle * clampf(engine9_speed / 18.0, -1.0, 1.0) * 0.045
		var target_pitch := (throttle * 0.018) - (brake * 0.024 if engine9_speed > 0.5 else 0.0)
		engine9_visual.rotation.z = lerpf(engine9_visual.rotation.z, target_roll, 6.0 * dt)
		engine9_visual.rotation.x = lerpf(engine9_visual.rotation.x, target_pitch, 6.0 * dt)

	# Gently follow rig heading with chase cam unless user is dragging
	if not _mouse_dragging:
		player_cam_yaw = lerp_angle(player_cam_yaw, engine9_body.rotation.y, 2.8 * dt)
	player_body.global_position = engine9_body.global_position


func _update_camera(dt: float) -> void:
	if is_driving_engine9:
		var rig_pos := engine9_body.global_position + Vector3(0.0, 3.2, 0.0)
		var cam_basis := Basis(Vector3.UP, player_cam_yaw) * Basis(Vector3.RIGHT, player_cam_pitch)
		var desired := rig_pos + cam_basis.z * 11.8 + Vector3(0.0, 2.2, 0.0)
		desired.y = maxf(desired.y, 1.1)
		player_camera.global_position = player_camera.global_position.lerp(desired, 9.0 * dt)
		player_camera.look_at(rig_pos + (-engine9_body.global_transform.basis.z) * 3.5, Vector3.UP)
		return

	var cam_basis := Basis(Vector3.UP, player_cam_yaw) * Basis(Vector3.RIGHT, player_cam_pitch)
	if player_first_person:
		var eye := player_body.global_position + Vector3(0.0, 1.62, 0.0)
		player_camera.global_position = eye
		player_camera.global_transform.basis = cam_basis
		return

	# Wall-safe left-of-center 3rd-person over-the-shoulder camera
	var pivot := player_body.global_position + Vector3(0.0, 1.58, 0.0)
	var desired_pos := pivot + cam_basis.z * 3.9 + cam_basis.x * 0.58 + Vector3(0.0, 0.25, 0.0)
	var space := get_world_3d().direct_space_state
	if space != null:
		var q := PhysicsRayQueryParameters3D.create(pivot, desired_pos, 1 | 2)
		var hit := space.intersect_ray(q)
		if not hit.is_empty():
			var hp: Vector3 = hit["position"]
			desired_pos = pivot.lerp(hp, 0.84)
	desired_pos.y = maxf(desired_pos.y, 0.35)
	player_camera.global_position = player_camera.global_position.lerp(desired_pos, 14.0 * dt)
	player_camera.look_at(pivot - cam_basis.z * 6.0, Vector3.UP)


func _step_bay1_and_c4(dt: float) -> void:
	var target_h := BAY1_OPEN_HEIGHT if bay1_open else 0.0
	if absf(bay1_height - target_h) > 0.005:
		bay1_height = move_toward(bay1_height, target_h, 3.4 * dt)
		bay1_door_body.position.y = bay1_height

	var target_f := 1.0 if chief_c4_tray_open else 0.0
	if absf(chief_c4_tray_frac - target_f) > 0.002:
		chief_c4_tray_frac = move_toward(chief_c4_tray_frac, target_f, 1.15 * dt)
		if chief_c4_tray:
			chief_c4_tray.position.z = C4_TRAY_STOWED_Z + chief_c4_tray_frac * C4_TRAY_EXTEND_M
	if chief_c4_worklight:
		chief_c4_worklight.visible = chief_c4_tray_frac > 0.15


func _step_trimet_bus(dt: float) -> void:
	if trimet_bus_root == null:
		return
	var bus_pos := trimet_bus_root.global_position
	var blocked := false
	for check_p: Vector3 in [engine9_body.global_position, player_body.global_position]:
		var dz := check_p.z - bus_pos.z
		var dx := absf(check_p.x - bus_pos.x)
		if dx < 4.0 and dz > -3.0 and dz < 16.5:
			blocked = true
			break
	if not blocked:
		trimet_bus_z += 9.5 * dt
		if trimet_bus_z > 118.0:
			trimet_bus_z = -118.0
		trimet_bus_root.position.z = trimet_bus_z


func _step_strobes(_dt: float) -> void:
	var phase := fmod(_time * 7.2, 2.0)
	var red_on := engine9_strobes_on and phase < 1.0
	var wht_on := engine9_strobes_on and phase >= 1.0
	if engine9_strobe_mats.size() >= 2:
		engine9_strobe_mats[0].emission_energy_multiplier = 6.5 if red_on else 0.0
		engine9_strobe_mats[1].emission_energy_multiplier = 6.5 if wht_on else 0.0
	var light_boost := 4.8 if weather_mode == WEATHER_NIGHT_RAIN else 2.2
	if engine9_strobe_red_l:
		engine9_strobe_red_l.visible = red_on
		engine9_strobe_red_l.light_energy = light_boost if red_on else 0.0
	if engine9_strobe_wht_l:
		engine9_strobe_wht_l.visible = wht_on
		engine9_strobe_wht_l.light_energy = light_boost * 0.9 if wht_on else 0.0

	var amr_flash := fire_active and fmod(_time * 5.6 + 0.5, 2.0) < 1.0
	if amr_strobe_mat:
		amr_strobe_mat.emission_energy_multiplier = 5.5 if amr_flash else 0.0
	if amr_strobe_l:
		amr_strobe_l.visible = amr_flash
		amr_strobe_l.light_energy = 3.2 if amr_flash else 0.0


func _step_ldh_hose() -> void:
	if not hydrant_connected or hydrant_connected_idx < 0 or ldh_hose_mesh == null:
		return
	var a: Vector3 = hydrant_positions[hydrant_connected_idx] + Vector3(0.0, 0.14, 0.0)
	var b: Vector3 = engine9_body.global_position + Vector3(0.0, 0.25, 0.0)
	var diff := b - a
	var dist := diff.length()
	if dist > 45.0:
		hydrant_connected = false
		hydrant_connected_idx = -1
		pump_panel.set_hydrant_supply(false, 0.0)
		ldh_hose_mesh.visible = false
		_show_toast("Engine 9 drove out of LDH hose range — Hydrant disconnected!")
		return
	ldh_hose_mesh.visible = true
	ldh_hose_mesh.global_position = (a + b) * 0.5
	ldh_hose_mesh.scale = Vector3(1.0, maxf(0.1, dist), 1.0)
	var up_dir := diff.normalized()
	var side := up_dir.cross(Vector3.UP)
	if side.length_squared() < 0.001:
		side = Vector3.RIGHT
	else:
		side = side.normalized()
	var fwd := side.cross(up_dir).normalized()
	ldh_hose_mesh.global_transform.basis = Basis(side, up_dir, fwd)


func _step_fire_and_smoke(dt: float) -> void:
	if not fire_active or _fire_root == null:
		return
	var intensity := clampf(1.0 - fire_knockdown / 100.0, 0.0, 1.0)
	if intensity <= 0.01:
		_fire_root.visible = false
		return

	for entry in _fire_cards:
		var n: Node3D = entry["node"]
		var ph: float = entry["phase"]
		var base_p: Vector3 = entry["base"]
		var sc: float = entry["scale"] * (0.25 + 0.95 * intensity)
		var flick := 0.85 + 0.28 * sin(_time * 11.5 + ph)
		n.position = base_p + Vector3(0.0, 0.22 * sin(_time * 7.2 + ph), 0.0)
		n.scale = Vector3(sc * flick, sc * (0.9 + 0.25 * cos(_time * 9.0 + ph)), sc)

	for sp in _smoke_puffs:
		var t: float = fmod(float(sp["t"]) + dt * 0.24, 1.0)
		sp["t"] = t
		var sn: Node3D = sp["node"]
		var rise := t * 14.5
		var s_sc := (0.65 + t * 2.1) * (0.35 + 0.75 * intensity)
		sn.position = Vector3(float(sp["ox"]) + t * 2.2, 2.5 + rise, float(sp["oz"]) + sin(_time + t * 5.0) * 0.8)
		sn.scale = Vector3(s_sc, s_sc, s_sc)

	if _fire_light:
		_fire_light.light_energy = (3.6 + 1.4 * sin(_time * 16.0)) * intensity


func _is_spraying_now(pad: Dictionary) -> bool:
	if is_driving_engine9 or _active_tool != 0:
		return false
	if pump_panel != null and pump_panel.is_panel_open:
		return false
	var lmb := Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT) and not touch_controls.is_enabled()
	return _spray_held_touch or lmb or bool(pad["primary_use"])


func _step_water_and_steam(dt: float, pad: Dictionary) -> void:
	var spraying := _is_spraying_now(pad)
	var psi := 0.0
	if spraying:
		psi = pump_panel.consume_water("preconnect_1", dt)
		if psi > 8.0:
			_water_spawn_accum += dt * 36.0
			while _water_spawn_accum >= 1.0:
				_water_spawn_accum -= 1.0
				_spawn_water_droplet(psi)

	var w_mm := _water_mm.multimesh
	var fire_center := FIRE_TARGET_POS + Vector3(4.5, 2.6, 0.0)
	for i in range(_water_particles.size()):
		var wp: Dictionary = _water_particles[i]
		if not bool(wp["alive"]):
			continue
		var life: float = float(wp["life"]) - dt
		if life <= 0.0:
			wp["alive"] = false
			w_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3(0, -100, 0)))
			continue
		var vel: Vector3 = wp["vel"]
		vel.y -= 13.5 * dt
		var pos: Vector3 = wp["pos"] + vel * dt
		wp["pos"] = pos
		wp["vel"] = vel
		wp["life"] = life

		# Check physical fire impact & steam knockdown at 1713 SE 39th Ave!
		if fire_active and not fire_completed and pos.distance_to(fire_center) < 7.8:
			fire_knockdown = minf(100.0, fire_knockdown + 1.55)
			_spawn_steam_puff(pos)
			wp["alive"] = false
			w_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3(0, -100, 0)))
			if fire_knockdown >= 100.0:
				fire_completed = true
				fire_active = false
				if _fire_root:
					_fire_root.visible = false
				touch_controls.set_pill_active("dispatch", false)
				_show_toast("🔥 FIRE KNOCKED DOWN — 1713 SE 39TH AVE LOSS STOPPED! (100%)", 5.0)
			continue

		if pos.y <= 0.05:
			wp["alive"] = false
			w_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3(0, -100, 0)))
			continue
		var drop_sc := 0.8 + (1.4 - life) * 0.65
		w_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3(drop_sc, drop_sc, drop_sc)), pos))

	# Step white knockdown steam bursts
	var st_mm := _steam_mm.multimesh
	for i in range(_steam_particles.size()):
		var sp: Dictionary = _steam_particles[i]
		if not bool(sp["alive"]):
			continue
		var life: float = float(sp["life"]) - dt
		if life <= 0.0:
			sp["alive"] = false
			st_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3(0, -100, 0)))
			continue
		sp["life"] = life
		var pos: Vector3 = sp["pos"] + (sp["vel"] as Vector3) * dt
		sp["pos"] = pos
		var frac := 1.0 - (life / float(sp["max_life"]))
		var sc := 0.6 + frac * 1.9
		st_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3(sc, sc, sc)), pos))


func _spawn_water_droplet(psi: float) -> void:
	for i in range(_water_particles.size()):
		var wp: Dictionary = _water_particles[i]
		if not bool(wp["alive"]):
			var aim_basis := Basis(Vector3.UP, player_cam_yaw) * Basis(Vector3.RIGHT, player_cam_pitch + 0.14)
			var dir := (-aim_basis.z + Vector3(randf_range(-0.03, 0.03), randf_range(-0.02, 0.03), randf_range(-0.03, 0.03))).normalized()
			var origin := player_body.global_position + Vector3(0.0, 1.32, 0.0) + (-aim_basis.z) * 0.85
			var speed := clampf(16.0 + (psi / 125.0) * 12.0, 14.0, 32.0)
			wp["alive"] = true
			wp["pos"] = origin
			wp["vel"] = dir * speed
			wp["life"] = 1.45
			return


func _spawn_steam_puff(at_pos: Vector3) -> void:
	for i in range(_steam_particles.size()):
		var sp: Dictionary = _steam_particles[i]
		if not bool(sp["alive"]):
			sp["alive"] = true
			sp["pos"] = at_pos + Vector3(randf_range(-0.6, 0.6), 0.2, randf_range(-0.6, 0.6))
			sp["vel"] = Vector3(randf_range(-0.6, 0.6), randf_range(2.6, 4.2), randf_range(-0.6, 0.6))
			sp["life"] = 1.35
			sp["max_life"] = 1.35
			return


func _step_rain(dt: float) -> void:
	if _rain_mm == null or not _rain_mm.visible:
		return
	var cam_p := player_camera.global_position
	var r_mm := _rain_mm.multimesh
	for i in range(_rain_drops.size()):
		var d: Vector3 = _rain_drops[i]
		d.y -= 18.0 * dt
		if d.y < 0.0:
			d.y += 16.0
		_rain_drops[i] = d
		r_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, Vector3(cam_p.x + d.x, d.y, cam_p.z + d.z)))


func _step_tic_overlay() -> void:
	if not tic_on or _tic_box == null:
		return
	if fire_active:
		var hotspot_world := FIRE_TARGET_POS + Vector3(4.8, 2.8, 0.0)
		var temp_f := roundi(lerpf(1140.0, 165.0, fire_knockdown / 100.0))
		_lbl_tic_temp.text = "FLIR K65 TIC  •  HOTSPOT %d°F (1713 SE 39TH)" % temp_f
		if not player_camera.is_position_behind(hotspot_world):
			var screen_pt := player_camera.unproject_position(hotspot_world)
			_tic_box.position = screen_pt - Vector2(36.0, 36.0)
			_tic_box.visible = true
		else:
			_tic_box.visible = false
	else:
		_lbl_tic_temp.text = "FLIR K65 TIC  •  AMBIENT 64°F (NO ACTIVE FIRE)"
		_tic_box.visible = false


func _refresh_hud_text() -> void:
	var mode_str := "ENGINE 9" if is_driving_engine9 else ("FLYING" if player_flying else "ON FOOT")
	if is_driving_engine9 and siren_audio.siren_mode > 0:
		mode_str += " [" + siren_audio.get_siren_label() + "]"
	_lbl_mode.text = "STATION 9 LITE  •  " + mode_str

	var spd_mps := absf(engine9_speed) if is_driving_engine9 else Vector2(player_vel.x, player_vel.z).length()
	var mph := roundi(spd_mps * 2.23694)
	_lbl_stats.text = "%d MPH  |  %d FPS  |  %d PSI  |  %d GAL" % [
		mph,
		roundi(_fps_smooth),
		roundi(pump_panel.master_discharge_psi),
		roundi(pump_panel.tank_gal),
	]

	if _fire_bar_panel and _fire_bar_panel.visible:
		_fire_bar_fill.value = fire_knockdown
		if fire_completed:
			_lbl_fire_status.text = "✅ 1713 SE 39TH AVE — KNOCKDOWN 100% (LOSS STOPPED)"
		else:
			_lbl_fire_status.text = "🔥 1713 SE 39TH AVE — KNOCKDOWN %d%%" % roundi(fire_knockdown)
