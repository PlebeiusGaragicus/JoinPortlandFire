class_name TactileWallContact
extends CanvasLayer
## V15F — Zero-Visibility Tactile Wall-Hugging, Doorway/Window Feel & Hose-Line Coupling Orientation System
##
## Layer 13 (strictly ABOVE SCBAMaskOverlay layer 12) so gloved-hand tactile cues remain crystal clear
## even in 100% pitch-black zero-visibility smoke while On Air.
##
## Features:
##   1. Continuous 360° short-range tactile physics probing (0.06 s cadence on foot):
##      - Left Hand (-right, 0.95 m @ chest y+1.15 & waist y+0.70)
##      - Right Hand (+right, 0.95 m @ chest & waist)
##      - Front Reach (+fwd, 1.05 m @ chest & waist)
##      - Floor Edge / Stair Drop Probe (0.72 m ahead @ y+0.45, casting down 1.60 m for drops > 0.45 m)
##      - Smart classification: WALL (drywall / interior partition / brick / exterior), WINDOW SILL / COUNTER,
##        DOORWAY / OPENING GAP! (armed after >= 0.4 s continuous wall contact, clears > 0.35 m, held 1.8 s), VEHICLE
##      - Charged Attack Hose-Line Coupling Feel (within 1.25 m -> "Smooth, Bump, Bump, To the Pump!" exit direction)
##      - Unrescued Victim Tactile Sweep (within 1.45 m, line-of-reach clear of solid walls)
##      - Wall-Hug Orientation Memory ("LEFT-HAND SEARCH" / "RIGHT-HAND SEARCH" + consecutive seconds)
##   2. Pure Retina Vector Custom `_draw()` Edge Indicators (zero external assets, HDR-safe [0, 1] colors,
##      `use_hdr_2d` perceptual alpha scaling, smart daylight vs smoke/On-Air opacity scaling).
##   3. Soft synthesized gloved-fabric PCM audio taps (rate-limited >= 0.45 s) + gentle gamepad haptics.

signal tactile_event(event_kind: String, message: String)

# =============================================================================
# CONSTANTS & TUNING
# =============================================================================

const LAYER_INDEX: int = 13

# Probing geometry & cadence
const PROBE_INTERVAL_S: float = 0.06
const PROBE_MASK: int = 1 | 2 | 4 | 16        # Ground/Floors | Buildings/Walls | Vehicles | Props
const WALL_MASK: int = 2
const VEHICLE_LAYER_BIT: int = 4
const PROP_LAYER_BIT: int = 16

const SIDE_REACH_M: float = 0.95
const FRONT_REACH_M: float = 1.05
const CHEST_Y: float = 1.15
const WAIST_Y: float = 0.70
const SILL_DEPTH_DIFF_M: float = 0.35         # Waist hits >= 0.35 m closer than chest -> sill/counter

const FLOOR_AHEAD_M: float = 0.72
const FLOOR_START_Y: float = 0.45
const FLOOR_CAST_DEPTH_M: float = 1.60
const FLOOR_DROP_THRESH_M: float = 0.45

# Doorway / opening gap & door-jamb detection
const DOORWAY_MIN_WALL_S: float = 0.40        # Wall contact duration required before a gap counts as doorway
const DOORWAY_CLEAR_DELTA_M: float = 0.35     # Sudden clearance > 0.35 m beyond tracked wall distance
const DOORWAY_HOLD_S: float = 1.80            # Keep doorway cue active for 1.8 s after passing edge
const JAMB_HOLD_S: float = 1.10               # Brief tactile memory after brushing a door-jamb edge
const JAMB_STEP_MIN_M: float = 0.08           # Lead-hand vs side-hand depth step revealing doorframe casing
const LEAD_SWEEP_ANGLE_RAD: float = 0.44      # ~25 deg forward sweep of gloved back-of-hand along wall

# Wall-hug orientation memory
const WALL_HUG_GRACE_S: float = 2.40          # Grace period to round corners / cross doorways without losing search side
const TELEPORT_RESET_M: float = 2.50          # Sudden jump > 2.5 m resets tactile memory cleanly

# Hose-line & victim tactile sweep ranges
const HOSE_REACH_M: float = 1.25
const HOSE_LEVEL_TOL_M: float = 1.80
const HOSE_CHARGED_PSI: float = 20.0
const VICTIM_REACH_M: float = 1.45
const VICTIM_LEVEL_TOL_M: float = 1.60

# Smart daylight vs dense smoke (< 2.5 m visibility) / On-Air opacity scaling
const DENSE_SMOKE_VIS_M: float = 2.5          # Real PF&R blackout search threshold: visibility < 2.5 m
const DAYLIGHT_OBSCURE_THRESH: float = 0.25
const DAYLIGHT_ALPHA: float = 0.28
const DAYLIGHT_WALL_DIST_M: float = 0.65      # Clear daylight only shows faint wall cue when pressed < 0.65 m
const SMOKE_ALPHA_MIN: float = 0.72
const SMOKE_ALPHA_MAX: float = 0.96
const ON_AIR_ALPHA_MIN: float = 0.76

# Tactile audio & haptics (strictly rate-limited >= 0.45 s)
const AUDIO_COOLDOWN_S: float = 0.48
const SCRAPE_COOLDOWN_MIN_S: float = 0.56
const SCRAPE_COOLDOWN_MAX_S: float = 0.88
const SCRAPE_SPEED_MIN_MPS: float = 0.35
const AUDIO_RATE: int = 22050
const AUDIO_VOLUME_DB: float = -13.5
const SCRAPE_VOLUME_DB: float = -16.8

# Canonical surface labels
const SURF_WALL: String = "WALL"
const SURF_SILL: String = "WINDOW SILL / COUNTER"
const SURF_DOORWAY: String = "DOORWAY / OPENING GAP!"
const SURF_DOOR_JAMB: String = "DOOR JAMB / FRAME"
const SURF_VEHICLE: String = "VEHICLE"
const SURF_OVERHEAD: String = "OVERHEAD / LINTEL"

# HDR-safe palette (strictly clamped within [0.0, 1.0])
const COL_AMBER := Color(0.96, 0.72, 0.26, 1.0)
const COL_CYAN := Color(0.30, 0.86, 0.96, 1.0)
const COL_DOORWAY := Color(0.24, 0.94, 0.76, 1.0)
const COL_JAMB := Color(0.98, 0.84, 0.34, 1.0)
const COL_SILL := Color(0.42, 0.82, 0.98, 1.0)
const COL_DROP := Color(0.98, 0.44, 0.14, 1.0)
const COL_HOSE := Color(0.96, 0.76, 0.24, 1.0)
const COL_VICTIM := Color(0.28, 0.96, 0.56, 1.0)
const COL_VEHICLE := Color(0.86, 0.82, 0.68, 1.0)
const COL_GLASS_BG := Color(0.03, 0.05, 0.08, 0.86)
const COL_TEXT_MAIN := Color(0.95, 0.97, 1.00, 0.98)
const COL_TEXT_SUB := Color(0.72, 0.82, 0.90, 0.92)


# =============================================================================
# INTERNAL SIDE STATE
# =============================================================================

class _SideProbeState extends RefCounted:
	var hit: bool = false
	var chest_hit: bool = false
	var waist_hit: bool = false
	var surface: String = ""
	var material: String = ""
	var dist_m: float = INF
	var chest_dist_m: float = INF
	var waist_dist_m: float = INF
	var collider_name: String = ""
	var wall_continuous_s: float = 0.0
	var had_qualified_wall: bool = false
	var last_wall_dist_m: float = 0.55
	var doorway_gap: bool = false
	var doorway_timer: float = 0.0
	var jamb_edge: bool = false
	var jamb_timer: float = 0.0
	var lead_clear: bool = false
	var was_contact: bool = false

	func clear_all() -> void:
		hit = false
		chest_hit = false
		waist_hit = false
		surface = ""
		material = ""
		dist_m = INF
		chest_dist_m = INF
		waist_dist_m = INF
		collider_name = ""
		wall_continuous_s = 0.0
		had_qualified_wall = false
		last_wall_dist_m = 0.55
		doorway_gap = false
		doorway_timer = 0.0
		jamb_edge = false
		jamb_timer = 0.0
		lead_clear = false
		was_contact = false

	func to_dict(include_doorway: bool) -> Dictionary:
		var out := {
			"hit": hit,
			"surface": surface,
			"material": material,
			"dist_m": dist_m if is_finite(dist_m) else -1.0,
			"chest_hit": chest_hit,
			"waist_hit": waist_hit,
			"collider_name": collider_name,
		}
		if include_doorway:
			out["doorway_gap"] = doorway_gap
			out["doorway_timer"] = doorway_timer
			out["jamb_edge"] = jamb_edge
			out["lead_clear"] = lead_clear
			out["wall_continuous_s"] = wall_continuous_s
		return out


# =============================================================================
# CUSTOM RETINA VECTOR OVERLAY CONTROL (Zero External Assets)
# =============================================================================

class _TactileCanvas extends Control:
	var owner_layer: TactileWallContact = null

	func _draw() -> void:
		if owner_layer != null:
			owner_layer._draw_tactile_hud(self)


# =============================================================================
# MEMBER VARIABLES
# =============================================================================

var _player: Node3D = null
var _world_data: WorldData = null
var _hose: Node = null
var _victim: Node = null

var _hud_visible: bool = true
var _obscure_01: float = 0.0
var _visibility_m: float = 30.0
var _on_air: bool = false

var _probe_accum: float = 0.0
var _sim_clock: float = 0.0
var _prev_player_pos: Vector3 = Vector3.INF
var _player_speed_mps: float = 0.0
var _sweep_scroll: float = 0.0
var _probing_active: bool = false

# Live tactile probe states
var _left := _SideProbeState.new()
var _right := _SideProbeState.new()
var _front := _SideProbeState.new()

var _floor_drop_detected: bool = false
var _floor_drop_m: float = 0.0
var _floor_drop_label: String = ""
var _was_floor_drop: bool = false

var _hose_detected: bool = false
var _hose_dist_m: float = -1.0
var _hose_charged: bool = false
var _hose_exit_dir_label: String = ""
var _hose_exit_arrow: String = ""
var _hose_exit_rel_angle: float = 0.0
var _hose_cue: String = ""
var _hose_line_id: String = ""
var _was_hose_detected: bool = false

var _victim_detected: bool = false
var _victim_dist_m: float = -1.0
var _victim_name: String = ""
var _victim_rel_dir: String = ""
var _victim_cue: String = ""
var _was_victim_detected: bool = false

# Wall-hug orientation memory & inside-corner guidance
var _wall_hug_side: String = ""
var _wall_hug_seconds: float = 0.0
var _wall_hug_grace_s: float = 0.0
var _search_mode: String = ""
var _corner_ahead: bool = false
var _corner_turn_hint: String = ""

# Visual smoothing state (0..1 per indicator channel)
var _vis_left: float = 0.0
var _vis_right: float = 0.0
var _vis_front: float = 0.0
var _vis_drop: float = 0.0
var _vis_hose: float = 0.0
var _vis_victim: float = 0.0
var _vis_any_last: bool = false

# Canvas & synthesized PCM audio
var _canvas: _TactileCanvas = null
var _sfx_player: AudioStreamPlayer = null
var _scrape_player: AudioStreamPlayer = null
var _wav_wall_tap: AudioStreamWAV = null
var _wav_doorway_brush: AudioStreamWAV = null
var _wav_hose_clink: AudioStreamWAV = null
var _wav_drop_warn: AudioStreamWAV = null
var _wav_glove_scrape: AudioStreamWAV = null
var _wav_jamb_knock: AudioStreamWAV = null
var _last_audio_time: float = -10.0
var _scrape_timer: float = 0.0


# =============================================================================
# LIFECYCLE & PUBLIC API
# =============================================================================

func _init() -> void:
	name = "TactileWallContact"
	layer = LAYER_INDEX


func _ready() -> void:
	layer = LAYER_INDEX
	_ensure_ui()
	_ensure_audio()
	visible = _hud_visible


## Wires the firefighter player, WorldData, optional ModularHoseSystem, and optional VictimSearchAndRescue.
func setup(player_ref: Node3D, wd: WorldData, hose_ref: Node = null, victim_ref: Node = null) -> void:
	_player = player_ref
	_world_data = wd
	_hose = hose_ref
	_victim = victim_ref
	layer = LAYER_INDEX
	_ensure_ui()
	_ensure_audio()
	reset_memory()
	if _player != null and is_instance_valid(_player) and _player.is_inside_tree():
		_prev_player_pos = _player.global_position


## Sets live smoke obscurity [0..1], SCBA On-Air state, and optional physical visibility distance (m)
## to dynamically scale zero-visibility tactile wall-contact guidance (crisp blackout mode when visibility < 2.5 m).
func set_visibility_obscure(obscure_01: float, on_air: bool, visibility_m: float = -1.0) -> void:
	_obscure_01 = clampf(obscure_01, 0.0, 1.0) if is_finite(obscure_01) else 0.0
	_on_air = on_air
	if visibility_m >= 0.0 and is_finite(visibility_m):
		_visibility_m = maxf(visibility_m, 0.05)
	else:
		_visibility_m = _estimate_visibility_m(_obscure_01)


## Sets physical smoke visibility distance directly in meters (dense blackout search engages below 2.5 m).
func set_smoke_visibility_m(visibility_m: float) -> void:
	_visibility_m = maxf(visibility_m, 0.05) if is_finite(visibility_m) else 30.0
	if _visibility_m < DENSE_SMOKE_VIS_M:
		var implied := clampf(1.0 - (_visibility_m / DENSE_SMOKE_VIS_M) * 0.52, 0.48, 0.98)
		_obscure_01 = maxf(_obscure_01, implied)


func get_smoke_visibility_m() -> float:
	return _visibility_m


static func _estimate_visibility_m(obscure_01: float) -> float:
	## SFPE Jin optical-density visibility mapping: obscure 0.0 -> 30 m, 0.45 -> ~2.4 m, 0.75 -> ~0.85 m, 0.95 -> ~0.30 m.
	if obscure_01 <= 0.01:
		return 30.0
	var k_ext := 0.10 + pow(clampf(obscure_01, 0.0, 1.0), 1.85) * 10.5
	return clampf(3.0 / k_ext, 0.25, 30.0)


## Shows or hides the tactile overlay (e.g., Photo Mode or clean HUD toggle).
func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	visible = vis
	if _canvas != null:
		_canvas.visible = vis


## Clears wall-hug orientation memory, doorway timers, and contact edge trackers.
func reset_memory() -> void:
	_left.clear_all()
	_right.clear_all()
	_front.clear_all()
	_floor_drop_detected = false
	_floor_drop_m = 0.0
	_floor_drop_label = ""
	_was_floor_drop = false
	_hose_detected = false
	_hose_dist_m = -1.0
	_hose_charged = false
	_hose_exit_dir_label = ""
	_hose_exit_arrow = ""
	_hose_exit_rel_angle = 0.0
	_hose_cue = ""
	_hose_line_id = ""
	_was_hose_detected = false
	_victim_detected = false
	_victim_dist_m = -1.0
	_victim_name = ""
	_victim_rel_dir = ""
	_victim_cue = ""
	_was_victim_detected = false
	_wall_hug_side = ""
	_wall_hug_seconds = 0.0
	_wall_hug_grace_s = 0.0
	_search_mode = ""
	_corner_ahead = false
	_corner_turn_hint = ""
	_player_speed_mps = 0.0
	_scrape_timer = 0.0
	_prev_player_pos = Vector3.INF


## Forces a single deterministic tactile physics probe step (also called automatically on 0.06 s cadence).
func step_probe(dt: float = PROBE_INTERVAL_S) -> Dictionary:
	var safe_dt := clampf(dt, 0.001, 0.5)
	_sim_clock += safe_dt
	_run_tactile_probe(safe_dt)
	return get_contact_snapshot()


## Returns a complete read-only snapshot of all active tactile contacts & wall-hug orientation memory.
func get_contact_snapshot() -> Dictionary:
	var any_hit := (
		_left.hit or _left.doorway_gap
		or _right.hit or _right.doorway_gap
		or _front.hit
		or _floor_drop_detected
		or _hose_detected
		or _victim_detected
	)
	return {
		"active": _probing_active,
		"any_contact": any_hit,
		"left": _left.to_dict(true),
		"right": _right.to_dict(true),
		"front": _front.to_dict(false),
		"floor_drop": {
			"detected": _floor_drop_detected,
			"drop_m": _floor_drop_m,
			"label": _floor_drop_label,
		},
		"hose": {
			"detected": _hose_detected,
			"dist_m": _hose_dist_m,
			"charged": _hose_charged,
			"exit_dir_label": _hose_exit_dir_label,
			"exit_arrow": _hose_exit_arrow,
			"exit_rel_angle_rad": _hose_exit_rel_angle,
			"cue": _hose_cue,
			"line_id": _hose_line_id,
		},
		"victim": {
			"detected": _victim_detected,
			"dist_m": _victim_dist_m,
			"name": _victim_name,
			"rel_dir_label": _victim_rel_dir,
			"cue": _victim_cue,
		},
		"search_mode": _search_mode,
		"wall_hug_side": _wall_hug_side,
		"wall_hug_seconds": _wall_hug_seconds,
		"corner_ahead": _corner_ahead,
		"corner_turn_hint": _corner_turn_hint,
		"left_surface": _left.surface,
		"right_surface": _right.surface,
		"front_surface": _front.surface,
		"left_jamb": _left.jamb_edge,
		"right_jamb": _right.jamb_edge,
		"floor_drop_detected": _floor_drop_detected,
		"hose_cue": _hose_cue,
		"victim_cue": _victim_cue,
		"obscure_01": _obscure_01,
		"visibility_m": _visibility_m,
		"dense_smoke": _is_dense_smoke(),
		"on_air": _on_air,
		"visual_alpha": _compute_master_alpha(),
	}


# =============================================================================
# RUNTIME LOOP (0.06 s Physics Probing + Smooth Visual Interpolation)
# =============================================================================

func _physics_process(delta: float) -> void:
	_sim_clock += delta
	_probe_accum += delta
	if _probe_accum < PROBE_INTERVAL_S:
		return
	var step_dt := _probe_accum
	_probe_accum = 0.0
	_run_tactile_probe(step_dt)


func _process(delta: float) -> void:
	if not _hud_visible or _canvas == null:
		return
	var k := 1.0 - exp(-14.0 * clampf(delta, 0.0, 0.1))
	var high_vis_tactile := _is_high_tactile_mode()

	var want_left := 1.0 if (_probing_active and (_left.doorway_gap or (_left.hit and (high_vis_tactile or _left.dist_m < DAYLIGHT_WALL_DIST_M)))) else 0.0
	var want_right := 1.0 if (_probing_active and (_right.doorway_gap or (_right.hit and (high_vis_tactile or _right.dist_m < DAYLIGHT_WALL_DIST_M)))) else 0.0
	var want_front := 1.0 if (_probing_active and _front.hit and (high_vis_tactile or _front.dist_m < DAYLIGHT_WALL_DIST_M)) else 0.0
	var want_drop := 1.0 if (_probing_active and _floor_drop_detected) else 0.0
	var want_hose := 1.0 if (_probing_active and _hose_detected) else 0.0
	var want_victim := 1.0 if (_probing_active and _victim_detected) else 0.0

	_vis_left = lerpf(_vis_left, want_left, k)
	_vis_right = lerpf(_vis_right, want_right, k)
	_vis_front = lerpf(_vis_front, want_front, k)
	_vis_drop = lerpf(_vis_drop, want_drop, k)
	_vis_hose = lerpf(_vis_hose, want_hose, k)
	_vis_victim = lerpf(_vis_victim, want_victim, k)

	var any_visible := (
		_vis_left > 0.006 or _vis_right > 0.006 or _vis_front > 0.006
		or _vis_drop > 0.006 or _vis_hose > 0.006 or _vis_victim > 0.006
	)
	if any_visible:
		_vis_any_last = true
		_canvas.queue_redraw()
	elif _vis_any_last:
		_vis_left = 0.0
		_vis_right = 0.0
		_vis_front = 0.0
		_vis_drop = 0.0
		_vis_hose = 0.0
		_vis_victim = 0.0
		_vis_any_last = false
		_canvas.queue_redraw()


# =============================================================================
# CORE TACTILE PHYSICS PROBING
# =============================================================================

func _is_player_on_foot() -> bool:
	if _player == null or not is_instance_valid(_player) or not _player.is_inside_tree():
		return false
	var active_v: Variant = _player.get("is_active")
	if active_v != null and not bool(active_v):
		return false
	var god_v: Variant = _player.get("is_god_mode")
	if god_v != null and bool(god_v):
		return false
	return true


func _player_exclude_rids() -> Array[RID]:
	var rids: Array[RID] = []
	if _player is CollisionObject3D:
		var r := (_player as CollisionObject3D).get_rid()
		if r.is_valid():
			rids.append(r)
	elif _player.has_method("get_rid"):
		var rv: Variant = _player.call("get_rid")
		if rv is RID and (rv as RID).is_valid():
			rids.append(rv as RID)
	var carried: Variant = _player.get("carried_object")
	if carried is CollisionObject3D and is_instance_valid(carried):
		var cr := (carried as CollisionObject3D).get_rid()
		if cr.is_valid():
			rids.append(cr)
	return rids


func _get_player_axes() -> Array[Vector3]:
	var b := _player.global_basis
	var fwd := Vector3(-b.z.x, 0.0, -b.z.z)
	if fwd.length_squared() < 1e-6:
		fwd = Vector3.FORWARD
	else:
		fwd = fwd.normalized()
	var right := Vector3(b.x.x, 0.0, b.x.z)
	if right.length_squared() < 1e-6:
		right = fwd.cross(Vector3.UP).normalized()
	else:
		right = right.normalized()
	return [fwd, right]


func _run_tactile_probe(dt: float) -> void:
	if not _is_player_on_foot():
		if _probing_active:
			reset_memory()
			_probing_active = false
		return

	var w3d: World3D = _player.get_world_3d()
	if w3d == null:
		_probing_active = false
		return
	var space: PhysicsDirectSpaceState3D = w3d.direct_space_state
	if space == null:
		_probing_active = false
		return

	_probing_active = true
	var origin: Vector3 = _player.global_position
	var step_dist := 0.0
	if _prev_player_pos.is_finite():
		step_dist = origin.distance_to(_prev_player_pos)
		if step_dist > TELEPORT_RESET_M:
			reset_memory()
			step_dist = 0.0
	_prev_player_pos = origin
	_player_speed_mps = step_dist / maxf(dt, 0.001)
	if _player is CharacterBody3D:
		var pv := (_player as CharacterBody3D).velocity
		_player_speed_mps = maxf(_player_speed_mps, Vector2(pv.x, pv.z).length())
	_sweep_scroll = fposmod(_sweep_scroll + _player_speed_mps * dt * 1.8, TAU)

	var axes := _get_player_axes()
	var fwd: Vector3 = axes[0]
	var right: Vector3 = axes[1]
	var exclude := _player_exclude_rids()

	# 1. Left Hand, Right Hand (with forward-angled lead-hand jamb sweep!) & Front Reach probes (dual-height chest + waist)
	_probe_direction(space, origin, -right, fwd, SIDE_REACH_M, exclude, _left, true, "left", dt)
	_probe_direction(space, origin, right, fwd, SIDE_REACH_M, exclude, _right, true, "right", dt)
	_probe_direction(space, origin, fwd, fwd, FRONT_REACH_M, exclude, _front, false, "front", dt)

	# 2. Wall-Hug Orientation Memory, Inside-Corner Guidance & Gloved-Hand Wall Scrape Audio
	_update_wall_hug_memory(dt)
	_update_glove_scrape_audio(dt)

	# 3. Floor Edge / Stair Drop Probe (0.72 m ahead @ y+0.45, casting down 1.60 m)
	_probe_floor_drop(space, origin, fwd, exclude)

	# 4. Charged Attack Hose-Line Coupling Orientation ("Smooth, Bump, Bump, To the Pump!")
	_probe_hoseline_contact(origin, fwd, right)

	# 5. Unrescued Victim Tactile Sweep
	_probe_victim_contact(space, origin, fwd, right, exclude)


func _ray(space: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, mask: int, exclude: Array[RID]) -> Dictionary:
	var q := PhysicsRayQueryParameters3D.create(from, to, mask, exclude)
	q.hit_from_inside = false
	q.hit_back_faces = true
	return space.intersect_ray(q)


func _probe_direction(
	space: PhysicsDirectSpaceState3D,
	origin: Vector3,
	dir: Vector3,
	fwd: Vector3,
	reach: float,
	exclude: Array[RID],
	st: _SideProbeState,
	track_doorway: bool,
	side_tag: String,
	dt: float
) -> void:
	var chest_from := origin + Vector3(0.0, CHEST_Y, 0.0)
	var waist_from := origin + Vector3(0.0, WAIST_Y, 0.0)
	var hit_c := _ray(space, chest_from, chest_from + dir * reach, PROBE_MASK, exclude)
	var hit_w := _ray(space, waist_from, waist_from + dir * reach, PROBE_MASK, exclude)

	var has_c := not hit_c.is_empty()
	var has_w := not hit_w.is_empty()
	var dist_c := chest_from.distance_to(hit_c["position"] as Vector3) if has_c else INF
	var dist_w := waist_from.distance_to(hit_w["position"] as Vector3) if has_w else INF

	st.chest_hit = has_c
	st.waist_hit = has_w
	st.chest_dist_m = dist_c
	st.waist_dist_m = dist_w

	var prev_wall_dist := st.last_wall_dist_m
	var was_qualified := st.had_qualified_wall
	var was_doorway := st.doorway_gap

	var new_hit := has_c or has_w
	var new_surface := ""
	var new_material := ""
	var new_dist := minf(dist_c, dist_w)
	var col_name := ""

	if new_hit:
		var primary_hit := hit_w if (has_w and (not has_c or dist_w <= dist_c)) else hit_c
		var col: Object = primary_hit.get("collider", null)
		var classified := _classify_hit(col, has_c, has_w, dist_c, dist_w)
		new_surface = str(classified["surface"])
		new_material = str(classified["material"])
		col_name = str(classified["collider_name"])
		if new_surface == SURF_SILL:
			new_dist = dist_w
		elif new_surface == SURF_OVERHEAD:
			new_dist = dist_c

	# Doorway / Opening Gap & Door-Jamb Tactile Recognition (left & right hands)
	if track_doorway:
		if st.doorway_timer > 0.0:
			st.doorway_timer = maxf(0.0, st.doorway_timer - dt)
			if st.doorway_timer <= 0.0:
				st.doorway_gap = false
		if st.jamb_timer > 0.0:
			st.jamb_timer = maxf(0.0, st.jamb_timer - dt)
			if st.jamb_timer <= 0.0:
				st.jamb_edge = false
		st.lead_clear = false

		var is_solid_wall := new_hit and (new_surface == SURF_WALL or new_surface == SURF_DOOR_JAMB)
		var sudden_recede := (
			was_qualified
			and new_surface != SURF_SILL
			and (
				(not new_hit)
				or (is_solid_wall and (new_dist - prev_wall_dist) > DOORWAY_CLEAR_DELTA_M)
			)
		)

		var confirmed_doorway := false
		if sudden_recede:
			if new_hit:
				# Recessed wall is already confirmed > 0.35 m deeper than previous wall distance
				confirmed_doorway = true
			else:
				# Confirm open gap extends > 0.35 m beyond the tracked wall surface
				var confirm_reach := maxf(reach, prev_wall_dist + DOORWAY_CLEAR_DELTA_M + 0.06)
				var check_c := _ray(space, chest_from, chest_from + dir * confirm_reach, PROBE_MASK, exclude)
				var check_w := _ray(space, waist_from, waist_from + dir * confirm_reach, PROBE_MASK, exclude)
				var deep_dist := minf(
					chest_from.distance_to(check_c["position"] as Vector3) if not check_c.is_empty() else INF,
					waist_from.distance_to(check_w["position"] as Vector3) if not check_w.is_empty() else INF
				)
				confirmed_doorway = (deep_dist - prev_wall_dist) > DOORWAY_CLEAR_DELTA_M

		# Angled forward lead-hand sweep (25 deg ahead along wall) to recognize upcoming door-jamb / frame edge!
		var caught_jamb := (new_surface == SURF_DOOR_JAMB)
		if is_solid_wall and not confirmed_doorway:
			var lead_dir := (dir * cos(LEAD_SWEEP_ANGLE_RAD) + fwd * sin(LEAD_SWEEP_ANGLE_RAD)).normalized()
			var lead_reach := reach * 1.12
			var lead_c := _ray(space, chest_from, chest_from + lead_dir * lead_reach, PROBE_MASK, exclude)
			var lead_w := _ray(space, waist_from, waist_from + lead_dir * lead_reach, PROBE_MASK, exclude)
			var lead_d := minf(
				chest_from.distance_to(lead_c["position"] as Vector3) if not lead_c.is_empty() else INF,
				waist_from.distance_to(lead_w["position"] as Vector3) if not lead_w.is_empty() else INF
			)
			var expected_d := new_dist / maxf(cos(LEAD_SWEEP_ANGLE_RAD), 0.5)
			if lead_d > expected_d + DOORWAY_CLEAR_DELTA_M * 0.85:
				st.lead_clear = true
				caught_jamb = true
			elif is_finite(lead_d) and absf(lead_d - expected_d) > JAMB_STEP_MIN_M and absf(lead_d - expected_d) < DOORWAY_CLEAR_DELTA_M:
				if new_material == "DOOR / JAMB" or new_material == "DOOR FRAME":
					caught_jamb = true
			# Sweeping off a doorway void back onto solid wall catches the trailing door jamb!
			if was_doorway and not st.was_contact:
				caught_jamb = true

		if confirmed_doorway:
			st.doorway_gap = true
			st.doorway_timer = DOORWAY_HOLD_S
			st.jamb_edge = false
			st.jamb_timer = 0.0
			st.wall_continuous_s = 0.0
			st.had_qualified_wall = false
			_play_tactile_feedback("doorway")
			tactile_event.emit("doorway_" + side_tag, "%s: %s" % [side_tag.to_upper(), SURF_DOORWAY])
		elif is_solid_wall:
			if caught_jamb:
				var newly_jamb := not st.jamb_edge
				st.jamb_edge = true
				st.jamb_timer = JAMB_HOLD_S
				new_surface = SURF_DOOR_JAMB
				if st.lead_clear:
					new_material = "JAMB — OPENING AHEAD"
				elif new_material == "SOLID WALL" or new_material == "INTERIOR DRYWALL":
					new_material = "DOOR JAMB / TRIM"
				if newly_jamb and _is_high_tactile_mode():
					_play_tactile_feedback("jamb")
					tactile_event.emit("jamb_" + side_tag, "%s: %s" % [side_tag.to_upper(), SURF_DOOR_JAMB])
			st.wall_continuous_s += dt
			st.last_wall_dist_m = new_dist
			if st.wall_continuous_s >= DOORWAY_MIN_WALL_S:
				st.had_qualified_wall = true
		else:
			st.wall_continuous_s = 0.0
			st.had_qualified_wall = false

	# Fresh solid contact tactile tap (wall / sill / door-jamb / vehicle)
	var fresh_solid := new_hit and not st.was_contact
	if fresh_solid:
		var high_vis := _is_high_tactile_mode()
		if high_vis or new_dist < DAYLIGHT_WALL_DIST_M:
			var tap_kind := "jamb" if (new_surface == SURF_DOOR_JAMB or new_surface == SURF_SILL) else "wall"
			_play_tactile_feedback(tap_kind)
			tactile_event.emit("contact_" + side_tag, "%s: %s" % [side_tag.to_upper(), new_surface])

	st.hit = new_hit
	st.dist_m = new_dist
	st.collider_name = col_name
	st.was_contact = new_hit

	if new_hit:
		st.surface = new_surface
		st.material = new_material
	elif track_doorway and st.doorway_gap:
		st.surface = SURF_DOORWAY
		st.material = "OPENING"
	else:
		st.surface = ""
		st.material = ""


func _classify_hit(col: Object, has_c: bool, has_w: bool, dist_c: float, dist_w: float) -> Dictionary:
	var col_name := ""
	var chain := ""
	var col_layer := 0
	var dest_kind := ""

	if col is CollisionObject3D:
		col_layer = (col as CollisionObject3D).collision_layer
	if col is Node:
		var n := col as Node
		col_name = String(n.name)
		if n.has_meta("destructible_kind"):
			dest_kind = str(n.get_meta("destructible_kind")).to_lower()
		var parts: PackedStringArray = PackedStringArray()
		var cur: Node = n
		var depth := 0
		while cur != null and depth < 4:
			parts.append(String(cur.name).to_lower())
			cur = cur.get_parent()
			depth += 1
		chain = " ".join(parts)

	# 1. Vehicle layer (Layer 3 / bit 4) or explicit vehicle node naming
	if (col_layer & VEHICLE_LAYER_BIT) != 0 or _has_any(chain, ["engine9", "vehicle", "apparatus", "ambulance", "chief_c4", "trimet", "firetruck"]):
		return {"surface": SURF_VEHICLE, "material": "APPARATUS / VEHICLE", "collider_name": col_name}

	# 2. Waist hits ONLY (chest clear!) OR chest passes > 0.35 m behind waist -> WINDOW SILL / COUNTER
	if has_w and (not has_c or (dist_c - dist_w) > SILL_DEPTH_DIFF_M):
		var is_counter := _has_any(chain, ["counter", "desk", "table", "cabinet", "bench", "vanity", "island"])
		var sill_mat := "COUNTER / LEDGE" if is_counter else ("WINDOW SILL — CHECK EGRESS" if _has_any(chain, ["window", "sill", "exterior", "facade", "b_walls", "siding"]) else "WINDOW SILL")
		return {"surface": SURF_SILL, "material": sill_mat, "collider_name": col_name}

	# 3. Chest hits ONLY (waist clear) -> overhead beam / door header / lintel
	if has_c and not has_w:
		return {"surface": SURF_OVERHEAD, "material": "LINTEL / BEAM", "collider_name": col_name}

	# 4. Explicit door frame / jamb casing detection
	if _has_any(dest_kind, ["door"]) or _has_any(chain, ["jamb", "doorframe", "door_frame", "casing", "door_trim"]):
		return {"surface": SURF_DOOR_JAMB, "material": "DOOR JAMB / TRIM", "collider_name": col_name}

	# 5. Both chest & waist hit -> WALL (with smart drywall / brick / exterior / interior partition detail)
	var wall_mat := "SOLID WALL"
	if dest_kind != "":
		if _has_any(dest_kind, ["partition", "interior", "drywall", "stud"]):
			wall_mat = "INTERIOR DRYWALL"
		elif _has_any(dest_kind, ["brick", "masonry"]):
			wall_mat = "BRICK / EXTERIOR"
		elif _has_any(dest_kind, ["exterior", "shell", "facade", "wall"]):
			wall_mat = "EXTERIOR WALL"
	elif _has_any(chain, ["drywall", "partition", "interiorsolids", "interior", "gypsum", "sheetrock", "stud"]):
		wall_mat = "INTERIOR DRYWALL"
	elif _has_any(chain, ["brick", "masonry", "cmu", "concrete", "stone", "station9"]):
		wall_mat = "BRICK / EXTERIOR"
	elif _has_any(chain, ["exterior", "facade", "shell", "siding", "colcell", "b_walls", "outer"]):
		wall_mat = "EXTERIOR WALL"
	elif _has_any(chain, ["stair", "banister", "rail"]):
		wall_mat = "STAIRWELL WALL"
	elif _has_any(chain, ["door", "frame"]):
		return {"surface": SURF_DOOR_JAMB, "material": "DOOR FRAME", "collider_name": col_name}
	elif (col_layer & PROP_LAYER_BIT) != 0 and (col_layer & WALL_MASK) == 0:
		wall_mat = "FIXTURE / PROP"

	return {"surface": SURF_WALL, "material": wall_mat, "collider_name": col_name}


func _update_wall_hug_memory(dt: float) -> void:
	var left_wall := _left.hit and (_left.surface == SURF_WALL or _left.surface == SURF_SILL or _left.surface == SURF_DOOR_JAMB)
	var right_wall := _right.hit and (_right.surface == SURF_WALL or _right.surface == SURF_SILL or _right.surface == SURF_DOOR_JAMB)

	if left_wall and (not right_wall or _wall_hug_side == "left" or (_wall_hug_side == "" and _left.dist_m <= _right.dist_m)):
		if _wall_hug_side != "left":
			_wall_hug_side = "left"
			_wall_hug_seconds = dt
		else:
			_wall_hug_seconds += dt
		_wall_hug_grace_s = WALL_HUG_GRACE_S
		_search_mode = "LEFT-HAND SEARCH"
	elif right_wall:
		if _wall_hug_side != "right":
			_wall_hug_side = "right"
			_wall_hug_seconds = dt
		else:
			_wall_hug_seconds += dt
		_wall_hug_grace_s = WALL_HUG_GRACE_S
		_search_mode = "RIGHT-HAND SEARCH"
	elif _wall_hug_side != "":
		_wall_hug_grace_s = maxf(0.0, _wall_hug_grace_s - dt)
		if _wall_hug_grace_s <= 0.0:
			_wall_hug_side = ""
			_wall_hug_seconds = 0.0
			_search_mode = ""

	# Inside-corner detection while following a wall in zero-visibility blackout search
	var front_solid := _front.hit and (_front.surface == SURF_WALL or _front.surface == SURF_DOOR_JAMB or _front.surface == SURF_SILL) and _front.dist_m <= 0.95
	if front_solid and _wall_hug_side == "left":
		_corner_ahead = true
		_corner_turn_hint = "CORNER — TURN RIGHT ▶"
	elif front_solid and _wall_hug_side == "right":
		_corner_ahead = true
		_corner_turn_hint = "◀ CORNER — TURN LEFT"
	else:
		_corner_ahead = false
		_corner_turn_hint = ""


func _update_glove_scrape_audio(dt: float) -> void:
	## Continuous, velocity-gated gloved-hand wall-following friction audio in dense smoke (< 2.5 m vis) or On Air.
	if _scrape_timer > 0.0:
		_scrape_timer = maxf(0.0, _scrape_timer - dt)
	if not _is_high_tactile_mode() or _player_speed_mps < SCRAPE_SPEED_MIN_MPS:
		return
	var active_st: _SideProbeState = null
	if _wall_hug_side == "left" and _left.hit:
		active_st = _left
	elif _wall_hug_side == "right" and _right.hit:
		active_st = _right
	elif _left.hit and _left.surface in [SURF_WALL, SURF_SILL, SURF_DOOR_JAMB]:
		active_st = _left
	elif _right.hit and _right.surface in [SURF_WALL, SURF_SILL, SURF_DOOR_JAMB]:
		active_st = _right
	if active_st == null or _scrape_timer > 0.0:
		return
	var spd_frac := clampf((_player_speed_mps - SCRAPE_SPEED_MIN_MPS) / 2.8, 0.0, 1.0)
	_scrape_timer = lerpf(SCRAPE_COOLDOWN_MAX_S, SCRAPE_COOLDOWN_MIN_S, spd_frac)
	if _scrape_player != null and is_instance_valid(_scrape_player) and _wav_glove_scrape != null and is_inside_tree():
		var is_masonry := _has_any(active_st.material.to_lower(), ["brick", "exterior", "masonry"])
		var base_pitch := 0.86 if is_masonry else 1.02
		_scrape_player.stream = _wav_glove_scrape
		_scrape_player.pitch_scale = clampf(base_pitch + spd_frac * 0.16 + sin(_sim_clock * 3.7) * 0.04, 0.78, 1.24)
		_scrape_player.volume_db = SCRAPE_VOLUME_DB + lerpf(-2.8, 1.8, spd_frac) + (1.2 if _is_dense_smoke() else 0.0)
		_scrape_player.play()


func _probe_floor_drop(space: PhysicsDirectSpaceState3D, origin: Vector3, fwd: Vector3, exclude: Array[RID]) -> void:
	# Skip while actively jumping/falling vertically so jumps never spam false drop cues
	if _player is CharacterBody3D:
		var vel := (_player as CharacterBody3D).velocity
		if absf(vel.y) > 1.5:
			_floor_drop_detected = false
			_floor_drop_m = 0.0
			_floor_drop_label = ""
			_was_floor_drop = false
			return

	var start_low := origin + Vector3(0.0, FLOOR_START_Y, 0.0)
	var probe_top := start_low + fwd * FLOOR_AHEAD_M

	# Guard: if a solid wall/obstacle blocks the horizontal path to probe_top, it's NOT a floor drop-off
	var horiz_block := _ray(space, start_low, probe_top, PROBE_MASK, exclude)
	if not horiz_block.is_empty():
		_floor_drop_detected = false
		_floor_drop_m = 0.0
		_floor_drop_label = ""
		_was_floor_drop = false
		return

	var probe_bot := probe_top + Vector3(0.0, -FLOOR_CAST_DEPTH_M, 0.0)
	var hit_down := _ray(space, probe_top, probe_bot, PROBE_MASK, exclude)

	var drop_m := 0.0
	var is_stair := false
	if hit_down.is_empty():
		# Void / deep opening beyond full cast depth
		drop_m = FLOOR_CAST_DEPTH_M - FLOOR_START_Y
	else:
		var hit_y := (hit_down["position"] as Vector3).y
		drop_m = origin.y - hit_y
		var col: Object = hit_down.get("collider", null)
		if col is Node:
			var nm := String((col as Node).name).to_lower()
			is_stair = _has_any(nm, ["stair", "step", "ramp"])

	if drop_m > FLOOR_DROP_THRESH_M:
		_floor_drop_detected = true
		_floor_drop_m = drop_m
		_floor_drop_label = "STAIRWAY DROP AHEAD!" if is_stair else "FLOOR DROP / STAIRS AHEAD!"
		if not _was_floor_drop:
			_play_tactile_feedback("drop")
			tactile_event.emit("floor_drop", _floor_drop_label)
		_was_floor_drop = true
	else:
		_floor_drop_detected = false
		_floor_drop_m = maxf(0.0, drop_m)
		_floor_drop_label = ""
		_was_floor_drop = false


func _probe_hoseline_contact(origin: Vector3, fwd: Vector3, right: Vector3) -> void:
	_hose_detected = false
	_hose_dist_m = -1.0
	_hose_charged = false
	_hose_exit_dir_label = ""
	_hose_exit_arrow = ""
	_hose_exit_rel_angle = 0.0
	_hose_cue = ""
	_hose_line_id = ""

	if _hose == null or not is_instance_valid(_hose):
		_was_hose_detected = false
		return

	var best_d := HOSE_REACH_M + 0.001
	var best_exit_dir := Vector3.ZERO
	var best_line_id := ""
	var best_charged := false

	# Primary path: ModularHoseSystem public API (get_status_summary + get_hose_path)
	if _hose.has_method("get_status_summary") and _hose.has_method("get_hose_path"):
		var summary_v: Variant = _hose.call("get_status_summary")
		if summary_v is Dictionary:
			var line_dicts: Variant = (summary_v as Dictionary).get("lines", [])
			if line_dicts is Array:
				for item_v in (line_dicts as Array):
					if not (item_v is Dictionary):
						continue
					var item := item_v as Dictionary
					var kind := str(item.get("kind", "attack")).to_lower()
					var charged := bool(item.get("pressurized", false)) or float(item.get("psi", 0.0)) >= HOSE_CHARGED_PSI
					if kind != "attack" or not charged:
						continue
					var lid := str(item.get("line_id", ""))
					var key := lid if not lid.is_empty() else str(item.get("id", ""))
					var pts_v: Variant = _hose.call("get_hose_path", key)
					if not (pts_v is PackedVector3Array):
						continue
					var pts := pts_v as PackedVector3Array
					if pts.size() < 2:
						continue
					var pump_at_a := _is_pump_end_name(str(item.get("end_a", "")))
					var pump_at_b := _is_pump_end_name(str(item.get("end_b", "")))
					var exit_toward_zero := pump_at_a or not pump_at_b
					var res := _closest_polyline_exit(origin, pts, exit_toward_zero)
					var d := float(res["dist"])
					if bool(res["valid"]) and d < best_d:
						best_d = d
						best_exit_dir = res["exit_dir"] as Vector3
						best_line_id = key
						best_charged = true
	else:
		# Safe fallback for custom/test hose references exposing `lines` or `get_hose_path`
		var raw_lines: Variant = _hose.get("lines")
		if raw_lines is Array:
			for l_item in (raw_lines as Array):
				if not (l_item is Object):
					continue
				var l_obj := l_item as Object
				var kind_v: Variant = l_obj.get("kind")
				var kind: String = str(kind_v).to_lower() if kind_v != null else ""
				var psi_v: Variant = l_obj.get("psi")
				var psi: float = float(psi_v) if psi_v != null else 0.0
				var charged: bool = (l_obj.has_method("charged") and bool(l_obj.call("charged"))) or psi >= HOSE_CHARGED_PSI
				if (kind != "" and kind != "attack") or not charged:
					continue
				var pts_v: Variant = l_obj.get("pts")
				if not (pts_v is PackedVector3Array):
					continue
				var pts := pts_v as PackedVector3Array
				if pts.size() < 2:
					continue
				var exit_toward_zero := true
				var end_a: Variant = l_obj.get("a")
				var end_b: Variant = l_obj.get("b")
				if end_a is Object and end_b is Object:
					var st_a := str((end_a as Object).get("state"))
					var st_b := str((end_b as Object).get("state"))
					if not (st_a in ["crosslay", "port", "bed", "hydrant"]) and (st_b in ["crosslay", "port", "bed", "hydrant"]):
						exit_toward_zero = false
				var res := _closest_polyline_exit(origin, pts, exit_toward_zero)
				var d := float(res["dist"])
				if bool(res["valid"]) and d < best_d:
					best_d = d
					best_exit_dir = res["exit_dir"] as Vector3
					best_line_id = str(l_obj.get("line_id"))
					best_charged = true

	if best_d <= HOSE_REACH_M and best_exit_dir.length_squared() > 1e-6:
		var rel := _relative_direction(best_exit_dir, fwd, right)
		_hose_detected = true
		_hose_dist_m = best_d
		_hose_charged = best_charged
		_hose_exit_dir_label = str(rel["word"])
		_hose_exit_arrow = str(rel["arrow"])
		_hose_exit_rel_angle = float(rel["angle"])
		_hose_line_id = best_line_id
		_hose_cue = "HOSELINE UNDER HAND — LUGS POINT %s TO EXIT!" % _hose_exit_dir_label
		if not _was_hose_detected:
			_play_tactile_feedback("hose")
			tactile_event.emit("hose_contact", _hose_cue)
		_was_hose_detected = true
	else:
		_was_hose_detected = false


func _probe_victim_contact(
	space: PhysicsDirectSpaceState3D,
	origin: Vector3,
	fwd: Vector3,
	right: Vector3,
	exclude: Array[RID]
) -> void:
	_victim_detected = false
	_victim_dist_m = -1.0
	_victim_name = ""
	_victim_rel_dir = ""
	_victim_cue = ""

	if _victim == null or not is_instance_valid(_victim):
		_was_victim_detected = false
		return

	var list_v: Variant = null
	if _victim.has_method("get_victims"):
		list_v = _victim.call("get_victims")
	elif _victim.has_method("get_victim_heat_signatures"):
		list_v = _victim.call("get_victim_heat_signatures")
	if not (list_v is Array):
		_was_victim_detected = false
		return

	var best_d := VICTIM_REACH_M + 0.001
	var best_name := ""
	var best_vec := Vector3.ZERO

	for v_item in (list_v as Array):
		if not (v_item is Dictionary):
			continue
		var vd := v_item as Dictionary
		if bool(vd.get("rescued", false)) or bool(vd.get("carried", false)):
			continue
		var pos_v: Variant = vd.get("pos", null)
		if not (pos_v is Vector3):
			continue
		var vpos := pos_v as Vector3
		if absf(vpos.y - origin.y) > VICTIM_LEVEL_TOL_M:
			continue
		var flat := Vector3(vpos.x - origin.x, 0.0, vpos.z - origin.z)
		var d := flat.length()
		if d > VICTIM_REACH_M or d >= best_d:
			continue
		# Ensure a solid partition wall does not separate hand from victim
		var wall_blk := _ray(space, origin + Vector3(0.0, WAIST_Y, 0.0), vpos + Vector3(0.0, 0.35, 0.0), WALL_MASK, exclude)
		if not wall_blk.is_empty():
			continue
		best_d = d
		best_name = str(vd.get("name", "Civilian"))
		best_vec = flat

	if best_d <= VICTIM_REACH_M:
		var rel := _relative_direction(best_vec, fwd, right)
		_victim_detected = true
		_victim_dist_m = best_d
		_victim_name = best_name
		_victim_rel_dir = str(rel["word"])
		_victim_cue = "VICTIM CONTACT — REACH & CHECK!"
		if not _was_victim_detected:
			_play_tactile_feedback("victim")
			tactile_event.emit("victim_contact", _victim_cue)
		_was_victim_detected = true
	else:
		_was_victim_detected = false


# =============================================================================
# GEOMETRY & STRING HELPERS
# =============================================================================

static func _has_any(haystack: String, needles: Array[String]) -> bool:
	for s in needles:
		if haystack.find(s) != -1:
			return true
	return false


static func _is_pump_end_name(end_text: String) -> bool:
	var lo := end_text.to_lower()
	return (
		lo.begins_with("preconnect")
		or lo.begins_with("discharge")
		or lo.begins_with("steamer")
		or lo.begins_with("hydrant")
		or lo == "bed"
		or lo == "crosslay"
		or lo == "port"
	)


static func _closest_polyline_exit(origin: Vector3, pts: PackedVector3Array, exit_toward_zero: bool) -> Dictionary:
	var n := pts.size()
	var best_d := INF
	var best_idx := 0
	var best_pt := Vector3.ZERO
	var found := false

	for i in range(n - 1):
		var a := pts[i]
		var b := pts[i + 1]
		var ab_xz := Vector2(b.x - a.x, b.z - a.z)
		var ab_len2 := ab_xz.length_squared()
		var t := 0.0
		if ab_len2 > 1e-6:
			var ap_xz := Vector2(origin.x - a.x, origin.z - a.z)
			t = clampf(ap_xz.dot(ab_xz) / ab_len2, 0.0, 1.0)
		var q := a.lerp(b, t)
		if absf(q.y - origin.y) > HOSE_LEVEL_TOL_M:
			continue
		var d := Vector2(q.x - origin.x, q.z - origin.z).length()
		if d < best_d:
			best_d = d
			best_idx = i
			best_pt = q
			found = true

	if not found:
		return {"valid": false, "dist": INF, "exit_dir": Vector3.ZERO}

	# Trace ~1.2 m along the hose toward the pump/Engine 9 end for a steady, kink-free exit direction
	var target := best_pt
	var step := -1 if exit_toward_zero else 1
	var cursor := best_idx if exit_toward_zero else best_idx + 1
	var rem := 1.25
	var prev := best_pt
	while cursor >= 0 and cursor < n and rem > 0.0:
		var nxt := pts[cursor]
		var seg := prev.distance_to(nxt)
		if seg >= rem and seg > 1e-4:
			target = prev.lerp(nxt, rem / seg)
			rem = 0.0
			break
		rem -= seg
		prev = nxt
		target = nxt
		cursor += step

	var exit_vec := Vector3(target.x - best_pt.x, 0.0, target.z - best_pt.z)
	if exit_vec.length_squared() < 1e-5:
		var seg_a := pts[best_idx]
		var seg_b := pts[best_idx + 1]
		exit_vec = Vector3(seg_a.x - seg_b.x, 0.0, seg_a.z - seg_b.z) if exit_toward_zero else Vector3(seg_b.x - seg_a.x, 0.0, seg_b.z - seg_a.z)
	if exit_vec.length_squared() < 1e-6:
		return {"valid": false, "dist": INF, "exit_dir": Vector3.ZERO}

	return {"valid": true, "dist": best_d, "exit_dir": exit_vec.normalized()}


static func _relative_direction(world_vec: Vector3, fwd: Vector3, right: Vector3) -> Dictionary:
	var flat := Vector3(world_vec.x, 0.0, world_vec.z)
	if flat.length_squared() < 1e-6:
		return {"word": "AHEAD", "arrow": "▲", "angle": 0.0}
	var dir := flat.normalized()
	var df := dir.dot(fwd)
	var dr := dir.dot(right)
	var ang := atan2(dr, df)
	var deg := rad_to_deg(ang)
	if absf(deg) <= 38.0:
		return {"word": "AHEAD", "arrow": "▲", "angle": ang}
	if deg > 38.0 and deg < 142.0:
		return {"word": "RIGHT", "arrow": "▶", "angle": ang}
	if deg < -38.0 and deg > -142.0:
		return {"word": "LEFT", "arrow": "◀", "angle": ang}
	return {"word": "BEHIND", "arrow": "▼", "angle": ang}


# =============================================================================
# DIEGETIC RETINA VECTOR DRAWING (Custom _draw(), HDR-Safe)
# =============================================================================

func _ensure_ui() -> void:
	if _canvas != null and is_instance_valid(_canvas):
		return
	_canvas = _TactileCanvas.new()
	_canvas.name = "TactileVectorOverlay"
	_canvas.owner_layer = self
	_canvas.set_anchors_preset(Control.PRESET_FULL_RECT)
	_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_canvas.visible = _hud_visible
	add_child(_canvas)


func _is_dense_smoke() -> bool:
	return _visibility_m < DENSE_SMOKE_VIS_M or _obscure_01 >= 0.42


func _is_high_tactile_mode() -> bool:
	return _on_air or _is_dense_smoke() or _obscure_01 > DAYLIGHT_OBSCURE_THRESH


func _compute_master_alpha() -> float:
	if _is_dense_smoke():
		var vis_t := clampf(1.0 - (_visibility_m / DENSE_SMOKE_VIS_M), 0.0, 1.0)
		var dense_a := lerpf(SMOKE_ALPHA_MIN + 0.06, SMOKE_ALPHA_MAX, maxf(vis_t, _obscure_01))
		return maxf(dense_a, ON_AIR_ALPHA_MIN) if _on_air else dense_a
	if _on_air:
		return lerpf(ON_AIR_ALPHA_MIN, SMOKE_ALPHA_MAX, _obscure_01)
	if _obscure_01 > DAYLIGHT_OBSCURE_THRESH:
		var t := clampf((_obscure_01 - DAYLIGHT_OBSCURE_THRESH) / (1.0 - DAYLIGHT_OBSCURE_THRESH), 0.0, 1.0)
		return lerpf(SMOKE_ALPHA_MIN, SMOKE_ALPHA_MAX, t)
	return DAYLIGHT_ALPHA


func _is_hdr_2d() -> bool:
	return is_inside_tree() and get_viewport() != null and get_viewport().use_hdr_2d


## Keeps every RGB channel strictly within [0.0, 1.0] and applies perceptual HDR 2D alpha scaling.
func _hdr_col(c: Color, alpha_mult: float = 1.0, is_soft_glow: bool = false) -> Color:
	var r := clampf(c.r, 0.0, 1.0)
	var g := clampf(c.g, 0.0, 1.0)
	var b := clampf(c.b, 0.0, 1.0)
	var a := clampf(c.a * alpha_mult, 0.0, 1.0)
	if _is_hdr_2d() and a > 0.0 and a < 0.999:
		# Compensate linear HDR2D compositing so translucent glow washes never bloom/over-brighten
		a = pow(a, 1.24) if is_soft_glow else pow(a, 1.12)
	return Color(r, g, b, clampf(a, 0.0, 1.0))


func _draw_tactile_hud(cv: Control) -> void:
	var vp := cv.size
	if vp.x < 160.0 or vp.y < 120.0:
		return

	var master_a := _compute_master_alpha()
	var font := ThemeDB.fallback_font
	var pulse := 0.5 + 0.5 * sin(_sim_clock * 5.2)

	# 1. LEFT EDGE TACTILE ARC & LABEL
	if _vis_left > 0.006:
		_draw_side_edge_indicator(cv, vp, font, true, _left, _vis_left * master_a, pulse)

	# 2. RIGHT EDGE TACTILE ARC & LABEL
	if _vis_right > 0.006:
		_draw_side_edge_indicator(cv, vp, font, false, _right, _vis_right * master_a, pulse)

	# 3. TOP-CENTER FRONT REACH / FLOOR DROP WARNING BRACKET
	if _vis_drop > 0.006:
		# Hazard warning stays clearly legible even outdoors
		var drop_a := _vis_drop * maxf(master_a, 0.78)
		_draw_top_front_indicator(cv, vp, font, true, drop_a, pulse)
	elif _vis_front > 0.006:
		_draw_top_front_indicator(cv, vp, font, false, _vis_front * master_a, pulse)

	# 4. BOTTOM-CENTER HOSE-LINE & VICTIM CONTACT PILLS (cleanly above bottom keybar)
	var bottom_y := vp.y - 84.0
	if _vis_victim > 0.006:
		var vic_a := _vis_victim * maxf(master_a, 0.76)
		_draw_bottom_pill(
			cv, vp, font, bottom_y,
			"VICTIM CONTACT — REACH & CHECK!  [%s %.1fm]" % [_victim_rel_dir, _victim_dist_m],
			COL_VICTIM, vic_a, pulse, false
		)
		bottom_y -= 42.0

	if _vis_hose > 0.006:
		var hose_a := _vis_hose * maxf(master_a, 0.72)
		var pill_txt := "HOSELINE: %s LUGS %s TO EXIT" % [_hose_exit_arrow, _hose_exit_dir_label]
		_draw_bottom_pill(cv, vp, font, bottom_y, pill_txt, COL_HOSE, hose_a, pulse, true)


func _side_accent_color(st: _SideProbeState, is_hugging: bool) -> Color:
	if st.doorway_gap and not st.hit:
		return COL_DOORWAY
	if st.surface == SURF_DOOR_JAMB or st.jamb_edge:
		return COL_JAMB
	if st.surface == SURF_SILL:
		return COL_SILL
	if st.surface == SURF_VEHICLE:
		return COL_VEHICLE
	if is_hugging:
		return COL_AMBER.lerp(COL_CYAN, 0.28)
	return COL_AMBER


func _side_label_text(st: _SideProbeState, is_left: bool, is_hugging: bool) -> Array[String]:
	var side_word := "LEFT" if is_left else "RIGHT"
	var main_txt := ""
	var sub_txt := ""

	if st.doorway_gap and not st.hit:
		main_txt = ("◀ %s: DOORWAY GAP!" % side_word) if is_left else ("%s: DOORWAY GAP! ▶" % side_word)
		sub_txt = "OPENING DETECTED"
	elif st.hit and (st.surface == SURF_DOOR_JAMB or st.jamb_edge):
		main_txt = ("◀ %s: DOOR JAMB" % side_word) if is_left else ("%s: DOOR JAMB ▶" % side_word)
		sub_txt = "%s • %.2fm" % [st.material, st.dist_m]
	elif st.surface == SURF_SILL:
		main_txt = ("◀ %s: WINDOW SILL" % side_word) if is_left else ("%s: WINDOW SILL ▶" % side_word)
		sub_txt = "%s • %.2fm" % [st.material, st.dist_m]
	elif st.surface == SURF_VEHICLE:
		main_txt = ("◀ %s: VEHICLE" % side_word) if is_left else ("%s: VEHICLE ▶" % side_word)
		sub_txt = "%.2fm" % st.dist_m
	elif st.surface == SURF_OVERHEAD:
		main_txt = ("◀ %s: LINTEL" % side_word) if is_left else ("%s: LINTEL ▶" % side_word)
		sub_txt = "%.2fm" % st.dist_m
	else:
		var tag := " [HUGGING]" if is_hugging else ""
		main_txt = ("◀ %s HAND: WALL%s" % [side_word, tag]) if is_left else ("%s HAND: WALL%s ▶" % [side_word, tag])
		if is_hugging and _wall_hug_seconds >= 0.5:
			sub_txt = "%s • %ds" % [_search_mode, int(_wall_hug_seconds)]
		else:
			sub_txt = "%s • %.2fm" % [st.material, st.dist_m]

	return [main_txt, sub_txt]


func _draw_side_edge_indicator(
	cv: Control,
	vp: Vector2,
	font: Font,
	is_left: bool,
	st: _SideProbeState,
	alpha: float,
	pulse: float
) -> void:
	var is_hugging := (_wall_hug_side == ("left" if is_left else "right")) and st.hit and (st.surface == SURF_WALL or st.surface == SURF_DOOR_JAMB)
	var accent := _side_accent_color(st, is_hugging)
	var cy := vp.y * 0.50
	var half_span := clampf(vp.y * 0.135, 86.0, 148.0)

	# Proximity tightness (0 at max reach -> 1 pressed close)
	var prox := 0.72 if st.doorway_gap else clampf(1.0 - (st.dist_m / SIDE_REACH_M), 0.15, 1.0)
	var bow_px := lerpf(16.0, 26.0, prox)
	var pulse_boost := 0.86 + 0.14 * pulse if (st.doorway_gap or st.jamb_edge or is_hugging) else 1.0
	var eff_a := clampf(alpha * pulse_boost, 0.0, 1.0)

	# Build curved rim-hugging tactile arc along left or right viewport edge
	const SEGMENTS := 22
	var pts := PackedVector2Array()
	pts.resize(SEGMENTS + 1)
	var inner_pts := PackedVector2Array()
	inner_pts.resize(SEGMENTS + 1)
	for i in range(SEGMENTS + 1):
		var u := (float(i) / float(SEGMENTS)) * 2.0 - 1.0       # -1 .. +1
		var bulge := cos(u * PI * 0.5)
		var y := cy + u * half_span
		var x_outer := (6.0 + bulge * bow_px) if is_left else (vp.x - 6.0 - bulge * bow_px)
		var x_inner := (2.0 + bulge * (bow_px * 0.45)) if is_left else (vp.x - 2.0 - bulge * (bow_px * 0.45))
		pts[i] = Vector2(x_outer, y)
		inner_pts[i] = Vector2(x_inner, y)

	# Soft layered rim glow (outer wash -> crisp core arc)
	cv.draw_polyline(pts, _hdr_col(accent, eff_a * 0.20, true), 14.0, true)
	cv.draw_polyline(pts, _hdr_col(accent, eff_a * 0.42, true), 6.5, true)
	cv.draw_polyline(pts, _hdr_col(accent, eff_a * 0.94, false), 2.6, true)

	# Gloved-hand sweeping contact highlight along the rim while moving in dense smoke
	if st.hit and _player_speed_mps > SCRAPE_SPEED_MIN_MPS and _is_high_tactile_mode():
		var sweep_u := sin(_sweep_scroll) * 0.52
		var sweep_bulge := cos(sweep_u * PI * 0.5)
		var sy := cy + sweep_u * half_span
		var sx := (6.0 + sweep_bulge * bow_px) if is_left else (vp.x - 6.0 - sweep_bulge * bow_px)
		cv.draw_circle(Vector2(sx, sy), 5.5, _hdr_col(COL_TEXT_MAIN.lerp(accent, 0.35), eff_a * 0.42, true))
		cv.draw_circle(Vector2(sx, sy), 2.6, _hdr_col(COL_TEXT_MAIN, eff_a * 0.88, false))

	# Distinct tactile surface micro-ticks (knuckles for wall, vertical casing notch for door jamb, sill ledge bars, dashed gap)
	if st.doorway_gap and not st.hit:
		# Dashed opening-gap edge cue when hand feels doorway void
		for t_i in range(5):
			var u := lerpf(-0.62, 0.62, float(t_i) / 4.0)
			var y := cy + u * half_span
			var x_dot := 14.0 if is_left else (vp.x - 14.0)
			cv.draw_circle(Vector2(x_dot, y), 2.6, _hdr_col(accent, eff_a * 0.90, false))
	elif st.hit and (st.surface == SURF_DOOR_JAMB or st.jamb_edge):
		# Crisp vertical doorframe notch bracket on the edge
		var x_bar := 12.0 if is_left else (vp.x - 12.0)
		var x_in := 22.0 if is_left else (vp.x - 22.0)
		cv.draw_line(Vector2(x_bar, cy - 38.0), Vector2(x_bar, cy + 38.0), _hdr_col(accent, eff_a * 0.92, false), 3.2, true)
		cv.draw_line(Vector2(x_bar, cy - 38.0), Vector2(x_in, cy - 38.0), _hdr_col(accent, eff_a * 0.85, false), 2.4, true)
		cv.draw_line(Vector2(x_bar, cy + 38.0), Vector2(x_in, cy + 38.0), _hdr_col(accent, eff_a * 0.85, false), 2.4, true)
	elif st.surface == SURF_SILL:
		# Horizontal waist-level window-sill shelf cue (solid below, open above)
		var x0 := 5.0 if is_left else (vp.x - 5.0)
		var x1 := (5.0 + bow_px + 2.0) if is_left else (vp.x - 5.0 - bow_px - 2.0)
		cv.draw_line(Vector2(x0, cy + 12.0), Vector2(x1, cy + 12.0), _hdr_col(accent, eff_a * 0.95, false), 3.6, true)
		cv.draw_line(Vector2(x0, cy + 24.0), Vector2(x1, cy + 24.0), _hdr_col(accent, eff_a * 0.65, false), 2.2, true)
	else:
		# Gloved-hand tactile contact bar ticks (4 subtle knuckles along the inner edge)
		for t_i in range(4):
			var u := lerpf(-0.46, 0.46, float(t_i) / 3.0)
			var bulge := cos(u * PI * 0.5)
			var y := cy + u * half_span
			var x0 := 4.0 if is_left else (vp.x - 4.0)
			var x1 := (4.0 + bulge * (bow_px - 4.0)) if is_left else (vp.x - 4.0 - bulge * (bow_px - 4.0))
			cv.draw_line(Vector2(x0, y), Vector2(x1, y), _hdr_col(accent, eff_a * 0.72, false), 3.0, true)

	# Compact diegetic pill label beside the arc
	if font == null:
		return
	var labels := _side_label_text(st, is_left, is_hugging)
	var main_txt := labels[0]
	var sub_txt := labels[1]
	var main_sz := font.get_string_size(main_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 12)
	var sub_sz := font.get_string_size(sub_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 10) if not sub_txt.is_empty() else Vector2.ZERO
	var pill_w := maxf(main_sz.x, sub_sz.x) + 22.0
	var pill_h := 36.0 if not sub_txt.is_empty() else 24.0
	var pill_x := (bow_px + 14.0) if is_left else (vp.x - bow_px - 14.0 - pill_w)
	var pill_y := cy - pill_h * 0.5
	var rect := Rect2(pill_x, pill_y, pill_w, pill_h)

	_draw_glass_pill(cv, rect, accent, eff_a, is_left)
	cv.draw_string(font, Vector2(pill_x + 11.0, pill_y + 15.0), main_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, _hdr_col(COL_TEXT_MAIN, eff_a, false))
	if not sub_txt.is_empty():
		cv.draw_string(font, Vector2(pill_x + 11.0, pill_y + 29.0), sub_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 10, _hdr_col(accent.lerp(COL_TEXT_SUB, 0.45), eff_a * 0.94, false))


func _draw_top_front_indicator(
	cv: Control,
	vp: Vector2,
	font: Font,
	is_drop: bool,
	alpha: float,
	pulse: float
) -> void:
	var cx := vp.x * 0.5
	var half_w := clampf(vp.x * 0.11, 110.0, 175.0)
	var accent := COL_DROP if is_drop else (COL_SILL if _front.surface == SURF_SILL else (COL_VEHICLE if _front.surface == SURF_VEHICLE else COL_AMBER.lerp(COL_CYAN, 0.35)))
	var eff_a := clampf(alpha * (0.84 + 0.16 * pulse if is_drop else 1.0), 0.0, 1.0)

	# Curved subtle top-center tactile reach bracket
	const SEGMENTS := 20
	var pts := PackedVector2Array()
	pts.resize(SEGMENTS + 1)
	for i in range(SEGMENTS + 1):
		var u := (float(i) / float(SEGMENTS)) * 2.0 - 1.0
		var dip := cos(u * PI * 0.5)
		pts[i] = Vector2(cx + u * half_w, 8.0 + dip * 14.0)

	cv.draw_polyline(pts, _hdr_col(accent, eff_a * 0.22, true), 12.0, true)
	cv.draw_polyline(pts, _hdr_col(accent, eff_a * 0.46, true), 5.0, true)
	cv.draw_polyline(pts, _hdr_col(accent, eff_a * 0.95, false), 2.4, true)

	if font == null:
		return
	var txt := ""
	if is_drop:
		txt = "⚠ %s (%.1fm)" % [_floor_drop_label, _floor_drop_m]
	elif _corner_ahead and not _corner_turn_hint.is_empty():
		txt = "%s (%.2fm)" % [_corner_turn_hint, _front.dist_m]
	elif _front.surface == SURF_DOOR_JAMB:
		txt = "▲ AHEAD: DOOR JAMB / FRAME (%.2fm)" % _front.dist_m
	elif _front.surface == SURF_SILL:
		txt = "▲ AHEAD: %s (%.2fm)" % [_front.material, _front.dist_m]
	elif _front.surface == SURF_VEHICLE:
		txt = "▲ AHEAD: VEHICLE (%.2fm)" % _front.dist_m
	elif _front.surface == SURF_WALL:
		txt = "▲ AHEAD: WALL / %s (%.2fm)" % [_front.material, _front.dist_m]
	else:
		txt = "▲ AHEAD: WALL / OBSTACLE (%.2fm)" % _front.dist_m

	var tsz := font.get_string_size(txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 12)
	var pill_w := tsz.x + 24.0
	var pill_h := 26.0
	var rect := Rect2(cx - pill_w * 0.5, 28.0, pill_w, pill_h)
	_draw_glass_pill(cv, rect, accent, eff_a, true)
	cv.draw_string(font, Vector2(rect.position.x + 12.0, rect.position.y + 17.5), txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, _hdr_col(COL_TEXT_MAIN, eff_a, false))


func _draw_bottom_pill(
	cv: Control,
	vp: Vector2,
	font: Font,
	center_y: float,
	text: String,
	accent: Color,
	alpha: float,
	pulse: float,
	draw_lug_icon: bool
) -> void:
	if font == null:
		return
	var eff_a := clampf(alpha * (0.88 + 0.12 * pulse), 0.0, 1.0)
	var tsz := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, 12)
	var icon_pad := 30.0 if draw_lug_icon else 10.0
	var pill_w := tsz.x + icon_pad + 18.0
	var pill_h := 30.0
	var rect := Rect2(vp.x * 0.5 - pill_w * 0.5, center_y - pill_h * 0.5, pill_w, pill_h)

	_draw_glass_pill(cv, rect, accent, eff_a, true)

	# Miniature vector "Smooth, Bump, Bump" brass hoseline coupling icon
	if draw_lug_icon:
		var ix := rect.position.x + 14.0
		var iy := center_y
		var lc := _hdr_col(accent, eff_a * 0.95, false)
		cv.draw_line(Vector2(ix - 5.0, iy), Vector2(ix + 11.0, iy), lc, 3.0, true)
		cv.draw_circle(Vector2(ix + 1.0, iy - 3.5), 2.0, lc)    # Bump #1 (male lug)
		cv.draw_circle(Vector2(ix + 6.5, iy - 3.5), 2.0, lc)    # Bump #2 (female swivel lug -> pump!)

	cv.draw_string(
		font,
		Vector2(rect.position.x + icon_pad + 4.0, center_y + 4.5),
		text,
		HORIZONTAL_ALIGNMENT_LEFT,
		-1,
		12,
		_hdr_col(COL_TEXT_MAIN, eff_a, false)
	)


func _draw_glass_pill(cv: Control, rect: Rect2, accent: Color, alpha: float, accent_left: bool) -> void:
	var sb := StyleBoxFlat.new()
	sb.bg_color = _hdr_col(COL_GLASS_BG, alpha, true)
	sb.border_color = _hdr_col(accent, alpha * 0.72, false)
	sb.set_border_width_all(1)
	if accent_left:
		sb.border_width_left = 3
	else:
		sb.border_width_right = 3
	sb.set_corner_radius_all(6)
	cv.draw_style_box(sb, rect)


# =============================================================================
# SUBTLE TACTILE PCM AUDIO & GAMEPAD HAPTICS (Rate-Limited >= 0.45 s)
# =============================================================================

func _ensure_audio() -> void:
	if _sfx_player != null and is_instance_valid(_sfx_player):
		return
	_sfx_player = AudioStreamPlayer.new()
	_sfx_player.name = "TactileContactSFX"
	_sfx_player.volume_db = AUDIO_VOLUME_DB
	add_child(_sfx_player)
	_scrape_player = AudioStreamPlayer.new()
	_scrape_player.name = "TactileGloveScrapeSFX"
	_scrape_player.volume_db = SCRAPE_VOLUME_DB
	add_child(_scrape_player)
	_wav_wall_tap = _bake_glove_wall_tap()
	_wav_doorway_brush = _bake_doorway_brush()
	_wav_hose_clink = _bake_hose_coupling_tap()
	_wav_drop_warn = _bake_drop_warning_tap()
	_wav_glove_scrape = _bake_glove_wall_scrape()
	_wav_jamb_knock = _bake_door_jamb_knock()


func _play_tactile_feedback(kind: String) -> void:
	if (_sim_clock - _last_audio_time) < AUDIO_COOLDOWN_S:
		return
	_last_audio_time = _sim_clock

	# 1. Soft synthesized gloved-fabric PCM tap / jamb knock
	if _sfx_player != null and is_instance_valid(_sfx_player) and is_inside_tree():
		var clip: AudioStreamWAV = _wav_wall_tap
		var pitch := 1.0
		match kind:
			"doorway":
				clip = _wav_doorway_brush
				pitch = 1.04
			"jamb":
				clip = _wav_jamb_knock
				pitch = 1.0
			"hose":
				clip = _wav_hose_clink
				pitch = 0.98
			"victim":
				clip = _wav_wall_tap
				pitch = 0.86
			"drop":
				clip = _wav_drop_warn
				pitch = 1.0
		if clip != null:
			_sfx_player.stream = clip
			_sfx_player.pitch_scale = pitch
			_sfx_player.play()

	# 2. Gentle gamepad vibration pulse if any controller is connected
	var pads := Input.get_connected_joypads()
	if not pads.is_empty():
		var pad_id := pads[0]
		match kind:
			"doorway":
				Input.start_joy_vibration(pad_id, 0.22, 0.08, 0.085)
			"jamb":
				Input.start_joy_vibration(pad_id, 0.18, 0.12, 0.07)
			"hose", "victim":
				Input.start_joy_vibration(pad_id, 0.26, 0.10, 0.10)
			"drop":
				Input.start_joy_vibration(pad_id, 0.34, 0.20, 0.13)
			_:
				Input.start_joy_vibration(pad_id, 0.14, 0.04, 0.055)


static func _bake_glove_wall_tap() -> AudioStreamWAV:
	var n := int(AUDIO_RATE * 0.085)
	var samples := PackedFloat32Array()
	samples.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9091
	var lp := 0.0
	var phase := 0.0
	for i in range(n):
		var t := float(i) / float(AUDIO_RATE)
		var env := minf(t / 0.006, 1.0) * exp(-t * 42.0)
		var freq := lerpf(118.0, 58.0, minf(t / 0.05, 1.0))
		phase += TAU * freq / float(AUDIO_RATE)
		var noise := rng.randf_range(-1.0, 1.0)
		lp += (noise - lp) * 0.18
		samples[i] = (sin(phase) * 0.58 + lp * 0.52) * env
	return _pcm16_wav(samples)


static func _bake_doorway_brush() -> AudioStreamWAV:
	var n := int(AUDIO_RATE * 0.115)
	var samples := PackedFloat32Array()
	samples.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9092
	var lp := 0.0
	var hp := 0.0
	var prev_in := 0.0
	for i in range(n):
		var t := float(i) / float(AUDIO_RATE)
		var env := smoothstep(0.0, 0.018, t) * exp(-t * 24.0)
		var raw := rng.randf_range(-1.0, 1.0)
		hp = 0.82 * (hp + raw - prev_in)
		prev_in = raw
		lp += (hp - lp) * 0.24
		samples[i] = lp * env * 0.85
	return _pcm16_wav(samples)


static func _bake_hose_coupling_tap() -> AudioStreamWAV:
	var n := int(AUDIO_RATE * 0.095)
	var samples := PackedFloat32Array()
	samples.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9093
	var lp := 0.0
	for i in range(n):
		var t := float(i) / float(AUDIO_RATE)
		var thud_env := minf(t / 0.004, 1.0) * exp(-t * 48.0)
		var clink_env := minf(t / 0.003, 1.0) * exp(-t * 36.0)
		var thud := sin(TAU * 92.0 * t) * 0.55
		var brass := (sin(TAU * 760.0 * t) * 0.24 + sin(TAU * 1190.0 * t) * 0.12) * clink_env
		lp += (rng.randf_range(-1.0, 1.0) - lp) * 0.22
		samples[i] = thud * thud_env + brass + lp * thud_env * 0.25
	return _pcm16_wav(samples)


static func _bake_drop_warning_tap() -> AudioStreamWAV:
	var n := int(AUDIO_RATE * 0.145)
	var samples := PackedFloat32Array()
	samples.resize(n)
	for i in range(n):
		var t := float(i) / float(AUDIO_RATE)
		var e1 := minf(t / 0.004, 1.0) * exp(-t * 52.0)
		var t2 := maxf(0.0, t - 0.062)
		var e2 := (minf(t2 / 0.004, 1.0) * exp(-t2 * 52.0)) if t >= 0.062 else 0.0
		samples[i] = sin(TAU * 145.0 * t) * e1 * 0.65 + sin(TAU * 112.0 * t2) * e2 * 0.72
	return _pcm16_wav(samples)


static func _bake_glove_wall_scrape() -> AudioStreamWAV:
	## Textured Kevlar/leather gauntlet sliding softly along drywall or masonry (band-passed friction sweep).
	var dur := 0.22
	var n := int(AUDIO_RATE * dur)
	var samples := PackedFloat32Array()
	samples.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9094
	var lp := 0.0
	var hp := 0.0
	var prev_in := 0.0
	var grit_lp := 0.0
	for i in range(n):
		var t := float(i) / float(AUDIO_RATE)
		var env := smoothstep(0.0, 0.045, t) * (1.0 - smoothstep(dur - 0.065, dur, t))
		var raw := rng.randf_range(-1.0, 1.0)
		hp = 0.86 * (hp + raw - prev_in)
		prev_in = raw
		lp += (hp - lp) * 0.22
		grit_lp += (raw - grit_lp) * 0.08
		var mod := 0.78 + 0.22 * sin(TAU * 14.5 * t)
		samples[i] = (lp * 0.72 + grit_lp * 0.28) * env * mod
	return _pcm16_wav(samples)


static func _bake_door_jamb_knock() -> AudioStreamWAV:
	## Hollow wooden door-jamb / window-sill gloved knuckle contact resonance.
	var n := int(AUDIO_RATE * 0.11)
	var samples := PackedFloat32Array()
	samples.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9095
	var lp := 0.0
	for i in range(n):
		var t := float(i) / float(AUDIO_RATE)
		var env := minf(t / 0.003, 1.0) * exp(-t * 36.0)
		var wood := sin(TAU * 215.0 * t) * 0.56 + sin(TAU * 385.0 * t) * 0.30 + sin(TAU * 620.0 * t) * 0.14
		lp += (rng.randf_range(-1.0, 1.0) - lp) * 0.20
		samples[i] = (wood + lp * 0.28) * env
	return _pcm16_wav(samples)


static func _pcm16_wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var peak := 0.001
	for s in samples:
		peak = maxf(peak, absf(s))
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := clampi(int((samples[i] / peak) * 0.75 * 32767.0), -32768, 32767)
		bytes.encode_s16(i * 2, v)
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = AUDIO_RATE
	wav.stereo = false
	wav.data = bytes
	return wav
