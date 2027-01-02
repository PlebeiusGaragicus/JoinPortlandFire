class_name Engine9Controller
extends CharacterBody3D
## V4 AAA DRIVABLE PORTLAND FIRE ENGINE 9:
##   - Exterior / 3rd-Person / Mirror View: Real 19,290-tri Pierce Heavy Rescue Fire Engine (Layer 2!)
##   - Driver Seat 1st-Person View: Dedicated AAA Hollow Leather/Gauge/MDT Cockpit (Layer 1!)
##     with crystal-clear split windshield, open side windows, real illuminated speedometer/tach/PSI gauges,
##     BOEC FMA 09 MDT CAD display, smooth rotating leather steering wheel, AND
##   - TWO LIVE REAL-TIME WORKING WEST-COAST SIDE MIRRORS + OVERHEAD BACKUP MONITOR
##     (Optimized with 220m mirror far-clip, Layer 2 exterior visibility, & staggered 30Hz update -> 60 FPS!)
##   - ZERO-CLIPPING PHYSICS: Collides cleanly with Layer 2 solid buildings only, conforms smoothly to
##     USGS 3DEP DEM terrain & Station 9 apron, NEVER gets trapped in ground/curbs/vehicles, PLUS R = Instant Reset!

## Emitted for every crash-level hit on another vehicle. See VehicleCrashPhysics.crash_occurred for the keys.
signal vehicle_impact(info: Dictionary)
## Fire damage. wheel_idx: 0 FL, 1 FR, 2 RL, 3 RR.
signal tire_blown(wheel_idx: int, world_pos: Vector3)
signal cab_overheat_triggered(temp_c: float)
signal apparatus_ignited(world_pos: Vector3)
signal apparatus_extinguished(world_pos: Vector3)
## A crash that hurt the rig, for the service record: {"pos", "label", "speed_mps", "mph", "mass_kg", "damage_pct" (this hit),
## "crash_damage" (total), "stage" (0..4), "stage_name", "new_stage", "totaled"}. Scrapes do not count.
signal apparatus_crash_damaged(info: Dictionary)

const MASS_KG := 20000.0
const HULL_HALF_LEN := 4.55
const HULL_HALF_WID := 1.22

# Pierce Enforcer (PF&R Unit A171 — EV2 19.5 US Tons Gross) + NFPA 1901 Baffled 500-Gallon Booster Tank
const GRAVITY_MPS2 := 9.80665
const M_DRY_KG := 15800.0                # Dry operating apparatus (chassis, Cummins L9, Waterous 1500 GPM pump, ladders, hose, tools, 4 crew)
const M_UNSPRUNG_KG := 2100.0            # Axles, hubs, air brakes, dual rear tires, TAK-4 front arms
const M_SPRUNG_DRY_KG := 13700.0         # M_DRY_KG - M_UNSPRUNG_KG
const WATER_TANK_CAPACITY_GAL := 500.0
const KG_PER_GALLON := 3.78541           # Fresh water mass per US gallon (500 gal = 1,892.7 kg / 4,173 lb)
const M_WATER_MAX_KG := WATER_TANK_CAPACITY_GAL * KG_PER_GALLON
const M_FULL_KG := M_DRY_KG + M_WATER_MAX_KG   # 17,692.7 kg = 19.50 US short tons gross loaded mass

# CG & High-Mount Poly Booster Tank Geometry (heights measured above roll/pitch axis ~0.42 m above road)
const H_CG_DRY_M := 0.86
const H_TANK_BASE_M := 1.30
const H_TANK_FILL_GAIN_M := 0.28         # Water CG rises to 1.58 m above roll/pitch axis when full
const H_SLOSH_SURFACE_BONUS_M := 0.24    # Upper free-surface baffle impact zone (~1.72-1.82 m above axis)
const Z_TANK_M := 1.25                   # Tank centered aft of pump house over the rear frame rails

# NFPA 1901 Baffled Free-Surface Water-Slosh Pendulum Dynamics (2-axis coupled)
const SLOSH_OMEGA_LONG := 3.3            # rad/s (~0.525 Hz longitudinal surge across baffled compartments)
const SLOSH_ZETA_LONG := 0.34
const SLOSH_OMEGA_LAT := 4.0             # rad/s (~0.637 Hz transverse surge across baffled compartments)
const SLOSH_ZETA_LAT := 0.36
const SLOSH_LEN_LONG_M := 0.78           # Physical half-excursion of wave longitudinally (m)
const SLOSH_LEN_LAT_M := 0.48            # Physical half-excursion of wave laterally (m)
const SLOSH_HYDROSTATIC_LONG := 2.15     # Rectangular tank hydrostatic free-surface moment factor (L^3/12)
const SLOSH_HYDROSTATIC_LAT := 2.05      # Rectangular tank hydrostatic free-surface moment factor (W^3/12)

# TAK-4 Front Independent Suspension + Heavy Rear Multi-Leaf Springs (progressive bump-stop envelope)
const SUSP_DIVE_RAD := deg_to_rad(4.2)
const SUSP_SQUAT_RAD := deg_to_rad(2.8)
const SUSP_ROLL_RAD := deg_to_rad(4.8)
const SUSP_ROLL_REF_ACCEL := 5.5
const SUSP_OMEGA := 5.8
const SUSP_DAMPING := 0.54
const SUSP_HEAVE_MAX_M := 0.14
const K_HEAVE_N_M := 742000.0            # 18,567 N water load / 742,000 N/m = +2.50 cm static ride lift (500 -> 0 gal)
const ZETA_HEAVE := 0.52
const K_PITCH_NM_RAD := 1950000.0        # Effective pitch stiffness (TAK-4 + rear leafs + tire compliance)
const ZETA_PITCH := 0.54
const I_PITCH_DRY := 58000.0             # Sprung pitch inertia, kg*m^2 (omega_pitch ~ 5.8 rad/s)
const K_ROLL_NM_RAD := 1160000.0         # Effective roll stiffness before high-CG gravity softening
const ZETA_ROLL := 0.52
const I_ROLL_DRY := 19200.0              # Sprung roll inertia, kg*m^2 (omega_roll ~ 6.7 rad/s)
const WHEEL_KINGPIN_M := 0.080           # Front axle kingpin offset matching Engine9Compartments

# Bostrom Air-Ride 1P Driver Seat Vestibular Isolation (~26-28% heavily damped chassis feel, no motion sickness)
const CAB_FEEL_PITCH_FRAC := 0.26
const CAB_FEEL_ROLL_FRAC := 0.26
const CAB_FEEL_HEAVE_FRAC := 0.28
const CAB_FEEL_TAU_S := 0.14

# Terrain following: critically damped springs over the plane through the four tyre contact patches
# Where the tyres of engine9_exterior_pierce.glb touch the ground
const AXLE_FRONT_M := 2.45
const AXLE_REAR_M := 2.47
const HALF_TRACK_M := 0.88
const TYRE_LIFT_M := 0.005           # keeps the tread off the asphalt's depth value
const HEAVE_OMEGA := 15.0
const SLOPE_OMEGA := 8.5
const TERRAIN_DAMPING := 1.2         # over-damped: the chassis can only settle onto the ground, never rebound off it
# Slack between the sampled ground and the ride height. A rig at rest ignores anything smaller than this; the slack
# closes as it picks up speed, so moving tyres track the asphalt exactly.
const REST_DEADBAND_M := 0.008
const REST_SPEED := 0.08             # m/s, full deadband below this
const TRACK_SPEED := 2.5             # m/s, no deadband above this
const TYRE_ENVELOP_M := 0.7          # rolling distance over which tyres swallow a lip where two road meshes overlap
const OFF_ROAD_FADE_M := 8.0
const REST_SNAP_M := 0.0001          # a parked spring this close to its goal is finished
const TELEPORT_M := 3.0              # a longer move in one tick is a teleport: snap every spring instead of swinging

# Steering. The speed curve caps cornering at STEER_LAT_ACCEL, so the same stick travel is a tight bay-exit turn at
# walking pace and a lane change at 50 mph.
const STEER_LAT_ACCEL := 4.6         # m/s^2
const STEER_OMEGA_SLOW := 8.0        # steering-gear response at rest and at speed, rad/s
const STEER_OMEGA_FAST := 5.0
const STEER_RATE_MAX := deg_to_rad(85.0)

# Driveline
const LAUNCH_JERK := 7.5             # m/s^3, converter & turbo spooling up
const LIFT_JERK := 14.0              # m/s^3, torque draining away when the pedal is released
const GEAR_SHIFT_S := 0.22           # stationary pause between drive and reverse

# 3P chase camera
const CHASE_DIST_M := 9.4
const CHASE_DIST_FAST_M := 10.6
const CHASE_HEIGHT_M := 3.35
const CHASE_PITCH_REST := -0.22
const CHASE_RECENTER_DELAY := 1.6    # s without camera input
const CHASE_RECENTER_SPEED := 1.2    # m/s
const CHASE_RECENTER_OMEGA := 1.9
const CHASE_YAW_OMEGA := 5.5
const CHASE_LEAD_S := 0.80           # aims where the rig will point this far ahead; the yaw spring gives back 2 / omega
const CHASE_LEAD_MAX := 0.45
const CHASE_FOV_IDLE := 64.0
const CHASE_FOV_FAST := 74.0
const CHASE_FOV_SPEED := 45.0 / 2.23694
const CHASE_HARD_RADIUS := 0.34      # clears the near-plane corners
const CHASE_SOFT_RADIUS := 0.60      # starts easing in before the hard limit is reached

const PARKED_SLIDE_DECEL := 7.0      # locked tyres on asphalt when a parked rig gets shoved, m/s^2
const CAB_IDLE_SHIMMER_M := 0.00018  # under 0.5 mm peak to peak at any engine speed
const CAB_ROAD_BUZZ_M := 0.0016
const WIPER_SWEEP_RAD := deg_to_rad(46.0)
const WIPER_PARK_RAD := deg_to_rad(-86.0)
const WIPER_LABELS: Array[String] = ["AUTO RAIN", "OFF", "LOW", "HIGH"]
const DASH_EMERALD := Color(0.24, 0.96, 0.62)
const DASH_AMBER := Color(1.0, 0.68, 0.12)
const DASH_RED := Color(1.0, 0.16, 0.10)

# Fire damage. Heat load = radiant flux plus FLAME_CONTACT_KW while flames touch the rig, kW/m^2.
const FIRE_FLUX_MIN := 10.0
const FLAME_CONTACT_KW := 20.0
const FIRE_PCT_PER_KJ := 0.135       # damage %/s per kW/m^2: 25 kW/m^2 with flame contact burns the rig in about 15 s
const FIRE_PCT_RATE_MAX := 9.0       # %/s, so even a flashover takes the rig apart stage by stage
const HULL_AMBIENT_C := 25.0
const HULL_TAU_S := 30.0             # heating lag of the cab shell
const SCORCH_PCT := 10.0
const TIRE_POP_PCT: Array[float] = [30.0, 42.0, 53.0, 65.0]
const TIRE_DROP_M := 0.16
const TIRE_SPEED_CAP: Array[float] = [1000.0, 7.0, 4.5, 3.2, 2.2]      # m/s with 0..4 tires gone
const OVERHEAT_C := 160.0
const OVERHEAT_CLEAR_C := 90.0
const OVERHEAT_PCT := 50.0
const STALL_PCT := 75.0
const IGNITE_PCT := 92.0
const IGNITE_C := 210.0
const RIG_FIRE_FUEL_S := 420.0
const RIG_HRR_KW := 4200.0           # fully involved apparatus
const HOOD_POS := Vector3(0.0, 1.20, -4.66)
const WHEEL_IDS: Array[String] = ["FL", "FR", "RL", "RR"]
const FX_LAYER := 8                  # drawn by every main camera, skipped by the mirrors
const SFX_RATE := 22050

# Crash damage. A hit costs CRASH_GAIN * mass share * ((speed - CRASH_MIN_MPS) / CRASH_SPAN_MPS) ^ CRASH_POW percent: a wall at
# 15 m/s takes more than half of the rig, a Prius at the same speed about an eighth.
const CRASH_MIN_MPS := 3.5           # below this it is paint and sparks
const CRASH_SPAN_MPS := 18.5
const CRASH_GAIN := 115.0
const CRASH_POW := 1.3
const CRASH_WINDOW_S := 0.6          # one crash arrives from several probes; within this the worst report counts, not the sum
const CRASH_LOG_PCT := 2.0
const CRASH_STAGE_PCT: Array[float] = [15.0, 35.0, 60.0, 85.0]
const CRASH_STAGES: Array[String] = ["SOUND", "FRONT END DENTED", "RADIATOR BURST", "LIMP MODE", "TOTALED"]
const CRASH_LIMP_THROTTLE := 0.45
const CRASH_TIRE_CAP: Array[float] = [1000.0, 18.0, 12.8, 7.0, 4.5]    # m/s on 0..4 tires cut in a crash: shredded, not burnt to the rim
const CRASH_IGNITE_S := 1.4
const CRASH_WEEP_PCT := 8.0          # the radiator starts to weep and the engine to lose power
const CRASH_WORN_THROTTLE := 0.70    # power left just before limp mode
## What gives way under the bumper: [label, kg the front end feels]. The masses of trees, poles & hydrants are WorldDestructionAndFire's.
const BREAKAWAY: Dictionary = {"pole": ["POWER POLE", 9000.0], "streetlight": ["STREETLIGHT", 2500.0], "tree": ["STREET TREE", 12000.0],
	"hydrant": ["FIRE HYDRANT", 420.0], "sign": ["SIGN POST", 30.0], "yard": ["YARD FIXTURE", 60.0]}
const POST_BREAK_MPS := 1.5          # a sign post folds
const YARD_BREAK_MPS := 3.0          # fences, hedges, racks & benches
const YARD_KEPT := 0.96
const BREAK_MIN_INTO := 0.35         # share of the speed that has to go into a pole or trunk; less is a scrape along the side
const MAX_DENTS := 8
const MAX_DENT_M := 0.62
const RELIEF_HINT := "Engine 9 Disabled — Press [R] to Dispatch Relief Engine 9"

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var siren_audio: SirenAudioSynthesizer
var audio_mgr: SimAudioManager
var last_throttle: float = 0.0
var _wiper_l: Node3D
var _wiper_r: Node3D
var _wiper_t: float = 0.0
var _wiper_run_time: float = 0.0
var _wiper_idle_time: float = 0.0
var _windshield_panes: Array[MeshInstance3D] = []
var _windshield_mats: Array[ShaderMaterial] = []
var _windshield_rain: float = 0.0
var _windshield_time: float = 0.0
var wiper_mode: int = 0              # 0 = AUTO RAIN, 1 = OFF, 2 = LOW, 3 = HIGH
var _wiper_rate: float = 0.0         # rad/s of sweep phase
var _wiper_sweeping: bool = false    # false while parked or rising from park
var _air_brake_armed: bool = false
var _dash_digital_lbl: Label3D
var _dash_lbl_prev_visible: bool = true
var _last_bump_ms: int = 0

var is_driven: bool = false
## Set while a blocking modal (NFPA 1500 investigation) is up: pedals, wheel and horn are ignored and the rig brakes to a stop.
var input_blocked: bool = false
var is_first_person: bool = true:
	set(value):
		if value == is_first_person:
			return
		is_first_person = value
		update_active_camera()           # whoever flips the view (V key, menus, capture scripts) gets the camera too

var speed_mps: float = 0.0
var steer_angle: float = 0.0
var pump_engaged: bool = false       # PUMP GEAR: wheels locked, road throttle disconnected
var parking_brake: bool = true       # released by the driver's first throttle input
var is_braking: bool = false
var is_reversing: bool = false
var turn_signal: int = 0             # -1 left, 0 off, +1 right
var max_speed_mps: float = 28.5
var max_rev_mps: float = 8.5
var accel_rate: float = 5.4
var brake_rate: float = 10.0
var wheelbase: float = 5.25
var max_steer_rad: float = deg_to_rad(33.0)
## Live onboard booster tank water volume (0..500 US gallons). Auto-syncs with PumpPanelController when present,
## or can be driven directly via set_tank_water_gallons(gal).
var water_tank_gal: float = WATER_TANK_CAPACITY_GAL:
	set(value):
		water_tank_gal = clampf(value, 0.0, WATER_TANK_CAPACITY_GAL) if is_finite(value) else WATER_TANK_CAPACITY_GAL

var strobes_on: bool = true
var headlights_high: bool = false
var _strobe_timer: float = 0.0
var _mirror_frame_parity: int = 0
var _mirror_accum: float = 0.0

var visual_pivot: Node3D
var exterior_pierce: Node3D
var cockpit_aaa: Node3D
var steering_wheel_node: Node3D

var cab_cam_pivot: Node3D
var cab_camera: Camera3D
var chase_yaw_pivot: Node3D
var chase_spring: SpringArm3D
var chase_camera: Camera3D

var cab_look_yaw: float = 0.0
var cab_look_pitch: float = -0.02
var chase_orbit_yaw: float = 0.0
var chase_orbit_pitch: float = CHASE_PITCH_REST

var left_mirror_vp: SubViewport
var left_mirror_cam: Camera3D
var left_mirror_mount: Node3D
var right_mirror_vp: SubViewport
var right_mirror_cam: Camera3D
var right_mirror_mount: Node3D
var backup_vp: SubViewport
var backup_cam: Camera3D
var backup_mount: Node3D

var headlight_l: SpotLight3D
var headlight_r: SpotLight3D
var strobe_light_l: OmniLight3D
var strobe_light_r: OmniLight3D
var strobe_light_rear: OmniLight3D
var cab_dome_light: OmniLight3D

var _body_pitch: float = 0.0
var _body_roll: float = 0.0
var _terrain_pitch: float = 0.0
var _terrain_roll: float = 0.0
var _terrain_pitch_vel: float = 0.0
var _terrain_roll_vel: float = 0.0
var _heave_vel: float = 0.0
var _climb_rate: float = 0.0             # m/s, how fast the road rises under the rig
var _ground_y_prev: float = NAN          # NAN = snap to the ground on the next tick
var _grade_y_prev: float = 0.0           # the same without the asphalt lift: hills only, no lips
var _tyre_lift: PackedFloat32Array = [0.0, 0.0, 0.0, 0.0]    # asphalt over the bare ground under FL, FR, RL, RR
var _rest_plane: Vector3 = Vector3.ZERO  # ground height, pitch & roll after the deadband
var _last_tick_pos: Vector3 = Vector3.INF
var _last_tick_speed: float = 0.0        # a different speed_mps next tick was set from outside
var _steer_vel: float = 0.0
var _drive_accel: float = 0.0            # m/s^2 along the direction of travel
var _gear_dir: int = 0
var _gear_t: float = 0.0
var _road_phase: float = 0.0

var _cam_idle_t: float = 999.0
var _orbit_vel: Vector2 = Vector2.ZERO
var _orbit_view: Vector2 = Vector2(0.0, CHASE_PITCH_REST)    # smoothed yaw & pitch actually shown
var _chase_lag: float = 0.0              # camera heading relative to the rig, rad
var _chase_yaw_vel: float = 0.0
var _chase_len: float = CHASE_DIST_M
var _chase_y: float = 0.0
var _chase_y_vel: float = 0.0
var _chase_pitch_cap: float = 1.0        # keeps the lens above the terrain
var _chase_snap: bool = true
var _chase_ball: SphereShape3D
var _chase_query: PhysicsShapeQueryParameters3D
var _susp: Vector2 = Vector2.ZERO        # sprung pitch (+ = nose up, - = nose dive) & roll (+ = left down, - = right down), rad
var _susp_vel: Vector2 = Vector2.ZERO
var _susp_heave_y: float = 0.0           # dynamic sprung vertical heave relative to road plane, m
var _susp_heave_vy: float = 0.0
var _susp_pitch_out: float = 0.0         # bump-stop soft-limited pitch output, rad
var _susp_roll_out: float = 0.0          # bump-stop soft-limited roll output, rad
var _susp_heave_out: float = 0.0         # bump-stop soft-limited heave output, m
var _tank_ride_height_m: float = 0.0     # static ride-height rise as 500-gal tank drains (0 at 500 gal -> +0.025 m at 0 gal)
var _slosh_z: float = 0.0                # longitudinal water surge in [-1, +1] (+ = forward toward pump house)
var _slosh_vz: float = 0.0
var _slosh_x: float = 0.0                # lateral water surge in [-1, +1] (+ = right toward officer side)
var _slosh_vx: float = 0.0
var _slosh_mass_kg: float = 0.0          # active free-surface sloshing water mass, kg
var _a_long: float = 0.0                 # filtered local forward acceleration, m/s^2 (+ = accel fwd, - = brake fwd)
var _a_lat: float = 0.0                  # filtered local +X (right) acceleration, m/s^2 (- = left turn centripetal)
var _front_h_prev: float = NAN           # road-bump vertical curvature & axle-differential pitch/roll excitation
var _rear_h_prev: float = NAN
var _left_h_prev: float = NAN
var _right_h_prev: float = NAN
var _road_vy_filt: float = 0.0
var _front_vy_filt: float = 0.0
var _rear_vy_filt: float = 0.0
var _left_vy_filt: float = 0.0
var _right_vy_filt: float = 0.0
var _road_accel_y: float = 0.0
var _road_pitch_accel: float = 0.0
var _road_roll_accel: float = 0.0
var _cab_feel_pitch: float = 0.0         # heavily damped 1P Bostrom air-ride seat feel
var _cab_feel_roll: float = 0.0
var _cab_feel_heave: float = 0.0
var _tank_gal_manual_override: bool = false
var _pump_panel_ref: Node = null
var _compartments_ref: Node = null
var _wheel_nodes: Array[Node3D] = [null, null, null, null]
var _brake_pressure: float = 0.0         # 0..1, lags the pedal like real brake chambers filling
var _diesel_phase: float = 0.0
var _synth_horn_held: bool = false

# Touch driving (MobileTouchControls finds this node through group "touch_rig")
var touch_mode: bool = false             # read-only for other systems: use set_touch_mode()
var _touch_throttle: float = 0.0
var _touch_brake: float = 0.0
var _touch_steer: float = 0.0

var _backup_mat: ShaderMaterial
var _guide_strength: float = 0.0
var _brake_lamps: Array[MeshInstance3D] = []
var _reverse_lamps: Array[MeshInstance3D] = []
var _turn_lamps_l: Array[MeshInstance3D] = []    # rear lamp + dash arrow
var _turn_lamps_r: Array[MeshInstance3D] = []
var _signal_manual: int = 0
var _signal_turn_seen: bool = false
var _signal_hold_t: float = 0.0
var _signal_phase: float = 0.0

# Collision response, driven by VehicleCrashPhysics. All zero in normal driving.
var crash_physics: VehicleCrashPhysics
var _impact_lateral: float = 0.0      # m/s, + = right
var _impact_yaw_vel: float = 0.0      # rad/s
var _jolt: Vector2 = Vector2.ZERO     # suspension pitch & roll, rad
var _jolt_vel: Vector2 = Vector2.ZERO

# Fire damage state. Read get_fire_damage_state(); change it only through apply_fire_damage(), apply_water_cooling()
# and repair_fire_damage().
var fire_damage_pct: float = 0.0
var hull_temp_c: float = HULL_AMBIENT_C
var tires_blown: Array[bool] = [false, false, false, false]      # FL, FR, RL, RR
var cab_overheat_alarm: bool = false
var drivetrain_disabled: bool = false
var apparatus_on_fire: bool = false
var _fire_intensity: float = 0.0
var _fire_age: float = 0.0
var _heat_from: Vector3 = Vector3.INF           # latest heat source, rig space. INF = unknown
var _exposed_t: float = 0.0                     # > 0 while something is heating the rig
var _wet_t: float = 0.0                         # > 0 while water is landing on it
var _pop_cool: float = 0.0
var _tire_drop: PackedFloat32Array = [0.0, 0.0, 0.0, 0.0]        # m each corner has come down
var _tire_drop_vel: PackedFloat32Array = [0.0, 0.0, 0.0, 0.0]
var _sag: Vector3 = Vector3.ZERO                # pitch, roll (rad) & heave (m) of the body on its flat tires
var _sag_live: bool = false
var _flap_phase: float = 0.0
var _wheel_rest_y: Dictionary = {}              # Steer_* node of Engine9Compartments -> its height on a sound tire
var _scorch_mat: StandardMaterial3D
var _scorched: Array[GeometryInstance3D] = []
var _fx: Dictionary = {}                        # emitters, light & sound players, all below _fx_root
var _fx_root: Node3D
var _buzz_t: float = 0.0
var _hiss_cool: float = 0.0
var _dash_forced: bool = false
var _baked: Dictionary = {}                     # sounds & scorch images, made on a worker thread at the first real heat
var _bake_task: int = -1

# Crash damage state. Change it only through apply_crash_damage() and repair_apparatus().
var crash_damage: float = 0.0                   # 0 sound .. 100 totaled
var _crash_window_t: float = 0.0
var _crash_window_pct: float = 0.0
var _crash_shake: float = 0.0
var _crash_tires: Array[bool] = [false, false, false, false]     # blown by a crash and not by heat
var _crash_ignite_t: float = -1.0               # counts down to the engine-bay fire
var _lamp_dead: Array[bool] = [false, false]    # headlights, left & right
var _scuff_cool: float = 0.0
var _knock_t: float = 0.0
var _crash_hiss_t: float = 0.0
var _dents: Array[Dictionary] = []              # {"at", "dir", "depth", "radius"} in visual_pivot space
var _dent_parts: Array[Dictionary] = []         # {"mi", "sound" mesh, "bent" mesh, "xf", "arrays", "mats"}
var _dent_task: int = -1
var _dent_out: Array = []                       # written by the worker: per part, per surface [vertices, normals]
var _dent_again: bool = false
var _scuffs: Array[Decal] = []
var _scuff_tex: GradientTexture2D
var _cracks: Array[MeshInstance3D] = []
var _crack_mat: StandardMaterial3D
var _relief_layer: CanvasLayer
var _contacts_done: Dictionary = {}             # slide collisions of this tick that no longer stand in the way


func _ready() -> void:
	name = "Engine9_Drivable"
	add_to_group(&"touch_rig")
	# Layer 3 (bit 4 = Vehicles); Mask Layer 2 (Buildings/Walls/Bay Doors) | Layer 3 (Other Vehicles/Buses!) | Layer 5 (Poles/Trees/Hydrants!)
	collision_layer = 4
	collision_mask = 2 | 4 | 16
	safe_margin = 0.03
	floor_max_angle = deg_to_rad(52.0)   # curbs, aprons & gentle slopes are ground, never walls
	floor_block_on_wall = false
	floor_stop_on_slope = false
	floor_snap_length = 0.0              # ride height comes from the terrain springs ...
	axis_lock_linear_y = true            # ... and only from them: a sloped contact must not lift the hull against them
	max_slides = 6

	# Hull with bevelled bumper corners that deflect off piers, and a belly high enough to pass over curbs
	var col := CollisionShape3D.new()
	col.name = "Hull"
	col.shape = _make_hull_shape()
	add_child(col)

	visual_pivot = Node3D.new()
	visual_pivot.name = "VisualPivot"
	add_child(visual_pivot)

	# 1. REAL 19,290-TRI PIERCE FIRE ENGINE EXTERIOR (Layer 2 = Visible in 3P Chase, On-Foot & Live Mirrors!)
	var ext_sc := load("res://assets_v4/engine9_exterior_pierce.glb") as PackedScene
	if ext_sc:
		exterior_pierce = ext_sc.instantiate() as Node3D
		exterior_pierce.name = "Pierce_Exterior_20K"
		# Exact real US Pierce Fire Engine proportions: 2.58m wide x 3.08m tall x 9.40m long, tires at Y=0.000!
		exterior_pierce.scale = Vector3(2.58 / 3.91, 3.08 / 4.10, 1.0)
		visual_pivot.add_child(exterior_pierce)
		_set_visual_layers(exterior_pierce, 2)

	# 2. DEDICATED AAA HOLLOW LEATHER/GAUGE/MDT COCKPIT INTERIOR (Layer 4 = Visible ONLY in Driver Seat 1P!)
	var cab_sc := load("res://assets_v4/engine9_cockpit_aaa.glb") as PackedScene
	if cab_sc:
		cockpit_aaa = cab_sc.instantiate() as Node3D
		cockpit_aaa.name = "Engine9_AAA_Cockpit"
		visual_pivot.add_child(cockpit_aaa)
		_set_visual_layers(cockpit_aaa, 4)

	# 3. SMOOTH ROTATING LEATHER STEERING WHEEL (Layer 4 = Visible in Driver Seat 1P; lowered slightly so gauges stay 100% clear!)
	var sw_pivot := Node3D.new()
	sw_pivot.position = Vector3(-0.62, 1.615, -3.72)
	sw_pivot.rotation_degrees = Vector3(26.0, 0.0, 0.0)
	visual_pivot.add_child(sw_pivot)
	steering_wheel_node = Node3D.new()
	sw_pivot.add_child(steering_wheel_node)
	var sw_sc := load("res://assets/engine9_steering_wheel.glb") as PackedScene
	if sw_sc:
		var sw_i := sw_sc.instantiate() as Node3D
		steering_wheel_node.add_child(sw_i)
		_set_visual_layers(sw_i, 4)

	_build_cameras()
	_build_live_mirrors()
	_build_lights()
	_build_driver_cab_wipers_and_digital_dash()
	_build_signal_lamps()

	siren_audio = SirenAudioSynthesizer.new()
	add_child(siren_audio)


func _make_hull_shape() -> ConvexPolygonShape3D:
	var pts := PackedVector3Array()
	for y: float in [0.40, 2.85]:
		for side: float in [-1.0, 1.0]:
			pts.append(Vector3(side * (HULL_HALF_WID - 0.42), y, -HULL_HALF_LEN))
			pts.append(Vector3(side * HULL_HALF_WID, y, -HULL_HALF_LEN + 0.60))
			pts.append(Vector3(side * HULL_HALF_WID, y, HULL_HALF_LEN - 0.35))
			pts.append(Vector3(side * (HULL_HALF_WID - 0.25), y, HULL_HALF_LEN))
	var hull := ConvexPolygonShape3D.new()
	hull.points = pts
	return hull


func _build_driver_cab_wipers_and_digital_dash() -> void:
	## Driver-Seat Simulator Details (Layer 4 = visible ONLY in 1st-Person Driver Cab!):
	##   1. Dual Animated Windshield Wipers (sweep automatically in PNW Rain!)
	##   2. Live 3D Illuminated Digital Speedometer / Gear / Air-Brake PSI Readout on Dash!
	var wmat := StandardMaterial3D.new()
	wmat.albedo_color = Color(0.08, 0.09, 0.10)
	wmat.roughness = 0.35
	for i in range(2):
		var pivot := Node3D.new()
		pivot.position = Vector3(-0.62 if i == 0 else 0.56, 1.54, -4.34)
		pivot.rotation.z = WIPER_PARK_RAD
		visual_pivot.add_child(pivot)
		var arm := MeshInstance3D.new()
		var bm := BoxMesh.new(); bm.size = Vector3(0.025, 0.52, 0.02)
		arm.mesh = bm; arm.position = Vector3(0.0, 0.25, 0.0)
		arm.layers = 4; arm.material_override = wmat
		arm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pivot.add_child(arm)
		var blade := MeshInstance3D.new()
		var blm := BoxMesh.new(); blm.size = Vector3(0.032, 0.44, 0.026)
		blade.mesh = blm; blade.position = Vector3(0.0, 0.46, 0.0)
		blade.layers = 4; blade.material_override = wmat
		blade.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pivot.add_child(blade)
		if i == 0: _wiper_l = pivot
		else: _wiper_r = pivot
	_build_windshield_rain_glass()

	# Crisp live 3D digital dash cluster readout above speedometer!
	_dash_digital_lbl = Label3D.new()
	_dash_digital_lbl.text = "00 MPH  |  N  |  120 PSI"
	_dash_digital_lbl.pixel_size = 0.0018
	_dash_digital_lbl.font_size = 24
	_dash_digital_lbl.modulate = DASH_EMERALD
	_dash_digital_lbl.outline_modulate = Color(0.02, 0.04, 0.05)
	_dash_digital_lbl.outline_size = 4
	_dash_digital_lbl.layers = 4
	_dash_digital_lbl.position = Vector3(-0.62, 1.78, -3.93)
	_dash_digital_lbl.rotation_degrees = Vector3(-16.0, 0.0, 0.0)
	visual_pivot.add_child(_dash_digital_lbl)


func _build_signal_lamps() -> void:
	## Glow faces just proud of the livery kit's rear lens stack (red / amber / clear at |x| 0.90), hidden while off,
	## and two dash arrows either side of the gauge binnacle.
	for side in [-1.0, 1.0]:
		var turn_lamps := _turn_lamps_l if side < 0.0 else _turn_lamps_r
		_brake_lamps.append(_make_rear_lamp(Vector3(side * 0.90, 1.52, 4.753), Color(1.0, 0.05, 0.03)))
		turn_lamps.append(_make_rear_lamp(Vector3(side * 0.90, 1.34, 4.753), Color(1.0, 0.50, 0.04)))
		_reverse_lamps.append(_make_rear_lamp(Vector3(side * 0.90, 1.16, 4.753), Color(0.92, 0.96, 1.0)))

		var tri := PrismMesh.new()
		tri.size = Vector3(0.030, 0.026, 0.003)
		var arrow := _make_lamp(tri, Vector3(-0.62 + side * 0.33, 1.785, -3.93), Color(0.16, 1.0, 0.34), 2.2, 4)
		arrow.rotation_degrees = Vector3(-16.0, 0.0, -90.0 * side)
		turn_lamps.append(arrow)


func _make_rear_lamp(pos: Vector3, color: Color) -> MeshInstance3D:
	var face := QuadMesh.new()
	face.size = Vector2(0.148, 0.108)
	return _make_lamp(face, pos, color, 3.6, 2)


func _make_lamp(mesh: Mesh, pos: Vector3, color: Color, energy: float, layer_mask: int) -> MeshInstance3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color.darkened(0.5)
	mat.roughness = 0.4
	mat.emission_enabled = true
	mat.emission = color
	mat.emission_energy_multiplier = energy
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.position = pos
	mi.layers = layer_mask
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	visual_pivot.add_child(mi)
	return mi


func _build_windshield_rain_glass() -> void:
	## Two rain-glass panes just outside the wiper blades (Layer 4 = 1P cab only). They fill the split openings
	## between center mullion (|x| 0.028), A-pillars (|x| 1.14), dash top (y 1.60) and brow (y 2.53).
	var sh := load("res://shaders/windshield_rain_aaa.gdshader") as Shader
	if sh == null:
		return
	var pane_size := Vector2(1.10, 0.94)
	for i in range(2):
		var side := -1.0 if i == 0 else 1.0
		var pane_pos := Vector3(side * 0.584, 2.065, -4.362)
		var wiper := _wiper_l if i == 0 else _wiper_r
		var mat := ShaderMaterial.new()
		mat.shader = sh
		mat.set_shader_parameter("wiper_side", side)
		mat.set_shader_parameter("pane_size", pane_size)
		mat.set_shader_parameter("wiper_sweep", WIPER_SWEEP_RAD)
		mat.set_shader_parameter("blade_reach", Vector2(0.24, 0.68))
		mat.set_shader_parameter("wiper_pivot_uv", Vector2(
			0.5 + (wiper.position.x - pane_pos.x) / pane_size.x,
			0.5 - (wiper.position.y - pane_pos.y) / pane_size.y))
		var qm := QuadMesh.new()
		qm.size = pane_size
		var pane := MeshInstance3D.new()
		pane.name = "Windshield_Rain_L" if i == 0 else "Windshield_Rain_R"
		pane.mesh = qm
		pane.position = pane_pos
		pane.layers = 4
		pane.material_override = mat
		pane.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pane.visible = false
		visual_pivot.add_child(pane)
		_windshield_panes.append(pane)
		_windshield_mats.append(mat)


func _update_windshield_rain(delta: float, wiper_rate: float) -> void:
	var target := clampf(weather_ctrl.rain_intensity, 0.0, 1.0) if weather_ctrl else 0.0
	_windshield_rain = move_toward(_windshield_rain, target, delta * 0.6)
	_windshield_time = fmod(_windshield_time + delta, 3600.0)
	# Hidden when dry or outside the cab, which also skips the shader's screen-texture copy.
	var show_glass := _windshield_rain >= 0.04 and is_driven and is_first_person
	for i in range(_windshield_panes.size()):
		_windshield_panes[i].visible = show_glass
		if not show_glass:
			continue
		var mat := _windshield_mats[i]
		mat.set_shader_parameter("rain_intensity", _windshield_rain)
		mat.set_shader_parameter("wiper_angle", (_wiper_l if i == 0 else _wiper_r).rotation.z)
		mat.set_shader_parameter("time_elapsed", _windshield_time)
		mat.set_shader_parameter("wiper_phase", fmod(_wiper_t, TAU))
		mat.set_shader_parameter("wiper_run_time", _wiper_run_time)
		mat.set_shader_parameter("wiper_idle_time", _wiper_idle_time)
		if wiper_rate > 0.0:
			mat.set_shader_parameter("wiper_rate", wiper_rate)


func _set_visual_layers(node: Node, mask: int) -> void:
	if node is VisualInstance3D:
		(node as VisualInstance3D).layers = mask
	if mask == 4 and node is GeometryInstance3D:
		(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for c in node.get_children():
		_set_visual_layers(c, mask)


func _build_cameras() -> void:
	# Driver Seat 1st-Person Camera: Sees Layer 1 (World) + Layer 4 (AAA Hollow Cockpit & Mirrors),
	# EXCLUDES Layer 2 (Exterior opaque Pierce shell) so windshield & side windows are 100% CRYSTAL CLEAR!
	cab_cam_pivot = Node3D.new()
	cab_cam_pivot.position = Vector3(-0.62, 2.06, -3.26)
	visual_pivot.add_child(cab_cam_pivot)

	cab_camera = Camera3D.new()
	cab_camera.name = "Engine9_CabCamera_1P"
	cab_camera.cull_mask = 1 | 4 | 8
	cab_camera.fov = 76.0
	cab_camera.near = 0.08
	cab_camera.far = 5500.0
	cab_cam_pivot.add_child(cab_camera)

	# 3rd-Person Chase Camera: Sees Layer 1 (World) + Layer 2 (Real Pierce Exterior!) + Layer 8 (Outer FMA Skyline!)
	chase_yaw_pivot = Node3D.new()
	chase_yaw_pivot.position = Vector3(0.0, CHASE_HEIGHT_M, 0.0)
	add_child(chase_yaw_pivot)

	chase_spring = SpringArm3D.new()
	chase_spring.spring_length = CHASE_DIST_M
	chase_spring.collision_mask = 2 | 16   # Pulls cleanly clear of Station 9 brick walls & street poles!
	chase_spring.margin = 0.05             # clearance itself comes from _update_chase_rig()
	chase_spring.add_excluded_object(get_rid())
	chase_yaw_pivot.add_child(chase_spring)

	chase_camera = Camera3D.new()
	chase_camera.name = "Engine9_ChaseCamera_3P"
	chase_camera.cull_mask = 1 | 2 | 8
	chase_camera.fov = CHASE_FOV_IDLE
	chase_camera.near = 0.18
	chase_camera.far = 6000.0
	chase_spring.add_child(chase_camera)

	_chase_ball = SphereShape3D.new()
	_chase_query = PhysicsShapeQueryParameters3D.new()
	_chase_query.shape = _chase_ball
	_chase_query.collision_mask = chase_spring.collision_mask
	_chase_query.exclude = [get_rid()]


func _make_mirror_shader(tex: Texture2D, flip_x: bool = true) -> ShaderMaterial:
	var sh := Shader.new()
	sh.code = """
shader_type spatial;
render_mode unshaded, cull_disabled;
uniform sampler2D mirror_tex : source_color, filter_linear;
uniform bool flip_x = true;
uniform vec3 tint : source_color = vec3(0.95, 0.98, 1.0);

// Backup guides: each pixel is projected onto flat ground behind the rig, so the bars sit at true distances.
uniform float guide_strength = 0.0;
uniform float guide_curve = 0.0;                       // tan(steer) / wheelbase, + = left
uniform vec4 guide_cam = vec4(2.72, 0.2793, 0.9325, 1.6); // height m, down-tilt rad, tan(fov / 2), aspect
uniform float guide_cam_z = 4.65;                      // metres behind the rig's turning origin

float guide_bar(float ndc_y, float dist) {
	float q = dist / guide_cam.x;
	float s = sin(guide_cam.y);
	float c = cos(guide_cam.y);
	float bar_y = (q * s - c) / (s + q * c) / guide_cam.z;
	return 1.0 - smoothstep(0.018, 0.034, abs(ndc_y - bar_y));
}

vec3 apply_guides(vec3 col, vec2 uv) {
	vec2 ndc = vec2(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0);
	float s = sin(guide_cam.y);
	float c = cos(guide_cam.y);
	float y = ndc.y * guide_cam.z;
	float denom = s - y * c;
	if (denom < 0.05) { return col; }
	float k = guide_cam.x / denom;
	float dist = k * (y * s + c);
	float reach = guide_cam_z + dist;
	// The camera looks aft, so image right is the rig's left (-X).
	float lat = -ndc.x * guide_cam.z * guide_cam.w * k
			+ guide_curve * 0.5 * (reach * reach - guide_cam_z * guide_cam_z);
	float line_w = 0.016 * guide_cam.z * guide_cam.w * k;
	float rail = (1.0 - smoothstep(line_w, line_w * 1.7, abs(abs(lat) - 1.35))) * step(dist, 6.0);
	float bars = max(guide_bar(ndc.y, 2.0), max(guide_bar(ndc.y, 3.5), guide_bar(ndc.y, 6.0)));
	bars *= step(abs(lat), 1.35 + line_w);
	vec3 zone = dist < 2.4 ? vec3(1.0, 0.10, 0.06) * (0.80 + 0.20 * sin(TIME * 7.0))
			: (dist < 4.0 ? vec3(1.0, 0.78, 0.08) : vec3(0.12, 0.95, 0.30));
	return mix(col, zone, max(rail, bars) * guide_strength * 0.80);
}

void fragment() {
	vec2 uv = UV;
	if (flip_x) { uv.x = 1.0 - uv.x; }
	vec3 col = texture(mirror_tex, uv).rgb * tint;
	if (guide_strength > 0.001) { col = apply_guides(col, UV); }
	float edge = min(min(UV.x, 1.0 - UV.x), min(UV.y, 1.0 - UV.y));
	float frame = smoothstep(0.0, 0.035, edge);
	ALBEDO = mix(vec3(0.14, 0.16, 0.18), col, frame);
}
"""
	var sm := ShaderMaterial.new()
	sm.shader = sh
	sm.set_shader_parameter("mirror_tex", tex)
	sm.set_shader_parameter("flip_x", flip_x)
	return sm


func _create_mirror_unit(
	unit_name: String, quad_pos: Vector3, quad_rot_deg: Vector3, quad_size: Vector2,
	cam_mount_pos: Vector3, cam_mount_rot_deg: Vector3, vp_res: Vector2i, cam_fov: float, flip_x: bool
) -> Array:
	var vp := SubViewport.new()
	vp.name = unit_name + "_SubViewport"
	vp.size = vp_res
	vp.own_world_3d = false
	vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
	vp.msaa_3d = Viewport.MSAA_DISABLED
	vp.positional_shadow_atlas_size = 0   # Fast crisp mirrors!
	add_child(vp)

	# Mirror Camera sees Layer 1 (World) + Layer 2 (Real Pierce Exterior Flank!), clipped to 120m for high FPS!
	var mcam := Camera3D.new()
	mcam.name = unit_name + "_Cam"
	mcam.cull_mask = 1 | 2
	mcam.fov = cam_fov
	mcam.near = 0.25
	mcam.far = 120.0
	mcam.current = true
	vp.add_child(mcam)

	var mount := Node3D.new()
	mount.position = cam_mount_pos
	mount.rotation_degrees = cam_mount_rot_deg
	visual_pivot.add_child(mount)

	var qm := QuadMesh.new()
	qm.size = quad_size
	var mi := MeshInstance3D.new()
	mi.name = unit_name + "_Glass"
	mi.mesh = qm
	mi.layers = 4   # Visible in Driver Seat 1P Cockpit!
	mi.position = quad_pos
	mi.rotation_degrees = quad_rot_deg
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.material_override = _make_mirror_shader(vp.get_texture(), flip_x)
	visual_pivot.add_child(mi)

	return [vp, mcam, mount]


func _build_live_mirrors() -> void:
	# Skip 3 extra SubViewport render passes on WebGL2 / iOS Safari to stay inside browser GPU & RAM budget
	if OS.has_feature("web"):
		return
	var lm := _create_mirror_unit(
		"LeftWestCoastMirror",
		Vector3(-1.472, 2.06, -3.932), Vector3(0.0, 18.0, 0.0), Vector2(0.22, 0.45),
		Vector3(-1.58, 2.06, -3.86),   Vector3(-4.0, 173.0, 0.0),
		Vector2i(320, 512), 52.0, true
	)
	left_mirror_vp = lm[0]; left_mirror_cam = lm[1]; left_mirror_mount = lm[2]

	var rm := _create_mirror_unit(
		"RightWestCoastMirror",
		Vector3( 1.468, 2.06, -3.928), Vector3(0.0, -28.0, 0.0), Vector2(0.22, 0.45),
		Vector3( 1.58, 2.06, -3.86),   Vector3(-4.0, -173.0, 0.0),
		Vector2i(320, 512), 52.0, true
	)
	right_mirror_vp = rm[0]; right_mirror_cam = rm[1]; right_mirror_mount = rm[2]

	var bm := _create_mirror_unit(
		"OverheadBackupMonitor",
		Vector3(0.0, 2.48, -4.148), Vector3(-10.0, 0.0, 0.0), Vector2(0.25, 0.14),
		Vector3(0.0, 2.72,  4.65),  Vector3(-16.0, 180.0, 0.0),
		Vector2i(256, 160), 86.0, false
	)
	backup_vp = bm[0]; backup_cam = bm[1]; backup_mount = bm[2]
	var bm_glass := visual_pivot.get_node_or_null("OverheadBackupMonitor_Glass") as MeshInstance3D
	if bm_glass and bm_glass.material_override is ShaderMaterial:
		_backup_mat = bm_glass.material_override as ShaderMaterial
		_backup_mat.set_shader_parameter("tint", Vector3(0.66, 0.70, 0.74))
		_backup_mat.set_shader_parameter("guide_cam", Vector4(
			backup_mount.position.y, -backup_mount.rotation.x,
			tan(deg_to_rad(backup_cam.fov) * 0.5), float(backup_vp.size.x) / float(backup_vp.size.y)))
		_backup_mat.set_shader_parameter("guide_cam_z", backup_mount.position.z)


func _build_lights() -> void:
	headlight_l = SpotLight3D.new()
	headlight_l.position = Vector3(-0.96, 1.15, -4.62)
	headlight_l.rotation_degrees = Vector3(-5.5, 0.0, 0.0)
	headlight_l.light_color = Color(0.96, 0.98, 1.0)
	headlight_l.light_energy = 2.0
	headlight_l.spot_range = 75.0
	headlight_l.spot_angle = 36.0
	headlight_l.shadow_enabled = false
	visual_pivot.add_child(headlight_l)

	headlight_r = headlight_l.duplicate() as SpotLight3D
	headlight_r.position = Vector3(0.96, 1.15, -4.62)
	visual_pivot.add_child(headlight_r)

	strobe_light_l = OmniLight3D.new()
	strobe_light_l.position = Vector3(-0.85, 3.25, -4.05)
	strobe_light_l.light_color = Color(1.0, 0.18, 0.12)
	strobe_light_l.light_energy = 3.2
	strobe_light_l.omni_range = 15.0
	strobe_light_l.omni_attenuation = 1.8
	strobe_light_l.light_volumetric_fog_energy = 1.4
	strobe_light_l.light_cull_mask = 0xFFFFFFFB   # Exclude Layer 4 (1P Cab interior) so strobes never wash cab pink!
	visual_pivot.add_child(strobe_light_l)

	strobe_light_r = OmniLight3D.new()
	strobe_light_r.position = Vector3(0.85, 3.25, -4.05)
	strobe_light_r.light_color = Color(1.0, 0.95, 0.95)
	strobe_light_r.light_energy = 2.8
	strobe_light_r.omni_range = 14.0
	strobe_light_r.omni_attenuation = 1.8
	strobe_light_r.light_volumetric_fog_energy = 1.2
	strobe_light_r.light_cull_mask = 0xFFFFFFFB
	visual_pivot.add_child(strobe_light_r)

	strobe_light_rear = OmniLight3D.new()
	strobe_light_rear.position = Vector3(0.0, 3.10, 4.65)
	strobe_light_rear.light_color = Color(1.0, 0.18, 0.12)
	strobe_light_rear.light_energy = 2.2
	strobe_light_rear.omni_range = 14.0
	strobe_light_rear.omni_attenuation = 1.8
	strobe_light_rear.light_volumetric_fog_energy = 1.1
	strobe_light_rear.light_cull_mask = 0xFFFFFFFB
	visual_pivot.add_child(strobe_light_rear)

	cab_dome_light = OmniLight3D.new()
	cab_dome_light.position = Vector3(0.0, 2.45, -3.45)
	cab_dome_light.light_color = Color(1.0, 0.88, 0.76)
	cab_dome_light.light_energy = 0.0
	cab_dome_light.omni_range = 3.2
	visual_pivot.add_child(cab_dome_light)


func set_driven(active: bool) -> void:
	is_driven = active
	set_touch_driving_input(0.0, 0.0, 0.0)
	if active:
		update_active_camera()
	else:
		cab_camera.current = false
		chase_camera.current = false
		trigger_air_horn(false)
		siren_audio.air_horn_active = false
		_disable_all_mirrors()


func set_pump_engaged(engaged: bool) -> void:
	## Pump-shift interlock. Engaging locks the wheels (a rolling rig is braked to a stop first) and disconnects the
	## road throttle. Releasing leaves the parking brake set until the driver next applies throttle.
	if engaged == pump_engaged:
		return
	pump_engaged = engaged
	_update_dash_override()
	if engaged and absf(speed_mps) < 0.05:
		_set_parking_brake(true)
	_refresh_dash_readout()


func _update_dash_override() -> void:
	## Engine9CabUpgrade hides the dash label in favour of its gauges, which have no pump or overheat telltale.
	var want := pump_engaged or cab_overheat_alarm or drivetrain_disabled
	if _dash_digital_lbl == null or want == _dash_forced:
		return
	_dash_forced = want
	if want:
		_dash_lbl_prev_visible = _dash_digital_lbl.visible
		_dash_digital_lbl.visible = true
	else:
		_dash_digital_lbl.visible = _dash_lbl_prev_visible


func _set_parking_brake(active: bool) -> void:
	if active == parking_brake:
		return
	parking_brake = active
	if active and audio_mgr:
		audio_mgr.play_air_brake_release()


func cycle_wiper_mode() -> String:
	wiper_mode = (wiper_mode + 1) % WIPER_LABELS.size()
	return get_wiper_label()


func get_wiper_label() -> String:
	return WIPER_LABELS[clampi(wiper_mode, 0, WIPER_LABELS.size() - 1)]


func trigger_air_horn(active: bool) -> void:
	## Press / release for UI buttons. Falls back to the siren synth's own horn, which the J key also drives.
	_synth_horn_held = false
	if audio_mgr and audio_mgr.has_method("play_air_horn"):
		audio_mgr.call("play_air_horn", active)
	elif siren_audio and siren_audio.has_method("set_horn"):
		siren_audio.call("set_horn", active)
	elif siren_audio:
		_synth_horn_held = active
		siren_audio.air_horn_active = active


func set_turn_signal(direction: int) -> void:
	## -1 left, +1 right, 0 cancel. Self-cancels once the turn is finished.
	_signal_manual = signi(direction)
	_signal_turn_seen = false


func _disable_all_mirrors() -> void:
	if left_mirror_vp: left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
	if right_mirror_vp: right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
	if backup_vp: backup_vp.render_target_update_mode = SubViewport.UPDATE_DISABLED


func force_refresh_all_mirrors() -> void:
	## Called right before automated screenshots so every mirror frame is fresh!
	if left_mirror_cam and left_mirror_mount: left_mirror_cam.global_transform = left_mirror_mount.global_transform
	if right_mirror_cam and right_mirror_mount: right_mirror_cam.global_transform = right_mirror_mount.global_transform
	if backup_cam and backup_mount: backup_cam.global_transform = backup_mount.global_transform
	if left_mirror_vp: left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	if right_mirror_vp: right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	if backup_vp: backup_vp.render_target_update_mode = SubViewport.UPDATE_ONCE


func toggle_perspective() -> void:
	is_first_person = not is_first_person    # the setter switches cameras


func update_active_camera() -> void:
	if not is_driven or cab_camera == null:
		return
	cab_camera.current = is_first_person
	chase_camera.current = not is_first_person
	if not is_first_person:
		_chase_snap = true
		_disable_all_mirrors()


func get_active_camera() -> Camera3D:
	return cab_camera if is_first_person else chase_camera


func reset_cab_look() -> void:
	cab_look_yaw = 0.0
	cab_look_pitch = -0.02


func reset_to_clear_road() -> void:
	## Instant R-key unstuck: places Engine 9 cleanly on open SE Cesar E Chavez Blvd!
	speed_mps = 0.0
	steer_angle = 0.0
	_air_brake_armed = false
	set_pump_engaged(false)
	_snap_motion_state()
	clear_impact_state()
	repair_apparatus()
	var gx := world_data.chavez_x + 2.2 if world_data else -33.8
	var gy := world_data.sample_height(gx, -4.55) if world_data else 48.68
	global_position = Vector3(gx, gy + 0.04, -4.55)
	rotation = Vector3(0.0, 0.0, 0.0)


func _snap_motion_state() -> void:
	## After a teleport: drop all spring, water-slosh, steering and driveline momentum so nothing swings at the new spot.
	_susp = Vector2.ZERO
	_susp_vel = Vector2.ZERO
	_susp_heave_y = 0.0
	_susp_heave_vy = 0.0
	_susp_pitch_out = 0.0
	_susp_roll_out = 0.0
	_susp_heave_out = 0.0
	_slosh_z = 0.0
	_slosh_vz = 0.0
	_slosh_x = 0.0
	_slosh_vx = 0.0
	_a_long = 0.0
	_a_lat = 0.0
	_front_h_prev = NAN
	_rear_h_prev = NAN
	_left_h_prev = NAN
	_right_h_prev = NAN
	_road_vy_filt = 0.0
	_front_vy_filt = 0.0
	_rear_vy_filt = 0.0
	_left_vy_filt = 0.0
	_right_vy_filt = 0.0
	_road_accel_y = 0.0
	_road_pitch_accel = 0.0
	_road_roll_accel = 0.0
	_cab_feel_pitch = 0.0
	_cab_feel_roll = 0.0
	_cab_feel_heave = 0.0
	_tank_ride_height_m = _compute_static_ride_lift()
	_brake_pressure = 0.0
	_steer_vel = 0.0
	_drive_accel = 0.0
	_gear_dir = 0
	_gear_t = 0.0
	_ground_y_prev = NAN
	_chase_snap = true


func clear_impact_state() -> void:
	_impact_lateral = 0.0
	_impact_yaw_vel = 0.0
	_jolt = Vector2.ZERO
	_jolt_vel = Vector2.ZERO


func get_planar_velocity() -> Vector3:
	var b := global_transform.basis
	var v := -b.z * speed_mps + b.x * _impact_lateral
	return Vector3(v.x, 0.0, v.z)


func apply_crash_impulse(delta_v: Vector3, delta_yaw_vel: float, severity: float) -> void:
	## Momentum the rig gains (or loses) in a collision: world delta-v in m/s and yaw rate in rad/s.
	var b := global_transform.basis
	var along := delta_v.dot(-b.z)
	var side := delta_v.dot(b.x)
	speed_mps = clampf(speed_mps + along, -max_speed_mps, max_speed_mps)
	_last_tick_speed = speed_mps
	_impact_lateral = clampf(_impact_lateral + side, -6.0, 6.0)
	_impact_yaw_vel = clampf(_impact_yaw_vel + delta_yaw_vel, -0.9, 0.9)
	# Nose dives when shoved back; body leans away from a side hit; baffled tank water surges with the impact.
	_jolt_vel.x = clampf(_jolt_vel.x + along * 0.16 + signf(along) * severity * 0.10, -0.55, 0.55)
	_jolt_vel.y = clampf(_jolt_vel.y + side * 0.20, -0.55, 0.55)
	if water_tank_gal > 0.5:
		_slosh_vz = clampf(_slosh_vz - along * 0.42, -4.5, 4.5)
		_slosh_vx = clampf(_slosh_vx - side * 0.52, -4.5, 4.5)
	_susp_heave_vy = clampf(_susp_heave_vy - clampf(severity, 0.0, 1.0) * 0.45, -1.2, 1.2)


func _resolve_contacts(pre_velocity: Vector3) -> bool:
	## Every contact of this tick, not only the squarest. Traffic goes to the crash solver, which applies the momentum exchange
	## itself; poles, posts & yard fixtures that give way are taken down. False = something still stands in the way, and
	## _slide_along_contacts() has to deal with that.
	_contacts_done.clear()
	var broken: Dictionary = {}
	for i in range(get_slide_collision_count()):
		var c := get_slide_collision(i)
		var vehicle := c.get_collider() as AnimatableBody3D
		if vehicle != null:
			if crash_physics != null and crash_physics.report_engine9_impact(vehicle, c.get_position(), -c.get_normal(), pre_velocity):
				_contacts_done[i] = true
		elif _break_through(c, pre_velocity, broken):
			_contacts_done[i] = true
	return _contacts_done.size() == get_slide_collision_count()


static func _is_masonry(yard_name: String) -> bool:
	## Yard fixtures that hold: retaining walls, fire pits and railings bolted to a porch.
	return "wall" in yard_name or "fire_pit" in yard_name or "railing" in yard_name


func _break_through(c: KinematicCollision3D, pre_velocity: Vector3, broken: Dictionary) -> bool:
	## True when the thing touched gives way: its collider is gone before the next tick and the rig carries on with part of its speed.
	## WorldDestructionAndFire's look-ahead takes most props down before the hull gets there; this is for all it does not.
	var body := c.get_collider() as StaticBody3D
	if body == null or (body.collision_layer & 16) == 0:
		return false
	var node := c.get_collider_shape() as CollisionShape3D
	if node == null:
		return false
	if broken.has(node):
		return true
	var wall := Vector3(c.get_normal().x, 0.0, c.get_normal().z).normalized()
	var speed := pre_velocity.length()
	var closing := -pre_velocity.dot(wall)
	var kind := ""
	var kept := 1.0
	if String(body.name).begins_with("YARD_"):
		if closing < YARD_BREAK_MPS or _is_masonry(String(body.name)):
			return false
		kind = "yard"
		kept = YARD_KEPT
	else:
		var cyl := node.shape as CylinderShape3D
		if cyl == null or speed < POST_BREAK_MPS or (cyl.height >= 3.5 and closing < speed * BREAK_MIN_INTO):
			return false
		if crash_physics != null:
			var foot := node.global_position - node.global_transform.basis.y * cyl.height * 0.5
			var res := crash_physics.break_street_prop(foot, pre_velocity, MASS_KG)
			if bool(res["broken"]):
				kind = res["kind"]
				kept = res["kept"]
			elif res["kind"] != "":
				return false                                    # it stands, and the rig is too slow for it
		if kind == "" and (cyl.height < 1.3 or cyl.height >= 3.5):
			return false                                        # a signal mast
	broken[node] = true
	node.set_deferred("disabled", true)
	speed_mps *= kept
	if kept < 1.0:
		apply_crash_damage(speed if kind == "pole" else closing, c.get_position(), wall, BREAKAWAY[kind][1], BREAKAWAY[kind][0])
	return true


func _update_impact_response(delta: float) -> void:
	_impact_lateral = move_toward(_impact_lateral, 0.0, 7.5 * delta)
	_impact_yaw_vel = move_toward(_impact_yaw_vel, 0.0, 1.8 * delta)
	# ~1.8 Hz leaf springs, damped well enough to come back once without rocking
	var jp := spring_step(_jolt.x, _jolt_vel.x, 0.0, 11.3, 0.85, delta)
	var jr := spring_step(_jolt.y, _jolt_vel.y, 0.0, 11.3, 0.85, delta)
	_jolt = Vector2(jp.x, jr.x)
	_jolt_vel = Vector2(jp.y, jr.y)


static func spring_step(x: float, v: float, goal: float, omega: float, zeta: float, dt: float) -> Vector2:
	## One implicit step of a damped spring, returned as (position, velocity). Stable at any frame time.
	var f := 1.0 + 2.0 * dt * zeta * omega
	var hoo := dt * omega * omega
	var inv := 1.0 / (f + dt * hoo)
	return Vector2((f * x + dt * v + dt * hoo * goal) * inv, (v + hoo * (goal - x)) * inv)


func set_tank_water_gallons(gal: float) -> void:
	## Sets live onboard booster tank water volume (0..500 gal) and locks manual override until cleared.
	_tank_gal_manual_override = true
	water_tank_gal = clampf(gal, 0.0, WATER_TANK_CAPACITY_GAL) if is_finite(gal) else WATER_TANK_CAPACITY_GAL


func clear_tank_water_override() -> void:
	## Resumes automatic live tank syncing with PumpPanelController.
	_tank_gal_manual_override = false


func get_tank_water_gallons() -> float:
	return water_tank_gal


func get_total_mass_kg() -> float:
	return M_DRY_KG + clampf(water_tank_gal, 0.0, WATER_TANK_CAPACITY_GAL) * KG_PER_GALLON


func get_suspension_state() -> Dictionary:
	## Read-only telemetry snapshot of the 19.5-ton Pierce Enforcer multi-body suspension & 500-gal baffled water slosh.
	return {
		"pitch_deg": rad_to_deg(_susp_pitch_out + _jolt.x),
		"roll_deg": rad_to_deg(_susp_roll_out + _jolt.y),
		"total_pitch_deg": rad_to_deg(_body_pitch + _jolt.x + _sag.x),
		"total_roll_deg": rad_to_deg(_body_roll + _jolt.y + _sag.y),
		"heave_m": _susp_heave_out,
		"static_ride_lift_m": _tank_ride_height_m,
		"slosh_long": _slosh_z,
		"slosh_lat": _slosh_x,
		"slosh_mass_kg": _slosh_mass_kg,
		"tank_gal": water_tank_gal,
		"total_mass_kg": get_total_mass_kg(),
		"a_long": _a_long,
		"a_lat": _a_lat,
	}


func _sync_live_tank_water() -> void:
	if _tank_gal_manual_override:
		return
	if not is_instance_valid(_pump_panel_ref):
		_pump_panel_ref = null
		var host := get_parent()
		if host != null:
			var pp: Variant = host.get("pump_panel")
			if pp is Node and is_instance_valid(pp):
				_pump_panel_ref = pp as Node
			else:
				_pump_panel_ref = host.get_node_or_null(^"Engine9_PumpPanelController")
	if _pump_panel_ref != null:
		var g: Variant = _pump_panel_ref.get("tank_gal")
		if g is float or g is int:
			water_tank_gal = clampf(float(g), 0.0, WATER_TANK_CAPACITY_GAL)


func _compute_static_ride_lift() -> float:
	var m_water := clampf(water_tank_gal, 0.0, WATER_TANK_CAPACITY_GAL) * KG_PER_GALLON
	return (M_WATER_MAX_KG - m_water) * GRAVITY_MPS2 / K_HEAVE_N_M


func _compute_mass_and_slosh_params() -> PackedFloat64Array:
	## Returns [m_sprung, m_slosh, h_cg, h_slosh, i_pitch, i_roll] for the current tank water level.
	var fill := clampf(water_tank_gal / WATER_TANK_CAPACITY_GAL, 0.0, 1.0)
	var m_water := fill * M_WATER_MAX_KG
	var m_sprung := M_SPRUNG_DRY_KG + m_water
	var h_tank := H_TANK_BASE_M + H_TANK_FILL_GAIN_M * fill
	var h_slosh := h_tank + H_SLOSH_SURFACE_BONUS_M
	# NFPA 1901 baffled tank active free-surface slosh mass: 0 at empty, peaks at partial fill (~55-75%), ~28% ullage surge at 100%
	var m_slosh := 0.0 if fill <= 0.001 else m_water * (0.28 + 0.52 * sin(PI * fill))
	var h_cg := (M_SPRUNG_DRY_KG * H_CG_DRY_M + m_water * h_tank) / m_sprung
	var i_pitch := I_PITCH_DRY + m_water * (Z_TANK_M * Z_TANK_M + 0.56)
	var i_roll := I_ROLL_DRY + m_water * (h_tank * h_tank + 0.16)
	return PackedFloat64Array([m_sprung, m_slosh, h_cg, h_slosh, i_pitch, i_roll])


func compute_suspension_target(accel: float, speed: float, steer: float) -> Vector2:
	## Steady-state pitch (+ = nose up / rear squat, - = nose dive) and roll (+ = leans left, - = leans right)
	## for a longitudinal acceleration in m/s^2 and a turn at the current live booster tank fill level.
	var mp := _compute_mass_and_slosh_params()
	var m_sprung: float = mp[0]
	var m_slosh: float = mp[1]
	var h_cg: float = mp[2]
	var yaw_r := (speed / wheelbase) * tan(steer)
	var a_lat := -speed * yaw_r
	var sz_eq := clampf(accel / (SLOSH_OMEGA_LONG * SLOSH_OMEGA_LONG), -SLOSH_LEN_LONG_M, SLOSH_LEN_LONG_M)
	var sx_eq := clampf(a_lat / (SLOSH_OMEGA_LAT * SLOSH_OMEGA_LAT), -SLOSH_LEN_LAT_M, SLOSH_LEN_LAT_M)
	var tau_p := m_sprung * h_cg * accel + m_slosh * GRAVITY_MPS2 * SLOSH_HYDROSTATIC_LONG * sz_eq
	var k_p := K_PITCH_NM_RAD * (1.16 if tau_p > 0.0 else 1.0)
	var p_lim := SUSP_SQUAT_RAD if tau_p > 0.0 else SUSP_DIVE_RAD
	var pitch := p_lim * tanh((tau_p / k_p) / p_lim)
	var tau_r := m_sprung * h_cg * a_lat + m_slosh * GRAVITY_MPS2 * SLOSH_HYDROSTATIC_LAT * sx_eq
	var k_r := maxf(K_ROLL_NM_RAD - m_sprung * GRAVITY_MPS2 * h_cg, 400000.0)
	var roll := SUSP_ROLL_RAD * tanh((tau_r / k_r) / SUSP_ROLL_RAD)
	return Vector2(pitch, roll)


func _suspension_ode_derivs(
	s: PackedFloat64Array,
	mp: PackedFloat64Array,
	a_long: float,
	a_lat: float,
	a_road_y: float,
	road_pitch_acc: float,
	road_roll_acc: float
) -> PackedFloat64Array:
	## Exact 2x2 coupled Lagrangian equations of motion for (pitch, slosh_z) and (roll, slosh_x) + vertical heave.
	## Coordinate proof (Godot right-handed YXZ, forward = -Z, right/officer = +X, up = +Y):
	##   pitch < 0 -> front bumper (z = -4.66) dips DOWN (nose-dive); pitch > 0 -> rear bumper (z = +4.66) dips DOWN (squat).
	##   roll  < 0 -> officer side (x = +1.22) dips DOWN (outward roll on a left turn); roll > 0 -> driver side (x = -1.22) dips DOWN.
	var pitch: float = s[0]
	var pitch_v: float = s[1]
	var roll: float = s[2]
	var roll_v: float = s[3]
	var heave: float = s[4]
	var heave_v: float = s[5]
	var qz: float = s[6]
	var qvz: float = s[7]
	var qx: float = s[8]
	var qvx: float = s[9]

	var m_sprung: float = mp[0]
	var m_slosh: float = mp[1]
	var h_cg: float = mp[2]
	var h_slosh: float = mp[3]
	var i_pitch: float = mp[4]
	var i_roll: float = mp[5]

	# --- 1. Longitudinal Pitch + Baffled Water Slosh ---
	# Rear overload leafs are ~16% stiffer under squat compression than front TAK-4 IFS under brake nose-dive.
	var k_p := K_PITCH_NM_RAD * (1.16 if pitch > 0.0 else 1.0)
	var p_lim := SUSP_SQUAT_RAD if pitch > 0.0 else SUSP_DIVE_RAD
	var p_bump := maxf(0.0, absf(pitch) / p_lim - 0.72) / 0.28
	var k_p_eff := k_p * (1.0 + 2.4 * p_bump * p_bump)
	var c_p := 2.0 * (ZETA_PITCH + 0.24 * p_bump) * sqrt(k_p_eff * i_pitch)

	var dd_pitch := 0.0
	var dd_qz := 0.0
	if m_slosh > 0.001:
		var sz := qz * SLOSH_LEN_LONG_M
		var svz := qvz * SLOSH_LEN_LONG_M
		var bz := maxf(0.0, absf(qz) - 0.88) / 0.12
		var wz := SLOSH_OMEGA_LONG * (1.0 + 1.8 * bz * bz)
		var zz := SLOSH_ZETA_LONG + 0.30 * bz
		var r_tp := m_sprung * h_cg * a_long - i_pitch * road_pitch_acc - c_p * pitch_v - k_p_eff * pitch \
				- m_slosh * GRAVITY_MPS2 * SLOSH_HYDROSTATIC_LONG * sz
		var r_sz := -a_long - GRAVITY_MPS2 * sin(_terrain_pitch + pitch) - 2.0 * zz * wz * svz - wz * wz * sz
		var d_p := maxf(i_pitch - m_slosh * h_slosh * h_slosh, i_pitch * 0.5)
		dd_pitch = (r_tp + m_slosh * h_slosh * r_sz) / d_p
		dd_qz = (r_sz + h_slosh * dd_pitch) / SLOSH_LEN_LONG_M
	else:
		dd_pitch = (m_sprung * h_cg * a_long - i_pitch * road_pitch_acc - c_p * pitch_v - k_p_eff * pitch) / i_pitch

	# --- 2. Lateral Roll + Baffled Water Slosh ---
	var k_r_base := maxf(K_ROLL_NM_RAD - m_sprung * GRAVITY_MPS2 * h_cg, 400000.0)
	var r_bump := maxf(0.0, absf(roll) / SUSP_ROLL_RAD - 0.72) / 0.28
	var k_r_eff := k_r_base * (1.0 + 2.6 * r_bump * r_bump)
	var c_r := 2.0 * (ZETA_ROLL + 0.26 * r_bump) * sqrt(k_r_eff * i_roll)

	var dd_roll := 0.0
	var dd_qx := 0.0
	if m_slosh > 0.001:
		var sx := qx * SLOSH_LEN_LAT_M
		var svx := qvx * SLOSH_LEN_LAT_M
		var bx := maxf(0.0, absf(qx) - 0.88) / 0.12
		var wx := SLOSH_OMEGA_LAT * (1.0 + 1.8 * bx * bx)
		var zx := SLOSH_ZETA_LAT + 0.30 * bx
		var r_tr := m_sprung * h_cg * a_lat - i_roll * road_roll_acc - c_r * roll_v - k_r_eff * roll \
				- m_slosh * GRAVITY_MPS2 * SLOSH_HYDROSTATIC_LAT * sx
		var r_sx := -a_lat - GRAVITY_MPS2 * sin(_terrain_roll + roll) - 2.0 * zx * wx * svx - wx * wx * sx
		var d_r := maxf(i_roll - m_slosh * h_slosh * h_slosh, i_roll * 0.5)
		dd_roll = (r_tr + m_slosh * h_slosh * r_sx) / d_r
		dd_qx = (r_sx + h_slosh * dd_roll) / SLOSH_LEN_LAT_M
	else:
		dd_roll = (m_sprung * h_cg * a_lat - i_roll * road_roll_acc - c_r * roll_v - k_r_eff * roll) / i_roll

	# --- 3. Vertical Sprung Heave (road curvature + subtle braking/launch jacking) ---
	var h_bump := maxf(0.0, absf(heave) / SUSP_HEAVE_MAX_M - 0.70) / 0.30
	var k_h_eff := K_HEAVE_N_M * (1.0 + 2.5 * h_bump * h_bump)
	var c_h := 2.0 * (ZETA_HEAVE + 0.22 * h_bump) * sqrt(k_h_eff * m_sprung)
	var f_heave := -m_sprung * clampf(a_road_y, -12.0, 12.0) - absf(a_long) * m_sprung * 0.035 - c_h * heave_v - k_h_eff * heave
	var dd_heave := f_heave / m_sprung

	return PackedFloat64Array([pitch_v, dd_pitch, roll_v, dd_roll, heave_v, dd_heave, qvz, dd_qz, qvx, dd_qx])


func _update_suspension(delta: float, a_long_raw: float, a_lat_raw: float = 0.0) -> void:
	var dt := clampf(delta, 0.0, 0.05)
	if dt <= 0.0:
		return

	# Short tire/driveline compliance filter eliminates single-tick quantization spikes at v ~ 0
	var al_clamped := clampf(a_long_raw, -12.0, 9.0) if is_finite(a_long_raw) else 0.0
	var ay_clamped := clampf(a_lat_raw, -10.0, 10.0) if is_finite(a_lat_raw) else 0.0
	_a_long = lerpf(_a_long, al_clamped, 1.0 - exp(-dt / 0.030))
	_a_lat = lerpf(_a_lat, ay_clamped, 1.0 - exp(-dt / 0.035))
	if absf(al_clamped) < 1e-5 and absf(_a_long) < 0.002:
		_a_long = 0.0
	if absf(ay_clamped) < 1e-5 and absf(_a_lat) < 0.002:
		_a_lat = 0.0

	# Static ride-height rise (~2.5 cm) as 500-gallon tank empties
	var target_lift := _compute_static_ride_lift()
	_tank_ride_height_m = lerpf(_tank_ride_height_m, target_lift, 1.0 - exp(-dt / 0.25))
	if absf(_tank_ride_height_m - target_lift) < 0.00005:
		_tank_ride_height_m = target_lift

	var mp := _compute_mass_and_slosh_params()
	var m_slosh: float = mp[1]
	_slosh_mass_kg = m_slosh
	if m_slosh <= 0.001:
		_slosh_z = 0.0
		_slosh_vz = 0.0
		_slosh_x = 0.0
		_slosh_vx = 0.0

	# Sub-stepped RK2 midpoint integration: zero artificial numerical damping & unconditionally smooth up to 50 ms hitches
	var n_sub := 2 if dt <= 0.025 else 4
	var h := dt / float(n_sub)
	var s := PackedFloat64Array([
		_susp.x, _susp_vel.x, _susp.y, _susp_vel.y,
		_susp_heave_y, _susp_heave_vy, _slosh_z, _slosh_vz, _slosh_x, _slosh_vx
	])
	var s_mid := PackedFloat64Array()
	s_mid.resize(10)
	for _sub in range(n_sub):
		var k1 := _suspension_ode_derivs(s, mp, _a_long, _a_lat, _road_accel_y, _road_pitch_accel, _road_roll_accel)
		for i in range(10):
			s_mid[i] = s[i] + 0.5 * h * k1[i]
		var k2 := _suspension_ode_derivs(s_mid, mp, _a_long, _a_lat, _road_accel_y, _road_pitch_accel, _road_roll_accel)
		for i in range(10):
			var next_val := s[i] + h * k2[i]
			s[i] = next_val if is_finite(next_val) else 0.0
		# Physical baffled tank end-wall limits with damped hydraulic rebound
		if absf(s[6]) > 1.0:
			s[6] = signf(s[6])
			if s[7] * s[6] > 0.0:
				s[7] *= -0.15
		if absf(s[8]) > 1.0:
			s[8] = signf(s[8])
			if s[9] * s[8] > 0.0:
				s[9] *= -0.15
		if m_slosh <= 0.001:
			s[6] = 0.0; s[7] = 0.0; s[8] = 0.0; s[9] = 0.0

	_susp = Vector2(clampf(s[0], -0.25, 0.25), clampf(s[2], -0.25, 0.25))
	_susp_vel = Vector2(clampf(s[1], -6.0, 6.0), clampf(s[3], -6.0, 6.0))
	_susp_heave_y = clampf(s[4], -0.35, 0.35)
	_susp_heave_vy = clampf(s[5], -4.0, 4.0)
	_slosh_z = clampf(s[6], -1.0, 1.0)
	_slosh_vz = clampf(s[7], -8.0, 8.0)
	_slosh_x = clampf(s[8], -1.0, 1.0)
	_slosh_vx = clampf(s[9], -8.0, 8.0)

	# Rock-solid parked rest snap: eliminate sub-micron floating-point creep while stationary on flat ground
	if absf(speed_mps) < 0.02 and absf(_a_long) < 0.002 and absf(_a_lat) < 0.002 \
			and absf(_road_accel_y) < 0.005 and absf(_terrain_pitch) < 0.002 and absf(_terrain_roll) < 0.002:
		if absf(_susp.x) < 1e-5 and absf(_susp_vel.x) < 1e-4 and absf(_slosh_z) < 1e-4 and absf(_slosh_vz) < 1e-3:
			_susp.x = 0.0; _susp_vel.x = 0.0; _slosh_z = 0.0; _slosh_vz = 0.0
		if absf(_susp.y) < 1e-5 and absf(_susp_vel.y) < 1e-4 and absf(_slosh_x) < 1e-4 and absf(_slosh_vx) < 1e-3:
			_susp.y = 0.0; _susp_vel.y = 0.0; _slosh_x = 0.0; _slosh_vx = 0.0
		if absf(_susp_heave_y) < 1e-5 and absf(_susp_heave_vy) < 1e-4:
			_susp_heave_y = 0.0; _susp_heave_vy = 0.0

	# Smooth tanh bump-stop envelope: planted 19.5-ton feel, never cartoonishly flipping
	var p_lim := SUSP_SQUAT_RAD if _susp.x > 0.0 else SUSP_DIVE_RAD
	_susp_pitch_out = p_lim * tanh(_susp.x / p_lim)
	_susp_roll_out = SUSP_ROLL_RAD * tanh(_susp.y / SUSP_ROLL_RAD)
	_susp_heave_out = SUSP_HEAVE_MAX_M * tanh(_susp_heave_y / SUSP_HEAVE_MAX_M)


func get_max_steer_angle(speed: float) -> float:
	## Road-wheel lock available at a speed: the full mechanical lock when creeping, then whatever corners at
	## STEER_LAT_ACCEL, blended without a corner in the curve.
	var tan_lock := tan(max_steer_rad)
	var load_ratio := speed * speed * tan_lock / (STEER_LAT_ACCEL * wheelbase)
	return atan(tan_lock / sqrt(1.0 + load_ratio * load_ratio))


func _update_steering(steer_in: float, delta: float) -> void:
	var speed := absf(speed_mps)
	var omega := lerpf(STEER_OMEGA_SLOW, STEER_OMEGA_FAST, smoothstep(2.0, 20.0, speed))
	if absf(steer_in) < 0.02:
		omega *= lerpf(0.75, 1.25, clampf(speed / 6.0, 0.0, 1.0))    # caster self-aligns only a rolling wheel
	var st := spring_step(steer_angle, _steer_vel, steer_in * get_max_steer_angle(speed), omega, 1.0, delta)
	_steer_vel = clampf(st.y, -STEER_RATE_MAX, STEER_RATE_MAX)
	steer_angle = clampf(move_toward(steer_angle, st.x, STEER_RATE_MAX * delta), -max_steer_rad, max_steer_rad)


static func _shape_stick(v: float, deadzone: float) -> float:
	## Deadzone without the jump at its edge, plus a soft centre for small corrections.
	var m := clampf((absf(v) - deadzone) / (1.0 - deadzone), 0.0, 1.0)
	return signf(v) * lerpf(m, m * m * m, 0.45)


func _update_drivetrain(throttle: float, handbrake: bool, delta: float) -> void:
	var speed := absf(speed_mps)
	# Dynamic 19.5-ton mass coupling: draining the 500-gallon tank drops ~10.7% gross mass,
	# slightly improving braking distance and launch acceleration.
	var mass_scale := M_FULL_KG / get_total_mass_kg()
	var eff_accel := accel_rate * lerpf(1.0, mass_scale, 0.90)
	var eff_brake := brake_rate * lerpf(1.0, mass_scale, 0.85)
	# Chambers bleed off over the last couple of m/s, so the rig settles to a stop instead of snapping to one.
	var soft_stop := lerpf(0.4, 1.0, clampf(speed / 2.2, 0.0, 1.0))
	var brake_force := eff_brake * maxf(0.25, _brake_pressure) * soft_stop
	var dir := int(signf(throttle)) if absf(throttle) > 0.05 else 0
	if speed > 0.05:
		_gear_dir = int(signf(speed_mps))
		_gear_t = 0.0

	if pump_engaged:
		speed_mps = move_toward(speed_mps, 0.0, eff_brake * 1.3 * soft_stop * delta)
		_drive_accel = 0.0
	elif parking_brake:
		speed_mps = move_toward(speed_mps, 0.0, PARKED_SLIDE_DECEL * delta)
		_drive_accel = 0.0
	elif handbrake:
		speed_mps = move_toward(speed_mps, 0.0, brake_force * 1.3 * delta)
		_drive_accel = 0.0
	elif dir != 0 and dir == -_gear_dir:
		_drive_accel = 0.0
		if speed > 0.05:
			speed_mps = move_toward(speed_mps, 0.0, brake_force * delta)
		else:
			speed_mps = 0.0
			_gear_t += delta
			if _gear_t >= GEAR_SHIFT_S:
				_gear_dir = dir
				_gear_t = 0.0
	else:
		var top := minf(max_speed_mps if dir > 0 else max_rev_mps, _tire_cap())
		var wanted := top * absf(throttle) if dir != 0 else 0.0
		if dir != 0 and wanted >= speed:
			_gear_dir = dir
			var target := eff_accel * lerpf(0.6, 1.0, clampf(speed / 3.0, 0.0, 1.0)) * lerpf(1.0, 0.5, clampf(speed / max_speed_mps, 0.0, 1.0))
			target *= clampf((wanted - speed) / 5.0, 0.0, 1.0) * (1.0 if dir > 0 else 0.75)
			_drive_accel = move_toward(_drive_accel, target, LAUNCH_JERK * delta)
			speed_mps = float(dir) * clampf(speed + _drive_accel * delta, 0.0, top)
		else:
			_drive_accel = move_toward(_drive_accel, -(0.9 + speed * 0.07), LIFT_JERK * delta)
			var drag := _drive_accel - eff_brake * _brake_pressure * soft_stop
			speed_mps = signf(speed_mps) * maxf(0.0, speed + drag * delta)


func _slide_along_contacts(delta: float, pre_velocity: Vector3, fwd: Vector3) -> void:
	## Shallow contact: shed only the speed going into the wall and ease the nose parallel to it, so a graze glides on.
	## Square contact: the rig stops with whatever speed the physics left it.
	var dir := fwd * (1.0 if speed_mps >= 0.0 else -1.0)
	var into := 0.0
	var wall := Vector3.ZERO
	var struck := -1
	for i in range(get_slide_collision_count()):
		if _contacts_done.has(i):
			continue
		var n := get_slide_collision(i).get_normal()
		if n.y > cos(floor_max_angle):
			continue
		n.y = 0.0
		n = n.normalized()
		if -dir.dot(n) > into:
			into = -dir.dot(n)
			wall = n
			struck = i
	if into < 0.02:
		return
	_crash_into(get_slide_collision(struck), wall, pre_velocity.length() * into)
	var before := absf(speed_mps)
	var actual := Vector2(get_real_velocity().x, get_real_velocity().z).length()
	if into < 0.55:
		speed_mps = signf(speed_mps) * move_toward(before, minf(before, actual), (1.0 + 16.0 * into) * delta)
		var along := dir - wall * dir.dot(wall)
		var turn := dir.signed_angle_to(along, Vector3.UP)
		var rate := (0.15 + 1.5 * into) * clampf(before / 4.0, 0.0, 1.0)
		rotation.y += clampf(turn, -rate * delta, rate * delta)
	else:
		speed_mps = signf(speed_mps) * minf(before, actual + 0.4)
		_drive_accel = minf(_drive_accel, accel_rate * 0.3)
	var closing := pre_velocity.length() * into
	if audio_mgr and closing > 1.2 and (Time.get_ticks_msec() - _last_bump_ms) > 450:
		_last_bump_ms = Time.get_ticks_msec()
		audio_mgr.play_collision_bump(clampf(closing / 14.0, 0.15, 1.0))


## Damage from whatever solid thing stopped the hull. Not for traffic, which VehicleCrashPhysics reports, nor for people.
func _crash_into(c: KinematicCollision3D, wall: Vector3, closing: float) -> void:
	var body := c.get_collider() as CollisionObject3D
	if body == null or closing < 1.2:
		return
	var mass := 100000.0
	var label := "BUILDING"
	var node := c.get_collider_shape() as CollisionShape3D
	if body is AnimatableBody3D and (body.collision_layer & 6) == 0:
		return
	if (body.collision_layer & 2) != 0:
		if body is AnimatableBody3D:
			mass = 1200.0
			label = "DOOR"
	elif (body.collision_layer & 16) != 0:
		mass = 4500.0
		label = "STREET POLE"
		var cyl := node.shape as CylinderShape3D if node != null else null
		if cyl == null:
			mass = 6000.0
			label = "STREET FIXTURE"
		elif cyl.height < 1.3:
			mass = 420.0
			label = "FIRE HYDRANT"
		elif cyl.height < 3.5:
			mass = 160.0
			label = "SIGN POST"
		elif cyl.height < 6.0:
			mass = 12000.0
			label = "STREET TREE"
		elif cyl.radius > 0.22:
			mass = 9000.0
			label = "POWER POLE"
	else:
		if crash_physics != null and crash_physics.traffic != null and crash_physics.traffic.find_vehicle(body) != null:
			return
		mass = VehicleCrashPhysics.hull_mass(node)
		label = "PARKED VEHICLE"
	apply_crash_damage(closing, c.get_position(), wall, mass, label)


func _update_ground_follow(delta: float, fwd: Vector3) -> void:
	## Ride height, pitch and roll from the plane through the four tyre contact patches, each on its own spring.
	## The patches rest on the asphalt you see, which rides about 0.11 m above the bare DEM away from Station 9.
	var right := Vector3(-fwd.z, 0.0, fwd.x) * HALF_TRACK_M
	var front := global_position + fwd * AXLE_FRONT_M
	var rear := global_position - fwd * AXLE_REAR_M
	var rolled := INF
	if not is_nan(_ground_y_prev) and _last_tick_pos.is_finite():
		rolled = Vector2(global_position.x - _last_tick_pos.x, global_position.z - _last_tick_pos.z).length()
	var fl := _tyre_height(0, front - right, rolled)
	var fr := _tyre_height(1, front + right, rolled)
	var rl := _tyre_height(2, rear - right, rolled)
	var rr := _tyre_height(3, rear + right, rolled)
	var h_front := (fl + fr) * 0.5
	var h_rear := (rl + rr) * 0.5
	var h_left := (fl + rl) * 0.5
	var h_right := (fr + rr) * 0.5
	var axle_base := AXLE_FRONT_M + AXLE_REAR_M
	var grade_y := lerpf(h_rear - (_tyre_lift[2] + _tyre_lift[3]) * 0.5, h_front - (_tyre_lift[0] + _tyre_lift[1]) * 0.5, AXLE_REAR_M / axle_base)
	var ground_y := lerpf(h_rear, h_front, AXLE_REAR_M / axle_base) + TYRE_LIFT_M
	var pitch := clampf(atan2(h_front - h_rear, axle_base), -0.30, 0.30)
	var roll := clampf(atan2((fr + rr - fl - rl) * 0.5, HALF_TRACK_M * 2.0), -0.14, 0.14)

	var speed := absf(speed_mps)
	if is_nan(_ground_y_prev) or absf(global_position.y - ground_y) > 1.5:
		_rest_plane = Vector3(ground_y, pitch, roll)
		global_position.y = ground_y
		_heave_vel = 0.0
		_climb_rate = 0.0
		_terrain_pitch = pitch
		_terrain_roll = roll
		_terrain_pitch_vel = 0.0
		_terrain_roll_vel = 0.0
		_road_vy_filt = 0.0
		_front_vy_filt = 0.0
		_rear_vy_filt = 0.0
		_left_vy_filt = 0.0
		_right_vy_filt = 0.0
		_road_accel_y = 0.0
		_road_pitch_accel = 0.0
		_road_roll_accel = 0.0
	else:
		# Slack first: small reversals of the sampled ground are taken up here instead of rocking the chassis
		var slack := REST_DEADBAND_M * (1.0 - smoothstep(REST_SPEED, TRACK_SPEED, speed))
		ground_y = take_up_slack(_rest_plane.x, ground_y, slack)
		pitch = take_up_slack(_rest_plane.y, pitch, slack * 2.0 / axle_base)
		roll = take_up_slack(_rest_plane.z, roll, slack / HALF_TRACK_M)
		_rest_plane = Vector3(ground_y, pitch, roll)
		# The spring works relative to the moving ground, so a steady climb has no lag to sink the tyres into the hill.
		# A step (apron lip, pad edge) is faster than any road grade and is left for the spring to absorb.
		var safe_dt := maxf(delta, 0.0001)
		var climb := 0.0
		if ground_y != _ground_y_prev:
			climb = (grade_y - _grade_y_prev) / safe_dt
		if absf(climb) <= 0.25 * speed + 0.05:
			_climb_rate = lerpf(_climb_rate, climb, 1.0 - exp(-delta / 0.08))
		# Feed vertical terrain curvature (d^2y/dt^2) & front/rear axle-differential bumps into sprung heave, pitch & roll
		if speed > REST_SPEED and not is_nan(_front_h_prev):
			var v_alpha := 1.0 - exp(-delta / 0.045)
			var vf := lerpf(_front_vy_filt, clampf((h_front - _front_h_prev) / safe_dt, -4.0, 4.0), v_alpha)
			var vr := lerpf(_rear_vy_filt, clampf((h_rear - _rear_h_prev) / safe_dt, -4.0, 4.0), v_alpha)
			var vl := lerpf(_left_vy_filt, clampf((h_left - _left_h_prev) / safe_dt, -4.0, 4.0), v_alpha)
			var vri := lerpf(_right_vy_filt, clampf((h_right - _right_h_prev) / safe_dt, -4.0, 4.0), v_alpha)
			var vroad := lerpf(vr, vf, AXLE_REAR_M / axle_base)
			var bump_gain := smoothstep(REST_SPEED, TRACK_SPEED, speed)
			_road_accel_y = clampf((vroad - _road_vy_filt) / safe_dt, -10.0, 10.0) * bump_gain
			var a_f := clampf((vf - _front_vy_filt) / safe_dt, -12.0, 12.0)
			var a_r := clampf((vr - _rear_vy_filt) / safe_dt, -12.0, 12.0)
			var a_l := clampf((vl - _left_vy_filt) / safe_dt, -10.0, 10.0)
			var a_ri := clampf((vri - _right_vy_filt) / safe_dt, -10.0, 10.0)
			_road_pitch_accel = clampf((a_f - a_r) / axle_base, -3.5, 3.5) * bump_gain * 0.45
			_road_roll_accel = clampf((a_ri - a_l) / (HALF_TRACK_M * 2.0), -3.5, 3.5) * bump_gain * 0.45
			_road_vy_filt = vroad
			_front_vy_filt = vf
			_rear_vy_filt = vr
			_left_vy_filt = vl
			_right_vy_filt = vri
		else:
			var decay := 1.0 - exp(-delta / 0.05)
			_road_vy_filt = lerpf(_road_vy_filt, 0.0, decay)
			_front_vy_filt = lerpf(_front_vy_filt, 0.0, decay)
			_rear_vy_filt = lerpf(_rear_vy_filt, 0.0, decay)
			_left_vy_filt = lerpf(_left_vy_filt, 0.0, decay)
			_right_vy_filt = lerpf(_right_vy_filt, 0.0, decay)
			_road_accel_y = 0.0
			_road_pitch_accel = 0.0
			_road_roll_accel = 0.0
		var h := spring_step(global_position.y - ground_y + _climb_rate * delta, _heave_vel - _climb_rate, 0.0, HEAVE_OMEGA, TERRAIN_DAMPING, delta)
		global_position.y = ground_y + h.x
		_heave_vel = h.y + _climb_rate
		var p := spring_step(_terrain_pitch, _terrain_pitch_vel, pitch, SLOPE_OMEGA, TERRAIN_DAMPING, delta)
		var r := spring_step(_terrain_roll, _terrain_roll_vel, roll, SLOPE_OMEGA, TERRAIN_DAMPING, delta)
		_terrain_pitch = p.x
		_terrain_pitch_vel = p.y
		_terrain_roll = r.x
		_terrain_roll_vel = r.y
		if speed < REST_SPEED and absf(h.x) < REST_SNAP_M and absf(_heave_vel) < 0.002:
			global_position.y = ground_y
			_heave_vel = 0.0
	_ground_y_prev = ground_y
	_grade_y_prev = grade_y
	_front_h_prev = h_front
	_rear_h_prev = h_rear
	_left_h_prev = h_left
	_right_h_prev = h_right


## Ground under one tyre. Hills come straight through; only the height of the asphalt above them is smoothed.
## Where no road is drawn the sampler answers with a flat ROAD_CLEARANCE_M, up to 11 cm off the real edge of the asphalt:
## taken at face value, every kerb and driveway crossed would kick the rig up or down. Keep the edge height and ease out of it.
func _tyre_height(i: int, at: Vector3, rolled: float) -> float:
	var ground := world_data.sample_height(at.x, at.z)
	var lift := world_data.sample_drive_height(at.x, at.z) - ground
	var off_road := absf(lift - WorldData.ROAD_CLEARANCE_M) < 0.00001
	_tyre_lift[i] = lerpf(_tyre_lift[i], lift, 1.0 - exp(-rolled / (OFF_ROAD_FADE_M if off_road else TYRE_ENVELOP_M)))
	return ground + _tyre_lift[i]


## `held` follows `value` but trails it by up to `slack`, like play in a gear: steady travel passes through unchanged,
## back-and-forth smaller than the slack does not.
static func take_up_slack(held: float, value: float, slack: float) -> float:
	return clampf(held, value - slack, value + slack)


# --- 3P chase camera --------------------------------------------------------------------------------------------

func _update_chase_orbit(delta: float) -> void:
	## Player orbit, and its return behind the rig once the camera has been left alone while driving.
	_cam_idle_t += delta
	if _cam_idle_t >= CHASE_RECENTER_DELAY and absf(speed_mps) > CHASE_RECENTER_SPEED:
		chase_orbit_yaw = wrapf(chase_orbit_yaw, -PI, PI)
		var y := spring_step(chase_orbit_yaw, _orbit_vel.x, 0.0, CHASE_RECENTER_OMEGA, 1.0, delta)
		var p := spring_step(chase_orbit_pitch, _orbit_vel.y, CHASE_PITCH_REST, CHASE_RECENTER_OMEGA, 1.0, delta)
		chase_orbit_yaw = y.x
		chase_orbit_pitch = p.x
		_orbit_vel = Vector2(y.y, p.y)
	else:
		_orbit_vel = Vector2.ZERO
	var k := 1.0 - exp(-28.0 * delta)
	_orbit_view.x = lerp_angle(_orbit_view.x, chase_orbit_yaw, k)
	_orbit_view.y = lerpf(_orbit_view.y, chase_orbit_pitch, k)

	var t := smoothstep(0.0, CHASE_FOV_SPEED, absf(speed_mps))
	chase_camera.fov = lerpf(chase_camera.fov, lerpf(CHASE_FOV_IDLE, CHASE_FOV_FAST, t), 1.0 - exp(-3.0 * delta))
	_apply_chase_pivot()


func _apply_chase_pivot() -> void:
	chase_yaw_pivot.rotation = Vector3(minf(_orbit_view.y, _chase_pitch_cap), _chase_lag + _orbit_view.x, 0.0)


func _update_chase_rig(delta: float, yaw_rate: float, yaw_step: float) -> void:
	## Runs in the physics tick together with the body, so the camera never beats against the rig's own steps.
	if not is_driven or is_first_person:
		return
	var lead := clampf(yaw_rate * CHASE_LEAD_S, -CHASE_LEAD_MAX, CHASE_LEAD_MAX) if speed_mps > 0.0 else 0.0
	if _chase_snap:
		_chase_lag = 0.0
		_chase_yaw_vel = 0.0
		_chase_y = global_position.y
		_chase_y_vel = 0.0
		_orbit_view = Vector2(chase_orbit_yaw, chase_orbit_pitch)
	else:
		# The camera keeps its world heading while the rig turns beneath it, then springs toward the look-ahead.
		var h := spring_step(wrapf(_chase_lag - yaw_step, -PI, PI), _chase_yaw_vel, lead, CHASE_YAW_OMEGA, 1.0, delta)
		_chase_lag = clampf(h.x, -0.7, 0.7)
		_chase_yaw_vel = h.y
		var y := spring_step(_chase_y - global_position.y + _heave_vel * delta, _chase_y_vel - _heave_vel, 0.0, 7.0, 1.0, delta)
		_chase_y = global_position.y + clampf(y.x, -0.4, 0.4)
		_chase_y_vel = y.y + _heave_vel
	chase_yaw_pivot.position.y = CHASE_HEIGHT_M + _chase_y - global_position.y

	var want := lerpf(CHASE_DIST_M, CHASE_DIST_FAST_M, smoothstep(2.0, 22.0, absf(speed_mps)))
	var heading := Basis(Vector3.UP, rotation.y + _chase_lag + _orbit_view.x)
	var pivot := global_position + Vector3(0.0, chase_yaw_pivot.position.y, 0.0)
	if world_data:
		var tail := pivot + heading.z * want
		var rise := pivot.y - world_data.sample_height(tail.x, tail.z) - 0.6
		var cap := asin(clampf(rise / want, -0.9, 0.9))
		_chase_pitch_cap = cap if _chase_snap else lerpf(_chase_pitch_cap, cap, 1.0 - exp(-10.0 * delta))
	_apply_chase_pivot()

	var back := (heading * Basis(Vector3.RIGHT, chase_yaw_pivot.rotation.x)).z
	var hard := _chase_clearance(pivot, back * want, CHASE_HARD_RADIUS)
	var soft := minf(hard, _chase_clearance(pivot, back * want, CHASE_SOFT_RADIUS))
	if _chase_snap:
		_chase_len = soft
	else:
		_chase_len = lerpf(_chase_len, soft, 1.0 - exp(-(14.0 if soft < _chase_len else 2.4) * delta))
	_chase_len = minf(_chase_len, hard)
	chase_spring.spring_length = maxf(_chase_len, 0.1)
	_chase_snap = false


func _chase_clearance(from: Vector3, motion: Vector3, radius: float) -> float:
	## Metres a sphere can travel from the pivot toward the camera before touching a wall, tree or pole.
	_chase_ball.radius = radius
	_chase_query.transform = Transform3D(Basis.IDENTITY, from)
	_chase_query.motion = motion
	return motion.length() * get_world_3d().direct_space_state.cast_motion(_chase_query)[0]


func handle_mouse_look(rel: Vector2) -> void:
	if not is_driven:
		return
	if is_first_person:
		cab_look_yaw = clampf(cab_look_yaw - rel.x * 0.0026, -deg_to_rad(105.0), deg_to_rad(105.0))
		cab_look_pitch = clampf(cab_look_pitch - rel.y * 0.0024, -deg_to_rad(32.0), deg_to_rad(36.0))
	elif rel != Vector2.ZERO:
		_cam_idle_t = 0.0
		_orbit_vel = Vector2.ZERO
		chase_orbit_yaw -= rel.x * 0.0032
		chase_orbit_pitch = clampf(chase_orbit_pitch - rel.y * 0.0028, -deg_to_rad(52.0), deg_to_rad(12.0))


# --- Touch driving ----------------------------------------------------------------------------------------------

func set_touch_driving_input(throttle: float, brake_rev: float, steer: float) -> void:
	## Pedals 0..1 and steering -1 (left) .. +1 (right). Holds until the next call; send zeros on release. Runs through
	## the same steering gear, drivetrain and suspension as the keyboard, whose WASD keys it replaces while in use.
	_touch_throttle = clampf(throttle, 0.0, 1.0) if is_finite(throttle) else 0.0
	_touch_brake = clampf(brake_rev, 0.0, 1.0) if is_finite(brake_rev) else 0.0
	_touch_steer = clampf(steer, -1.0, 1.0) if is_finite(steer) else 0.0


func apply_touch_chase_orbit(delta_rad: Vector2) -> void:
	## Turns the chase camera (or the driver's head in 1P) by an angle in radians: +x = right, +y = down. Recentres
	## behind the rig like the mouse orbit does.
	if not is_driven or not delta_rad.is_finite() or delta_rad == Vector2.ZERO:
		return
	set_touch_mode(true)
	if is_first_person:
		cab_look_yaw = clampf(cab_look_yaw - delta_rad.x, -deg_to_rad(105.0), deg_to_rad(105.0))
		cab_look_pitch = clampf(cab_look_pitch - delta_rad.y, -deg_to_rad(32.0), deg_to_rad(36.0))
		return
	_cam_idle_t = 0.0
	_orbit_vel = Vector2.ZERO
	chase_orbit_yaw -= delta_rad.x
	chase_orbit_pitch = clampf(chase_orbit_pitch - delta_rad.y, -deg_to_rad(52.0), deg_to_rad(12.0))


func set_touch_mode(active: bool) -> void:
	## Touch mode also keeps the chase camera out of other vehicles. Off restores the desktop camera and lets go of the pedals.
	if not active:
		set_touch_driving_input(0.0, 0.0, 0.0)
	if active == touch_mode:
		return
	touch_mode = active
	if _chase_query:
		_chase_query.collision_mask = chase_spring.collision_mask | (4 if active else 0)


func get_exit_position() -> Vector3:
	## Feet position for a driver stepping down: clear of every wall, vehicle & prop, standing on the real ground, and
	## reachable from the cab without passing through a wall. Driver door first, then the other sides.
	var b := Basis(Vector3.UP, global_rotation.y)
	var space := get_world_3d().direct_space_state
	var spots: Array[Vector2] = [     # x right, z aft, metres
		Vector2(-2.30, -2.5), Vector2(-1.95, -2.5), Vector2(-2.9, -2.5), Vector2(-2.30, -1.0), Vector2(-2.30, -4.0),
		Vector2(-2.30, 1.2), Vector2(-2.30, 3.4), Vector2(2.30, -2.5), Vector2(1.95, -2.5), Vector2(2.30, 0.5),
		Vector2(2.30, 3.4), Vector2(0.0, 5.6), Vector2(0.0, -5.6),
	]
	for k in range(24):
		var a := TAU * float(k % 12) / 12.0
		var reach := 1.0 if k < 12 else 1.5
		spots.append(Vector2(-cos(a) * 3.8, -sin(a) * 6.6) * reach)
	if space == null:
		return global_position + b * Vector3(-2.30, 0.18, -2.5)

	var cap := CapsuleShape3D.new()
	cap.radius = 0.36
	cap.height = 1.72
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = cap
	q.collision_mask = 2 | 4 | 16
	q.exclude = [get_rid()]
	for spot in spots:
		var feet := _ground_below(global_position + b * Vector3(spot.x, 0.0, spot.y), space)
		q.transform = Transform3D(Basis.IDENTITY, feet + Vector3(0.0, 0.94, 0.0))
		if not space.intersect_shape(q, 1).is_empty():
			continue
		# A clear spot on the far side of a wall is not an exit.
		var inside := global_position + b * Vector3(clampf(spot.x, -0.8, 0.8), 1.3, clampf(spot.y, -4.0, 4.0))
		var ray := PhysicsRayQueryParameters3D.create(inside, feet + Vector3(0.0, 1.3, 0.0), 2 | 16, [get_rid()])
		if space.intersect_ray(ray).is_empty():
			return feet
	return global_position + Vector3(0.0, 3.0, 0.0)    # boxed in on every side: step out onto the roof


func _ground_below(p: Vector3, space: PhysicsDirectSpaceState3D) -> Vector3:
	var ground := world_data.sample_height(p.x, p.z) if world_data else global_position.y
	# Rendered slabs and aprons can sit above the DEM.
	var ray := PhysicsRayQueryParameters3D.create(Vector3(p.x, global_position.y + 1.6, p.z), Vector3(p.x, global_position.y - 2.5, p.z), 1)
	var hit := space.intersect_ray(ray)
	if not hit.is_empty():
		ground = maxf(ground, (hit["position"] as Vector3).y)
	return Vector3(p.x, ground + 0.12, p.z)


func get_speed_mph() -> float:
	return absf(speed_mps) * 2.23694


func _process(delta: float) -> void:
	# Throttled 12 Hz Staggered Mirror SubViewport Updates (1 mirror per 83ms ONLY inside 1P Cab!)
	if is_driven and is_first_person:
		_mirror_accum += delta
		if _mirror_accum >= 0.083:
			_mirror_accum = 0.0
			# Backing up gives the monitor every other slot; still one mirror render per tick.
			_mirror_frame_parity = (_mirror_frame_parity + 1) % (4 if is_reversing else 3)
			if _mirror_frame_parity == 0 and left_mirror_vp and left_mirror_cam and left_mirror_mount:
				left_mirror_cam.global_transform = left_mirror_mount.global_transform
				left_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
			elif _mirror_frame_parity == (2 if is_reversing else 1) and right_mirror_vp and right_mirror_cam and right_mirror_mount:
				right_mirror_cam.global_transform = right_mirror_mount.global_transform
				right_mirror_vp.render_target_update_mode = SubViewport.UPDATE_ONCE
			elif backup_vp and backup_cam and backup_mount:
				backup_cam.global_transform = backup_mount.global_transform
				backup_vp.render_target_update_mode = SubViewport.UPDATE_ONCE

	_strobe_timer += delta
	if strobes_on:
		var pulse_a := 1.0 if (fmod(_strobe_timer * 6.5, 1.0) < 0.45) else 0.08
		var pulse_b := 1.0 if (fmod(_strobe_timer * 6.5 + 0.5, 1.0) < 0.45) else 0.08
		strobe_light_l.light_energy = 3.2 * pulse_a
		strobe_light_r.light_energy = 2.8 * pulse_b
		strobe_light_rear.light_energy = 2.2 * pulse_a
	else:
		strobe_light_l.light_energy = 0.0
		strobe_light_r.light_energy = 0.0
		strobe_light_rear.light_energy = 0.0

	var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0
	if cab_dome_light:
		cab_dome_light.light_energy = lerpf(0.0, 0.48, night_f)
	var hl_energy := 24.0 if headlights_high else (12.0 if night_f > 0.22 else 1.8)
	headlight_l.light_energy = hl_energy
	headlight_r.light_energy = hl_energy
	if crash_damage > 0.0 or _crash_shake > 0.0 or _crash_window_t > 0.0 or _dent_task >= 0:
		_update_crash_damage(delta)
	headlight_l.spot_range = 125.0 if headlights_high else 70.0
	headlight_r.spot_range = headlight_l.spot_range
	headlight_l.light_volumetric_fog_energy = 1.6 if night_f > 0.22 else 0.1
	headlight_r.light_volumetric_fog_energy = headlight_l.light_volumetric_fog_energy

	if is_driven:
		var rx := Input.get_joy_axis(0, JOY_AXIS_RIGHT_X)
		var ry := Input.get_joy_axis(0, JOY_AXIS_RIGHT_Y)
		if absf(rx) > 0.14 or absf(ry) > 0.14:
			handle_mouse_look(Vector2(_shape_stick(rx, 0.14) * 22.0, _shape_stick(ry, 0.14) * 18.0) * delta * 60.0)

	if siren_audio:
		siren_audio.inside_cab = (is_driven and is_first_person)

	_update_windshield_rain(delta, _update_wipers(delta))
	_update_turn_signal(delta)
	_update_signal_lamps_and_guides(delta)
	if is_driven and is_first_person:
		_refresh_dash_readout()
	_update_cab_vibration(delta)
	if fire_damage_pct > 0.0 or hull_temp_c > HULL_AMBIENT_C + 0.5 or _fx_root != null:
		_update_fire_damage(delta)
	# Bostrom air-ride seat + human vestibular isolation: cancels raw chassis motion and passes through
	# a subtle, heavily damped ~26% fraction so the driver feels nose-dive, Cummins squat & water slosh naturally.
	var cab_alpha := 1.0 - exp(-clampf(delta, 0.0, 0.05) / CAB_FEEL_TAU_S)
	var susp_pitch_tot := _susp_pitch_out + _jolt.x
	var susp_roll_tot := _susp_roll_out + _jolt.y
	_cab_feel_pitch = lerpf(_cab_feel_pitch, susp_pitch_tot, cab_alpha)
	_cab_feel_roll = lerpf(_cab_feel_roll, susp_roll_tot, cab_alpha)
	_cab_feel_heave = lerpf(_cab_feel_heave, _susp_heave_out, cab_alpha)
	var counter_pitch := -susp_pitch_tot + _cab_feel_pitch * CAB_FEEL_PITCH_FRAC
	var counter_roll := -susp_roll_tot + _cab_feel_roll * CAB_FEEL_ROLL_FRAC
	cab_cam_pivot.basis = Basis.from_euler(Vector3(counter_pitch, 0.0, counter_roll)) \
			* Basis(Vector3.UP, cab_look_yaw) * Basis(Vector3.RIGHT, cab_look_pitch)
	if _crash_shake > 0.0:
		var t := _strobe_timer * 60.0
		var amp := _crash_shake * _crash_shake
		var shake := Vector3(sin(t * 0.91), sin(t * 0.67 + 1.3) * 0.6, sin(t * 0.79 + 2.1) * 0.8) * amp * 0.045
		cab_cam_pivot.basis = cab_cam_pivot.basis * Basis.from_euler(shake)
		for cam: Camera3D in [cab_camera, chase_camera]:
			cam.h_offset = sin(t * 0.83 + 0.4) * amp * (0.03 if cam == cab_camera else 0.16)
			cam.v_offset = sin(t * 1.07) * amp * (0.03 if cam == cab_camera else 0.16)
	if is_driven and not is_first_person:
		_update_chase_orbit(delta)


func _update_wipers(delta: float) -> float:
	## Returns the live sweep rate for the rain shader, 0 while parked or rising from park.
	if _wiper_l == null or _wiper_r == null:
		return 0.0
	var target_rate := 0.0
	match wiper_mode:
		0:
			if weather_ctrl and (weather_ctrl.weather == WeatherLightingController.Weather.RAIN or weather_ctrl.rain_intensity > 0.12):
				target_rate = lerpf(2.6, 5.2, clampf(weather_ctrl.rain_intensity, 0.15, 1.0))
		2: target_rate = 3.0
		3: target_rate = 6.0

	var ang := _wiper_l.rotation.z
	if target_rate <= 0.0:
		_wiper_sweeping = false
		_wiper_idle_time += delta
		ang = lerpf(ang, WIPER_PARK_RAD, clampf(delta * 6.0, 0.0, 1.0))
	elif not _wiper_sweeping:
		# Rise from park to the start of a stroke, so the blade always matches the phase the shader wipes with.
		_wiper_idle_time += delta
		ang = move_toward(ang, -WIPER_SWEEP_RAD, target_rate * WIPER_SWEEP_RAD * delta)
		if is_equal_approx(ang, -WIPER_SWEEP_RAD):
			_wiper_sweeping = true
			_wiper_t = PI * 1.5
			_wiper_rate = target_rate
			_wiper_run_time = 0.0
			_wiper_idle_time = 0.0
	else:
		_wiper_rate = move_toward(_wiper_rate, target_rate, delta * 4.0)
		_wiper_run_time += delta
		# Blade reverses at phase PI/2 + n*PI: one soft rubber swish per stroke, cab view only.
		var stroke_before := floori((_wiper_t - PI * 0.5) / PI)
		_wiper_t += delta * _wiper_rate
		if floori((_wiper_t - PI * 0.5) / PI) != stroke_before and audio_mgr and is_driven and is_first_person:
			audio_mgr.play_wiper_swish()
		ang = sin(_wiper_t) * WIPER_SWEEP_RAD
	_wiper_l.rotation.z = ang
	_wiper_r.rotation.z = ang
	return _wiper_rate if _wiper_sweeping else 0.0


func _update_turn_signal(delta: float) -> void:
	var prev := turn_signal
	var steer_deg := rad_to_deg(steer_angle)
	if not is_driven or pump_engaged:
		_signal_manual = 0
		_signal_hold_t = 0.0
		turn_signal = 0
	elif _signal_manual != 0:
		turn_signal = _signal_manual
		if -steer_deg * float(_signal_manual) > 8.0:
			_signal_turn_seen = true
		elif _signal_turn_seen and absf(steer_deg) < 2.5:
			_signal_manual = 0
			turn_signal = 0
	else:
		# Signals itself for a held turn at street speed, not for lane corrections.
		_signal_hold_t = _signal_hold_t + delta if absf(steer_deg) > 8.0 and absf(speed_mps) < 13.0 else 0.0
		if _signal_hold_t > 0.3:
			turn_signal = -1 if steer_deg > 0.0 else 1
		elif absf(steer_deg) < 2.5:
			turn_signal = 0
	_signal_phase = fmod(_signal_phase + delta * 1.5, 1.0) if turn_signal == prev else 0.0


func _update_signal_lamps_and_guides(delta: float) -> void:
	for lamp in _brake_lamps:
		lamp.visible = is_braking
	for lamp in _reverse_lamps:
		lamp.visible = is_reversing
	var blink := _signal_phase < 0.5
	for lamp in _turn_lamps_l:
		lamp.visible = blink and turn_signal < 0
	for lamp in _turn_lamps_r:
		lamp.visible = blink and turn_signal > 0

	_guide_strength = move_toward(_guide_strength, 1.0 if is_reversing else 0.0, delta * 4.0)
	if _backup_mat:
		_backup_mat.set_shader_parameter("guide_strength", _guide_strength)
		_backup_mat.set_shader_parameter("guide_curve", tan(steer_angle) / wheelbase)


func _refresh_dash_readout() -> void:
	if _dash_digital_lbl == null:
		return
	var gear_s := "N"
	if pump_engaged: gear_s = "PUMP"
	elif drivetrain_disabled: gear_s = "STALL"
	elif is_reversing or speed_mps < -0.2: gear_s = "R"
	elif speed_mps > 0.2: gear_s = "D"
	elif parking_brake: gear_s = "PARK"
	var txt := "%02d MPH  |  %s  |  120 PSI" % [int(round(get_speed_mph())), gear_s]
	var tint := DASH_EMERALD
	if pump_engaged:
		# OK TO PUMP only lights once the wheels have actually stopped and locked.
		txt += "\nPUMP ENGAGED  |  OK TO PUMP" if parking_brake else "\nPUMP SHIFT  |  STOPPING"
		tint = DASH_EMERALD if parking_brake else DASH_AMBER
	if cab_overheat_alarm:
		txt += "\nCAB OVERHEAT  |  %d C" % roundi(hull_temp_c)
		tint = DASH_RED
	elif drivetrain_disabled:
		txt += "\nENGINE STALLED  |  NO DRIVE"
		tint = DASH_RED
	_dash_digital_lbl.text = txt
	_dash_digital_lbl.modulate = tint
	_dash_digital_lbl.offset.y = 28.0 * txt.count("\n")           # extra lines clear the gauge bezel


func _update_cab_vibration(delta: float) -> void:
	## Road feel and diesel thrum ride on the camera's local offset. cab_cam_pivot.position belongs to whoever picks
	## the seat (driver, officer, jump seats) and is never written here.
	if not (is_driven and is_first_person):
		cab_camera.position = Vector3.ZERO
		return
	var rpm := audio_mgr.engine_rpm_norm if audio_mgr else clampf(absf(speed_mps) / max_speed_mps, 0.0, 1.0)
	var effort := clampf(maxf(rpm, absf(last_throttle) * 0.7), 0.0, 1.0)
	_diesel_phase = fmod(_diesel_phase + delta * TAU * lerpf(11.0, 19.0, effort), TAU * 100.0)
	var amp := CAB_IDLE_SHIMMER_M * lerpf(0.75, 1.25, effort)
	_road_phase = fmod(_road_phase + delta * TAU * 5.5, TAU * 100.0)
	var road := sin(_road_phase) * CAB_ROAD_BUZZ_M * clampf(absf(speed_mps) / 20.0, 0.0, 1.0)
	var seat_heave_y := clampf(-_susp_heave_out + _cab_feel_heave * CAB_FEEL_HEAVE_FRAC, -0.08, 0.08)
	cab_camera.position = Vector3(sin(_diesel_phase * 0.5) * amp * 0.35, sin(_diesel_phase) * amp + road + seat_heave_y, 0.0)


func _physics_process(delta: float) -> void:
	var throttle := 0.0
	var steer_in := 0.0
	var handbrake := false

	if input_blocked:
		handbrake = true          # full brake; the chambers still fill at their own rate, so the stop is not a jolt
		if is_driven and siren_audio:
			siren_audio.air_horn_active = _synth_horn_held
	elif is_driven:
		if _touch_throttle > 0.0 or _touch_brake > 0.0 or _touch_steer != 0.0:
			throttle = _touch_throttle - _touch_brake
			steer_in = -_touch_steer
		else:
			if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP): throttle += 1.0
			if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN): throttle -= 1.0
			if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT): steer_in += 1.0
			if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT): steer_in -= 1.0
		handbrake = Input.is_key_pressed(KEY_SPACE)

		var rt := clampf(Input.get_joy_axis(0, JOY_AXIS_TRIGGER_RIGHT), 0.0, 1.0)
		var lt := clampf(Input.get_joy_axis(0, JOY_AXIS_TRIGGER_LEFT), 0.0, 1.0)
		if rt > 0.06: throttle += rt
		if lt > 0.06: throttle -= lt
		var lx := Input.get_joy_axis(0, JOY_AXIS_LEFT_X)
		if absf(lx) > 0.12: steer_in -= _shape_stick(lx, 0.12)
		if Input.is_joy_button_pressed(0, JOY_BUTTON_A): handbrake = true

		siren_audio.air_horn_active = _synth_horn_held or Input.is_key_pressed(KEY_J) or Input.is_joy_button_pressed(0, JOY_BUTTON_LEFT_STICK)

		if _baked.is_empty() and _bake_task < 0 and absf(speed_mps) > 3.0:      # so that the first crash does not wait for it
			_bake_task = WorkerThreadPool.add_task(_bake_fire_assets)

	throttle = clampf(throttle, -1.0, 1.0)
	steer_in = clampf(steer_in, -1.0, 1.0)
	# Pulling against the way it rolls is braking, and the air brakes work without the engine
	var on_brakes := throttle * speed_mps < 0.0 and absf(speed_mps) > 0.05
	if pump_engaged:
		throttle = 0.0    # the pedal no longer reaches the wheels in pump gear
	elif not on_brakes:
		var power := _max_throttle()
		throttle = clampf(throttle, -power, power)
	steer_in = _flat_tire_steer(steer_in, delta)
	last_throttle = throttle

	# A cruise speed handed to us (showcase clips) has to roll like a driven rig, not drag against the parking brake
	var given_speed := is_driven and absf(speed_mps) > 1.0 and absf(speed_mps - _last_tick_speed) > 0.5
	if is_driven and not pump_engaged and not handbrake and (absf(throttle) > 0.05 or given_speed):
		_set_parking_brake(false)
	elif absf(speed_mps) < 0.05 and (pump_engaged or handbrake or not is_driven):
		_set_parking_brake(true)

	var pedal := 0.0
	if handbrake: pedal = 1.0
	elif throttle * speed_mps < 0.0 and absf(throttle) > 0.05 and absf(speed_mps) > 0.05: pedal = absf(throttle)
	_brake_pressure = move_toward(_brake_pressure, pedal, delta * (5.0 if pedal > _brake_pressure else 8.0))
	is_braking = pedal > 0.0
	var was_reversing := is_reversing
	is_reversing = is_driven and not pump_engaged \
			and (speed_mps < -0.25 or (throttle < -0.05 and speed_mps <= 0.05 and not handbrake))
	if is_reversing and not was_reversing:
		# The monitor takes the next mirror slot, so its picture is live as the guidelines fade in.
		_mirror_accum = 1.0
		_mirror_frame_parity = 0

	_sync_live_tank_water()
	if _last_tick_pos.is_finite() and global_position.distance_to(_last_tick_pos) > TELEPORT_M:
		_snap_motion_state()
	var prev_speed := speed_mps
	var prev_lat := _impact_lateral
	_update_drivetrain(throttle, handbrake, delta)
	var limp := _tire_cap()
	if absf(speed_mps) > limp:       # bare rims dig in
		speed_mps = signf(speed_mps) * move_toward(absf(speed_mps), limp, 4.0 * delta)
	if crash_damage >= CRASH_STAGE_PCT[3]:       # seized driveline and a bumper on the asphalt
		speed_mps = move_toward(speed_mps, 0.0, 3.5 * delta)
	_update_steering(steer_in, delta)

	var yaw_before := rotation.y
	var yaw_rate := 0.0
	if absf(speed_mps) > 0.05 and absf(steer_angle) > 0.001:
		yaw_rate = (speed_mps / wheelbase) * tan(steer_angle)
		rotation.y += yaw_rate * delta
	var total_yaw_rate := yaw_rate + _impact_yaw_vel
	rotation.y += _impact_yaw_vel * delta

	var fwd := -global_transform.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized()
	velocity = Vector3(fwd.x * speed_mps, 0.0, fwd.z * speed_mps)
	velocity += Vector3(-fwd.z, 0.0, fwd.x) * _impact_lateral
	var pre_velocity := velocity
	move_and_slide()
	_update_impact_response(delta)

	if get_slide_collision_count() > 0 and not _resolve_contacts(pre_velocity):
		_slide_along_contacts(delta, pre_velocity, fwd)

	# Air-brake exhaust when the rig comes to rest after rolling faster than 3.5 m/s
	if absf(speed_mps) > 3.5:
		_air_brake_armed = true
	elif _air_brake_armed and absf(speed_mps) < 0.35:
		_air_brake_armed = false
		if audio_mgr:
			audio_mgr.play_air_brake_release()

	if world_data:
		_update_ground_follow(delta, fwd)
	else:
		_road_accel_y = 0.0
		_road_pitch_accel = 0.0
		_road_roll_accel = 0.0
	_last_tick_pos = global_position
	_last_tick_speed = speed_mps

	# Multi-body sprung chassis + 500-gal baffled water-slosh dynamics on top of road slope & crash jolt
	var safe_dt := maxf(delta, 0.001)
	var a_long_raw := (speed_mps - prev_speed) / safe_dt
	var a_lat_raw := -speed_mps * total_yaw_rate + (_impact_lateral - prev_lat) / safe_dt
	_update_suspension(delta, a_long_raw, a_lat_raw)
	if _sag_live:
		_update_tire_sag(delta)
	var body_pitch := _susp_pitch_out + _jolt.x + _sag.x
	var body_roll := _susp_roll_out + _jolt.y + _sag.y
	var flat_bounce := absf(sin(_flap_phase * 0.5)) * 0.012 * clampf(absf(speed_mps) / 2.0, 0.0, 1.0) if _sag_live else 0.0
	var body_heave := _susp_heave_out + _tank_ride_height_m + _sag.z + flat_bounce
	_body_pitch = _terrain_pitch + _susp_pitch_out
	_body_roll = _terrain_roll + _susp_roll_out
	visual_pivot.position.y = body_heave
	visual_pivot.rotation = Vector3(_terrain_pitch + body_pitch, 0.0, _terrain_roll + body_roll)
	_pose_suspension_wheels(body_pitch, body_roll, body_heave)

	if steering_wheel_node:
		steering_wheel_node.rotation.z = steer_angle * 4.5
	_update_chase_rig(delta, yaw_rate, angle_difference(yaw_before, rotation.y))


# --- Crash damage -----------------------------------------------------------------------------------------------
# What a wall, a tree, a bus or a car does to the rig: dented nose, then a burst radiator with a dark headlight and a cut front
# tire, then limp mode, and at last a stalled engine on fire. [R] sends the relief engine: reset_to_clear_road() repairs it all.

## Percent of the rig that a hit at `speed` m/s against `target_mass_kg` costs.
static func crash_damage_for(speed: float, target_mass_kg: float) -> float:
	if speed < CRASH_MIN_MPS:
		return 0.0
	var share := sqrt(target_mass_kg / (target_mass_kg + MASS_KG))
	return CRASH_GAIN * share * pow((speed - CRASH_MIN_MPS) / CRASH_SPAN_MPS, CRASH_POW)


func get_crash_stage() -> int:
	var n := 0
	for pct in CRASH_STAGE_PCT:
		n += int(crash_damage >= pct)
	return n


## Call when the rig has hit something, once or from every probe that noticed. impact_speed_mps: closing speed along the contact.
## hit_normal: of the struck surface, back towards the rig. target_mass_kg: its mass, times its rigidity if it is a vehicle.
## Returns {"applied", "crash_damage", "stage", "new_stage", "cosmetic"}. It never changes the rig's speed.
func apply_crash_damage(impact_speed_mps: float, hit_point: Vector3, hit_normal: Vector3, target_mass_kg: float = 100000.0, target_label: String = "") -> Dictionary:
	var before := get_crash_stage()
	var out := {"applied": 0.0, "crash_damage": crash_damage, "stage": before, "new_stage": false, "cosmetic": true}
	if not is_finite(impact_speed_mps) or impact_speed_mps < 1.0 or not hit_point.is_finite() or not hit_normal.is_finite() or target_mass_kg <= 0.0:
		return out
	var inv := _rig_xf().affine_inverse()
	var at := (inv * hit_point).clamp(Vector3(-HULL_HALF_WID, 0.45, -4.72), Vector3(HULL_HALF_WID, 2.4, 4.72))
	var n := inv.basis * hit_normal
	n.y = 0.0
	n = n.normalized() if n.length() > 0.2 else Vector3(0.0, 0.0, -signf(at.z))
	if n.dot(Vector3(at.x, 0.0, at.z)) > 0.0 and absf(at.z) > HULL_HALF_LEN - 0.6:
		n = -n                                                  # it has to push the rig's own end inwards
	if impact_speed_mps < CRASH_MIN_MPS:
		_scrape_paint(hit_point, hit_normal, at, n, impact_speed_mps)
		return out

	var pct := crash_damage_for(impact_speed_mps, target_mass_kg)
	if at.z > -1.5:
		pct *= 0.6                                              # body panels and the tailboard: nothing vital behind them
	var applied := pct
	if _crash_window_t > 0.0:
		applied = maxf(0.0, pct - _crash_window_pct)
		_crash_window_pct = maxf(_crash_window_pct, pct)
	else:
		_crash_window_pct = pct
	_crash_window_t = CRASH_WINDOW_S
	applied = minf(applied, 100.0 - crash_damage)
	if applied <= 0.05:
		return out
	crash_damage += applied
	var stage := get_crash_stage()
	out.merge({"applied": applied, "crash_damage": crash_damage, "stage": stage, "new_stage": stage > before, "cosmetic": false}, true)

	var hard := clampf(pct / 55.0, 0.0, 1.0)
	_crash_shake = clampf(maxf(_crash_shake, 0.35 + 0.75 * hard), 0.0, 1.1)
	_jolt_vel.x = clampf(_jolt_vel.x - (0.10 + 0.30 * hard) * (1.0 if at.z < 0.0 else -1.0), -0.55, 0.55)
	if water_tank_gal > 0.5:
		_slosh_vz = clampf(_slosh_vz + (0.6 + 1.8 * hard) * (1.0 if at.z < 0.0 else -1.0), -4.5, 4.5)
	_susp_heave_vy = clampf(_susp_heave_vy - (0.15 + 0.45 * hard), -1.2, 1.2)
	if audio_mgr:
		audio_mgr.play_collision_bump(0.45 + 0.55 * hard)
		audio_mgr.trigger_haptic(0.5 + 0.5 * hard, 0.6 + 0.4 * hard, 0.18 + 0.35 * hard)
	_join_bake()
	_build_fire_fx()
	_play_fire_sfx("crunch", at, lerpf(-4.0, 9.0, hard))
	var sparks := _fx["crash_sparks"] as CPUParticles3D
	sparks.position = at - n * 0.1
	sparks.direction = (-n + Vector3.UP * 0.6).normalized()
	sparks.restart()
	if applied >= 3.0:
		_dent(at, n, applied, target_label)
		_scuff(at, n, clampf(0.7 + applied / 60.0, 0.7, 1.6))

	var had_flat := tires_blown[0] or tires_blown[1]
	var near_side := 0 if at.x < 0.0 else 1
	if before < 2 and stage >= 2:
		_lamp_dead[near_side] = true
		_play_fire_sfx("hiss", HOOD_POS, 6.0)
		_cut_tire(near_side if not tires_blown[near_side] else 1 - near_side)
	if stage >= 3 and had_flat and pct >= 12.0:
		_cut_tire(1 if tires_blown[0] else 0)
	if before < 3 and stage >= 3:
		_crack_windshield(at)
		_show_relief_hint()
	if before < 4 and stage >= 4:
		_lamp_dead.fill(true)
		_stall_engine()
		_crash_ignite_t = CRASH_IGNITE_S
	_refresh_dash_readout()

	if applied >= CRASH_LOG_PCT or stage > before:
		apparatus_crash_damaged.emit({"pos": hit_point, "label": target_label, "speed_mps": impact_speed_mps, "mph": impact_speed_mps * 2.23694,
			"mass_kg": target_mass_kg, "damage_pct": applied, "crash_damage": crash_damage, "stage": stage, "stage_name": CRASH_STAGES[stage],
			"new_stage": stage > before, "totaled": stage >= 4})
	return out


func get_crash_damage_state() -> Dictionary:
	return {"crash_damage": crash_damage, "stage": get_crash_stage(), "stage_name": CRASH_STAGES[get_crash_stage()],
		"headlights_out": _lamp_dead.duplicate(), "tires_cut": _crash_tires.duplicate(), "windshield_cracked": not _cracks.is_empty(),
		"dents": _dents.size(), "drivetrain_disabled": drivetrain_disabled, "apparatus_on_fire": apparatus_on_fire,
		"hull_health_pct": 100.0 - crash_damage, "max_throttle": _max_throttle()}


## Share of its power a battered engine still gives: full, then fading as the radiator empties, limp mode, and nothing once it stalls.
func _max_throttle() -> float:
	if drivetrain_disabled:
		return 0.0
	if crash_damage >= CRASH_STAGE_PCT[2]:
		return CRASH_LIMP_THROTTLE
	return lerpf(1.0, CRASH_WORN_THROTTLE, clampf(inverse_lerp(CRASH_WEEP_PCT, CRASH_STAGE_PCT[2], crash_damage), 0.0, 1.0))


## Speed the tires still allow. One that burnt off leaves a bare rim; one cut in a crash still has its carcass.
func _tire_cap() -> float:
	var burnt := 0
	for i in range(4):
		burnt += int(tires_blown[i] and not _crash_tires[i])
	return TIRE_SPEED_CAP[get_blown_tire_count()] if burnt > 0 else CRASH_TIRE_CAP[get_blown_tire_count()]


func _cut_tire(i: int) -> void:
	if tires_blown[i]:
		return
	_crash_tires[i] = true
	_blow_tire(i)


func _scrape_paint(hit_point: Vector3, hit_normal: Vector3, at: Vector3, n: Vector3, speed: float) -> void:
	if _scuff_cool > 0.0:
		return
	_scuff_cool = 0.25
	_crash_window_t = maxf(_crash_window_t, 0.01)               # keeps _update_crash_damage() running until this has cooled
	if crash_physics != null and crash_physics._sparks != null:
		crash_physics._sparks.spray(hit_point, hit_normal, 10.0 + speed * 8.0, global_position.y, crash_physics._rng)
	if speed > 2.0:
		_scuff(at, n, 0.5)


## Per frame while there is crash damage, a shaking camera or a dent being worked out.
func _update_crash_damage(delta: float) -> void:
	_scuff_cool = maxf(0.0, _scuff_cool - delta)
	_crash_window_t = maxf(0.0, _crash_window_t - delta)
	if _scuff_cool > 0.0:
		_crash_window_t = maxf(_crash_window_t, 0.001)
	if _crash_window_t <= 0.0:
		_crash_window_pct = 0.0
	if _crash_shake > 0.0:
		_crash_shake = maxf(0.0, _crash_shake - delta * 1.9)
		if _crash_shake <= 0.0:
			_still_cameras()
	if _dent_task >= 0 and WorkerThreadPool.is_task_completed(_dent_task):
		WorkerThreadPool.wait_for_task_completion(_dent_task)
		_dent_task = -1
		_show_dents()
		if _dent_again:
			_dent_again = false
			_start_dents()
	if crash_damage <= 0.0:
		return
	var stage := get_crash_stage()
	headlight_l.light_energy *= _lamp_gain(0, stage)
	headlight_r.light_energy *= _lamp_gain(1, stage)
	if stage >= 3:
		# Cracked lenses on a shorted circuit: the left one only sputters, the right one drops out for seconds at a time
		var t := _strobe_timer
		strobe_light_l.light_energy *= 1.0 if sin(t * 37.0) * sin(t * 13.7) > 0.25 else 0.0
		strobe_light_r.light_energy *= 1.0 if sin(t * 1.7) + 0.5 * sin(t * 23.0) > 0.2 else 0.04
	if _crash_ignite_t >= 0.0:
		_crash_ignite_t -= delta
		if _crash_ignite_t < 0.0 and not apparatus_on_fire:
			apparatus_on_fire = true
			_fire_intensity = 0.45
			hull_temp_c = maxf(hull_temp_c, 130.0)
			_heat_from = HOOD_POS
			apparatus_ignited.emit(get_rig_fire_pos())
	if _crack_mat != null:
		var night := weather_ctrl.night_factor if weather_ctrl else 0.0
		_crack_mat.albedo_color.v = lerpf(0.88, 0.20, night)
	if _relief_layer != null:
		_relief_layer.visible = is_driven and not input_blocked and crash_damage >= CRASH_STAGE_PCT[2] and _hud_shown()


func _lamp_gain(side: int, stage: int) -> float:
	if _lamp_dead[side]:
		return 0.0
	if stage < 2:
		return 1.0
	var t := _strobe_timer + side * 3.1
	return 1.0 if sin(t * 29.0) * sin(t * 11.3) + 0.6 * sin(t * 2.3) > -0.35 else 0.12


func _update_crash_fx(delta: float) -> void:
	var stage := get_crash_stage()
	_set_emitting("crash_steam", crash_damage >= CRASH_WEEP_PCT)
	# Wisps from a weeping radiator at first, a billowing plume once it has burst
	var jet := _fx["crash_steam"] as CPUParticles3D
	var full := 1.0 if stage >= 2 else lerpf(0.35, 0.75, clampf(inverse_lerp(CRASH_WEEP_PCT, CRASH_STAGE_PCT[1], crash_damage), 0.0, 1.0))
	if not is_equal_approx(jet.color.a, full):
		jet.color = Color(1.0, 1.0, 1.0, full)
		jet.scale_amount_max = 3.2 * full
	_set_emitting("crash_smoke", stage >= 2)
	_set_emitting("crash_oil", stage >= 3)
	if stage < 2:
		return
	_crash_hiss_t -= delta
	if _crash_hiss_t <= 0.0:
		_crash_hiss_t = 0.7
		_play_fire_sfx("hiss", HOOD_POS, -3.0 if stage < 4 else -9.0)
	if stage >= 3 and not drivetrain_disabled:
		_knock_t -= delta
		if _knock_t <= 0.0:
			var rpm := audio_mgr.engine_rpm_norm if audio_mgr else clampf(absf(speed_mps) / max_speed_mps, 0.0, 1.0)
			_knock_t = lerpf(0.16, 0.065, clampf(rpm, 0.0, 1.0)) * randf_range(0.85, 1.25)
			_play_fire_sfx("knock", HOOD_POS, lerpf(-6.0, 1.0, clampf(rpm, 0.0, 1.0)))


func _still_cameras() -> void:
	for cam: Camera3D in [cab_camera, chase_camera]:
		if cam != null:
			cam.h_offset = 0.0
			cam.v_offset = 0.0


func _clear_crash_damage() -> void:
	crash_damage = 0.0
	_crash_window_t = 0.0
	_crash_window_pct = 0.0
	_crash_shake = 0.0
	_still_cameras()
	_crash_tires.fill(false)
	_crash_ignite_t = -1.0
	_lamp_dead.fill(false)
	_scuff_cool = 0.0
	if _dent_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_dent_task)
		_dent_task = -1
	_dent_again = false
	for part in _dent_parts:
		var mi: Variant = part["mi"]
		if is_instance_valid(mi) and part["bent"] != null and (mi as MeshInstance3D).mesh == part["bent"]:
			(mi as MeshInstance3D).mesh = part["sound"]
	_dent_parts.clear()
	_dent_out.clear()
	_dents.clear()
	for d in _scuffs:
		d.queue_free()
	_scuffs.clear()
	for c in _cracks:
		c.queue_free()
	_cracks.clear()
	_crack_mat = null
	if _relief_layer != null:
		_relief_layer.visible = false


# Dents. The shells are shared with the rig in Bay 2, so a hit shell gets its own mesh and the sound one goes back on at repair.

func _dent(at: Vector3, n: Vector3, applied: float, label: String) -> void:
	if DisplayServer.get_name() == "headless":
		return                       # no vertex data to bend
	var narrow := "POLE" in label or "TREE" in label
	var k := clampf(applied / 65.0, 0.0, 1.0)
	if _dents.size() >= MAX_DENTS:
		_dents.pop_front()
	_dents.append({"at": Vector3(at.x, clampf(at.y, 0.75, 1.45), at.z), "dir": n, "depth": lerpf(0.10, 0.52, sqrt(k)) * (1.15 if narrow else 1.0),
		"radius": lerpf(0.75, 1.15, k) if narrow else lerpf(1.0, 1.75, k)})
	if _dent_parts.is_empty():
		_gather_shells()
	if _dent_task >= 0:
		_dent_again = true
	else:
		_start_dents()


func _gather_shells() -> void:
	var to_pivot := visual_pivot.global_transform.affine_inverse()
	for root: Node in [exterior_pierce, visual_pivot.get_node_or_null(^"PFR_Engine9_LiveryKit")]:
		if root == null:
			continue
		var nodes := root.find_children("*", "MeshInstance3D", true, false)
		nodes.append(root)
		for node in nodes:
			var mi := node as MeshInstance3D
			if mi == null or mi.mesh == null or mi.skin != null:
				continue
			var arrays: Array = []
			var mats: Array = []
			for i in range(mi.mesh.get_surface_count()):
				arrays.append(mi.mesh.surface_get_arrays(i))
				mats.append(mi.mesh.surface_get_material(i))
			var whole := not arrays.is_empty()
			for arr: Array in arrays:
				whole = whole and arr.size() == Mesh.ARRAY_MAX and arr[Mesh.ARRAY_VERTEX] is PackedVector3Array
			if whole:
				_dent_parts.append({"mi": mi, "sound": mi.mesh, "bent": null, "xf": to_pivot * mi.global_transform, "arrays": arrays, "mats": mats})


func _start_dents() -> void:
	if _dent_parts.is_empty():
		return
	var jobs: Array = []
	for part in _dent_parts:
		jobs.append([part["xf"], part["arrays"]])
	_dent_task = WorkerThreadPool.add_task(_press_dents.bind(jobs, _dents.duplicate(true)))


## Worker thread. Pushes every vertex near a dent inwards from where it was on the sound rig, folded rather than smooth.
func _press_dents(jobs: Array, dents: Array) -> void:
	var out: Array = []
	for job: Array in jobs:
		var xf: Transform3D = job[0]
		var inv := xf.affine_inverse()
		var surfaces: Array = []
		for arr: Array in job[1]:
			var v: PackedVector3Array = (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
			var nrm := PackedVector3Array()
			if arr[Mesh.ARRAY_NORMAL] is PackedVector3Array:
				nrm = (arr[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
			var moved := false
			for i in range(v.size()):
				var p := xf * v[i]
				var push := Vector3.ZERO
				var ruffle := 0.0
				for d: Dictionary in dents:
					var q := p - (d["at"] as Vector3)
					var r: float = d["radius"]
					if absf(q.x) > r or absf(q.z) > r:
						continue
					q.y *= 0.7
					var w := 1.0 - q.length_squared() / (r * r)
					if w <= 0.0:
						continue
					w *= w
					var fold := sin(p.x * 15.0 + p.y * 9.0) * sin(p.y * 19.0 - p.x * 6.0 + p.z * 5.0)
					push += (d["dir"] as Vector3) * float(d["depth"]) * w * (1.0 + 0.38 * fold) + Vector3(0.0, 0.10 * float(d["depth"]) * w * sin(p.x * 8.0 + 1.0), 0.0)
					ruffle = maxf(ruffle, w)
				if ruffle <= 0.0:
					continue
				moved = true
				v[i] = inv * (p + push.limit_length(MAX_DENT_M))
				if i < nrm.size():
					nrm[i] = (nrm[i] + Vector3(sin(p.y * 21.0 + p.z * 7.0), sin(p.x * 17.0 + p.z * 9.0), sin(p.x * 13.0 - p.y * 11.0) * 0.5) * 0.45 * ruffle).normalized()
			surfaces.append([v, nrm] if moved else [])
		out.append(surfaces)
	_dent_out = out


func _show_dents() -> void:
	for i in range(mini(_dent_parts.size(), _dent_out.size())):
		var part := _dent_parts[i]
		var mi: Variant = part["mi"]
		var surfaces: Array = _dent_out[i]
		if not is_instance_valid(mi) or surfaces.all(func(e: Array) -> bool: return e.is_empty()):
			continue
		var shell := mi as MeshInstance3D
		if shell.mesh != part["sound"] and shell.mesh != part["bent"]:
			continue                 # somebody has changed the shell since
		var am := ArrayMesh.new()
		for k in range(surfaces.size()):
			var arr: Array = (part["arrays"][k] as Array).duplicate()
			var bent: Array = surfaces[k]
			if not bent.is_empty():
				arr[Mesh.ARRAY_VERTEX] = bent[0]
				if not (bent[1] as PackedVector3Array).is_empty():
					arr[Mesh.ARRAY_NORMAL] = bent[1]
			am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			am.surface_set_material(k, part["mats"][k])
		var worn: Array[Material] = []
		for k in range(shell.get_surface_override_material_count()):
			worn.append(shell.get_surface_override_material(k))
		shell.mesh = am
		for k in range(mini(worn.size(), am.get_surface_count())):
			shell.set_surface_override_material(k, worn[k])
		part["bent"] = am
	_dent_out.clear()


## Dark rubbed-off paint and soot where the rig was hit.
func _scuff(at: Vector3, n: Vector3, size: float) -> void:
	if _scuff_tex == null:
		var fade := Gradient.new()
		fade.set_color(0, Color(0.035, 0.032, 0.030, 0.92))
		fade.set_color(1, Color(0.05, 0.045, 0.04, 0.0))
		fade.add_point(0.45, Color(0.05, 0.045, 0.042, 0.70))
		fade.add_point(0.72, Color(0.10, 0.09, 0.085, 0.22))
		_scuff_tex = GradientTexture2D.new()
		_scuff_tex.gradient = fade
		_scuff_tex.width = 128
		_scuff_tex.height = 128
		_scuff_tex.fill = GradientTexture2D.FILL_RADIAL
		_scuff_tex.fill_from = Vector2(0.5, 0.5)
		_scuff_tex.fill_to = Vector2(1.0, 0.5)
	for old in _scuffs:
		if old.position.distance_to(at) < 0.45:
			old.size = old.size.max(Vector3(1.5 * size, 1.5, 0.95 * size))
			return
	if _scuffs.size() >= MAX_DENTS:
		(_scuffs.pop_front() as Decal).queue_free()
	var d := Decal.new()
	d.name = "CrashScuff"
	d.texture_albedo = _scuff_tex
	d.size = Vector3(1.5 * size, 1.5, 0.95 * size)
	d.cull_mask = 2                  # the outside of the rig only
	var out := -n                    # a decal shines down its own -Y
	var across := Vector3.UP.cross(out).normalized()
	d.transform = Transform3D(Basis(across, out, across.cross(out)), at)
	visual_pivot.add_child(d)
	_scuffs.append(d)


## A spiderweb in each half of the split windshield, seen from the seat and from outside.
func _crack_windshield(at: Vector3) -> void:
	if not _cracks.is_empty():
		return
	_crack_mat = StandardMaterial3D.new()
	_crack_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_crack_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_crack_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_crack_mat.albedo_color = Color(0.84, 0.88, 0.88, 0.62)
	_crack_mat.render_priority = 2
	var rng := RandomNumberGenerator.new()
	rng.seed = int(crash_damage * 1000.0) + 9
	var near := 0 if at.x < 0.0 else 1
	for side in range(2):
		var web := _spiderweb(rng, Vector2(1.10, 0.94), 1.0 if side == near else 0.55)
		var middle := Vector3(-0.584 if side == 0 else 0.584, 2.065, -4.362)
		_add_crack(web, Transform3D(Basis.IDENTITY, middle + Vector3(0.0, 0.0, 0.012)), 4)
		var face := _outer_glass(middle)
		if face != Transform3D.IDENTITY:
			_add_crack(web, face, 2)


func _add_crack(web: Mesh, xf: Transform3D, on_layer: int) -> void:
	var mi := MeshInstance3D.new()
	mi.name = "WindshieldCrack"
	mi.mesh = web
	mi.material_override = _crack_mat
	mi.layers = on_layer
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.transform = xf
	visual_pivot.add_child(mi)
	_cracks.append(mi)


## Where the glass of the outer shell is in front of a windshield pane, and how it leans. IDENTITY = not found.
func _outer_glass(middle: Vector3) -> Transform3D:
	if exterior_pierce == null or DisplayServer.get_name() == "headless":
		return Transform3D.IDENTITY
	var best := Transform3D.IDENTITY
	var best_z := INF
	var to_pivot := visual_pivot.global_transform.affine_inverse()
	var nodes := exterior_pierce.find_children("*", "MeshInstance3D", true, false)
	nodes.append(exterior_pierce)
	for node in nodes:
		var mi := node as MeshInstance3D
		if mi == null or mi.mesh == null:
			continue
		var solid := mi.mesh.generate_triangle_mesh()
		if solid == null:
			continue
		var xf := to_pivot * mi.global_transform
		var inv := xf.affine_inverse()
		var from := Vector3(middle.x, middle.y, -6.5)
		var hit := solid.intersect_ray(inv * from, (inv.basis * Vector3.BACK).normalized())
		if hit.is_empty():
			continue
		var p: Vector3 = xf * (hit["position"] as Vector3)
		if p.z > -3.6 or p.z >= best_z:
			continue
		best_z = p.z
		var out := (inv.basis.transposed() * (hit["normal"] as Vector3)).normalized()
		if out.z > 0.0:
			out = -out
		if out.z > -0.6:
			out = Vector3.FORWARD
		var across := Vector3.UP.cross(out).normalized()
		best = Transform3D(Basis(across, out.cross(across), out), p + out * 0.02)
	return best


## Cracks running out from one point and the rings that join them, as thin strips in the XY plane.
static func _spiderweb(rng: RandomNumberGenerator, size: Vector2, share: float) -> Mesh:
	var half := size * 0.5
	var hub := Vector2(rng.randf_range(-0.45, 0.45) * half.x, rng.randf_range(-0.5, 0.2) * half.y)
	var spokes := int(lerpf(8.0, 17.0, share))
	var rings := int(lerpf(2.0, 6.0, share))
	var lines: Array[PackedVector2Array] = []
	for i in range(spokes):
		var ang := TAU * (float(i) + rng.randf_range(-0.3, 0.3)) / spokes
		var length := size.x * rng.randf_range(0.45, 1.0) * lerpf(0.55, 1.0, share)
		var line := PackedVector2Array([hub])
		for k in range(1, 8):
			ang += rng.randf_range(-0.13, 0.13)
			line.append((line[k - 1] + Vector2.from_angle(ang) * length / 7.0).clamp(-half, half))
		lines.append(line)
	for r in range(1, rings + 1):
		for i in range(spokes):
			if rng.randf() < 0.22:
				continue
			var k := mini(r, 7)
			lines.append(PackedVector2Array([lines[i][k], lines[(i + 1) % spokes][k]]))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for line in lines:
		for k in range(line.size() - 1):
			var a := line[k]
			var b := line[k + 1]
			if a.distance_squared_to(b) < 1e-6:
				continue
			var w := (b - a).orthogonal().normalized() * lerpf(0.0022, 0.0009, clampf(a.distance_to(hub) / size.x, 0.0, 1.0))
			for q: Vector2 in [a - w, a + w, b + w, a - w, b + w, b - w]:
				st.add_vertex(Vector3(q.x, q.y, 0.0))
	return st.commit()


## False in photo mode, in staged captures and with the HUD switched off.
func _hud_shown() -> bool:
	var host := get_parent()
	if host == null or host.get("_capture_mode") == true:
		return false
	var hud: Variant = host.get("hud")
	if not is_instance_valid(hud):
		return true
	var root: Variant = (hud as Object).get("hud_root")
	return not bool((hud as Object).call("is_photo_mode")) and not (root is Control and not (root as Control).visible)


func _show_relief_hint() -> void:
	if _relief_layer != null:
		return
	_relief_layer = CanvasLayer.new()
	_relief_layer.name = "ReliefEngineHint"
	_relief_layer.layer = 12
	_relief_layer.visible = false
	add_child(_relief_layer)
	var box := StyleBoxFlat.new()
	box.bg_color = Color(0.05, 0.06, 0.08, 0.78)
	box.border_color = DASH_AMBER
	box.set_border_width_all(1)
	box.set_corner_radius_all(16)
	box.content_margin_left = 20.0
	box.content_margin_right = 20.0
	box.content_margin_top = 7.0
	box.content_margin_bottom = 7.0
	var hint := Label.new()
	hint.text = RELIEF_HINT
	hint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hint.add_theme_stylebox_override("normal", box)
	hint.add_theme_font_size_override("font_size", 17)
	hint.add_theme_color_override("font_color", Color(1.0, 0.90, 0.72))
	hint.set_anchors_and_offsets_preset(Control.PRESET_CENTER_TOP)
	hint.grow_horizontal = Control.GROW_DIRECTION_BOTH
	hint.offset_top = 152.0          # under the dispatch banner and the radio subtitles
	_relief_layer.add_child(hint)


# --- Fire damage ------------------------------------------------------------------------------------------------
# Parked in fire the rig fails in the order real ones do: paint blisters, tires burst, the cab alarm sounds, the engine
# stalls, and at last the rig itself burns. Water stops it at any stage; only repair_fire_damage() undoes it.

func apply_fire_damage(flux_kwm2: float, flame_contact: bool, delta: float, source_pos: Vector3 = Vector3.ZERO) -> void:
	## Call every tick for each fire heating the rig. flux_kwm2: radiant flux at the hull. Ignored below FIRE_FLUX_MIN
	## unless flames touch the rig. source_pos (world) decides which tires go first; ZERO = unknown.
	if delta <= 0.0 or not is_finite(flux_kwm2) or (flux_kwm2 < FIRE_FLUX_MIN and not flame_contact):
		return
	if source_pos != Vector3.ZERO and source_pos.is_finite():
		_heat_from = _rig_xf().affine_inverse() * source_pos
	_heat_rig(maxf(flux_kwm2, 0.0) + (FLAME_CONTACT_KW if flame_contact else 0.0), delta)


func apply_water_cooling(delta: float) -> void:
	## Call every tick a hose stream lands on the rig.
	if delta <= 0.0:
		return
	_wet_t = 0.7
	hull_temp_c = move_toward(lerpf(hull_temp_c, HULL_AMBIENT_C, 1.0 - exp(-delta / 2.2)), HULL_AMBIENT_C, 12.0 * delta)
	if apparatus_on_fire:
		_fire_intensity -= 0.28 * delta
		if _fire_intensity <= 0.04:
			_extinguish_rig()
	_update_overheat_alarm()


func repair_fire_damage() -> void:
	## Factory fresh: paint, tires, engine, crash damage, and every flame, smoke & sound node gone.
	_clear_crash_damage()
	fire_damage_pct = 0.0
	hull_temp_c = HULL_AMBIENT_C
	tires_blown.fill(false)
	cab_overheat_alarm = false
	drivetrain_disabled = false
	apparatus_on_fire = false
	_fire_intensity = 0.0
	_fire_age = 0.0
	_heat_from = Vector3.INF
	_exposed_t = 0.0
	_wet_t = 0.0
	_pop_cool = 0.0
	_tire_drop.fill(0.0)
	_tire_drop_vel.fill(0.0)
	if _sag_live:
		_sag_live = false
		_sag = Vector3.ZERO
	var body_pitch := _susp_pitch_out + _jolt.x
	var body_roll := _susp_roll_out + _jolt.y
	var body_heave := _susp_heave_out + _tank_ride_height_m
	visual_pivot.position.y = body_heave
	_pose_suspension_wheels(body_pitch, body_roll, body_heave)
	_strip_scorch()
	_scorch_mat = null
	_free_fire_fx()
	_update_dash_override()
	_refresh_dash_readout()


## Undoes everything fire and crashes have done to the rig, where it stands: dents, glass, lamps, tires, tilt, steam, fire, engine.
func repair_apparatus() -> void:
	repair_fire_damage()
	clear_impact_state()


## The relief engine: a sound rig on open road.
func reset_engine9() -> void:
	reset_to_clear_road()


func get_fire_damage_state() -> Dictionary:
	var stage := "SOUND"
	if apparatus_on_fire: stage = "ON FIRE"
	elif drivetrain_disabled: stage = "DRIVETRAIN DISABLED"
	elif cab_overheat_alarm: stage = "CAB OVERHEAT"
	elif get_blown_tire_count() > 0: stage = "TIRES BLOWN"
	elif fire_damage_pct >= SCORCH_PCT: stage = "PAINT BLISTERED"
	elif hull_temp_c > 60.0: stage = "HEATING"
	return {
		"fire_damage_pct": fire_damage_pct, "hull_temp_c": hull_temp_c, "tires_blown": tires_blown.duplicate(),
		"tires_blown_count": get_blown_tire_count(), "cab_overheat_alarm": cab_overheat_alarm,
		"drivetrain_disabled": drivetrain_disabled, "apparatus_on_fire": apparatus_on_fire, "stage": stage,
		"paint_scorch": _scorch_level(), "corner_drop_m": Array(_tire_drop), "speed_cap_mps": _tire_cap(),
		"fire_intensity": _fire_intensity, "hrr_kw": RIG_HRR_KW * _fire_intensity, "fire_pos": get_rig_fire_pos(), "being_cooled": _wet_t > 0.0,
	}


func get_blown_tire_count() -> int:
	return tires_blown.count(true)


func get_rig_fire_pos() -> Vector3:
	return _rig_xf() * HOOD_POS


func get_hull_distance(world_pos: Vector3) -> float:
	## Metres from a point to the nearest part of the rig, 0 inside it. For the flux and flame contact of a fire.
	var p := _rig_xf().affine_inverse() * world_pos
	return p.distance_to(p.clamp(Vector3(-HULL_HALF_WID, 0.0, -HULL_HALF_LEN), Vector3(HULL_HALF_WID, 3.05, HULL_HALF_LEN)))


static func fire_equilibrium_c(load_kwm2: float) -> float:
	## Temperature sheet metal settles at under a heat load: radiative balance, less 15% carried off by the air.
	var t4 := pow(298.0, 4.0) + 0.9 * maxf(load_kwm2, 0.0) * 1000.0 / (0.85 * 5.67e-8)
	return HULL_AMBIENT_C + (pow(t4, 0.25) - 298.0) * 0.85


static func corner_sag_plane(drop: PackedFloat32Array, axle_base: float, track: float) -> Vector3:
	## Attitude of a body whose FL, FR, RL, RR corners came down by `drop` metres, as (pitch, roll, heave). A body is
	## stiff, so one flat corner also lifts the opposite one a little.
	var total := drop[0] + drop[1] + drop[2] + drop[3]
	var most := maxf(maxf(drop[0], drop[1]), maxf(drop[2], drop[3]))
	if most < 0.0001:
		return Vector3.ZERO
	var gain := lerpf(4.0 / 3.0, 1.0, clampf(total / most - 1.0, 0.0, 1.0))
	var front := (drop[0] + drop[1] - drop[2] - drop[3]) * 0.5 * gain
	var right := (drop[1] + drop[3] - drop[0] - drop[2]) * 0.5 * gain
	return Vector3(atan(-front / axle_base), atan(-right / track), -total * 0.25 * gain)


func _rig_xf() -> Transform3D:
	return global_transform if is_inside_tree() else transform


func _wheel_local(i: int) -> Vector3:
	return Vector3(-HALF_TRACK_M if i % 2 == 0 else HALF_TRACK_M, 0.5, -AXLE_FRONT_M if i < 2 else AXLE_REAR_M)


func _heat_rig(load_kwm2: float, delta: float) -> void:
	_exposed_t = 0.35
	if _baked.is_empty() and _bake_task < 0:
		_bake_task = WorkerThreadPool.add_task(_bake_fire_assets)
	var wet := _wet_t > 0.0
	var goal := fire_equilibrium_c(load_kwm2 * (0.1 if wet else 1.0))
	if goal > hull_temp_c:
		hull_temp_c += (goal - hull_temp_c) * (1.0 - exp(-delta / HULL_TAU_S))
	if not wet:
		fire_damage_pct = minf(100.0, fire_damage_pct + minf(load_kwm2 * FIRE_PCT_PER_KJ, FIRE_PCT_RATE_MAX) * delta)
		_pop_cool -= delta
		_advance_fire_damage()
	_update_overheat_alarm()


func _advance_fire_damage() -> void:
	if fire_damage_pct >= SCORCH_PCT and _scorch_mat == null:
		_start_scorch()
	var due := 0
	for pct in TIRE_POP_PCT:
		due += int(fire_damage_pct >= pct)
	if due > get_blown_tire_count() and _pop_cool <= 0.0:
		_pop_cool = 0.45
		_blow_tire(_hottest_tire())
	if fire_damage_pct >= STALL_PCT:
		_stall_engine()
	if fire_damage_pct >= IGNITE_PCT and hull_temp_c >= IGNITE_C and not apparatus_on_fire and _fire_age < RIG_FIRE_FUEL_S:
		apparatus_on_fire = true
		_fire_intensity = 0.35
		apparatus_ignited.emit(get_rig_fire_pos())


func _stall_engine() -> void:
	if drivetrain_disabled:
		return
	drivetrain_disabled = true
	_drive_accel = 0.0
	if audio_mgr:                  # has to run after us for the dead engine to stay silent, see _update_fire_damage()
		audio_mgr.process_priority = maxi(audio_mgr.process_priority, process_priority + 1)
	_play_fire_sfx("stall", HOOD_POS, 2.0)
	_update_dash_override()


func _hottest_tire() -> int:
	var best := -1
	var best_d := INF
	for i in range(4):
		if tires_blown[i]:
			continue
		var w := _wheel_local(i)
		var d := float(i) if not _heat_from.is_finite() else Vector2(w.x - _heat_from.x, w.z - _heat_from.z).length()
		if d < best_d:
			best_d = d
			best = i
	return best


func _blow_tire(i: int) -> void:
	if i < 0 or tires_blown[i]:
		return
	tires_blown[i] = true
	_sag_live = true
	var at := _wheel_local(i)
	_jolt_vel += Vector2(-0.16 if i < 2 else 0.16, 0.20 if i % 2 == 0 else -0.20)
	_play_fire_sfx("pop", at, 12.0)
	if _fx.has("puff"):
		var puff := _fx["puff"] as CPUParticles3D
		puff.position = at + Vector3(signf(at.x) * 0.35, -0.15, 0.0)
		puff.direction = Vector3(signf(at.x), 0.5, 0.0)
		puff.restart()
	tire_blown.emit(i, _rig_xf() * at)


func _extinguish_rig() -> void:
	apparatus_on_fire = false
	_fire_intensity = 0.0
	apparatus_extinguished.emit(get_rig_fire_pos())


func _update_overheat_alarm() -> void:
	var hot := hull_temp_c >= OVERHEAT_C or (fire_damage_pct >= OVERHEAT_PCT and hull_temp_c >= OVERHEAT_CLEAR_C)
	if hot and not cab_overheat_alarm:
		cab_overheat_alarm = true
		_buzz_t = 0.0
		_update_dash_override()
		_refresh_dash_readout()
		cab_overheat_triggered.emit(hull_temp_c)
	elif cab_overheat_alarm and hull_temp_c < OVERHEAT_CLEAR_C:
		cab_overheat_alarm = false
		_update_dash_override()
		_refresh_dash_readout()


func _update_fire_damage(delta: float) -> void:
	## Per frame: the rig's own fire, cooling in still air, and everything seen & heard.
	_wet_t = maxf(0.0, _wet_t - delta)
	_exposed_t = maxf(0.0, _exposed_t - delta)
	if apparatus_on_fire:
		_fire_age += delta
		if _fire_age > RIG_FIRE_FUEL_S:
			_fire_intensity -= 0.03 * delta
		elif _wet_t <= 0.0:
			_fire_intensity = minf(1.0, _fire_intensity + 0.06 * delta)
		if _fire_intensity <= 0.03:
			_extinguish_rig()
		else:
			_heat_rig(FLAME_CONTACT_KW + 30.0 * _fire_intensity, delta)
	elif _exposed_t <= 0.0 and hull_temp_c > HULL_AMBIENT_C:
		hull_temp_c = lerpf(hull_temp_c, HULL_AMBIENT_C, 1.0 - exp(-delta / 55.0))
		_update_overheat_alarm()
	if drivetrain_disabled and audio_mgr:
		audio_mgr.engine_audible_gain = 0.0       # main sets it each frame from the distance to an idling engine
	if _scorch_mat != null:
		_paint_scorch()
	if _fx_root != null:
		_update_fire_fx()
		_update_crash_fx(delta)
		_feed_buzzer(delta)


# Flat tires

func _flat_tire_steer(steer_in: float, delta: float) -> float:
	## A flat drags its corner back: the rig pulls toward it, hard from the steer axle, and answers the wheel less.
	var n := get_blown_tire_count()
	if n == 0:
		return steer_in
	var rolling := clampf(absf(speed_mps) / 3.0, 0.0, 1.0)
	_flap_phase = fmod(_flap_phase + speed_mps * delta / 0.46, TAU)
	var pull := 0.22 * (float(tires_blown[0]) - float(tires_blown[1])) + 0.10 * (float(tires_blown[2]) - float(tires_blown[3]))
	pull += sin(_flap_phase) * 0.035 * n
	return clampf(steer_in * (1.0 - 0.10 * n) + pull * rolling, -1.0, 1.0)


func _update_tire_sag(delta: float) -> void:
	for i in range(4):
		var s := spring_step(_tire_drop[i], _tire_drop_vel[i], TIRE_DROP_M if tires_blown[i] else 0.0, 17.0, 0.42, delta)
		_tire_drop[i] = s.x
		_tire_drop_vel[i] = s.y
	_sag = corner_sag_plane(_tire_drop, AXLE_FRONT_M + AXLE_REAR_M, HALF_TRACK_M * 2.0)


func _pose_suspension_wheels(body_pitch: float, body_roll: float, body_heave: float) -> void:
	## Engine9Compartments owns wheel roll & Ackermann steer; we own vertical suspension travel & flat-tire squash.
	## Compensating Steer_* height for visual_pivot's sprung pitch, roll and heave keeps every tire planted cleanly
	## on the asphalt while the heavy 19.5-ton Pierce body dives, squats, leans and breathes over the wheel arches.
	if visual_pivot == null:
		return
	if not is_instance_valid(_compartments_ref):
		_compartments_ref = visual_pivot.get_node_or_null(^"Engine9_Compartments")
		if _compartments_ref == null:
			return
		for i in range(4):
			_wheel_nodes[i] = _compartments_ref.get_node_or_null("Steer_" + WHEEL_IDS[i]) as Node3D
	var cos_p := cos(body_pitch)
	var sin_p := sin(body_pitch)
	var cos_r := cos(body_roll)
	var sin_r := sin(body_roll)
	var inv_cos := 1.0 / maxf(cos_p * cos_r, 0.85)
	for i in range(4):
		var w := _wheel_nodes[i]
		if not is_instance_valid(w):
			w = _compartments_ref.get_node_or_null("Steer_" + WHEEL_IDS[i]) as Node3D
			_wheel_nodes[i] = w
			if w == null:
				continue
		if not _wheel_rest_y.has(w):
			_wheel_rest_y[w] = w.position.y
		var y_rest: float = float(_wheel_rest_y[w])
		var wx := w.position.x + (signf(w.position.x) * WHEEL_KINGPIN_M if i < 2 else 0.0)
		var wz := w.position.z
		# Exact inverse of visual_pivot YXZ sprung rotation (R_x(body_pitch) * R_z(body_roll)) + body_heave
		var y_local := (y_rest - _tire_drop[i] - body_heave - wx * sin_r * cos_p + wz * sin_p) * inv_cos
		w.position.y = clampf(y_local, maxf(0.25, y_rest - 0.22), y_rest + 0.20)
		var flat := clampf(_tire_drop[i] / TIRE_DROP_M, 0.0, 1.2)
		w.scale = Vector3(1.0 + 0.13 * flat, 1.0 - 0.14 * flat, 1.0)


func _pose_flat_wheels() -> void:
	_pose_suspension_wheels(_susp_pitch_out + _jolt.x + _sag.x, _susp_roll_out + _jolt.y + _sag.y, _susp_heave_out + _tank_ride_height_m + _sag.z)


# Paint

func _scorch_level() -> float:
	return clampf((fire_damage_pct - SCORCH_PCT + 4.0) / 60.0, 0.0, 1.0) if fire_damage_pct >= SCORCH_PCT else 0.0


func _start_scorch() -> void:
	## One matte, blistered soot coat over everything on the outside. An overlay, so the clearcoat shader, the livery and
	## the bays cut by Engine9Compartments keep their own materials and come back untouched.
	_join_bake()
	_scorch_mat = _make_scorch_material()
	for root: Node in [exterior_pierce, visual_pivot.get_node_or_null(^"PFR_Engine9_LiveryKit"), visual_pivot.get_node_or_null(^"Engine9_Compartments")]:
		if root == null:
			continue
		var nodes := root.find_children("*", "GeometryInstance3D", true, false)
		nodes.append(root)
		for n in nodes:
			var gi := n as GeometryInstance3D
			if (gi is MeshInstance3D or gi is MultiMeshInstance3D) and gi.material_overlay == null and gi.get_aabb().get_longest_axis_size() > 0.35:
				gi.material_overlay = _scorch_mat
				_scorched.append(gi)
	_paint_scorch()
	_build_fire_fx()


func _strip_scorch() -> void:
	for gi: Variant in _scorched:
		if is_instance_valid(gi) and (gi as GeometryInstance3D).material_overlay == _scorch_mat:
			(gi as GeometryInstance3D).material_overlay = null
	_scorched.clear()


func _paint_scorch() -> void:
	var k := _scorch_level()
	var c := Color(0.34, 0.20, 0.13).lerp(Color(0.055, 0.050, 0.047), smoothstep(0.0, 0.6, k))
	c.a = lerpf(0.10, 0.97, pow(k, 0.7))
	if not c.is_equal_approx(_scorch_mat.albedo_color):
		_scorch_mat.albedo_color = c


func _bake_fire_assets() -> void:
	## Worker thread.
	var out := {"pop": _bake_sfx("pop"), "stall": _bake_sfx("stall"), "hiss": _bake_sfx("hiss"), "crunch": _bake_sfx("crunch"), "knock": _bake_sfx("knock")}
	out.merge(_bake_scorch_images())
	_baked = out


func _join_bake() -> void:
	if _bake_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_bake_task)
		_bake_task = -1
	elif _baked.is_empty():
		_bake_fire_assets()


static func _bake_scorch_images() -> Dictionary:
	const SIZE := 128
	var noise := FastNoiseLite.new()
	noise.seed = 909
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.fractal_octaves = 4
	noise.frequency = 0.035
	var height := noise.get_seamless_image(SIZE, SIZE)
	var soot := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RGBA8)
	for y in range(SIZE):
		for x in range(SIZE):
			var h := height.get_pixel(x, y).r
			var ash := lerpf(0.45, 1.0, h)
			soot.set_pixel(x, y, Color(ash, ash, ash, lerpf(0.62, 1.0, smoothstep(0.25, 0.65, 1.0 - h))))
	soot.generate_mipmaps()
	height.convert(Image.FORMAT_RGBA8)
	height.bump_map_to_normal_map(5.0)
	height.generate_mipmaps()
	return {"soot": soot, "bumps": height}


func _make_scorch_material() -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.resource_name = "Engine9_ScorchedPaint"
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.albedo_texture = ImageTexture.create_from_image(_baked["soot"])
	m.roughness = 0.95
	m.metallic = 0.0
	m.metallic_specular = 0.15
	m.normal_enabled = true
	m.normal_texture = ImageTexture.create_from_image(_baked["bumps"])
	m.normal_scale = 1.4
	m.uv1_triplanar = true
	m.uv1_scale = Vector3.ONE * 0.9
	return m


# Smoke, flames & steam

func _build_fire_fx() -> void:
	if _fx_root != null:
		return
	_fx_root = Node3D.new()
	_fx_root.name = "FireDamageFX"
	visual_pivot.add_child(_fx_root)
	var wheels := PackedVector3Array()
	for i in range(4):
		var w := _wheel_local(i)
		wheels.append(Vector3(signf(w.x) * 1.16, 0.85, w.z))
	var smoke := _fx_quad(false)
	var flame := _fx_quad(true)
	var grey := Color(0.20, 0.20, 0.21, 0.42)
	var black := Color(0.045, 0.043, 0.045, 0.85)
	_fx["hood_smoke"] = _emitter("HoodSmoke", smoke, 30, 3.6, grey, Vector2(0.6, 2.0), Vector2(0.7, 1.7), HOOD_POS, Vector3(0.85, 0.15, 0.08))
	_fx["well_smoke"] = _emitter("WheelWellSmoke", smoke, 32, 3.0, grey.darkened(0.45), Vector2(0.4, 1.5), Vector2(0.5, 1.3), Vector3.ZERO, Vector3.ZERO, wheels)
	_fx["bay_smoke"] = _emitter("EngineBaySmoke", smoke, 60, 5.0, black, Vector2(1.3, 4.2), Vector2(1.4, 2.9), HOOD_POS + Vector3(0.0, 0.5, 0.0), Vector3(0.95, 0.3, 0.15))
	_fx["tire_smoke"] = _emitter("TireSmoke", smoke, 56, 4.6, black, Vector2(0.9, 3.2), Vector2(1.2, 2.4), Vector3(0.0, 0.6, 0.0), Vector3.ZERO, wheels)
	_fx["hood_flames"] = _emitter("HoodFlames", flame, 64, 0.8, Color.WHITE, Vector2(0.8, 2.0), Vector2(0.9, 2.3), HOOD_POS, Vector3(0.95, 0.35, 0.10))
	_fx["tire_flames"] = _emitter("TireFlames", flame, 64, 0.7, Color.WHITE, Vector2(0.5, 1.4), Vector2(0.7, 1.7), Vector3(0.0, -0.35, 0.0), Vector3.ZERO, wheels)
	_fx["steam"] = _emitter("Steam", smoke, 48, 1.9, Color(0.93, 0.95, 0.97, 0.55), Vector2(0.8, 2.6), Vector2(1.0, 2.8), Vector3(0.0, 1.5, -0.6), Vector3(1.25, 0.8, 4.0))
	var puff := _emitter("TireBurst", smoke, 26, 1.7, Color(0.05, 0.05, 0.052, 0.85), Vector2(0.5, 1.9), Vector2(2.0, 5.5), Vector3.ZERO, Vector3.ONE * 0.12)
	puff.one_shot = true
	puff.explosiveness = 0.96
	puff.spread = 58.0
	puff.damping_min = 2.5
	puff.damping_max = 4.0
	_fx["puff"] = puff
	var light := OmniLight3D.new()
	light.name = "RigFireLight"
	light.position = HOOD_POS + Vector3(0.0, 0.9, -0.5)
	light.light_color = Color(1.0, 0.55, 0.20)
	light.omni_range = 17.0
	light.light_cull_mask = 0xFFFFFFFB
	light.shadow_enabled = false
	light.visible = false
	_fx_root.add_child(light)
	_fx["light"] = light
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = SFX_RATE
	gen.buffer_length = 0.2
	_fx["buzzer"] = _speaker("CabOverheatBuzzer", gen, Vector3(-0.62, 1.78, -3.93), 3.5, 35.0)
	_fx["pop"] = _speaker("TirePop", _baked["pop"], Vector3.ZERO, 22.0, 320.0)
	_fx["stall"] = _speaker("EngineStall", _baked["stall"], Vector3.ZERO, 9.0, 120.0)
	_fx["hiss"] = _speaker("SteamHiss", _baked["hiss"], Vector3.ZERO, 8.0, 90.0)
	# Crash damage
	var grille := HOOD_POS + Vector3(0.0, 0.05, -0.12)
	var jet := _emitter("RadiatorSteam", smoke, 84, 3.0, Color(0.95, 0.96, 0.98, 0.62), Vector2(0.8, 3.2), Vector2(1.6, 4.4), grille, Vector3(0.70, 0.28, 0.08))
	jet.direction = Vector3(0.0, 0.8, -0.6)
	jet.spread = 26.0
	_fx["crash_steam"] = jet
	_fx["crash_smoke"] = _emitter("CrumpledHoodSmoke", smoke, 44, 4.2, Color(0.34, 0.34, 0.35, 0.50), Vector2(0.8, 2.8), Vector2(0.9, 2.2), grille + Vector3(0.0, 0.45, 0.15), Vector3(0.90, 0.15, 0.20))
	_fx["crash_oil"] = _emitter("BurningOilSmoke", smoke, 56, 4.8, Color(0.05, 0.048, 0.05, 0.80), Vector2(1.0, 3.6), Vector2(1.1, 2.6), grille + Vector3(0.0, -0.25, 0.25), Vector3(0.80, 0.20, 0.25))
	var sparks := _emitter("CrashSparks", flame, 72, 0.9, Color(1.0, 0.72, 0.30, 1.0), Vector2(0.03, 0.10), Vector2(4.0, 12.0), HOOD_POS, Vector3.ONE * 0.18)
	sparks.one_shot = true
	sparks.explosiveness = 0.94
	sparks.spread = 62.0
	sparks.gravity = Vector3(0.0, -9.8, 0.0)
	_fx["crash_sparks"] = sparks
	_fx["crunch"] = _speaker("CrashCrunch", _baked["crunch"], Vector3.ZERO, 16.0, 260.0)
	_fx["knock"] = _speaker("RodKnock", _baked["knock"], Vector3.ZERO, 6.0, 70.0)


func _free_fire_fx() -> void:
	if _fx_root != null:
		for key: String in _fx:
			if _fx[key] is AudioStreamPlayer3D:
				(_fx[key] as AudioStreamPlayer3D).stop()
		_fx_root.queue_free()
	_fx_root = null
	_fx.clear()


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE:       # before the shells that wear it are freed
		_strip_scorch()


func _exit_tree() -> void:
	if _dent_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_dent_task)
		_dent_task = -1
	if _bake_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_bake_task)
		_bake_task = -1
	for key: String in _fx:
		if _fx[key] is AudioStreamPlayer3D:
			(_fx[key] as AudioStreamPlayer3D).stop()


func _fx_quad(is_flame: bool) -> QuadMesh:
	if crash_physics != null and crash_physics._flame_mesh != null:     # same look as the burning wrecks
		return crash_physics._flame_mesh if is_flame else crash_physics._smoke_mesh
	var fade := Gradient.new()
	fade.set_color(0, Color.WHITE)
	fade.set_color(1, Color(1.0, 1.0, 1.0, 0.0))
	fade.add_point(0.45, Color(1.0, 1.0, 1.0, 0.5))
	var tex := GradientTexture2D.new()
	tex.gradient = fade
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(0.5, 0.0)
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	m.vertex_color_use_as_albedo = true
	m.albedo_texture = tex
	m.roughness = 1.0
	if is_flame:
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		m.vertex_color_is_srgb = true
	var q := QuadMesh.new()
	q.size = Vector2(0.62, 1.0) if is_flame else Vector2.ONE
	q.material = m
	return q


func _emitter(nm: String, mesh: Mesh, amount: int, life: float, tint: Color, size: Vector2, speed: Vector2, at: Vector3, box: Vector3,
		points: PackedVector3Array = PackedVector3Array()) -> CPUParticles3D:
	## tint WHITE = flames, which bring their own colours.
	var flames := tint == Color.WHITE
	var e := CPUParticles3D.new()
	e.name = nm
	e.emitting = false
	e.mesh = mesh
	e.amount = amount
	e.lifetime = life
	e.lifetime_randomness = 0.35
	e.local_coords = false
	if points.is_empty():
		e.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
		e.emission_box_extents = box
	else:
		e.emission_shape = CPUParticles3D.EMISSION_SHAPE_POINTS
		e.emission_points = points
	e.direction = Vector3.UP
	e.spread = 10.0 if flames else 17.0
	e.gravity = Vector3(0.3, 2.3, 0.1) if flames else Vector3(0.40, 0.75, 0.14)
	e.initial_velocity_min = speed.x
	e.initial_velocity_max = speed.y
	e.angle_min = -14.0 if flames else -180.0
	e.angle_max = 14.0 if flames else 180.0
	e.scale_amount_min = size.x
	e.scale_amount_max = size.y
	var grow := Curve.new()
	grow.add_point(Vector2(0.0, 0.45 if flames else 0.25))
	if flames:
		grow.add_point(Vector2(0.3, 1.0))
	grow.add_point(Vector2(1.0, 0.25 if flames else 1.0))
	e.scale_amount_curve = grow
	var ramp := Gradient.new()
	if flames:
		ramp.set_color(0, Color(1.0, 0.92, 0.55, 0.0))
		ramp.set_color(1, Color(0.60, 0.10, 0.02, 0.0))
		ramp.add_point(0.08, Color(1.0, 0.92, 0.55, 1.0))
		ramp.add_point(0.40, Color(1.0, 0.66, 0.26, 0.88))
		ramp.add_point(0.75, Color(0.95, 0.28, 0.06, 0.55))
	else:
		ramp.set_color(0, Color(tint, 0.0))
		ramp.set_color(1, Color(tint.lightened(0.08), 0.0))
		ramp.add_point(0.10, tint)
		ramp.add_point(0.55, Color(tint, tint.a * 0.6))
	e.color_ramp = ramp
	e.position = at
	e.layers = FX_LAYER
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	e.visibility_range_end = 300.0
	_fx_root.add_child(e)
	return e


func _update_fire_fx() -> void:
	var gassing := hull_temp_c > 105.0 or _exposed_t > 0.0
	var k := _fire_intensity
	_set_emitting("hood_smoke", gassing and not drivetrain_disabled)
	_set_emitting("well_smoke", gassing and not apparatus_on_fire)
	_set_emitting("bay_smoke", drivetrain_disabled and (gassing or apparatus_on_fire))
	_set_emitting("tire_smoke", apparatus_on_fire)
	_set_emitting("hood_flames", apparatus_on_fire)
	_set_emitting("tire_flames", apparatus_on_fire)
	_set_emitting("steam", _wet_t > 0.0 and hull_temp_c > 70.0)
	var light := _fx["light"] as OmniLight3D
	light.visible = apparatus_on_fire
	if apparatus_on_fire:
		for key: String in ["hood_flames", "tire_flames"]:
			var f := _fx[key] as CPUParticles3D
			var big := 1.0 if key == "hood_flames" else 0.7
			f.scale_amount_min = lerpf(0.4, 1.0, k) * big
			f.scale_amount_max = lerpf(0.9, 2.4, k) * big
		light.light_energy = (3.2 + 0.4 * sin(_strobe_timer * 13.0) + 0.3 * sin(_strobe_timer * 29.0 + 1.7)) * lerpf(0.4, 1.0, k)


func _set_emitting(key: String, on: bool) -> void:
	var e := _fx[key] as CPUParticles3D
	if e.emitting != on:
		e.emitting = on


# Sound

func _speaker(nm: String, stream: AudioStream, at: Vector3, unit: float, reach: float) -> AudioStreamPlayer3D:
	var p := AudioStreamPlayer3D.new()
	p.name = nm
	p.stream = stream
	p.position = at
	p.unit_size = unit
	p.max_distance = reach
	p.max_db = 6.0
	p.max_polyphony = 3
	_fx_root.add_child(p)
	return p


func _play_fire_sfx(key: String, at: Vector3, volume_db: float) -> void:
	if not _fx.has(key) or not is_inside_tree():
		return
	var p := _fx[key] as AudioStreamPlayer3D
	p.position = at
	p.volume_db = volume_db
	p.pitch_scale = randf_range(0.92, 1.08)
	p.play()


func _feed_buzzer(delta: float) -> void:
	## Three sharp beeps and a pause, over and over, until the cab has cooled. Also keeps the steam hissing.
	_hiss_cool -= delta
	if _wet_t > 0.0 and hull_temp_c > 100.0 and _hiss_cool <= 0.0:
		_hiss_cool = 0.6
		_play_fire_sfx("hiss", Vector3(0.0, 1.5, -2.5), 0.0)
	var p := _fx["buzzer"] as AudioStreamPlayer3D
	if not cab_overheat_alarm or not is_inside_tree():
		if p.playing:
			p.stop()
		return
	if not p.playing:
		p.play()
	var pb := p.get_stream_playback() as AudioStreamGeneratorPlayback
	if pb == null:
		return
	var n := pb.get_frames_available()
	var buf := PackedVector2Array()
	buf.resize(n)
	for i in range(n):
		_buzz_t += 1.0 / SFX_RATE
		if _buzz_t >= 0.95:
			_buzz_t -= 0.95
		var in_beep := fmod(_buzz_t, 0.19)
		var s := 0.0
		if _buzz_t < 0.57 and in_beep < 0.12:
			s = tanh(3.0 * sin(TAU * 2350.0 * _buzz_t)) * 0.45 * minf(1.0, minf(in_beep, 0.12 - in_beep) / 0.004)
		buf[i] = Vector2(s, s)
	pb.push_buffer(buf)


static func _bake_sfx(kind: String) -> AudioStreamWAV:
	var rng := RandomNumberGenerator.new()
	rng.seed = 909
	var n := int({"pop": 1.0, "stall": 2.1, "hiss": 0.9, "crunch": 1.5, "knock": 0.16}[kind] * SFX_RATE)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var low := 0.0
	var beat := 0.0
	var beat_age := 1.0
	for i in range(n):
		var t := float(i) / SFX_RATE
		var w := rng.randf_range(-1.0, 1.0)
		var s := 0.0
		if kind == "pop":
			# Shotgun crack, the thump of 100 psi letting go, then the last air rushing out
			low += (w - low) * 0.10
			s = tanh(w * exp(-t / 0.007) * 2.2 + low * exp(-t / 0.055) * 5.0 + sin(TAU * (48.0 * t + 1.1 * (1.0 - exp(-t / 0.03)))) * exp(-t / 0.085) * 1.5)
			s += (w - low) * 0.16 * exp(-t / 0.28) * minf(1.0, t / 0.03)
		elif kind == "stall":
			# Cylinders dropping out one after another, over escaping steam
			beat += 1.0 / SFX_RATE
			if beat >= lerpf(0.055, 0.26, pow(t / 1.7, 1.6)) and t < 1.6:
				beat = 0.0
				beat_age = 0.0
			beat_age += 1.0 / SFX_RATE
			low += (w - low) * 0.06
			s = (sin(TAU * 62.0 * beat_age) * 0.8 + low * 2.6) * exp(-beat_age / 0.035) + (w - low) * 0.10 * smoothstep(0.3, 1.2, t) * (1.0 - t / 2.1)
		elif kind == "crunch":
			# The slam, then sheet steel folding in ever smaller jerks, and glass and trim landing
			beat += 1.0 / SFX_RATE
			if beat >= lerpf(0.018, 0.11, t / 1.5) * (0.6 + 0.8 * beat_age) and t > 0.03:
				beat = 0.0
				beat_age = rng.randf()
			low += (w - low) * 0.12
			s = (sin(TAU * (41.0 * t + 0.9 * (1.0 - exp(-t / 0.04)))) * 1.7 + low * 4.0) * exp(-t / 0.13) + w * exp(-t / 0.012) * 1.4
			s += (low * 2.4 + sin(TAU * lerpf(310.0, 720.0, beat_age) * beat) * 0.35) * exp(-beat / 0.022) * exp(-t / 0.42) * 1.5
			s += (w - low) * 0.16 * smoothstep(0.15, 0.4, t) * exp(-(t - 0.15) / 0.35)
			s = tanh(s * 1.3)
		elif kind == "knock":
			low += (w - low) * 0.25
			s = (sin(TAU * 148.0 * t) * 0.9 + sin(TAU * 395.0 * t) * 0.45 + low * 0.9) * exp(-t / 0.018)
		else:
			low += (w - low) * 0.35
			s = (w - low) * 0.45 * sin(PI * t / 0.9)
		pcm.encode_s16(i * 2, int(clampf(s, -1.0, 1.0) * 31000.0))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SFX_RATE
	wav.data = pcm
	return wav
