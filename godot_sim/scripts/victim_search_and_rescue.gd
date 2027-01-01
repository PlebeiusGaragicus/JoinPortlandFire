class_name VictimSearchAndRescue
extends Node3D
## V13-A3 PRIMARY SEARCH & VICTIM CARRY-OUT
##   - 1-2 unconscious civilians on the real interior floor of the burning compartment, clear of walls, stairs and furniture,
##     in a spot that can be walked to from the front door.
##   - Muffled coughs & weak calls lead the search; the FLIR K65 (TacticalToolsController) reads get_victim_heat_signatures().
##   - [E] shoulder carry, [E] hand-over at the emerald EMS triage ring, which only shows while someone is being carried.
## Cost: 1 draw call per victim + 1 for the ring. No shadows, lights, particles or imported audio.
##
## WIRING (main.gd): setup() once; spawn_victims_for_fire() after ignite_structure_at(); every frame
##   update_rescue(player.global_position, player.get_victim_carry_anchor(), delta); clear_victims() with the incident.

signal victim_located(victim_name: String, pos: Vector3)
signal victim_picked_up(victim_name: String)
signal victim_rescued(victim_name: String, remaining: int)
signal all_victims_rescued(address: String, count: int)

const PED_GLB := "res://assets_v4/anim_pedestrian_casual.glb"
const MAX_VICTIMS: int = 2
const PICKUP_RANGE_M: float = 2.6
const TRIAGE_RANGE_M: float = 3.6
const LOCATE_RANGE_M: float = 4.5
const HEARING_RANGE_M: float = 14.0
const LEVEL_TOLERANCE_M: float = 2.2             # a player on the roof or upstairs is not beside the victim
const WALL_MARGIN_M: float = 0.45
const FURNITURE_MARGIN_M: float = 0.06
const SURVIVAL_SEC: float = 210.0                # 100 -> 0 in flashover heat
const BODY_TEMP_C: float = 37.5
const LIFT_SEC: float = 0.65
const DRAW_DIST: float = 140.0
const MAT_THICK: float = 0.03
const GRID_M: float = 0.25
const WALKER_RADIUS_M: float = 0.28
const GROUND_MASK: int = 1
const WALL_MASK: int = 2
const SOLID_MASK: int = 2 | 4 | 16
const AUDIO_RATE: int = 16000
const FLAT_PARTS: Array[String] = ["rug", "rug_small", "runner", "WoodTrim", "WallArt", "Curtains"]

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

const RING_SHADER := "
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
void fragment() {
	float breathe = 0.78 + 0.22 * sin(TIME * 2.6);
	float rise = 0.80 + 0.20 * sin(TIME * 3.4 - UV.y * 9.0);
	ALBEDO = vec3(0.05, 0.95, 0.46) * (1.15 + 0.55 * breathe);
	ALPHA = COLOR.a * breathe * rise;
}
"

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
var _lift: float = 1.0
var _lift_from: Transform3D = Transform3D.IDENTITY
var _sway: float = 0.0                           # phase, runs with the ground covered
var _sway_w: float = 0.0                         # 0 standing still .. 1 walking
var _sway_speed: float = 0.0
var _sway_at: Vector2 = Vector2.INF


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
# SPAWNING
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
		var spot: Variant = _find_floor_spot(info, rooms, (found["mesh"] as Mesh).get_aabb().size)
		if spot == null:
			break                                    # a studio with no clean floor left for a second person
		var xf: Transform3D = spot
		var node := _nodes[i]
		node.mesh = found["mesh"]
		_place(node, xf)
		node.visible = true
		_victims.append({
			"name": NAMES[(first_name + i * 3) % NAMES.size()], "slot": i, "pos": xf.origin, "xf": xf, "node": node,
			"joints": xf * (found["joints"] as PackedVector3Array), "health": 100.0,
			"located": false, "carried": false, "rescued": false,
		})
	_triage = _find_triage_spot(info)
	_place(_ring, _triage)
	return get_victims()


func clear_victims() -> void:
	_victims.clear()
	_carried = -1
	_address = ""
	_heat_rate = 0.0
	_lift = 1.0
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


## Everything standing on the burning floor, as rectangles in the compartment frame, and the floor area reachable from the
## front door. {"solid": Array[Rect2], "walls": Array[Rect2], "reach": {Vector2i: true}}; empty without furnished interiors.
func _read_floorplan(info: Dictionary) -> Dictionary:
	var out := {"solid": [] as Array[Rect2], "walls": [] as Array[Rect2], "reach": {}}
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
	for f in it.footprints:
		if str(f["part"]) in FLAT_PARTS or absf(float(f["y"]) - float(info["floor_y"])) > 0.6 or float(f.get("y0", 0.0)) > 1.0:
			continue
		var r := _map_rect(to_room, f["rect"])
		if not r.intersects(room):
			continue
		(out["solid"] as Array[Rect2]).append(r)
		if str(f["part"]) == "DrywallWalls" or str(f["part"]) == "StairSteps":
			(out["walls"] as Array[Rect2]).append(r)
	if not it.doors_local.is_empty():
		var door := to_room * Vector3(it.doors_local[0].x, 0.0, it.doors_local[0].y)
		out["reach"] = _flood(out["solid"], half, Vector2(door.x, door.z))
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
	## Transform3D, or null when a second victim would have to lie in the furniture.
	var frame: Transform3D = info["frame"]
	var half: Vector2 = info["half"]
	var floor_y: float = info["floor_y"]
	var inv := frame.affine_inverse()
	# [what to keep clear of, wall margin, distance between victims]. Studios are too cramped for the first; walls alone is last.
	for tier: Array in [[rooms["solid"], WALL_MARGIN_M, 2.2], [rooms["solid"], 0.22, 1.2], [rooms["walls"], 0.22, 1.2]]:
		var obstacles: Array[Rect2] = tier[0]
		if not _victims.is_empty() and not is_same(obstacles, rooms["solid"]):
			return null
		var options: Array[Dictionary] = []
		for n in range(260):
			var turned := n % 2 == 1
			var e := Vector2(body.z, body.x) * 0.5 if turned else Vector2(body.x, body.z) * 0.5
			var span := half - e - Vector2.ONE * float(tier[1])
			if span.x <= 0.0 or span.y <= 0.0:
				continue
			var at := Vector2(_rng.randf_range(-span.x, span.x), _rng.randf_range(-span.y, span.y))
			var box := Rect2(at - e, e * 2.0)
			var test := box.grow(FURNITURE_MARGIN_M)
			var free := _reachable(rooms["reach"], half, at)
			for r in obstacles:
				if not free or r.intersects(test):
					free = false
					break
			for v in _victims:
				var q := inv * (v["pos"] as Vector3)
				if free and Vector2(q.x, q.z).distance_to(at) < float(tier[2]):
					free = false
			if not free:
				continue
			# Spread the victims over the house, away from the seat of the fire
			var score := _rng.randf() * 2.0
			for v in _victims:
				var q := inv * (v["pos"] as Vector3)
				score += minf(Vector2(q.x, q.z).distance_to(at), 7.0)
			score += minf(_fire_distance(frame * Vector3(at.x, 0.0, at.y)), 4.0)
			options.append({"at": at, "turned": turned, "score": score})
		options.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
		for o in options.slice(0, 24):
			var at: Vector2 = o["at"]
			var yaw := (PI * 0.5 if bool(o["turned"]) else 0.0) + (PI if _rng.randf() < 0.5 else 0.0)
			var xf := Transform3D(frame.basis * Basis(Vector3.UP, yaw), frame * Vector3(at.x, 0.0, at.y))
			xf.origin.y = floor_y
			if _is_clear(xf * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.32, 0.0)), Vector3(body.x, 0.44, body.z)):
				return xf
	# Nothing fits a whole body: the middle of the compartment is at least inside and on the floor
	return Transform3D(frame.basis, Vector3(frame.origin.x, floor_y, frame.origin.z)) if _victims.is_empty() else null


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


func _find_triage_spot(info: Dictionary) -> Transform3D:
	## 10-13 m out from the facade that faces Engine 9 when it is on scene, otherwise the nearest street.
	var frame: Transform3D = info["frame"]
	var outer: Rect2 = info["outer"]
	var mid := outer.get_center()
	var centre := frame * Vector3(mid.x, 0.0, mid.y)
	var aim := _nearest_street(centre)
	var engine: Node3D = fire_engine.call("_find_engine9") if fire_engine.has_method("_find_engine9") else null
	if engine != null and engine.is_inside_tree() and Vector2(engine.global_position.x - centre.x, engine.global_position.z - centre.z).length() < 45.0:
		aim = engine.global_position
	var to := frame.basis.inverse() * (aim - centre)
	var first := Vector2(signf(to.x), 0.0) if absf(to.x) - outer.size.x * 0.5 > absf(to.z) - outer.size.y * 0.5 else Vector2(0.0, signf(to.z))
	# Side streets are not in the lane data, so the nearest known street may lie behind a neighbour's house. Then try the
	# street-door side (+Z) and the other facades.
	var facades: Array[Vector2] = []
	for f: Vector2 in [first, Vector2(0.0, 1.0), Vector2(1.0, 0.0), Vector2(-1.0, 0.0), Vector2(0.0, -1.0)]:
		if f != Vector2.ZERO and not facades.has(f):
			facades.append(f)
	var near: Array = fire_engine.call("get_buildings_near", centre, outer.size.length() + 34.0) if fire_engine.has_method("get_buildings_near") else []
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
# QUERIES
# =============================================================================

func get_victims() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for v in _victims:
		out.append({"name": v["name"], "pos": v["pos"], "health": v["health"], "located": v["located"], "carried": v["carried"], "rescued": v["rescued"]})
	return out


## The documented keys plus "located", "carried" and "joints": world positions in JOINTS order, for drawing a body shape.
## "alive" turns false when a victim has gone into arrest; they stay warm and can still be rescued.
func get_victim_heat_signatures() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for v in _victims:
		out.append({
			"pos": (v["pos"] as Vector3) + Vector3.UP * 0.16, "temp_c": BODY_TEMP_C, "alive": float(v["health"]) > 0.0,
			"rescued": v["rescued"], "name": v["name"], "located": v["located"], "carried": v["carried"], "joints": v["joints"],
		})
	return out


func get_rescue_status() -> Dictionary:
	var rescued := 0
	for v in _victims:
		rescued += int(bool(v["rescued"]))
	return {
		"total": _victims.size(), "rescued": rescued, "carrying": _carried >= 0,
		"carrying_name": str(_victims[_carried]["name"]) if _carried >= 0 else "",
		"triage_pos": _triage.origin if not _victims.is_empty() else Vector3.ZERO,
	}


func is_carrying() -> bool:
	return _carried >= 0


func get_prompt_for_player(player_pos: Vector3) -> Dictionary:
	if _carried >= 0:
		var who := str(_victims[_carried]["name"])
		var d := _triage_distance(player_pos)
		if d <= TRIAGE_RANGE_M:
			return {"found": true, "prompt": "[E] Transfer %s to AMR Triage / Stryker Stretcher!" % who, "kind": "triage_transfer"}
		return {"found": true, "prompt": "CARRYING %s — Exit to Emerald EMS Triage Zone (%.0f m)" % [who, d], "kind": "carrying"}
	var i := _victim_in_reach(player_pos)
	if i >= 0:
		return {"found": true, "prompt": "[E] Rescue Carry %s (Primary Search)" % str(_victims[i]["name"]), "kind": "victim_pickup"}
	return {"found": false, "prompt": "", "kind": ""}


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


## No lifting people through drywall. Two heights, so that a sofa in between does not count as a wall.
func _walled_off(p: Vector3, victim: Vector3) -> bool:
	var space := _space()
	if space == null:
		return false
	for h: float in [0.45, 1.35]:
		if space.intersect_ray(PhysicsRayQueryParameters3D.create(p + Vector3.UP * 1.35, victim + Vector3.UP * h, WALL_MASK)).is_empty():
			return false
	return true


# =============================================================================
# CARRY & HAND-OVER
# =============================================================================

func interact(player_pos: Vector3) -> Dictionary:
	if _carried >= 0:
		var who := str(_victims[_carried]["name"])
		if _triage_distance(player_pos) <= TRIAGE_RANGE_M:
			return _transfer()
		# Both arms are busy: claim the key so that no prop or valve is grabbed on the way out
		return {"consumed": true, "action": "carrying", "victim_name": who, "carrying": true,
			"msg": "Carrying %s — get to the emerald EMS triage zone!" % who}
	var i := _victim_in_reach(player_pos)
	if i < 0:
		return {"consumed": false, "action": "", "victim_name": "", "carrying": false, "msg": ""}
	var v := _victims[i]
	_locate(v)
	_carried = i
	v["carried"] = true
	_lift = 0.0
	_lift_from = v["xf"]
	_ring.visible = true
	if _voice != null:
		_voice.stop()
	if audio_manager != null and is_instance_valid(audio_manager) and audio_manager.has_method("play_turnout_rustle"):
		audio_manager.call("play_turnout_rustle")
	victim_picked_up.emit(str(v["name"]))
	return {"consumed": true, "action": "picked_up", "victim_name": v["name"], "carrying": true,
		"msg": "VICTIM FOUND — carrying %s out to EMS triage!" % v["name"]}


func _transfer() -> Dictionary:
	var v := _victims[_carried]
	var side := -0.62 if int(v["slot"]) == 0 else 0.62
	_settle(v, "recovery", _triage * Transform3D(Basis.IDENTITY, Vector3(side if _victims.size() > 1 else 0.0, 0.0, 0.0)))
	v["rescued"] = true
	_ring.visible = false
	var remaining := 0
	for other in _victims:
		remaining += int(not bool(other["rescued"]))
	var who := str(v["name"])
	var total := _victims.size()
	var addr := _address
	victim_rescued.emit(who, remaining)
	if remaining == 0:
		all_victims_rescued.emit(addr, total)
	return {"consumed": true, "action": "transferred", "victim_name": who, "carrying": false,
		"msg": "%s transferred to AMR — %s" % [who, "PRIMARY SEARCH ALL CLEAR!" if remaining == 0 else "%d victim still inside!" % remaining]}


## Lays the carried victim down where the player stands (boarding the rig, teleporting). They can be picked up again.
func set_down_victim(player_pos: Vector3) -> void:
	if _carried < 0:
		return
	_settle(_victims[_carried], "found", Transform3D(_triage.basis, player_pos))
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


func _process(_delta: float) -> void:
	if _carried >= 0 and carrier != null and is_instance_valid(carrier) and carrier.is_inside_tree():
		update_carry_transform(_anchor_of(carrier))


func update_carry_transform(anchor: Transform3D) -> void:
	if _carried < 0:
		return
	var v := _victims[_carried]
	var node: MeshInstance3D = v["node"]
	# Limp weight rolls with each step. Somebody standing still holds it still.
	var xf := anchor * Transform3D(Basis(Vector3.RIGHT, sin(_sway) * 0.025 * _sway_w) * Basis(Vector3.BACK, sin(_sway * 0.5) * 0.02 * _sway_w), Vector3.ZERO)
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
# FRAME UPDATE
# =============================================================================

func update_rescue(player_pos: Vector3, carry_anchor: Transform3D, delta: float) -> void:
	if _victims.is_empty():
		return
	_heat_poll -= delta
	if _heat_poll <= 0.0:
		_heat_poll = 0.5
		_heat_rate = _read_heat()
	if _carried >= 0:
		_lift = minf(_lift + delta / LIFT_SEC, 1.0)
		_step_sway(player_pos, delta)
		update_carry_transform(carry_anchor)
		_hide_from_close_camera(player_pos)

	var caller := -1
	var caller_d := HEARING_RANGE_M
	for i in range(_victims.size()):
		var v := _victims[i]
		if bool(v["rescued"]) or bool(v["carried"]):
			continue
		v["health"] = maxf(float(v["health"]) - 100.0 / SURVIVAL_SEC * _heat_rate * delta, 0.0)
		if bool(v["located"]):
			continue
		var d := player_pos.distance_to(v["pos"])
		if d <= LOCATE_RANGE_M and absf(player_pos.y - (v["pos"] as Vector3).y) <= LEVEL_TOLERANCE_M:
			_locate(v)
		elif d <= caller_d and float(v["health"]) > 0.0:
			caller_d = d
			caller = i
	if caller >= 0:
		_call_wait -= delta
		if _call_wait <= 0.0:
			_call_wait = _rng.randf_range(5.0, 8.0)
			_call_out(_victims[caller])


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


func _read_heat() -> float:
	var info := _compartment()
	if not bool(info.get("active", false)) or bool(info.get("extinguished", false)):
		return 0.0
	if bool(info["flashover"]):
		return 1.0 if float(info["room_avg_temp_c"]) > 120.0 else 0.2      # knocked down, still smoky
	return clampf((float(info["room_avg_temp_c"]) - 60.0) / 300.0, 0.0, 0.7)


## A third-person camera squeezed up against the firefighter would end up inside the carried body.
func _hide_from_close_camera(player_pos: Vector3) -> void:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	var node: MeshInstance3D = _victims[_carried]["node"]
	node.visible = cam == null or Vector2(cam.global_position.x - player_pos.x, cam.global_position.z - player_pos.z).length() > 0.95


## Called by the thermal camera when a victim shows up in its viewfinder.
func notify_tic_spotted(victim_name: String) -> void:
	for v in _victims:
		if v["name"] == victim_name and not bool(v["rescued"]):
			_locate(v)


func _locate(v: Dictionary) -> void:
	if bool(v["located"]):
		return
	v["located"] = true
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
