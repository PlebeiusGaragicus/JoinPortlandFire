class_name PlayerController
extends CharacterBody3D
## V10 THIRD-PERSON FIREFIGHTER: over-the-shoulder camera rig, physical tools, prop carrying & SUPERMAN FLIGHT!
##   - Solid Jolt Physics Collisions: Layer 1 (DEM Terrain & Floors) | Layer 2 (Buildings, Roofs & Walls)
##     | Layer 3 (Engine 9, TriMet Buses, Cars) | Layer 5 (Lockers, Trees, Streetlights, Hydrants, NPCs)!
##   - THIRD PERSON is the flagship view; V blends 3P <-> 1P. The body turns into its movement when roaming and
##     squares up to the camera when aiming, swinging a tool or flowing water.
##   - SUPERMAN DOUBLE-JUMP FLIGHT: 2x Space / Gamepad A to take off, 2x again (or Tab/RB) to land.
##
## CONTROLS (on foot)
##   E / R3            interact: pole, rig tools, hydrants (interact_requested), otherwise pick up the nearest loose prop
##   Left-Click / RT   swing the axe / halligan / pike pole, flow the hoseline, or throw the carried prop
##   Right-Click / LT  over-the-shoulder aim
##   C (or hold Ctrl) / B   crouch & low-crawl under smoke (stands back up only where there is headroom)
##   Q / hold B        set down the carried prop, or drop the equipped tool
##   Shift / L3        sprint (RT also sprints with empty hands)
##   In flight E / Q / C / Ctrl keep their climb & descend meaning.
##
## WIRING (main.gd)
##   interact_requested : connect once per system. A handler that used the press sets `player.interact_consumed = true`
##                        (calling equip_tool() counts too), otherwise the player tries to lift a nearby prop.
##   equip_tool(id, name, visual = null) / unequip_tool() -> visual. Ids with full two-handed animation: pike_pole, fire_axe,
##                        flathead_axe, halligan, hoseline. Any other id is carried one-handed at the side.
##   tool_impact        : at the strike. `last_impact` tells you what was touched; it is empty when the swing hit air.
##   hose_spray_tick    : every physics tick while water is flowing.
##   set_crouch(active) / toggle_crouch() : same crouch as the C key, for HUD buttons and controllers.
##   update_smoke_exposure(in_smoke, neutral_plane_world_y, on_air, delta) : once per frame. Heights are world Y:
##                        floor height + SMOKE_NEUTRAL_PLANE_M, or + FirePropagationEngine stats "smoke_layer_m".
##   apply_tool_impact_feedback(strength, dir) : camera punch + follow-through. Swing tools already call it when they connect;
##                        a second call for the same blow only adds the strength the first one lacked.
##   set_carrying_victim(active) / get_victim_carry_anchor() : rescue carry. The caller moves the victim to the anchor each frame.
##   set_touch_move(vec, sprint) / apply_touch_look(delta_rad) / set_touch_primary(held) : analog touch controls. +x = right,
##                        +y = down (so y < 0 walks forward). MobileTouchControls finds this node through group "touch_player".
##   tool_dropped       : take `last_dropped_visual` in the handler to reuse the mesh; it is freed if nobody adopts it.
##   apply_thermal_exposure(flux_kwm2, flame_contact, delta) : call every tick the firefighter stands in heat. Burns follow what
##                        TurnoutDonningController says is worn. apply_water_cooling(delta) while water lands on them.
##   apply_vehicle_impact(car_vel, car_mass_kg, hit_point) : once per collision. Below 2.5 m/s nothing happens.
##   get_thermal_state() : health, skin temperature, gear soak, burn degree and knockdown for the HUD and playtests.
##   revive_or_reset_health() : full recovery. [R] (gamepad A, or a tap in touch mode) calls it while the firefighter is down.

signal interact_requested(world_pos: Vector3, aim_origin: Vector3, aim_dir: Vector3)
signal tool_impact(hit_pos: Vector3, hit_dir: Vector3, tool_id: String)
signal hose_spray_tick(origin: Vector3, dir: Vector3, delta: float)
signal tool_dropped(tool_id: String, world_pos: Vector3)
signal object_picked_up(body: RigidBody3D)
signal object_released(body: RigidBody3D, thrown: bool)
signal sounding_stride_step(foot_pos: Vector3, fwd: Vector3)
signal player_burned(flux: float, health: float, degree: int)
signal player_incapacitated(cause: String)
signal blast_shockwave_hit(origin: Vector3, peak_pa: float, effective_pa: float, knocked_down: bool)

# Preloaded by path so the game still parses before Godot has rescanned global class names
const CharacterRig := preload("res://scripts/firefighter_character_aaa.gd")

const EYE_STAND := 1.62
const EYE_CROUCH := 0.92
const CAPSULE_STAND := 1.80
const CAPSULE_CROUCH := 1.08
const CROUCH_TIME := 0.24                ## Seconds for the capsule to travel between both heights
const SHOULDER_Y_CROUCH_SCALE := EYE_CROUCH / EYE_STAND  ## The 3P shoulder pivot drops in proportion to the eyes
const SMOKE_NEUTRAL_PLANE_M := 1.25      ## Typical smoke interface height above the floor in a room-and-contents fire
const SMOKE_LAYER_BLEND := 0.12          ## Half-thickness of the mixing zone around the neutral plane
const SHOULDER_OFFSET := Vector3(0.52, 0.18, 0.0)
const SHOULDER_X_WALK := 0.52           ## Default right-shoulder offset -> firefighter sits ~38-42% from left edge
const SHOULDER_X_SPRINT := 0.46         ## Subtle pull-in during sprint for balanced high-speed framing
const SHOULDER_X_AIM := 0.64            ## Tight over-the-shoulder tactical aim / hoseline spray view
const SHOULDER_Y_WALK := 0.18
const SHOULDER_Y_SPRINT := 0.16
const SHOULDER_Y_AIM := 0.14
const ARM_WALK := 3.15
const ARM_SPRINT := 3.55
const ARM_AIM := 2.15
const ARM_FLY := 4.30
const FOV_WALK := 64.0
const FOV_SPRINT := FOV_WALK + 3.5      ## Velocity-weighted: only a full sprint gets all of it
const FOV_AIM := FOV_WALK - 4.5
const FOV_FLY := 73.0
const FOV_1P := 72.0
const CAMERA_MASK := 1 | 2 | 4 | 16
# Wall-safe camera. Every pose is solved as anchor (inside the player capsule) -> raised pivot -> shoulder -> camera,
# so each leg starts in space that is already known to be clear.
const CAM_RADIUS := 0.28                ## Boom probe: comfortable clearance kept from every surface
const CAM_RADIUS_TIGHT := 0.16          ## Fallback probe when hugging a wall leaves no room for the comfortable one
const CAM_COMFORT := 1.20               ## The tight probe may only extend the boom up to this length
const CAM_MARGIN := 0.14                ## The camera never gets closer to a surface than this
const CAM_WHISKER := 0.22               ## Frustum-corner rays, right/up offset at the camera
const CAM_EYE_PUSH := 0.12              ## Fully compressed: this far in FRONT of the eye plane
const CAM_PIVOT_RADIUS := CAM_MARGIN + CAM_EYE_PUSH  ## Pivot clearance, so the eye push cannot break CAM_MARGIN
const CAM_SKIN := 0.002                 ## Overlap tolerance: a probe starting this close to a surface counts as touching
const CAM_TIGHT := 0.65                 ## Boom length below which the body is hidden
const CAM_FADE := 1.05                  ## Boom length at which the body starts to fade
const CAM_EASE_OUT := 7.5               ## Spring-out rate (1/s)
const CAM_PULL_IN := 24.0               ## Boom pull-in rate (1/s), instant where easing would break CAM_MARGIN
const CAM_OUT_HOLD := 0.10              ## Seconds a freed path must stay free before the camera moves back out
const CAM_OUT_RAMP := 0.20              ## Seconds for the spring-out to reach its full rate
const CAM_LOOK_RATE := 42.0             ## View rotation damping (1/s), about 24 ms of glide
const CAM_LOOK_RATE_FOCUS := 70.0       ## Same while aiming, flowing water or in first person
# Touch flicks swing the boom several times faster than a mouse does, so touch mode trades easing for clearance
const CAM_TOUCH_MARGIN := 0.24
const CAM_TOUCH_RADIUS_TIGHT := 0.20    ## Hugging a wall: still twice what the near plane needs
const CAM_TOUCH_LOOK_RATE := 90.0       ## The touch layer has already smoothed the motion
const CAM_TOUCH_LEAD := 0.09            ## Seconds the whiskers look ahead along the swing ...
const CAM_TOUCH_LEAD_MAX := 0.70        ## ... and at most this far (rad)
# Controller sticks
const PAD_DEADZONE := 0.14
const PAD_LOOK_RATE := Vector2(24.0, 20.0) * 60.0   ## Mouse pixels per second at full deflection
const PAD_LOOK_ATTACK := 16.0           ## 1/s, about 60 ms to get up to speed
const PAD_LOOK_RELEASE := 45.0
# Locomotion feel
const STEP_MAX := 0.34                  ## Tallest curb, porch or stair riser taken without jumping
const STEP_DECAY := 16.0                ## How fast the visual offset left by a step fades (1/s)
const STAIR_STEP_DECAY := 10.5          ## Softer riser damping during continuous stair flights (zero jitter!)
const STAIR_CAM_Y_RATE := 14.5          ## Smooth eye-height glide rate across successive stair risers
const STAIR_CADENCE_HOLD := 0.38        ## Seconds a flight stays in stair-cadence mode between risers
const STEP_LAG_MAX := 0.45
const REST_SPEED := 0.05                ## m/s. Slower than this without input is standing still
const REST_SLACK := 0.004               ## Solver noise up to this far from the resting spot is discarded
const VOID_DEPTH := 0.10                ## This far under the DEM the feet are checked for solid ground
const COYOTE_TIME := 0.12
const JUMP_BUFFER := 0.10
const DRIVE_GAP := 0.40                 ## Moves from outside further apart than this are not a walk
const GROUND_ACCEL := 22.0              ## Exponential velocity response (1/s)
const GROUND_DECEL := 18.0
const BUNKER_GEAR_FULL_LB := 65.0       ## Authentic PF&R NFPA 1971 bunker ensemble + 3M Scott Air-Pak X3 Pro SCBA weight
const UNIFORM_AGILITY_SPEED_MULT := 1.07 ## Crisp station-uniform agility vs 65-lb turnout + SCBA load
const UNIFORM_ACCEL_MULT := 1.18
const BUNKER_ACCEL_MULT := 0.78         ## Weighted 65-lb turnout + SCBA acceleration inertia
const UNIFORM_DECEL_MULT := 1.16
const BUNKER_DECEL_MULT := 0.80         ## Planted bunker-gear stopping momentum
const AIR_CONTROL := 7.5
const AIR_COAST := 4.0                  ## Airborne without input: momentum carries
const SLIDE_TIME := 0.42
const SLIDE_MIN_SPEED := 4.5
const VICTIM_SPEED_SCALE := 0.62
const TOOL_IMPACT := {"fire_axe": 1.0, "flathead_axe": 1.0, "halligan": 1.15, "pike_pole": 0.8, "ny_hook": 0.8, "vent_saw": 0.7}
const PROP_LAYERS := 16 | 32            ## Physics layers 5 and 6: loose, liftable RigidBody3D props
const TOOL_MASK := 1 | 2 | 4 | 16 | 32
const HOSELINE := "hoseline"
const CARRY_PROP := "carry_prop"
const SWING_TOOLS := ["fire_axe", "flathead_axe", "halligan", "pike_pole", "ny_hook", "vent_saw"]
const TOOL_REACH := {"fire_axe": 1.75, "flathead_axe": 1.75, "halligan": 1.55, "pike_pole": 2.60, "ny_hook": 2.60, "vent_saw": 2.20}
const TOOL_NAMES := {"fire_axe": "PICKHEAD AXE", "halligan": "HALLIGAN BAR", "pike_pole": "6-FT PIKE POLE", "ny_hook": "6-FT NEW YORK HOOK", "hoseline": "1-3/4\" HOSELINE", "flathead_axe": "FLATHEAD AXE", "vent_saw": "STIHL VENT CHAINSAW", "holmatro": "HOLMATRO JAWS OF LIFE"}
const NY_HOOK_GLB := "res://assets_v4/pfr_ny_roof_hook.glb"
const VENT_SAW_GLB := "res://assets_v4/v11_vent_chainsaw.glb"
const MAX_LIFT_KG := 60.0
const PICKUP_RANGE := 1.9
# V15F roof sounding, floor collapse fall-through & exertion/PASS telemetry
const ROOF_SOUNDING_WALK_SPEED := 2.35
const ROOF_SOUNDING_URGENT_SPEED := 3.6
const ROOF_SOUNDING_STRIDE_M := 0.78
const COLLAPSE_BYPASS_MASK := 1 | 2     ## Layer 1 (terrain/floors) & Layer 2 (buildings/roofs/walls)
const COLLAPSE_RELEASE_MARGIN_M := 0.35
const COLLAPSE_MAX_DURATION_SEC := 0.85
const COLLAPSE_STUMBLE_SEC := 0.55
const PASS_SPEED_THRESHOLD_MPS := 0.14
const PASS_LOOK_THRESHOLD_RAD := 0.035
# Drawn ground. Streets, sidewalks and lawns are meshes without collision; the capsule stands on the coarser terrain collider.
const WORLD_ROOT_NAME := ^"Portland_FMA9_V5_World"
const GROUND_MESHES := {"Sidewalks_V7_Chunk": 0.40, "Roads_V7_Chunk": 0.40, "Terrain_Core": 0.40, "Terrain_FMA9": 0.40,
	"Station9_Site": 0.15, "Station9_Neighbors": 0.05}      ## name prefix -> how far above the collider it may still be ground
const GROUND_SINK_MAX := 0.40           ## ... and how far below
const GROUND_NEAR := 6.0                ## Chunks this close to the firefighter are searched
const FOOT_GROUND_MASK := 1 | 2         ## Layer 1 (terrain, floors, hero stairs / AutoWalkFloors) | 2: always probed by foot IK
const HERO_LANDMARKS_NODE := "PortlandV16HeroLandmarks"
const HERO_EXACT_SUFFIXES: Array[String] = ["_Floors", "_Ramps", "_AutoWalkFloors"]  ## Hero Layer 1 bodies: exact drawn surface
const LIFT_RATE := 15.0                 ## 1/s, body height follows the drawn ground. The boots follow it exactly
# Burns. Skin is one thin layer that perfusion cools; turnouts are a heat store that starts to leak once it fills up.
const SKIN_REST_C := 34.0
const SKIN_PAIN_C := 44.0
const SKIN_BURN_1_C := 48.0
const SKIN_BURN_2_C := 55.0
const SKIN_BURN_3_C := 72.0
const SKIN_MAX_C := 95.0
const SKIN_HEAT_CAP := 1.45             ## kJ/(m2 K)
const SKIN_PERFUSION := 0.12            ## 1/s under load: 1.7 kW/m2 settles just under the pain threshold, as measured on people
const SKIN_RECOVERY := 0.35             ## 1/s once out of the heat
const CLOTH_LAG := 0.25                 ## s, station uniform warming through
const FLAME_FLUX := 42.0                ## kW/m2, the least that touching flame delivers
const TURNOUT_STORE := 130.0            ## kJ/m2 that full turnouts off air soak up
const TURNOUT_SHED := 0.022             ## 1/s of the stored heat is lost again to the air
const BURN_HP_MIN := 25.0               ## HP/s at the second-degree threshold ...
const BURN_HP_MAX := 40.0               ## ... and at third degree
const VEHICLE_IMPACT_MIN := 2.5         ## m/s
const PLAYER_MASS_KG := 116.0           ## Firefighter in turnouts with SCBA
const DOWN_FRICTION := 7.0              ## m/s2, turnout coat sliding over pavement
const RISE_TIME := 0.75
# Nozzle reaction & backdraft shockwave physical forces
const NOZZLE_DEFAULT_PSI := 100.0
const NOZZLE_REACTION_REF_LBF := 76.0   ## ~150 GPM @ 100 PSI on 1-3/4" fog nozzle (R = 0.0505 * GPM * sqrt(NP))
const NOZZLE_REACTION_MAX_LBF := 165.0  ## Heavy 2-1/2" 250+ GPM smooth-bore / high-PSI attack line ceiling
const NOZZLE_PUSH_SPEED_MAX := 1.55     ## Standing rearward pushback speed at peak 2-1/2" 250 GPM flow (m/s)
const NOZZLE_CROUCH_BRACE_MULT := 0.38  ## Kneeling / braced low crouch cuts nozzle pushback & recoil by ~62%
const BLAST_MAX_RANGE_M := 20.0
const BLAST_REF_DIST_M := 4.2
const BLAST_KNOCKDOWN_EFF_PA := 2600.0  ## Point-blank extreme overpressure triggers recoverable knockdown
const BLAST_VEL_DECAY := 5.8            ## Ground-friction decay of knockback velocity (1/s)
# Standalone NIST / NFPA 1971 fallback constants (used when RadiantHeatExposureEngine is not driving)
const NFPA_SAFE_FLUX := 2.5
const NFPA_FLASHOVER_FLUX := 20.0
const NFPA_TURNOUT_CAP_KJ := 900.0
const NFPA_CROUCH_HEAT_MULT := 0.18
enum Fall { NONE, FALLING, DOWN, RISING }

var world_data: WorldData
var audio_mgr: SimAudioManager

var is_active: bool = true
var input_blocked: bool = false:
	set(v):
		if v == input_blocked:
			return
		input_blocked = v
		_sync_input_edges()
var is_first_person: bool = false       ## Third person is the flagship mode
var is_mask_forced_1p: bool = false     ## Locked to First-Person while sealed on SCBA mask
var _pre_mask_first_person: bool = false
var is_roof_sounding_mode: bool = false ## Careful roof-sounding pace + periodic stride sounding signal
var is_god_mode: bool = false
var flashlight_on: bool = false

var walk_speed: float = 4.8
var sprint_speed: float = 8.6
var crouch_speed: float = 2.0
var aim_speed: float = 2.6
var spray_speed: float = 1.7
var jump_velocity: float = 6.2
var god_fly_speed: float = 42.0
var gravity_acc: float = 16.5

var look_yaw: float = 0.0
var look_pitch: float = -0.05
var force_superman_pose: bool = false

# --- V10 tool & world-object interaction ---
var equipped_tool_id: String = ""
var equipped_tool_name: String = ""
var carried_object: RigidBody3D = null
var is_crouching: bool = false          ## Read-only for other systems: use set_crouch() / toggle_crouch()
var is_aiming: bool = false
var is_spraying_hose: bool = false
var context_prompt: String = ""
var interact_consumed: bool = false     ## Set true inside an interact_requested handler to claim the key press
var last_impact: Dictionary = {}        ## Ray result of the latest tool strike; empty = hit nothing
var last_dropped_visual: Node3D = null  ## Valid during tool_dropped only
var require_mouse_capture: bool = true  ## Mouse buttons only act while the cursor is captured
var is_carrying_victim: bool = false    ## Read-only for other systems: use set_carrying_victim()
var is_sliding: bool:                   ## True during the sprint-to-crouch slide
	get:
		return _slide_t > 0.0
var smoke_state: Dictionary = {"in_upper_layer": false, "coughing": false, "visibility_obscure": 0.0, "thermal_stress": 0.0}
var external_camera: bool = false      ## True while Photo Mode or a scripted shot owns the view: never claim `current`
var camera_shoulder_side: float = 1.0   ## +1.0 right-shoulder (character left-of-center, default); -1.0 left-shoulder

var body_mesh: Node3D                   ## The visible firefighter (same node as `character`)
var character: CharacterRig
var head_pivot: Node3D
var cam_1p: Camera3D
var spring_3p: Node3D                   ## Shoulder pivot; the boom is solved in _solve_camera()
var cam_3p: Camera3D
var flashlight: SpotLight3D
var collider: CollisionShape3D

var _capsule: CapsuleShape3D
var _bob_t: float = 0.0
var _pole_sliding: bool = false
var _last_jump_press_ms: int = -10000
var _jump_was_pressed: bool = false
var _superman_frac: float = 0.0
var _body_yaw: float = 0.0              # World-space facing of the firefighter, independent of the camera
var _eye_y: float = EYE_STAND
var _crouch_toggle: bool = false
var _crouch_frac: float = 0.0           # 0 = standing capsule, 1 = crouched capsule
var _smoke_breath_t: float = 0.0        # Seconds of unprotected breathing in the upper layer
var _sprint_latch: bool = false
var _sprinting: bool = false
var _primary_down: bool = false
var _mouse_armed: bool = false
var _keys_prev: Dictionary = {}
var _b_held: float = 0.0
var _view_3p: float = 1.0               # 1 = third person, 0 = first person
var _raise_frac: float = 1.0            # Progress along anchor -> raised pivot (1 = unobstructed)
var _shoulder_len: float = SHOULDER_OFFSET.x
var _shoulder_signed: float = SHOULDER_X_WALK
var _shoulder_side_blend: float = 1.0
var _synced_tool_id: String = ""
var _boom_len: float = ARM_WALK         # Current camera distance behind the shoulder pivot
var _side: Vector3 = SHOULDER_OFFSET
var _arm_goal: float = ARM_WALK
var _probe: SphereShape3D
var _cam_snap: bool = false
var touch_mode: bool = false            ## Read-only for other systems: use set_touch_mode()
var _touch_move: Vector2 = Vector2.ZERO
var _touch_sprint: bool = false
var _touch_primary: bool = false
var _pad_look: Vector2 = Vector2.ZERO   # Smoothed right stick, -1..1
var _swing_v: Vector2 = Vector2.ZERO    # How fast the drawn view turns: yaw, pitch (rad/s)
var _fade_meshes: Array[GeometryInstance3D] = []
var _fade_tool: Node = null
var _fade: float = 0.0                  # 0 = solid body, 1 = hidden
var _fov: float = FOV_WALK
var _cam_lag: Vector3 = Vector3.ZERO
var _cam_y: float = 0.0
var _pos_prev: Vector3 = Vector3.ZERO
var _pos_cur: Vector3 = Vector3.ZERO
var _aim_point: Vector3 = Vector3.ZERO
var _prompt_t: float = 0.0
var _pickup_candidate: RigidBody3D = null
var _carry_saved: Dictionary = {}
var _carry_offset: Transform3D = Transform3D.IDENTITY
var _carry_blend: float = 0.0
var _carry_from: Transform3D = Transform3D.IDENTITY
# Steps: the capsule moves at once, body and camera follow through these offsets (per physics tick, interpolated to draw)
var _step_smooth_y: float = 0.0
var _step_smooth_prev: float = 0.0
var _step_nudge: Vector3 = Vector3.ZERO
var _step_nudge_prev: Vector3 = Vector3.ZERO
var _step_roll_t: float = 0.0           # Still rolling over the edge of the last step
var _step_down_t: float = 0.0           # Dropping off a curb, not falling
var _step_col: KinematicCollision3D = KinematicCollision3D.new()
var _stair_cadence_t: float = 0.0       # Active flight timer: softens eye-height damping over successive risers
var _stair_blend: float = 0.0           # 0 flat ground .. 1 smooth stair-flight weight-transfer glide
var _stair_stride_phase: float = 0.0    # Subtle planted stride weight-transfer phase over individual risers
var _stair_dir_sign: float = 0.0        # +1 ascending stairs, -1 descending stairs
var _was_on_floor_prev: bool = true
var _pre_land_vy: float = 0.0
var _wants_move: bool = false
var _resting: bool = false
var _rest_pos: Vector3 = Vector3.ZERO
var _coyote_t: float = 0.0
var _air_t: float = 0.0
var _jump_buf_t: float = 0.0
var _slide_t: float = 0.0
var _slide_v0: float = 0.0
var _slide_dir: Vector3 = Vector3.FORWARD
var _drive_v: Vector3 = Vector3.ZERO     # Speed at which something else is moving the body (showcase clips, scripted walks)
var _drive_lag: Vector3 = Vector3.ZERO   # Where it is still drawn, relative to where it was put
var _drive_t: float = INF                # Since the last such move
var _drive_every: float = 0.016
var _turn_v: float = 0.0                # Body yaw velocity (rad/s)
var _victim_w: float = 0.0
var _view_yaw: float = 0.0              # Damped view angles; look_yaw / look_pitch stay the exact input
var _view_pitch: float = 0.0
var _boom_slack: float = 0.0            # How far past the boom goal the lens may trail without touching anything
var _boom_hold: float = 0.0
var _boom_ramp: float = 1.0
var _side_hold: float = 0.0
var _side_ramp: float = 1.0
var _cam_shake_t: float = 0.0           # Trauma, 0..1
var _kick: Vector3 = Vector3.ZERO       # Under-damped recoil: pitch, yaw, roll (rad)
var _kick_v: Vector3 = Vector3.ZERO
var _shake_clock: float = 0.0
var _hose_shake_w: float = 0.0
var _impact_age: float = 1.0
var _impact_strength: float = 0.0
# V15F roof sounding, floor collapse fall-through & exertion/PASS state
var _sounding_stride_accum: float = 0.0
var _sounding_prev_pos: Vector3 = Vector3.ZERO
var _sounding_pos_valid: bool = false
var _collapse_drop_active: bool = false
var _collapse_target_y: float = 0.0
var _collapse_timer: float = 0.0
var _collapse_saved_mask: int = 1 | 2 | 4 | 16
var _collapse_awaiting_landing: bool = false
var _collapse_land_grace: float = 0.0
var _stumble_t: float = 0.0
var _exertion_01: float = 0.0
var _tool_exertion_impulse: float = 0.0
var _recent_look_delta_rad: float = 0.0
var _pass_motion_grace: float = 0.0
var _exertion_prev_pos: Vector3 = Vector3.ZERO
var _exertion_pos_valid: bool = false
var _frame_speed_mps: float = 0.0
# --- Injury: thermal burns & blunt trauma (read-only for other systems) ---
var health_pct: float = 100.0
var skin_temp_c: float = SKIN_REST_C    ## Hottest patch of skin
var turnout_soak_pct: float = 0.0       ## Heat stored in the gear. It starts to come through at about half
var thermal_flux_kwm2: float = 0.0      ## On the outside of whatever is worn
var effective_flux_kwm2: float = 0.0    ## Posture-adjusted radiant/convective flux (drops sharply below neutral plane)
var gear_weight_lb: float = BUNKER_GEAR_FULL_LB ## Live carried bunker gear + SCBA weight (0 lb uniform .. 65 lb full turnouts)
var is_incapacitated: bool = false
var burn_degree: int = 0                ## 0 none, 1 first, 2 second, 3 third. Burns stay until revive_or_reset_health()
var turnout_ctrl: Node = null           ## Set by TurnoutDonningController.setup(). Without one, full turnouts are assumed
var incapacitation_cause: String = ""
var last_impact_speed_mps: float = 0.0
# --- Live NIST / NFPA 1971 physiology, smoke toxicity & physical fireground forces ---
var core_temp_c: float = 37.0
var shell_temp_c: float = 20.0
var moisture_barrier_temp_c: float = 26.0
var liner_temp_c: float = 31.0
var stored_energy_kj_m2: float = 0.0
var steam_scald_kw_m2: float = 0.0
var thermal_zone: String = "SAFE"
var cohb_pct: float = 0.8
var hcn_fed: float = 0.0
var heart_rate_bpm: float = 68.0
var breath_rate_bpm: float = 14.0
var scba_rmv_lpm: float = 40.0
var rehab_active: bool = false
var vision_blur_01: float = 0.0
var dizziness_01: float = 0.0
var nozzle_psi: float = 0.0
var nozzle_gpm: float = 0.0
var nozzle_diameter_in: float = 1.75
var nozzle_reaction_lbf: float = 0.0
var nozzle_reaction_01: float = 0.0
var nozzle_brace_stability: float = 0.0 ## 0 standing upright .. 1 kneeling/crouched braced on attack line
var _was_spraying_prev: bool = false
var _nozzle_override_age: float = INF
var _nozzle_dir_world: Vector3 = Vector3.FORWARD
var _blast_vel: Vector3 = Vector3.ZERO
var _blast_dedup_ms: int = -10000
var _blast_dedup_origin: Vector3 = Vector3.INF
var _phys_engine_age: float = INF
var _last_in_smoke_flag: bool = false
var _last_neutral_plane_y: float = 1.25
var _last_on_air_flag: bool = false
var _sibling_hose_sys: Node = null
var _sibling_pump_panel: Node = null
var _sibling_fire_eng: Node = null
var _sibling_heat_eng: Node = null
var _sibling_scan_cd: float = 0.0
var _backdraft_bound: bool = false
var _hypoxia_vignette: float = 0.0
var _dizzy_clock: float = 0.0
var _toxic_cough_cd: float = 0.0
var _skin_flux: float = 0.0             # What reaches the skin, kW/m2
var _soak_kj: float = 0.0
var _heat_age: float = INF              # Since the last exposure call
var _burn_emit_t: float = 0.0
var _sizzle_t: float = 0.0
var _groan_t: float = 0.0
var _flinch_t: float = 0.0
var _revive_grace: float = 0.0          # Dragged clear: no new injuries for a moment after [R]
var _knockdown_timer: float = 0.0
var _impact_cd: float = 0.0
var _fall_state: int = Fall.NONE
var _fall_t: float = 0.0
var _fall_dur: float = 1.0
var _fall_turns: float = 0.0            # Whole somersaults before coming to rest
var _fall_dir: Vector3 = Vector3.FORWARD   # Where the head ends up
var _fall_roll: float = 0.0             # About the long axis, so that they come to rest on chest or back and not on edge
var _fall_normal: Vector3 = Vector3.UP
var _fall_landed: bool = false
var _view_roll: float = 0.0
var _pain: float = 0.0                  # Vignette strength, eased
var _impact_flash: float = 0.0
var _pain_clock: float = 0.0
var _hurt_rect: ColorRect
var _hurt_mat: ShaderMaterial
var _down_banner: Label
var _hurt_players: Array[AudioStreamPlayer] = []
var _hurt_idx: int = 0
var _hurt_wavs: Dictionary = {}
# --- Drawn ground under the boots ---
var _ground_all: Array[Dictionary] = []     # {mesh, xf, inv, box, up, terrain, tris}
var _ground_near: Array[Dictionary] = []
var _ground_near_at: Vector3 = Vector3.INF
var _ground_retry: float = 0.0
var _ground_kind: Dictionary = {}           # collider instance id -> 0 exact, 1 terrain, 2 Station 9 pad
var _lift: float = 0.0                      # Drawn ground minus the height of the body, eased
var _lift_prev: float = 0.0
var _lift_snap: bool = true


func _ready() -> void:
	name = "Player_Firefighter"
	add_to_group(&"touch_player")
	# Layer 4 (bit 8 = Player); Mask 1 (Terrain/Floors) | 2 (Buildings/Walls/Roofs) | 4 (Vehicles!) | 16 (Props/Trees/Lockers!)
	collision_layer = 8
	collision_mask = 1 | 2 | 4 | 16
	floor_max_angle = deg_to_rad(54.0)
	floor_snap_length = STEP_MAX + 0.02
	safe_margin = 0.02

	collider = CollisionShape3D.new()
	_capsule = CapsuleShape3D.new()
	_capsule.radius = 0.28
	_capsule.height = CAPSULE_STAND
	collider.shape = _capsule
	collider.position = Vector3(0.0, CAPSULE_STAND * 0.5, 0.0)
	add_child(collider)

	# ARTICULATED PF&R HERO FIREFIGHTER
	character = CharacterRig.new()
	character.foot_ground_exclude = [get_rid()]
	character.foot_ground_mask = FOOT_GROUND_MASK              # Boots plant on Layer 1 hero treads from the first frame
	character.ground_refiner = _drawn_ground
	character.tool_hit_apex.connect(_on_tool_hit_apex)
	character.footstep.connect(_on_footstep)
	body_mesh = character
	add_child(character)
	body_mesh.name = "FirefighterVisual"

	head_pivot = Node3D.new()
	head_pivot.position = Vector3(0.0, EYE_STAND, 0.0)
	add_child(head_pivot)

	cam_1p = Camera3D.new()
	cam_1p.name = "Player_Cam_1P"
	cam_1p.cull_mask = 1 | 2 | 8
	cam_1p.fov = FOV_1P
	cam_1p.near = 0.12
	cam_1p.far = 6500.0
	head_pivot.add_child(cam_1p)

	flashlight = SpotLight3D.new()
	flashlight.light_color = Color(1.0, 0.96, 0.88)
	flashlight.light_energy = 0.0
	flashlight.spot_range = 42.0
	flashlight.spot_angle = 30.0
	flashlight.light_volumetric_fog_energy = 2.2
	cam_1p.add_child(flashlight)

	# OVER-THE-RIGHT-SHOULDER CAMERA. Solved every rendered frame instead of by a SpringArm3D, which only updates on
	# physics ticks and therefore let a fast turn swing the camera through a wall between two ticks.
	_probe = SphereShape3D.new()
	spring_3p = Node3D.new()
	spring_3p.name = "Shoulder_Pivot"
	spring_3p.position = SHOULDER_OFFSET
	head_pivot.add_child(spring_3p)

	cam_3p = Camera3D.new()
	cam_3p.name = "Player_Cam_3P"
	cam_3p.cull_mask = 1 | 2 | 8
	cam_3p.fov = FOV_WALK
	cam_3p.near = 0.05                                            # Near-plane corners stay within CAM_MARGIN, even ultrawide
	cam_3p.far = 6500.0
	spring_3p.add_child(cam_3p)

	_build_hurt_feedback()
	_body_yaw = look_yaw
	_reset_interpolation()
	update_camera_and_mesh()


# =============================================================================
# STATE & VIEW API
# =============================================================================

func set_active(active: bool) -> void:
	is_active = active
	visible = active
	collider.disabled = (not active) or is_god_mode
	_primary_down = false
	_mouse_armed = false
	is_spraying_hose = false
	is_aiming = false
	_clear_touch_input()
	if active:
		_body_yaw = look_yaw
		_reset_interpolation()
		update_camera_and_mesh()
	else:
		_cancel_collapse_drop()
		if not is_incapacitated:
			_end_fall()
		_hurt_rect.visible = false
		_down_banner.visible = false
		cam_1p.current = false
		cam_3p.current = false
		context_prompt = ""
		if carried_object:
			drop_carried_object()


## Smoothly blends between the shoulder camera and the firefighter's eyes.
## While sealed in an SCBA mask (`is_mask_forced_1p`), First-Person view stays locked.
func toggle_perspective() -> void:
	if is_mask_forced_1p:
		is_first_person = true
		_view_3p = 0.0
		if is_active:
			if not external_camera and cam_1p != null and cam_3p != null:
				cam_1p.current = true
				cam_3p.current = false
			if character != null and body_mesh != null:
				_update_body_visibility()
		return
	is_first_person = not is_first_person
	if not is_active:
		return
	if not is_first_person and not external_camera:
		cam_3p.current = true


## Locks the camera into First-Person when wearing a sealed SCBA facepiece, saving and restoring prior view cleanly.
func force_first_person_mask(enabled: bool) -> void:
	if enabled:
		if not is_mask_forced_1p:
			_pre_mask_first_person = is_first_person
		is_mask_forced_1p = true
		is_first_person = true
		_view_3p = 0.0
		if is_active:
			if not external_camera and cam_1p != null and cam_3p != null:
				cam_1p.current = true
				cam_3p.current = false
			if character != null and body_mesh != null:
				_update_body_visibility()
	else:
		if not is_mask_forced_1p:
			return
		is_mask_forced_1p = false
		is_first_person = _pre_mask_first_person
		if is_active:
			if not is_first_person:
				if not external_camera and cam_3p != null and cam_1p != null:
					cam_3p.current = true
					cam_1p.current = false
			else:
				_view_3p = 0.0
				if not external_camera and cam_1p != null and cam_3p != null:
					cam_1p.current = true
					cam_3p.current = false
			if character != null and body_mesh != null:
				_update_body_visibility()


## Enables careful roof-sounding movement pacing (2.35 m/s walk, 3.6 m/s urgent) and emits `sounding_stride_step`
## every 0.78 m of grounded horizontal travel so roof sounding checks the deck ahead of each step.
func set_roof_sounding_mode(enabled: bool) -> void:
	if enabled == is_roof_sounding_mode:
		return
	is_roof_sounding_mode = enabled
	_sounding_stride_accum = 0.0
	_sounding_pos_valid = enabled and is_inside_tree()
	if _sounding_pos_valid:
		_sounding_prev_pos = global_position


## Cleanly drops the firefighter through a collapsed roof or upper floor down to `target_drop_y` without Jolt snagging.
## Briefly bypasses floor/roof layers (1 | 2) while above `target_drop_y + 0.35` (max safety timer 0.85 s),
## then restores full collision with a landing camera impact jolt and brief 0.55 s stumble recovery.
func trigger_floor_collapse_drop(target_drop_y: float) -> void:
	if is_god_mode:
		set_god_mode(false)
	_pole_sliding = false
	_slide_t = 0.0
	_coyote_t = 0.0
	_jump_buf_t = 0.0
	_resting = false
	_step_roll_t = 0.0
	_step_down_t = 0.0
	if not _collapse_drop_active:
		_collapse_saved_mask = collision_mask
	_collapse_target_y = target_drop_y
	_collapse_timer = COLLAPSE_MAX_DURATION_SEC
	_collapse_awaiting_landing = false
	_collapse_land_grace = 0.0
	velocity.y = minf(velocity.y, -2.6)
	var cur_y := global_position.y if is_inside_tree() else position.y
	if cur_y > _collapse_target_y + COLLAPSE_RELEASE_MARGIN_M:
		_collapse_drop_active = true
		collision_mask = _collapse_saved_mask & ~COLLAPSE_BYPASS_MASK
	else:
		_collapse_drop_active = false
		collision_mask = _collapse_saved_mask
		_apply_collapse_landing_impact()


func _cancel_collapse_drop() -> void:
	if _collapse_drop_active:
		collision_mask = _collapse_saved_mask
	_collapse_drop_active = false
	_collapse_awaiting_landing = false
	_collapse_timer = 0.0
	_collapse_land_grace = 0.0
	_stumble_t = 0.0


func _apply_collapse_landing_impact() -> void:
	_stumble_t = COLLAPSE_STUMBLE_SEC
	_sprinting = false
	_sprint_latch = false
	_jump_buf_t = 0.0
	_kick_v += Vector3(-1.35, randf_range(-0.35, 0.35), randf_range(-0.48, 0.48))
	_cam_shake_t = minf(1.0, _cam_shake_t + 0.85)
	if character != null and character.has_method("apply_impact_recoil"):
		character.apply_impact_recoil(1.35)
	register_tool_exertion(0.55)


## Records physical work impulse from a tool swing, forcible entry blow, vent cut, or heavy impact.
func register_tool_exertion(impulse: float = 0.45) -> void:
	var add_val := maxf(0.0, impulse)
	if add_val <= 0.0:
		return
	_tool_exertion_impulse = clampf(_tool_exertion_impulse + add_val, 0.0, 1.5)
	_pass_motion_grace = maxf(_pass_motion_grace, 0.35)
	_exertion_01 = clampf(maxf(_exertion_01, _compute_instant_exertion()), 0.0, 1.0)


## Live exertion and NFPA 1982 PASS accelerometer motion snapshot for SCBA air consumption & PASS alarm logic.
func get_exertion_snapshot() -> Dictionary:
	var climbing := _is_climbing_now()
	var shown := get_shown_velocity()
	var vel_spd := Vector2(shown.x, shown.z).length()
	if climbing:
		vel_spd = maxf(vel_spd, maxf(absf(shown.y), _frame_speed_mps))
	elif _collapse_drop_active:
		vel_spd = maxf(vel_spd, absf(velocity.y))
	else:
		vel_spd = maxf(vel_spd, _frame_speed_mps if _frame_speed_mps < 14.0 else 0.0)
	var tool_active := character != null and character.is_tool_action_active()
	var moving_for_pass := (
		vel_spd > PASS_SPEED_THRESHOLD_MPS
		or _recent_look_delta_rad > PASS_LOOK_THRESHOLD_RAD
		or _tool_exertion_impulse > 0.08
		or is_spraying_hose
		or tool_active
		or _pass_motion_grace > 0.0
	)
	var inst_ex := _compute_instant_exertion(vel_spd, climbing)
	var out_ex := clampf(maxf(_exertion_01, inst_ex * 0.85) if is_active else 0.0, 0.0, 1.0)
	return {
		"exertion_01": out_ex,
		"speed_mps": vel_spd,
		"sprinting": _sprinting,
		"climbing": climbing,
		"carrying_victim": is_carrying_victim,
		"is_moving_for_pass": moving_for_pass,
		"tool_impulse": clampf(_tool_exertion_impulse, 0.0, 1.0),
	}


func _is_climbing_now() -> bool:
	if not is_active or is_god_mode:
		return false
	if is_inside_tree() and not is_physics_processing():
		return true
	return (_step_roll_t > 0.0 and velocity.y > 0.25) or (_stair_blend > 0.25 and _stair_dir_sign > 0.0)


## Live carried bunker-gear + SCBA weight fraction: 0.0 = PF&R station uniform (0 lb), 1.0 = full 65-lb turnouts + SCBA.
func _gear_weight_frac() -> float:
	if is_instance_valid(turnout_ctrl):
		if turnout_ctrl.has_method("get_thermal_protection"):
			var p: Dictionary = turnout_ctrl.call("get_thermal_protection")
			var lb := 0.0
			if bool(p.get("pants", false)): lb += 14.0
			if bool(p.get("coat", false)): lb += 13.0
			if bool(p.get("hood", false)): lb += 1.0
			if bool(p.get("helmet", false)): lb += 4.0
			if bool(p.get("facepiece", false)): lb += 1.5
			if bool(p.get("scba", false)): lb += 31.5
			return clampf(lb / BUNKER_GEAR_FULL_LB, 0.0, 1.0)
		var in_t: Variant = turnout_ctrl.get("is_in_turnouts")
		if in_t != null:
			return 1.0 if bool(in_t) else 0.0
	return 1.0


## Read-only biomechanics & nozzle-bracing telemetry for HUD/verification.
func get_biomechanics_state() -> Dictionary:
	var gw := _gear_weight_frac()
	return {
		"gear_weight_frac": gw,
		"gear_weight_lb": gw * BUNKER_GEAR_FULL_LB,
		"ground_accel": GROUND_ACCEL * lerpf(UNIFORM_ACCEL_MULT, BUNKER_ACCEL_MULT, gw),
		"ground_decel": GROUND_DECEL * lerpf(UNIFORM_DECEL_MULT, BUNKER_DECEL_MULT, gw),
		"speed_agility_mult": lerpf(UNIFORM_AGILITY_SPEED_MULT, 1.0, gw),
		"stair_blend": _stair_blend,
		"stair_dir_sign": _stair_dir_sign,
		"below_neutral_plane": _last_in_smoke_flag and is_below_smoke_layer(_last_neutral_plane_y),
		"nozzle_diameter_in": nozzle_diameter_in,
		"nozzle_reaction_lbf": nozzle_reaction_lbf,
		"nozzle_brace_stability": nozzle_brace_stability,
		"effective_flux_kwm2": effective_flux_kwm2,
	}


func _compute_instant_exertion(speed_override: float = -1.0, climbing_override: Variant = null) -> float:
	if not is_active:
		return 0.0
	var climbing: bool = _is_climbing_now() if climbing_override == null else bool(climbing_override)
	var spd := speed_override
	if spd < 0.0:
		var shown := get_shown_velocity()
		spd = Vector2(shown.x, shown.z).length()
		if climbing:
			spd = maxf(spd, maxf(absf(shown.y), _frame_speed_mps))
	# Calibrated to 3M Scott 45-min SCBA RMV curve:
	#   - Idle (0.00): 40 L/min (~45 min bottle)
	#   - Steady walking in 65-lb turnouts (~0.16): ~47.4 L/min (~38 min bottle)
	#   - Low-crawling below smoke neutral plane (~0.28): steadier controlled air (~31 min)
	#   - Heavy interior firefighting (hoseline + tools + heat stress ~0.65..0.80): ~85..98 L/min (~18..22 min bottle)
	var gw := _gear_weight_frac()
	var gear_work_mult := lerpf(0.75, 1.0, gw)
	var below_np := _last_in_smoke_flag and is_below_smoke_layer(_last_neutral_plane_y)
	var ex := 0.0
	if is_crouching and spd > 0.15:
		ex += clampf(spd / maxf(crouch_speed, 0.5), 0.0, 1.0) * 0.28 * gear_work_mult
	elif spd > 0.15:
		var walk_frac := clampf(spd / maxf(walk_speed, 0.5), 0.0, 1.0)
		var sprint_frac := clampf((spd - walk_speed) / maxf(sprint_speed - walk_speed, 0.5), 0.0, 1.0)
		ex += (walk_frac * 0.16 + sprint_frac * 0.40) * gear_work_mult
	if _sprinting:
		ex += 0.16 * gear_work_mult
	if climbing:
		ex += 0.34 * lerpf(0.72, 1.0, gw)
	if is_carrying_victim:
		ex += 0.42 if spd < 0.2 else 0.56
	if is_instance_valid(carried_object):
		ex += clampf(carried_object.mass / 80.0, 0.10, 0.26)
	if is_spraying_hose:
		# Bracing low on a 1-3/4" or 2-1/2" line saves muscular stabilization energy vs fighting recoil upright
		var brace_relief := lerpf(0.0, 0.05, nozzle_brace_stability)
		ex += maxf(0.16, lerpf(0.22, 0.36, nozzle_reaction_01) - brace_relief)
	elif equipped_tool_id == HOSELINE and spd > 0.2:
		ex += 0.12  # Dragging a charged or uncharged attack line increases interior workload
	# Avoid double-counting the hose's own 0.25 PASS-motion tool floor on top of spraying exertion
	var extra_tool_imp := maxf(0.0, _tool_exertion_impulse - (0.25 if is_spraying_hose else 0.0))
	ex += clampf(extra_tool_imp, 0.0, 1.0) * 0.38
	# Thermal heat-stress breathing load: standing above z_np spikes respiration; crouching below z_np stays steady!
	var heat_posture_mult := 0.28 if below_np else 1.0
	var heat_load := maxf(float(smoke_state.get("thermal_stress", 0.0)), clampf(turnout_soak_pct * 0.01, 0.0, 1.0))
	var flux_load := clampf((effective_flux_kwm2 - 3.5) / 14.0, 0.0, 1.0)
	ex += (heat_load * 0.12 + flux_load * 0.08) * heat_posture_mult + clampf((core_temp_c - 37.3) * 0.10, 0.0, 0.14)
	return clampf(ex, 0.0, 1.0)


func _update_exertion_telemetry(delta: float) -> void:
	if delta <= 0.0:
		return
	var cur_p := global_position if is_inside_tree() else position
	if _exertion_pos_valid:
		var dp := cur_p.distance_to(_exertion_prev_pos)
		_frame_speed_mps = (dp / delta) if dp < 1.5 else 0.0
	else:
		_frame_speed_mps = 0.0
		_exertion_pos_valid = true
	_exertion_prev_pos = cur_p

	_tool_exertion_impulse = maxf(0.0, _tool_exertion_impulse - 0.38 * delta)
	if is_spraying_hose:
		_tool_exertion_impulse = maxf(_tool_exertion_impulse, 0.25)
	_recent_look_delta_rad *= exp(-3.5 * delta)
	if _recent_look_delta_rad < 0.0005:
		_recent_look_delta_rad = 0.0
	_pass_motion_grace = maxf(0.0, _pass_motion_grace - delta)

	var target := _compute_instant_exertion()
	var rate := 2.8 if target > _exertion_01 else 0.65
	_exertion_01 = clampf(lerpf(_exertion_01, target, 1.0 - exp(-rate * delta)), 0.0, 1.0)


## Swaps over-the-shoulder side (+1.0 right-shoulder / character-left <-> -1.0 left-shoulder / character-right).
func swap_camera_shoulder() -> float:
	camera_shoulder_side = -1.0 if camera_shoulder_side >= 0.0 else 1.0
	return camera_shoulder_side


func set_god_mode(enabled: bool) -> void:
	if enabled and is_incapacitated:
		return
	if enabled:
		_end_fall()
		_cancel_collapse_drop()
	is_god_mode = enabled
	collider.disabled = (not is_active) or is_god_mode
	velocity = Vector3.ZERO
	_clear_ground_state()
	if is_god_mode:
		_crouch_toggle = false
		_set_crouched(false)
		_apply_capsule(0.0)
	else:
		_superman_frac = 0.0
		if world_data:
			var min_y := world_data.sample_height(global_position.x, global_position.z) + 0.12
			if global_position.y < min_y:
				global_position.y = min_y


func toggle_god_mode() -> void:
	set_god_mode(not is_god_mode)


func toggle_flashlight() -> void:
	flashlight_on = not flashlight_on
	flashlight.light_energy = 7.5 if flashlight_on else 0.0


## Crouch or stand up (HUD button, controller, scripted scenes). Standing waits until there is room overhead.
func set_crouch(active: bool) -> void:
	if is_god_mode or _pole_sliding:
		return
	_crouch_toggle = active
	_set_crouched(active)


## Returns the stance after the call: still true when something overhead keeps the firefighter down.
func toggle_crouch() -> bool:
	set_crouch(not is_crouching)
	return is_crouching


## World height of the eyes and airway, following the smooth crouch transition (without head bob).
func get_head_world_y() -> float:
	return (global_position.y if is_inside_tree() else position.y) + _eye_y


## True while the firefighter's face is in the clear air under a smoke layer whose underside is at world height
## `smoke_floor_y`.
func is_below_smoke_layer(smoke_floor_y: float) -> bool:
	return get_head_world_y() < smoke_floor_y


## Call once per frame. `smoke_neutral_plane_y` is the world height of the smoke interface. Returns (and keeps in
## `smoke_state`): in_upper_layer, coughing, visibility_obscure 0..1 and thermal_stress 0..1. SCBA stops the coughing,
## but neither clears the view nor takes away the heat: only getting low does.
func update_smoke_exposure(in_smoke: bool, smoke_neutral_plane_y: float, on_air: bool, delta: float) -> Dictionary:
	_last_in_smoke_flag = in_smoke
	_last_neutral_plane_y = smoke_neutral_plane_y
	_last_on_air_flag = on_air
	var head_y := get_head_world_y()
	var depth := 0.0
	if in_smoke:
		depth = smoothstep(smoke_neutral_plane_y - SMOKE_LAYER_BLEND, smoke_neutral_plane_y + SMOKE_LAYER_BLEND, head_y)
	var below_np := in_smoke and head_y < smoke_neutral_plane_y
	var upper := in_smoke and not below_np
	_smoke_breath_t = _smoke_breath_t + delta if upper and not on_air else maxf(0.0, _smoke_breath_t - delta * 2.0)
	_smoke_breath_t = minf(_smoke_breath_t, 2.0)
	var obscure_goal := lerpf(0.14, 0.94, depth) if in_smoke else 0.0
	var cur_stress := float(smoke_state.get("thermal_stress", 0.0))
	var next_stress := cur_stress
	if not in_smoke:
		next_stress = maxf(0.0, cur_stress - 0.095 * delta)
	elif below_np:
		# Crouching / low-crawling below the smoke neutral plane visibly cools thermal stress toward a safe low floor
		next_stress = lerpf(cur_stress, 0.14, 1.0 - exp(-1.6 * delta))
	else:
		next_stress = clampf(cur_stress + lerpf(0.025, 0.135, depth) * delta, 0.0, 1.0)
	var toxic_cough := (cohb_pct >= 8.0 and not on_air)
	smoke_state = {
		"in_upper_layer": upper,
		"below_neutral_plane": below_np,
		"head_clearance_m": smoke_neutral_plane_y - head_y,
		"heat_protection_mult": lerpf(NFPA_CROUCH_HEAT_MULT, 1.0, depth) if in_smoke else 1.0,
		"coughing": (not on_air and _smoke_breath_t > 0.45) or toxic_cough,
		"visibility_obscure": clampf(maxf(lerpf(float(smoke_state["visibility_obscure"]), obscure_goal, 1.0 - exp(-6.0 * delta)), vision_blur_01 * 0.65), 0.0, 1.0),
		"thermal_stress": clampf(next_stress, 0.0, 1.0),
		"cohb_pct": cohb_pct,
		"vision_blur_01": vision_blur_01,
		"dizziness_01": dizziness_01,
	}
	return smoke_state.duplicate()


## Explicit nozzle flow telemetry setter for external hydraulic systems or tests.
func set_nozzle_flow_state(psi: float, gpm: float = -1.0, diameter_in: float = -1.0) -> void:
	nozzle_psi = maxf(psi, 0.0)
	nozzle_gpm = maxf(gpm, 0.0) if gpm >= 0.0 else (150.0 * sqrt(nozzle_psi / 100.0) if nozzle_psi > 0.5 else 0.0)
	if diameter_in > 0.0:
		nozzle_diameter_in = diameter_in
	else:
		nozzle_diameter_in = 2.5 if nozzle_gpm >= 210.0 else 1.75
	_nozzle_override_age = 0.0


## Backdraft shockwave stagger / knockback impulse from an erupting doorway or vent.
## Physically shoves the firefighter away & rattles the camera through move_and_slide() so walls/floors are never clipped!
func apply_blast_impulse(origin: Vector3, peak_pa: float) -> Dictionary:
	var result := {"applied": false, "dist_m": INF, "effective_pa": 0.0, "impulse_mps": 0.0, "staggered": false, "knocked_down": false}
	if not is_active or is_god_mode or peak_pa <= 50.0 or not origin.is_finite():
		return result
	var now_ms := Time.get_ticks_msec()
	if now_ms - _blast_dedup_ms < 250 and _blast_dedup_origin.distance_to(origin) < 2.0:
		return result
	_blast_dedup_ms = now_ms
	_blast_dedup_origin = origin

	var pos := global_position if is_inside_tree() else position
	var delta_v := pos - origin
	var dist := delta_v.length()
	result["dist_m"] = dist
	if dist > BLAST_MAX_RANGE_M:
		return result

	# Distance-attenuated shockwave overpressure (Pa)
	var eff_pa := peak_pa / (1.0 + pow(dist / BLAST_REF_DIST_M, 1.85))
	result["effective_pa"] = eff_pa
	if eff_pa < 120.0:
		return result

	var away := Vector3(delta_v.x, 0.0, delta_v.z)
	if away.length_squared() < 0.01:
		away = -_body_forward()
	else:
		away = away.normalized()

	# Crouching low reduces frontal wind-sail area (~28% less blast impulse)
	var stance_mult := 0.72 if is_crouching else 1.0
	var sev := clampf(eff_pa / 3200.0, 0.08, 1.35)
	var impulse_mps := clampf(sqrt(eff_pa / 145.0) * 1.45 * stance_mult, 1.4, 10.5)
	result["applied"] = true
	result["impulse_mps"] = impulse_mps

	# Inject wall-safe horizontal knockback through _blast_vel & velocity (resolved by move_and_slide!)
	_blast_vel = (_blast_vel + away * impulse_mps).limit_length(10.5)
	velocity.x += away.x * impulse_mps * 0.55
	velocity.z += away.z * impulse_mps * 0.55
	if eff_pa >= 1400.0 and is_on_floor():
		velocity.y = maxf(velocity.y, clampf((eff_pa - 1200.0) / 1800.0, 0.4, 1.6))
	_resting = false
	_slide_t = 0.0
	_sprinting = false
	_sprint_latch = false

	# Stagger recovery & camera shockwave rattle
	var stumble_dur := clampf(0.32 + 0.55 * sev, 0.30, 0.95)
	_stumble_t = maxf(_stumble_t, stumble_dur)
	result["staggered"] = true

	var local_away := away.rotated(Vector3.UP, -look_yaw)
	var kick_scale := clampf(0.45 + 0.95 * sev, 0.4, 1.55)
	_kick_v += Vector3(-0.95 * kick_scale, -0.55 * local_away.x * kick_scale, (-0.65 * local_away.x + randf_range(-0.28, 0.28)) * kick_scale)
	_cam_shake_t = minf(1.0, _cam_shake_t + clampf(0.45 + 0.55 * sev, 0.45, 1.0))
	_impact_flash = maxf(_impact_flash, clampf(0.18 + 0.45 * sev, 0.18, 0.72))
	if character != null and character.has_method("apply_impact_recoil"):
		character.apply_impact_recoil(clampf(0.75 + 0.9 * sev, 0.6, 2.0))
	_play_hurt("thud", clampf(-11.0 + 7.5 * sev, -10.0, -1.5), clampf(0.95 - 0.12 * sev, 0.78, 1.0))
	register_tool_exertion(clampf(0.35 + 0.35 * sev, 0.35, 0.85))

	# Standing directly in front of an erupting high-pressure doorway knocks the firefighter off their feet (recoverable)
	if eff_pa >= BLAST_KNOCKDOWN_EFF_PA and not is_crouching and not is_down() and _revive_grace <= 0.0:
		if is_instance_valid(carried_object):
			drop_carried_object()
		_blast_vel = Vector3.ZERO
		velocity = away * clampf(impulse_mps * 0.78, 3.8, 9.0) + Vector3.UP * clampf(1.5 + 0.9 * sev, 1.5, 2.8)
		_knockdown_timer = clampf(1.35 + 0.45 * sev, 1.35, 2.2)
		_start_fall(away, clampf(2.0 * velocity.y / gravity_acc + 0.18, 0.45, 0.95), 0.0)
		result["knocked_down"] = true
		if not is_incapacitated:
			var blast_dmg := clampf((eff_pa - BLAST_KNOCKDOWN_EFF_PA) / 140.0 + 8.0, 8.0, 22.0)
			health_pct = maxf(1.0, health_pct - blast_dmg)

	blast_shockwave_hit.emit(origin, peak_pa, eff_pa, bool(result["knocked_down"]))
	return result


## Receives live NIST / NFPA 1971 thermal, CO/HCN toxicity, HR & SCBA physiology snapshot from RadiantHeatExposureEngine.
func apply_physiology_snapshot(phys: Dictionary, delta: float) -> void:
	if phys.is_empty():
		return
	_phys_engine_age = 0.0
	thermal_zone = str(phys.get("thermal_zone", "SAFE"))
	shell_temp_c = float(phys.get("shell_temp_c", shell_temp_c))
	moisture_barrier_temp_c = float(phys.get("moisture_barrier_temp_c", moisture_barrier_temp_c))
	liner_temp_c = float(phys.get("liner_temp_c", liner_temp_c))
	stored_energy_kj_m2 = float(phys.get("stored_energy_kj_m2", stored_energy_kj_m2))
	turnout_soak_pct = float(phys.get("stored_energy_pct", turnout_soak_pct))
	_soak_kj = stored_energy_kj_m2
	steam_scald_kw_m2 = float(phys.get("steam_scald_kw_m2", 0.0))
	core_temp_c = float(phys.get("core_temp_c", core_temp_c))
	cohb_pct = float(phys.get("cohb_pct", cohb_pct))
	hcn_fed = float(phys.get("hcn_fed", hcn_fed))
	heart_rate_bpm = float(phys.get("heart_rate_bpm", heart_rate_bpm))
	breath_rate_bpm = float(phys.get("breath_rate_bpm", breath_rate_bpm))
	scba_rmv_lpm = float(phys.get("scba_rmv_lpm", scba_rmv_lpm))
	rehab_active = bool(phys.get("rehab_active", false))
	vision_blur_01 = float(phys.get("vision_blur_01", 0.0))
	dizziness_01 = float(phys.get("dizziness_01", 0.0))

	if is_god_mode or not is_active or _revive_grace > 0.0:
		return

	thermal_flux_kwm2 = float(phys.get("incident_flux_kw_m2", thermal_flux_kwm2))
	effective_flux_kwm2 = float(phys.get("effective_flux_kw_m2", thermal_flux_kwm2))
	_skin_flux = float(phys.get("skin_flux_kw_m2", _skin_flux))
	skin_temp_c = float(phys.get("skin_temp_c", skin_temp_c))
	burn_degree = maxi(burn_degree, int(phys.get("burn_degree", 0)))
	if thermal_flux_kwm2 > 0.1 or steam_scald_kw_m2 > 0.5:
		_heat_age = 0.0

	var dmg := float(phys.get("burn_damage_delta", 0.0))
	if dmg > 0.0 and not is_incapacitated:
		health_pct = maxf(0.0, health_pct - dmg)
		_emit_burn(delta)
		if health_pct <= 0.0:
			_incapacitate("thermal_burns")

	# Progressive CO / HCN toxic smoke incapacitation if player ignores going on air [O]
	if bool(phys.get("toxic_incapacitated", false)) and not is_incapacitated:
		health_pct = 0.0
		_incapacitate("toxic_smoke_inhalation")
	elif cohb_pct >= 12.0 and not bool(phys.get("on_air", false)) and bool(phys.get("in_smoke", false)):
		_toxic_cough_cd -= delta
		if _toxic_cough_cd <= 0.0:
			_toxic_cough_cd = randf_range(2.2, 3.6)
			_play_hurt("groan", lerpf(-16.0, -9.0, clampf(cohb_pct / 40.0, 0.0, 1.0)), randf_range(1.02, 1.14))
			_kick_v += Vector3(-0.18, randf_range(-0.10, 0.10), randf_range(-0.12, 0.12)) * clampf(0.35 + dizziness_01, 0.35, 1.1)


func _resolve_sibling_systems(delta: float) -> void:
	_sibling_scan_cd -= delta
	if _sibling_scan_cd > 0.0:
		return
	_sibling_scan_cd = 0.5
	var p := get_parent()
	if p == null:
		return
	if not is_instance_valid(_sibling_hose_sys):
		var hs: Variant = p.get("hose_system")
		if hs is Node and is_instance_valid(hs):
			_sibling_hose_sys = hs as Node
	if not is_instance_valid(_sibling_pump_panel):
		var pp: Variant = p.get("pump_panel")
		if pp is Node and is_instance_valid(pp):
			_sibling_pump_panel = pp as Node
	if not is_instance_valid(_sibling_heat_eng):
		var he: Variant = p.get("exposure_engine")
		if he is Node and is_instance_valid(he):
			_sibling_heat_eng = he as Node
		else:
			_sibling_heat_eng = p.get_node_or_null(^"RadiantHeatExposureEngine")
	if not is_instance_valid(_sibling_fire_eng):
		var fe: Variant = p.get("fire_engine")
		if fe is Node and is_instance_valid(fe):
			_sibling_fire_eng = fe as Node
	if is_instance_valid(_sibling_fire_eng) and not _backdraft_bound and _sibling_fire_eng.has_signal("backdraft_detonated"):
		_backdraft_bound = true
		_sibling_fire_eng.connect("backdraft_detonated", _on_backdraft_detonated)


func _on_backdraft_detonated(origin: Vector3, peak_pa: float) -> void:
	apply_blast_impulse(origin, peak_pa)


func _update_nozzle_reaction_state(delta: float) -> void:
	_nozzle_override_age += delta
	# Kneeling / low-crouch plants center of gravity and absorbs heavy 1-3/4" and 2-1/2" reaction torque
	var brace_goal := _crouch_frac if (not is_god_mode and _has_footing()) else 0.0
	nozzle_brace_stability = lerpf(nozzle_brace_stability, brace_goal, 1.0 - exp(-10.0 * delta))

	if not is_spraying_hose or is_god_mode or is_down():
		_was_spraying_prev = false
		nozzle_reaction_lbf = lerpf(nozzle_reaction_lbf, 0.0, 1.0 - exp(-10.0 * delta))
		nozzle_reaction_01 = lerpf(nozzle_reaction_01, 0.0, 1.0 - exp(-10.0 * delta))
		if nozzle_reaction_01 < 0.005:
			nozzle_reaction_01 = 0.0
			nozzle_reaction_lbf = 0.0
		return
	var psi := nozzle_psi
	var gpm := nozzle_gpm
	var diam_in := nozzle_diameter_in
	var exact_lbf := -1.0
	if _nozzle_override_age > 0.25:
		psi = 0.0
		gpm = 0.0
		diam_in = 1.75
		if is_instance_valid(_sibling_hose_sys) and _sibling_hose_sys.has_method("get_held_line_discharge_id"):
			var lid := str(_sibling_hose_sys.call("get_held_line_discharge_id"))
			if lid != "":
				var is_250 := ("250" in lid) or (lid == "discharge_3") or (lid == "discharge_4")
				diam_in = 2.5 if is_250 else (1.0 if "booster" in lid else 1.75)
				if is_instance_valid(_sibling_pump_panel) and _sibling_pump_panel.has_method("get_discharge_psi"):
					psi = float(_sibling_pump_panel.call("get_discharge_psi", lid))
					if _sibling_pump_panel.has_method("get_line_gpm"):
						gpm = float(_sibling_pump_panel.call("get_line_gpm", lid))
					if gpm <= 0.1 and psi >= 8.0:
						gpm = (250.0 * sqrt(psi / 50.0)) if is_250 else (150.0 * sqrt(psi / 100.0))
			if _sibling_hose_sys.has_method("get_nozzle_reaction_lbf"):
				var lbf_v := float(_sibling_hose_sys.call("get_nozzle_reaction_lbf"))
				if lbf_v > 0.5:
					exact_lbf = lbf_v
			elif psi <= 0.1 and _sibling_hose_sys.has_method("get_nozzle_recoil_strength"):
				var rec := float(_sibling_hose_sys.call("get_nozzle_recoil_strength"))
				if rec > 0.01:
					psi = rec * 250.0
					gpm = 150.0 * sqrt(psi / 100.0)
		elif not is_instance_valid(_sibling_hose_sys) and not is_instance_valid(_sibling_pump_panel):
			# Standalone player (no pump panel in scene): use standard 100 PSI / 150 GPM 1-3/4" attack line
			psi = NOZZLE_DEFAULT_PSI
			gpm = 150.0
			diam_in = 1.75
	nozzle_psi = psi
	nozzle_gpm = gpm
	nozzle_diameter_in = diam_in
	# Exact NFPA nozzle reaction: smooth-bore 2-1/2" (~1-1/8" tip @ 50 PSI = 250 GPM -> ~100-125 lbf) vs fog (0.0505 * GPM * sqrt(NP))
	var target_lbf := exact_lbf
	if target_lbf < 0.0:
		if psi < 8.0:
			target_lbf = 0.0
		elif diam_in >= 2.25 or gpm >= 210.0:
			# 2-1/2" smooth-bore / heavy attack line (NR = 1.57 * d_tip^2 * NP, ~100-130 lbf @ 250 GPM)
			var np_sb := minf(psi * 0.62, 80.0)
			target_lbf = maxf(1.57 * 1.125 * 1.125 * np_sb, 0.0505 * gpm * sqrt(maxf(np_sb, 0.0)))
		else:
			target_lbf = 0.0505 * gpm * sqrt(maxf(psi, 0.0))

	# Smooth opening water-hammer kickback when cracking the nozzle bale open (much steadier when braced/kneeling!)
	if not _was_spraying_prev and target_lbf >= 25.0:
		var open_sev := clampf(target_lbf / 120.0, 0.25, 1.35)
		var unbraced := lerpf(1.0, 0.36, nozzle_brace_stability)
		_kick_v += Vector3(0.42 * open_sev * unbraced, randf_range(-0.14, 0.14) * open_sev * unbraced, randf_range(-0.16, 0.16) * open_sev * unbraced)
		_cam_shake_t = minf(1.0, _cam_shake_t + 0.24 * open_sev * unbraced)
	_was_spraying_prev = true

	nozzle_reaction_lbf = lerpf(nozzle_reaction_lbf, target_lbf, 1.0 - exp(-12.0 * delta))
	nozzle_reaction_01 = clampf(nozzle_reaction_lbf / NOZZLE_REACTION_MAX_LBF, 0.0, 1.0)


func adjust_fly_speed(factor: float) -> void:
	god_fly_speed = clampf(god_fly_speed * factor, 8.0, 300.0)


## Hard-syncs cameras and body visibility to `is_first_person` (no blend). Call after teleports or direct edits.
func update_camera_and_mesh() -> void:
	if not is_active:
		return
	_view_3p = 0.0 if is_first_person else 1.0
	_body_yaw = look_yaw
	_turn_v = 0.0
	_view_yaw = look_yaw
	_view_pitch = look_pitch
	_clear_ground_state()
	rotation.y = look_yaw
	if character:                                                 # Child of this body: zero offset = facing look_yaw
		character.position = Vector3.ZERO
		character.rotation = Vector3.ZERO
	_reset_interpolation()
	_apply_capsule(1.0 if is_crouching else 0.0)
	_eye_y = EYE_CROUCH if is_crouching else EYE_STAND
	if not external_camera:
		cam_1p.current = is_first_person
		cam_3p.current = not is_first_person
	head_pivot.position = Vector3(0.0, _eye_y, 0.0)
	head_pivot.rotation = Vector3(look_pitch, 0.0, 0.0)
	_update_framing(0.0, 0.0, true)
	if is_inside_tree():
		_solve_camera(0.0, Vector3.ZERO, true)
	_update_body_visibility()


func get_active_camera() -> Camera3D:
	return cam_1p if is_first_person and _view_3p <= 0.0 else cam_3p


func handle_mouse_look(rel: Vector2) -> void:
	if not is_active or input_blocked:
		return
	var k := 0.62 if is_aiming else 1.0
	var dyaw := rel.x * 0.0025 * k
	var dpitch := rel.y * 0.0024 * k
	look_yaw -= dyaw
	look_pitch = clampf(look_pitch - dpitch, -deg_to_rad(86.0), deg_to_rad(86.0))
	var look_mag := absf(dyaw) + absf(dpitch)
	if look_mag > 0.0005:
		_recent_look_delta_rad = minf(2.0, _recent_look_delta_rad + look_mag)
		if look_mag > 0.012:
			_pass_motion_grace = maxf(_pass_motion_grace, 0.25)


# =============================================================================
# TOUCH & CONTROLLER INPUT
# =============================================================================

## Turns the view by an angle in radians: +x = right, +y = down. Takes the same aim slowdown as the mouse.
func apply_touch_look(delta_rad: Vector2) -> void:
	if not is_active or input_blocked or not delta_rad.is_finite():
		return
	touch_mode = true
	var k := 0.62 if is_aiming else 1.0
	var dyaw := delta_rad.x * k
	var dpitch := delta_rad.y * k
	look_yaw -= dyaw
	look_pitch = clampf(look_pitch - dpitch, -deg_to_rad(86.0), deg_to_rad(86.0))
	var look_mag := absf(dyaw) + absf(dpitch)
	if look_mag > 0.0005:
		_recent_look_delta_rad = minf(2.0, _recent_look_delta_rad + look_mag)
		if look_mag > 0.012:
			_pass_motion_grace = maxf(_pass_motion_grace, 0.25)


## Analog thumbstick: +x = right, +y = backward, length 0..1. Holds until the next call; send Vector2.ZERO on release.
## While it is deflected it replaces the WASD keys, which the touch layer may be injecting for other systems.
func set_touch_move(vec: Vector2, sprint: bool) -> void:
	_touch_move = vec.limit_length(1.0) if vec.is_finite() else Vector2.ZERO
	_touch_sprint = sprint and _touch_move != Vector2.ZERO
	if _touch_move != Vector2.ZERO:
		touch_mode = true


## USE button: swings the equipped tool, flows the hoseline or throws the carried prop, without a captured mouse.
func set_touch_primary(held: bool) -> void:
	_touch_primary = held


## Touch mode keeps the 3P camera further from walls and pulls it in without easing. Off restores the desktop camera.
func set_touch_mode(active: bool) -> void:
	touch_mode = active
	if not active:
		_clear_touch_input()


func _clear_touch_input() -> void:
	_touch_move = Vector2.ZERO
	_touch_sprint = false
	_touch_primary = false


## Radial deadzone: full circle of directions, and no jump at its edge.
static func pad_deadzone(raw: Vector2, inner: float = PAD_DEADZONE) -> Vector2:
	var m := raw.length()
	return raw / m * clampf((m - inner) / (1.0 - inner), 0.0, 1.0) if m > inner else Vector2.ZERO


## Aim response on top of the deadzone: fine around the centre, the unchanged top speed at the rim.
static func pad_aim_curve(raw: Vector2) -> Vector2:
	var v := pad_deadzone(raw)
	return v * lerpf(0.30, 1.0, v.length_squared())


func _step_pad_look(delta: float) -> void:
	var goal := Vector2.ZERO
	if not input_blocked:
		goal = pad_aim_curve(Vector2(Input.get_joy_axis(0, JOY_AXIS_RIGHT_X), Input.get_joy_axis(0, JOY_AXIS_RIGHT_Y)))
	if goal == Vector2.ZERO and _pad_look.length() < 0.004:
		_pad_look = Vector2.ZERO
		return
	_pad_look = _pad_look.lerp(goal, 1.0 - exp(-(PAD_LOOK_ATTACK if goal.length() > _pad_look.length() else PAD_LOOK_RELEASE) * delta))
	handle_mouse_look(_pad_look * PAD_LOOK_RATE * delta)


func near_brass_fire_pole() -> bool:
	if world_data == null:
		return false
	var dx := global_position.x - 1.5
	var dz := global_position.z - (-2.03)
	return (dx * dx + dz * dz) < 3.6 and global_position.y > world_data.st9_z0 + 3.0


func start_pole_slide() -> void:
	if is_down():
		return
	_pole_sliding = true
	velocity = Vector3.ZERO
	global_position.x = 1.5
	global_position.z = -2.03


## Centre-screen aim ray of the active camera: {origin, dir, point, collider}.
func get_aim_ray() -> Dictionary:
	var cam := get_active_camera()
	var o := cam.global_position
	var d := _steady_forward(cam)
	if not is_first_person:                                       # Start level with the firefighter, not behind them
		o += d * maxf(0.0, (head_pivot.global_position - o).dot(d))
	var hit := _ray(o, o + d * 120.0, TOOL_MASK)
	return {"origin": o, "dir": d, "point": hit.get("position", o + d * 120.0), "collider": hit.get("collider")}


## Exact active-camera center ray for InteractionHighlighter (`origin`, `dir`, `cam_origin`, `start_offset`).
func get_crosshair_ray() -> Dictionary:
	var cam := get_active_camera()
	if cam == null:
		var fallback_o := global_position + Vector3.UP * _eye_y
		var fallback_d := (-global_transform.basis.z).normalized()
		return {"origin": fallback_o, "dir": fallback_d, "cam_origin": fallback_o, "start_offset": 0.0}
	var cam_o := cam.global_position
	var d := _steady_forward(cam)
	var start_off := 0.0
	if not is_first_person and head_pivot != null:
		# Start slightly ahead of the firefighter's back plane so close-up rig/door/tool aims never miss
		start_off = maxf(0.0, (head_pivot.global_position - cam_o).dot(d) - 0.35)
	return {
		"origin": cam_o + d * start_off,
		"dir": d,
		"cam_origin": cam_o,
		"start_offset": start_off,
	}


## View direction without recoil: the cameras' own rotation only ever holds the shake, which must not move the aim.
func _steady_forward(cam: Camera3D) -> Vector3:
	return -(cam.get_parent() as Node3D).global_transform.basis.z.normalized()


## True while the trigger is held on the equipped tool.
func is_using_tool() -> bool:
	return (_primary_down or forced_tool_use) and not is_carrying_victim


## True when a HUD should draw a reticle in third person.
func wants_crosshair() -> bool:
	return is_active and (is_first_person or is_aiming or is_spraying_hose)


# =============================================================================
# IMPACT FEEDBACK & VICTIM CARRY
# =============================================================================

## Recoil punch for a blow that connected: breached door, pulled ceiling, smashed prop, vent cut. `dir` is the world
## direction of the blow (zero = straight ahead). Rotates the view only, so it can never push the lens into a wall.
func apply_tool_impact_feedback(strength: float = 1.0, dir: Vector3 = Vector3.ZERO) -> void:
	var s := clampf(strength, 0.0, 2.5)
	if _impact_age < 0.06:                                        # Same blow reported twice: only top it up
		s = maxf(0.0, s - _impact_strength)
		_impact_strength += s
	else:
		_impact_strength = s
	_impact_age = 0.0
	if s <= 0.0:
		return
	var local := dir.normalized().rotated(Vector3.UP, -look_yaw) if dir.length_squared() > 0.0001 else Vector3.FORWARD
	_kick_v += Vector3(-0.60 + 0.90 * maxf(0.0, local.y), -0.40 * local.x, -0.30 * local.x + 0.14) * s
	_cam_shake_t = minf(1.0, _cam_shake_t + 0.55 * s)
	character.apply_impact_recoil(s)


## Start or end a rescue carry: 0.62x pace, no sprint, jump or tool use. Any equipped tool is slung out of sight meanwhile.
func set_carrying_victim(active: bool) -> void:
	if active == is_carrying_victim:
		return
	is_carrying_victim = active
	if active:
		if carried_object:
			drop_carried_object()
		is_spraying_hose = false
		_sprinting = false
		_sprint_latch = false
		_jump_buf_t = 0.0
		_slide_t = 0.0
	character.set_carrying_victim(active)


## Where the victim rests: on top of the right shoulder, -Z along the firefighter's chest. World space, follows the animation.
func get_victim_carry_anchor() -> Transform3D:
	return character.get_victim_anchor()


# =============================================================================
# TOOLS
# =============================================================================

static func _anim_tool_id(tool_id: String) -> String:
	match tool_id:
		"ny_hook":
			return "pike_pole"
		"vent_saw":
			return "fire_axe"
		_:
			return tool_id


func _load_ny_hook_visual() -> Node3D:
	if ResourceLoader.exists(NY_HOOK_GLB):
		var ps := load(NY_HOOK_GLB) as PackedScene
		if ps:
			return ps.instantiate() as Node3D
	return null


func _load_vent_saw_visual() -> Node3D:
	if ResourceLoader.exists(VENT_SAW_GLB):
		var ps := load(VENT_SAW_GLB) as PackedScene
		if ps:
			return ps.instantiate() as Node3D
	return null


## Put a tool in hand. `visual` = null uses the character's built-in mesh for that id.
func equip_tool(tool_id: String, display_name: String = "", visual: Node3D = null) -> void:
	if carried_object:
		drop_carried_object()
	character.cancel_tool_action()
	equipped_tool_id = tool_id
	equipped_tool_name = display_name if display_name != "" else String(TOOL_NAMES.get(tool_id, tool_id.to_upper()))
	is_spraying_hose = false
	_synced_tool_id = tool_id
	if tool_id == "":
		equipped_tool_name = ""
		_free_visual(character.clear_tool_visual())
	else:
		var use_vis := visual
		if use_vis == null and tool_id == "ny_hook":
			use_vis = _load_ny_hook_visual()
		elif use_vis == null and tool_id == "vent_saw":
			use_vis = _load_vent_saw_visual()
		character.attach_tool_visual(_anim_tool_id(tool_id), use_vis)


## Empty the hands without dropping anything in the world (e.g. stowing on the rig). Caller owns the returned visual.
func unequip_tool() -> Node3D:
	character.cancel_tool_action()
	equipped_tool_id = ""
	equipped_tool_name = ""
	_synced_tool_id = ""
	is_spraying_hose = false
	return character.clear_tool_visual()


## Drop the equipped tool at the firefighter's feet and emit tool_dropped.
func drop_tool() -> void:
	if equipped_tool_id == "":
		return
	var id := equipped_tool_id
	var f := _body_forward()
	var from := global_position + Vector3.UP * 0.9
	var ahead := _ray(from, from + f * 0.9, TOOL_MASK)
	var spot := from + f * (0.9 if ahead.is_empty() else maxf(0.0, from.distance_to(ahead["position"]) - 0.25))
	var down := _ray(spot, spot + Vector3.DOWN * 3.0, 1 | 2 | 4 | 16)
	last_dropped_visual = unequip_tool()
	tool_dropped.emit(id, (down.get("position", spot + Vector3.DOWN * 0.8) as Vector3) + Vector3.UP * 0.05)
	if is_instance_valid(last_dropped_visual) and last_dropped_visual.get_parent() == null:
		last_dropped_visual.queue_free()
	last_dropped_visual = null


func _free_visual(n: Node3D) -> void:
	if is_instance_valid(n):
		n.queue_free()


func _on_tool_hit_apex(tool_id: String) -> void:
	if tool_id == CARRY_PROP:
		register_tool_exertion(0.30)
		_throw_carried_object()
		return
	var actual_tool_id := equipped_tool_id if (equipped_tool_id != "" and _anim_tool_id(equipped_tool_id) == tool_id) else tool_id
	register_tool_exertion(0.45 * clampf(float(TOOL_IMPACT.get(actual_tool_id, 1.0)), 0.6, 1.35))
	var reach: float = TOOL_REACH.get(actual_tool_id, 1.6)
	var aim := get_aim_ray()
	var aim_dir: Vector3 = aim["dir"]
	var chest := global_position + Vector3.UP * (1.30 if not is_crouching else 0.80)
	var hit := {}
	var dir := aim_dir
	if actual_tool_id == "pike_pole" or actual_tool_id == "ny_hook":
		# Pulling ceiling: straight up over the lead hand first, then wherever the camera points
		var base := chest + _body_forward() * 0.35
		dir = Vector3.UP
		hit = _ray(base, base + Vector3.UP * reach, TOOL_MASK)
		if hit.is_empty():
			var d2 := ((aim["point"] as Vector3) - chest).normalized()
			hit = _ray(chest, chest + d2 * reach, TOOL_MASK)
			if not hit.is_empty():
				dir = d2
	else:
		dir = ((aim["point"] as Vector3) - chest).normalized()
		if dir.dot(_body_forward()) < 0.1:
			dir = aim_dir
		hit = _sweep(chest, dir, reach, 0.11)
	last_impact = hit
	var at: Vector3 = hit.get("position", character.get_tool_tip())
	if hit.get("collider") is RigidBody3D:
		(hit["collider"] as RigidBody3D).apply_impulse(dir * 26.0, at - (hit["collider"] as RigidBody3D).global_position)
	if not hit.is_empty():
		apply_tool_impact_feedback(float(TOOL_IMPACT.get(actual_tool_id, 1.0)), dir)
	tool_impact.emit(at, dir, actual_tool_id)


## Ray first for an exact contact, then a thin swept sphere so near misses on edges still connect.
func _sweep(from: Vector3, dir: Vector3, dist: float, radius: float) -> Dictionary:
	var hit := _ray(from, from + dir * dist, TOOL_MASK)
	if not hit.is_empty():
		return hit
	var q := PhysicsShapeQueryParameters3D.new()
	var s := SphereShape3D.new()
	s.radius = radius
	q.shape = s
	q.transform = Transform3D(Basis.IDENTITY, from)
	q.motion = dir * dist
	q.collision_mask = TOOL_MASK
	q.exclude = _ray_exclude()
	var space := get_world_3d().direct_space_state
	var frac := space.cast_motion(q)
	if frac.size() < 2 or frac[1] >= 1.0:
		return {}
	q.transform.origin = from + dir * dist * frac[1]
	q.motion = Vector3.ZERO
	var rest := space.get_rest_info(q)
	if rest.is_empty():
		return {}
	return {"position": rest["point"], "normal": rest["normal"], "rid": rest["rid"], "collider": instance_from_id(rest["collider_id"]), "collider_id": rest["collider_id"]}


func _ray(a: Vector3, b: Vector3, mask: int) -> Dictionary:
	var q := PhysicsRayQueryParameters3D.create(a, b, mask, _ray_exclude())
	return get_world_3d().direct_space_state.intersect_ray(q)


func _ray_exclude() -> Array[RID]:
	var ex: Array[RID] = [get_rid()]
	if is_instance_valid(carried_object):
		ex.append(carried_object.get_rid())
	return ex


# =============================================================================
# LOOSE PROPS
# =============================================================================

## Nearest liftable RigidBody3D in front of the firefighter, or null. Bodies with meta "no_pickup" are skipped.
func find_nearest_pickup() -> RigidBody3D:
	var f := _body_forward()
	var q := PhysicsShapeQueryParameters3D.new()
	var s := SphereShape3D.new()
	s.radius = PICKUP_RANGE
	q.shape = s
	q.transform = Transform3D(Basis.IDENTITY, global_position + Vector3.UP * 0.7)
	q.collision_mask = PROP_LAYERS
	q.exclude = _ray_exclude()
	var best: RigidBody3D = null
	var best_score := INF
	for r in get_world_3d().direct_space_state.intersect_shape(q, 24):
		var rb := r["collider"] as RigidBody3D
		if rb == null or rb.mass > MAX_LIFT_KG or rb.has_meta("no_pickup"):
			continue
		var to := rb.global_position - global_position
		var flat := Vector3(to.x, 0, to.z)
		var facing := f.dot(flat.normalized()) if flat.length() > 0.35 else 1.0
		if facing < -0.1:
			continue
		var score := flat.length() + 0.35 * absf(to.y - 0.5) + (1.0 - facing) * 0.9
		if score < best_score:
			best_score = score
			best = rb
	return best


## Cradle a rigid body in both arms. It stays where it is in the scene tree.
func pick_up_object(rb: RigidBody3D) -> bool:
	if rb == null or carried_object or equipped_tool_id != "" or is_carrying_victim:
		return false
	carried_object = rb
	_carry_saved = {"layer": rb.collision_layer, "mask": rb.collision_mask, "freeze": rb.freeze, "mode": rb.freeze_mode}
	rb.linear_velocity = Vector3.ZERO
	rb.angular_velocity = Vector3.ZERO
	rb.freeze_mode = RigidBody3D.FREEZE_MODE_KINEMATIC
	rb.freeze = true
	rb.collision_layer = 0
	rb.collision_mask = 0
	var box := _object_bounds(rb)
	character.set_carry_extents(box.size * 0.5)
	_carry_offset = Transform3D(Basis.IDENTITY, -box.get_center())
	_carry_from = rb.global_transform
	_carry_blend = 0.0
	object_picked_up.emit(rb)
	return true


## Set the carried prop down gently in front of the firefighter.
func drop_carried_object() -> void:
	_release_carried(velocity * 0.5 + _body_forward() * 0.4, false)


func _throw_carried_object() -> void:
	if not is_instance_valid(carried_object):
		return
	var from := carried_object.global_position
	var aim := get_aim_ray()
	var d := ((aim["point"] as Vector3) - from).normalized()
	var spd := 11.0 / (1.0 + carried_object.mass * 0.05)
	_release_carried(d * spd + Vector3.UP * 1.6 + velocity * 0.8, true)


func _release_carried(vel: Vector3, thrown: bool) -> void:
	var rb := carried_object
	carried_object = null
	if not is_instance_valid(rb):
		return
	# Never release through a wall the arms were poking into
	var chest := global_position + Vector3.UP * (1.1 if not is_crouching else 0.75)
	var centre := rb.global_transform * (-_carry_offset.origin)
	var block := _ray(chest, centre, 1 | 2 | 4)
	if not block.is_empty():
		rb.global_position += (block["position"] as Vector3) - centre - (centre - chest).normalized() * 0.15
	rb.collision_layer = _carry_saved["layer"]
	rb.collision_mask = _carry_saved["mask"]
	rb.freeze_mode = _carry_saved["mode"]
	rb.freeze = false
	rb.sleeping = false
	rb.linear_velocity = vel
	rb.angular_velocity = Vector3(randf_range(-2, 2), randf_range(-2, 2), randf_range(-2, 2)) if thrown else Vector3.ZERO
	# It leaves from inside our reach: ignore each other until it is clear
	add_collision_exception_with(rb)
	get_tree().create_timer(0.6).timeout.connect(func() -> void:
		if is_instance_valid(rb):
			remove_collision_exception_with(rb))
	object_released.emit(rb, thrown)


## Bounds of a body in its own space, from its collision shapes (meshes as a fallback).
func _object_bounds(rb: RigidBody3D) -> AABB:
	var out := AABB()
	var got := false
	for c in rb.find_children("*", "CollisionShape3D", true, false):
		var cs := c as CollisionShape3D
		if cs.shape:
			var b := _relative_to(cs, rb) * cs.shape.get_debug_mesh().get_aabb()
			out = out.merge(b) if got else b
			got = true
	if not got:
		for c in rb.find_children("*", "MeshInstance3D", true, false):
			var mi := c as MeshInstance3D
			if mi.mesh:
				var b := _relative_to(mi, rb) * mi.mesh.get_aabb()
				out = out.merge(b) if got else b
				got = true
	return out if got else AABB(Vector3.ONE * -0.18, Vector3.ONE * 0.36)


static func _relative_to(n: Node3D, root: Node3D) -> Transform3D:
	return root.global_transform.affine_inverse() * n.global_transform


func _update_carried(delta: float) -> void:
	if carried_object == null:
		return
	if not is_instance_valid(carried_object):
		carried_object = null
		return
	_carry_blend = minf(1.0, _carry_blend + delta * 4.5)
	var goal := character.get_carry_transform().orthonormalized() * _carry_offset
	var k := _carry_blend * _carry_blend * (3.0 - 2.0 * _carry_blend)
	carried_object.global_transform = _carry_from.interpolate_with(goal, k) if k < 1.0 else goal


# =============================================================================
# INPUT
# =============================================================================

func _edge(id: String, now: bool) -> bool:
	var was: bool = _keys_prev.get(id, false)
	_keys_prev[id] = now
	return now and not was


## Syncs edge-detection caches to current hardware state so holding E/Space/LMB while closing a modal
## can never fire a spurious interact, jump, or tool swing on the very next frame.
func _sync_input_edges() -> void:
	var captured := (not require_mouse_capture) or Input.mouse_mode == Input.MOUSE_MODE_CAPTURED
	var lmb := Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT)
	var armed := equipped_tool_id != "" or carried_object != null
	var rt := Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT) > 0.35
	_keys_prev["primary"] = (lmb and captured) or ((rt or _touch_primary) and armed)
	_keys_prev["l3"] = Input.is_joy_button_pressed(0, JOY_BUTTON_LEFT_STICK)
	_keys_prev["e"] = Input.is_key_pressed(KEY_E)
	_keys_prev["q"] = Input.is_key_pressed(KEY_Q)
	_keys_prev["c"] = Input.is_key_pressed(KEY_C)
	_jump_was_pressed = Input.is_key_pressed(KEY_SPACE) or Input.is_joy_button_pressed(0, JOY_BUTTON_A)
	_b_held = 0.0
	_mouse_armed = false
	_primary_down = false
	is_aiming = false
	is_spraying_hose = false
	_sprinting = false
	_jump_buf_t = 0.0


var forced_hose_spray: bool = false
var forced_tool_use: bool = false        ## Scripted hold of the primary action for the Holmatro spreader

func _read_actions(delta: float) -> void:
	if input_blocked or is_down():
		_sync_input_edges()
		return
	var captured := (not require_mouse_capture) or Input.mouse_mode == Input.MOUSE_MODE_CAPTURED
	var lmb := Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT)
	if not captured:
		_mouse_armed = false
	elif not lmb:
		_mouse_armed = true                                       # The click that grabs the cursor must not swing the axe
	var armed := equipped_tool_id != "" or carried_object != null
	var rt := Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT) > 0.35
	var primary := (lmb and _mouse_armed) or ((rt or _touch_primary) and armed)
	var clicked := _edge("primary", primary)
	_primary_down = primary
	is_aiming = (not _pole_sliding) and ((captured and Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT)) or Input.get_joy_axis(0, JOY_AXIS_TRIGGER_LEFT) > 0.35)

	if _edge("l3", Input.is_joy_button_pressed(0, JOY_BUTTON_LEFT_STICK)):
		_sprint_latch = not _sprint_latch

	# Primary: throw, flow water or swing (holding keeps swinging)
	is_spraying_hose = (_primary_down or forced_hose_spray) and equipped_tool_id == HOSELINE and not _pole_sliding and not is_carrying_victim
	if _primary_down and not _pole_sliding and not is_carrying_victim:
		if carried_object:
			if clicked:
				character.trigger_tool_action(CARRY_PROP)
		elif equipped_tool_id in SWING_TOOLS:
			character.trigger_tool_action(_anim_tool_id(equipped_tool_id))

	var e := _edge("e", Input.is_key_pressed(KEY_E))
	var q := _edge("q", Input.is_key_pressed(KEY_Q))
	var c := _edge("c", Input.is_key_pressed(KEY_C))
	# Gamepad B: tap = crouch, hold = drop
	var b := Input.is_joy_button_pressed(0, JOY_BUTTON_B)
	if b:
		var before := _b_held
		_b_held += delta
		if before < 0.45 and _b_held >= 0.45:
			q = true
	elif _b_held > 0.0:
		c = c or _b_held < 0.45
		_b_held = 0.0
	if is_god_mode or _pole_sliding:
		return
	if e:
		request_interact()
	if q and not is_carrying_victim:
		if carried_object:
			drop_carried_object()
		else:
			drop_tool()
	if c:
		_crouch_toggle = not is_crouching
	_set_crouched(_crouch_toggle or Input.is_key_pressed(KEY_CTRL))


## The E key. World systems get first refusal through interact_requested, then loose props.
func request_interact() -> void:
	if is_down():
		return
	if near_brass_fire_pole():
		start_pole_slide()
		return
	var aim := get_aim_ray()
	var tool_before := equipped_tool_id
	interact_consumed = false
	interact_requested.emit(global_position, aim["origin"], aim["dir"])
	if interact_consumed or equipped_tool_id != tool_before or carried_object:
		return
	if equipped_tool_id == "":
		pick_up_object(find_nearest_pickup())


func _set_crouched(want: bool) -> void:
	if want == is_crouching:
		return
	if not want and not is_god_mode and not _has_headroom():
		return
	if want:
		_try_start_slide()
	else:
		_slide_t = 0.0
	is_crouching = want


## Crouching out of a sprint drops into a short slide that bleeds off into the low crawl.
func _try_start_slide() -> void:
	var h := Vector3(velocity.x, 0.0, velocity.z)
	if not _sprinting or is_god_mode or is_carrying_victim or h.length() <= SLIDE_MIN_SPEED or not _has_footing():
		return
	_slide_t = SLIDE_TIME
	_slide_dir = h.normalized()
	_slide_v0 = h.length() * 1.05


## Capsule height for a crouch fraction. The feet stay where they are; only the top moves.
func _apply_capsule(frac: float) -> void:
	_crouch_frac = frac
	_capsule.height = lerpf(CAPSULE_STAND, CAPSULE_CROUCH, smoothstep(0.0, 1.0, frac))
	collider.position.y = _capsule.height * 0.5


func _step_crouch(delta: float) -> void:
	var goal := 1.0 if is_crouching else 0.0
	if is_equal_approx(_crouch_frac, goal):
		return
	if not is_crouching and not is_god_mode and not _has_headroom():
		is_crouching = true                                       # Walked under a beam while rising: stay down and retry
		goal = 1.0
	var crouch_dur := CROUCH_TIME * lerpf(0.84, 1.0, _gear_weight_frac())
	_apply_capsule(move_toward(_crouch_frac, goal, delta / crouch_dur))


## Room for the full standing capsule? Starts above the crouched body's feet so slopes and steps never count.
func _has_headroom() -> bool:
	# Centre line first: it also catches planks and pipes thinner than the shape query's margin
	if not _ray(global_position + Vector3.UP * 0.60, global_position + Vector3.UP * (CAPSULE_STAND + 0.04), collision_mask).is_empty():
		return false
	var q := PhysicsShapeQueryParameters3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.24
	cap.height = CAPSULE_STAND - 0.12
	q.shape = cap
	q.transform = Transform3D(Basis.IDENTITY, global_position + Vector3.UP * (CAPSULE_STAND * 0.5 + 0.06))
	q.collision_mask = collision_mask
	q.exclude = _ray_exclude()
	return get_world_3d().direct_space_state.intersect_shape(q, 1).is_empty()


# =============================================================================
# PER-FRAME: LOOK, BODY, CAMERA
# =============================================================================

func _process(delta: float) -> void:
	if not is_active:
		return
	_step_pad_look(delta)
	rotation.y = look_yaw

	# Render between physics ticks so the body and camera glide on high-refresh displays
	_note_outside_move()
	_step_drive(delta)
	if not global_position.is_equal_approx(_pos_cur):             # Moved from outside (teleport, exit rig)
		if global_position.distance_to(_pos_cur) > 1.5:
			_cam_snap = true                                      # Teleport: take the new pose at once, do not ease into it
			_reset_interpolation()
		else:                                                     # A nudge (taut hose, scripted hold): keep the smoothing
			_pos_cur = global_position
			_pos_prev = _pos_cur
	var frac := Engine.get_physics_interpolation_fraction()
	var offset := _pos_prev.lerp(_pos_cur, frac) - global_position + _drive_lag
	var step_off := _step_nudge_prev.lerp(_step_nudge, frac)
	step_off.y = lerpf(_step_smooth_prev, _step_smooth_y, frac) + lerpf(_lift_prev, _lift, frac)
	var local_off := (offset + step_off).rotated(Vector3.UP, -look_yaw)

	_sync_tool_visual()
	_step_fall(delta)
	if _fall_state == Fall.NONE:
		_update_facing(delta)
	body_mesh.position = local_off
	body_mesh.rotation = Vector3(0.0, wrapf(_body_yaw - look_yaw, -PI, PI), 0.0)
	var moving := get_shown_velocity()
	var hspd := Vector2(moving.x, moving.z).length()
	var super_goal := 0.0
	if is_god_mode:
		super_goal = 1.0 if force_superman_pose else clampf(hspd / 22.0, 0.0, 1.0)
	_superman_frac = lerpf(_superman_frac, super_goal, 1.0 - exp(-7.5 * delta))
	character.head_yaw = wrapf(look_yaw - _body_yaw, -PI, PI)
	character.is_spraying = is_spraying_hose
	character.nozzle_reaction_01 = nozzle_reaction_01
	character.sliding = is_sliding
	if character.has_method("set_physiological_state"):
		character.set_physiological_state(
			heart_rate_bpm,
			_exertion_01,
			bool(smoke_state.get("coughing", false)),
			maxf(float(smoke_state.get("thermal_stress", 0.0)), clampf(turnout_soak_pct * 0.01, 0.0, 1.0))
		)
	character.update_animation(delta, moving.rotated(Vector3.UP, -_body_yaw), (_has_footing() or _driven_on_ground()) and not _pole_sliding, is_crouching and _fall_state == Fall.NONE,
		is_god_mode, _superman_frac, look_pitch, CARRY_PROP if carried_object else _anim_tool_id(equipped_tool_id), is_aiming)
	if _fall_state != Fall.NONE:
		_pose_fallen_body(local_off)
	_update_carried(delta)
	_update_hurt_feedback(delta)
	_update_camera(delta, offset, step_off, hspd)
	_update_shake(delta)
	_update_body_visibility()
	_update_exertion_telemetry(delta)

	_prompt_t -= delta
	if _prompt_t <= 0.0:
		_prompt_t = 0.12
		_update_prompt()


## Something other than our own movement code put the firefighter here: a cutscene, a showcase clip, a taut hose.
func _note_outside_move() -> void:
	var by := global_position - _pos_cur
	if by.length_squared() < 0.000001:
		return
	var flat := Vector3(by.x, 0.0, by.z)
	if by.length() > 1.5 or Vector2(velocity.x, velocity.z).length() > 0.15:      # A teleport, or a nudge on top of real walking
		_drive_v = Vector3.ZERO
		_drive_lag = Vector3.ZERO
		_drive_t = INF
		return
	if flat.length() < 0.002:
		return
	# Clips often move the body every few frames only, so time the gap between moves instead of trusting one frame
	if _drive_t < DRIVE_GAP:
		var v := flat / maxf(_drive_t, 0.004)
		_drive_v = v.limit_length(9.0) if _drive_v == Vector3.ZERO else _drive_v.lerp(v.limit_length(9.0), 0.5)
		_drive_every = maxf(_drive_t, 0.004)
		_drive_lag = (_drive_lag - by).limit_length(0.8)      # Carry on from where the body was drawn and glide over
	_drive_t = 0.0


func _step_drive(delta: float) -> void:
	if _drive_t == INF:
		return
	_drive_t += delta
	_drive_lag = _drive_lag.move_toward(Vector3.ZERO, maxf(_drive_v.length(), _drive_lag.length() / maxf(_drive_every, delta)) * delta)
	if _drive_t > maxf(_drive_every * 2.2, 0.08):                # The moves stopped coming: walk to a halt
		_drive_v = _drive_v.move_toward(Vector3.ZERO, 14.0 * delta)
		if _drive_v == Vector3.ZERO and _drive_t > DRIVE_GAP:
			_drive_t = INF


## What the body is seen doing: our own velocity, or the speed it is being moved at from outside.
func get_shown_velocity() -> Vector3:
	return velocity if _drive_v == Vector3.ZERO or Vector2(velocity.x, velocity.z).length() > 0.15 else _drive_v


## Clips put the feet at terrain height, a hair above or below the collider.
func _driven_on_ground() -> bool:
	return _drive_v != Vector3.ZERO and not is_god_mode and not _ray(global_position + Vector3.UP * 0.6, global_position + Vector3.DOWN * 0.45, collision_mask).is_empty()


func _reset_interpolation() -> void:
	_pos_cur = global_position if is_inside_tree() else position
	_pos_prev = _pos_cur
	_cam_y = _pos_cur.y
	_cam_lag = Vector3.ZERO
	_step_smooth_y = 0.0
	_step_smooth_prev = 0.0
	_step_nudge = Vector3.ZERO
	_step_nudge_prev = Vector3.ZERO
	_stair_cadence_t = 0.0
	_stair_blend = 0.0
	_stair_dir_sign = 0.0
	_pre_land_vy = 0.0
	_drive_v = Vector3.ZERO
	_drive_lag = Vector3.ZERO
	_drive_t = INF
	_lift_snap = true


func _clear_ground_state() -> void:
	_coyote_t = 0.0
	_jump_buf_t = 0.0
	_slide_t = 0.0
	_step_roll_t = 0.0
	_step_down_t = 0.0
	_stair_cadence_t = 0.0
	_stair_blend = 0.0
	_stair_dir_sign = 0.0


func _sync_tool_visual() -> void:
	# equipped_tool_id may also be assigned directly by other systems
	var anim_id := _anim_tool_id(equipped_tool_id)
	if equipped_tool_id == _synced_tool_id and anim_id == character.attached_tool_id:
		return
	_synced_tool_id = equipped_tool_id
	if equipped_tool_id == "":
		_free_visual(character.clear_tool_visual())
		equipped_tool_name = ""
	else:
		var use_vis: Node3D = null
		if equipped_tool_id == "ny_hook":
			use_vis = _load_ny_hook_visual()
		elif equipped_tool_id == "vent_saw":
			use_vis = _load_vent_saw_visual()
		character.attach_tool_visual(anim_id, use_vis)
		if equipped_tool_name == "":
			equipped_tool_name = String(TOOL_NAMES.get(equipped_tool_id, equipped_tool_id.to_upper()))


func _body_forward() -> Vector3:
	return Vector3(-sin(_body_yaw), 0.0, -cos(_body_yaw))


func _update_facing(delta: float) -> void:
	var moving := get_shown_velocity()
	var hspd := Vector2(moving.x, moving.z).length()
	var goal := _body_yaw
	var rate := 0.0
	if is_first_person or is_aiming or is_spraying_hose or character.is_tool_action_active():
		goal = look_yaw
		rate = 40.0 if is_first_person else 15.0
	elif hspd > (1.5 if is_god_mode else 0.45):
		goal = atan2(-moving.x, -moving.z)
		rate = lerpf(13.0, 7.0, clampf((hspd - 1.5) / 7.0, 0.0, 1.0)) # Quick on the spot, wider arcs at speed
	elif is_god_mode:
		goal = look_yaw
		rate = 4.0
	var diff := wrapf(goal - _body_yaw, -PI, PI)
	if is_first_person:
		_body_yaw = wrapf(goal, -PI, PI)
		_turn_v = 0.0
		return
	# The turn itself eases in and out, and may never run past its goal
	var want_v := clampf(diff * (1.0 - exp(-rate * delta)) / maxf(delta, 0.0001), -14.0, 14.0)
	_turn_v = lerpf(_turn_v, want_v, 1.0 - exp(-32.0 * delta))
	var turn := _turn_v * delta
	if turn * diff < 0.0:
		turn = 0.0
	_body_yaw = wrapf(_body_yaw + clampf(turn, -absf(diff), absf(diff)), -PI, PI)


func _update_camera(delta: float, offset: Vector3, step_off: Vector3, hspd: float) -> void:
	# 3P <-> 1P blend: the camera dollies into the helmet, then the eye camera takes over
	_view_3p = move_toward(_view_3p, 0.0 if is_first_person else 1.0, delta / 0.30)
	if external_camera:
		pass
	elif is_first_person and _view_3p <= 0.0:
		if not cam_1p.current:
			cam_1p.current = true
	elif not cam_3p.current:
		cam_3p.current = true

	# Eye height, head bob (1P), weighted stair stride rhythm & zero-jitter step smoothing
	var eye_goal := EYE_CROUCH if is_crouching else EYE_STAND
	if _fall_state == Fall.FALLING or _fall_state == Fall.DOWN:   # Face on the pavement; third person keeps the body in view
		eye_goal = 0.30 if is_first_person else 0.72
	_eye_y = lerpf(_eye_y, eye_goal, 1.0 - exp(-(11.0 if _fall_state == Fall.NONE else 6.0) * delta))
	_eye_y = minf(_eye_y, maxf(EYE_CROUCH, _capsule.height - 0.12))  # Rising: the lens never leads the capsule
	var gw := _gear_weight_frac()
	var bob := 0.0
	var stair_sway_x := 0.0
	if is_first_person and _has_footing() and not is_sliding and hspd > 0.5 and not is_god_mode:
		var aim_damp := 0.30 if (is_aiming or is_spraying_hose) else 1.0
		_bob_t += delta * hspd * lerpf(2.25, 2.05, gw)
		var base_bob_amp := lerpf(0.024, 0.032, gw) * aim_damp
		bob = sin(_bob_t) * base_bob_amp
		# Subtle planted stride weight transfer while ascending/descending stairs (Hawthorne Theatre / Craftsman stoops)
		if _stair_blend > 0.02:
			_stair_stride_phase = fposmod(_stair_stride_phase + delta * maxf(hspd, 1.4) * 3.1, TAU)
			bob += -absf(sin(_stair_stride_phase)) * 0.0085 * _stair_blend * aim_damp
			stair_sway_x = sin(_stair_stride_phase) * 0.009 * _stair_blend * aim_damp * lerpf(0.65, 1.0, gw)
	var real := global_position + offset
	var soft_y := real.y + step_off.y                             # Steps are already eased; stair glide rounds off individual risers
	var cam_y_rate := lerpf(30.0, STAIR_CAM_Y_RATE, _stair_blend) if _has_footing() else 40.0
	_cam_y = lerpf(_cam_y, soft_y, 1.0 - exp(-cam_y_rate * delta))
	_cam_y = clampf(_cam_y, soft_y - 0.35, soft_y + 0.35)
	var inv := Basis(Vector3.UP, -look_yaw)
	head_pivot.position = Vector3(stair_sway_x, _eye_y + bob, 0.0) + inv * Vector3(offset.x, _cam_y - global_position.y, offset.z)
	var look_rate := CAM_LOOK_RATE_FOCUS if is_first_person or is_aiming or is_spraying_hose else CAM_LOOK_RATE
	if touch_mode:
		look_rate = CAM_TOUCH_LOOK_RATE
	var look_k := 1.0 if _cam_snap else 1.0 - exp(-look_rate * delta)
	_swing_v = Vector2(wrapf(look_yaw - _view_yaw, -PI, PI), look_pitch - _view_pitch) * look_k / maxf(delta, 0.0001)
	_view_yaw = wrapf(_view_yaw + wrapf(look_yaw - _view_yaw, -PI, PI) * look_k, -PI, PI)
	_view_pitch = lerpf(_view_pitch, look_pitch, look_k)
	head_pivot.rotation = Vector3(_view_pitch, wrapf(_view_yaw - look_yaw, -PI, PI), 0.0)

	_update_framing(delta, hspd, _cam_snap)
	_solve_camera(delta, offset, _cam_snap, Vector3(step_off.x, 0.0, step_off.z))
	_cam_snap = false


## Recoil, PSI-scaled nozzle micro-vibration, and CO/HCN hypoxic dizziness sway as camera rotation about its lens.
func _update_shake(delta: float) -> void:
	_impact_age += delta
	_shake_clock = fposmod(_shake_clock + delta, 1000.0)
	_dizzy_clock = fposmod(_dizzy_clock + delta, 1000.0)
	var n := maxi(1, ceili(delta * 120.0))
	var h := delta / n
	for _i in n:
		_kick_v += (_kick * -900.0 - _kick_v * 25.0) * h          # 30 rad/s, damping ratio 0.42
		_kick += _kick_v * h
	_kick = _kick.limit_length(0.065)
	_cam_shake_t = maxf(0.0, _cam_shake_t - 4.5 * delta)
	var brace_recoil := lerpf(1.0, 0.38, nozzle_brace_stability)
	var heavy_line_mult := 1.28 if nozzle_diameter_in >= 2.25 else 1.0
	var nozzle_vib_goal := (0.35 + 1.45 * nozzle_reaction_01) * heavy_line_mult * brace_recoil if (is_spraying_hose and nozzle_reaction_01 > 0.01) else 0.0
	_hose_shake_w = lerpf(_hose_shake_w, nozzle_vib_goal, 1.0 - exp(-9.0 * delta))
	var shake := Vector3.ZERO
	if not external_camera:
		var c := _shake_clock
		var rattle := _cam_shake_t * _cam_shake_t * 0.0062
		shake = _kick + Vector3(sin(c * 71.0), sin(c * 59.0 + 1.3), sin(c * 47.0 + 2.1) * 0.7) * rattle
		# Real nozzle reaction recoil: subtle upward muzzle climb + turbulent flow chatter, noticeably steadier when kneeling/braced!
		var climb_rad := 0.0042 * nozzle_reaction_01 * heavy_line_mult * brace_recoil
		shake += Vector3(
			sin(c * 63.0) * 0.0014 + sin(c * 7.3) * 0.0012 + climb_rad,
			sin(c * 51.0 + 0.7) * 0.0012 + sin(c * 5.1) * 0.0010,
			sin(c * 43.0) * 0.0009
		) * _hose_shake_w
		# Subtle planted lateral weight-transfer roll on stairs in 1P (never tilts while aiming/spraying)
		if is_first_person and _stair_blend > 0.05 and not (is_aiming or is_spraying_hose):
			shake.z += sin(_stair_stride_phase) * 0.0065 * _stair_blend
		if dizziness_01 > 0.01:
			var dc := _dizzy_clock
			var d_amp := dizziness_01 * 0.026
			shake += Vector3(sin(dc * 1.9) * d_amp * 0.55, sin(dc * 1.3 + 0.9) * d_amp * 0.45, sin(dc * 1.15 + 1.7) * d_amp * 1.15)
	cam_3p.rotation = shake + Vector3(0.0, 0.0, _view_roll * 0.12)
	cam_1p.rotation = shake + Vector3(0.0, 0.0, _view_roll)


## Boom length, left-of-center over-the-shoulder offset and lens for the current state. `snap` skips all easing.
func _update_framing(delta: float, hspd: float, snap: bool) -> void:
	var v := _view_blend()
	var focus := is_aiming or is_spraying_hose
	var moving_fast := clampf((hspd - walk_speed) / maxf(0.1, sprint_speed - walk_speed), 0.0, 1.0) if (_sprinting or is_sliding) and not is_god_mode else 0.0
	var len_goal := lerpf(ARM_WALK, ARM_SPRINT, moving_fast)
	var fov_goal := lerpf(FOV_WALK, FOV_SPRINT, moving_fast)
	_shoulder_side_blend = camera_shoulder_side if snap else lerpf(_shoulder_side_blend, camera_shoulder_side, 1.0 - exp(-10.0 * delta))
	var side_x_mag := lerpf(SHOULDER_X_WALK, SHOULDER_X_SPRINT, moving_fast)
	var side_y := lerpf(SHOULDER_Y_WALK, SHOULDER_Y_SPRINT, moving_fast)
	if is_god_mode:
		len_goal = lerpf(ARM_WALK + 0.4, ARM_FLY, _superman_frac)
		fov_goal = lerpf(FOV_WALK, FOV_FLY, _superman_frac)
		side_x_mag = lerpf(SHOULDER_X_WALK, 0.25, _superman_frac)
		side_y = lerpf(SHOULDER_Y_WALK, 0.45, _superman_frac)
	elif is_crouching:
		len_goal -= 0.45
		side_y *= SHOULDER_Y_CROUCH_SCALE
	if focus:
		len_goal = ARM_AIM
		fov_goal = FOV_AIM
		side_x_mag = SHOULDER_X_AIM
		side_y = SHOULDER_Y_AIM * (SHOULDER_Y_CROUCH_SCALE if is_crouching else 1.0)
	var side_goal := Vector3(side_x_mag * _shoulder_side_blend, side_y, 0.0)
	_side = side_goal if snap else _side.lerp(side_goal, 1.0 - exp(-(10.0 if focus else 6.5) * delta))
	_arm_goal = len_goal if snap else lerpf(_arm_goal, len_goal, 1.0 - exp(-(9.0 if focus else 5.0) * delta))
	_fov = fov_goal if snap else lerpf(_fov, fov_goal, 1.0 - exp(-(10.0 if focus else 5.0) * delta))
	cam_3p.fov = lerpf(FOV_1P, _fov, v)
	var fov_1p := 58.0 if is_aiming else FOV_1P
	cam_1p.fov = fov_1p if snap else lerpf(cam_1p.fov, fov_1p, 1.0 - exp(-10.0 * delta))

	# Soft follow: the camera trails acceleration slightly and never more than an arm's width
	var lag_goal := (-velocity * (0.018 if is_god_mode else 0.040)).limit_length(0.45)
	_cam_lag = Vector3.ZERO if snap else _cam_lag.lerp(lag_goal, 1.0 - exp(-4.5 * delta))


func _view_blend() -> float:
	return _view_3p * _view_3p * (3.0 - 2.0 * _view_3p)


## Places the shoulder pivot and camera so that neither ever enters or looks through solid geometry.
## Obstructions pull the boom in at CAM_PULL_IN, or on the same frame if easing would put the lens into a surface. Freed
## space is eased back into at CAM_EASE_OUT once it has stayed free for CAM_OUT_HOLD, so grazing an edge cannot pump the view.
func _solve_camera(delta: float, offset: Vector3, snap: bool, nudge: Vector3 = Vector3.ZERO) -> void:
	var v := _view_blend()
	var ease_k := 1.0 if snap else 1.0 - exp(-CAM_EASE_OUT * delta)
	var head := head_pivot.global_transform.orthonormalized()
	var cam_basis := head.basis

	# Anchor: upper chest on the capsule axis, where the player's own collider guarantees CAM_RADIUS of free space
	var anchor := global_position + offset + Vector3.UP * minf(_eye_y - 0.22, _capsule.height - 0.30)

	# Stage 1: up to head height (ceilings), then sideways (walls, door frames). Separate legs, so a wall at the
	# shoulder slides the pivot inward along it without also dropping the camera.
	var lift := head.origin + (cam_basis.y * _side.y + _cam_lag + nudge) * v - anchor
	var radius := CAM_PIVOT_RADIUS                                # First leg is a touch wider, so the second never starts in contact
	var lift_free := _sweep_free(anchor, lift, radius + 3.0 * CAM_SKIN)
	if lift_free <= 0.0:                                          # Squeezed tighter than the capsule (crowd, moving door)
		radius = CAM_RADIUS_TIGHT
		lift_free = _sweep_free(anchor, lift, radius + 3.0 * CAM_SKIN)
	lift_free /= maxf(lift.length(), 0.001)
	_raise_frac = _ease_out(_raise_frac, clampf(lift_free, 0.0, 1.0), ease_k)
	var raised := anchor + lift * _raise_frac
	var want_x := _side.x * v
	var side_sgn := 1.0 if want_x >= 0.0 else -1.0
	var side_free := _sweep_free(raised, cam_basis.x * want_x, radius)
	var safe_x := side_sgn * side_free
	if snap or (safe_x * _shoulder_signed >= 0.0 and absf(safe_x) <= absf(_shoulder_signed)):
		if absf(_shoulder_signed - safe_x) > 0.01 and side_free < absf(want_x) - 0.005:
			_side_hold = CAM_OUT_HOLD                             # Pushed in by a wall, not by the framing
			_side_ramp = 0.0
		_shoulder_signed = safe_x
	else:
		_side_hold -= delta
		if _side_hold <= 0.0:
			_side_ramp = minf(1.0, _side_ramp + delta / CAM_OUT_RAMP)
		var next_x := lerpf(_shoulder_signed, safe_x, ease_k * _side_ramp)
		if next_x * safe_x < 0.0:
			var opp_free := _sweep_free(raised, cam_basis.x * next_x, radius)
			next_x = (-side_sgn) * minf(absf(next_x), opp_free)
		else:
			next_x = side_sgn * minf(absf(next_x), side_free)
		_shoulder_signed = next_x
	_shoulder_len = absf(_shoulder_signed)
	var pivot := raised + cam_basis.x * _shoulder_signed

	# Stage 2: the boom
	var free := _boom_free(anchor, pivot, cam_basis, _arm_goal * v)
	var ahead := _swing_free(pivot, cam_basis, _arm_goal * v, free) if touch_mode else free
	if snap:
		_boom_len = free
		_boom_hold = 0.0
		_boom_ramp = 1.0
		_side_hold = 0.0
		_side_ramp = 1.0
	elif touch_mode and ahead < _boom_len:
		# What the swing is about to meet is eased toward; what is there already is a hard limit, on this very frame
		if _boom_len - free > 0.01 and free < _arm_goal * v - 0.01:
			_boom_hold = CAM_OUT_HOLD
			_boom_ramp = 0.0
		_boom_len = minf(free, lerpf(_boom_len, ahead, 1.0 - exp(-CAM_PULL_IN * delta)))
	elif free < _boom_len:
		if _boom_len - free > 0.01 and free < _arm_goal * v - 0.01:
			_boom_hold = CAM_OUT_HOLD
			_boom_ramp = 0.0
		var eased := lerpf(_boom_len, free, 1.0 - exp(-CAM_PULL_IN * delta))
		if eased > free + _boom_slack and not _lens_clear(pivot, pivot + cam_basis.z * eased):
			eased = free + _boom_slack
		_boom_len = eased
	else:
		_boom_hold -= delta
		if _boom_hold <= 0.0:
			_boom_ramp = minf(1.0, _boom_ramp + delta / CAM_OUT_RAMP)
		_boom_len = lerpf(_boom_len, ahead, ease_k * _boom_ramp)
	var z := _boom_len
	if z < CAM_TIGHT:                                             # Back against a wall: glide through to just ahead of the eyes
		z = lerpf(-CAM_EYE_PUSH * v, CAM_TIGHT, z / CAM_TIGHT)
	spring_3p.global_position = pivot
	cam_3p.position = Vector3(0.0, 0.0, z)

	# Body fade: boom length, or how close the lens really is to the body (looking steeply up or down)
	var feet := global_position + offset
	var near_pt := Geometry3D.get_closest_point_to_segment(pivot + cam_basis.z * z, feet + Vector3.UP * 0.2, feet + Vector3.UP * _eye_y)
	_apply_close_cam_fade(ARM_WALK if external_camera else minf(_boom_len, near_pt.distance_to(pivot + cam_basis.z * z) + 0.20))


## Boom length that will be free a moment from now if the view keeps turning like this. `free` is the answer for a still view.
func _swing_free(pivot: Vector3, cam_basis: Basis, want: float, free: float) -> float:
	var lead := (_swing_v * CAM_TOUCH_LEAD).limit_length(CAM_TOUCH_LEAD_MAX)
	if lead.length() < 0.04 or want < 0.001:
		return free
	var out := free
	for part: float in [0.5, 1.0]:                                # Two whiskers: a thin door frame fits between now and then
		var ahead := Basis(Vector3.UP, lead.x * part) * cam_basis * Basis(Vector3.RIGHT, lead.y * part)
		var hit := _ray(pivot, pivot + ahead.z * (want + CAM_TOUCH_MARGIN), CAMERA_MASK)
		if not hit.is_empty():
			out = minf(out, maxf(0.0, pivot.distance_to(hit["position"]) - CAM_TOUCH_MARGIN))
	return out


func _ease_out(cur: float, free: float, k: float) -> float:
	return free if free <= cur else lerpf(cur, free, k)


## How far a camera can back away from `pivot`: a swept sphere, four rays to the corners of the view, and a clear line
## back to the chest at `anchor`. Also sets `_boom_slack`: how much further the lens may trail and still keep CAM_MARGIN.
func _boom_free(anchor: Vector3, pivot: Vector3, cam_basis: Basis, want: float) -> float:
	_boom_slack = 0.0
	if want < 0.001:
		return 0.0
	var margin := CAM_TOUCH_MARGIN if touch_mode else CAM_MARGIN
	var tight := CAM_TOUCH_RADIUS_TIGHT if touch_mode else CAM_RADIUS_TIGHT
	var sight_mask := 1 | 2 | 4 if touch_mode else 1 | 2         # Touch: never look past the corner of a vehicle either
	var motion := cam_basis.z * want
	var free := _sweep_free(pivot, motion, CAM_RADIUS)
	if free <= 0.0:                                               # Already touching the wall beside us: use what the pivot has
		free = _sweep_free(pivot, motion, CAM_PIVOT_RADIUS - 2.0 * CAM_SKIN)
	else:                                                         # A wide probe has clearance left over at the end of its path
		_boom_slack = CAM_RADIUS - margin
	if free < minf(want, CAM_COMFORT):
		_boom_slack = 0.0
		# Hugging a wall would collapse the wide probe at the slightest angle; a slimmer one keeps a usable boom
		free = maxf(free, minf(CAM_COMFORT, _sweep_free(pivot, motion, tight)))
	for sx: float in [-CAM_WHISKER, CAM_WHISKER]:
		for sy: float in [-CAM_WHISKER, CAM_WHISKER]:
			var tip := motion + cam_basis.x * sx + cam_basis.y * sy
			var hit := _ray(pivot, pivot + tip, CAMERA_MASK)
			if not hit.is_empty():
				var lim := want * pivot.distance_to(hit["position"]) / tip.length() - margin
				_boom_slack = clampf(lim - minf(free, lim), 0.0, _boom_slack)
				free = minf(free, lim)
	free = maxf(0.0, free)
	# The shoulder can see past a door frame or lintel that still hides the body: come in until the chest is in view
	if not _ray(anchor, pivot + cam_basis.z * free, sight_mask).is_empty():
		_boom_slack = 0.0
		var near := 0.0
		for i in 9:
			var mid := (near + free) * 0.5
			if _ray(anchor, pivot + cam_basis.z * mid, sight_mask).is_empty():
				near = mid
			else:
				free = mid
		free = maxf(0.0, near - 0.02)
	return free


## May the lens pass through `at` while it is being pulled in? It needs CAM_MARGIN all round and must not be inside anything.
## A corner between it and the firefighter is fine: that lasts a few frames and shows the outside of the corner.
func _lens_clear(pivot: Vector3, at: Vector3) -> bool:
	_probe.radius = CAM_MARGIN
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = _probe
	q.transform = Transform3D(Basis.IDENTITY, at)
	q.collision_mask = CAMERA_MASK
	q.exclude = _ray_exclude()
	var space := get_world_3d().direct_space_state
	if not space.intersect_shape(q, 1).is_empty():
		return false
	if _ray(pivot, at, CAMERA_MASK).is_empty():
		return true
	# Blocked from the pivot's side: outside a solid the way back meets its front face, inside it meets nothing
	var back := PhysicsRayQueryParameters3D.create(at, pivot, CAMERA_MASK, _ray_exclude())
	back.hit_back_faces = false
	return not space.intersect_ray(back).is_empty()


## Distance a sphere can travel along `motion` before touching anything the camera must not enter.
func _sweep_free(from: Vector3, motion: Vector3, radius: float) -> float:
	var dist := motion.length()
	if dist < 0.001:
		return dist
	_probe.radius = radius + CAM_SKIN
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = _probe
	q.transform = Transform3D(Basis.IDENTITY, from)
	q.motion = motion
	q.collision_mask = CAMERA_MASK
	q.exclude = _ray_exclude()
	var space := get_world_3d().direct_space_state
	if not space.intersect_shape(q, 1).is_empty():                # cast_motion ignores bodies it already overlaps and would
		return 0.0                                                # report the whole path as free, straight through the wall
	_probe.radius = radius
	return dist * space.cast_motion(q)[0]


## Dissolves the firefighter as the camera closes in, fully hidden below CAM_TIGHT, so the lens never shows the inside
## of the helmet, coat or SCBA pack.
func _apply_close_cam_fade(dist: float) -> void:
	var fade := clampf(inverse_lerp(CAM_FADE, CAM_TIGHT, dist), 0.0, 1.0)
	if cam_1p.current:
		fade = 0.0                                                # First person has its own body handling
	var tool: Node = character.get("_tool_node")
	if _fade_meshes.is_empty() or tool != _fade_tool:
		_set_fade_transparency(0.0)                               # A tool leaving the hands must not stay see-through
		_fade_tool = tool
		_fade_meshes.assign(character.find_children("*", "GeometryInstance3D", true, false))
	elif is_equal_approx(fade, _fade):
		return
	_fade = fade
	_set_fade_transparency(fade)


func _set_fade_transparency(amount: float) -> void:
	for g in _fade_meshes:
		if is_instance_valid(g):
			g.transparency = amount


func _update_body_visibility() -> void:
	var hands_full := equipped_tool_id != "" or carried_object != null or is_carrying_victim
	var eyes := cam_1p.current
	# In 3P hide the body once the camera is pushed into it; in 1P show arms and tool while working
	var show_3p := (not eyes) and _fade < 0.999
	character.set_first_person_view(eyes and hands_full)
	body_mesh.visible = show_3p or (eyes and hands_full)


func _update_prompt() -> void:
	_pickup_candidate = null
	if is_god_mode:
		context_prompt = ""
		return
	if is_down():
		context_prompt = ""                                       # The banner says what to do
		return
	if near_brass_fire_pole():
		context_prompt = "[E] SLIDE DOWN BRASS FIRE POLE"
		return
	if is_carrying_victim:
		context_prompt = ""                                       # The rescue system owns this prompt
		return
	if carried_object:
		context_prompt = "[LMB / RT] THROW  |  [Q] SET DOWN"
		return
	match equipped_tool_id:
		"":
			_pickup_candidate = find_nearest_pickup()
			context_prompt = "[E] PICK UP %s" % _object_label(_pickup_candidate) if _pickup_candidate else ""
		HOSELINE:
			context_prompt = "%s: [LMB / RT] FLOW WATER  |  [RMB / LT] AIM  |  [Q] DROP" % equipped_tool_name
		"pike_pole", "ny_hook":
			context_prompt = "%s: [LMB / RT] PULL CEILING  |  [RMB / LT] AIM  |  [Q] DROP" % equipped_tool_name
		"halligan":
			context_prompt = "%s: [LMB / RT] FORCE ENTRY  |  [RMB / LT] AIM  |  [Q] DROP" % equipped_tool_name
		"fire_axe", "flathead_axe":
			context_prompt = "%s: [LMB / RT] SWING  |  [RMB / LT] AIM  |  [Q] DROP" % equipped_tool_name
		"vent_saw":
			context_prompt = "%s: [LMB / RT] CUT VENT  |  [RMB / LT] AIM  |  [Q] DROP" % equipped_tool_name
		"holmatro":
			context_prompt = "%s: HOLD [LMB / RT] AT A JAMMED DOOR  |  [Q] DROP" % equipped_tool_name
		_:
			context_prompt = "%s: [Q] SET DOWN" % equipped_tool_name


func _object_label(rb: RigidBody3D) -> String:
	if rb.has_meta("display_name"):
		return String(rb.get_meta("display_name")).to_upper()
	return String(rb.name).lstrip("@").split("@")[0].replace("_", " ").strip_edges().to_upper()


func _on_footstep(_is_left: bool, _intensity: float) -> void:
	if audio_mgr and is_active and not is_god_mode and _has_footing():
		var on_grass := absf(global_position.x - (-36.03)) > 7.2 and (global_position.x < -42.5 or global_position.z < -18.0 or global_position.z > 16.0)
		audio_mgr.play_footstep(on_grass)


# =============================================================================
# PHYSICS
# =============================================================================

func _physics_process(delta: float) -> void:
	if not is_active:
		return
	_note_outside_move()
	_pos_prev = _pos_cur if _pos_cur.distance_to(global_position) < 0.01 else global_position
	_read_actions(delta)
	_step_crouch(delta)
	_step_smooth_prev = _step_smooth_y
	_step_nudge_prev = _step_nudge
	_stair_cadence_t = maxf(0.0, _stair_cadence_t - delta)
	var stair_goal := 1.0 if _stair_cadence_t > 0.0 else 0.0
	_stair_blend = lerpf(_stair_blend, stair_goal, 1.0 - exp(-(10.0 if stair_goal > _stair_blend else 4.5) * delta))
	if _stair_blend < 0.005:
		_stair_blend = 0.0
		_stair_dir_sign = 0.0
	var eff_step_decay := lerpf(STEP_DECAY, STAIR_STEP_DECAY, _stair_blend)
	_step_smooth_y *= exp(-eff_step_decay * delta)
	_step_nudge *= exp(-STEP_DECAY * delta)
	if absf(_step_smooth_y) < 0.0005:
		_step_smooth_y = 0.0
	gear_weight_lb = _gear_weight_frac() * BUNKER_GEAR_FULL_LB
	_victim_w = move_toward(_victim_w, 1.0 if is_carrying_victim else 0.0, delta / 0.35)
	_resolve_sibling_systems(delta)
	_update_nozzle_reaction_state(delta)
	_step_injury(delta)
	_move(delta)
	_update_roof_sounding_stride()
	_pos_cur = global_position
	_step_ground_lift(delta)
	if is_spraying_hose and not input_blocked:
		var tip := character.get_tool_tip()
		var point: Vector3 = get_aim_ray()["point"]
		var d := point - tip
		var nozzle := character.get_tool_direction()
		var dir := d.normalized() if d.length() > 1.2 and d.normalized().dot(nozzle) > 0.5 else nozzle
		_nozzle_dir_world = dir
		hose_spray_tick.emit(tip, dir, delta)


## Standing on something, counting the instants spent dropping off a curb or rolling over the edge of a step.
func _has_footing() -> bool:
	return is_on_floor() or (not is_god_mode and velocity.y <= 0.0 and (_step_down_t > 0.0 or _air_t < 0.06))


## Will a falling firefighter touch down within the jump buffer?
func _landing_soon() -> bool:
	if velocity.y >= 0.0:
		return false
	var drop := -velocity.y * JUMP_BUFFER + 0.5 * gravity_acc * JUMP_BUFFER * JUMP_BUFFER
	return not _ray(global_position + Vector3.UP * 0.1, global_position + Vector3.DOWN * drop, collision_mask).is_empty()


## move_and_slide with curbs and stairs. The capsule goes up or down at once; `_step_smooth_y` hides the jump.
func _slide_with_steps(delta: float) -> void:
	var was_floor := is_on_floor()
	var from := global_position
	if was_floor and not _wants_move and velocity.y <= 0.0 and Vector2(velocity.x, velocity.z).length() < REST_SPEED:
		_stand_still(from)
		return
	_resting = false
	if velocity.y <= 0.0 and (was_floor or _coyote_t > 0.0) and _try_step_up(delta):
		_step_roll_t = 0.12
	move_and_slide()
	var moved := global_position - from
	var run := Vector2(moved.x, moved.z).length()
	if is_on_floor():
		_step_down_t = 0.0
		if was_floor and moved.y < -(run * 1.4 + 0.012):          # Steeper than any walkable slope: snapped down a step
			_soften_step(moved.y)
	elif was_floor and velocity.y <= 0.0:
		# The round capsule hangs on the edge where floor snapping cannot reach: a curb, or a real drop?
		var c := global_position
		if not _ray(c + Vector3.UP * 0.1, c + Vector3.DOWN * (STEP_MAX + 0.04), collision_mask).is_empty():
			_step_down_t = 0.20
	if _step_roll_t > 0.0:
		_step_roll_t -= delta
		if moved.y > 0.0:
			_soften_step(moved.y)
	elif _step_down_t > 0.0 and moved.y < 0.0:
		_soften_step(moved.y)
	_step_down_t = maxf(0.0, _step_down_t - delta)


## Standing: no steps to look for, no drift down the slope. The floor is still probed every tick, so a deck or vehicle that
## moves away is noticed, but the millimetres by which the solver lands beside the last spot are not passed on.
func _stand_still(from: Vector3) -> void:
	velocity.x = 0.0
	velocity.z = 0.0
	if not _resting or _rest_pos.distance_to(from) > REST_SLACK:
		_rest_pos = from
	_resting = true
	_step_roll_t = 0.0
	_step_down_t = 0.0
	move_and_slide()
	var moving_floor := get_platform_velocity().length_squared() > 0.0001
	if not moving_floor and is_on_floor() and global_position.distance_to(_rest_pos) <= REST_SLACK:
		global_position = _rest_pos
	else:
		_rest_pos = global_position


## Catches a body that slipped through a seam in the ground. The DEM alone cannot tell: the collider, a floor slab or a
## cellar may well lie deeper than its interpolated height, and lifting someone off solid ground drops them right back.
func _rescue_from_void() -> void:
	if world_data == null:
		return
	var dem_y := world_data.sample_height(global_position.x, global_position.z)
	if global_position.y >= dem_y - VOID_DEPTH:
		return
	var at := Vector3(global_position.x, dem_y + 1.0, global_position.z)
	var ground := _ray(at, Vector3(at.x, global_position.y - STEP_MAX, at.z), 1)
	var goal := dem_y + 0.05
	if not ground.is_empty():
		goal = (ground["position"] as Vector3).y + safe_margin
		if goal - global_position.y < VOID_DEPTH:
			return                                                # Standing on it, or about to land on it
	elif is_on_floor():
		return
	_soften_step(goal - global_position.y)
	global_position.y = goal
	velocity.y = maxf(0.0, velocity.y)


func _soften_step(dy: float) -> void:
	if absf(dy) < REST_SLACK:
		return
	_step_smooth_y = clampf(_step_smooth_y - dy, -STEP_LAG_MAX, STEP_LAG_MAX)
	if absf(dy) >= 0.035:
		_stair_cadence_t = STAIR_CADENCE_HOLD
		_stair_dir_sign = 1.0 if dy > 0.0 else -1.0


## Lifts the capsule over a riser of up to STEP_MAX that blocks this tick's motion. Costs one shape test when nothing does.
func _try_step_up(delta: float) -> bool:
	var motion := Vector3(velocity.x, 0.0, velocity.z) * delta
	if motion.length() < 0.25 * delta:
		return false
	if is_on_floor():
		motion = motion.slide(get_floor_normal())
	var xf := global_transform
	# Look a little past the body's safe margin: a riser it already rests against is further away than a slow tick's motion.
	# Up to 8 contacts: on a ConcavePolygonShape3D staircase the tread triangles under the feet are reported too, and with
	# only 4 slots they could crowd out the riser ahead, so the step would snag.
	if not test_move(xf, motion + motion.normalized() * (safe_margin + 0.015), _step_col, 0.001, false, 8):
		return false
	var min_ny := cos(floor_max_angle)
	for i in _step_col.get_collision_count():
		var n := _step_col.get_normal(i)
		var inward := Vector3(-n.x, 0.0, -n.z)
		if n.y >= min_ny or n.y < -0.1 or inward.length() < 0.1 or inward.dot(motion) <= 0.0:
			continue
		var body := _step_col.get_collider(i)
		if body is CharacterBody3D or (body is RigidBody3D and not (body as RigidBody3D).freeze):
			continue                                              # People and loose props are shouldered aside, not climbed
		inward = inward.normalized()
		var at := _step_col.get_position(i)
		var probe := Vector3(at.x, xf.origin.y, at.z) + inward * 0.05
		var top := _ray(probe + Vector3.UP * (STEP_MAX + 0.03), probe + Vector3.UP * 0.02, collision_mask)
		if top.is_empty() or (top["normal"] as Vector3).y < min_ny:
			continue
		var rise := (top["position"] as Vector3).y - xf.origin.y
		if rise > STEP_MAX + 0.005:
			continue
		var up := Vector3.UP * (rise + 0.02)
		if test_move(xf, up):
			continue
		# Far enough over the edge for the capsule's round foot to rest on it instead of sliding back off
		var edge := (at - xf.origin).dot(inward)
		var nudge := inward * clampf(edge - 0.20 - motion.dot(inward), 0.0, 0.12)
		var flat := Vector3(motion.x, 0.0, motion.z) + nudge
		if test_move(xf.translated(up), flat, _step_col) and _step_col.get_travel().dot(inward) < edge - 0.22:
			return false
		global_position += up + nudge
		_step_nudge = (_step_nudge - nudge).limit_length(0.15)
		return true
	return false


func _update_roof_sounding_stride() -> void:
	if not is_roof_sounding_mode or is_god_mode or _pole_sliding or _collapse_drop_active:
		_sounding_pos_valid = false
		return
	if not _sounding_pos_valid:
		_sounding_prev_pos = global_position
		_sounding_pos_valid = true
		return
	var dx := global_position.x - _sounding_prev_pos.x
	var dz := global_position.z - _sounding_prev_pos.z
	var d_xz := sqrt(dx * dx + dz * dz)
	_sounding_prev_pos = global_position
	if d_xz > 2.5 or d_xz < 0.0001:
		return
	if not _has_footing():
		return
	_sounding_stride_accum += d_xz
	if _sounding_stride_accum >= ROOF_SOUNDING_STRIDE_M:
		var shown := get_shown_velocity()
		var h_vel := Vector3(shown.x, 0.0, shown.z)
		var fwd := h_vel.normalized() if h_vel.length_squared() > 0.04 else _body_forward()
		while _sounding_stride_accum >= ROOF_SOUNDING_STRIDE_M:
			_sounding_stride_accum -= ROOF_SOUNDING_STRIDE_M
			sounding_stride_step.emit(global_position, fwd)


func _move(delta: float) -> void:
	_stumble_t = maxf(0.0, _stumble_t - delta)
	_jump_buf_t = maxf(0.0, _jump_buf_t - delta)
	if _collapse_drop_active:
		_collapse_timer -= delta
		velocity.y = minf(velocity.y - gravity_acc * delta, -2.6)
		var h_damp := exp(-7.5 * delta)
		velocity.x *= h_damp
		velocity.z *= h_damp
		_wants_move = false
		_sprinting = false
		move_and_slide()
		if global_position.y <= _collapse_target_y + COLLAPSE_RELEASE_MARGIN_M or _collapse_timer <= 0.0:
			collision_mask = _collapse_saved_mask
			_collapse_drop_active = false
			if global_position.y < _collapse_target_y:
				global_position.y = _collapse_target_y
				velocity.y = minf(velocity.y, 0.0)
			_collapse_awaiting_landing = true
			_collapse_land_grace = 0.28
		return

	if is_on_floor() and not is_god_mode:
		_coyote_t = COYOTE_TIME
		_air_t = 0.0
	else:
		_coyote_t = maxf(0.0, _coyote_t - delta)
		_air_t += delta

	if is_down():
		_move_down(delta)
		return

	if _pole_sliding and world_data:
		global_position.y = move_toward(global_position.y, world_data.st9_z0 + 0.25, 7.5 * delta)
		if global_position.y <= world_data.st9_z0 + 0.30:
			_pole_sliding = false
		return

	if input_blocked:
		_sprinting = false
		_slide_t = 0.0
		_jump_was_pressed = Input.is_key_pressed(KEY_SPACE) or Input.is_joy_button_pressed(0, JOY_BUTTON_A)
		if is_god_mode:
			velocity = Vector3.ZERO
			return
		var stop_grip := 1.0 - exp(-(GROUND_DECEL if is_on_floor() else AIR_COAST) * delta)
		velocity.x = lerpf(velocity.x, 0.0, stop_grip)
		velocity.z = lerpf(velocity.z, 0.0, stop_grip)
		if not is_on_floor():
			velocity.y -= gravity_acc * delta
		else:
			velocity.y = -0.25
		_wants_move = false
		_slide_with_steps(delta)
		_rescue_from_void()
		_step_collapse_landing(delta)
		return

	# SUPERMAN DOUBLE-JUMP DETECTION (Space or Gamepad A pressed twice within 0.42s, or mid-air!)
	var jump_now := Input.is_key_pressed(KEY_SPACE) or Input.is_joy_button_pressed(0, JOY_BUTTON_A)
	var jump_just_pressed := jump_now and not _jump_was_pressed
	_jump_was_pressed = jump_now
	var can_jump := is_on_floor() or (_coyote_t > 0.0 and velocity.y <= 0.0)
	if jump_just_pressed and (is_god_mode or not is_carrying_victim):
		var now_ms := Time.get_ticks_msec()
		var dt_ms := now_ms - _last_jump_press_ms
		_last_jump_press_ms = now_ms
		if not is_god_mode:
			if dt_ms > 420 and (can_jump or _landing_soon()):     # Just off a ledge or just about to land: an ordinary jump
				_jump_buf_t = JUMP_BUFFER + delta
			else:
				# DOUBLE-JUMP ENGAGES SUPERMAN FLIGHT MODE!
				var v := velocity
				set_god_mode(true)
				global_position.y += 0.65
				velocity = Vector3(v.x, 8.0, v.z)
				if audio_mgr: audio_mgr.play_superman_takeoff()
				return
		else:
			if dt_ms <= 360:
				# DOUBLE-TAP SPACE/A IN AIR CLEANLY LANDS BACK ON FOOT!
				set_god_mode(false)
				return

	var ix := 0.0
	var iz := 0.0
	if _touch_move != Vector2.ZERO:
		ix = _touch_move.x
		iz = _touch_move.y
	else:
		if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP): iz -= 1.0
		if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN): iz += 1.0
		if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT): ix -= 1.0
		if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT): ix += 1.0
	var stick := pad_deadzone(Vector2(Input.get_joy_axis(0, JOY_AXIS_LEFT_X), Input.get_joy_axis(0, JOY_AXIS_LEFT_Y)))
	ix += stick.x
	iz += stick.y
	if Vector2(ix, iz).length() < 0.2:
		_sprint_latch = false

	# RT stays a sprint / boost trigger whenever it is not working a tool or a carried prop
	var rt_free := equipped_tool_id == "" and carried_object == null
	var sprint := Input.is_key_pressed(KEY_SHIFT) or _touch_sprint or _sprint_latch or (rt_free and Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT) > 0.35)

	if is_god_mode:
		_sprinting = sprint
		var cam_basis := Basis(Vector3.UP, look_yaw) * Basis(Vector3.RIGHT, look_pitch)
		var move_dir := (cam_basis.x * ix + cam_basis.z * iz)
		var vert := 0.0
		if jump_now or Input.is_key_pressed(KEY_E): vert += 1.0
		if Input.is_key_pressed(KEY_CTRL) or Input.is_key_pressed(KEY_Q) or Input.is_key_pressed(KEY_C) or Input.is_joy_button_pressed(0, JOY_BUTTON_B): vert -= 1.0
		move_dir += Vector3.UP * vert
		if move_dir.length() > 1.0: move_dir = move_dir.normalized()
		var spd := god_fly_speed * (2.8 if sprint else 1.0)
		velocity = velocity.lerp(move_dir * spd, clampf(delta * 8.5, 0.0, 1.0))
		global_position += velocity * delta
		if world_data:
			var floor_lim := world_data.sample_height(global_position.x, global_position.z) + 0.14
			if global_position.y < floor_lim:
				global_position.y = floor_lim
				velocity.y = maxf(0.0, velocity.y)
		return

	var yaw_basis := Basis(Vector3.UP, look_yaw)
	var dir := yaw_basis.x * ix + yaw_basis.z * iz
	dir.y = 0.0
	if dir.length() > 1.0: dir = dir.normalized()
	_wants_move = dir.length() > 0.02
	_sprinting = sprint and not (is_aiming or is_spraying_hose or is_crouching or is_carrying_victim or _stumble_t > 0.0) and dir.length() > 0.1
	var gw := _gear_weight_frac()
	var agility_mult := lerpf(UNIFORM_AGILITY_SPEED_MULT, 1.0, gw)
	var spd_w := (sprint_speed if _sprinting else walk_speed) * agility_mult
	if is_roof_sounding_mode:
		spd_w = minf(spd_w, ROOF_SOUNDING_URGENT_SPEED if _sprinting else ROOF_SOUNDING_WALK_SPEED)
	if is_crouching: spd_w = crouch_speed * lerpf(1.06, 1.0, gw)
	if is_aiming: spd_w = minf(spd_w, aim_speed)
	if is_spraying_hose: spd_w = minf(spd_w, spray_speed)
	if character.is_tool_action_active(): spd_w = minf(spd_w, walk_speed * 0.5)
	if is_instance_valid(carried_object): spd_w *= clampf(1.0 - carried_object.mass / 120.0, 0.55, 1.0)
	spd_w *= lerpf(1.0, VICTIM_SPEED_SCALE, _victim_w)
	if _stumble_t > 0.0:
		spd_w *= lerpf(1.0, 0.35, clampf(_stumble_t / COLLAPSE_STUMBLE_SEC, 0.0, 1.0))
		_jump_buf_t = 0.0
	if dizziness_01 > 0.05:
		spd_w *= lerpf(1.0, 0.72, dizziness_01)
	if _slide_t > 0.0 and not can_jump:
		_slide_t = 0.0                                            # Slid off an edge
	if _slide_t > 0.0:
		_slide_t = maxf(0.0, _slide_t - delta)
		var u := 1.0 - _slide_t / SLIDE_TIME
		if dir.length() > 0.1 and dir.dot(_slide_dir) > 0.0:      # A little steering, no reversing
			_slide_dir = _slide_dir.slerp(dir.normalized(), 1.0 - exp(-2.5 * delta)).normalized()
		var v_slide := lerpf(_slide_v0, crouch_speed, u * u)
		velocity.x = _slide_dir.x * v_slide
		velocity.z = _slide_dir.z * v_slide
	else:
		var wants_move := dir.length() > 0.1
		# 65-lb turnout + SCBA inertia vs crisp station-uniform agility
		var accel_eff := GROUND_ACCEL * lerpf(UNIFORM_ACCEL_MULT, BUNKER_ACCEL_MULT, gw)
		var decel_eff := GROUND_DECEL * lerpf(UNIFORM_DECEL_MULT, BUNKER_DECEL_MULT, gw)
		var rate := (accel_eff if wants_move else decel_eff) if _has_footing() else (AIR_CONTROL if wants_move else AIR_COAST)
		var grip := 1.0 - exp(-rate * delta)
		# Physical Nozzle Reaction Pushback: smooth 1-3/4" & 2-1/2" recoil, tangibly steadier when braced/kneeling!
		var push_xz := Vector3.ZERO
		if is_spraying_hose and nozzle_reaction_01 > 0.02 and not is_god_mode:
			var spray_flat := Vector3(_nozzle_dir_world.x, 0.0, _nozzle_dir_world.z)
			if spray_flat.length_squared() < 0.01:
				spray_flat = _body_forward()
			else:
				spray_flat = spray_flat.normalized()
			var brace := lerpf(1.0, NOZZLE_CROUCH_BRACE_MULT, nozzle_brace_stability)
			var heavy_mult := 1.18 if nozzle_diameter_in >= 2.25 else 1.0
			# Rearward bracing pushback (tangibly heavier standing upright on a 250 GPM 2-1/2" line; kneeling plants you!)
			push_xz = -spray_flat * (NOZZLE_PUSH_SPEED_MAX * nozzle_reaction_01 * heavy_mult * brace)
			if push_xz.length_squared() > 0.0025:
				_wants_move = true
		# Backdraft shockwave knockback decays via ground friction and flows through _slide_with_steps (ZERO wall/floor clip!)
		if _blast_vel.length_squared() > 0.001:
			_wants_move = true
			var b_decay := exp(-(BLAST_VEL_DECAY if _has_footing() else 1.8) * delta)
			_blast_vel *= b_decay
			if _blast_vel.length_squared() < 0.002:
				_blast_vel = Vector3.ZERO
		var goal_vx := dir.x * spd_w + push_xz.x + _blast_vel.x
		var goal_vz := dir.z * spd_w + push_xz.z + _blast_vel.z
		velocity.x = lerpf(velocity.x, goal_vx, grip)
		velocity.z = lerpf(velocity.z, goal_vz, grip)

	if is_on_floor():
		velocity.y = -0.25
	else:
		velocity.y -= gravity_acc * delta
		if _step_down_t > 0.0:
			velocity.y = minf(velocity.y, -3.0)                   # Put the foot down instead of floating off the curb
	if _jump_buf_t > 0.0 and can_jump:
		_jump_buf_t = 0.0
		if is_crouching:
			_crouch_toggle = false                                # First press stands up
			_set_crouched(false)
		else:
			velocity.y = jump_velocity
			_coyote_t = 0.0
			_step_down_t = 0.0
			_step_roll_t = 0.0
			if audio_mgr: audio_mgr.play_jump()

	var pre_floor := is_on_floor()
	if not pre_floor:
		_pre_land_vy = minf(_pre_land_vy, velocity.y)
	var push_v := Vector3(velocity.x, 0.0, velocity.z)
	_slide_with_steps(delta)
	# Weighted boot-plant landing compression (heavier planted feel in 65-lb bunker gear vs nimble station uniform)
	if not _was_on_floor_prev and is_on_floor() and _pre_land_vy < -2.4:
		var impact_01 := clampf((-_pre_land_vy - 2.4) / 6.0, 0.0, 1.0)
		var gear_thud := lerpf(0.55, 1.15, _gear_weight_frac())
		_kick_v.x -= 0.34 * impact_01 * gear_thud
		_step_smooth_y = clampf(_step_smooth_y + 0.045 * impact_01 * gear_thud, -STEP_LAG_MAX, STEP_LAG_MAX)
	if is_on_floor():
		_pre_land_vy = 0.0
	_was_on_floor_prev = is_on_floor()
	if _slide_t > 0.0 and _slide_t < SLIDE_TIME - 0.05 and Vector2(get_real_velocity().x, get_real_velocity().z).length() < 1.0:
		_slide_t = 0.0                                            # Ran into something solid
	for i in get_slide_collision_count():                         # Shoulder loose props out of the way
		var col := get_slide_collision(i)
		var rb := col.get_collider() as RigidBody3D
		if rb and not rb.freeze and absf(col.get_normal().y) < 0.7:
			var n := -col.get_normal()
			var gain := maxf(0.0, push_v.dot(n) - rb.linear_velocity.dot(n))
			rb.apply_impulse(n * gain * minf(rb.mass, 35.0) * 0.35, col.get_position() - rb.global_position)

	_rescue_from_void()
	_step_collapse_landing(delta)


func _step_collapse_landing(delta: float) -> void:
	if not _collapse_awaiting_landing:
		return
	_collapse_land_grace -= delta
	if is_on_floor() or global_position.y <= _collapse_target_y + 0.08 or _collapse_land_grace <= 0.0:
		_collapse_awaiting_landing = false
		_apply_collapse_landing_impact()


# =============================================================================
# DRAWN GROUND: what the boots are seen standing on
# =============================================================================

## ground_refiner of the character. Takes a ray hit on solid ground and returns [height, normal] of the street, sidewalk or
## lawn that is drawn there, or [] where the collider itself is what you see (floors, stairs, roofs, vehicles).
func _drawn_ground(hit: Dictionary) -> Array:
	var body := hit.get("collider") as Node
	if body == null:
		return []
	var id := body.get_instance_id()
	if not _ground_kind.has(id):
		_ground_kind[id] = _ground_kind_of(body)
	var kind: int = _ground_kind[id]
	if kind == 0:
		return []
	var at: Vector3 = hit["position"]
	if kind == 2 and world_data and at.y > world_data.st9_z0 + 0.12:    # Apparatus bay, living wing and stairs: exact as built
		return []
	_refresh_near_ground()
	var best := -INF
	var n := Vector3.UP
	for g: Dictionary in _ground_near:
		var box: AABB = g["box"]
		if at.x < box.position.x or at.x > box.end.x or at.z < box.position.z or at.z > box.end.z:
			continue
		var inv: Transform3D = g["inv"]
		var got: Dictionary = (g["tris"] as TriangleMesh).intersect_ray(inv * (at + Vector3.UP * float(g["up"])), inv.basis * Vector3.DOWN)
		if got.is_empty():
			continue
		var xf: Transform3D = g["xf"]
		var y := (xf * (got["position"] as Vector3)).y
		if y > best and y >= at.y - GROUND_SINK_MAX:
			best = y
			n = (xf.basis * (got["normal"] as Vector3)).normalized()
	if best == -INF:
		return []
	n = n if n.y >= 0.0 else -n
	return [best, n if n.y > 0.6 else hit["normal"]]


## 0 = the collider is the drawn surface, 1 = DEM terrain (refined onto the street / sidewalk / lawn meshes), 2 = Station 9 pad.
## Hero landmark *_Floors, *_Ramps and *_AutoWalkFloors bodies (and anything else PortlandV16HeroLandmarks spawns) are the
## exact stairs, stoops, landings and decks that are drawn: checked first, so they can never be taken for terrain and the
## drawn-ground lift never pulls the boots down to the DEM on a hero staircase.
static func _ground_kind_of(body: Node) -> int:
	var nm := String(body.name)
	if nm.begins_with("Hero_"):
		for suffix: String in HERO_EXACT_SUFFIXES:
			if nm.ends_with(suffix):
				return 0
	var host := body.get_parent()
	if host != null and String(host.name) == HERO_LANDMARKS_NODE:
		return 0
	if nm.begins_with("Jolt_DEM"):
		return 1
	if nm.begins_with("Station9_SolidFloors"):
		return 2
	return 0


func _refresh_near_ground() -> void:
	var here := global_position
	if _ground_all.is_empty():
		var now := Time.get_ticks_msec() * 0.001
		if now < _ground_retry:
			return
		_ground_retry = now + 1.0
		_collect_ground_meshes()
		if _ground_all.is_empty():
			return
	elif Vector2(here.x - _ground_near_at.x, here.z - _ground_near_at.z).length() < GROUND_NEAR * 0.5:
		return
	_ground_near_at = here
	_ground_near.clear()
	for g in _ground_all:
		var box := (g["box"] as AABB).grow(GROUND_NEAR)
		if here.x < box.position.x or here.x > box.end.x or here.z < box.position.z or here.z > box.end.z or not is_instance_valid(g["mesh"]):
			continue
		if g["tris"] == null:
			g["tris"] = (g["mesh"] as Mesh).generate_triangle_mesh()
		if g["tris"] != null:
			_ground_near.append(g)


func _collect_ground_meshes() -> void:
	var host := get_parent()
	var world := host.get_node_or_null(WORLD_ROOT_NAME) if host else null
	if world == null:
		return
	for n in world.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		for prefix: String in GROUND_MESHES:
			if mi.mesh and String(mi.name).begins_with(prefix):
				var xf := mi.global_transform
				_ground_all.append({"mesh": mi.mesh, "xf": xf, "inv": xf.affine_inverse(), "box": xf * mi.mesh.get_aabb(), "up": GROUND_MESHES[prefix], "tris": null})


## Raises (or lowers) the visible firefighter and the camera from the collider onto the drawn ground.
func _step_ground_lift(delta: float) -> void:
	_lift_prev = _lift
	var goal := _lift
	if is_god_mode or _pole_sliding:
		goal = 0.0
	else:
		var hit := _ray(global_position + Vector3.UP * 0.5, global_position + Vector3.DOWN * 0.9, collision_mask)
		if hit.is_empty():
			goal = 0.0 if _air_t > 0.5 else _lift                 # In a jump, keep it: the landing is on the same ground
		else:
			# Standing on a tailboard, a dock plate or a crate: the boots must feel for that surface too. Layer 1 (terrain, floors,
			# hero stairs and AutoWalkFloors) and Layer 2 are always in the mask.
			character.foot_ground_mask = FOOT_GROUND_MASK | (int((hit["collider"] as CollisionObject3D).collision_layer) & (4 | 16) if hit["collider"] is CollisionObject3D else 0)
			var drawn := _drawn_ground(hit)
			goal = 0.0 if drawn.is_empty() else float(drawn[0]) - (hit["position"] as Vector3).y
	if _lift_snap:
		_lift_snap = false
		_lift = goal
		_lift_prev = goal
	else:
		_lift = lerpf(_lift, goal, 1.0 - exp(-LIFT_RATE * delta))
		if absf(_lift - goal) < 0.0005:
			_lift = goal


# =============================================================================
# INJURY: BURNS
# =============================================================================

## Heat on the firefighter this tick. `flux_kwm2` is what arrives at the outside of the clothing; `flame_contact` means the flames
## reach the body, which never delivers less than FLAME_FLUX.
func apply_thermal_exposure(flux_kwm2: float, flame_contact: bool, delta: float) -> void:
	if delta <= 0.0 or not is_finite(flux_kwm2) or is_god_mode or not is_active or is_incapacitated or _revive_grace > 0.0:
		return
	var q := maxf(flux_kwm2, FLAME_FLUX if flame_contact else 0.0)
	if q <= 0.0:
		return
	thermal_flux_kwm2 = q
	_heat_age = 0.0
	# When RadiantHeatExposureEngine is actively driving our NIST 3-layer physiology, avoid double-integrating burns!
	if _phys_engine_age < 0.25:
		return
	var cover := _gear_coverage()
	var left := minf(delta, 1.0)
	while left > 0.0 and not is_incapacitated:
		var h := minf(left, 1.0 / 60.0)
		left -= h
		_integrate_burn(q, flame_contact, cover, h)
	_emit_burn(delta)


func _gear_coverage() -> float:
	if is_instance_valid(turnout_ctrl) and turnout_ctrl.has_method("get_thermal_protection"):
		return float((turnout_ctrl.call("get_thermal_protection") as Dictionary)["coverage"])
	return 0.90


func _integrate_burn(q_inc: float, flame_contact: bool, cover: float, h: float) -> void:
	# Standalone NIST / NFPA 1971 3-layer turnout model (mirrors RadiantHeatExposureEngine when run standalone)
	var posture_mult := 1.0
	if _last_in_smoke_flag:
		var head_y := get_head_world_y()
		var above_np := smoothstep(_last_neutral_plane_y - SMOKE_LAYER_BLEND, _last_neutral_plane_y + SMOKE_LAYER_BLEND, head_y)
		if is_crouching and head_y < _last_neutral_plane_y:
			above_np = 0.0
		posture_mult = lerpf(0.65 if flame_contact else NFPA_CROUCH_HEAT_MULT, 1.0, above_np)
	elif is_crouching and q_inc > NFPA_SAFE_FLUX and not flame_contact:
		posture_mult = 0.72
	var q_eff := q_inc * posture_mult
	effective_flux_kwm2 = q_eff
	thermal_zone = "CRITICAL_FLASHOVER" if q_eff > NFPA_FLASHOVER_FLUX else ("ELEVATED" if q_eff > 12.0 else ("ROUTINE" if q_eff >= NFPA_SAFE_FLUX else "SAFE"))
	var store := NFPA_TURNOUT_CAP_KJ * cover / 0.90
	if store > 1.0:
		var q_excess := maxf(0.0, q_eff - NFPA_SAFE_FLUX)
		if q_eff > NFPA_FLASHOVER_FLUX or flame_contact:
			var flash_sev := clampf((maxf(q_eff, NFPA_FLASHOVER_FLUX) - NFPA_FLASHOVER_FLUX) / 25.0, 0.0, 1.6)
			q_excess *= (2.2 + 3.2 * flash_sev)
		if q_eff < NFPA_SAFE_FLUX and not flame_contact:
			_soak_kj = maxf(0.0, _soak_kj * exp(-0.025 * h))
		else:
			_soak_kj = clampf(_soak_kj + (q_excess - _soak_kj * 0.014 * 0.45) * h, 0.0, store)
		stored_energy_kj_m2 = _soak_kj
		turnout_soak_pct = 100.0 * _soak_kj / store
	else:
		_soak_kj = 0.0
		stored_energy_kj_m2 = 0.0
		turnout_soak_pct = 0.0
	var bare := clampf((0.88 - cover) / 0.42, 0.0, 1.0)
	var through := smoothstep(0.52, 1.0, turnout_soak_pct * 0.01)
	var scald := clampf(smoothstep(NFPA_FLASHOVER_FLUX, 42.0, q_eff) * 18.0, 0.0, 26.0) if store > 1.0 else 0.0
	steam_scald_kw_m2 = scald
	var conducted := (maxf(q_eff, 6.0) * 0.55 + 9.5 * (turnout_soak_pct * 0.01)) * through if store > 1.0 else 0.0
	var target := maxf(q_eff * bare, conducted) + scald
	_skin_flux += (target - _skin_flux) * (1.0 - exp(-h / CLOTH_LAG))
	skin_temp_c = minf(SKIN_MAX_C, skin_temp_c + (_skin_flux / SKIN_HEAT_CAP - (skin_temp_c - SKIN_REST_C) * SKIN_PERFUSION) * h)
	_hurt_by_skin(h)


## Damage needs hot skin and heat still going in: stepping out of the fire stops most of it at once.
func _hurt_by_skin(h: float) -> void:
	var t := skin_temp_c
	var degree := 3 if t >= SKIN_BURN_3_C else (2 if t >= SKIN_BURN_2_C else (1 if t >= SKIN_BURN_1_C else 0))
	burn_degree = maxi(burn_degree, degree)
	if t < SKIN_PAIN_C:
		return
	var rate := 6.0 * inverse_lerp(SKIN_PAIN_C, SKIN_BURN_2_C, t)
	if t >= SKIN_BURN_2_C:
		rate = lerpf(BURN_HP_MIN, BURN_HP_MAX, clampf(inverse_lerp(SKIN_BURN_2_C, SKIN_BURN_3_C, t), 0.0, 1.0))
	rate *= clampf(_skin_flux / 12.0, 0.04, 1.0)
	health_pct = maxf(0.0, health_pct - rate * h)
	if health_pct <= 0.0:
		_incapacitate("thermal_burns")


func _emit_burn(delta: float) -> void:
	if skin_temp_c < SKIN_PAIN_C:
		return
	_burn_emit_t -= delta
	_sizzle_t -= delta
	_groan_t -= delta
	_flinch_t -= delta
	if _burn_emit_t <= 0.0:
		_burn_emit_t = 0.20
		player_burned.emit(thermal_flux_kwm2, health_pct, burn_degree)
	if is_incapacitated:
		return
	var sev := clampf(inverse_lerp(SKIN_PAIN_C, SKIN_BURN_3_C, skin_temp_c), 0.0, 1.0)
	if _sizzle_t <= 0.0:
		_sizzle_t = 0.42
		_play_hurt("sizzle", lerpf(-20.0, -8.0, sev), randf_range(0.92, 1.1))
	if _groan_t <= 0.0:
		_groan_t = randf_range(1.1, 1.7)
		_play_hurt("groan", lerpf(-14.0, -6.0, sev), randf_range(0.94, 1.08))
	if _flinch_t <= 0.0:                                          # Pulls away from the pain
		_flinch_t = randf_range(0.28, 0.5)
		_kick_v += Vector3(randf_range(-0.30, 0.10), randf_range(-0.32, 0.32), randf_range(-0.26, 0.26)) * (0.4 + 0.9 * sev)
		_cam_shake_t = minf(1.0, _cam_shake_t + 0.18 + 0.25 * sev)


## Water on the firefighter: the skin cools at once, the soaked gear within a few seconds. Burns already suffered remain.
func apply_water_cooling(delta: float) -> void:
	if delta <= 0.0:
		return
	skin_temp_c = 30.0 + (skin_temp_c - 30.0) * exp(-2.5 * delta) if skin_temp_c > 30.0 else skin_temp_c
	_skin_flux *= exp(-6.0 * delta)
	_shed_soak(exp(-0.45 * delta))
	if is_instance_valid(_sibling_heat_eng) and _sibling_heat_eng.has_method("apply_firefighter_water_cooling"):
		_sibling_heat_eng.call("apply_firefighter_water_cooling", delta)


func _shed_soak(keep: float) -> void:
	_soak_kj *= keep
	stored_energy_kj_m2 = _soak_kj
	turnout_soak_pct *= keep
	if turnout_soak_pct < 0.05:
		_soak_kj = 0.0
		stored_energy_kj_m2 = 0.0
		turnout_soak_pct = 0.0


## Back to full health: after a training reset, a rescue, or the [R] key.
func revive_or_reset_health() -> void:
	var was_down := is_incapacitated
	health_pct = 100.0
	skin_temp_c = SKIN_REST_C
	turnout_soak_pct = 0.0
	thermal_flux_kwm2 = 0.0
	effective_flux_kwm2 = 0.0
	burn_degree = 0
	is_incapacitated = false
	incapacitation_cause = ""
	last_impact_speed_mps = 0.0
	core_temp_c = 37.0
	shell_temp_c = 20.0
	moisture_barrier_temp_c = 26.0
	liner_temp_c = 31.0
	stored_energy_kj_m2 = 0.0
	steam_scald_kw_m2 = 0.0
	thermal_zone = "SAFE"
	cohb_pct = 0.8
	hcn_fed = 0.0
	heart_rate_bpm = 68.0
	breath_rate_bpm = 14.0
	scba_rmv_lpm = 40.0
	rehab_active = false
	vision_blur_01 = 0.0
	dizziness_01 = 0.0
	_blast_vel = Vector3.ZERO
	_skin_flux = 0.0
	_soak_kj = 0.0
	_heat_age = INF
	_burn_emit_t = 0.0
	_sizzle_t = 0.0
	_groan_t = 0.0
	_impact_cd = 0.0
	_impact_flash = 0.0
	_knockdown_timer = 0.0
	_hypoxia_vignette = 0.0
	if _fall_state == Fall.FALLING or _fall_state == Fall.DOWN:
		_begin_rise()
	if is_instance_valid(_sibling_heat_eng) and _sibling_heat_eng.has_method("reset_firefighter_physiology"):
		_sibling_heat_eng.call("reset_firefighter_physiology")
	if was_down and is_instance_valid(turnout_ctrl) and turnout_ctrl.has_method("on_player_revived"):
		turnout_ctrl.call("on_player_revived")


func get_thermal_state() -> Dictionary:
	var gear: Dictionary = turnout_ctrl.call("get_thermal_protection") if is_instance_valid(turnout_ctrl) and turnout_ctrl.has_method("get_thermal_protection") else {}
	return {
		"health_pct": health_pct,
		"skin_temp_c": skin_temp_c,
		"turnout_soak_pct": turnout_soak_pct,
		"thermal_flux_kwm2": thermal_flux_kwm2,
		"effective_flux_kwm2": effective_flux_kwm2,
		"skin_flux_kwm2": _skin_flux,
		"gear_weight_lb": gear_weight_lb,
		"burn_degree": burn_degree,
		"is_incapacitated": is_incapacitated,
		"incapacitation_cause": incapacitation_cause,
		"is_burning": _heat_age < 0.15 and skin_temp_c >= SKIN_PAIN_C,
		"gear_coverage": _gear_coverage(),
		"gear_label": gear.get("label", "FULL TURNOUTS"),
		"is_knocked_down": is_down(),
		"knockdown_remaining_s": _knockdown_timer,
		"last_impact_speed_mps": last_impact_speed_mps,
		"thermal_zone": thermal_zone,
		"core_temp_c": core_temp_c,
		"shell_temp_c": shell_temp_c,
		"moisture_barrier_temp_c": moisture_barrier_temp_c,
		"liner_temp_c": liner_temp_c,
		"stored_energy_kj_m2": stored_energy_kj_m2,
		"steam_scald_kw_m2": steam_scald_kw_m2,
		"cohb_pct": cohb_pct,
		"hcn_fed": hcn_fed,
		"heart_rate_bpm": heart_rate_bpm,
		"breath_rate_bpm": breath_rate_bpm,
		"scba_rmv_lpm": scba_rmv_lpm,
		"rehab_active": rehab_active,
		"vision_blur_01": vision_blur_01,
		"dizziness_01": dizziness_01,
		"nozzle_psi": nozzle_psi,
		"nozzle_gpm": nozzle_gpm,
		"nozzle_diameter_in": nozzle_diameter_in,
		"nozzle_reaction_lbf": nozzle_reaction_lbf,
		"nozzle_brace_stability": nozzle_brace_stability,
	}


func _step_injury(delta: float) -> void:
	_heat_age += delta
	_phys_engine_age += delta
	_impact_cd = maxf(0.0, _impact_cd - delta)
	_revive_grace = maxf(0.0, _revive_grace - delta)
	if _phys_engine_age < 0.25:
		return
	# Standalone heart-rate & Scott 45-min SCBA RMV curve when RadiantHeatExposureEngine isn't attached
	var hr_target := clampf(68.0 + 92.0 * _exertion_01 + 14.0 * maxf(0.0, core_temp_c - 37.2), 68.0, 188.0)
	heart_rate_bpm = lerpf(heart_rate_bpm, hr_target, 1.0 - exp(-(0.16 if hr_target > heart_rate_bpm else 0.06) * delta))
	var flux_drive := clampf((effective_flux_kwm2 - 3.5) / 14.0, 0.0, 1.0) * 0.22
	var therm_drive := clampf(maxf(0.0, core_temp_c - 37.2) * 0.24 + clampf(turnout_soak_pct * 0.01, 0.0, 1.0) * 0.22 + flux_drive, 0.0, 0.40)
	var rmv_load := clampf(_exertion_01 * 0.88 + therm_drive * 0.42, 0.0, 1.0)
	scba_rmv_lpm = lerpf(40.0, 115.0, pow(rmv_load, 1.18))
	breath_rate_bpm = lerpf(13.5, 36.0, clampf((scba_rmv_lpm - 40.0) / 75.0, 0.0, 1.0))
	if _heat_age < 0.12:
		return
	# Out of the heat. Gear that is soaked through keeps cooking whoever is inside it for a while.
	thermal_flux_kwm2 = 0.0
	effective_flux_kwm2 = 0.0
	steam_scald_kw_m2 = maxf(0.0, steam_scald_kw_m2 - 8.0 * delta)
	var stored := 5.0 * smoothstep(0.55, 1.0, turnout_soak_pct * 0.01)
	_skin_flux += (stored - _skin_flux) * (1.0 - exp(-delta / CLOTH_LAG))
	skin_temp_c += (_skin_flux / SKIN_HEAT_CAP - (skin_temp_c - SKIN_REST_C) * SKIN_RECOVERY) * delta
	_shed_soak(exp(-TURNOUT_SHED * delta))
	if not is_incapacitated and not is_god_mode and _revive_grace <= 0.0:
		_hurt_by_skin(delta)


# =============================================================================
# INJURY: VEHICLE IMPACT, KNOCKDOWN & COLLAPSE
# =============================================================================

## On the ground, in the air on the way there, or getting back up.
func is_down() -> bool:
	return _fall_state != Fall.NONE


## Struck by a vehicle moving at `car_vel`. Anything from a light car up throws the firefighter at the full speed; a bicycle does not.
func apply_vehicle_impact(car_vel: Vector3, car_mass_kg: float, hit_point: Vector3) -> void:
	var speed := car_vel.length()
	if speed < VEHICLE_IMPACT_MIN or not car_vel.is_finite() or is_god_mode or not is_active or _revive_grace > 0.0:
		return
	if _impact_cd > 0.0 and speed < last_impact_speed_mps + 1.0:  # The same bumper, a tick later
		return
	_impact_cd = 0.6
	last_impact_speed_mps = speed
	var m := car_mass_kg if car_mass_kg > 0.0 else 1500.0
	var given := speed * minf(1.0, (m / (m + PLAYER_MASS_KG)) / (800.0 / (800.0 + PLAYER_MASS_KG)))
	var flat := Vector3(car_vel.x, 0.0, car_vel.z)
	if flat.length() < 0.1:
		flat = global_position - hit_point
		flat.y = 0.0
	var dir := flat.normalized() if flat.length() > 0.01 else -_body_forward()
	if is_instance_valid(carried_object):
		drop_carried_object()
	velocity = dir * clampf(given * 0.85, 3.0, 14.0) + Vector3.UP * clampf(given * 0.35, 1.8, 5.5)
	_pole_sliding = false
	_collapse_awaiting_landing = false
	_knockdown_timer = clampf(1.5 + (given - VEHICLE_IMPACT_MIN) * 0.14, 1.5, 3.2)
	_start_fall(dir, 2.0 * velocity.y / gravity_acc + 0.22, 1.0 if given > 9.0 else 0.0)
	# Hit off-centre, the body also spins about its long axis
	_fall_roll += signf(dir.cross(hit_point - global_position).y) * (TAU if given > 6.0 and Vector2(hit_point.x - global_position.x, hit_point.z - global_position.z).slide(Vector2(dir.x, dir.z)).length() > 0.18 else 0.0)
	var local := dir.rotated(Vector3.UP, -look_yaw)
	_kick_v += Vector3(-1.2 * local.z, -0.9 * local.x, -1.1 * local.x + randf_range(-0.3, 0.3)) * clampf(given / 9.0, 0.5, 1.5)
	_cam_shake_t = 1.0
	_impact_flash = clampf(0.45 + given * 0.05, 0.5, 1.0)
	_play_hurt("thud", clampf(-9.0 + given * 0.6, -8.0, 0.0), clampf(1.12 - given * 0.015, 0.85, 1.1))
	register_tool_exertion(0.6)
	if is_incapacitated:
		return
	health_pct = maxf(0.0, health_pct - clampf((given - 2.0) * 6.5, 8.0, 85.0))
	if health_pct <= 0.0:
		_incapacitate("vehicle_impact")
	else:
		_play_hurt("groan", -7.0, randf_range(0.9, 1.0))


func _incapacitate(cause: String) -> void:
	if is_incapacitated:
		return
	is_incapacitated = true
	health_pct = 0.0
	incapacitation_cause = cause
	if is_instance_valid(carried_object):
		drop_carried_object()
	if _fall_state == Fall.NONE or _fall_state == Fall.RISING:    # Legs give way: down onto the face
		_start_fall(_body_forward(), 0.95, 0.0)
	_play_hurt("alarm", -7.0, 1.0)
	if is_instance_valid(turnout_ctrl) and turnout_ctrl.has_method("on_player_incapacitated"):
		turnout_ctrl.call("on_player_incapacitated")
	player_incapacitated.emit(cause)


func _start_fall(dir: Vector3, dur: float, turns: float) -> void:
	_fall_state = Fall.FALLING
	_fall_t = 0.0
	_fall_dur = maxf(dur, 0.3)
	_fall_turns = turns
	_fall_dir = dir
	_fall_normal = Vector3.UP
	_fall_landed = false
	# Falling the way they face ends on the chest, falling back ends on the pack. From the side, roll onto the nearer of the two.
	var side := dir.signed_angle_to(_body_forward(), Vector3.UP)
	character.limp_supine = absf(side) > PI * 0.5
	_fall_roll = -side if absf(side) <= PI * 0.5 else wrapf(PI - side, -PI, PI)
	character.cancel_tool_action()
	_clear_ground_state()
	_sprinting = false
	_sprint_latch = false
	is_aiming = false
	is_spraying_hose = false
	_crouch_toggle = false
	is_crouching = true                                           # The low capsule is the closest to a body on the ground


func _begin_rise() -> void:
	_fall_state = Fall.RISING
	_fall_t = 0.0


func _end_fall() -> void:
	if _fall_state == Fall.NONE:
		return
	_fall_state = Fall.NONE
	_knockdown_timer = 0.0
	character.limp = 0.0
	character.limp_flail = 0.0
	_set_crouched(false)


## Out of control: gravity, friction and walls only.
func _move_down(delta: float) -> void:
	_wants_move = false
	_sprinting = false
	_resting = false
	_jump_buf_t = 0.0
	_jump_was_pressed = Input.is_key_pressed(KEY_SPACE) or Input.is_joy_button_pressed(0, JOY_BUTTON_A)
	var drop := velocity.y
	if is_on_floor() and velocity.y <= 0.0:
		var flat := Vector2(velocity.x, velocity.z).move_toward(Vector2.ZERO, DOWN_FRICTION * delta)
		velocity = Vector3(flat.x, -0.25, flat.y)
	else:
		velocity.y -= gravity_acc * delta
	move_and_slide()
	if is_on_floor():
		_fall_normal = _fall_normal.lerp(get_floor_normal(), 1.0 - exp(-10.0 * delta)).normalized()
		if not _fall_landed and drop < -1.0:
			_fall_landed = true
			_play_hurt("thud", clampf(-16.0 - drop, -14.0, -4.0), 0.9)
			_cam_shake_t = minf(1.0, _cam_shake_t + 0.5)
			_kick_v += Vector3(-0.8, randf_range(-0.3, 0.3), randf_range(-0.5, 0.5))
	_rescue_from_void()
	_step_collapse_landing(delta)
	_knockdown_timer = maxf(0.0, _knockdown_timer - delta)
	if not is_incapacitated and _knockdown_timer <= RISE_TIME and _fall_state == Fall.DOWN and is_on_floor():
		_begin_rise()


func _step_fall(delta: float) -> void:
	var roll_goal := 0.0
	if _fall_state != Fall.NONE:
		_fall_t += delta
		match _fall_state:
			Fall.FALLING:
				if _fall_t >= _fall_dur:
					_fall_state = Fall.DOWN
			Fall.RISING:
				if _fall_t >= RISE_TIME:
					_end_fall()
		var limp_goal := 1.0 if _fall_state == Fall.FALLING or _fall_state == Fall.DOWN else 0.0
		character.limp = move_toward(character.limp, limp_goal, delta * (7.0 if limp_goal > 0.0 else 1.0 / RISE_TIME))
		character.limp_flail = move_toward(character.limp_flail, 1.0 if _fall_state == Fall.FALLING and _knockdown_timer > 0.0 else 0.0, delta * 5.0)
		if limp_goal > 0.0:
			roll_goal = 1.15 if _fall_dir.dot(Basis(Vector3.UP, look_yaw).x) < 0.0 else -1.15
	_view_roll = lerpf(_view_roll, roll_goal, 1.0 - exp(-5.0 * delta))
	if absf(_view_roll) < 0.001:
		_view_roll = 0.0


## Tips the animated body over about its middle, then sets it down so that its lowest part touches the ground.
func _pose_fallen_body(local_off: Vector3) -> void:
	var u := clampf(_fall_t / _fall_dur, 0.0, 1.0)
	var tip := 1.0
	match _fall_state:
		Fall.FALLING:
			tip = u * u * (3.0 - 2.0 * u) if _fall_turns == 0.0 else 1.0 - pow(1.0 - u, 1.35)
		Fall.RISING:
			tip = 1.0 - smoothstep(0.0, 1.0, _fall_t / RISE_TIME)
	var angle := tip * (PI * 0.5 + (TAU * _fall_turns if _fall_state == Fall.FALLING else 0.0))
	var roll := tip * (_fall_roll if _fall_state == Fall.FALLING else wrapf(_fall_roll, -PI, PI))
	var lie := Basis(Quaternion(Vector3.UP, Vector3.UP.slerp(_fall_normal, tip).normalized()))
	var world_b := lie * Basis(Vector3.UP.cross(_fall_dir).normalized(), angle) * Basis(Vector3.UP, _body_yaw + roll)
	var b := Basis(Vector3.UP, -look_yaw) * world_b
	var n := Basis(Vector3.UP, -look_yaw) * lie.y
	var at := local_off - b * Vector3(0.0, 0.92, 0.0)               # Middle of the body over the capsule
	var low := INF
	for p in character.get_body_hull():
		low = minf(low, (at + b * p - local_off).dot(n))
	body_mesh.transform = Transform3D(b, at - n * (low - 0.004))


## [R], gamepad A or a tap gets an incapacitated firefighter back on their feet. Taken before the scene sees the key, which would
## otherwise wipe the whole incident.
func _input(event: InputEvent) -> void:
	if not is_active or health_pct >= 100.0 and not is_incapacitated:
		return
	var key: bool = event is InputEventKey and event.pressed and not event.echo and (event as InputEventKey).keycode == KEY_R
	if key:
		var typing := get_viewport().gui_get_focus_owner()
		if typing is LineEdit or typing is TextEdit:
			return
	if not is_incapacitated:
		if key and not input_blocked:
			revive_or_reset_health()                              # The scene's own [R] goes back to quarters: start fresh there
		return
	var ready_up := _fall_state == Fall.DOWN
	if key or ready_up and (event is InputEventJoypadButton and event.pressed and (event as InputEventJoypadButton).button_index == JOY_BUTTON_A
			or touch_mode and event is InputEventScreenTouch and event.pressed):
		revive_or_reset_health()
		_revive_grace = 3.0
		get_viewport().set_input_as_handled()


# =============================================================================
# INJURY: WHAT IT LOOKS AND SOUNDS LIKE
# =============================================================================

const HURT_SHADER := """shader_type canvas_item;
render_mode unshaded;
uniform float pain = 0.0;
uniform float pulse = 0.0;
uniform float flash = 0.0;
uniform float dark = 0.0;
uniform float hypoxia = 0.0;
void fragment() {
	vec2 p = (UV - 0.5) * 2.0;
	float r = length(p * vec2(0.86, 1.0));
	float ragged = 0.05 * sin(atan(p.y, p.x) * 9.0 + TIME * 2.3) + 0.03 * sin(atan(p.y, p.x) * 17.0 - TIME * 3.1);
	float reach = mix(1.15, 0.42, pain) - 0.10 * pulse * pain;
	float burn = smoothstep(reach, reach + 0.62, r + ragged * pain) * pain * (0.72 + 0.28 * pulse);
	float hit = smoothstep(0.15, 1.25, r) * flash;
	float hyp_reach = mix(1.12, 0.34, hypoxia);
	float hyp_wob = 0.06 * sin(TIME * 2.1 + atan(p.y, p.x) * 3.0) * hypoxia;
	float hyp = smoothstep(hyp_reach, hyp_reach + 0.68, r + hyp_wob) * hypoxia * 0.86;
	vec3 heat = mix(vec3(0.62, 0.03, 0.01), vec3(1.0, 0.34, 0.05), pulse * smoothstep(0.7, 1.3, r));
	vec3 smoke_tint = vec3(0.11, 0.10, 0.09);
	float shade = dark * smoothstep(0.2, 1.3, r);
	vec3 col = heat * burn * (1.0 - hit) + vec3(0.42, 0.0, 0.0) * hit + smoke_tint * hyp * (1.0 - burn);
	float a = max(max(burn, hit), max(shade, hyp));
	COLOR = vec4(col / max(max(max(burn, hit), hyp), 0.001) * step(0.001, max(max(burn, hit), hyp)) * (1.0 - shade * 0.5), a * 0.92);
}"""

func _build_hurt_feedback() -> void:
	var veil := CanvasLayer.new()
	veil.name = "Injury_Vignette"
	veil.layer = 16                                               # Over the SCBA mask and thermal camera, under the menus
	add_child(veil)
	_hurt_rect = ColorRect.new()
	_hurt_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hurt_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hurt_mat = ShaderMaterial.new()
	_hurt_mat.shader = Shader.new()
	_hurt_mat.shader.code = HURT_SHADER
	_hurt_rect.material = _hurt_mat
	_hurt_rect.visible = false
	veil.add_child(_hurt_rect)
	_down_banner = Label.new()
	_down_banner.name = "Mayday_Banner"
	_down_banner.set_anchors_preset(Control.PRESET_CENTER_TOP)
	_down_banner.grow_horizontal = Control.GROW_DIRECTION_BOTH
	_down_banner.offset_top = 190.0
	_down_banner.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_down_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_down_banner.add_theme_font_size_override("font_size", 30)
	_down_banner.add_theme_color_override("font_color", Color(1.0, 0.93, 0.86))
	var box := StyleBoxFlat.new()
	box.bg_color = Color(0.45, 0.02, 0.01, 0.88)
	box.border_color = Color(1.0, 0.36, 0.08)
	box.set_border_width_all(3)
	box.set_corner_radius_all(6)
	box.set_content_margin_all(18.0)
	_down_banner.add_theme_stylebox_override("normal", box)
	_down_banner.visible = false
	veil.add_child(_down_banner)
	for i in 4:
		var sp := AudioStreamPlayer.new()
		sp.name = "Injury_SFX_%d" % i
		add_child(sp)
		_hurt_players.append(sp)
	_bake_hurt_audio()


func _update_hurt_feedback(delta: float) -> void:
	var goal := 0.0
	if is_incapacitated:
		goal = 0.85 if incapacitation_cause == "thermal_burns" else 0.35
	elif skin_temp_c > 41.0:
		goal = clampf(0.20 + 0.80 * inverse_lerp(41.0, SKIN_BURN_3_C, skin_temp_c), 0.0, 1.0)
	_pain = lerpf(_pain, goal, 1.0 - exp(-(9.0 if goal > _pain else 2.2) * delta))
	_hypoxia_vignette = lerpf(_hypoxia_vignette, vision_blur_01, 1.0 - exp(-4.5 * delta))
	_impact_flash = move_toward(_impact_flash, 0.0, delta * 0.9)
	_pain_clock = fposmod(_pain_clock + delta * lerpf(1.3, 2.6, _pain), 1000.0)
	var dark := 0.55 if is_incapacitated else 0.0
	_hurt_rect.visible = not external_camera and (_pain > 0.01 or _impact_flash > 0.0 or dark > 0.0 or _hypoxia_vignette > 0.01)
	if _hurt_rect.visible:
		_hurt_mat.set_shader_parameter("pain", _pain)
		_hurt_mat.set_shader_parameter("pulse", pow(0.5 + 0.5 * sin(_pain_clock * TAU), 2.0))
		_hurt_mat.set_shader_parameter("flash", _impact_flash)
		_hurt_mat.set_shader_parameter("dark", dark)
		_hurt_mat.set_shader_parameter("hypoxia", _hypoxia_vignette)
	_down_banner.visible = is_incapacitated and not external_camera
	if _down_banner.visible:
		var what: String = "STRUCK BY VEHICLE" if incapacitation_cause == "vehicle_impact" else ("TOXIC SMOKE INHALATION (CO/HCN)" if incapacitation_cause == "toxic_smoke_inhalation" else ["BURNED", "FIRST-DEGREE BURNS", "SECOND-DEGREE BURNS", "THIRD-DEGREE BURNS"][burn_degree])
		_down_banner.text = "MAYDAY  MAYDAY  MAYDAY\nFIREFIGHTER DOWN: %s\n%s" % [what, "TAP TO RECOVER" if touch_mode else "PRESS [R] TO RECOVER"]


func _play_hurt(clip: String, vol_db: float, pitch: float) -> void:
	if _hurt_players.is_empty() or not _hurt_wavs.has(clip) or not is_inside_tree():
		return
	var p := _hurt_players[_hurt_idx]
	_hurt_idx = (_hurt_idx + 1) % _hurt_players.size()
	p.stream = _hurt_wavs[clip]
	p.volume_db = vol_db
	p.pitch_scale = pitch
	p.play()


func _bake_hurt_audio() -> void:
	const SR := 22050
	var rng := RandomNumberGenerator.new()
	rng.seed = 1971
	# Sizzle: bright hiss with fat-in-the-pan crackle
	var s := PackedFloat32Array()
	s.resize(int(SR * 0.55))
	var lp := 0.0
	var pop := 0.0
	for i in s.size():
		var t := float(i) / SR
		var n := rng.randf_range(-1.0, 1.0)
		lp += (n - lp) * 0.30
		if rng.randf() < 0.0035:
			pop = rng.randf_range(0.5, 1.0)
		pop *= 0.985
		s[i] = ((n - lp) * 0.34 + n * pop * 0.5) * minf(1.0, t / 0.04) * minf(1.0, (0.55 - t) / 0.16)
	_hurt_wavs["sizzle"] = _hurt_wav(s, SR)
	# Groan: glottal buzz through two vowel formants, pitch sagging, teeth clenched
	s.resize(int(SR * 0.62))
	var ph := 0.0
	var f1 := Vector2.ZERO
	var f2 := Vector2.ZERO
	for i in s.size():
		var t := float(i) / SR
		ph = fposmod(ph + (128.0 - 46.0 * t + 5.0 * sin(t * 38.0)) / SR, 1.0)
		var src := (1.0 - 2.0 * ph) * 0.6 + rng.randf_range(-0.22, 0.22)
		f1.y += (TAU * 520.0 / SR) * (src - f1.x - 0.22 * f1.y)
		f1.x += (TAU * 520.0 / SR) * f1.y
		f2.y += (TAU * 1080.0 / SR) * (src - f2.x - 0.20 * f2.y)
		f2.x += (TAU * 1080.0 / SR) * f2.y
		s[i] = tanh((f1.y * 0.5 + f2.y * 0.25) * 0.8) * 0.6 * minf(1.0, t / 0.05) * pow(maxf(0.0, 1.0 - t / 0.62), 0.8)
	_hurt_wavs["groan"] = _hurt_wav(s, SR)
	# Thud: body against sheet metal or pavement
	s.resize(int(SR * 0.45))
	lp = 0.0
	ph = 0.0
	for i in s.size():
		var t := float(i) / SR
		ph += TAU * (48.0 + 70.0 * exp(-t * 26.0)) / SR
		lp += (rng.randf_range(-1.0, 1.0) - lp) * 0.16
		s[i] = tanh(sin(ph) * exp(-t * 9.0) * 1.3 + lp * exp(-t * 30.0) * 2.2) * 0.85
	_hurt_wavs["thud"] = _hurt_wav(s, SR)
	# Alarm: three falling two-tone calls
	s.resize(int(SR * 1.5))
	ph = 0.0
	for i in s.size():
		var t := float(i) / SR
		var u := fposmod(t, 0.5)
		ph += TAU * (1480.0 if u < 0.2 else 1110.0) / SR
		s[i] = (sin(ph) + 0.3 * sin(ph * 3.0)) * 0.42 * (minf(1.0, u / 0.008) * minf(1.0, maxf(0.0, 0.42 - u) / 0.02))
	_hurt_wavs["alarm"] = _hurt_wav(s, SR)


func _hurt_wav(samples: PackedFloat32Array, rate: int) -> AudioStreamWAV:
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in samples.size():
		bytes.encode_s16(i * 2, int(clampf(samples[i], -1.0, 1.0) * 32000.0))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = rate
	wav.data = bytes
	return wav
