class_name Engine9Compartments
extends Node3D
## V10-B ENGINE 9 WORKING COMPARTMENTS, CROSSLAY & RIG TOOLS
##   - Six side bays (L1-L3 driver, R1-R3 officer), a rear equipment bay and the crosslay hose bed
##   - Real openings: the Pierce shell and livery are cut at runtime along the roll-up doors modelled on the shell.
##     Each cut-out piece of livery (belt stripe, chevrons) is re-hung on its door, so markings stay lined up.
##   - Parented to `engine9.visual_pivot` on Layer 2: on-foot, chase and mirror cameras see it, the cab camera does not
##
## Usage (after Engine 9 is in the tree and, ideally, after PFRStation9Gear.setup):
##   var rig := Engine9Compartments.new()
##   rig.setup(engine9, audio_mgr)          # parents itself to engine9.visual_pivot
##   rig.interact(player.global_position, held_tool_id)
##   rig.update_deployed_hoseline(rig.get_nozzle_inlet(hand_pos), held_tool_id == "hoseline", spraying)
##
## Hand-held `tool_node`: origin on the grip, axes as in the tool's GLB (shaft +Y with the head up, axe blade -X;
## the nozzle fires toward -Z). FirefighterCharacterAAA.attach_tool_visual() accepts these nodes as they are.
## GLBs come from scripts/build_v10_engine9_compartments.py and scripts/build_v11_hose_and_nyhook.py.
##
## V11: two 200 ft preconnects (red #1, blue #2), New York hook in L3, hydrant wrench in L1 and R1, open rear supply bed.
##   - Both nozzles are handed out as tool id "hoseline", the only id PlayerController sprays with. `line_id` in the result
##     ("preconnect_1" / "preconnect_2") and `active_line_id` tell them apart. "hoseline_1" / "hoseline_2" also work as held ids.
##   - Preconnects come from L1, or straight off the crosslay from either side of the rig (compartment_id "CROSSLAY"):
##     look up at a hose end, or stand at the pillar between the first two doors.
##   - ModularHoseSystem sets `external_hose` and draws the hose itself; update_deployed_hoseline() is then a no-op.
##
## V15: solid parts from scripts/build_v15_engine9_solid_mass.py. Nothing on a door is ever scaled in height.
##   - Each door is one MultiMesh of 52 mm slats. They ride up the jamb channels and wind onto the drum behind the hood.
##     Belt stripe and chevrons are cut per slat and skinned to the same path, so they bend with the door.
##   - The fused wheels are cut out of the shell and replaced by four turning ones. Call once per frame while Engine 9 exists:
##       rig.update_wheels(engine9.speed_mps, engine9.steer_angle, delta)

signal hoseline_taken(line_id: String, side: int)      # side: -1 driver, +1 officer
signal hoseline_returned(line_id: String)
signal compartment_door_changed(bay_id: String, is_open: bool)

const DIR := "res://assets_v4/"
const BAY_GLB := "e9_compartment_bay.glb"
const SLAT_GLB := "v15_e9_slat_segment.glb"
const BAR_GLB := "v15_e9_door_bottom_bar.glb"
const FRAME_GLB := "v15_e9_bay_mass_frame.glb"
const BODY_GLB := "v15_e9_rear_body_mass.glb"
const WHEEL_FRONT_GLB := "v15_e9_wheel_front.glb"
const WHEEL_REAR_GLB := "v15_e9_wheel_rear_dual.glb"
const CROSSLAY_GLB := "e9_crosslay_hosebed.glb"
const NOZZLE_GLB := "e9_water_nozzle.glb"
const REAR_BED_GLB := "rear_hosebed_supply.glb"

const LAYER_EXTERIOR := 2      # Same layer as the Pierce shell: excluded from the driver's cab camera
const LAYER_WORLD := 1         # Tools leave the rig once they are in a firefighter's hands
const REACH_M := 2.85          # Generous zero-friction reach with smart camera-facing tool priority
const DOOR_TIME := 0.70        # Long enough to see the slats run up and over the drum
const LIGHT_POOL := 3          # One light per open bay, for the bays nearest the camera
const INTERIOR_SHOW_T := 0.02  # Door fraction from which a bay's contents are drawn: the bar has lifted 2 mm by then
const STOCK_VIS_END := 28.0    # Racked tools, shelves and brackets. The cavity walls stay, or an open bay would show through
const STOCK_VIS_MARGIN := 2.0

const BAY_GLB_D := 0.52

# Dimensions shared with build_v15_engine9_solid_mass.py, marked [gd] there
const SLAT_H := 0.052
const SLAT_Z := -0.027         # Slat mid-plane behind the truck skin
const BAR_H := 0.078
const BAR_FACE := Vector2(0.023, 0.058)               # Flat part of the bottom bar that can carry livery
const HOOD_DROP := 0.140       # Lower edge of the hood as modelled, below the top of the opening
const DRUM_MODEL_R := 0.128
const BODY_BASE := 0.200
const TEX_PER_M := {"metal": 2.0, "tread": 5.0}
# Outer face of a slat: (height on the slat, distance in front of its mid-plane)
const SLAT_FACE: Array[Vector2] = [Vector2(0.0036, 0.0060), Vector2(0.0078, 0.0098), Vector2(0.0170, 0.0110), Vector2(0.0205, 0.0082),
	Vector2(0.0245, 0.0082), Vector2(0.0280, 0.0110), Vector2(0.0420, 0.0100), Vector2(0.0474, 0.0056)]

# Door motion
const SILL_Y := 0.003          # The closed door rests on the scuff plate
const COIL_PITCH := 0.0245     # Radius lost per turn on the drum: slat depth plus clearance
const COIL_CORE := 0.030
const DRUM_CLEAR := 0.018      # From the coil's centre line to the outside of the housing
const DRUM_GAP := 0.012        # Housing to compartment ceiling
const DECAL_LIFT := 0.0016     # Livery film in front of the slat face
const DECALS := ["white", "gold", "chevrons", "red"]  # Livery materials that are film on a door; the rest is backing structure

# Wheels. `cut_*` bounds what is removed from the shell, in visual_pivot space
const ARCH_Y := 0.56
const ARCH_CUT_R := 0.725
const KINGPIN := 0.080         # Steering axis, inboard of the front tyre's centre
const AXLE_BASE := 4.86
const MAX_VISUAL_STEER := 0.65
const AXLES := [
	{"id": "F", "z": -2.40, "x": 0.885, "file": WHEEL_FRONT_GLB, "part": "Wheel_Front", "cut_x": 0.390, "flap_x": 0.600},
	{"id": "R", "z": 2.46, "x": 0.7125, "file": WHEEL_REAR_GLB, "part": "Wheel_RearDual", "cut_x": 0.200, "flap_x": 0.380},
]

# Measured on engine9_exterior_pierce.glb at the scale used by engine9_controller.gd
const SIDE_FACE_X := 1.070
const REAR_FACE_Z := 4.715     # Front of the livery kit's chevron panel
const BED_POS := Vector3(0.0, 2.845, 0.36)
const CROSSLAY_Z := [0.188, 0.532]                    # Red front bay, blue rear bay
const CROSSLAY_AIM := 0.34                            # Generous ~19.5 deg magnetic cone when looking up at crosslay ends
# The supply bed is sunk into the rear deck above the chevrons: opening cut through the shell, and the bed's floor centre
const REAR_BED_CUT := AABB(Vector3(-0.730, 2.60, 3.437), Vector3(1.460, 0.52, 1.136))
const REAR_BED_POS := Vector3(0.0, 2.455, 4.005)
const LIVERY_BED := AABB(Vector3(-0.95, 2.832, 0.0), Vector3(1.90, 0.50, 0.725))   # V8 crosslay replaced by ours

const TOOLS := {
	"hoseline": {"name": "200ft 1.75\" Preconnect #1 (Red)", "file": NOZZLE_GLB, "grip": Vector3(0.0, 0.085, 0.0)},
	"hoseline_2": {"name": "200ft 1.75\" Preconnect #2 (Blue)", "file": NOZZLE_GLB, "grip": Vector3(0.0, 0.085, 0.0)},
	"fire_axe": {"name": "Pickhead Fire Axe", "file": "pfr_fire_axe.glb", "grip": Vector3(0.0, 0.42, 0.0)},
	"halligan": {"name": "Halligan Bar", "file": "pfr_halligan_bar.glb", "grip": Vector3(0.0, 0.38, 0.0)},
	"pike_pole": {"name": "6-ft Pike Pole", "file": "pfr_pike_pole.glb", "grip": Vector3(0.0, 0.78, 0.0)},
	"ny_hook": {"name": "6-ft New York Hook", "file": "pfr_ny_roof_hook.glb", "grip": Vector3(0.0, 0.92, 0.0)},
	"extinguisher": {"name": "Fire Extinguisher", "file": "fire_extinguisher.glb", "grip": Vector3(0.0, 0.60, 0.0)},
	"hydrant_wrench": {"name": "Hydrant Wrench", "file": "e9_hydrant_wrench.glb", "grip": Vector3(-0.130, 0.09, 0.034)},
	"traffic_cone": {"name": "Traffic Cone", "file": "traffic_cone_orange.glb", "grip": Vector3(0.0, 0.62, 0.0)},
	"flathead_axe": {"name": "Flathead Axe", "file": "pfr_fire_axe_flathead.glb", "grip": Vector3(0.0, 0.42, 0.0)},
	"holmatro": {"name": "Holmatro Jaws of Life", "file": "v12_holmatro_spreader.glb", "grip": Vector3.ZERO},
}

const LINE_IDS := {"hoseline": "preconnect_1", "hoseline_2": "preconnect_2"}     # rack slot -> pump discharge
const TOOL_SHORT_NAMES := {
	"hoseline": "Preconnect #1",
	"hoseline_2": "Preconnect #2",
	"fire_axe": "Pickhead Axe",
	"halligan": "Halligan",
	"pike_pole": "Pike Pole",
	"ny_hook": "NY Roof Hook",
	"extinguisher": "Extinguisher",
	"hydrant_wrench": "Hydrant Wrench",
	"traffic_cone": "Traffic Cones",
	"flathead_axe": "Flathead Axe",
	"holmatro": "Holmatro Jaws",
}
const TOOL_PREVIEW_PRIORITY := {
	"holmatro": 0,
	"hoseline": 1,
	"hoseline_2": 2,
	"fire_axe": 3,
	"halligan": 4,
	"pike_pole": 5,
	"ny_hook": 6,
	"hydrant_wrench": 7,
	"flathead_axe": 8,
	"traffic_cone": 9,
	"extinguisher": 10,
}

# side: -1 driver, +1 officer, 0 rear. u0..u1 runs along the truck's Z (X for the rear bay), y0..y1 is height.
# Openings follow the doors on the shell. Officer doors stop below the belt stripe to clear the ground ladder,
# and R3 sits behind the rear wheel because ladder and tyre leave no room for a door at Z = +2.65.
const BAYS := [
	{"id": "L1", "label": "Crosslay & Attack Line", "side": -1, "u0": -0.545, "u1": 0.470, "y0": 0.745, "y1": 2.270, "depth": 0.52},
	{"id": "L2", "label": "Forcible Entry", "side": -1, "u0": 0.660, "u1": 1.660, "y0": 0.745, "y1": 2.270, "depth": 0.52},
	{"id": "L3", "label": "Overhaul & Ceiling", "side": -1, "u0": 1.890, "u1": 3.080, "y0": 1.545, "y1": 2.270, "depth": 0.52},
	{"id": "R1", "label": "Hydrant & Supply", "side": 1, "u0": -0.545, "u1": 0.470, "y0": 0.745, "y1": 1.515, "depth": 0.52},
	{"id": "R2", "label": "Safety & Traffic", "side": 1, "u0": 0.660, "u1": 1.660, "y0": 0.745, "y1": 1.515, "depth": 0.52},
	{"id": "R3", "label": "Extrication & Tool Rack", "side": 1, "u0": 3.310, "u1": 4.460, "y0": 0.745, "y1": 1.515, "depth": 0.52},
	{"id": "REAR", "label": "Rear Equipment Bay", "side": 0, "u0": -0.540, "u1": 0.540, "y0": 0.990, "y1": 2.170, "depth": 0.62},
]

# Hoseline
const HOSE_MAX_REACH_M := 61.0      # 200 ft
const HOSE_SEGMENTS := 18
const HOSE_SUBDIV := 4
const HOSE_SIDES := 10
const HOSE_EXIT_X := 1.24      # Clears the officer-side ladder (1.205) and the door lift bars
const HOSE_EXIT_Y := 2.74
const TRUCK_HALF_LEN := 4.95


class Slot:
	var tool_id: String
	var rack: Array[Node3D] = []     # One entry per carried unit; the last visible one is taken first
	var count: int = 0
	var local_x: float = 0.0


class Bay:
	var id: String
	var label: String
	var side: int
	var root: Node3D                 # Origin: bottom centre of the opening on the truck skin, +Z outward
	var size: Vector3                # width, height, depth
	var interior: Node3D
	var curtain: MultiMeshInstance3D # All slats of the door, one draw call
	var marking: MeshInstance3D      # Belt stripe or chevrons cut from the livery kit, skinned to the slats
	var rail: MeshInstance3D         # Bottom bar with the lift handle
	var led: MeshInstance3D
	var highlight_rim: MeshInstance3D
	var highlight_mat: StandardMaterial3D
	var highlight_alpha: float = 0.0
	var slots: Array[Slot] = []
	var is_open: bool = false
	var t: float = 0.0               # 0 closed .. 1 open
	# Door path. Heights are in `root` space; `curl_y` is where slats leave the channel and start round the drum
	var slat_count: int = 0
	var curl_y: float = 0.0
	var hood_y: float = 0.0
	var drum_r: float = 0.0
	var travel: float = 0.0
	var slat_buf := PackedFloat32Array()
	var livery_bones: Skeleton3D
	var bone_slat := PackedInt32Array()   # Bone -> slat index, -1 for the bottom bar


class Wheel:
	var id: String                   # FL, FR, RL, RR
	var steer: Node3D                # Turns about the kingpin
	var spin: MeshInstance3D         # Rolls about the axle
	var side: Basis                  # Outboard face to the left or the right
	var x: float
	var steers: bool


## Growable triangle buffer with the vertex channels this project's GLBs use.
class MeshBuf:
	var v := PackedVector3Array()
	var n := PackedVector3Array()
	var tg := PackedFloat32Array()
	var c := PackedColorArray()
	var uv := PackedVector2Array()
	var uv2 := PackedVector2Array()
	var idx := PackedInt32Array()

	static func from_arrays(a: Array) -> MeshBuf:
		var b := MeshBuf.new()
		b.v = a[Mesh.ARRAY_VERTEX]
		if a[Mesh.ARRAY_NORMAL] != null: b.n = a[Mesh.ARRAY_NORMAL]
		if a[Mesh.ARRAY_TANGENT] != null: b.tg = a[Mesh.ARRAY_TANGENT]
		if a[Mesh.ARRAY_COLOR] != null: b.c = a[Mesh.ARRAY_COLOR]
		if a[Mesh.ARRAY_TEX_UV] != null: b.uv = a[Mesh.ARRAY_TEX_UV]
		if a[Mesh.ARRAY_TEX_UV2] != null: b.uv2 = a[Mesh.ARRAY_TEX_UV2]
		if a[Mesh.ARRAY_INDEX] != null:
			b.idx = a[Mesh.ARRAY_INDEX]
		else:
			b.idx = PackedInt32Array(range(b.v.size()))
		return b

	func to_arrays() -> Array:
		var a := []
		a.resize(Mesh.ARRAY_MAX)
		a[Mesh.ARRAY_VERTEX] = v
		if not n.is_empty(): a[Mesh.ARRAY_NORMAL] = n
		if not tg.is_empty(): a[Mesh.ARRAY_TANGENT] = tg
		if not c.is_empty(): a[Mesh.ARRAY_COLOR] = c
		if not uv.is_empty(): a[Mesh.ARRAY_TEX_UV] = uv
		if not uv2.is_empty(): a[Mesh.ARRAY_TEX_UV2] = uv2
		a[Mesh.ARRAY_INDEX] = idx
		return a

	func append(s: MeshBuf) -> void:
		var base := v.size()
		v.append_array(s.v)
		n.append_array(s.n)
		tg.append_array(s.tg)
		c.append_array(s.c)
		uv.append_array(s.uv)
		uv2.append_array(s.uv2)
		for i in s.idx:
			idx.append(base + i)

	## Appends a convex polygon given as barycentric weights over triangle (i, j, k) of `s`.
	func add_poly(s: MeshBuf, i: int, j: int, k: int, bary: PackedVector3Array) -> void:
		var base := v.size()
		for w in bary:
			v.append(s.v[i] * w.x + s.v[j] * w.y + s.v[k] * w.z)
			if not s.n.is_empty():
				n.append((s.n[i] * w.x + s.n[j] * w.y + s.n[k] * w.z).normalized())
			if not s.tg.is_empty():
				for q in range(3):
					tg.append(s.tg[i * 4 + q] * w.x + s.tg[j * 4 + q] * w.y + s.tg[k * 4 + q] * w.z)
				tg.append(s.tg[i * 4 + 3])
			if not s.c.is_empty():
				c.append(s.c[i] * w.x + s.c[j] * w.y + s.c[k] * w.z)
			if not s.uv.is_empty():
				uv.append(s.uv[i] * w.x + s.uv[j] * w.y + s.uv[k] * w.z)
			if not s.uv2.is_empty():
				uv2.append(s.uv2[i] * w.x + s.uv2[j] * w.y + s.uv2[k] * w.z)
		for q in range(1, bary.size() - 1):
			idx.append(base)
			idx.append(base + q)
			idx.append(base + q + 1)


var engine9: Engine9Controller
var audio_mgr: SimAudioManager
var bays: Array[Bay] = []
var wheels: Array[Wheel] = []
var hose_length_m: float = 0.0       # Laid length of the deployed line, 0 when stowed
var active_line_id: String = ""      # Preconnect whose nozzle is in the firefighter's hands
var external_hose: bool = false      # True once ModularHoseSystem draws the deployed hose

var _ready_done: bool = false
var _parts: Dictionary = {}          # "file/Object" -> Mesh
var _livery_done: bool = false
var _lights: Array[OmniLight3D] = []
var _mat_led_on: StandardMaterial3D
var _mat_led_off: StandardMaterial3D
var _mat_frame: StandardMaterial3D
var _mat_dark: StandardMaterial3D
var _mat_strap: StandardMaterial3D
var _mat_bottle: StandardMaterial3D
var _mat_brass: StandardMaterial3D
var _mat_jacket_blue: StandardMaterial3D
var _mat_line_blue: StandardMaterial3D
var _bed_lines := {"hoseline": [], "hoseline_2": []}     # crosslay props shown while the line is stowed
var _rear_load: Array[MeshInstance3D] = []
var _rear_full: Dictionary = {}      # MeshInstance3D -> its untouched Mesh
var _rear_fraction: float = 1.0
var _wheel_roll: float = 0.0
var _wheel_steer: float = 0.0
var _rear_storz: Node3D
var _highlighted_bay: Bay = null
var _highlight_hold_t: float = 0.0
var _rim_pulse_t: float = 0.0

var _sfx: AudioStreamPlayer3D
var _sfx_stop_s: float = 0.0
var _snd_open: PackedVector2Array
var _snd_close: PackedVector2Array
var _snd_clunk: PackedVector2Array

var _hose: MeshInstance3D
var _hose_mesh: ArrayMesh
var _hose_idx := PackedInt32Array()
var _hose_side: float = 0.0
var _hose_press: float = 0.0
var _hose_key := PackedVector3Array()
var _nozzle: Node3D                  # Hand-held nozzle from the last "hoseline" grab
var _bail_rest: Basis


# --- SETUP ----------------------------------------------------------------------------------------

func setup(engine9_ref: Engine9Controller, audio_mgr_ref: SimAudioManager = null) -> void:
	if engine9_ref == null:
		push_warning("Engine9Compartments: no Engine 9 supplied")
		return
	audio_mgr = audio_mgr_ref
	if _ready_done:
		return
	engine9 = engine9_ref
	if engine9.visual_pivot == null:   # visual_pivot is created in Engine 9's _ready()
		engine9.ready.connect(setup.bind(engine9_ref, audio_mgr_ref), CONNECT_ONE_SHOT)
		return
	_ready_done = true
	name = "Engine9_Compartments"
	if get_parent() == null:
		engine9.visual_pivot.add_child(self)
	elif get_parent() != engine9.visual_pivot:
		reparent(engine9.visual_pivot, false)
	transform = Transform3D.IDENTITY

	_make_materials()
	for def: Dictionary in BAYS:
		bays.append(_build_bay(def))
	_stock_bays()
	_build_crosslay()
	_build_rear_bed()
	var body := _part(BODY_GLB, "BodyMass", self)
	body.position.y = BODY_BASE
	_build_lights_and_audio()
	_build_hose()
	attach_wheels()
	_set_layers(self, LAYER_EXTERIOR)
	# Parts that close a hole in the shell or carry the truck stay at any distance
	body.visibility_range_end = 0.0
	for b in bays:
		b.curtain.visibility_range_end = 0.0
		for n in b.interior.get_children():
			if n.name != &"Walls" and n.name != &"FloorCeiling":
				_limit_stock_range(n)
	for w in wheels:
		w.spin.visibility_range_end = 0.0
		w.spin.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	for b in bays:
		_apply_door(b)

	if engine9.exterior_pierce:
		_carve(engine9.exterior_pierce, false)
	_try_livery()
	if not _livery_done:
		engine9.visual_pivot.child_entered_tree.connect(func(_n: Node) -> void: _try_livery.call_deferred())
	set_process(false)
	print("[Engine 9 Compartments] %d bays, crosslay and %d tool types ready" % [bays.size(), TOOLS.size()])


func _try_livery() -> void:
	if _livery_done:
		return
	var kit := engine9.visual_pivot.get_node_or_null("PFR_Engine9_LiveryKit") as Node3D
	if kit:
		_livery_done = true
		_carve(kit, true)


func _make_materials() -> void:
	_mat_led_on = _flat(Color(0.95, 0.98, 1.0), 0.0, 0.3)
	_mat_led_on.emission_enabled = true
	_mat_led_on.emission = Color(0.90, 0.96, 1.0)
	_mat_led_on.emission_energy_multiplier = 5.0
	_mat_led_off = _flat(Color(0.70, 0.72, 0.74), 0.0, 0.3)
	_mat_frame = _flat(Color(0.72, 0.73, 0.75), 0.8, 0.30)
	_mat_dark = _flat(Color(0.06, 0.06, 0.07), 0.3, 0.55)
	_mat_strap = _flat(Color(0.03, 0.03, 0.035), 0.0, 0.9)
	_mat_bottle = _flat(Color(0.88, 0.60, 0.03), 0.0, 0.30)
	_mat_brass = _flat(Color(0.80, 0.58, 0.24), 1.0, 0.25)
	_mat_line_blue = _flat(Color(0.03, 0.15, 0.62), 0.0, 0.30)
	_mat_jacket_blue = _flat(Color.WHITE, 0.0, 0.84)
	_mat_jacket_blue.albedo_texture = _jacket_texture(Color(0.05, 0.19, 0.66))
	_mat_jacket_blue.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC


func _flat(col: Color, metallic: float, rough: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.metallic = metallic
	m.roughness = rough
	return m


func _build_bay(def: Dictionary) -> Bay:
	var b := Bay.new()
	b.id = def.id
	b.label = def.label
	b.side = def.side
	b.size = Vector3(def.u1 - def.u0, def.y1 - def.y0, def.depth)
	var mid: float = (def.u0 + def.u1) * 0.5
	b.root = Node3D.new()
	b.root.name = "Bay_" + b.id
	b.root.position = Vector3(mid, def.y0, REAR_FACE_Z) if b.side == 0 else Vector3(SIDE_FACE_X * b.side, def.y0, mid)
	b.root.rotation.y = PI * 0.5 * b.side
	add_child(b.root)

	# Cavity. Plate texture repeats per metre of height, so short and tall bays match.
	var w := b.size.x
	var h := b.size.y
	var d := b.size.z
	b.interior = Node3D.new()
	b.interior.position.z = -d
	b.root.add_child(b.interior)
	for part: String in ["Walls", "FloorCeiling"]:
		var mi := _part(BAY_GLB, part, b.interior)
		mi.scale = Vector3(w, h, d / BAY_GLB_D)
		if part == "Walls":
			for s in range(mi.mesh.get_surface_count()):
				var m := mi.mesh.surface_get_material(s) as StandardMaterial3D
				if m and m.albedo_texture:
					m = m.duplicate() as StandardMaterial3D
					m.uv1_scale = Vector3(1.0, h, 1.0)
					mi.set_surface_override_material(s, m)
	_fit_door(b)
	var grow := Vector3(w - 1.0, h - 1.0, 0.0)
	var strips := {}
	_stretch(FRAME_GLB, "LEDRails", grow, 0.5, strips)
	b.led = _mesh(b.root, _to_mesh(strips), Vector3.ZERO, null)
	b.led.name = "LEDRails"

	# Jambs, sill, hood and drum housing in one mesh. Only the vertices beyond the middle move, so every wall keeps its gauge
	var frame := {}
	_stretch(FRAME_GLB, "MassFrame", grow, 0.5, frame)
	_stretch(FRAME_GLB, "HoodHeader", Vector3(grow.x, b.hood_y - (h - HOOD_DROP), 0.0), -0.04, frame, Transform3D(Basis.IDENTITY, Vector3(0.0, h, 0.0)), true)
	var k := (b.drum_r + DRUM_CLEAR) / DRUM_MODEL_R
	_stretch(FRAME_GLB, "DrumHousing", Vector3(grow.x, 0.0, 0.0), INF, frame,
			Transform3D(Basis.from_scale(Vector3(1.0, k, k)), Vector3(0.0, b.curl_y, SLAT_Z - b.drum_r)))
	_mesh(b.root, _to_mesh(frame), Vector3.ZERO, null).name = "MassFrame"

	var bar := {}
	_stretch(BAR_GLB, "BottomBar", Vector3(grow.x, 0.0, 0.0), INF, bar)
	b.rail = _mesh(b.root, _to_mesh(bar), Vector3(0.0, SILL_Y, SLAT_Z), null)
	b.rail.name = "BottomBar"
	_build_slats(b)
	_build_highlight_rim(b)
	return b


func _fit_door(b: Bay) -> void:
	## Sizes the drum for this door's curtain. A taller drum lowers the hood, which shortens the curtain, hence the iteration.
	var h := b.size.y
	var housing := 0.11
	for i in range(8):
		b.curl_y = h - DRUM_GAP - housing
		b.hood_y = b.curl_y - 0.010
		b.travel = b.hood_y - 0.003 - BAR_H - SILL_Y
		b.slat_count = ceili((b.curl_y + 0.060 - BAR_H - SILL_Y) / SLAT_H)
		var wound := SILL_Y + BAR_H + b.slat_count * SLAT_H + b.travel - b.curl_y
		b.drum_r = sqrt(COIL_PITCH * wound / PI + COIL_CORE * COIL_CORE)
		housing = b.drum_r + DRUM_CLEAR


func _build_slats(b: Bay) -> void:
	_load_parts(SLAT_GLB)
	var key := "slat_mesh"
	if not _parts.has(key) and _parts.has(SLAT_GLB + "/Slat"):
		var m := (_parts[SLAT_GLB + "/Slat"][0] as Mesh).duplicate() as Mesh
		var mat := m.surface_get_material(0).duplicate() as StandardMaterial3D
		mat.vertex_color_use_as_albedo = true           # per-slat shade
		m.surface_set_material(0, mat)
		_parts[key] = m
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = _parts.get(key)
	mm.instance_count = b.slat_count
	b.slat_buf.resize(b.slat_count * 16)
	b.slat_buf.fill(0.0)
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(b.id)
	for i in range(b.slat_count):
		var o := i * 16
		b.slat_buf[o] = b.size.x - 0.012                # X is the only axis a slat is ever fitted in
		var shade := rng.randf_range(0.90, 1.0)
		b.slat_buf[o + 12] = shade
		b.slat_buf[o + 13] = shade
		b.slat_buf[o + 14] = shade
		b.slat_buf[o + 15] = 1.0
	b.curtain = MultiMeshInstance3D.new()
	b.curtain.name = "RollUp_Slats"
	b.curtain.multimesh = mm
	b.curtain.custom_aabb = AABB(Vector3(-b.size.x * 0.5, 0.0, -0.32), Vector3(b.size.x, b.size.y, 0.34))
	b.root.add_child(b.curtain)


func _stretch(file: String, part: String, grow: Vector3, cut_y: float, into: Dictionary, xf := Transform3D.IDENTITY, below := false) -> void:
	## Appends a part to `into` (Material -> MeshBuf), widened by moving whole ends instead of scaling.
	##   grow.x: half to either side. grow.y: everything above cut_y, or below it. grow.z: everything further out than 0.20 m.
	## UVs are shifted along, so the texture keeps its size on the stretched faces.
	_load_parts(file)
	if not _parts.has(file + "/" + part):
		push_warning("Engine9Compartments: %s has no object %s" % [file, part])
		return
	var mesh: Mesh = _parts[file + "/" + part][0]
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		var tiles := 0.0
		for key: String in TEX_PER_M:
			if mat and mat.resource_name.contains(key):
				tiles = TEX_PER_M[key]
		var src := MeshBuf.from_arrays(mesh.surface_get_arrays(s))
		for i in range(src.v.size()):
			var p := src.v[i]
			var d := Vector3.ZERO
			if absf(p.x) > 0.10:
				d.x = signf(p.x) * grow.x * 0.5
			if (p.y < cut_y) if below else (p.y > cut_y):
				d.y = grow.y
			if p.z > 0.20:
				d.z = grow.z
			src.v[i] = p + d
			if tiles > 0.0 and not src.uv.is_empty():
				var n := src.n[i].abs()
				var shift := Vector2(d.x, -d.y)
				if n.x >= n.y and n.x >= n.z:
					shift.x = d.z
				elif n.y >= n.z:
					shift.y = -d.z
				src.uv[i] += shift * tiles
		src.v = xf * src.v
		if not into.has(mat):
			into[mat] = MeshBuf.new()
		(into[mat] as MeshBuf).append(src)


func _to_mesh(parts: Dictionary) -> ArrayMesh:
	var out := ArrayMesh.new()
	for mat: Material in parts:
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, (parts[mat] as MeshBuf).to_arrays())
		out.surface_set_material(out.get_surface_count() - 1, mat)
	return out


func _build_highlight_rim(b: Bay) -> void:
	## Subtle golden pulsing highlight rim around the compartment trim, parented directly under
	## Engine9_Compartments (outside b.root) so InteractionHighlighter never duplicates its material.
	var w := b.size.x
	var h := b.size.y
	var st := SurfaceTool.new()
	for q: Array in [
		[Vector3(-w * 0.5 - 0.018, b.hood_y * 0.5, 0.0195), Vector3(0.014, b.hood_y, 0.006)],
		[Vector3(w * 0.5 + 0.018, b.hood_y * 0.5, 0.0195), Vector3(0.014, b.hood_y, 0.006)],
		[Vector3(0.0, b.hood_y + 0.014, 0.0435), Vector3(w + 0.060, 0.014, 0.006)],
		[Vector3(0.0, -0.014, 0.0395), Vector3(w + 0.060, 0.014, 0.006)],
	]:
		var bm := BoxMesh.new()
		bm.size = q[1]
		st.append_from(bm, 0, Transform3D(Basis.IDENTITY, q[0]))
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(1.0, 0.82, 0.28, 0.0)
	mat.emission_enabled = true
	mat.emission = Color(1.0, 0.78, 0.22)
	mat.emission_energy_multiplier = 1.6
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	var mi := MeshInstance3D.new()
	mi.name = "HighlightRim_" + b.id
	mi.mesh = st.commit()
	mi.transform = b.root.transform
	mi.material_override = mat
	mi.layers = LAYER_EXTERIOR
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	add_child(mi)
	b.highlight_rim = mi
	b.highlight_mat = mat


func _stock_bays() -> void:
	var along := Vector3(0.0, 0.0, -90.0)      # shaft laid along the bay, head toward +X

	# Both preconnect nozzles racked above the floor-level wrench kit
	var l1 := _bay("L1")
	_shelf(l1, 0.53)
	_shelf(l1, 0.90)
	_hose_bundle(l1, Vector3(-0.245, 0.0, 0.27), 0.290, "Hose_Red")
	_mount(l1, "hydrant_wrench", Vector3(0.220, 0.02, 0.0), Vector3.ZERO, [], "", 0.44)
	for q: Array in [["hoseline", 0.53, -0.20], ["hoseline_2", 0.90, 0.18]]:
		var unit := Node3D.new()
		l1.interior.add_child(unit)
		var bundle := _bundle_mesh(unit, Vector3(0.0, q[1] + 0.006, 0.24), 0.56, "Hose_Red")
		if q[0] == "hoseline_2":
			bundle.material_override = _mat_jacket_blue
		var noz := _tool_model(q[0], false)
		noz.transform = Transform3D(Basis.from_euler(Vector3(0.0, PI * 0.5, 0.0)) * Basis(Vector3.BACK, PI * 0.5), Vector3(0.06, q[1] + 0.275, 0.13))
		unit.add_child(noz)
		_stow_unit(_slot(l1, q[0], q[2]), unit)

	var l2 := _bay("L2")
	_shelf(l2, 0.30)
	_scenery(l2, "pfr_helmet_traditional.glb", Vector3(-0.24, 0.306, 0.280))
	_scenery(l2, "pfr_helmet_captain.glb", Vector3(0.24, 0.306, 0.280))
	_hose_bundle(l2, Vector3(0.0, 0.0, 0.26), 0.54, "Hose_Yellow")
	_mount(l2, "fire_axe", Vector3(-0.20, 0.40, 0.055), Vector3.ZERO, [0.30, 0.68], "Bracket_Red")
	_mount(l2, "halligan", Vector3(0.20, 0.44, 0.055), Vector3.ZERO, [0.24, 0.58], "Bracket_Yellow")

	# The pole slides into a tube that angles back through the truck body; the D-handle faces out
	var l3 := _bay("L3")
	var pole_yaw := -50.0
	var pole_at := Vector3(-0.12, 0.34, l3.size.z - 0.088)
	var pole_dir := Basis(Vector3.UP, deg_to_rad(pole_yaw)) * Vector3.FORWARD
	_mount(l3, "pike_pole", pole_at, Vector3(-90.0, pole_yaw, 0.0), [], "", 0.18)
	_pole_tube(l3, pole_at, pole_yaw, 0.038)
	var rest := pole_at + pole_dir * 0.27
	_box(l3.interior, Vector3(rest.x, 0.155, rest.z), Vector3(0.030, 0.310, 0.030), _mat_frame)
	_box(l3.interior, Vector3(rest.x, 0.316, rest.z), Vector3(0.060, 0.014, 0.060), _mat_bottle)

	# New York hook: its own, steeper tube above and behind the pole, adze butt facing out (tucked clear of drum & curtain)
	var hook_yaw := -28.0
	var hook_at := Vector3(0.14, 0.435, l3.size.z - 0.085)
	_mount(l3, "ny_hook", hook_at, Vector3(-90.0, hook_yaw, 0.0), [], "", 0.44)
	_pole_tube(l3, hook_at, hook_yaw, 0.040)
	var hang := hook_at + Basis(Vector3.UP, deg_to_rad(hook_yaw)) * Vector3.FORWARD * 0.24
	_box(l3.interior, Vector3(hang.x, 0.416, hang.z), Vector3(0.056, 0.012, 0.050), _mat_bottle)
	_box(l3.interior, Vector3(hang.x + 0.034, (0.410 + l3.size.y) * 0.5, hang.z), Vector3(0.012, l3.size.y - 0.410, 0.040), _mat_frame)
	# Rotated 90 deg so hose horn runs along X, keeping full 55 mm clearance below L3's roll-up drum housing
	_mount(l3, "extinguisher", Vector3(-0.415, 0.0, 0.155), Vector3(0.0, 90.0, 0.0), [], "")
	_box(l3.interior, Vector3(-0.415, 0.25, 0.030), Vector3(0.20, 0.070, 0.060), _mat_bottle)

	var r1 := _bay("R1")
	_mount(r1, "hydrant_wrench", Vector3(-0.30, 0.02, 0.0), Vector3.ZERO, [], "")
	_hose_bundle(r1, Vector3(0.240, 0.0, 0.27), 0.300, "Hose_Yellow")
	_hose_bundle(r1, Vector3(0.240, 0.222, 0.27), 0.300, "Hose_Yellow")

	# Nested cones lying on their bases, tips forward
	var r2 := _bay("R2")
	_shelf(r2, 0.42)
	_air_bottle(r2.interior, Vector3(0.0, 0.513, 0.215))
	var cones := _slot(r2, "traffic_cone", 0.0)
	for i in range(3):
		var cone := _tool_model("traffic_cone", false)
		cone.position = Vector3(-0.47 + 0.10 * i, 0.187, 0.28)
		cone.rotation_degrees = along
		r2.interior.add_child(cone)
		_stow_unit(cones, cone)

	var r3 := _bay("R3")
	_mount(r3, "flathead_axe", Vector3(-0.45, 0.520, 0.055), along, [0.24, 0.66], "Bracket_Red", -0.28)
	_hose_bundle(r3, Vector3(0.0, 0.0, 0.275), 0.60, "Hose_Red")
	for x: float in [-0.26, 0.26]:
		_box(r3.interior, Vector3(x, 0.117, 0.275), Vector3(0.040, 0.232, 0.318), _mat_strap)
	# Holmatro spreader on a tray over the hose, jaws toward the cab (47 mm clear behind R3 roll-up curtain)
	_box(r3.interior, Vector3(0.0, 0.239, 0.275), Vector3(1.06, 0.012, 0.31), _mat_frame)
	_mount(r3, "holmatro", Vector3(0.089, 0.246, 0.275), Vector3(0.0, 90.0, 0.0), [], "", 0.30)

	var rear := _bay("REAR")
	_shelf(rear, 0.68)
	_hose_bundle(rear, Vector3(0.0, 0.686, 0.24), 0.58, "Hose_Yellow")
	_scenery(rear, "pfr_scba_airpack.glb", Vector3(-0.25, 0.0, 0.172))
	_scenery(rear, "pfr_scba_airpack.glb", Vector3(0.25, 0.0, 0.172))


func _build_crosslay() -> void:
	var bed := Node3D.new()
	bed.name = "Crosslay_HoseBed"
	bed.position = BED_POS
	add_child(bed)
	for part: String in ["Frame", "Hose_Red", "Hose_Yellow", "Coupling_Red", "Coupling_Yellow"]:
		var mi := _part(CROSSLAY_GLB, part, bed)
		mi.transform = _part_rest(CROSSLAY_GLB, part)
		if part != "Frame":
			_bed_lines["hoseline" if part.ends_with("Red") else "hoseline_2"].append(mi)
		if part == "Hose_Yellow":
			mi.material_override = _mat_jacket_blue
	for s: float in [-1.0, 1.0]:
		var line := "hoseline" if s < 0.0 else "hoseline_2"
		var n := _tool_model(line, false)
		n.transform = Transform3D(Basis.from_euler(Vector3(0.0, PI * 0.5 * s, 0.0)) * Basis(Vector3.BACK, PI * 0.5), Vector3(0.10, 0.278, 0.087 * s))
		bed.add_child(n)
		_bed_lines[line].append(n)


func _build_rear_bed() -> void:
	## 5" and 3" supply hose in an open-topped bed above the chevrons. REAR_BED_CUT opens the deck for it.
	var bed := Node3D.new()
	bed.name = "Rear_Supply_HoseBed"
	bed.position = REAR_BED_POS
	add_child(bed)
	for part: String in ["Bed", "Hose_LDH", "Hose_3in", "Storz_Coupling"]:
		var mi := _part(REAR_BED_GLB, part, bed)
		mi.transform = _part_rest(REAR_BED_GLB, part)
		if part.begins_with("Hose"):
			_rear_load.append(mi)
		elif part == "Storz_Coupling":
			_rear_storz = mi


func set_rear_bed_load(fraction: float) -> void:
	## Takes folds off the hose stacks, top layer first, as supply line pays out. The ready coupling lies on top of a full bed only.
	fraction = clampf(fraction, 0.0, 1.0)
	if _rear_storz:
		_rear_storz.visible = fraction > 0.999
	if is_equal_approx(fraction, _rear_fraction):
		return
	_rear_fraction = fraction
	for n in _rear_load:
		_show_hose_folds(n, fraction)


func _show_hose_folds(mi: MeshInstance3D, fraction: float) -> void:
	if not _rear_full.has(mi):
		_rear_full[mi] = mi.mesh
	var full: Mesh = _rear_full[mi]
	var grid := Vector2i(4, 8) if mi.name == &"Hose_LDH" else Vector2i(10, 3)    # folds side by side, layers
	var total := grid.x * grid.y
	var left := ceili(fraction * total - 0.001)
	mi.visible = left > 0
	if left == int(mi.get_meta("folds", total)) or left == 0:
		return
	mi.set_meta("folds", left)
	if left == total:
		mi.mesh = full
		return
	var key := "%s_%d" % [mi.name, left]
	if not _parts.has(key):
		var box := full.get_aabb()
		var out := ArrayMesh.new()
		for s in range(full.get_surface_count()):
			var a := full.surface_get_arrays(s)
			var v: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
			var idx: PackedInt32Array = a[Mesh.ARRAY_INDEX]
			var kept := PackedInt32Array()
			for q in range(0, idx.size(), 3):
				var at := ((v[idx[q]] + v[idx[q + 1]] + v[idx[q + 2]]) / 3.0 - box.position) / box.size
				var fold := clampi(int(at.y * grid.y), 0, grid.y - 1) * grid.x + clampi(int(at.x * grid.x), 0, grid.x - 1)
				if fold < left:
					kept.append_array([idx[q], idx[q + 1], idx[q + 2]])
			if kept.is_empty():
				continue
			a[Mesh.ARRAY_INDEX] = kept
			out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
			out.surface_set_material(out.get_surface_count() - 1, full.surface_get_material(s))
		_parts[key] = out
	mi.mesh = _parts[key]


func _pole_tube(b: Bay, at: Vector3, yaw_deg: float, bore: float) -> void:
	## Collar where a pole's storage tube passes through the back wall.
	var dir := Basis(Vector3.UP, deg_to_rad(yaw_deg)) * Vector3.FORWARD
	for q: Array in [[bore + 0.012, 0.050, _mat_frame], [bore, 0.056, _mat_dark]]:
		var tube := CylinderMesh.new()
		tube.top_radius = q[0]; tube.bottom_radius = q[0]; tube.height = q[1]
		_mesh(b.interior, tube, at + dir * (at.z / -dir.z - 0.03), q[2]).rotation_degrees = Vector3(-90.0, yaw_deg, 0.0)


# --- STOCKING HELPERS (positions are in bay interior space: X along the bay, Y up, Z out from the back wall) ----

func _bay(id: String) -> Bay:
	for b in bays:
		if b.id == id:
			return b
	return null


func _slot(b: Bay, tool_id: String, x: float) -> Slot:
	var s := Slot.new()
	s.tool_id = tool_id
	s.local_x = x
	b.slots.append(s)
	return s


func _stow_unit(s: Slot, prop: Node3D) -> void:
	s.rack.append(prop)
	s.count += 1


func _mount(b: Bay, tool_id: String, pos: Vector3, rot_deg: Vector3, clips: Array, clip_part: String, reach_x := INF) -> void:
	## reach_x: where along the bay the tool is picked from, when that is not its mounting point.
	var m := _tool_model(tool_id, false)
	m.position = pos
	m.rotation_degrees = rot_deg
	b.interior.add_child(m)
	var at_x := reach_x if reach_x != INF else pos.x + (0.45 if absf(rot_deg.z) > 1.0 else 0.0)   # where the shaft's middle is
	var s := _slot(b, tool_id, at_x)
	if tool_id == "hydrant_wrench":
		# Only the wrench goes to the hydrant; spanner and adapter stay racked
		_stow_unit(s, m.find_child("Wrench", true, false) as Node3D)
	else:
		_stow_unit(s, m)
	for c: float in clips:
		var clip := _part(BAY_GLB, clip_part, b.interior)
		clip.position = Vector3(pos.x, pos.y, 0.0) + Basis.from_euler(Vector3(0.0, 0.0, deg_to_rad(rot_deg.z))) * Vector3(0.0, c, 0.0)
		clip.rotation_degrees.z = rot_deg.z


func _shelf(b: Bay, y: float) -> void:
	var tray := {}
	_stretch(FRAME_GLB, "Shelf", Vector3(b.size.x - 1.0, 0.0, b.size.z - BAY_GLB_D), INF, tray)
	_mesh(b.interior, _to_mesh(tray), Vector3(0.0, y, 0.0), null).name = "Shelf"


func _hose_bundle(b: Bay, pos: Vector3, length_scale: float, part: String) -> void:
	_bundle_mesh(b.interior, pos, length_scale, part)


func _bundle_mesh(parent: Node3D, pos: Vector3, length_scale: float, part: String) -> MeshInstance3D:
	var mi := _part(CROSSLAY_GLB, part, parent)
	mi.position = pos
	mi.scale = Vector3(length_scale, 1.0, 0.98)
	return mi


func _scenery(b: Bay, file: String, pos: Vector3, rot_deg := Vector3.ZERO) -> void:
	var n := _instance(file)
	if n:
		n.position = pos
		n.rotation_degrees = rot_deg
		b.interior.add_child(n)


func _air_bottle(parent: Node3D, pos: Vector3) -> void:
	var cap := CapsuleMesh.new()
	cap.radius = 0.082
	cap.height = 0.54
	var body := _mesh(parent, cap, pos, _mat_bottle)
	body.rotation.z = PI * 0.5
	for q: Array in [[0.290, 0.026, 0.050, _mat_brass], [0.330, 0.034, 0.030, _mat_strap]]:
		var cy := CylinderMesh.new()
		cy.top_radius = q[1]; cy.bottom_radius = q[1]; cy.height = q[2]
		_mesh(parent, cy, pos + Vector3(q[0], 0.0, 0.0), q[3]).rotation.z = PI * 0.5
	for x: float in [-0.15, 0.13]:
		var band := CylinderMesh.new()
		band.top_radius = 0.084; band.bottom_radius = 0.084; band.height = 0.030
		_mesh(parent, band, pos + Vector3(x, 0.0, 0.0), _mat_strap).rotation.z = PI * 0.5


func _box(parent: Node3D, pos: Vector3, size: Vector3, mat: Material) -> void:
	var bm := BoxMesh.new()
	bm.size = size
	_mesh(parent, bm, pos, mat)


func _mesh(parent: Node3D, mesh: Mesh, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.material_override = mat
	parent.add_child(mi)
	return mi


func _instance(file: String) -> Node3D:
	var path := DIR + file
	var sc: PackedScene = load(path) as PackedScene if ResourceLoader.exists(path) else null
	if sc == null and FileAccess.file_exists(path):      # exported from Blender but not imported by the editor yet
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(path, state) == OK:
			return doc.generate_scene(state) as Node3D
	if sc == null:
		push_warning("Engine9Compartments: missing or un-imported asset " + path)
		return null
	return sc.instantiate() as Node3D


func _load_parts(file: String) -> void:
	if _parts.has(file):
		return
	_parts[file] = true
	var sc := _instance(file)
	if sc == null:
		return
	for n in sc.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		_parts[file + "/" + mi.name] = [mi.mesh, mi.transform]
	sc.free()


func _part(file: String, part: String, parent: Node3D) -> MeshInstance3D:
	_load_parts(file)
	var mi := MeshInstance3D.new()
	mi.name = part
	if _parts.has(file + "/" + part):
		mi.mesh = _parts[file + "/" + part][0]
	else:
		push_warning("Engine9Compartments: %s has no object %s" % [file, part])
		mi.mesh = ArrayMesh.new()
	parent.add_child(mi)
	return mi


func _part_rest(file: String, part: String) -> Transform3D:
	return _parts[file + "/" + part][1] if _parts.has(file + "/" + part) else Transform3D.IDENTITY


func _tool_model(tool_id: String, in_hand: bool) -> Node3D:
	var inst := _instance(TOOLS[tool_id].file)
	if inst == null:
		return Node3D.new()
	if tool_id == "pike_pole":
		_shorten_pole(inst)
	elif tool_id == "hoseline_2":
		for mi in _mesh_nodes(inst):          # red bail and colour band become blue
			for k in range(mi.mesh.get_surface_count()):
				var m := mi.mesh.surface_get_material(k)
				if m and m.resource_name == "PFR_red":
					mi.set_surface_override_material(k, _mat_line_blue)
	elif tool_id == "hydrant_wrench" and in_hand:
		for part: String in ["Spanner", "StorzAdapter"]:
			var n := inst.find_child(part, true, false)
			if n:
				n.get_parent().remove_child(n)
				n.free()
	return inst


func _make_hand_tool(tool_id: String) -> Node3D:
	var def: Dictionary = TOOLS[tool_id]
	var holder := Node3D.new()
	holder.name = "RigTool_" + tool_id
	var m := _tool_model(tool_id, true)
	m.position -= def.grip as Vector3
	holder.add_child(m)
	holder.set_meta("tool_id", "hoseline" if LINE_IDS.has(tool_id) else tool_id)
	holder.set_meta("grip_height", (def.grip as Vector3).y)   # lower the node by this much to stand it on the ground
	if LINE_IDS.has(tool_id):
		holder.set_meta("line_id", LINE_IDS[tool_id])
		var inlet := Marker3D.new()
		inlet.name = "HoseInlet"
		inlet.position = Vector3(0.0, 0.166, 0.100) - (def.grip as Vector3)
		holder.add_child(inlet)
		_nozzle = holder
		var bail := holder.find_child("BailHandle", true, false) as Node3D
		_bail_rest = bail.basis if bail else Basis.IDENTITY
	_set_layers(holder, LAYER_WORLD)
	return holder


func _shorten_pole(inst: Node3D) -> void:
	## pfr_pike_pole.glb is an 8 ft pole. Take 0.571 m out of the plain shaft to make the 6 ft one.
	var key := "pike_6ft"
	for n in _mesh_nodes(inst):
		if not _parts.has(key):
			var src := n.mesh
			var out := ArrayMesh.new()
			for s in range(src.get_surface_count()):
				var a := src.surface_get_arrays(s)
				var v: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
				for i in range(v.size()):
					if v[i].y > 1.5:
						v[i].y -= 0.571
				a[Mesh.ARRAY_VERTEX] = v
				out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
				out.surface_set_material(s, src.surface_get_material(s))
			_parts[key] = out
		n.mesh = _parts[key]


func _mesh_nodes(node: Node) -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	if node is MeshInstance3D:
		out.append(node)
	for c in node.get_children():
		out.append_array(_mesh_nodes(c))
	return out


func _set_layers(node: Node, mask: int) -> void:
	if node is VisualInstance3D and not node is Light3D:
		var vi := node as VisualInstance3D
		vi.layers = mask
		if vi is GeometryInstance3D:
			var gi := vi as GeometryInstance3D
			gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			gi.visibility_range_end = 65.0
			gi.visibility_range_end_margin = 10.0
	for c in node.get_children():
		_set_layers(c, mask)


func _limit_stock_range(node: Node) -> void:
	if node is GeometryInstance3D:
		var gi := node as GeometryInstance3D
		gi.visibility_range_end = STOCK_VIS_END
		gi.visibility_range_end_margin = STOCK_VIS_MARGIN
	for c in node.get_children():
		_limit_stock_range(c)


# --- CUTTING THE SHELL ----------------------------------------------------------------------------

func _carve(target: Node3D, is_livery: bool) -> void:
	## Opens a hole for every bay in the meshes under `target` (the GLB on disk is untouched).
	var to_bay: Array[Transform3D] = []
	for b in bays:
		to_bay.append(b.root.transform.affine_inverse())
	for mi in _mesh_nodes(target):
		var to_pivot := Transform3D.IDENTITY
		var cur: Node = mi
		while cur != engine9.visual_pivot and cur is Node3D:
			to_pivot = (cur as Node3D).transform * to_pivot
			cur = cur.get_parent()
		var hung: Array[Dictionary] = []
		for b in bays:
			hung.append({})
		var out := ImporterMesh.new()
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			var src := MeshBuf.from_arrays(mi.mesh.surface_get_arrays(s))
			var cut: Array[MeshBuf] = []
			for b in bays:
				cut.append(MeshBuf.new())
			_carve_surface(src, to_pivot * src.v, to_bay, cut, is_livery)
			if not src.idx.is_empty():
				out.add_surface(Mesh.PRIMITIVE_TRIANGLES, src.to_arrays(), [], {}, mat)
			if is_livery:
				for i in range(bays.size()):
					if not cut[i].idx.is_empty():
						var xf := to_bay[i] * to_pivot
						cut[i].v = xf * cut[i].v
						hung[i][mat] = cut[i]
		out.generate_lods(60.0, 25.0, [])      # rebuilding drops the imported LODs
		mi.mesh = out.get_mesh()
		for i in range(bays.size()):
			if not hung[i].is_empty():
				_hang_livery(bays[i], hung[i])


func _hang_livery(b: Bay, pieces: Dictionary) -> void:
	## Cuts belt stripe and chevrons along every slat seam and louver edge, lays them on the slat faces and skins each strip
	## to its slat. `pieces`: Material -> MeshBuf in bay space.
	if b.livery_bones != null:
		return
	var bands: Array[Array] = [[-1, SILL_Y + BAR_FACE.x, SILL_Y + BAR_FACE.y, 0.011, 0.011]]     # slat, y from, y to, z from, z to
	for i in range(b.slat_count):
		var y := SILL_Y + BAR_H + i * SLAT_H
		if y > b.curl_y:
			break                                    # behind the hood even when closed
		for k in range(SLAT_FACE.size() - 1):
			bands.append([i, y + SLAT_FACE[k].x, y + SLAT_FACE[k + 1].x, SLAT_FACE[k].y, SLAT_FACE[k + 1].y])
	var bone_of := {}
	var mesh := ArrayMesh.new()
	var hw := b.size.x * 0.5 - 0.008
	for mat: Material in pieces:
		var film := false
		for key: String in DECALS:
			film = film or mat.resource_name.ends_with(key)
		if not film:
			continue
		var src: MeshBuf = pieces[mat]
		var dst := MeshBuf.new()
		var bones := PackedInt32Array()
		for q in range(0, src.idx.size(), 3):
			var i := src.idx[q]
			var j := src.idx[q + 1]
			var k := src.idx[q + 2]
			var lo_y := minf(src.v[i].y, minf(src.v[j].y, src.v[k].y))
			var hi_y := maxf(src.v[i].y, maxf(src.v[j].y, src.v[k].y))
			for band in bands:
				if band[1] >= hi_y or band[2] <= lo_y:
					continue
				var drop: Array[PackedVector3Array] = []
				var tri := PackedVector3Array([Vector3(1, 0, 0), Vector3(0, 1, 0), Vector3(0, 0, 1)])
				var strip := _clip_box(tri, src.v[i], src.v[j], src.v[k], Vector3(-hw, band[1], -1.0), Vector3(hw, band[2], 1.0), drop)
				if strip.size() < 3:
					continue
				var slat: int = band[0]
				if not bone_of.has(slat):
					bone_of[slat] = bone_of.size()
				var first := dst.v.size()
				dst.add_poly(src, i, j, k, strip)
				var mid := SILL_Y if slat < 0 else SILL_Y + BAR_H + (slat + 0.5) * SLAT_H
				var nrm := Vector3(0.0, band[3] - band[4], band[2] - band[1]).normalized()
				for p in range(first, dst.v.size()):
					var at := dst.v[p]
					dst.v[p] = Vector3(at.x, at.y - mid, lerpf(band[3], band[4], (at.y - band[1]) / (band[2] - band[1])) + DECAL_LIFT)
					if not dst.n.is_empty():
						dst.n[p] = nrm
					bones.append_array([bone_of[slat], 0, 0, 0])
		if dst.idx.is_empty():
			continue
		dst.tg.clear()
		var weights := PackedFloat32Array()
		weights.resize(bones.size())
		for p in range(0, weights.size(), 4):
			weights[p] = 1.0
		var a := dst.to_arrays()
		a[Mesh.ARRAY_BONES] = bones
		a[Mesh.ARRAY_WEIGHTS] = weights
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
		mesh.surface_set_material(mesh.get_surface_count() - 1, mat)
	if mesh.get_surface_count() == 0:
		return
	b.livery_bones = Skeleton3D.new()
	b.livery_bones.name = "Door_Livery"
	var skin := Skin.new()
	b.bone_slat.resize(bone_of.size())
	for slat: int in bone_of:
		b.bone_slat[bone_of[slat]] = slat
	for i in range(b.bone_slat.size()):
		b.livery_bones.add_bone("slat_%d" % i)
		skin.add_bind(i, Transform3D.IDENTITY)
	b.root.add_child(b.livery_bones)
	b.marking = MeshInstance3D.new()
	b.marking.name = "Door_Livery_Film"
	b.marking.mesh = mesh
	b.marking.skin = skin
	b.marking.layers = LAYER_EXTERIOR
	b.marking.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	b.livery_bones.add_child(b.marking)
	b.marking.skeleton = NodePath("..")
	_apply_door(b)


func _wheel_cuts() -> Array[Dictionary]:
	## Convex volumes holding the wheels and mudflaps fused into the shell: {box, planes}. Empty while there is nothing to fit instead.
	var out: Array[Dictionary] = []
	if wheels.is_empty():
		return out
	for axle: Dictionary in AXLES:
		for s: float in [-1.0, 1.0]:
			var x0: float = axle.cut_x
			var arch: Array[Plane] = [Plane(Vector3(-s, 0.0, 0.0), -x0), Plane(Vector3(s, 0.0, 0.0), 1.30)]
			for i in range(24):
				var n := Vector3(0.0, sin(TAU * i / 24.0), cos(TAU * i / 24.0))
				arch.append(Plane(n, n.dot(Vector3(0.0, ARCH_Y, axle.z)) + ARCH_CUT_R))
			var r := ARCH_CUT_R + 0.01
			out.append({"planes": arch, "box": AABB(Vector3(x0 if s > 0.0 else -1.30, ARCH_Y - r, axle.z - r), Vector3(1.30 - x0, r * 2.0, r * 2.0))})
			var fx: float = axle.flap_x
			var flap := AABB(Vector3(fx if s > 0.0 else -1.30, 0.05, axle.z + 0.60), Vector3(1.30 - fx, 0.495, 0.36))
			var sides: Array[Plane] = []
			for k in range(3):
				var n := Vector3.ZERO
				n[k] = 1.0
				sides.append(Plane(n, flap.end[k]))
				sides.append(Plane(-n, -flap.position[k]))
			out.append({"planes": sides, "box": flap})
	return out


func _clip_planes(poly: PackedVector3Array, a: Vector3, b: Vector3, c: Vector3, planes: Array[Plane], outside: Array[PackedVector3Array]) -> void:
	## Appends the pieces of a barycentric polygon that lie outside a convex volume.
	for pl in planes:
		var da := pl.distance_to(a)
		var db := pl.distance_to(b)
		var dc := pl.distance_to(c)
		var inn := PackedVector3Array()
		var out := PackedVector3Array()
		var crossed := false
		for i in range(poly.size()):
			var p := poly[i]
			var q := poly[(i + 1) % poly.size()]
			var dp := da * p.x + db * p.y + dc * p.z
			var dq := da * q.x + db * q.y + dc * q.z
			if dp <= 0.0: inn.append(p)
			if dp >= 0.0: out.append(p)
			if dp > 0.0: crossed = true
			if (dp > 0.0 and dq < 0.0) or (dp < 0.0 and dq > 0.0):
				var x := p.lerp(q, dp / (dp - dq))
				inn.append(x)
				out.append(x)
		if crossed and out.size() >= 3:
			outside.append(out)
		if inn.size() < 3:
			return
		poly = inn


func _carve_surface(src: MeshBuf, pv: PackedVector3Array, to_bay: Array[Transform3D], cut: Array[MeshBuf], is_livery: bool) -> void:
	var tris := src.idx
	var keep := PackedInt32Array()
	var extra: Array = []
	var bed_end := LIVERY_BED.end
	var hose_end := REAR_BED_CUT.end
	var wells: Array[Dictionary] = []
	if not is_livery:
		wells = _wheel_cuts()
	for q in range(0, tris.size(), 3):
		var i := tris[q]
		var j := tris[q + 1]
		var k := tris[q + 2]
		var a := pv[i]
		var b := pv[j]
		var c := pv[k]
		if is_livery:
			var m := (a + b + c) / 3.0
			if m.y > LIVERY_BED.position.y and m.z > LIVERY_BED.position.z and m.z < bed_end.z and absf(m.x) < bed_end.x:
				continue
		var side := 9
		if minf(a.x, minf(b.x, c.x)) < -0.56: side = -1
		elif maxf(a.x, maxf(b.x, c.x)) > 0.56: side = 1
		var rear := maxf(a.z, maxf(b.z, c.z)) > REAR_FACE_Z - 0.62
		var lo_p := a.min(b).min(c)
		var hi_p := a.max(b).max(c)
		var in_bed := hi_p.y > REAR_BED_CUT.position.y and hi_p.z > REAR_BED_CUT.position.z and lo_p.z < hose_end.z \
				and lo_p.y < hose_end.y and hi_p.x > REAR_BED_CUT.position.x and lo_p.x < hose_end.x
		var tri_box := AABB(lo_p, hi_p - lo_p).grow(0.0005)
		var in_well: Array[Dictionary] = []
		for w in wells:
			if tri_box.intersects(w.box):
				in_well.append(w)
		if side == 9 and not rear and not in_bed and in_well.is_empty():
			keep.append(i); keep.append(j); keep.append(k)
			continue
		var polys: Array[PackedVector3Array] = [PackedVector3Array([Vector3(1, 0, 0), Vector3(0, 1, 0), Vector3(0, 0, 1)])]
		var touched := false
		for bi in range(bays.size()):
			var bay := bays[bi]
			if bay.side == 0:
				if not rear: continue
			elif bay.side != side and not (rear and absf(a.x - b.x) + absf(a.x - c.x) > 0.5):
				continue
			var la := to_bay[bi] * a
			var lb := to_bay[bi] * b
			var lc := to_bay[bi] * c
			var hw := bay.size.x * 0.5
			var lo := Vector3(-hw, 0.0, -bay.size.z)
			var hi := Vector3(hw, bay.size.y, 0.045)
			var tmin := la.min(lb).min(lc)
			var tmax := la.max(lb).max(lc)
			if tmin.x >= hi.x or tmax.x <= lo.x or tmin.y >= hi.y or tmax.y <= lo.y or tmin.z >= hi.z or tmax.z <= lo.z:
				continue
			touched = true
			var rest: Array[PackedVector3Array] = []
			for poly in polys:
				var inside := _clip_box(poly, la, lb, lc, lo, hi, rest)
				if is_livery and inside.size() >= 3 and tmin.z > -0.02:
					cut[bi].add_poly(src, i, j, k, inside)
			polys = rest
		if in_bed:
			touched = true
			var rest: Array[PackedVector3Array] = []
			for poly in polys:
				_clip_box(poly, a, b, c, REAR_BED_CUT.position, hose_end, rest)
			polys = rest
		for w in in_well:
			var rest: Array[PackedVector3Array] = []
			for poly in polys:
				_clip_planes(poly, a, b, c, w.planes, rest)
			polys = rest
			touched = true
		if touched:
			for poly in polys:
				extra.append([i, j, k, poly])
		else:
			keep.append(i); keep.append(j); keep.append(k)
	src.idx = keep
	for e: Array in extra:
		src.add_poly(src, e[0], e[1], e[2], e[3])


func _clip_box(poly: PackedVector3Array, a: Vector3, b: Vector3, c: Vector3, lo: Vector3, hi: Vector3, outside: Array[PackedVector3Array]) -> PackedVector3Array:
	## Splits a barycentric polygon by a box. Returns the inside part and appends the pieces outside it.
	for plane in range(6):
		var axis := plane / 2
		var sgn := 1.0 if plane % 2 == 0 else -1.0
		var lim := lo[axis] if plane % 2 == 0 else hi[axis]
		var inn := PackedVector3Array()
		var out := PackedVector3Array()
		var n := poly.size()
		var crossed := false                # false when the polygon only touches this plane
		for i in range(n):
			var p := poly[i]
			var q := poly[(i + 1) % n]
			var dp := sgn * (a[axis] * p.x + b[axis] * p.y + c[axis] * p.z - lim)
			var dq := sgn * (a[axis] * q.x + b[axis] * q.y + c[axis] * q.z - lim)
			if dp >= 0.0: inn.append(p)
			if dp <= 0.0: out.append(p)
			if dp < 0.0: crossed = true
			if (dp > 0.0 and dq < 0.0) or (dp < 0.0 and dq > 0.0):
				var x := p.lerp(q, dp / (dp - dq))
				inn.append(x)
				out.append(x)
		if crossed and out.size() >= 3:
			outside.append(out)
		if inn.size() < 3:
			return PackedVector3Array()
		poly = inn
	return poly


# --- WHEELS ---------------------------------------------------------------------------------------

func attach_wheels() -> bool:
	## Mounts the four turning wheels. Called by setup(); the shell's fused ones are cut away right after.
	if not wheels.is_empty():
		return true
	for axle: Dictionary in AXLES:
		_load_parts(axle.file)
		if not _parts.has(String(axle.file) + "/" + String(axle.part)):
			for w in wheels:
				w.steer.queue_free()
			wheels.clear()
			push_warning("Engine9Compartments: wheel models missing, the shell keeps its fused wheels")
			return false
		for s: float in [-1.0, 1.0]:
			var w := Wheel.new()
			w.steers = axle.id == "F"
			w.id = String(axle.id) + ("L" if s < 0.0 else "R")
			w.x = s * float(axle.x)
			w.side = Basis(Vector3.UP, PI) if s < 0.0 else Basis.IDENTITY
			var pin := KINGPIN if w.steers else 0.0
			w.steer = Node3D.new()
			w.steer.name = "Steer_" + w.id
			w.steer.position = Vector3(w.x - s * pin, _part_rest(axle.file, axle.part).origin.y, axle.z)
			add_child(w.steer)
			w.spin = _part(axle.file, axle.part, w.steer)
			w.spin.name = "Alcoa_" + w.id
			w.spin.position.x = s * pin
			# Both models use the same atlas: share the front one's material
			w.spin.set_surface_override_material(0, wheels[0].spin.mesh.surface_get_material(0) if not wheels.is_empty() else w.spin.mesh.surface_get_material(0))
			wheels.append(w)
	_pose_wheels()
	return true


func update_wheels(speed_mps: float, steer_rad: float, delta: float) -> void:
	## Optional, once per frame. speed_mps: + forward (-Z). steer_rad: + left, as Engine9Controller.steer_angle.
	if wheels.is_empty():
		return
	var steer := clampf(steer_rad, -MAX_VISUAL_STEER, MAX_VISUAL_STEER)
	var turn := speed_mps * delta / wheels[0].steer.position.y
	if absf(turn) < 1e-6 and absf(steer - _wheel_steer) < 1e-5:
		return
	_wheel_roll = wrapf(_wheel_roll - turn, -PI, PI)
	_wheel_steer = steer
	_pose_wheels()


func _pose_wheels() -> void:
	var t := tan(_wheel_steer)
	var roll := Basis(Vector3.RIGHT, _wheel_roll)
	for w in wheels:
		if w.steers:                     # Ackermann: the inner wheel turns tighter
			w.steer.rotation.y = atan(AXLE_BASE * t / (AXLE_BASE + w.x * t))
		w.spin.basis = roll * w.side


# --- DOORS & LIGHTS -------------------------------------------------------------------------------

func get_slat_transforms(bay_id: String) -> Array[Transform3D]:
	## Current slat poses in the bay root's space. Only basis.x carries a scale: the door's width.
	var out: Array[Transform3D] = []
	var b := _bay(bay_id)
	if b:
		for o in range(0, b.slat_buf.size(), 16):
			var f := b.slat_buf
			out.append(Transform3D(Vector3(f[o], f[o + 4], f[o + 8]), Vector3(f[o + 1], f[o + 5], f[o + 9]), Vector3(f[o + 2], f[o + 6], f[o + 10]),
					Vector3(f[o + 3], f[o + 7], f[o + 11])))
	return out


func get_compartment_bay_pos(bay_id: String) -> Vector3:
	## World position of the middle of a bay's opening, or of this node for an unknown id.
	var b := _bay(bay_id)
	return b.root.global_transform * Vector3(0.0, b.size.y * 0.5, 0.0) if b else global_position


func toggle_bay_door(bay_id: String) -> bool:
	## Returns whether the door is now open (or opening).
	var b := _bay(bay_id)
	if b == null:
		return false
	_set_door(b, not b.is_open)
	return b.is_open


func open_all_bays_for_showcase(open: bool = true, instant: bool = false) -> void:
	for b in bays:
		_set_door(b, open)
		if instant:
			b.t = 1.0 if open else 0.0
			_apply_door(b)


func has_any_bay_open() -> bool:
	## Zero-allocation check for cab Compartment-Ajar warning lamp & Command Zone LCD.
	for b in bays:
		if b.is_open or b.t > INTERIOR_SHOW_T:
			return true
	return false


func get_open_bay_mask() -> int:
	## Bitmask in BAYS order (0=L1, 1=L2, 2=L3, 3=R1, 4=R2, 5=R3, 6=REAR) for zero-allocation cab telemetry.
	var mask := 0
	for i in range(bays.size()):
		var b := bays[i]
		if b.is_open or b.t > INTERIOR_SHOW_T:
			mask |= (1 << i)
	return mask


func get_open_bay_ids() -> PackedStringArray:
	var out := PackedStringArray()
	for b in bays:
		if b.is_open or b.t > INTERIOR_SHOW_T:
			out.append(b.id)
	return out


func _set_door(b: Bay, open: bool) -> void:
	if b.is_open == open:
		return
	b.is_open = open
	compartment_door_changed.emit(b.id, open)
	_play(b, _snd_open if open else _snd_close)
	set_process(true)


func _apply_door(b: Bay) -> void:
	## Lifts the bar and runs every slat along the door path: straight up the channels, then round and into the drum.
	var lift := smoothstep(0.0, 1.0, b.t) * b.travel
	b.rail.position.y = SILL_Y + lift
	var arc := SILL_Y + BAR_H + SLAT_H * 0.5 + lift      # slat centre, measured along the path
	var r0 := b.drum_r
	var turns := TAU / COIL_PITCH
	var buf := b.slat_buf
	b.slat_buf = PackedFloat32Array()    # sole owner while writing, so nothing is copied
	for i in range(b.slat_count):
		var o := i * 16
		var u := arc - b.curl_y
		if u <= 0.0:
			buf[o + 5] = 1.0; buf[o + 6] = 0.0; buf[o + 7] = arc
			buf[o + 9] = 0.0; buf[o + 10] = 1.0; buf[o + 11] = SLAT_Z
		else:
			# Arc length u along a spiral that loses COIL_PITCH of radius per turn
			var r := sqrt(maxf(r0 * r0 - COIL_PITCH * u / PI, 0.0))
			var a := turns * (r0 - r)
			var ca := cos(a)
			var sa := sin(a)
			buf[o + 5] = ca; buf[o + 6] = sa; buf[o + 7] = b.curl_y + r * sa
			buf[o + 9] = -sa; buf[o + 10] = ca; buf[o + 11] = SLAT_Z - r0 + r * ca
		arc += SLAT_H
	b.slat_buf = buf
	b.curtain.multimesh.buffer = buf
	for i in range(b.bone_slat.size()):
		var k := b.bone_slat[i]
		if k < 0:
			b.livery_bones.set_bone_pose_position(i, Vector3(0.0, SILL_Y + lift, SLAT_Z))
		else:
			var o := k * 16
			b.livery_bones.set_bone_pose_position(i, Vector3(0.0, buf[o + 7], buf[o + 11]))
			b.livery_bones.set_bone_pose_rotation(i, Quaternion(Vector3.RIGHT, atan2(buf[o + 9], buf[o + 5])))
	b.interior.visible = b.t >= INTERIOR_SHOW_T      # Slots keep working while hidden: they use counts and transforms
	b.led.visible = b.interior.visible
	var lit := _mat_led_on if b.is_open else _mat_led_off
	for s in range(b.led.mesh.get_surface_count()):
		var m := b.led.mesh.surface_get_material(s)
		if m and m.resource_name.contains("led"):
			b.led.set_surface_override_material(s, lit)


func _build_lights_and_audio() -> void:
	for i in range(LIGHT_POOL):
		var l := OmniLight3D.new()
		l.name = "Bay_Light_%d" % i
		l.light_color = Color(0.92, 0.97, 1.0)
		l.omni_range = 1.9
		l.omni_attenuation = 1.1
		l.light_specular = 0.35
		l.shadow_enabled = false
		l.visible = false
		add_child(l)
		_lights.append(l)

	var gen := AudioStreamGenerator.new()
	gen.mix_rate = 22050.0
	gen.buffer_length = DOOR_TIME + 0.4
	_sfx = AudioStreamPlayer3D.new()
	_sfx.name = "RollUp_Door_Rattle"
	_sfx.stream = gen
	_sfx.unit_size = 4.0
	_sfx.max_distance = 45.0
	add_child(_sfx)
	_snd_open = _bake_rattle(true)
	_snd_close = _bake_rattle(false)
	_snd_clunk = _bake_clunk()


func _process(delta: float) -> void:
	var busy := false
	for b in bays:
		var goal := 1.0 if b.is_open else 0.0
		if b.t != goal:
			b.t = move_toward(b.t, goal, delta / DOOR_TIME)
			_apply_door(b)
		busy = busy or b.is_open or b.t > 0.0
	_update_lights()
	busy = _update_highlight_rims(delta) or busy
	if _sfx_stop_s > 0.0:
		busy = true
		_sfx_stop_s -= delta
		if _sfx_stop_s <= 0.0:
			_sfx.stop()
	set_process(busy)


func _update_highlight_rims(delta: float) -> bool:
	if _highlight_hold_t > 0.0:
		_highlight_hold_t = maxf(0.0, _highlight_hold_t - delta)
		if _highlight_hold_t <= 0.0:
			_highlighted_bay = null
	_rim_pulse_t += delta
	var any_active := _highlighted_bay != null
	for b in bays:
		if b.highlight_rim == null or b.highlight_mat == null:
			continue
		var target_a := 0.0
		if b == _highlighted_bay:
			var pulse := 0.5 + 0.5 * sin(_rim_pulse_t * 4.6)
			target_a = lerpf(0.46, 0.80, pulse) if not b.is_open else lerpf(0.20, 0.36, pulse)
		b.highlight_alpha = move_toward(b.highlight_alpha, target_a, delta * 4.8)
		var vis := b.highlight_alpha > 0.01
		b.highlight_rim.visible = vis
		if vis:
			any_active = true
			var gold := Color(1.0, 0.80, 0.24, b.highlight_alpha) if not b.is_open else Color(1.0, 0.88, 0.44, b.highlight_alpha)
			b.highlight_mat.albedo_color = gold
			b.highlight_mat.emission = Color(gold.r, gold.g, gold.b)
			b.highlight_mat.emission_energy_multiplier = lerpf(1.0, 2.0, b.highlight_alpha)
	return any_active


func _update_lights() -> void:
	var lit: Array[Bay] = []
	for b in bays:
		if b.t > 0.05:
			lit.append(b)
	if lit.size() > _lights.size():
		var cam := get_viewport().get_camera_3d()
		if cam:
			var eye := cam.global_position
			lit.sort_custom(func(p: Bay, q: Bay) -> bool:
				return p.root.global_position.distance_squared_to(eye) < q.root.global_position.distance_squared_to(eye))
	var night := engine9.weather_ctrl.night_factor if engine9.weather_ctrl else 0.5
	for i in range(_lights.size()):
		var l := _lights[i]
		l.visible = i < lit.size()
		if l.visible:
			var b := lit[i]
			l.transform = b.root.transform * Transform3D(Basis.IDENTITY, Vector3(0.0, maxf(b.size.y * 0.5, b.size.y - 0.42), -0.10))
			l.light_energy = lerpf(0.9, 1.5, night) * b.t


# --- INTERACTION ----------------------------------------------------------------------------------

func get_bay_contents_preview(bay_id: String) -> String:
	## Clear summary of stocked tools inside a bay so players see what is inside BEFORE opening it.
	var b := _bay(bay_id)
	if b == null:
		return ""
	if b.side == 0 and b.slots.is_empty():
		return "SCBA & Reserve Hose"
	var stocked: Array[Slot] = []
	for s in b.slots:
		if s.count > 0:
			stocked.append(s)
	stocked.sort_custom(func(p: Slot, q: Slot) -> bool:
		return int(TOOL_PREVIEW_PRIORITY.get(p.tool_id, 99)) < int(TOOL_PREVIEW_PRIORITY.get(q.tool_id, 99))
	)
	var names: PackedStringArray = []
	for s in stocked:
		var short_nm := String(TOOL_SHORT_NAMES.get(s.tool_id, TOOLS[s.tool_id].name))
		if not (short_nm in names):
			names.append(short_nm)
	if names.is_empty():
		return "Empty"
	return " / ".join(names)


func get_prompt_for_player(player_pos: Vector3, player_held_tool: String) -> Dictionary:
	var r := _resolve(player_pos, player_held_tool)
	var out := {"found": false, "prompt": "", "action": "", "compartment_id": "", "tool_id": "", "dist_m": r.dist}
	if r.bay == null:
		_highlighted_bay = null
		return out
	var b: Bay = r.bay
	_highlighted_bay = b if not r.crosslay else null
	_highlight_hold_t = 0.35 if _highlighted_bay != null else 0.0
	if _highlighted_bay != null:
		set_process(true)
	out.found = true
	out.action = r.action
	out.compartment_id = b.id
	out.tool_id = r.tool
	if r.crosslay:
		out.compartment_id = "CROSSLAY"
		out.prompt = ("[E] Pull %s from Crosslay" if r.action == "grab" else "[E] Repack %s in Crosslay") % TOOLS[r.tool].name
		out.tool_id = "hoseline"
		return out
	if LINE_IDS.has(r.tool):
		out.tool_id = "hoseline"
	var bay_name := "Rear Bay" if b.side == 0 else "Bay " + b.id
	var short := "Rear Bay" if b.side == 0 else b.id
	var held_slot := _slot_id(player_held_tool)
	match r.action:
		"open":
			var home := _slot_for(b, held_slot) if held_slot != "" else null
			if home and home.count < home.rack.size():
				out.prompt = "[E] Open %s (Stow %s)" % [bay_name, String(TOOL_SHORT_NAMES.get(held_slot, TOOLS[held_slot].name))]
			else:
				var preview := get_bay_contents_preview(b.id)
				out.prompt = "[E] Open %s (%s)" % [bay_name, preview] if preview != "" else ("[E] Open " + bay_name)
		"close":
			out.prompt = "[E] Close %s — %s" % [bay_name, b.label]
		"grab":
			out.prompt = "[E] Grab %s (%s)  |  [G] Close %s" % [TOOLS[r.tool].name, bay_name, short]
		"stow":
			out.prompt = "[E] Stow %s in %s" % [TOOLS[r.tool].name, bay_name]
	return out


func interact(player_pos: Vector3, player_held_tool: String) -> Dictionary:
	## "grabbed": `tool_node` is a new hand-held copy, owned by the caller.
	## "stowed": the caller frees the copy it was holding. `did` is "" when nothing is in reach.
	var out := {"did": "", "tool_id": "", "tool_name": "", "tool_node": null, "compartment_id": "", "line_id": ""}
	var r := _resolve(player_pos, player_held_tool)
	if r.bay == null:
		return out
	var b: Bay = r.bay
	out.compartment_id = "CROSSLAY" if r.crosslay else b.id
	if r.tool != "":
		out.tool_id = "hoseline" if LINE_IDS.has(r.tool) else r.tool
		out.tool_name = TOOLS[r.tool].name
		out.line_id = LINE_IDS.get(r.tool, "")
	match r.action:
		"open":
			_set_door(b, true)
			out.did = "opened"
		"close":
			_set_door(b, false)
			out.did = "closed"
		"grab":
			_set_stock(r.slot, r.slot.count - 1)
			_play(b, _snd_clunk)
			out.tool_node = _make_hand_tool(r.tool)
			out.did = "grabbed"
			if out.line_id != "":
				active_line_id = out.line_id
				var side := b.side
				if r.crosslay:
					side = -1 if (engine9.visual_pivot.global_transform.affine_inverse() * player_pos).x < 0.0 else 1
				hoseline_taken.emit(out.line_id, side)
		"stow":
			_set_stock(r.slot, r.slot.count + 1)
			_play(b, _snd_clunk)
			if out.line_id != "":
				_nozzle = null
				active_line_id = ""
				update_deployed_hoseline(Vector3.ZERO, false, false)
			out.did = "stowed"
	return out


func toggle_nearest_door(player_pos: Vector3) -> String:
	## Closes the nearest open door in reach and returns its id, or "" so the key can fall through to another action.
	var best: Bay = null
	var best_d := REACH_M
	for b in bays:
		var d := _distance_to(b, player_pos)
		if b.is_open and d < best_d:
			best_d = d
			best = b
	if best == null:
		return ""
	_set_door(best, false)
	return best.id


func close_all_doors() -> void:
	for b in bays:
		_set_door(b, false)


func restock(tool_id: String = "") -> void:
	## Puts one unit of a dropped tool back in its rack, or refills every rack when called without an id.
	var id := _slot_id(tool_id)
	if id == "" or LINE_IDS.get(id, "-") == active_line_id:
		active_line_id = ""
	for b in bays:
		for s in b.slots:
			if id == "":
				_set_stock(s, s.rack.size())
			elif s.tool_id == id and s.count < s.rack.size():
				_set_stock(s, s.count + 1)
				return


func take_from_rack(tool_id: String) -> bool:
	## Empties one rack slot for a tool that was handed out without opening its door. False when none is stowed.
	for b in bays:
		var s := _slot_for(b, tool_id)
		if s and s.count > 0:
			_set_stock(s, s.count - 1)
			return true
	return false


func restock_line(line_id: String) -> void:
	restock("hoseline_2" if line_id == "preconnect_2" else "hoseline_1")


func make_hand_nozzle(line_id: String) -> Node3D:
	## New hand-held nozzle for a line that is already off the rig, e.g. picked up from the ground.
	return _make_hand_tool("hoseline_2" if line_id == "preconnect_2" else "hoseline")


func make_hydrant_wrench() -> Node3D:
	return _make_hand_tool("hydrant_wrench")


func _slot_id(held: String) -> String:
	## Rack slot for a held tool id. Both nozzles are carried as "hoseline".
	match held:
		"hoseline_1":
			return "hoseline"
		"hoseline":
			return "hoseline_2" if active_line_id == "preconnect_2" else "hoseline"
	return held


func _crosslay_at(player_pos: Vector3, held: String) -> String:
	## Slot of the preconnect within reach on top of the rig, or "". Doors keep their own fronts: the crosslay answers from the
	## pillar between them (front half red, rear half blue), or generously from anywhere close by while looking up at a hose end.
	var rig := engine9.visual_pivot.global_transform
	var p := rig.affine_inverse() * player_pos
	if absf(p.x) < 0.85 or absf(p.x) > 3.10 or p.z < -0.85 or p.z > 1.55 or p.y < -1.4 or p.y > 1.8:
		return ""
	var want := ""
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	if cam:
		var best := CROSSLAY_AIM
		for k in range(2):
			var end := rig * Vector3(0.95 * signf(p.x), 3.0, CROSSLAY_Z[k])
			var ang := (-cam.global_basis.z).angle_to(end - cam.global_position)
			if ang < best:
				best = ang
				want = "hoseline_2" if k == 1 else "hoseline"
	if want == "" and p.z > 0.43 and p.z < 0.70:
		want = "hoseline" if p.z < 0.565 else "hoseline_2"
	if want == "":
		return ""
	var l1 := _bay("L1")
	if LINE_IDS.has(held):
		return held if _slot_for(l1, held).count == 0 else ""
	if held != "":
		return ""
	for id: String in [want, "hoseline_2" if want == "hoseline" else "hoseline"]:
		if _slot_for(l1, id).count > 0:
			return id
	return ""


func _slot_world_pos(b: Bay, s: Slot) -> Vector3:
	if s.count > 0 and s.count <= s.rack.size():
		var prop := s.rack[s.count - 1]
		if is_instance_valid(prop) and prop.is_inside_tree():
			return prop.global_position
	return b.root.global_transform * Vector3(s.local_x, b.size.y * 0.5, -b.size.z * 0.45)


func _resolve(player_pos: Vector3, held_id: String) -> Dictionary:
	var r := {"bay": null, "action": "", "tool": "", "slot": null, "dist": INF, "crosslay": false}
	if not _ready_done:
		return r
	var held := _slot_id(held_id)
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	var cam_pos := cam.global_position if cam else Vector3.ZERO
	var cam_fwd := (-cam.global_basis.z).normalized() if cam else Vector3.ZERO
	var best: Bay = null
	var best_score := INF
	for b in bays:
		var d := _distance_to(b, player_pos)
		if d >= REACH_M:
			continue
		var score := d
		if held != "" and _slot_for(b, held):
			score -= REACH_M                    # a held tool's own bay wins over its neighbours
		if b.is_open:
			score -= 0.22                       # open bay stays magnetically sticky for 1-press grab
		if cam != null:
			var b_center := b.root.global_transform * Vector3(0.0, b.size.y * 0.5, 0.0)
			var to_b := (b_center - cam_pos).normalized()
			var align := clampf(cam_fwd.dot(to_b), -1.0, 1.0)
			score += (1.0 - align) * 0.72 * smoothstep(0.4, 1.4, d)
		if score < best_score:
			best_score = score
			best = b
	if best == null:
		return r
	r.dist = _distance_to(best, player_pos)
	if r.dist >= REACH_M:
		return r
	r.bay = best
	if not best.is_open:
		var line := _crosslay_at(player_pos, held)
		if line != "":
			r.crosslay = true
			r.tool = line
			r.slot = _slot_for(_bay("L1"), line)
			r.action = "stow" if held == line else "grab"
			return r
		r.action = "open"
		return r
	if held != "":
		var home := _slot_for(best, held)
		if home and home.count < home.rack.size():
			r.action = "stow"
			r.tool = held
			r.slot = home
		else:
			r.action = "close"
		return r
	# Empty hands + open bay: smart 1-press grab picking the closest tool you're facing!
	var px := (best.root.global_transform.affine_inverse() * player_pos).x
	var best_slot_score := INF
	for s in best.slots:
		if s.count <= 0:
			continue
		var dx := absf(s.local_x - px)
		var slot_score := dx
		if cam != null:
			var tpos := _slot_world_pos(best, s)
			var ang := cam_fwd.angle_to(tpos - cam_pos)
			slot_score = ang * 1.85 + dx * 0.35
		if slot_score < best_slot_score:
			best_slot_score = slot_score
			r.slot = s
			r.tool = s.tool_id
	r.action = "grab" if r.slot else "close"
	return r


func _slot_for(b: Bay, tool_id: String) -> Slot:
	for s in b.slots:
		if s.tool_id == tool_id:
			return s
	return null


func _distance_to(b: Bay, player_pos: Vector3) -> float:
	## Ground-plane distance to the middle of the door; INF from the wrong side of the rig, the roof or the air.
	var p := b.root.global_transform.affine_inverse() * player_pos
	var above_ground := p.y + b.root.position.y
	if p.z < -0.20 or above_ground < -1.4 or above_ground > 1.8:
		return INF
	return Vector2(p.x, p.z).length()


func _set_stock(s: Slot, count: int) -> void:
	var back := count > s.count
	s.count = count
	for i in range(s.rack.size()):
		if is_instance_valid(s.rack[i]):
			s.rack[i].visible = i < count
	if LINE_IDS.has(s.tool_id):
		for n: Node3D in _bed_lines[s.tool_id]:
			if is_instance_valid(n):
				n.visible = count > 0
		if back:
			hoseline_returned.emit(LINE_IDS[s.tool_id])


# --- DEPLOYED HOSELINE ----------------------------------------------------------------------------

func get_nozzle_inlet(fallback: Vector3) -> Vector3:
	## World position of the held nozzle's coupling, where the hose must end.
	if is_instance_valid(_nozzle) and _nozzle.is_inside_tree():
		return (_nozzle.get_node("HoseInlet") as Node3D).global_position
	return fallback


func is_hose_at_limit() -> bool:
	return not external_hose and hose_length_m >= HOSE_MAX_REACH_M


func _build_hose() -> void:
	_hose_mesh = ArrayMesh.new()
	_hose = MeshInstance3D.new()
	_hose.name = "Deployed_Hoseline"
	_hose.top_level = true
	_hose.mesh = _hose_mesh
	_hose.visible = false
	var m := _flat(Color.WHITE, 0.0, 0.84)
	m.albedo_texture = _jacket_texture(Color(0.74, 0.055, 0.050))
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	_hose.material_override = m
	add_child(_hose)


static func _jacket_texture(col: Color) -> ImageTexture:
	var img := Image.create(32, 32, true, Image.FORMAT_RGB8)
	for y in range(32):
		for x in range(32):
			var weave := 0.80 + 0.20 * sin(PI * float((x if ((x / 4) + (y / 4)) % 2 else y) % 4) / 3.0)
			var c := col * weave
			if x >= 14 and x < 17:
				c = c.darkened(0.45)          # tracer stripe woven into the jacket
			img.set_pixel(x, y, c)
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func animate_nozzle(delta: float, flowing: bool) -> void:
	## Opens the held nozzle's bail and spins its bumper. ModularHoseSystem calls this every frame.
	_hose_press = move_toward(_hose_press, 1.0 if flowing else 0.0, delta * 2.2)
	_animate_nozzle(delta, flowing)


func update_deployed_hoseline(nozzle_world_pos: Vector3, active: bool, pressurized: bool) -> void:
	## Call every frame. Draws the line from the crosslay, over the near side of the rig, along the ground to the nozzle.
	if not _ready_done or external_hose:
		return
	if not active:
		_hose.visible = false
		_hose_side = 0.0
		_hose_press = 0.0
		_hose_key.clear()
		hose_length_m = 0.0
		return
	var dt := get_process_delta_time()
	_hose_press = move_toward(_hose_press, 1.0 if pressurized else 0.0, dt * 2.2)
	_animate_nozzle(dt, pressurized)
	var rig := engine9.visual_pivot.global_transform
	var aim := Vector3.ZERO
	if is_instance_valid(_nozzle) and _nozzle.is_inside_tree():
		aim = _nozzle.global_basis.z.normalized()
	# Nothing moved: keep last frame's mesh
	var key := PackedVector3Array([nozzle_world_pos.snappedf(0.004), rig.origin.snappedf(0.004), rig.basis.z.snappedf(0.002), aim.snappedf(0.02), Vector3(_hose_press, 0, 0)])
	if _hose.visible and key == _hose_key:
		return
	_hose_key = key
	_hose.visible = true
	_rebuild_hose(nozzle_world_pos, rig, aim)


func _animate_nozzle(dt: float, pressurized: bool) -> void:
	if not is_instance_valid(_nozzle):
		return
	var bumper := _nozzle.find_child("SpinningBumper", true, false) as Node3D
	if bumper and pressurized:
		bumper.rotate_object_local(Vector3.BACK, dt * 26.0)
	var bail := _nozzle.find_child("BailHandle", true, false) as Node3D
	if bail:
		bail.basis = _bail_rest * Basis(Vector3.RIGHT, deg_to_rad(78.0) * _hose_press)


func _rebuild_hose(nozzle: Vector3, rig: Transform3D, aim: Vector3) -> void:
	var press := _hose_press
	var n_l := rig.affine_inverse() * nozzle
	# Crosslays pull off either side. Ahead of or behind the rig, keep the side already in use.
	if _hose_side == 0.0 or absf(n_l.z) < TRUCK_HALF_LEN or absf(n_l.x) > 1.6:
		_hose_side = -1.0 if n_l.x < 0.0 else 1.0
	var side := _hose_side
	var bed_z: float = CROSSLAY_Z[1 if active_line_id == "preconnect_2" else 0]

	# 1. Plan route in rig space
	var plan := Curve3D.new()
	plan.bake_interval = 0.15
	var foot := Vector3(side * HOSE_EXIT_X, 0.0, bed_z)
	var goal := Vector3(n_l.x, 0.0, n_l.z)
	var mid := goal
	if absf(n_l.z) > TRUCK_HALF_LEN and side * n_l.x < 1.9:
		mid = Vector3(side * 1.80, 0.0, signf(n_l.z) * minf(absf(n_l.z), 5.35))
	var run := foot.distance_to(mid)
	plan.add_point(foot, Vector3.ZERO, Vector3(side * clampf(run * 0.30, 0.05, 0.9), 0.0, 0.0))
	if mid != goal:
		var turn := (goal - foot).normalized() * clampf(mid.distance_to(goal) * 0.35, 0.02, 0.8)
		plan.add_point(mid, -turn, turn)
	var tail := rig.basis.inverse() * aim
	tail.y = 0.0
	plan.add_point(goal, tail.normalized() * minf(0.55, mid.distance_to(goal) * 0.3) if tail.length() > 0.2 else Vector3.ZERO)
	var total := maxf(plan.get_baked_length(), 0.05)

	# 2. Touchdown points and the two hanging ends
	var drop_run := minf(lerpf(1.35, 2.1, press), total * 0.42)
	var lift_run := minf(lerpf(1.7, 2.6, press), total * 0.42)
	var radius := lerpf(0.0215, 0.0270, press)
	var seg := HOSE_SEGMENTS * HOSE_SUBDIV / 3
	var snake := lerpf(0.30, 0.07, press) * clampf((total - 3.5) / 6.0, 0.0, 1.0)
	var wave := minf(1.75, TAU * seg / (14.0 * maxf(total - drop_run - lift_run, 0.1)))   # at least 14 rings per bend
	var pts := PackedVector3Array()
	var sides := PackedVector3Array()

	# Out of the bed and over the gutter: quarter ellipse ending in a vertical drop
	for i in range(6):
		var a := float(i) / 6.0 * PI * 0.5
		pts.append(rig * Vector3(side * (0.90 + (HOSE_EXIT_X - 0.90) * sin(a)), HOSE_EXIT_Y + 0.24 * cos(a), bed_z))
		sides.append(rig.basis.z * side)

	var s_list := PackedFloat32Array()
	for i in range(seg):
		s_list.append(drop_run * pow(float(i) / seg, 2.0))
	for i in range(seg):
		s_list.append(lerpf(drop_run, total - lift_run, float(i) / seg))
	for i in range(seg + 1):
		s_list.append(lerpf(total - lift_run, total, float(i) / seg))

	var space := get_world_3d().direct_space_state
	var flat := PackedVector3Array()
	var ground := PackedFloat32Array()
	for s in s_list:
		var p := plan.sample_baked(s, true)
		var fwd := plan.sample_baked(minf(s + 0.06, total), true) - plan.sample_baked(maxf(s - 0.06, 0.0), true)
		var across := Vector3(-fwd.z, 0.0, fwd.x).normalized()
		var env := smoothstep(drop_run * 0.6, drop_run + 1.5, s) * smoothstep(0.0, 1.8, total - lift_run * 0.5 - s)
		p += across * (snake * env * sin(s * wave + 0.6))
		if absf(p.z) < TRUCK_HALF_LEN and s < total - 0.3:
			p.x = side * maxf(side * p.x, HOSE_EXIT_X)      # never through the body or tyres
		var w := rig * p
		flat.append(w)
		sides.append((rig.basis * across).normalized())
		ground.append(_ground_y(space, w, lerpf(rig.origin.y, nozzle.y, s / total) + 0.7, rig.origin.y))

	var touch_a := ground[seg] + radius
	var touch_b := ground[seg * 2] + radius
	var exit_y := (rig * Vector3(side * HOSE_EXIT_X, HOSE_EXIT_Y, bed_z)).y
	var k := _catenary_k(drop_run, maxf(exit_y - touch_a, 0.05))
	for i in range(flat.size()):
		var s := s_list[i]
		var w := flat[i]
		var y := ground[i] + radius
		if i < seg:
			y = maxf(y, touch_a + drop_run / k * (cosh(k * (drop_run - s) / drop_run) - 1.0))
		elif i >= seg * 2:
			# Hangs off the nozzle: level at the coupling, sagging to the ground behind the firefighter
			var u := float(i - seg * 2) / seg
			y = maxf(y if u < 0.8 else -INF, lerpf(touch_b, nozzle.y, smoothstep(0.0, 1.0, pow(u, lerpf(1.45, 1.1, press)))))
		pts.append(Vector3(w.x, y, w.z))
	pts[pts.size() - 1] = nozzle

	_skin_hose(pts, sides, radius, press)


func _catenary_k(run: float, height: float) -> float:
	## Solves height = run * (cosh k - 1) / k for the curve that lands tangent to the ground.
	var lo := 0.001
	var hi := 12.0
	for i in range(24):
		var m := (lo + hi) * 0.5
		if run * (cosh(m) - 1.0) / m < height:
			lo = m
		else:
			hi = m
	return (lo + hi) * 0.5


func _ground_y(space: PhysicsDirectSpaceState3D, p: Vector3, from_y: float, rig_y: float) -> float:
	if space:
		var q := PhysicsRayQueryParameters3D.create(Vector3(p.x, from_y, p.z), Vector3(p.x, from_y - 12.0, p.z), 1)
		var hit := space.intersect_ray(q)
		if not hit.is_empty():
			return (hit.position as Vector3).y
	return engine9.world_data.sample_height(p.x, p.z) if engine9.world_data else rig_y


func _skin_hose(pts: PackedVector3Array, sides: PackedVector3Array, radius: float, press: float) -> void:
	var rings := pts.size()
	var cols := HOSE_SIDES + 1
	var origin := pts[0]
	_hose.global_transform = Transform3D(Basis.IDENTITY, origin)
	var v := PackedVector3Array(); v.resize(rings * cols)
	var n := PackedVector3Array(); n.resize(rings * cols)
	var uv := PackedVector2Array(); uv.resize(rings * cols)
	# Dry line lies flat; water rounds it out. The nozzle end is always round where it enters the coupling.
	var dist := 0.0
	var laid := 0.0
	for i in range(rings):
		if i > 0:
			dist += pts[i].distance_to(pts[i - 1])
		laid = dist
		var t := (pts[mini(i + 1, rings - 1)] - pts[maxi(i - 1, 0)]).normalized()
		var across := (sides[i] - t * sides[i].dot(t)).normalized()
		var up := across.cross(t)
		var near_end := clampf(float(i - rings + 7) / 6.0, 0.0, 1.0)
		var round_f := maxf(press, near_end)
		var rx := lerpf(0.0330, 0.0270, round_f)
		var ry := lerpf(0.0125, 0.0270, round_f)
		var lift := ry - radius if near_end == 0.0 else 0.0
		for j in range(cols):
			var a := TAU * float(j) / float(HOSE_SIDES)
			var ca := cos(a)
			var sa := sin(a)
			var q := i * cols + j
			v[q] = pts[i] - origin + across * (ca * rx) + up * (sa * ry) + Vector3(0.0, lift, 0.0)
			n[q] = (across * (ca / rx) + up * (sa / ry)).normalized()
			uv[q] = Vector2(float(j) / HOSE_SIDES * 2.0, dist * 9.0)
	hose_length_m = laid
	if _hose_idx.is_empty():
		for i in range(rings - 1):
			for j in range(HOSE_SIDES):
				var q := i * cols + j
				_hose_idx.append_array([q, q + 1, q + cols, q + 1, q + cols + 1, q + cols])
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX] = v
	a[Mesh.ARRAY_NORMAL] = n
	a[Mesh.ARRAY_TEX_UV] = uv
	a[Mesh.ARRAY_INDEX] = _hose_idx
	_hose_mesh.clear_surfaces()
	_hose_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)


# --- SOUND ----------------------------------------------------------------------------------------

func _play(b: Bay, frames: PackedVector2Array) -> void:
	_sfx.position = b.root.position
	_sfx.stop()
	_sfx.play()
	var pb := _sfx.get_stream_playback() as AudioStreamGeneratorPlayback
	if pb:
		pb.push_buffer(frames)
	_sfx_stop_s = float(frames.size()) / 22050.0 + 0.15
	set_process(true)


func _bake_rattle(opening: bool) -> PackedVector2Array:
	## Slats clattering over the drum: a quickening train of ringing clicks, drum rumble and an end stop.
	var rng := RandomNumberGenerator.new()
	rng.seed = 909 if opening else 910
	var n := int(22050.0 * (DOOR_TIME + 0.14))
	var s := PackedFloat32Array()
	s.resize(n)
	var t := 0.012
	while t < DOOR_TIME - 0.02:
		var phase := t / DOOR_TIME
		_add_hit(s, t, 0.20 * sin(PI * clampf(phase, 0.08, 0.92)) * rng.randf_range(0.6, 1.2), rng.randf_range(1700.0, 3600.0), 190.0, rng)
		t += lerpf(0.030, 0.013, sin(PI * phase)) * rng.randf_range(0.8, 1.2)
	_add_hit(s, DOOR_TIME, 0.55 if opening else 0.75, 420.0 if opening else 210.0, 42.0, rng)
	var lp := 0.0
	for i in range(int(22050.0 * DOOR_TIME)):
		lp += (rng.randf_range(-1.0, 1.0) - lp) * 0.06
		s[i] += lp * 0.55 * sin(PI * float(i) / (22050.0 * DOOR_TIME))
	return _to_frames(s)


func _bake_clunk() -> PackedVector2Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 911
	var s := PackedFloat32Array()
	s.resize(int(22050.0 * 0.22))
	_add_hit(s, 0.002, 0.45, 980.0, 70.0, rng)
	_add_hit(s, 0.055, 0.30, 1650.0, 90.0, rng)
	return _to_frames(s)


func _add_hit(s: PackedFloat32Array, at: float, amp: float, hz: float, decay: float, rng: RandomNumberGenerator) -> void:
	var i0 := int(at * 22050.0)
	for i in range(i0, mini(s.size(), i0 + int(22050.0 * 5.0 / decay))):
		var t := float(i - i0) / 22050.0
		s[i] += amp * exp(-t * decay) * (0.45 * sin(TAU * hz * t) + 0.25 * sin(TAU * hz * 2.76 * t) + 0.45 * rng.randf_range(-1.0, 1.0) * exp(-t * decay * 2.0))


func _to_frames(s: PackedFloat32Array) -> PackedVector2Array:
	var out := PackedVector2Array()
	out.resize(s.size())
	for i in range(s.size()):
		var x := tanh(s[i] * 1.2) * 0.8
		out[i] = Vector2(x, x)
	return out
