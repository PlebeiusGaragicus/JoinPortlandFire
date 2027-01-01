class_name Station9LivingInterior
extends Node3D
## V10-I PORTLAND FIRE STATION 9 — AAA LIVING INTERIOR & OFF-DUTY CREW PROPS
## Populates Station 9's real Floor 1 & Floor 2 living wing rooms with bespoke Blender 5.3
## PBR furniture GLBs, procedural accent fixtures (rolling chairs, coffee table, kitchen island
## w/ coffee pot, nightstands, floor & bedside reading lamps), Layer-5 solid colliders,
## 75 m distance culling (ZERO GPU cost outside Station 9), and 2 warm shadowless ceiling lights.
##
## Usage in main.gd (after world_data is loaded):
##   var st9_interior := Station9LivingInterior.new()
##   add_child(st9_interior)
##   st9_interior.setup(world_data)
##   nodes_st9_f2.append(st9_interior.floor2_root)  # optional: hide F2 props with Floor 2 toggle

const DIR := "res://assets_v4/"
const VIS_END := 75.0
const VIS_MARGIN := 7.5
const LAYER_WORLD := 1
const COLLISION_PROPS := 16  # Physics Layer 5 (bit 16), shared with lockers & bay gear

# Exact Station 9 slab elevations relative to world_data.st9_z0 (~48.60 m)
const FLOOR1_Y := 0.16
const FLOOR2_Y := 4.19

var floor1_root: Node3D
var floor2_root: Node3D
var interior_lights: Array[OmniLight3D] = []
var placed_count: int = 0
var collider_count: int = 0

var _z0: float = 48.60
var _is_setup: bool = false
var _body_f1: StaticBody3D
var _body_f2: StaticBody3D
var _scene_cache: Dictionary = {}

# Shared procedural accent PBR materials
var _mat_oak: StandardMaterial3D
var _mat_oak_dark: StandardMaterial3D
var _mat_steel: StandardMaterial3D
var _mat_stainless: StandardMaterial3D
var _mat_brass: StandardMaterial3D
var _mat_leather: StandardMaterial3D
var _mat_red: StandardMaterial3D
var _mat_ceramic: StandardMaterial3D
var _mat_coffee: StandardMaterial3D
var _mat_lamp_shade: StandardMaterial3D


func setup(wd: WorldData) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "Station9_LivingInterior"
	if wd:
		_z0 = wd.st9_z0

	_make_materials()

	floor1_root = Node3D.new()
	floor1_root.name = "Station9_Living_Floor1"
	add_child(floor1_root)

	floor2_root = Node3D.new()
	floor2_root.name = "Station9_Living_Floor2"
	add_child(floor2_root)

	_body_f1 = StaticBody3D.new()
	_body_f1.name = "Station9_LivingF1_Solid_Layer5"
	_body_f1.collision_layer = COLLISION_PROPS
	_body_f1.collision_mask = 0
	floor1_root.add_child(_body_f1)

	_body_f2 = StaticBody3D.new()
	_body_f2.name = "Station9_LivingF2_Solid_Layer5"
	_body_f2.collision_layer = COLLISION_PROPS
	_body_f2.collision_mask = 0
	floor2_root.add_child(_body_f2)

	# --- FLOOR 1 LIVING WING (y = z0 + 0.16) ---
	_populate_floor1_watch_office()
	_populate_floor1_gym()
	_populate_floor1_lounge_and_dining()

	# --- FLOOR 2 CREW QUARTERS (y = z0 + 4.19; east stairwell X > +0.5 & brass pole (1.5,-2.03) 100% clear) ---
	_populate_floor2_west_dayroom()
	_populate_floor2_center_kitchen_dining()
	_populate_floor2_east_dormitory()

	# --- 2 WARM SHADOWLESS INTERIOR CEILING LIGHTS (distance-faded cleanly at 75 m) ---
	_add_warm_ceiling_lights()
	_add_interior_reflection_probe_and_ceiling_seal()

	print("[Station9 Living Interior] Placed %d hero GLBs | %d Layer-5 colliders | %d warm ceiling lights (culled @ %.0fm)" % [
		placed_count, collider_count, interior_lights.size(), VIS_END
	])


# =============================================================================
# FLOOR 1 LIVING WING (y = z0 + 0.16)
# =============================================================================

func _populate_floor1_watch_office() -> void:
	## West Watch Office (X in [-24.0..-18.5], Z in [+0.5..+3.7]):
	## Dispatch console w/ dual glowing CAD monitors, backlit FMA 09 wall map, red hotline phone,
	## 6-bay Motorola APX charger bank & twin rolling dispatch chairs!
	var desk_pos := Vector3(-20.50, FLOOR1_Y, 2.68)
	_place(floor1_root, "st9_int_watch_desk.glb", desk_pos, 180.0)
	# Solid Layer-5 desk console + rear map stand colliders
	_add_solid(_body_f1, Vector3(-20.50, FLOOR1_Y + 0.56, 2.42), Vector3(2.26, 1.12, 0.90))
	_add_solid(_body_f1, Vector3(-20.50, FLOOR1_Y + 1.26, 3.52), Vector3(2.30, 2.52, 0.14))

	# Twin rolling firehouse watch chairs tucked cleanly on the operator (north) side of console
	_build_rolling_chair(floor1_root, Vector3(-20.97, FLOOR1_Y, 1.56), 16.0)
	_build_rolling_chair(floor1_root, Vector3(-19.97, FLOOR1_Y, 1.56), -18.0)


func _populate_floor1_gym() -> void:
	## Firehouse Fitness Gym (X in [-3.1..+2.8], Z in [+1.5..+7.4], black rubber floor mat):
	## Heavy steel power squat rack + loaded Olympic barbell w/ bumper plates + 2-tier dumbbell rack!
	## Keeps existing gym_bench_press at (0.4, 5.8), treadmills, stairs & partition wall 100% clear.
	var rack_pos := Vector3(-1.72, FLOOR1_Y, 3.45)
	_place(floor1_root, "st9_int_gym_rack.glb", rack_pos, 90.0)
	# Solid Layer-5 squat rack upright frame & dumbbell rack colliders (rotated +90 deg)
	_add_solid(_body_f1, Vector3(-1.76, FLOOR1_Y + 1.13, 3.69), Vector3(1.30, 2.26, 1.32))
	_add_solid(_body_f1, Vector3(-1.72, FLOOR1_Y + 0.44, 2.61), Vector3(1.30, 0.88, 0.50))


func _populate_floor1_lounge_and_dining() -> void:
	## Enriches Floor 1 open kitchen-hall & east dayroom lounge cleanly without touching Bay 1 doorway!
	# Heavy oak 8-seat crew dining table in open center kitchen-hall (X in [-14.25..-11.75], Z in [+1.92..+3.18])
	_place(floor1_root, "st9_int_dining_table.glb", Vector3(-13.00, FLOOR1_Y, 2.55), 0.0)
	_add_solid(_body_f1, Vector3(-13.00, FLOOR1_Y + 0.40, 2.55), Vector3(2.50, 0.80, 1.24))

	# Pair of plush leather recliners in open East Dayroom wing facing Floor 1 Dayroom lounge/TV
	_place(floor1_root, "st9_int_recliner_chair.glb", Vector3(-4.40, FLOOR1_Y, 4.25), -114.0)
	_add_solid(_body_f1, Vector3(-4.40, FLOOR1_Y + 0.52, 4.25), Vector3(0.96, 1.04, 0.96))
	_place(floor1_root, "st9_int_recliner_chair.glb", Vector3(-4.40, FLOOR1_Y, 5.60), -102.0)
	_add_solid(_body_f1, Vector3(-4.40, FLOOR1_Y + 0.52, 5.60), Vector3(0.96, 1.04, 0.96))


# =============================================================================
# FLOOR 2 CREW QUARTERS (y = z0 + 4.19)
# =============================================================================

func _populate_floor2_west_dayroom() -> void:
	## West Dayroom (X in [-24.8..-19.3], Z in [+2.5..+5.3]):
	## Glowing 65" firehouse TV mounted flush on solid East partition wall (X = -19.30, facing -X),
	## 4 plush dark brown leather recliners facing TV, oak & steel coffee table, warm floor lamp!
	_place(floor2_root, "st9_int_dayroom_tv.glb", Vector3(-19.30, FLOOR2_Y + 1.32, 3.85), -90.0)

	# 4 plush leather recliners arranged in 2 stadium rows facing the 65" wall TV
	var recliners := [
		[Vector3(-22.15, FLOOR2_Y, 3.10),  76.0],
		[Vector3(-22.15, FLOOR2_Y, 4.42), 104.0],
		[Vector3(-23.75, FLOOR2_Y, 3.10),  81.0],
		[Vector3(-23.75, FLOOR2_Y, 4.42),  99.0],
	]
	for rec in recliners:
		var pos: Vector3 = rec[0]
		var yaw: float = rec[1]
		_place(floor2_root, "st9_int_recliner_chair.glb", pos, yaw)
		_add_solid(_body_f2, pos + Vector3(0.0, 0.52, 0.0), Vector3(0.96, 1.04, 0.96))

	# Heavy oak & black steel Dayroom coffee table w/ coffee mugs & PF&R manual
	var ct_pos := Vector3(-20.85, FLOOR2_Y, 3.85)
	_build_coffee_table(floor2_root, ct_pos)
	_add_solid(_body_f2, ct_pos + Vector3(0.0, 0.23, 0.0), Vector3(0.68, 0.46, 1.24))

	# Warm brass & linen firehouse standing floor lamp beside TV wall
	_build_floor_lamp(floor2_root, Vector3(-19.82, FLOOR2_Y, 5.12))


func _populate_floor2_center_kitchen_dining() -> void:
	## Center Kitchen & Dining Galley (X in [-16.0..-8.6], Z in [+2.77..+4.43]):
	## Placed cleanly in the wide-open central Floor 2 galley with ZERO wall clipping and ZERO bed overlap!
	## Commercial 6-burner stainless firehouse range + hood + Bunn coffee maker,
	## Butcher-block & stainless kitchen counter island w/ coffee pot & mugs,
	## Heavy oak 8-seat Portland firehouse crew dining table w/ plates, mugs & benches!
	# 1. Commercial 6-burner stainless firehouse range + overhead hood + coffee maker (flush along N galley wall Z=+2.79)
	var range_pos := Vector3(-15.10, FLOOR2_Y, 3.19)
	_place(floor2_root, "st9_int_kitchen_range.glb", range_pos, 0.0)
	_add_solid(_body_f2, Vector3(-15.10, FLOOR2_Y + 0.55, 3.19), Vector3(1.84, 1.10, 0.80))

	# 2. Kitchen counter island w/ commercial stainless coffee pot & ceramic mugs (adjacent along N galley wall)
	var isl_pos := Vector3(-13.15, FLOOR2_Y, 3.12)
	_build_kitchen_island(floor2_root, isl_pos)
	_add_solid(_body_f2, isl_pos + Vector3(0.0, 0.46, 0.0), Vector3(1.74, 0.92, 0.66))

	# 3. Heavy oak 8-seat Portland firehouse crew dining table w/ plates, mugs & benches
	var dt_pos := Vector3(-10.10, FLOOR2_Y, 3.60)
	_place(floor2_root, "st9_int_dining_table.glb", dt_pos, 0.0)
	# Collider fitted tightly to the oak tabletop so players navigate the gallery cleanly
	_add_solid(_body_f2, dt_pos + Vector3(0.0, 0.40, 0.0), Vector3(2.50, 0.80, 0.88))


func _populate_floor2_east_dormitory() -> void:
	## East Dormitory Bunkroom (X in [-8.3..-0.5], leaving east stairwell X > +0.5 & brass fire pole 100% clear!):
	## 4 solid oak/steel firehouse dormitory twin beds w/ folded PF&R navy wool blankets & pillows,
	## plus 4 oak nightstands & 4 glowing warm bedside reading lamps!
	var dorm_sets := [
		# [bed_pos, bed_yaw, nightstand_pos]
		[Vector3(-7.20, FLOOR2_Y, 6.10), 0.0, Vector3(-7.95, FLOOR2_Y, 7.35)],  # Dorm S3 (encases legacy block bed cleanly)
		[Vector3(-7.20, FLOOR2_Y, 1.10), 0.0, Vector3(-7.95, FLOOR2_Y, 0.05)],  # Dorm N3 (encases legacy block bed cleanly)
		[Vector3(-1.72, FLOOR2_Y, 2.90), 0.0, Vector3(-0.22, FLOOR2_Y, 2.90)],  # East Dorm North Bay (clear of X=-3.0 wall!)
		[Vector3(-2.25, FLOOR2_Y, 7.25), 0.0, Vector3(-0.70, FLOOR2_Y, 7.25)],  # East Dorm South Bay
	]
	for ds in dorm_sets:
		var bpos: Vector3 = ds[0]
		var byaw: float = ds[1]
		var npos: Vector3 = ds[2]
		_place(floor2_root, "st9_int_bunk_bed.glb", bpos, byaw)
		_add_solid(_body_f2, bpos + Vector3(0.0, 0.36, 0.0), Vector3(2.16, 0.72, 1.24))
		_build_nightstand_and_lamp(floor2_root, npos)
		_add_solid(_body_f2, npos + Vector3(0.0, 0.28, 0.0), Vector3(0.54, 0.56, 0.54))


# =============================================================================
# 2 WARM SHADOWLESS INTERIOR CEILING OMNILIGHTS (DISTANCE-FADED @ 75 m)
# =============================================================================

func _add_warm_ceiling_lights() -> void:
	var specs := [
		[floor1_root, "IntLiving_F1_CeilingWarm", Vector3(-14.2, FLOOR1_Y + 3.40, 3.4), Color(1.0, 0.87, 0.68), 2.4, 15.0],
		[floor2_root, "IntLiving_F2_CeilingWarm", Vector3(-14.5, FLOOR2_Y + 3.05, 3.8), Color(1.0, 0.85, 0.64), 2.8, 17.0],
	]
	for sp in specs:
		var parent: Node3D = sp[0]
		var l := OmniLight3D.new()
		l.name = sp[1]
		l.position = (sp[2] as Vector3) + Vector3(0.0, _z0, 0.0)
		l.light_color = sp[3]
		l.light_energy = sp[4]
		l.omni_range = sp[5]
		l.omni_attenuation = 1.35
		l.shadow_enabled = false
		l.distance_fade_enabled = true
		l.distance_fade_begin = VIS_END - VIS_MARGIN
		l.distance_fade_length = VIS_MARGIN
		parent.add_child(l)
		interior_lights.append(l)


# =============================================================================
# PROCEDURAL ACCENT FIXTURES (CULLED @ 75 m)
# =============================================================================

func _build_rolling_chair(parent: Node3D, rel_pos: Vector3, yaw_deg: float) -> void:
	var g := _group(parent, rel_pos, yaw_deg)
	# 5-star rolling caster base & pneumatic cylinder
	_cyl(g, Vector3(0.0, 0.24, 0.0), 0.026, 0.36, _mat_steel)
	for i in range(5):
		var a := float(i) * TAU / 5.0
		var spoke_dir := Vector3(cos(a), 0.0, sin(a))
		_box(g, spoke_dir * 0.14 + Vector3(0.0, 0.075, 0.0), Vector3(0.28, 0.026, 0.030), _mat_steel, Vector3(0.0, -rad_to_deg(a), 0.0))
		_cyl(g, spoke_dir * 0.27 + Vector3(0.0, 0.030, 0.0), 0.028, 0.056, _mat_steel)
	# Padded leather seat, curved armrests & ergonomic backrest
	_box(g, Vector3(0.0, 0.46, 0.0), Vector3(0.48, 0.075, 0.46), _mat_leather)
	_box(g, Vector3(0.0, 0.78, -0.22), Vector3(0.45, 0.48, 0.068), _mat_leather, Vector3(-8.0, 0.0, 0.0))
	_box(g, Vector3(0.0, 0.56, -0.21), Vector3(0.055, 0.28, 0.030), _mat_steel)
	for sx: float in [-0.25, 0.25]:
		_box(g, Vector3(sx, 0.56, 0.0), Vector3(0.026, 0.18, 0.030), _mat_steel)
		_box(g, Vector3(sx, 0.65, 0.02), Vector3(0.055, 0.030, 0.28), _mat_leather)


func _build_coffee_table(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	# Thick oak top + lower slatted shelf + welded steel corner legs
	_box(g, Vector3(0.0, 0.425, 0.0), Vector3(0.68, 0.046, 1.24), _mat_oak)
	_box(g, Vector3(0.0, 0.145, 0.0), Vector3(0.58, 0.026, 1.12), _mat_oak_dark)
	for sx: float in [-0.30, 0.30]:
		for sz: float in [-0.56, 0.56]:
			_box(g, Vector3(sx, 0.21, sz), Vector3(0.042, 0.42, 0.042), _mat_steel)
	# Off-duty firehouse props on coffee table: red manual binder, TV remote & 2 coffee mugs
	_box(g, Vector3(-0.08, 0.460, -0.22), Vector3(0.24, 0.024, 0.30), _mat_red, Vector3(0.0, 14.0, 0.0))
	_box(g, Vector3(0.14, 0.456, 0.12), Vector3(0.052, 0.016, 0.18), _mat_steel, Vector3(0.0, -22.0, 0.0))
	_cyl(g, Vector3(0.10, 0.495, -0.34), 0.040, 0.095, _mat_ceramic)
	_cyl(g, Vector3(-0.12, 0.495, 0.36), 0.040, 0.095, _mat_red)


func _add_interior_reflection_probe_and_ceiling_seal() -> void:
	## 1. Interior ReflectionProbe blocks outdoor blue sky-bleed inside Station 9 living quarters!
	var probe := ReflectionProbe.new()
	probe.name = "Station9_Living_InteriorProbe"
	probe.position = Vector3(-11.0, _z0 + 4.1, 3.8)
	probe.size = Vector3(28.5, 8.2, 9.6)
	probe.interior = true
	probe.ambient_mode = ReflectionProbe.AMBIENT_COLOR
	probe.ambient_color = Color(0.32, 0.27, 0.21)
	probe.ambient_color_energy = 0.42
	probe.intensity = 0.65
	probe.update_mode = ReflectionProbe.UPDATE_ONCE
	add_child(probe)

	## 2. Seal Floor 2 acoustic ceiling slab cleanly across the West Dayroom & Kitchen Galley
	##    so there is ZERO studio-set gap above the interior partition walls!
	var ceil_mat := StandardMaterial3D.new()
	ceil_mat.albedo_color = Color(0.84, 0.82, 0.78)
	ceil_mat.roughness = 0.92
	ceil_mat.metallic = 0.0
	_box(floor2_root, Vector3(-16.5, _z0 + FLOOR2_Y + 2.92, 3.9), Vector3(17.4, 0.14, 7.6), ceil_mat, Vector3.ZERO, false)


func _build_floor_lamp(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	_cyl(g, Vector3(0.0, 0.018, 0.0), 0.165, 0.036, _mat_steel)
	_cyl(g, Vector3(0.0, 0.80, 0.0), 0.016, 1.56, _mat_brass)
	_cyl(g, Vector3(0.0, 1.62, 0.0), 0.20, 0.32, _mat_lamp_shade, false)
	var bulb := OmniLight3D.new()
	bulb.name = "FloorLamp_Glow"
	bulb.position = Vector3(0.0, 1.60, 0.0)
	bulb.light_color = Color(1.0, 0.74, 0.38)
	bulb.light_energy = 2.2
	bulb.omni_range = 6.0
	bulb.shadow_enabled = false
	bulb.distance_fade_enabled = true
	bulb.distance_fade_begin = 60.0
	bulb.distance_fade_length = 12.0
	g.add_child(bulb)


func _build_kitchen_island(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	# Butcher-block oak top + stainless commercial cabinet body + recessed toe-kick
	_box(g, Vector3(0.0, 0.895, 0.0), Vector3(1.74, 0.050, 0.66), _mat_oak)
	_box(g, Vector3(0.0, 0.465, 0.0), Vector3(1.66, 0.81, 0.58), _mat_stainless)
	_box(g, Vector3(0.0, 0.045, 0.0), Vector3(1.58, 0.09, 0.50), _mat_steel)
	# Cabinet door reveals & chrome pulls on front (+Z)
	for dx: float in [-0.52, 0.0, 0.52]:
		_box(g, Vector3(dx, 0.46, 0.296), Vector3(0.46, 0.68, 0.016), _mat_stainless)
		_box(g, Vector3(dx + 0.16, 0.54, 0.316), Vector3(0.016, 0.14, 0.018), _mat_brass)
	# Commercial stainless firehouse coffee pot & mug cluster on island top (Y = 0.92)
	_cyl(g, Vector3(-0.38, 0.938, 0.04), 0.088, 0.036, _mat_steel)        # warmer base
	_cyl(g, Vector3(-0.38, 1.045, 0.04), 0.072, 0.180, _mat_coffee)       # filled coffee pot body
	_cyl(g, Vector3(-0.38, 1.155, 0.04), 0.058, 0.044, _mat_steel)        # pouring lid
	_box(g, Vector3(-0.29, 1.055, 0.04), Vector3(0.035, 0.12, 0.018), _mat_steel)
	# Cutting board + 3 ceramic mugs
	_box(g, Vector3(0.24, 0.932, 0.0), Vector3(0.44, 0.024, 0.30), _mat_oak_dark)
	for mx: float in [-0.14, -0.02, 0.60]:
		_cyl(g, Vector3(mx, 0.968, -0.08), 0.038, 0.095, _mat_red if mx < 0.0 else _mat_ceramic)


func _build_nightstand_and_lamp(parent: Node3D, rel_pos: Vector3) -> void:
	var g := _group(parent, rel_pos, 0.0)
	# Solid oak dormitory nightstand w/ drawer & steel legs
	_box(g, Vector3(0.0, 0.54, 0.0), Vector3(0.54, 0.036, 0.54), _mat_oak)
	_box(g, Vector3(0.0, 0.34, 0.0), Vector3(0.48, 0.36, 0.48), _mat_oak_dark)
	_box(g, Vector3(0.0, 0.38, 0.246), Vector3(0.42, 0.16, 0.018), _mat_oak)
	_box(g, Vector3(0.0, 0.38, 0.264), Vector3(0.11, 0.016, 0.016), _mat_brass)
	for sx: float in [-0.21, 0.21]:
		for sz: float in [-0.21, 0.21]:
			_box(g, Vector3(sx, 0.08, sz), Vector3(0.034, 0.16, 0.034), _mat_steel)
	# Warm glowing bedside reading lamp
	_cyl(g, Vector3(0.0, 0.576, 0.0), 0.068, 0.036, _mat_steel)
	_cyl(g, Vector3(0.0, 0.680, 0.0), 0.014, 0.18, _mat_brass)
	_cyl(g, Vector3(0.0, 0.805, 0.0), 0.115, 0.185, _mat_lamp_shade, false)


# =============================================================================
# SHARED HELPERS
# =============================================================================

func _make_materials() -> void:
	_mat_oak = StandardMaterial3D.new()
	_mat_oak.albedo_color = Color(0.44, 0.28, 0.14)
	_mat_oak.roughness = 0.48

	_mat_oak_dark = StandardMaterial3D.new()
	_mat_oak_dark.albedo_color = Color(0.24, 0.14, 0.07)
	_mat_oak_dark.roughness = 0.52

	_mat_steel = StandardMaterial3D.new()
	_mat_steel.albedo_color = Color(0.11, 0.12, 0.13)
	_mat_steel.metallic = 0.80
	_mat_steel.roughness = 0.42

	_mat_stainless = StandardMaterial3D.new()
	_mat_stainless.albedo_color = Color(0.74, 0.76, 0.79)
	_mat_stainless.metallic = 0.90
	_mat_stainless.roughness = 0.26

	_mat_brass = StandardMaterial3D.new()
	_mat_brass.albedo_color = Color(0.82, 0.60, 0.20)
	_mat_brass.metallic = 0.92
	_mat_brass.roughness = 0.24

	_mat_leather = StandardMaterial3D.new()
	_mat_leather.albedo_color = Color(0.16, 0.08, 0.045)
	_mat_leather.roughness = 0.46

	_mat_red = StandardMaterial3D.new()
	_mat_red.albedo_color = Color(0.62, 0.04, 0.04)
	_mat_red.roughness = 0.30

	_mat_ceramic = StandardMaterial3D.new()
	_mat_ceramic.albedo_color = Color(0.88, 0.87, 0.84)
	_mat_ceramic.roughness = 0.18

	_mat_coffee = StandardMaterial3D.new()
	_mat_coffee.albedo_color = Color(0.06, 0.03, 0.015)
	_mat_coffee.roughness = 0.12

	_mat_lamp_shade = StandardMaterial3D.new()
	_mat_lamp_shade.albedo_color = Color(0.98, 0.90, 0.72)
	_mat_lamp_shade.roughness = 0.65
	_mat_lamp_shade.emission_enabled = true
	_mat_lamp_shade.emission = Color(1.0, 0.86, 0.58)
	_mat_lamp_shade.emission_energy_multiplier = 2.2


func _load_scene(file: String) -> PackedScene:
	if _scene_cache.has(file):
		return _scene_cache[file] as PackedScene
	var path := DIR + file
	var sc: PackedScene = null
	if ResourceLoader.exists(path):
		sc = load(path) as PackedScene
	if sc == null:
		push_warning("Station9LivingInterior: missing or un-imported asset " + path)
	_scene_cache[file] = sc
	return sc


func _place(parent: Node3D, file: String, rel_pos: Vector3, yaw_deg: float = 0.0) -> Node3D:
	var sc := _load_scene(file)
	if sc == null:
		return null
	var inst := sc.instantiate() as Node3D
	inst.name = "%s_%d" % [file.get_basename(), placed_count]
	inst.position = rel_pos + Vector3(0.0, _z0, 0.0)
	inst.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	_configure_visuals(inst, true)
	parent.add_child(inst)
	placed_count += 1
	return inst


func _group(parent: Node3D, rel_pos: Vector3, yaw_deg: float) -> Node3D:
	var g := Node3D.new()
	g.position = rel_pos + Vector3(0.0, _z0, 0.0)
	g.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	parent.add_child(g)
	return g


func _configure_visuals(node: Node, cast_sh: bool) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = LAYER_WORLD
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gi.visibility_range_end = VIS_END
		gi.visibility_range_end_margin = VIS_MARGIN
	for c in node.get_children():
		_configure_visuals(c, cast_sh)


func _box(parent: Node3D, pos: Vector3, size: Vector3, mat: Material, rot_deg: Vector3 = Vector3.ZERO, cast_sh: bool = true) -> void:
	var bm := BoxMesh.new()
	bm.size = size
	bm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = bm
	mi.position = pos
	mi.rotation_degrees = rot_deg
	_configure_visuals(mi, cast_sh)
	parent.add_child(mi)


func _cyl(parent: Node3D, pos: Vector3, radius: float, height: float, mat: Material, cast_sh: bool = true) -> void:
	var cm := CylinderMesh.new()
	cm.top_radius = radius
	cm.bottom_radius = radius
	cm.height = height
	cm.radial_segments = 16
	cm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = cm
	mi.position = pos
	_configure_visuals(mi, cast_sh)
	parent.add_child(mi)


func _add_solid(body: StaticBody3D, rel_center: Vector3, size: Vector3) -> void:
	var bx := BoxShape3D.new()
	bx.size = size
	var cs := CollisionShape3D.new()
	cs.shape = bx
	cs.position = rel_center + Vector3(0.0, _z0, 0.0)
	body.add_child(cs)
	collider_count += 1
