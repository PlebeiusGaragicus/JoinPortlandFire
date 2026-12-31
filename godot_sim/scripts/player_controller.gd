class_name PlayerController
extends CharacterBody3D
## V4 ZERO-CLIPPING WALKABLE FIREFIGHTER (19,398-tri Real Firefighter in 3rd-Person!) + GOD MODE FLY!
##   - Collides ONLY with Layer 1 (Smooth Continuous Terrain + Clean Station 9 Floors & Stair Ramp)
##     and Layer 2 (Clean Solid Station 9 Walls) -> NEVER gets trapped in terrain seams or wedged in vehicles!
##   - Cameras see Layer 1 (World) + Layer 2 (Real Pierce Fire Engine Exterior)!

var world_data: WorldData

var is_active: bool = true
var is_first_person: bool = true
var is_god_mode: bool = false
var flashlight_on: bool = false

var walk_speed: float = 4.6
var sprint_speed: float = 8.4
var jump_velocity: float = 5.6
var god_fly_speed: float = 38.0
var gravity_acc: float = 16.5

var look_yaw: float = 0.0
var look_pitch: float = -0.05
var _bob_t: float = 0.0
var _pole_sliding: bool = false

var body_mesh: Node3D
var head_pivot: Node3D
var cam_1p: Camera3D
var spring_3p: SpringArm3D
var cam_3p: Camera3D
var flashlight: SpotLight3D
var collider: CollisionShape3D


func _ready() -> void:
	name = "Player_Firefighter"
	# Layer 8 (Player); Mask Layer 1 (Floors/Terrain) | Layer 2 (Solid Walls) — NEVER wedges inside Layer 3 vehicles!
	collision_layer = 8
	collision_mask = 1 | 2
	floor_max_angle = deg_to_rad(56.0)
	floor_snap_length = 0.35

	collider = CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.28
	cap.height = 1.72
	collider.shape = cap
	collider.position = Vector3(0.0, 0.86, 0.0)
	add_child(collider)

	# REAL 19,398-TRI PHOTOREALISTIC AMERICAN FIREFIGHTER (3rd-Person Character Model!)
	body_mesh = Node3D.new()
	body_mesh.name = "FirefighterVisual"
	add_child(body_mesh)
	var ff_scene := load("res://assets_v4/firefighter_male.glb") as PackedScene
	if ff_scene:
		body_mesh.add_child(ff_scene.instantiate())

	head_pivot = Node3D.new()
	head_pivot.position = Vector3(0.0, 1.64, 0.0)
	add_child(head_pivot)

	cam_1p = Camera3D.new()
	cam_1p.name = "Player_Cam_1P"
	cam_1p.cull_mask = 1 | 2 | 8   # Sees World + Real Pierce Exterior + Outer FMA Skyline!
	cam_1p.fov = 72.0
	cam_1p.near = 0.08
	cam_1p.far = 6500.0
	head_pivot.add_child(cam_1p)

	flashlight = SpotLight3D.new()
	flashlight.light_color = Color(1.0, 0.96, 0.88)
	flashlight.light_energy = 0.0
	flashlight.spot_range = 42.0
	flashlight.spot_angle = 30.0
	flashlight.light_volumetric_fog_energy = 2.2
	cam_1p.add_child(flashlight)

	spring_3p = SpringArm3D.new()
	spring_3p.position = Vector3(0.36, 0.22, 0.0)
	spring_3p.spring_length = 3.5
	spring_3p.collision_mask = 2   # Only pulls in for solid walls!
	spring_3p.margin = 0.25
	head_pivot.add_child(spring_3p)

	cam_3p = Camera3D.new()
	cam_3p.name = "Player_Cam_3P"
	cam_3p.cull_mask = 1 | 2 | 8
	cam_3p.fov = 66.0
	cam_3p.near = 0.10
	cam_3p.far = 6500.0
	spring_3p.add_child(cam_3p)

	update_camera_and_mesh()


func set_active(active: bool) -> void:
	is_active = active
	visible = active
	collider.disabled = (not active) or is_god_mode
	if active:
		update_camera_and_mesh()
	else:
		cam_1p.current = false
		cam_3p.current = false


func toggle_perspective() -> void:
	is_first_person = not is_first_person
	update_camera_and_mesh()


func toggle_god_mode() -> void:
	is_god_mode = not is_god_mode
	collider.disabled = (not is_active) or is_god_mode
	velocity = Vector3.ZERO
	if not is_god_mode and world_data:
		var min_y := world_data.sample_height(global_position.x, global_position.z) + 0.15
		if global_position.y < min_y:
			global_position.y = min_y


func toggle_flashlight() -> void:
	flashlight_on = not flashlight_on
	flashlight.light_energy = 7.5 if flashlight_on else 0.0


func adjust_fly_speed(factor: float) -> void:
	god_fly_speed = clampf(god_fly_speed * factor, 6.0, 260.0)


func update_camera_and_mesh() -> void:
	if not is_active:
		return
	cam_1p.current = is_first_person
	cam_3p.current = not is_first_person
	body_mesh.visible = not is_first_person


func get_active_camera() -> Camera3D:
	return cam_1p if is_first_person else cam_3p


func handle_mouse_look(rel: Vector2) -> void:
	if not is_active:
		return
	look_yaw -= rel.x * 0.0025
	look_pitch = clampf(look_pitch - rel.y * 0.0024, -deg_to_rad(86.0), deg_to_rad(86.0))


func near_brass_fire_pole() -> bool:
	if world_data == null:
		return false
	var dx := global_position.x - 1.5
	var dz := global_position.z - (-2.03)
	return (dx * dx + dz * dz) < 3.6 and global_position.y > world_data.st9_z0 + 3.0


func start_pole_slide() -> void:
	_pole_sliding = true
	global_position.x = 1.5
	global_position.z = -2.03


func _process(delta: float) -> void:
	if not is_active:
		return
	var rx := Input.get_joy_axis(0, JOY_AXIS_RIGHT_X)
	var ry := Input.get_joy_axis(0, JOY_AXIS_RIGHT_Y)
	if absf(rx) > 0.14 or absf(ry) > 0.14:
		handle_mouse_look(Vector2(rx * 24.0, ry * 20.0) * delta * 60.0)
	rotation.y = look_yaw
	head_pivot.rotation.x = look_pitch


func _physics_process(delta: float) -> void:
	if not is_active:
		return
	if _pole_sliding and world_data:
		global_position.y = move_toward(global_position.y, world_data.st9_z0 + 0.25, 7.5 * delta)
		if global_position.y <= world_data.st9_z0 + 0.30:
			_pole_sliding = false
		return

	var ix := 0.0
	var iz := 0.0
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP): iz -= 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN): iz += 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT): ix -= 1.0
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT): ix += 1.0
	var lx := Input.get_joy_axis(0, JOY_AXIS_LEFT_X)
	var ly := Input.get_joy_axis(0, JOY_AXIS_LEFT_Y)
	if absf(lx) > 0.12: ix += lx
	if absf(ly) > 0.12: iz += ly

	var sprint := Input.is_key_pressed(KEY_SHIFT) or Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT) > 0.35

	if is_god_mode:
		var cam_basis := head_pivot.global_transform.basis
		var move_dir := (cam_basis.x * ix + cam_basis.z * iz)
		var vert := 0.0
		if Input.is_key_pressed(KEY_SPACE) or Input.is_key_pressed(KEY_E) or Input.is_joy_button_pressed(0, JOY_BUTTON_A): vert += 1.0
		if Input.is_key_pressed(KEY_CTRL) or Input.is_key_pressed(KEY_Q) or Input.is_key_pressed(KEY_C) or Input.is_joy_button_pressed(0, JOY_BUTTON_B): vert -= 1.0
		move_dir += Vector3.UP * vert
		if move_dir.length() > 1.0: move_dir = move_dir.normalized()
		var spd := god_fly_speed * (2.6 if sprint else 1.0)
		global_position += move_dir * spd * delta
		if world_data:
			var floor_lim := world_data.sample_height(global_position.x, global_position.z) + 0.12
			if global_position.y < floor_lim: global_position.y = floor_lim
		velocity = move_dir * spd
		return

	var dir := (global_transform.basis.x * ix + global_transform.basis.z * iz)
	dir.y = 0.0
	if dir.length() > 1.0: dir = dir.normalized()
	var spd_w := sprint_speed if sprint else walk_speed
	velocity.x = lerpf(velocity.x, dir.x * spd_w, clampf(delta * 12.0, 0.0, 1.0))
	velocity.z = lerpf(velocity.z, dir.z * spd_w, clampf(delta * 12.0, 0.0, 1.0))

	if not is_on_floor():
		velocity.y -= gravity_acc * delta
	else:
		velocity.y = -0.2
		if Input.is_key_pressed(KEY_SPACE) or Input.is_joy_button_pressed(0, JOY_BUTTON_A):
			velocity.y = jump_velocity

	move_and_slide()

	# Guaranteed zero-clipping DEM safety floor (exact Y=0.000 boots on asphalt/sidewalks!)
	if world_data:
		var dem_y := world_data.sample_height(global_position.x, global_position.z)
		if global_position.y < dem_y + 0.02:
			global_position.y = dem_y + 0.04
			velocity.y = maxf(0.0, velocity.y)

	var hspd := Vector2(velocity.x, velocity.z).length()
	if is_first_person and is_on_floor() and hspd > 0.5:
		_bob_t += delta * hspd * 2.1
		head_pivot.position.y = 1.64 + sin(_bob_t) * 0.03
	else:
		head_pivot.position.y = lerpf(head_pivot.position.y, 1.64, delta * 10.0)

	if not is_first_person and hspd > 0.3:
		var local_move := global_transform.basis.inverse() * Vector3(velocity.x, 0.0, velocity.z)
		body_mesh.rotation.y = lerp_angle(body_mesh.rotation.y, atan2(-local_move.x, -local_move.z), delta * 10.0)
