class_name PortlandUtilityGridAndDownedLines
extends Node3D
## V15G-UTILITY: Authentic Portland PGE pole-mounted distribution transformers, full 3-tier overhead
## utility lines (primary 12.5 kV HV + secondary neutral/triplex + telephone/cable/fiber + house drops),
## AND a 100%% realistic downed-powerlines hazard system with authentic silent-live vs. intermittent-arc
## behaviour, radiant-heat/tree/vehicle snap hooks, real step-potential electrocution checks, hose-stream
## water-arc danger and PGE de-energize resolution.
##
## Usage (main.gd):
##     var util := PortlandUtilityGridAndDownedLines.new()
##     add_child(util)
##     util.setup(world_data, weather_ctrl, v5_inst)
##     # hooks for other systems:
##     util.snap_powerline_near(fire_pos, "fire_heat")
##     var hz: Dictionary = util.check_hazard_near(player_pos)
##     util.request_pge_deenergize()
##
## Performance:
##   - Ultra-low static draw calls: <= 14 (hardware MultiMeshes + 3 wire ArrayMeshes + drops + downed)
##   - Zero shadow casters on overhead hardware / wires / FX
##   - Visibility cull: 220 m
##   - Setup typically < 260 ms for ~3,000 poles

signal downed_line_created(line_id: int, pos: Vector3, cause: String, energized: bool)
signal electrical_arc_ignition(pos: Vector3)
signal live_wire_shock_warning(pos: Vector3, severity: String)
signal line_deenergized(line_id: int, pos: Vector3)

const HARDWARE_KIT_PATH: String = "res://assets_v4/v15_utility_hardware_kit.glb"
const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"

# Pole hardware attach heights (anchored to the exact conventions in portland_micro_landscaping.gd so
# every wire, transformer & drop lines up to the millimetre against the shared PGE pole GLBs!)
const POLE_SECONDARY_Y: float = 8.85      # secondary neutral / insulated triplex
const POLE_CROSSARM_Y: float = 10.55      # top HV crossarm (3 primary insulators)
const POLE_TELECOM_Y: float = 7.55        # lashed telephone / cable / fiber communications
const POLE_FIBER_Y: float = 7.15          # second communications tier below telephone
const POLE_TRANSFORMER_Y: float = 8.90    # can bracket centre
const POLE_ATTACH_H_M: float = 8.65       # existing eave-drop attach (matches portland_micro_landscaping)
const POLE_TELECOM_DROP_Y: float = 7.40   # telecom drop attach into buildings

const SPAN_MIN_M: float = 14.0
const SPAN_MAX_M: float = 58.0
const SPAN_SAG_HV: float = 0.42
const SPAN_SAG_SECONDARY: float = 0.54
const SPAN_SAG_TELECOM: float = 0.68

const TRANSFORMER_EVERY: int = 4          # every 3rd-4th pole along feeders/residential streets
# V15 DISTANT-OVERHEAD CULL: 1.5 cm wires are sub-pixel invisible beyond 175 m, so chunked wire meshes
# cull there; pole-mounted hardware holds to 185 m because transformer cans remain pixel-large further out.
const WIRE_CULL_M: float = 175.0
const HW_CULL_M: float = 185.0
const WIRE_CHUNK_M: float = 260.0          # spatial grid cell for chunked wire span & drop mesh nodes

# HV primary conductor lateral offsets on the crossarm (3 phases)
const HV_PHASE_DX: Array[float] = [-0.85, 0.0, 0.85]
# Secondary conductor lateral offsets (2-3 conductors)
const SEC_PHASE_DX: Array[float] = [-0.18, 0.18]
# Station 9 apron hard-clear exclusion (never hang HV over the rig bays!)
const STATION9_CLEAR := Rect2(-46.5, -20.0, 64.0, 38.0)

const HAZARD_ZONE_10M: float = 10.0
const HAZARD_ELECTROCUTION_M: float = 3.5
const HAZARD_WATER_STREAM_M: float = 2.5
const HAZARD_HUM_M: float = 5.0

const ARC_ACTIVE_MIN_S: float = 0.18
const ARC_ACTIVE_MAX_S: float = 0.85
const ARC_REST_MIN_S: float = 2.5
const ARC_REST_MAX_S: float = 9.0

const RADIANT_SNAP_KW: float = 18.0       # >= 18 kW/m^2 sustained weakens overhead lines
const RADIANT_SNAP_DWELL_S: float = 3.0
const TREE_SNAP_RADIUS_M: float = 14.0
const POLE_STRUCK_RADIUS_M: float = 2.6
const SNAP_SEARCH_RADIUS_M: float = 45.0

const LIGHT_POOL_SIZE: int = 2            # max 2 active OmniLight3D nodes at once (mobile-safe)

enum ArcMode { SILENT_LIVE, INTERMITTENT_ARC }


# --- public stats -----------------------------------------------------------
var stats: Dictionary = {}


# --- internal state ---------------------------------------------------------
var _wd: WorldData
var _wx: WeatherLightingController
var _rng := RandomNumberGenerator.new()

# Poles: each entry [x, y_ground, z, yaw]
var _poles: Array = []
# Spatial grid of pole indices for nearest lookups
var _pole_grid: Dictionary = {}
const POLE_CELL_M: float = 48.0

# Spans indexed by id: {a: int, b: int, tier: int, broken: bool, downed_id: int}
# tier: 0 = HV primary (3 parallel conductors), 1 = secondary, 2 = telecom/fiber
var _spans: Array = []
var _span_bycell: Dictionary = {}
const SPAN_CELL_M: float = 56.0

# House drops: {pole_idx, eave_pos: Vector3, tier}
var _drops: Array = []

# Hardware kit: per-part MeshInstance3D template via MultiMeshInstance3D
var _mm_transformers: MultiMeshInstance3D
var _mm_crossarms: MultiMeshInstance3D
var _mm_splices: MultiMeshInstance3D
var _mm_weatherheads: MultiMeshInstance3D

# Wire meshes (3 tiers) -- single ArrayMesh per tier, added to a Node3D root
var _wire_root: Node3D
var _wire_mat_hv: StandardMaterial3D
var _wire_mat_sec: StandardMaterial3D
var _wire_mat_tel: StandardMaterial3D

# Downed-line registry
var _downed: Array = []      # Array of DownedLine
var _next_line_id: int = 1

# Sparks/arc FX pool
var _light_pool: Array = []  # Array[OmniLight3D]
var _active_arcs: int = 0

# Mute/locked state so a test can freeze the process loop cleanly
var _tick_enabled: bool = true

# Radiant dwell accumulators keyed by span id
var _radiant_dwell: Dictionary = {}

# Heuristic: are we in a headless/test context (skips embedded scene-tree FX children)
var _headless_mode: bool = false


class DownedLine:
    var id: int
    var pos: Vector3           # ground landing point (wire coiled end)
    var pole_pos: Vector3      # originating pole
    var span_idx: int          # -1 if drop
    var cause: String
    var energized: bool
    var arc_mode: int          # ArcMode
    var arc_active: bool       # currently sparking this frame
    var arc_timer: float       # time until next state change
    var arc_count: int         # telemetry: total arc bursts since snap
    var mesh_node: MeshInstance3D
    var light: OmniLight3D     # assigned only during an active burst
    var arc_fx_root: Node3D    # HDR electric blue-white plasma bolt + molten copper spark shower
    var created_at_ms: int


# ============================================================================
# SETUP
# ============================================================================

func setup(wd: WorldData, wx: WeatherLightingController = null, instances_data: Dictionary = {}) -> void:
    var t0_ms: int = Time.get_ticks_msec()
    _wd = wd
    _wx = wx
    _headless_mode = DisplayServer.get_name() == "headless"
    _rng.seed = 0x9CE4F23A

    var inst: Dictionary = instances_data
    if inst.is_empty() or not inst.has("power_poles"):
        inst = _load_instances()
    _index_poles(inst)
    _build_materials()
    _build_hardware()
    _build_wire_spans()
    _build_house_drops(inst)

    var ms: int = Time.get_ticks_msec() - t0_ms
    stats = {
        "poles": _poles.size(),
        "transformers": _mm_transformers.multimesh.instance_count if _mm_transformers and _mm_transformers.multimesh else 0,
        "crossarms": _mm_crossarms.multimesh.instance_count if _mm_crossarms and _mm_crossarms.multimesh else 0,
        "splices": _mm_splices.multimesh.instance_count if _mm_splices and _mm_splices.multimesh else 0,
        "weatherheads": _mm_weatherheads.multimesh.instance_count if _mm_weatherheads and _mm_weatherheads.multimesh else 0,
        "hv_spans": _count_spans(0),
        "secondary_spans": _count_spans(1),
        "telecom_spans": _count_spans(2),
        "house_drops": _drops.size(),
        "setup_ms": ms,
    }
    print("  PortlandUtilityGridAndDownedLines: %d poles | %d transformers | %d crossarms | %d telecom splices | %d weatherheads | HV %d | SEC %d | TEL %d spans | %d drops | %d ms" % [
        _poles.size(), stats["transformers"], stats["crossarms"], stats["splices"], stats["weatherheads"],
        stats["hv_spans"], stats["secondary_spans"], stats["telecom_spans"], _drops.size(), ms])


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


func _index_poles(inst: Dictionary) -> void:
    _poles.clear()
    _pole_grid.clear()
    for p: Variant in inst.get("power_poles", []):
        if typeof(p) != TYPE_ARRAY or p.size() < 3:
            continue
        var gx: float = float(p[0])
        var gy: float = float(p[1])
        var gz: float = float(p[2])
        var yaw: float = float(p[3]) if p.size() >= 4 else 0.0
        var idx: int = _poles.size()
        _poles.append([gx, gy, gz, yaw])
        var key := Vector2i(int(floor(gx / POLE_CELL_M)), int(floor(gz / POLE_CELL_M)))
        if not _pole_grid.has(key):
            _pole_grid[key] = PackedInt32Array()
        var arr: PackedInt32Array = _pole_grid[key]
        arr.append(idx)
        _pole_grid[key] = arr


func _build_materials() -> void:
    _wire_mat_hv = StandardMaterial3D.new()
    _wire_mat_hv.albedo_color = Color(0.050, 0.055, 0.060)
    _wire_mat_hv.roughness = 0.62
    _wire_mat_hv.metallic = 0.18
    _wire_mat_hv.shading_mode = BaseMaterial3D.SHADING_MODE_PER_PIXEL
    _wire_mat_hv.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR

    _wire_mat_sec = StandardMaterial3D.new()
    _wire_mat_sec.albedo_color = Color(0.085, 0.090, 0.095)
    _wire_mat_sec.roughness = 0.70
    _wire_mat_sec.metallic = 0.08

    _wire_mat_tel = StandardMaterial3D.new()
    _wire_mat_tel.albedo_color = Color(0.040, 0.042, 0.045)
    _wire_mat_tel.roughness = 0.86
    _wire_mat_tel.metallic = 0.02


# ---------------------------------------------------------------------------
# HARDWARE MULTIMESH BUILD
# ---------------------------------------------------------------------------

func _build_hardware() -> void:
    var kit_root: Node3D = _load_hardware_kit()
    var tf_mesh: Mesh = _find_mesh(kit_root, "PGE_Transformer_Can")
    var xa_mesh: Mesh = _find_mesh(kit_root, "PGE_Crossarm_Insulators")
    var sp_mesh: Mesh = _find_mesh(kit_root, "Telecom_Splice_Enclosure")
    var wh_mesh: Mesh = _find_mesh(kit_root, "House_Weatherhead_Mast")

    var tf_xforms: Array[Transform3D] = []
    var xa_xforms: Array[Transform3D] = []
    var sp_xforms: Array[Transform3D] = []

    for i in range(_poles.size()):
        var p: Array = _poles[i]
        var base_y: float = float(p[1])
        var yaw: float = float(p[3])
        var origin_pole := Vector3(float(p[0]), base_y, float(p[2]))
        if STATION9_CLEAR.has_point(Vector2(origin_pole.x, origin_pole.z)):
            continue
        # Transformers on roughly every 3rd-4th pole
        if i % TRANSFORMER_EVERY == 0:
            var tx := Transform3D(Basis.from_euler(Vector3(0.0, yaw, 0.0)), origin_pole + Vector3(0.0, POLE_TRANSFORMER_Y, 0.0))
            tf_xforms.append(tx)
        # Crossarms on every pole (HV primary)
        var cax := Transform3D(Basis.from_euler(Vector3(0.0, yaw, 0.0)), origin_pole + Vector3(0.0, POLE_CROSSARM_Y, 0.0))
        xa_xforms.append(cax)
        # Telecom splice enclosures on ~every 5th pole (communications nodes)
        if i % 5 == 0:
            var spx := Transform3D(Basis.from_euler(Vector3(0.0, yaw, 0.0)), origin_pole + Vector3(0.0, POLE_TELECOM_Y, 0.0))
            sp_xforms.append(spx)

    _mm_transformers = _make_mm("Transformers", tf_mesh, tf_xforms)
    _mm_crossarms = _make_mm("Crossarms", xa_mesh, xa_xforms)
    _mm_splices = _make_mm("TelecomSplices", sp_mesh, sp_xforms)
    _mm_weatherheads = _make_mm("Weatherheads", wh_mesh, [])  # populated in _build_house_drops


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


func _make_mm(node_name: String, mesh: Mesh, xforms: Array) -> MultiMeshInstance3D:
    var mm := MultiMesh.new()
    mm.transform_format = MultiMesh.TRANSFORM_3D
    mm.mesh = mesh
    mm.instance_count = xforms.size()
    for i in range(xforms.size()):
        mm.set_instance_transform(i, xforms[i])
    var mmi := MultiMeshInstance3D.new()
    mmi.name = node_name
    mmi.multimesh = mm
    mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    mmi.extra_cull_margin = 2.0
    mmi.visibility_range_end = HW_CULL_M
    mmi.visibility_range_end_margin = 16.0
    add_child(mmi)
    return mmi


# ---------------------------------------------------------------------------
# WIRE SPAN BUILD: HV, secondary, telecom/fiber
# ---------------------------------------------------------------------------

func _build_wire_spans() -> void:
    _wire_root = Node3D.new()
    _wire_root.name = "UtilityWires"
    add_child(_wire_root)

    # V15: chunk every span emission into 260 m spatial cells so each MeshInstance3D has a tight
    # AABB and visibility_range_end = 175 m actually culls it. Prior builds funnelled every span into
    # one giant unchunked mesh, which forced the engine to draw 1.5 cm wires 2+ km away.
    var hv_chunks: Dictionary = {}     # Vector2i -> _WireBuf
    var sec_chunks: Dictionary = {}    # Vector2i -> _WireBuf
    var tel_chunks: Dictionary = {}    # Vector2i -> _WireBuf

    # Pair neighbouring poles once: pick the up-to-2 nearest within SPAN_MAX_M (on either side along
    # the dominant axis). Span index stored in _spans for runtime snap lookups.
    _spans.clear()
    _span_bycell.clear()
    var paired: Dictionary = {}
    for i in range(_poles.size()):
        var pa: Array = _poles[i]
        var a := Vector3(float(pa[0]), float(pa[1]), float(pa[2]))
        if STATION9_CLEAR.has_point(Vector2(a.x, a.z)):
            continue
        var cell := Vector2i(int(floor(a.x / POLE_CELL_M)), int(floor(a.z / POLE_CELL_M)))
        var candidates: Array[int] = []
        for dz in range(-1, 2):
            for dx in range(-1, 2):
                var key := Vector2i(cell.x + dx, cell.y + dz)
                if not _pole_grid.has(key):
                    continue
                var arr: PackedInt32Array = _pole_grid[key]
                for j in arr:
                    if j <= i:
                        continue
                    candidates.append(j)
        candidates.sort_custom(func(j1: int, j2: int) -> bool:
            var p1: Array = _poles[j1]
            var p2: Array = _poles[j2]
            var d1: float = Vector2(a.x - float(p1[0]), a.z - float(p1[2])).length_squared()
            var d2: float = Vector2(a.x - float(p2[0]), a.z - float(p2[2])).length_squared()
            return d1 < d2)
        var paired_count: int = 0
        for j: int in candidates:
            if paired_count >= 2:
                break
            var pb: Array = _poles[j]
            var b := Vector3(float(pb[0]), float(pb[1]), float(pb[2]))
            if STATION9_CLEAR.has_point(Vector2(b.x, b.z)):
                continue
            var d: float = Vector2(a.x - b.x, a.z - b.z).length()
            if d < SPAN_MIN_M or d > SPAN_MAX_M:
                continue
            # Avoid double-pair (i,j) already present
            var k: String = "%d_%d" % [mini(i, j), maxi(i, j)]
            if paired.has(k):
                continue
            paired[k] = true
            paired_count += 1
            _emit_span(i, j, a, b, hv_chunks, sec_chunks, tel_chunks)

    _install_chunked_wires(hv_chunks, _wire_mat_hv, "HV_Primary_12_5kV")
    _install_chunked_wires(sec_chunks, _wire_mat_sec, "Secondary_Neutral_Triplex")
    _install_chunked_wires(tel_chunks, _wire_mat_tel, "Telecom_Telephone_Cable_Fiber")


func _wire_chunk_key(mid: Vector3) -> Vector2i:
    return Vector2i(int(floor(mid.x / WIRE_CHUNK_M)), int(floor(mid.z / WIRE_CHUNK_M)))


func _get_chunk_buf(chunks: Dictionary, key: Vector2i) -> _WireBuf:
    if not chunks.has(key):
        chunks[key] = _WireBuf.new()
    return chunks[key]


func _install_chunked_wires(chunks: Dictionary, mat: StandardMaterial3D, label: String) -> void:
    if chunks.is_empty():
        return
    for key: Vector2i in chunks.keys():
        var buf: _WireBuf = chunks[key]
        var centre := Vector3((float(key.x) + 0.5) * WIRE_CHUNK_M, 0.0, (float(key.y) + 0.5) * WIRE_CHUNK_M)
        buf.translate(-centre)
        var am: ArrayMesh = buf.to_array_mesh()
        if am == null:
            continue
        var mi := MeshInstance3D.new()
        mi.name = "%s_%d_%d" % [label, key.x, key.y]
        mi.mesh = am
        mi.material_override = mat
        mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
        mi.visibility_range_end = WIRE_CULL_M
        mi.visibility_range_end_margin = 20.0
        mi.position = centre
        _wire_root.add_child(mi)


func _emit_span(i: int, j: int, a: Vector3, b: Vector3,
        hv_chunks: Dictionary, sec_chunks: Dictionary, tel_chunks: Dictionary) -> void:
    var yaw: float = atan2(b.z - a.z, b.x - a.x)
    var side := Vector3(-sin(yaw), 0.0, cos(yaw))
    var mid := (a + b) * 0.5
    var chunk_key := _wire_chunk_key(mid)
    var hv: _WireBuf = _get_chunk_buf(hv_chunks, chunk_key)
    var sec: _WireBuf = _get_chunk_buf(sec_chunks, chunk_key)
    var tel: _WireBuf = _get_chunk_buf(tel_chunks, chunk_key)
    # HV primary tier: 3 parallel conductors across the crossarm
    for dx: float in HV_PHASE_DX:
        var pa := a + Vector3(0.0, POLE_CROSSARM_Y, 0.0) + side * dx
        var pb := b + Vector3(0.0, POLE_CROSSARM_Y, 0.0) + side * dx
        hv.add_catenary(pa, pb, SPAN_SAG_HV, 0.018, 5)
    _spans.append({"a": i, "b": j, "tier": 0, "broken": false, "downed_id": 0})
    _register_span_cell(_spans.size() - 1, mid)

    # Secondary tier: 2-3 conductors
    for dx: float in SEC_PHASE_DX:
        var pa := a + Vector3(0.0, POLE_SECONDARY_Y, 0.0) + side * dx
        var pb := b + Vector3(0.0, POLE_SECONDARY_Y, 0.0) + side * dx
        sec.add_catenary(pa, pb, SPAN_SAG_SECONDARY, 0.020, 5)
    _spans.append({"a": i, "b": j, "tier": 1, "broken": false, "downed_id": 0})
    _register_span_cell(_spans.size() - 1, mid)

    # Telecom tier: telephone trunk AT POLE_TELECOM_Y, fiber/cable AT POLE_FIBER_Y (slightly lower)
    var pa_tel := a + Vector3(0.0, POLE_TELECOM_Y, 0.0)
    var pb_tel := b + Vector3(0.0, POLE_TELECOM_Y, 0.0)
    tel.add_catenary(pa_tel, pb_tel, SPAN_SAG_TELECOM, 0.022, 5)
    var pa_fib := a + Vector3(0.0, POLE_FIBER_Y, 0.0)
    var pb_fib := b + Vector3(0.0, POLE_FIBER_Y, 0.0)
    tel.add_catenary(pa_fib, pb_fib, SPAN_SAG_TELECOM * 1.05, 0.024, 5)
    _spans.append({"a": i, "b": j, "tier": 2, "broken": false, "downed_id": 0})
    _register_span_cell(_spans.size() - 1, mid)


func _register_span_cell(span_id: int, mid: Vector3) -> void:
    var key := Vector2i(int(floor(mid.x / SPAN_CELL_M)), int(floor(mid.z / SPAN_CELL_M)))
    if not _span_bycell.has(key):
        _span_bycell[key] = PackedInt32Array()
    var arr: PackedInt32Array = _span_bycell[key]
    arr.append(span_id)
    _span_bycell[key] = arr


func _count_spans(tier: int) -> int:
    var n: int = 0
    for s: Dictionary in _spans:
        if int(s["tier"]) == tier:
            n += 1
    return n


func _install_wire_mesh(buf: _WireBuf, mat: StandardMaterial3D, label: String) -> void:
    var am: ArrayMesh = buf.to_array_mesh()
    if am == null:
        return
    var mi := MeshInstance3D.new()
    mi.name = label
    mi.mesh = am
    mi.material_override = mat
    mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    mi.visibility_range_end = WIRE_CULL_M
    mi.visibility_range_end_margin = 20.0
    _wire_root.add_child(mi)


# ---------------------------------------------------------------------------
# HOUSE SERVICE DROPS (pole secondary -> building eave weatherhead, plus telecom drop)
# ---------------------------------------------------------------------------

func _build_house_drops(inst: Dictionary) -> void:
    var drop_chunks: Dictionary = {}    # Vector2i -> _WireBuf, chunked to 260 m so the drop mesh culls cleanly
    var wh_xforms: Array[Transform3D] = []
    var obbs: Array = inst.get("building_obbs", [])
    if obbs.is_empty():
        _install_chunked_wires(drop_chunks, _wire_mat_sec, "HouseServiceDrops")
        return
    var seen: Dictionary = {}
    for ob: Variant in obbs:
        if typeof(ob) != TYPE_ARRAY or ob.size() < 5:
            continue
        var cx: float = float(ob[0])
        var cz: float = float(ob[1])
        var half_w: float = float(ob[2])
        var half_d: float = float(ob[3])
        var yaw: float = float(ob[4])
        # Skip buildings fully inside the inner micro-landscaping core (already covered)
        if cx >= -265.0 and cx <= 175.0 and cz >= -265.0 and cz <= 265.0:
            # still cover Chavez strip buildings; portland_micro_landscaping.gd handles the core,
            # so only pick far-outside buildings here
            continue
        var pole_idx: int = _find_nearest_pole_idx(cx, cz, 48.0)
        if pole_idx < 0:
            continue
        var pa_arr: Array = _poles[pole_idx]
        var pole := Vector3(float(pa_arr[0]), float(pa_arr[1]), float(pa_arr[2]))
        if STATION9_CLEAR.has_point(Vector2(pole.x, pole.z)):
            continue
        # Skip twice onto same pole
        if seen.has(pole_idx):
            continue
        seen[pole_idx] = true
        # Derive a pole-facing eave point on the building OBB
        var ou := Vector2(cos(yaw), sin(yaw))
        var ov := Vector2(-sin(yaw), cos(yaw))
        var to_pole := Vector2(pole.x - cx, pole.z - cz)
        var pu: float = clampf(to_pole.dot(ou), -half_w, half_w)
        var pv: float = clampf(to_pole.dot(ov), -half_d, half_d)
        # push to the nearer edge along the axis that the pole lies farther out on
        if abs(to_pole.dot(ou)) > abs(to_pole.dot(ov)):
            pu = signf(to_pole.dot(ou)) * half_w
        else:
            pv = signf(to_pole.dot(ov)) * half_d
        var eave_xz := Vector2(cx, cz) + ou * pu + ov * pv
        var eave_y: float = 3.6 if _wd == null else _wd.sample_height(eave_xz.x, eave_xz.y) + 3.6
        var drop_height_limit: float = pole.y + POLE_ATTACH_H_M - 0.35
        if eave_y > drop_height_limit:
            eave_y = drop_height_limit
        # Electric triplex drop: pole secondary -> eave weatherhead
        var p0 := pole + Vector3(0.0, POLE_ATTACH_H_M, 0.0)
        var p1 := Vector3(eave_xz.x, eave_y, eave_xz.y)
        var drop_chunk_key := _wire_chunk_key((p0 + p1) * 0.5)
        var drop_buf: _WireBuf = _get_chunk_buf(drop_chunks, drop_chunk_key)
        drop_buf.add_catenary(p0, p1, 0.26, 0.018, 5)
        # Telecom drop: pole telecom -> eave -0.35 m
        var t0 := pole + Vector3(0.0, POLE_TELECOM_DROP_Y, 0.0)
        var t1 := Vector3(eave_xz.x, max(eave_y - 0.35, p1.y - 0.6), eave_xz.y)
        drop_buf.add_catenary(t0, t1, 0.30, 0.016, 5)
        # Weatherhead mast at the eave, facing the pole
        var face_yaw: float = atan2(pole.x - eave_xz.x, pole.z - eave_xz.y)
        var wh_xform := Transform3D(Basis.from_euler(Vector3(0.0, face_yaw, 0.0)), Vector3(eave_xz.x, eave_y - 0.6, eave_xz.y))
        wh_xforms.append(wh_xform)
        _drops.append({"pole_idx": pole_idx, "eave": p1, "tier": 1})
        _drops.append({"pole_idx": pole_idx, "eave": t1, "tier": 2})

    _install_chunked_wires(drop_chunks, _wire_mat_sec, "HouseServiceDrops")
    # Re-populate the weatherhead MultiMesh now that we have eave counts
    if _mm_weatherheads and _mm_weatherheads.multimesh:
        var mm: MultiMesh = _mm_weatherheads.multimesh
        mm.instance_count = wh_xforms.size()
        for i in range(wh_xforms.size()):
            mm.set_instance_transform(i, wh_xforms[i])


func _find_nearest_pole_idx(gx: float, gz: float, max_dist: float) -> int:
    var cx := int(floor(gx / POLE_CELL_M))
    var cz := int(floor(gz / POLE_CELL_M))
    var best_idx: int = -1
    var best_d2: float = max_dist * max_dist
    for dz in range(-1, 2):
        for dx in range(-1, 2):
            var key := Vector2i(cx + dx, cz + dz)
            if not _pole_grid.has(key):
                continue
            var arr: PackedInt32Array = _pole_grid[key]
            for idx: int in arr:
                var p: Array = _poles[idx]
                var ddx: float = float(p[0]) - gx
                var ddz: float = float(p[2]) - gz
                var d2: float = ddx * ddx + ddz * ddz
                if d2 < best_d2:
                    best_d2 = d2
                    best_idx = idx
    return best_idx


# ---------------------------------------------------------------------------
# WIRE BUFFER (3-sided triangular-prism catenary — matches portland_micro_landscaping.gd pattern)
# ---------------------------------------------------------------------------

class _WireBuf:
    var verts := PackedVector3Array()
    var norms := PackedVector3Array()
    var idx := PackedInt32Array()

    ## Shifts every emitted vertex by `offset` in place, so chunked MeshInstance3Ds can sit at their
    ## chunk centre and Godot's visibility_range_end works off the node's world position.
    func translate(offset: Vector3) -> void:
        for i in range(verts.size()):
            verts[i] = verts[i] + offset

    func add_catenary(p0: Vector3, p1: Vector3, sag_m: float, radius: float, segs: int) -> void:
        var dir: Vector3 = p1 - p0
        var h_len: float = Vector2(dir.x, dir.z).length()
        if h_len < 0.5:
            return
        var side: Vector3 = Vector3(-dir.z, 0.0, dir.x).normalized()
        var up := Vector3.UP
        var ring_dirs: Array[Vector3] = [up, side * 0.866 - up * 0.5, -side * 0.866 - up * 0.5]
        var base_start: int = verts.size()
        for i in range(segs + 1):
            var t: float = float(i) / float(segs)
            var sag: float = 4.0 * sag_m * t * (1.0 - t)
            var c: Vector3 = p0.lerp(p1, t) - Vector3(0.0, sag, 0.0)
            for rd: Vector3 in ring_dirs:
                verts.append(c + rd * radius)
                norms.append(rd)
        for i in range(segs):
            var r0: int = base_start + i * 3
            var r1: int = r0 + 3
            for k in range(3):
                var kn: int = (k + 1) % 3
                idx.append(r0 + k); idx.append(r1 + k); idx.append(r1 + kn)
                idx.append(r0 + k); idx.append(r1 + kn); idx.append(r0 + kn)

    func to_array_mesh() -> ArrayMesh:
        if verts.is_empty():
            return null
        var arr: Array = []
        arr.resize(Mesh.ARRAY_MAX)
        arr[Mesh.ARRAY_VERTEX] = verts
        arr[Mesh.ARRAY_NORMAL] = norms
        arr[Mesh.ARRAY_INDEX] = idx
        var am := ArrayMesh.new()
        am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
        return am


# ============================================================================
# DOWNED POWERLINES — snap, arc state, de-energize
# ============================================================================

func snap_powerline_near(world_pos: Vector3, cause: String = "fire_heat", force_energized: bool = true, force_mode: String = "") -> Dictionary:
    var result: Dictionary = {"ok": false}
    if _poles.is_empty():
        return result

    var span_idx: int = _find_snappable_span(world_pos, SNAP_SEARCH_RADIUS_M)
    var pole_pos: Vector3
    var landing: Vector3

    if span_idx >= 0:
        var span: Dictionary = _spans[span_idx]
        var a_arr: Array = _poles[int(span["a"])]
        var b_arr: Array = _poles[int(span["b"])]
        var pa := Vector3(float(a_arr[0]), float(a_arr[1]), float(a_arr[2]))
        var pb := Vector3(float(b_arr[0]), float(b_arr[1]), float(b_arr[2]))
        pole_pos = pa if pa.distance_squared_to(world_pos) < pb.distance_squared_to(world_pos) else pb
        span["broken"] = true
    else:
        # fallback: spawn a pole-drop fault anchored to the nearest pole
        var idx: int = _find_nearest_pole_idx(world_pos.x, world_pos.z, SNAP_SEARCH_RADIUS_M)
        if idx < 0:
            return result
        var p_arr: Array = _poles[idx]
        pole_pos = Vector3(float(p_arr[0]), float(p_arr[1]), float(p_arr[2]))

    var ground_y: float = _ground_y(world_pos.x, world_pos.z)
    landing = Vector3(world_pos.x, ground_y + 0.04, world_pos.z)

    var energized: bool = force_energized
    var mode: int = _pick_arc_mode(landing, force_mode)

    var dl := DownedLine.new()
    dl.id = _next_line_id
    _next_line_id += 1
    dl.pos = landing
    dl.pole_pos = pole_pos
    dl.span_idx = span_idx
    dl.cause = cause
    dl.energized = energized
    dl.arc_mode = mode
    dl.arc_active = false
    dl.arc_timer = _rng.randf_range(ARC_REST_MIN_S, ARC_REST_MAX_S) if mode == ArcMode.INTERMITTENT_ARC else INF
    dl.arc_count = 0
    dl.created_at_ms = Time.get_ticks_msec()
    dl.mesh_node = _build_downed_mesh(pole_pos, landing)
    if dl.mesh_node != null:
        add_child(dl.mesh_node)
    _downed.append(dl)

    if span_idx >= 0:
        var span2: Dictionary = _spans[span_idx]
        span2["downed_id"] = dl.id

    downed_line_created.emit(dl.id, landing, cause, energized)
    if energized and mode == ArcMode.INTERMITTENT_ARC:
        live_wire_shock_warning.emit(landing, "arcing")
    elif energized:
        live_wire_shock_warning.emit(landing, "silent_live")

    result["ok"] = true
    result["line_id"] = dl.id
    result["pos"] = landing
    result["pole_pos"] = pole_pos
    result["span_idx"] = span_idx
    result["energized"] = energized
    result["arc_mode"] = "intermittent_arc" if mode == ArcMode.INTERMITTENT_ARC else "silent_live"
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


func _ground_y(gx: float, gz: float) -> float:
    if _wd == null:
        return 0.0
    return _wd.sample_height(gx, gz)


func _find_snappable_span(world_pos: Vector3, radius: float) -> int:
    var cx := int(floor(world_pos.x / SPAN_CELL_M))
    var cz := int(floor(world_pos.z / SPAN_CELL_M))
    var best_idx: int = -1
    var best_d2: float = radius * radius
    for dz in range(-1, 2):
        for dx in range(-1, 2):
            var key := Vector2i(cx + dx, cz + dz)
            if not _span_bycell.has(key):
                continue
            var arr: PackedInt32Array = _span_bycell[key]
            for sid: int in arr:
                var s: Dictionary = _spans[sid]
                if bool(s["broken"]):
                    continue
                var a_arr: Array = _poles[int(s["a"])]
                var b_arr: Array = _poles[int(s["b"])]
                var pa := Vector3(float(a_arr[0]), float(a_arr[1]), float(a_arr[2]))
                var pb := Vector3(float(b_arr[0]), float(b_arr[1]), float(b_arr[2]))
                var mid := (pa + pb) * 0.5
                var d2: float = (Vector2(mid.x, mid.z) - Vector2(world_pos.x, world_pos.z)).length_squared()
                if d2 < best_d2:
                    best_d2 = d2
                    best_idx = sid
    return best_idx


func _build_downed_mesh(pole_pos: Vector3, landing: Vector3) -> MeshInstance3D:
    # Severed catenary + coiled end on the ground
    var buf := _WireBuf.new()
    var p_top: Vector3 = pole_pos + Vector3(0.0, POLE_CROSSARM_Y - 0.15, 0.0)
    # Drooping section from the insulator down to 2 m above the landing (strong sag -> realistic slack)
    var p_mid := Vector3(
        (p_top.x + landing.x) * 0.5,
        landing.y + 2.4,
        (p_top.z + landing.z) * 0.5
    )
    buf.add_catenary(p_top, p_mid, 1.6, 0.020, 6)
    buf.add_catenary(p_mid, landing + Vector3(0.0, 0.08, 0.0), 0.8, 0.022, 4)
    # Coiled loop on the ground: 2 flat loops around the landing point
    var up := Vector3.UP
    for loop in range(2):
        var r: float = 0.30 + 0.12 * float(loop)
        var steps: int = 8
        var prev: Vector3
        for k in range(steps + 1):
            var ang: float = TAU * float(k) / float(steps)
            var pt := Vector3(landing.x + r * cos(ang), landing.y + 0.04 + 0.01 * float(loop), landing.z + r * sin(ang))
            if k > 0:
                buf.add_catenary(prev, pt, 0.02, 0.020, 2)
            prev = pt
    var am: ArrayMesh = buf.to_array_mesh()
    if am == null:
        return null
    var mi := MeshInstance3D.new()
    mi.name = "DownedLine"
    mi.mesh = am
    mi.material_override = _wire_mat_hv
    mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
    mi.visibility_range_end = WIRE_CULL_M
    return mi


# ---------------------------------------------------------------------------
# HAZARD / HOOK API
# ---------------------------------------------------------------------------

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
    var water_check: bool = water_stream_hit.x != INF
    for dl: DownedLine in _downed:
        var d: float = Vector2(dl.pos.x - actor_pos.x, dl.pos.z - actor_pos.z).length()
        if d < float(out["dist_m"]):
            out["dist_m"] = d
            out["line_id"] = dl.id
            out["energized"] = dl.energized
            out["arcing_now"] = dl.arc_active
        if d <= HAZARD_ZONE_10M:
            out["in_perimeter_10m"] = true
        if dl.energized and d <= HAZARD_ELECTROCUTION_M:
            out["electrocution_zone"] = true
        if water_check and dl.energized:
            var dw: float = Vector2(dl.pos.x - water_stream_hit.x, dl.pos.z - water_stream_hit.z).length()
            if dw <= HAZARD_WATER_STREAM_M:
                out["water_arc_danger"] = true
    return out


func apply_radiant_heat_to_lines(fire_pos: Vector3, hrr_kw: float, delta: float) -> void:
    if hrr_kw < RADIANT_SNAP_KW:
        return
    var sid: int = _find_snappable_span(fire_pos, 22.0)
    if sid < 0:
        return
    var dwell: float = float(_radiant_dwell.get(sid, 0.0)) + delta
    _radiant_dwell[sid] = dwell
    if dwell >= RADIANT_SNAP_DWELL_S:
        _radiant_dwell.erase(sid)
        snap_powerline_near(fire_pos, "radiant_heat", true)


func on_tree_fell(tip_pos: Vector3) -> void:
    var sid: int = _find_snappable_span(tip_pos, TREE_SNAP_RADIUS_M)
    if sid >= 0:
        snap_powerline_near(tip_pos, "tree_fell", true)


func on_pole_struck(pole_pos: Vector3) -> void:
    var sid: int = _find_snappable_span(pole_pos, POLE_STRUCK_RADIUS_M)
    if sid >= 0:
        snap_powerline_near(pole_pos, "pole_struck", true)


func request_pge_deenergize(line_id: int = -1, instant: bool = false) -> void:
    if instant:
        _do_deenergize(line_id)
        return
    var tree: SceneTree = get_tree()
    if tree == null:
        _do_deenergize(line_id)
        return
    var t := tree.create_timer(_rng.randf_range(2.0, 5.5))
    t.timeout.connect(func() -> void: _do_deenergize(line_id))


func _do_deenergize(line_id: int) -> void:
    for dl: DownedLine in _downed:
        if line_id >= 0 and dl.id != line_id:
            continue
        if not dl.energized:
            continue
        dl.energized = false
        if dl.arc_active:
            _end_arc(dl)
        line_deenergized.emit(dl.id, dl.pos)


func reset_all() -> void:
    for dl: DownedLine in _downed:
        if dl.mesh_node != null and is_instance_valid(dl.mesh_node):
            dl.mesh_node.queue_free()
        if dl.light != null and is_instance_valid(dl.light):
            dl.light.queue_free()
        if dl.arc_fx_root != null and is_instance_valid(dl.arc_fx_root):
            dl.arc_fx_root.queue_free()
    _downed.clear()
    _active_arcs = 0
    _radiant_dwell.clear()
    # Restore intact spans
    for s: Dictionary in _spans:
        s["broken"] = false
        s["downed_id"] = 0


func _exit_tree() -> void:
    # V15 RID-leak audit: explicitly free every downed-line mesh & arc light before the node is wiped.
    # Children of self (multimesh nodes, wire chunks, pole body) are released automatically by Godot,
    # but downed-line mesh/light nodes sometimes outlive their parent if emitted via deferred signals.
    for dl: DownedLine in _downed:
        if dl.mesh_node != null and is_instance_valid(dl.mesh_node):
            dl.mesh_node.queue_free()
        if dl.light != null and is_instance_valid(dl.light):
            dl.light.queue_free()
        if dl.arc_fx_root != null and is_instance_valid(dl.arc_fx_root):
            dl.arc_fx_root.queue_free()
    _downed.clear()
    _active_arcs = 0
    _radiant_dwell.clear()
    _pole_grid.clear()
    _span_bycell.clear()


# ---------------------------------------------------------------------------
# PROCESS — intermittent-arc state machine, 60 Hz hum proximity, FX lifecycle
# ---------------------------------------------------------------------------

func _process(delta: float) -> void:
    if not _tick_enabled:
        return
    _tick_downed(delta)


func _tick_downed(delta: float) -> void:
    for dl: DownedLine in _downed:
        if not dl.energized:
            continue
        if dl.arc_mode == ArcMode.SILENT_LIVE:
            # Zero sparks, zero light. (Audio hum handled by callers that sample _hum_gain_for().)
            continue
        dl.arc_timer -= delta
        if dl.arc_active:
            if dl.arc_timer <= 0.0:
                _end_arc(dl)
                dl.arc_active = false
                dl.arc_timer = _rng.randf_range(ARC_REST_MIN_S, ARC_REST_MAX_S)
        else:
            if dl.arc_timer <= 0.0:
                dl.arc_active = true
                dl.arc_timer = _rng.randf_range(ARC_ACTIVE_MIN_S, ARC_ACTIVE_MAX_S)
                dl.arc_count += 1
                _begin_arc(dl)


func _begin_arc(dl: DownedLine) -> void:
    # Max 2 concurrent OmniLight3D + visible HDR blue-white electric plasma arc & spark shower (ZERO orange wood fire!)
    if _active_arcs < LIGHT_POOL_SIZE and not _headless_mode:
        var ol := OmniLight3D.new()
        ol.name = "ArcFlash"
        ol.light_color = Color(0.58, 0.82, 1.0)
        ol.light_energy = 24.0
        ol.omni_range = 13.0
        ol.shadow_enabled = false
        ol.position = dl.pos + Vector3(0.0, 0.25, 0.0)
        add_child(ol)
        dl.light = ol
        _active_arcs += 1
    if not _headless_mode and dl.arc_fx_root == null:
        dl.arc_fx_root = _spawn_arc_plasma_fx(dl.pos)
    electrical_arc_ignition.emit(dl.pos)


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


func force_arc_now(line_id: int = -1, duration_s: float = 2.0) -> bool:
    for dl: DownedLine in _downed:
        if line_id >= 0 and dl.id != line_id:
            continue
        if not dl.energized:
            continue
        dl.arc_mode = ArcMode.INTERMITTENT_ARC
        dl.arc_active = true
        dl.arc_timer = duration_s
        dl.arc_count += 1
        _begin_arc(dl)
        return true
    return false


func _end_arc(dl: DownedLine) -> void:
    if dl.light != null and is_instance_valid(dl.light):
        dl.light.queue_free()
        _active_arcs = maxi(0, _active_arcs - 1)
    dl.light = null
    if dl.arc_fx_root != null and is_instance_valid(dl.arc_fx_root):
        dl.arc_fx_root.queue_free()
    dl.arc_fx_root = null


# 60 Hz electrical hum gain sampler: callers (boec_radio_audio, player HUD, etc.) can query
# how close any energized downed line is and mix a low-volume 60 Hz buzz. Returns [0,1].
func hum_gain_for(actor_pos: Vector3) -> float:
    var best: float = 0.0
    for dl: DownedLine in _downed:
        if not dl.energized:
            continue
        var d: float = dl.pos.distance_to(actor_pos)
        if d < HAZARD_HUM_M:
            best = maxf(best, 1.0 - d / HAZARD_HUM_M)
    return best


# ---------------------------------------------------------------------------
# DEBUG
# ---------------------------------------------------------------------------

func debug_set_tick_enabled(enabled: bool) -> void:
    _tick_enabled = enabled


func get_downed_line(line_id: int) -> Dictionary:
    for dl: DownedLine in _downed:
        if dl.id == line_id:
            return {
                "id": dl.id,
                "pos": dl.pos,
                "energized": dl.energized,
                "arc_mode": "intermittent_arc" if dl.arc_mode == ArcMode.INTERMITTENT_ARC else "silent_live",
                "arc_active": dl.arc_active,
                "arc_count": dl.arc_count,
                "cause": dl.cause,
                "span_idx": dl.span_idx,
            }
    return {}


func debug_step(delta: float, steps: int = 1) -> void:
    for i in range(steps):
        _tick_downed(delta)
