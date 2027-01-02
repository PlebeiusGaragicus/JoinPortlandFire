class_name VictimSearchAndRescue
extends Node3D
## V13-A3 / VES & WALL-SEARCH VICTIM RESCUE
##   - 1-2 civilians placed realistically inside interior rooms (near bedroom doors, beneath interior windows
##     for VES, closet alcoves, or hallways), strictly inside interior walls and grounded on real floors.
##   - Exposes accurate 36.8°C human body thermal signatures for FLIR K65 detection through zero-vis smoke.
##   - Tracks physiological COHb (%) & smoke/thermal exposure decay driven by live compartment smoke layer,
##     O2 depletion, and heat so rapid Primary Search, VES, and fire knockdown genuinely save lives.
##   - Smooth shoulder / crouched low-profile carry through narrow interior doorways and down stairs straight
##     to AMR Medic 309 triage transfer!
## Cost: 1 draw call per victim + 1 for the ring. No shadows, lights, particles or imported audio.
##
## WIRING (main.gd): setup() once; spawn_victims_for_fire() after ignite_structure_at(); every frame
##   update_rescue(player.global_position, player.get_victim_carry_anchor(), delta); clear_victims() with the incident.

signal victim_located(victim_name: String, pos: Vector3)
signal victim_picked_up(victim_name: String)
signal victim_rescued(victim_name: String, remaining: int)
signal all_victims_rescued(address: String, count: int)
signal victim_condition_changed(victim_name: String, clinical_status: String, cohb_pct: float)
signal victim_handed_off_to_amr(victim_name: String, vitals: Dictionary)
signal oriented_search_cue_changed(search_side: String, cue_text: String)

const PED_GLB := "res://assets_v4/anim_pedestrian_casual.glb"
const MAX_VICTIMS: int = 2
const PICKUP_RANGE_M: float = 2.85
const TRIAGE_RANGE_M: float = 3.8
const LOCATE_RANGE_M: float = 4.6
const LOCATE_RANGE_UPRIGHT_SMOKE_M: float = 1.75 # Blind upper smoke layer: upright rescuer must almost touch victim
const LOCATE_RANGE_CROUCH_BELOW_NP_M: float = 5.8 # Crouched below neutral plane: clear lower air opens search visibility
const LOCATE_RANGE_TIC_M: float = 12.0           # FLIR K65 thermal camera spots 36.8°C victims through zero-vis smoke
const LOCATE_TIC_CONE_DOT: float = 0.55          # ~56 deg half-angle FLIR viewfinder cone
const NEUTRAL_PLANE_CLEARANCE_M: float = 0.08
const HEARING_RANGE_M: float = 14.5
const LEVEL_TOLERANCE_M: float = 2.3             # a player on the roof or upstairs is not beside the victim
const WALL_MARGIN_M: float = 0.45
const FURNITURE_MARGIN_M: float = 0.06
const SURVIVAL_SEC: float = 210.0                # fallback survival scale in flashover heat
const BODY_TEMP_C: float = 36.8                  # Accurate live human thermal signature for FLIR K65
const ARREST_MIN_TEMP_C: float = 34.4            # Warm body cools slowly after arrest; stays visible on FLIR
const COHB_BASELINE_PCT: float = 2.5             # Mild smoke inhalation upon engine arrival
const COHB_ARREST_PCT: float = 55.0              # Lethal carboxyhemoglobin threshold (~55% COHb)
const UNCONSCIOUS_COHB_PCT: float = 35.0
const UNCONSCIOUS_HEALTH_THRESH: float = 35.0
const VICTIM_WEIGHT_MIN_KG: float = 64.0         # Realistic adult drag weight range (kg)
const VICTIM_WEIGHT_MAX_KG: float = 88.0
const DRAG_SPEED_MULT_CONSCIOUS: float = 0.86    # Additional speed factor over PlayerController.VICTIM_SPEED_SCALE
const DRAG_SPEED_MULT_UNCONSCIOUS: float = 0.66  # Dead-weight unconscious drag slows rescuer realistically
const DRAG_CROUCH_MULT_UNCONSCIOUS: float = 0.72
const LIFT_SEC: float = 0.58
const DRAW_DIST: float = 140.0
const MAT_THICK: float = 0.03
const GRID_M: float = 0.25
const WALKER_RADIUS_M: float = 0.28
const GROUND_MASK: int = 1
const WALL_MASK: int = 2
const SOLID_MASK: int = 2 | 4 | 16
const AUDIO_RATE: int = 16000
const FLAT_PARTS: Array[String] = ["rug", "rug_small", "runner", "WoodTrim", "WallArt", "Curtains"]
const BEDROOM_PARTS: Array[String] = ["Beds", "Nightstands", "Dressers"]

const NAMES: Array[String] = ["Rosa Delgado", "Walter Nygaard", "June Whitaker", "Theo Lindqvist", "Priya Raman", "Hank Morrow", "Alma Reyes", "Silas Boone"]
const OUTFITS: Array[Dictionary] = [
	{"Jacket": Color(0.42, 0.50, 0.60), "Trim": Color(0.36, 0.43, 0.52), "Pants": Color(0.30, 0.33, 0.40), "Hair": Color(0.20, 0.13, 0.08),
		"Skin": Color(0.72, 0.53, 0.43), "Eye": Color(0.60, 0.43, 0.35), "Shoes": Color(0.62, 0.60, 0.56), "Sole": Color(0.56, 0.54, 0.50)},
	{"Jacket": Color(0.58, 0.34, 0.32), "Trim": Color(0.66, 0.60, 0.54), "Pants": Color(0.46, 0.44, 0.42), "Hair": Color(0.34, 0.31, 0.29),
		"Skin": Color(0.52, 0.36, 0.27), "Eye": Color(0.43, 0.29, 0.21), "Shoes": Color(0.30, 0.34, 0.42), "Sole": Color(0.27, 0.30, 0.37)},
]

## Limb rotations of the pedestrian rig (stands along +Y, faces -Z). Every lying pose ends with the head toward +Z.
const POSES: Dictionary = {
	"prone": {"Arm_R": Vector3(-0.15, 0.0, 2.45), "Forearm_R": Vector3(0.0, 0.0, 0.45), "Arm_L": Vector3(0.15, 0.0, -0.42), "Forearm_L": Vector3(0.0, 0.0, -0.30),
		"Leg_L": Vector3(-0.06, 0.0, -0.08), "Shin_L": Vector3(-0.05, 0.0, 0.0), "Leg_R": Vector3(-0.06, 0.0, 0.42), "Shin_R": Vector3(-0.05, 0.0, -0.34),
		"Head": Vector3(0.0, 1.10, 0.0)},
	"supine": {"Arm_L": Vector3(-0.12, 0.0, -0.95), "Forearm_L": Vector3(0.0, 0.0, -0.55), "Arm_R": Vector3(0.10, 0.0, 0.20), "Forearm_R": Vector3(0.55, 0.0, -0.45),
		"Leg_L": Vector3(-0.04, 0.0, -0.20), "Leg_R": Vector3(0.10, 0.0, 0.16), "Shin_R": Vector3(-0.22, 0.0, 0.0), "Head": Vector3(0.0, 0.55, 0.0)},
	# Limp over a shoulder. Legs are relative to the pelvis, arms and head to the ribcage, which hangs DRAPE_CHEST further over
	"drape": {"Arm_L": Vector3(2.52, 0.0, 0.05), "Arm_R": Vector3(2.72, 0.0, -0.04), "Forearm_L": Vector3(0.58, 0.0, 0.0), "Forearm_R": Vector3(0.50, 0.0, 0.0),
		"Leg_L": Vector3(1.38, 0.0, 0.02), "Leg_R": Vector3(1.47, 0.0, -0.02), "Shin_L": Vector3(-0.58, 0.0, 0.0), "Shin_R": Vector3(-0.72, 0.0, 0.0),
		"Head": Vector3(0.30, 0.22, 0.0)},
	"recovery": {"Arm_R": Vector3(1.45, 0.24, 0.0), "Forearm_R": Vector3(0.35, 0.0, 0.0), "Arm_L": Vector3(1.05, 0.0, 0.10), "Forearm_L": Vector3(1.60, 0.0, 0.0),
		"Leg_R": Vector3(0.12, 0.0, 0.0), "Shin_R": Vector3(-0.20, 0.0, 0.0), "Leg_L": Vector3(1.15, -0.38, 0.0), "Shin_L": Vector3(-1.25, 0.0, 0.0)},
}
## Shoulder carry: the pelvis lies across the top of the shoulder, the trunk bends over it and the chest hangs down the back.
const DRAPE_PELVIS := Vector3(1.47, 0.16, -0.12)     # pitch, yaw (head end outward), roll of the pelvis
const DRAPE_CHEST := Vector3(-1.38, 0.0, 0.20)       # how much further the ribcage hangs: fold, twist, outward lean
const DRAPE_BEND := Vector2(0.94, 1.16)              # the stretch of trunk that bends, rig heights
const DRAPE_BELLY := Vector3(0.0, 1.02, -0.118)      # point of the belly that rests on the shoulder ...
const DRAPE_SEAT := Vector3(0.060, -0.060, 0.01)     # ... and where that is from the carry anchor
const DRAPE_SQUASH := 0.80                           # a belly under its own weight is flatter
## Order of the points in a heat signature's "joints".
const JOINTS: Array = [["Head", Vector3(0.0, 0.12, 0.0)], ["", Vector3(0.0, 1.38, 0.0)], ["", Vector3(0.0, 0.92, 0.0)],
	["Arm_L", Vector3.ZERO], ["Forearm_L", Vector3.ZERO], ["Forearm_L", Vector3(0.0, -0.28, 0.0)],
	["Arm_R", Vector3.ZERO], ["Forearm_R", Vector3.ZERO], ["Forearm_R", Vector3(0.0, -0.28, 0.0)],
	["Leg_L", Vector3.ZERO], ["Shin_L", Vector3.ZERO], ["Shin_L", Vector3(0.0, -0.42, 0.0)],
	["Leg_R", Vector3.ZERO], ["Shin_R", Vector3.ZERO], ["Shin_R", Vector3(0.0, -0.42, 0.0)]]

const RING_SHADER := """
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
void fragment() {
	float breathe = 0.78 + 0.22 * sin(TIME * 2.6);
	float rise = 0.80 + 0.20 * sin(TIME * 3.4 - UV.y * 9.0);
	ALBEDO = vec3(0.05, 0.95, 0.46) * (1.15 + 0.55 * breathe);
	ALPHA = COLOR.a * breathe * rise;
}
"""

var world_data: WorldData = null
var fire_engine: Node = null
var audio_manager: Node = null
var carrier: Node3D = null                       # see set_carrier()

var _victims: Array[Dictionary] = []
var _carried: int = -1
var _address: String = ""
var _triage: Transform3D = Transform3D.IDENTITY
var _ring: MeshInstance3D = null
var _nodes: Array[MeshInstance3D] = []
var _poses: Array[Dictionary] = []               # per outfit: pose name -> {"mesh", "joints"}
var _voice: AudioStreamPlayer3D = null
var _sounds: Array[AudioStreamWAV] = []
var _rng := RandomNumberGenerator.new()
var _spawn_serial: int = 0
var _call_wait: float = 3.0
var _heat_poll: float = 0.0
var _heat_rate: float = 0.0                      # 1 = flashover heat, 0 = safe
var _co_uptake_rate: float = 0.0                 # % COHb gained per second at floor level
var _lift: float = 1.0
var _lift_from: Transform3D = Transform3D.IDENTITY
var _sway: float = 0.0                           # phase, runs with the ground covered
var _sway_w: float = 0.0                         # 0 standing still .. 1 walking
var _sway_speed: float = 0.0
var _sway_at: Vector2 = Vector2.INF
var _carry_y_smooth: float = INF                 # vertical stair-descent smoothing while carrying
var _doorway_tuck: float = 0.0                   # 0 open room .. 1 tucked cleanly through narrow doorway/stairs
var _carry_crouch_w: float = 0.0                 # 0 upright shoulder carry .. 1 low-profile crouch drag/carry

# Low-profile smoke visibility, oriented right/left-hand search, drag weight & AMR handoff state
var _smoke_fill: float = 0.0
var _neutral_plane_world_y: float = INF
var _compartment_o2: float = 0.209
var _oriented_search_side: String = ""           # "left" | "right" | ""
var _oriented_search_cue: String = ""
var _last_emitted_search_cue: String = ""
var _oriented_poll_t: float = 0.0
var _saved_walk_speed: float = -1.0
var _saved_crouch_speed: float = -1.0
var _speed_override_active: bool = false
var _tactile_ref: Node = null
var _tic_ref: Node = null
var _crewmates_ref: Node = null


# =============================================================================
# SETUP
# =============================================================================

func setup(wd: WorldData, fire_eng: Node, audio_mgr: Node = null) -> void:
	name = "VictimSearchAndRescue"
	world_data = wd
	fire_engine = fire_eng
	audio_manager = audio_mgr
	process_priority = 100                       # after the player has moved
	if _ring == null:
		_build_bodies()
		_build_ring()
		_build_voice()


func _exit_tree() -> void:
	_restore_carrier_drag_speed()


func _build_bodies() -> void:
	var rig: Node3D = null
	if ResourceLoader.exists(PED_GLB):
		var ps := load(PED_GLB) as PackedScene
		if ps != null:
			rig = ps.instantiate() as Node3D
	if rig == null:
		rig = _plain_rig()
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	mat.vertex_color_is_srgb = true
	mat.roughness = 0.86
	for i in range(MAX_VICTIMS):
		var parts: Array[Dictionary] = []
		_collect_parts(rig, rig, "Hair_Long" if i == 0 else "Hair_Short", parts)
		var indices := PackedInt32Array()
		var base := 0
		for p in parts:
			for k: int in p["index"]:
				indices.append(base + k)
			base += (p["verts"] as PackedVector3Array).size()
		var set_of := {}
		for pose: String in ["prone" if i == 0 else "supine", "drape", "recovery"]:
			set_of["found" if pose in ["prone", "supine"] else pose] = _bake(rig, parts, indices, pose, OUTFITS[i])
		_poses.append(set_of)
		var mi := MeshInstance3D.new()
		mi.name = "Victim%d" % (i + 1)
		mi.mesh = set_of["found"]["mesh"]
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = DRAW_DIST
		mi.visible = false
		mi.set_meta("thermal_temp_c", BODY_TEMP_C)
		mi.set_meta("thermal_kind", "victim")
		add_child(mi)
		_nodes.append(mi)
	rig.free()


func _collect_parts(rig: Node, n: Node, hair: String, out: Array[Dictionary]) -> void:
	if n.name == &"Backpack" or n.name == &"Beanie" or (String(n.name).begins_with("Hair_") and String(n.name) != hair):
		return
	var mi := n as MeshInstance3D
	if mi != null and mi.mesh != null:
		for s in range(mi.mesh.get_surface_count()):
			var arr := mi.mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var index := PackedInt32Array()
			if arr[Mesh.ARRAY_INDEX] != null:
				index = arr[Mesh.ARRAY_INDEX]
			else:
				index = PackedInt32Array(range(verts.size()))
			var mat := mi.get_active_material(s)
			out.append({"node": mi, "verts": verts, "normals": arr[Mesh.ARRAY_NORMAL], "index": index, "mat": mat.resource_name if mat != null else "Jacket"})
	for c in n.get_children():
		_collect_parts(rig, c, hair, out)


static func _in_rig(rig: Node, n: Node3D) -> Transform3D:
	var xf := Transform3D.IDENTITY
	var at: Node = n
	while at != null and at != rig:
		if at is Node3D:
			xf = (at as Node3D).transform * xf
		at = at.get_parent()
	return xf


func _bake(rig: Node3D, parts: Array[Dictionary], indices: PackedInt32Array, pose: String, tints: Dictionary) -> Dictionary:
	var limbs: Dictionary = {}
	for limb: String in ["Arm_L", "Arm_R", "Forearm_L", "Forearm_R", "Leg_L", "Leg_R", "Shin_L", "Shin_R", "Head"]:
		var n := rig.find_child(limb, true, false) as Node3D
		if n != null:
			n.rotation = (POSES[pose] as Dictionary).get(limb, Vector3.ZERO)
			limbs[limb] = n
	var root := Transform3D.IDENTITY
	match pose:
		"prone":
			root.basis = Basis(Vector3.UP, PI) * Basis(Vector3.RIGHT, -PI * 0.5)
		"supine":
			root.basis = Basis(Vector3.RIGHT, PI * 0.5)
		"recovery":
			root.basis = Basis(Vector3.BACK, -PI * 0.5) * Basis(Vector3.RIGHT, PI * 0.5)
		"drape":
			# Belly on the rescuer's shoulder (the origin), head down the back, legs down the chest
			root.basis = Basis(Vector3.UP, DRAPE_PELVIS.y) * Basis(Vector3.BACK, DRAPE_PELVIS.z) * Basis(Vector3.RIGHT, DRAPE_PELVIS.x) * Basis(Vector3.UP, PI)
			var belly := _fold(DRAPE_BELLY)
			root.origin = DRAPE_SEAT - root.basis * (belly * DRAPE_BELLY)
	var verts := PackedVector3Array()
	var normals := PackedVector3Array()
	var colors := PackedColorArray()
	for p in parts:
		var xf := root * _hang(rig, p["node"], pose) * _in_rig(rig, p["node"])
		var own: PackedVector3Array = p["verts"]
		var own_n: PackedVector3Array = p["normals"]
		if pose == "drape" and (p["node"] as Node).name == &"Body":
			own = own.duplicate()
			own_n = own_n.duplicate()
			for k in range(own.size()):
				var bend := _fold(own[k])
				own[k] = bend * own[k]
				own_n[k] = (bend.basis.inverse().transposed() * own_n[k]).normalized()
		own = xf * own
		verts.append_array(own)
		normals.append_array(Transform3D(xf.basis.orthonormalized(), Vector3.ZERO) * own_n)
		var tint := PackedColorArray()
		tint.resize(own.size())
		tint.fill(tints.get(p["mat"], tints["Jacket"]))
		colors.append_array(tint)
	var shift := Transform3D.IDENTITY
	if pose != "drape":
		var lo := Vector3.INF
		var hi := -Vector3.INF
		for v in verts:
			lo = lo.min(v)
			hi = hi.max(v)
		shift.origin = Vector3(-0.5 * (lo.x + hi.x), -lo.y + (MAT_THICK if pose == "recovery" else 0.0), -0.5 * (lo.z + hi.z))
		verts = shift * verts
	var idx := indices.duplicate()
	if pose == "recovery":
		_append_box(verts, normals, colors, idx, Vector3(0.0, MAT_THICK * 0.5, 0.0), Vector3(1.05, MAT_THICK, 2.05), Color(0.10, 0.50, 0.30))
		for s: float in [-1.0, 1.0]:
			_append_box(verts, normals, colors, idx, Vector3(s * 0.49, MAT_THICK * 0.5 + 0.002, 0.0), Vector3(0.05, MAT_THICK, 2.05), Color(0.90, 0.92, 0.88))
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = normals
	arr[Mesh.ARRAY_COLOR] = colors
	arr[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	var joints := PackedVector3Array()
	for j: Array in JOINTS:
		var at := root
		if limbs.has(j[0]):
			at = root * _hang(rig, limbs[j[0]], pose) * _in_rig(rig, limbs[j[0]])
		elif pose == "drape":
			at = root * _fold(j[1])
		joints.append(shift * (at * (j[1] as Vector3)))
	return {"mesh": mesh, "joints": joints}


## Where the folded trunk takes a point of the upright one (rig space). Identity below the waist.
static func _fold(p: Vector3) -> Transform3D:
	const STEPS := 12
	var whole := Basis.from_euler(DRAPE_CHEST).get_rotation_quaternion()
	var span := DRAPE_BEND.y - DRAPE_BEND.x
	var u := clampf((p.y - DRAPE_BEND.x) / span, 0.0, 1.0)
	var spine := Vector3(0.0, DRAPE_BEND.x, 0.0)
	for i in range(STEPS):                        # Along the bent spine, a slice at a time
		spine += Quaternion.IDENTITY.slerp(whole, smoothstep(0.0, 1.0, u * (i + 0.5) / STEPS)) * Vector3(0.0, u * span / STEPS, 0.0)
	var flat := lerpf(1.0, DRAPE_SQUASH, smoothstep(0.84, 0.96, p.y) * (1.0 - smoothstep(1.10, 1.28, p.y)))
	var b := Basis(Quaternion.IDENTITY.slerp(whole, smoothstep(0.0, 1.0, u))) * Basis.from_scale(Vector3(1.0, 1.0, flat))
	if u <= 0.0:
		return Transform3D(Basis.from_scale(Vector3(1.0, 1.0, flat)), Vector3.ZERO)
	return Transform3D(b, spine - b * Vector3(0.0, minf(p.y, DRAPE_BEND.y), 0.0))


## Arms and head go with the ribcage, legs stay with the pelvis.
static func _hang(rig: Node, n: Node, pose: String) -> Transform3D:
	if pose != "drape":
		return Transform3D.IDENTITY
	var at := n
	while at != null and at != rig:
		if at.name in [&"Arm_L", &"Arm_R", &"Head"]:
			return _fold(Vector3(0.0, 1.40, 0.0))
		at = at.get_parent()
	return Transform3D.IDENTITY


static func _append_box(verts: PackedVector3Array, normals: PackedVector3Array, colors: PackedColorArray, idx: PackedInt32Array, at: Vector3, size: Vector3, col: Color) -> void:
	var bm := BoxMesh.new()
	bm.size = size
	var arr := bm.get_mesh_arrays()
	var base := verts.size()
	verts.append_array(Transform3D(Basis.IDENTITY, at) * (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array))
	normals.append_array(arr[Mesh.ARRAY_NORMAL])
	for i in range(verts.size() - base):
		colors.append(col)
	for k: int in arr[Mesh.ARRAY_INDEX]:
		idx.append(base + k)


## Same joints as the pedestrian model, for projects where it is not imported.
static func _plain_rig() -> Node3D:
	var rig := Node3D.new()
	# [name, parent, pivot, radius, length, mesh centre, material name]
	for p: Array in [
			["Body", "", Vector3.ZERO, 0.17, 0.66, Vector3(0.0, 1.16, 0.0), "Jacket"],
			["Head", "", Vector3(0.0, 1.47, 0.0), 0.10, 0.27, Vector3(0.0, 0.13, 0.0), "Skin"],
			["Arm_L", "", Vector3(-0.205, 1.40, 0.0), 0.05, 0.34, Vector3(0.0, -0.14, 0.0), "Jacket"],
			["Arm_R", "", Vector3(0.205, 1.40, 0.0), 0.05, 0.34, Vector3(0.0, -0.14, 0.0), "Jacket"],
			["Forearm_L", "Arm_L", Vector3(0.0, -0.275, 0.0), 0.04, 0.34, Vector3(0.0, -0.15, 0.0), "Skin"],
			["Forearm_R", "Arm_R", Vector3(0.0, -0.275, 0.0), 0.04, 0.34, Vector3(0.0, -0.15, 0.0), "Skin"],
			["Leg_L", "", Vector3(-0.09, 0.88, 0.0), 0.075, 0.50, Vector3(0.0, -0.21, 0.0), "Pants"],
			["Leg_R", "", Vector3(0.09, 0.88, 0.0), 0.075, 0.50, Vector3(0.0, -0.21, 0.0), "Pants"],
			["Shin_L", "Leg_L", Vector3(0.0, -0.42, 0.0), 0.06, 0.46, Vector3(0.0, -0.20, 0.0), "Pants"],
			["Shin_R", "Leg_R", Vector3(0.0, -0.42, 0.0), 0.06, 0.46, Vector3(0.0, -0.20, 0.0), "Pants"]]:
		var limb := Node3D.new()
		limb.name = p[0]
		limb.position = p[2]
		var cap := CapsuleMesh.new()
		cap.radius = p[3]
		cap.height = p[4]
		cap.radial_segments = 12
		cap.rings = 4
		var mat := StandardMaterial3D.new()
		mat.resource_name = p[6]
		var mi := MeshInstance3D.new()
		mi.mesh = cap
		mi.position = p[5]
		mi.material_override = mat
		limb.add_child(mi)
		(rig if str(p[1]) == "" else rig.find_child(str(p[1]), true, false)).add_child(limb)
	return rig


func _build_ring() -> void:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	# Ground halo with soft edges, plus a subtle waist-high beacon so the rescuer & victim stay crisp: [r0, y0, a0, r1, y1, a1]
	for band: Array in [[1.20, 0.05, 0.0, 1.50, 0.05, 0.85], [1.50, 0.05, 0.85, 1.72, 0.05, 0.85], [1.72, 0.05, 0.85, 2.00, 0.05, 0.0],
			[1.62, 0.04, 0.22, 1.62, 0.48, 0.07], [1.62, 0.48, 0.07, 1.62, 1.08, 0.0]]:
		for i in range(48):
			var a := TAU * float(i) / 48.0
			var b := TAU * float(i + 1) / 48.0
			for c: Array in [[a, 0], [b, 0], [b, 1], [a, 0], [b, 1], [a, 1]]:
				var o: int = int(c[1]) * 3
				st.set_color(Color(1.0, 1.0, 1.0, band[o + 2]))
				st.set_uv(Vector2(float(c[0]) / TAU, band[o + 1]))
				st.add_vertex(Vector3(cos(c[0]) * band[o], band[o + 1], sin(c[0]) * band[o]))
	# Medical cross in the middle
	for r: Rect2 in [Rect2(-0.17, -0.55, 0.34, 1.10), Rect2(-0.55, -0.17, 0.38, 0.34), Rect2(0.17, -0.17, 0.38, 0.34)]:
		for q: Vector2 in [r.position, Vector2(r.end.x, r.position.y), r.end, r.position, r.end, Vector2(r.position.x, r.end.y)]:
			st.set_color(Color(1.0, 1.0, 1.0, 0.70))
			st.set_uv(Vector2.ZERO)
			st.add_vertex(Vector3(q.x, 0.05, q.y))
	var shader := Shader.new()
	shader.code = RING_SHADER
	var mat := ShaderMaterial.new()
	mat.shader = shader
	_ring = MeshInstance3D.new()
	_ring.name = "EMSTriageZone"
	_ring.mesh = st.commit()
	_ring.material_override = mat
	_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_ring.visible = false
	add_child(_ring)


# =============================================================================
# SPAWNING (REALISTIC INTERIOR ROOM ANCHORS, ZERO FLOATING, ZERO EXTERIOR CLIP)
# =============================================================================

func spawn_victims_for_fire(building_pos: Vector3, address: String, count: int = 2) -> Array[Dictionary]:
	## Call after FirePropagationEngine.ignite_structure_at(). Returns [] when nothing is burning near building_pos.
	clear_victims()
	var info := _compartment()
	if _ring == null or not bool(info.get("active", false)):
		push_warning("VictimSearchAndRescue: no active structure fire to place victims in")
		return []
	var frame: Transform3D = info["frame"]
	if Vector2(frame.origin.x - building_pos.x, frame.origin.z - building_pos.z).length() > 60.0:
		push_warning("VictimSearchAndRescue: the active fire is not at the requested building")
		return []
	_address = address if not address.is_empty() else str(info["address"])
	_spawn_serial += 1
	_rng.seed = hash(_address) + _spawn_serial * 7919
	_call_wait = _rng.randf_range(2.0, 4.0)
	_heat_poll = 0.0

	var rooms := _read_floorplan(info)
	var first_name := _rng.randi() % NAMES.size()
	for i in range(clampi(count, 1, MAX_VICTIMS)):
		var found: Dictionary = _poses[i]["found"]
		var picked: Variant = _find_floor_spot(info, rooms, (found["mesh"] as Mesh).get_aabb().size)
		if picked == null:
			break                                    # a studio with no clean floor left for a second person
		var xf: Transform3D = picked["xf"]
		var room_hint: String = str(picked["room_hint"])
		var node := _nodes[i]
		node.mesh = found["mesh"]
		node.set_meta("thermal_temp_c", BODY_TEMP_C)
		_place(node, xf)
		node.visible = true
		var init_cohb := COHB_BASELINE_PCT + _rng.randf_range(0.0, 2.2)
		var weight_kg := snappedf(_rng.randf_range(VICTIM_WEIGHT_MIN_KG, VICTIM_WEIGHT_MAX_KG), 1.0)
		var init_spo2 := _compute_spo2_pct(init_cohb, 0.209, 100.0)
		var init_unconscious := _is_victim_unconscious(init_cohb, 100.0)
		_victims.append({
			"name": NAMES[(first_name + i * 3) % NAMES.size()], "slot": i, "pos": xf.origin, "xf": xf, "node": node,
			"joints": xf * (found["joints"] as PackedVector3Array), "health": 100.0,
			"cohb_pct": init_cohb, "spo2_pct": init_spo2, "thermal_dose": 0.0, "temp_c": BODY_TEMP_C,
			"weight_kg": weight_kg, "unconscious": init_unconscious,
			"co_exposure_status": _co_exposure_label(init_cohb),
			"smoke_inhalation_status": _smoke_inhalation_label(init_cohb, 0.0, 100.0),
			"airway_status": _airway_status_label(init_cohb, 0.0, 100.0),
			"consciousness": _consciousness_label(init_cohb, 100.0),
			"heart_rate_bpm": _heart_rate_for(init_cohb, 100.0),
			"resp_rate_rpm": _resp_rate_for(init_cohb, 100.0),
			"clinical_status": _clinical_status_for(init_cohb, 100.0, false),
			"room_hint": room_hint, "spotted_via": "", "saved_alive": false,
			"located": false, "carried": false, "rescued": false,
		})
	_triage = _find_triage_spot(info)
	_place(_ring, _triage)
	return get_victims()


func clear_victims() -> void:
	_restore_carrier_drag_speed()
	_victims.clear()
	_carried = -1
	_address = ""
	_heat_rate = 0.0
	_co_uptake_rate = 0.0
	_smoke_fill = 0.0
	_neutral_plane_world_y = INF
	_compartment_o2 = 0.209
	_oriented_search_side = ""
	_oriented_search_cue = ""
	_last_emitted_search_cue = ""
	_lift = 1.0
	_carry_y_smooth = INF
	_doorway_tuck = 0.0
	_carry_crouch_w = 0.0
	for n in _nodes:
		n.visible = false
	if _ring != null:
		_ring.visible = false
	if _voice != null:
		_voice.stop()


func _compartment() -> Dictionary:
	if fire_engine == null or not is_instance_valid(fire_engine) or not fire_engine.has_method("get_active_compartment_info"):
		return {}
	return fire_engine.call("get_active_compartment_info")


static func _place(n: Node3D, xf: Transform3D) -> void:
	if n.is_inside_tree():
		n.global_transform = xf
	else:
		n.transform = xf


## Reads furnished interior obstacles, walkable interior bounds, flood-fill reachability from the entry door,
## and realistic fire-victim room anchors (bedroom doors, windows/curtains, closets, and hallways).
func _read_floorplan(info: Dictionary) -> Dictionary:
	var out := {
		"solid": [] as Array[Rect2],
		"walls": [] as Array[Rect2],
		"reach": {},
		"walk_rect": Rect2(),
		"anchors": [] as Array[Dictionary],
	}
	var host := get_parent().get_node_or_null("DetailedBuildingInteriors") as DetailedBuildingInteriors if get_parent() != null else null
	if host == null:
		return out
	var frame: Transform3D = info["frame"]
	var half: Vector2 = info["half"]
	var it: DetailedBuildingInteriors.Interior = null
	for cand in host.interiors:
		if absf(cand.center.x - frame.origin.x) + absf(cand.center.z - frame.origin.z) > 90.0:
			continue
		var p := cand.frame.affine_inverse() * frame.origin
		if cand.walk.has_point(Vector2(p.x, p.z)) and (it == null or cand.walk.get_area() < it.walk.get_area()):
			it = cand
	if it == null:
		return out
	var to_room := frame.affine_inverse() * it.frame
	var room := Rect2(-half, half * 2.0)
	var mapped_walk := _map_rect(to_room, it.walk).intersection(room)
	if mapped_walk.has_area():
		out["walk_rect"] = mapped_walk

	var anchors: Array[Dictionary] = out["anchors"]
	for f in it.footprints:
		var part := str(f["part"])
		if absf(float(f["y"]) - float(info["floor_y"])) > 0.6:
			continue
		var r := _map_rect(to_room, f["rect"])
		if not r.intersects(room):
			continue
		# Interior window curtains -> realistic VES target right below the window sill
		if part == "Curtains":
			var c_pt := r.get_center()
			var inward := (-c_pt).normalized() if c_pt.length() > 0.2 else Vector2.ZERO
			anchors.append({"pos": c_pt + inward * 0.72, "zone": "Beneath Window (VES)", "bonus": 3.4})
			continue
		if part in FLAT_PARTS or float(f.get("y0", 0.0)) > 1.0:
			continue
		(out["solid"] as Array[Rect2]).append(r)
		if part == "DrywallWalls" or part == "StairSteps":
			(out["walls"] as Array[Rect2]).append(r)
			if part == "DrywallWalls":
				# Endpoints of interior drywall partitions mark real bedroom doors & closet alcoves
				var len_x := r.size.x
				var len_y := r.size.y
				if len_x >= len_y:
					anchors.append({"pos": Vector2(r.position.x - 0.55, r.get_center().y), "zone": "Near Bedroom Door", "bonus": 3.8})
					anchors.append({"pos": Vector2(r.end.x + 0.55, r.get_center().y), "zone": "Interior Hallway", "bonus": 3.2})
				else:
					anchors.append({"pos": Vector2(r.get_center().x, r.position.y - 0.55), "zone": "Near Bedroom Door", "bonus": 3.8})
					anchors.append({"pos": Vector2(r.get_center().x, r.end.y + 0.55), "zone": "Interior Hallway", "bonus": 3.2})
		elif part in BEDROOM_PARTS:
			var center_p := r.get_center()
			var inward_b := (-center_p).normalized() if center_p.length() > 0.25 else Vector2(1.0, 0.0)
			var offset_m := maxf(r.size.x, r.size.y) * 0.5 + 0.55
			var zone_s := "Bedroom Floor" if part == "Beds" else "Closet / Bedroom Alcove"
			anchors.append({"pos": center_p + inward_b * offset_m, "zone": zone_s, "bonus": 4.2})
			anchors.append({"pos": center_p + Vector2(-inward_b.y, inward_b.x) * offset_m, "zone": zone_s, "bonus": 3.6})

	if not it.doors_local.is_empty():
		var door := to_room * Vector3(it.doors_local[0].x, 0.0, it.doors_local[0].y)
		var door2 := Vector2(door.x, door.z)
		out["reach"] = _flood(out["solid"], half, door2)
		# Victims frequently collapse in the hallway ~2-4 m from the exit door while crawling out
		var inward_d := (-door2).normalized() if door2.length() > 0.3 else Vector2(0.0, -1.0)
		anchors.append({"pos": door2 + inward_d * 2.4, "zone": "Exit Hallway", "bonus": 3.1})
	return out


static func _map_rect(xf: Transform3D, r: Rect2) -> Rect2:
	var a := xf * Vector3(r.position.x, 0.0, r.position.y)
	var out := Rect2(a.x, a.z, 0.0, 0.0)
	for q: Vector2 in [Vector2(r.end.x, r.position.y), r.end, Vector2(r.position.x, r.end.y)]:
		var b := xf * Vector3(q.x, 0.0, q.y)
		out = out.expand(Vector2(b.x, b.z))
	return out


static func _flood(solid: Array[Rect2], half: Vector2, door: Vector2) -> Dictionary:
	var blocked: Dictionary = {}
	var nx := int(half.x * 2.0 / GRID_M)
	var nz := int(half.y * 2.0 / GRID_M)
	for r in solid:
		var g := r.grow(WALKER_RADIUS_M)
		# Cell centres at (i + 0.5) * GRID_M
		for ix in range(maxi(ceili((g.position.x + half.x) / GRID_M - 0.5), 0), mini(floori((g.end.x + half.x) / GRID_M - 0.5), nx - 1) + 1):
			for iz in range(maxi(ceili((g.position.y + half.y) / GRID_M - 0.5), 0), mini(floori((g.end.y + half.y) / GRID_M - 0.5), nz - 1) + 1):
				blocked[Vector2i(ix, iz)] = true
	var start := Vector2i(-1, -1)
	var best := 2.5 * 2.5                        # the compartment may not include the door of a very large building
	for ix in range(nx):
		for iz in range(nz):
			var d := (Vector2(ix + 0.5, iz + 0.5) * GRID_M - half).distance_squared_to(door)
			if d < best and not blocked.has(Vector2i(ix, iz)):
				best = d
				start = Vector2i(ix, iz)
	var seen: Dictionary = {}
	if start.x < 0:
		return seen
	var queue: Array[Vector2i] = [start]
	seen[start] = true
	while not queue.is_empty():
		var c: Vector2i = queue.pop_back()
		for step: Vector2i in [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]:
			var n := c + step
			if n.x >= 0 and n.y >= 0 and n.x < nx and n.y < nz and not seen.has(n) and not blocked.has(n):
				seen[n] = true
				queue.append(n)
	return seen


static func _reachable(reach: Dictionary, half: Vector2, at: Vector2) -> bool:
	if reach.is_empty():
		return true
	var c := Vector2i(((at + half) / GRID_M).floor())
	for dx in range(-1, 2):
		for dz in range(-1, 2):
			if reach.has(c + Vector2i(dx, dz)):
				return true
	return false


func _find_floor_spot(info: Dictionary, rooms: Dictionary, body: Vector3) -> Variant:
	## Returns {"xf": Transform3D, "room_hint": String}, or null when a second victim cannot fit cleanly.
	var frame: Transform3D = info["frame"]
	var half: Vector2 = info["half"]
	var floor_y: float = info["floor_y"]
	var inv := frame.affine_inverse()
	var walk_rect: Rect2 = rooms.get("walk_rect", Rect2())
	var anchors: Array = rooms.get("anchors", [])

	# [what to keep clear of, wall margin, distance between victims]. Studios are too cramped for the first; walls alone is last.
	for tier: Array in [[rooms["solid"], WALL_MARGIN_M, 2.2], [rooms["solid"], 0.24, 1.2], [rooms["walls"], 0.24, 1.2]]:
		var obstacles: Array[Rect2] = tier[0]
		if not _victims.is_empty() and not is_same(obstacles, rooms["solid"]):
			return null
		var margin := float(tier[1])
		var options: Array[Dictionary] = []

		# 1. Realistic tactical room anchors (bedroom doors, windows, closets, hallways) first!
		for anc: Dictionary in anchors:
			var base_at: Vector2 = anc["pos"]
			for j in range(6):
				var turned := j % 2 == 1
				var e := Vector2(body.z, body.x) * 0.5 if turned else Vector2(body.x, body.z) * 0.5
				var span := half - e - Vector2.ONE * margin
				if span.x <= 0.0 or span.y <= 0.0:
					continue
				var jitter := Vector2.ZERO if j < 2 else Vector2(_rng.randf_range(-0.55, 0.55), _rng.randf_range(-0.55, 0.55))
				var at := Vector2(clampf(base_at.x + jitter.x, -span.x, span.x), clampf(base_at.y + jitter.y, -span.y, span.y))
				var cand := _evaluate_floor_candidate(at, e, turned, str(anc["zone"]), float(anc["bonus"]),
					info, rooms, obstacles, walk_rect, inv, float(tier[2]))
				if not cand.is_empty():
					options.append(cand)

		# 2. Random reachable interior sweeps (fallback & spread across rooms)
		for n in range(240):
			var turned := n % 2 == 1
			var e := Vector2(body.z, body.x) * 0.5 if turned else Vector2(body.x, body.z) * 0.5
			var span := half - e - Vector2.ONE * margin
			if span.x <= 0.0 or span.y <= 0.0:
				continue
			var at := Vector2(_rng.randf_range(-span.x, span.x), _rng.randf_range(-span.y, span.y))
			var zone := _infer_zone_from_coords(at, half)
			var cand := _evaluate_floor_candidate(at, e, turned, zone, 0.0,
				info, rooms, obstacles, walk_rect, inv, float(tier[2]))
			if not cand.is_empty():
				options.append(cand)

		options.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
		for o in options.slice(0, 28):
			var at: Vector2 = o["at"]
			var yaw := (PI * 0.5 if bool(o["turned"]) else 0.0) + (PI if _rng.randf() < 0.5 else 0.0)
			var world_p := frame * Vector3(at.x, 0.0, at.y)
			world_p.y = _interior_floor_y(world_p, floor_y)
			var xf := Transform3D(frame.basis * Basis(Vector3.UP, yaw), world_p)
			if _is_clear(xf * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.32, 0.0)), Vector3(body.x, 0.44, body.z)):
				return {"xf": xf, "room_hint": str(o["zone"])}

	# Nothing fits a whole body: center of the interior floor is strictly inside walls and grounded.
	if _victims.is_empty():
		var fallback_p := Vector3(frame.origin.x, _interior_floor_y(frame.origin, floor_y), frame.origin.z)
		return {"xf": Transform3D(frame.basis, fallback_p), "room_hint": "Interior Room"}
	return null


func _evaluate_floor_candidate(
	at: Vector2,
	e: Vector2,
	turned: bool,
	zone: String,
	anchor_bonus: float,
	info: Dictionary,
	rooms: Dictionary,
	obstacles: Array[Rect2],
	walk_rect: Rect2,
	inv: Transform3D,
	min_sep: float
) -> Dictionary:
	var frame: Transform3D = info["frame"]
	var half: Vector2 = info["half"]
	var box := Rect2(at - e, e * 2.0)
	# Strictly inside interior walkable bounds (never outside exterior walls!)
	if walk_rect.has_area():
		var inner_walk := walk_rect.grow(-0.18)
		if inner_walk.has_area() and not inner_walk.encloses(box):
			return {}
	if not _reachable(rooms["reach"], half, at):
		return {}
	var test := box.grow(FURNITURE_MARGIN_M)
	for r in obstacles:
		if r.intersects(test):
			return {}
	for v in _victims:
		var q := inv * (v["pos"] as Vector3)
		if Vector2(q.x, q.z).distance_to(at) < min_sep:
			return {}

	var score := anchor_bonus + _rng.randf() * 1.4
	for v in _victims:
		var q := inv * (v["pos"] as Vector3)
		score += minf(Vector2(q.x, q.z).distance_to(at), 7.0)
	score += minf(_fire_distance(frame * Vector3(at.x, 0.0, at.y)), 4.5)
	return {"at": at, "turned": turned, "zone": zone, "score": score}


static func _infer_zone_from_coords(at: Vector2, half: Vector2) -> String:
	var edge_x := half.x - absf(at.x)
	var edge_z := half.y - absf(at.y)
	if minf(edge_x, edge_z) < 1.15:
		return "Near Exterior Wall / Window"
	if absf(at.x) < half.x * 0.35:
		return "Interior Hallway"
	return "Interior Bedroom"


## Grounds victim directly on real interior floor surface (clamped near compartment floor_y so never floating).
func _interior_floor_y(world_pos: Vector3, floor_y: float) -> float:
	var space := _space()
	if space == null:
		return floor_y
	var q := PhysicsRayQueryParameters3D.create(
		Vector3(world_pos.x, floor_y + 0.85, world_pos.z),
		Vector3(world_pos.x, floor_y - 0.50, world_pos.z),
		GROUND_MASK | SOLID_MASK
	)
	var hit := space.intersect_ray(q)
	if not hit.is_empty():
		var hy := (hit["position"] as Vector3).y
		if absf(hy - floor_y) <= 0.35:
			return hy
	return floor_y


func _fire_distance(p: Vector3) -> float:
	var best := 20.0
	for c: Dictionary in fire_engine.get("cells"):
		if int(c["layer"]) == 0 and bool(c["burning"]):
			var at: Vector3 = c["pos"]
			best = minf(best, Vector2(at.x - p.x, at.z - p.z).length())
	return best


func _space() -> PhysicsDirectSpaceState3D:
	return get_world_3d().direct_space_state if is_inside_tree() and get_world_3d() != null else null


func _is_clear(xf: Transform3D, size: Vector3) -> bool:
	var space := _space()
	if space == null:
		return true
	var box := BoxShape3D.new()
	box.size = size
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = box
	q.transform = xf
	q.collision_mask = SOLID_MASK
	return space.intersect_shape(q, 1).is_empty()


func _find_amr_staging_pos(centre: Vector3) -> Vector3:
	if get_parent() == null:
		return Vector3.INF
	for ch in get_parent().get_children():
		if ch == self:
			continue
		# Check PFRCrewmatesController AMR medics / staging
		if ch.has_method("execute_command_order"):
			var amr_p: Variant = ch.get("_amr_patient_pos")
			if amr_p is Vector3 and (amr_p as Vector3).is_finite() and (amr_p as Vector3) != Vector3.ZERO:
				var d := Vector2((amr_p as Vector3).x - centre.x, (amr_p as Vector3).z - centre.z).length()
				if d >= 7.0 and d <= 50.0:
					return amr_p as Vector3
		# Check Station9C4AndFleet responding AMR Medic 309 unit
		var units: Variant = ch.get("active_responding_units")
		if units is Array:
			for u: Variant in (units as Array):
				if is_instance_valid(u) and u is Node3D:
					var kind := str((u as Node).get_meta("unit_kind", "")).to_lower()
					var nm := String((u as Node).name).to_lower()
					if "amr" in kind or "amr" in nm or "medic" in nm:
						var upos := (u as Node3D).global_position
						var d := Vector2(upos.x - centre.x, upos.z - centre.z).length()
						if d >= 8.0 and d <= 55.0:
							return upos
	return Vector3.INF


func _find_triage_spot(info: Dictionary) -> Transform3D:
	## Prefers staging beside AMR Medic 309 when on scene, else 10-13 m out from the facade facing Engine 9 / street.
	var frame: Transform3D = info["frame"]
	var outer: Rect2 = info["outer"]
	var mid := outer.get_center()
	var centre := frame * Vector3(mid.x, 0.0, mid.y)
	var near: Array = fire_engine.call("get_buildings_near", centre, outer.size.length() + 34.0) if fire_engine.has_method("get_buildings_near") else []

	var amr_pos := _find_amr_staging_pos(centre)
	if amr_pos.is_finite():
		var dir_to_scene := Vector2(centre.x - amr_pos.x, centre.z - amr_pos.z)
		var dir_n := dir_to_scene.normalized() if dir_to_scene.length() > 0.5 else Vector2(0.0, 1.0)
		var side_n := Vector2(-dir_n.y, dir_n.x)
		for cand_off: Vector2 in [dir_n * 4.0, side_n * 3.8, -side_n * 3.8, dir_n * 5.2]:
			var at := Vector3(amr_pos.x + cand_off.x, amr_pos.y, amr_pos.z + cand_off.y)
			var space_left := 1e9
			for b: Dictionary in near:
				space_left = minf(space_left, float(fire_engine.call("_box_distance", b, at)))
			if space_left >= 2.0:
				at.y = _ground(at)
				var xf_amr := Transform3D(Basis(Vector3.UP, atan2(dir_n.x, dir_n.y)), at)
				if _is_clear(xf_amr * Transform3D(Basis.IDENTITY, Vector3(0.0, 1.1, 0.0)), Vector3(2.8, 1.5, 2.4)):
					return xf_amr

	var aim := amr_pos if amr_pos.is_finite() else _nearest_street(centre)
	var engine: Node3D = fire_engine.call("_find_engine9") if fire_engine.has_method("_find_engine9") else null
	if not amr_pos.is_finite() and engine != null and engine.is_inside_tree() and Vector2(engine.global_position.x - centre.x, engine.global_position.z - centre.z).length() < 45.0:
		aim = engine.global_position
	var to := frame.basis.inverse() * (aim - centre)
	var first := Vector2(signf(to.x), 0.0) if absf(to.x) - outer.size.x * 0.5 > absf(to.z) - outer.size.y * 0.5 else Vector2(0.0, signf(to.z))
	# Side streets are not in the lane data, so the nearest known street may lie behind a neighbour's house. Then try the
	# street-door side (+Z) and the other facades.
	var facades: Array[Vector2] = []
	for f: Vector2 in [first, Vector2(0.0, 1.0), Vector2(1.0, 0.0), Vector2(-1.0, 0.0), Vector2(0.0, -1.0)]:
		if f != Vector2.ZERO and not facades.has(f):
			facades.append(f)
	var fallback := Transform3D.IDENTITY
	var fallback_room := -1e9
	for out in facades:
		var facade := outer.size.x * 0.5 if out.x != 0.0 else outer.size.y * 0.5
		var along := Vector2(-out.y, out.x)
		var basis_out := frame.basis * Basis(Vector3.UP, atan2(out.x, out.y))
		for side: float in [0.0, 2.0, -2.0, 4.0, -4.0, 6.0, -6.0]:
			for d: float in [10.0, 11.0, 12.0, 13.0]:
				var p := mid + out * (facade + d) + along * side
				var at := frame * Vector3(p.x, 0.0, p.y)
				var space_left := 1e9
				for b: Dictionary in near:
					space_left = minf(space_left, float(fire_engine.call("_box_distance", b, at)))
					if space_left < fallback_room:
						break
				if space_left < 2.2 and space_left <= fallback_room:
					continue
				at.y = _ground(at)
				var xf := Transform3D(basis_out, at)
				if space_left > fallback_room:
					fallback = xf
					fallback_room = space_left
				if space_left >= 2.2 and _is_clear(xf * Transform3D(Basis.IDENTITY, Vector3(0.0, 1.1, 0.0)), Vector3(3.2, 1.5, 2.8)):
					return xf
	return fallback


func _nearest_street(p: Vector3) -> Vector3:
	var flat := Vector2(p.x, p.z)
	var best := Vector2(p.x, p.z + 1.0)
	var best_d := 1e9
	if world_data == null:
		return p + Vector3.BACK
	for lane: Dictionary in world_data.traffic_lanes:
		var pts: Array = lane["pts"]
		for i in range(pts.size() - 1):
			var q := Geometry2D.get_closest_point_to_segment(flat, Vector2(pts[i][0], pts[i][1]), Vector2(pts[i + 1][0], pts[i + 1][1]))
			if q.distance_squared_to(flat) < best_d:
				best_d = q.distance_squared_to(flat)
				best = q
	for s: Array in world_data.street_names:
		var q := Vector2(s[0], s[1])
		if q.distance_squared_to(flat) < best_d:
			best_d = q.distance_squared_to(flat)
			best = q
	return Vector3(best.x, p.y, best.y)


func _ground(p: Vector3) -> float:
	var y := world_data.sample_height(p.x, p.z) if world_data != null else p.y
	var space := _space()
	if space != null:
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(Vector3(p.x, y + 1.4, p.z), Vector3(p.x, y - 1.0, p.z), GROUND_MASK))
		if not hit.is_empty():
			y = (hit["position"] as Vector3).y
	return y


# =============================================================================
# QUERIES & THERMAL SIGNATURES (36.8°C FLIR K65)
# =============================================================================

func get_victims() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for v in _victims:
		out.append({
			"name": v["name"], "pos": v["pos"], "health": v["health"],
			"cohb_pct": snappedf(float(v.get("cohb_pct", COHB_BASELINE_PCT)), 0.1),
			"spo2_pct": snappedf(float(v.get("spo2_pct", 97.0)), 1.0),
			"temp_c": snappedf(float(v.get("temp_c", BODY_TEMP_C)), 0.1),
			"weight_kg": snappedf(float(v.get("weight_kg", 75.0)), 1.0),
			"unconscious": bool(v.get("unconscious", false)),
			"co_exposure_status": str(v.get("co_exposure_status", "MILD CO EXPOSURE")),
			"smoke_inhalation_status": str(v.get("smoke_inhalation_status", "MILD SMOKE INHALATION")),
			"airway_status": str(v.get("airway_status", "PATENT")),
			"consciousness": str(v.get("consciousness", "ALERT / COUGHING")),
			"heart_rate_bpm": int(v.get("heart_rate_bpm", 96)),
			"resp_rate_rpm": int(v.get("resp_rate_rpm", 20)),
			"clinical_status": str(v.get("clinical_status", "CONSCIOUS — COUGHING")),
			"room_hint": str(v.get("room_hint", "Interior Room")),
			"spotted_via": str(v.get("spotted_via", "")),
			"located": v["located"], "carried": v["carried"], "rescued": v["rescued"],
			"saved_alive": bool(v.get("saved_alive", false)),
		})
	return out


func build_victim_vitals_report(v: Dictionary) -> Dictionary:
	var cohb := snappedf(float(v.get("cohb_pct", COHB_BASELINE_PCT)), 0.1)
	var spo2 := snappedf(float(v.get("spo2_pct", _compute_spo2_pct(cohb, _compartment_o2, float(v.get("health", 100.0))))), 1.0)
	var tdose := float(v.get("thermal_dose", 0.0))
	var hp := float(v.get("health", 100.0))
	var alive := hp > 0.0 and cohb < COHB_ARREST_PCT
	return {
		"name": str(v.get("name", "Civilian")),
		"alive": alive,
		"spo2_pct": spo2,
		"cohb_pct": cohb,
		"co_exposure_status": str(v.get("co_exposure_status", _co_exposure_label(cohb))),
		"smoke_inhalation_status": str(v.get("smoke_inhalation_status", _smoke_inhalation_label(cohb, tdose, hp))),
		"airway_status": str(v.get("airway_status", _airway_status_label(cohb, tdose, hp))),
		"consciousness": str(v.get("consciousness", _consciousness_label(cohb, hp))),
		"heart_rate_bpm": int(v.get("heart_rate_bpm", _heart_rate_for(cohb, hp))),
		"resp_rate_rpm": int(v.get("resp_rate_rpm", _resp_rate_for(cohb, hp))),
		"temp_c": snappedf(float(v.get("temp_c", BODY_TEMP_C)), 0.1),
		"weight_kg": snappedf(float(v.get("weight_kg", 75.0)), 1.0),
		"clinical_status": str(v.get("clinical_status", _clinical_status_for(cohb, hp, bool(v.get("rescued", false))))),
		"room_hint": str(v.get("room_hint", "Interior Room")),
		"spotted_via": str(v.get("spotted_via", "")),
	}


func get_oriented_search_cue(player_pos: Vector3 = Vector3.INF) -> Dictionary:
	var vis := get_victim_visibility_profile(player_pos) if player_pos.is_finite() else {}
	return {
		"search_side": _oriented_search_side,
		"search_label": ("RIGHT-HAND ORIENTED SEARCH" if _oriented_search_side == "right" else ("LEFT-HAND ORIENTED SEARCH" if _oriented_search_side == "left" else "PRIMARY SEARCH — ANCHOR TO A WALL")),
		"cue": _oriented_search_cue,
		"below_neutral_plane": bool(vis.get("below_neutral_plane", true)),
		"tic_active": bool(vis.get("tic_active", false)),
		"effective_spot_range_m": float(vis.get("effective_spot_range_m", LOCATE_RANGE_M)),
	}


func get_victim_visibility_profile(player_pos: Vector3) -> Dictionary:
	var crouched := _is_carrier_crouching()
	var eye_y := player_pos.y + (0.92 if crouched else 1.62)
	var in_smoke := _smoke_fill > 0.30 and _is_pos_in_fire_smoke(player_pos)
	var below_np := (not is_finite(_neutral_plane_world_y)) or (eye_y <= _neutral_plane_world_y - NEUTRAL_PLANE_CLEARANCE_M)
	var tic_on := _is_tic_scanning()
	var spot_m := LOCATE_RANGE_M
	var method := "VISUAL"
	if tic_on:
		spot_m = LOCATE_RANGE_TIC_M
		method = "FLIR K65 TIC"
	elif in_smoke:
		if below_np or crouched:
			spot_m = lerpf(LOCATE_RANGE_CROUCH_BELOW_NP_M, 3.8, clampf((_smoke_fill - 0.30) / 0.70, 0.0, 1.0))
			method = "LOW-PROFILE CROUCH"
		else:
			spot_m = LOCATE_RANGE_UPRIGHT_SMOKE_M
			method = "TACTILE SWEEP"
	elif crouched:
		spot_m = 5.4
		method = "LOW-PROFILE VISUAL"
	return {
		"in_smoke": in_smoke,
		"smoke_fill": snappedf(_smoke_fill, 0.02),
		"neutral_plane_world_y": _neutral_plane_world_y,
		"player_eye_y": snappedf(eye_y, 0.02),
		"crouched": crouched,
		"below_neutral_plane": below_np,
		"tic_active": tic_on,
		"effective_spot_range_m": snappedf(spot_m, 0.1),
		"detection_method": method,
	}


func get_active_carry_speed_multiplier() -> float:
	if _carried < 0 or _carried >= _victims.size():
		return 1.0
	var v := _victims[_carried]
	var w_kg := float(v.get("weight_kg", 75.0))
	var mass_factor := clampf(1.0 - (w_kg - 65.0) * 0.0055, 0.84, 1.02)
	var uncon := bool(v.get("unconscious", false))
	var base := DRAG_SPEED_MULT_UNCONSCIOUS if uncon else DRAG_SPEED_MULT_CONSCIOUS
	return clampf(base * mass_factor, 0.56, 0.90)


## The documented keys plus "located", "carried", "joints", "cohb_pct", "room_hint" & "clinical_status".
## Live humans radiate 36.8°C for unmistakable FLIR K65 detection through blinding black smoke!
func get_victim_heat_signatures() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for v in _victims:
		out.append({
			"pos": (v["pos"] as Vector3) + Vector3.UP * 0.16,
			"temp_c": float(v.get("temp_c", BODY_TEMP_C)),
			"alive": float(v["health"]) > 0.0,
			"rescued": v["rescued"],
			"name": v["name"],
			"located": v["located"],
			"carried": v["carried"],
			"joints": v["joints"],
			"cohb_pct": snappedf(float(v.get("cohb_pct", COHB_BASELINE_PCT)), 0.1),
			"room_hint": str(v.get("room_hint", "Interior Room")),
			"clinical_status": str(v.get("clinical_status", "")),
		})
	return out


func get_victim_medical_telemetry() -> Array[Dictionary]:
	return get_victims()


func get_rescue_status() -> Dictionary:
	var rescued := 0
	var rescued_alive := 0
	for v in _victims:
		if bool(v["rescued"]):
			rescued += 1
			if bool(v.get("saved_alive", float(v["health"]) > 0.0)):
				rescued_alive += 1
	return {
		"total": _victims.size(), "rescued": rescued, "rescued_alive": rescued_alive,
		"carrying": _carried >= 0,
		"carrying_name": str(_victims[_carried]["name"]) if _carried >= 0 else "",
		"carrying_cohb_pct": snappedf(float(_victims[_carried].get("cohb_pct", 0.0)), 0.1) if _carried >= 0 else 0.0,
		"carrying_spo2_pct": snappedf(float(_victims[_carried].get("spo2_pct", 98.0)), 1.0) if _carried >= 0 else 0.0,
		"carrying_unconscious": bool(_victims[_carried].get("unconscious", false)) if _carried >= 0 else false,
		"carrying_weight_kg": snappedf(float(_victims[_carried].get("weight_kg", 0.0)), 1.0) if _carried >= 0 else 0.0,
		"carry_speed_mult": snappedf(get_active_carry_speed_multiplier(), 0.02),
		"oriented_search_side": _oriented_search_side,
		"oriented_search_cue": _oriented_search_cue,
		"triage_pos": _triage.origin if not _victims.is_empty() else Vector3.ZERO,
	}


func is_carrying() -> bool:
	return _carried >= 0


func get_prompt_for_player(player_pos: Vector3) -> Dictionary:
	if _carried >= 0:
		var v := _victims[_carried]
		var who := str(v["name"])
		var cohb := float(v.get("cohb_pct", 0.0))
		var spo2 := int(round(float(v.get("spo2_pct", 94.0))))
		var w_kg := int(round(float(v.get("weight_kg", 75.0))))
		var uncon := bool(v.get("unconscious", false))
		var mode_s := "LOW-DRAGGING UNCONSCIOUS" if (uncon and _carry_crouch_w > 0.35) else ("DRAGGING UNCONSCIOUS" if uncon else "CARRYING")
		var d := _triage_distance(player_pos)
		if d <= TRIAGE_RANGE_M:
			return {"found": true, "prompt": "[E] Handoff %s to AMR Medic 309 (SpO2 %d%% · COHb %.0f%%)!" % [who, spo2, cohb], "kind": "triage_transfer"}
		return {"found": true, "prompt": "%s %s (%d kg · SpO2 %d%% · COHb %.0f%%) — Exit to AMR Triage (%.0f m)" % [mode_s, who, w_kg, spo2, cohb, d], "kind": "carrying"}
	var i := _victim_in_reach(player_pos)
	if i >= 0:
		var v := _victims[i]
		var verb := "Drag Unconscious" if bool(v.get("unconscious", false)) else "Rescue Carry"
		return {
			"found": true,
			"prompt": "[E] %s %s (%d kg) — %s (SpO2 %d%% · COHb %.0f%%)" % [
				verb, str(v["name"]), int(round(float(v.get("weight_kg", 75.0)))),
				str(v.get("room_hint", "Primary Search")), int(round(float(v.get("spo2_pct", 95.0)))), float(v.get("cohb_pct", 0.0))
			],
			"kind": "victim_pickup",
			"oriented_search_side": _oriented_search_side,
			"oriented_search_cue": _oriented_search_cue,
		}
	# Keep found=false when no victim is in pickup reach so we never shadow doors/PPV/ladders/valves!
	return {
		"found": false,
		"prompt": "",
		"kind": "",
		"oriented_search_side": _oriented_search_side,
		"oriented_search_cue": _oriented_search_cue,
	}


func _triage_distance(p: Vector3) -> float:
	return Vector2(p.x - _triage.origin.x, p.z - _triage.origin.z).length()


func _victim_in_reach(p: Vector3) -> int:
	var best := -1
	var best_d := PICKUP_RANGE_M
	for i in range(_victims.size()):
		var v := _victims[i]
		var at: Vector3 = v["pos"]
		var d := Vector2(p.x - at.x, p.z - at.z).length()
		if bool(v["rescued"]) or d > best_d or absf(p.y - at.y) > LEVEL_TOLERANCE_M or _walled_off(p, at):
			continue
		best_d = d
		best = i
	return best


## No lifting people through drywall. Multi-height probe so bed frames, door jambs, or crouches don't falsely block pickup.
func _walled_off(p: Vector3, victim: Vector3) -> bool:
	var space := _space()
	if space == null:
		return false
	for src_h: float in [0.95, 1.45]:
		for dst_h: float in [0.35, 1.15]:
			if space.intersect_ray(PhysicsRayQueryParameters3D.create(p + Vector3.UP * src_h, victim + Vector3.UP * dst_h, WALL_MASK)).is_empty():
				return false
	return true


# =============================================================================
# CARRY & HAND-OVER (SMOOTH DOORWAY & STAIR EXTRACTION)
# =============================================================================

func interact(player_pos: Vector3) -> Dictionary:
	if _carried >= 0:
		var who := str(_victims[_carried]["name"])
		if _triage_distance(player_pos) <= TRIAGE_RANGE_M:
			return _transfer()
		# Both arms are busy: claim the key so that no prop or valve is grabbed on the way out
		return {"consumed": true, "action": "carrying", "victim_name": who, "carrying": true,
			"msg": "Carrying %s — exit through doorway to AMR Medic 309 triage!" % who}
	var i := _victim_in_reach(player_pos)
	if i < 0:
		return {"consumed": false, "action": "", "victim_name": "", "carrying": false, "msg": ""}
	var v := _victims[i]
	_locate(v, "TACTILE / RESCUE CONTACT")
	_carried = i
	v["carried"] = true
	_lift = 0.0
	_lift_from = v["xf"]
	_carry_y_smooth = (v["xf"] as Transform3D).origin.y
	_doorway_tuck = 0.0
	_apply_carrier_drag_speed()
	_ring.visible = true
	if _voice != null:
		_voice.stop()
	if audio_manager != null and is_instance_valid(audio_manager) and audio_manager.has_method("play_turnout_rustle"):
		audio_manager.call("play_turnout_rustle")
	victim_picked_up.emit(str(v["name"]))
	var uncon := bool(v.get("unconscious", false))
	var haul_s := "dragging unconscious" if uncon else "carrying"
	return {"consumed": true, "action": "picked_up", "victim_name": v["name"], "carrying": true,
		"weight_kg": float(v.get("weight_kg", 75.0)), "unconscious": uncon,
		"msg": "VICTIM FOUND (%s) — %s %s (%d kg) out to AMR Medic 309!" % [str(v.get("room_hint", "Interior")), haul_s, v["name"], int(round(float(v.get("weight_kg", 75.0))))]}


func _transfer() -> Dictionary:
	var v := _victims[_carried]
	var alive := float(v["health"]) > 0.0 and float(v.get("cohb_pct", 0.0)) < COHB_ARREST_PCT
	v["saved_alive"] = alive
	v["clinical_status"] = "AMR O2 THERAPY (SAVED)" if alive else "AMR ALS RESUSCITATION"
	var side := -0.62 if int(v["slot"]) == 0 else 0.62
	_settle(v, "recovery", _triage * Transform3D(Basis.IDENTITY, Vector3(side if _victims.size() > 1 else 0.0, 0.0, 0.0)))
	v["rescued"] = true
	_ring.visible = false
	var vitals := build_victim_vitals_report(v)
	var remaining := 0
	for other in _victims:
		remaining += int(not bool(other["rescued"]))
	var who := str(v["name"])
	var total := _victims.size()
	var addr := _address
	_notify_amr_handoff(who, v["pos"] as Vector3, vitals)
	victim_handed_off_to_amr.emit(who, vitals)
	victim_rescued.emit(who, remaining)
	if remaining == 0:
		all_victims_rescued.emit(addr, total)
	var status_note := "SpO2 %d%% · COHb %.1f%% · %s" % [int(round(float(vitals["spo2_pct"]))), float(vitals["cohb_pct"]), str(vitals["smoke_inhalation_status"])] if alive else "CPR INITIATED (COHb %.1f%%)" % float(vitals["cohb_pct"])
	return {"consumed": true, "action": "transferred", "victim_name": who, "carrying": false, "vitals": vitals,
		"msg": "%s handed off to AMR Medic 309 — %s  |  %s" % [
			who, status_note, "PRIMARY SEARCH ALL CLEAR!" if remaining == 0 else "%d victim still inside!" % remaining
		]}


## Lays the carried victim down where the player stands (boarding the rig, teleporting). They can be picked up again.
func set_down_victim(player_pos: Vector3) -> void:
	if _carried < 0:
		return
	var grounded := Vector3(player_pos.x, _interior_floor_y(player_pos, player_pos.y), player_pos.z)
	_settle(_victims[_carried], "found", Transform3D(_triage.basis, grounded))
	_ring.visible = false


func _settle(v: Dictionary, pose: String, xf: Transform3D) -> void:
	var baked: Dictionary = _poses[int(v["slot"])][pose]
	var node: MeshInstance3D = v["node"]
	node.mesh = baked["mesh"]
	node.visible = true
	_place(node, xf)
	v["xf"] = xf
	v["pos"] = xf.origin
	v["joints"] = xf * (baked["joints"] as PackedVector3Array)
	v["carried"] = false
	_carried = -1
	_carry_y_smooth = INF
	_doorway_tuck = 0.0
	_restore_carrier_drag_speed()


## Shoulder contact point for a PlayerController: -Z is where the body faces. Uses the shoulder away from the camera, so
## the victim never covers the crosshair, and follows crouching.
static func get_shoulder_anchor(player: Node3D) -> Transform3D:
	var body := player.get("body_mesh") as Node3D
	var xf := (body if body != null else player).global_transform.orthonormalized()
	var side: Variant = player.get("camera_shoulder_side")
	var eye: Variant = player.get("_eye_y")
	var height := 1.47 * clampf((float(eye) if eye != null else 1.62) / 1.62, 0.5, 1.0)
	return xf * Transform3D(Basis.IDENTITY, Vector3(-0.19 * (float(side) if side != null else 1.0), height, 0.02))


## Optional. main.gd updates before the player node does, so without this the carried body trails one frame behind.
func set_carrier(player: Node3D) -> void:
	carrier = player


## The player's own anchor follows the animated chest; the plain one is for anybody without a rig.
func _anchor_of(player: Node3D) -> Transform3D:
	return player.call("get_victim_carry_anchor") if player.has_method("get_victim_carry_anchor") else get_shoulder_anchor(player)


func _process(delta: float) -> void:
	if _carried >= 0 and carrier != null and is_instance_valid(carrier) and carrier.is_inside_tree():
		_update_carry_envelope(delta)
		update_carry_transform(_anchor_of(carrier))


func _update_carry_envelope(delta: float) -> void:
	if carrier == null or not is_instance_valid(carrier):
		return
	var eye_v: Variant = carrier.get("_eye_y")
	var is_crouch := eye_v != null and float(eye_v) < 1.28
	_carry_crouch_w = move_toward(_carry_crouch_w, 1.0 if is_crouch else 0.0, delta * 5.0)
	# Probe left/right door jambs so the carried victim tucks cleanly through doorways & narrow stairwells
	var target_tuck := _probe_doorway_tuck(carrier.global_transform)
	_doorway_tuck = move_toward(_doorway_tuck, target_tuck, delta * 6.5)


func _probe_doorway_tuck(carrier_xf: Transform3D) -> float:
	var space := _space()
	if space == null:
		return 0.0
	var chest := carrier_xf.origin + Vector3.UP * 1.15
	var right := carrier_xf.basis.x.normalized()
	var tight := false
	for s: float in [-1.0, 1.0]:
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(chest, chest + right * (s * 0.62), WALL_MASK))
		if not hit.is_empty():
			tight = true
			break
	return 1.0 if tight else 0.0


func update_carry_transform(anchor: Transform3D) -> void:
	if _carried < 0:
		return
	var v := _victims[_carried]
	var node: MeshInstance3D = v["node"]
	# Smooth stair-descent vertical spring so going down steps never jerks the carried victim
	var smooth_anchor := anchor
	if _carry_y_smooth == INF or absf(anchor.origin.y - _carry_y_smooth) > 1.8:
		_carry_y_smooth = anchor.origin.y
	else:
		_carry_y_smooth = lerpf(_carry_y_smooth, anchor.origin.y, 0.32)
	smooth_anchor.origin.y = _carry_y_smooth

	# Doorway clearance tuck, low-profile crouch drag & unconscious dead-weight sag under heavy smoke
	var uncon_sag := 0.055 if bool(v.get("unconscious", false)) else 0.0
	var sway_damp := lerpf(1.0, 0.45, _doorway_tuck)
	var tuck_offset := Vector3(-0.07 * _doorway_tuck, -0.06 * _carry_crouch_w - uncon_sag, 0.04 * _doorway_tuck)
	var crouch_pitch := 0.14 * _carry_crouch_w + uncon_sag * 1.4
	var xf := smooth_anchor * Transform3D(
		Basis(Vector3.RIGHT, sin(_sway) * 0.025 * _sway_w * sway_damp + crouch_pitch)
		* Basis(Vector3.BACK, sin(_sway * 0.5) * 0.02 * _sway_w * sway_damp),
		tuck_offset
	)
	var pose := "drape"
	if _lift < 1.0:
		var k := smoothstep(0.0, 1.0, _lift)
		if _lift < 0.35:
			pose = "found"
		xf = Transform3D(Basis(_lift_from.basis.get_rotation_quaternion().slerp(xf.basis.get_rotation_quaternion(), k)), _lift_from.origin.lerp(xf.origin, k))
	var baked: Dictionary = _poses[int(v["slot"])][pose]
	if node.mesh != baked["mesh"]:
		node.mesh = baked["mesh"]
	_place(node, xf)
	v["xf"] = xf
	v["pos"] = xf.origin
	v["joints"] = xf * (baked["joints"] as PackedVector3Array)


# =============================================================================
# FRAME UPDATE (COHb / SMOKE EXPOSURE DECAY & SEARCH CUES)
# =============================================================================

func update_rescue(player_pos: Vector3, carry_anchor: Transform3D, delta: float) -> void:
	if _victims.is_empty():
		return
	_heat_poll -= delta
	if _heat_poll <= 0.0:
		_heat_poll = 0.5
		_read_exposure_profile()
	if _carried >= 0:
		_lift = minf(_lift + delta / LIFT_SEC, 1.0)
		_step_sway(player_pos, delta)
		_update_carry_envelope(delta)
		_apply_carrier_drag_speed()
		update_carry_transform(carry_anchor)
		_hide_from_close_camera(player_pos)

	_update_oriented_search(player_pos, delta)
	var vis_profile := get_victim_visibility_profile(player_pos)
	var caller := -1
	var caller_d := HEARING_RANGE_M
	for i in range(_victims.size()):
		var v := _victims[i]
		if bool(v["rescued"]):
			# On AMR 100% O2 therapy, COHb washes out and SpO2 climbs steadily toward 99%
			v["cohb_pct"] = maxf(COHB_BASELINE_PCT, float(v.get("cohb_pct", COHB_BASELINE_PCT)) - 0.12 * delta)
			v["spo2_pct"] = minf(99.0, float(v.get("spo2_pct", 94.0)) + 0.35 * delta)
			continue
		if bool(v["carried"]):
			# Outside smoke/compartment the victim stops accumulating CO; inside smoke uptake is halved by rapid extraction
			var inside_smoke := _is_pos_in_fire_smoke(player_pos)
			if inside_smoke:
				_tick_victim_physiology(v, delta * 0.45)
			continue

		_tick_victim_physiology(v, delta)
		if bool(v["located"]):
			continue
		var vpos: Vector3 = v["pos"]
		var d := player_pos.distance_to(vpos)
		if absf(player_pos.y - vpos.y) <= LEVEL_TOLERANCE_M:
			var spot_range := float(vis_profile["effective_spot_range_m"])
			var spot_method := str(vis_profile["detection_method"])
			var can_spot := false
			if bool(vis_profile["tic_active"]) and d <= LOCATE_RANGE_TIC_M and _within_player_view_cone(player_pos, vpos, LOCATE_TIC_CONE_DOT) and not _walled_off(player_pos, vpos):
				can_spot = true
				spot_method = "FLIR K65 TIC"
			elif d <= spot_range and (d <= LOCATE_RANGE_UPRIGHT_SMOKE_M or not _walled_off(player_pos, vpos)):
				can_spot = true
			if can_spot:
				_locate(v, spot_method)
				continue
		if d <= caller_d and float(v["health"]) > 0.0 and not bool(v.get("unconscious", false)):
			caller_d = d
			caller = i
	if caller >= 0:
		_call_wait -= delta
		if _call_wait <= 0.0:
			var cohb_c := float(_victims[caller].get("cohb_pct", COHB_BASELINE_PCT))
			_call_wait = _rng.randf_range(4.5, 7.5) if cohb_c < 28.0 else _rng.randf_range(7.0, 11.0)
			_call_out(_victims[caller])


func _tick_victim_physiology(v: Dictionary, delta: float) -> void:
	var cohb := clampf(float(v.get("cohb_pct", COHB_BASELINE_PCT)) + _co_uptake_rate * delta, COHB_BASELINE_PCT, 72.0)
	v["cohb_pct"] = cohb
	var tdose := clampf(float(v.get("thermal_dose", 0.0)) + (_heat_rate / SURVIVAL_SEC) * delta, 0.0, 1.0)
	v["thermal_dose"] = tdose
	var cohb_frac := clampf((cohb - COHB_BASELINE_PCT) / (COHB_ARREST_PCT - COHB_BASELINE_PCT), 0.0, 1.0)
	var new_health := clampf(100.0 * (1.0 - maxf(cohb_frac, tdose * 0.95)), 0.0, 100.0)
	v["health"] = minf(float(v["health"]), new_health) if (_co_uptake_rate > 0.0 or _heat_rate > 0.0) else float(v["health"])
	var hp := float(v["health"])
	v["spo2_pct"] = _compute_spo2_pct(cohb, _compartment_o2, hp)
	v["unconscious"] = _is_victim_unconscious(cohb, hp)
	v["co_exposure_status"] = _co_exposure_label(cohb)
	v["smoke_inhalation_status"] = _smoke_inhalation_label(cohb, tdose, hp)
	v["airway_status"] = _airway_status_label(cohb, tdose, hp)
	v["consciousness"] = _consciousness_label(cohb, hp)
	v["heart_rate_bpm"] = _heart_rate_for(cohb, hp)
	v["resp_rate_rpm"] = _resp_rate_for(cohb, hp)

	# Maintain accurate 36.8°C live human signature; cool gently only after prolonged arrest
	if hp > 0.0:
		v["temp_c"] = BODY_TEMP_C
	else:
		v["temp_c"] = maxf(ARREST_MIN_TEMP_C, float(v.get("temp_c", BODY_TEMP_C)) - 0.015 * delta)
	var node: MeshInstance3D = v["node"]
	if is_instance_valid(node):
		node.set_meta("thermal_temp_c", float(v["temp_c"]))

	var prev_status := str(v.get("clinical_status", ""))
	var cur_status := _clinical_status_for(cohb, hp, false)
	if cur_status != prev_status:
		v["clinical_status"] = cur_status
		victim_condition_changed.emit(str(v["name"]), cur_status, snappedf(cohb, 0.1))


static func _is_victim_unconscious(cohb_pct: float, health: float) -> bool:
	return cohb_pct >= UNCONSCIOUS_COHB_PCT or health <= UNCONSCIOUS_HEALTH_THRESH


static func _compute_spo2_pct(cohb_pct: float, o2_frac: float, health: float) -> float:
	if health <= 0.0:
		return 64.0
	var hypoxia_drop := clampf((0.209 - o2_frac) * 165.0, 0.0, 14.0)
	var co_drop := clampf((cohb_pct - COHB_BASELINE_PCT) * 0.42, 0.0, 22.0)
	return snappedf(clampf(99.0 - hypoxia_drop - co_drop, 68.0, 99.0), 1.0)


static func _co_exposure_label(cohb_pct: float) -> String:
	if cohb_pct >= 45.0:
		return "CRITICAL CO TOXICITY"
	if cohb_pct >= 30.0:
		return "SEVERE CO POISONING"
	if cohb_pct >= 15.0:
		return "MODERATE CO EXPOSURE"
	return "MILD CO EXPOSURE"


static func _smoke_inhalation_label(cohb_pct: float, tdose: float, health: float) -> String:
	if health <= 0.0 or cohb_pct >= COHB_ARREST_PCT:
		return "RESPIRATORY ARREST"
	if cohb_pct >= 32.0 or tdose >= 0.60:
		return "SEVERE THERMAL / SMOKE INHALATION"
	if cohb_pct >= 14.0 or tdose >= 0.25:
		return "MODERATE — SOOTY AIRWAY"
	return "MILD SMOKE INHALATION"


static func _airway_status_label(cohb_pct: float, tdose: float, health: float) -> String:
	if health <= 0.0 or cohb_pct >= COHB_ARREST_PCT:
		return "APNEIC — BVM REQUIRED"
	if tdose >= 0.45 or cohb_pct >= 30.0:
		return "COMPROMISED — STRIDOR"
	return "PATENT"


static func _consciousness_label(cohb_pct: float, health: float) -> String:
	if health <= 0.0 or cohb_pct >= COHB_ARREST_PCT:
		return "UNRESPONSIVE / PULSELESS"
	if _is_victim_unconscious(cohb_pct, health):
		return "UNCONSCIOUS"
	if cohb_pct >= 15.0:
		return "CONFUSED / LETHARGIC"
	return "ALERT / COUGHING"


static func _heart_rate_for(cohb_pct: float, health: float) -> int:
	if health <= 0.0 or cohb_pct >= COHB_ARREST_PCT:
		return 0
	return clampi(int(round(88.0 + cohb_pct * 1.35)), 72, 152)


static func _resp_rate_for(cohb_pct: float, health: float) -> int:
	if health <= 0.0 or cohb_pct >= COHB_ARREST_PCT:
		return 0
	if cohb_pct >= 38.0:
		return 8
	return clampi(int(round(18.0 + cohb_pct * 0.35)), 12, 32)


static func _clinical_status_for(cohb_pct: float, health: float, rescued: bool) -> String:
	if rescued:
		return "AMR O2 THERAPY"
	if health <= 0.0 or cohb_pct >= COHB_ARREST_PCT:
		return "ARREST — CPR NEEDED"
	if cohb_pct >= 35.0 or health <= 35.0:
		return "CRITICAL — UNCONSCIOUS"
	if cohb_pct >= 15.0 or health <= 70.0:
		return "URGENT — CO HYPOXIA"
	return "CONSCIOUS — COUGHING"


## Sway comes from the rescuer's horizontal speed and nothing else: not from breathing, turning or the anchor's own bob.
func _step_sway(player_pos: Vector3, delta: float) -> void:
	var at := Vector2(player_pos.x, player_pos.z)
	var moved := at.distance_to(_sway_at) if _sway_at.is_finite() else 0.0
	_sway_at = at
	if moved > 1.5:                               # Put somewhere else, not walked there
		moved = 0.0
	# A body moved on physics ticks or by a script stands still on some frames: judge by the last tenth of a second
	var speed := moved / maxf(delta, 0.001)
	if is_instance_valid(carrier) and carrier.has_method("get_shown_velocity"):
		var v: Vector3 = carrier.call("get_shown_velocity")
		speed = Vector2(v.x, v.z).length()
		moved = speed
	_sway_speed = lerpf(_sway_speed, speed, 1.0 - exp(-delta / 0.10))
	if moved <= 0.0 and _sway_speed < 0.05:
		_sway_speed = 0.0
	_sway_w = move_toward(_sway_w, smoothstep(0.05, 0.9, _sway_speed), delta / 0.25)
	_sway = wrapf(_sway + _sway_speed * delta * 8.0, 0.0, TAU * 2.0)
	if _sway_w <= 0.0:
		_sway = 0.0


## Reads real fire/smoke layer physics so fast knockdown, cooling, & VES visibly slow COHb toxicity!
func _read_exposure_profile() -> void:
	var info := _compartment()
	if not bool(info.get("active", false)) or bool(info.get("extinguished", false)):
		_heat_rate = 0.0
		_co_uptake_rate = 0.0
		_smoke_fill = 0.0
		_neutral_plane_world_y = INF
		_compartment_o2 = 0.209
		return
	var avg_c := float(info.get("room_avg_temp_c", 22.0))
	var floor_y := float(info.get("floor_y", 0.0))
	var flashed := bool(info.get("flashover", false))
	if flashed:
		_heat_rate = 1.0 if avg_c > 120.0 else 0.22
	else:
		_heat_rate = clampf((avg_c - 60.0) / 300.0, 0.0, 0.72)

	var smoke_fill := 0.35 if avg_c > 85.0 else 0.12
	var layer_y := 1.1
	var o2 := 0.209
	var vent_limited := false
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_vvdc_state"):
		var vv: Dictionary = fire_engine.call("get_vvdc_state")
		smoke_fill = clampf(float(vv.get("smoke_fill", smoke_fill)), 0.0, 1.0)
		layer_y = float(vv.get("layer_interface_y", vv.get("neutral_plane_y", 1.1)))
		o2 = float(vv.get("o2_pct", 20.9)) / 100.0 if vv.has("o2_pct") else float(vv.get("o2_fraction", 0.209))
		vent_limited = bool(vv.get("vent_limited", false))
	_smoke_fill = smoke_fill
	_compartment_o2 = clampf(o2, 0.075, 0.209)
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_smoke_neutral_plane_y"):
		_neutral_plane_world_y = float(fire_engine.call("get_smoke_neutral_plane_y"))
	else:
		_neutral_plane_world_y = floor_y + layer_y

	# Floor-level victim (~0.25 m height): high neutral plane protects them; banked-down black smoke spikes COHb!
	var floor_submersion := clampf((1.05 - layer_y) / 0.85, 0.15, 1.0)
	var vent_mult := 1.45 if vent_limited else 1.0
	var hypoxia_mult := 1.0 + clampf((0.19 - o2) * 8.0, 0.0, 0.9)
	if flashed:
		_co_uptake_rate = 0.75 if avg_c > 120.0 else 0.16
	else:
		_co_uptake_rate = clampf(smoke_fill * floor_submersion * 0.42 * vent_mult * hypoxia_mult, 0.02, 0.95)


func _find_sibling(cached: Node, method_name: String) -> Node:
	if is_instance_valid(cached):
		return cached
	if get_parent() != null:
		for ch in get_parent().get_children():
			if ch != self and ch.has_method(method_name):
				return ch
	return null


func _has_unrescued_victims() -> bool:
	for v in _victims:
		if not bool(v["rescued"]):
			return true
	return false


func _is_pos_in_fire_smoke(p: Vector3) -> bool:
	return fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("is_pos_in_smoke") and bool(fire_engine.call("is_pos_in_smoke", p))


func _is_carrier_crouching() -> bool:
	if not is_instance_valid(carrier):
		return false
	if bool(carrier.get("is_crouching")):
		return true
	var eye_v: Variant = carrier.get("_eye_y")
	return eye_v != null and float(eye_v) < 1.28


func _is_tic_scanning() -> bool:
	_tic_ref = _find_sibling(_tic_ref, "is_hud_visible")
	if is_instance_valid(_tic_ref):
		if bool(_tic_ref.call("is_hud_visible")):
			return true
		if _tic_ref.has_method("is_tic_fullscreen") and bool(_tic_ref.call("is_tic_fullscreen")):
			return true
	return false


func _within_player_view_cone(player_pos: Vector3, target_pos: Vector3, min_dot: float) -> bool:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
	var fwd := Vector3.FORWARD
	if cam != null:
		fwd = -cam.global_transform.basis.z
	elif is_instance_valid(carrier):
		var yaw := float(carrier.get("look_yaw"))
		fwd = Vector3(-sin(yaw), 0.0, -cos(yaw))
	var to_v := (target_pos + Vector3.UP * 0.25) - (player_pos + Vector3.UP * 1.1)
	if to_v.length_squared() < 0.01:
		return true
	return fwd.normalized().dot(to_v.normalized()) >= min_dot


func _update_oriented_search(player_pos: Vector3, delta: float) -> void:
	_oriented_poll_t -= delta
	if _oriented_poll_t > 0.0:
		return
	_oriented_poll_t = 0.20

	if _carried >= 0 or not _has_unrescued_victims():
		_oriented_search_cue = ""
		return

	# 1. Read wall-hug search side from TactileWallContact, else quick left/right wall probe
	var side := ""
	_tactile_ref = _find_sibling(_tactile_ref, "get_contact_snapshot")
	if is_instance_valid(_tactile_ref):
		var snap: Dictionary = _tactile_ref.call("get_contact_snapshot")
		side = str(snap.get("wall_hug_side", ""))
		if side == "":
			if bool((snap.get("right", {}) as Dictionary).get("hit", false)):
				side = "right"
			elif bool((snap.get("left", {}) as Dictionary).get("hit", false)):
				side = "left"
	elif is_instance_valid(carrier) and _space() != null:
		var yaw := float(carrier.get("look_yaw"))
		var right_v := Vector3(cos(yaw), 0.0, -sin(yaw))
		var orig := player_pos + Vector3.UP * 0.85
		var hit_r := _space().intersect_ray(PhysicsRayQueryParameters3D.create(orig, orig + right_v * 1.05, WALL_MASK))
		var hit_l := _space().intersect_ray(PhysicsRayQueryParameters3D.create(orig, orig - right_v * 1.05, WALL_MASK))
		if not hit_r.is_empty():
			side = "right"
		elif not hit_l.is_empty():
			side = "left"
	if side != "":
		_oriented_search_side = side

	# 2. Compose authentic right-hand / left-hand oriented search & low-profile smoke cue
	var vis := get_victim_visibility_profile(player_pos)
	var cue := ""
	if bool(vis["in_smoke"]) and not bool(vis["below_neutral_plane"]) and not bool(vis["tic_active"]):
		cue = "UPPER SMOKE LAYER BLIND — CROUCH [C] BELOW NEUTRAL PLANE OR SCAN WITH FLIR TIC [T]!"
	elif _oriented_search_side != "":
		var hand_lbl := "RIGHT-HAND SEARCH" if _oriented_search_side == "right" else "LEFT-HAND SEARCH"
		var sweep_lbl := "sweep left into room & under windows" if _oriented_search_side == "right" else "sweep right into room & under windows"
		var hint_near := _nearest_unlocated_hearing_hint(player_pos)
		if hint_near != "":
			cue = "%s — %s" % [hand_lbl, hint_near]
		else:
			cue = "%s — keep %s glove on wall, %s" % [hand_lbl, _oriented_search_side, sweep_lbl]
	elif bool(vis["in_smoke"]):
		cue = "PRIMARY SEARCH — Anchor LEFT or RIGHT hand to wall & stay low below neutral plane!"

	_oriented_search_cue = cue
	if cue != _last_emitted_search_cue and cue != "":
		_last_emitted_search_cue = cue
		oriented_search_cue_changed.emit(_oriented_search_side, cue)


func _nearest_unlocated_hearing_hint(player_pos: Vector3) -> String:
	var best_v: Dictionary = {}
	var best_d := HEARING_RANGE_M
	for v in _victims:
		if bool(v["rescued"]) or bool(v["located"]):
			continue
		var d := player_pos.distance_to(v["pos"] as Vector3)
		if d < best_d and absf(player_pos.y - (v["pos"] as Vector3).y) <= LEVEL_TOLERANCE_M:
			best_d = d
			best_v = v
	if best_v.is_empty():
		return ""
	var yaw := float(carrier.get("look_yaw")) if is_instance_valid(carrier) else 0.0
	var fwd := Vector2(-sin(yaw), -cos(yaw))
	var right_v := Vector2(cos(yaw), -sin(yaw))
	var to_v := Vector2((best_v["pos"] as Vector3).x - player_pos.x, (best_v["pos"] as Vector3).z - player_pos.z)
	var dir_lbl := "NEARBY"
	if to_v.length_squared() > 0.04:
		var tn := to_v.normalized()
		var f_dot := fwd.dot(tn)
		var r_dot := right_v.dot(tn)
		if f_dot >= 0.45:
			dir_lbl = "AHEAD-RIGHT" if r_dot > 0.32 else ("AHEAD-LEFT" if r_dot < -0.32 else "STRAIGHT AHEAD")
		elif f_dot <= -0.45:
			dir_lbl = "BEHIND-RIGHT" if r_dot > 0.32 else ("BEHIND-LEFT" if r_dot < -0.32 else "BEHIND YOU")
		else:
			dir_lbl = "TO YOUR RIGHT" if r_dot >= 0.0 else "TO YOUR LEFT"
	var cue_src := "THERMAL SIGNATURE" if _is_tic_scanning() else ("UNCONSCIOUS SILENT" if bool(best_v.get("unconscious", false)) else "COUGHING HEARD")
	return "%s ~%.0fm %s — CROUCH LOW & SWEEP!" % [cue_src, best_d, dir_lbl]


func _apply_carrier_drag_speed() -> void:
	## Scales PlayerController walk & crouch speeds based on carried victim weight & consciousness
	## (limp unconscious drag is realistically heavier and slower than assisting a conscious victim).
	if _carried < 0 or not is_instance_valid(carrier):
		return
	if not _speed_override_active:
		var ws: Variant = carrier.get("walk_speed")
		var cs: Variant = carrier.get("crouch_speed")
		if ws != null and cs != null:
			_saved_walk_speed = float(ws)
			_saved_crouch_speed = float(cs)
			_speed_override_active = true
	if not _speed_override_active:
		return
	var mult := get_active_carry_speed_multiplier()
	var uncon := bool(_victims[_carried].get("unconscious", false))
	var crouch_mult := clampf(mult * (DRAG_CROUCH_MULT_UNCONSCIOUS / DRAG_SPEED_MULT_UNCONSCIOUS if uncon else 1.0), 0.56, 0.92)
	carrier.set("walk_speed", _saved_walk_speed * mult)
	carrier.set("crouch_speed", _saved_crouch_speed * crouch_mult)


func _restore_carrier_drag_speed() -> void:
	if not _speed_override_active:
		return
	if is_instance_valid(carrier) and _saved_walk_speed > 0.0:
		carrier.set("walk_speed", _saved_walk_speed)
		carrier.set("crouch_speed", _saved_crouch_speed)
	_speed_override_active = false
	_saved_walk_speed = -1.0
	_saved_crouch_speed = -1.0


func _notify_amr_handoff(victim_name: String, pos: Vector3, vitals: Dictionary) -> void:
	_crewmates_ref = _find_sibling(_crewmates_ref, "receive_rescued_victim_handoff")
	if is_instance_valid(_crewmates_ref):
		_crewmates_ref.call("receive_rescued_victim_handoff", victim_name, pos, vitals)


## A third-person camera squeezed up against the firefighter would end up inside the carried body.
func _hide_from_close_camera(player_pos: Vector3) -> void:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	var node: MeshInstance3D = _victims[_carried]["node"]
	node.visible = cam == null or Vector2(cam.global_position.x - player_pos.x, cam.global_position.z - player_pos.z).length() > 0.95


## Called by the thermal camera when a victim shows up in its viewfinder.
func notify_tic_spotted(victim_name: String) -> void:
	for v in _victims:
		if v["name"] == victim_name and not bool(v["rescued"]):
			_locate(v, "FLIR K65 TIC")


func _locate(v: Dictionary, via: String = "") -> void:
	if bool(v["located"]):
		return
	v["located"] = true
	if via != "":
		v["spotted_via"] = via
	victim_located.emit(str(v["name"]), v["pos"])


# =============================================================================
# VOICE
# =============================================================================

func _build_voice() -> void:
	_voice = AudioStreamPlayer3D.new()
	_voice.name = "VictimVoice"
	_voice.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
	_voice.volume_db = -3.0
	_voice.unit_size = 4.0
	_voice.max_distance = HEARING_RANGE_M + 8.0
	add_child(_voice)
	_sounds = [_synth_cough(), _synth_call()]


func _call_out(v: Dictionary) -> void:
	if not is_inside_tree():
		return
	_voice.global_position = (v["pos"] as Vector3) + Vector3.UP * 0.3
	_voice.stream = _sounds[0 if _rng.randf() < 0.65 else 1]
	var cohb := float(v.get("cohb_pct", COHB_BASELINE_PCT))
	_voice.volume_db = lerpf(-2.5, -10.0, clampf(cohb / 45.0, 0.0, 1.0))
	_voice.pitch_scale = _rng.randf_range(0.94, 1.08) * (1.10 if int(v["slot"]) == 0 else 0.92)
	_voice.play()


## Three weakening coughs: a noise burst over a short glottal buzz, low-passed as if through a door.
func _synth_cough() -> AudioStreamWAV:
	var out := PackedFloat32Array()
	out.resize(int(AUDIO_RATE * 1.45))
	var rng := RandomNumberGenerator.new()
	rng.seed = 39
	for burst: Array in [[0.02, 1.0], [0.40, 0.75], [0.92, 0.5]]:
		var lp := 0.0
		var lp2 := 0.0
		var phase := 0.0
		var start := int(float(burst[0]) * AUDIO_RATE)
		for i in range(int(AUDIO_RATE * 0.34)):
			var t := float(i) / AUDIO_RATE
			var env := minf(t / 0.012, 1.0) * exp(-t * 13.0)
			phase += lerpf(210.0, 120.0, minf(t / 0.2, 1.0)) / AUDIO_RATE
			lp += (rng.randf_range(-1.0, 1.0) * 0.9 + (fposmod(phase, 1.0) - 0.5) * 0.9 - lp) * 0.27
			lp2 += (lp - lp2) * 0.34
			out[start + i] += lp2 * env * float(burst[1]) * 1.9
	return _wav(out)


## A weak two-syllable "he-elp": glottal pulses through three vowel resonances.
func _synth_call() -> AudioStreamWAV:
	var n := int(AUDIO_RATE * 1.15)
	var out := PackedFloat32Array()
	out.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 911
	var phase := 0.0
	var y1 := [0.0, 0.0, 0.0]
	var y2 := [0.0, 0.0, 0.0]
	var lp := 0.0
	for i in range(n):
		var t := float(i) / AUDIO_RATE
		phase += (172.0 + 26.0 * sin(PI * minf(t / 0.9, 1.0)) + 3.0 * sin(TAU * 5.2 * t)) / AUDIO_RATE
		var src := pow(1.0 - fposmod(phase, 1.0), 3.0) - 0.25 + rng.randf_range(-0.35, 0.35)
		var env := smoothstep(0.0, 0.10, t) * (1.0 - smoothstep(0.62, 1.05, t)) * (1.0 - 0.45 * exp(-pow((t - 0.36) / 0.05, 2.0)))
		var mix := 0.0
		for f in range(3):
			var hz: float = [520.0, 1500.0, 2350.0][f]
			var r := exp(-PI * (90.0 + 50.0 * f) / AUDIO_RATE)
			var y: float = (1.0 - r) * src + 2.0 * r * cos(TAU * hz / AUDIO_RATE) * y1[f] - r * r * y2[f]
			y2[f] = y1[f]
			y1[f] = y
			mix += y * [1.0, 0.45, 0.15][f]
		lp += (mix - lp) * 0.42
		out[i] = lp * env
	return _wav(out)


static func _wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var peak := 0.001
	for s in samples:
		peak = maxf(peak, absf(s))
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		bytes.encode_s16(i * 2, int(samples[i] / peak * 0.8 * 32767.0))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = AUDIO_RATE
	wav.data = bytes
	return wav
