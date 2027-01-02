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
const RIGGED_INTERSECTIONS := 40      # cover all official FMA 09 intersections (incl. Hawthorne, Chavez, Belmont, Division, Stark, Burnside)
const RIG_CULL_M := 380.0
const SIGNAL_SHADOW_ON_M := 100.0     # cast mast-arm shadows within 100 m...
const SIGNAL_SHADOW_OFF_M := 112.0    # ...and disable shadows beyond 112 m (<= 115 m 60-FPS shadow budget)
const SIGNAL_SHADOW_STRIDE := 12      # physics ticks between amortized shadow LOD updates

const SIGNAL_NEAR_M := 4.0
const SIGNAL_FAR_M := 28.0
const SIGNAL_LATERAL_M := 7.5
const STOP_LINE_M := 7.5              # closer than this the vehicle is already in the intersection: clear it
const HUD_RANGE_M := 65.0
const HUD_LATERAL_M := 12.0           # wider than AI corridor: Engine 9 may straddle or oppose lanes

# Authentic PBOT Opticom IR emergency traffic-signal preemption parameters
const OPTICOM_APPROACH_RANGE_M := 140.0   # forward Code-3 corridor acquisition range (140 m along Portland arterials)
const OPTICOM_MIN_SPEED_MPS := 1.0        # Engine 9 speed threshold for active corridor preemption
const OPTICOM_CORRIDOR_LATERAL_M := 26.0  # corridor width so parallel streets do not false-preempt
const OPTICOM_ARTERIAL_LATERAL_M := 34.0  # extra tolerance for curved priority arterials (Chavez, Division, Burnside)
const OPTICOM_CLEAR_PAST_M := 22.0        # hold solid GREEN until Engine 9 fully clears the intersection
const OPTICOM_YELLOW_S := 2.4             # PBOT short preemption amber to clear cross-street traffic
const OPTICOM_ALL_RED_S := 1.8            # mandatory 1.8 s all-red safety clearance before granting Engine 9 green
const OPTICOM_HOLD_EXTEND_S := 2.2        # grace hold if Engine 9 momentarily slows while entering/clearing
const OPTICOM_ST9_APRON_RANGE_M := 36.0   # Station 9 bay-exit crosswalk preemption pickup radius
const OPTICOM_ARTERIAL_KEYWORDS: Array[String] = ["HAWTHORNE", "CHAVEZ", "39TH", "BELMONT", "DIVISION", "STARK", "BURNSIDE"]

const GRID_CELL_M := 32.0             # must be >= the longest gridded look-ahead (26 m bus stop query)
const STREET_SNAP_M := 16.0           # a bus stop further than this from known streets has no known axis

const LENS_DAY_ENERGY := 4.5
const LENS_NIGHT_ENERGY := 7.5
const LENS_COLORS: Array[Color] = [Color(0.06, 1.0, 0.36), Color(1.0, 0.62, 0.04), Color(1.0, 0.08, 0.05)]  # indexed by LightState
## Mean transmission of the LED diode mask, indexed by LightState. ACES bleaches a saturated colour to white when the
## whole disc emits 4.5x or more, so the mask keeps the average below that point. Raise these and the lenses go white.
const LENS_MASK_LEVELS: Array[float] = [0.09, 0.12, 0.13]
const LENS_MASK_PX := 64
const STATE_NAMES: Array[String] = ["GREEN", "YELLOW", "RED"]

# Rig geometry in approach-local space: the driver travels toward -Z, origin = intersection centre.
const POLE_OFFSET_M := 9.6
const ARM_Y := 6.65
const HEAD_Y := 5.95
const HEAD_XS: Array[float] = [1.6, 4.4]
const LENS_PITCH_M := 0.34
const HOUSING_FACE_Z := 0.10          # housing front, relative to the head centre
const LENS_PROUD_M := 0.012
const LENS_RADIUS_M := 0.15           # 300 mm lens
const VISOR_INNER_R := 0.157
const VISOR_OUTER_R := 0.165


## One mast arm facing one approach.
class SignalRig:
	var axis: int = Axis.NS
	var shown_state: int = -1
	var pole_mesh: MeshInstance3D
	var lenses: Array[MeshInstance3D] = []   # indexed by LightState
	var opticom_lamp: MeshInstance3D
	var road_glow: SpotLight3D


class IntersectionSignal:
	var id: int = -1
	var pos: Vector3 = Vector3.ZERO
	var is_station9: bool = false
	var arterial_tags: PackedStringArray = PackedStringArray()
	var is_priority_arterial: bool = false
	var offset_s: float = 0.0
	var phase: int = Phase.NS_GREEN
	var phase_t: float = 0.0
	var mode: int = Mode.COORDINATED
	var served_axis: int = Axis.NS
	var preempt_hold_t: float = 0.0
	var preempt_clearing: bool = false
	var preempt_all_red: bool = false
	var shadows_on: bool = true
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

## Opticom detection radius around each intersection (forward Code-3 approach extends to OPTICOM_APPROACH_RANGE_M = 140 m).
var opticom_range_m: float = 140.0
## Real emitters cut out when the parking brake is set. Set true so a parked, undriven Engine 9 with its
## strobes left on does not hold nearby signals indefinitely.
var inhibit_opticom_when_parked: bool = false

var intersections: Array[IntersectionSignal] = []
var stop_sign_positions: PackedVector3Array = PackedVector3Array()
var bus_stop_positions: PackedVector3Array = PackedVector3Array()

var _clock: float = 0.0
var _e9_axis: int = Axis.NS
var _shadow_tick: int = 0

var _signal_xz: PackedVector2Array = PackedVector2Array()
var _stop_xz: PackedVector2Array = PackedVector2Array()
var _stop_heading: PackedVector2Array = PackedVector2Array()   # travel direction each STOP sign controls
var _bus_xz: PackedVector2Array = PackedVector2Array()
var _bus_axis: PackedVector2Array = PackedVector2Array()       # street axis each stop serves (ZERO = unknown)
var _no_headings: PackedVector2Array = PackedVector2Array()
var _signal_grid: Dictionary = {}
var _stop_grid: Dictionary = {}
var _bus_grid: Dictionary = {}
var _downed_stop_signs: Dictionary = {}                      # stop sign index -> true

var _mats_lit: Array[StandardMaterial3D] = []
var _mats_off: Array[StandardMaterial3D] = []
var _lens_energy: float = LENS_DAY_ENERGY
var _mat_opticom: StandardMaterial3D
var _rig_mesh: ArrayMesh
var _lens_meshes: Array[ArrayMesh] = []
var _opticom_mesh: SphereMesh

## V15 SOLID MAST-ARM POLE TRUNKS — one StaticBody3D parenting every rigged intersection's 3-4 corner poles,
## on Layer 5 (bit 16) so the firefighter capsule & Engine 9 collide 100% solid with them.
var _pole_body: StaticBody3D = null
var _shared_mast_pole_shape: CylinderShape3D = null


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
	var solid_stop_posts := _build_solid_stop_sign_posts()
	_step_signals(0.0)
	_update_visuals()

	print("  TrafficSignalController: %d official PBOT signals -> %d controllers (incl. Station 9), %d with 3D heads, %d STOP signs (%d solid posts), %d TriMet stops" % [
		raw_signals.size(), intersections.size(), rigged, stop_sign_positions.size(), solid_stop_posts, bus_stop_positions.size()])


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
	_downed_stop_signs.clear()
	_pole_body = null
	_clock = 0.0


func _ensure_pole_body() -> void:
	if _pole_body != null and is_instance_valid(_pole_body):
		return
	_pole_body = StaticBody3D.new()
	_pole_body.name = "SignalMastArmPoles_Layer5"
	_pole_body.collision_layer = 16
	_pole_body.collision_mask = 0
	add_child(_pole_body)
	if _shared_mast_pole_shape == null:
		_shared_mast_pole_shape = CylinderShape3D.new()
		_shared_mast_pole_shape.radius = 0.17
		_shared_mast_pole_shape.height = 8.2


func _add_mast_arm_pole_collider(pole_world: Vector3) -> void:
	_ensure_pole_body()
	var cs := CollisionShape3D.new()
	cs.shape = _shared_mast_pole_shape
	cs.position = pole_world
	_pole_body.add_child(cs)


## V15 SOLID STOP SIGN POSTS: every STOP sign gets a 4cm-radius 2.6m steel post collider on Layer 5.
## Shared CylinderShape3D keeps 900 posts cheap and never blocks a crosswalk or road lane
## since PBOT signs_stop positions are already on the curb.
func _build_solid_stop_sign_posts() -> int:
	if stop_sign_positions.is_empty():
		return 0
	_ensure_pole_body()
	var post_shape := CylinderShape3D.new()
	post_shape.radius = 0.06
	post_shape.height = 2.6
	for p in stop_sign_positions:
		var cs := CollisionShape3D.new()
		cs.shape = post_shape
		cs.position = Vector3(p.x, p.y + 1.3, p.z)
		_pole_body.add_child(cs)
	return stop_sign_positions.size()


func _add_intersection(p: Vector3, station9: bool, chavez_x: float) -> void:
	var xz := Vector2(p.x, p.z)
	for q in _signal_xz:
		if q.distance_to(xz) < DEDUPE_RADIUS_M:
			return
	var sig := IntersectionSignal.new()
	sig.id = intersections.size()
	sig.pos = p
	sig.is_station9 = station9
	sig.arterial_tags = _classify_opticom_arterials(p, chavez_x, station9)
	sig.is_priority_arterial = not sig.arterial_tags.is_empty()
	# Green arrives later the further north (-Z) or east (+X) the intersection is. Chavez drifts a few
	# metres in X along its length, so its own corridor is timed on Z alone.
	var travel_m := ST9_SIGNAL_Z - p.z
	if absf(p.x - chavez_x) > 30.0:
		travel_m += p.x - chavez_x
	sig.offset_s = fposmod(travel_m / GREEN_WAVE_MPS, CYCLE_SECONDS)
	intersections.append(sig)
	_signal_xz.append(xz)


func _classify_opticom_arterials(p: Vector3, chavez_x: float, is_st9: bool = false, use_world_lookup: bool = true) -> PackedStringArray:
	## Identifies which official Portland FMA 09 Opticom corridors serve this coordinate:
	## SE Hawthorne Blvd, SE Cesar E Chavez Blvd (39th Ave), SE Belmont St, SE Division St, SE Stark St, or E Burnside St.
	var tags := PackedStringArray()
	if is_st9 or (absf(p.x - chavez_x) <= 34.0 and p.z >= -1600.0 and p.z <= 1560.0):
		tags.append("SE CESAR E CHAVEZ BLVD")
	if absf(p.z + 157.0) <= 24.0:
		tags.append("SE HAWTHORNE BLVD")
	if absf(p.z + 652.0) <= 24.0:
		tags.append("SE BELMONT ST")
	if p.z >= 578.0 and p.z <= 665.0:
		tags.append("SE DIVISION ST")
	if absf(p.z + 962.0) <= 20.0:
		tags.append("SE STARK ST")
	if p.z >= -1455.0 and p.z <= -1350.0:
		tags.append("E BURNSIDE ST")
	if use_world_lookup and world_data != null and world_data.has_method("get_intersection_street_pair"):
		var pair: Array[String] = world_data.get_intersection_street_pair(p.x, p.z)
		for st_name in pair:
			var up := st_name.to_upper()
			if ("HAWTHORNE" in up) and not tags.has("SE HAWTHORNE BLVD"):
				tags.append("SE HAWTHORNE BLVD")
			elif (("CHAVEZ" in up) or ("39TH" in up)) and not tags.has("SE CESAR E CHAVEZ BLVD"):
				tags.append("SE CESAR E CHAVEZ BLVD")
			elif ("BELMONT" in up) and not tags.has("SE BELMONT ST"):
				tags.append("SE BELMONT ST")
			elif ("DIVISION" in up) and not tags.has("SE DIVISION ST"):
				tags.append("SE DIVISION ST")
			elif ("STARK" in up) and not tags.has("SE STARK ST"):
				tags.append("SE STARK ST")
			elif ("BURNSIDE" in up) and not tags.has("E BURNSIDE ST"):
				tags.append("E BURNSIDE ST")
	return tags


static func _shares_arterial(a: PackedStringArray, b: PackedStringArray) -> bool:
	if a.is_empty() or b.is_empty():
		return false
	for tag in a:
		if b.has(tag):
			return true
	return false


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
	_shadow_tick += 1
	if _shadow_tick % SIGNAL_SHADOW_STRIDE == 0:
		_update_rig_shadow_lod()


func _step_signals(delta: float) -> void:
	var has_e9 := engine9_ref != null and is_instance_valid(engine9_ref) and engine9_ref.is_inside_tree()
	var requesting := _is_opticom_active()
	var e9_xz := Vector2.ZERO
	var e9_dir := Vector2(0.0, -1.0)
	var e9_right := Vector2(1.0, 0.0)
	var e9_speed := 0.0
	var e9_driven := false
	var e9_siren := false
	var e9_parked_brake := false
	var e9_arterials := PackedStringArray()
	var corridor_approaching := false
	var approach_range := maxf(opticom_range_m, OPTICOM_APPROACH_RANGE_M)
	var chavez_x := world_data.chavez_x if world_data != null else -36.03
	if has_e9:
		var ep := engine9_ref.global_position
		e9_xz = Vector2(ep.x, ep.z)
		e9_speed = absf(engine9_ref.speed_mps)
		e9_driven = engine9_ref.is_driven
		e9_parked_brake = bool(engine9_ref.get("parking_brake")) if "parking_brake" in engine9_ref else false
		var siren := engine9_ref.siren_audio
		e9_siren = siren != null and (siren.siren_mode > 0 or siren.growler_pressed or siren.air_horn_active)
		var f3 := -engine9_ref.global_transform.basis.z
		var f2 := Vector2(f3.x, f3.z)
		if f2.length_squared() > 1e-6:
			e9_dir = f2.normalized() * (signf(engine9_ref.speed_mps) if e9_speed > 0.5 else 1.0)
			e9_right = Vector2(-e9_dir.y, e9_dir.x)
		if requesting:
			_update_engine9_axis()
			# O(1) coordinate corridor check on the 60 Hz physics tick (zero polyline scanning!)
			e9_arterials = _classify_opticom_arterials(ep, chavez_x, false, false)
			# Active Opticom corridor preemption while moving OR driven Code-3 with parking brake released (Pierce/GTT interlock)
			corridor_approaching = e9_speed > OPTICOM_MIN_SPEED_MPS or (e9_driven and not e9_parked_brake and (e9_siren or engine9_ref.strobes_on))

	var approach_r2 := (approach_range + 4.0) * (approach_range + 4.0)
	var radial_r2 := opticom_range_m * opticom_range_m
	var apron_r2 := OPTICOM_ST9_APRON_RANGE_M * OPTICOM_ST9_APRON_RANGE_M

	for sig in intersections:
		var want_preempt := false
		if requesting:
			var rel := _signal_xz[sig.id] - e9_xz
			var d2 := rel.length_squared()
			if corridor_approaching:
				# Authentic PBOT Opticom IR beam: preempts intersections up to 140 m ahead along Engine 9's corridor
				# (SE Hawthorne, SE Cesar E Chavez / 39th, SE Belmont, SE Division, SE Stark, E Burnside + FMA 09 signals)
				# and holds solid GREEN until Engine 9 clears 22 m past the intersection center.
				if d2 <= approach_r2:
					var along := rel.dot(e9_dir)
					var lat := absf(rel.dot(e9_right))
					var lat_lim := OPTICOM_ARTERIAL_LATERAL_M if (sig.is_priority_arterial and _shares_arterial(e9_arterials, sig.arterial_tags)) else OPTICOM_CORRIDOR_LATERAL_M
					if along >= -OPTICOM_CLEAR_PAST_M and along <= approach_range and lat <= lat_lim:
						want_preempt = true
					elif sig.is_station9 and d2 <= apron_r2:
						want_preempt = true
					elif sig.mode == Mode.PREEMPTED and along < -OPTICOM_CLEAR_PAST_M:
						sig.preempt_hold_t = 0.0   # Engine 9 cleared the intersection: release promptly
			elif not inhibit_opticom_when_parked:
				# Standalone / uninhibited mode keeps radial proximity preemption for compatibility.
				if d2 <= radial_r2:
					want_preempt = true
			else:
				# Parked/slow while inhibit_opticom_when_parked is true:
				# 1) Allow Station 9 bay-exit crosswalk preemption while rolling out with siren/lights.
				if sig.is_station9 and e9_driven and (e9_siren or e9_speed > 0.4) and d2 <= apron_r2:
					want_preempt = true
				# 2) If Engine 9 slowed right at an already-preempted intersection, hold briefly until cleared.
				elif sig.mode == Mode.PREEMPTED and e9_driven and d2 <= 48.0 * 48.0:
					var along := rel.dot(e9_dir)
					var lat := absf(rel.dot(e9_right))
					if along >= -OPTICOM_CLEAR_PAST_M and along <= 45.0 and lat <= OPTICOM_CORRIDOR_LATERAL_M:
						if d2 <= 20.0 * 20.0:
							want_preempt = true    # inside the intersection box: never drop yellow on top of Engine 9
						elif sig.preempt_hold_t > 0.0:
							sig.preempt_hold_t = maxf(0.0, sig.preempt_hold_t - delta)
							want_preempt = sig.preempt_hold_t > 0.0

		if want_preempt:
			sig.mode = Mode.PREEMPTED
			sig.served_axis = _e9_axis
			if corridor_approaching or not inhibit_opticom_when_parked:
				sig.preempt_hold_t = OPTICOM_HOLD_EXTEND_S
		elif sig.mode == Mode.PREEMPTED:
			if sig.preempt_hold_t > 0.0 and requesting and not corridor_approaching:
				sig.preempt_hold_t = maxf(0.0, sig.preempt_hold_t - delta)
			else:
				sig.preempt_hold_t = 0.0
				sig.preempt_clearing = false
				sig.preempt_all_red = false
				sig.mode = Mode.RECOVERING

		if sig.mode == Mode.COORDINATED:
			sig.preempt_clearing = false
			sig.preempt_all_red = false
			_apply_schedule(sig)
			continue
		_advance_toward(sig, delta)
		if sig.mode == Mode.RECOVERING:
			sig.preempt_clearing = false
			sig.preempt_all_red = false
			var green := _green_phase(sig.served_axis)
			if sig.phase == green and _scheduled(sig).x == green:
				sig.mode = Mode.COORDINATED
				_apply_schedule(sig)


func _is_opticom_active() -> bool:
	if engine9_ref == null or not is_instance_valid(engine9_ref) or not engine9_ref.is_inside_tree():
		return false
	var siren := engine9_ref.siren_audio
	var siren_live := siren != null and (siren.siren_mode > 0 or siren.growler_pressed or siren.air_horn_active)
	if inhibit_opticom_when_parked and not engine9_ref.is_driven and absf(engine9_ref.speed_mps) < 0.5 and not siren_live:
		return false
	return engine9_ref.strobes_on or siren_live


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


## Moves to the served axis' green and holds it. Under PBOT Opticom preemption, conflicting traffic cycles
## cleanly through amber (2.4 s) -> mandatory all-red clearance (1.8 s) -> solid GREEN wave for Engine 9.
func _advance_toward(sig: IntersectionSignal, delta: float) -> void:
	var target := _green_phase(sig.served_axis)
	sig.phase_t += delta
	if sig.phase == target:
		sig.preempt_clearing = false
		sig.preempt_all_red = false
		return
	var is_preempt := sig.mode == Mode.PREEMPTED
	sig.preempt_clearing = is_preempt
	match sig.phase:
		Phase.NS_GREEN, Phase.EW_GREEN:
			sig.phase += 1
			sig.phase_t = 0.0
			sig.preempt_all_red = false
		Phase.NS_YELLOW, Phase.EW_YELLOW:
			sig.preempt_all_red = false
			var yellow_s := OPTICOM_YELLOW_S if is_preempt else PHASE_SECONDS[sig.phase]
			if sig.phase_t >= yellow_s:
				sig.phase += 1
				sig.phase_t = 0.0
				sig.preempt_all_red = is_preempt
		_:
			sig.preempt_all_red = is_preempt
			var clear_s := OPTICOM_ALL_RED_S if is_preempt else PHASE_SECONDS[sig.phase]
			if sig.phase_t >= clear_s:
				sig.phase = target
				sig.phase_t = 0.0
				sig.preempt_clearing = false
				sig.preempt_all_red = false


# --- 3D signal heads ---------------------------------------------------------------------------------

func _build_shared_resources() -> void:
	if _rig_mesh:
		return
	for i in range(LENS_COLORS.size()):
		# Lit: black albedo, so sunlight adds nothing to the LED colour. Dark: tinted polycarbonate with no emission at all.
		var lit := _lens_material(Color.BLACK, LENS_COLORS[i], _lens_energy)
		lit.emission_operator = BaseMaterial3D.EMISSION_OP_MULTIPLY
		lit.emission_texture = _led_mask(LENS_MASK_LEVELS[i])
		var off := _lens_material(LENS_COLORS[i] * 0.16, Color.BLACK, 0.0)
		off.emission_enabled = false
		for m: StandardMaterial3D in [lit, off]:
			m.roughness = 0.22
			m.metallic_specular = 0.2          # a stronger sun glint reads as a white smudge on the flat lens
		_mats_lit.append(lit)
		_mats_off.append(off)
	_mat_opticom = _lens_material(Color.WHITE, Color(0.96, 0.99, 1.0), 14.5)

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
	# Authentic PBOT mast-arm Opticom IR detector & confirmation beacon mount (zero extra draw calls!)
	_append_cylinder(black, Vector3(3.0, ARM_Y + 0.09, -POLE_OFFSET_M), Basis.IDENTITY, 0.09, 0.11, 0.14)
	_append_box(black, Vector3(2.55, ARM_Y + 0.06, -POLE_OFFSET_M + 0.08), Vector3(0.16, 0.10, 0.22))

	var lens_tools: Array[SurfaceTool] = []
	for i in range(3):
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		lens_tools.append(st)

	var lens_disc := _build_lens_disc()
	var visor := _build_visor()
	for hx in HEAD_XS:
		var c := Vector3(hx, HEAD_Y, -POLE_OFFSET_M + 0.24)
		_append_box(steel, c + Vector3(0.0, 0.62, -0.12), Vector3(0.07, 0.22, 0.07))
		_append_box(yellow, c + Vector3(0.0, 0.0, 0.03), Vector3(0.66, 1.34, 0.02))   # retroreflective border
		_append_box(black, c + Vector3(0.0, 0.0, 0.045), Vector3(0.56, 1.24, 0.02))   # backplate
		_append_box(black, c, Vector3(0.36, 1.06, 0.20))
		for i in range(3):
			# LightState order is green, yellow, red = bottom to top. Lens and visor share one axis.
			var face := c + Vector3(0.0, (float(i) - 1.0) * LENS_PITCH_M, HOUSING_FACE_Z)
			lens_tools[i].append_from(lens_disc, 0, Transform3D(Basis.IDENTITY, face))
			black.append_from(visor, 0, Transform3D(Basis.IDENTITY, face))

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


## Hexagonal grid of LED diodes. Stored sRGB-encoded, because emission textures are sampled as sRGB.
func _led_mask(level: float) -> ImageTexture:
	var img := Image.create_empty(LENS_MASK_PX, LENS_MASK_PX, false, Image.FORMAT_RGB8)
	var pitch := float(LENS_MASK_PX) / 10.0
	var row_h := pitch * 0.866
	for y in range(LENS_MASK_PX):
		for x in range(LENS_MASK_PX):
			var p := Vector2(x + 0.5, y + 0.5)
			var d := pitch
			var row := floori(p.y / row_h)
			for ry in range(row - 1, row + 2):
				var shift := 0.5 * float(posmod(ry, 2))
				var col := roundf(p.x / pitch - 0.5 - shift)
				d = minf(d, p.distance_to(Vector2((col + 0.5 + shift) * pitch, (float(ry) + 0.5) * row_h)))
			var v := level * lerpf(0.70, 1.75, 1.0 - smoothstep(pitch * 0.18, pitch * 0.45, d))
			img.set_pixel(x, y, Color(v, v, v).linear_to_srgb())
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


## Flat 300 mm lens facing +Z, LENS_PROUD_M in front of z = 0, with a short skirt sunk into the housing.
func _build_lens_disc() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var centre := Vector3(0.0, 0.0, LENS_PROUD_M)
	var sides := 32
	for i in range(sides):
		var d0 := Vector3.RIGHT.rotated(Vector3.BACK, TAU * float(i) / sides)
		var d1 := Vector3.RIGHT.rotated(Vector3.BACK, TAU * float(i + 1) / sides)
		var p0 := centre + d0 * LENS_RADIUS_M
		var p1 := centre + d1 * LENS_RADIUS_M
		_add_triangle(st, [centre, p0, p1], [Vector3.BACK, Vector3.BACK, Vector3.BACK])
		var sink := Vector3(0.0, 0.0, -LENS_PROUD_M - 0.004)
		_add_quad(st, [p0, p1, p1 + sink, p0 + sink], [d0, d1, d1, d0])
	st.index()
	return st.commit()


## Cutaway tunnel visor around the +Z axis: open at the bottom, deepest at the top, always clear of the lens edge.
func _build_visor() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var steps := 18
	for i in range(steps):
		var d: Array[Vector3] = []
		var back: Array[Vector3] = []
		var front: Array[Vector3] = []
		for k in range(2):
			var u := float(i + k) / steps * 2.0 - 1.0          # -1 and 1 at the lower ends, 0 at the top
			d.append(Vector3.UP.rotated(Vector3.BACK, u * deg_to_rad(135.0)))
			back.append(Vector3(0.0, 0.0, -0.004))
			front.append(Vector3(0.0, 0.0, lerpf(0.17, 0.05, pow(absf(u), 1.5))))
		var a := VISOR_INNER_R
		var b := VISOR_OUTER_R
		_add_quad(st, [d[0] * b + back[0], d[1] * b + back[1], d[1] * b + front[1], d[0] * b + front[0]], [d[0], d[1], d[1], d[0]])
		_add_quad(st, [d[0] * a + back[0], d[1] * a + back[1], d[1] * a + front[1], d[0] * a + front[0]], [-d[0], -d[1], -d[1], -d[0]])
		var n := Vector3.BACK
		_add_quad(st, [d[0] * a + front[0], d[1] * a + front[1], d[1] * b + front[1], d[0] * b + front[0]], [n, n, n, n])
	st.index()
	return st.commit()


func _add_quad(st: SurfaceTool, p: Array[Vector3], n: Array[Vector3]) -> void:
	_add_triangle(st, [p[0], p[1], p[2]], [n[0], n[1], n[2]])
	_add_triangle(st, [p[0], p[2], p[3]], [n[0], n[2], n[3]])


## Winds the triangle clockwise as seen from the side its normals point to. UVs map the lens face to 0..1.
func _add_triangle(st: SurfaceTool, p: Array[Vector3], n: Array[Vector3]) -> void:
	var flip := (p[1] - p[0]).cross(p[2] - p[0]).dot(n[0] + n[1] + n[2]) > 0.0
	for i: int in ([0, 2, 1] if flip else [0, 1, 2]):
		st.set_normal(n[i])
		st.set_uv(Vector2(p[i].x, -p[i].y) / (LENS_RADIUS_M * 2.0) + Vector2(0.5, 0.5))
		st.add_vertex(p[i])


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

	# V15 SOLID MAST-ARM POLE TRUNK: pole visual centre matches _build_shared_resources cylinder at (POLE_OFFSET_M, 2.9, -POLE_OFFSET_M).
	# Build a Layer-5 cylinder collider at the same world position so the player & Engine 9 hit solid corner poles, never the road lane.
	var pole_world: Vector3 = root.position + pivot.position + Basis(Vector3.UP, yaw) * Vector3(POLE_OFFSET_M, 2.9, -POLE_OFFSET_M)
	_add_mast_arm_pole_collider(pole_world)

	var rig := SignalRig.new()
	rig.axis = axis
	rig.pole_mesh = _add_mesh(pivot, _rig_mesh, true)
	for i in range(3):
		var lens := _add_mesh(pivot, _lens_meshes[i], false)
		lens.material_override = _mats_off[i]
		rig.lenses.append(lens)

	rig.opticom_lamp = _add_mesh(pivot, _opticom_mesh, false)
	rig.opticom_lamp.position = Vector3(3.0, ARM_Y + 0.21, -POLE_OFFSET_M)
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
	# Authentic PBOT white Opticom confirmation strobe cadences:
	# - Rapid double-flash white acquisition strobe while cycling cross-street amber -> 1.8 s all-red clearance
	# - Solid white confirmation beacon on Engine 9's granted GREEN approach + pulsing white strobe on cross-street arms
	var cyc_clear := fposmod(_clock, 0.42)
	var flash_clear := (cyc_clear < 0.09) or (cyc_clear >= 0.14 and cyc_clear < 0.23)
	var cyc_hold := fposmod(_clock, 0.56)
	var flash_hold := (cyc_hold < 0.16) or (cyc_hold >= 0.22 and cyc_hold < 0.34)
	# The lit materials are shared by every head, so one write per colour follows dusk everywhere.
	var energy := lerpf(LENS_DAY_ENERGY, LENS_NIGHT_ENERGY, clampf(night, 0.0, 1.0))
	if absf(energy - _lens_energy) > 0.01:
		_lens_energy = energy
		for m in _mats_lit:
			m.emission_energy_multiplier = energy

	for sig in intersections:
		if sig.rigs.is_empty():
			continue
		var preempt_on := sig.mode == Mode.PREEMPTED
		var clearing := preempt_on and sig.preempt_clearing
		var light_on := (clearing and flash_clear) or (preempt_on and not clearing)
		if sig.opticom_light.visible != light_on:
			sig.opticom_light.visible = light_on
		if light_on:
			sig.opticom_light.light_energy = 8.0 if clearing else (7.0 if flash_hold else 5.2)
		for rig in sig.rigs:
			# PBOT confirmation: rapid strobe on all arms while clearing; steady white on served green approach, strobe on cross-street
			var lamp_on := false
			if preempt_on:
				lamp_on = flash_clear if clearing else (true if rig.axis == sig.served_axis else flash_hold)
			if rig.opticom_lamp.visible != lamp_on:
				rig.opticom_lamp.visible = lamp_on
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


func _update_rig_shadow_lod() -> void:
	## Keeps mast-arm shadow casting strictly within <= 115 m (100 m on / 112 m off hysteresis) for 60-FPS performance.
	var focus2 := Vector2.INF
	if is_inside_tree() and get_viewport() != null:
		var cam := get_viewport().get_camera_3d()
		if cam != null:
			var cp := cam.global_position
			focus2 = Vector2(cp.x, cp.z)
	if not focus2.is_finite() and engine9_ref != null and is_instance_valid(engine9_ref):
		var ep := engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position
		focus2 = Vector2(ep.x, ep.z)
	if not focus2.is_finite():
		return
	for sig in intersections:
		if sig.rigs.is_empty():
			continue
		var edge := SIGNAL_SHADOW_OFF_M if sig.shadows_on else SIGNAL_SHADOW_ON_M
		var want_sh := _signal_xz[sig.id].distance_squared_to(focus2) <= edge * edge
		if want_sh != sig.shadows_on:
			sig.shadows_on = want_sh
			var mode := GeometryInstance3D.SHADOW_CASTING_SETTING_ON if want_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			for rig in sig.rigs:
				if is_instance_valid(rig.pole_mesh):
					rig.pole_mesh.cast_shadow = mode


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
		pos: Vector3, fwd: Vector2, along_min: float, along_max: float, lat_min: float, lat_max: float,
		skip_ids: Dictionary = {}) -> Vector2:
	var best := Vector2(-1.0, along_max)
	var p := Vector2(pos.x, pos.z)
	var right := Vector2(-fwd.y, fwd.x)
	var c := Vector2i((p / GRID_CELL_M).floor())
	var has_skip := not skip_ids.is_empty()
	for cx in range(c.x - 1, c.x + 2):
		for cz in range(c.y - 1, c.y + 2):
			var key := Vector2i(cx, cz)
			if not grid.has(key):
				continue
			var ids: PackedInt32Array = grid[key]
			for i in ids:
				if has_skip and skip_ids.has(i):
					continue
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


## Signal 4-28 m ahead within a 7.5 m lateral corridor. dist_m is measured to the intersection centre.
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
				"id": sig.id,
				"state": state,
				"dist_m": hit.y,
				"preempted": sig.mode == Mode.PREEMPTED,
				"clearing": sig.preempt_clearing,
				"all_red": sig.preempt_all_red,
				"served_axis": sig.served_axis,
				"should_stop": state != LightState.GREEN and hit.y > STOP_LINE_M,
			}
	return {"active": false, "id": -1, "state": LightState.GREEN, "dist_m": INF, "preempted": false, "clearing": false, "all_red": false, "served_axis": Axis.NS, "should_stop": false}


## Returns true if any intersection within `radius_m` of `pos` is currently under active Opticom preemption.
func is_corridor_preempted_at(pos: Vector3, radius_m: float = 22.0) -> bool:
	var p := Vector2(pos.x, pos.z)
	var r2 := radius_m * radius_m
	for sig in intersections:
		if sig.mode == Mode.PREEMPTED and _signal_xz[sig.id].distance_squared_to(p) <= r2:
			return true
	return false


## Diagnostic helper returning the IDs of all intersections currently held under Opticom preemption.
func get_preempted_intersection_ids() -> PackedInt32Array:
	var out := PackedInt32Array()
	for sig in intersections:
		if sig.mode == Mode.PREEMPTED:
			out.append(sig.id)
	return out


## Diagnostic summary of active Opticom preemption, corridor coverage, and all-red clearance timing.
func get_opticom_diagnostics() -> Dictionary:
	var active_ids := PackedInt32Array()
	var clearing_ids := PackedInt32Array()
	var all_red_ids := PackedInt32Array()
	var arterial_count := 0
	var rigged_count := 0
	for sig in intersections:
		if sig.is_priority_arterial:
			arterial_count += 1
		if not sig.rigs.is_empty():
			rigged_count += 1
		if sig.mode == Mode.PREEMPTED:
			active_ids.append(sig.id)
			if sig.preempt_clearing:
				clearing_ids.append(sig.id)
			if sig.preempt_all_red:
				all_red_ids.append(sig.id)
	return {
		"approach_range_m": maxf(opticom_range_m, OPTICOM_APPROACH_RANGE_M),
		"all_red_s": OPTICOM_ALL_RED_S,
		"yellow_s": OPTICOM_YELLOW_S,
		"total_intersections": intersections.size(),
		"rigged_intersections": rigged_count,
		"priority_arterial_signals": arterial_count,
		"active_ids": active_ids,
		"clearing_ids": clearing_ids,
		"all_red_ids": all_red_ids,
	}


## Mark a knocked-down STOP sign so AI traffic no longer halts at the missing sign.
## Accepts either an exact signs_stop int index or a world Vector3/Vector2 position matching the nearest sign within radius.
func mark_stop_sign_down(index_or_pos: Variant, radius: float = 3.5) -> void:
	if index_or_pos is int:
		var idx := int(index_or_pos)
		if idx >= 0 and idx < _stop_xz.size():
			_downed_stop_signs[idx] = true
		return
	var p2 := Vector2.ZERO
	if index_or_pos is Vector3:
		var p3 := index_or_pos as Vector3
		p2 = Vector2(p3.x, p3.z)
	elif index_or_pos is Vector2:
		p2 = index_or_pos as Vector2
	else:
		return
	var best_idx := -1
	var best_d2 := radius * radius
	for i in range(_stop_xz.size()):
		var d2 := _stop_xz[i].distance_squared_to(p2)
		if d2 <= best_d2:
			best_d2 = d2
			best_idx = i
	if best_idx >= 0:
		_downed_stop_signs[best_idx] = true


## Restore all knocked-down STOP signs (e.g. on incident reset).
func restore_all_stop_signs() -> void:
	_downed_stop_signs.clear()


## STOP sign controlling this direction of travel, 3-13 m ahead on the right curb.
func query_stop_sign_ahead(pos: Vector3, fwd_xz: Vector2) -> Dictionary:
	var fwd := fwd_xz.normalized()
	if fwd != Vector2.ZERO:
		var hit := _find_ahead(_stop_xz, _stop_grid, _stop_heading, false, pos, fwd, 3.0, 13.0, -1.5, 9.0, _downed_stop_signs)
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


## Driver readout for the next signal within 65 m (or up to 140 m when locked by Opticom preemption),
## e.g. "SIGNAL: GREEN (OPTICOM)", "SIGNAL: ALL-RED 42m (OPTICOM CLEAR)" or "SIGNAL: RED 18m".
func get_hud_signal_status(pos: Vector3, fwd_xz: Vector2) -> String:
	var fwd := fwd_xz.normalized()
	if fwd == Vector2.ZERO:
		return ""
	var right := Vector2(-fwd.y, fwd.x)
	var p := Vector2(pos.x, pos.z)
	var preempt_reach := maxf(HUD_RANGE_M, maxf(opticom_range_m, OPTICOM_APPROACH_RANGE_M))
	var best: IntersectionSignal = null
	var best_along := preempt_reach
	for sig in intersections:
		var d := _signal_xz[sig.id] - p
		var along := d.dot(fwd)
		var max_along := preempt_reach if sig.mode == Mode.PREEMPTED else HUD_RANGE_M
		if along >= 0.0 and along <= minf(max_along, best_along) and absf(d.dot(right)) <= HUD_LATERAL_M:
			best = sig
			best_along = along
	if best == null:
		return ""
	var state := best.state_for(_travel_axis(fwd))
	var preempted := best.mode == Mode.PREEMPTED
	if preempted and state == LightState.GREEN:
		return "SIGNAL: GREEN (OPTICOM)"
	if preempted and best.preempt_all_red:
		return "SIGNAL: ALL-RED %dm (OPTICOM CLEAR)" % roundi(best_along)
	return "SIGNAL: %s %dm%s" % [STATE_NAMES[state], roundi(best_along), " (OPTICOM)" if preempted else ""]
