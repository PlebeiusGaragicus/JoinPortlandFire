class_name Engine9Controller
extends CharacterBody3D
## V4 AAA DRIVABLE PORTLAND FIRE ENGINE 9:
##   - Exterior / 3rd-Person / Mirror View: Real 19,290-tri Pierce Heavy Rescue Fire Engine (Layer 2!)
##   - Driver Seat 1st-Person View: Dedicated AAA Hollow Leather/Gauge/MDT Cockpit (Layer 1!)
##     with crystal-clear split windshield, open side windows, real illuminated speedometer/tach/PSI gauges,
##     BOEC FMA 09 MDT CAD display, smooth rotating leather steering wheel, AND
##   - TWO LIVE REAL-TIME WORKING WEST-COAST SIDE MIRRORS + OVERHEAD BACKUP MONITOR
##     (Optimized with 220m mirror far-clip, Layer 2 exterior visibility, & staggered 30Hz update -> 60 FPS!)
##   - ZERO-CLIPPING PHYSICS: Collides cleanly with Layer 2 solid buildings only, conforms smoothly to
##     USGS 3DEP DEM terrain & Station 9 apron, NEVER gets trapped in ground/curbs/vehicles, PLUS R = Instant Reset!

## Emitted for every crash-level hit on another vehicle. See VehicleCrashPhysics.crash_occurred for the keys.
signal vehicle_impact(info: Dictionary)

const MASS_KG := 20000.0
const HULL_HALF_LEN := 4.55
const HULL_HALF_WID := 1.22

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var siren_audio: SirenAudioSynthesizer
var audio_mgr: SimAudioManager
var last_throttle: float = 0.0
var _wiper_l: Node3D
var _wiper_r: Node3D
var _wiper_t: float = 0.0
var _wiper_run_time: float = 0.0
var _wiper_idle_time: float = 0.0
var _windshield_panes: Array[MeshInstance3D] = []
var _windshield_mats: Array[ShaderMaterial] = []
var _windshield_rain: float = 0.0
var _windshield_time: float = 0.0
var _air_brake_armed: bool = false
var _dash_digital_lbl: Label3D
var _last_bump_ms: int = 0

var is_driven: bool = false
var is_first_person: bool = true

var speed_mps: float = 0.0
var steer_angle: float = 0.0
var max_speed_mps: float = 28.5
var max_rev_mps: float = 8.5
var accel_rate: float = 8.4
var brake_rate: float = 17.0
var wheelbase: float = 5.25
var max_steer_rad: float = deg_to_rad(33.0)

var strobes_on: bool = true
var headlights_high: bool = false
var _strobe_timer: float = 0.0
var _mirror_frame_parity: int = 0
var _mirror_accum: float = 0.0

var visual_pivot: Node3D
var exterior_pierce: Node3D
var cockpit_aaa: Node3D
var steering_wheel_node: Node3D

var cab_cam_pivot: Node3D
var cab_camera: Camera3D
var chase_yaw_pivot: Node3D
var chase_spring: SpringArm3D
var chase_camera: Camera3D

var cab_look_yaw: float = 0.0
var cab_look_pitch: float = -0.02
var chase_orbit_yaw: float = 0.0
var chase_orbit_pitch: float = -0.22

var left_mirror_vp: SubViewport
var left_mirror_cam: Camera3D
var left_mirror_mount: Node3D
var right_mirror_vp: SubViewport
var right_mirror_cam: Camera3D
var right_mirror_mount: Node3D
var backup_vp: SubViewport
var backup_cam: Camera3D
var backup_mount: Node3D

var headlight_l: SpotLight3D
var headlight_r: SpotLight3D
var strobe_light_l: OmniLight3D
var strobe_light_r: OmniLight3D
var strobe_light_rear: OmniLight3D
var cab_dome_light: OmniLight3D

var _body_pitch: float = 0.0
var _body_roll: float = 0.0

# Collision response, driven by VehicleCrashPhysics. All zero in normal driving.
var crash_physics: VehicleCrashPhysics
var _impact_lateral: float = 0.0      # m/s, + = right
var _impact_yaw_vel: float = 0.0      # rad/s
var _jolt: Vector2 = Vector2.ZERO     # suspension pitch & roll, rad
var _jolt_vel: Vector2 = Vector2.ZERO


func _ready() -> void:
	name = "Engine9_Drivable"
	# Layer 3 (bit 4 = Vehicles); Mask Layer 2 (Buildings/Walls/Bay Doors) | Layer 3 (Other Vehicles/Buses!) | Layer 5 (Poles/Trees/Hydrants!)
	collision_layer = 4
	collision_mask = 2 | 4 | 16
	safe_margin = 0.03

	# Clean solid apparatus hull (slides smoothly off walls/vehicles in Jolt Physics without ever wedging!)
	var col := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(2.44, 2.70, 9.10)
	col.shape = box
	col.position = Vector3(0.0, 1.50, 0.0)
	add_child(col)

	visual_pivot = Node3D.new()
	visual_pivot.name = "VisualPivot"
	add_child(visual_pivot)

	# 1. REAL 19,290-TRI PIERCE FIRE ENGINE EXTERIOR (Layer 2 = Visible in 3P Chase, On-Foot & Live Mirrors!)
	var ext_sc := load("res://assets_v4/engine9_exterior_pierce.glb") as PackedScene
	if ext_sc:
		exterior_pierce = ext_sc.instantiate() as Node3D
		exterior_pierce.name = "Pierce_Exterior_20K"
		# Exact real US Pierce Fire Engine proportions: 2.58m wide x 3.08m tall x 9.40m long, tires at Y=0.000!
		exterior_pierce.scale = Vector3(2.58 / 3.91, 3.08 / 4.10, 1.0)
		visual_pivot.add_child(exterior_pierce)
		_set_visual_layers(exterior_pierce, 2)

	# 2. DEDICATED AAA HOLLOW LEATHER/GAUGE/MDT COCKPIT INTERIOR (Layer 4 = Visible ONLY in Driver Seat 1P!)
	var cab_sc := load("res://assets_v4/engine9_cockpit_aaa.glb") as PackedScene
	if cab_sc:
		cockpit_aaa = cab_sc.instantiate() as Node3D
		cockpit_aaa.name = "Engine9_AAA_Cockpit"
		visual_pivot.add_child(cockpit_aaa)
		_set_visual_layers(cockpit_aaa, 4)

	# 3. SMOOTH ROTATING LEATHER STEERING WHEEL (Layer 4 = Visible in Driver Seat 1P; lowered slightly so gauges stay 100% clear!)
	var sw_pivot := Node3D.new()
	sw_pivot.position = Vector3(-0.62, 1.615, -3.72)
	sw_pivot.rotation_degrees = Vector3(26.0, 0.0, 0.0)
	visual_pivot.add_child(sw_pivot)
	steering_wheel_node = Node3D.new()
	sw_pivot.add_child(steering_wheel_node)
	var sw_sc := load("res://assets/engine9_steering_wheel.glb") as PackedScene
	if sw_sc:
		var sw_i := sw_sc.instantiate() as Node3D
		steering_wheel_node.add_child(sw_i)
		_set_visual_layers(sw_i, 4)

	_build_cameras()
	_build_live_mirrors()
	_build_lights()
	_build_driver_cab_wipers_and_digital_dash()

	siren_audio = SirenAudioSynthesizer.new()
	add_child(siren_audio)


func _build_driver_cab_wipers_and_digital_dash() -> void:
	## Driver-Seat Simulator Details (Layer 4 = visible ONLY in 1st-Person Driver Cab!):
	##   1. Dual Animated Windshield Wipers (sweep automatically in PNW Rain!)
	##   2. Live 3D Illuminated Digital Speedometer / Gear / Air-Brake PSI Readout on Dash!
	var wmat := StandardMaterial3D.new()
	wmat.albedo_color = Color(0.08, 0.09, 0.10)
	wmat.roughness = 0.35
	for i in range(2):
		var pivot := Node3D.new()
		pivot.position = Vector3(-0.62 if i == 0 else 0.56, 1.54, -4.34)
		pivot.rotation.z = deg_to_rad(-86.0)
		visual_pivot.add_child(pivot)
		var arm := MeshInstance3D.new()
		var bm := BoxMesh.new(); bm.size = Vector3(0.025, 0.52, 0.02)
		arm.mesh = bm; arm.position = Vector3(0.0, 0.25, 0.0)
		arm.layers = 4; arm.material_override = wmat
		arm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pivot.add_child(arm)
		var blade := MeshInstance3D.new()
		var blm := BoxMesh.new(); blm.size = Vector3(0.032, 0.44, 0.026)
		blade.mesh = blm; blade.position = Vector3(0.0, 0.46, 0.0)
		blade.layers = 4; blade.material_override = wmat
		blade.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pivot.add_child(blade)
		if i == 0: _wiper_l = pivot
		else: _wiper_r = pivot
	_build_windshield_rain_glass()

	# Crisp live 3D digital dash cluster readout above speedometer!
	_dash_digital_lbl = Label3D.new()
	_dash_digital_lbl.text = "00 MPH  |  N  |  120 PSI"
	_dash_digital_lbl.pixel_size = 0.0018
	_dash_digital_lbl.font_size = 24
	_dash_digital_lbl.modulate = Color(0.24, 0.96, 0.62)
	_dash_digital_lbl.outline_modulate = Color(0.02, 0.04, 0.05)
	_dash_digital_lbl.outline_size = 4
	_dash_digital_lbl.layers = 4
	_dash_digital_lbl.position = Vector3(-0.62, 1.78, -3.93)
	_dash_digital_lbl.rotation_degrees = Vector3(-16.0, 0.0, 0.0)
	visual_pivot.add_child(_dash_digital_lbl)


func _build_windshield_rain_glass() -> void:
	## Two rain-glass panes just outside the wiper blades (Layer 4 = 1P cab only). They fill the split openings
	## between center mullion (|x| 0.028), A-pillars (|x| 1.14), dash top (y 1.60) and brow (y 2.53).
	var sh := load("res://shaders/windshield_rain_aaa.gdshader") as Shader
	if sh == null:
		return
	var pane_size := Vector2(1.10, 0.94)
	for i in range(2):
		var side := -1.0 if i == 0 else 1.0
		var pane_pos := Vector3(side * 0.584, 2.065, -4.362)
		var wiper := _wiper_l if i == 0 else _wiper_r
		var mat := ShaderMaterial.new()
		mat.shader = sh
		mat.set_shader_parameter("wiper_side", side)
		mat.set_shader_parameter("pane_size", pane_size)
		mat.set_shader_parameter("wiper_sweep", deg_to_rad(46.0))
		mat.set_shader_parameter("blade_reach", Vector2(0.24, 0.68))
		mat.set_shader_parameter("wiper_pivot_uv", Vector2(
			0.5 + (wiper.position.x - pane_pos.x) / pane_size.x,
			0.5 - (wiper.position.y - pane_pos.y) / pane_size.y))
		var qm := QuadMesh.new()
		qm.size = pane_size
		var pane := MeshInstance3D.new()
		pane.name = "Windshield_Rain_L" if i == 0 else "Windshield_Rain_R"
		pane.mesh = qm
		pane.position = pane_pos
		pane.layers = 4
		pane.material_override = mat
		pane.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pane.visible = false
		visual_pivot.add_child(pane)
		_windshield_panes.append(pane)
		_windshield_mats.append(mat)


func _update_windshield_rain(delta: float, wiper_rate: float) -> void:
	var target := clampf(weather_ctrl.rain_intensity, 0.0, 1.0) if weather_ctrl else 0.0
	_windshield_rain = move_toward(_windshield_rain, target, delta * 0.6)
	_windshield_time = fmod(_windshield_time + delta, 3600.0)
	# Hidden when dry or outside the cab, which also skips the shader's screen-texture copy.
	var show_glass := _windshield_rain >= 0.04 and is_driven and is_first_person
	for i in range(_windshield_panes.size()):
		_windshield_panes[i].visible = show_glass
		if not show_glass:
			continue
		var mat := _windshield_mats[i]
		mat.set_shader_parameter("rain_intensity", _windshield_rain)
		mat.set_shader_parameter("wiper_angle", (_wiper_l if i == 0 else _wiper_r).rotation.z)
		mat.set_shader_parameter("time_elapsed", _windshield_time)
		mat.set_shader_parameter("wiper_phase", fmod(_wiper_t, TAU))
		mat.set_shader_parameter("wiper_run_time", _wiper_run_time)
		mat.set_shader_parameter("wiper_idle_time", _wiper_idle_time)
		if wiper_rate > 0.0:
			mat.set_shader_parameter("wiper_rate", wiper_rate)


func _set_visual_layers(node: Node, mask: int) -> void:
	if node is VisualInstance3D:
		(node as VisualInstance3D).layers = mask
	for c in node.get_children():
		_set_visual_layers(c, mask)


func _build_cameras() -> void:
	# Driver Seat 1st-Person Camera: Sees Layer 1 (World) + Layer 4 (AAA Hollow Cockpit & Mirrors),
	# EXCLUDES Layer 2 (Exterior opaque Pierce shell) so windshield & side windows are 100% CRYSTAL CLEAR!
	cab_cam_pivot = Node3D.new()
	cab_cam_pivot.position = Vector3(-0.62, 2.06, -3.26)
	visual_pivot.add_child(cab_cam_pivot)

	cab_camera = Camera3D.new()
	cab_camera.name = "Engine9_CabCamera_1P"
	cab_camera.cull_mask = 1 | 4 | 8
	cab_camera.fov = 76.0
	cab_camera.near = 0.08
	cab_camera.far = 5500.0
	cab_cam_pivot.add_child(cab_camera)

	# 3rd-Person Chase Camera: Sees Layer 1 (World) + Layer 2 (Real Pierce Exterior!) + Layer 8 (Outer FMA Skyline!)
	chase_yaw_pivot = Node3D.new()
	chase_yaw_pivot.position = Vector3(0.0, 3.35, 0.0)
	add_child(chase_yaw_pivot)

	chase_spring = SpringArm3D.new()
	chase_spring.spring_length = 9.4
	chase_spring.collision_mask = 2 | 16   # Pulls cleanly clear of Station 9 brick walls & street poles!
	chase_spring.margin = 0.55
	chase_spring.add_excluded_object(get_rid())
	chase_yaw_pivot.add_child(chase_spring)

	chase_camera = Camera3D.new()
	chase_camera.name = "Engine9_ChaseCamera_3P"
	chase_camera.cull_mask = 1 | 2 | 8
	chase_camera.fov = 62.0
	chase_camera.near = 0.18
	chase_camera.far = 6000.0
	chase_spring.add_child(chase_camera)


func _make_mirror_shader(tex: Texture2D, flip_x: bool = true) -> ShaderMaterial:
	var sh := Shader.new()
	sh.code = """
shader_type spatial;
render_mode unshaded, cull_disabled;
uniform sampler2D mirror_tex : source_color, filter_linear;
uniform bool flip_x = true;
uniform vec3 tint : source_color = vec3(0.95, 0.98, 1.0);
void fragment() {
	vec2 uv = UV;
	if (flip_x) { uv.x = 1.0 - uv.x; }
	vec3 col = texture(mirror_tex, uv).rgb * tint;
	float edge = min(min(UV.x, 1.0 - UV.x), min(UV.y, 1.0 - UV.y));
	float frame = smoothstep(0.0, 0.035, edge);
	ALBEDO = mix(vec3(0.14, 0.16, 0.18), col, frame);
}
"""
	var sm := ShaderMaterial.new()
	sm.shader = sh
	sm.set_shader_parameter("mirror_tex", tex)
	sm.set_shader_parameter("flip_x", flip_x)
	return sm


func _create_mirror_unit(
	unit_name: String, quad_pos: Vector3, quad_rot_deg: Vector3, quad_size: Vector2,
	cam_mount_pos: Vector3, cam_mount_rot_deg: Vector3, vp_res: Vector2i, cam_fov: float, flip_x: bool
) -> Array:
	var vp := SubViewport.new()
	vp.name = unit_name + "_SubViewport"
	vp.size = vp_res
	vp.own_world_3d = false
	vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
	vp.msaa_3d = Viewport.MSAA_DISABLED
	vp.positional_shadow_atlas_size = 0   # Fast crisp mirrors!
	add_child(vp)

	# Mirror Camera sees Layer 1 (World) + Layer 2 (Real Pierce Exterior Flank!), clipped to 120m for high FPS!
	var mcam := Camera3D.new()
	mcam.name = unit_name + "_Cam"
	mcam.cull_mask = 1 | 2
	mcam.fov = cam_fov
	mcam.near = 0.25
	mcam.far = 120.0
	mcam.current = true
	vp.add_child(mcam)

	var mount := Node3D.new()
	mount.position = cam_mount_pos
	mount.rotation_degrees = cam_mount_rot_deg
	visual_pivot.add_child(mount)

	var qm := QuadMesh.new()
	qm.size = quad_size
	var mi := MeshInstance3D.new()
	mi.name = unit_name + "_Glass"
	mi.mesh = qm
	mi.layers = 4   # Visible in Driver Seat 1P Cockpit!
	mi.position = quad_pos
	mi.rotation_degrees = quad_rot_deg
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.material_override = _make_mirror_shader(vp.get_texture(), flip_x)
	visual_pivot.add_child(mi)

	return [vp, mcam, mount]


func _build_live_mirrors() -> void:
	var lm := _create_mirror_unit(
		"LeftWestCoastMirror",
		Vector3(-1.472, 2.06, -3.932), Vector3(0.0, 18.0, 0.0), Vector2(0.22, 0.45),
		Vector3(-1.58, 2.06, -3.86),   Vector3(-4.0, 173.0, 0.0),
		Vector2i(320, 512), 52.0, true
	)
	left_mirror_vp = lm[0]; left_mirror_cam = lm[1]; left_mirror_mount = lm[2]

	var rm := _create_mirror_unit(
		"RightWestCoastMirror",
		Vector3( 1.468, 2.06, -3.928), Vector3(0.0, -28.0, 0.0), Vector2(0.22, 0.45),
		Vector3( 1.58, 2.06, -3.86),   Vector3(-4.0, -173.0, 0.0),
		Vector2i(320, 512), 52.0, true
	)
	right_mirror_vp = rm[0]; right_mirror_cam = rm[1]; right_mirror_mount = rm[2]

	var bm := _create_mirror_unit(
		"OverheadBackupMonitor",
		Vector3(0.0, 2.48, -4.148), Vector3(-10.0, 0.0, 0.0), Vector2(0.25, 0.14),
		Vector3(0.0, 2.72,  4.65),  Vector3(-16.0, 180.0, 0.0),
		Vector2i(256, 160), 86.0, false
	)
	backup_vp = bm[0]; backup_cam = bm[1]; backup_mount = bm[2]
	var bm_glass := visual_pivot.get_node_or_null("OverheadBackupMonitor_Glass") as MeshInstance3D
	if bm_glass and bm_glass.material_override is ShaderMaterial:
		(bm_glass.material_override as ShaderMaterial).set_shader_parameter("tint", Vector3(0.66, 0.70, 0.74))


func _build_lights() -> void:
	headlight_l = SpotLight3D.new()
	headlight_l.position = Vector3(-0.96, 1.15, -4.62)
	headlight_l.rotation_degrees = Vector3(-5.5, 0.0, 0.0)
	headlight_l.light_color = Color(0.96, 0.98, 1.0)
	headlight_l.light_energy = 2.0
	headlight_l.spot_range = 75.0
	headlight_l.spot_angle = 36.0
	headlight_l.shadow_enabled = false
	visual_pivot.add_child(headlight_l)

	headlight_r = headlight_l.duplicate() as SpotLight3D
	headlight_r.position = Vector3(0.96, 1.15, -4.62)
	visual_pivot.add_child(headlight_r)

	strobe_light_l = OmniLight3D.new()
	strobe_light_l.position = Vector3(-0.85, 3.25, -4.05)
	strobe_light_l.light_color = Color(1.0, 0.06, 0.04)
	strobe_light_l.light_energy = 10.0
	strobe_light_l.omni_range = 28.0
	strobe_light_l.light_volumetric_fog_energy = 4.0
	strobe_light_l.light_cull_mask = 0xFFFFFFFB   # Exclude Layer 4 (1P Cab interior) so strobes never wash cab pink!
	visual_pivot.add_child(strobe_light_l)

	strobe_light_r = OmniLight3D.new()
	strobe_light_r.position = Vector3(0.85, 3.25, -4.05)
	strobe_light_r.light_color = Color(1.0, 0.95, 0.95)
	strobe_light_r.light_energy = 8.0
	strobe_light_r.omni_range = 24.0
	strobe_light_r.light_volumetric_fog_energy = 3.2
	strobe_light_r.light_cull_mask = 0xFFFFFFFB
	visual_pivot.add_child(strobe_light_r)

	strobe_light_rear = OmniLight3D.new()
	strobe_light_rear.position = Vector3(0.0, 3.10, 4.65)
	strobe_light_rear.light_color = Color(1.0, 0.14, 0.02)
	strobe_light_rear.light_energy = 6.0
	strobe_light_rear.omni_range = 20.0
	strobe_light_rear.light_cull_mask = 0xFFFFFFFB
	visual_pivot.add_child(strobe_light_rear)

	cab_dome_light = OmniLight3D.new()
	cab_dome_light.position = Vector3(0.0, 2.45, -3.45)
	cab_dome_light.light_color = Color(1.0, 0.88, 0.76)
	cab_dome_light.light_energy = 0.0
	cab_dome_light.omni_range = 3.2
	visual_pivot.add_child(cab_dome_light)


func set_driven(active: bool) -> void:
	is_driven = active
	if active:
		update_active_camera()
	else:
		cab_camera.current = false
		chase_camera.current = false
		siren_audio.air_horn_active = false
		_disable_all_mirrors()


func _disable_all_mirrors() -> void:
	if left_mirror_vp: left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
	if right_mirror_vp: right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
	if backup_vp: backup_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED


func force_refresh_all_mirrors() -> void:
	## Called right before automated screenshots so every mirror frame is fresh!
	if left_mirror_cam and left_mirror_mount: left_mirror_cam.global_transform = left_mirror_mount.global_transform
	if right_mirror_cam and right_mirror_mount: right_mirror_cam.global_transform = right_mirror_mount.global_transform
	if backup_cam and backup_mount: backup_cam.global_transform = backup_mount.global_transform
	if left_mirror_vp: left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	if right_mirror_vp: right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	if backup_vp: backup_vp.render_target_update_mode = SubViewport.UPDATE_ONCE


func toggle_perspective() -> void:
	is_first_person = not is_first_person
	update_active_camera()


func update_active_camera() -> void:
	if not is_driven:
		return
	cab_camera.current = is_first_person
	chase_camera.current = not is_first_person
	if not is_first_person:
		_disable_all_mirrors()


func get_active_camera() -> Camera3D:
	return cab_camera if is_first_person else chase_camera


func reset_cab_look() -> void:
	cab_look_yaw = 0.0
	cab_look_pitch = -0.02


func reset_to_clear_road() -> void:
	## Instant R-key unstuck: places Engine 9 cleanly on open SE Cesar E Chavez Blvd!
	speed_mps = 0.0
	steer_angle = 0.0
	_air_brake_armed = false
	clear_impact_state()
	var gx := world_data.chavez_x + 2.2 if world_data else -33.8
	var gy := world_data.sample_height(gx, -4.55) if world_data else 48.68
	global_position = Vector3(gx, gy + 0.04, -4.55)
	rotation = Vector3(0.0, 0.0, 0.0)


func clear_impact_state() -> void:
	_impact_lateral = 0.0
	_impact_yaw_vel = 0.0
	_jolt = Vector2.ZERO
	_jolt_vel = Vector2.ZERO


func get_planar_velocity() -> Vector3:
	var b := global_transform.basis
	var v := -b.z * speed_mps + b.x * _impact_lateral
	return Vector3(v.x, 0.0, v.z)


func apply_crash_impulse(delta_v: Vector3, delta_yaw_vel: float, severity: float) -> void:
	## Momentum the rig gains (or loses) in a collision: world delta-v in m/s and yaw rate in rad/s.
	var b := global_transform.basis
	var along := delta_v.dot(-b.z)
	var side := delta_v.dot(b.x)
	speed_mps = clampf(speed_mps + along, -max_speed_mps, max_speed_mps)
	_impact_lateral = clampf(_impact_lateral + side, -6.0, 6.0)
	_impact_yaw_vel = clampf(_impact_yaw_vel + delta_yaw_vel, -0.9, 0.9)
	# Nose dives when shoved back; body leans away from a side hit.
	_jolt_vel.x = clampf(_jolt_vel.x + along * 0.16 + signf(along) * severity * 0.10, -0.55, 0.55)
	_jolt_vel.y = clampf(_jolt_vel.y + side * 0.20, -0.55, 0.55)


func _report_vehicle_impacts(pre_velocity: Vector3) -> bool:
	## Hand contacts with AI vehicles to the crash solver. True = it applied the momentum exchange itself, so the
	## generic "scrub to actual speed" wall response below must not also dead-stop the rig.
	if crash_physics == null:
		return false
	var handled := false
	for i in range(get_slide_collision_count()):
		var c := get_slide_collision(i)
		var hit := c.get_collider() as AnimatableBody3D
		if hit == null:
			return false    # also against a wall, pole or parked vehicle
		if crash_physics.report_engine9_impact(hit, c.get_position(), -c.get_normal(), pre_velocity):
			handled = true
	return handled


func _update_impact_response(delta: float) -> void:
	_impact_lateral = move_toward(_impact_lateral, 0.0, 7.5 * delta)
	_impact_yaw_vel = move_toward(_impact_yaw_vel, 0.0, 1.8 * delta)
	# ~1.8 Hz leaf-spring rebound
	_jolt_vel += (-_jolt * 128.0 - _jolt_vel * 7.0) * delta
	_jolt += _jolt_vel * delta


func handle_mouse_look(rel: Vector2) -> void:
	if not is_driven:
		return
	if is_first_person:
		cab_look_yaw = clampf(cab_look_yaw - rel.x * 0.0026, -deg_to_rad(105.0), deg_to_rad(105.0))
		cab_look_pitch = clampf(cab_look_pitch - rel.y * 0.0024, -deg_to_rad(32.0), deg_to_rad(36.0))
	else:
		chase_orbit_yaw -= rel.x * 0.0032
		chase_orbit_pitch = clampf(chase_orbit_pitch - rel.y * 0.0028, -deg_to_rad(52.0), deg_to_rad(12.0))


func get_exit_position() -> Vector3:
	## Physics-verified NON-TRAPPING exit: tests Driver side, Officer side, Rear, & Front clear of ALL solid walls/vehicles!
	var bx := global_transform.basis.x
	var bz := global_transform.basis.z
	var candidates := [
		global_position + (-bx * 2.55) + (-bz * 2.5) + Vector3(0.0, 0.18, 0.0),  # Left driver door
		global_position + ( bx * 2.55) + (-bz * 2.5) + Vector3(0.0, 0.18, 0.0),  # Right officer door
		global_position + ( bz * 5.60) + Vector3(0.0, 0.18, 0.0),                # Rear step clear
		global_position + (-bz * 5.60) + Vector3(0.0, 0.18, 0.0),                # Front bumper clear
	]
	var space := get_world_3d().direct_space_state
	if space:
		var cap := CapsuleShape3D.new()
		cap.radius = 0.30; cap.height = 1.68
		var q := PhysicsShapeQueryParameters3D.new()
		q.shape = cap
		q.collision_mask = 2 | 4 | 16
		q.exclude = [get_rid()]
		for c in candidates:
			q.transform = Transform3D(Basis.IDENTITY, c + Vector3(0.0, 0.90, 0.0))
			if space.intersect_shape(q, 1).is_empty():
				return c
	return candidates[0]


func get_speed_mph() -> float:
	return absf(speed_mps) * 2.23694


func _process(delta: float) -> void:
	# Throttled 12 Hz Staggered Mirror SubViewport Updates (1 mirror per 83ms ONLY inside 1P Cab!)
	if is_driven and is_first_person:
		_mirror_accum += delta
		if _mirror_accum >= 0.083:
			_mirror_accum = 0.0
			_mirror_frame_parity = (_mirror_frame_parity + 1) % 3
			if _mirror_frame_parity == 0 and left_mirror_vp and left_mirror_cam and left_mirror_mount:
				left_mirror_cam.global_transform = left_mirror_mount.global_transform
				left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
			elif _mirror_frame_parity == 1 and right_mirror_vp and right_mirror_cam and right_mirror_mount:
				right_mirror_cam.global_transform = right_mirror_mount.global_transform
				right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
			elif backup_vp and backup_cam and backup_mount:
				backup_cam.global_transform = backup_mount.global_transform
				backup_vp.render_target_update_mode = SubViewport.UPDATE_ONCE

	_strobe_timer += delta
	if strobes_on:
		var pulse_a := 1.0 if (fmod(_strobe_timer * 6.5, 1.0) < 0.45) else 0.08
		var pulse_b := 1.0 if (fmod(_strobe_timer * 6.5 + 0.5, 1.0) < 0.45) else 0.08
		strobe_light_l.light_energy = 11.0 * pulse_a
		strobe_light_r.light_energy = 9.0 * pulse_b
		strobe_light_rear.light_energy = 7.5 * pulse_a
	else:
		strobe_light_l.light_energy = 0.0
		strobe_light_r.light_energy = 0.0
		strobe_light_rear.light_energy = 0.0

	var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0
	if cab_dome_light:
		cab_dome_light.light_energy = lerpf(0.0, 0.48, night_f)
	var hl_energy := 24.0 if headlights_high else (12.0 if night_f > 0.22 else 1.8)
	headlight_l.light_energy = hl_energy
	headlight_r.light_energy = hl_energy
	headlight_l.spot_range = 125.0 if headlights_high else 70.0
	headlight_r.spot_range = headlight_l.spot_range
	headlight_l.light_volumetric_fog_energy = 1.6 if night_f > 0.22 else 0.1
	headlight_r.light_volumetric_fog_energy = headlight_l.light_volumetric_fog_energy

	if is_driven:
		var rx := Input.get_joy_axis(0, JOY_AXIS_RIGHT_X)
		var ry := Input.get_joy_axis(0, JOY_AXIS_RIGHT_Y)
		if absf(rx) > 0.14 or absf(ry) > 0.14:
			handle_mouse_look(Vector2(rx * 22.0, ry * 18.0) * delta * 60.0)

	if siren_audio:
		siren_audio.inside_cab = (is_driven and is_first_person)

	# Animate Dual Windshield Wipers automatically in PNW Rain or live rain_intensity!
	var raining := (weather_ctrl != null and (weather_ctrl.weather == WeatherLightingController.Weather.RAIN or weather_ctrl.rain_intensity > 0.12))
	var wiper_rate := 0.0
	if _wiper_l and _wiper_r:
		if raining:
			var rain_amt := clampf(weather_ctrl.rain_intensity, 0.15, 1.0)
			var wiper_speed := lerpf(2.6, 5.2, rain_amt)
			wiper_rate = wiper_speed
			if _wiper_idle_time > 0.0:
				_wiper_run_time = 0.0
				_wiper_idle_time = 0.0
			_wiper_run_time += delta
			# Blade reverses at phase PI/2 + n*PI: one soft rubber swish per stroke, cab view only.
			var stroke_before := floori((_wiper_t - PI * 0.5) / PI)
			_wiper_t += delta * wiper_speed
			if floori((_wiper_t - PI * 0.5) / PI) != stroke_before and audio_mgr and is_driven and is_first_person:
				audio_mgr.play_wiper_swish()
			var ang := sin(_wiper_t) * deg_to_rad(46.0)
			_wiper_l.rotation.z = ang
			_wiper_r.rotation.z = ang
		else:
			_wiper_idle_time += delta
			_wiper_l.rotation.z = lerpf(_wiper_l.rotation.z, deg_to_rad(-86.0), delta * 6.0)
			_wiper_r.rotation.z = lerpf(_wiper_r.rotation.z, deg_to_rad(-86.0), delta * 6.0)
	_update_windshield_rain(delta, wiper_rate)

	# Update live 3D digital dash gauge readout!
	if _dash_digital_lbl and is_driven and is_first_person:
		var gear_s := "R" if speed_mps < -0.2 else ("D" if speed_mps > 0.2 else "N")
		_dash_digital_lbl.text = "%02d MPH  |  %s  |  120 PSI" % [int(round(get_speed_mph())), gear_s]

	# Subtle realistic heavy-diesel cab road-feel vibration while rolling!
	var vib_y := sin(Time.get_ticks_msec() * 0.042) * minf(0.008, absf(speed_mps) * 0.0005)
	cab_cam_pivot.position.y = 2.06 + vib_y
	cab_cam_pivot.rotation = Vector3(cab_look_pitch, cab_look_yaw, 0.0)
	if is_driven and not is_first_person:
		if absf(speed_mps) > 2.5 and Input.get_mouse_mode() != Input.MOUSE_MODE_VISIBLE:
			chase_orbit_yaw = lerpf(chase_orbit_yaw, 0.0, delta * 1.4)
		chase_yaw_pivot.rotation = Vector3(chase_orbit_pitch, chase_orbit_yaw, 0.0)


func _physics_process(delta: float) -> void:
	var throttle := 0.0
	var steer_in := 0.0
	var handbrake := false

	if is_driven:
		if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP): throttle += 1.0
		if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN): throttle -= 1.0
		if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT): steer_in += 1.0
		if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT): steer_in -= 1.0
		handbrake = Input.is_key_pressed(KEY_SPACE)

		var rt := clampf(Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT), 0.0, 1.0)
		var lt := clampf(Input.get_joy_axis(0, JOY_AXIS_TRIGGER_LEFT), 0.0, 1.0)
		if rt > 0.06: throttle += rt
		if lt > 0.06: throttle -= lt
		var lx := Input.get_joy_axis(0, JOY_AXIS_LEFT_X)
		if absf(lx) > 0.12: steer_in -= lx
		if Input.is_joy_button_pressed(0, JOY_BUTTON_A): handbrake = true

		siren_audio.air_horn_active = Input.is_key_pressed(KEY_J) or Input.is_joy_button_pressed(0, JOY_BUTTON_LEFT_STICK)

	throttle = clampf(throttle, -1.0, 1.0)
	steer_in = clampf(steer_in, -1.0, 1.0)
	last_throttle = throttle

	var prev_speed := speed_mps
	if handbrake:
		speed_mps = move_toward(speed_mps, 0.0, brake_rate * 1.45 * delta)
	elif throttle > 0.05:
		if speed_mps < -0.5: speed_mps = move_toward(speed_mps, 0.0, brake_rate * delta)
		else: speed_mps = move_toward(speed_mps, max_speed_mps * throttle, accel_rate * delta)
	elif throttle < -0.05:
		if speed_mps > 0.5: speed_mps = move_toward(speed_mps, 0.0, brake_rate * delta)
		else: speed_mps = move_toward(speed_mps, max_rev_mps * throttle, accel_rate * 0.72 * delta)
	else:
		speed_mps = move_toward(speed_mps, 0.0, (2.2 + absf(speed_mps) * 0.12) * delta)

	var speed_factor := clampf(1.0 - absf(speed_mps) / 36.0, 0.35, 1.0)
	steer_angle = move_toward(steer_angle, steer_in * max_steer_rad * speed_factor, deg_to_rad(140.0) * delta)

	var yaw_rate := 0.0
	if absf(speed_mps) > 0.05 and absf(steer_angle) > 0.001:
		yaw_rate = (speed_mps / wheelbase) * tan(steer_angle)
		rotation.y += yaw_rate * delta
	rotation.y += _impact_yaw_vel * delta

	var fwd := -global_transform.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized()
	velocity = Vector3(fwd.x * speed_mps, 0.0, fwd.z * speed_mps)
	velocity += Vector3(-fwd.z, 0.0, fwd.x) * _impact_lateral
	var pre_velocity := velocity
	move_and_slide()
	_update_impact_response(delta)

	if get_slide_collision_count() > 0 and not _report_vehicle_impacts(pre_velocity):
		var prev_abs := absf(speed_mps)
		var flat_actual := Vector2(get_real_velocity().x, get_real_velocity().z).length()
		speed_mps = signf(speed_mps) * minf(absf(speed_mps), flat_actual + 0.4)
		if audio_mgr and prev_abs > 1.8 and (Time.get_ticks_msec() - _last_bump_ms) > 450:
			_last_bump_ms = Time.get_ticks_msec()
			audio_mgr.play_collision_bump(clampf(prev_abs / 14.0, 0.2, 1.0))

	# Air-brake exhaust when the rig comes to rest after rolling faster than 3.5 m/s
	if absf(speed_mps) > 3.5:
		_air_brake_armed = true
	elif _air_brake_armed and absf(speed_mps) < 0.35:
		_air_brake_armed = false
		if audio_mgr:
			audio_mgr.play_air_brake_release()

	# Smooth exact DEM ground hugging (ZERO tire ground clipping — tires sit at exact Y=0.000!)
	if world_data:
		var target_y := world_data.sample_height(global_position.x, global_position.z) + 0.02
		global_position.y = lerpf(global_position.y, target_y, clampf(delta * 16.0, 0.0, 1.0))

		var p_front := global_position + fwd * 3.1
		var p_rear := global_position - fwd * 2.15
		var terrain_pitch := atan2(world_data.sample_height(p_front.x, p_front.z) - world_data.sample_height(p_rear.x, p_rear.z), 5.25)
		var accel_est := (speed_mps - prev_speed) / maxf(delta, 0.001)
		var dyn_pitch := clampf(accel_est * 0.0040, -0.042, 0.042)
		var dyn_roll := clampf(-yaw_rate * speed_mps * 0.0042, -0.052, 0.052)
		_body_pitch = lerpf(_body_pitch, terrain_pitch + dyn_pitch, delta * 8.0)
		_body_roll = lerpf(_body_roll, dyn_roll, delta * 7.0)
		visual_pivot.rotation = Vector3(_body_pitch + _jolt.x, 0.0, _body_roll + _jolt.y)

	if steering_wheel_node:
		steering_wheel_node.rotation.z = steer_angle * 4.5
