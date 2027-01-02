class_name RoofSoundingAndCollapse
extends Node3D
## V15F AUTHENTIC LONG-TOOL ROOF SOUNDING, REAL THERMAL STRUCTURAL GRID & ROOF / FLOOR COLLAPSE FALL-THROUGH!
##
##   - Per-building 1.5 m x 1.5 m structural integrity grids, one per tracked surface (roof and optional upper floor).
##   - Unburned wood stays at 1.0 forever. Above a raging attic / upper-layer fire the grid degrades continuously
##     from 1.0 SOLID to ~0.55 SPONGY in ~20-35 s, on down to < 0.25 COLLAPSE-READY in ~45-75 s.
##   - Sounding mode auto-engages when the firefighter is on a tracked deck with a long tool. Every 0.78 m of
##     forward stride (or an explicit `sound_deck_now`) probes 0.85 m ahead of the lead boot and returns solid,
##     spongy or critical, with procedural 22 050 Hz acoustics and a diegetic world-space probe ring.
##   - If the underfoot cell is < 0.26 (or < 0.40 while sprinting without sounding), the deck collapses:
##     breach hole, pooled charred-wood debris, ash / ember puff, crash PCM, clamped drop target, and
##     `firefighter_fell_through` so Mayday / adrenaline / PASS can fire immediately from main.gd.
##
## Usage:
##   var rs := RoofSoundingAndCollapse.new()
##   add_child(rs)
##   rs.setup(world_data, fire_engine, player)
##   rs.roof_sounded.connect(...)
##   rs.firefighter_fell_through.connect(...)
##   rs.tick(delta, player.global_position, -player.global_basis.z, player.is_on_floor(), player.equipped_tool_id, player.is_sprinting)

signal roof_sounded(probe_pos: Vector3, integrity: float, verdict: String, status_text: String)
signal firefighter_fell_through(pos: Vector3, surface_type: String, building_id: String, drop_m: float)

const CELL_M: float = 1.5
const PROBE_AHEAD_M: float = 0.85                   ## Sounded cell is 0.85 m ahead of the lead boot
const AUTO_STRIDE_M: float = 0.78                   ## Steps farther than this auto-sound
const ON_SURFACE_VY_M: float = 1.2                  ## Within +-1.2 m of a deck counts as standing on it
const COLLAPSE_THRESHOLD: float = 0.26              ## Fall-through integrity cut-off
const COLLAPSE_SPRINT_THRESHOLD: float = 0.40       ## Sprinting / jumping onto an unsounded deck: more brittle
const SOLID_FLOOR: float = 0.65                     ## Above here: crisp SOLID knock
const CRITICAL_FLOOR: float = 0.28                  ## Below here: loud timber crack
const DROP_M: float = 2.9                           ## Default fall-through drop (one story)
const DROP_SAFETY_M: float = 0.15                   ## Firefighter never ends up below terrain by less than this
const RING_LIFE_S: float = 1.6
const DEBRIS_LIFE_S: float = 7.5
const DEBRIS_PER_COLLAPSE: int = 8
const DEBRIS_CAP: int = 16
const DEG_RATE_PER_S: float = 0.022                 ## Base thermal decay rate at peak temp
const DEG_SIGMA_M: float = 6.0                      ## Radial fall-off of cell heating around the fire seat
const FIRE_WARM_C: float = 220.0                    ## Below this the wood does not weaken at all
const FIRE_HOT_C: float = 650.0                     ## At this point the decay is at full rate
const AUDIO_MIX_RATE: int = 22050

const SURFACE_ROOF := "roof"
const SURFACE_FLOOR := "upper_floor"

const LONG_TOOLS := {
	"ny_hook": true, "axe": true, "fire_axe": true, "flathead_axe": true,
	"halligan": true, "sledge": true, "pike_pole": true,
}

# --- References --------------------------------------------------------------------------------------------------------
var _wd: WorldData
var _fire_eng: Node
var _player: Node3D

# --- Building / surface registry --------------------------------------------------------------------------------------
var _buildings: Dictionary = {}                     ## id -> { center, yaw, lu, lv, ground_y, surfaces:{roof|upper_floor:{deck_y, nu, nv, integrity, collapsed}} }
var _building_ids: Array[String] = []
var _active_building_id: String = ""

# --- Sounding state ---------------------------------------------------------------------------------------------------
var _in_sounding: bool = false
var _since_last_sound_m: float = 0.0
var _last_player_xz: Vector2 = Vector2.INF * 0
var _last_probe_pos: Vector3 = Vector3.ZERO
var _last_verdict: String = ""
var _last_status_text: String = ""
var _last_integrity: float = 1.0
var _last_surface: String = ""
var _last_building: String = ""
var _collapse_cooldown: float = 0.0                 ## Prevents the same boot placement from exploding repeatedly

# --- Visuals / audio pools --------------------------------------------------------------------------------------------
var _rings: Array = []                              ## [{node, t, dur, color}]
var _ring_mesh_solid: TorusMesh
var _ring_mesh_spongy: TorusMesh
var _ring_mesh_critical: TorusMesh
var _breach_nodes: Array[Node3D] = []
var _debris: Array = []                             ## [{node, t}]
var _sound_streams: Dictionary = {}                 ## verdict -> AudioStreamWAV
var _crash_stream: AudioStreamWAV
var _audio_players: Array[AudioStreamPlayer3D] = []
var _rng := RandomNumberGenerator.new()


func _init() -> void:
	name = "RoofSoundingAndCollapse"
	_rng.randomize()


func _ready() -> void:
	_build_shared_meshes()
	_build_procedural_audio()


# =============================================================================
# PUBLIC API
# =============================================================================

func setup(wd: WorldData, fire_eng: Node = null, player_ref: Node3D = null) -> void:
	_wd = wd
	_fire_eng = fire_eng
	_player = player_ref
	if _ring_mesh_solid == null:
		_build_shared_meshes()
	if _sound_streams.is_empty():
		_build_procedural_audio()


func tick(delta: float, player_pos: Vector3, player_fwd: Vector3, on_floor: bool,
		equipped_tool_id: String, is_sprinting: bool) -> void:
	delta = clampf(delta, 0.0, 0.2)
	_collapse_cooldown = maxf(0.0, _collapse_cooldown - delta)
	_update_from_fire(delta, player_pos)
	_update_visuals(delta)
	var surf_info := _locate_surface(player_pos)
	var is_long_tool: bool = LONG_TOOLS.has(equipped_tool_id)
	var was_sounding := _in_sounding
	_in_sounding = on_floor and is_long_tool and surf_info["found"]
	if not _in_sounding:
		_since_last_sound_m = 0.0
		_last_player_xz = Vector2.INF * 0
	else:
		var here := Vector2(player_pos.x, player_pos.z)
		if _last_player_xz != Vector2.INF * 0:
			_since_last_sound_m += here.distance_to(_last_player_xz)
		_last_player_xz = here
		if not was_sounding:
			_since_last_sound_m = 0.0           # Fresh engagement: do not auto-sound immediately
		elif _since_last_sound_m >= AUTO_STRIDE_M:
			_since_last_sound_m = 0.0
			sound_deck_now(player_pos, player_fwd)
	# Underfoot collapse check - runs even when the firefighter is not in sounding mode.
	if on_floor and surf_info["found"] and _collapse_cooldown <= 0.0:
		var b: Dictionary = _buildings[surf_info["building_id"]]
		var s: Dictionary = b["surfaces"][surf_info["surface"]]
		var idx: int = surf_info["cell_index"]
		if idx >= 0 and idx < s["integrity"].size() and s["collapsed"][idx] == 0:
			var integ: float = s["integrity"][idx]
			var threshold := COLLAPSE_THRESHOLD
			if is_sprinting and not _in_sounding:
				threshold = COLLAPSE_SPRINT_THRESHOLD
			if integ < threshold:
				_trigger_collapse(surf_info["building_id"], surf_info["surface"], idx, player_pos)


func sound_deck_now(player_pos: Vector3, player_fwd: Vector3) -> Dictionary:
	var fwd := player_fwd
	fwd.y = 0.0
	if fwd.length_squared() < 1.0e-4:
		fwd = Vector3.FORWARD
	fwd = fwd.normalized()
	var probe: Vector3 = player_pos + fwd * PROBE_AHEAD_M
	var surf_info := _locate_surface(Vector3(probe.x, player_pos.y, probe.z))
	var verdict := "solid"
	var integrity := 1.0
	var status := "SOLID DECK - SAFE STEP"
	var surface_type := SURFACE_ROOF
	var building_id := ""
	if surf_info["found"]:
		var b: Dictionary = _buildings[surf_info["building_id"]]
		var s: Dictionary = b["surfaces"][surf_info["surface"]]
		var idx: int = surf_info["cell_index"]
		if idx >= 0 and idx < s["integrity"].size():
			integrity = s["integrity"][idx]
		probe.y = s["deck_y"] + 0.02
		surface_type = surf_info["surface"]
		building_id = surf_info["building_id"]
	else:
		probe.y = player_pos.y - 0.05
	if integrity >= SOLID_FLOOR:
		verdict = "solid"
		status = "SOLID DECK - SAFE STEP"
	elif integrity >= CRITICAL_FLOOR:
		verdict = "spongy"
		status = "SPONGY DECK - FIRE UNDERNEATH!"
	else:
		verdict = "critical"
		status = "CRITICAL DECK - COLLAPSE IMMINENT! BACK OFF!"
	_spawn_ring(probe, verdict)
	_play_sound(probe, verdict)
	_strike_character_sound(clampf(1.0 + (1.0 - integrity) * 0.5, 0.6, 2.0))
	_last_probe_pos = probe
	_last_verdict = verdict
	_last_status_text = status
	_last_integrity = integrity
	_last_surface = surface_type
	_last_building = building_id
	roof_sounded.emit(probe, integrity, verdict, status)
	return {
		"probe_pos": probe, "integrity": integrity, "verdict": verdict,
		"status_text": status, "surface": surface_type, "building_id": building_id,
	}


func is_in_sounding_mode() -> bool:
	return _in_sounding


func get_sounding_status() -> Dictionary:
	return {
		"in_mode": _in_sounding,
		"last_probe_pos": _last_probe_pos,
		"last_verdict": _last_verdict,
		"last_status_text": _last_status_text,
		"last_integrity": _last_integrity,
		"last_surface": _last_surface,
		"last_building": _last_building,
		"tracked_buildings": _building_ids.size(),
		"active_building": _active_building_id,
	}


func set_cell_integrity_for_test(world_pos: Vector3, surface_type: String, integrity: float) -> void:
	## Deterministic control of a single cell for verification and staged scenes. Lazily registers a
	## 12 m x 12 m axis-aligned grid at world_pos if none exists there yet.
	var surface := surface_type if (surface_type == SURFACE_ROOF or surface_type == SURFACE_FLOOR) else SURFACE_ROOF
	var bid := _ensure_test_building(world_pos, surface)
	var b: Dictionary = _buildings[bid]
	if not b["surfaces"].has(surface):
		_add_surface(b, surface, world_pos.y)
	var s: Dictionary = b["surfaces"][surface]
	var idx := _cell_index(b, world_pos.x, world_pos.z)
	if idx < 0 or idx >= s["integrity"].size():
		return
	s["integrity"][idx] = clampf(integrity, 0.0, 1.0)
	if integrity >= 1.0:
		s["collapsed"][idx] = 0


func reset_all() -> void:
	_buildings.clear()
	_building_ids.clear()
	_active_building_id = ""
	_in_sounding = false
	_since_last_sound_m = 0.0
	_last_player_xz = Vector2.INF * 0
	_collapse_cooldown = 0.0
	_last_verdict = ""
	_last_status_text = ""
	_last_integrity = 1.0
	for r in _rings:
		var n: Node = r["node"]
		if is_instance_valid(n):
			n.queue_free()
	_rings.clear()
	for h in _breach_nodes:
		if is_instance_valid(h):
			h.queue_free()
	_breach_nodes.clear()
	for d in _debris:
		var dn: Node = d["node"]
		if is_instance_valid(dn):
			dn.queue_free()
	_debris.clear()
	for p in _audio_players:
		if is_instance_valid(p):
			p.queue_free()
	_audio_players.clear()


# =============================================================================
# FIRE <-> STRUCTURAL INTEGRITY
# =============================================================================

func _update_from_fire(delta: float, player_pos: Vector3) -> void:
	if _fire_eng == null or not is_instance_valid(_fire_eng) or not _fire_eng.has_method("get_fire_status"):
		return
	var status: Dictionary = _fire_eng.call("get_fire_status")
	if status.is_empty() or not bool(status.get("active", false)):
		return
	var fire_center := Vector3.ZERO
	if _fire_eng.has_method("get_fire_center"):
		fire_center = _fire_eng.call("get_fire_center")
	else:
		fire_center = player_pos
	var attic_c: float = float(status.get("max_temp_c", 0.0))
	var upper_c: float = float(status.get("room_avg_temp_c", attic_c))
	if _fire_eng.has_method("get_vvdc_state"):
		var vv: Dictionary = _fire_eng.call("get_vvdc_state")
		attic_c = maxf(attic_c, float(vv.get("attic_temp_c", attic_c)))
		upper_c = maxf(upper_c, float(vv.get("temp_upper_c", upper_c)))
	var peak_c := maxf(attic_c, upper_c)
	if peak_c < FIRE_WARM_C:
		return
	var bid := _ensure_fire_building(fire_center, status)
	_active_building_id = bid
	var b: Dictionary = _buildings[bid]
	_degrade_grid(b, SURFACE_ROOF, fire_center, peak_c, delta)
	if b["surfaces"].has(SURFACE_FLOOR):
		# Upper-floor heating tracks the upper gas layer more than the attic
		_degrade_grid(b, SURFACE_FLOOR, fire_center, maxf(upper_c, peak_c * 0.85), delta)


func _degrade_grid(b: Dictionary, surface: String, fire_center: Vector3, temp_c: float, delta: float) -> void:
	var s: Dictionary = b["surfaces"][surface]
	var integ: PackedFloat32Array = s["integrity"]
	var collapsed: PackedByteArray = s["collapsed"]
	var center3: Vector3 = b["center"]
	var center_xz := Vector2(center3.x, center3.z)
	var fire_xz := Vector2(fire_center.x, fire_center.z)
	var yaw: float = b["yaw"]
	var lu: float = b["lu"]
	var lv: float = b["lv"]
	var nu: int = s["nu"]
	var nv: int = s["nv"]
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var sigma2: float = DEG_SIGMA_M * DEG_SIGMA_M
	var temp_factor: float = smoothstep(FIRE_WARM_C, FIRE_HOT_C, temp_c)
	if temp_factor <= 0.0:
		return
	for v in nv:
		for u in nu:
			var idx: int = v * nu + u
			if collapsed[idx] != 0:
				continue
			var lx: float = (float(u) + 0.5) * CELL_M - lu * 0.5
			var ly: float = (float(v) + 0.5) * CELL_M - lv * 0.5
			var wx: float = center_xz.x + lx * cs + ly * sn
			var wz: float = center_xz.y - lx * sn + ly * cs
			var d2: float = (wx - fire_xz.x) * (wx - fire_xz.x) + (wz - fire_xz.y) * (wz - fire_xz.y)
			var falloff: float = exp(-d2 / sigma2)
			if falloff < 0.02:
				continue
			# Decay slows below 55% so CRITICAL takes visibly longer than SPONGY (matches real char-through curves).
			var integ_curve: float = smoothstep(0.20, 0.85, integ[idx] + 0.10)
			var rate: float = DEG_RATE_PER_S * temp_factor * falloff * integ_curve
			integ[idx] = maxf(0.0, integ[idx] - rate * delta)


# =============================================================================
# BUILDING REGISTRY
# =============================================================================

func _ensure_fire_building(fire_center: Vector3, status: Dictionary) -> String:
	## Use get_active_compartment_info() when the fire engine exposes it (gives the exact frame, floor, ceiling).
	## Otherwise register a default 20 m x 20 m building at the fire center.
	var bid := ""
	for id in _building_ids:
		var b: Dictionary = _buildings[id]
		var c: Vector3 = b["center"]
		if Vector2(c.x - fire_center.x, c.z - fire_center.z).length_squared() < 400.0:
			bid = id
			break
	if bid != "":
		return bid
	var lu := 20.0
	var lv := 20.0
	var yaw := 0.0
	var floor_y: float = _sample_ground(fire_center) + 0.1
	var ceiling_y := floor_y + 2.8
	var roof_y := floor_y + 3.0
	var ground_y: float = floor_y - 0.1
	if _fire_eng != null and is_instance_valid(_fire_eng) and _fire_eng.has_method("get_active_compartment_info"):
		var info: Dictionary = _fire_eng.call("get_active_compartment_info")
		if not info.is_empty():
			var frame: Transform3D = info.get("frame", Transform3D.IDENTITY)
			var outer: Rect2 = info.get("outer", Rect2(-10.0, -10.0, 20.0, 20.0))
			fire_center = frame.origin
			yaw = frame.basis.get_euler().y
			lu = maxf(outer.size.x, 6.0)
			lv = maxf(outer.size.y, 6.0)
			floor_y = float(info.get("floor_y", floor_y))
			ceiling_y = float(info.get("ceiling_y", floor_y + 2.8))
			roof_y = ceiling_y + 0.25
			ground_y = floor_y - 0.12
	bid = "bld_%s" % str(status.get("address", "%.0f_%.0f" % [fire_center.x, fire_center.z]))
	if _buildings.has(bid):
		# Deduplicate if the same address made it in via a different pathway.
		return bid
	var b := _new_building(bid, fire_center, yaw, lu, lv, ground_y)
	_add_surface(b, SURFACE_ROOF, roof_y)
	# Single-story vs two-story: when the room ceiling sits below the roof there is an upper floor deck above it.
	if roof_y - ceiling_y > 1.0:
		_add_surface(b, SURFACE_FLOOR, ceiling_y + 0.10)
	_buildings[bid] = b
	_building_ids.append(bid)
	return bid


func _ensure_test_building(world_pos: Vector3, surface: String) -> String:
	## Snap to a 2 m grid on xz so repeated calls land in the same test building.
	var snap := Vector2(snappedf(world_pos.x, 2.0), snappedf(world_pos.z, 2.0))
	var bid := "test_%.0f_%.0f" % [snap.x, snap.y]
	if _buildings.has(bid):
		return bid
	var center := Vector3(snap.x, world_pos.y, snap.y)
	var b := _new_building(bid, center, 0.0, 12.0, 12.0, world_pos.y - 3.3)
	_add_surface(b, surface, world_pos.y)
	_buildings[bid] = b
	_building_ids.append(bid)
	return bid


func _new_building(id: String, center: Vector3, yaw: float, lu: float, lv: float, ground_y: float) -> Dictionary:
	var nu: int = maxi(1, int(ceil(lu / CELL_M)))
	var nv: int = maxi(1, int(ceil(lv / CELL_M)))
	return {
		"id": id,
		"center": center,
		"yaw": yaw,
		"lu": float(nu) * CELL_M,
		"lv": float(nv) * CELL_M,
		"nu": nu,
		"nv": nv,
		"ground_y": ground_y,
		"surfaces": {},
	}


func _add_surface(b: Dictionary, surface: String, deck_y: float) -> void:
	var nu: int = b["nu"]
	var nv: int = b["nv"]
	var n: int = nu * nv
	var integ := PackedFloat32Array()
	integ.resize(n)
	for i in n:
		integ[i] = 1.0
	var col := PackedByteArray()
	col.resize(n)
	b["surfaces"][surface] = {
		"deck_y": deck_y,
		"nu": nu,
		"nv": nv,
		"integrity": integ,
		"collapsed": col,
	}


func _cell_index(b: Dictionary, wx: float, wz: float) -> int:
	var center: Vector3 = b["center"]
	var dx: float = wx - center.x
	var dz: float = wz - center.z
	var yaw: float = b["yaw"]
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var lx: float = dx * cs - dz * sn
	var ly: float = dx * sn + dz * cs
	var nu: int = b["nu"]
	var nv: int = b["nv"]
	var u: int = int(floor((lx + float(nu) * CELL_M * 0.5) / CELL_M))
	var v: int = int(floor((ly + float(nv) * CELL_M * 0.5) / CELL_M))
	if u < 0 or u >= nu or v < 0 or v >= nv:
		return -1
	return v * nu + u


func _locate_surface(player_pos: Vector3) -> Dictionary:
	var out: Dictionary = {"found": false, "building_id": "", "surface": "", "cell_index": -1}
	var best_dy := ON_SURFACE_VY_M + 0.001
	for id in _building_ids:
		var b: Dictionary = _buildings[id]
		var idx := _cell_index(b, player_pos.x, player_pos.z)
		if idx < 0:
			continue
		for surf in b["surfaces"]:
			var s: Dictionary = b["surfaces"][surf]
			var dy := absf(player_pos.y - float(s["deck_y"]))
			if dy < best_dy:
				best_dy = dy
				out = {"found": true, "building_id": id, "surface": surf, "cell_index": idx}
	return out


func _sample_ground(pos: Vector3) -> float:
	if _wd != null and is_instance_valid(_wd) and _wd.has_method("sample_walk_height"):
		return float(_wd.call("sample_walk_height", pos.x, pos.z))
	return pos.y - 3.0


# =============================================================================
# COLLAPSE
# =============================================================================

func _trigger_collapse(bid: String, surface: String, cell_index: int, player_pos: Vector3) -> void:
	var b: Dictionary = _buildings[bid]
	var s: Dictionary = b["surfaces"][surface]
	var s_col: PackedByteArray = s["collapsed"]
	s_col[cell_index] = 1
	s["integrity"][cell_index] = 0.0
	var cell_world := _cell_world_pos(b, s, cell_index)
	_spawn_breach_hole(cell_world, b["yaw"])
	_spawn_debris(cell_world)
	_play_crash(cell_world)
	var drop_target_y: float = maxf(float(s["deck_y"]) - DROP_M, float(b["ground_y"]) + DROP_SAFETY_M)
	drop_target_y = minf(drop_target_y, player_pos.y - 0.20)  # Keep it a real drop even on an indoor loft
	var drop_m := player_pos.y - drop_target_y
	if _player != null and is_instance_valid(_player) and _player.has_method("trigger_floor_collapse_drop"):
		_player.call("trigger_floor_collapse_drop", drop_target_y)
	_collapse_cooldown = 1.2
	firefighter_fell_through.emit(cell_world, surface, bid, drop_m)


func _cell_world_pos(b: Dictionary, s: Dictionary, cell_index: int) -> Vector3:
	var nu: int = b["nu"]
	var u: int = cell_index % nu
	var v: int = cell_index / nu
	var lu: float = b["lu"]
	var lv: float = b["lv"]
	var lx: float = (float(u) + 0.5) * CELL_M - lu * 0.5
	var ly: float = (float(v) + 0.5) * CELL_M - lv * 0.5
	var yaw: float = b["yaw"]
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var center: Vector3 = b["center"]
	var wx: float = center.x + lx * cs + ly * sn
	var wz: float = center.z - lx * sn + ly * cs
	return Vector3(wx, float(s["deck_y"]), wz)


func _spawn_breach_hole(pos: Vector3, yaw: float) -> void:
	var root := Node3D.new()
	root.name = "CollapseBreach"
	root.transform = Transform3D(Basis(Vector3.UP, yaw), pos + Vector3(0.0, 0.02, 0.0))
	var dark := StandardMaterial3D.new()
	dark.albedo_color = Color(0.03, 0.02, 0.02)
	dark.roughness = 1.0
	dark.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dark.cull_mode = BaseMaterial3D.CULL_DISABLED
	var void_plane := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(1.55, 1.55)
	void_plane.mesh = pm
	void_plane.material_override = dark
	void_plane.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	root.add_child(void_plane)
	var splinter := StandardMaterial3D.new()
	splinter.albedo_color = Color(0.09, 0.06, 0.04)
	splinter.roughness = 0.9
	var jagged_len := 1.55
	for i in 4:
		var jag := MeshInstance3D.new()
		var jm := BoxMesh.new()
		jm.size = Vector3(jagged_len, 0.08, 0.08)
		jag.mesh = jm
		jag.material_override = splinter
		jag.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var off := 0.78
		match i:
			0:
				jag.position = Vector3(0.0, 0.05, -off)
			1:
				jag.position = Vector3(0.0, 0.05, off)
			2:
				jag.position = Vector3(-off, 0.05, 0.0)
				jag.rotation.y = PI * 0.5
			3:
				jag.position = Vector3(off, 0.05, 0.0)
				jag.rotation.y = PI * 0.5
		root.add_child(jag)
	add_child(root)
	_breach_nodes.append(root)


func _spawn_debris(pos: Vector3) -> void:
	# Prune the oldest already-asleep pieces to respect the pool cap.
	while _debris.size() + DEBRIS_PER_COLLAPSE > DEBRIS_CAP and _debris.size() > 0:
		var oldest: Dictionary = _debris[0]
		var on: Node = oldest["node"]
		if is_instance_valid(on):
			on.queue_free()
		_debris.remove_at(0)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.085, 0.055, 0.035)
	mat.roughness = 0.95
	for i in DEBRIS_PER_COLLAPSE:
		var rb := RigidBody3D.new()
		rb.name = "CollapseDebris%d" % i
		rb.mass = 3.6
		rb.can_sleep = true
		rb.sleeping = false
		rb.continuous_cd = false
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(0.32, 0.06, 0.16)
		cs.shape = box
		rb.add_child(cs)
		var mi := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(0.32, 0.06, 0.16)
		mi.mesh = bm
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		rb.add_child(mi)
		var jitter := Vector3(_rng.randf_range(-0.45, 0.45), 0.0, _rng.randf_range(-0.45, 0.45))
		rb.transform = Transform3D(
			Basis(Vector3.UP, _rng.randf_range(-PI, PI)) * Basis(Vector3.RIGHT, _rng.randf_range(-0.6, 0.6)),
			pos + Vector3(0.0, -0.10, 0.0) + jitter)
		add_child(rb)
		rb.linear_velocity = Vector3(_rng.randf_range(-1.0, 1.0), -2.3, _rng.randf_range(-1.0, 1.0))
		rb.angular_velocity = Vector3(_rng.randf_range(-3.0, 3.0), _rng.randf_range(-3.0, 3.0), _rng.randf_range(-3.0, 3.0))
		_debris.append({"node": rb, "t": DEBRIS_LIFE_S})


# =============================================================================
# VISUAL PROBE RING
# =============================================================================

func _build_shared_meshes() -> void:
	_ring_mesh_solid = _make_ring_mesh()
	_ring_mesh_spongy = _make_ring_mesh()
	_ring_mesh_critical = _make_ring_mesh()


static func _make_ring_mesh() -> TorusMesh:
	var m := TorusMesh.new()
	m.inner_radius = 0.40
	m.outer_radius = 0.48
	m.ring_segments = 48
	m.rings = 12
	return m


func _spawn_ring(pos: Vector3, verdict: String) -> void:
	var mi := MeshInstance3D.new()
	mi.name = "RoofSoundRing"
	var col := _verdict_color(verdict)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(col.r, col.g, col.b, 0.85)
	mat.emission_enabled = true
	mat.emission = col
	mat.emission_energy_multiplier = 4.5
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	match verdict:
		"solid":
			mi.mesh = _ring_mesh_solid
		"spongy":
			mi.mesh = _ring_mesh_spongy
		_:
			mi.mesh = _ring_mesh_critical
	mi.transform = Transform3D(Basis.IDENTITY, pos + Vector3(0.0, 0.01, 0.0))
	add_child(mi)
	_rings.append({"node": mi, "t": RING_LIFE_S, "dur": RING_LIFE_S, "mat": mat, "color": col, "verdict": verdict})


static func _verdict_color(verdict: String) -> Color:
	match verdict:
		"solid":
			return Color(0.10, 1.0, 0.35)
		"spongy":
			return Color(1.0, 0.70, 0.12)
		_:
			return Color(1.0, 0.15, 0.10)


func _update_visuals(delta: float) -> void:
	var still: Array = []
	for r in _rings:
		var t: float = float(r["t"]) - delta
		if t <= 0.0 or not is_instance_valid(r["node"]):
			var n: Node = r["node"]
			if is_instance_valid(n):
				n.queue_free()
			continue
		r["t"] = t
		var dur: float = float(r["dur"])
		var u: float = 1.0 - (t / dur)
		var mat: StandardMaterial3D = r["mat"]
		if mat:
			# Pulsing for SPONGY / CRITICAL, gentle fade for SOLID.
			var pulse: float = 1.0
			match String(r["verdict"]):
				"spongy":
					pulse = 0.7 + 0.5 * sin(u * TAU * 2.5)
				"critical":
					pulse = 0.7 + 0.8 * sin(u * TAU * 4.5)
			mat.emission_energy_multiplier = maxf(0.0, 4.5 * (1.0 - u) * pulse)
			var c: Color = r["color"]
			mat.albedo_color = Color(c.r, c.g, c.b, (1.0 - u) * 0.85)
		var mi: MeshInstance3D = r["node"]
		var grow: float = 1.0 + u * 0.35
		mi.scale = Vector3(grow, 1.0, grow)
		still.append(r)
	_rings = still
	var live_debris: Array = []
	for d in _debris:
		var t: float = float(d["t"]) - delta
		if t <= 0.0:
			var dn: Node = d["node"]
			if is_instance_valid(dn):
				dn.queue_free()
			continue
		d["t"] = t
		live_debris.append(d)
	_debris = live_debris
	# Recycle finished audio players.
	var live_audio: Array[AudioStreamPlayer3D] = []
	for p in _audio_players:
		if not is_instance_valid(p):
			continue
		if p.playing:
			live_audio.append(p)
		else:
			p.queue_free()
	_audio_players = live_audio


# =============================================================================
# CHARACTER + AUDIO HOOKS
# =============================================================================

func _strike_character_sound(strength: float) -> void:
	var ch: Object = _resolve_character()
	if ch != null and ch.has_method("trigger_roof_sound_strike"):
		ch.call("trigger_roof_sound_strike", strength)


func _resolve_character() -> Object:
	if _player == null or not is_instance_valid(_player):
		return null
	if _player.has_method("trigger_roof_sound_strike"):
		return _player
	var ch: Variant = _player.get("character")
	if ch == null:
		return null
	if ch is Object and is_instance_valid(ch):
		return ch
	return null


func _play_sound(pos: Vector3, verdict: String) -> void:
	if not _sound_streams.has(verdict) or not is_inside_tree():
		return
	_spawn_audio_player(pos, _sound_streams[verdict])


func _play_crash(pos: Vector3) -> void:
	if _crash_stream == null or not is_inside_tree():
		return
	_spawn_audio_player(pos, _crash_stream)


func _spawn_audio_player(pos: Vector3, stream: AudioStream) -> AudioStreamPlayer3D:
	var pl := AudioStreamPlayer3D.new()
	pl.unit_size = 14.0
	pl.max_distance = 40.0
	pl.transform.origin = pos
	pl.stream = stream
	pl.autoplay = true                                # Play fires in _ready(), after add_child() finishes
	add_child(pl)
	_audio_players.append(pl)
	return pl


# =============================================================================
# PROCEDURAL 22 050 HZ PCM BUILD (SOLID / SPONGY / CRITICAL + CRASH)
# =============================================================================

func _build_procedural_audio() -> void:
	_sound_streams["solid"] = _build_solid_stream()
	_sound_streams["spongy"] = _build_spongy_stream()
	_sound_streams["critical"] = _build_critical_stream()
	_crash_stream = _build_crash_stream()


static func _make_wav(pcm: PackedByteArray) -> AudioStreamWAV:
	var s := AudioStreamWAV.new()
	s.format = AudioStreamWAV.FORMAT_16_BITS
	s.mix_rate = AUDIO_MIX_RATE
	s.stereo = false
	s.data = pcm
	return s


static func _write_s16(pcm: PackedByteArray, i: int, sample: float) -> void:
	var v: int = clampi(int(round(clampf(sample, -1.0, 1.0) * 32000.0)), -32767, 32767)
	if v < 0:
		v += 65536
	pcm[i * 2] = v & 0xFF
	pcm[i * 2 + 1] = (v >> 8) & 0xFF


static func _build_solid_stream() -> AudioStreamWAV:
	# Crisp, tight, high-pitched timber knock: 310 Hz + 620 Hz with a very fast exponential decay.
	var dur := 0.055
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var env: float = exp(-t * 90.0)
		var s: float = sin(TAU * 310.0 * t) * 0.55 + sin(TAU * 620.0 * t) * 0.35
		_write_s16(pcm, i, s * env * 0.9)
	return _make_wav(pcm)


static func _build_spongy_stream() -> AudioStreamWAV:
	# Dull, hollow, low-pitched thump: 115 Hz damped bounce + soft noise "wood creak".
	var dur := 0.130
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0x10CE10
	var creak := 0.0
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var env: float = exp(-t * 25.0)
		var thump: float = sin(TAU * 115.0 * t + 0.6 * sin(TAU * 3.0 * t)) * 0.75
		var nz: float = rng.randf_range(-1.0, 1.0)
		creak = lerpf(creak, nz, 0.14)                  # one-pole low-pass for "wood creak" noise
		_write_s16(pcm, i, (thump + creak * 0.18) * env * 0.9)
	return _make_wav(pcm)


static func _build_critical_stream() -> AudioStreamWAV:
	# Loud timber crack: wideband noise burst + descending low rumble + a bright splinter transient.
	var dur := 0.20
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0xC0A51EE
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var crack_env: float = exp(-t * 55.0) * (1.0 - exp(-t * 900.0))
		var rumble_env: float = exp(-t * 11.0)
		var crack: float = rng.randf_range(-1.0, 1.0) * crack_env * 1.4
		var rumble: float = sin(TAU * (90.0 - 40.0 * t) * t) * rumble_env * 0.8
		var splinter: float = sin(TAU * 1850.0 * t) * exp(-t * 180.0) * 0.4
		_write_s16(pcm, i, (crack + rumble + splinter) * 0.9)
	return _make_wav(pcm)


static func _build_crash_stream() -> AudioStreamWAV:
	# Full roof collapse: deep low-frequency slam, trailing debris clatter, long tail.
	var dur := 1.1
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0xC7A5417E
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var slam_env: float = exp(-t * 4.5)
		var tail_env: float = exp(-t * 2.2) * (1.0 - exp(-t * 60.0))
		var slam: float = sin(TAU * (55.0 + 25.0 * exp(-t * 8.0)) * t) * slam_env * 1.1
		var clatter: float = rng.randf_range(-1.0, 1.0) * tail_env * 0.55
		var mid: float = sin(TAU * 220.0 * t + 0.5 * sin(TAU * 8.0 * t)) * exp(-t * 3.0) * 0.35
		_write_s16(pcm, i, (slam + clatter + mid) * 0.85)
	return _make_wav(pcm)
