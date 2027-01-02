class_name FirefighterCharacterAAA
extends Node3D
## V12 AAA PROCEDURAL FIREFIGHTER RIG - drives hero_firefighter_pfr.glb (scripts/build_v12_hero_firefighter_aaa.py)
##
##   - No baked clips: every pose is solved per frame from a handful of spring-damped weights.
##   - Legs: two-bone IK on planted feet (stance foot travels at exactly ground speed), heel strike and toe-off. Heel and toe
##     are probed separately, so a sole lies flat on a slope, rests whole on a curb or tread, and swings up to the next step.
##   - Arms: counter-swing FK that cross-fades into two-bone IK, so BOTH gloves stay on the tool through every swing.
##     Shoulders, elbows and the tool itself are under-damped: they trail, overshoot and settle.
##   - Breathing deepens and quickens with exertion; the head leads turns and settles on the camera's line of sight.
##   - Skin scatters light, eyes are wet and blink. swap_custom_head() puts another sculpted face on the Head joint.
##   - Faces -Z, feet on Y = 0. All positions below are metres in this node's local space.
##
## Usage:
##   var ff := FirefighterCharacterAAA.new(); add_child(ff)
##   ff.attach_tool_visual("fire_axe", axe_node)     # null = use the built-in visual for that tool
##   ff.update_animation(delta, vel_local, grounded, crouching, god_mode, superman_frac, look_pitch, "fire_axe", aiming)
##   ff.trigger_tool_action("fire_axe")              # -> tool_hit_apex("fire_axe") at the moment of impact
##
## Tool visual convention: long axis +Y, butt at the bottom, working end up, blade on -X (as the pfr_*.glb tools are built).
## Visuals authored along -Z or +X are detected from their bounds and stood up automatically.

signal tool_hit_apex(tool_id: String)
signal tool_action_finished(tool_id: String)
signal footstep(is_left: bool, intensity: float)

const GLB_PATH := "res://assets_v4/hero_firefighter_pfr.glb"
const CARRY_PROP := "carry_prop"
const HOSELINE := "hoseline"

## Foot probes, in the foot's own frame: ball of the boot and heel. Anything further than this from the body's floor height
## is not footing (a table edge, a loading dock drop). A stride may span two or three treads; someone standing still may not.
const PROBE_TOE := Vector3(0, 0, -0.206)
const PROBE_HEEL := Vector3(0, 0, 0.104)
const PROBE_EDGES: Array[Vector3] = [Vector3(-0.052, 0, -0.15), Vector3(0.052, 0, -0.15), Vector3(-0.040, 0, 0.075), Vector3(0.040, 0, 0.075)]
const NUDGE_BACK := 0.075                             ## a resting boot that only just overlaps a curb butts up against it instead
## Measured off the boot meshes (turnout and station boot alike): the sole is flat at y = 0.000 and these are its two ends.
const SOLE_TOE := Vector3(0, 0, -0.197)
const SOLE_HEEL := Vector3(0, 0, 0.097)
const SURFACE_SLACK := 0.42                           ## the drawn ground may lie this far from the collider under it
const STAND_REACH := 0.36
const STRIDE_REACH := 0.54
const MAX_SOLE_TILT := 0.56
const EDGE_SOLE_TILT := 0.14                          ## on treads and curbs the sole stays this close to level
## On a flight of stairs the next landing is further up or down than a single stride on a curb ever is.
const CLIMB_REACH := 0.95
const CLIMB_STRIDE := 0.70                            ## and this much of it may be under the boot that is already up there
const CLIMB_RATE := 0.45                              ## m/s of rise that counts as climbing in earnest
const CLIMB_LEAD := 0.30                              ## a rising boot looks this far ahead of its ankle for the next nosing
const CLIMB_LIFT := 0.06                              ## most extra knee lift over a riser
const VICTIM_SEAT := Vector3(0.0, 0.09, 0.03)         ## from the right shoulder joint to where a carried person rests
## Right glove of a shoulder carry, from the victim anchor: round the outside of the thighs and onto the far one.
const VICTIM_GRIP := Vector3(0.0, -0.36, -0.30)
const MAX_SPINE_BANK := 0.122                         ## 7 degrees

## Rest joints (parent, position in character space) - only used to build the fallback mannequin.
const REST := {
	"Pelvis": ["Root", Vector3(0, 0.94, 0)], "Spine": ["Pelvis", Vector3(0, 1.06, 0)], "Chest": ["Spine", Vector3(0, 1.23, 0)],
	"SCBA_Pack": ["Chest", Vector3(0, 1.26, 0.15)], "Neck": ["Chest", Vector3(0, 1.49, 0.012)], "Head": ["Neck", Vector3(0, 1.572, 0.004)],
	"Helmet": ["Head", Vector3(0, 1.742, 0.002)],
	"HipR": ["Pelvis", Vector3(0.10, 0.90, 0)], "ThighR": ["HipR", Vector3(0.10, 0.90, 0)], "KneeR": ["ThighR", Vector3(0.104, 0.495, -0.004)],
	"ShinR": ["KneeR", Vector3(0.104, 0.495, -0.004)], "AnkleR": ["ShinR", Vector3(0.108, 0.11, 0.004)], "BootR": ["AnkleR", Vector3(0.108, 0.11, 0.004)],
	"ShoulderR": ["Chest", Vector3(0.212, 1.412, 0.006)], "UpperArmR": ["ShoulderR", Vector3(0.212, 1.412, 0.006)],
	"ElbowR": ["UpperArmR", Vector3(0.232, 1.14, 0.006)], "ForearmR": ["ElbowR", Vector3(0.232, 1.14, 0.006)],
	"HandR": ["ForearmR", Vector3(0.234, 0.872, -0.002)], "ToolSocketR": ["HandR", Vector3(0.210, 0.786, -0.004)],
}

## Two-handed holds. p = right grip relative to the chest joint, dir = toward the tool's business end,
## gr / gl = right / left grip distance from the butt (fraction of tool length), torso = pitch/yaw/roll in degrees.
const HOLDS := {
	"fire_axe": {
		"carry": {"p": Vector3(0.20, -0.21, -0.25), "dir": Vector3(-0.60, 0.70, -0.38), "gr": 0.24, "gl": 0.64, "torso": Vector3.ZERO},
		"ready": {"p": Vector3(0.25, 0.06, -0.24), "dir": Vector3(0.16, 0.92, 0.34), "gr": 0.52, "gl": 0.15, "torso": Vector3(-3, -16, 0)},
	},
	"halligan": {
		"carry": {"p": Vector3(0.20, -0.21, -0.25), "dir": Vector3(-0.60, 0.70, -0.38), "gr": 0.20, "gl": 0.66, "torso": Vector3.ZERO},
		"ready": {"p": Vector3(0.23, -0.10, -0.16), "dir": Vector3(-0.28, 0.16, -0.95), "gr": 0.18, "gl": 0.56, "torso": Vector3(-6, -14, 0)},
	},
	"pike_pole": {
		"carry": {"p": Vector3(0.23, -0.22, -0.25), "dir": Vector3(-0.34, 0.90, -0.27), "gr": 0.34, "gl": 0.55, "torso": Vector3.ZERO},
		"ready": {"p": Vector3(0.15, -0.06, -0.30), "dir": Vector3(-0.04, 0.98, -0.18), "gr": 0.26, "gl": 0.44, "torso": Vector3(2, -8, 0)},
	},
	"hoseline": {
		"carry": {"p": Vector3(0.20, -0.25, -0.17), "dir": Vector3(-0.16, -0.10, -0.98), "gr": 0.22, "gl": 0.80, "torso": Vector3(-3, -8, 0)},
		"ready": {"p": Vector3(0.20, -0.20, -0.16), "dir": Vector3(-0.10, 0.0, -1.0), "gr": 0.22, "gl": 0.80, "torso": Vector3(-13, -20, 0)},
	},
}

## Action clips. Each key: [time, right grip, dir, gr, gl, torso deg, pelvis drop, lunge, ease]. "apex" fires tool_hit_apex.
## ease: 0 smooth in/out, 1 accelerate into the key (strikes), 2 decelerate into it, 3 constant speed (carries a strike on).
## Every swing coils, strikes, drives past the contact point and rebounds before it returns to the hold.
const ACTIONS := {
	"pike_pole": {"length": 1.36, "apex": 0.56, "keys": [
		[0.27, Vector3(0.12, -0.06, -0.31), Vector3(-0.02, 1.0, -0.11), 0.26, 0.42, Vector3(0, -7, 0), 0.09, 0.01, 2],
		[0.43, Vector3(0.11, 0.24, -0.29), Vector3(-0.01, 1.0, -0.06), 0.26, 0.41, Vector3(9, 2, 0), -0.03, -0.03, 1],
		[0.55, Vector3(0.11, 0.22, -0.28), Vector3(-0.01, 1.0, -0.03), 0.26, 0.41, Vector3(8, 2, 0), -0.02, -0.02, 0],
		[0.72, Vector3(0.13, -0.22, -0.27), Vector3(0.00, 1.0, -0.13), 0.26, 0.42, Vector3(-19, -8, 0), 0.16, 0.05, 1],
		[0.80, Vector3(0.13, -0.27, -0.27), Vector3(0.01, 1.0, -0.15), 0.26, 0.42, Vector3(-23, -9, 0), 0.19, 0.06, 2],
		[0.95, Vector3(0.13, -0.19, -0.28), Vector3(-0.03, 1.0, -0.14), 0.26, 0.42, Vector3(-15, -6, 0), 0.13, 0.04, 0]]},
	"fire_axe": {"length": 1.00, "apex": 0.50, "keys": [
		[0.28, Vector3(0.27, 0.21, -0.10), Vector3(0.34, 0.66, 0.66), 0.56, 0.13, Vector3(6, -36, -5), 0.02, 0.05, 2],
		[0.35, Vector3(0.27, 0.22, -0.09), Vector3(0.36, 0.60, 0.72), 0.56, 0.13, Vector3(8, -40, -6), 0.00, 0.06, 0],
		[0.44, Vector3(0.20, 0.26, -0.39), Vector3(0.14, 0.86, -0.48), 0.42, 0.13, Vector3(-4, -4, 0), 0.05, -0.05, 1],
		[0.50, Vector3(0.05, -0.02, -0.46), Vector3(-0.18, -0.02, -0.98), 0.33, 0.12, Vector3(-19, 20, 5), 0.11, -0.11, 3],
		[0.60, Vector3(-0.06, -0.28, -0.35), Vector3(-0.40, -0.66, -0.64), 0.31, 0.12, Vector3(-29, 32, 7), 0.16, -0.13, 2],
		[0.71, Vector3(-0.03, -0.22, -0.37), Vector3(-0.35, -0.54, -0.76), 0.31, 0.12, Vector3(-24, 27, 6), 0.13, -0.11, 0]]},
	"halligan": {"length": 1.20, "apex": 0.40, "keys": [
		[0.25, Vector3(0.25, -0.08, 0.00), Vector3(-0.24, 0.08, -0.97), 0.18, 0.56, Vector3(-1, -33, 0), 0.05, 0.10, 2],
		[0.40, Vector3(0.15, -0.05, -0.29), Vector3(-0.14, 0.05, -0.99), 0.18, 0.50, Vector3(-16, 12, 0), 0.11, -0.17, 1],
		[0.47, Vector3(0.15, -0.06, -0.31), Vector3(-0.14, 0.03, -0.99), 0.18, 0.50, Vector3(-19, 15, 0), 0.13, -0.19, 2],
		[0.56, Vector3(0.15, -0.05, -0.28), Vector3(-0.16, 0.05, -0.99), 0.18, 0.50, Vector3(-15, 10, 0), 0.11, -0.16, 0],
		[0.74, Vector3(0.28, 0.04, -0.20), Vector3(-0.52, -0.20, -0.83), 0.18, 0.52, Vector3(-9, -20, -7), 0.13, -0.10, 1],
		[0.81, Vector3(0.29, 0.05, -0.19), Vector3(-0.58, -0.24, -0.78), 0.18, 0.52, Vector3(-8, -24, -8), 0.14, -0.09, 2],
		[0.93, Vector3(0.28, 0.03, -0.20), Vector3(-0.50, -0.18, -0.84), 0.18, 0.52, Vector3(-9, -18, -6), 0.12, -0.09, 0]]},
	"carry_prop": {"length": 0.62, "apex": 0.24, "keys": [   # Two-handed chest throw
		[0.13, Vector3(0.0, 0.02, 0.10), Vector3.UP, 0.0, 0.0, Vector3(6, 0, 0), 0.06, 0.05, 2],
		[0.25, Vector3(0.0, 0.20, -0.22), Vector3.UP, 0.0, 0.0, Vector3(-16, 0, 0), 0.02, -0.12, 1],
		[0.36, Vector3(0.0, 0.16, -0.20), Vector3.UP, 0.0, 0.0, Vector3(-14, 0, 0), 0.03, -0.10, 2]]},
}
## Tools that share another tool's holds and clips. Anything else unknown is carried one-handed at the side.
const SAME_AS := {"flathead_axe": "fire_axe"}
const SIDE_CARRY := Vector3(0.285, -0.50, -0.05)
const TOOL_LENGTHS := {"fire_axe": 0.90, "halligan": 0.76, "pike_pole": 1.83, "hoseline": 0.42}
const TOOL_GLBS := {"fire_axe": "res://assets_v4/pfr_fire_axe.glb", "halligan": "res://assets_v4/pfr_halligan_bar.glb", "pike_pole": "res://assets_v4/pfr_pike_pole.glb",
	"flathead_axe": "res://assets_v4/pfr_fire_axe_flathead.glb", "extinguisher": "res://assets_v4/fire_extinguisher.glb", "traffic_cone": "res://assets_v4/traffic_cone_orange.glb"}

# --- Public joint nodes -----------------------------------------------------------------------------------------------
var joints: Dictionary = {}          ## name -> Node3D for every node in the rig
var Pelvis: Node3D
var Spine: Node3D
var Chest: Node3D
var Neck: Node3D
var Head: Node3D
var Helmet: Node3D
var SCBA_Pack: Node3D
var ShoulderL: Node3D
var ShoulderR: Node3D
var ElbowL: Node3D
var ElbowR: Node3D
var HandL: Node3D
var HandR: Node3D
var ToolSocketL: Node3D
var ToolSocketR: Node3D
var HipL: Node3D
var HipR: Node3D
var KneeL: Node3D
var KneeR: Node3D
var AnkleL: Node3D
var AnkleR: Node3D

# --- Public state -----------------------------------------------------------------------------------------------------
var using_fallback: bool = false     ## true when the GLB could not be loaded
var head_yaw: float = 0.0            ## camera yaw relative to the body, for head tracking
## World point the eyes go to instead of head_yaw / look_pitch. INF = none. Ignored while it is behind the shoulders.
var look_target_world: Vector3 = Vector3.INF
var gaze_bias: Vector2 = Vector2.ZERO   ## (yaw, pitch) in radians, added to wherever the head is looking
var is_spraying: bool = false        ## adds nozzle reaction to the hoseline stance
var nozzle_reaction_01: float = 0.0  ## 0..1 live nozzle reaction force (scales braced posture & micro-recoil)
var heart_rate_bpm: float = 68.0     ## 68..188 BPM live heart rate (syncs subtle chest breathing cadence & depth)
var coughing: bool = false           ## smoke irritation / COHb coughing chest shudder & faster defensive blinks
var thermal_stress_01: float = 0.0   ## 0..1 heat load (subtle blink & breathing responsiveness)
## Physics layers probed for slope / stair footing (0 disables). 1: terrain, hero stairs and floors. 2: roofs and walk-in buildings.
var foot_ground_mask: int = 1 | 2
var foot_ground_exclude: Array[RID] = []
## Optional: (ray hit: Dictionary) -> [height, normal] of the ground that is drawn there, or [] to take the collider as it is.
## Sidewalks and streets are meshes without collision, up to 0.36 m above the terrain collider the capsule stands on.
var ground_refiner: Callable = Callable()
var limp: float = 0.0                ## 0 = in control, 1 = knocked down or unconscious. The owner tips the whole node over.
var limp_supine: bool = false        ## lying on the SCBA pack (true) or face down (false)
var limp_flail: float = 0.0          ## limbs thrown about while still in the air
var attached_tool_id: String = ""
var carrying_victim: bool = false    ## read-only, use set_carrying_victim()
var sliding: bool = false            ## sprint-to-crouch slide: low, leading leg out, torso back

# --- Solver state -----------------------------------------------------------------------------------------------------
var _rest: Dictionary = {}
var _model: Node3D
var _tool_mount: Node3D
var _tool_node: Node3D
var _tool_len: float = 1.0
var _tool_flip: bool = false
var _one_hand: bool = false
var _side_grip: float = 0.5                           # one-handed tools: grip height above the tool's base
var _led_mat: StandardMaterial3D
var _t: float = 0.0
var _phase: float = 0.0
var _vel: Vector3 = Vector3.ZERO
var _prev_yaw: float = INF
var _yaw_rate: float = 0.0
var _was_grounded: bool = true
var _fall_speed: float = 0.0
var _land := Spring.new()
var _move_w := Spring.new()
var _crouch_w := Spring.new()
var _fly_w := Spring.new()
var _super_w := Spring.new()
var _air_w := Spring.new()
var _arm_w := Spring.new()
var _stance_w := Spring.new()
var _slide_w := Spring.new()
var _victim_w := Spring.new()
var _shoulder_w := Spring.new()
var _bank_sp := Spring.new()
var _chest_xf: Transform3D = Transform3D(Basis.IDENTITY, Vector3(0, 1.23, 0))   # character space
var _foot_off: PackedFloat32Array = [0.0, 0.0]        # sole height above this node's origin
var _foot_want: PackedFloat32Array = [INF, INF]       # footing height last frame, world space
var _foot_lag: PackedFloat32Array = [0.0, 0.0]        # what is left of the last jump in footing height
var _foot_n: PackedVector3Array = [Vector3.UP, Vector3.UP]   # ground normal under each sole, character space
var _foot_edge: PackedFloat32Array = [0.0, 0.0]       # 1 while that sole bridges a tread or curb edge
var _climb_rate: float = 0.0                          # smoothed rise of the body, m/s
var _climb: float = 0.0                               # 1 while going up stairs or a steep slope
var _stair_descend: float = 0.0                       # 1 while descending stairs or curbs
var _knee_pole: Array[Vector3] = [Vector3(-0.1, 0.0, -1.0), Vector3(0.1, 0.0, -1.0)]
var _crouch_hose_w := Spring.new()                    # 1 while low-crawling / advancing a hoseline under smoke
var _ext_exert: float = -1.0                          # >= 0 when externally driven by PlayerController physiology
var _prev_head_yaw_face: float = 0.0
var _head_shift_accum: float = 0.0
var _cough_phase: float = 0.0
var _foot_from: PackedVector3Array = [Vector3.INF, Vector3.INF]     # where each boot last stood, world space
var _feet: Array[Dictionary] = [{}, {}]               # this frame's foot plan
var _ray: PhysicsRayQueryParameters3D
var _pelvis_off := Spring.new()
var _give: float = 0.0                            # knees giving under a carried person, metres
var _sag: float = 0.0                                 # extra hip drop so a loaded leg can reach its boot
var _prev_y: float = INF
var _look_yaw := Spring.new()
var _look_pitch := Spring.new()
var _gaze_w := Spring.new()                           # 0 head_yaw / look_pitch .. 1 look_target_world
var _gaze_at: Vector2 = Vector2.ZERO                  # (yaw, pitch) toward the last look target, character space
var _dart: Vector2 = Vector2.ZERO                     # small involuntary shifts of attention
var _dart_t: float = 0.0
var _lids: MeshInstance3D                             # both upper lids on one hinge through the eyeballs, drawn only in a blink
var _blink_t: float = -1.0                            # seconds into a blink, < 0 between two
var _blink_wait: float = 1.5
var _custom_head: Node3D
var _custom_straps: Array[Node3D] = []
var _strap_hidden: bool = false
var _head_mesh_own: Mesh                              # the rig's own face while a custom head is worn
var _exert: float = 0.0                               # 0 rested .. 1 winded
var _breath_ph: float = 0.0
var _sh_lag: Array[Wobble] = [Wobble.new(), Wobble.new()]
var _el_lag: Array[Wobble] = [Wobble.new(), Wobble.new()]
var _ab_lag: Array[Wobble] = [Wobble.new(), Wobble.new()]
var _pole_lag: Array[Wobble3] = [Wobble3.new(), Wobble3.new()]
var _grip_prev: PackedVector3Array = [Vector3.INF, Vector3.INF]
var _heft := Wobble3.new()                            # weight of whatever is in the hands
var _primed: bool = false
var _hold_mode: int = 0                               # 0 empty, 1 two-handed tool, 2 cradled object, 3 one-handed
var _hold_blend: float = 0.0
var _hold_from: Array[Quaternion] = []
var _rigid_coat: bool = false                         # torso mesh is one piece from belt to collar
var _mask_key: int = -1                               # SCBA blend shape that takes the stowed facepiece off the harness
var _mask_w: float = 0.0
var _mask_node: Node3D
var _step_armed: Array[bool] = [true, true]
var _pose: Dictionary = _blank_pose()
var _pose_from: Dictionary = _blank_pose()
var _action: String = ""
var _action_t: float = 0.0
var _apex_done: bool = false
var _carry_half: Vector3 = Vector3(0.18, 0.18, 0.18)
var _fp_view: bool = false
var _fp_w: float = 0.0
var _tool_xf: Transform3D = Transform3D.IDENTITY      # butt-origin tool frame, character space
var _frame: Transform3D = Transform3D.IDENTITY        # chest-anchored frame the arm targets live in
## V15F Roof sounding overlay & PASS strobe - additive on top of the gait & tool solvers.
const SOUND_CYCLE := 0.38
var _sound_t: float = 0.0                             # counts DOWN from SOUND_CYCLE to 0 during a sounding thrust
var _sound_strength: float = 1.0
var _pass_mode: int = -1                              # -1 = untouched (legacy heartbeat); 0 OFF / 1 ARMED / 2 PRE / 3 FULL
var _pass_color: Color = Color(0.25, 1.0, 0.35)
var _pass_base_energy: float = 1.8
var _pass_light: OmniLight3D

## V16 Phase 4C: Authentic PF&R 8-fold 100-ft accordion / minute-man shoulder hose pack
const SHOULDER_HOSE_FOLDS := 8
const SHOULDER_HOSE_BASE := Vector3(0.218, 0.205, 0.015)   # atop right shoulder relative to Chest
const SHOULDER_FOLD_LEN := 0.54
const SHOULDER_FOLD_W := 0.072
const SHOULDER_FOLD_H := 0.017
const SHOULDER_FOLD_PITCH := 0.0185
var _shoulder_hose_mount: Node3D
var _shoulder_hose_pack: Node3D
var _shoulder_fold_nodes: Array[Node3D] = []
var _shoulder_bight_nodes: Array[Node3D] = []
var _shoulder_coupling_node: Node3D
var _shoulder_nozzle_node: Node3D
var _shoulder_exit_marker: Node3D
var _shoulder_hose_mat: StandardMaterial3D
var _shoulder_stripe_mat: StandardMaterial3D
var _shoulder_hose_active: bool = false
var _shoulder_hose_ratio: float = 0.0
var _shoulder_hose_folds: int = 0
var _shoulder_hose_color: Color = Color(0.88, 0.72, 0.14)
var _shoulder_jolt: float = 0.0


class Spring:
	## Critically damped, frame-rate independent.
	var x: float = 0.0
	var v: float = 0.0
	func to(target: float, omega: float, dt: float) -> float:
		var e := exp(-omega * dt)
		var d := x - target
		var k := (v + omega * d) * dt
		v = (v - omega * k) * e
		x = target + (d + k) * e
		return x


class Wobble:
	## Under-damped follower: lags, overshoots and settles. Sub-stepped so a slow frame cannot blow it up.
	var x: float = 0.0
	var v: float = 0.0
	func to(target: float, omega: float, zeta: float, dt: float) -> float:
		var n := ceili(dt * 120.0)
		var h := dt / n
		for _i in n:
			v += (omega * omega * (target - x) - 2.0 * zeta * omega * v) * h
			x += v * h
		return x


class Wobble3:
	var x: Vector3 = Vector3.ZERO
	var v: Vector3 = Vector3.ZERO
	func to(target: Vector3, omega: float, zeta: float, dt: float) -> Vector3:
		var n := ceili(dt * 120.0)
		var h := dt / n
		for _i in n:
			v += (omega * omega * (target - x) - 2.0 * zeta * omega * v) * h
			x += v * h
		return x


func _init() -> void:
	name = "FirefighterCharacterAAA"


func _ready() -> void:
	if _model == null:
		_load_model()


# =============================================================================
# RIG LOADING
# =============================================================================

func _load_model() -> void:
	if ResourceLoader.exists(GLB_PATH):
		var ps := load(GLB_PATH) as PackedScene
		if ps:
			_model = ps.instantiate() as Node3D
	if _model == null and FileAccess.file_exists(GLB_PATH):      # Present on disk but not imported yet
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		if doc.append_from_file(GLB_PATH, st) == OK:
			_model = doc.generate_scene(st) as Node3D
	if _model and _model.find_child("ToolSocketR", true, false) == null:
		_model.free()
		_model = null
	if _model == null:
		push_warning("FirefighterCharacterAAA: %s unavailable, using the fallback mannequin" % GLB_PATH)
		using_fallback = true
		_model = _build_fallback()
	add_child(_model)

	for n in _model.find_children("*", "Node3D", true, false):
		joints[String(n.name)] = n
		_rest[String(n.name)] = (n as Node3D).position
	Pelvis = joints["Pelvis"]; Spine = joints["Spine"]; Chest = joints["Chest"]
	Neck = joints["Neck"]; Head = joints["Head"]; Helmet = joints["Helmet"]; SCBA_Pack = joints["SCBA_Pack"]
	ShoulderL = joints["ShoulderL"]; ShoulderR = joints["ShoulderR"]; ElbowL = joints["ElbowL"]; ElbowR = joints["ElbowR"]
	HandL = joints["HandL"]; HandR = joints["HandR"]; ToolSocketL = joints["ToolSocketL"]; ToolSocketR = joints["ToolSocketR"]
	HipL = joints["HipL"]; HipR = joints["HipR"]; KneeL = joints["KneeL"]; KneeR = joints["KneeR"]
	AnkleL = joints["AnkleL"]; AnkleR = joints["AnkleR"]

	_tool_mount = Node3D.new()
	_tool_mount.name = "ToolMount"
	ToolSocketR.add_child(_tool_mount)
	# The PASS lamp and gauge glow are painted into the pack's emission map; older GLBs had a separate lamp mesh
	for key: String in ["PASS_LED", "SCBA_Pack"]:
		var mi := joints[key] as MeshInstance3D if joints.has(key) else null
		if _led_mat or mi == null or mi.mesh == null:
			continue
		for i in mi.mesh.get_surface_count():
			var m := mi.mesh.surface_get_material(i) as StandardMaterial3D
			if m and m.emission_enabled:
				_led_mat = m.duplicate() as StandardMaterial3D
				mi.set_surface_override_material(i, _led_mat)
				break
	var pack := SCBA_Pack as MeshInstance3D
	if pack:
		_mask_key = pack.find_blend_shape_by_name(&"mask_on_face")
	_rigid_coat = Chest is MeshInstance3D and not Spine is MeshInstance3D
	if not using_fallback:
		polish_human_materials(_model)
		_fit_eyelids(Head)
	_blink_wait = randf_range(0.4, 4.0)                           # A crew never blinks in step


func _build_fallback() -> Node3D:
	var root := Node3D.new()
	root.name = "Root"
	var made := {"Root": root}
	var pos := {"Root": Vector3.ZERO}
	var coat := StandardMaterial3D.new()
	coat.albedo_color = Color(0.62, 0.47, 0.27)
	coat.roughness = 0.9
	var dark := StandardMaterial3D.new()
	dark.albedo_color = Color(0.05, 0.05, 0.055)
	for key: String in REST:
		for side: String in (["R", "L"] if key.ends_with("R") else [""]):
			var nm := key.trim_suffix("R") + side if side != "" else key
			var par: String = REST[key][0]
			if side != "" and par.ends_with("R"):
				par = par.trim_suffix("R") + side
			var p: Vector3 = REST[key][1]
			if side == "L":
				p.x = -p.x
			var n := Node3D.new()
			n.name = nm
			made[par].add_child(n)
			n.position = p - pos[par]
			made[nm] = n
			pos[nm] = p
	for s in ["L", "R"]:
		_fallback_limb(made["Thigh" + s], made["Knee" + s].position, 0.095, coat)
		_fallback_limb(made["Shin" + s], made["Ankle" + s].position, 0.085, coat)
		_fallback_limb(made["UpperArm" + s], made["Elbow" + s].position, 0.07, coat)
		_fallback_limb(made["Forearm" + s], made["Hand" + s].position, 0.06, coat)
		_fallback_limb(made["Hand" + s], Vector3(0, -0.09, 0), 0.045, dark)
		_fallback_limb(made["Boot" + s], Vector3(0, -0.055, -0.12), 0.055, dark)
		made["ToolSocket" + s].rotation.x = -PI * 0.5
	_fallback_limb(made["Pelvis"], Vector3(0, 0.12, 0), 0.17, coat)
	_fallback_limb(made["Spine"], Vector3(0, 0.17, 0), 0.17, coat)
	_fallback_limb(made["Chest"], Vector3(0, 0.20, 0), 0.19, coat)
	_fallback_limb(made["Head"], Vector3(0, 0.12, 0), 0.095, coat)
	_fallback_limb(made["Helmet"], Vector3(0, 0.02, 0), 0.125, dark)
	_fallback_limb(made["SCBA_Pack"], Vector3(0, 0.05, 0.10), 0.085, dark)
	return root


func _fallback_limb(parent: Node3D, to: Vector3, r: float, mat: Material) -> void:
	var mi := MeshInstance3D.new()
	var cap := CapsuleMesh.new()
	cap.radius = r
	cap.height = to.length() + r * 2.0
	mi.mesh = cap
	mi.material_override = mat
	mi.position = to * 0.5
	mi.basis = Basis(Quaternion(Vector3.UP, to.normalized()) if absf(to.normalized().y + 1.0) > 0.001 else Quaternion(Vector3.RIGHT, PI))
	parent.add_child(mi)


# =============================================================================
# FACE: SKIN, EYES, HAIR, INTERCHANGEABLE HEADS
# =============================================================================

## Light response of every FF_Skin*, FF_Eye* and FF_Hair* surface at or below `node`. Call it on anything newly attached.
func polish_human_materials(node: Node) -> void:
	_polish_human_materials(node)


## Works on the material itself, not on a copy per rig: the values are the same for everyone, and turnout_donning_controller
## swaps the Head mesh for one with fewer surfaces, which would slide per-surface overrides onto the wrong surface.
## Calling it twice changes nothing.
func _polish_human_materials(root: Node) -> void:
	if root == null:
		return
	var mi := root as MeshInstance3D
	if mi and mi.mesh:
		for i in mi.mesh.get_surface_count():
			_polish_material(mi.mesh.surface_get_material(i) as BaseMaterial3D)
			_polish_material(mi.get_surface_override_material(i) as BaseMaterial3D)
	for c in root.get_children():
		_polish_human_materials(c)


static func _polish_material(mat: BaseMaterial3D) -> void:
	if mat == null:
		return
	var nm := mat.resource_name
	if nm.begins_with("FF_Skin"):
		# Note: subsurf_scatter_skin_mode triggers multi-minute Metal 4.0 uber-shader stalls on Apple M2;
		# rely on 2048px chromatic vascular zones + pore normal/ORM + calibrated warm dermal roughness instead.
		mat.subsurf_scatter_enabled = false
		# The painted map knows the shiny T-zone from the dry cheek, so it is taken at full value
		mat.roughness = 1.0 if mat.roughness_texture else clampf(mat.roughness, 0.42, 0.56)
		mat.metallic = 0.0
		mat.metallic_specular = 0.42
	elif nm.begins_with("FF_Eye"):
		mat.clearcoat_enabled = true
		mat.clearcoat = 1.0
		mat.clearcoat_roughness = 0.04
		mat.roughness_texture = null                              # A map would multiply the value below
		mat.roughness = 0.06
		mat.metallic = 0.0
		mat.metallic_specular = 0.85
	elif nm.begins_with("FF_Hair"):
		mat.roughness_texture = null
		mat.roughness = 0.54
		mat.metallic = 0.0
		mat.metallic_specular = 0.30


## Wear `head_scene_node` (authored around the Head joint) instead of the rig's own face. Helmet, facepiece and everything else
## that hangs on Head stays. Any head worn before is freed; null puts the rig's own face back. Takes ownership of the node and
## returns true, or returns false and leaves it alone on the fallback mannequin.
func swap_custom_head(head_scene_node: Node3D, hide_chinstrap: bool = false) -> bool:
	if _model == null:
		_load_model()
	var face := Head as MeshInstance3D
	if using_fallback or face == null:
		return false
	if is_instance_valid(_custom_head) and _custom_head != head_scene_node:
		_custom_head.queue_free()
	_custom_head = head_scene_node
	_custom_straps.clear()
	_strap_hidden = hide_chinstrap
	if head_scene_node == null:
		if _head_mesh_own:
			face.mesh = _head_mesh_own
			_head_mesh_own = null
		_fit_eyelids(Head)
		return true
	if face.mesh:
		_head_mesh_own = face.mesh
		face.mesh = null
	if head_scene_node.get_parent():
		head_scene_node.get_parent().remove_child(head_scene_node)
	Head.add_child(head_scene_node)
	head_scene_node.transform = Transform3D.IDENTITY
	for n in head_scene_node.find_children("Chinstrap*", "Node3D", true, false):
		_custom_straps.append(n as Node3D)
	_sync_chinstrap()
	polish_human_materials(head_scene_node)
	_fit_eyelids(head_scene_node)
	return true


func has_custom_head() -> bool:
	return is_instance_valid(_custom_head)


## Chin strap of a custom head, for changes between turnouts and a uniform without a helmet. It also goes wherever the helmet goes.
func set_chinstrap_visible(on: bool) -> void:
	_strap_hidden = not on
	_sync_chinstrap()


func _sync_chinstrap() -> void:
	for strap in _custom_straps:
		if is_instance_valid(strap):
			strap.visible = Helmet.visible and not _strap_hidden


## Syncs live physiological telemetry (heart rate 68..188 BPM, exertion, coughing, thermal stress) to breathing & blinks.
func set_physiological_state(hr_bpm: float, exertion_01: float = -1.0, is_coughing: bool = false, heat_stress: float = 0.0) -> void:
	heart_rate_bpm = clampf(hr_bpm, 55.0, 210.0)
	_ext_exert = clampf(exertion_01, 0.0, 1.0) if exertion_01 >= 0.0 else -1.0
	coughing = is_coughing
	thermal_stress_01 = clampf(heat_stress, 0.0, 1.0)


## Blinks and small shifts of attention. update_animation() calls it; call it yourself when you pose the rig without that.
func update_face(delta: float) -> void:
	_sync_chinstrap()
	_dart_t -= delta
	if _dart_t <= 0.0:                                            # Under 1 degree: alive, yet no "movement" to a PASS device
		_dart_t = randf_range(0.5, 2.4)
		_dart = Vector2(randf_range(-0.014, 0.014), randf_range(-0.008, 0.008))
	# Humans naturally blink on large rapid gaze shifts (saccade-coupled blink)
	var dyaw_face := absf(wrapf(head_yaw - _prev_head_yaw_face, -PI, PI))
	_prev_head_yaw_face = head_yaw
	_head_shift_accum = maxf(0.0, _head_shift_accum - delta * 1.4) + dyaw_face
	if not is_instance_valid(_lids):
		return
	if _blink_t < 0.0:
		var irrit_mult := lerpf(1.0, 1.55, _exert) + 0.65 * thermal_stress_01 + (0.85 if coughing else 0.0)
		_blink_wait -= delta * irrit_mult
		if _head_shift_accum > 0.58 and _blink_wait < 2.6:
			_head_shift_accum = 0.0
			_blink_wait = 0.0
		if _blink_wait > 0.0:
			return
		_blink_t = 0.0
	_blink_t += delta
	# Down in 0.07 s, a moment shut (slightly longer squint when coughing/irritated), up again more slowly
	var hold_end := 0.13 if coughing else 0.10
	var blink_dur := 0.25 if coughing else 0.22
	var shut := smoothstep(0.0, 0.07, _blink_t) * (1.0 - smoothstep(hold_end, blink_dur, _blink_t))
	_lids.visible = shut > 0.02
	_lids.rotation.x = LID_OPEN * (1.0 - shut)
	if _blink_t >= blink_dur:
		_lids.visible = false
		_blink_t = -1.0
		var double_chance := 0.24 if (coughing or thermal_stress_01 > 0.5) else 0.14
		_blink_wait = 0.12 if randf() < double_chance else randf_range(2.0, 5.6)     # Now and then two in a row


const LID_OPEN := 1.35                                        ## radians the lids roll back under the brow

## The sculpts have open eyes and no morph targets, so the lids are two patches of sphere just outside the eyeballs, in the skin's
## own material and colour. Eyes that are not where a pair of eyes belongs get none.
func _fit_eyelids(face: Node3D) -> void:
	if is_instance_valid(_lids):
		_lids.queue_free()
	_lids = null
	_blink_t = -1.0
	var lo := [Vector3.INF, Vector3.INF]
	var hi := [-Vector3.INF, -Vector3.INF]
	var skin_v := PackedVector3Array()
	var skin_uv := PackedVector2Array()
	var skin: Material = null
	var parts: Array[Node] = [face]
	if face != Head:                                              # Below Head itself hang helmets and masks
		parts.append_array(face.find_children("*", "MeshInstance3D", true, false))
	for part in parts:
		var mi := part as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		var xf := Transform3D.IDENTITY
		var up: Node = mi
		while up != face and up is Node3D:
			xf = (up as Node3D).transform * xf
			up = up.get_parent()
		for i in mi.mesh.get_surface_count():
			var mat := mi.get_active_material(i)
			var nm := mat.resource_name if mat else ""
			if nm.begins_with("FF_Eye"):
				for v: Vector3 in (mi.mesh.surface_get_arrays(i)[Mesh.ARRAY_VERTEX] as PackedVector3Array):
					var p := xf * v
					var side := 0 if p.x < 0.0 else 1
					lo[side] = (lo[side] as Vector3).min(p)
					hi[side] = (hi[side] as Vector3).max(p)
			elif nm.begins_with("FF_Skin") and skin == null:
				var arr := mi.mesh.surface_get_arrays(i)
				if arr[Mesh.ARRAY_TEX_UV] != null:
					skin = mat
					skin_uv = arr[Mesh.ARRAY_TEX_UV]
					skin_v = xf * (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array)
	if skin == null or not (lo[0] as Vector3).is_finite() or not (lo[1] as Vector3).is_finite():
		return
	var mid: Array[Vector3] = []
	var radius := 0.0
	for side in 2:
		var size: Vector3 = hi[side] - lo[side]
		var r := maxf(size.x, size.y) * 0.5
		if r < 0.007 or r > 0.020:
			return
		radius = maxf(radius, r)
		mid.append(Vector3((lo[side].x + hi[side].x) * 0.5, (lo[side].y + hi[side].y) * 0.5, lo[side].z + r))
	var hinge := (mid[0] + mid[1]) * 0.5
	if absf(mid[0].y - mid[1].y) > 0.004 or absf(mid[0].z - mid[1].z) > 0.004:     # One hinge has to fit both
		return
	_lids = MeshInstance3D.new()
	_lids.name = "FF_Eyelids"
	_lids.mesh = _build_eyelids(mid, hinge, radius * 1.045, skin, skin_v, skin_uv)
	_lids.position = hinge
	_lids.visible = false
	_lids.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	face.add_child(_lids)


static func _build_eyelids(mid: Array[Vector3], hinge: Vector3, r: float, skin: Material, skin_v: PackedVector3Array, skin_uv: PackedVector2Array) -> ArrayMesh:
	const COLS := 10
	const ROWS := 7
	var v := PackedVector3Array()
	var n := PackedVector3Array()
	var uv := PackedVector2Array()
	var tangents := PackedFloat32Array()
	var index := PackedInt32Array()
	for eye in mid:
		# One texel for the whole lid: the skin just above this eye
		var over := eye + Vector3(0.0, r * 1.15, -r * 0.75)
		var near := 0
		var best := INF
		for i in skin_v.size():
			var d := over.distance_squared_to(skin_v[i])
			if d < best:
				best = d
				near = i
		var base := v.size()
		for row in ROWS + 1:
			var b := lerpf(-0.55, 1.20, float(row) / ROWS)          # Shut, from below the iris to under the brow
			for col in COLS + 1:
				var a := lerpf(-1.25, 1.25, float(col) / COLS)
				var out := Vector3(sin(a), cos(a) * sin(b), -cos(a) * cos(b))
				v.append(eye - hinge + out * r)
				n.append(out)
				uv.append(skin_uv[near])
				tangents.append_array([cos(a), -sin(a) * sin(b), sin(a) * cos(b), 1.0])
				if row < ROWS and col < COLS:
					var k := base + row * (COLS + 1) + col
					index.append_array([k, k + 1, k + COLS + 1, k + 1, k + COLS + 2, k + COLS + 1])
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = v
	arr[Mesh.ARRAY_NORMAL] = n
	arr[Mesh.ARRAY_TANGENT] = tangents
	arr[Mesh.ARRAY_TEX_UV] = uv
	arr[Mesh.ARRAY_INDEX] = index
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	mesh.surface_set_material(0, skin)
	return mesh


## (yaw, pitch) from the face to a world point, in this node's space.
func _gaze_toward(at: Vector3) -> Vector2:
	var base := global_transform if is_inside_tree() else transform
	var eye := _chest_xf * ((_rest["Neck"] as Vector3) + (_rest["Head"] as Vector3) + Vector3(0, 0.08, -0.06))
	var d := base.affine_inverse() * at - eye
	return Vector2(atan2(-d.x, -d.z), atan2(d.y, maxf(Vector2(d.x, d.z).length(), 0.05)))


# =============================================================================
# TOOL API
# =============================================================================

## Put a tool in the firefighter's hands. Pass null to use the built-in visual for known tool ids.
## Any previous visual is freed; call clear_tool_visual() first if you want to keep it.
func attach_tool_visual(tool_id: String, node: Node3D) -> void:
	if _model == null:
		_load_model()
	var old := clear_tool_visual()
	if old and old != node:
		old.queue_free()
	attached_tool_id = tool_id
	if node == null:
		node = _default_visual(tool_id)
	_tool_len = TOOL_LENGTHS.get(_base(tool_id), 0.9)
	_one_hand = not HOLDS.has(_base(tool_id))
	if node == null:
		return
	if node.get_parent():
		node.get_parent().remove_child(node)
	_tool_node = node
	var align := Node3D.new()
	align.name = "ToolAlign"
	_tool_mount.add_child(align)
	align.add_child(node)
	node.transform = Transform3D.IDENTITY
	var box := _visual_bounds(node, Transform3D.IDENTITY)
	var s := box.size
	var roll := -PI * 0.5                                        # +Y-authored nozzles carry their pistol grip on +Z
	if not _one_hand and s.y < maxf(s.x, s.z):                   # Stand -Z or +X authored tools up along +Y
		align.basis = Basis(Vector3.RIGHT, PI * 0.5) if s.z >= s.x else Basis(Vector3.BACK, PI * 0.5)
		roll = PI * 0.5 if s.z >= s.x else PI                     # Others were modelled level, +Y up
		box = align.transform * box
	align.position.y = -box.position.y
	if box.size.y > 0.05:
		_tool_len = box.size.y
	if tool_id == HOSELINE:                                      # Pistol grip hangs below the barrel
		align.transform = Transform3D(Basis(Vector3.UP, roll), Vector3.ZERO) * align.transform
	# Nodes whose origin is already on the grip keep it; otherwise hold near the top
	_side_grip = -box.position.y if box.position.y < -0.02 else box.size.y * 0.88
	_tool_flip = tool_id == "halligan"                           # Fork (the butt end of the GLB) leads
	_sync_tool_mount_visibility()


## Detach and return the current tool visual (null if none). The caller owns the returned node.
func clear_tool_visual() -> Node3D:
	var node := _tool_node
	_tool_node = null
	attached_tool_id = ""
	if is_instance_valid(node) and node.get_parent():
		node.get_parent().remove_child(node)
	if _tool_mount:
		for c in _tool_mount.get_children():
			_tool_mount.remove_child(c)
			c.queue_free()
	_sync_tool_mount_visibility()
	return node if is_instance_valid(node) else null


## Start a tool action. Returns false for unknown tools or while another action is playing.
func trigger_tool_action(tool_id: String) -> bool:
	if _action != "" or carrying_victim or not ACTIONS.has(_base(tool_id)):
		return false
	_action = tool_id
	_action_t = 0.0
	_apex_done = false
	_pose_from = _pose.duplicate()
	return true


static func _base(tool_id: String) -> String:
	return SAME_AS.get(tool_id, tool_id)


func is_tool_action_active() -> bool:
	return _action != ""


func cancel_tool_action() -> void:
	_action = ""


## The blow comes back up the handle: the tool kicks off its line, the knees give, then both settle.
func apply_impact_recoil(strength: float = 1.0) -> void:
	var s := clampf(strength, 0.0, 2.5)
	_heft.v -= ((_pose["dir"] as Vector3).normalized() * 0.34 + Vector3(0, -0.12, 0)) * s
	_land.v -= 0.12 * s


## Shoulder carry: the right arm comes up to hold the victim's legs, the left stays free. Tools are slung out of sight.
func set_carrying_victim(active: bool) -> void:
	if _model == null:
		_load_model()
	carrying_victim = active
	if active:
		cancel_tool_action()
	_sync_tool_mount_visibility()


func _sync_tool_mount_visibility() -> void:
	if _tool_mount:
		_tool_mount.visible = (not carrying_victim) and not (_shoulder_hose_active and attached_tool_id == HOSELINE)


## World transform on top of the right shoulder, turned with the chest (-Z = the way the firefighter faces).
func get_victim_anchor() -> Transform3D:
	var base := global_transform if is_inside_tree() else transform
	var at: Vector3 = (_rest["ShoulderR"] as Vector3) + VICTIM_SEAT
	return (base * _chest_xf * Transform3D(Basis.IDENTITY, at)).orthonormalized()


## Half extents of the object being cradled, so the gloves land on its sides.
func set_carry_extents(half: Vector3) -> void:
	_carry_half = Vector3(clampf(half.x, 0.06, 0.34), clampf(half.y, 0.05, 0.6), clampf(half.z, 0.05, 0.45))


## Global transform for the centre of a carried object, cradled in front of the chest.
func get_carry_transform() -> Transform3D:
	var p: Vector3 = _pose["p"] if _action == CARRY_PROP else Vector3.ZERO
	return global_transform * _frame * Transform3D(Basis.IDENTITY, Vector3(0, -0.09, -(0.235 + _carry_half.z)) + p)


## Global position of the tool's working end (nozzle tip, axe head, pike point).
func get_tool_tip() -> Vector3:
	return global_transform * (_tool_xf * Vector3(0, _tool_len, 0))


## Global position of the tool's butt (hose coupling for the hoseline).
func get_tool_butt() -> Vector3:
	return global_transform * _tool_xf.origin


## Global unit direction from the butt to the working end.
func get_tool_direction() -> Vector3:
	return (global_transform.basis * _tool_xf.basis.y).normalized()


## First-person body: hides head, pack and torso shell so only arms, legs and the tool are seen.
func set_first_person_view(enabled: bool) -> void:
	if enabled == _fp_view or _model == null:
		return
	_fp_view = enabled
	Neck.visible = not enabled
	SCBA_Pack.visible = not enabled
	for n in [Chest, Spine]:
		if n is MeshInstance3D:
			(n as MeshInstance3D).layers = 0 if enabled else 1


func _visual_bounds(node: Node3D, xf: Transform3D) -> AABB:
	var out := AABB()
	var got := false
	var here := xf * node.transform
	if node is MeshInstance3D and (node as MeshInstance3D).mesh:
		out = here * (node as MeshInstance3D).mesh.get_aabb()
		got = true
	for c in node.get_children():
		if c is Node3D:
			var b := _visual_bounds(c as Node3D, here)
			if b.size != Vector3.ZERO:
				out = out.merge(b) if got else b
				got = true
	return out


func _default_visual(tool_id: String) -> Node3D:
	if TOOL_GLBS.has(tool_id) and ResourceLoader.exists(TOOL_GLBS[tool_id]):
		var ps := load(TOOL_GLBS[tool_id]) as PackedScene
		if ps:
			var n := ps.instantiate() as Node3D
			if tool_id == "pike_pole":                           # The station GLB is an 8-footer; carry a 6-ft pole
				var cut := Node3D.new()
				n.scale.y = TOOL_LENGTHS[tool_id] / maxf(_visual_bounds(n, Transform3D.IDENTITY).size.y, 0.5)
				cut.add_child(n)
				return cut
			return n
	if tool_id == HOSELINE:
		return _build_nozzle()
	return null


func _build_nozzle() -> Node3D:
	## 1-3/4 in. combination fog nozzle with a pistol grip, bale and a stub of charged attack line. Flow is +Y.
	var root := Node3D.new()
	root.name = "Hose_Nozzle"
	var black := StandardMaterial3D.new()
	black.albedo_color = Color(0.03, 0.03, 0.034)
	black.roughness = 0.45
	var brass := StandardMaterial3D.new()
	brass.albedo_color = Color(0.80, 0.55, 0.22)
	brass.metallic = 0.9
	brass.roughness = 0.3
	var jacket := StandardMaterial3D.new()
	jacket.albedo_color = Color(0.72, 0.62, 0.20)
	jacket.roughness = 0.95
	for c in [[0.0, 0.05, 0.036, 0.036, jacket], [0.045, 0.095, 0.042, 0.042, brass], [0.095, 0.25, 0.026, 0.030, black],
			[0.25, 0.34, 0.040, 0.046, black], [0.34, 0.42, 0.050, 0.054, black], [0.345, 0.362, 0.0565, 0.0565, brass]]:
		var mi := MeshInstance3D.new()
		var cm := CylinderMesh.new()
		cm.height = c[1] - c[0]
		cm.bottom_radius = c[2]
		cm.top_radius = c[3]
		cm.radial_segments = 20
		cm.rings = 1
		mi.mesh = cm
		mi.material_override = c[4]
		mi.position.y = 0.5 * (c[0] + c[1])
		root.add_child(mi)
	var grip := MeshInstance3D.new()
	var gm := CapsuleMesh.new()
	gm.radius = 0.016
	gm.height = 0.12
	grip.mesh = gm
	grip.material_override = black
	grip.position = Vector3(0, 0.15, 0.062)
	grip.rotation.x = 1.25
	root.add_child(grip)
	return root


# =============================================================================
# PER-FRAME SOLVER
# =============================================================================

static func _blank_pose() -> Dictionary:
	return {"p": Vector3(0.2, -0.22, -0.24), "dir": Vector3(-0.6, 0.7, -0.38), "gr": 0.24, "gl": 0.64, "torso": Vector3.ZERO, "drop": 0.0, "lunge": 0.0}


## vel_local is the velocity in this node's space (-Z = forward). Call once per rendered frame.
func update_animation(delta: float, vel_local: Vector3, is_grounded: bool, is_crouching: bool, is_god_mode: bool,
		superman_frac: float, look_pitch: float, active_tool: String, is_aiming: bool) -> void:
	if _model == null:
		_load_model()
	delta = clampf(delta, 0.0001, 0.05)
	_t += delta
	if carrying_victim:
		active_tool = ""
		is_aiming = false

	# --- 1. Spring-damped state weights ---
	var vel_was := _vel
	_vel = _vel.lerp(vel_local, 1.0 - exp(-13.0 * delta))
	var accel := ((_vel - vel_was) / delta).limit_length(30.0)
	var flat := Vector3(_vel.x, 0, _vel.z)
	var speed := flat.length()
	var grounded := is_grounded and not is_god_mode
	var fly := clampf(_fly_w.to(1.0 if is_god_mode else 0.0, 9.0, delta), 0.0, 1.0)
	var sup := clampf(_super_w.to(superman_frac if is_god_mode else 0.0, 7.0, delta), 0.0, 1.0)
	var air := clampf(_air_w.to(0.0 if (is_grounded or is_god_mode) else 1.0, 11.0, delta), 0.0, 1.0)
	var crouch := clampf(_crouch_w.to(1.0 if is_crouching and not is_god_mode else 0.0, 11.0, delta), 0.0, 1.0)
	var victim := clampf(_victim_w.to(1.0 if carrying_victim else 0.0, 10.0, delta), 0.0, 1.0)
	var sh_hose := clampf(_shoulder_w.to(1.0 if (_shoulder_hose_active and not carrying_victim) else 0.0, 11.0, delta), 0.0, 1.0)
	# Under a person's weight even a shuffle is a real step
	var move := clampf(_move_w.to(smoothstep(lerpf(0.15, 0.08, victim), lerpf(1.1, 0.55, victim), speed) if grounded else 0.0, 14.0, delta), 0.0, 1.0)
	var run := smoothstep(2.4, 4.6, speed)
	var sprint := smoothstep(5.4, 8.2, speed)
	var slide := clampf(_slide_w.to(1.0 if sliding and not is_god_mode else 0.0, 20.0 if sliding else 12.0, delta), 0.0, 1.0)
	move *= 1.0 - slide                                           # No gait while the boots are skidding
	run *= 1.0 - slide
	sprint *= 1.0 - slide

	var yaw_now := global_rotation.y if is_inside_tree() else rotation.y
	if _prev_yaw == INF:
		_prev_yaw = yaw_now
	_yaw_rate = lerpf(_yaw_rate, clampf(wrapf(yaw_now - _prev_yaw, -PI, PI) / delta, -9.0, 9.0), 1.0 - exp(-8.0 * delta))
	if limp > 0.0:                                                # Tipped over: its heading means nothing
		_yaw_rate = 0.0
	_prev_yaw = yaw_now

	if not grounded:
		_fall_speed = maxf(0.0, -vel_local.y)
	elif not _was_grounded:
		_land.v -= clampf(_fall_speed, 1.0, 12.0) * 0.42          # Knees absorb the landing
		for i in 2:                                               # and the arms keep falling for a moment
			_el_lag[i].v -= clampf(_fall_speed, 1.0, 9.0) * 0.55
			_ab_lag[i].v -= clampf(_fall_speed, 1.0, 9.0) * 0.30
		_heft.v.y -= clampf(_fall_speed, 1.0, 9.0) * 0.07
		footstep.emit(true, 1.0)
		_fall_speed = 0.0
	_was_grounded = grounded
	_land.to(0.0, 13.0, delta)

	# --- 2. Tool pose (carry / ready / action keyframes) ---
	var carrying := active_tool == CARRY_PROP
	var has_tool := HOLDS.has(_base(active_tool))
	var side_carry := active_tool != "" and not has_tool and not carrying
	var mode := 2 if (carrying or _action == CARRY_PROP) else (1 if has_tool else (3 if side_carry else 0))
	if mode != _hold_mode:                                        # Hands travel to a new kind of hold instead of snapping
		if _primed and mode != 0 and _hold_mode != 0:
			_hold_from = [ShoulderL.quaternion, ElbowL.quaternion, HandL.quaternion, ShoulderR.quaternion, ElbowR.quaternion, HandR.quaternion]
			_hold_blend = 1.0
		_hold_mode = mode
	_hold_blend = move_toward(_hold_blend, 0.0, delta / 0.24)
	_arm_w.to(1.0 if (has_tool or carrying or side_carry or _action == CARRY_PROP) else 0.0, 15.0, delta)
	var arm_w := clampf(_arm_w.x, 0.0, 1.0)
	var crouch_hose := clampf(_crouch_hose_w.to(1.0 if (is_crouching and not is_god_mode and active_tool == HOSELINE and not _shoulder_hose_active) else 0.0, 10.0, delta), 0.0, 1.0)
	_update_tool_pose(delta, active_tool, is_aiming or is_spraying, look_pitch, carrying, sprint, crouch_hose)
	var braced := _action != "" or (has_tool and (is_aiming or is_spraying))
	var stance := clampf(_stance_w.to((1.0 if braced else 0.0) * (1.0 - move) * (1.0 - fly), 9.0, delta), 0.0, 1.0)
	_fp_w = lerpf(_fp_w, 1.0 if _fp_view else 0.0, 1.0 - exp(-16.0 * delta))

	# --- 3. Gait clock: cadence and duty factor follow real walk -> jog -> sprint data ---
	var cycle := _curve(speed, [0.0, 1.4, 2.6, 4.8, 8.6], [1.15, 1.04, 0.84, 0.64, 0.50]) * lerpf(1.0, 0.86, crouch)
	var duty := lerpf(_curve(speed, [0.0, 1.8, 3.4, 4.8, 8.6], [0.64, 0.61, 0.42, 0.34, 0.27]), 0.60, crouch)
	# Carrying someone: short quick steps with both boots down a good part of the time. The run never opens up.
	var heavy := victim * (1.0 - fly) * (1.0 - air)
	cycle *= lerpf(1.0, lerpf(0.84, 0.92, run), heavy)
	duty = lerpf(duty, lerpf(0.68, 0.46, smoothstep(2.0, 5.0, speed)), heavy)
	if move > 0.01:
		_phase = fposmod(_phase + delta / cycle, 1.0)
	var heading := flat / speed if speed > 0.05 else Vector3.FORWARD
	var fwd := -heading.z                                         # +1 forward, -1 backpedal
	# A leg only spans so much ground. Past that the foot leaves earlier; stretching the contact instead would make it skate.
	duty = minf(duty, 2.0 * lerpf(0.46, 0.34, crouch) / maxf(speed * cycle, 0.01))
	var half := speed * duty * cycle * 0.5 * lerpf(move, 1.0, heavy)     # A loaded boot never slides, however slow the step
	var ph_l := _phase
	var mid := 0.5 * duty

	# --- 4. Where the boots go, then how far the hips must sink for both to reach ---
	_absorb_step(delta, grounded, speed)
	_climb = clampf(_climb_rate / CLIMB_RATE, 0.0, 1.0) * move
	_stair_descend = clampf(-_climb_rate / CLIMB_RATE, 0.0, 1.0) * move
	var splay_crouch := crouch * (1.0 - move)
	for i in 2:
		_plan_foot(i, fposmod(ph_l + 0.5 * i, 1.0), duty, half, cycle, heading, crouch, splay_crouch, stance, move, run, sprint, grounded, delta, speed, slide)
	var low := minf(_foot_off[0], _foot_off[1])
	# Going up, the hips already travel toward the higher boot instead of waiting on the lower one and folding the knees
	var hips := low + (minf(maxf(_foot_off[0], _foot_off[1]) - low, 0.40) * 0.30 + minf(maxf(_climb_rate, 0.0), 1.6) * 0.04) * _climb
	_pelvis_off.to(clampf(hips, -STAND_REACH, 0.10) if grounded else 0.0, lerpf(17.0, 24.0, maxf(_climb, _stair_descend)), delta)

	# --- 5. Pelvis, spine, chest ---
	var hr_norm := clampf((heart_rate_bpm - 68.0) / 120.0, 0.0, 1.0)
	var auto_effort := clampf((0.55 * run + 0.45 * sprint) * move + (0.55 if _action != "" and _action != CARRY_PROP else 0.0) + 0.18 * float(is_spraying) + 0.25 * _climb, 0.0, 1.0)
	var effort := maxf(auto_effort, maxf(_ext_exert, hr_norm * 0.85)) if _ext_exert >= 0.0 else maxf(auto_effort, hr_norm)
	_exert = move_toward(_exert, effort, delta * (0.20 if effort > _exert else 0.075))
	# Breathing cadence & chest heave synced cleanly to heart rate (68 BPM -> ~13.5 br/min; 188 BPM -> ~35 br/min)
	var breath_drive := clampf(maxf(_exert, hr_norm), 0.0, 1.0)
	var breath_rad_s := lerpf(1.42, 3.65, breath_drive)
	_breath_ph = fposmod(_breath_ph + delta * breath_rad_s, TAU)
	var breathe := sin(_breath_ph + 0.35 * sin(_breath_ph))       # Quicker in than out
	var breath_amp := lerpf(0.95, 2.35, breath_drive) * (1.0 - 0.38 * move)
	var cough_shudder := 0.0
	if coughing:
		_cough_phase = fposmod(_cough_phase + delta * 3.1, TAU)
		cough_shudder = pow(maxf(0.0, sin(_cough_phase)), 6.0) * 0.022
	var pulse_micro := sin(_t * TAU * (heart_rate_bpm / 60.0)) * 0.0012 * smoothstep(0.45, 1.0, hr_norm) * (1.0 - move)
	# The load lands a moment after each heel does: a quick give in the knees, then a slow push back up
	var since := fposmod(ph_l * 2.0, 1.0)
	var give := sin(PI * minf(since / 0.34, 1.0) * 0.5) * (1.0 - smoothstep(0.34, 0.95, since)) * 0.026 * heavy * move * (1.0 - crouch)
	_give = lerpf(_give, give, 1.0 - exp(-40.0 * delta))
	var bob := lerpf(0.018, -0.042, run) * cos(2.0 * TAU * (ph_l - mid)) * move * (1.0 - 0.6 * crouch)
	var sway := -lerpf(0.026, 0.012, run) * lerpf(1.0, 1.55, heavy) * cos(TAU * (ph_l - mid)) * move + sin(_t * 0.55) * 0.011 * (1.0 - move)
	var twist := -cos(TAU * ph_l) * deg_to_rad(lerpf(6.0, 10.0, run)) * move * fwd
	var base_drop := lerpf(0.012, lerpf(0.030, 0.062, run), move) + 0.43 * crouch + 0.085 * stance * (1.0 - crouch)
	base_drop += 0.22 * slide + lerpf(0.030, 0.050, move) * heavy * (1.0 - crouch) + 0.038 * crouch_hose
	var pose_torso: Vector3 = _pose["torso"] * (PI / 180.0) * arm_w
	sway -= 0.022 * heavy                                         # Hips shift under the load on the right shoulder
	var pelvis_y := 0.94 - base_drop - _give + bob + clampf(_land.x, -0.30, 0.06) - float(_pose["drop"]) * arm_w
	pelvis_y += _pelvis_off.x * (1.0 - 0.7 * _fp_w) * (1.0 - fly) * (1.0 - air)
	pelvis_y = lerpf(pelvis_y, 0.98 + sin(_t * 1.3) * 0.03 * (1.0 - sup), fly)
	var lean := deg_to_rad(lerpf(0.5, lerpf(4.0, lerpf(10.0, 18.0, sprint), run), move)) * clampf(fwd, -0.45, 1.0)
	lean = lerpf(lean, deg_to_rad(lerpf(44.0, 48.0, crouch_hose)), crouch) + deg_to_rad(6.0) * air + deg_to_rad(lerpf(4.0, 3.2, move)) * victim * (1.0 - crouch) * (1.0 - 0.6 * run)
	lean += _give * 1.1                                       # and the trunk nods with it
	lean = lerpf(lean, deg_to_rad(-20.0), slide)
	# Lean into the turn: hips and spine share it, and the spine's part stays within 7 degrees so the coat hem never opens
	var bank := _bank_sp.to(clampf(clampf(_yaw_rate * speed * 0.015, -0.24, 0.24) * move - heading.x * 0.07 * run * move, -0.24, 0.24), 13.0, delta)
	var spine_bank := clampf(bank * 0.55, -MAX_SPINE_BANK, MAX_SPINE_BANK)
	sway -= bank * 0.20                                           # Weight moves over the inside foot
	# Superman: whole body pivots about the pelvis into the flight vector
	var climb := atan2(_vel.y, maxf(speed, 4.0)) * sup
	var pitch := -(deg_to_rad(82.0) - clampf(climb, -0.9, 0.9)) * sup * fly
	var fly_bank := clampf(_yaw_rate * 0.16, -0.6, 0.6) * sup * fly
	lean *= 1.0 - fly

	var pelvis_b := Basis(Vector3.UP, twist + pose_torso.y * 0.25) * Basis(Vector3.BACK, bank * 0.45 + fly_bank) * Basis(Vector3.RIGHT, pitch - lean * 0.34 + pose_torso.x * 0.25)
	var roll := -sin(TAU * (ph_l - mid + 0.25)) * deg_to_rad(3.2) * move * (1.0 - run * 0.5)
	pelvis_b = pelvis_b * Basis(Vector3.BACK, roll)
	var crouch_back := (0.10 + 0.03 * crouch_hose) * crouch * (1.0 - move * 0.5)
	var pelvis_at := Vector3(sway, pelvis_y, crouch_back + float(_pose["lunge"]) * arm_w)
	# Walking, standing or heading downhill, never leave a loaded boot dangling below a leg that cannot reach it
	var settle := maxf(1.0 - run, clampf(-_pelvis_off.x * 5.0, 0.0, 1.0)) * (1.0 - air) * (1.0 - fly)
	var sink := 0.0
	for i in 2:
		var over := _overreach(i, Transform3D(pelvis_b, pelvis_at - Vector3(0, sink, 0)))
		sink += over * settle * lerpf(1.0, float(_feet[i]["load"]), move)
	_sag = lerpf(_sag, sink, 1.0 - exp(-28.0 * delta))
	pelvis_at.y -= _sag
	var xf_pelvis := Transform3D(pelvis_b, pelvis_at)
	var q_spine := Quaternion(Vector3.UP, -twist * 0.9 + pose_torso.y * 0.35) * Quaternion(Vector3.RIGHT, -lean * 0.34 + pose_torso.x * 0.35 + 0.10 * sup * fly - cough_shudder) * Quaternion(Vector3.BACK, spine_bank * 0.45 - roll * 0.6)
	var q_chest := Quaternion(Vector3.UP, -twist * 1.0 + pose_torso.y * 0.40) * Quaternion(Vector3.RIGHT, -lean * 0.32 + pose_torso.x * 0.40 + 0.12 * sup * fly + breathe * breath_amp * 0.010 + pulse_micro - cough_shudder * 1.4) * Quaternion(Vector3.BACK, spine_bank * 0.55 - roll * 0.4 + pose_torso.z + 0.05 * victim - 0.022 * cos(TAU * (ph_l - mid)) * heavy * move)
	if is_spraying:
		var react := nozzle_reaction_01 if nozzle_reaction_01 > 0.01 else 0.55
		var j := lerpf(0.004, 0.011, react) * (0.62 if crouch > 0.5 else 1.0)
		var brace_back := lerpf(0.012, 0.042, react) * (0.55 if crouch > 0.5 else 1.0)
		q_chest *= Quaternion.from_euler(Vector3(sin(_t * 47.0) * j + brace_back, sin(_t * 39.0) * j, 0))
	if _rigid_coat:                                               # Coat and shirt are fitted to hinge at the belt, not mid-rib
		q_spine *= q_chest
		q_chest = Quaternion.IDENTITY
	q_spine = q_spine.normalized()
	q_chest = q_chest.normalized()
	var chest_at: Vector3 = _rest["Chest"] + Vector3(0, 0.0042, -0.0026) * breathe * breath_amp
	var xf_spine := xf_pelvis * Transform3D(Basis(q_spine), _rest["Spine"])
	var xf_chest := xf_spine * Transform3D(Basis(q_chest), chest_at)
	Pelvis.transform = xf_pelvis
	Spine.quaternion = q_spine
	Chest.transform = Transform3D(Basis(q_chest), chest_at)
	SCBA_Pack.rotation = Vector3(-bob * 0.35 - _land.x * 0.15 - breathe * breath_amp * 0.004, 0, sway * 0.25)

	# --- 6. Head tracks the camera, whatever the torso is doing, and looks into a turn before the body gets there ---
	var hy := clampf(wrapf(head_yaw, -PI, PI), -1.15, 1.15) * (1.0 - smoothstep(1.9, 2.5, absf(wrapf(head_yaw, -PI, PI))))
	var hp := look_pitch * 0.85 + 0.09 * crouch_hose
	var gaze_goal := 0.0
	if look_target_world.is_finite():
		var to := _gaze_toward(look_target_world)
		if absf(to.x) < 1.75:                                     # Nobody looks over their own back
			gaze_goal = 1.0
			_gaze_at = to if _gaze_w.x < 0.02 else _gaze_at.lerp(to, 1.0 - exp(-9.0 * delta))
	var gaze_w := clampf(_gaze_w.to(gaze_goal, 7.0, delta), 0.0, 1.0)
	hy = lerpf(hy, clampf(_gaze_at.x, -1.15, 1.15), gaze_w) + gaze_bias.x
	hp = lerpf(hp, _gaze_at.y, gaze_w) + gaze_bias.y
	hy = clampf(hy + clampf(_yaw_rate * 0.055, -0.24, 0.24) * move, -1.2, 1.2)
	var calm := (1.0 - move) * (1.0 - fly) * (1.0 - 0.8 * stance)
	update_face(delta)
	hy = _look_yaw.to(hy + _dart.x * calm, 16.0, delta)
	hp = _look_pitch.to(clampf(hp + _dart.y * calm, -0.95, 0.85), 18.0, delta)
	var drift := Vector2(sin(_t * 0.61) * sin(_t * 0.23 + 1.0), sin(_t * 0.47 + 2.0) * sin(_t * 0.31)) * calm     # Never quite still
	var want := Basis(Vector3.UP, (hy + drift.x * 0.045) * (1.0 - 0.7 * sup)) * Basis(Vector3.RIGHT, hp + drift.y * 0.022 - breathe * breath_amp * 0.005)
	want = want * Basis(Vector3.BACK, sin(_t * 0.43) * 0.012 - hy * 0.07 + bank * 0.35)
	var q_look := (xf_chest.basis.inverse() * want).get_rotation_quaternion()
	var ang := q_look.get_angle()
	ang = TAU - ang if ang > PI else ang
	q_look = Quaternion.IDENTITY.slerp(q_look, minf(1.0, 1.12 / maxf(ang, 0.001)) * 0.94)
	var q_half := Quaternion.IDENTITY.slerp(q_look, 0.40)
	_ease_q(Neck, q_half, 19.0, delta)
	_ease_q(Head, q_half.inverse() * q_look, 28.0, delta)

	# --- 7. Legs ---
	for i in 2:
		_solve_leg(i, crouch, stance, move, air, fly, sup, xf_pelvis, grounded, speed, delta)

	# --- 8. Arms ---
	var flight_b := Basis(Vector3.BACK, fly_bank) * Basis(Vector3.RIGHT, pitch * 0.94)
	_frame = Transform3D(flight_b, xf_chest.origin + Vector3(0, breathe * 0.003, 0))
	_frame.origin += (Vector3(0.0, 0.41, -0.14) if active_tool == HOSELINE else Vector3(0, 0.16, -0.10)) * _fp_w
	# Momentum the hands have to fight: a tool lags behind starts, stops and turns, then settles
	var drag := Vector3(-accel.x * 0.0017 + _yaw_rate * 0.006, 0.0, -accel.z * 0.0017) * (0.4 if _action != "" else 1.0)
	_heft.to(drag.limit_length(0.045), 15.0, 0.42, delta)
	_heft.x = _heft.x.limit_length(0.07)
	_chest_xf = xf_chest
	_solve_arms(delta, ph_l, move, run, sprint, crouch, air, fly, sup, fwd, arm_w, carrying, side_carry, breathe * breath_amp, xf_chest, slide, victim, sh_hose)
	_update_shoulder_hose_motion(delta, ph_l, move, breathe * breath_amp, sh_hose)
	_primed = true
	_update_pack(delta)


## PASS lamp heartbeat, and the facepiece leaves its harness clip while it is on the wearer's face.
func _update_pack(delta: float) -> void:
	if _sound_t > 0.0:
		_sound_t = maxf(0.0, _sound_t - delta)
	if _pass_mode >= 0:
		_apply_pass_pattern()
	elif _led_mat:
		_led_mat.emission_energy_multiplier = 0.5 + 2.6 * pow(maxf(0.0, sin(_t * PI)), 10.0)
	if _mask_key < 0:
		return
	if not is_instance_valid(_mask_node):
		_mask_node = Head.get_node_or_null(^"Scott_AV3000_Mask") as Node3D
	var goal := 1.0 if _mask_node and _mask_node.visible else 0.0
	if _mask_w != goal:
		_mask_w = move_toward(_mask_w, goal, delta / 0.18)
		(SCBA_Pack as MeshInstance3D).set_blend_shape_value(_mask_key, _mask_w)


func _update_tool_pose(delta: float, tool_id: String, ready: bool, look_pitch: float, carrying: bool, sprint: float, crouch_hose: float = 0.0) -> void:
	var goal := _blank_pose()
	if HOLDS.has(_base(tool_id)):
		var h: Dictionary = HOLDS[_base(tool_id)]["ready" if ready else "carry"]
		for k: String in h:
			goal[k] = h[k]
		if tool_id == HOSELINE:
			var react := nozzle_reaction_01 if (is_spraying and nozzle_reaction_01 > 0.01) else (0.55 if is_spraying else 0.0)
			if ready:
				var pitch := clampf(look_pitch, -1.0, 1.05)
				goal["dir"] = Vector3(-0.07, sin(pitch), -cos(pitch))
				goal["p"] = (h["p"] as Vector3) + Vector3(0, 0.10 * maxf(0.0, pitch), 0.05 * absf(pitch) + 0.025 * react)
				goal["torso"] = (h["torso"] as Vector3) + Vector3(rad_to_deg(pitch) * 0.22 - (4.0 + 5.5 * react if is_spraying else 0.0), 0, 0)
			else:
				goal["p"] = (goal["p"] as Vector3) + Vector3(0, 0.03, 0.02) * sprint
			# Smooth crouch-under-smoke hose-advance posture: tuck nozzle low at right rib/hip, left glove extended on barrel
			if crouch_hose > 0.001:
				var crouch_p := Vector3(0.175, -0.255, -0.235) + Vector3(0.0, 0.05 * maxf(0.0, look_pitch), 0.02 * react)
				var crouch_pitch := clampf(look_pitch, -0.45, 0.85)
				var crouch_dir := Vector3(-0.08, sin(crouch_pitch) * 0.92 + 0.06, -cos(crouch_pitch)).normalized()
				var crouch_torso := Vector3(-16.0 - 4.0 * react, -16.0, 0.0)
				goal["p"] = (goal["p"] as Vector3).lerp(crouch_p, crouch_hose)
				goal["dir"] = (goal["dir"] as Vector3).normalized().slerp(crouch_dir, crouch_hose)
				goal["gr"] = lerpf(float(goal["gr"]), 0.20, crouch_hose)
				goal["gl"] = lerpf(float(goal["gl"]), 0.84, crouch_hose)
				goal["torso"] = (goal["torso"] as Vector3).lerp(crouch_torso, crouch_hose)
		elif not ready:
			goal["p"] = (goal["p"] as Vector3) + Vector3(0, 0.03, 0.02) * sprint
	elif carrying:
		goal["p"] = Vector3.ZERO
		goal["dir"] = Vector3.UP
		goal["torso"] = Vector3(4, 0, 0)

	if _action == "":
		var k := 1.0 - exp(-13.0 * delta)
		for key: String in goal:
			_pose[key] = (_pose[key] as Vector3).slerp(goal[key], k) if key == "dir" else lerp(_pose[key], goal[key], k)
		return

	var clip: Dictionary = ACTIONS[_base(_action)]
	_action_t += delta
	var prev := _pose_from
	var t0 := 0.0
	var next := goal
	var t1: float = clip["length"]
	var ease_mode := 0
	for key: Array in clip["keys"]:
		var kp := {"p": key[1], "dir": key[2], "gr": key[3], "gl": key[4], "torso": key[5], "drop": key[6], "lunge": key[7]}
		if _action_t < float(key[0]):
			next = kp
			t1 = key[0]
			ease_mode = key[8]
			break
		prev = kp
		t0 = key[0]
	var u := clampf((_action_t - t0) / maxf(t1 - t0, 0.001), 0.0, 1.0)
	match ease_mode:
		0: u = u * u * (3.0 - 2.0 * u)
		1: u = pow(u, 2.1)
		2: u = 1.0 - pow(1.0 - u, 1.8)
	for key: String in goal:
		if key == "dir":
			_pose[key] = (prev[key] as Vector3).normalized().slerp((next[key] as Vector3).normalized(), u)
		else:
			_pose[key] = lerp(prev[key], next[key], u)
	if not _apex_done and _action_t >= float(clip["apex"]):
		_apex_done = true
		if _action != CARRY_PROP:                                 # The blow comes back up the handle into both arms
			_heft.v -= (_pose["dir"] as Vector3).normalized() * 0.42 + Vector3(0, -0.14, 0)
			_land.v -= 0.10
		tool_hit_apex.emit(_action)
	if _action != "" and _action_t >= float(clip["length"]):      # A listener may have cancelled the action
		var done := _action
		_action = ""
		tool_action_finished.emit(done)


## Steps and curbs move the physics body in one tick. Hold the hips where they were and let their spring catch up.
func _absorb_step(delta: float, grounded: bool, speed: float) -> void:
	var y := global_position.y if is_inside_tree() else position.y
	var rate := 0.0
	if _prev_y != INF and grounded:
		var dy := y - _prev_y
		if absf(dy) < 0.6:
			rate = dy / delta
		if absf(dy) > speed * delta * 1.3 + 0.012 and absf(dy) < 0.6:
			_pelvis_off.x = clampf(_pelvis_off.x - dy, -0.60, 0.40)
	_prev_y = y if grounded else INF
	_climb_rate = lerpf(_climb_rate, rate, 1.0 - exp(-5.0 * delta))     # One riser after another reads as a steady climb


## Height (world) and normal (world) of the ground at a world position, or an empty array.
func _probe(at: Vector3, floor_y: float, reach: float) -> Array:
	var got := _probe_span(at, floor_y, reach, reach)
	if got.is_empty() and ground_refiner.is_valid():               # Collider out of reach, but what is drawn there may not be
		got = _probe_span(at, floor_y, reach + SURFACE_SLACK, reach)
	return got


func _probe_span(at: Vector3, floor_y: float, span: float, reach: float) -> Array:
	_ray.from = Vector3(at.x, floor_y + span, at.z)
	_ray.to = Vector3(at.x, floor_y - span, at.z)
	var hit := get_world_3d().direct_space_state.intersect_ray(_ray)
	if hit.is_empty():
		return []
	var out: Array = [(hit["position"] as Vector3).y, hit["normal"]]
	if ground_refiner.is_valid():
		var drawn: Array = ground_refiner.call(hit)
		if not drawn.is_empty():
			out = drawn
	return out if (out[1] as Vector3).y > 0.6 and absf(float(out[0]) - floor_y) <= reach + 0.001 else []


## What a rigid sole rests on at `foot` (character space): [world height at the foot origin, world normal], or `miss`.
## A third element means it bridges the edge of a tread or curb.
## No probed point ever ends up above the sole. `wide` also looks under its four corners (a boot set half on a curb).
func _footing(foot: Vector3, foot_yaw: Basis, reach: float, miss: Array, wide: bool = false) -> Array:
	var floor_y := global_position.y
	var toe := _probe(global_transform * (foot + foot_yaw * PROBE_TOE), floor_y, reach)
	var heel := _probe(global_transform * (foot + foot_yaw * PROBE_HEEL), floor_y, reach)
	var out := miss
	var flat := false
	if toe.is_empty() != heel.is_empty():                          # Half the boot hangs over an edge
		out = [(heel if toe.is_empty() else toe)[0], Vector3.UP, true]
	elif not toe.is_empty():
		var span := global_basis * (foot_yaw * (PROBE_TOE - PROBE_HEEL))
		var n: Vector3 = ((toe[1] as Vector3) + (heel[1] as Vector3)).normalized()
		var rise: float = toe[0] - heel[0]
		var off := rise + (n.x * span.x + n.z * span.z) / n.y       # from one continuous surface
		if absf(off) < 0.03:                                       # lie flat on it, on the higher end if it is not quite even
			flat = true
			var along := PROBE_HEEL.z / (PROBE_HEEL.z - PROBE_TOE.z)
			out = [lerpf(heel[0], toe[0], along) + maxf(off * (1.0 - along), -off * along), n]
		else:
			out = [maxf(toe[0], heel[0]), Vector3.UP, true]        # Curb or tread edge: the sole bridges on the high side
	if not wide:
		return out
	for edge in PROBE_EDGES:
		var d := global_basis * (foot_yaw * edge)
		var side := _probe(global_transform * foot + d, floor_y, reach)
		if side.is_empty():
			continue
		var n: Vector3 = out[1]
		var over := float(side[0]) - (float(out[0]) - (n.x * d.x + n.z * d.z) / n.y)
		if over > 0.03 or (over > 0.0 and not flat):
			out = [maxf(float(side[0]), float(out[0])), Vector3.UP, true]
			flat = false
		elif over > 0.0:
			out = [float(out[0]) + over, n]
	return out


## Is it only the very tip (back > 0) or the very heel (back < 0) of the sole that touches the height `under` was raised to?
func _blocked_end(foot: Vector3, foot_yaw: Basis, back: float, under: Array) -> bool:
	var inner := (PROBE_TOE if back > 0.0 else PROBE_HEEL) + Vector3(0.0, 0.0, back)
	var far := PROBE_HEEL if back > 0.0 else PROBE_TOE
	for at: Vector3 in [far, inner]:                                # On even ground the first ray already says no
		var got := _probe(global_transform * (foot + foot_yaw * at), global_position.y, STAND_REACH)
		if got.is_empty() or float(under[0]) - float(got[0]) < 0.05 + 0.3 * (1.0 - (got[1] as Vector3).y):
			return false
	return (under[1] as Vector3).y > 0.999


## Where a swinging boot comes down, `stride` further along `heading`. Going up stairs the search reaches as high as the flight
## does, but only takes ground the flight leads to: there has to be a tread in between, or it is a counter or a railing.
func _landing(foot: Vector3, heading: Vector3, stride: float, foot_yaw: Basis, under: Array) -> Array:
	var climbing := _climb > 0.12
	var ahead := _footing(foot + heading * stride, foot_yaw, CLIMB_REACH if climbing else STRIDE_REACH, under)
	var rise := float(ahead[0]) - global_position.y
	if climbing and absf(rise) > STRIDE_REACH:
		var mid := _probe(global_transform * (foot + heading * stride * 0.5), global_position.y, CLIMB_REACH)
		if mid.is_empty() or (float(mid[0]) - global_position.y) / rise < 0.2:
			return _footing(foot + heading * stride, foot_yaw, STRIDE_REACH, under)
	return ahead


## Gait phase -> sole position, pitch and footing for one foot. Runs before the pelvis is placed.
func _plan_foot(i: int, ph: float, duty: float, half: float, cycle: float, heading: Vector3, crouch: float, kneel: float, stance: float, move: float,
		run: float, sprint: float, grounded: bool, delta: float, speed: float, slide: float) -> void:
	var sx := -1.0 if i == 0 else 1.0
	var swing_u := 0.0
	var weight := 0.0                                              # how much of the body this leg is carrying
	var in_stance := ph < duty
	var along: float
	var lift := 0.0
	var foot_pitch: float                                          # + toes up, - heel up
	var stair_w := maxf(_climb, _stair_descend)
	var heel_up := deg_to_rad(lerpf(30.0, 46.0, run)) * (1.0 - 0.45 * crouch) * (1.0 - 0.58 * stair_w)
	var toe_up := deg_to_rad(lerpf(17.0, 6.0, run)) * (1.0 - crouch) * (1.0 - 0.62 * stair_w)
	if in_stance:
		var u := ph / duty
		along = lerpf(half, -half, u)
		weight = smoothstep(0.0, 0.18, u) * (1.0 - smoothstep(0.62, 1.0, u))
		foot_pitch = toe_up * (1.0 - smoothstep(0.0, 0.18, u)) - heel_up * pow(smoothstep(0.52, 1.0, u), 1.3)
	else:
		var u := (ph - duty) / (1.0 - duty)
		swing_u = u
		# Cubic Hermite so the foot leaves and meets the ground at ground speed
		var m := -2.0 * half * (1.0 - duty) / duty
		var u2 := u * u
		var u3 := u2 * u
		along = (2 * u3 - 3 * u2 + 1) * -half + (u3 - 2 * u2 + u) * m + (-2 * u3 + 3 * u2) * half + (u3 - u2) * m
		lift = lerpf(0.055, lerpf(0.20, 0.34, sprint), run) * (1.0 - 0.3 * crouch) * sin(PI * pow(u, 0.72))
		# Square the sole gently near touchdown on stairs/curbs so the boot lands flat on the tread
		var tread_level := 1.0 - smoothstep(0.74, 0.96, u) * stair_w
		foot_pitch = (lerpf(-heel_up, toe_up, smoothstep(0.05, 0.85, u)) - deg_to_rad(26.0) * run * sin(PI * u) * (1.0 - u)) * tread_level
	foot_pitch *= move * clampf(-heading.z * 1.4, -0.35, 1.0)
	lift *= move

	# Planted stance shapes: idle, tool-brace (bladed, left foot leading) and crouch
	var rest_x := lerpf(0.118, lerpf(0.095, 0.060, run), move) + 0.045 * stance + 0.035 * crouch
	var rest_z := (-0.20 if i == 0 else 0.22) * stance + (-0.16 if i == 0 else 0.24) * kneel
	var foot := Vector3(sx * rest_x, 0, rest_z) + heading * along
	var idle_heel := deg_to_rad(-44.0) * kneel * (1.0 if i == 1 else 0.0)
	foot_pitch += idle_heel
	if slide > 0.001:                                              # Left leg leads on its heel, right leg folded under
		foot = foot.lerp(Vector3(sx * 0.11, 0, 0) + heading * (0.70 if i == 0 else 0.20), slide)
		foot_pitch = lerpf(foot_pitch, 0.42 if i == 0 else 0.0, slide)

	# Footing under the sole; a swinging boot already rises to the step it is about to land on
	var splay := -sx * deg_to_rad(lerpf(9.0, 3.0, move) + 8.0 * stance + 6.0 * crouch)
	var yaw_b := Basis(Vector3.UP, splay)
	var body_y := global_position.y if is_inside_tree() else position.y
	var want_y := body_y
	var want_n := Vector3.UP
	var solid_y := -INF                                            # ground directly under this boot right now
	var edge := 0.0
	if grounded and foot_ground_mask != 0 and limp <= 0.0 and is_inside_tree():
		if _ray == null:
			_ray = PhysicsRayQueryParameters3D.new()
		_ray.collision_mask = foot_ground_mask
		_ray.exclude = foot_ground_exclude
		var under := _footing(foot, yaw_b, lerpf(STRIDE_REACH, CLIMB_STRIDE, maxf(_climb, _stair_descend)) if move > 0.2 else STAND_REACH, [body_y, Vector3.UP], true)
		if move <= 0.2 and float(under[0]) - body_y > -STAND_REACH:
			for back: float in [NUDGE_BACK, -NUDGE_BACK]:
				var moved := foot + yaw_b * Vector3(0.0, 0.0, back)
				var lower := _footing(moved, yaw_b, STAND_REACH, under, true) if _blocked_end(foot, yaw_b, back, under) else under
				if float(under[0]) - float(lower[0]) > 0.05:
					foot = moved
					under = lower
					break
		want_y = under[0]
		solid_y = want_y
		want_n = under[1]
		edge = 1.0 if under.size() > 2 else 0.0
		if not in_stance and move > 0.2:
			var remain := (1.0 - swing_u) * (1.0 - duty) * cycle
			var stride := minf(half - along + speed * remain, 1.1)
			var ahead := _landing(foot, heading, stride, yaw_b, under)
			var rise := float(ahead[0]) - want_y
			# Climb early to clear the nosing, drop late for the same reason
			want_y = lerpf(want_y, ahead[0], smoothstep(0.0, 0.6, swing_u) if rise > 0.0 else smoothstep(0.65, 0.97, swing_u))
			want_n = want_n.lerp(ahead[1], swing_u).normalized()
			if rise > 0.03:
				# Straight from the tread it left to the one it lands on, by distance covered, so it runs along the flight of stairs
				if _foot_from[i].is_finite():
					var land := global_transform * (foot + heading * stride)
					var whole := Vector2(land.x - _foot_from[i].x, land.z - _foot_from[i].z).length()
					var left := clampf(stride / maxf(whole, 0.05), 0.0, 1.0)
					want_y = lerpf(_foot_from[i].y, ahead[0], 1.0 - pow(left, 1.3))
				# and up before the toe gets to the next riser, however early that is, but never higher than the landing
				var next := _probe(global_transform * (foot + heading * (CLIMB_LEAD + 0.05 * speed)), body_y, CLIMB_REACH if _climb > 0.12 else STRIDE_REACH)
				if not next.is_empty():
					want_y = maxf(want_y, minf(next[0], ahead[0]))
				lift += minf(rise * 0.30, CLIMB_LIFT) * sin(PI * swing_u) * move
			if ahead.size() > 2:
				edge = maxf(edge, swing_u)
		if want_y < body_y and body_y - want_y < 0.006:           # Hides solver noise, and only ever upward
			want_y = body_y
	# Continuous ground is followed exactly, in world space, so a planted boot ignores whatever the body does.
	# Only a jump in footing (curb, tread, edge) is smoothed, and it is gone by the time the boot is loaded.
	if grounded and _foot_want[i] != INF:
		var travel := 0.0 if in_stance else speed * delta / (1.0 - duty)
		var jump := want_y - _foot_want[i]
		if absf(jump) > travel * 0.9 + 0.010 and absf(jump) < 0.75:
			_foot_lag[i] -= jump
	else:
		_foot_lag[i] = 0.0
	_foot_want[i] = want_y
	if not grounded:
		_foot_from[i] = Vector3.INF
	elif in_stance or move <= 0.2:
		var stood := global_transform * foot if is_inside_tree() else transform * foot
		_foot_from[i] = Vector3(stood.x, want_y, stood.z)
	_foot_lag[i] *= exp(-((34.0 if in_stance else lerpf(20.0, 34.0, swing_u)) + 14.0 * _climb) * delta)
	_foot_off[i] = clampf(want_y + _foot_lag[i] - body_y, -STRIDE_REACH, lerpf(STRIDE_REACH, CLIMB_STRIDE, _climb))
	if solid_y > -INF:                                            # Whatever is being smoothed, never through the ground
		_foot_off[i] = maxf(_foot_off[i], solid_y - body_y - lift)
	var local_n := (global_basis.inverse() * want_n).normalized() if is_inside_tree() else Vector3.UP
	_foot_n[i] = _foot_n[i].lerp(local_n, 1.0 - exp(-20.0 * delta)).normalized()
	_foot_edge[i] = lerpf(_foot_edge[i], edge, 1.0 - exp(-20.0 * delta))

	# Roll about the ball (heel-off) or the heel (toe-up)
	var pivot := Vector3(0, 0, -0.135) if foot_pitch < 0.0 else Vector3(0, 0, 0.085)
	var roll_b := Basis(Vector3.RIGHT, foot_pitch)
	var ankle_rel := pivot + roll_b * (Vector3(0, 0.11, 0.004) - pivot)
	# The boot is rigid and reaches past both pivots, so rolling about them alone digs the toe cap 4 cm into the ground
	ankle_rel.y += maxf(0.0, -minf((roll_b * (SOLE_TOE - pivot)).y, (roll_b * (SOLE_HEEL - pivot)).y))
	var tilt := Quaternion.IDENTITY
	var angle := Vector3.UP.angle_to(_foot_n[i])
	if angle > 0.002:
		tilt = Quaternion(Vector3.UP.cross(_foot_n[i]).normalized(), minf(angle, lerpf(MAX_SOLE_TILT, EDGE_SOLE_TILT, _foot_edge[i])) * (1.0 - 0.5 * sin(PI * swing_u) * move))
	_feet[i] = {"stance": in_stance, "load": weight, "basis": Basis(tilt) * yaw_b * Basis(Vector3.RIGHT, foot_pitch),
		"ankle": foot + Vector3(0, _foot_off[i] + lift, 0) + Basis(tilt) * (yaw_b * ankle_rel)}


## How far the hip is above what this leg can span to its planned ankle.
func _overreach(i: int, xf_pelvis: Transform3D) -> float:
	var s := "L" if i == 0 else "R"
	var to_hip := xf_pelvis * (_rest["Hip" + s] as Vector3) - (_feet[i]["ankle"] as Vector3)
	var reach := ((_rest["Knee" + s] as Vector3).length() + (_rest["Ankle" + s] as Vector3).length()) * 0.997
	var side := Vector2(to_hip.x, to_hip.z).length_squared()
	return clampf(to_hip.y - sqrt(maxf(0.0, reach * reach - side)), 0.0, 0.30)


func _solve_leg(i: int, crouch: float, stance: float, move: float, air: float, fly: float, sup: float, xf_pelvis: Transform3D, grounded: bool, speed: float, delta: float = 0.016) -> void:
	var s := "L" if i == 0 else "R"
	var sx := -1.0 if i == 0 else 1.0
	var in_stance: bool = _feet[i]["stance"]
	var foot_b: Basis = _feet[i]["basis"]
	var ankle: Vector3 = _feet[i]["ankle"]
	var hip: Vector3 = xf_pelvis * (_rest["Hip" + s] as Vector3)
	var r1: Vector3 = _rest["Knee" + s]
	var r2: Vector3 = _rest["Ankle" + s]
	var stair_w := maxf(_climb, _stair_descend)
	var pole_goal := Vector3(sx * (0.10 + 0.28 * crouch + 0.10 * stance + 0.05 * stair_w), 0.0, -1.0).normalized()
	_knee_pole[i] = _knee_pole[i].lerp(pole_goal, 1.0 - exp(-18.0 * delta)).normalized()
	var sol := _two_bone(hip, ankle, r1.length(), r2.length(), _knee_pole[i])
	var hinge := (sol[0] as Vector3).cross(sol[1])
	var b_thigh := _limb_basis(((sol[2] as Vector3) - hip).normalized(), hinge) * _limb_basis(r1.normalized(), Vector3.RIGHT).transposed()
	var b_shin := _limb_basis(((sol[3] as Vector3) - (sol[2] as Vector3)).normalized(), hinge) * _limb_basis(r2.normalized(), Vector3.RIGHT).transposed()
	var q_hip := (xf_pelvis.basis.transposed() * b_thigh).get_rotation_quaternion()
	var q_knee := (b_thigh.transposed() * b_shin).get_rotation_quaternion()
	var q_ankle := (b_shin.transposed() * foot_b).get_rotation_quaternion()

	# Airborne and flight legs are posed directly
	var free := maxf(air, fly)
	if free > 0.001:
		var hang := sin(_t * 1.1 + i * 2.2) * 0.05
		var jump_h := Vector2(0.75, -1.15) if i == 0 else Vector2(0.12, -0.70)                 # (hip, knee)
		var hover := Vector2(0.24 + hang, -0.42) if i == 0 else Vector2(0.02 - hang, -0.26)
		var flat := Vector2(-0.06 + hang * 0.5, -0.05) if i == 0 else Vector2(0.03 - hang * 0.5, -0.24)
		var g := jump_h.lerp(hover.lerp(flat, sup), fly)
		var toe := lerpf(-0.30, lerpf(-0.55, -0.95, sup), fly)
		q_hip = q_hip.slerp(Quaternion(Vector3.BACK, sx * 0.05) * Quaternion(Vector3.RIGHT, g.x), free)
		q_knee = q_knee.slerp(Quaternion(Vector3.RIGHT, g.y), free)
		q_ankle = q_ankle.slerp(Quaternion(Vector3.RIGHT, toe), free)
	if limp > 0.0:                                                # No muscle tone: whatever the ground leaves room for
		var kick := sin(_t * 9.0 + i * 2.6) * limp_flail
		var g := (Vector2(0.34, -0.50) if i == 0 else Vector2(0.14, -0.20)) if limp_supine else (Vector2(0.0, -0.10) if i == 0 else Vector2(0.03, -0.34))
		q_hip = q_hip.slerp(Quaternion(Vector3.BACK, sx * 0.16) * Quaternion(Vector3.RIGHT, g.x + 0.45 * kick), limp)
		q_knee = q_knee.slerp(Quaternion(Vector3.RIGHT, minf(g.y - 0.5 * absf(kick), 0.0)), limp)
		q_ankle = q_ankle.slerp(Quaternion(Vector3.UP, -sx * 0.5) * Quaternion(Vector3.RIGHT, -0.35 if limp_supine else -0.95), limp)
	(joints["Hip" + s] as Node3D).quaternion = q_hip
	(joints["Knee" + s] as Node3D).quaternion = q_knee
	(joints["Ankle" + s] as Node3D).quaternion = q_ankle

	# Footstep exactly at contact
	if in_stance and _step_armed[i] and grounded and move > 0.35 and not sliding:
		_step_armed[i] = false
		footstep.emit(i == 0, clampf(speed / 8.0, 0.2, 1.0))
	elif not in_stance:
		_step_armed[i] = true


func _solve_arms(delta: float, ph_l: float, move: float, run: float, sprint: float, crouch: float, air: float, fly: float, sup: float, fwd: float,
		arm_w: float, carrying: bool, side_carry: bool, breathe: float, xf_chest: Transform3D, slide: float, victim: float, sh_hose: float = 0.0) -> void:
	# Desired tool frame: butt at the origin, +Y toward the working end, blade leading the swing plane
	var dir := (_pose["dir"] as Vector3).normalized()
	var p: Vector3 = _pose["p"]
	var edge := Vector3.LEFT.cross(dir)
	edge = edge.normalized() if edge.length() > 0.05 else Vector3.FORWARD
	var tx := -edge
	var tool_b := Basis(tx, dir, tx.cross(dir))
	_tool_xf = _frame * Transform3D(tool_b, p - dir * float(_pose["gr"]) * _tool_len)
	var gait_bounce := cos(2.0 * TAU * (ph_l - 0.15)) * 0.010 * move
	var heft := _frame.basis * _heft.x * arm_w
	_tool_xf.origin += heft + Vector3(0, gait_bounce, 0)
	var side_grip := Vector3.ZERO
	if side_carry:                                                               # Hangs upright from the right fist
		side_grip = SIDE_CARRY + Vector3(0, gait_bounce + 0.16 * crouch, 0.10 * cos(TAU * ph_l) * move) + _heft.x * 1.4
		_tool_xf = _frame * Transform3D(Basis.IDENTITY, side_grip - Vector3(0, _side_grip, 0))

	for i in 2:
		var s := "L" if i == 0 else "R"
		var sx := -1.0 if i == 0 else 1.0
		var ph := ph_l if i == 0 else fposmod(ph_l + 0.5, 1.0)
		var shoulder_rest: Vector3 = _rest["Shoulder" + s]
		var r1: Vector3 = _rest["Elbow" + s]
		var r2: Vector3 = _rest["Hand" + s]
		var socket: Vector3 = _rest["ToolSocket" + s]

		# --- FK: counter-swing against the same-side leg, elbows pumping harder with pace ---
		var amp := deg_to_rad(lerpf(20.0, lerpf(34.0, 50.0, sprint), run)) * move * (1.0 - 0.45 * crouch)
		var swing := -cos(TAU * (ph - 0.03)) * amp * clampf(fwd + 0.25, -0.6, 1.0)
		var sh_pitch := swing + lerpf(0.05, -0.06, run) + 0.38 * crouch + breathe * 0.010 * (1.0 - move)
		var elbow := lerpf(0.26, lerpf(0.34, lerpf(1.22, 1.55, sprint), run), move) + 0.35 * maxf(0.0, swing) + 0.55 * crouch
		var abduct := lerpf(0.175, 0.13, run) + 0.05 * crouch
		var inward := lerpf(0.12, 0.42, run * move)
		if air > 0.001:
			sh_pitch = lerpf(sh_pitch, 0.35 if i == 0 else -0.25, air)
			elbow = lerpf(elbow, 0.85, air)
			abduct = lerpf(abduct, 0.62, air)
		if fly > 0.001:
			# Hover: arms loosely out. Superman: right fist leads, left arm swept along the body.
			sh_pitch = lerpf(sh_pitch, lerpf(0.12, 2.95 if i == 1 else -0.16, sup), fly)
			elbow = lerpf(elbow, lerpf(0.42, 0.10 if i == 1 else 0.16, sup), fly)
			abduct = lerpf(abduct, lerpf(0.42, 0.02 if i == 1 else 0.20, sup), fly)
			inward = lerpf(inward, 0.1, fly)
		if slide > 0.001:                                                         # Right hand trails for balance, left reaches ahead
			sh_pitch = lerpf(sh_pitch, 0.75 if i == 0 else -0.55, slide)
			elbow = lerpf(elbow, 0.55, slide)
			abduct = lerpf(abduct, 0.50, slide)
		if i == 0:                                                                # Free arm held out against the victim's weight
			abduct += lerpf(0.16, 0.34, move) * victim
			elbow = lerpf(elbow, 0.52 + 0.22 * maxf(0.0, swing), victim * (1.0 - 0.6 * run))
			sh_pitch = lerpf(sh_pitch, swing * 0.75 + 0.10, victim * (1.0 - 0.6 * run))
		# Upper arm trails the torso, forearm trails the upper arm; both overshoot a touch and settle
		if not _primed:
			_sh_lag[i].x = sh_pitch
			_el_lag[i].x = elbow
			_ab_lag[i].x = abduct
		sh_pitch = _sh_lag[i].to(sh_pitch, 22.0, 0.62, delta)
		elbow = maxf(_el_lag[i].to(elbow - 0.018 * _sh_lag[i].v, 17.0, 0.55, delta), 0.04)
		abduct = clampf(_ab_lag[i].to(abduct + clampf(absf(_yaw_rate) * 0.028, 0.0, 0.16) * (1.0 - fly), 13.0, 0.48, delta), 0.06, 1.2)
		if limp > 0.0:
			var thrown := sin(_t * 8.0 + i * 1.9) * limp_flail
			sh_pitch = lerpf(sh_pitch, 0.9 * thrown + (0.10 if limp_supine else 0.0), limp)
			elbow = lerpf(elbow, (0.45 if limp_supine else 0.06) + 0.5 * absf(thrown), limp)
			abduct = lerpf(abduct, 1.15 if i == 0 else 0.62, limp)
			inward = lerpf(inward, 0.0, limp)
		var q_sh := Quaternion(Vector3.BACK, sx * abduct) * Quaternion(Vector3.RIGHT, sh_pitch) * Quaternion(Vector3.UP, sx * inward)
		var q_el := Quaternion(Vector3.RIGHT, elbow)
		var q_ha := Quaternion(Vector3.RIGHT, 0.10) * Quaternion(Vector3.BACK, -sx * 0.06)

		# --- IK: glove onto the shaft or the cradled object ---
		var lift := 0.0
		var eff_arm_w := arm_w * (1.0 - sh_hose)
		if eff_arm_w > 0.001 and not (side_carry and i == 0):
			var grip: Vector3
			var thumb: Vector3
			if carrying or _action == CARRY_PROP:
				var low := minf(_carry_half.y * 0.80, 0.27)        # Gloves under the lower edge
				grip = _frame * (Vector3(sx * (_carry_half.x + 0.012), -0.09 - low, -(0.215 + _carry_half.z * 0.85)) + p)
				thumb = (_frame.basis * Vector3(-sx * 0.30, 0.92, -0.25)).normalized()
			elif side_carry:
				grip = _frame * side_grip
				thumb = _frame.basis * Vector3.FORWARD
			else:
				grip = _tool_xf * Vector3(0, float(_pose["gr" if i == 1 else "gl"]) * _tool_len, 0)
				thumb = _tool_xf.basis.y.normalized()
			var sh_pos := xf_chest * shoulder_rest
			lift = clampf((grip.y - sh_pos.y) * 0.16, 0.0, 0.045) * eff_arm_w       # Scapula rises on overhead work
			sh_pos += xf_chest.basis.y * lift
			# Elbows trail the hands through a swing; the grip itself never leaves the tool
			var grip_v := Vector3.ZERO if _grip_prev[i] == Vector3.INF else ((grip - _grip_prev[i]) / delta).limit_length(5.0)
			_grip_prev[i] = grip
			_pole_lag[i].to(grip_v * -0.11, 13.0, 0.5, delta)
			var pole := _frame.basis * Vector3(sx * 0.80, -0.62, 0.30) + _pole_lag[i].x.limit_length(0.45)
			var fore := (grip - sh_pos).normalized()
			var sol: Array = []
			var hand_b := Basis.IDENTITY
			for _k in 3:                                                         # Wrist offset depends on the forearm: settle it
				var down := fore - thumb * fore.dot(thumb)
				down = down.normalized() if down.length() > 0.08 else -xf_chest.basis.y
				down = (down - thumb * down.dot(thumb)).normalized()
				hand_b = Basis((-down).cross(-thumb), -down, -thumb)
				sol = _two_bone(sh_pos, grip - hand_b * socket, r1.length(), r2.length(), pole)
				fore = ((sol[3] as Vector3) - (sol[2] as Vector3)).normalized()
			var hinge := (-(sol[0] as Vector3)).cross(sol[1])
			var b_up := _limb_basis(((sol[2] as Vector3) - sh_pos).normalized(), hinge) * _limb_basis(r1.normalized(), Vector3.RIGHT).transposed()
			var b_fo := _limb_basis(fore, hinge) * _limb_basis(r2.normalized(), Vector3.RIGHT).transposed()
			q_sh = q_sh.slerp((xf_chest.basis.transposed() * b_up).get_rotation_quaternion(), eff_arm_w)
			q_el = q_el.slerp((b_up.transposed() * b_fo).get_rotation_quaternion(), eff_arm_w)
			q_ha = q_ha.slerp((b_fo.transposed() * hand_b).get_rotation_quaternion(), eff_arm_w)
		else:
			_grip_prev[i] = Vector3.INF
		if i == 1 and sh_hose > 0.001 and victim < 0.5:                           # Right glove steadies front nozzle/bight of shoulder load
			var pack_top := float(maxi(_shoulder_hose_folds, 1)) * SHOULDER_FOLD_PITCH
			var grip_sh := xf_chest * (SHOULDER_HOSE_BASE + Vector3(0.012, pack_top * 0.55 - 0.025, -SHOULDER_FOLD_LEN * 0.48))
			var sh_at2 := xf_chest * shoulder_rest
			var stead := _two_bone(sh_at2, grip_sh, r1.length(), r2.length(), xf_chest.basis * Vector3(0.95, -0.55, 0.25))
			var bend2 := (-(stead[0] as Vector3)).cross(stead[1])
			var s_up := _limb_basis(((stead[2] as Vector3) - sh_at2).normalized(), bend2) * _limb_basis(r1.normalized(), Vector3.RIGHT).transposed()
			var s_fo := _limb_basis(((stead[3] as Vector3) - (stead[2] as Vector3)).normalized(), bend2) * _limb_basis(r2.normalized(), Vector3.RIGHT).transposed()
			var sw := sh_hose * (1.0 - victim)
			q_sh = q_sh.slerp((xf_chest.basis.transposed() * s_up).get_rotation_quaternion(), sw)
			q_el = q_el.slerp((s_up.transposed() * s_fo).get_rotation_quaternion(), sw)
			q_ha = q_ha.slerp(Quaternion(Vector3.RIGHT, 0.42), sw)
		if i == 1 and victim > 0.001:                                             # Forearm clamped round both thighs, glove hooked behind them
			var seat := xf_chest * (shoulder_rest + VICTIM_SEAT)
			var hug := seat + xf_chest.basis * (VICTIM_GRIP + Vector3(0, 0.008 * sin(TAU * 2.0 * ph_l) * move, 0))
			var sh_at := xf_chest * shoulder_rest
			var wrap := _two_bone(sh_at, hug, r1.length(), r2.length(), xf_chest.basis * Vector3(1.0, -0.35, 0.10))
			var bend := (-(wrap[0] as Vector3)).cross(wrap[1])
			var w_up := _limb_basis(((wrap[2] as Vector3) - sh_at).normalized(), bend) * _limb_basis(r1.normalized(), Vector3.RIGHT).transposed()
			var w_fo := _limb_basis(((wrap[3] as Vector3) - (wrap[2] as Vector3)).normalized(), bend) * _limb_basis(r2.normalized(), Vector3.RIGHT).transposed()
			q_sh = q_sh.slerp((xf_chest.basis.transposed() * w_up).get_rotation_quaternion(), victim)
			q_el = q_el.slerp((w_up.transposed() * w_fo).get_rotation_quaternion(), victim)
			q_ha = q_ha.slerp(Quaternion(Vector3.RIGHT, 0.55), victim)
		if _hold_blend > 0.0:
			var w := smoothstep(0.0, 1.0, _hold_blend)
			q_sh = q_sh.slerp(_hold_from[i * 3], w)
			q_el = q_el.slerp(_hold_from[i * 3 + 1], w)
			q_ha = q_ha.slerp(_hold_from[i * 3 + 2], w)
		var sh_node := joints["Shoulder" + s] as Node3D
		sh_node.position = shoulder_rest + Vector3(0, lift + breathe * 0.0016 * (1.0 - arm_w), 0)
		sh_node.quaternion = q_sh
		(joints["Elbow" + s] as Node3D).quaternion = q_el
		(joints["Hand" + s] as Node3D).quaternion = q_ha

		if i == 1 and _tool_node:
			var fo := xf_chest * Transform3D(Basis(q_sh), sh_node.position) * Transform3D(Basis(q_el), r1)
			var sock := fo * Transform3D(Basis(q_ha), r2) * Transform3D(ToolSocketR.basis, socket)
			var want := _tool_xf
			if _tool_flip:
				want = want * Transform3D(Basis(Vector3.BACK, PI), Vector3(0, _tool_len, 0))
			_tool_mount.transform = sock.affine_inverse() * want


## Corners of every drawn body part in this node's space, pulled in a little because limbs are round. Lets the owner lay a
## knocked-down firefighter on the ground instead of in it.
func get_body_hull() -> PackedVector3Array:
	var out := PackedVector3Array()
	_add_hull(_model, Transform3D.IDENTITY, out)
	return out


func _add_hull(n: Node3D, parent_xf: Transform3D, out: PackedVector3Array) -> void:
	if n == null or n == _tool_mount or n == _shoulder_hose_mount:
		return
	var xf := parent_xf * n.transform
	var mi := n as MeshInstance3D
	if mi and mi.mesh:
		var box := mi.mesh.get_aabb()
		var mid := box.get_center()
		for k in 8:
			out.append(xf * (mid + (box.get_endpoint(k) - mid) * 0.90))
	for c in n.get_children():
		if c is Node3D and ((c as Node3D).visible or c == Neck or c == SCBA_Pack):
			_add_hull(c as Node3D, xf, out)


# =============================================================================
# MATH
# =============================================================================

## Returns [unit root->target, unit pole perpendicular, mid joint, reachable end].
## Uses a C1 soft-extension knee/elbow cushion over the final 2.5% of limb reach to eliminate stair/curb knee pop!
static func _two_bone(root: Vector3, target: Vector3, l1: float, l2: float, pole: Vector3) -> Array:
	var d := target - root
	var max_reach := (l1 + l2) * 0.9985
	var soft_start := (l1 + l2) * 0.972
	var raw_dist := d.length()
	var dist := raw_dist
	if dist > soft_start:
		var span := max_reach - soft_start
		dist = soft_start + span * (1.0 - exp(-(dist - soft_start) / maxf(span, 0.001)))
	dist = clampf(dist, absf(l1 - l2) + 0.02, max_reach)
	var n := d.normalized() if raw_dist > 0.0001 else Vector3.DOWN
	var pp := pole - n * pole.dot(n)
	pp = pp.normalized() if pp.length() > 0.001 else n.cross(Vector3.RIGHT).normalized()
	var a := (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
	var h := sqrt(maxf(0.0, l1 * l1 - a * a))
	return [n, pp, root + n * a + pp * h, root + n * dist]


## Basis whose -Y runs along `dir` and whose X is the hinge.
static func _limb_basis(dir: Vector3, hinge: Vector3) -> Basis:
	var y := -dir
	var x := (hinge - y * hinge.dot(y)).normalized()
	return Basis(x, y, x.cross(y))


static func _curve(x: float, xs: Array, ys: Array) -> float:
	for i in range(1, xs.size()):
		if x <= xs[i]:
			return lerpf(ys[i - 1], ys[i], clampf((x - xs[i - 1]) / (xs[i] - xs[i - 1]), 0.0, 1.0))
	return ys[-1]


static func _ease_q(n: Node3D, q: Quaternion, rate: float, delta: float) -> void:
	n.quaternion = n.quaternion.normalized().slerp(q.normalized(), 1.0 - exp(-rate * delta))


# =============================================================================
# V15F ROOF SOUNDING + PASS STROBE (additive overlays; no existing pose logic changed)
# =============================================================================

## Crisp downward long-tool sounding thrust (~0.38 s: slight lift -> firm strike -> recoil),
## blended on top of whatever gait / tool pose the solver is already running.
func trigger_roof_sound_strike(strength: float = 1.0) -> void:
	if _model == null:
		_load_model()
	var s := clampf(strength, 0.1, 2.5)
	_sound_strength = s
	_sound_t = SOUND_CYCLE
	# Under-damped heft wobble does the lift -> strike -> recoil: x lifts the tool a touch,
	# v drives it down hard, the spring overshoots and settles inside the cycle window.
	_heft.x += Vector3(0.0, 0.020 * s, 0.0)
	_heft.v += Vector3(0.0, -0.80 * s, 0.0)
	# Knees bleed the strike so the torso doesn't look stiff.
	_land.v -= 0.06 * s
	# The same blow comes back up the handle into the shoulders for 0.06-0.10 s.
	for i in 2:
		_el_lag[i].v -= 0.18 * s
		_ab_lag[i].v += 0.06 * s


## PASS LED visual state: updates the emissive material on the SCBA harness, ensures ONE local
## omni light (4.5 m, no shadows) exists, and only makes it visible in PRE_ALARM / FULL_ALARM.
## pass_mode: 0 OFF, 1 ARMED (low green heartbeat), 2 PRE_ALARM (amber/red), 3 FULL_ALARM (HDR strobe).
func set_pass_led_visual(pass_mode: int, color: Color, energy: float) -> void:
	if _model == null:
		_load_model()
	_pass_mode = clampi(pass_mode, 0, 3)
	_pass_color = color
	_pass_base_energy = maxf(energy, 0.0)
	# Make sure there is an emissive material to drive. The GLB path already built _led_mat;
	# the fallback mannequin only has a dark override, so we lift one and enable emission.
	if _led_mat == null:
		var mi: MeshInstance3D = null
		if joints.has("PASS_LED"):
			mi = joints["PASS_LED"] as MeshInstance3D
		if mi == null and joints.has("SCBA_Pack"):
			mi = joints["SCBA_Pack"] as MeshInstance3D
		if mi != null and mi.mesh != null:
			var src: Material = mi.material_override
			if src == null and mi.mesh.get_surface_count() > 0:
				src = mi.mesh.surface_get_material(0)
			var m: StandardMaterial3D = null
			if src is StandardMaterial3D:
				m = (src as StandardMaterial3D).duplicate() as StandardMaterial3D
			if m == null:
				m = StandardMaterial3D.new()
			m.emission_enabled = true
			m.emission = color
			m.emission_energy_multiplier = _pass_base_energy
			_led_mat = m
			mi.set_surface_override_material(0, _led_mat)
	if _led_mat:
		_led_mat.emission_enabled = true
		_led_mat.emission = color
	# One tiny local omni light on the harness, pierces smoke for crewmates / RIT.
	if _pass_light == null:
		var parent: Node3D = SCBA_Pack if SCBA_Pack != null else self
		_pass_light = OmniLight3D.new()
		_pass_light.name = "PASS_Omni"
		_pass_light.omni_range = 4.5
		_pass_light.shadow_enabled = false
		_pass_light.light_color = color
		_pass_light.light_energy = clampf(_pass_base_energy * 0.6, 0.0, 12.0)
		_pass_light.visible = _pass_mode >= 2
		parent.add_child(_pass_light)
	_pass_light.light_color = color
	_pass_light.light_energy = clampf(_pass_base_energy * 0.6, 0.0, 12.0)
	_pass_light.visible = _pass_mode >= 2
	# Push a first frame of the pattern so callers see the right color without waiting for update_animation.
	_apply_pass_pattern()


func _apply_pass_pattern() -> void:
	if _led_mat == null:
		if _pass_light:
			_pass_light.visible = _pass_mode >= 2
		return
	var col := _pass_color
	var e := 0.0
	match _pass_mode:
		0:
			e = 0.0
		1:
			# Green 1 Hz heartbeat: a narrow flash per second, dim in between.
			e = _pass_base_energy * (0.18 + 0.82 * pow(maxf(0.0, sin(_t * TAU)), 8.0))
		2:
			# Alternating amber / red at ~4 Hz, steady-ish brightness.
			var alt: float = fposmod(_t * 4.0, 1.0)
			col = Color(1.0, 0.55, 0.08) if alt < 0.5 else Color(1.0, 0.12, 0.06)
			e = _pass_base_energy * (0.70 + 0.30 * sin(_t * TAU * 4.0))
		3:
			# Piercing HDR crimson / amber strobe, ~6 Hz.
			var s: float = fposmod(_t * 6.0, 1.0)
			col = Color(1.0, 0.05, 0.02) if s < 0.5 else Color(1.0, 0.45, 0.02)
			e = _pass_base_energy * (1.5 + 2.8 * pow(maxf(0.0, sin(_t * TAU * 6.0)), 3.0))
		_:
			e = _pass_base_energy
	_led_mat.emission = col
	_led_mat.emission_energy_multiplier = e
	if _pass_light:
		_pass_light.light_color = col
		_pass_light.light_energy = clampf(e * 0.6, 0.0, 14.0)
		_pass_light.visible = _pass_mode >= 2


# =============================================================================
# V16 PHASE 4C: AUTHENTIC PF&R 8-FOLD 100-FT SHOULDER HOSE PACK
# =============================================================================

## Mount or update the 3D accordion-folded 1.75" Minute-Man / flat shoulder hose load on the right shoulder.
## Dynamically hides/shrinks individual folds 8 -> 7 -> ... -> 1 -> 0 as remaining_ratio drops from 1.0 to 0.0.
func set_shoulder_hose_load(active: bool, remaining_ratio: float, hose_color: Color = Color(0.88, 0.72, 0.14)) -> void:
	if _model == null:
		_load_model()
	var clamped := clampf(remaining_ratio, 0.0, 1.0)
	var show_pack := active and clamped > 0.0
	if show_pack and _shoulder_hose_mount == null:
		_build_shoulder_hose_load()
	var new_folds := clampi(roundi(clamped * float(SHOULDER_HOSE_FOLDS)), 1, SHOULDER_HOSE_FOLDS) if show_pack else 0
	if show_pack and _shoulder_hose_active and new_folds < _shoulder_hose_folds:
		_shoulder_jolt = minf(_shoulder_jolt + 1.0, 1.35)
	_shoulder_hose_active = show_pack
	_shoulder_hose_ratio = clamped if show_pack else 0.0
	_shoulder_hose_folds = new_folds
	_shoulder_hose_color = hose_color
	_sync_tool_mount_visibility()
	if _shoulder_hose_mount == null:
		return
	_shoulder_hose_mount.visible = show_pack
	if not show_pack:
		for fn in _shoulder_fold_nodes:
			fn.visible = false
		for bn in _shoulder_bight_nodes:
			bn.visible = false
		if _shoulder_coupling_node:
			_shoulder_coupling_node.visible = false
		if _shoulder_nozzle_node:
			_shoulder_nozzle_node.visible = false
		return

	if _shoulder_hose_mat:
		_shoulder_hose_mat.albedo_color = hose_color
	if _shoulder_stripe_mat:
		# Contrast PF&R identification stripe: red stripe on hi-vis yellow/gold, hi-vis gold stripe on red/blue crosslay
		var is_yellowish := hose_color.r > 0.65 and hose_color.g > 0.50 and hose_color.b < 0.35
		_shoulder_stripe_mat.albedo_color = Color(0.76, 0.10, 0.08) if is_yellowish else Color(0.92, 0.78, 0.16)

	var frac_in_fold := clampf(clamped * float(SHOULDER_HOSE_FOLDS) - float(new_folds - 1), 0.18, 1.0)
	for i in range(_shoulder_fold_nodes.size()):
		var fn := _shoulder_fold_nodes[i]
		var vis := i < new_folds
		fn.visible = vis
		if vis:
			# Bottom-most active peel layer (index 0) subtly shortens as it pays out off the rear shoulder
			var z_scale := lerpf(0.74, 1.0, frac_in_fold) if i == 0 and new_folds < SHOULDER_HOSE_FOLDS else 1.0
			fn.scale = Vector3(1.0, 1.0, z_scale)
	for i in range(_shoulder_bight_nodes.size()):
		# Inter-layer U-bight connects fold i to fold i + 1
		_shoulder_bight_nodes[i].visible = (i + 1) < new_folds
	if _shoulder_coupling_node:
		_shoulder_coupling_node.visible = new_folds >= 3
		var couple_layer := mini(new_folds - 1, 3)
		_shoulder_coupling_node.position.y = float(couple_layer) * SHOULDER_FOLD_PITCH + 0.008
	if _shoulder_nozzle_node:
		_shoulder_nozzle_node.visible = true
		_shoulder_nozzle_node.position.y = float(new_folds) * SHOULDER_FOLD_PITCH + 0.014


func is_shoulder_hose_active() -> bool:
	return _shoulder_hose_active


func get_shoulder_hose_visible_folds() -> int:
	return _shoulder_hose_folds


## Exact world-space position of the rear shoulder payout exit where the uncharged line drapes to the pavement.
func get_shoulder_hose_exit_world_pos() -> Vector3:
	if is_instance_valid(_shoulder_exit_marker) and _shoulder_exit_marker.is_inside_tree():
		return _shoulder_exit_marker.global_position
	var base := global_transform if is_inside_tree() else transform
	var local_exit := SHOULDER_HOSE_BASE + Vector3(0.0, 0.02, SHOULDER_FOLD_LEN * 0.52)
	return base * _chest_xf * local_exit


func _update_shoulder_hose_motion(delta: float, ph_l: float, move: float, breathe: float, _sh_hose: float) -> void:
	if _shoulder_hose_mount == null or not _shoulder_hose_mount.visible:
		_shoulder_jolt = 0.0
		return
	_shoulder_jolt *= exp(-14.0 * delta)
	var stride_bob := cos(2.0 * TAU * (ph_l - 0.15)) * 0.011 * move - _give * 0.50 + clampf(_land.x, -0.06, 0.03) * 0.45
	var breath_rise := breathe * 0.0038
	var jolt_drop := -sin(minf(_shoulder_jolt, 1.0) * PI) * 0.014
	var fp_offset := Vector3(0.032, -0.022, -0.115) * _fp_w
	_shoulder_hose_mount.position = SHOULDER_HOSE_BASE + fp_offset + Vector3(0.0, stride_bob + breath_rise + jolt_drop, 0.0)
	var stride_pitch := sin(2.0 * TAU * (ph_l - 0.15)) * 0.028 * move + breathe * 0.012 - _shoulder_jolt * 0.045
	var stride_roll := cos(TAU * (ph_l - 0.15)) * 0.022 * move
	_shoulder_hose_mount.rotation = Vector3(stride_pitch, deg_to_rad(6.5) * _fp_w, stride_roll)


func _build_shoulder_hose_load() -> void:
	if _shoulder_hose_mount != null:
		return
	var parent: Node3D = Chest if Chest != null else self
	_shoulder_hose_mount = Node3D.new()
	_shoulder_hose_mount.name = "ShoulderHoseMount"
	_shoulder_hose_mount.position = SHOULDER_HOSE_BASE
	_shoulder_hose_mount.visible = false
	parent.add_child(_shoulder_hose_mount)

	_shoulder_hose_pack = Node3D.new()
	_shoulder_hose_pack.name = "MinuteManPack"
	_shoulder_hose_pack.rotation = Vector3(deg_to_rad(-8.5), deg_to_rad(-3.5), deg_to_rad(-5.0))
	_shoulder_hose_mount.add_child(_shoulder_hose_pack)

	# Procedural woven double-jacket canvas texture & materials
	var weave_tex := _make_hose_weave_texture()
	_shoulder_hose_mat = StandardMaterial3D.new()
	_shoulder_hose_mat.albedo_color = _shoulder_hose_color
	_shoulder_hose_mat.albedo_texture = weave_tex
	_shoulder_hose_mat.uv1_scale = Vector3(3.0, 12.0, 1.0)
	_shoulder_hose_mat.roughness = 0.89
	_shoulder_hose_mat.metallic = 0.0
	_shoulder_hose_mat.metallic_specular = 0.24

	_shoulder_stripe_mat = StandardMaterial3D.new()
	_shoulder_stripe_mat.albedo_color = Color(0.76, 0.10, 0.08)
	_shoulder_stripe_mat.roughness = 0.84

	var brass_mat := StandardMaterial3D.new()
	brass_mat.albedo_color = Color(0.86, 0.64, 0.26)
	brass_mat.metallic = 0.94
	brass_mat.roughness = 0.22

	var nozzle_mat := StandardMaterial3D.new()
	nozzle_mat.albedo_color = Color(0.035, 0.038, 0.045)
	nozzle_mat.metallic = 0.35
	nozzle_mat.roughness = 0.38

	var rubber_mat := StandardMaterial3D.new()
	rubber_mat.albedo_color = Color(0.048, 0.050, 0.054)
	rubber_mat.roughness = 0.84

	# Shared primitive meshes for clean geometry and minimal memory footprint
	var strip_box := BoxMesh.new()
	strip_box.size = Vector3(SHOULDER_FOLD_W - SHOULDER_FOLD_H, SHOULDER_FOLD_H, SHOULDER_FOLD_LEN)

	var edge_cyl := CylinderMesh.new()
	edge_cyl.top_radius = SHOULDER_FOLD_H * 0.5
	edge_cyl.bottom_radius = SHOULDER_FOLD_H * 0.5
	edge_cyl.height = SHOULDER_FOLD_LEN
	edge_cyl.radial_segments = 10
	edge_cyl.rings = 1

	var stripe_box := BoxMesh.new()
	stripe_box.size = Vector3(SHOULDER_FOLD_W + 0.0012, SHOULDER_FOLD_H * 0.24, SHOULDER_FOLD_LEN * 0.96)

	var end_roll := CylinderMesh.new()
	end_roll.top_radius = SHOULDER_FOLD_H * 0.56
	end_roll.bottom_radius = SHOULDER_FOLD_H * 0.56
	end_roll.height = SHOULDER_FOLD_W * 0.98
	end_roll.radial_segments = 12
	end_roll.rings = 1

	var bight_loop := CylinderMesh.new()
	bight_loop.top_radius = SHOULDER_FOLD_PITCH * 0.86
	bight_loop.bottom_radius = SHOULDER_FOLD_PITCH * 0.86
	bight_loop.height = SHOULDER_FOLD_W * 0.99
	bight_loop.radial_segments = 14
	bight_loop.rings = 1

	_shoulder_fold_nodes.clear()
	_shoulder_bight_nodes.clear()
	var half_len := SHOULDER_FOLD_LEN * 0.5
	var edge_x := (SHOULDER_FOLD_W - SHOULDER_FOLD_H) * 0.5

	# Build 8 stacked flat accordion folds
	for i in range(SHOULDER_HOSE_FOLDS):
		var fold := Node3D.new()
		fold.name = "HoseFold_%d" % (i + 1)
		var jitter_x := sin(float(i) * 1.85) * 0.0022
		var jitter_z := cos(float(i) * 2.15) * 0.0045
		fold.position = Vector3(jitter_x, float(i) * SHOULDER_FOLD_PITCH, jitter_z)
		_shoulder_hose_pack.add_child(fold)

		# Flat canvas body + rounded side folds
		var body_mi := MeshInstance3D.new()
		body_mi.mesh = strip_box
		body_mi.material_override = _shoulder_hose_mat
		fold.add_child(body_mi)

		for sx: float in [-1.0, 1.0]:
			var edge_mi := MeshInstance3D.new()
			edge_mi.mesh = edge_cyl
			edge_mi.material_override = _shoulder_hose_mat
			edge_mi.position = Vector3(sx * edge_x, 0.0, 0.0)
			edge_mi.rotation.x = PI * 0.5
			fold.add_child(edge_mi)

		# PF&R contrast stripe band
		var stripe_mi := MeshInstance3D.new()
		stripe_mi.mesh = stripe_box
		stripe_mi.material_override = _shoulder_stripe_mat
		fold.add_child(stripe_mi)

		# Rounded front & rear hose fold rolls
		for sz: float in [-1.0, 1.0]:
			var roll_mi := MeshInstance3D.new()
			roll_mi.mesh = end_roll
			roll_mi.material_override = _shoulder_hose_mat
			roll_mi.position = Vector3(0.0, 0.0, sz * half_len)
			roll_mi.rotation.z = PI * 0.5
			fold.add_child(roll_mi)

		_shoulder_fold_nodes.append(fold)

		# Alternating curved U-bight loops bridging fold i -> fold i + 1 at front (-Z) & rear (+Z)
		if i < SHOULDER_HOSE_FOLDS - 1:
			var bight := Node3D.new()
			bight.name = "HoseBight_%d" % (i + 1)
			var at_front := (i % 2) == 0
			var bz := (-half_len - 0.008) if at_front else (half_len + 0.008)
			bight.position = Vector3(jitter_x * 0.5, (float(i) + 0.5) * SHOULDER_FOLD_PITCH, bz)
			var b_mi := MeshInstance3D.new()
			b_mi.mesh = bight_loop
			b_mi.material_override = _shoulder_hose_mat
			b_mi.rotation.z = PI * 0.5
			b_mi.scale = Vector3(1.0, 1.0, 1.25)
			bight.add_child(b_mi)
			_shoulder_hose_pack.add_child(bight)
			_shoulder_bight_nodes.append(bight)

	# Mid-pack brass threaded coupling collar (50-ft section joint tucked on side of shoulder load)
	_shoulder_coupling_node = Node3D.new()
	_shoulder_coupling_node.name = "ShoulderBrassCoupling"
	_shoulder_coupling_node.position = Vector3(0.0, 3.0 * SHOULDER_FOLD_PITCH + 0.008, -0.04)
	_shoulder_hose_pack.add_child(_shoulder_coupling_node)
	var mid_collar := CylinderMesh.new()
	mid_collar.top_radius = 0.032
	mid_collar.bottom_radius = 0.032
	mid_collar.height = 0.056
	mid_collar.radial_segments = 16
	var mid_mi := MeshInstance3D.new()
	mid_mi.mesh = mid_collar
	mid_mi.material_override = brass_mat
	mid_mi.rotation.x = PI * 0.5
	mid_mi.scale = Vector3(1.22, 1.0, 0.62)
	_shoulder_coupling_node.add_child(mid_mi)
	var lug_mesh := BoxMesh.new()
	lug_mesh.size = Vector3(0.010, 0.010, 0.016)
	for ang_i in range(3):
		var a := float(ang_i) * (TAU / 3.0)
		var lug := MeshInstance3D.new()
		lug.mesh = lug_mesh
		lug.material_override = brass_mat
		lug.position = Vector3(cos(a) * 0.040, sin(a) * 0.022, 0.0)
		_shoulder_coupling_node.add_child(lug)

	# Pistol-grip fog nozzle tucked cleanly at the front (-Z) of the shoulder load
	_shoulder_nozzle_node = Node3D.new()
	_shoulder_nozzle_node.name = "ShoulderFogNozzle"
	_shoulder_nozzle_node.position = Vector3(0.0, float(SHOULDER_HOSE_FOLDS) * SHOULDER_FOLD_PITCH + 0.014, -half_len + 0.06)
	_shoulder_hose_pack.add_child(_shoulder_nozzle_node)

	# Nozzle parts run forward along -Z from brass swivel collar to fog bumper
	for seg: Array in [
		[0.028, 0.028, 0.044, 0.020, brass_mat],     # brass swivel threaded collar
		[0.022, 0.024, 0.095, -0.048, nozzle_mat],   # anodized valve body
		[0.028, 0.032, 0.062, -0.122, nozzle_mat],   # fog barrel
		[0.034, 0.036, 0.042, -0.172, rubber_mat],   # fluted rubber bumper
		[0.0365, 0.0365, 0.010, -0.155, brass_mat],  # brass pattern selector band
	]:
		var cm := CylinderMesh.new()
		cm.bottom_radius = seg[0]
		cm.top_radius = seg[1]
		cm.height = seg[2]
		cm.radial_segments = 16
		cm.rings = 1
		var smi := MeshInstance3D.new()
		smi.mesh = cm
		smi.material_override = seg[4]
		smi.rotation.x = -PI * 0.5
		smi.position = Vector3(0.0, 0.0, seg[3])
		_shoulder_nozzle_node.add_child(smi)

	# Brass rocker lugs on the nozzle swivel coupling
	for ang_i in range(3):
		var a := float(ang_i) * (TAU / 3.0) + 0.4
		var nlug := MeshInstance3D.new()
		nlug.mesh = lug_mesh
		nlug.material_override = brass_mat
		nlug.position = Vector3(cos(a) * 0.031, sin(a) * 0.031, 0.020)
		_shoulder_nozzle_node.add_child(nlug)

	# Pistol grip hanging below the valve body
	var grip_mesh := CapsuleMesh.new()
	grip_mesh.radius = 0.014
	grip_mesh.height = 0.105
	var grip_mi := MeshInstance3D.new()
	grip_mi.mesh = grip_mesh
	grip_mi.material_override = rubber_mat
	grip_mi.position = Vector3(0.0, -0.056, -0.040)
	grip_mi.rotation.x = deg_to_rad(-18.0)
	_shoulder_nozzle_node.add_child(grip_mi)

	# Closed shutoff bail arched cleanly above the valve body
	var bail_mesh := BoxMesh.new()
	bail_mesh.size = Vector3(0.052, 0.010, 0.064)
	var bail_mi := MeshInstance3D.new()
	bail_mi.mesh = bail_mesh
	bail_mi.material_override = nozzle_mat
	bail_mi.position = Vector3(0.0, 0.032, -0.058)
	_shoulder_nozzle_node.add_child(bail_mi)

	# Rear exit marker where the uncharged flat hose drapes off the shoulder onto the pavement
	_shoulder_exit_marker = Node3D.new()
	_shoulder_exit_marker.name = "ShoulderPayoutExit"
	_shoulder_exit_marker.position = Vector3(0.0, 0.012, half_len + 0.035)
	_shoulder_hose_pack.add_child(_shoulder_exit_marker)


static func _make_hose_weave_texture() -> ImageTexture:
	var sz := 64
	var img := Image.create(sz, sz, false, Image.FORMAT_RGB8)
	for y in range(sz):
		for x in range(sz):
			var warp := ((x >> 1) + (y >> 2)) & 1
			var weft := ((y >> 1) + (x >> 2)) & 1
			var rib := sin(float(x) * TAU / 4.0) * 0.04 + sin(float(y) * TAU / 6.0) * 0.03
			var v := clampf(0.86 + (0.06 if warp == weft else -0.06) + rib, 0.68, 1.0)
			img.set_pixel(x, y, Color(v, v, v))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)
