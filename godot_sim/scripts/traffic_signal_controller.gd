class_name TrafficSignalController
extends Node3D
## Official PBOT traffic signals with green-wave coordination, Opticom emergency preemption for Engine 9,
## and fast "what is ahead of me?" lookups for signals, STOP signs and TriMet bus stops.
##
## Conventions: gx = East, gy = Up, gz = -North. fwd_xz = Vector2(dx, dz); driver's right = (-dz, dx).
## "NS" is the signal phase for traffic travelling mostly along Z, "EW" for traffic mostly along X.

enum LightState { GREEN, YELLOW, RED }
enum Axis { NS, EW }
enum Phase { NS_GREEN, NS_YELLOW, NS_CLEAR, EW_GREEN, EW_YELLOW, EW_CLEAR }
## COORDINATED follows the shared clock; PREEMPTED serves Engine 9; RECOVERING holds the served green
## until the shared clock reaches that same green, so the intersection rejoins the green wave seamlessly.
enum Mode { COORDINATED, PREEMPTED, RECOVERING }

const PHASE_SECONDS: Array[float] = [22.0, 3.5, 1.5, 18.0, 3.5, 1.5]
const CYCLE_SECONDS := 50.0
const GREEN_WAVE_MPS := 11.2          # 25 mph progression, northbound and eastbound

const DEDUPE_RADIUS_M := 18.0
const ST9_SIGNAL_Z := -14.0
const RIGGED_INTERSECTIONS := 22      # nearest official intersections with 3D heads, in addition to Station 9
const RIG_CULL_M := 380.0

const SIGNAL_NEAR_M := 4.0
const SIGNAL_FAR_M := 22.0
const SIGNAL_LATERAL_M := 7.5
const STOP_LINE_M := 7.5              # closer than this the vehicle is already in the intersection: clear it
const HUD_RANGE_M := 65.0
const HUD_LATERAL_M := 12.0           # wider than AI corridor: Engine 9 may straddle or oppose lanes

const GRID_CELL_M := 32.0             # must be >= the longest gridded look-ahead (26 m bus stop query)
const STREET_SNAP_M := 16.0           # a bus stop further than this from known streets has no known axis

const LENS_LIT_ENERGY := 5.5
const LENS_OFF_ENERGY := 0.05
const LENS_COLORS: Array[Color] = [Color(0.03, 1.0, 0.14), Color(1.0, 0.42, 0.02), Color(1.0, 0.05, 0.03)]  # indexed by LightState
const STATE_NAMES: Array[String] = ["GREEN", "YELLOW", "RED"]

# Rig geometry in approach-local space: the driver travels toward -Z, origin = intersection centre.
const POLE_OFFSET_M := 9.6
const ARM_Y := 6.65
const HEAD_Y := 5.95
const HEAD_XS: Array[float] = [1.6, 4.4]
const LENS_PITCH_M := 0.34


## One mast arm facing one approach.
class SignalRig:
	var axis: int = Axis.NS
	var shown_state: int = -1
	var lenses: Array[MeshInstance3D] = []   # indexed by LightState
	var opticom_lamp: MeshInstance3D
	var road_glow: SpotLight3D


class IntersectionSignal:
	var id: int = -1
	var pos: Vector3 = Vector3.ZERO
	var is_station9: bool = false
	var offset_s: float = 0.0
	var phase: int = Phase.NS_GREEN
	var phase_t: float = 0.0
	var mode: int = Mode.COORDINATED
	var served_axis: int = Axis.NS
	var rigs: Array[SignalRig] = []
	var opticom_light: OmniLight3D

	func state_for(axis: int) -> int:
		if axis == Axis.NS:
			if phase == Phase.NS_GREEN: return LightState.GREEN
			if phase == Phase.NS_YELLOW: return LightState.YELLOW
		else:
			if phase == Phase.EW_GREEN: return LightState.GREEN
			if phase == Phase.EW_YELLOW: return LightState.YELLOW
		return LightState.RED


var world_data: WorldData
var engine9_ref: Engine9Controller

## Opticom detection radius around each intersection.
var opticom_range_m: float = 80.0
## Real emitters cut out when the parking brake is set. Set true so a parked, undriven Engine 9 with its
## strobes left on does not hold nearby signals indefinitely.
var inhibit_opticom_when_parked: bool = false

var intersections: Array[IntersectionSignal] = []
var stop_sign_positions: PackedVector3Array = PackedVector3Array()
var bus_stop_positions: PackedVector3Array = PackedVector3Array()

var _clock: float = 0.0
var _e9_axis: int = Axis.NS

var _signal_xz: PackedVector2Array = PackedVector2Array()
var _stop_xz: PackedVector2Array = PackedVector2Array()
var _stop_heading: PackedVector2Array = PackedVector2Array()   # travel direction each STOP sign controls
var _bus_xz: PackedVector2Array = PackedVector2Array()
var _bus_axis: PackedVector2Array = PackedVector2Array()       # street axis each stop serves (ZERO = unknown)
var _no_headings: PackedVector2Array = PackedVector2Array()
var _signal_grid: Dictionary = {}
var _stop_grid: Dictionary = {}
var _bus_grid: Dictionary = {}

var _mats_lit: Array[StandardMaterial3D] = []
var _mats_off: Array[StandardMaterial3D] = []
var _mat_opticom: StandardMaterial3D
var _rig_mesh: ArrayMesh
var _lens_meshes: Array[ArrayMesh] = []
var _opticom_mesh: SphereMesh


func setup(wd: WorldData, e9: Engine9Controller, instances_dict: Dictionary) -> void:
	name = "TrafficSignalController"
	world_data = wd
	engine9_ref = e9
	_reset()

	var st9_y := wd.st9_z0 if wd else 48.60
	var chavez_x := wd.chavez_x if wd else -36.03

	# Station 9 goes first so it absorbs PBOT's own record for the same crosswalk signal (12 m south).
	_add_intersection(Vector3(chavez_x, st9_y, ST9_SIGNAL_Z), true, chavez_x)
	var raw_signals: Array = instances_dict.get("signals", [])
	for s in raw_signals:
		if s is Array and s.size() >= 3:
			_add_intersection(Vector3(float(s[0]), float(s[1]), float(s[2])), false, chavez_x)
	_signal_grid = _build_grid(_signal_xz)

	var raw_stops: Array = instances_dict.get("signs_stop", [])
	for s in raw_stops:
		if s is Array and s.size() >= 3:
			stop_sign_positions.append(Vector3(float(s[0]), float(s[1]), float(s[2])))
			_stop_xz.append(Vector2(float(s[0]), float(s[2])))
			# PBOT sign rotation: controlled traffic travels along the sign's local -X.
			var heading := Vector2.ZERO
			if s.size() >= 4:
				var yaw := float(s[3])
				heading = Vector2(-cos(yaw), sin(yaw))
			_stop_heading.append(heading)
	_stop_grid = _build_grid(_stop_xz)

	var streets := _collect_street_segments(chavez_x)
	var raw_bus: Array = instances_dict.get("trimet_stops", [])
	for s in raw_bus:
		if s is Array and s.size() >= 3:
			var xz := Vector2(float(s[0]), float(s[2]))
			bus_stop_positions.append(Vector3(xz.x, float(s[1]), xz.y))
			_bus_xz.append(xz)
			_bus_axis.append(_nearest_street_axis(xz, streets))
	_bus_grid = _build_grid(_bus_xz)

	_build_shared_resources()
	var rigged := _build_rigs()
	_step_signals(0.0)
	_update_visuals()

	print("  TrafficSignalController: %d official PBOT signals -> %d controllers (incl. Station 9), %d with 3D heads, %d STOP signs, %d TriMet stops" % [
		raw_signals.size(), intersections.size(), rigged, stop_sign_positions.size(), bus_stop_positions.size()])


func _reset() -> void:
	for c in get_children():
		c.queue_free()
	intersections.clear()
	stop_sign_positions.clear()
	bus_stop_positions.clear()
	_signal_xz.clear()
	_stop_xz.clear()
	_stop_heading.clear()
	_bus_xz.clear()
	_bus_axis.clear()
	_clock = 0.0


func _add_intersection(p: Vector3, station9: bool, chavez_x: float) -> void:
	var xz := Vector2(p.x, p.z)
	for q in _signal_xz:
		if q.distance_to(xz) < DEDUPE_RADIUS_M:
			return
	var sig := IntersectionSignal.new()
	sig.id = intersections.size()
	sig.pos = p
	sig.is_station9 = station9
	# Green arrives later the further north (-Z) or east (+X) the intersection is. Chavez drifts a few
	# metres in X along its length, so its own corridor is timed on Z alone.
	var travel_m := ST9_SIGNAL_Z - p.z
	if absf(p.x - chavez_x) > 30.0:
		travel_m += p.x - chavez_x
	sig.offset_s = fposmod(travel_m / GREEN_WAVE_MPS, CYCLE_SECONDS)
	intersections.append(sig)
	_signal_xz.append(xz)


# --- Bus stop street matching ------------------------------------------------------------------------

func _collect_street_segments(chavez_x: float) -> Array[PackedVector2Array]:
	var segs: Array[PackedVector2Array] = []
	if world_data:
		for lane in world_data.traffic_lanes:
			var pts: Array = lane.get("pts", [])
			for i in range(pts.size() - 1):
				segs.append(PackedVector2Array([
					Vector2(float(pts[i][0]), float(pts[i][1])),
					Vector2(float(pts[i + 1][0]), float(pts[i + 1][1]))]))
	# traffic_lanes omits most of Chavez, but its signals trace the centreline.
	var chavez: Array[Vector2] = []
	for q in _signal_xz:
		if absf(q.x - chavez_x) < 30.0:
			chavez.append(q)
	chavez.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.y < b.y)
	for i in range(chavez.size() - 1):
		segs.append(PackedVector2Array([chavez[i], chavez[i + 1]]))
	return segs


func _nearest_street_axis(p: Vector2, segs: Array[PackedVector2Array]) -> Vector2:
	var best := STREET_SNAP_M
	var axis := Vector2.ZERO
	for s in segs:
		var d := Geometry2D.get_closest_point_to_segment(p, s[0], s[1]).distance_to(p)
		if d < best:
			best = d
			axis = (s[1] - s[0]).normalized()
	return axis


# --- Signal timing -----------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if intersections.is_empty():
		return
	_clock += delta
	_step_signals(delta)
	_update_visuals()


func _step_signals(delta: float) -> void:
	var requesting := _is_opticom_active()
	var e9_xz := Vector2.ZERO
	if requesting:
		var ep := engine9_ref.global_position
		e9_xz = Vector2(ep.x, ep.z)
		_update_engine9_axis()

	for sig in intersections:
		if requesting and _signal_xz[sig.id].distance_to(e9_xz) <= opticom_range_m:
			sig.mode = Mode.PREEMPTED
			sig.served_axis = _e9_axis
		elif sig.mode == Mode.PREEMPTED:
			sig.mode = Mode.RECOVERING

		if sig.mode == Mode.COORDINATED:
			_apply_schedule(sig)
			continue
		_advance_toward(sig, delta)
		if sig.mode == Mode.RECOVERING:
			var green := _green_phase(sig.served_axis)
			if sig.phase == green and _scheduled(sig).x == green:
				sig.mode = Mode.COORDINATED
				_apply_schedule(sig)


func _is_opticom_active() -> bool:
	if engine9_ref == null or not is_instance_valid(engine9_ref) or not engine9_ref.is_inside_tree():
		return false
	if inhibit_opticom_when_parked and not engine9_ref.is_driven and absf(engine9_ref.speed_mps) < 0.5:
		return false
	var siren := engine9_ref.siren_audio
	return engine9_ref.strobes_on or (siren != null and siren.siren_mode > 0)


func _update_engine9_axis() -> void:
	# The 20% dead band stops the request flipping between axes while Engine 9 turns or drives diagonally.
	var f := -engine9_ref.global_transform.basis.z
	if absf(f.z) > absf(f.x) * 1.2:
		_e9_axis = Axis.NS
	elif absf(f.x) > absf(f.z) * 1.2:
		_e9_axis = Axis.EW


static func _green_phase(axis: int) -> int:
	return Phase.NS_GREEN if axis == Axis.NS else Phase.EW_GREEN


## Scheduled phase (x) and seconds elapsed in it (y) from the shared clock.
func _scheduled(sig: IntersectionSignal) -> Vector2:
	var t := fposmod(_clock - sig.offset_s, CYCLE_SECONDS)
	for i in range(PHASE_SECONDS.size()):
		if t < PHASE_SECONDS[i]:
			return Vector2(i, t)
		t -= PHASE_SECONDS[i]
	return Vector2(Phase.NS_GREEN, 0.0)


func _apply_schedule(sig: IntersectionSignal) -> void:
	var s := _scheduled(sig)
	sig.phase = int(s.x)
	sig.phase_t = s.y


## Moves to the served axis' green and holds it. Conflicting traffic always gets a full yellow and all-red.
func _advance_toward(sig: IntersectionSignal, delta: float) -> void:
	var target := _green_phase(sig.served_axis)
	sig.phase_t += delta
	if sig.phase == target:
		return
	match sig.phase:
		Phase.NS_GREEN, Phase.EW_GREEN:
			sig.phase += 1
			sig.phase_t = 0.0
		Phase.NS_YELLOW, Phase.EW_YELLOW:
			if sig.phase_t >= PHASE_SECONDS[sig.phase]:
				sig.phase += 1
				sig.phase_t = 0.0
		_:
			if sig.phase_t >= PHASE_SECONDS[sig.phase]:
				sig.phase = target
				sig.phase_t = 0.0


# --- 3D signal heads ---------------------------------------------------------------------------------

func _build_shared_resources() -> void:
	if _rig_mesh:
		return
	for c in LENS_COLORS:
		_mats_lit.append(_lens_material(c, c, LENS_LIT_ENERGY))
		_mats_off.append(_lens_material(c * 0.16, c, LENS_OFF_ENERGY))
	_mat_opticom = _lens_material(Color.WHITE, Color(0.92, 0.96, 1.0), 9.0)

	var steel := SurfaceTool.new()
	var black := SurfaceTool.new()
	var yellow := SurfaceTool.new()
	for st: SurfaceTool in [steel, black, yellow]:
		st.begin(Mesh.PRIMITIVE_TRIANGLES)

	# Pole starts below grade so it stays planted on sloped corners.
	var arm_tip_x := HEAD_XS[0] - 0.4
	var arm_len := POLE_OFFSET_M - arm_tip_x
	_append_cylinder(steel, Vector3(POLE_OFFSET_M, 2.9, -POLE_OFFSET_M), Basis.IDENTITY, 0.10, 0.16, 8.2)
	_append_cylinder(steel, Vector3(arm_tip_x + arm_len * 0.5, ARM_Y, -POLE_OFFSET_M),
		Basis(Vector3.BACK, PI * 0.5), 0.05, 0.10, arm_len)
	_append_box(steel, Vector3(POLE_OFFSET_M, 0.15, -POLE_OFFSET_M), Vector3(0.52, 0.30, 0.52))

	var lens_tools: Array[SurfaceTool] = []
	for i in range(3):
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		lens_tools.append(st)

	for hx in HEAD_XS:
		var c := Vector3(hx, HEAD_Y, -POLE_OFFSET_M + 0.24)
		_append_box(steel, c + Vector3(0.0, 0.62, -0.12), Vector3(0.07, 0.22, 0.07))
		_append_box(yellow, c + Vector3(0.0, 0.0, 0.03), Vector3(0.66, 1.34, 0.02))   # retroreflective border
		_append_box(black, c + Vector3(0.0, 0.0, 0.045), Vector3(0.56, 1.24, 0.02))   # backplate
		_append_box(black, c, Vector3(0.36, 1.06, 0.20))
		for i in range(3):
			# LightState order is green, yellow, red = bottom to top.
			var lc := c + Vector3(0.0, (float(i) - 1.0) * LENS_PITCH_M, 0.115)
			_append_cylinder(lens_tools[i], lc, Basis(Vector3.RIGHT, PI * 0.5), 0.15, 0.15, 0.03)
			_append_box(black, lc + Vector3(0.0, 0.16, 0.09), Vector3(0.34, 0.015, 0.20))
			_append_box(black, lc + Vector3(-0.163, 0.06, 0.07), Vector3(0.015, 0.20, 0.16))
			_append_box(black, lc + Vector3(0.163, 0.06, 0.07), Vector3(0.015, 0.20, 0.16))

	_rig_mesh = ArrayMesh.new()
	_commit_surface(steel, _rig_mesh, _painted_material(Color(0.30, 0.32, 0.33), 0.65, 0.45))
	_commit_surface(black, _rig_mesh, _painted_material(Color(0.022, 0.022, 0.024), 0.1, 0.6))
	_commit_surface(yellow, _rig_mesh, _painted_material(Color(0.95, 0.70, 0.04), 0.0, 0.5))
	for st in lens_tools:
		_lens_meshes.append(st.commit())

	_opticom_mesh = SphereMesh.new()
	_opticom_mesh.radius = 0.11
	_opticom_mesh.height = 0.22
	_opticom_mesh.radial_segments = 12
	_opticom_mesh.rings = 6


func _lens_material(albedo: Color, emission: Color, energy: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	albedo.a = 1.0
	m.albedo_color = albedo
	m.roughness = 0.25
	m.emission_enabled = true
	m.emission = emission
	m.emission_energy_multiplier = energy
	return m


func _painted_material(albedo: Color, metallic: float, roughness: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = albedo
	m.metallic = metallic
	m.roughness = roughness
	return m


func _append_box(st: SurfaceTool, center: Vector3, size: Vector3) -> void:
	var b := BoxMesh.new()
	b.size = size
	st.append_from(b, 0, Transform3D(Basis.IDENTITY, center))


func _append_cylinder(st: SurfaceTool, center: Vector3, basis_: Basis, top_r: float, bottom_r: float, height: float) -> void:
	var c := CylinderMesh.new()
	c.top_radius = top_r
	c.bottom_radius = bottom_r
	c.height = height
	c.radial_segments = 16
	c.rings = 1
	st.append_from(c, 0, Transform3D(basis_, center))


func _commit_surface(st: SurfaceTool, mesh: ArrayMesh, mat: Material) -> void:
	st.set_material(mat)
	st.commit(mesh)


func _build_rigs() -> int:
	var st9_xz := _signal_xz[0]
	var order: Array[IntersectionSignal] = intersections.duplicate()
	order.sort_custom(func(a: IntersectionSignal, b: IntersectionSignal) -> bool:
		return _signal_xz[a.id].distance_squared_to(st9_xz) < _signal_xz[b.id].distance_squared_to(st9_xz))
	var count := mini(order.size(), RIGGED_INTERSECTIONS + 1)   # Station 9 sorts first at distance 0
	for i in range(count):
		_build_intersection_rigs(order[i])
	return count


func _build_intersection_rigs(sig: IntersectionSignal) -> void:
	var root := Node3D.new()
	root.name = "Signal_%02d%s" % [sig.id, "_Station9" if sig.is_station9 else ""]
	root.position = sig.pos
	add_child(root)

	_add_rig(sig, root, 0.0, Axis.NS)          # northbound
	_add_rig(sig, root, PI, Axis.NS)           # southbound
	_add_rig(sig, root, PI * 0.5, Axis.EW)     # westbound; at Station 9 this faces the apparatus bays
	if not sig.is_station9:                    # nothing approaches Station 9's crosswalk from the west
		_add_rig(sig, root, -PI * 0.5, Axis.EW)

	var ol := OmniLight3D.new()
	ol.position = Vector3(0.0, ARM_Y + 1.0, 0.0)
	ol.light_color = Color(0.92, 0.96, 1.0)
	ol.light_energy = 5.0
	ol.omni_range = 20.0
	ol.distance_fade_enabled = true
	ol.distance_fade_begin = 140.0
	ol.distance_fade_length = 40.0
	ol.visible = false
	root.add_child(ol)
	sig.opticom_light = ol


func _add_rig(sig: IntersectionSignal, root: Node3D, yaw: float, axis: int) -> void:
	var pivot := Node3D.new()
	pivot.rotation.y = yaw
	root.add_child(pivot)
	# Station 9 has no cross street: pull the Chavez mast arms in beside the crosswalk, clear of the apron.
	if sig.is_station9 and axis == Axis.NS:
		pivot.position = Basis(Vector3.UP, yaw) * Vector3(0.0, 0.0, POLE_OFFSET_M - 3.0)
	if world_data:
		var under_heads := root.position + pivot.position + Basis(Vector3.UP, yaw) * Vector3(3.0, 0.0, -POLE_OFFSET_M)
		pivot.position.y = world_data.sample_height(under_heads.x, under_heads.z) - root.position.y

	var rig := SignalRig.new()
	rig.axis = axis
	_add_mesh(pivot, _rig_mesh, true)
	for i in range(3):
		var lens := _add_mesh(pivot, _lens_meshes[i], false)
		lens.material_override = _mats_off[i]
		rig.lenses.append(lens)

	rig.opticom_lamp = _add_mesh(pivot, _opticom_mesh, false)
	rig.opticom_lamp.position = Vector3(3.0, ARM_Y + 0.20, -POLE_OFFSET_M)
	rig.opticom_lamp.material_override = _mat_opticom
	rig.opticom_lamp.visible = false

	var glow := SpotLight3D.new()
	glow.position = Vector3(3.0, HEAD_Y - 0.6, -POLE_OFFSET_M + 0.6)
	glow.rotation.x = deg_to_rad(-115.0)       # down, tilted back toward the waiting traffic
	glow.spot_range = 13.0
	glow.spot_angle = 48.0
	glow.light_volumetric_fog_energy = 0.3
	glow.distance_fade_enabled = true
	glow.distance_fade_begin = 80.0
	glow.distance_fade_length = 40.0
	glow.visible = false
	pivot.add_child(glow)
	rig.road_glow = glow
	sig.rigs.append(rig)


func _add_mesh(parent: Node3D, mesh: Mesh, shadows: bool) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.visibility_range_end = RIG_CULL_M
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _update_visuals() -> void:
	var night := 0.0
	if engine9_ref != null and is_instance_valid(engine9_ref) and engine9_ref.weather_ctrl != null:
		night = engine9_ref.weather_ctrl.night_factor
	var glow_on := night > 0.08
	var flash := fmod(_clock, 0.6) < 0.18

	for sig in intersections:
		if sig.rigs.is_empty():
			continue
		var strobe := flash and sig.mode == Mode.PREEMPTED
		if sig.opticom_light.visible != strobe:
			sig.opticom_light.visible = strobe
			for rig in sig.rigs:
				rig.opticom_lamp.visible = strobe
		for rig in sig.rigs:
			var state := sig.state_for(rig.axis)
			if state != rig.shown_state:
				rig.shown_state = state
				for i in range(3):
					rig.lenses[i].material_override = _mats_lit[i] if i == state else _mats_off[i]
				rig.road_glow.light_color = LENS_COLORS[state]
			if rig.road_glow.visible != glow_on:
				rig.road_glow.visible = glow_on
			if glow_on:
				rig.road_glow.light_energy = 2.2 * night


# --- Look-ahead queries ------------------------------------------------------------------------------

func _build_grid(points: PackedVector2Array) -> Dictionary:
	var grid := {}
	for i in range(points.size()):
		var cell := Vector2i((points[i] / GRID_CELL_M).floor())
		var ids: PackedInt32Array = grid.get(cell, PackedInt32Array())
		ids.append(i)
		grid[cell] = ids
	return grid


## Nearest point ahead within the given along/lateral window: x = index (-1 if none), y = metres ahead.
## headings (optional) rejects points serving other streets; two_way accepts either direction of travel.
func _find_ahead(points: PackedVector2Array, grid: Dictionary, headings: PackedVector2Array, two_way: bool,
		pos: Vector3, fwd: Vector2, along_min: float, along_max: float, lat_min: float, lat_max: float) -> Vector2:
	var best := Vector2(-1.0, along_max)
	var p := Vector2(pos.x, pos.z)
	var right := Vector2(-fwd.y, fwd.x)
	var c := Vector2i((p / GRID_CELL_M).floor())
	for cx in range(c.x - 1, c.x + 2):
		for cz in range(c.y - 1, c.y + 2):
			var key := Vector2i(cx, cz)
			if not grid.has(key):
				continue
			var ids: PackedInt32Array = grid[key]
			for i in ids:
				var d := points[i] - p
				var along := d.dot(fwd)
				if along < along_min or along > best.y:
					continue
				var lat := d.dot(right)
				if lat < lat_min or lat > lat_max:
					continue
				if not headings.is_empty() and headings[i] != Vector2.ZERO:
					var align := headings[i].dot(fwd)
					if (absf(align) if two_way else align) < 0.6:
						continue
				best = Vector2(i, along)
	return best


static func _travel_axis(fwd: Vector2) -> int:
	return Axis.NS if absf(fwd.y) >= absf(fwd.x) else Axis.EW


## Signal 4-22 m ahead within a 7.5 m lateral corridor. dist_m is measured to the intersection centre.
func query_signal_ahead(pos: Vector3, fwd_xz: Vector2) -> Dictionary:
	var fwd := fwd_xz.normalized()
	if fwd != Vector2.ZERO:
		var hit := _find_ahead(_signal_xz, _signal_grid, _no_headings, true, pos, fwd,
			SIGNAL_NEAR_M, SIGNAL_FAR_M, -SIGNAL_LATERAL_M, SIGNAL_LATERAL_M)
		if hit.x >= 0.0:
			var sig := intersections[int(hit.x)]
			var state := sig.state_for(_travel_axis(fwd)) as LightState
			return {
				"active": true,
				"state": state,
				"dist_m": hit.y,
				"preempted": sig.mode == Mode.PREEMPTED,
				"should_stop": state != LightState.GREEN and hit.y > STOP_LINE_M,
			}
	return {"active": false, "state": LightState.GREEN, "dist_m": INF, "preempted": false, "should_stop": false}


## STOP sign controlling this direction of travel, 3-13 m ahead on the right curb.
func query_stop_sign_ahead(pos: Vector3, fwd_xz: Vector2) -> Dictionary:
	var fwd := fwd_xz.normalized()
	if fwd != Vector2.ZERO:
		var hit := _find_ahead(_stop_xz, _stop_grid, _stop_heading, false, pos, fwd, 3.0, 13.0, -1.5, 9.0)
		if hit.x >= 0.0:
			return {"found": true, "id": int(hit.x), "dist_m": hit.y}
	return {"found": false, "id": -1, "dist_m": INF}


## TriMet stop on this street, 2-26 m ahead on the right curb.
func query_bus_stop_ahead(pos: Vector3, fwd_xz: Vector2) -> Dictionary:
	var fwd := fwd_xz.normalized()
	if fwd != Vector2.ZERO:
		var hit := _find_ahead(_bus_xz, _bus_grid, _bus_axis, true, pos, fwd, 2.0, 26.0, 0.0, 11.5)
		if hit.x >= 0.0:
			return {"found": true, "id": int(hit.x), "dist_m": hit.y, "stop_pos": bus_stop_positions[int(hit.x)]}
	return {"found": false, "id": -1, "dist_m": INF, "stop_pos": Vector3.ZERO}


## Driver readout for the next signal within 65 m, e.g. "SIGNAL: GREEN (OPTICOM)" or "SIGNAL: RED 18m".
func get_hud_signal_status(pos: Vector3, fwd_xz: Vector2) -> String:
	var fwd := fwd_xz.normalized()
	if fwd == Vector2.ZERO:
		return ""
	var right := Vector2(-fwd.y, fwd.x)
	var p := Vector2(pos.x, pos.z)
	var best: IntersectionSignal = null
	var best_along := HUD_RANGE_M
	for sig in intersections:
		var d := _signal_xz[sig.id] - p
		var along := d.dot(fwd)
		if along >= 0.0 and along <= best_along and absf(d.dot(right)) <= HUD_LATERAL_M:
			best = sig
			best_along = along
	if best == null:
		return ""
	var state := best.state_for(_travel_axis(fwd))
	var preempted := best.mode == Mode.PREEMPTED
	if preempted and state == LightState.GREEN:
		return "SIGNAL: GREEN (OPTICOM)"
	return "SIGNAL: %s %dm%s" % [STATE_NAMES[state], roundi(best_along), " (OPTICOM)" if preempted else ""]
