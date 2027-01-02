class_name ModularHoseSystem
extends Node3D
## V11-B1 MODULAR HOSE, COUPLING & HYDRANT OPERATIONS
##   - Any Portland Water Bureau hydrant: spin the cap off, couple supply hose, open the stem valve with the hydrant wrench
##   - Rear bed: 600 ft of 3"/5" supply hose. Pull an end, couple it, break it at the bed, take the other end to the next port
##   - Two 200 ft 1.75" preconnects handed out by Engine9Compartments
##   - Hose lies where the firefighter walked, in 50 ft sections that can be broken and re-coupled at every joint
##
## A hose line is one polyline with two ends. Each end is on the rig, in a hand, on the ground, on a hydrant or on a pump port.
## The moving end is always `b`. Joining two lines merges them, breaking a joint splits one.
## Mesh vertices sit on the centreline and the shader adds the cross-section, so charging a line costs no rebuild. Only the
## last few metres behind a walking firefighter are re-meshed, and _process sleeps while nothing is deployed.
##
## WIRING (main.gd): call interact() BEFORE Engine9Compartments.interact(), and get_prompt_for_player() in the same order.
##   Result keys beyond the basic contract: `unequip` = true when the hands are now empty (free the old visual).
##   Actions named "need_*" are advice ("hint": true in the prompt): not consumed, so let the compartments answer first and
##   show `msg` if nothing else used the key.
##   handle_tool_dropped() goes first in player.tool_dropped; restock the rig only when it returns consumed = false.
##   Call update_held_hose() every frame while "hoseline" or "supply_hose" is equipped, then limit_player_position().

signal hose_event(msg: String)                 ## Something happened without a key press, e.g. driving off broke a coupling
signal held_end_lost(tool_id: String)          ## The held end was left behind (fast travel). Unequip the tool.
signal supply_changed(flowing: bool, psi: float)

const DIR := "res://assets_v4/"
const WRENCH := "hydrant_wrench"
const SUPPLY := "supply_hose"
const SUPPLY_NAME := "3\"/5\" Supply Hose"
const HOSELINES := ["hoseline", "hoseline_1", "hoseline_2"]
const LINE_NAMES := {"preconnect_1": "200ft 1.75\" Preconnect #1 (Red)", "preconnect_2": "200ft 1.75\" Preconnect #2 (Blue)"}

const HYDRANT_REACH_M := 4.5                   # Widened ~40% with magnetic distance + camera-facing priority
const HYDRANT_PSI := 65.0
const CHARGED_PSI := 20.0
const SECTION_M := 15.24                       # 50 ft
const PRECONNECT_M := 61.0                     # 200 ft
const SUPPLY_BED_M := 182.88                   # 600 ft
# V16 Phase 4C: Authentic PF&R 100-ft shoulder-loaded Minute-Man / flat attack hose pack (8 folds x 3.81 m)
const SHOULDER_LOAD_M := 30.48
const SHOULDER_FOLDS := 8
const SHOULDER_FOLD_M := 3.81
const SHOULDER_PAYOUT_STEP_M := 0.50
const SHOULDER_AUTO_DROP_RATIO := 0.02
const LAY_HEIGHT := 0.055
const PRESSURE_SWELL := 1.32
const TAIL_REACH_M := 3.9                      # Widened ~39% for effortless rear bed pickup
const PORT_REACH_OUT_CARRY := 2.65             # Widened ~39% (was 1.9 m)
const PORT_REACH_ALONG_CARRY := 1.60           # Widened ~39% (was 1.15 m)
const PORT_REACH_OUT_WRENCH := 2.10            # Widened ~40% (was 1.5 m)
const PORT_REACH_ALONG_WRENCH := 0.72          # Widened with camera-facing disambiguation
const GROUND_JOIN_REACH_M := 2.10              # Widened ~40% (was 1.5 m)
const GROUND_PICKUP_REACH_M := 1.95            # Widened ~39% (was 1.4 m)
const GROUND_MATE_REACH_M := 1.68              # Widened ~40% (was 1.2 m)
const JOINT_BREAK_REACH_M := 1.55              # Widened ~41% (was 1.1 m)
const SNAP_PULSE_TIME := 0.28                  # Crisp spring-in glow/rotation confirmation pulse
const RECOIL_MAX_PSI := 250.0

# Hydrant model (fire_hydrant_real.glb, drawn 0.14 m above the GIS point). The steamer port faces -Z.
const HYD_BASE_Y := 0.14
const HYD_PORT := Vector3(0.0, 0.460, -0.215)
const HYD_STEM := Vector3(0.0, 0.888, 0.0)
const HYD_HANG := Vector3(0.155, 0.270, -0.155)
const CAP_TIME := 1.55
const VALVE_TIME := 1.5

# Pump connections in Engine 9 visual_pivot space (driver side = -X). Positions match e9_pump_panel_aaa.glb.
const PORTS := {
	"steamer_intake": {"label": "Engine 9 Steamer Intake", "pos": Vector3(-1.205, 0.998, -1.010), "dir": Vector3(-1, 0, 0), "intake": true},
	"discharge_3": {"label": "Engine 9 Discharge #3", "pos": Vector3(-1.180, 0.998, -0.795), "dir": Vector3(-1, 0, 0), "intake": false},
	"discharge_4": {"label": "Engine 9 Discharge #4", "pos": Vector3(1.150, 1.000, -0.800), "dir": Vector3(1, 0, 0), "intake": false},
}
const CROSSLAY_Z := {"preconnect_1": 0.188, "preconnect_2": 0.532}
const BED_X := -0.62
const TAIL_Z := 4.715
const RIG_HALF := Vector2(1.34, 4.92)
const ENGINE_SLACK_M := 2.5                    # Engine 9 may creep this far before a connected line lets go

# Path and mesh
const STEP_M := 0.75
const LAG_M := 1.15                            # Hose touches down this far behind the hand
const CHUNK := 10                              # Control points per mesh chunk
const SUBDIV := 4
const SIDES := 8
const SNAKE_AMP := 0.13
const SNAKE_K := 1.55

const HOSE_SHADER := "
shader_type spatial;
uniform sampler2D weave : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 tint : source_color = vec3(0.7, 0.05, 0.05);
uniform float radius = 0.022;
uniform float press : hint_range(0.0, 1.0) = 0.0;
uniform float swell = 1.32;
uniform float snake = 0.13;
uniform float snake_k = 1.55;
uniform float lay_height = 0.055;
void vertex() {
	// VERTEX = centreline, NORMAL = radial direction, UV2 = horizontal across-vector
	// COLOR: r = resting on the ground, g = round where it enters a coupling, b = slack allowance
	float s = UV.y;
	float full = max(press, COLOR.g);
	float r = radius * mix(1.0, swell, press);
	r *= 1.0 + press * 0.016 * sin(s * 7.0 - TIME * 19.0);
	float rx = r * mix(1.30, 1.0, full);
	float ry = r * mix(0.50, 1.0, full);
	vec3 side = vec3(UV2.x, 0.0, UV2.y);
	vec3 c = VERTEX;
	c += side * (COLOR.b * snake * mix(1.0, 0.16, press) * sin(s * snake_k));
	c += side * (press * COLOR.r * 0.0020 * sin(s * 23.0 - TIME * 61.0));
	c.y += (ry - lay_height) * COLOR.r;
	float lat = dot(NORMAL, side);
	vec3 rest = NORMAL - side * lat;
	VERTEX = c + side * (lat * rx) + rest * ry;
	NORMAL = normalize(side * (lat / rx) + rest / ry);
	UV = vec2(UV.x * 2.0, s * 9.0);
}
void fragment() {
	float w = texture(weave, UV).r;
	ALBEDO = tint * w;
	ROUGHNESS = mix(0.90, 0.72, press);
	SPECULAR = 0.35;
}
"


class HoseEnd:
	var state: String = "ground"     # ground, held, bed, crosslay, port, hydrant
	var port: String = ""            # PORTS key, or the preconnect id for a crosslay end
	var hydrant: int = -1
	var side: int = -1               # crosslay: side of the rig the line came off

	static func make(st: String, port_id := "", hyd := -1, side_i := -1) -> HoseEnd:
		var e := HoseEnd.new()
		e.state = st; e.port = port_id; e.hydrant = hyd; e.side = side_i
		return e

	func on_rig() -> bool:
		return state == "bed" or state == "crosslay" or state == "port"


class HoseLine:
	var id: int
	var kind: String                 # "attack" or "supply"
	var line_id: String = ""         # preconnect_1 / preconnect_2 for attack lines
	var max_len: float
	var a: HoseEnd
	var b: HoseEnd
	var pts := PackedVector3Array()  # Ground waypoints, a to b
	var ss := PackedFloat32Array()   # Arc position of each waypoint. Never changes for hose that lies still
	var joints := PackedFloat32Array()
	var psi: float = 0.0
	var press: float = 0.0
	var radius: float
	var rig_at: Transform3D          # Engine 9 when this line was connected to it
	# Control points = lead from end a + pts + lead to end b
	var cp := PackedVector3Array()
	var cs := PackedFloat32Array()
	var n_a: int = 0
	var n_b: int = 0
	var root: Node3D
	var mat: ShaderMaterial
	var chunks: Array[MeshInstance3D] = []
	var mm_f: MultiMeshInstance3D
	var mm_m: MultiMeshInstance3D
	var nozzle: Node3D               # Nozzle lying on the ground at end b
	# V16 Phase 4C: 100-ft shoulder-loaded Minute-Man payout state
	var shoulder_carrying: bool = false
	var shoulder_paid_out_m: float = 0.0
	var shoulder_last_folds: int = 0
	var shoulder_anchor_pos: Vector3 = Vector3.ZERO
	var shoulder_anchor_valid: bool = false
	var shoulder_color: Color = Color(0.88, 0.72, 0.14)

	func length() -> float:
		return cs[cs.size() - 1] - cs[0] if cs.size() > 1 else 0.0

	func charged() -> bool:
		return psi >= 20.0

	func end_of(state: String) -> HoseEnd:
		return a if a.state == state else (b if b.state == state else null)


class Hydrant:
	var index: int
	var pos: Vector3                 # Base of the hydrant model
	var uncapped: bool = false
	var valve_open: bool = false
	var line: HoseLine
	var root: Node3D
	var cap: Node3D
	var chain: Node3D
	var port: Node3D
	var nut: Node3D
	var cap_t: float = -1.0          # Seconds into the animation, -1 = idle
	var valve_t: float = -1.0
	var nut_yaw: float = 0.0
	var snap_t: float = -1.0         # Brief 0.28 s spring-in pulse on cap/port/stem nut
	var snap_part: String = ""       # "port" or "stem"


var world_data: WorldData
var engine9: Engine9Controller
var compartments: Engine9Compartments
var audio_mgr: SimAudioManager

var lines: Array[HoseLine] = []
var held_line: HoseLine = null
var hydrant_states: Dictionary = {}      # index in world_data.hydrants -> Hydrant
var last_msg: String = ""

var _pressures: Dictionary = {}
var _next_id: int = 1
var _wrench_pocketed: bool = false       # Wrench rides in the coat while both hands carry hose
var _at_limit: bool = false
var _was_flowing: bool = false
var _is_spraying_held: bool = false
var _hud_visible: bool = true
var _sim_hud_ref: Node = null
var _sim_hud_checked: bool = false
var _ff_char: Node3D = null
var _hand: Vector3 = Vector3.INF
var _rig_last: Transform3D
var _meshes: Dictionary = {}
var _shader: Shader
var _weave: ImageTexture
var _brass: StandardMaterial3D
var _dark: StandardMaterial3D
var _wrench_fx: Node3D
var _wrench_fx_model: Node3D
var _snap_pulses: Array[Dictionary] = []
var _idx := PackedInt32Array()
var _ring := PackedVector2Array()
var _sfx: Array[AudioStreamPlayer3D] = []
var _sfx_i: int = 0
var _snd: Dictionary = {}

# Compact Diegetic Floating Nozzle Telemetry Pill (shown ONLY while holding a pressurized attack hoseline)
var _nozzle_ui_layer: CanvasLayer = null
var _nozzle_pill: PanelContainer = null
var _nozzle_pill_style: StyleBoxFlat = null
var _nozzle_dot: ColorRect = null
var _nozzle_line_lbl: Label = null
var _nozzle_state_lbl: Label = null
var _nozzle_psi_lbl: Label = null
var _nozzle_gpm_lbl: Label = null
var _nozzle_slack_lbl: Label = null
var _nozzle_bar: ProgressBar = null
var _nozzle_bar_fill: StyleBoxFlat = null
var _nozzle_telemetry_cache: Dictionary = {
	"visible": false, "line_id": "", "psi": 0.0, "gpm": 0.0, "slack_ft": 0.0, "max_ft": 0.0, "flowing": false, "band": "off"
}


# =============================================================================
# SETUP
# =============================================================================

func setup(wd: WorldData, engine9_ref: Engine9Controller, comp_ref: Engine9Compartments, audio_ref: SimAudioManager) -> void:
	world_data = wd
	engine9 = engine9_ref
	compartments = comp_ref
	audio_mgr = audio_ref
	name = "ModularHoseSystem"
	_rig_last = _rig()
	_shader = Shader.new()
	_shader.code = HOSE_SHADER
	_weave = Engine9Compartments._jacket_texture(Color.WHITE)
	_brass = StandardMaterial3D.new()
	_brass.albedo_color = Color(0.85, 0.62, 0.26)
	_brass.metallic = 1.0
	_brass.roughness = 0.20
	_dark = StandardMaterial3D.new()
	_dark.albedo_color = Color(0.015, 0.015, 0.017)
	_dark.roughness = 0.9
	for j in range(SIDES + 1):
		_ring.append(Vector2(cos(TAU * j / SIDES), sin(TAU * j / SIDES)))
	for i in range(CHUNK * SUBDIV):
		for j in range(SIDES):
			var q := i * (SIDES + 1) + j
			_idx.append_array([q, q + 1, q + SIDES + 1, q + 1, q + SIDES + 2, q + SIDES + 1])
	_bake_audio()
	if compartments:
		compartments.external_hose = true
		if not compartments.hoseline_taken.is_connected(_on_preconnect_taken):
			compartments.hoseline_taken.connect(_on_preconnect_taken)
			compartments.hoseline_returned.connect(_on_preconnect_returned)
	_build_discharge_4()
	_build_nozzle_telemetry_ui()
	set_process(false)
	print("[Modular Hose] %d hydrants, %.0f m supply bed, 2 x %.0f m preconnects" % [
		world_data.hydrants.size() if world_data else 0, SUPPLY_BED_M, PRECONNECT_M])


func _rig() -> Transform3D:
	if engine9 and engine9.visual_pivot and engine9.visual_pivot.is_inside_tree():
		return engine9.visual_pivot.global_transform
	return engine9.transform if engine9 else Transform3D.IDENTITY


func _glb(file: String) -> Dictionary:
	## Object name -> Mesh. Reads the raw GLB when the editor has not imported it yet.
	if _meshes.has(file):
		return _meshes[file]
	var out := {}
	var path := DIR + file
	var inst: Node = null
	if ResourceLoader.exists(path):
		inst = (load(path) as PackedScene).instantiate()
	elif FileAccess.file_exists(path):
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(path, st) == OK:
			inst = doc.generate_scene(st)
	if inst:
		for n in inst.find_children("*", "MeshInstance3D", true, false):
			out[String(n.name)] = (n as MeshInstance3D).mesh
		inst.free()
	else:
		push_warning("ModularHoseSystem: missing asset " + path)
	_meshes[file] = out
	return out


func _mesh_node(parent: Node3D, mesh: Mesh, pos := Vector3.ZERO, mat: Material = null) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = 65.0
	parent.add_child(mi)
	return mi


func _cylinder(parent: Node3D, radius: float, height: float, pos: Vector3, mat: Material, sides := 24) -> MeshInstance3D:
	var c := CylinderMesh.new()
	c.top_radius = radius
	c.bottom_radius = radius
	c.height = height
	c.radial_segments = sides
	c.rings = 1
	return _mesh_node(parent, c, pos, mat)


func _build_discharge_4() -> void:
	## The panel model only has driver-side ports, so give #4 a real fitting on the officer side.
	if engine9 == null or engine9.visual_pivot == null:
		return
	var n := Node3D.new()
	n.name = "Discharge_4_Port"
	n.position = PORTS.discharge_4.pos
	n.rotation.z = -PI * 0.5                    # +Y points out of the body
	engine9.visual_pivot.add_child(n)
	for q: Array in [[0.072, 0.014, -0.082, _brass], [0.046, 0.080, -0.042, _brass], [0.036, 0.004, 0.000, _dark]]:
		_cylinder(n, q[0], q[1], Vector3(0.0, q[2], 0.0), q[3]).layers = 2


# =============================================================================
# PUBLIC STATE
# =============================================================================

func is_hydrant_supply_flowing() -> bool:
	for l in lines:
		if l.kind != "supply":
			continue
		var hyd := l.end_of("hydrant")
		var port := l.end_of("port")
		if hyd and port and PORTS[port.port].intake:
			var h: Hydrant = hydrant_states[hyd.hydrant]
			if h.uncapped and h.valve_open:
				return true
	return false


func get_hydrant_supply_psi() -> float:
	return HYDRANT_PSI if is_hydrant_supply_flowing() else 0.0


func get_held_line_discharge_id() -> String:
	return _discharge_of(held_line) if held_line else ""


func set_discharge_pressures(pressures: Dictionary) -> void:
	_pressures = pressures
	_update_pressures()


func is_hose_at_limit() -> bool:
	return held_line != null and _at_limit


func get_nozzle_recoil_strength() -> float:
	## Returns 0.0..1.0 recoil strength scaled linearly by live nozzle PSI while spraying
	## (physically matching nozzle reaction force R ~ NP). Ready for player_controller.apply_tool_impact_feedback().
	if held_line == null or held_line.kind != "attack" or not _is_spraying_held:
		return 0.0
	if held_line.psi < 1.0:
		return 0.0
	return clampf(held_line.psi / RECOIL_MAX_PSI, 0.0, 1.0)


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	_update_nozzle_telemetry()


func is_nozzle_telemetry_visible() -> bool:
	return bool(_nozzle_telemetry_cache.get("visible", false))


func get_nozzle_telemetry_data() -> Dictionary:
	return _nozzle_telemetry_cache.duplicate()


func get_active_snap_pulse_count() -> int:
	return _snap_pulses.size()


## Optional explicit binding for tests or custom rigs; automatically discovered from the parent scene otherwise.
func set_firefighter_character(ff: Node3D) -> void:
	_ff_char = ff
	_sync_shoulder_visual()


## Live 100-ft PF&R Minute-Man shoulder-load state for HUD feedback & automated verification.
func get_shoulder_load_state() -> Dictionary:
	if held_line != null and held_line.kind == "attack" and held_line.shoulder_carrying:
		var paid := clampf(held_line.shoulder_paid_out_m, 0.0, SHOULDER_LOAD_M)
		var rem := clampf(1.0 - paid / SHOULDER_LOAD_M, 0.0, 1.0)
		return {
			"carrying": true,
			"remaining_ratio": rem,
			"folds_remaining": _calc_folds_remaining(rem, true),
			"paid_out_m": paid,
			"total_load_m": SHOULDER_LOAD_M,
		}
	var last_paid := clampf(held_line.shoulder_paid_out_m, 0.0, SHOULDER_LOAD_M) if (held_line != null and held_line.kind == "attack") else 0.0
	return {
		"carrying": false,
		"remaining_ratio": 0.0,
		"folds_remaining": 0,
		"paid_out_m": last_paid,
		"total_load_m": SHOULDER_LOAD_M,
	}


## Cleanly drop any remaining shoulder-loaded fold onto the pavement and bring the pistol-grip nozzle into hands.
func drop_shoulder_load(reason: String = "manual") -> bool:
	if held_line == null or not held_line.shoulder_carrying:
		return false
	_drop_shoulder_load(held_line, reason)
	return true


static func _calc_folds_remaining(remaining_ratio: float, carrying: bool) -> int:
	if not carrying or remaining_ratio <= 0.0:
		return 0
	return clampi(roundi(clampf(remaining_ratio, 0.0, 1.0) * float(SHOULDER_FOLDS)), 1, SHOULDER_FOLDS)


func _get_firefighter() -> Node3D:
	if is_instance_valid(_ff_char):
		return _ff_char
	var p := get_parent()
	if p != null:
		var pl = p.get("player")
		if pl is Object:
			var ch = (pl as Object).get("character")
			if ch is Node3D and (ch as Node3D).has_method("set_shoulder_hose_load"):
				_ff_char = ch as Node3D
				return _ff_char
		for nm: String in ["FirefighterVisual", "FirefighterCharacterAAA"]:
			var found := p.find_child(nm, true, false)
			if found is Node3D and found.has_method("set_shoulder_hose_load"):
				_ff_char = found as Node3D
				return _ff_char
	return null


func _sync_shoulder_visual() -> void:
	var ff := _get_firefighter()
	if not is_instance_valid(ff) or not ff.has_method("set_shoulder_hose_load"):
		return
	if held_line != null and held_line.kind == "attack" and held_line.shoulder_carrying:
		var rem := clampf(1.0 - held_line.shoulder_paid_out_m / SHOULDER_LOAD_M, 0.0, 1.0)
		ff.call("set_shoulder_hose_load", true, rem, held_line.shoulder_color)
	else:
		ff.call("set_shoulder_hose_load", false, 0.0, Color(0.88, 0.72, 0.14))


func _drop_shoulder_load(l: HoseLine, reason: String) -> void:
	if not l.shoulder_carrying:
		return
	l.shoulder_carrying = false
	l.shoulder_last_folds = 0
	if reason == "depleted":
		l.shoulder_paid_out_m = SHOULDER_LOAD_M
	_sync_shoulder_visual()
	if reason != "reset" and reason != "stow":
		_play("shoulder_drop", _hand if _hand != Vector3.INF else l.pts[l.pts.size() - 1])
	if l.pts.size() >= 1 and l == held_line:
		_controls(l)
		_rebuild(l, maxi(l.cp.size() - l.n_b - 6, 0))
	if reason == "depleted":
		_notify("100 ft Minute-Man shoulder load deployed — pistol-grip nozzle in hands!")
	elif reason == "charged":
		_notify("Line charged — remaining shoulder fold dropped, nozzle ready!")
	elif reason == "nozzle_open":
		_notify("Shoulder load dropped — pistol-grip nozzle in hands!")
	_update_pressures()


func get_hose_path(line_id: String) -> PackedVector3Array:
	## Ground waypoints of a line, by preconnect id or the numeric id from get_status_summary().
	for l in lines:
		if l.line_id == line_id or str(l.id) == line_id:
			return l.pts
	return PackedVector3Array()


func get_status_summary() -> Dictionary:
	var ls: Array[Dictionary] = []
	for l in lines:
		ls.append({
			"id": l.id, "kind": l.kind, "line_id": l.line_id, "length_m": l.length(), "length_ft": l.length() / 0.3048,
			"max_m": l.max_len, "psi": l.psi, "pressurized": l.charged(), "radius_m": l.radius * (PRESSURE_SWELL if l.charged() else 1.0),
			"waypoints": l.pts.size(), "joints": l.joints.size(), "end_a": _end_text(l.a), "end_b": _end_text(l.b), "held": l == held_line})
	var open := 0
	var uncapped := 0
	for h: Hydrant in hydrant_states.values():
		uncapped += int(h.uncapped)
		open += int(h.valve_open)
	return {
		"supply_flowing": is_hydrant_supply_flowing(), "supply_psi": get_hydrant_supply_psi(), "held_discharge_id": get_held_line_discharge_id(),
		"at_limit": is_hose_at_limit(), "held_length_m": held_line.length() if held_line else 0.0, "lines": ls,
		"hydrants_uncapped": uncapped, "hydrants_open": open, "supply_bed_m": SUPPLY_BED_M - _supply_used(), "wrench_pocketed": _wrench_pocketed,
		"last_msg": last_msg}


func _end_text(e: HoseEnd) -> String:
	match e.state:
		"port", "crosslay":
			return e.port
		"hydrant":
			return "hydrant_%d" % e.hydrant
	return e.state


func _discharge_of(l: HoseLine) -> String:
	for e: HoseEnd in [l.a, l.b]:
		if e.state == "crosslay" or (e.state == "port" and not PORTS[e.port].intake):
			return e.port
	return ""


func _update_pressures() -> void:
	for l in lines:
		var psi := float(_pressures.get(_discharge_of(l), 0.0))
		var hyd := l.end_of("hydrant")
		if hyd and (hydrant_states[hyd.hydrant] as Hydrant).valve_open:
			psi = maxf(psi, HYDRANT_PSI)
		if l.shoulder_carrying:
			# Keep flat Minute-Man accordion bundle dry on shoulder until 100 ft pays out or player opens nozzle/drops load
			l.psi = 0.0
		else:
			l.psi = psi
		if l.press != (1.0 if l.charged() else 0.0):
			set_process(true)
	var flowing := is_hydrant_supply_flowing()
	if flowing != _was_flowing:
		_was_flowing = flowing
		supply_changed.emit(flowing, get_hydrant_supply_psi())
	_update_nozzle_telemetry()


func _supply_used() -> float:
	var used := 0.0
	for l in lines:
		if l.kind == "supply":
			used += l.length() if l.end_of("bed") else l.max_len
	return minf(used, SUPPLY_BED_M)


func _update_bed_load() -> void:
	if compartments:
		compartments.set_rear_bed_load(1.0 - _supply_used() / SUPPLY_BED_M)


# =============================================================================
# PROMPTS & INTERACTION
# =============================================================================

func get_prompt_for_player(player_pos: Vector3, equipped_tool_id: String, aim_dir: Vector3 = Vector3.ZERO) -> Dictionary:
	_sync_held(equipped_tool_id)
	var r := _resolve(player_pos, equipped_tool_id, aim_dir)
	return {"found": r.action != "", "prompt": r.prompt, "action": r.action, "hint": String(r.action).begins_with("need_")}


func interact(player_pos: Vector3, equipped_tool_id: String, aim_dir: Vector3 = Vector3.ZERO) -> Dictionary:
	_sync_held(equipped_tool_id)
	var out := _result()
	var r := _resolve(player_pos, equipped_tool_id, aim_dir)
	if r.action == "":
		return out
	out.did = r.action
	out.msg = r.get("msg", "")
	if String(r.action).begins_with("need_"):      # advice only: leave the key press for the rig, in case it is parked right here
		last_msg = out.msg
		return out
	out.consumed = true
	var h: Hydrant = _hydrant(r.hydrant) if r.has("hydrant") else null
	match r.action:
		"uncap_hydrant":
			_start_uncap(h)
			out.msg = "HYDRANT UNCAPPED! Couple 3\"/5\" supply hose to the brass steamer port"
		"open_valve", "close_valve":
			h.valve_open = r.action == "open_valve"
			h.valve_t = 0.0
			h.snap_t = 0.0
			h.snap_part = "stem"
			_show_wrench(h.root, HYD_STEM + Vector3(0.0, 0.02, 0.0), true)
			_spawn_snap_pulse(h.pos + HYD_STEM + Vector3(0.0, 0.02, 0.0), Vector3.UP,
				Color(0.28, 0.98, 0.56) if h.valve_open else Color(1.0, 0.66, 0.22), 0.070)
			_play("turn", h.pos + HYD_STEM)
			_play("hiss" if h.valve_open else "drain", h.pos + HYD_PORT)
			_update_pressures()
			set_process(true)
			out.msg = "HYDRANT OPEN — %d PSI supply flowing to Engine 9!" % roundi(HYDRANT_PSI) if h.valve_open else "HYDRANT CLOSED — Supply line drained"
		"couple_hydrant":
			var l := held_line
			h.line = l
			h.snap_t = 0.0
			h.snap_part = "port"
			_connect_b(l, HoseEnd.make("hydrant", "", h.index))
			_spawn_snap_pulse(h.pos + HYD_PORT + Vector3(0.0, 0.0, -0.03), Vector3(0.0, 0.0, -1.0), Color(1.0, 0.84, 0.30), 0.105)
			_play("couple", h.pos + HYD_PORT)
			_empty_hands(out)
			out.msg = "SNAPPED! Supply hose coupled to Hydrant Steamer Port"
			if l.end_of("bed"):
				out.msg += " — break at Rear Bed & couple to Engine 9 Steamer Intake"
		"couple_port":
			var l := held_line
			_connect_b(l, HoseEnd.make("port", r.port))
			var port_w := _rig() * (PORTS[r.port].pos as Vector3)
			var port_d := (_rig().basis * (PORTS[r.port].dir as Vector3)).normalized()
			_spawn_snap_pulse(port_w, port_d, Color(1.0, 0.84, 0.30), 0.095)
			_play("couple", port_w)
			_empty_hands(out)
			out.msg = "SNAPPED! Coupled to %s" % PORTS[r.port].label
			if l.end_of("bed"):
				out.msg += " — break at Rear Bed & run that end to the hydrant"
		"join_sections":
			var join_pt: Vector3 = (r.line as HoseLine).pts[0] if r.at_a else (r.line as HoseLine).pts[(r.line as HoseLine).pts.size() - 1]
			_join(held_line, r.line, r.at_a)
			_spawn_snap_pulse(join_pt + Vector3(0.0, 0.05, 0.0), Vector3.UP, Color(1.0, 0.84, 0.30), 0.088)
			_play("couple", join_pt)
			_empty_hands(out)
			out.msg = "SNAPPED! Hose sections coupled together"
		"drop_end":
			_ground_held_end()
			_play("drop", player_pos)
			_empty_hands(out)
			out.msg = "Hose end set down"
		"repack_supply":
			_remove_line(held_line)
			_play("drop", player_pos)
			_empty_hands(out)
			out.msg = "Supply hose repacked in the rear bed"
		"pull_supply":
			var l := _new_line("supply", HoseEnd.make("bed"), SUPPLY_BED_M - _supply_used())
			_hold(l, _hand_guess(player_pos))
			_play("drag", player_pos)
			_take_supply(out, equipped_tool_id)
			out.msg = "Pulled 3\"/5\" supply hose from Engine 9 Rear Bed (600 ft available)"
		"take_bed_end":
			var l: HoseLine = r.line
			if l.a.state == "bed":
				_flip(l)
			# The next coupling up the load comes off with it, which leaves enough to reach the pump panel
			l.max_len = minf(ceilf((l.length() + 9.0) / SECTION_M) * SECTION_M, SUPPLY_BED_M)
			l.b = HoseEnd.make("ground")
			_hold(l, _hand_guess(player_pos))
			_spawn_snap_pulse(_rig() * Vector3(BED_X, 2.65, TAIL_Z), Vector3.BACK, Color(1.0, 0.82, 0.28), 0.095)
			_play("couple", player_pos)
			_take_supply(out, equipped_tool_id)
			out.msg = "BROKEN AT BED (%d ft) — Couple this end to Engine 9 Steamer Intake" % roundi(l.max_len / 0.3048)
		"uncouple_hydrant", "uncouple_port":
			var snap_at := h.pos + HYD_PORT if h != null else player_pos + Vector3(0.0, 0.9, 0.0)
			if r.action == "uncouple_port" and r.has("port") and PORTS.has(r.port):
				snap_at = _rig() * (PORTS[r.port].pos as Vector3)
			_detach_and_hold(r.line, r.end_state, player_pos)
			_spawn_snap_pulse(snap_at, Vector3.UP, Color(1.0, 0.62, 0.24), 0.090)
			_play("couple", snap_at)
			if (r.line as HoseLine).kind == "attack":
				_ground_held_end()                 # an attack section has no nozzle to carry
			else:
				_take_supply(out, equipped_tool_id)
			out.msg = "UNCOUPLED — Brass coupling broken cleanly"
		"pick_up_end":
			var l: HoseLine = r.line
			if r.at_a:
				_flip(l)
			_hold(l, _hand_guess(player_pos))
			_play("drag", player_pos)
			if l.nozzle:
				l.nozzle.queue_free()
				l.nozzle = null
				out.equip_tool_id = "hoseline"
				out.equip_tool_name = LINE_NAMES[l.line_id]
				if compartments:
					compartments.active_line_id = l.line_id
					out.equip_node = compartments.make_hand_nozzle(l.line_id)
			else:
				_take_supply(out, equipped_tool_id)
			out.msg = "Picked up " + (LINE_NAMES[l.line_id] if l.kind == "attack" else SUPPLY_NAME)
		"couple_sections":
			var couple_pt: Vector3 = (r.line as HoseLine).pts[0] if r.at_a else (r.line as HoseLine).pts[(r.line as HoseLine).pts.size() - 1]
			_join_ground(r.line, r.at_a, r.line2, r.at_a2)
			_spawn_snap_pulse(couple_pt + Vector3(0.0, 0.05, 0.0), Vector3.UP, Color(1.0, 0.84, 0.30), 0.085)
			_play("couple", couple_pt)
			out.msg = "SNAPPED! Hose sections coupled together"
		"break_joint":
			var break_pt: Vector3 = _point_at(r.line, r.s)[0] as Vector3
			_split(r.line, r.s)
			_spawn_snap_pulse(break_pt + Vector3(0.0, 0.05, 0.0), Vector3.UP, Color(1.0, 0.62, 0.24), 0.085)
			_play("couple", break_pt)
			out.msg = "COUPLING BROKEN — Two hose ends on the ground"
	_update_pressures()
	_update_bed_load()
	_update_nozzle_telemetry()
	last_msg = out.msg
	return out


func handle_tool_dropped(tool_id: String, _world_pos: Vector3) -> Dictionary:
	## Q / drop: the hose end stays where it fell and can be picked up again. consumed = false: not a hose, restock it on the rig.
	var out := _result()
	if held_line == null or not (tool_id == SUPPLY or tool_id in HOSELINES):
		return out
	if held_line.shoulder_carrying:
		_drop_shoulder_load(held_line, "dropped")
	_ground_held_end()
	_empty_hands(out)
	out.unequip = false                            # the player controller already emptied the hands
	out.consumed = true
	out.did = "drop_end"
	out.msg = "Hose end set down"
	last_msg = out.msg
	return out


func reset_all() -> void:
	## Everything back on the rig, every hydrant capped.
	for l: HoseLine in lines.duplicate():
		_remove_line(l)
	for h: Hydrant in hydrant_states.values():
		h.root.queue_free()
	hydrant_states.clear()
	for sp: Dictionary in _snap_pulses:
		if is_instance_valid(sp.get("root")):
			(sp["root"] as Node3D).queue_free()
	_snap_pulses.clear()
	_wrench_fx = null
	_is_spraying_held = false
	if compartments:
		for id: String in LINE_NAMES:
			compartments.restock_line(id)
		if _wrench_pocketed:
			compartments.restock(WRENCH)
	_wrench_pocketed = false
	_sync_shoulder_visual()
	_update_pressures()
	_update_bed_load()
	_update_nozzle_telemetry()


func _result() -> Dictionary:
	return {"consumed": false, "did": "", "msg": "", "equip_tool_id": "", "equip_tool_name": "", "equip_node": null, "unequip": false}


func _take_supply(out: Dictionary, was: String) -> void:
	if was == WRENCH:
		_wrench_pocketed = true
	out.equip_tool_id = SUPPLY
	out.equip_tool_name = SUPPLY_NAME
	out.equip_node = _make_supply_end()


func _empty_hands(out: Dictionary) -> void:
	out.unequip = true
	if _wrench_pocketed:
		_wrench_pocketed = false
		out.unequip = false
		out.equip_tool_id = WRENCH
		out.equip_tool_name = "Hydrant Wrench"
		out.equip_node = compartments.make_hydrant_wrench() if compartments else null


func _make_supply_end() -> Node3D:
	var n := Node3D.new()
	n.name = "SupplyHoseEnd"
	n.set_meta("tool_id", SUPPLY)
	var male: Mesh = _glb("hose_coupling_brass.glb").get("Coupling_Male")
	if male:
		var mi := _mesh_node(n, male, Vector3(0.0, 0.06, 0.0))
		mi.rotation.x = PI                          # threads up, hose tail toward the ground
		mi.scale = Vector3.ONE * 1.5
	return n


func _hand_guess(player_pos: Vector3) -> Vector3:
	return player_pos + Vector3(0.0, 0.85, 0.0)


func _sync_held(tool_id: String) -> void:
	## The player may swap tools without telling us: never leave a phantom end floating in the air.
	if held_line == null:
		return
	var ok := tool_id == SUPPLY if held_line.nozzle == null and held_line.kind == "supply" else tool_id in HOSELINES
	if not ok:
		_ground_held_end()


func _get_aim_frame(pos: Vector3, aim_dir: Vector3) -> Array:
	var eye := pos + Vector3(0.0, 1.55, 0.0)
	if aim_dir.length_squared() > 0.001:
		return [eye, aim_dir.normalized(), true]
	if is_inside_tree():
		var vp := get_viewport()
		var cam := vp.get_camera_3d() if vp else null
		if cam != null:
			return [cam.global_position, (-cam.global_basis.z).normalized(), true]
	return [eye, Vector3.ZERO, false]


func _magnetic_score(player_pos: Vector3, target_pos: Vector3, max_reach: float, aim_origin: Vector3, aim_dir: Vector3, has_aim: bool, bias: float = 0.0) -> float:
	## Lower score wins. Combines normalized distance with smooth camera-facing priority so standing near
	## competing hydrants, brass couplings, ports or hose beds snaps cleanly to the exact target you face.
	var d := Vector2(target_pos.x - player_pos.x, target_pos.z - player_pos.z).length()
	var d_norm := d / maxf(max_reach, 0.1)
	var facing_pen := 0.0
	if has_aim:
		var to_t := target_pos - aim_origin
		var to_flat := Vector3(to_t.x, 0.0, to_t.z)
		var aim_flat := Vector3(aim_dir.x, 0.0, aim_dir.z)
		var dot3 := aim_dir.dot(to_t.normalized()) if to_t.length_squared() > 0.0001 else 1.0
		var dot2 := aim_flat.normalized().dot(to_flat.normalized()) if (aim_flat.length_squared() > 0.0001 and to_flat.length_squared() > 0.0001) else dot3
		var align := clampf(maxf(dot3, dot2 * 0.94), -1.0, 1.0)
		var close_w := smoothstep(0.35, 1.35, d)
		facing_pen = (1.0 - align) * 0.48 * close_w
	return d_norm + facing_pen + bias


func _resolve(pos: Vector3, tool: String, aim_dir: Vector3 = Vector3.ZERO) -> Dictionary:
	var none := {"action": "", "prompt": ""}
	if world_data == null or tool in HOSELINES:
		return none
	var carrying := tool == SUPPLY and held_line != null
	var wrench := tool == WRENCH or (carrying and _wrench_pocketed)
	var free := tool == "" or tool == WRENCH
	var aim_f := _get_aim_frame(pos, aim_dir)
	var aim_o: Vector3 = aim_f[0]
	var aim_d: Vector3 = aim_f[1]
	var has_aim: bool = aim_f[2]
	var rig := _rig()
	var p := rig.affine_inverse() * pos
	var hint := none
	var best := none
	var best_score := INF

	# 1. Hydrant candidate (widened 4.5 m magnetic radius + facing priority)
	var hi := _nearest_hydrant(pos, aim_o, aim_d, has_aim)
	if hi >= 0:
		var hg: Array = world_data.hydrants[hi]
		var h_pos := Vector3(float(hg[0]), float(hg[2]) + HYD_BASE_Y + 0.55, float(hg[1]))
		var h_score := _magnetic_score(pos, h_pos, HYDRANT_REACH_M, aim_o, aim_d, has_aim, -0.18)
		var h: Hydrant = hydrant_states.get(hi)
		if h == null or not h.uncapped:
			if wrench:
				if h_score < best_score:
					best_score = h_score
					best = {"action": "uncap_hydrant", "hydrant": hi, "prompt": "[E] Uncap Hydrant Port w/ Hydrant Wrench"}
			else:
				hint = {"action": "need_wrench", "prompt": "Hydrant Capped: Grab Hydrant Wrench from Engine 9 (L1 / R1)",
					"msg": "You need the Hydrant Wrench. It is in Engine 9 compartments L1 and R1"}
		elif h.line == null:
			if carrying:
				if h_score < best_score:
					best_score = h_score
					best = {"action": "couple_hydrant", "hydrant": hi, "prompt": "[E] Couple 3\"/5\" Supply Hose to Hydrant"}
			elif free:
				hint = {"action": "need_hose", "prompt": "Hydrant Open: Pull 3\"/5\" Supply Hose from Engine 9 Rear Bed",
					"msg": "Pull supply hose from the rear bed of Engine 9 and bring it here"}
		elif free:
			var far := h.line.b if h.line.a.hydrant == hi else h.line.a
			if tool == WRENCH and h.valve_open:
				if h_score < best_score:
					best_score = h_score
					best = {"action": "close_valve", "hydrant": hi, "prompt": "[E] Close Hydrant Stem Valve (Hydrant Wrench)"}
			elif tool == WRENCH and far.state == "port" and PORTS[far.port].intake:
				if h_score < best_score:
					best_score = h_score
					best = {"action": "open_valve", "hydrant": hi, "prompt": "[E] Open Hydrant Stem Valve (Hydrant Wrench)"}
			elif tool == WRENCH:
				hint = {"action": "need_intake", "prompt": "Couple the Other End to Engine 9 Steamer Intake Before Charging",
					"msg": "The other end is not on Engine 9's steamer intake yet"}
			elif h.valve_open or h.line.charged():
				hint = {"action": "need_wrench", "prompt": "Supply Charged: Hydrant Wrench Closes the Stem Valve",
					"msg": "You need the Hydrant Wrench to close the stem valve"}
			else:
				if h_score < best_score:
					best_score = h_score
					best = {"action": "uncouple_hydrant", "line": h.line, "end_state": "hydrant", "hydrant": hi,
						"prompt": "[E] Break Hydrant Connection  |  Hydrant Wrench: Open Stem Valve"}

	if carrying:
		var port := _port_near(p, PORT_REACH_OUT_CARRY, PORT_REACH_ALONG_CARRY, true, pos, aim_o, aim_d, has_aim)
		if port != "":
			var p_w := rig * (PORTS[port].pos as Vector3)
			var p_score := _magnetic_score(pos, p_w, PORT_REACH_OUT_CARRY, aim_o, aim_d, has_aim, -0.18)
			if p_score < best_score:
				best_score = p_score
				best = {"action": "couple_port", "port": port, "prompt": "[E] Couple Supply Hose to %s" % PORTS[port].label}
		var near := _ground_end_near(pos, GROUND_JOIN_REACH_M, "supply", held_line, aim_o, aim_d, has_aim)
		if not near.is_empty():
			var n_score := _magnetic_score(pos, near.pos as Vector3, GROUND_JOIN_REACH_M, aim_o, aim_d, has_aim, -0.05)
			if n_score < best_score:
				best_score = n_score
				best = {"action": "join_sections", "line": near.line, "at_a": near.at_a, "prompt": "[E] Couple Hose Sections Together"}
		if _behind_rig(p) and not held_line.a.state in ["hydrant", "port"]:
			var bed_w := rig * Vector3(BED_X, 2.2, TAIL_Z)
			var b_score := _magnetic_score(pos, bed_w, TAIL_REACH_M, aim_o, aim_d, has_aim, 0.02)
			if b_score < best_score:
				best_score = b_score
				best = {"action": "repack_supply", "prompt": "[E] Repack Supply Hose in Rear Bed"}
		if best.action != "":
			return best
		if hint.action != "":
			return hint
		return {"action": "drop_end", "prompt": "[E] Drop Hose End"}

	if free:
		var near := _ground_end_near(pos, GROUND_PICKUP_REACH_M, "", null, aim_o, aim_d, has_aim)
		if not near.is_empty() and not (near.nozzle and tool == WRENCH):
			var n_score := _magnetic_score(pos, near.pos as Vector3, GROUND_PICKUP_REACH_M, aim_o, aim_d, has_aim, -0.14)
			if n_score < best_score:
				if near.kind == "attack" and not near.nozzle:
					var mate := _ground_end_near(near.pos, GROUND_MATE_REACH_M, "attack", near.line, aim_o, aim_d, has_aim)
					if not mate.is_empty() and not mate.nozzle:
						best_score = n_score
						best = {"action": "couple_sections", "line": near.line, "at_a": near.at_a, "line2": mate.line, "at_a2": mate.at_a,
							"prompt": "[E] Couple Hose Sections Together"}
				else:
					best_score = n_score
					best = {"action": "pick_up_end", "line": near.line, "at_a": near.at_a,
						"prompt": "[E] Pick Up %s" % (LINE_NAMES[near.line.line_id] if near.nozzle else "Supply Hose End")}
		if tool == WRENCH:                          # empty hands at the panel belong to the pump operator
			var port := _port_near(p, PORT_REACH_OUT_WRENCH, PORT_REACH_ALONG_WRENCH, false, pos, aim_o, aim_d, has_aim)
			var on := _line_on_port(port) if port != "" else null
			if on and not on.charged():
				var p_w := rig * (PORTS[port].pos as Vector3)
				var p_score := _magnetic_score(pos, p_w, PORT_REACH_OUT_WRENCH, aim_o, aim_d, has_aim, -0.12)
				if p_score < best_score:
					best_score = p_score
					best = {"action": "uncouple_port", "line": on, "end_state": "port", "port": port, "prompt": "[E] Break Connection at %s" % PORTS[port].label}
		if _behind_rig(p) and not _rear_bay_zone(p, aim_d, has_aim):
			var bed_w := rig * Vector3(BED_X, 2.3, TAIL_Z)
			var b_score := _magnetic_score(pos, bed_w, TAIL_REACH_M, aim_o, aim_d, has_aim, -0.08)
			if b_score < best_score:
				var bedded: HoseLine = null
				for l in lines:
					if l.end_of("bed"):
						bedded = l
				if bedded:
					best_score = b_score
					best = {"action": "take_bed_end", "line": bedded, "prompt": "[E] Break Supply Hose at Rear Bed & Take Engine End"}
				elif SUPPLY_BED_M - _supply_used() >= SECTION_M:
					best_score = b_score
					best = {"action": "pull_supply", "prompt": "[E] Pull 3\"/5\" Supply Hose from Rear Bed"}
		var j := _joint_near(pos, JOINT_BREAK_REACH_M, aim_o, aim_d, has_aim)
		if not j.is_empty():
			var j_score := _magnetic_score(pos, j.pos as Vector3, JOINT_BREAK_REACH_M, aim_o, aim_d, has_aim, 0.14)
			if j_score < best_score:
				best_score = j_score
				best = {"action": "break_joint", "line": j.line, "s": j.s, "prompt": "[E] Break Hose Coupling"}
	return best if best.action != "" else hint


func _nearest_hydrant(pos: Vector3, aim_origin: Vector3 = Vector3.ZERO, aim_dir: Vector3 = Vector3.ZERO, has_aim: bool = false) -> int:
	var best := -1
	var best_score := INF
	var max_r2 := HYDRANT_REACH_M * HYDRANT_REACH_M
	for i in range(world_data.hydrants.size()):
		var h: Array = world_data.hydrants[i]
		var dx := float(h[0]) - pos.x
		if absf(dx) > HYDRANT_REACH_M:
			continue
		var dz := float(h[1]) - pos.z
		var d2 := dx * dx + dz * dz
		if d2 <= max_r2 and absf(float(h[2]) - pos.y) < 3.2:
			var h_pos := Vector3(float(h[0]), float(h[2]) + HYD_BASE_Y + 0.55, float(h[1]))
			var score := _magnetic_score(pos, h_pos, HYDRANT_REACH_M, aim_origin, aim_dir, has_aim)
			if score < best_score:
				best_score = score
				best = i
	return best


func _port_near(p: Vector3, reach_out: float, reach_along: float, vacant: bool, world_pos: Vector3 = Vector3.ZERO, aim_origin: Vector3 = Vector3.ZERO, aim_dir: Vector3 = Vector3.ZERO, has_aim: bool = false) -> String:
	## Port closest (and camera-aligned) along the body to a player in rig space, standing outside on that side.
	## `vacant`: one the held line may couple to. Hydrant water only goes into an intake, and a line never joins two pump ports.
	var best := ""
	var best_score := INF
	var rig := _rig()
	for id: String in PORTS:
		var taken := _line_on_port(id) != null
		if taken == vacant or (vacant and (held_line.end_of("port") or (held_line.end_of("hydrant") and not PORTS[id].intake))):
			continue
		var q: Vector3 = PORTS[id].pos
		var out := (p.x - q.x) * signf(q.x)
		var d := absf(p.z - q.z)
		if out > -0.35 and out < reach_out and d <= reach_along and absf(p.y) < 2.2:
			var p_w := rig * q
			var score := _magnetic_score(world_pos, p_w, maxf(reach_out, reach_along), aim_origin, aim_dir, has_aim) if has_aim else (d / maxf(reach_along, 0.1) + maxf(out, 0.0) / maxf(reach_out, 0.1) * 0.35)
			if score < best_score:
				best_score = score
				best = id
	return best


func _line_on_port(port: String) -> HoseLine:
	for l in lines:
		if (l.a.state == "port" and l.a.port == port) or (l.b.state == "port" and l.b.port == port):
			return l
	return null


func _behind_rig(p: Vector3) -> bool:
	return p.z > TAIL_Z - 0.35 and p.z < TAIL_Z + TAIL_REACH_M + 0.15 and absf(p.x) < 2.2 and absf(p.y) < 2.2


func _rear_bay_zone(p: Vector3, aim_dir: Vector3 = Vector3.ZERO, has_aim: bool = false) -> bool:
	## Right up against the middle of the tail, [E] belongs to the rear equipment bay. An open bay keeps its full reach.
	## Looking upward at the rear supply hose bed while the bay is closed lets you pull supply hose directly.
	var reach := 1.05
	var bay_open := false
	if compartments:
		var b := compartments._bay("REAR")
		if b and b.is_open:
			reach = Engine9Compartments.REACH_M
			bay_open = true
	if not bay_open and has_aim and aim_dir.y > 0.22:
		return false
	return absf(p.x) < 0.55 and p.z < TAIL_Z + reach


func _ground_end_near(pos: Vector3, reach: float, kind: String, skip: HoseLine, aim_origin: Vector3 = Vector3.ZERO, aim_dir: Vector3 = Vector3.ZERO, has_aim: bool = false) -> Dictionary:
	var out := {}
	var best_score := INF
	for l in lines:
		if l == skip or (kind != "" and l.kind != kind) or l.pts.is_empty():
			continue
		for at_a: bool in [true, false]:
			if (l.a if at_a else l.b).state != "ground":
				continue
			var q := l.pts[0] if at_a else l.pts[l.pts.size() - 1]
			var d := Vector2(q.x - pos.x, q.z - pos.z).length()
			if d < reach and absf(q.y - pos.y) < 2.2:
				var score := _magnetic_score(pos, q, reach, aim_origin, aim_dir, has_aim)
				if score < best_score:
					best_score = score
					out = {"line": l, "at_a": at_a, "pos": q, "kind": l.kind, "nozzle": l.nozzle != null and not at_a}
	return out


func _joint_near(pos: Vector3, reach: float, aim_origin: Vector3 = Vector3.ZERO, aim_dir: Vector3 = Vector3.ZERO, has_aim: bool = false) -> Dictionary:
	var out := {}
	var best_score := INF
	for l in lines:
		if l.charged() or l == held_line:
			continue
		for s in l.joints:
			var q := _point_at(l, s)[0] as Vector3
			var d := Vector2(q.x - pos.x, q.z - pos.z).length()
			if d < reach and absf(q.y - pos.y) < 2.2:
				var score := _magnetic_score(pos, q, reach, aim_origin, aim_dir, has_aim)
				if score < best_score:
					best_score = score
					out = {"line": l, "s": s, "pos": q}
	return out


# =============================================================================
# HOSE LINES
# =============================================================================

func _on_preconnect_taken(line_id: String, side: int) -> void:
	_on_preconnect_returned(line_id)
	var l := _new_line("attack", HoseEnd.make("crosslay", line_id, -1, side), PRECONNECT_M, line_id)
	# Always mount the 100-ft (30.48 m) 8-fold PF&R flat / Minute-Man shoulder load when pulling off the crosslay;
	# line stays dry on shoulder while folds pay out, and instantly charges when depleted or when the nozzle opens.
	l.shoulder_carrying = true
	l.shoulder_paid_out_m = 0.0
	l.shoulder_last_folds = SHOULDER_FOLDS
	l.shoulder_color = Color(0.88, 0.72, 0.14) if line_id != "preconnect_2" else Color(0.14, 0.36, 0.78)
	var ff := _get_firefighter()
	if is_instance_valid(ff) and ff.is_inside_tree() and _flat(ff.global_position, l.pts[0]) <= 4.5:
		l.shoulder_anchor_pos = ff.global_position
	else:
		l.shoulder_anchor_pos = l.pts[0]
	l.shoulder_anchor_valid = true
	_hold(l, l.pts[0] + Vector3(0.0, 1.0, 0.0))
	_sync_shoulder_visual()
	_update_pressures()


func _on_preconnect_returned(line_id: String) -> void:
	for l: HoseLine in lines.duplicate():
		if l.line_id == line_id:
			_remove_line(l)


func _new_line(kind: String, a: HoseEnd, max_len: float, line_id := "") -> HoseLine:
	var l := HoseLine.new()
	l.id = _next_id
	_next_id += 1
	l.kind = kind
	l.line_id = line_id
	l.max_len = max_len
	l.a = a
	l.b = HoseEnd.make("ground")
	l.radius = 0.0215 if kind == "attack" else 0.050
	l.rig_at = _rig()
	l.root = Node3D.new()
	l.root.name = "Hose_%s_%d" % [line_id if line_id != "" else kind, l.id]
	add_child(l.root)
	l.mat = ShaderMaterial.new()
	l.mat.shader = _shader
	var tint := Color(0.96, 0.70, 0.06)
	if line_id != "":
		tint = Color(0.74, 0.055, 0.050) if line_id == "preconnect_1" else Color(0.05, 0.19, 0.66)
	for q: Array in [["weave", _weave], ["tint", tint], ["radius", l.radius], ["press", 0.0], ["swell", PRESSURE_SWELL], ["snake", SNAKE_AMP],
			["snake_k", SNAKE_K], ["lay_height", LAY_HEIGHT]]:
		l.mat.set_shader_parameter(q[0], q[1])
	var parts := _glb("hose_coupling_brass.glb")
	l.mm_f = _coupling_multimesh(l, parts.get("Coupling_Female"))
	l.mm_m = _coupling_multimesh(l, parts.get("Coupling_Male"))
	if a.state != "ground":
		l.pts.append(_contact(a))
		l.ss.append(0.0)
	lines.append(l)
	return l


func _coupling_multimesh(l: HoseLine, mesh: Mesh) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = mesh
	var mi := MultiMeshInstance3D.new()
	mi.multimesh = mm
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	l.root.add_child(mi)
	return mi


func _remove_line(l: HoseLine) -> void:
	for e: HoseEnd in [l.a, l.b]:
		if e.state == "hydrant":
			var h: Hydrant = hydrant_states[e.hydrant]
			h.line = null
			h.valve_open = false
	if held_line == l:
		l.shoulder_carrying = false
		held_line = null
		_at_limit = false
		_is_spraying_held = false
		_sync_shoulder_visual()
	lines.erase(l)
	l.root.queue_free()
	_update_nozzle_telemetry()


func _hold(l: HoseLine, hand: Vector3) -> void:
	l.b.state = "held"
	held_line = l
	_at_limit = false
	_is_spraying_held = false
	_hand = hand
	_lay_to(l, hand)
	_rebuild(l, 0)
	_update_nozzle_telemetry()


func _ground_held_end() -> void:
	var l := held_line
	if l == null:
		return
	if l.shoulder_carrying:
		l.shoulder_carrying = false
	held_line = null
	_at_limit = false
	_is_spraying_held = false
	_sync_shoulder_visual()
	l.b = HoseEnd.make("ground")
	var last := l.pts[l.pts.size() - 1]
	var run := Vector3(_hand.x - last.x, 0.0, _hand.z - last.z)
	if run.length() > 0.25:
		_append(l, _grounded(last + run.limit_length(maxf(l.max_len - (l.ss[l.ss.size() - 1] - l.cs[0]), 0.3)), _hand.y))
	if l.pts.size() < 2:                            # dropped at the spot where it came off
		_append(l, _grounded(last + _rig().basis.z * 0.4, last.y))
	if l.kind == "attack" and compartments:
		var tip := l.pts[l.pts.size() - 1]
		var back := (l.pts[l.pts.size() - 2] - tip).slide(Vector3.UP).normalized()
		l.nozzle = compartments.make_hand_nozzle(l.line_id)
		l.root.add_child(l.nozzle)
		# Lying on its side: the inlet (+Z) meets the hose
		var bas := Basis(Vector3.UP.cross(back), Vector3.UP, back) * Basis(Vector3.BACK, PI * 0.5)
		l.nozzle.transform = Transform3D(bas, tip - bas * (l.nozzle.get_node("HoseInlet") as Node3D).position)
		compartments.active_line_id = ""
	_rebuild(l, 0)
	_update_nozzle_telemetry()


func _append(l: HoseLine, p: Vector3) -> void:
	l.ss.append(l.ss[l.ss.size() - 1] + maxf(p.distance_to(l.pts[l.pts.size() - 1]), 0.01) if not l.ss.is_empty() else 0.0)
	l.pts.append(p)


func _pop(l: HoseLine) -> void:
	l.pts.resize(l.pts.size() - 1)
	l.ss.resize(l.ss.size() - 1)


func _flip(l: HoseLine) -> void:
	l.pts.reverse()
	l.ss.reverse()
	l.joints.reverse()
	for i in range(l.ss.size()):
		l.ss[i] = -l.ss[i]
	for i in range(l.joints.size()):
		l.joints[i] = -l.joints[i]
	var e := l.a
	l.a = l.b
	l.b = e


func _connect_b(l: HoseLine, e: HoseEnd) -> void:
	## Ends the line on a port: trims what overshoots the port, then lays the last metre up to it.
	if held_line == l:
		held_line = null
		_at_limit = false
	l.b = e
	l.rig_at = _rig()
	var goal := _contact(e)
	while l.pts.size() > 1 and _flat(l.pts[l.pts.size() - 1], goal) < 0.7:
		_pop(l)
	_walk_to(l, goal, STEP_M * 1.3)
	_append(l, goal)
	if l.a.state == "bed":
		_flip(l)                                    # the bed end is the one that moves from now on
		l.joints.clear()                            # 50 ft sections count from the coupled end
	_rebuild(l, 0)


func _detach_and_hold(l: HoseLine, state: String, player_pos: Vector3) -> void:
	if l.a.state == state:
		_flip(l)
	if l.b.hydrant >= 0:
		(hydrant_states[l.b.hydrant] as Hydrant).line = null
	l.b = HoseEnd.make("ground")
	if l.pts.size() > 1:
		_pop(l)
	_hold(l, _hand_guess(player_pos))


func _join(held: HoseLine, other: HoseLine, at_a: bool) -> void:
	_hand = (other.pts[0] if at_a else other.pts[other.pts.size() - 1]) + Vector3(0.0, 0.1, 0.0)
	held_line = null
	_at_limit = false
	held.b = HoseEnd.make("ground")
	_merge(held, other, at_a)


func _join_ground(l: HoseLine, at_a: bool, l2: HoseLine, at_a2: bool) -> void:
	if at_a:
		_flip(l)
	_merge(l, l2, at_a2)


func _merge(l: HoseLine, other: HoseLine, at_a: bool) -> void:
	## Appends `other` to end b of `l`. Both keep their own 50 ft joints and gain one where they meet.
	if not at_a:
		_flip(other)
	while l.pts.size() > 1 and _flat(l.pts[l.pts.size() - 1], other.pts[0]) < 0.5:
		_pop(l)
	_walk_to(l, other.pts[0], STEP_M * 1.3)
	var shift := l.ss[l.ss.size() - 1] + maxf(l.pts[l.pts.size() - 1].distance_to(other.pts[0]), 0.01) - other.ss[0]
	while not l.joints.is_empty() and l.joints[l.joints.size() - 1] > other.ss[0] + shift - 1.0:
		l.joints.resize(l.joints.size() - 1)
	l.joints.append(other.ss[0] + shift)
	for s in other.joints:
		l.joints.append(s + shift)
	for i in range(other.pts.size()):
		l.pts.append(other.pts[i])
		l.ss.append(other.ss[i] + shift)
	l.b = other.b
	l.max_len += other.max_len
	l.rig_at = _rig()
	if other.nozzle:
		l.nozzle = other.nozzle
		l.nozzle.reparent(l.root)
	if l.b.hydrant >= 0:
		(hydrant_states[l.b.hydrant] as Hydrant).line = l
	lines.erase(other)
	other.root.queue_free()
	if l.a.state == "bed":
		_flip(l)
	_rebuild(l, 0)


func _split(l: HoseLine, s: float) -> void:
	var at := _point_at(l, s)
	var mid: Vector3 = at[0]
	var dir := (at[1] as Vector3).slide(Vector3.UP).normalized()
	var far := _new_line(l.kind, HoseEnd.make("ground"), 0.0, l.line_id)
	far.b = l.b
	far.press = l.press
	far.rig_at = l.rig_at
	far.nozzle = l.nozzle
	if far.nozzle:
		far.nozzle.reparent(far.root)
		l.nozzle = null
	if far.b.hydrant >= 0:
		(hydrant_states[far.b.hydrant] as Hydrant).line = far
	var total := l.length()
	var start := l.cs[0]
	var near_pts := PackedVector3Array()
	var near_ss := PackedFloat32Array()
	far.pts.append(_grounded(mid + dir * 0.16, mid.y))
	far.ss.append(s + 0.16)
	for i in range(l.pts.size()):
		if l.ss[i] < s - 0.45:
			near_pts.append(l.pts[i])
			near_ss.append(l.ss[i])
		elif l.ss[i] > s + 0.45:
			far.pts.append(l.pts[i])
			far.ss.append(l.ss[i])
	near_pts.append(_grounded(mid - dir * 0.16, mid.y))
	near_ss.append(s - 0.16)
	var near_j := PackedFloat32Array()
	for q in l.joints:
		if q < s - 0.5:
			near_j.append(q)
		elif q > s + 0.5:
			far.joints.append(q)
	l.pts = near_pts
	l.ss = near_ss
	l.joints = near_j
	l.b = HoseEnd.make("ground")
	# Whatever length was still in hand stays with the far section
	far.max_len = maxf(l.max_len - (s - start), total - (s - start))
	l.max_len = s - start
	for q: HoseLine in [l, far]:
		if q.pts.size() < 2:
			_append(q, _grounded(q.pts[0] + dir * 0.3, q.pts[0].y))
		_rebuild(q, 0)


# =============================================================================
# LAYING HOSE
# =============================================================================

func update_held_hose(nozzle_world_pos: Vector3, is_spraying: bool, delta: float) -> void:
	## Call every frame while a hose end is in hand.
	if held_line == null:
		_is_spraying_held = false
		_update_nozzle_telemetry()
		return
	var l := held_line
	_is_spraying_held = is_spraying and l.kind == "attack"
	if l.kind == "attack" and compartments:
		compartments.animate_nozzle(delta, is_spraying and l.charged())
	if l.shoulder_carrying and is_spraying:
		_drop_shoulder_load(l, "nozzle_open")
	if nozzle_world_pos.distance_squared_to(_hand) < 0.000016:
		_update_nozzle_telemetry()
		return
	_hand = nozzle_world_pos
	var spare := l.max_len - (l.ss[l.ss.size() - 1] - l.cs[0])
	if _flat(l.pts[l.pts.size() - 1], _hand) > spare + 25.0:     # fast travel, not walking
		var tool := "hoseline" if l.kind == "attack" else SUPPLY
		_hand = l.pts[l.pts.size() - 1]
		_ground_held_end()
		_wrench_pocketed = false
		held_end_lost.emit(tool)
		return
	if l.shoulder_carrying:
		_advance_shoulder_payout(l, _hand)
	var dirty := _lay_to(l, _hand)
	var over := l.length() - l.max_len
	if over > 0.0 and _pull_taut(l):
		_lay_to(l, _hand)
		dirty = 0
		over = l.length() - l.max_len
	_at_limit = over >= -0.05
	_rebuild(l, dirty)
	if l.kind == "supply" and l.a.state == "bed":
		_update_bed_load()
	_update_nozzle_telemetry()


func _advance_shoulder_payout(l: HoseLine, pos: Vector3) -> void:
	if not l.shoulder_anchor_valid:
		l.shoulder_anchor_pos = pos
		l.shoulder_anchor_valid = true
		return
	var step_d := _flat(l.shoulder_anchor_pos, pos)
	if step_d < 0.12:
		return
	l.shoulder_paid_out_m = minf(l.shoulder_paid_out_m + step_d, SHOULDER_LOAD_M)
	l.shoulder_anchor_pos = pos
	var rem := clampf(1.0 - l.shoulder_paid_out_m / SHOULDER_LOAD_M, 0.0, 1.0)
	if rem <= SHOULDER_AUTO_DROP_RATIO:
		_drop_shoulder_load(l, "depleted")
		return
	var folds_now := _calc_folds_remaining(rem, true)
	if folds_now < l.shoulder_last_folds:
		l.shoulder_last_folds = folds_now
		var sfx_at := _shoulder_exit_pos(l, l.pts[l.pts.size() - 1])
		_play("fold_drop", sfx_at)
	_sync_shoulder_visual()


func _shoulder_exit_pos(_l: HoseLine, ground: Vector3) -> Vector3:
	var ff := _get_firefighter()
	if is_instance_valid(ff) and ff.is_inside_tree() and ff.has_method("get_shoulder_hose_exit_world_pos"):
		var p: Vector3 = ff.call("get_shoulder_hose_exit_world_pos")
		if _flat(p, _hand) < 2.2:
			return p
	var away := Vector3(_hand.x - ground.x, 0.0, _hand.z - ground.z)
	var fwd := away.normalized() if away.length() > 0.05 else Vector3.FORWARD
	return Vector3(_hand.x, _hand.y + 0.34, _hand.z) - fwd * 0.26


func limit_player_position(player_pos: Vector3) -> Vector3:
	## Where a firefighter at the end of the hose can actually stand. Unchanged while there is slack.
	if held_line == null:
		return player_pos
	var l := held_line
	var over := l.length() - l.max_len
	if over <= 0.0:
		return player_pos
	var w := l.pts[l.pts.size() - 1]
	var away := Vector3(player_pos.x - w.x, 0.0, player_pos.z - w.z)
	if away.length() < 0.05:
		return player_pos
	return player_pos - away.normalized() * minf(over, away.length())


func _flat(p: Vector3, q: Vector3) -> float:
	return Vector2(p.x - q.x, p.z - q.z).length()


func _lay_to(l: HoseLine, hand: Vector3) -> int:
	## Pays hose out behind the hand (or off the rear shoulder pack every ~0.5 m), or takes up waypoints when backing up.
	var before := l.pts.size()
	if l.shoulder_carrying:
		_walk_to(l, hand, 0.72 + SHOULDER_PAYOUT_STEP_M, l.max_len - 1.0, SHOULDER_PAYOUT_STEP_M)
		_controls(l)
		return maxi(l.n_a + before - 9, 0)
	while l.pts.size() > 1 and _flat(l.pts[l.pts.size() - 2], hand) < LAG_M:
		_pop(l)
	var low := l.pts.size()
	_walk_to(l, hand, LAG_M + STEP_M, l.max_len - 1.0)
	_controls(l)
	return maxi(l.n_a + mini(before, low) - 9, 0)


func _walk_to(l: HoseLine, goal: Vector3, keep: float, cap := INF, step_m: float = STEP_M) -> void:
	var start := l.cs[0] if not l.cs.is_empty() else l.ss[0]
	for _i in range(400):
		var last := l.pts[l.pts.size() - 1]
		var d := _flat(last, goal)
		if d <= keep or l.ss[l.ss.size() - 1] + step_m - start > cap:
			return
		var dir := Vector3(goal.x - last.x, 0.0, goal.z - last.z) / d
		var p := _clear_of_rig(last + dir * step_m)
		if _flat(p, last) < 0.05:                   # pressed against the body: slide past the corner
			p = last + dir * step_m
		_append(l, _grounded(p, lerpf(last.y, goal.y, step_m / d)))


func _pull_taut(l: HoseLine) -> bool:
	## Out of hose: drag the slack out of the bends. Walls and Engine 9 stop it.
	var n := l.pts.size()
	if n < 3:
		return false
	var space := get_world_3d().direct_space_state if is_inside_tree() else null
	var moved := 0.0
	for _pass in range(3):
		for i in range(n - 2, 0, -1):
			var p := l.pts[i]
			var q := p.lerp((l.pts[i - 1] + l.pts[i + 1]) * 0.5, 0.6)
			if _flat(p, q) < 0.004:
				continue
			if space:
				var up := Vector3(0.0, 0.12, 0.0)
				if not space.intersect_ray(PhysicsRayQueryParameters3D.create(p + up, q + up, 2)).is_empty():
					continue
			q = _clear_of_rig(q)
			moved += _flat(p, q)
			l.pts[i] = _grounded(q, p.y)
	if moved < 0.02:
		return false
	for i in range(1, n):
		l.ss[i] = l.ss[i - 1] + maxf(l.pts[i].distance_to(l.pts[i - 1]), 0.01)
	return true


func _clear_of_rig(p: Vector3) -> Vector3:
	if engine9 == null:
		return p
	var rig := _rig()
	var q := rig.affine_inverse() * p
	if absf(q.x) >= RIG_HALF.x or absf(q.z) >= RIG_HALF.y or absf(q.y) > 3.0:
		return p
	if RIG_HALF.x - absf(q.x) < RIG_HALF.y - absf(q.z):
		q.x = RIG_HALF.x * (-1.0 if q.x < 0.0 else 1.0)
	else:
		q.z = RIG_HALF.y * signf(q.z)
	return rig * q


func _grounded(p: Vector3, near_y: float) -> Vector3:
	## Floors and pavement have colliders on layer 1 when streamed in; elsewhere use walkable surface / DEM.
	var y := 0.0
	if world_data != null:
		if world_data.has_method("sample_walkable_surface"):
			var s = world_data.call("sample_walkable_surface", p.x, p.z)
			if s is Dictionary:
				y = float(s.get("y", s.get("height", 0.0)))
			elif s is float or s is int:
				y = float(s)
		elif world_data.has_method("sample_walk_height"):
			y = world_data.sample_walk_height(p.x, p.z)
		else:
			y = world_data.sample_height(p.x, p.z)
	if is_inside_tree():
		var from := maxf(near_y, y) + 0.7
		var q := PhysicsRayQueryParameters3D.create(Vector3(p.x, from, p.z), Vector3(p.x, minf(near_y, y) - 1.5, p.z), 1)
		var hit := get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			y = (hit["position"] as Vector3).y
	return Vector3(p.x, y + LAY_HEIGHT, p.z)


func _terminal(e: HoseEnd) -> Array:
	## [position, outward direction] of a hydrant or pump port.
	if e.state == "hydrant":
		return [(hydrant_states[e.hydrant] as Hydrant).pos + HYD_PORT + Vector3(0.0, 0.0, -0.035), Vector3(0.0, 0.0, -1.0)]
	var rig := _rig()
	return [rig * (PORTS[e.port].pos as Vector3), (rig.basis * (PORTS[e.port].dir as Vector3)).normalized()]


func _contact(e: HoseEnd) -> Vector3:
	## Where hose from this end first touches the ground.
	var rig := _rig()
	match e.state:
		"bed":
			return _grounded(rig * Vector3(BED_X, 0.1, TAIL_Z + 0.75), rig.origin.y)
		"crosslay":
			return _grounded(rig * Vector3(e.side * 1.74, 0.1, CROSSLAY_Z[e.port]), rig.origin.y)
	var t := _terminal(e)
	return _grounded((t[0] as Vector3) + (t[1] as Vector3) * 0.95, rig.origin.y if e.state == "port" else (t[0] as Vector3).y - 0.5)


func _lead(l: HoseLine, e: HoseEnd, ground: Vector3) -> PackedVector3Array:
	## Airborne control points from the end itself down to, but not including, `ground`.
	var out := PackedVector3Array()
	match e.state:
		"bed":
			for q: Vector3 in [Vector3(BED_X, 2.93, 4.05), Vector3(BED_X, 2.90, 4.52), Vector3(BED_X, 2.62, 4.81), Vector3(BED_X, 1.60, 4.90), Vector3(BED_X, 0.62, 5.02)]:
				out.append(_rig() * q)
		"crosslay":
			var z: float = CROSSLAY_Z[e.port]
			for q: Vector2 in [Vector2(0.80, 3.06), Vector2(1.08, 3.02), Vector2(1.27, 2.66), Vector2(1.30, 1.50), Vector2(1.36, 0.55)]:
				out.append(_rig() * Vector3(q.x * e.side, q.y, z))
		"hydrant", "port":
			var t := _terminal(e)
			var p: Vector3 = t[0]
			var d: Vector3 = t[1]
			var h := p.y - ground.y
			for q: Vector2 in [Vector2(0.0, 1.0), Vector2(0.20, 0.97), Vector2(0.42, 0.66), Vector2(0.62, 0.24)]:
				out.append(Vector3(p.x + d.x * q.x, ground.y + h * q.y, p.z + d.z * q.x))
		"held":
			if l.shoulder_carrying:
				var exit_pos := _shoulder_exit_pos(l, ground)
				var run := Vector3(exit_pos.x - ground.x, 0.0, exit_pos.z - ground.z)
				if run.length() < 0.15:
					run = (_rig().basis.x * 0.18)
				var h := maxf(exit_pos.y - ground.y, 0.35)
				# Drooping catenary paying out smoothly from the rear of the right shoulder pack down onto pavement
				for q: Vector2 in [
					Vector2(1.00, 1.00),
					Vector2(0.84, 0.78),
					Vector2(0.62, 0.44),
					Vector2(0.38, 0.16),
					Vector2(0.16, 0.03),
				]:
					out.append(ground + run * q.x + Vector3(0.0, h * q.y, 0.0))
			else:
				var run := Vector3(_hand.x - ground.x, 0.0, _hand.z - ground.z)
				if run.length() < 0.15:
					run = (_rig().basis.x * 0.15)
				var h := _hand.y - ground.y
				var sag := lerpf(1.0, 1.5, l.press)     # a charged line stands up stiffer behind the nozzle
				for q: Vector2 in [Vector2(1.0, 1.0), Vector2(0.80, 0.86), Vector2(0.55, minf(0.40 * sag, 0.62)), Vector2(0.28, 0.09 * sag)]:
					out.append(ground + run * q.x + Vector3(0.0, h * q.y, 0.0))
	return out


func _controls(l: HoseLine) -> void:
	var la := _lead(l, l.a, l.pts[0])
	var lb := _lead(l, l.b, l.pts[l.pts.size() - 1])
	lb.reverse()
	l.n_a = la.size()
	l.n_b = lb.size()
	var sa := PackedFloat32Array()
	sa.resize(l.n_a)
	var s := l.ss[0]
	var prev := l.pts[0]
	for i in range(l.n_a - 1, -1, -1):
		s -= maxf(la[i].distance_to(prev), 0.01)
		prev = la[i]
		sa[i] = s
	var sb := PackedFloat32Array()
	s = l.ss[l.ss.size() - 1]
	prev = l.pts[l.pts.size() - 1]
	for p in lb:
		s += maxf(p.distance_to(prev), 0.01)
		prev = p
		sb.append(s)
	l.cp = la + l.pts + lb
	l.cs = sa + l.ss + sb


# =============================================================================
# MESH
# =============================================================================

func _rebuild(l: HoseLine, dirty_from: int) -> void:
	## Re-meshes every chunk that depends on controls from `dirty_from` on, and re-seats the couplings.
	_controls(l)
	var n := l.cp.size()
	var count := ceili(float(n - 1) / CHUNK)
	while l.chunks.size() > count:
		l.chunks.pop_back().queue_free()
	while l.chunks.size() < count:
		var mi := MeshInstance3D.new()
		mi.mesh = ArrayMesh.new()
		mi.material_override = l.mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = 160.0
		l.root.add_child(mi)
		l.chunks.append(mi)
	for k in range(count):
		if (k + 1) * CHUNK + 1 >= dirty_from:
			_mesh_chunk(l, k)
	_update_joints(l)
	_place_couplings(l)
	set_process(true)


func _mesh_chunk(l: HoseLine, k: int) -> void:
	var n := l.cp.size()
	var i0 := k * CHUNK
	var i1 := mini(i0 + CHUNK, n - 1)
	var rings := (i1 - i0) * SUBDIV + 1
	var cols := SIDES + 1
	var origin := l.cp[i0]
	var v := PackedVector3Array(); v.resize(rings * cols)
	var nr := PackedVector3Array(); nr.resize(rings * cols)
	var uv := PackedVector2Array(); uv.resize(rings * cols)
	var uv2 := PackedVector2Array(); uv2.resize(rings * cols)
	var col := PackedColorArray(); col.resize(rings * cols)
	var across := Vector3.RIGHT
	var s_a := l.cs[0]
	var s_b := l.cs[n - 1]
	var q := 0
	for r in range(rings):
		var i := mini(i0 + r / SUBDIV, n - 2)
		var t := float(r - (i - i0) * SUBDIV) / SUBDIV
		var e := _eval(l, i, t)
		var c := e[0] - origin
		var tan := e[1]
		var flat := Vector3(-tan.z, 0.0, tan.x)
		if flat.length_squared() > 0.0004:
			across = flat.normalized()
		var up := across.cross(tan)
		var s := lerpf(l.cs[i], l.cs[i + 1], t)
		var g := _ground_weight(l, i, t)
		var tip := clampf(1.0 - minf(s - s_a, s_b - s) / 0.25, 0.0, 1.0)
		var shade := Color(g, tip, _slack(l, s) * g)
		var side := Vector2(across.x, across.z)
		for j in range(cols):
			v[q] = c
			nr[q] = across * _ring[j].x + up * _ring[j].y
			uv[q] = Vector2(float(j) / SIDES, s)
			uv2[q] = side
			col[q] = shade
			q += 1
	var a := []
	a.resize(Mesh.ARRAY_MAX)
	a[Mesh.ARRAY_VERTEX] = v
	a[Mesh.ARRAY_NORMAL] = nr
	a[Mesh.ARRAY_TEX_UV] = uv
	a[Mesh.ARRAY_TEX_UV2] = uv2
	a[Mesh.ARRAY_COLOR] = col
	a[Mesh.ARRAY_INDEX] = _idx.slice(0, (rings - 1) * SIDES * 6)
	var mi := l.chunks[k]
	mi.position = origin
	var mesh := mi.mesh as ArrayMesh
	mesh.clear_surfaces()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a)
	var box := AABB(v[0], Vector3.ZERO)
	for r in range(rings):
		box = box.expand(v[r * cols])
	mesh.custom_aabb = box.grow(SNAKE_AMP + 0.12)   # the shader moves vertices off the centreline


func _eval(l: HoseLine, i: int, t: float) -> PackedVector3Array:
	## Hermite through the control points with arc-length tangents: no overshoot where spacing changes. Returns [position, tangent].
	var p0 := l.cp[i]
	var p1 := l.cp[i + 1]
	var ds := l.cs[i + 1] - l.cs[i]
	var m0 := _tangent(l, i) * ds
	var m1 := _tangent(l, i + 1) * ds
	var t2 := t * t
	var t3 := t2 * t
	var pos := p0 * (2.0 * t3 - 3.0 * t2 + 1.0) + m0 * (t3 - 2.0 * t2 + t) + p1 * (3.0 * t2 - 2.0 * t3) + m1 * (t3 - t2)
	var d := p0 * (6.0 * t2 - 6.0 * t) + m0 * (3.0 * t2 - 4.0 * t + 1.0) + p1 * (6.0 * t - 6.0 * t2) + m1 * (3.0 * t2 - 2.0 * t)
	if d.length_squared() < 1e-8:
		d = p1 - p0
	return PackedVector3Array([pos, d.normalized()])


func _tangent(l: HoseLine, i: int) -> Vector3:
	var lo := maxi(i - 1, 0)
	var hi := mini(i + 1, l.cp.size() - 1)
	# At touchdown the hose is already level, otherwise it would dip under the pavement
	if i == l.n_a and l.n_a > 0 and hi < l.cp.size() - l.n_b:
		lo = i
	elif i == l.cp.size() - l.n_b - 1 and l.n_b > 0 and lo >= l.n_a:
		hi = i
	return (l.cp[hi] - l.cp[lo]) / maxf(l.cs[hi] - l.cs[lo], 0.001)


func _ground_weight(l: HoseLine, i: int, t: float) -> float:
	var last := l.cp.size() - l.n_b - 1
	var w0 := 1.0 if i >= l.n_a and i <= last else 0.0
	var w1 := 1.0 if i + 1 >= l.n_a and i + 1 <= last else 0.0
	return lerpf(w0, w1, t)


func _slack(l: HoseLine, s: float) -> float:
	## Uncharged hose lies in lazy bends, except near its ends.
	return smoothstep(0.2, 4.0, s - l.ss[0]) * smoothstep(0.2, 4.0, l.ss[l.ss.size() - 1] - s)


func _point_at(l: HoseLine, s: float) -> Array:
	## Rendered centre and tangent at arc position s. Mirrors the vertex shader.
	var i := clampi(l.cs.bsearch(s) - 1, 0, l.cs.size() - 2)
	var t := clampf((s - l.cs[i]) / (l.cs[i + 1] - l.cs[i]), 0.0, 1.0)
	var e := _eval(l, i, t)
	var g := _ground_weight(l, i, t)
	var across := Vector3(-e[1].z, 0.0, e[1].x).normalized()
	var ry := l.radius * lerpf(1.0, PRESSURE_SWELL, l.press) * lerpf(0.50, 1.0, l.press)
	var k := _slack(l, s) * g * SNAKE_AMP * lerpf(1.0, 0.16, l.press)
	var pos := e[0] + across * (k * sin(s * SNAKE_K)) + Vector3(0.0, (ry - LAY_HEIGHT) * g, 0.0)
	return [pos, (e[1] + across * (k * SNAKE_K * cos(s * SNAKE_K))).normalized(), g]


func _update_joints(l: HoseLine) -> void:
	var s_end := l.cs[l.cs.size() - 1]
	while not l.joints.is_empty() and l.joints[l.joints.size() - 1] > s_end - 0.3:
		l.joints.resize(l.joints.size() - 1)
	var last := l.joints[l.joints.size() - 1] if not l.joints.is_empty() else l.cs[0]
	while s_end - last > SECTION_M + 0.3:
		last += SECTION_M
		l.joints.append(last)


func _place_couplings(l: HoseLine) -> void:
	var sets := _coupling_transforms(l)
	for q: Array in [[l.mm_f.multimesh, sets[0]], [l.mm_m.multimesh, sets[1]]]:
		var mm: MultiMesh = q[0]
		var xs: Array[Transform3D] = q[1]
		if mm.instance_count != xs.size():
			mm.instance_count = xs.size()
		for i in range(xs.size()):
			mm.set_instance_transform(i, xs[i])


func _coupling_transforms(l: HoseLine) -> Array:
	## [female halves, male halves]. Joints get both, open and connected ends get one.
	var size := 0.76 if l.kind == "attack" else 1.72
	var rise := 0.0495 * size                      # lugs rest on the pavement
	var f: Array[Transform3D] = []
	var m: Array[Transform3D] = []
	for s in l.joints:
		var xf := _coupling_xf(l, s, size, rise)
		f.append(xf)
		m.append(xf)
	if l.a.state != "bed" and l.a.state != "crosslay":
		m.append(_coupling_xf(l, l.cs[0] + 0.02, size, rise))
	if l.b.state != "bed" and l.nozzle == null and l.b.state != "held":
		f.append(_coupling_xf(l, l.cs[l.cs.size() - 1] - 0.02, size, rise))
	return [f, m]


func _coupling_xf(l: HoseLine, s: float, size: float, rise: float) -> Transform3D:
	## Coupling GLB axis +Y runs from end a toward end b.
	var e := _point_at(l, s)
	var pos: Vector3 = e[0]
	var ry := l.radius * lerpf(1.0, PRESSURE_SWELL, l.press) * lerpf(0.50, 1.0, l.press)
	pos.y += maxf(rise - ry, 0.0) * float(e[2])
	return Transform3D(Basis(Quaternion(Vector3.UP, e[1])).scaled(Vector3.ONE * size), pos)


# =============================================================================
# PER-FRAME: PRESSURE, ENGINE 9 MOVING, HYDRANT ANIMATION
# =============================================================================

func _process(delta: float) -> void:
	var busy := held_line != null
	var rig := _rig()
	var rig_moved := rig.origin.distance_squared_to(_rig_last.origin) > 0.0001 or rig.basis.z.distance_squared_to(_rig_last.basis.z) > 0.00001
	if rig_moved:
		_rig_last = rig
	for l: HoseLine in lines.duplicate():
		var goal := 1.0 if l.charged() else 0.0
		if l.press != goal:
			l.press = move_toward(l.press, goal, delta * (0.9 if goal > 0.0 else 0.6))
			l.mat.set_shader_parameter("press", l.press)
			if l == held_line:
				_rebuild(l, maxi(l.cp.size() - l.n_b - 2, 0))
			else:
				_place_couplings(l)
			busy = true
		if l.a.on_rig() or l.b.on_rig():
			busy = true                             # keep watching Engine 9
			if rig_moved:
				_follow_rig(l, rig)
	for h: Hydrant in hydrant_states.values():
		busy = _animate_hydrant(h, delta) or busy
	busy = _animate_snap_pulses(delta) or busy
	if held_line != null:
		_update_nozzle_telemetry()
	set_process(busy)


func _follow_rig(l: HoseLine, rig: Transform3D) -> void:
	if l.b.state == "bed":                          # forward lay: hose pays out of the bed as Engine 9 drives
		_pop(l)
		if l.pts.is_empty():
			_append(l, _contact(l.b))
		var goal := _contact(l.b)
		while l.pts.size() > 1 and _flat(l.pts[l.pts.size() - 2], goal) < STEP_M:
			_pop(l)
		_walk_to(l, goal, STEP_M * 1.5)
		_append(l, goal)
		_controls(l)
		if l.length() > SUPPLY_BED_M:
			l.b = HoseEnd.make("ground")
			_notify("Supply hose ran out of the bed: 600 ft laid")
		_rebuild(l, maxi(l.cp.size() - l.n_b - 14, 0))
		_update_bed_load()
		return
	if rig.origin.distance_to(l.rig_at.origin) > ENGINE_SLACK_M:
		if l.a.state == "crosslay" and l != held_line:
			if compartments:
				compartments.restock_line(l.line_id)    # comes back through _on_preconnect_returned
			_notify("Engine 9 moved: preconnect repacked")
			return
		for at_a: bool in [true, false]:
			var e := l.a if at_a else l.b
			if e.state == "port" or e.state == "crosslay":
				if at_a:
					l.a = HoseEnd.make("ground")
				else:
					l.b = HoseEnd.make("ground")
				_notify("Engine 9 moved: hose pulled off %s" % (PORTS[e.port].label if e.state == "port" else "the crosslay"))
		var hyd := l.end_of("hydrant")
		if hyd and (hydrant_states[hyd.hydrant] as Hydrant).valve_open:
			(hydrant_states[hyd.hydrant] as Hydrant).valve_open = false
			_notify("Supply line broke loose: hydrant shut down")
		if l.pts.size() < 2:
			_append(l, _grounded(l.pts[0] + Vector3(0.4, 0.0, 0.0), l.pts[0].y))
		_rebuild(l, 0)
		_update_pressures()
		return
	if l.a.on_rig():
		l.pts[0] = _contact(l.a)
	if l.b.on_rig():
		l.pts[l.pts.size() - 1] = _contact(l.b)
	_rebuild(l, 0)


func _notify(msg: String) -> void:
	last_msg = msg
	hose_event.emit(msg)


# =============================================================================
# HYDRANTS
# =============================================================================

func _hydrant(index: int) -> Hydrant:
	if hydrant_states.has(index):
		return hydrant_states[index]
	var h := Hydrant.new()
	var g: Array = world_data.hydrants[index]
	h.index = index
	h.pos = Vector3(float(g[0]), float(g[2]) + HYD_BASE_Y, float(g[1]))
	h.root = Node3D.new()
	h.root.name = "Hydrant_%d" % index
	h.root.position = h.pos
	add_child(h.root)
	# Operating nut: pentagon sleeve over the one on the static model, so it can turn
	h.nut = Node3D.new()
	h.nut.position = HYD_STEM
	h.root.add_child(h.nut)
	_cylinder(h.nut, 0.037, 0.048, Vector3.ZERO, _brass, 5)
	# Open steamer port, hidden until the cap is off
	h.port = Node3D.new()
	h.port.position = HYD_PORT
	h.port.rotation.x = -PI * 0.5                   # +Y out of the port (-Z)
	h.port.visible = false
	h.root.add_child(h.port)
	_cylinder(h.port, 0.082, 0.030, Vector3(0.0, 0.006, 0.0), _brass)
	_cylinder(h.port, 0.074, 0.030, Vector3(0.0, 0.022, 0.0), _brass)
	_cylinder(h.port, 0.061, 0.004, Vector3(0.0, 0.037, 0.0), _dark)
	var parts := _glb("hydrant_cap_brass.glb")
	h.cap = Node3D.new()
	h.cap.position = HYD_PORT
	h.cap.visible = false
	h.root.add_child(h.cap)
	_mesh_node(h.cap, parts.get("Cap")).scale = Vector3.ONE * 1.1
	h.chain = _mesh_node(h.cap, parts.get("Chain"))
	h.chain.scale = Vector3.ONE * 1.1
	h.chain.visible = false
	hydrant_states[index] = h
	return h


func _start_uncap(h: Hydrant) -> void:
	h.uncapped = true
	h.cap_t = 0.0
	h.snap_t = 0.0
	h.snap_part = "port"
	h.cap.visible = true
	h.port.visible = true
	_show_wrench(h.root, HYD_PORT + Vector3(0.0, 0.0, -0.085), false)
	_spawn_snap_pulse(h.pos + HYD_PORT + Vector3(0.0, 0.0, -0.025), Vector3(0.0, 0.0, -1.0), Color(1.0, 0.80, 0.28), 0.105)
	_play("clink", h.pos + HYD_PORT)
	set_process(true)


func _show_wrench(parent: Node3D, at: Vector3, on_stem: bool) -> void:
	if compartments == null:
		return
	if _wrench_fx == null or not is_instance_valid(_wrench_fx):
		_wrench_fx = Node3D.new()
		add_child(_wrench_fx)
		_wrench_fx_model = compartments.make_hydrant_wrench()
		_wrench_fx.add_child(_wrench_fx_model)
	_wrench_fx.reparent(parent, false)
	# The ring head sits 0.308 m above the grip with its bore along Z. Lay it flat for the stem nut.
	var bas := Basis(Vector3.RIGHT, -PI * 0.5) if on_stem else Basis.IDENTITY
	_wrench_fx_model.transform = Transform3D(bas, -(bas * Vector3(0.0, 0.308, 0.0)))
	_wrench_fx.transform = Transform3D(Basis.IDENTITY, at)
	_wrench_fx.visible = true


func _animate_hydrant(h: Hydrant, delta: float) -> bool:
	if h.cap_t >= 0.0:
		h.cap_t += delta
		var spin := clampf(h.cap_t / 1.0, 0.0, 1.0)
		var turn := spin * spin * TAU * 3.5             # breaks loose, then spins freely
		var fall := clampf((h.cap_t - 1.0) / (CAP_TIME - 1.0), 0.0, 1.0)
		var off := HYD_PORT + Vector3(0.0, 0.0, -0.055 * spin)
		if fall <= 0.0:
			h.cap.transform = Transform3D(Basis(Vector3.BACK, turn), off)
			if _wrench_fx and _wrench_fx.get_parent() == h.root:
				_wrench_fx.transform = Transform3D(Basis(Vector3.BACK, turn), off + Vector3(0.0, 0.0, -0.085))
				_wrench_fx.visible = spin < 0.8
		else:
			var arc := Vector3(0.10, 0.02, -0.16) * sin(fall * PI)
			var rest := Basis(Vector3.UP, -PI * 0.25)
			var swing := Basis(Vector3.BACK, sin(fall * 9.0) * 0.5 * (1.0 - fall))
			h.cap.transform = Transform3D(Basis(Quaternion(Basis(Vector3.BACK, turn)).slerp(Quaternion(rest), fall)) * swing,
				off.lerp(HYD_HANG, fall * fall) + arc)
			h.chain.visible = true
		if h.cap_t >= CAP_TIME:
			h.cap_t = -1.0
			h.cap.transform = Transform3D(Basis(Vector3.UP, -PI * 0.25), HYD_HANG)
			_play("clink", h.pos + HYD_HANG)
			if _wrench_fx:
				_wrench_fx.visible = false
	if h.valve_t >= 0.0:
		var step := minf(delta, VALVE_TIME - h.valve_t)
		h.valve_t += delta
		h.nut_yaw += (-1.0 if h.valve_open else 1.0) * step / VALVE_TIME * TAU * 3.0
		h.nut.rotation.y = h.nut_yaw
		if _wrench_fx and _wrench_fx.get_parent() == h.root:
			_wrench_fx.rotation = Vector3(0.0, h.nut_yaw, 0.0)
		if h.valve_t >= VALVE_TIME:
			h.valve_t = -1.0
			if _wrench_fx:
				_wrench_fx.visible = false
	if h.snap_t >= 0.0:
		h.snap_t += delta
		var u := clampf(h.snap_t / SNAP_PULSE_TIME, 0.0, 1.0)
		var spring := 1.0 + 0.26 * sin(u * PI) * exp(-u * 2.8)
		var target_n: Node3D = h.nut if h.snap_part == "stem" else h.port
		if target_n != null:
			target_n.scale = Vector3.ONE * spring
		if h.snap_t >= SNAP_PULSE_TIME:
			h.snap_t = -1.0
			if target_n != null:
				target_n.scale = Vector3.ONE
	return h.cap_t >= 0.0 or h.valve_t >= 0.0 or h.snap_t >= 0.0


# =============================================================================
# VISUAL COUPLING-SNAP & HYDRANT PULSE + FLOATING NOZZLE TELEMETRY PILL
# =============================================================================

func _spawn_snap_pulse(world_pos: Vector3, axis_dir: Vector3, glow_col: Color, radius: float = 0.095) -> void:
	var root := Node3D.new()
	root.name = "CouplingSnapPulse"
	var dir := axis_dir.normalized() if axis_dir.length_squared() > 0.0001 else Vector3.UP
	var bas := Basis(Quaternion(Vector3.UP, dir))
	root.transform = Transform3D(bas, world_pos)
	add_child(root)

	var collar_mat := StandardMaterial3D.new()
	collar_mat.albedo_color = Color(0.95, 0.74, 0.30, 0.92)
	collar_mat.metallic = 0.95
	collar_mat.roughness = 0.18
	collar_mat.emission_enabled = true
	collar_mat.emission = glow_col
	collar_mat.emission_energy_multiplier = 2.8
	collar_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA

	var collar_mesh := TorusMesh.new()
	collar_mesh.inner_radius = radius * 0.78
	collar_mesh.outer_radius = radius * 1.08
	collar_mesh.rings = 16
	collar_mesh.ring_segments = 10
	var collar := MeshInstance3D.new()
	collar.mesh = collar_mesh
	collar.material_override = collar_mat
	collar.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	root.add_child(collar)

	var halo_mat := StandardMaterial3D.new()
	halo_mat.albedo_color = Color(glow_col.r, glow_col.g, glow_col.b, 0.72)
	halo_mat.emission_enabled = true
	halo_mat.emission = glow_col
	halo_mat.emission_energy_multiplier = 3.4
	halo_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	halo_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA

	var halo_mesh := TorusMesh.new()
	halo_mesh.inner_radius = radius * 1.02
	halo_mesh.outer_radius = radius * 1.24
	halo_mesh.rings = 16
	halo_mesh.ring_segments = 8
	var halo := MeshInstance3D.new()
	halo.mesh = halo_mesh
	halo.material_override = halo_mat
	halo.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	root.add_child(halo)

	_snap_pulses.append({
		"root": root,
		"collar": collar,
		"collar_mat": collar_mat,
		"halo": halo,
		"halo_mat": halo_mat,
		"t": 0.0,
	})
	set_process(true)


func _animate_snap_pulses(delta: float) -> bool:
	if _snap_pulses.is_empty():
		return false
	for i in range(_snap_pulses.size() - 1, -1, -1):
		var sp: Dictionary = _snap_pulses[i]
		sp["t"] = float(sp["t"]) + delta
		var u := clampf(float(sp["t"]) / SNAP_PULSE_TIME, 0.0, 1.0)
		var ease_out := 1.0 - pow(1.0 - u, 3.0)
		var spring := lerpf(1.36, 1.0, ease_out) + 0.14 * sin(u * PI * 2.0) * (1.0 - u)
		var fade := clampf(1.0 - smoothstep(0.45, 1.0, u), 0.0, 1.0)
		var collar: Node3D = sp["collar"]
		var halo: Node3D = sp["halo"]
		var c_mat: StandardMaterial3D = sp["collar_mat"]
		var h_mat: StandardMaterial3D = sp["halo_mat"]
		if is_instance_valid(collar):
			collar.rotation.y = ease_out * PI * 0.5
			collar.scale = Vector3.ONE * spring
		if is_instance_valid(halo):
			halo.scale = Vector3.ONE * lerpf(0.95, 1.55, ease_out)
		if c_mat:
			c_mat.albedo_color.a = 0.92 * fade
			c_mat.emission_energy_multiplier = 2.8 * (1.0 - u)
		if h_mat:
			h_mat.albedo_color.a = 0.72 * (1.0 - u)
			h_mat.emission_energy_multiplier = 3.4 * (1.0 - u)
		if u >= 1.0:
			if is_instance_valid(sp["root"]):
				(sp["root"] as Node3D).queue_free()
			_snap_pulses.remove_at(i)
	return not _snap_pulses.is_empty()


func _build_nozzle_telemetry_ui() -> void:
	if _nozzle_ui_layer != null and is_instance_valid(_nozzle_ui_layer):
		return
	_nozzle_ui_layer = CanvasLayer.new()
	_nozzle_ui_layer.name = "NozzleTelemetryLayer"
	_nozzle_ui_layer.layer = 12
	add_child(_nozzle_ui_layer)

	_nozzle_pill = PanelContainer.new()
	_nozzle_pill.name = "NozzleTelemetryPill"
	_nozzle_pill.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_nozzle_pill.offset_left = -268.0
	_nozzle_pill.offset_right = -18.0
	_nozzle_pill.offset_top = -104.0
	_nozzle_pill.offset_bottom = -18.0
	_nozzle_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_nozzle_pill.visible = false

	_nozzle_pill_style = StyleBoxFlat.new()
	_nozzle_pill_style.bg_color = Color(0.05, 0.08, 0.12, 0.78)
	_nozzle_pill_style.border_color = Color(0.24, 0.94, 0.54, 0.72)
	_nozzle_pill_style.set_border_width_all(1)
	_nozzle_pill_style.border_width_left = 4
	_nozzle_pill_style.set_corner_radius_all(10)
	_nozzle_pill_style.content_margin_left = 10
	_nozzle_pill_style.content_margin_right = 10
	_nozzle_pill_style.content_margin_top = 7
	_nozzle_pill_style.content_margin_bottom = 7
	_nozzle_pill.add_theme_stylebox_override("panel", _nozzle_pill_style)
	_nozzle_ui_layer.add_child(_nozzle_pill)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 5)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_nozzle_pill.add_child(vb)

	# Row 1: Line badge + flow status
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 6)
	hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(hdr)

	_nozzle_dot = ColorRect.new()
	_nozzle_dot.custom_minimum_size = Vector2(8, 8)
	_nozzle_dot.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_nozzle_dot.color = Color(0.95, 0.24, 0.20)
	_nozzle_dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_nozzle_dot)

	_nozzle_line_lbl = Label.new()
	_nozzle_line_lbl.text = "1.75\" PRECONNECT #1"
	_nozzle_line_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_nozzle_line_lbl.add_theme_font_size_override("font_size", 10)
	_nozzle_line_lbl.add_theme_color_override("font_color", Color(0.84, 0.90, 0.96))
	_nozzle_line_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_nozzle_line_lbl)

	_nozzle_state_lbl = Label.new()
	_nozzle_state_lbl.text = "CHARGED"
	_nozzle_state_lbl.add_theme_font_size_override("font_size", 10)
	_nozzle_state_lbl.add_theme_color_override("font_color", Color(0.28, 0.98, 0.56))
	_nozzle_state_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_nozzle_state_lbl)

	# Row 2: PSI | GPM | SLACK
	var vals := HBoxContainer.new()
	vals.add_theme_constant_override("separation", 8)
	vals.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(vals)

	_nozzle_psi_lbl = _make_pill_metric(vals, "PSI", "125")
	_nozzle_gpm_lbl = _make_pill_metric(vals, "GPM", "0")
	_nozzle_slack_lbl = _make_pill_metric(vals, "SLACK", "200 ft")

	# Row 3: Compact Green / Amber / Red Pressure Bar
	_nozzle_bar = ProgressBar.new()
	_nozzle_bar.min_value = 0.0
	_nozzle_bar.max_value = RECOIL_MAX_PSI
	_nozzle_bar.value = 0.0
	_nozzle_bar.show_percentage = false
	_nozzle_bar.custom_minimum_size = Vector2(0, 6)
	_nozzle_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var bar_bg := StyleBoxFlat.new()
	bar_bg.bg_color = Color(1.0, 1.0, 1.0, 0.12)
	bar_bg.set_corner_radius_all(3)
	_nozzle_bar_fill = StyleBoxFlat.new()
	_nozzle_bar_fill.bg_color = Color(0.24, 0.94, 0.54)
	_nozzle_bar_fill.set_corner_radius_all(3)
	_nozzle_bar.add_theme_stylebox_override("background", bar_bg)
	_nozzle_bar.add_theme_stylebox_override("fill", _nozzle_bar_fill)
	_nozzle_bar.add_theme_font_size_override("font_size", 1)
	vb.add_child(_nozzle_bar)


func _make_pill_metric(parent: HBoxContainer, caption: String, initial_val: String) -> Label:
	var col := VBoxContainer.new()
	col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col.add_theme_constant_override("separation", 0)
	col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(col)

	var cap := Label.new()
	cap.text = caption
	cap.add_theme_font_size_override("font_size", 9)
	cap.add_theme_color_override("font_color", Color(0.58, 0.68, 0.78))
	cap.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(cap)

	var val := Label.new()
	val.text = initial_val
	val.add_theme_font_size_override("font_size", 14)
	val.add_theme_color_override("font_color", Color(0.96, 0.98, 1.0))
	val.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col.add_child(val)
	return val


func _is_photo_mode_or_hud_hidden() -> bool:
	if not is_inside_tree():
		return false
	if not _sim_hud_checked:
		_sim_hud_checked = true
		var p := get_parent()
		if p != null:
			for c in p.get_children():
				if c.has_method("is_photo_mode"):
					_sim_hud_ref = c
					break
	if is_instance_valid(_sim_hud_ref):
		if _sim_hud_ref.call("is_photo_mode"):
			return true
		var hr = _sim_hud_ref.get("hud_root")
		if hr is Control and not (hr as Control).visible:
			return true
	var vp := get_viewport()
	if vp != null:
		var cam := vp.get_camera_3d()
		if cam != null and String(cam.name) == "Photo_Camera":
			return true
	return false


func _update_nozzle_telemetry() -> void:
	var show := _hud_visible and held_line != null and held_line.kind == "attack" and held_line.charged() and not _is_photo_mode_or_hud_hidden()
	if not show:
		_nozzle_telemetry_cache = {
			"visible": false, "line_id": "", "psi": 0.0, "gpm": 0.0, "slack_ft": 0.0, "max_ft": 0.0, "flowing": false, "band": "off"
		}
		if _nozzle_pill != null:
			_nozzle_pill.visible = false
		return

	var l := held_line
	var psi := l.psi
	var gpm := (150.0 * sqrt(psi / 100.0)) if _is_spraying_held else 0.0
	var slack_ft := maxf(0.0, (l.max_len - l.length()) / 0.3048)
	var max_ft := l.max_len / 0.3048
	var band := "green"
	var bar_col := Color(0.24, 0.94, 0.54)
	if psi < 75.0 or (psi > 175.0 and psi <= 215.0):
		band = "amber"
		bar_col = Color(1.0, 0.74, 0.22)
	elif psi > 215.0:
		band = "red"
		bar_col = Color(1.0, 0.26, 0.22)

	_nozzle_telemetry_cache = {
		"visible": true,
		"line_id": l.line_id,
		"psi": psi,
		"gpm": gpm,
		"slack_ft": slack_ft,
		"max_ft": max_ft,
		"flowing": _is_spraying_held,
		"band": band,
	}
	if _nozzle_pill == null:
		return

	_nozzle_pill.visible = true
	var is_blue := l.line_id == "preconnect_2"
	_nozzle_dot.color = Color(0.24, 0.62, 1.0) if is_blue else Color(0.96, 0.24, 0.20)
	_nozzle_line_lbl.text = "1.75\" PRECONN #2 (BLUE)" if is_blue else "1.75\" PRECONN #1 (RED)"
	_nozzle_state_lbl.text = "FLOWING" if _is_spraying_held else "CHARGED"
	_nozzle_state_lbl.add_theme_color_override("font_color", Color(0.32, 0.92, 1.0) if _is_spraying_held else bar_col)

	_nozzle_psi_lbl.text = "%d" % roundi(psi)
	_nozzle_psi_lbl.add_theme_color_override("font_color", bar_col)
	_nozzle_gpm_lbl.text = "%d" % roundi(gpm)
	_nozzle_gpm_lbl.add_theme_color_override("font_color", Color(0.36, 0.92, 1.0) if _is_spraying_held else Color(0.72, 0.80, 0.88))
	_nozzle_slack_lbl.text = "TAUT" if slack_ft < 2.0 else "%d ft" % roundi(slack_ft)
	var slack_col := Color(1.0, 0.28, 0.24) if slack_ft < 8.0 else (Color(1.0, 0.76, 0.24) if slack_ft < 28.0 else Color(0.92, 0.96, 1.0))
	_nozzle_slack_lbl.add_theme_color_override("font_color", slack_col)

	_nozzle_bar.value = clampf(psi, 0.0, RECOIL_MAX_PSI)
	_nozzle_bar_fill.bg_color = bar_col
	_nozzle_pill_style.border_color = Color(bar_col.r, bar_col.g, bar_col.b, 0.75)


# =============================================================================
# SOUND
# =============================================================================

func _play(id: String, at: Vector3) -> void:
	if not is_inside_tree() or _sfx.is_empty():
		return
	var p := _sfx[_sfx_i]
	_sfx_i = (_sfx_i + 1) % _sfx.size()
	p.stream = _snd[id]
	p.global_position = at
	p.play()


func _bake_audio() -> void:
	for i in range(3):
		var p := AudioStreamPlayer3D.new()
		p.unit_size = 5.0
		p.max_distance = 60.0
		add_child(p)
		_sfx.append(p)
	var rng := RandomNumberGenerator.new()
	rng.seed = 1109
	#             [time, amplitude, Hz, decay] per metal strike       seconds, hiss level, hiss decay, hiss low-pass
	_snd.clink = _bake(rng, [[0.0, 0.7, 2150.0, 11.0], [0.16, 0.5, 1780.0, 13.0], [0.34, 0.4, 2420.0, 15.0]], 0.75, 0.0, 1.0, 0.5)
	_snd.turn = _bake(rng, [[0.0, 0.5, 620.0, 24.0], [0.45, 0.35, 700.0, 24.0], [0.9, 0.35, 660.0, 24.0]], 1.3, 0.05, 1.0, 0.10)
	_snd.hiss = _bake(rng, [], 2.2, 0.55, 1.3, 0.55)
	_snd.drain = _bake(rng, [], 1.1, 0.35, 3.0, 0.20)
	_snd.couple = _bake(rng, [[0.0, 0.6, 940.0, 30.0], [0.09, 0.7, 1420.0, 22.0], [0.24, 0.4, 1180.0, 26.0]], 0.5, 0.0, 1.0, 0.5)
	_snd.drop = _bake(rng, [[0.0, 0.5, 210.0, 32.0], [0.05, 0.3, 1250.0, 24.0]], 0.35, 0.0, 1.0, 0.5)
	_snd.drag = _bake(rng, [], 0.6, 0.30, 4.0, 0.12)
	_snd.fold_drop = _bake(rng, [[0.04, 0.24, 1560.0, 28.0], [0.11, 0.16, 1180.0, 32.0]], 0.34, 0.26, 5.5, 0.16)
	_snd.shoulder_drop = _bake(rng, [[0.02, 0.42, 320.0, 26.0], [0.09, 0.32, 1340.0, 24.0]], 0.42, 0.30, 4.2, 0.14)


func _bake(rng: RandomNumberGenerator, hits: Array, seconds: float, hiss: float, hiss_decay: float, low_pass: float) -> AudioStreamWAV:
	var rate := 22050
	var n := int(seconds * rate)
	var bytes := PackedByteArray()
	bytes.resize(n * 2)
	var lp := 0.0
	for i in range(n):
		var t := float(i) / rate
		var x := 0.0
		for h: Array in hits:
			var u: float = t - h[0]
			if u >= 0.0 and u < 0.5:
				var w: float = TAU * h[2] * u
				x += h[1] * exp(-u * h[3]) * (0.5 * sin(w) + 0.3 * sin(w * 2.76) + 0.2 * sin(w * 5.4))
		if hiss > 0.0:
			lp += (rng.randf_range(-1.0, 1.0) - lp) * low_pass
			x += lp * hiss * minf(t * 14.0, 1.0) * exp(-t * hiss_decay)
		x *= minf((seconds - t) * 50.0, 1.0)
		bytes.encode_s16(i * 2, int(clampf(x, -1.0, 1.0) * 26000.0))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = rate
	wav.data = bytes
	return wav
