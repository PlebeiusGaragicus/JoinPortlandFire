class_name PortlandUtilityGridAndDownedLines
extends Node3D
## V16-P4A: Portland PGE overhead distribution (12.4 kV primary, secondary triplex, telecom, service drops) and
## downed-line hazards.
##
## Every wire is checked against the real poles and the rotated footprint of every building before it is built:
##   - feeders run pole to pole along one curb line (12-75 m, <= 4.5 m lateral) or square across a roadway (10-28 m);
##   - a feeder over a building clears its roof by >= 1.5 m, or the span is not built;
##   - a service drop ends on a weatherhead mast and spool insulators bolted to the nearest outside wall, never
##     passes through a building and never crosses a street at a slant.
## Each span is in a 16 m hash (`_wire_cells`), so falling trees can find, stretch and rip it.
##
## Usage (main.gd):
##     var util := PortlandUtilityGridAndDownedLines.new()
##     add_child(util)
##     util.setup(world_data, weather_ctrl, v5_inst)
##     util.check_falling_tree_wire_snag(base, tip, crown_radius, fall_progress, angular_vel)   # each physics tick of a fall
##     util.snap_powerline_near(fire_pos, "fire_heat")
##     util.shear_pole(pole_pos, travel_dir, speed_mps)                                         # a vehicle took the pole out
##     var hz: Dictionary = util.check_hazard_near(player_pos)
##     util.request_pge_deenergize()
##     util.verify_grid_integrity()                                                             # audit of what was built

signal downed_line_created(line_id: int, pos: Vector3, cause: String, energized: bool)
signal electrical_arc_ignition(pos: Vector3)
signal live_wire_shock_warning(pos: Vector3, severity: String)
signal line_deenergized(line_id: int, pos: Vector3)
signal wire_snagged(span_id: int, pos: Vector3)
signal wire_ripped(span_id: int, insulator_pos: Vector3)

const HARDWARE_KIT_PATH: String = "res://assets_v4/v15_utility_hardware_kit.glb"
const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"

# Attach heights above the foot of power_pole_pge.glb and v15_utility_hardware_kit.glb
const POLE_CROSSARM_Y: float = 10.55      # primary crossarm of the kit
const POLE_BUCKARM_Y: float = 11.08       # second crossarm where a feeder leaves a corner pole at 90 degrees
const INSULATOR_TOP_M: float = 0.26       # crossarm -> top of its pin insulators
const POLE_SECONDARY_Y: float = 9.43      # insulators on the lower arm of the pole model
const POLE_SECONDARY_BUCK_Y: float = 9.16 # spools on the pole itself, for the second direction of a corner pole
const POLE_DROP_RACK_Y: float = POLE_CROSSARM_Y - 1.10
const POLE_TELECOM_Y: float = 7.55        # lashed telephone / cable
const POLE_FIBER_Y: float = 7.15
const POLE_TELECOM_DROP_Y: float = 7.40
const POLE_TRANSFORMER_Y: float = 8.90
const POLE_RADIUS_M: float = 0.14

const SPAN_MIN_M: float = 12.0
const SPAN_MAX_M: float = 75.0
const SPAN_LATERAL_M: float = 4.5
const ALIGNED_MAX_DEG: float = 25.0       # span to street axis
const SQUARE_MIN_DEG: float = 75.0
const CROSS_MIN_M: float = 10.0
const CROSS_MAX_M: float = 28.0
const ROOF_CLEAR_M: float = 1.5
const SPAN_SAG_HV: float = 0.42
const SPAN_SAG_SECONDARY: float = 0.54
const SPAN_SAG_TELECOM: float = 0.68

const DROP_MAX_M: float = 38.0
const DROP_MIN_M: float = 2.0
const DROP_ALONG_MAX_M: float = 24.0      # half the distance between poles: a house further along hangs on the next one
const DROP_MIN_H_M: float = 3.2
const DROP_MAX_H_M: float = 7.5
const DROP_SQUARE_MIN_DEG: float = 69.0    # drop to centreline, where it crosses a street
const DROP_SLANT_MAX_M: float = 19.5
const DROP_ROAD_LATERAL_M: float = 4.5    # past this, on the roadway side, a drop is over the street
const DROP_MIN_AREA_M2: float = 34.0      # sheds and garages have no service of their own
const WALL_GAP_M: float = 0.07            # wall face -> wire clamp
const WALL_EDGE_M: float = 0.35

const TRANSFORMER_EVERY: int = 4
# Godot measures visibility ranges to the centre of a node's AABB, so each limit adds half the chunk's diagonal
# Chunk size and visibility_range_end by category. A range is measured to the middle of the chunk, so what is small on screen
# sits in small chunks: everything stays drawn out to at least (cull - chunk * 0.71) from the camera.
# The wooden poles themselves are MM_PGE_PowerPoles in multimesh_world.gd.
const WIRE_CHUNK_M: float = 160.0         # feeders
const WIRE_CULL_M: float = 240.0
const DROP_CHUNK_M: float = 96.0          # service drops
const DROP_CULL_M: float = 130.0
const HW_CHUNK_M: float = 128.0           # transformers, crossarms, telecom splices
const HW_CULL_M: float = 185.0
const SMALL_HW_CHUNK_M: float = 96.0      # weatherheads, spool insulators
const SMALL_HW_CULL_M: float = 130.0
const SMALL_HW: Array[String] = ["Weatherheads", "SpoolInsulators"]
const DOWNED_CULL_M: float = 290.0        # a live wire on the ground is a hazard, and there are never more than MAX_DOWNED
const POLE_CELL_M: float = 48.0
const BLDG_CELL_M: float = 32.0
const WIRE_CELL_M: float = 16.0
const LANE_CELL_M: float = 48.0
const POLE_TO_CENTRE_M: float = 5.5
const LANE_HALF_M: float = 46.0           # each pole vouches for its street this far either way

const HV_PHASE_DX: Array[float] = [-0.85, 0.0, 0.85]
const SEC_PHASE_DX: Array[float] = [-0.68, 0.68]
const SEC_BUCK_DX: Array[float] = [-0.20, 0.20]
## No wire over the Station 9 apron
const STATION9_CLEAR := Rect2(-46.5, -20.0, 64.0, 38.0)

const HAZARD_ZONE_10M: float = 10.0
const HAZARD_ELECTROCUTION_M: float = 3.5  # step potential around a 12.4 kV conductor on the ground
const HAZARD_SECONDARY_M: float = 1.2      # and around a 120/240 V one
const HAZARD_WATER_STREAM_M: float = 2.5
const HAZARD_HUM_M: float = 5.0

const ARC_ACTIVE_MIN_S: float = 0.18
const ARC_ACTIVE_MAX_S: float = 0.85
const ARC_REST_MIN_S: float = 2.5
const ARC_REST_MAX_S: float = 9.0

const RADIANT_SNAP_KW: float = 18.0
const RADIANT_SNAP_DWELL_S: float = 3.0
const TREE_SNAP_RADIUS_M: float = 24.0
const POLE_STRUCK_RADIUS_M: float = 2.6
const SNAP_SEARCH_RADIUS_M: float = 45.0

const SNAG_PROGRESS_MIN: float = 0.05
const SNAG_PROGRESS_MAX: float = 0.98
const SNAP_STRETCH_M: float = 0.85         # elongation at which the tie wire lets go of the insulator
const TRUNK_RADIUS_M: float = 0.35
const TREE_MASS_KG: float = 950.0          # WorldDestructionAndFire.TREE_KG
## Momentum (kg m/s) of the trunk at the wire that breaks it, by tier: primary, secondary, telecom, service drop
const TENSILE_LIMIT: Array[float] = [9800.0, 8200.0, 7200.0, 4200.0]
const TIER_HALF_WIDTH: Array[float] = [0.85, 0.68, 0.05, 0.05]
const SNAG_FORGET_S: float = 0.5

const LIGHT_POOL_SIZE: int = 2
const MAX_DOWNED: int = 32
const MAX_SHEAR_ROPES: int = 12            # wires that whip down from one sheared pole; the rest just leave the air
const SHEAR_FIND_M: float = 1.2
const MAX_FX: int = 10
const ROPE_NODES: int = 16
const ROPE_SETTLE_S: float = 4.5
const SAMPLE_RATE: int = 22050

enum ArcMode { SILENT_LIVE, INTERMITTENT_ARC }
enum Tier { PRIMARY, SECONDARY, TELECOM, DROP }


var stats: Dictionary = {}
## The baked powerlines_fma9_v8.glb and PortlandMicroLandscaping's drops cover the same streets with unchecked wires that
## cannot be torn down. setup() hides them; set this to false before setup() to keep them.
var hide_legacy_wires: bool = true

var _wd: WorldData
var _wx: WeatherLightingController
var _rng := RandomNumberGenerator.new()
var _headless_mode: bool = false
var _tick_enabled: bool = true

# Poles, one entry each
var _pole_pos := PackedVector3Array()
var _pole_yaw := PackedFloat32Array()
var _pole_axis := PackedVector2Array()       # unit street direction in (x, z)
var _pole_road := PackedFloat32Array()       # +1 / -1: the side of the crossarm axis the roadway is on
var _pole_bad := PackedByteArray()           # inside a building or on the Station 9 apron: carries no wire
var _pole_corner := PackedByteArray()        # feeders leave it in two directions
var _pole_grid: Dictionary = {}

# Buildings near the poles, one entry each
var _b_mid := PackedVector2Array()
var _b_half := PackedVector2Array()
var _b_cs := PackedVector2Array()            # cos, sin of the yaw
var _b_base := PackedFloat32Array()
var _b_eave := PackedFloat32Array()
var _b_top := PackedFloat32Array()           # highest wall or roof height on record
var _b_peak := PackedFloat32Array()          # ridge, or its upper bound where the record has none
var _b_stamp := PackedInt32Array()
var _b_mark: int = 0
var _bldg_grid: Dictionary = {}

var _lane_grid: Dictionary = {}              # Vector2i -> Array of street centreline pieces [a, b]

var _wire_spans: Array[WireSpan] = []
var _wire_cells: Dictionary = {}             # Vector2i -> PackedInt32Array of span ids
var _chunks: Dictionary = {}                 # Vector3i(x, z, 1 for service drops) -> WireChunk
var _mast_xf: Array[Transform3D] = []
var _spool_xf: Array[Transform3D] = []

var _hw_root: Node3D
var _wire_root: Node3D
var _wire_mat: StandardMaterial3D
var _wire_mat_hv: StandardMaterial3D
var _legacy_hidden: Array[Node3D] = []

var _tension: Dictionary = {}                # span id -> Tension
var _sweeps: Array[Dictionary] = []          # last pose of each falling tree
var _downed: Array[DownedLine] = []
var _next_line_id: int = 1
var _pole_down: Dictionary = {}              # pole index -> true once a vehicle has sheared it
var _hw_sets: Array[Dictionary] = []         # {"cell", "size", "mm", "list", "centre"}: every batch of pole hardware, so one pole's can be taken off
var _hw_hidden: Array[Array] = []            # [MultiMesh, instance, its transform] of the hardware that fell with a pole
var _oil_slicks: Array[MeshInstance3D] = []
var _active_arcs: int = 0
var _fx: Array[Dictionary] = []              # {"node", "left"}
var _radiant_dwell: Dictionary = {}
var _player: PlayerController = null
var _hazard_t: float = 0.0
var _warn_t: float = 0.0

var _voices: Array[AudioStreamPlayer3D] = []
var _voice_i: int = 0
var _wavs: Dictionary = {}
var _bake_task: int = -1


## One bundle of parallel conductors between two attachments.
class WireSpan:
    extends RefCounted
    var id: int
    var p0: Vector3                  # centre of the bundle at pole_a
    var p1: Vector3                  # at pole_b, or on the wall
    var sag: float
    var tier: int
    var is_primary: bool
    var is_drop: bool
    var pole_a: int
    var pole_b: int = -1             # -1 for a service drop
    var bldg: int = -1
    var square: bool = false         # crosses the roadway at 90 degrees
    var intact: bool = true
    var downed_id: int = 0
    var cond := PackedVector3Array() # start, end of each conductor
    var spool: int = -1              # first of its insulators in _spool_xf
    var mesh_ref: WireChunk
    var vert_start: int = 0
    var vert_count: int = 0

    func at(t: float) -> Vector3:
        return p0.lerp(p1, t) - Vector3(0.0, 4.0 * sag * t * (1.0 - t), 0.0)


class WireChunk:
    extends RefCounted
    var origin: Vector3
    var verts := PackedVector3Array()    # as built
    var live := PackedVector3Array()     # as drawn: a span that is down is folded into one point
    var norms := PackedVector3Array()
    var cols := PackedColorArray()
    var idx := PackedInt32Array()
    var node: MeshInstance3D

    func commit() -> void:
        var am := node.mesh as ArrayMesh
        am.clear_surfaces()
        var arr: Array = []
        arr.resize(Mesh.ARRAY_MAX)
        arr[Mesh.ARRAY_VERTEX] = live
        arr[Mesh.ARRAY_NORMAL] = norms
        arr[Mesh.ARRAY_COLOR] = cols
        arr[Mesh.ARRAY_INDEX] = idx
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)


## A wire being dragged down by a tree.
class Tension:
    extends RefCounted
    var span: WireSpan
    var wire_t: float                # where on the wire the tree caught it
    var trunk_t: float               # and where on the trunk
    var offset: Vector3
    var rest: Vector3                # the caught point before it was touched
    var tree_base: Vector3
    var point: Vector3
    var pull: float = 0.0
    var stretch: float = 0.0
    var idle: float = 0.0
    var node: MeshInstance3D


class DownedLine:
    extends RefCounted
    var id: int
    var pos: Vector3                 # where the end lies on the ground
    var pole_pos: Vector3            # foot of the pole, or of the wall, it hangs from
    var anchor: Vector3
    var span_idx: int = -1
    var partner: int = 0             # the other end of the same break
    var cause: String
    var energized: bool
    var is_primary: bool
    var lethal_r: float
    var arc_mode: int
    var arc_active: bool = false
    var arc_timer: float = INF
    var arc_count: int = 0
    var mesh_node: MeshInstance3D
    var light: OmniLight3D
    var arc_fx_root: Node3D
    var scorch: MeshInstance3D
    var glow: MeshInstance3D
    var heat: float = 0.0
    var sizzle: AudioStreamPlayer3D
    # Rope
    var pts := PackedVector3Array()
    var prev := PackedVector3Array()
    var floor_y := PackedFloat32Array()
    var seg: float = 0.0
    var age: float = 0.0
    var still: bool = false
    var whip: Vector3
    var spread: Vector3              # half the distance between the outer conductors at the anchor
    var wires: int = 1


# ============================================================================
# SETUP
# ============================================================================

func setup(wd: WorldData, wx: WeatherLightingController = null, instances_data: Dictionary = {}) -> void:
    var t0_ms: int = Time.get_ticks_msec()
    _wd = wd
    _wx = wx
    _headless_mode = DisplayServer.get_name() == "headless"
    _rng.seed = 0x9CE4F23A
    for k: String in ["feeders_built", "feeders_rejected_pierce", "feeders_rejected_oblique", "drops_built", "drops_rejected_pierce",
            "drops_rejected_oblique", "wires_snagged", "wires_ripped", "active_downed_wires"]:
        stats[k] = 0

    var inst: Dictionary = instances_data
    if inst.is_empty() or not inst.has("power_poles"):
        inst = _load_instances()
    _index_poles(inst)
    _index_buildings(inst)
    _index_lanes()
    _find_road_sides()
    _build_materials()
    _wire_root = Node3D.new()
    _wire_root.name = "UtilityWires"
    add_child(_wire_root)
    _hw_root = Node3D.new()
    _hw_root.name = "UtilityHardware"
    add_child(_hw_root)
    var buck_arms: Dictionary = {}
    _build_feeders(buck_arms)
    _build_service_drops()
    for key: Vector3i in _chunks:
        _install_chunk(key, _chunks[key])
    _build_hardware(buck_arms)
    _build_audio()
    if hide_legacy_wires:
        _hide_legacy_wires()

    stats["poles"] = _pole_pos.size()
    stats["hv_spans"] = _count_spans(Tier.PRIMARY)
    stats["secondary_spans"] = _count_spans(Tier.SECONDARY)
    stats["telecom_spans"] = _count_spans(Tier.TELECOM)
    stats["house_drops"] = stats["drops_built"]
    stats["setup_ms"] = Time.get_ticks_msec() - t0_ms
    print("  PortlandUtilityGridAndDownedLines: %d poles | %d feeder spans (%d square crossings; %d rejected at buildings, %d oblique) | %d service drops (%d rejected at buildings, %d oblique) | %d transformers | %d crossarms | %d weatherheads | %d legacy wire meshes hidden | %d ms" % [
        stats["poles"], stats["feeders_built"], stats["square_crossings"], stats["feeders_rejected_pierce"], stats["feeders_rejected_oblique"],
        stats["drops_built"], stats["drops_rejected_pierce"], stats["drops_rejected_oblique"], stats["transformers"], stats["crossarms"],
        stats["weatherheads"], _legacy_hidden.size(), stats["setup_ms"]])


func _load_instances() -> Dictionary:
    var f := FileAccess.open(INSTANCES_PATH, FileAccess.READ)
    if f == null:
        return {}
    var text := f.get_as_text()
    f.close()
    var parsed: Variant = JSON.parse_string(text)
    if typeof(parsed) != TYPE_DICTIONARY:
        return {}
    return parsed


static func _cell(x: float, z: float, size: float) -> Vector2i:
    return Vector2i(floori(x / size), floori(z / size))


func _index_poles(inst: Dictionary) -> void:
    for p: Variant in inst.get("power_poles", []):
        if typeof(p) != TYPE_ARRAY or (p as Array).size() < 3:
            continue
        var at := Vector3(float(p[0]), float(p[1]), float(p[2]))
        var yaw: float = float(p[3]) if (p as Array).size() >= 4 else 0.0
        var key := _cell(at.x, at.z, POLE_CELL_M)
        if not _pole_grid.has(key):
            _pole_grid[key] = []
        (_pole_grid[key] as Array).append(_pole_pos.size())
        _pole_pos.append(at)
        _pole_yaw.append(yaw)
        _pole_axis.append(Vector2(-sin(yaw), -cos(yaw)))
    _pole_road.resize(_pole_pos.size())
    _pole_bad.resize(_pole_pos.size())
    _pole_corner.resize(_pole_pos.size())


func _poles_near(x: float, z: float, r: float) -> Array[int]:
    var out: Array[int] = []
    var a := _cell(x - r, z - r, POLE_CELL_M)
    var b := _cell(x + r, z + r, POLE_CELL_M)
    for gx in range(a.x, b.x + 1):
        for gz in range(a.y, b.y + 1):
            out.append_array(_pole_grid.get(Vector2i(gx, gz), []))
    return out


## building_obbs: [x, z, length, width, yaw, ground - 0.5, eave + part of the roof]. walkin_colliders: [..., ground, eave, ridge].
## Lengths are full, not half, and the local axes are u = (cos, -sin), v = (sin, cos) in (x, z), as in CollisionStreamer.
func _index_buildings(inst: Dictionary) -> void:
    var lo := Vector2(INF, INF)
    var hi := Vector2(-INF, -INF)
    for p in _pole_pos:
        lo = lo.min(Vector2(p.x, p.z))
        hi = hi.max(Vector2(p.x, p.z))
    lo -= Vector2.ONE * 60.0
    hi += Vector2.ONE * 60.0
    for key: String in ["building_obbs", "walkin_colliders"]:
        var walkin := key == "walkin_colliders"
        for b: Variant in inst.get(key, []):
            if typeof(b) != TYPE_ARRAY or (b as Array).size() < (8 if walkin else 7):
                continue
            var mid := Vector2(float(b[0]), float(b[1]))
            var half := Vector2(float(b[2]), float(b[3])) * 0.5
            var reach := half.length()
            if mid.x + reach < lo.x or mid.y + reach < lo.y or mid.x - reach > hi.x or mid.y - reach > hi.y:
                continue
            var c := cos(float(b[4]))
            var s := sin(float(b[4]))
            var id := _b_mid.size()
            _b_mid.append(mid)
            _b_half.append(half)
            _b_cs.append(Vector2(c, s))
            if walkin:
                _b_base.append(float(b[5]))
                _b_eave.append(float(b[6]))
                _b_top.append(float(b[7]))
                _b_peak.append(float(b[7]))
            else:
                # The world builder stores eave + 0.6 for flat roofs and eave + 0.45 x rise (1.35-3.6 m) for pitched ones
                _b_base.append(float(b[5]) + 0.5)
                _b_eave.append(float(b[6]) - 1.0)
                _b_top.append(float(b[6]))
                _b_peak.append(float(b[6]) + 2.0)
            var ex := absf(half.x * c) + absf(half.y * s)
            var ez := absf(half.x * s) + absf(half.y * c)
            var g0 := _cell(mid.x - ex, mid.y - ez, BLDG_CELL_M)
            var g1 := _cell(mid.x + ex, mid.y + ez, BLDG_CELL_M)
            for gx in range(g0.x, g1.x + 1):
                for gz in range(g0.y, g1.y + 1):
                    var k := Vector2i(gx, gz)
                    if not _bldg_grid.has(k):
                        _bldg_grid[k] = []
                    (_bldg_grid[k] as Array).append(id)
    _b_stamp.resize(_b_mid.size())


func _bldgs_near_segment(a: Vector2, b: Vector2, grow: float) -> Array[int]:
    var out: Array[int] = []
    _b_mark += 1
    var g0 := _cell(minf(a.x, b.x) - grow, minf(a.y, b.y) - grow, BLDG_CELL_M)
    var g1 := _cell(maxf(a.x, b.x) + grow, maxf(a.y, b.y) + grow, BLDG_CELL_M)
    for gx in range(g0.x, g1.x + 1):
        for gz in range(g0.y, g1.y + 1):
            for id: int in _bldg_grid.get(Vector2i(gx, gz), []):
                if _b_stamp[id] != _b_mark:
                    _b_stamp[id] = _b_mark
                    out.append(id)
    return out


func _to_local_2d(id: int, p: Vector2) -> Vector2:
    var d := p - _b_mid[id]
    var cs := _b_cs[id]
    return Vector2(d.x * cs.x - d.y * cs.y, d.x * cs.y + d.y * cs.x)


func _to_world_2d(id: int, l: Vector2) -> Vector2:
    var cs := _b_cs[id]
    return _b_mid[id] + Vector2(l.x * cs.x + l.y * cs.y, -l.x * cs.y + l.y * cs.x)


## The part of a -> b inside the building's footprint grown by `grow`, as (t0, t1). t0 > t1 when it misses.
func _clip(id: int, a: Vector2, b: Vector2, grow: float) -> Vector2:
    var p := _to_local_2d(id, a)
    var d := _to_local_2d(id, b) - p
    var h := _b_half[id] + Vector2(grow, grow)
    var t0 := 0.0
    var t1 := 1.0
    if absf(d.x) < 1e-6:
        if absf(p.x) >= h.x:
            return Vector2(1.0, 0.0)
    else:
        var u := (-h.x - p.x) / d.x
        var v := (h.x - p.x) / d.x
        t0 = maxf(t0, minf(u, v))
        t1 = minf(t1, maxf(u, v))
    if absf(d.y) < 1e-6:
        if absf(p.y) >= h.y:
            return Vector2(1.0, 0.0)
    else:
        var u := (-h.y - p.y) / d.y
        var v := (h.y - p.y) / d.y
        t0 = maxf(t0, minf(u, v))
        t1 = minf(t1, maxf(u, v))
    return Vector2(t0, t1)


## Centrelines of the through streets.
func _index_lanes() -> void:
    if _wd == null:
        return
    for lane: Dictionary in _wd.traffic_lanes:
        var pts: Array = lane.get("pts", [])
        for i in range(pts.size() - 1):
            _add_lane(Vector2(float(pts[i][0]), float(pts[i][1])), Vector2(float(pts[i + 1][0]), float(pts[i + 1][1])))


## The pole builder sets every pole on the left curb of its street, except the Chavez run at the head of the list, which is on the
## right. That gives the roadway's side, and so the centreline of every street that has poles, including the many that
## traffic_lanes leaves out.
func _find_road_sides() -> void:
    var chavez := 0
    while chavez + 1 < _pole_pos.size() and _pole_pos[chavez].distance_to(_pole_pos[chavez + 1]) < 110.0 \
            and absf(_pole_yaw[chavez + 1]) < 0.4:
        chavez += 1
    for i in range(_pole_pos.size()):
        var at := Vector2(_pole_pos[i].x, _pole_pos[i].z)
        var axis := _pole_axis[i]
        _pole_road[i] = -1.0 if i <= chavez else 1.0
        var centre := at + Vector2(-axis.y, axis.x) * _pole_road[i] * (POLE_TO_CENTRE_M if i > chavez else 8.15)
        _add_lane(centre - axis * LANE_HALF_M, centre + axis * LANE_HALF_M)
        if STATION9_CLEAR.has_point(at):
            _pole_bad[i] = 1
            continue
        for id in _bldgs_near_segment(at, at, 0.1):
            if _clip(id, at, at, 0.05).x <= 0.0:
                _pole_bad[i] = 1


func _add_lane(a: Vector2, b: Vector2) -> void:
    var g0 := _cell(minf(a.x, b.x), minf(a.y, b.y), LANE_CELL_M)
    var g1 := _cell(maxf(a.x, b.x), maxf(a.y, b.y), LANE_CELL_M)
    for gx in range(g0.x, g1.x + 1):
        for gz in range(g0.y, g1.y + 1):
            var k := Vector2i(gx, gz)
            if not _lane_grid.has(k):
                _lane_grid[k] = []
            (_lane_grid[k] as Array).append([a, b])


func _build_materials() -> void:
    _wire_mat = StandardMaterial3D.new()
    _wire_mat.vertex_color_use_as_albedo = true
    _wire_mat.vertex_color_is_srgb = true
    _wire_mat.roughness = 0.68
    _wire_mat.metallic = 0.10
    _wire_mat_hv = StandardMaterial3D.new()
    _wire_mat_hv.albedo_color = Color(0.050, 0.055, 0.060)
    _wire_mat_hv.roughness = 0.62
    _wire_mat_hv.metallic = 0.18


# ---------------------------------------------------------------------------
# FEEDERS
# ---------------------------------------------------------------------------

## Angle between two directions as undirected lines, 0..90 degrees.
static func _line_angle(a: Vector2, b: Vector2) -> float:
    return rad_to_deg(acos(clampf(absf(a.normalized().dot(b.normalized())), 0.0, 1.0)))


static func _crosses_rect(a: Vector2, b: Vector2, r: Rect2) -> bool:
    if r.has_point(a) or r.has_point(b):
        return true
    var c: Array[Vector2] = [r.position, Vector2(r.end.x, r.position.y), r.end, Vector2(r.position.x, r.end.y)]
    for k in range(4):
        if Geometry2D.segment_intersects_segment(a, b, c[k], c[(k + 1) % 4]) != null:
            return true
    return false


func _build_feeders(buck_arms: Dictionary) -> void:
    var done: Dictionary = {}
    var crossings := 0
    for i in range(_pole_pos.size()):
        if _pole_bad[i]:
            continue
        var a := Vector2(_pole_pos[i].x, _pole_pos[i].z)
        var axis := _pole_axis[i]
        var arm := Vector2(-axis.y, axis.x) * _pole_road[i]
        # The next pole up the street, the next one down it, and the one straight across
        var best: Array[int] = [-1, -1, -1]
        var best_d: Array[float] = [INF, INF, INF]
        for j in _poles_near(a.x, a.y, SPAN_MAX_M):
            if j == i or _pole_bad[j]:
                continue
            var d := Vector2(_pole_pos[j].x, _pole_pos[j].z) - a
            var span := d.length()
            if span < CROSS_MIN_M or span > SPAN_MAX_M:
                continue
            var ang_i := _line_angle(d, axis)
            var ang_j := _line_angle(d, _pole_axis[j])
            var slot := -1
            if span >= SPAN_MIN_M and ang_i <= ALIGNED_MAX_DEG and absf(d.cross(axis)) <= SPAN_LATERAL_M:
                if ang_j > ALIGNED_MAX_DEG and ang_j < SQUARE_MIN_DEG:
                    stats["feeders_rejected_oblique"] += 1
                    continue
                slot = 0 if d.dot(axis) > 0.0 else 1
            elif span <= CROSS_MAX_M and ang_i >= SQUARE_MIN_DEG and ang_j >= SQUARE_MIN_DEG and d.dot(arm) > 0.0:
                var back := _pole_axis[j]
                if (-d).dot(Vector2(-back.y, back.x) * _pole_road[j]) > 0.0:
                    slot = 2
            if slot >= 0 and span < best_d[slot]:
                best_d[slot] = span
                best[slot] = j
        for slot in range(3):
            var j := best[slot]
            if j < 0:
                continue
            var key := Vector2i(mini(i, j), maxi(i, j))
            if done.has(key):
                continue
            done[key] = true
            if _crosses_rect(a, Vector2(_pole_pos[j].x, _pole_pos[j].z), STATION9_CLEAR):
                continue
            var bundle := _string_feeder(i, j)
            if not _feeder_clears_buildings(bundle):
                stats["feeders_rejected_pierce"] += 1
                continue
            for s in bundle:
                s.square = slot == 2
                _add_span(s)
            crossings += 1 if slot == 2 else 0
            stats["feeders_built"] += 1
            for end: int in [i, j]:
                if not _on_main_arm(end, i, j):
                    buck_arms[end] = true
    stats["square_crossings"] = crossings
    for end: int in buck_arms:
        _pole_corner[end] = 1


## Whether the span i-j runs along the street pole `at` belongs to, so that its crossarm carries it.
func _on_main_arm(at: int, i: int, j: int) -> bool:
    var d := _pole_pos[j] - _pole_pos[i]
    return _line_angle(Vector2(d.x, d.z), _pole_axis[at]) < 45.0


## The three tiers of a span, each conductor tied to an insulator of the poles at both ends.
func _string_feeder(i: int, j: int) -> Array[WireSpan]:
    var d := _pole_pos[j] - _pole_pos[i]
    var side := Vector3(-d.z, 0.0, d.x).normalized()
    var ends: Array[int] = [i, j]
    var arms: Array[Vector3] = []
    var fore: Array[Vector3] = []
    var main: Array[bool] = []
    for e in ends:
        var ax := Vector3(_pole_axis[e].x, 0.0, _pole_axis[e].y)
        var on_main := _on_main_arm(e, i, j)
        var arm := Vector3(-ax.z, 0.0, ax.x) if on_main else ax
        arms.append(arm if arm.dot(side) >= 0.0 else -arm)
        fore.append(ax * 0.13 if on_main else Vector3.ZERO)
        main.append(on_main)
    var out: Array[WireSpan] = []
    for tier: int in [Tier.PRIMARY, Tier.SECONDARY, Tier.TELECOM]:
        var s := WireSpan.new()
        s.tier = tier
        s.is_primary = tier == Tier.PRIMARY
        s.pole_a = i
        s.pole_b = j
        match tier:
            Tier.PRIMARY:
                s.sag = SPAN_SAG_HV
                for dx in HV_PHASE_DX:
                    for e in range(2):
                        var y := (POLE_CROSSARM_Y if main[e] else POLE_BUCKARM_Y) + INSULATOR_TOP_M
                        s.cond.append(_pole_pos[ends[e]] + Vector3(0.0, y, 0.0) + arms[e] * dx)
            Tier.SECONDARY:
                s.sag = SPAN_SAG_SECONDARY
                for k in range(2):
                    for e in range(2):
                        if main[e]:
                            s.cond.append(_pole_pos[ends[e]] + Vector3(0.0, POLE_SECONDARY_Y, 0.0) + arms[e] * SEC_PHASE_DX[k] + fore[e])
                        else:
                            s.cond.append(_pole_pos[ends[e]] + Vector3(0.0, POLE_SECONDARY_BUCK_Y, 0.0) + arms[e] * SEC_BUCK_DX[k])
            Tier.TELECOM:
                s.sag = SPAN_SAG_TELECOM
                for y: float in [POLE_TELECOM_Y, POLE_FIBER_Y]:
                    for e in range(2):
                        s.cond.append(_pole_pos[ends[e]] + Vector3(0.0, y, 0.0))
        var n := s.cond.size() / 2
        for k in range(n):
            s.p0 += s.cond[k * 2] / n
            s.p1 += s.cond[k * 2 + 1] / n
        out.append(s)
    return out


func _feeder_clears_buildings(bundle: Array[WireSpan]) -> bool:
    var a := Vector2(bundle[0].p0.x, bundle[0].p0.z)
    var b := Vector2(bundle[0].p1.x, bundle[0].p1.z)
    for id in _bldgs_near_segment(a, b, 1.2):
        var near := _clip(id, a, b, 1.2)
        if near.x > near.y:
            continue
        for s in bundle:
            for k in range(0, s.cond.size(), 2):
                var p := s.cond[k]
                var q := s.cond[k + 1]
                var hit := _clip(id, Vector2(p.x, p.z), Vector2(q.x, q.z), 0.05)
                if hit.x <= hit.y and _lowest(p, q, s.sag, hit.x, hit.y) < _b_peak[id] + ROOF_CLEAR_M:
                    return false
    return true


## Lowest point of a sagging conductor between t0 and t1.
static func _lowest(p: Vector3, q: Vector3, sag: float, t0: float, t1: float) -> float:
    var t := clampf(0.5 - (q.y - p.y) / maxf(8.0 * sag, 1e-4), t0, t1)
    return lerpf(p.y, q.y, t) - 4.0 * sag * t * (1.0 - t)


func _add_span(s: WireSpan) -> void:
    s.id = _wire_spans.size()
    _wire_spans.append(s)
    var mid := (s.p0 + s.p1) * 0.5
    var size := DROP_CHUNK_M if s.is_drop else WIRE_CHUNK_M
    var cell := _cell(mid.x, mid.z, size)
    var key := Vector3i(cell.x, cell.y, 1 if s.is_drop else 0)
    if not _chunks.has(key):
        var fresh := WireChunk.new()
        fresh.origin = Vector3((cell.x + 0.5) * size, mid.y, (cell.y + 0.5) * size)
        _chunks[key] = fresh
    var chunk: WireChunk = _chunks[key]
    s.mesh_ref = chunk
    s.vert_start = chunk.verts.size()
    var radius: float = [0.018, 0.020, 0.023, 0.017][s.tier]
    var tint: Color = [Color(0.19, 0.20, 0.21), Color(0.25, 0.26, 0.27), Color(0.17, 0.175, 0.18), Color(0.20, 0.205, 0.21)][s.tier]
    for k in range(0, s.cond.size(), 2):
        _emit_catenary(chunk, s.cond[k], s.cond[k + 1], s.sag, radius, tint)
    s.vert_count = chunk.verts.size() - s.vert_start
    var steps := maxi(1, ceili(s.p0.distance_to(s.p1) / 4.0))
    var last := Vector2i(2147483647, 0)
    for k in range(steps + 1):
        var p := s.p0.lerp(s.p1, float(k) / steps)
        var c := _cell(p.x, p.z, WIRE_CELL_M)
        if c == last:
            continue
        last = c
        if not _wire_cells.has(c):
            _wire_cells[c] = PackedInt32Array()
        var ids: PackedInt32Array = _wire_cells[c]
        ids.append(s.id)
        _wire_cells[c] = ids


## Five straight pieces of a three-sided tube.
static func _emit_catenary(chunk: WireChunk, p0: Vector3, p1: Vector3, sag: float, radius: float, tint: Color) -> void:
    var side := Vector3(p0.z - p1.z, 0.0, p1.x - p0.x).normalized()
    var r1 := side * 0.866 - Vector3.UP * 0.5
    var r2 := side * -0.866 - Vector3.UP * 0.5
    var v := chunk.verts.size()
    for i in range(6):
        var t := i * 0.2
        var c := p0.lerp(p1, t) - Vector3(0.0, 4.0 * sag * t * (1.0 - t), 0.0) - chunk.origin
        chunk.verts.append_array([c + Vector3.UP * radius, c + r1 * radius, c + r2 * radius])
        chunk.norms.append_array([Vector3.UP, r1, r2])
        chunk.cols.append_array([tint, tint, tint])
    for i in range(5):
        chunk.idx.append_array([v, v + 3, v + 4, v, v + 4, v + 1, v + 1, v + 4, v + 5, v + 1, v + 5, v + 2, v + 2, v + 5, v + 3, v + 2, v + 3, v])
        v += 3


func _install_chunk(key: Vector3i, chunk: WireChunk) -> void:
    chunk.live = chunk.verts.duplicate()
    chunk.node = MeshInstance3D.new()
    chunk.node.name = "%s_%d_%d" % ["Drops" if key.z == 1 else "Wires", key.x, key.y]
    chunk.node.mesh = ArrayMesh.new()
    chunk.node.material_override = _wire_mat
    chunk.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    chunk.node.visibility_range_end = DROP_CULL_M if key.z == 1 else WIRE_CULL_M
    chunk.node.visibility_range_end_margin = 12.0 if key.z == 1 else 20.0
    chunk.node.position = chunk.origin
    chunk.commit()
    _wire_root.add_child(chunk.node)


func _show_span(s: WireSpan, shown: bool) -> void:
    var chunk := s.mesh_ref
    for v in range(s.vert_start, s.vert_start + s.vert_count):
        chunk.live[v] = chunk.verts[v if shown else s.vert_start]
    chunk.commit()


func _count_spans(tier: int) -> int:
    var n := 0
    for s in _wire_spans:
        n += 1 if s.tier == tier else 0
    return n


# ---------------------------------------------------------------------------
# SERVICE DROPS
# ---------------------------------------------------------------------------

func _build_service_drops() -> void:
    for id in range(_b_mid.size()):
        var half := _b_half[id]
        if half.x * half.y * 4.0 < DROP_MIN_AREA_M2 or minf(half.x, half.y) < 1.0 or _b_top[id] - _b_base[id] < DROP_MIN_H_M + 0.1:
            continue
        var mid := _b_mid[id]
        var near: Array = []
        for p in _poles_near(mid.x, mid.y, DROP_MAX_M + half.length()):
            if _pole_bad[p]:
                continue
            var l := _to_local_2d(id, Vector2(_pole_pos[p].x, _pole_pos[p].z)).abs() - half
            var gap := l.max(Vector2.ZERO).length()
            if gap >= DROP_MIN_M and gap <= DROP_MAX_M:
                near.append([gap, p])
        if near.is_empty():
            continue
        near.sort_custom(func(x: Array, y: Array) -> bool: return x[0] < y[0])
        var why := ""
        for e: Array in near:
            why = _try_drop(id, e[1])
            if why.is_empty():
                break
        if why.is_empty():
            stats["drops_built"] += 1
        elif why == "pierce":
            stats["drops_rejected_pierce"] += 1
        elif why == "oblique":
            stats["drops_rejected_oblique"] += 1


## Hangs the drop from pole `p` to building `id`. Returns "" or what was in the way.
func _try_drop(id: int, p: int) -> String:
    var pole := _pole_pos[p]
    var at := Vector2(pole.x, pole.z)
    var half := _b_half[id]
    var l := _to_local_2d(id, at)
    var out := l.abs() - half
    # The wall nearest the pole; from off a corner, the one it faces less squarely is second choice
    var why := "far"
    for on_u: bool in ([true, false] if out.x >= out.y else [false, true]):
        if (out.x if on_u else out.y) <= 0.05:
            continue
        var hu := maxf(half.x - WALL_EDGE_M, 0.0)
        var hv := maxf(half.y - WALL_EDGE_M, 0.0)
        var foot := Vector2(signf(l.x) * half.x, clampf(l.y, -hv, hv)) if on_u else Vector2(clampf(l.x, -hu, hu), signf(l.y) * half.y)
        var wall := _to_world_2d(id, foot)
        var n := (_to_world_2d(id, foot + (Vector2(signf(l.x), 0.0) if on_u else Vector2(0.0, signf(l.y)))) - wall).normalized()
        var end := wall + n * WALL_GAP_M
        if at.distance_to(end) > DROP_MAX_M or absf((end - at).dot(_pole_axis[p])) > DROP_ALONG_MAX_M or _crosses_rect(at, end, STATION9_CLEAR):
            continue
        if _slants_over_street(p, at, end):
            why = "oblique"
            continue
        var base := maxf(_b_base[id], _ground_y(end.x, end.y))
        var y := clampf(_b_eave[id] - 0.35, base + DROP_MIN_H_M, base + DROP_MAX_H_M)
        if y > _b_top[id] - 0.1 or y > pole.y + POLE_TELECOM_DROP_Y - 0.1:
            why = "low"
            continue
        var toward := (end - at).normalized() * POLE_RADIUS_M
        var x_dir := Vector3(n.y, 0.0, -n.x)
        var p0 := pole + Vector3(toward.x, POLE_DROP_RACK_Y, toward.y)
        var p1 := Vector3(end.x, y, end.y)
        var q0 := pole + Vector3(toward.x, POLE_TELECOM_DROP_Y, toward.y)
        var q1 := p1 + x_dir * 0.28
        if not _drop_is_clear(id, at, end):
            why = "pierce"
            continue
        var s := WireSpan.new()
        s.tier = Tier.DROP
        s.is_drop = true
        s.pole_a = p
        s.bldg = id
        s.p0 = p0
        s.p1 = p1
        s.sag = clampf(at.distance_to(end) * 0.018, 0.10, 0.60)
        s.cond.append_array([p0, p1])
        s.spool = _spool_xf.size()
        var facing := Basis(x_dir, Vector3.UP, Vector3(n.x, 0.0, n.y))
        _mast_xf.append(Transform3D(facing, p1 - facing * Vector3(0.18, 1.22, WALL_GAP_M - 0.04)))
        _spool_xf.append(Transform3D(facing, p1))
        if _drop_is_clear(id, at, Vector2(q1.x, q1.z)) and not _slants_over_street(p, at, Vector2(q1.x, q1.z)):
            s.cond.append_array([q0, q1])
            _spool_xf.append(Transform3D(facing, q1))
        _add_span(s)
        return ""
    return why


## No other building under it, and none of its own.
func _drop_is_clear(id: int, a: Vector2, b: Vector2) -> bool:
    for other in _bldgs_near_segment(a, b, 0.1):
        var hit := _clip(other, a, b, -0.01 if other == id else 0.03)
        if hit.x <= hit.y:
            return false
    return true


## True when a -> b leaves pole `p` over a roadway at anything but a right angle.
func _slants_over_street(p: int, a: Vector2, b: Vector2) -> bool:
    var d := b - a
    var axis := _pole_axis[p]
    var ang := _line_angle(d, axis)
    var arm := Vector2(-axis.y, axis.x) * _pole_road[p]
    if d.dot(arm) > DROP_ROAD_LATERAL_M and ang < DROP_SQUARE_MIN_DEG:
        return true
    # Streets without poles or traffic lanes are on no record here, so a long drop may not slant at all
    if d.length() > DROP_SLANT_MAX_M and ang > ALIGNED_MAX_DEG and ang < DROP_SQUARE_MIN_DEG:
        return true
    # Another street meets this one at a corner pole
    if _pole_corner[p] and absf(d.dot(axis)) > DROP_ROAD_LATERAL_M and ang > ALIGNED_MAX_DEG:
        return true
    var k0 := _cell(minf(a.x, b.x), minf(a.y, b.y), LANE_CELL_M)
    var k1 := _cell(maxf(a.x, b.x), maxf(a.y, b.y), LANE_CELL_M)
    for gx in range(k0.x, k1.x + 1):
        for gz in range(k0.y, k1.y + 1):
            for lane: Array in _lane_grid.get(Vector2i(gx, gz), []):
                if Geometry2D.segment_intersects_segment(a, b, lane[0], lane[1]) != null \
                        and _line_angle(d, (lane[1] as Vector2) - (lane[0] as Vector2)) < DROP_SQUARE_MIN_DEG:
                    return true
    return false


# ---------------------------------------------------------------------------
# HARDWARE
# ---------------------------------------------------------------------------

func _build_hardware(buck_arms: Dictionary) -> void:
    var kit_root: Node3D = _load_hardware_kit()
    var cans: Array[Transform3D] = []
    var arms: Array[Transform3D] = []
    var splices: Array[Transform3D] = []
    for i in range(_pole_pos.size()):
        var at := _pole_pos[i]
        if STATION9_CLEAR.has_point(Vector2(at.x, at.z)):
            continue
        var turn := Basis(Vector3.UP, _pole_yaw[i])
        arms.append(Transform3D(turn, at + Vector3.UP * POLE_CROSSARM_Y))
        if i % TRANSFORMER_EVERY == 0:
            cans.append(Transform3D(turn, at + Vector3.UP * POLE_TRANSFORMER_Y))
        if i % 5 == 0:
            splices.append(Transform3D(turn, at + Vector3.UP * POLE_TELECOM_Y))
        if buck_arms.has(i):
            arms.append(Transform3D(Basis(Vector3.UP, _pole_yaw[i] + PI * 0.5), at + Vector3.UP * POLE_BUCKARM_Y))
            var ax := Vector3(_pole_axis[i].x, 0.0, _pole_axis[i].y)
            for dx in SEC_BUCK_DX:
                _spool_xf.append(Transform3D(turn, at + Vector3.UP * POLE_SECONDARY_BUCK_Y + ax * dx))
    _add_hardware("Transformers", _find_mesh(kit_root, "PGE_Transformer_Can"), cans)
    _add_hardware("Crossarms", _find_mesh(kit_root, "PGE_Crossarm_Insulators"), arms)
    _add_hardware("TelecomSplices", _find_mesh(kit_root, "Telecom_Splice_Enclosure"), splices)
    _add_hardware("Weatherheads", _find_mesh(kit_root, "House_Weatherhead_Mast"), _mast_xf)
    _add_hardware("SpoolInsulators", _spool_mesh(), _spool_xf)
    if kit_root != null:
        kit_root.free()
    stats["transformers"] = cans.size()
    stats["crossarms"] = arms.size()
    stats["splices"] = splices.size()
    stats["weatherheads"] = _mast_xf.size()
    stats["spool_insulators"] = _spool_xf.size()


func _load_hardware_kit() -> Node3D:
    if not ResourceLoader.exists(HARDWARE_KIT_PATH):
        push_warning("PortlandUtilityGridAndDownedLines: missing " + HARDWARE_KIT_PATH)
        return null
    var scn: PackedScene = load(HARDWARE_KIT_PATH)
    if scn == null:
        return null
    return scn.instantiate() as Node3D


func _find_mesh(root: Node3D, name_hint: String) -> Mesh:
    if root == null:
        return null
    for child in root.get_children():
        if child is MeshInstance3D and (child.name == name_hint or String(child.name).begins_with(name_hint)):
            return (child as MeshInstance3D).mesh
        if child is Node3D:
            var r: Mesh = _find_mesh(child, name_hint)
            if r != null:
                return r
    return null


## Porcelain spool on a galvanised bolt that reaches back (-Z) into the wall.
func _spool_mesh() -> Mesh:
    var am := ArrayMesh.new()
    var body := CylinderMesh.new()
    body.top_radius = 0.042
    body.bottom_radius = 0.042
    body.height = 0.085
    body.radial_segments = 8
    body.rings = 1
    am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, body.get_mesh_arrays())
    var porcelain := StandardMaterial3D.new()
    porcelain.albedo_color = Color(0.82, 0.80, 0.75)
    porcelain.roughness = 0.22
    am.surface_set_material(0, porcelain)
    var bolt := BoxMesh.new()
    bolt.size = Vector3(0.03, 0.13, WALL_GAP_M + 0.02)
    var arr := bolt.get_mesh_arrays()
    var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
    for i in range(v.size()):
        v[i] += Vector3(0.0, 0.0, -WALL_GAP_M * 0.5)
    arr[Mesh.ARRAY_VERTEX] = v
    am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
    var steel := StandardMaterial3D.new()
    steel.albedo_color = Color(0.60, 0.62, 0.64)
    steel.metallic = 0.8
    steel.roughness = 0.42
    am.surface_set_material(1, steel)
    return am


func _add_hardware(label: String, mesh: Mesh, xforms: Array[Transform3D]) -> void:
    if mesh == null:
        return
    var small := label in SMALL_HW
    var size := SMALL_HW_CHUNK_M if small else HW_CHUNK_M
    var cells: Dictionary = {}
    for xf in xforms:
        var key := _cell(xf.origin.x, xf.origin.z, size)
        if not cells.has(key):
            cells[key] = []
        (cells[key] as Array).append(xf)
    for key: Vector2i in cells:
        var list: Array = cells[key]
        var centre := Vector3((key.x + 0.5) * size, (list[0] as Transform3D).origin.y, (key.y + 0.5) * size)
        var mm := MultiMesh.new()
        mm.transform_format = MultiMesh.TRANSFORM_3D
        mm.mesh = mesh
        mm.instance_count = list.size()
        for i in range(list.size()):
            mm.set_instance_transform(i, (list[i] as Transform3D).translated(-centre))
        if label != "Weatherheads":                      # those are on the houses
            _hw_sets.append({"cell": key, "size": size, "mm": mm, "list": list, "centre": centre})
        var mmi := MultiMeshInstance3D.new()
        mmi.name = "%s_%d_%d" % [label, key.x, key.y]
        mmi.multimesh = mm
        mmi.position = centre
        mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        mmi.visibility_range_end = SMALL_HW_CULL_M if small else HW_CULL_M
        mmi.visibility_range_end_margin = 12.0 if small else 16.0
        _hw_root.add_child(mmi)


func _hide_legacy_wires() -> void:
    if get_parent() == null:
        return
    for n in get_parent().get_children():
        if n is PortlandMicroLandscaping:
            for m: Node in n.find_children("PGEServiceDrops*", "MeshInstance3D", true, false):
                _hide_legacy(m as Node3D)
        elif n.name == &"Portland_FMA9_V5_World":
            for g in n.get_children():
                if g.scene_file_path.ends_with("powerlines_fma9_v8.glb"):
                    _hide_legacy(g as Node3D)


func _hide_legacy(n: Node3D) -> void:
    if n != null and n.visible:
        n.visible = false
        _legacy_hidden.append(n)


# ---------------------------------------------------------------------------
# AUDIT
# ---------------------------------------------------------------------------

## Checks what was built against the building footprints, without the tests that built it: footprint edges are intersected one by
## one and roof clearance is sampled every half metre.
func verify_grid_integrity() -> Dictionary:
    var res := {"spans_checked": _wire_spans.size(), "feeder_spans": 0, "drops": 0, "building_pierces": 0, "floating_drops": 0,
        "floating_feeder_ends": 0, "oblique_diagonals": 0, "ok": false}
    for s in _wire_spans:
        for k in range(0, s.cond.size(), 2):
            if _audit_pierce(s, s.cond[k], s.cond[k + 1]):
                res["building_pierces"] += 1
                break
        var d := Vector2(s.p1.x - s.p0.x, s.p1.z - s.p0.z)
        if s.is_drop:
            res["drops"] += 1
            if not _audit_drop_ends(s):
                res["floating_drops"] += 1
            var a := Vector2(_pole_pos[s.pole_a].x, _pole_pos[s.pole_a].z)
            for k in range(1, s.cond.size(), 2):
                if _slants_over_street(s.pole_a, a, Vector2(s.cond[k].x, s.cond[k].z)):
                    res["oblique_diagonals"] += 1
                    break
            continue
        res["feeder_spans"] += 1
        for end: int in [s.pole_a, s.pole_b]:
            var ang := _line_angle(Vector2(_pole_pos[s.pole_b].x - _pole_pos[s.pole_a].x, _pole_pos[s.pole_b].z - _pole_pos[s.pole_a].z), _pole_axis[end])
            if ang > ALIGNED_MAX_DEG and ang < 90.0 - ALIGNED_MAX_DEG:
                res["oblique_diagonals"] += 1
                break
        for k in range(s.cond.size()):
            var pole := _pole_pos[s.pole_a if k % 2 == 0 else s.pole_b]
            var at := s.cond[k]
            if Vector2(at.x - pole.x, at.z - pole.z).length() > 1.2 or at.y < pole.y + 6.5 or at.y > pole.y + 11.4:
                res["floating_feeder_ends"] += 1
                break
        if d.length() > SPAN_MAX_M + 2.5:
            res["oblique_diagonals"] += 1
    res["ok"] = res["building_pierces"] + res["floating_drops"] + res["floating_feeder_ends"] + res["oblique_diagonals"] == 0
    return res


func _audit_pierce(s: WireSpan, p: Vector3, q: Vector3) -> bool:
    var a := Vector2(p.x, p.z)
    var b := Vector2(q.x, q.z)
    for id in _bldgs_near_segment(a, b, 0.5):
        var ring: Array[Vector2] = []
        for c: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
            ring.append(_to_world_2d(id, c * _b_half[id]))
        var poly := PackedVector2Array(ring)
        var crosses := Geometry2D.is_point_in_polygon(a, poly) or Geometry2D.is_point_in_polygon(b, poly)
        for e in range(4):
            crosses = crosses or Geometry2D.segment_intersects_segment(a, b, ring[e], ring[(e + 1) % 4]) != null
        if not crosses:
            continue
        if s.is_drop:
            return true
        var steps := ceili(a.distance_to(b) * 2.0)
        for i in range(steps + 1):
            var t := float(i) / steps
            if Geometry2D.is_point_in_polygon(a.lerp(b, t), poly) \
                    and lerpf(p.y, q.y, t) - 4.0 * s.sag * t * (1.0 - t) < _b_peak[id] + ROOF_CLEAR_M - 0.02:
                return true
    return false


## Both conductors end at the pole, and on an insulator on the outside of the wall between 3.2 m and the top of the building.
func _audit_drop_ends(s: WireSpan) -> bool:
    var pole := _pole_pos[s.pole_a]
    for k in range(0, s.cond.size(), 2):
        var top := s.cond[k]
        var end := s.cond[k + 1]
        if Vector2(top.x - pole.x, top.z - pole.z).length() > 0.2 or top.y > pole.y + 11.4 or top.y < pole.y + 6.5:
            return false
        var l := _to_local_2d(s.bldg, Vector2(end.x, end.z)).abs() - _b_half[s.bldg]
        var gap := maxf(l.x, l.y)
        if gap < 0.0 or gap > 0.12 or minf(l.x, l.y) > 0.0:
            return false
        if end.y < _b_base[s.bldg] + DROP_MIN_H_M - 0.01 or end.y > _b_top[s.bldg]:
            return false
        if _spool_xf[s.spool + k / 2].origin.distance_to(end) > 0.01:
            return false
    return true


# ============================================================================
# FALLING TREES
# ============================================================================

## One physics tick of a falling tree. `trunk_base` -> `trunk_tip` is the trunk now, `crown_radius` the crown's, `fall_progress` 0
## upright to 1 on the ground, `angular_vel` in rad/s. Wires ahead of the tree are caught, dragged down with it, and torn off their
## insulator when they have stretched SNAP_STRETCH_M or the trunk carries more momentum than they can hold.
## "drag" is how much the wires brake the fall, per second.
func check_falling_tree_wire_snag(trunk_base: Vector3, trunk_tip: Vector3, crown_radius: float, fall_progress: float, angular_vel: float) -> Dictionary:
    var res := {"contact": false, "snagged": 0, "ripped": 0, "drag": 0.0, "stretch": 0.0, "contact_point": Vector3.ZERO, "line_ids": []}
    if _wire_spans.is_empty() or fall_progress < SNAG_PROGRESS_MIN:
        return res
    var touching := fall_progress <= SNAG_PROGRESS_MAX
    if touching:
        res["snagged"] = _sweep_tree(trunk_base, trunk_tip, crown_radius)

    for id: int in _tension.keys():
        var t: Tension = _tension[id]
        if Vector2(t.tree_base.x - trunk_base.x, t.tree_base.z - trunk_base.z).length() > 2.5:
            continue
        t.idle = 0.0
        t.tree_base = trunk_base
        _pull_wire(t, trunk_base.lerp(trunk_tip, t.trunk_t) + t.offset)
        res["contact"] = true
        res["contact_point"] = t.point
        res["stretch"] = maxf(res["stretch"], t.stretch)
        var momentum := TREE_MASS_KG * absf(angular_vel) * t.point.distance_to(trunk_base)
        var overloaded: bool = momentum > TENSILE_LIMIT[t.span.tier] and t.pull > 0.30
        if t.stretch > SNAP_STRETCH_M or overloaded or (not touching and t.pull > 0.45):
            res["ripped"] += 1
            res["line_ids"].append_array(_rip(t, "tree_fell"))
        elif not touching:
            _release(t)
        else:
            _draw_tension(t)
            res["drag"] += 0.55 * clampf(t.stretch / SNAP_STRETCH_M, 0.1, 1.0)
    res["drag"] = minf(res["drag"], 1.6)
    return res


## Looks for new contacts between the last pose of this tree and the one it has now.
func _sweep_tree(base: Vector3, tip: Vector3, crown: float) -> int:
    var now := Engine.get_physics_frames()
    var last: Dictionary = {}
    for i in range(_sweeps.size() - 1, -1, -1):
        if now - int(_sweeps[i]["frame"]) > 12:
            _sweeps.remove_at(i)
        elif (_sweeps[i]["base"] as Vector3).distance_to(base) < 1.5:
            last = _sweeps[i]
    var from: Vector3 = last.get("tip", tip)
    if last.is_empty():
        last = {}
        _sweeps.append(last)
    last["base"] = base
    last["tip"] = tip
    last["frame"] = now

    var near: Array[WireSpan] = []
    var seen: Dictionary = {}
    var grow := crown + 1.5
    var g0 := _cell(minf(base.x, minf(tip.x, from.x)) - grow, minf(base.z, minf(tip.z, from.z)) - grow, WIRE_CELL_M)
    var g1 := _cell(maxf(base.x, maxf(tip.x, from.x)) + grow, maxf(base.z, maxf(tip.z, from.z)) + grow, WIRE_CELL_M)
    for gx in range(g0.x, g1.x + 1):
        for gz in range(g0.y, g1.y + 1):
            for id: int in _wire_cells.get(Vector2i(gx, gz), PackedInt32Array()):
                if not seen.has(id) and _wire_spans[id].intact and not _tension.has(id):
                    seen[id] = true
                    near.append(_wire_spans[id])
    if near.is_empty():
        return 0
    var found := 0
    var steps := clampi(ceili(from.distance_to(tip) / 0.35), 1, 16)
    for k in range(1, steps + 1):
        var head := from.lerp(tip, float(k) / steps)
        for i in range(near.size() - 1, -1, -1):
            if _catch(near[i], base, head, crown):
                near.remove_at(i)
                found += 1
    return found


func _catch(s: WireSpan, base: Vector3, tip: Vector3, crown: float) -> bool:
    var trunk := tip - base
    var length := trunk.length()
    var flat := Vector3(trunk.x, 0.0, trunk.z)
    if length < 1.0 or flat.length() < 0.05:
        return false
    # The way every part of the trunk is moving as it goes over
    var moving := flat.normalized() * (trunk.y / length) - Vector3.UP * (flat.length() / length)
    var heart := base.lerp(tip, 0.72)
    var soft := crown * 0.85
    var best := INF
    var wire_t := 0.0
    var trunk_t := 0.0
    var a := s.at(0.0)
    for i in range(5):
        var b := s.at((i + 1) * 0.2)
        var c := Geometry3D.get_closest_points_between_segments(a, b, base, tip)
        var gap := c[0].distance_to(c[1]) - TRUNK_RADIUS_M - TIER_HALF_WIDTH[s.tier]
        if gap <= 0.0 and gap < best and (c[0] - c[1]).dot(moving) > -0.25:
            best = gap
            wire_t = (i + _fraction(a, b, c[0])) * 0.2
            trunk_t = _fraction(base, tip, c[1])
        var w := Geometry3D.get_closest_point_to_segment(heart, a, b)
        gap = w.distance_to(heart) - soft
        if gap <= 0.0 and gap < best and (w - heart).dot(moving) > 0.0:
            best = gap
            wire_t = (i + _fraction(a, b, w)) * 0.2
            trunk_t = 0.72
        a = b
    if best == INF:
        return false
    var t := Tension.new()
    t.span = s
    t.wire_t = clampf(wire_t, 0.03, 0.97)
    t.trunk_t = trunk_t
    t.rest = s.at(t.wire_t)
    t.offset = t.rest - base.lerp(tip, trunk_t)
    t.tree_base = base
    t.point = t.rest
    t.node = MeshInstance3D.new()
    t.node.name = "WireUnderTension"
    t.node.mesh = ArrayMesh.new()
    t.node.material_override = _wire_mat_hv
    t.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    add_child(t.node)
    _tension[s.id] = t
    _show_span(s, false)
    _draw_tension(t)
    stats["wires_snagged"] += 1
    var knob := s.p0 if t.wire_t < 0.5 else s.p1
    _spawn_burst(knob, false)
    _play("creak", knob, 2.0, _rng.randf_range(0.85, 1.15))
    wire_snagged.emit(s.id, t.rest)
    return true


static func _fraction(a: Vector3, b: Vector3, p: Vector3) -> float:
    return clampf((p - a).dot(b - a) / maxf((b - a).length_squared(), 1e-6), 0.0, 1.0)


func _pull_wire(t: Tension, to: Vector3) -> void:
    var s := t.span
    t.point = Vector3(to.x, clampf(to.y, minf(_ground_y(to.x, to.z) + 0.12, t.rest.y), t.rest.y), to.z)
    t.pull = t.point.distance_to(t.rest)
    var chord := s.p0.distance_to(s.p1)
    var slack := 8.0 * s.sag * s.sag / (3.0 * chord)
    t.stretch = maxf(0.0, s.p0.distance_to(t.point) + t.point.distance_to(s.p1) - chord - slack)


## The conductors run straight to where the tree holds them. What sag is left goes as the wire comes taut.
func _draw_tension(t: Tension) -> void:
    var s := t.span
    var buf := _WireBuf.new()
    var sag := s.sag * 0.6 * clampf(1.0 - t.pull * 1.5, 0.05, 1.0)
    for k in range(0, s.cond.size(), 2):
        var held := t.point + (s.cond[k].lerp(s.cond[k + 1], t.wire_t) - s.p0.lerp(s.p1, t.wire_t)) * 0.6
        var line := PackedVector3Array()
        for i in range(5):
            line.append(s.cond[k].lerp(held, i * 0.25) - Vector3(0.0, 4.0 * sag * t.wire_t * i * 0.25 * (1.0 - i * 0.25), 0.0))
        for i in range(1, 5):
            line.append(held.lerp(s.cond[k + 1], i * 0.25) - Vector3(0.0, 4.0 * sag * (1.0 - t.wire_t) * i * 0.25 * (1.0 - i * 0.25), 0.0))
        buf.add_polyline(line, 0.02)
    buf.write_to(t.node.mesh as ArrayMesh)


func _release(t: Tension) -> void:
    _tension.erase(t.span.id)
    t.node.queue_free()
    _show_span(t.span, t.span.intact)


func _rip(t: Tension, cause: String) -> Array[int]:
    var s := t.span
    _tension.erase(s.id)
    t.node.queue_free()
    return _break_span(s, t.point, Vector3.INF, cause, true, "intermittent_arc", t.pull)


## Takes the span down. The insulator nearer to `at` lets go: the long end hangs from the other pole and lies where it was pulled
## down, and a short one is left hanging from the insulator. Returns the ids of the long end and the short one.
func _break_span(s: WireSpan, at: Vector3, landing: Vector3, cause: String, energized: bool, mode: String, pull: float = 0.0) -> Array[int]:
    if s.intact:
        _show_span(s, false)
    s.intact = false
    stats["wires_ripped"] += 1
    _radiant_dwell.erase(s.id)
    var near_a := Vector2(at.x - s.p0.x, at.z - s.p0.z).length() < Vector2(at.x - s.p1.x, at.z - s.p1.z).length()
    if s.is_drop:
        near_a = false                                   # the house end gives way first and the pole keeps the live one
    var torn := s.p0 if near_a else s.p1
    var holds := s.p1 if near_a else s.p0
    _spawn_burst(torn, true)
    _play("bang", torn, 9.0, _rng.randf_range(0.92, 1.08))
    wire_ripped.emit(s.id, torn)

    var live := energized and s.tier != Tier.TELECOM     # telephone and fiber carry no dangerous voltage
    var spot := landing if landing.x != INF else _clear_landing(holds, at)
    var long_end := _spawn_downed(holds, spot, s, cause, live, mode, pull)
    var away := Vector3(at.x - torn.x, 0.0, at.z - torn.z)
    var gap := away.length()
    var drop_h := maxf(torn.y - _ground_y(torn.x, torn.z), 1.0)
    away = away.normalized() if gap > 0.1 else Vector3(holds.x - torn.x, 0.0, holds.z - torn.z).normalized()
    var short_end := _spawn_downed(torn, _clear_landing(torn, torn + away * clampf(gap * 0.5, 0.6, drop_h * 0.45)), s, cause, live and not s.is_drop, mode, pull)
    long_end.partner = short_end.id
    short_end.partner = long_end.id
    s.downed_id = long_end.id
    if s.tier != Tier.TELECOM:
        downed_line_created.emit(long_end.id, long_end.pos, cause, long_end.energized)
        if live:
            live_wire_shock_warning.emit(long_end.pos, "arcing" if long_end.arc_mode == ArcMode.INTERMITTENT_ARC else "silent_live")
    return [long_end.id, short_end.id]


## The ground under `at`, moved back towards `anchor` if that is inside a building.
func _clear_landing(anchor: Vector3, at: Vector3) -> Vector3:
    var a := Vector2(anchor.x, anchor.z)
    var b := Vector2(at.x, at.z)
    var t := 1.0
    for id in _bldgs_near_segment(a, b, 0.5):
        var hit := _clip(id, a, b, 0.25)
        if hit.x <= hit.y and hit.y >= t - 0.001 and hit.x > 0.0:
            t = minf(t, hit.x)
    var p := a.lerp(b, t)
    return _on_ground(p.x, p.y)


func _on_ground(x: float, z: float) -> Vector3:
    if _wd == null:
        return Vector3(x, 0.04, z)
    return Vector3(x, _wd.sample_drive_height(x, z) + 0.04, z)


func _ground_y(gx: float, gz: float) -> float:
    return 0.0 if _wd == null else _wd.sample_height(gx, gz)


# ============================================================================
# DOWNED LINES
# ============================================================================

## Hangs one live broken end from `pole_anchor` with its tip on the ground at `ground_impact_pt`. Returns its line id.
func spawn_downed_wire_from_snap(pole_anchor: Vector3, ground_impact_pt: Vector3, is_primary: bool) -> int:
    var s := WireSpan.new()
    s.id = -1
    s.tier = Tier.PRIMARY if is_primary else Tier.SECONDARY
    s.is_primary = is_primary
    var dl := _spawn_downed(pole_anchor, ground_impact_pt, s, "snap", true, "intermittent_arc", 1.0)
    downed_line_created.emit(dl.id, dl.pos, dl.cause, true)
    return dl.id


func _spawn_downed(anchor: Vector3, landing: Vector3, s: WireSpan, cause: String, energized: bool, mode: String, pull: float) -> DownedLine:
    while _downed.size() >= MAX_DOWNED:
        _remove_downed(_downed.pop_front())
    var dl := DownedLine.new()
    dl.id = _next_line_id
    _next_line_id += 1
    dl.pos = landing
    dl.anchor = anchor
    dl.pole_pos = Vector3(anchor.x, _ground_y(anchor.x, anchor.z), anchor.z)
    dl.span_idx = s.id
    dl.cause = cause
    dl.energized = energized
    dl.is_primary = s.is_primary
    dl.lethal_r = HAZARD_ELECTROCUTION_M if s.is_primary else HAZARD_SECONDARY_M
    dl.arc_mode = _pick_arc_mode(landing, mode) if energized else ArcMode.SILENT_LIVE
    if energized and dl.arc_mode == ArcMode.INTERMITTENT_ARC:
        dl.arc_timer = 0.35 if cause in ["tree_fell", "snap", "pole_sheared"] else _rng.randf_range(ARC_REST_MIN_S, ARC_REST_MAX_S)
    dl.wires = maxi(1, s.cond.size() / 2)
    var run := Vector3(landing.x - anchor.x, 0.0, landing.z - anchor.z)
    dl.spread = Vector3(-run.z, 0.0, run.x).normalized() * TIER_HALF_WIDTH[s.tier]
    dl.whip = (dl.spread.normalized() * _rng.randf_range(-1.0, 1.0) + Vector3.UP * 0.8) * clampf(0.5 + pull * 0.35, 0.5, 2.2)
    dl.seg = (anchor.distance_to(landing) * 1.02 + 0.6) / (ROPE_NODES - 1)
    for i in range(ROPE_NODES):
        var t := float(i) / (ROPE_NODES - 1)
        var p := anchor.lerp(landing + Vector3.UP * 1.5, t)
        dl.floor_y.append(_ground_y(p.x, p.z) if t < 0.8 else landing.y - 0.01)
        dl.pts.append(p)
        dl.prev.append(p - dl.whip * t * 0.06)
    dl.mesh_node = MeshInstance3D.new()
    dl.mesh_node.name = "DownedLine_%d" % dl.id
    dl.mesh_node.mesh = ArrayMesh.new()
    dl.mesh_node.material_override = _wire_mat_hv
    dl.mesh_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    dl.mesh_node.visibility_range_end = DOWNED_CULL_M
    add_child(dl.mesh_node)
    if energized:
        dl.scorch = _ground_patch(landing, 0.95 if s.is_primary else 0.55, Color(0.015, 0.014, 0.013), false)
        dl.glow = _ground_patch(landing + Vector3.UP * 0.01, 1.3 if s.is_primary else 0.7, Color(0.50, 0.76, 1.0), true)
        dl.glow.visible = false
    _downed.append(dl)
    _draw_rope(dl)
    stats["active_downed_wires"] = _downed.size()
    return dl


func _ground_patch(at: Vector3, radius: float, tint: Color, glows: bool) -> MeshInstance3D:
    var fade := Gradient.new()
    fade.set_color(0, Color(tint, 0.9))
    fade.set_color(1, Color(tint, 0.0))
    var tex := GradientTexture2D.new()
    tex.gradient = fade
    tex.width = 64
    tex.height = 64
    tex.fill = GradientTexture2D.FILL_RADIAL
    tex.fill_from = Vector2(0.5, 0.5)
    tex.fill_to = Vector2(1.0, 0.5)
    var mat := StandardMaterial3D.new()
    mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
    mat.albedo_texture = tex
    if glows:
        mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
        mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
    var quad := PlaneMesh.new()
    quad.size = Vector2.ONE * radius * 2.0
    quad.material = mat
    var mi := MeshInstance3D.new()
    mi.name = "ArcGlow" if glows else "ArcScorch"
    mi.mesh = quad
    mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    mi.visibility_range_end = 90.0
    var up := Vector3.UP if _wd == null else _wd.sample_normal(at.x, at.z)
    mi.transform = Transform3D(Basis(Quaternion(Vector3.UP, up)), at)
    add_child(mi)
    return mi


## Verlet rope held at the anchor. Its tip thrashes, then comes to rest on dl.pos.
func _step_rope(dl: DownedLine, delta: float) -> void:
    var h := minf(delta, 1.0 / 30.0)
    dl.age += delta
    var n := dl.pts.size()
    for i in range(1, n):
        var p := dl.pts[i]
        dl.pts[i] = p + (p - dl.prev[i]) * 0.985 + Vector3.DOWN * 9.8 * h * h
        dl.prev[i] = p
    var calm := exp(-1.1 * dl.age)
    var lash := dl.whip * calm * sin(dl.age * 11.0)
    if dl.arc_active:
        lash += Vector3(_rng.randf_range(-0.12, 0.12), _rng.randf_range(0.0, 0.16), _rng.randf_range(-0.12, 0.12))
    var tip := dl.pos + Vector3(lash.x, absf(lash.y), lash.z)
    var hold := smoothstep(0.0, 0.9, dl.age)
    for pass_i in range(8):
        dl.pts[0] = dl.anchor
        dl.pts[n - 1] = dl.pts[n - 1].lerp(tip, hold)
        for i in range(n - 1):
            var d := dl.pts[i + 1] - dl.pts[i]
            var fix := d * (0.5 * (1.0 - dl.seg / maxf(d.length(), 1e-4)))
            dl.pts[i] += fix
            dl.pts[i + 1] -= fix
        for i in range(1, n):
            if dl.pts[i].y < dl.floor_y[i] + 0.03:
                dl.pts[i].y = dl.floor_y[i] + 0.03
                dl.prev[i] = dl.prev[i].lerp(dl.pts[i], 0.4)
    dl.pts[0] = dl.anchor
    dl.still = dl.age >= ROPE_SETTLE_S and not dl.arc_active
    if dl.still:
        dl.pts[n - 1] = dl.pos
    _draw_rope(dl)


func _draw_rope(dl: DownedLine) -> void:
    var buf := _WireBuf.new()
    for w in range(dl.wires):
        var side := 0.0 if dl.wires == 1 else lerpf(-1.0, 1.0, float(w) / (dl.wires - 1))
        var line := PackedVector3Array()
        for i in range(dl.pts.size()):
            line.append(dl.pts[i] + dl.spread * side * lerpf(1.0, 0.25, float(i) / (dl.pts.size() - 1)))
        buf.add_polyline(line, 0.021)
    buf.write_to(dl.mesh_node.mesh as ArrayMesh)


func _remove_downed(dl: DownedLine) -> void:
    _end_arc(dl)
    for n: Node in [dl.mesh_node, dl.scorch, dl.glow]:
        if n != null and is_instance_valid(n):
            n.queue_free()
    stats["active_downed_wires"] = _downed.size()


## Brings down the feeder nearest to `world_pos`, its end landing there. Without one in reach, a wire drops from the nearest pole.
func snap_powerline_near(world_pos: Vector3, cause: String = "fire_heat", force_energized: bool = true, force_mode: String = "") -> Dictionary:
    var result: Dictionary = {"ok": false}
    var landing := _on_ground(world_pos.x, world_pos.z)
    var sid := _find_snappable_span(world_pos, SNAP_SEARCH_RADIUS_M)
    var dl: DownedLine = null
    if sid >= 0:
        var s := _wire_spans[sid]
        var at := _nearest_on_span(s, world_pos)
        if _tension.has(sid):
            _release(_tension[sid])
        var ids := _break_span(s, at, landing, cause, force_energized, force_mode)
        dl = _line(ids[0])
    else:
        var best := INF
        var foot := -1
        for p in _poles_near(world_pos.x, world_pos.z, SNAP_SEARCH_RADIUS_M):
            if _pole_down.has(p):
                continue
            var d := Vector2(_pole_pos[p].x - world_pos.x, _pole_pos[p].z - world_pos.z).length()
            if d < minf(best, SNAP_SEARCH_RADIUS_M):
                best = d
                foot = p
        if foot < 0:
            return result
        var s := WireSpan.new()
        s.id = -1
        s.is_primary = true
        dl = _spawn_downed(_pole_pos[foot] + Vector3.UP * (POLE_CROSSARM_Y + INSULATOR_TOP_M), landing, s, cause, force_energized, force_mode, 0.5)
        downed_line_created.emit(dl.id, landing, cause, force_energized)
        if force_energized:
            live_wire_shock_warning.emit(landing, "arcing" if dl.arc_mode == ArcMode.INTERMITTENT_ARC else "silent_live")
    result["ok"] = true
    result["line_id"] = dl.id
    result["pos"] = dl.pos
    result["pole_pos"] = dl.pole_pos
    result["span_idx"] = sid
    result["energized"] = dl.energized
    result["arc_mode"] = "intermittent_arc" if dl.arc_mode == ArcMode.INTERMITTENT_ARC else "silent_live"
    result["cause"] = cause
    return result


func _pick_arc_mode(landing: Vector3, force_mode: String) -> int:
    if force_mode == "silent_live":
        return ArcMode.SILENT_LIVE
    if force_mode == "intermittent_arc":
        return ArcMode.INTERMITTENT_ARC
    var wet: float = 0.0
    if _wx != null:
        wet = _wx.road_wetness
    # Wet asphalt / rain guarantees arcing
    if wet > 0.35:
        return ArcMode.INTERMITTENT_ARC
    # Otherwise 60% arcing, 40% silent-live
    return ArcMode.INTERMITTENT_ARC if _rng.randf() < 0.60 else ArcMode.SILENT_LIVE


func _nearest_on_span(s: WireSpan, p: Vector3) -> Vector3:
    var a := Vector2(s.p0.x, s.p0.z)
    var b := Vector2(s.p1.x, s.p1.z)
    var d := b - a
    return s.at(clampf((Vector2(p.x, p.z) - a).dot(d) / maxf(d.length_squared(), 1e-6), 0.0, 1.0))


## The intact electric feeder that passes closest to `world_pos`, primaries first, or -1.
func _find_snappable_span(world_pos: Vector3, radius: float) -> int:
    var best := -1
    var best_d := radius
    var g0 := _cell(world_pos.x - radius, world_pos.z - radius, WIRE_CELL_M)
    var g1 := _cell(world_pos.x + radius, world_pos.z + radius, WIRE_CELL_M)
    for gx in range(g0.x, g1.x + 1):
        for gz in range(g0.y, g1.y + 1):
            for id: int in _wire_cells.get(Vector2i(gx, gz), PackedInt32Array()):
                var s := _wire_spans[id]
                if not s.intact or s.is_drop or s.tier == Tier.TELECOM:
                    continue
                var at := _nearest_on_span(s, world_pos)
                var d := Vector2(at.x - world_pos.x, at.z - world_pos.z).length() + (0.0 if s.is_primary else 0.5)
                if d < best_d:
                    best_d = d
                    best = id
    return best


# ---------------------------------------------------------------------------
# HAZARD / HOOK API
# ---------------------------------------------------------------------------

## How far `p` is from the end on the ground, or from any stretch of the wire hanging within reach.
func _hazard_gap(dl: DownedLine, p: Vector3) -> float:
    var best := Vector2(dl.pos.x - p.x, dl.pos.z - p.z).length()
    for q in dl.pts:
        if q.y < p.y + 2.3:
            best = minf(best, Vector2(q.x - p.x, q.z - p.z).length())
    return best


func check_hazard_near(actor_pos: Vector3, water_stream_hit: Vector3 = Vector3.INF) -> Dictionary:
    var out: Dictionary = {
        "in_perimeter_10m": false,
        "electrocution_zone": false,
        "water_arc_danger": false,
        "energized": false,
        "arcing_now": false,
        "line_id": 0,
        "dist_m": INF,
    }
    for dl in _downed:
        var d := _hazard_gap(dl, actor_pos)
        if d < float(out["dist_m"]):
            out["dist_m"] = d
            out["line_id"] = dl.id
            out["energized"] = dl.energized
            out["arcing_now"] = dl.arc_active
        if d <= HAZARD_ZONE_10M:
            out["in_perimeter_10m"] = true
        if dl.energized and d <= dl.lethal_r:
            out["electrocution_zone"] = true
        if dl.energized and water_stream_hit.x != INF \
                and Vector2(dl.pos.x - water_stream_hit.x, dl.pos.z - water_stream_hit.z).length() <= HAZARD_WATER_STREAM_M:
            out["water_arc_danger"] = true
    return out


## Current through the legs of a firefighter on foot inside the step-potential radius: a burn near the edge, fatal near the wire.
func _shock_player(delta: float) -> void:
    if not is_instance_valid(_player):
        _player = null
        if get_parent() != null:
            for n in get_parent().get_children():
                if n is PlayerController:
                    _player = n
        if _player == null:
            return
    if not _player.is_active or _player.is_god_mode or _player.is_incapacitated or _player._revive_grace > 0.0:
        return
    var at := _player.global_position
    var worst := 0.0
    for dl in _downed:
        if dl.energized and absf(dl.pos.y - at.y) < 5.0:
            worst = maxf(worst, 1.0 - _hazard_gap(dl, at) / dl.lethal_r)
    if worst <= 0.0:
        return
    if _warn_t <= 0.0:
        _warn_t = 4.0
        live_wire_shock_warning.emit(at, "step_potential")
    _player.health_pct = maxf(0.0, _player.health_pct - lerpf(18.0, 400.0, worst * worst) * delta)
    if _player.health_pct <= 0.0:
        _player._incapacitate("electrocution")


func apply_radiant_heat_to_lines(fire_pos: Vector3, hrr_kw: float, delta: float) -> void:
    if hrr_kw < RADIANT_SNAP_KW:
        return
    var sid: int = _find_snappable_span(fire_pos, 22.0)
    if sid < 0:
        return
    var dwell: float = float(_radiant_dwell.get(sid, 0.0)) + delta
    _radiant_dwell[sid] = dwell
    if dwell >= RADIANT_SNAP_DWELL_S:
        snap_powerline_near(_nearest_on_span(_wire_spans[sid], fire_pos), "radiant_heat", true)


## The tree rooted at `root_pos` has come down. Wires it still holds tear or spring back; wires it never touched stay up.
func on_tree_fell(root_pos: Vector3) -> void:
    for id: int in _tension.keys():
        var t: Tension = _tension[id]
        if t.tree_base.distance_to(root_pos) < TREE_SNAP_RADIUS_M * 0.25:
            _settle(t)


func _settle(t: Tension) -> void:
    if t.pull > 0.45:
        _rip(t, "tree_fell")
    else:
        _release(t)


func on_pole_struck(pole_pos: Vector3) -> void:
    if _find_snappable_span(pole_pos, POLE_STRUCK_RADIUS_M) >= 0:
        snap_powerline_near(pole_pos, "pole_struck", true)


## The standing pole closest to `at`, or -1.
func _pole_at(at: Vector3, radius: float) -> int:
    var best := -1
    var best_d := radius
    for p in _poles_near(at.x, at.z, radius):
        var d := Vector2(_pole_pos[p].x - at.x, _pole_pos[p].z - at.z).length()
        if d <= best_d and not _pole_down.has(p):
            best_d = d
            best = p
    return best


## A vehicle has cut the pole at `pole_pos` off at its foot and it topples along `dir`. Every wire on it comes down: each one tears
## off here and hangs from its far end, the primaries and secondaries still live and whipping where the pole falls. The transformer
## goes with an arc flash. The caller owns the falling pole: "hardware" is [[Mesh, world Transform3D], ...], what was bolted to it.
## Returns {"ok", "pole_pos", "wires", "line_ids", "energized", "hardware"}; "ok" is false where no pole stands.
func shear_pole(pole_pos: Vector3, dir: Vector3, speed: float) -> Dictionary:
    var out: Dictionary = {"ok": false, "pole_pos": pole_pos, "wires": 0, "line_ids": [], "energized": false, "hardware": []}
    var idx := _pole_at(pole_pos, SHEAR_FIND_M)
    if idx < 0:
        return out
    _pole_down[idx] = true
    var foot := _pole_pos[idx]
    var fall := Vector3(dir.x, 0.0, dir.z)
    fall = fall.normalized() if fall.length_squared() > 1e-4 else Vector3.FORWARD
    out["ok"] = true
    out["pole_pos"] = foot
    out["hardware"] = _strip_hardware(foot)

    var torn: Array[WireSpan] = []
    for s in _wire_spans:
        if s.intact and (s.pole_a == idx or s.pole_b == idx):
            torn.append(s)
    torn.sort_custom(func(a: WireSpan, b: WireSpan) -> bool: return a.tier < b.tier)   # primaries first
    var chunks: Dictionary = {}
    for s in torn:
        if _tension.has(s.id):
            var t: Tension = _tension[s.id]
            _tension.erase(s.id)
            t.node.queue_free()
        s.intact = false
        _radiant_dwell.erase(s.id)
        for v in range(s.vert_start, s.vert_start + s.vert_count):
            s.mesh_ref.live[v] = s.mesh_ref.verts[s.vert_start]
        chunks[s.mesh_ref] = true
    for c: WireChunk in chunks:
        c.commit()

    var lead: DownedLine = null
    var pull := clampf(speed * 0.18, 1.0, 4.0)
    for i in range(torn.size()):
        var s := torn[i]
        stats["wires_ripped"] += 1
        var near_a := s.pole_a == idx
        wire_ripped.emit(s.id, s.p0 if near_a else s.p1)
        if i >= MAX_SHEAR_ROPES:
            continue
        var holds := s.p1 if near_a else s.p0
        var away := Vector3(holds.x - foot.x, 0.0, holds.z - foot.z)
        var reach := minf(3.0, away.length() * 0.3)
        var spot := foot + fall * _rng.randf_range(2.0, 6.5) + away.normalized() * reach \
            + Vector3(_rng.randf_range(-1.0, 1.0), 0.0, _rng.randf_range(-1.0, 1.0))
        # Telephone and fiber carry no dangerous voltage, and a service drop is fed from the pole that is gone
        var live := s.tier == Tier.PRIMARY or s.tier == Tier.SECONDARY
        var dl := _spawn_downed(holds, _clear_landing(holds, spot), s, "pole_sheared", live, "intermittent_arc", pull)
        s.downed_id = dl.id
        out["line_ids"].append(dl.id)
        out["energized"] = out["energized"] or live
        if lead == null:
            lead = dl
        else:
            dl.partner = lead.id                         # one call to PGE opens the cutout for all of them
    out["wires"] = torn.size()

    var can := foot + Vector3.UP * POLE_TRANSFORMER_Y
    if out["energized"]:
        _spawn_burst(can, true)
        _spawn_burst(foot + Vector3.UP * POLE_CROSSARM_Y, true)
        _play("bang", can, 11.0, _rng.randf_range(0.78, 0.90))
    var slick := _ground_patch(_clear_landing(foot, foot + fall * 6.0) + Vector3.UP * 0.005, 1.7, Color(0.020, 0.016, 0.010), false)
    slick.name = "TransformerOil"
    _oil_slicks.append(slick)
    # One report for the whole pole, not one for each wire
    if lead != null and lead.energized:
        downed_line_created.emit(lead.id, lead.pos, "pole_sheared", true)
        live_wire_shock_warning.emit(lead.pos, "arcing")
    return out


## Hides the crossarms, transformer can and insulators bolted to the pole at `foot`. Returns [[Mesh, world Transform3D], ...].
func _strip_hardware(foot: Vector3) -> Array:
    var off: Array = []
    for hw in _hw_sets:
        var c: Vector2i = hw["cell"]
        var cell := _cell(foot.x, foot.z, hw["size"])
        if absi(c.x - cell.x) > 1 or absi(c.y - cell.y) > 1:
            continue
        var list: Array = hw["list"]
        var mm: MultiMesh = hw["mm"]
        for i in range(list.size()):
            var xf: Transform3D = list[i]
            if absf(xf.origin.x - foot.x) > 0.45 or absf(xf.origin.z - foot.z) > 0.45 or xf.origin.y < foot.y + 5.0:
                continue
            var local := xf.translated(-(hw["centre"] as Vector3))
            _hw_hidden.append([mm, i, local])
            mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ZERO), local.origin))
            off.append([mm.mesh, xf])
    return off


func is_pole_down(pole_pos: Vector3) -> bool:
    for p in _poles_near(pole_pos.x, pole_pos.z, SHEAR_FIND_M):
        if _pole_down.has(p) and Vector2(_pole_pos[p].x - pole_pos.x, _pole_pos[p].z - pole_pos.z).length() <= SHEAR_FIND_M:
            return true
    return false


func request_pge_deenergize(line_id: int = -1, instant: bool = false) -> void:
    if instant or not is_inside_tree():
        _do_deenergize(line_id)
        return
    get_tree().create_timer(_rng.randf_range(2.0, 5.5)).timeout.connect(_do_deenergize.bind(line_id))


## Opening the cutout kills both ends of the break.
func _do_deenergize(line_id: int) -> void:
    for dl in _downed:
        if (line_id >= 0 and dl.id != line_id and dl.partner != line_id) or not dl.energized:
            continue
        dl.energized = false
        _end_arc(dl)
        line_deenergized.emit(dl.id, dl.pos)


func reset_all() -> void:
    for id: int in _tension.keys():
        _release(_tension[id])
    while not _downed.is_empty():
        _remove_downed(_downed.pop_back())
    for e in _fx:
        if is_instance_valid(e["node"]):
            (e["node"] as Node).queue_free()
    _fx.clear()
    _sweeps.clear()
    _active_arcs = 0
    _radiant_dwell.clear()
    for e: Array in _hw_hidden:
        (e[0] as MultiMesh).set_instance_transform(int(e[1]), e[2])
    _hw_hidden.clear()
    _pole_down.clear()
    for slick in _oil_slicks:
        slick.queue_free()
    _oil_slicks.clear()
    for v in _voices:
        v.stop()
    var changed: Dictionary = {}
    for s in _wire_spans:
        if s.intact:
            continue
        s.intact = true
        s.downed_id = 0
        for v in range(s.vert_start, s.vert_start + s.vert_count):
            s.mesh_ref.live[v] = s.mesh_ref.verts[v]
        changed[s.mesh_ref] = true
    for c: WireChunk in changed:
        c.commit()
    stats["active_downed_wires"] = 0


func _exit_tree() -> void:
    if _bake_task >= 0:
        WorkerThreadPool.wait_for_task_completion(_bake_task)
        _bake_task = -1


# ---------------------------------------------------------------------------
# PROCESS
# ---------------------------------------------------------------------------

func _process(delta: float) -> void:
    if _tick_enabled:
        _tick_downed(delta)


func _tick_downed(delta: float) -> void:
    for i in range(_fx.size() - 1, -1, -1):
        _fx[i]["left"] -= delta
        if _fx[i]["left"] <= 0.0:
            if is_instance_valid(_fx[i]["node"]):
                (_fx[i]["node"] as Node).queue_free()
            _fx.remove_at(i)
    for id: int in _tension.keys():
        var t: Tension = _tension[id]
        t.idle += delta
        if t.idle > SNAG_FORGET_S:                       # the tree was cut up or taken away
            _settle(t)
    if _downed.is_empty():
        return
    _warn_t -= delta
    _hazard_t += delta
    if _hazard_t >= 0.1:
        _shock_player(_hazard_t)
        _hazard_t = 0.0
    for dl in _downed:
        if dl.arc_active or not dl.still:
            _step_rope(dl, delta)
        if dl.glow != null and dl.glow.visible:
            dl.heat = 1.0 if dl.arc_active else maxf(0.0, dl.heat - delta * 0.7)
            var flicker := _rng.randf_range(0.55, 1.0) if dl.arc_active else 1.0
            ((dl.glow.mesh as PlaneMesh).material as StandardMaterial3D).albedo_color = Color(1.0, 1.0, 1.0, dl.heat * flicker)
            dl.glow.visible = dl.heat > 0.0
        if not dl.energized or dl.arc_mode == ArcMode.SILENT_LIVE:
            continue
        dl.arc_timer -= delta
        if dl.arc_timer > 0.0:
            continue
        if dl.arc_active:
            _end_arc(dl)
            dl.arc_timer = _rng.randf_range(ARC_REST_MIN_S, ARC_REST_MAX_S)
        else:
            dl.arc_timer = _rng.randf_range(ARC_ACTIVE_MIN_S, ARC_ACTIVE_MAX_S)
            _begin_arc(dl)


func _begin_arc(dl: DownedLine) -> void:
    dl.arc_active = true
    dl.arc_count += 1
    if dl.glow != null:
        dl.glow.visible = true
        dl.heat = 1.0
    if not _headless_mode:
        if _active_arcs < LIGHT_POOL_SIZE and dl.light == null:
            dl.light = _arc_light(dl.pos + Vector3(0.0, 0.25, 0.0), 24.0)
            _active_arcs += 1
        if dl.arc_fx_root == null:
            dl.arc_fx_root = _spawn_arc_plasma_fx(dl.pos)
    if dl.sizzle == null:
        dl.sizzle = _play("sizzle", dl.pos, 3.0 if dl.is_primary else -4.0, _rng.randf_range(0.9, 1.1))
    electrical_arc_ignition.emit(dl.pos)


func _arc_light(at: Vector3, energy: float) -> OmniLight3D:
    var ol := OmniLight3D.new()
    ol.name = "ArcFlash"
    ol.light_color = Color(0.58, 0.82, 1.0)
    ol.light_energy = energy
    ol.omni_range = 13.0
    ol.shadow_enabled = false
    ol.position = at
    add_child(ol)
    return ol


func _spawn_arc_plasma_fx(pos: Vector3) -> Node3D:
    var root := Node3D.new()
    root.name = "ArcPlasmaFX"
    root.position = pos + Vector3(0.0, 0.10, 0.0)
    add_child(root)

    # 1. Blinding HDR blue-white core plasma flash sphere
    var core_mat := StandardMaterial3D.new()
    core_mat.albedo_color = Color(0.88, 0.96, 1.0)
    core_mat.emission_enabled = true
    core_mat.emission = Color(0.52, 0.82, 1.0)
    core_mat.emission_energy_multiplier = 26.0
    core_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
    var core_sm := SphereMesh.new()
    core_sm.radius = 0.16
    core_sm.height = 0.32
    var core_mi := MeshInstance3D.new()
    core_mi.mesh = core_sm
    core_mi.material_override = core_mat
    core_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    root.add_child(core_mi)

    # 2. Jagged 12.5 kV ionized blue-violet electric arc tendrils dancing off the wet asphalt
    var bolt_mat := StandardMaterial3D.new()
    bolt_mat.albedo_color = Color(0.76, 0.90, 1.0)
    bolt_mat.emission_enabled = true
    bolt_mat.emission = Color(0.45, 0.76, 1.0)
    bolt_mat.emission_energy_multiplier = 20.0
    bolt_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
    var bolt_mesh := CylinderMesh.new()
    bolt_mesh.top_radius = 0.012
    bolt_mesh.bottom_radius = 0.024
    bolt_mesh.height = 0.72
    bolt_mesh.radial_segments = 5
    for i in range(6):
        var mi := MeshInstance3D.new()
        mi.mesh = bolt_mesh
        mi.material_override = bolt_mat
        mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        var ang := TAU * float(i) / 6.0 + _rng.randf_range(-0.25, 0.25)
        var tilt := _rng.randf_range(0.45, 1.15)
        mi.position = Vector3(cos(ang) * 0.26, 0.20 + _rng.randf_range(0.0, 0.18), sin(ang) * 0.26)
        mi.rotation = Vector3(cos(ang) * tilt, ang, sin(ang) * tilt)
        root.add_child(mi)

    # 3. High-velocity molten blue-white / golden-white electrical spark shower (GPUParticles3D)
    var sparks := GPUParticles3D.new()
    sparks.amount = 48
    sparks.lifetime = 0.48
    sparks.explosiveness = 0.35
    sparks.emitting = true
    sparks.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    var pm := ParticleProcessMaterial.new()
    pm.direction = Vector3(0.0, 1.0, 0.0)
    pm.spread = 78.0
    pm.initial_velocity_min = 3.5
    pm.initial_velocity_max = 8.5
    pm.gravity = Vector3(0.0, -14.0, 0.0)
    pm.scale_min = 0.03
    pm.scale_max = 0.08
    pm.color = Color(0.75, 0.90, 1.0)
    sparks.process_material = pm
    var sp_mesh := BoxMesh.new()
    sp_mesh.size = Vector3(0.03, 0.18, 0.03)
    var sp_mat := StandardMaterial3D.new()
    sp_mat.albedo_color = Color(0.90, 0.96, 1.0)
    sp_mat.emission_enabled = true
    sp_mat.emission = Color(0.72, 0.88, 1.0)
    sp_mat.emission_energy_multiplier = 18.0
    sp_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
    sp_mesh.material = sp_mat
    sparks.draw_pass_1 = sp_mesh
    root.add_child(sparks)
    return root


## At an insulator: a few sparks off a straining tie wire, or the flash as 12.4 kV lets go.
func _spawn_burst(at: Vector3, flash: bool) -> void:
    if _headless_mode:
        return
    while _fx.size() >= MAX_FX:
        var old: Dictionary = _fx.pop_front()
        if is_instance_valid(old["node"]):
            (old["node"] as Node).queue_free()
    var root := _spawn_arc_plasma_fx(at)
    if flash:
        root.scale = Vector3.ONE * 2.2
        _fx.append({"node": _arc_light(at, 40.0), "left": 0.22})
    else:
        for n in root.get_children():
            if n is MeshInstance3D:
                (n as MeshInstance3D).visible = false
    _fx.append({"node": root, "left": 0.55 if flash else 0.4})


func force_arc_now(line_id: int = -1, duration_s: float = 2.0) -> bool:
    for dl in _downed:
        if (line_id >= 0 and dl.id != line_id) or not dl.energized:
            continue
        dl.arc_mode = ArcMode.INTERMITTENT_ARC
        dl.arc_timer = duration_s
        _begin_arc(dl)
        return true
    return false


func _end_arc(dl: DownedLine) -> void:
    dl.arc_active = false
    if dl.light != null:
        _active_arcs = maxi(0, _active_arcs - 1)
        if is_instance_valid(dl.light):
            dl.light.queue_free()
    dl.light = null
    if dl.arc_fx_root != null and is_instance_valid(dl.arc_fx_root):
        dl.arc_fx_root.queue_free()
    dl.arc_fx_root = null
    if dl.sizzle != null and dl.sizzle.stream == _wavs.get("sizzle"):
        dl.sizzle.stop()
    dl.sizzle = null


# 60 Hz electrical hum gain sampler: callers (boec_radio_audio, player HUD, etc.) can query
# how close any energized downed line is and mix a low-volume 60 Hz buzz. Returns [0,1].
func hum_gain_for(actor_pos: Vector3) -> float:
    var best: float = 0.0
    for dl in _downed:
        if dl.energized:
            best = maxf(best, 1.0 - dl.pos.distance_to(actor_pos) / HAZARD_HUM_M)
    return best


# ---------------------------------------------------------------------------
# SOUND
# ---------------------------------------------------------------------------

func _build_audio() -> void:
    for i in range(6):
        var p := AudioStreamPlayer3D.new()
        p.name = "Wire_Voice_%d" % i
        p.unit_size = 9.0
        p.max_distance = 140.0
        add_child(p)
        _voices.append(p)
    _bake_task = WorkerThreadPool.add_task(_bake_audio)


func _play(sound: String, at: Vector3, volume_db: float, pitch: float) -> AudioStreamPlayer3D:
    if _voices.is_empty() or not is_inside_tree():
        return null
    if _bake_task >= 0:
        WorkerThreadPool.wait_for_task_completion(_bake_task)
        _bake_task = -1
    var p := _voices[_voice_i]
    for i in range(_voices.size()):                      # a free one if there is one
        if not _voices[(_voice_i + i) % _voices.size()].playing:
            p = _voices[(_voice_i + i) % _voices.size()]
            break
    _voice_i = (_voice_i + 1) % _voices.size()
    p.stream = _wavs[sound]
    p.global_position = at
    p.volume_db = volume_db
    p.pitch_scale = pitch
    p.play()
    return p


## Worker thread. creak: a wire coming taut. bang: the arc flash. sizzle: 120 Hz buzz and crackle, looped.
func _bake_audio() -> void:
    var rng := RandomNumberGenerator.new()
    rng.seed = 12400
    var creak := PackedFloat32Array()
    creak.resize(int(0.8 * SAMPLE_RATE))
    var phase := 0.0
    for i in range(creak.size()):
        var t := float(i) / SAMPLE_RATE
        phase += TAU * (170.0 + 260.0 * t) / SAMPLE_RATE
        creak[i] = (sin(phase) + 0.5 * sin(phase * 2.71) + 0.3 * sin(phase * 5.13)) * exp(-3.5 * t) + rng.randf_range(-0.5, 0.5) * exp(-60.0 * fmod(t, 0.07))* (0.8 - t)
    _wavs["creak"] = _wav(creak, false)
    var bang := PackedFloat32Array()
    bang.resize(int(1.3 * SAMPLE_RATE))
    var low := 0.0
    for i in range(bang.size()):
        var t := float(i) / SAMPLE_RATE
        var white := rng.randf_range(-1.0, 1.0)
        low += (white - low) * 0.08
        bang[i] = white * exp(-45.0 * t) + low * 4.0 * exp(-5.0 * t) + sin(TAU * 58.0 * t) * exp(-9.0 * t) + signf(sin(TAU * 120.0 * t)) * 0.25 * exp(-6.0 * t) * rng.randf()
    _wavs["bang"] = _wav(bang, false)
    var sizzle := PackedFloat32Array()
    sizzle.resize(SAMPLE_RATE)                           # one second holds whole periods of 120 Hz, so it loops without a click
    var snap := 0.0
    for i in range(sizzle.size()):
        if rng.randf() < 0.004:
            snap = rng.randf_range(0.5, 1.6)
        snap *= 0.985
        var buzz := absf(sin(TAU * 60.0 * i / SAMPLE_RATE))
        sizzle[i] = rng.randf_range(-1.0, 1.0) * (0.35 * buzz * buzz + snap) + 0.3 * sin(TAU * 120.0 * i / SAMPLE_RATE)
    _wavs["sizzle"] = _wav(sizzle, true)


static func _wav(mix: PackedFloat32Array, loops: bool) -> AudioStreamWAV:
    var bytes := PackedByteArray()
    bytes.resize(mix.size() * 2)
    for i in range(mix.size()):
        var fade := 1.0 if loops else minf(1.0, float(mix.size() - i) / 400.0)
        bytes.encode_s16(i * 2, int(tanh(mix[i]) * 0.85 * fade * 32767.0))
    var w := AudioStreamWAV.new()
    w.format = AudioStreamWAV.FORMAT_16_BITS
    w.mix_rate = SAMPLE_RATE
    w.data = bytes
    if loops:
        w.loop_mode = AudioStreamWAV.LOOP_FORWARD
        w.loop_end = mix.size()
    return w


# ---------------------------------------------------------------------------
# WIRE BUFFER
# ---------------------------------------------------------------------------

## Three-sided tubes along polylines, for the few wires that move.
class _WireBuf:
    var verts := PackedVector3Array()
    var norms := PackedVector3Array()
    var idx := PackedInt32Array()

    func add_polyline(line: PackedVector3Array, radius: float) -> void:
        var v := verts.size()
        var side := Vector3.RIGHT
        for i in range(line.size()):
            var dir := (line[mini(i + 1, line.size() - 1)] - line[maxi(i - 1, 0)]).normalized()
            var flat := Vector3(-dir.z, 0.0, dir.x)
            if flat.length() > 0.05:
                side = flat.normalized()
            var up := side.cross(dir).normalized()
            for n: Vector3 in [up, side * 0.866 - up * 0.5, side * -0.866 - up * 0.5]:
                verts.append(line[i] + n * radius)
                norms.append(n)
        for i in range(line.size() - 1):
            for k in range(3):
                var j := (k + 1) % 3
                idx.append_array([v + k, v + 3 + k, v + 3 + j, v + k, v + 3 + j, v + j])
            v += 3

    func write_to(am: ArrayMesh) -> void:
        am.clear_surfaces()
        var arr: Array = []
        arr.resize(Mesh.ARRAY_MAX)
        arr[Mesh.ARRAY_VERTEX] = verts
        arr[Mesh.ARRAY_NORMAL] = norms
        arr[Mesh.ARRAY_INDEX] = idx
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)


# ---------------------------------------------------------------------------
# DEBUG
# ---------------------------------------------------------------------------

func debug_set_tick_enabled(enabled: bool) -> void:
    _tick_enabled = enabled


func _line(line_id: int) -> DownedLine:
    for dl in _downed:
        if dl.id == line_id:
            return dl
    return null


func get_downed_line(line_id: int) -> Dictionary:
    var dl := _line(line_id)
    if dl == null:
        return {}
    return {
        "id": dl.id,
        "pos": dl.pos,
        "anchor": dl.anchor,
        "tip": dl.pts[dl.pts.size() - 1],
        "energized": dl.energized,
        "is_primary": dl.is_primary,
        "lethal_radius_m": dl.lethal_r,
        "arc_mode": "intermittent_arc" if dl.arc_mode == ArcMode.INTERMITTENT_ARC else "silent_live",
        "arc_active": dl.arc_active,
        "arc_count": dl.arc_count,
        "cause": dl.cause,
        "span_idx": dl.span_idx,
        "partner_id": dl.partner,
    }


func debug_step(delta: float, steps: int = 1) -> void:
    for i in range(steps):
        _tick_downed(delta)
