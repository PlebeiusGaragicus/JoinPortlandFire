class_name LaddersAndVentilationController
extends Node3D
## V11 GROUND LADDERS & VERTICAL VENTILATION
##   1. Pull a 24-ft extension ladder from Engine 9's officer-side rack (or pick up one already thrown).
##   2. A translucent preview stands it at 75 degrees against the building in front: green = reaches the roof, cyan = the
##      roof is out of reach and it leans on the wall at second-floor height, red = something is in the way.
##   3. Climb it rung by rung, step onto the roof, and cut a 4x4 vent hole with the rescue saw, an axe or a NY hook.
##
## WIRING (main.gd)
##   interact()            : call first inside player.interact_requested. `consumed` = the key press was used.
##   get_prompt_for_player : same place the other context prompts are collected.
##   step_climb()          : optional. Climbing runs itself from _process(); the first outside call takes over that climb.
##   The player's own physics tick is paused while climbing and restored on dismount, take-off, or entering a rig.
##
## ROOFS: CollisionStreamer builds pitched roofs to the rendered shingles and describes them in metadata on their shapes.
##
## SMOKE: a vent only smokes while the building under it burns. Cutting any other roof throws shingles and wood chips.

signal ladder_deployed(world_pos: Vector3, top_pos: Vector3)
signal roof_vent_cut(world_pos: Vector3, building_id: String)

const LADDER_GLB := "res://assets_v4/v11_ext_ladder_24ft.glb"
const SAW_GLB := "res://assets_v4/v11_vent_chainsaw.glb"
const HOLE_GLB := "res://assets_v4/v11_roof_vent_hole.glb"

# --- Ladder geometry (metres, matches build_v11_ladder_and_vent_saw.py) ---
const LADDER_NESTED := 4.20
const LADDER_MAX := 7.20
const RUNG_FIRST := 0.25
const RUNG_PITCH := 0.35
const RUNG_Z_FLY := 0.064
const CLIMB_ANGLE := deg_to_rad(75.0)        ## NFPA 1932 climbing angle
const TIP_ABOVE_EAVE := 0.90
const MAX_LADDERS := 3
const TIP_ABOVE_EAVE_MIN := 0.05             ## A 24-ft ladder runs out of tip on the highest eaves it still serves
const MIN_EAVE_H := 1.0
const MAX_EAVE_H := 6.9                      ## Above this it goes up against the wall instead
const WALL_TIP_H: Array[float] = [6.8, 6.2, 5.6, 5.0, 4.4, 3.8, 3.2, 2.6]   ## Tip heights on a wall: the first that clears balconies and signs
const WALL_STAND := 1.25                     ## Boots this far below the tip at the top of a wall ladder, hands on the rails
const THROW_MAX := 9.0
const AIM_FAN: Array[float] = [0.0, 0.26, -0.26, 0.52, -0.52]      ## Walls a little off the line of sight count as faced
const SIDE_STEPS: Array[float] = [0.0, 0.45, -0.45, 0.9, -0.9, 1.4, -1.4, 2.0, -2.0, 2.8, -2.8]  ## Shifts along the wall to get past a tree or meter

# --- Interaction ---
const RACK_LOCAL := Vector3(1.38, 1.35, 1.6)
const RACK_Z := Vector2(1.35, 3.20)          ## Between the centres of compartments R2 and R3, so both stay reachable
const RACK_REACH := 2.2
const CLIMB_REACH := 1.4
const PICKUP_REACH := 2.4                    ## Ring outside CLIMB_REACH: pick the ladder up instead of climbing it
const CLIMB_SPEED := 2.3
const TOP_T := 0.92
const BOTTOM_T := 0.08
const CLIMBER_OFF := 0.34                    ## Boots to ladder centreline, square to the rails
const MOUNT_TIME := 0.28
const STEP_OFF_TIME := 0.42

# --- Physics layers ---
const L_TERRAIN := 1
const L_BUILDING := 2
const L_SOLID := 2 | 4 | 16
const VFX_LAYER := 8                         ## Visual layer 4: seen by the cameras, skipped by the mirrors
const SMOKE_CULL_M := 240.0

# --- Ventilation ---
const VENT_TOOLS := ["vent_saw", "fire_axe", "ny_hook"]
const VENT_MIN_HEIGHT := 2.8
const VENT_HALF := 0.72
const VENT_SPACING := 1.9
const MAX_VENTS := 6
const FIRE_MIN_INTENSITY := 0.05             ## Hottest cell of a compartment that still counts as burning
const FIRE_EAVES := 0.9                      ## Overhang of the roof beyond the burning building's facade

const GREEN := Color(0.15, 1.0, 0.35, 0.38)
const CYAN := Color(0.10, 0.85, 1.0, 0.38)
const RED := Color(1.0, 0.14, 0.10, 0.38)

enum Phase { NONE, MOUNT, CLIMB, STEP_OFF }

var world_data: WorldData
var engine9: Node3D
var player: Node3D
var fire_engine: Node
var audio_mgr: Node

var carrying_ladder: bool = false
var climb_t: float = 0.0                     ## 0 = boots on the ground, 1 = boots level with the roof edge
var ladders: Array[Dictionary] = []          ## {node, base, top, edge, out, up, length, run, roof_y, wall, anim}
var vents: Array[Dictionary] = []            ## {node, smoke, embers, pos, fire}; no smoke until a fire feeds it
var placement: Dictionary = {}               ## Latest preview solution: {valid, reason, base, top, ...}

var _carried: Node3D
var _ghost: Node3D
var _ghost_mat: StandardMaterial3D
var _scenes: Dictionary = {}
var _smoke_mat: StandardMaterial3D
var _void_mat: StandardMaterial3D
var _attic_mat: StandardMaterial3D

var _phase: int = Phase.NONE
var _phase_t: float = 0.0
var _climb_ladder: Dictionary = {}
var _climber: Node3D
var _climb_from: Vector3 = Vector3.ZERO
var _step_to: Vector3 = Vector3.ZERO
var _rung_dist: float = 0.0
var _external_step: bool = false
var _keys_armed: bool = false                ## The press that mounted the ladder must be released before it can dismount
var _last_climb_pos: Vector3 = Vector3.ZERO
var _fire_tick: float = 0.0


func _init() -> void:
	name = "LaddersAndVentilation"


func _ready() -> void:
	process_priority = 20                    # After the player: carry pose and climbing limbs go on top of its animation


func setup(wd: WorldData, engine9_ref: Node3D, player_ref: Node3D, fire_engine_ref: Node = null, audio_mgr_ref: Node = null) -> void:
	world_data = wd
	engine9 = engine9_ref
	player = player_ref
	fire_engine = fire_engine_ref
	audio_mgr = audio_mgr_ref


# =============================================================================
# PROMPTS & INTERACTION
# =============================================================================

func get_prompt_for_player(player_pos: Vector3, equipped_tool_id: String) -> Dictionary:
	var out := {"found": false, "prompt": "", "action": "", "pos": Vector3.ZERO, "node": null}
	if is_climbing():
		out.found = true
		out.node = _climb_ladder.node
		out.pos = _climb_ladder.base
		out.action = "climbing"
		out.prompt = "[W / S] Climb"
		if climb_t > TOP_T and bool(_climb_ladder.wall) and _landing(_climb_ladder).is_empty():
			out.prompt = "AT 2ND FLOOR WALL / WINDOW  |  [S] Climb Down"
		elif climb_t > TOP_T:
			out.prompt = "[E / SPACE] Step Off %s  |  [S] Climb Down" % ("Inside" if bool(_climb_ladder.wall) else "Onto Roof")
		elif climb_t < BOTTOM_T:
			out.prompt = "[W] Climb Up  |  [E / SPACE] Step Off Ladder"
		return out
	if carrying_ladder:
		out.found = true
		out.node = _carried
		if _near_rack(player_pos):
			out.action = "stow_ladder"
			out.prompt = "[E] Stow 24-ft Ladder on Engine 9"
			out.pos = _rack_world()
		elif bool(placement.get("valid", false)):
			out.action = "deploy_ladder"
			out.prompt = "[E] THROW 24-FT LADDER — 2ND FLOOR WALL / WINDOW ACCESS" if bool(placement.wall) \
				else "[E] Throw 24-ft Ladder (75°, %.1f m to roof)" % float(placement.height)
			out.pos = placement.base
		else:
			out.action = "blocked"
			out.prompt = "24-FT LADDER: " + String(placement.get("reason", "Face a building"))
			out.pos = player_pos
		return out

	var near := _nearest_ladder(player_pos)
	if not near.is_empty() and near.zone != "pickup":
		out.found = true
		out.node = near.ladder.node
		out.pos = near.ladder.top if near.zone == "top" else near.ladder.base
		out.action = "climb_down" if near.zone == "top" else "climb_up"
		out.prompt = "[E] Climb Down Ladder" if near.zone == "top" else "[E] Climb 24-ft Extension Ladder"
		return out
	if equipped_tool_id == "vent_saw":
		var spot := _find_vent_spot(player_pos, _player_forward())
		if bool(spot.ok):
			out.found = true
			out.action = "cut_vent"
			out.prompt = "[E] Cut 4x4 ft Roof Vent"
			out.pos = spot.pos
			return out
	if not near.is_empty():
		out.found = true
		out.node = near.ladder.node
		out.pos = near.ladder.base
		out.action = "pickup_ladder"
		out.prompt = "[E] Pick Up 24-ft Ladder  |  Step Closer to Climb"
		return out
	if _near_rack(player_pos):
		out.found = true
		out.node = engine9
		out.pos = _rack_world()
		if ladders.size() >= MAX_LADDERS:
			out.action = "rack_empty"
			out.prompt = "Ladder rack empty: pick up a thrown ladder"
		else:
			out.action = "grab_ladder"
			out.prompt = "[E] Grab 24-ft Extension Ladder"
	return out


## The [E] key. `did`: grabbed_ladder, picked_up_ladder, stowed_ladder, deployed, blocked, climbing, dismounting, vent_cut or "".
func interact(player_pos: Vector3, player_forward: Vector3, equipped_tool_id: String) -> Dictionary:
	var out := {"did": "", "ok": false, "consumed": false, "msg": "", "node": null, "base_pos": Vector3.ZERO, "top_pos": Vector3.ZERO}
	if is_climbing():
		out.consumed = true
		out.ok = request_dismount()
		out.did = "dismounting" if out.ok else "blocked"
		out.msg = "" if out.ok else ("No way in from here: climb down" if climb_t > TOP_T else "Climb to the top or the ground first")
		return out
	if carrying_ladder:
		out.consumed = true
		if _near_rack(player_pos):
			_drop_carried()
			out.ok = true
			out.did = "stowed_ladder"
			out.msg = "24-ft ladder stowed on Engine 9"
			return out
		placement = _solve_placement(player_pos, player_forward)
		if not bool(placement.valid):
			out.did = "blocked"
			out.msg = String(placement.reason)
			return out
		var l := _deploy(placement)
		out.merge({"did": "deployed", "ok": true, "msg": "24-ft ladder thrown to the 2nd floor wall" if l.wall else "24-ft ladder thrown and footed", "node": l.node, "base_pos": l.base, "top_pos": l.top}, true)
		return out

	var near := _nearest_ladder(player_pos)
	if not near.is_empty() and near.zone != "pickup":
		var who := player
		if who and _begin_climb(near.ladder, 1.0 if near.zone == "top" else 0.0, who):
			out.merge({"did": "climbing", "ok": true, "consumed": true, "node": near.ladder.node, "base_pos": near.ladder.base, "top_pos": near.ladder.top}, true)
		return out
	if equipped_tool_id == "vent_saw":
		var cut := try_cut_roof_vent(player_pos, player_forward, equipped_tool_id)
		if bool(cut.ok):
			out.merge({"did": "vent_cut", "ok": true, "consumed": true, "msg": cut.msg, "node": cut.node, "base_pos": cut.pos}, true)
			return out
	if not near.is_empty():
		out.ok = pick_up_ladder(near.ladder)
		out.consumed = true
		out.did = "picked_up_ladder"
		out.msg = "Carrying 24-ft ladder: face a building to place it"
		out.node = _carried
		return out
	if _near_rack(player_pos):
		out.consumed = true
		if ladders.size() >= MAX_LADDERS:
			out.did = "blocked"
			out.msg = "All %d ladders are thrown: pick one up to move it" % MAX_LADDERS
			return out
		_shoulder_ladder()
		out.merge({"did": "grabbed_ladder", "ok": true, "msg": "Carrying 24-ft ladder: face a building to place it", "node": _carried}, true)
	return out


func _near_rack(p: Vector3) -> bool:
	if not is_instance_valid(engine9):
		return false
	var l := engine9.global_transform.affine_inverse() * p
	if l.x < 0.9 or l.z < RACK_Z.x or l.z > RACK_Z.y or absf(l.y) > 2.2:
		return false
	return l.x - RACK_LOCAL.x < RACK_REACH


func _rack_world() -> Vector3:
	return engine9.global_transform * RACK_LOCAL


## Closest usable ladder: {ladder, zone} where zone is "base", "top" or "pickup". Empty when none is in reach.
func _nearest_ladder(p: Vector3) -> Dictionary:
	var best := {}
	var best_d := INF
	for l in ladders:
		var db := _flat_dist(p, l.base)
		if absf(p.y - (l.base as Vector3).y) < 1.6 and db <= PICKUP_REACH and db < best_d:
			best_d = db
			best = {"ladder": l, "zone": "base" if db <= CLIMB_REACH else "pickup"}
		var de := _flat_dist(p, l.edge)
		if not bool(l.wall) and absf(p.y - float(l.roof_y)) < 1.5 and de <= CLIMB_REACH and de < best_d:
			best_d = de
			best = {"ladder": l, "zone": "top"}
	return best


static func _flat_dist(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


func _player_forward() -> Vector3:
	if not is_instance_valid(player):
		return Vector3.FORWARD
	return -player.global_transform.basis.z


# =============================================================================
# CARRYING
# =============================================================================

func _shoulder_ladder() -> void:
	carrying_ladder = true
	placement = {}
	_carried = _make_ladder(0.0)
	_carried.name = "Carried_Ladder"
	add_child(_carried)
	_update_carried()


## Puts a thrown ladder back on the shoulder. Refused while someone is on it or another ladder is being carried.
func pick_up_ladder(ladder: Dictionary) -> bool:
	if carrying_ladder or not ladders.has(ladder) or (is_climbing() and _climb_ladder == ladder):
		return false
	ladders.erase(ladder)
	if is_instance_valid(ladder.node):
		(ladder.node as Node3D).queue_free()
	_shoulder_ladder()
	return true


## Returns a carried ladder to the rack from anywhere (shift reset, entering a rig).
func cancel_carry() -> void:
	if carrying_ladder:
		_drop_carried()


func _drop_carried() -> void:
	carrying_ladder = false
	placement = {}
	if is_instance_valid(_carried):
		_carried.queue_free()
	_carried = null
	if is_instance_valid(_ghost):
		_ghost.visible = false


func _body_frame() -> Transform3D:
	var body := player.get("body_mesh") as Node3D
	var src := body if is_instance_valid(body) else player
	var f := -src.global_transform.basis.z
	f.y = 0.0
	f = f.normalized() if f.length() > 0.01 else Vector3.FORWARD
	return Transform3D(Basis(f.cross(Vector3.UP), Vector3.UP, -f), src.global_position)


func _update_carried() -> void:
	if not is_instance_valid(_carried) or not is_instance_valid(player):
		return
	# On edge over the left shoulder, arm through the rungs, tip forward and slightly high. Right side stays clear for the camera.
	var frame := _body_frame()
	var axis := Vector3(0.0, 0.07, -1.0).normalized()
	var width := Vector3.UP
	var b := Basis(width, axis, width.cross(axis)).orthonormalized()
	_carried.global_transform = frame * Transform3D(b, Vector3(-0.31, 1.24, -0.45) - axis * (LADDER_NESTED * 0.5))
	_carried.visible = player.visible


# =============================================================================
# PLACEMENT
# =============================================================================

## Stands the ladder at 75 degrees against whatever the player faces. Always returns {valid, reason}; geometry when there is
## a wall. Height never rules a throw out: an eave within reach is laddered with the tip above it, anything taller is
## laddered on the wall at second-floor height.
func _solve_placement(from: Vector3, forward: Vector3) -> Dictionary:
	var out := {"valid": false, "reason": "Face a building within %d m" % int(THROW_MAX)}
	var f := Vector3(forward.x, 0.0, forward.z)
	if f.length() < 0.05 or not is_inside_tree():
		return out
	var hit := _find_wall(from, f.normalized())
	if hit.is_empty():
		return out
	var n: Vector3 = hit.normal
	n.y = 0.0
	n = n.normalized()
	var wall: Vector3 = hit.position
	var along := n.cross(Vector3.UP)
	var spots: Array[Vector3] = []
	for side in SIDE_STEPS:
		var h := _ray(wall + along * side + n * 0.6, wall + along * side - n * 0.6, L_BUILDING)
		if side == 0.0:
			spots.append(wall)
		elif not h.is_empty() and (h.normal as Vector3).dot(n) > 0.8:
			spots.append(h.position)                 # Anything else is past the corner of the house
	var blocked := {}
	# To the roof, if the roof above the faced spot is within reach
	for at in spots:
		var eave := _find_eave(at, n)
		var p := {} if eave.is_empty() else _stand_against(eave.edge, n, from.y, false)
		if p.is_empty() or float(p.height) > MAX_EAVE_H:
			if at == wall:
				break
			continue
		if float(p.height) < MIN_EAVE_H:
			out.reason = "Low enough to step over"
			return out
		p.valid = _path_clear(p, from)
		if bool(p.valid):
			return p
		if blocked.is_empty():
			blocked = p
	# Otherwise against the wall itself
	for at in spots:
		var ground := _ground_at(at.x + n.x * 1.8, at.z + n.z * 1.8, from.y)
		for tip in WALL_TIP_H:
			var mid := Vector3(at.x, ground + tip, at.z)
			var spot := _ray(mid + n, mid - n, L_BUILDING)
			if spot.is_empty() or absf((spot.normal as Vector3).y) > 0.5:
				continue
			var p := _stand_against((spot.position as Vector3) + n * 0.05, n, from.y, true)
			p.valid = _path_clear(p, from)
			if bool(p.valid):
				return p
			if blocked.is_empty():
				blocked = p
	if blocked.is_empty():
		return out
	blocked.reason = "Blocked: move along the wall"
	return blocked


## The wall in front of the player. A chest-high ray can slip through an open door or window and find a wall inside the
## house, so the nearest hit of several heights counts, and a few degrees to either side are tried before giving up.
func _find_wall(from: Vector3, f: Vector3) -> Dictionary:
	for turn in AIM_FAN:
		var dir := f.rotated(Vector3.UP, turn)
		var best := {}
		var reach := THROW_MAX
		for h: float in [1.4, 2.0, 2.6, 3.2, 0.7, 4.6, 6.2]:
			if (h < 1.0 or h > 4.0) and not best.is_empty():
				break                                    # Low walls, and buildings raised above a slope
			var hit := _ray(from + Vector3.UP * h, from + Vector3.UP * h + dir * reach, L_BUILDING)
			if not hit.is_empty() and absf((hit.normal as Vector3).y) < 0.7:
				reach = from.distance_to((hit.position as Vector3) - Vector3.UP * h)
				best = hit
		if not best.is_empty():
			return best
	return {}


## Roof edge above a point on a wall: {edge}, or {} when the wall has no roof a boot could stand on.
func _find_eave(wall: Vector3, n: Vector3) -> Dictionary:
	var probe := wall - n * 0.35
	var top := _ray(Vector3(probe.x, wall.y + 90.0, probe.z), Vector3(probe.x, wall.y - 1.0, probe.z), L_BUILDING)
	if top.is_empty():
		return {}
	var roof := _roof_of(top)
	if not roof.is_empty():
		return {"edge": _hip_edge(roof, wall, n)}
	if (top.normal as Vector3).y < 0.5:
		return {}
	# Walk outwards over the roof until it ends
	var edge: Vector3 = top.position
	for i in range(1, 32):
		var q := probe + n * (0.05 * float(i))
		var h := _ray(Vector3(q.x, edge.y + 0.6, q.z), Vector3(q.x, edge.y - 0.6, q.z), L_BUILDING)
		if h.is_empty():
			break
		edge = h.position
	return {"edge": edge}


## Ladder geometry against `edge`: the roof edge, or the spot on the wall its tip rests on.
func _stand_against(edge: Vector3, n: Vector3, near_y: float, on_wall: bool) -> Dictionary:
	# The foot sits on the ground at the distance that gives 75 degrees; a few passes settle it on a slope
	var ground := _ground_at(edge.x + n.x, edge.z + n.z, near_y)
	var base := edge
	for _i in 4:
		base = edge + n * ((edge.y - ground) / tan(CLIMB_ANGLE))
		ground = _ground_at(base.x, base.z, near_y)
	base.y = ground
	var height := edge.y - ground
	var up := (-n * cos(CLIMB_ANGLE) + Vector3.UP * sin(CLIMB_ANGLE)).normalized()
	var run := height / sin(CLIMB_ANGLE)
	var length := clampf(run if on_wall else (height + TIP_ABOVE_EAVE) / sin(CLIMB_ANGLE), LADDER_NESTED, LADDER_MAX)
	if not on_wall:
		length = maxf(length, run + TIP_ABOVE_EAVE_MIN)
	var climb := maxf(run - WALL_STAND, 1.0) if on_wall else run
	return {"valid": false, "reason": "", "base": base, "up": up, "out": n, "edge": edge, "height": height, "length": length,
		"top": base + up * length, "run": climb, "lean": run, "wall": on_wall,
		"roof_y": base.y + climb * sin(CLIMB_ANGLE)}


func _path_clear(p: Dictionary, from: Vector3) -> bool:
	# The foot has to be on the player's side of every wall
	if not _ray(from + Vector3.UP * 1.2, (p.base as Vector3) + Vector3.UP * 1.2, L_BUILDING).is_empty():
		return false
	for l in ladders:
		if _flat_dist(l.base, p.base) < 0.75:
			return false
	var side := (p.up as Vector3).cross(p.out).normalized() * 0.25
	var a: Vector3 = p.base + p.up * 0.35 + p.out * 0.10
	var b: Vector3 = p.base + p.up * (float(p.lean) - 0.35) + p.out * 0.10
	for o: Vector3 in [-side, Vector3.ZERO, side]:
		if not _ray(a + o, b + o, L_SOLID).is_empty():
			return false
	return true


## Ground, porch, deck or lower roof the ladder (or a boot) would stand on.
func _ground_at(x: float, z: float, near_y: float) -> float:
	var hit := _ray(Vector3(x, near_y + 1.6, z), Vector3(x, near_y - 8.0, z), L_TERRAIN | L_BUILDING)
	if not hit.is_empty() and (hit.normal as Vector3).y > 0.5:
		return (hit.position as Vector3).y
	return world_data.sample_height(x, z) if world_data else near_y


func _ray(a: Vector3, b: Vector3, mask: int) -> Dictionary:
	var q := PhysicsRayQueryParameters3D.create(a, b, mask)
	if player is CollisionObject3D:
		q.exclude = [(player as CollisionObject3D).get_rid()]
	return get_world_3d().direct_space_state.intersect_ray(q)


func _deploy(p: Dictionary) -> Dictionary:
	_drop_carried()
	while ladders.size() >= MAX_LADDERS:
		var old: Dictionary = ladders.pop_front()
		if is_instance_valid(old.node):
			(old.node as Node3D).queue_free()
	var node := _make_ladder(0.0)
	node.name = "Ladder_24ft"
	add_child(node)
	var l := {"node": node, "base": p.base, "top": p.top, "edge": p.edge, "out": p.out, "up": p.up,
		"length": p.length, "run": p.run, "roof_y": p.roof_y, "wall": p.wall, "anim": 0.0}
	ladders.append(l)
	_pose_raise(l)
	_audio("play_collision_bump", 0.45)
	ladder_deployed.emit(l.base, l.top)
	return l


static func _ladder_basis(up: Vector3, out: Vector3) -> Basis:
	var x := up.cross(out).normalized()
	return Basis(x, up, x.cross(up).normalized())


## Beam raise: stands vertical, runs the fly up, then lowers into the building.
func _pose_raise(l: Dictionary) -> void:
	var node := l.node as Node3D
	if not is_instance_valid(node):
		return
	var t: float = l.anim
	var lean := smoothstep(0.72, 1.0, t)
	var up := Vector3.UP.slerp(l.up, lean)
	node.global_transform = Transform3D(_ladder_basis(up, l.out), l.base)
	_set_extension(node, (float(l.length) - LADDER_NESTED) * smoothstep(0.05, 0.75, t))
	var spurs := node.find_child("Butt_Spurs", true, false) as Node3D
	if spurs:
		spurs.rotation.x = Vector3.UP.angle_to(up)     # Pads stay flat on the ground


func _make_ladder(extension: float) -> Node3D:
	var n := _instance(LADDER_GLB)
	_set_extension(n, extension)
	return n


func _set_extension(node: Node3D, metres: float) -> void:
	var fly := node.find_child("Fly_Section", true, false) as Node3D
	if fly == null:
		return
	if not fly.has_meta("rest_y"):
		fly.set_meta("rest_y", fly.position.y)
	fly.position.y = float(fly.get_meta("rest_y")) + metres


func _update_ghost() -> void:
	var show_it := carrying_ladder and is_instance_valid(player) and player.visible and placement.has("base") and not _near_rack(player.global_position)
	if not show_it:
		if is_instance_valid(_ghost):
			_ghost.visible = false
		return
	if not is_instance_valid(_ghost):
		_ghost = _make_ladder(0.0)
		_ghost.name = "Ladder_Ghost"
		_ghost_mat = StandardMaterial3D.new()
		_ghost_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_ghost_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		for mi in _meshes(_ghost):
			mi.material_override = _ghost_mat
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.layers = VFX_LAYER
		add_child(_ghost)
	_ghost.visible = true
	_ghost_mat.albedo_color = RED if not bool(placement.valid) else (CYAN if bool(placement.wall) else GREEN)
	_ghost.global_transform = Transform3D(_ladder_basis(placement.up, placement.out), placement.base)
	_set_extension(_ghost, float(placement.length) - LADDER_NESTED)


# =============================================================================
# HIP ROOFS
# =============================================================================

## The hip or gable roof a ray struck, as described by CollisionStreamer, with its shape node added. {} for anything else.
func _roof_of(hit: Dictionary) -> Dictionary:
	var body := hit.get("collider") as CollisionObject3D
	if body == null or int(hit.get("shape", -1)) < 0:
		return {}
	var cs := body.shape_owner_get_owner(body.shape_find_owner(int(hit.shape))) as CollisionShape3D
	if cs == null or not cs.has_meta(CollisionStreamer.ROOF_META):
		return {}
	var spec: Dictionary = cs.get_meta(CollisionStreamer.ROOF_META)
	return spec.merged({"node": cs}) if spec.has("ridge") else {}


## Point on the eave straight above `wall`, on the side facing `n`.
func _hip_edge(roof: Dictionary, wall: Vector3, n: Vector3) -> Vector3:
	var xf := (roof.node as Node3D).global_transform
	var inv := xf.affine_inverse()
	var p := inv * wall
	var d := inv.basis * n
	if absf(d.x) > absf(d.z):
		p = Vector3(signf(d.x) * float(roof.hx), 0.0, clampf(p.z, -float(roof.hz) + 0.7, float(roof.hz) - 0.7))
	else:
		p = Vector3(clampf(p.x, -float(roof.hx) + 0.7, float(roof.hx) - 0.7), 0.0, signf(d.z) * float(roof.hz))
	p.y = roof.eave
	return xf * p


## Shingle surface nearest to `at` with room for a whole vent hole: {ok, pos, normal, along}.
func _hip_surface(roof: Dictionary, at: Vector3) -> Dictionary:
	var xf := (roof.node as Node3D).global_transform
	var p := xf.affine_inverse() * at
	var hx: float = roof.hx
	var hz: float = roof.hz
	var side := 1.0 if p.z >= 0.0 else -1.0
	if hz < VENT_HALF * 2.0 + 0.3:
		return {"ok": false}
	# Keep to the two long slopes, clear of the ridge, the hips and the eave
	var z := clampf(absf(p.z), VENT_HALF + 0.10, hz - VENT_HALF - 0.15)
	var lim := float(roof.ridge) + (hx - float(roof.ridge)) * (z - VENT_HALF) / hz - VENT_HALF
	var x := clampf(p.x, -maxf(lim, 0.0), maxf(lim, 0.0))
	if Vector2(x - p.x, z - absf(p.z)).length() > 1.6:
		return {"ok": false}
	var rise := float(roof.peak) - float(roof.eave)
	var local := Vector3(x, lerpf(roof.peak, roof.eave, z / hz), z * side)
	return {"ok": true, "pos": xf * local, "normal": (xf.basis * Vector3(0.0, hz, rise * side)).normalized(), "along": xf.basis.x.normalized()}


# =============================================================================
# CLIMBING
# =============================================================================

func is_climbing() -> bool:
	return _phase != Phase.NONE


func _begin_climb(l: Dictionary, t: float, who: Node3D) -> bool:
	if is_climbing() or not is_instance_valid(l.node):
		return false
	l.anim = 1.0
	_pose_raise(l)
	_climb_ladder = l
	_climber = who
	climb_t = t
	_phase = Phase.MOUNT
	_phase_t = 0.0
	_climb_from = who.global_position
	_last_climb_pos = _climb_from
	_rung_dist = 0.0
	_external_step = false
	_keys_armed = false
	who.set_physics_process(false)
	_stop(who)
	return true


func _stop(who: Node3D) -> void:
	if who is CharacterBody3D:
		(who as CharacterBody3D).velocity = Vector3.ZERO


func _rail_point(l: Dictionary, t: float) -> Vector3:
	var square := ((l.out as Vector3) * sin(CLIMB_ANGLE) + Vector3.UP * cos(CLIMB_ANGLE)).normalized()
	return l.base + (l.up as Vector3) * (float(l.run) * t) + square * CLIMBER_OFF


## Moves the climber. `forward_input`: +1 up, -1 down. Returns false once they are off the ladder.
## Calling this from outside hands that climb over to the caller; otherwise _process() drives it.
func step_climb(delta: float, forward_input: float, climber: CharacterBody3D) -> bool:
	_external_step = true
	if climber and is_climbing() and climber != _climber:
		_climber.set_physics_process(true)
		climber.set_physics_process(false)
		_climber = climber
	return _step(delta, forward_input)


func _step(delta: float, forward_input: float) -> bool:
	if not is_climbing():
		return false
	if not is_instance_valid(_climber) or not is_instance_valid(_climb_ladder.get("node")):
		_end_climb()
		return false
	# Flight, entering a rig and teleports all win over the ladder
	if _flag("is_god_mode", false) or not _flag("is_active", true) or _climber.global_position.distance_to(_last_climb_pos) > 1.5:
		_end_climb()
		return false
	_poll_dismount_keys()
	_phase_t += delta
	var pos := _climber.global_position
	match _phase:
		Phase.MOUNT:
			var u := clampf(_phase_t / MOUNT_TIME, 0.0, 1.0)
			pos = _climb_from.lerp(_rail_point(_climb_ladder, climb_t), u * u * (3.0 - 2.0 * u))
			_face_building(1.0 - exp(-14.0 * delta))
			if u >= 1.0:
				_phase = Phase.CLIMB
		Phase.CLIMB:
			var before := climb_t
			climb_t = clampf(climb_t + clampf(forward_input, -1.0, 1.0) * CLIMB_SPEED * delta / float(_climb_ladder.run), 0.0, 1.0)
			_rung_dist += absf(climb_t - before) * float(_climb_ladder.run)
			if _rung_dist >= RUNG_PITCH:
				_rung_dist = fmod(_rung_dist, RUNG_PITCH)
				_audio("play_footstep", false)
			pos = _rail_point(_climb_ladder, climb_t)
			_face_building(0.0)
		Phase.STEP_OFF:
			var u := clampf(_phase_t / STEP_OFF_TIME, 0.0, 1.0)
			var s := u * u * (3.0 - 2.0 * u)
			pos = _climb_from.lerp(_step_to, s)
			pos.y = lerpf(_climb_from.y, _step_to.y, sqrt(s)) + 0.14 * sin(PI * u)
			if u >= 1.0:
				_climber.global_position = _step_to
				_audio("play_footstep", false)
				_end_climb()
				return false
	_climber.global_position = pos
	_last_climb_pos = pos
	_stop(_climber)
	return true


## Steps off at the roof (t > 0.92) or the ground (t < 0.08). Returns false anywhere between.
func request_dismount() -> bool:
	if _phase != Phase.CLIMB:
		return false
	var l := _climb_ladder
	if climb_t > TOP_T:
		var spot := _landing(l)
		if spot.is_empty():
			return false
		_step_to = spot.pos
	elif climb_t < BOTTOM_T:
		_step_to = l.base + l.out * 0.75
		_step_to.y = _ground_at(_step_to.x, _step_to.z, (l.base as Vector3).y) + 0.04
	else:
		return false
	_phase = Phase.STEP_OFF
	_phase_t = 0.0
	_climb_from = _climber.global_position
	return true


## Where boots land when stepping off the top: {pos} on the roof, or through an open window or onto a balcony from a wall
## ladder. {} when there is only wall.
func _landing(l: Dictionary) -> Dictionary:
	for inward: float in [0.75, 1.05, 0.5]:
		var spot: Vector3 = l.edge - l.out * inward
		if bool(l.wall):
			spot.y = float(l.roof_y)
			var chest := _rail_point(l, 1.0) + Vector3.UP * 1.1
			if not _ray(chest, Vector3(spot.x, chest.y, spot.z), L_TERRAIN | L_SOLID).is_empty():
				continue
		var hit := _ray(spot + Vector3.UP * (1.0 if bool(l.wall) else 2.6), spot - Vector3.UP * 1.2, L_TERRAIN | L_SOLID)
		if hit.is_empty() or (hit.normal as Vector3).y < 0.5:
			continue
		# On a slope the round foot of the capsule touches uphill of its centre, so it has to come down a little higher
		return {"pos": (hit.position as Vector3) + Vector3.UP * (0.03 + 0.28 * (1.0 / (hit.normal as Vector3).y - 1.0))}
	return {}


func _end_climb() -> void:
	_phase = Phase.NONE
	_climb_ladder = {}
	if is_instance_valid(_climber):
		_stop(_climber)
		_climber.set_physics_process(true)
		# The key that stepped off must not also jump, take flight or climb straight back on
		if "_jump_was_pressed" in _climber:
			_climber.set("_jump_was_pressed", true)
		if _climber.get("_keys_prev") is Dictionary:
			(_climber.get("_keys_prev") as Dictionary)["e"] = true
	_climber = null


func _flag(prop: String, fallback: bool) -> bool:
	return bool(_climber.get(prop)) if prop in _climber else fallback


func _face_building(turn_camera: float) -> void:
	var n: Vector3 = _climb_ladder.out
	var yaw := atan2(n.x, n.z)
	if "_body_yaw" in _climber:
		_climber.set("_body_yaw", yaw)
	if turn_camera > 0.0 and "look_yaw" in _climber:
		_climber.set("look_yaw", lerp_angle(float(_climber.get("look_yaw")), yaw, turn_camera))


func _poll_dismount_keys() -> void:
	var down := Input.is_key_pressed(KEY_E) or Input.is_key_pressed(KEY_SPACE) \
		or Input.is_joy_button_pressed(0, JOY_BUTTON_A) or Input.is_joy_button_pressed(0, JOY_BUTTON_X)
	if not down:
		_keys_armed = true
	elif _keys_armed:
		_keys_armed = false
		request_dismount()


static func get_climb_input() -> float:
	var v := 0.0
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP): v += 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN): v -= 1.0
	var stick := Input.get_joy_axis(0, JOY_AXIS_LEFT_Y)
	if absf(stick) > 0.15: v -= stick
	return clampf(v, -1.0, 1.0)


## Hands and boots on real rungs: each limb holds one rung while the body rises, then swings up two.
func _pose_climber() -> void:
	var rig := _climber.get("character") as Node3D if "character" in _climber else null
	if rig == null or not ("joints" in rig):
		return
	var joints: Dictionary = rig.get("joints")
	var l := _climb_ladder
	var up: Vector3 = l.up
	var out: Vector3 = l.out
	var x := up.cross(out).normalized()
	rig.rotation.x = -(PI * 0.5 - CLIMB_ANGLE)
	var s := climb_t * float(l.run)
	var fly_start := float(l.length) - LADDER_NESTED
	for limb: Array in [["Shoulder", "Elbow", "Hand", "L", 1.72, 0.0], ["Shoulder", "Elbow", "Hand", "R", 1.72, 0.35],
			["Hip", "Knee", "Ankle", "L", 0.40, 0.35], ["Hip", "Knee", "Ankle", "R", 0.40, 0.0]]:
		var suffix: String = limb[3]
		var root := joints.get(limb[0] + suffix) as Node3D
		var mid := joints.get(limb[1] + suffix) as Node3D
		var end := joints.get(limb[2] + suffix) as Node3D
		if root == null or mid == null or end == null:
			return
		var leg: bool = limb[0] == "Hip"
		var on_fly := s + float(limb[4]) > fly_start + 1.0
		var first := RUNG_FIRST + float(limb[5]) + (fmod(fly_start, RUNG_PITCH) if on_fly else 0.0)
		var u := (s + float(limb[4]) - first) / (RUNG_PITCH * 2.0)
		var swing := smoothstep(0.55, 1.0, u - floorf(u))
		var along := maxf(first + (floorf(u) + swing) * RUNG_PITCH * 2.0, 0.0)
		if not leg:
			along = minf(along, float(l.length) - 0.06)         # Out of rungs near the top: hold the rail tips
		var side := -1.0 if suffix == "L" else 1.0
		var target: Vector3 = l.base + up * along + x * (side * (0.11 if leg else 0.145)) + out * ((RUNG_Z_FLY if on_fly else 0.0) + 0.05 * sin(PI * swing))
		if leg:
			target += up * 0.12 + out * 0.10                    # Ankle sits above and behind the instep
		else:
			target += out * 0.07 - up * 0.05                    # Wrist sits behind the grip
		var pole := (-out + x * side * 0.25) if leg else (-up + x * side * 0.9 + out * 0.3)
		_bend(root, mid, end, target, pole, leg)


static func _bend(root: Node3D, mid: Node3D, end: Node3D, target: Vector3, pole: Vector3, leg: bool) -> void:
	var r1 := mid.position
	var r2 := end.position
	var l1 := r1.length()
	var l2 := r2.length()
	var o := root.global_position
	var d := target - o
	if d.length() < 0.01 or l1 < 0.01 or l2 < 0.01:
		return
	var n := d.normalized()
	var dist := clampf(d.length(), absf(l1 - l2) + 0.02, (l1 + l2) * 0.998)
	var side := (pole - n * pole.dot(n)).normalized()
	var a := (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
	var joint := n * a + side * sqrt(maxf(0.0, l1 * l1 - a * a))
	var hinge := n.cross(side) if leg else side.cross(n)
	root.global_basis = _limb(joint.normalized(), hinge) * _limb(r1.normalized(), Vector3.RIGHT).transposed()
	mid.global_basis = _limb((n * dist - joint).normalized(), hinge) * _limb(r2.normalized(), Vector3.RIGHT).transposed()


static func _limb(dir: Vector3, hinge: Vector3) -> Basis:
	var y := -dir
	var x := (hinge - y * hinge.dot(y)).normalized()
	return Basis(x, y, x.cross(y))


# =============================================================================
# ROOF VENTILATION
# =============================================================================

## Hand-held rescue saw for player.equip_tool("vent_saw", "RESCUE VENT SAW", grab_vent_saw_mesh()). Origin = rear grip, bar forward.
func grab_vent_saw_mesh() -> Node3D:
	var hold := Node3D.new()
	hold.name = "Vent_Saw"
	var saw := _instance(SAW_GLB)
	hold.add_child(saw)
	var grip := saw.find_child("Chainsaw", true, false) as Node3D
	if grip:
		var p := grip.position
		var n := grip.get_parent() as Node3D
		while n and n != hold:
			p = n.transform * p
			n = n.get_parent() as Node3D
		saw.position -= p
	return hold


## Cuts a 4x4 ft hole in the roof in front of the player. {ok, did, msg, pos, node}
func try_cut_roof_vent(player_pos: Vector3, player_forward: Vector3, equipped_tool_id: String) -> Dictionary:
	var out := {"ok": false, "did": "", "msg": "", "pos": Vector3.ZERO, "node": null}
	if not (equipped_tool_id in VENT_TOOLS):
		out.msg = "Needs the vent saw, an axe or a New York hook"
		return out
	if is_climbing():
		out.msg = "Step onto the roof first"
		return out
	var spot := _find_vent_spot(player_pos, player_forward)
	if not bool(spot.ok):
		out.msg = spot.reason
		return out

	while vents.size() >= MAX_VENTS:
		var old: Dictionary = vents.pop_front()
		if is_instance_valid(old.node):
			(old.node as Node3D).queue_free()
	var pos: Vector3 = spot.pos
	var normal: Vector3 = spot.normal
	var along: Vector3 = spot.along
	along = (along - normal * along.dot(normal)).normalized()
	var root := Node3D.new()
	root.name = "Roof_Vent"
	add_child(root)
	root.global_position = pos
	var hole := _instance(HOLE_GLB)
	root.add_child(hole)
	hole.basis = Basis(along, normal, along.cross(normal))
	hole.position = normal * 0.015

	var fire := _fire_under(pos)
	_dress_hole(hole, fire)
	_burst(root, normal, equipped_tool_id == "vent_saw")
	var vent := {"node": root, "smoke": null, "embers": null, "pos": pos, "normal": normal, "fire": fire}
	vents.append(vent)
	_audio("play_collision_bump", 0.8)
	if fire:
		_start_smoke(vent)
		_release_heat(pos)
	out.merge({"ok": true, "did": "vent_cut", "fire": fire, "pos": pos, "node": root,
		"msg": "ROOF VENTED: heat and smoke lifting out of the attic" if fire else "Roof opened: attic is clear, no fire below"}, true)
	roof_vent_cut.emit(pos, "")
	return out


func _find_vent_spot(player_pos: Vector3, forward: Vector3) -> Dictionary:
	var bad := {"ok": false, "reason": "Stand on a roof to cut a vent"}
	if not is_inside_tree():
		return bad
	if world_data and player_pos.y <= world_data.sample_height(player_pos.x, player_pos.z) + VENT_MIN_HEIGHT:
		return bad
	var f := Vector3(forward.x, 0.0, forward.z)
	f = f.normalized() if f.length() > 0.05 else Vector3.FORWARD
	# Standing on something solid, with open sky overhead: an upstairs bedroom is not a roof
	var mask := L_TERRAIN | L_BUILDING
	if _ray(player_pos + Vector3.UP * 0.6, player_pos + Vector3.DOWN * 1.6, mask).is_empty():
		return bad
	if not _ray(player_pos + Vector3.UP * 1.9, player_pos + Vector3.UP * 16.0, mask).is_empty():
		return bad
	bad.reason = "Too close to the roof edge"
	for ahead: float in [1.30, 1.0, 0.6, 0.0, -0.8]:
		var at := player_pos + f * ahead
		var hit := _ray(at + Vector3.UP * 2.2, at + Vector3.DOWN * 2.2, mask)
		if hit.is_empty() or (hit.normal as Vector3).y < 0.5:
			continue
		var s := {}
		var roof := _roof_of(hit)
		if roof.is_empty():
			s = _flat_surface(hit, f)
		else:
			s = _hip_surface(roof, hit.position)
		if not bool(s.ok):
			continue
		for v in vents:
			if (v.pos as Vector3).distance_to(s.pos) < VENT_SPACING:
				bad.reason = "This section is already vented"
				return bad
		s.reason = ""
		return s
	return bad


func _flat_surface(hit: Dictionary, f: Vector3) -> Dictionary:
	var p: Vector3 = hit.position
	var n: Vector3 = hit.normal
	var x := f.cross(n).normalized()
	var z := x.cross(n)
	for c: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
		var q := p + (x * c.x + z * c.y) * VENT_HALF
		if _ray(q + n * 0.35, q - n * 0.25, L_TERRAIN | L_BUILDING).is_empty():
			return {"ok": false}
	return {"ok": true, "pos": p, "normal": n, "along": x}


## Is the building under this spot of roof burning right now? Judged by the footprint of the fire building and its hottest
## cell, so the house next door stays clean.
func _fire_under(pos: Vector3) -> bool:
	if not is_instance_valid(fire_engine) or not fire_engine.has_method("get_active_compartment_info"):
		return false
	var info: Dictionary = fire_engine.call("get_active_compartment_info")
	if not bool(info.get("active", false)) or bool(info.get("extinguished", false)):
		return false
	var half: Vector2 = info.get("half", Vector2.ZERO)
	var facade: Rect2 = info.get("outer", Rect2())
	if facade.size.x < 0.5 or facade.size.y < 0.5:
		facade = Rect2(-half, half * 2.0)
	var local: Vector3 = (info.get("frame", Transform3D.IDENTITY) as Transform3D).affine_inverse() * pos
	return facade.grow(FIRE_EAVES).has_point(Vector2(local.x, local.z)) and _fire_intensity() > FIRE_MIN_INTENSITY


func _fire_intensity() -> float:
	var hottest := 0.0
	var cells: Variant = fire_engine.get("cells")
	if cells is Array:
		for c: Variant in cells:
			if c is Dictionary:
				hottest = maxf(hottest, float((c as Dictionary).get("intensity", 0.0)))
	return hottest


func _release_heat(pos: Vector3) -> void:
	if fire_engine.has_method("register_roof_ventilation"):
		fire_engine.call("register_roof_ventilation", pos)
		return
	# No dedicated hook yet: lift the smoke layer and take the gas temperature below flashover. Burning fuel still needs water.
	if "_smoke_fill" in fire_engine:
		fire_engine.set("_smoke_fill", float(fire_engine.get("_smoke_fill")) * 0.45)
	if "_bank_down" in fire_engine:
		fire_engine.set("_bank_down", 0.0)
	var cells: Variant = fire_engine.get("cells")
	if cells is Array:
		for c: Variant in cells:
			if c is Dictionary and (c as Dictionary).has("temp_c"):
				c["temp_c"] = lerpf(22.0, float(c["temp_c"]), 0.68)


## While a vent is open over a fire, smoke leaves as fast as it is made. It stops with the fire, and starts if the building
## catches fire after the cut.
func _update_vents(delta: float) -> void:
	_fire_tick += delta
	if _fire_tick < 0.5:
		return
	_fire_tick = 0.0
	var venting := false
	for v in vents:
		if not is_instance_valid(v.node):
			continue
		var fire := _fire_under(v.pos)
		venting = venting or fire
		if fire == bool(v.fire):
			continue
		v.fire = fire
		if fire:
			_start_smoke(v)
			_release_heat(v.pos)
		else:
			for p: Variant in [v.smoke, v.embers]:
				if is_instance_valid(p):
					(p as GPUParticles3D).emitting = false
	if venting and not fire_engine.has_method("register_roof_ventilation") and "_smoke_fill" in fire_engine:
		fire_engine.set("_smoke_fill", minf(float(fire_engine.get("_smoke_fill")), 0.45))


func _start_smoke(v: Dictionary) -> void:
	if is_instance_valid(v.smoke):
		_aim_smoke(v.smoke)
		(v.smoke as GPUParticles3D).emitting = true
		(v.embers as GPUParticles3D).emitting = true
		return
	v.smoke = _smoke_column()
	v.embers = _ember_wisps()
	for p: GPUParticles3D in [v.smoke, v.embers]:
		(v.node as Node3D).add_child(p)
		p.position = (v.normal as Vector3) * 0.10


# =============================================================================
# EFFECTS
# =============================================================================

func _burst(parent: Node3D, normal: Vector3, powered: bool) -> void:
	var dust := _chips(90 if powered else 36, Vector3(0.016, 0.006, 0.024), Color(0.80, 0.62, 0.38), 1.3)
	dust.initial_velocity_min = 2.4 if powered else 1.2
	dust.initial_velocity_max = 6.8 if powered else 3.4
	var chips := _chips(34, Vector3(0.075, 0.008, 0.055), Color(0.16, 0.16, 0.17), 1.7)
	chips.initial_velocity_min = 1.8
	chips.initial_velocity_max = 5.2
	for p: CPUParticles3D in [dust, chips]:
		p.direction = normal
		parent.add_child(p)
		p.position = normal * 0.12
		p.finished.connect(p.queue_free)
		p.emitting = true


func _chips(count: int, size: Vector3, col: Color, life: float) -> CPUParticles3D:
	var p := CPUParticles3D.new()
	var box := BoxMesh.new()
	box.size = size
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = 0.95
	box.material = m
	p.mesh = box
	p.emitting = false
	p.one_shot = true
	p.amount = count
	p.lifetime = life
	p.explosiveness = 0.72
	p.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	p.emission_box_extents = Vector3(0.55, 0.02, 0.55)
	p.spread = 48.0
	p.gravity = Vector3(0.0, -9.8, 0.0)
	p.angular_velocity_min = -540.0
	p.angular_velocity_max = 540.0
	p.angle_max = 360.0
	p.scale_amount_min = 0.5
	p.scale_amount_max = 1.4
	p.layers = VFX_LAYER
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return p


## Pressurised near-black smoke of a working fire.
func _smoke_column() -> GPUParticles3D:
	var p := GPUParticles3D.new()
	p.name = "Vent_Smoke"
	p.amount = 96
	p.lifetime = 5.2
	p.preprocess = 0.6
	p.randomness = 0.25
	p.layers = VFX_LAYER
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	p.visibility_range_end = SMOKE_CULL_M
	p.visibility_range_end_margin = 20.0
	p.visibility_aabb = AABB(Vector3(-12.0, -1.0, -12.0), Vector3(24.0, 34.0, 24.0))
	p.draw_order = GPUParticles3D.DRAW_ORDER_VIEW_DEPTH
	var quad := QuadMesh.new()
	quad.size = Vector2(1.15, 1.15)
	quad.material = _smoke_material()
	p.draw_pass_1 = quad
	p.process_material = ParticleProcessMaterial.new()
	_aim_smoke(p)
	p.emitting = true
	return p


func _ember_wisps() -> GPUParticles3D:
	var p := GPUParticles3D.new()
	p.name = "Vent_Embers"
	p.amount = 22
	p.lifetime = 2.6
	p.randomness = 0.6
	p.layers = VFX_LAYER
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.visibility_range_end = 90.0
	p.visibility_aabb = AABB(Vector3(-6.0, -1.0, -6.0), Vector3(12.0, 20.0, 12.0))
	var quad := QuadMesh.new()
	quad.size = Vector2(0.028, 0.028)
	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.albedo_color = Color(1.0, 0.42, 0.10)
	glow.emission_enabled = true
	glow.emission = Color(1.0, 0.36, 0.06)
	glow.emission_energy_multiplier = 3.0
	glow.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	quad.material = glow
	p.draw_pass_1 = quad
	var m := ParticleProcessMaterial.new()
	m.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	m.emission_box_extents = Vector3(0.45, 0.03, 0.45)
	m.direction = Vector3.UP
	m.spread = 14.0
	m.initial_velocity_min = 3.0
	m.initial_velocity_max = 6.5
	m.gravity = Vector3(0.2, 0.4, 0.0)
	m.turbulence_enabled = true
	m.turbulence_noise_strength = 1.4
	m.scale_min = 0.5
	m.scale_max = 1.3
	p.process_material = m
	p.emitting = true
	return p


func _aim_smoke(p: GPUParticles3D) -> void:
	var m := p.process_material as ParticleProcessMaterial
	m.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	m.emission_box_extents = Vector3(0.48, 0.03, 0.48)
	m.direction = Vector3.UP
	m.spread = 7.0
	m.initial_velocity_min = 6.0
	m.initial_velocity_max = 9.5
	m.damping_min = 1.0
	m.damping_max = 1.7
	var wind := Vector3.ZERO
	if is_instance_valid(fire_engine) and fire_engine.get("_wind") is Vector3:
		wind = fire_engine.get("_wind")
	m.gravity = Vector3(clampf(wind.x, -4.0, 4.0) * 0.30 + 0.20, 0.9, clampf(wind.z, -4.0, 4.0) * 0.30)
	m.angle_min = -180.0
	m.angle_max = 180.0
	m.angular_velocity_min = -28.0
	m.angular_velocity_max = 28.0
	m.scale_min = 0.8
	m.scale_max = 1.35
	var grow := Curve.new()
	grow.max_value = 5.0
	grow.add_point(Vector2(0.0, 0.85))
	grow.add_point(Vector2(0.25, 2.0))
	grow.add_point(Vector2(1.0, 5.0))
	var grow_tex := CurveTexture.new()
	grow_tex.curve = grow
	m.scale_curve = grow_tex
	var g := Gradient.new()
	g.offsets = PackedFloat32Array([0.0, 0.06, 0.45, 1.0])
	g.colors = PackedColorArray([Color(0.10, 0.09, 0.085, 0.0), Color(0.11, 0.10, 0.10, 0.88), Color(0.30, 0.30, 0.31, 0.50), Color(0.66, 0.67, 0.69, 0.0)])
	var ramp := GradientTexture1D.new()
	ramp.gradient = g
	m.color_ramp = ramp


func _smoke_material() -> StandardMaterial3D:
	if _smoke_mat:
		return _smoke_mat
	# Soft lumpy puff: radial falloff broken up by noise
	var n := 96
	var noise := FastNoiseLite.new()
	noise.seed = 9
	noise.frequency = 0.040
	noise.fractal_octaves = 4
	var img := Image.create_empty(n, n, true, Image.FORMAT_RGBA8)
	for y in n:
		for x in n:
			var r := Vector2(x - n * 0.5 + 0.5, y - n * 0.5 + 0.5).length() / (n * 0.5)
			var v := noise.get_noise_2d(x, y) * 0.5 + 0.5
			var shade := 0.72 + 0.28 * v
			img.set_pixel(x, y, Color(shade, shade, shade, smoothstep(1.0, 0.25, r + (0.5 - v) * 0.75) * smoothstep(1.0, 0.82, r)))
	img.generate_mipmaps()
	_smoke_mat = StandardMaterial3D.new()
	_smoke_mat.albedo_texture = ImageTexture.create_from_image(img)
	_smoke_mat.vertex_color_use_as_albedo = true
	_smoke_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_smoke_mat.shading_mode = BaseMaterial3D.SHADING_MODE_PER_VERTEX      # Dark at night, without per-pixel cost
	_smoke_mat.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
	_smoke_mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	_smoke_mat.billboard_keep_scale = true
	_smoke_mat.disable_receive_shadows = true
	_smoke_mat.proximity_fade_enabled = true
	_smoke_mat.proximity_fade_distance = 0.6
	return _smoke_mat


## Over a fire the attic reads as bottomless, so its floor takes no light at all. An unburned attic is bare timber in
## daylight, and the cut edges are clean wood instead of char.
func _dress_hole(hole: Node3D, fire: bool) -> void:
	if _void_mat == null:
		_void_mat = StandardMaterial3D.new()
		_void_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_void_mat.albedo_color = Color(0.004, 0.004, 0.004)
		_attic_mat = StandardMaterial3D.new()
		_attic_mat.albedo_color = Color(0.68, 0.50, 0.28)   # crisp sawn Douglas-fir lumber edge
		_attic_mat.roughness = 0.86
	var unburned_pit := StandardMaterial3D.new()
	unburned_pit.albedo_color = Color(0.032, 0.025, 0.020)  # deep recessed unlit attic interior
	unburned_pit.roughness = 0.96
	for mi in _meshes(hole):
		for i in mi.mesh.get_surface_count():
			var m := mi.mesh.surface_get_material(i)
			if m == null:
				continue
			if m.resource_name.contains("void"):
				mi.set_surface_override_material(i, _void_mat if fire else unburned_pit)
			elif m.resource_name.contains("char") and not fire:
				mi.set_surface_override_material(i, _attic_mat)


# =============================================================================
# FRAME
# =============================================================================

func _process(delta: float) -> void:
	for l in ladders:
		if float(l.anim) < 1.0:
			l.anim = minf(1.0, float(l.anim) + delta / 1.5)
			_pose_raise(l)
	if carrying_ladder:
		if is_instance_valid(player):
			var on_foot := not ("is_god_mode" in player and bool(player.get("is_god_mode")))
			placement = _solve_placement(player.global_position, _player_forward()) if on_foot else {"valid": false, "reason": "Land to place the ladder"}
			_update_carried()
		_update_ghost()
	if is_climbing():
		if not _external_step:
			_step(delta, get_climb_input())
		if is_climbing() and _phase != Phase.STEP_OFF and is_instance_valid(_climber):
			_pose_climber()
	if not vents.is_empty():
		_update_vents(delta)


func _audio(method: String, arg: Variant) -> void:
	if is_instance_valid(audio_mgr) and audio_mgr.has_method(method):
		audio_mgr.call(method, arg)


## Clears ladders, vents and any climb in progress (shift reset).
func reset_all() -> void:
	if is_climbing():
		_end_climb()
	cancel_carry()
	for l in ladders:
		if is_instance_valid(l.node):
			(l.node as Node3D).queue_free()
	for v in vents:
		if is_instance_valid(v.node):
			(v.node as Node3D).queue_free()
	ladders.clear()
	vents.clear()


# =============================================================================
# ASSETS
# =============================================================================

func _instance(path: String) -> Node3D:
	if not _scenes.has(path):
		_scenes[path] = _load_scene(path)
	var ps := _scenes[path] as PackedScene
	if ps:
		return ps.instantiate() as Node3D
	return Node3D.new()


func _load_scene(path: String) -> PackedScene:
	if ResourceLoader.exists(path):
		return load(path) as PackedScene
	if FileAccess.file_exists(path):                             # On disk but not imported yet
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(path, st) == OK:
			var n := doc.generate_scene(st)
			if n:
				for c in n.find_children("*", "", true, false):
					c.owner = n
				var ps := PackedScene.new()
				ps.pack(n)
				n.free()
				return ps
	push_warning("LaddersAndVentilation: %s is missing" % path)
	return null


static func _meshes(node: Node) -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	if node is MeshInstance3D:
		out.append(node)
	for c in node.find_children("*", "MeshInstance3D", true, false):
		out.append(c as MeshInstance3D)
	return out
