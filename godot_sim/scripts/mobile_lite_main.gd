extends Node3D
## V12-PWA-MOBILE: Portland Fire Station 9 & FMA 09 — Ultra-Lean 60 FPS iPhone Lite WebGL2 Sandbox
##
## Engineered specifically for iOS Safari / Android Chrome PWA (< 140 MB Safari RAM, <= 22 MB .pck):
##   - Zero SystemFont, zero SubViewport, zero SSAO/SSR/VolumetricFog/Glow, zero blend_premul_alpha
##   - Standard GodotPhysics3D (CharacterBody3D + StaticBody3D) and WebGL2 gl_compatibility materials
##   - Everything visible is solid. Collider sizes were measured from the GLBs, not guessed (see COLLISION LAYERS below)
##   - Loads V14 `assets_mobile/` GLBs and the real 800 m district when packed, else the original assets + built-in block
##   - Real 1:1 Station 9 firehouse (auto-measured AABB ground datum -> flush at y = 0.0)
##   - Animated Bay 1 overhead roll-up door, curbside hydrants (68 PSI / 1,500 GPM), drivable Engine 9
##     w/ flashing strobes + SirenAudioSynthesizer, Chief C4 Command Rig w/ 1.45 m slide-out tray,
##     AMR Medic 309, animated TriMet Line 75 Bus, 6 Portland Craftsman houses (1713 SE 39th Ave live fire!)
##   - Full MobileTouchControls + PumpPanelController + RadialWheelAndGamepad + Day/Dusk/Night Rain cycle
##   - Turnouts, Scott SCBA On Air (4500 PSI), FLIR TIC thermal overlay, BOEC Dispatch & pressurized hose knockdown!

const CHAVEZ_X: float = -36.03
const WORLD_HALF_EXTENT: float = 126.0
const WORLD_CENTER_X: float = -20.0
const BAY1_DOOR_POS := Vector3(-17.47, 0.0, -4.55)
const BAY1_OPEN_HEIGHT: float = 4.05
const ENGINE9_SPAWN := Vector3(-24.15, 0.0, -4.55)       # Clear of the bay doorway, so it can be walked through
const CHIEF_C4_SPAWN := Vector3(-23.2, 0.0, -10.55)
const C4_TRAY_STOWED_Z: float = 1.79
const C4_TRAY_EXTEND_M: float = 1.45
const AMR_SPAWN := Vector3(-42.9, 0.0, -17.5)
const FIRE_TARGET_POS := Vector3(-57.5, 0.0, -6.3)  # 1713 SE 39th Ave — Classic Blue Craftsman
const PLAYER_SPAWN := Vector3(-28.4, 0.0, -7.8)

const VICTIM_NONE: int = 0       # No call yet
const VICTIM_TRAPPED: int = 1
const VICTIM_CARRIED: int = 2
const VICTIM_SAVED: int = 3

const WEATHER_DAY: int = 0
const WEATHER_DUSK: int = 1
const WEATHER_NIGHT_RAIN: int = 2
const WEATHER_NAMES: Array[String] = ["DAY", "DUSK", "NIGHT RAIN"]

const DOUBLE_TAP_FLY_MS: int = 380

# --- Collision layers (same bits as the desktop sim) ---
const L_GROUND: int = 1          # Floors, pads, ramps
const L_WALL: int = 2            # Buildings, roofs, doors
const L_VEHICLE: int = 4
const L_PLAYER: int = 8
const L_PROP: int = 16           # Hydrants, poles, trunks, furniture
const SKIN: float = 0.02
const L_RIG_ONLY: int = 32       # Stops Engine 9 where a firefighter can walk (porch steps)
const SOLID: int = L_GROUND | L_WALL | L_VEHICLE | L_PROP

# --- Player ---
const PLAYER_RADIUS: float = 0.34
const PLAYER_HEIGHT: float = 1.78
const PLAYER_CROUCH_HEIGHT: float = 1.36
const WALK_SPEED: float = 4.6
const SPRINT_SPEED: float = 7.8
const CROUCH_SPEED: float = 2.2
const CARRY_SPEED: float = 3.1
const JUMP_SPEED: float = 6.4

# --- Camera ---
const PITCH_LIMIT: float = deg_to_rad(68.0)
const CAM_STANDOFF: float = 0.26
const CAM_PROBE_RADIUS: float = 0.275     # The stand-off plus the sweep's own rounding
const CAM_EASE_OUT: float = 8.0           # 1/s
const CAM_SHOULDER: float = 0.52
const CAM_BACK: float = 3.5
const CAM_HIDE_BODY_M: float = 0.85       # Nearer than this the camera would look through the firefighter's head
const RIG_CAM_RECENTER_DELAY: float = 1.2

# --- Engine 9 (real Pierce proportions, as on desktop: the raw GLB is 3.9 m wide over the mirrors) ---
const RIG_SIZE := Vector3(2.58, 3.08, 9.40)
const RIG_WHEELBASE: float = 4.92
const RIG_REAR_AXLE: float = 2.47
const RIG_MAX_SPEED: float = 21.0
const RIG_BLOCKERS: int = L_WALL | L_VEHICLE | L_PROP | L_RIG_ONLY
const RIG_MAX_STEER: float = deg_to_rad(34.0)
const RIG_LAT_ACCEL: float = 4.6          # m/s^2: a tight turn leaving the bay, a lane change at speed
const ENTER_RIG_M: float = 4.5            # from the hull, not from its centre
const PUMP_PANEL_REACH_M: float = 2.6
const LDH_LENGTH_M: float = 45.0
## Hull boxes: [centre, size]. They reach down to the road, or a boot could be wedged under one.
const RIG_BOXES: Array = [
	[Vector3(0.0, 0.66, 0.0), Vector3(2.26, 1.20, 9.40)],         # Chassis, bumper to tailboard
	[Vector3(0.0, 2.08, 0.25), Vector3(2.26, 1.72, 8.88)],        # Cab and body, behind the sloped bumper
	[Vector3(0.0, 2.10, -3.90), Vector3(2.60, 0.46, 0.44)],       # Mirrors
]
const C4_BOXES: Array = [
	[Vector3(0.0, 0.66, 0.0), Vector3(2.04, 1.20, 5.96)],
	[Vector3(0.0, 1.66, 0.86), Vector3(2.04, 0.84, 4.16)],
]
const C4_TRAY_BOX: Array = [Vector3(0.0, 0.36, 0.0), Vector3(1.56, 0.72, 2.10)]
const AMR_BOXES: Array = [
	[Vector3(0.0, 0.705, 0.0), Vector3(2.38, 1.29, 6.76)],
	[Vector3(0.0, 1.98, 0.55), Vector3(2.38, 1.36, 5.52)],
]
const BUS_BOX: Array = [Vector3(0.0, 1.62, 0.0), Vector3(2.52, 2.86, 11.80)]     # Overall, for looking ahead
const BUS_BOXES: Array = [
	[Vector3(0.0, 0.405, 0.0), Vector3(2.44, 0.69, 11.80)],        # Down to the front bumper
	[Vector3(0.0, 1.89, 0.26), Vector3(2.52, 2.32, 11.28)],
]
const BUS_SPEED: float = 9.5
const BUS_BRAKE: float = 7.0

# --- Station 9, measured from station9_hero.glb. Every row: cx, cy, cz, sx, sy, sz (apron = 0) ---
const ST9_WALLS: Array = [
	# Apparatus bay: piers, doors and headers on the west front, repeated on the east side
	[-17.47, 3.44, -13.215, 0.50, 6.88, 1.51], [-17.47, 3.44, -7.41, 0.50, 6.88, 1.46], [-17.47, 3.44, -1.63, 0.50, 6.88, 1.50],
	[-17.47, 2.19, -10.30, 0.14, 4.38, 4.40],                    # Bay 2 front door, shut
	[-17.47, 5.62, -7.43, 0.50, 2.52, 13.08],                    # Header over both bays
	[3.14, 3.44, -13.215, 0.50, 6.88, 1.51], [3.14, 3.44, -7.41, 0.50, 6.88, 1.46], [3.14, 3.44, -1.63, 0.50, 6.88, 1.50],
	[3.14, 2.19, -10.30, 0.14, 4.38, 4.40],
	[3.14, 5.62, -7.43, 0.50, 2.52, 13.08],
	[-7.16, 3.44, -13.75, 21.06, 6.88, 0.46],                    # North wall
	# Bay / living wing wall with the crew door at x = -16.6 .. -15.5
	[-17.11, 3.44, -1.06, 1.02, 6.88, 0.36], [-6.10, 3.44, -1.06, 18.80, 6.88, 0.36], [-16.05, 4.60, -1.06, 1.10, 4.56, 0.36],
	# Living wing shell
	[-25.26, 3.84, 3.75, 0.50, 7.68, 9.38], [3.08, 3.84, 3.75, 0.50, 7.68, 9.38], [-11.09, 3.84, 8.22, 28.78, 7.68, 0.50],
	[-24.82, 3.84, -0.72, 1.32, 7.68, 0.44], [-18.06, 3.84, -0.72, 1.16, 7.68, 0.44],
	[-21.40, 1.69, -0.72, 5.60, 3.38, 0.16],                     # Lobby glass and doors, shut
	[-21.40, 0.20, -0.74, 5.60, 0.60, 0.50],                     # Sill under the lobby glass
	[-21.40, 5.53, -0.72, 5.60, 4.30, 0.44], [-7.10, 5.82, -0.72, 20.80, 3.72, 0.44],
	# Partitions
	[-17.60, 1.95, 1.00, 0.16, 3.90, 3.44], [-10.62, 1.95, 5.50, 0.18, 3.90, 5.00], [-3.19, 1.95, 5.10, 0.20, 3.90, 5.80],
	[-22.20, 1.95, 3.74, 5.42, 3.90, 0.28],
	[-21.50, 3.47, -2.09, 6.40, 0.20, 2.36],                     # Entry canopy
	# Pilasters and plinths proud of the north wall
	[-16.10, 2.27, -14.03, 0.56, 4.70, 0.20], [-12.35, 2.27, -14.03, 0.56, 4.70, 0.20], [-8.65, 2.27, -14.03, 0.56, 4.70, 0.20],
	[-4.95, 2.27, -14.03, 0.56, 4.70, 0.20], [-1.30, 2.27, -14.03, 0.56, 4.70, 0.20], [2.40, 2.27, -14.03, 0.56, 4.70, 0.20],
	# Second floor: bunk rooms are sealed in the model, so the corridor walls and the stair rails are what you meet
	[-11.13, 5.62, 2.70, 16.28, 3.06, 0.14], [-11.13, 5.62, 4.50, 16.28, 3.06, 0.14], [-19.20, 5.62, 3.70, 0.14, 3.06, 8.60],
	[-4.00, 5.62, 0.90, 0.14, 3.06, 3.60], [-4.00, 5.62, 6.30, 0.14, 3.06, 3.60], [1.00, 4.64, 1.20, 3.20, 1.06, 0.08],
	[1.90, 4.30, 0.87, 2.00, 1.80, 0.08],
	# Roof plant rooms
	[-1.80, 8.40, -1.35, 7.70, 1.56, 1.95], [-19.20, 8.52, 0.10, 4.80, 2.08, 2.30],
]
const ST9_FLOORS: Array = [
	[-7.17, -0.42, -7.42, 21.25, 1.00, 13.29], [-11.09, -0.42, 3.75, 28.98, 1.00, 9.58],   # Top at 0.08
	[-23.36, -0.47, -7.92, 11.54, 1.00, 14.29], [-27.25, -0.45, -2.50, 3.55, 1.00, 86.0], [-44.43, -0.45, -2.50, 2.80, 1.00, 86.0],
	[5.60, -0.46, -7.40, 4.60, 1.00, 13.00],
	[-12.26, 4.00, 3.75, 26.08, 0.20, 8.90], [1.90, 4.00, 5.20, 2.50, 0.20, 6.00],         # Second floor, open over the stairs
]
const ST9_PROPS: Array = [
	[-9.56, 1.07, -1.56, 11.20, 2.12, 0.66],                     # Turnout lockers
	[-2.50, 0.87, -1.60, 1.60, 1.60, 0.76], [-0.78, 0.97, -1.56, 1.32, 1.76, 0.26],
	[-12.50, 0.56, -13.12, 2.20, 0.98, 0.72], [-9.50, 0.50, -13.12, 2.80, 0.92, 0.80], [-5.00, 1.07, -13.07, 3.20, 2.00, 0.76],
	[-11.30, 1.13, 5.60, 0.95, 2.06, 1.66], [-13.20, 0.56, 7.65, 4.40, 0.94, 0.82], [-13.60, 0.56, 5.20, 2.60, 0.94, 1.06],
	[-20.20, 0.49, 6.10, 4.40, 0.82, 1.26], [-7.20, 0.52, 6.60, 3.40, 0.90, 0.94], [-9.20, 0.42, 4.60, 0.92, 0.70, 2.60],
	[-7.00, 0.33, 4.80, 1.50, 0.44, 0.86], [-7.00, 1.16, 1.36, 2.82, 2.18, 0.68], [-23.65, 0.60, 1.94, 1.22, 1.10, 1.64],
	[-24.40, 1.03, 0.20, 0.76, 1.86, 1.40], [-19.20, 0.63, 0.40, 2.40, 1.06, 0.66],
	[1.30, 0.72, 3.60, 2.00, 1.28, 0.86], [1.30, 0.72, 5.00, 2.00, 1.28, 0.86], [-1.30, 0.80, 6.60, 1.34, 1.46, 1.30],
	[-21.80, 0.58, 5.15, 0.46, 1.00, 0.46], [-20.70, 0.58, 5.15, 0.46, 1.00, 0.46], [-19.60, 0.58, 5.15, 0.46, 1.00, 0.46], [-18.50, 0.58, 5.15, 0.46, 1.00, 0.46],
	[-21.80, 0.58, 7.05, 0.46, 1.00, 0.46], [-20.70, 0.58, 7.05, 0.46, 1.00, 0.46], [-19.60, 0.58, 7.05, 0.46, 1.00, 0.46], [-18.50, 0.58, 7.05, 0.46, 1.00, 0.46],
	[-1.30, 1.53, 6.60, 2.20, 0.50, 0.50], [-1.30, 0.35, 6.60, 0.46, 0.52, 1.50],
	[0.66, 1.33, -1.24, 0.90, 0.70, 0.12], [2.88, 5.90, 8.02, 0.94, 3.60, 0.94],
	[-0.50, 4.50, 5.40, 3.80, 0.82, 1.40], [2.75, 5.74, 5.40, 0.08, 1.28, 2.80],   # Second floor table, screen and stools
	[-1.90, 4.34, 4.40, 0.46, 0.48, 0.46], [-0.50, 4.34, 4.40, 0.46, 0.48, 0.46], [0.90, 4.34, 4.40, 0.46, 0.48, 0.46],
	[-1.90, 4.34, 6.40, 0.46, 0.48, 0.46], [-0.50, 4.34, 6.40, 0.46, 0.48, 0.46], [0.90, 4.34, 6.40, 0.46, 0.48, 0.46],
	[-26.20, 0.26, 3.80, 1.10, 0.60, 8.80],                      # Front planter
	[-26.86, 1.22, 13.50, 0.10, 2.44, 3.20], [-27.58, 2.42, 13.50, 1.76, 0.14, 3.40], [-27.23, 0.26, 13.50, 0.56, 0.52, 2.40],
]
## Posts: x, z, radius, height
const ST9_POSTS: Array = [
	[-24.40, -3.05, 0.11, 3.40], [-18.60, -3.05, 0.11, 3.40], [-26.20, -2.15, 0.38, 0.46], [-26.20, -2.15, 0.07, 10.0],
	[-18.25, -12.80, 0.10, 0.98], [-18.25, -7.80, 0.10, 0.98], [-18.25, -7.05, 0.10, 0.98], [-18.25, -2.05, 0.10, 0.98],
	[3.91, -12.80, 0.10, 0.98], [3.91, -7.80, 0.10, 0.98], [3.91, -7.05, 0.10, 0.98], [3.91, -2.05, 0.10, 0.98],
	[-28.28, 11.95, 0.06, 2.42], [-28.28, 15.05, 0.06, 2.42], [-28.48, 11.30, 0.06, 2.80], [-28.48, 18.50, 0.12, 8.40],
	[-28.38, -17.80, 0.18, 7.40], [-26.86, 11.95, 0.06, 2.42], [-26.86, 15.05, 0.06, 2.42], [1.50, -2.03, 0.08, 7.40],
]
## Trunks baked into the full Station 9 GLB. The mobile pack leaves the trees out.
const ST9_TREES: Array = [
	[-21.5, 13.2, 0.34], [2.5, 12.8, 0.46], [10.5, 12.5, 0.50], [8.8, -15.6, 0.39], [-7.5, -16.2, 0.26], [-48.5, -29.5, 0.50],
	[-47.5, 6.5, 0.45], [-27.8, 11.8, 0.36], [20.5, -11.5, 0.52], [22.5, -2.0, 0.56], [19.5, 7.0, 0.47], [26.0, 3.5, 0.56],
]
## Cesar Apartments (three wings) and the craftsman next door, both part of the Station 9 GLB
const ST9_NEIGHBOURS: Array = [
	[-2.70, 4.40, -62.65, 49.80, 9.30, 10.90], [-21.50, 4.40, -40.90, 12.20, 9.30, 32.80], [16.20, 4.40, -37.95, 12.04, 9.30, 38.76],
	[-8.20, 2.34, 23.00, 18.00, 4.68, 8.60], [-8.20, 0.0, 23.00, 19.80, 1.04, 9.30], [-18.26, 0.76, 23.00, 2.50, 1.52, 6.22],
	[-18.30, 3.87, 23.00, 2.60, 0.25, 6.60],
]
const ST9_NEIGHBOUR_POSTS: Array = [
	[-19.26, 20.50, 0.25, 3.80], [-19.26, 25.76, 0.25, 3.80], [-2.5, -36.0, 0.26, 4.0], [-2.0, -44.0, 0.29, 4.0], [-11.5, -25.0, 0.25, 4.0],
]
## Gable roofs: cx, cz, ridge length, half span, eave height, rise, ridge runs along Z
const ST9_ROOFS: Array = [
	[-7.17, -7.43, 22.05, 7.045, 6.87, 1.40, false], [-11.09, 3.75, 29.88, 5.24, 7.67, 1.70, false],
	[-2.70, -62.65, 50.80, 5.95, 9.03, 2.00, false], [-21.50, -41.35, 34.70, 6.60, 9.03, 2.00, true],
	[16.20, -38.40, 40.60, 6.50, 9.03, 2.00, true], [-8.20, 23.00, 19.20, 4.90, 4.68, 2.15, false],
]

# --- 1713 SE 39th Ave, in the house's own frame: front door faces +X ---
const HOUSE_FLOOR_Y: float = 0.70
const HOUSE_DOOR_HALF_W: float = 0.66
const HOUSE_DOOR_TOP: float = 2.86
const HOUSE_WALL_T: float = 0.22
const VICTIM_LOCAL := Vector3(-2.7, HOUSE_FLOOR_Y, -2.9)
const VICTIM_HANDOFF_M: float = 3.6        # from the ambulance body

# --- Real 800 m district (V14-A4). Optional. ---
const DISTRICT_GLB := "res://assets_mobile/portland_800m_mobile.glb"
const DISTRICT_JSON := "res://assets_mobile/portland_800m_mobile_data.json"
const DISTRICT_DROP_M: float = 0.025      # Its roads sit just over Station 9's own asphalt
## Lots that Station 9's GLB or the fire house already fill: x0, z0, x1, z1
const DISTRICT_KEEP_OUT: Array = [[-27.0, -67.5, 21.5, -19.5], [-18.5, 19.0, 1.0, 27.0], [-62.3, -11.5, -49.4, -1.1],
	[-36.5, -238.0, -32.0, -214.5]]                 # A map outline that lies across the northbound lanes of Chavez

# --- Wet road. Textured asphalt is divided by its texture's mean (linear), so all of it lands on the same wet colour. ---
const ASPHALT_WET := Color(0.14, 0.16, 0.22)
const ASPHALT_WET_ROUGHNESS: float = 0.22
const ASPHALT_WET_METALLIC: float = 0.08
const ASPHALT_WET_SPECULAR: float = 0.85
const ASPHALT_TEX_MEAN := Color(0.107, 0.105, 0.094)      # station9_hero_mobile's asphalt albedo

# --- Effect pools. Each is one MultiMesh fed from one buffer. ---
const WATER_SLOTS: int = 96
const WATER_RATE: float = 72.0            # droplets/s: 0.4 m apart at the nozzle, so the stretched drops join into a jet
const WATER_LIFE: float = 1.30
const WATER_DRAG: float = 0.9             # 1/s: air bends the stream down into an arc
const STEAM_SLOTS: int = 48
const SMOKE_SLOTS: int = 26
const RAIN_STREAKS: int = 220
const RAIN_TILT: float = deg_to_rad(12.0)
const RAIN_SPEED: float = 19.0
const RAIN_CLEAR_M: float = 3.2           # No streak this close to the lens
const RAIN_BOX := Vector3(32.0, 15.0, 32.0)
const LAYER_RIG_SKIN: int = 2             # Render layer of Engine 9, which its own roof beacons must not light
const MAX_OMNIS: int = 8                  # Mobile and Compatibility light a mesh with no more, and the road is one mesh

# --- Core Scene Nodes ---
var world_root: Node3D
var perf_tier: Node
var env_node: WorldEnvironment
var sky_mat: ProceduralSkyMaterial
var sun_light: DirectionalLight3D

# --- Station 9 & Bay 1 ---
var station9_node: Node3D
var station9_ground_datum: float = 48.68
var bay1_door_body: AnimatableBody3D
var bay1_open: bool = true
var bay1_height: float = BAY1_OPEN_HEIGHT
var _walls: StaticBody3D
var _floors: StaticBody3D
var _props: StaticBody3D
var _parked: StaticBody3D
var _has_district: bool = false
var _world_half: float = WORLD_HALF_EXTENT

# --- Vehicles & Fleet ---
var engine9_body: CharacterBody3D
var engine9_visual: Node3D
var engine9_speed: float = 0.0
var engine9_steer_angle: float = 0.0
var engine9_strobes_on: bool = false
var engine9_headlights_on: bool = true
var engine9_strobe_red_l: OmniLight3D
var engine9_strobe_blu_l: OmniLight3D
var engine9_bounce_red_l: OmniLight3D     # Low behind the rig: the glow on the wet road
var engine9_bounce_blu_l: OmniLight3D
var engine9_tail_mat: StandardMaterial3D
var _rig_braking: bool = false
var engine9_strobe_mats: Array[StandardMaterial3D] = []
var engine9_headlight_l: OmniLight3D
var engine9_headlight_mats: Array[StandardMaterial3D] = []

var chief_c4_root: Node3D
var chief_c4_body: StaticBody3D
var chief_c4_tray: AnimatableBody3D
var chief_c4_worklight: OmniLight3D
var chief_c4_tray_open: bool = false
var chief_c4_tray_frac: float = 0.0

var amr_root: Node3D
var amr_body: StaticBody3D
var amr_strobe_l: OmniLight3D
var amr_strobe_mat: StandardMaterial3D

var trimet_bus_root: AnimatableBody3D
var trimet_bus_z: float = -72.0
var trimet_bus_speed: float = BUS_SPEED
var _bus_run: Vector2 = Vector2.ZERO

# --- Hydrants & LDH Supply ---
var hydrant_positions: Array[Vector3] = [
	Vector3(-28.4, 0.0, 2.2),
	Vector3(-44.4, 0.0, -1.8),
	Vector3(-28.38, 0.0, 9.2),       # Modelled in station9_hero.glb
]
const HYDRANT_IN_STATION_GLB: int = 2
var hydrant_connected: bool = false
var hydrant_connected_idx: int = -1
var ldh_hose_mesh: MeshInstance3D

# --- Player & Camera ---
var player_body: CharacterBody3D
var player_model: Node3D
var player_camera: Camera3D
var player_cam_yaw: float = -1.22
var player_cam_pitch: float = -0.14
var player_vel: Vector3 = Vector3.ZERO
var player_first_person: bool = false
var player_flying: bool = false
var is_driving_engine9: bool = false
var _last_space_ms: int = -10000
var _walk_phase: float = 0.0
var _swing_timer: float = 0.0
var _player_shape: CollisionShape3D
var _player_capsule: CapsuleShape3D
var _crouching: bool = false
var _last_free_pos: Vector3 = PLAYER_SPAWN
var _cam_probe: PhysicsShapeQueryParameters3D
var _overlap: PhysicsShapeQueryParameters3D
var _cam_side: float = 0.0                # Eased arm lengths, never longer than what is clear this frame
var _cam_back: float = 0.0
var _cam_eye_y: float = -INF              # Last frame's eye height, to take the jolt out of steps
var _cam_eye_lag: float = 0.0
var _cam_ball := SphereShape3D.new()
var _cam_eye_h: float = 1.58              # Above the feet; eases down in a crouch
var _rig_shapes: Array[BoxShape3D] = []
var _free_shape: CapsuleShape3D           # A hair thinner than the player, so touching a wall is not "inside" it
var _stuck_ticks: int = 0
var _probe_box := BoxShape3D.new()
var _jump_buffer: float = 0.0
var _coyote: float = 0.0
var _crouch_held: bool = false
var _rig_look_idle: float = 99.0
var _rig_prev_yaw: float = 0.0
var _mouse_dragging: bool = false

# Firefighter rig joints (optional — bound if hero_firefighter_pfr.glb loaded)
var _ff_pelvis: Node3D
var _ff_spine: Node3D
var _ff_hip_l: Node3D
var _ff_hip_r: Node3D
var _ff_knee_l: Node3D
var _ff_knee_r: Node3D
var _ff_sh_l: Node3D
var _ff_sh_r: Node3D
var _ff_el_l: Node3D
var _ff_el_r: Node3D
var _ff_ankle_l: Node3D
var _ff_ankle_r: Node3D
var _ff_pelvis_y: float = 0.0
var _ff_helmet: Node3D
var _ff_scba: Node3D
var _ff_pass_led: Node3D
var _ff_tool_socket: Node3D
var _tool_nozzle: Node3D
var _nozzle_tip := Vector3(0.0, 0.0, -0.2)    # In the nozzle's own frame
var _tool_hook: Node3D
var _active_tool: int = 0  # 0 = 1.75" Water Nozzle, 1 = 6-ft NY Roof Hook

# --- Environment Materials (dynamic for Day / Dusk / Night Rain) ---
var _asphalt_mats: Array[StandardMaterial3D] = []
var _asphalt_dry: Array[Dictionary] = []  # Same order: what each one looks like on a dry day
var _night_strength: float = 0.0
var _fx_light: float = 1.0                # Unshaded water and steam are dimmed to match the sky
var _window_glow_mats: Array[StandardMaterial3D] = []
var _lamp_head_mat: StandardMaterial3D
var _street_lights: Array[OmniLight3D] = []
var _rain_mm: MultiMeshInstance3D
var _rain_drops: PackedVector3Array = []  # World positions, wrapped round the camera
var _rain_buf: PackedFloat32Array = []
var weather_mode: int = WEATHER_DAY

# --- Tactical Firefighting State ---
var turnouts_on: bool = true
var on_air: bool = false
var scba_psi: float = 4500.0
var tic_on: bool = false
var fire_active: bool = false
var fire_knockdown: float = 0.0  # 0..100
var fire_completed: bool = false
var fire_house: Node3D
var _front_door: AnimatableBody3D
var _front_door_open: bool = false
var _front_door_swing: float = 0.0        # 0 shut .. 1 open
var victim: Node3D
var _victim_col: CollisionShape3D
var victim_state: int = VICTIM_NONE
var _air_warning_t: float = 0.0
var _fire_root: Node3D
var _fire_cards: Array[Dictionary] = []
var _flame_mats: Array[StandardMaterial3D] = []
var _fire_halos: Array[MeshInstance3D] = []
var _fire_win_mat: StandardMaterial3D
var _smoke_mm: MultiMeshInstance3D
var _smoke_buf: PackedFloat32Array = []
var _smoke_puffs: Array[Dictionary] = []
var _fire_light: OmniLight3D

# --- Pressurized Water Stream & Steam Pools (MultiMesh = 1 draw call each!) ---
var _water_mm: MultiMeshInstance3D
var _water_buf: PackedFloat32Array = []
var _steam_buf: PackedFloat32Array = []
var _steam_skip: bool = false
var _water_particles: Array[Dictionary] = []
var _water_spawn_accum: float = 0.0
var _steam_mm: MultiMeshInstance3D
var _steam_particles: Array[Dictionary] = []
var _spray_held_touch: bool = false
var _jump_held_touch: bool = false
var _gas_held_touch: bool = false
var _brake_held_touch: bool = false

# --- Integrated Reusable Subsystems ---
var touch_controls: MobileTouchControls
var pump_panel: PumpPanelController
var radial_wheel: RadialWheelAndGamepad
var siren_audio: SirenAudioSynthesizer

# --- Lightweight HUD & Tactical Overlays ---
var _hud_layer: CanvasLayer
var _hud_main: Control                    # Everything that makes way for the pump panel
var _stat_col: VBoxContainer
var _stat_card: PanelContainer
var _hud_styles: Array[Dictionary] = []   # Style boxes and their sizes in points, see _hud_style()
var _hud_fonts: Array[Dictionary] = []
var _visor_style: StyleBoxFlat
var _scba_card: PanelContainer
var _tic_header: PanelContainer
var _lbl_fire_victim: Label
var _shot_cam: Variant = null             # Transform3D while the capture suite frames a shot itself
var _lbl_mode: Label
var _lbl_stats: Label
var _btn_weather: Button
var _btn_wheel: Button
var _btn_tool: Button
var _prompt_panel: PanelContainer
var _lbl_prompt: Label
var _toast_panel: PanelContainer
var _lbl_toast: Label
var _toast_timer: float = 0.0

var _fire_bar_panel: PanelContainer
var _fire_bar_fill: ProgressBar
var _lbl_fire_status: Label

var _scba_overlay: Control
var _scba_bar: ProgressBar
var _lbl_scba_psi: Label

var _tic_overlay: Control
var _tic_box: Control
var _lbl_tic_temp: Label

# --- Timers & Boot ---
var _time: float = 0.0
var _boot_frames: int = 0
var _boot_ready_sent: bool = false
var _hud_accum: float = 0.0
var _fps_smooth: float = 60.0
var _context_action_id: String = ""
var _context_flags: Dictionary = {}


func _ready() -> void:
	print("[BOOT] Station 9 iPhone Lite WebGL2 starting (GodotPhysics3D + gl_compatibility)...")
	world_root = Node3D.new()
	world_root.name = "WorldRoot"
	add_child(world_root)
	# Bodies move on physics ticks, the camera on frames. Interpolating the bodies keeps them from juddering when the two
	# rates differ, as they do on a phone. Everything else is moved per frame, so it opts out.
	get_tree().physics_interpolation = true
	physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF
	_overlap = PhysicsShapeQueryParameters3D.new()
	_cam_probe = PhysicsShapeQueryParameters3D.new()
	_cam_probe.collision_mask = SOLID
	var ball := SphereShape3D.new()
	ball.radius = CAM_PROBE_RADIUS
	_cam_probe.shape = ball
	_cam_ball.radius = CAM_STANDOFF + 0.002
	_make_solid_bodies()

	_setup_lighting_and_sky()
	_build_ground_and_neighborhood()
	_load_station9_and_bay1()
	_spawn_hydrants()
	_spawn_engine9()
	_spawn_chief_c4()
	_spawn_amr_and_trimet()
	_spawn_fire_system()
	_spawn_water_and_steam_pools()
	_spawn_rain_pool()
	_spawn_player()
	_setup_subsystems_and_hud()
	_collect_asphalt()
	_apply_weather_mode(WEATHER_DAY)
	perf_tier = preload("res://scripts/mobile_perf_tier.gd").new()
	add_child(perf_tier)
	perf_tier.setup({"env": env_node, "sun": sun_light, "shed_critical": [_rain_mm], "lite_mode": true})

	print("[BOOT] World assembled: Station 9 + Bay 1 + Engine 9 + Chief C4 + AMR + TriMet + 1713 SE 39th Ave")
	if "--capture-mobile" in OS.get_cmdline_user_args() or "--capture-mobile" in OS.get_cmdline_args():
		_run_v14_mobile_capture_suite()


func _exit_tree() -> void:
	get_tree().physics_interpolation = false


# =============================================================================
# 0. ASSETS & COLLIDERS
# =============================================================================

## The V14 mobile version of a model when that pack is installed, else the original. Null if neither is.
func _load_glb(mobile_name: String, fallback_path: String) -> Node3D:
	for path: String in ["res://assets_mobile/%s.glb" % mobile_name, fallback_path]:
		if path != "" and ResourceLoader.exists(path):
			var sc := load(path) as PackedScene
			if sc != null:
				return sc.instantiate() as Node3D
	return null


func _make_solid_bodies() -> void:
	_floors = _static_body("Solid_Floors", L_GROUND)
	_walls = _static_body("Solid_Walls", L_WALL)
	_props = _static_body("Solid_Props", L_PROP)
	_parked = _static_body("Solid_ParkedVehicles", L_VEHICLE)


func _static_body(node_name: String, layer: int, parent: Node3D = null) -> StaticBody3D:
	var b := StaticBody3D.new()
	b.name = node_name
	b.collision_layer = layer
	b.collision_mask = 0
	(parent if parent != null else world_root).add_child(b)
	return b


## Walls, vehicles and props get a skin two centimetres proud of what is drawn: a body pressed hard against a shape sinks a few
## millimetres into it, and that must not show.
func _solid_box(body: CollisionObject3D, at: Vector3, size: Vector3, rot := Basis.IDENTITY) -> CollisionShape3D:
	if body.collision_layer & (L_WALL | L_VEHICLE | L_PROP):
		size += Vector3(SKIN * 2.0, 0.0, SKIN * 2.0)
	var cs := CollisionShape3D.new()
	var bs := BoxShape3D.new()
	bs.size = size
	cs.shape = bs
	cs.transform = Transform3D(rot, at)
	body.add_child(cs)
	return cs


func _solid_rows(body: StaticBody3D, rows: Array) -> void:
	for r: Array in rows:
		_solid_box(body, Vector3(r[0], r[1], r[2]), Vector3(r[3], r[4], r[5]))


func _solid_post(x: float, z: float, radius: float, height: float) -> void:
	var cs := CollisionShape3D.new()
	var cy := CylinderShape3D.new()
	cy.radius = radius
	cy.height = height
	cs.shape = cy
	cs.position = Vector3(x, height * 0.5, z)
	_props.add_child(cs)


## Two slabs whose upper faces are the visible roof planes.
func _solid_gable(body: StaticBody3D, r: Array) -> void:
	var half: float = r[3]
	var rise: float = r[5]
	var pitch := atan2(rise, half)
	var slope := Vector2(half, rise).length()
	var along := Basis(Vector3.UP, PI * 0.5) if bool(r[6]) else Basis.IDENTITY
	for side: float in [-1.0, 1.0]:
		var b := along * Basis(Vector3.RIGHT, pitch * side)
		var mid := Vector3(r[0], float(r[4]) + rise * 0.5, r[1]) + along * Vector3(0.0, 0.0, half * 0.5 * side)
		_solid_box(body, mid - b.y * 0.15, Vector3(r[2], 0.30, slope), b)


## One solid per hull box. Returns the shapes, for overlap tests.
func _solid_hull(body: CollisionObject3D, boxes: Array) -> Array[BoxShape3D]:
	var out: Array[BoxShape3D] = []
	for b: Array in boxes:
		out.append(_solid_box(body, b[0], b[1]).shape as BoxShape3D)
	return out


## A body that is moved by hand on physics ticks and drawn smoothly in between.
func _mover(node_name: String, layer: int, parent: Node3D) -> AnimatableBody3D:
	var b := AnimatableBody3D.new()
	b.name = node_name
	b.sync_to_physics = false
	b.collision_layer = layer
	b.collision_mask = 0
	b.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_ON
	parent.add_child(b)
	return b


func _hits(shape: Shape3D, xf: Transform3D, mask: int, skip: Array[RID] = []) -> bool:
	_overlap.shape = shape
	_overlap.transform = xf
	_overlap.collision_mask = mask
	_overlap.exclude = skip
	return not get_world_3d().direct_space_state.intersect_shape(_overlap, 1).is_empty()


## Ground distance from a point to the side of a hull, 0 when touching it.
func _hull_distance(body: Node3D, half_x: float, half_z: float, p: Vector3) -> float:
	var l := body.global_transform.affine_inverse() * p
	return Vector2(maxf(absf(l.x) - half_x, 0.0), maxf(absf(l.z) - half_z, 0.0)).length()


func _flat_distance(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


# =============================================================================
# 1. LIGHTING, SKY & WEATHER (ZERO SSAO / SSR / VOLUMETRIC FOG / GLOW)
# =============================================================================

func _setup_lighting_and_sky() -> void:
	sky_mat = ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = Color(0.18, 0.44, 0.78)
	sky_mat.sky_horizon_color = Color(0.68, 0.80, 0.92)
	sky_mat.ground_bottom_color = Color(0.14, 0.16, 0.18)
	sky_mat.ground_horizon_color = Color(0.46, 0.54, 0.62)
	sky_mat.sun_angle_max = 18.0

	var sky := Sky.new()
	sky.sky_material = sky_mat

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_energy = 0.68
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.ssao_enabled = false
	env.ssr_enabled = false
	env.sdfgi_enabled = false
	env.volumetric_fog_enabled = false
	env.glow_enabled = false
	env.fog_enabled = true
	env.fog_light_color = Color(0.72, 0.80, 0.88)
	env.fog_density = 0.0022

	env_node = WorldEnvironment.new()
	env_node.name = "LiteEnvironment"
	env_node.environment = env
	add_child(env_node)

	sun_light = DirectionalLight3D.new()
	sun_light.name = "SunLight"
	sun_light.rotation_degrees = Vector3(-48.0, -34.0, 0.0)
	sun_light.light_color = Color(1.0, 0.96, 0.88)
	sun_light.light_energy = 1.25
	# Shadowless on WebGL2 mobile guarantees locked 60 FPS and saves ~25 MB shadow-atlas VRAM on iPhone!
	sun_light.shadow_enabled = not OS.has_feature("web")
	if sun_light.shadow_enabled:
		sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
		sun_light.directional_shadow_max_distance = 65.0
	add_child(sun_light)


func _apply_weather_mode(mode: int) -> void:
	weather_mode = posmod(mode, 3)
	var env := env_node.environment
	match weather_mode:
		WEATHER_DAY:
			sky_mat.sky_top_color = Color(0.16, 0.43, 0.78)
			sky_mat.sky_horizon_color = Color(0.68, 0.81, 0.93)
			sky_mat.ground_horizon_color = Color(0.45, 0.54, 0.62)
			sun_light.rotation_degrees = Vector3(-48.0, -34.0, 0.0)
			sun_light.light_color = Color(1.0, 0.96, 0.88)
			sun_light.light_energy = 1.25
			env.ambient_light_energy = 0.70
			env.fog_light_color = Color(0.70, 0.80, 0.90)
			env.fog_density = 0.0020
			_wet_asphalt(0.0)
			_fx_light = 1.0
			_set_night_lights(0.0, false)
		WEATHER_DUSK:
			sky_mat.sky_top_color = Color(0.12, 0.16, 0.34)
			sky_mat.sky_horizon_color = Color(0.92, 0.48, 0.24)
			sky_mat.ground_horizon_color = Color(0.28, 0.20, 0.22)
			sun_light.rotation_degrees = Vector3(-16.0, -78.0, 0.0)
			sun_light.light_color = Color(1.0, 0.62, 0.34)
			sun_light.light_energy = 0.90
			env.ambient_light_energy = 0.42
			env.fog_light_color = Color(0.46, 0.32, 0.30)
			env.fog_density = 0.0034
			_wet_asphalt(0.45)
			_fx_light = 0.94
			_set_night_lights(0.75, false)
		WEATHER_NIGHT_RAIN:
			sky_mat.sky_top_color = Color(0.02, 0.03, 0.08)
			sky_mat.sky_horizon_color = Color(0.12, 0.16, 0.29)       # Low cloud lit by the city: what the wet road mirrors
			sky_mat.ground_horizon_color = Color(0.05, 0.07, 0.12)
			sun_light.rotation_degrees = Vector3(-55.0, 35.0, 0.0)
			sun_light.light_color = Color(0.42, 0.58, 0.92)
			sun_light.light_energy = 0.24
			env.ambient_light_energy = 0.55
			env.fog_light_color = Color(0.07, 0.10, 0.18)
			env.fog_density = 0.0052
			_wet_asphalt(1.0)
			_fx_light = 0.70
			_set_night_lights(1.45, true)
			# Auto-enable Engine 9 headlights in Night Rain for instant cyberpunk ambience!
			engine9_headlights_on = true
			_sync_engine9_headlights()

	if _rain_mm:
		_rain_mm.visible = (weather_mode == WEATHER_NIGHT_RAIN)
	if _btn_weather:
		_btn_weather.text = "SKY: " + WEATHER_NAMES[weather_mode]


## Every asphalt material in the scene, whichever model it came with.
func _collect_asphalt() -> void:
	for mi: MeshInstance3D in world_root.find_children("*", "MeshInstance3D", true, false):
		for i in range(mi.mesh.get_surface_count() if mi.mesh != null else 0):
			var m := mi.get_active_material(i) as StandardMaterial3D
			if m == null or m in _asphalt_mats or not m.resource_name.contains("Asphalt"):
				continue
			_asphalt_mats.append(m)
			if m.resource_name.begins_with("Mob_"):
				m.albedo_color = Color(0.20, 0.21, 0.23)   # The district's asphalt is paler than the one in front of Station 9
			_asphalt_dry.append({"albedo": m.albedo_color, "rough": m.roughness, "metal": m.metallic, "spec": m.metallic_specular})


## 0 = dry, 1 = streaming wet.
func _wet_asphalt(wet: float) -> void:
	for i in range(_asphalt_mats.size()):
		var m := _asphalt_mats[i]
		var dry := _asphalt_dry[i]
		var target := ASPHALT_WET
		if m.resource_name.begins_with("St9_"):
			var lin := ASPHALT_WET.srgb_to_linear()
			target = Color(lin.r / ASPHALT_TEX_MEAN.r, lin.g / ASPHALT_TEX_MEAN.g, lin.b / ASPHALT_TEX_MEAN.b).linear_to_srgb()
		m.albedo_color = (dry["albedo"] as Color).lerp(target, wet)
		m.roughness = lerpf(dry["rough"], ASPHALT_WET_ROUGHNESS, wet)
		m.metallic = lerpf(dry["metal"], ASPHALT_WET_METALLIC, wet)
		m.metallic_specular = lerpf(dry["spec"], ASPHALT_WET_SPECULAR, wet)


## Keeps the lights that can reach the road within MAX_OMNIS: the vehicles and the fire go first, the nearest lamps get the rest.
func _budget_street_lights() -> void:
	if _night_strength <= 0.05 or player_camera == null:
		return
	var busy := 0
	for on: bool in [engine9_headlight_l.visible, chief_c4_worklight.visible]:
		busy += int(on)
	busy += 2 if fire_active else 0                    # The fire and Medic 309's beacon
	busy += 4 if engine9_strobes_on else 0
	var cam := player_camera.global_position
	var by_distance := _street_lights.duplicate()
	by_distance.sort_custom(func(a: OmniLight3D, b: OmniLight3D) -> bool:
		return a.global_position.distance_squared_to(cam) < b.global_position.distance_squared_to(cam))
	for i in range(by_distance.size()):
		by_distance[i].visible = i < MAX_OMNIS - busy


func _set_night_lights(strength: float, neon_rain: bool) -> void:
	_night_strength = strength
	for sl in _street_lights:
		if is_instance_valid(sl):
			sl.visible = strength > 0.05
			sl.light_energy = 2.6 * strength
			sl.light_color = Color(0.55, 0.82, 1.0) if neon_rain else Color(1.0, 0.82, 0.55)
	if _lamp_head_mat:
		_lamp_head_mat.emission_energy_multiplier = 0.2 + strength * 3.0
		_lamp_head_mat.emission = Color(0.62, 0.86, 1.0) if neon_rain else Color(1.0, 0.86, 0.58)
	for wm in _window_glow_mats:
		wm.emission_energy_multiplier = 0.12 + strength * 1.65
	_budget_street_lights()


# =============================================================================
# 2. PROCEDURAL TEXTURES & 260m x 260m SE CHAVEZ BLVD NEIGHBORHOOD BLOCK
# =============================================================================

func _make_noise_texture(base_c: Color, var_amt: float, seed_val: int) -> ImageTexture:
	var img := Image.create(64, 64, false, Image.FORMAT_RGB8)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_val
	for y in range(64):
		for x in range(64):
			var n := rng.randf_range(-var_amt, var_amt)
			var c := Color(
				clampf(base_c.r + n, 0.0, 1.0),
				clampf(base_c.g + n, 0.0, 1.0),
				clampf(base_c.b + n, 0.0, 1.0)
			)
			img.set_pixel(x, y, c)
	return ImageTexture.create_from_image(img)


func _make_mat(col: Color, rough: float = 0.82, metal: float = 0.0, tex: Texture2D = null, uv_scale: Vector3 = Vector3.ONE) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	if tex != null:
		m.albedo_texture = tex
		m.uv1_scale = uv_scale
	return m


func _add_box(parent: Node3D, pos: Vector3, sz: Vector3, mat: Material, with_col: bool = false, col_layer: int = 2) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = sz
	mi.mesh = bm
	mi.material_override = mat
	mi.position = pos
	parent.add_child(mi)
	if with_col:
		_solid_box(_static_body("Solid", col_layer, parent), pos, sz)
	return mi


func _build_ground_and_neighborhood() -> void:
	var env_grp := Node3D.new()
	env_grp.name = "PortlandNeighborhood260m"
	world_root.add_child(env_grp)

	# Solid 260m x 260m ground collision plane flush at y = 0.0!
	var gnd_body := StaticBody3D.new()
	gnd_body.name = "GroundFloorCollider"
	gnd_body.collision_layer = 1
	gnd_body.collision_mask = 0
	var gnd_cs := CollisionShape3D.new()
	gnd_cs.shape = WorldBoundaryShape3D.new()      # A plane, not a huge box: GodotPhysics loses centimetres against those
	gnd_body.add_child(gnd_cs)
	env_grp.add_child(gnd_body)

	_build_fire_house(env_grp)
	if _load_district():
		return

	var grass_tex := _make_noise_texture(Color(0.24, 0.36, 0.20), 0.04, 901)
	var asphalt_tex := _make_noise_texture(Color(0.88, 0.89, 0.91), 0.06, 902)
	var concrete_tex := _make_noise_texture(Color(0.86, 0.85, 0.82), 0.04, 903)

	var grass_mat := _make_mat(Color(1.0, 1.0, 1.0), 0.94, 0.0, grass_tex, Vector3(32, 32, 1))
	var asphalt_mat := _make_mat(Color(0.20, 0.21, 0.23), 0.86, 0.02, asphalt_tex, Vector3(16, 48, 1))
	asphalt_mat.resource_name = "Block_Asphalt"
	var concrete_mat := _make_mat(Color(0.76, 0.75, 0.72), 0.88, 0.0, concrete_tex, Vector3(10, 10, 1))
	var curb_mat := _make_mat(Color(0.68, 0.68, 0.66), 0.86)
	var yellow_mat := _make_mat(Color(0.95, 0.76, 0.14), 0.60)
	var white_mat := _make_mat(Color(0.92, 0.93, 0.95), 0.62)

	# 1. Base 260m x 260m grass terrain (y = -0.04 -> zero Z-fighting with Station 9 streetscape)
	_add_box(env_grp, Vector3(-20.0, -0.09, 0.0), Vector3(260.0, 0.10, 260.0), grass_mat, false)

	# 2. SE Cesar E Chavez Blvd (N-S arterial at x = -36.03, 14.4 m wide x 256 m long)
	_add_box(env_grp, Vector3(CHAVEZ_X, -0.028, 0.0), Vector3(14.4, 0.03, 256.0), asphalt_mat, false)
	# Double yellow centerlines
	_add_box(env_grp, Vector3(CHAVEZ_X - 0.16, -0.011, 0.0), Vector3(0.13, 0.008, 252.0), yellow_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X + 0.16, -0.011, 0.0), Vector3(0.13, 0.008, 252.0), yellow_mat, false)

	# Dashed white lane lines (MultiMesh = 1 draw call!)
	var dash_mm := MultiMeshInstance3D.new()
	var dash_m := MultiMesh.new()
	dash_m.transform_format = MultiMesh.TRANSFORM_3D
	var dash_box := BoxMesh.new()
	dash_box.size = Vector3(0.13, 0.008, 3.0)
	dash_m.mesh = dash_box
	dash_m.instance_count = 64
	var d_idx := 0
	for side_x: float in [CHAVEZ_X - 3.6, CHAVEZ_X + 3.6]:
		for i in range(32):
			var dz := -116.0 + float(i) * 7.5
			dash_m.set_instance_transform(d_idx, Transform3D(Basis.IDENTITY, Vector3(side_x, -0.011, dz)))
			d_idx += 1
	dash_mm.multimesh = dash_m
	dash_mm.material_override = white_mat
	env_grp.add_child(dash_mm)

	# Curbs & sidewalks on East & West sides of Chavez Blvd
	_add_box(env_grp, Vector3(CHAVEZ_X - 7.35, 0.04, 0.0), Vector3(0.28, 0.14, 256.0), curb_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X + 7.35, 0.04, 0.0), Vector3(0.28, 0.14, 256.0), curb_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X - 8.85, 0.01, 0.0), Vector3(2.7, 0.06, 256.0), concrete_mat, false)
	_add_box(env_grp, Vector3(CHAVEZ_X + 8.85, 0.01, 0.0), Vector3(2.7, 0.06, 256.0), concrete_mat, false)

	# Cross streets and the loop around the block, routed clear of every building now that buildings stop the rig
	var cross_mat := asphalt_mat
	_add_box(env_grp, Vector3(-65.0, -0.030, -36.0), Vector3(51.6, 0.03, 9.6), cross_mat, false)     # Stephens, west of Chavez
	_add_box(env_grp, Vector3(-25.0, -0.030, 44.0), Vector3(131.6, 0.03, 9.6), cross_mat, false)     # Mill
	_add_box(env_grp, Vector3(-25.0, -0.030, -88.0), Vector3(131.6, 0.03, 9.6), cross_mat, false)
	_add_box(env_grp, Vector3(-86.0, -0.032, -22.0), Vector3(9.6, 0.03, 141.6), cross_mat, false)
	_add_box(env_grp, Vector3(36.0, -0.032, -22.0), Vector3(9.6, 0.03, 141.6), cross_mat, false)

	# Continental white crosswalk bars at the two cross streets (1 MultiMesh)
	var xwalk_mm := MultiMeshInstance3D.new()
	var xwalk_m := MultiMesh.new()
	xwalk_m.transform_format = MultiMesh.TRANSFORM_3D
	var xw_box := BoxMesh.new()
	xw_box.size = Vector3(0.65, 0.01, 3.0)
	xwalk_m.mesh = xw_box
	xwalk_m.instance_count = 16
	var xw_i := 0
	for cz: float in [-29.8, 37.4]:
		for k in range(8):
			var cx := CHAVEZ_X - 5.6 + float(k) * 1.6
			xwalk_m.set_instance_transform(xw_i, Transform3D(Basis.IDENTITY, Vector3(cx, -0.008, cz)))
			xw_i += 1
	xwalk_mm.multimesh = xwalk_m
	xwalk_mm.material_override = white_mat
	env_grp.add_child(xwalk_mm)

	# Station 9 front concrete apron
	_add_box(env_grp, Vector3(-22.8, -0.018, -3.2), Vector3(12.2, 0.03, 24.0), concrete_mat, false)

	# 3. PBOT Streetlamps along Chavez Blvd (2 MultiMeshes + 4 strategic OmniLight3Ds for night reflections)
	_build_streetlamps(env_grp)

	# 4. Stylized PNW Douglas Firs & Street Maples (2 MultiMeshes = 2 draw calls!)
	_build_pnw_trees(env_grp)

	# 5. Six Colorful Portland Craftsman Houses (including 1713 SE 39th Ave burnable fire target!)
	_build_craftsman_houses(env_grp)


func _build_streetlamps(parent: Node3D) -> void:
	var pole_mat := _make_mat(Color(0.24, 0.27, 0.30), 0.48, 0.55)
	_lamp_head_mat = _make_mat(Color(0.95, 0.92, 0.84), 0.25, 0.1)
	_lamp_head_mat.emission_enabled = true
	_lamp_head_mat.emission = Color(1.0, 0.86, 0.58)
	_lamp_head_mat.emission_energy_multiplier = 0.25

	var lamp_positions: Array[Vector3] = []
	for z_val: float in [-82.0, -52.0, -24.0, 4.0, 32.0, 62.0]:
		lamp_positions.append(Vector3(CHAVEZ_X - 7.8, 0.0, z_val))
		lamp_positions.append(Vector3(CHAVEZ_X + 7.8, 0.0, z_val))

	var pole_mm := MultiMeshInstance3D.new()
	var pm := MultiMesh.new()
	pm.transform_format = MultiMesh.TRANSFORM_3D
	var pcyl := CylinderMesh.new()
	pcyl.top_radius = 0.08
	pcyl.bottom_radius = 0.12
	pcyl.height = 7.2
	pcyl.radial_segments = 6
	pm.mesh = pcyl
	pm.instance_count = lamp_positions.size()

	var head_mm := MultiMeshInstance3D.new()
	var hm := MultiMesh.new()
	hm.transform_format = MultiMesh.TRANSFORM_3D
	var hbox := BoxMesh.new()
	hbox.size = Vector3(1.4, 0.16, 0.34)
	hm.mesh = hbox
	hm.instance_count = lamp_positions.size()

	for i in range(lamp_positions.size()):
		var lp: Vector3 = lamp_positions[i]
		var arm_dir: float = 1.0 if lp.x < CHAVEZ_X else -1.0
		_solid_post(lp.x, lp.z, 0.12, 7.2)
		pm.set_instance_transform(i, Transform3D(Basis.IDENTITY, lp + Vector3(0.0, 3.6, 0.0)))
		hm.set_instance_transform(i, Transform3D(Basis.IDENTITY, lp + Vector3(arm_dir * 0.72, 7.15, 0.0)))

	pole_mm.multimesh = pm
	pole_mm.material_override = pole_mat
	parent.add_child(pole_mm)

	head_mm.multimesh = hm
	head_mm.material_override = _lamp_head_mat
	parent.add_child(head_mm)

	_add_block_lights(parent)


## Four real-time lights along the hero block for dramatic Dusk & Night Rain wet-asphalt reflections
func _add_block_lights(parent: Node3D) -> void:
	for light_p: Vector3 in [
		Vector3(CHAVEZ_X + 6.0, 6.8, -22.0),
		Vector3(CHAVEZ_X + 6.0, 6.8, 4.0),
		Vector3(CHAVEZ_X - 6.0, 6.8, -6.0),
		Vector3(-23.0, 5.2, -5.0),  # Station 9 front apron flood
	]:
		var ol := OmniLight3D.new()
		ol.position = light_p
		ol.omni_range = 24.0
		ol.light_energy = 0.0
		ol.visible = false
		parent.add_child(ol)
		_street_lights.append(ol)


func _build_pnw_trees(parent: Node3D) -> void:
	# Carefully placed around block perimeters — keeping clear sightlines between Station 9 & 1713 SE 39th Ave!
	var tree_coords: Array[Vector3] = [
		Vector3(-68.0, 0.0, -24.0), Vector3(-68.0, 0.0, -14.0), Vector3(-68.0, 0.0, 4.0),
		Vector3(-68.0, 0.0, 20.0), Vector3(-68.0, 0.0, 54.0), Vector3(-47.0, 0.0, -26.0),
		Vector3(-47.0, 0.0, 17.5), Vector3(-47.0, 0.0, 36.0), Vector3(-47.0, 0.0, -48.0),
		Vector3(-26.0, 0.0, 31.0), Vector3(-14.0, 0.0, 31.0), Vector3(-2.0, 0.0, 31.0),
		Vector3(10.0, 0.0, 24.0), Vector3(28.0, 0.0, -16.0), Vector3(28.0, 0.0, 16.0),
		Vector3(-48.0, 0.0, -66.0), Vector3(-24.0, 0.0, -76.0), Vector3(-48.0, 0.0, 62.0),
		Vector3(-24.0, 0.0, 56.0), Vector3(-76.0, 0.0, -52.0), Vector3(-76.0, 0.0, 14.0),
	]
	var trunk_mat := _make_mat(Color(0.28, 0.20, 0.14), 0.92)
	var foliage_mat := _make_mat(Color(0.14, 0.30, 0.15), 0.88)

	var trunk_mm := MultiMeshInstance3D.new()
	var tm := MultiMesh.new()
	tm.transform_format = MultiMesh.TRANSFORM_3D
	var tcyl := CylinderMesh.new()
	tcyl.top_radius = 0.18
	tcyl.bottom_radius = 0.32
	tcyl.height = 4.6
	tcyl.radial_segments = 6
	tm.mesh = tcyl
	tm.instance_count = tree_coords.size()

	var crown_mm := MultiMeshInstance3D.new()
	var cm := MultiMesh.new()
	cm.transform_format = MultiMesh.TRANSFORM_3D
	var cone := CylinderMesh.new()
	cone.top_radius = 0.15
	cone.bottom_radius = 2.6
	cone.height = 8.4
	cone.radial_segments = 7
	cm.mesh = cone
	cm.instance_count = tree_coords.size()

	var rng := RandomNumberGenerator.new()
	rng.seed = 909
	for i in range(tree_coords.size()):
		var p: Vector3 = tree_coords[i]
		var sc := rng.randf_range(0.85, 1.35)
		var b := Basis.IDENTITY.scaled(Vector3(sc, sc, sc))
		_solid_post(p.x, p.z, 0.30 * sc, 4.6 * sc)
		tm.set_instance_transform(i, Transform3D(b, p + Vector3(0.0, 2.3 * sc, 0.0)))
		cm.set_instance_transform(i, Transform3D(b, p + Vector3(0.0, 7.2 * sc, 0.0)))

	trunk_mm.multimesh = tm
	trunk_mm.material_override = trunk_mat
	parent.add_child(trunk_mm)

	crown_mm.multimesh = cm
	crown_mm.material_override = foliage_mat
	parent.add_child(crown_mm)


func _build_craftsman_houses(parent: Node3D) -> void:
	var roof_mat := _make_mat(Color(0.20, 0.21, 0.24), 0.90)
	var trim_mat := _make_mat(Color(0.93, 0.91, 0.86), 0.78)
	var porch_mat := _make_mat(Color(0.56, 0.54, 0.50), 0.88)

	# [pos, wall_color]. 1713, the fire house, is built by _build_fire_house().
	var specs: Array[Array] = [
		[Vector3(-57.5, 0.0, -22.5), Color(0.38, 0.48, 0.36)],
		[Vector3(-57.5, 0.0, 10.2), Color(0.76, 0.58, 0.30)],
		[Vector3(-57.5, 0.0, -49.5), Color(0.64, 0.28, 0.24)],
		[Vector3(-57.5, 0.0, 26.6), Color(0.84, 0.78, 0.62)],
		[Vector3(-57.5, 0.0, -76.0), Color(0.22, 0.44, 0.46)],
	]
	for sp in specs:
		var h_root := Node3D.new()
		h_root.position = sp[0]
		parent.add_child(h_root)
		var wall_mat := _make_mat(sp[1], 0.84)
		_add_box(h_root, Vector3(0.0, 2.8, 0.0), Vector3(9.6, 5.6, 10.4), wall_mat, true, L_WALL)
		_add_house_trim(h_root, wall_mat, roof_mat, trim_mat, porch_mat)
		_add_box(h_root, Vector3(4.84, 1.76, 0.0), Vector3(0.14, 2.1, 1.05), trim_mat, true, L_WALL)


## Roof, porch, steps and windows shared by every craftsman. All of it solid where a person or the rig can reach it.
func _add_house_trim(h_root: Node3D, wall_mat: Material, roof_mat: Material, trim_mat: Material, porch_mat: Material) -> void:
	var win_mat := _make_mat(Color(0.95, 0.84, 0.52), 0.22, 0.1)
	win_mat.emission_enabled = true
	win_mat.emission = Color(1.0, 0.82, 0.46)
	win_mat.emission_energy_multiplier = 0.18
	_window_glow_mats.append(win_mat)

	# Gable roof, its ridge along X, with the attic ends closed in
	var pitch := deg_to_rad(28.0)
	for side: float in [-1.0, 1.0]:
		var slab := _add_box(h_root, Vector3(0.0, 6.92, 2.76 * side), Vector3(10.6, 0.32, 6.4), roof_mat, false)
		slab.rotation.x = pitch * side
		var body := _static_body("RoofSlab", L_WALL, h_root)
		_solid_box(body, slab.position, Vector3(10.6, 0.32, 6.4), slab.basis)
	var attic := MeshInstance3D.new()
	var prism := PrismMesh.new()
	prism.size = Vector3(10.4, 2.60, 9.6)
	attic.mesh = prism
	attic.material_override = wall_mat
	attic.position = Vector3(0.0, 6.90, 0.0)
	attic.rotation.y = PI * 0.5
	h_root.add_child(attic)

	# Covered porch facing +X (Chavez Blvd) with steps down to the walk
	_add_box(h_root, Vector3(5.9, 0.35, 0.0), Vector3(2.2, 0.70, 7.6), porch_mat, true, L_GROUND | L_RIG_ONLY)
	_add_box(h_root, Vector3(5.9, 3.15, 0.0), Vector3(2.8, 0.26, 8.0), roof_mat, true, L_WALL)
	for pz: float in [-3.4, -1.2, 1.2, 3.4]:
		_add_box(h_root, Vector3(6.75, 1.86, pz), Vector3(0.28, 2.32, 0.28), trim_mat, true, L_PROP)
	for i in range(3):
		_add_box(h_root, Vector3(7.20 + 0.40 * float(i), 0.2625 - 0.0875 * float(i), 0.0), Vector3(0.40, 0.525 - 0.175 * float(i), 2.0), porch_mat, false)
	var ramp := _static_body("PorchRamp", L_GROUND, h_root)
	var run := Vector2(1.60, HOUSE_FLOOR_Y)
	var tilt := Basis(Vector3.BACK, -atan2(run.y, run.x))
	_solid_box(ramp, Vector3(7.0 + run.x * 0.5, run.y * 0.5, 0.0) - tilt.y * 0.10, Vector3(run.length() + 0.04, 0.20, 2.0), tilt)
	_solid_box(_static_body("PorchSteps_RigStop", L_RIG_ONLY, h_root), Vector3(7.6, 0.5, 0.0), Vector3(1.2, 1.0, 2.0))

	# Panes with a dark frame and a cross of mullions, all bars in one MultiMesh
	var bars: Array[Transform3D] = []
	for wz: float in [-2.8, 2.8]:
		_add_box(h_root, Vector3(4.84, 1.9, wz), Vector3(0.12, 1.35, 1.5), win_mat, true, L_WALL)
		_add_box(h_root, Vector3(4.84, 4.3, wz), Vector3(0.12, 1.20, 1.35), win_mat, false)
		for w: Array in [[1.9, 1.35, 1.5], [4.3, 1.20, 1.35]]:
			var at := Vector3(4.91, w[0], wz)
			for k: float in [-1.0, 0.0, 1.0]:
				var thick := 0.06 if k == 0.0 else 0.10
				bars.append(Transform3D(Basis.from_scale(Vector3(0.06, w[1] + 0.10, thick)), at + Vector3(0.0, 0.0, k * w[2] * 0.5)))
				bars.append(Transform3D(Basis.from_scale(Vector3(0.06, thick, w[2] + 0.10)), at + Vector3(0.0, k * w[1] * 0.5, 0.0)))
	var bar_mm := MultiMesh.new()
	bar_mm.transform_format = MultiMesh.TRANSFORM_3D
	bar_mm.mesh = BoxMesh.new()
	bar_mm.instance_count = bars.size()
	for i in range(bars.size()):
		bar_mm.set_instance_transform(i, bars[i])
	var mullions := MultiMeshInstance3D.new()
	mullions.name = "WindowMullions"
	mullions.multimesh = bar_mm
	mullions.material_override = _make_mat(Color(0.07, 0.07, 0.08), 0.6)
	h_root.add_child(mullions)


## 1713 SE 39th Ave: a real shell with a forcible front door, two rooms and a resident in the back bedroom.
func _build_fire_house(parent: Node3D) -> void:
	fire_house = Node3D.new()
	fire_house.name = "FireHouse_1713"
	fire_house.position = FIRE_TARGET_POS
	parent.add_child(fire_house)
	var wall_mat := _make_mat(Color(0.26, 0.42, 0.58), 0.84)
	var trim_mat := _make_mat(Color(0.93, 0.91, 0.86), 0.78)
	var room_mat := _make_mat(Color(0.72, 0.68, 0.60), 0.92)
	var floor_mat := _make_mat(Color(0.40, 0.27, 0.17), 0.70)
	_add_house_trim(fire_house, wall_mat, _make_mat(Color(0.20, 0.21, 0.24), 0.90), trim_mat, _make_mat(Color(0.56, 0.54, 0.50), 0.88))
	_fire_win_mat = _window_glow_mats.back()

	var t := HOUSE_WALL_T
	var dw := HOUSE_DOOR_HALF_W
	var side_w := 5.2 - dw
	_add_box(fire_house, Vector3(-4.8 + t * 0.5, 2.8, 0.0), Vector3(t, 5.6, 10.4), wall_mat, true, L_WALL)
	for side: float in [-1.0, 1.0]:
		_add_box(fire_house, Vector3(0.0, 2.8, side * (5.2 - t * 0.5)), Vector3(9.6 - t * 2.0, 5.6, t), wall_mat, true, L_WALL)
		_add_box(fire_house, Vector3(4.8 - t * 0.5, 2.8, side * (dw + side_w * 0.5)), Vector3(t, 5.6, side_w), wall_mat, true, L_WALL)
	_add_box(fire_house, Vector3(4.8 - t * 0.5, (HOUSE_DOOR_TOP + 5.6) * 0.5, 0.0), Vector3(t, 5.6 - HOUSE_DOOR_TOP, dw * 2.0), wall_mat, true, L_WALL)
	_add_box(fire_house, Vector3(0.0, HOUSE_FLOOR_Y * 0.5, 0.0), Vector3(9.58, HOUSE_FLOOR_Y, 10.38), floor_mat, true, L_GROUND)
	_add_box(fire_house, Vector3(0.0, 3.62, 0.0), Vector3(9.6 - t * 2.0, 0.20, 10.4 - t * 2.0), room_mat, true, L_WALL)

	# Living room in front, bedroom behind, with an open doorway between them at z = 1.9 .. 3.2
	_add_box(fire_house, Vector3(0.0, 2.11, -1.54), Vector3(0.16, 2.82, 6.88), room_mat, true, L_WALL)
	_add_box(fire_house, Vector3(0.0, 2.11, 4.09), Vector3(0.16, 2.82, 1.78), room_mat, true, L_WALL)
	_add_box(fire_house, Vector3(0.0, 3.19, 2.55), Vector3(0.16, 0.66, 1.30), room_mat, true, L_WALL)
	var cloth := _make_mat(Color(0.34, 0.30, 0.38), 0.95)
	_add_box(fire_house, Vector3(2.5, 1.05, -4.45), Vector3(2.2, 0.70, 0.90), cloth, true, L_PROP)           # Couch
	_add_box(fire_house, Vector3(3.7, 1.02, 4.35), Vector3(1.3, 0.64, 1.10), floor_mat, true, L_PROP)        # Sideboard
	_add_box(fire_house, Vector3(-3.5, 0.98, 3.85), Vector3(2.0, 0.56, 1.70), _make_mat(Color(0.80, 0.78, 0.74), 0.95), true, L_PROP)   # Bed

	# Front door, hinged on its south jamb and swinging in
	_front_door = AnimatableBody3D.new()
	_front_door.name = "FrontDoor"
	_front_door.sync_to_physics = false
	_front_door.collision_layer = L_WALL
	_front_door.collision_mask = 0
	_front_door.position = Vector3(4.8 - t * 0.5, HOUSE_FLOOR_Y, dw)
	fire_house.add_child(_front_door)
	var leaf := Vector3(0.08, HOUSE_DOOR_TOP - HOUSE_FLOOR_Y, dw * 2.0)
	_add_box(_front_door, Vector3(0.0, leaf.y * 0.5, -dw), leaf, _make_mat(Color(0.58, 0.16, 0.12), 0.5))
	_add_box(_front_door, Vector3(0.0, 1.0, -dw * 2.0 + 0.12), Vector3(0.18, 0.07, 0.07), _make_mat(Color(0.85, 0.72, 0.36), 0.3, 0.6))
	_solid_box(_front_door, Vector3(0.0, leaf.y * 0.5, -dw), leaf + Vector3(0.04, 0.0, 0.0))

	_build_victim()

	var lbl3d := Label3D.new()
	lbl3d.text = "1713 SE 39TH AVE"
	lbl3d.position = Vector3(7.34, 3.16, 0.0)
	lbl3d.rotation_degrees.y = 90.0
	lbl3d.pixel_size = 0.008
	lbl3d.font_size = 38
	lbl3d.modulate = Color(1.0, 0.94, 0.72)
	lbl3d.outline_size = 6
	fire_house.add_child(lbl3d)


func _build_victim() -> void:
	victim = Node3D.new()
	victim.name = "TrappedResident"
	fire_house.add_child(victim)
	var lying := Node3D.new()
	lying.rotation.x = -PI * 0.5                       # On their back, head toward +Z
	lying.position = Vector3(0.0, 0.16, -0.85)
	victim.add_child(lying)
	var person := _load_glb("anim_pedestrian_mobile", "res://assets_v4/anim_pedestrian_casual.glb")
	if person != null:
		lying.add_child(person)
	else:
		var skin := _make_mat(Color(0.78, 0.60, 0.48), 0.8)
		var shirt := _make_mat(Color(0.72, 0.32, 0.26), 0.9)
		var jeans := _make_mat(Color(0.20, 0.26, 0.40), 0.9)
		_add_box(lying, Vector3(0.0, 1.15, 0.0), Vector3(0.42, 0.58, 0.22), shirt)
		_add_box(lying, Vector3(0.0, 1.60, 0.0), Vector3(0.20, 0.24, 0.22), skin)
		for side: float in [-1.0, 1.0]:
			_add_box(lying, Vector3(0.11 * side, 0.43, 0.0), Vector3(0.16, 0.86, 0.17), jeans)
			_add_box(lying, Vector3(0.27 * side, 1.10, 0.0), Vector3(0.11, 0.62, 0.12), shirt)
	var body := _static_body("VictimBody", L_PROP, fire_house)
	_victim_col = _solid_box(body, VICTIM_LOCAL + Vector3(0.0, 0.17, 0.0), Vector3(0.52, 0.34, 1.74))
	_place_victim(VICTIM_NONE)


func _place_victim(state: int) -> void:
	victim_state = state
	victim.visible = state == VICTIM_TRAPPED or state == VICTIM_CARRIED
	_victim_col.set_deferred("disabled", state != VICTIM_TRAPPED)
	if state == VICTIM_CARRIED:
		victim.reparent(player_model, false)
		victim.transform = Transform3D(Basis(Vector3.UP, PI * 0.5), Vector3(0.0, 1.42, 0.20))   # Across the shoulders
	elif victim.get_parent() != fire_house:
		victim.reparent(fire_house, false)
	if state == VICTIM_TRAPPED:
		victim.transform = Transform3D(Basis.IDENTITY, VICTIM_LOCAL)


# =============================================================================
# 2b. REAL 800 m DISTRICT (V14-A4 PACK). FALLS BACK TO THE BLOCK ABOVE
# =============================================================================

func _load_district() -> bool:
	if not ResourceLoader.exists(DISTRICT_GLB) or not FileAccess.file_exists(DISTRICT_JSON):
		return false
	var sc := load(DISTRICT_GLB) as PackedScene
	var data: Variant = JSON.parse_string(FileAccess.get_file_as_string(DISTRICT_JSON))
	if sc == null or not data is Dictionary:
		return false
	return _apply_district(sc.instantiate() as Node3D, data)


## Shows the district and makes it solid. Refuses data without buildings: better no scenery than scenery you walk through.
func _apply_district(district: Node3D, data: Dictionary) -> bool:
	var blds: Array = data.get("buildings", [])
	if district == null or blds.is_empty():
		return false
	district.name = "Portland800m"
	district.position.y = -DISTRICT_DROP_M
	world_root.add_child(district)
	_has_district = true
	_world_half = float((data.get("meta", {}) as Dictionary).get("zone_half_extent_m", 400.0)) - 8.0

	# One body per 80 m square keeps each broadphase box small
	var removed: Array[Transform3D] = []
	var removed_half: Array[Vector2] = []
	var tiles: Dictionary = {}
	for b: Dictionary in blds:
		var o: Dictionary = b["obb"]
		var at := Vector3(o["cx"], 0.0, o["cz"])
		var half := Vector2(o["hx"], o["hz"])
		var rot := Basis(Vector3.UP, float(o["yaw"]))
		if _hits_keep_out(at, half, rot):
			removed.append(Transform3D(rot, at).affine_inverse())
			removed_half.append(half + Vector2(0.8, 0.8))
			continue
		var key := Vector2i(floori(at.x / 80.0), floori(at.z / 80.0))
		if not tiles.has(key):
			tiles[key] = _static_body("District_%d_%d" % [key.x, key.y], L_WALL)
		var h: float = o["h"]
		_solid_box(tiles[key], at + Vector3(0.0, h * 0.5 - 0.5, 0.0), Vector3(half.x * 2.0, h + 1.0, half.y * 2.0), rot)

	for mi: MeshInstance3D in district.find_children("*", "MeshInstance3D", true, false):
		var n := String(mi.name)
		if n.contains("Buildings"):
			_drop_buildings(mi, removed, removed_half)
		elif n.contains("Sidewalk"):
			mi.scale.y = 0.35                              # Kerbs are flat to walk on, so draw them low enough to match
		elif n.contains("Trees"):
			_solid_uprights(mi, "Bark", 4.6)
		elif n.contains("Lamps"):
			_solid_uprights(mi, "Pole", 7.2)
		for i in range(mi.mesh.get_surface_count()):
			var m := mi.mesh.surface_get_material(i) as StandardMaterial3D
			if m == null:
				continue
			if m.resource_name.contains("LED"):
				_lamp_head_mat = m
				m.emission_enabled = true
	for h: Dictionary in data.get("hydrants", []):
		var hp := Vector3(h["x"], 0.0, h["z"])
		var known := hydrant_positions.any(func(q: Vector3) -> bool: return q.distance_to(hp) < 6.0)
		# Some map hydrants lie under a building's outline, where nobody could reach them
		var buried := false
		for b: Dictionary in blds:
			var o: Dictionary = b["obb"]
			var l := Basis(Vector3.UP, -float(o["yaw"])) * (hp - Vector3(o["cx"], 0.0, o["cz"]))
			buried = buried or (absf(l.x) < float(o["hx"]) + 0.5 and absf(l.z) < float(o["hz"]) + 0.5)
		if not known and not buried and absf(hp.x) < _world_half and absf(hp.z) < _world_half:
			hydrant_positions.append(hp)
	_add_block_lights(district)
	print("[BOOT] 800 m district: %d solid buildings, %d lots left to Station 9" % [blds.size() - removed.size(), removed.size()])
	return true


func _hits_keep_out(at: Vector3, half: Vector2, rot: Basis) -> bool:
	var ex := absf(rot.x.x) * half.x + absf(rot.z.x) * half.y
	var ez := absf(rot.x.z) * half.x + absf(rot.z.z) * half.y
	for r: Array in DISTRICT_KEEP_OUT:
		if at.x + ex > r[0] and at.x - ex < r[2] and at.z + ez > r[1] and at.z - ez < r[3]:
			return true
	return false


## Cuts the triangles of the removed lots out of a merged building mesh.
func _drop_buildings(mi: MeshInstance3D, to_local_lot: Array[Transform3D], half: Array[Vector2]) -> void:
	var src := mi.mesh
	var out := ArrayMesh.new()
	for s in range(src.get_surface_count()):
		var arrays := src.surface_get_arrays(s)
		var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var idx: PackedInt32Array = arrays[Mesh.ARRAY_INDEX] if arrays[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
		if idx.is_empty():
			idx = PackedInt32Array(range(verts.size()))
		var kept := PackedInt32Array()
		for i in range(0, idx.size(), 3):
			var mid := (verts[idx[i]] + verts[idx[i + 1]] + verts[idx[i + 2]]) / 3.0
			var inside := false
			for k in range(to_local_lot.size()):
				var p := to_local_lot[k] * mid
				if absf(p.x) < half[k].x and absf(p.z) < half[k].y:
					inside = true
					break
			if not inside:
				kept.append_array([idx[i], idx[i + 1], idx[i + 2]])
		if kept.is_empty():
			continue
		arrays[Mesh.ARRAY_INDEX] = kept
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		out.surface_set_material(out.get_surface_count() - 1, src.surface_get_material(s))
	mi.mesh = out


## Trunks and lamp posts are merged into one mesh. Finds each one by the ring of vertices it stands on.
func _solid_uprights(mi: MeshInstance3D, mat_name: String, height: float) -> void:
	var found: Dictionary = {}                             # 2 m cell -> AABB of one foot
	for s in range(mi.mesh.get_surface_count()):
		var m := mi.mesh.surface_get_material(s)
		if m == null or not m.resource_name.contains(mat_name):
			continue
		for v: Vector3 in (mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX] as PackedVector3Array):
			if v.y > 0.05:
				continue
			var key := Vector2i(floori(v.x / 2.0), floori(v.z / 2.0))
			var home := key
			for dx in range(-1, 2):
				for dz in range(-1, 2):
					var k := key + Vector2i(dx, dz)
					if found.has(k) and (found[k] as AABB).get_center().distance_to(v) < 1.5:
						home = k
			found[home] = (found[home] as AABB).expand(v) if found.has(home) else AABB(v, Vector3.ZERO)
	for k: Vector2i in found:
		var box: AABB = found[k]
		var c := box.get_center()
		_solid_post(c.x, c.z, maxf(0.10, maxf(box.size.x, box.size.z) * 0.5), height)


# =============================================================================
# 3. STATION 9 HERO GLB (AUTO-MEASURED AABB DATUM -> FLUSH AT Y = 0.0) & BAY 1
# =============================================================================

func _measure_node_aabb(root_node: Node3D) -> AABB:
	var has_any := false
	var combined := AABB()
	var stack: Array[Node] = [root_node]
	var inv_root := root_node.transform.affine_inverse()
	while not stack.is_empty():
		var cur: Node = stack.pop_back()
		if cur is MeshInstance3D:
			var mi := cur as MeshInstance3D
			if mi.visible and mi.mesh != null:
				var local_aabb := mi.mesh.get_aabb()
				# Compute transform relative to root_node
				var rel_xform := Transform3D.IDENTITY
				var walker: Node = mi
				while walker != null and walker != root_node:
					if walker is Node3D:
						rel_xform = (walker as Node3D).transform * rel_xform
					walker = walker.get_parent()
				var corners: Array[Vector3] = [
					local_aabb.position,
					local_aabb.position + Vector3(local_aabb.size.x, 0, 0),
					local_aabb.position + Vector3(0, local_aabb.size.y, 0),
					local_aabb.position + Vector3(0, 0, local_aabb.size.z),
					local_aabb.position + Vector3(local_aabb.size.x, local_aabb.size.y, 0),
					local_aabb.position + Vector3(local_aabb.size.x, 0, local_aabb.size.z),
					local_aabb.position + Vector3(0, local_aabb.size.y, local_aabb.size.z),
					local_aabb.position + local_aabb.size,
				]
				for pt in corners:
					var tp := rel_xform * pt
					if not has_any:
						combined = AABB(tp, Vector3.ZERO)
						has_any = true
					else:
						combined = combined.expand(tp)
		for child in cur.get_children():
			stack.append(child)
	var _unused := inv_root
	return combined


func _load_station9_and_bay1() -> void:
	station9_node = _load_glb("station9_hero_mobile", "res://assets/station9_hero.glb")
	if station9_node != null:
		station9_node.name = "Station9HeroGLB"
		world_root.add_child(station9_node)

		# Painted-in people have no body to bump into, and some stand in the bus lane
		for npc in station9_node.find_children("NPC_*", "Node3D", true, false):
			(npc as Node3D).visible = false

		# Auto-measure real GLB AABB and align ground apron plane cleanly to y = 0.0!
		# station9_hero.glb is baked in Portland DEM elevation: foundation skirts drop to ~46.31 m,
		# while the Bay 1 floor, front concrete apron, and SE Chavez Blvd asphalt sit at y = 48.68 m!
		var full_aabb := _measure_node_aabb(station9_node)
		station9_ground_datum = 48.68 if full_aabb.position.y > 20.0 else full_aabb.position.y
		station9_node.position.y = -station9_ground_datum
		print("[BOOT] Station 9 AABB min=(%.2f, %.2f, %.2f) max=(%.2f, %.2f, %.2f) -> shifted y=%.2fm (apron flush at y=0.00)" % [
			full_aabb.position.x, full_aabb.position.y, full_aabb.position.z,
			full_aabb.end.x, full_aabb.end.y, full_aabb.end.z, -station9_ground_datum
		])
	else:
		print("[BOOT] WARNING: station9_hero.glb missing — spawning fallback Station 9 bay box")
		_add_box(world_root, Vector3(-10.0, 4.0, -3.0), Vector3(16.0, 8.0, 18.0), _make_mat(Color(0.55, 0.22, 0.18)), true, 2)

	if station9_node != null:
		_add_station9_colliders()
	_spawn_bay1_door()


func _add_station9_colliders() -> void:
	_solid_rows(_walls, ST9_WALLS)
	_solid_rows(_walls, ST9_NEIGHBOURS)
	_solid_rows(_floors, ST9_FLOORS)
	_solid_rows(_props, ST9_PROPS)
	for r: Array in ST9_ROOFS:
		_solid_gable(_walls, r)
	for q: Array in ST9_POSTS + ST9_NEIGHBOUR_POSTS:
		_solid_post(q[0], q[1], q[2], q[3])
	# Stairs, solid underneath. The model puts a railing across the top, so they end there.
	_solid_wedge(_floors, [Vector2(-0.557, 0.06), Vector2(2.72, 3.83), Vector2(2.90, 3.83), Vector2(2.90, 0.06)], -0.88, 0.83)

	# The full model also has trees and parked vehicles; the mobile one does not
	if not station9_node.scene_file_path.contains("assets_mobile"):
		for t: Array in ST9_TREES:
			_solid_post(t[0], t[1], float(t[2]) + 0.04, 4.5)
	for n in station9_node.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.name.begins_with("Vehicle_") or mi.name.begins_with("Apparatus_"):
			var box := mi.mesh.get_aabb()
			var xf := station9_node.global_transform.affine_inverse() * mi.global_transform
			_solid_box(_parked, station9_node.transform * (xf * box.get_center()), box.size, xf.basis)


## A convex block with this X/Y side profile, from z = `from` to `to`.
func _solid_wedge(body: StaticBody3D, profile: Array, from: float, to: float) -> void:
	var pts := PackedVector3Array()
	for p: Vector2 in profile:
		for w: float in [from, to]:
			pts.append(Vector3(p.x, p.y, w))
	var cs := CollisionShape3D.new()
	var hull := ConvexPolygonShape3D.new()
	hull.points = pts
	cs.shape = hull
	body.add_child(cs)


## Animated Station 9 Bay 1 Overhead Roll-Up Door
func _spawn_bay1_door() -> void:
	bay1_door_body = _mover("Bay1OverheadDoor", L_WALL, world_root)
	bay1_height = BAY1_OPEN_HEIGHT if bay1_open else 0.0
	bay1_door_body.position = Vector3(BAY1_DOOR_POS.x, bay1_height, BAY1_DOOR_POS.z)
	_solid_box(bay1_door_body, Vector3(0.0, 2.225, 0.0), Vector3(0.16, 4.41, 4.38))
	var door := _load_glb("", "res://assets/station9_bay1_door.glb")
	if door != null:
		bay1_door_body.add_child(door)
	else:
		_add_box(bay1_door_body, Vector3(0.0, 2.1, 0.0), Vector3(0.18, 4.1, 4.3), _make_mat(Color(0.76, 0.16, 0.16)))


# =============================================================================
# 4. HYDRANTS, ENGINE 9, CHIEF C4 + TRAY, AMR MEDIC 309 & TRIMET LINE 75 BUS
# =============================================================================

func _spawn_hydrants() -> void:
	var hyd_sc := load("res://assets_v4/fire_hydrant_real.glb") as PackedScene
	var fallback_mat := _make_mat(Color(0.92, 0.72, 0.10), 0.45, 0.2)
	for i in range(hydrant_positions.size()):
		var hp: Vector3 = hydrant_positions[i]
		_solid_post(hp.x, hp.z, 0.27 if i == HYDRANT_IN_STATION_GLB else 0.24, 0.82)
		if i == HYDRANT_IN_STATION_GLB and station9_node != null:
			continue
		var holder := Node3D.new()
		holder.name = "FireHydrant_%d" % i
		holder.position = hp
		if hyd_sc != null:
			holder.add_child(hyd_sc.instantiate())
			for mi: MeshInstance3D in holder.find_children("*", "MeshInstance3D", true, false):
				mi.visibility_range_end = 90.0
		else:
			_add_box(holder, Vector3(0.0, 0.45, 0.0), Vector3(0.32, 0.90, 0.32), fallback_mat)
		world_root.add_child(holder)

	# Yellow 5" LDH supply hose visual (shown when connected to Engine 9!)
	ldh_hose_mesh = MeshInstance3D.new()
	ldh_hose_mesh.name = "LDHSupplyHose"
	var hcyl := CylinderMesh.new()
	hcyl.top_radius = 0.075
	hcyl.bottom_radius = 0.075
	hcyl.height = 1.0
	hcyl.radial_segments = 8
	ldh_hose_mesh.mesh = hcyl
	ldh_hose_mesh.material_override = _make_mat(Color(0.96, 0.78, 0.10), 0.55)
	ldh_hose_mesh.visible = false
	world_root.add_child(ldh_hose_mesh)


func _spawn_engine9() -> void:
	engine9_body = CharacterBody3D.new()
	engine9_body.name = "Engine9Pierce"
	engine9_body.collision_layer = L_VEHICLE
	engine9_body.collision_mask = RIG_BLOCKERS
	engine9_body.motion_mode = CharacterBody3D.MOTION_MODE_FLOATING
	engine9_body.wall_min_slide_angle = deg_to_rad(4.0)
	engine9_body.safe_margin = 0.04
	engine9_body.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_ON
	engine9_body.position = ENGINE9_SPAWN
	engine9_body.rotation.y = PI * 0.5  # Facing west (-X) toward Chavez Blvd
	world_root.add_child(engine9_body)
	_rig_shapes = _solid_hull(engine9_body, RIG_BOXES)

	engine9_visual = Node3D.new()
	engine9_visual.name = "VisualPivot"
	engine9_body.add_child(engine9_visual)

	var e9 := _load_glb("engine9_exterior_mobile", "res://assets_v4/engine9_exterior_pierce.glb")
	if e9 != null:
		var raw := _measure_node_aabb(e9).size
		e9.scale = Vector3(RIG_SIZE.x / raw.x, RIG_SIZE.y / raw.y, 1.0)
		engine9_visual.add_child(e9)
	else:
		_add_box(engine9_visual, Vector3(0.0, 1.6, 0.0), Vector3(2.5, 3.0, 9.2), _make_mat(Color(0.82, 0.10, 0.12), 0.35, 0.25))

	# The beacons stand on the roof: lit by themselves from a hand's breadth away it would burn out to white
	for mi: MeshInstance3D in engine9_visual.find_children("*", "MeshInstance3D", true, false):
		mi.layers = LAYER_RIG_SKIN

	# Code-3 lightbar: crimson on the driver's side, electric blue on the officer's
	var red_mat := _make_lamp_mat(Color(1.0, 0.05, 0.10))
	var blu_mat := _make_lamp_mat(Color(0.08, 0.34, 1.0))
	engine9_strobe_mats = [red_mat, blu_mat]
	for lens: Array in [[0.55, -1.77, Vector3(0.65, 0.16, 0.24)], [0.88, 4.40, Vector3(0.32, 0.18, 0.14)]]:
		_add_box(engine9_visual, Vector3(-lens[0], 3.02, lens[1]), lens[2], red_mat)
		_add_box(engine9_visual, Vector3(lens[0], 3.02, lens[1]), lens[2], blu_mat)
	engine9_strobe_red_l = _add_rig_light(Vector3(-1.5, 3.9, -2.4), red_mat.emission, 24.0)
	engine9_strobe_blu_l = _add_rig_light(Vector3(1.5, 3.9, -2.4), blu_mat.emission, 24.0)
	engine9_strobe_red_l.light_cull_mask = 0xFFFFF & ~LAYER_RIG_SKIN
	engine9_strobe_blu_l.light_cull_mask = 0xFFFFF & ~LAYER_RIG_SKIN
	# Low at the rear corners, where it skims the wet road and just tints the body sides
	engine9_bounce_red_l = _add_rig_light(Vector3(-2.1, 0.85, 5.3), red_mat.emission, 11.0)
	engine9_bounce_blu_l = _add_rig_light(Vector3(2.1, 0.85, 5.3), blu_mat.emission, 11.0)

	engine9_tail_mat = _make_lamp_mat(Color(1.0, 0.03, 0.02))
	for side: float in [-1.0, 1.0]:
		_add_box(engine9_visual, Vector3(1.02 * side, 1.02, 4.72), Vector3(0.20, 0.34, 0.06), engine9_tail_mat)

	# Dual Front Headlights
	var hl_mat := _make_mat(Color(1.0, 0.97, 0.86), 0.1)
	hl_mat.emission_enabled = true
	hl_mat.emission = Color(1.0, 0.96, 0.82)
	hl_mat.emission_energy_multiplier = 2.8
	engine9_headlight_mats = [hl_mat]
	_add_box(engine9_visual, Vector3(-0.85, 0.85, -4.68), Vector3(0.38, 0.20, 0.08), hl_mat)
	_add_box(engine9_visual, Vector3(0.85, 0.85, -4.68), Vector3(0.38, 0.20, 0.08), hl_mat)

	engine9_headlight_l = OmniLight3D.new()
	engine9_headlight_l.position = Vector3(0.0, 1.35, -7.2)
	engine9_headlight_l.light_color = Color(1.0, 0.95, 0.82)
	engine9_headlight_l.omni_range = 22.0
	engine9_headlight_l.light_energy = 2.2
	engine9_visual.add_child(engine9_headlight_l)
	_sync_engine9_headlights()


func _make_lamp_mat(col: Color) -> StandardMaterial3D:
	var m := _make_mat(col.darkened(0.45), 0.15)
	m.emission_enabled = true
	m.emission = col
	m.emission_energy_multiplier = 0.0
	return m


func _add_rig_light(at: Vector3, col: Color, reach: float) -> OmniLight3D:
	var l := OmniLight3D.new()
	l.position = at
	l.light_color = col
	l.omni_range = reach
	l.visible = false
	engine9_visual.add_child(l)
	return l


func _sync_engine9_headlights() -> void:
	var lit := engine9_headlights_on and (weather_mode != WEATHER_DAY or is_driving_engine9)
	if engine9_headlight_l:
		engine9_headlight_l.visible = lit
	for hm in engine9_headlight_mats:
		hm.emission_energy_multiplier = 3.2 if engine9_headlights_on else 0.1


func _spawn_chief_c4() -> void:
	chief_c4_root = Node3D.new()
	chief_c4_root.name = "ChiefC4CommandRig"
	chief_c4_root.position = CHIEF_C4_SPAWN
	chief_c4_root.rotation.y = PI * 0.5  # Parallel to Engine 9, facing west toward Chavez Blvd
	world_root.add_child(chief_c4_root)

	var c4 := _load_glb("v11_chief_c4_truck_mobile", "res://assets_v4/v11_chief_c4_truck.glb")
	if c4 != null:
		chief_c4_root.add_child(c4)
	else:
		_add_box(chief_c4_root, Vector3(0.0, 1.05, 0.0), Vector3(2.0, 2.0, 5.8), _make_mat(Color(0.75, 0.10, 0.12)))
	chief_c4_body = _static_body("ChiefC4Body", L_VEHICLE, chief_c4_root)
	_solid_hull(chief_c4_body, C4_BOXES)

	# Interactive 1.45 m Slide-Out Extendobed Command Tray
	chief_c4_tray = _mover("ExtendobedTray", L_VEHICLE, chief_c4_root)
	chief_c4_tray.position = Vector3(0.0, 0.782, C4_TRAY_STOWED_Z)
	_solid_box(chief_c4_tray, C4_TRAY_BOX[0], C4_TRAY_BOX[1])
	var tray := _load_glb("v11_chief_c4_tray_mobile", "res://assets_v4/v11_chief_c4_tray.glb")
	if tray != null:
		chief_c4_tray.add_child(tray)
	else:
		_add_box(chief_c4_tray, Vector3(0.0, 0.35, 0.0), Vector3(1.4, 0.7, 1.9), _make_mat(Color(0.32, 0.35, 0.40)))

	chief_c4_worklight = OmniLight3D.new()
	chief_c4_worklight.position = Vector3(0.0, 1.95, 2.9)
	chief_c4_worklight.light_color = Color(1.0, 0.90, 0.72)
	chief_c4_worklight.omni_range = 6.5
	chief_c4_worklight.light_energy = 1.6
	chief_c4_worklight.visible = false
	chief_c4_root.add_child(chief_c4_worklight)


func _spawn_amr_and_trimet() -> void:
	# 1. AMR Multnomah County Medic 309
	amr_root = Node3D.new()
	amr_root.name = "AMRMedic309"
	amr_root.position = AMR_SPAWN
	amr_root.rotation_degrees.y = -6.0       # Parked at the kerb, clear of the bus lane
	world_root.add_child(amr_root)

	var amr := _load_glb("v11_amr_ambulance_mobile", "res://assets_v4/v11_amr_ambulance.glb")
	if amr != null:
		amr_root.add_child(amr)
	else:
		_add_box(amr_root, Vector3(0.0, 1.35, 0.0), Vector3(2.3, 2.6, 6.6), _make_mat(Color(0.94, 0.94, 0.96)))
	amr_body = _static_body("AMRBody", L_VEHICLE, amr_root)
	_solid_hull(amr_body, AMR_BOXES)

	amr_strobe_mat = _make_mat(Color(1.0, 0.16, 0.12), 0.15)
	amr_strobe_mat.emission_enabled = true
	amr_strobe_mat.emission = Color(1.0, 0.18, 0.12)
	amr_strobe_mat.emission_energy_multiplier = 0.0
	_add_box(amr_root, Vector3(0.0, 2.80, -2.2), Vector3(1.6, 0.16, 0.22), amr_strobe_mat)

	amr_strobe_l = OmniLight3D.new()
	amr_strobe_l.position = Vector3(0.0, 3.1, -2.2)
	amr_strobe_l.light_color = Color(1.0, 0.22, 0.16)
	amr_strobe_l.omni_range = 18.0
	amr_strobe_l.light_energy = 0.0
	amr_strobe_l.visible = false
	amr_root.add_child(amr_strobe_l)

	# 2. Animated TriMet Line 75 Bus cruising Southbound along SE Cesar E Chavez Blvd
	trimet_bus_root = _mover("TriMetLine75Bus", L_VEHICLE, world_root)
	trimet_bus_root.position = Vector3(CHAVEZ_X - 3.6, 0.0, trimet_bus_z)
	trimet_bus_root.rotation.y = PI  # Facing +Z (Southbound on west side of Chavez Blvd)
	_solid_hull(trimet_bus_root, BUS_BOXES)
	var bus := _load_glb("v10_veh_trimet_bus_mobile", "res://assets_v4/v10_veh_trimet_bus.glb")
	if bus != null:
		trimet_bus_root.add_child(bus)
	else:
		_add_box(trimet_bus_root, Vector3(0.0, 1.5, 0.0), Vector3(2.5, 3.0, 11.8), _make_mat(Color(0.10, 0.36, 0.68)))


# =============================================================================
# 5. VOLUMETRIC MULTI-CARD FIRE, RISING SMOKE, WATER STREAM & STEAM POOLS
# =============================================================================

func _make_soft_puff_texture(core_c: Color, edge_c: Color) -> ImageTexture:
	var img := Image.create(32, 32, false, Image.FORMAT_RGBA8)
	for y in range(32):
		for x in range(32):
			var dx := (float(x) - 15.5) / 15.5
			var dy := (float(y) - 15.5) / 15.5
			var d := sqrt(dx * dx + dy * dy)
			var a := clampf(1.0 - d * d, 0.0, 1.0)
			a = a * a
			var c := edge_c.lerp(core_c, clampf(1.0 - d, 0.0, 1.0))
			c.a = a
			img.set_pixel(x, y, c)
	return ImageTexture.create_from_image(img)


## A flame cut out of jagged tongues: pale yellow heart, orange body, crimson tips. 64 x 96, v = 0 at its foot.
func _make_flame_texture(seed_val: int) -> ImageTexture:
	const W := 64
	const H := 96
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_val
	# Centre, half width, height, lean, phase
	var tongues: Array[PackedFloat32Array] = [PackedFloat32Array([rng.randf_range(-0.08, 0.08), 0.52, 0.97, rng.randf_range(-0.20, 0.20), rng.randf_range(0.0, TAU)])]
	for i in range(4):
		var cx := lerpf(-0.60, 0.60, float(i) / 3.0)
		tongues.append(PackedFloat32Array([cx + rng.randf_range(-0.07, 0.07), rng.randf_range(0.20, 0.30),
			rng.randf_range(0.48, 0.84), -cx * 0.15 + rng.randf_range(-0.14, 0.14), rng.randf_range(0.0, TAU)]))
	var img := Image.create(W, H, false, Image.FORMAT_RGBA8)
	for y in range(H):
		var v := 1.0 - (float(y) + 0.5) / float(H)
		for x in range(W):
			var u := (float(x) + 0.5) / float(W) * 2.0 - 1.0
			var heat := 0.0
			for t in tongues:
				var s := v / t[2]
				if s >= 1.0:
					continue
				var off := u - (t[0] + t[3] * s * s + 0.09 * s * sin(s * 8.0 + t[4]))
				var half := t[1] * pow(1.0 - s, 0.8) * (0.70 + 0.50 * sin(PI * minf(1.0, s * 1.7)))
				half *= 1.0 + 0.17 * sin(v * 34.0 + t[4] + signf(off) * 1.9) + 0.09 * sin(v * 71.0 - t[4])
				heat = maxf(heat, (1.0 - absf(off) / maxf(half, 0.001)) * (1.0 - 0.62 * s))
			var a := smoothstep(0.0, 0.13, heat) * smoothstep(0.0, 0.08, v) * smoothstep(1.0, 0.92, absf(u))
			var c := Color(0.70, 0.05, 0.02).lerp(Color(1.0, 0.33, 0.03), smoothstep(0.06, 0.26, heat))
			c = c.lerp(Color(1.0, 0.68, 0.13), smoothstep(0.24, 0.46, heat)).lerp(Color(1.0, 0.96, 0.70), smoothstep(0.42, 0.70, heat))
			c.a = a
			img.set_pixel(x, y, c)
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


## A rolling cloud: lobes with lit tops and dark undersides, for smoke and steam alike. White, to be tinted per instance.
## `contrast`: 1 = heavy shadows between the lobes, 0 = evenly white.
func _make_cloud_texture(seed_val: int, contrast: float) -> ImageTexture:
	const N := 64
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_val
	var lobes: Array[Vector3] = [Vector3(0.0, 0.0, 0.56)]      # x, y, radius
	for i in range(9):
		var at := Vector2.from_angle(TAU * float(i) / 9.0 + rng.randf_range(-0.25, 0.25)) * rng.randf_range(0.38, 0.56)
		lobes.append(Vector3(at.x, at.y, rng.randf_range(0.24, 0.38)))
	var img := Image.create(N, N, false, Image.FORMAT_RGBA8)
	for y in range(N):
		for x in range(N):
			var p := Vector2((float(x) + 0.5) / N * 2.0 - 1.0, (float(y) + 0.5) / N * 2.0 - 1.0)
			var dens := 0.0
			var lit := 0.0
			for l in lobes:
				var d := (p - Vector2(l.x, l.y)) / l.z
				var k := maxf(0.0, 1.0 - d.length_squared())
				dens += k
				lit += k * (0.72 - 0.38 * d.y)
			var shade := lerpf(1.0, clampf(lit / maxf(dens, 0.001), 0.35, 1.0), contrast)
			img.set_pixel(x, y, Color(shade, shade, shade, smoothstep(0.0, 0.75, dens) * smoothstep(1.0, 0.80, p.length())))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


## Unshaded, see-through and always facing the camera. Without keep_scale a billboard ignores the scale of its node.
func _make_card_mat(tex: Texture2D, priority: int) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	m.billboard_keep_scale = true
	m.albedo_texture = tex
	m.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	m.disable_fog = true
	m.render_priority = priority
	m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA      # Never a full-screen card in a firefighter's face
	m.distance_fade_min_distance = 0.5
	m.distance_fade_max_distance = 1.8
	m.vertex_color_is_srgb = true
	return m


## One MultiMesh whose instances are written into a buffer of 16 floats each: a 3x4 transform, then a colour.
func _make_fx_pool(node_name: String, mesh: Mesh, mat: Material, slots: int, parent: Node3D) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = mesh
	mm.instance_count = slots
	var node := MultiMeshInstance3D.new()
	node.name = node_name
	node.multimesh = mm
	node.material_override = mat
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	node.custom_aabb = AABB(Vector3(-500, -50, -500), Vector3(1000, 150, 1000))    # Spares a new bounding box every frame
	node.visible = false
	parent.add_child(node)
	return node


static func _put_instance(buf: PackedFloat32Array, i: int, b: Basis, at: Vector3, col: Color) -> void:
	var o := i * 16
	buf[o] = b.x.x
	buf[o + 1] = b.y.x
	buf[o + 2] = b.z.x
	buf[o + 3] = at.x
	buf[o + 4] = b.x.y
	buf[o + 5] = b.y.y
	buf[o + 6] = b.z.y
	buf[o + 7] = at.y
	buf[o + 8] = b.x.z
	buf[o + 9] = b.y.z
	buf[o + 10] = b.z.z
	buf[o + 11] = at.z
	buf[o + 12] = col.r
	buf[o + 13] = col.g
	buf[o + 14] = col.b
	buf[o + 15] = col.a


static func _hide_instance(buf: PackedFloat32Array, i: int) -> void:
	for k in range(16):
		buf[i * 16 + k] = 0.0


func _spawn_fire_system() -> void:
	_fire_root = Node3D.new()                          # In the house's own frame: front wall at x = 4.8, porch out to x = 7.3
	_fire_root.name = "StructureFire_1713"
	_fire_root.position = FIRE_TARGET_POS
	_fire_root.visible = false
	world_root.add_child(_fire_root)

	for i in range(3):
		var m := _make_card_mat(_make_flame_texture(1713 + i * 37), 2)
		m.billboard_mode = BaseMaterial3D.BILLBOARD_FIXED_Y
		m.albedo_color = Color(1.35, 1.25, 1.2)
		_flame_mats.append(m)
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE
	quad.center_offset = Vector3(0.0, 0.5, 0.0)        # Stands on its foot, so it grows upward

	var rng := RandomNumberGenerator.new()
	rng.seed = 1713
	# Foot x, y, z, width, height, 1 = held back by a shut front door
	for c: Array in [
		[5.15, 0.72, -0.22, 1.25, 2.30, 1], [5.45, 0.72, 0.28, 1.10, 1.85, 1], [5.55, 1.75, 0.0, 1.50, 1.35, 1],     # Doorway, curling up under the porch roof
		[5.10, 1.35, -3.05, 1.15, 1.75, 0], [5.22, 1.40, -2.50, 1.05, 1.45, 0],                                       # Front windows
		[5.10, 1.35, 2.50, 1.15, 1.60, 0], [5.22, 1.40, 3.05, 1.05, 1.80, 0],
		[5.10, 3.85, -2.85, 1.45, 2.35, 0], [5.10, 3.85, 2.75, 1.35, 2.05, 0],                                        # Upper windows
		[5.60, 3.27, -0.70, 1.30, 1.50, 0], [5.95, 3.27, 1.10, 1.05, 1.15, 0],                                        # Running along the porch roof
		[3.00, 0.75, -1.50, 2.00, 2.60, 0], [2.40, 0.75, 0.60, 2.10, 2.70, 0], [3.40, 0.75, 2.90, 1.80, 2.30, 0],     # Living room
	]:
		var mi := MeshInstance3D.new()
		mi.mesh = quad
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.position = Vector3(c[0], c[1], c[2])
		_fire_root.add_child(mi)
		_fire_cards.append({"node": mi, "base": mi.position, "w": c[3], "h": c[4], "door": c[5] == 1, "phase": rng.randf_range(0.0, TAU)})

	# Soft light in the air around the openings
	var halo_mat := _make_card_mat(_make_soft_puff_texture(Color(1.0, 0.56, 0.18), Color(0.95, 0.20, 0.03)), 1)
	halo_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	halo_mat.albedo_color = Color(0.55, 0.50, 0.45)
	var halo_quad := QuadMesh.new()
	halo_quad.size = Vector2.ONE
	for c: Array in [[5.3, 1.9, 0.0, 3.4], [5.2, 2.2, -2.8, 2.9], [5.2, 2.2, 2.8, 2.9], [5.2, 4.7, -2.8, 3.2], [5.2, 4.7, 2.8, 3.0]]:
		var halo := MeshInstance3D.new()
		halo.mesh = halo_quad
		halo.material_override = halo_mat
		halo.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		halo.position = Vector3(c[0], c[1], c[2])
		halo.set_meta("size", c[3])
		_fire_root.add_child(halo)
		_fire_halos.append(halo)

	# Charcoal smoke rolling up from just above the porch roof
	var smoke_mat := _make_card_mat(_make_cloud_texture(39, 1.0), 0)
	smoke_mat.vertex_color_use_as_albedo = true
	_smoke_mm = _make_fx_pool("SmokeColumn", halo_quad, smoke_mat, SMOKE_SLOTS, _fire_root)
	_smoke_mm.visible = true
	_smoke_buf.resize(SMOKE_SLOTS * 16)
	for i in range(SMOKE_SLOTS):
		_smoke_puffs.append({
			"t": float(i) / float(SMOKE_SLOTS),
			"z": [-2.8, 0.2, 2.8, -1.2][i % 4] + rng.randf_range(-0.5, 0.5),
			"phase": rng.randf_range(0.0, TAU),
			"stretch": rng.randf_range(0.85, 1.2),
		})

	_fire_light = OmniLight3D.new()
	_fire_light.position = Vector3(6.3, 2.2, 0.0)      # Under the porch roof: posts, steps and the attack crew are lit from the fire
	_fire_light.light_color = Color(1.0, 0.42, 0.11)
	_fire_light.omni_range = 20.0
	_fire_root.add_child(_fire_light)


func _spawn_water_and_steam_pools() -> void:
	# 1. Pressurized stream: small spheres drawn out along their own flight, so together they read as one foaming jet
	var water_mat := StandardMaterial3D.new()
	water_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	water_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	water_mat.vertex_color_use_as_albedo = true
	water_mat.vertex_color_is_srgb = true
	water_mat.render_priority = 3
	var w_sph := SphereMesh.new()
	w_sph.radius = 0.14
	w_sph.height = 0.28
	w_sph.radial_segments = 6
	w_sph.rings = 4
	_water_mm = _make_fx_pool("WaterStreamPool", w_sph, water_mat, WATER_SLOTS, world_root)
	_water_buf.resize(WATER_SLOTS * 16)
	for i in range(WATER_SLOTS):
		_water_particles.append({"alive": false, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "life": 0.0, "due": -1.0, "reach": 0.0, "shift": Vector3.ZERO})

	# 2. White steam off the fire
	var steam_mat := _make_card_mat(_make_cloud_texture(212, 0.30), 3)
	steam_mat.vertex_color_use_as_albedo = true
	var st_quad := QuadMesh.new()
	st_quad.size = Vector2.ONE
	_steam_mm = _make_fx_pool("SteamBurstPool", st_quad, steam_mat, STEAM_SLOTS, world_root)
	_steam_buf.resize(STEAM_SLOTS * 16)
	for i in range(STEAM_SLOTS):
		_steam_particles.append({"alive": false, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "life": 0.0, "max_life": 1.4})


## Fine slanted streaks in a box of air that is wrapped round the camera, so driving runs through the rain
func _spawn_rain_pool() -> void:
	var rain_mat := StandardMaterial3D.new()
	rain_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rain_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rain_mat.vertex_color_use_as_albedo = true
	rain_mat.vertex_color_is_srgb = true
	var r_box := BoxMesh.new()
	r_box.size = Vector3(0.004, 1.10, 0.004)
	_rain_mm = _make_fx_pool("NightRainPool", r_box, rain_mat, RAIN_STREAKS, world_root)
	_rain_buf.resize(RAIN_STREAKS * 16)
	var rng := RandomNumberGenerator.new()
	rng.seed = 404
	for i in range(RAIN_STREAKS):
		_rain_drops.append(Vector3(rng.randf(), rng.randf(), rng.randf()) * RAIN_BOX)


# =============================================================================
# 6. 3RD-PERSON / 1ST-PERSON ARTICULATED PF&R FIREFIGHTER + CAMERA
# =============================================================================

func _spawn_player() -> void:
	player_body = CharacterBody3D.new()
	player_body.name = "FirefighterPlayer"
	player_body.collision_layer = L_PLAYER
	player_body.collision_mask = SOLID
	player_body.safe_margin = 0.04
	player_body.max_slides = 6
	player_body.floor_max_angle = deg_to_rad(50.0)
	player_body.floor_snap_length = 0.25
	player_body.platform_floor_layers = L_GROUND       # A passing bus never drags anyone along
	player_body.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_ON
	player_body.position = PLAYER_SPAWN
	world_root.add_child(player_body)

	_player_shape = CollisionShape3D.new()
	_player_capsule = CapsuleShape3D.new()
	_player_capsule.radius = PLAYER_RADIUS
	_player_capsule.height = PLAYER_HEIGHT
	_player_shape.shape = _player_capsule
	_player_shape.position = Vector3(0.0, PLAYER_HEIGHT * 0.5, 0.0)
	player_body.add_child(_player_shape)
	_free_shape = CapsuleShape3D.new()
	_free_shape.radius = PLAYER_RADIUS - 0.04

	player_model = Node3D.new()
	player_model.name = "FirefighterModel"
	player_body.add_child(player_model)

	var inst := _load_glb("hero_firefighter_mobile", "res://assets_v4/hero_firefighter_pfr.glb")
	if inst != null:
		player_model.add_child(inst)
		_ff_pelvis = inst.find_child("Pelvis", true, false) as Node3D
		_ff_spine = inst.find_child("Spine", true, false) as Node3D
		_ff_hip_l = inst.find_child("HipL", true, false) as Node3D
		_ff_hip_r = inst.find_child("HipR", true, false) as Node3D
		_ff_knee_l = inst.find_child("KneeL", true, false) as Node3D
		_ff_knee_r = inst.find_child("KneeR", true, false) as Node3D
		_ff_sh_l = inst.find_child("ShoulderL", true, false) as Node3D
		_ff_sh_r = inst.find_child("ShoulderR", true, false) as Node3D
		_ff_el_l = inst.find_child("ElbowL", true, false) as Node3D
		_ff_el_r = inst.find_child("ElbowR", true, false) as Node3D
		_ff_ankle_l = inst.find_child("AnkleL", true, false) as Node3D
		_ff_ankle_r = inst.find_child("AnkleR", true, false) as Node3D
		_ff_pelvis_y = _ff_pelvis.position.y if _ff_pelvis != null else 0.0
		_ff_helmet = inst.find_child("Helmet", true, false) as Node3D
		_ff_scba = inst.find_child("SCBA_Pack", true, false) as Node3D
		_ff_pass_led = inst.find_child("PASS_LED", true, false) as Node3D
		_ff_tool_socket = inst.find_child("ToolSocketR", true, false) as Node3D
	else:
		# Clean procedural fallback firefighter
		var coat_mat := _make_mat(Color(0.76, 0.64, 0.42), 0.78)
		var hel_mat := _make_mat(Color(0.92, 0.76, 0.14), 0.32)
		_add_box(player_model, Vector3(0.0, 0.95, 0.0), Vector3(0.46, 0.95, 0.28), coat_mat)
		_add_box(player_model, Vector3(0.0, 1.62, 0.0), Vector3(0.28, 0.26, 0.30), hel_mat)
		_ff_tool_socket = Node3D.new()
		_ff_tool_socket.position = Vector3(0.28, 1.05, -0.35)
		player_model.add_child(_ff_tool_socket)

	# Equip real PF&R Water Nozzle & 6-ft NY Roof Hook in ToolSocketR
	if _ff_tool_socket != null:
		var noz_sc := load("res://assets_v4/e9_water_nozzle.glb") as PackedScene
		if noz_sc != null:
			_tool_nozzle = noz_sc.instantiate() as Node3D
			_ff_tool_socket.add_child(_tool_nozzle)
			var box := _measure_node_aabb(_tool_nozzle)
			_nozzle_tip = Vector3(box.get_center().x, box.get_center().y, box.position.z)
		var hook_sc := load("res://assets_v4/pfr_ny_roof_hook.glb") as PackedScene
		if hook_sc != null:
			_tool_hook = hook_sc.instantiate() as Node3D
			_tool_hook.visible = false
			_ff_tool_socket.add_child(_tool_hook)

	player_model.rotation.y = player_cam_yaw

	player_camera = Camera3D.new()
	player_camera.name = "MainCamera"
	player_camera.fov = 66.0
	player_camera.near = 0.12
	player_camera.far = 420.0 if _has_district else 320.0
	player_camera.current = true
	world_root.add_child(player_camera)


# =============================================================================
# 7. SUBSYSTEM WIRING (MOBILE TOUCH, PUMP PANEL, RADIAL WHEEL, SIREN, HUD)
# =============================================================================

func _setup_subsystems_and_hud() -> void:
	siren_audio = SirenAudioSynthesizer.new()
	add_child(siren_audio)

	pump_panel = PumpPanelController.new()
	add_child(pump_panel)
	pump_panel.panel_toggled.connect(_on_pump_panel_toggled)
	pump_panel.water_source_warning.connect(func(msg: String): _show_toast(msg, 2.8))

	touch_controls = MobileTouchControls.new()
	# Read touch controls directly via polling + signals so zero duplicate key events fire!
	touch_controls.inject_input_events = false
	add_child(touch_controls)
	touch_controls.action_pressed.connect(_on_touch_action_pressed)
	touch_controls.action_released.connect(_on_touch_action_released)
	touch_controls.set_pill_active("turnouts", turnouts_on)

	# Add RadialWheelAndGamepad AFTER MobileTouchControls per its contract
	radial_wheel = RadialWheelAndGamepad.new()
	add_child(radial_wheel)
	radial_wheel.wheel_action_triggered.connect(_on_radial_or_pad_action)
	radial_wheel.controller_action.connect(_on_radial_or_pad_action)

	_build_lite_hud()
	touch_controls.layout_changed.connect(_apply_hud_metrics)
	_apply_hud_metrics()


## A smoked-glass box. Sizes are in points and turned into pixels by _apply_hud_metrics().
func _hud_style(border: Color, radius: float = 10.0, pad: Vector2 = Vector2(8.0, 6.0), bg: Color = MobileTouchControls.COL_BG_DARK) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.anti_aliasing = true
	_hud_styles.append({"box": sb, "radius": radius, "pad": pad})
	return sb


func _hud_font(c: Control, pt: float, col: Color) -> void:
	c.add_theme_color_override("font_color", col)
	_hud_fonts.append({"node": c, "pt": pt})


func _hud_label(parent: Control, txt: String, pt: float, col: Color, centred: bool = false) -> Label:
	var l := Label.new()
	l.text = txt
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	if centred:
		l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		l.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_hud_font(l, pt, col)
	parent.add_child(l)
	return l


func _hud_panel(parent: Control, style: StyleBoxFlat) -> PanelContainer:
	var p := PanelContainer.new()
	p.mouse_filter = Control.MOUSE_FILTER_IGNORE
	p.add_theme_stylebox_override("panel", style)
	parent.add_child(p)
	return p


func _hud_bar(parent: Control, max_value: float, col: Color) -> ProgressBar:
	var b := ProgressBar.new()
	b.max_value = max_value
	b.show_percentage = false
	b.mouse_filter = Control.MOUSE_FILTER_IGNORE
	b.add_theme_stylebox_override("background", _hud_style(Color.TRANSPARENT, 3.0, Vector2.ZERO, Color(1.0, 1.0, 1.0, 0.14)))
	b.add_theme_stylebox_override("fill", _hud_style(Color.TRANSPARENT, 3.0, Vector2.ZERO, col))
	parent.add_child(b)
	return b


func _full_rect(parent: Node, shown: bool = true) -> Control:
	var c := Control.new()
	c.set_anchors_preset(Control.PRESET_FULL_RECT)
	c.mouse_filter = Control.MOUSE_FILTER_IGNORE
	c.visible = shown
	parent.add_child(c)
	return c


func _build_lite_hud() -> void:
	_hud_layer = CanvasLayer.new()
	_hud_layer.name = "LiteHUD"
	_hud_layer.layer = 10
	add_child(_hud_layer)

	var root := _full_rect(_hud_layer)
	_hud_main = _full_rect(root)

	# 1. SCBA Scott Air-Pak Visor Vignette & Air Bar (hidden unless ON AIR)
	_scba_overlay = _full_rect(_hud_main, false)
	var visor := _hud_panel(_scba_overlay, StyleBoxFlat.new())
	visor.set_anchors_preset(Control.PRESET_FULL_RECT)
	_visor_style = visor.get_theme_stylebox("panel") as StyleBoxFlat
	_visor_style.bg_color = Color(0.05, 0.14, 0.22, 0.10)
	_visor_style.border_color = Color(0.02, 0.04, 0.07, 0.72)
	_scba_card = _hud_panel(_scba_overlay, _hud_style(Color(0.32, 0.88, 1.0, 0.60)))
	var scba_vb := VBoxContainer.new()
	scba_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_scba_card.add_child(scba_vb)
	_lbl_scba_psi = _hud_label(scba_vb, "SCOTT SCBA: 4500 PSI", 11.0, Color(0.45, 0.94, 1.0))
	_scba_bar = _hud_bar(scba_vb, 4500.0, Color(0.32, 0.88, 1.0, 0.95))
	_scba_bar.value = 4500.0

	# 2. Lightweight FLIR K65 TIC Thermal Overlay (NO SubViewport — zero extra GPU pass!)
	_tic_overlay = _full_rect(_hud_main, false)
	var tic_tint := ColorRect.new()
	tic_tint.set_anchors_preset(Control.PRESET_FULL_RECT)
	tic_tint.color = Color(0.08, 0.12, 0.36, 0.28)
	tic_tint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_tic_overlay.add_child(tic_tint)
	_tic_header = _hud_panel(_tic_overlay, _hud_style(Color(1.0, 0.48, 0.18, 0.70)))
	_lbl_tic_temp = _hud_label(_tic_header, "FLIR K65 TIC  •  AMBIENT 64°F", 11.0, Color(1.0, 0.82, 0.36), true)
	_tic_box = _hud_panel(_tic_overlay, _hud_style(Color(1.0, 0.72, 0.16, 0.95), 6.0, Vector2.ZERO, Color(1.0, 0.30, 0.08, 0.16)))
	_tic_box.visible = false

	# 3. Top-left telemetry card with the SKY / TOOL / WHEEL pills under it
	_stat_col = VBoxContainer.new()
	_stat_col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hud_main.add_child(_stat_col)
	_stat_card = _hud_panel(_stat_col, _hud_style(Color(1.0, 0.36, 0.34, 0.58)))
	_stat_card.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	var stat_vb := VBoxContainer.new()
	stat_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_stat_card.add_child(stat_vb)
	_lbl_mode = _hud_label(stat_vb, "STATION 9 LITE  •  ON FOOT", 12.0, Color(0.98, 0.96, 0.92))
	_lbl_stats = _hud_label(stat_vb, "0 MPH | 60 FPS | 125 PSI | 500 GAL", 11.0, Color(0.68, 0.84, 0.96))

	var btn_row := HBoxContainer.new()
	btn_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_stat_col.add_child(btn_row)
	_btn_weather = _make_hud_button("SKY: DAY", Color(0.42, 0.78, 1.0, 0.62))
	_btn_weather.pressed.connect(func(): _apply_weather_mode(weather_mode + 1))
	btn_row.add_child(_btn_weather)
	_btn_tool = _make_hud_button("TOOL: NOZZLE", Color(0.98, 0.78, 0.30, 0.60))
	_btn_tool.pressed.connect(_toggle_tool)
	btn_row.add_child(_btn_tool)
	_btn_wheel = _make_hud_button("WHEEL", Color(1.0, 0.42, 0.38, 0.64))
	_btn_wheel.pressed.connect(func():
		if radial_wheel.is_wheel_open():
			radial_wheel.close_wheel(false)
		else:
			radial_wheel.open_wheel()
	)
	btn_row.add_child(_btn_wheel)

	# 4. Structure Fire Knockdown Progress Card (visible when DISPATCH fire active)
	_fire_bar_panel = _hud_panel(_hud_main, _hud_style(Color(1.0, 0.46, 0.20, 0.80), 10.0, Vector2(8.0, 4.0), Color(0.17, 0.04, 0.03, 0.80)))
	_fire_bar_panel.visible = false
	var fb_vb := VBoxContainer.new()
	fb_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_bar_panel.add_child(fb_vb)
	_lbl_fire_status = _hud_label(fb_vb, "1713 SE 39TH AVE — KNOCKDOWN 0%", 11.0, Color(1.0, 0.90, 0.65), true)
	_lbl_fire_victim = _hud_label(fb_vb, "", 9.5, Color(1.0, 0.72, 0.50), true)
	_fire_bar_fill = _hud_bar(fb_vb, 100.0, Color(1.0, 0.52, 0.16, 0.95))

	# 5. Bottom-centre prompt (keyboard play only) and the toast
	_prompt_panel = _hud_panel(root, _hud_style(Color(1.0, 0.80, 0.28, 0.66), 16.0))
	_prompt_panel.visible = false
	_lbl_prompt = _hud_label(_prompt_panel, "", 12.0, Color(1.0, 0.96, 0.86), true)
	_toast_panel = _hud_panel(root, _hud_style(Color(0.28, 0.96, 0.58, 0.72), 14.0, Vector2(12.0, 6.0), Color(0.03, 0.11, 0.09, 0.84)))
	_toast_panel.visible = false
	_lbl_toast = _hud_label(_toast_panel, "", 12.0, Color(0.92, 1.0, 0.95), true)


func _make_hud_button(txt: String, border: Color) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	_hud_font(b, 11.0, Color(0.96, 0.98, 1.0))
	var pad := Vector2(10.0, 4.0)
	b.add_theme_stylebox_override("normal", _hud_style(border, 18.0, pad))
	b.add_theme_stylebox_override("hover", _hud_style(border.lightened(0.2), 18.0, pad, MobileTouchControls.COL_BG_DARK.lightened(0.10)))
	b.add_theme_stylebox_override("pressed", _hud_style(Color.WHITE, 18.0, pad, Color(0.22, 0.27, 0.33, 0.90)))
	return b


## Sizes the whole HUD from the touch controls' scale and safe margins. Runs again whenever those change.
func _apply_hud_metrics() -> void:
	if _hud_main == null:
		return
	var u := touch_controls.get_ui_scale()
	var ins := touch_controls.get_safe_insets()
	var canvas := touch_controls.get_canvas_size()
	for s in _hud_styles:
		var sb: StyleBoxFlat = s["box"]
		var pad: Vector2 = s["pad"]
		sb.set_corner_radius_all(roundi(float(s["radius"]) * u))
		sb.set_border_width_all(maxi(1, roundi(MobileTouchControls.HAIRLINE_PT * u)) if sb.border_color.a > 0.0 else 0)
		sb.content_margin_left = pad.x * u
		sb.content_margin_right = pad.x * u
		sb.content_margin_top = pad.y * u
		sb.content_margin_bottom = pad.y * u
	for fnt in _hud_fonts:
		(fnt["node"] as Control).add_theme_font_size_override("font_size", maxi(8, roundi(float(fnt["pt"]) * u)))
	_visor_style.set_border_width_all(roundi(18.0 * u))
	for box: BoxContainer in [_stat_col, _btn_weather.get_parent()]:
		box.add_theme_constant_override("separation", roundi(6.0 * u))
	for box: BoxContainer in [_lbl_mode.get_parent(), _lbl_fire_status.get_parent(), _lbl_scba_psi.get_parent()]:
		box.add_theme_constant_override("separation", roundi(2.0 * u))
	for b: Button in [_btn_weather, _btn_tool, _btn_wheel]:
		b.custom_minimum_size = Vector2(54.0, 36.0) * u
	_btn_tool.visible = not is_driving_engine9         # Nobody swaps nozzles at the wheel
	_scba_bar.custom_minimum_size.y = 6.0 * u
	_fire_bar_fill.custom_minimum_size.y = 5.0 * u

	# Level with the touch pills on the right, which start 4 pt below the safe top
	_stat_col.position = Vector2(ins.x, ins.y + 4.0 * u)
	_stat_col.size = Vector2.ZERO
	_scba_card.position = Vector2(ins.x, ins.y + 98.0 * u)
	_scba_card.custom_minimum_size.x = 190.0 * u
	_scba_card.size = Vector2.ZERO
	_tic_box.size = Vector2.ONE * 72.0 * u
	_prompt_panel.size = Vector2(minf(420.0 * u, canvas.x - ins.x - ins.z), 34.0 * u)
	_prompt_panel.position = Vector2((canvas.x - _prompt_panel.size.x) * 0.5, canvas.y - ins.w - _prompt_panel.size.y)
	_stack_banners()

	if pump_panel.has_method("set_ui_metrics"):
		pump_panel.call("set_ui_metrics", u, ins)
	if pump_panel.has_method("set_touch_ui"):
		pump_panel.call("set_touch_ui", touch_controls.is_enabled())


## Fire bar, thermal header and toast share the top centre. Each one starts at its own height and steps aside,
## or else down, from anything it would cover: the card on the left, the pills on the right, the banner above.
func _stack_banners() -> void:
	var u := touch_controls.get_ui_scale()
	var top := touch_controls.get_safe_insets().y
	var taken: Array[Rect2] = []
	if _hud_main.visible:
		taken.append(Rect2(_stat_col.position, _stat_card.get_combined_minimum_size()))
		var row := _btn_weather.get_parent() as Control
		taken.append(Rect2(Vector2(_stat_col.position.x, taken[0].end.y + 6.0 * u), row.get_combined_minimum_size()))
		if _scba_overlay.visible:
			taken.append(Rect2(_scba_card.position, _scba_card.get_combined_minimum_size()))
	if touch_controls.visible:
		for id: String in ["ops", "3p_1p", "dispatch", "siren", "strobes", "exit_rig", "turnouts", "on_air", "tic", "pump", "orders", "bay_door"]:
			if touch_controls.is_button_shown(id):
				taken.append(touch_controls.get_button_rect(id))
	if _hud_main.visible and _fire_bar_panel.visible:
		_seat_banner(_fire_bar_panel, 300.0 * u, top + (58.0 if is_driving_engine9 else 2.0) * u, taken)
	if _hud_main.visible and _tic_overlay.visible:
		_seat_banner(_tic_header, 0.0, top + 4.0 * u, taken)
	if _toast_panel.visible:
		# One line if it fits in 300 pt, else wrapped to that width
		var fs := _lbl_toast.get_theme_font_size("font_size")
		var text_w := _lbl_toast.get_theme_font("font").get_string_size(_lbl_toast.text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs).x
		var wrap := text_w > 276.0 * u
		_lbl_toast.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART if wrap else TextServer.AUTOWRAP_OFF
		_lbl_toast.custom_minimum_size.x = 276.0 * u if wrap else 0.0
		if wrap:
			_lbl_toast.size.x = 276.0 * u                # The label only counts its lines once it knows its width
		_seat_banner(_toast_panel, 0.0, top + 4.0 * u, taken)


func _seat_banner(p: Control, min_w: float, y: float, taken: Array[Rect2]) -> void:
	var u := touch_controls.get_ui_scale()
	var ins := touch_controls.get_safe_insets()
	var right := touch_controls.get_canvas_size().x - ins.z
	var gap := 6.0 * u
	var need := p.get_combined_minimum_size()
	var r := Rect2(0.0, y, maxf(min_w, need.x), need.y)
	var centre := (touch_controls.get_canvas_size().x - r.size.x) * 0.5
	r.position.x = centre
	while true:
		# The gaps left open at this height, from left to right. Take the one that needs the smallest step aside.
		var blockers: Array[Rect2] = taken.filter(func(t: Rect2) -> bool: return t.position.y < r.end.y and t.end.y > r.position.y)
		if blockers.is_empty():
			break
		blockers.sort_custom(func(a: Rect2, b: Rect2) -> bool: return a.position.x < b.position.x)
		blockers.append(Rect2(right + gap, 0.0, 0.0, 0.0))
		var best := INF
		var from := ins.x
		for b in blockers:
			if b.position.x - gap - from >= r.size.x:
				var x := clampf(centre, from, b.position.x - gap - r.size.x)
				if absf(x - centre) < absf(best - centre):
					best = x
			from = maxf(from, b.end.x + gap)
		blockers.pop_back()
		if absf(best - centre) <= 130.0 * u:
			r.position.x = best
			break
		var below := INF
		for b in blockers:
			below = minf(below, b.end.y)
		r.position.y = below + gap
	taken.append(r)
	p.position = r.position
	p.size = r.size


func _show_toast(msg: String, dur: float = 2.6) -> void:
	if _lbl_toast:
		_lbl_toast.text = msg
	if _toast_panel:
		_toast_panel.visible = true
		_stack_banners()
	_toast_timer = dur


# =============================================================================
# 8. INPUT & ACTION HANDLERS (KEYBOARD, MOUSE, TOUCH & GAMEPAD)
# =============================================================================

func _unhandled_input(event: InputEvent) -> void:
	if pump_panel != null and pump_panel.is_panel_open:
		return

	if event is InputEventKey:
		var ke := event as InputEventKey
		if ke.pressed and not ke.echo:
			match ke.keycode:
				KEY_F2:
					var on := touch_controls.toggle_enabled()
					_show_toast("Mobile Touch Controls: " + ("ON" if on else "OFF"))
				KEY_F:
					_toggle_drive_engine9()
				KEY_E:
					_perform_context_interact()
				KEY_G:
					_toggle_bay1_door()
				KEY_V:
					_toggle_perspective()
				KEY_B:
					_toggle_turnouts()
				KEY_O:
					_toggle_on_air()
				KEY_Y:
					_toggle_tic()
				KEY_N:
					_trigger_dispatch_fire()
				KEY_P:
					_toggle_pump_panel()
				KEY_C:
					_toggle_crouch()
				KEY_T:
					_apply_weather_mode(weather_mode + 1)
				KEY_H:
					_cycle_siren()
				KEY_L:
					_toggle_strobes()
				KEY_K:
					engine9_headlights_on = not engine9_headlights_on
					_sync_engine9_headlights()
					_show_toast("Engine 9 Headlights: " + ("ON" if engine9_headlights_on else "OFF"))
				KEY_1:
					_set_active_tool(0)
				KEY_2:
					_set_active_tool(1)
				KEY_SPACE:
					if not is_driving_engine9:
						var now := Time.get_ticks_msec()
						if now - _last_space_ms <= DOUBLE_TAP_FLY_MS:
							_last_space_ms = -10000
							_toggle_superman_fly()
						else:
							_last_space_ms = now
							_jump_buffer = 0.14
		if ke.keycode == KEY_J:
			siren_audio.air_horn_active = ke.pressed
		return

	# Desktop mouse look (right-drag or left-drag when mobile touch preview isn't capturing mouse)
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_RIGHT:
			_mouse_dragging = mb.pressed
	elif event is InputEventMouseMotion and _mouse_dragging:
		var mm := event as InputEventMouseMotion
		_look(mm.relative * Vector2(0.0045, 0.0038))


func _on_touch_action_pressed(action_name: String) -> void:
	match action_name:
		"use_spray":
			_spray_held_touch = true
			if _active_tool == 1:
				_swing_timer = 0.36
		"interact":
			_perform_context_interact()
		"drive_toggle", "exit_rig":
			_toggle_drive_engine9()
		"jump":
			_jump_held_touch = true
			_jump_buffer = 0.14
		"crouch":
			_crouch_held = true
			_toggle_crouch()
		"superman_fly":
			_toggle_superman_fly()
		"3p_1p":
			_toggle_perspective()
		"turnouts":
			_toggle_turnouts()
		"on_air":
			_toggle_on_air()
		"tic":
			_toggle_tic()
		"dispatch":
			_trigger_dispatch_fire()
		"pump", "pump_panel":
			_toggle_pump_panel()
		"drive_gas":
			_gas_held_touch = true
		"drive_brake":
			_brake_held_touch = true
		"siren":
			_cycle_siren()
		"strobes":
			_toggle_strobes()
		"bay_door":
			_toggle_bay1_door()


func _on_touch_action_released(action_name: String) -> void:
	match action_name:
		"use_spray":
			_spray_held_touch = false
		"jump":
			_jump_held_touch = false
		"crouch":
			_crouch_held = false
		"drive_gas":
			_gas_held_touch = false
		"drive_brake":
			_brake_held_touch = false


func _on_radial_or_pad_action(action_id: String) -> void:
	match action_id:
		"interact": _perform_context_interact()
		"drive_toggle": _toggle_drive_engine9()
		"turnout_toggle": _toggle_turnouts()
		"scba_toggle": _toggle_on_air()
		"tic_toggle": _toggle_tic()
		"dispatch": _trigger_dispatch_fire()
		"pump_panel": _toggle_pump_panel()
		"perspective": _toggle_perspective()
		"bay_door": _toggle_bay1_door()
		"siren": _cycle_siren()
		"strobes": _toggle_strobes()
		"air_horn":
			siren_audio.air_horn_active = true
			get_tree().create_timer(0.65).timeout.connect(func(): siren_audio.air_horn_active = false)
		"headlights":
			engine9_headlights_on = not engine9_headlights_on
			_sync_engine9_headlights()
		"drop_tool", "gear_menu":
			_toggle_tool()
		"deploy_safety":
			_apply_weather_mode(weather_mode + 1)


func _on_pump_panel_toggled(is_open: bool) -> void:
	touch_controls.set_modal_hidden(is_open)
	touch_controls.set_pill_active("pump", is_open)
	radial_wheel.set_shortcuts_enabled(not is_open)
	# The operator view stands where the firefighter does, and the panel brings its own header and STEP BACK pill
	_prompt_panel.visible = false
	_hud_main.visible = not is_open
	_stack_banners()
	_refresh_body_visibility()


## Turns the camera: +x right, +y down, in radians.
func _look(rad: Vector2) -> void:
	if rad == Vector2.ZERO:
		return
	player_cam_yaw = wrapf(player_cam_yaw - rad.x, -PI, PI)
	player_cam_pitch = clampf(player_cam_pitch - rad.y, -PITCH_LIMIT, PITCH_LIMIT)
	_rig_look_idle = 0.0


# =============================================================================
# 9. GAMEPLAY ACTIONS
# =============================================================================

func _toggle_drive_engine9() -> void:
	if pump_panel.is_panel_open:
		return
	if is_driving_engine9:
		var spot: Variant = _dismount_spot()
		if spot == null:
			_show_toast("No room to step down here — pull forward a little")
			return
		is_driving_engine9 = false
		engine9_speed = 0.0
		engine9_steer_angle = 0.0
		siren_audio.inside_cab = false
		_player_shape.disabled = false
		_teleport_player(spot)
		touch_controls.set_driving_mode(false)
		radial_wheel.set_driving_mode(false)
		_show_toast("Dismounted Engine 9 — On Foot")
	else:
		var dist := _rig_distance(player_body.global_position)
		if victim_state == VICTIM_CARRIED:
			_show_toast("Hand the victim to the medics first")
			return
		if dist > ENTER_RIG_M:
			_show_toast("Walk closer to Engine 9 to board (%.0fm away)" % dist)
			return
		is_driving_engine9 = true
		player_flying = false
		_set_crouch(false)
		_player_shape.disabled = true
		player_vel = Vector3.ZERO
		siren_audio.inside_cab = false
		player_cam_yaw = engine9_body.rotation.y
		player_cam_pitch = -0.18
		_rig_prev_yaw = engine9_body.rotation.y
		_rig_look_idle = 99.0
		_cam_back = 4.0
		touch_controls.set_driving_mode(true)
		radial_wheel.set_driving_mode(true)
		_show_toast("Driving Engine 9 Pierce Enforcer — Use STEER / GAS / BRAKE!")
	_sync_engine9_headlights()
	_refresh_body_visibility()


func _rig_distance(p: Vector3) -> float:
	return _hull_distance(engine9_body, RIG_SIZE.x * 0.5, RIG_SIZE.z * 0.5, p)


## The nearest clear place to stand beside the rig, driver's door first. Null if it is boxed in.
func _dismount_spot() -> Variant:
	var space := get_world_3d().direct_space_state
	for gap: float in [0.55, 1.1, 1.8]:
		var side := RIG_SIZE.x * 0.5 + gap
		var end := RIG_SIZE.z * 0.5 + gap
		for l: Vector3 in [Vector3(-side, 0, -2.6), Vector3(-side, 0, 0), Vector3(-side, 0, 2.8), Vector3(side, 0, -2.6),
				Vector3(side, 0, 0), Vector3(side, 0, 2.8), Vector3(0, 0, end), Vector3(0, 0, -end)]:
			var at := engine9_body.global_transform * l
			at.y = _ground_y(at, 1.2)
			if not _player_fits(at):
				continue
			# Never step out through a wall
			var inside := engine9_body.global_transform * Vector3(0.0, 1.0, l.z if absf(l.x) > 0.1 else 0.0)
			var ray := PhysicsRayQueryParameters3D.create(inside, at + Vector3(0, 1.0, 0), L_WALL)
			if space.intersect_ray(ray).is_empty():
				return at
	return null


func _ground_y(at: Vector3, from_above: float) -> float:
	var ray := PhysicsRayQueryParameters3D.create(at + Vector3(0, from_above, 0), at - Vector3(0, 2.0, 0), L_GROUND)
	var hit := get_world_3d().direct_space_state.intersect_ray(ray)
	return 0.0 if hit.is_empty() else (hit["position"] as Vector3).y


func _player_fits(feet: Vector3, height: float = PLAYER_HEIGHT) -> bool:
	_free_shape.height = height - 0.10
	return not _hits(_free_shape, Transform3D(Basis.IDENTITY, feet + Vector3(0.0, height * 0.5 + 0.02, 0.0)), SOLID)


func _teleport_player(feet: Vector3) -> void:
	player_body.global_position = feet
	player_vel = Vector3.ZERO
	player_body.velocity = Vector3.ZERO
	player_body.reset_physics_interpolation()
	_last_free_pos = feet
	_stuck_ticks = 0
	_cam_eye_y = -INF
	_cam_side = CAM_SHOULDER
	_cam_back = CAM_BACK


func _set_crouch(on: bool) -> void:
	if on == _crouching or (not on and not _player_fits(player_body.global_position)):
		return
	_crouching = on
	var h := PLAYER_CROUCH_HEIGHT if on else PLAYER_HEIGHT
	_player_capsule.height = h
	_player_shape.position.y = h * 0.5
	touch_controls.set_pill_active("crouch", on)


func _toggle_crouch() -> void:
	if is_driving_engine9 or player_flying or victim_state == VICTIM_CARRIED:
		return
	var was := _crouching
	_set_crouch(not was)
	if was and _crouching:
		_show_toast("No headroom to stand up here")


## One place decides whether the firefighter is drawn.
func _refresh_body_visibility() -> void:
	var near_cam := not player_first_person and _cam_back < CAM_HIDE_BODY_M
	player_model.visible = not (player_first_person or is_driving_engine9 or near_cam or pump_panel.is_panel_open)


func _pump_panel_distance() -> float:
	return _flat_distance(player_body.global_position, engine9_body.global_transform * Vector3(-1.45, 0.0, -1.15))


func _toggle_pump_panel() -> void:
	if not pump_panel.is_panel_open:
		if is_driving_engine9:
			_show_toast("Step down from the cab to work the pump panel")
			return
		if player_flying or _pump_panel_distance() > PUMP_PANEL_REACH_M:
			_show_toast("The pump panel is on Engine 9's left side, behind the cab")
			return
	pump_panel.toggle_panel()


func _force_front_door() -> void:
	_front_door_open = true
	_swing_timer = 0.36
	_show_toast("Front door forced — 1713 SE 39th Ave")


func _rescue_victim() -> void:
	if victim_state == VICTIM_TRAPPED:
		_set_crouch(false)
		_place_victim(VICTIM_CARRIED)
		_show_toast("Victim on your shoulders — carry them to AMR Medic 309!", 4.0)
	elif victim_state == VICTIM_CARRIED:
		_place_victim(VICTIM_SAVED)
		_show_toast("VICTIM SAVED — AMR Medic 309 has patient care!", 5.0)


func _toggle_hydrant(idx: int) -> void:
	if hydrant_connected and hydrant_connected_idx == idx:
		_drop_hydrant()
		_show_toast("Disconnected 5\" LDH Hydrant Supply")
	elif _flat_distance(hydrant_positions[idx], engine9_body.global_position) > LDH_LENGTH_M:
		_show_toast("Engine 9 is too far away — spot it within %d m of this hydrant" % roundi(LDH_LENGTH_M))
	else:
		hydrant_connected = true
		hydrant_connected_idx = idx
		pump_panel.set_hydrant_supply(true, 68.0)
		pump_panel.set_intake("hydrant", true)
		_show_toast("HYDRANT CONNECTED — Pump Charged to 68 PSI / 1,500 GPM!", 3.2)


func _drop_hydrant() -> void:
	hydrant_connected = false
	hydrant_connected_idx = -1
	pump_panel.set_hydrant_supply(false, 0.0)
	ldh_hose_mesh.visible = false


func _toggle_bay1_door() -> void:
	bay1_open = not bay1_open
	_show_toast("Station 9 Bay 1 Door: " + ("OPENING" if bay1_open else "CLOSING"))


func _toggle_chief_c4_tray() -> void:
	chief_c4_tray_open = not chief_c4_tray_open
	if chief_c4_tray_open:
		scba_psi = 4500.0
		_show_toast("Chief C4 Extendobed Tray EXTENDED (+1.45m) • SCBA Refilled to 4500 PSI!")
	else:
		_show_toast("Chief C4 Extendobed Tray STOWED")


func _toggle_perspective() -> void:
	player_first_person = not player_first_person
	touch_controls.set_pill_active("3p_1p", player_first_person)
	_refresh_body_visibility()
	_show_toast("Camera: " + ("FIRST PERSON (1P)" if player_first_person else "THIRD PERSON (3P)"))


func _toggle_superman_fly() -> void:
	if is_driving_engine9 or victim_state == VICTIM_CARRIED:
		return
	_set_crouch(false)
	player_flying = not player_flying
	player_vel.y = 3.5 if player_flying else 0.0
	_show_toast("Superman Aerial Flight: " + ("ENGAGED" if player_flying else "OFF"))


func _toggle_turnouts() -> void:
	turnouts_on = not turnouts_on
	touch_controls.set_pill_active("turnouts", turnouts_on)
	if _ff_helmet:
		_ff_helmet.visible = turnouts_on
	if _ff_scba:
		_ff_scba.visible = turnouts_on or on_air
	_show_toast("PF&R Bunker Turnouts: " + ("DONNED" if turnouts_on else "STATION UNIFORM"))


func _toggle_on_air() -> void:
	on_air = not on_air
	touch_controls.set_pill_active("on_air", on_air)
	if _scba_overlay:
		_scba_overlay.visible = on_air
	if _ff_scba:
		_ff_scba.visible = turnouts_on or on_air
	_show_toast("3M Scott Air-Pak SCBA: " + ("ON AIR (%d PSI)" % roundi(scba_psi) if on_air else "OFF AIR"))


func _toggle_tic() -> void:
	tic_on = not tic_on
	touch_controls.set_pill_active("tic", tic_on)
	if _tic_overlay:
		_tic_overlay.visible = tic_on
	_show_toast("FLIR K65 Thermal Imaging Camera: " + ("ACTIVE" if tic_on else "STOWED"))


func _toggle_tool() -> void:
	_set_active_tool(1 - _active_tool)


func _set_active_tool(idx: int) -> void:
	_active_tool = idx % 2
	if _tool_nozzle:
		_tool_nozzle.visible = (_active_tool == 0)
	if _tool_hook:
		_tool_hook.visible = (_active_tool == 1)
	if _btn_tool:
		_btn_tool.text = "TOOL: " + ("NOZZLE" if _active_tool == 0 else "NY HOOK")
	_show_toast("Equipped: " + ("1.75\" Fog/Attack Nozzle" if _active_tool == 0 else "6-ft PF&R NY Roof Hook"))


func _cycle_siren() -> void:
	var lbl := siren_audio.cycle_siren()
	touch_controls.set_pill_active("siren", siren_audio.siren_mode > 0)
	_show_toast("Engine 9 Siren: " + lbl)


func _toggle_strobes() -> void:
	engine9_strobes_on = not engine9_strobes_on
	touch_controls.set_pill_active("strobes", engine9_strobes_on)
	_show_toast("Emergency Lightbar Strobes: " + ("ON" if engine9_strobes_on else "OFF"))


func _trigger_dispatch_fire() -> void:
	fire_active = true
	fire_completed = false
	fire_knockdown = 0.0
	if _fire_root:
		_fire_root.visible = true
	_set_fire_windows(true)
	if _fire_bar_panel:
		_fire_bar_panel.visible = true
	touch_controls.set_pill_active("dispatch", true)
	engine9_strobes_on = true
	touch_controls.set_pill_active("strobes", true)
	if victim_state == VICTIM_NONE or victim_state == VICTIM_SAVED:
		_front_door_open = false
		_place_victim(VICTIM_TRAPPED)
	_show_toast("BOEC BOX ALARM: 1713 SE 39TH AVE — STRUCTURE FIRE, RESIDENT TRAPPED INSIDE!", 4.0)


## Everything within reach competes for the one action button. The nearest, relative to its own reach, wins.
func _update_context_prompt() -> void:
	_context_action_id = ""
	var label_txt := ""
	var touch_short := "ACT"
	var near_rig := false
	var near_panel := false
	var near_bay := _flat_distance(engine9_body.global_position, BAY1_DOOR_POS) < 16.0

	if is_driving_engine9:
		if near_bay:
			_context_action_id = "bay_door"
			label_txt = "[G] " + ("Close" if bay1_open else "Open") + " Station 9 Bay 1 Door"
	elif not player_flying:
		var p := player_body.global_position
		near_rig = _rig_distance(p) < ENTER_RIG_M and victim_state != VICTIM_CARRIED
		near_panel = _pump_panel_distance() < PUMP_PANEL_REACH_M and victim_state != VICTIM_CARRIED
		var best := 1.0
		for c: Array in _context_candidates(p):
			var score: float = float(c[1]) / float(c[2])
			if score < best:
				best = score
				_context_action_id = c[0]
				label_txt = c[3]
				touch_short = c[4]

	if touch_controls.has_method("set_context_visibility"):
		_context_flags = {
			"enter_rig": near_rig,
			"interact": _context_action_id != "",
			"use_tool": not is_driving_engine9 and victim_state != VICTIM_CARRIED,
			"pump_panel": near_panel,
			"crouch": not is_driving_engine9 and victim_state != VICTIM_CARRIED,
			"orders": false,                               # No crew to command in this edition
			"bay_door": is_driving_engine9 and near_bay,
		}
		touch_controls.call("set_context_visibility", _context_flags)
	touch_controls.set_context_label(touch_short)
	radial_wheel.set_proximity_context(near_rig, near_bay)
	# On a phone the action button itself carries the prompt
	_prompt_panel.visible = label_txt != "" and not touch_controls.is_enabled() and not pump_panel.is_panel_open
	if _prompt_panel.visible:
		_lbl_prompt.text = radial_wheel.format_prompt(label_txt)


## [id, distance, reach, prompt, button label]
func _context_candidates(p: Vector3) -> Array:
	var out: Array = []
	if victim_state == VICTIM_CARRIED:
		return [["rescue_victim", _hull_distance(amr_root, 1.19, 3.38, p), VICTIM_HANDOFF_M, "[E] Hand Victim to AMR Medics", "HAND TO MEDICS"]]
	if victim_state == VICTIM_TRAPPED:
		var v := fire_house.global_transform * VICTIM_LOCAL
		if absf(v.y - p.y) < 1.0:
			out.append(["rescue_victim", _hull_distance(victim, 0.26, 0.87, p) * 0.5, 1.8, "[E] Rescue Trapped Victim", "RESCUE VICTIM"])
	if not _front_door_open:
		var door := fire_house.global_transform * Vector3(4.8, HOUSE_FLOOR_Y, 0.0)
		out.append(["front_door", _flat_distance(p, door), 2.3, "[E] Force Front Door", "FORCE DOOR"])
	for i in range(hydrant_positions.size()):
		var d := _flat_distance(p, hydrant_positions[i])
		if d < 2.6:
			var hooked := hydrant_connected and hydrant_connected_idx == i
			out.append(["hydrant_%d" % i, d, 2.6, "[E] Disconnect 5\" LDH Hydrant Supply" if hooked else "[E] Connect Hydrant (68 PSI / 1,500 GPM)",
				"UNHOOK LDH" if hooked else "CONNECT HYDRANT"])
	var tail := chief_c4_root.global_transform * Vector3(0.0, 0.0, 3.0 + chief_c4_tray_frac * C4_TRAY_EXTEND_M)
	out.append(["chief_c4_tray", _flat_distance(p, tail), 2.8, "[E] " + ("Stow" if chief_c4_tray_open else "Slide Out") + " Chief C4 Tray (+SCBA Refill)",
		"STOW C4 TRAY" if chief_c4_tray_open else "EXTEND C4 TRAY"])
	out.append(["pump_panel", _pump_panel_distance(), PUMP_PANEL_REACH_M, "[E / P] Operate Engine 9 1500 GPM Pump Panel", "PUMP PANEL"])
	var door_d := Vector2(p.x - BAY1_DOOR_POS.x, maxf(absf(p.z - BAY1_DOOR_POS.z) - 2.2, 0.0)).length()
	out.append(["bay_door", door_d, 3.6, "[E / G] " + ("Close" if bay1_open else "Open") + " Bay 1 Overhead Door",
		"CLOSE BAY 1" if bay1_open else "OPEN BAY 1"])
	return out


func _perform_context_interact() -> void:
	if pump_panel.is_panel_open:
		return
	_update_context_prompt()
	if _context_action_id.begins_with("hydrant_"):
		_toggle_hydrant(int(_context_action_id.substr(8)))
		return
	match _context_action_id:
		"rescue_victim": _rescue_victim()
		"front_door": _force_front_door()
		"chief_c4_tray": _toggle_chief_c4_tray()
		"pump_panel": _toggle_pump_panel()
		"bay_door": _toggle_bay1_door()


# =============================================================================
# 10. MAIN FRAME LOOP (60 FPS MOBILE BUDGET)
# =============================================================================

func _process(delta: float) -> void:
	var dt := minf(delta, 0.05)
	_time += dt
	_fps_smooth = lerpf(_fps_smooth, 1.0 / maxf(delta, 0.001), 0.1)

	# Emit [BOOT_READY] after 2 rendered frames for the Linux dmesg boot console!
	if not _boot_ready_sent:
		_boot_frames += 1
		if _boot_frames >= 2:
			_boot_ready_sent = true
			print("[BOOT_READY] Station 9 iPhone Lite WebGL2 online — 60 FPS sandbox ready!")

	# The touch layer has already smoothed this and added its own glide, so it goes straight onto the camera
	if touch_controls.has_method("consume_look_radians"):
		_look(touch_controls.call("consume_look_radians"))
	else:
		_look(touch_controls.consume_look_delta() * 0.0025)
	var pad := radial_wheel.get_gamepad_axes()
	_look((pad["look_vec"] as Vector2) * Vector2(2.4, 1.9) * dt)
	_update_camera(dt)

	# Strobes, hose, fire, water, steam, rain
	_step_strobes(dt)
	_step_ldh_hose()
	_step_fire_and_smoke(dt)
	_step_water_and_steam(dt, pad)
	_step_rain(dt)

	# Step SCBA air consumption when ON AIR
	if on_air and scba_psi > 0.0:
		scba_psi = maxf(0.0, scba_psi - 18.0 * dt)
		_scba_bar.value = scba_psi
		_lbl_scba_psi.text = "SCOTT SCBA: %d PSI" % roundi(scba_psi)
		if scba_psi <= 900.0:
			_lbl_scba_psi.add_theme_color_override("font_color", Color(1.0, 0.36, 0.28))
		else:
			_lbl_scba_psi.add_theme_color_override("font_color", Color(0.45, 0.94, 1.0))

	# Step Toast & TIC projection
	if _toast_timer > 0.0:
		_toast_timer -= dt
		if _toast_timer <= 0.0 and _toast_panel:
			_toast_panel.visible = false
	_step_tic_overlay()
	_step_smoke_warning(dt)
	_step_aim_assist()

	if not pump_panel.is_panel_open:
		_update_context_prompt()
	# Throttled 8 Hz HUD text
	_hud_accum += dt
	if _hud_accum >= 0.12:
		_hud_accum = 0.0
		_refresh_hud_text()
		_stack_banners()
		_budget_street_lights()


func _physics_process(delta: float) -> void:
	var dt := minf(delta, 0.05)
	_step_bay1_and_c4(dt)
	_step_front_door(dt)
	_step_trimet_bus(dt)
	if pump_panel.is_panel_open:
		engine9_speed = 0.0
		return
	var pad := radial_wheel.get_gamepad_axes()
	if is_driving_engine9:
		_step_engine9_drive(dt, pad)
	else:
		_step_player_move(dt, pad)


func _step_player_move(dt: float, pad: Dictionary) -> void:
	var move_2d := Vector2.ZERO
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
		move_2d.y -= 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		move_2d.y += 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		move_2d.x -= 1.0
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		move_2d.x += 1.0
	move_2d += touch_controls.get_move_vector() + (pad["move_vec"] as Vector2)
	move_2d = move_2d.limit_length(1.0)

	var carrying := victim_state == VICTIM_CARRIED
	var sprinting := (Input.is_key_pressed(KEY_SHIFT) or touch_controls.is_sprinting() or bool(pad["sprint"])) and not carrying
	var wish_dir := Basis(Vector3.UP, player_cam_yaw) * Vector3(move_2d.x, 0.0, move_2d.y)

	if player_flying:
		var v_up := 0.0
		if Input.is_key_pressed(KEY_SPACE) or _jump_held_touch:
			v_up += 1.0
		if Input.is_key_pressed(KEY_C) or Input.is_key_pressed(KEY_CTRL) or _crouch_held:
			v_up -= 1.0
		var want := wish_dir * (22.0 if sprinting else 12.0) + Vector3(0.0, v_up * 10.0, 0.0)
		player_vel = player_vel.lerp(want, 1.0 - exp(-8.0 * dt))
		player_body.floor_snap_length = 0.0
	else:
		var grounded := player_body.is_on_floor()
		_coyote = 0.10 if grounded else maxf(0.0, _coyote - dt)
		if sprinting and _crouching:
			_set_crouch(false)
		var spd := CROUCH_SPEED if _crouching else (CARRY_SPEED if carrying else (SPRINT_SPEED if sprinting else WALK_SPEED))
		var grip := 1.0 - exp((-13.0 if grounded else -4.0) * dt)
		player_vel.x = lerpf(player_vel.x, wish_dir.x * spd, grip)
		player_vel.z = lerpf(player_vel.z, wish_dir.z * spd, grip)
		if not grounded:
			player_vel.y = maxf(player_vel.y - 18.0 * dt, -40.0)
		elif player_vel.y < 0.0:
			player_vel.y = -0.2
		player_body.floor_snap_length = 0.25
		if _jump_buffer > 0.0 and _coyote > 0.0 and not carrying:
			_set_crouch(false)
			if not _crouching:
				player_vel.y = JUMP_SPEED
				player_body.floor_snap_length = 0.0
			_jump_buffer = 0.0
			_coyote = 0.0
		_jump_buffer = maxf(0.0, _jump_buffer - dt)
	player_body.velocity = player_vel
	player_body.move_and_slide()
	player_vel = player_body.velocity
	_keep_player_in_bounds()

	# Face the aim direction while spraying, otherwise the way we walk
	var spraying := _is_spraying_now(pad)
	var h_speed := Vector2(player_vel.x, player_vel.z).length()
	if spraying or player_first_person:
		player_model.rotation.y = lerp_angle(player_model.rotation.y, player_cam_yaw, 1.0 - exp(-16.0 * dt))
	elif h_speed > 0.35:
		player_model.rotation.y = lerp_angle(player_model.rotation.y, atan2(-player_vel.x, -player_vel.z), 1.0 - exp(-12.0 * dt))
	_animate_firefighter_limbs(dt, h_speed, spraying)


## The sweep in move_and_slide() is what keeps the player out of walls. This is the net below it: if something that moves
## by itself ever closes on the player, they go back to the last place that was clear.
func _keep_player_in_bounds() -> void:
	var p := player_body.global_position
	var mid := 0.0 if _has_district else WORLD_CENTER_X
	p.x = clampf(p.x, mid - _world_half, mid + _world_half)
	p.z = clampf(p.z, -_world_half, _world_half)
	p.y = minf(p.y, 46.0)
	if p != player_body.global_position:
		player_body.global_position = p
	if p.y < -1.0:
		_teleport_player(_last_free_pos)
	elif _player_fits(p, _player_capsule.height):
		_stuck_ticks = 0
		_last_free_pos = p
	else:
		_stuck_ticks += 1
		if _stuck_ticks >= 6:
			_teleport_player(_nearest_free_spot(_last_free_pos))


func _nearest_free_spot(around: Vector3) -> Vector3:
	if _player_fits(around, _player_capsule.height):
		return around
	for ring in range(1, 9):
		for k in range(12):
			var at := around + Vector3.RIGHT.rotated(Vector3.UP, TAU * float(k) / 12.0) * 0.5 * float(ring)
			at.y = _ground_y(at, 1.0)
			if _player_fits(at, _player_capsule.height):
				return at
	return PLAYER_SPAWN


## Joint angles: + swings a limb forward, a knee bends with -.
func _animate_firefighter_limbs(dt: float, h_speed: float, spraying: bool) -> void:
	_swing_timer = maxf(0.0, _swing_timer - dt)
	var moving := h_speed > 0.35 and not player_flying
	if moving:
		_walk_phase = fmod(_walk_phase + dt * (4.6 + h_speed * 1.15), TAU)
	var gait := clampf(h_speed / 5.0, 0.0, 1.15) if moving else 0.0
	var sw := sin(_walk_phase) * gait
	var lift := cos(_walk_phase) * gait
	var crouch := 1.0 if _crouching else 0.0
	var k := 1.0 - exp(-14.0 * dt)
	var swing := sin(_swing_timer * PI / 0.36) if _swing_timer > 0.0 else 0.0
	var carrying := victim_state == VICTIM_CARRIED
	var aim := clampf(player_cam_pitch, -0.8, 0.8)
	# Left foot forward, right leg straight behind, leaning into the nozzle's push. Fades out as soon as they walk.
	var brace := (1.0 - crouch) * clampf(1.0 - gait * 2.0, 0.0, 1.0) if spraying and not player_flying else 0.0

	var knee_l := -0.10 * gait - maxf(0.0, lift) * 0.95 - crouch * 2.35 - brace * 0.35
	var knee_r := -0.10 * gait - maxf(0.0, -lift) * 0.95 - crouch * 2.35 - brace * 0.12
	var hip_l := sw * 0.62 + crouch * 1.45 + brace * 0.42
	var hip_r := -sw * 0.62 + crouch * 1.45 - brace * 0.25
	_ease_joint(_ff_hip_l, hip_l, k)
	_ease_joint(_ff_hip_r, hip_r, k)
	_ease_joint(_ff_knee_l, knee_l, k)
	_ease_joint(_ff_knee_r, knee_r, k)
	_ease_joint(_ff_ankle_l, crouch * 0.90 - brace * 0.07, k)
	_ease_joint(_ff_ankle_r, crouch * 0.90 + brace * 0.37, k)
	_ease_joint(_ff_spine, -0.40 if player_flying else -0.30 * crouch - 0.05 * gait - 0.15 * brace, k)
	if carrying:
		_ease_joint(_ff_sh_l, 2.3, k)
		_ease_joint(_ff_sh_r, 2.3, k)
		_ease_joint(_ff_el_l, 1.0, k)
		_ease_joint(_ff_el_r, 1.0, k)
	else:
		_ease_joint(_ff_sh_l, 1.10 + aim if spraying else -sw * 0.45, k)
		_ease_joint(_ff_sh_r, 0.95 + aim if spraying else sw * 0.45 + swing * 1.5, k)
		_ease_joint(_ff_el_l, 0.40 if spraying else 0.18 + 0.25 * gait, k)
		_ease_joint(_ff_el_r, 0.45 if spraying else 0.18 + 0.25 * gait, k)
	if _ff_pelvis:
		_ff_pelvis.position.y = lerpf(_ff_pelvis.position.y, _ff_pelvis_y - 0.50 * crouch - 0.038 * brace, k)

	# Tools are aimed in the firefighter's own frame, whatever the arm is doing
	var facing := player_model.global_basis.orthonormalized()
	if _tool_nozzle and _tool_nozzle.visible:
		_tool_nozzle.global_basis = facing * Basis(Vector3.RIGHT, aim if spraying else -0.55)
	if _tool_hook and _tool_hook.visible:
		var b := facing * Basis(Vector3.RIGHT, -0.18 - swing * 1.15)
		_tool_hook.global_transform = Transform3D(b, _ff_tool_socket.global_position - b.y * 0.80)


func _ease_joint(joint: Node3D, to: float, k: float) -> void:
	if joint:
		joint.rotation.x = lerpf(joint.rotation.x, to, k)


func _step_engine9_drive(dt: float, pad: Dictionary) -> void:
	var drv := touch_controls.get_drive_inputs()
	var throttle := maxf(float(drv["throttle"]), float(pad["throttle"]))
	var brake := maxf(float(drv["brake"]), float(pad["brake"]))
	var steer := float(drv["steer"])
	if absf(float(pad["steer"])) > absf(steer):
		steer = float(pad["steer"])
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP) or _gas_held_touch:
		throttle = 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN) or _brake_held_touch:
		brake = 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		steer = -1.0
	elif Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		steer = 1.0

	# Diesel torque that tapers off with speed, and air brakes that win over the throttle
	var v := engine9_speed
	if brake > 0.05:
		v = move_toward(v, 0.0, 12.0 * brake * dt) if v > 0.2 else move_toward(v, -5.5 * brake, 3.4 * dt)
	elif throttle > 0.05:
		v = move_toward(v, 0.0, 12.0 * throttle * dt) if v < -0.2 else move_toward(v, RIG_MAX_SPEED * throttle, lerpf(6.4, 2.2, clampf(v / RIG_MAX_SPEED, 0.0, 1.0)) * dt)
	else:
		v = move_toward(v, 0.0, 2.6 * dt)

	_rig_braking = brake > 0.05

	# Bicycle model: the rear axle follows the frame, the front wheels turn. Less lock the faster it goes.
	engine9_steer_angle = move_toward(engine9_steer_angle, steer, (3.0 if absf(steer) > absf(engine9_steer_angle) else 4.5) * dt)
	var lock := minf(RIG_MAX_STEER, atan(RIG_WHEELBASE * RIG_LAT_ACCEL / maxf(v * v, 0.5)))
	var turn := -v * tan(engine9_steer_angle * lock) / RIG_WHEELBASE * dt
	if absf(turn) > 0.00002 and not _turn_rig(turn):
		v = move_toward(v, signf(v) * minf(absf(v), 2.0), 9.0 * dt)       # The tail is against something: ease off

	var clear_xf := engine9_body.global_transform
	var heading := -engine9_body.global_basis.z
	engine9_body.velocity = heading * v
	engine9_body.move_and_slide()
	if engine9_body.get_slide_collision_count() > 0 and absf(v) > 0.05:
		v = _scrape_rig(v, heading, dt)
	var p := engine9_body.global_position
	var mid := 0.0 if _has_district else WORLD_CENTER_X
	var held := Vector3(clampf(p.x, mid - _world_half + 6.0, mid + _world_half - 6.0), 0.0, clampf(p.z, -_world_half + 6.0, _world_half - 6.0))
	if absf(held.x - p.x) + absf(held.z - p.z) > 0.001:
		v = 0.0
	engine9_body.global_position = held
	if not _rig_fits(engine9_body.global_transform) and _rig_fits(clear_xf):
		engine9_body.global_transform = clear_xf
		v = 0.0
	engine9_speed = v

	# Suspension: height follows the slab under it, the cab rolls out of turns, squats and dives
	if engine9_visual:
		var k := 1.0 - exp(-6.0 * dt)
		var lat := clampf(-turn / dt * v / RIG_LAT_ACCEL, -1.0, 1.0)
		engine9_visual.rotation.z = lerpf(engine9_visual.rotation.z, lat * 0.035, k)
		engine9_visual.rotation.x = lerpf(engine9_visual.rotation.x, throttle * 0.010 - (brake * 0.016 if v > 0.5 else 0.0), k)
		engine9_visual.position.y = lerpf(engine9_visual.position.y, _ground_y(held, 1.0), k)
	player_body.global_position = held


func _rig_fits(xf: Transform3D) -> bool:
	for i in range(RIG_BOXES.size()):
		if _hits(_rig_shapes[i], xf * Transform3D(Basis.IDENTITY, RIG_BOXES[i][0]), RIG_BLOCKERS, [engine9_body.get_rid()]):
			return false
	return true


## Turns the rig about its rear axle, but only into clear space. A body slammed round by hand would go through walls.
func _turn_rig(angle: float) -> bool:
	var xf := engine9_body.global_transform
	var axle := xf * Vector3(0.0, 0.0, RIG_REAR_AXLE)
	var turned := Transform3D(Basis(Vector3.UP, angle) * xf.basis, Vector3.ZERO).orthonormalized()
	turned.origin = axle - turned.basis.z * RIG_REAR_AXLE
	for nudge: float in [0.0, 0.03, -0.03, 0.08, -0.08]:
		var t := turned.translated(turned.basis.x * nudge)
		if _rig_fits(t):
			engine9_body.global_transform = t
			return true
	return false


## Speed left after touching something. A glancing hit scrubs speed and turns the nose along the wall, a square one stops.
func _scrape_rig(v: float, heading: Vector3, dt: float) -> float:
	var dir := heading * signf(v)
	var into := 0.0
	var wall := Vector3.ZERO
	for i in range(engine9_body.get_slide_collision_count()):
		var n := engine9_body.get_slide_collision(i).get_normal()
		n.y = 0.0
		if n.length_squared() > 0.01 and -dir.dot(n.normalized()) > into:
			wall = n.normalized()
			into = -dir.dot(wall)
	if into < 0.02:
		return v
	var along := maxf(0.0, engine9_body.get_real_velocity().dot(dir)) * signf(v)
	if into > 0.72:
		return move_toward(v, along * 0.5, 70.0 * dt)
	var slide := (dir - wall * dir.dot(wall)).normalized()
	var off := dir.signed_angle_to(slide, Vector3.UP)
	var rate := 1.3 * clampf(absf(v) / 4.0, 0.25, 1.0) * dt
	_turn_rig(clampf(off, -rate, rate))
	return move_toward(v, along, (3.0 + 16.0 * into) * dt)


# =============================================================================
# 10b. CAMERA. A BALL IS SWEPT ALONG THE WHOLE ARM, SO NO WALL CAN COME WITHIN 0.26 m
# =============================================================================

## How far along `motion` the camera ball can travel from `from`, as a length.
func _cam_reach(from: Vector3, motion: Vector3) -> float:
	var length := motion.length()
	if length < 0.001:
		return 0.0
	_cam_probe.transform = Transform3D(Basis.IDENTITY, from)
	_cam_probe.motion = motion
	var r := get_world_3d().direct_space_state.cast_motion(_cam_probe)
	return length if r.is_empty() or r[0] >= 1.0 else maxf(0.0, length * r[0] - 0.003)


func _update_camera(dt: float) -> void:
	if _shot_cam is Transform3D:
		player_camera.global_transform = _shot_cam
		_cam_back = CAM_BACK
		_refresh_body_visibility()
		return
	var anchor := Vector3.ZERO           # Somewhere the ball is known to fit
	var rise := 0.0
	var side := 0.0
	var back := 0.0
	if is_driving_engine9:
		var rig := engine9_body.get_global_transform_interpolated()
		var yaw := rig.basis.get_euler().y
		_rig_look_idle += dt
		if _rig_look_idle < RIG_CAM_RECENTER_DELAY:
			player_cam_yaw = wrapf(player_cam_yaw + angle_difference(_rig_prev_yaw, yaw), -PI, PI)
		elif absf(engine9_speed) > 0.4:
			var ease_in := clampf((_rig_look_idle - RIG_CAM_RECENTER_DELAY) * 2.0, 0.0, 1.0)
			player_cam_yaw = lerp_angle(player_cam_yaw, yaw, 1.0 - exp(-3.2 * ease_in * dt))
			player_cam_pitch = lerpf(player_cam_pitch, -0.20, 1.0 - exp(-1.4 * ease_in * dt))
		_rig_prev_yaw = yaw
		_cam_probe.exclude = [engine9_body.get_rid()]
		anchor = rig.origin + Vector3(0.0, RIG_SIZE.y + 0.34, 0.0)
		rise = 0.5
		back = 10.4
	else:
		var feet := player_body.get_global_transform_interpolated().origin
		_cam_probe.exclude = []
		_cam_eye_h = lerpf(_cam_eye_h, 1.16 if _crouching else (1.64 if player_first_person else 1.58), 1.0 - exp(-12.0 * dt))
		# Steps move the feet in jumps. Let the eye catch up over a few frames.
		if player_body.is_on_floor() and absf(feet.y - _cam_eye_y) < 0.6:
			_cam_eye_lag += _cam_eye_y - feet.y
		_cam_eye_y = feet.y
		_cam_eye_lag = clampf(_cam_eye_lag * exp(-14.0 * dt), -0.35, 0.35)
		anchor = feet + Vector3(0.0, _player_capsule.height - PLAYER_RADIUS, 0.0)
		rise = feet.y + _cam_eye_h + _cam_eye_lag - anchor.y
		if not player_first_person:
			side = CAM_SHOULDER
			back = CAM_BACK

	var cam_basis := Basis(Vector3.UP, player_cam_yaw) * Basis(Vector3.RIGHT, player_cam_pitch)
	var at := anchor + Vector3(0.0, signf(rise) * _cam_reach(anchor, Vector3(0.0, rise, 0.0)), 0.0)
	# In at once, out gently
	var k := 1.0 - exp(-CAM_EASE_OUT * dt)
	_cam_side = minf(_cam_reach(at, cam_basis.x * side), lerpf(_cam_side, side, k))
	at += cam_basis.x * _cam_side
	_cam_back = minf(_cam_reach(at, cam_basis.z * back), lerpf(_cam_back, back, k))
	# The sweep ignores a shape it starts out touching, so the end of the arm is checked too, and drawn in until it is clear
	var skip: Array[RID] = []
	skip.assign(_cam_probe.exclude)
	var shoulder := at
	at = shoulder + cam_basis.z * _cam_back
	for part: float in [0.8, 0.55, 0.3, 0.1, 0.0]:
		if not _hits(_cam_ball, Transform3D(Basis.IDENTITY, at), SOLID, skip):
			break
		at = shoulder + cam_basis.z * _cam_back * part
		if part == 0.0:
			_cam_side = 0.0
			_cam_back = 0.0
			at = anchor
	player_camera.global_transform = Transform3D(cam_basis, at)
	_refresh_body_visibility()


# =============================================================================
# 10c. THINGS THAT MOVE BY THEMSELVES
# =============================================================================

func _step_bay1_and_c4(dt: float) -> void:
	# Overhead door, with the photo-eye every real one has: it never comes down on anybody
	var target_h := BAY1_OPEN_HEIGHT if bay1_open else 0.0
	if not is_equal_approx(bay1_height, target_h):
		var opening := Transform3D(Basis.IDENTITY, Vector3(BAY1_DOOR_POS.x, 2.15, BAY1_DOOR_POS.z))
		if not bay1_open and _hits(_box_probe(Vector3(0.50, 4.0, 4.30)), opening, L_PLAYER | L_VEHICLE):
			bay1_open = true
			_show_toast("Bay 1 door obstructed — reopening")
		else:
			bay1_height = move_toward(bay1_height, target_h, 3.4 * dt)
			bay1_door_body.position.y = bay1_height

	# The tray nudges a person standing behind it, and waits if they have nowhere to go
	var target_f := 1.0 if chief_c4_tray_open else 0.0
	if not is_equal_approx(chief_c4_tray_frac, target_f):
		var next := move_toward(chief_c4_tray_frac, target_f, 1.15 * dt)
		var step := (next - chief_c4_tray_frac) * C4_TRAY_EXTEND_M
		var dir := chief_c4_root.global_basis.z
		var box := _box_probe((C4_TRAY_BOX[1] as Vector3) + Vector3(0.08, 0.0, 0.08))
		var xf := chief_c4_tray.global_transform * Transform3D(Basis.IDENTITY, C4_TRAY_BOX[0])
		xf.origin += dir * step
		var skip: Array[RID] = [chief_c4_tray.get_rid(), chief_c4_body.get_rid()]
		if step > 0.0 and _hits(box, xf, L_PLAYER, skip):
			player_body.move_and_collide(dir * (step + 0.01))
		if step < 0.0 or not _hits(box, xf, L_PLAYER | L_VEHICLE, skip):
			chief_c4_tray_frac = next
			chief_c4_tray.position.z = C4_TRAY_STOWED_Z + next * C4_TRAY_EXTEND_M
	chief_c4_worklight.visible = chief_c4_tray_frac > 0.15


func _box_probe(size: Vector3) -> BoxShape3D:
	_probe_box.size = size
	return _probe_box


func _step_front_door(dt: float) -> void:
	var target := 1.0 if _front_door_open else 0.0
	if is_equal_approx(_front_door_swing, target):
		return
	var next := move_toward(_front_door_swing, target, 2.6 * dt)
	var turned := Basis(Vector3.UP, deg_to_rad(96.0) * next)
	var h := HOUSE_DOOR_TOP - HOUSE_FLOOR_Y
	var leaf := fire_house.global_transform * Transform3D(turned, _front_door.position) * Transform3D(Basis.IDENTITY, Vector3(0.0, h * 0.5, -HOUSE_DOOR_HALF_W))
	if _hits(_box_probe(Vector3(0.14, h, HOUSE_DOOR_HALF_W * 2.0)), leaf, L_PLAYER):
		return
	_front_door_swing = next
	_front_door.basis = turned


## Line 75 looks down its own lane and stops short of whatever is in it.
func _step_trimet_bus(dt: float) -> void:
	if _bus_run == Vector2.ZERO:
		_bus_run = _clear_bus_run()
	var look := trimet_bus_speed * trimet_bus_speed / (2.0 * BUS_BRAKE) + 4.0
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = _box_probe(BUS_BOX[1] as Vector3)
	q.transform = trimet_bus_root.global_transform * Transform3D(Basis.IDENTITY, BUS_BOX[0])
	q.motion = Vector3(0.0, 0.0, look)
	q.collision_mask = L_PLAYER | L_VEHICLE
	q.exclude = [trimet_bus_root.get_rid()]
	var r := get_world_3d().direct_space_state.cast_motion(q)
	var gap := look if r.is_empty() or r[0] >= 1.0 else look * r[0]
	var allowed := BUS_SPEED if gap >= look else sqrt(2.0 * BUS_BRAKE * maxf(0.0, gap - 1.5))
	trimet_bus_speed = minf(move_toward(trimet_bus_speed, BUS_SPEED, 2.2 * dt), allowed)
	trimet_bus_z += minf(trimet_bus_speed * dt, maxf(0.0, gap - 0.05))
	var end := _bus_run.y
	if trimet_bus_z > end:
		var start := Transform3D(trimet_bus_root.global_basis, Vector3(trimet_bus_root.position.x, 0.0, _bus_run.x))
		if _hits(_box_probe(BUS_BOX[1] as Vector3), start * Transform3D(Basis.IDENTITY, BUS_BOX[0]), L_PLAYER | L_VEHICLE, [trimet_bus_root.get_rid()]):
			trimet_bus_z = end
			return
		trimet_bus_z = _bus_run.x
		trimet_bus_root.position.z = trimet_bus_z
		trimet_bus_root.reset_physics_interpolation()
	trimet_bus_root.position.z = trimet_bus_z


## The stretch of the lane past Station 9 with no building or pole standing in it: first and last bus position.
func _clear_bus_run() -> Vector2:
	var run := Vector2(-_world_half + 8.0, _world_half - 8.0)
	var slice := _box_probe(Vector3(2.7, 2.6, 2.0))
	for dir: float in [-1.0, 1.0]:
		var z := 0.0
		while absf(z) < _world_half - 8.0:
			if _hits(slice, Transform3D(Basis.IDENTITY, Vector3(trimet_bus_root.position.x, 1.75, z)), L_WALL | L_PROP):
				if dir < 0.0:
					run.x = z + 8.0
				else:
					run.y = z - 8.0
				break
			z += dir * 2.0
	return run


func _step_strobes(_dt: float) -> void:
	# The two sides alternate, each with an afterglow, so the road never falls dark between flashes
	var phase := fmod(_time * 3.6, 1.0)
	var boost := 4.6 if weather_mode == WEATHER_NIGHT_RAIN else 2.0
	var sides: Array = [[engine9_strobe_red_l, engine9_bounce_red_l, phase], [engine9_strobe_blu_l, engine9_bounce_blu_l, fmod(phase + 0.5, 1.0)]]
	for i in range(2):
		var p: float = sides[i][2]
		var flash := (1.0 if p < 0.5 else maxf(0.22, 1.0 - (p - 0.5) * 5.0)) if engine9_strobes_on else 0.0
		engine9_strobe_mats[i].emission_energy_multiplier = 6.0 * flash
		for k in range(2):
			var l: OmniLight3D = sides[i][k]
			l.visible = engine9_strobes_on
			l.light_energy = flash * boost * (1.0 if k == 0 else 0.42)
	var tail := 0.0 if weather_mode == WEATHER_DAY and not is_driving_engine9 else 1.6
	engine9_tail_mat.emission_energy_multiplier = 5.0 if _rig_braking and is_driving_engine9 else tail

	var amr_flash := fire_active and fmod(_time * 5.6 + 0.5, 2.0) < 1.0
	if amr_strobe_mat:
		amr_strobe_mat.emission_energy_multiplier = 5.5 if amr_flash else 0.0
	if amr_strobe_l:
		amr_strobe_l.visible = amr_flash
		amr_strobe_l.light_energy = 3.2 if amr_flash else 0.0


func _step_ldh_hose() -> void:
	if not hydrant_connected or hydrant_connected_idx < 0 or ldh_hose_mesh == null:
		return
	var a: Vector3 = hydrant_positions[hydrant_connected_idx] + Vector3(0.0, 0.14, 0.0)
	# Ends at the nearest side of the hull
	var rig := engine9_body.get_global_transform_interpolated()
	var near := rig.affine_inverse() * a
	var b: Vector3 = rig * Vector3(clampf(near.x, -1.12, 1.12), 0.55, clampf(near.z, -4.5, 4.5))
	var diff := b - a
	var dist := diff.length()
	if dist > LDH_LENGTH_M:
		_drop_hydrant()
		_show_toast("Engine 9 drove out of LDH hose range — Hydrant disconnected!")
		return
	ldh_hose_mesh.visible = true
	ldh_hose_mesh.global_position = (a + b) * 0.5
	ldh_hose_mesh.scale = Vector3(1.0, maxf(0.1, dist), 1.0)
	var up_dir := diff.normalized()
	var side := up_dir.cross(Vector3.UP)
	if side.length_squared() < 0.001:
		side = Vector3.RIGHT
	else:
		side = side.normalized()
	var fwd := side.cross(up_dir).normalized()
	ldh_hose_mesh.global_transform.basis = Basis(side, up_dir, fwd)


func _step_fire_and_smoke(dt: float) -> void:
	if not fire_active or _fire_root == null:
		return
	var intensity := clampf(1.0 - fire_knockdown / 100.0, 0.0, 1.0)
	if intensity <= 0.01:
		_fire_root.visible = false
		return

	# Flip through the cut-outs for the shape, stretch each card for the lick
	for i in range(_fire_cards.size()):
		var c: Dictionary = _fire_cards[i]
		var n: MeshInstance3D = c["node"]
		var ph: float = c["phase"]
		n.material_override = _flame_mats[int(_time * 9.0 + ph * 3.0) % _flame_mats.size()]
		var size := 0.25 + 0.80 * intensity
		if c["door"]:
			size *= lerpf(0.30, 1.0, _front_door_swing)
		n.position = (c["base"] as Vector3) + Vector3(0.0, 0.0, 0.05 * sin(_time * 6.1 + ph))
		n.scale = Vector3(float(c["w"]) * size * (0.94 + 0.10 * sin(_time * 12.5 + ph)), float(c["h"]) * size * (0.95 + 0.17 * sin(_time * 9.3 + ph * 2.0)), 1.0)
	var flicker := 0.84 + 0.10 * sin(_time * 16.0) + 0.06 * sin(_time * 27.0 + 1.3)
	for halo in _fire_halos:
		halo.scale = Vector3.ONE * float(halo.get_meta("size")) * (0.35 + 0.65 * intensity) * (0.92 + 0.10 * flicker)

	# Out of the eaves and the upper windows, fast and dense at first, then slowing, spreading and thinning toward the street
	for i in range(_smoke_puffs.size()):
		var sp: Dictionary = _smoke_puffs[i]
		var t := fmod(float(sp["t"]) + dt * 0.20, 1.0)
		sp["t"] = t
		var ph: float = sp["phase"]
		var up := 1.0 - (1.0 - t) * (1.0 - t)
		var at := Vector3(5.5 + t * 2.0 + 0.35 * sin(t * 7.0 + ph), 3.1 + 6.4 * up, float(sp["z"]) * (1.0 - 0.25 * t) + 0.55 * sin(t * 6.0 + ph * 1.7))
		var wide := (1.3 + 3.3 * t) * (0.45 + 0.55 * intensity)
		var grey := lerpf(0.10, 0.24, t)
		var col := Color(grey, grey, grey * 1.04).lerp(Color(0.42, 0.15, 0.05), 0.55 * (1.0 - smoothstep(0.0, 0.16, t)))
		col.a = smoothstep(0.0, 0.10, t) * (1.0 - smoothstep(0.55, 1.0, t)) * (0.35 + 0.55 * intensity)
		_put_instance(_smoke_buf, i, Basis.from_scale(Vector3(wide * float(sp["stretch"]), wide, 1.0)), at, col)
	_smoke_mm.multimesh.buffer = _smoke_buf

	_fire_light.light_energy = 3.4 * flicker * (0.15 + 0.85 * intensity)
	_fire_win_mat.emission_energy_multiplier = 1.4 * flicker * (0.25 + 0.75 * intensity)


## The panes of 1713: lamplit as on any house, orange while it burns, sooted over afterwards.
func _set_fire_windows(burning: bool) -> void:
	_fire_win_mat.albedo_color = Color(0.20, 0.08, 0.03) if burning else Color(0.06, 0.05, 0.05)
	_fire_win_mat.emission = Color(1.0, 0.36, 0.07) if burning else Color.BLACK


func _is_spraying_now(pad: Dictionary) -> bool:
	if is_driving_engine9 or _active_tool != 0 or victim_state == VICTIM_CARRIED or pump_panel.is_panel_open:
		return false
	var lmb := Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT) and not touch_controls.is_enabled()
	return _spray_held_touch or lmb or bool(pad["primary_use"])


func _player_in_fire_house() -> bool:
	var l := fire_house.global_transform.affine_inverse() * player_body.global_position
	return absf(l.x) < 4.8 and absf(l.z) < 5.2 and l.y < 4.0 and not is_driving_engine9


func _step_smoke_warning(dt: float) -> void:
	_air_warning_t = maxf(0.0, _air_warning_t - dt)
	if _air_warning_t <= 0.0 and fire_active and fire_knockdown < 70.0 and (not on_air or scba_psi <= 0.0) and _player_in_fire_house():
		_air_warning_t = 7.0
		_show_toast("IDLH SMOKE — refill at Chief C4's tray!" if on_air else "IDLH SMOKE — go ON AIR!", 3.0)


## Leans the touch look toward the fire while the nozzle is out.
func _step_aim_assist() -> void:
	if not fire_active or _active_tool != 0 or is_driving_engine9 or not touch_controls.has_method("apply_aim_assist_hint"):
		return
	var seat := FIRE_TARGET_POS + Vector3(3.2 if _player_in_fire_house() else 4.9, 2.2, 0.0)
	var away := seat.distance_to(player_camera.global_position)
	if away > 24.0 or away < 1.5 or player_camera.is_position_behind(seat):
		return
	var off := player_camera.unproject_position(seat) - get_viewport().get_visible_rect().size * 0.5
	touch_controls.call("apply_aim_assist_hint", off, 0.5)


func _step_water_and_steam(dt: float, pad: Dictionary) -> void:
	if _is_spraying_now(pad):
		var psi := pump_panel.consume_water("preconnect_1", dt)
		if psi > 8.0:
			_water_spawn_accum += dt * WATER_RATE
			while _water_spawn_accum >= 1.0:
				_water_spawn_accum -= 1.0
				_spawn_water_droplet(psi, _water_spawn_accum / WATER_RATE)

	var inside := _player_in_fire_house()
	var space := get_world_3d().direct_space_state
	var ray := PhysicsRayQueryParameters3D.new()
	ray.collision_mask = SOLID
	var flowing := false
	for i in range(_water_particles.size()):
		var wp: Dictionary = _water_particles[i]
		if not bool(wp["alive"]):
			continue
		flowing = true
		var h := dt if float(wp["due"]) < 0.0 else float(wp["due"])      # A new drop only flies for as long as it has been due
		wp["due"] = -1.0
		var life: float = float(wp["life"]) - h
		var vel: Vector3 = (wp["vel"] as Vector3) * exp(-WATER_DRAG * h)
		vel.y -= 13.5 * h
		var from: Vector3 = wp["pos"]
		var pos: Vector3 = from + vel * h
		ray.from = from
		ray.to = pos
		var hit := space.intersect_ray(ray)
		var done := life <= 0.0 or not hit.is_empty()
		if not hit.is_empty():
			pos = hit["position"]
		if fire_active and _in_fire(pos):
			# Water on the seat of the fire does far more than water on the siding
			_knock_down(0.275 if inside else 0.14)
			_steam_skip = not _steam_skip              # A puff for every other drop keeps the pool from running dry
			if not _steam_skip:
				_spawn_steam_puff(pos)
			done = true
		if done:
			wp["alive"] = false
			_hide_instance(_water_buf, i)
			continue
		wp["pos"] = pos
		wp["vel"] = vel
		wp["life"] = life
		# Drawn out along the flight, loosening into spray with age. White foam alternating with clear aqua.
		var age := WATER_LIFE - life
		if age < float(wp["reach"]):
			_hide_instance(_water_buf, i)                  # Still inside the hose
			continue
		var along := vel.normalized()
		var side := along.cross(Vector3.UP)
		side = side.normalized() if side.length_squared() > 0.0001 else Vector3.RIGHT
		var wide := 0.55 * (0.75 + age * 1.3)
		var col := Color(0.95, 1.0, 1.0, 0.92) if i % 3 != 0 else Color(0.60, 0.90, 1.0, 0.80)
		col = Color(col.r * _fx_light, col.g * _fx_light, col.b * _fx_light, col.a * clampf(life * 4.0, 0.0, 1.0))
		_put_instance(_water_buf, i, Basis(side * wide, along * 2.6, side.cross(along) * wide), pos + (wp["shift"] as Vector3) * (1.0 - smoothstep(0.0, 0.16, age)), col)
	if flowing:
		_water_mm.multimesh.buffer = _water_buf
	_water_mm.visible = flowing

	var steaming := false
	for i in range(_steam_particles.size()):
		var sp: Dictionary = _steam_particles[i]
		if not bool(sp["alive"]):
			continue
		steaming = true
		var life: float = float(sp["life"]) - dt
		if life <= 0.0:
			sp["alive"] = false
			_hide_instance(_steam_buf, i)
			continue
		sp["life"] = life
		var pos: Vector3 = sp["pos"] + (sp["vel"] as Vector3) * dt
		sp["pos"] = pos
		var frac := 1.0 - (life / float(sp["max_life"]))
		var sc := 0.7 + frac * 2.3
		var a := smoothstep(0.0, 0.08, frac) * (1.0 - frac) * 0.72
		_put_instance(_steam_buf, i, Basis.from_scale(Vector3(sc, sc, 1.0)), pos, Color(0.97 * _fx_light, _fx_light, 1.03 * _fx_light, a))
	if steaming:
		_steam_mm.multimesh.buffer = _steam_buf
	_steam_mm.visible = steaming


## The burning living room, the porch and the front of the house.
func _in_fire(pos: Vector3) -> bool:
	var l := fire_house.global_transform.affine_inverse() * pos
	return l.x > 0.3 and l.x < 6.1 and absf(l.z) < 4.9 and l.y > 0.5 and l.y < 6.4


func _knock_down(amount: float) -> void:
	fire_knockdown = minf(100.0, fire_knockdown + amount)
	if fire_knockdown < 100.0:
		return
	fire_completed = true
	fire_active = false
	_fire_root.visible = false
	_set_fire_windows(false)
	touch_controls.set_pill_active("dispatch", false)
	_show_toast("FIRE KNOCKED DOWN — 1713 SE 39TH AVE LOSS STOPPED!" + (" Now get the resident out." if victim_state == VICTIM_TRAPPED else ""), 5.0)


## `head_start`: seconds since this drop was due. Spreads the drops of one frame along the jet instead of stacking them.
func _spawn_water_droplet(psi: float, head_start: float = 0.0) -> void:
	for wp: Dictionary in _water_particles:
		if not bool(wp["alive"]):
			var aim_basis := Basis(Vector3.UP, player_cam_yaw) * Basis(Vector3.RIGHT, player_cam_pitch + 0.14)
			var dir := (-aim_basis.z + Vector3(randf_range(-0.014, 0.014), randf_range(-0.012, 0.014), randf_range(-0.014, 0.014))).normalized()
			# From the chest: a nozzle pushed against a wall must not spray out of its far side
			var origin := player_body.global_position + Vector3(0.0, 0.95 if _crouching else 1.32, 0.0) + (-aim_basis.z) * 0.30
			var speed := clampf(16.0 + (psi / 125.0) * 12.0, 14.0, 32.0)
			wp["alive"] = true
			wp["pos"] = origin
			wp["vel"] = dir * speed
			wp["life"] = WATER_LIFE
			wp["due"] = head_start
			# It is drawn leaving the tip of the nozzle and joins its true path within a few metres
			wp["reach"] = 0.0
			wp["shift"] = Vector3.ZERO
			if player_model.visible and _tool_nozzle != null and _tool_nozzle.is_visible_in_tree():
				var to_tip := _tool_nozzle.global_transform * _nozzle_tip - origin
				wp["reach"] = maxf(0.0, to_tip.dot(dir)) / speed
				wp["shift"] = to_tip - dir * to_tip.dot(dir)
			return


func _spawn_steam_puff(at_pos: Vector3) -> void:
	for i in range(_steam_particles.size()):
		var sp: Dictionary = _steam_particles[i]
		if not bool(sp["alive"]):
			sp["alive"] = true
			sp["pos"] = at_pos + Vector3(randf_range(-0.6, 0.6), 0.2, randf_range(-0.6, 0.6))
			sp["vel"] = Vector3(randf_range(-0.6, 0.6), randf_range(2.2, 3.8), randf_range(-0.6, 0.6))
			sp["life"] = 1.30
			sp["max_life"] = 1.30
			return


func _step_rain(dt: float) -> void:
	if _rain_mm == null or not _rain_mm.visible:
		return
	var cam := player_camera.global_position
	var fall := Vector3(sin(RAIN_TILT), -cos(RAIN_TILT), 0.0)
	var low := cam - Vector3(RAIN_BOX.x * 0.5, 5.0, RAIN_BOX.z * 0.5)
	# Metres per pixel, one metre away: a streak thinner than a pixel would break up into dots
	var px := 2.0 * tan(deg_to_rad(player_camera.fov) * 0.5) / maxf(200.0, float(get_tree().root.size.y) * get_viewport().scaling_3d_scale)
	var col := Color(0.70, 0.82, 1.0, 0.22)
	for i in range(_rain_drops.size()):
		var p := _rain_drops[i] + fall * (RAIN_SPEED * dt) - low
		p = low + Vector3(fposmod(p.x, RAIN_BOX.x), fposmod(p.y, RAIN_BOX.y), fposmod(p.z, RAIN_BOX.z))
		_rain_drops[i] = p
		var away := Vector2(p.x - cam.x, p.z - cam.z).length()
		if p.y < 0.55 or away < RAIN_CLEAR_M + 0.15:      # The slant brings either end 0.12 m nearer
			_hide_instance(_rain_buf, i)
			continue
		var wide := maxf(1.0, away * px * 0.9 / 0.004)
		_put_instance(_rain_buf, i, Basis(Vector3(-fall.y * wide, fall.x * wide, 0.0), -fall, Vector3(0.0, 0.0, wide)), p, col)
	_rain_mm.multimesh.buffer = _rain_buf


func _step_tic_overlay() -> void:
	if not tic_on or _tic_box == null:
		return
	var near_victim := victim_state == VICTIM_TRAPPED and player_body.global_position.distance_to(victim.global_position) < (16.0 if fire_completed else 9.0)
	if near_victim or fire_active:
		var hotspot_world := victim.global_position + Vector3(0.0, 0.3, 0.0) if near_victim else FIRE_TARGET_POS + Vector3(4.8, 2.8, 0.0)
		var temp_f := roundi(lerpf(1140.0, 165.0, fire_knockdown / 100.0))
		_lbl_tic_temp.text = "FLIR K65 TIC  •  VICTIM 97°F" if near_victim else "FLIR K65 TIC  •  HOTSPOT %d°F (1713 SE 39TH)" % temp_f
		if not player_camera.is_position_behind(hotspot_world):
			var screen_pt := player_camera.unproject_position(hotspot_world)
			_tic_box.position = screen_pt - _tic_box.size * 0.5
			_tic_box.visible = true
		else:
			_tic_box.visible = false
	else:
		_lbl_tic_temp.text = "FLIR K65 TIC  •  AMBIENT 64°F (NO ACTIVE FIRE)"
		_tic_box.visible = false


func _refresh_hud_text() -> void:
	var mode_str := "ENGINE 9" if is_driving_engine9 else ("FLYING" if player_flying else "ON FOOT")
	if is_driving_engine9 and siren_audio.siren_mode > 0:
		mode_str += " [" + siren_audio.get_siren_label() + "]"
	_lbl_mode.text = "STATION 9 LITE  •  " + mode_str

	var spd_mps := absf(engine9_speed) if is_driving_engine9 else Vector2(player_vel.x, player_vel.z).length()
	var mph := roundi(spd_mps * 2.23694)
	_lbl_stats.text = "%d MPH | %d FPS | %d PSI | %d GAL" % [
		mph,
		roundi(_fps_smooth),
		roundi(pump_panel.master_discharge_psi),
		roundi(pump_panel.tank_gal),
	]

	if _fire_bar_panel and _fire_bar_panel.visible:
		_fire_bar_fill.value = fire_knockdown
		_lbl_fire_status.text = "1713 SE 39TH AVE — " + ("KNOCKED DOWN, LOSS STOPPED" if fire_completed else "KNOCKDOWN %d%%" % roundi(fire_knockdown))
		_lbl_fire_victim.visible = victim_state != VICTIM_NONE
		_lbl_fire_victim.text = ["", "VICTIM INSIDE", "CARRY TO MEDIC 309", "VICTIM SAVED"][victim_state]


# =============================================================================
# V14 IPHONE / MOBILE VIEWPORT VISUAL VERIFICATION CAPTURE SUITE
# =============================================================================

const SHOT_DIR := "/Users/anon/Documents/Station9FMA/renders/godot_v14_mobile"
const TOUR_X: float = -33.8               # Middle of the inner northbound lane, 4 m clear of the kerb and everything on it
const TOUR_Z := Vector2(20.0, -12.0)      # First and last frame of the drive, passing Station 9 on the right
const TOUR_SPEED: float = 11.5


func _run_v14_mobile_capture_suite() -> void:
	DirAccess.make_dir_recursive_absolute(SHOT_DIR + "/anim_mobile_tour")
	# Lay the HUD out as an iPhone 15/16 Pro does: 393 pt high, Dynamic Island at the sides, home bar below
	touch_controls.set_enabled(true)
	touch_controls.set_layout_override({"phone": true, "ui_scale": touch_controls.get_canvas_size().y / 393.0})
	if pump_panel.has_method("set_touch_ui"):
		pump_panel.call("set_touch_ui", true)
	await _hold_frames(45, 0.5)

	_pose_station_shot()
	await _hold_frames(36, 0.6)
	await _snap_mobile(SHOT_DIR + "/V14_M01_iPhone_Station9_TouchHUD_800m.png")

	_pose_pump_panel_shot()
	await _hold_frames(36, 1.2)
	await _snap_mobile(SHOT_DIR + "/V14_M02_iPhone_DirectTouch_3DPumpPanel.png")
	pump_panel.toggle_panel(0)

	_pose_night_drive_shot()
	await _hold_frames(20, 0.4)
	for fi in range(24):
		_place_tour_rig(float(fi) / 23.0)
		await get_tree().process_frame
		_place_tour_rig(float(fi) / 23.0)
		await _snap_mobile(SHOT_DIR + "/anim_mobile_tour/f_%02d.png" % fi)
	for _i in range(24):
		_place_tour_rig(0.34)
		await get_tree().process_frame
	await _snap_mobile(SHOT_DIR + "/V14_M03_iPhone_NightRain_Code3_Driving.png")
	_end_night_drive()

	_pose_fire_attack_shot()
	await _hold_frames(35, 1.3)
	await _snap_mobile(SHOT_DIR + "/V14_M04_iPhone_HouseFire_Rescue_Attack.png")
	_spray_held_touch = false
	_shot_cam = null

	print("=== V14 iPhone Mobile Verification Suite Complete! FPS: %d ===" % roundi(_fps_smooth))
	# The siren's generator playback has to be let go a few mixes before the engine shuts down
	siren_audio.siren_mode = 0
	if siren_audio.has_method("shutdown"):
		siren_audio.call("shutdown")
	for _i in range(12):
		await get_tree().process_frame
	get_tree().quit()


## At least `frames` frames and at least `seconds`: an uncapped desktop runs 35 frames before water has crossed a yard.
func _hold_frames(frames: int, seconds: float) -> void:
	var until := Time.get_ticks_msec() + roundi(seconds * 1000.0)
	while frames > 0 or Time.get_ticks_msec() < until:
		frames -= 1
		await get_tree().process_frame


func _hide_toast() -> void:
	_toast_timer = 0.0
	_toast_panel.visible = false


func _look_from(eye: Vector3, at: Vector3, fov: float) -> void:
	_shot_cam = Transform3D(Basis.looking_at(at - eye, Vector3.UP), eye)
	player_camera.fov = fov


## Faces the firefighter, and the nozzle, toward a point.
func _aim_player_at(at: Vector3, loft: float = 0.0) -> void:
	var d := at - (player_body.global_position + Vector3(0.0, 1.32, 0.0))
	player_cam_yaw = atan2(-d.x, -d.z)
	player_cam_pitch = atan2(d.y, Vector2(d.x, d.z).length()) - 0.14 + loft
	player_model.rotation.y = player_cam_yaw


## M01: across Chavez from the north-west. STATION 9 over the open bay, Engine 9 and Chief C4 on the apron, the avenue beyond.
func _pose_station_shot() -> void:
	_apply_weather_mode(WEATHER_DAY)
	_teleport_player(Vector3(-34.2, 0.05, -9.7))
	_aim_player_at(Vector3(-24.0, 1.3, -4.5))
	_look_from(Vector3(-38.6, 2.5, -14.2), Vector3(-26.8, 3.5, -1.6), 60.0)
	_hide_toast()


## M02: the operator's view of the pump panel, red preconnect pulled and ringed.
func _pose_pump_panel_shot() -> void:
	_shot_cam = null
	player_camera.fov = 66.0
	_teleport_player(engine9_body.global_position + Vector3(0.0, 0.08, 2.3))
	_hide_toast()
	pump_panel.set_hydrant_supply(true, 68.0)
	pump_panel.quick_charge_attack(false)
	pump_panel.set_discharge("preconnect_1", 0.78)
	pump_panel.step_hydraulics(1.2)
	pump_panel.toggle_panel(1)
	pump_panel.set_hovered_control_id("preconnect_1")


## M03: Code 3 up Chavez in the rain, the camera low enough for the wet road to carry the strobes.
func _pose_night_drive_shot() -> void:
	_apply_weather_mode(WEATHER_NIGHT_RAIN)
	_teleport_player(engine9_body.global_position + Vector3(0.0, 0.08, 2.3))
	if not is_driving_engine9:
		_toggle_drive_engine9()
	engine9_strobes_on = true
	touch_controls.set_pill_active("strobes", true)
	touch_controls.set_pill_active("siren", true)
	siren_audio.siren_mode = 1
	player_cam_yaw = 0.0
	_place_tour_rig(0.0)
	_hide_toast()


func _place_tour_rig(frac: float) -> void:
	engine9_body.global_position = Vector3(TOUR_X, 0.0, lerpf(TOUR_Z.x, TOUR_Z.y, frac))
	engine9_body.rotation.y = 0.0
	engine9_body.reset_physics_interpolation()
	engine9_speed = TOUR_SPEED
	var rig := engine9_body.global_position
	_look_from(rig + Vector3(-0.9, 4.3, 15.6), rig + Vector3(0.3, 1.9, -4.0), 48.0)


func _end_night_drive() -> void:
	_shot_cam = null
	engine9_speed = 0.0
	siren_audio.siren_mode = 0
	touch_controls.set_pill_active("siren", false)
	if is_driving_engine9:
		_toggle_drive_engine9()
	engine9_body.transform = Transform3D(Basis(Vector3.UP, PI * 0.5), ENGINE9_SPAWN)
	engine9_body.reset_physics_interpolation()


## M04: 125 PSI off the booster tank, straight through the forced front door of 1713.
func _pose_fire_attack_shot() -> void:
	_apply_weather_mode(WEATHER_DUSK)
	_trigger_dispatch_fire()
	_front_door_open = true
	pump_panel.set_hydrant_supply(false, 0.0)
	pump_panel.quick_charge_attack(false)
	pump_panel.set_discharge("preconnect_1", 1.0)
	pump_panel.step_hydraulics(0.8)
	_set_active_tool(0)
	_teleport_player(FIRE_TARGET_POS + Vector3(10.6, 0.0, 2.9))           # Out of reach of the hydrant, whose button would cover the porch
	_aim_player_at(FIRE_TARGET_POS + Vector3(5.2, 2.0, -0.1), 0.07)
	_look_from(FIRE_TARGET_POS + Vector3(15.3, 2.1, -1.1), FIRE_TARGET_POS + Vector3(6.0, 2.8, 3.1), 57.0)
	_spray_held_touch = true
	_hide_toast()


func _snap_mobile(path: String) -> void:
	if DisplayServer.get_name() == "headless":         # Nothing is ever drawn there: a dry run of the poses and the exit
		print("  (dry run) ", path.get_file())
		return
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	if img:
		img.save_png(path)
	var fps := maxi(Engine.get_frames_per_second(), roundi(_fps_smooth))
	var draws := int(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))
	var tris := int(Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
	var vram := int(Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0)
	if not path.contains("/anim_mobile_tour/"):
		print("  Captured V14 Mobile (%2d FPS | %4d draws | %7d tris | %4d MB VRAM): %s" % [fps, draws, tris, vram, path.get_file()])
