class_name ScenePerimeterAndLighting
extends Node3D
## V11-J1 AUTHENTIC PF&R SCENE SAFETY, NIGHT WORKLIGHTS, ROAD FLARES & FIRE-LINE PERIMETER
##
## Ultra-lean Apple M2 Metal 4.0 Forward+ emergency scene-control toolkit for Portland Fire & Rescue:
##   1. Flickering Crimson Emergency Road Flares (Orion 30-min highway fusees, FIFO ring buffer cap 12):
##      - Waxed-red cardboard cylinder on angled wire stand grounded via WorldData.sample_height
##      - Pulsing magenta-red flame core + glow halo + rising sparks/smoke (CPUParticles3D, Layer 4, 120 m cull)
##      - 1 shared pooled shadowless red OmniLight3D tracking the active flare cluster centroid
##      - 5-flare diagonal highway lane-closure taper behind Engine 9 (`deploy_flare_pattern_behind_rig`)
##   2. Telescoping PF&R Portable LED Scene Floodlight Tripods (FIFO ring buffer cap 2, height = 2.45 m):
##      - Yellow/black 3-stage aluminum tripod + base battery pack + twin articulated 5600K LED floodlight heads
##      - 1 pooled shadowless SpotLight3D per active tripod (strictly <= 2 active SpotLight3Ds total!)
##      - Automatically aims along `aim_dir` toward the crash, fire, breach, or patient
##   3. Interactive "FIRE LINE — DO NOT CROSS" Yellow Perimeter Tape & Reflective Stanchions (cap 8 posts):
##      - Heavy octagonal rubber base + high-vis orange shaft + twin retroreflective yellow collars
##      - Automatically stretches a catenary-sagging yellow/black "FIRE LINE — DO NOT CROSS" ribbon mesh
##        with subtle wind-flutter shader whenever consecutive posts are placed within 18 m
##      - One-action `deploy_scene_safety_kit` for MVC / Car-Into-Building / Gas Leak / Night Structure Fire
##   4. Engine 9 Automatic Yellow Aluminum Serrated Wheel Chocks (`update_engine9_wheel_chocks`):
##      - Auto-places a pair of serrated cast-aluminum yellow wheel chocks fore & aft of Engine 9's
##        left-rear dual tire whenever parked (`abs(speed_mps) < 0.15` and `not is_driven`, or `pump_engaged`),
##        grounded cleanly to tire contact height, and auto-stows the instant Engine 9 rolls!
##
## Render Layers & GPU Budget:
##   - Hardware meshes: Visual Layer 1 (`layers = 1`), `visibility_range_end = 140.0`, shadow-off
##   - Flare sparks/smoke: Visual Layer 4 (`layers = 8`, excluded from Engine 9 mirrors), `visibility_range_end = 120.0`
##   - Lights: Strictly shadowless pooled lights ONLY (max 2 SpotLight3Ds + 1 OmniLight3D total)

signal safety_item_deployed(item_id: String, label: String, world_pos: Vector3)
signal wheel_chocks_changed(deployed: bool)
signal scene_safety_cleared()

const LAYER_WORLD: int = 1                # Visual Layer 1 (hardware, seen by all cameras)
const LAYER_VFX: int = 8                  # Visual Layer 4 (bit 3 = 8; seen by main cams, excluded from mirrors)
const LIGHT_CULL_MASK: int = 0xFFFFFFFB   # Exclude Layer 3 (Engine 9 1P cab interior)

const HARDWARE_VIS_END_M: float = 140.0
const HARDWARE_VIS_MARGIN_M: float = 14.0
const SPARK_VIS_END_M: float = 120.0
const SPARK_VIS_MARGIN_M: float = 12.0

const MAX_FLARES: int = 12
const MAX_TRIPODS: int = 2
const MAX_POSTS: int = 8

const TRIPOD_HEIGHT_M: float = 2.45
const TAPE_MAX_SPAN_M: float = 18.0
const TAPE_MIN_SPAN_M: float = 0.35
const TAPE_TIE_HEIGHT_M: float = 0.95
const TAPE_WIDTH_M: float = 0.084
const TAPE_SUBDIV: int = 18
const TAPE_TEX_W: int = 512
const TAPE_TEX_H: int = 64

const FLARE_GROUND_LIFT_M: float = 0.016
const TRIPOD_GROUND_LIFT_M: float = 0.015
const POST_GROUND_LIFT_M: float = 0.015
const CHOCK_PARKED_SPEED_MPS: float = 0.15

# Measured left-rear dual tire contact patch on scaled `engine9_exterior_pierce.glb`
# (outer tire face X = -1.05, inner dual X = -0.53, axle Z = +2.46, tread ground contact Z = [2.24, 2.66])
const E9_LR_TIRE_X: float = -0.86
const E9_CHOCK_FORE_Z: float = 2.00       # Wedge front toe kisses front tire arc at Z = +2.15
const E9_CHOCK_AFT_Z: float = 2.92        # Wedge front toe kisses rear tire arc at Z = +2.77

const CYCLE_ORDER: Array[String] = ["flare", "tripod", "tape_post"]

const TAPE_SHADER_CODE := """shader_type spatial;
render_mode cull_disabled, diffuse_burley, specular_schlick_ggx;

uniform sampler2D tape_tex : source_color, filter_linear_mipmap, repeat_enable;
uniform float wind_strength : hint_range(0.0, 1.0) = 0.25;
uniform float night_boost : hint_range(0.0, 1.0) = 0.0;

void vertex() {
	// COLOR.r = normalized span t in [0, 1] (strictly pinned to 0 at both posts); COLOR.g = per-span phase seed
	float t = clamp(COLOR.r, 0.0, 1.0);
	float phase = COLOR.g * 6.2831853;
	float pin = sin(t * 3.14159265);
	float w1 = sin(TIME * (2.5 + wind_strength * 3.5) + t * 9.0 + phase);
	float w2 = sin(TIME * (5.1 + wind_strength * 4.5) - t * 18.0 + UV.y * 2.2 + phase * 1.7);
	float amp = (0.014 + 0.042 * wind_strength) * pin;
	float edge_twist = mix(0.62, 1.25, UV.y);
	VERTEX += NORMAL * (w1 * amp * edge_twist + w2 * amp * 0.28);
	VERTEX.y += abs(w1) * amp * 0.22;
}

void fragment() {
	vec4 tex = texture(tape_tex, UV);
	ALBEDO = tex.rgb;
	ROUGHNESS = 0.34;
	METALLIC = 0.0;
	SPECULAR = 0.45;
	EMISSION = tex.rgb * (0.04 + 0.18 * night_boost);
}
"""

# Crisp 5x7 uppercase stencil bitmap glyphs for procedural "FIRE LINE — DO NOT CROSS" barricade tape texture
const TAPE_FONT_5X7: Dictionary = {
	" ": [0, 0, 0, 0, 0, 0, 0],
	"-": [0, 0, 0, 31, 0, 0, 0],
	"—": [0, 0, 0, 31, 31, 0, 0],
	"C": [14, 17, 16, 16, 16, 17, 14],
	"D": [28, 18, 17, 17, 17, 18, 28],
	"E": [31, 16, 16, 30, 16, 16, 31],
	"F": [31, 16, 16, 30, 16, 16, 16],
	"I": [14, 4, 4, 4, 4, 4, 14],
	"L": [16, 16, 16, 16, 16, 16, 31],
	"N": [17, 25, 21, 19, 17, 17, 17],
	"O": [14, 17, 17, 17, 17, 17, 14],
	"R": [30, 17, 17, 30, 20, 18, 17],
	"S": [15, 16, 16, 14, 1, 1, 30],
	"T": [31, 4, 4, 4, 4, 4, 4],
}


class FlareRecord:
	var root: Node3D
	var flame_core: MeshInstance3D
	var flame_halo: MeshInstance3D
	var sparks: CPUParticles3D
	var smoke: CPUParticles3D
	var world_pos: Vector3
	var phase: float


class TripodRecord:
	var root: Node3D
	var head_pivot: Node3D
	var spot_light: SpotLight3D
	var world_pos: Vector3
	var aim_dir: Vector3


class PostRecord:
	var root: Node3D
	var world_pos: Vector3
	var tie_pos: Vector3


class TapeSpanRecord:
	var mesh_inst: MeshInstance3D
	var post_a: PostRecord
	var post_b: PostRecord
	var length_m: float


var world_data: WorldData = null
var weather_ctrl: WeatherLightingController = null
var engine9_ref: Node3D = null

var _is_initialized: bool = false
var _clock: float = 0.0
var _cycle_index: int = 0
var _span_seed_counter: int = 0
var _chocks_deployed: bool = false

# Organized child containers
var _light_pool_root: Node3D = null
var _flares_root: Node3D = null
var _tripods_root: Node3D = null
var _posts_root: Node3D = null
var _tape_root: Node3D = null
var _chocks_root: Node3D = null
var _chock_fore: MeshInstance3D = null
var _chock_aft: MeshInstance3D = null

# Strictly pooled shadowless lights (1 flare OmniLight3D + 2 tripod SpotLight3Ds MAX!)
var _flare_pool_light: OmniLight3D = null
var _tripod_light_pool: Array[SpotLight3D] = []

# Active FIFO ring buffers
var _flares: Array[FlareRecord] = []
var _tripods: Array[TripodRecord] = []
var _posts: Array[PostRecord] = []
var _tape_spans: Array[TapeSpanRecord] = []

# Shared procedural materials, textures & meshes (ultra-lean VRAM & draw-call footprint)
var _mat_hardware_vcol: StandardMaterial3D = null
var _mat_flare_core: StandardMaterial3D = null
var _mat_flare_halo: StandardMaterial3D = null
var _mat_spark_particle: StandardMaterial3D = null
var _mat_smoke_particle: StandardMaterial3D = null
var _mat_tripod_lens: StandardMaterial3D = null
var _mat_post_reflective: StandardMaterial3D = null
var _mat_tape_ribbon: ShaderMaterial = null
var _mat_chock_body: StandardMaterial3D = null

var _tex_tape_ribbon: ImageTexture = null
var _tex_soft_glow: ImageTexture = null

var _mesh_flare_body: ArrayMesh = null
var _mesh_flare_core: ArrayMesh = null
var _mesh_flare_halo: QuadMesh = null
var _mesh_spark_quad: QuadMesh = null
var _mesh_smoke_quad: QuadMesh = null
var _mesh_tripod_base: ArrayMesh = null
var _mesh_tripod_head_body: ArrayMesh = null
var _mesh_tripod_head_lens: ArrayMesh = null
var _mesh_post_body: ArrayMesh = null
var _mesh_post_reflective: ArrayMesh = null
var _mesh_wheel_chock: ArrayMesh = null

var _spark_scale_curve: Curve = null
var _spark_color_ramp: Gradient = null
var _smoke_scale_curve: Curve = null
var _smoke_color_ramp: Gradient = null


# =============================================================================
# LIFECYCLE & SETUP
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController = null, e9: Node3D = null) -> void:
	name = "ScenePerimeterAndLighting"
	world_data = wd
	weather_ctrl = wx
	engine9_ref = e9
	_ensure_initialized()
	if engine9_ref != null and is_instance_valid(engine9_ref):
		update_engine9_wheel_chocks(engine9_ref)


func _ready() -> void:
	_ensure_initialized()


func _ensure_initialized() -> void:
	if _is_initialized:
		return
	_is_initialized = true
	if name.is_empty():
		name = "ScenePerimeterAndLighting"

	_light_pool_root = Node3D.new()
	_light_pool_root.name = "PooledShadowlessLights"
	add_child(_light_pool_root)

	_flares_root = Node3D.new()
	_flares_root.name = "RoadFlares"
	add_child(_flares_root)

	_tripods_root = Node3D.new()
	_tripods_root.name = "SceneFloodlightTripods"
	add_child(_tripods_root)

	_posts_root = Node3D.new()
	_posts_root.name = "PerimeterPosts"
	add_child(_posts_root)

	_tape_root = Node3D.new()
	_tape_root.name = "FireLineTapeSpans"
	add_child(_tape_root)

	_build_shared_textures()
	_build_shared_materials()
	_build_shared_meshes()
	_build_particle_curves()
	_build_light_pools()
	_build_engine9_wheel_chocks()


func _process(delta: float) -> void:
	if not _is_initialized:
		return
	_clock += delta

	var night_f := _get_night_factor()
	var wind_norm := _get_wind_norm()

	# 1. Animate active road flare flames & update the single pooled cluster OmniLight3D
	if not _flares.is_empty():
		_animate_flares(night_f)
	elif _flare_pool_light != null and _flare_pool_light.visible:
		_flare_pool_light.visible = false
		_flare_pool_light.light_energy = 0.0

	# 2. Scale pooled tripod SpotLight3D energy & emissive lenses smoothly for dusk/night ops
	if not _tripods.is_empty():
		_update_tripod_lighting(night_f)

	# 3. Drive wind-flutter & subtle night readability on shared Fire-Line tape shader + reflective bands
	if _mat_tape_ribbon != null:
		_mat_tape_ribbon.set_shader_parameter("wind_strength", wind_norm)
		_mat_tape_ribbon.set_shader_parameter("night_boost", night_f)
	if _mat_post_reflective != null:
		_mat_post_reflective.emission_energy_multiplier = lerpf(0.28, 1.35, night_f)

	# 4. Automatic Engine 9 wheel chocks (auto-deploy when parked / pumping, auto-stow when rolling!)
	if engine9_ref != null and is_instance_valid(engine9_ref):
		update_engine9_wheel_chocks(engine9_ref)


# =============================================================================
# PUBLIC API
# =============================================================================

func deploy_next_safety_item(player_pos: Vector3, player_fwd: Vector3, requested_item: String = "") -> Dictionary:
	## Cycles smartly across ("flare", "tripod", "tape_post") or deploys the requested item in front of the firefighter.
	_ensure_initialized()

	var item_id := requested_item.strip_edges().to_lower()
	if item_id.is_empty():
		item_id = CYCLE_ORDER[_cycle_index % CYCLE_ORDER.size()]
		_cycle_index = (_cycle_index + 1) % CYCLE_ORDER.size()
	else:
		item_id = _normalize_item_id(item_id)

	var fwd := _flatten_dir(player_fwd)
	var deployed_pos := Vector3.ZERO
	var label := ""
	var deployed_node: Node3D = null

	match item_id:
		"tripod":
			var target_pos := player_pos + fwd * 2.25
			deployed_node = deploy_scene_tripod(target_pos, fwd)
			deployed_pos = deployed_node.position
			label = "LED Scene Floodlight Tripod (%d/%d)" % [_tripods.size(), MAX_TRIPODS]
		"tape_post":
			var target_pos := player_pos + fwd * 1.85
			var res := deploy_perimeter_post(target_pos)
			deployed_node = res.get("post") as Node3D
			deployed_pos = res.get("pos", target_pos) as Vector3
			if bool(res.get("tape_connected", false)):
				label = "Fire Line Post + Tape Span (%d/%d)" % [_posts.size(), MAX_POSTS]
			else:
				label = "Fire Line Perimeter Post (%d/%d)" % [_posts.size(), MAX_POSTS]
		_:
			item_id = "flare"
			var target_pos := player_pos + fwd * 1.75
			deployed_node = deploy_road_flare(target_pos)
			deployed_pos = deployed_node.position
			label = "Crimson Road Flare (%d/%d)" % [_flares.size(), MAX_FLARES]

	safety_item_deployed.emit(item_id, label, deployed_pos)
	return {
		"did": item_id,
		"label": label,
		"pos": deployed_pos,
		"node": deployed_node,
	}


func deploy_road_flare(world_pos: Vector3) -> Node3D:
	## Deploys an Orion-style crimson emergency road flare grounded via WorldData (FIFO cap = 12).
	_ensure_initialized()

	while _flares.size() >= MAX_FLARES:
		_evict_oldest_flare()

	var grounded := Vector3(world_pos.x, _sample_ground_y(world_pos) + FLARE_GROUND_LIFT_M, world_pos.z)
	var rec := FlareRecord.new()
	rec.world_pos = grounded
	rec.phase = float((_flares.size() * 73 + int(absf(world_pos.x * 13.0 + world_pos.z * 7.0))) % 360) * 0.0174533

	var root := Node3D.new()
	root.name = "RoadFlare_%d" % Time.get_ticks_usec()
	root.position = grounded
	# Slight organic angle variation so flares look hand-tossed on the asphalt
	root.rotation.y = fmod(rec.phase * 2.3, TAU)
	_flares_root.add_child(root)
	rec.root = root

	# 1. Waxed-red cardboard body + caution band + striker cap + tiny wire bipod stand (Layer 1)
	var body_mi := MeshInstance3D.new()
	body_mi.name = "FlareBody"
	body_mi.mesh = _mesh_flare_body
	body_mi.material_override = _mat_hardware_vcol
	_configure_hardware_instance(body_mi)
	root.add_child(body_mi)

	# 2. Pulsing magenta-red flame core at the elevated nose tip (Layer 1)
	var tip_local := Vector3(0.0, 0.078, -0.172)
	var core_mi := MeshInstance3D.new()
	core_mi.name = "FlareFlameCore"
	core_mi.mesh = _mesh_flare_core
	core_mi.material_override = _mat_flare_core
	core_mi.position = tip_local
	_configure_hardware_instance(core_mi)
	root.add_child(core_mi)
	rec.flame_core = core_mi

	# 3. Soft incandescent crimson-magenta billboard halo around the burning tip (Layer 1)
	var halo_mi := MeshInstance3D.new()
	halo_mi.name = "FlareGlowHalo"
	halo_mi.mesh = _mesh_flare_halo
	halo_mi.material_override = _mat_flare_halo
	halo_mi.position = tip_local + Vector3(0.0, 0.02, 0.0)
	_configure_hardware_instance(halo_mi)
	root.add_child(halo_mi)
	rec.flame_halo = halo_mi

	# 4. Rising crimson/white sputtering sparks (CPUParticles3D, Layer 4, culled at 120 m)
	var sparks := CPUParticles3D.new()
	sparks.name = "FlareSparks"
	sparks.mesh = _mesh_spark_quad
	sparks.amount = 14
	sparks.lifetime = 0.52
	sparks.fixed_fps = 30
	sparks.explosiveness = 0.12
	sparks.randomness = 0.65
	sparks.local_coords = false
	sparks.emission_shape = CPUParticles3D.EMISSION_SHAPE_POINT
	sparks.direction = Vector3(0.0, 0.88, -0.46).normalized()
	sparks.spread = 46.0
	sparks.initial_velocity_min = 0.75
	sparks.initial_velocity_max = 2.05
	sparks.gravity = Vector3(0.0, -4.6, 0.0)
	sparks.damping_min = 0.6
	sparks.damping_max = 1.4
	sparks.scale_amount_min = 0.65
	sparks.scale_amount_max = 1.25
	sparks.scale_amount_curve = _spark_scale_curve
	sparks.color_ramp = _spark_color_ramp
	sparks.position = tip_local
	_configure_vfx_instance(sparks)
	root.add_child(sparks)
	rec.sparks = sparks

	# 5. Thin rising rose-gray fusee smoke puffs (CPUParticles3D, Layer 4, culled at 120 m)
	var smoke := CPUParticles3D.new()
	smoke.name = "FlareSmoke"
	smoke.mesh = _mesh_smoke_quad
	smoke.amount = 7
	smoke.lifetime = 1.55
	smoke.fixed_fps = 24
	smoke.randomness = 0.45
	smoke.local_coords = false
	smoke.emission_shape = CPUParticles3D.EMISSION_SHAPE_SPHERE
	smoke.emission_sphere_radius = 0.025
	smoke.direction = Vector3(0.08, 1.0, 0.04).normalized()
	smoke.spread = 18.0
	smoke.initial_velocity_min = 0.35
	smoke.initial_velocity_max = 0.72
	smoke.gravity = Vector3(0.22, 0.45, 0.08)
	smoke.damping_min = 0.25
	smoke.damping_max = 0.55
	smoke.scale_amount_min = 0.55
	smoke.scale_amount_max = 1.15
	smoke.scale_amount_curve = _smoke_scale_curve
	smoke.color_ramp = _smoke_color_ramp
	smoke.position = tip_local + Vector3(0.0, 0.03, 0.0)
	_configure_vfx_instance(smoke)
	root.add_child(smoke)
	rec.smoke = smoke

	_flares.append(rec)
	_update_flare_cluster_light(_get_night_factor())
	return root


func deploy_flare_pattern_behind_rig(rig_pos: Vector3, rig_fwd: Vector3) -> Array[Node3D]:
	## Lays an authentic 5-flare diagonal highway lane-closure taper behind Engine 9's rear bumper.
	_ensure_initialized()
	var fwd := _flatten_dir(rig_fwd)
	var back := -fwd
	var right := Vector3(-fwd.z, 0.0, fwd.x).normalized()

	var deployed: Array[Node3D] = []
	# 5 flares extending 6.5 m .. 22.5 m behind rig center (clear of rear bumper at 4.7 m),
	# tapering diagonally from curb corner (+1.4 m) out across the traffic lane (-2.2 m)
	for i in range(5):
		var back_dist := 6.5 + float(i) * 4.0
		var lat_off := lerpf(1.4, -2.2, float(i) / 4.0)
		var pos := rig_pos + back * back_dist + right * lat_off
		var flare := deploy_road_flare(pos)
		# Align each flare neatly perpendicular to the taper line
		flare.rotation.y = atan2(-right.x, -right.z) + (float(i % 2) * 0.14 - 0.07)
		deployed.append(flare)
	return deployed


func deploy_scene_tripod(world_pos: Vector3, aim_dir: Vector3) -> Node3D:
	## Deploys a 2.45 m telescoping PF&R LED scene floodlight tripod aimed along `aim_dir` (FIFO cap = 2).
	_ensure_initialized()

	while _tripods.size() >= MAX_TRIPODS:
		_evict_oldest_tripod()

	var grounded := Vector3(world_pos.x, _sample_ground_y(world_pos) + TRIPOD_GROUND_LIFT_M, world_pos.z)
	var aim_flat := _flatten_dir(aim_dir)
	var yaw := atan2(-aim_flat.x, -aim_flat.z)

	# Compute realistic downward/upward head pitch from aim_dir (default -14 deg onto ground scene)
	var pitch_rad := deg_to_rad(-14.0)
	var aim_len := aim_dir.length()
	if aim_len > 0.05:
		var horiz := Vector2(aim_dir.x, aim_dir.z).length()
		var raw_pitch := atan2(aim_dir.y, maxf(horiz, 0.01))
		if absf(aim_dir.y) > 0.04:
			pitch_rad = clampf(raw_pitch, deg_to_rad(-32.0), deg_to_rad(18.0))

	var rec := TripodRecord.new()
	rec.world_pos = grounded
	rec.aim_dir = aim_flat

	var root := Node3D.new()
	root.name = "SceneFloodlightTripod_%d" % Time.get_ticks_usec()
	root.position = grounded
	root.rotation.y = yaw
	_tripods_root.add_child(root)
	rec.root = root

	# 1. Tripod legs + Pelican battery pack + 3-stage yellow/black telescoping mast (Layer 1)
	var base_mi := MeshInstance3D.new()
	base_mi.name = "TripodMastAndLegs"
	base_mi.mesh = _mesh_tripod_base
	base_mi.material_override = _mat_hardware_vcol
	_configure_hardware_instance(base_mi)
	root.add_child(base_mi)

	# 2. Articulated twin-head floodlight yoke pivot at Y = 2.28 m (top edge reaches exact 2.45 m!)
	var head_pivot := Node3D.new()
	head_pivot.name = "FloodlightHeadPivot"
	head_pivot.position = Vector3(0.0, 2.28, 0.0)
	head_pivot.rotation.x = pitch_rad
	root.add_child(head_pivot)
	rec.head_pivot = head_pivot

	var head_mi := MeshInstance3D.new()
	head_mi.name = "TwinLEDHeadHousings"
	head_mi.mesh = _mesh_tripod_head_body
	head_mi.material_override = _mat_hardware_vcol
	_configure_hardware_instance(head_mi)
	head_pivot.add_child(head_mi)

	var lens_mi := MeshInstance3D.new()
	lens_mi.name = "TwinLED5600KLenses"
	lens_mi.mesh = _mesh_tripod_head_lens
	lens_mi.material_override = _mat_tripod_lens
	_configure_hardware_instance(lens_mi)
	head_pivot.add_child(lens_mi)

	# 3. Acquire 1 pooled shadowless SpotLight3D (strictly <= 2 active across the entire world!)
	var sl := _acquire_tripod_spotlight()
	if sl != null:
		if sl.get_parent() != null:
			sl.get_parent().remove_child(sl)
		sl.position = Vector3(0.0, 0.08, -0.07)
		sl.rotation = Vector3.ZERO
		sl.visible = true
		head_pivot.add_child(sl)
		rec.spot_light = sl

	_tripods.append(rec)
	_update_tripod_lighting(_get_night_factor())
	return root


func deploy_perimeter_post(world_pos: Vector3) -> Dictionary:
	## Deploys an orange/yellow reflective traffic delineator post (cap 8) and automatically strings a
	## sagging yellow-and-black "FIRE LINE — DO NOT CROSS" ribbon to the previous post if within 18 m.
	return _deploy_perimeter_post_internal(world_pos, true)


func deploy_scene_safety_kit(scene_pos: Vector3, rig_pos: Vector3, rig_fwd: Vector3, call_type: String) -> Dictionary:
	## One-action tactical scene-safety deployment for MVC / Car-Into-Building / Gas Leak / Night Structure Fire:
	##   - 5-flare diagonal highway taper behind Engine 9
	##   - 1 telescoping 2.45 m LED scene floodlight tripod aimed cleanly at the incident
	##   - 4 reflective perimeter posts linked by 3 catenary "FIRE LINE — DO NOT CROSS" tape spans
	_ensure_initialized()

	var norm_type := call_type.strip_edges().to_lower()
	var fwd := _flatten_dir(rig_fwd)
	var right := Vector3(-fwd.z, 0.0, fwd.x).normalized()

	# 1. Lay 5-flare highway taper behind Engine 9
	var flares := deploy_flare_pattern_behind_rig(rig_pos, fwd)

	# 2. Place 1 telescoping LED scene floodlight tripod at a clean standoff aimed squarely at `scene_pos`
	var to_scene := Vector3(scene_pos.x - rig_pos.x, 0.0, scene_pos.z - rig_pos.z)
	var dist_rig_scene := to_scene.length()
	var scene_dir := to_scene / dist_rig_scene if dist_rig_scene > 0.5 else fwd
	var scene_right := Vector3(-scene_dir.z, 0.0, scene_dir.x).normalized()

	var tripod_pos: Vector3
	if dist_rig_scene >= 8.5:
		# Place 5.5 m back from the incident toward Engine 9, offset 2.4 m laterally clear of walk lane
		tripod_pos = scene_pos - scene_dir * 5.5 + scene_right * 2.4
	else:
		# Scene is close to rig: place clear of Engine 9's flank/front corner looking back into the scene
		tripod_pos = scene_pos + right * 4.8 + fwd * 3.2
	tripod_pos = _push_clear_of_rig(tripod_pos, rig_pos, fwd, right, 2.8)
	var aim_vec := Vector3(scene_pos.x - tripod_pos.x, -0.55, scene_pos.z - tripod_pos.z)
	var tripod := deploy_scene_tripod(tripod_pos, aim_vec)

	# 3. Deploy 4 perimeter stanchions -> 3 catenary "FIRE LINE — DO NOT CROSS" tape spans cordoning off the hot zone
	var arc_radius := 7.5
	match norm_type:
		"gas_leak", "hazmat":
			arc_radius = 10.5
		"medical", "medical_overdose":
			arc_radius = 6.0
		"mvc", "car_fire", "car_into_building", "structure_fire", "commercial_fire":
			arc_radius = 7.5
		_:
			arc_radius = 7.2

	# Arc faces away from the incident toward the approach/bystander side (-scene_dir), spanning -72 deg .. +72 deg
	var approach_dir := -scene_dir
	var base_ang := atan2(approach_dir.z, approach_dir.x)
	var span_angles := [deg_to_rad(-72.0), deg_to_rad(-24.0), deg_to_rad(24.0), deg_to_rad(72.0)]

	var kit_posts: Array[Node3D] = []
	var spans_created := 0
	for i in range(span_angles.size()):
		var ang := base_ang + float(span_angles[i])
		var raw_pos := scene_pos + Vector3(cos(ang), 0.0, sin(ang)) * arc_radius
		raw_pos = _push_clear_of_rig(raw_pos, rig_pos, fwd, right, 2.3)
		# First post starts a clean kit arc (won't stretch across the rig to an unrelated old post);
		# posts 2..4 connect consecutively to create 3 crisp catenary Fire-Line spans!
		var post_res := _deploy_perimeter_post_internal(raw_pos, i > 0)
		var p_node := post_res.get("post") as Node3D
		if p_node != null:
			kit_posts.append(p_node)
		if bool(post_res.get("tape_connected", false)):
			spans_created += 1

	return {
		"call_type": norm_type,
		"flares_deployed": flares.size(),
		"tripods_deployed": 1,
		"posts_deployed": kit_posts.size(),
		"tape_spans_created": spans_created,
		"flares": flares,
		"tripod": tripod,
		"posts": kit_posts,
		"counts": get_counts(),
	}


func update_engine9_wheel_chocks(engine9: Node3D) -> bool:
	## Automatically places yellow aluminum serrated wheel chocks fore & aft of Engine 9's left-rear dual tire
	## when parked (`abs(speed_mps) < 0.15` and `not is_driven`, or `pump_engaged`), and stows them when moving!
	_ensure_initialized()
	if engine9 == null or not is_instance_valid(engine9):
		_set_chocks_visible(false)
		return false

	var speed := absf(_read_rig_float(engine9, "speed_mps", 0.0))
	var is_driven := _read_rig_bool(engine9, "is_driven", false)
	var pump_engaged := _read_rig_bool(engine9, "pump_engaged", false)

	var should_deploy := (speed < CHOCK_PARKED_SPEED_MPS) and ((not is_driven) or pump_engaged)
	if not should_deploy:
		_set_chocks_visible(false)
		return false

	# Resolve Engine 9 world transform safely (works both inside and outside SceneTree!)
	var rig_xf: Transform3D = engine9.global_transform if engine9.is_inside_tree() else engine9.transform
	var vp := engine9.get("visual_pivot") as Node3D
	var tire_xf: Transform3D = rig_xf
	if vp != null and is_instance_valid(vp):
		tire_xf = vp.global_transform if vp.is_inside_tree() else (rig_xf * vp.transform)

	# Keep wheel chocks level horizontally on the pavement aligned with Engine 9's yaw
	var flat_fwd := _flatten_dir(-rig_xf.basis.z)
	var rig_yaw := atan2(-flat_fwd.x, -flat_fwd.z)

	var fore_local := Vector3(E9_LR_TIRE_X, 0.0, E9_CHOCK_FORE_Z)
	var aft_local := Vector3(E9_LR_TIRE_X, 0.0, E9_CHOCK_AFT_Z)

	var fore_world := tire_xf * fore_local
	var aft_world := tire_xf * aft_local
	fore_world.y = _resolve_chock_ground_y(fore_world, rig_xf.origin.y, vp != null)
	aft_world.y = _resolve_chock_ground_y(aft_world, rig_xf.origin.y, vp != null)

	if _chock_fore != null:
		_chock_fore.position = fore_world
		# Default chock mesh has its serrated ramp facing +Z (toward rear tire from fore side!)
		_chock_fore.rotation = Vector3(0.0, rig_yaw, 0.0)
	if _chock_aft != null:
		_chock_aft.position = aft_world
		# Rotate 180 deg so serrated ramp faces -Z (toward rear tire from aft side!)
		_chock_aft.rotation = Vector3(0.0, rig_yaw + PI, 0.0)

	_set_chocks_visible(true)
	return true


func clear_all_scene_safety() -> void:
	## Cleanly removes all deployed flares, floodlight tripods, perimeter posts, tape spans, and stows wheel chocks.
	_ensure_initialized()

	for rec in _flares:
		_detach_and_free(rec.root)
	_flares.clear()

	if _flare_pool_light != null:
		_flare_pool_light.visible = false
		_flare_pool_light.light_energy = 0.0

	for rec in _tripods:
		_release_tripod_spotlight(rec.spot_light)
		_detach_and_free(rec.root)
	_tripods.clear()

	for span in _tape_spans:
		_detach_and_free(span.mesh_inst)
	_tape_spans.clear()

	for post in _posts:
		_detach_and_free(post.root)
	_posts.clear()

	_set_chocks_visible(false)
	_cycle_index = 0
	scene_safety_cleared.emit()


func get_counts() -> Dictionary:
	return {
		"flares": _flares.size(),
		"tripods": _tripods.size(),
		"posts": _posts.size(),
		"tape_spans": _tape_spans.size(),
		"chocks_deployed": _chocks_deployed,
	}


# =============================================================================
# INTERNAL DEPLOYMENT, RING-BUFFER EVICTION & CATENARY TAPE
# =============================================================================

func _deploy_perimeter_post_internal(world_pos: Vector3, allow_connect_prev: bool) -> Dictionary:
	_ensure_initialized()

	while _posts.size() >= MAX_POSTS:
		_evict_oldest_post()

	var grounded := Vector3(world_pos.x, _sample_ground_y(world_pos) + POST_GROUND_LIFT_M, world_pos.z)
	var prev_post: PostRecord = _posts[_posts.size() - 1] if (allow_connect_prev and not _posts.is_empty()) else null

	var rec := PostRecord.new()
	rec.world_pos = grounded
	rec.tie_pos = grounded + Vector3(0.0, TAPE_TIE_HEIGHT_M, 0.0)

	var root := Node3D.new()
	root.name = "PerimeterPost_%d" % Time.get_ticks_usec()
	root.position = grounded
	_posts_root.add_child(root)
	rec.root = root

	var body_mi := MeshInstance3D.new()
	body_mi.name = "DelineatorPostBody"
	body_mi.mesh = _mesh_post_body
	body_mi.material_override = _mat_hardware_vcol
	_configure_hardware_instance(body_mi)
	root.add_child(body_mi)

	var refl_mi := MeshInstance3D.new()
	refl_mi.name = "ReflectiveCollars"
	refl_mi.mesh = _mesh_post_reflective
	refl_mi.material_override = _mat_post_reflective
	_configure_hardware_instance(refl_mi)
	root.add_child(refl_mi)

	_posts.append(rec)

	var connected := false
	var span_node: MeshInstance3D = null
	var span_len := 0.0

	if prev_post != null:
		var dist := prev_post.world_pos.distance_to(rec.world_pos)
		if dist >= TAPE_MIN_SPAN_M and dist <= TAPE_MAX_SPAN_M:
			var span_rec := _create_catenary_tape_span(prev_post, rec)
			if span_rec != null:
				_tape_spans.append(span_rec)
				connected = true
				span_node = span_rec.mesh_inst
				span_len = span_rec.length_m

	return {
		"post": root,
		"pos": grounded,
		"tape_connected": connected,
		"tape_span": span_node,
		"span_length_m": span_len,
		"post_count": _posts.size(),
		"tape_span_count": _tape_spans.size(),
	}


func _create_catenary_tape_span(post_a: PostRecord, post_b: PostRecord) -> TapeSpanRecord:
	var p0 := post_a.tie_pos
	var p1 := post_b.tie_pos
	var diff := p1 - p0
	var horiz_vec := Vector3(diff.x, 0.0, diff.z)
	var horiz_len := horiz_vec.length()
	if horiz_len < TAPE_MIN_SPAN_M:
		return null

	var span_len := diff.length()
	var mid := (p0 + p1) * 0.5
	var tangent := horiz_vec / horiz_len
	# Outward face normal perpendicular to ribbon run (horizontal)
	var face_n := Vector3(-tangent.z, 0.0, tangent.x).normalized()

	# Authentic polyethylene barricade tape sag (increases gracefully with span length)
	var sag_m := clampf(span_len * 0.036 + 0.045, 0.06, 0.54)
	var half_w := TAPE_WIDTH_M * 0.5
	var uv_repeat_len := 1.15   # One full "FIRE LINE — DO NOT CROSS" repeat every 1.15 m

	_span_seed_counter += 1
	var phase_seed := fmod(float(_span_seed_counter) * 0.371, 1.0)

	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	for i in range(TAPE_SUBDIV):
		var t0 := float(i) / float(TAPE_SUBDIV)
		var t1 := float(i + 1) / float(TAPE_SUBDIV)

		var c0 := p0.lerp(p1, t0) - mid
		c0.y -= 4.0 * sag_m * t0 * (1.0 - t0)
		var c1 := p0.lerp(p1, t1) - mid
		c1.y -= 4.0 * sag_m * t1 * (1.0 - t1)

		var u0 := (t0 * span_len) / uv_repeat_len
		var u1 := (t1 * span_len) / uv_repeat_len

		var top0 := c0 + Vector3(0.0, half_w, 0.0)
		var bot0 := c0 - Vector3(0.0, half_w, 0.0)
		var top1 := c1 + Vector3(0.0, half_w, 0.0)
		var bot1 := c1 - Vector3(0.0, half_w, 0.0)

		var col0 := Color(t0, phase_seed, 0.0, 1.0)
		var col1 := Color(t1, phase_seed, 0.0, 1.0)

		# Top edge has UV.y = 0.0, bottom edge has UV.y = 1.0 so text reads right-side up!
		st.set_normal(face_n); st.set_color(col0); st.set_uv(Vector2(u0, 0.0)); st.add_vertex(top0)
		st.set_normal(face_n); st.set_color(col1); st.set_uv(Vector2(u1, 0.0)); st.add_vertex(top1)
		st.set_normal(face_n); st.set_color(col1); st.set_uv(Vector2(u1, 1.0)); st.add_vertex(bot1)

		st.set_normal(face_n); st.set_color(col0); st.set_uv(Vector2(u0, 0.0)); st.add_vertex(top0)
		st.set_normal(face_n); st.set_color(col1); st.set_uv(Vector2(u1, 1.0)); st.add_vertex(bot1)
		st.set_normal(face_n); st.set_color(col0); st.set_uv(Vector2(u0, 1.0)); st.add_vertex(bot0)

	var ribbon_mesh := st.commit()
	var mi := MeshInstance3D.new()
	mi.name = "FireLineTapeSpan_%d" % _span_seed_counter
	mi.mesh = ribbon_mesh
	mi.material_override = _mat_tape_ribbon
	mi.position = mid
	_configure_hardware_instance(mi)
	_tape_root.add_child(mi)

	var rec := TapeSpanRecord.new()
	rec.mesh_inst = mi
	rec.post_a = post_a
	rec.post_b = post_b
	rec.length_m = span_len
	return rec


func _evict_oldest_flare() -> void:
	if _flares.is_empty():
		return
	var oldest := _flares[0]
	_flares.remove_at(0)
	_detach_and_free(oldest.root)


func _evict_oldest_tripod() -> void:
	if _tripods.is_empty():
		return
	var oldest := _tripods[0]
	_tripods.remove_at(0)
	_release_tripod_spotlight(oldest.spot_light)
	_detach_and_free(oldest.root)


func _evict_oldest_post() -> void:
	if _posts.is_empty():
		return
	var oldest := _posts[0]
	_posts.remove_at(0)

	# Cleanly remove any Fire-Line tape span anchored to the evicted post
	var kept_spans: Array[TapeSpanRecord] = []
	for span in _tape_spans:
		if span.post_a == oldest or span.post_b == oldest:
			_detach_and_free(span.mesh_inst)
		else:
			kept_spans.append(span)
	_tape_spans = kept_spans
	_detach_and_free(oldest.root)


func _detach_and_free(node: Node) -> void:
	if node == null or not is_instance_valid(node):
		return
	var p := node.get_parent()
	if p != null:
		p.remove_child(node)
	node.queue_free()


# =============================================================================
# DYNAMIC ANIMATION & POOLED LIGHT UPDATES
# =============================================================================

func _animate_flares(night_f: float) -> void:
	var t := _clock
	var centroid := Vector3.ZERO
	var count := _flares.size()

	for rec in _flares:
		centroid += rec.world_pos
		var ph := rec.phase
		var pulse_a := sin(t * 14.5 + ph)
		var pulse_b := sin(t * 23.8 + ph * 1.9)
		var sputter := 0.84 + 0.16 * pulse_a + 0.10 * pulse_b
		if rec.flame_core != null:
			var sy := clampf(sputter * 1.08, 0.65, 1.38)
			var sxz := clampf(0.88 + 0.18 * pulse_b, 0.70, 1.22)
			rec.flame_core.scale = Vector3(sxz, sy, sxz)
		if rec.flame_halo != null:
			var hs := clampf(lerpf(0.85, 1.28, night_f) * (0.90 + 0.14 * pulse_a), 0.70, 1.55)
			rec.flame_halo.scale = Vector3(hs, hs, hs)

	if count > 0:
		centroid /= float(count)
	_update_flare_cluster_light_at(centroid, night_f)


func _update_flare_cluster_light(night_f: float) -> void:
	if _flares.is_empty():
		if _flare_pool_light != null:
			_flare_pool_light.visible = false
			_flare_pool_light.light_energy = 0.0
		return
	var centroid := Vector3.ZERO
	for rec in _flares:
		centroid += rec.world_pos
	centroid /= float(_flares.size())
	_update_flare_cluster_light_at(centroid, night_f)


func _update_flare_cluster_light_at(centroid: Vector3, night_f: float) -> void:
	if _flare_pool_light == null:
		return
	if _flares.is_empty():
		_flare_pool_light.visible = false
		_flare_pool_light.light_energy = 0.0
		return

	var max_dist := 0.0
	for rec in _flares:
		var d := rec.world_pos.distance_to(centroid)
		if d > max_dist:
			max_dist = d

	var flicker := 0.80 + 0.14 * sin(_clock * 16.5) + 0.08 * sin(_clock * 29.2 + 1.1)
	var cluster_boost := minf(1.0 + 0.11 * float(_flares.size() - 1), 1.65)
	var base_energy := lerpf(2.4, 6.2, night_f)

	_flare_pool_light.visible = true
	_flare_pool_light.position = centroid + Vector3(0.0, 0.52, 0.0)
	_flare_pool_light.omni_range = clampf(16.0 + max_dist * 1.15, 16.0, 34.0)
	_flare_pool_light.light_energy = base_energy * cluster_boost * flicker


func _update_tripod_lighting(night_f: float) -> void:
	var spot_energy := lerpf(5.2, 13.8, night_f)
	for rec in _tripods:
		if rec.spot_light != null and is_instance_valid(rec.spot_light):
			rec.spot_light.visible = true
			rec.spot_light.light_energy = spot_energy
	if _mat_tripod_lens != null:
		_mat_tripod_lens.emission_energy_multiplier = lerpf(5.5, 9.8, night_f)


func _set_chocks_visible(deployed: bool) -> void:
	if _chocks_root != null:
		_chocks_root.visible = deployed
	if _chocks_deployed != deployed:
		_chocks_deployed = deployed
		wheel_chocks_changed.emit(deployed)


# =============================================================================
# POOLED SHADOWLESS LIGHT MANAGEMENT (STRICT CAP: 1 OMNI + 2 SPOTS)
# =============================================================================

func _build_light_pools() -> void:
	# 1 shared shadowless crimson OmniLight3D tracking the active road-flare cluster centroid
	_flare_pool_light = OmniLight3D.new()
	_flare_pool_light.name = "PooledFlareClusterOmniLight"
	_flare_pool_light.shadow_enabled = false
	_flare_pool_light.light_color = Color(1.0, 0.09, 0.20)
	_flare_pool_light.light_energy = 0.0
	_flare_pool_light.omni_range = 18.0
	_flare_pool_light.omni_attenuation = 1.35
	_flare_pool_light.light_cull_mask = LIGHT_CULL_MASK
	_flare_pool_light.visible = false
	_light_pool_root.add_child(_flare_pool_light)

	# 2 pooled shadowless 5600K daylight-white SpotLight3Ds for portable scene floodlight tripods
	for i in range(MAX_TRIPODS):
		var sl := SpotLight3D.new()
		sl.name = "PooledTripodSpotLight_%d" % i
		sl.shadow_enabled = false
		sl.light_color = Color(0.95, 0.98, 1.0)   # Crisp 5600K daylight LED flood
		sl.light_energy = 0.0
		sl.spot_range = 40.0
		sl.spot_angle = 54.0
		sl.spot_attenuation = 1.15
		sl.light_cull_mask = LIGHT_CULL_MASK
		sl.visible = false
		_light_pool_root.add_child(sl)
		_tripod_light_pool.append(sl)


func _acquire_tripod_spotlight() -> SpotLight3D:
	for sl in _tripod_light_pool:
		if is_instance_valid(sl) and sl.get_parent() == _light_pool_root:
			return sl
	return null


func _release_tripod_spotlight(sl: SpotLight3D) -> void:
	if sl == null or not is_instance_valid(sl):
		return
	var p := sl.get_parent()
	if p != null and p != _light_pool_root:
		p.remove_child(sl)
	if sl.get_parent() == null:
		_light_pool_root.add_child(sl)
	sl.position = Vector3.ZERO
	sl.rotation = Vector3.ZERO
	sl.light_energy = 0.0
	sl.visible = false


# =============================================================================
# ENGINE 9 AUTOMATIC WHEEL CHOCKS BUILDER
# =============================================================================

func _build_engine9_wheel_chocks() -> void:
	_chocks_root = Node3D.new()
	_chocks_root.name = "Engine9WheelChocks"
	_chocks_root.visible = false
	add_child(_chocks_root)

	_chock_fore = MeshInstance3D.new()
	_chock_fore.name = "WheelChock_Fore"
	_chock_fore.mesh = _mesh_wheel_chock
	_chock_fore.material_override = _mat_chock_body
	_configure_hardware_instance(_chock_fore)
	_chocks_root.add_child(_chock_fore)

	_chock_aft = MeshInstance3D.new()
	_chock_aft.name = "WheelChock_Aft"
	_chock_aft.mesh = _mesh_wheel_chock
	_chock_aft.material_override = _mat_chock_body
	_configure_hardware_instance(_chock_aft)
	_chocks_root.add_child(_chock_aft)


# =============================================================================
# SHARED PROCEDURAL TEXTURES, MATERIALS & PARTICLE CURVES
# =============================================================================

func _build_shared_textures() -> void:
	_tex_tape_ribbon = _bake_fire_line_tape_texture()
	_tex_soft_glow = _bake_radial_glow_texture(64)


func _bake_fire_line_tape_texture() -> ImageTexture:
	## Procedural high-contrast 512x64 OSHA yellow & black "FIRE LINE — DO NOT CROSS" ribbon texture.
	var img := Image.create(TAPE_TEX_W, TAPE_TEX_H, false, Image.FORMAT_RGBA8)
	var c_yellow := Color(0.98, 0.80, 0.04, 1.0)
	var c_yellow_edge := Color(0.92, 0.72, 0.02, 1.0)
	var c_black := Color(0.05, 0.055, 0.06, 1.0)

	img.fill(c_yellow)

	# Crisp top & bottom black barricade stripes + subtle edge shade
	for x in range(TAPE_TEX_W):
		img.set_pixel(x, 0, c_yellow_edge)
		img.set_pixel(x, 1, c_yellow_edge)
		img.set_pixel(x, TAPE_TEX_H - 2, c_yellow_edge)
		img.set_pixel(x, TAPE_TEX_H - 1, c_yellow_edge)
		for y in range(2, 7):
			img.set_pixel(x, y, c_black)
		for y in range(TAPE_TEX_H - 7, TAPE_TEX_H - 2):
			img.set_pixel(x, y, c_black)

	# Bold centered stencil text: "FIRE LINE — DO NOT CROSS" (24 chars * 18 px = 432 px inside 512 px)
	var text := "FIRE LINE — DO NOT CROSS"
	var sx := 3
	var sy := 5
	var char_step := 18
	var total_w := text.length() * char_step - sx
	var start_x := (TAPE_TEX_W - total_w) / 2
	var start_y := (TAPE_TEX_H - (7 * sy)) / 2

	for ci in range(text.length()):
		var ch := text.substr(ci, 1)
		var rows: Array = TAPE_FONT_5X7.get(ch, TAPE_FONT_5X7[" "])
		var cx := start_x + ci * char_step
		for ry in range(7):
			var mask := int(rows[ry])
			for rx in range(5):
				if (mask & (1 << (4 - rx))) != 0:
					var px0 := cx + rx * sx
					var py0 := start_y + ry * sy
					for dy in range(sy):
						for dx in range(sx):
							var px := px0 + dx
							var py := py0 + dy
							if px >= 0 and px < TAPE_TEX_W and py >= 0 and py < TAPE_TEX_H:
								img.set_pixel(px, py, c_black)

	# Bold vertical separator pip at wrap boundary so repeats read crisply at any distance
	for py in range(22, 42):
		for px in range(8, 16):
			img.set_pixel(px, py, c_black)

	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func _bake_radial_glow_texture(sz: int) -> ImageTexture:
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var half := float(sz - 1) * 0.5
	for y in range(sz):
		for x in range(sz):
			var dx := (float(x) - half) / half
			var dy := (float(y) - half) / half
			var r := sqrt(dx * dx + dy * dy)
			var a := pow(clampf(1.0 - r, 0.0, 1.0), 2.1)
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, a))
	return ImageTexture.create_from_image(img)


func _build_shared_materials() -> void:
	# Shared vertex-colored PBR hardware material (1 draw call per multi-part prop!)
	_mat_hardware_vcol = StandardMaterial3D.new()
	_mat_hardware_vcol.vertex_color_use_as_albedo = true
	_mat_hardware_vcol.roughness = 0.44
	_mat_hardware_vcol.metallic = 0.22

	# Road flare incandescent magenta-red flame core
	_mat_flare_core = StandardMaterial3D.new()
	_mat_flare_core.vertex_color_use_as_albedo = true
	_mat_flare_core.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_mat_flare_core.albedo_color = Color(1.0, 0.26, 0.42)
	_mat_flare_core.emission_enabled = true
	_mat_flare_core.emission = Color(1.0, 0.08, 0.24)
	_mat_flare_core.emission_energy_multiplier = 7.8

	# Soft additive billboard halo around flare flame
	_mat_flare_halo = StandardMaterial3D.new()
	_mat_flare_halo.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_mat_flare_halo.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_mat_flare_halo.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_mat_flare_halo.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	_mat_flare_halo.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_mat_flare_halo.albedo_texture = _tex_soft_glow
	_mat_flare_halo.albedo_color = Color(1.0, 0.14, 0.28, 0.85)

	# Rising flare spark particles (Layer 4, additive billboard)
	_mat_spark_particle = StandardMaterial3D.new()
	_mat_spark_particle.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_mat_spark_particle.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_mat_spark_particle.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_mat_spark_particle.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	_mat_spark_particle.vertex_color_use_as_albedo = true
	_mat_spark_particle.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_mat_spark_particle.albedo_texture = _tex_soft_glow

	# Wispy rising flare smoke puffs (Layer 4, soft alpha billboard)
	_mat_smoke_particle = StandardMaterial3D.new()
	_mat_smoke_particle.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_mat_smoke_particle.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_mat_smoke_particle.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	_mat_smoke_particle.vertex_color_use_as_albedo = true
	_mat_smoke_particle.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_mat_smoke_particle.albedo_texture = _tex_soft_glow

	# 5600K daylight-white emissive LED lenses on portable floodlight tripods
	_mat_tripod_lens = StandardMaterial3D.new()
	_mat_tripod_lens.albedo_color = Color(0.96, 0.98, 1.0)
	_mat_tripod_lens.roughness = 0.12
	_mat_tripod_lens.emission_enabled = true
	_mat_tripod_lens.emission = Color(0.95, 0.98, 1.0)
	_mat_tripod_lens.emission_energy_multiplier = 6.5

	# High-intensity reflective yellow/silver bands on traffic delineator posts
	_mat_post_reflective = StandardMaterial3D.new()
	_mat_post_reflective.albedo_color = Color(0.98, 0.92, 0.22)
	_mat_post_reflective.roughness = 0.22
	_mat_post_reflective.metallic = 0.18
	_mat_post_reflective.emission_enabled = true
	_mat_post_reflective.emission = Color(0.98, 0.90, 0.18)
	_mat_post_reflective.emission_energy_multiplier = 0.35

	# Cast safety-yellow aluminum serrated wheel chocks (vertex-colored for yellow aluminum + black handle/cleats)
	_mat_chock_body = StandardMaterial3D.new()
	_mat_chock_body.vertex_color_use_as_albedo = true
	_mat_chock_body.metallic = 0.30
	_mat_chock_body.roughness = 0.34

	# Shared wind-flutter shader material for all "FIRE LINE — DO NOT CROSS" catenary spans
	var tape_sh := Shader.new()
	tape_sh.code = TAPE_SHADER_CODE
	_mat_tape_ribbon = ShaderMaterial.new()
	_mat_tape_ribbon.shader = tape_sh
	_mat_tape_ribbon.set_shader_parameter("tape_tex", _tex_tape_ribbon)
	_mat_tape_ribbon.set_shader_parameter("wind_strength", 0.25)
	_mat_tape_ribbon.set_shader_parameter("night_boost", 0.0)


func _build_particle_curves() -> void:
	_spark_scale_curve = Curve.new()
	_spark_scale_curve.add_point(Vector2(0.0, 1.0))
	_spark_scale_curve.add_point(Vector2(0.55, 0.65))
	_spark_scale_curve.add_point(Vector2(1.0, 0.0))

	_spark_color_ramp = Gradient.new()
	_spark_color_ramp.set_color(0, Color(1.0, 0.88, 0.92, 1.0))
	_spark_color_ramp.set_color(1, Color(1.0, 0.06, 0.18, 0.0))
	_spark_color_ramp.add_point(0.32, Color(1.0, 0.22, 0.38, 0.95))

	_smoke_scale_curve = Curve.new()
	_smoke_scale_curve.add_point(Vector2(0.0, 0.35))
	_smoke_scale_curve.add_point(Vector2(0.45, 0.85))
	_smoke_scale_curve.add_point(Vector2(1.0, 1.45))

	_smoke_color_ramp = Gradient.new()
	_smoke_color_ramp.set_color(0, Color(0.95, 0.58, 0.64, 0.0))
	_smoke_color_ramp.set_color(1, Color(0.75, 0.72, 0.76, 0.0))
	_smoke_color_ramp.add_point(0.18, Color(0.96, 0.66, 0.72, 0.28))
	_smoke_color_ramp.add_point(0.60, Color(0.82, 0.76, 0.80, 0.16))


# =============================================================================
# SHARED PROCEDURAL HARDWARE MESHES (CRISP PF&R DETAIL, ULTRA-LOW TRIANGLE COUNT)
# =============================================================================

func _build_shared_meshes() -> void:
	_mesh_flare_body = _build_flare_body_mesh()
	_mesh_flare_core = _build_flare_core_mesh()

	_mesh_flare_halo = QuadMesh.new()
	_mesh_flare_halo.size = Vector2(0.28, 0.28)

	_mesh_spark_quad = QuadMesh.new()
	_mesh_spark_quad.size = Vector2(0.032, 0.032)
	_mesh_spark_quad.material = _mat_spark_particle

	_mesh_smoke_quad = QuadMesh.new()
	_mesh_smoke_quad.size = Vector2(0.24, 0.24)
	_mesh_smoke_quad.material = _mat_smoke_particle

	_mesh_tripod_base = _build_tripod_base_mesh()
	_mesh_tripod_head_body = _build_tripod_head_body_mesh()
	_mesh_tripod_head_lens = _build_tripod_head_lens_mesh()

	_mesh_post_body = _build_perimeter_post_body_mesh()
	_mesh_post_reflective = _build_perimeter_post_reflective_mesh()

	_mesh_wheel_chock = _build_serrated_wheel_chock_mesh()


func _build_flare_body_mesh() -> ArrayMesh:
	## Waxed-red Orion fusee cardboard cylinder tilted nose-up on a dark wire bipod stand.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var c_red := Color(0.78, 0.09, 0.10)
	var c_red_dark := Color(0.56, 0.06, 0.07)
	var c_label := Color(0.92, 0.90, 0.84)
	var c_cap := Color(0.12, 0.12, 0.14)
	var c_wire := Color(0.22, 0.24, 0.27)

	# Fusee tilted +10.5 deg nose-up toward -Z so burning end clears wet asphalt cleanly
	var p_butt := Vector3(0.0, 0.020, 0.165)
	var p_tip := Vector3(0.0, 0.078, -0.165)
	var p_band0 := p_butt.lerp(p_tip, 0.34)
	var p_band1 := p_butt.lerp(p_tip, 0.56)
	var p_char := p_butt.lerp(p_tip, 0.92)
	var p_cap0 := p_butt + (p_butt - p_tip).normalized() * 0.022

	_add_tube_segment(st, p_cap0, p_butt, 0.021, 0.021, 10, c_cap, c_cap, true, false)
	_add_tube_segment(st, p_butt, p_band0, 0.0195, 0.0195, 10, c_red_dark, c_red, false, false)
	_add_tube_segment(st, p_band0, p_band1, 0.0202, 0.0202, 10, c_label, c_label, false, false)
	_add_tube_segment(st, p_band1, p_char, 0.0195, 0.0195, 10, c_red, c_red, false, false)
	_add_tube_segment(st, p_char, p_tip, 0.0190, 0.0175, 10, c_cap, c_cap, false, true)

	# Folded steel wire bipod stand supporting the nose end
	var stand_top := p_butt.lerp(p_tip, 0.72) - Vector3(0.0, 0.016, 0.0)
	_add_tube_segment(st, stand_top, Vector3(-0.068, 0.002, -0.055), 0.0035, 0.0035, 6, c_wire, c_wire, true, true)
	_add_tube_segment(st, stand_top, Vector3(0.068, 0.002, -0.055), 0.0035, 0.0035, 6, c_wire, c_wire, true, true)

	return st.commit()


func _build_flare_core_mesh() -> ArrayMesh:
	## Layered glowing crimson-magenta teardrop flame core + hot white-pink inner jet.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var c_hot := Color(1.0, 0.88, 0.94)
	var c_mag := Color(1.0, 0.14, 0.34)
	var c_tip := Color(1.0, 0.04, 0.18)

	# Outer magenta-red teardrop
	_add_frustum_y(st, Vector3(0.0, -0.010, 0.0), 0.014, 0.036, 0.036, 10, c_hot, c_mag, false)
	_add_frustum_y(st, Vector3(0.0, 0.026, 0.0), 0.036, 0.004, 0.088, 10, c_mag, c_tip, true)

	# Inner slanted forward sputtering jet
	_add_tube_segment(st, Vector3.ZERO, Vector3(0.0, 0.055, -0.042), 0.018, 0.005, 8, c_hot, c_mag, false, true)
	return st.commit()


func _build_tripod_base_mesh() -> ArrayMesh:
	## Telescoping yellow/black aluminum tripod legs + Pelican battery ballast pack + 3-stage mast to Y = 2.28 m.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var c_black := Color(0.11, 0.12, 0.14)
	var c_dark := Color(0.18, 0.20, 0.23)
	var c_yellow := Color(0.96, 0.76, 0.05)
	var c_yellow_d := Color(0.82, 0.62, 0.03)
	var c_silver := Color(0.74, 0.77, 0.80)
	var c_red := Color(0.88, 0.12, 0.10)

	# 1. Three splayed matte-black aluminum tripod legs (120 deg apart) + rubber feet + center stabilizer struts
	var collar_top := Vector3(0.0, 0.88, 0.0)
	var collar_mid := Vector3(0.0, 0.34, 0.0)
	for i in range(3):
		var ang := deg_to_rad(30.0 + 120.0 * float(i))
		var dir := Vector3(cos(ang), 0.0, sin(ang))
		var foot := dir * 0.62
		var leg_top := collar_top + dir * 0.042
		var leg_mid := foot.lerp(leg_top, 0.46)
		_add_tube_segment(st, foot + Vector3(0.0, 0.018, 0.0), leg_top, 0.019, 0.019, 8, c_black, c_dark, true, true)
		_add_frustum_y(st, foot, 0.034, 0.024, 0.026, 8, c_black, c_black, true)
		_add_tube_segment(st, collar_mid + dir * 0.035, leg_mid, 0.011, 0.011, 6, c_dark, c_dark, true, true)

	# Upper & lower machined aluminum spider collars
	_add_frustum_y(st, Vector3(0.0, 0.84, 0.0), 0.058, 0.052, 0.095, 12, c_black, c_dark, true)
	_add_frustum_y(st, Vector3(0.0, 0.31, 0.0), 0.050, 0.050, 0.065, 12, c_black, c_black, true)

	# 2. Rugged safety-yellow Pelican battery ballast pack mounted at tripod base (Y = 0.05..0.29 m)
	_add_box(st, Vector3(0.0, 0.17, 0.0), Vector3(0.32, 0.22, 0.22), Basis.IDENTITY, c_yellow)
	_add_box(st, Vector3(0.0, 0.285, 0.0), Vector3(0.335, 0.032, 0.235), Basis.IDENTITY, c_black)
	_add_box(st, Vector3(-0.11, 0.26, -0.114), Vector3(0.038, 0.06, 0.018), Basis.IDENTITY, c_black)
	_add_box(st, Vector3(0.11, 0.26, -0.114), Vector3(0.038, 0.06, 0.018), Basis.IDENTITY, c_black)
	_add_box(st, Vector3(0.0, 0.23, -0.114), Vector3(0.032, 0.032, 0.016), Basis.IDENTITY, c_red)

	# 3. Three-stage telescoping vertical mast (Y = 0.28 m -> 2.28 m)
	# Stage 1: Outer black mast tube
	_add_frustum_y(st, Vector3(0.0, 0.28, 0.0), 0.028, 0.028, 0.80, 12, c_black, c_dark, true)
	_add_frustum_y(st, Vector3(0.0, 1.05, 0.0), 0.038, 0.036, 0.075, 12, c_black, c_black, true)
	# Stage 2: High-vis safety-yellow telescoping middle section
	_add_frustum_y(st, Vector3(0.0, 1.08, 0.0), 0.022, 0.022, 0.64, 12, c_yellow_d, c_yellow, true)
	_add_frustum_y(st, Vector3(0.0, 1.69, 0.0), 0.032, 0.030, 0.068, 12, c_black, c_black, true)
	# Stage 3: Brushed aluminum upper section up to head pivot at Y = 2.28 m
	_add_frustum_y(st, Vector3(0.0, 1.72, 0.0), 0.017, 0.017, 0.56, 10, c_silver, c_silver, true)
	_add_frustum_y(st, Vector3(0.0, 2.24, 0.0), 0.028, 0.028, 0.055, 10, c_black, c_black, true)

	return st.commit()


func _build_tripod_head_body_mesh() -> ArrayMesh:
	## Horizontal T-bar yoke + twin articulated yellow/black cast-aluminum LED floodlight housings
	## (mounted on head_pivot at Y = 2.28 m so top edge sits at exact 2.45 m total height!).
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var c_black := Color(0.11, 0.12, 0.14)
	var c_fin := Color(0.18, 0.20, 0.23)
	var c_yellow := Color(0.96, 0.76, 0.05)

	# Horizontal T-bar aluminum crossbar (width = 0.58 m)
	_add_box(st, Vector3(0.0, 0.0, 0.0), Vector3(0.58, 0.036, 0.038), Basis.IDENTITY, c_black)

	# Twin articulated LED heads at X = -0.23 m and X = +0.23 m, splayed +/-7 deg outward
	for side_f: float in [-1.0, 1.0]:
		var cx := side_f * 0.23
		var head_basis := Basis(Vector3.UP, deg_to_rad(-side_f * 7.0))
		# Vertical U-yoke stem + side pivot arms
		_add_box(st, Vector3(cx, 0.042, 0.0), Vector3(0.042, 0.052, 0.036), head_basis, c_black)
		_add_box(st, Vector3(cx, 0.088, 0.015), Vector3(0.245, 0.164, 0.072), head_basis, c_black)
		# Safety-yellow rugged protective bumper frame around each LED head (top edge Y = 0.088 + 0.082 = 0.17 -> 2.45 m!)
		_add_box(st, Vector3(cx, 0.088 + 0.076, -0.018), Vector3(0.256, 0.018, 0.032), head_basis, c_yellow)
		_add_box(st, Vector3(cx, 0.088 - 0.076, -0.018), Vector3(0.256, 0.018, 0.032), head_basis, c_yellow)
		_add_box(st, Vector3(cx, 0.088, -0.018) + head_basis * Vector3(-0.120, 0.0, 0.0), Vector3(0.018, 0.164, 0.032), head_basis, c_yellow)
		_add_box(st, Vector3(cx, 0.088, -0.018) + head_basis * Vector3(0.120, 0.0, 0.0), Vector3(0.018, 0.164, 0.032), head_basis, c_yellow)
		# Rear aluminum heatsink fins
		for f in range(4):
			var fy := 0.038 + float(f) * 0.032
			_add_box(st, Vector3(cx, fy, 0.056), Vector3(0.21, 0.010, 0.022), head_basis, c_fin)

	return st.commit()


func _build_tripod_head_lens_mesh() -> ArrayMesh:
	## Twin 5600K daylight-white glowing LED emitter lens faces on the -Z front of both floodlight heads.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	for side_f: float in [-1.0, 1.0]:
		var cx := side_f * 0.23
		var head_basis := Basis(Vector3.UP, deg_to_rad(-side_f * 7.0))
		var center := Vector3(cx, 0.088, -0.026)
		_add_box(st, center, Vector3(0.208, 0.132, 0.014), head_basis, Color.WHITE)

	return st.commit()


func _build_perimeter_post_body_mesh() -> ArrayMesh:
	## Heavy octagonal black rubber ballast base + fluorescent safety-orange HDPE delineator shaft + T-top handle.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var c_rubber := Color(0.09, 0.095, 0.105)
	var c_rubber_top := Color(0.14, 0.145, 0.16)
	var c_orange := Color(0.98, 0.34, 0.03)
	var c_orange_d := Color(0.84, 0.26, 0.02)
	var c_eyelet := Color(0.12, 0.12, 0.14)

	# Heavy octagonal recycled-rubber base
	_add_frustum_y(st, Vector3.ZERO, 0.215, 0.195, 0.048, 8, c_rubber, c_rubber_top, true)
	_add_frustum_y(st, Vector3(0.0, 0.048, 0.0), 0.110, 0.072, 0.038, 8, c_rubber_top, c_rubber, true)

	# High-vis fluorescent orange vertical post (Y = 0.07 -> 1.06 m)
	_add_frustum_y(st, Vector3(0.0, 0.07, 0.0), 0.050, 0.046, 0.99, 12, c_orange_d, c_orange, true)

	# Black tape-tie ring collar at exact TAPE_TIE_HEIGHT_M (Y = 0.95 m)
	_add_frustum_y(st, Vector3(0.0, TAPE_TIE_HEIGHT_M - 0.018, 0.0), 0.056, 0.056, 0.036, 12, c_eyelet, c_eyelet, true)

	# Flanged T-top grab handle loop (Y = 1.06 -> 1.15 m)
	_add_box(st, Vector3(0.0, 1.105, 0.0), Vector3(0.145, 0.032, 0.052), Basis.IDENTITY, c_orange)
	_add_box(st, Vector3(0.0, 1.145, 0.0), Vector3(0.105, 0.022, 0.044), Basis.IDENTITY, c_orange_d)

	return st.commit()


func _build_perimeter_post_reflective_mesh() -> ArrayMesh:
	## Twin high-intensity retroreflective yellow/silver bands wrapping the upper shaft of the delineator post.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	_add_frustum_y(st, Vector3(0.0, 0.66, 0.0), 0.0505, 0.0502, 0.105, 12, Color.WHITE, Color.WHITE, false)
	_add_frustum_y(st, Vector3(0.0, 0.81, 0.0), 0.0500, 0.0497, 0.105, 12, Color.WHITE, Color.WHITE, false)
	return st.commit()


func _build_serrated_wheel_chock_mesh() -> ArrayMesh:
	## Authentic PF&R Ziamatic-style bright yellow cast-aluminum serrated wheel chock
	## (width = 0.26 m, depth = 0.30 m, height = 0.20 m; serrated tire ramp faces +Z!).
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	var c_yellow := Color(0.98, 0.80, 0.04)
	var c_yellow_d := Color(0.84, 0.65, 0.02)
	var c_cleat := Color(0.14, 0.15, 0.17)
	var c_handle := Color(0.12, 0.13, 0.15)

	var w := 0.26
	var hw := w * 0.5
	var z_back := -0.15   # Vertical rear face
	var z_toe := 0.15     # Low leading toe tucked under tire tread
	var h_back := 0.20
	var h_toe := 0.024

	# 1. Heavy bottom baseplate + underside black steel traction cleats
	_add_box(st, Vector3(0.0, 0.011, 0.0), Vector3(w, 0.022, 0.30), Basis.IDENTITY, c_yellow_d)
	for ci in range(4):
		var cz := lerpf(z_back + 0.03, z_toe - 0.03, float(ci) / 3.0)
		_add_box(st, Vector3(0.0, 0.004, cz), Vector3(w - 0.02, 0.008, 0.014), Basis.IDENTITY, c_cleat)

	# 2. Core triangular cast-aluminum wedge body (ramps up smoothly from z_toe to z_back)
	var p_bl_b := Vector3(-hw, 0.020, z_back)
	var p_br_b := Vector3( hw, 0.020, z_back)
	var p_bl_t := Vector3(-hw, h_back, z_back)
	var p_br_t := Vector3( hw, h_back, z_back)
	var p_fl_b := Vector3(-hw, 0.020, z_toe)
	var p_fr_b := Vector3( hw, 0.020, z_toe)
	var p_fl_t := Vector3(-hw, h_toe, z_toe)
	var p_fr_t := Vector3( hw, h_toe, z_toe)

	# Back vertical face (-Z)
	_add_quad_cw(st, p_br_b, p_br_t, p_bl_t, p_bl_b, Vector3.FORWARD, c_yellow_d)
	# Front low toe face (+Z)
	_add_quad_cw(st, p_fl_b, p_fl_t, p_fr_t, p_fr_b, Vector3.BACK, c_yellow_d)
	# Sloped tire-facing ramp (+Y / +Z)
	var ramp_n := Vector3(0.0, z_toe - z_back, h_back - h_toe).normalized()
	_add_quad_cw(st, p_bl_t, p_br_t, p_fr_t, p_fl_t, ramp_n, c_yellow)
	# Left side wall (-X)
	_add_quad_cw(st, p_fl_b, p_bl_b, p_bl_t, p_fl_t, Vector3.LEFT, c_yellow_d)
	# Right side wall (+X)
	_add_quad_cw(st, p_br_b, p_fr_b, p_fr_t, p_br_t, Vector3.RIGHT, c_yellow_d)

	# 3. Six crisp horizontal serrated aluminum traction teeth stepped up the ramp face!
	var slope_angle := atan2(h_back - h_toe, z_toe - z_back)
	var tooth_basis := Basis(Vector3.RIGHT, slope_angle)
	for ti in range(6):
		var frac := (float(ti) + 0.5) / 6.0
		var tz := lerpf(z_toe - 0.015, z_back + 0.020, frac)
		var ty := lerpf(h_toe, h_back, frac) + 0.008
		_add_box(st, Vector3(0.0, ty, tz), Vector3(w - 0.012, 0.016, 0.022), tooth_basis, c_yellow)

	# 4. External cast side stiffening ribs + rear rubberized steel grab handle
	_add_box(st, Vector3(-hw - 0.006, 0.075, -0.05), Vector3(0.012, 0.11, 0.16), Basis.IDENTITY, c_yellow)
	_add_box(st, Vector3( hw + 0.006, 0.075, -0.05), Vector3(0.012, 0.11, 0.16), Basis.IDENTITY, c_yellow)

	# Rear horizontal U-grab handle on the back wall (z_back = -0.15)
	_add_box(st, Vector3(-0.068, 0.125, z_back - 0.022), Vector3(0.016, 0.016, 0.044), Basis.IDENTITY, c_handle)
	_add_box(st, Vector3( 0.068, 0.125, z_back - 0.022), Vector3(0.016, 0.016, 0.044), Basis.IDENTITY, c_handle)
	_add_box(st, Vector3(0.0, 0.125, z_back - 0.042), Vector3(0.152, 0.018, 0.018), Basis.IDENTITY, c_handle)

	return st.commit()


# =============================================================================
# LOW-LEVEL GEOMETRY & UTILITY HELPERS
# =============================================================================

func _add_quad_cw(st: SurfaceTool, p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, normal: Vector3, col: Color) -> void:
	for v in [p0, p1, p2, p0, p2, p3]:
		st.set_normal(normal)
		st.set_color(col)
		st.add_vertex(v)


func _add_box(st: SurfaceTool, center: Vector3, size: Vector3, basis_m: Basis = Basis.IDENTITY, col: Color = Color.WHITE) -> void:
	var hx := size.x * 0.5
	var hy := size.y * 0.5
	var hz := size.z * 0.5
	var faces := [
		[Vector3.UP,      [Vector3(-hx, hy, -hz), Vector3(hx, hy, -hz), Vector3(hx, hy, hz), Vector3(-hx, hy, hz)]],
		[Vector3.DOWN,    [Vector3(-hx, -hy, hz), Vector3(hx, -hy, hz), Vector3(hx, -hy, -hz), Vector3(-hx, -hy, -hz)]],
		[Vector3.RIGHT,   [Vector3(hx, -hy, -hz), Vector3(hx, -hy, hz), Vector3(hx, hy, hz), Vector3(hx, hy, -hz)]],
		[Vector3.LEFT,    [Vector3(-hx, -hy, hz), Vector3(-hx, -hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, hy, hz)]],
		[Vector3.BACK,    [Vector3(-hx, -hy, hz), Vector3(-hx, hy, hz), Vector3(hx, hy, hz), Vector3(hx, -hy, hz)]],
		[Vector3.FORWARD, [Vector3(hx, -hy, -hz), Vector3(hx, hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, -hy, -hz)]],
	]
	for f in faces:
		var n: Vector3 = (basis_m * (f[0] as Vector3)).normalized()
		var pts: Array = f[1]
		var p0 := center + basis_m * (pts[0] as Vector3)
		var p1 := center + basis_m * (pts[1] as Vector3)
		var p2 := center + basis_m * (pts[2] as Vector3)
		var p3 := center + basis_m * (pts[3] as Vector3)
		_add_quad_cw(st, p0, p1, p2, p3, n, col)


func _add_frustum_y(
	st: SurfaceTool,
	center_bot: Vector3,
	r_bot: float,
	r_top: float,
	height_m: float,
	segs: int,
	col_bot: Color,
	col_top: Color,
	cap_top: bool = true
) -> void:
	var slope_y := (r_bot - r_top) / maxf(height_m, 0.005)
	for i in range(segs):
		var a0 := TAU * float(i) / float(segs)
		var a1 := TAU * float(i + 1) / float(segs)
		var c0 := cos(a0); var s0 := sin(a0)
		var c1 := cos(a1); var s1 := sin(a1)
		var b0 := center_bot + Vector3(c0 * r_bot, 0.0, s0 * r_bot)
		var b1 := center_bot + Vector3(c1 * r_bot, 0.0, s1 * r_bot)
		var t0 := center_bot + Vector3(c0 * r_top, height_m, s0 * r_top)
		var t1 := center_bot + Vector3(c1 * r_top, height_m, s1 * r_top)
		var n0 := Vector3(c0, slope_y, s0).normalized()
		var n1 := Vector3(c1, slope_y, s1).normalized()
		st.set_normal(n0); st.set_color(col_bot); st.add_vertex(b0)
		st.set_normal(n1); st.set_color(col_bot); st.add_vertex(b1)
		st.set_normal(n1); st.set_color(col_top); st.add_vertex(t1)
		st.set_normal(n0); st.set_color(col_bot); st.add_vertex(b0)
		st.set_normal(n1); st.set_color(col_top); st.add_vertex(t1)
		st.set_normal(n0); st.set_color(col_top); st.add_vertex(t0)
		if cap_top and r_top > 0.002:
			var tc := center_bot + Vector3(0.0, height_m, 0.0)
			st.set_normal(Vector3.UP); st.set_color(col_top); st.add_vertex(tc)
			st.set_normal(Vector3.UP); st.set_color(col_top); st.add_vertex(t0)
			st.set_normal(Vector3.UP); st.set_color(col_top); st.add_vertex(t1)


func _add_tube_segment(
	st: SurfaceTool,
	p0: Vector3,
	p1: Vector3,
	r0: float,
	r1: float,
	segs: int,
	col0: Color,
	col1: Color,
	cap0: bool = false,
	cap1: bool = false
) -> void:
	var axis := p1 - p0
	var length := axis.length()
	if length < 0.0005:
		return
	var up := axis / length
	var ref := Vector3.RIGHT if absf(up.x) < 0.85 else Vector3.FORWARD
	var u := up.cross(ref).normalized()
	var v := u.cross(up).normalized()
	var slope := (r0 - r1) / maxf(length, 0.005)

	for i in range(segs):
		var a0 := TAU * float(i) / float(segs)
		var a1 := TAU * float(i + 1) / float(segs)
		var d0 := u * cos(a0) + v * sin(a0)
		var d1 := u * cos(a1) + v * sin(a1)
		var b0 := p0 + d0 * r0
		var b1 := p0 + d1 * r0
		var t0 := p1 + d0 * r1
		var t1 := p1 + d1 * r1
		var n0 := (d0 + up * slope).normalized()
		var n1 := (d1 + up * slope).normalized()

		# Right-handed CW winding matching `_add_frustum_y`
		st.set_normal(n0); st.set_color(col0); st.add_vertex(b0)
		st.set_normal(n1); st.set_color(col0); st.add_vertex(b1)
		st.set_normal(n1); st.set_color(col1); st.add_vertex(t1)

		st.set_normal(n0); st.set_color(col0); st.add_vertex(b0)
		st.set_normal(n1); st.set_color(col1); st.add_vertex(t1)
		st.set_normal(n0); st.set_color(col1); st.add_vertex(t0)

		if cap1 and r1 > 0.001:
			st.set_normal(up); st.set_color(col1); st.add_vertex(p1)
			st.set_normal(up); st.set_color(col1); st.add_vertex(t0)
			st.set_normal(up); st.set_color(col1); st.add_vertex(t1)
		if cap0 and r0 > 0.001:
			st.set_normal(-up); st.set_color(col0); st.add_vertex(p0)
			st.set_normal(-up); st.set_color(col0); st.add_vertex(b1)
			st.set_normal(-up); st.set_color(col0); st.add_vertex(b0)


func _configure_hardware_instance(gi: GeometryInstance3D) -> void:
	gi.layers = LAYER_WORLD
	gi.visibility_range_end = HARDWARE_VIS_END_M
	gi.visibility_range_end_margin = HARDWARE_VIS_MARGIN_M
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _configure_vfx_instance(gi: GeometryInstance3D) -> void:
	gi.layers = LAYER_VFX
	gi.visibility_range_end = SPARK_VIS_END_M
	gi.visibility_range_end_margin = SPARK_VIS_MARGIN_M
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _sample_ground_y(pos: Vector3) -> float:
	if world_data != null:
		return world_data.sample_height(pos.x, pos.z)
	return pos.y


func _resolve_chock_ground_y(tire_world: Vector3, rig_origin_y: float, has_visual_pivot: bool) -> float:
	if world_data == null:
		return tire_world.y
	var dem_y := world_data.sample_height(tire_world.x, tire_world.z) + 0.016
	if has_visual_pivot:
		# Engine9Controller's visual_pivot already pitches with DEM terrain and sits on bay floors
		if absf(dem_y - tire_world.y) < 0.08:
			return dem_y
		return tire_world.y
	# Plain/mock rig Node3D: snap cleanly to DEM when parked near terrain, or honor explicit rig Y
	if absf(dem_y - rig_origin_y) < 0.35:
		return dem_y
	return rig_origin_y


func _push_clear_of_rig(pos: Vector3, rig_pos: Vector3, rig_fwd: Vector3, rig_right: Vector3, pad_m: float) -> Vector3:
	var rel := Vector3(pos.x - rig_pos.x, 0.0, pos.z - rig_pos.z)
	var along := rel.dot(rig_fwd)
	var side := rel.dot(rig_right)
	var half_len := 4.8 + pad_m
	var half_wid := 1.45 + pad_m
	if absf(along) < half_len and absf(side) < half_wid:
		var push_sign := 1.0 if side >= 0.0 else -1.0
		var new_side := push_sign * (half_wid + 0.45)
		return rig_pos + rig_fwd * along + rig_right * new_side
	return pos


func _flatten_dir(v: Vector3) -> Vector3:
	var flat := Vector3(v.x, 0.0, v.z)
	var l := flat.length()
	if l < 0.0001:
		return Vector3(0.0, 0.0, -1.0)
	return flat / l


func _normalize_item_id(raw: String) -> String:
	match raw:
		"flare", "road_flare", "flares":
			return "flare"
		"tripod", "floodlight", "scene_tripod", "light":
			return "tripod"
		"tape_post", "post", "perimeter_post", "tape", "fire_line":
			return "tape_post"
		_:
			return "flare"


func _get_night_factor() -> float:
	if weather_ctrl != null and is_instance_valid(weather_ctrl):
		return clampf(weather_ctrl.night_factor, 0.0, 1.0)
	return 0.0


func _get_wind_norm() -> float:
	if weather_ctrl != null and is_instance_valid(weather_ctrl):
		return clampf(weather_ctrl.wind_speed_mph / 28.0, 0.12, 1.0)
	return 0.22


func _read_rig_float(rig: Node3D, prop: String, fallback: float = 0.0) -> float:
	var v: Variant = rig.get(prop)
	if v != null:
		return float(v)
	if rig.has_meta(prop):
		return float(rig.get_meta(prop))
	return fallback


func _read_rig_bool(rig: Node3D, prop: String, fallback: bool = false) -> bool:
	var v: Variant = rig.get(prop)
	if v != null:
		return bool(v)
	if rig.has_meta(prop):
		return bool(rig.get_meta(prop))
	return fallback
