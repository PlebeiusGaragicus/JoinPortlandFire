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
const VIS_END := 120.0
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

var livery: Node3D
var placed_count: int = 0

var _z0: float = 48.60
var _is_setup: bool = false
var _body: StaticBody3D
var _mat_steel: StandardMaterial3D
var _mat_red: StandardMaterial3D
var _mat_top: StandardMaterial3D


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
	_populate_east_pier()
	_populate_south_wall()
	_populate_scba_bench()
	_populate_hose_rack()
	_populate_exhaust_drops()
	print("[PFR Gear] Livery attached: %s | Station 9 props placed: %d" % [livery != null, placed_count])


# --- ENGINE 9 -------------------------------------------------------------------------------------

func _attach_livery(e9: Engine9Controller) -> void:
	if e9 == null:
		push_warning("PFRStation9Gear: no Engine 9 supplied, livery skipped")
		return
	if e9.visual_pivot == null:   # visual_pivot is created in Engine 9's _ready()
		e9.ready.connect(_attach_livery.bind(e9), CONNECT_ONE_SHOT)
		return
	livery = _instance("pfr_engine9_livery_kit.glb")
	if livery == null:
		return
	livery.name = "PFR_Engine9_LiveryKit"
	e9.visual_pivot.add_child(livery)
	_configure(livery, LAYER_EXTERIOR, 0.0)   # No cull range: must never vanish before the truck does


# --- STATION 9 ------------------------------------------------------------------------------------

func _populate_north_wall() -> void:
	# Tool board above the Bay 2 workbench
	_place("pfr_tool_rack_board.glb", Vector3(-9.50, WORKBENCH_TOP_Y + 0.14, NORTH_WALL_Z))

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

	# Two extension ladders racked on the open wall east of the cabinet
	_place("pfr_ground_ladder.glb", Vector3(-0.60, 1.25, NORTH_WALL_Z))
	_place("pfr_ground_ladder.glb", Vector3(-0.60, 2.15, NORTH_WALL_Z))


func _populate_east_pier() -> void:
	var irons := _group(Vector3(EAST_PIER_X, 1.15, -7.10), -90.0)
	_married_irons(irons)
	var axe := _group(Vector3(EAST_PIER_X, 1.15, -7.72), -90.0)
	_mount_tool(axe, "pfr_fire_axe.glb", 0.0)


func _populate_south_wall() -> void:
	# Ladder on brackets above the Bay 1 turnout lockers
	_place("pfr_ground_ladder.glb", Vector3(-9.55, 2.95, SOUTH_WALL_Z), 180.0)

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
	_legs(c, w, d, h)
	for sy: float in [0.22, 0.78, 1.34]:
		_box(self, c + Vector3(0.0, sy - 0.015, 0.0), Vector3(w - 0.04, 0.03, d - 0.02), _mat_steel)
		for s: float in [-1.0, 1.0]:
			_box(self, c + Vector3(0.0, sy - 0.02, s * (d * 0.5 - 0.015)), Vector3(w, 0.06, 0.03), _mat_red)
		_place("pfr_hose_stack.glb", c + Vector3(-0.02, sy, 0.0))
	_solid(c + Vector3(0.0, h * 0.5, 0.0), Vector3(w, h, d))


func _populate_exhaust_drops() -> void:
	## Trolley tops meet the ceiling rails; nozzles turn west (-X) toward the tailpipes.
	## Bay 1's rail runs just north of the driving lane, so Engine 9 backs in alongside the hose, not through it.
	for p: Vector2 in [Vector2(-5.60, BAY1_RAIL_Z), Vector2(-5.40, BAY2_RAIL_Z)]:
		var drop := _place("pfr_plymovent_drop.glb", Vector3(p.x, 0.0, p.y))
		if drop:
			drop.position.y = _z0 + EXHAUST_RAIL_Y - _top_of(drop)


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
	_mat_red = StandardMaterial3D.new()
	_mat_red.albedo_color = Color(0.62, 0.05, 0.06)
	_mat_red.roughness = 0.35
	_mat_top = StandardMaterial3D.new()
	_mat_top.albedo_color = Color(0.66, 0.68, 0.70)
	_mat_top.metallic = 0.85
	_mat_top.roughness = 0.38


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
	_configure(inst, LAYER_WORLD, VIS_END)
	parent.add_child(inst)
	placed_count += 1
	return inst


func _group(rel_pos: Vector3, yaw_deg: float) -> Node3D:
	var g := Node3D.new()
	g.position = rel_pos + Vector3(0.0, _z0, 0.0)
	g.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	add_child(g)
	return g


func _configure(node: Node, layer_mask: int, vis_end: float) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.layers = layer_mask
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		if vis_end > 0.0:
			gi.visibility_range_end = vis_end
			gi.visibility_range_end_margin = vis_end * 0.10
	for c in node.get_children():
		_configure(c, layer_mask, vis_end)


func _box(parent: Node3D, pos: Vector3, size: Vector3, mat: Material) -> void:
	## Parented to self: pos.y is relative to st9_z0. Parented to a group: pos is local to it.
	var bm := BoxMesh.new()
	bm.size = size
	bm.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = bm
	mi.position = pos + (Vector3(0.0, _z0, 0.0) if parent == self else Vector3.ZERO)
	_configure(mi, LAYER_WORLD, VIS_END)
	parent.add_child(mi)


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
