class_name TrafficManager
extends Node3D
## V8 PORTLAND MULTI-CORRIDOR AI TRAFFIC
##   - Closed right-hand lane loops baked along the real OSM centerlines of the FMA 09 arterials. Chavez is NOT
##     straight (x drifts from -55 at Laurelhurst Park to -26 at z=+460), so lanes follow the centerline, not chavez_x.
##   - Wheels are snapped to the rendered V7 road mesh; WorldData.sample_height() + 0.06 is the fallback.
##   - Bumper-to-bumper following, intersection yielding, cyclist passing clearance & Engine 9 Code 3 pull-over.
##   - Emissive head/tail/brake lights per vehicle (shared materials, so they batch).
##   - Every vehicle is an AnimatableBody3D on Layer 3 (collision_layer = 4).
##   - V10 fleet + crash hooks: VehicleCrashPhysics takes over a vehicle with mark_crashed() & returns it with recover_vehicle().

const VEHICLE_LAYER := 4
const CULL_DIST := 215.0
const LIGHT_CULL_DIST := 200.0
const VEHICLE_SHADOW_DIST := 55.0
const MIN_SPAWN_GAP := 28.0
const PERCEPTION_STRIDE := 3        # each vehicle re-evaluates its surroundings every 3rd physics tick
const STANDSTILL_GAP := 2.4
const COMFORT_BRAKE := 5.0
const YIELD_RADIUS := 34.0          # traffic eases off this close to a parked rig with its strobes on

# Code 3: what traffic does for Engine 9 running with strobes or siren
const YIELD_AHEAD_M := 75.0         # both directions pull right and stop within this distance ahead of the rig
const YIELD_RELEASE_M := 28.0       # they stay put until the rig is this far past them...
const YIELD_MERGE_DELAY := 2.5      # ...plus this many seconds
const YIELD_LATERAL_M := 12.0       # further to the side is another street
const YIELD_PULL_RIGHT := 2.2       # m, limited by the room each vehicle has to its curb
const YIELD_DECEL := 3.4            # m/s^2
const CROSS_HOLD_M := 55.0          # cross traffic waits at its stop line while the rig is this close to the crossing
const CODE3_IDLE_S := 6.0           # a rig standing still for longer no longer holds traffic up
const SHADOW_STRIDE := 4            # physics ticks between shadow-range updates
const JUNCTION_CELL := 32.0
const SENSE_DIST := 48.0            # drivers react to other vehicles this close
const NEIGHBOUR_TICKS := 12         # lifetime of a cached neighbour list, physics ticks
const NEIGHBOUR_DIST := 56.0        # SENSE_DIST plus the most two vehicles can close in that time
const FAR_SIM_DIST := 260.0         # beyond the cull distance from both camera & rig: whole vehicle ticks at 1/PERCEPTION_STRIDE
const LANE_PT_SPACING := 4.5        # longest gap between two baked lane points, m

# V11 City-Wide Camera-Bubble Traffic Streaming (zero extra draw calls, zero CPU spikes)
const STREAM_INTERVAL := 1.25           # seconds between amortized streaming passes
const STREAM_MAX_PER_PASS := 2          # max vehicles relocated per pass
const STREAM_SLOT_CHECKS := 36          # max placement tests per pass; an unlucky pass just tries again next time
const STREAM_RECYCLE_DIST := 340.0      # cars beyond this distance from camera may relocate
const STREAM_SPECIAL_DIST := 750.0      # buses & cyclists stay on route unless > 750 m away
const STREAM_LANE_MIN_DIST := 90.0      # never pop a vehicle inside 90 m of camera
const STREAM_LANE_MAX_DIST := 250.0     # candidate corridor search radius
const STREAM_SPAWN_MIN_DIST := 120.0    # preferred arc-length placement band (min)
const STREAM_SPAWN_MAX_DIST := 235.0    # preferred arc-length placement band (max)
const STREAM_CORRIDOR_LOW_COUNT := 4    # prefer nearby lanes with < 4 nearby vehicles
const STREAM_BUBBLE_TARGET := 16        # desired lively traffic density within 250 m of camera

const LANE_OFFSET := {"primary": 3.4, "secondary": 2.9, "tertiary": 2.5, "residential": 2.0}
## Curb-to-curb half widths used by build_v6_pbot_roads_and_streetscape.py
const ROAD_HALF_WIDTH := {"primary": 7.35, "secondary": 6.15, "tertiary": 5.35, "residential": 4.55}
const ROAD_RANK := {"primary": 3, "secondary": 2, "tertiary": 1, "residential": 0}

## Continuous [x, z] street centerlines from OSM. world_data.traffic_lanes only holds disconnected fragments of these
## streets (nothing for Chavez between z=-217 and z=+808), so through-corridors live here and the remaining
## traffic_lanes are used for the other collectors.
const CORRIDORS := {
	"chavez": {"hw": "primary", "pts": [[-54.9, -1120.0], [-55.1, -969.1], [-44.3, -416.2], [-46.1, -357.1], [-46.5, -319.5], [-46.0, -288.7], [-46.2, -279.5], [-45.7, -261.0], [-42.8, -227.0], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0]]},
	"hawthorne": {"hw": "secondary", "pts": [[-1545.0, -160.4], [-1410.4, -160.1], [-1407.5, -157.5], [-1396.2, -157.7], [-1392.5, -160.2], [-1307.9, -159.6], [-1243.0, -160.1], [-1164.1, -159.2], [-811.1, -158.1], [-499.7, -157.6], [774.1, -153.8], [815.0, -153.0]]},
	"belmont": {"hw": "secondary", "pts": [[-1355.0, -645.8], [-1317.1, -645.8], [-1239.6, -644.6], [-1074.2, -643.4], [-980.3, -643.5], [-942.2, -646.3], [-887.5, -646.7], [-91.9, -644.2], [-81.9, -644.8], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [218.7, -659.2], [764.4, -656.9], [1186.9, -656.1]]},
	"stark_west": {"hw": "tertiary", "pts": [[-1800.0, -966.7], [-664.8, -962.5], [-268.2, -961.8], [-161.7, -962.2], [98.0, -960.8]]},
	"stark_east": {"hw": "tertiary", "pts": [[228.0, -960.6], [1550.0, -957.8]]},
	"division": {"hw": "secondary", "pts": [[-1640.0, 647.0], [-1294.7, 648.6], [-49.0, 651.0], [193.3, 650.9], [207.6, 650.5], [219.3, 649.2], [227.0, 647.2], [233.0, 644.9], [242.0, 639.4], [247.2, 634.9], [271.3, 608.2], [278.5, 603.7], [285.1, 600.9], [294.5, 598.3], [302.9, 597.0], [864.9, 592.4], [1051.4, 591.7], [1351.6, 588.7], [1619.6, 586.8], [1860.0, 585.8]]},
	"se_50th": {"hw": "secondary", "pts": [[842.5, -118.0], [864.0, 297.2], [868.7, 510.1], [868.9, 559.7], [871.3, 576.4], [873.9, 584.5], [883.2, 606.0], [886.1, 618.7], [886.5, 625.5], [885.7, 653.1], [885.8, 778.5], [884.9, 988.6], [880.7, 1012.7], [860.0, 1092.5], [858.5, 1099.6], [857.7, 1111.5], [857.8, 1375.0]]},
	"se_30th": {"hw": "tertiary", "pts": [[-971.0, -952.0], [-971.0, -874.3], [-972.2, -855.4], [-972.8, -825.6], [-973.7, -653.2], [-972.7, -635.7], [-972.0, -487.4], [-971.5, -170.0]]},
	"glisan_east": {"hw": "secondary", "pts": [[105.0, -1754.4], [533.3, -1752.5], [553.9, -1753.6], [565.8, -1755.2], [580.5, -1760.2], [592.6, -1762.7], [605.0, -1764.2], [1679.9, -1760.1], [1855.0, -1759.9]]},
	"glisan_west": {"hw": "tertiary", "pts": [[-905.0, -1758.2], [-451.8, -1756.1], [-372.5, -1756.3], [-225.0, -1755.7]]},
}

## [corridor, cars, buses, cyclists, bus headsign]
const CORRIDOR_FLEET := [
	["hawthorne", 9, 3, 2, "14 HAWTHORNE"],
	["belmont", 8, 3, 2, "15 BELMONT"],
	["division", 8, 0, 0, ""],
	["stark_west", 5, 0, 1, ""],
	["stark_east", 3, 0, 0, ""],
	["se_50th", 4, 0, 0, ""],
	["se_30th", 2, 0, 1, ""],
	["glisan_east", 4, 0, 0, ""],
	["glisan_west", 1, 0, 0, ""],
]
const EXTRA_LANE_CARS := 8

## [path, target width incl. mirrors, target height, body half width, cruise m/s]. Length is native. The bus, van &
## Subaru GLBs are up to 40% too wide/tall for a Portland lane, so width/height are normalized like Engine 9's.
const CAR_MODELS := [
	# Pure V10 AAA Portland fleet (retired legacy blobby shells; nose = -Z, exact real-world dimensions)
	["res://assets_v4/v10_veh_subaru_outback.glb", 1.88, 1.72, 0.92, 11.4, 0.86, 0.73],
	["res://assets_v4/v10_veh_toyota_prius.glb", 1.80, 1.45, 0.88, 11.5, 0.97, 0.65],
	["res://assets_v4/v10_veh_rivian_suv.glb", 2.02, 1.86, 0.98, 11.8, 1.13, 1.03],
	["res://assets_v4/v10_veh_ppb_interceptor.glb", 1.98, 1.82, 0.96, 12.0, 1.02, 0.88],
	["res://assets_v4/v10_veh_pfr_battalion.glb", 2.02, 1.92, 0.98, 11.6, 1.06, 0.94],
	["res://assets_v4/v10_veh_delivery_van.glb", 2.15, 2.65, 1.04, 10.4, 0.84, 0.88],
]
const BUS_MODEL := ["res://assets_v4/v10_veh_trimet_bus.glb", 2.52, 3.05, 1.24, 9.2, 0.88, 0.78]
const BUS_MODEL_FALLBACK := ["res://assets_v4/portland_trimet_bus.glb", 3.08, 3.20, 1.30, 9.2]
## Liveried one-off units: at most this many on the road at once (there is only one Battalion 4).
const FLEET_CAP := {"res://assets_v4/v10_veh_pfr_battalion.glb": 1, "res://assets_v4/v10_veh_ppb_interceptor.glb": 3}
## Kerb mass in kg. Anything not listed is a 1,600 kg passenger car.
const VEHICLE_MASS := {
	"res://assets_v4/v10_veh_trimet_bus.glb": 15000.0, "res://assets_v4/portland_trimet_bus.glb": 15000.0,
	"res://assets_v4/v10_veh_delivery_van.glb": 3400.0, "res://assets_v4/car_delivery_van.glb": 3100.0,
	"res://assets_v4/v10_veh_rivian_suv.glb": 3100.0, "res://assets_v4/v10_veh_pfr_battalion.glb": 2700.0,
	"res://assets_v4/v10_veh_ppb_interceptor.glb": 2150.0, "res://assets_v4/car_white_suv.glb": 1950.0,
	"res://assets_v4/car_tesla_y.glb": 1950.0, "res://assets_v4/cyclist_portland.glb": 95.0,
}
const CYCLIST_MODEL := ["res://assets_v4/cyclist_portland.glb", 0.65, 1.78, 0.33, 4.7]


## Raycasts the rendered road/sidewalk meshes so wheels & boots sit exactly on the visible surface.
class SurfaceProbe:
	var _tris: Array[TriangleMesh] = []
	var _boxes: Array[AABB] = []
	var _xforms: Array[Transform3D] = []

	func add_glb(path: String) -> void:
		if not ResourceLoader.exists(path):
			return
		var sc := load(path) as PackedScene
		if sc == null:
			return
		var root := sc.instantiate()
		_collect(root, Transform3D.IDENTITY)
		root.free()

	func _collect(n: Node, parent_xf: Transform3D) -> void:
		var xf := parent_xf
		if n is Node3D:
			xf = parent_xf * (n as Node3D).transform
		if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
			var mesh := (n as MeshInstance3D).mesh
			var tm := mesh.generate_triangle_mesh()
			if tm != null:
				_tris.append(tm)
				_boxes.append(xf * mesh.get_aabb())
				_xforms.append(xf.affine_inverse())
		for c in n.get_children():
			_collect(c, xf)

	## Topmost surface within 0.9 m of y_ref, or `fallback` when nothing is rendered there.
	func height(x: float, z: float, y_ref: float, fallback: float) -> float:
		var best := -INF
		var from := Vector3(x, y_ref + 0.9, z)
		for i in range(_tris.size()):
			var b := _boxes[i]
			if x < b.position.x or x > b.end.x or z < b.position.z or z > b.end.z:
				continue
			var inv := _xforms[i]
			var hit := _tris[i].intersect_ray(inv * from, inv.basis * Vector3.DOWN)
			if hit.is_empty():
				continue
			var p: Vector3 = inv.affine_inverse() * (hit["position"] as Vector3)
			if p.y > y_ref - 0.9 and p.y > best:
				best = p.y
		return best if best > -INF else fallback


## Arc-length parameterized 3D path. `closed` paths are right-hand loops (out one side, U-turn, back the other).
class LanePath:
	var pts: PackedVector3Array = PackedVector3Array()
	var dirs: PackedVector2Array = PackedVector2Array()
	var cum: PackedFloat32Array = PackedFloat32Array()
	var vmax: PackedFloat32Array = PackedFloat32Array()
	var length: float = 0.0
	var closed: bool = false
	var _base_len: float = 0.0

	## Resample a [[x, z], ...] centerline at ~step metres and round its corners.
	static func smooth_centerline(raw: Array, step: float) -> PackedVector2Array:
		var out := PackedVector2Array()
		for i in range(raw.size() - 1):
			var a := Vector2(float(raw[i][0]), float(raw[i][1]))
			var b := Vector2(float(raw[i + 1][0]), float(raw[i + 1][1]))
			var n := maxi(1, int(ceil(a.distance_to(b) / step)))
			for k in range(n):
				out.append(a.lerp(b, float(k) / float(n)))
		out.append(Vector2(float(raw[-1][0]), float(raw[-1][1])))
		for _pass in range(4):
			var src := out.duplicate()
			for i in range(1, src.size() - 1):
				out[i] = src[i - 1] * 0.25 + src[i] * 0.5 + src[i + 1] * 0.25
		return out

	static func _offset_side(center: PackedVector2Array, off: float) -> PackedVector2Array:
		var out := PackedVector2Array()
		var n := center.size()
		for i in range(n):
			var d := (center[mini(i + 1, n - 1)] - center[maxi(i - 1, 0)]).normalized()
			out.append(center[i] + Vector2(-d.y, d.x) * off)
		return out

	static func make_loop(center: PackedVector2Array, off: float) -> LanePath:
		var lp := LanePath.new()
		lp.closed = true
		var right := _offset_side(center, off)
		var left := _offset_side(center, -off)
		left.reverse()
		var flat := right.duplicate()
		var n := center.size()
		_append_arc(flat, center[n - 1], (center[n - 1] - center[n - 2]).normalized(), off)
		flat.append_array(left)
		_append_arc(flat, center[0], (center[0] - center[1]).normalized(), off)
		lp._finish(flat)
		return lp

	static func make_open(center: PackedVector2Array, off: float) -> LanePath:
		var lp := LanePath.new()
		lp._finish(_offset_side(center, off))
		return lp

	static func _append_arc(flat: PackedVector2Array, c: Vector2, d: Vector2, r: float) -> void:
		var rt := Vector2(-d.y, d.x)
		var n := maxi(5, int(ceil(PI * r / 1.2)))
		for k in range(1, n):
			var a := PI * float(k) / float(n)
			flat.append(c + rt * (r * cos(a)) + d * (r * sin(a)))

	func _finish(flat: PackedVector2Array) -> void:
		var n := flat.size()
		pts.resize(n)
		dirs.resize(n)
		cum.resize(n)
		vmax.resize(n)
		var acc := 0.0
		for i in range(n):
			pts[i] = Vector3(flat[i].x, 0.0, flat[i].y)
			if i > 0:
				acc += flat[i].distance_to(flat[i - 1])
			cum[i] = acc
			var nx := flat[(i + 1) % n] if closed else flat[mini(i + 1, n - 1)]
			var pv := flat[(i - 1 + n) % n] if closed else flat[maxi(i - 1, 0)]
			dirs[i] = (nx - pv).normalized()
		_base_len = acc
		length = acc + (flat[0].distance_to(flat[n - 1]) if closed else 0.0)
		# Cornering speed from curvature, then a backward pass so vehicles brake smoothly INTO each turn.
		for i in range(n):
			var pr := (i - 1 + n) % n if closed else maxi(i - 1, 0)
			var nt := (i + 1) % n if closed else mini(i + 1, n - 1)
			var ds := maxf(flat[pr].distance_to(flat[i]) + flat[i].distance_to(flat[nt]), 0.1)
			var kappa := absf(dirs[pr].angle_to(dirs[nt])) / ds
			vmax[i] = clampf(sqrt(2.6 / maxf(kappa, 0.0001)), 3.0, 40.0)
		for _pass in range(2 if closed else 1):
			for i in range(n - 1, -1, -1):
				if i == n - 1 and not closed:
					continue
				var nt := (i + 1) % n
				var ds := flat[i].distance_to(flat[nt])
				vmax[i] = minf(vmax[i], sqrt(vmax[nt] * vmax[nt] + 2.0 * 2.2 * ds))

	## Drape on the rendered surface. rise is added to the hit, dem_rise to the DEM fallback.
	func drape(wd: WorldData, probe: SurfaceProbe, rise: float, dem_rise: float) -> void:
		var n := pts.size()
		var ys := PackedFloat32Array()
		ys.resize(n)
		for i in range(n):
			var dem := wd.sample_height(pts[i].x, pts[i].z)
			ys[i] = (probe.height(pts[i].x, pts[i].z, dem, dem + dem_rise - rise) if probe else dem + dem_rise - rise) + rise
		for i in range(n):
			var a := ys[(i - 1 + n) % n] if closed else ys[maxi(i - 1, 0)]
			var b := ys[(i + 1) % n] if closed else ys[mini(i + 1, n - 1)]
			pts[i].y = a * 0.25 + ys[i] * 0.5 + b * 0.25

	func wrap_s(s: float) -> float:
		return fposmod(s, length) if closed else clampf(s, 0.0, length)

	## Index of the segment containing arc length s.
	func seg_at(s: float) -> int:
		return clampi(cum.bsearch(s, false) - 1, 0, pts.size() - 1 if closed else pts.size() - 2)

	func _seg_t(i: int, s: float) -> float:
		var e := cum[i + 1] if i + 1 < pts.size() else length
		return clampf((s - cum[i]) / maxf(e - cum[i], 0.001), 0.0, 1.0)

	func pos_at(s: float) -> Vector3:
		var w := wrap_s(s)
		var i := seg_at(w)
		return pts[i].lerp(pts[(i + 1) % pts.size()], _seg_t(i, w))

	func dir_at(s: float) -> Vector2:
		var w := wrap_s(s)
		var i := seg_at(w)
		return dirs[i].lerp(dirs[(i + 1) % pts.size()], _seg_t(i, w)).normalized()

	func vmax_at(s: float) -> float:
		return vmax[seg_at(wrap_s(s))]


class AIVehicle:
	var body: AnimatableBody3D
	var path: LanePath
	var s: float = 0.0
	var base_speed: float = 11.0
	var cur_speed: float = 0.0
	var target_spd: float = 0.0
	var accel: float = 2.6
	var half_len: float = 2.4
	var half_wid: float = 0.95
	var rank: int = 1
	var is_bus: bool = false
	var is_cyclist: bool = false
	var max_right: float = 0.0       # room between the vehicle's right side and the curb
	var lat: float = 0.0             # current sideways shift (+ = right, toward the curb)
	var lat_target: float = 0.0
	var lat_vel: float = 0.0
	var yield_t: float = 0.0         # >0: pulled over for Engine 9; refreshed while it approaches, then the merge delay
	var yield_age: float = 0.0
	var yield_side: float = 0.0      # sideways distance from Engine 9's line, m
	var yield_near: bool = false     # Engine 9 is right behind in the same direction
	var merging: bool = false        # easing back into the lane after a yield
	var soft_brake: bool = false
	var near_ids: PackedInt32Array = PackedInt32Array()
	var near_expiry: int = -1        # tick after which near_ids is rebuilt
	var far: bool = false            # out of sight: simulated in coarser steps
	var blocked: bool = false
	var braking: bool = false
	var brake_hold: float = 0.0
	var jam_time: float = 0.0        # time stopped by crossing/opposing traffic only
	var ghost_time: float = 0.0      # >0: ignore stationary cross traffic to dissolve a gridlock
	var tail_mesh: MeshInstance3D
	var head_mesh: MeshInstance3D
	var turn_l_mesh: MeshInstance3D
	var turn_r_mesh: MeshInstance3D
	var tail_state: int = -1
	var head_state: int = -1
	var signal_mode: int = 0          # 0=off, 1=left, 2=right, 3=4-way hazard
	var bus_stop_id: int = -1
	var bus_dwell: float = 0.0
	var bus_cooldown: float = 0.0
	var stop_sign_id: int = -1
	var stop_sign_dwell: float = 0.0
	var mass: float = 1600.0          # kg
	var height: float = 1.6
	var model_path: String = ""
	var crashed: bool = false         # true = VehicleCrashPhysics owns the body, lights & cur_speed
	var shadow_meshes: Array[GeometryInstance3D] = []
	var shadows_on: bool = true
	var turn_state: int = -1         # bit 0 = left lamp lit, bit 1 = right

	func clear_maneuver() -> void:
		lat = 0.0
		lat_target = 0.0
		lat_vel = 0.0
		yield_t = 0.0
		yield_age = 0.0
		yield_near = false
		merging = false
		soft_brake = false


var world_data: WorldData
var engine9_ref: Engine9Controller
var weather_ref: WeatherLightingController
var signal_ctrl: TrafficSignalController

var vehicles: Array[AIVehicle] = []
## Crashed vehicles every driver must stop for: struck AI vehicles plus MVC scene wrecks. Owned by VehicleCrashPhysics.
var wrecks: Array[AIVehicle] = []
var crash_physics: VehicleCrashPhysics

var _models: Dictionary = {}          # glb path -> {scene, scale, half_len, tail, head}
var _placed: PackedVector2Array = PackedVector2Array()
var _pos: PackedVector2Array = PackedVector2Array()
var _fwd: PackedVector2Array = PackedVector2Array()
var _tick: int = 0
var _blink_t: float = 0.0
var _tail_mats: Array[StandardMaterial3D] = []    # 0 = off, 1 = running, 2 = braking
var _head_mats: Array[StandardMaterial3D] = []    # 0 = off, 1 = on
var _amber_mats: Array[StandardMaterial3D] = []   # 0 = off, 1 = amber flash ON
var _probe: SurfaceProbe
var _bus_spec: Array = BUS_MODEL
var _fleet_count: Dictionary = {}
var _car_lanes: Array[Dictionary] = []   # {path, lane_off, road_half_w, hw, rank, name, bbox}
var _bus_lanes: Array[Dictionary] = []
var _bike_lanes: Array[Dictionary] = []
var _stream_accum: float = 0.0
var _stream_rng := RandomNumberGenerator.new()
var _stream_relocated_total: int = 0
var _stream_lanes: Dictionary = {}      # pool instance key -> lanes near the camera & their free-slot arc lengths, per pass
var _stream_ready: bool = false

var _junctions: PackedVector3Array = PackedVector3Array()    # x, z, half width of the widest street there
var _junction_grid: Dictionary = {}                           # Vector2i cell -> PackedInt32Array of junction indices

# Engine 9 as traffic sees it, refreshed once per tick
var _code3: bool = false
var _e9_alarm: bool = false
var _e9_moving: bool = false
var _e9_still_t: float = 999.0
var _e9_siren_prev: int = 0
var _e9_driven_prev: bool = false
var _e9_xz: Vector2 = Vector2.INF
var _e9_travel: Vector2 = Vector2.UP
var _curb_box: BoxShape3D
var _curb_query: PhysicsShapeQueryParameters3D


static func corridor_centerline(corridor: String, step: float = 2.5) -> PackedVector2Array:
	return LanePath.smooth_centerline(CORRIDORS[corridor]["pts"] as Array, step)


func spawn_traffic(wd: WorldData, e9: Engine9Controller, wx: WeatherLightingController = null, sig: TrafficSignalController = null) -> void:
	world_data = wd
	engine9_ref = e9
	weather_ref = wx
	signal_ctrl = sig
	if weather_ref == null and e9 != null:
		weather_ref = e9.weather_ctrl
	if world_data == null:
		return
	_build_light_materials()
	var cars: Array = []
	for spec: Array in CAR_MODELS:
		if _prepare_model(spec):
			cars.append(spec)
	if cars.is_empty():
		push_warning("TrafficManager: no car models available")
		return
	_bus_spec = BUS_MODEL
	var has_bus := _prepare_model(_bus_spec)
	if not has_bus:
		_bus_spec = BUS_MODEL_FALLBACK
		has_bus = _prepare_model(_bus_spec)
	var has_cyc := _prepare_model(CYCLIST_MODEL)

	_probe = SurfaceProbe.new()
	_probe.add_glb("res://assets_v4/roads_v7_seamless.glb")

	var rng := RandomNumberGenerator.new()
	rng.seed = 9091706
	_stream_rng.seed = 9091711
	_car_lanes.clear()
	_bus_lanes.clear()
	_bike_lanes.clear()
	_spawn_chavez(cars, has_bus, has_cyc)
	for fleet: Array in CORRIDOR_FLEET:
		_spawn_corridor(fleet, cars, has_bus, has_cyc, rng)
	_spawn_extra_lanes(cars, rng)
	_register_outer_streaming_lanes()
	_probe = null    # only needed while baking lanes
	_build_junctions()

	_pos.resize(vehicles.size())
	_fwd.resize(vehicles.size())
	for v in vehicles:
		_place_vehicle(v, 0.0)
	_refresh_kinematics()
	_track_engine9(0.0)
	_apply_lights()
	_update_vehicle_shadows()


# --- Spawning ---------------------------------------------------------------------------------------------------

func _spawn_chavez(cars: Array, has_bus: bool, has_cyc: bool) -> void:
	var center := corridor_centerline("chavez")
	var outer := _bake_loop(center, 5.1)
	# Inner lanes turn around ~22 m earlier, clear of the swinging tail of a bus turning in the outer lane.
	var inner := _bake_loop(center.slice(9, center.size() - 9), 1.8)
	var bike := _bake_loop(center, 6.3)
	var hrw: float = ROAD_HALF_WIDTH["primary"]
	_register_lane(_car_lanes, outer, 5.1, hrw, "primary", "chavez_outer")
	_register_lane(_bus_lanes, outer, 5.1, hrw, "primary", "chavez_outer")
	_register_lane(_car_lanes, inner, 1.8, hrw, "primary", "chavez_inner")
	_register_lane(_bike_lanes, bike, 6.3, hrw, "primary", "chavez_bike")
	# [start z, +1 = northbound / -1 = southbound]. The first entry becomes vehicles[0]: a bus by Station 9.
	if has_bus:
		for st: Array in [[52.0, 1], [-64.0, -1], [-520.0, 1], [330.0, -1]]:
			_add_vehicle(_bus_spec, outer, _s_near_z(outer, st[0], st[1]), 5.1, hrw, "primary", 0.0)
	var car_i := 0
	for st: Array in [[112.0, 1], [-290.0, 1], [-820.0, -1], [150.0, -1]]:
		_add_vehicle(_pick_car(cars, car_i), outer, _s_near_z(outer, st[0], st[1]), 5.1, hrw, "primary", 0.3)
		car_i += 1
	for st: Array in [[82.0, 1], [-34.0, -1], [-96.0, 1], [205.0, -1], [240.0, 1], [-232.0, -1], [-700.0, 1], [-470.0, -1]]:
		_add_vehicle(_pick_car(cars, car_i), inner, _s_near_z(inner, st[0], st[1]), 1.8, hrw, "primary", 0.9)
		car_i += 1
	if has_cyc:
		for st: Array in [[20.0, -1], [-130.0, 1], [270.0, 1]]:
			_add_vehicle(CYCLIST_MODEL, bike, _s_near_z(bike, st[0], st[1]), 6.3, hrw, "primary", 0.0)


func _spawn_corridor(fleet: Array, cars: Array, has_bus: bool, has_cyc: bool, rng: RandomNumberGenerator) -> void:
	var corridor: Dictionary = CORRIDORS[fleet[0]]
	var hw: String = corridor["hw"]
	var off: float = LANE_OFFSET[hw]
	var hrw: float = ROAD_HALF_WIDTH[hw]
	var center := corridor_centerline(fleet[0])
	var n_bus: int = fleet[2] if has_bus else 0
	var n_total: int = int(fleet[1]) + n_bus
	var n_cyc: int = fleet[3] if has_cyc else 0
	if n_total > 0:
		var lane := _bake_loop(center, off)
		_register_lane(_car_lanes, lane, off, hrw, hw, str(fleet[0]))
		if hw == "primary" or hw == "secondary":
			_register_lane(_bus_lanes, lane, off, hrw, hw, str(fleet[0]))
		var phase := rng.randf()
		var bus_every := int(ceil(float(n_total) / float(n_bus))) if n_bus > 0 else 0
		var buses_left := n_bus
		for i in range(n_total):
			var s := lane.length * (float(i) + phase + rng.randf_range(-0.12, 0.12)) / float(n_total)
			var is_bus := buses_left > 0 and (i % bus_every == 0 or n_total - i <= buses_left)
			if is_bus:
				buses_left -= 1
				_add_vehicle(_bus_spec, lane, s, off, hrw, hw, 0.0, str(fleet[4]))
			else:
				_add_vehicle(_pick_car(cars, rng.randi_range(0, cars.size() - 1)), lane, s, off, hrw, hw, rng.randf_range(-0.8, 1.2))
	if n_cyc > 0:
		var bike_off := hrw - 1.0
		var bike := _bake_loop(center, bike_off)
		_register_lane(_bike_lanes, bike, bike_off, hrw, hw, str(fleet[0]) + "_bike")
		for i in range(n_cyc):
			_add_vehicle(CYCLIST_MODEL, bike, bike.length * (float(i) + 0.37) / float(n_cyc), bike_off, hrw, hw, rng.randf_range(-0.4, 0.4))


func _spawn_extra_lanes(cars: Array, rng: RandomNumberGenerator) -> void:
	## Remaining collectors from world_data.traffic_lanes (SE 20th, Burnside, 26th, 60th, ...), longest first.
	## Skips streets already covered above, and one-way carriageways (Powell, circles) where a two-way loop is wrong.
	var skip := ["Hawthorne", "Belmont", "Stark", "Division", "Glisan", "50th", "30th", "Ch\u00e1vez", "Chavez", "Powell", "Circle", "Sandy"]
	var picks: Array = []
	for lane: Dictionary in world_data.traffic_lanes:
		var nm := str(lane["name"])
		var covered := false
		for k: String in skip:
			if k in nm:
				covered = true
				break
		if covered or not LANE_OFFSET.has(str(lane["hw"])):
			continue
		var pts: Array = lane["pts"]
		var total := 0.0
		for i in range(pts.size() - 1):
			total += Vector2(float(pts[i][0]), float(pts[i][1])).distance_to(Vector2(float(pts[i + 1][0]), float(pts[i + 1][1])))
		if total > 300.0:
			picks.append([total, lane])
	picks.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	for i in range(mini(EXTRA_LANE_CARS, picks.size())):
		var lane: Dictionary = picks[i][1]
		var hw := str(lane["hw"])
		var off: float = LANE_OFFSET[hw]
		var hrw: float = float(ROAD_HALF_WIDTH[hw])
		var path := _bake_loop(LanePath.smooth_centerline(lane["pts"] as Array, 2.5), off)
		_register_lane(_car_lanes, path, off, hrw, hw, str(lane["name"]))
		if hw == "primary" or hw == "secondary":
			_register_lane(_bus_lanes, path, off, hrw, hw, str(lane["name"]))
		_add_vehicle(_pick_car(cars, rng.randi_range(0, cars.size() - 1)), path, rng.randf() * path.length, off, hrw, hw, 0.0)


func _register_lane(pool: Array[Dictionary], path: LanePath, lane_off: float, road_half_w: float, hw: String, lane_name: String) -> void:
	if path == null or path.pts.is_empty():
		return
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in path.pts:
		lo.x = minf(lo.x, p.x)
		lo.y = minf(lo.y, p.z)
		hi.x = maxf(hi.x, p.x)
		hi.y = maxf(hi.y, p.z)
	pool.append({
		"path": path,
		"lane_off": lane_off,
		"road_half_w": road_half_w,
		"hw": hw,
		"rank": ROAD_RANK.get(hw, 1),
		"name": lane_name,
		"bbox": Rect2(lo, hi - lo),
	})


func _register_outer_streaming_lanes() -> void:
	## Pre-bakes additional outer FMA 09 collector lanes (Mt. Tabor SE 60th / Thorburn / outer Belmont,
	## Laurelhurst Burnside / SE 28th, Buckman SE 20th / Morrison, Richmond SE 42nd / 52nd) for bubble
	## streaming ONLY — spawns ZERO extra vehicles so draw calls and physics stay constant!
	if world_data == null:
		return
	var one_way_skip := ["Powell", "Circle", "Sandy"]
	var candidates: Array = []
	for lane: Dictionary in world_data.traffic_lanes:
		var nm := str(lane.get("name", ""))
		var bad := false
		for k: String in one_way_skip:
			if k in nm:
				bad = true
				break
		var hw := str(lane.get("hw", ""))
		if bad or not LANE_OFFSET.has(hw):
			continue
		var pts: Array = lane.get("pts", [])
		if pts.size() < 2:
			continue
		var total := 0.0
		for i in range(pts.size() - 1):
			total += Vector2(float(pts[i][0]), float(pts[i][1])).distance_to(Vector2(float(pts[i + 1][0]), float(pts[i + 1][1])))
		if total >= 230.0:
			candidates.append([total, lane])
	candidates.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	var added := 0
	for entry: Array in candidates:
		if added >= 20:
			break
		var lane: Dictionary = entry[1]
		var pts: Array = lane["pts"]
		var p_start := Vector2(float(pts[0][0]), float(pts[0][1]))
		var p_mid := Vector2(float(pts[pts.size() / 2][0]), float(pts[pts.size() / 2][1]))
		var p_end := Vector2(float(pts[-1][0]), float(pts[-1][1]))
		if _lane_already_covered(p_start, p_mid, p_end):
			continue
		var hw := str(lane["hw"])
		var off: float = LANE_OFFSET[hw]
		var hrw: float = float(ROAD_HALF_WIDTH[hw])
		var path := _bake_loop(LanePath.smooth_centerline(pts, 4.0), off)
		_register_lane(_car_lanes, path, off, hrw, hw, str(lane["name"]))
		if hw == "primary" or hw == "secondary":
			_register_lane(_bus_lanes, path, off, hrw, hw, str(lane["name"]))
		added += 1


func _lane_already_covered(p_start: Vector2, p_mid: Vector2, p_end: Vector2) -> bool:
	for info: Dictionary in _car_lanes:
		var box: Rect2 = info["bbox"]
		if not box.grow(45.0).has_point(p_mid):
			continue
		var path: LanePath = info["path"]
		var hits := 0
		for probe_p: Vector2 in [p_start, p_mid, p_end]:
			var best_d2 := INF
			for i in range(0, path.pts.size(), 4):
				var d2 := Vector2(path.pts[i].x, path.pts[i].z).distance_squared_to(probe_p)
				if d2 < best_d2:
					best_d2 = d2
			if best_d2 < 36.0 * 36.0:
				hits += 1
		if hits >= 2:
			return true
	return false


func _build_junctions() -> void:
	## Finds where two different streets' lanes cross, so drivers know where the stop lines are and never park in the box.
	_junctions.clear()
	_junction_grid.clear()
	var cells: Dictionary = {}
	for li in range(_car_lanes.size()):
		var path: LanePath = _car_lanes[li]["path"]
		for i in range(0, path.pts.size(), 2):
			var p := Vector2(path.pts[i].x, path.pts[i].z)
			var key := Vector2i((p / 6.0).floor())
			if not cells.has(key):
				cells[key] = []
			var here: Array = cells[key]
			for e: Array in here:
				var other: int = e[0]
				if other != li and absf(path.dirs[i].dot(e[2])) < 0.6:
					var mid: Vector2 = (p + (e[1] as Vector2)) * 0.5
					_add_junction(mid, maxf(_car_lanes[li]["road_half_w"], _car_lanes[other]["road_half_w"]))
			here.append([li, p, path.dirs[i]])
	if signal_ctrl != null:
		for q in signal_ctrl._signal_xz:
			_add_junction(q, ROAD_HALF_WIDTH["primary"])
	for i in range(_junctions.size()):
		var key := Vector2i((Vector2(_junctions[i].x, _junctions[i].y) / JUNCTION_CELL).floor())
		var ids: PackedInt32Array = _junction_grid.get(key, PackedInt32Array())
		ids.append(i)
		_junction_grid[key] = ids


func _add_junction(p: Vector2, half_w: float) -> void:
	## Each crossing is seen once per lane pair; the box of everything within 14 m is the junction.
	for i in range(_junctions.size()):
		var j := _junctions[i]
		if Vector2(j.x, j.y).distance_squared_to(p) < 14.0 * 14.0:
			_junctions[i] = Vector3(lerpf(j.x, p.x, 0.25), lerpf(j.y, p.y, 0.25), maxf(j.z, half_w))
			return
	_junctions.append(Vector3(p.x, p.y, half_w))


func _junction_near(p: Vector2, radius: float) -> Vector3:
	## Nearest junction (x, z, half width) within `radius` (<= JUNCTION_CELL), or Vector3.INF.
	var best := Vector3.INF
	var best_d2 := radius * radius
	var c := Vector2i((p / JUNCTION_CELL).floor())
	for dx in range(-1, 2):
		for dy in range(-1, 2):
			var ids: PackedInt32Array = _junction_grid.get(Vector2i(c.x + dx, c.y + dy), PackedInt32Array())
			for id in ids:
				var d2 := Vector2(_junctions[id].x, _junctions[id].y).distance_squared_to(p)
				if d2 < best_d2:
					best_d2 = d2
					best = _junctions[id]
	return best


func _bake_loop(center: PackedVector2Array, off: float) -> LanePath:
	var lp := LanePath.make_loop(center, off)
	lp.drape(world_data, _probe, 0.01, 0.06)
	return lp


func _s_near_z(path: LanePath, z: float, heading: int) -> float:
	## Arc length where a Chavez loop passes z travelling north (+1, -Z) or south (-1, +Z).
	var best := 0.0
	var best_d := INF
	for i in range(path.pts.size()):
		if signf(-path.dirs[i].y) != float(heading):
			continue
		var d := absf(path.pts[i].z - z)
		if d < best_d:
			best_d = d
			best = path.cum[i]
	return best


func _free_slot(path: LanePath, s: float) -> float:
	## Slide forward until at least MIN_SPAWN_GAP from every vehicle already placed, in any lane.
	for k in range(200):
		var cand := path.wrap_s(s + float(k) * 4.0)
		var p := path.pos_at(cand)
		var p2 := Vector2(p.x, p.z)
		var ok := true
		for q in _placed:
			if p2.distance_squared_to(q) < MIN_SPAWN_GAP * MIN_SPAWN_GAP:
				ok = false
				break
		if ok:
			return cand
	return path.wrap_s(s)


func _pick_car(cars: Array, i: int) -> Array:
	## cars[i], or the next model along once a liveried unit has reached its FLEET_CAP.
	for k in range(cars.size()):
		var spec: Array = cars[(i + k) % cars.size()]
		var n := int(_fleet_count.get(spec[0], 0))
		if n < int(FLEET_CAP.get(spec[0], 1 << 20)):
			_fleet_count[spec[0]] = n + 1
			return spec
	return cars[i % cars.size()]


func _add_vehicle(spec: Array, path: LanePath, s: float, lane_off: float, road_half_w: float, hw: String, spd_jitter: float, headsign: String = "") -> void:
	var v := AIVehicle.new()
	v.path = path
	v.s = _free_slot(path, s)
	v.base_speed = float(spec[4]) + spd_jitter
	v.cur_speed = v.base_speed * 0.6
	v.target_spd = v.base_speed
	v.rank = ROAD_RANK[hw]
	_build_body(v, spec, headsign, str(vehicles.size()))
	v.max_right = maxf(0.0, road_half_w - lane_off - v.half_wid - 0.2)
	add_child(v.body)

	vehicles.append(v)
	var p := path.pos_at(v.s)
	_placed.append(Vector2(p.x, p.z))


func _build_body(v: AIVehicle, spec: Array, headsign: String, tag: String) -> void:
	## Fill in the model-dependent fields and build the solid body, visuals & lamps. Does not enter the tree.
	var model: Dictionary = _models[spec[0]]
	v.half_len = model["half_len"]
	v.half_wid = spec[3]
	v.height = spec[2]
	v.model_path = str(spec[0])
	v.mass = float(VEHICLE_MASS.get(v.model_path, 1600.0))
	v.is_bus = spec == _bus_spec
	v.is_cyclist = spec == CYCLIST_MODEL
	v.accel = 1.5 if v.is_bus else (1.1 if v.is_cyclist else 2.8)

	var body := AnimatableBody3D.new()
	body.name = "AI_%s_%s" % ["Bus" if v.is_bus else ("Cyclist" if v.is_cyclist else "Car"), tag]
	body.sync_to_physics = false
	body.collision_layer = VEHICLE_LAYER
	body.collision_mask = 0
	var size := Vector3(v.half_wid * 2.0, float(spec[2]), v.half_len * 2.0)
	var box := BoxShape3D.new()
	box.size = size
	var cs := CollisionShape3D.new()
	cs.shape = box
	cs.position.y = size.y * 0.5
	body.add_child(cs)

	var inst := (model["scene"] as PackedScene).instantiate() as Node3D
	inst.scale = model["scale"]
	_apply_cull_dist(inst, CULL_DIST, v.shadow_meshes)
	body.add_child(inst)
	if not v.is_cyclist:
		v.tail_mesh = _make_light_node("TailBrakeLights", model["tail"])
		v.head_mesh = _make_light_node("Headlights", model["head"])
		body.add_child(v.tail_mesh)
		body.add_child(v.head_mesh)
		# Crisp glowing amber left & right turn-signal / 4-way hazard corner quads (front + rear)!
		var tl_m: ArrayMesh = model.get("turn_l")
		var tr_m: ArrayMesh = model.get("turn_r")
		if tl_m == null:
			tl_m = _build_turn_signal_mesh(-v.half_wid + 0.08, size.y * (0.26 if v.is_bus else 0.45), v.half_len - 0.04)
			tr_m = _build_turn_signal_mesh( v.half_wid - 0.08, size.y * (0.26 if v.is_bus else 0.45), v.half_len - 0.04)
		v.turn_l_mesh = _make_light_node("TurnSignalL", tl_m)
		v.turn_r_mesh = _make_light_node("TurnSignalR", tr_m)
		v.turn_l_mesh.material_override = _amber_mats[0]
		v.turn_r_mesh.material_override = _amber_mats[0]
		body.add_child(v.turn_l_mesh)
		body.add_child(v.turn_r_mesh)
	if headsign != "":
		_replace_headsign(body, inst, headsign, size)
	v.body = body


func _apply_cull_dist(n: Node, dist: float, shadow_out: Array[GeometryInstance3D] = []) -> void:
	if n is GeometryInstance3D:
		var gi := n as GeometryInstance3D
		gi.visibility_range_end = dist
		shadow_out.append(gi)
	for c in n.get_children():
		_apply_cull_dist(c, dist, shadow_out)


# --- Models & lights --------------------------------------------------------------------------------------------

func _prepare_model(spec: Array) -> bool:
	var path := str(spec[0])
	if _models.has(path):
		return true
	if not ResourceLoader.exists(path):
		return false
	var sc := load(path) as PackedScene
	if sc == null:
		return false
	var root := sc.instantiate() as Node3D
	if root == null:
		return false
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(root, meshes)
	if meshes.is_empty():
		root.free()
		return false
	# The largest mesh is the body; overlays (bus headsign/stripe) must not skew the measured size.
	var hull := meshes[0]
	for m in meshes:
		if m.mesh.get_aabb().get_volume() > hull.mesh.get_aabb().get_volume():
			hull = m
	var ab := hull.mesh.get_aabb()
	var scl := Vector3(float(spec[1]) / maxf(ab.size.x, 0.01), float(spec[2]) / maxf(ab.size.y, 0.01), 1.0)
	var entry := {"scene": sc, "scale": scl, "half_len": ab.size.z * 0.5, "tail": null, "head": null}
	if spec != CYCLIST_MODEL:
		var is_bus := spec == _bus_spec
		var h: float = spec[2]
		var tail_y := float(spec[5]) if spec.size() > 6 else h * (0.30 if is_bus else 0.51)
		var head_y := float(spec[6]) if spec.size() > 6 else h * (0.22 if is_bus else 0.40)
		var lx := float(spec[3]) - 0.24
		var tm := hull.mesh.generate_triangle_mesh()
		entry["tail"] = _build_light_pair(tm, ab, scl, lx, tail_y, 1.0, Vector2(0.24, 0.13))
		entry["head"] = _build_light_pair(tm, ab, scl, lx, head_y, -1.0, Vector2(0.26, 0.12))
		if spec.size() > 6:
			# V10 corners taper (and the bus has a bike rack), so flat quads at the hull's extremes would hang in the air.
			for side: float in [-1.0, 1.0]:
				var sig := _build_light_pair(tm, ab, scl, lx, head_y - 0.11, -1.0, Vector2(0.22, 0.07), [side])
				entry["turn_l" if side < 0.0 else "turn_r"] = _build_light_pair(tm, ab, scl, lx, tail_y - 0.12, 1.0, Vector2(0.22, 0.07), [side], sig)
	root.free()
	_models[path] = entry
	return true


func _collect_meshes(n: Node, out: Array[MeshInstance3D]) -> void:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		var mi := n as MeshInstance3D
		# Enforce solid glossy dark automotive privacy glass (eliminates hollow X-ray greenhouse look & alpha overdraw!)
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			if mat is StandardMaterial3D:
				var sm := mat as StandardMaterial3D
				var nm := sm.resource_name.to_lower()
				if "glass" in nm or "window" in nm:
					sm.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
					sm.cull_mode = BaseMaterial3D.CULL_BACK
					sm.albedo_color = Color(0.025, 0.036, 0.050, 1.0)
					sm.metallic = 0.22
					sm.roughness = 0.045
					sm.metallic_specular = 1.0
					sm.clearcoat_enabled = true
					sm.clearcoat = 1.0
					sm.clearcoat_roughness = 0.02
		out.append(mi)
	for c in n.get_children():
		_collect_meshes(c, out)


func _build_light_pair(tm: TriangleMesh, ab: AABB, scl: Vector3, lx: float, ly: float, end_sign: float, size: Vector2, sides: Array = [-1.0, 1.0], append_to: ArrayMesh = null) -> ArrayMesh:
	## Two light panels in one mesh, draped 3 cm proud of the real bumper surface. Bumpers are curved, so flat quads
	## at a fixed half_len - 0.05 would end up half buried in the bodywork.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var half := ab.size.z * 0.5
	var nx := 6
	var ny := 3
	for side: float in sides:
		var grid := PackedVector3Array()
		var depth := 0.0
		for iy in range(ny + 1):
			for ix in range(nx + 1):
				var x := side * lx + (float(ix) / float(nx) - 0.5) * size.x
				var y := ly + (float(iy) / float(ny) - 0.5) * size.y
				var z := -1.0
				if tm != null:
					var hit := tm.intersect_ray(Vector3(x / scl.x, y / scl.y, end_sign * (half + 2.0)), Vector3(0.0, 0.0, -end_sign))
					if not hit.is_empty():
						z = absf((hit["position"] as Vector3).z)
				depth = maxf(depth, z)
				grid.append(Vector3(x, y, z))
		if depth <= 0.0:
			depth = half - 0.05
		for k in range(grid.size()):
			# Limit the wrap-around so a ray that slips past the corner can't drag the panel down the flank.
			grid[k].z = end_sign * (clampf(grid[k].z, depth - 0.22, depth) + 0.03)
		for iy in range(ny):
			for ix in range(nx):
				var q := iy * (nx + 1) + ix
				for idx: int in [q, q + 1, q + nx + 2, q, q + nx + 2, q + nx + 1]:
					st.set_normal(Vector3(0.0, 0.0, end_sign))
					st.add_vertex(grid[idx])
	return st.commit(append_to)


func _make_light_node(node_name: String, mesh: ArrayMesh) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = LIGHT_CULL_DIST
	return mi


func _build_turn_signal_mesh(sx: float, ly: float, hz: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var hw := 0.09
	var hh := 0.07
	for z_end: float in [-hz - 0.02, hz + 0.02]:
		var n := Vector3(0.0, 0.0, signf(z_end))
		var v0 := Vector3(sx - hw, ly - hh, z_end)
		var v1 := Vector3(sx + hw, ly - hh, z_end)
		var v2 := Vector3(sx + hw, ly + hh, z_end)
		var v3 := Vector3(sx - hw, ly + hh, z_end)
		for p in [v0, v1, v2, v0, v2, v3]:
			st.set_normal(n); st.add_vertex(p)
	return st.commit()


func _build_light_materials() -> void:
	# Deep-red emission colours: a saturated (1, 0, 0) at energy 6 tonemaps to orange under ACES.
	_tail_mats = [
		_light_mat(Color(0.22, 0.01, 0.01), Color.BLACK, 0.0),
		_light_mat(Color(0.20, 0.0, 0.01), Color(0.32, 0.0, 0.015), 1.8),
		_light_mat(Color(0.20, 0.0, 0.01), Color(0.40, 0.0, 0.03), 6.0),
	]
	_head_mats = [
		_light_mat(Color(0.80, 0.80, 0.78), Color(1.0, 0.93, 0.80), 0.0),
		_light_mat(Color(1.0, 0.96, 0.88), Color(1.0, 0.93, 0.80), 5.0),
	]
	_amber_mats = [
		_light_mat(Color(0.32, 0.18, 0.02), Color.BLACK, 0.0),
		_light_mat(Color(1.0, 0.62, 0.04), Color(1.0, 0.56, 0.02), 6.5),
	]


func _light_mat(albedo: Color, glow: Color, energy: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = albedo
	m.roughness = 0.25
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	if energy > 0.0:
		m.emission_enabled = true
		m.emission = glow
		m.emission_energy_multiplier = energy
	return m


func _replace_headsign(body: Node3D, inst: Node3D, text: String, size: Vector3) -> void:
	## The bus GLB has "75 CESAR CHAVEZ" baked into its LED sign; Routes 14 & 15 need their own.
	var overlay := inst.find_child("TriMet_Overlay*", true, false) as MeshInstance3D
	if overlay == null or overlay.mesh == null:
		return
	var dark := StandardMaterial3D.new()
	dark.albedo_color = Color(0.02, 0.02, 0.025)
	dark.roughness = 0.3
	overlay.set_surface_override_material(0, dark)
	# The V10 bus repeats the baked Route 75 text on its side & rear boards.
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(inst, meshes)
	for mi in meshes:
		for si in range(mi.mesh.get_surface_count()):
			var sm := mi.mesh.surface_get_material(si)
			if sm != null and sm.resource_name == "TriMetLEDSide":
				mi.set_surface_override_material(si, dark)
	var lbl := Label3D.new()
	lbl.name = "LED_Headsign"
	lbl.text = text
	lbl.font_size = 48
	lbl.pixel_size = 0.0050
	lbl.outline_size = 0
	lbl.modulate = Color(1.0, 0.62, 0.08)
	lbl.double_sided = false
	lbl.position = Vector3(0.0, size.y * 0.85, overlay.mesh.get_aabb().position.z - 0.03)
	lbl.rotation.y = PI
	lbl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	lbl.visibility_range_end = 160.0
	body.add_child(lbl)


func _lights_wanted() -> bool:
	if weather_ref == null:
		return false
	return weather_ref.night_factor > 0.25 \
		or weather_ref.weather == WeatherLightingController.Weather.RAIN \
		or weather_ref.weather == WeatherLightingController.Weather.HEAVY_FOG


func _apply_lights() -> void:
	var on := _lights_wanted()
	var head := 1 if on else 0
	var blink_on := fposmod(_blink_t, 0.46) < 0.23
	for v in vehicles:
		if v.tail_mesh == null or v.crashed:
			continue
		var tail := 2 if v.braking else (1 if on else 0)
		if tail != v.tail_state:
			v.tail_state = tail
			v.tail_mesh.material_override = _tail_mats[tail]
		if head != v.head_state:
			v.head_state = head
			v.head_mesh.material_override = _head_mats[head]
		if v.turn_l_mesh != null:
			var l_lit := blink_on and (v.signal_mode == 1 or v.signal_mode == 3)
			var r_lit := blink_on and (v.signal_mode == 2 or v.signal_mode == 3)
			var turn := (1 if l_lit else 0) | (2 if r_lit else 0)
			if turn != v.turn_state:
				v.turn_state = turn
				v.turn_l_mesh.material_override = _amber_mats[1 if l_lit else 0]
				v.turn_r_mesh.material_override = _amber_mats[1 if r_lit else 0]


# --- Driving ----------------------------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if world_data == null or vehicles.is_empty():
		return
	_tick += 1
	_blink_t += delta
	_track_engine9(delta)
	var tick_delta := delta
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.crashed:
			_refresh_vehicle(i)
			continue
		delta = tick_delta
		if (i + _tick) % PERCEPTION_STRIDE == 0:
			_perceive(i, tick_delta * float(PERCEPTION_STRIDE))
			if v.far:
				delta = tick_delta * float(PERCEPTION_STRIDE)
		elif v.far:
			continue
		var prev := v.cur_speed
		var tgt := minf(v.target_spd, v.path.vmax_at(v.s))
		v.cur_speed = move_toward(v.cur_speed, tgt, (v.accel if tgt > v.cur_speed else (YIELD_DECEL if v.soft_brake else 9.0)) * delta)
		var decel := (prev - v.cur_speed) / maxf(delta, 0.0001)
		if v.blocked or prev > tgt + 1.2 or decel > 1.0:
			v.brake_hold = 0.25
		else:
			v.brake_hold = maxf(0.0, v.brake_hold - delta)
		v.braking = v.brake_hold > 0.0
		var prev_lat := v.lat
		# A vehicle only moves sideways by steering while it rolls, easing into and out of the lane change.
		var lat_cap := minf(1.05, v.cur_speed * 0.26)
		v.lat_vel = clampf(move_toward(v.lat_vel, (v.lat_target - v.lat) * 1.8, 1.6 * delta), -lat_cap, lat_cap)
		v.lat += v.lat_vel * delta
		if v.cur_speed > 0.02 or v.lat != prev_lat:
			v.s = v.path.wrap_s(v.s + v.cur_speed * delta)
			_place_vehicle(v, (v.lat - prev_lat) / maxf(v.cur_speed * delta, 0.02))
			_refresh_vehicle(i)
	_apply_lights()
	if _tick % SHADOW_STRIDE == 0:
		_update_vehicle_shadows()
	_stream_bubble_around_camera(tick_delta)


func _update_vehicle_shadows() -> void:
	## Disable shadow casting on AI vehicles beyond 55 m from active camera (matching NPC shadow culling @ 45 m).
	var focus := _resolve_stream_focus()
	if not focus.is_finite():
		return
	var focus2 := Vector2(focus.x, focus.z)
	var max_d2 := VEHICLE_SHADOW_DIST * VEHICLE_SHADOW_DIST
	for v in vehicles:
		if v.body == null or not is_instance_valid(v.body):
			continue
		var p := v.body.global_position if v.body.is_inside_tree() else v.body.position
		var d2 := Vector2(p.x, p.z).distance_squared_to(focus2)
		v.far = d2 > FAR_SIM_DIST * FAR_SIM_DIST and Vector2(p.x, p.z).distance_squared_to(_e9_xz) > FAR_SIM_DIST * FAR_SIM_DIST
		var want_sh := d2 <= max_d2
		if want_sh != v.shadows_on:
			v.shadows_on = want_sh
			var mode := GeometryInstance3D.SHADOW_CASTING_SETTING_ON if want_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			for gi in v.shadow_meshes:
				if is_instance_valid(gi):
					gi.cast_shadow = mode


# --- City-Wide Camera-Bubble Streaming --------------------------------------------------------------------------

func get_vehicle_count_near(center: Vector3, radius: float = 220.0) -> int:
	## Count active AI vehicles within horizontal `radius` metres of `center` (for HUD telemetry & verification).
	var r2 := radius * radius
	var c2 := Vector2(center.x, center.z)
	var count := 0
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.body == null or not is_instance_valid(v.body):
			continue
		var p := v.body.global_position if v.body.is_inside_tree() else v.body.position
		if Vector2(p.x, p.z).distance_squared_to(c2) <= r2:
			count += 1
	return count


func _resolve_stream_focus(focus_override: Vector3 = Vector3.INF) -> Vector3:
	if focus_override.is_finite():
		return focus_override
	if is_inside_tree() and get_viewport() != null:
		var cam := get_viewport().get_camera_3d()
		if cam != null:
			return cam.global_position
	if engine9_ref != null and is_instance_valid(engine9_ref):
		return engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position
	return Vector3.INF


func _stream_bubble_around_camera(dt: float, focus_override: Vector3 = Vector3.INF) -> int:
	## Amortized city-wide traffic streaming (~1.25 s cadence, max 2 vehicles relocated per pass).
	## Smoothly recycles distant unseen vehicles onto active corridors 120-235 m around the camera
	## (never inside 90 m, and always >= MIN_SPAWN_GAP from every other vehicle, wreck & Engine 9).
	if not focus_override.is_finite():
		_stream_accum += dt
		if _stream_accum < STREAM_INTERVAL:
			return 0
	if vehicles.is_empty() or _car_lanes.is_empty():
		return 0
	var focus := _resolve_stream_focus(focus_override)
	if not focus.is_finite():
		return 0
	var focus2 := Vector2(focus.x, focus.z)
	# One tick scans the car lanes, the next relocates, so neither costs a visible slice of the frame.
	if not _stream_ready or focus_override.is_finite():
		_stream_lanes.clear()
		_lanes_in_bubble(_car_lanes, focus2)
		_stream_ready = true
		if not focus_override.is_finite():
			return 0
	_stream_ready = false
	_stream_accum = 0.0
	var checks_left := (1 << 30) if focus_override.is_finite() else STREAM_SLOT_CHECKS

	# Gather eligible distant vehicles (non-crashed, non-bus-dwelling; skip buses/cyclists unless > 750 m away).
	var eligible: Array = []
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.crashed or v.bus_dwell > 0.0 or v.body == null or not is_instance_valid(v.body):
			continue
		var dist := _pos[i].distance_to(focus2)
		var min_far := STREAM_SPECIAL_DIST if (v.is_bus or v.is_cyclist) else STREAM_RECYCLE_DIST
		if dist > min_far:
			eligible.append([dist, i])
	if eligible.is_empty():
		return 0
	eligible.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))

	var nearby_total := get_vehicle_count_near(focus, STREAM_LANE_MAX_DIST)
	var relocated := 0
	for item: Array in eligible:
		if relocated >= STREAM_MAX_PER_PASS or checks_left <= 0:
			break
		var vi: int = item[1]
		var v := vehicles[vi]
		var pool: Array[Dictionary] = _bike_lanes if v.is_cyclist else (_bus_lanes if v.is_bus else _car_lanes)
		if pool.is_empty():
			continue
		var cands := _find_stream_candidate_lanes(pool, focus2, v)
		if cands.is_empty():
			continue
		# Stop pulling cars in once the local bubble is already bustling and every nearby corridor has >= 4 vehicles.
		if nearby_total >= STREAM_BUBBLE_TARGET and int(cands[0]["nearby"]) >= STREAM_CORRIDOR_LOW_COUNT:
			break
		var moved := false
		for cand: Dictionary in cands:
			var lane_info: Dictionary = cand["lane"]
			var path: LanePath = lane_info["path"]
			var slots: PackedFloat32Array = cand["slots"]
			if slots.is_empty():
				continue
			var n_slots := slots.size()
			var start_idx := _stream_rng.randi_range(0, n_slots - 1)
			var tries := mini(mini(n_slots, 18), checks_left)
			for k in range(tries):
				checks_left -= 1
				var s := slots[(start_idx + k * 3) % n_slots]
				var p := path.pos_at(s)
				var p2 := Vector2(p.x, p.z)
				if not _is_stream_slot_clear(p2, focus2, vi):
					continue
				v.path = path
				v.s = s
				v.rank = int(lane_info["rank"])
				v.max_right = maxf(0.0, float(lane_info["road_half_w"]) - float(lane_info["lane_off"]) - v.half_wid - 0.2)
				v.clear_maneuver()
				v.cur_speed = v.base_speed * 0.72
				v.target_spd = v.base_speed
				v.blocked = false
				v.braking = false
				v.brake_hold = 0.0
				v.jam_time = 0.0
				v.ghost_time = 0.0
				v.stop_sign_id = -1
				v.stop_sign_dwell = 0.0
				v.bus_stop_id = -1
				v.bus_dwell = 0.0
				v.bus_cooldown = 2.0 if v.is_bus else 0.0
				v.signal_mode = 0
				_place_vehicle(v, 0.0)
				var t := v.body.transform
				_pos[vi] = Vector2(t.origin.x, t.origin.z)
				_fwd[vi] = Vector2(-t.basis.z.x, -t.basis.z.z).normalized()
				relocated += 1
				_stream_relocated_total += 1
				nearby_total += 1
				moved = true
				break
			if moved:
				break
	return relocated


func _find_stream_candidate_lanes(pool: Array[Dictionary], focus2: Vector2, v: AIVehicle) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var max_r2 := STREAM_LANE_MAX_DIST * STREAM_LANE_MAX_DIST
	for entry: Dictionary in _lanes_in_bubble(pool, focus2):
		var path: LanePath = entry["lane"]["path"]
		var nearby := 0
		for j in range(vehicles.size()):
			if vehicles[j].path == path and _pos[j].distance_squared_to(focus2) <= max_r2:
				nearby += 1
		var score := (1000.0 if nearby < STREAM_CORRIDOR_LOW_COUNT else 0.0) - float(nearby) * 50.0 + _stream_rng.randf_range(0.0, 12.0)
		if v.is_bus and path == v.path:
			score += 80.0   # keep TriMet buses on their signed route when that route passes near the camera
		out.append({"lane": entry["lane"], "slots": entry["slots"], "nearby": nearby, "score": score})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
	return out


func _lanes_in_bubble(pool: Array[Dictionary], focus2: Vector2) -> Array:
	## Lanes of `pool` passing the camera bubble and the arc lengths on them where a vehicle may appear. Cached per pass.
	var key := 0 if is_same(pool, _car_lanes) else (1 if is_same(pool, _bus_lanes) else 2)
	if _stream_lanes.has(key):
		return _stream_lanes[key]
	var found: Array = []
	for info: Dictionary in pool:
		var box: Rect2 = info["bbox"]
		if not box.grow(STREAM_LANE_MAX_DIST + 12.0).has_point(focus2):
			continue
		var path: LanePath = info["path"]
		var preferred := PackedFloat32Array()
		var fallback := PackedFloat32Array()
		var n_pts := path.pts.size()
		var step := 2 if n_pts > 40 else 1
		var i := 0
		while i < n_pts:
			var at := i
			var d := Vector2(path.pts[at].x, path.pts[at].z).distance_to(focus2)
			# Out of range by this much = no point within that distance along the lane can be in range either.
			var miss := maxf(d - STREAM_LANE_MAX_DIST, STREAM_LANE_MIN_DIST - d)
			i += maxi(step, int(miss / LANE_PT_SPACING))
			if d >= STREAM_SPAWN_MIN_DIST and d <= STREAM_SPAWN_MAX_DIST:
				preferred.append(path.cum[at])
			elif d >= STREAM_LANE_MIN_DIST + 4.0 and d <= STREAM_LANE_MAX_DIST:
				fallback.append(path.cum[at])
		var slots := preferred if not preferred.is_empty() else fallback
		if not slots.is_empty():
			found.append({"lane": info, "slots": slots})
	_stream_lanes[key] = found
	return found


func _is_stream_slot_clear(p2: Vector2, focus2: Vector2, ignore_idx: int) -> bool:
	if p2.distance_to(focus2) < STREAM_LANE_MIN_DIST:
		return false
	var gap2 := MIN_SPAWN_GAP * MIN_SPAWN_GAP
	for j in range(vehicles.size()):
		if j == ignore_idx:
			continue
		if _pos[j].distance_squared_to(p2) < gap2:
			return false
	for w in wrecks:
		if w.body == null or not is_instance_valid(w.body):
			continue
		var wp := w.body.global_position if w.body.is_inside_tree() else w.body.position
		if Vector2(wp.x, wp.z).distance_squared_to(p2) < gap2:
			return false
	if engine9_ref != null and is_instance_valid(engine9_ref):
		var ep := engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position
		if Vector2(ep.x, ep.z).distance_squared_to(p2) < gap2:
			return false
	return true


func _refresh_kinematics() -> void:
	for i in range(vehicles.size()):
		_refresh_vehicle(i)
		vehicles[i].near_expiry = -1      # callers may have moved anything anywhere


func _refresh_vehicle(i: int) -> void:
	var t := vehicles[i].body.transform
	_pos[i] = Vector2(t.origin.x, t.origin.z)
	_fwd[i] = Vector2(-t.basis.z.x, -t.basis.z.z).normalized()


func _place_vehicle(v: AIVehicle, steer: float) -> void:
	var p := v.path.pos_at(v.s)
	var d := v.path.dir_at(v.s)
	var wb := v.half_len * 0.62
	var front := v.path.pos_at(v.s + wb)
	var back := v.path.pos_at(v.s - wb)
	# Chord length, not 2 * wb: in a U-turn the axles are closer together than the arc between them.
	var run := maxf(Vector2(front.x - back.x, front.z - back.z).length(), wb)
	var pitch := atan2(front.y - back.y, run)
	var yaw := atan2(-d.x, -d.y) - clampf(steer, -0.16, 0.16)
	var origin := Vector3(p.x - d.y * v.lat, (front.y + back.y) * 0.5, p.z + d.x * v.lat)
	v.body.transform = Transform3D(Basis.from_euler(Vector3(pitch, yaw, 0.0)), origin)


static func _speed_for_gap(gap: float, lead_speed: float) -> float:
	## Highest speed from which we can still stop comfortably behind something `gap` metres ahead.
	return sqrt(lead_speed * lead_speed + 2.0 * COMFORT_BRAKE * maxf(gap - STANDSTILL_GAP, 0.0)) if gap > STANDSTILL_GAP \
		else minf(lead_speed * 0.8, maxf(gap, 0.0))


func _perceive(i: int, dt: float) -> void:
	var v := vehicles[i]
	var p := _pos[i]
	var f := _fwd[i]
	var r := Vector2(-f.y, f.x)
	var limit := v.base_speed
	var shift := 0.0
	var cross_stop := false
	v.ghost_time = maxf(0.0, v.ghost_time - dt)
	var ghost := v.ghost_time > 0.0
	v.yield_t = maxf(0.0, v.yield_t - dt)
	# How far this vehicle can shift before it touches one alongside
	var room_r := INF
	var room_l := -INF

	if _tick >= v.near_expiry:
		v.near_expiry = _tick + NEIGHBOUR_TICKS
		v.near_ids.clear()
		for j in range(_pos.size()):
			if j != i and p.distance_squared_to(_pos[j]) < NEIGHBOUR_DIST * NEIGHBOUR_DIST:
				v.near_ids.append(j)
	for j in v.near_ids:
		var o := vehicles[j]
		if o.crashed:
			continue    # handled by _avoid_wrecks: it may be sideways or off its lane
		var rel := _pos[j] - p
		if rel.length_squared() > SENSE_DIST * SENSE_DIST:
			continue
		# Same lane loop: exact spacing along the lane, correct on bends and through U-turns.
		if o.path == v.path:
			var ds := v.path.wrap_s(o.s - v.s)
			if ds < 48.0:
				# A long vehicle's tail swings out while it turns around, so hang further back from it.
				var swing := o.half_len * 0.5 if o.path.vmax_at(o.s) < 6.0 else 0.0
				limit = minf(limit, _speed_for_gap(ds - v.half_len - o.half_len - swing, o.cur_speed))
			continue

		var along := rel.dot(f)
		var side := rel.dot(r)
		var hd := f.dot(_fwd[j])
		var sn := sqrt(maxf(0.0, 1.0 - hd * hd))
		var ext_lat := o.half_len * sn + o.half_wid * absf(hd)
		var ext_fwd := o.half_len * absf(hd) + o.half_wid * sn
		var gap := along - v.half_len - ext_fwd

		if absf(hd) > 0.7:
			if absf(along) < v.half_len + ext_fwd + 2.5:
				var need := v.half_wid + ext_lat + 0.2
				if side > 0.0:
					room_r = minf(room_r, v.lat + side - need)
				else:
					room_l = maxf(room_l, v.lat + side + need)
			if o.is_cyclist and not v.is_cyclist and hd > 0.0 and along > -(v.half_len + ext_fwd) and gap < 26.0:
				# Give riders passing room by easing left within the lane.
				var want := side + v.lat - (v.half_wid + ext_lat + 0.12)
				if want < 0.0 and want > -0.8:
					shift = minf(shift, want)
			var clear := v.half_wid + ext_lat + (0.02 if o.is_cyclist or v.is_cyclist else 0.25)
			if along <= 0.0 or absf(side) >= clear:
				continue
			if hd > 0.0:
				if gap < 26.0:
					limit = minf(limit, _speed_for_gap(gap, o.cur_speed * hd))
			elif gap < 7.0 and i > j and not ghost:
				# Head-on only happens around U-turns: exactly one of the pair gives way.
				limit = minf(limit, _speed_for_gap(gap, 0.0))
				cross_stop = true
			continue

		# Crossing traffic: find where the two headings intersect.
		var det := f.cross(_fwd[j])
		if absf(det) < 0.3:
			continue
		var t_me := rel.cross(_fwd[j]) / det
		var t_ot := rel.cross(f) / det
		var my_gap := t_me - v.half_len - o.half_wid - 1.2
		var ot_gap := t_ot - o.half_len - v.half_wid - 1.2
		if my_gap < -0.6 or my_gap > 26.0 or t_ot + o.half_len + v.half_wid + 0.8 < 0.0:
			continue    # already committed / too far away / the other vehicle has cleared
		var must_yield := false
		if ot_gap <= 0.0:
			must_yield = not (ghost and o.cur_speed < 0.2)
		elif o.cur_speed > 0.4 and ot_gap < 30.0:
			var other_first := o.rank > v.rank
			if o.rank == v.rank:
				other_first = ot_gap < my_gap - 0.5 or (absf(ot_gap - my_gap) <= 0.5 and j < i)
			var clear_time := (maxf(my_gap, 0.0) + 2.0 * v.half_len + 2.0 * o.half_wid + 2.4) / maxf(v.cur_speed, 3.0)
			must_yield = other_first and ot_gap / o.cur_speed < clear_time + 0.8
		if must_yield:
			limit = minf(limit, sqrt(2.0 * COMFORT_BRAKE * maxf(my_gap - 0.4, 0.0)))
			cross_stop = true

	if not wrecks.is_empty():
		limit = _avoid_wrecks(v, p, f, r, limit)

	if engine9_ref != null:
		var e9_res := _react_to_engine9(v, p, f, r, limit, shift)
		limit = e9_res.x
		shift = e9_res.y
		var e9_rel := _e9_xz - p
		var e9_side := e9_rel.dot(r)
		if e9_side < 0.0 and absf(e9_rel.dot(f)) < v.half_len + 7.0 and absf(f.dot(_e9_travel)) > 0.7:
			room_l = maxf(room_l, v.lat + e9_side + v.half_wid + 1.29 + 0.3)    # never merge into the rig

	# Official PBOT Live Traffic Signals, STOP Signs & Real TriMet Bus Stop Pull-Ins!
	var sig_mode := 0
	if signal_ctrl != null and not v.is_cyclist:
		var vp3 := v.body.global_position
		# 1. Obey Red & Yellow Traffic Signals (stop cleanly behind stop bar!)
		var sq := signal_ctrl.query_signal_ahead(vp3, f)
		if bool(sq.get("should_stop", false)):
			var s_dist := float(sq.get("dist_m", 10.0))
			var box := _junction_near(p + f * s_dist, 15.0)
			var bar_gap := s_dist - v.half_len - (box.z if box.is_finite() else 6.0) - 1.5
			if _can_stop_in(v, bar_gap):
				limit = minf(limit, sqrt(2.0 * COMFORT_BRAKE * maxf(bar_gap, 0.0)))
			elif int(sq.get("state", 2)) != 1:      # already over the bar on yellow: clear the junction
				limit = minf(limit, _speed_for_gap(maxf(s_dist - v.half_len - 2.4, 0.0), 0.0))
		# 2. Obey Official PBOT STOP Signs (full 1.6s stop then proceed!)
		if v.stop_sign_dwell > 0.0:
			v.stop_sign_dwell = maxf(0.0, v.stop_sign_dwell - dt)
			limit = 0.0
		else:
			var stq := signal_ctrl.query_stop_sign_ahead(vp3, f)
			if bool(stq.get("found", false)):
				var sid := int(stq.get("id", -1))
				if sid != v.stop_sign_id:
					var sg_gap := maxf(float(stq.get("dist_m", 8.0)) - v.half_len - 1.5, 0.0)
					limit = minf(limit, _speed_for_gap(sg_gap, 0.0))
					if sg_gap < STANDSTILL_GAP + 0.6 and v.cur_speed < 0.8:    # _speed_for_gap() stops that far short
						v.stop_sign_id = sid
						v.stop_sign_dwell = 1.6
		# 3. Authentic TriMet Bus Behavior: signal right -> pull to curb -> 4-way amber hazards for 5s -> signal left & merge!
		if v.is_bus:
			v.bus_cooldown = maxf(0.0, v.bus_cooldown - dt)
			if v.bus_dwell > 0.0:
				v.bus_dwell = maxf(0.0, v.bus_dwell - dt)
				limit = 0.0
				shift = maxf(shift, v.max_right)
				sig_mode = 3   # 4-way amber hazards flashing while boarding passengers!
				if v.bus_dwell <= 0.0:
					v.bus_cooldown = 24.0
			elif v.bus_cooldown <= 0.0:
				var bsq := signal_ctrl.query_bus_stop_ahead(vp3, f)
				if bool(bsq.get("found", false)):
					var bsid := int(bsq.get("id", -1))
					if bsid != v.bus_stop_id:
						var bd := float(bsq.get("dist_m", 18.0))
						shift = maxf(shift, v.max_right)
						sig_mode = 2   # Right amber turn signal approaching TriMet bus stop!
						var bgap := maxf(bd - v.half_len - 1.0, 0.0)
						limit = minf(limit, _speed_for_gap(bgap, 0.0))
						if bgap < STANDSTILL_GAP + 0.6 and v.cur_speed < 1.0:
							v.bus_stop_id = bsid
							v.bus_dwell = 5.0
							sig_mode = 3
			elif v.bus_cooldown > 20.5 and v.lat > 0.08:
				sig_mode = 1   # Left amber turn signal merging back out of TriMet bus stop!

	# Code 3 pull-over, last so that it can only slow the vehicle further.
	v.soft_brake = false
	if v.yield_t > 0.0:
		v.yield_age += dt
		v.merging = true
		shift = _yield_shift(v, room_r)
		var yield_limit := _yield_speed(v, p, shift)
		v.soft_brake = yield_limit < limit and limit > v.cur_speed - 0.2
		limit = minf(limit, yield_limit)
		sig_mode = 2
	else:
		v.yield_age = 0.0
		v.yield_near = false
		if v.merging:
			v.merging = v.lat > 0.12
			if sig_mode == 0:
				sig_mode = 1

	# Automatic amber turn signals when pulling right for siren or shifting left around cyclists!
	if sig_mode == 0:
		if shift > 0.28 and v.lat < shift - 0.05:
			sig_mode = 2
		elif shift < -0.18 and v.lat > shift + 0.05:
			sig_mode = 1
	v.signal_mode = sig_mode

	v.target_spd = maxf(limit, 0.0)
	if shift > 0.0:
		shift = minf(shift, maxf(room_r, 0.0))
	v.lat_target = clampf(shift, -0.65, v.max_right)
	if v.lat_target < v.lat:
		v.lat_target = maxf(v.lat_target, minf(v.lat, room_l))
	v.blocked = v.target_spd < 1.5 and v.target_spd < v.base_speed - 1.0

	# Gridlock release: after 8 s nose-to-nose with cross traffic, ignore *stationary* cross traffic briefly.
	if cross_stop and v.cur_speed < 0.15:
		v.jam_time += dt
		if v.jam_time > 8.0 + float(i % 5):
			v.jam_time = 0.0
			v.ghost_time = 4.0
	else:
		v.jam_time = 0.0


func _track_engine9(delta: float) -> void:
	_code3 = false
	if engine9_ref == null or not is_instance_valid(engine9_ref):
		return
	var e9 := engine9_ref
	var b := e9.global_transform.basis
	_e9_xz = Vector2(e9.global_position.x, e9.global_position.z)
	_e9_moving = absf(e9.speed_mps) > 0.6
	_e9_travel = Vector2(-b.z.x, -b.z.z).normalized() * (signf(e9.speed_mps) if _e9_moving else 1.0)
	var siren := e9.siren_audio.siren_mode if e9.siren_audio != null else 0
	_e9_alarm = e9.strobes_on or siren > 0
	# Starting the siren or climbing into the cab counts as setting off, even before the wheels turn.
	if _e9_moving or siren != _e9_siren_prev or (e9.is_driven and not _e9_driven_prev):
		_e9_still_t = 0.0
	else:
		_e9_still_t += delta
	_e9_siren_prev = siren
	_e9_driven_prev = e9.is_driven
	_code3 = _e9_alarm and (e9.is_driven or _e9_moving or siren > 0) and _e9_still_t < CODE3_IDLE_S


func is_code3_active() -> bool:
	## True while traffic is clearing a path for Engine 9.
	return _code3


func _react_to_engine9(v: AIVehicle, p: Vector2, f: Vector2, r: Vector2, limit_in: float, shift_in: float) -> Vector2:
	## Returns (speed limit, sideways shift) after accounting for Engine 9. Also starts or refreshes a Code 3 pull-over.
	var limit := limit_in
	var shift := shift_in
	var e9 := engine9_ref
	var rel := _e9_xz - p
	var dist := rel.length()
	if dist > YIELD_AHEAD_M + 20.0:
		return Vector2(limit, shift)
	var e_speed := absf(e9.speed_mps)
	var travel := _e9_travel
	var hd := f.dot(travel)
	var sn := sqrt(maxf(0.0, 1.0 - hd * hd))
	var ext_lat := 4.7 * sn + 1.29 * absf(hd)
	var ext_fwd := 4.7 * absf(hd) + 1.29 * sn
	var gap := rel.dot(f) - v.half_len - ext_fwd

	# Solid obstacle in our lane, parked or driving. (gap < -0.6 = it is beside us, so keep rolling past it.)
	if gap > -0.6 and absf(rel.dot(r)) < v.half_wid + ext_lat + 0.35:
		limit = minf(limit, _speed_for_gap(gap - 0.8, e_speed * maxf(hd, 0.0) if _e9_moving else 0.0))

	if absf(hd) < 0.7:
		limit = minf(limit, _hold_for_crossing(v, p, f, rel, e_speed))
	elif _code3:
		var ahead := -rel.dot(travel)                                  # of Engine 9
		v.yield_side = absf(rel.dot(Vector2(-travel.y, travel.x)))
		v.yield_near = hd > 0.0 and ahead > 0.0 and ahead < 35.0
		var from := -YIELD_RELEASE_M if v.yield_t > 0.0 else 0.0
		# Mid U-turn there is no right-hand curb to pull over to, so finish the turn first.
		if ahead > from and ahead < YIELD_AHEAD_M and v.yield_side < YIELD_LATERAL_M and v.path.vmax_at(v.s) > 6.0:
			v.yield_t = YIELD_MERGE_DELAY

	if _e9_alarm and not _code3 and dist < YIELD_RADIUS:
		# Strobes flashing on the parked rig (its default state): ease off, but don't freeze Chavez forever.
		limit = minf(limit, v.base_speed * 0.7)
	return Vector2(limit, shift)


func _hold_for_crossing(v: AIVehicle, p: Vector2, f: Vector2, rel: Vector2, e_speed: float) -> float:
	## Speed limit for a vehicle whose path crosses Engine 9's. The engine always goes first. At Code 3 traffic waits at
	## the stop line from CROSS_HOLD_M out; with the siren going it also holds short of the apron before the rig rolls.
	var siren_on := _e9_siren_prev > 0
	if not (_code3 or _e9_moving or (engine9_ref.is_driven and siren_on)):
		return INF
	var det := f.cross(_e9_travel)
	if absf(det) < 0.3:
		return INF
	var to_line := rel.cross(_e9_travel) / det      # along our heading to Engine 9's line of travel
	var to_cross := rel.cross(f) / det              # along Engine 9's line to our crossing point
	if to_line + v.half_len + 1.79 < 0.0 or to_cross < -(5.7 + v.half_wid):
		return INF     # we have crossed, or the rig has
	if _code3 and (_e9_moving or siren_on) and to_cross < CROSS_HOLD_M + 4.7:
		var junction := _junction_near(p + f * to_line, 15.0)
		if junction.is_finite():
			var line_gap := (Vector2(junction.x, junction.y) - p).dot(f) - junction.z - 1.8 - v.half_len
			if _can_stop_in(v, line_gap):
				return sqrt(2.0 * COMFORT_BRAKE * maxf(line_gap, 0.0))
	# No marked junction (the apron, a side street), or already past the stop line: stop short of the rig itself.
	if to_cross - 4.7 < e_speed * 4.0 + 8.0:
		var near_gap := to_line - v.half_len - 3.29
		if _can_stop_in(v, near_gap):
			return sqrt(2.0 * COMFORT_BRAKE * maxf(near_gap - 0.6, 0.0))
	return INF         # too late to stop short, or already in front of the bumper: clear out, don't park there


static func _can_stop_in(v: AIVehicle, gap: float) -> bool:
	## Full braking, allowing the nose up to 0.9 m over the line.
	return v.cur_speed * v.cur_speed < 17.0 * maxf(gap + 0.9, 0.0) or (gap > -1.2 and v.cur_speed < 1.0)


func _yield_shift(v: AIVehicle, room_r: float) -> float:
	## Sideways target of a pull-over: toward the curb as far as the road, the traffic alongside & anything parked allow.
	if v.cur_speed < 0.05 and v.lat > 0.05:
		return v.lat                      # stopped: stay put
	var want := minf(minf(YIELD_PULL_RIGHT, v.max_right), maxf(room_r, 0.0))
	for share: float in [1.0, 0.5]:
		if want * share <= v.lat + 0.05 or _curb_is_clear(v, want * share):
			return want * share
	return maxf(v.lat, 0.0)


func _yield_speed(v: AIVehicle, p: Vector2, shift: float) -> float:
	## Rolls slowly while steering to the curb, then stops. Never stops in a junction, and never right in front of
	## Engine 9 where there is no room to get out of its way.
	var box := _junction_near(p, 16.0)
	if box.is_finite() and Vector2(box.x, box.y).distance_to(p) < box.z + v.half_len + 0.5:
		return 5.0
	if v.yield_near and v.yield_side < v.half_wid + 1.35 and shift < 0.7 and v.cur_speed > 0.05:
		return v.base_speed * 0.5
	if v.lat > shift - 0.12 or v.yield_age > 9.0:
		return 0.0
	return clampf(v.base_speed * 0.4, 2.2, 4.5)


func _curb_is_clear(v: AIVehicle, lat: float) -> bool:
	## False when a parked car, pole, wall or person stands where the vehicle would pull over. AI traffic is handled by
	## the spacing rules instead.
	if _curb_box == null:
		_curb_box = BoxShape3D.new()
		_curb_query = PhysicsShapeQueryParameters3D.new()
		_curb_query.shape = _curb_box
		_curb_query.collision_mask = 2 | VEHICLE_LAYER | 16
	_curb_box.size = Vector3(v.half_wid * 2.0 + 0.2, 0.9, v.half_len * 2.0 + 6.0)
	var xf := v.body.transform
	_curb_query.transform = Transform3D(xf.basis, xf.origin + xf.basis * Vector3(lat - v.lat, 0.95, -3.0))
	for hit in get_world_3d().direct_space_state.intersect_shape(_curb_query, 8):
		var col := hit["collider"] as Node
		if col != null and col != engine9_ref and col.get_parent() != self:
			return false
	return true


func push_traffic_clear_of(pos: Vector3, radius_m: float) -> int:
	## Moves every AI vehicle within `radius_m` of `pos` along its own lane to the nearest free spot outside it, clear of
	## all other traffic, wrecks & Engine 9. Crashed vehicles stay where they are, as does one with nowhere to go.
	## Returns the number moved. Cheap to call repeatedly: once the area is clear it only measures distances.
	var center := Vector2(pos.x, pos.z)
	var moved := 0
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.crashed or v.path == null or not is_instance_valid(v.body) or _pos[i].distance_to(center) > radius_m + v.half_len:
			continue
		var s := _nearest_free_s(i, center, radius_m + v.half_len + 2.0)
		if s < 0.0:
			continue
		v.s = s
		v.clear_maneuver()
		v.cur_speed = v.base_speed * 0.6
		v.target_spd = v.base_speed
		v.bus_dwell = 0.0
		v.stop_sign_dwell = 0.0
		v.signal_mode = 0
		_place_vehicle(v, 0.0)
		_refresh_vehicle(i)
		moved += 1
	if moved > 0:
		for v in vehicles:
			v.near_expiry = -1
	return moved


func _nearest_free_s(i: int, center: Vector2, keep_out: float) -> float:
	var v := vehicles[i]
	for k in range(1, int(v.path.length / 8.0) + 1):
		for dir: float in [1.0, -1.0]:
			var s := v.path.wrap_s(v.s + dir * 4.0 * float(k))
			var p3 := v.path.pos_at(s)
			var p := Vector2(p3.x, p3.z)
			if p.distance_to(center) < keep_out or p.distance_to(_e9_xz) < v.half_len + 12.0:
				continue
			var free := true
			for j in range(vehicles.size()):
				if j != i and _pos[j].distance_to(p) < v.half_len + vehicles[j].half_len + 5.0:
					free = false
					break
			for w in wrecks:
				if free and is_instance_valid(w.body):
					var wp := w.body.transform.origin
					free = Vector2(wp.x, wp.z).distance_to(p) > v.half_len + w.half_len + 5.0
			if free:
				return s
	return -1.0


# --- Crashes (driven by VehicleCrashPhysics) --------------------------------------------------------------------

func _avoid_wrecks(v: AIVehicle, p: Vector2, f: Vector2, r: Vector2, limit_in: float) -> float:
	## Stop short of anything wrecked in our lane and roll past wrecks beside it at a crawl.
	var limit := limit_in
	for o in wrecks:
		if o == v or not is_instance_valid(o.body):
			continue
		var t := o.body.transform
		var rel := Vector2(t.origin.x, t.origin.z) - p
		if rel.length_squared() > 48.0 * 48.0:
			continue
		var hd := f.dot(Vector2(-t.basis.z.x, -t.basis.z.z).normalized())
		var sn := sqrt(maxf(0.0, 1.0 - hd * hd))
		var ext_lat := o.half_len * sn + o.half_wid * absf(hd)
		var ext_fwd := o.half_len * absf(hd) + o.half_wid * sn
		var along := rel.dot(f)
		var gap := along - v.half_len - ext_fwd
		if along <= 0.0 or gap < -1.5:
			continue
		var clear := absf(rel.dot(r)) - v.half_wid - ext_lat
		if clear < 0.3:
			limit = minf(limit, _speed_for_gap(gap - 1.5, 0.0))
		elif clear < 3.0 and gap < 16.0:
			limit = minf(limit, 4.5)
	return limit


func find_vehicle(body: Object) -> AIVehicle:
	## The AI vehicle or scene wreck that owns a physics body, or null.
	for v in vehicles:
		if v.body == body:
			return v
	for v in wrecks:
		if v.body == body:
			return v
	return null


func mark_crashed(v: AIVehicle) -> void:
	v.crashed = true
	v.yield_t = 0.0
	v.braking = false
	v.bus_dwell = 0.0
	v.signal_mode = 3
	if not wrecks.has(v):
		wrecks.append(v)


func recover_vehicle(v: AIVehicle, avoid: Vector3 = Vector3.INF) -> void:
	## Put a repaired (or cleared-away) vehicle back on its route, in a free slot as far as possible from `avoid`.
	wrecks.erase(v)
	v.crashed = false
	var best_s := v.s
	var best_score := -INF
	for k in range(48):
		var s := v.path.wrap_s(v.s + v.path.length * float(k) / 48.0)
		var p := v.path.pos_at(s)
		var near := INF
		for list: Array[AIVehicle] in [vehicles, wrecks]:
			for o in list:
				if o != v:
					near = minf(near, o.body.transform.origin.distance_to(p))
		if engine9_ref != null:
			near = minf(near, engine9_ref.position.distance_to(p))
		var score := minf(near, MIN_SPAWN_GAP) * 100.0
		if avoid.is_finite():
			score += minf(avoid.distance_to(p), CULL_DIST)
		if score > best_score:
			best_score = score
			best_s = s
	v.s = best_s
	v.clear_maneuver()
	v.turn_state = -1
	v.cur_speed = v.base_speed * 0.5
	v.target_spd = v.base_speed
	v.signal_mode = 0
	v.jam_time = 0.0
	v.ghost_time = 0.0
	v.stop_sign_dwell = 0.0
	v.tail_state = -1
	v.head_state = -1
	_place_vehicle(v, 0.0)
	_refresh_kinematics()


func create_wreck(model_paths: Array) -> AIVehicle:
	## A vehicle with no route, for scripted MVC scenes, using the first loaded model in model_paths.
	var spec: Array = []
	for path: String in model_paths:
		for s: Array in CAR_MODELS + [_bus_spec]:
			if spec.is_empty() and s[0] == path and _models.has(path):
				spec = s
	if spec.is_empty():
		for s: Array in CAR_MODELS:
			if spec.is_empty() and _models.has(s[0]):
				spec = s
	if spec.is_empty():
		return null
	var v := AIVehicle.new()
	_build_body(v, spec, "", "Wreck_%d" % (Time.get_ticks_usec() % 100000000))
	add_child(v.body)
	return v


func road_points_near(center: Vector3, radius: float) -> PackedVector3Array:
	## Lane points within `radius`. Their Y is the rendered road surface + 1 cm (see LanePath.drape).
	var out := PackedVector3Array()
	var seen: Dictionary = {}
	var paths: Array[LanePath] = []
	for info: Dictionary in _car_lanes:
		var lp: LanePath = info["path"]
		if lp != null and not seen.has(lp):
			seen[lp] = true
			paths.append(lp)
	for v in vehicles:
		if v.path != null and not seen.has(v.path):
			seen[v.path] = true
			paths.append(v.path)
	for lp in paths:
		var pts := lp.pts
		for i in range(0, pts.size(), 8):
			if Vector2(pts[i].x - center.x, pts[i].z - center.z).length() > radius + 24.0:
				continue
			for k in range(i, mini(i + 8, pts.size())):
				if Vector2(pts[k].x - center.x, pts[k].z - center.z).length() <= radius:
					out.append(pts[k])
	return out
