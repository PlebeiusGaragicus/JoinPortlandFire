class_name Engine9RealEquipment
extends Node3D
## V17 E9-REAL-REF: Engine 9's real equipment, modelled from photos of the rig in Station 9 (Pierce Enforcer, A171).
## Speedlay nets, officer booster reel, four-bay rear hose bed with two 3" hydrant gates, five E9 cones, the hydraulic ladder rack,
## front and side livery, subtle animated Whelen red/blue front LEDs, live visual preconnect deployment state,
## and a grille wreath that hangs only over the holidays.
##
## Hookup in main.gd, after `rig_compartments.setup(...)`:
##   var e9_real := Engine9RealEquipment.new()
##   add_child(e9_real)
##   e9_real.setup(engine9, engine9.visual_pivot)
##
## Geometry: scripts/build_v17_engine9_real_equipment.py. RACK_PIVOT, RACK_LOWERED_DEG and INLETS mirror it, and its --dry-run proves
## the rack clears the truck through the whole swing. Without the GLB every call below still works, there is just nothing to see.
## Nothing here has collision: the rack and cones are visual, callers spawn what players pick up.

signal ladder_rack_moved(lowered: bool)          ## the swing has finished
signal ladder_rack_interlock_warning(active: bool, message: String)
signal traffic_cones_changed(left_on_truck: int)
signal preconnect_deployment_changed(line_id: String, deployed: bool)

const KIT_GLB := "res://assets_v4/v17_engine9_real_equipment.glb"
const LAYER_EXTERIOR := 2
const LAYER_CAB_1P := 4
const EXTERIOR_RANGE_M := 160.0
const CAB_RANGE_M := 12.0

const RACK_PIVOT := Vector3(1.245, 2.254, 2.280)
const RACK_CARGO := Vector3(0.680, 3.460, 2.300)  # middle of the stowed ladders
const RACK_LOWERED_DEG := -168.0
const RACK_SECONDS := 2.4
const RACK_INTERLOCK_MSG := "SAFETY INTERLOCK: RAISE OFFICER HYDRAULIC LADDER RACK [Shift+L] BEFORE DRIVING!"
const RACK_INTERLOCK_TOAST_COOLDOWN_S := 4.5

const CONE_COUNT := 5
const WREATH_RECHECK_S := 300.0
const WREATH_LAST_DAY := 10                       # of January
const WREATH_FIRST_NOV_DAY := 25                  # Nov 25 – Jan 10 (or day after US Thanksgiving if earlier)

# Front bumper seating corrections (visual_pivot space) measured against engine9_exterior_pierce.glb bumper bounds:
#   - Officer-side bumper flat deck: Y = 0.902, Z = -4.613..-4.480; tuck bell (+0.345 Z, +0.036 Y) cleanly onto deck
#   - Center bumper front face:      Z = -4.630..-4.682; tuck Q2B (+0.185 Z) so grille sits flush-proud at -4.701
const BELL_TUCK_OFFSET := Vector3(0.0, 0.036, 0.345)
const BELL_SHELF_MIN_Z := -4.635
const Q2B_TUCK_OFFSET := Vector3(0.0, 0.0, 0.185)
# Rear traffic cone offset clearing Bay REAR's right roll-up door frame (X_max = 0.583, Z_max = 4.764) on tailboard
const CONE_CLEARANCE_OFFSET := Vector3(0.095, 0.0, 0.032)

# Front quad Whelen M6 LED overlays (upper row in Front_Bell_Q2B_Lights: driver red pair, officer blue pair)
const WHELEN_FRONT_SPECS: Array[Dictionary] = [
	{"pos": Vector3(-0.807, 1.455, -4.181), "color": Color(2.40, 0.16, 0.10), "side": -1},
	{"pos": Vector3(-0.655, 1.455, -4.181), "color": Color(2.40, 0.16, 0.10), "side": -1},
	{"pos": Vector3( 0.655, 1.455, -4.179), "color": Color(0.14, 0.52, 2.85), "side":  1},
	{"pos": Vector3( 0.807, 1.455, -4.179), "color": Color(0.14, 0.52, 2.85), "side":  1},
]

## Where a line leaves the truck, in visual_pivot space
const INLETS: Dictionary = {
	"driver": [Vector3(-1.190, 1.900, -1.215)],
	"officer": [Vector3(1.190, 1.690, -1.265), Vector3(1.190, 1.690, -1.155)],
	"booster": [Vector3(1.140, 2.160, -0.930)],
	"rear_175": [Vector3(-0.683, 2.160, 4.800)],
	"rear_250": [Vector3(-0.288, 3.000, 4.650)],
	"rear_hydrant_1": [Vector3(0.128, 2.921, 4.850)],
	"rear_hydrant_2": [Vector3(0.571, 2.921, 4.850)],
}
const RACK_ITEMS: Dictionary = {
	"ladder_24": "Ladder_24ft_Ext",
	"ladder_14": "Ladder_14ft_Roof",
	"pike_poles": "Rack_PikePoles_NYHook",
	"ny_hook": "Rack_PikePoles_NYHook",
}
## Only the big silhouettes are worth drawing into the shadow maps
const SHADOW_CASTERS: Array[String] = ["Rear_HoseBeds", "Booster_Reel_Officer", "LadderRack_Frame", "Ladder_24ft_Ext", "Ladder_14ft_Roof"]
## Our part -> the node that replaces it when engine9_cab_upgrade.gd has mounted v17_engine9_pierce_cab.glb
const SUPERSEDED_BY: Dictionary = {
	"DriverPanel_A171_Accents": "PumpPanel_A171_Real", "Cab_Pierce_Console_Accents": "Pierce_DashCluster",
}
const LEGACY_REAR_BED := "Rear_Supply_HoseBed"    # engine9_compartments.gd: fills the same space as Rear_HoseBeds

var _engine9: Node3D
var _pivot: Node3D
var _kit: Node3D
var _rack_arm: Node3D
var _rack_lowered: bool = false
var _rack_t: float = 0.0                          # 0 stowed .. 1 lowered (raw hydraulic stroke)
var _rack_vel: float = 0.0                        # normalized stroke velocity for smooth hydraulic ramp/cushion
var _rack_moving: bool = false
var _rack_settle_t: float = 0.0                   # brief damped end-stop settle after reaching target
var _rack_settle_amp: float = 0.0
var _rack_tween: Tween                            # retained for backward compatibility; hydraulic state machine drives motion
var _rack_interlock_active: bool = false
var _rack_interlock_toast_cd: float = 0.0
var _cones_left: int = CONE_COUNT
var _wreath_mode: String = "auto"                 # read directly by FirehouseLifeAndUI ("auto", "on", "off")
var _wreath_override_int: int = -1                # -1 = auto calendar, 0 = off, 1 = forced on
var _legacy_stripped: bool = false

# Animated front red/blue Whelen LEDs + hydraulic rack amber warning pips (1 MultiMesh each, zero per-frame allocs)
var _whelen_mmi: MultiMeshInstance3D
var _whelen_mm: MultiMesh
var _whelen_phase: float = 0.0
var _whelen_last_pattern: int = -1
var _rack_warn_mmi: MultiMeshInstance3D
var _rack_warn_mm: MultiMesh
var _rack_warn_last_on: int = -1

# Live visual preconnect bundle nodes split at runtime from the side speedlay chutes & booster reel
var _preconnect_bundles: Dictionary = {}          # line_id -> MeshInstance3D
var _preconnect_deployed: Dictionary = {
	"preconnect_1": false,
	"preconnect_2": false,
	"preconnect_3": false,
	"booster_reel": false,
}
var _compartments_bound: bool = false
var _hose_sys_ref: Node = null
var _hose_poll_t: float = 0.0
var _last_hose_sys_mask: int = 0


func setup(engine9_node: Node3D, visual_pivot: Node3D) -> void:
	if engine9_node == null:
		push_warning("Engine9RealEquipment: no Engine 9 supplied")
		return
	if _pivot != null:
		return
	var target := visual_pivot
	if target == null:
		target = engine9_node.get("visual_pivot") as Node3D
	if target == null:                            # Engine 9 makes it in _ready()
		if not engine9_node.is_node_ready():
			engine9_node.ready.connect(setup.bind(engine9_node, null), CONNECT_ONE_SHOT)
		else:
			push_warning("Engine9RealEquipment: Engine 9 has no visual_pivot")
		return
	_engine9 = engine9_node
	_pivot = target
	name = "Engine9_RealEquipment"
	if get_parent() == null:
		_pivot.add_child(self)
	elif get_parent() != _pivot:
		reparent(_pivot, false)
	transform = Transform3D.IDENTITY

	_load_kit()
	_build_whelen_led_overlays()
	_build_rack_warning_lamps()
	_pose_rack(_rack_t)
	_apply_cones()
	_apply_wreath()
	_yield_to_other_kits()
	_bind_compartments_signals()
	_pivot.child_entered_tree.connect(func(_n: Node) -> void:
		_yield_to_other_kits.call_deferred()
		_bind_compartments_signals.call_deferred()
	)
	var clock := Timer.new()                      # a session can run past midnight
	clock.name = "WreathClock"
	clock.wait_time = WREATH_RECHECK_S
	clock.timeout.connect(_apply_wreath)
	add_child(clock)
	clock.start()


func _load_kit() -> void:
	if not ResourceLoader.exists(KIT_GLB):
		print("Engine9RealEquipment: %s is not exported yet, running without it" % KIT_GLB)
		return
	var scene := load(KIT_GLB) as PackedScene
	if scene == null:
		push_warning("Engine9RealEquipment: cannot load " + KIT_GLB)
		return
	_kit = scene.instantiate() as Node3D
	if _kit == null:
		return
	_kit.name = "Kit"
	add_child(_kit)
	_rack_arm = _part("LadderRack_ArmPivot")
	_seat_front_bumper_hardware()
	_align_rear_traffic_cones()
	_extract_preconnect_bundles()
	var cab := _part("Cab_Pierce_Console_Accents")
	for n: Node in _kit.find_children("*", "GeometryInstance3D", true, false):
		var gi := n as GeometryInstance3D
		var in_cab := cab != null and (gi == cab or cab.is_ancestor_of(gi))
		gi.layers = LAYER_CAB_1P if in_cab else LAYER_EXTERIOR
		gi.visibility_range_end = CAB_RANGE_M if in_cab else EXTERIOR_RANGE_M
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if String(gi.name) in SHADOW_CASTERS \
				else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _part(part_name: String) -> Node3D:
	return _kit.find_child(part_name, true, false) as Node3D if _kit != null else null


func _seat_front_bumper_hardware() -> void:
	## Runtime in-memory mesh adjustment (GLB on disk untouched):
	##   - Tucks the chrome fire bell & mounting bracket cleanly back onto the flat extended stainless front bumper deck
	##     (Z = -4.613..-4.480, Y = 0.902) with zero cantilevered overhang ahead of the bumper lip.
	##   - Tucks the Federal Q2B siren back into the extended center bumper fascia (grille cleanly proud at Z = -4.701,
	##     stator housing anchored deep inside the bumper to Z = -4.406 — zero floating gap even under chassis damage).
	##   - Leaves PORTLAND fascia, windshield 9, driver bumper 9, and quad Whelen bezels/headlamps untouched.
	var front_mi := _part("Front_Bell_Q2B_Lights") as MeshInstance3D
	if front_mi == null or front_mi.mesh == null:
		return
	var src := front_mi.mesh
	var origin := front_mi.position
	var out := ArrayMesh.new()
	var changed := false
	for s in range(src.get_surface_count()):
		var arr := src.surface_get_arrays(s)
		if arr.is_empty():
			continue
		var verts: PackedVector3Array = (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
		if verts.is_empty():
			continue
		var surf_changed := false
		for i in range(verts.size()):
			var wp := verts[i] + origin
			# 1. Chrome locomotive bell + shelf/bracket (officer side: X in 0.14..0.48, Y in 0.76..1.30, Z < -4.55)
			if wp.x > 0.14 and wp.x < 0.48 and wp.y > 0.76 and wp.y < 1.30 and wp.z < -4.55:
				var is_shelf := wp.y < 0.875
				wp += BELL_TUCK_OFFSET
				if is_shelf and wp.z < BELL_SHELF_MIN_Z:
					wp.z = BELL_SHELF_MIN_Z
				verts[i] = wp - origin
				surf_changed = true
			# 2. Federal Q2B siren housing & perforated decal face (center: |X| < 0.18, Y in 0.54..0.92, Z < -4.55)
			elif absf(wp.x) < 0.18 and wp.y > 0.54 and wp.y < 0.92 and wp.z < -4.55:
				wp += Q2B_TUCK_OFFSET
				verts[i] = wp - origin
				surf_changed = true
		if surf_changed:
			changed = true
			arr[Mesh.ARRAY_VERTEX] = verts
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		out.surface_set_material(out.get_surface_count() - 1, src.surface_get_material(s))
	if changed and out.get_surface_count() > 0:
		front_mi.mesh = out


func _align_rear_traffic_cones() -> void:
	## Keeps the 5-cone tailboard stack 100% clear of Bay REAR's right roll-up door frame & sill.
	for i in range(CONE_COUNT):
		var cone := _part("TrafficCone_%d" % i)
		if cone != null:
			cone.position += CONE_CLEARANCE_OFFSET


func _extract_preconnect_bundles() -> void:
	## Splits stowed preconnect hose stacks into toggleable MeshInstance3D children so pulling a line off Engine 9
	## visibly deploys (hides) that exact stowed hose bundle from its chute and repacking restores it cleanly.
	_preconnect_bundles.clear()

	# 1. Driver-side straight-out 1.75" Teal/Green preconnect (preconnect_1)
	var drv_mi := _part("Preconnect_Driver_Panel") as MeshInstance3D
	if drv_mi != null and drv_mi.mesh != null:
		_split_hose_bundles(drv_mi, func(mat_name: String, wp: Vector3) -> String:
			if mat_name == "E9R_Hose" and wp.y > 1.75:
				return "preconnect_1"
			return ""
		)

	# 2. Officer-side straight-out Yellow (preconnect_2) & Red/Pink (preconnect_3) — keeps lower pony suction hose intact!
	var off_mi := _part("Preconnect_Officer_Panel") as MeshInstance3D
	if off_mi != null and off_mi.mesh != null:
		_split_hose_bundles(off_mi, func(mat_name: String, wp: Vector3) -> String:
			if mat_name == "E9R_Hose" and wp.y >= 1.30:
				return "preconnect_3" if wp.z < -1.210 else "preconnect_2"
			return ""
		)

	# 3. Officer upper 1" red rubber booster reel hanging pull-tail (keeps wound drum intact on roof!)
	var reel_mi := _part("Booster_Reel_Officer") as MeshInstance3D
	if reel_mi != null and reel_mi.mesh != null:
		_split_hose_bundles(reel_mi, func(mat_name: String, wp: Vector3) -> String:
			if mat_name == "E9R_Hose" and (wp.x > 0.87 or wp.y < 2.91):
				return "booster_reel"
			return ""
		)

	_apply_preconnect_visibility()


func _split_hose_bundles(owner_mi: MeshInstance3D, classifier: Callable) -> void:
	var src := owner_mi.mesh
	if src == null:
		return
	var origin := owner_mi.position
	var remain := ArrayMesh.new()
	var buckets: Dictionary = {}                  # line_id -> ArrayMesh
	var moved_any := false

	for s in range(src.get_surface_count()):
		var mat := src.surface_get_material(s)
		var mat_name := mat.resource_name if mat != null else ""
		var arr := src.surface_get_arrays(s)
		if arr.is_empty():
			continue
		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		if verts.is_empty():
			continue
		var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
		if idx.is_empty():
			idx.resize(verts.size())
			for vi in range(verts.size()):
				idx[vi] = vi

		if mat_name != "E9R_Hose":
			remain.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			remain.surface_set_material(remain.get_surface_count() - 1, mat)
			continue

		var kept_idx := PackedInt32Array()
		var split_idx: Dictionary = {}            # line_id -> PackedInt32Array
		for t in range(0, idx.size() - 2, 3):
			var i0 := idx[t]
			var i1 := idx[t + 1]
			var i2 := idx[t + 2]
			var c := (verts[i0] + verts[i1] + verts[i2]) / 3.0 + origin
			var lid: String = classifier.call(mat_name, c)
			if lid != "":
				moved_any = true
				if not split_idx.has(lid):
					split_idx[lid] = PackedInt32Array()
				var b_idx: PackedInt32Array = split_idx[lid]
				b_idx.append(i0)
				b_idx.append(i1)
				b_idx.append(i2)
			else:
				kept_idx.append(i0)
				kept_idx.append(i1)
				kept_idx.append(i2)

		if not kept_idx.is_empty():
			var r_arr := arr.duplicate()
			r_arr[Mesh.ARRAY_INDEX] = kept_idx
			remain.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, r_arr)
			remain.surface_set_material(remain.get_surface_count() - 1, mat)

		for lid: String in split_idx:
			var b_idx: PackedInt32Array = split_idx[lid]
			if b_idx.is_empty():
				continue
			if not buckets.has(lid):
				buckets[lid] = ArrayMesh.new()
			var b_mesh: ArrayMesh = buckets[lid]
			var b_arr := arr.duplicate()
			b_arr[Mesh.ARRAY_INDEX] = b_idx
			b_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, b_arr)
			b_mesh.surface_set_material(b_mesh.get_surface_count() - 1, mat)

	if not moved_any:
		return
	if remain.get_surface_count() > 0:
		owner_mi.mesh = remain
	for lid: String in buckets:
		var bmi := MeshInstance3D.new()
		bmi.name = "PreconnectBundle_" + lid
		bmi.mesh = buckets[lid]
		bmi.layers = LAYER_EXTERIOR
		bmi.visibility_range_end = EXTERIOR_RANGE_M
		bmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		owner_mi.add_child(bmi)
		_preconnect_bundles[lid] = bmi


func _yield_to_other_kits() -> void:
	## Keeps two versions of the same hardware from showing at once, whichever order they were mounted in.
	if _kit == null or _pivot == null:
		return
	for ours: String in SUPERSEDED_BY:
		var part := _part(ours)
		if part != null:
			part.visible = _pivot.find_child(SUPERSEDED_BY[ours], true, false) == null
	var old_bed := _pivot.find_child(LEGACY_REAR_BED, true, false) as Node3D
	if old_bed != null and _part("Rear_HoseBeds") != null:
		old_bed.visible = false
	for old_cross_name in ["Crosslay_HoseBed", "e9_crosslay_hosebed"]:
		var old_c := _pivot.find_child(old_cross_name, true, false) as Node3D
		if old_c != null:
			old_c.visible = false
	if not _legacy_stripped:
		_strip_legacy_livery_duplicates()


func _strip_legacy_livery_duplicates() -> void:
	## Strips the 4 superseded legacy geometries baked into pfr_engine9_livery_kit.glb (static side ladder,
	## duplicate driver-side Q2B siren, front bumper trash-line tray, and top crosslay box) so only the real A171 hardware shows.
	var liv := _pivot.find_child("pfr_engine9_livery_kit", true, false) as MeshInstance3D
	if liv == null or liv.mesh == null:
		return
	_legacy_stripped = true
	var src := liv.mesh
	var out := ArrayMesh.new()
	var changed := false
	for s in range(src.get_surface_count()):
		var arr := src.surface_get_arrays(s)
		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		if verts.is_empty():
			continue
		var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
		if idx.is_empty():
			idx.resize(verts.size())
			for vi in range(verts.size()):
				idx[vi] = vi
		var kept := PackedInt32Array()
		for t in range(0, idx.size(), 3):
			var c := (verts[idx[t]] + verts[idx[t + 1]] + verts[idx[t + 2]]) / 3.0
			# 1. Old static officer-side ladder (replaced by articulated right-side hydraulic drop-down rack)
			if c.x > 1.15 and c.y > 1.70 and c.y < 2.52 and c.z > -0.15 and c.z < 4.65:
				changed = true; continue
			# 2. Old duplicate driver-side Q2B (real Engine 9 Q2B sits center-bumper under the grille)
			if c.x < -0.56 and c.z < -4.20 and c.y > 0.85 and c.y < 1.38:
				changed = true; continue
			# 3. Old bulky front bumper hose tray (real Engine 9 has clean diamond-plate deck + chrome fire bell + wreath)
			if absf(c.x) < 0.565 and c.z < -4.15 and c.z > -4.78 and c.y > 0.87 and c.y < 1.42:
				changed = true; continue
			# 4. Old roof crosslay box (replaced by real left/right straight-out side speedlays + officer booster reel)
			if c.y > 2.81 and c.z > -0.04 and c.z < 0.76:
				changed = true; continue
			kept.append_array([idx[t], idx[t + 1], idx[t + 2]])
		if not kept.is_empty():
			arr[Mesh.ARRAY_INDEX] = kept
			out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			out.surface_set_material(out.get_surface_count() - 1, src.surface_get_material(s))
	if changed and out.get_surface_count() > 0:
		liv.mesh = out


# =============================================================================
# FRONT WHELEN RED/BLUE LED SYNC & RACK INTERLOCK BEACONS (1 DRAW CALL EACH)
# =============================================================================

func _build_whelen_led_overlays() -> void:
	if _kit == null:
		return
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.no_depth_test = false
	var qm := QuadMesh.new()
	qm.size = Vector2(0.126, 0.092)
	qm.material = mat
	_whelen_mm = MultiMesh.new()
	_whelen_mm.transform_format = MultiMesh.TRANSFORM_3D
	_whelen_mm.use_colors = true
	_whelen_mm.mesh = qm
	_whelen_mm.instance_count = WHELEN_FRONT_SPECS.size()
	var face_front := Basis(Vector3.UP, PI)       # QuadMesh faces +Z; flip to face -Z (forward)
	for i in range(WHELEN_FRONT_SPECS.size()):
		var spec: Dictionary = WHELEN_FRONT_SPECS[i]
		_whelen_mm.set_instance_transform(i, Transform3D(face_front, spec["pos"] as Vector3))
		_whelen_mm.set_instance_color(i, Color(0.0, 0.0, 0.0, 0.0))
	_whelen_mmi = MultiMeshInstance3D.new()
	_whelen_mmi.name = "Front_Whelen_LED_Sync"
	_whelen_mmi.multimesh = _whelen_mm
	_whelen_mmi.layers = LAYER_EXTERIOR
	_whelen_mmi.visibility_range_end = EXTERIOR_RANGE_M
	_whelen_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_whelen_mmi.visible = false
	add_child(_whelen_mmi)


func _build_rack_warning_lamps() -> void:
	## Subtle amber hydraulic-in-motion / lowered interlock lamps seated on the two Zico rack arm housings.
	if _rack_arm == null:
		return
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	var qm := QuadMesh.new()
	qm.size = Vector2(0.044, 0.114)
	qm.material = mat
	_rack_warn_mm = MultiMesh.new()
	_rack_warn_mm.transform_format = MultiMesh.TRANSFORM_3D
	_rack_warn_mm.use_colors = true
	_rack_warn_mm.mesh = qm
	_rack_warn_mm.instance_count = 2
	var face_out := Basis(Vector3.UP, PI * 0.5)   # Faces +X (officer side)
	# Local to LadderRack_ArmPivot (RACK_PIVOT = (1.245, 2.254, 2.280)); matches build_rack_frame() scene lamps
	var arm_lamp_y := 3.190 - RACK_PIVOT.y
	var arm_lamp_x := 0.053
	_rack_warn_mm.set_instance_transform(0, Transform3D(face_out, Vector3(arm_lamp_x, arm_lamp_y, 0.020 - RACK_PIVOT.z)))
	_rack_warn_mm.set_instance_transform(1, Transform3D(face_out, Vector3(arm_lamp_x, arm_lamp_y, 4.540 - RACK_PIVOT.z)))
	for i in range(2):
		_rack_warn_mm.set_instance_color(i, Color(0.0, 0.0, 0.0, 0.0))
	_rack_warn_mmi = MultiMeshInstance3D.new()
	_rack_warn_mmi.name = "Rack_Hydraulic_WarningLamps"
	_rack_warn_mmi.multimesh = _rack_warn_mm
	_rack_warn_mmi.layers = LAYER_EXTERIOR
	_rack_warn_mmi.visibility_range_end = EXTERIOR_RANGE_M
	_rack_warn_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_rack_warn_mmi.visible = false
	_rack_arm.add_child(_rack_warn_mmi)


func _process(delta: float) -> void:
	if _pivot == null:
		return
	if _rack_moving or _rack_settle_t > 0.0:
		_step_rack_hydraulic(delta)
	_update_rack_interlock(delta)
	_update_whelen_leds(delta)
	_hose_poll_t += delta
	if _hose_poll_t >= 0.25:
		_hose_poll_t = 0.0
		_sync_preconnect_deployments()


func _update_whelen_leds(delta: float) -> void:
	if _whelen_mmi == null or _whelen_mm == null or _engine9 == null:
		return
	var strobes := bool(_engine9.get("strobes_on"))
	if not strobes:
		if _whelen_mmi.visible:
			_whelen_mmi.visible = false
			_whelen_last_pattern = -1
		return
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	if cam != null and cam.global_position.distance_squared_to(_engine9.global_position) > EXTERIOR_RANGE_M * EXTERIOR_RANGE_M:
		_whelen_mmi.visible = false
		return
	_whelen_mmi.visible = true
	_whelen_phase = fmod(_whelen_phase + delta * 11.5, 8.0)
	# Authentic Whelen CometFlash alternating triple-burst pattern (driver red 0..3, officer blue 4..7)
	var step := int(_whelen_phase)
	if step == _whelen_last_pattern:
		return
	_whelen_last_pattern = step
	var red_on := (step == 0 or step == 2)
	var blue_on := (step == 4 or step == 6)
	var red_inner_on := (step == 1 or step == 2)
	var blue_inner_on := (step == 5 or step == 6)
	var gates: Array[bool] = [red_on, red_inner_on, blue_inner_on, blue_on]
	for i in range(4):
		var base: Color = WHELEN_FRONT_SPECS[i]["color"]
		var c := Color(base.r, base.g, base.b, 0.82) if gates[i] else Color(base.r * 0.14, base.g * 0.14, base.b * 0.14, 0.18)
		_whelen_mm.set_instance_color(i, c)


# =============================================================================
# HOLIDAY WREATH
# =============================================================================

func is_holiday_wreath_season() -> bool:
	## Nov 25 – Jan 10 (and day after US Thanksgiving when Thanksgiving falls earlier than Nov 24).
	return is_wreath_date(Time.get_date_dict_from_system())


static func is_wreath_date(date: Dictionary) -> bool:
	var month: int = int(date.get("month", 1))
	var day: int = int(date.get("day", 1))
	match month:
		12:
			return true
		1:
			return day <= WREATH_LAST_DAY
		11:
			var tg_next := thanksgiving_day(int(date.get("year", 2026))) + 1
			return day >= mini(WREATH_FIRST_NOV_DAY, tg_next)
	return false


static func thanksgiving_day(year: int) -> int:
	## Day of November of the fourth Thursday, 22..28.
	var first := {"year": year, "month": Time.MONTH_NOVEMBER, "day": 1, "hour": 12, "minute": 0, "second": 0}
	var weekday: int = Time.get_datetime_dict_from_unix_time(Time.get_unix_time_from_datetime_dict(first))["weekday"]
	return 1 + posmod(Time.WEEKDAY_THURSDAY - weekday, 7) + 21


func set_holiday_wreath_override(mode: int) -> void:
	## -1 = live calendar (Nov 25 – Jan 10 / Thanksgiving+1), 0 = off, 1 = forced on.
	_wreath_override_int = clampi(mode, -1, 1)
	match _wreath_override_int:
		0:
			set_wreath_override("off")
		1:
			set_wreath_override("on")
		_:
			set_wreath_override("auto")


func get_holiday_wreath_override() -> int:
	return _wreath_override_int


func is_holiday_wreath_visible() -> bool:
	return _wreath_mode == "on" or (_wreath_mode == "auto" and is_holiday_wreath_season())


func set_wreath_override(mode: String) -> void:
	## "auto" follows the calendar, "on" and "off" ignore it.
	if not mode in ["auto", "on", "off"]:
		push_warning("Engine9RealEquipment: wreath mode '%s' is not auto, on or off" % mode)
		return
	_wreath_mode = mode
	_wreath_override_int = 1 if mode == "on" else (0 if mode == "off" else -1)
	_apply_wreath()


func _apply_wreath() -> void:
	var wreath := _part("Holiday_Wreath")
	if wreath != null:
		wreath.visible = is_holiday_wreath_visible()


# =============================================================================
# HYDRAULIC LADDER RACK (ZICO QUIC-LIFT EASING + SAFETY INTERLOCK)
# =============================================================================

func toggle_ladder_rack() -> Vector3:
	return set_ladder_rack_lowered(not _rack_lowered)


func set_ladder_rack_lowered(lowered: bool) -> Vector3:
	## Starts the smooth hydraulic Zico Quic-Lift cycle and returns where the ladders hang once lowered, in world space.
	## Can be reversed cleanly mid-swing without snapping.
	if lowered != _rack_lowered:
		_rack_lowered = lowered
		if _rack_tween != null:
			_rack_tween.kill()
			_rack_tween = null
		_rack_settle_t = 0.0
		_rack_settle_amp = 0.0
		var goal := 1.0 if lowered else 0.0
		if is_inside_tree():
			_rack_moving = true
		else:
			_rack_moving = false
			_rack_vel = 0.0
			_pose_rack(goal)
	return get_lowered_rack_position()


func is_ladder_rack_lowered() -> bool:
	## True from the moment it is sent down. See is_ladder_rack_moving() before taking anything off it.
	return _rack_lowered


func is_ladder_rack_moving() -> bool:
	return _rack_moving or (_rack_tween != null and _rack_tween.is_running())


func get_rack_progress() -> float:
	return _rack_t


func is_drive_interlock_triggered() -> bool:
	return _rack_interlock_active


func get_lowered_rack_position() -> Vector3:
	var hang := (RACK_CARGO - RACK_PIVOT).rotated(Vector3.BACK, deg_to_rad(RACK_LOWERED_DEG))
	return _to_world(RACK_PIVOT + hang)


func _step_rack_hydraulic(delta: float) -> void:
	var safe_dt := clampf(delta, 0.0, 0.05)
	var goal := 1.0 if _rack_lowered else 0.0
	if _rack_moving:
		var remaining := goal - _rack_t
		var dir := signf(remaining)
		var dist := absf(remaining)
		# Realistic Zico hydraulic cylinder profile:
		#   - Slow pressure build / unlatch off the cradles (near start)
		#   - Steady constant-flow hydraulic swing (cruise speed 1 / RACK_SECONDS)
		#   - Cushioned hydraulic port damping over the final 16% of stroke
		var cruise := 1.16 / RACK_SECONDS
		var cushion := clampf(dist / 0.16, 0.12, 1.0)
		var desired_vel := dir * cruise * cushion
		var accel := 2.4 if (dir * _rack_vel >= 0.0) else 4.2   # Smooth ramp-up, prompt reversal
		_rack_vel = move_toward(_rack_vel, desired_vel, accel * safe_dt)
		_rack_t += _rack_vel * safe_dt
		if (dir > 0.0 and _rack_t >= goal) or (dir < 0.0 and _rack_t <= goal) or dist <= 0.0008:
			_rack_t = goal
			_rack_vel = 0.0
			_rack_moving = false
			_rack_settle_t = 0.28
			_rack_settle_amp = 0.42 if _rack_lowered else 0.0   # Subtle stop cushion outward only (never into roof)
			_pose_rack(_rack_t)
			ladder_rack_moved.emit(_rack_lowered)
			return
		_pose_rack(_rack_t)
	elif _rack_settle_t > 0.0:
		_rack_settle_t = maxf(0.0, _rack_settle_t - safe_dt)
		var u := 1.0 - (_rack_settle_t / 0.28)
		var wobble := sin(u * PI * 2.0) * exp(-u * 5.0) * _rack_settle_amp
		_pose_rack_deg(RACK_LOWERED_DEG * _rack_t + wobble)
		if _rack_settle_t <= 0.0:
			_pose_rack(_rack_t)


func _update_rack_interlock(delta: float) -> void:
	if _rack_interlock_toast_cd > 0.0:
		_rack_interlock_toast_cd = maxf(0.0, _rack_interlock_toast_cd - delta)
	var rack_out := _rack_lowered or _rack_t > 0.02
	var trying_to_drive := false
	if rack_out and _engine9 != null and bool(_engine9.get("is_driven")):
		var spd := absf(float(_engine9.get("speed_mps")))
		var thr := absf(float(_engine9.get("last_throttle")))
		var parked := bool(_engine9.get("parking_brake"))
		trying_to_drive = spd > 0.25 or thr > 0.12 or not parked

	if trying_to_drive != _rack_interlock_active:
		_rack_interlock_active = trying_to_drive
		ladder_rack_interlock_warning.emit(_rack_interlock_active, RACK_INTERLOCK_MSG if _rack_interlock_active else "")
		if _rack_interlock_active:
			_emit_interlock_toast()
	elif _rack_interlock_active and _rack_interlock_toast_cd <= 0.0:
		_emit_interlock_toast()

	# Drive officer-side rack arm amber warning lamps while moving, lowered, or interlock active
	if _rack_warn_mmi != null and _rack_warn_mm != null:
		if not rack_out:
			if _rack_warn_mmi.visible:
				_rack_warn_mmi.visible = false
				_rack_warn_last_on = -1
		else:
			_rack_warn_mmi.visible = true
			var rate := 8.5 if _rack_interlock_active else (4.0 if _rack_moving else 1.8)
			var lit := 1 if (fmod(Time.get_ticks_msec() * 0.001 * rate, 1.0) < 0.52) else 0
			var mode_key := (2 if _rack_interlock_active else 0) + lit
			if mode_key != _rack_warn_last_on:
				_rack_warn_last_on = mode_key
				var col := Color(2.4, 0.32, 0.06, 0.90) if _rack_interlock_active else Color(2.0, 1.18, 0.08, 0.78)
				if lit == 0:
					col = Color(0.28, 0.16, 0.02, 0.20)
				_rack_warn_mm.set_instance_color(0, col)
				_rack_warn_mm.set_instance_color(1, col)


func _emit_interlock_toast() -> void:
	_rack_interlock_toast_cd = RACK_INTERLOCK_TOAST_COOLDOWN_S
	if not is_inside_tree():
		return
	var root := get_tree().current_scene
	if root != null and root.has_method("_show_toast"):
		root.call("_show_toast", RACK_INTERLOCK_MSG, 3.2)


func _pose_rack(t: float) -> void:
	# One hinge: the cargo rises off the roof, swings out past the officer side, then comes down beside it
	_rack_t = clampf(t, 0.0, 1.0)
	var eased := _hydraulic_curve(_rack_t)
	_pose_rack_deg(RACK_LOWERED_DEG * eased)


func _pose_rack_deg(angle_deg: float) -> void:
	if _rack_arm != null:
		_rack_arm.rotation = Vector3(0.0, 0.0, deg_to_rad(angle_deg))


static func _hydraulic_curve(t: float) -> float:
	## Smooth quintic-blended hydraulic travel curve (zero linear snap at either end stop).
	var u := clampf(t, 0.0, 1.0)
	var smooth := u * u * u * (u * (u * 6.0 - 15.0) + 10.0)
	return lerpf(u, smooth, 0.65)


func set_rack_item_visible(item_name: String, visible_on_rack: bool) -> void:
	## "ladder_24", "ladder_14", "pike_poles" (or "ny_hook").
	if not RACK_ITEMS.has(item_name):
		push_warning("Engine9RealEquipment: no rack item '%s'" % item_name)
		return
	var item := _part(RACK_ITEMS[item_name])
	if item != null:
		item.visible = visible_on_rack


# =============================================================================
# LIVE VISUAL PRECONNECT DEPLOYMENT STATE, HOSE INLETS & CONES
# =============================================================================

func set_preconnect_deployed(line_id: String, deployed: bool) -> void:
	## Visually deploys (hides) or repacks (shows) the stowed preconnect hose bundle on Engine 9.
	if not _preconnect_deployed.has(line_id):
		return
	var prev: bool = bool(_preconnect_deployed[line_id])
	if prev == deployed:
		return
	_preconnect_deployed[line_id] = deployed
	_apply_preconnect_visibility()
	preconnect_deployment_changed.emit(line_id, deployed)


func is_preconnect_deployed(line_id: String) -> bool:
	return bool(_preconnect_deployed.get(line_id, false))


func get_deployed_preconnect_ids() -> PackedStringArray:
	var out := PackedStringArray()
	for lid: String in _preconnect_deployed:
		if bool(_preconnect_deployed[lid]):
			out.append(lid)
	return out


func _apply_preconnect_visibility() -> void:
	for lid: String in _preconnect_bundles:
		var node: Node3D = _preconnect_bundles[lid]
		if is_instance_valid(node):
			node.visible = not bool(_preconnect_deployed.get(lid, false))


func _bind_compartments_signals() -> void:
	if _compartments_bound or _pivot == null:
		return
	var comp := _pivot.get_node_or_null("Engine9_Compartments")
	if comp == null:
		return
	_compartments_bound = true
	if comp.has_signal("hoseline_taken") and not comp.is_connected("hoseline_taken", _on_hoseline_taken):
		comp.connect("hoseline_taken", _on_hoseline_taken)
	if comp.has_signal("hoseline_returned") and not comp.is_connected("hoseline_returned", _on_hoseline_returned):
		comp.connect("hoseline_returned", _on_hoseline_returned)


func _on_hoseline_taken(line_id: String, _side: int) -> void:
	set_preconnect_deployed(line_id, true)


func _on_hoseline_returned(line_id: String) -> void:
	set_preconnect_deployed(line_id, false)


func _sync_preconnect_deployments() -> void:
	## Keeps side speedlay & booster reel visual bundles synced with ModularHoseSystem when lines are stretched/repacked.
	if _preconnect_bundles.is_empty() or not is_inside_tree():
		return
	if _engine9 != null:
		var cam := get_viewport().get_camera_3d()
		if cam != null and cam.global_position.distance_squared_to(_engine9.global_position) > 2500.0:
			return
	if not is_instance_valid(_hose_sys_ref):
		var scene := get_tree().current_scene
		if scene != null:
			var hs: Variant = scene.get("hose_system")
			if hs is Node and is_instance_valid(hs):
				_hose_sys_ref = hs as Node
	if not is_instance_valid(_hose_sys_ref):
		return
	var lines_v: Variant = _hose_sys_ref.get("lines")
	if not (lines_v is Array):
		return
	var mask := 0
	for ln in (lines_v as Array):
		if ln is Object:
			var lid := str((ln as Object).get("line_id"))
			match lid:
				"preconnect_1": mask |= 1
				"preconnect_2": mask |= 2
				"preconnect_3": mask |= 4
				"booster_reel": mask |= 8
	if mask == _last_hose_sys_mask:
		return
	var changed := mask ^ _last_hose_sys_mask
	_last_hose_sys_mask = mask
	if (changed & 1) != 0:
		set_preconnect_deployed("preconnect_1", (mask & 1) != 0)
	if (changed & 2) != 0:
		set_preconnect_deployed("preconnect_2", (mask & 2) != 0)
	if (changed & 4) != 0:
		set_preconnect_deployed("preconnect_3", (mask & 4) != 0)
	if (changed & 8) != 0:
		set_preconnect_deployed("booster_reel", (mask & 8) != 0)


func get_preconnect_inlet(side: String, idx: int) -> Vector3:
	## World position where a line leaves the truck. Only "officer" has two (0 = pink, 1 = yellow); elsewhere idx is ignored.
	if not INLETS.has(side):
		push_warning("Engine9RealEquipment: no hose inlet '%s'" % side)
		return _to_world(Vector3.ZERO)
	var points: Array = INLETS[side]
	return _to_world(points[clampi(idx, 0, points.size() - 1)])


func pop_traffic_cone() -> bool:
	## Takes the top cone off the stack. False when all five are already out.
	if _cones_left <= 0:
		return false
	_cones_left -= 1
	_apply_cones()
	traffic_cones_changed.emit(_cones_left)
	return true


func restore_traffic_cones() -> void:
	_cones_left = CONE_COUNT
	_apply_cones()
	traffic_cones_changed.emit(_cones_left)


func get_traffic_cones_left() -> int:
	return _cones_left


func _apply_cones() -> void:
	for i in range(CONE_COUNT):
		var cone := _part("TrafficCone_%d" % i)
		if cone != null:
			cone.visible = i < _cones_left


func _to_world(local: Vector3) -> Vector3:
	return _pivot.global_transform * local if _pivot != null and _pivot.is_inside_tree() else local
