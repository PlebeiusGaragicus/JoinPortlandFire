class_name PFRStation9Gear
extends Node3D
## V8 PORTLAND FIRE & RESCUE GEAR
##   - Engine 9 livery kit on `visual_pivot`, Layer 2 (3P chase, on-foot & live mirrors; never the 1P cab camera)
##   - Station 9 Apparatus Bay 1 & 2 tools, SCBA, hose, ladders, helmets & exhaust drops
##
## Usage (after Engine 9 is in the tree):
##   var gear := PFRStation9Gear.new()
##   add_child(gear)
##   gear.setup(world_data, engine9)
##
## GLBs come from scripts/build_v8_pfr_gear.py. Wall-mounted models have their back on local Z = 0 and face +Z.

const DIR := "res://assets_v4/"
# Draw distances inside the bays. Anything in the bays is within 23.3 m of someone in the open Bay 1 door, and the narrow
# margin keeps the switch-on distance close to the switch-off one, so the bays are complete from the door inwards.
const VIS_END := 24.0          # Hand tools, helmets, clips, SCBA bench
const LARGE_VIS_END := 38.0    # Ladders, tool board, hose rack & exhaust drops: readable through the open door from the street
const LOCKER_VIS_END := 24.0   # Turnout gear, nameplates & trays
const LOCKER_FRAME_VIS_END := 45.0   # Locker cages and their strip light, 7 surfaces in all
const VIS_MARGIN := 0.5
const BAY_FRONT_X := -17.47    # Plane of the overhead doors
const SHUT_DOOR_PEEK_M := 8.0  # Closer than this the bay still shows through the glazed doors
const LAYER_WORLD := 1
const LAYER_EXTERIOR := 2      # Same layer as the Pierce shell: excluded from the driver's cab camera
const COLLISION_PROPS := 16    # Physics layer 5, shared with the other station props

# Measured from station9_v4_pbr.glb (Y values are relative to st9_z0)
const FLOOR_Y := 0.16
const NORTH_WALL_Z := -13.53   # Bay 2 brick, faces +Z
const SOUTH_WALL_Z := -1.24    # Bay 1 block wall, faces -Z
const EAST_PIER_X := 2.92      # Brick pier between the two rear doors, faces -X
const WORKBENCH_TOP_Y := 1.00
const LOCKER_TOP_Y := 2.19
const EXHAUST_RAIL_Y := 5.57   # Underside of both ceiling exhaust rails
const BAY1_RAIL_Z := -5.925
const BAY2_RAIL_Z := -11.675
const MEDIAN_Z := -7.40        # Walkway between the Bay 1 and Bay 2 floor stripes

# 5 Personalized PF&R Red-Mesh Turnout Gear Lockers along solid North Bay brick wall (faces +Z)
# Cleanly clear of hose rack (X <= -3.40), Bay 2 backup rig (X <= -6.25), east stairwell (X > +0.5),
# Bay 1 / Engine 9 path (Z >= -6.75), and brass slide pole (1.5, -2.03).
const TURNOUT_LOCKER_START_X := -2.83
const TURNOUT_LOCKER_STEP_X := 0.74
const TURNOUT_LOCKER_W := 0.70
const TURNOUT_LOCKER_D := 0.56
const TURNOUT_LOCKER_H := 2.08

const TURNOUT_LOCKER_SPECS: Array[Dictionary] = [
	{"role": "driver",   "name": "ENG. COLE — DRIVER",          "plate": "ENG. COLE\nDRIVER",          "helmet": "yellow"},
	{"role": "officer",  "name": "CAPT. LINDHOLM — OFFICER",    "plate": "CAPT. LINDHOLM\nOFFICER",    "helmet": "red"},
	{"role": "nozzle",   "name": "FF REYES — NOZZLE",           "plate": "FF REYES\nNOZZLE",           "helmet": "yellow"},
	{"role": "hydrant",  "name": "FF BROOKS — HYDRANT",         "plate": "FF BROOKS\nHYDRANT",         "helmet": "yellow"},
	{"role": "chief_c4", "name": "CHIEF VANCE — BATTALION C4",  "plate": "CHIEF VANCE\nBATTALION C4",  "helmet": "white"},
]

## Engine 9's shell is one sculpted mesh with one material, so paint and glass are told apart per pixel: paint is the red
## texels; glass is dark, neutral, fairly smooth texels at window height on the cab. Tyres, chrome, grille and roll-up
## doors keep their original look. Mesh space, so it survives Engine9Compartments rebuilding the mesh.
const CAB_SHADER_CODE := """shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, diffuse_burley, specular_schlick_ggx;

uniform sampler2D tex_albedo : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D tex_orm : hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D tex_normal : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;

uniform vec3 paint_tint = vec3(0.86, 0.84, 0.84);
uniform float paint_metallic = 0.18;
uniform float paint_roughness = 0.24;
uniform float paint_clearcoat = 0.85;
uniform float paint_clearcoat_roughness = 0.12;
uniform float paint_normal_scale = 0.28;
uniform float paint_dechalk = 0.75;

uniform vec3 glass_color : source_color = vec3(0.06, 0.09, 0.12);
uniform float glass_metallic = 0.12;
uniform float glass_roughness = 0.06;
uniform float glass_clearcoat = 1.0;
uniform float glass_normal_scale = 0.05;
uniform float glass_max_z = -0.95;
uniform float glass_min_y = 2.36;

varying vec3 v_mesh;

void vertex() {
	v_mesh = VERTEX;
}

void fragment() {
	vec3 base = texture(tex_albedo, UV).rgb;
	vec4 orm = texture(tex_orm, UV);
	vec3 s = pow(base, vec3(1.0 / 2.2));
	float hi = max(s.r, max(s.g, s.b));
	float lo = min(s.r, min(s.g, s.b));
	float sat = (hi - lo) / max(hi, 0.02);
	float red = (s.r - max(s.g, s.b)) / max(s.r, 0.02);

	float glass = (1.0 - step(glass_max_z, v_mesh.z)) * smoothstep(glass_min_y, glass_min_y + 0.05, v_mesh.y);
	glass *= 1.0 - smoothstep(0.26, 0.40, hi);
	glass *= 1.0 - smoothstep(0.35, 0.60, sat) * smoothstep(0.10, 0.16, hi);
	glass *= 1.0 - smoothstep(0.62, 0.78, orm.g);
	float paint = smoothstep(0.16, 0.34, red) * (1.0 - glass);

	// Baked-in pink haze is white light mixed into the red: take most of it out again
	vec3 crimson = max(base - vec3(min(base.g, base.b) * paint_dechalk), vec3(0.0)) * paint_tint;

	ALBEDO = mix(mix(base, crimson, paint), glass_color, glass);
	METALLIC = mix(mix(orm.b, paint_metallic, paint), glass_metallic, glass);
	ROUGHNESS = mix(mix(orm.g, paint_roughness, paint), glass_roughness, glass);
	CLEARCOAT = mix(paint * paint_clearcoat, glass_clearcoat, glass);
	CLEARCOAT_ROUGHNESS = mix(paint_clearcoat_roughness, 0.03, glass);
	NORMAL_MAP = texture(tex_normal, UV).rgb;
	NORMAL_MAP_DEPTH = mix(mix(1.0, paint_normal_scale, paint), glass_normal_scale, glass);
}
"""

signal locker_gear_state_changed(role: String, gear_in_locker: bool)

const LOCKER_STRIP_STANDBY_COLOR := Color(1.0, 0.90, 0.72)
const LOCKER_STRIP_ALERT_RED := Color(1.0, 0.10, 0.05)
const LOCKER_STRIP_ALERT_AMBER := Color(1.0, 0.56, 0.16)

var livery: Node3D
var turnout_lockers_root: Node3D
var placed_count: int = 0

var _z0: float = 48.60
var _vis_end: float = VIS_END      # Draw distance given to props as they are placed
var _bay1_door: Node3D
var _is_setup: bool = false
var _body: StaticBody3D
var _turnout_lockers: Array[Dictionary] = []
var _locker_by_role: Dictionary = {}
var _active_deployed_role: String = ""
var _locker_alert_active: bool = false
var _locker_alert_amber: float = 0.0

var _mat_steel: StandardMaterial3D
var _mat_chrome: StandardMaterial3D
var _mat_red: StandardMaterial3D
var _mat_locker_red: StandardMaterial3D
var _mat_top: StandardMaterial3D
var _mat_turnout_tan: StandardMaterial3D
var _mat_trim_lime: StandardMaterial3D
var _mat_trim_silver: StandardMaterial3D
var _mat_boot_black: StandardMaterial3D
var _mat_boot_yellow: StandardMaterial3D
var _mat_nomex: StandardMaterial3D
var _mat_nameplate: StandardMaterial3D
var _mat_strip_glow: StandardMaterial3D
var _mat_helmet_white: StandardMaterial3D
var _mat_suspender_red: StandardMaterial3D


func setup(wd: WorldData, e9: Engine9Controller) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "PFR_Station9_Gear"
	if wd:
		_z0 = wd.st9_z0
	_make_materials()

	_body = StaticBody3D.new()
	_body.name = "PFR_Gear_Solid_Layer5"
	_body.collision_layer = COLLISION_PROPS
	_body.collision_mask = 0
	add_child(_body)

	_attach_livery(e9)
	_populate_north_wall()
	_populate_turnout_lockers()
	_populate_east_pier()
	_populate_south_wall()
	_populate_scba_bench()
	_populate_hose_rack()
	_populate_exhaust_drops()
	process_priority = 100         # After the cameras have moved
	_bay1_door = get_tree().root.find_child("SolidBay1_OverheadDoor", true, false) as Node3D if is_inside_tree() else null
	set_process(_bay1_door != null)
	print("[PFR Gear] Livery attached: %s | Station 9 props placed: %d | Personalized turnout lockers: %d" % [
		livery != null, placed_count, _turnout_lockers.size()
	])


## With Bay 1 shut, nothing in here is worth drawing for a camera out on the apron or the street. Only station props are
## children of this node: the livery hangs on Engine 9, and colliders do not care about visibility.
func _process(_delta: float) -> void:
	var shut := is_instance_valid(_bay1_door) and _bay1_door.global_position.y - _z0 < 0.05
	var cam := get_viewport().get_camera_3d()
	visible = not (shut and cam != null and cam.global_position.x < BAY_FRONT_X - SHUT_DOOR_PEEK_M)


## Returns world-space anchors for all 5 personalized PF&R turnout gear lockers so
## TurnoutDonningController and InteractionHighlighter can snap prompts cleanly onto them.
func get_turnout_locker_positions() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for entry in _turnout_lockers:
		out.append({
			"name": String(entry["name"]),
			"role": String(entry["role"]),
			"helmet_rank": String(entry["helmet_rank"]),
			"occupied": bool(entry.get("occupied", true)),
			"pos": entry["pos"] as Vector3,
			"stand_pos": entry["stand_pos"] as Vector3,
			"node": entry["node"] as Node3D,
		})
	return out


## Shows or hides the hanging turnout coat, folded pants, boots, Nomex hood & helmet inside
## the specified crew role's locker (false = player is wearing turnouts; true = stowed in locker).
func set_locker_gear_occupied(role: String, gear_in_locker: bool) -> void:
	var key := _normalize_locker_role(role)
	if key.is_empty() or not _locker_by_role.has(key):
		return
	var entry: Dictionary = _locker_by_role[key]
	var prev_occupied := bool(entry.get("occupied", true))
	entry["occupied"] = gear_in_locker
	if not gear_in_locker:
		_active_deployed_role = key
	elif _active_deployed_role == key:
		_active_deployed_role = ""
	var gear_node := entry.get("gear_node") as Node3D
	if gear_node != null and is_instance_valid(gear_node):
		gear_node.visible = gear_in_locker
	var locker_node := entry.get("node") as Node3D
	if locker_node != null and is_instance_valid(locker_node):
		locker_node.set_meta("gear_in_locker", gear_in_locker)
		locker_node.set_meta("ready_status", "STOWED READY" if gear_in_locker else "WORN BY CREW")
	if prev_occupied != gear_in_locker:
		locker_gear_state_changed.emit(key, gear_in_locker)


## Keeps locker visual readiness cleanly synchronized when crew switches active roles while wearing turnouts:
## restores any previously deployed role's locker and updates the active role's locker in one pass.
func sync_active_role_gear(role: String, wearing_turnouts: bool) -> void:
	var key := _normalize_locker_role(role)
	if key.is_empty() or not _locker_by_role.has(key):
		return
	if not _active_deployed_role.is_empty() and _active_deployed_role != key:
		set_locker_gear_occupied(_active_deployed_role, true)
	set_locker_gear_occupied(key, not wearing_turnouts)


## Returns whether the specified role's turnout ensemble is currently stowed inside its locker.
func is_locker_gear_occupied(role: String) -> bool:
	var key := _normalize_locker_role(role)
	if key.is_empty() or not _locker_by_role.has(key):
		return true
	return bool((_locker_by_role[key] as Dictionary).get("occupied", true))


## Returns the nearest personalized turnout locker within `max_dist` metres (horizontal XZ on Floor 1), or {}.
func get_nearest_turnout_locker(world_pos: Vector3, max_dist: float = 3.2) -> Dictionary:
	if world_pos.y >= _z0 + 3.0 or _turnout_lockers.is_empty():
		return {}
	var best_entry: Dictionary = {}
	var best_d := max_dist
	for entry in _turnout_lockers:
		var stand_p := entry["stand_pos"] as Vector3
		var d := Vector2(world_pos.x - stand_p.x, world_pos.z - stand_p.z).length()
		if d <= best_d:
			best_d = d
			best_entry = entry
	if best_entry.is_empty():
		return {}
	return {
		"name": String(best_entry["name"]),
		"role": String(best_entry["role"]),
		"helmet_rank": String(best_entry["helmet_rank"]),
		"occupied": bool(best_entry.get("occupied", true)),
		"dist_m": best_d,
		"pos": best_entry["pos"] as Vector3,
		"stand_pos": best_entry["stand_pos"] as Vector3,
		"node": best_entry["node"] as Node3D,
	}


## Snapshot of Bay 2 North Wall personalized turnout locker readiness for shift UI & diagnostics.
func get_locker_readiness_summary() -> Dictionary:
	var occupied_count := 0
	var deployed_roles: Array[String] = []
	for entry in _turnout_lockers:
		if bool(entry.get("occupied", true)):
			occupied_count += 1
		else:
			deployed_roles.append(String(entry["role"]))
	return {
		"total_lockers": _turnout_lockers.size(),
		"occupied_count": occupied_count,
		"deployed_count": deployed_roles.size(),
		"deployed_roles": deployed_roles,
		"active_deployed_role": _active_deployed_role,
		"alert_active": _locker_alert_active,
		"alert_amber_blend": _locker_alert_amber,
	}


## Smoothly modulates the existing overhead locker LED strip material (ZERO extra draw calls or lights!)
## from standby warm white -> night-vision crimson red -> warm turnout amber during BOEC dispatch alerting.
func set_locker_alert_mode(active: bool, amber_blend: float = 0.0, pulse: float = 1.0) -> void:
	_locker_alert_active = active
	_locker_alert_amber = clampf(amber_blend, 0.0, 1.0) if active else 0.0
	if _mat_strip_glow == null:
		return
	if active:
		var col := LOCKER_STRIP_ALERT_RED.lerp(LOCKER_STRIP_ALERT_AMBER, _locker_alert_amber)
		var p := clampf(pulse, 0.25, 1.0)
		_mat_strip_glow.albedo_color = col.lightened(0.18)
		_mat_strip_glow.emission = col
		_mat_strip_glow.emission_energy_multiplier = lerpf(1.4, 3.4, p)
	else:
		_mat_strip_glow.albedo_color = Color(1.0, 0.94, 0.82)
		_mat_strip_glow.emission = LOCKER_STRIP_STANDBY_COLOR
		_mat_strip_glow.emission_energy_multiplier = 2.4


# --- ENGINE 9 -------------------------------------------------------------------------------------

func _attach_livery(e9: Engine9Controller) -> void:
	if e9 == null:
		push_warning("PFRStation9Gear: no Engine 9 supplied, livery skipped")
		return
	if e9.visual_pivot == null:   # visual_pivot is created in Engine 9's _ready()
		e9.ready.connect(_attach_livery.bind(e9), CONNECT_ONE_SHOT)
		return
	upgrade_engine9_cab_materials(e9)
	livery = _instance("pfr_engine9_livery_kit.glb")
	if livery == null:
		return
	livery.name = "PFR_Engine9_LiveryKit"
	e9.visual_pivot.add_child(livery)
	_configure(livery, LAYER_EXTERIOR, 0.0, true)   # Keep Engine 9 exterior livery shadow-casting clean; no cull range


## Gloss clearcoat paint and dark safety glass for the Pierce shell. Returns the number of surfaces changed.
## Works before or after Engine9Compartments cuts the shell, and only on this truck: the mesh resource is shared
## with the Bay 2 rig, so the material goes on the instance.
func upgrade_engine9_cab_materials(e9: Engine9Controller) -> int:
	if e9 == null or e9.exterior_pierce == null:
		return 0
	var changed := 0
	var shader: Shader = null
	var stack: Array[Node] = [e9.exterior_pierce]
	while not stack.is_empty():
		var node: Node = stack.pop_back()
		stack.append_array(node.get_children())
		var mi := node as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		for i in range(mi.mesh.get_surface_count()):
			var src := mi.get_active_material(i) as BaseMaterial3D
			if src == null or src.albedo_texture == null:
				continue                     # Already upgraded, or nothing to tell paint and glass apart by
			if shader == null:
				shader = Shader.new()
				shader.code = CAB_SHADER_CODE
			var mat := ShaderMaterial.new()
			mat.resource_name = "Engine9_Pierce_Clearcoat_Glass"
			mat.shader = shader
			mat.set_shader_parameter("tex_albedo", src.albedo_texture)
			mat.set_shader_parameter("tex_orm", src.roughness_texture)
			mat.set_shader_parameter("tex_normal", src.normal_texture)
			mi.set_surface_override_material(i, mat)
			changed += 1
	return changed


# --- STATION 9 ------------------------------------------------------------------------------------

func _populate_north_wall() -> void:
	# Tool board above the Bay 2 workbench
	_vis_end = LARGE_VIS_END
	_place("pfr_tool_rack_board.glb", Vector3(-9.50, WORKBENCH_TOP_Y + 0.14, NORTH_WALL_Z))
	_vis_end = VIS_END

	# Pickhead axes and married irons beside the Bay 2 front pier
	_wall_tool("pfr_fire_axe.glb", -16.10, 1.10)
	_wall_tool("pfr_fire_axe.glb", -15.55, 1.10)
	var irons := _group(Vector3(-14.75, 1.10, NORTH_WALL_Z), 0.0)
	_married_irons(irons)

	# Pike poles standing on the floor in the gap between workbench and storage cabinet
	for i in range(3):
		var x := -7.72 + float(i) * 0.36
		_place("pfr_pike_pole.glb", Vector3(x, FLOOR_Y, NORTH_WALL_Z + 0.075))
		for cy: float in [0.85, 1.75]:
			_clip(self, Vector3(x, cy, NORTH_WALL_Z))

	# Two extension ladders racked high on the open wall above the personalized turnout locker bank
	_vis_end = LARGE_VIS_END
	_place("pfr_ground_ladder.glb", Vector3(-0.60, 2.75, NORTH_WALL_Z))
	_place("pfr_ground_ladder.glb", Vector3(-0.60, 3.45, NORTH_WALL_Z))
	_vis_end = VIS_END


func _populate_turnout_lockers() -> void:
	## 5 authentic GearGrid/Red-Rack open-wire powder-coated red steel PF&R turnout lockers
	## flush against NORTH_WALL_Z (-13.53), facing +Z into the open Apparatus Bay floor.
	turnout_lockers_root = Node3D.new()
	turnout_lockers_root.name = "Station9_PersonalizedTurnoutLockers"
	add_child(turnout_lockers_root)

	var cage_mesh := _build_locker_wire_cage_mesh()
	var locker_center_z := NORTH_WALL_Z + TURNOUT_LOCKER_D * 0.5 + 0.01

	for i in range(TURNOUT_LOCKER_SPECS.size()):
		var spec: Dictionary = TURNOUT_LOCKER_SPECS[i]
		var lx := TURNOUT_LOCKER_START_X + float(i) * TURNOUT_LOCKER_STEP_X
		_build_single_turnout_locker(spec, lx, locker_center_z, cage_mesh)

	_build_locker_bay_strip_light()
	_optimize_locker_visuals(turnout_lockers_root)


## Every locker mesh & label: no shadow pass, culled at LOCKER_VIS_END. The cages and strip light carry further, so the
## bank still stands against the wall when seen from the street. Runs last so it overrides _configure().
func _optimize_locker_visuals(node: Node) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var is_frame := gi.name in [&"WireMeshFrame", &"TurnoutLockerBay_LightHousing", &"TurnoutLockerBay_WarmStripLED"]
		gi.visibility_range_end = LOCKER_FRAME_VIS_END if is_frame else LOCKER_VIS_END
		gi.visibility_range_end_margin = VIS_MARGIN
	for c in node.get_children():
		_optimize_locker_visuals(c)


func _build_single_turnout_locker(spec: Dictionary, lx: float, lz: float, cage_mesh: ArrayMesh) -> void:
	var role_id: String = String(spec["role"])
	var display_name: String = String(spec["name"])
	var helmet_rank: String = String(spec["helmet"])

	# Dedicated Layer-5 StaticBody3D per locker so InteractionHighlighter locks onto each bay cleanly
	var locker := StaticBody3D.new()
	locker.name = "TurnoutLocker_%s" % role_id.capitalize().replace("_", "")
	locker.collision_layer = COLLISION_PROPS
	locker.collision_mask = 0
	locker.position = Vector3(lx, _z0 + FLOOR_Y, lz)
	locker.set_meta("display_name", display_name + " Turnout Locker")
	locker.set_meta("locker_role", role_id)
	turnout_lockers_root.add_child(locker)

	var col := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(TURNOUT_LOCKER_W, TURNOUT_LOCKER_H, TURNOUT_LOCKER_D)
	col.shape = bx
	col.position = Vector3(0.0, TURNOUT_LOCKER_H * 0.5, 0.0)
	locker.add_child(col)

	# 1. Single-draw red powder-coated open-wire steel locker frame + shelves
	var cage_mi := MeshInstance3D.new()
	cage_mi.name = "WireMeshFrame"
	cage_mi.mesh = cage_mesh
	_configure(cage_mi, LAYER_WORLD, VIS_END)
	locker.add_child(cage_mi)

	# 2. Lower matte-steel boot drip tray + coat hanger rod
	_box(locker, Vector3(0.0, 0.062, 0.0), Vector3(TURNOUT_LOCKER_W - 0.06, 0.022, TURNOUT_LOCKER_D - 0.06), _mat_steel)
	_cyl_x(locker, Vector3(0.0, 1.56, -0.02), 0.011, TURNOUT_LOCKER_W - 0.06, _mat_chrome)

	# 3. Top header dark anodized nameplate plaque + crisp Label3D facing +Z
	var front_z := TURNOUT_LOCKER_D * 0.5
	_box(locker, Vector3(0.0, 1.98, front_z + 0.004), Vector3(TURNOUT_LOCKER_W - 0.04, 0.135, 0.016), _mat_nameplate)
	var lbl := Label3D.new()
	lbl.name = "NameplateLabel"
	lbl.text = String(spec["plate"])
	lbl.position = Vector3(0.0, 1.98, front_z + 0.016)
	lbl.pixel_size = 0.0010   # 2 lines fit the 0.66 x 0.135 m plaque, clear of the red posts
	lbl.font_size = 34
	lbl.outline_size = 6
	lbl.outline_modulate = Color(0.03, 0.04, 0.05)
	lbl.modulate = Color(0.98, 0.96, 0.88)
	lbl.shaded = false
	lbl.double_sided = false
	lbl.billboard = BaseMaterial3D.BILLBOARD_DISABLED
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	lbl.layers = LAYER_WORLD
	lbl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	lbl.visibility_range_end = VIS_END
	lbl.visibility_range_end_margin = VIS_MARGIN
	locker.add_child(lbl)

	# 4. Toggleable gear ensemble (hanging turnout coat, folded pants, bunker boots, spare Nomex hood & helmet)
	var gear_group := Node3D.new()
	gear_group.name = "LockerGearEnsemble"
	locker.add_child(gear_group)
	_build_locker_gear_ensemble(gear_group, helmet_rank)

	var entry := {
		"name": display_name,
		"role": role_id,
		"helmet_rank": helmet_rank,
		"pos": Vector3(lx, _z0 + FLOOR_Y, lz),
		"stand_pos": Vector3(lx, _z0 + FLOOR_Y, NORTH_WALL_Z + TURNOUT_LOCKER_D + 0.46),
		"node": locker,
		"gear_node": gear_group,
		"occupied": true,
	}
	_turnout_lockers.append(entry)
	_locker_by_role[role_id] = entry
	placed_count += 1


func _build_locker_wire_cage_mesh() -> ArrayMesh:
	## Combines the entire red powder-coated steel frame, open-wire mesh back/side grids,
	## upper helmet shelf & lower boot tray support into ONE draw call per locker.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	st.set_material(_mat_locker_red)

	var hw := TURNOUT_LOCKER_W * 0.5
	var hd := TURNOUT_LOCKER_D * 0.5
	var h := TURNOUT_LOCKER_H
	var post := 0.030
	var wire := 0.0085

	# 4 square tubular corner posts
	for sx: float in [-1.0, 1.0]:
		for sz: float in [-1.0, 1.0]:
			_st_box(st, Vector3(sx * (hw - post * 0.5), h * 0.5, sz * (hd - post * 0.5)), Vector3(post, h, post))

	# Top perimeter rails, bottom perimeter rails & upper nameplate fascia frame
	for ry: float in [0.055, 1.66, h - 0.018]:
		_st_box(st, Vector3(0.0, ry, -hd + post * 0.5), Vector3(TURNOUT_LOCKER_W, 0.026, post))
		_st_box(st, Vector3(0.0, ry, hd - post * 0.5), Vector3(TURNOUT_LOCKER_W, 0.026, post))
		for sx: float in [-1.0, 1.0]:
			_st_box(st, Vector3(sx * (hw - post * 0.5), ry, 0.0), Vector3(post, 0.026, TURNOUT_LOCKER_D))

	# Top red header bar backing the nameplate
	_st_box(st, Vector3(0.0, 1.98, hd - 0.014), Vector3(TURNOUT_LOCKER_W, 0.165, 0.028))

	# Back open-wire mesh panel (Z = -hd + 0.014): 5 vertical + 12 horizontal steel wire rods
	var back_z := -hd + 0.014
	for vi in range(5):
		var vx := lerpf(-hw + 0.08, hw - 0.08, float(vi) / 4.0)
		_st_box(st, Vector3(vx, h * 0.5, back_z), Vector3(wire, h - 0.08, wire))
	for hi in range(12):
		var hy := lerpf(0.16, h - 0.12, float(hi) / 11.0)
		_st_box(st, Vector3(0.0, hy, back_z), Vector3(TURNOUT_LOCKER_W - 0.05, wire, wire))

	# Left & Right open-wire mesh side panels: 4 vertical + 12 horizontal steel wire rods each
	for sx: float in [-1.0, 1.0]:
		var side_x := sx * (hw - 0.014)
		for vi in range(4):
			var vz := lerpf(-hd + 0.08, hd - 0.08, float(vi) / 3.0)
			_st_box(st, Vector3(side_x, h * 0.5, vz), Vector3(wire, h - 0.08, wire))
		for hi in range(12):
			var hy := lerpf(0.16, h - 0.12, float(hi) / 11.0)
			_st_box(st, Vector3(side_x, hy, 0.0), Vector3(wire, wire, TURNOUT_LOCKER_D - 0.05))

	# Ventilated top helmet shelf wire slats (Y = 1.665) & top cap wire grid (Y = h - 0.015)
	for sy: float in [1.665, h - 0.015]:
		for si in range(6):
			var sz := lerpf(-hd + 0.06, hd - 0.06, float(si) / 5.0)
			_st_box(st, Vector3(0.0, sy, sz), Vector3(TURNOUT_LOCKER_W - 0.05, wire, wire))
		for xi in range(3):
			var xx := lerpf(-hw + 0.14, hw - 0.14, float(xi) / 2.0)
			_st_box(st, Vector3(xx, sy, 0.0), Vector3(wire, wire, TURNOUT_LOCKER_D - 0.05))

	return st.commit()


func _build_locker_gear_ensemble(gear_group: Node3D, helmet_rank: String) -> void:
	## Populates one locker with:
	##   - Authentic PF&R helmet on top shelf (Yellow / Red / Battalion Chief White)
	##   - Hanging tan/gold turnout coat w/ lime-silver-lime NFPA triple-trim & radio pocket
	##   - Spare Nomex flash hood on side hook
	##   - Ready-to-step-into black bunker boots w/ folded turnout pants & triple-trim cuffs
	# A. Top-shelf helmet (Y = 1.68, facing +Z into the Apparatus Bay)
	var helmet_file := "pfr_helmet_traditional.glb" if helmet_rank == "yellow" else "pfr_helmet_captain.glb"
	var helmet := _place_local(gear_group, helmet_file, Vector3(0.0, 1.675, 0.01), 0.0)
	if helmet != null and helmet_rank == "white":
		_apply_white_chief_helmet_material(helmet)

	# B. Heavy steel hanger & hanging tan/gold PF&R turnout coat (Y = 0.78 .. 1.54)
	_box(gear_group, Vector3(0.0, 1.525, -0.02), Vector3(0.42, 0.016, 0.018), _mat_chrome)
	_box(gear_group, Vector3(0.0, 1.555, -0.02), Vector3(0.016, 0.048, 0.016), _mat_chrome)
	# Coat torso, high storm collar, storm flap & hanging sleeves
	_box(gear_group, Vector3(0.0, 1.15, -0.02), Vector3(0.38, 0.72, 0.16), _mat_turnout_tan)
	_box(gear_group, Vector3(0.0, 1.52, -0.02), Vector3(0.20, 0.09, 0.14), _mat_turnout_tan)
	_box(gear_group, Vector3(0.0, 1.15, 0.066), Vector3(0.065, 0.68, 0.018), _mat_turnout_tan)
	for sx: float in [-1.0, 1.0]:
		_box(gear_group, Vector3(sx * 0.225, 1.17, -0.01), Vector3(0.10, 0.62, 0.12), _mat_turnout_tan)
		# Sleeve triple-trim cuffs (lime / silver / lime)
		_box(gear_group, Vector3(sx * 0.225, 0.94, -0.01), Vector3(0.108, 0.056, 0.128), _mat_trim_lime)
		_box(gear_group, Vector3(sx * 0.225, 0.94, -0.01), Vector3(0.112, 0.022, 0.132), _mat_trim_silver)
	# Chest & hem NFPA lime/silver triple-trim bands on coat
	for ty: float in [0.87, 1.24]:
		_box(gear_group, Vector3(0.0, ty, -0.02), Vector3(0.392, 0.064, 0.172), _mat_trim_lime)
		_box(gear_group, Vector3(0.0, ty, -0.02), Vector3(0.396, 0.024, 0.176), _mat_trim_silver)
	# Left-chest black leather radio pocket + mic loop
	_box(gear_group, Vector3(-0.10, 1.36, 0.072), Vector3(0.085, 0.13, 0.028), _mat_boot_black)

	# C. Spare cream/tan Nomex flash hood draped on right interior hook
	_box(gear_group, Vector3(0.285, 1.44, 0.05), Vector3(0.048, 0.016, 0.016), _mat_chrome)
	_box(gear_group, Vector3(0.265, 1.31, 0.05), Vector3(0.075, 0.24, 0.11), _mat_nomex)
	_box(gear_group, Vector3(0.265, 1.19, 0.05), Vector3(0.092, 0.085, 0.14), _mat_nomex)

	# D. Ready-to-step-into black rubber bunker boots + folded tan/gold turnout pants on lower boot tray
	for sx: float in [-0.11, 0.11]:
		# Boot sole + foot pointing +Z + upper rubber shaft
		_box(gear_group, Vector3(sx, 0.095, 0.045), Vector3(0.115, 0.042, 0.285), _mat_boot_black)
		_box(gear_group, Vector3(sx, 0.125, 0.145), Vector3(0.118, 0.048, 0.085), _mat_boot_yellow)  # steel-toe safety cap
		_cyl_y(gear_group, Vector3(sx, 0.245, -0.015), 0.058, 0.30, _mat_boot_black)
	# Folded/puddled turnout pants cuffed cleanly over boots ready to step into
	_box(gear_group, Vector3(0.0, 0.265, -0.015), Vector3(0.38, 0.22, 0.23), _mat_turnout_tan)
	_box(gear_group, Vector3(0.0, 0.395, -0.015), Vector3(0.41, 0.075, 0.25), _mat_turnout_tan)  # rolled waistband cuff
	# Reflective lime/silver triple-trim cuff band wrapped around folded turnout pants
	_box(gear_group, Vector3(0.0, 0.235, -0.015), Vector3(0.392, 0.062, 0.242), _mat_trim_lime)
	_box(gear_group, Vector3(0.0, 0.235, -0.015), Vector3(0.396, 0.022, 0.246), _mat_trim_silver)
	# Red elastic turnout suspenders draped neatly over pants rim
	for sx: float in [-0.14, 0.14]:
		_box(gear_group, Vector3(sx, 0.425, 0.095), Vector3(0.036, 0.09, 0.024), _mat_suspender_red)


func _apply_white_chief_helmet_material(helmet_root: Node) -> void:
	## Overrides ONLY the shell surface(s) of a Battalion Chief helmet instance to glossy white
	## without mutating any shared GLB material (preserving black brim trim, lime tetras & gold shield).
	for child in helmet_root.find_children("*", "MeshInstance3D", true, false):
		var mi := child as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			var is_shell := false
			if mat != null:
				var mname := mat.resource_name.to_lower()
				if "helmet_red" in mname or "helmet_yel" in mname or "shell" in mname:
					is_shell = true
				elif mat is BaseMaterial3D:
					var c := (mat as BaseMaterial3D).albedo_color
					if c.r > 0.45 and c.g < 0.22 and c.b < 0.22:
						is_shell = true
			if is_shell:
				mi.set_surface_override_material(s, _mat_helmet_white)


func _build_locker_bay_strip_light() -> void:
	## Subtle warm architectural overhead emissive LED light bar above the 5-locker bank
	## (ZERO extra OmniLights to preserve 60 FPS!).
	var bank_cx := TURNOUT_LOCKER_START_X + TURNOUT_LOCKER_STEP_X * float(TURNOUT_LOCKER_SPECS.size() - 1) * 0.5
	var bank_w := TURNOUT_LOCKER_STEP_X * float(TURNOUT_LOCKER_SPECS.size() - 1) + TURNOUT_LOCKER_W + 0.08
	var bar_y := FLOOR_Y + TURNOUT_LOCKER_H + 0.12
	var bar_z := NORTH_WALL_Z + 0.18

	var housing := BoxMesh.new()
	housing.size = Vector3(bank_w, 0.055, 0.12)
	housing.material = _mat_steel
	var h_mi := MeshInstance3D.new()
	h_mi.name = "TurnoutLockerBay_LightHousing"
	h_mi.mesh = housing
	h_mi.position = Vector3(bank_cx, _z0 + bar_y, bar_z)
	_configure(h_mi, LAYER_WORLD, VIS_END)
	h_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	turnout_lockers_root.add_child(h_mi)

	var diffuser := BoxMesh.new()
	diffuser.size = Vector3(bank_w - 0.10, 0.018, 0.075)
	diffuser.material = _mat_strip_glow
	var d_mi := MeshInstance3D.new()
	d_mi.name = "TurnoutLockerBay_WarmStripLED"
	d_mi.mesh = diffuser
	d_mi.position = Vector3(bank_cx, _z0 + bar_y - 0.030, bar_z + 0.012)
	_configure(d_mi, LAYER_WORLD, VIS_END)
	d_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	turnout_lockers_root.add_child(d_mi)


func _normalize_locker_role(role: String) -> String:
	var low := role.strip_edges().to_lower()
	if low.is_empty():
		return ""
	if _locker_by_role.has(low):
		return low
	if "driver" in low or "cole" in low or "engineer" in low:
		return "driver"
	if "officer" in low or "captain" in low or "capt" in low or "lindholm" in low:
		return "officer"
	if "nozzle" in low or "reyes" in low:
		return "nozzle"
	if "hydrant" in low or "brooks" in low:
		return "hydrant"
	if "chief" in low or "c4" in low or "battalion" in low or "vance" in low:
		return "chief_c4"
	return ""


func _populate_east_pier() -> void:
	var irons := _group(Vector3(EAST_PIER_X, 1.15, -7.10), -90.0)
	_married_irons(irons)
	var axe := _group(Vector3(EAST_PIER_X, 1.15, -7.72), -90.0)
	_mount_tool(axe, "pfr_fire_axe.glb", 0.0)


func _populate_south_wall() -> void:
	# Ladder on brackets above the Bay 1 turnout lockers
	_vis_end = LARGE_VIS_END
	_place("pfr_ground_ladder.glb", Vector3(-9.55, 2.95, SOUTH_WALL_Z), 180.0)
	_vis_end = VIS_END

	# Helmets on the locker tops, shields toward the apparatus. Locker centres match main.gd.
	var captains := [0, 5]
	for i: int in [0, 1, 3, 5, 6, 8]:
		var file := "pfr_helmet_captain.glb" if i in captains else "pfr_helmet_traditional.glb"
		var yaw := 180.0 + float((i * 7) % 5 - 2) * 7.0
		_place(file, Vector3(-14.6 + float(i) * 1.12, LOCKER_TOP_Y, -1.58), yaw)


func _populate_scba_bench() -> void:
	## Freestanding ready bench in the median, packs facing Bay 1.
	var c := Vector3(-2.90, FLOOR_Y, MEDIAN_Z)
	var w := 2.20
	var d := 0.64
	var top := 0.82
	_box(self, c + Vector3(0.0, top - 0.02, 0.0), Vector3(w, 0.04, d), _mat_top)
	_box(self, c + Vector3(0.0, 0.22, 0.0), Vector3(w - 0.10, 0.03, d - 0.08), _mat_steel)
	_box(self, c + Vector3(0.0, top - 0.09, d * 0.5 - 0.02), Vector3(w - 0.02, 0.10, 0.025), _mat_red)
	_box(self, c + Vector3(0.0, top - 0.09, -d * 0.5 + 0.02), Vector3(w - 0.02, 0.10, 0.025), _mat_red)
	_legs(c, w, d, top - 0.04)
	for i in range(4):
		_place("pfr_scba_airpack.glb", c + Vector3(-0.795 + float(i) * 0.53, top, -0.12))
	_solid(c + Vector3(0.0, 0.72, 0.0), Vector3(w, 1.44, d))


func _populate_hose_rack() -> void:
	## Three-shelf hose rack in the median, Bay 1 side.
	var c := Vector3(0.10, FLOOR_Y, MEDIAN_Z)
	var w := 1.42
	var d := 0.66
	var h := 1.66
	_vis_end = LARGE_VIS_END
	_legs(c, w, d, h)
	for sy: float in [0.22, 0.78, 1.34]:
		_box(self, c + Vector3(0.0, sy - 0.015, 0.0), Vector3(w - 0.04, 0.03, d - 0.02), _mat_steel)
		for s: float in [-1.0, 1.0]:
			_box(self, c + Vector3(0.0, sy - 0.02, s * (d * 0.5 - 0.015)), Vector3(w, 0.06, 0.03), _mat_red)
		_place("pfr_hose_stack.glb", c + Vector3(-0.02, sy, 0.0))
	_vis_end = VIS_END
	_solid(c + Vector3(0.0, h * 0.5, 0.0), Vector3(w, h, d))


func _populate_exhaust_drops() -> void:
	## Trolley tops meet the ceiling rails; nozzles turn west (-X) toward the tailpipes.
	## Bay 1's rail runs just north of the driving lane, so Engine 9 backs in alongside the hose, not through it.
	_vis_end = LARGE_VIS_END
	for p: Vector2 in [Vector2(-5.60, BAY1_RAIL_Z), Vector2(-5.40, BAY2_RAIL_Z)]:
		var drop := _place("pfr_plymovent_drop.glb", Vector3(p.x, 0.0, p.y))
		if drop:
			drop.position.y = _z0 + EXHAUST_RAIL_Y - _top_of(drop)
	_vis_end = VIS_END


# --- TOOL MOUNTS ----------------------------------------------------------------------------------

func _wall_tool(file: String, x: float, y: float) -> void:
	_mount_tool(_group(Vector3(x, y, NORTH_WALL_Z), 0.0), file, 0.0)


func _mount_tool(parent: Node3D, file: String, x: float) -> void:
	_place_local(parent, file, Vector3(x, 0.0, 0.055))
	for cy: float in [0.32, 0.70]:
		_clip(parent, Vector3(x, cy, 0.0))


func _married_irons(parent: Node3D) -> void:
	## Flathead axe + Halligan carried as one set, held by two straps.
	_place_local(parent, "pfr_fire_axe_flathead.glb", Vector3(-0.038, 0.0, 0.055))
	_place_local(parent, "pfr_halligan_bar.glb", Vector3(0.040, 0.08, 0.055))
	for cy: float in [0.34, 0.64]:
		_box(parent, Vector3(0.0, cy, 0.055), Vector3(0.125, 0.034, 0.046), _mat_steel)
		_box(parent, Vector3(0.0, cy, 0.016), Vector3(0.060, 0.060, 0.032), _mat_steel)


func _clip(parent: Node3D, pos: Vector3) -> void:
	## Spring clip: back plate plus two prongs. World-space parents pass Y relative to st9_z0.
	_box(parent, pos + Vector3(0.0, 0.0, 0.012), Vector3(0.070, 0.045, 0.024), _mat_steel)
	for s: float in [-1.0, 1.0]:
		_box(parent, pos + Vector3(s * 0.029, 0.0, 0.050), Vector3(0.008, 0.032, 0.060), _mat_steel)


# --- HELPERS --------------------------------------------------------------------------------------

func _make_materials() -> void:
	_mat_steel = StandardMaterial3D.new()
	_mat_steel.albedo_color = Color(0.20, 0.21, 0.23)
	_mat_steel.metallic = 0.7
	_mat_steel.roughness = 0.45
	_mat_chrome = StandardMaterial3D.new()
	_mat_chrome.albedo_color = Color(0.80, 0.82, 0.85)
	_mat_chrome.metallic = 0.92
	_mat_chrome.roughness = 0.22
	_mat_red = StandardMaterial3D.new()
	_mat_red.albedo_color = Color(0.62, 0.05, 0.06)
	_mat_red.roughness = 0.35
	_mat_locker_red = StandardMaterial3D.new()
	_mat_locker_red.albedo_color = Color(0.70, 0.05, 0.06)
	_mat_locker_red.metallic = 0.38
	_mat_locker_red.roughness = 0.30
	_mat_top = StandardMaterial3D.new()
	_mat_top.albedo_color = Color(0.66, 0.68, 0.70)
	_mat_top.metallic = 0.85
	_mat_top.roughness = 0.38
	_mat_turnout_tan = StandardMaterial3D.new()
	_mat_turnout_tan.albedo_color = Color(0.68, 0.56, 0.34)
	_mat_turnout_tan.roughness = 0.86
	_mat_trim_lime = StandardMaterial3D.new()
	_mat_trim_lime.albedo_color = Color(0.76, 0.95, 0.14)
	_mat_trim_lime.roughness = 0.38
	_mat_trim_lime.emission_enabled = true
	_mat_trim_lime.emission = Color(0.68, 0.88, 0.10)
	_mat_trim_lime.emission_energy_multiplier = 0.28
	_mat_trim_silver = StandardMaterial3D.new()
	_mat_trim_silver.albedo_color = Color(0.88, 0.90, 0.93)
	_mat_trim_silver.metallic = 0.72
	_mat_trim_silver.roughness = 0.20
	_mat_boot_black = StandardMaterial3D.new()
	_mat_boot_black.albedo_color = Color(0.08, 0.08, 0.09)
	_mat_boot_black.roughness = 0.54
	_mat_boot_yellow = StandardMaterial3D.new()
	_mat_boot_yellow.albedo_color = Color(0.92, 0.74, 0.08)
	_mat_boot_yellow.roughness = 0.42
	_mat_nomex = StandardMaterial3D.new()
	_mat_nomex.albedo_color = Color(0.87, 0.83, 0.72)
	_mat_nomex.roughness = 0.92
	_mat_nameplate = StandardMaterial3D.new()
	_mat_nameplate.albedo_color = Color(0.07, 0.08, 0.10)
	_mat_nameplate.metallic = 0.45
	_mat_nameplate.roughness = 0.35
	_mat_strip_glow = StandardMaterial3D.new()
	_mat_strip_glow.albedo_color = Color(1.0, 0.94, 0.82)
	_mat_strip_glow.roughness = 0.20
	_mat_strip_glow.emission_enabled = true
	_mat_strip_glow.emission = Color(1.0, 0.90, 0.72)
	_mat_strip_glow.emission_energy_multiplier = 2.4
	_mat_helmet_white = StandardMaterial3D.new()
	_mat_helmet_white.albedo_color = Color(0.95, 0.96, 0.98)
	_mat_helmet_white.metallic = 0.08
	_mat_helmet_white.roughness = 0.18
	_mat_suspender_red = StandardMaterial3D.new()
	_mat_suspender_red.albedo_color = Color(0.74, 0.08, 0.08)
	_mat_suspender_red.roughness = 0.78


func _instance(file: String) -> Node3D:
	var path := DIR + file
	var sc: PackedScene = null
	if ResourceLoader.exists(path):
		sc = load(path) as PackedScene
	if sc == null:
		push_warning("PFRStation9Gear: missing or un-imported asset " + path)
		return null
	return sc.instantiate() as Node3D


func _place(file: String, rel_pos: Vector3, yaw_deg: float = 0.0) -> Node3D:
	## rel_pos.y is relative to st9_z0.
	return _place_local(self, file, rel_pos + Vector3(0.0, _z0, 0.0), yaw_deg)


func _place_local(parent: Node3D, file: String, pos: Vector3, yaw_deg: float = 0.0) -> Node3D:
	var inst := _instance(file)
	if inst == null:
		return null
	inst.position = pos
	inst.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	_configure(inst, LAYER_WORLD, _vis_end)
	parent.add_child(inst)
	placed_count += 1
	return inst


func _group(rel_pos: Vector3, yaw_deg: float) -> Node3D:
	var g := Node3D.new()
	g.position = rel_pos + Vector3(0.0, _z0, 0.0)
	g.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	add_child(g)
	return g


func _configure(node: Node, layer_mask: int, vis_end: float, cast_sh: bool = false) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = layer_mask
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		if vis_end > 0.0:
			gi.visibility_range_end = vis_end
			gi.visibility_range_end_margin = VIS_MARGIN
	for c in node.get_children():
		_configure(c, layer_mask, vis_end, cast_sh)


func _box(parent: Node3D, pos: Vector3, size: Vector3, mat: Material) -> void:
	## Parented to self: pos.y is relative to st9_z0. Parented to a group: pos is local to it.
	var bm := BoxMesh.new()
	bm.size = size
	bm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = bm
	mi.position = pos + (Vector3(0.0, _z0, 0.0) if parent == self else Vector3.ZERO)
	_configure(mi, LAYER_WORLD, _vis_end)
	parent.add_child(mi)


func _cyl_y(parent: Node3D, pos: Vector3, radius: float, height: float, mat: Material) -> void:
	var cm := CylinderMesh.new()
	cm.top_radius = radius
	cm.bottom_radius = radius
	cm.height = height
	cm.radial_segments = 14
	cm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = cm
	mi.position = pos
	_configure(mi, LAYER_WORLD, VIS_END)
	parent.add_child(mi)


func _cyl_x(parent: Node3D, pos: Vector3, radius: float, length: float, mat: Material) -> void:
	var cm := CylinderMesh.new()
	cm.top_radius = radius
	cm.bottom_radius = radius
	cm.height = length
	cm.radial_segments = 12
	cm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = cm
	mi.position = pos
	mi.rotation_degrees = Vector3(0.0, 0.0, 90.0)
	_configure(mi, LAYER_WORLD, VIS_END)
	parent.add_child(mi)


static func _st_box(st: SurfaceTool, c: Vector3, s: Vector3) -> void:
	var hx := s.x * 0.5
	var hy := s.y * 0.5
	var hz := s.z * 0.5
	# +Z
	_st_quad(st, Vector3(0, 0, 1),
		c + Vector3(-hx, hy, hz), c + Vector3(hx, hy, hz),
		c + Vector3(hx, -hy, hz), c + Vector3(-hx, -hy, hz))
	# -Z
	_st_quad(st, Vector3(0, 0, -1),
		c + Vector3(hx, hy, -hz), c + Vector3(-hx, hy, -hz),
		c + Vector3(-hx, -hy, -hz), c + Vector3(hx, -hy, -hz))
	# +X
	_st_quad(st, Vector3(1, 0, 0),
		c + Vector3(hx, hy, hz), c + Vector3(hx, hy, -hz),
		c + Vector3(hx, -hy, -hz), c + Vector3(hx, -hy, hz))
	# -X
	_st_quad(st, Vector3(-1, 0, 0),
		c + Vector3(-hx, hy, -hz), c + Vector3(-hx, hy, hz),
		c + Vector3(-hx, -hy, hz), c + Vector3(-hx, -hy, -hz))
	# +Y
	_st_quad(st, Vector3(0, 1, 0),
		c + Vector3(-hx, hy, -hz), c + Vector3(hx, hy, -hz),
		c + Vector3(hx, hy, hz), c + Vector3(-hx, hy, hz))
	# -Y
	_st_quad(st, Vector3(0, -1, 0),
		c + Vector3(-hx, -hy, hz), c + Vector3(hx, -hy, hz),
		c + Vector3(hx, -hy, -hz), c + Vector3(-hx, -hy, -hz))


static func _st_quad(st: SurfaceTool, n: Vector3, v0: Vector3, v1: Vector3, v2: Vector3, v3: Vector3) -> void:
	st.set_normal(n)
	st.add_vertex(v0)
	st.set_normal(n)
	st.add_vertex(v1)
	st.set_normal(n)
	st.add_vertex(v2)
	st.set_normal(n)
	st.add_vertex(v0)
	st.set_normal(n)
	st.add_vertex(v2)
	st.set_normal(n)
	st.add_vertex(v3)


func _legs(c: Vector3, w: float, d: float, h: float) -> void:
	for sx: float in [-1.0, 1.0]:
		for sz: float in [-1.0, 1.0]:
			_box(self, c + Vector3(sx * (w * 0.5 - 0.025), h * 0.5, sz * (d * 0.5 - 0.025)), Vector3(0.05, h, 0.05), _mat_steel)


func _solid(rel_center: Vector3, size: Vector3) -> void:
	var bx := BoxShape3D.new()
	bx.size = size
	var cs := CollisionShape3D.new()
	cs.shape = bx
	cs.position = rel_center + Vector3(0.0, _z0, 0.0)
	_body.add_child(cs)


func _top_of(node: Node3D) -> float:
	## Highest local Y of an instanced model, relative to its own origin.
	var top := 0.0
	for n in node.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		var xf := Transform3D.IDENTITY
		var cur: Node = mi
		while cur != node and cur is Node3D:
			xf = (cur as Node3D).transform * xf
			cur = cur.get_parent()
		top = maxf(top, (xf * mi.get_aabb()).end.y)
	if node is MeshInstance3D:
		top = maxf(top, (node as MeshInstance3D).get_aabb().end.y)
	return top
