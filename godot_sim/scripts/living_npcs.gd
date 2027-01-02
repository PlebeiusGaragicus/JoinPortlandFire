class_name LivingCityNPCManager
extends Node3D
## V17 SKELETON3D LIVING PORTLAND: 19-bone skinned citizens (22 motion clips from npc_motion_clips.json),
## real Jolt Physics 6-segment articulated ragdolls, rich Portland social AI, dog-walkers, TriMet riders,
## cyclists, stray cats & ground crows.
##   - Citizens are drawn from SKELETON_ARCHETYPE_MODELS, all bound to the exact 19 bones in npc_motion_clips.json with fluid
##     0.22 s AnimationPlayer crossfade blending across walk_casual, walk_phone, jog, idle_chat_a/b, window_shop,
##     sit_bench, film_emergency, cover_ears_siren, flee_sprint, and proactive dive_dodge.
##   - V17: coffee, groceries, brisk commuting, rain umbrellas, phone checks, smoke coughing & triage have clips of their own.
##     Every archetype, accessory, material slot and V17 clip is optional: what is missing on disk is simply not used.
##   - NPC-DIVERSE-2: twelve kinds of Portlander. Parents push strollers, children walk beside a grown-up or to school, seniors
##     lean on a cane, wheelchair & power-chair users roll by, and hair comes in teal, magenta & violet. CAST_DECK deals them out
##     so that every stretch of sidewalk gets the mix; Mobility says how somebody gets about, and follows from the body model.
##     Children and strollers are never struck by anything: they are moved out of harm's way instead.
##   - Real Jolt Physics ragdolls launch on vehicle, tool, or falling-tree impacts (no driving through NPCs!),
##     capped at 6 simultaneous active ragdolls with automatic settling freeze and [E] ALS first-aid stabilization.
##   - V16: every path, spawn and step is kept 0.55 m clear of every building footprint (see `stats`), cyclists stop only
##     behind the stop bar, and dogs & cats are skinned 18-bone animals with their own moods.
##   - People & cyclists are AnimatableBody3D on Layer 5 (collision_layer = 16). Cats & crows have no collision.

signal civilian_struck(npc_name: String, pos: Vector3, cause: String, speed_mps: float, is_player_fault: bool)
## Passengers of a struck TriMet bus are hurt. info: see trigger_bus_crash_casualties().
signal bus_mass_casualty(info: Dictionary)
## A firefighter assessed & treated somebody for the first time. info: one victim of get_trauma_summary().
signal npc_stabilized(info: Dictionary)

const NPC_LAYER := 16
const RAGDOLL_LAYER := 32
const RAGDOLL_MASK := 7               # ground(1) | walls(2) | vehicles(4) (excludes NPC layer 16 to avoid crowd depenetration!)
const SHADOW_DIST := 45.0
const ANIM_DIST := 110.0
const CULL_DIST := 210.0
const HIDE_DIST := 228.0              # past the fade-out band the whole character is switched off
const SKEL_SHADOW_DIST := 26.0        # V15 Skeleton3D shadow casting distance
const SKEL_NEAR_DIST := 58.0          # V15 Skeleton3D full-rate animation distance
const SKEL_CULL_DIST := 135.0         # V15 Skeleton3D smooth LOD fade & cull distance (45-60 FPS budget)
const SKEL_HIDE_DIST := 148.0
const SKEL_TIER_DISTS := [SKEL_SHADOW_DIST, SKEL_NEAR_DIST, SKEL_HIDE_DIST]
# V15-NPC-NIGHT-PERF-FIX distance-tiered skeletal LOD update cadence (crushes `V15B_05` 22 FPS CPU skinning bottleneck
# across 149 citizens): 0..28 m full 60 Hz, 28..58 m every 4th tick (15 Hz), 58..92 m every 10th tick (6 Hz),
# > 92 m pivot hidden and AnimationPlayer stopped. Active ragdolls always run at full physics rate in _step_ragdolls().
const SKEL_LOD0_DIST := 28.0          # full 60 Hz smooth skeletal animation & ground tracking
const SKEL_LOD1_DIST := 58.0          # 15 Hz tier boundary
const SKEL_LOD2_DIST := 92.0          # 6 Hz tier boundary (past this: pivot hidden, AnimationPlayer stopped)
const SKEL_LOD1_STRIDE := 4
const SKEL_LOD2_STRIDE := 10
# Citizens behind the camera keep walking at their own cadence, only their pose waits. The time it skips is saved up in
# CityNPC.pose_dt and played on the next pose, so a clip is never out of step when the camera turns round.
const POSE_BEHIND_DIST := 18.0        # nearer than this the pose is always kept up (shadows, mirrors)
const POSE_BEHIND_M := -0.15          # metres along the view direction; less is behind the camera
const POSE_BEHIND_STRIDE := 8
const ANIM_BLEND_SEC := 0.22          # fluid AnimationPlayer crossfade blend duration
const MAX_ACTIVE_RAGDOLLS := 6        # strict simultaneous active Jolt ragdoll cap
const SPINE_SHARE: Array[float] = [0.14, 0.18, 0.28, 0.40]      # Spine, Chest, Neck, Head: parts of one bend, so they sum to 1
const RAGDOLL_FREEZE_SEC := 6.0       # freeze settled ragdoll bodies after 6 s while keeping injured pose
const DIVE_DETECT_DIST := 11.0        # proactive last-second dive_dodge detection range ahead of fast vehicles
const DIVE_MIN_VEH_SPEED := 5.5       # vehicle speed threshold (m/s) triggering dive_dodge
const TOOL_STRIKE_RADIUS := 0.55      # a tool's line must pass this close to a body to hit it
const AI_HAZARD_DIST := 48.0          # AI traffic farther from the camera is not checked against pedestrians
const AI_HAZARD_NEAR := 24.0          # every tick inside this, every AI_HAZARD_STRIDE ticks beyond it
const AI_HAZARD_STRIDE := 3
const WITNESS_RADIUS := 22.0          # bystanders within 22 m gasp, turn, film/check & call 911
const SIREN_COVER_RADIUS := 18.0      # pedestrians within 18 m of Code-3 siren cover their ears
const MID_STRIDE := 2                 # tick interval between ANIM_DIST and HIDE_DIST...
const FAR_STRIDE := 10                # ...and beyond it
const DEM_RISE := 0.16
const INSTANCES_JSON := "res://data/sim_v4_instances.json"
const BUILDING_MARGIN := 0.55         # shoulder room kept between a patrol line and any wall
const MAX_CURB_SHIFT := 1.2           # how far a patrol may squeeze toward the curb to pass a building
const MIN_PATROL_LEN := 36.0
const WALL_CELL := 32.0
const WALL_REACH := 3.2               # sideways distance from a path at which walls are still looked at
const WALL_OPEN := 50.0               # "no wall on this side"
const WALL_GUARD_DIST := 95.0         # per-tick wall check within this distance of the camera
## Cyclists & signals, metres from the junction centre
const CYC_STOP_MIN := 7.5             # closer than this a rider is in the junction and keeps going
const CYC_STOP_MAX := 16.5
const CYC_STOP_AT := 12.4             # where the rider's centre waits: front wheel behind the crosswalk
const CYC_CLEAR_PAST := 10.0          # the junction is behind us
## Pets
const PET_FEAR_DIST := 30.0           # sirens & fire
const PET_NOTICE_DIST := 6.0          # the player
const PET_CALM_SEC := 2.5
const PET_MARGIN := 0.55
const PET_CURB := 1.55                # dogs on a leash stay this close to the sidewalk line, off the asphalt
const LEASH_LEN := 1.9
# V17 micro-life, inside SKEL_LOD0_DIST only
const GAZE_PLAYER_DIST := 6.0         # the player on foot is worth a glance
const GAZE_E9_DIST := 60.0            # Engine 9 running Code 3
const GAZE_FIRE_DIST := 55.0
const GAZE_MAX_YAW := 1.05            # how far neck & head turn; anything more than GAZE_BEHIND off is ignored
const GAZE_BEHIND := 1.75
const LEG_THIGH := 0.43               # hip to knee & knee to ankle of the 19-bone skeleton
const LEG_SHIN := 0.415
const FOOT_PROBE := 0.34              # ground is compared this far ahead & behind
enum PetAct { MOVE, LOOK, SNIFF, SIT, GROOM, ALERT, FLEE, COWER }
enum { PB_HIPS = 0, PB_CHEST = 1, PB_NECK = 2, PB_HEAD = 3, PB_EAR_L = 4, PB_EAR_R = 5, PB_TAIL = 6, PB_LEGS = 10 }
const PET_BONES: Array[String] = ["Hips", "Chest", "Neck", "Head", "Ear_L", "Ear_R", "Tail_0", "Tail_1", "Tail_2", "Tail_3",
	"Leg_FL", "Paw_FL", "Leg_FR", "Paw_FR", "Leg_BL", "Paw_BL", "Leg_BR", "Paw_BR"]
const PET_PARENTS: Array[int] = [-1, 0, 1, 2, 3, 3, 0, 6, 7, 8, 1, 10, 1, 12, 0, 14, 0, 16]
## Phase offsets for FL, FR, BL, BR
const DOG_TROT: Array[float] = [0.0, 0.5, 0.5, 0.0]
const CAT_WALK: Array[float] = [0.25, 0.75, 0.0, 0.5]
const GALLOP: Array[float] = [0.0, 0.10, 0.52, 0.62]

# V11 City-Wide Pedestrian Bubble Streaming + GTA Interactive NPCs
const PED_STREAM_INTERVAL := 1.4      # seconds between amortized sidewalk streaming passes
const PED_STREAM_MAX_PER_PASS := 3    # max walkers/dog-walkers relocated per pass
const PED_STREAM_FAR_DIST := 300.0    # non-riding walkers beyond 300 m may recycle
const PED_STREAM_MIN_DIST := 85.0     # never pop an NPC closer than 85 m to camera
const PED_STREAM_MAX_DIST := 210.0    # outer sidewalk placement band
const PED_BUBBLE_TARGET := 16         # desired lively sidewalk density within 210 m
const BUBBLE_POOL_SIZE := 4           # pooled billboard Label3D speech bubbles (zero per-NPC cost)
const BUBBLE_DURATION := 4.5
const BUBBLE_FADE_TIME := 0.85
const BUBBLE_LIFT_INJURED := 0.55     # label height above a downed torso
const BUBBLE_CROWD_DIST := 3.0        # labels this close together are stacked instead of overlapping
const BUBBLE_PILL := Color(0.035, 0.05, 0.085, 0.84)
# V15-NPC-NIGHT-PERF-FIX crisp speech-pill readability: warm readable white/amber text & crisp dark subtle
# outline so "OH GOD! CALL 911!!" bystander labels never blend grey-on-asphalt on rainy Portland nights.
const BUBBLE_TEXT := Color(0.98, 0.96, 0.92, 1.0)
const BUBBLE_OUTLINE := Color(0.03, 0.04, 0.06, 0.92)
const BUBBLE_OUTLINE_SIZE := 10

# V12 Cinematic Emergency Bystander Behavior
const BYSTANDER_ALERT_RADIUS := 45.0     # Pedestrians within 45 m react to active fire/crash/emergency
const BYSTANDER_RING_MIN := 14.0         # Safe inner viewing ring distance (m)
const BYSTANDER_RING_MAX := 26.0         # Safe outer viewing ring distance (m)
const EMERGENCY_AUTO_CLEAR_SEC := 90.0   # Auto-expiry safety timer releasing bystanders cleanly
const SMOKE_WIND_DIR := Vector2(0.74, 0.67)  # Prevailing Portland downwind smoke drift direction

# V13-B4 Code-3 Curb Yielding, Head-Watching & 30+ m Safe Evacuation Perimeter
const CODE3_WATCH_RADIUS := 28.0         # Pedestrians <= 28 m pause at crosswalks & turn heads to watch Code-3 Engine 9
const CODE3_SENSE_RADIUS := 32.0         # Fast squared-distance early-out radius
const CODE3_CROSSWALK_MARGIN := 6.5      # Curb/crosswalk lookahead margin before entering intersection
const MANUAL_EVAC_MIN_DIST := 34.0       # Safe 30+ m perimeter when firefighter evacuates emergency bystanders
const TIER_DISTS := [SHADOW_DIST, ANIM_DIST, HIDE_DIST]

const PORTLAND_NAMES := [
	"Maya", "Liam", "Chloe", "Sam", "Priya", "Owen", "Tessa", "Noah",
	"Hannah", "Diego", "Claire", "Devon", "Naomi", "Gabe", "Zoe", "Ethan",
	"Nora", "Caleb", "Iris", "Ruby", "Lucas", "Simone", "Theo", "Audrey",
	"Mateo", "Elena", "Julian", "Keiko", "Avery", "Ben", "Mila", "Rowan",
	"Sadie", "Omar", "Clara", "Isaac", "Nadia", "Finn", "Phoebe", "Leo",
]
## Names in PORTLAND_NAMES that steer the choice of body, hair & beard. The others may be anybody.
const FEMININE_NAMES: Array[String] = [
	"Maya", "Chloe", "Priya", "Tessa", "Hannah", "Claire", "Naomi", "Zoe", "Nora", "Iris",
	"Ruby", "Simone", "Audrey", "Elena", "Keiko", "Mila", "Sadie", "Clara", "Nadia", "Phoebe",
]
const MASCULINE_NAMES: Array[String] = [
	"Liam", "Owen", "Noah", "Diego", "Gabe", "Ethan", "Caleb", "Lucas",
	"Theo", "Mateo", "Julian", "Ben", "Omar", "Isaac", "Finn", "Leo",
]
## [from z, to z] of Hawthorne, Belmont, Division & Burnside with their sidewalks: where the markets are
const MARKET_Z_BANDS: Array[Vector2] = [Vector2(-175.0, -138.0), Vector2(-675.0, -628.0), Vector2(570.0, 666.0), Vector2(-1445.0, -1342.0)]
const WALKER_PERSONAS := [
	"Sunnyside Resident", "Hawthorne Local", "Belmont Regular",
	"Richmond Neighbor", "Buckman Local", "Laurelhurst Resident",
]
const DOG_PERSONAS := [
	"Laurelhurst Dog Walker", "Sunnyside Dog Walker", "Hawthorne Dog Walker", "Mt. Tabor Dog Walker",
]
const JOGGER_PERSONAS := ["Runner", "Mt. Tabor Hiker", "Laurelhurst Runner"]

## Extra outer FMA 09 sidewalk corridors for camera-bubble streaming (ZERO extra NPC nodes spawned!):
## [street, axis (0 = x, 1 = z), from, to, sidewalk offset, neighborhood]
const OUTER_SIDEWALK_PATROLS := [
	["stark_west", 0, -1760.0, -680.0, 7.40, "Buckman"],
	["stark_west", 0, -1760.0, -680.0, -7.40, "Buckman"],
	["stark_west", 0, -640.0, -72.0, 7.40, "Sunnyside"],
	["stark_west", 0, -640.0, -72.0, -7.40, "Sunnyside"],
	["stark_east", 0, 240.0, 840.0, 7.40, "North Tabor"],
	["stark_east", 0, 240.0, 840.0, -7.40, "North Tabor"],
	["stark_east", 0, 910.0, 1520.0, 7.40, "Mt. Tabor"],
	["stark_east", 0, 910.0, 1520.0, -7.40, "Mt. Tabor"],
	["se_50th", 1, -100.0, 560.0, 8.20, "Mt. Tabor"],
	["se_50th", 1, -100.0, 560.0, -8.20, "Mt. Tabor"],
	["se_50th", 1, 660.0, 1340.0, 8.20, "Richmond"],
	["se_50th", 1, 660.0, 1340.0, -8.20, "Richmond"],
	["se_30th", 1, -930.0, -672.0, 7.40, "Laurelhurst"],
	["se_30th", 1, -930.0, -672.0, -7.40, "Laurelhurst"],
	["se_30th", 1, -618.0, -186.0, 7.40, "Sunnyside"],
	["se_30th", 1, -618.0, -186.0, -7.40, "Sunnyside"],
	["glisan_east", 0, 120.0, 840.0, 8.20, "Laurelhurst"],
	["glisan_east", 0, 120.0, 840.0, -8.20, "Laurelhurst"],
	["glisan_east", 0, 910.0, 1820.0, 8.20, "North Tabor"],
	["glisan_east", 0, 910.0, 1820.0, -8.20, "North Tabor"],
	["glisan_west", 0, -880.0, -240.0, 7.40, "Kerns"],
	["glisan_west", 0, -880.0, -240.0, -7.40, "Kerns"],
	["division", 0, -1600.0, -600.0, 8.40, "Division"],
	["division", 0, -1600.0, -600.0, -8.40, "Division"],
	["division", 0, 210.0, 840.0, 8.40, "Richmond"],
	["division", 0, 210.0, 840.0, -8.40, "Richmond"],
	["division", 0, 910.0, 1820.0, 8.40, "Mt. Tabor"],
	["division", 0, 910.0, 1820.0, -8.40, "Mt. Tabor"],
	["hawthorne", 0, -1520.0, -600.0, 8.40, "Buckman"],
	["hawthorne", 0, -1520.0, -600.0, -8.40, "Buckman"],
	["hawthorne", 0, 420.0, 800.0, 8.40, "Mt. Tabor"],
	["hawthorne", 0, 420.0, 800.0, -8.40, "Mt. Tabor"],
	["belmont", 0, -1330.0, -630.0, 7.80, "Buckman"],
	["belmont", 0, -1330.0, -630.0, -7.80, "Buckman"],
	["belmont", 0, 420.0, 1160.0, 7.80, "Mt. Tabor"],
	["belmont", 0, 420.0, 1160.0, -7.80, "Mt. Tabor"],
]

const SKELETON_PED_MODEL := "res://assets_v4/v15_skeleton_citizen.glb"
const CITIZEN_COAT_MODEL := "res://assets_v4/v17_citizen_female_coat.glb"
const CITIZEN_HIKER_MODEL := "res://assets_v4/v17_citizen_pnw_hiker.glb"
const CITIZEN_PUFFER_MODEL := "res://assets_v4/v17_citizen_puffer_casual.glb"
const CITIZEN_RUNNER_MODEL := "res://assets_v4/v17_citizen_runner_senior.glb"
const CITIZEN_CHILD_MODEL := "res://assets_v4/v17_citizen_child.glb"
const CITIZEN_STROLLER_MODEL := "res://assets_v4/v17_citizen_parent_stroller.glb"
const CITIZEN_ELDERLY_MODEL := "res://assets_v4/v17_citizen_elderly.glb"
const CITIZEN_PLUS_MODEL := "res://assets_v4/v17_citizen_plus_size.glb"
const CITIZEN_WHEELCHAIR_MODEL := "res://assets_v4/v17_citizen_wheelchair.glb"
const CITIZEN_POWERCHAIR_MODEL := "res://assets_v4/v17_citizen_electric_chair.glb"
const CITIZEN_ALT_MODEL := "res://assets_v4/v17_citizen_portland_alt.glb"
## Sculpted bodies on one skeleton. Those on disk are used, the rest are skipped.
const SKELETON_ARCHETYPE_MODELS: Array[String] = [
	SKELETON_PED_MODEL, CITIZEN_COAT_MODEL, CITIZEN_HIKER_MODEL, CITIZEN_PUFFER_MODEL, CITIZEN_RUNNER_MODEL,
	CITIZEN_CHILD_MODEL, CITIZEN_STROLLER_MODEL, CITIZEN_ELDERLY_MODEL, CITIZEN_PLUS_MODEL,
	CITIZEN_WHEELCHAIR_MODEL, CITIZEN_POWERCHAIR_MODEL, CITIZEN_ALT_MODEL,
]
const CITIZEN_BONES: Array[String] = ["Pelvis", "Spine", "Chest", "Neck", "Head",
	"Shoulder_L", "UpperArm_L", "Forearm_L", "Hand_L", "Shoulder_R", "UpperArm_R", "Forearm_R", "Hand_R",
	"Thigh_L", "Shin_L", "Foot_L", "Thigh_R", "Shin_R", "Foot_R"]
## One of these at a time, so no two ever overlap: [accessory node, weight on feminine-named citizens, weight on others]
const HEAD_STYLES := [
	["Hair_Short", 0.12, 0.40], ["Hair_Long", 0.30, 0.06], ["Hair_Bun", 0.20, 0.03], ["Hair_Curly", 0.18, 0.15],
	["Beanie", 0.13, 0.21], ["Cap", 0.07, 0.15],
	["Hair_Bob", 0.28, 0.06], ["Hair_Ponytail", 0.28, 0.06], ["Hair_TopBun", 0.16, 0.12],
	["Hair_Undercut", 0.28, 0.44], ["Hair_PunkBob", 0.36, 0.24], ["Hair_SpaceBuns", 0.30, 0.12],
]
const HATS: Array[String] = ["Beanie", "Cap"]
const MOTION_CLIPS_JSON := "res://assets_v4/npc_motion_clips.json"
## The clips as baked by ensure_motion_library(), and what they were baked from. Safe to delete; made again when stale.
const CLIP_CACHE_RES := "user://v17_npc_clips_v2.res"
const CLIP_CACHE_META := "user://v17_npc_clips_v2.meta"
const CLIP_CACHE_FORMAT := 2          # raise this when the baking code changes what it makes of the same JSON
## Ground speed (m/s) at which a clip's feet do not slide. move_speed_mps in the JSON wins over these.
const CLIP_SPEEDS := {
	"walk_casual": 1.35, "walk_phone": 1.05, "jog": 3.05, "flee_sprint": 5.2,
	"walk_coffee": 1.25, "walk_groceries": 1.15, "walk_umbrella_rain": 1.30, "walk_brisk": 1.70,
	"walk_stroller": 1.15, "walk_elderly_cane": 0.85, "wheelchair_push": 1.25, "electric_chair_drive": 1.65,
}
## Walk cycles, crossfaded in step with each other
const GAIT_CLIPS: Array[String] = ["walk_casual", "walk_phone", "walk_coffee", "walk_groceries", "walk_umbrella_rain", "walk_brisk",
	"walk_stroller", "walk_elderly_cane"]
## Clips that leave a cup or a shopping bag in the hand
const CARRY_CLIPS: Array[String] = ["walk_casual", "walk_coffee", "walk_groceries", "idle_chat_a", "idle_chat_b", "window_shop", "walk_elderly_cane"]
## Clips in which a cane is in the right hand. In all but the walk itself that arm is laid over the clip, cane on the ground:
## it stands there as it does this far into the loop of walk_elderly_cane (within 15 mm in each of them).
const CANE_CLIPS: Array[String] = ["walk_elderly_cane", "walk_casual", "idle_chat_a", "idle_chat_b", "window_shop"]
const CANE_REST_AT := 0.0556
## Hands on top of the push-rims: where wheelchair_push comes to rest, as a share of the loop & of every half of it
const CHAIR_REST_AT := 0.239
## Clips in which the umbrella is down, and those in which the head has something better to do than look around
const NO_UMBRELLA_CLIPS: Array[String] = ["cover_ears_siren", "film_emergency", "flee_sprint", "dive_dodge", "idle_smoke_cough"]
const GAZE_BUSY_CLIPS: Array[String] = ["cover_ears_siren", "film_emergency", "flee_sprint", "dive_dodge", "walk_phone", "idle_phone_check"]
const PED_MODEL := "res://assets_v4/anim_pedestrian_casual.glb"
const DOG_MODEL := "res://assets_v4/anim_dog_trotting.glb"
const CAT_MODEL := "res://assets_v4/anim_stray_cat.glb"
const CROW_MODEL := "res://assets_v4/anim_crow_ground.glb"
const CYCLIST_MODEL := "res://assets_v4/anim_cyclist_pedaling.glb"

const UMBRELLA_COLORS := [
	Color("1f5a46"), Color("7f2432"), Color("233b5c"), Color("c99624"),
	Color("3d4550"), Color("2c7874"), Color("6c4278"), Color("b84c2c"),
]

# Joint dimensions of the GLBs (metres, character space).
const HIP_Y := 0.88
const THIGH := 0.42
const SHIN := 0.46
const SHOULDER := Vector3(0.205, 1.40, 0.006)
const UPPER_ARM := 0.275
const FOREARM := 0.29
const HIP_SWING := 0.52
const ARM_SWING := 0.40
const JOG_SWING := 0.72
const DOG_COLLAR := Vector3(0.0, 0.50, -0.285)
const DOG_AHEAD := 0.95
const DOG_RIGHT := 0.55
const BIKE_WHEEL_R := 0.34
const BIKE_CRANK := 0.17
const BIKE_BB := Vector2(0.29, 0.06)      # bottom bracket (y, z)
const BIKE_HIP := Vector2(0.965, 0.215)   # rider hip (y, z)
const BIKE_THIGH := 0.43
const BIKE_SHIN := 0.46
const BIKE_GEAR := 2.6                    # wheel turns per crank turn

# V16 kinetic trauma. Speeds are the change of velocity of the person, m/s.
const YELLOW_DV := 3.5                   # below: bruises & a fright
const RED_DV := 8.0
const RED_DV_HEAVY := 6.0
const HEAVY_STRIKER_KG := 3000.0
const PERSON_MASS_KG := 75.0
const MAX_BLOOD_DECALS := 24
const MAX_BUS_INCIDENTS := 2
const MINOR_RECOVER_SEC := 25.0          # a bruised pedestrian walks on after this
const TRAUMA_MIN_AGE := 120.0            # older & farther away than this, casualties are taken care of off-screen
const TRAUMA_FORGET_DIST := 240.0
const CALM_RADIUS := 10.0                # treating somebody calms the frantic this close
const TRIAGE_WORD := {"RED": "IMMEDIATE", "YELLOW": "DELAYED", "GREEN": "MINOR"}
## [centre in bone space, half width & half depth] of the clothed body there, measured on v15_skeleton_citizen.glb
const LIMB_SLEEVE := {
	"Thigh_L": [Vector3(0.003, -0.19, 0.010), Vector2(0.086, 0.104)], "Thigh_R": [Vector3(-0.003, -0.19, 0.010), Vector2(0.086, 0.104)],
	"Shin_L": [Vector3(0.0, -0.14, 0.0), Vector2(0.066, 0.076)], "Shin_R": [Vector3(0.0, -0.14, 0.0), Vector2(0.066, 0.076)],
	"Forearm_L": [Vector3(0.0, -0.13, -0.002), Vector2(0.050, 0.052)], "Forearm_R": [Vector3(0.0, -0.13, -0.002), Vector2(0.050, 0.052)],
	"Chest": [Vector3(0.0, 0.05, -0.002), Vector2(0.190, 0.140)], "Head": [Vector3(0.0, 0.135, -0.004), Vector2(0.088, 0.110)],
}
## Points of each bone that can rest on the ground: [bone space, radius]
const BODY_CONTACTS := {
	"Pelvis": [[Vector3(-0.08, 0.0, 0.0), 0.10], [Vector3(0.08, 0.0, 0.0), 0.10], [Vector3(0.0, 0.0, 0.06), 0.08]],
	"Chest": [[Vector3(-0.09, 0.08, 0.0), 0.10], [Vector3(0.09, 0.08, 0.0), 0.10], [Vector3(0.0, 0.10, 0.05), 0.09]],
	"Head": [[Vector3(0.0, 0.09, 0.0), 0.10]],
	"UpperArm": [[Vector3.ZERO, 0.06]], "Forearm": [[Vector3.ZERO, 0.045]], "Hand": [[Vector3(0.0, -0.06, 0.0), 0.03]],
	"Shin": [[Vector3.ZERO, 0.065]], "Foot": [[Vector3(0.0, -0.03, 0.04), 0.03], [Vector3(0.0, -0.03, -0.14), 0.03]],
}

enum Mentation { ALERT, CONFUSED, AGITATED, OBTUNDED }
enum Posture { RAGDOLL, SUPINE, LATERAL, FETAL, PRONE, SEATED, KNEELING, WALKING, PACING, WAVING, STANDING }
enum Kind { WALKER, DOG_WALKER, JOGGER, WAITING }
enum Ride { NONE, WAIT, BOARD, ABOARD, ALIGHT, STROLL, RETURN }
enum CrowDo { IDLE, PECK, HOP, FLUTTER, FLY }
enum BystanderAct { NONE, FILM_PHONE, POINT_TALK, COUGH_RETREAT }
enum SocialRole { ROAM, WALK_PHONE, CHAT_DUO, WINDOW_SHOP, BENCH_SIT }
enum StreetLife { CASUAL, COFFEE, GROCERIES, BRISK }
enum Mobility { FOOT, STROLLER, CANE, MANUAL_CHAIR, POWER_CHAIR }
enum Cast { ANY, STROLLER, ELDERLY, MANUAL_CHAIR, POWER_CHAIR, PLUS_SIZE, ALT, FAMILY, CHILD }

const CAST_MODELS := {
	Cast.STROLLER: CITIZEN_STROLLER_MODEL, Cast.ELDERLY: CITIZEN_ELDERLY_MODEL, Cast.MANUAL_CHAIR: CITIZEN_WHEELCHAIR_MODEL,
	Cast.POWER_CHAIR: CITIZEN_POWERCHAIR_MODEL, Cast.PLUS_SIZE: CITIZEN_PLUS_MODEL, Cast.ALT: CITIZEN_ALT_MODEL, Cast.CHILD: CITIZEN_CHILD_MODEL,
}
const MODEL_MOBILITY := {
	CITIZEN_STROLLER_MODEL: Mobility.STROLLER, CITIZEN_ELDERLY_MODEL: Mobility.CANE,
	CITIZEN_WHEELCHAIR_MODEL: Mobility.MANUAL_CHAIR, CITIZEN_POWERCHAIR_MODEL: Mobility.POWER_CHAIR,
}
const MOBILITY_CLIPS := {
	Mobility.FOOT: "walk_casual", Mobility.STROLLER: "walk_stroller", Mobility.CANE: "walk_elderly_cane",
	Mobility.MANUAL_CHAIR: "wheelchair_push", Mobility.POWER_CHAIR: "electric_chair_drive",
}
## Usual speeds on the sidewalk [from, to] & the most they manage when told to clear out, m/s: within what each clip can keep up with
const MOBILITY_PACE := {
	Mobility.STROLLER: [1.05, 1.25, 1.65], Mobility.CANE: [0.78, 0.92, 1.20],
	Mobility.MANUAL_CHAIR: [1.10, 1.40, 1.80], Mobility.POWER_CHAIR: [1.50, 1.80, 2.30],
}
## Who the next walkers are, dealt in this order & over again: 4 strollers, 5 seniors, 2 + 2 chairs, 6 plus-size, 6 alt, 2 parents with a
## child & 13 of the others in 40, shuffled so that any dozen neighbours are a mix. Kinds without a model on disk become ANY.
const CAST_DECK := [
	Cast.PLUS_SIZE, Cast.ANY, Cast.FAMILY, Cast.STROLLER, Cast.ANY, Cast.ELDERLY, Cast.ALT, Cast.MANUAL_CHAIR, Cast.ANY, Cast.PLUS_SIZE,
	Cast.ANY, Cast.ALT, Cast.ELDERLY, Cast.STROLLER, Cast.ANY, Cast.PLUS_SIZE, Cast.POWER_CHAIR, Cast.ANY, Cast.ALT, Cast.ANY,
	Cast.ELDERLY, Cast.PLUS_SIZE, Cast.FAMILY, Cast.ANY, Cast.STROLLER, Cast.ALT, Cast.MANUAL_CHAIR, Cast.ANY, Cast.PLUS_SIZE, Cast.ELDERLY,
	Cast.ANY, Cast.ANY, Cast.ALT, Cast.STROLLER, Cast.PLUS_SIZE, Cast.POWER_CHAIR, Cast.ANY, Cast.ELDERLY, Cast.ANY, Cast.ALT,
]
## Role names of spawn_skeleton_citizen_at() that ask for one kind of person
const ROLE_CASTS := {
	"walk_stroller": Cast.STROLLER, "walk_elderly_cane": Cast.ELDERLY, "wheelchair_push": Cast.MANUAL_CHAIR,
	"electric_chair_drive": Cast.POWER_CHAIR, "child": Cast.CHILD, "plus_size": Cast.PLUS_SIZE, "portland_alt": Cast.ALT,
	"elderly_bench": Cast.ELDERLY,
}
const SKELETON_HEAD_Y := 1.545         # head joint of the 19-bone skeleton
const CHILD_SCALE := 0.68
const SEATED_SHARE := 0.82             # head height in a chair, relative to standing
const CHILD_ASIDE := 0.62              # a child walks this far beside & behind its grown-up: 0.75 m apart
const CHILD_BEHIND := 0.42
const SCHOOL_AGE_PERSONAS := ["Neighborhood Kid", "Grade Schooler", "Young Portlander"]
const SENIOR_PERSONAS := ["Laurelhurst Senior", "Retired Teacher", "Hawthorne Old-Timer", "Mt. Tabor Gardener"]
const ALT_PERSONAS := ["Hawthorne Artist", "Belmont Barista", "Vinyl Collector", "Eastside Drummer"]
const PARENT_PERSONAS := ["Sunnyside Parent", "Laurelhurst Parent", "Richmond Parent"]

## 24 Pacific Northwest outfits: [jacket, trousers, beanie / cap / pack, shoes]
const OUTFITS := [
	[Color("d9a520"), Color("2b3a55"), Color("2f4a3a"), Color("3a2a20")],   # mustard rain shell, dark denim
	[Color("1f5f4a"), Color("7a6a50"), Color("c8552b"), Color("2a2622")],   # forest fleece, khakis
	[Color("a52a2a"), Color("27303f"), Color("20242c"), Color("4a3323")],   # brick flannel, indigo jeans
	[Color("2a5d8f"), Color("3b3d42"), Color("d8d2c0"), Color("dcdcd8")],   # blue softshell, charcoal
	[Color("8fa086"), Color("41597a"), Color("6b3e2e"), Color("53402f")],   # sage Gore-Tex, washed jeans
	[Color("1e2024"), Color("1b1c20"), Color("8a1f2d"), Color("e4e2dc")],   # all black, white trainers
	[Color("c65d3a"), Color("4b5b6e"), Color("274b5c"), Color("35302c")],   # rust sweater, slate jeans
	[Color("e6dcc6"), Color("5a4636"), Color("9a7b3f"), Color("6a4a33")],   # oatmeal knit, brown cords
	[Color("6a4a86"), Color("2e3544"), Color("bfc3c9"), Color("25252a")],   # plum puffer, navy jeans
	[Color("2f8f8a"), Color("8a8478"), Color("e0a93a"), Color("4b4b50")],   # teal anorak, stone chinos
	[Color("b8692a"), Color("3c4534"), Color("e3d6b8"), Color("4c3524")],   # burnt ochre fleece, olive trousers
	[Color("3f434a"), Color("23262d"), Color("a8553a"), Color("2b1d16")],   # charcoal wool peacoat, black denim
	[Color("70203a"), Color("343a46"), Color("d9cbb0"), Color("e2dfd8")],   # burgundy puffer, graphite jeans
	[Color("2c3f66"), Color("1f2b47"), Color("c7963c"), Color("7a5232")],   # raw indigo denim on denim, tan boots
	[Color("6c7046"), Color("4a3d2e"), Color("b5482c"), Color("5a4028")],   # olive canvas, duck-brown work trousers
	[Color("7c4a6b"), Color("57606b"), Color("ece4d4"), Color("3a3034")],   # plum knit, pewter wool
	[Color("2d4a36"), Color("2a3342"), Color("d08a2e"), Color("443022")],   # forest parka, ink jeans
	[Color("9c4a2c"), Color("3a4a60"), Color("33504a"), Color("5c3d2a")],   # rust corduroy, mid-blue denim
	[Color("c19a68"), Color("2c2d33"), Color("6b2836"), Color("2e211a")],   # camel overcoat, black trousers
	[Color("5b6b7c"), Color("20232a"), Color("e06a3a"), Color("c9d24a")],   # slate athletic vest, running tights
	[Color("d4573f"), Color("262a33"), Color("2c3e50"), Color("dfe3e6")],   # salmon-red trail shell, black tights
	[Color("3b6e8c"), Color("a39274"), Color("7d2e2e"), Color("6d5038")],   # Columbia-blue rain jacket, sand chinos
	[Color("a9b7bd"), Color("38465c"), Color("d4a63c"), Color("49423c")],   # fog-grey windbreaker, navy jeans
	[Color("4a3a5c"), Color("6e5a48"), Color("8fae9a"), Color("31272a")],   # blackberry hoodie, walnut cords
]
## Tints over a near-white skin texture, light to deep: 0-3 fair, 4-6 medium, 7-9 deep. All keep a warm undertone.
const SKIN_TONES := [
	Color("f2cfb6"), Color("e9bd9d"), Color("dfae89"), Color("d29d76"), Color("c08a61"),
	Color("ab7650"), Color("94603f"), Color("7b4c31"), Color("633b27"), Color("4c2c1d"),
]
## Raven, espresso, dark chestnut, chestnut, auburn, copper, golden blonde, silver-grey, salt & pepper
const HAIR_TONES := [
	Color("15110f"), Color("2c1c12"), Color("47291a"), Color("6a4226"), Color("7a3219"),
	Color("a5532a"), Color("c29a5b"), Color("a29e98"), Color("5f5851"),
]
const HAIR_SILVER := 7                # first of the grey tones
## Silver, white, salt & pepper, steel
const SENIOR_HAIR_TONES := [Color("bdbab4"), Color("e9e6df"), Color("7d7973"), Color("9a9a9c")]
## "This is Portland, after all."
const VIVID_HAIR := {
	"ELECTRIC_TEAL": Color("12b5b0"), "NEON_MAGENTA": Color("e0287d"), "LAVENDER_VIOLET": Color("9a6fd0"), "ROSE_PINK": Color("e88aa8"),
	"EMERALD_GREEN": Color("1f9d5c"), "COBALT_BLUE": Color("2a55c8"), "COPPER_ORANGE": Color("d9642a"), "BLEACHED_PLATINUM": Color("ece2c4"),
}
const DYED_ALT := 0.75                 # share of portland_alt with vivid hair...
const DYED_YOUNG := 0.22               # ...and of the other young adults
const PIERCING_METALS := [Color(0.80, 0.81, 0.84), Color(0.80, 0.81, 0.84), Color(1.0, 0.78, 0.36)]      # titanium, titanium, gold
## Powder coat of wheelchairs: blue, red, teal, violet, black, orange
const CHAIR_COLORS := [Color("2f6fb5"), Color("b3202a"), Color("2a8f88"), Color("6a4a9a"), Color("2b2d31"), Color("d2691e")]
## Running kit: [top, tights, cap, shoes]
const JOG_KITS := [
	[Color("ff5a4a"), Color("24262c"), Color("f2f2ee"), Color("f4f4f0")],   # neon coral, charcoal tights, white shoes
	[Color("1f7bff"), Color("1b1d24"), Color("1f7bff"), Color("d8ff3a")],   # electric blue, volt shoes
	[Color("c8f031"), Color("2b2e36"), Color("20242c"), Color("f4f4f0")],   # lime volt, white shoes
	[Color("3a3d44"), Color("17181c"), Color("ff5a4a"), Color("ff6a3c")],   # charcoal, neon orange shoes
	[Color("ff3d8a"), Color("272a3a"), Color("f2f2ee"), Color("c8f031")],   # hot pink, volt shoes
]
const LENS_TINTS := [Color(0.86, 0.91, 0.93, 0.20), Color(0.88, 0.90, 0.88, 0.16), Color(0.20, 0.22, 0.25, 0.62), Color(0.42, 0.28, 0.16, 0.52)]
## Slots that get a surface finish even where no tint applies
const FINISHED_SLOTS: Array[String] = ["Skin", "Eye", "Eye_Cornea", "Hair", "GlassLens", "EyeCornea", "PiercingMetal"]

## [main, light, dark ears, collar, size]: Golden Retriever, Black Lab, Husky, Brown Terrier
const DOG_COATS := [
	[Color("c98d45"), Color("e6c28a"), Color("b0702f"), Color("b3202a"), 1.0],
	[Color("17161a"), Color("1f1e22"), Color("111013"), Color("2a6fb0"), 0.98],
	[Color("737880"), Color("eceae6"), Color("4a4e56"), Color("d0752a"), 0.97],
	[Color("7a4a2a"), Color("a8794f"), Color("56321b"), Color("2f8a57"), 0.66],
]
## [main, light, dark bands, nose & inner ear]: Orange Tabby, Tuxedo, Calico Gray
const CAT_COATS := [
	[Color("cf7a2c"), Color("f0d3a8"), Color("9c4f16"), Color("d98a80")],
	[Color("141417"), Color("f2f0ec"), Color("0d0d10"), Color("6a4a4a")],
	[Color("85868c"), Color("efe9de"), Color("a8632f"), Color("c98f88")],
]
## [jersey, tights, helmet, frame & pannier trim]
const KITS := [
	[Color("e8e03a"), Color("1c1d22"), Color("f0f0ee"), Color("2c6e9e")],
	[Color("d9542b"), Color("24262c"), Color("2a2c31"), Color("d8d8d4")],
	[Color("2b7f6d"), Color("33415c"), Color("e2b23a"), Color("1e1f23")],
	[Color("3a5fae"), Color("1a1b1f"), Color("d23b3b"), Color("8fb34a")],
	[Color("8c2f4f"), Color("4a4b50"), Color("e9e6df"), Color("b8442e")],
	[Color("50545c"), Color("202126"), Color("47b0c4"), Color("d9a520")],
]

## Real OSM centerlines that TrafficManager.CORRIDORS does not carry.
const LOCAL_CENTERLINES := {
	"chavez_south": [[-29.9, 270.0], [-23.5, 564.1], [-21.8, 737.9], [-22.7, 1345.0]],
	"se_40th_n": [[63.3, -485.9], [62.0, -155.7]],
	"se_40th_s": [[87.6, -155.6], [86.1, 207.1]],
	"salmon_w": [[-880.0, -409.5], [-58.0, -407.1]],
	"salmon_e": [[-30.0, -407.0], [505.0, -405.5]],
	"taylor_w": [[-980.0, -487.7], [-60.0, -486.6]],
	"taylor_e": [[-32.0, -486.5], [470.0, -485.3]],
	"laurelhurst_promenade": [[-613.0, -1113.6], [-587.8, -1104.8], [-561.2, -1093.2], [-528.3, -1086.5], [-499.2, -1085.0], [-479.6, -1081.7], [-427.2, -1081.6], [-388.3, -1085.9], [-368.2, -1089.9], [-344.7, -1089.9], [-320.6, -1093.2], [-285.0, -1094.6]],
	# Streets by the grade schools
	"se_41st_grant": [[154.2, 419.8], [154.3, 427.0], [155.5, 490.1], [155.6, 495.8], [155.7, 499.3], [158.5, 572.8], [159.4, 612.9], [159.5, 619.7], [159.8, 642.8], [159.8, 650.7]],
	"morrison_e": [[934.0, -758.0], [938.2, -760.5], [952.4, -760.4], [964.7, -760.4], [1054.9, -760.1], [1131.0, -759.6], [1162.3, -759.4], [1202.7, -759.0]],
	"royal_ct": [[-50.9, -1995.9], [-40.0, -1996.0], [-2.5, -1996.6], [18.5, -1997.5], [39.7, -1999.0], [68.1, -2001.8], [107.3, -2005.7], [144.9, -2011.1], [209.7, -2022.9], [222.8, -2024.0], [232.2, -2024.0], [240.4, -2023.4], [254.2, -2020.9], [261.9, -2018.7], [270.8, -2015.6], [277.8, -2012.6], [285.6, -2008.5], [293.0, -2003.8], [316.4, -1984.9]],
}

## Sidewalk patrols: [street, axis (0 = x, 1 = z), from, to, offset right of travel direction, walkers, dog-walkers, joggers if any].
## Chavez's centerline runs north->south, so +offset is the WEST sidewalk; the others run west->east, so +offset is
## the SOUTH sidewalk. Ranges break at every street that carries AI traffic.
const SIDEWALK_PATROLS := [
	["chavez", 1, -1118.0, -978.0, 9.45, 2, 1],
	["chavez", 1, -940.0, -674.0, 9.45, 3, 1],
	["chavez", 1, -626.0, -184.0, 9.45, 4, 1, 1],
	["chavez", 1, -136.0, 320.0, 9.45, 8, 3, 1],
	["chavez", 1, -1118.0, -978.0, -9.45, 1, 1],
	["chavez", 1, -940.0, -674.0, -9.45, 3, 0],
	["chavez", 1, -632.0, -184.0, -9.45, 4, 1],
	["chavez", 1, -136.0, -20.0, -9.45, 3, 1],     # stops north of the Station 9 apron...
	["chavez", 1, 19.0, 320.0, -9.45, 6, 2, 1],     # ...and resumes south of it
	["chavez_south", 1, 328.0, 628.0, 9.45, 3, 1],
	["chavez_south", 1, 328.0, 628.0, -9.45, 3, 0],
	["chavez_south", 1, 674.0, 1335.0, 9.45, 3, 1],
	["chavez_south", 1, 674.0, 1335.0, -9.45, 3, 0],
	["hawthorne", 0, -560.0, -62.0, 8.49, 12, 1, 2],
	["hawthorne", 0, -560.0, -62.0, -8.49, 12, 1, 1],
	["hawthorne", 0, -14.0, 400.0, 8.49, 9, 1, 1],
	["hawthorne", 0, -14.0, 400.0, -8.49, 9, 1, 1],
	["belmont", 0, -600.0, -102.0, 8.49, 5, 1, 1],
	["belmont", 0, -600.0, -102.0, -8.49, 6, 1],
	["belmont", 0, 14.0, 400.0, 7.69, 4, 1],
	["belmont", 0, 14.0, 400.0, -7.69, 4, 0],
	["division", 0, -560.0, -72.0, 8.49, 3, 1],
	["division", 0, -560.0, -72.0, -8.49, 3, 0],
	["division", 0, 10.0, 188.0, 8.49, 1, 0],
	["division", 0, 10.0, 188.0, -8.49, 2, 1],
]

## Sidewalks by the grade schools: [street, axis, from, to, offset to the school's side, who walks there].
const SCHOOL_PATROLS := [
	["salmon_w", 0, -590.0, -420.0, 6.10, [Cast.CHILD, Cast.FAMILY, Cast.CHILD]],       # Sunnyside
	["taylor_w", 0, -600.0, -420.0, -6.10, [Cast.CHILD, Cast.STROLLER]],
	["se_41st_grant", 1, 425.0, 640.0, -6.10, [Cast.CHILD, Cast.FAMILY]],               # Richmond
	["morrison_e", 0, 940.0, 1160.0, 6.10, [Cast.CHILD]],                               # Glencoe
	["royal_ct", 0, 60.0, 290.0, -6.10, [Cast.CHILD, Cast.STROLLER]],                   # Laurelhurst
]
## Benches somebody is enjoying: [x, y, z, yaw of the sitter]. Station 9 and two on Mt. Tabor.
const SENIOR_BENCHES := [[-45.03, 48.73, -6.5, PI * 0.5], [2093.268, 126.837, 2.442, 3.9647 + PI], [2070.265, 127.230, -145.653, 5.3657 + PI]]

## Real OSM footpaths: [points, walkers, dog-walkers, joggers].
const PARK_PATROLS := [
	# Laurelhurst Park: east entrance, both lakeside trails, promenade, north path & a line across the open lawn
	[[[-88, -1129], [-89, -1124], [-88, -1116], [-86, -1109], [-80, -1099], [-76, -1092], [-80, -1087], [-93, -1089], [-108, -1090], [-130, -1088], [-132, -1072], [-132, -1056], [-134, -1052], [-142, -1043], [-150, -1034], [-156, -1027], [-160, -1017], [-161, -1008], [-161, -997], [-160, -989], [-157, -984], [-151, -981], [-149, -976]], 2, 1, 1],
	[[[-97, -1228], [-106, -1218], [-121, -1201], [-131, -1190], [-144, -1176], [-157, -1165], [-170, -1160], [-184, -1154], [-197, -1144], [-216, -1135], [-229, -1129]], 1, 1, 3],
	[[[-229.4, -1129.1], [-269.0, -1129.0], [-297.0, -1132.9], [-307.2, -1144.2], [-314.0, -1155.2], [-321.5, -1182.6], [-330.6, -1196.1], [-346.3, -1205.3], [-358.2, -1209.8], [-385.3, -1211.4], [-404.9, -1208.4], [-414.7, -1203.2], [-427.1, -1190.6], [-437.1, -1175.2], [-450.6, -1139.7], [-462.0, -1100.0]], 2, 1, 2],
	[[[-279.0, -1094.6], [-244.2, -1091.4], [-177.8, -1088.3], [-142.0, -1088.4]], 2, 1, 1],
	[[[-252.5, -1241.2], [-245.2, -1238.8], [-226.0, -1235.9], [-218.7, -1236.1], [-199.5, -1239.7], [-148.2, -1255.2], [-129.7, -1258.4], [-110.2, -1258.6], [-89.6, -1254.3]], 1, 0, 1],
	[[[-270.0, -1108.0], [-310.0, -1112.0], [-350.0, -1125.0], [-385.0, -1150.0], [-400.0, -1180.0]], 2, 1, 0],
	# Mt. Tabor Park: the real footpath loop around Reservoir 5
	[[[1918.7, -164.7], [1929.5, -170.4], [1950.9, -192.4], [1965.0, -199.3], [1978.9, -202.4], [1995.9, -201.0], [2009.1, -196.4], [2032.9, -180.2], [2067.6, -143.7], [2089.3, -105.4], [2098.8, -76.9], [2103.9, -46.5], [2102.4, -25.4], [2093.9, -5.2], [2081.0, 7.6], [2068.0, 15.1], [2051.9, 20.0], [2037.1, 21.3], [2020.7, 18.1], [2008.2, 12.2], [1993.1, -0.4], [1986.5, -10.3], [1970.9, -47.0], [1957.6, -56.1], [1947.7, -55.4]], 3, 1, 3],
]

## Real TriMet stops with riders: [street, axis, sidewalk offset, stop x, stop z, stroll from, stroll to]. The stroll
## range is where passengers who got off may wander; like the patrols it never crosses a busy street.
const BUS_STOPS := [
	["chavez", 1, -9.45, -25.5, 128.1, 60.0, 190.0],
	["chavez", 1, -9.45, -26.8, -125.4, -136.0, -24.0],
	["chavez", 1, 9.45, -40.7, 118.2, 55.0, 185.0],
	["chavez", 1, -9.45, -22.6, 299.6, 230.0, 360.0],
	["hawthorne", 0, -8.49, -68.9, -166.7, -140.0, -62.0],
	["hawthorne", 0, 8.49, -244.8, -150.3, -310.0, -180.0],
	["hawthorne", 0, 8.49, -9.7, -148.6, -14.0, 70.0],
	["belmont", 0, -8.49, -185.6, -652.5, -250.0, -120.0],
	["belmont", 0, 7.69, 8.7, -652.4, -8.0, 90.0],
]
const RIDERS_PER_STOP := 2
const RIDERS_ABOARD := 12             # passengers already on the buses, who get off as buses call at the stops
const BUS_DOOR_FRONT := 4.4           # metres ahead of the bus centre, matched to the doors on the bus model
const BUS_DOOR_REAR := 0.1
const BUS_STEP := 0.34                # low-floor entry height
const CURB_EDGE := 2.0                # curb face, metres streetward of the sidewalk centre line

## Extra cyclists: [street, axis, from, to, lane offset, riders, cruise m/s, busy arterial]
const CYCLIST_ROUTES := [
	["salmon_w", 0, -880.0, -58.0, 1.7, 2, 4.6, false],
	["salmon_e", 0, -30.0, 505.0, 1.7, 2, 4.6, false],
	["taylor_w", 0, -980.0, -60.0, 1.7, 2, 4.4, false],
	["taylor_e", 0, -32.0, 470.0, 1.7, 2, 4.4, false],
	["hawthorne", 0, -610.0, 450.0, 5.15, 4, 5.4, true],
	["belmont", 0, -600.0, 430.0, 4.90, 4, 5.3, true],
	# Chavez turns around mid-block at both ends, and stays south of Belmont: from there to SE Alder the buildings stand in the bike line.
	["chavez", 1, -600.0, 394.0, 6.75, 4, 5.6, true],
	["laurelhurst_promenade", 0, -612.0, -286.0, 0.75, 2, 3.4, false],
]

## Stray cats: [street, axis, coordinate, sidewalk offset]. Each prowls about +/- 12 m along the yard edge.
const CAT_SPOTS := [
	["chavez", 1, 62.0, -10.15], ["chavez", 1, -84.0, 10.15], ["chavez", 1, 212.0, 10.15],
	["se_40th_n", 1, -240.0, 7.35], ["se_40th_n", 1, -350.0, -7.35], ["se_40th_s", 1, -60.0, 7.35], ["se_40th_s", 1, 90.0, -7.35],
	["hawthorne", 0, -182.0, 9.05], ["hawthorne", 0, 118.0, -9.05],
	["belmont", 0, -300.0, 9.05], ["belmont", 0, 130.0, -8.25],
]
## Neighbourhood dogs off the leash, in the same form as CAT_SPOTS.
const DOG_SPOTS := [
	["chavez", 1, 96.0, 10.15], ["chavez", 1, -58.0, -10.15], ["chavez", 1, 250.0, -10.15],
	["se_40th_n", 1, -290.0, 7.35], ["se_40th_s", 1, 30.0, 7.35], ["se_40th_s", 1, 150.0, -7.35],
	["hawthorne", 0, 210.0, 9.05], ["belmont", 0, 210.0, -8.25],
]
## Stone retaining walls on the west side of SE 39th, opposite Station 9: [from z, to z].
const CAT_WALLS := [[1.3, 11.1], [-8.3, -3.3], [-14.9, -9.7]]
const CAT_WALL_X := -46.4
const CAT_WALL_TOP := 0.565

## Ground crows: [centre x, centre z, unit direction x, z, half length, half width, crows]
const CROW_FLOCKS := [
	[-112.0, -1108.0, 1.0, 0.0, 7.0, 6.0, 4], [-148.0, -1066.0, 1.0, 0.0, 7.0, 6.0, 3], [-262.0, -1112.0, 1.0, 0.0, 8.0, 6.0, 2],
	[-17.5, 11.1, 1.0, 0.0, 7.0, 0.9, 3],
	[-176.0, -150.1, 1.0, 0.0, 7.0, 0.30, 2], [-120.0, -164.9, 1.0, 0.0, 7.0, 0.30, 2], [64.0, -149.3, 1.0, 0.0, 7.0, 0.30, 2],
]
const CROW_POINTS := 9                # landing points baked per crow, so no surface lookups are needed at runtime


## Limb nodes of one articulated character. Missing limbs stay null.
class Rig:
	var vis: Node3D
	var head: Node3D
	var tail: Node3D
	var torso: Node3D
	var arm_l: Node3D
	var arm_r: Node3D
	var forearm_l: Node3D
	var forearm_r: Node3D
	var leg_l: Node3D
	var leg_r: Node3D
	var shin_l: Node3D
	var shin_r: Node3D
	var leg_l_rest: Vector3 = Vector3.ZERO
	var wheel_f: Node3D
	var wheel_r: Node3D
	var crank: Node3D
	var wing_l: Node3D
	var wing_r: Node3D
	var meshes: Array[MeshInstance3D] = []
	var tier: int = -1                        # 0 = animated + shadow, 1 = animated, 2 = drawn only, 3 = hidden


class CityNPC:
	var kind: Kind = Kind.WALKER
	var body: AnimatableBody3D
	var pivot: Node3D
	var rig: Rig
	var path: TrafficManager.LanePath
	var dodge: PackedFloat32Array           # per path point sidestep around street furniture
	var others: Array = []                  # every CityNPC sharing this sidewalk (including self)
	var s: float = 0.0
	var s_lo: float = 0.6                   # turn-around limits along the path
	var s_hi: float = 0.0
	var heading: int = 1                    # +1 / -1 along the path
	var speed: float = 1.4
	var cur_speed: float = 0.0
	var yaw: float = 0.0
	var lat: float = 0.0                    # metres right of the path line, relative to PATH direction
	var lat_target: float = 0.0
	var phase: float = 0.0
	var mood: float = 0.0                   # constant per person, desynchronises idle motion
	var step_len: float = 0.86
	var size: float = 1.0
	var paused: bool = false
	var home_yaw: float = 0.0
	var phone: bool = false
	var dog: Node3D
	var dog_rig: Rig
	var dog_size: float = 1.0
	var pet: Pet
	var still_t: float = 0.0                # how long the owner of a dog has been standing
	var curb_wait: float = 0.0              # a dog-walker's halt at the corner before turning back
	var wall_slide: bool = false            # currently held off a wall by _guard_npc()
	var wall_lean: bool = false             # currently held off a wall by the path's own limits
	var leash: MeshInstance3D
	# TriMet riders only
	var ride: Ride = Ride.NONE
	var stop: BusStop
	var slot: int = -1
	var leg: int = 0                        # waypoint within the boarding / alighting sequence
	var delay: float = 0.0
	var ahead: CityNPC                      # the rider in front of us in the boarding queue
	var bus: TrafficManager.AIVehicle
	var step_up: float = 0.0
	# V11 Eastside Portland identity & interactive state
	var npc_id: int = -1
	var npc_name: String = ""
	var persona: String = ""
	var talk_timer: float = 0.0
	var react_mode: int = 0                 # 0=normal, 1=chatting, 2=evacuating, 3=watching_scene, 4=approaching_ring
	var react_timer: float = 0.0
	var react_yaw: float = 0.0
	var evac_from: Vector3 = Vector3.ZERO
	var evac_target_dist: float = 40.0
	var wave_timer: float = 0.0
	var bubble_label: Label3D = null
	# V12 Cinematic emergency bystander state
	var bystander_act: BystanderAct = BystanderAct.NONE
	var bystander_phone: MeshInstance3D = null
	var idle_phone: MeshInstance3D = null
	var evac_is_manual: bool = false
	var cough_step_done: bool = false
	var prev_approach_d2: float = INF
	# V13-B4 Code-3 curb yielding & smooth head-tracking state
	var code3_yield: bool = false
	var code3_watch: bool = false
	var code3_look_yaw: float = 0.0
	var head_yaw_cur: float = 0.0
	var head_pitch_cur: float = 0.0
	# V15-B5 Skeleton3D, AnimationPlayer, Portland social AI, weather umbrellas & Jolt ragdoll state
	var skeleton: Skeleton3D = null
	var anim_player: AnimationPlayer = null
	var current_clip: String = ""
	var bone_idx: Dictionary = {}
	var mesh_hair_short: MeshInstance3D = null
	var mesh_hair_long: MeshInstance3D = null
	var mesh_beanie: MeshInstance3D = null
	var mesh_backpack: MeshInstance3D = null
	var mesh_smartphone: MeshInstance3D = null
	var mesh_umbrella: MeshInstance3D = null
	var mesh_glasses: MeshInstance3D = null
	var mesh_beard: MeshInstance3D = null
	var mesh_coffee: MeshInstance3D = null
	var mesh_grocery: MeshInstance3D = null
	var archetype: String = ""              # model path of the body
	var street: StreetLife = StreetLife.CASUAL
	var umbrella_raise: float = 0.0         # 0 = stowed, 1 = held overhead
	var umbrella_hold: float = 0.0          # share of the arm pose laid over clips that know nothing of umbrellas
	var carry_hold: float = 0.0             # the same for a cup or bag
	# V17 micro-life inside SKEL_LOD0_DIST
	var gaze_on: bool = false
	var gaze_pos: Vector3 = Vector3.ZERO
	var grade: float = 0.0                  # rise of the ground per metre ahead, smoothed
	var grade_goal: float = 0.0
	var crest: float = 0.0                  # ground at the feet relative to the ground under the body
	var crest_goal: float = 0.0
	var foot_reach: float = 0.0             # recent largest distance of a foot ahead of or behind the hips
	var has_umbrella: bool = false
	var social_role: SocialRole = SocialRole.ROAM
	var social_timer: float = 0.0
	var social_paused: bool = false
	var social_yaw: float = 0.0
	var chat_partner: CityNPC = null
	var chat_is_speaker: bool = false
	var siren_cover: bool = false
	var dive_timer: float = 0.0
	var dive_total: float = 1.4
	var dive_dir_xz: Vector2 = Vector2.ZERO
	var dive_start_pos: Vector3 = Vector3.ZERO
	var dive_cooldown: float = 0.0
	var injured: bool = false
	var injured_timer: float = 0.0
	var ragdoll: RagdollInstance = null
	# V15-NPC-NIGHT-PERF-FIX distance-tiered skel LOD state (past SKEL_LOD2_DIST pivot is hidden &
	# AnimationPlayer paused; this flag makes the show/hide transition idempotent once per boundary cross)
	var skel_far_hidden: bool = false
	var pose_dt: float = 0.0                # time the pose is behind, see POSE_BEHIND_DIST
	# V16 kinetic trauma
	var trauma: TraumaState = null          # set = hurt, and stepped by _step_trauma()
	var trauma_extra: bool = false          # made for a bus crash, and removed with it
	# NPC-DIVERSE-2
	var mobility: Mobility = Mobility.FOOT
	var is_child: bool = false
	var sheltered: bool = false             # children & strollers: nothing ever strikes them
	var guardian: CityNPC = null            # the grown-up a child walks with, and the other way round
	var ward: CityNPC = null
	var ward_side: float = 1.0              # sign of `lat` on which the child walks, away from the street
	var rig_scale: float = 1.0              # of the skeleton inside the model: 1 for adults, 0.68 for children
	var stature: float = 1.0                # size * rig_scale
	var tall: float = 1.0                   # the same for the height of the head, which is lower in a chair
	var dyed: String = ""                   # key of VIVID_HAIR
	var mesh_cane: MeshInstance3D = null
	var mesh_piercing: MeshInstance3D = null
	var mesh_earring: MeshInstance3D = null
	var wheels: Array[Node3D] = []          # they turn about their own X axis
	var wheel_radii := PackedFloat32Array()
	var chair_parts: Array[Node3D] = []     # a wheelchair stays behind when its rider is thrown out of it
	var chair_rests: Array[Transform3D] = []
	var chair_parked: bool = false
	var cane_hold: float = 0.0


## One injured person. See "V16 Kinetic trauma".
class TraumaState:
	var triage: String = "GREEN"            # RED, YELLOW, GREEN (START)
	var gcs: int = 15
	var mentation: Mentation = Mentation.ALERT
	var resp_rate: int = 16
	var injuries: Array = []                # as reported to the crew
	var fractures: Array = []               # bones, plus "Ribs"
	var wound: String = ""                  # bone that bleeds
	var treatment: String = ""
	var bleeding_rate: float = 0.0          # ml/min
	var delta_v: float = 0.0
	var mass: float = 0.0                   # kg of what hit them
	var mechanism: String = ""
	var age: float = 0.0
	var phase: float = 0.0
	var posture: Posture = Posture.RAGDOLL
	var goal: Posture = Posture.SUPINE      # once in place
	var treated: bool = false
	var treated_t: float = 0.0
	var calm: bool = false
	var call_t: float = 2.5
	var down_t: float = 0.0                 # since the ragdoll came to rest
	var blood: BloodPuddle = null
	var worn: Array[BoneAttachment3D] = []  # stain, dressing, splint, triage tag
	var rest_y: float = 0.0                 # pelvis height in posture rest_for
	var rest_for: int = -1
	var chest: Quaternion
	var chest_known: bool = false
	var home: Vector3 = Vector3.ZERO
	var pace: float = 1.0
	# Bus passengers only. Positions are in the bus's frame.
	var incident: BusIncident = null
	var spot: Vector3 = Vector3.ZERO        # now, until the bus has stopped
	var local: Vector3 = Vector3.ZERO       # at the end
	var local_yaw: float = 0.0
	var in_bus: bool = false
	var route := PackedVector3Array()
	var leg: int = 0
	var delay: float = 0.0
	var walk_t: float = 0.0
	var arrived: bool = false
	var aid: CityNPC = null                 # whom they kneel beside


class BusIncident:
	var bus_body: Node3D
	var has_bus: bool = false
	var walk_in: bool = false               # the aisle is real
	var half_wid: float = 1.295
	var half_len: float = 6.1
	var frame: Transform3D
	var last_origin: Vector3
	var settled: bool = false
	var still: float = 0.0
	var slid: float = 0.0
	var impact_pos: Vector3
	var striker: String = ""
	var mass: float = 0.0
	var delta_v: float = 0.0
	var line: int = 14
	var members: Array[CityNPC] = []
	var age: float = 0.0
	var call_t: float = 0.0
	var calls: int = 0


class BloodPuddle:
	var node: MeshInstance3D
	var owner: CityNPC = null               # null = free
	var serial: int = 0
	var at: Vector3
	var turn: Basis
	var full: float = 0.5                   # metres across when fully spread
	var fill_sec: float = 9.0
	var grown: float = 0.0

	func size() -> float:
		return full * lerpf(0.18, 1.0, sqrt(grown))

	func show_size() -> void:
		var s := size()
		node.transform = Transform3D(turn * Basis.from_scale(Vector3(s, 1.0, s)), at)

	func release() -> void:
		owner = null
		grown = 0.0
		node.visible = false


class RagdollInstance:
	var root: Node3D
	var npc: CityNPC = null
	var cyclist: CityCyclist = null
	var torso: RigidBody3D
	var head: RigidBody3D
	var arm_l: RigidBody3D
	var arm_r: RigidBody3D
	var leg_l: RigidBody3D
	var leg_r: RigidBody3D
	var bodies: Array[RigidBody3D] = []
	var joints: Array[Joint3D] = []
	var age: float = 0.0
	var settle_time: float = 0.0
	var frozen: bool = false
	var start_pos: Vector3 = Vector3.ZERO
	var ground_y: float = 0.0
	var scale_f: float = 1.0


class BusStop:
	var pos: Vector2
	var path: TrafficManager.LanePath
	var dodge: PackedFloat32Array
	var s0: float = 0.0
	var s_lo: float = 0.0
	var s_hi: float = 0.0
	var curb: float = 1.0                   # sign of `lat` that points at the street
	var travel: float = 1.0                 # bus travel direction along the path
	var slots: Array[CityNPC] = []
	var group: Array = []
	var bus: TrafficManager.AIVehicle


class CityCyclist:
	var body: AnimatableBody3D
	var pivot: Node3D
	var rig: Rig
	var path: TrafficManager.LanePath
	var others: Array = []
	var s: float = 0.0
	var base_speed: float = 5.0
	var cur_speed: float = 0.0
	var target: float = 0.0
	var wheel_a: float = 0.0
	var crank_a: float = 0.0
	var lean: float = 0.0
	var mood: float = 0.0
	var busy: bool = false
	var gates: PackedFloat32Array = PackedFloat32Array()   # arc lengths where an arterial U-turn begins
	var gate_wait: float = 0.0
	var gate_open: int = -1
	var clearing_intersection: bool = false # past the stop bar: no signal stops us until we are out the far side
	var clear_s: float = 0.0                # arc length of the junction being cleared
	var at_red: bool = false
	var foot_down: float = 0.0              # 0 = riding, 1 = standing with the left foot on the road
	var wall_slide: bool = false
	var npc_name: String = ""
	var injured: bool = false
	var ragdoll: RagdollInstance = null


## One species: skinned mesh, bind pose and proportions, shared by all its animals.
class PetModel:
	var is_cat: bool = false
	var mesh: ArrayMesh
	var skin: Skin
	var rest: PackedVector3Array = PackedVector3Array()    # bone origins in model space
	var front_len: float = 0.0
	var hind_len: float = 0.0
	var reach: float = 0.0                  # shoulder to hip
	var tail_dir: Vector3 = Vector3.BACK
	var tail_len: float = 0.2


class Pet:
	var root: Node3D
	var rig: Rig
	var skel: Skeleton3D
	var model: PetModel
	var size: float = 1.0
	var pos: Vector3 = Vector3.ZERO         # world position
	var yaw: float = 0.0
	var speed: float = 0.0                  # actual ground speed, drives the gait
	var mood: float = 0.0
	var act: PetAct = PetAct.MOVE
	var act_t: float = 0.0
	var threat: Vector3 = Vector3.INF
	var calm_t: float = 0.0
	var scares: int = 0
	# Posture, each 0..1
	var sit: float = 0.0
	var sniff: float = 0.0
	var groom: float = 0.0
	var alert: float = 0.0
	var crouch: float = 0.0
	var gallop: float = 0.0
	var paw: float = 0.0
	var tilt: float = 0.0
	var paw_up: bool = false
	var stalk: bool = false
	# Gait, tail, head & voice
	var phase: float = 0.0
	var duty: float = 0.6                   # share of the cycle a paw spends on the ground
	var sweep: float = 0.1                  # half the distance it travels there
	var tail_t: float = 0.0
	var look_yaw: float = 0.0
	var look_pitch: float = 0.0
	var head_yaw: float = 0.0
	var head_pitch: float = 0.0
	var bark: float = 0.0
	var next_bark: float = 0.0
	var barks: int = 0
	var wall_slide: bool = false
	# On a leash
	var placed: bool = false
	var vel: Vector2 = Vector2.ZERO
	var collar: Vector3 = Vector3.ZERO      # model space
	# Roaming
	var path: TrafficManager.LanePath
	var dodge: PackedFloat32Array
	var s: float = 0.0
	var heading: int = 1
	var pace: float = 0.4
	var go: float = 0.0


class GroundCrow:
	var root: Node3D
	var rig: Rig
	var points: PackedVector3Array = PackedVector3Array()
	var pos: Vector3 = Vector3.ZERO
	var from: Vector3 = Vector3.ZERO
	var to: Vector3 = Vector3.ZERO
	var yaw: float = 0.0
	var act: CrowDo = CrowDo.IDLE
	var t: float = 0.0
	var dur: float = 1.0
	var pitch: float = 0.0
	var spread: float = 0.0


var world_data: WorldData
var engine9_ref: Engine9Controller
var traffic_ref: TrafficManager
var npcs: Array[CityNPC] = []
var cyclists: Array[CityCyclist] = []
var cats: Array[Pet] = []
var dogs: Array[Pet] = []             # neighbourhood dogs; those on a leash are CityNPC.pet
var crows: Array[GroundCrow] = []
var bus_stops: Array[BusStop] = []
## Running totals, handy for the HUD and for tests.
var boarded_total: int = 0
var alighted_total: int = 0
## Live wall telemetry. wall_clips_prevented counts each time somebody headed for a wall and was kept out of it.
var stats: Dictionary = {"wall_clips_prevented": 0, "runtime_pushouts": 0, "waypoints_corrected": 0, "spawns_corrected": 0}

var _probe: TrafficManager.SurfaceProbe       # sidewalks & roads
var _ground: TrafficManager.SurfaceProbe      # lawns & trails
var _hero: TrafficManager.SurfaceProbe        # Station 9 site
var _obstacles: PackedVector2Array = PackedVector2Array()
var _wall_boxes: PackedFloat32Array = PackedFloat32Array()    # per building: centre x, z, half u, half v, cos & sin of its yaw
var _wall_cells: Dictionary = {}      # Vector2i -> Array of building indices
var _path_room: Dictionary = {}       # LanePath -> [lowest, highest] sideways offset per point
var _path_signals: Dictionary = {}    # LanePath -> Array of [arc length, signal index]
var _pet_models: Dictionary = {}      # model path -> PetModel
var _fire_points: PackedVector3Array = PackedVector3Array()
var _runners: PackedVector3Array = PackedVector3Array()
var _player_ref: Node3D = null
var _player_pos: Vector3 = Vector3.INF
var _player_speed: float = 0.0
var _last_bark_time: float = -10.0
var _walls: PackedVector3Array = PackedVector3Array()
var _scenes: Dictionary = {}          # model path -> PackedScene
var _mats: Dictionary = {}            # "base material id|colour" -> shared tinted material, so characters keep batching
var _citizen_models: Array[String] = []    # archetypes that are on disk and carry the 19 bones
var _citizens_loaded: bool = false
var _style_rng := RandomNumberGenerator.new()    # looks & habits, apart from _rng so that nobody's position depends on them
var _aboard: Array[CityNPC] = []
var _leash_mesh: CylinderMesh
var _phone_mesh: BoxMesh
var _bystander_phone_mesh: QuadMesh
var _bystander_phone_mat: StandardMaterial3D
var _rng := RandomNumberGenerator.new()
var _tick: int = 0
var _time: float = 0.0
var _model_i: int = 0
var _dog_i: int = 0
var _stream_patrols: Array[Dictionary] = []    # {path, dodge, group, bbox, busy}
var _stream_accum: float = 0.0
var _stream_relocated_total: int = 0
var _bubble_pool: Array[Dictionary] = []       # [{label, owner, timer, max_time}, ...]
var _active_bubbles: int = 0
var _active_emergency_pos: Vector3 = Vector3.INF
var _emergency_alert_age: float = 999.0
var _emergency_active: bool = false
var _emergency_alert_radius: float = BYSTANDER_ALERT_RADIUS
var _line_counter: int = 0
# Cached per-tick Engine 9 snapshot for zero-allocation Code-3 pedestrian awareness
var _e9_valid: bool = false
var _e9_pos: Vector3 = Vector3.ZERO
var _e9_fwd: Vector2 = Vector2(0.0, -1.0)
var _e9_right: Vector2 = Vector2(1.0, 0.0)
var _e9_speed: float = 0.0
var _e9_vel: Vector3 = Vector3.ZERO
var _e9_code3: bool = false
var _e9_siren_active: bool = false
# V15-B5 shared AnimationLibrary, weather state, procedural impact audio & Jolt ragdoll pool
var _motion_lib: AnimationLibrary = null
var _loaded_clip_names: PackedStringArray = PackedStringArray()
var _clip_speed: Dictionary = {}                 # clip -> move_speed_mps from the JSON
var _clip_strides: Dictionary = {}               # clip -> gait cycles in one loop
var _held_arms: Dictionary = {}                  # clip -> how its left arm carries a cup or a bag
var _umbrella_grips: Dictionary = {}             # archetype -> [side of the hand that holds it, direction of its pole in hand space]
var _cast_i: int = 0                             # next card of CAST_DECK
var _cast_queue: Array = []                      # dealt before it
var _umbrella_clip_side: String = ""             # the hand walk_umbrella_rain raises, "" without that clip
var _pelvis_rest: Vector3 = Vector3(0.0, 0.94, 0.0)
var _active_ragdolls: Array[RagdollInstance] = []
var _frozen_ragdolls: Array[RagdollInstance] = []
var _ragdoll_phys_mat: PhysicsMaterial = null
var _thud_wav: AudioStreamWAV = null
var _gasp_wav: AudioStreamWAV = null
var _horn_wav: AudioStreamWAV = null
var _bark_wav: AudioStreamWAV = null
var _impact_audio_pool: Array[AudioStreamPlayer3D] = []
var _audio_pool_i: int = 0
var _is_raining: bool = false
var _is_daytime: bool = true
var _weather_known: bool = false
var _weather_t: float = 999.0                    # since rain last started or stopped
var _player_on_foot: bool = false
var _last_horn_time: float = -10.0
# V16 kinetic trauma
var _incidents: Array[BusIncident] = []
var _blood: Array[BloodPuddle] = []              # fixed pool of MAX_BLOOD_DECALS
var _blood_serial: int = 0
var _trauma_rng := RandomNumberGenerator.new()
var _ground_ray: PhysicsRayQueryParameters3D
var _slot_ball: SphereShape3D
var _stain_mat: StandardMaterial3D
var _gauze_mat: StandardMaterial3D
var _strap_mat: StandardMaterial3D
var _splint_mesh: BoxMesh
var _tag_meshes: Dictionary = {}                 # triage -> QuadMesh
var _slot_offsets: Array[Vector2] = []           # places to try around a wanted one, nearest first
var _sleeves: Dictionary = {}                    # "bone|height|length|closed" -> ArrayMesh


func _enter_tree() -> void:
	add_to_group(&"living_npcs")


func setup(wd: WorldData, e9: Engine9Controller = null, traffic_mgr_ref: TrafficManager = null) -> void:
	## Public V15 alias for spawn_living_npcs().
	spawn_living_npcs(wd, e9, traffic_mgr_ref)


func spawn_living_npcs(wd: WorldData, e9: Engine9Controller = null, traffic_mgr_ref: TrafficManager = null) -> void:
	world_data = wd
	engine9_ref = e9
	traffic_ref = traffic_mgr_ref
	if traffic_ref == null:
		_find_traffic()
	_rng.seed = 39091706
	_style_rng.seed = 97214017
	ensure_motion_library()
	_init_ragdoll_resources()
	_build_trauma_resources()
	_load_citizen_scenes()
	_build_leash_mesh()
	_build_bubble_pool()
	if world_data == null:
		return
	_stream_patrols.clear()
	_path_room.clear()
	_path_signals.clear()
	_load_obstacles()
	_probe = TrafficManager.SurfaceProbe.new()
	_probe.add_glb("res://assets_v4/pbot_sidewalks_v4.glb")
	_probe.add_glb("res://assets_v4/roads_v7_seamless.glb")
	_ground = TrafficManager.SurfaceProbe.new()
	_ground.add_glb("res://assets_v4/terrain_roads_v4.glb")
	_hero = TrafficManager.SurfaceProbe.new()
	_hero.add_glb("res://assets_v4/station9_v4_pbr.glb")

	if not _citizen_models.is_empty() or _scenes.has(PED_MODEL):
		for row: Array in SIDEWALK_PATROLS:
			var center := _slice(_centerline(row[0], 1.5), row[1], row[2], row[3])
			_spawn_patrol(center, float(row[4]), row[5], row[6], row[7] if row.size() > 7 else 0, row[0] == "chavez")
		for row: Array in PARK_PATROLS:
			_spawn_patrol(TrafficManager.LanePath.smooth_centerline(row[0] as Array, 1.5), 0.0, row[1], row[2], row[3], false)
		for row: Array in SCHOOL_PATROLS:
			_cast_queue = (row[5] as Array).filter(func(c: Cast) -> bool: return _has_cast(c))
			_spawn_patrol(_slice(_centerline(row[0], 1.5), row[1], row[2], row[3]), float(row[4]), _cast_queue.size(), 0, 0, false)
			_cast_queue = []
		_build_outer_streaming_patrols()
		for row: Array in BUS_STOPS:
			_spawn_bus_stop(row)
		if not bus_stops.is_empty():
			for i in range(RIDERS_ABOARD):
				_send_aboard(_make_rider(bus_stops[i % bus_stops.size()]))
		_assign_portland_social_roles()
		if _has_cast(Cast.ELDERLY):
			for row: Array in SENIOR_BENCHES:
				spawn_skeleton_citizen_at(Vector3(row[0], row[1], row[2]), float(row[3]), "elderly_bench")
	if _scenes.has(CYCLIST_MODEL):
		for row: Array in CYCLIST_ROUTES:
			_spawn_cyclists(row)
	if _scenes.has(CAT_MODEL):
		_spawn_cats()
	if _scenes.has(DOG_MODEL):
		_spawn_yard_dogs()
	if _scenes.has(CROW_MODEL):
		for row: Array in CROW_FLOCKS:
			_spawn_crows(row)

	_probe = null
	_ground = null
	_hero = null
	_obstacles.clear()
	_walls.clear()
	_refresh_weather_state()
	for n in npcs:
		_place(n)
		_guard_npc(n)
		if n.skeleton != null:
			_update_skeleton_animation(n, 0.016)
		else:
			_pose_person(n)
		if n.pet != null:
			_step_leash_dog(n, 0.0)
	stats["spawns_corrected"] = stats["wall_clips_prevented"]
	stats["wall_clips_prevented"] = 0
	stats["runtime_pushouts"] = 0
	var c := population()
	print("  Portland mix: %s" % citizen_mix())
	print("  LivingCityNPCManager V17: %d Skeleton3D citizens (%d archetypes, %d motion clips), %d dog-walkers, %d riders at %d TriMet stops (+%d on buses), %d cyclists, %d cats, %d yard dogs, %d crows (%d building footprints solid)" % [
		c["walkers"] + c["joggers"], _citizen_models.size(), _loaded_clip_names.size(), c["dog_walkers"], c["waiting"], bus_stops.size(), c["aboard"], c["cyclists"], c["cats"], dogs.size(), c["crows"], _wall_boxes.size() / 6])


## Head count by role, e.g. {"walkers": 118, "dog_walkers": 28, ...}.
func population() -> Dictionary:
	var c := {"walkers": 0, "joggers": 0, "dog_walkers": 0, "dogs": 0, "waiting": 0, "aboard": 0, "riders_moving": 0,
		"cyclists": cyclists.size(), "cats": cats.size(), "yard_dogs": dogs.size(), "crows": crows.size()}
	for n in npcs:
		if n.dog != null:
			c["dogs"] += 1
		if n.ride == Ride.NONE:
			c[["walkers", "dog_walkers", "joggers", "waiting"][n.kind]] += 1
		elif n.ride == Ride.WAIT:
			c["waiting"] += 1
		elif n.ride == Ride.ABOARD:
			c["aboard"] += 1
		else:
			c["riders_moving"] += 1
	return c


func citizen_mix() -> Dictionary:
	## Who is out & about, by kind of person. Riders and dog-walkers included, so the numbers add up to npcs.size().
	var c := {"children": 0, "with_child": 0, "strollers": 0, "seniors": 0, "manual_chairs": 0, "power_chairs": 0, "plus_size": 0,
		"alt": 0, "joggers": 0, "others": 0, "vivid_hair": 0, "pierced": 0}
	for n in npcs:
		c["with_child"] += int(n.ward != null)
		c["vivid_hair"] += int(n.dyed != "")
		c["pierced"] += int(n.mesh_piercing != null and n.mesh_piercing.visible or n.mesh_earring != null and n.mesh_earring.visible)
		if n.kind == Kind.JOGGER:
			c["joggers"] += 1
			continue
		match n.archetype:
			CITIZEN_CHILD_MODEL: c["children"] += 1
			CITIZEN_STROLLER_MODEL: c["strollers"] += 1
			CITIZEN_ELDERLY_MODEL: c["seniors"] += 1
			CITIZEN_WHEELCHAIR_MODEL: c["manual_chairs"] += 1
			CITIZEN_POWERCHAIR_MODEL: c["power_chairs"] += 1
			CITIZEN_PLUS_MODEL: c["plus_size"] += 1
			CITIZEN_ALT_MODEL: c["alt"] += 1
			_: c["others"] += 1
	return c


func _find_traffic() -> void:
	var host := get_parent()
	if host == null:
		return
	for c in host.get_children():
		if c is TrafficManager:
			traffic_ref = c as TrafficManager
			return


# --- V15-B5 Skeleton3D Assets, Motion Library & Ragdoll Resources ---------------------------------------

func _load_glb_scene(path: String) -> PackedScene:
	## Loads an imported GLB PackedScene, with seamless GLTFDocument fallback if not yet imported in headless mode.
	if ResourceLoader.exists(path):
		var sc := load(path) as PackedScene
		if sc != null:
			return sc
	var abs_p := ProjectSettings.globalize_path(path)
	if not FileAccess.file_exists(abs_p) and not FileAccess.file_exists(path):
		return null
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_file(abs_p, state) != OK:
		return null
	var gen := doc.generate_scene(state)
	if gen == null:
		return null
	_set_owner_recursive(gen, gen)
	var packed := PackedScene.new()
	var err := packed.pack(gen)
	gen.free()
	return packed if err == OK else null


func _set_owner_recursive(node: Node, root_owner: Node) -> void:
	for c in node.get_children():
		c.owner = root_owner
		_set_owner_recursive(c, root_owner)


func _load_citizen_scenes() -> void:
	## Looks for every model once. Absent archetypes are skipped without a word.
	if _citizens_loaded:
		return
	_citizens_loaded = true
	for p in SKELETON_ARCHETYPE_MODELS:
		var body := _load_glb_scene(p)
		if body == null:
			continue
		if p != SKELETON_PED_MODEL and not _has_citizen_bones(body):
			push_warning("LivingCityNPCManager: %s lacks the 19-bone citizen skeleton and is not used." % p)
			continue
		_scenes[p] = body
		_citizen_models.append(p)
	for p: String in [PED_MODEL, DOG_MODEL, CAT_MODEL, CROW_MODEL, CYCLIST_MODEL]:
		if _scenes.has(p):
			continue
		var sc := _load_glb_scene(p)
		if sc != null:
			_scenes[p] = sc
		elif p != PED_MODEL or _citizen_models.is_empty():
			push_warning("LivingCityNPCManager: %s is missing." % p)


func _find_skeleton(root: Node) -> Skeleton3D:
	var skel := root.find_child("Skeleton3D", true, false) as Skeleton3D
	if skel == null:
		for c in root.find_children("*", "Skeleton3D", true, false):
			return c as Skeleton3D
	return skel


func _has_citizen_bones(scene: PackedScene) -> bool:
	var inst := scene.instantiate()
	var skel := _find_skeleton(inst)
	var ok := skel != null
	if ok:
		for bone in CITIZEN_BONES:
			ok = ok and skel.find_bone(bone) >= 0
	inst.free()
	return ok


func ensure_motion_library() -> AnimationLibrary:
	## Parses res://assets_v4/npc_motion_clips.json ONCE into a shared Godot AnimationLibrary with every clip in it
	## (Animation.TYPE_ROTATION_3D tracks for all 19 bones + Pelvis TYPE_POSITION_3D root motion track). Each clip has its own
	## frame rate: sparse 30 FPS keys are interpolated cubically, dense 60 FPS keys by slerp, which looks the same & costs less.
	## The result is kept in CLIP_CACHE_RES, and read back from there for as long as the JSON stays the same.
	if _motion_lib != null:
		return _motion_lib
	_motion_lib = AnimationLibrary.new()
	_loaded_clip_names = PackedStringArray()
	if not FileAccess.file_exists(MOTION_CLIPS_JSON):
		push_warning("LivingCityNPCManager: %s is missing." % MOTION_CLIPS_JSON)
		return _motion_lib
	var t0 := Time.get_ticks_usec()
	if _load_clip_cache():
		print("  NPC motion clips: %d from cache in %.0f ms" % [_loaded_clip_names.size(), (Time.get_ticks_usec() - t0) / 1000.0])
		return _motion_lib
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(MOTION_CLIPS_JSON))
	if typeof(parsed) != TYPE_DICTIONARY:
		push_warning("LivingCityNPCManager: failed to parse %s." % MOTION_CLIPS_JSON)
		return _motion_lib
	var data: Dictionary = parsed
	var skel_info: Dictionary = data.get("skeleton", {})
	var bones_list: Array = skel_info.get("bones", [])
	for bdict: Variant in bones_list:
		if bdict is Dictionary and str((bdict as Dictionary).get("name", "")) == "Pelvis":
			var rp: Array = (bdict as Dictionary).get("rest_pos", [0.0, 0.94, 0.0])
			if rp.size() >= 3:
				_pelvis_rest = Vector3(float(rp[0]), float(rp[1]), float(rp[2]))
			break

	var clips: Dictionary = data.get("clips", {})
	for clip_name_v: Variant in clips.keys():
		var clip_name := str(clip_name_v)
		var clip: Dictionary = clips[clip_name]
		var fps := maxf(float(clip.get("fps", data.get("fps", 30.0))), 1.0)
		var is_loop := bool(clip.get("loop", clip_name != "dive_dodge"))
		var root_pos_arr: Array = clip.get("root_pos", [])
		var num_frames := int(clip.get("num_frames", root_pos_arr.size()))
		var dur := float(clip.get("duration_s", float(num_frames) / fps))
		if dur <= 0.0:
			dur = maxf(float(num_frames) / fps, 0.1)
		if num_frames > 2 and absf(float(num_frames) / dur - fps) > fps * 0.12:
			fps = float(num_frames) / dur        # the stated rate does not fit the frames: trust the duration
		var native := float(clip.get("move_speed_mps", 0.0))
		if native > 0.1:
			_clip_speed[clip_name] = native
		_clip_strides[clip_name] = maxi(int((clip.get("stats", {}) as Dictionary).get("strides_per_loop", clip.get("strides", 1))), 1)

		var anim := Animation.new()
		anim.length = dur
		anim.step = 1.0 / fps
		anim.loop_mode = Animation.LOOP_LINEAR if is_loop else Animation.LOOP_NONE
		# In a loop, a frame that falls on the end is the first one again.
		var last_key := dur - 0.5 / fps if is_loop else INF

		# Pelvis vertical/sway root motion track (TYPE_POSITION_3D relative to Skeleton3D root "."). Cubic across the seam:
		# loop_wrap interpolates from the last key to the first, so no closing key is needed.
		if not root_pos_arr.is_empty():
			var tr_pos := anim.add_track(Animation.TYPE_POSITION_3D)
			anim.track_set_path(tr_pos, NodePath(".:Pelvis"))
			anim.track_set_interpolation_type(tr_pos, Animation.INTERPOLATION_CUBIC)
			anim.track_set_interpolation_loop_wrap(tr_pos, is_loop)
			for f in range(root_pos_arr.size()):
				if float(f) / fps > last_key:
					break
				var p: Array = root_pos_arr[f]
				var pos := _pelvis_rest + Vector3(float(p[0]), float(p[1]), float(p[2]))
				anim.position_track_insert_key(tr_pos, float(f) / fps, pos)

		# All 19 bone rotation tracks
		var smooth := fps < 45.0
		var bones_dict: Dictionary = clip.get("bones", {})
		for bname_v: Variant in bones_dict.keys():
			var bname := str(bname_v)
			var q_arr: Array = bones_dict[bname]
			if q_arr.is_empty():
				continue
			var tr_rot := anim.add_track(Animation.TYPE_ROTATION_3D)
			anim.track_set_path(tr_rot, NodePath(".:" + bname))
			anim.track_set_interpolation_type(tr_rot, Animation.INTERPOLATION_CUBIC if smooth else Animation.INTERPOLATION_LINEAR)
			anim.track_set_interpolation_loop_wrap(tr_rot, is_loop)
			var last_q := Quaternion.IDENTITY
			for f in range(q_arr.size()):
				if float(f) / fps > last_key:
					break
				var qa: Array = q_arr[f]
				var q := Quaternion(float(qa[0]), float(qa[1]), float(qa[2]), float(qa[3])).normalized()
				if f > 0 and q.dot(last_q) < 0.0:
					q = -q
				last_q = q
				anim.rotation_track_insert_key(tr_rot, float(f) / fps, q)
		# A bone the clip leaves out goes to rest, or the head look & umbrella laid over it would add up tick by tick.
		for bone in CITIZEN_BONES:
			if not bones_dict.has(bone) or (bones_dict[bone] as Array).is_empty():
				var tr_rest := anim.add_track(Animation.TYPE_ROTATION_3D)
				anim.track_set_path(tr_rest, NodePath(".:" + bone))
				anim.rotation_track_insert_key(tr_rest, 0.0, Quaternion.IDENTITY)

		_motion_lib.add_animation(clip_name, anim)
		_loaded_clip_names.append(clip_name)
	# What a cup or bag looks like in the hand of somebody who stands still, and which arm is up under the umbrella.
	for carry: String in ["walk_coffee", "walk_groceries"]:
		var pose := _clip_pose(carry, 0.0)
		for bone: String in pose.keys():
			if not bone in ["Shoulder_L", "UpperArm_L", "Forearm_L", "Hand_L"]:
				pose.erase(bone)
		_held_arms[carry] = pose
	var cane := {}
	if _motion_lib.has_animation("walk_elderly_cane"):
		var resting := _clip_pose("walk_elderly_cane", _motion_lib.get_animation("walk_elderly_cane").length * CANE_REST_AT)
		for bone: String in ["Shoulder_R", "UpperArm_R", "Forearm_R", "Hand_R"]:
			if resting.has(bone):
				cane[bone] = resting[bone]
	_held_arms["cane"] = cane
	var rain := _clip_pose("walk_umbrella_rain", 0.0)
	if rain.has("Forearm_L") and rain.has("Forearm_R"):
		_umbrella_clip_side = "_L" if (rain["Forearm_L"] as Quaternion).get_angle() > (rain["Forearm_R"] as Quaternion).get_angle() else "_R"
	print("  NPC motion clips: %d baked from JSON in %.0f ms" % [_loaded_clip_names.size(), (Time.get_ticks_usec() - t0) / 1000.0])
	_save_clip_cache()
	return _motion_lib


func _load_clip_cache() -> bool:
	## Fills everything ensure_motion_library() makes of the JSON from the cache. False, with nothing touched, when there is no
	## cache, or it belongs to another JSON, engine or version of the baking code.
	if not FileAccess.file_exists(CLIP_CACHE_META) or not FileAccess.file_exists(CLIP_CACHE_RES):
		return false
	var f := FileAccess.open(CLIP_CACHE_META, FileAccess.READ)
	if f == null or f.get_length() < 8:
		return false
	var stored: Variant = f.get_var()
	f.close()
	if not stored is Dictionary:
		return false
	var meta: Dictionary = stored
	if int(meta.get("format", -1)) != CLIP_CACHE_FORMAT or str(meta.get("engine", "")) != str(Engine.get_version_info()["string"]):
		return false
	if int(meta.get("json_size", -1)) != _file_size(MOTION_CLIPS_JSON) or int(meta.get("res_size", -1)) != _file_size(CLIP_CACHE_RES):
		return false
	# Inside an exported game files have no time (0), and a fresh checkout changes it: then the contents decide.
	var mtime := int(FileAccess.get_modified_time(MOTION_CLIPS_JSON))
	if (mtime == 0 or mtime != int(meta.get("json_mtime", 0))) and str(meta.get("json_md5", "")) != FileAccess.get_md5(MOTION_CLIPS_JSON):
		return false
	for key: String in ["clip_speed", "clip_strides", "held_arms"]:
		if not meta.get(key) is Dictionary:
			return false
	if not meta.get("clip_names") is PackedStringArray or not meta.get("pelvis_rest") is Vector3:
		return false
	var names: PackedStringArray = meta["clip_names"]
	var lib := ResourceLoader.load(CLIP_CACHE_RES, "AnimationLibrary", ResourceLoader.CACHE_MODE_IGNORE) as AnimationLibrary
	if lib == null or names.is_empty() or lib.get_animation_list().size() != names.size():
		return false
	for clip_name in names:
		if not lib.has_animation(clip_name) or lib.get_animation(clip_name).get_track_count() < CITIZEN_BONES.size():
			return false
	_motion_lib = lib
	_loaded_clip_names = names
	_clip_speed = meta["clip_speed"]
	_clip_strides = meta["clip_strides"]
	_held_arms = meta["held_arms"]
	_umbrella_clip_side = str(meta.get("umbrella_clip_side", ""))
	_pelvis_rest = meta["pelvis_rest"]
	return true


func _save_clip_cache() -> void:
	## The meta file goes first and comes back last, so one that exists always has a complete library beside it. Without a
	## writable user:// the JSON is simply baked again next time.
	if _loaded_clip_names.is_empty():
		return
	if FileAccess.file_exists(CLIP_CACHE_META):
		DirAccess.remove_absolute(CLIP_CACHE_META)
	if ResourceSaver.save(_motion_lib, CLIP_CACHE_RES) != OK:
		return
	var f := FileAccess.open(CLIP_CACHE_META, FileAccess.WRITE)
	if f == null:
		return
	f.store_var({
		"format": CLIP_CACHE_FORMAT,
		"engine": str(Engine.get_version_info()["string"]),
		"json_size": _file_size(MOTION_CLIPS_JSON),
		"json_mtime": int(FileAccess.get_modified_time(MOTION_CLIPS_JSON)),
		"json_md5": FileAccess.get_md5(MOTION_CLIPS_JSON),
		"res_size": _file_size(CLIP_CACHE_RES),
		"clip_names": _loaded_clip_names,
		"clip_speed": _clip_speed,
		"clip_strides": _clip_strides,
		"held_arms": _held_arms,
		"umbrella_clip_side": _umbrella_clip_side,
		"pelvis_rest": _pelvis_rest,
	})
	f.close()


func _file_size(path: String) -> int:
	var f := FileAccess.open(path, FileAccess.READ)
	return int(f.get_length()) if f != null else -1


func _pick_clip(preferred: String, fallback: String) -> String:
	## `preferred` if it is loaded, else `fallback`.
	return preferred if _motion_lib != null and _motion_lib.has_animation(preferred) else fallback


func _clip_pose(clip_name: String, time: float) -> Dictionary:
	## Bone -> rotation of a clip at `time`, without playing it. {} when the clip is not loaded.
	var pose := {}
	if _motion_lib == null or not _motion_lib.has_animation(clip_name):
		return pose
	var anim := _motion_lib.get_animation(clip_name)
	var at := fposmod(time, anim.length)
	for ti in range(anim.get_track_count()):
		if anim.track_get_type(ti) == Animation.TYPE_ROTATION_3D:
			pose[String(anim.track_get_path(ti).get_concatenated_subnames())] = anim.rotation_track_interpolate(ti, at)
	return pose


func get_motion_library() -> AnimationLibrary:
	return ensure_motion_library()


func get_loaded_clip_names() -> PackedStringArray:
	ensure_motion_library()
	return _loaded_clip_names


func verify_skeleton_clip_bindings(skel: Skeleton3D = null) -> Dictionary:
	## Verifies every track across all loaded AnimationLibrary clips resolves 1:1 to an existing bone on Skeleton3D.
	var lib := ensure_motion_library()
	var target_skel := skel
	if target_skel == null:
		for n in npcs:
			if n.skeleton != null:
				target_skel = n.skeleton
				break
	var missing: Array[String] = []
	var tracks_checked := 0
	var clip_list := lib.get_animation_list()
	if target_skel != null:
		for cname: StringName in clip_list:
			var anim := lib.get_animation(cname)
			for ti in range(anim.get_track_count()):
				var path := anim.track_get_path(ti)
				var bname := path.get_concatenated_subnames()
				tracks_checked += 1
				if target_skel.find_bone(bname) < 0:
					missing.append("%s:%s" % [str(cname), bname])
	return {
		"clips": clip_list.size(),
		"tracks_checked": tracks_checked,
		"missing_bones": missing,
		"skeleton_bones": target_skel.get_bone_count() if target_skel != null else 0,
	}


func _init_ragdoll_resources() -> void:
	if _ragdoll_phys_mat == null:
		_ragdoll_phys_mat = PhysicsMaterial.new()
		_ragdoll_phys_mat.friction = 0.76
		_ragdoll_phys_mat.bounce = 0.14
	if _thud_wav == null:
		_thud_wav = _make_procedural_wav(0.28, 0)
		_gasp_wav = _make_procedural_wav(0.26, 1)
		_horn_wav = _make_procedural_wav(0.32, 2)
	if _bark_wav == null:
		_bark_wav = _make_procedural_wav(0.20, 3)
	if _impact_audio_pool.is_empty():
		for i in range(3):
			var ap := AudioStreamPlayer3D.new()
			ap.name = "NPCImpactAudio_%d" % i
			ap.unit_size = 8.0
			ap.max_distance = 55.0
			ap.volume_db = -3.0
			add_child(ap)
			_impact_audio_pool.append(ap)


func _make_procedural_wav(dur_s: float, kind: int) -> AudioStreamWAV:
	## Zero-dependency procedural PCM WAV (kind 0 = body/hood impact thud, 1 = startled vocal gasp, 2 = car horn, 3 = dog bark).
	const RATE := 22050
	var n_samples := int(dur_s * float(RATE))
	var pcm := PackedByteArray()
	pcm.resize(n_samples * 2)
	var seed_v := 917 + kind * 313
	for i in range(n_samples):
		var t := float(i) / float(RATE)
		var u := t / maxf(dur_s, 0.01)
		seed_v = (seed_v * 1103515245 + 12345) & 0x7fffffff
		var white := (float(seed_v & 0xffff) / 32768.0) - 1.0
		var s := 0.0
		if kind == 0:
			# Soft visceral hood/asphalt impact thud (60..135 Hz falling pitch + muffled cloth scuff)
			var env := exp(-t * 14.0) * smoothstep(0.0, 0.006, t)
			var f := lerpf(130.0, 48.0, minf(u * 1.8, 1.0))
			s = (sin(TAU * f * t) * 0.72 + sin(TAU * f * 1.9 * t) * 0.18 + white * 0.22 * exp(-t * 24.0)) * env
		elif kind == 1:
			# Short startled human gasp/shock formant burst
			var env := sin(minf(u, 1.0) * PI) * exp(-t * 6.5)
			var f0 := lerpf(320.0, 490.0, u)
			s = (sin(TAU * f0 * t) * 0.45 + sin(TAU * f0 * 2.15 * t) * 0.25 + white * 0.28) * env * 0.75
		elif kind == 3:
			# Single gruff bark: a sharp falling growl
			var env := smoothstep(0.0, 0.012, t) * exp(-t * 17.0)
			var f0 := lerpf(430.0, 210.0, minf(u * 1.5, 1.0))
			s = (sin(TAU * f0 * t) * 0.55 + sin(TAU * f0 * 2.02 * t) * 0.35 + sin(TAU * f0 * 3.1 * t) * 0.18 + white * 0.20) * env
		else:
			# Dual-tone Portland commuter car horn (400 Hz + 500 Hz)
			var env := smoothstep(0.0, 0.02, t) * (1.0 - smoothstep(dur_s - 0.04, dur_s, t))
			s = (sin(TAU * 400.0 * t) * 0.45 + sin(TAU * 500.0 * t) * 0.42 + sin(TAU * 800.0 * t) * 0.12) * env * 0.65
		var v16 := clampi(int(round(s * 28000.0)), -32767, 32767)
		pcm[i * 2] = v16 & 0xff
		pcm[i * 2 + 1] = (v16 >> 8) & 0xff
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = RATE
	wav.stereo = false
	wav.data = pcm
	return wav


func _play_impact_sound(pos: Vector3, wav: AudioStreamWAV, db_off: float = 0.0) -> void:
	if wav == null or _impact_audio_pool.is_empty() or not is_inside_tree():
		return
	if DisplayServer.get_name() == "headless":
		return
	var ap := _impact_audio_pool[_audio_pool_i % _impact_audio_pool.size()]
	_audio_pool_i += 1
	if not is_instance_valid(ap):
		return
	ap.global_position = pos
	ap.stream = wav
	ap.volume_db = -3.0 + db_off
	ap.play()


# --- Assets -----------------------------------------------------------------------------------------------------

func _build_leash_mesh() -> void:
	_leash_mesh = CylinderMesh.new()
	_leash_mesh.top_radius = 0.007
	_leash_mesh.bottom_radius = 0.007
	_leash_mesh.height = 1.0
	_leash_mesh.radial_segments = 5
	_leash_mesh.rings = 1
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.05, 0.045, 0.05)
	mat.roughness = 0.8
	_leash_mesh.material = mat
	_phone_mesh = BoxMesh.new()
	_phone_mesh.size = Vector3(0.074, 0.150, 0.009)
	_phone_mesh.material = mat
	_build_bystander_phone_asset()


func _build_bystander_phone_asset() -> void:
	## 1 tiny emissive smartphone viewfinder quad shared by filming bystanders (0 lights, 0 shadows!)
	var img := Image.create(24, 44, false, Image.FORMAT_RGBA8)
	img.fill(Color(0.04, 0.05, 0.07, 1.0))  # Dark phone bezel
	for y in range(3, 41):
		for x in range(2, 22):
			# Cool glowing smartphone camera preview with faint warm fire-glow reflection
			var v := float(y - 3) / 38.0
			var c := Color(lerpf(0.62, 0.92, v), lerpf(0.76, 0.94, v), lerpf(0.95, 0.88, v), 1.0)
			img.set_pixel(x, y, c)
	# Glowing red REC indicator dot in upper corner of viewfinder
	for y in range(5, 9):
		for x in range(4, 8):
			img.set_pixel(x, y, Color(1.0, 0.14, 0.10, 1.0))
	# Bottom shutter button bar
	for y in range(35, 39):
		for x in range(10, 14):
			img.set_pixel(x, y, Color(1.0, 0.98, 0.95, 1.0))
	var tex := ImageTexture.create_from_image(img)

	_bystander_phone_mat = StandardMaterial3D.new()
	_bystander_phone_mat.albedo_texture = tex
	_bystander_phone_mat.emission_enabled = true
	_bystander_phone_mat.emission_texture = tex
	_bystander_phone_mat.emission = Color(1.0, 1.0, 1.0)
	_bystander_phone_mat.emission_energy_multiplier = 2.35
	_bystander_phone_mat.roughness = 0.22
	_bystander_phone_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	_bystander_phone_mesh = QuadMesh.new()
	_bystander_phone_mesh.size = Vector2(0.076, 0.148)
	_bystander_phone_mesh.material = _bystander_phone_mat


func _ensure_bystander_phone(n: CityNPC) -> void:
	if n.bystander_phone != null and is_instance_valid(n.bystander_phone):
		return
	var hand_limb := n.rig.forearm_l if (n.dog != null and n.rig.forearm_l != null) else n.rig.forearm_r
	if hand_limb == null or _bystander_phone_mesh == null:
		return
	var quad := MeshInstance3D.new()
	quad.name = "BystanderPhoneGlow"
	quad.mesh = _bystander_phone_mesh
	quad.position = Vector3(0.012 if n.dog != null else -0.012, -0.305, -0.055)
	quad.rotation = Vector3(-0.22, 0.0, 0.0)
	quad.visibility_range_end = 65.0
	quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	quad.visible = false
	hand_limb.add_child(quad)
	n.bystander_phone = quad


func _set_bystander_phone_visible(n: CityNPC, show_phone: bool) -> void:
	if n.mesh_smartphone != null and is_instance_valid(n.mesh_smartphone):
		n.mesh_smartphone.visible = show_phone or n.current_clip in ["walk_phone", "film_emergency", "idle_phone_check"]
		return
	if show_phone:
		_ensure_bystander_phone(n)
	if n.bystander_phone != null and is_instance_valid(n.bystander_phone):
		n.bystander_phone.visible = show_phone
	if n.idle_phone != null and is_instance_valid(n.idle_phone):
		n.idle_phone.visible = not show_phone


func _make_skeleton_rig(tints: Dictionary, model: String) -> Rig:
	## Instantiate a citizen archetype, apply shared tinted PBR overrides, and configure smooth 135 m LOD fade.
	var r := Rig.new()
	r.vis = (_scenes[model] as PackedScene).instantiate() as Node3D
	_collect_meshes(r.vis, r.meshes)
	for mi in r.meshes:
		mi.visibility_range_end = SKEL_CULL_DIST
		mi.visibility_range_end_margin = 12.0
		mi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		for i in range(mi.mesh.get_surface_count()):
			var base := mi.mesh.surface_get_material(i) as StandardMaterial3D
			if base == null:
				continue
			var slot := base.resource_name.get_slice(".", 0)
			if tints.has(slot) or FINISHED_SLOTS.has(slot):
				mi.set_surface_override_material(i, _citizen_material(base, slot, tints.get(slot)))
	return r


func _make_rig(model: String, tints: Dictionary, drop: Array = []) -> Rig:
	## Instantiate a model, remove the optional parts in `drop`, tint it, and look its limbs up by name.
	var r := Rig.new()
	r.vis = (_scenes[model] as PackedScene).instantiate() as Node3D
	for nm: String in drop:
		var extra := r.vis.find_child(nm, true, false)
		if extra != null:
			extra.get_parent().remove_child(extra)
			extra.free()
	r.head = _limb(r, "Head")
	r.tail = _limb(r, "Tail")
	r.torso = _limb(r, "Body")
	r.arm_l = _limb(r, "Arm_L")
	r.arm_r = _limb(r, "Arm_R")
	r.forearm_l = _limb(r, "Forearm_L")
	r.forearm_r = _limb(r, "Forearm_R")
	r.leg_l = _limb(r, "Leg_L")
	r.leg_r = _limb(r, "Leg_R")
	r.shin_l = _limb(r, "Shin_L")
	r.shin_r = _limb(r, "Shin_R")
	r.wheel_f = _limb(r, "Wheel_F")
	r.wheel_r = _limb(r, "Wheel_R")
	r.crank = _limb(r, "Crank_Pedals")
	r.wing_l = _limb(r, "Wing_L")
	r.wing_r = _limb(r, "Wing_R")
	if r.leg_l != null:
		r.leg_l_rest = r.leg_l.position
	_collect_meshes(r.vis, r.meshes)
	for mi in r.meshes:
		mi.visibility_range_end = CULL_DIST
		mi.visibility_range_end_margin = 14.0
		mi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		for i in range(mi.mesh.get_surface_count()):
			var base := mi.mesh.surface_get_material(i) as StandardMaterial3D
			if base != null and tints.has(base.resource_name):
				mi.set_surface_override_material(i, _tinted(base, tints[base.resource_name]))
	return r


func _limb(r: Rig, nm: String) -> Node3D:
	return r.vis.find_child(nm, true, false) as Node3D


func _collect_meshes(n: Node, out: Array[MeshInstance3D]) -> void:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		out.append(n as MeshInstance3D)
	for c in n.get_children():
		_collect_meshes(c, out)


func _tinted(base: StandardMaterial3D, col: Color) -> StandardMaterial3D:
	var key := "%d|%s" % [base.get_instance_id(), col.to_html(false)]      # not by name: every model has its own "Jacket"
	if not _mats.has(key):
		var m := base.duplicate() as StandardMaterial3D
		m.albedo_color = col
		_mats[key] = m
	return _mats[key]


func _citizen_material(base: StandardMaterial3D, slot: String, tint: Variant) -> StandardMaterial3D:
	## Shared material of one slot of one archetype: tinted, then finished as skin, wet eye, hair or lens.
	var key := "%d|%s|%s" % [base.get_instance_id(), slot, (tint as Color).to_html(true) if tint is Color else "-"]
	if _mats.has(key):
		return _mats[key]
	var m := base.duplicate() as StandardMaterial3D
	if tint is Color:
		m.albedo_color = tint
	match slot:
		"Skin":
			# Avoid subsurf_scatter_skin_mode Metal 4.0 first-frame uber-shader compile stalls on 149 crowds
			m.subsurf_scatter_enabled = false
			m.metallic = 0.0
			if m.roughness_texture == null:
				m.roughness = 0.48
		"Eye", "Eye_Cornea", "EyeCornea":
			m.clearcoat_enabled = true
			m.clearcoat = 1.0
			m.clearcoat_roughness = 0.04
			m.roughness = 0.06
			m.metallic = 0.0
			m.metallic_specular = 0.85
		"Hair":
			m.roughness = 0.56
			m.metallic_specular = 0.28
		"GlassLens":
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			m.clearcoat_enabled = true
			m.clearcoat = 1.0
			m.clearcoat_roughness = 0.02
			m.roughness = 0.04
			m.metallic = 0.0
			m.metallic_specular = 0.75
		"PiercingMetal":
			# Polished titanium or gold, whatever the GLB painted on it
			m.albedo_texture = null
			m.metallic_texture = null
			m.roughness_texture = null
			m.metallic = 0.96
			m.metallic_specular = 0.9
			m.roughness = 0.14
	_mats[key] = m
	return m


func _set_tier(r: Rig, root: Node3D, d2: float, is_skel: bool = false) -> int:
	## Detail level from squared camera distance, with a few metres of hysteresis at each boundary.
	var dists: Array = SKEL_TIER_DISTS if is_skel else TIER_DISTS
	var t := 3
	for i in range(3):
		var slack := 4.0 if r.tier <= i and r.tier >= 0 else 0.0
		var lim: float = float(dists[i]) + slack
		if d2 < lim * lim:
			t = i
			break
	if t != r.tier:
		if (t == 0) != (r.tier == 0):
			for mi in r.meshes:
				mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if t == 0 else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		root.visible = t < 3
		r.tier = t
	return t


## V15-NPC-NIGHT-PERF-FIX hide pivot + stop AnimationPlayer past SKEL_LOD2_DIST (92 m), and cleanly
## restore them when the citizen crosses back inside. Ragdolled NPCs return early elsewhere, so their
## physics sync in _step_ragdolls() is never throttled here. Idempotent via the skel_far_hidden flag:
## no per-frame property write once the state is stable.
func _apply_skel_lod_visibility(n: CityNPC, d2_eye: float) -> void:
	var hide_far := d2_eye > SKEL_LOD2_DIST * SKEL_LOD2_DIST
	if hide_far:
		if not n.skel_far_hidden:
			n.skel_far_hidden = true
			if n.pivot != null:
				n.pivot.visible = false
			if n.anim_player != null and n.anim_player.is_playing():
				n.anim_player.stop()
				n.current_clip = ""
		if n.dog != null and n.dog.visible:
			n.dog.visible = false      # its mind is asleep too: never leave a motionless dog standing there
			n.leash.visible = false
	elif n.skel_far_hidden:
		n.skel_far_hidden = false
		if n.dog != null:
			n.dog.visible = true
			n.pet.placed = false
		if n.pivot != null and n.body != null and n.body.visible:
			n.pivot.visible = true


func _load_obstacles() -> void:
	## Trunks, poles, hydrants, signs & bike racks that stand on or near the sidewalk lines.
	if not FileAccess.file_exists(INSTANCES_JSON):
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(INSTANCES_JSON))
	if typeof(parsed) != TYPE_DICTIONARY:
		return
	var data: Dictionary = parsed
	for key: String in ["conifers", "broadleaves", "streetlights", "hydrants_3d", "signs_stop", "signs_speed20",
			"signs_pedbike", "signs_streetname", "bike_racks", "trimet_poles", "signal_gantries", "power_poles"]:
		for e: Variant in (data.get(key, []) as Array):
			if e is Array and (e as Array).size() >= 3:
				_obstacles.append(Vector2(float(e[0]), float(e[2])))
	# Every building in the city, in the same numbers the collision streamer uses.
	_wall_boxes.clear()
	_wall_cells.clear()
	for key: String in ["building_obbs", "walkin_colliders"]:
		_index_walls(data.get(key, []) as Array)
	for e: Variant in (data.get("retaining_walls", []) as Array):
		if e is Array and (e as Array).size() >= 3 and absf(float(e[0]) - CAT_WALL_X) < 0.5:
			_walls.append(Vector3(float(e[0]), float(e[1]), float(e[2])))
	# Street furniture placed by the living-city and Mt. Tabor builders.
	for src: Array in [["res://data/living_city_props.json", ["trash_can_city", "mailbox_usps_blue", "cafe_table_umbrella"]],
			["res://data/mt_tabor_park_hero.json", ["trail_lamps", "trail_signs", "benches"]],
			["res://data/laurelhurst_park_hero.json", ["park_lamps", "boulders"]]]:
		if not FileAccess.file_exists(src[0]):
			continue
		var props: Variant = JSON.parse_string(FileAccess.get_file_as_string(src[0]))
		if typeof(props) != TYPE_DICTIONARY:
			continue
		for key: String in src[1]:
			for e: Variant in ((props as Dictionary).get(key, []) as Array):
				if e is Array and (e as Array).size() >= 3:
					_obstacles.append(Vector2(float(e[0]), float(e[2])))
	# Hand-placed hero props around Station 9 (see main.gd _populate_v5_solid_hero_props_and_npcs).
	var cx := world_data.chavez_x
	for q: Vector2 in [Vector2(cx - 9.0, -7.1), Vector2(cx - 9.0, -5.9), Vector2(cx - 8.6, -9.2), Vector2(cx - 8.4, 1.8), Vector2(cx - 8.6, 14.5), Vector2(cx + 8.8, -21.0)]:
		_obstacles.append(q)


# --- V16 building walls: 32 m spatial hash of every rotated footprint ---------------------------------------------

func _index_walls(rows: Array) -> void:
	## Same numbers as CollisionStreamer: [x, z, size u, size v, rotation.y], sizes never below 1.5 m.
	for e: Variant in rows:
		if not (e is Array) or (e as Array).size() < 5:
			continue
		var cx := float(e[0])
		var cz := float(e[1])
		var hx := maxf(1.5, float(e[2])) * 0.5
		var hz := maxf(1.5, float(e[3])) * 0.5
		var cs := cos(float(e[4]))
		var sn := sin(float(e[4]))
		var id := _wall_boxes.size() / 6
		_wall_boxes.append_array(PackedFloat32Array([cx, cz, hx, hz, cs, sn]))
		# Listed in every cell it can matter to, so that a query never looks further than its own cell.
		var ex := absf(hx * cs) + absf(hz * sn) + WALL_REACH
		var ez := absf(hx * sn) + absf(hz * cs) + WALL_REACH
		for ix in range(floori((cx - ex) / WALL_CELL), floori((cx + ex) / WALL_CELL) + 1):
			for iz in range(floori((cz - ez) / WALL_CELL), floori((cz + ez) / WALL_CELL) + 1):
				var key := Vector2i(ix, iz)
				if not _wall_cells.has(key):
					_wall_cells[key] = []
				(_wall_cells[key] as Array).append(id)


func _wall_hit(p: Vector2, pad: float) -> int:
	## Index of a building whose footprint, grown by `pad`, contains p. -1 in the open.
	var ids: Variant = _wall_cells.get(Vector2i(floori(p.x / WALL_CELL), floori(p.y / WALL_CELL)))
	if ids == null:
		return -1
	for id: int in (ids as Array):
		var k := id * 6
		var rx := p.x - _wall_boxes[k]
		var rz := p.y - _wall_boxes[k + 1]
		var cs := _wall_boxes[k + 4]
		var sn := _wall_boxes[k + 5]
		if absf(rx * cs - rz * sn) < _wall_boxes[k + 2] + pad and absf(rx * sn + rz * cs) < _wall_boxes[k + 3] + pad:
			return id
	return -1


func _push_out(p: Vector2, pad: float) -> Vector2:
	## Slide p out through the nearest wall face. Where buildings touch, take the nearest open ground instead.
	var q := p
	for _pass in range(4):
		var id := _wall_hit(q, pad - 0.002)
		if id < 0:
			return q
		var k := id * 6
		var rx := q.x - _wall_boxes[k]
		var rz := q.y - _wall_boxes[k + 1]
		var cs := _wall_boxes[k + 4]
		var sn := _wall_boxes[k + 5]
		var lx := rx * cs - rz * sn
		var lz := rx * sn + rz * cs
		var ox := _wall_boxes[k + 2] + pad
		var oz := _wall_boxes[k + 3] + pad
		if ox - absf(lx) < oz - absf(lz):
			lx = ox if lx >= 0.0 else -ox
		else:
			lz = oz if lz >= 0.0 else -oz
		q = Vector2(_wall_boxes[k] + lx * cs + lz * sn, _wall_boxes[k + 1] - lx * sn + lz * cs)
	if _wall_hit(q, pad - 0.002) < 0:
		return q
	var r := 0.5
	while r < 90.0:
		for a in range(24):
			var c := p + Vector2.from_angle(TAU * float(a) / 24.0) * r
			if _wall_hit(c, pad) < 0:
				return c
		r += 0.5
	return p


func _lane_room(p: Vector2, rt: Vector2, want: float) -> Vector2:
	## Free sideways interval around p + rt * want, +/- WALL_OPEN where nothing is near. NAN when walls close it off.
	var ids: Variant = _wall_cells.get(Vector2i(floori(p.x / WALL_CELL), floori(p.y / WALL_CELL)))
	var out := Vector2(-WALL_OPEN, WALL_OPEN)
	if ids == null:
		return out
	var cuts: Array[Vector2] = []
	for id: int in (ids as Array):
		var k := id * 6
		var rx := p.x - _wall_boxes[k]
		var rz := p.y - _wall_boxes[k + 1]
		var cs := _wall_boxes[k + 4]
		var sn := _wall_boxes[k + 5]
		var o := Vector2(rx * cs - rz * sn, rx * sn + rz * cs)
		var d := Vector2(rt.x * cs - rt.y * sn, rt.x * sn + rt.y * cs)
		var t0 := -WALL_OPEN
		var t1 := WALL_OPEN
		for ax in range(2):
			var h := _wall_boxes[k + 2 + ax] + BUILDING_MARGIN
			if absf(d[ax]) < 1e-5:
				if absf(o[ax]) >= h:
					t1 = -INF
				continue
			var a := (-h - o[ax]) / d[ax]
			var b := (h - o[ax]) / d[ax]
			t0 = maxf(t0, minf(a, b))
			t1 = minf(t1, maxf(a, b))
		if t1 > t0 and t0 < WALL_REACH and t1 > -WALL_REACH:
			cuts.append(Vector2(t0, t1))
	if cuts.is_empty():
		return out
	var at := NAN
	var tries := PackedFloat32Array([want])
	for c in cuts:
		tries.append(c.x - 0.001)
		tries.append(c.y + 0.001)
	for t in tries:
		if absf(t - want) > WALL_REACH - 0.6 or (not is_nan(at) and absf(t - want) >= absf(at - want)):
			continue
		var open := true
		for c in cuts:
			if t > c.x and t < c.y:
				open = false
				break
		if open:
			at = t
	if is_nan(at):
		return Vector2(NAN, NAN)
	for c in cuts:
		if c.y <= at:
			out.x = maxf(out.x, c.y)
		else:
			out.y = minf(out.y, c.x)
	return out


func _bake_room(path: TrafficManager.LanePath, dodge: PackedFloat32Array) -> void:
	## How far anybody on this path may drift sideways before reaching a wall. Kept per path, read on every step.
	var n := path.pts.size()
	var lo := PackedFloat32Array()
	var hi := PackedFloat32Array()
	lo.resize(n)
	hi.resize(n)
	for i in range(n):
		var want := dodge[i]
		var room := _lane_room(Vector2(path.pts[i].x, path.pts[i].z), Vector2(-path.dirs[i].y, path.dirs[i].x), want)
		if is_nan(room.x):
			room = Vector2(want, want)
		if want < room.x or want > room.y:
			stats["waypoints_corrected"] += 1
		lo[i] = room.x
		hi[i] = room.y
	var lo2 := lo.duplicate()
	var hi2 := hi.duplicate()
	for i in range(n):
		for k in range(maxi(0, i - 2), mini(n, i + 3)):
			lo2[i] = maxf(lo2[i], lo[k])
			hi2[i] = minf(hi2[i], hi[k])
		if lo2[i] > hi2[i]:
			lo2[i] = lo[i]
			hi2[i] = hi[i]
	_path_room[path] = [lo2, hi2]


func _room_at(path: TrafficManager.LanePath, s: float) -> Vector2:
	var room: Variant = _path_room.get(path)
	if room == null:
		return Vector2(-WALL_OPEN, WALL_OPEN)
	var lo: PackedFloat32Array = room[0]
	var hi: PackedFloat32Array = room[1]
	var i := path.seg_at(s)
	var j := mini(i + 1, lo.size() - 1)
	var t := path._seg_t(i, s)
	return Vector2(lerpf(lo[i], lo[j], t), lerpf(hi[i], hi[j], t))


func _guard_npc(n: CityNPC) -> void:
	## Last line of defence for everything that leaves the baked corridor: dives, bus boarding, turns and staged positions.
	var p := Vector2(n.body.position.x, n.body.position.z)
	if _wall_hit(p, BUILDING_MARGIN - 0.03) < 0:
		n.wall_slide = false
		return
	var q := _push_out(p, BUILDING_MARGIN)
	n.body.position.x = q.x
	n.body.position.z = q.y
	if n.path != null and (n.ride == Ride.NONE or n.ride == Ride.STROLL) and n.dive_timer <= 0.0:
		var d := n.path.dir_at(n.s)
		n.lat = clampf(n.lat + (q - p).dot(Vector2(-d.y, d.x)), -2.2, 2.2)
	if not n.wall_slide:
		n.wall_slide = true
		stats["wall_clips_prevented"] += 1
		stats["runtime_pushouts"] += 1


func _clear_runs(center: PackedVector2Array, shift: PackedFloat32Array) -> Array:
	## Unblocked stretches of a sidewalk: [length, first index, last index, head count].
	var runs: Array = []
	var start := -1
	for i in range(center.size() + 1):
		var clear := i < center.size() and not is_nan(shift[i])
		if clear and start < 0:
			start = i
		elif not clear and start >= 0:
			var run_len := 0.0
			for k in range(start, i - 1):
				run_len += center[k].distance_to(center[k + 1])
			runs.append([run_len, start, i - 1, 0])
			start = -1
	return runs


func get_wall_stats() -> Dictionary:
	return stats.duplicate()


# --- Paths ------------------------------------------------------------------------------------------------------

func _centerline(street: String, step: float) -> PackedVector2Array:
	if LOCAL_CENTERLINES.has(street):
		return TrafficManager.LanePath.smooth_centerline(LOCAL_CENTERLINES[street] as Array, step)
	return TrafficManager.corridor_centerline(street, step)


func _slice(center: PackedVector2Array, axis: int, from: float, to: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for p in center:
		var c := p.x if axis == 0 else p.y
		if c >= from and c <= to:
			out.append(p)
	return out


func _bake_path(center: PackedVector2Array, off: float) -> TrafficManager.LanePath:
	var lp := TrafficManager.LanePath.make_open(center, off)
	if off != 0.0:
		lp.drape(world_data, _probe, 0.005, DEM_RISE)
	else:
		_drape_on_ground(lp)
	return lp


func _ground_y(x: float, z: float) -> float:
	## Rendered surface: paving first, then the lawn (which is drawn ~0.16 m below the DEM), then the DEM itself.
	var dem := world_data.sample_height(x, z)
	var h := _probe.height(x, z, dem, -INF)
	if h == -INF:
		h = _ground.height(x, z, dem, dem)
	return h


func _drape_on_ground(lp: TrafficManager.LanePath) -> void:
	var n := lp.pts.size()
	var ys := PackedFloat32Array()
	ys.resize(n)
	for i in range(n):
		ys[i] = _ground_y(lp.pts[i].x, lp.pts[i].z) + 0.005
	for i in range(n):
		lp.pts[i].y = ys[maxi(i - 1, 0)] * 0.25 + ys[i] * 0.5 + ys[mini(i + 1, n - 1)] * 0.25


func _bake_dodge(path: TrafficManager.LanePath) -> PackedFloat32Array:
	## Sideways offset that clears each nearby obstacle by ~0.75 m, eased in and out over ~4 m.
	var n := path.pts.size()
	var out := PackedFloat32Array()
	out.resize(n)
	if n == 0:
		return out
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in path.pts:
		lo = lo.min(Vector2(p.x, p.z))
		hi = hi.max(Vector2(p.x, p.z))
	var box := Rect2(lo, hi - lo).grow(2.0)
	for o in _obstacles:
		if not box.has_point(o):
			continue
		var best := -1
		var best_d := 0.75 * 0.75
		for i in range(n):
			var d2 := Vector2(path.pts[i].x, path.pts[i].z).distance_squared_to(o)
			if d2 < best_d + 0.6:
				var side := (o - Vector2(path.pts[i].x, path.pts[i].z)).dot(Vector2(-path.dirs[i].y, path.dirs[i].x))
				if side * side < best_d and (best < 0 or d2 < Vector2(path.pts[best].x, path.pts[best].z).distance_squared_to(o)):
					best = i
		if best < 0:
			continue
		var rt := Vector2(-path.dirs[best].y, path.dirs[best].x)
		var o_side := (o - Vector2(path.pts[best].x, path.pts[best].z)).dot(rt)
		var want := o_side - 0.75 if o_side >= 0.0 else o_side + 0.75
		for i in range(maxi(0, best - 5), mini(n, best + 6)):
			var w := 1.0 - smoothstep(1.2, 5.0, absf(path.cum[i] - path.cum[best]))
			if absf(want * w) > absf(out[i]):
				out[i] = want * w
	return out


func _curb_shift(path: TrafficManager.LanePath, curb_side: float) -> PackedFloat32Array:
	## Per-point sidestep toward the curb that clears every building footprint; NAN where nothing clears it.
	var n := path.pts.size()
	var raw := PackedFloat32Array()
	raw.resize(n)
	for i in range(n):
		var p := Vector2(path.pts[i].x, path.pts[i].z)
		var rt := Vector2(-path.dirs[i].y, path.dirs[i].x) * curb_side
		raw[i] = NAN
		var sh := 0.0
		while sh <= MAX_CURB_SHIFT + 0.01:
			if _wall_hit(p + rt * sh, BUILDING_MARGIN) < 0:
				raw[i] = sh * curb_side
				break
			sh += 0.3
	# Hold the shift for ~3 m either side of a building corner, then ease it.
	var out := raw.duplicate()
	for i in range(n):
		if is_nan(raw[i]):
			continue
		for k in range(maxi(0, i - 2), mini(n, i + 3)):
			if not is_nan(raw[k]) and absf(raw[k]) > absf(out[i]):
				out[i] = raw[k]
	for _pass in range(2):
		var src := out.duplicate()
		for i in range(1, n - 1):
			if not (is_nan(src[i - 1]) or is_nan(src[i]) or is_nan(src[i + 1])):
				out[i] = src[i - 1] * 0.25 + src[i] * 0.5 + src[i + 1] * 0.25
	return out


func _clear_dodge(path: TrafficManager.LanePath, shift: PackedFloat32Array) -> PackedFloat32Array:
	## Furniture sidestep, except that a pole never pushes anyone back into a wall they are already squeezing past.
	var dodge := _bake_dodge(path)
	for i in range(dodge.size()):
		if is_nan(shift[i]):
			dodge[i] = 0.0
		elif absf(shift[i]) > 0.05:
			dodge[i] = shift[i]
	_bake_room(path, dodge)
	return dodge


# --- Spawning people --------------------------------------------------------------------------------------------

func _spawn_patrol(center: PackedVector2Array, off: float, walkers: int, dog_walkers: int, joggers: int, busy: bool) -> void:
	var total := walkers + dog_walkers + joggers
	if total == 0 or center.size() < 4:
		return
	# Split the block wherever a building closes the sidewalk completely.
	var curb_side := -signf(off) if off != 0.0 else 1.0
	var shift := _curb_shift(TrafficManager.LanePath.make_open(center, off), curb_side)
	var runs := _clear_runs(center, shift)
	if runs.is_empty():
		push_warning("LivingCityNPCManager: a sidewalk patrol is fully blocked by buildings")
		return
	runs.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	# Share the pedestrians out in proportion to stretch length.
	for _i in range(total):
		var pick: Array = runs[0]
		for r: Array in runs:
			if float(r[0]) >= MIN_PATROL_LEN and float(r[0]) / float(int(r[3]) + 1) > float(pick[0]) / float(int(pick[3]) + 1):
				pick = r
		pick[3] = int(pick[3]) + 1
	for r: Array in runs:
		var count: int = r[3]
		if count == 0:
			continue
		var dogs := mini(dog_walkers, int(ceil(float(count) * float(dog_walkers) / float(total))))
		var jogs := mini(joggers, count - dogs)
		var walks := count - dogs - jogs
		if walks > walkers:
			dogs += mini(walks - walkers, dog_walkers - dogs)
			walks = count - dogs - jogs
		total -= count
		walkers -= walks
		dog_walkers -= dogs
		joggers -= jogs
		_spawn_group(center.slice(r[1], int(r[2]) + 1), shift.slice(r[1], int(r[2]) + 1), off, walks, dogs, jogs, busy)


func _spawn_group(center: PackedVector2Array, shift: PackedFloat32Array, off: float, walkers: int, dog_walkers: int, joggers: int, busy: bool) -> void:
	var total := walkers + dog_walkers + joggers
	if center.size() < 4:
		return
	var path := _bake_path(center, off)
	var dodge := _clear_dodge(path, shift)
	var group: Array = []
	_register_stream_patrol(path, dodge, group, busy)
	var kinds: Array[Kind] = []
	for i in range(total):
		# Interleave so dog-walkers are spread out along the block.
		if dog_walkers > 0 and (i % 2 == 1 or total - i <= dog_walkers):
			kinds.append(Kind.DOG_WALKER)
			dog_walkers -= 1
		elif joggers > 0:
			kinds.append(Kind.JOGGER)
			joggers -= 1
		else:
			kinds.append(Kind.WALKER)
	for i in range(total):
		var cast: Cast = _deal_cast() if kinds[i] == Kind.WALKER else Cast.ANY
		var n := _make_npc(kinds[i], cast)
		n.path = path
		n.dodge = dodge
		n.others = group
		n.s_lo = _end_gap(n)
		n.s_hi = path.length - n.s_lo
		n.s = path.length * (float(i) + _rng.randf_range(0.25, 0.75)) / float(total)
		n.heading = 1 if (i + (1 if off > 0.0 else 0)) % 2 == 0 else -1
		if n.kind == Kind.JOGGER:
			n.speed = _rng.randf_range(2.9, 3.2)
			n.step_len = 1.20
		else:
			n.speed = _pick_pace(n, _rng.randf_range(1.25, 1.65 if not busy else 1.55))
		n.cur_speed = n.speed
		n.lat_target = _keep_right(n, false)
		n.lat = n.lat_target
		n.yaw = _travel_yaw(n)
		group.append(n)
		if cast == Cast.FAMILY and _has_cast(Cast.CHILD):
			_add_ward(n, -signf(off) if off != 0.0 else 1.0)


func _has_cast(cast: Cast) -> bool:
	return cast == Cast.ANY or cast == Cast.FAMILY or _citizen_models.has(CAST_MODELS[cast])


func _deal_cast() -> Cast:
	## Who the next walker is.
	var cast: Cast = Cast.ANY
	if not _cast_queue.is_empty():
		cast = _cast_queue.pop_front()
	else:
		cast = CAST_DECK[_cast_i % CAST_DECK.size()]
		_cast_i += 1
	return cast if _has_cast(cast) else Cast.ANY


func _end_gap(n: CityNPC) -> float:
	## How far from the end of the sidewalk they turn round. The stroller rolls 1.5 m ahead of the one who pushes it.
	return 1.9 if n.mobility == Mobility.STROLLER else 0.6


func _pick_pace(n: CityNPC, usual: float) -> float:
	## Cruising speed: `usual` for those on foot with nobody to wait for.
	if MOBILITY_PACE.has(n.mobility):
		var pace: Array = MOBILITY_PACE[n.mobility]
		return _style_rng.randf_range(pace[0], pace[1])
	if n.is_child:
		return _style_rng.randf_range(1.0, 1.2)
	return usual


func _add_ward(g: CityNPC, curb_side: float) -> void:
	## A child for this grown-up, who takes the side of the street & a child's pace.
	var kid := _make_npc(Kind.WALKER, Cast.CHILD)
	g.ward = kid
	kid.guardian = g
	kid.ward_side = -curb_side
	kid.has_umbrella = false                # somebody else holds it
	g.persona = PARENT_PERSONAS[g.npc_id % PARENT_PERSONAS.size()]
	g.speed = _style_rng.randf_range(1.0, 1.15)
	g.cur_speed = g.speed
	_bring_ward(g)


func _bring_ward(g: CityNPC) -> void:
	## Puts the child at its place beside the grown-up.
	var kid := g.ward
	if kid == null or g.path == null:
		return
	kid.path = g.path
	kid.dodge = g.dodge
	kid.s_lo = g.s_lo
	kid.s_hi = g.s_hi
	kid.heading = g.heading
	kid.s = clampf(g.s - CHILD_BEHIND * float(g.heading), 0.2, g.path.length - 0.2)
	kid.lat = g.lat + CHILD_ASIDE * kid.ward_side
	kid.lat_target = kid.lat
	kid.yaw = _travel_yaw(kid)
	kid.speed = g.speed
	kid.cur_speed = g.cur_speed
	kid.rig.tier = -1
	_place(kid)


func _register_stream_patrol(path: TrafficManager.LanePath, dodge: PackedFloat32Array, group: Array, busy: bool) -> void:
	if path == null or path.pts.size() < 4 or path.length < MIN_PATROL_LEN:
		return
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in path.pts:
		lo.x = minf(lo.x, p.x)
		lo.y = minf(lo.y, p.z)
		hi.x = maxf(hi.x, p.x)
		hi.y = maxf(hi.y, p.z)
	_stream_patrols.append({
		"path": path,
		"dodge": dodge,
		"group": group,
		"bbox": Rect2(lo, hi - lo),
		"busy": busy,
	})


func _register_clear_stretches(center: PackedVector2Array, off: float) -> void:
	## A streamed sidewalk, split wherever a building stands on it.
	var shift := _curb_shift(TrafficManager.LanePath.make_open(center, off), -signf(off))
	for r: Array in _clear_runs(center, shift):
		if float(r[0]) < MIN_PATROL_LEN:
			continue
		var path := _bake_path(center.slice(r[1], int(r[2]) + 1), off)
		_register_stream_patrol(path, _clear_dodge(path, shift.slice(r[1], int(r[2]) + 1)), [], false)


func _build_outer_streaming_patrols() -> void:
	## Pre-bakes outer FMA 09 corridor & neighborhood side-street sidewalk patrols (Stark, SE 50th, SE 30th,
	## Glisan, outer Division/Hawthorne/Belmont, plus Richmond/Sunnyside/Buckman/Mt. Tabor collectors)
	## for zero-draw-cost camera-bubble pedestrian recycling.
	for row: Array in OUTER_SIDEWALK_PATROLS:
		var center := _slice(_centerline(row[0], 2.5), row[1], row[2], row[3])
		if center.size() < 4:
			continue
		_register_clear_stretches(center, float(row[4]))

	if world_data == null:
		return
	var skip_kw := ["Powell", "Circle", "Sandy"]
	var extra_lanes: Array = []
	for lane: Dictionary in world_data.traffic_lanes:
		var nm := str(lane.get("name", ""))
		var bad := false
		for k: String in skip_kw:
			if k in nm:
				bad = true
				break
		var hw := str(lane.get("hw", ""))
		if bad or not TrafficManager.ROAD_HALF_WIDTH.has(hw):
			continue
		var pts: Array = lane.get("pts", [])
		if pts.size() < 2:
			continue
		var total := 0.0
		for i in range(pts.size() - 1):
			total += Vector2(float(pts[i][0]), float(pts[i][1])).distance_to(Vector2(float(pts[i + 1][0]), float(pts[i + 1][1])))
		if total >= 200.0:
			extra_lanes.append([total, lane])
	extra_lanes.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	var added_streets := 0
	for item: Array in extra_lanes:
		if added_streets >= 24:
			break
		var lane: Dictionary = item[1]
		var pts: Array = lane["pts"]
		var mid := Vector2(float(pts[pts.size() / 2][0]), float(pts[pts.size() / 2][1]))
		if _has_nearby_stream_patrol(mid, 38.0):
			continue
		var hw := str(lane["hw"])
		var side_off := float(TrafficManager.ROAD_HALF_WIDTH[hw]) + 1.55
		var center := TrafficManager.LanePath.smooth_centerline(pts, 3.0)
		if center.size() < 4:
			continue
		for sgn: float in [1.0, -1.0]:
			_register_clear_stretches(center, side_off * sgn)
		added_streets += 1


func _has_nearby_stream_patrol(pt: Vector2, tol: float) -> bool:
	var tol2 := tol * tol
	for sp: Dictionary in _stream_patrols:
		var box: Rect2 = sp["bbox"]
		if not box.grow(tol).has_point(pt):
			continue
		var path: TrafficManager.LanePath = sp["path"]
		for i in range(0, path.pts.size(), 4):
			if Vector2(path.pts[i].x, path.pts[i].z).distance_squared_to(pt) < tol2:
				return true
	return false


func _spawn_bus_stop(row: Array) -> void:
	var axis: int = row[1]
	var off: float = row[2]
	var lo: float = minf(row[5], row[4 if axis == 1 else 3] - 5.0)
	var hi: float = maxf(row[6], row[4 if axis == 1 else 3] + 5.0)
	var center := _slice(_centerline(row[0], 1.5), axis, lo, hi)
	if center.size() < 8:
		return
	var b := BusStop.new()
	b.pos = Vector2(row[3], row[4])
	b.curb = -signf(off)
	b.travel = signf(off)
	var shift := _curb_shift(TrafficManager.LanePath.make_open(center, off), b.curb)
	b.path = _bake_path(center, off)
	b.dodge = _clear_dodge(b.path, shift)
	var at := 0
	for i in range(b.path.pts.size()):
		if Vector2(b.path.pts[i].x, b.path.pts[i].z).distance_squared_to(b.pos) < Vector2(b.path.pts[at].x, b.path.pts[at].z).distance_squared_to(b.pos):
			at = i
	if is_nan(shift[at]):
		push_warning("LivingCityNPCManager: the sidewalk at TriMet stop %s is blocked by a building" % b.pos)
		return
	b.s0 = b.path.cum[at]
	# Strolls stay on the stretch of sidewalk around the stop that no building closes off.
	var i_lo := at
	var i_hi := at
	while i_lo > 0 and not is_nan(shift[i_lo - 1]):
		i_lo -= 1
	while i_hi < shift.size() - 1 and not is_nan(shift[i_hi + 1]):
		i_hi += 1
	b.s_lo = b.path.cum[i_lo] + 0.6
	b.s_hi = b.path.cum[i_hi] - 0.6
	b.slots.resize(RIDERS_PER_STOP + 1)
	bus_stops.append(b)
	for k in range(RIDERS_PER_STOP):
		# The bench at every other stop goes to a senior
		var n := _make_rider(b, Cast.ELDERLY if k == 0 and bus_stops.size() % 2 == 1 and _has_cast(Cast.ELDERLY) else Cast.ANY)
		_take_slot(n, k)
		_settle(n)


func _make_rider(b: BusStop, cast: Cast = Cast.ANY) -> CityNPC:
	var n := _make_npc(Kind.WAITING, cast)
	n.speed = _pick_pace(n, _rng.randf_range(1.3, 1.5))
	_join_stop(n, b)
	return n


func _join_stop(n: CityNPC, b: BusStop) -> void:
	n.stop = b
	n.path = b.path
	n.dodge = b.dodge
	n.others = b.group
	n.s_lo = b.s_lo
	n.s_hi = b.s_hi


func _make_npc(kind: Kind, cast: Cast = Cast.ANY) -> CityNPC:
	var n := CityNPC.new()
	n.kind = kind
	n.npc_id = npcs.size()
	n.npc_name = PORTLAND_NAMES[(n.npc_id * 7 + n.npc_id / 5) % PORTLAND_NAMES.size()]
	match kind:
		Kind.DOG_WALKER:
			n.persona = DOG_PERSONAS[n.npc_id % DOG_PERSONAS.size()]
		Kind.JOGGER:
			n.persona = JOGGER_PERSONAS[n.npc_id % JOGGER_PERSONAS.size()]
		Kind.WAITING:
			n.persona = "TriMet Commuter"
		_:
			n.persona = WALKER_PERSONAS[n.npc_id % WALKER_PERSONAS.size()]
	n.archetype = _pick_archetype(n, cast)
	_identify(n)
	n.phase = _rng.randf() * TAU
	n.mood = _rng.randf() * 100.0
	n.size = _rng.randf_range(0.94, 1.05)
	if n.is_child:
		n.size = _style_rng.randf_range(0.88, 1.08)       # first grade to fifth grade
	n.stature = n.size
	n.tall = n.size
	n.phone = kind == Kind.WAITING and _rng.randf() < 0.45 and n.mobility == Mobility.FOOT and not n.is_child
	n.body = _make_npc_body(n)
	n.pivot = Node3D.new()
	n.pivot.name = "Gait"
	n.body.add_child(n.pivot)
	var fit: Array = OUTFITS[_model_i % OUTFITS.size()]
	if kind == Kind.JOGGER:
		fit = JOG_KITS[_model_i % JOG_KITS.size()]
	# Independent strides through the lists, so the same jacket rarely comes with the same head.
	var hair: int = (_model_i * 7 + _model_i / 10) % 3
	var skin := (_model_i * 3 + _model_i / 5) % SKIN_TONES.size()
	var hair_tone := (_model_i * 7 + _model_i / 6) % (HAIR_TONES.size() if skin < 4 else 5 if skin < 7 else 3)
	var umb_col: Color = UMBRELLA_COLORS[(_model_i * 3 + _model_i / 8) % UMBRELLA_COLORS.size()]
	var hair_cols := _pick_hair_colors(n, hair_tone)
	var tints := {
		"Jacket": fit[0], "Pants": fit[1], "Beanie": fit[2], "Shoes": fit[3],
		"Backpack": fit[2], "Umbrella": umb_col,
		"Skin": SKIN_TONES[skin], "Hair": hair_cols[0], "HairSplit": hair_cols[1],
		"GlassLens": LENS_TINTS[_model_i % LENS_TINTS.size()],
		"ChairFrame": CHAIR_COLORS[(_model_i * 5 + 1) % CHAIR_COLORS.size()],
		"PiercingMetal": PIERCING_METALS[(_model_i * 2 + _model_i / 3) % PIERCING_METALS.size()],
	}
	if n.archetype != "":
		n.rig = _make_skeleton_rig(tints, n.archetype)
		_bind_skeleton_citizen(n, kind)
	else:
		var drop: Array = [["Beanie", "Hair_Long"], ["Beanie", "Hair_Short"], ["Hair_Short", "Hair_Long"]][hair].duplicate()
		if kind == Kind.JOGGER or _rng.randf() < 0.62:
			drop.append("Backpack")
		n.rig = _make_rig(PED_MODEL, tints, drop)
	_model_i += 1
	n.rig.vis.scale = Vector3.ONE * n.size
	n.pivot.add_child(n.rig.vis)
	if n.skeleton == null and n.phone and n.rig.forearm_r != null:
		var phone := MeshInstance3D.new()
		phone.name = "Phone"
		phone.mesh = _phone_mesh
		phone.position = Vector3(-0.012, -0.315, -0.050)
		phone.rotation.x = 0.25
		phone.visibility_range_end = 60.0
		phone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		n.rig.forearm_r.add_child(phone)
		n.idle_phone = phone
	if kind == Kind.DOG_WALKER and _scenes.has(DOG_MODEL):
		_attach_dog(n)
	add_child(n.body)
	npcs.append(n)
	return n


func _identify(n: CityNPC) -> void:
	## What follows from the body model: how they get about, who they are, and a name that suits.
	n.mobility = MODEL_MOBILITY.get(n.archetype, Mobility.FOOT)
	n.is_child = n.archetype == CITIZEN_CHILD_MODEL
	n.sheltered = n.is_child or n.mobility == Mobility.STROLLER
	if n.archetype == CITIZEN_STROLLER_MODEL and MASCULINE_NAMES.has(n.npc_name):
		n.npc_name = FEMININE_NAMES[n.npc_id % FEMININE_NAMES.size()]
	if n.kind != Kind.WALKER and n.kind != Kind.WAITING:
		return
	var personas: Array = []
	match n.archetype:
		CITIZEN_CHILD_MODEL: personas = SCHOOL_AGE_PERSONAS
		CITIZEN_STROLLER_MODEL: personas = PARENT_PERSONAS
		CITIZEN_ELDERLY_MODEL: personas = SENIOR_PERSONAS
		CITIZEN_ALT_MODEL: personas = ALT_PERSONAS
	if not personas.is_empty():
		n.persona = personas[n.npc_id % personas.size()]


func _make_npc_body(n: CityNPC) -> AnimatableBody3D:
	## Solid to the player: a cylinder as tall & wide as the person, wider for a chair, and a box for the stroller.
	var radius := 0.30
	var height := 1.75
	if n.is_child:
		radius = 0.22
		height = 1.25
	elif n.mobility == Mobility.MANUAL_CHAIR or n.mobility == Mobility.POWER_CHAIR:
		radius = 0.42
		height = 1.45
	var body := _make_body("NPC_%s_%d" % [Kind.keys()[n.kind], npcs.size()], radius, height)
	if n.mobility == Mobility.STROLLER:
		var box := BoxShape3D.new()
		box.size = Vector3(0.58, 1.0, 0.90)
		var cs := CollisionShape3D.new()
		cs.shape = box
		cs.position = Vector3(0.0, 0.5, -1.02)
		body.add_child(cs)
	return body


func _pick_hair_colors(n: CityNPC, tone: int) -> Array[Color]:
	## [hair, second colour of a split dye]. Seniors go silver, and a good part of the Eastside goes teal.
	var col: Color = HAIR_TONES[tone]
	match n.archetype:
		CITIZEN_RUNNER_MODEL:
			if _style_rng.randf() < (0.20 if n.kind == Kind.JOGGER else 0.45):
				col = HAIR_TONES[HAIR_SILVER + _model_i % 2]
		CITIZEN_ELDERLY_MODEL:
			col = SENIOR_HAIR_TONES[(_model_i + _model_i / 4) % SENIOR_HAIR_TONES.size()]
		CITIZEN_POWERCHAIR_MODEL:
			if _style_rng.randf() < 0.65:
				col = SENIOR_HAIR_TONES[(_model_i + _model_i / 4) % SENIOR_HAIR_TONES.size()]
	var share := 0.0
	if n.archetype == CITIZEN_ALT_MODEL:
		share = DYED_ALT
	elif n.archetype in [SKELETON_PED_MODEL, CITIZEN_COAT_MODEL, CITIZEN_PLUS_MODEL]:
		share = DYED_YOUNG
	var split := col
	if _style_rng.randf() < share:
		var names := VIVID_HAIR.keys()
		var at := _style_rng.randi_range(0, names.size() - 1)
		n.dyed = names[at]
		col = VIVID_HAIR[n.dyed]
		split = VIVID_HAIR[names[(at + _style_rng.randi_range(1, names.size() - 1)) % names.size()]]
	var out: Array[Color] = [col, split]
	return out


func _pick_archetype(n: CityNPC, cast: Cast = Cast.ANY) -> String:
	## Body model that suits this person, out of those on disk. "" when there is none. ANY never gives a child, a stroller, a cane
	## or a chair: whoever asks for those names them.
	if _citizen_models.is_empty():
		return ""
	if CAST_MODELS.has(cast) and _citizen_models.has(CAST_MODELS[cast]):
		return CAST_MODELS[cast]
	var feminine := FEMININE_NAMES.has(n.npc_name)
	var masculine := MASCULINE_NAMES.has(n.npc_name)
	var w := {SKELETON_PED_MODEL: 0.22, CITIZEN_COAT_MODEL: 0.20, CITIZEN_HIKER_MODEL: 0.20, CITIZEN_PUFFER_MODEL: 0.24, CITIZEN_RUNNER_MODEL: 0.14}
	if n.kind == Kind.DOG_WALKER or n.persona.contains("Hiker"):
		w = {CITIZEN_HIKER_MODEL: 0.40, CITIZEN_COAT_MODEL: 0.30, SKELETON_PED_MODEL: 0.30}
	elif n.kind == Kind.JOGGER:
		w = {CITIZEN_RUNNER_MODEL: 0.64, CITIZEN_PUFFER_MODEL: 0.36}
	elif feminine:
		w = {CITIZEN_COAT_MODEL: 0.46, CITIZEN_PUFFER_MODEL: 0.30, SKELETON_PED_MODEL: 0.24}
	elif masculine:
		w = {CITIZEN_HIKER_MODEL: 0.34, CITIZEN_PUFFER_MODEL: 0.28, SKELETON_PED_MODEL: 0.22, CITIZEN_RUNNER_MODEL: 0.16}
	if masculine:
		w.erase(CITIZEN_COAT_MODEL)
	elif feminine:
		w.erase(CITIZEN_HIKER_MODEL)
	# Walkers of these two kinds come out of CAST_DECK; everybody else may be one of them just so.
	if n.kind != Kind.WALKER:
		w[CITIZEN_PLUS_MODEL] = 0.08 if n.kind == Kind.JOGGER else 0.17
		w[CITIZEN_ALT_MODEL] = 0.08 if n.kind == Kind.JOGGER else 0.17
	var total := 0.0
	for model in _citizen_models:
		total += float(w.get(model, 0.0))
	if total <= 0.0:
		return _citizen_models[0]
	var at := _style_rng.randf() * total
	var pick := ""
	for model in _citizen_models:
		if float(w.get(model, 0.0)) <= 0.0:
			continue
		pick = model
		at -= float(w[model])
		if at <= 0.0:
			break
	return pick


func _accessory(n: CityNPC, nm: String) -> MeshInstance3D:
	## An optional part, hidden until somebody shows it. null when the archetype has no such part.
	var mi := n.rig.vis.find_child(nm, true, false) as MeshInstance3D
	if mi != null:
		mi.visible = false
	return mi


func _pick_head_style(n: CityNPC, feminine: bool) -> void:
	## Shows one hairstyle or hat and hides all others, those not in HEAD_STYLES too.
	var on_hand: Array = []
	var total := 0.0
	for mi in n.rig.meshes:
		var nm := String(mi.name)
		var hat := HATS.has(nm)
		if not hat and not nm.begins_with("Hair_"):
			continue
		mi.visible = false
		var weight := 0.10
		for row: Array in HEAD_STYLES:
			if row[0] == nm:
				weight = float(row[1 if feminine else 2])
				break
		if n.kind == Kind.JOGGER and (nm == "Cap" or nm == "Hair_Bun" or nm == "Hair_Ponytail"):
			weight *= 2.0
		if hat and n.dyed != "":
			weight *= 0.25                  # nobody pays for teal to put a beanie over it
		on_hand.append([mi, weight])
		total += weight
	var at := _style_rng.randf() * total
	for i in range(on_hand.size()):
		at -= float(on_hand[i][1])
		if at <= 0.0 or i == on_hand.size() - 1:
			(on_hand[i][0] as MeshInstance3D).visible = true
			return


func _bind_skeleton_citizen(n: CityNPC, kind: Kind) -> void:
	## Wires Skeleton3D, AnimationPlayer (manual LOD-throttled stepping), and toggleable Portland accessories.
	var skel := _find_skeleton(n.rig.vis)
	n.skeleton = skel
	n.mesh_hair_short = n.rig.vis.find_child("Hair_Short", true, false) as MeshInstance3D
	n.mesh_hair_long = n.rig.vis.find_child("Hair_Long", true, false) as MeshInstance3D
	n.mesh_beanie = n.rig.vis.find_child("Beanie", true, false) as MeshInstance3D
	n.mesh_backpack = _accessory(n, "Backpack")
	n.mesh_smartphone = _accessory(n, "Smartphone")
	n.mesh_umbrella = _accessory(n, "Umbrella")
	n.mesh_glasses = _accessory(n, "Glasses")
	n.mesh_beard = _accessory(n, "Beard")
	n.mesh_coffee = _accessory(n, "CoffeeCup")
	n.mesh_grocery = _accessory(n, "GroceryBag")
	n.mesh_cane = _accessory(n, "Cane")
	n.mesh_piercing = _accessory(n, "NosePiercing")
	n.mesh_earring = _accessory(n, "EarJewelry")
	var feminine := FEMININE_NAMES.has(n.npc_name)
	_pick_head_style(n, feminine or n.archetype == CITIZEN_COAT_MODEL or n.archetype == CITIZEN_STROLLER_MODEL)
	if n.mesh_glasses != null:
		n.mesh_glasses.visible = _style_rng.randf() < (0.65 if n.archetype == CITIZEN_ELDERLY_MODEL else 0.27)
	if n.mesh_beard != null:
		n.mesh_beard.visible = not feminine and n.archetype != CITIZEN_COAT_MODEL and not n.is_child and _style_rng.randf() < 0.36
	var pierced := 0.8 if n.archetype == CITIZEN_ALT_MODEL else 0.0 if n.is_child else 0.25
	if n.mesh_piercing != null:
		n.mesh_piercing.visible = _style_rng.randf() < pierced
	if n.mesh_earring != null:
		n.mesh_earring.visible = _style_rng.randf() < pierced
	_find_wheels(n)
	var pack := kind != Kind.JOGGER and _rng.randf() < (0.65 if n.is_child or n.mobility == Mobility.STROLLER else 0.42)
	if n.mesh_backpack != null:
		n.mesh_backpack.visible = pack
	if n.mesh_smartphone != null:
		n.mesh_smartphone.visible = n.phone
	n.has_umbrella = (kind != Kind.JOGGER and kind != Kind.DOG_WALKER and _rng.randf() < 0.65) and n.mobility == Mobility.FOOT
	if n.mobility == Mobility.CANE:
		# The left hand is free for the shopping or a coffee.
		var h := _style_rng.randf()
		n.street = StreetLife.GROCERIES if h < 0.30 else StreetLife.COFFEE if h < 0.45 else StreetLife.CASUAL

	if skel != null:
		skel.motion_scale = 1.0
		for bi in range(skel.get_bone_count()):
			n.bone_idx[skel.get_bone_name(bi)] = bi
		_measure_stature(n)
		if n.mesh_umbrella != null:
			_umbrella_grip(n)                # reads the mesh back now rather than when it starts to rain
		var ap := AnimationPlayer.new()
		ap.name = "CitizenAnimPlayer"
		skel.add_child(ap)
		ap.root_node = NodePath("..")
		ap.callback_mode_process = AnimationPlayer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
		var lib := ensure_motion_library()
		if lib != null and not lib.get_animation_list().is_empty():
			ap.add_animation_library("", lib)
		n.anim_player = ap


func _measure_stature(n: CityNPC) -> void:
	## How tall the skeleton stands inside its model. Adults differ by a few percent, which the clips put up with; a child's
	## skeleton is two thirds of theirs, and everything measured in metres has to know.
	var skel := n.skeleton
	if n.bone_idx.has("Head"):
		var up := skel.get_bone_global_rest(int(n.bone_idx["Head"])).origin.y
		var node: Node3D = skel
		while node != null and node != n.rig.vis:
			up *= node.scale.y
			node = node.get_parent() as Node3D
		var ratio := up / SKELETON_HEAD_Y
		n.rig_scale = ratio if ratio > 0.3 and ratio < 0.85 else 1.0
	if n.is_child and n.rig_scale == 1.0:
		n.size *= CHILD_SCALE               # a model made at the size of the clips
		n.rig_scale = CHILD_SCALE
		n.stature = n.size
	else:
		n.stature = n.size * n.rig_scale
	n.tall = n.stature * (SEATED_SHARE if n.mobility == Mobility.MANUAL_CHAIR or n.mobility == Mobility.POWER_CHAIR else 1.0)


func _find_wheels(n: CityNPC) -> void:
	## Stroller wheels & the big wheels of a chair, whose origin is the axle; the casters only swivel. Everything that is not part
	## of the rider's body is the chair.
	if n.mobility == Mobility.FOOT or n.mobility == Mobility.CANE:
		return
	for mi in n.rig.meshes:
		var nm := String(mi.name)
		if nm == "Wheel_L" or nm == "Wheel_R" or nm.begins_with("Stroller_Wheel_"):
			n.wheels.append(mi)
			n.wheel_radii.append(maxf(mi.mesh.get_aabb().size.y * 0.5, 0.05))
		if n.mobility != Mobility.STROLLER and mi.skin == null:
			n.chair_parts.append(mi)
			n.chair_rests.append(mi.transform)


func spawn_skeleton_citizen_at(world_pos: Vector3, yaw_rad: float = 0.0, role_name: String = "walker") -> CityNPC:
	## Public utility spawning a single high-detail Skeleton3D citizen at `world_pos` (great for tests & hero scenes).
	ensure_motion_library()
	_init_ragdoll_resources()
	_load_citizen_scenes()
	if _bubble_pool.is_empty():
		_build_bubble_pool()
	var k := Kind.WALKER
	if role_name == "jogger":
		k = Kind.JOGGER
	elif role_name in ["waiting", "bench", "elderly_bench"]:
		k = Kind.WAITING
	var n := _make_npc(k, ROLE_CASTS.get(role_name, Cast.ANY))
	n.yaw = yaw_rad
	n.home_yaw = yaw_rad
	n.speed = 3.0 if k == Kind.JOGGER else 1.35
	n.cur_speed = n.speed if role_name in ["walker", "walk_casual", "walk_phone", "walk_coffee", "walk_groceries", "walk_brisk", "walk_umbrella_rain", "jogger"] else 0.0
	if ROLE_CASTS.has(role_name) and k == Kind.WALKER:
		n.speed = _pick_pace(n, 1.3)
		n.cur_speed = n.speed
	if role_name == "walk_phone":
		n.social_role = SocialRole.WALK_PHONE
		n.speed = 1.05
		n.cur_speed = 1.05
	elif role_name == "walk_coffee" or role_name == "walk_groceries" or role_name == "walk_brisk":
		_set_street_life(n, {"walk_coffee": StreetLife.COFFEE, "walk_groceries": StreetLife.GROCERIES, "walk_brisk": StreetLife.BRISK}[role_name])
	elif role_name == "walk_umbrella_rain":
		n.has_umbrella = true
	elif role_name == "window_shop":
		n.social_role = SocialRole.WINDOW_SHOP
		n.social_paused = true
		n.social_timer = 10.0
		n.social_yaw = yaw_rad
	elif role_name in ["bench", "sit_bench", "elderly_bench"]:
		n.social_role = SocialRole.BENCH_SIT
		n.ride = Ride.WAIT
	n.body.transform = Transform3D(Basis(Vector3.UP, yaw_rad), world_pos)
	_guard_npc(n)
	if n.skeleton != null:
		_update_skeleton_animation(n, 0.016)
	return n


func _make_body(nm: String, radius: float, height: float) -> AnimatableBody3D:
	var body := AnimatableBody3D.new()
	body.name = nm
	body.sync_to_physics = false
	body.collision_layer = NPC_LAYER
	body.collision_mask = 0
	var cyl := CylinderShape3D.new()
	cyl.radius = radius
	cyl.height = height
	var cs := CollisionShape3D.new()
	cs.shape = cyl
	cs.position.y = height * 0.5
	body.add_child(cs)
	return body


func _attach_dog(n: CityNPC) -> void:
	var coat: Array = DOG_COATS[_dog_i % DOG_COATS.size()]
	_dog_i += 1
	n.dog_size = float(coat[4]) * _rng.randf_range(0.96, 1.04)
	n.pet = _make_pet(DOG_MODEL, {"FurMain": coat[0], "FurLight": coat[1], "FurDark": coat[2], "Collar": coat[3]}, n.dog_size)
	n.pet.act_t = _rng.randf_range(3.0, 14.0)
	n.dog = n.pet.root
	n.dog.name = "Dog"
	n.dog_rig = n.pet.rig
	n.body.add_child(n.dog)
	n.leash = MeshInstance3D.new()
	n.leash.name = "Leash"
	n.leash.mesh = _leash_mesh
	n.leash.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	n.leash.visibility_range_end = 90.0
	n.body.add_child(n.leash)


# --- Spawning cyclists, cats & crows ----------------------------------------------------------------------------

func _spawn_cyclists(row: Array) -> void:
	var center := _slice(_centerline(row[0], 2.0), row[1], row[2], row[3])
	if center.size() < 8:
		return
	var path := _bend_around_walls(TrafficManager.LanePath.make_loop(center, row[4]))
	path.drape(world_data, _probe, 0.01, 0.06)
	var count: int = row[5]
	var group: Array = []
	# On arterials the U-turn at each end crosses both car lanes, so riders wait there for a gap in traffic.
	var gates := PackedFloat32Array()
	if row[7]:
		gates = PackedFloat32Array([path.cum[center.size() - 1], path.cum[mini(_loop_return_end(center, row[4]), path.cum.size() - 1)]])
	for i in range(count):
		var c := CityCyclist.new()
		c.npc_name = PORTLAND_NAMES[(cyclists.size() * 11 + 3) % PORTLAND_NAMES.size()] + " (Cyclist)"
		c.body = _make_body("NPC_CYCLIST_%d" % cyclists.size(), 0.34, 1.75)
		c.pivot = Node3D.new()
		c.pivot.name = "Lean"
		c.body.add_child(c.pivot)
		var kit: Array = KITS[cyclists.size() % KITS.size()]
		c.rig = _make_rig(CYCLIST_MODEL, {"Jacket": kit[0], "Pants": kit[1], "Helmet": kit[2], "Frame": kit[3],
			"Skin": SKIN_TONES[(cyclists.size() * 2 + 1) % SKIN_TONES.size()], "Hair": HAIR_TONES[cyclists.size() % 2]})
		c.pivot.add_child(c.rig.vis)
		c.path = path
		c.others = group
		c.busy = row[7]
		c.gates = gates
		c.s = path.length * (float(i) + _rng.randf_range(0.2, 0.8)) / float(count)
		c.base_speed = float(row[6]) * _rng.randf_range(0.92, 1.10)
		c.cur_speed = c.base_speed
		c.target = c.base_speed
		c.crank_a = _rng.randf() * TAU
		c.mood = _rng.randf() * 100.0
		group.append(c)
		cyclists.append(c)
		add_child(c.body)
		_place_cyclist(c, 0.0)
		_pose_cyclist(c)


func _bend_around_walls(path: TrafficManager.LanePath) -> TrafficManager.LanePath:
	## The same closed route, eased sideways wherever a footprint reaches into it. Point indices are unchanged.
	var n := path.pts.size()
	var shift := PackedFloat32Array()
	shift.resize(n)
	var hits := 0
	for i in range(n):
		var p := Vector2(path.pts[i].x, path.pts[i].z)
		if _wall_hit(p, BUILDING_MARGIN) < 0:
			continue
		var room := _lane_room(p, Vector2(-path.dirs[i].y, path.dirs[i].x), 0.0)
		if is_nan(room.x):
			push_warning("LivingCityNPCManager: a building closes a cycle route at %s" % p)
			continue
		shift[i] = clampf(0.0, room.x + 0.05, room.y - 0.05)
		hits += 1
	if hits == 0:
		return path
	stats["waypoints_corrected"] += hits
	var flat := PackedVector2Array()
	for i in range(n):
		var best := 0.0
		for k in range(-8, 9):
			var w := shift[posmod(i + k, n)] * (1.0 - smoothstep(1.5, 8.0, absf(float(k))))
			if absf(w) > absf(best):
				best = w
		flat.append(Vector2(path.pts[i].x - path.dirs[i].y * best, path.pts[i].z + path.dirs[i].x * best))
	var out := TrafficManager.LanePath.new()
	out.closed = true
	out._finish(flat)
	return out


func _loop_return_end(center: PackedVector2Array, off: float) -> int:
	## Index of the last straight point before the second U-turn of LanePath.make_loop (out, arc, back, arc).
	var arc := maxi(5, int(ceil(PI * off / 1.2))) - 1
	return center.size() * 2 + arc - 1


func _spawn_cats() -> void:
	for z: Array in CAT_WALLS:
		# Along the top of the stone walls, following the height of each wall block.
		var line := PackedVector2Array()
		var tops := PackedFloat32Array()
		var at: float = z[0]
		while at <= float(z[1]) + 0.01:
			var best := INF
			var top := 0.0
			for w in _walls:
				if absf(w.z - at) < best:
					best = absf(w.z - at)
					top = w.y + CAT_WALL_TOP
			if best > 1.3:
				break
			line.append(Vector2(CAT_WALL_X, at))
			tops.append(top)
			at += 0.35
		if line.size() < 6:
			continue
		var lp := TrafficManager.LanePath.make_open(line, 0.0)
		for i in range(lp.pts.size()):
			lp.pts[i].y = tops[i]
		_add_cat(lp, _zeros(lp.pts.size()))
	for row: Array in CAT_SPOTS:
		var line := _roaming_line(row, 12.0)
		if not line.is_empty():
			_add_cat(line[0], line[1])


func _zeros(n: int) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	out.resize(n)
	return out


func _spawn_yard_dogs() -> void:
	for row: Array in DOG_SPOTS:
		var line := _roaming_line(row, 14.0)
		if line.is_empty():
			continue
		var coat: Array = DOG_COATS[(dogs.size() * 3 + 1) % DOG_COATS.size()]
		var p := _make_pet(DOG_MODEL, {"FurMain": coat[0], "FurLight": coat[1], "FurDark": coat[2], "Collar": coat[3]}, float(coat[4]) * _rng.randf_range(0.94, 1.04))
		p.root.name = "YardDog_%d" % dogs.size()
		p.pace = _rng.randf_range(0.9, 1.5)
		dogs.append(p)
		_start_roaming(p, line[0], line[1])


func _roaming_line(row: Array, reach: float) -> Array:
	## [path, dodge] along the yard edge, on the longest stretch that no building blocks. Empty when there is no room.
	var center := _slice(_centerline(row[0], 1.0), row[1], float(row[2]) - reach, float(row[2]) + reach)
	if center.size() < 8:
		return []
	var off: float = row[3]
	var shift := _curb_shift(TrafficManager.LanePath.make_open(center, off), -signf(off))
	var best_a := 0
	var best_n := 0
	var run := 0
	for i in range(shift.size()):
		run = 0 if is_nan(shift[i]) else run + 1
		if run > best_n:
			best_n = run
			best_a = i - run + 1
	if best_n < 6:
		push_warning("LivingCityNPCManager: no room for a pet on %s at %.0f" % [row[0], row[2]])
		return []
	var path := _bake_path(center.slice(best_a, best_a + best_n), off)
	return [path, _clear_dodge(path, shift.slice(best_a, best_a + best_n))]


func _add_cat(path: TrafficManager.LanePath, dodge: PackedFloat32Array) -> void:
	var coat: Array = CAT_COATS[cats.size() % CAT_COATS.size()]
	var c := _make_pet(CAT_MODEL, {"FurMain": coat[0], "FurLight": coat[1], "FurDark": coat[2], "Collar": coat[3], "LampWhite": Color("b9c26a")},
		_rng.randf_range(0.92, 1.08))
	c.root.name = "StreetCat_%d" % cats.size()
	c.pace = _rng.randf_range(0.38, 0.58)
	if cats.size() % 2 == 1:
		c.act = PetAct.SIT if cats.size() % 4 == 1 else PetAct.GROOM
		c.sit = 1.0
	cats.append(c)
	_start_roaming(c, path, dodge)


func _start_roaming(p: Pet, path: TrafficManager.LanePath, dodge: PackedFloat32Array) -> void:
	p.path = path
	p.dodge = dodge
	p.s = path.length * _rng.randf_range(0.2, 0.8)
	p.heading = 1 if _rng.randf() < 0.5 else -1
	p.act_t = _rng.randf_range(2.0, 9.0)
	p.phase = _rng.randf()
	var d := path.dir_at(p.s) * float(p.heading)
	p.yaw = atan2(-d.x, -d.y)
	p.pos = path.pos_at(p.s)
	add_child(p.root)
	_step_roamer(p, 0.0)
	_pose_pet(p)


func _spawn_crows(row: Array) -> void:
	var mid := Vector2(row[0], row[1])
	var ax := Vector2(row[2], row[3])
	var half := Vector2(row[4], row[5])
	for k in range(int(row[6])):
		var c := GroundCrow.new()
		# Each bird keeps to its own patch of the flock's area, so neighbours never land on each other.
		var cell := (float(k) + 0.5) / float(int(row[6])) * 2.0 - 1.0
		for _try in range(CROW_POINTS * 12):
			if c.points.size() >= CROW_POINTS:
				break
			var u := clampf(cell + _rng.randf_range(-0.9, 0.9) / float(int(row[6])), -1.0, 1.0) * half.x
			var p := mid + ax * u + Vector2(-ax.y, ax.x) * (_rng.randf_range(-1.0, 1.0) * half.y)
			if _wall_hit(p, BUILDING_MARGIN) >= 0:
				continue
			var clear := true
			for o in _obstacles:
				if o.distance_squared_to(p) < 0.8 * 0.8:
					clear = false
					break
			if not clear:
				continue
			var y := _ground_y(p.x, p.y)
			if _hero != null and absf(p.x + 15.0) < 31.0 and p.y > -18.0 and p.y < 15.0:
				y = _hero.height(p.x, p.y, world_data.st9_z0, y)
			c.points.append(Vector3(p.x, y, p.y))
		if c.points.size() < 3:
			push_warning("LivingCityNPCManager: no open ground for a crow at %s" % mid)
			continue
		c.root = Node3D.new()
		c.root.name = "GroundCrow_%d" % crows.size()
		c.rig = _make_rig(CROW_MODEL, {})
		c.rig.vis.scale = Vector3.ONE * _rng.randf_range(0.94, 1.06)
		c.root.add_child(c.rig.vis)
		c.pos = c.points[0]
		c.to = c.pos
		c.yaw = _rng.randf() * TAU
		c.dur = _rng.randf_range(0.3, 2.5)
		add_child(c.root)
		crows.append(c)
		_step_crow(c, 0.0, Vector3.INF)


# --- Frame loop -------------------------------------------------------------------------------------------------

func _refresh_engine9_state() -> void:
	_e9_valid = engine9_ref != null and is_instance_valid(engine9_ref)
	if not _e9_valid:
		_e9_code3 = false
		_e9_siren_active = false
		_e9_speed = 0.0
		_e9_vel = Vector3.ZERO
		return
	var xf := engine9_ref.global_transform if engine9_ref.is_inside_tree() else engine9_ref.transform
	_e9_pos = xf.origin
	var f2 := Vector2(-xf.basis.z.x, -xf.basis.z.z)
	_e9_fwd = f2.normalized() if f2.length_squared() > 1e-6 else Vector2(0.0, -1.0)
	_e9_right = Vector2(-_e9_fwd.y, _e9_fwd.x)
	_e9_speed = engine9_ref.speed_mps
	_e9_vel = Vector3(_e9_fwd.x * _e9_speed, 0.0, _e9_fwd.y * _e9_speed)
	var siren_mode := engine9_ref.siren_audio.siren_mode if engine9_ref.siren_audio != null else 0
	var horn_on := engine9_ref.siren_audio.air_horn_active if engine9_ref.siren_audio != null else false
	_e9_siren_active = siren_mode > 0 or horn_on
	_e9_code3 = engine9_ref.strobes_on or _e9_siren_active


func _refresh_weather_state() -> void:
	var wx: WeatherLightingController = null
	if traffic_ref != null and traffic_ref.weather_ref != null:
		wx = traffic_ref.weather_ref
	elif engine9_ref != null and engine9_ref.weather_ctrl != null:
		wx = engine9_ref.weather_ctrl
	if wx != null:
		var was := _is_raining
		_is_raining = wx.weather == WeatherLightingController.Weather.RAIN or wx.rain_intensity > 0.15
		_is_daytime = wx.time_of_day >= 5.5 and wx.time_of_day < 19.5
		if _weather_known and _is_raining != was:
			_weather_t = 0.0
		_weather_known = true


func _physics_process(delta: float) -> void:
	_tick += 1
	_time += delta
	_weather_t += delta
	_refresh_engine9_state()
	if _tick % 24 == 1:
		_refresh_weather_state()
	_step_ragdolls(delta)
	_check_live_vehicle_hazards(delta)
	_emergency_alert_age = minf(_emergency_alert_age + delta, 999.0)
	if _emergency_active:
		if _emergency_alert_age >= EMERGENCY_AUTO_CLEAR_SEC:
			clear_emergency_alert()
		elif _tick % 15 == 0:
			_scan_new_emergency_bystanders()
	if traffic_ref == null and _tick % 60 == 0:
		_find_traffic()
	var cam := get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
	var eye := cam.global_position if cam != null else (_e9_pos if _e9_valid else Vector3.ZERO)
	if _tick % 4 == 0:
		_watch_buses(eye)
	_stream_pedestrian_bubble(delta, eye)
	_update_speech_bubbles(delta)
	_refresh_pet_senses(eye, cam != null)
	const SENSE_R2 := CODE3_SENSE_RADIUS * CODE3_SENSE_RADIUS
	var has_cam := cam != null
	var cam_fwd: Vector3 = -cam.global_basis.z if has_cam else Vector3.ZERO
	_step_incidents(delta, eye, has_cam)
	for i in range(npcs.size()):
		var n := npcs[i]
		if n.ride == Ride.ABOARD:
			continue
		if n.dive_cooldown > 0.0:
			n.dive_cooldown = maxf(0.0, n.dive_cooldown - delta)
		if n.trauma != null:
			_step_trauma(n, delta, eye, has_cam)
			if n.trauma != null and n.pet != null and n.dog.visible:
				_step_leash_dog(n, delta)      # the dog stays by its owner
			continue
		if n.injured:
			n.injured_timer += delta
			if n.pet != null and n.dog.visible:
				_step_leash_dog(n, delta)      # the dog stays by its owner
			continue
		var is_skel := n.skeleton != null
		# V15-NPC-NIGHT-PERF-FIX pull per-frame squared distance once for skel distance-tiered LOD cadence
		# (149 citizens × one distance_squared_to is negligible; ragdoll physics is untouched & runs full rate).
		var npos := n.body.position if n.body != null else Vector3.ZERO
		var pos_loaded := n.body != null
		var d2_eye := npos.distance_squared_to(eye) if has_cam and pos_loaded else 0.0
		if is_skel and has_cam and pos_loaded:
			_apply_skel_lod_visibility(n, d2_eye)
		if n.pivot != null and not n.pivot.visible:
			continue
		var tier := 0 if not has_cam else 1
		var need_tier := has_cam and (n.rig.tier < 0 or ((i + _tick) & 3) == 0)
		if has_cam:
			if need_tier:
				tier = _set_tier(n.rig, n.body, d2_eye, is_skel)
				if n.dog_rig != null and n.dog_rig.tier != tier:
					_set_tier(n.dog_rig, n.dog, d2_eye, false)
			else:
				tier = n.rig.tier
		var near_e9 := false
		var dx_e9 := 0.0
		var dz_e9 := 0.0
		var d2_e9 := INF
		if _e9_valid and (tier < 2 or n.code3_yield or ((i + _tick) & 3) == 0):
			dx_e9 = npos.x - _e9_pos.x
			dz_e9 = npos.z - _e9_pos.z
			d2_e9 = dx_e9 * dx_e9 + dz_e9 * dz_e9
			near_e9 = d2_e9 <= SENSE_R2
			if not near_e9 and (n.code3_watch or n.code3_yield or n.siren_cover):
				n.code3_watch = false
				n.code3_yield = false
				n.siren_cover = false
		# V15-NPC-NIGHT-PERF-FIX skeletons use distance-tiered cadence (0..28 full, 28..58 every 4th,
		# 58..92 every 10th; > 92 already pivot-hidden above). Non-skeletons keep original tier stride.
		# Active ragdolls, dive-dodges, near-E9 and active reactions always get full rate.
		var every := 1
		if is_skel and has_cam and pos_loaded and not (near_e9 or n.dive_timer > 0.0 or n.react_mode == 2):
			if d2_eye >= SKEL_LOD1_DIST * SKEL_LOD1_DIST:
				every = SKEL_LOD2_STRIDE
			elif d2_eye >= SKEL_LOD0_DIST * SKEL_LOD0_DIST:
				every = SKEL_LOD1_STRIDE
		elif not is_skel:
			every = 1 if (tier < 2 or near_e9 or n.dive_timer > 0.0 or (n.react_mode != 0 and tier < 3)) else (MID_STRIDE if tier == 2 else FAR_STRIDE)
		if (i + _tick) % every != 0:
			continue
		var dt := delta * float(every)
		if near_e9:
			_update_code3_pedestrian(n, dx_e9, dz_e9, d2_e9, dt)
		var moved := true
		if n.dive_timer > 0.0:
			_step_dive_dodge(n, dt)
			moved = false
		elif n.react_mode != 0:
			_step_npc_reaction(n, dt)
			moved = n.path != null and not (n.react_mode == 3 and n.cur_speed < 0.01 and absf(wrapf(n.react_yaw - n.yaw, -PI, PI)) < 0.01)
		elif n.guardian != null:
			_follow_guardian(n, dt)
		elif n.ride == Ride.NONE or n.ride == Ride.STROLL:
			if n.path == null:
				moved = false
			else:
				if every > 2 or (i + _tick) % 6 == 0:
					_look_around(n)
				_step_social_behavior(n, dt)
				if n.code3_yield or n.social_paused:
					n.paused = true
					n.cur_speed = move_toward(n.cur_speed, 0.0, 6.5 * dt)
					if n.social_paused:
						n.yaw = rotate_toward(n.yaw, n.social_yaw, 4.5 * dt)
				if n.cur_speed > 0.001 or not n.paused:
					_walk(n, dt)
				else:
					moved = n.social_paused
		else:
			_ride(n, dt)
		if n.ride == Ride.ABOARD:
			continue
		if moved and n.path != null:
			_place(n)
		# V15-NPC-NIGHT-PERF-FIX skel animation advance runs at the stride this NPC was already gated at
		# above (0..28 m every frame, 28..58 m every 4th, 58..92 m every 10th); past 92 m pivot is hidden
		# and the early-out above short-circuits. Non-skeleton dummies keep the old half-rate pose at tier 1.
		if is_skel:
			if not n.skel_far_hidden:
				var unseen := has_cam and n.dive_timer <= 0.0 and d2_eye > POSE_BEHIND_DIST * POSE_BEHIND_DIST \
					and cam_fwd.dot(npos - eye) < POSE_BEHIND_M
				if unseen and every < POSE_BEHIND_STRIDE and (i + _tick) % POSE_BEHIND_STRIDE != 0:
					n.pose_dt += dt
				else:
					_update_skeleton_animation(n, dt + n.pose_dt, d2_eye if has_cam else INF)
					n.pose_dt = 0.0
		elif tier == 0 or (tier == 1 and (near_e9 or ((i + _tick) & 1) == 0)):
			_pose_person(n)
		if d2_eye < WALL_GUARD_DIST * WALL_GUARD_DIST:
			_guard_npc(n)
		if n.pet != null:
			_step_leash_dog(n, dt)
	for i in range(cyclists.size()):
		var c := cyclists[i]
		if c.injured:
			continue
		if c.pivot != null and not c.pivot.visible:
			continue
		var tier := 1
		if has_cam:
			if c.rig.tier < 0 or ((i + _tick) & 3) == 0:
				tier = _set_tier(c.rig, c.body, c.body.position.distance_squared_to(eye))
			else:
				tier = c.rig.tier
		var every := 1 if tier < 2 else (MID_STRIDE if tier == 2 else FAR_STRIDE)
		if (i + _tick) % every != 0:
			continue
		if every > 2 or (i + _tick) % 4 == 0:
			_scan_road(c, delta * (float(every) if every > 2 else 4.0))
		_place_cyclist(c, delta * float(every))
		if not has_cam or c.body.position.distance_squared_to(eye) < WALL_GUARD_DIST * WALL_GUARD_DIST:
			_guard_cyclist(c)
		if tier == 0 or (tier == 1 and ((i + _tick) & 1) == 0):
			_pose_cyclist(c)
	_step_roamers(cats, delta, eye, has_cam)
	_step_roamers(dogs, delta, eye, has_cam)
	for i in range(crows.size()):
		var c := crows[i]
		var tier := 1
		if has_cam:
			if c.rig.tier < 0 or ((i + _tick) & 3) == 0:
				tier = _set_tier(c.rig, c.root, c.root.position.distance_squared_to(eye))
			else:
				tier = c.rig.tier
		if tier < 2:
			_step_crow(c, delta, eye if has_cam else Vector3.INF)


func _step_roamers(list: Array[Pet], delta: float, eye: Vector3, has_cam: bool) -> void:
	for i in range(list.size()):
		var p := list[i]
		var tier := 1
		if has_cam:
			if p.rig.tier < 0 or ((i + _tick) & 3) == 0:
				tier = _set_tier(p.rig, p.root, p.pos.distance_squared_to(eye))
			else:
				tier = p.rig.tier
		if tier == 3 or (tier == 2 and (i + _tick) % MID_STRIDE != 0):
			continue    # an animal nobody can see may simply pause
		_step_roamer(p, delta * (float(MID_STRIDE) if tier == 2 else 1.0))
		_pose_pet(p)


# --- Walking ----------------------------------------------------------------------------------------------------

func _travel_yaw(n: CityNPC) -> float:
	var d := n.path.dir_at(n.s) * float(n.heading)
	return atan2(-d.x, -d.y)


func _keep_right(n: CityNPC, passing: bool) -> float:
	## Sideways target relative to the PATH direction (hence * heading). Dog-walkers normally hold the middle, because
	## their dog trots 0.55 m to the right, and only move over while someone is passing.
	var side := 0.36
	if n.kind == Kind.DOG_WALKER:
		side = 0.34 if passing else 0.0
	return side * float(n.heading)


func _look_around(n: CityNPC) -> void:
	var passing := false
	var overtaking := false
	var oncoming := false
	var limit := n.speed
	for o: CityNPC in n.others:
		if o == n:
			continue
		var ahead := (o.s - n.s) * float(n.heading)
		if o.heading != n.heading:
			if ahead > -2.0 and ahead < 14.0:
				oncoming = true
				passing = passing or ahead < 7.0
			continue
		if absf(ahead) < 7.0:
			passing = true
		if ahead > -1.6 and ahead < 6.0 and o.speed < n.speed - 0.6:
			overtaking = true    # jogger coming up behind a walker
		if ahead > 0.0 and ahead < 7.0 and absf(o.lat - n.lat) < 0.6:
			# Fall in behind slower walkers, leaving room for our own dog in front.
			var room := ahead - (2.0 if n.dog != null else 2.6 if n.mobility == Mobility.STROLLER else 1.3)
			limit = minf(limit, maxf(o.cur_speed + room * 0.6, 0.0))
	n.lat_target = _keep_right(n, passing)
	if overtaking and not oncoming:
		n.lat_target = -0.40 * float(n.heading)
	if n.pet != null and n.pet.act == PetAct.FLEE:
		# The dog drags its owner over to the far side of the sidewalk.
		var d := n.path.dir_at(n.s)
		n.lat_target = 0.75 * signf((n.pet.pos - n.pet.threat).dot(Vector3(-d.y, 0.0, d.x)))
	n.paused = n.code3_yield or _engine9_in_the_way(n)
	n.cur_speed = move_toward(n.cur_speed, 0.0, 1.4) if n.paused or n.curb_wait > 0.0 else move_toward(n.cur_speed, limit, 0.35)


func _update_code3_pedestrian(n: CityNPC, dx: float, dz: float, d2_e9: float, dt: float) -> void:
	## V13-B4: When Engine 9 runs Code 3 (strobes_on or siren > 0) within 28 m, nearby pedestrians
	## smoothly pause before entering crosswalks/curbs and turn their heads to watch the engine pass!
	const WATCH_R2 := CODE3_WATCH_RADIUS * CODE3_WATCH_RADIUS
	var fwd := dx * _e9_fwd.x + dz * _e9_fwd.y
	var side := absf(dx * _e9_right.x + dz * _e9_right.y)
	var spd := _e9_speed
	var hard_bumper := side < 3.6 and fwd < 7.5 and fwd > -6.5

	if not _e9_code3 or d2_e9 > WATCH_R2:
		n.code3_watch = false
		n.siren_cover = false
		n.code3_yield = hard_bumper and absf(spd) > 0.35
		if n.code3_yield:
			n.cur_speed = 0.0
		return

	# Watch Engine 9 pass smoothly with head tracking — and cover ears when the Q2B siren wails <= 18 m!
	n.code3_watch = true
	n.siren_cover = _e9_siren_active and d2_e9 <= (SIREN_COVER_RADIUS * SIREN_COVER_RADIUS) and n.dog == null and n.mobility == Mobility.FOOT and ((n.npc_id % 11) < 6)
	var yaw_to_e9 := atan2(dx, dz)
	n.code3_look_yaw = clampf(wrapf(yaw_to_e9 - n.yaw, -PI, PI), -1.18, 1.18)

	# Swept-path bumper corridor + crosswalk/curb pause before entering intersection!
	var reach_f := 8.5 + maxf(spd, 0.0) * 2.8
	var reach_b := 7.2 + maxf(-spd, 0.0) * 2.2
	var in_corridor := (side < 4.8 and fwd < reach_f and fwd > -reach_b) and (absf(spd) > 0.35 or hard_bumper)
	var dist_end := (n.s_hi - n.s) if n.heading > 0 else (n.s - n.s_lo)
	var near_crosswalk := (n.ride == Ride.NONE or n.ride == Ride.STROLL) and dist_end <= CODE3_CROSSWALK_MARGIN
	if n.ride == Ride.BOARD and n.leg == 0:
		near_crosswalk = true
	# Also pause if stepping toward Engine 9's oncoming lane while Engine 9 rolls Code 3
	var toward_lane := false
	if absf(spd) > 0.35 and side < 8.5 and fwd > -4.0 and fwd < 26.0 and n.path != null:
		var wd := n.path.dir_at(n.s) * float(n.heading)
		toward_lane = (wd.x * (-dx) + wd.y * (-dz)) > 0.25 * sqrt(maxf(d2_e9, 0.01))

	if n.react_mode == 2 and n.evac_is_manual:
		# Don't freeze a manually evacuating bystander on a safe sidewalk unless directly in front of the bumper
		n.code3_yield = hard_bumper
	else:
		n.code3_yield = hard_bumper or in_corridor or near_crosswalk or toward_lane

	if hard_bumper:
		n.cur_speed = 0.0
	elif n.code3_yield and n.react_mode == 0:
		n.cur_speed = move_toward(n.cur_speed, 0.0, 6.5 * dt)


func _engine9_in_the_way(n: CityNPC) -> bool:
	if not _e9_valid:
		return false
	var dx := n.body.position.x - _e9_pos.x
	var dz := n.body.position.z - _e9_pos.z
	if dx * dx + dz * dz > 40.0 * 40.0:
		return false
	var fwd := dx * _e9_fwd.x + dz * _e9_fwd.y
	var side := absf(dx * _e9_right.x + dz * _e9_right.y)
	var spd := _e9_speed
	if absf(spd) > 0.4:
		# Rolling: freeze if we stand in, or are about to step into, the ~2.5 s swept path.
		var reach_f := 6.5 + maxf(spd, 0.0) * 2.5
		var reach_b := 6.5 + maxf(-spd, 0.0) * 2.5
		return side < 3.6 and fwd < reach_f and fwd > -reach_b
	# Parked across the sidewalk: turn back instead of walking through the bumper.
	var d := n.path.dir_at(n.s) * float(n.heading)
	var px := dx + d.x * 1.6
	var pz := dz + d.y * 1.6
	if absf(px * _e9_fwd.x + pz * _e9_fwd.y) < 5.3 and absf(px * _e9_right.x + pz * _e9_right.y) < 1.9:
		var ax := dx - d.x * 1.6
		var az := dz - d.y * 1.6
		if ax * ax + az * az > px * px + pz * pz:
			n.heading = -n.heading
	return false


func _walk(n: CityNPC, dt: float) -> void:
	if n.curb_wait > 0.0:
		n.curb_wait -= dt
		n.cur_speed = move_toward(n.cur_speed, 0.0, 5.0 * dt)
		if n.curb_wait <= 0.0:
			n.heading = -n.heading
			n.lat_target = _keep_right(n, false)
		return
	var want := _travel_yaw(n)
	var err := wrapf(want - n.yaw, -PI, PI)
	var turn := _turn_rate(n, 2.6) * dt
	n.yaw = wrapf(n.yaw + clampf(err, -turn, turn), -PI, PI)
	# Slow to a pivot while turning around, then stride off again.
	var stride := n.cur_speed * clampf(cos(err), 0.0, 1.0)
	n.s += stride * dt * float(n.heading)
	n.phase = fposmod(n.phase + stride * dt * PI / (n.step_len * n.stature), TAU * 64.0)
	n.lat = move_toward(n.lat, n.lat_target, 0.55 * dt * clampf(stride, 0.0, 1.0))
	if (n.s >= n.s_hi and n.heading > 0) or (n.s <= n.s_lo and n.heading < 0):
		if n.pet != null and n.ride == Ride.NONE:
			n.curb_wait = _rng.randf_range(4.0, 8.0)      # wait at the corner while the dog sits
			n.s = clampf(n.s, n.s_lo, n.s_hi)
			return
		n.heading = -n.heading
		n.lat_target = _keep_right(n, false)
		if n.ride == Ride.STROLL:
			_consider_return(n)
	n.s = clampf(n.s, 0.0, n.path.length)


func _turn_rate(n: CityNPC, usual: float) -> float:
	## rad/s. Nobody whips a stroller round, and nobody on a real bench turns at all.
	if _on_bench(n):
		return 0.0
	match n.mobility:
		Mobility.FOOT:
			return usual
		Mobility.CANE:
			return minf(usual, 2.0)
		_:
			return minf(usual, 1.5)


func _on_bench(n: CityNPC) -> bool:
	## Placed on a bench rather than walking a sidewalk or waiting for a bus.
	return n.social_role == SocialRole.BENCH_SIT and n.path == null


func _follow_guardian(n: CityNPC, dt: float) -> void:
	## A child keeps beside & a little behind its grown-up, trots to catch up, and waits where they wait.
	var g := n.guardian
	if g.path == null:
		return
	if n.path != g.path or absf(n.s - g.s) > 7.0:
		_bring_ward(g)
		return
	n.heading = g.heading
	var want_s := clampf(g.s - CHILD_BEHIND * float(g.heading), 0.2, n.path.length - 0.2)
	var want_lat := g.lat + CHILD_ASIDE * n.ward_side
	var gap := (want_s - n.s) * float(n.heading)
	var spd := 0.0 if g.injured or n.code3_yield or g.cur_speed < 0.05 and gap < 0.15 else clampf(g.cur_speed + gap * 1.6, 0.0, 3.4)
	n.cur_speed = move_toward(n.cur_speed, spd, 5.0 * dt)
	var side := move_toward(n.lat, want_lat, 0.8 * dt) - n.lat
	n.s = clampf(n.s + n.cur_speed * dt * float(n.heading), 0.0, n.path.length)
	n.lat += side
	if n.cur_speed < 0.05 and absf(side) > 0.2 * dt:
		n.cur_speed = 0.5                   # a few small steps sideways
	var want := _travel_yaw(n)
	if g.injured:
		var rel := g.body.position - n.body.position
		want = atan2(-rel.x, -rel.z)
	elif n.cur_speed < 0.05:
		want = g.yaw
	n.yaw = rotate_toward(n.yaw, want, 4.0 * dt)


func _dodge_at(path: TrafficManager.LanePath, dodge: PackedFloat32Array, s: float) -> float:
	var i := path.seg_at(s)
	return lerpf(dodge[i], dodge[mini(i + 1, dodge.size() - 1)], path._seg_t(i, s))


func _place(n: CityNPC) -> void:
	if n.path == null:
		n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), n.body.position)
		return
	# Single binary search seg_at(s) reused for pos, dir, and furniture dodge (3x faster than 3 lookups).
	var lp := n.path
	var seg := lp.seg_at(n.s)
	var t := lp._seg_t(seg, n.s)
	var seg1 := mini(seg + 1, lp.pts.size() - 1)
	var p := lp.pts[seg].lerp(lp.pts[seg1], t)
	var d := lp.dirs[seg]
	var side := n.lat
	var y := p.y
	if n.ride == Ride.NONE or n.ride == Ride.STROLL:
		side += lerpf(n.dodge[seg], n.dodge[mini(seg + 1, n.dodge.size() - 1)], t)
	elif n.stop != null:
		# Down the curb to road level on the way to the bus, then up its step.
		y += n.step_up - 0.15 * smoothstep(CURB_EDGE - 0.2, CURB_EDGE + 0.15, n.lat * n.stop.curb)
	var room: Variant = _path_room.get(lp)
	if room != null:
		# Walls: glide along the baked limit instead of walking into the building.
		var lo: PackedFloat32Array = room[0]
		var hi: PackedFloat32Array = room[1]
		var free := clampf(side, lerpf(lo[seg], lo[seg1], t), lerpf(hi[seg], hi[seg1], t))
		var lean := absf(free - side) > 0.01
		if lean and not n.wall_lean:
			stats["wall_clips_prevented"] += 1
		n.wall_lean = lean
		side = free
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), Vector3(p.x - d.y * side, y, p.z + d.x * side))


static func _leg_reach(hip: float, knee: float) -> float:
	## Vertical distance from the hip to the lowest point of the shoe, heel or toe.
	var q := hip + knee
	return THIGH * cos(hip) + SHIN * cos(q) + maxf(0.075 * sin(q), -0.185 * sin(q))


func _pose_person(n: CityNPC) -> void:
	var r := n.rig
	if r.leg_l == null or r.leg_r == null or r.shin_l == null or r.shin_r == null:
		return
	var t := _time + n.mood
	var gait := clampf(n.cur_speed / maxf(n.speed, 0.1), 0.0, 1.0)
	var jog := n.kind == Kind.JOGGER or n.react_mode == 2
	var sl := sin(n.phase)
	var cl := cos(n.phase)
	var swing := (JOG_SWING if jog else HIP_SWING) * gait
	var bend := (1.35 if jog else 0.85) * gait
	# Hips swing in opposite phase; each knee folds only while its own leg travels forward.
	var hip_l := sl * swing + (0.10 * gait if jog else 0.0)
	var hip_r := -sl * swing + (0.10 * gait if jog else 0.0)
	var knee_l := -(0.05 * gait + bend * pow(maxf(cl, 0.0), 1.5))
	var knee_r := -(0.05 * gait + bend * pow(maxf(-cl, 0.0), 1.5))
	r.leg_l.rotation.x = hip_l
	r.leg_r.rotation.x = hip_r
	r.shin_l.rotation.x = knee_l
	r.shin_r.rotation.x = knee_r
	# The planted shoe stays on the pavement, which also produces the natural rise and fall of the stride.
	var lift := maxf(_leg_reach(hip_l, knee_l), _leg_reach(hip_r, knee_r)) - HIP_Y
	if jog:
		lift += 0.05 * sl * sl * gait
	n.pivot.position.y = lift * n.stature
	n.pivot.rotation = Vector3(-0.07 * gait if jog else 0.0, sl * 0.045 * gait, cl * 0.018 * gait)

	var arm := (0.62 if jog else ARM_SWING) * gait
	var arm_l := -sl * arm + sin(t * 1.3) * 0.015
	var arm_r := sl * arm - sin(t * 1.3) * 0.015
	var elbow := lerpf(0.14, 1.45 if jog else 0.26, gait)
	var elbow_l := elbow + maxf(-sl, 0.0) * 0.22 * gait
	var elbow_r := elbow + maxf(sl, 0.0) * 0.22 * gait
	var nod := sin(n.phase * 2.0) * 0.018 * gait
	var glance := sin(t * 0.37) * 0.20 + sin(t * 0.91) * 0.12
	if n.dog != null:
		arm_r = 0.34 + sl * 0.05 * gait
		elbow_r = 0.50 + sin(t * 2.1) * 0.04
	elif gait < 0.05:
		# Standing: weight shifts from foot to foot, and riders look for the bus or at their phone.
		n.pivot.rotation = Vector3(0.0, sin(t * 0.42) * 0.10, sin(t * 0.6) * 0.012)
		if n.phone:
			arm_r = 0.42
			elbow_r = 1.30 + sin(t * 2.7) * 0.02
			nod = -0.38 + 0.38 * smoothstep(0.55, 0.8, sin(t * 0.23))
			glance *= 0.4
		else:
			glance = sin(t * 0.31) * 0.75
	var arm_l_z := -0.05
	var arm_r_z := 0.05
	if n.react_mode == 1:
		# Chatting: subtle friendly head nod + raised hand wave (off-hand if holding a dog leash).
		nod = sin(t * 5.8) * 0.13
		glance = sin(t * 1.8) * 0.08
		if n.wave_timer > 0.0:
			var wf := clampf(n.wave_timer / 0.35, 0.0, 1.0)
			var sway := sin(t * 9.5) * 0.22 * wf
			if n.dog != null:
				arm_l = lerpf(arm_l, 2.25, wf)
				elbow_l = lerpf(elbow_l, 0.62, wf)
				arm_l_z = -0.32 + sway
			else:
				arm_r = lerpf(arm_r, 2.25, wf)
				elbow_r = lerpf(elbow_r, 0.62, wf)
				arm_r_z = 0.32 + sway
	elif n.react_mode == 2 and n.bystander_act == BystanderAct.COUGH_RETREAT:
		# Hurrying a few steps back away from smoke while covering mouth/nose with left forearm
		arm_l = 1.32
		elbow_l = 1.82
		arm_l_z = 0.34
		nod = -0.14
	elif n.react_mode == 3:
		# V12 Portland Emergency Bystander reactions on the 14-26 m viewing ring!
		match n.bystander_act:
			BystanderAct.FILM_PHONE:
				# ~45%: Holding glowing smartphone high to record the firefighting scene!
				var pan := sin(t * 0.55) * 0.16
				var steady := sin(t * 1.4) * 0.03
				nod = 0.12 + steady
				glance = pan * 0.7
				if n.dog != null:
					# Dog walker keeps leash in right hand and films cleanly with left hand!
					arm_l = 1.48 + steady
					elbow_l = 1.18 + sin(t * 1.1) * 0.04
					arm_l_z = 0.16 + pan * 0.25
				else:
					arm_r = 1.48 + steady
					elbow_r = 1.18 + sin(t * 1.1) * 0.04
					arm_r_z = -0.16 + pan * 0.25
					arm_l = 0.45
					elbow_l = 0.92
			BystanderAct.POINT_TALK:
				# ~30%: Alternates smoothly between pointing at fire/apparatus & talking excitedly!
				var talk_mix := smoothstep(-0.15, 0.35, sin(t * 0.48 + n.mood))
				var side_sign := 1.0 if (n.npc_id % 2 == 0) else -1.0
				var bob := sin(t * 4.4) * 0.08
				if n.dog != null:
					arm_l = lerpf(1.60 + bob, 0.88 + sin(t * 5.2) * 0.22, talk_mix)
					elbow_l = lerpf(0.18, 1.16, talk_mix)
					arm_l_z = lerpf(0.06, -0.20, talk_mix)
				else:
					arm_r = lerpf(1.62 + bob, 0.92 + sin(t * 5.2) * 0.22, talk_mix)
					elbow_r = lerpf(0.16, 1.08, talk_mix)
					arm_r_z = lerpf(-0.08, 0.22, talk_mix)
					arm_l = lerpf(0.24, 0.84 + cos(t * 4.8) * 0.20, talk_mix)
					elbow_l = lerpf(0.32, 1.14, talk_mix)
				nod = lerpf(0.10, sin(t * 5.4) * 0.12, talk_mix)
				glance = lerpf(sin(t * 0.8) * 0.12, side_sign * 0.56 + sin(t * 3.1) * 0.10, talk_mix)
			BystanderAct.COUGH_RETREAT:
				# ~25%: Covering mouth & nose from smoke, coughing periodically, waving smoke clear!
				var cough_cyc := fposmod(t * 0.29 + n.mood * 0.17, 1.0)
				var cough := sin(clampf(cough_cyc / 0.22, 0.0, 1.0) * PI) if cough_cyc < 0.22 else 0.0
				var cough_pulse := cough * (0.65 + 0.35 * sin(t * 22.0))
				arm_l = 1.38 + cough_pulse * 0.08
				elbow_l = 1.88
				arm_l_z = 0.34
				if n.dog == null:
					arm_r = 0.92 + sin(t * 6.4) * 0.24
					elbow_r = 0.84 + cos(t * 6.4) * 0.16
					arm_r_z = 0.22 + sin(t * 6.4) * 0.14
				nod = -0.10 - cough_pulse * 0.26
				glance = sin(t * 0.65) * 0.18
				n.pivot.rotation.x = -0.09 * cough_pulse
			_:
				# V15-NPC-NIGHT-PERF-FIX natural asymmetric startle pose (replaces Playmobil Y-pose):
				# dominant hand rises to ear dialing 911, off-hand stays low shielding/pointing forward,
				# slight torso turn and a small knee bend so the stance is never mirror-symmetric.
				var side_sign := 1.0 if (n.npc_id % 2 == 0) else -1.0
				var tremor := sin(t * 7.1 + n.mood) * 0.04
				if n.dog != null:
					arm_l = 1.72 + tremor
					elbow_l = 1.42
					arm_l_z = 0.20 * side_sign
				else:
					arm_r = 1.70 + tremor
					elbow_r = 1.40 + cos(t * 1.6) * 0.04
					arm_r_z = -0.16
					arm_l = 0.68 + sin(t * 0.9) * 0.05
					elbow_l = 0.82
					arm_l_z = 0.22 * side_sign
				nod = 0.12 + tremor * 0.4
				glance = side_sign * 0.34 + sin(t * 1.1) * 0.10
				n.pivot.rotation = Vector3(-0.05, side_sign * 0.18 + sin(t * 0.52) * 0.06, sin(t * 0.7) * 0.015)
				# Subtle asymmetric knee bend: plant weight on one foot, slight flex on the other
				r.shin_l.rotation.x = minf(r.shin_l.rotation.x - (0.12 if side_sign > 0.0 else 0.04), 0.0)
				r.shin_r.rotation.x = minf(r.shin_r.rotation.x - (0.04 if side_sign > 0.0 else 0.12), 0.0)
	if n.code3_watch and n.react_mode != 1:
		# Smoothly turn head to watch roaring Code-3 Engine 9 pass!
		glance = n.code3_look_yaw
		nod = maxf(nod, 0.06)
	n.head_yaw_cur = move_toward(n.head_yaw_cur, glance, 0.16)
	n.head_pitch_cur = move_toward(n.head_pitch_cur, nod, 0.12)
	r.arm_l.rotation = Vector3(arm_l, 0.0, arm_l_z)
	r.arm_r.rotation = Vector3(arm_r, 0.0, arm_r_z)
	r.forearm_l.rotation.x = elbow_l
	r.forearm_r.rotation.x = elbow_r
	r.head.rotation = Vector3(n.head_pitch_cur, n.head_yaw_cur, 0.0)


# --- TriMet riders ----------------------------------------------------------------------------------------------
#   WAIT -> BOARD -> ABOARD -> ALIGHT -> STROLL -> RETURN -> WAIT. Positions are (s, lat) on the stop's sidewalk path.

func _slot_target(b: BusStop, slot: int) -> Vector2:
	## Riders stand a step back from the curb, just before the stop pole, where the front door opens.
	return Vector2(b.s0 - b.travel * (0.9 + float(slot) * 0.95), b.curb * (0.85 - 0.12 * float(slot % 2)))


func _take_slot(n: CityNPC, slot: int) -> void:
	n.stop.slots[slot] = n
	n.slot = slot


func _settle(n: CityNPC) -> void:
	var at := _slot_target(n.stop, n.slot)
	n.s = at.x
	n.lat = at.y
	n.cur_speed = 0.0
	n.step_up = 0.0
	n.ride = Ride.WAIT
	n.stop.group.erase(n)
	_face_street(n)
	n.yaw = n.home_yaw


func _face_street(n: CityNPC) -> void:
	# Half turned toward the street and half toward oncoming buses.
	var d := n.path.dir_at(n.s)
	var look := Vector2(-d.y, d.x) * n.stop.curb - d * n.stop.travel * (0.9 if n.slot % 2 == 0 else 0.35)
	n.home_yaw = atan2(-look.x, -look.y)


func _send_aboard(n: CityNPC) -> void:
	n.ride = Ride.ABOARD
	n.bus = null
	n.cur_speed = 0.0
	n.step_up = 0.0
	n.stop.group.erase(n)
	n.body.visible = false
	n.body.collision_layer = 0
	n.rig.tier = 3
	_aboard.append(n)


func _free_slot(b: BusStop) -> int:
	for i in range(b.slots.size()):
		if b.slots[i] == null:
			return i
	return -1


func _slots_used(b: BusStop) -> int:
	return b.slots.size() - b.slots.count(null)


func _consider_return(n: CityNPC) -> void:
	## At the end of a stroll: go back and wait for the next bus if the stop is short of riders.
	if _slots_used(n.stop) >= RIDERS_PER_STOP:
		return
	_take_slot(n, _free_slot(n.stop))
	n.ride = Ride.RETURN
	n.stop.group.erase(n)


func _watch_buses(eye: Vector3) -> void:
	for b in bus_stops:
		if b.bus != null and b.bus.bus_dwell <= 0.05:
			b.bus = null
		# Nobody is looking: top the stop up, and retire spare strollers to the buses.
		var far := Vector2(eye.x, eye.z).distance_to(b.pos) > HIDE_DIST + 90.0
		if not far:
			continue
		if b.group.size() + _slots_used(b) < RIDERS_PER_STOP and not _aboard.is_empty():
			var n: CityNPC = _aboard.pop_front()
			_join_stop(n, b)
			_take_slot(n, _free_slot(b))
			n.body.collision_layer = NPC_LAYER
			_settle(n)
			_place(n)
		elif _slots_used(b) >= RIDERS_PER_STOP and not b.group.is_empty():
			_send_aboard(b.group[0])
	if traffic_ref == null:
		return
	for v in traffic_ref.vehicles:
		if not v.is_bus or v.bus_dwell <= 0.2:
			continue
		var xf := v.body.global_transform
		var at := Vector2(xf.origin.x, xf.origin.z)
		var fwd := Vector2(-xf.basis.z.x, -xf.basis.z.z).normalized()
		for b in bus_stops:
			if b.bus != null:
				continue
			var rel := b.pos - at
			var side := rel.dot(Vector2(-fwd.y, fwd.x))
			if absf(rel.dot(fwd)) < 16.0 and side > 0.0 and side < 8.0:
				b.bus = v
				_open_doors(b)
				break


func _open_doors(b: BusStop) -> void:
	var last: CityNPC = null
	for i in range(b.slots.size()):
		var n := b.slots[i]
		if n == null or n.ride != Ride.WAIT or n.react_mode != 0:
			continue
		b.slots[i] = null
		n.slot = -1
		n.ride = Ride.BOARD
		n.bus = b.bus
		n.leg = 0
		n.ahead = last
		n.delay = 0.0 if last == null else 0.35
		last = n
	for k in range(mini(_rng.randi_range(1, 2), _aboard.size())):
		var n: CityNPC = _aboard.pop_front()
		_join_stop(n, b)
		n.ride = Ride.ALIGHT
		n.bus = b.bus
		n.leg = 0
		n.delay = 0.3 + float(k) * 0.9
		var at := _bus_point(n, n.bus.half_wid - 0.45, BUS_DOOR_REAR)
		n.s = at.x
		n.lat = at.y
		n.step_up = BUS_STEP
		var out := n.path.dir_at(n.s)
		out = Vector2(-out.y, out.x) * -b.curb
		n.yaw = atan2(-out.x, -out.y)
		_place(n)


func _bus_point(n: CityNPC, right: float, ahead: float) -> Vector2:
	## A point in the bus's own frame, expressed as (s, lat) on the stop's path.
	var xf := n.bus.body.global_transform
	var p3 := xf.origin + xf.basis.x.normalized() * right - xf.basis.z.normalized() * ahead
	var p := Vector2(p3.x, p3.z)
	var s := n.stop.s0
	var lat := 0.0
	for _i in range(3):
		var c := n.path.pos_at(s)
		var d := n.path.dir_at(s)
		var rel := p - Vector2(c.x, c.z)
		s += rel.dot(d)
		lat = rel.dot(Vector2(-d.y, d.x))
	return Vector2(s, lat)


func _seek(n: CityNPC, to: Vector2, spd: float, dt: float) -> bool:
	## Walk straight to (s, lat). True on arrival.
	var rel := to - Vector2(n.s, n.lat)
	var dist := rel.length()
	if dist < 0.04:
		n.cur_speed = 0.0
		return true
	var d := n.path.dir_at(n.s)
	var dir := (d * rel.x + Vector2(-d.y, d.x) * rel.y).normalized()
	var err := wrapf(atan2(-dir.x, -dir.y) - n.yaw, -PI, PI)
	n.yaw = wrapf(n.yaw + clampf(err, -7.0 * dt, 7.0 * dt), -PI, PI)
	n.cur_speed = move_toward(n.cur_speed, spd, 5.0 * dt)
	var go := minf(n.cur_speed * clampf(cos(err) + 0.25, 0.0, 1.0) * dt, dist)
	n.s += rel.x / dist * go
	n.lat += rel.y / dist * go
	n.phase = fposmod(n.phase + go * PI / (n.step_len * n.stature), TAU * 64.0)
	return false


func _ride(n: CityNPC, dt: float) -> void:
	match n.ride:
		Ride.WAIT:
			n.cur_speed = 0.0
			n.yaw = rotate_toward(n.yaw, n.home_yaw, 2.5 * dt)
		Ride.RETURN:
			if _seek(n, _slot_target(n.stop, n.slot), n.speed, dt):
				n.ride = Ride.WAIT
				_face_street(n)
		Ride.BOARD:
			_board(n, dt)
		Ride.ALIGHT:
			_alight(n, dt)


func _board(n: CityNPC, dt: float) -> void:
	var open := n.bus.bus_dwell > 0.05 and n.stop.bus == n.bus
	if not open:
		if n.leg == 1:
			boarded_total += 1
			_send_aboard(n)    # already on the step when the doors closed
		else:
			var slot := _free_slot(n.stop)
			if slot >= 0:
				_take_slot(n, slot)
				n.ride = Ride.RETURN
			else:
				_stroll(n)
			n.bus = null
		return
	n.delay -= dt
	if n.delay > 0.0:
		return
	var door := _bus_point(n, n.bus.half_wid + 0.50, BUS_DOOR_FRONT)
	if n.leg == 0:
		if n.code3_yield:
			n.cur_speed = move_toward(n.cur_speed, 0.0, 6.5 * dt)
			return
		# Hurry just enough to make it before the doors close, and let the rider in front step in first.
		var queued := n.ahead != null and n.ahead.ride == Ride.BOARD and n.ahead.bus == n.bus and n.ahead.leg == 0
		var goal := door + Vector2(n.stop.travel * 0.75, -n.stop.curb * 0.15) if queued else door
		var left := maxf(n.bus.bus_dwell - (2.1 if n.ahead == null else 1.3), 0.3)
		if _seek(n, goal, clampf(goal.distance_to(Vector2(n.s, n.lat)) / left, 1.4, 2.7) if n.mobility == Mobility.FOOT else MOBILITY_PACE[n.mobility][2], dt) and not queued:
			n.leg = 1
			n.body.collision_layer = 0
	else:
		var inside := _bus_point(n, n.bus.half_wid - 0.45, BUS_DOOR_FRONT)
		n.step_up = BUS_STEP * clampf(absf(n.lat - door.y) / 0.45, 0.0, 1.0)
		if _seek(n, inside, 1.3, dt):
			boarded_total += 1
			_send_aboard(n)


func _alight(n: CityNPC, dt: float) -> void:
	n.delay -= dt
	if n.delay > 0.0:
		return
	if n.leg == 0:
		var inside := _bus_point(n, n.bus.half_wid - 0.45, BUS_DOOR_REAR)
		n.step_up = BUS_STEP * (1.0 - clampf((absf(n.lat - inside.y) - 0.40) / 0.45, 0.0, 1.0))
		if _seek(n, _bus_point(n, n.bus.half_wid + 0.55, BUS_DOOR_REAR), 1.3, dt) or n.bus.cur_speed > 0.3:
			n.leg = 1
			n.step_up = 0.0
			n.body.collision_layer = NPC_LAYER
			n.heading = 1 if _rng.randf() < 0.5 else -1
			alighted_total += 1
	elif _seek(n, Vector2(n.s, _keep_right(n, false) + _dodge_at(n.path, n.dodge, n.s)), n.speed, dt):
		_stroll(n)


func _stroll(n: CityNPC) -> void:
	n.ride = Ride.STROLL
	n.bus = null
	n.slot = -1
	n.step_up = 0.0
	n.lat -= _dodge_at(n.path, n.dodge, n.s)
	n.lat_target = _keep_right(n, false)
	n.cur_speed = n.speed * 0.6
	if not n.stop.group.has(n):
		n.stop.group.append(n)


# --- Cyclists ---------------------------------------------------------------------------------------------------

func _signals_on(path: TrafficManager.LanePath, ctrl: TrafficSignalController) -> Array:
	## Where this route crosses signalised junctions: [arc length at the junction centre, signal index], once per direction.
	if _path_signals.has(path):
		return _path_signals[path]
	var out: Array = []
	var n := path.pts.size()
	for k in range(ctrl.intersections.size()):
		var c := Vector2(ctrl.intersections[k].pos.x, ctrl.intersections[k].pos.z)
		for i in range(n):
			var j := (i + 1) % n
			var a := Vector2(path.pts[i].x, path.pts[i].z)
			if a.distance_squared_to(c) > 16.0 * 16.0:
				continue
			var along := (c - a).dot(path.dirs[i])
			var beyond := (c - Vector2(path.pts[j].x, path.pts[j].z)).dot(path.dirs[j])
			if along >= 0.0 and beyond < 0.0 and absf((c - a).dot(Vector2(-path.dirs[i].y, path.dirs[i].x))) < 11.0:
				out.append([path.cum[i] + along, k])
	_path_signals[path] = out
	return out


func _signal_limit(c: CityCyclist, limit: float) -> float:
	## Riders stop only behind the bar, 7.5-16.5 m before the junction centre. Anyone past it rides on until 10 m beyond.
	c.at_red = false
	if traffic_ref == null or traffic_ref.signal_ctrl == null:
		return limit
	var ctrl := traffic_ref.signal_ctrl
	if c.clearing_intersection:
		var past := c.path.wrap_s(c.s - c.clear_s)
		if past >= CYC_CLEAR_PAST and past < c.path.length * 0.5:
			c.clearing_intersection = false
	for row: Array in _signals_on(c.path, ctrl):
		var centre: float = row[0]
		if c.clearing_intersection and centre == c.clear_s:
			continue
		var d := c.path.wrap_s(centre - c.s)
		if d > CYC_STOP_MAX:
			continue
		if d < CYC_STOP_MIN:
			c.clearing_intersection = true
			c.clear_s = centre
			continue
		var f := c.path.dir_at(centre)
		var axis := TrafficSignalController.Axis.NS if absf(f.y) >= absf(f.x) else TrafficSignalController.Axis.EW
		var light: int = ctrl.intersections[int(row[1])].state_for(axis)
		var room := d - CYC_STOP_AT
		if light == TrafficSignalController.LightState.GREEN:
			if not _exit_blocked(c, centre, f):
				if room < -0.3 and c.cur_speed > 1.0:
					c.clearing_intersection = true
					c.clear_s = centre
				continue
		elif light == TrafficSignalController.LightState.YELLOW and c.cur_speed * c.cur_speed > 2.0 * 2.5 * maxf(room, 0.0) and c.cur_speed > 2.0:
			# Too close to stop comfortably: carry on through, as a driver would.
			c.clearing_intersection = true
			c.clear_s = centre
			continue
		if c.cur_speed * c.cur_speed > 2.0 * 4.5 * (d - CYC_STOP_MIN):
			c.clearing_intersection = true
			c.clear_s = centre
			continue
		c.at_red = true
		limit = minf(limit, sqrt(2.0 * 3.9 * maxf(room, 0.0)) if room > 0.06 else 0.0)
	return limit


func _exit_blocked(c: CityCyclist, centre: float, f: Vector2) -> bool:
	## Nobody enters a junction they could not leave: somebody is standing in it or just past it, in our line.
	for o: CityCyclist in c.others:
		if o != c and not o.injured and o.cur_speed < 0.5:
			var past := o.path.wrap_s(o.s - centre + 7.0)
			if past < 7.0 + CYC_CLEAR_PAST + 2.0:
				return true
	var at := c.path.pos_at(centre)
	var rt := Vector2(-f.y, f.x)
	for v in traffic_ref.vehicles:
		if v.cur_speed > 0.5:
			continue
		var rel := Vector2(v.body.position.x - at.x, v.body.position.z - at.z)
		if absf(rel.dot(rt)) < v.half_wid + 0.36 and rel.dot(f) > -7.0 and rel.dot(f) < CYC_CLEAR_PAST + v.half_len + 2.0:
			return true
	return false


func _scan_road(c: CityCyclist, dt: float) -> void:
	## Target speed from riders and vehicles ahead, signals, Engine 9 and the U-turn gates.
	var p := c.body.position
	var f := Vector2(-c.body.basis.z.x, -c.body.basis.z.z).normalized()
	var rt := Vector2(-f.y, f.x)
	var limit := minf(c.base_speed, c.path.vmax_at(c.s))
	for o: CityCyclist in c.others:
		if o != c:
			var gap := c.path.wrap_s(o.s - c.s)
			if gap < 14.0:
				limit = minf(limit, TrafficManager._speed_for_gap(gap - 1.9, o.cur_speed))
	if _e9_valid:
		limit = minf(limit, _room_behind(p, f, rt, _e9_pos, 4.6, 1.3, absf(_e9_speed)))
	if traffic_ref != null and c.busy:
		for v in traffic_ref.vehicles:
			limit = minf(limit, _room_behind(p, f, rt, v.body.position, v.half_len, v.half_wid, v.cur_speed))
		for g in range(c.gates.size()):
			var ds := c.path.wrap_s(c.gates[g] - c.s)
			if ds > 14.0 or c.gate_open == g:
				if c.gate_open == g and ds > 30.0 and ds < c.path.length - 30.0:
					c.gate_open = -1
				continue
			limit = minf(limit, TrafficManager._speed_for_gap(ds + 1.8, 0.0))
			if ds < 1.8:
				c.gate_wait += dt
				if _road_clear(p, 60.0 if c.gate_wait < 30.0 else 32.0):
					c.gate_open = g
					c.gate_wait = 0.0
	c.target = _signal_limit(c, limit)


func _room_behind(p: Vector3, f: Vector2, rt: Vector2, other: Vector3, half_len: float, half_wid: float, other_speed: float) -> float:
	var rel := Vector2(other.x - p.x, other.z - p.z)
	if rel.length_squared() > 26.0 * 26.0 or absf(other.y - p.y) > 4.0:
		return INF
	var along := rel.dot(f)
	if along < 0.5 or absf(rel.dot(rt)) > half_wid + 0.36:
		return INF
	return TrafficManager._speed_for_gap(along - half_len - 0.95, other_speed if other_speed > 0.3 else 0.0)


func _road_clear(p: Vector3, reach: float) -> bool:
	for v in traffic_ref.vehicles:
		if v.is_cyclist:
			continue
		var rel := Vector2(p.x - v.body.position.x, p.z - v.body.position.z)
		var d := rel.length()
		if d < 9.0 or (d < reach and rel.dot(Vector2(-v.body.basis.z.x, -v.body.basis.z.z)) > 0.0):
			return false
	return true


func _place_cyclist(c: CityCyclist, dt: float) -> void:
	c.cur_speed = move_toward(c.cur_speed, c.target, (1.3 if c.target > c.cur_speed else 4.5) * dt)
	var step := c.cur_speed * dt
	c.s = c.path.wrap_s(c.s + step)
	c.wheel_a = fposmod(c.wheel_a + step / BIKE_WHEEL_R, TAU)
	c.crank_a = fposmod(c.crank_a + step / (BIKE_WHEEL_R * BIKE_GEAR), TAU)
	c.foot_down = move_toward(c.foot_down, 1.0 if c.cur_speed < 0.25 and c.target < 0.25 else 0.0, dt * 3.5)
	var p := c.path.pos_at(c.s)
	var d := c.path.dir_at(c.s)
	var front := c.path.pos_at(c.s + 0.51)
	var back := c.path.pos_at(c.s - 0.51)
	var turn := c.path.dir_at(c.s - 0.8).angle_to(c.path.dir_at(c.s + 0.8)) / 1.6
	c.lean = lerpf(c.lean, clampf(turn * c.cur_speed * c.cur_speed / 9.8, -0.35, 0.35), minf(dt * 5.0, 1.0))
	c.body.transform = Transform3D(Basis.from_euler(Vector3(atan2(front.y - back.y, 1.02), atan2(-d.x, -d.y), 0.0)), Vector3(p.x, (front.y + back.y) * 0.5, p.z))


func _guard_cyclist(c: CityCyclist) -> void:
	var p := Vector2(c.body.position.x, c.body.position.z)
	if _wall_hit(p, BUILDING_MARGIN - 0.03) < 0:
		c.wall_slide = false
		return
	var q := _push_out(p, BUILDING_MARGIN)
	c.body.position.x = q.x
	c.body.position.z = q.y
	if not c.wall_slide:
		c.wall_slide = true
		stats["wall_clips_prevented"] += 1
		stats["runtime_pushouts"] += 1


func _pose_cyclist(c: CityCyclist) -> void:
	var r := c.rig
	if r.crank == null or r.wheel_f == null or r.wheel_r == null or r.leg_l == null or r.shin_l == null:
		return
	r.wheel_f.rotation.x = -c.wheel_a
	r.wheel_r.rotation.x = -c.wheel_a
	r.crank.rotation.x = -c.crank_a
	_pedal_leg(r.leg_r, r.shin_r, c.crank_a)
	_pedal_leg(r.leg_l, r.shin_l, c.crank_a + PI)
	var t := _time + c.mood
	var fd := smoothstep(0.0, 1.0, c.foot_down)
	c.pivot.rotation.z = -c.lean + sin(c.crank_a) * 0.012 * (1.0 - fd) + 0.17 * fd
	# Waiting: the bike leans left onto a straight leg, and the rider looks up the street.
	r.leg_l.rotation = Vector3(lerp_angle(r.leg_l.rotation.x, 0.14, fd), 0.0, -0.29 * fd)
	r.leg_l.position = r.leg_l_rest + Vector3(0.0, -0.07 * fd, 0.0)
	r.shin_l.rotation.x = lerp_angle(r.shin_l.rotation.x, -0.10, fd)
	r.head.rotation = Vector3(0.16 + 0.05 * sin(t * 0.8) * fd, sin(t * 0.45) * lerpf(0.30, 0.62, fd), 0.0)


func _pedal_leg(thigh: Node3D, shin: Node3D, crank: float) -> void:
	## Two-bone IK from the hip to the pedal, with the knee pointing forward. (y, z) plane; crank 0 = pedal down.
	var dy := BIKE_BB.x - BIKE_CRANK * cos(crank) - BIKE_HIP.x
	var dz := BIKE_BB.y + BIKE_CRANK * sin(crank) - BIKE_HIP.y
	var d := clampf(sqrt(dy * dy + dz * dz), 0.10, BIKE_THIGH + BIKE_SHIN - 0.001)
	var hip := acos(clampf((BIKE_THIGH * BIKE_THIGH + d * d - BIKE_SHIN * BIKE_SHIN) / (2.0 * BIKE_THIGH * d), -1.0, 1.0))
	var knee := acos(clampf((BIKE_THIGH * BIKE_THIGH + BIKE_SHIN * BIKE_SHIN - d * d) / (2.0 * BIKE_THIGH * BIKE_SHIN), -1.0, 1.0))
	thigh.rotation.x = atan2(-dz, -dy) + hip
	shin.rotation.x = knee - PI


# --- V16 living pets: one 18-bone skeleton for dogs and cats, posed procedurally ----------------------------------
#   The source models are rigid parts without bones. Their triangles are merged per material and skinned at load, so
#   legs bend at the joint, spines flex, tails curl and ears move. Each species is built once and shared by every pet.

func _pet_model(path: String) -> PetModel:
	if _pet_models.has(path):
		return _pet_models[path]
	var m := PetModel.new()
	m.is_cat = path == CAT_MODEL
	var src := (_scenes[path] as PackedScene).instantiate() as Node3D
	var limb := {}
	for nm: String in ["Head", "Tail", "Leg_FL", "Leg_FR", "Leg_BL", "Leg_BR"]:
		limb[nm] = (src.find_child(nm, true, false) as Node3D).position
	var hind: Vector3 = (limb["Leg_BL"] + limb["Leg_BR"]) * 0.5
	var head: Vector3 = limb["Head"]
	var tail: Vector3 = limb["Tail"]
	m.front_len = (limb["Leg_FL"] as Vector3).y
	m.hind_len = (limb["Leg_BL"] as Vector3).y
	m.reach = hind.z - (limb["Leg_FL"] as Vector3).z
	m.tail_dir = Vector3(0.0, 1.0, 1.0).normalized()
	m.tail_len = 0.215 if m.is_cat else 0.285
	m.rest.resize(PET_BONES.size())
	m.rest[PB_HIPS] = Vector3(0.0, hind.y, hind.z)
	m.rest[PB_CHEST] = Vector3(0.0, hind.y + 0.012, hind.z - m.reach * 0.5)
	m.rest[PB_NECK] = Vector3(0.0, 0.205, -0.115) if m.is_cat else Vector3(0.0, 0.44, -0.25)
	m.rest[PB_HEAD] = head
	var ear := Vector3(0.025, 0.036, -0.015) if m.is_cat else Vector3(0.058, 0.085, -0.035)
	m.rest[PB_EAR_L] = head + Vector3(-ear.x, ear.y, ear.z)
	m.rest[PB_EAR_R] = head + ear
	for k in range(4):
		m.rest[PB_TAIL + k] = tail + m.tail_dir * (m.tail_len * 0.25 * float(k))
	for k in range(4):
		var hip: Vector3 = limb[["Leg_FL", "Leg_FR", "Leg_BL", "Leg_BR"][k]]
		m.rest[PB_LEGS + k * 2] = hip
		m.rest[PB_LEGS + k * 2 + 1] = Vector3(hip.x, hip.y * 0.48, hip.z)

	# Merge the parts into one surface per material, with up to two bones per vertex.
	var parts: Array[MeshInstance3D] = []
	_collect_meshes(src, parts)
	var bins := {}
	for mi in parts:
		var off := mi.position
		for si in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(si)
			var arr := mi.mesh.surface_get_arrays(si)
			var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var nm := mat.resource_name
			if not bins.has(nm):
				bins[nm] = {"mat": mat, "v": PackedVector3Array(), "n": PackedVector3Array(), "i": PackedInt32Array(),
					"b": PackedInt32Array(), "w": PackedFloat32Array()}
			var bin: Dictionary = bins[nm]
			var base: int = (bin["v"] as PackedVector3Array).size()
			var moved := PackedVector3Array()
			var bones := PackedInt32Array()
			var weights := PackedFloat32Array()
			for v in verts:
				var w := _pet_weight(m, String(mi.name), nm, v, v + off)
				moved.append(v + off)
				bones.append_array(PackedInt32Array([int(w.x), int(w.y), 0, 0]))
				weights.append_array(PackedFloat32Array([1.0 - w.z, w.z, 0.0, 0.0]))
			var idx := PackedInt32Array()
			for i in (arr[Mesh.ARRAY_INDEX] as PackedInt32Array):
				idx.append(base + i)
			bin["v"] = (bin["v"] as PackedVector3Array) + moved
			bin["n"] = (bin["n"] as PackedVector3Array) + (arr[Mesh.ARRAY_NORMAL] as PackedVector3Array)
			bin["i"] = (bin["i"] as PackedInt32Array) + idx
			bin["b"] = (bin["b"] as PackedInt32Array) + bones
			bin["w"] = (bin["w"] as PackedFloat32Array) + weights
	m.mesh = ArrayMesh.new()
	for nm: String in bins:
		var bin: Dictionary = bins[nm]
		var arr := []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = bin["v"]
		arr[Mesh.ARRAY_NORMAL] = bin["n"]
		arr[Mesh.ARRAY_INDEX] = bin["i"]
		arr[Mesh.ARRAY_BONES] = bin["b"]
		arr[Mesh.ARRAY_WEIGHTS] = bin["w"]
		m.mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		m.mesh.surface_set_material(m.mesh.get_surface_count() - 1, bin["mat"])
	m.skin = Skin.new()
	for b in range(PET_BONES.size()):
		m.skin.add_bind(b, Transform3D(Basis.IDENTITY, -m.rest[b]))
	src.free()    # never entered the tree
	_pet_models[path] = m
	return m


func _pet_weight(m: PetModel, part: String, mat: String, local: Vector3, v: Vector3) -> Vector3:
	## (bone A, bone B, share of B) for one vertex.
	match part:
		"Head":
			var ear := false
			if m.is_cat:
				ear = (mat == "FurMain" or mat == "Collar") and local.y > 0.034 and local.z > -0.029 and local.z < -0.005 and absf(local.x) > 0.007
			else:
				ear = mat == "FurDark"
			if ear:
				var share := smoothstep(0.036, 0.058, local.y) if m.is_cat else 1.0 - smoothstep(0.06, 0.095, local.y)
				return Vector3(PB_HEAD, PB_EAR_L if local.x < 0.0 else PB_EAR_R, share)
			return Vector3(PB_HEAD, PB_HEAD, 0.0)
		"Tail":
			var x := clampf(local.dot(m.tail_dir) / m.tail_len * 4.0, 0.0, 3.999)
			var k := int(x + 0.5)
			if k <= 0:
				return Vector3(PB_HIPS, PB_TAIL, clampf(x + 0.5, 0.0, 1.0))
			if k > 3:
				return Vector3(PB_TAIL + 3, PB_TAIL + 3, 0.0)
			return Vector3(PB_TAIL + k - 1, PB_TAIL + k, x + 0.5 - float(k))
		"Leg_FL", "Leg_FR", "Leg_BL", "Leg_BR":
			var leg := PB_LEGS + ["Leg_FL", "Leg_FR", "Leg_BL", "Leg_BR"].find(part) * 2
			var length := m.front_len if part.begins_with("Leg_F") else m.hind_len
			var joint := -length * 0.52
			return Vector3(leg, leg + 1, 1.0 - smoothstep(joint - length * 0.13, joint + length * 0.13, local.y))
	if mat == "Collar" or mat == "Chrome":
		return Vector3(PB_NECK, PB_NECK, 0.0)
	var neck := 0.0
	if m.is_cat:
		neck = (1.0 - smoothstep(-0.150, -0.095, v.z)) * smoothstep(0.180, 0.212, v.y)
	else:
		neck = (1.0 - smoothstep(-0.320, -0.205, v.z)) * smoothstep(0.390, 0.470, v.y)
	if neck > 0.001:
		return Vector3(PB_CHEST, PB_NECK, neck)
	var mid := m.rest[PB_CHEST].z
	return Vector3(PB_HIPS, PB_CHEST, 1.0 - smoothstep(mid - m.reach * 0.24, mid + m.reach * 0.24, v.z))


func _make_pet(path: String, tints: Dictionary, size: float) -> Pet:
	var m := _pet_model(path)
	var p := Pet.new()
	p.model = m
	p.size = size
	p.mood = _rng.randf() * 100.0
	p.tail_t = p.mood
	p.root = Node3D.new()
	p.rig = Rig.new()
	p.rig.vis = Node3D.new()
	p.rig.vis.name = "Model"
	p.rig.vis.scale = Vector3.ONE * size
	p.root.add_child(p.rig.vis)
	p.skel = Skeleton3D.new()
	p.skel.name = "Skeleton3D"
	for b in range(PET_BONES.size()):
		p.skel.add_bone(PET_BONES[b])
		var up := PET_PARENTS[b]
		if up >= 0:
			p.skel.set_bone_parent(b, up)
		p.skel.set_bone_rest(b, Transform3D(Basis.IDENTITY, m.rest[b] - (m.rest[up] if up >= 0 else Vector3.ZERO)))
	p.skel.reset_bone_poses()
	p.rig.vis.add_child(p.skel)
	var mi := MeshInstance3D.new()
	mi.name = "Fur"
	mi.mesh = m.mesh
	mi.skin = m.skin
	mi.extra_cull_margin = 0.4
	mi.visibility_range_end = CULL_DIST
	mi.visibility_range_end_margin = 14.0
	mi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	for i in range(m.mesh.get_surface_count()):
		var base := m.mesh.surface_get_material(i) as StandardMaterial3D
		if base != null and tints.has(base.resource_name):
			mi.set_surface_override_material(i, _tinted(base, tints[base.resource_name]))
	p.skel.add_child(mi)
	mi.skeleton = NodePath("..")
	p.rig.meshes.append(mi)
	return p


func _leg_ik(p: Pet, k: int, pivot: Vector3, foot: Vector3, lean: float, splay: float) -> void:
	## Two-bone leg in the (y, z) plane. Front legs fold at the wrist (forward), hind legs at the hock (backward).
	var length := p.model.front_len if k < 2 else p.model.hind_len
	var upper := length * 0.52
	var lower := length * 0.48
	var dy := foot.y - pivot.y
	var dz := foot.z - pivot.z
	var d := clampf(sqrt(dy * dy + dz * dz), length * 0.22, length * 0.999)
	var base := atan2(-dz, -dy)
	var at_hip := acos(clampf((upper * upper + d * d - lower * lower) / (2.0 * upper * d), -1.0, 1.0))
	var at_knee := PI - acos(clampf((upper * upper + lower * lower - d * d) / (2.0 * upper * lower), -1.0, 1.0))
	var side := 1.0 if k < 2 else -1.0
	p.skel.set_bone_pose_rotation(PB_LEGS + k * 2, Quaternion.from_euler(Vector3(base + at_hip * side - lean, 0.0, splay)))
	p.skel.set_bone_pose_rotation(PB_LEGS + k * 2 + 1, Quaternion(Vector3.RIGHT, -at_knee * side))


func _pose_pet(p: Pet) -> void:
	var m := p.model
	var sk := p.skel
	var t := _time + p.mood
	var cat := m.is_cat
	var sit := smoothstep(0.0, 1.0, p.sit)
	var sniff := smoothstep(0.0, 1.0, p.sniff)
	var groom := smoothstep(0.0, 1.0, p.groom)
	var gait := clampf(p.speed / 0.15, 0.0, 1.0) * (1.0 - sit)
	var run := p.gallop
	var cycle := p.phase * TAU

	# Spine: shoulders and hips each keep the height their legs allow, which sets the pitch of the back.
	var breath := sin(t * (5.5 if p.alert > 0.3 or run > 0.3 else 2.1)) * 0.004
	var bob := cos(cycle * 2.0) * (0.016 if not cat else 0.010) * gait * (1.0 - run)
	var hips_y := m.hind_len * lerpf(0.955 - 0.30 * p.crouch + bob, 0.64, sit)
	var chest_y := m.front_len * (lerpf(0.955 - 0.30 * p.crouch + bob - 0.16 * sniff, 0.985, sit) + breath)
	var drop := m.front_len - m.hind_len
	var reach := sqrt(m.reach * m.reach + drop * drop)
	var pitch := asin(clampf((chest_y - hips_y) / reach, -0.9, 0.9)) - atan2(drop, m.reach)
	var flex := sin(cycle) * 0.30 * run * gait
	var hips_rot := Basis.from_euler(Vector3(pitch + flex * 0.5, sin(cycle) * 0.07 * gait * (1.0 - run), sin(t * 0.8) * 0.012))
	var hips_at := Vector3(0.0, hips_y + absf(sin(cycle)) * 0.10 * run * gait * m.hind_len, m.rest[PB_HIPS].z - 0.06 * sit * m.hind_len)
	var chest_rot := Basis.from_euler(Vector3(-flex, -sin(cycle) * 0.12 * gait * (1.0 - run), 0.0))
	sk.set_bone_pose_position(PB_HIPS, hips_at)
	sk.set_bone_pose_rotation(PB_HIPS, hips_rot.get_rotation_quaternion())
	sk.set_bone_pose_rotation(PB_CHEST, chest_rot.get_rotation_quaternion())
	var hips_xf := Transform3D(hips_rot, hips_at)
	var chest_xf := hips_xf * Transform3D(chest_rot, m.rest[PB_CHEST] - m.rest[PB_HIPS])

	# Legs: planted paws travel back exactly as fast as the animal moves forward, then swing through the air.
	var order: Array = CAT_WALK if cat else DOG_TROT
	for k in range(4):
		var front := k < 2
		var hip := (chest_xf * (m.rest[PB_LEGS + k * 2] - m.rest[PB_CHEST])) if front else (hips_xf * (m.rest[PB_LEGS + k * 2] - m.rest[PB_HIPS]))
		var length := m.front_len if front else m.hind_len
		var foot := Vector3(hip.x, 0.0, lerpf(m.rest[PB_LEGS + k * 2].z, hip.z - (0.0 if front else length * 0.50), sit))
		if not front:
			foot.y = length * 0.10 * sit      # the hock rests on the ground, not in it
		if gait > 0.0:
			var u := fposmod(p.phase + lerpf(order[k], GALLOP[k], run), 1.0)
			if u < p.duty:
				foot.z += lerpf(-p.sweep, p.sweep, u / p.duty) * gait
			else:
				var w := (u - p.duty) / (1.0 - p.duty)
				foot.z += lerpf(p.sweep, -p.sweep, smoothstep(0.0, 1.0, w)) * gait
				foot.y += sin(w * PI) * length * lerpf(0.20, 0.34, run) * gait
		if k == 0 and groom > 0.0:
			# A washed paw: lifted to the mouth and licked.
			foot = foot.lerp(hip + Vector3(0.0, length * (0.06 + 0.07 * sin(t * 7.5)), -length * 0.50), groom)
		elif k == 1 and p.paw > 0.0:
			foot = foot.lerp(hip + Vector3(0.0, -length * 0.55, -length * 0.30), p.paw)
		var lean := pitch + flex * 0.5 - (flex if front else 0.0)
		_leg_ik(p, k, hip, foot, lean, (0.0 if front else 0.20 * sit) * (-1.0 if k % 2 == 0 else 1.0))

	# Neck & head: level in spite of the back, then whatever the animal is looking at, sniffing or washing.
	var level := -(pitch - flex * 0.5)
	var nose := sin(t * 9.0) * 0.05 * sniff
	var bark := maxf(sin(p.bark * PI * 3.0), 0.0) * 0.34 if p.bark > 0.0 else 0.0
	var neck_pitch := level * 0.6 + p.head_pitch * 0.4 + p.alert * 0.16 + bark * 0.5 - sniff * (1.05 if not cat else 0.95) - groom * 0.45
	neck_pitch += sin(cycle * 2.0) * 0.04 * gait
	var head_pitch := level * 0.4 + p.head_pitch * 0.6 + bark - sniff * 0.35 + nose - groom * (0.55 + 0.16 * sin(t * 7.5))
	sk.set_bone_pose_rotation(PB_NECK, Quaternion.from_euler(Vector3(neck_pitch, p.head_yaw * 0.4 + sin(t * 1.7) * 0.22 * sniff, 0.0)))
	sk.set_bone_pose_rotation(PB_HEAD, Quaternion.from_euler(Vector3(head_pitch, p.head_yaw * 0.6, sin(t * 0.47) * 0.10 + p.tilt * 0.34)))
	var neck_xf := chest_xf * Transform3D(Basis.from_euler(Vector3(neck_pitch, p.head_yaw * 0.4, 0.0)), m.rest[PB_NECK] - m.rest[PB_CHEST])
	p.collar = neck_xf * (DOG_COLLAR - m.rest[PB_NECK])

	# Ears: pricked when alert, flat when afraid, with the odd twitch.
	var twitch := pow(maxf(sin(t * 0.9 + p.mood), 0.0), 24.0) * sin(t * 30.0) * 0.30
	var flat := run if p.act == PetAct.FLEE else maxf(p.crouch - 0.5, 0.0) * 1.6
	for side: float in [-1.0, 1.0]:
		var ear := Vector3(0.9 * flat + twitch * side, sin(t * 0.6 + side) * 0.25, side * 0.25 * flat - side * 0.10 * p.alert) if cat \
			else Vector3(0.55 * p.alert - 0.60 * flat + twitch * 0.5, 0.0, side * (0.70 * p.alert + absf(sin(cycle)) * 0.22 * gait + 0.06))
		sk.set_bone_pose_rotation(PB_EAR_L if side < 0.0 else PB_EAR_R, Quaternion.from_euler(ear))

	# Tail: a fast happy wag for dogs; a slow travelling S-curve for cats.
	for k in range(4):
		var fk := float(k)
		var up := 0.0
		var yaw := 0.0
		if cat:
			yaw = sin(p.tail_t - fk * 0.85) * lerpf(0.20, 0.34, sit) * (1.0 - 0.7 * run) + 0.32 * sit
			up = (0.95 if k == 0 else 0.0) * sit + (-0.42 if k == 0 else 0.16 * fk) * (1.0 - sit) * (1.0 - run) + (0.62 if k == 0 else 0.03) * run
			up += sin(p.tail_t * 0.63 - fk * 0.9) * 0.09
			up += (0.75 if k == 0 else 0.05) * maxf(p.crouch - 0.5, 0.0) * 2.0 * (1.0 - run)
		else:
			yaw = sin(p.tail_t - fk * 0.55) * lerpf(0.34, 0.06, maxf(p.alert, run)) * (1.25 if k == 0 else 0.7)
			up = (0.45 if k == 0 else 0.04) * sit - (0.35 if k == 0 else 0.06) * p.alert * (1.0 - run) + (1.15 if k == 0 else 0.14) * run
		sk.set_bone_pose_rotation(PB_TAIL + k, Quaternion.from_euler(Vector3(up, yaw, 0.0)))


func _advance_pet(p: Pet, dt: float) -> void:
	## Blend every posture toward the current activity and roll the gait and tail clocks on.
	var cat := p.model.is_cat
	var still := p.speed < 0.08
	p.sit = move_toward(p.sit, 1.0 if still and (p.act == PetAct.SIT or p.act == PetAct.GROOM) else 0.0, dt * (1.7 if p.act != PetAct.FLEE else 6.0))
	p.sniff = move_toward(p.sniff, 1.0 if p.act == PetAct.SNIFF else 0.0, dt * (2.4 if p.act != PetAct.FLEE else 7.0))
	p.groom = move_toward(p.groom, 1.0 if p.act == PetAct.GROOM and p.sit > 0.7 else 0.0, dt * (2.0 if p.act != PetAct.FLEE else 7.0))
	p.alert = move_toward(p.alert, 1.0 if p.act == PetAct.ALERT else (0.7 if p.act == PetAct.FLEE else 0.0), dt * 5.0)
	var low := 0.0
	if p.act == PetAct.COWER:
		low = 1.0 if cat else 0.45
	elif cat and p.act == PetAct.MOVE:
		low = 0.28 if p.stalk else 0.10
	p.crouch = move_toward(p.crouch, low, dt * 3.0)
	p.paw = move_toward(p.paw, 1.0 if p.paw_up and still and p.act == PetAct.LOOK else 0.0, dt * 3.0)
	var unit := p.speed / p.size
	p.gallop = move_toward(p.gallop, smoothstep(1.6, 2.6, p.speed) if cat else smoothstep(2.5, 3.6, p.speed), dt * 5.0)
	var fast := clampf((unit - 0.4) / (2.8 if not cat else 3.0), 0.0, 1.0)
	p.duty = lerpf(0.62, 0.26, fast)
	p.sweep = p.model.front_len * lerpf(0.34, 0.52, fast)
	p.phase = fposmod(p.phase + unit * dt * p.duty / (2.0 * p.sweep), 1.0)
	var wag := 0.0
	if cat:
		wag = 1.5 + 1.0 * p.sit + 5.0 * p.alert
	else:
		wag = 15.0 if p.speed > 0.2 else (10.0 if p.act == PetAct.LOOK or p.tilt > 0.1 else 7.5)
	p.tail_t = fposmod(p.tail_t + wag * dt, TAU * 100.0)
	p.head_yaw = rotate_toward(p.head_yaw, p.look_yaw, dt * 4.5)
	p.head_pitch = move_toward(p.head_pitch, p.look_pitch, dt * 3.0)
	p.bark = maxf(0.0, p.bark - dt * 1.6)


func _pet_look(p: Pet, at: Vector3) -> void:
	var dx := at.x - p.pos.x
	var dz := at.z - p.pos.z
	p.look_yaw = clampf(wrapf(atan2(-dx, -dz) - p.yaw, -PI, PI), -1.30, 1.30)
	p.look_pitch = clampf(atan2(at.y - p.pos.y - p.model.front_len * p.size * 1.4, maxf(Vector2(dx, dz).length(), 0.2)), -0.5, 0.75)


func _pet_idle_gaze(p: Pet) -> void:
	var t := _time + p.mood
	p.look_yaw = sin(t * 0.53) * 0.55 + sin(t * 0.21) * 0.45
	p.look_pitch = sin(t * 0.37) * 0.14


func _pet_bark(p: Pet, gap: float) -> void:
	if p.model.is_cat or p.bark > 0.0 or _time < p.next_bark:
		return
	p.bark = 1.0
	p.barks += 1
	p.next_bark = _time + gap * _rng.randf_range(0.8, 1.3)
	if _time - _last_bark_time > 0.7:
		_last_bark_time = _time
		_play_impact_sound(p.pos + Vector3.UP * 0.5, _bark_wav, -7.0)


func _pet_threat(p: Pet) -> Vector3:
	## Whatever frightens this animal right now: a siren or fire within 30 m, or for a cat somebody running up to it.
	const R2 := PET_FEAR_DIST * PET_FEAR_DIST
	var at := Vector2(p.pos.x, p.pos.z)
	if _e9_valid and _e9_siren_active and at.distance_squared_to(Vector2(_e9_pos.x, _e9_pos.z)) < R2:
		return _e9_pos
	for f in _fire_points:
		if at.distance_squared_to(Vector2(f.x, f.z)) < R2:
			return f
	if p.model.is_cat:
		if _player_speed > 4.2 and p.pos.distance_squared_to(_player_pos) < 6.0 * 6.0:
			return _player_pos
		for r in _runners:
			if p.pos.distance_squared_to(r) < 3.5 * 3.5:
				return r
	return Vector3.INF


func _refresh_pet_senses(eye: Vector3, has_cam: bool) -> void:
	## Shared by every pet: where the player is, who is running, and what is burning.
	if _tick % 30 == 1 and is_inside_tree():
		_player_ref = get_tree().get_first_node_in_group(&"touch_player") as Node3D
		_fire_points.clear()
		if get_parent() != null:
			for c in get_parent().get_children():
				if c.has_method("get_world_fires"):
					for f: Dictionary in c.call("get_world_fires"):
						_fire_points.append(f["pos"])
				elif c.has_method("get_fire_center") and c.has_method("get_fire_status"):
					var st: Dictionary = c.call("get_fire_status")
					if bool(st.get("active", false)) and not bool(st.get("extinguished", false)):
						_fire_points.append(c.call("get_fire_center"))
	_player_pos = eye if has_cam else Vector3.INF
	_player_speed = 0.0
	_player_on_foot = false
	if _player_ref != null and is_instance_valid(_player_ref) and _player_ref.is_inside_tree():
		var vel: Variant = _player_ref.get("velocity")
		var driving := _e9_valid and bool(engine9_ref.get("is_driven"))
		if not driving:
			_player_on_foot = true
			_player_pos = _player_ref.global_position + Vector3.UP * 1.6
			if vel is Vector3:
				_player_speed = Vector2((vel as Vector3).x, (vel as Vector3).z).length()
	if _tick % 6 == 0:
		_runners.clear()
		for n in npcs:
			if n.cur_speed > 2.4 and n.ride == Ride.NONE and not n.skel_far_hidden and not n.injured:
				_runners.append(n.body.position)


func _pet_fear(p: Pet, dt: float) -> bool:
	## Shared alarm: freeze and look, then run. True while the animal is frightened.
	var threat := _pet_threat(p)
	if threat.is_finite():
		p.threat = threat
		p.calm_t = PET_CALM_SEC
		if p.act != PetAct.ALERT and p.act != PetAct.FLEE and p.act != PetAct.COWER:
			p.act = PetAct.ALERT
			p.act_t = 0.22 if p.model.is_cat else 0.65
			p.scares += 1
	elif p.act == PetAct.ALERT or p.act == PetAct.FLEE or p.act == PetAct.COWER:
		p.calm_t -= dt
		if p.calm_t <= 0.0:
			p.act = PetAct.LOOK
			p.act_t = _rng.randf_range(1.5, 3.0)
			return false
	else:
		return false
	_pet_look(p, p.threat + Vector3.UP)
	_pet_bark(p, 1.1)
	if p.act == PetAct.ALERT:
		p.act_t -= dt
		if p.act_t <= 0.0:
			p.act = PetAct.FLEE
	return true


func _step_roamer(p: Pet, dt: float) -> void:
	## Cats and neighbourhood dogs on their own stretch of sidewalk edge, yard line or garden wall.
	var cat := p.model.is_cat
	var want := 0.0
	var turn := 2.4
	if _pet_fear(p, dt):
		if p.act == PetAct.FLEE or p.act == PetAct.COWER:
			turn = 11.0
			var away := 1 if _spot_gap(p, 3.0) >= _spot_gap(p, -3.0) else -1
			var at_end := p.s > p.path.length - 0.6 if away > 0 else p.s < 0.6
			if at_end:
				p.act = PetAct.COWER      # nowhere left to go: face it, low to the ground
			else:
				p.act = PetAct.FLEE
				p.heading = away
				want = 3.6 if cat else 4.0
	else:
		p.act_t -= dt
		if p.act_t <= 0.0:
			_next_pet_act(p)
		if p.act == PetAct.MOVE:
			want = p.pace * (0.62 if p.stalk else 1.0)
		var near_player := _player_pos.is_finite() and p.pos.distance_squared_to(_player_pos) < PET_NOTICE_DIST * PET_NOTICE_DIST
		p.tilt = move_toward(p.tilt, (sin(_time * 0.7 + p.mood) if near_player and not cat and p.speed < 0.1 else 0.0), dt * 2.0)
		if near_player and p.act != PetAct.GROOM and p.act != PetAct.SNIFF:
			_pet_look(p, _player_pos)
		else:
			_pet_idle_gaze(p)
	var d := p.path.dir_at(p.s) * float(p.heading)
	var face := atan2(-d.x, -d.y)
	if p.act == PetAct.COWER:
		face = atan2(-(p.threat.x - p.pos.x), -(p.threat.z - p.pos.z))
	var err := wrapf(face - p.yaw, -PI, PI)
	var turning := want > 0.0 or p.act == PetAct.COWER
	if turning and p.sit < 0.15:
		p.yaw = wrapf(p.yaw + clampf(err, -turn * dt, turn * dt), -PI, PI)
	if p.sit > 0.15 or p.groom > 0.2:
		want = 0.0      # stand up first
	p.go = move_toward(p.go, want, (1.1 if want < 1.5 and p.go < 1.5 else 9.0) * dt)
	var stride := p.go * clampf(cos(err), 0.0, 1.0)
	p.s += stride * dt * float(p.heading)
	# Turning on the spot still takes small steps.
	p.speed = maxf(stride, 0.16 if turning and absf(err) > 0.2 and p.sit < 0.15 else 0.0)
	if p.act == PetAct.MOVE and ((p.s > p.path.length - 0.4 and p.heading > 0) or (p.s < 0.4 and p.heading < 0)):
		p.heading = -p.heading
	p.s = clampf(p.s, 0.0, p.path.length)
	var c := p.path.pos_at(p.s)
	var side := _dodge_at(p.path, p.dodge, p.s)
	var room := _room_at(p.path, p.s)
	side = clampf(side, room.x, room.y)
	var pd := p.path.dir_at(p.s)
	var at := _guard_pet(p, Vector2(c.x - pd.y * side, c.z + pd.x * side))
	p.pos = Vector3(at.x, c.y, at.y)
	p.root.transform = Transform3D(Basis(Vector3.UP, p.yaw), p.pos)
	_advance_pet(p, dt)


func _spot_gap(p: Pet, ds: float) -> float:
	var c := p.path.pos_at(clampf(p.s + ds, 0.0, p.path.length))
	return Vector2(c.x - p.threat.x, c.z - p.threat.z).length_squared()


func _guard_pet(p: Pet, at: Vector2) -> Vector2:
	if _wall_hit(at, PET_MARGIN - 0.03) < 0:
		p.wall_slide = false
		return at
	if not p.wall_slide:
		p.wall_slide = true
		stats["wall_clips_prevented"] += 1
		stats["runtime_pushouts"] += 1
	return _push_out(at, PET_MARGIN)


func _next_pet_act(p: Pet) -> void:
	var roll := _rng.randf()
	p.paw_up = _rng.randf() < 0.4
	if p.act != PetAct.MOVE and roll < 0.62:
		p.act = PetAct.MOVE
		p.act_t = _rng.randf_range(5.0, 12.0)
		p.stalk = p.model.is_cat and _rng.randf() < 0.45
		if _rng.randf() < 0.3:
			p.heading = -p.heading
	elif p.model.is_cat:
		p.act = PetAct.SIT if roll < 0.35 else (PetAct.GROOM if roll < 0.75 else PetAct.LOOK)
		p.act_t = _rng.randf_range(4.0, 9.0) if p.act != PetAct.LOOK else _rng.randf_range(1.5, 3.5)
	else:
		p.act = PetAct.SNIFF if roll < 0.45 else (PetAct.SIT if roll < 0.75 else PetAct.LOOK)
		p.act_t = _rng.randf_range(2.0, 4.5) if p.act != PetAct.SIT else _rng.randf_range(4.0, 9.0)


func _leash_hand(n: CityNPC) -> Vector3:
	## The walker's right hand, in the frame of the walker's body.
	if n.skeleton != null and n.bone_idx.has("Hand_R"):
		return n.pivot.transform * (n.skeleton.get_bone_global_pose(int(n.bone_idx["Hand_R"])).origin * n.size)
	return n.pivot.transform * ((SHOULDER + Vector3(0.0, -UPPER_ARM * cos(0.34) - FOREARM * cos(0.84), -UPPER_ARM * sin(0.34) - FOREARM * sin(0.84))) * n.size)


func _step_leash_dog(n: CityNPC, dt: float) -> void:
	## A dog with its own position and mind, tied to its owner by 1.9 m of leash.
	var p := n.pet
	var owner_at := Vector2(n.body.position.x, n.body.position.z)
	var d := Vector2(-sin(n.yaw), -cos(n.yaw))
	var lane := Vector2.ZERO          # owner's sidewalk line abreast of the owner
	var room := Vector2(-WALL_OPEN, WALL_OPEN)
	if n.path != null:
		d = n.path.dir_at(n.s)
		var c := n.path.pos_at(n.s)
		lane = Vector2(c.x, c.z)
	else:
		lane = owner_at
	var rt := Vector2(-d.y, d.x)
	var facing := float(n.heading) if n.path != null else 1.0
	var at := Vector2(p.pos.x, p.pos.z)
	var snap := not p.placed or at.distance_squared_to(owner_at) > 4.5 * 4.5
	n.still_t = n.still_t + dt if n.cur_speed < 0.08 else 0.0

	# What the dog wants: forward (along d) and sideways (along rt) from its owner.
	var ahead := (DOG_AHEAD + sin((_time + p.mood) * 0.6) * 0.08) * facing
	var side := DOG_RIGHT * facing
	var top := 2.9
	var stay := false
	if _pet_fear(p, dt):
		var flee := at - Vector2(p.threat.x, p.threat.z)
		flee = flee.normalized() if flee.length_squared() > 0.01 else rt
		if p.act == PetAct.ALERT:
			stay = n.cur_speed < 0.5
		else:
			ahead = flee.dot(d) * (LEASH_LEN - 0.25)
			side = flee.dot(rt) * (LEASH_LEN - 0.25)
			top = 4.4
	else:
		p.act_t -= dt
		if n.still_t > 0.7:
			# The owner has stopped: sit and wait, with a sniff or a look around now and then.
			if p.act == PetAct.MOVE or p.act_t <= 0.0:
				var roll := _rng.randf()
				p.act = PetAct.SIT if p.act == PetAct.MOVE or roll < 0.6 else (PetAct.SNIFF if roll < 0.85 else PetAct.LOOK)
				p.act_t = _rng.randf_range(3.5, 8.0) if p.act == PetAct.SIT else _rng.randf_range(1.5, 3.0)
			stay = true
		elif p.act == PetAct.SNIFF:
			stay = true
			if p.act_t <= 0.0 or (at - owner_at).length() > LEASH_LEN - 0.12:
				p.act = PetAct.MOVE
				p.act_t = _rng.randf_range(6.0, 15.0)
		elif p.act != PetAct.MOVE or p.act_t <= 0.0:
			p.act = PetAct.SNIFF if p.act == PetAct.MOVE and n.cur_speed < 2.0 else PetAct.MOVE
			p.act_t = _rng.randf_range(0.9, 1.9) if p.act == PetAct.SNIFF else _rng.randf_range(6.0, 15.0)
		var owner_face := n.body.position + Vector3.UP * 1.5
		if p.act == PetAct.SIT and sin((_time + p.mood) * 0.45) > 0.1:
			_pet_look(p, owner_face)
		elif _player_pos.is_finite() and p.pos.distance_squared_to(_player_pos) < 4.0 * 4.0 and p.act != PetAct.SNIFF:
			_pet_look(p, _player_pos)
		else:
			_pet_idle_gaze(p)
		p.tilt = move_toward(p.tilt, sin(_time * 0.6 + p.mood) if p.act == PetAct.SIT else 0.0, dt * 1.5)

	var goal := owner_at + d * ahead + rt * side
	if n.path != null:
		# Stay on the pavement: clear of the walls on one side and of the curb on the other.
		var s_goal := clampf(n.s + ahead, 0.0, n.path.length)
		room = _room_at(n.path, s_goal)
		var c := n.path.pos_at(s_goal)
		var cd := n.path.dir_at(s_goal)
		var crt := Vector2(-cd.y, cd.x)
		var lat := (owner_at - lane).dot(rt) + side
		lat = clampf(clampf(lat, -PET_CURB, PET_CURB), room.x, room.y)
		goal = Vector2(c.x, c.z) + crt * lat
		if absf(ahead - (s_goal - n.s)) > 0.01:
			goal += cd * (ahead - (s_goal - n.s)) * 0.5
	if stay and (at - owner_at).length() < LEASH_LEN:
		goal = at
	var vel := Vector2.ZERO
	if snap:
		at = goal
		p.yaw = atan2(-d.x * facing, -d.y * facing)
		p.placed = true
		p.vel = Vector2.ZERO
	else:
		var gap := goal - at
		# Keep pace with the owner, plus whatever closes the gap.
		vel = gap * 3.2
		if not stay and n.cur_speed > 0.05 and p.act == PetAct.MOVE:
			vel += d * facing * n.cur_speed
		vel = vel.limit_length(top)
		if gap.length() < 0.10 and n.cur_speed < 0.08:
			vel = Vector2.ZERO
		if p.sit > 0.2:
			vel = Vector2.ZERO      # on its haunches: get up first
		p.vel = p.vel.move_toward(vel, (14.0 if p.act == PetAct.FLEE else 6.5) * dt)
		at += p.vel * dt
		# Around the owner's legs, not through them.
		var off := at - owner_at
		if off.length() < 0.42:
			at = owner_at + (off.normalized() if off.length() > 0.01 else rt * facing) * 0.42
		off = at - owner_at
		if off.length() > LEASH_LEN:
			at = owner_at + off.normalized() * LEASH_LEN
	at = _guard_pet(p, at)
	var moved := 0.0 if snap or dt <= 0.0 else Vector2(p.pos.x, p.pos.z).distance_to(at) / dt
	p.speed = lerpf(p.speed, minf(moved, 5.0), minf(dt * 12.0, 1.0))
	if p.speed < 0.05:
		p.speed = 0.0
	var step := p.vel if p.vel.length_squared() > 0.09 else d * facing
	if p.speed > 0.15 or p.sit < 0.1 and n.still_t <= 0.0:
		var spin := 9.0 if p.act == PetAct.FLEE else 5.5
		p.yaw = rotate_toward(p.yaw, atan2(-step.x, -step.y), spin * dt)

	# Follow the slope of the pavement under the dog instead of the walker's height.
	var y := n.body.position.y
	var slope := 0.0
	if n.path != null:
		var s_dog := n.s + (at - owner_at).dot(d)
		var nose_dir := Vector2(-sin(p.yaw), -cos(p.yaw)).dot(d)
		y = n.path.pos_at(clampf(s_dog, 0.0, n.path.length)).y
		slope = atan2(n.path.pos_at(clampf(s_dog + 0.3 * nose_dir, 0.0, n.path.length)).y - y, 0.3)
	p.pos = Vector3(at.x, y, at.y)
	_advance_pet(p, dt)
	_pose_pet(p)
	p.root.transform = n.body.transform.affine_inverse() * Transform3D(Basis.from_euler(Vector3(slope, p.yaw, 0.0)), p.pos)

	# The leash runs taut from the hand to the collar.
	n.leash.visible = not n.injured
	if n.leash.visible:
		var a := _leash_hand(n)
		var c := p.root.transform * (p.collar * p.size)
		var span := c - a
		var len_m := maxf(span.length(), 0.05)
		var up := span / len_m
		var x := up.cross(Vector3.FORWARD if absf(up.z) < 0.9 else Vector3.RIGHT).normalized()
		n.leash.transform = Transform3D(Basis(x, up * len_m, x.cross(up)), (a + c) * 0.5)


# --- Ground crows -----------------------------------------------------------------------------------------------

func _step_crow(c: GroundCrow, dt: float, eye: Vector3) -> void:
	c.t += dt
	var k := clampf(c.t / maxf(c.dur, 0.01), 0.0, 1.0)
	var at := c.pos
	var pitch := 0.0
	var head := 0.0
	var spread := 0.0
	var flap := 0.0
	match c.act:
		CrowDo.PECK:
			# Three quick jabs at the grass.
			var jab := pow(absf(sin(k * PI * 3.0)), 0.7)
			pitch = -0.52 * jab
			head = -0.75 * jab
		CrowDo.HOP:
			at = c.from.lerp(c.to, k)
			at.y += sin(k * PI) * 0.075
			pitch = 0.14 * cos(k * PI)
		CrowDo.FLUTTER:
			spread = sin(k * PI)
			flap = sin(c.t * 30.0) * 0.75
			at.y += sin(k * PI) * 0.16
		CrowDo.FLY:
			spread = clampf(sin(k * PI) * 3.0, 0.0, 1.0)
			flap = sin(c.t * 26.0) * 0.85
			at = c.from.lerp(c.to, smoothstep(0.0, 1.0, k))
			at.y += sin(k * PI) * 1.1
			pitch = 0.30 * cos(k * PI)
		_:
			head = sin(_time * 1.7 + c.points[0].x) * 0.14
	if c.t >= c.dur:
		if c.act == CrowDo.HOP or c.act == CrowDo.FLY:
			c.pos = c.to
			at = c.pos
		_next_crow_act(c)
	# Take off when somebody walks right up to it.
	if c.act != CrowDo.FLY and eye.distance_squared_to(c.pos + Vector3(0.0, 1.5, 0.0)) < 3.4 * 3.4:
		var best := c.points[0]
		for p in c.points:
			if p.distance_squared_to(eye) > best.distance_squared_to(eye):
				best = p
		if best.distance_squared_to(c.pos) > 1.0:
			_crow_go(c, best, CrowDo.FLY, clampf(best.distance_to(c.pos) / 5.0, 0.7, 1.8))
			at = c.pos
	c.pitch = lerpf(c.pitch, pitch, minf(dt * 22.0, 1.0))
	c.spread = spread
	c.root.transform = Transform3D(Basis.from_euler(Vector3(c.pitch, c.yaw, 0.0)), at)
	if c.rig.head != null:
		c.rig.head.rotation = Vector3(head, sin(_time * 0.9 + c.points[0].z) * 0.5 * (1.0 if c.act == CrowDo.IDLE else 0.1), 0.0)
	_crow_wing(c.rig.wing_l, -1.0, spread, flap)
	_crow_wing(c.rig.wing_r, 1.0, spread, flap)


func _crow_wing(w: Node3D, side: float, spread: float, flap: float) -> void:
	## Folded wings lie along the body. Opening one turns it out sideways and lays its broad face level.
	if w != null:
		w.basis = Basis(Vector3.BACK, side * flap * spread) * Basis(Vector3.UP, side * 1.45 * spread) \
			* Basis(Vector3.BACK, side * 1.45 * spread) * Basis.from_scale(Vector3(1.0, 1.0 + 0.5 * spread, 1.0 + 0.7 * spread))


func _crow_go(c: GroundCrow, to: Vector3, act: CrowDo, dur: float) -> void:
	c.act = act
	c.t = 0.0
	c.dur = dur
	c.from = c.pos
	c.to = to
	c.yaw = atan2(-(to.x - c.pos.x), -(to.z - c.pos.z))


func _next_crow_act(c: GroundCrow) -> void:
	c.t = 0.0
	var roll := _rng.randf()
	if roll < 0.40:
		# Hop toward one of the baked landing points, ~0.3 m at a time.
		var goal := c.points[_rng.randi_range(0, c.points.size() - 1)]
		var d := c.pos.distance_to(goal)
		if d > 0.15:
			_crow_go(c, c.pos.lerp(goal, minf(0.32 / d, 1.0)), CrowDo.HOP, 0.24)
			return
	if roll < 0.72:
		c.act = CrowDo.PECK
		c.dur = _rng.randf_range(0.9, 1.5)
	elif roll < 0.78:
		c.act = CrowDo.FLUTTER
		c.dur = _rng.randf_range(0.6, 1.0)
	else:
		c.act = CrowDo.IDLE
		c.dur = _rng.randf_range(0.5, 2.4)


# --- V11 Dynamic Pedestrian Bubble Streaming & GTA Interactive NPCs ---------------------------------------------

func _exit_tree() -> void:
	## V15-NPC-NIGHT-PERF-FIX clean release of pooled Label3D bubbles, ragdoll physics bodies/joints,
	## impact audio players and shared tinted materials so no Mesh/Material/Body RIDs leak on scene teardown.
	for entry: Dictionary in _bubble_pool:
		var old_lbl := entry.get("label") as Label3D
		if old_lbl != null and is_instance_valid(old_lbl):
			old_lbl.queue_free()
	_bubble_pool.clear()
	_active_bubbles = 0
	for inc in _incidents:
		inc.members.clear()
	_incidents.clear()
	for n in npcs:                     # these hold each other
		n.guardian = null
		n.ward = null
		if n.trauma != null:
			n.trauma.incident = null
			n.trauma.aid = null
			n.trauma.blood = null
			n.trauma = null
	for b in _blood:
		b.owner = null
		if is_instance_valid(b.node):
			b.node.queue_free()
	_blood.clear()
	_sleeves.clear()
	_tag_meshes.clear()
	_stain_mat = null
	_gauze_mat = null
	_strap_mat = null
	_splint_mesh = null
	_slot_ball = null
	_ground_ray = null
	for rg in _active_ragdolls.duplicate():
		if rg != null and rg.root != null and is_instance_valid(rg.root):
			rg.root.queue_free()
	for rg in _frozen_ragdolls.duplicate():
		if rg != null and rg.root != null and is_instance_valid(rg.root):
			rg.root.queue_free()
	_active_ragdolls.clear()
	_frozen_ragdolls.clear()
	for p in _impact_audio_pool:
		if p != null and is_instance_valid(p):
			p.queue_free()
	_impact_audio_pool.clear()
	_mats.clear()
	_scenes.clear()
	_citizen_models.clear()
	_umbrella_grips.clear()
	_citizens_loaded = false
	_bystander_phone_mesh = null
	_bystander_phone_mat = null
	_phone_mesh = null
	_leash_mesh = null
	_thud_wav = null
	_gasp_wav = null
	_horn_wav = null
	_bark_wav = null
	_pet_models.clear()
	_path_room.clear()
	_path_signals.clear()
	_player_ref = null
	_motion_lib = null
	_ragdoll_phys_mat = null


func _build_bubble_pool() -> void:
	for entry: Dictionary in _bubble_pool:
		var old_lbl := entry.get("label") as Label3D
		if old_lbl != null and is_instance_valid(old_lbl):
			old_lbl.queue_free()
	_bubble_pool.clear()
	var pill_tex := _make_pill_texture()
	for i in range(BUBBLE_POOL_SIZE):
		var lbl := Label3D.new()
		lbl.name = "NPCSpeechBubble_%d" % i
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		lbl.font_size = 28
		lbl.pixel_size = 0.0046
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		lbl.width = 560.0
		lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		lbl.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
		# V15-NPC-NIGHT-PERF-FIX crisp pill readability: warm readable text, crisp dark subtle outline so
		# "OH GOD! CALL 911!!" labels never blend grey-on-asphalt on rainy Portland nights.
		lbl.modulate = BUBBLE_TEXT
		lbl.outline_modulate = BUBBLE_OUTLINE
		lbl.outline_size = BUBBLE_OUTLINE_SIZE
		lbl.visibility_range_end = 56.0
		lbl.visible = false
		add_child(lbl)
		var pill := MeshInstance3D.new()
		pill.name = "Pill"
		pill.mesh = QuadMesh.new()
		var pmat := StandardMaterial3D.new()
		pmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		pmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		pmat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
		pmat.albedo_texture = pill_tex
		pmat.albedo_color = BUBBLE_PILL
		pmat.render_priority = lbl.outline_render_priority - 1      # behind the outline and the text
		pill.material_override = pmat
		pill.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pill.visibility_range_end = lbl.visibility_range_end
		lbl.add_child(pill)
		_bubble_pool.append({"label": lbl, "pill": pill, "height": 0.2, "owner": null, "timer": 0.0, "max_time": BUBBLE_DURATION})


func _make_pill_texture() -> ImageTexture:
	## White rounded rectangle with soft edges, tinted and stretched behind each label.
	const W := 128
	const H := 40
	const R := 12.0
	var img := Image.create_empty(W, H, false, Image.FORMAT_RGBA8)
	for y in range(H):
		for x in range(W):
			var q := Vector2(absf(x + 0.5 - W * 0.5) - (W * 0.5 - R), absf(y + 0.5 - H * 0.5) - (H * 0.5 - R))
			var d := q.max(Vector2.ZERO).length() + minf(maxf(q.x, q.y), 0.0) - R
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, clampf(-d, 0.0, 1.0)))
	return ImageTexture.create_from_image(img)


func _bubble_anchor(n: CityNPC) -> Vector3:
	## Over the head of someone standing, just above the torso of someone down.
	if not n.injured:
		return n.body.position + Vector3(0.0, 2.08 * n.tall, 0.0)
	if n.trauma != null and n.ragdoll == null:
		return _trauma_anchor(n) + Vector3(0.0, 0.98 if _trauma_anchor(n).y > n.body.position.y + 0.5 else 0.90, 0.0)
	var rg := n.ragdoll
	if rg != null and is_instance_valid(rg.torso):
		return rg.torso.global_position + Vector3(0.0, BUBBLE_LIFT_INJURED, 0.0)
	# The ragdoll is gone but the body still lies where it put it
	return n.body.transform * Vector3(0.0, 1.16 * n.stature, 0.0) + Vector3(0.0, BUBBLE_LIFT_INJURED, 0.0)


func _layout_bubbles() -> void:
	## Places every live label. Injured people's labels go first, lowest; any label crowding a placed one moves up over it.
	var placed: Array[Dictionary] = []
	for injured_pass: bool in [true, false]:
		for entry: Dictionary in _bubble_pool:
			var n := entry["owner"] as CityNPC
			if n == null or n.injured != injured_pass or not is_instance_valid(n.body):
				continue
			var at := _bubble_anchor(n)
			var h := float(entry["height"])
			var moved := true
			while moved:
				moved = false
				for o: Dictionary in placed:
					var op: Vector3 = o["at"]
					if Vector2(op.x - at.x, op.z - at.z).length() < BUBBLE_CROWD_DIST \
							and at.y < op.y + float(o["h"]) + 0.05 and op.y < at.y + h + 0.05:
						at.y = op.y + float(o["h"]) + 0.06
						moved = true
			placed.append({"at": at, "h": h})
			(entry["label"] as Label3D).position = at


func _show_speech_bubble(n: CityNPC, text: String, duration: float = BUBBLE_DURATION) -> void:
	if _bubble_pool.is_empty() or n == null:
		return
	var chosen: Dictionary = {}
	for entry: Dictionary in _bubble_pool:
		if entry["owner"] == n:
			chosen = entry
			break
	if chosen.is_empty():
		for entry: Dictionary in _bubble_pool:
			if entry["owner"] == null or float(entry["timer"]) <= 0.0:
				chosen = entry
				break
	if chosen.is_empty():
		chosen = _bubble_pool[0]
		for entry: Dictionary in _bubble_pool:
			if float(entry["timer"]) < float(chosen["timer"]):
				chosen = entry
	var prev_owner := chosen["owner"] as CityNPC
	if prev_owner != null and prev_owner != n and prev_owner.bubble_label == chosen["label"]:
		prev_owner.bubble_label = null
	var lbl := chosen["label"] as Label3D
	chosen["owner"] = n
	chosen["timer"] = duration
	chosen["max_time"] = duration
	_active_bubbles = BUBBLE_POOL_SIZE
	n.bubble_label = lbl
	lbl.text = "%s: \"%s\"" % [n.npc_name, text]
	lbl.modulate = BUBBLE_TEXT
	lbl.outline_modulate = BUBBLE_OUTLINE
	var font := lbl.font if lbl.font != null else ThemeDB.fallback_font
	var px := font.get_multiline_string_size(lbl.text, HORIZONTAL_ALIGNMENT_CENTER, lbl.width, lbl.font_size)
	var pill_size := (px + Vector2(36.0, 20.0)) * lbl.pixel_size
	var pill := chosen["pill"] as MeshInstance3D
	(pill.mesh as QuadMesh).size = pill_size
	(pill.mesh as QuadMesh).center_offset = Vector3(0.0, px.y * 0.5 * lbl.pixel_size, 0.0)      # the text stands on the label's origin
	(pill.material_override as StandardMaterial3D).albedo_color = BUBBLE_PILL
	chosen["height"] = pill_size.y
	_layout_bubbles()
	lbl.visible = true


func _update_speech_bubbles(delta: float) -> void:
	if _active_bubbles <= 0:
		return
	var live := 0
	for entry: Dictionary in _bubble_pool:
		var t := float(entry["timer"])
		if t <= 0.0:
			continue
		var lbl := entry["label"] as Label3D
		var owner := entry["owner"] as CityNPC
		t -= delta
		entry["timer"] = t
		if t <= 0.0 or owner == null or owner.ride == Ride.ABOARD or not is_instance_valid(owner.body):
			entry["timer"] = 0.0
			entry["owner"] = null
			if owner != null and owner.bubble_label == lbl:
				owner.bubble_label = null
			lbl.visible = false
			continue
		live += 1
		var alpha := clampf(t / BUBBLE_FADE_TIME, 0.0, 1.0)
		lbl.modulate = Color(BUBBLE_TEXT.r, BUBBLE_TEXT.g, BUBBLE_TEXT.b, alpha)
		lbl.outline_modulate = Color(BUBBLE_OUTLINE.r, BUBBLE_OUTLINE.g, BUBBLE_OUTLINE.b, BUBBLE_OUTLINE.a * alpha)
		((entry["pill"] as MeshInstance3D).material_override as StandardMaterial3D).albedo_color = Color(BUBBLE_PILL, BUBBLE_PILL.a * alpha)
	_active_bubbles = live
	if live > 0:
		_layout_bubbles()


func _step_npc_reaction(n: CityNPC, dt: float) -> void:
	match n.react_mode:
		1:  # Chatting with player
			n.talk_timer -= dt
			n.wave_timer = maxf(0.0, n.wave_timer - dt)
			n.cur_speed = move_toward(n.cur_speed, 0.0, 6.0 * dt)
			if n.mobility != Mobility.STROLLER:        # a look over the shoulder will do
				n.yaw = rotate_toward(n.yaw, n.react_yaw, _turn_rate(n, 5.5) * dt)
			if n.talk_timer <= 0.0:
				n.react_mode = 0
				n.paused = false
		2:  # Stepping/jogging briskly back along safe sidewalk away from emergency
			n.react_timer -= dt
			n.wave_timer = maxf(0.0, n.wave_timer - dt)
			if n.path == null:
				n.cur_speed = 0.0
				if n.react_timer <= 0.0:
					_release_bystander(n)
				return
			var p := n.path.pos_at(n.s)
			var d_away := Vector2(p.x - n.evac_from.x, p.z - n.evac_from.z).length()
			var evac_spd := clampf(maxf(n.speed * 1.9, 2.95), 2.85, 3.4) if n.evac_is_manual else maxf(n.speed * 1.48, 2.15)
			if n.mobility != Mobility.FOOT:
				evac_spd = MOBILITY_PACE[n.mobility][2]
			if n.code3_yield:
				n.cur_speed = 0.0
			else:
				n.cur_speed = move_toward(n.cur_speed, evac_spd, 7.0 * dt)
			var want := _travel_yaw(n)
			var err := wrapf(want - n.yaw, -PI, PI)
			var turn := _turn_rate(n, 6.5) * dt
			n.yaw = wrapf(n.yaw + clampf(err, -turn, turn), -PI, PI)
			var stride := n.cur_speed * clampf(cos(err), 0.30 if n.mobility == Mobility.FOOT else 0.0, 1.0)
			n.s += stride * dt * float(n.heading)
			n.phase = fposmod(n.phase + stride * dt * PI / (1.15 * n.stature), TAU * 64.0)
			n.lat = move_toward(n.lat, _keep_right(n, false), 0.8 * dt)
			var at_end := (n.s >= n.s_hi - 0.3 and n.heading > 0) or (n.s <= n.s_lo + 0.3 and n.heading < 0)
			n.s = clampf(n.s, n.s_lo, n.s_hi)
			if at_end and n.evac_is_manual and d_away < 30.5:
				if _transfer_evac_patrol(n, n.evac_from, n.evac_target_dist):
					at_end = false
			if d_away >= n.evac_target_dist or n.react_timer <= 0.0 or at_end:
				n.cur_speed = 0.0
				n.cough_step_done = true
				n.react_mode = 3
				n.react_timer = 18.0 if n.evac_is_manual else maxf(EMERGENCY_AUTO_CLEAR_SEC - _emergency_alert_age, 14.0)
				var cur_p := n.path.pos_at(n.s)
				var to_em := Vector2(n.evac_from.x - cur_p.x, n.evac_from.z - cur_p.z)
				if to_em.length_squared() > 0.01:
					n.react_yaw = atan2(-to_em.x, -to_em.y)
				_set_bystander_phone_visible(n, (not n.evac_is_manual) and n.bystander_act == BystanderAct.FILM_PHONE)
		3:  # Standing on the 14-26 m viewing ring facing the incident (film / point-talk / cover-mouth)
			n.react_timer -= dt
			n.cur_speed = move_toward(n.cur_speed, 0.0, 5.0 * dt)
			n.yaw = rotate_toward(n.yaw, n.react_yaw, _turn_rate(n, 4.5) * dt)
			if n.react_timer <= 0.0:
				_release_bystander(n)
		4:  # Walking casually along safe sidewalk into the 14-26 m viewing ring (film / point-talk bystanders)
			n.react_timer -= dt
			if n.path == null:
				n.cur_speed = 0.0
				n.react_mode = 3
				return
			var p := n.path.pos_at(n.s)
			var d2 := Vector2(p.x - n.evac_from.x, p.z - n.evac_from.z).length_squared()
			var d := sqrt(d2)
			var stop_r := maxf(n.evac_target_dist, BYSTANDER_RING_MIN + 1.0)
			var getting_farther := d2 > n.prev_approach_d2 + 0.02
			n.prev_approach_d2 = d2
			var at_end := (n.s >= n.s_hi - 0.3 and n.heading > 0) or (n.s <= n.s_lo + 0.3 and n.heading < 0)
			if d <= stop_r or getting_farther or at_end or n.react_timer <= 0.0:
				n.cur_speed = 0.0
				n.react_mode = 3
				n.react_timer = maxf(EMERGENCY_AUTO_CLEAR_SEC - _emergency_alert_age, 14.0)
				var to_em := Vector2(n.evac_from.x - p.x, n.evac_from.z - p.z)
				if to_em.length_squared() > 0.01:
					n.react_yaw = atan2(-to_em.x, -to_em.y)
				_set_bystander_phone_visible(n, n.bystander_act == BystanderAct.FILM_PHONE)
			else:
				n.cur_speed = move_toward(n.cur_speed, n.speed * 1.12, 4.5 * dt)
				var want := _travel_yaw(n)
				var err := wrapf(want - n.yaw, -PI, PI)
				var turn := _turn_rate(n, 5.0) * dt
				n.yaw = wrapf(n.yaw + clampf(err, -turn, turn), -PI, PI)
				var stride := n.cur_speed * clampf(cos(err), 0.25 if n.mobility == Mobility.FOOT else 0.0, 1.0)
				n.s = clampf(n.s + stride * dt * float(n.heading), n.s_lo, n.s_hi)
				n.phase = fposmod(n.phase + stride * dt * PI / (n.step_len * n.stature), TAU * 64.0)
				n.lat = move_toward(n.lat, _keep_right(n, false), 0.65 * dt)
		_:
			_release_bystander(n)


func _release_bystander(n: CityNPC) -> void:
	n.react_mode = 0
	n.bystander_act = BystanderAct.NONE
	n.evac_is_manual = false
	n.cough_step_done = false
	n.react_timer = 0.0
	n.prev_approach_d2 = INF
	n.paused = false
	_set_bystander_phone_visible(n, false)
	if n.ride == Ride.WAIT and n.stop != null and n.slot >= 0:
		n.ride = Ride.RETURN


func _pick_away_heading(n: CityNPC, hazard: Vector3) -> int:
	if n.path == null:
		return 1
	var h2 := Vector2(hazard.x, hazard.z)
	var p_fwd := n.path.pos_at(clampf(n.s + 4.0, n.s_lo, n.s_hi))
	var p_bwd := n.path.pos_at(clampf(n.s - 4.0, n.s_lo, n.s_hi))
	var d_fwd := Vector2(p_fwd.x, p_fwd.z).distance_squared_to(h2)
	var d_bwd := Vector2(p_bwd.x, p_bwd.z).distance_squared_to(h2)
	return 1 if d_fwd >= d_bwd else -1


func _pick_best_evac_heading(n: CityNPC, hazard: Vector3, target_dist: float) -> int:
	## Picks the sidewalk direction that actually reaches the 30+ m safe perimeter instead of dead-ending at a corner!
	if n.path == null:
		return 1
	var h2 := Vector2(hazard.x, hazard.z)
	var p_hi := n.path.pos_at(n.s_hi)
	var p_lo := n.path.pos_at(n.s_lo)
	var max_fwd := Vector2(p_hi.x, p_hi.z).distance_to(h2)
	var max_bwd := Vector2(p_lo.x, p_lo.z).distance_to(h2)
	var away := _pick_away_heading(n, hazard)
	var max_away := max_fwd if away > 0 else max_bwd
	var max_other := max_bwd if away > 0 else max_fwd
	if max_away >= target_dist:
		return away
	if max_other > max_away + 4.0:
		return -away
	return away


func _transfer_evac_patrol(n: CityNPC, hazard: Vector3, target_dist: float) -> bool:
	## If an evacuated bystander reaches the end of a short sidewalk block while still < 30 m from hazard,
	## smoothly hop onto a nearby continuing sidewalk patrol that leads past the 30+ m perimeter.
	if _stream_patrols.is_empty():
		return false
	var cur := n.path.pos_at(n.s)
	var c2 := Vector2(cur.x, cur.z)
	var h2 := Vector2(hazard.x, hazard.z)
	var best_sp: Dictionary = {}
	var best_s := 0.0
	var best_head := 1
	var best_score := -INF
	for sp: Dictionary in _stream_patrols:
		var path: TrafficManager.LanePath = sp["path"]
		if path == n.path:
			continue
		var box: Rect2 = sp["bbox"]
		if not box.grow(16.0).has_point(c2):
			continue
		var near_i := -1
		var near_d2 := 16.0 * 16.0
		for i in range(0, path.pts.size(), 2):
			var d2 := Vector2(path.pts[i].x, path.pts[i].z).distance_squared_to(c2)
			if d2 < near_d2:
				near_d2 = d2
				near_i = i
		if near_i < 0:
			continue
		var s_here := clampf(path.cum[near_i], 0.6, path.length - 0.6)
		var d_hi := Vector2(path.pos_at(path.length - 0.6).x, path.pos_at(path.length - 0.6).z).distance_to(h2)
		var d_lo := Vector2(path.pos_at(0.6).x, path.pos_at(0.6).z).distance_to(h2)
		var reach := maxf(d_hi, d_lo)
		if reach < target_dist * 0.9:
			continue
		var score := reach - sqrt(near_d2) * 1.5
		if score > best_score:
			best_score = score
			best_sp = sp
			best_s = s_here
			best_head = 1 if d_hi >= d_lo else -1
	if best_sp.is_empty():
		return false
	if n.others != null:
		n.others.erase(n)
	var new_path: TrafficManager.LanePath = best_sp["path"]
	var new_grp: Array = best_sp["group"]
	n.path = new_path
	n.dodge = best_sp["dodge"]
	n.others = new_grp
	n.s_lo = _end_gap(n)
	n.s_hi = new_path.length - n.s_lo
	n.s = best_s
	n.heading = best_head
	if not new_grp.has(n):
		new_grp.append(n)
	return true


func _pick_toward_heading(n: CityNPC, hazard: Vector3) -> int:
	return -_pick_away_heading(n, hazard)


func _stream_pedestrian_bubble(dt: float, focus: Vector3, force: bool = false) -> int:
	## Amortized camera-bubble recycling (~1.4 s cadence, max 3 distant walkers/dog-walkers relocated per pass)
	## so every neighborhood across the 4 km x 4 km city has lively sidewalks at zero extra draw cost.
	if not force:
		_stream_accum += dt
		if _stream_accum < PED_STREAM_INTERVAL:
			return 0
		_stream_accum = 0.0
	if npcs.is_empty() or _stream_patrols.is_empty():
		return 0
	var focus2 := Vector2(focus.x, focus.z)
	var near_cnt := get_npc_count_near(focus, PED_STREAM_MAX_DIST)
	if near_cnt >= PED_BUBBLE_TARGET:
		return 0

	# Collect distant non-riding, non-interacting WALKER / DOG_WALKER NPCs (> 300 m from camera).
	var eligible: Array = []
	var far2 := PED_STREAM_FAR_DIST * PED_STREAM_FAR_DIST
	for n in npcs:
		if n.ride != Ride.NONE or n.react_mode != 0 or n.talk_timer > 0.0 or n.injured or n.dive_timer > 0.0 or n.social_role == SocialRole.CHAT_DUO:
			continue
		if n.kind != Kind.WALKER and n.kind != Kind.DOG_WALKER or n.is_child:
			continue                        # children stay near their school, or come with their grown-up
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		var d2 := Vector2(p.x, p.z).distance_squared_to(focus2)
		if d2 > far2:
			eligible.append([d2, n])
	if eligible.is_empty():
		return 0
	eligible.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))

	# Find valid sidewalk patrols with segments in [85, 210] m of camera.
	var cands: Array[Dictionary] = []
	for sp: Dictionary in _stream_patrols:
		var box: Rect2 = sp["bbox"]
		if not box.grow(PED_STREAM_MAX_DIST + 10.0).has_point(focus2):
			continue
		var path: TrafficManager.LanePath = sp["path"]
		var slots := PackedFloat32Array()
		var n_pts := path.pts.size()
		var step := 2 if n_pts > 36 else 1
		for i in range(1, n_pts - 1, step):
			var s_val := path.cum[i]
			if s_val < 1.5 or s_val > path.length - 1.5:
				continue
			var d := Vector2(path.pts[i].x, path.pts[i].z).distance_to(focus2)
			if d >= PED_STREAM_MIN_DIST and d <= PED_STREAM_MAX_DIST:
				slots.append(s_val)
		if slots.is_empty():
			continue
		var grp: Array = sp["group"]
		var score := (500.0 if grp.size() < 3 else 0.0) - float(grp.size()) * 40.0 + _rng.randf_range(0.0, 15.0)
		cands.append({"patrol": sp, "slots": slots, "score": score})
	if cands.is_empty():
		return 0
	cands.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))

	var relocated := 0
	for item: Array in eligible:
		if relocated >= PED_STREAM_MAX_PER_PASS or near_cnt >= PED_BUBBLE_TARGET:
			break
		var n: CityNPC = item[1]
		var chosen_cand: Dictionary = cands[relocated % cands.size()]
		var sp: Dictionary = chosen_cand["patrol"]
		var path: TrafficManager.LanePath = sp["path"]
		var slots: PackedFloat32Array = chosen_cand["slots"]
		var grp: Array = sp["group"]
		var placed := false
		var start_i := _rng.randi_range(0, slots.size() - 1)
		for k in range(mini(slots.size(), 12)):
			var s_pick := slots[(start_i + k * 2) % slots.size()]
			var p_pick := path.pos_at(s_pick)
			var p2 := Vector2(p_pick.x, p_pick.z)
			if p2.distance_to(focus2) < PED_STREAM_MIN_DIST:
				continue
			var clear := true
			for o in grp:
				if o is CityNPC and o != n:
					var op := (o as CityNPC).body.position
					if Vector2(op.x, op.z).distance_squared_to(p2) < 3.5 * 3.5:
						clear = false
						break
			if not clear:
				continue
			if n.others != null:
				n.others.erase(n)
			n.path = path
			n.dodge = sp["dodge"]
			n.others = grp
			n.s_lo = _end_gap(n)
			n.s_hi = path.length - n.s_lo
			n.s = clampf(s_pick, n.s_lo, n.s_hi)
			n.heading = 1 if _rng.randf() < 0.5 else -1
			n.cur_speed = n.speed
			n.paused = false
			n.lat_target = _keep_right(n, false)
			n.lat = n.lat_target
			n.yaw = _travel_yaw(n)
			if not grp.has(n):
				grp.append(n)
			n.rig.tier = -1
			if n.dog_rig != null:
				n.dog_rig.tier = -1
			_place(n)
			_bring_ward(n)
			relocated += 1
			_stream_relocated_total += 1
			near_cnt += 1
			placed = true
			break
		if not placed:
			continue
	return relocated


func stream_pedestrians_around(focus_pos: Vector3) -> int:
	## Runs one immediate sidewalk bubble streaming pass around `focus_pos`.
	return _stream_pedestrian_bubble(PED_STREAM_INTERVAL, focus_pos, true)


func get_npc_count_near(center: Vector3, radius: float = 220.0) -> int:
	## Count active (non-ABOARD) pedestrian NPCs within horizontal `radius` metres of `center`.
	var r2 := radius * radius
	var c2 := Vector2(center.x, center.z)
	var count := 0
	for n in npcs:
		if n.ride == Ride.ABOARD or n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		if Vector2(p.x, p.z).distance_squared_to(c2) <= r2:
			count += 1
	return count


func get_nearest_interactable_npc(player_pos: Vector3, max_dist: float = 3.3) -> Dictionary:
	## Finds the closest on-foot NPC within `max_dist` metres for [E] Talk / Warn / Evacuate / ALS First Aid.
	## Excludes TriMet riders currently ABOARD.
	var best: CityNPC = null
	var best_d2 := INF
	var best_pos := Vector3.ZERO
	for n in npcs:
		if n.ride == Ride.ABOARD or n.ride == Ride.BOARD or n.ride == Ride.ALIGHT:
			continue
		if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
			continue
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		if n.trauma != null:
			p = _trauma_anchor(n)
		elif n.injured:
			if n.ragdoll != null and n.ragdoll.torso != null and is_instance_valid(n.ragdoll.torso):
				p = n.ragdoll.torso.global_position
			elif n.body.is_inside_tree():
				p = n.body.global_transform * Vector3(0.0, 0.95 * n.stature, 0.0)
		if absf(p.y - player_pos.y) > 2.6:
			continue
		var d2 := Vector2(p.x - player_pos.x, p.z - player_pos.z).distance_squared_to(Vector2.ZERO)
		if d2 > max_dist * max_dist:
			continue
		if n.trauma != null:
			# The worst hurt come first; those already treated last.
			d2 += 100.0 if n.trauma.treated else {"RED": -40.0, "YELLOW": -20.0, "GREEN": 0.0}[n.trauma.triage]
		if d2 <= best_d2:
			best_d2 = d2
			best = n
			best_pos = p
	if best == null:
		return {"found": false, "npc_id": -1, "node": null, "pos": Vector3.ZERO, "name": "", "prompt": ""}
	if best.injured:
		return {
			"found": true,
			"npc_id": best.npc_id,
			"node": best.body,
			"pos": best_pos,
			"name": best.npc_name,
			"prompt": _trauma_prompt(best) if best.trauma != null else "[E] Render ALS First Aid to %s (Injured)" % best.npc_name,
		}
	var near_em := (_emergency_active or (_active_emergency_pos.is_finite() and _emergency_alert_age < EMERGENCY_AUTO_CLEAR_SEC)) \
		and _active_emergency_pos.is_finite() \
		and Vector2(best_pos.x - _active_emergency_pos.x, best_pos.z - _active_emergency_pos.z).length() <= 65.0
	if not near_em and (best.react_mode >= 2 or best.bystander_act != BystanderAct.NONE):
		near_em = true
	var prompt := "[E] Warn / Evacuate %s" % best.npc_name if near_em \
		else "[E] Talk to %s (%s)" % [best.npc_name, best.persona]
	return {
		"found": true,
		"npc_id": best.npc_id,
		"node": best.body,
		"pos": best_pos,
		"name": best.npc_name,
		"prompt": prompt,
	}


func interact_with_npc(player_pos: Vector3, context: Dictionary = {}) -> Dictionary:
	## GTA-style [E] interaction: renders ALS first aid to injured citizens, turns healthy NPC smoothly
	## toward player to chat with 3D speech bubble, OR triggers brisk 30+ m evacuation jog near emergencies!
	var max_dist := float(context.get("max_dist", 3.6))
	var info := get_nearest_interactable_npc(player_pos, max_dist)
	if not bool(info.get("found", false)):
		return {"did": "", "npc_name": "", "line": "", "node": null}
	var idx := int(info["npc_id"])
	if idx < 0 or idx >= npcs.size():
		return {"did": "", "npc_name": "", "line": "", "node": null}
	var n := npcs[idx]
	var npos: Vector3 = info["pos"]

	# V15-B5: Firefighter renders immediate ALS first aid & stabilizes ragdolled/injured civilian!
	if n.trauma != null:
		return _treat_trauma(n)
	if n.injured:
		_stabilize_injured_npc(n)
		var ems_line := "Ugh... thank you, Station 9! I'm breathing okay now — appreciate the fast aid!"
		_show_speech_bubble(n, ems_line, BUBBLE_DURATION + 1.0)
		return {"did": "ems_stabilized", "npc_name": n.npc_name, "line": ems_line, "node": n.body}

	var em_active := bool(context.get("emergency_active", false))
	var em_pos: Vector3 = context.get("emergency_pos", Vector3.INF) if context.has("emergency_pos") else _active_emergency_pos
	if not em_active and _active_emergency_pos.is_finite() and (_emergency_active or _emergency_alert_age < EMERGENCY_AUTO_CLEAR_SEC):
		em_active = true
		em_pos = _active_emergency_pos
	if not em_active and (n.react_mode >= 2 or n.bystander_act != BystanderAct.NONE):
		em_active = true
		em_pos = n.evac_from if n.evac_from.is_finite() else player_pos
	var call_type := str(context.get("call_type", "")).to_lower()
	var equipped_tool := str(context.get("equipped_tool", "")).to_lower()

	var cur_d := Vector2(npos.x - em_pos.x, npos.z - em_pos.z).length() if em_pos.is_finite() else INF
	var should_evac := em_active and em_pos.is_finite() and cur_d <= 65.0

	if should_evac:
		if n.guardian != null and not n.guardian.injured:
			n = n.guardian                  # the child goes where they go
		_active_emergency_pos = em_pos
		_emergency_alert_age = 0.0
		_emergency_active = true
		# Release bus-stop wait slot cleanly so an evacuated commuter jogs away instead of snapping back!
		if n.ride == Ride.WAIT and n.stop != null:
			if n.slot >= 0 and n.slot < n.stop.slots.size() and n.stop.slots[n.slot] == n:
				n.stop.slots[n.slot] = null
			n.slot = -1
			n.ride = Ride.STROLL
			if not n.stop.group.has(n):
				n.stop.group.append(n)
		n.react_mode = 2
		n.evac_from = em_pos
		n.evac_is_manual = true
		n.bystander_act = BystanderAct.NONE
		_set_bystander_phone_visible(n, false)
		n.evac_target_dist = clampf(maxf(MANUAL_EVAC_MIN_DIST, cur_d + 16.0), MANUAL_EVAC_MIN_DIST, 48.0)
		n.react_timer = 18.0
		n.talk_timer = 0.0
		n.wave_timer = 0.8
		n.paused = false
		n.heading = _pick_best_evac_heading(n, em_pos, n.evac_target_dist)
		var line := _pick_evac_dialogue(n, call_type)
		_show_speech_bubble(n, line, BUBBLE_DURATION)
		return {"did": "evacuated", "npc_name": n.npc_name, "line": line, "node": n.body}

	var to_player := Vector2(player_pos.x - npos.x, player_pos.z - npos.z)
	if to_player.length_squared() > 0.001:
		n.react_yaw = atan2(-to_player.x, -to_player.y)
	n.react_mode = 1
	n.talk_timer = 3.8
	n.wave_timer = 2.2
	n.cur_speed = 0.0
	if n.guardian != null and n.guardian.react_mode == 0 and not n.guardian.injured:
		# So does whoever holds the other hand.
		n.guardian.react_mode = 1
		n.guardian.talk_timer = n.talk_timer
		n.guardian.react_yaw = n.react_yaw
	_set_bystander_phone_visible(n, false)
	var line := _pick_chat_dialogue(n, npos, equipped_tool, context)
	_show_speech_bubble(n, line, BUBBLE_DURATION)
	return {"did": "talked", "npc_name": n.npc_name, "line": line, "node": n.body}


func alert_npcs_near_emergency(center: Vector3, radius: float = 48.0, evacuate_radius: float = 24.0) -> int:
	## V12 Cinematic Emergency Bystander Behavior:
	## Pedestrians within 45 m (or `radius`) stay safely back on a 14-26 m sidewalk viewing ring
	## (strictly off asphalt & outside building footprints), turn to face the incident, and adopt
	## realistic Portland bystander reactions (~45% filming on glowing smartphone, ~30% pointing/talking,
	## ~25% covering mouth/coughing or hurrying a few steps back from smoke)!
	_active_emergency_pos = center
	_emergency_alert_age = 0.0
	_emergency_active = true
	_emergency_alert_radius = maxf(radius, BYSTANDER_ALERT_RADIUS)
	var c2 := Vector2(center.x, center.z)
	var alerted := 0
	var bubbled := 0
	for n in npcs:
		if n.ride == Ride.ABOARD or n.ride == Ride.BOARD or n.ride == Ride.ALIGHT or n.injured:
			continue
		if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
			continue
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		var d := Vector2(p.x, p.z).distance_to(c2)
		if d > radius:
			continue
		alerted += 1
		if n.guardian != null:
			continue                        # stays with the grown-up
		_enroll_emergency_bystander(n, p, center, d, evacuate_radius)
		if bubbled < 2:
			_show_speech_bubble(n, _pick_bystander_dialogue(n), 4.0)
			bubbled += 1
	return alerted


func clear_emergency_alert() -> int:
	## Smoothly releases all emergency bystanders back to normal walking, dog-walking & TriMet bus-boarding,
	## hiding all glowing smartphones and clearing emergency alert timers.
	_emergency_active = false
	_active_emergency_pos = Vector3.INF
	_emergency_alert_age = 999.0
	var released := 0
	for n in npcs:
		if n.react_mode >= 2 or n.bystander_act != BystanderAct.NONE \
				or (n.bystander_phone != null and is_instance_valid(n.bystander_phone) and n.bystander_phone.visible):
			_release_bystander(n)
			released += 1
	return released


func get_emergency_bystander_stats() -> Dictionary:
	var counts := {
		"active": _emergency_active,
		"age_sec": _emergency_alert_age,
		"total_bystanders": 0,
		"filming": 0,
		"pointing": 0,
		"coughing": 0,
		"phones_visible": 0,
		"retreating": 0,
		"watching": 0,
	}
	for n in npcs:
		if n.react_mode < 2 or n.bystander_act == BystanderAct.NONE:
			continue
		counts["total_bystanders"] = int(counts["total_bystanders"]) + 1
		if n.react_mode == 2:
			counts["retreating"] = int(counts["retreating"]) + 1
		elif n.react_mode == 3:
			counts["watching"] = int(counts["watching"]) + 1
		match n.bystander_act:
			BystanderAct.FILM_PHONE: counts["filming"] = int(counts["filming"]) + 1
			BystanderAct.POINT_TALK: counts["pointing"] = int(counts["pointing"]) + 1
			BystanderAct.COUGH_RETREAT: counts["coughing"] = int(counts["coughing"]) + 1
		if n.bystander_phone != null and is_instance_valid(n.bystander_phone) and n.bystander_phone.visible:
			counts["phones_visible"] = int(counts["phones_visible"]) + 1
	return counts


func _scan_new_emergency_bystanders() -> void:
	if not _emergency_active or not _active_emergency_pos.is_finite():
		return
	var r := minf(_emergency_alert_radius, BYSTANDER_ALERT_RADIUS)
	var r2 := r * r
	var c2 := Vector2(_active_emergency_pos.x, _active_emergency_pos.z)
	for n in npcs:
		if n.react_mode != 0 or n.ride != Ride.NONE or n.guardian != null or n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.position
		var d2 := Vector2(p.x - c2.x, p.z - c2.y).length_squared()
		if d2 <= r2:
			_enroll_emergency_bystander(n, p, _active_emergency_pos, sqrt(d2), BYSTANDER_RING_MAX)


func _enroll_emergency_bystander(n: CityNPC, p: Vector3, center: Vector3, dist: float, _evacuate_radius: float) -> void:
	# Deterministic well-mixed Portland bystander reaction split: 45% film, 30% point/talk, 25% cough/step-back
	# Stride +7 mod 20 interleaves all 3 behaviors evenly across even small 4-8 person sidewalk crowds!
	var bucket := (n.npc_id * 7 + 3) % 20
	if bucket < 9:
		n.bystander_act = BystanderAct.FILM_PHONE
	elif bucket < 15:
		n.bystander_act = BystanderAct.POINT_TALK
	else:
		n.bystander_act = BystanderAct.COUGH_RETREAT
	if n.bystander_act == BystanderAct.FILM_PHONE and not _can_film(n):
		n.bystander_act = BystanderAct.POINT_TALK

	var rel_from := Vector2(p.x - center.x, p.z - center.z)
	var downwind := rel_from.length_squared() > 0.25 and rel_from.normalized().dot(SMOKE_WIND_DIR) > 0.25

	var ring_target := 15.5 + float(n.npc_id % 7) * 1.25  # 15.5 .. 23.0 m viewing ring
	if n.bystander_act == BystanderAct.COUGH_RETREAT:
		ring_target = 20.5 + float(n.npc_id % 5) * 1.25   # 20.5 .. 25.5 m outer ring
		if downwind or dist < 20.0:
			ring_target = clampf(maxf(dist + 4.5, 21.5), 20.0, BYSTANDER_RING_MAX)

	n.evac_from = center
	n.evac_is_manual = false
	n.evac_target_dist = clampf(ring_target, BYSTANDER_RING_MIN, BYSTANDER_RING_MAX)
	n.talk_timer = 0.0
	n.cough_step_done = false
	n.prev_approach_d2 = dist * dist

	var to_c := Vector2(center.x - p.x, center.z - p.z)
	if to_c.length_squared() > 0.001:
		n.react_yaw = atan2(-to_c.x, -to_c.y)

	# Too close (< 14 m) or coughing bystander close/downwind to smoke: step briskly back onto 14-26 m ring!
	if dist < BYSTANDER_RING_MIN or (n.bystander_act == BystanderAct.COUGH_RETREAT and dist < n.evac_target_dist - 0.6):
		n.react_mode = 2
		n.react_timer = 14.0
		n.heading = _pick_away_heading(n, center)
		_set_bystander_phone_visible(n, false)
	elif dist <= BYSTANDER_RING_MAX or n.bystander_act == BystanderAct.COUGH_RETREAT or n.ride != Ride.NONE:
		# Safely inside the 14-26 m viewing ring (or commuter staying at stop): turn & react immediately!
		n.react_mode = 3
		n.react_timer = maxf(EMERGENCY_AUTO_CLEAR_SEC - _emergency_alert_age, 18.0)
		n.cur_speed = 0.0
		_set_bystander_phone_visible(n, n.bystander_act == BystanderAct.FILM_PHONE)
	else:
		# Between 26 m and 45 m: film/point bystanders stroll slightly closer toward the 14-26 m ring along their sidewalk!
		n.react_mode = 4
		n.react_timer = 5.5
		n.heading = _pick_toward_heading(n, center)
		_set_bystander_phone_visible(n, false)


func _can_film(n: CityNPC) -> bool:
	## Both hands free, and old enough to have a phone.
	return n.mobility == Mobility.FOOT and not n.is_child


func _pick_bystander_dialogue(n: CityNPC) -> String:
	_line_counter += 1
	var lines: Array[String] = []
	match n.bystander_act:
		BystanderAct.FILM_PHONE:
			lines = [
				"Whoa, Engine 9 rolled up fast — getting this on video from back here!",
				"Sending this clip to the neighborhood group chat, stay safe Station 9!",
				"Look at those flames! Keeping clear of the hoses while I film!",
			]
		BystanderAct.POINT_TALK:
			lines = [
				"Look over there! Smoke's pouring out of the second floor!",
				"Hey, Portland Fire's already pulling lines — give them room!",
				"Did you see Engine 9 come up Chavez? Hope everyone got out safe!",
			]
		BystanderAct.COUGH_RETREAT:
			lines = [
				"*cough* That smoke's drifting right onto the sidewalk — stepping back!",
				"Whoa, thick smoke! Covering my face and backing up past the corner!",
				"*cough* Moving upwind out of the haze — thanks, Portland Fire!",
			]
		_:
			return _pick_evac_dialogue(n, "emergency")
	return lines[(n.npc_id + _line_counter) % lines.size()]


func _pick_evac_dialogue(n: CityNPC, call_type: String) -> String:
	_line_counter += 1
	var lines: Array[String] = []
	if "gas" in call_type or "leak" in call_type or "hazmat" in call_type:
		lines = [
			"Whoa, I smell gas too — clearing the block right now!",
			"Copy that, Engine 9! Getting upwind away from the leak!",
			"Moving back past the corner — stay safe out there!",
		]
	elif "crash" in call_type or "mvc" in call_type or "extrication" in call_type:
		lines = [
			"Giving you room for the jaws — heading down the sidewalk!",
			"That crash looked bad! Clearing the intersection for you!",
			"On it, firefighter — stepping well back from the wreckage!",
		]
	elif "fire" in call_type or "smoke" in call_type:
		lines = [
			"That smoke is thick! Getting clear of your hose lines now!",
			"Heading down the block — thanks for getting here fast, Station 9!",
			"Clearing out right now! Hope everyone made it out okay!",
		]
	else:
		lines = [
			"Got it — clearing the sidewalk so Engine 9 has room!",
			"Stepping way back right now! Be safe, Portland Fire!",
			"Copy that — moving down the block out of your way!",
		]
	if n.is_child:
		lines = [
			"Okay firefighter! I'm going back to the corner right now!",
			"Stop, look, and get far away! We learned that at school!",
			"Is that a real emergency? I'm going, I'm going!",
		]
	elif n.ward != null or n.mobility == Mobility.STROLLER:
		lines.append("Come on sweetie, we're giving the firefighters lots of room!")
	elif n.mobility == Mobility.CANE:
		lines.append("I'm moving, dear, just not very fast! Be careful in there!")
	elif n.mobility == Mobility.MANUAL_CHAIR or n.mobility == Mobility.POWER_CHAIR:
		lines.append("Rolling out of your way! Keep that curb ramp clear for me?")
	if n.dog != null:
		lines.append("Come on buddy, let's jog clear of the scene for the firefighters!")
	return lines[(n.npc_id + _line_counter) % lines.size()]


func _pick_chat_dialogue(n: CityNPC, npos: Vector3, equipped_tool: String, context: Dictionary) -> String:
	_line_counter += 1
	var wx: WeatherLightingController = null
	if traffic_ref != null and traffic_ref.weather_ref != null:
		wx = traffic_ref.weather_ref
	elif engine9_ref != null and engine9_ref.weather_ctrl != null:
		wx = engine9_ref.weather_ctrl
	var is_rain := bool(context.get("is_rain", false)) or (wx != null and (wx.weather == WeatherLightingController.Weather.RAIN or wx.rain_intensity > 0.25))
	var is_night := bool(context.get("is_night", false)) or (wx != null and wx.night_factor > 0.45)
	var e9_near := engine9_ref != null and is_instance_valid(engine9_ref) and (engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position).distance_to(npos) < 28.0

	var pool: Array[String] = []
	if n.is_child:
		pool = [
			"Whoa, a real firefighter! Can I see the fire truck?",
			"I want to drive Engine 9 when I grow up!",
			"Do you slide down the pole every time?",
			"We practiced stop, drop and roll at school today!",
		]
		return pool[(n.npc_id + _line_counter) % pool.size()]
	pool.append_array(_own_lines(n))
	if equipped_tool != "":
		if "pike" in equipped_tool:
			pool.append("Whoa, six-foot pike pole! Hope you don't have to pull any ceilings today.")
		elif "axe" in equipped_tool or "halligan" in equipped_tool:
			pool.append("Serious irons you're carrying — Station 9 never messes around!")
		elif "hose" in equipped_tool:
			pool.append("Ready to lay line! Just yell if you need us off the sidewalk.")
	if n.dog != null:
		pool.append("My pup always perks up when Engine 9 rolls down Chavez!")
		pool.append("Just a quick loop around the block before the Portland drizzle picks up.")
	if is_rain:
		pool.append("Classic Eastside rain — good thing nobody in Portland owns an umbrella.")
		pool.append("Stay dry out there! Slick streets on Hawthorne tonight.")
	if is_night:
		pool.append("Quiet night over here on the Eastside — appreciate Station 9 holding it down!")
		pool.append("Those Engine 9 strobes light up half of Sunnyside after dark.")
	if e9_near:
		pool.append("Engine 9 is looking sharp today! Love seeing the Pierce rig out on Chavez.")
		pool.append("Hey Station 9! Thanks for watching out for the neighborhood.")
	if n.kind == Kind.WAITING:
		pool.append("Waiting on TriMet — swear the 75 always shows up two minutes after I check.")
		pool.append("Heading down Hawthorne once the bus pulls in. Have a safe shift!")
	elif n.kind == Kind.JOGGER:
		pool.append("Trying to beat my Mt. Tabor stair loop PR — stay safe out there!")
		pool.append("Great air for a run through Laurelhurst today! Keep up the good work!")
	if pool.is_empty():
		pool = [
			"Hey Station 9! Grabbing coffee over on Hawthorne — hope it's a quiet shift.",
			"Morning! Always glad to see Portland Fire out in Sunnyside.",
			"Chavez traffic's wild today — glad you guys have Opticom on those lights!",
			"Appreciate everything Engine 9 does for Southeast Portland!",
			"Just walking over toward Belmont — stay safe if the tones drop!",
		]
	return pool[(n.npc_id + _line_counter) % pool.size()]


func _own_lines(n: CityNPC) -> Array[String]:
	## Small talk that only this kind of person makes.
	var lines: Array[String] = []
	if n.ward != null:
		lines.append("We're off to the library. This one asks me about your truck every single day!")
	if n.dyed != "" and n.archetype == CITIZEN_ALT_MODEL:
		lines.append("Thanks! Did the %s myself, over the bathtub." % n.dyed.to_lower().replace("_", " "))
	match n.archetype:
		CITIZEN_STROLLER_MODEL:
			lines.append("She finally fell asleep, and then you hit the siren. No, no, it's fine!")
			lines.append("Laurelhurst Park loop, third lap. Whatever gets us to nap time!")
		CITIZEN_ELDERLY_MODEL:
			lines.append("I've lived off Hawthorne since 1968. Your station had the old rigs back then.")
			lines.append("My doctor says walk every day, so here I am. Lovely to see you, dear.")
		CITIZEN_WHEELCHAIR_MODEL:
			lines.append("New curb ramps on 39th are great. Hawthorne hill is still a workout!")
			lines.append("Racing the 14 to the next stop. I usually win.")
		CITIZEN_POWERCHAIR_MODEL:
			lines.append("Full battery and no rain. Perfect day to cruise down to Belmont.")
			lines.append("Top speed six miles an hour. Don't write me a ticket!")
		CITIZEN_PLUS_MODEL:
			lines.append("There's a new cart pod on Division. You should bring the whole crew.")
		CITIZEN_ALT_MODEL:
			lines.append("Playing a basement show off Belmont tonight. Totally up to fire code. Mostly.")
			lines.append("Station 9 should do a zine. I'd trade you for one.")
	return lines


# --- V15-B5 Portland Social AI, Skeleton3D Animation, Weather Umbrellas & Jolt Ragdolls -----------------

func _assign_portland_social_roles() -> void:
	## Assigns rich Portland sidewalk life: paired idle chatters (idle_chat_a + idle_chat_b),
	## texting walkers (walk_phone), storefront window shoppers (window_shop), TriMet bench sitters (sit_bench), and
	## what everybody else is up to: coffee (~22% of walkers), groceries (~16%, more near the markets), or a brisk commute (~20%).
	for b in bus_stops:
		if not b.slots.is_empty() and b.slots[0] != null:
			var sitter := b.slots[0]
			sitter.social_role = SocialRole.BENCH_SIT
			sitter.phone = false

	# Pair up nearby sidewalk walkers into natural facing conversation duos along Hawthorne/Belmont/Chavez
	var paired_ids: Dictionary = {}
	var pair_count := 0
	for i in range(npcs.size()):
		if pair_count >= 12:
			break
		var a := npcs[i]
		if not _sociable(a) or a.path == null or paired_ids.has(a.npc_id):
			continue
		if a.others.size() < 4 or (a.npc_id % 9) != 0:
			continue
		for o_v: Variant in a.others:
			var b := o_v as CityNPC
			if b == null or b == a or not _sociable(b) or paired_ids.has(b.npc_id):
				continue
			var s_mid := clampf(a.s, a.s_lo + 2.0, a.s_hi - 2.0)
			a.s = s_mid
			b.s = clampf(s_mid + 1.25, b.s_lo + 0.8, b.s_hi - 0.8)
			a.lat = 0.42
			b.lat = 0.42
			a.lat_target = 0.42
			b.lat_target = 0.42
			var pa := a.path.pos_at(a.s)
			var pb := b.path.pos_at(b.s)
			var ab := Vector2(pb.x - pa.x, pb.z - pa.z)
			if ab.length_squared() < 0.04:
				continue
			a.social_role = SocialRole.CHAT_DUO
			b.social_role = SocialRole.CHAT_DUO
			a.social_paused = true
			b.social_paused = true
			a.chat_partner = b
			b.chat_partner = a
			a.chat_is_speaker = true
			b.chat_is_speaker = false
			a.social_timer = _rng.randf_range(7.0, 12.0)
			b.social_timer = a.social_timer
			a.social_yaw = atan2(-ab.x, -ab.y)
			b.social_yaw = atan2(ab.x, ab.y)
			a.yaw = a.social_yaw
			b.yaw = b.social_yaw
			a.cur_speed = 0.0
			b.cur_speed = 0.0
			paired_ids[a.npc_id] = true
			paired_ids[b.npc_id] = true
			pair_count += 1
			break

	# Assign texting walkers (walk_phone) and storefront window shoppers (window_shop)
	for n in npcs:
		if not _sociable(n) or n.social_role != SocialRole.ROAM:
			continue
		var r := _rng.randf()
		if r < 0.24:
			n.social_role = SocialRole.WALK_PHONE
			n.speed = _rng.randf_range(0.95, 1.15)
			n.cur_speed = n.speed
		elif r < 0.40:
			n.social_role = SocialRole.WINDOW_SHOP
			n.social_paused = _rng.randf() < 0.28
			n.social_timer = _rng.randf_range(5.0, 13.0)
			if n.social_paused and n.path != null:
				var d := n.path.dir_at(n.s)
				var face_shop := Vector2(-d.y, d.x) * (1.0 if (n.npc_id % 2 == 0) else -1.0)
				n.social_yaw = atan2(-face_shop.x, -face_shop.y)
				n.yaw = n.social_yaw
				n.cur_speed = 0.0
		# Roamers are 60% of the walkers & window shoppers 16%, hence the larger shares here.
		if n.social_role == SocialRole.ROAM and _style_rng.randf() < 0.33:
			_set_street_life(n, StreetLife.BRISK)
		elif n.social_role != SocialRole.WALK_PHONE:
			var groceries := 0.34 if _near_market(n) else 0.20
			var h := _style_rng.randf()
			if h < groceries:
				_set_street_life(n, StreetLife.GROCERIES)
			elif h < groceries + 0.39:
				_set_street_life(n, StreetLife.COFFEE)


func _sociable(n: CityNPC) -> bool:
	## Free to stop for a chat, a phone or a shop window: on foot, grown up, and without a child in tow.
	return n.kind == Kind.WALKER and n.ride == Ride.NONE and n.mobility == Mobility.FOOT and not n.is_child and n.ward == null


func _near_market(n: CityNPC) -> bool:
	if n.path == null:
		return false
	var z := n.path.pos_at(n.s).z
	for band in MARKET_Z_BANDS:
		if z >= band.x and z <= band.y:
			return true
	return false


func _set_street_life(n: CityNPC, life: StreetLife) -> void:
	n.street = life
	match life:
		StreetLife.BRISK:
			n.speed = _style_rng.randf_range(1.6, 1.8)
			n.step_len = 0.94
		StreetLife.COFFEE:
			n.speed = _style_rng.randf_range(1.15, 1.40)
		StreetLife.GROCERIES:
			n.speed = _style_rng.randf_range(1.05, 1.30)
	if n.cur_speed > 0.0:
		n.cur_speed = n.speed


func _step_social_behavior(n: CityNPC, dt: float) -> void:
	if n.react_mode != 0 or n.dive_timer > 0.0 or n.code3_yield:
		if n.social_role == SocialRole.CHAT_DUO:
			n.social_paused = false
		return
	match n.social_role:
		SocialRole.CHAT_DUO:
			if n.chat_partner == null or n.chat_partner.injured or n.chat_partner.react_mode != 0 or n.chat_partner.dive_timer > 0.0:
				n.social_role = SocialRole.ROAM
				n.social_paused = false
				n.chat_partner = null
				return
			n.social_paused = true
			n.social_timer -= dt
			if n.social_timer <= 0.0:
				n.social_timer = _rng.randf_range(7.0, 12.0)
				n.chat_is_speaker = not n.chat_is_speaker
				if n.chat_partner != null:
					n.chat_partner.chat_is_speaker = not n.chat_is_speaker
					n.chat_partner.social_timer = n.social_timer
		SocialRole.WINDOW_SHOP:
			n.social_timer -= dt
			if n.social_timer <= 0.0:
				n.social_paused = not n.social_paused
				if n.social_paused and n.path != null:
					n.social_timer = _rng.randf_range(6.0, 10.5)
					var d := n.path.dir_at(n.s)
					var shop_dir := Vector2(-d.y, d.x) * (1.0 if (n.npc_id % 2 == 0) else -1.0)
					n.social_yaw = atan2(-shop_dir.x, -shop_dir.y)
				else:
					n.social_timer = _rng.randf_range(12.0, 22.0)
		_:
			pass


func _umbrella_wanted(n: CityNPC) -> bool:
	## In the rain, for those who own one. Within three seconds or so, not everybody at once.
	if not n.has_umbrella or n.mesh_umbrella == null or n.injured or n.dive_timer > 0.0:
		return false
	return _is_raining == (_weather_t >= float(n.npc_id % 16) * 0.2)


func _checks_phone(n: CityNPC) -> bool:
	## Now and then while standing about; those who have n.phone most of the time.
	if n.mesh_smartphone == null or n.dog != null or n.code3_watch or _umbrella_wanted(n):
		return false
	return fposmod(_time + n.mood * 1.7, 19.0) < (13.0 if n.phone else 5.0)


func _select_citizen_clip(n: CityNPC) -> String:
	if n.mobility == Mobility.MANUAL_CHAIR or n.mobility == Mobility.POWER_CHAIR:
		return _pick_clip(MOBILITY_CLIPS[n.mobility], "sit_bench")
	if n.dive_timer > 0.0:
		return "dive_dodge"
	if _on_bench(n):
		return "sit_bench"
	if n.react_mode == 2 and n.mobility != Mobility.FOOT:
		return _own_gait(n)
	if n.react_mode == 2:
		return "flee_sprint" if (n.evac_is_manual or n.cur_speed > 2.1) else "jog"
	if n.siren_cover:
		return "cover_ears_siren"
	if n.react_mode == 3:
		match n.bystander_act:
			BystanderAct.FILM_PHONE:
				return "film_emergency"
			BystanderAct.COUGH_RETREAT:
				return _pick_clip("idle_smoke_cough", "cover_ears_siren")
			BystanderAct.POINT_TALK:
				return "idle_chat_a"
			_:
				return "idle_chat_b"
	if n.react_mode == 1:
		return "idle_chat_a"
	if n.ride == Ride.WAIT:
		if n.social_role == SocialRole.BENCH_SIT:
			return "sit_bench"
		# Not walk_phone as a fallback: its legs would march on the spot.
		return _pick_clip("idle_phone_check", "window_shop") if _checks_phone(n) else "idle_chat_b"
	if n.social_role == SocialRole.CHAT_DUO and n.social_paused:
		return "idle_chat_a" if n.chat_is_speaker else "idle_chat_b"
	if n.social_role == SocialRole.WINDOW_SHOP and n.social_paused:
		return _pick_clip("idle_phone_check", "window_shop") if _checks_phone(n) else "window_shop"
	if n.cur_speed < 0.08:
		return "idle_chat_b"
	if n.kind == Kind.JOGGER:
		return "jog"
	if n.mobility != Mobility.FOOT:
		return _own_gait(n)
	if n.is_child and n.cur_speed > 1.7:
		return "jog"                       # catching up
	if _umbrella_wanted(n):
		# Should the model carry it in the other hand than the clip, a plain walk with the arm laid over it looks right.
		return _pick_clip("walk_umbrella_rain", "walk_casual") if _umbrella_grip(n)[0] == _umbrella_clip_side else "walk_casual"
	if n.social_role == SocialRole.WALK_PHONE:
		return "walk_phone"
	match n.street:
		StreetLife.COFFEE:
			if n.mesh_coffee != null and _is_daytime:
				return _pick_clip("walk_coffee", "walk_casual")
		StreetLife.GROCERIES:
			if n.mesh_grocery != null:
				return _pick_clip("walk_groceries", "walk_casual")
		StreetLife.BRISK:
			return _pick_clip("walk_brisk", "walk_casual")
	return "walk_casual"


func _own_gait(n: CityNPC) -> String:
	return _pick_clip(MOBILITY_CLIPS[n.mobility], "walk_casual")


func play_npc_clip(n: CityNPC, clip_name: String, blend_sec: float = ANIM_BLEND_SEC) -> bool:
	## Crossfades a Skeleton3D citizen smoothly into any loaded clip of npc_motion_clips.json. One walk cycle takes over from
	## another at the same point of the stride, so the feet do not shuffle.
	if n == null or n.anim_player == null or not n.anim_player.has_animation(clip_name):
		return false
	if n.current_clip != clip_name or (clip_name == "dive_dodge" and not n.anim_player.is_playing()):
		var use_blend := 0.0 if n.current_clip == "" else blend_sec
		var stride := -1.0
		if GAIT_CLIPS.has(clip_name) and GAIT_CLIPS.has(n.current_clip) and n.anim_player.is_playing():
			stride = n.anim_player.current_animation_position / maxf(n.anim_player.current_animation_length, 0.05) * float(_clip_strides.get(n.current_clip, 1))
		n.anim_player.play(clip_name, use_blend)
		if stride >= 0.0:
			var strides := int(_clip_strides.get(clip_name, 1))
			n.anim_player.seek((fposmod(stride, 1.0) + float(n.npc_id % strides)) / float(strides) * n.anim_player.get_animation(clip_name).length)
		if n.current_clip == "" and clip_name != "dive_dodge":
			var anim := n.anim_player.get_animation(clip_name)
			if anim != null and anim.length > 0.05:
				n.anim_player.seek(fposmod(n.mood * 0.37, anim.length), true)
		n.current_clip = clip_name
	return true


func _update_skeleton_animation(n: CityNPC, dt: float, d2_eye: float = INF) -> void:
	## d2_eye: squared camera distance. Glances & footing on slopes are worked out inside SKEL_LOD0_DIST only.
	if n.skeleton == null or n.anim_player == null:
		return
	var target := _select_citizen_clip(n)
	play_npc_clip(n, target, 0.08 if target == "dive_dodge" else ANIM_BLEND_SEC)

	# Speed-match locomotion playback so feet plant cleanly on Portland sidewalks
	var spd_scale := 1.0
	if CLIP_SPEEDS.has(target):
		# A child's legs are shorter than the clip's: the same speed takes more steps.
		var ratio := n.cur_speed / (float(_clip_speed.get(target, CLIP_SPEEDS[target])) * n.rig_scale)
		if target == "jog":
			spd_scale = clampf(ratio, 0.72, 1.35)
		elif target == "flee_sprint":
			spd_scale = clampf(ratio, 0.75, 1.35)
		elif target == "electric_chair_drive":
			spd_scale = 1.0                 # a hand on the stick & a look around, rolling or not
		elif target == "wheelchair_push":
			spd_scale = _push_rate(n, ratio, dt)
		else:
			spd_scale = clampf(ratio, 0.65, 1.45)
	n.anim_player.speed_scale = spd_scale
	n.anim_player.advance(maxf(dt, 0.0))
	n.pivot.position = Vector3.ZERO
	n.pivot.rotation = Vector3.ZERO

	var near := d2_eye <= SKEL_LOD0_DIST * SKEL_LOD0_DIST
	_level_footing(n, target, dt, near)
	_update_gear(n, target, dt)
	_update_props(n, target, dt)
	_update_head_look(n, target, dt, near)


func _push_rate(n: CityNPC, ratio: float, dt: float) -> float:
	## The arms push in time with the wheels. Once the chair stands still they finish the stroke and rest on the rims.
	if n.cur_speed > 0.12 or n.anim_player.current_animation != "wheelchair_push":
		return clampf(ratio, 0.65, 1.45)
	var half := n.anim_player.current_animation_length * 0.5
	var left := fposmod(half * 2.0 * CHAIR_REST_AT - n.anim_player.current_animation_position, half)
	if left < 0.004 or left > half - 0.02:
		return 0.0
	return minf(0.8, left / maxf(dt, 0.001))


func _update_gear(n: CityNPC, target: String, dt: float) -> void:
	## Wheels that turn as far as they roll, and the cane.
	if n.cur_speed > 0.0:
		for i in range(n.wheels.size()):
			n.wheels[i].rotation.x = wrapf(n.wheels[i].rotation.x - n.cur_speed * dt / (n.wheel_radii[i] * n.stature), -PI, PI)
	if n.mesh_cane == null:
		return
	n.mesh_cane.visible = CANE_CLIPS.has(target)
	var resting := n.mesh_cane.visible and target != "walk_elderly_cane"
	n.cane_hold = move_toward(n.cane_hold, 1.0 if resting else 0.0, 4.5 * dt)
	if n.cane_hold > 0.0:
		_lay_arm(n, "cane", n.cane_hold)


func _lay_arm(n: CityNPC, held: String, weight: float) -> void:
	## One arm of _held_arms over the clip.
	var arm: Dictionary = _held_arms.get(held, {})
	for bone: String in arm:
		if n.bone_idx.has(bone):
			var i := int(n.bone_idx[bone])
			n.skeleton.set_bone_pose_rotation(i, n.skeleton.get_bone_pose_rotation(i).slerp(arm[bone], weight))


func _update_props(n: CityNPC, target: String, dt: float) -> void:
	## Phone, umbrella, cup & shopping bag. The umbrella needs a hand, so it puts the other two away.
	if n.mesh_smartphone != null:
		n.mesh_smartphone.visible = target == "walk_phone" or target == "film_emergency" or target == "idle_phone_check" \
			or (target == "window_shop" and _checks_phone(n))
	var umbrella := _umbrella_wanted(n) and not NO_UMBRELLA_CLIPS.has(target)
	n.umbrella_raise = move_toward(n.umbrella_raise, 1.0 if umbrella else 0.0, 4.0 * dt)
	if n.mesh_umbrella != null:
		n.mesh_umbrella.visible = n.umbrella_raise > 0.4 and not NO_UMBRELLA_CLIPS.has(target)
	var lay_over := n.umbrella_raise > 0.0 and target != "walk_umbrella_rain" and not NO_UMBRELLA_CLIPS.has(target)
	n.umbrella_hold = move_toward(n.umbrella_hold, n.umbrella_raise if lay_over else 0.0, 4.5 * dt)
	if n.umbrella_hold > 0.0:
		_apply_umbrella_pose(n, smoothstep(0.0, 1.0, n.umbrella_hold))
	var hands_free := n.umbrella_raise < 0.4 and CARRY_CLIPS.has(target) and not (n.mesh_smartphone != null and n.mesh_smartphone.visible)
	var cup := hands_free and n.mesh_coffee != null and n.street == StreetLife.COFFEE and _is_daytime
	var bag := hands_free and n.mesh_grocery != null and n.street == StreetLife.GROCERIES
	if n.mesh_coffee != null:
		n.mesh_coffee.visible = cup
	if n.mesh_grocery != null:
		n.mesh_grocery.visible = bag
	# Standing with a cup: the clip has to be told to keep it level.
	var carry := "walk_coffee" if n.street == StreetLife.COFFEE else "walk_groceries"
	n.carry_hold = move_toward(n.carry_hold, 1.0 if (cup or bag) and target != carry else 0.0, 4.5 * dt)
	if n.carry_hold > 0.0:
		_lay_arm(n, carry, n.carry_hold)


func _update_head_look(n: CityNPC, target: String, dt: float, near: bool) -> void:
	## Head & neck over the clip: Engine 9 running Code 3 first, then whatever _choose_gaze() found.
	if not near:
		n.gaze_on = false
	elif (_tick + n.npc_id) % 6 == 0:
		_choose_gaze(n)
	var yaw := 0.0
	var pitch := 0.0
	var rate := 4.5
	if n.code3_watch and target != "cover_ears_siren" and target != "dive_dodge":
		yaw = n.code3_look_yaw
		rate = 5.5
	elif n.gaze_on and not GAZE_BUSY_CLIPS.has(target):
		var rel := n.gaze_pos - (n.body.position + Vector3.UP * 1.6 * n.tall)
		yaw = clampf(wrapf(atan2(-rel.x, -rel.z) - n.yaw, -PI, PI), -GAZE_MAX_YAW, GAZE_MAX_YAW)
		pitch = clampf(atan2(rel.y, maxf(Vector2(rel.x, rel.z).length(), 0.4)), -0.38, 0.42)
		rate = minf(3.4, 0.25 + 6.0 * absf(yaw - n.head_yaw_cur))       # eases in
	n.head_yaw_cur = move_toward(n.head_yaw_cur, yaw, rate * dt)
	n.head_pitch_cur = move_toward(n.head_pitch_cur, pitch, 1.6 * dt)
	if absf(n.head_yaw_cur) > 0.005 or absf(n.head_pitch_cur) > 0.005:
		_apply_skeletal_head_look(n, n.head_yaw_cur, n.head_pitch_cur)


func _choose_gaze(n: CityNPC) -> void:
	## What is worth looking at from here. Nobody stares: most of it comes & goes with a rhythm of the person's own.
	var p := n.body.position
	var beat := fposmod(_time + n.mood * 2.3, 6.5)
	n.gaze_on = true
	if _e9_code3 and absf(_e9_speed) > 1.0 and _e9_pos.distance_squared_to(p) < GAZE_E9_DIST * GAZE_E9_DIST and _in_view(n, _e9_pos):
		n.gaze_pos = _e9_pos + Vector3.UP * 1.9
		return
	if n.react_mode == 1 and _player_on_foot and _in_view(n, _player_pos):
		n.gaze_pos = _player_pos
		return
	if beat < 4.2 or n.react_mode >= 3:
		var best := GAZE_FIRE_DIST * GAZE_FIRE_DIST
		var found := false
		for f in _fire_points:
			var d2 := f.distance_squared_to(p)
			if d2 < best and _in_view(n, f):
				best = d2
				found = true
				n.gaze_pos = f + Vector3.UP
		if not found and _emergency_active and _active_emergency_pos.is_finite() \
				and _active_emergency_pos.distance_squared_to(p) < best and _in_view(n, _active_emergency_pos):
			found = true
			n.gaze_pos = _active_emergency_pos + Vector3.UP * 1.4
		if found:
			return
	if n.social_role == SocialRole.CHAT_DUO and n.chat_partner != null and beat < 5.2:
		n.gaze_pos = n.chat_partner.body.position + Vector3.UP * 1.6 * n.chat_partner.tall
		if _in_view(n, n.gaze_pos):
			return
	if _player_on_foot and beat < 2.6 and _player_pos.distance_squared_to(p + Vector3.UP * 1.6) < GAZE_PLAYER_DIST * GAZE_PLAYER_DIST and _in_view(n, _player_pos):
		n.gaze_pos = _player_pos
		return
	n.gaze_on = false


func _in_view(n: CityNPC, at: Vector3) -> bool:
	var rel := at - n.body.position
	return absf(wrapf(atan2(-rel.x, -rel.z) - n.yaw, -PI, PI)) < GAZE_BEHIND


func _level_footing(n: CityNPC, target: String, dt: float, near: bool) -> void:
	## On a slope the clip, made for flat ground, leaves the downhill foot in the air and the uphill one in the pavement. So the
	## hips come down toward the lower foot, and both legs bend to fit. Nothing to do on the flat.
	var rolls := n.mobility != Mobility.FOOT and n.mobility != Mobility.CANE
	if not (near or rolls) or target == "sit_bench" or target == "dive_dodge" or not (n.ride == Ride.NONE or n.ride == Ride.STROLL or n.ride == Ride.WAIT):
		n.grade_goal = 0.0
		n.crest_goal = 0.0
	elif (_tick + n.npc_id) % 3 == 0:
		_probe_slope(n)
	var k := 1.0 - exp(-7.0 * dt)
	n.grade = lerpf(n.grade, n.grade_goal, k)
	n.crest = lerpf(n.crest, n.crest_goal, k)
	if absf(n.grade) < 0.004 and absf(n.crest) < 0.003:
		return
	n.pivot.position.y = n.crest
	if rolls:
		n.pivot.rotation.x = atan(n.grade)      # all wheels on the ground
		return
	if absf(n.grade) < 0.004 or not near:
		return
	var skel := n.skeleton
	var legs: Array[Vector3] = []      # hip angle, knee angle, distance of the foot ahead of the hip
	var thighs: Array[int] = []
	var farthest := 0.0
	for side: String in ["_L", "_R"]:
		if not (n.bone_idx.has("Thigh" + side) and n.bone_idx.has("Shin" + side) and n.bone_idx.has("Foot" + side)):
			return
		var ti := int(n.bone_idx["Thigh" + side])
		var qt := skel.get_bone_pose_rotation(ti)
		var qs := skel.get_bone_pose_rotation(int(n.bone_idx["Shin" + side]))
		var hip := wrapf(2.0 * atan2(qt.x, qt.w), -PI, PI)
		var knee := wrapf(2.0 * atan2(qs.x, qs.w), -PI, PI)
		var ahead := LEG_THIGH * sin(hip) + LEG_SHIN * sin(hip + knee)
		legs.append(Vector3(hip, knee, ahead))
		thighs.append(ti)
		farthest = maxf(farthest, absf(ahead))
	n.foot_reach = maxf(farthest, n.foot_reach * exp(-1.2 * dt))
	var drop := 0.6 * absf(n.grade) * n.foot_reach      # the trailing heel lifts anyway; all of it would look crouched
	n.pivot.position.y -= drop * n.stature
	for i in range(2):
		var leg := legs[i]
		var side := "_L" if i == 0 else "_R"
		var down := LEG_THIGH * cos(leg.x) + LEG_SHIN * cos(leg.x + leg.y) - clampf(n.grade * leg.z + drop, 0.0, 0.14)
		var span := clampf(Vector2(leg.z, down).length(), 0.25, LEG_THIGH + LEG_SHIN - 0.00001)
		var knee := -acos(clampf((span * span - LEG_THIGH * LEG_THIGH - LEG_SHIN * LEG_SHIN) / (2.0 * LEG_THIGH * LEG_SHIN), -1.0, 1.0))
		var hip := atan2(leg.z, down) + atan2(LEG_SHIN * sin(-knee), LEG_THIGH + LEG_SHIN * cos(knee))
		var si := int(n.bone_idx["Shin" + side])
		var fi := int(n.bone_idx["Foot" + side])
		skel.set_bone_pose_rotation(thighs[i], Quaternion(Vector3.RIGHT, hip - leg.x) * skel.get_bone_pose_rotation(thighs[i]))
		skel.set_bone_pose_rotation(si, Quaternion(Vector3.RIGHT, knee - leg.y) * skel.get_bone_pose_rotation(si))
		# The sole lies along the slope.
		skel.set_bone_pose_rotation(fi, Quaternion(Vector3.RIGHT, atan(n.grade) - (hip - leg.x) - (knee - leg.y)) * skel.get_bone_pose_rotation(fi))


func _probe_slope(n: CityNPC) -> void:
	## Ground a short step ahead & behind, from the baked sidewalk line (the pavement people see), else from the terrain.
	var reach := FOOT_PROBE * n.stature
	var facing := Vector2(-sin(n.yaw), -cos(n.yaw))
	var here := 0.0
	var fore := 0.0
	var aft := 0.0
	if n.path != null:
		var step := facing.dot(n.path.dir_at(n.s)) * reach
		here = n.path.pos_at(n.s).y
		fore = n.path.pos_at(clampf(n.s + step, 0.0, n.path.length)).y
		aft = n.path.pos_at(clampf(n.s - step, 0.0, n.path.length)).y
	elif world_data != null:
		var p := Vector2(n.body.position.x, n.body.position.z)
		here = world_data.sample_height(p.x, p.y)
		fore = world_data.sample_height(p.x + facing.x * reach, p.y + facing.y * reach)
		aft = world_data.sample_height(p.x - facing.x * reach, p.y - facing.y * reach)
	n.grade_goal = clampf((fore - aft) / (2.0 * reach), -0.28, 0.28)
	n.crest_goal = clampf((fore + aft) * 0.5 - here, -0.05, 0.05)


func _umbrella_grip(n: CityNPC) -> Array:
	## [side of the hand the umbrella is skinned to, direction of its pole in that hand's space], read off the mesh once per
	## archetype.
	if _umbrella_grips.has(n.archetype):
		return _umbrella_grips[n.archetype]
	var grip := ["_L", Vector3.UP]
	var mi := n.mesh_umbrella
	if mi != null and mi.mesh != null and mi.skin != null and n.skeleton != null:
		var box := AABB()
		var bone := ""
		for si in range(mi.mesh.get_surface_count()):
			var arrays := mi.mesh.surface_get_arrays(si)
			if arrays.size() < Mesh.ARRAY_MAX or not (arrays[Mesh.ARRAY_VERTEX] is PackedVector3Array \
					and arrays[Mesh.ARRAY_BONES] is PackedInt32Array and arrays[Mesh.ARRAY_WEIGHTS] is PackedFloat32Array):
				continue
			var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var binds: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
			var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
			if verts.is_empty() or binds.is_empty() or weights.size() != binds.size():
				continue
			if bone == "":
				box = AABB(verts[0], Vector3.ZERO)
				var top := 0
				for k in range(1, binds.size() / verts.size()):
					if weights[k] > weights[top]:
						top = k
				bone = String(mi.skin.get_bind_name(binds[top]))
				if bone == "" and mi.skin.get_bind_bone(binds[top]) >= 0:
					bone = n.skeleton.get_bone_name(mi.skin.get_bind_bone(binds[top]))
			for v in verts:
				box = box.expand(v)
		if n.bone_idx.has(bone):
			# The canopy is the far end, so the middle of the umbrella lies along the pole; it may be off-centre, to cover the
			# head, hence the nearest axis. Bones rest unrotated.
			var pole := box.get_center() - n.skeleton.get_bone_global_rest(int(n.bone_idx[bone])).origin
			if pole.length() > 0.05:
				var axis := Vector3.ZERO
				axis[pole.abs().max_axis_index()] = signf(pole[pole.abs().max_axis_index()])
				grip = ["_R" if bone.ends_with("_R") else "_L", axis]
	_umbrella_grips[n.archetype] = grip
	return grip


func _apply_umbrella_pose(n: CityNPC, weight: float = 1.0) -> void:
	## Raises the forearm that carries the umbrella and turns the hand so that the pole stands upright overhead.
	var grip := _umbrella_grip(n)
	var side: String = grip[0]
	var pole: Vector3 = grip[1]
	if not n.bone_idx.has("UpperArm" + side) or not n.bone_idx.has("Forearm" + side) or not n.bone_idx.has("Hand" + side):
		return
	var out := 1.0 if side == "_R" else -1.0
	var upper := _e(0.42, 0.0, out * 0.06)
	var fore := _e(0.68, 0.0, -out * 0.04)
	var pose := {"UpperArm" + side: upper, "Forearm" + side: fore, "Hand" + side: (upper * fore).inverse() * Quaternion(pole, Vector3.UP)}
	for bone: String in pose:
		var i := int(n.bone_idx[bone])
		n.skeleton.set_bone_pose_rotation(i, n.skeleton.get_bone_pose_rotation(i).slerp(pose[bone], weight))


func _apply_skeletal_head_look(n: CityNPC, yaw_rad: float, pitch_rad: float = 0.0) -> void:
	## Laid over the clip, which rewrites both bones on every advance. +yaw = left, +pitch = up.
	for row: Array in [["Neck", 0.40], ["Head", 0.60]]:
		if n.bone_idx.has(row[0]):
			var i := int(n.bone_idx[row[0]])
			var share: float = row[1]
			var turn := Quaternion(Vector3.UP, yaw_rad * share) * Quaternion(Vector3.RIGHT, pitch_rad * share)
			n.skeleton.set_bone_pose_rotation(i, (turn * n.skeleton.get_bone_pose_rotation(i)).normalized())


# --- V15-B5 Proactive Last-Second Dive-Dodge (Fast Vehicle <= 11 m) ---------------------------------------------

func _trigger_dive_dodge(n: CityNPC, veh_fwd: Vector2, veh_rt: Vector2, side_off: float) -> void:
	if n == null or n.injured or n.dive_timer > 0.0 or n.dive_cooldown > 0.0 or n.ride == Ride.ABOARD:
		return
	if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
		return
	if n.sheltered:
		_hurry_clear(n, veh_rt, side_off, 0.12)
		return
	if n.mobility != Mobility.FOOT:
		n.cur_speed = 0.0                   # no leaping: they stop, and the driver has to
		return
	var lat_sign := 1.0 if side_off >= 0.0 else -1.0
	var esc := (veh_rt * lat_sign + veh_fwd * 0.18).normalized()
	n.dive_timer = 1.40
	n.dive_total = 1.40
	n.dive_cooldown = 4.2
	n.dive_dir_xz = esc
	n.dive_start_pos = n.body.global_position if n.body.is_inside_tree() else n.body.position
	# Orient citizen so sideways +X dive_dodge root motion leaps directly along escape vector
	n.yaw = atan2(-esc.y, esc.x)
	n.cur_speed = 0.0
	n.social_paused = false
	n.siren_cover = false
	if n.skeleton != null:
		play_npc_clip(n, "dive_dodge", 0.06)
	_play_impact_sound(n.dive_start_pos, _gasp_wav, -2.0)
	_show_speech_bubble(n, "WHOA!! LOOK OUT!" if (n.npc_id % 2 == 0) else "HEY!! WATCH IT!", 2.8)


func _hurry_clear(n: CityNPC, rt: Vector2, side: float, step: float) -> void:
	## Children & strollers get out of the way of a vehicle `step` metres at a time, to the side they are already on.
	var out := rt * (step if side >= 0.0 else -step)
	if n.path == null:
		n.body.position += Vector3(out.x, 0.0, out.y)
		return
	var d := n.path.dir_at(n.s)
	n.s = clampf(n.s + out.dot(d), 0.0, n.path.length)
	n.lat = clampf(n.lat + out.dot(Vector2(-d.y, d.x)), -3.0, 3.0)
	_place(n)


func _step_dive_dodge(n: CityNPC, dt: float) -> void:
	n.dive_timer = maxf(0.0, n.dive_timer - dt)
	var u := clampf(1.0 - n.dive_timer / maxf(n.dive_total, 0.01), 0.0, 1.0)
	var lunge := smoothstep(0.14, 0.64, u) * 1.35
	var pos := n.dive_start_pos + Vector3(n.dive_dir_xz.x * lunge, 0.0, n.dive_dir_xz.y * lunge)
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), pos)
	if n.dive_timer <= 0.0:
		# Snap back to path offset cleanly if on a sidewalk patrol
		if n.path != null:
			var p_cur := n.path.pos_at(n.s)
			var d_cur := n.path.dir_at(n.s)
			var rel := Vector2(pos.x - p_cur.x, pos.z - p_cur.z)
			n.lat = clampf(rel.dot(Vector2(-d_cur.y, d_cur.x)), -2.2, 2.2)
		n.cur_speed = n.speed


# --- V15-B5 Vehicle, Tool & Falling Tree Impact APIs + Live Traffic Protection ----------------------------------

func _check_live_vehicle_hazards(delta: float) -> void:
	## Prevents Engine 9 and AI traffic cars/buses from ever driving through pedestrians or cyclists!
	if _e9_valid and absf(_e9_speed) >= 1.4:
		check_vehicle_impacts(_e9_pos, _e9_vel, Vector3(1.30, 1.55, 4.75), true)
	if traffic_ref == null or traffic_ref.vehicles.is_empty():
		return
	var cam := get_viewport().get_camera_3d() if is_inside_tree() and get_viewport() != null else null
	var focus := cam.global_position if cam != null else (_e9_pos if _e9_valid else Vector3.ZERO)
	var people: Array[CityNPC] = []            # everyone near enough to matter, gathered once per tick on first use
	var gathered := false
	for vi in range(traffic_ref.vehicles.size()):
		var v := traffic_ref.vehicles[vi]
		if v == null or v.body == null or not is_instance_valid(v.body) or v.is_cyclist:
			continue
		if absf(v.cur_speed) < 0.4:
			continue
		var vpos := v.body.global_position if v.body.is_inside_tree() else v.body.position
		var cam_d2 := vpos.distance_squared_to(focus)
		if cam_d2 > AI_HAZARD_DIST * AI_HAZARD_DIST:
			continue
		var stride := 1 if cam_d2 <= AI_HAZARD_NEAR * AI_HAZARD_NEAR else AI_HAZARD_STRIDE
		if (vi + _tick) % stride != 0:
			continue
		if not gathered:
			gathered = true
			const REACH := AI_HAZARD_DIST + 22.0      # a bus's half length plus its braking corridor
			for n in npcs:
				if n.ride != Ride.ABOARD and (not n.injured or n.trauma != null) and n.pivot != null and n.pivot.visible \
						and n.body.position.distance_squared_to(focus) <= REACH * REACH:
					people.append(n)
		var vxf := v.body.global_transform if v.body.is_inside_tree() else v.body.transform
		var vf2 := Vector2(-vxf.basis.z.x, -vxf.basis.z.z)
		if vf2.length_squared() < 1e-6:
			continue
		vf2 = vf2.normalized()
		var vrt := Vector2(-vf2.y, vf2.x)
		var vvel := Vector3(vf2.x * v.cur_speed, 0.0, vf2.y * v.cur_speed)
		var half_ext := Vector3(v.half_wid, 1.35 if v.is_bus else 0.85, v.half_len)

		# Hard-brake & honk if any pedestrian steps into this AI vehicle's 9.5 m braking corridor
		var brake_r2 := (v.half_len + 10.0) * (v.half_len + 10.0)
		var touch_r := Vector2(v.half_len, v.half_wid).length() + 1.0
		var must_brake := false
		var touching := false
		for n in people:
			if n.injured and n.trauma == null:
				continue
			var np := n.body.global_position if n.body.is_inside_tree() else n.body.position
			var rel := Vector2(np.x - vpos.x, np.z - vpos.z)
			if rel.length_squared() > brake_r2 or absf(np.y - vpos.y) > 2.6:
				continue
			touching = touching or not n.injured and rel.length_squared() <= touch_r * touch_r
			var along := rel.dot(vf2)
			var side := rel.dot(vrt)
			if along > v.half_len - 0.2 and along < v.half_len + 9.5 and absf(side) < v.half_wid + 0.95:
				must_brake = true
				if v.cur_speed >= DIVE_MIN_VEH_SPEED:
					_trigger_dive_dodge(n, vf2, vrt, side)
		if must_brake:
			v.cur_speed = move_toward(v.cur_speed, 0.0, 15.0 * delta * stride)
			if _time - _last_horn_time > 1.8:
				_last_horn_time = _time
				_play_impact_sound(vpos, _horn_wav, -1.0)
		# Physical contact at speed >= 1.5 m/s launches full Jolt ragdoll (never drives through NPCs!)
		if v.cur_speed < 1.5:
			continue
		for c in cyclists:
			if touching:
				break
			touching = not c.injured and c.body.position.distance_squared_to(vpos) <= (touch_r + 0.6) * (touch_r + 0.6)
		if touching:                           # the full scan of everybody runs only when somebody is within reach
			check_vehicle_impacts(vpos, vvel, half_ext, false, VehicleCrashPhysics.mass_for_model(v.model_path, v.mass))


func check_vehicle_impacts(veh_pos: Vector3, veh_vel: Vector3, veh_half_extents: Vector3, is_engine9: bool, striker_mass_kg: float = 0.0) -> Array[Dictionary]:
	## Checks moving vehicle OBB against all visible pedestrians & cyclists.
	## Fast vehicles within 11 m trigger proactive dive_dodge; direct impacts launch articulated Jolt ragdolls,
	## emit `civilian_struck`, alert witnesses within 22 m, and return impact event dictionaries. striker_mass_kg decides how
	## badly they are hurt; 0 = Engine 9's, or an average car's.
	var hits: Array[Dictionary] = []
	var speed := veh_vel.length()
	if speed < 0.8:
		return hits
	var fwd := Vector2(veh_vel.x, veh_vel.z)
	if fwd.length_squared() < 1e-5:
		fwd = _e9_fwd if (is_engine9 and _e9_valid) else Vector2(0.0, -1.0)
	else:
		fwd = fwd.normalized()
	var rt := Vector2(-fwd.y, fwd.x)
	var broad_r := maxf(veh_half_extents.x, veh_half_extents.z) + DIVE_DETECT_DIST + 1.8
	var broad_r2 := broad_r * broad_r
	var cause := "vehicle_engine9" if is_engine9 else "vehicle_traffic"
	if striker_mass_kg <= 0.0:
		striker_mass_kg = VehicleCrashPhysics.VEHICLE_MASS_KG["engine9"] if is_engine9 else 1700.0

	for n in npcs:
		if n.ride == Ride.ABOARD or n.injured:
			continue
		if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
			continue
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		var rel := Vector2(p.x - veh_pos.x, p.z - veh_pos.z)
		if rel.length_squared() > broad_r2:
			continue
		if absf((p.y + 0.85) - veh_pos.y) > veh_half_extents.y + 1.35:
			continue
		var along := rel.dot(fwd)
		var side := rel.dot(rt)
		const PED_R := 0.38
		if absf(along) <= veh_half_extents.z + PED_R and absf(side) <= veh_half_extents.x + PED_R:
			if n.sheltered:
				_hurry_clear(n, rt, side, veh_half_extents.x + PED_R + 0.25 - absf(side))
			elif speed >= 1.2:
				var lat_sign := 1.0 if side >= 0.0 else -1.0
				var lateral_deflect := Vector3(rt.x * lat_sign, 0.0, rt.y * lat_sign) * clampf(speed * 0.28, 0.8, 4.2)
				var launch_vel := veh_vel * 1.15 + Vector3.UP * clampf(speed * 0.42, 1.8, 5.8) + lateral_deflect
				hits.append(_launch_npc_ragdoll(n, launch_vel, cause, speed, is_engine9, striker_mass_kg))
		elif speed >= DIVE_MIN_VEH_SPEED and along > veh_half_extents.z and along <= veh_half_extents.z + DIVE_DETECT_DIST \
				and absf(side) <= veh_half_extents.x + 1.45:
			_trigger_dive_dodge(n, fwd, rt, side)

	for c in cyclists:
		if c.injured or c.body == null or not is_instance_valid(c.body):
			continue
		if c.pivot == null or not is_instance_valid(c.pivot) or not c.pivot.visible:
			continue
		var cp := c.body.global_position if c.body.is_inside_tree() else c.body.position
		var crel := Vector2(cp.x - veh_pos.x, cp.z - veh_pos.z)
		if crel.length_squared() > broad_r2 or absf((cp.y + 0.9) - veh_pos.y) > veh_half_extents.y + 1.4:
			continue
		var calong := crel.dot(fwd)
		var cside := crel.dot(rt)
		const CYC_R := 0.52
		if absf(calong) <= veh_half_extents.z + CYC_R and absf(cside) <= veh_half_extents.x + CYC_R and speed >= 1.2:
			var lat_s := 1.0 if cside >= 0.0 else -1.0
			var lat_v := Vector3(rt.x * lat_s, 0.0, rt.y * lat_s) * clampf(speed * 0.30, 0.9, 4.4)
			var lvel := veh_vel * 1.15 + Vector3.UP * clampf(speed * 0.42, 1.8, 5.8) + lat_v
			hits.append(_launch_cyclist_ragdoll(c, lvel, cause, speed, is_engine9))

	return hits


func check_tool_strike(hit_pos: Vector3, hit_dir: Vector3, tool_id: String) -> Dictionary:
	## Did this swing (fire_axe, halligan, pike_pole, vent_saw...) land on someone? Only a body within TOOL_STRIKE_RADIUS of
	## the tool's own line counts, and never one behind a wall, door or vehicle: a hit here ends the player's career.
	var best_npc: CityNPC = null
	var best_cyc: CityCyclist = null
	var best_d := TOOL_STRIKE_RADIUS
	var dir := hit_dir.normalized() if hit_dir.length_squared() > 1e-5 else Vector3.FORWARD
	var chest := _tool_user_chest(hit_pos, dir)
	var from := chest + dir * 0.35
	var to := chest + dir * maxf((hit_pos - chest).dot(dir), 0.6)
	for n in npcs:
		if n.ride == Ride.ABOARD or n.injured or n.sheltered:
			continue
		if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
			continue
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		var d := _tool_miss_distance(from, to, p, n.tall)
		if d <= best_d and _tool_path_clear(chest, p + Vector3.UP * 1.1 * n.tall):
			best_d = d
			best_npc = n
	for c in cyclists:
		if c.injured or c.body == null or not is_instance_valid(c.body):
			continue
		if c.pivot == null or not is_instance_valid(c.pivot) or not c.pivot.visible:
			continue
		var cp := c.body.global_position if c.body.is_inside_tree() else c.body.position
		var d := _tool_miss_distance(from, to, cp, 1.0)
		if d <= best_d and _tool_path_clear(chest, cp + Vector3.UP * 1.1):
			best_d = d
			best_cyc = c
			best_npc = null

	if best_npc == null and best_cyc == null:
		return {"hit": false, "npc_name": "", "cause": "", "ragdoll_launched": false}

	var tid := tool_id.to_lower()
	var strike_spd := 7.2 if ("axe" in tid or "sledge" in tid or "halligan" in tid or "saw" in tid) else 5.5
	var up_pop := 2.4 if strike_spd > 6.5 else 1.8
	var launch_vel := Vector3(dir.x, 0.0, dir.z).normalized() * strike_spd + Vector3.UP * up_pop
	var cause := "tool_" + (tid if tid != "" else "impact")
	var res: Dictionary
	if best_npc != null:
		res = _launch_npc_ragdoll(best_npc, launch_vel, cause, strike_spd, true)
	else:
		res = _launch_cyclist_ragdoll(best_cyc, launch_vel, cause, strike_spd, true)
	res["hit"] = true
	res["tool_id"] = tool_id
	return res


func _tool_user_chest(hit_pos: Vector3, dir: Vector3) -> Vector3:
	## The swing starts at the firefighter's chest. Without one in reach it is taken to start an arm and a handle back.
	if is_inside_tree() and get_parent() != null:
		var pl := get_parent().get_node_or_null("Player_Firefighter") as Node3D
		if pl != null:
			var chest := pl.global_position + Vector3.UP * (0.80 if pl.get("is_crouching") == true else 1.30)
			if chest.distance_to(hit_pos) <= 3.2:
				return chest
	return hit_pos - dir * 1.2


static func _tool_miss_distance(from: Vector3, to: Vector3, feet: Vector3, size: float) -> float:
	## Gap between the tool's line and the person's upright axis.
	var pts := Geometry3D.get_closest_points_between_segments(from, to, feet + Vector3.UP * 0.15, feet + Vector3.UP * 1.62 * size)
	return pts[0].distance_to(pts[1])


func _tool_path_clear(from: Vector3, to: Vector3) -> bool:
	if not is_inside_tree():
		return true
	var q := PhysicsRayQueryParameters3D.create(from, to, 2 | 4)      # walls & closed doors | vehicles
	q.hit_from_inside = true
	return get_world_3d().direct_space_state.intersect_ray(q).is_empty()


func check_falling_tree_impact(tree_pos: Vector3, radius: float, impact_vel: Vector3) -> Array[Dictionary]:
	## Round strike zone for heavy debris. A whole falling tree is better described by check_falling_tree_segment().
	return check_falling_tree_segment(tree_pos, tree_pos, radius, impact_vel)


func check_falling_tree_segment(base_pos: Vector3, tip_pos: Vector3, radius: float, impact_vel: Vector3) -> Array[Dictionary]:
	## Strikes every visible pedestrian & cyclist under the line from stump to tip, `radius` being the trunk/crown half width.
	var hits: Array[Dictionary] = []
	var spd := maxf(impact_vel.length(), 4.5)
	for n in npcs:
		if n.ride == Ride.ABOARD or n.injured or n.sheltered:
			continue
		if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
			continue
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		var launch_vel := _tree_launch(p, base_pos, tip_pos, radius, spd, impact_vel)
		if launch_vel != Vector3.ZERO:
			hits.append(_launch_npc_ragdoll(n, launch_vel, "falling_tree", spd, false))
	for c in cyclists:
		if c.injured or c.body == null or not is_instance_valid(c.body):
			continue
		if c.pivot == null or not is_instance_valid(c.pivot) or not c.pivot.visible:
			continue
		var cp := c.body.global_position if c.body.is_inside_tree() else c.body.position
		var lvel := _tree_launch(cp, base_pos, tip_pos, radius, spd, impact_vel)
		if lvel != Vector3.ZERO:
			hits.append(_launch_cyclist_ragdoll(c, lvel, "falling_tree", spd, false))
	return hits


func _tree_launch(p: Vector3, base_pos: Vector3, tip_pos: Vector3, radius: float, spd: float, impact_vel: Vector3) -> Vector3:
	## Launch velocity for someone standing at p, away from the trunk; zero when the tree misses them.
	var a := Vector2(base_pos.x, base_pos.z)
	var b := Vector2(tip_pos.x, tip_pos.z)
	var near := Geometry2D.get_closest_point_to_segment(Vector2(p.x, p.z), a, b)
	var rel := Vector2(p.x, p.z) - near
	var trunk_y := lerpf(base_pos.y, tip_pos.y, a.distance_to(near) / maxf(a.distance_to(b), 0.001))
	if rel.length() > maxf(radius, 0.5) + 0.45 or absf(p.y - trunk_y) > 4.5:
		return Vector3.ZERO
	var out_dir := rel.normalized() if rel.length_squared() > 0.01 else (b - a).orthogonal().normalized()
	if out_dir == Vector2.ZERO:
		out_dir = Vector2.RIGHT
	return Vector3(out_dir.x * spd * 0.85 + impact_vel.x * 0.4, 2.2, out_dir.y * spd * 0.85 + impact_vel.z * 0.4)


# --- V15-B5 Real Jolt Physics 6-Segment Articulated Ragdoll Engine ----------------------------------------------

func _launch_npc_ragdoll(n: CityNPC, launch_vel: Vector3, cause: String, speed_mps: float, is_player_fault: bool, striker_mass_kg: float = 0.0) -> Dictionary:
	_init_ragdoll_resources()
	# A vehicle hardly slows down for a person: they take on its speed. Anything else counts at the speed it struck with.
	var delta_v := speed_mps * (striker_mass_kg / (striker_mass_kg + PERSON_MASS_KG) if striker_mass_kg > 0.0 else 1.0)
	var t := _assign_trauma(n, triage_for_impact(delta_v, striker_mass_kg), delta_v, striker_mass_kg, cause)
	var hit_pos := n.body.global_position if n.body.is_inside_tree() else n.body.position
	n.injured = true
	n.injured_timer = 0.0
	n.cur_speed = 0.0
	n.dive_timer = 0.0
	n.react_mode = 0
	n.social_paused = false
	n.body.collision_layer = 0
	n.body.visible = true
	if n.mesh_umbrella != null:
		n.mesh_umbrella.visible = false
	if n.mesh_smartphone != null:
		n.mesh_smartphone.visible = false
	if n.anim_player != null:
		n.anim_player.stop()
	n.pivot.position = Vector3.ZERO
	n.pivot.rotation = Vector3.ZERO
	_park_chair(n)

	var rg := _create_jolt_ragdoll("Ragdoll_NPC_%d" % n.npc_id, n.body.global_transform if n.body.is_inside_tree() else n.body.transform, n.stature, launch_vel, hit_pos.y)
	rg.npc = n
	n.ragdoll = rg

	_play_impact_sound(hit_pos, _thud_wav, 1.5)
	_play_impact_sound(hit_pos, _gasp_wav, 0.0)
	_show_speech_bubble(n, "AAAHH!! MY LEG!" if t.wound.begins_with("Thigh") or t.wound.begins_with("Shin") else "UGH!! SOMEBODY HELP!", 5.0)
	_alert_witnesses_of_strike(hit_pos, n)
	civilian_struck.emit(n.npc_name, hit_pos, cause, speed_mps, is_player_fault)
	return {
		"npc_id": n.npc_id,
		"npc_name": n.npc_name,
		"pos": hit_pos,
		"speed_mps": speed_mps,
		"cause": cause,
		"is_player_fault": is_player_fault,
		"is_cyclist": false,
		"ragdoll_launched": true,
		"triage": t.triage,
		"gcs": t.gcs,
		"injuries": t.injuries.duplicate(),
		"delta_v_mps": delta_v,
	}


func _launch_cyclist_ragdoll(c: CityCyclist, launch_vel: Vector3, cause: String, speed_mps: float, is_player_fault: bool) -> Dictionary:
	_init_ragdoll_resources()
	var hit_pos := c.body.global_position if c.body.is_inside_tree() else c.body.position
	c.injured = true
	c.cur_speed = 0.0
	c.body.collision_layer = 0
	c.body.visible = true
	var rg := _create_jolt_ragdoll("Ragdoll_CYC_%d" % cyclists.find(c), c.body.global_transform if c.body.is_inside_tree() else c.body.transform, 1.0, launch_vel, hit_pos.y)
	rg.cyclist = c
	c.ragdoll = rg

	_play_impact_sound(hit_pos, _thud_wav, 1.5)
	_play_impact_sound(hit_pos, _gasp_wav, 0.0)
	_alert_witnesses_of_strike(hit_pos, null)
	var cname := c.npc_name if c.npc_name != "" else "Portland Cyclist"
	civilian_struck.emit(cname, hit_pos, cause, speed_mps, is_player_fault)
	return {
		"npc_id": -1,
		"npc_name": cname,
		"pos": hit_pos,
		"speed_mps": speed_mps,
		"cause": cause,
		"is_player_fault": is_player_fault,
		"is_cyclist": true,
		"ragdoll_launched": true,
	}


func _make_ragdoll_segment(nm: String, shape: Shape3D, mass_kg: float, xf: Transform3D) -> RigidBody3D:
	var rb := RigidBody3D.new()
	rb.name = nm
	rb.mass = mass_kg
	rb.collision_layer = RAGDOLL_LAYER
	rb.collision_mask = RAGDOLL_MASK
	rb.physics_material_override = _ragdoll_phys_mat
	rb.linear_damp = 0.65
	rb.angular_damp = 1.45
	rb.continuous_cd = true      # limbs are thin and fast: without it they tunnel through walls and stretch the joints
	rb.can_sleep = true
	var cs := CollisionShape3D.new()
	cs.shape = shape
	rb.add_child(cs)
	rb.transform = xf
	return rb


func _add_ragdoll_joint(parent_root: Node3D, nm: String, a: RigidBody3D, b: RigidBody3D, world_pivot: Vector3, twist_dir_world: Vector3, swing_rad: float, twist_rad: float) -> ConeTwistJoint3D:
	## Aligns ConeTwistJoint3D local +X axis along `twist_dir_world` (exact zero rest error in Jolt SwingTwistConstraint!).
	var j := ConeTwistJoint3D.new()
	j.name = nm
	parent_root.add_child(j)
	var x_ax := twist_dir_world.normalized()
	var ref := Vector3.FORWARD if absf(x_ax.dot(Vector3.FORWARD)) < 0.9 else Vector3.RIGHT
	var y_ax := ref.cross(x_ax).normalized()
	var z_ax := x_ax.cross(y_ax).normalized()
	var j_xf := Transform3D(Basis(x_ax, y_ax, z_ax), world_pivot)
	if parent_root.is_inside_tree():
		j.global_transform = j_xf
	else:
		j.transform = j_xf
	j.node_a = j.get_path_to(a)
	j.node_b = j.get_path_to(b)
	j.exclude_nodes_from_collision = true
	j.set_param(ConeTwistJoint3D.PARAM_SWING_SPAN, swing_rad)
	j.set_param(ConeTwistJoint3D.PARAM_TWIST_SPAN, twist_rad)
	return j


func _create_jolt_ragdoll(nm: String, base_xf: Transform3D, scale_f: float, launch_vel: Vector3, ground_y: float) -> RagdollInstance:
	## Spawns a 6-segment Jolt Physics articulated ragdoll (Torso, Head, Arm_L, Arm_R, Leg_L, Leg_R)
	## connected via 5 ConeTwistJoint3D anatomical joints. Strictly enforces <= MAX_ACTIVE_RAGDOLLS (6).
	while _active_ragdolls.size() >= MAX_ACTIVE_RAGDOLLS:
		_evict_one_ragdoll()
	while _frozen_ragdolls.size() > MAX_ACTIVE_RAGDOLLS:
		_free_ragdoll_physics(_frozen_ragdolls[0])      # the citizen keeps the pose it lies in

	var rg := RagdollInstance.new()
	rg.root = Node3D.new()
	rg.root.name = nm
	rg.start_pos = base_xf.origin
	rg.ground_y = ground_y
	rg.scale_f = scale_f
	add_child(rg.root)

	var b_rot := base_xf.basis.orthonormalized()
	var origin := base_xf.origin + Vector3(0.0, 0.08, 0.0)
	var xf_of := func(local_p: Vector3) -> Transform3D:
		return Transform3D(b_rot, origin + b_rot * (local_p * scale_f))

	var s_torso := CapsuleShape3D.new()
	s_torso.radius = 0.165 * scale_f
	s_torso.height = 0.56 * scale_f
	rg.torso = _make_ragdoll_segment("Torso", s_torso, 36.0, xf_of.call(Vector3(0.0, 1.16, 0.0)))

	var s_head := SphereShape3D.new()
	s_head.radius = 0.115 * scale_f
	rg.head = _make_ragdoll_segment("Head", s_head, 5.0, xf_of.call(Vector3(0.0, 1.62, 0.0)))

	var s_arm := CapsuleShape3D.new()
	s_arm.radius = 0.062 * scale_f
	s_arm.height = 0.50 * scale_f
	rg.arm_l = _make_ragdoll_segment("Arm_L", s_arm, 4.2, xf_of.call(Vector3(-0.22, 1.12, 0.0)))
	rg.arm_r = _make_ragdoll_segment("Arm_R", s_arm, 4.2, xf_of.call(Vector3(0.22, 1.12, 0.0)))

	var s_leg := CapsuleShape3D.new()
	s_leg.radius = 0.082 * scale_f
	s_leg.height = 0.76 * scale_f
	rg.leg_l = _make_ragdoll_segment("Leg_L", s_leg, 12.5, xf_of.call(Vector3(-0.10, 0.48, 0.0)))
	rg.leg_r = _make_ragdoll_segment("Leg_R", s_leg, 12.5, xf_of.call(Vector3(0.10, 0.48, 0.0)))

	rg.bodies = [rg.torso, rg.head, rg.arm_l, rg.arm_r, rg.leg_l, rg.leg_r]
	for rb in rg.bodies:
		rg.root.add_child(rb)

	# 5 anatomical ConeTwistJoint3D links aligned along each limb's true axis (zero Jolt frame-0 constraint error!)
	var up_ax := b_rot.y
	var down_ax := -b_rot.y
	rg.joints = [
		_add_ragdoll_joint(rg.root, "Joint_Neck", rg.torso, rg.head, origin + b_rot * (Vector3(0.0, 1.44, 0.0) * scale_f), up_ax, 0.68, 0.55),
		_add_ragdoll_joint(rg.root, "Joint_ShL", rg.torso, rg.arm_l, origin + b_rot * (Vector3(-0.20, 1.385, 0.0) * scale_f), down_ax, 1.45, 1.10),
		_add_ragdoll_joint(rg.root, "Joint_ShR", rg.torso, rg.arm_r, origin + b_rot * (Vector3(0.20, 1.385, 0.0) * scale_f), down_ax, 1.45, 1.10),
		_add_ragdoll_joint(rg.root, "Joint_HipL", rg.torso, rg.leg_l, origin + b_rot * (Vector3(-0.095, 0.905, 0.0) * scale_f), down_ax, 1.15, 0.55),
		_add_ragdoll_joint(rg.root, "Joint_HipR", rg.torso, rg.leg_r, origin + b_rot * (Vector3(0.095, 0.905, 0.0) * scale_f), down_ax, 1.15, 0.55),
	]

	# Cohesive momentum transfer + realistic forward/cartwheel tumble spin!
	var spd := launch_vel.length()
	var horiz := Vector3(launch_vel.x, 0.0, launch_vel.z)
	var spin_axis := Vector3.UP.cross(horiz).normalized() if horiz.length_squared() > 0.04 else Vector3.RIGHT
	var spin_vec := spin_axis * clampf(spd * 0.45, 1.8, 6.5) + Vector3(0.0, clampf((launch_vel.x - launch_vel.z) * 0.18, -2.5, 2.5), 0.0)
	for rb in rg.bodies:
		rb.linear_velocity = launch_vel
		rb.angular_velocity = spin_vec
	rg.head.linear_velocity = launch_vel * 0.94 + Vector3(0.0, 0.25, 0.0)
	rg.arm_l.linear_velocity = launch_vel * 0.96 + b_rot.x * (-0.55)
	rg.arm_r.linear_velocity = launch_vel * 0.96 + b_rot.x * 0.55
	rg.leg_l.linear_velocity = launch_vel * 1.04
	rg.leg_r.linear_velocity = launch_vel * 1.02

	_active_ragdolls.append(rg)
	return rg


func _ragdoll_ground_y(rg: RagdollInstance) -> float:
	var p := rg.torso.global_position
	return world_data.sample_height(p.x, p.z) if world_data != null else rg.ground_y


func _evict_one_ragdoll() -> void:
	## Makes room for a new ragdoll: a finished one if there is any, else the calmest on the ground, an airborne one last.
	var pick: RagdollInstance = null
	var pick_score := INF
	var pick_airborne := false
	for rg: RagdollInstance in _active_ragdolls.duplicate():
		if rg == null or rg.frozen or not is_instance_valid(rg.torso):
			_active_ragdolls.erase(rg)
			return
		var spd := rg.torso.linear_velocity.length()
		var airborne := rg.torso.global_position.y - _ragdoll_ground_y(rg) > 0.85 * rg.scale_f or absf(rg.torso.linear_velocity.y) > 1.5
		var score := spd - rg.settle_time * 4.0 - rg.age * 0.1 + (1000.0 if airborne else 0.0)
		if score < pick_score:
			pick = rg
			pick_score = score
			pick_airborne = airborne
	if pick_airborne:
		# Nobody has landed yet: set this one down rather than leave it hanging in the air
		var drop := pick.torso.global_position.y - (_ragdoll_ground_y(pick) + 0.2)
		var body := pick.npc.body if pick.npc != null else pick.cyclist.body
		if drop > 0.0 and is_instance_valid(body):
			body.position.y -= drop
	_freeze_ragdoll(pick, true)


func _step_ragdolls(delta: float) -> void:
	if _active_ragdolls.is_empty():
		return
	var idx := 0
	while idx < _active_ragdolls.size():
		var rg := _active_ragdolls[idx]
		if rg == null or rg.frozen or rg.torso == null or not is_instance_valid(rg.torso):
			_active_ragdolls.remove_at(idx)
			continue
		rg.age += delta
		# Safety ground floor fallback ONLY if below terrain (never interferes with Jolt StaticBody3D floors)
		var floor_y := rg.ground_y - 0.08
		if world_data != null:
			var tpos := rg.torso.global_position
			floor_y = minf(floor_y, world_data.sample_height(tpos.x, tpos.z) - 0.12)
		for rb in rg.bodies:
			if rb.global_position.y < floor_y + 0.12:
				var gp := rb.global_position
				gp.y = floor_y + 0.12
				rb.global_position = gp
				var lv := rb.linear_velocity
				if lv.y < 0.0:
					lv.y = -lv.y * 0.12
				lv.x *= 0.84
				lv.z *= 0.84
				rb.linear_velocity = lv
				rb.angular_velocity *= 0.82

		if rg.npc != null:
			_sync_ragdoll_to_skeleton(rg)
		elif rg.cyclist != null:
			_sync_ragdoll_to_cyclist(rg)

		if rg.torso.linear_velocity.length_squared() < 0.05 and rg.torso.angular_velocity.length_squared() < 0.08:
			rg.settle_time += delta
		else:
			rg.settle_time = 0.0

		if rg.age >= RAGDOLL_FREEZE_SEC or (rg.age >= 2.2 and rg.settle_time >= 1.5):
			_freeze_ragdoll(rg, false)
			continue
		idx += 1


func _sync_ragdoll_to_skeleton(rg: RagdollInstance) -> void:
	## Synchronizes the 6 Jolt Physics rigid body segments directly onto the clothed Skeleton3D citizen!
	var n := rg.npc
	if n == null or n.body == null or not is_instance_valid(n.body):
		return
	var torso_xf := rg.torso.global_transform
	var tb := torso_xf.basis.orthonormalized()
	var tb_inv := tb.inverse()
	# Place citizen root so its torso center (0, 1.16 * size, 0) matches Jolt torso RigidBody3D 1:1
	n.body.global_transform = Transform3D(tb, torso_xf.origin - tb * Vector3(0.0, 1.16 * rg.scale_f, 0.0))

	if n.skeleton == null:
		return
	var skel := n.skeleton
	if n.bone_idx.has("Pelvis"):
		var pi := int(n.bone_idx["Pelvis"])
		skel.set_bone_pose_position(pi, _pelvis_rest)
		skel.set_bone_pose_rotation(pi, Quaternion.IDENTITY)

	var q_head := (tb_inv * rg.head.global_transform.basis.orthonormalized()).get_rotation_quaternion().normalized()
	var q_al := (tb_inv * rg.arm_l.global_transform.basis.orthonormalized()).get_rotation_quaternion().normalized()
	var q_ar := (tb_inv * rg.arm_r.global_transform.basis.orthonormalized()).get_rotation_quaternion().normalized()
	var q_ll := (tb_inv * rg.leg_l.global_transform.basis.orthonormalized()).get_rotation_quaternion().normalized()
	var q_lr := (tb_inv * rg.leg_r.global_transform.basis.orthonormalized()).get_rotation_quaternion().normalized()

	var spd_f := clampf(rg.torso.linear_velocity.length() / 10.0, 0.0, 1.0)
	if n.bone_idx.has("Spine"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Spine"]), Quaternion.IDENTITY.slerp(q_head, SPINE_SHARE[0]))
	if n.bone_idx.has("Chest"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Chest"]), Quaternion.IDENTITY.slerp(q_head, SPINE_SHARE[1]))
	if n.bone_idx.has("Neck"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Neck"]), Quaternion.IDENTITY.slerp(q_head, SPINE_SHARE[2]))
	if n.bone_idx.has("Head"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Head"]), Quaternion.IDENTITY.slerp(q_head, SPINE_SHARE[3]))
	if n.bone_idx.has("UpperArm_L"):
		skel.set_bone_pose_rotation(int(n.bone_idx["UpperArm_L"]), q_al)
	if n.bone_idx.has("Forearm_L"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Forearm_L"]), Quaternion.from_euler(Vector3(0.42 + 0.35 * spd_f, 0.0, 0.0)))
	if n.bone_idx.has("UpperArm_R"):
		skel.set_bone_pose_rotation(int(n.bone_idx["UpperArm_R"]), q_ar)
	if n.bone_idx.has("Forearm_R"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Forearm_R"]), Quaternion.from_euler(Vector3(0.48 + 0.30 * spd_f, 0.0, 0.0)))
	if n.bone_idx.has("Thigh_L"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Thigh_L"]), q_ll)
	if n.bone_idx.has("Shin_L"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Shin_L"]), Quaternion.from_euler(Vector3(-0.34 - 0.38 * spd_f, 0.0, 0.0)))
	if n.bone_idx.has("Thigh_R"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Thigh_R"]), q_lr)
	if n.bone_idx.has("Shin_R"):
		skel.set_bone_pose_rotation(int(n.bone_idx["Shin_R"]), Quaternion.from_euler(Vector3(-0.42 - 0.32 * spd_f, 0.0, 0.0)))
	if n.trauma != null:
		_break_ragdoll_limbs(n)


func _sync_ragdoll_to_cyclist(rg: RagdollInstance) -> void:
	var c := rg.cyclist
	if c == null or c.body == null or not is_instance_valid(c.body):
		return
	var torso_xf := rg.torso.global_transform
	var tb := torso_xf.basis.orthonormalized()
	var tb_inv := tb.inverse()
	c.body.global_transform = Transform3D(tb, torso_xf.origin - tb * Vector3(0.0, 1.08, 0.0))
	if c.rig != null and c.rig.head != null:
		c.rig.head.basis = tb_inv * rg.head.global_transform.basis.orthonormalized()
	if c.rig != null and c.rig.leg_l != null:
		c.rig.leg_l.basis = tb_inv * rg.leg_l.global_transform.basis.orthonormalized()
	if c.rig != null and c.rig.leg_r != null:
		c.rig.leg_r.basis = tb_inv * rg.leg_r.global_transform.basis.orthonormalized()


func _freeze_ragdoll(rg: RagdollInstance, free_physics_now: bool) -> void:
	if rg == null:
		return
	rg.frozen = true
	_active_ragdolls.erase(rg)
	for rb in rg.bodies:
		if is_instance_valid(rb):
			rb.freeze = true
			rb.collision_layer = 0
			rb.collision_mask = 0
	if free_physics_now:
		_free_ragdoll_physics(rg)
	else:
		if not _frozen_ragdolls.has(rg):
			_frozen_ragdolls.append(rg)


func _free_ragdoll_physics(rg: RagdollInstance) -> void:
	if rg == null:
		return
	_active_ragdolls.erase(rg)
	_frozen_ragdolls.erase(rg)
	if rg.root != null and is_instance_valid(rg.root):
		rg.root.queue_free()
	rg.root = null
	rg.bodies.clear()
	rg.joints.clear()


func _stabilize_injured_npc(n: CityNPC) -> void:
	## Firefighter ALS first-aid stabilization: clears ragdoll physics, restores citizen safely onto their feet!
	if n.ragdoll != null:
		_free_ragdoll_physics(n.ragdoll)
		n.ragdoll = null
	var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
	if world_data != null:
		p.y = maxf(p.y, world_data.sample_height(p.x, p.z))
	n.injured = false
	n.injured_timer = 0.0
	n.body.collision_layer = NPC_LAYER
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), p)
	n.pivot.position = Vector3.ZERO
	n.pivot.rotation = Vector3.ZERO
	n.react_mode = 1
	n.talk_timer = 4.5
	n.cur_speed = 0.0
	if n.skeleton != null:
		n.skeleton.reset_bone_poses()
		play_npc_clip(n, _own_gait(n) if not n.chair_parts.is_empty() else "idle_chat_b", 0.15)


func reset_all_ragdolls() -> int:
	## Cleanly frees every active & frozen Jolt ragdoll joint/body and restores all injured citizens & cyclists, with their
	## blood, dressings and bus passengers (see reset_all_trauma()).
	_clear_all_trauma()
	var count := 0
	var all_rgs: Array[RagdollInstance] = []
	all_rgs.append_array(_active_ragdolls)
	all_rgs.append_array(_frozen_ragdolls)
	for rg in all_rgs:
		if rg != null:
			_free_ragdoll_physics(rg)
			count += 1
	_active_ragdolls.clear()
	_frozen_ragdolls.clear()
	for n in npcs:
		if n.injured or n.ragdoll != null:
			if n.ragdoll != null:
				_free_ragdoll_physics(n.ragdoll)
				n.ragdoll = null
			n.injured = false
			n.injured_timer = 0.0
			n.body.collision_layer = NPC_LAYER
			n.pivot.position = Vector3.ZERO
			n.pivot.rotation = Vector3.ZERO
			if n.path != null:
				_place(n)
			else:
				var pos := n.body.position
				n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), pos)
			if n.skeleton != null:
				n.skeleton.reset_bone_poses()
				n.current_clip = ""
				play_npc_clip(n, _own_gait(n), 0.0)
	for c in cyclists:
		if c.injured or c.ragdoll != null:
			if c.ragdoll != null:
				_free_ragdoll_physics(c.ragdoll)
				c.ragdoll = null
			c.injured = false
			c.cur_speed = c.base_speed
			c.body.collision_layer = NPC_LAYER
			_place_cyclist(c, 0.0)
	return count


func get_active_ragdoll_count() -> int:
	return _active_ragdolls.size()


func _alert_witnesses_of_strike(hit_pos: Vector3, victim: CityNPC) -> void:
	## Nearby bystanders within 22 m immediately gasp, turn toward the victim, film or rush to check, & pop 911 bubbles!
	const SHOCK_LINES := [
		"OH GOD! CALL 911!",
		"HE'S DOWN! MEDIC!",
		"SOMEBODY HELP! CALL AN AMBULANCE!",
		"OH NO! ARE THEY BREATHING?!",
	]
	var r2 := WITNESS_RADIUS * WITNESS_RADIUS
	var bubbled := 0
	var checkers := 0
	for n in npcs:
		if n == victim or n.injured or n.ride == Ride.ABOARD or n.guardian != null:
			continue
		if n.pivot == null or not is_instance_valid(n.pivot) or not n.pivot.visible:
			continue
		if n.body == null or not is_instance_valid(n.body):
			continue
		var p := n.body.global_position if n.body.is_inside_tree() else n.body.position
		var to_v := Vector2(hit_pos.x - p.x, hit_pos.z - p.z)
		var d2 := to_v.length_squared()
		if d2 > r2:
			continue
		n.social_paused = false
		n.talk_timer = 0.0
		if to_v.length_squared() > 0.01:
			n.react_yaw = atan2(-to_v.x, -to_v.y)
		n.evac_from = hit_pos
		n.evac_is_manual = false
		n.bystander_act = BystanderAct.FILM_PHONE if (n.npc_id % 3) != 0 and _can_film(n) else BystanderAct.POINT_TALK
		if checkers < 2 and not n.is_child and d2 > 3.5 * 3.5 and n.path != null:
			# Closest 1-2 witnesses hurry closer along the sidewalk to check on the victim
			n.react_mode = 4
			n.evac_target_dist = 3.2
			n.prev_approach_d2 = d2
			n.react_timer = 6.0
			n.heading = _pick_toward_heading(n, hit_pos)
			checkers += 1
		else:
			n.react_mode = 3
			n.react_timer = 16.0
			n.cur_speed = 0.0
		_set_bystander_phone_visible(n, n.bystander_act == BystanderAct.FILM_PHONE)
		if bubbled < 2:
			_line_counter += 1
			_show_speech_bubble(n, SHOCK_LINES[(n.npc_id + _line_counter) % SHOCK_LINES.size()], 5.0)
			bubbled += 1


# --- V16 Kinetic trauma, bleeding, altered mentation & TriMet mass-casualty scenes ------------------------------
#   Everybody hurt carries a TraumaState and is stepped by _step_trauma() instead of the sidewalk AI until reset_all_trauma(),
#   recovery, or nobody is around any more. A ragdoll, when there is one, always finishes first. Passengers live in the
#   bus's own frame (nose -Z, curb side +X) until the wreck has stopped sliding.

static func triage_for_impact(delta_v_mps: float, striker_mass_kg: float = 1600.0) -> String:
	## START category for an unprotected person. A striker of 3 t or more (Cybertruck, bus, Engine 9) needs less speed.
	if delta_v_mps >= (RED_DV_HEAVY if striker_mass_kg >= HEAVY_STRIKER_KG else RED_DV):
		return "RED"
	return "YELLOW" if delta_v_mps >= YELLOW_DV else "GREEN"


func trigger_bus_crash_casualties(impact_pos: Vector3, impact_dir: Vector3, delta_v_mps: float, bus_body: Node3D = null, striker_label: String = "Vehicle") -> Dictionary:
	## Hurts the passengers of a struck TriMet bus: 2-3 RED, 2-3 YELLOW & 3-4 GREEN, or mostly GREEN when the bus was thrown
	## by less than YELLOW_DV. impact_dir: travel direction of the striker. Riders already aboard are used first. Calling it
	## again for the same bus changes nothing. Returns {red, yellow, green, total, line, striker, npc_ids, pos}, {} without models.
	ensure_motion_library()
	_init_ragdoll_resources()
	_load_citizen_scenes()
	_build_trauma_resources()
	if _bubble_pool.is_empty():
		_build_bubble_pool()
	if _citizen_models.is_empty() and not _scenes.has(PED_MODEL):
		return {}
	if bus_body != null:
		for old in _incidents:
			if old.bus_body == bus_body:
				return _incident_info(old)
	while _incidents.size() >= MAX_BUS_INCIDENTS:
		_clear_incident(_incidents[0])
	var inc := BusIncident.new()
	inc.bus_body = bus_body
	inc.has_bus = bus_body != null
	inc.impact_pos = impact_pos
	inc.striker = striker_label
	inc.delta_v = delta_v_mps
	inc.mass = _striker_mass_from_label(striker_label)
	inc.line = _bus_line_at(impact_pos)
	var dir := Vector3(impact_dir.x, 0.0, impact_dir.z)
	dir = dir.normalized() if dir.length_squared() > 1e-4 else Vector3.RIGHT
	if bus_body != null:
		inc.frame = _bus_frame(bus_body)
		if traffic_ref != null:
			var v := traffic_ref.find_vehicle(bus_body)
			if v != null:
				inc.half_wid = v.half_wid
				inc.half_len = v.half_len
				inc.walk_in = v.rig != null
	else:
		# No bus to measure: the passengers come out on the side away from the striker.
		inc.frame = Transform3D(Basis(dir, Vector3.UP, dir.cross(Vector3.UP)), Vector3(impact_pos.x, _trauma_ground(impact_pos)["y"], impact_pos.z) + dir * inc.half_wid)
	inc.last_origin = inc.frame.origin
	inc.settled = bus_body == null
	_incidents.append(inc)

	var full := delta_v_mps >= YELLOW_DV
	var reds := _trauma_rng.randi_range(2, 3) if full else 0
	var yellows := _trauma_rng.randi_range(2, 3) if full else _trauma_rng.randi_range(1, 2)
	var greens := _trauma_rng.randi_range(3, 4) if full else 5
	var taken := PackedVector3Array()
	var red_npcs: Array[CityNPC] = []
	var doors := [-4.6, -0.1] if inc.half_len > 5.0 else [-inc.half_len * 0.5, 0.0]
	for i in range(reds):
		var n := _take_occupant(inc)
		_assign_trauma(n, "RED", delta_v_mps, inc.mass, "bus", i)
		var t := n.trauma
		if i == 0 and inc.walk_in:
			t.local = Vector3(0.05, TrafficManager.BUS_FLOOR_Y, -2.2)        # on the floor of the aisle
			t.local_yaw = 0.0
			t.in_bus = true
		else:
			var want: Vector3 = [Vector3(2.7, 0.0, -7.0), Vector3(2.7, 0.0, -2.4), Vector3(2.9, 0.0, 2.6)][i]
			t.local = _clear_slot(inc, want, taken, 1.5)
			t.local_yaw = _trauma_rng.randf_range(-0.35, 0.35) + (PI if _trauma_rng.randf() < 0.5 else 0.0)
			taken.append(t.local)
		red_npcs.append(n)
	var walkers: Array[CityNPC] = []
	for i in range(yellows):
		var n := _take_occupant(inc)
		_assign_trauma(n, "YELLOW", delta_v_mps, inc.mass, "bus", i)
		n.trauma.local = _clear_slot(inc, [Vector3(4.6, 0.0, -0.6), Vector3(3.7, 0.0, -6.2), Vector3(4.2, 0.0, 5.0)][i], taken, 1.1)
		n.trauma.local_yaw = -PI * 0.5 + _trauma_rng.randf_range(-0.5, 0.5)      # facing away from the bus
		taken.append(n.trauma.local)
		walkers.append(n)
	var outside_reds: Array[CityNPC] = []
	for r in red_npcs:
		if not r.trauma.in_bus:
			outside_reds.append(r)
	for i in range(greens):
		var n := _take_occupant(inc)
		_assign_trauma(n, "GREEN", delta_v_mps, inc.mass, "bus", i)
		var t := n.trauma
		if i % 2 == 1 and not outside_reds.is_empty():
			# Kneels on the far side of somebody bleeding
			t.aid = outside_reds.pop_front()
			t.goal = Posture.KNEELING
			_kneel_beside(n, inc)
		else:
			t.goal = Posture.PACING if i == 2 else Posture.WAVING
			t.local = _clear_slot(inc, [Vector3(4.9, 0.0, -4.2), Vector3(5.2, 0.0, -2.2), Vector3(5.2, 0.0, 1.2), Vector3(5.0, 0.0, 3.4), Vector3(5.6, 0.0, -7.6)][i], taken, 1.1)
			t.local_yaw = -PI * 0.5
			taken.append(t.local)
		walkers.append(n)
	# The walking wounded leave by the nearer doorway, one after the other.
	var queue := [0, 0]
	for n in walkers:
		var t := n.trauma
		var d := 0 if t.local.z < (doors[0] + doors[1]) * 0.5 else 1
		var place: int = queue[d]
		queue[d] += 1
		t.delay = 0.25 + 0.55 * float(place)
		t.in_bus = inc.walk_in
		var inside := Vector3(0.12, TrafficManager.BUS_FLOOR_Y, doors[d] + 0.46 * float(place))
		t.route = PackedVector3Array()
		if inc.walk_in:
			t.route.append(Vector3(0.45, 0.0, doors[d]))
		t.route.append(Vector3(inc.half_wid + 0.75, 0.0, doors[d]))
		if t.local.z > 3.0:
			t.route.append(Vector3(4.4, 0.0, 1.6))          # around whoever lies by the rear doorway
		t.route.append(t.local)
		t.spot = inside if inc.walk_in else Vector3(inc.half_wid + 0.45, 0.0, doors[d] + 0.46 * float(place))
		t.posture = Posture.WALKING
	for n in red_npcs:
		n.trauma.spot = n.trauma.local
		n.trauma.posture = n.trauma.goal
	for n in inc.members:
		_place_in_incident(n)
		_pose_trauma(n, 0.0, true)
	_alert_witnesses_of_strike(impact_pos, null)
	_play_impact_sound(impact_pos, _gasp_wav, 2.0)
	_incident_callout(inc)
	inc.call_t = 1.4
	var info := _incident_info(inc)
	bus_mass_casualty.emit(info)
	return info


func get_trauma_summary() -> Dictionary:
	## {total, red, yellow, green, stabilized, active_bleeding, fractures, altered_mentation, min_gcs, frantic, bus_occupants,
	## incidents, blood_decals, blood_decal_cap, victims: [one dictionary per injured person]}
	var out := {"total": 0, "red": 0, "yellow": 0, "green": 0, "stabilized": 0, "active_bleeding": 0, "fractures": 0,
		"altered_mentation": 0, "min_gcs": 15, "frantic": 0, "bus_occupants": 0, "incidents": _incidents.size(),
		"blood_decals": get_active_blood_decal_count(), "blood_decal_cap": MAX_BLOOD_DECALS}
	var victims: Array[Dictionary] = []
	for n in npcs:
		var t := n.trauma
		if t == null:
			continue
		out["total"] += 1
		out[t.triage.to_lower()] += 1
		out["stabilized"] += int(t.treated)
		out["active_bleeding"] += int(t.bleeding_rate > 0.0)
		out["fractures"] += int(not t.fractures.is_empty())
		out["altered_mentation"] += int(t.gcs < 15)
		out["min_gcs"] = mini(out["min_gcs"], t.gcs)
		out["frantic"] += int(t.triage == "GREEN" and not t.calm)
		out["bus_occupants"] += int(t.incident != null)
		victims.append(_trauma_info(n))
	out["victims"] = victims
	return out


func get_active_blood_decal_count() -> int:
	var count := 0
	for b in _blood:
		count += int(b.owner != null)
	return count


func reset_all_trauma() -> int:
	## Everybody is well again: passengers are back aboard, pedestrians on their sidewalk, all blood & dressings gone.
	## Returns how many people that were. reset_all_ragdolls() does the same.
	var count := 0
	for n in npcs:
		count += int(n.trauma != null)
	reset_all_ragdolls()
	return count


func clear_bus_casualties(bus_body: Node3D) -> int:
	## Removes the casualties of one bus, for a wreck that is being cleared away or staged again.
	for inc in _incidents:
		if inc.has_bus and inc.bus_body == bus_body:
			var count := inc.members.size()
			_clear_incident(inc)
			return count
	return 0


func _incident_info(inc: BusIncident) -> Dictionary:
	var out := {"red": 0, "yellow": 0, "green": 0, "total": inc.members.size(), "line": inc.line, "striker": inc.striker,
		"delta_v_mps": inc.delta_v, "pos": inc.impact_pos}
	var ids := PackedInt32Array()
	for n in inc.members:
		out[n.trauma.triage.to_lower()] += 1
		ids.append(n.npc_id)
	out["npc_ids"] = ids
	return out


func _trauma_info(n: CityNPC) -> Dictionary:
	var t := n.trauma
	return {"npc_id": n.npc_id, "name": n.npc_name, "triage": t.triage, "gcs": t.gcs, "mentation": Mentation.keys()[t.mentation],
		"posture": Posture.keys()[t.posture], "injuries": t.injuries.duplicate(), "fractures": t.fractures.duplicate(),
		"bleeding_rate": t.bleeding_rate, "blood_size_m": t.blood.size() if t.blood != null else 0.0, "delta_v_mps": t.delta_v,
		"stabilized": t.treated, "bus": t.incident != null, "pos": _trauma_anchor(n)}


static func _striker_mass_from_label(label: String) -> float:
	var low := label.to_lower()
	if "engine" in low:
		return VehicleCrashPhysics.VEHICLE_MASS_KG["engine9"]
	if "cybertruck" in low:
		return VehicleCrashPhysics.VEHICLE_MASS_KG["v15_car_tesla_cybertruck"]
	return 12500.0 if "bus" in low or "trimet" in low else 1800.0


func _bus_line_at(at: Vector3) -> int:
	var street := world_data.find_nearest_street(at.x, at.z).to_lower() if world_data != null else ""
	if "belmont" in street:
		return 15
	return 75 if "chavez" in street or "39th" in street else 14


func _bus_frame(body: Node3D) -> Transform3D:
	var xf := body.global_transform if body.is_inside_tree() else body.transform
	var back := Vector3(xf.basis.z.x, 0.0, xf.basis.z.z).normalized()
	return Transform3D(Basis(Vector3.UP.cross(back), Vector3.UP, back), xf.origin)


func _take_occupant(inc: BusIncident) -> CityNPC:
	var n: CityNPC
	if not _aboard.is_empty():
		n = _aboard.pop_front()
		n.ride = Ride.NONE
		n.body.visible = true
		n.rig.tier = -1
	else:
		n = _make_npc(Kind.WALKER)
		n.persona = "TriMet Passenger"
		n.trauma_extra = true
	n.bus = null
	n.react_mode = 0
	inc.members.append(n)
	return n


func _clear_slot(inc: BusIncident, want: Vector3, taken: PackedVector3Array, gap: float) -> Vector3:
	## Free ground near `want` (bus frame): off the walls, away from the striker and from everybody in `taken`.
	var space := get_world_3d().direct_space_state if is_inside_tree() else null
	var hit := inc.frame.affine_inverse() * inc.impact_pos
	var best := want
	var best_cost := INF
	if _slot_offsets.is_empty():
		for dx: float in [0.0, -0.8, 0.9, -1.6, -2.4, 1.8]:
			for dz: float in [0.0, 1.2, -1.2, 2.4, -2.4, 3.6, -3.6, 5.0, -5.0]:
				_slot_offsets.append(Vector2(dx, dz))
		_slot_offsets.sort_custom(func(p: Vector2, q: Vector2) -> bool: return p.length_squared() < q.length_squared())
	for off in _slot_offsets:
		var c := Vector3(maxf(want.x + off.x, inc.half_wid + 0.9), 0.0, want.z + off.y)
		var w := inc.frame * c
		var cost := off.length()
		if _wall_hit(Vector2(w.x, w.z), BUILDING_MARGIN) >= 0:
			cost += 100.0
		if hit.x > 0.0 and Vector2(c.x - hit.x, c.z - hit.z).length() < 3.6:
			cost += 60.0
		for o in taken:
			if Vector2(o.x - c.x, o.z - c.z).length() < gap:
				cost += 20.0
		if space != null and cost < best_cost:
			var q := PhysicsShapeQueryParameters3D.new()
			q.shape = _slot_ball
			q.transform = Transform3D(Basis.IDENTITY, Vector3(w.x, _trauma_ground(w)["y"] + 0.62, w.z))
			q.collision_mask = 2 | 4 | 16
			for h in space.intersect_shape(q, 8):
				if not (h["collider"] is AnimatableBody3D and (h["collider"] as Node).name.begins_with("NPC_")):
					cost += 40.0
					break
		if cost < best_cost:
			best_cost = cost
			best = c
		if cost <= off.length():
			break
	return best


func _kneel_beside(n: CityNPC, inc: BusIncident) -> void:
	## On the far side of the patient, or on the bus's side when a wall is in the way.
	var t := n.trauma
	t.local = t.aid.trauma.local + Vector3(0.66, 0.0, 0.0)
	var w := inc.frame * t.local
	if _wall_hit(Vector2(w.x, w.z), BUILDING_MARGIN) >= 0:
		t.local = t.aid.trauma.local - Vector3(0.66, 0.0, 0.0)
	t.local_yaw = PI * 0.5


func _refit_slots(inc: BusIncident) -> void:
	## The bus slid on after the impact. Whoever would now end up in a wall, or in somebody else, gets another place.
	var taken := PackedVector3Array()
	for n in inc.members:
		var t := n.trauma
		if t.triage == "RED" and t.in_bus or t.aid != null:
			continue
		var fit := _clear_slot(inc, t.local, taken, 1.5 if t.triage == "RED" else 1.1)
		if t.triage == "RED":
			t.spot = fit
		else:
			t.route[-1] = fit
		t.local = fit
		taken.append(fit)
	for n in inc.members:
		if n.trauma.aid != null:
			_kneel_beside(n, inc)
			n.trauma.route[-1] = n.trauma.local
		_place_in_incident(n)


func _trauma_ground(p: Vector3) -> Dictionary:
	## Surface below p as {y, n}: what the player stands on, or the visible road where no collision is loaded.
	var seen := world_data.sample_walk_height(p.x, p.z) if world_data != null else p.y
	if is_inside_tree():
		_ground_ray.from = Vector3(p.x, maxf(p.y, seen) + 0.9, p.z)
		_ground_ray.to = Vector3(p.x, minf(p.y, seen) - 1.2, p.z)
		var hit := get_world_3d().direct_space_state.intersect_ray(_ground_ray)
		if not hit.is_empty() and (hit["normal"] as Vector3).y > 0.6:
			var y: float = (hit["position"] as Vector3).y
			return {"y": maxf(y, seen) if absf(y - seen) < 0.25 else y, "n": hit["normal"]}
	return {"y": seen, "n": world_data.sample_normal(p.x, p.z) if world_data != null else Vector3.UP}


# Who has what ---------------------------------------------------------------------------------------------------

func _assign_trauma(n: CityNPC, triage: String, delta_v: float, mass: float, mechanism: String, variant: int = -1) -> TraumaState:
	_build_trauma_resources()
	var t := TraumaState.new()
	n.trauma = t
	t.triage = triage
	t.delta_v = delta_v
	t.mass = mass
	t.mechanism = mechanism
	t.phase = _trauma_rng.randf() * TAU
	t.incident = _incidents[-1] if mechanism == "bus" else null
	if variant < 0:
		variant = _trauma_rng.randi_range(0, 3)
	var right := _trauma_rng.randf() < 0.5
	var s := "_R" if right else "_L"
	var side := "RIGHT" if right else "LEFT"
	match triage:
		"RED":
			match variant % 4:
				0:
					t.injuries = ["OPEN %s FEMUR FRACTURE" % side, "ACTIVE ARTERIAL HEMORRHAGE"]
					t.fractures = ["Thigh" + s]
					t.wound = "Thigh" + s
					t.gcs = _trauma_rng.randi_range(8, 11)
					t.bleeding_rate = 300.0
					t.treatment = "Tourniquet high & tight, bleeding controlled, %s leg splinted" % side.to_lower()
				1:
					t.injuries = ["CLOSED HEAD INJURY / TBI", "SCALP LACERATION WITH HEAVY BLEEDING", "%s WRIST FRACTURE" % side]
					t.fractures = ["Forearm" + s]
					t.wound = "Head"
					t.gcs = _trauma_rng.randi_range(6, 8)
					t.bleeding_rate = 140.0
					t.treatment = "Direct pressure & dressing on the scalp, C-spine held, airway open, high-flow O2"
				2:
					t.injuries = ["UNSTABLE PELVIC FRACTURE", "DEEP %s THIGH LACERATION" % side, "CONCUSSION"]
					t.fractures = ["Pelvis"]
					t.wound = "Thigh" + s
					t.gcs = _trauma_rng.randi_range(7, 10)
					t.bleeding_rate = 220.0
					t.treatment = "Pelvic binder on, wound packed, direct pressure holding"
				_:
					t.injuries = ["FLAIL CHEST, %s RIBS 4-8" % side, "%s FOREARM LACERATION, ACTIVE BLEEDING" % side]
					t.fractures = ["Ribs", "Forearm" + s]
					t.wound = "Forearm" + s
					t.gcs = _trauma_rng.randi_range(9, 12)
					t.bleeding_rate = 160.0
					t.treatment = "Forearm tourniquet, chest wall supported, high-flow O2"
			t.goal = [Posture.SUPINE, Posture.LATERAL, Posture.SUPINE, Posture.FETAL][variant % 4]
			if mechanism == "bus":
				t.gcs = mini(t.gcs, 9)
			t.mentation = Mentation.OBTUNDED if t.gcs <= 10 else Mentation.CONFUSED
			t.resp_rate = 8 if t.gcs <= 8 else 32
		"YELLOW":
			t.goal = Posture.SEATED
			match variant % 4:
				0:
					t.injuries = ["CLOSED %s RADIUS FRACTURE" % side, "FOREARM LACERATION"]
					t.fractures = ["Forearm" + s]
					t.wound = "Forearm" + s
					t.treatment = "Bleeding controlled, %s forearm splinted & slung" % side.to_lower()
				1:
					t.injuries = ["%s CLAVICLE FRACTURE" % side, "FOREHEAD LACERATION", "CONCUSSION"]
					t.fractures = ["Shoulder" + s]
					t.wound = "Head"
					t.treatment = "Forehead dressed, sling & swathe on, watching for head-injury signs"
					if mechanism == "bus":
						t.goal = Posture.WALKING         # wanders about, confused
				2:
					t.injuries = ["%s TIB-FIB FRACTURE" % side, "SHIN LACERATION"]
					t.fractures = ["Shin" + s]
					t.wound = "Shin" + s
					t.treatment = "Bleeding controlled, %s lower leg splinted, not bearing weight" % side.to_lower()
				_:
					t.injuries = ["%s RIB FRACTURES" % side, "FLANK LACERATION"]
					t.fractures = ["Ribs"]
					t.wound = "Chest"
					t.treatment = "Flank dressed, position of comfort, O2 on"
			t.gcs = _trauma_rng.randi_range(12, 13) if mechanism == "bus" else _trauma_rng.randi_range(13, 14)
			t.mentation = Mentation.AGITATED if variant % 4 == 3 else Mentation.CONFUSED
			t.bleeding_rate = 40.0
			t.resp_rate = 24
		_:
			t.injuries = [["CONTUSIONS", "ABRASIONS"], ["NECK STRAIN", "BRUISED SHOULDER"], ["ACUTE STRESS REACTION"], ["BRUISED KNEE", "ABRASIONS"]][variant % 4]
			t.gcs = 15
			t.mentation = Mentation.ALERT
			t.goal = Posture.PACING
			t.treatment = "Minor injuries only, checked over & moved to the walking-wounded area"
			t.resp_rate = 26
	if (n.mobility == Mobility.MANUAL_CHAIR or n.mobility == Mobility.POWER_CHAIR) and t.goal in [Posture.PACING, Posture.WALKING]:
		t.goal = Posture.SEATED             # on the ground beside the chair
	n.injured = true
	n.injured_timer = 0.0
	n.cur_speed = 0.0
	n.dive_timer = 0.0
	n.react_mode = 0
	n.siren_cover = false
	n.social_paused = false
	n.body.collision_layer = 0
	if n.anim_player != null:
		n.anim_player.stop()
		n.current_clip = ""
	for extra: MeshInstance3D in [n.mesh_umbrella, n.mesh_smartphone, n.mesh_coffee, n.mesh_grocery, n.mesh_cane, n.bystander_phone]:
		if extra != null and is_instance_valid(extra):
			extra.visible = false
	n.umbrella_raise = 0.0
	n.umbrella_hold = 0.0
	n.carry_hold = 0.0
	n.cane_hold = 0.0
	n.gaze_on = false
	n.head_yaw_cur = 0.0
	n.head_pitch_cur = 0.0
	n.pivot.position = Vector3.ZERO
	if t.wound != "" and n.skeleton != null:
		_wrap(n, t.wound, _stain_mat, 1.0, 0.16, 0.0)
	return t


func _park_chair(n: CityNPC) -> void:
	## The rider is thrown out: the chair stays where it was hit, on its side.
	if n.chair_parts.is_empty() or n.chair_parked or not n.body.is_inside_tree():
		return
	n.chair_parked = true
	var at := n.body.global_transform
	var edge := at.origin + at.basis.x.normalized() * 0.36 * n.stature
	var tip := Transform3D(Basis(at.basis.z.normalized(), -PI * 0.5), Vector3.ZERO)
	for part in n.chair_parts:
		var was := part.global_transform
		part.top_level = true
		part.global_transform = Transform3D(Basis.IDENTITY, edge) * tip * Transform3D(Basis.IDENTITY, -edge) * was


func _fetch_chair(n: CityNPC) -> void:
	## Back under its rider.
	if not n.chair_parked:
		return
	n.chair_parked = false
	for i in range(n.chair_parts.size()):
		n.chair_parts[i].top_level = false
		n.chair_parts[i].transform = n.chair_rests[i]


# Stepping -------------------------------------------------------------------------------------------------------

func _step_incidents(delta: float, eye: Vector3, has_cam: bool) -> void:
	for inc: BusIncident in _incidents.duplicate():
		inc.age += delta
		if inc.has_bus:
			if not is_instance_valid(inc.bus_body):
				_clear_incident(inc)
				continue
			var now := _bus_frame(inc.bus_body)
			if not inc.settled:
				var moved := now.origin.distance_to(inc.last_origin)
				inc.still = inc.still + delta if moved < 0.15 * delta else 0.0
				inc.settled = inc.still > 0.2 or inc.age > 6.0
				inc.slid += moved
				inc.frame = now
				inc.last_origin = now.origin
				if inc.settled and inc.slid > 0.3:
					_refit_slots(inc)
			elif now.origin.distance_to(inc.frame.origin) > 8.0:
				_clear_incident(inc)            # repaired & back on its route
				continue
		if has_cam and inc.age > TRAUMA_MIN_AGE and eye.distance_to(inc.frame.origin) > TRAUMA_FORGET_DIST:
			_clear_incident(inc)
			continue
		inc.call_t -= delta
		if inc.call_t <= 0.0:
			inc.call_t = _trauma_rng.randf_range(2.0, 3.2)
			_incident_callout(inc)


func _step_trauma(n: CityNPC, delta: float, eye: Vector3, has_cam: bool) -> void:
	var t := n.trauma
	t.age += delta
	n.injured_timer += delta
	if n.ragdoll != null:
		if not n.ragdoll.frozen:
			return                      # still tumbling
		t.down_t += delta
		if t.triage != "RED" and t.down_t > (1.3 if t.triage == "YELLOW" else 0.7):
			_rise_from_ragdoll(n)
	var d2 := n.body.position.distance_squared_to(eye) if has_cam else 0.0
	if has_cam and (_tick + n.npc_id) % 8 == 0:
		_set_tier(n.rig, n.body, d2, n.skeleton != null)
	n.skel_far_hidden = false
	n.pivot.visible = true
	var inc := t.incident
	if inc != null:
		if inc.settled and n.ragdoll == null:
			_walk_out(n, delta)
		elif not inc.settled:
			_place_in_incident(n)
	elif n.ragdoll == null:
		_wander_hurt(n, delta)
		if t.triage == "GREEN" and t.age > MINOR_RECOVER_SEC and not t.treated or t.treated and t.triage == "GREEN" and t.treated_t > 6.0:
			_recover(n)
			return
	t.treated_t += delta if t.treated else 0.0
	if t.incident == null and has_cam and t.age > TRAUMA_MIN_AGE and d2 > TRAUMA_FORGET_DIST * TRAUMA_FORGET_DIST:
		_recover(n)
		return
	_step_bleeding(n, delta)
	if n.ragdoll == null:
		var every := 1 if d2 < SKEL_LOD0_DIST * SKEL_LOD0_DIST else (3 if d2 < SKEL_LOD2_DIST * SKEL_LOD2_DIST else 12)
		if (_tick + n.npc_id) % every == 0:
			_pose_trauma(n, delta * float(every), false)
	elif t.triage == "RED":
		_breathe_down(n)
	if t.incident == null and not t.calm:
		t.call_t -= delta
		if t.call_t <= 0.0 and d2 < 40.0 * 40.0:
			t.call_t = _trauma_rng.randf_range(5.0, 8.0)
			_show_speech_bubble(n, _trauma_line(n), 3.4)


func _place_in_incident(n: CityNPC) -> void:
	var t := n.trauma
	var w := t.incident.frame * t.spot
	if not t.in_bus:
		w.y = _trauma_ground(w)["y"]
	n.yaw = t.incident.frame.basis.get_euler().y + t.local_yaw
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), w)


func _walk_out(n: CityNPC, dt: float) -> void:
	## Out of the doorway and along the route to the place this person ends up in, then whatever they do there.
	var t := n.trauma
	var inc := t.incident
	if t.arrived:
		_act_in_place(n, dt)
		return
	if t.delay > 0.0:
		t.delay -= dt
		return
	t.walk_t += dt
	if t.leg >= t.route.size() or t.walk_t > 14.0:      # late: something is in the way, so here will do
		t.arrived = true
		n.cur_speed = 0.0
		t.posture = t.goal
		t.home = n.body.position
		if t.goal in [Posture.WAVING, Posture.PACING, Posture.WALKING, Posture.STANDING]:
			n.body.collision_layer = NPC_LAYER
		return
	var to := inc.frame * t.route[t.leg]
	var spd := 0.8 if t.triage == "YELLOW" else (2.3 if t.leg > 0 or not inc.walk_in else 1.3)
	if _hurry_to(n, to, spd, dt):
		t.leg += 1


func _hurry_to(n: CityNPC, to: Vector3, spd: float, dt: float) -> bool:
	## Walks straight to a world position. True on arrival.
	var t := n.trauma
	var p := n.body.position
	var rel := Vector2(to.x - p.x, to.z - p.z)
	var dist := rel.length()
	if dist < 0.08:
		return true
	var err := wrapf(atan2(-rel.x, -rel.y) - n.yaw, -PI, PI)
	n.yaw = wrapf(n.yaw + clampf(err, -8.0 * dt, 8.0 * dt), -PI, PI)
	n.cur_speed = move_toward(n.cur_speed, spd, 5.0 * dt)
	var go := minf(n.cur_speed * clampf(cos(err) + 0.2, 0.0, 1.0) * dt, dist)
	p.x += rel.x / dist * go
	p.z += rel.y / dist * go
	var y := INF
	if t.incident != null and t.in_bus:
		var at := t.incident.frame.affine_inverse() * p
		if at.x < t.incident.half_wid - 0.02:
			y = t.incident.frame.origin.y + TrafficManager.BUS_FLOOR_Y
		else:
			var down := smoothstep(0.0, 0.6, at.x - t.incident.half_wid + 0.02)
			y = lerpf(t.incident.frame.origin.y + TrafficManager.BUS_FLOOR_Y, _trauma_ground(p)["y"], down)
			t.in_bus = down < 1.0
	p.y = _trauma_ground(p)["y"] if y == INF else y
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), p)
	if not t.in_bus:
		_guard_npc(n)
	return false


func _act_in_place(n: CityNPC, dt: float) -> void:
	var t := n.trauma
	match t.posture:
		Posture.PACING:
			if t.calm:
				t.posture = Posture.STANDING
			elif _hurry_to(n, t.home + (t.incident.frame.basis.z if t.incident != null else Vector3.BACK.rotated(Vector3.UP, t.phase)) * 1.4 * t.pace, 1.9, dt):
				t.pace = -t.pace
		Posture.WALKING:
			# Disoriented: a few slow steps one way, a halt, a few steps another
			if t.calm:
				t.posture = Posture.SEATED
				n.body.collision_layer = 0
				return
			t.delay -= dt
			if t.delay > 0.0:
				n.cur_speed = move_toward(n.cur_speed, 0.0, 3.0 * dt)
			elif _hurry_to(n, t.home + Vector3.RIGHT.rotated(Vector3.UP, t.pace * 2.4 + t.phase) * 0.9, 0.55, dt):
				t.pace += 1.0
				t.delay = _trauma_rng.randf_range(1.2, 3.0)
		Posture.KNEELING:
			n.cur_speed = 0.0
			if t.aid != null and t.aid.trauma != null:
				_turn_to(n, _trauma_anchor(t.aid), dt)
		Posture.WAVING, Posture.STANDING:
			n.cur_speed = 0.0
			if t.calm:
				t.posture = Posture.STANDING
			_turn_to(n, _help_position(n), dt)
		_:
			n.cur_speed = 0.0


func _wander_hurt(n: CityNPC, dt: float) -> void:
	## A struck pedestrian who is back up, or sat down.
	var t := n.trauma
	if not t.arrived:
		t.arrived = true
		t.home = n.body.position
		t.posture = t.goal
	_act_in_place(n, dt)


func _turn_to(n: CityNPC, at: Vector3, dt: float) -> void:
	var rel := Vector2(at.x - n.body.position.x, at.z - n.body.position.z)
	if rel.length_squared() > 0.01:
		n.yaw = rotate_toward(n.yaw, atan2(-rel.x, -rel.y), 4.0 * dt)
		n.body.basis = Basis(Vector3.UP, n.yaw)


func _help_position(n: CityNPC) -> Vector3:
	## Whoever they are waving at: the player on foot, else Engine 9, else the street.
	var p := n.body.position
	if _player_pos.is_finite() and _player_pos.distance_to(p) < 45.0:
		return _player_pos
	if _e9_valid and _e9_pos.distance_to(p) < 120.0:
		return _e9_pos
	return n.trauma.incident.impact_pos if n.trauma.incident != null else p - n.body.basis.z


func _rise_from_ragdoll(n: CityNPC) -> void:
	## From where the ragdoll came to rest into the seated or standing pose, without a jump: the pelvis keeps its world pose
	## and _pose_trauma() blends from there.
	var t := n.trauma
	var skel := n.skeleton
	var pi := int(n.bone_idx.get("Pelvis", -1)) if skel != null else -1
	var was := skel.global_transform * skel.get_bone_global_pose(pi) if pi >= 0 and skel.is_inside_tree() else Transform3D.IDENTITY
	var p := _trauma_anchor(n)
	_free_ragdoll_physics(n.ragdoll)
	n.ragdoll = null
	p.y = _trauma_ground(p)["y"]
	n.body.transform = Transform3D(Basis(Vector3.UP, n.yaw), p)
	_guard_npc(n)
	t.posture = t.goal
	if pi >= 0 and skel.is_inside_tree():
		var now := skel.global_transform.affine_inverse() * was
		skel.set_bone_pose_position(pi, now.origin)
		skel.set_bone_pose_rotation(pi, now.basis.orthonormalized().get_rotation_quaternion())
	if t.goal != Posture.SEATED:
		n.body.collision_layer = NPC_LAYER


func _recover(n: CityNPC) -> void:
	## Well enough to go: back to the sidewalk.
	var inc := n.trauma.incident
	if inc != null:
		inc.members.erase(n)
	_drop_trauma(n)
	_stabilize_injured_npc(n)
	n.react_mode = 0
	n.talk_timer = 0.0
	n.paused = false
	_guard_npc(n)


# Blood ----------------------------------------------------------------------------------------------------------

func _step_bleeding(n: CityNPC, delta: float) -> void:
	var t := n.trauma
	if t.bleeding_rate <= 0.0 or t.incident != null and not t.incident.settled:
		return
	var down := t.posture in [Posture.SUPINE, Posture.LATERAL, Posture.FETAL, Posture.PRONE, Posture.SEATED] or n.ragdoll != null
	if not down or t.age < 0.5 or t.incident != null and not t.arrived and t.triage != "RED":
		return
	if t.blood == null:
		t.blood = _take_blood(n)
	var b := t.blood
	if b.owner != n:
		t.blood = null                  # the pool needed it elsewhere
		return
	if b.grown < 1.0:
		b.grown = minf(b.grown + delta / b.fill_sec, 1.0)
		b.show_size()


func _take_blood(n: CityNPC) -> BloodPuddle:
	var t := n.trauma
	var b: BloodPuddle = null
	for c in _blood:
		if c.owner == null:
			b = c
			break
	if b == null:
		b = _blood[0]
		for c in _blood:
			if c.serial < b.serial:
				b = c
	_blood_serial += 1
	b.serial = _blood_serial
	b.owner = n
	b.grown = 0.0
	b.full = clampf(0.30 + sqrt(t.bleeding_rate) * 0.045, 0.3, 1.15)
	b.fill_sec = 12.0 - 6.0 * clampf(t.bleeding_rate / 300.0, 0.0, 1.0)      # 6 s for an artery, 12 s for an ooze
	# Below the wound, a little to its outside so it is not hidden under the body
	var at := _trauma_anchor(n)
	if n.skeleton != null and n.skeleton.is_inside_tree() and n.bone_idx.has(t.wound):
		var g := n.skeleton.global_transform * n.skeleton.get_bone_global_pose(int(n.bone_idx[t.wound]))
		at = g * (Vector3(0.0, 0.12, 0.0) if t.wound == "Head" or t.wound == "Chest" else Vector3(0.0, -0.2, 0.0))
	var n_up := Vector3.UP
	if t.in_bus and t.incident != null:
		at.y = t.incident.frame.origin.y + TrafficManager.BUS_FLOOR_Y
	else:
		var g := _trauma_ground(Vector3(at.x, n.body.position.y if n.ragdoll == null else at.y, at.z))
		at.y = g["y"]
		n_up = g["n"]
	b.at = at + n_up * (0.012 + 0.0006 * float(b.serial % 8))       # overlapping pools never flicker
	b.turn = Basis(Quaternion(Vector3.UP, n_up)) * Basis(Vector3.UP, _trauma_rng.randf() * TAU)
	b.show_size()
	b.node.visible = true
	return b


func _build_trauma_resources() -> void:
	if not _blood.is_empty():
		return
	_trauma_rng.seed = 91120
	_ground_ray = PhysicsRayQueryParameters3D.new()
	_ground_ray.collision_mask = 1
	_slot_ball = SphereShape3D.new()
	_slot_ball.radius = 0.34
	var meshes: Array[PlaneMesh] = [_blood_mesh(4141), _blood_mesh(977)]
	for i in range(MAX_BLOOD_DECALS):
		var b := BloodPuddle.new()
		b.node = MeshInstance3D.new()
		b.node.name = "BloodPool_%d" % i
		b.node.mesh = meshes[i % 2]
		b.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		b.node.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		b.node.visibility_range_end = 70.0
		b.node.visible = false
		add_child(b.node)
		_blood.append(b)
	_stain_mat = StandardMaterial3D.new()
	_stain_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_stain_mat.albedo_texture = (meshes[1].material as StandardMaterial3D).albedo_texture
	_stain_mat.albedo_color = Color(1.0, 0.85, 0.85, 0.88)
	_stain_mat.roughness = 0.42
	_gauze_mat = StandardMaterial3D.new()
	_gauze_mat.albedo_color = Color(0.86, 0.84, 0.79)
	_gauze_mat.roughness = 0.95
	_strap_mat = StandardMaterial3D.new()
	_strap_mat.albedo_color = Color(0.04, 0.04, 0.045)
	_strap_mat.roughness = 0.8
	var splint := StandardMaterial3D.new()
	splint.albedo_color = Color(0.90, 0.36, 0.06)
	splint.roughness = 0.75
	_splint_mesh = BoxMesh.new()
	_splint_mesh.size = Vector3(0.018, 0.30, 0.085)
	_splint_mesh.material = splint
	for tag: String in ["RED", "YELLOW", "GREEN"]:
		var m := StandardMaterial3D.new()
		m.albedo_color = {"RED": Color(0.78, 0.04, 0.05), "YELLOW": Color(0.95, 0.76, 0.06), "GREEN": Color(0.06, 0.50, 0.16)}[tag]
		m.roughness = 0.6
		m.cull_mode = BaseMaterial3D.CULL_DISABLED
		var q := QuadMesh.new()
		q.size = Vector2(0.075, 0.13)
		q.material = m
		_tag_meshes[tag] = q


func _blood_mesh(noise_seed: int) -> PlaneMesh:
	## Irregular wet pool, 1 m across: almost black where it is deep, crimson at the thin rim.
	const SIZE := 96
	var noise := FastNoiseLite.new()
	noise.seed = noise_seed
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.fractal_octaves = 3
	noise.frequency = 0.9
	var img := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RGBA8)
	for y in range(SIZE):
		for x in range(SIZE):
			var q := (Vector2(x + 0.5, y + 0.5) / SIZE) * 2.0 - Vector2.ONE
			var r := q.length()
			var way := q / maxf(r, 0.001)
			var edge := 0.74 + 0.22 * noise.get_noise_2d(way.x * 1.4, way.y * 1.4) + 0.05 * noise.get_noise_2d(q.x * 5.0 + 9.0, q.y * 5.0)
			var u := r / edge
			var deep := 1.0 - smoothstep(0.55, 0.95, u)
			var a := lerpf(0.72, 0.96, deep) * (1.0 - smoothstep(0.90, 1.03, u)) * (1.0 - smoothstep(0.92, 1.0, r))
			img.set_pixel(x, y, Color(Color(0.26, 0.008, 0.010).lerp(Color(0.085, 0.003, 0.005), deep), a))
	img.generate_mipmaps()
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.albedo_texture = ImageTexture.create_from_image(img)
	m.roughness = 0.08
	m.metallic_specular = 0.6
	m.clearcoat_enabled = true
	m.clearcoat = 1.0
	m.clearcoat_roughness = 0.05
	m.render_priority = 1
	var mesh := PlaneMesh.new()
	mesh.size = Vector2.ONE * 1.3
	mesh.material = m
	return mesh


func _wrap(n: CityNPC, bone: String, mat: Material, height: float, arc_len: float, turns: float, lift: float = 0.0) -> void:
	## A sleeve around a body part: a stain over the front of it (turns = 0) or a dressing or strap all the way around (1).
	if n.skeleton == null or not LIMB_SLEEVE.has(bone):
		return
	var spec: Array = LIMB_SLEEVE[bone]
	var key := "%s|%.2f|%.2f|%d" % [bone, height, arc_len, int(turns)]
	if not _sleeves.has(key):
		var rx: float = (spec[1] as Vector2).x + (0.006 if turns > 0.0 else 0.002)
		var rz: float = (spec[1] as Vector2).y + (0.006 if turns > 0.0 else 0.002)
		var span := TAU if turns > 0.0 else PI * 0.85
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		const SEG := 16
		for i in range(SEG + 1):
			var u := float(i) / float(SEG)
			var a := (u - 0.5) * span
			var out := Vector3(sin(a), 0.0, -cos(a))             # u = 0.5 faces forward
			for v in range(2):
				st.set_normal(out)
				st.set_uv(Vector2(u, float(v)))
				st.add_vertex(Vector3(out.x * rx, (0.5 - float(v)) * arc_len * height, out.z * rz))
		for i in range(SEG):
			var k := i * 2
			for idx: int in [k, k + 1, k + 2, k + 2, k + 1, k + 3]:
				st.add_index(idx)
		_sleeves[key] = st.commit()
	var mi := MeshInstance3D.new()
	mi.mesh = _sleeves[key]
	mi.material_override = mat
	mi.position = (spec[0] as Vector3) + Vector3(0.0, lift, 0.0)
	_hang(n, bone, mi)


func _hang(n: CityNPC, bone: String, mi: MeshInstance3D) -> void:
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = 40.0
	var at := BoneAttachment3D.new()
	at.name = "Trauma_%s_%d" % [bone, n.trauma.worn.size()]
	n.skeleton.add_child(at)
	at.bone_name = bone
	at.add_child(mi)
	n.trauma.worn.append(at)


func _take_off(n: CityNPC) -> void:
	for at in n.trauma.worn:
		if is_instance_valid(at):
			at.get_parent().remove_child(at)
			at.queue_free()
	n.trauma.worn.clear()


# Posing ---------------------------------------------------------------------------------------------------------

func _pose_trauma(n: CityNPC, dt: float, snap: bool) -> void:
	var t := n.trauma
	if n.skeleton == null:
		return
	var walking := n.cur_speed > 0.05
	if t.posture in [Posture.WALKING, Posture.WAVING, Posture.PACING, Posture.STANDING]:
		_pose_on_feet(n, dt, walking)
		return
	if n.anim_player != null and n.current_clip != "":
		n.anim_player.stop(true)
		n.current_clip = ""
	n.pivot.rotation = Vector3.ZERO
	var pose := _down_pose(n)
	var skel := n.skeleton
	if t.rest_for != t.posture:
		t.rest_for = t.posture
		t.rest_y = _resting_height(n, pose)
	var k := 1.0 if snap else 1.0 - exp(-6.0 * dt)
	for bone: String in n.bone_idx:
		var i := int(n.bone_idx[bone])
		var q: Quaternion = pose.get(bone, Quaternion.IDENTITY)
		skel.set_bone_pose_rotation(i, skel.get_bone_pose_rotation(i).slerp(q, k))
	var pi := int(n.bone_idx["Pelvis"])
	skel.set_bone_pose_position(pi, skel.get_bone_pose_position(pi).lerp(Vector3(0.0, t.rest_y, 0.0), k))
	_shorten_bones(n)


func _down_pose(n: CityNPC) -> Dictionary:
	## Bone -> rotation for everybody who is not on their feet. Rest is arms & legs straight down, +X lifts a limb forward.
	var t := n.trauma
	var time := _time + t.phase
	var breath := sin(time * TAU * float(t.resp_rate) / 60.0)
	var hurt := -1.0 if t.fractures.any(func(f: String) -> bool: return f.ends_with("_L")) else 1.0
	var a := "_R" if hurt > 0.0 else "_L"           # injured side
	var b := "_L" if hurt > 0.0 else "_R"
	var p := {}
	match t.posture:
		Posture.SUPINE:
			p["Pelvis"] = Quaternion(Vector3.RIGHT, PI * 0.5)
			p["Chest"] = _e(0.03 * breath, 0.0, 0.0)
			p["Neck"] = _e(0.0, 0.25, 0.0)
			p["Head"] = _e(0.02 * breath, 0.35, 0.0)
			p["UpperArm" + a] = _e(-0.14, 0.0, hurt * 0.75)
			p["Forearm" + a] = _e(0.35, 0.0, hurt * 0.2)
			p["UpperArm" + b] = _e(0.25, 0.0, hurt * 0.10)        # the good hand on the belly
			p["Forearm" + b] = Quaternion(Vector3.UP, -hurt * 1.0) * Quaternion(Vector3.RIGHT, 1.2)
			p["Thigh" + a] = _e(-0.02, 0.0, hurt * 0.18)
			p["Shin" + a] = _e(-0.06, 0.0, 0.0)
			p["Thigh" + b] = _e(0.62, 0.0, -hurt * 0.10)
			p["Shin" + b] = _e(-1.05, 0.0, 0.0)
		Posture.LATERAL, Posture.FETAL:
			var curl := 1.0 if t.posture == Posture.FETAL else 0.45
			p["Pelvis"] = Quaternion(Vector3.RIGHT, PI * 0.5) * Quaternion(Vector3.UP, -hurt * PI * 0.48)     # injured side up
			p["Spine"] = _e(-0.30 * curl, 0.0, 0.0)
			p["Chest"] = _e(-0.28 * curl + 0.03 * breath, 0.0, 0.0)
			p["Neck"] = _e(-0.25 * curl, 0.0, hurt * 0.22)
			p["Head"] = _e(-0.2 * curl, 0.0, hurt * 0.20)
			p["Thigh" + a] = _e(1.45 * curl, 0.0, 0.0)
			p["Shin" + a] = _e(-1.5 * curl, 0.0, 0.0)
			p["Thigh" + b] = _e(1.15 * curl, 0.0, 0.0)
			p["Shin" + b] = _e(-1.3 * curl, 0.0, 0.0)
			p["UpperArm" + a] = _e(0.7, 0.0, 0.0)
			p["Forearm" + a] = Quaternion(Vector3.UP, hurt * 0.5) * Quaternion(Vector3.RIGHT, 1.5)
			p["UpperArm" + b] = _e(1.1, 0.0, 0.0)
			p["Forearm" + b] = _e(1.2, 0.0, 0.0)
		Posture.PRONE:
			p["Pelvis"] = Quaternion(Vector3.RIGHT, -PI * 0.5)
			p["Chest"] = _e(0.03 * breath, 0.0, 0.0)
			p["Neck"] = _e(0.1, hurt * 0.5, 0.0)
			p["Head"] = _e(0.1, hurt * 0.7, 0.0)
			p["UpperArm_L"] = _e(0.1, 0.0, -1.1)
			p["UpperArm_R"] = _e(0.1, 0.0, 1.6)
			p["Forearm_R"] = _e(0.1, 0.0, 1.0)
			p["Thigh_L"] = _e(0.02, 0.0, -0.16)
			p["Thigh_R"] = _e(0.02, 0.0, 0.16)
		Posture.KNEELING:
			var push := sin(time * 2.2) * 0.03
			p["Pelvis"] = _e(-0.35, 0.0, 0.0)
			p["Spine"] = _e(-0.22 + push, 0.0, 0.0)
			p["Chest"] = _e(-0.15 + 0.03 * breath, 0.0, 0.0)
			p["Head"] = _e(-0.25, sin(time * 0.9) * (0.5 if not t.calm else 0.1), 0.0)
			p["Thigh_L"] = _e(0.62, 0.0, -0.10)
			p["Thigh_R"] = _e(0.62, 0.0, 0.10)
			p["Shin_L"] = _e(-1.85, 0.0, 0.0)
			p["Shin_R"] = _e(-1.85, 0.0, 0.0)
			p["Foot_L"] = _e(-1.1, 0.0, 0.0)
			p["Foot_R"] = _e(-1.1, 0.0, 0.0)
			# Both hands press on the wound
			p["UpperArm_L"] = _e(1.05 - push, 0.0, 0.16)
			p["UpperArm_R"] = _e(1.05 - push, 0.0, -0.16)
			p["Forearm_L"] = _e(0.30, 0.0, 0.0)
			p["Forearm_R"] = _e(0.30, 0.0, 0.0)
		_:      # SEATED on the ground or curb: the bad leg out straight, the good knee up
			var rock := sin(time * (1.1 if t.calm else 2.1)) * (0.02 if t.calm else 0.06)
			var clip := _pick_clip("injured_triage", "sit_bench")
			p = _clip_pose(clip, time)
			if clip == "injured_triage" and not p.is_empty():
				if a == "_R":
					p = _mirrored(p)         # the clip has the left side hurt
				# _resting_height() puts it on the ground. Until they are treated, the hands hold what hurts.
				if not t.treated:
					_guard_arms(t, p, a, b, hurt, rock)
				_bend_fractures(t, p)
				return p
			# There is no bench here: of sit_bench only the hands & shoulders are left, the rest sits on the ground.
			p["Foot" + a] = Quaternion.IDENTITY
			p["Pelvis"] = _e(0.10, 0.0, 0.0)
			p["Spine"] = _e(-0.22 + rock, 0.0, 0.0)
			p["Chest"] = _e(-0.14 + 0.03 * breath, 0.0, 0.0)
			p["Neck"] = _e(-0.12, 0.0, 0.0)
			p["Head"] = _e(-0.20 + rock, sin(time * 0.6) * 0.22, sin(time * 0.43) * 0.10)
			p["Thigh" + a] = _e(1.45, 0.0, hurt * 0.16)
			p["Shin" + a] = _e(-0.08, 0.0, 0.0)
			p["Thigh" + b] = _e(2.12, 0.0, -hurt * 0.10)
			p["Shin" + b] = _e(-1.50, 0.0, 0.0)
			p["Foot" + b] = _e(-0.62, 0.0, 0.0)
			_guard_arms(t, p, a, b, hurt, rock)
	_bend_fractures(t, p)
	return p


func _mirrored(pose: Dictionary) -> Dictionary:
	## Left & right swapped.
	var m := {}
	for bone: String in pose:
		var q: Quaternion = pose[bone]
		var other := bone
		if bone.ends_with("_L"):
			other = bone.trim_suffix("_L") + "_R"
		elif bone.ends_with("_R"):
			other = bone.trim_suffix("_R") + "_L"
		m[other] = Quaternion(q.x, -q.y, -q.z, q.w)
	return m


func _guard_arms(t: TraumaState, p: Dictionary, a: String, b: String, hurt: float, rock: float) -> void:
	## What the hands protect: a broken forearm cradled across the chest, the ribs, a cut head, or the broken leg.
	if t.wound == "Head":
		p["UpperArm" + b] = _e(1.35 + rock, 0.0, hurt * 0.25)
		p["Forearm" + b] = _e(2.20, 0.0, 0.0)
		p["UpperArm" + a] = _e(0.35, 0.0, -hurt * 0.12)
		p["Forearm" + a] = Quaternion(Vector3.UP, hurt * 1.0) * Quaternion(Vector3.RIGHT, 1.45)
	elif t.fractures.has("Ribs"):
		p["UpperArm" + a] = _e(0.10, 0.0, hurt * 0.10)
		p["Forearm" + a] = Quaternion(Vector3.UP, hurt * 1.25) * Quaternion(Vector3.RIGHT, 1.55)
		p["UpperArm" + b] = _e(0.35, 0.0, hurt * 0.15)
		p["Forearm" + b] = Quaternion(Vector3.UP, -hurt * 1.15) * Quaternion(Vector3.RIGHT, 1.25)
	elif t.wound.begins_with("Shin") or t.wound.begins_with("Thigh"):
		p["UpperArm" + a] = _e(0.85 + rock, 0.0, 0.0)
		p["Forearm" + a] = _e(0.30, 0.0, 0.0)
		p["UpperArm" + b] = _e(0.75 + rock, 0.0, hurt * 0.25)
		p["Forearm" + b] = _e(0.45, 0.0, hurt * 0.2)
	else:
		p["UpperArm" + a] = _e(0.42, 0.0, -hurt * 0.10)
		p["Forearm" + a] = Quaternion(Vector3.UP, hurt * 1.05) * Quaternion(Vector3.RIGHT, 1.50)
		p["UpperArm" + b] = _e(0.55, 0.0, hurt * 0.18)
		p["Forearm" + b] = Quaternion(Vector3.UP, -hurt * 0.95) * Quaternion(Vector3.RIGHT, 1.25)


func _bend_fractures(t: TraumaState, p: Dictionary) -> void:
	## Limbs that no longer hang straight. A splint takes most of it out again.
	var f := 0.25 if t.treated else 1.0
	for bone: String in t.fractures:
		var s := 1.0 if bone.ends_with("_R") else -1.0
		var side := bone.right(2)
		if bone.begins_with("Thigh"):
			p[bone] = _bone_of(p, bone) * Quaternion(Vector3.UP, -s * 0.60 * f)        # shortened & rolled outward
			p["Shin" + side] = _bone_of(p, "Shin" + side) * Quaternion(Vector3.BACK, s * 0.38 * f)
		elif bone.begins_with("Shin"):
			p[bone] = _bone_of(p, bone) * _e(0.0, -s * 0.25 * f, s * 0.42 * f)
			p["Foot" + side] = _bone_of(p, "Foot" + side) * _e(-0.25 * f, -s * 0.50 * f, s * 0.20 * f)
		elif bone.begins_with("Forearm"):
			p["Hand" + side] = _bone_of(p, "Hand" + side) * _e(-0.55 * f, 0.0, s * 0.30 * f)
		elif bone.begins_with("Shoulder"):
			p[bone] = _bone_of(p, bone) * _e(-0.10 * f, 0.0, -s * 0.24 * f)            # the shoulder drops
		elif bone == "Pelvis":
			for leg: String in ["_L", "_R"]:
				var o := 1.0 if leg == "_R" else -1.0
				p["Thigh" + leg] = _bone_of(p, "Thigh" + leg) * Quaternion(Vector3.UP, -o * 0.55 * f)


func _shorten_bones(n: CityNPC) -> void:
	## Overriding ends of a broken thigh: the leg is a few centimetres short until it is splinted.
	for side: String in ["_L", "_R"]:
		if n.trauma.fractures.has("Thigh" + side) and n.bone_idx.has("Shin" + side):
			var i := int(n.bone_idx["Shin" + side])
			n.skeleton.set_bone_pose_position(i, n.skeleton.get_bone_rest(i).origin + Vector3(0.0, 0.0 if n.trauma.treated else 0.045, 0.0))


func _bone_of(p: Dictionary, bone: String) -> Quaternion:
	return p.get(bone, Quaternion.IDENTITY)


static func _e(x: float, y: float, z: float) -> Quaternion:
	return Quaternion.from_euler(Vector3(x, y, z))


func _resting_height(n: CityNPC, pose: Dictionary) -> float:
	## Pelvis height at which the lowest point of the posed body touches the ground.
	var skel := n.skeleton
	var global := {}
	var low := INF
	for i in range(skel.get_bone_count()):           # parents come first
		var nm := skel.get_bone_name(i)
		var local := Transform3D(Basis(_bone_of(pose, nm)), Vector3.ZERO if nm == "Pelvis" else skel.get_bone_rest(i).origin)
		var up := skel.get_bone_parent(i)
		global[i] = local if up < 0 else (global[up] as Transform3D) * local
		for c: Array in BODY_CONTACTS.get(nm.trim_suffix("_L").trim_suffix("_R"), []):
			low = minf(low, ((global[i] as Transform3D) * (c[0] as Vector3)).y - float(c[1]))
	return -low


func _pose_on_feet(n: CityNPC, dt: float, walking: bool) -> void:
	## Motion clip first, then the injury over it: a limp, a guarded arm, arms waved overhead, swaying.
	var t := n.trauma
	if n.anim_player == null:
		return
	var clip := "idle_chat_b"
	if walking:
		clip = "walk_casual" if n.cur_speed < 1.7 else "jog"
	play_npc_clip(n, clip)
	n.anim_player.speed_scale = clampf(n.cur_speed / (3.05 if clip == "jog" else 1.35), 0.55, 1.4) if walking else 1.0
	n.anim_player.advance(dt)
	var skel := n.skeleton
	var time := _time + t.phase
	var hurt := -1.0 if t.fractures.any(func(f: String) -> bool: return f.ends_with("_L")) else 1.0
	var a := "_R" if hurt > 0.0 else "_L"
	var b := "_L" if hurt > 0.0 else "_R"
	var p := {}
	for bone: String in n.bone_idx:
		p[bone] = skel.get_bone_pose_rotation(int(n.bone_idx[bone]))
	var sway := Vector3.ZERO
	if t.mentation == Mentation.CONFUSED:
		sway = Vector3(sin(time * 0.9) * 0.05, 0.0, sin(time * 1.3) * 0.08 + sin(time * 0.57) * 0.05)
		p["Head"] = _e(-0.15, sin(time * 0.7) * 0.35, sin(time * 0.5) * 0.18)
	if walking and (t.triage == "YELLOW" or t.injuries.has("BRUISED KNEE")):
		# The bad leg barely swings and the body drops over the good one.
		var bad := _bone_of(p, "Thigh" + a)
		p["Thigh" + a] = bad.slerp(_e(0.10, 0.0, 0.0), 0.6)
		p["Shin" + a] = _bone_of(p, "Shin" + a).slerp(_e(-0.22, 0.0, 0.0), 0.6)
		sway.z += hurt * (0.05 + 0.09 * clampf(bad.x * 2.0, -1.0, 1.0))
	n.pivot.rotation = sway
	if t.triage == "YELLOW":
		p["Spine"] = _bone_of(p, "Spine") * _e(-0.14, 0.0, 0.0)
		_guard_arms(t, p, a, b, hurt, 0.0)
	elif not t.calm and (t.posture == Posture.WAVING or t.posture == Posture.PACING and fposmod(time, 5.0) < 2.2) and t.arrived:
		var w := time * 9.0
		p["UpperArm_L"] = _e(2.80, 0.0, -0.22 - 0.30 * sin(w))
		p["UpperArm_R"] = _e(2.80, 0.0, 0.22 + 0.30 * sin(w + 0.5))
		p["Forearm_L"] = _e(0.35, 0.0, -0.20 * sin(w - 0.6))
		p["Forearm_R"] = _e(0.35, 0.0, 0.20 * sin(w - 0.1))
		p["Chest"] = _bone_of(p, "Chest") * _e(0.05 * sin(time * 3.6), 0.0, 0.0)
	elif not t.calm and t.arrived:
		# Hands to the head, breathing hard
		for s: float in [-1.0, 1.0]:
			var side := "_R" if s > 0.0 else "_L"
			p["UpperArm" + side] = _e(1.55, 0.0, s * 0.45)
			p["Forearm" + side] = _e(2.15, 0.0, 0.0)
		p["Chest"] = _bone_of(p, "Chest") * _e(0.05 * sin(time * 3.6), 0.0, 0.0)
	_bend_fractures(t, p)
	for bone: String in p:
		skel.set_bone_pose_rotation(int(n.bone_idx[bone]), p[bone])


func _break_ragdoll_limbs(n: CityNPC) -> void:
	## Over the pose the ragdoll sync has just written, which covers neither hands, feet nor shoulders.
	var p := {}
	for bone: String in n.bone_idx:
		var loose := bone.begins_with("Hand") or bone.begins_with("Foot") or bone.begins_with("Shoulder")
		p[bone] = Quaternion.IDENTITY if loose else n.skeleton.get_bone_pose_rotation(int(n.bone_idx[bone]))
	_bend_fractures(n.trauma, p)
	for bone: String in p:
		n.skeleton.set_bone_pose_rotation(int(n.bone_idx[bone]), p[bone])
	_shorten_bones(n)


func _breathe_down(n: CityNPC) -> void:
	if n.skeleton == null or not n.bone_idx.has("Chest"):
		return
	var t := n.trauma
	var i := int(n.bone_idx["Chest"])
	if not t.chest_known:
		t.chest_known = true
		t.chest = n.skeleton.get_bone_pose_rotation(i)
	n.skeleton.set_bone_pose_rotation(i, t.chest * _e(0.035 * sin((_time + t.phase) * TAU * float(t.resp_rate) / 60.0), 0.0, 0.0))


func _trauma_anchor(n: CityNPC) -> Vector3:
	## Middle of the injured person: where to reach them, and below their speech bubble.
	if n.ragdoll != null:
		if is_instance_valid(n.ragdoll.torso):
			return n.ragdoll.torso.global_position
		return n.body.transform * Vector3(0.0, 1.16 * n.stature, 0.0)      # the ragdoll is gone, the pose stays
	return n.body.position + Vector3.UP * (1.1 if n.trauma.posture in [Posture.WALKING, Posture.WAVING, Posture.PACING, Posture.STANDING] else 0.3)


# What they say --------------------------------------------------------------------------------------------------

func _incident_callout(inc: BusIncident) -> void:
	## One of the people who can still shout does so. The first line always says what happened.
	var pool: Array[CityNPC] = []
	for n in inc.members:
		if not n.trauma.calm:
			pool.append(n)
	if pool.is_empty():
		return
	var n: CityNPC = pool[_trauma_rng.randi_range(0, pool.size() - 1)]
	var text := ""
	if inc.calls == 0:
		for c in pool:
			if c.trauma.triage == "GREEN":
				n = c
				break
		var who := inc.striker.to_upper()
		if not who.begins_with("ENGINE"):
			who = ("AN " if who.left(1) in "AEIOU" else "A ") + who
		text = "SOMEBODY HELP! %s JUST T-BONED THE LINE %d BUS!" % [who, inc.line]
	elif inc.calls == 1:
		for c in pool:
			if c.trauma.aid != null:
				n = c
				break
	inc.calls += 1
	_show_speech_bubble(n, text if text != "" else _trauma_line(n), 3.8)


func _trauma_line(n: CityNPC) -> String:
	var t := n.trauma
	var lines: Array[String] = []
	_line_counter += 1
	if t.aid != null and t.aid.trauma != null and not t.aid.trauma.treated:
		var w := t.aid.trauma.wound
		if w == "Head":
			lines = ["SHE HIT HER HEAD, SHE'S NOT MAKING SENSE!", "STAY WITH ME! Hey, keep your eyes open!"]
		elif w.begins_with("Thigh"):
			lines = ["HE'S BLEEDING BAD — HIS LEG IS BROKEN!", "I'm pressing as hard as I can, it won't stop bleeding!"]
		else:
			lines = ["They can barely breathe! WE NEED A MEDIC OVER HERE!", "There's so much blood — somebody help me!"]
	elif t.mentation == Mentation.OBTUNDED:
		lines = ["...nnnhh...", "*shallow, labored breathing*", "...hhh... can't..."]
	elif t.triage == "RED":
		lines = ["I can't... get a breath...", "Wha... where... am I...?"]
	elif t.mentation == Mentation.CONFUSED and t.incident != null:
		lines = ["Wait... what bus am I on? Why is my head spinning?", "Is it Tuesday? I can't see out of my left eye...", "Did I... did I miss my stop?"]
	elif t.mentation == Mentation.CONFUSED:
		lines = ["What happened? Did something hit me?", "I was just... walking... wasn't I?", "I think it's broken. Don't touch it!"]
	elif t.mentation == Mentation.AGITATED:
		lines = ["Get it off me! GET IT OFF — I can't breathe!", "No no no, don't touch my ribs! Where's my bag?!", "WHERE ARE THEY?! WHERE IS EVERYBODY?!"]
	elif t.incident != null:
		lines = ["OVER HERE! THERE'S PEOPLE HURT ON THE BUS!", "ENGINE 9! OVER HERE! HURRY!", "Somebody's still on the floor in there!", "We need ambulances — like, a LOT of them!"]
	else:
		lines = ["I'm okay, I'm okay... oh god, my hands are shaking.", "They came out of nowhere!"]
	return lines[(n.npc_id + _line_counter) % lines.size()]


# Treatment ------------------------------------------------------------------------------------------------------

func _trauma_prompt(n: CityNPC) -> String:
	var t := n.trauma
	if t.treated:
		return "[E] Reassess %s (%s, stabilized)" % [n.npc_name, t.triage]
	return "[E] Assess & Treat %s (%s — %s)" % [n.npc_name, t.triage, TRIAGE_WORD[t.triage]]


func _treat_trauma(n: CityNPC) -> Dictionary:
	## Firefighter [E]: START tag, GCS, findings, and the treatment that stops the bleeding.
	var t := n.trauma
	var first := not t.treated
	var state: String = Mentation.keys()[t.mentation]
	var found := " + ".join(PackedStringArray(t.injuries))
	var line := "%s / %s — %s, GCS %d %s, RR %d. %s." % [t.triage, TRIAGE_WORD[t.triage], found, t.gcs, state, t.resp_rate,
		t.treatment if first else "Stabilized, holding for AMR transport"]
	if first:
		t.treated = true
		t.calm = true
		t.bleeding_rate = 0.0
		_take_off(n)
		if n.skeleton != null:
			if t.wound != "":
				_wrap(n, t.wound, _gauze_mat, 1.0, 0.11 if t.wound != "Head" else 0.06, 1.0)
			if t.triage == "RED" and (t.wound.begins_with("Thigh") or t.wound.begins_with("Forearm")):
				_wrap(n, t.wound, _strap_mat, 1.0, 0.04, 1.0, 0.10)
			for bone: String in t.fractures:
				var at := "Shin" + bone.right(2) if bone.begins_with("Thigh") else bone
				if at.begins_with("Shin") or at.begins_with("Forearm"):
					var board := MeshInstance3D.new()
					board.mesh = _splint_mesh
					var out := 1.0 if at.ends_with("_R") else -1.0
					board.position = (LIMB_SLEEVE[at][0] as Vector3) + Vector3(out * ((LIMB_SLEEVE[at][1] as Vector2).x + 0.014), 0.0, 0.0)
					_hang(n, at, board)
			var tag := MeshInstance3D.new()
			tag.mesh = _tag_meshes[t.triage]
			tag.transform = Transform3D(Basis(Vector3.UP, PI), Vector3(0.07, 0.02, -0.158))
			_hang(n, "Chest", tag)
			if n.ragdoll != null:
				_settle_broken_ragdoll(n)
		# Help has arrived: whoever was panicking around this patient settles down.
		var here := _trauma_anchor(n)
		for o in npcs:
			if o.trauma != null and o.trauma.triage == "GREEN" and _trauma_anchor(o).distance_to(here) < CALM_RADIUS:
				o.trauma.calm = true
		if t.triage == "GREEN" and t.posture == Posture.PACING:
			t.posture = Posture.STANDING
		var book: Variant = get_parent().get("debrief") if get_parent() != null else null
		if book is Node and is_instance_valid(book) and (book as Node).has_method("record_action"):
			(book as Node).call("record_action", "patient_assessed", "%s (%s)" % [n.npc_name, t.triage])
		npc_stabilized.emit(_trauma_info(n))
	var reply := "..."
	if t.triage == "GREEN":
		reply = "Okay... okay. I'm alright. Please, help the others!"
	elif t.mentation == Mentation.OBTUNDED:
		reply = "*breathing steadies*"
	else:
		reply = "Okay... that's better. Thank you, Station 9. Don't go anywhere..."
	_show_speech_bubble(n, reply, BUBBLE_DURATION + 1.0)
	return {"did": "ems_stabilized", "npc_name": n.npc_name, "line": line, "node": n.body, "triage": t.triage, "gcs": t.gcs,
		"mentation": state, "injuries": t.injuries.duplicate(), "treatment": t.treatment, "first_contact": first}


func _settle_broken_ragdoll(n: CityNPC) -> void:
	## Splinting somebody who still lies as the ragdoll left them: straighten what _break_ragdoll_limbs() had bent.
	if not n.ragdoll.frozen:
		return                          # the next ragdoll sync does it
	var t := n.trauma
	var bent := {}
	var less := {}
	t.treated = false
	_bend_fractures(t, bent)
	t.treated = true
	_bend_fractures(t, less)
	for bone: String in bent:
		var i := int(n.bone_idx[bone])
		n.skeleton.set_bone_pose_rotation(i, (n.skeleton.get_bone_pose_rotation(i) * (bent[bone] as Quaternion).inverse() * _bone_of(less, bone)).normalized())
	_shorten_bones(n)


# Clearing -------------------------------------------------------------------------------------------------------

func _drop_trauma(n: CityNPC) -> void:
	## Takes the injury away: blood, dressings, links to others. The caller puts the person somewhere.
	var t := n.trauma
	if t == null:
		return
	_take_off(n)
	for b in _blood:
		if b.owner == n:
			b.release()
	for o in npcs:
		if o.trauma != null and o.trauma.aid == n:
			o.trauma.aid = null
	t.blood = null
	t.aid = null
	t.incident = null
	n.trauma = null
	n.current_clip = ""
	n.cur_speed = 0.0
	_fetch_chair(n)


func _clear_incident(inc: BusIncident) -> void:
	_incidents.erase(inc)
	var extra := false
	for n in inc.members:
		_drop_trauma(n)
		n.injured = false
		n.pivot.rotation = Vector3.ZERO
		if n.skeleton != null:
			n.skeleton.reset_bone_poses()
		for entry: Dictionary in _bubble_pool:
			if entry["owner"] == n:
				entry["owner"] = null
				entry["timer"] = 0.0
				(entry["label"] as Label3D).visible = false
				n.bubble_label = null
		if n.trauma_extra:
			extra = true
			npcs.erase(n)
			remove_child(n.body)
			n.body.queue_free()
		else:
			_send_aboard(n)
	inc.members.clear()
	if extra:
		for i in range(npcs.size()):        # interact_with_npc() looks people up by it
			npcs[i].npc_id = i


func _clear_all_trauma() -> void:
	for inc: BusIncident in _incidents.duplicate():
		_clear_incident(inc)
	for n in npcs:
		if n.trauma != null:
			_drop_trauma(n)                 # still flagged injured: reset_all_ragdolls() stands them up
	for b in _blood:
		b.release()
