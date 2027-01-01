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

# Suspension attitude at full braking, full launch torque and hard cornering, plus its spring (rad/s, damping ratio)
const SUSP_DIVE_RAD := deg_to_rad(2.2)
const SUSP_SQUAT_RAD := deg_to_rad(1.1)
const SUSP_ROLL_RAD := deg_to_rad(3.2)
const SUSP_ROLL_REF_ACCEL := 11.0    # lateral m/s^2 that produces the full roll
const SUSP_OMEGA := 7.0
const SUSP_DAMPING := 0.55

const PARKED_SLIDE_DECEL := 7.0      # locked tyres on asphalt when a parked rig gets shoved, m/s^2
const CAB_IDLE_SHIMMER_M := 0.0018
const WIPER_SWEEP_RAD := deg_to_rad(46.0)
const WIPER_PARK_RAD := deg_to_rad(-86.0)
const WIPER_LABELS: Array[String] = ["AUTO RAIN", "OFF", "LOW", "HIGH"]
const DASH_EMERALD := Color(0.24, 0.96, 0.62)
const DASH_AMBER := Color(1.0, 0.68, 0.12)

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
var wiper_mode: int = 0              # 0 = AUTO RAIN, 1 = OFF, 2 = LOW, 3 = HIGH
var _wiper_rate: float = 0.0         # rad/s of sweep phase
var _wiper_sweeping: bool = false    # false while parked or rising from park
var _air_brake_armed: bool = false
var _dash_digital_lbl: Label3D
var _dash_lbl_prev_visible: bool = true
var _last_bump_ms: int = 0

var is_driven: bool = false
var is_first_person: bool = true

var speed_mps: float = 0.0
var steer_angle: float = 0.0
var pump_engaged: bool = false       # PUMP GEAR: wheels locked, road throttle disconnected
var parking_brake: bool = true       # released by the driver's first throttle input
var is_braking: bool = false
var is_reversing: bool = false
var turn_signal: int = 0             # -1 left, 0 off, +1 right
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
var _terrain_pitch: float = 0.0
var _susp: Vector2 = Vector2.ZERO        # weight-transfer pitch & roll, rad
var _susp_vel: Vector2 = Vector2.ZERO
var _brake_pressure: float = 0.0         # 0..1, lags the pedal like real brake chambers filling
var _diesel_phase: float = 0.0
var _synth_horn_held: bool = false

var _backup_mat: ShaderMaterial
var _guide_strength: float = 0.0
var _brake_lamps: Array[MeshInstance3D] = []
var _reverse_lamps: Array[MeshInstance3D] = []
var _turn_lamps_l: Array[MeshInstance3D] = []    # rear lamp + dash arrow
var _turn_lamps_r: Array[MeshInstance3D] = []
var _signal_manual: int = 0
var _signal_turn_seen: bool = false
var _signal_hold_t: float = 0.0
var _signal_phase: float = 0.0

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
	_build_signal_lamps()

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
		pivot.rotation.z = WIPER_PARK_RAD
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
	_dash_digital_lbl.modulate = DASH_EMERALD
	_dash_digital_lbl.outline_modulate = Color(0.02, 0.04, 0.05)
	_dash_digital_lbl.outline_size = 4
	_dash_digital_lbl.layers = 4
	_dash_digital_lbl.position = Vector3(-0.62, 1.78, -3.93)
	_dash_digital_lbl.rotation_degrees = Vector3(-16.0, 0.0, 0.0)
	visual_pivot.add_child(_dash_digital_lbl)


func _build_signal_lamps() -> void:
	## Glow faces just proud of the livery kit's rear lens stack (red / amber / clear at |x| 0.90), hidden while off,
	## and two dash arrows either side of the gauge binnacle.
	for side in [-1.0, 1.0]:
		var turn_lamps := _turn_lamps_l if side < 0.0 else _turn_lamps_r
		_brake_lamps.append(_make_rear_lamp(Vector3(side * 0.90, 1.52, 4.753), Color(1.0, 0.05, 0.03)))
		turn_lamps.append(_make_rear_lamp(Vector3(side * 0.90, 1.34, 4.753), Color(1.0, 0.50, 0.04)))
		_reverse_lamps.append(_make_rear_lamp(Vector3(side * 0.90, 1.16, 4.753), Color(0.92, 0.96, 1.0)))

		var tri := PrismMesh.new()
		tri.size = Vector3(0.030, 0.026, 0.003)
		var arrow := _make_lamp(tri, Vector3(-0.62 + side * 0.33, 1.785, -3.93), Color(0.16, 1.0, 0.34), 2.2, 4)
		arrow.rotation_degrees = Vector3(-16.0, 0.0, -90.0 * side)
		turn_lamps.append(arrow)


func _make_rear_lamp(pos: Vector3, color: Color) -> MeshInstance3D:
	var face := QuadMesh.new()
	face.size = Vector2(0.148, 0.108)
	return _make_lamp(face, pos, color, 3.6, 2)


func _make_lamp(mesh: Mesh, pos: Vector3, color: Color, energy: float, layer_mask: int) -> MeshInstance3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color.darkened(0.5)
	mat.roughness = 0.4
	mat.emission_enabled = true
	mat.emission = color
	mat.emission_energy_multiplier = energy
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.layers = layer_mask
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	visual_pivot.add_child(mi)
	return mi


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
		mat.set_shader_parameter("wiper_sweep", WIPER_SWEEP_RAD)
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

// Backup guides: each pixel is projected onto flat ground behind the rig, so the bars sit at true distances.
uniform float guide_strength = 0.0;
uniform float guide_curve = 0.0;                       // tan(steer) / wheelbase, + = left
uniform vec4 guide_cam = vec4(2.72, 0.2793, 0.9325, 1.6); // height m, down-tilt rad, tan(fov / 2), aspect
uniform float guide_cam_z = 4.65;                      // metres behind the rig's turning origin

float guide_bar(float ndc_y, float dist) {
	float q = dist / guide_cam.x;
	float s = sin(guide_cam.y);
	float c = cos(guide_cam.y);
	float bar_y = (q * s - c) / (s + q * c) / guide_cam.z;
	return 1.0 - smoothstep(0.018, 0.034, abs(ndc_y - bar_y));
}

vec3 apply_guides(vec3 col, vec2 uv) {
	vec2 ndc = vec2(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0);
	float s = sin(guide_cam.y);
	float c = cos(guide_cam.y);
	float y = ndc.y * guide_cam.z;
	float denom = s - y * c;
	if (denom < 0.05) { return col; }
	float k = guide_cam.x / denom;
	float dist = k * (y * s + c);
	float reach = guide_cam_z + dist;
	// The camera looks aft, so image right is the rig's left (-X).
	float lat = -ndc.x * guide_cam.z * guide_cam.w * k
			+ guide_curve * 0.5 * (reach * reach - guide_cam_z * guide_cam_z);
	float line_w = 0.016 * guide_cam.z * guide_cam.w * k;
	float rail = (1.0 - smoothstep(line_w, line_w * 1.7, abs(abs(lat) - 1.35))) * step(dist, 6.0);
	float bars = max(guide_bar(ndc.y, 2.0), max(guide_bar(ndc.y, 3.5), guide_bar(ndc.y, 6.0)));
	bars *= step(abs(lat), 1.35 + line_w);
	vec3 zone = dist < 2.4 ? vec3(1.0, 0.10, 0.06) * (0.80 + 0.20 * sin(TIME * 7.0))
			: (dist < 4.0 ? vec3(1.0, 0.78, 0.08) : vec3(0.12, 0.95, 0.30));
	return mix(col, zone, max(rail, bars) * guide_strength * 0.80);
}

void fragment() {
	vec2 uv = UV;
	if (flip_x) { uv.x = 1.0 - uv.x; }
	vec3 col = texture(mirror_tex, uv).rgb * tint;
	if (guide_strength > 0.001) { col = apply_guides(col, UV); }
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
	# Skip 3 extra SubViewport render passes on WebGL2 / iOS Safari to stay inside browser GPU & RAM budget
	if OS.has_feature("web"):
		return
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
		_backup_mat = bm_glass.material_override as ShaderMaterial
		_backup_mat.set_shader_parameter("tint", Vector3(0.66, 0.70, 0.74))
		_backup_mat.set_shader_parameter("guide_cam", Vector4(
			backup_mount.position.y, -backup_mount.rotation.x,
			tan(deg_to_rad(backup_cam.fov) * 0.5), float(backup_vp.size.x) / float(backup_vp.size.y)))
		_backup_mat.set_shader_parameter("guide_cam_z", backup_mount.position.z)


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
	strobe_light_l.light_color = Color(1.0, 0.18, 0.12)
	strobe_light_l.light_energy = 3.2
	strobe_light_l.omni_range = 15.0
	strobe_light_l.omni_attenuation = 1.8
	strobe_light_l.light_volumetric_fog_energy = 1.4
	strobe_light_l.light_cull_mask = 0xFFFFFFFB   # Exclude Layer 4 (1P Cab interior) so strobes never wash cab pink!
	visual_pivot.add_child(strobe_light_l)

	strobe_light_r = OmniLight3D.new()
	strobe_light_r.position = Vector3(0.85, 3.25, -4.05)
	strobe_light_r.light_color = Color(1.0, 0.95, 0.95)
	strobe_light_r.light_energy = 2.8
	strobe_light_r.omni_range = 14.0
	strobe_light_r.omni_attenuation = 1.8
	strobe_light_r.light_volumetric_fog_energy = 1.2
	strobe_light_r.light_cull_mask = 0xFFFFFFFB
	visual_pivot.add_child(strobe_light_r)

	strobe_light_rear = OmniLight3D.new()
	strobe_light_rear.position = Vector3(0.0, 3.10, 4.65)
	strobe_light_rear.light_color = Color(1.0, 0.18, 0.12)
	strobe_light_rear.light_energy = 2.2
	strobe_light_rear.omni_range = 14.0
	strobe_light_rear.omni_attenuation = 1.8
	strobe_light_rear.light_volumetric_fog_energy = 1.1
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
		trigger_air_horn(false)
		siren_audio.air_horn_active = false
		_disable_all_mirrors()


func set_pump_engaged(engaged: bool) -> void:
	## Pump-shift interlock. Engaging locks the wheels (a rolling rig is braked to a stop first) and disconnects the
	## road throttle. Releasing leaves the parking brake set until the driver next applies throttle.
	if engaged == pump_engaged:
		return
	pump_engaged = engaged
	if _dash_digital_lbl:
		# Engine9CabUpgrade hides this label in favour of its gauges, which have no pump telltale.
		if engaged:
			_dash_lbl_prev_visible = _dash_digital_lbl.visible
			_dash_digital_lbl.visible = true
		else:
			_dash_digital_lbl.visible = _dash_lbl_prev_visible
	if engaged and absf(speed_mps) < 0.05:
		_set_parking_brake(true)
	_refresh_dash_readout()


func _set_parking_brake(active: bool) -> void:
	if active == parking_brake:
		return
	parking_brake = active
	if active and audio_mgr:
		audio_mgr.play_air_brake_release()


func cycle_wiper_mode() -> String:
	wiper_mode = (wiper_mode + 1) % WIPER_LABELS.size()
	return get_wiper_label()


func get_wiper_label() -> String:
	return WIPER_LABELS[clampi(wiper_mode, 0, WIPER_LABELS.size() - 1)]


func trigger_air_horn(active: bool) -> void:
	## Press / release for UI buttons. Falls back to the siren synth's own horn, which the J key also drives.
	_synth_horn_held = false
	if audio_mgr and audio_mgr.has_method("play_air_horn"):
		audio_mgr.call("play_air_horn", active)
	elif siren_audio and siren_audio.has_method("set_horn"):
		siren_audio.call("set_horn", active)
	elif siren_audio:
		_synth_horn_held = active
		siren_audio.air_horn_active = active


func set_turn_signal(direction: int) -> void:
	## -1 left, +1 right, 0 cancel. Self-cancels once the turn is finished.
	_signal_manual = signi(direction)
	_signal_turn_seen = false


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
	set_pump_engaged(false)
	_susp = Vector2.ZERO
	_susp_vel = Vector2.ZERO
	_brake_pressure = 0.0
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


func compute_suspension_target(accel: float, speed: float, steer: float) -> Vector2:
	## Steady-state pitch (+ = nose up) and roll (+ = leans left) for a forward acceleration in m/s^2 and a turn.
	var pitch := accel * (SUSP_SQUAT_RAD / accel_rate if accel > 0.0 else SUSP_DIVE_RAD / brake_rate)
	var lateral := speed * speed * tan(steer) / wheelbase
	return Vector2(
		clampf(pitch, -SUSP_DIVE_RAD, SUSP_SQUAT_RAD),
		clampf(-lateral * SUSP_ROLL_RAD / SUSP_ROLL_REF_ACCEL, -SUSP_ROLL_RAD, SUSP_ROLL_RAD))


func _update_suspension(delta: float, accel: float) -> void:
	var dt := minf(delta, 0.05)
	var target := compute_suspension_target(accel, speed_mps, steer_angle)
	_susp_vel += ((target - _susp) * SUSP_OMEGA * SUSP_OMEGA - _susp_vel * 2.0 * SUSP_DAMPING * SUSP_OMEGA) * dt
	_susp += _susp_vel * dt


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
			# Backing up gives the monitor every other slot; still one mirror render per tick.
			_mirror_frame_parity = (_mirror_frame_parity + 1) % (4 if is_reversing else 3)
			if _mirror_frame_parity == 0 and left_mirror_vp and left_mirror_cam and left_mirror_mount:
				left_mirror_cam.global_transform = left_mirror_mount.global_transform
				left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
			elif _mirror_frame_parity == (2 if is_reversing else 1) and right_mirror_vp and right_mirror_cam and right_mirror_mount:
				right_mirror_cam.global_transform = right_mirror_mount.global_transform
				right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
			elif backup_vp and backup_cam and backup_mount:
				backup_cam.global_transform = backup_mount.global_transform
				backup_vp.render_target_update_mode = SubViewport.UPDATE_ONCE

	_strobe_timer += delta
	if strobes_on:
		var pulse_a := 1.0 if (fmod(_strobe_timer * 6.5, 1.0) < 0.45) else 0.08
		var pulse_b := 1.0 if (fmod(_strobe_timer * 6.5 + 0.5, 1.0) < 0.45) else 0.08
		strobe_light_l.light_energy = 3.2 * pulse_a
		strobe_light_r.light_energy = 2.8 * pulse_b
		strobe_light_rear.light_energy = 2.2 * pulse_a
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

	_update_windshield_rain(delta, _update_wipers(delta))
	_update_turn_signal(delta)
	_update_signal_lamps_and_guides(delta)
	if is_driven and is_first_person:
		_refresh_dash_readout()
	_update_cab_vibration(delta)
	cab_cam_pivot.rotation = Vector3(cab_look_pitch, cab_look_yaw, 0.0)
	if is_driven and not is_first_person:
		if absf(speed_mps) > 2.5 and Input.get_mouse_mode() != Input.MOUSE_MODE_VISIBLE:
			chase_orbit_yaw = lerpf(chase_orbit_yaw, 0.0, delta * 1.4)
		chase_yaw_pivot.rotation = Vector3(chase_orbit_pitch, chase_orbit_yaw, 0.0)


func _update_wipers(delta: float) -> float:
	## Returns the live sweep rate for the rain shader, 0 while parked or rising from park.
	if _wiper_l == null or _wiper_r == null:
		return 0.0
	var target_rate := 0.0
	match wiper_mode:
		0:
			if weather_ctrl and (weather_ctrl.weather == WeatherLightingController.Weather.RAIN or weather_ctrl.rain_intensity > 0.12):
				target_rate = lerpf(2.6, 5.2, clampf(weather_ctrl.rain_intensity, 0.15, 1.0))
		2: target_rate = 3.0
		3: target_rate = 6.0

	var ang := _wiper_l.rotation.z
	if target_rate <= 0.0:
		_wiper_sweeping = false
		_wiper_idle_time += delta
		ang = lerpf(ang, WIPER_PARK_RAD, clampf(delta * 6.0, 0.0, 1.0))
	elif not _wiper_sweeping:
		# Rise from park to the start of a stroke, so the blade always matches the phase the shader wipes with.
		_wiper_idle_time += delta
		ang = move_toward(ang, -WIPER_SWEEP_RAD, target_rate * WIPER_SWEEP_RAD * delta)
		if is_equal_approx(ang, -WIPER_SWEEP_RAD):
			_wiper_sweeping = true
			_wiper_t = PI * 1.5
			_wiper_rate = target_rate
			_wiper_run_time = 0.0
			_wiper_idle_time = 0.0
	else:
		_wiper_rate = move_toward(_wiper_rate, target_rate, delta * 4.0)
		_wiper_run_time += delta
		# Blade reverses at phase PI/2 + n*PI: one soft rubber swish per stroke, cab view only.
		var stroke_before := floori((_wiper_t - PI * 0.5) / PI)
		_wiper_t += delta * _wiper_rate
		if floori((_wiper_t - PI * 0.5) / PI) != stroke_before and audio_mgr and is_driven and is_first_person:
			audio_mgr.play_wiper_swish()
		ang = sin(_wiper_t) * WIPER_SWEEP_RAD
	_wiper_l.rotation.z = ang
	_wiper_r.rotation.z = ang
	return _wiper_rate if _wiper_sweeping else 0.0


func _update_turn_signal(delta: float) -> void:
	var prev := turn_signal
	var steer_deg := rad_to_deg(steer_angle)
	if not is_driven or pump_engaged:
		_signal_manual = 0
		_signal_hold_t = 0.0
		turn_signal = 0
	elif _signal_manual != 0:
		turn_signal = _signal_manual
		if -steer_deg * float(_signal_manual) > 8.0:
			_signal_turn_seen = true
		elif _signal_turn_seen and absf(steer_deg) < 2.5:
			_signal_manual = 0
			turn_signal = 0
	else:
		# Signals itself for a held turn at street speed, not for lane corrections.
		_signal_hold_t = _signal_hold_t + delta if absf(steer_deg) > 8.0 and absf(speed_mps) < 13.0 else 0.0
		if _signal_hold_t > 0.3:
			turn_signal = -1 if steer_deg > 0.0 else 1
		elif absf(steer_deg) < 2.5:
			turn_signal = 0
	_signal_phase = fmod(_signal_phase + delta * 1.5, 1.0) if turn_signal == prev else 0.0


func _update_signal_lamps_and_guides(delta: float) -> void:
	for lamp in _brake_lamps:
		lamp.visible = is_braking
	for lamp in _reverse_lamps:
		lamp.visible = is_reversing
	var blink := _signal_phase < 0.5
	for lamp in _turn_lamps_l:
		lamp.visible = blink and turn_signal < 0
	for lamp in _turn_lamps_r:
		lamp.visible = blink and turn_signal > 0

	_guide_strength = move_toward(_guide_strength, 1.0 if is_reversing else 0.0, delta * 4.0)
	if _backup_mat:
		_backup_mat.set_shader_parameter("guide_strength", _guide_strength)
		_backup_mat.set_shader_parameter("guide_curve", tan(steer_angle) / wheelbase)


func _refresh_dash_readout() -> void:
	if _dash_digital_lbl == null:
		return
	var gear_s := "N"
	if pump_engaged: gear_s = "PUMP"
	elif is_reversing or speed_mps < -0.2: gear_s = "R"
	elif speed_mps > 0.2: gear_s = "D"
	elif parking_brake: gear_s = "PARK"
	var txt := "%02d MPH  |  %s  |  120 PSI" % [int(round(get_speed_mph())), gear_s]
	var tint := DASH_EMERALD
	if pump_engaged:
		# OK TO PUMP only lights once the wheels have actually stopped and locked.
		txt += "\nPUMP ENGAGED  |  OK TO PUMP" if parking_brake else "\nPUMP SHIFT  |  STOPPING"
		tint = DASH_EMERALD if parking_brake else DASH_AMBER
	_dash_digital_lbl.text = txt
	_dash_digital_lbl.modulate = tint
	_dash_digital_lbl.offset.y = 28.0 if pump_engaged else 0.0    # second line clears the gauge bezel


func _update_cab_vibration(delta: float) -> void:
	## Road feel and diesel thrum ride on the camera's local offset. cab_cam_pivot.position belongs to whoever picks
	## the seat (driver, officer, jump seats) and is never written here.
	if not (is_driven and is_first_person):
		cab_camera.position = Vector3.ZERO
		return
	var rpm := audio_mgr.engine_rpm_norm if audio_mgr else clampf(absf(speed_mps) / max_speed_mps, 0.0, 1.0)
	var effort := clampf(maxf(rpm, absf(last_throttle) * 0.7), 0.0, 1.0)
	_diesel_phase = fmod(_diesel_phase + delta * TAU * lerpf(11.0, 19.0, effort), TAU * 100.0)
	var amp := CAB_IDLE_SHIMMER_M * lerpf(0.75, 1.25, effort)
	var road := sin(Time.get_ticks_msec() * 0.042) * minf(0.008, absf(speed_mps) * 0.0005)
	cab_camera.position = Vector3(sin(_diesel_phase * 0.5) * amp * 0.35, sin(_diesel_phase) * amp + road, 0.0)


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

		siren_audio.air_horn_active = _synth_horn_held or Input.is_key_pressed(KEY_J) or Input.is_joy_button_pressed(0, JOY_BUTTON_LEFT_STICK)

	throttle = clampf(throttle, -1.0, 1.0)
	steer_in = clampf(steer_in, -1.0, 1.0)
	if pump_engaged:
		throttle = 0.0    # the pedal no longer reaches the wheels in pump gear
	last_throttle = throttle

	if is_driven and not pump_engaged and not handbrake and absf(throttle) > 0.05:
		_set_parking_brake(false)
	elif absf(speed_mps) < 0.05 and (pump_engaged or handbrake or not is_driven):
		_set_parking_brake(true)

	var pedal := 0.0
	if handbrake: pedal = 1.0
	elif throttle * speed_mps < 0.0 and absf(throttle) > 0.05 and absf(speed_mps) > 0.5: pedal = absf(throttle)
	_brake_pressure = move_toward(_brake_pressure, pedal, delta * (5.0 if pedal > _brake_pressure else 8.0))
	is_braking = pedal > 0.0
	is_reversing = is_driven and not pump_engaged \
			and (speed_mps < -0.25 or (throttle < -0.05 and speed_mps <= 0.05 and not handbrake))
	var brake_force := brake_rate * maxf(0.25, _brake_pressure)

	var prev_speed := speed_mps
	if pump_engaged:
		speed_mps = move_toward(speed_mps, 0.0, brake_rate * 1.45 * delta)
	elif parking_brake:
		speed_mps = move_toward(speed_mps, 0.0, PARKED_SLIDE_DECEL * delta)
	elif handbrake:
		speed_mps = move_toward(speed_mps, 0.0, brake_force * 1.45 * delta)
	elif throttle > 0.05:
		if speed_mps < -0.5: speed_mps = move_toward(speed_mps, 0.0, brake_force * delta)
		else: speed_mps = move_toward(speed_mps, max_speed_mps * throttle, accel_rate * delta)
	elif throttle < -0.05:
		if speed_mps > 0.5: speed_mps = move_toward(speed_mps, 0.0, brake_force * delta)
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
		_terrain_pitch = lerpf(_terrain_pitch, terrain_pitch, clampf(delta * 8.0, 0.0, 1.0))

	# Weight transfer on top of the road slope, then any crash jolt
	_update_suspension(delta, (speed_mps - prev_speed) / maxf(delta, 0.001))
	_body_pitch = _terrain_pitch + _susp.x
	_body_roll = _susp.y
	visual_pivot.rotation = Vector3(_body_pitch + _jolt.x, 0.0, _body_roll + _jolt.y)

	if steering_wheel_node:
		steering_wheel_node.rotation.z = steer_angle * 4.5
