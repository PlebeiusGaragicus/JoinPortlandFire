class_name VehicleCrashPhysics
extends Node3D
## V10 VEHICLE CRASH PHYSICS & MVC EXTRICATION SCENES
##   - Planar rigid-body impulse solver (mass, yaw inertia, restitution, friction) for Engine 9 vs AI, AI vs AI & AI vs wall.
##   - A struck vehicle leaves its TrafficManager lane and slides on locked tires along the road surface until it stops.
##   - Crumple: the vehicle's meshes are copied, subdivided near the hit, pushed in, creased and re-normalled on a worker
##     thread. Source meshes are shared by the whole fleet and are never written to.
##   - Shards, steam/smoke, skid ribbons, hazards and synthesized crash audio.
##   - spawn_mvc_scene() stages a two-car wreck at one of six FMA 09 intersections.
##   - V11 vehicle into building: a sliding wreck or Engine 9 hitting a layer 2 wall breaks the facade open (rubble, gypsum
##     dust, a jagged breach) and calls punch_vehicle_breach() on the destructible manager when one is set.
##     spawn_car_into_building_scene() stages one.
##   - V12 extrication: each staged scene has one jammed front door with a patient behind it. apply_hydraulic_spread() pries
##     it over ~3.2 s; the door is cut out of the wreck's own sheet metal, bends open, then flies off and lands on the road.
##   - V15 progressive damage: every hit adds to the wreck's CrashDamageState, which passes three stages. Panels are cut out of
##     the car's own mesh and replaced by parts of v15_crash_parts.glb that hang, swing or fly off as Jolt bodies:
##       1  lamps shatter, a bumper hangs crooked
##       2  bumper & a wheel come off, the hood buckles open over the engine, oil & coolant leak, steam and dark smoke
##       3  windshield out, airbags & cabin in view, doors & tailgate torn or thrown open; from 2.5 on a frontal wreck burns
##     Buses and bicycles have no kit parts: they only dent, smoke and leak.
##   - V16 mass & rigidity: VEHICLE_MASS_KG and VEHICLE_RIGIDITY decide who pays for a crash (see crush_exchange()). A vehicle
##     driven into a TriMet bus raises bus_crash_trauma and hands the passengers to living_npcs.

## info: {pos, address, severity 0..1, closing_mps, delta_v_mps, engine9, vehicle, body}
signal crash_occurred(info: Dictionary)
signal mvc_scene_spawned(info: Dictionary)
## info: {pos, normal, speed_mps, severity 0..1, engine9, breached, address}. pos is on the wall face, normal points out of
## the building. breached = the destructible manager opened a real hole; otherwise the breach is only drawn on the wall.
signal building_impact_occurred(info: Dictionary)
## A jammed door came off its hinges. world_pos is the middle of the door opening.
signal door_extricated(world_pos: Vector3, address: String)
## A wreck's engine bay caught fire. This node draws, grows and (cool_vehicle_fires) extinguishes the fire itself.
signal vehicle_fire_ignited(pos: Vector3, desc: String)
signal vehicle_fire_extinguished(pos: Vector3)
## Fire heated a tire until it burst. wheel_idx: 0 FL, 1 FR, 2 RL, 3 RR.
signal vehicle_tire_blown(wheel_idx: int, pos: Vector3)
## A car or Engine 9 broke into a building wall. Also sent, with is_engine9 = false, when such a scene is staged.
signal building_impact_severe(pos: Vector3, speed_mps: float, is_engine9: bool)
## One hard hit on a vehicle. stage: 0..3 after this hit. When two cars collide, each of them reports.
signal vehicle_collision_reported(pos: Vector3, speed_mps: float, stage: int, is_engine9: bool)
## Something drove into a TriMet bus. info: {pos, dir, delta_v_mps, closing_mps, striker, striker_mass_kg, engine9, bus_body,
## address, casualties}. casualties is what living_npcs.trigger_bus_crash_casualties() returned, {} without such a node.
signal bus_crash_trauma(info: Dictionary)
## Heavy-apparatus suspension shock impulse for Engine 9 heave/pitch/roll:
## info: {delta_v: Vector3, yaw_impulse: float, suspension_jolt: Vector3(heave_mps, pitch_rad_s, roll_rad_s),
## heave_mps: float, pitch_rad_s: float, roll_rad_s: float, severity: float, source: String, pos: Vector3, target_mass_kg: float}.
signal engine9_suspension_impulse(info: Dictionary)

const MIN_CRASH_SPEED := 2.6           # Engine 9 or a moving wreck against a vehicle, m/s closing
const AI_AI_CRASH_SPEED := 4.5         # two drivers on their lanes; below this it is just a tight squeeze
const AI_AI_RANGE := 260.0             # unscripted AI crashes only happen where someone could see them
const MAX_AI_AI_ACTIVE := 2
const CLEANUP_DIST := 240.0
const CLEANUP_TIME := 120.0
const SCENE_MAX_AGE := 900.0           # a dispatched scene nobody ever reaches
const STEAM_THRESHOLD := 0.35
const WHEEL_SAFE_Y := 0.42             # nothing below this height is ever displaced
const MAX_DENTS := 7
const SLIDE_MASK := 2 | 4 | 16
const GRAVITY := 9.81
const SAMPLE_RATE := 22050

const BUILDING_LAYER := 2
const MAX_WALL_NORMAL_Y := 0.55        # flatter than this is ground or roof, not a wall
const WALL_BREACH_SPEED := 4.0         # m/s into the wall, for a sliding wreck
const E9_PROBE_SPEED := 5.0
const E9_BUILDING_KG := 100000.0       # what a wall weighs against Engine 9's front end
const PARKED_KG := 1650.0
const POLE_SPEED_KEPT := 0.68
## Slowest speed (m/s) at which Engine 9 takes down what it runs into, and nominal reference kept share at 12 m/s.
## Live post-shear velocity uses energy + momentum deduction in solve_brittle_shear() so timber poles shave ~1.8-2.4 m/s
## off a 19.5-ton (17,700 kg) engine without brick-walling it OR acting massless like paper.
const STREET_BREAK_MPS := {"pole": 7.5, "tree": 6.5, "hydrant": 4.5, "streetlight": 7.5, "sign": 1.5, "fence": 3.0}
const STREET_KEPT := {"pole": 0.823, "tree": 0.772, "hydrant": 0.945, "streetlight": 0.965, "sign": 0.995, "fence": 0.988}
const HEAVY_KG := 7000.0               # lighter vehicles use min_light_mps thresholds in BRITTLE_SHEAR_SPECS
const LIGHT_KEPT := {"streetlight": 0.64, "sign": 0.94, "fence": 0.87, "hydrant": 0.38}
const STREETLIGHT_KG := 210.0
## Brittle shear fracture parameters per roadside structure:
##   min_heavy_mps / min_light_mps: fracture threshold speeds (m/s) for heavy (>= 7 t) vs passenger vehicles
##   fracture_j: brittle shear + bending fracture work (J) required to snap the structural cross-section
##   eff_mass_kg: effective detached structural + overhead/root-coupled mass accelerated at bumper contact (kg)
##   min_kept_heavy / min_kept_light: physical post-fracture carry-through floor once sheared
##   heave / pitch / roll: chassis suspension shock scaling fed into Engine 9 heave/pitch/roll impulse
const BRITTLE_SHEAR_SPECS := {
	"pole": {
		"min_heavy_mps": 7.5, "min_light_mps": 11.5,
		"fracture_j": 275000.0, "eff_mass_kg": 1350.0,
		"min_kept_heavy": 0.42, "min_kept_light": 0.32,
		"heave": 0.44, "pitch": 0.30, "roll": 0.20,
	},
	"tree": {
		"min_heavy_mps": 6.5, "min_light_mps": INF,
		"fracture_j": 320000.0, "eff_mass_kg": 2150.0,
		"min_kept_heavy": 0.34, "min_kept_light": 0.25,
		"heave": 0.52, "pitch": 0.36, "roll": 0.24,
	},
	"streetlight": {
		"min_heavy_mps": 7.5, "min_light_mps": 7.5,
		"fracture_j": 55000.0, "eff_mass_kg": 240.0,
		"min_kept_heavy": 0.80, "min_kept_light": 0.52,
		"heave": 0.20, "pitch": 0.14, "roll": 0.10,
	},
	"hydrant": {
		"min_heavy_mps": 4.5, "min_light_mps": 8.5,
		"fracture_j": 95000.0, "eff_mass_kg": 320.0,
		"min_kept_heavy": 0.72, "min_kept_light": 0.35,
		"heave": 0.30, "pitch": 0.20, "roll": 0.12,
	},
	"sign": {
		"min_heavy_mps": 1.5, "min_light_mps": 1.5,
		"fracture_j": 8500.0, "eff_mass_kg": 35.0,
		"min_kept_heavy": 0.96, "min_kept_light": 0.85,
		"heave": 0.06, "pitch": 0.04, "roll": 0.03,
	},
	"fence": {
		"min_heavy_mps": 3.0, "min_light_mps": 3.0,
		"fracture_j": 18000.0, "eff_mass_kg": 90.0,
		"min_kept_heavy": 0.94, "min_kept_light": 0.78,
		"heave": 0.10, "pitch": 0.06, "roll": 0.05,
	},
}
const E9_BREACH_SPEED := 5.5
const E9_BREACH_COOLDOWN := 1.5
const WRECK_BREACH_COOLDOWN := 0.6
const MAX_SCARS := 10
const MAX_CUSTOM_SCENES := 3
const SNAP_RADIUS := 22.0
const PUNCH := &"punch_vehicle_breach"
const BLDG_SITE := 100                 # CrashRecord.site of the first building scene; MVC scenes use 0..5

const BUS_SITE := 50                   # CrashRecord.site of the staged bus crash
const BUS_TRAUMA_DELTA_V := 3.5        # a bus thrown this hard hurts its passengers, whoever was moving
const ENGINE9_KEY := "engine9"
const ENGINE9_LIVE_MASS_KG := 17700.0  # 19.5 US tons (39,000 lb) live wet Pierce Enforcer Type 1 pumper
const DEFAULT_SEDAN_MASS_KG := 1650.0  # representative passenger sedan kerb + occupant weight
const CYBERTRUCK_GLB := "res://assets_v4/v15_car_tesla_cybertruck.glb"
## Live operating mass in kg by model file name. Models not listed fall back to TrafficManager or DEFAULT_SEDAN_MASS_KG.
const VEHICLE_MASS_KG := {
	"v15_car_tesla_cybertruck": 3104.0, "v15_car_tesla_modely": 2003.0, "v15_car_tesla_cybercab": 1750.0,
	"v15_trimet_walkin_bus": 14500.0, "v10_veh_trimet_bus": 14500.0, "portland_trimet_bus": 14500.0, "trimet_bus": 14500.0,
	"box_truck": 12800.0, "commercial_box_truck": 12800.0, "v15_box_truck": 12800.0,
	"v15_pge_bucket_truck": 12500.0, "v15_pbot_maintenance_truck": 12000.0, "v15_portland_garbage_truck": 15800.0,
	"v15_ppb_sert_bearcat": 9200.0,
	"engine9": 17700.0,
	"v15_car_ford_f150": 2400.0, "v15_car_rivian_r1s": 2950.0, "v10_veh_rivian_suv": 2950.0,
	"v15_car_sprinter_van": 3400.0, "v10_veh_delivery_van": 3400.0, "car_delivery_van": 3400.0,
	"v15_ppb_interceptor": 2150.0, "v10_veh_ppb_interceptor": 2150.0, "v10_veh_pfr_battalion": 2650.0,
	"v15_mcso_sheriff_suv": 2400.0, "v15_federal_tactical_suv": 2850.0, "v15_trimet_supervisor_suv": 2250.0,
	"v15_car_toyota_prius": 1550.0, "v10_veh_toyota_prius": 1550.0,
	"sedan": 1650.0, "passenger_sedan": 1650.0, "car_sedan": 1650.0,
	"v15_car_subaru_outback": 1850.0, "v10_veh_subaru_outback": 1850.0, "v15_car_honda_crv": 1850.0,
}
## Structural stiffness relative to an ordinary unibody car (1.0, the default).
const VEHICLE_RIGIDITY := {
	"v15_car_tesla_cybertruck": 1.80, "v15_car_tesla_modely": 1.35, "v15_car_tesla_cybercab": 1.30,
	"v15_trimet_walkin_bus": 1.45, "v10_veh_trimet_bus": 1.45, "portland_trimet_bus": 1.45, "trimet_bus": 1.45,
	"box_truck": 1.40, "commercial_box_truck": 1.40, "v15_box_truck": 1.40,
	"v15_pge_bucket_truck": 1.45, "v15_pbot_maintenance_truck": 1.40, "v15_portland_garbage_truck": 1.65,
	"v15_ppb_sert_bearcat": 1.85,
	"engine9": 1.90,
	"v15_car_ford_f150": 1.15, "v15_car_rivian_r1s": 1.40, "v10_veh_rivian_suv": 1.40,
	"v15_car_sprinter_van": 1.12, "v10_veh_delivery_van": 1.12, "car_delivery_van": 1.12,
	"v15_ppb_interceptor": 1.20, "v10_veh_ppb_interceptor": 1.20, "v10_veh_pfr_battalion": 1.25,
	"v15_mcso_sheriff_suv": 1.20, "v15_federal_tactical_suv": 1.30, "v15_trimet_supervisor_suv": 1.15,
	"v15_car_toyota_prius": 1.0, "v10_veh_toyota_prius": 1.0,
	"sedan": 1.0, "passenger_sedan": 1.0, "car_sedan": 1.0,
	"v15_car_subaru_outback": 1.0, "v10_veh_subaru_outback": 1.0, "v15_car_honda_crv": 1.0,
}
## Their passenger cell holds until STAGE_3 * rigidity; up to there only the crumple zones give.
const FIVE_STAR: Array[String] = ["v15_car_tesla_cybertruck", "v15_car_tesla_modely", "v15_car_tesla_cybercab"]
const CRUMPLE_ZONE := Vector2(0.45, 0.10)     # metres of crush before the cabin shrinks: nose or tail, door
## TrafficManager model rows for the staged scenes, used only while the traffic fleet does not list these models itself.
const TESLA_SPECS := {
	"v15_car_tesla_cybertruck": ["res://assets_v4/v15_car_tesla_cybertruck.glb", 2.03, 1.79, 1.01, 11.6, 1.08, 0.98],
	"v15_car_tesla_modely": ["res://assets_v4/v15_car_tesla_modely.glb", 1.92, 1.62, 0.94, 11.6, 0.98, 0.72],
	"v15_car_tesla_cybercab": ["res://assets_v4/v15_car_tesla_cybercab.glb", 1.86, 1.42, 0.92, 11.4, 0.86, 0.66],
}

const EXTRICATION_TIME := 3.2          # seconds of active spreading
const DOOR_SWING := 0.38               # radians the door is bent open before it lets go
const SPARK_COUNT := 72
const SCRAPE_COUNT := 180
## Front door per model, body space. box: front edge (z), rear edge (z), bottom, top. cabin: where the A-pillar meets the
## roof (z), pillar height at the door's front edge, window sill height, roof half width as a fraction of the body's.
const DOORS := {
	"v10_veh_toyota_prius": {"box": Vector4(-0.88, 0.02, 0.34, 1.35), "cabin": Vector4(-0.45, 1.10, 0.92, 0.70)},
	"v10_veh_subaru_outback": {"box": Vector4(-0.94, -0.03, 0.42, 1.42), "cabin": Vector4(-0.66, 1.18, 1.00, 0.70)},
	"v10_veh_rivian_suv": {"box": Vector4(-0.94, 0.03, 0.52, 1.74), "cabin": Vector4(-0.74, 1.48, 1.21, 0.78)},
	"v10_veh_delivery_van": {"box": Vector4(-1.76, -1.00, 0.84, 2.16), "cabin": Vector4(-1.72, 2.10, 1.32, 0.87)},
	"v15_car_toyota_prius": {"box": Vector4(-0.88, 0.02, 0.34, 1.35), "cabin": Vector4(-0.45, 1.10, 0.92, 0.70)},
	"v15_car_subaru_outback": {"box": Vector4(-0.94, -0.03, 0.42, 1.42), "cabin": Vector4(-0.66, 1.18, 1.00, 0.70)},
	"v15_car_honda_crv": {"box": Vector4(-0.90, 0.02, 0.44, 1.50), "cabin": Vector4(-0.64, 1.24, 1.02, 0.72)},
	"v15_car_rivian_r1s": {"box": Vector4(-0.94, 0.03, 0.52, 1.74), "cabin": Vector4(-0.74, 1.48, 1.21, 0.78)},
	"v15_car_ford_f150": {"box": Vector4(-0.96, 0.08, 0.54, 1.80), "cabin": Vector4(-0.76, 1.54, 1.24, 0.80)},
	"v15_car_sprinter_van": {"box": Vector4(-1.76, -1.00, 0.84, 2.16), "cabin": Vector4(-1.72, 2.10, 1.32, 0.87)},
	"v15_ppb_interceptor": {"box": Vector4(-0.92, 0.04, 0.46, 1.62), "cabin": Vector4(-0.66, 1.34, 1.06, 0.74)},
	# Measured from the models, whose own sculpted doors come first.
	"v15_car_tesla_cybertruck": {"box": Vector4(-1.16, -0.18, 0.50, 1.72), "cabin": Vector4(-0.26, 1.52, 1.25, 0.74)},
	"v15_car_tesla_modely": {"box": Vector4(-0.98, 0.02, 0.28, 1.50), "cabin": Vector4(-0.18, 1.00, 0.97, 0.70)},
	"v15_car_tesla_cybercab": {"box": Vector4(-0.99, 0.47, 0.27, 1.28), "cabin": Vector4(-0.26, 1.02, 0.93, 0.68)},
}

const KIT_PATH := "res://assets_v4/v15_crash_parts.glb"
const STAGE_1 := 0.35
const STAGE_2 := 1.10
const STAGE_3 := 2.10
const FIRE_DAMAGE := 2.5
const MAX_DAMAGE := 4.0
# Fire damage. Heat loads, temperatures and the tire model are Engine9Controller's; a car is lighter, so it goes faster.
const BURN_RATE := 1.35
const BURN_TAU_S := 20.0
const BURN_SCORCH_PCT := 10.0
const BURN_TIRE_PCT: Array[float] = [30.0, 42.0, 54.0, 66.0]
const BURN_TIRE_DROP := 0.14
const BURN_GLASS_C := 360.0              # tempered glass lets go
const BURN_GLASS_PCT := 84.0             # or has soaked at a lower heat for long enough
const BURN_IGNITE_PCT := 90.0
const BURN_IGNITE_C := 220.0
const BURN_REACH := 4.5                  # m from an active flame
const BURN_TICK := 0.1
const BURN_CAR_HRR := 2200.0             # kW, fully involved car; same figure as RadiantHeatExposureEngine
const MAX_BURNS := 24
const PARKED_PREFIXES := ["v10_veh_", "v15_car_", "car_"]
const REPEAT_FACTOR := 1.35            # an already crashed car has less left to absorb the next hit
const MAX_LOOSE_PARTS := 28
const SETTLE_TIME := 6.0               # seconds at rest before a loose part leaves the physics world
const MAX_LOOSE_AGE := 25.0
const LAYER_DEBRIS := 32
const BAY_FLOOR := 0.24
const CORE := "Chassis_Core_Blocker"
const ROTOR_RADIUS := 0.16
const FIRE_FUEL := 300.0
## V15K Explosive SRS Airbag Deployment: 45 ms pop, 8 s gentle vent to 86% height.
const AIRBAG_DEPLOY_SPEED := 7.5
const AIRBAG_POP_TIME := 0.045
const AIRBAG_VENT_TIME := 8.0
const AIRBAG_BURST_SCALE := 1.08
const AIRBAG_REST_SCALE := 1.00
const AIRBAG_VENT_Y := 0.86
const AIRBAG_INITIAL_SCALE := 0.05
const FIRE_SMOKE := Color(0.06, 0.06, 0.07, 0.88)
const FLAME_HDR := 3.5                 # linear brightness of the flame cards
const PART_MASS := {"Bumper_Front": 9.0, "Bumper_Rear": 9.0, "Hood_Panel": 17.0, "Trunk_Lid": 24.0, "Wheel_Detached": 21.0,
	"Door_FL": 30.0, "Door_FR": 30.0, "Door_RL": 27.0, "Door_RR": 27.0}
## Where the panels are, measured on the meshes, as (z, y) in body space. hood: front edge, rear edge. shield: bottom & top of
## the windshield, then half its width. hatch: hinge line & lower lip of the tailgate. bumper: its top edge. wheel: front axle
## z, rear axle z, radius. rear_door: z of its rear edge, -INF = none.
const PANELS := {
	"v10_veh_toyota_prius": {"hood": [Vector2(-2.12, 0.67), Vector2(-1.27, 0.86)], "shield": [Vector2(-1.25, 0.89), Vector2(-0.46, 1.37), 0.66],
		"hatch": [Vector2(1.20, 1.37), Vector2(2.27, 0.90)], "bumper": 0.60, "wheel": Vector3(-1.285, 1.275, 0.325), "rear_door": 0.92},
	"v10_veh_subaru_outback": {"hood": [Vector2(-2.34, 0.86), Vector2(-1.27, 1.04)], "shield": [Vector2(-1.23, 1.05), Vector2(-0.67, 1.46), 0.68],
		"hatch": [Vector2(1.80, 1.46), Vector2(2.41, 0.84)], "bumper": 0.68, "wheel": Vector3(-1.373, 1.277, 0.355), "rear_door": 0.92},
	"v10_veh_rivian_suv": {"hood": [Vector2(-2.44, 1.16), Vector2(-1.29, 1.24)], "shield": [Vector2(-1.27, 1.28), Vector2(-0.75, 1.81), 0.74],
		"hatch": [Vector2(2.12, 1.80), Vector2(2.52, 1.00)], "bumper": 0.80, "wheel": Vector3(-1.489, 1.449, 0.408), "rear_door": 1.02},
	"v10_veh_ppb_interceptor": {"hood": [Vector2(-2.42, 1.03), Vector2(-1.24, 1.16)], "shield": [Vector2(-1.21, 1.18), Vector2(-0.63, 1.70), 0.72],
		"hatch": [Vector2(2.02, 1.70), Vector2(2.52, 1.00)], "bumper": 0.72, "wheel": Vector3(-1.362, 1.447, 0.385), "rear_door": 1.00},
	"v10_veh_pfr_battalion": {"hood": [Vector2(-2.42, 1.17), Vector2(-1.27, 1.24)], "shield": [Vector2(-1.24, 1.27), Vector2(-0.68, 1.77), 0.74],
		"hatch": [Vector2(2.12, 1.77), Vector2(2.57, 1.00)], "bumper": 0.80, "wheel": Vector3(-1.408, 1.476, 0.410), "rear_door": 1.02},
	"v10_veh_delivery_van": {"hood": [Vector2(-2.96, 1.11), Vector2(-2.40, 1.27)], "shield": [Vector2(-2.38, 1.32), Vector2(-1.88, 2.13), 0.80],
		"hatch": [Vector2(2.89, 2.50), Vector2(2.92, 0.75)], "bumper": 0.76, "wheel": Vector3(-1.929, 1.579, 0.370), "rear_door": -INF},
	"v15_car_toyota_prius": {"hood": [Vector2(-2.12, 0.67), Vector2(-1.27, 0.86)], "shield": [Vector2(-1.25, 0.89), Vector2(-0.46, 1.37), 0.66],
		"hatch": [Vector2(1.20, 1.37), Vector2(2.27, 0.90)], "bumper": 0.60, "wheel": Vector3(-1.285, 1.275, 0.325), "rear_door": 0.92},
	"v15_car_subaru_outback": {"hood": [Vector2(-2.34, 0.86), Vector2(-1.27, 1.04)], "shield": [Vector2(-1.23, 1.05), Vector2(-0.67, 1.46), 0.68],
		"hatch": [Vector2(1.80, 1.46), Vector2(2.41, 0.84)], "bumper": 0.68, "wheel": Vector3(-1.373, 1.277, 0.355), "rear_door": 0.92},
	"v15_car_honda_crv": {"hood": [Vector2(-2.24, 0.92), Vector2(-1.22, 1.08)], "shield": [Vector2(-1.18, 1.10), Vector2(-0.62, 1.56), 0.70],
		"hatch": [Vector2(1.84, 1.56), Vector2(2.32, 0.88)], "bumper": 0.70, "wheel": Vector3(-1.35, 1.35, 0.36), "rear_door": 0.96},
	"v15_car_rivian_r1s": {"hood": [Vector2(-2.44, 1.16), Vector2(-1.29, 1.24)], "shield": [Vector2(-1.27, 1.28), Vector2(-0.75, 1.81), 0.74],
		"hatch": [Vector2(2.12, 1.80), Vector2(2.52, 1.00)], "bumper": 0.80, "wheel": Vector3(-1.489, 1.449, 0.408), "rear_door": 1.02},
	"v15_car_ford_f150": {"hood": [Vector2(-2.78, 1.20), Vector2(-1.48, 1.28)], "shield": [Vector2(-1.44, 1.30), Vector2(-0.88, 1.88), 0.76],
		"hatch": [Vector2(2.75, 1.32), Vector2(2.85, 0.88)], "bumper": 0.82, "wheel": Vector3(-1.72, 1.72, 0.41), "rear_door": 1.02},
	"v15_car_sprinter_van": {"hood": [Vector2(-2.96, 1.11), Vector2(-2.40, 1.27)], "shield": [Vector2(-2.38, 1.32), Vector2(-1.88, 2.13), 0.80],
		"hatch": [Vector2(2.89, 2.50), Vector2(2.92, 0.75)], "bumper": 0.76, "wheel": Vector3(-1.929, 1.579, 0.370), "rear_door": -INF},
	"v15_ppb_interceptor": {"hood": [Vector2(-2.42, 1.03), Vector2(-1.24, 1.16)], "shield": [Vector2(-1.21, 1.18), Vector2(-0.63, 1.70), 0.72],
		"hatch": [Vector2(2.02, 1.70), Vector2(2.52, 1.00)], "bumper": 0.72, "wheel": Vector3(-1.475, 1.475, 0.370), "rear_door": 1.00},
	# Measured from their models, like their DOORS. The Cybertruck's hatch is its tailgate; the Cybercab has two doors.
	"v15_car_tesla_cybertruck": {"hood": [Vector2(-2.81, 1.05), Vector2(-1.64, 1.38)], "shield": [Vector2(-1.63, 1.39), Vector2(-0.26, 1.77), 0.80],
		"hatch": [Vector2(2.62, 1.22), Vector2(2.84, 0.80)], "bumper": 0.72, "wheel": Vector3(-1.935, 1.705, 0.445), "rear_door": 0.88},
	"v15_car_tesla_modely": {"hood": [Vector2(-2.27, 0.72), Vector2(-1.00, 0.97)], "shield": [Vector2(-1.06, 0.95), Vector2(-0.18, 1.55), 0.70],
		"hatch": [Vector2(1.28, 1.50), Vector2(2.35, 0.90)], "bumper": 0.66, "wheel": Vector3(-1.495, 1.395, 0.355), "rear_door": 0.96},
	"v15_car_tesla_cybercab": {"hood": [Vector2(-2.15, 0.68), Vector2(-1.09, 0.96)], "shield": [Vector2(-1.21, 0.91), Vector2(-0.26, 1.34), 0.68],
		"hatch": [Vector2(0.72, 1.39), Vector2(2.15, 0.80)], "bumper": 0.58, "wheel": Vector3(-1.395, 1.355, 0.365), "rear_door": -INF},
}

const V10 := "res://assets_v4/v10_veh_"
## a = bullet vehicle (front damage), b = struck vehicle. yaw_*: travel heading, 0 = north (-Z). rest_*: extra rotation
## at final rest. hit_b: contact on b as a fraction of its half width/length. push: metres b was shoved by a.
const MVC_SITES := [
	{
		"pos": Vector2(-38.9, -156.2), "address": "SE Cesar E Chavez Blvd & SE Hawthorne Blvd",
		"desc": "Two-vehicle T-bone, front passenger pinned behind crushed door",
		"a": "rivian_suv", "b": "toyota_prius", "yaw_a": 0.0, "yaw_b": -PI * 0.5,
		"rest_a": -0.16, "rest_b": 0.42, "hit_b": Vector2(1.0, -0.10), "push": 4.2,
	},
	{
		"pos": Vector2(-55.1, -961.7), "address": "SE Cesar E Chavez Blvd & SE Stark St",
		"desc": "Offset head-on, both hoods crushed, one occupant trapped by the dash",
		"a": "subaru_outback", "b": "rivian_suv", "yaw_a": PI, "yaw_b": 0.0,
		"rest_a": 0.20, "rest_b": 0.34, "hit_b": Vector2(-0.38, -1.0), "push": 1.6,
	},
	{
		"pos": Vector2(-271.6, -156.9), "address": "SE Hawthorne Blvd & SE 37th Ave",
		"desc": "Delivery van into passenger-side doors, patient entrapped",
		"a": "delivery_van", "b": "subaru_outback", "yaw_a": -PI * 0.5, "yaw_b": PI,
		"rest_a": 0.10, "rest_b": -0.38, "hit_b": Vector2(1.0, 0.08), "push": 3.6,
	},
	{
		"pos": Vector2(-23.0, 650.8), "address": "SE Cesar E Chavez Blvd & SE Division St",
		"desc": "High-speed rear-end, trunk crushed into the rear seat",
		"a": "rivian_suv", "b": "toyota_prius", "yaw_a": 0.0, "yaw_b": 0.0,
		"rest_a": 0.08, "rest_b": -0.36, "hit_b": Vector2(0.22, 1.0), "push": 5.5,
	},
	{
		"pos": Vector2(-564.1, -645.6), "address": "SE Belmont St & SE 34th Ave",
		"desc": "Red-light T-bone, front doors jammed, extrication needed",
		"a": "toyota_prius", "b": "subaru_outback", "yaw_a": PI * 0.5, "yaw_b": 0.0,
		"rest_a": 0.18, "rest_b": -0.30, "hit_b": Vector2(1.0, -0.22), "push": 2.6,
	},
	{
		"pos": Vector2(-563.5, -160.2), "address": "SE Hawthorne Blvd & SE 34th Ave",
		"desc": "Westbound SUV T-boned a northbound sedan, front door crushed, driver pinned",
		"a": "rivian_suv", "b": "toyota_prius", "yaw_a": PI * 0.5, "yaw_b": 0.0,
		"rest_a": -0.14, "rest_b": 0.36, "hit_b": Vector2(1.0, -0.12), "push": 3.0,
	},
]

## Street facades from the Portland footprint data: wall = point on the wall face, normal = out of the building. Each face was
## checked against the building's footprint and has no tree, pole or hydrant within 3 m of the tire tracks. At 1713 the
## tracks do cross the front hedge & retaining wall.
## "near" lists neighbouring street numbers that have no footprint of their own; asking for one picks this site.
## The city's records still list Cesar E Chavez Blvd under its old name, SE 39th Ave.
const CAR_INTO_BLDG_SITES := [
	{
		"wall": Vector2(-223.60, -168.60), "normal": Vector2(0.0, 1.0), "address": "3729 SE Hawthorne Blvd",
		"near": ["3735 SE Hawthorne"], "model": "subaru_outback", "skew": 0.26,
		"desc": "Vehicle into storefront, front end through the wall, driver still in the car",
	},
	{
		"wall": Vector2(117.23, -645.45), "normal": Vector2(0.0, -1.0), "address": "4014 SE Belmont St",
		"near": ["4012 SE Belmont"], "model": "delivery_van", "skew": 0.20,
		"desc": "Delivery van into occupied building, check structural stability & gas",
	},
	{
		"wall": Vector2(-48.53, 68.40), "normal": Vector2(1.0, 0.0), "address": "1811 SE Cesar E Chavez Blvd",
		"near": ["1740 SE Cesar E Chavez", "1811 SE 39th"], "model": "rivian_suv", "skew": 0.30,
		"desc": "SUV left the roadway into a house, occupants inside",
	},
	{
		"wall": Vector2(-50.95, 6.31), "normal": Vector2(1.0, 0.0), "address": "1713 SE 39th Ave",
		"near": ["1713 SE Cesar E Chavez"], "model": "subaru_outback", "skew": 0.16,
		"desc": "Vehicle into the front of a house across from Station 9",
	},
]


## One blow, in the vehicle's body space.
class Dent:
	var center: Vector3
	var dir: Vector3            # unit, pointing into the vehicle
	var depth: float
	var radius: float
	var span: float             # half width of the contact patch
	var phase: float


class MeshPart:
	var node: MeshInstance3D
	var original: Mesh
	var overrides: Array[Material] = []
	var to_body: Transform3D
	var arrays: Array = []      # one surface array set per surface
	var mats: Array[Material] = []
	var names: PackedStringArray = PackedStringArray()


## Convex piece of sheet metal to remove. Inside = behind every plane.
class PanelCut:
	var planes: Array[Plane] = []
	var only: PackedStringArray = PackedStringArray()     # material name prefixes; empty = everything

	var spare_wheels: bool = false

	func applies_to(nm: String) -> bool:
		if spare_wheels and (nm.begins_with("Tire") or nm.begins_with("Wheel") or nm.begins_with("Caliper")):
			return false
		if only.is_empty():
			return true
		for prefix in only:
			if nm.begins_with(prefix):
				return true
		return false


class PanelHinge:
	var axis: Vector3
	var angle: float = 0.0
	var goal: float = 0.0
	var rate: float = 0.0


class FluidPuddle:
	var node: MeshInstance3D
	var at: Vector3
	var basis: Basis
	var size: float
	var age: float = 0.0

	func spread() -> void:
		var s := size * lerpf(0.12, 1.0, 1.0 - exp(-age / 7.0))
		node.global_transform = Transform3D(basis * Basis.from_scale(Vector3(s, 1.0, s)), at)


class EngineFire:
	var root: Node3D
	var flames: CPUParticles3D
	var cabin: CPUParticles3D
	var smoke: CPUParticles3D
	var light: OmniLight3D
	var intensity: float = 0.42
	var age: float = 0.0
	var wet: float = 0.0              # seconds until it grows again after the last water
	var desc: String = ""


## A panel or wheel that came off, as a RigidBody3D.
class LoosePart:
	var body: RigidBody3D
	var rec: CrashRecord              # the wreck it belongs to; null for a parked car
	var ground: CrashRecord           # road heights around it
	var part: String
	var hull := PackedVector3Array()  # contact points, body space
	var face := Vector3.ZERO          # bumpers: the outer face, body space. They come to rest with it up or down
	var reach: float = 0.5
	var radius2: float = 0.1          # squared radius of gyration
	var plane_at: Vector3 = Vector3.INF
	var plane_n: Vector3 = Vector3.UP
	var age: float = 0.0
	var calm: float = 0.0
	var calm_at: Vector3 = Vector3.INF
	var sample: float = 0.0
	var frozen: bool = false
	var clanged: bool = false


## Everything one vehicle has been through since it was last whole.
class CrashDamageState:
	var damage: float = 0.0
	var stage: int = 0
	var hits: int = 0
	var zones := {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0}
	var last_zone: String = ""
	var kit: bool = false             # a car the kit parts fit on
	var spec: Dictionary = {}         # see PANELS
	var crush: Vector4 = Vector4.ZERO # metres pushed in: front, rear, left, right
	var baked: Vector4 = Vector4.ZERO # the part of it already in the mesh, which is what the next cuts will find
	var lean: float = 1.0             # +-1: which way things hang
	var root: Node3D
	var paint: StandardMaterial3D
	var shown := {}                   # part name -> MeshInstance3D on the car
	var liners := {}                  # name -> MeshInstance3D
	var hinges := {}                  # part name -> PanelHinge
	var state := {}                   # part name -> "loose", "open", "off"; Windshield -> "cracked", "out"
	var wheels_off := PackedInt32Array()
	var sag: Vector3 = Vector3.ZERO   # pitch, roll, drop of a body that lost a wheel
	var sag_goal: Vector3 = Vector3.ZERO
	var head_out: bool = false
	var tail_out: bool = false
	var dark: bool = false
	var leaking: bool = false
	var burnt: bool = false
	var puddles: Array[FluidPuddle] = []
	var fire: EngineFire
	# V15K Museum-Grade Multi-Part Real Portland Fleet: real sculpted nodes on this crash.
	var v15k: bool = false
	var v15k_parts: Dictionary = {}                    # part name -> Node3D on the AI vehicle body
	var v15k_detached: Dictionary = {}                 # part name -> true once the real node is gone
	var v15k_hood_angle: float = 0.0                   # radians the real hood is pitched upward
	var airbag_nodes: Array[Node3D] = []               # the three SRS bags on this instance
	var airbags_deployed: bool = false
	var airbag_age: float = 0.0                        # seconds since the initiator fired


## What heat has done to one vehicle: on its lane, wrecked, or parked at the curb. See "Fire damage".
class BurnState:
	var body: Node3D
	var v: TrafficManager.AIVehicle   # the real one, or a stand-in carrying the size of a parked car
	var parked: bool = false
	var wheel: Vector3                # front axle z, rear axle z, radius
	var heat_c: float = Engine9Controller.HULL_AMBIENT_C
	var damage: float = 0.0           # 0..100
	var tires := PackedByteArray([0, 0, 0, 0])
	var glass_out: bool = false
	var exposed: float = 0.0          # > 0 while something heats it
	var wet: float = 0.0
	var pop_cool: float = 0.0
	var shade: float = -1.0           # char level the paint currently shows
	var swaps: Array[Array] = []      # [MeshInstance3D, surface, override before, our copy]
	var looks: Dictionary = {}        # source material -> BurnLook
	var kit_paint := Color.TRANSPARENT
	var sag := Vector3.ZERO           # pitch, roll, heave the flat tires ask for
	var sag_now := Vector3.ZERO       # parked cars only; a wreck settles through CrashDamageState.sag
	var rest: Transform3D
	var squat: Dictionary = {}        # wheel node -> scale on a sound tire
	var fx: Node3D
	var hood: CPUParticles3D
	var rubber: CPUParticles3D
	var fire: EngineFire              # parked cars only
	var burnt: bool = false


class BurnLook:
	var mat: BaseMaterial3D
	var albedo: Color
	var rough: float
	var metal: float
	var spec: float
	var coat: float
	var glow: float
	var see_through: BaseMaterial3D.Transparency
	var glass: bool


class CrashRecord:
	var dmg := CrashDamageState.new()
	var model: String = ""            # key into VEHICLE_MASS_KG & VEHICLE_RIGIDITY
	var rigidity: float = 1.0
	var cabin_limit: float = STAGE_3  # damage at which the passenger cell gives way
	var hardest_delta_v: float = 0.0  # what the worst hit so far did to the occupants, m/s
	var bus_alerted: bool = false     # its passengers have already been dealt with
	var cuts: Array[PanelCut] = []
	var v: TrafficManager.AIVehicle
	var vel: Vector3 = Vector3.ZERO
	var ang: float = 0.0
	var yaw: float = 0.0
	var asleep: bool = false
	var site: int = -1
	var visited: bool = false
	var age: float = 0.0
	var unseen: float = 0.0
	var last_hit: float = -10.0
	var front_damage: float = 0.0
	var dents: int = 0
	var phase: float = 0.0
	# suspension: x = pitch, y = roll
	var tilt: Vector2 = Vector2.ZERO
	var tilt_vel: Vector2 = Vector2.ZERO
	var tip: float = 0.0              # cyclists fall over
	var wall_normal: Vector3 = Vector3.ZERO
	var wall_time: float = 0.0
	var ground: PackedVector3Array = PackedVector3Array()
	var ground_center: Vector3 = Vector3.ZERO
	var parts: Array[MeshPart] = []
	var head_glow: StandardMaterial3D
	var head_glow_energy: float = 0.0
	var box: BoxShape3D
	var box_node: CollisionShape3D
	var box_size: Vector3
	var box_pos: Vector3
	var pending: Array[Dent] = []
	var job: CrumpleJob
	var task: int = -1
	var skid: SkidMarks
	var wheel_last: PackedVector3Array = PackedVector3Array()
	var skid_alpha: float = 0.0
	var steam: CPUParticles3D
	var smoke: CPUParticles3D
	var debris: Array[DebrisField] = []
	var last_wall: float = -10.0
	var curb_line: float = INF        # staged building scenes: lane centre to curb, so the sidewalk is raised
	var lawn: bool = false            # a yard lies between the sidewalk and the building
	var door: TrappedDoor


## The jammed front door of a staged wreck, from first bite of the spreader to lying on the asphalt.
class TrappedDoor:
	var address: String = ""
	var side: float = 1.0             # +1 = the vehicle's right (+X)
	var lo: Vector3                   # opening, body space
	var hi: Vector3
	var hinge: Vector3
	var cabin: Vector4
	var half_wid: float
	var hull := PackedVector3Array()  # extreme points of the door mesh, for resting on the ground
	var progress: float = 0.0
	var opened: bool = false
	var stabilized: bool = false      # 4-point step-chocks wedged under rocker panels
	var battery_disconnected: bool = false  # 12V negative / HV loop isolated before cutting
	var windshield_cut: bool = false  # laminated windshield cleared during glass-management phase
	var job: DoorCutJob
	var task: int = -1
	var node: MeshInstance3D          # child of the wreck while hinged, of VehicleCrashPhysics once it is off
	var idle: float = 10.0            # seconds since the spreader last pushed
	var rattling: bool = false
	var rest: Transform3D
	var next_creak: float = 0.0
	# flight
	var flying: bool = false
	var center: Vector3               # middle of the door mesh, in its own space
	var pos: Vector3
	var basis: Basis
	var vel: Vector3
	var spin: Vector3
	var landed: bool = false
	var grounded: bool = false
	var air: float = 0.0

	func mouth() -> Vector3:
		return Vector3(hi.x if side > 0.0 else lo.x, (lo.y + hi.y) * 0.5, (lo.z + hi.z) * 0.5)


## What one building impact leaves on a facade. Lives as long as its wreck; Engine 9's own (rec = null) time out.
class WallScar:
	var rec: CrashRecord
	var node: Node3D
	var rubble: BrickDebrisField
	var unseen: float = 0.0


## Dark rubber ribbons, one growing triangle list per crash.
class SkidMarks:
	extends MeshInstance3D
	const MAX_VERTS := 4200
	var _v := PackedVector3Array()
	var _n := PackedVector3Array()
	var _c := PackedColorArray()
	var _dirty := false

	func add_segment(a: Vector3, b: Vector3, width: float, alpha_a: float, alpha_b: float) -> void:
		if _v.size() >= MAX_VERTS:
			return
		var side := (b - a).cross(Vector3.UP)
		if side.length_squared() < 1e-6:
			return
		side = side.normalized() * width * 0.5
		var ca := Color(1.0, 1.0, 1.0, alpha_a)
		var cb := Color(1.0, 1.0, 1.0, alpha_b)
		_v.append_array([a - side, b - side, b + side, a - side, b + side, a + side])
		_c.append_array([ca, cb, cb, ca, cb, ca])
		for k in range(6):
			_n.append(Vector3.UP)
		_dirty = true

	func commit() -> void:
		if not _dirty:
			return
		_dirty = false
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = _v
		arr[Mesh.ARRAY_NORMAL] = _n
		arr[Mesh.ARRAY_COLOR] = _c
		var am := mesh as ArrayMesh
		if am == null:
			am = ArrayMesh.new()
			mesh = am
		am.clear_surfaces()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)


## Glass cubes & bumper fragments that fly, bounce once or twice and stay on the road.
class DebrisField:
	extends Node3D
	var _mm: Array[MultiMesh] = []
	var _pos := PackedVector3Array()
	var _vel := PackedVector3Array()
	var _rot := PackedVector3Array()
	var _size := PackedFloat32Array()
	var _floor := PackedFloat32Array()
	var _n_glass: int = 0
	var _left: int = 0

	## glass_at: the broken pane. Every cube comes to rest within `spread` metres of it.
	func build(at: Vector3, dir: Vector3, n_glass: int, n_trim: int, floor_y: float, glass_mesh: Mesh, trim_mesh: Mesh, rng: RandomNumberGenerator,
			glass_at: Vector3, glass_floor: float, spread: float) -> void:
		_n_glass = n_glass
		_left = n_glass + n_trim
		for pair: Array in [[glass_mesh, n_glass], [trim_mesh, n_trim]]:
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.mesh = pair[0]
			mm.instance_count = pair[1]
			mm.custom_aabb = AABB(at - Vector3(14.0, 3.0, 14.0), Vector3(28.0, 8.0, 28.0))
			var mi := MultiMeshInstance3D.new()
			mi.multimesh = mm
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.visibility_range_end = 110.0
			add_child(mi)
			_mm.append(mm)
		for i in range(_left):
			var glass := i < n_glass
			if glass:
				_throw_glass(glass_at, dir, glass_floor, spread, rng)
				continue
			_pos.append(at + Vector3(rng.randf_range(-0.5, 0.5), rng.randf_range(-0.1, 0.4), rng.randf_range(-0.5, 0.5)))
			var out := Vector3(rng.randfn(0.0, 1.0), 0.0, rng.randfn(0.0, 1.0)) * 1.1
			_vel.append(dir * rng.randf_range(0.3, 4.5) + out + Vector3.UP * rng.randf_range(0.6, 3.4))
			_rot.append(Vector3(rng.randf() * TAU, rng.randf() * TAU, rng.randf() * TAU))
			_size.append(rng.randf_range(0.5, 1.5))
			_floor.append(floor_y)
		_write()

	func _throw_glass(from: Vector3, dir: Vector3, floor_y: float, spread: float, rng: RandomNumberGenerator) -> void:
		## Picks the landing spot first, then the throw that ends there after the bounces of step().
		var jitter := Vector3(rng.randf_range(-0.35, 0.35), rng.randf_range(-0.15, 0.15), rng.randf_range(-0.2, 0.2))
		var p := from + jitter
		var way := Vector3(dir.x, 0.0, dir.z).limit_length(1.0)
		var turn := rng.randf() * TAU
		var goal := (Vector3(cos(turn), 0.0, sin(turn)) * pow(rng.randf(), 0.7) * 0.85 + way * 0.25).limit_length(0.95) * spread
		var rise := rng.randf_range(0.3, 2.2)
		var fall := sqrt(rise * rise + 2.0 * 9.81 * maxf(p.y - floor_y, 0.05))
		var air := (rise + fall) / 9.81 + 0.5 * (2.0 * 0.28 * fall / 9.81) / (1.0 - 0.5 * 0.28)
		var flat := goal - Vector3(jitter.x, 0.0, jitter.z)
		_pos.append(p)
		_vel.append(flat / air + Vector3.UP * rise)
		_rot.append(Vector3(rng.randf() * TAU, rng.randf() * TAU, rng.randf() * TAU))
		_size.append(rng.randf_range(0.6, 2.0))
		_floor.append(floor_y)

	func step(dt: float) -> bool:
		## False once everything has settled.
		if _left <= 0:
			return false
		for i in range(_pos.size()):
			var vel := _vel[i]
			if vel == Vector3.ZERO:
				continue
			vel.y -= 9.81 * dt
			var p := _pos[i] + vel * dt
			var rest := _floor[i] + 0.008 * _size[i]
			if p.y <= rest:
				p.y = rest
				vel = Vector3(vel.x * 0.5, -vel.y * 0.28, vel.z * 0.5)
				if vel.length_squared() < 0.16:
					vel = Vector3.ZERO
					_rot[i] = Vector3(0.0, _rot[i].y, 0.0)
					_left -= 1
			else:
				_rot[i] += Vector3(9.0, 5.0, 7.0) * dt
			_pos[i] = p
			_vel[i] = vel
		_write()
		return _left > 0

	func _write() -> void:
		for i in range(_pos.size()):
			var xf := Transform3D(Basis.from_euler(_rot[i]).scaled(Vector3.ONE * _size[i]), _pos[i])
			if i < _n_glass:
				_mm[0].set_instance_transform(i, xf)
			else:
				_mm[1].set_instance_transform(i - _n_glass, xf)


## Hot orange steel chips under the spreader tips. One fixed MultiMesh, hidden when nothing is flying.
class SparkPool:
	extends MultiMeshInstance3D
	var _pos := PackedVector3Array()
	var _vel := PackedVector3Array()
	var _life := PackedFloat32Array()
	var _floor: float = 0.0
	var _next: int = 0
	var _due: float = 0.0

	func build(count: int, chip: Mesh) -> void:
		multimesh = MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.mesh = chip
		multimesh.instance_count = count
		cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		top_level = true
		visible = false
		_pos.resize(count)
		_vel.resize(count)
		_life.resize(count)
		for i in range(count):
			_write(i)

	func spray(at: Vector3, out: Vector3, amount: float, floor_y: float, rng: RandomNumberGenerator) -> void:
		_floor = floor_y
		_due += amount
		while _due >= 1.0:
			_due -= 1.0
			_pos[_next] = at + Vector3(rng.randf_range(-0.02, 0.02), rng.randf_range(-0.07, 0.07), rng.randf_range(-0.02, 0.02))
			_vel[_next] = out * rng.randf_range(0.8, 4.2) + Vector3(rng.randfn(0.0, 1.1), rng.randf_range(-0.3, 2.6), rng.randfn(0.0, 1.1))
			_life[_next] = rng.randf_range(0.22, 0.62)
			_next = (_next + 1) % _life.size()
		custom_aabb = AABB(at - Vector3.ONE * 5.0, Vector3.ONE * 10.0)
		visible = true

	func clear() -> void:
		for i in range(_life.size()):
			_life[i] = 0.0
			_write(i)
		_due = 0.0
		visible = false

	func step(dt: float) -> void:
		if not visible:
			return
		var live := false
		for i in range(_life.size()):
			if _life[i] <= 0.0:
				continue
			_life[i] -= dt
			_vel[i].y -= 9.81 * dt
			_pos[i] += _vel[i] * dt
			if _pos[i].y < _floor + 0.01:
				_pos[i].y = _floor + 0.01
				_vel[i] = Vector3(_vel[i].x * 0.6, absf(_vel[i].y) * 0.35, _vel[i].z * 0.6)
			live = live or _life[i] > 0.0
			_write(i)
		visible = live

	func _write(i: int) -> void:
		if _life[i] <= 0.0:
			multimesh.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3.ONE * 0.0001), _pos[i]))
			return
		# Stretched along the direction of flight, thinning out as it cools.
		var d := _vel[i].normalized() if _vel[i].length_squared() > 0.01 else Vector3.FORWARD
		var b := Basis.looking_at(d, Vector3.RIGHT if absf(d.y) > 0.95 else Vector3.UP)
		var k := clampf(_life[i] * 4.0, 0.2, 1.0)
		multimesh.set_instance_transform(i, Transform3D(b * Basis.from_scale(Vector3(k, k, 0.5 + _vel[i].length() * 0.35)), _pos[i]))


## Brick, block, plasterboard, stud splinters & glass knocked out of a wall. Flies and settles like DebrisField.
class BrickDebrisField:
	extends DebrisField
	enum { BRICK, BLOCK, BOARD, STUD, GLASS }
	const HALF_T := [0.033, 0.06, 0.008, 0.02, 0.006]
	const TINTS := [Color(0.50, 0.20, 0.14), Color(0.52, 0.51, 0.48), Color(0.86, 0.84, 0.79), Color(0.66, 0.48, 0.30), Color(1, 1, 1)]
	var _kind := PackedInt32Array()
	var _slot := PackedInt32Array()
	var _shape := PackedVector3Array()

	## at = wall face at ground level, n = out of the building. settled = a pile that is already on the ground, kept clear
	## of the `clear_half` metres either side of the centre where the vehicle stands.
	func build_rubble(at: Vector3, n: Vector3, width: float, height: float, severity: float, speed: float, settled: bool,
			clear_half: float, meshes: Array[Mesh], rng: RandomNumberGenerator) -> void:
		var counts := [int(lerpf(26.0, 72.0, severity)), int(lerpf(6.0, 16.0, severity)), int(lerpf(10.0, 26.0, severity)),
			int(lerpf(5.0, 13.0, severity)), int(lerpf(18.0, 46.0, severity))]
		var side := Vector3.UP.cross(n)
		for k in range(counts.size()):
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.use_colors = true
			mm.mesh = meshes[k]
			mm.instance_count = counts[k]
			mm.custom_aabb = AABB(at - Vector3(14.0, 3.0, 14.0), Vector3(28.0, 9.0, 28.0))
			var mi := MultiMeshInstance3D.new()
			mi.multimesh = mm
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mi.visibility_range_end = 130.0
			add_child(mi)
			_mm.append(mm)
			for i in range(counts[k]):
				_kind.append(k)
				_slot.append(i)
				mm.set_instance_color(i, (TINTS[k] as Color).darkened(rng.randf_range(0.0, 0.35)))
				var size := rng.randf_range(0.6, 1.25)
				_size.append(size)
				_shape.append(Vector3(rng.randf_range(0.45, 1.0), rng.randf_range(0.8, 1.2), rng.randf_range(0.6, 1.0)) if k != GLASS else Vector3.ONE * 1.6)
				# DebrisField.step() rests a piece 0.008 * size above its floor.
				var lie: float = at.y + HALF_T[k] * size - 0.008 * size
				if settled:
					var along := rng.randfn(0.0, width * 0.42)
					var out := absf(rng.randfn(0.0, 0.75)) + 0.06
					if absf(along) < clear_half:
						along = (clear_half + rng.randf_range(0.0, 0.5)) * (1.0 if rng.randf() < 0.5 else -1.0)
					var heap := 0.30 * severity * exp(-out * 2.2) * exp(-absf(absf(along) - clear_half) * 1.6) * rng.randf()
					_floor.append(lie)
					_pos.append(Vector3(at.x, lie + 0.008 * size + heap, at.z) + side * along + n * out)
					_vel.append(Vector3.ZERO)
					var tilt := minf(heap * 4.0, 0.7)
					_rot.append(Vector3(rng.randf_range(-tilt, tilt), rng.randf() * TAU, rng.randf_range(-tilt, tilt)))
				else:
					_floor.append(lie)
					_pos.append(at + side * rng.randf_range(-0.5, 0.5) * width + n * rng.randf_range(0.05, 0.3) + Vector3.UP * rng.randf_range(0.25, maxf(0.5, height)))
					_vel.append(n * rng.randf_range(0.4, 1.2 + speed * 0.32) + side * rng.randfn(0.0, 1.3) + Vector3.UP * rng.randf_range(0.2, 1.4 + speed * 0.16))
					_rot.append(Vector3(rng.randf() * TAU, rng.randf() * TAU, rng.randf() * TAU))
		_left = 0 if settled else _pos.size()
		_write()

	func _write() -> void:
		for i in range(_pos.size()):
			_mm[_kind[i]].set_instance_transform(_slot[i], Transform3D(Basis.from_euler(_rot[i]) * Basis.from_scale(_shape[i] * _size[i]), _pos[i]))


## Flat-shaded, vertex-coloured triangles.
class Soup:
	var _v := PackedVector3Array()
	var _n := PackedVector3Array()
	var _c := PackedColorArray()

	func quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3, out: Vector3, col: Color) -> void:
		var n := (c - a).cross(b - a)
		if n.length_squared() < 1e-12:
			return
		if n.dot(out) < 0.0:
			var swap := b
			b = d
			d = swap
			n = -n
		n = n.normalized()
		for p: Vector3 in [a, b, c, a, c, d]:
			_v.append(p)
			_n.append(n)
			_c.append(col)

	func box(xf: Transform3D, size: Vector3, col: Color) -> void:
		for axis in range(3):
			for s: float in [-1.0, 1.0]:
				var o := Vector3.ZERO
				var u := Vector3.ZERO
				var w := Vector3.ZERO
				o[axis] = s * size[axis] * 0.5
				u[(axis + 1) % 3] = size[(axis + 1) % 3] * 0.5
				w[(axis + 2) % 3] = size[(axis + 2) % 3] * 0.5
				quad(xf * (o - u - w), xf * (o + u - w), xf * (o + u + w), xf * (o - u + w), xf.basis * o, col)

	func mesh() -> ArrayMesh:
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = _v
		arr[Mesh.ARRAY_NORMAL] = _n
		arr[Mesh.ARRAY_COLOR] = _c
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return am


## Pure array work; runs on a WorkerThreadPool thread and touches no nodes or resources.
class CrumpleJob:
	extends RefCounted
	const MAX_EDGE := 0.18
	const MAX_INDICES := 90000
	const MAX_CRUMPLE := 0.78              # metres one blow can push the metal in
	const CREASE_COS := 0.64               # panels meeting at less than about 50 degrees shade as one surface
	var dents: Array[Dent] = []
	var cuts: Array[PanelCut] = []         # done first: they are aimed at the metal as it was before these dents
	var arrays: Array = []                 # [part][surface] -> surface arrays; replaced with new arrays where changed
	var names: Array[PackedStringArray] = []
	var xforms: Array[Transform3D] = []
	var changed: PackedByteArray = PackedByteArray()

	func run() -> void:
		for c in cuts:
			for p in range(arrays.size()):
				for s in range((arrays[p] as Array).size()):
					if not c.applies_to(names[p][s]):
						continue
					var out := _cut_surface(arrays[p][s], xforms[p], c.planes)
					if not out.is_empty():
						arrays[p][s] = out
						changed[p] = 1
		for d in dents:
			for p in range(arrays.size()):
				for s in range((arrays[p] as Array).size()):
					var nm := names[p][s]
					if nm.begins_with("Tire") or nm.begins_with("Wheel") or nm.begins_with("Caliper"):
						continue
					var out := _dent_surface(arrays[p][s], xforms[p], nm, d)
					if not out.is_empty():
						arrays[p][s] = out
						changed[p] = 1

	static func _cut_surface(src: Array, xf: Transform3D, planes: Array[Plane]) -> Array:
		## The surface without what lies behind all planes, or [] when nothing does.
		var idx := PackedInt32Array()
		if src[Mesh.ARRAY_INDEX] != null:
			idx = src[Mesh.ARRAY_INDEX]
		else:
			for i in range((src[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()):
				idx.append(i)
		if idx.is_empty():
			return []
		var body_v: PackedVector3Array = xf * (src[Mesh.ARRAY_VERTEX] as PackedVector3Array)
		var box := AABB(body_v[idx[0]], Vector3.ZERO)
		for i in idx:
			box = box.expand(body_v[i])
		for pl in planes:
			if pl.distance_to(box.get_support(-pl.normal)) > 0.0:
				return []
		var verts: PackedVector3Array = (src[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
		var norms: PackedVector3Array = (src[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
		var uvs := PackedVector2Array()
		if src[Mesh.ARRAY_TEX_UV] != null:
			uvs = (src[Mesh.ARRAY_TEX_UV] as PackedVector2Array).duplicate()
		var tans := PackedFloat32Array()
		if src[Mesh.ARRAY_TANGENT] != null:
			tans = (src[Mesh.ARRAY_TANGENT] as PackedFloat32Array).duplicate()
		var cols := PackedColorArray()
		if src[Mesh.ARRAY_COLOR] != null:
			cols = (src[Mesh.ARRAY_COLOR] as PackedColorArray).duplicate()
		var kept := PackedInt32Array()
		var cut := false
		for t in range(0, idx.size(), 3):
			var miss := false
			for pl in planes:
				if pl.distance_to(body_v[idx[t]]) > 0.0 and pl.distance_to(body_v[idx[t + 1]]) > 0.0 and pl.distance_to(body_v[idx[t + 2]]) > 0.0:
					miss = true
					break
			if miss:
				kept.append_array([idx[t], idx[t + 1], idx[t + 2]])
				continue
			var poly: Array[int] = [idx[t], idx[t + 1], idx[t + 2]]
			var spared := PackedInt32Array()
			for pl in planes:
				var inside: Array[int] = []
				var outside: Array[int] = []
				for k in range(poly.size()):
					var a := poly[k]
					var b := poly[(k + 1) % poly.size()]
					var da := pl.distance_to(body_v[a])
					var db := pl.distance_to(body_v[b])
					if da <= 0.0:
						inside.append(a)
					else:
						outside.append(a)
					if (da <= 0.0) == (db <= 0.0):
						continue
					var f := da / (da - db)
					var m := verts.size()
					verts.append(verts[a].lerp(verts[b], f))
					body_v.append(body_v[a].lerp(body_v[b], f))
					norms.append(norms[a].lerp(norms[b], f).normalized())
					if not uvs.is_empty():
						uvs.append(uvs[a].lerp(uvs[b], f))
					if not cols.is_empty():
						cols.append(cols[a].lerp(cols[b], f))
					if not tans.is_empty():
						for q in range(3):
							tans.append(lerpf(tans[a * 4 + q], tans[b * 4 + q], f))
						tans.append(tans[a * 4 + 3])
					inside.append(m)
					outside.append(m)
				for k in range(1, outside.size() - 1):
					spared.append_array([outside[0], outside[k], outside[k + 1]])
				poly = inside
				if poly.size() < 3:
					break
			if poly.size() < 3:
				kept.append_array([idx[t], idx[t + 1], idx[t + 2]])      # only brushed a corner
				continue
			cut = true
			kept.append_array(spared)
		if not cut:
			return []
		var res: Array = []
		res.resize(Mesh.ARRAY_MAX)
		res[Mesh.ARRAY_VERTEX] = verts
		res[Mesh.ARRAY_NORMAL] = norms
		if not uvs.is_empty():
			res[Mesh.ARRAY_TEX_UV] = uvs
		if not tans.is_empty():
			res[Mesh.ARRAY_TANGENT] = tans
		if not cols.is_empty():
			res[Mesh.ARRAY_COLOR] = cols
		res[Mesh.ARRAY_INDEX] = kept
		return res

	static func falloff(p: Vector3, d: Dent) -> float:
		var t := d.dir.cross(Vector3.UP).normalized()
		var q := p - d.center
		q -= t * clampf(q.dot(t), -d.span, d.span)
		var dist := q.length()
		if dist >= d.radius:
			return 0.0
		var w := 1.0 - dist / d.radius
		return w * w * (3.0 - 2.0 * w) * smoothstep(WHEEL_SAFE_Y, WHEEL_SAFE_Y + 0.18, p.y)

	static func displace(p: Vector3, d: Dent, w: float) -> Vector3:
		## A smooth bowl with a few broad, rounded creases. Amplitude & slope are low enough that neighbouring vertices can
		## never overtake each other, so no triangle folds over and shows its back.
		var s1 := sin(p.dot(Vector3(3.1, 3.8, 1.9)) + d.phase)
		var s2 := sin(p.dot(Vector3(-2.2, 2.9, 4.4)) + d.phase * 1.7)
		var buckle := 0.6 * (1.0 - 2.0 * sqrt(s1 * s1 + 0.03)) + 0.4 * (1.0 - 2.0 * sqrt(s2 * s2 + 0.03))
		var out := p + d.dir * (minf(d.depth, MAX_CRUMPLE) * w * (1.0 + 0.09 * buckle))
		# Hoods & trunk lids tent upward when crushed lengthwise; doors mostly fold in.
		var tent := (0.15 if absf(d.dir.z) > 0.6 else 0.05) * smoothstep(0.55, 0.95, p.y) * (1.0 - smoothstep(1.0, 1.7, p.y))
		out.y += minf(d.depth, MAX_CRUMPLE) * w * tent * (0.8 + 0.3 * buckle)
		out.y = maxf(out.y, WHEEL_SAFE_Y)
		return out

	func _dent_surface(src: Array, xf: Transform3D, nm: String, d: Dent) -> Array:
		var verts: PackedVector3Array = src[Mesh.ARRAY_VERTEX]
		var body_v: PackedVector3Array = xf * verts
		var reach := d.radius + d.span
		var r2 := reach * reach
		# Triangles can be far bigger than the dent, so test the surface bounds rather than its vertices.
		var box := AABB(body_v[0], Vector3.ZERO)
		for p in body_v:
			box = box.expand(p)
		if not box.grow(reach).has_point(d.center):
			return []

		var idx: PackedInt32Array
		if src[Mesh.ARRAY_INDEX] != null:
			idx = (src[Mesh.ARRAY_INDEX] as PackedInt32Array).duplicate()
		else:
			for i in range(verts.size()):
				idx.append(i)
		var norms: PackedVector3Array = (src[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
		var uvs := PackedVector2Array()
		if src[Mesh.ARRAY_TEX_UV] != null:
			uvs = (src[Mesh.ARRAY_TEX_UV] as PackedVector2Array).duplicate()
		var tans := PackedFloat32Array()
		if src[Mesh.ARRAY_TANGENT] != null:
			tans = (src[Mesh.ARRAY_TANGENT] as PackedFloat32Array).duplicate()
		var cols := PackedColorArray()
		if src[Mesh.ARRAY_COLOR] != null:
			cols = (src[Mesh.ARRAY_COLOR] as PackedColorArray).duplicate()

		# 1. Subdivide long edges near the hit. The test uses only edge end points, so both sides of a seam agree.
		if not (nm.begins_with("Interior") or nm.begins_with("Seat") or nm.begins_with("Stanchion")):
			for _pass in range(4):
				if idx.size() > MAX_INDICES:
					break
				var mids := {}
				var out := PackedInt32Array()
				var split := false
				for t in range(0, idx.size(), 3):
					var c := [idx[t], idx[t + 1], idx[t + 2]]
					var m := [-1, -1, -1]
					var any := false
					for e in range(3):
						var a: int = c[e]
						var b: int = c[(e + 1) % 3]
						var pa := body_v[a]
						var pb := body_v[b]
						if pa.distance_squared_to(pb) <= MAX_EDGE * MAX_EDGE:
							continue
						if Geometry3D.get_closest_point_to_segment(d.center, pa, pb).distance_squared_to(d.center) > r2:
							continue
						var key := mini(a, b) * 0x1000000 + maxi(a, b)
						if not mids.has(key):
							mids[key] = body_v.size()
							body_v.append((pa + pb) * 0.5)
							norms.append((norms[a] + norms[b]).normalized())
							if not uvs.is_empty():
								uvs.append((uvs[a] + uvs[b]) * 0.5)
							if not cols.is_empty():
								cols.append(cols[a].lerp(cols[b], 0.5))
							if not tans.is_empty():
								for k in range(3):
									tans.append((tans[a * 4 + k] + tans[b * 4 + k]) * 0.5)
								tans.append(tans[a * 4 + 3])
						m[e] = mids[key]
						any = true
					if not any:
						out.append_array(c)
						continue
					split = true
					_emit_split(out, c, m)
				idx = out
				if not split:
					break

		# 2. Keep roof/upper cabin glass intact so SUVs never turn into hollow X-ray cages; only knock out
		#    lower windshield/side-door glass directly at the crush core (y < 1.38m)!
		var glass := nm.contains("Glass")
		if glass:
			var kept := PackedInt32Array()
			for t in range(0, idx.size(), 3):
				var mid := (body_v[idx[t]] + body_v[idx[t + 1]] + body_v[idx[t + 2]]) / 3.0
				var ragged := 0.84 + 0.16 * sin(mid.x * 7.0 + mid.y * 9.0 + mid.z * 8.0 + d.phase)
				if mid.y > 1.38 or mid.distance_to(d.center) > reach * 0.58 * ragged:
					kept.append_array([idx[t], idx[t + 1], idx[t + 2]])
			idx = kept

		# 3. Push the sheet metal in.
		var moved := PackedByteArray()
		moved.resize(body_v.size())
		var n_moved := 0
		var rest := body_v.duplicate()
		for i in range(body_v.size()):
			if rest[i].distance_squared_to(d.center) >= r2:
				continue
			var w := falloff(rest[i], d)
			if w > 0.0005:
				body_v[i] = displace(rest[i], d, w)
				moved[i] = 1
				n_moved += 1
		if n_moved == 0 and not glass:
			return []

		# 4. New smooth normals for every moved vertex. Vertices that shared a position AND a normal (UV seams) are
		#    welded; factory hard edges keep separate normals.
		var acc := {}
		var key_of := {}
		for t in range(0, idx.size(), 3):
			var a := idx[t]
			var b := idx[t + 1]
			var c2 := idx[t + 2]
			if moved[a] + moved[b] + moved[c2] == 0:
				continue
			var fn := (body_v[c2] - body_v[a]).cross(body_v[b] - body_v[a])    # Godot winds front faces clockwise
			for i: int in [a, b, c2]:
				if moved[i] == 0:
					continue
				var k: Vector4i
				if key_of.has(i):
					k = key_of[i]
				else:
					var n := (norms[i] * 12.0).round()
					var q := (rest[i] * 2000.0).round()
					k = Vector4i(int(q.x), int(q.y), int(q.z), int(n.x + 13.0) + int(n.y + 13.0) * 32 + int(n.z + 13.0) * 1024)
					key_of[i] = k
				acc[k] = (acc.get(k, Vector3.ZERO) as Vector3) + fn
		# Where several of those meet in one point, blend the ones that are nearly parallel; only real creases stay hard.
		var meet := {}
		for k: Vector4i in acc:
			var at := Vector3i(k.x, k.y, k.z)
			if not meet.has(at):
				meet[at] = []
			(meet[at] as Array).append(k)
		var blended := {}
		for k: Vector4i in acc:
			var own := (acc[k] as Vector3).normalized()
			var sum := Vector3.ZERO
			for o: Vector4i in meet[Vector3i(k.x, k.y, k.z)]:
				if (acc[o] as Vector3).normalized().dot(own) > CREASE_COS:
					sum += acc[o]
			blended[k] = sum
		var to_mesh_n := xf.basis.transposed()
		for i: int in key_of:
			var n: Vector3 = to_mesh_n * (blended[key_of[i]] as Vector3)
			if n.length_squared() > 1e-14:
				n = n.normalized()
				if n.dot(norms[i]) > -0.2:            # a sliver must not turn the shading inside out
					norms[i] = n

		var res: Array = []
		res.resize(Mesh.ARRAY_MAX)
		var back: PackedVector3Array = xf.affine_inverse() * body_v
		for i in range(verts.size()):
			if moved[i] == 0:
				back[i] = verts[i]
		res[Mesh.ARRAY_VERTEX] = back
		res[Mesh.ARRAY_NORMAL] = norms
		if not uvs.is_empty():
			res[Mesh.ARRAY_TEX_UV] = uvs
		if not tans.is_empty():
			res[Mesh.ARRAY_TANGENT] = tans
		if not cols.is_empty():
			res[Mesh.ARRAY_COLOR] = cols
		res[Mesh.ARRAY_INDEX] = idx
		return res

	static func _emit_split(out: PackedInt32Array, c: Array, m: Array) -> void:
		## c = corners, m[e] = midpoint of edge e -> e+1 or -1. Winding is preserved.
		var n := int(m[0] >= 0) + int(m[1] >= 0) + int(m[2] >= 0)
		if n == 3:
			out.append_array([c[0], m[0], m[2], m[0], c[1], m[1], m[2], m[1], c[2], m[0], m[1], m[2]])
			return
		for e in range(3):
			var a: int = c[e]
			var b: int = c[(e + 1) % 3]
			var o: int = c[(e + 2) % 3]
			if n == 1 and m[e] >= 0:
				out.append_array([a, m[e], o, m[e], b, o])
				return
			if n == 2 and m[(e + 2) % 3] < 0:
				# edges a-b and b-o are split, o-a is not
				var ab: int = m[e]
				var bo: int = m[(e + 1) % 3]
				out.append_array([ab, b, bo, a, ab, bo, a, bo, o])
				return


## Cuts the door out of a wreck's (already crumpled) sheet metal along the door gaps and lines the hole. Worker thread,
## array work only. Side effects stay in `arrays`, `changed` & `door`.
class DoorCutJob:
	extends RefCounted
	const SKIP := ["Tire", "Wheel", "Caliper", "Interior", "Seat", "Headlight", "RoofRack"]
	const MAX_EDGE := 0.17
	const SKIN := 0.055                    # door thickness
	const INNER := Color(0.10, 0.10, 0.11)
	var arrays: Array = []                 # [part][surface] -> surface arrays
	var names: Array[PackedStringArray] = []
	var xforms: Array[Transform3D] = []
	var colors: Array = []                 # [part][surface] -> Color
	var changed := PackedByteArray()
	var side: float = 1.0
	var lo: Vector3
	var hi: Vector3
	var hinge: Vector3
	var cabin: Vector4                     # see DOORS
	var half_wid: float
	var line: bool = true                  # false when the crash kit's cabin is already in there
	var door: Array = []                   # finished surface arrays, origin on the hinge line
	var center: Vector3
	var hull := PackedVector3Array()
	# door shell under construction, body space
	var _v := PackedVector3Array()
	var _n := PackedVector3Array()
	var _c := PackedColorArray()
	var _i := PackedInt32Array()
	var _rim: Array = []                   # [a, b, outward] edges that lie on a cut

	func run() -> void:
		for p in range(arrays.size()):
			for s in range((arrays[p] as Array).size()):
				var skip := false
				for prefix: String in SKIP:
					skip = skip or names[p][s].begins_with(prefix)
				if skip:
					continue
				var out := _cut(arrays[p][s], xforms[p], colors[p][s])
				if not out.is_empty():
					arrays[p][s] = out
					changed[p] = 1
		if line:
			_line_opening()
		_finish_door()

	func _cut(src: Array, xf: Transform3D, col: Color) -> Array:
		var verts: PackedVector3Array = (src[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
		var body_v: PackedVector3Array = xf * verts
		var norms: PackedVector3Array = (src[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
		var uvs := PackedVector2Array()
		if src[Mesh.ARRAY_TEX_UV] != null:
			uvs = (src[Mesh.ARRAY_TEX_UV] as PackedVector2Array).duplicate()
		var tans := PackedFloat32Array()
		if src[Mesh.ARRAY_TANGENT] != null:
			tans = (src[Mesh.ARRAY_TANGENT] as PackedFloat32Array).duplicate()
		var cols := PackedColorArray()
		if src[Mesh.ARRAY_COLOR] != null:
			cols = (src[Mesh.ARRAY_COLOR] as PackedColorArray).duplicate()
		var idx := PackedInt32Array()
		if src[Mesh.ARRAY_INDEX] != null:
			idx = src[Mesh.ARRAY_INDEX]
		else:
			for i in range(verts.size()):
				idx.append(i)
		# A point is inside when axis value * sign <= limit for all five planes. The outer side is open.
		var planes := [[0, -side, -minf(absf(lo.x), absf(hi.x))], [2, -1.0, -lo.z], [2, 1.0, hi.z], [1, -1.0, -lo.y], [1, 1.0, hi.y]]
		var kept := PackedInt32Array()
		var cut := false
		for t in range(0, idx.size(), 3):
			var poly: Array = [idx[t], idx[t + 1], idx[t + 2]]
			var miss := false
			for pl: Array in planes:
				var beyond := 0
				for i: int in poly:
					beyond += int(body_v[i][pl[0]] * pl[1] > pl[2])
				miss = miss or beyond == 3
			if miss:
				kept.append_array(poly)
				continue
			# Slice plane by plane. Everything outside stays on the car.
			for pl: Array in planes:
				var inside: Array = []
				var outside: Array = []
				for k in range(poly.size()):
					var a: int = poly[k]
					var b: int = poly[(k + 1) % poly.size()]
					var da: float = body_v[a][pl[0]] * pl[1] - pl[2]
					var db: float = body_v[b][pl[0]] * pl[1] - pl[2]
					if da <= 0.0:
						inside.append(a)
					else:
						outside.append(a)
					if (da <= 0.0) == (db <= 0.0):
						continue
					var f := da / (da - db)
					var m := verts.size()
					verts.append(verts[a].lerp(verts[b], f))
					body_v.append(body_v[a].lerp(body_v[b], f))
					norms.append(norms[a].lerp(norms[b], f).normalized())
					if not uvs.is_empty():
						uvs.append(uvs[a].lerp(uvs[b], f))
					if not cols.is_empty():
						cols.append(cols[a].lerp(cols[b], f))
					if not tans.is_empty():
						for q in range(3):
							tans.append(lerpf(tans[a * 4 + q], tans[b * 4 + q], f))
						tans.append(tans[a * 4 + 3])
					inside.append(m)
					outside.append(m)
				for k in range(1, outside.size() - 1):
					kept.append_array([outside[0], outside[k], outside[k + 1]])
				poly = inside
				if poly.size() < 3:
					break
			if poly.size() < 3:
				continue
			cut = true
			var base := _v.size()
			for i: int in poly:
				_v.append(body_v[i])
				_n.append((xf.basis * norms[i]).normalized())
				_c.append(col)
			for k in range(1, poly.size() - 1):
				_i.append_array([base, base + k, base + k + 1])
			for k in range(poly.size()):
				var a := body_v[poly[k]]
				var b := body_v[poly[(k + 1) % poly.size()]]
				for pl: Array in planes.slice(1):
					if absf(a[pl[0]] * pl[1] - pl[2]) < 0.0005 and absf(b[pl[0]] * pl[1] - pl[2]) < 0.0005:
						var out := Vector3.ZERO
						out[pl[0]] = pl[1]
						_rim.append([a, b, out])
		if not cut:
			return []
		var res: Array = []
		res.resize(Mesh.ARRAY_MAX)
		res[Mesh.ARRAY_VERTEX] = verts
		res[Mesh.ARRAY_NORMAL] = norms
		if not uvs.is_empty():
			res[Mesh.ARRAY_TEX_UV] = uvs
		if not tans.is_empty():
			res[Mesh.ARRAY_TANGENT] = tans
		if not cols.is_empty():
			res[Mesh.ARRAY_COLOR] = cols
		res[Mesh.ARRAY_INDEX] = kept
		return res

	func _line_opening() -> void:
		## The cabin has no inner skin, so without this the hole would show the street through the far side. The box faces
		## inward and joins the dark interior surface, which costs no extra draw call. That material is double sided, so the box
		## has to stay inside the cabin: it follows the A-pillar & the leaning side glass and ends at the centreline, short of
		## the far side, which may be crushed in.
		for p in range(arrays.size()):
			for s in range((arrays[p] as Array).size()):
				if not names[p][s].begins_with("Interior"):
					continue
				var src: Array = (arrays[p][s] as Array).duplicate()
				var verts: PackedVector3Array = (src[Mesh.ARRAY_VERTEX] as PackedVector3Array).duplicate()
				var norms: PackedVector3Array = (src[Mesh.ARRAY_NORMAL] as PackedVector3Array).duplicate()
				var idx := PackedInt32Array()
				if src[Mesh.ARRAY_INDEX] != null:
					idx = (src[Mesh.ARRAY_INDEX] as PackedInt32Array).duplicate()
				else:
					for i in range(verts.size()):
						idx.append(i)
				var inv := xforms[p].affine_inverse()
				var near: Array[Vector3] = []
				for q: Vector2 in [Vector2(lo.z, lo.y), Vector2(lo.z, cabin.z), Vector2(lo.z, cabin.y), Vector2(cabin.x + 0.05, hi.y - 0.03),
						Vector2(hi.z, hi.y - 0.03), Vector2(hi.z, cabin.z), Vector2(hi.z, lo.y)]:
					var lean := clampf((q.y - cabin.z) / (hi.y - cabin.z), 0.0, 1.0)
					near.append(Vector3(side * (half_wid * lerpf(1.0, cabin.w, lean) - 0.07), q.y, q.x))
				var far_x := -side * half_wid * 0.06
				var mid := Vector3(near[0].x * 0.5, (lo.y + hi.y) * 0.5, (lo.z + hi.z) * 0.5)
				var box := Soup.new()
				for k in range(near.size()):
					var a := near[k]
					var b := near[(k + 1) % near.size()]
					var fa := Vector3(far_x, a.y, a.z)
					var fb := Vector3(far_x, b.y, b.z)
					box.quad(a, b, fb, fa, mid - (a + b) * 0.5, Color.WHITE)
					box.quad(Vector3(far_x, mid.y, mid.z), fa, fb, fb, Vector3(side, 0.0, 0.0), Color.WHITE)
				var base := verts.size()
				for i in range(box._v.size()):
					verts.append(inv * box._v[i])
					norms.append((inv.basis * box._n[i]).normalized())
					idx.append(base + i)
				src[Mesh.ARRAY_VERTEX] = verts
				src[Mesh.ARRAY_NORMAL] = norms
				src[Mesh.ARRAY_INDEX] = idx
				var extra := box._v.size()
				if src[Mesh.ARRAY_TEX_UV] != null:
					var uvs := (src[Mesh.ARRAY_TEX_UV] as PackedVector2Array).duplicate()
					uvs.resize(base + extra)
					src[Mesh.ARRAY_TEX_UV] = uvs
				if src[Mesh.ARRAY_TANGENT] != null:
					var tans := (src[Mesh.ARRAY_TANGENT] as PackedFloat32Array).duplicate()
					for i in range(extra):
						tans.append_array([1.0, 0.0, 0.0, 1.0])
					src[Mesh.ARRAY_TANGENT] = tans
				if src[Mesh.ARRAY_COLOR] != null:
					var cols := (src[Mesh.ARRAY_COLOR] as PackedColorArray).duplicate()
					for i in range(extra):
						cols.append(Color.WHITE)
					src[Mesh.ARRAY_COLOR] = cols
				for m in range(Mesh.ARRAY_TEX_UV2, Mesh.ARRAY_INDEX):
					src[m] = null            # second UVs, custom & skin channels would no longer match in length
				arrays[p][s] = src
				changed[p] = 1
				return

	func _twist(p: Vector3) -> Vector3:
		## Buckled panel: bowed along its length, with a deep bite where the spreader tips went in at the latch.
		var u := clampf((p.z - lo.z) / (hi.z - lo.z), 0.0, 1.0)
		var h := (p.y - lo.y) / (hi.y - lo.y)
		var bite := exp(-pow((h - 0.46) / 0.16, 2.0)) * u * u
		var wave := sin(h * 8.0 + u * 5.0) * 0.022 + sin(u * 9.0 - h * 4.0) * 0.016
		return Vector3(p.x + side * (bite * 0.11 + wave * u - 0.05 * sin(u * PI)), p.y - bite * 0.02, p.z - bite * 0.06)

	func _finish_door() -> void:
		if _v.is_empty():
			return
		# Split long edges so the panel can bend. The test looks at edge ends only, so neighbours agree.
		for _pass in range(3):
			var mids := {}
			var out := PackedInt32Array()
			for t in range(0, _i.size(), 3):
				var c := [_i[t], _i[t + 1], _i[t + 2]]
				var m := [-1, -1, -1]
				for e in range(3):
					var a: int = c[e]
					var b: int = c[(e + 1) % 3]
					if _v[a].distance_squared_to(_v[b]) <= MAX_EDGE * MAX_EDGE:
						continue
					var key := mini(a, b) * 0x1000000 + maxi(a, b)
					if not mids.has(key):
						mids[key] = _v.size()
						_v.append((_v[a] + _v[b]) * 0.5)
						_n.append((_n[a] + _n[b]).normalized())
						_c.append(_c[a])
					m[e] = mids[key]
				if m == [-1, -1, -1]:
					out.append_array(c)
				else:
					CrumpleJob._emit_split(out, c, m)
			_i = out
		var flat := _v.duplicate()
		for i in range(_v.size()):
			_v[i] = _twist(_v[i])
		# Fresh normals, welded where both position and factory normal matched.
		var acc := {}
		var keys: Array[Vector4i] = []
		for i in range(_v.size()):
			var q := (flat[i] * 1000.0).round()
			var n := (_n[i] * 6.0).round()
			keys.append(Vector4i(int(q.x), int(q.y), int(q.z), int(n.x + 7.0) + int(n.y + 7.0) * 16 + int(n.z + 7.0) * 256))
		for t in range(0, _i.size(), 3):
			var fn := (_v[_i[t + 2]] - _v[_i[t]]).cross(_v[_i[t + 1]] - _v[_i[t]])
			for k in range(3):
				acc[keys[_i[t + k]]] = (acc.get(keys[_i[t + k]], Vector3.ZERO) as Vector3) + fn
		for i in range(_v.size()):
			var n: Vector3 = acc.get(keys[i], Vector3.ZERO)
			if n.length_squared() > 1e-14:
				_n[i] = n.normalized()
		# Inner panel: the same shell moved inward and turned around, then the rim that closes the gap.
		var count := _v.size()
		var tris := _i.size()
		var inward := Vector3(-side * SKIN, 0.0, 0.0)
		for i in range(count):
			_v.append(_v[i] + inward)
			_n.append(-_n[i])
			_c.append(INNER)
		for t in range(0, tris, 3):
			_i.append_array([_i[t] + count, _i[t + 2] + count, _i[t + 1] + count])
		var rim := Soup.new()
		for e: Array in _rim:
			var a := _twist(e[0])
			var b := _twist(e[1])
			rim.quad(a, b, b + inward, a + inward, e[2], INNER)
		var base := _v.size()
		_v.append_array(rim._v)
		_n.append_array(rim._n)
		_c.append_array(rim._c)
		for i in range(rim._v.size()):
			_i.append(base + i)
		var box := AABB(_v[0] - hinge, Vector3.ZERO)
		for i in range(_v.size()):
			_v[i] -= hinge
			box = box.expand(_v[i])
		center = box.get_center()
		for x in range(-1, 2):
			for y in range(-1, 2):
				for z in range(-1, 2):
					var dir := Vector3(x, y, z)
					var far := _v[0]
					for q in _v:
						if q.dot(dir) > far.dot(dir):
							far = q
					hull.append(far - center)
		door.resize(Mesh.ARRAY_MAX)
		door[Mesh.ARRAY_VERTEX] = _v
		door[Mesh.ARRAY_NORMAL] = _n
		door[Mesh.ARRAY_COLOR] = _c
		door[Mesh.ARRAY_INDEX] = _i


var world_data: WorldData
var traffic: TrafficManager
var engine9: Engine9Controller

var records: Array[CrashRecord] = []
## Optional Callable(info: Dictionary) receiving Engine 9 collision shock impulses for heave/pitch/roll suspension.
var engine9_impulse_callback: Callable = Callable()
## Most recent heavy-apparatus collision shock impulse dictionary emitted for Engine 9.
var last_engine9_impulse: Dictionary = {}

var _clock: float = 0.0
var _tick: int = 0
var _rng := RandomNumberGenerator.new()
var _surface_cache: Dictionary = {}     # Mesh -> {arrays, names}
var _skid_mat: StandardMaterial3D
var _glass_mesh: BoxMesh
var _trim_mesh: PrismMesh
var _spark_mesh: QuadMesh
var _puff_mesh: QuadMesh
var _smoke_mesh: QuadMesh
var _sounds: Dictionary = {}
var _sound_task: int = -1
var _voices: Array[AudioStreamPlayer3D] = []
var _voice_until := PackedFloat64Array()
var _hiss: AudioStreamPlayer3D
var _hiss_pos: int = 0
var _door_mat: StandardMaterial3D
var _sparks: SparkPool
var _scrape: SparkPool                       # metal on metal & bare rotors on asphalt

var _kit: Dictionary = {}                    # part name -> Mesh
var _kit_paint: StandardMaterial3D
var _clear_mat: StandardMaterial3D
var _liner_mat: StandardMaterial3D
var _core_mat: StandardMaterial3D
var _puddles: Dictionary = {}                # "Puddle_Oil" / "Puddle_Coolant" -> PlaneMesh
var _rotor_mesh: CylinderMesh
var _flame_mesh: QuadMesh
var _loose_phys: PhysicsMaterial
var _loose: Array[LoosePart] = []
var _parked_damage: Dictionary = {}          # place -> damage of a parked car
var _parked_cool: float = 0.0
var _burns: Dictionary = {}                  # instance id of the vehicle body -> BurnState
var _burn_clock: float = 0.0
var _heat_calls: Dictionary = {}             # place of a fire -> {acc, count}: one evaluation per BURN_TICK
var _parked_hosts: Dictionary = {}           # node with static vehicle bodies below it -> Array of parked car nodes
var _parked_scans: Dictionary = {}           # place -> time of the last search for such nodes

var _destructible_mgr: Node
var _living_npcs: Node
var _scenery: Node                           # WorldDestructionAndFire, which owns the power poles
var _light_parts: Array[ArrayMesh] = []       # streetlight: shaft with its arm & lamp, concrete pedestal
var _scars: Array[WallScar] = []
var _custom_serial: int = 0
var _e9_wall_cool: float = 0.0
var _e9_last_vel: Vector3 = Vector3.ZERO
var _e9_last_pos: Vector3 = Vector3.INF
var _rubble_meshes: Array[Mesh] = []
var _frame_mat: StandardMaterial3D
var _void_mat: StandardMaterial3D
var _crack_tex: Array[ImageTexture] = []     # 0 = cracks with a dark core, 1 = cracks around an open hole


func setup(wd: WorldData, traffic_ref: TrafficManager, engine9_ref: Engine9Controller, dm: Node = null) -> void:
	if dm != null:
		set_destructible_manager(dm)
	world_data = wd
	traffic = traffic_ref
	engine9 = engine9_ref
	if traffic != null:
		traffic.crash_physics = self
	if engine9 != null:
		engine9.crash_physics = self
		if not engine9.apparatus_ignited.is_connected(_on_engine9_ignited):
			engine9.apparatus_ignited.connect(_on_engine9_ignited)
			engine9.apparatus_extinguished.connect(func(p: Vector3) -> void: vehicle_fire_extinguished.emit(p))
	_rng.seed = 90909
	_build_shared_resources()
	_load_kit()
	_build_voices()
	if _sounds.is_empty() and _sound_task < 0:
		_sound_task = WorkerThreadPool.add_task(_bake_sounds)


func _exit_tree() -> void:
	_wait_for_sounds()
	for rec in records:
		if rec.task >= 0:
			WorkerThreadPool.wait_for_task_completion(rec.task)
			rec.task = -1
		_join_door_task(rec)


# --- Public API -------------------------------------------------------------------------------------------------

func set_destructible_manager(dm: Node) -> void:
	## Any node with punch_vehicle_breach(). Can be set, replaced or cleared (null) at any time.
	_destructible_mgr = dm


func set_engine9_impulse_callback(cb: Callable) -> void:
	## Registers an optional callback(info: Dictionary) so Engine9Controller can feed collision shock vectors
	## (heave_mps, pitch_rad_s, roll_rad_s, delta_v, yaw_impulse) directly into its suspension heave/pitch/roll.
	engine9_impulse_callback = cb


func get_last_engine9_impulse() -> Dictionary:
	## Returns the latest heavy-apparatus collision shock payload computed for Engine 9.
	return last_engine9_impulse.duplicate()


static func compute_suspension_jolt(delta_v_world: Vector3, basis: Basis, contact_offset_world: Vector3, severity: float, prop_heave: float = 0.0) -> Vector3:
	## Converts a world-space collision delta-v & contact offset into chassis-frame suspension shock:
	## Vector3(heave_mps, pitch_rad_s, roll_rad_s). Positive pitch = nose up, negative = nose dive;
	## positive roll = lean left/away from right-side impact.
	var along := delta_v_world.dot(-basis.z)
	var side := delta_v_world.dot(basis.x)
	var local_off := basis.inverse() * contact_offset_world
	var corner_bias := clampf(local_off.x / maxf(Engine9Controller.HULL_HALF_WID, 0.5), -1.0, 1.0)
	var heave := clampf(absf(along) * 0.14 + absf(side) * 0.08 + severity * 0.42 + prop_heave, -2.2, 2.2)
	var pitch := clampf(along * 0.18 + (signf(along) if absf(along) > 0.01 else -1.0) * severity * 0.14, -0.85, 0.85)
	var roll := clampf(side * 0.22 - corner_bias * (absf(along) * 0.08 + severity * 0.12), -0.75, 0.75)
	return Vector3(heave, pitch, roll)


func _dispatch_engine9_impulse(delta_v: Vector3, yaw_impulse: float, contact_pos: Vector3, severity: float,
		source: String, target_mass_kg: float, prop_heave: float = 0.0, extra_jolt: Vector3 = Vector3.ZERO) -> Dictionary:
	var has_e9 := engine9 != null and is_instance_valid(engine9) and engine9.is_inside_tree()
	var basis := engine9.global_transform.basis if has_e9 else Basis.IDENTITY
	var offset := (contact_pos - engine9.global_position) if has_e9 else Vector3.ZERO
	var jolt := compute_suspension_jolt(delta_v, basis, offset, severity, prop_heave) + extra_jolt
	jolt = Vector3(clampf(jolt.x, -2.2, 2.2), clampf(jolt.y, -0.85, 0.85), clampf(jolt.z, -0.75, 0.75))
	var payload := {
		"delta_v": delta_v,
		"yaw_impulse": yaw_impulse,
		"suspension_jolt": jolt,
		"heave_mps": jolt.x,
		"pitch_rad_s": jolt.y,
		"roll_rad_s": jolt.z,
		"severity": clampf(severity, 0.0, 1.0),
		"source": source,
		"pos": contact_pos,
		"target_mass_kg": target_mass_kg,
	}
	last_engine9_impulse = payload
	engine9_suspension_impulse.emit(payload)
	if engine9_impulse_callback.is_valid():
		engine9_impulse_callback.call(payload)
	return payload


static func solve_brittle_shear(kind: String, speed_mps: float, vehicle_mass_kg: float) -> Dictionary:
	## Energy + momentum conservation solver for brittle shear fracture of roadside structures
	## (timber PGE power poles, breakaway steel streetlights, cast-iron hydrants, STOP signs, fences & trees).
	## Returns {broken, kind, kept, post_speed_mps, delta_v_mps, fracture_energy_j, effective_mass_kg, suspension_jolt}.
	var out := {
		"broken": false, "kind": kind, "kept": 1.0,
		"post_speed_mps": speed_mps, "delta_v_mps": 0.0,
		"fracture_energy_j": 0.0, "effective_mass_kg": 0.0,
		"suspension_jolt": Vector3.ZERO,
	}
	if speed_mps <= 0.05 or vehicle_mass_kg <= 10.0 or not BRITTLE_SHEAR_SPECS.has(kind):
		return out
	var spec: Dictionary = BRITTLE_SHEAR_SPECS[kind]
	var heavy := vehicle_mass_kg >= HEAVY_KG
	var min_mps := float(spec["min_heavy_mps"] if heavy else spec["min_light_mps"])
	if speed_mps < min_mps:
		return out
	var e_frac := float(spec["fracture_j"])
	var m_eff := float(spec["eff_mass_kg"])
	var min_kept := float(spec["min_kept_heavy"] if heavy else spec["min_kept_light"])
	# 1. Brittle shear work deducts kinetic energy: v_frac^2 = max(0, v0^2 - 2 * E_frac / m_v).
	var v_sq_after := maxf(0.0, speed_mps * speed_mps - (2.0 * e_frac) / vehicle_mass_kg)
	var v_frac := sqrt(v_sq_after)
	# 2. Inelastic momentum transfer accelerates the severed mass m_eff: v1 = v_frac * m_v / (m_v + m_eff).
	var v_post := v_frac * (vehicle_mass_kg / (vehicle_mass_kg + m_eff))
	var kept := clampf(v_post / speed_mps, min_kept, 0.998)
	v_post = speed_mps * kept
	var dv := speed_mps - v_post
	var shock := clampf(dv / 3.5, 0.08, 1.0)
	out["broken"] = true
	out["kept"] = kept
	out["post_speed_mps"] = v_post
	out["delta_v_mps"] = dv
	out["fracture_energy_j"] = e_frac
	out["effective_mass_kg"] = m_eff
	out["suspension_jolt"] = Vector3(
		float(spec["heave"]) * shock,
		-float(spec["pitch"]) * shock,
		float(spec["roll"]) * shock
	)
	return out


func report_engine9_impact(body: Object, point: Vector3, normal: Vector3, e9_velocity: Vector3) -> bool:
	## Called by Engine9Controller for each contact. normal points from Engine 9 into the vehicle. Returns true when
	## the momentum exchange was applied, false when this is an ordinary bump or an immovable obstacle.
	if traffic == null or engine9 == null:
		return false
	var v := traffic.find_vehicle(body)
	return v != null and _engine9_contact(v, point, normal, e9_velocity)


func break_street_prop(foot: Vector3, vel: Vector3, mass_kg: float) -> Dictionary:
	## For a hull that has run into the collider standing at `foot`: takes the tree, pole, streetlight, hydrant, fence or sign
	## down if `vel` exceeds its brittle shear threshold. Uses solve_brittle_shear() for accurate post-shear momentum deduction
	## and chassis suspension jolt. Returns {broken, kind, kept, delta_v_mps, post_speed_mps, impulse, suspension_jolt, yaw_impulse}.
	var out := {
		"broken": false, "kind": "", "kept": 1.0,
		"delta_v_mps": 0.0, "post_speed_mps": _flat(vel).length(),
		"impulse": Vector3.ZERO, "suspension_jolt": Vector3.ZERO, "yaw_impulse": 0.0,
	}
	var flat := _flat(vel)
	var speed := flat.length()
	var fx := _find_scenery()
	if fx == null or speed < 0.1 or not fx.has_method("_props_near"):
		return out
	var found: Variant = null
	var best := 0.55
	for id: int in fx.call("_props_near", foot, 1.1):
		var t: Variant = fx.call("_prop_target", id)
		var at: Vector3 = t.xf.origin
		var d := Vector2(at.x - foot.x, at.z - foot.z).length()
		if STREET_BREAK_MPS.has(t.kind) and d < best and absf(at.y - foot.y) < 3.0:
			best = d
			found = t
	if found == null:
		return out
	var kind: String = found.kind
	out["kind"] = kind
	if found.smashed:
		out["broken"] = true
		return out
	# Calibrate Engine 9's live wet apparatus weight (19.5 US tons = 17,700 kg) when called from Engine9Controller.
	var is_e9 := engine9 != null and is_instance_valid(engine9) and engine9.is_inside_tree() and mass_kg >= HEAVY_KG \
		and _flat(engine9.global_position - foot).length() < Engine9Controller.HULL_HALF_LEN + 2.5
	var eff_mass := ENGINE9_LIVE_MASS_KG if is_e9 else mass_kg
	var shear := solve_brittle_shear(kind, speed, eff_mass)
	if not bool(shear["broken"]):
		return out
	if kind == "pole":
		var pole_ok := bool(fx.call("strike_power_pole_near", foot + Vector3.UP * 0.9, vel, eff_mass))
		if not pole_ok:
			return out
	else:
		var dir := flat / speed
		fx.call("_impact", found.mat, found.color, foot + Vector3.UP * 0.9, dir)
		fx.call("_smash", found, dir, true, speed)
		if kind == "streetlight":
			_topple_streetlight(fx, found, dir, speed)
	var kept := float(shear["kept"])
	var dv_mag := float(shear["delta_v_mps"])
	var travel_dir := flat / speed
	var delta_v_vec := -travel_dir * dv_mag
	var yaw_imp := 0.0
	var jolt := shear["suspension_jolt"] as Vector3
	if is_e9:
		var b := engine9.global_transform.basis
		var local_hit := engine9.global_transform.affine_inverse() * foot
		var side_arm := clampf(local_hit.x / maxf(Engine9Controller.HULL_HALF_WID, 0.5), -1.0, 1.0)
		var severity := clampf(dv_mag / 3.5, 0.12, 1.0)
		# Off-center pole/hydrant shear kicks chassis roll & a brief steering yaw twitch without double-deducting forward speed
		# (Engine9Controller applies speed_mps *= kept itself right after break_street_prop returns).
		yaw_imp = clampf(-side_arm * dv_mag * 0.09, -0.35, 0.35)
		var lateral_rock := b.x * (-side_arm * minf(dv_mag * 0.16, 0.65))
		if absf(side_arm) > 0.08 or dv_mag >= 1.2:
			engine9.apply_crash_impulse(lateral_rock, yaw_imp, severity * 0.65)
		var payload := _dispatch_engine9_impulse(delta_v_vec, yaw_imp, foot + Vector3.UP * 0.9, severity,
			"street_" + kind, float(shear["effective_mass_kg"]), jolt.x, Vector3(0.0, jolt.y * 0.35, -side_arm * jolt.z))
		jolt = payload["suspension_jolt"]
	out["broken"] = true
	out["kept"] = kept
	out["delta_v_mps"] = dv_mag
	out["post_speed_mps"] = float(shear["post_speed_mps"])
	out["impulse"] = delta_v_vec
	out["suspension_jolt"] = jolt
	out["yaw_impulse"] = yaw_imp
	return out


func _topple_streetlight(fx: Node, t: Variant, dir: Vector3, speed: float) -> void:
	## The steel shaft goes over along `dir`; its concrete pedestal stays. Both belong to WorldDestructionAndFire, which clears them.
	var draws: Array = t.draws
	if draws.is_empty():
		return
	var whole := (draws[0][0] as MultiMesh).mesh
	if whole == null:
		return
	if _light_parts.is_empty():
		for concrete: bool in [false, true]:
			var part := ArrayMesh.new()
			for i in range(whole.get_surface_count()):
				var m := whole.surface_get_material(i)
				if concrete == (m != null and m.resource_name == "PBOT_ConcretePedestal"):
					part.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, whole.surface_get_arrays(i))
					part.surface_set_material(part.get_surface_count() - 1, m)
			_light_parts.append(part)
	var at: Transform3D = t.xf
	var mid := Vector3.UP * whole.get_aabb().end.y * 0.5
	var base := MeshInstance3D.new()
	base.mesh = _light_parts[1]
	var stub := StaticBody3D.new()          # on no layer: too low to stop anyone
	stub.name = "StreetlightBase_%d" % int(t.prop_id)
	stub.collision_layer = 0
	stub.collision_mask = 0
	stub.transform = at
	stub.add_child(base)
	fx.add_child(stub)
	fx.get("_stumps").append(stub)
	var shaft := MeshInstance3D.new()
	shaft.mesh = _light_parts[0]
	shaft.position = -mid
	var visual := Node3D.new()
	visual.add_child(shaft)
	var hull := CapsuleShape3D.new()
	hull.radius = 0.11
	hull.height = mid.y * 2.0 - 0.5
	var body := fx.call("_loosen", "ShearedStreetlight_%d" % int(t.prop_id), "DOWNED STREETLIGHT", visual, hull, Transform3D.IDENTITY,
		at * Transform3D(Basis.IDENTITY, mid + Vector3.UP * 0.05), STREETLIGHT_KG) as RigidBody3D
	body.angular_damp = 0.15
	body.angular_velocity = Vector3.UP.cross(dir) * clampf(0.6 + speed * 0.05, 0.6, 1.8) + Vector3.UP * _rng.randf_range(-0.3, 0.3)
	body.linear_velocity = dir * clampf(speed * 0.35, 0.0, 8.0) + Vector3.UP * minf(speed * 0.06, 1.1)


func _find_scenery() -> Node:
	if not is_instance_valid(_scenery):
		_scenery = null
		if get_parent() != null:
			for s in get_parent().get_children():
				if s.has_method("strike_power_pole_near"):
					_scenery = s
					break
	return _scenery


static func hull_mass(shape: CollisionShape3D) -> float:
	## Kerb mass of a vehicle known only by its collision box: 120 kg/m3 for cars, up to 190 for loaded trucks.
	var box := shape.shape as BoxShape3D if shape != null else null
	if box == null:
		return PARKED_KG
	var volume := box.size.x * box.size.y * box.size.z
	return clampf(volume * lerpf(120.0, 190.0, smoothstep(20.0, 40.0, volume)), 1200.0, 20000.0)


func spawn_mvc_scene(idx: int = -1) -> Dictionary:
	## Stage a two-vehicle wreck. idx 0..5 picks the intersection, -1 a random free one. If Engine 9 is standing on the
	## chosen spot the next free site is used. Returns {pos, address, desc, index} or {} when no models are loaded.
	if traffic == null or world_data == null:
		return {}
	var n := MVC_SITES.size()
	var pick := posmod(idx, n) if idx >= 0 else _rng.randi_range(0, n - 1)
	for k in range(n):
		var c := (pick + k) % n
		var sp: Vector2 = MVC_SITES[c]["pos"]
		var blocked := engine9 != null and sp.distance_to(Vector2(engine9.global_position.x, engine9.global_position.z)) < 14.0
		if not blocked and (idx >= 0 or not _site_active(c)):
			pick = c
			break
	_clear_site(pick)
	return _stage_scene(pick)


func spawn_car_into_building_scene(at_pos: Vector3 = Vector3.INF, address: String = "") -> Dictionary:
	## Stage a vehicle nose-first in a facade. Without at_pos: the curated site matching `address`, else a random free one.
	## With at_pos: the nearest outside wall within 22 m, or {} when there is none. Returns {pos, wall_pos, wall_normal,
	## address, vehicle, breached, desc, index}, or {} when no models are loaded.
	if traffic == null or world_data == null:
		return {}
	if at_pos.is_finite():
		var face := _find_building_face(at_pos)
		if face.is_empty():
			return {}
		var custom: Array[CrashRecord] = []
		for rec in records.duplicate():
			if rec.site < BLDG_SITE:
				continue
			if _flat(rec.v.body.global_position - (face["wall"] as Vector3)).length() < 9.0:
				_end_crash(rec)          # same wall: stage it afresh
			elif rec.site >= BLDG_SITE + CAR_INTO_BLDG_SITES.size():
				custom.append(rec)
		if custom.size() >= MAX_CUSTOM_SCENES:
			_end_crash(custom[0])
		_custom_serial += 1
		var wall: Vector3 = face["wall"]
		var label := address if not address.is_empty() else world_data.find_nearest_street(wall.x, wall.z)
		var models := ["subaru_outback", "rivian_suv", "delivery_van"]
		return _stage_building_scene(BLDG_SITE + CAR_INTO_BLDG_SITES.size() + _custom_serial, wall, face["normal"], label,
			"Vehicle into building, possible entrapment & structural damage", models[_rng.randi_range(0, 2)], _rng.randf_range(0.14, 0.32))

	var n := CAR_INTO_BLDG_SITES.size()
	var wanted := _match_building_site(address)
	var pick := wanted if wanted >= 0 else _rng.randi_range(0, n - 1)
	for k in range(n):
		var c := (pick + k) % n
		var w2: Vector2 = CAR_INTO_BLDG_SITES[c]["wall"]
		var n2: Vector2 = CAR_INTO_BLDG_SITES[c]["normal"]
		var stand := w2 + n2 * 2.5
		var blocked := engine9 != null and stand.distance_to(Vector2(engine9.global_position.x, engine9.global_position.z)) < 9.0
		if not blocked and (c == wanted or not _site_active(BLDG_SITE + c)):
			pick = c
			break
	_clear_site(BLDG_SITE + pick)
	var s: Dictionary = CAR_INTO_BLDG_SITES[pick]
	var w: Vector2 = s["wall"]
	var nn: Vector2 = s["normal"]
	return _stage_building_scene(BLDG_SITE + pick, Vector3(w.x, 0.0, w.y), Vector3(nn.x, 0.0, nn.y),
		address if pick == wanted else str(s["address"]), s["desc"], s["model"], s["skew"])


func stage_bus_crash_scenario(at_pos: Vector3, striker_glb: String = CYBERTRUCK_GLB) -> Dictionary:
	## Drives a vehicle into the street side of a TriMet bus at 14 m/s, at at_pos. The crash itself is solved live, so both
	## keep sliding & crumpling for a moment; the passengers are hurt at once. One such scene exists at a time. Returns {pos,
	## address, desc, index, closing_mps, delta_v_bus_mps, striker, striker_mass_kg, striker_stand_in, striker_body, bus_body,
	## striker_damage, bus_damage, casualties}, or {} when no models are loaded.
	const SPEED := 14.0
	if traffic == null or world_data == null or not at_pos.is_finite():
		return {}
	var crowd := _find_living_npcs()
	for rec in records:
		if rec.site == BUS_SITE and crowd != null and crowd.has_method("clear_bus_casualties"):
			crowd.call("clear_bus_casualties", rec.v.body)
	_clear_site(BUS_SITE)
	var key := model_key(striker_glb)
	var bus := traffic.create_wreck([str(traffic._bus_spec[0]) if not traffic._bus_spec.is_empty() else ""])
	if bus != null and not _is_bus(bus):
		bus.body.queue_free()
		bus = null
	var truck := _create_striker(striker_glb) if bus != null else null
	if truck == null:
		if bus != null:
			bus.body.queue_free()
		push_warning("VehicleCrashPhysics: no bus or striker model is loaded, bus crash not staged")
		return {}
	# The bus runs along the nearest lane, its doors toward the curb.
	var center := _flat(at_pos)
	var fwd := Vector3.FORWARD
	var near := 30.0
	for lane: Array in _lanes_around(center, 30.0):
		var gap := _flat((lane[0] as Vector3) - center).length()
		if gap < near:
			near = gap
			fwd = lane[1]
	if engine9 != null:
		# Never on top of the rig: slide the scene along the street instead.
		var rel := _flat(engine9.global_position) - center
		if rel.length() < 16.0:
			center += fwd * (rel.dot(fwd) - 20.0 if rel.dot(fwd) >= 0.0 else rel.dot(fwd) + 20.0)
	for v in traffic.vehicles:
		if not v.crashed and _flat(v.body.position - center).length() < 16.0:
			traffic.recover_vehicle(v, center)
	var right := fwd.cross(Vector3.UP)
	var rb := _begin_crash(bus)
	var ra := _begin_crash(truck)
	rb.yaw = atan2(-fwd.x, -fwd.z)
	ra.yaw = atan2(-right.x, -right.z)
	rb.vel = Vector3.ZERO
	ra.vel = right * SPEED
	_rest_pose(rb, center)
	var touch := center + fwd * 0.8 - right * bus.half_wid
	_rest_pose(ra, touch - right * (truck.half_len - 0.04))
	_paint_slide(ra, touch - right * (truck.half_len + 9.0), ra.yaw, touch - right * truck.half_len, ra.yaw)
	for rec: CrashRecord in [ra, rb]:
		rec.site = BUS_SITE
	var ground := _ground_y(rb, touch.x, touch.z)
	var at := Vector3(touch.x, ground + 0.75, touch.z)
	var address := world_data.find_nearest_street(center.x, center.z)
	var casualties := {}
	var hook := func(info: Dictionary) -> void: casualties.merge(info["casualties"])
	bus_crash_trauma.connect(hook)
	_vehicle_contact(truck, bus, at, right, MIN_CRASH_SPEED)
	bus_crash_trauma.disconnect(hook)
	if bus.rig != null:                 # a wreck opens its doors by itself, but only traffic's own buses are stepped
		bus.rig.open = 1.0
		traffic._pose_doors(bus)
	var label := _striker_label(truck)
	var info := {
		"pos": Vector3(center.x, ground, center.z), "address": address, "index": BUS_SITE,
		"desc": "%s into TriMet bus, multiple casualties" % label, "closing_mps": SPEED,
		"delta_v_bus_mps": rb.hardest_delta_v, "striker": label, "striker_mass_kg": truck.mass,
		"striker_stand_in": model_key(truck.model_path) != key, "striker_body": truck.body, "bus_body": bus.body,
		"striker_damage": _damage_info(ra), "bus_damage": _damage_info(rb), "casualties": casualties,
	}
	mvc_scene_spawned.emit(info)
	return info


func get_nearest_trapped_door(world_pos: Vector3, max_dist: float = 4.2) -> Dictionary:
	## Nearest jammed door of a staged wreck, or an already opened one when no jammed door is in range. Returns {found,
	## door_pos, vehicle_id, address, progress, opened}, plus normal (out of the car), aft (toward its tail) & ground_y.
	## vehicle_id is the instance id of the wreck's body. Distance is horizontal, so feet & eye positions both work.
	var rec := _door_record(world_pos, max_dist)
	if rec == null:
		return {"found": false, "door_pos": Vector3.ZERO, "vehicle_id": 0, "address": "", "progress": 0.0, "opened": false}
	return _door_info(rec)


func set_trapped_vehicle_stabilized(vehicle_id: int, stabilized: bool = true) -> bool:
	## Marks a staged wreck as stabilized (4-point step-chocks wedged under sills), damping suspension rock under the spreader.
	for rec in records:
		if rec.door != null and rec.v != null and is_instance_valid(rec.v.body) and rec.v.body.get_instance_id() == vehicle_id:
			rec.door.stabilized = stabilized
			if stabilized:
				_set_rattle(rec, 0.0)
			return true
	return false


func set_trapped_vehicle_battery_disconnected(vehicle_id: int, disconnected: bool = true) -> bool:
	## Marks a staged wreck's 12V battery / HV service loop as isolated prior to pillar & dash extrication cuts.
	for rec in records:
		if rec.door != null and rec.v != null and is_instance_valid(rec.v.body) and rec.v.body.get_instance_id() == vehicle_id:
			rec.door.battery_disconnected = disconnected
			return true
	return false


func apply_hydraulic_spread(world_pos: Vector3, delta: float) -> Dictionary:
	## Call every frame while the spreader is working within reach of a jammed door. Returns {active, progress, completed,
	## door_pos, vehicle_id, address, stabilized, battery_disconnected}. completed is true only on the call that takes the door off.
	var rec := _door_record(world_pos, 4.2)
	if rec == null or rec.door.opened:
		return {"active": false, "progress": 1.0 if rec != null else 0.0, "completed": false,
			"door_pos": Vector3.ZERO, "vehicle_id": 0, "address": "",
			"stabilized": false, "battery_disconnected": false}
	var d := rec.door
	var prev_prog := d.progress
	# An unstabilized wreck rocks away from the Holmatro tips, costing ~18% hydraulic bite efficiency.
	var stab_mult := 1.0 if d.stabilized else 0.82
	d.progress = minf(d.progress + maxf(delta, 0.0) * stab_mult / EXTRICATION_TIME, 1.0)
	d.idle = 0.0
	if d.job == null:
		_start_door_cut(rec)
	var info := _door_info(rec)
	var at := rec.v.body.global_transform * Vector3(d.mouth().x, d.mouth().y, d.hi.z)
	# Laminated windshield glass cutting during initial glass-management phase (0% -> 14%).
	if prev_prog < 0.14 and d.progress >= 0.14 and not d.windshield_cut:
		d.windshield_cut = true
		if rec.dmg.kit:
			_blow_windshield(rec, false)
		_play("glass", at, -5.0, _rng.randf_range(0.95, 1.15), 0.7)
	# Crisp boron-steel pop spark bursts at A/B-pillar relief (28%), door Nader-pin pop (50%), C-pillar/roof flap (72%) & dash roll (92%).
	var milestone := (prev_prog < 0.28 and d.progress >= 0.28) or (prev_prog < 0.50 and d.progress >= 0.50) \
		or (prev_prog < 0.72 and d.progress >= 0.72) or (prev_prog < 0.92 and d.progress >= 0.92)
	var spark_amt := delta * lerpf(70.0, 145.0, d.progress) + (32.0 if milestone else 0.0)
	if _sparks != null:
		_sparks.spray(at, info["normal"], spark_amt, info["ground_y"], _rng)
	if milestone:
		_play("crunch", at, -5.5, _rng.randf_range(1.05, 1.28), 0.35)
	elif _clock >= d.next_creak:
		d.next_creak = _clock + _rng.randf_range(0.45, 0.75)
		_play("crunch", at, lerpf(-15.0, -8.0, d.progress), _rng.randf_range(0.45, 0.62), 0.4)
	if d.progress >= 1.0:
		_pop_door(rec)
	return {"active": true, "progress": d.progress, "completed": d.opened,
		"door_pos": info["door_pos"], "vehicle_id": info["vehicle_id"], "address": d.address,
		"stabilized": d.stabilized, "battery_disconnected": d.battery_disconnected}


func clear_mvc_scenes() -> void:
	## Remove every staged scene (MVC & car into building) with its breach. Live crashes stay.
	for rec in records.duplicate():
		if rec.site >= 0:
			_end_crash(rec)


func reset_all_crashes() -> void:
	## Repair every vehicle, clear every wreck, skid mark & plume, and put AI vehicles back on their routes.
	for rec in records.duplicate():
		_end_crash(rec)
	for scar in _scars.duplicate():
		_free_scar(scar)
	for lp in _loose.duplicate():
		_free_loose(lp)
	_parked_damage.clear()
	_parked_cool = 0.0
	if _scrape != null:
		_scrape.clear()
	_e9_wall_cool = 0.0
	_e9_last_vel = Vector3.ZERO
	last_engine9_impulse = {}
	for bs: BurnState in _burns.values():
		_end_burn(bs)
	_burns.clear()
	_heat_calls.clear()
	_parked_scans.clear()
	_parked_hosts.clear()
	if engine9 != null:
		engine9.repair_apparatus()


func get_active_crash_count() -> int:
	return records.size()


func get_active_wreck_bounds() -> Array[Dictionary]:
	## Exposes world-space {pos, radius} bounds for all active MVC, Car-Into-Building, and live wrecks
	## so arriving Code-3 fleet units and AI crewmates never clip into crumpled fenders!
	var out: Array[Dictionary] = []
	for rec in records:
		if rec == null or rec.v == null or not is_instance_valid(rec.v.body):
			continue
		var body := rec.v.body
		var pos := body.global_position if body.is_inside_tree() else body.position
		var radius := sqrt(rec.v.half_len * rec.v.half_len + rec.v.half_wid * rec.v.half_wid) + 0.35
		out.append({
			"pos": pos,
			"radius": radius,
			"site": rec.site,
			"staged": rec.site >= 0,
			"half_len": rec.v.half_len,
			"half_wid": rec.v.half_wid,
			"yaw": rec.yaw,
		})
	return out


# --- Impact solver ----------------------------------------------------------------------------------------------

static func solve_impact(ma: float, ia: float, ra: Vector3, va: Vector3, wa: float,
		inv_mb: float, inv_ib: float, rb: Vector3, vb: Vector3, wb: float, n: Vector3, e: float, mu: float) -> Dictionary:
	## Planar impulse between A and B at a shared contact. n: unit, A -> B. inv_mb = inv_ib = 0 makes B immovable.
	var rel := (va + Vector3.UP.cross(ra) * wa) - (vb + Vector3.UP.cross(rb) * wb)
	rel.y = 0.0
	var closing := rel.dot(n)
	if closing <= 0.0:
		return {}
	var ca := ra.cross(n).y
	var cb := rb.cross(n).y
	var jn := (1.0 + e) * closing / (1.0 / ma + inv_mb + ca * ca / ia + cb * cb * inv_ib)
	var imp := n * jn
	var slip := rel - n * closing
	if slip.length() > 0.01:
		var t := slip.normalized()
		var ta := ra.cross(t).y
		var tb := rb.cross(t).y
		imp += t * minf(mu * jn, slip.length() / (1.0 / ma + inv_mb + ta * ta / ia + tb * tb * inv_ib))
	return {
		"closing": closing,
		"impulse": imp,
		"normal_impulse": jn,
		"e": e,
		"dva": -imp / ma, "dwa": -ra.cross(imp).y / ia,
		"dvb": imp * inv_mb, "dwb": rb.cross(imp).y * inv_ib,
	}


static func collision_restitution(closing: float, m_a: float, m_b: float, hard: bool = true) -> float:
	## Plastic automotive crumple restitution (SAE J211): ~0.14 on low-speed bumper taps, dropping to ~0.05 at
	## high-speed structural crush. Heavy-on-heavy frame rails keep slightly higher elastic rebound (+0.02).
	if not hard:
		return 0.0
	var base_e := lerpf(0.14, 0.05, clampf((closing - MIN_CRASH_SPEED) / 14.0, 0.0, 1.0))
	return base_e + (0.02 if minf(m_a, m_b) >= HEAVY_KG else 0.0)


static func model_key(path: String) -> String:
	return path.get_file().get_basename()


static func mass_for_model(path: String, fallback: float = DEFAULT_SEDAN_MASS_KG) -> float:
	var key := model_key(path)
	if VEHICLE_MASS_KG.has(key):
		return float(VEHICLE_MASS_KG[key])
	var low := key.to_lower()
	if "garbage" in low:
		return 15800.0
	if "trimet" in low or "bus" in low:
		return 14500.0
	if "box_truck" in low or "boxtruck" in low:
		return 12800.0
	if "bucket" in low:
		return 12500.0
	if "pbot" in low or "maintenance" in low:
		return 12000.0
	if "sedan" in low:
		return DEFAULT_SEDAN_MASS_KG
	return fallback


static func rigidity_for_model(path: String) -> float:
	var key := model_key(path)
	if VEHICLE_RIGIDITY.has(key):
		return float(VEHICLE_RIGIDITY[key])
	var low := key.to_lower()
	if "garbage" in low:
		return 1.65
	if "trimet" in low or "bus" in low or "bucket" in low:
		return 1.45
	if "box_truck" in low or "boxtruck" in low or "pbot" in low:
		return 1.40
	return 1.0


static func crush_exchange(m_a: float, rig_a: float, m_b: float, rig_b: float, closing: float) -> Dictionary:
	## Who pays for a crash at `closing` m/s. delta_v_*: 2 * m_other / (m_a + m_b) * closing, so two equal cars each get the
	## closing speed and a light car gets more. crush_*: the same scaled by the other's rigidity over its own, as the speed of
	## an equal-car crash that does this much damage. The bodies themselves move by solve_impact(), which conserves momentum;
	## this 2x figure is the elastic limit, about 1.8 times the velocity change solve_impact() produces.
	var dv_a := 2.0 * m_b / (m_a + m_b) * closing
	var dv_b := 2.0 * m_a / (m_a + m_b) * closing
	# Below its yield point sheet metal springs back whatever it meets, so the stiffer one's advantage grows with speed.
	var bite := smoothstep(6.0, 12.0, closing)
	var ratio := rig_a / rig_b
	return {
		"delta_v_a": dv_a, "delta_v_b": dv_b,
		"crush_a": dv_a * (1.0 / ratio if ratio > 1.0 else lerpf(1.0, 1.0 / ratio, bite)),
		"crush_b": dv_b * (ratio if ratio < 1.0 else lerpf(1.0, ratio, bite)),
	}


static func occupant_triage(delta_v: float, intrusion_m: float) -> String:
	## START category to expect for a belted occupant.
	if delta_v >= 14.0 or intrusion_m >= 0.25 and delta_v >= 8.0:
		return "RED"
	return "YELLOW" if delta_v >= 8.0 or intrusion_m >= 0.15 else "GREEN"


static func _yaw_inertia(mass: float, half_len: float, half_wid: float) -> float:
	return mass * (half_len * half_len + half_wid * half_wid) / 3.0


func _flat(p: Vector3) -> Vector3:
	return Vector3(p.x, 0.0, p.z)


func _ai_velocity(v: TrafficManager.AIVehicle) -> Vector3:
	var rec := _record_of(v)
	if rec != null:
		return rec.vel
	return _flat(-v.body.transform.basis.z).normalized() * v.cur_speed


func _engine9_contact(v: TrafficManager.AIVehicle, point: Vector3, normal: Vector3, ve: Vector3) -> bool:
	var n := _flat(normal)
	if n.length() < 0.4:
		n = _flat(v.body.global_position - engine9.global_position)
	n = n.normalized()
	var closing := (ve - _ai_velocity(v)).dot(n)
	var rec := _record_of(v)
	if rec == null and closing < MIN_CRASH_SPEED:
		return false
	# Pinned between the bumper and a wall: as solid as the wall.
	if rec != null and rec.wall_time > 0.0 and rec.wall_normal.dot(n) < -0.4 and closing < MIN_CRASH_SPEED:
		return false
	if closing <= 0.0:
		return true    # already separating
	var hard := closing >= MIN_CRASH_SPEED and (rec == null or _clock - rec.last_hit > 0.25)
	if rec == null:
		rec = _begin_crash(v)
	rec.asleep = false

	var patch := 0.5
	var ef := -engine9.global_transform.basis.z
	var touch := _obb_contact(engine9.global_position, ef, Engine9Controller.HULL_HALF_LEN, Engine9Controller.HULL_HALF_WID,
		v.body.global_position, -v.body.global_transform.basis.z, v.half_len, v.half_wid, 0.2)
	if not touch.is_empty():
		point = touch["point"]
		patch = touch["half_width"]
	var ra := _flat(point - engine9.global_position)
	var rb := _flat(point - v.body.global_position)
	var e9_mass: float = VEHICLE_MASS_KG[ENGINE9_KEY]
	var e := collision_restitution(closing, e9_mass, v.mass, hard)
	var res := solve_impact(e9_mass,
		_yaw_inertia(e9_mass, Engine9Controller.HULL_HALF_LEN, Engine9Controller.HULL_HALF_WID), ra, ve, 0.0,
		1.0 / v.mass, 1.0 / _yaw_inertia(v.mass, v.half_len, v.half_wid), rb, rec.vel, rec.ang, n, e, 0.35 if hard else 0.15)
	if res.is_empty():
		return true
	var dva := res["dva"] as Vector3
	var dwa := float(res["dwa"])
	var heavy_target := v.mass >= HEAVY_KG
	var severity := clampf(maxf(closing / 14.0, dva.length() / (6.5 if heavy_target else 12.0)), 0.0, 1.0) if hard else 0.0
	var own := maxf(_ai_velocity(v).dot(-n), 0.0)
	engine9.apply_crash_impulse(dva, dwa, severity)
	var susp_payload := _dispatch_engine9_impulse(dva, dwa, point, severity,
		"vehicle_heavy" if heavy_target else "vehicle_light", v.mass, 0.35 * severity if heavy_target else 0.14 * severity)
	_kick(rec, res["dvb"], res["dwb"])
	if hard:
		var ex := crush_exchange(e9_mass, VEHICLE_RIGIDITY[ENGINE9_KEY], v.mass, rec.rigidity, closing)
		var info := _damage(rec, point, n, clampf(float(ex["crush_b"]) / 14.0, 0.0, 1.0), patch, closing, (res["dvb"] as Vector3).length(), true, ex["crush_b"], ex["delta_v_b"])
		info["e9_delta_v"] = dva
		info["e9_yaw_impulse"] = dwa
		info["e9_suspension_jolt"] = susp_payload["suspension_jolt"]
		info["e9_momentum_retained"] = clampf((ve + dva).length() / maxf(ve.length(), 0.001), 0.0, 1.0) if ve.length() > 0.5 else 0.0
		_check_bus_crash(rec, null, point, n, closing, closing - own, ex["delta_v_b"])
		if engine9.audio_mgr != null:
			engine9.audio_mgr.play_collision_bump(0.4 + 0.6 * severity)
		# High-speed front impact on even a 1,650 kg sedan still crumples the Pierce bumper & vents radiator steam;
		# heavy buses / box trucks impart dramatic multi-stage cab damage & deceleration jolt.
		var front_hit := ef.dot(n) > 0.65
		var eff_target_mass := v.mass * rec.rigidity
		if front_hit and closing >= 11.0 and not v.is_cyclist:
			eff_target_mass = maxf(eff_target_mass, DEFAULT_SEDAN_MASS_KG)
		engine9.apply_crash_damage(closing, point, -n, eff_target_mass, "CYCLIST" if v.is_cyclist else _striker_label(v).to_upper())
		engine9.vehicle_impact.emit(info)
	return true


func _vehicle_contact(a: TrafficManager.AIVehicle, b: TrafficManager.AIVehicle, point: Vector3, normal: Vector3, min_speed: float) -> bool:
	## normal: a -> b. Returns false when the closing speed is too low to knock an undamaged vehicle off its route.
	var n := _flat(normal)
	if n.length() < 0.4:
		n = _flat(b.body.global_position - a.body.global_position)
	n = n.normalized()
	var closing := (_ai_velocity(a) - _ai_velocity(b)).dot(n)
	var ra_rec := _record_of(a)
	var rb_rec := _record_of(b)
	if (ra_rec == null or rb_rec == null) and closing < min_speed:
		return false
	if closing <= 0.0:
		return true
	var hard := closing >= MIN_CRASH_SPEED
	if ra_rec == null:
		ra_rec = _begin_crash(a)
	if rb_rec == null:
		rb_rec = _begin_crash(b)
	ra_rec.asleep = false
	rb_rec.asleep = false
	var patch := 0.5
	var touch := _obb_contact(a.body.global_position, -a.body.global_transform.basis.z, a.half_len, a.half_wid,
		b.body.global_position, -b.body.global_transform.basis.z, b.half_len, b.half_wid, 0.2)
	if not touch.is_empty():
		point = touch["point"]
		patch = touch["half_width"]
	var res := solve_impact(a.mass, _yaw_inertia(a.mass, a.half_len, a.half_wid), _flat(point - a.body.global_position), ra_rec.vel, ra_rec.ang,
		1.0 / b.mass, 1.0 / _yaw_inertia(b.mass, b.half_len, b.half_wid), _flat(point - b.body.global_position), rb_rec.vel, rb_rec.ang,
		n, collision_restitution(closing, a.mass, b.mass, hard), 0.35)
	if res.is_empty():
		return true
	var drive_a := ra_rec.vel.dot(n)      # how fast each was driving at the other
	var drive_b := rb_rec.vel.dot(-n)
	_kick(ra_rec, res["dva"], res["dwa"])
	_kick(rb_rec, res["dvb"], res["dwb"])
	if hard:
		# The lighter & softer vehicle takes more of the crush.
		var ex := crush_exchange(a.mass, ra_rec.rigidity, b.mass, rb_rec.rigidity, closing)
		_damage(ra_rec, point, -n, clampf(float(ex["crush_a"]) / 14.0, 0.0, 1.0), patch, closing, (res["dva"] as Vector3).length(), false, ex["crush_a"], ex["delta_v_a"])
		_damage(rb_rec, point, n, clampf(float(ex["crush_b"]) / 14.0, 0.0, 1.0), patch, closing, (res["dvb"] as Vector3).length(), false, ex["crush_b"], ex["delta_v_b"])
		_check_bus_crash(ra_rec, b, point, -n, closing, drive_b, ex["delta_v_a"])
		_check_bus_crash(rb_rec, a, point, n, closing, drive_a, ex["delta_v_b"])
	return true


static func _is_bus(v: TrafficManager.AIVehicle) -> bool:
	var nm := model_key(v.model_path).to_lower()
	return v.is_bus or "trimet" in nm or nm.ends_with("_bus") or nm.begins_with("bus_")


func _striker_label(v: TrafficManager.AIVehicle) -> String:
	## What a witness would shout. null is Engine 9.
	if v == null:
		return "Engine 9"
	var nm := str(v.body.get_meta("crash_model", model_key(v.model_path)))
	return nm.trim_prefix("v10_veh_").trim_prefix("v15_car_").trim_prefix("v15_").replace("modely", "model_y").trim_prefix("tesla_").capitalize()


func _find_living_npcs() -> Node:
	if is_instance_valid(_living_npcs):
		return _living_npcs
	_living_npcs = null
	if not is_inside_tree():
		return null
	var found: Variant = get_parent().get("living_npcs") if get_parent() != null else null
	if not (found is Node and is_instance_valid(found)):
		found = get_tree().get_first_node_in_group("living_npcs")
	if found is Node and (found as Node).has_method("trigger_bus_crash_casualties"):
		_living_npcs = found
	return _living_npcs


func _check_bus_crash(rec: CrashRecord, striker: TrafficManager.AIVehicle, point: Vector3, dir: Vector3, closing: float, drive: float, delta_v: float) -> void:
	## Hurts the passengers when rec is a bus that something drove into at `drive` m/s, or that was itself stopped dead.
	if rec.bus_alerted or not _is_bus(rec.v) or (striker != null and striker.is_cyclist):
		return
	if drive < MIN_CRASH_SPEED and delta_v < BUS_TRAUMA_DELTA_V:
		return
	rec.bus_alerted = true
	var label := _striker_label(striker)
	var at := Vector3(point.x, _ground_y(rec, point.x, point.z) + 0.75, point.z)
	var casualties: Variant = {}
	var crowd := _find_living_npcs()
	if crowd != null:
		casualties = crowd.call("trigger_bus_crash_casualties", at, dir, delta_v, rec.v.body, label)
	bus_crash_trauma.emit({
		"pos": at, "dir": dir, "delta_v_mps": delta_v, "closing_mps": closing, "striker": label,
		"striker_mass_kg": striker.mass if striker != null else float(VEHICLE_MASS_KG[ENGINE9_KEY]), "engine9": striker == null,
		"bus_body": rec.v.body, "address": world_data.find_nearest_street(at.x, at.z),
		"casualties": casualties if casualties is Dictionary else {},
	})


func _create_striker(glb: String) -> TrafficManager.AIVehicle:
	## The asked model, or the nearest thing that is loaded carrying that model's mass & rigidity.
	var key := model_key(glb)
	if TESLA_SPECS.has(key) and not traffic._models.has(glb) and traffic._prepare_model(TESLA_SPECS[key]):
		var own := TrafficManager.AIVehicle.new()
		traffic._build_body(own, TESLA_SPECS[key], "", "Wreck_%d" % (Time.get_ticks_usec() % 100000000))
		traffic.add_child(own.body)
		return own
	var v := traffic.create_wreck([glb, "res://assets_v4/v15_car_rivian_r1s.glb", V10 + "rivian_suv.glb"])
	if v == null or model_key(v.model_path) == key:
		return v
	push_warning("VehicleCrashPhysics: %s is not loaded, %s stands in with its mass & rigidity" % [key, model_key(v.model_path)])
	v.body.set_meta("crash_model", key)
	_style_wreck_materials(v.body, Color(0.60, 0.61, 0.63) if key == model_key(CYBERTRUCK_GLB) else Color(0.34, 0.05, 0.05))
	return v


static func _obb_contact(ca: Vector3, fa: Vector3, la: float, wa: float, cb: Vector3, fb: Vector3, lb: float, wb: float, margin: float) -> Dictionary:
	## 2D oriented-box test in XZ. {} or {normal: a -> b, point, half_width}. Boxes within `margin` count as touching.
	var a2 := Vector2(ca.x, ca.z)
	var b2 := Vector2(cb.x, cb.z)
	var af := Vector2(fa.x, fa.z).normalized()
	var bf := Vector2(fb.x, fb.z).normalized()
	var d := b2 - a2
	var best := INF
	var n := Vector2.ZERO
	for ax: Vector2 in [af, af.orthogonal(), bf, bf.orthogonal()]:
		var ra := la * absf(ax.dot(af)) + wa * absf(ax.dot(af.orthogonal()))
		var rb := lb * absf(ax.dot(bf)) + wb * absf(ax.dot(bf.orthogonal()))
		var sep := d.dot(ax)
		var overlap := ra + rb - absf(sep)
		if overlap < -margin:
			return {}
		if overlap < best:
			best = overlap
			n = ax * (1.0 if sep >= 0.0 else -1.0)
	var grow := margin * 0.5 + 0.03
	var shared := Geometry2D.intersect_polygons(_obb_poly(a2, af, la + grow, wa + grow), _obb_poly(b2, bf, lb + grow, wb + grow))
	var point := (a2 + b2) * 0.5
	var half := 0.4
	if not shared.is_empty():
		var poly: PackedVector2Array = shared[0]
		point = Vector2.ZERO
		var lo := INF
		var hi := -INF
		for q in poly:
			point += q
			lo = minf(lo, q.dot(n.orthogonal()))
			hi = maxf(hi, q.dot(n.orthogonal()))
		point /= float(poly.size())
		half = (hi - lo) * 0.5
	return {"normal": Vector3(n.x, 0.0, n.y), "point": Vector3(point.x, (ca.y + cb.y) * 0.5, point.y), "half_width": half}


static func _obb_poly(c: Vector2, f: Vector2, l: float, w: float) -> PackedVector2Array:
	var s := f.orthogonal()
	return PackedVector2Array([c + f * l + s * w, c + f * l - s * w, c - f * l - s * w, c - f * l + s * w])


func _kick(rec: CrashRecord, dv: Vector3, dw: float) -> void:
	rec.vel += _flat(dv)
	rec.ang = clampf(rec.ang + dw, -7.0, 7.0)
	var b := rec.v.body.transform.basis
	var soft := 0.35 if rec.v.is_bus else 1.0
	rec.tilt_vel.x = clampf(rec.tilt_vel.x + dv.dot(-b.z) * 0.14 * soft, -1.1, 1.1)
	rec.tilt_vel.y = clampf(rec.tilt_vel.y + dv.dot(b.x) * 0.20 * soft, -1.3, 1.3)


# --- Crash lifecycle --------------------------------------------------------------------------------------------

func _record_of(v: TrafficManager.AIVehicle) -> CrashRecord:
	if v.crashed:
		for rec in records:
			if rec.v == v:
				return rec
	return null


func _begin_crash(v: TrafficManager.AIVehicle) -> CrashRecord:
	var rec := CrashRecord.new()
	rec.v = v
	rec.model = str(v.body.get_meta("crash_model", model_key(v.model_path)))
	rec.rigidity = rigidity_for_model(rec.model)
	rec.cabin_limit = STAGE_3 * (rec.rigidity if rec.model in FIVE_STAR else 1.0)
	v.mass = mass_for_model(rec.model, v.mass)
	rec.vel = _flat(-v.body.transform.basis.z).normalized() * v.cur_speed
	rec.yaw = v.body.transform.basis.get_euler().y
	rec.phase = _rng.randf() * TAU
	for c in v.body.get_children():
		if c is CollisionShape3D:
			rec.box_node = c
			rec.box = (c as CollisionShape3D).shape as BoxShape3D
			rec.box_size = rec.box.size
			rec.box_pos = rec.box_node.position
	rec.dmg.kit = not _kit.is_empty() and not v.is_bus and not v.is_cyclist
	rec.dmg.lean = 1.0 if _rng.randf() < 0.5 else -1.0
	if rec.dmg.kit:
		rec.dmg.spec = _panel_spec(v)
	# V15K Museum-Grade Multi-Part Real Portland Fleet: prefer ripping off the real sculpted nodes so we never
	# stack fake floating bumpers/doors on top of already-crumpled real ones. Falls through to the kit path
	# for any part the mesh doesn't carry.
	if v.v15k and not v.v15k_parts.is_empty() and "Chassis_Body" in v.v15k_parts:
		rec.dmg.v15k = true
		rec.dmg.v15k_parts = v.v15k_parts
		rec.dmg.airbag_nodes = v.airbag_nodes
	v.body.collision_mask = SLIDE_MASK
	traffic.mark_crashed(v)
	records.append(rec)
	return rec


func _end_crash(rec: CrashRecord) -> void:
	if rec.task >= 0:
		WorkerThreadPool.wait_for_task_completion(rec.task)
		rec.task = -1
	_join_door_task(rec)
	if is_instance_valid(rec.v.body) and _burns.has(rec.v.body.get_instance_id()):
		_end_burn(_burns[rec.v.body.get_instance_id()], rec)
	if rec.door != null and rec.door.node != null:
		if rec.dmg.v15k and rec.door.task == -2:
			# Real sculpted Door_FL/FR: reset its hinge rotation; don't queue_free it out from under a recovering vehicle.
			if is_instance_valid(rec.door.node):
				rec.door.node.rotation = Vector3.ZERO
		else:
			rec.door.node.queue_free()
	records.erase(rec)
	for n: Node in [rec.skid, rec.steam, rec.smoke]:
		if n != null:
			n.queue_free()
	for f in rec.debris:
		f.queue_free()
	var d := rec.dmg
	for lp in _loose.duplicate():
		if lp.rec == rec:
			_free_loose(lp)
	for pd in d.puddles:
		pd.node.queue_free()
	d.puddles.clear()
	for n: Node3D in [d.root, d.fire.root if d.fire != null else null]:
		if n != null:
			rec.v.body.remove_child(n)       # at once: the same car may crash again this very frame
			n.queue_free()
	d.fire = null
	for scar in _scars.duplicate():
		if scar.rec == rec:
			_free_scar(scar)
	var v := rec.v
	if rec.site >= 0:
		traffic.wrecks.erase(v)
		v.body.queue_free()
		return
	for part in rec.parts:
		part.node.mesh = part.original
		for i in range(part.overrides.size()):
			part.node.set_surface_override_material(i, part.overrides[i])
	rec.box.size = rec.box_size
	rec.box_node.position = rec.box_pos
	v.body.collision_mask = 0
	for ex in v.body.get_collision_exceptions():
		v.body.remove_collision_exception_with(ex)
	traffic.recover_vehicle(v, _viewer_position())


func _viewer_position() -> Vector3:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	if cam != null:
		return cam.global_position
	return engine9.global_position if engine9 != null else Vector3.ZERO


func _damage(rec: CrashRecord, point: Vector3, dir: Vector3, severity: float, patch: float, closing: float, delta_v: float, by_e9: bool,
		crush_speed: float = -1.0, occupant_dv: float = -1.0) -> Dictionary:
	## Crumple, glass, plume, debris & sound for one hard hit. dir points into the vehicle. crush_speed & occupant_dv come from
	## crush_exchange(); left out, the closing speed and delta_v stand for them.
	if crush_speed < 0.0:
		crush_speed = closing
	rec.hardest_delta_v = maxf(rec.hardest_delta_v, occupant_dv if occupant_dv >= 0.0 else delta_v)
	rec.last_hit = _clock
	var v := rec.v
	var ground := _ground_y(rec, point.x, point.z)
	var at := Vector3(point.x, ground + minf(0.85, v.height * 0.5), point.z)
	var fling := (rec.vel * 0.5 + dir * closing * 0.25)
	if not v.is_cyclist:
		_queue_dent(rec, at, dir, severity, patch)
		_spawn_debris(rec, at, fling, severity, ground, false)
		_burst(at, fling, severity)
		_play("crash" if severity > 0.3 else "crunch", at, lerpf(-4.0, 7.0, severity), _rng.randf_range(0.9, 1.1))
		_play("glass", at, lerpf(-9.0, 2.0, severity), _rng.randf_range(0.92, 1.12))
	else:
		_play("crunch", at, -6.0, 1.3)
	var slide := rec.vel.length()
	if slide > 2.5 and not v.is_cyclist:
		_play("screech", at, lerpf(-10.0, 0.0, clampf(slide / 12.0, 0.0, 1.0)), _rng.randf_range(0.92, 1.05), slide / (_grip() * GRAVITY))
	_accumulate(rec, at, dir, closing, crush_speed)
	# V15K Explosive SRS Airbag Deployment: fires once per crashed multi-part car at frontal/side hits >= 7.5 m/s.
	if rec.dmg.v15k and not rec.dmg.airbags_deployed and closing >= AIRBAG_DEPLOY_SPEED and not v.is_cyclist:
		var local_dir := v.body.global_transform.basis.inverse() * dir
		var frontal := local_dir.z > 0.6           # into the nose
		var side := absf(local_dir.x) > 0.6        # T-boned
		if frontal or side:
			_deploy_airbags(rec, at)
	var info := {
		"pos": at, "address": world_data.find_nearest_street(at.x, at.z), "severity": severity, "closing_mps": closing,
		"delta_v_mps": delta_v, "engine9": by_e9, "vehicle": v.model_path.get_file().get_basename(), "body": v.body,
		"stage": rec.dmg.stage, "damage": rec.dmg.damage, "crush_mps": crush_speed, "occupant_delta_v_mps": rec.hardest_delta_v,
		"cabin_intrusion_m": _cabin_intrusion(rec), "occupant_triage": occupant_triage(rec.hardest_delta_v, _cabin_intrusion(rec)),
	}
	crash_occurred.emit(info)
	vehicle_collision_reported.emit(at, closing, rec.dmg.stage, by_e9)
	return info


func _queue_dent(rec: CrashRecord, world_point: Vector3, world_dir: Vector3, severity: float, patch: float) -> void:
	var v := rec.v
	var inv := v.body.global_transform.affine_inverse()
	var p := inv * world_point
	var d := inv.basis * world_dir
	d.y = 0.0
	d = d.normalized()
	# Back out along the blow to where it entered the hull.
	p.x = clampf(p.x, -v.half_wid, v.half_wid)
	p.z = clampf(p.z, -v.half_len, v.half_len)
	var exit_t := INF
	if absf(d.x) > 0.05:
		exit_t = minf(exit_t, (signf(-d.x) * v.half_wid - p.x) / -d.x)
	if absf(d.z) > 0.05:
		exit_t = minf(exit_t, (signf(-d.z) * v.half_len - p.z) / -d.z)
	p -= d * clampf(exit_t, 0.0, v.half_len)
	# Hood & grille damage is what bursts the radiator.
	if p.z < -v.half_len * 0.5:
		rec.front_damage += severity * (1.0 if d.z > 0.5 else 0.6)
	if rec.front_damage >= STEAM_THRESHOLD and rec.steam == null:
		_start_plume(rec)
	if rec.dents >= MAX_DENTS:
		return
	rec.dents += 1
	var dent := Dent.new()
	dent.center = p
	dent.dir = d
	dent.radius = lerpf(0.85, 1.65, severity)
	dent.depth = lerpf(0.12, 0.78, severity) * (0.65 if v.is_bus else 1.0 / maxf(rec.rigidity, 1.0))
	if absf(d.x) > 0.7:
		dent.depth = minf(dent.depth, v.half_wid * 0.62)    # the far door stays put
	# Repeated blows share one crush budget per side, or the metal would end up pushed through the cabin.
	var spent := rec.dmg.crush
	var room := v.half_wid * 0.45 - (spent.z if d.x > 0.0 else spent.w)
	if absf(d.z) > 0.7:
		room = 0.6 - spent.x if d.z > 0.0 else 0.5 - spent.y
	dent.depth = minf(dent.depth, maxf(room / 0.7, 0.05))
	dent.span = clampf(patch, 0.15, 0.6)
	dent.phase = _rng.randf() * TAU
	rec.pending.append(dent)
	var deep := dent.depth * 0.7
	var cr := rec.dmg.crush
	if absf(d.z) > 0.7:
		if d.z > 0.0:
			cr.x = minf(cr.x + deep, 0.6)
		else:
			cr.y = minf(cr.y + deep, 0.5)
	elif absf(d.x) > 0.7:
		if d.x > 0.0:
			cr.z = minf(cr.z + deep, v.half_wid * 0.45)
		else:
			cr.w = minf(cr.w + deep, v.half_wid * 0.45)
	rec.dmg.crush = cr
	# Pull the collider in with the sheet metal so contact stays flush.
	if absf(d.z) > 0.7:
		var cut := minf(dent.depth * 0.55, rec.box.size.z - rec.box_size.z * 0.7)
		rec.box.size.z -= cut
		rec.box_node.position.z += signf(d.z) * cut * 0.5
	elif absf(d.x) > 0.7:
		var cut := minf(dent.depth * 0.4, rec.box.size.x - rec.box_size.x * 0.7)
		rec.box.size.x -= cut
		rec.box_node.position.x += signf(d.x) * cut * 0.5


# --- Mesh crumple -----------------------------------------------------------------------------------------------

func _collect_parts(rec: CrashRecord) -> void:
	var nodes: Array[MeshInstance3D] = []
	traffic._collect_meshes(rec.v.body, nodes)
	var body_inv := rec.v.body.global_transform.affine_inverse()
	for mi in nodes:
		var part := MeshPart.new()
		part.node = mi
		part.original = mi.mesh
		part.to_body = body_inv * mi.global_transform
		var n := mi.mesh.get_surface_count()
		if not _surface_cache.has(mi.mesh):
			var arrs: Array = []
			var names := PackedStringArray()
			for s in range(n):
				arrs.append(mi.mesh.surface_get_arrays(s))
				var m := mi.mesh.surface_get_material(s)
				names.append(m.resource_name if m != null else "")
			_surface_cache[mi.mesh] = {"arrays": arrs, "names": names}
		var entry: Dictionary = _surface_cache[mi.mesh]
		part.arrays = (entry["arrays"] as Array).duplicate()
		part.names = entry["names"]
		for s in range(n):
			part.overrides.append(mi.get_surface_override_material(s))
			var mat := mi.get_active_material(s) if mi.material_override == null else mi.mesh.surface_get_material(s)
			if part.names[s] == "HeadlightGlow" and mat is StandardMaterial3D:
				if rec.head_glow == null:
					rec.head_glow = mat.duplicate() as StandardMaterial3D
					rec.head_glow_energy = rec.head_glow.emission_energy_multiplier
				mat = rec.head_glow
			part.mats.append(mat)
		rec.parts.append(part)


func _pump_crumple(rec: CrashRecord) -> void:
	if rec.door != null and rec.door.task >= 0:
		return                    # the door is being cut from these arrays; the next dent waits for it
	if rec.task >= 0:
		if not WorkerThreadPool.is_task_completed(rec.task):
			return
		WorkerThreadPool.wait_for_task_completion(rec.task)
		rec.task = -1
		_commit_crumple(rec)
	if rec.pending.is_empty() and rec.cuts.is_empty():
		return
	if rec.parts.is_empty():
		_collect_parts(rec)
	var job := CrumpleJob.new()
	job.dents = rec.pending.duplicate()
	rec.pending.clear()
	job.cuts = rec.cuts.duplicate()
	rec.cuts.clear()
	rec.dmg.baked = rec.dmg.crush
	for part in rec.parts:
		job.arrays.append(part.arrays.duplicate())
		job.names.append(part.names)
		job.xforms.append(part.to_body)
	job.changed.resize(rec.parts.size())
	rec.job = job
	rec.task = WorkerThreadPool.add_task(job.run)


func _commit_crumple(rec: CrashRecord) -> void:
	for i in range(rec.parts.size()):
		if rec.job.changed[i] == 0:
			continue
		var part := rec.parts[i]
		part.arrays = rec.job.arrays[i]
		_rebuild_part(part)
	rec.job = null


func _rebuild_part(part: MeshPart) -> void:
	var am := ArrayMesh.new()
	for s in range(part.arrays.size()):
		var arr: Array = part.arrays[s]
		if arr[Mesh.ARRAY_INDEX] != null and (arr[Mesh.ARRAY_INDEX] as PackedInt32Array).is_empty():
			continue    # every pane of this glass surface is gone
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		am.surface_set_material(am.get_surface_count() - 1, part.mats[s])
	for s in range(part.node.get_surface_override_material_count()):
		part.node.set_surface_override_material(s, null)
	part.node.mesh = am


# --- Extrication ------------------------------------------------------------------------------------------------

func _arm_door(rec: CrashRecord, address: String, blocker: CrashRecord = null, wall: Vector3 = Vector3.ZERO, wall_n: Vector3 = Vector3.ZERO) -> void:
	## Jams the front door on whichever side the crew can reach: away from the other car, or from the wall.
	var v := rec.v
	var spec := _door_spec(v)
	var box: Vector4 = spec["box"]
	var d := TrappedDoor.new()
	d.cabin = spec["cabin"]
	d.half_wid = v.half_wid
	d.address = address
	var best := -INF
	for side: float in [-1.0, 1.0]:
		var stand := v.body.transform * Vector3(side * (v.half_wid + 0.9), 0.0, (box.x + box.y) * 0.5)
		var room := 0.0
		if blocker != null:
			var q := blocker.v.body.transform.affine_inverse() * stand
			room = maxf(absf(q.x) - blocker.v.half_wid, absf(q.z) - blocker.v.half_len)
		elif wall_n != Vector3.ZERO:
			room = (stand - wall).dot(wall_n)
		if room > best:
			best = room
			d.side = side
	var inner := d.side * v.half_wid * (d.cabin.w - 0.03)
	var outer := d.side * v.half_wid
	d.lo = Vector3(minf(inner, outer), box.z, box.x)
	d.hi = Vector3(maxf(inner, outer), box.w, box.y)
	d.hinge = Vector3(d.side * (v.half_wid - 0.05), (box.z + box.w) * 0.5, box.x)
	rec.door = d


func _door_record(world_pos: Vector3, max_dist: float) -> CrashRecord:
	var best: CrashRecord = null
	var best_d := INF
	for rec in records:
		if rec.door == null:
			continue
		var off := rec.v.body.global_transform * rec.door.mouth() - world_pos
		var dist := _flat(off).length()
		if dist > max_dist or absf(off.y) > 3.5:
			continue
		if rec.door.opened:
			dist += 1000.0         # only when nothing is left to open
		if dist < best_d:
			best_d = dist
			best = rec
	return best


func _door_info(rec: CrashRecord) -> Dictionary:
	var d := rec.door
	var xf := d.rest if d.rattling else rec.v.body.global_transform
	var at := xf * d.mouth()
	var n := _flat(xf.basis.x * d.side).normalized()
	var low_model := rec.model.to_lower()
	return {
		"found": true, "door_pos": at, "vehicle_id": rec.v.body.get_instance_id(), "address": d.address, "progress": d.progress,
		"opened": d.opened, "normal": n, "aft": _flat(xf.basis.z).normalized(), "ground_y": _ground_y(rec, at.x + n.x, at.z + n.z),
		"vehicle_pos": xf.origin, "half_len": rec.v.half_len, "half_wid": rec.v.half_wid, "side": d.side,
		"stabilized": d.stabilized, "battery_disconnected": d.battery_disconnected,
		"airbags_deployed": rec.dmg.airbags_deployed or rec.dmg.shown.has("Cabin_Interior_Reveal"),
		"is_ev": "tesla" in low_model or "rivian" in low_model or "prius" in low_model,
		"model": rec.model,
	}


func _join_door_task(rec: CrashRecord) -> void:
	if rec.door != null and rec.door.task >= 0:
		WorkerThreadPool.wait_for_task_completion(rec.door.task)
		rec.door.task = -1


func _start_door_cut(rec: CrashRecord) -> void:
	## Needs the finished crumple, because the door is cut from the crushed panels.
	if rec.task >= 0:
		WorkerThreadPool.wait_for_task_completion(rec.task)
		rec.task = -1
		_commit_crumple(rec)
	if rec.parts.is_empty():
		_collect_parts(rec)
	var d := rec.door
	# V15K: the real sculpted Door_FL/FR is already its own node; bend it on its native hinge instead of cutting a
	# new door mesh out of the chassis. Mark the task done so _step_door proceeds through the same state machine.
	if rec.dmg.v15k:
		var real_name := "Door_FR" if d.side > 0.0 else "Door_FL"
		var real_door := rec.dmg.v15k_parts.get(real_name) as Node3D
		if real_door != null and is_instance_valid(real_door):
			d.task = -2                                  # sentinel: finished-without-worker
			d.node = real_door                           # real sculpted door
			return
	var job := DoorCutJob.new()
	job.side = d.side
	job.lo = d.lo
	job.hi = d.hi
	job.hinge = d.hinge
	job.cabin = d.cabin
	job.half_wid = d.half_wid
	job.line = not rec.dmg.shown.has("Cabin_Interior_Reveal")
	for part in rec.parts:
		job.arrays.append(part.arrays.duplicate())
		job.names.append(part.names)
		job.xforms.append(part.to_body)
		var tints: Array[Color] = []
		for m in part.mats:
			tints.append((m as BaseMaterial3D).albedo_color if m is BaseMaterial3D else Color(0.3, 0.3, 0.32))
		job.colors.append(tints)
	job.changed.resize(rec.parts.size())
	d.job = job
	d.task = WorkerThreadPool.add_task(job.run)


func _hang_door(rec: CrashRecord) -> void:
	## The cut is done: open the hole in the wreck and hang the loose door in it.
	_join_door_task(rec)
	var d := rec.door
	for i in range(rec.parts.size()):
		if d.job.changed[i] != 0:
			rec.parts[i].arrays = d.job.arrays[i]
			_rebuild_part(rec.parts[i])
	d.node = MeshInstance3D.new()
	d.node.name = "JammedDoor"
	if not d.job.door.is_empty():
		var am := ArrayMesh.new()
		am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, d.job.door)
		am.surface_set_material(0, _door_mat)
		d.node.mesh = am
		d.center = d.job.center
		d.hull = d.job.hull
	d.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	d.node.visibility_range_end = 160.0
	d.node.position = d.hinge
	rec.v.body.add_child(d.node)
	d.job.arrays.clear()


func _pop_door(rec: CrashRecord) -> void:
	var d := rec.door
	if d.node == null:
		_hang_door(rec)
	_set_rattle(rec, 0.0)
	d.opened = true
	var info := _door_info(rec)
	var n: Vector3 = info["normal"]
	var aft: Vector3 = info["aft"]
	var at: Vector3 = info["door_pos"]
	# V15K: rip the REAL sculpted Door_FL/FR off as a live Jolt RigidBody3D. The non-V15K path keeps the cut mesh.
	if rec.dmg.v15k and d.task == -2:
		var real_name := "Door_FR" if d.side > 0.0 else "Door_FL"
		var fling := n * _rng.randf_range(2.9, 3.5) - aft * _rng.randf_range(1.0, 1.5) + Vector3.UP * _rng.randf_range(1.9, 2.4)
		var tumble := aft * (-d.side * _rng.randf_range(3.2, 4.6)) + Vector3.UP * _rng.randf_range(-2.2, 2.2)
		if _v15k_rip_part(rec, real_name, fling, tumble):
			d.node = null            # already reparented into the loose body
			if _sparks != null:
				_sparks.spray(at, n, 46.0, info["ground_y"], _rng)
			_play("crash", at, -3.0, _rng.randf_range(1.05, 1.2), 1.0)
			_play("glass", at, -8.0, 1.05)
			door_extricated.emit(at, d.address)
			return
	d.node.rotation = Vector3(0.0, d.side * DOOR_SWING, 0.0)
	var from := rec.v.body.global_transform * d.node.transform
	rec.v.body.remove_child(d.node)
	add_child(d.node)
	d.node.top_level = true
	d.basis = from.basis.orthonormalized()
	d.pos = from * d.center
	d.node.global_transform = from
	# Forward of square, so it lands clear of the patient & the crew working behind the opening.
	d.vel = n * _rng.randf_range(2.9, 3.5) - aft * _rng.randf_range(1.0, 1.5) + Vector3.UP * _rng.randf_range(1.9, 2.4)
	d.spin = aft * (-d.side * signf(n.cross(aft).y) * _rng.randf_range(3.2, 4.6)) + Vector3.UP * _rng.randf_range(-2.2, 2.2)
	d.flying = true
	_sparks.spray(at, n, 46.0, info["ground_y"], _rng)
	_play("crash", at, -3.0, _rng.randf_range(1.05, 1.2), 1.0)
	_play("glass", at, -8.0, 1.05)
	door_extricated.emit(at, d.address)


func _step_door(rec: CrashRecord, delta: float) -> void:
	var d := rec.door
	if d.node == null and d.task >= 0 and WorkerThreadPool.is_task_completed(d.task):
		_hang_door(rec)
	if d.flying:
		_fly_door(rec, delta)
		return
	if d.opened:
		return
	d.idle += delta
	if d.node != null:
		d.node.rotation.y = d.side * DOOR_SWING * d.progress * d.progress
	var rattle_active := d.job != null or (rec.dmg.v15k and d.task == -2 and d.node != null)
	_set_rattle(rec, clampf(1.0 - d.idle * 3.0, 0.0, 1.0) if rattle_active else 0.0)


func _set_rattle(rec: CrashRecord, amount: float) -> void:
	## Shakes the parked chassis on its suspension around its rest pose, and puts it back exactly.
	var d := rec.door
	var body := rec.v.body
	if not rec.asleep:
		d.rattling = false         # something hit the wreck and _slide() owns its pose again
		return
	if amount <= 0.0:
		if d.rattling:
			body.global_transform = d.rest
			d.rattling = false
		return
	if not d.rattling:
		d.rest = body.global_transform
		d.rattling = true
	# Stabilized step-chocks damp 85% of chassis rock; an unstabilized vehicle shifts noticeably under hydraulic load!
	var scale := 0.15 if d.stabilized else 1.45
	var roll := (sin(_clock * 41.0) * 0.0035 + sin(_clock * 67.0) * 0.002 + 0.008 * d.progress * d.side) * amount * scale
	var pitch := sin(_clock * 53.0) * 0.0018 * amount * scale
	body.global_transform = d.rest * Transform3D(Basis.from_euler(Vector3(pitch, 0.0, roll)), Vector3(0.0, absf(sin(_clock * 47.0)) * 0.004 * amount * scale, 0.0))


static func _support(b: Basis, hull: PackedVector3Array) -> float:
	## How far a tilted body reaches below its centre.
	var low := 0.0
	for p in hull:
		low = minf(low, (b * p).y)
	return -low


static func _support_along(b: Basis, hull: PackedVector3Array, up_n: Vector3) -> float:
	## How far a tilted body reaches below its centre along a sloped road normal.
	var low := 0.0
	for p in hull:
		low = minf(low, (b * p).dot(up_n))
	return -low


func _road_normal(rec: CrashRecord, x: float, z: float) -> Vector3:
	const S := 0.65
	var hx0 := _ground_y(rec, x - S, z)
	var hx1 := _ground_y(rec, x + S, z)
	var hz0 := _ground_y(rec, x, z - S)
	var hz1 := _ground_y(rec, x, z + S)
	var n := Vector3(hx0 - hx1, 2.0 * S, hz0 - hz1)
	if n.length_squared() < 1e-6:
		return Vector3.UP
	n = n.normalized()
	return n if n.y > 0.72 else Vector3.UP


func _door_flush_y(rec: CrashRecord, b: Basis, hull: PackedVector3Array, pos: Vector3, slope_n: Vector3) -> float:
	## Exact centre height so the door rests smoothly flush on sloped Portland asphalt with zero poke-through or hover.
	var center_g := _ground_y(rec, pos.x, pos.z)
	var y_plane := center_g + _support_along(b, hull, slope_n) / maxf(slope_n.y, 0.72) + 0.006
	for p in hull:
		var w := b * p
		var g := _ground_y(rec, pos.x + w.x, pos.z + w.z)
		y_plane = maxf(y_plane, g - w.y + 0.004)
	return y_plane


static func _snap_door_basis_to_normal(b: Basis, target_x: Vector3) -> Basis:
	## Exact orthogonal projection locking the door's flat thickness axis (X) onto the sloped road normal.
	var x_axis := target_x.normalized()
	var z_proj := b.z - x_axis * b.z.dot(x_axis)
	if z_proj.length_squared() < 1e-6:
		z_proj = b.y - x_axis * b.y.dot(x_axis)
	var z_axis := z_proj.normalized()
	var y_axis := z_axis.cross(x_axis).normalized()
	return Basis(x_axis, y_axis, z_axis).orthonormalized()


func _fly_door(rec: CrashRecord, delta: float) -> void:
	var d := rec.door
	var dt := clampf(delta, 0.0001, 0.05)
	d.air += dt
	var slope_n := _road_normal(rec, d.pos.x, d.pos.z)

	if not d.grounded:
		d.vel.y -= GRAVITY * dt
		d.pos += d.vel * dt
		if d.spin.length_squared() > 1e-6:
			d.basis = (Basis(d.spin.normalized(), d.spin.length() * dt) * d.basis).orthonormalized()
		slope_n = _road_normal(rec, d.pos.x, d.pos.z)
		var rest := _door_flush_y(rec, d.basis, d.hull, d.pos, slope_n)
		if d.pos.y <= rest:
			d.pos.y = rest
			var vn := d.vel.dot(slope_n)
			if not d.landed or vn < -1.15:
				_play("crunch", d.pos, clampf(-12.0 - vn * 1.6, -12.0, -2.0), _rng.randf_range(1.15, 1.35), 0.6)
			d.landed = true
			var vt := d.vel - slope_n * vn
			if vn < -1.15:
				d.vel = vt * 0.62 + slope_n * (-vn * 0.24)
				d.spin *= 0.52
			else:
				# Transition cleanly into sliding/rocking contact with zero vertical micro-bounce jitter!
				d.grounded = true
				d.vel = vt * 0.72
				d.spin *= 0.45
	else:
		# Smooth frame-rate-independent slide along sloped tangent plane & flush settling onto slope_n!
		d.vel -= slope_n * d.vel.dot(slope_n)
		d.vel *= exp(-6.0 * dt)
		d.pos += d.vel * dt
		slope_n = _road_normal(rec, d.pos.x, d.pos.z)

		d.spin *= exp(-10.0 * dt)
		if d.spin.length_squared() > 1e-6:
			d.basis = (Basis(d.spin.normalized(), d.spin.length() * dt) * d.basis).orthonormalized()

		var target_x := slope_n * (1.0 if d.basis.x.dot(slope_n) >= 0.0 else -1.0)
		var axis := d.basis.x.cross(target_x)
		var tilt := d.basis.x.angle_to(target_x)
		if axis.length_squared() > 1e-10:
			var step_a := tilt * (1.0 - exp(-11.0 * dt))
			d.basis = (Basis(axis.normalized(), step_a) * d.basis).orthonormalized()
			tilt = d.basis.x.angle_to(target_x)

		d.pos.y = _door_flush_y(rec, d.basis, d.hull, d.pos, slope_n)
		if (tilt < 0.008 and d.vel.length() < 0.06 and d.spin.length() < 0.08) or d.air > 4.5:
			d.basis = _snap_door_basis_to_normal(d.basis, target_x)
			d.pos.y = _door_flush_y(rec, d.basis, d.hull, d.pos, slope_n)
			d.vel = Vector3.ZERO
			d.spin = Vector3.ZERO
			d.flying = false

	d.node.global_transform = Transform3D(d.basis, d.pos - d.basis * d.center)


# --- Simulation -------------------------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if traffic == null or world_data == null:
		return
	_clock += delta
	_tick += 1
	_detect_contacts()
	_probe_engine9_walls(delta)
	var viewer := _viewer_position()
	_update_scars(viewer, delta)
	if _sparks != null:
		_sparks.step(delta)
		_scrape.step(delta)
	_step_loose(delta)
	for rec in records.duplicate():
		if not rec.asleep:
			_slide(rec, delta)
		_pump_crumple(rec)
		if rec.door != null:
			_step_door(rec, delta)
		for f in rec.debris:
			f.step(delta)
		_step_hinges(rec, delta)
		if rec.dmg.v15k and rec.dmg.airbags_deployed:
			_step_airbags(rec, delta)
		for pd in rec.dmg.puddles:
			if pd.age < 40.0:
				pd.age += delta
				pd.spread()
		if rec.dmg.leaking and rec.vel.length() < 0.8:
			_pour(rec, false)
		if rec.dmg.fire != null:
			_step_fire(rec, delta)
		if _expired(rec, viewer, delta):
			_end_crash(rec)
	_step_burns(delta)


# --- V15K Multi-Part Real Portland Fleet Crash Physics --------------------------------------------------------------
# Real sculpted Bumper_Front/Rear, Hood, Door_FL/FR/RL/RR, Trunk_Tailgate, Wheel_FL/FR/RL/RR & SRS airbag nodes from
# the 19-node GLB hierarchy are peeled away as live Jolt RigidBody3Ds instead of fake stand-in kit copies.

func _deploy_airbags(rec: CrashRecord, at: Vector3) -> void:
	## Authentic SRS airbag deployment: unhides Airbag_Driver/Passenger/Curtain, seeds explosive 0.05 -> 1.08 -> 1.00
	## scale, plays crisp POP + talcum nitrogen puff. _step_airbags finishes the pop in 45 ms then vents over 8 s.
	var d := rec.dmg
	if d.airbags_deployed:
		return
	d.airbags_deployed = true
	d.airbag_age = 0.0
	for ab in d.airbag_nodes:
		if is_instance_valid(ab):
			ab.visible = true
			ab.scale = Vector3.ONE * AIRBAG_INITIAL_SCALE
	_play("crunch", at, -3.0, 1.65, 0.12)
	_airbag_puff(at)


func _step_airbags(rec: CrashRecord, delta: float) -> void:
	var d := rec.dmg
	d.airbag_age += delta
	var age := d.airbag_age
	var pop := AIRBAG_POP_TIME
	var scale := AIRBAG_REST_SCALE
	if age < pop * 0.6:
		scale = lerpf(AIRBAG_INITIAL_SCALE, AIRBAG_BURST_SCALE, age / (pop * 0.6))
	elif age < pop:
		scale = lerpf(AIRBAG_BURST_SCALE, AIRBAG_REST_SCALE, (age - pop * 0.6) / (pop * 0.4))
	var vy := 1.0
	if age > pop:
		vy = lerpf(1.0, AIRBAG_VENT_Y, clampf((age - pop) / AIRBAG_VENT_TIME, 0.0, 1.0))
	for ab in d.airbag_nodes:
		if is_instance_valid(ab):
			ab.scale = Vector3(scale, scale * vy, scale)


func _airbag_puff(at: Vector3) -> void:
	## Brief translucent white talcum/nitrogen cloud that puffs inside the cabin at deployment. Frees itself.
	if not is_inside_tree():
		return           # no viewport yet (headless smoke tests); deployment visuals are a bonus only
	var puff := _plume(18, 0.9, Color(0.97, 0.97, 0.96, 0.55), Vector2(0.4, 1.1), Vector2(0.4, 1.6))
	puff.one_shot = true
	puff.explosiveness = 0.98
	puff.emitting = false
	puff.spread = 72.0
	add_child(puff)
	puff.global_position = at
	puff.finished.connect(puff.queue_free)
	puff.restart()


func _v15k_rip_part(rec: CrashRecord, part: String, vel: Vector3, spin: Vector3) -> bool:
	## Reparents the real sculpted node into a live Jolt RigidBody3D tumbling on the asphalt, hides the car-side original.
	## Returns true when the real part was actually ripped off (so callers can skip their kit fallback).
	var d := rec.dmg
	if not d.v15k:
		return false
	if d.v15k_detached.has(part):
		return true
	var node := d.v15k_parts.get(part) as Node3D
	if node == null or not is_instance_valid(node):
		return false
	var v := rec.v
	var xf_world: Transform3D
	if node.is_inside_tree():
		xf_world = node.global_transform
	elif is_instance_valid(v.body) and v.body.is_inside_tree():
		xf_world = v.body.global_transform * node.transform
	else:
		xf_world = node.transform
	# Measure size from whatever MeshInstance3Ds the real node holds so the collider hugs it.
	var ab := AABB()
	var first := true
	for c in node.get_children():
		if c is MeshInstance3D and (c as MeshInstance3D).mesh != null:
			var mb := (c as MeshInstance3D).mesh.get_aabb()
			if first:
				ab = mb
				first = false
			else:
				ab = ab.merge(mb)
	if first:
		ab = AABB(Vector3.ZERO, Vector3(0.6, 0.4, 0.6))
	var scl := xf_world.basis.get_scale().abs()
	var half := (ab.size * scl) * 0.5
	if half.length_squared() < 1e-6:
		half = Vector3(0.3, 0.2, 0.3)
	# Capacity: free the oldest loose part when we hit the cap.
	while _loose.size() >= MAX_LOOSE_PARTS:
		_free_loose(_oldest_loose())
	var rb := RigidBody3D.new()
	rb.name = "V15K_Loose_" + part
	rb.collision_layer = LAYER_DEBRIS
	rb.collision_mask = 1 | BUILDING_LAYER | 16
	rb.physics_material_override = _loose_phys
	rb.mass = float(PART_MASS.get(part, 22.0))
	rb.linear_damp = 0.05
	rb.angular_damp = 0.75
	var cs := CollisionShape3D.new()
	var bs := BoxShape3D.new()
	bs.size = (half * 1.9).max(Vector3.ONE * 0.05)
	cs.shape = bs
	rb.add_child(cs)
	# Reparent the sculpted node (after orthonormalizing its world transform so the collider stays sane).
	if node.get_parent() != null:
		node.get_parent().remove_child(node)
	var inner := node.transform          # keep whatever intrinsic scale/orientation the GLB gave it
	rb.add_child(node)
	node.transform = inner
	add_child(rb)
	rb.global_transform = Transform3D(xf_world.basis.orthonormalized(), xf_world.origin)
	rb.add_collision_exception_with(v.body)
	rb.linear_velocity = vel.limit_length(16.0)
	rb.angular_velocity = spin.limit_length(30.0)
	var lp := LoosePart.new()
	lp.rec = rec
	lp.ground = rec
	lp.part = part
	lp.body = rb
	lp.reach = half.length()
	lp.radius2 = maxf(half.length_squared() / 3.0, 0.01)
	for k in range(8):
		lp.hull.append(Vector3(half.x if k & 1 else -half.x, half.y if k & 2 else -half.y, half.z if k & 4 else -half.z))
	if part.begins_with("Bumper"):
		lp.face = Vector3.FORWARD if part == "Bumper_Front" else Vector3.BACK
	_loose.append(lp)
	d.v15k_detached[part] = true
	# Sparks at the rip point, seen from across the street.
	var at := xf_world.origin
	if _scrape != null:
		var ground := _ground_y(rec, at.x, at.z)
		_scrape.spray(at, vel.normalized() * 1.2 if vel.length_squared() > 1e-4 else Vector3.UP, 36.0, ground, _rng)
	return true


func _v15k_swing_hood(rec: CrashRecord, degrees: float) -> bool:
	## Real Hood node pitches upward over its hinge (its Blender origin sits at the cowl), exposing Engine_Bay underneath.
	var d := rec.dmg
	if not d.v15k or d.v15k_detached.has("Hood"):
		return false
	var hood := d.v15k_parts.get("Hood") as Node3D
	if hood == null or not is_instance_valid(hood):
		return false
	d.v15k_hood_angle = clampf(deg_to_rad(degrees), 0.0, deg_to_rad(90.0))
	hood.rotation.x = d.v15k_hood_angle
	# Hood is unlatched: also crack the windshield one extra step if it was still intact.
	return true


func _v15k_hide(rec: CrashRecord, part: String) -> bool:
	## Toggles visibility on a real sculpted node (e.g. Bumper_* original hides the moment the rip-off body spawns).
	var d := rec.dmg
	var node := d.v15k_parts.get(part) as Node3D
	if node == null or not is_instance_valid(node):
		return false
	node.visible = false
	return true


func _expired(rec: CrashRecord, viewer: Vector3, delta: float) -> bool:
	rec.age += delta
	if viewer.distance_to(rec.v.body.global_position) <= CLEANUP_DIST:
		rec.visited = true
		rec.unseen = 0.0
		return false
	# A dispatched scene waits for the crew to get there before the out-of-sight timer applies.
	if rec.site >= 0 and not rec.visited:
		return rec.age > SCENE_MAX_AGE
	rec.unseen += delta
	return rec.unseen > CLEANUP_TIME


func _detect_contacts() -> void:
	## Catches vehicles that drive INTO something. Engine 9's own forward hits arrive via report_engine9_impact().
	var list := traffic.vehicles
	var e9_pos := engine9.global_position if engine9 != null else Vector3.INF
	var e9_fwd := -engine9.global_transform.basis.z if engine9 != null else Vector3.FORWARD
	var n_ai := 0
	for rec in records:
		if rec.site < 0:
			n_ai += 1
	var viewer := _viewer_position()
	var in_the_way: Array[TrafficManager.AIVehicle] = traffic.wrecks.duplicate()      # a crash below adds to the original
	for i in range(list.size()):
		var v := list[i]
		if v.crashed:
			continue
		var p := v.body.transform.origin
		if engine9 != null and p.distance_squared_to(e9_pos) < 144.0:
			var hit := _obb_contact(e9_pos, e9_fwd, Engine9Controller.HULL_HALF_LEN, Engine9Controller.HULL_HALF_WID,
				p, -v.body.transform.basis.z, v.half_len, v.half_wid, 0.03)
			if not hit.is_empty() and _engine9_contact(v, hit["point"], hit["normal"], engine9.get_planar_velocity()):
				continue
		if v.cur_speed > MIN_CRASH_SPEED:
			for w: TrafficManager.AIVehicle in in_the_way:
				if p.distance_squared_to(w.body.transform.origin) < 144.0 and _check_pair(v, w, MIN_CRASH_SPEED, 0.0):
					break
			if v.crashed:
				continue
		if (i + _tick) % 4 != 0 or n_ai >= MAX_AI_AI_ACTIVE or p.distance_to(viewer) > AI_AI_RANGE or v.ghost_time > 0.0:
			continue
		for j in range(list.size()):
			var o := list[j]
			if j == i or o.crashed or o.ghost_time > 0.0 or o.path == v.path or v.is_cyclist or o.is_cyclist:
				continue
			# Boxes must overlap by 0.25 m: mirrors brushing in adjacent lanes is not a crash.
			if p.distance_squared_to(o.body.transform.origin) < 144.0 and _check_pair(v, o, AI_AI_CRASH_SPEED, -0.25):
				n_ai += 2
				break


func _check_pair(a: TrafficManager.AIVehicle, b: TrafficManager.AIVehicle, min_speed: float, margin: float) -> bool:
	var hit := _obb_contact(a.body.transform.origin, -a.body.transform.basis.z, a.half_len, a.half_wid,
		b.body.transform.origin, -b.body.transform.basis.z, b.half_len, b.half_wid, margin)
	return not hit.is_empty() and _vehicle_contact(a, b, hit["point"], hit["normal"], min_speed)


func _grip() -> float:
	var wet := engine9.weather_ctrl.road_wetness if engine9 != null and engine9.weather_ctrl != null else 0.0
	return lerpf(0.74, 0.46, clampf(wet, 0.0, 1.0))


func _ground_y(rec: CrashRecord, x: float, z: float) -> float:
	## Rendered road height: nearest baked lane point, corrected by the DEM slope between it and (x, z).
	var c := rec.ground_center
	if rec.ground.is_empty() and c == Vector3.ZERO or Vector2(x - c.x, z - c.z).length() > 25.0:
		rec.ground_center = Vector3(x, 0.0, z)
		rec.ground = traffic.road_points_near(rec.ground_center, 40.0)
	var dem := world_data.sample_height(x, z)
	var best := INF
	var near := Vector3.ZERO
	for p in rec.ground:
		var d2 := (p.x - x) * (p.x - x) + (p.z - z) * (p.z - z)
		if d2 < best:
			best = d2
			near = p
	if best > 15.0 * 15.0:
		return dem + 0.06
	var y := near.y + clampf(dem - world_data.sample_height(near.x, near.z), -0.8, 0.8)
	if rec.curb_line < INF:
		# Past the curb: 0.14 m up onto the verge & sidewalk, then down to the lawn, which is drawn 0.16 m below the DEM.
		var past := sqrt(best) - rec.curb_line
		y += 0.14 * smoothstep(0.30, 0.55, past) - (0.33 * smoothstep(3.2, 3.9, past) if rec.lawn else 0.0)
	return y


func _slide(rec: CrashRecord, delta: float) -> void:
	var v := rec.v
	var body := v.body
	rec.wall_time = maxf(0.0, rec.wall_time - delta)
	# Heavy commercial chassis (box trucks, 40-ft buses) have lower locked-tire scrub coefficient & heavier spring settling.
	var heavy_frac := clampf((v.mass - 3000.0) / 11500.0, 0.0, 1.0)
	var decel := _grip() * lerpf(1.0, 0.84, heavy_frac) * GRAVITY
	var inertia_ratio := _yaw_inertia(1.0, v.half_len, v.half_wid)
	rec.vel = rec.vel.move_toward(Vector3.ZERO, decel * delta)
	rec.ang = move_toward(rec.ang, 0.0, decel * v.half_len * 0.62 / inertia_ratio * delta)
	v.cur_speed = rec.vel.length()
	rec.yaw += rec.ang * delta

	# Suspension settles at ~1.6 Hz for sedans and ~1.3 Hz with heavier roll/pitch inertia for buses/trucks.
	var susp_k := lerpf(100.0, 68.0, heavy_frac)
	var susp_c := lerpf(6.5, 5.4, heavy_frac)
	rec.tilt_vel += (-rec.tilt * susp_k - rec.tilt_vel * susp_c) * delta
	rec.tilt += rec.tilt_vel * delta
	if v.is_cyclist:
		rec.tip = move_toward(rec.tip, 1.42, 3.4 * delta)

	var pos := body.position
	var wb := v.half_len * 0.62
	var fwd := Vector3(-sin(rec.yaw), 0.0, -cos(rec.yaw))
	var hf := _ground_y(rec, pos.x + fwd.x * wb, pos.z + fwd.z * wb)
	var hr := _ground_y(rec, pos.x - fwd.x * wb, pos.z - fwd.z * wb)
	var lift := absf(rec.tilt.y) * v.half_wid * 0.5 + absf(rec.tilt.x) * wb * 0.5 + sin(rec.tip) * v.half_wid
	var sag := rec.dmg.sag.move_toward(rec.dmg.sag_goal, 0.5 * delta)
	rec.dmg.sag = sag
	pos.y = lerpf(pos.y, (hf + hr) * 0.5 + lift - sag.z, clampf(delta * 14.0, 0.0, 1.0))
	body.transform = Transform3D(Basis.from_euler(Vector3(atan2(hf - hr, 2.0 * wb) + rec.tilt.x + sag.x, rec.yaw, rec.tilt.y + rec.tip + sag.y)), pos)
	if not rec.dmg.wheels_off.is_empty() and rec.vel.length() > 2.0:
		var c := rec.dmg.wheels_off[0]
		var ax: Vector3 = rec.dmg.spec["wheel"]
		var hub := body.global_transform * Vector3((v.half_wid - 0.2) * (-1.0 if c % 2 == 0 else 1.0), 0.05, ax.x if c < 2 else ax.y)
		_scrape.spray(Vector3(hub.x, pos.y + 0.03, hub.z), -rec.vel.normalized() * 1.6, delta * minf(rec.vel.length(), 12.0) * 16.0, pos.y, _rng)

	var motion := rec.vel * delta
	for _bounce in range(3):
		if motion.length() < 0.0001:
			break
		var col := body.move_and_collide(motion, false, 0.01)
		if col == null:
			break
		motion = _slide_hit(rec, col)
	if absf(body.position.y - pos.y) > 0.001:
		body.position.y = pos.y

	_lay_rubber(rec)
	if rec.vel.length() < 0.06 and absf(rec.ang) < 0.04 and rec.tilt.length() + rec.tilt_vel.length() < 0.01 and sag == rec.dmg.sag_goal and (not v.is_cyclist or rec.tip >= 1.42):
		rec.asleep = true
		rec.vel = Vector3.ZERO
		rec.ang = 0.0
		v.cur_speed = 0.0
		if rec.skid != null:
			rec.skid.commit()


func _slide_hit(rec: CrashRecord, col: KinematicCollision3D) -> Vector3:
	## Resolve one contact of a sliding vehicle; returns the motion still to apply this tick.
	var other := col.get_collider()
	var n := _flat(col.get_normal())      # points at us
	if n.length() < 0.3:
		return Vector3.ZERO
	n = n.normalized()
	var rest := _flat(col.get_remainder())
	if engine9 != null and other == engine9:
		_engine9_contact(rec.v, col.get_position(), n, engine9.get_planar_velocity())
		return Vector3.ZERO
	var hit := traffic.find_vehicle(other)
	# Heavy trucks/buses and multi-vehicle pileups transfer momentum even on lower-speed secondary shoves.
	var secondary_min := 1.4 if (rec.v.mass >= HEAVY_KG or (hit != null and hit.crashed)) else MIN_CRASH_SPEED
	if hit != null and _vehicle_contact(rec.v, hit, col.get_position(), -n, secondary_min):
		return Vector3.ZERO
	if hit == null and other is AnimatableBody3D:
		rec.v.body.add_collision_exception_with(other as AnimatableBody3D)    # pedestrians & cyclists get out of the way
		return rest
	# A wreck that still has the speed for it cuts a pole or post off and slides on through
	if other is StaticBody3D and ((other as StaticBody3D).collision_layer & 16) != 0 and not rec.v.is_cyclist and _shear_pole(rec, col, n):
		return Vector3.ZERO    # its collider goes at the end of this tick
	# Building, pole, parked vehicle or a driver we only nudged: bounce off.
	rec.wall_normal = n
	rec.wall_time = 0.15
	var v := rec.v
	var r := _flat(col.get_position() - v.body.global_position)
	var res := solve_impact(v.mass, _yaw_inertia(v.mass, v.half_len, v.half_wid), r, rec.vel, rec.ang,
		0.0, 0.0, Vector3.ZERO, Vector3.ZERO, 0.0, -n, 0.18, 0.4)
	if not res.is_empty():
		var travel := rec.vel
		_kick(rec, res["dva"], res["dwa"])
		var closing: float = res["closing"]
		if closing > WALL_BREACH_SPEED and _clock - rec.last_hit > 0.2:
			var at := col.get_position()
			var patch := 0.4
			var building := _is_building_wall(other, col.get_normal()) and not v.is_cyclist
			if building:
				var face := _hull_contact(v.body.global_position, -v.body.global_transform.basis.z, v.half_len, v.half_wid, at, n)
				at = face["point"]
				patch = face["patch"]
			_damage(rec, at, n, clampf(closing / 15.0, 0.0, 1.0), patch, closing, (res["dva"] as Vector3).length(), false)
			if building and _clock - rec.last_wall > WRECK_BREACH_COOLDOWN:
				_wreck_hits_building(rec, at, n, travel, closing)
	return rest.slide(n)


## break_street_prop() knows how fast each weight has to go. False = the pole/fixture stands and stops the wreck.
func _shear_pole(rec: CrashRecord, col: KinematicCollision3D, n: Vector3) -> bool:
	var node := col.get_collider_shape() as CollisionShape3D
	if node == null or not is_inside_tree():
		return false
	var cyl := node.shape as CylinderShape3D
	var box := node.shape as BoxShape3D
	if cyl == null and box == null:
		return false
	var half_h := cyl.height * 0.5 if cyl != null else box.size.y * 0.5
	var closing := maxf(rec.vel.dot(-n), 0.0)
	var res := break_street_prop(node.global_position - node.global_transform.basis.y * half_h, rec.vel, rec.v.mass)
	if not bool(res["broken"]):
		return false
	node.set_deferred("disabled", true)
	var kept: float = res["kept"]
	if kept < 1.0:
		var lost := rec.vel * (kept - 1.0)
		_kick(rec, lost, 0.0)
		if res["kind"] != "sign" and res["kind"] != "fence":
			_damage(rec, col.get_position(), n, clampf(closing / 15.0, 0.0, 1.0), 0.3, closing, lost.length(), false)
	return true


# --- Skid marks -------------------------------------------------------------------------------------------------

func _wheel_points(v: TrafficManager.AIVehicle, pos: Vector3, yaw: float) -> PackedVector3Array:
	var f := Vector3(-sin(yaw), 0.0, -cos(yaw)) * v.half_len * 0.62
	var s := Vector3(cos(yaw), 0.0, -sin(yaw)) * v.half_wid * 0.82
	return PackedVector3Array([pos + f - s, pos + f + s, pos - f - s, pos - f + s])


func _make_skid(rec: CrashRecord) -> void:
	rec.skid = SkidMarks.new()
	rec.skid.name = "SkidMarks"
	rec.skid.material_override = _skid_mat
	rec.skid.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	rec.skid.visibility_range_end = 220.0
	add_child(rec.skid)


func _lay_rubber(rec: CrashRecord) -> void:
	if rec.v.is_cyclist:
		return
	var pts := _wheel_points(rec.v, rec.v.body.position, rec.yaw)
	if rec.wheel_last.is_empty():
		rec.wheel_last = pts
		return
	var step := 0.0
	for k in range(4):
		step = maxf(step, _flat(pts[k] - rec.wheel_last[k]).length())
	if step < 0.22:
		return
	if rec.skid == null:
		_make_skid(rec)
	var alpha := clampf(rec.vel.length() * 0.16 + absf(rec.ang) * 0.2, 0.15, 0.85)
	_rubber_step(rec, pts, rec.skid_alpha, alpha)
	rec.skid_alpha = alpha
	if _tick % 3 == 0:
		rec.skid.commit()


func _rubber_step(rec: CrashRecord, pts: PackedVector3Array, alpha_a: float, alpha_b: float) -> void:
	var width := 0.27 if rec.v.is_bus else 0.19
	for k in range(4):
		pts[k].y = _ground_y(rec, pts[k].x, pts[k].z) + 0.018
		if rec.wheel_last[k].y == 0.0 or alpha_a <= 0.0:
			rec.wheel_last[k].y = _ground_y(rec, rec.wheel_last[k].x, rec.wheel_last[k].z) + 0.018
		rec.skid.add_segment(rec.wheel_last[k], pts[k], width, alpha_a, alpha_b)
	rec.wheel_last = pts


func _paint_slide(rec: CrashRecord, from: Vector3, from_yaw: float, to: Vector3, to_yaw: float) -> void:
	## Skid marks for a slide that already happened.
	if rec.skid == null:
		_make_skid(rec)
	rec.wheel_last = _wheel_points(rec.v, _flat(from), from_yaw)
	var steps := maxi(6, int(from.distance_to(to) / 0.5))
	var prev := 0.0
	for i in range(1, steps + 1):
		var t := float(i) / float(steps)
		var a := minf(t * 2.5, 1.0) * 0.8
		_rubber_step(rec, _wheel_points(rec.v, _flat(from.lerp(to, t)), lerp_angle(from_yaw, to_yaw, t * t)), prev, a)
		prev = a
	rec.skid.commit()


# --- MVC scenes -------------------------------------------------------------------------------------------------

func _site_active(site: int) -> bool:
	for rec in records:
		if rec.site == site:
			return true
	return false


func _clear_site(site: int) -> void:
	for rec in records.duplicate():
		if rec.site == site:
			_end_crash(rec)


func _model_list(model: String) -> Array:
	return [V10 + model + ".glb", "res://assets_v4/car_tesla_y.glb", "res://assets_v4/car_green_subaru.glb"]


func _stage_scene(site: int) -> Dictionary:
	var s: Dictionary = MVC_SITES[site]
	var a := traffic.create_wreck(_model_list(s["a"]))
	var b := traffic.create_wreck(_model_list(s["b"]))
	if a == null or b == null:
		return {}
	# Give staged MVC wrecks rich contrasting PNW metallic clearcoat paints + opaque dark privacy glass!
	_style_wreck_materials(a.body, Color(0.05, 0.16, 0.09))   # Deep PNW Forest Green SUV
	_style_wreck_materials(b.body, Color(0.11, 0.21, 0.35))   # Metallic Slate Blue Sedan
	var p2: Vector2 = s["pos"]
	var center := Vector3(p2.x, world_data.sample_height(p2.x, p2.y), p2.y)
	# Nobody drives through a scene that is being staged.
	for v in traffic.vehicles:
		if not v.crashed and _flat(v.body.position - center).length() < 13.0:
			traffic.recover_vehicle(v, center)

	var ra := _begin_crash(a)
	var rb := _begin_crash(b)
	for rec: CrashRecord in [ra, rb]:
		rec.site = site
		rec.vel = Vector3.ZERO
	var fwd_a := Basis(Vector3.UP, float(s["yaw_a"])) * Vector3.FORWARD
	var fwd_b := Basis(Vector3.UP, float(s["yaw_b"])) * Vector3.FORWARD
	ra.yaw = float(s["yaw_a"]) + float(s["rest_a"])
	rb.yaw = float(s["yaw_b"]) + float(s["rest_b"])
	var pos_b := center + fwd_a * 1.2
	var basis_a := Basis(Vector3.UP, ra.yaw)
	var basis_b := Basis(Vector3.UP, rb.yaw)
	var hit: Vector2 = s["hit_b"]
	# T-bones: hit whichever side actually faces the bullet vehicle.
	if absf(hit.x) >= 1.0 and (basis_b * Vector3(hit.x, 0.0, 0.0)).dot(fwd_a) > 0.0:
		hit.x = -hit.x
	var contact := pos_b + basis_b * Vector3(hit.x * b.half_wid, 0.0, hit.y * b.half_len)
	var pos_a := contact - basis_a * Vector3(0.0, 0.0, -(a.half_len - 0.34))
	_rest_pose(ra, pos_a)
	_rest_pose(rb, pos_b)

	var push := float(s["push"])
	_paint_slide(ra, pos_a - fwd_a * (push + 9.0), float(s["yaw_a"]), pos_a, ra.yaw)
	_paint_slide(rb, pos_b - fwd_a * push - fwd_b * 2.5, float(s["yaw_b"]), pos_b, rb.yaw)

	var ground := _ground_y(rb, contact.x, contact.z)
	var at := Vector3(contact.x, ground + 0.72, contact.z)
	_queue_dent(ra, at, -(basis_a * Vector3.FORWARD), 0.72, 0.6)
	_queue_dent(rb, at, basis_a * Vector3.FORWARD, 0.66, 0.6)
	_spawn_debris(rb, at, fwd_a * 2.0, 0.85, ground, true)
	_spawn_debris(rb, at - fwd_a * push, fwd_a * 1.5, 0.45, ground, true)
	_arm_door(rb, s["address"], ra)
	_dress_mvc(ra, rb, pos_a, hit)
	var info := {"pos": Vector3(center.x, ground, center.z), "address": s["address"], "desc": s["desc"], "index": site}
	mvc_scene_spawned.emit(info)
	return info


func _rest_pose(rec: CrashRecord, pos: Vector3) -> void:
	var wb := rec.v.half_len * 0.62
	var f := Basis(Vector3.UP, rec.yaw) * Vector3.FORWARD
	var hf := _ground_y(rec, pos.x + f.x * wb, pos.z + f.z * wb)
	var hr := _ground_y(rec, pos.x - f.x * wb, pos.z - f.z * wb)
	var sag := rec.dmg.sag
	rec.v.body.transform = Transform3D(Basis.from_euler(Vector3(atan2(hf - hr, 2.0 * wb) + sag.x, rec.yaw, sag.y)), Vector3(pos.x, (hf + hr) * 0.5 - sag.z, pos.z))
	rec.asleep = true


# --- Vehicle into building --------------------------------------------------------------------------------------

static func _is_building_wall(body: Object, normal: Vector3) -> bool:
	## Static only: the bay doors & pedestrians are AnimatableBody3D and a breach drawn on them would hang in the air.
	return body is StaticBody3D and ((body as StaticBody3D).collision_layer & BUILDING_LAYER) != 0 and absf(normal.y) <= MAX_WALL_NORMAL_Y


static func _hull_contact(pos: Vector3, fwd: Vector3, half_len: float, half_wid: float, at: Vector3, n: Vector3) -> Dictionary:
	## Where a hull meets a flat wall: {point, patch = half width of the dent, width = metres of wall it takes out}. The
	## physics contact of two flat faces is an arbitrary corner, so square hits are centred on the bumper or the doors.
	var right := fwd.cross(Vector3.UP)
	var along := fwd.dot(n)
	var across := right.dot(n)
	var point := at
	var patch := 0.4
	var width := half_wid * 2.0
	if absf(along) > 0.94:
		point = pos - fwd * signf(along) * half_len
		patch = half_wid * 0.85
	elif absf(across) > 0.94:
		point = pos - right * signf(across) * half_wid
		patch = 0.6
		width = minf(half_len * 1.5, 3.8)
	point += n * (at - point).dot(n)
	point.y = at.y
	return {"point": point, "patch": patch, "width": width}


static func _breach_severity(speed: float) -> float:
	return clampf((speed - 3.5) / 14.0, 0.25, 1.0)


func _wreck_hits_building(rec: CrashRecord, at: Vector3, n: Vector3, travel: Vector3, speed: float) -> void:
	rec.last_wall = _clock
	var v := rec.v
	var ground := _ground_y(rec, at.x, at.z)
	var face := _hull_contact(v.body.global_position, -v.body.global_transform.basis.z, v.half_len, v.half_wid, at, n)
	var severity := _breach_severity(speed)
	_breach_wall(Vector3(at.x, ground, at.z), n, travel, face["width"], v.height, speed, severity, rec)
	if severity > STEAM_THRESHOLD and rec.steam == null:
		_start_plume(rec)


func _breach_wall(base: Vector3, n: Vector3, travel: Vector3, width: float, height: float, speed: float, severity: float,
		rec: CrashRecord) -> Dictionary:
	## A live impact. base = wall face at ground level. rec is null for Engine 9.
	var opened := _punch_structure(base, n, travel, width, height, speed)
	_add_scar(base, n, width, height, severity, speed, opened, rec, false)
	var mid := base + Vector3.UP * minf(1.1, height * 0.5)
	_gypsum_cloud(mid + n * 0.3, n, width, severity)
	_play("structure", mid, lerpf(0.0, 10.0, severity), _rng.randf_range(0.88, 1.06))
	var info := {
		"pos": mid, "normal": n, "speed_mps": speed, "severity": severity, "engine9": rec == null,
		"breached": opened["breached"], "address": world_data.find_nearest_street(mid.x, mid.z),
	}
	building_impact_occurred.emit(info)
	building_impact_severe.emit(mid, speed, rec == null)
	return info


func _punch_structure(base: Vector3, n: Vector3, travel: Vector3, width: float, height: float, speed: float) -> Dictionary:
	## Ask the destructible manager for a real hole. Returns {breached, width, center}.
	var out := {"breached": false, "width": width, "center": base}
	if not is_instance_valid(_destructible_mgr) or not _destructible_mgr.has_method(PUNCH):
		return out
	var heading := _flat(travel).normalized()
	if heading.dot(-n) < 0.35:
		heading = -n         # a scrape along the wall still breaks inwards
	var hit := base + Vector3.UP * minf(0.9, height * 0.5)
	var res: Variant
	# Both forms exist: (pos, dir, speed) and (pos, dir, vehicle width, vehicle height, speed).
	if _destructible_mgr.get_method_argument_count(PUNCH) >= 5:
		res = _destructible_mgr.call(PUNCH, hit, heading, width, height, speed)
	else:
		res = _destructible_mgr.call(PUNCH, hit, heading, speed)
	if res is Dictionary:
		var d: Dictionary = res
		var hole := float(d.get("breach_width_m", width))
		# "ok" with no width means rubble only, e.g. a furnished shop front.
		out["breached"] = bool(d.get("breached", d.get("ok", true))) and hole > 0.1
		if out["breached"]:
			out["width"] = maxf(width, hole)
			var c: Vector3 = d.get("breach_pos", base)
			var slide := _flat(c - base)
			slide -= n * slide.dot(n)
			if slide.length() < 3.0:
				out["center"] = base + slide
	else:
		out["breached"] = res == null or bool(res)
	return out


func _probe_engine9_walls(delta: float) -> void:
	## Engine 9 moves itself and loses its speed in the same tick it touches a wall, so look a little ahead of the bumper.
	_e9_wall_cool = maxf(0.0, _e9_wall_cool - delta)
	if engine9 == null or not engine9.is_inside_tree() or not is_inside_tree():
		return
	var pos := engine9.global_position
	var now := engine9.get_planar_velocity()
	var vel := now
	# It also ticks before this node: after a hit the probe missed, last tick's velocity is the impact velocity.
	if _e9_last_vel.length() > now.length() and pos.distance_to(_e9_last_pos) < 2.0:
		vel = _e9_last_vel
	_e9_last_vel = now
	_e9_last_pos = pos
	_parked_cool = maxf(0.0, _parked_cool - delta)
	if vel.length() < 4.0:
		return
	var fwd := _flat(-engine9.global_transform.basis.z).normalized()
	var right := fwd.cross(Vector3.UP)
	var dir := fwd * (1.0 if vel.dot(fwd) >= 0.0 else -1.0)
	var reach := 1.3 + vel.length() * delta * 1.5
	_probe_parked(pos, vel, dir, right, reach)
	if _e9_wall_cool > 0.0 or vel.length() <= E9_PROBE_SPEED:
		return
	var space := get_world_3d().direct_space_state
	var best := INF
	var n := Vector3.ZERO
	var hits: Array[Vector3] = []
	for k in range(5):
		var from := pos + Vector3.UP * 1.0 + dir * (Engine9Controller.HULL_HALF_LEN - 1.0) + right * (float(k - 2) * 0.5 * Engine9Controller.HULL_HALF_WID)
		var q := PhysicsRayQueryParameters3D.create(from, from + dir * reach, BUILDING_LAYER, [engine9.get_rid()])
		var hit := space.intersect_ray(q)
		if hit.is_empty() or not _is_building_wall(hit["collider"], hit["normal"]):
			continue
		var d := from.distance_to(hit["position"])
		if d < best - 0.4:
			hits.clear()
		if d < best:
			best = d
			n = _flat(hit["normal"]).normalized()
		if d < best + 0.4:
			hits.append(hit["position"])
	if hits.is_empty():
		return
	var closing := -vel.dot(n)
	if closing <= E9_BREACH_SPEED:
		return
	_e9_wall_cool = E9_BREACH_COOLDOWN
	var at := Vector3.ZERO
	for h in hits:
		at += h / float(hits.size())
	var severity := _breach_severity(closing)
	var base := Vector3(at.x, pos.y, at.z)
	var width := minf(Engine9Controller.HULL_HALF_WID * 2.0 * maxf(absf(dir.dot(n)), 0.7), 2.6)
	var info := _breach_wall(base, n, vel, width, 2.9, closing, severity, null)
	# An opened wall no longer stops the rig, so take the momentum here; a solid one stops it on its own.
	var loss := minf(closing * (0.42 if info["breached"] else 0.12), maxf(0.0, -now.dot(n)))
	engine9.apply_crash_impulse(n * loss, 0.0, severity)
	var mid: Vector3 = info["pos"]
	_dispatch_engine9_impulse(n * loss, 0.0, mid, severity, "building_wall", E9_BUILDING_KG, 0.55 * severity)
	_burst(mid + n * 0.2, n * closing * 0.5, severity)
	_play("crash" if severity > 0.3 else "crunch", mid, lerpf(-4.0, 6.0, severity), _rng.randf_range(0.82, 0.95))
	_play("glass", mid, lerpf(-9.0, 1.0, severity), _rng.randf_range(0.92, 1.1))
	if engine9.audio_mgr != null:
		engine9.audio_mgr.play_collision_bump(0.4 + 0.6 * severity)
	engine9.apply_crash_damage(closing, mid, n, E9_BUILDING_KG, "BUILDING")


# --- Breach visuals ---------------------------------------------------------------------------------------------

func _update_scars(viewer: Vector3, delta: float) -> void:
	for scar in _scars.duplicate():
		scar.rubble.step(delta)
		if scar.rec != null:
			continue
		scar.unseen = scar.unseen + delta if viewer.distance_to(scar.node.global_position) > CLEANUP_DIST else 0.0
		if scar.unseen > CLEANUP_TIME:
			_free_scar(scar)


func _free_scar(scar: WallScar) -> void:
	_scars.erase(scar)
	scar.node.queue_free()
	scar.rubble.queue_free()


func _add_scar(base: Vector3, n: Vector3, width: float, height: float, severity: float, speed: float, opened: Dictionary,
		rec: CrashRecord, staged: bool) -> void:
	if _scars.size() >= MAX_SCARS:
		for old in _scars:
			if old.rec == null or old.rec.site < 0:
				_free_scar(old)
				break
	var open: bool = opened["breached"]
	var w := clampf(float(opened["width"]) + 0.35, 1.8, 4.2)
	var h := clampf(height * 0.82 + 0.35, 1.5, 2.6)
	var scar := WallScar.new()
	scar.rec = rec
	scar.node = Node3D.new()
	scar.node.name = "WallBreach"
	add_child(scar.node)
	scar.node.global_transform = Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), opened["center"])
	_build_breach_frame(scar.node, w, h, open)

	# Projected, so it lies on the rendered facade even where that is not exactly on the collider.
	var cracks := Decal.new()
	cracks.name = "WallCracks"
	cracks.texture_albedo = _crack_tex[1 if open else 0]
	cracks.size = Vector3(w * 2.0, 1.2, h * 2.0)
	cracks.transform = Transform3D(Basis(Vector3.RIGHT, Vector3(0.0, 0.0, 1.0), Vector3.DOWN), Vector3(0.0, h * 0.5, 0.0))
	cracks.normal_fade = 0.4              # not on the ground or the vehicle's flanks
	cracks.cull_mask = 1 | 8              # not on Engine 9 (layer 2)
	cracks.distance_fade_enabled = true
	cracks.distance_fade_begin = 90.0
	cracks.distance_fade_length = 30.0
	scar.node.add_child(cracks)

	if staged:
		var haze := _plume(18, 5.0, Color(0.86, 0.84, 0.79, 0.26), Vector2(1.0, 2.8), Vector2(0.15, 0.55))
		haze.name = "GypsumHaze"
		haze.emission_box_extents = Vector3(w * 0.5, 0.35, 0.3)
		haze.position = Vector3(0.0, 0.7, 0.45)
		scar.node.add_child(haze)
	scar.rubble = BrickDebrisField.new()
	add_child(scar.rubble)
	var clear_half := rec.v.half_wid + 0.1 if staged else 0.0
	scar.rubble.build_rubble(opened["center"], n, w, h, severity, speed, staged, clear_half, _rubble_meshes, _rng)
	_scars.append(scar)


func _build_breach_frame(parent: Node3D, w: float, h: float, open: bool) -> void:
	## Local space: X along the wall, Y up, Z out of it. Broken masonry lip, loose bricks & snapped studs; a dark void fills
	## the middle unless there is a real hole behind it.
	const SIDES := 26
	var mid := Vector3(0.0, h * 0.5, 0.0)
	var inner := PackedVector3Array()
	var outer := PackedVector3Array()
	for i in range(SIDES):
		var a := TAU * float(i) / float(SIDES)
		# Between an ellipse and a rectangle, with every other point bitten back.
		var d := Vector2(signf(cos(a)) * pow(absf(cos(a)), 0.62), signf(sin(a)) * pow(absf(sin(a)), 0.62))
		var bite := _rng.randf_range(0.80, 0.92) if i % 2 == 0 else _rng.randf_range(0.97, 1.10)
		var p := mid + Vector3(d.x * w * 0.5, d.y * h * 0.5, 0.0) * bite
		var q := mid + (p - mid) * _rng.randf_range(1.08, 1.22)
		p.y = maxf(p.y, 0.0)
		q.y = maxf(q.y, 0.0)
		inner.append(p + Vector3(0.0, 0.0, _rng.randf_range(0.04, 0.13)))
		outer.append(q + Vector3(0.0, 0.0, 0.012))
	var soup := Soup.new()
	var brick := Color(0.46, 0.19, 0.13)
	var mortar := Color(0.56, 0.54, 0.50)
	var gypsum := Color(0.84, 0.82, 0.77)
	var wood := Color(0.62, 0.45, 0.28)
	for i in range(SIDES):
		var j := (i + 1) % SIDES
		var tone := (brick if _rng.randf() < 0.55 else (mortar if _rng.randf() < 0.6 else gypsum)).darkened(_rng.randf_range(0.0, 0.3))
		soup.quad(inner[i], inner[j], outer[j], outer[i], Vector3.BACK, tone)
		var deep := Vector3(0.0, 0.0, -0.22)
		soup.quad(inner[i], inner[j], Vector3(inner[j].x, inner[j].y, 0.0) + deep, Vector3(inner[i].x, inner[i].y, 0.0) + deep,
			mid - inner[i], tone.darkened(0.35))
		if inner[i].y > 0.12 and _rng.randf() < 0.8:
			var turn := Basis.from_euler(Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(-0.6, 0.6), _rng.randf_range(-0.35, 0.35)))
			soup.box(Transform3D(turn, inner[i]), Vector3(0.20, 0.065, 0.10) * _rng.randf_range(0.7, 1.1), brick.darkened(_rng.randf_range(0.0, 0.35)))
	# 2x6 studs at 0.4 m: a stub hanging from the top, another on the sill, both pushed in at the broken end.
	var n_studs := int(w / 0.4)
	for i in range(n_studs):
		var x := (float(i) + 0.5) / float(n_studs) * w * 0.86 - w * 0.43
		for top: bool in [true, false]:
			var length := _rng.randf_range(0.30, 0.85) if top else _rng.randf_range(0.10, 0.38)
			var lean := Basis.from_euler(Vector3(_rng.randf_range(0.05, 0.5) * (1.0 if top else -1.0), 0.0, _rng.randf_range(-0.2, 0.2)))
			var root := Vector3(x, h * 0.93 if top else 0.02, -0.02)
			var down := lean * (Vector3.DOWN if top else Vector3.UP)
			var tone := wood.darkened(_rng.randf_range(0.0, 0.3))
			soup.box(Transform3D(lean, root + down * length * 0.5), Vector3(0.038, length, 0.10), tone)
			for _k in range(2):     # splinters past the break
				var spike := lean * Basis.from_euler(Vector3(_rng.randf_range(-0.2, 0.2), 0.0, _rng.randf_range(-0.25, 0.25)))
				soup.box(Transform3D(spike, root + down * (length + 0.06) + Vector3(_rng.randf_range(-0.012, 0.012), 0.0, 0.0)), Vector3(0.010, 0.2, 0.018), tone.lightened(0.2))
	var frame := MeshInstance3D.new()
	frame.name = "BreachFrame"
	frame.mesh = soup.mesh()
	frame.material_override = _frame_mat
	frame.visibility_range_end = 160.0
	parent.add_child(frame)
	if open:
		return
	var dark := Soup.new()
	for i in range(SIDES):
		var j := (i + 1) % SIDES
		var a := Vector3(inner[i].x, inner[i].y, 0.02)
		var b := Vector3(inner[j].x, inner[j].y, 0.02)
		var c := mid + Vector3(0.0, 0.0, 0.02)
		dark.quad(c, a, (a + b) * 0.5, b, Vector3.BACK, Color.WHITE)
	var hole := MeshInstance3D.new()
	hole.name = "BreachVoid"
	hole.mesh = dark.mesh()
	hole.material_override = _void_mat
	hole.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	hole.visibility_range_end = 160.0
	parent.add_child(hole)


func _gypsum_cloud(at: Vector3, n: Vector3, width: float, severity: float) -> void:
	## A fast jet of plaster dust out of the hole and a slow, big cloud behind it. Both free themselves.
	var side := Vector3.UP.cross(n).abs() * width * 0.45
	for slow: bool in [false, true]:
		var e := _plume(int(lerpf(24.0, 60.0, severity)), 4.8 if slow else 2.2, Color(0.88, 0.85, 0.79, 0.42 if slow else 0.58),
			Vector2(1.6, 4.4) if slow else Vector2(0.8, 2.4), Vector2(0.4, 1.6) if slow else Vector2(1.5, lerpf(3.0, 7.0, severity)))
		e.emission_box_extents = side + Vector3(0.1, 0.7, 0.1)
		e.direction = (n + Vector3.UP * (0.5 if slow else 0.15)).normalized()
		e.spread = 50.0 if slow else 32.0
		e.damping_min = 0.6
		e.damping_max = 1.8
		e.gravity = Vector3(0.15, 0.12, 0.05)
		e.one_shot = true
		e.explosiveness = 0.7 if slow else 0.94
		e.emitting = false
		add_child(e)
		e.global_position = at
		e.finished.connect(e.queue_free)
		e.restart()


func _build_breach_resources() -> void:
	if not _rubble_meshes.is_empty():
		return
	for spec: Array in [[Vector3(0.20, 0.066, 0.10), 0.92], [Vector3(0.24, 0.12, 0.19), 0.96], [Vector3(0.36, 0.016, 0.26), 0.9], [Vector3(0.52, 0.040, 0.06), 0.85]]:
		var m := StandardMaterial3D.new()
		m.vertex_color_use_as_albedo = true
		m.roughness = spec[1]
		var bm := BoxMesh.new()
		bm.size = spec[0]
		bm.material = m
		_rubble_meshes.append(bm)
	_rubble_meshes.append(_glass_mesh)
	_frame_mat = StandardMaterial3D.new()
	_frame_mat.vertex_color_use_as_albedo = true
	_frame_mat.roughness = 0.94
	_frame_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_void_mat = StandardMaterial3D.new()
	_void_mat.albedo_color = Color(0.012, 0.011, 0.010)
	_void_mat.roughness = 1.0
	_void_mat.metallic_specular = 0.0
	_void_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	var rng := RandomNumberGenerator.new()
	rng.seed = 1706
	for open: bool in [false, true]:
		var img := Image.create_empty(256, 256, false, Image.FORMAT_RGBA8)
		img.fill(Color(0.05, 0.045, 0.04, 0.0))
		if not open:
			var phase := rng.randf() * TAU
			for y in range(56, 200):
				for x in range(56, 200):
					var p := Vector2(x - 128, y - 128) / 128.0
					var a := p.angle()
					var edge := 0.44 + 0.035 * sin(a * 7.0 + phase) + 0.03 * sin(a * 13.0 + phase * 2.0) + 0.02 * sin(a * 23.0)
					var r := pow(pow(absf(p.x), 3.0) + pow(absf(p.y), 3.0), 1.0 / 3.0)
					if r < edge:
						img.set_pixel(x, y, Color(0.012, 0.011, 0.010, 0.97))
		# Cracks run outwards from the rim, fork and thin out.
		for c in range(26):
			var a := TAU * (float(c) + rng.randf_range(-0.3, 0.3)) / 26.0
			_draw_crack(img, rng, Vector2(128, 128) + Vector2.from_angle(a) * 52.0, a, rng.randf_range(28.0, 70.0), 2.4, 1)
		img.generate_mipmaps()
		_crack_tex.append(ImageTexture.create_from_image(img))


func _draw_crack(img: Image, rng: RandomNumberGenerator, from: Vector2, heading: float, length: float, thick: float, forks: int) -> void:
	var p := from
	var a := heading
	var run := 0.0
	while run < length:
		if fmod(run, 6.0) < 1.0:
			a = heading + rng.randf_range(-0.65, 0.65)
		p += Vector2.from_angle(a)
		run += 1.0
		var left := 1.0 - run / length
		var r := ceili(thick * 0.5 * left)
		for dx in range(-r + 1, r + 1):
			for dy in range(-r + 1, r + 1):
				var x := int(p.x) + dx
				var y := int(p.y) + dy
				if x >= 2 and y >= 2 and x < 254 and y < 254:
					img.set_pixel(x, y, Color(0.05, 0.045, 0.04, maxf(img.get_pixel(x, y).a, 0.35 + 0.6 * left)))
		if forks > 0 and run > length * 0.35 and rng.randf() < 0.05:
			_draw_crack(img, rng, p, heading + rng.randf_range(0.5, 1.0) * (1.0 if rng.randf() < 0.5 else -1.0), length * 0.45, thick * 0.6, forks - 1)


# --- Car into building scenes -----------------------------------------------------------------------------------

func _match_building_site(address: String) -> int:
	if address.is_empty():
		return -1
	for i in range(CAR_INTO_BLDG_SITES.size()):
		var s: Dictionary = CAR_INTO_BLDG_SITES[i]
		for known: String in [s["address"]] + (s["near"] as Array):
			if address.to_lower().begins_with(known.to_lower()):
				return i
	return -1


func _lanes_around(center: Vector3, radius: float) -> Array:
	## [lane point, unit travel direction, metres from the lane centre to the road edge] within `radius`.
	var out: Array = []
	var seen := {}
	for v in traffic.vehicles:
		if v.path == null or seen.has(v.path):
			continue
		seen[v.path] = true
		var pts := v.path.pts
		for i in range(0, pts.size(), 8):
			if Vector2(pts[i].x - center.x, pts[i].z - center.z).length() > radius + 24.0:
				continue
			for k in range(i, mini(i + 8, pts.size())):
				if Vector2(pts[k].x - center.x, pts[k].z - center.z).length() <= radius:
					var d := v.path.dirs[mini(k, v.path.dirs.size() - 1)]
					out.append([pts[k], Vector3(d.x, 0.0, d.y).normalized(), v.max_right + v.half_wid + 0.2])
	return out


func _lane_in_front(lanes: Array, wall: Vector3, n: Vector3) -> Array:
	## Nearest lane entry on the street side of a wall, or [].
	var best: Array = []
	var best_d := INF
	for lane: Array in lanes:
		var rel := _flat((lane[0] as Vector3) - wall)
		if rel.dot(n) > 2.0 and rel.length() < best_d:
			best_d = rel.length()
			best = lane
	return best


func _find_building_face(at_pos: Vector3) -> Dictionary:
	## {wall, normal} of the outside wall nearest to at_pos, favouring walls that face a street. Colliders only exist around
	## the player, so a call further away is answered from the destructible manager's footprint list.
	var lanes := _lanes_around(at_pos, SNAP_RADIUS + 40.0)
	var found := _ray_building_face(at_pos, lanes)
	return found if not found.is_empty() else _footprint_face(at_pos, lanes)


func _face_score(wall: Vector3, n: Vector3, at_pos: Vector3, lanes: Array) -> float:
	var score := _flat(wall - at_pos).length()
	var lane := _lane_in_front(lanes, wall, n)
	return score + (0.25 * _flat((lane[0] as Vector3) - wall).length() if not lane.is_empty() else 14.0)


func _ray_building_face(at_pos: Vector3, lanes: Array) -> Dictionary:
	if not is_inside_tree():
		return {}
	var space := get_world_3d().direct_space_state
	var y := world_data.sample_height(at_pos.x, at_pos.z) + 1.2
	var center := Vector3(at_pos.x, y, at_pos.z)
	# Dispatch coordinates are often the middle of a building; then look back at it from outside.
	var inside := not space.intersect_ray(PhysicsRayQueryParameters3D.create(center + Vector3.UP * 60.0, center, BUILDING_LAYER)).is_empty()
	var best := {}
	var best_score := INF
	for k in range(8):
		var dir := Vector3.FORWARD.rotated(Vector3.UP, TAU * float(k) / 8.0)
		var hit := {}
		if inside:
			var r := 3.0
			while r <= SNAP_RADIUS and hit.is_empty():
				hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(center + dir * r, center, BUILDING_LAYER))
				r += 3.0
		else:
			hit = space.intersect_ray(PhysicsRayQueryParameters3D.create(center, center + dir * SNAP_RADIUS, BUILDING_LAYER))
		if hit.is_empty() or not _is_building_wall(hit["collider"], hit["normal"]):
			continue
		var n := _flat(hit["normal"]).normalized()
		var side := Vector3.UP.cross(n)
		for shift: float in [0.0, 1.5, -1.5, 3.0, -3.0, 5.0, -5.0]:
			var wall: Vector3 = (hit["position"] as Vector3) + side * shift
			var score := _face_score(wall, n, at_pos, lanes)
			if score >= best_score or _flat(wall - at_pos).length() > SNAP_RADIUS or not _wall_is_usable(space, wall, n):
				continue
			if _vehicle_space_blocked(space, wall, n, 4 | 16):
				score += 6.0          # a tree, pole or parked car; still better than nothing
			if score < best_score:
				best_score = score
				best = {"wall": wall, "normal": n}
	return best


func _wall_is_usable(space: PhysicsDirectSpaceState3D, wall: Vector3, n: Vector3) -> bool:
	## Flat for a vehicle's width, outdoors, with room for the vehicle in front of it.
	var side := Vector3.UP.cross(n)
	for x: float in [-1.2, 0.0, 1.2]:
		var from := wall + side * x + n * 1.5
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(from, from - n * 1.7, BUILDING_LAYER))
		if hit.is_empty() or absf(from.distance_to(hit["position"]) - 1.5) > 0.12 or not _is_building_wall(hit["collider"], hit["normal"]):
			return false
	var out := wall + n * 2.5
	if not space.intersect_ray(PhysicsRayQueryParameters3D.create(out + Vector3.UP * 60.0, out, BUILDING_LAYER)).is_empty():
		return false
	return not _vehicle_space_blocked(space, wall, n, BUILDING_LAYER)


func _vehicle_space_blocked(space: PhysicsDirectSpaceState3D, wall: Vector3, n: Vector3, mask: int) -> bool:
	var box := BoxShape3D.new()
	box.size = Vector3(2.3, 1.2, 4.0)
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = box
	q.collision_mask = mask
	q.transform = Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), wall + n * 2.2)
	for hit in space.intersect_shape(q, 8):
		if traffic.find_vehicle(hit["collider"]) == null:     # AI traffic drives on
			return true
	return false


func _footprint_face(at_pos: Vector3, lanes: Array) -> Dictionary:
	if not is_instance_valid(_destructible_mgr):
		return {}
	var near: Array = []
	for key: StringName in [&"_walkins", &"_obbs"]:
		var list: Variant = _destructible_mgr.get(key)
		if not list is Array:
			continue
		for b: Array in list:
			if absf(float(b[0]) - at_pos.x) < 80.0 and absf(float(b[1]) - at_pos.z) < 80.0:
				near.append([Transform3D(Basis(Vector3.UP, float(b[4])), Vector3(float(b[0]), 0.0, float(b[1]))), float(b[2]) * 0.5, float(b[3]) * 0.5])
	var best := {}
	var best_score := INF
	for b: Array in near:
		var xf: Transform3D = b[0]
		var p := xf.affine_inverse() * _flat(at_pos)
		for f: Array in [[Vector3.RIGHT, b[1], b[2]], [Vector3.LEFT, b[1], b[2]], [Vector3.BACK, b[2], b[1]], [Vector3.FORWARD, b[2], b[1]]]:
			var room := float(f[2]) - 1.4
			if room < 0.0:
				continue
			var n: Vector3 = f[0]
			var along := n.cross(Vector3.UP).abs()
			var wall := xf * (n * float(f[1]) + along * clampf(p.dot(along), -room, room))
			var out := xf.basis * n
			if _flat(wall - at_pos).length() > SNAP_RADIUS:
				continue
			var score := _face_score(wall, out, at_pos, lanes)
			if score < best_score and not _in_footprint(near, wall + out * 1.2) and not _in_footprint(near, wall + out * 3.4):
				best_score = score
				best = {"wall": wall, "normal": out}
	return best


func _in_footprint(near: Array, p: Vector3) -> bool:
	for b: Array in near:
		var q := (b[0] as Transform3D).affine_inverse() * _flat(p)
		if absf(q.x) < float(b[1]) + 0.9 and absf(q.z) < float(b[2]) + 0.9:
			return true
	return false


func _stage_building_scene(site: int, wall: Vector3, n: Vector3, address: String, desc: String, model: String, skew: float) -> Dictionary:
	var v := traffic.create_wreck(_model_list(model))
	if v == null:
		return {}
	_style_wreck_materials(v.body, [Color(0.05, 0.16, 0.09), Color(0.11, 0.21, 0.35), Color(0.34, 0.05, 0.05), Color(0.62, 0.63, 0.64)][site % 4])
	for other in traffic.vehicles:
		if not other.crashed and _flat(other.body.position - wall).length() < 7.0:
			traffic.recover_vehicle(other, wall)
	var rec := _begin_crash(v)
	rec.site = site
	rec.vel = Vector3.ZERO

	# It left the nearest lane and kept some of its direction of travel.
	var lane := _lane_in_front(_lanes_around(wall, 45.0), wall, n)
	var along := Vector3.UP.cross(n)
	var road := wall + n * 12.0
	if not lane.is_empty():
		road = _flat(lane[0])
		rec.curb_line = lane[2]
		rec.lawn = absf((wall - road).dot(n)) - rec.curb_line - 3.2 > 2.6
		var dir: Vector3 = lane[1]
		if absf(dir.dot(along)) > 0.5:
			along *= signf(dir.dot(along))
	var fwd := (along * sin(skew) - n * cos(skew)).normalized()
	rec.yaw = atan2(-fwd.x, -fwd.z)
	var embed := _rng.randf_range(0.9, 1.15)
	var pos := _flat(wall) - fwd * (v.half_len - embed)
	_rest_pose(rec, pos)
	var run := _flat(road - pos)
	var start := pos + n * maxf(run.dot(n), 4.0) - along * 17.0
	_paint_curve(rec, start, along, pos, fwd)

	var ground := _ground_y(rec, wall.x, wall.z)
	var base := Vector3(wall.x, ground, wall.z)
	var nose := pos + fwd * v.half_len + Vector3.UP * (ground + 0.75)
	var right := fwd.cross(Vector3.UP)
	_queue_dent(rec, nose, -fwd, 0.95, 0.6)
	_queue_dent(rec, nose + right * v.half_wid * 0.65, (-fwd - right * 0.35).normalized(), 0.5, 0.35)
	# The radiator is inside the building; let the steam out where the hood leaves the wall.
	if rec.steam != null:
		rec.steam.position.z = -(v.half_len - embed - 0.35)
		rec.smoke.position.z = rec.steam.position.z + 0.2

	var speed := 14.0
	var severity := _breach_severity(speed)
	var opened := _punch_structure(base, n, fwd, v.half_wid * 2.0, v.height, speed)
	opened["center"] = base            # the scar belongs around the vehicle
	_add_scar(base, n, v.half_wid * 2.0, v.height, severity, speed, opened, rec, true)
	_spawn_debris(rec, base + n * 0.9 + Vector3.UP * 0.6, n * 2.0, 0.8, ground, true)

	_arm_door(rec, address, null, base, n)
	if _stage_damage(rec, "front", 2.4):
		# The bumper lies outside the breach, across from the door the crew works on.
		var clear_side := right * -rec.door.side
		var litter := base + n * 3.1 + clear_side * (v.half_wid + 1.3)
		_stage_front_end(rec, litter, rec.yaw - 1.1, 38.0, embed + 0.55)

	var mid := base + Vector3.UP * 0.9
	var out := n * 2.5
	var info := {
		"pos": Vector3(wall.x + out.x, _ground_y(rec, wall.x + out.x, wall.z + out.z), wall.z + out.z), "wall_pos": mid, "wall_normal": n,
		"address": address, "vehicle": v, "breached": opened["breached"], "desc": desc, "index": site,
	}
	building_impact_occurred.emit({
		"pos": mid, "normal": n, "speed_mps": speed, "severity": severity, "engine9": false, "breached": opened["breached"], "address": address,
	})
	building_impact_severe.emit(mid, speed, false)
	mvc_scene_spawned.emit(info)
	return info


func _paint_curve(rec: CrashRecord, from: Vector3, from_dir: Vector3, to: Vector3, to_dir: Vector3) -> void:
	## Skid marks along a curve that leaves the lane heading from_dir and arrives heading to_dir.
	if rec.skid == null:
		_make_skid(rec)
	var reach := from.distance_to(to) * 0.45
	var c1 := from + from_dir * reach
	var c2 := to - to_dir * reach
	rec.wheel_last = _wheel_points(rec.v, from, atan2(-from_dir.x, -from_dir.z))
	var steps := clampi(int(from.distance_to(to) / 0.45), 8, 90)
	var prev := 0.0
	var last := from
	for i in range(1, steps + 1):
		var t := float(i) / float(steps)
		var p := from.bezier_interpolate(c1, c2, to, t)
		var d := p - last
		var a := minf(t * 3.0, 1.0) * 0.85
		_rubber_step(rec, _wheel_points(rec.v, p, atan2(-d.x, -d.z)), prev, a)
		prev = a
		last = p
	rec.skid.commit()


# --- V15 progressive damage -------------------------------------------------------------------------------------

static func damage_for_speed(speed: float) -> float:
	## Damage of a first hit at this closing speed: 4 m/s = 0.35, 9 = 1.10, 16 = 2.10.
	if speed <= 4.0:
		return maxf(0.0, speed - 1.5) * 0.14
	if speed <= 9.0:
		return remap(speed, 4.0, 9.0, 0.35, 1.10)
	return remap(speed, 9.0, 16.0, 1.10, 2.10)


static func stage_for_damage(damage: float) -> int:
	return 3 if damage >= STAGE_3 else (2 if damage >= STAGE_2 else (1 if damage >= STAGE_1 else 0))


func _load_kit() -> void:
	if not _kit.is_empty():
		return
	var root: Node = null
	if ResourceLoader.exists(KIT_PATH):
		var sc := load(KIT_PATH) as PackedScene
		if sc != null:
			root = sc.instantiate()
	elif FileAccess.file_exists(KIT_PATH):       # exported from Blender but not imported by the editor yet
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(KIT_PATH, state) == OK:
			root = doc.generate_scene(state)
	if root == null:
		push_warning("VehicleCrashPhysics: missing " + KIT_PATH)
		return
	for n in root.find_children("*", "MeshInstance3D", true, false):
		_kit[String(n.name)] = (n as MeshInstance3D).mesh
	root.free()
	for key: String in _kit:
		var mesh: Mesh = _kit[key]
		for s in range(mesh.get_surface_count()):
			var m := mesh.surface_get_material(s) as StandardMaterial3D
			if m == null:
				continue
			if m.resource_name == "CrashPaint":
				_kit_paint = m
			elif m.resource_name == "CrashClear" and _clear_mat == null:
				_clear_mat = m
				m.cull_mode = BaseMaterial3D.CULL_DISABLED
				m.metallic_specular = 0.8
				m.render_priority = 2


func _panel_spec(v: TrafficManager.AIVehicle) -> Dictionary:
	var nm := v.model_path.get_file().get_basename()
	var hl := v.half_len
	var h := v.height
	var s: Dictionary = PANELS.get(nm, {
		"hood": [Vector2(-hl + 0.12, h * 0.56), Vector2(-hl * 0.52, h * 0.63)],
		"shield": [Vector2(-hl * 0.50, h * 0.65), Vector2(-hl * 0.24, h * 0.94), v.half_wid * 0.72],
		"hatch": [Vector2(hl * 0.82, h * 0.95), Vector2(hl, h * 0.52)],
		"bumper": h * 0.40, "wheel": Vector3(-hl * 0.57, hl * 0.57, h * 0.21), "rear_door": hl * 0.40}).duplicate()
	s["door"] = _door_spec(v)
	return s


func _door_spec(v: TrafficManager.AIVehicle) -> Dictionary:
	return DOORS.get(v.model_path.get_file().get_basename(), {
		"box": Vector4(-v.half_len * 0.38, 0.0, v.height * 0.27, v.height * 0.90),
		"cabin": Vector4(-v.half_len * 0.24, v.height * 0.74, v.height * 0.62, 0.70)})


func _door_box(rec: CrashRecord, part: String) -> AABB:
	## Opening of a door in body space, or an empty box when this model has no such door.
	var spec: Dictionary = rec.dmg.spec["door"]
	var box: Vector4 = spec["box"]
	var side := 1.0 if part.ends_with("R") else -1.0
	var hw := rec.v.half_wid
	var inner := side * hw * ((spec["cabin"] as Vector4).w - 0.03)
	var z0 := box.x
	var z1 := box.y
	if part.begins_with("Door_R"):
		z0 = box.y + 0.06
		z1 = float(rec.dmg.spec["rear_door"])
		if z1 - z0 < 0.3:
			return AABB()
	return AABB(Vector3(minf(inner, side * hw), box.z, z0), Vector3(absf(side * hw - inner), box.w - box.z, z1 - z0))


func _kit_ready(rec: CrashRecord) -> void:
	## First damage on this car: note its paint before any kit part joins the scene tree below it.
	var d := rec.dmg
	if d.root != null:
		return
	if rec.parts.is_empty():
		_collect_parts(rec)
	var col := Color(0.45, 0.46, 0.48)
	for part in rec.parts:
		for s in range(part.names.size()):
			if part.names[s].begins_with("BodyPaint") and part.mats[s] is BaseMaterial3D:
				col = (part.mats[s] as BaseMaterial3D).albedo_color
	d.paint = _kit_paint.duplicate() as StandardMaterial3D
	d.paint.albedo_color = Color(col, 1.0)
	d.root = Node3D.new()
	d.root.name = "CrashParts"
	rec.v.body.add_child(d.root)


func _kit_mesh(rec: CrashRecord, part: String) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = part
	mi.mesh = _kit[part]
	for s in range(mi.mesh.get_surface_count()):
		var m := mi.mesh.surface_get_material(s)
		if rec != null and m != null and m.resource_name == "CrashPaint":
			mi.set_surface_override_material(s, rec.dmg.paint)
	mi.visibility_range_end = 160.0
	return mi


func _kit_xf(rec: CrashRecord, part: String) -> Array:
	## [pivot without scale, scale] of a kit part on this car, following the crush so far.
	var v := rec.v
	var d := rec.dmg
	var s := d.spec
	var hl := v.half_len
	var hw := v.half_wid
	var cr := d.crush
	var cowl: Vector2 = s["hood"][1]
	var nose: Vector2 = s["hood"][0]
	# Side crush narrows whatever is in the cabin and shifts it away from the blow.
	var shift := (cr.z - cr.w) * 0.4
	var narrow := 1.0 - (cr.z + cr.w) * 0.4 / hw
	match part:
		"Bumper_Front", "Bumper_Rear":
			var front := part == "Bumper_Front"
			var top := float(s["bumper"])
			var z := -hl + 0.03 + cr.x * 0.75 if front else hl - 0.03 - cr.y * 0.75
			var b := Basis.IDENTITY
			var drop := 0.0
			if d.state.get(part, "") == "loose":
				b = Basis.from_euler(Vector3(0.06, 0.09 * d.lean, 0.11 * d.lean))
				drop = 0.05
			return [Transform3D(b, Vector3(0.0, (top + 0.20) * 0.5 - drop, z)), Vector3(hw / 0.90, (top - 0.20) / 0.46, 0.68)]
		"Hood_Panel":
			var run := cowl.x - nose.x
			var slope := atan2(cowl.y - nose.y, run)
			return [Transform3D(Basis(Vector3.RIGHT, -slope), Vector3(0.0, cowl.y + 0.015, cowl.x - 0.02)),
				Vector3((hw - 0.11) / 0.72, 1.0, maxf(run - cr.x * 0.45, run * 0.6))]
		"Trunk_Lid":
			var hinge: Vector2 = s["hatch"][0]
			var lip: Vector2 = s["hatch"][1]
			var a := atan2(hinge.y - lip.y, lip.x - hinge.x)
			return [Transform3D(Basis(Vector3.RIGHT, a), Vector3(0.0, hinge.y, hinge.x)), Vector3(hw * 0.80 / 0.65, 1.0, hinge.distance_to(lip))]
		"Door_FL", "Door_FR", "Door_RL", "Door_RR":
			var box := _door_box(rec, part)
			var side := 1.0 if part.ends_with("R") else -1.0
			var dent := cr.w if side > 0.0 else cr.z
			var w: float = (s["door"]["cabin"] as Vector4).w
			return [Transform3D(Basis.IDENTITY, Vector3(side * (hw - 0.02 - dent * 0.5), box.position.y, box.position.z)),
				Vector3(clampf(hw * (1.0 - w) / 0.27, 0.8, 1.2), box.size.y, box.size.z)]
		"Engine_Bay_Interior":
			var run := cowl.x + hl - 0.24 - cr.x * 0.85
			return [Transform3D(Basis.IDENTITY, Vector3(0.0, BAY_FLOOR, cowl.x - 0.02)),
				Vector3((hw - 0.13) / 0.72, (nose.y - 0.05 - BAY_FLOOR) / 0.50, maxf(run, 0.35) / 0.95)]
		"Cabin_Interior_Reveal":
			var run := _cabin_end(rec) - cowl.x - 0.06
			var floor_y := _cabin_floor(rec)
			var roof: float = (s["hatch"][0] as Vector2).y
			return [Transform3D(Basis.IDENTITY, Vector3(shift, floor_y, cowl.x + 0.06)), Vector3((hw - 0.14) / 0.72 * narrow, (roof - 0.10 - floor_y), run / 2.10)]
		"Trunk_Interior_Reveal":
			var run := minf(hl - 0.17 - cr.y * 0.85 - _cabin_end(rec), 1.05)
			return [Transform3D(Basis.IDENTITY, Vector3(0.0, 0.50, hl - 0.17 - cr.y * 0.85 - run)), Vector3((hw - 0.24) / 0.60, 1.0, maxf(run, 0.3) / 0.90)]
		"Windshield_Spiderweb":
			var lo: Vector2 = s["shield"][0]
			var hi: Vector2 = s["shield"][1]
			var up := Vector3(0.0, hi.y - lo.y, hi.x - lo.x).normalized()
			var b := Basis(Vector3.RIGHT, up, Vector3.RIGHT.cross(up))
			return [Transform3D(b, Vector3(0.0, lo.y, lo.x) - b.z * 0.014), Vector3(float(s["shield"][2]) * 2.0, lo.distance_to(hi), 1.0)]
	return [Transform3D.IDENTITY, Vector3.ONE]


func _cabin_floor(rec: CrashRecord) -> float:
	return minf((rec.dmg.spec["door"]["box"] as Vector4).z, 0.62) - 0.01


func _cabin_end(rec: CrashRecord) -> float:
	## Back of the rear seat.
	var cowl: Vector2 = rec.dmg.spec["hood"][1]
	return minf((rec.dmg.spec["hatch"][0] as Vector2).x - 0.25, cowl.x + 2.35)


func _attach(rec: CrashRecord, part: String) -> MeshInstance3D:
	var d := rec.dmg
	if d.shown.has(part):
		return d.shown[part]
	var mi := _kit_mesh(rec, part)
	if part == "Windshield_Spiderweb" or part.ends_with("Reveal"):
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var xf := _kit_xf(rec, part)
	mi.transform = (xf[0] as Transform3D) * Transform3D(Basis.from_scale(xf[1]), Vector3.ZERO)
	d.root.add_child(mi)
	d.shown[part] = mi
	return mi


func _refit(rec: CrashRecord) -> void:
	## New crush: everything still on the car moves with the sheet metal.
	var d := rec.dmg
	for part: String in d.shown:
		var xf := _kit_xf(rec, part)
		var turn := Basis.IDENTITY
		if d.hinges.has(part):
			var h: PanelHinge = d.hinges[part]
			turn = Basis(h.axis, h.angle)
		(d.shown[part] as Node3D).transform = (xf[0] as Transform3D) * Transform3D(turn * Basis.from_scale(xf[1]), Vector3.ZERO)


func _cut(rec: CrashRecord, planes: Array[Plane], only: PackedStringArray = PackedStringArray(), spare_wheels: bool = false) -> void:
	var c := PanelCut.new()
	c.planes = planes
	c.only = only
	c.spare_wheels = spare_wheels
	rec.cuts.append(c)


static func _box_planes(lo: Vector3, hi: Vector3) -> Array[Plane]:
	return [Plane(Vector3.RIGHT, hi.x), Plane(Vector3.LEFT, -lo.x), Plane(Vector3.UP, hi.y), Plane(Vector3.DOWN, -lo.y),
		Plane(Vector3.BACK, hi.z), Plane(Vector3.FORWARD, -lo.z)]


func _swing(rec: CrashRecord, part: String, axis: Vector3, goal: float, instant: bool) -> void:
	_attach(rec, part)
	var h := PanelHinge.new()
	h.axis = axis
	h.goal = goal
	if instant:
		h.angle = goal
	rec.dmg.hinges[part] = h
	rec.dmg.state[part] = "open"
	_refit(rec)


func _step_hinges(rec: CrashRecord, delta: float) -> void:
	var d := rec.dmg
	var moved := false
	for part: String in d.hinges:
		var h: PanelHinge = d.hinges[part]
		if h.angle == h.goal and h.rate == 0.0:
			continue
		# Thrown open, one overshoot, then it hangs where the bent hinge leaves it.
		h.rate += ((h.goal - h.angle) * 190.0 - h.rate * 9.0) * minf(delta, 0.03)
		h.angle += h.rate * minf(delta, 0.03)
		if absf(h.goal - h.angle) < 0.003 and absf(h.rate) < 0.05:
			h.angle = h.goal
			h.rate = 0.0
		moved = true
	if moved:
		_refit(rec)


# What gives way ---------------------------------------------------------------------------------------------------

func _break_lamps(rec: CrashRecord, front: bool) -> void:
	if front:
		rec.dmg.head_out = true
	else:
		rec.dmg.tail_out = true


func _loosen_bumper(rec: CrashRecord, part: String) -> void:
	## Swaps the moulded-in bumper for a separate one hanging crooked.
	var d := rec.dmg
	if d.state.has(part):
		return
	var hl := rec.v.half_len
	var hw := rec.v.half_wid + 0.1
	var top := float(d.spec["bumper"])
	if part == "Bumper_Front":
		_cut(rec, _box_planes(Vector3(-hw, 0.0, -hl - 0.4), Vector3(hw, top, -hl + 0.27 + d.baked.x)))
		_show_bay(rec)
	else:
		_cut(rec, _box_planes(Vector3(-hw, 0.0, hl - 0.27 - d.baked.y), Vector3(hw, top, hl + 0.4)))
		_attach(rec, "Trunk_Interior_Reveal")
	d.state[part] = "loose"
	_attach(rec, part)


func _trim_ends(rec: CrashRecord) -> void:
	## Dents never reach below WHEEL_SAFE_Y, so the belly would stick out like a shelf where a bumper is gone.
	var d := rec.dmg
	var hl := rec.v.half_len
	var hw := rec.v.half_wid + 0.1
	var y := WHEEL_SAFE_Y + 0.08
	if d.state.has("Bumper_Front") and d.crush.x > 0.1:
		_cut(rec, _box_planes(Vector3(-hw, 0.0, -hl - 0.4), Vector3(hw, y, -hl + 0.22 + d.crush.x * 0.85)), PackedStringArray(), true)
	if d.state.has("Bumper_Rear") and d.crush.y > 0.1:
		_cut(rec, _box_planes(Vector3(-hw, 0.0, hl - 0.16 - d.crush.y * 0.85), Vector3(hw, y, hl + 0.4)), PackedStringArray(), true)


func _show_bay(rec: CrashRecord) -> void:
	if rec.dmg.shown.has("Engine_Bay_Interior"):
		return
	_attach(rec, "Engine_Bay_Interior")
	_add_liner(rec, "BayLiner", _bay_liner(rec))


func _pop_hood(rec: CrashRecord, degrees: float, instant: bool = false) -> void:
	var d := rec.dmg
	if d.state.has("Hood_Panel"):
		return
	# V15K: swing the real sculpted Hood up so the real sculpted Engine_Bay underneath is exposed.
	if d.v15k:
		_v15k_swing_hood(rec, degrees)
	_show_bay(rec)
	var nose: Vector2 = d.spec["hood"][0]
	var cowl: Vector2 = d.spec["hood"][1]
	var x := rec.v.half_wid - 0.10
	var n := Vector3(0.0, cowl.x - nose.x, -(cowl.y - nose.y)).normalized()      # up, square to the hood
	var planes := _box_planes(Vector3(-x, nose.y - 0.12, nose.x - 0.06), Vector3(x, cowl.y + 0.9, cowl.x))
	planes.append(Plane(-n, -(n.dot(Vector3(0.0, cowl.y, cowl.x)) - 0.07)))
	_cut(rec, planes)
	_swing(rec, "Hood_Panel", Vector3(1.0, 0.0, 0.10 * d.lean).normalized(), deg_to_rad(degrees), instant)


func _pop_trunk(rec: CrashRecord, degrees: float, instant: bool = false) -> void:
	var d := rec.dmg
	if d.state.has("Trunk_Lid"):
		return
	_attach(rec, "Trunk_Interior_Reveal")
	_reveal_cabin(rec)
	var hinge: Vector2 = d.spec["hatch"][0]
	var lip: Vector2 = d.spec["hatch"][1]
	var x := rec.v.half_wid * 0.80
	var n := Vector3(0.0, lip.x - hinge.x, hinge.y - lip.y).normalized()
	var planes := _box_planes(Vector3(-x, lip.y - 0.02, hinge.x + 0.01 - d.baked.y), Vector3(x, hinge.y + 0.3, rec.v.half_len + 0.3))
	planes.append(Plane(-n, -(n.dot(Vector3(0.0, hinge.y, hinge.x)) - 0.09 - d.baked.y)))
	_cut(rec, planes)
	_swing(rec, "Trunk_Lid", Vector3(1.0, 0.0, 0.06 * d.lean).normalized(), -deg_to_rad(degrees), instant)


func _pop_door_open(rec: CrashRecord, part: String, degrees: float, instant: bool = false) -> void:
	var d := rec.dmg
	var box := _door_box(rec, part)
	if d.state.has(part) or box.size.z <= 0.0 or _is_jammed_side(rec, part):
		return
	_reveal_cabin(rec)
	var side := 1.0 if part.ends_with("R") else -1.0
	var dent := (d.baked.w if side > 0.0 else d.baked.z) * 0.8
	var lo := box.position
	var hi := box.end
	if side > 0.0:
		lo.x -= dent
		hi.x += 0.3
	else:
		hi.x += dent
		lo.x -= 0.3
	_cut(rec, _box_planes(lo, hi))
	_swing(rec, part, Vector3.UP, side * deg_to_rad(degrees), instant)


func _is_jammed_side(rec: CrashRecord, part: String) -> bool:
	## The side the Holmatro crew works on stays shut until they open it.
	return rec.door != null and (rec.door.side > 0.0) == part.ends_with("R")


func _reveal_cabin(rec: CrashRecord) -> void:
	var d := rec.dmg
	if d.shown.has("Cabin_Interior_Reveal"):
		return
	var cowl: Vector2 = d.spec["hood"][1]
	var hw := rec.v.half_wid
	_cut(rec, _box_planes(Vector3(-hw, _cabin_floor(rec) + 0.02, cowl.x + 0.02), Vector3(hw, rec.v.height, rec.v.half_len - 0.12)), PackedStringArray(["Interior", "Seat"]))
	# The greenhouse sits on a closed, painted deck at sill height. Hollow it out, a hand's width inside the outer skin.
	var cab: Vector4 = d.spec["door"]["cabin"]
	var base: Vector2 = d.spec["shield"][0]
	var head: Vector2 = d.spec["shield"][1]
	var hinge: Vector2 = d.spec["hatch"][0]
	var lip: Vector2 = d.spec["hatch"][1]
	var roof := minf(head.y, hinge.y) - 0.05
	var planes := _box_planes(Vector3(-hw + 0.13 + d.baked.z * 1.4, _cabin_floor(rec) + 0.02, cowl.x + 0.05),
		Vector3(hw - 0.13 - d.baked.w * 1.4, roof, rec.v.half_len - 0.16 - d.baked.y * 1.3))
	for side: float in [-1.0, 1.0]:
		var dent := (d.baked.w if side > 0.0 else d.baked.z) * 1.4
		var n := Vector3(side * (roof - cab.z), hw * (1.0 - cab.w), 0.0).normalized()
		planes.append(Plane(n, n.dot(Vector3(side * (hw - 0.13 - dent), cab.z, 0.0))))
	var nf := Vector3(0.0, head.x - base.x, -(head.y - base.y)).normalized()
	planes.append(Plane(nf, nf.dot(Vector3(0.0, base.y, base.x)) - 0.06))
	var nr := Vector3(0.0, lip.x - hinge.x, hinge.y - lip.y).normalized()
	planes.append(Plane(nr, nr.dot(Vector3(0.0, hinge.y, hinge.x)) - 0.12 - d.baked.y))
	_cut(rec, planes, PackedStringArray(), true)
	_attach(rec, "Cabin_Interior_Reveal")
	_attach(rec, "Trunk_Interior_Reveal")
	_add_liner(rec, "CabinLiner", _cabin_liner(rec))


func _mount_core(rec: CrashRecord) -> void:
	## Opaque floor pan, firewall, tunnel & rear bulkhead below and behind the sculpted interiors. The car bodies are
	## hollow shells: without this the road or the sky shows through a torn-off door or a crushed roof.
	if rec.dmg.root == null or rec.dmg.liners.has(CORE):
		return
	_add_liner(rec, CORE, _core_blocker(rec))
	(rec.dmg.liners[CORE] as MeshInstance3D).material_override = _core_mat


func _core_blocker(rec: CrashRecord) -> ArrayMesh:
	var s := rec.dmg.spec
	var cr := rec.dmg.crush
	var hl := rec.v.half_len
	var hw := rec.v.half_wid
	var cab: Vector4 = s["door"]["cabin"]
	var cowl: Vector2 = s["hood"][1]
	var fl := _cabin_floor(rec)
	var sill := minf(cab.z, cowl.y)
	var roof := minf((s["shield"][1] as Vector2).y, (s["hatch"][0] as Vector2).y) - 0.10
	var z_nose := minf(-hl + 0.30 + cr.x, cowl.x - 0.1)
	var z_tail := hl - 0.28 - cr.y
	var z_back := minf(_cabin_end(rec) + 0.02, z_tail - 0.05)
	var left := -maxf(hw - 0.17 - cr.z * 1.45, 0.12)
	var right := maxf(hw - 0.17 - cr.w * 1.45, 0.12)
	var mid := (left + right) * 0.5
	var col := Color(0.03, 0.03, 0.033)
	var soup := Soup.new()
	var slab := func(lo: Vector3, hi: Vector3) -> void:
		soup.box(Transform3D(Basis.IDENTITY, (lo + hi) * 0.5), hi - lo, col)
	var inner := hw - 0.36                       # between the wheels
	slab.call(Vector3(-inner, BAY_FLOOR - 0.04, z_nose), Vector3(inner, BAY_FLOOR - 0.025, cowl.x))
	slab.call(Vector3(maxf(-inner, left), BAY_FLOOR - 0.03, cowl.x), Vector3(minf(inner, right), fl - 0.015, z_back))
	slab.call(Vector3(-inner, BAY_FLOOR - 0.03, z_back), Vector3(inner, BAY_FLOOR - 0.01, z_tail))
	# Firewall, full width only above the front wheels
	var arch := minf((s["wheel"] as Vector3).z * 2.0 + 0.04, sill - 0.08)
	slab.call(Vector3(maxf(-inner, left), BAY_FLOOR, cowl.x + 0.005), Vector3(minf(inner, right), arch, cowl.x + 0.035))
	slab.call(Vector3(left, arch, cowl.x + 0.005), Vector3(right, sill - 0.03, cowl.x + 0.035))
	slab.call(Vector3(mid - 0.09, fl - 0.02, cowl.x + 0.05), Vector3(mid + 0.09, fl + 0.20, z_back))      # tunnel
	# Rear bulkhead, narrowing from the sill to the roof
	var tl := minf(-hw * cab.w + 0.15 + cr.z * 0.87, mid - 0.05)
	var tr := maxf(hw * cab.w - 0.15 - cr.w * 0.87, mid + 0.05)
	soup.quad(Vector3(left, fl - 0.02, z_back), Vector3(right, fl - 0.02, z_back), Vector3(right, sill, z_back), Vector3(left, sill, z_back), Vector3.FORWARD, col)
	soup.quad(Vector3(left, sill, z_back), Vector3(right, sill, z_back), Vector3(tr, roof, z_back), Vector3(tl, roof, z_back), Vector3.FORWARD, col)
	return soup.mesh()


func _crack_windshield(rec: CrashRecord) -> void:
	var d := rec.dmg
	if not d.state.has("Windshield"):
		d.state["Windshield"] = "cracked"
		_attach(rec, "Windshield_Spiderweb")


func _blow_windshield(rec: CrashRecord, keep_sheet: bool) -> void:
	## The pane leaves its frame. With keep_sheet the cracked laminate still hangs in it, so the cabin shows through.
	var d := rec.dmg
	if d.state.get("Windshield", "") == "out":
		return
	_crack_windshield(rec)
	d.state["Windshield"] = "out"
	_reveal_cabin(rec)
	var lo: Vector2 = d.spec["shield"][0]
	var hi: Vector2 = d.spec["shield"][1]
	var n := Vector3(0.0, hi.x - lo.x, -(hi.y - lo.y)).normalized()                 # up & forward
	var x := float(d.spec["shield"][2]) * 1.06
	var planes := _box_planes(Vector3(-x, lo.y - 0.08, lo.x - 0.3), Vector3(x, hi.y + 0.02, hi.x + 0.2))
	planes.append(Plane(-n, -(n.dot(Vector3(0.0, lo.y, lo.x)) - 0.10)))
	_cut(rec, planes, PackedStringArray(["Glass", "glass"]))
	if not keep_sheet:
		(d.shown["Windshield_Spiderweb"] as Node3D).visible = false
		var at := rec.v.body.global_transform * Vector3(0.0, (lo.y + hi.y) * 0.5, (lo.x + hi.x) * 0.5)
		_burst(at, rec.vel * 0.4 - rec.v.body.global_transform.basis.z * 3.0, 0.9)
		_play("glass", at, 0.0, _rng.randf_range(0.8, 0.95))


func _add_liner(rec: CrashRecord, nm: String, mesh: ArrayMesh) -> void:
	var mi := MeshInstance3D.new()
	mi.name = nm
	mi.mesh = mesh
	mi.material_override = _liner_mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = 160.0
	rec.dmg.root.add_child(mi)
	rec.dmg.liners[nm] = mi


func _reline(rec: CrashRecord) -> void:
	for nm: String in rec.dmg.liners:
		var mi := rec.dmg.liners[nm] as MeshInstance3D
		match nm:
			"BayLiner":
				mi.mesh = _bay_liner(rec)
			"CabinLiner":
				mi.mesh = _cabin_liner(rec)
			CORE:
				mi.mesh = _core_blocker(rec)


func _bay_liner(rec: CrashRecord) -> ArrayMesh:
	## Inner fenders & firewall up to the hood line. They face inward only, so they never show from outside.
	var nose: Vector2 = rec.dmg.spec["hood"][0]
	var cowl: Vector2 = rec.dmg.spec["hood"][1]
	var x := rec.v.half_wid - 0.12
	nose.x = minf(maxf(nose.x, -rec.v.half_len + 0.26) + rec.dmg.crush.x, cowl.x - 0.2)
	var soup := Soup.new()
	var col := Color(0.16, 0.165, 0.17)
	for side: float in [-1.0, 1.0]:
		soup.quad(Vector3(side * x, BAY_FLOOR, cowl.x), Vector3(side * x, cowl.y - 0.02, cowl.x), Vector3(side * x, nose.y - 0.02, nose.x),
			Vector3(side * x, BAY_FLOOR, nose.x), Vector3(-side, 0.0, 0.0), col)
	soup.quad(Vector3(-x, BAY_FLOOR, cowl.x), Vector3(x, BAY_FLOOR, cowl.x), Vector3(x, cowl.y, cowl.x), Vector3(-x, cowl.y, cowl.x), Vector3.FORWARD, col)
	return soup.mesh()


func _cabin_liner(rec: CrashRecord) -> ArrayMesh:
	## Headliner, side trim & bulkheads from the cowl to the tail. Facing inward only. Without them an open door would show
	## the street through the far side, because the car bodies have no inner skin.
	var s := rec.dmg.spec
	var hw := rec.v.half_wid
	var cab: Vector4 = s["door"]["cabin"]
	var cowl: Vector2 = s["hood"][1]
	var head: Vector2 = s["shield"][1]
	var hinge: Vector2 = s["hatch"][0]
	var lip: Vector2 = s["hatch"][1]
	var fl := _cabin_floor(rec)
	var sill := minf(cab.z, cowl.y)
	var roof := minf(head.y, hinge.y) - 0.045
	var z0 := cowl.x + 0.04
	var z1 := rec.v.half_len - 0.18 - rec.dmg.crush.y
	var zt := z1 - 0.45                                    # from here the tail tapers in
	var zs := minf(lip.x - 0.16 - rec.dmg.crush.y, z1)
	var zr := minf(hinge.x - 0.02, zs - 0.05)
	var soup := Soup.new()
	var trim := Color(0.13, 0.13, 0.14)
	var cloth := Color(0.34, 0.33, 0.31)
	var wide := [0.0, 0.0]
	var slim := [0.0, 0.0]
	for k in range(2):
		var side := -1.0 if k == 0 else 1.0
		var inward := Vector3(-side, 0.0, 0.0)
		var dent: float = (rec.dmg.crush.z if k == 0 else rec.dmg.crush.w) * 1.45
		var w := side * maxf(hw - 0.09 - dent, 0.1)
		var t := side * maxf(hw * cab.w - 0.09 - dent * 0.6, 0.1)
		var e := side * maxf(hw - 0.30 - dent * 0.3, 0.1)
		wide[k] = w
		slim[k] = t
		soup.quad(Vector3(w, fl, z0), Vector3(w, sill, z0), Vector3(w, sill, zt), Vector3(w, fl, zt), inward, trim)
		soup.quad(Vector3(w, fl, zt), Vector3(w, sill, zt), Vector3(e, sill, z1), Vector3(e, fl, z1), inward, trim)
		soup.quad(Vector3(w, sill, z0), Vector3(t, roof, head.x + 0.05), Vector3(t, roof, zr), Vector3(w, sill, zt), inward, trim.lightened(0.06))
		soup.quad(Vector3(w, sill, zt), Vector3(t, roof, zr), Vector3(e, sill, zs), Vector3(e, sill, zs), inward, trim.lightened(0.06))
	soup.quad(Vector3(slim[0], roof, head.x + 0.05), Vector3(slim[1], roof, head.x + 0.05), Vector3(slim[1], roof, zr), Vector3(slim[0], roof, zr), Vector3.DOWN, cloth)
	soup.quad(Vector3(wide[0], fl, z0), Vector3(wide[1], fl, z0), Vector3(wide[1], fl, zt), Vector3(wide[0], fl, zt), Vector3.UP, trim)
	soup.quad(Vector3(wide[0], fl, z0), Vector3(wide[1], fl, z0), Vector3(wide[1], sill, z0), Vector3(wide[0], sill, z0), Vector3.BACK, trim)
	var b := hw - 0.30
	soup.quad(Vector3(-b, fl, zt), Vector3(b, fl, zt), Vector3(b, fl, z1), Vector3(-b, fl, z1), Vector3.UP, trim)
	soup.quad(Vector3(-b, fl, z1), Vector3(b, fl, z1), Vector3(b, minf(lip.y, sill), z1), Vector3(-b, minf(lip.y, sill), z1), Vector3.FORWARD, trim)
	return soup.mesh()


func _tear_off(rec: CrashRecord, part: String, vel: Vector3, spin: Vector3) -> void:
	## Whatever state the panel is in, it leaves the car now.
	var d := rec.dmg
	if d.state.get(part, "") == "off":
		return
	# V15K Museum-Grade Multi-Part Real Portland Fleet: rip the REAL sculpted node off the car as a live Jolt
	# RigidBody3D and hide the original so no fake floating stand-in ever stacks on top of it.
	if d.v15k:
		var real_name := _v15k_name(part)
		if real_name != "" and _v15k_rip_part(rec, real_name, vel, spin):
			# Matching kit-side bookkeeping so the rest of the state machine still knows this part is off.
			d.state[part] = "off"
			if d.shown.has(part):
				var shown_node: Node = d.shown[part]
				d.shown.erase(part)
				d.hinges.erase(part)
				if d.root != null and shown_node != null:
					d.root.remove_child(shown_node)
					shown_node.queue_free()
			# For bumpers & windshield the cut would only strip mesh we've already reparented; skip it.
			return
	match part:
		"Bumper_Front", "Bumper_Rear":
			_loosen_bumper(rec, part)
		"Hood_Panel":
			_pop_hood(rec, 30.0, true)
		"Trunk_Lid":
			_pop_trunk(rec, 40.0, true)
		_:
			_pop_door_open(rec, part, 20.0, true)
	if not d.shown.has(part):
		return            # no such door, or it is the jammed one
	var node: MeshInstance3D = d.shown[part]
	var xf := rec.v.body.global_transform * node.transform
	d.shown.erase(part)
	d.hinges.erase(part)
	d.state[part] = "off"
	d.root.remove_child(node)
	node.queue_free()
	_throw_part(rec, part, xf, vel, spin)


static func _v15k_name(kit_part: String) -> String:
	## Maps a kit part name to the matching V15K sculpted-node name. Returns "" when the concepts don't line up.
	match kit_part:
		"Bumper_Front": return "Bumper_Front"
		"Bumper_Rear": return "Bumper_Rear"
		"Hood_Panel": return "Hood"
		"Trunk_Lid": return "Trunk_Tailgate"
		"Door_FL", "Door_FR", "Door_RL", "Door_RR": return kit_part
	return ""


func _shear_wheel(rec: CrashRecord, corner: int, vel: Vector3, throw_it: bool = true) -> void:
	## corner: 0 FL, 1 FR, 2 RL, 3 RR. The car drops onto the bare rotor.
	var d := rec.dmg
	if d.wheels_off.has(corner):
		return
	d.wheels_off.append(corner)
	# V15K: rip the REAL sculpted Wheel_FL/FR/RL/RR off instead of leaving a kit wheel next to the original.
	if d.v15k:
		var wheel_names := PackedStringArray(["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"])
		var real_name: String = wheel_names[corner]
		if _v15k_rip_part(rec, real_name, vel, Vector3.UP.cross(_flat(vel)) * 4.0):
			# Still need the suspension sag the legacy code set up from here on.
			var w_spec: Vector3 = d.spec.get("wheel", Vector3(-0.6, 0.6, 0.34))
			var z := w_spec.x if corner < 2 else w_spec.y
			var side := -1.0 if corner % 2 == 0 else 1.0
			var drop := clampf(w_spec.z - ROTOR_RADIUS, 0.05, 0.24)
			d.sag_goal.x += -signf(-z) * atan(0.55 * drop / maxf(w_spec.y - w_spec.x, 0.5))
			d.sag_goal.y += -side * atan(0.55 * drop / (rec.v.half_wid * 1.7))
			d.sag_goal.z += 0.25 * drop
			return
	var w: Vector3 = d.spec["wheel"]
	var side := -1.0 if corner % 2 == 0 else 1.0
	var z := w.x if corner < 2 else w.y
	var hw := rec.v.half_wid
	var hub := Vector3(side * (hw - 0.17), w.z, z)
	var planes := _box_planes(Vector3(minf(side * (hw + 0.1), side * (hw - 0.42)), -0.1, z - 1.0), Vector3(maxf(side * (hw + 0.1), side * (hw - 0.42)), 2.0, z + 1.0))
	for k in range(8):                # round, so the wheel arch stays; through every material, as some hub caps are painted
		var n := Vector3(0.0, sin(TAU * k / 8.0), cos(TAU * k / 8.0))
		planes.append(Plane(n, n.dot(hub) + w.z + 0.01))
	_cut(rec, planes)
	var rotor := MeshInstance3D.new()
	rotor.name = "BrakeRotor_%d" % corner
	rotor.mesh = _rotor_mesh
	rotor.transform = Transform3D(Basis(Vector3.BACK, PI * 0.5), hub - Vector3(side * 0.06, 0.0, 0.0))
	rotor.visibility_range_end = 120.0
	d.root.add_child(rotor)
	var drop := clampf(w.z - ROTOR_RADIUS, 0.05, 0.24)
	d.sag_goal.x += -signf(-z) * atan(0.55 * drop / (w.y - w.x))
	d.sag_goal.y += -side * atan(0.55 * drop / (hw * 1.7))
	d.sag_goal.z += 0.25 * drop
	if throw_it:
		var turn := Basis.IDENTITY if side > 0.0 else Basis(Vector3.UP, PI)
		var xf := rec.v.body.global_transform * Transform3D(turn * Basis.from_scale(Vector3.ONE * w.z / 0.34), hub)
		_throw_part(rec, "Wheel_Detached", xf, vel, Vector3.UP.cross(_flat(vel)) / w.z)


# The stages -------------------------------------------------------------------------------------------------------

func _cabin_intrusion(rec: CrashRecord) -> float:
	## Metres by which the blows so far pushed into the passenger cell, past the crumple zone that is there to be used up.
	var c := rec.dmg.crush
	return maxf(maxf(maxf(c.x, c.y) - CRUMPLE_ZONE.x, maxf(c.z, c.w) - CRUMPLE_ZONE.y), 0.0)


func _stage_of(rec: CrashRecord, damage: float) -> int:
	return mini(stage_for_damage(damage), 3 if damage >= rec.cabin_limit else 2)


func _accumulate(rec: CrashRecord, world_point: Vector3, world_dir: Vector3, closing: float, crush_speed: float) -> void:
	## Adds one blow to the car's history and breaks whatever that history no longer holds.
	var d := rec.dmg
	var v := rec.v
	var inv := v.body.global_transform.affine_inverse()
	var p := inv * world_point
	var dir := inv.basis * world_dir
	var zone := ("front" if dir.z > 0.0 else "rear") if absf(dir.z) >= absf(dir.x) else ("left" if dir.x > 0.0 else "right")
	var add := damage_for_speed(crush_speed) * (REPEAT_FACTOR if d.hits > 0 else 1.0) * (0.45 if v.is_bus else 1.0)
	# One ram takes a car one stage further, unless it alone is enough for more.
	if d.hits > 0 and crush_speed < 16.0 and d.stage < 2:
		add = minf(add, ([STAGE_2, rec.cabin_limit][d.stage] as float) - 0.01 - d.damage)
	d.hits += 1
	d.damage = minf(d.damage + add, MAX_DAMAGE)
	d.zones[zone] = float(d.zones[zone]) + add
	d.last_zone = zone
	var before := d.stage
	d.stage = maxi(before, _stage_of(rec, d.damage))
	if d.stage == 0 or v.is_cyclist:
		return
	_break_lamps(rec, p.z < 0.0)
	var fling := rec.vel * 0.75 + _flat(world_dir) * closing * 0.18
	var ground := _ground_y(rec, world_point.x, world_point.z)
	_scrape.spray(Vector3(world_point.x, ground + 0.45, world_point.z), _flat(world_dir) * 1.5, [0.0, 14.0, 42.0, 120.0][d.stage], ground, _rng)
	if d.stage >= 2:
		_thicken_smoke(rec)
		d.leaking = true
	if not d.kit:
		return
	_kit_ready(rec)
	_refit(rec)
	_reline(rec)
	if d.stage >= 2:
		_mount_core(rec)
	var end := "Front" if p.z < 0.0 else "Rear"
	_loosen_bumper(rec, "Bumper_" + end)
	if d.stage >= 2 and before < 2:
		_enter_stage_2(rec, end, zone, p, fling)
	if d.stage >= 3:
		_enter_stage_3(rec, zone, p, fling, before < 3)
	_trim_ends(rec)
	if d.fire == null and not d.burnt and d.damage >= FIRE_DAMAGE and float(d.zones["front"]) >= 0.9:
		_ignite(rec)


func _enter_stage_2(rec: CrashRecord, end: String, zone: String, p: Vector3, fling: Vector3) -> void:
	var b := rec.v.body.global_transform.basis
	var out := b.z * (-1.0 if end == "Front" else 1.0)
	var side := 1.0 if p.x > 0.0 else -1.0
	_tear_off(rec, "Bumper_" + end, fling + out * 1.2 + b.x * side * _rng.randf_range(0.8, 2.2) + Vector3.UP * _rng.randf_range(1.6, 2.8),
		b.x * _rng.randf_range(-4.0, 4.0) + b.z * _rng.randf_range(-3.0, 3.0) + Vector3.UP * _rng.randf_range(2.0, 5.0) * side)
	_pop_hood(rec, _rng.randf_range(38.0, 55.0) if zone == "front" else _rng.randf_range(30.0, 38.0))
	if zone == "rear":
		_pop_trunk(rec, _rng.randf_range(35.0, 60.0))
	_shear_wheel(rec, (0 if p.z < 0.0 else 2) + (1 if p.x > 0.0 else 0), fling + b.x * side * _rng.randf_range(2.0, 3.6) + Vector3.UP * _rng.randf_range(0.8, 1.8))
	_crack_windshield(rec)


func _enter_stage_3(rec: CrashRecord, zone: String, p: Vector3, fling: Vector3, first: bool) -> void:
	var d := rec.dmg
	var b := rec.v.body.global_transform.basis
	var side := 1.0 if p.x > 0.0 else -1.0
	var struck := zone == "left" or zone == "right"
	if first:
		_blow_windshield(rec, false)
		# Most of the force goes through the doors nearest the blow; the far side only bursts its latches.
		var tail := "F" if p.z < 0.3 else "R"
		var near := "Door_" + tail + ("R" if side > 0.0 else "L")
		var far := "Door_" + tail + ("L" if side > 0.0 else "R")
		var half := "Door_" + ("R" if tail == "F" else "F") + ("R" if side > 0.0 else "L")
		_throw_door(rec, near, fling)
		_pop_door_open(rec, far, _rng.randf_range(35.0, 62.0))
		if struck:
			_throw_door(rec, half, fling)
		else:
			_pop_door_open(rec, half, _rng.randf_range(18.0, 40.0))
		if zone == "rear" and d.hits > 1:
			_throw_trunk(rec, fling)
		else:
			_pop_trunk(rec, _rng.randf_range(45.0, 70.0))
		return
	# Further rams strip the car: hood, tailgate, remaining doors, the other bumper, a second wheel.
	if zone == "front" and d.state.get("Hood_Panel", "") != "off":
		_tear_off(rec, "Hood_Panel", fling + b.z * 1.5 + Vector3.UP * _rng.randf_range(3.2, 4.6), b.x * _rng.randf_range(3.0, 6.0) + b.y * _rng.randf_range(-2.0, 2.0))
		return
	if zone == "rear" and d.state.get("Trunk_Lid", "") != "off":
		_throw_trunk(rec, fling)
		return
	for part: String in ["Door_FL", "Door_FR", "Door_RL", "Door_RR"]:
		if d.state.get(part, "") != "off" and _door_box(rec, part).size.z > 0.0 and not _is_jammed_side(rec, part):
			_throw_door(rec, part, fling)
			return
	for end: String in ["Front", "Rear"]:
		if d.state.get("Bumper_" + end, "") != "off":
			_tear_off(rec, "Bumper_" + end, fling + b.z * (-1.5 if end == "Front" else 1.5) + Vector3.UP * 2.0, Vector3.UP * 3.0 + b.x * 2.0)
			return
	if d.wheels_off.size() < 2:
		# A staged wreck can still be on all four
		var corner := (0 if p.z < 0.0 else 2) + (1 if side > 0.0 else 0) if d.wheels_off.is_empty() else d.wheels_off[0] ^ 1
		_shear_wheel(rec, corner, fling - b.x * side * 2.5 + Vector3.UP)


func _throw_door(rec: CrashRecord, part: String, fling: Vector3) -> void:
	var b := rec.v.body.global_transform.basis
	var side := 1.0 if part.ends_with("R") else -1.0
	_tear_off(rec, part, fling * 0.8 + b.x * side * _rng.randf_range(2.2, 4.0) + Vector3.UP * _rng.randf_range(1.6, 3.0),
		b.z * -side * _rng.randf_range(2.0, 5.0) + b.y * _rng.randf_range(-3.0, 3.0))


func _throw_trunk(rec: CrashRecord, fling: Vector3) -> void:
	var b := rec.v.body.global_transform.basis
	_tear_off(rec, "Trunk_Lid", fling + b.z * _rng.randf_range(1.0, 2.5) + Vector3.UP * _rng.randf_range(2.6, 4.0), b.x * _rng.randf_range(-6.0, -2.5) + b.y * _rng.randf_range(-2.0, 2.0))


func _thicken_smoke(rec: CrashRecord) -> void:
	if rec.steam == null:
		_start_plume(rec)
	if rec.smoke == null or rec.dmg.dark:
		return
	rec.dmg.dark = true
	rec.smoke.amount = 34
	var ramp := Gradient.new()
	var tint := Color(0.075, 0.075, 0.085, 0.50)
	ramp.set_color(0, Color(tint, 0.0))
	ramp.set_color(1, Color(0.2, 0.2, 0.21, 0.0))
	ramp.add_point(0.10, tint)
	ramp.add_point(0.55, Color(tint, 0.26))
	rec.smoke.color_ramp = ramp


# --- Loose parts ------------------------------------------------------------------------------------------------

func _throw_part(rec: CrashRecord, part: String, xf: Transform3D, vel: Vector3, spin: Vector3) -> LoosePart:
	## A kit part becomes a Jolt body of its own. xf: where the mesh is now, scale included. At most MAX_LOOSE_PARTS exist;
	## the oldest makes room.
	if not _kit.has(part):
		return null
	while _loose.size() >= MAX_LOOSE_PARTS:
		_free_loose(_oldest_loose())
	var lp := LoosePart.new()
	lp.rec = rec
	lp.ground = rec if rec != null else CrashRecord.new()
	lp.part = part
	var mi := _kit_mesh(rec, part)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var scl := xf.basis.get_scale()
	var box := mi.mesh.get_aabb()
	var mid := Vector3.ZERO if part == "Wheel_Detached" else box.get_center()
	mi.transform = Transform3D(Basis.from_scale(scl), -mid * scl)
	var rb := RigidBody3D.new()
	rb.name = "Loose_" + part
	rb.collision_layer = LAYER_DEBRIS
	rb.collision_mask = 1 | BUILDING_LAYER | 16
	rb.physics_material_override = _loose_phys
	rb.mass = float(PART_MASS.get(part, 20.0))
	rb.linear_damp = 0.05
	rb.angular_damp = 0.15 if part == "Wheel_Detached" else 0.8
	var cs := CollisionShape3D.new()
	var half := box.size * scl * 0.5
	if part == "Wheel_Detached":
		var r := 0.34 * scl.y
		var cyl := CylinderShape3D.new()
		cyl.radius = r
		cyl.height = 0.22 * scl.x
		cs.shape = cyl
		cs.rotation.z = PI * 0.5
		for k in range(14):
			for x: float in [-0.10, 0.10]:
				lp.hull.append(Vector3(x * scl.x, sin(TAU * k / 14.0) * r, cos(TAU * k / 14.0) * r))
		lp.radius2 = r * r * 0.6
	else:
		var bs := BoxShape3D.new()
		bs.size = (half * 1.84).max(Vector3.ONE * 0.05)
		cs.shape = bs
		for k in range(8):
			lp.hull.append(Vector3(half.x if k & 1 else -half.x, half.y if k & 2 else -half.y, half.z if k & 4 else -half.z))
		lp.radius2 = half.length_squared() / 3.0
		if part.begins_with("Bumper"):
			# The weight is in the brackets behind the skin, so it tips over onto them instead of standing on an end.
			lp.face = Vector3.FORWARD if part == "Bumper_Front" else Vector3.BACK
			rb.center_of_mass_mode = RigidBody3D.CENTER_OF_MASS_MODE_CUSTOM
			rb.center_of_mass = -lp.face * half.z * 0.5
	lp.reach = half.length()
	rb.add_child(cs)
	rb.add_child(mi)
	add_child(rb)
	rb.global_transform = Transform3D(xf.basis.orthonormalized(), xf * mid)
	if rec != null:
		rb.add_collision_exception_with(rec.v.body)
	rb.linear_velocity = vel.limit_length(16.0)
	rb.angular_velocity = spin.limit_length(30.0)
	lp.body = rb
	_loose.append(lp)
	return lp


func _lay_part(rec: CrashRecord, part: String, at: Vector3, yaw: float) -> void:
	## For staged scenes: the part has been lying there since before anyone arrived.
	var scl: Vector3 = _kit_xf(rec, part)[1]
	var lp := _throw_part(rec, part, Transform3D(Basis(Vector3.UP, yaw) * Basis.from_scale(scl), at), Vector3.ZERO, Vector3.ZERO)
	if lp == null:
		return
	var n := _road_normal(rec, at.x, at.z)
	var b := Basis(Quaternion(Vector3.UP, n)) * Basis(Vector3.UP, yaw)
	if lp.face != Vector3.ZERO:
		b *= Basis(Quaternion(lp.face, Vector3.UP))
	lp.body.global_transform = Transform3D(b, Vector3(at.x, _ground_y(rec, at.x, at.z) + _support_along(b, lp.hull, n) / n.y + 0.004, at.z))
	_freeze_loose(lp)


func _oldest_loose() -> LoosePart:
	## Parts of a live crash go before those of a staged scene somebody is working at.
	for lp in _loose:
		if lp.rec == null or lp.rec.site < 0:
			return lp
	return _loose[0]


func _free_loose(lp: LoosePart) -> void:
	_loose.erase(lp)
	if is_instance_valid(lp.body):
		remove_child(lp.body)
		lp.body.queue_free()


func _freeze_loose(lp: LoosePart) -> void:
	lp.frozen = true
	lp.body.linear_velocity = Vector3.ZERO
	lp.body.angular_velocity = Vector3.ZERO
	lp.body.freeze = true
	lp.body.collision_layer = 0
	lp.body.collision_mask = 0


func _step_loose(delta: float) -> void:
	for lp in _loose:
		if lp.frozen:
			continue
		lp.age += delta
		if lp.age > 0.7 and lp.body.collision_mask & 4 == 0:
			lp.body.collision_mask |= 4         # clear of the bumper that knocked it off: from now on vehicles push it around
		var v := lp.body.linear_velocity
		var w := lp.body.angular_velocity
		# At rest = hardly any ground covered over half a second. Speeds alone never quite reach zero on a slope.
		lp.calm += delta
		lp.sample += delta
		if lp.sample >= 0.5:
			if lp.body.global_position.distance_to(lp.calm_at) > 0.10:
				lp.calm = 0.0
			lp.sample = 0.0
			lp.calm_at = lp.body.global_position
		if lp.calm > 1.0:
			lp.body.linear_velocity = v * 0.6
			lp.body.angular_velocity = w * 0.6
		if lp.calm > SETTLE_TIME or lp.age > MAX_LOOSE_AGE:
			_lay_flat(lp)
			_freeze_loose(lp)
			continue
		_rest_on_road(lp, delta)


func _lay_flat(lp: LoosePart) -> void:
	## Last correction before a bumper on the road freezes.
	if lp.face == Vector3.ZERO or not lp.plane_at.is_finite():
		return
	var xf := lp.body.global_transform
	var n := lp.plane_n
	if (xf.origin - lp.plane_at).dot(n) > lp.reach + 0.05:
		return                      # on top of something
	var out := xf.basis * lp.face
	var b := Basis(Quaternion(out, n if out.dot(n) >= 0.0 else -n)) * xf.basis
	var lift := _support_along(b, lp.hull, n) + 0.004 - (xf.origin - lp.plane_at).dot(n)
	lp.body.global_transform = Transform3D(b.orthonormalized(), xf.origin + n * lift)


func _rest_on_road(lp: LoosePart, delta: float) -> void:
	## The rendered road is draped a few centimetres off the collision terrain, and that terrain only exists near the player.
	## This contact plane keeps parts on the asphalt everyone sees.
	var xf := lp.body.global_transform
	var c := xf.origin
	if not lp.plane_at.is_finite() or _flat(c - lp.plane_at).length() > 0.6:
		var y := 0.0
		if lp.plane_at.is_finite() and _flat(c - lp.ground.ground_center).length() > 22.0:
			# Too far out for this wreck's road points: follow the terrain from the last known height.
			y = lp.plane_at.y + world_data.sample_height(c.x, c.z) - world_data.sample_height(lp.plane_at.x, lp.plane_at.z)
		else:
			y = _ground_y(lp.ground, c.x, c.z)
			lp.plane_n = _road_normal(lp.ground, c.x, c.z)
		lp.plane_at = Vector3(c.x, y, c.z)
	var n := lp.plane_n
	if (c - lp.plane_at).dot(n) > lp.reach + 0.05:
		return
	var v := lp.body.linear_velocity
	var w := lp.body.angular_velocity
	var deep := 0.0
	var hit := 0.0
	var com := xf.basis * lp.body.center_of_mass if lp.face != Vector3.ZERO else Vector3.ZERO
	for q in lp.hull:
		var r := xf.basis * q - com
		var gap := (c + com + r - lp.plane_at).dot(n)
		if gap >= 0.0:
			continue
		deep = maxf(deep, -gap)
		var vp := v + w.cross(r)
		var vn := vp.dot(n)
		if vn >= 0.0:
			continue
		hit = maxf(hit, -vn)
		var rn := r.cross(n)
		var jn := -(1.28 if vn < -1.2 else 1.0) * vn / (1.0 + rn.length_squared() / lp.radius2)
		v += n * jn
		w += rn * (jn / lp.radius2)
		var vt := vp - n * vn
		if vt.length() > 0.01:
			var t := vt.normalized()
			var rt := r.cross(t)
			var jt := minf(0.62 * jn, vt.length() / (1.0 + rt.length_squared() / lp.radius2))
			v -= t * jt
			w -= rt * (jt / lp.radius2)
	if lp.face != Vector3.ZERO:
		# Standing on an end or an edge: topple onto the nearer face.
		var out := xf.basis * lp.face
		var axis := out.cross(n if out.dot(n) >= 0.0 else -n)
		var lean := axis.length()
		if lean > 0.06:
			axis /= lean
			w += axis * clampf(minf(lean * 6.0, 3.5) - w.dot(axis), 0.0, 22.0 * delta)
			lp.body.angular_velocity = w
	if deep <= 0.0:
		return
	if deep > 0.004:
		lp.body.global_position = c + n * (deep - 0.003)
	lp.body.linear_velocity = v
	lp.body.angular_velocity = w
	if hit > 1.6 and not lp.clanged:
		lp.clanged = true
		_play("crunch", c, clampf(-13.0 + hit, -12.0, -4.0), 1.5 if lp.part == "Wheel_Detached" else _rng.randf_range(1.1, 1.35), 0.5)


# --- Fluids -----------------------------------------------------------------------------------------------------

func _pour(rec: CrashRecord, full_grown: bool, z_shift: float = 0.0) -> void:
	## Motor oil under the engine, coolant under the radiator. Both creep outward for about 20 s.
	var d := rec.dmg
	d.leaking = false
	if not d.puddles.is_empty():
		return
	var hl := rec.v.half_len
	for spec: Array in [["Puddle_Oil", Vector3(0.28 * d.lean, 0.0, -hl * 0.62 + z_shift), _rng.randf_range(1.5, 2.0)],
			["Puddle_Coolant", Vector3(-0.42 * d.lean, 0.0, -hl * 0.92 + z_shift), _rng.randf_range(1.6, 2.2)]]:
		var at := rec.v.body.global_transform * (spec[1] as Vector3)
		var n := _road_normal(rec, at.x, at.z)
		var pd := FluidPuddle.new()
		pd.size = spec[2]
		pd.age = 60.0 if full_grown else 0.0
		pd.node = MeshInstance3D.new()
		pd.node.name = spec[0]
		pd.node.mesh = _puddles[spec[0]]
		pd.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		pd.node.visibility_range_end = 130.0
		pd.basis = Basis(Quaternion(Vector3.UP, n)) * Basis(Vector3.UP, _rng.randf() * TAU)
		add_child(pd.node)
		# Coolant floats a hair above the oil, so the two never flicker where they meet.
		pd.at = Vector3(at.x, _ground_y(rec, at.x, at.z) + (0.022 if spec[0] == "Puddle_Oil" else 0.026), at.z)
		pd.spread()
		d.puddles.append(pd)


# --- Engine fire ------------------------------------------------------------------------------------------------

func _ignite(rec: CrashRecord, by_heat: bool = false) -> void:
	var f := _build_fire(rec.v.body, rec.v, rec.dmg.crush.x)
	if rec.steam != null:
		rec.steam.emitting = false
		rec.smoke.emitting = false
	rec.dmg.fire = f
	var pos := f.root.global_position
	f.desc = ("%s caught fire on %s" if by_heat else "Engine-bay fire, crashed %s on %s") % [_model_label(rec.v), world_data.find_nearest_street(pos.x, pos.z)]
	_step_fire(rec, 0.0)
	vehicle_fire_ignited.emit(pos, f.desc)


func _model_label(v: TrafficManager.AIVehicle) -> String:
	return v.model_path.get_file().get_basename().trim_prefix("v10_veh_").trim_prefix("v15_car_").replace("_", " ")


func _build_fire(body: Node3D, v: TrafficManager.AIVehicle, crush: float) -> EngineFire:
	var f := EngineFire.new()
	f.root = Node3D.new()
	f.root.name = "EngineBayFire"
	f.root.position = Vector3(0.0, v.height * 0.46, -v.half_len * 0.66 + crush * 0.4)
	body.add_child(f.root)
	f.flames = _flame_cards(54, Vector3(0.42, 0.06, 0.26))
	f.flames.name = "FlameCards"
	f.root.add_child(f.flames)
	f.cabin = _flame_cards(40, Vector3(0.45, 0.10, 0.5))
	f.cabin.name = "CabinFlames"
	f.cabin.position = Vector3(0.0, 0.10, v.half_len * 0.55)
	f.cabin.emitting = false
	f.root.add_child(f.cabin)
	# Burning petrol, oil & rubber: black and thick. Steam is for radiators that leak without a fire.
	f.smoke = _plume(96, 5.5, FIRE_SMOKE, Vector2(1.5, 4.8), Vector2(1.6, 3.2))
	f.smoke.mesh = _smoke_mesh
	var ramp := Gradient.new()
	ramp.set_color(0, Color(FIRE_SMOKE, 0.0))
	ramp.set_color(1, Color(0.11, 0.11, 0.12, 0.0))
	ramp.add_point(0.08, FIRE_SMOKE)
	ramp.add_point(0.55, Color(FIRE_SMOKE, 0.66))
	f.smoke.color_ramp = ramp
	f.smoke.name = "FirePlume"
	f.smoke.position.y = 0.7
	f.smoke.gravity = Vector3(0.45, 0.9, 0.15)
	f.root.add_child(f.smoke)
	f.light = OmniLight3D.new()
	f.light.name = "FireLight"
	f.light.light_color = Color(1.0, 0.55, 0.20)
	f.light.omni_range = 14.0
	f.light.shadow_enabled = false
	f.light.position.y = 0.9
	f.light.distance_fade_enabled = true
	f.light.distance_fade_begin = 90.0
	f.light.distance_fade_length = 30.0
	f.root.add_child(f.light)
	return f


func _flame_cards(amount: int, extents: Vector3) -> CPUParticles3D:
	var e := CPUParticles3D.new()
	e.mesh = _flame_mesh
	e.amount = amount
	e.lifetime = 0.75
	e.lifetime_randomness = 0.4
	e.local_coords = false
	e.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	e.emission_box_extents = extents
	e.direction = Vector3.UP
	e.spread = 9.0
	e.gravity = Vector3(0.3, 2.4, 0.1)
	e.initial_velocity_min = 0.8
	e.initial_velocity_max = 2.0
	e.angle_min = -14.0
	e.angle_max = 14.0
	var shape := Curve.new()
	shape.add_point(Vector2(0.0, 0.45))
	shape.add_point(Vector2(0.3, 1.0))
	shape.add_point(Vector2(1.0, 0.25))
	e.scale_amount_curve = shape
	var ramp := Gradient.new()
	ramp.set_color(0, Color(1.0, 0.92, 0.55, 0.0))
	ramp.set_color(1, Color(0.60, 0.10, 0.02, 0.0))
	ramp.add_point(0.08, Color(1.0, 0.92, 0.55, 1.0))
	ramp.add_point(0.35, Color(1.0, 0.72, 0.30, 0.90))
	ramp.add_point(0.60, Color(1.0, 0.42, 0.10, 0.75))
	ramp.add_point(0.82, Color(0.90, 0.20, 0.04, 0.42))
	e.color_ramp = ramp
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	e.visibility_range_end = 260.0
	return e


func _step_fire(rec: CrashRecord, delta: float) -> void:
	if not _step_flames(rec.dmg.fire, delta):
		_put_out(rec)


func _step_flames(f: EngineFire, delta: float) -> bool:
	## False once it has gone out.
	f.age += delta
	f.wet = maxf(0.0, f.wet - delta)
	if f.age > FIRE_FUEL:
		f.intensity -= delta * 0.03
	elif f.wet <= 0.0:
		f.intensity = minf(1.0, f.intensity + delta * 0.03)
	if f.intensity <= 0.03:
		return false
	var k := f.intensity
	f.flames.scale_amount_min = lerpf(0.35, 0.9, k)
	f.flames.scale_amount_max = lerpf(0.7, 1.9, k)
	f.cabin.emitting = k > 0.72                     # through the firewall after ten seconds or so
	f.cabin.scale_amount_min = lerpf(0.2, 0.8, k)
	f.cabin.scale_amount_max = lerpf(0.4, 1.5, k)
	f.smoke.scale_amount_max = lerpf(2.0, 4.8, k)
	# 2.2 .. 3.4 while it burns; only the last embers go dimmer
	f.light.light_energy = (2.8 + 0.35 * sin(_clock * 13.0) + 0.25 * sin(_clock * 29.0 + 1.7)) * smoothstep(0.0, 0.25, k)
	return true


func _put_out(rec: CrashRecord) -> void:
	## Flames stop in a puff of steam from the hose; the wreck smoulders. Its coolant has boiled off and it never relights.
	var f := rec.dmg.fire
	var pos := f.root.global_position
	f.root.queue_free()
	rec.dmg.fire = null
	rec.dmg.burnt = true
	if rec.smoke != null:
		rec.smoke.emitting = true
	_fire_out_puff(pos)
	vehicle_fire_extinguished.emit(pos)


func _fire_out_puff(pos: Vector3) -> void:
	var puff := _plume(40, 3.0, Color(0.93, 0.95, 0.97, 0.6), Vector2(1.0, 3.2), Vector2(0.8, 2.6))
	puff.one_shot = true
	puff.explosiveness = 0.6
	puff.emitting = false
	add_child(puff)
	puff.global_position = pos
	puff.finished.connect(puff.queue_free)
	puff.restart()


func cool_vehicle_fires(origin: Vector3, dir: Vector3, dt: float, nozzle_psi: float = 125.0) -> Dictionary:
	## Hose stream on burning wrecks; same arguments as WorldDestructionAndFire.cool_world_fires(). Returns {hit,
	## extinguished, remaining, steam_pos}.
	## Also cools vehicles that are hot but not burning yet, parked cars, and Engine 9.
	var out := {"hit": false, "extinguished": 0, "remaining": 0, "steam_pos": origin}
	var usable := dt > 0.0 and nozzle_psi >= 8.0 and dir.length_squared() > 1e-6
	var ballistics := FirePropagationEngine.stream_ballistics(nozzle_psi) if usable else Vector2.ZERO
	var knock := dt * 0.30 * sqrt(minf(nozzle_psi, 250.0) / 100.0)
	for rec in records.duplicate():
		var f: EngineFire = rec.dmg.fire
		if f == null:
			continue
		out["remaining"] += 1
		var mid := f.root.global_position + Vector3.UP * 0.3
		var cover := _stream_cover(origin, dir, ballistics, mid) if usable else 0.0
		if cover <= 0.0:
			continue
		f.wet = 0.6
		f.intensity -= knock * cover
		_cool_burn(_burns.get(rec.v.body.get_instance_id()), dt * cover)
		out["hit"] = true
		out["steam_pos"] = mid
		if f.intensity <= 0.03:
			_put_out(rec)
			out["extinguished"] += 1
			out["remaining"] -= 1
	for bs: BurnState in _burns.values():
		if not is_instance_valid(bs.body) or (bs.fire == null and (bs.heat_c < 45.0 or _vehicle_fire(bs) != null)):
			continue
		out["remaining"] += int(bs.fire != null)
		var mid := bs.fire.root.global_position + Vector3.UP * 0.3 if bs.fire != null else bs.body.global_transform * Vector3(0.0, bs.v.height * 0.5, 0.0)
		var cover := _stream_cover(origin, dir, ballistics, mid, 1.0 if bs.fire != null else bs.v.half_len * 0.8) if usable else 0.0
		if cover <= 0.0:
			continue
		_cool_burn(bs, dt * cover)
		out["hit"] = true
		out["steam_pos"] = mid
		if bs.fire != null and _knock_parked_fire(bs, knock * cover):
			out["extinguished"] += 1
			out["remaining"] -= 1
	if engine9 != null and engine9.hull_temp_c > 45.0:
		out["remaining"] += int(engine9.apparatus_on_fire)
		if usable and _stream_hits_engine9(origin, dir, ballistics):
			var burning := engine9.apparatus_on_fire
			engine9.apply_water_cooling(dt * sqrt(minf(nozzle_psi, 250.0) / 100.0))
			out["hit"] = true
			out["steam_pos"] = engine9.global_position + Vector3.UP * 1.6
			if burning and not engine9.apparatus_on_fire:
				out["extinguished"] += 1
				out["remaining"] -= 1
	return out


static func _stream_cover(origin: Vector3, dir: Vector3, ballistics: Vector2, mid: Vector3, core: float = 1.0) -> float:
	## How squarely the arc of a hose stream lands on something around `mid`, 0..1. ballistics: launch speed & reach.
	if mid.distance_to(origin) > ballistics.y + 3.0:
		return 0.0
	var p := origin
	var vel := dir.normalized() * ballistics.x
	var gap := INF
	for _i in range(70):
		var q := p + vel * 0.04
		vel.y -= GRAVITY * 0.04
		gap = minf(gap, Geometry3D.get_closest_point_to_segment(mid, p, q).distance_to(mid))
		p = q
		if p.y < mid.y - 4.0:
			break
	return clampf(1.0 - (gap - core) / 1.1, 0.0, 1.0)


func _stream_hits_engine9(origin: Vector3, dir: Vector3, ballistics: Vector2) -> bool:
	var inv := engine9.global_transform.affine_inverse()
	var hull := AABB(Vector3(-Engine9Controller.HULL_HALF_WID, 0.1, -Engine9Controller.HULL_HALF_LEN - 0.15),
		Vector3(Engine9Controller.HULL_HALF_WID * 2.0, 3.0, Engine9Controller.HULL_HALF_LEN * 2.0 + 0.3))
	var p := origin
	var vel := dir.normalized() * ballistics.x
	for _i in range(70):
		var q := p + vel * 0.04
		vel.y -= GRAVITY * 0.04
		if hull.intersects_segment(inv * p, inv * q):
			return true
		p = q
		if p.distance_to(origin) > ballistics.y + 3.0 or p.y < engine9.global_position.y - 2.0:
			break
	return false


func get_vehicle_fires() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for rec in records:
		if rec.dmg.fire != null:
			out.append({"pos": rec.dmg.fire.root.global_position, "intensity": rec.dmg.fire.intensity, "desc": rec.dmg.fire.desc})
	for bs: BurnState in _burns.values():
		if bs.fire != null and is_instance_valid(bs.fire.root):
			out.append({"pos": bs.fire.root.global_position, "intensity": bs.fire.intensity, "desc": bs.fire.desc})
	if engine9 != null and engine9.apparatus_on_fire:
		out.append({"pos": engine9.get_rig_fire_pos(), "intensity": engine9.get_fire_damage_state()["fire_intensity"],
			"desc": "ENGINE 9 APPARATUS FIRE", "engine9": true})
	return out


# --- Fire damage ------------------------------------------------------------------------------------------------
# Heat works on any vehicle, in this order: paint blisters & chars, rubber smokes, tires burst one by one (the nearest to
# the fire first), the glass shatters, and the car catches fire, which heats whatever stands beside it. The driver of a
# moving car bails out at the first burst tire: from then on it is a wreck with a CrashRecord like any other.
# Parked cars that are nodes of their own take damage too. Those drawn by a MultiMesh (big parking lots) cannot.

func apply_fire_damage_near(fire_pos: Vector3, hrr_kw: float, delta: float) -> int:
	## Call every tick for each burning thing near traffic, except the fires get_vehicle_fires() lists: those already heat
	## their surroundings. Returns how many vehicles are taking damage from it. Engine 9 has its own apply_fire_damage().
	return _heat_around(fire_pos, hrr_kw, delta, BURN_REACH, null)


func apply_water_cooling_near(water_pos: Vector3, radius_m: float, delta: float) -> int:
	## Water landing at a point: cools every hot vehicle within radius_m and knocks its fire down. Returns how many.
	if delta <= 0.0:
		return 0
	var n := 0
	var done := {}
	for bs: BurnState in _burns.values():
		if not is_instance_valid(bs.body) or _box_distance(bs.body, bs.v, water_pos) > radius_m:
			continue
		done[bs.body] = true
		n += int(bs.heat_c > 45.0 or _vehicle_fire(bs) != null)
		_cool_burn(bs, delta)
		if bs.fire != null:
			_knock_parked_fire(bs, delta * 0.34)
	for rec in records.duplicate():
		var f: EngineFire = rec.dmg.fire
		if f == null or _box_distance(rec.v.body, rec.v, water_pos) > radius_m:
			continue
		n += int(not done.has(rec.v.body))
		f.wet = 0.6
		f.intensity -= delta * 0.34
		if f.intensity <= 0.03:
			_put_out(rec)
	return n


func get_vehicle_fire_damage() -> Array[Dictionary]:
	## Every vehicle heat has touched since the last reset.
	var out: Array[Dictionary] = []
	for bs: BurnState in _burns.values():
		if not is_instance_valid(bs.body):
			continue
		var f := _vehicle_fire(bs)
		out.append({"vehicle": bs.v.model_path.get_file().get_basename(), "body": bs.body, "pos": bs.body.global_position, "parked": bs.parked,
			"damage_pct": bs.damage, "temp_c": bs.heat_c, "char": maxf(bs.shade, 0.0), "tires_blown": bs.tires.count(1), "glass_out": bs.glass_out,
			"on_fire": f != null, "intensity": f.intensity if f != null else 0.0, "tilt": bs.sag})
	return out


static func _radiant_flux(hrr_kw: float, dist: float) -> float:
	## Point source, 35% of the heat radiated: RadiantHeatExposureEngine.compute_radiant_flux_kw_m2().
	return 0.35 * maxf(hrr_kw, 0.0) / (4.0 * PI * pow(maxf(dist, 1.5), 2.0))


static func _box_distance(body: Node3D, v: TrafficManager.AIVehicle, at: Vector3) -> float:
	var p := body.global_transform.affine_inverse() * at
	return p.distance_to(p.clamp(Vector3(-v.half_wid, 0.0, -v.half_len), Vector3(v.half_wid, v.height, v.half_len)))


func _vehicle_fire(bs: BurnState) -> EngineFire:
	if bs.parked:
		return bs.fire
	var rec := _record_of(bs.v)
	return rec.dmg.fire if rec != null else null


func _heat_around(at: Vector3, hrr_kw: float, delta: float, reach: float, source: Node3D) -> int:
	if traffic == null or world_data == null or delta <= 0.0 or hrr_kw <= 0.0 or not at.is_finite() or not is_inside_tree():
		return 0
	# Called every frame by every fire: add the time up and look at the vehicles ten times a second.
	if _heat_calls.size() > 96:
		_heat_calls.clear()
	var key := [Vector3i((at * 2.0).round()), source]
	var call: Dictionary = _heat_calls.get_or_add(key, {"acc": 0.0, "count": 0})
	call["acc"] += delta
	if call["acc"] < BURN_TICK - 0.001:
		return call["count"]
	var dt: float = call["acc"]
	call["acc"] = 0.0
	var far := minf(maxf(reach, sqrt(0.35 * hrr_kw / (4.0 * PI * Engine9Controller.FIRE_FLUX_MIN))), 40.0)
	var found: Array[BurnState] = []
	var loads := PackedFloat32Array()
	var targets: Array[Array] = []           # [body, AIVehicle or null for a parked car]
	for list: Array[TrafficManager.AIVehicle] in [traffic.vehicles, traffic.wrecks]:
		for v in list:
			if not v.is_cyclist and is_instance_valid(v.body) and not (v.crashed and list == traffic.vehicles):
				targets.append([v.body, v])
	for car: Node3D in _parked_near(at, far):
		targets.append([car, null])
	for t in targets:
		var body := t[0] as Node3D
		if body == source or body.global_position.distance_squared_to(at) > (far + 7.5) * (far + 7.5):
			continue
		if t[1] == null and body.global_position.distance_to(at) < 0.35:
			continue                         # WorldDestructionAndFire is burning this very car
		var bs := _burn_for(body, t[1])
		if bs == null:
			continue
		var d := _box_distance(body, bs.v, at)
		var flux := _radiant_flux(hrr_kw, d)
		if d < reach:
			flux = maxf(flux, Engine9Controller.FIRE_FLUX_MIN)
		if flux < Engine9Controller.FIRE_FLUX_MIN and d > 1.0:
			continue
		found.append(bs)
		loads.append(flux + (Engine9Controller.FLAME_CONTACT_KW if d <= 1.0 else 0.0))
	# Second pass: a car that stops being traffic changes the lists walked above.
	for i in range(found.size()):
		_burns[found[i].body.get_instance_id()] = found[i]
		_heat_vehicle(found[i], loads[i], dt, at)
	call["count"] = found.size()
	return found.size()


func _burn_for(body: Node3D, v: TrafficManager.AIVehicle) -> BurnState:
	## The state of this vehicle, or a fresh one that is not registered yet. null when too many are burning already.
	var id := body.get_instance_id()
	if _burns.has(id):
		return _burns[id]
	if _burns.size() >= MAX_BURNS:
		return null
	var bs := BurnState.new()
	bs.body = body
	bs.parked = v == null
	bs.v = v if v != null else _parked_size(body)
	bs.wheel = _panel_spec(bs.v)["wheel"]
	bs.rest = body.transform
	if bs.v.v15k and bs.v.wheel_nodes.size() == 4 and is_instance_valid(bs.v.wheel_nodes[0]) and is_instance_valid(bs.v.wheel_nodes[2]):
		bs.wheel = Vector3(bs.v.wheel_nodes[0].position.z, bs.v.wheel_nodes[2].position.z, bs.v.wheel_radius)
	return bs


func _parked_size(car: Node3D) -> TrafficManager.AIVehicle:
	var v := TrafficManager.AIVehicle.new()
	v.model_path = car.scene_file_path
	var box := AABB()
	var inv := car.global_transform.affine_inverse()
	for n in car.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh != null:
			var b := inv * mi.global_transform * mi.mesh.get_aabb()
			box = b if box.size == Vector3.ZERO else box.merge(b)
	if box.size != Vector3.ZERO:
		v.half_wid = box.size.x * 0.5
		v.half_len = box.size.z * 0.5
		v.height = box.end.y
	return v


func _parked_near(at: Vector3, radius: float) -> Array[Node3D]:
	## Parked cars keep their colliders in one StaticBody3D beside the car nodes: find the bodies, then look at their siblings.
	var key := Vector3i((at / 4.0).round())
	if _clock - float(_parked_scans.get(key, -INF)) > 2.0:
		if _parked_scans.size() > 64:
			_parked_scans.clear()
		_parked_scans[key] = _clock
		var ball := SphereShape3D.new()
		ball.radius = radius + 3.0
		var q := PhysicsShapeQueryParameters3D.new()
		q.shape = ball
		q.transform.origin = at
		q.collision_mask = TrafficManager.VEHICLE_LAYER
		for hit in get_world_3d().direct_space_state.intersect_shape(q, 32):
			var solid := hit["collider"] as StaticBody3D
			if solid == null or solid.get_parent() == null or _parked_hosts.has(solid.get_parent()):
				continue
			var cars: Array[Node3D] = []
			for c in solid.get_parent().get_children():
				var nm := c.scene_file_path.get_file()
				for prefix: String in PARKED_PREFIXES:
					if c is Node3D and nm.begins_with(prefix):
						cars.append(c)
						break
			_parked_hosts[solid.get_parent()] = cars
	var out: Array[Node3D] = []
	for host: Variant in _parked_hosts:
		for c: Variant in _parked_hosts[host]:
			if is_instance_valid(c) and (c as Node3D).is_visible_in_tree() and (c as Node3D).global_position.distance_squared_to(at) < (radius + 4.0) * (radius + 4.0):
				out.append(c)
	return out


func _heat_vehicle(bs: BurnState, load_kw: float, dt: float, from: Vector3) -> void:
	bs.exposed = 0.5
	if bs.wet > 0.0:
		return
	var goal := Engine9Controller.fire_equilibrium_c(load_kw)
	if goal > bs.heat_c:
		bs.heat_c += (goal - bs.heat_c) * (1.0 - exp(-dt / BURN_TAU_S))
	bs.damage = minf(100.0, bs.damage + minf(load_kw * Engine9Controller.FIRE_PCT_PER_KJ, Engine9Controller.FIRE_PCT_RATE_MAX) * BURN_RATE * dt)
	bs.pop_cool -= dt
	if bs.damage >= BURN_SCORCH_PCT:
		if bs.shade < 0.0:
			_start_char(bs)
		_char_paint(bs)
	var due := 0
	for pct in BURN_TIRE_PCT:
		due += int(bs.damage >= pct)
	if due > 4 - bs.tires.count(0) and bs.pop_cool <= 0.0:
		bs.pop_cool = 0.5
		_burst_tire(bs, from)
	if not bs.glass_out and bs.damage > BURN_TIRE_PCT[1] and (bs.heat_c >= BURN_GLASS_C or bs.damage >= BURN_GLASS_PCT):
		_shatter_glass(bs)
	if bs.damage >= BURN_IGNITE_PCT and bs.heat_c >= BURN_IGNITE_C and _vehicle_fire(bs) == null:
		_ignite_vehicle(bs)


func _ignite_vehicle(bs: BurnState) -> void:
	if bs.parked:
		if bs.burnt:
			return
		bs.fire = _build_fire(bs.body, bs.v, 0.0)
		var pos := bs.fire.root.global_position
		bs.fire.desc = "Parked %s on %s" % [_model_label(bs.v), world_data.find_nearest_street(pos.x, pos.z)]
		_step_flames(bs.fire, 0.0)
		vehicle_fire_ignited.emit(pos, bs.fire.desc)
		return
	var rec := _wreck_of(bs)
	if rec.dmg.fire == null and not rec.dmg.burnt:
		_ignite(rec, true)


func _wreck_of(bs: BurnState) -> CrashRecord:
	var rec := _record_of(bs.v)
	return rec if rec != null else _begin_crash(bs.v)


func _knock_parked_fire(bs: BurnState, amount: float) -> bool:
	bs.fire.wet = 0.6
	bs.fire.intensity -= amount
	if bs.fire.intensity > 0.03:
		return false
	_end_parked_fire(bs)
	return true


func _end_parked_fire(bs: BurnState) -> void:
	var pos := bs.fire.root.global_position
	bs.fire.root.queue_free()
	bs.fire = null
	bs.burnt = true
	_fire_out_puff(pos)
	vehicle_fire_extinguished.emit(pos)


func _cool_burn(bs: BurnState, dt: float) -> void:
	if bs == null:
		return
	bs.wet = 0.7
	bs.heat_c = move_toward(lerpf(bs.heat_c, Engine9Controller.HULL_AMBIENT_C, 1.0 - exp(-dt / 2.2)), Engine9Controller.HULL_AMBIENT_C, 12.0 * dt)


func _on_engine9_ignited(pos: Vector3) -> void:
	vehicle_fire_ignited.emit(pos, "ENGINE 9 APPARATUS on %s" % (world_data.find_nearest_street(pos.x, pos.z) if world_data != null else "scene"))


func _step_burns(delta: float) -> void:
	_burn_clock += delta
	var tick := _burn_clock >= BURN_TICK
	var dt := _burn_clock
	if tick:
		_burn_clock = 0.0
		_radiate_vehicle_fires(dt)
	var viewer := _viewer_position()
	for id: int in _burns.keys():
		var bs: BurnState = _burns[id]
		if not is_instance_valid(bs.body):
			_burns.erase(id)
			continue
		bs.exposed = maxf(0.0, bs.exposed - delta)
		bs.wet = maxf(0.0, bs.wet - delta)
		if bs.fire != null and not _step_flames(bs.fire, delta):
			_end_parked_fire(bs)
		if bs.parked and bs.sag_now != bs.sag:
			bs.sag_now = bs.sag_now.move_toward(bs.sag, 0.5 * delta)
			bs.body.transform = bs.rest * Transform3D(Basis.from_euler(Vector3(bs.sag_now.x, 0.0, bs.sag_now.y)), Vector3(0.0, bs.sag_now.z, 0.0))
		if not tick:
			continue
		var burning := _vehicle_fire(bs) != null
		if bs.exposed <= 0.0 and not burning:
			bs.heat_c = lerpf(bs.heat_c, Engine9Controller.HULL_AMBIENT_C, 1.0 - exp(-dt / 45.0))
		if bs.fx != null:
			var gassing := not burning and bs.wet <= 0.0 and bs.heat_c > 105.0
			if bs.hood.emitting != gassing:
				bs.hood.emitting = gassing
			var rubber := (burning or gassing) and bs.damage > 18.0
			if bs.rubber.emitting != rubber:
				bs.rubber.emitting = rubber
		# Forget traffic that only got warm, and singed cars once they are cold and out of sight.
		if not bs.parked and not bs.v.crashed and bs.exposed <= 0.0 and bs.heat_c < 40.0 \
				and (bs.shade < 0.0 or viewer.distance_to(bs.body.global_position) > CLEANUP_DIST):
			_end_burn(bs)


func _radiate_vehicle_fires(dt: float) -> void:
	## Burning vehicles cook themselves, each other and Engine 9. A parked neighbour needs real radiant flux here: the
	## generous BURN_REACH is for open fires, or one wreck would light up a whole queue of traffic.
	var fires: Array[Array] = []             # [body, fire position, intensity, vehicle]
	for rec in records:
		if rec.dmg.fire != null:
			fires.append([rec.v.body, rec.dmg.fire.root.global_position, rec.dmg.fire.intensity, rec.v])
	for bs: BurnState in _burns.values():
		if bs.fire != null and is_instance_valid(bs.body):
			fires.append([bs.body, bs.fire.root.global_position, bs.fire.intensity, null])
	for f in fires:
		var own := _burn_for(f[0], f[3])
		if own != null:
			_burns[own.body.get_instance_id()] = own
			_heat_vehicle(own, 12.0 + 18.0 * float(f[2]), dt, f[1])
		var hrr := BURN_CAR_HRR * float(f[2])
		_heat_around(f[1], hrr, dt, 0.0, f[0])
		if engine9 != null and engine9.is_inside_tree():
			var d := engine9.get_hull_distance(f[1])
			engine9.apply_fire_damage(_radiant_flux(hrr, d), d < 1.2, dt, f[1])
	if engine9 != null and engine9.apparatus_on_fire:
		_heat_around(engine9.get_rig_fire_pos(), engine9.get_fire_damage_state()["hrr_kw"], dt, 0.0, engine9)


func _burst_tire(bs: BurnState, from: Vector3) -> void:
	var local := bs.body.global_transform.affine_inverse() * from
	var rec := _record_of(bs.v) if not bs.parked else null
	var best := -1
	var best_d := INF
	for i in range(4):
		if bs.tires[i] == 0 and rec != null and rec.dmg.wheels_off.has(i):
			bs.tires[i] = 2                  # torn off in the crash, nothing left to burst
		if bs.tires[i] != 0:
			continue
		var d := Vector2(_tire_at(bs, i).x - local.x, _tire_at(bs, i).z - local.z).length()
		if d < best_d:
			best_d = d
			best = i
	if best < 0:
		return
	bs.tires[best] = 1
	var at := bs.body.global_transform * _tire_at(bs, best)
	_play("tire_pop", at, 11.0, _rng.randf_range(0.9, 1.12))
	var side := bs.body.global_transform.basis.x * (-1.0 if best % 2 == 0 else 1.0)
	var puff := _plume(22, 1.6, Color(0.05, 0.05, 0.052, 0.85), Vector2(0.4, 1.6), Vector2(1.8, 4.6))
	puff.mesh = _smoke_mesh
	puff.direction = (side + Vector3.UP * 0.5).normalized()
	puff.spread = 55.0
	puff.damping_min = 2.5
	puff.damping_max = 4.0
	puff.one_shot = true
	puff.explosiveness = 0.96
	puff.emitting = false
	add_child(puff)
	puff.global_position = at + side * 0.2
	puff.finished.connect(puff.queue_free)
	puff.restart()
	var drop := PackedFloat32Array([0.0, 0.0, 0.0, 0.0])
	for i in range(4):
		drop[i] = BURN_TIRE_DROP if bs.tires[i] == 1 else 0.0
	var sag := Engine9Controller.corner_sag_plane(drop, maxf(bs.wheel.y - bs.wheel.x, 1.0), bs.v.half_wid * 1.7)
	if not bs.parked:
		rec = _wreck_of(bs)
		rec.dmg.sag_goal += Vector3(sag.x - bs.sag.x, sag.y - bs.sag.y, bs.sag.z - sag.z)      # its z counts downward
		rec.asleep = false
		if bs.v.v15k and best < bs.v.wheel_nodes.size() and is_instance_valid(bs.v.wheel_nodes[best]):
			var w := bs.v.wheel_nodes[best]
			bs.squat[w] = w.scale
			w.scale = w.scale * Vector3(1.12, 0.88, 0.88)    # round at any roll angle, just with a flat's radius
	bs.sag = sag
	vehicle_tire_blown.emit(best, at)


func _tire_at(bs: BurnState, i: int) -> Vector3:
	return Vector3(bs.v.half_wid * (-0.85 if i % 2 == 0 else 0.85), bs.wheel.z, bs.wheel.x if i < 2 else bs.wheel.y)


func _shatter_glass(bs: BurnState) -> void:
	bs.glass_out = true
	var xf := bs.body.global_transform
	for at: Vector3 in [Vector3(0.0, bs.v.height * 0.78, -bs.v.half_len * 0.35), Vector3(0.0, bs.v.height * 0.78, bs.v.half_len * 0.3)]:
		_burst(xf * at, xf.basis.y * 2.0, 0.7)
	_play("glass", xf * Vector3(0.0, bs.v.height * 0.8, 0.0), 2.0, _rng.randf_range(0.85, 1.0))
	var rec := _record_of(bs.v) if not bs.parked else null
	if rec != null:
		var mid := xf.origin
		_spawn_debris(rec, mid + Vector3.UP * 0.7, Vector3.ZERO, 0.5, _ground_y(rec, mid.x, mid.z), false)
		if rec.dmg.shown.has("Windshield_Spiderweb"):
			(rec.dmg.shown["Windshield_Spiderweb"] as Node3D).visible = false
		rec.dmg.state["Windshield"] = "out"
	_char_paint(bs, true)


func _start_char(bs: BurnState) -> void:
	## Gives this vehicle its own copy of every material it wears, and the smoke that comes off hot paint & rubber.
	bs.shade = 0.0
	var rec := _record_of(bs.v) if not bs.parked else null
	for n in bs.body.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null or mi.material_override != null or rec != null and rec.dmg.root != null and rec.dmg.root.is_ancestor_of(mi):
			continue
		for s in range(mi.mesh.get_surface_count()):
			var src := mi.get_active_material(s) as BaseMaterial3D
			if src == null:
				continue
			if not bs.looks.has(src):
				bs.looks[src] = _make_look(src)
			bs.swaps.append([mi, s, mi.get_surface_override_material(s), (bs.looks[src] as BurnLook).mat])
			mi.set_surface_override_material(s, (bs.looks[src] as BurnLook).mat)
	if rec != null:
		for part in rec.parts:               # the next crumple rebuilds the mesh from these
			for i in range(part.mats.size()):
				if bs.looks.has(part.mats[i]):
					part.mats[i] = (bs.looks[part.mats[i]] as BurnLook).mat
	bs.fx = Node3D.new()
	bs.fx.name = "FireDamageFX"
	bs.body.add_child(bs.fx)
	bs.hood = _plume(26, 3.4, Color(0.17, 0.17, 0.18, 0.46), Vector2(0.7, 2.3), Vector2(0.6, 1.6))
	bs.hood.name = "HoodPyrolysis"
	bs.hood.position = Vector3(0.0, bs.v.height * 0.58, -bs.v.half_len * 0.62)
	bs.rubber = _plume(28, 3.2, Color(0.05, 0.05, 0.053, 0.72), Vector2(0.4, 1.7), Vector2(0.5, 1.4))
	bs.rubber.name = "TireSmoke"
	bs.rubber.emission_shape = CPUParticles3D.EMISSION_SHAPE_POINTS
	var spots := PackedVector3Array()
	for i in range(4):
		spots.append(_tire_at(bs, i) + Vector3(0.12 if i % 2 == 1 else -0.12, 0.15, 0.0))
	bs.rubber.emission_points = spots
	for e: CPUParticles3D in [bs.hood, bs.rubber]:
		e.mesh = _smoke_mesh
		e.emitting = false
		bs.fx.add_child(e)


func _make_look(src: BaseMaterial3D) -> BurnLook:
	var k := BurnLook.new()
	k.mat = src.duplicate() as BaseMaterial3D
	k.albedo = src.albedo_color
	k.rough = src.roughness
	k.metal = src.metallic
	k.spec = src.metallic_specular
	k.coat = src.clearcoat
	k.glow = src.emission_energy_multiplier
	k.see_through = src.transparency
	var nm := src.resource_name.to_lower()
	k.glass = ("glass" in nm or "window" in nm) and not "light" in nm
	return k


func _char_paint(bs: BurnState, force: bool = false) -> void:
	## Gloss goes first and the colour browns, then everything ends up matte black-grey.
	var c := clampf((bs.damage - BURN_SCORCH_PCT + 3.0) / 75.0, 0.0, 1.0)
	if not force and c - bs.shade < 0.01:
		return
	bs.shade = c
	var dull := smoothstep(0.0, 0.45, c)
	var burnt := smoothstep(0.15, 0.95, c)
	for look: BurnLook in bs.looks.values():
		var m := look.mat
		if look.glass and bs.glass_out:
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			m.albedo_color = Color(0.02, 0.02, 0.02, 0.10)     # crumbs & soot round the edge of an empty frame
			m.clearcoat = 0.0
			m.metallic_specular = 0.0
			m.roughness = 0.95
			continue
		m.albedo_color = _burnt_colour(look.albedo, dull, burnt)
		m.roughness = lerpf(look.rough, 0.95, dull)
		m.metallic = lerpf(look.metal, 0.05, dull)
		m.metallic_specular = lerpf(look.spec, 0.15, dull)
		m.clearcoat = look.coat * (1.0 - dull)
		m.emission_energy_multiplier = look.glow * (1.0 - burnt)
	var rec := _record_of(bs.v) if not bs.parked else null
	if rec != null and rec.dmg.paint != null:      # panels added by the crash
		if bs.kit_paint == Color.TRANSPARENT:
			bs.kit_paint = rec.dmg.paint.albedo_color
		rec.dmg.paint.albedo_color = _burnt_colour(bs.kit_paint, dull, burnt)
		rec.dmg.paint.roughness = maxf(rec.dmg.paint.roughness, 0.95 * dull)
		rec.dmg.paint.clearcoat = minf(rec.dmg.paint.clearcoat, 1.0 - dull)


static func _burnt_colour(base: Color, dull: float, burnt: float) -> Color:
	var brown := Color(base.r * 0.46 + 0.035, base.g * 0.38 + 0.020, base.b * 0.33 + 0.012)
	return Color(base.lerp(brown, dull).lerp(Color(0.028, 0.025, 0.024), burnt), base.a)


func _end_burn(bs: BurnState, rec: CrashRecord = null) -> void:
	## As if it never happened. rec: its wreck, when that is being cleared away right after.
	_burns.erase(bs.body.get_instance_id() if is_instance_valid(bs.body) else 0)
	if rec == null and is_instance_valid(bs.body) and not bs.parked:
		rec = _record_of(bs.v)
	for look: BurnLook in bs.looks.values():     # whoever still holds our copy sees sound paint again
		var m := look.mat
		m.transparency = look.see_through
		m.albedo_color = look.albedo
		m.roughness = look.rough
		m.metallic = look.metal
		m.metallic_specular = look.spec
		m.clearcoat = look.coat
		m.emission_energy_multiplier = look.glow
	for sw in bs.swaps:
		if not is_instance_valid(sw[0]):
			continue
		var mi := sw[0] as MeshInstance3D
		var s: int = sw[1]
		if s < mi.get_surface_override_material_count() and mi.get_surface_override_material(s) == sw[3]:
			mi.set_surface_override_material(s, sw[2])
	if rec != null and not bs.looks.is_empty():
		var back := {}
		for src: Material in bs.looks:
			back[(bs.looks[src] as BurnLook).mat] = src
		for part in rec.parts:
			for i in range(part.mats.size()):
				part.mats[i] = back.get(part.mats[i], part.mats[i])
			for i in range(part.overrides.size()):
				if back.has(part.overrides[i]):
					var src: Material = back[part.overrides[i]]
					part.overrides[i] = null if part.original.surface_get_material(i) == src else src
	for w: Variant in bs.squat:
		if is_instance_valid(w):
			(w as Node3D).scale = bs.squat[w]
	for n: Node3D in [bs.fx, bs.fire.root if bs.fire != null else null]:
		if is_instance_valid(n):
			n.get_parent().remove_child(n)
			n.queue_free()
	bs.fire = null
	if bs.parked and is_instance_valid(bs.body) and bs.sag_now != Vector3.ZERO:
		bs.body.transform = bs.rest
	bs.looks.clear()
	bs.swaps.clear()


# --- Damage API -------------------------------------------------------------------------------------------------

func apply_repeated_impact_to_nearest(pos: Vector3, impact_dir: Vector3, speed_mps: float) -> Dictionary:
	## One more hit on the vehicle nearest to pos (within 30 m), crashed already or not. impact_dir: travel direction of
	## whatever hits it. Returns {hit, vehicle_id, pos, zone, ...} plus the keys of one get_crash_damage_summary() wreck.
	var dir := _flat(impact_dir).normalized()
	if traffic == null or dir == Vector3.ZERO or speed_mps <= 0.0:
		return {"hit": false}
	var best: TrafficManager.AIVehicle = null
	var best_d := 30.0
	for list: Array[TrafficManager.AIVehicle] in [traffic.vehicles, traffic.wrecks]:
		for v in list:
			var dist := _flat(v.body.global_position - pos).length()
			if not v.is_cyclist and dist < best_d:
				best_d = dist
				best = v
	if best == null:
		return {"hit": false}
	var rec := _record_of(best)
	if rec == null:
		rec = _begin_crash(best)
	var body := best.body
	var local := body.global_transform.basis.inverse() * dir
	var tx := best.half_wid / maxf(absf(local.x), 0.001)
	var tz := best.half_len / maxf(absf(local.z), 0.001)
	var point := body.global_transform * (-local * minf(tx, tz))
	rec.asleep = false
	var share := ENGINE9_LIVE_MASS_KG / (ENGINE9_LIVE_MASS_KG + best.mass)
	var dv := dir * speed_mps * share * 0.5
	_kick(rec, dv, 0.0)
	_damage(rec, point, dir, clampf(speed_mps / 14.0, 0.0, 1.0), 0.6, speed_mps, dv.length(), false)
	var out := _damage_info(rec)
	out["hit"] = true
	out["pos"] = point
	out["zone"] = rec.dmg.last_zone
	return out


func _damage_info(rec: CrashRecord) -> Dictionary:
	var d := rec.dmg
	var doors := {}
	for part: String in d.state:
		if part.begins_with("Door"):
			doors[part] = d.state[part]
	return {
		"vehicle_id": rec.v.body.get_instance_id(), "vehicle": rec.v.model_path.get_file().get_basename(), "site": rec.site,
		"damage": d.damage, "stage": d.stage, "hits": d.hits, "zones": d.zones.duplicate(),
		"bumper_front": d.state.get("Bumper_Front", "on"), "bumper_rear": d.state.get("Bumper_Rear", "on"),
		"hood": d.state.get("Hood_Panel", "shut"), "trunk": d.state.get("Trunk_Lid", "shut"), "doors": doors,
		"windshield": d.state.get("Windshield", "intact"), "wheels_off": d.wheels_off.size(),
		"engine_bay": d.shown.has("Engine_Bay_Interior"), "cabin": d.shown.has("Cabin_Interior_Reveal"),
		"airbag": d.shown.has("Cabin_Interior_Reveal"), "mass_kg": rec.v.mass, "rigidity": rec.rigidity,
		"delta_v_mps": rec.hardest_delta_v, "cabin_intrusion_m": _cabin_intrusion(rec), "occupant_triage": occupant_triage(rec.hardest_delta_v, _cabin_intrusion(rec)),
		"puddles": d.puddles.size(), "steam": rec.steam != null and rec.steam.emitting, "on_fire": d.fire != null,
	}


func get_crash_damage_summary() -> Dictionary:
	## {wrecks: [one dictionary per wreck], max_stage, active_parts, settled_parts, total_parts, part_cap, puddles, fires}
	var wrecks: Array[Dictionary] = []
	var top := 0
	var puddles := 0
	var fires := 0
	for rec in records:
		wrecks.append(_damage_info(rec))
		top = maxi(top, rec.dmg.stage)
		puddles += rec.dmg.puddles.size()
		fires += int(rec.dmg.fire != null)
	for bs: BurnState in _burns.values():
		fires += int(bs.fire != null)
	var active := 0
	for lp in _loose:
		active += int(not lp.frozen)
	return {"wrecks": wrecks, "max_stage": top, "active_parts": active, "settled_parts": _loose.size() - active, "total_parts": _loose.size(),
		"part_cap": MAX_LOOSE_PARTS, "puddles": puddles, "fires": fires}


# --- Staged damage ----------------------------------------------------------------------------------------------

func _stage_damage(rec: CrashRecord, zone: String, damage: float) -> bool:
	## Common part of every staged wreck: history, lamps, glass, cabin with the airbags out. False when there is no kit.
	var d := rec.dmg
	d.damage = damage
	d.stage = _stage_of(rec, damage)
	d.hits = 1
	d.zones[zone] = damage
	d.last_zone = zone
	if zone != "rear":
		_break_lamps(rec, true)
	else:
		_break_lamps(rec, false)
	if not d.kit:
		return false
	_kit_ready(rec)
	if d.stage >= 2:
		_mount_core(rec)
	_blow_windshield(rec, true)
	return true


func _stage_front_end(rec: CrashRecord, bumper_at: Vector3, bumper_yaw: float, hood_deg: float, leak_shift: float = 0.0) -> void:
	## Hood up over the engine, bumper on the asphalt, steam, oil & coolant.
	_loosen_bumper(rec, "Bumper_Front")
	_drop_shown(rec, "Bumper_Front")
	_lay_part(rec, "Bumper_Front", bumper_at, bumper_yaw)
	_trim_ends(rec)
	_pop_hood(rec, hood_deg, true)
	_thicken_smoke(rec)
	_pour(rec, true, leak_shift)


func _drop_shown(rec: CrashRecord, part: String) -> void:
	var node: Node = rec.dmg.shown.get(part)
	if node != null:
		rec.dmg.shown.erase(part)
		rec.dmg.root.remove_child(node)
		node.queue_free()
	rec.dmg.state[part] = "off"


func _dress_mvc(ra: CrashRecord, rb: CrashRecord, pos_a: Vector3, hit_b: Vector2) -> void:
	## a drove its nose into b. b carries the jammed door, so nothing on that side is touched.
	var body_a := ra.v.body.global_transform
	var right := _flat(body_a.basis.x).normalized()
	var fwd := -_flat(body_a.basis.z).normalized()
	if _stage_damage(ra, "front", 2.3):
		_stage_front_end(ra, pos_a + right * (ra.v.half_wid + 1.15) + fwd * ra.v.half_len * 0.55, ra.yaw + 0.9, _rng.randf_range(38.0, 48.0))
		var out := pos_a - right * (ra.v.half_wid + 1.6) - fwd * 0.6
		_shear_wheel(ra, 0, Vector3.ZERO, false)
		var wheel := _throw_part(ra, "Wheel_Detached", Transform3D(Basis.from_scale(Vector3.ONE * (ra.dmg.spec["wheel"] as Vector3).z / 0.34), out), Vector3.ZERO, Vector3.ZERO)
		if wheel != null:             # flat on its side
			var n := _road_normal(ra, out.x, out.z)
			var b := Basis(Quaternion(Vector3.RIGHT, n))
			wheel.body.global_transform = Transform3D(b, Vector3(out.x, _ground_y(ra, out.x, out.z) + 0.115, out.z))
			_freeze_loose(wheel)
		_pop_door_open(ra, "Door_FR", 48.0, true)
		ra.dmg.sag = ra.dmg.sag_goal
		_rest_pose(ra, pos_a)
	var zone := ("right" if hit_b.x > 0.0 else "left") if absf(hit_b.x) >= 1.0 else ("front" if hit_b.y < 0.0 else "rear")
	if not _stage_damage(rb, zone, 2.2):
		return
	if zone == "front":
		_loosen_bumper(rb, "Bumper_Front")
		_pop_hood(rb, 34.0, true)
		_thicken_smoke(rb)
		_pour(rb, true)
	elif zone == "rear":
		_loosen_bumper(rb, "Bumper_Rear")
		_pop_trunk(rb, 52.0, true)
	else:
		_loosen_bumper(rb, "Bumper_Front")
		_pop_hood(rb, 30.0, true)


func _probe_parked(pos: Vector3, vel: Vector3, dir: Vector3, right: Vector3, reach: float) -> void:
	## Parked cars are static props drawn elsewhere, so they cannot crumple. They still shed glass, sparks, a bumper and oil.
	if _parked_cool > 0.0:
		return
	var space := get_world_3d().direct_space_state
	for k in range(3):
		var from := pos + Vector3.UP * 0.8 + dir * (Engine9Controller.HULL_HALF_LEN - 1.0) + right * (float(k - 1) * 0.9 * Engine9Controller.HULL_HALF_WID)
		var hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(from, from + dir * reach, 4, [engine9.get_rid()]))
		# Traffic is an AnimatableBody3D and so a StaticBody3D too, but _engine9_contact() deals with that, at the real closing speed
		if hit.is_empty() or not hit["collider"] is StaticBody3D or traffic.find_vehicle(hit["collider"]) != null:
			continue
		var n := _flat(hit["normal"]).normalized()
		var closing := -vel.dot(n)
		if n == Vector3.ZERO or closing < 4.0:
			continue
		_parked_cool = 1.0
		var at: Vector3 = hit["position"]
		var key := Vector3i((at / 4.0).round())
		var total := minf(float(_parked_damage.get(key, 0.0)) + damage_for_speed(closing) * (REPEAT_FACTOR if _parked_damage.has(key) else 1.0), MAX_DAMAGE)
		_parked_damage[key] = total
		var stage := stage_for_damage(total)
		var severity := clampf(closing / 14.0, 0.0, 1.0)
		_burst(at, vel * 0.3, severity)
		_scrape.spray(at, n * 2.0, 20.0 + 70.0 * severity, pos.y, _rng)
		_play("crash" if severity > 0.3 else "crunch", at, lerpf(-4.0, 6.0, severity), _rng.randf_range(0.9, 1.1))
		_play("glass", at, lerpf(-9.0, 1.0, severity), 1.0)
		if stage >= 2:
			var yaw := atan2(n.x, n.z) + PI
			_throw_part(null, "Bumper_Front", Transform3D(Basis(Vector3.UP, yaw), at + n * 0.3 - Vector3.UP * 0.3),
				vel * 0.3 + right * _rng.randf_range(-3.0, 3.0) + Vector3.UP * 2.4, Vector3(1.0, 4.0, 2.0))
		var model := _parked_model(hit["collider"])
		var struck := hit["collider"] as StaticBody3D
		var hull := struck.shape_owner_get_owner(struck.shape_find_owner(int(hit["shape"]))) as CollisionShape3D
		engine9.apply_crash_damage(closing, at, n, mass_for_model(model, hull_mass(hull)) * rigidity_for_model(model), "PARKED VEHICLE")
		vehicle_collision_reported.emit(at, closing, stage, true)
		return


## GLB a parked vehicle's collider belongs to, or "" for the ones that share a body.
func _parked_model(body: Variant) -> String:
	var up := body as Node
	while up != null and up != get_parent():
		if VEHICLE_MASS_KG.has(model_key(up.scene_file_path)):
			return up.scene_file_path
		up = up.get_parent()
	return ""


# --- Lights & VFX -----------------------------------------------------------------------------------------------

func _process(delta: float) -> void:
	if traffic == null:
		return
	var hazard := fposmod(_clock, 0.70) < 0.36
	for rec in records:
		_update_lights(rec, hazard)
	_update_audio()


func _update_lights(rec: CrashRecord, hazard: bool) -> void:
	var v := rec.v
	if v.tail_mesh == null or traffic._amber_mats.size() < 2:
		return
	var amber := traffic._amber_mats[1 if hazard else 0]
	v.turn_l_mesh.material_override = amber
	v.turn_r_mesh.material_override = amber
	v.tail_mesh.material_override = traffic._tail_mats[0 if rec.dmg.tail_out else 1]
	# Loose wiring: irregular bursts, mostly dark once the front end is badly hit.
	var t := _clock + rec.phase * 10.0
	var noise := sin(t * 31.0) * sin(t * 17.3) + 0.5 * sin(t * 4.1)
	var lit := noise > clampf(rec.front_damage, 0.0, 0.8) - 0.25 and not rec.dmg.head_out
	v.head_mesh.material_override = traffic._head_mats[1 if lit else 0]
	if rec.head_glow != null:
		rec.head_glow.emission_energy_multiplier = rec.head_glow_energy if lit else 0.0


func _build_shared_resources() -> void:
	_skid_mat = StandardMaterial3D.new()
	_skid_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_skid_mat.vertex_color_use_as_albedo = true
	_skid_mat.albedo_color = Color(0.018, 0.018, 0.020, 0.92)
	_skid_mat.roughness = 0.78
	_skid_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_skid_mat.render_priority = 1

	var glass := StandardMaterial3D.new()
	glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glass.albedo_color = Color(0.60, 0.67, 0.65, 0.42)
	glass.roughness = 0.04
	glass.metallic_specular = 0.9
	_glass_mesh = BoxMesh.new()
	_glass_mesh.size = Vector3(0.020, 0.012, 0.017)
	_glass_mesh.material = glass
	var trim := StandardMaterial3D.new()
	trim.albedo_color = Color(0.05, 0.05, 0.055)
	trim.roughness = 0.6
	_trim_mesh = PrismMesh.new()
	_trim_mesh.size = Vector3(0.17, 0.02, 0.10)
	_trim_mesh.material = trim

	var spark := StandardMaterial3D.new()
	spark.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	spark.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	spark.albedo_color = Color(0.80, 0.85, 0.84, 0.70)
	spark.roughness = 0.05
	_spark_mesh = QuadMesh.new()
	_spark_mesh.size = Vector2(0.022, 0.022)
	_spark_mesh.material = spark

	var fade := Gradient.new()
	fade.set_color(0, Color(1, 1, 1, 1))
	fade.set_color(1, Color(1, 1, 1, 0))
	fade.add_point(0.45, Color(1, 1, 1, 0.55))
	var tex := GradientTexture2D.new()
	tex.gradient = fade
	tex.width = 64
	tex.height = 64
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(0.5, 0.0)
	var puff := StandardMaterial3D.new()
	puff.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	puff.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	puff.vertex_color_use_as_albedo = true
	puff.albedo_texture = tex
	puff.roughness = 1.0
	puff.metallic_specular = 0.0
	puff.proximity_fade_enabled = true
	puff.proximity_fade_distance = 0.5
	_puff_mesh = QuadMesh.new()
	_puff_mesh.size = Vector2.ONE
	_puff_mesh.material = puff
	var oily := puff.duplicate() as StandardMaterial3D
	oily.albedo_texture = _wisp_texture()
	_smoke_mesh = QuadMesh.new()
	_smoke_mesh.size = Vector2.ONE
	_smoke_mesh.material = oily
	_build_breach_resources()

	_door_mat = StandardMaterial3D.new()
	_door_mat.vertex_color_use_as_albedo = true
	_door_mat.vertex_color_is_srgb = true
	_door_mat.metallic = 0.40
	_door_mat.roughness = 0.20
	_door_mat.clearcoat_enabled = true
	_door_mat.clearcoat = 0.8
	_door_mat.clearcoat_roughness = 0.08
	if _sparks == null:
		var hot := StandardMaterial3D.new()
		hot.albedo_color = Color(0.0, 0.0, 0.0)
		hot.emission_enabled = true
		hot.emission = Color(1.0, 0.42, 0.06)
		hot.emission_energy_multiplier = 7.0
		var chip := BoxMesh.new()
		chip.size = Vector3(0.0045, 0.0045, 0.045)
		chip.material = hot
		_sparks = SparkPool.new()
		_sparks.name = "SpreaderSparks"
		_sparks.build(SPARK_COUNT, chip)
		add_child(_sparks)
		_scrape = SparkPool.new()
		_scrape.name = "ScrapeSparks"
		_scrape.build(SCRAPE_COUNT, chip)
		add_child(_scrape)

	_liner_mat = StandardMaterial3D.new()
	_liner_mat.vertex_color_use_as_albedo = true
	_liner_mat.roughness = 0.95
	_liner_mat.metallic_specular = 0.2
	_core_mat = _liner_mat.duplicate() as StandardMaterial3D
	_core_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_puddles["Puddle_Oil"] = _puddle_mesh(Color(0.045, 0.040, 0.038), 0.90, 11, 1)
	_puddles["Puddle_Coolant"] = _puddle_mesh(Color(0.03, 0.25, 0.21), 0.66, 27, 2)
	var steel := StandardMaterial3D.new()
	steel.albedo_color = Color(0.48, 0.45, 0.43)
	steel.metallic = 0.85
	steel.roughness = 0.42
	_rotor_mesh = CylinderMesh.new()
	_rotor_mesh.top_radius = ROTOR_RADIUS
	_rotor_mesh.bottom_radius = ROTOR_RADIUS
	_rotor_mesh.height = 0.05
	_rotor_mesh.radial_segments = 24
	_rotor_mesh.rings = 1
	_rotor_mesh.material = steel
	_loose_phys = PhysicsMaterial.new()
	_loose_phys.friction = 0.65
	_loose_phys.bounce = 0.22
	var flame := StandardMaterial3D.new()
	flame.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	flame.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	flame.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	flame.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	flame.vertex_color_use_as_albedo = true
	flame.vertex_color_is_srgb = true
	flame.albedo_color = Color(FLAME_HDR, FLAME_HDR, FLAME_HDR).linear_to_srgb()     # unshaded materials ignore emission
	flame.albedo_texture = _flame_texture()
	_flame_mesh = QuadMesh.new()
	_flame_mesh.size = Vector2(0.62, 1.0)
	_flame_mesh.material = flame


## One ragged tongue of flame, wide & bright at the bottom, orange-red toward its rim and tip.
func _flame_texture() -> ImageTexture:
	const W := 64
	const H := 96
	var noise := FastNoiseLite.new()
	noise.seed = 9
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.fractal_octaves = 3
	noise.frequency = 0.045
	var img := Image.create_empty(W, H, false, Image.FORMAT_RGBA8)
	for y in range(H):
		var up := 1.0 - (float(y) + 0.5) / H
		for x in range(W):
			var u := (float(x) + 0.5) / W * 2.0 - 1.0 + 0.45 * up * noise.get_noise_2d(7.0, y * 1.4)
			var wide := 0.80 * pow(1.0 - up, 0.62) * smoothstep(0.0, 0.16, up) + 0.02
			var a := (1.0 - smoothstep(0.25, 1.0, absf(u) / wide)) * clampf(0.75 + 0.9 * noise.get_noise_2d(x * 1.6, y * 0.7), 0.0, 1.0)
			var hot := 1.0 - clampf(absf(u) / wide * 0.75 + up * 0.55 - 0.15, 0.0, 1.0)
			var tint := Color(1.0, 0.42, 0.14).lerp(Color.WHITE, smoothstep(0.1, 0.75, hot))
			img.set_pixel(x, y, Color(tint, a * smoothstep(0.0, 0.06, 1.0 - absf(u) * 0.9)))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


## Glossy film of liquid on asphalt: irregular outline, feathered rim, and a darker damp border around the tinted middle.
func _puddle_mesh(tint: Color, alpha: float, noise_seed: int, priority: int) -> PlaneMesh:
	const SIZE := 128
	var noise := FastNoiseLite.new()
	noise.seed = noise_seed
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.fractal_octaves = 3
	noise.frequency = 0.9
	var damp := Color(0.03, 0.032, 0.035)
	var img := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RGBA8)
	for y in range(SIZE):
		for x in range(SIZE):
			var q := (Vector2(x + 0.5, y + 0.5) / SIZE) * 2.0 - Vector2.ONE
			var r := q.length()
			var way := q / maxf(r, 0.001)
			var edge := 0.74 + 0.22 * noise.get_noise_2d(way.x * 1.3, way.y * 1.3) + 0.05 * noise.get_noise_2d(q.x * 4.0 + 9.0, q.y * 4.0)
			var t := r / edge                                  # 1 = rim
			var body := 1.0 - smoothstep(0.66, 0.90, t)
			var a := lerpf(0.55, alpha, body) * (1.0 - smoothstep(0.78, 1.04, t)) * (1.0 - smoothstep(0.90, 1.0, r))
			img.set_pixel(x, y, Color(damp.lerp(tint, body), a))
	img.generate_mipmaps()
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.albedo_texture = ImageTexture.create_from_image(img)
	m.roughness = 0.06
	m.metallic = 0.15
	m.metallic_specular = 0.6
	m.clearcoat_enabled = true
	m.clearcoat = 1.0
	m.clearcoat_roughness = 0.04
	m.render_priority = priority
	var mesh := PlaneMesh.new()
	mesh.size = Vector2.ONE * 1.4                              # the visible part is about 1.1 m wide
	mesh.material = m
	return mesh


## Round soft puff with its alpha torn into wisps by fractal noise.
func _wisp_texture() -> ImageTexture:
	const SIZE := 96
	var noise := FastNoiseLite.new()
	noise.seed = 34
	noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	noise.fractal_type = FastNoiseLite.FRACTAL_FBM
	noise.fractal_octaves = 4
	noise.frequency = 0.034
	var img := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RGBA8)
	for y in range(SIZE):
		for x in range(SIZE):
			var r := Vector2(x + 0.5, y + 0.5).distance_to(Vector2.ONE * SIZE * 0.5) / (SIZE * 0.5)
			var n := 0.5 + 0.5 * noise.get_noise_2d(x, y)
			var a := (1.0 - smoothstep(0.0, 1.0, r)) * smoothstep(0.28, 0.72, n - 0.18 * r)
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, a))
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)


func _plume(amount: int, life: float, tint: Color, size: Vector2, speed: Vector2) -> CPUParticles3D:
	var e := CPUParticles3D.new()
	e.mesh = _puff_mesh
	e.amount = amount
	e.lifetime = life
	e.local_coords = false
	e.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	e.emission_box_extents = Vector3(0.45, 0.05, 0.25)
	e.direction = Vector3.UP
	e.spread = 16.0
	e.gravity = Vector3(0.35, 0.5, 0.12)
	e.initial_velocity_min = speed.x
	e.initial_velocity_max = speed.y
	e.angle_min = -180.0
	e.angle_max = 180.0
	e.scale_amount_min = size.x
	e.scale_amount_max = size.y
	var grow := Curve.new()
	grow.add_point(Vector2(0.0, 0.25))
	grow.add_point(Vector2(1.0, 1.0))
	e.scale_amount_curve = grow
	var ramp := Gradient.new()
	ramp.set_color(0, Color(tint, 0.0))
	ramp.set_color(1, Color(tint, 0.0))
	ramp.add_point(0.12, tint)
	ramp.add_point(0.55, Color(tint, tint.a * 0.5))
	e.color_ramp = ramp
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	e.visibility_range_end = 260.0
	return e


func _style_wreck_materials(node: Node, paint_col: Color) -> void:
	## Gives staged MVC wrecks distinct rich PNW metallic clearcoat paints + solid glossy privacy glass!
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh:
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D:
					var sm := mat as StandardMaterial3D
					var nm := sm.resource_name.to_lower()
					if "glass" in nm or "window" in nm:
						var gdup := sm.duplicate() as StandardMaterial3D
						gdup.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
						gdup.cull_mode = BaseMaterial3D.CULL_BACK
						gdup.albedo_color = Color(0.025, 0.036, 0.050, 1.0)
						gdup.metallic = 0.22
						gdup.roughness = 0.045
						gdup.metallic_specular = 1.0
						gdup.clearcoat_enabled = true
						gdup.clearcoat = 1.0
						gdup.clearcoat_roughness = 0.02
						mi.set_surface_override_material(s, gdup)
					elif "body" in nm or "paint" in nm or "hood" in nm or "door" in nm:
						var pdup := sm.duplicate() as StandardMaterial3D
						pdup.albedo_color = paint_col
						pdup.metallic = 0.46
						pdup.roughness = 0.18
						pdup.clearcoat_enabled = true
						pdup.clearcoat = 1.0
						pdup.clearcoat_roughness = 0.05
						mi.set_surface_override_material(s, pdup)
	for c in node.get_children():
		_style_wreck_materials(c, paint_col)


func _start_plume(rec: CrashRecord) -> void:
	var v := rec.v
	if v.is_cyclist:
		return
	var at := Vector3(0.0, minf(v.height * 0.55, 1.15), -v.half_len * 0.74)
	rec.steam = _plume(78, 2.6, Color(0.95, 0.97, 0.99, 0.68), Vector2(0.85, 2.15), Vector2(1.6, 3.4))
	rec.steam.name = "RadiatorSteam"
	rec.steam.position = at
	rec.steam.emitting = rec.dmg.fire == null and not rec.dmg.burnt
	v.body.add_child(rec.steam)
	rec.smoke = _plume(18, 4.0, Color(0.24, 0.25, 0.27, 0.24), Vector2(1.0, 2.8), Vector2(0.9, 1.9))
	rec.smoke.mesh = _smoke_mesh
	rec.smoke.name = "HoodSmoke"
	rec.smoke.position = at + Vector3(0.18, 0.05, 0.3)
	v.body.add_child(rec.smoke)


func _spawn_debris(rec: CrashRecord, at: Vector3, fling: Vector3, severity: float, ground: float, settled: bool) -> void:
	if rec.debris.size() >= 4:
		return
	var pane := _broken_pane(rec, at)
	var f := DebrisField.new()
	add_child(f)
	f.build(at, fling.limit_length(6.0) * 0.45, int(lerpf(30.0, 95.0, severity)), int(lerpf(4.0, 16.0, severity)), ground, _glass_mesh, _trim_mesh, _rng,
		pane, _ground_y(rec, pane.x, pane.z), lerpf(1.5, 4.2, clampf(severity, 0.0, 1.0)))
	if settled:
		for _i in range(120):
			if not f.step(1.0 / 30.0):
				break
	rec.debris.append(f)


func _broken_pane(rec: CrashRecord, at: Vector3) -> Vector3:
	## The window nearest to a blow at `at`: windshield, tailgate glass or the door windows on that side.
	var v := rec.v
	var s := rec.dmg.spec if rec.dmg.spec.has("shield") else _panel_spec(v)
	var p := v.body.global_transform.affine_inverse() * at
	var pair: Array = s["shield"] if p.z < 0.0 else s["hatch"]
	var mid := ((pair[0] as Vector2) + (pair[1] as Vector2)) * 0.5
	var q := Vector3(clampf(p.x, -v.half_wid * 0.4, v.half_wid * 0.4), mid.y, mid.x)
	if absf(p.x) / v.half_wid > absf(p.z) / v.half_len:
		q = Vector3(signf(p.x) * v.half_wid, v.height * 0.72, clampf(p.z, -v.half_len * 0.35, v.half_len * 0.4))
	return v.body.global_transform * q


func _burst(at: Vector3, fling: Vector3, severity: float) -> void:
	## Glittering glass spray plus a puff of dust & airbag powder. Both free themselves.
	var g := CPUParticles3D.new()
	g.mesh = _spark_mesh
	g.amount = int(lerpf(40.0, 130.0, severity))
	g.lifetime = 0.7
	g.gravity = Vector3(0.0, -9.8, 0.0)
	g.direction = (fling * 0.2 + Vector3.UP).normalized()
	g.spread = 70.0
	g.initial_velocity_min = 1.5
	g.initial_velocity_max = lerpf(2.6, 5.0, severity)
	g.scale_amount_min = 0.6
	g.scale_amount_max = 2.0
	var d := _plume(14, 1.3, Color(0.62, 0.60, 0.57, 0.30), Vector2(0.6, 1.8), Vector2(0.6, 2.2))
	d.spread = 80.0
	for e: CPUParticles3D in [g, d]:
		e.one_shot = true
		e.explosiveness = 0.95
		e.emitting = false
		add_child(e)
		e.global_position = at
		e.finished.connect(e.queue_free)
		e.restart()


# --- Audio ------------------------------------------------------------------------------------------------------

func _build_voices() -> void:
	if not _voices.is_empty():
		return
	for i in range(7):
		var gen := AudioStreamGenerator.new()
		gen.mix_rate = SAMPLE_RATE
		gen.buffer_length = 2.0 if i < 6 else 0.25
		var pl := AudioStreamPlayer3D.new()
		pl.stream = gen
		pl.unit_size = 14.0 if i < 6 else 4.0
		pl.max_distance = 260.0 if i < 6 else 45.0
		add_child(pl)
		if i < 6:
			pl.name = "CrashVoice_%d" % i
			_voices.append(pl)
			_voice_until.append(0.0)
		else:
			pl.name = "SteamHiss"
			pl.volume_db = -7.0
			_hiss = pl


func _wait_for_sounds() -> void:
	if _sound_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_sound_task)
		_sound_task = -1


func _play(sound: String, at: Vector3, volume_db: float, pitch: float, seconds: float = 10.0) -> void:
	if not is_inside_tree() or _voices.is_empty():
		return
	_wait_for_sounds()
	# The voice that finishes first, so a new crash never cuts off the newest one.
	var k := 0
	for i in range(_voices.size()):
		if _voice_until[i] < _voice_until[k]:
			k = i
	var pl := _voices[k]
	pl.stop()
	pl.global_position = at
	pl.volume_db = volume_db
	pl.pitch_scale = pitch
	pl.play()
	var pb := pl.get_stream_playback() as AudioStreamGeneratorPlayback
	var buf: PackedVector2Array = _sounds[sound]
	var n := mini(buf.size(), int(seconds * SAMPLE_RATE))
	if pb == null:
		return
	buf = buf.slice(0, mini(n, pb.get_frames_available()))
	var tail := mini(2600, buf.size())
	for i in range(tail):
		buf[buf.size() - 1 - i] *= float(i) / float(tail)
	pb.push_buffer(buf)
	_voice_until[k] = _clock + float(buf.size()) / float(SAMPLE_RATE) / pitch + 0.1


func _update_audio() -> void:
	for i in range(_voices.size()):
		if _voices[i].playing and _clock > _voice_until[i]:
			_voices[i].stop()
	if _hiss == null or _sound_task >= 0 and not WorkerThreadPool.is_task_completed(_sound_task):
		return
	var viewer := _viewer_position()
	var near: CrashRecord = null
	var best := 45.0
	for rec in records:
		if rec.steam != null and rec.steam.emitting and rec.steam.global_position.distance_to(viewer) < best:
			best = rec.steam.global_position.distance_to(viewer)
			near = rec
	if near == null:
		if _hiss.playing:
			_hiss.stop()
		return
	_wait_for_sounds()
	_hiss.global_position = near.steam.global_position
	if not _hiss.playing:
		_hiss.play()
	var pb := _hiss.get_stream_playback() as AudioStreamGeneratorPlayback
	if pb == null:
		return
	var loop: PackedVector2Array = _sounds["hiss"]
	var room := pb.get_frames_available()
	while room > 0:
		var n := mini(room, loop.size() - _hiss_pos)
		pb.push_buffer(loop.slice(_hiss_pos, _hiss_pos + n))
		_hiss_pos = (_hiss_pos + n) % loop.size()
		room -= n


func _bake_sounds() -> void:
	## Worker thread. Filtered noise bursts for tearing sheet metal, inharmonic decaying partials for panels & glass.
	var rng := RandomNumberGenerator.new()
	rng.seed = 2026
	var out := {}
	var panels: Array = []
	for i in range(14):
		panels.append([rng.randf_range(170.0, 1500.0), rng.randf_range(5.0, 18.0), rng.randf_range(0.05, 0.20), absf(rng.randfn(0.0, 0.14))])
	var tears: Array = [[0.0, 0.03, 1.3, 0.55], [0.012, 0.10, 1.0, 0.25]]
	for i in range(22):
		tears.append([rng.randf_range(0.02, 0.62), rng.randf_range(0.006, 0.05), rng.randf_range(0.2, 0.8), rng.randf_range(0.15, 0.7)])
	out["crash"] = _render(rng, 1.7, tears, panels + [[48.0, 7.0, 1.2, 0.0], [83.0, 9.0, 0.8, 0.01]])
	out["crunch"] = _render(rng, 0.8, tears.slice(0, 10), panels.slice(0, 7) + [[66.0, 11.0, 0.9, 0.0]])
	var rings: Array = []
	for i in range(40):
		rings.append([rng.randf_range(2300.0, 8200.0), rng.randf_range(14.0, 45.0), rng.randf_range(0.04, 0.17), 0.03 + absf(rng.randfn(0.0, 0.36))])
	out["glass"] = _render(rng, 1.5, [[0.02, 0.02, 0.9, 1.0], [0.04, 0.09, 0.45, 0.9]], rings)
	out["screech"] = _render_screech(rng, 1.9)
	var hiss_rng := rng.state
	out["structure"] = _render_structure(rng, rings)
	rng.state = hiss_rng
	# Seamless hiss: cross-fade the end into the start
	var n := int(1.2 * SAMPLE_RATE)
	var fade := 2000
	var raw := PackedFloat32Array()
	var low := 0.0
	for i in range(n + fade):
		var w := rng.randf_range(-1.0, 1.0)
		low += (w - low) * 0.35
		raw.append((w - low) * 0.32)
	var hiss := PackedVector2Array()
	for i in range(n):
		var s := raw[i]
		if i < fade:
			var k := float(i) / float(fade)
			s = raw[i] * sqrt(k) + raw[n + i] * sqrt(1.0 - k)
		hiss.append(Vector2(s, s))
	out["hiss"] = hiss
	# A hot tire letting go: shotgun crack, pressure thump, the last air rushing out
	out["tire_pop"] = _render(rng, 0.9, [[0.0, 0.006, 2.4, 0.9], [0.0, 0.05, 3.2, 0.10], [0.02, 0.17, 0.28, 0.75]], [[47.0, 13.0, 1.5, 0.0], [92.0, 24.0, 0.7, 0.0]])
	_sounds = out


func _render(rng: RandomNumberGenerator, length: float, bursts: Array, tones: Array) -> PackedVector2Array:
	## bursts: [start s, decay s, gain, brightness 0..1]; tones: [hz, decay per s, gain, start s]
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	for b: Array in bursts:
		var i0 := int(float(b[0]) * SAMPLE_RATE)
		var decay := exp(-1.0 / (float(b[1]) * SAMPLE_RATE))
		var env := float(b[2])
		var low := 0.0
		for i in range(i0, mini(n, i0 + int(float(b[1]) * SAMPLE_RATE * 5.0))):
			low += (rng.randf_range(-1.0, 1.0) - low) * float(b[3])
			mix[i] += low * env
			env *= decay
	for t: Array in tones:
		var i0 := int(float(t[3]) * SAMPLE_RATE)
		var w := TAU * float(t[0]) / SAMPLE_RATE
		var decay := exp(-float(t[1]) / SAMPLE_RATE)
		var env := float(t[2])
		for i in range(i0, mini(n, i0 + int(5.0 / float(t[1]) * SAMPLE_RATE))):
			mix[i] += sin(w * float(i - i0)) * env
			env *= decay
	return _normalized(mix)


func _render_structure(rng: RandomNumberGenerator, rings: Array) -> PackedVector2Array:
	## A wall giving way: sub-bass thud & masonry crunch, snapping studs, a little glass, then falling brick.
	var bursts: Array = [[0.0, 0.13, 2.6, 0.05], [0.0, 0.025, 1.0, 0.35], [0.05, 0.26, 2.0, 0.035]]
	for i in range(9):
		bursts.append([rng.randf_range(0.03, 0.5), rng.randf_range(0.003, 0.012), rng.randf_range(0.4, 0.9), 0.8])
	for i in range(34):
		var t := rng.randf_range(0.3, 1.75)
		bursts.append([t, rng.randf_range(0.006, 0.03), rng.randf_range(0.25, 0.8) * (1.0 - t * 0.42), rng.randf_range(0.10, 0.32)])
	var tones: Array = [[31.0, 4.5, 1.3, 0.0], [46.0, 6.0, 1.1, 0.0], [63.0, 8.0, 0.8, 0.01], [88.0, 11.0, 0.45, 0.02]]
	for i in range(7):
		tones.append([rng.randf_range(170.0, 430.0), rng.randf_range(20.0, 36.0), rng.randf_range(0.12, 0.3), rng.randf_range(0.02, 0.4)])
	for r: Array in rings.slice(0, 12):
		tones.append([r[0], r[1], float(r[2]) * 0.5, float(r[3]) + 0.05])
	return _render(rng, 1.9, bursts, tones)


func _render_screech(rng: RandomNumberGenerator, length: float) -> PackedVector2Array:
	## Stick-slip tire squeal: a wandering 600-900 Hz buzz with harmonics over a bed of rubber noise.
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	var phase := 0.0
	var wander := 0.0
	var low := 0.0
	for i in range(n):
		var t := float(i) / float(SAMPLE_RATE)
		wander += (rng.randf_range(-1.0, 1.0) - wander) * 0.004
		phase += TAU * (880.0 - 170.0 * t + wander * 900.0) / SAMPLE_RATE
		low += (rng.randf_range(-1.0, 1.0) - low) * 0.3
		var env := minf(t / 0.05, 1.0) * (1.0 - 0.45 * t / length)
		mix[i] = (sin(phase) * 0.45 + sin(phase * 2.02) * 0.22 + sin(phase * 3.01) * 0.12 + low * 0.55) * env
	return _normalized(mix)


func _normalized(mix: PackedFloat32Array) -> PackedVector2Array:
	var peak := 0.01
	for s in mix:
		peak = maxf(peak, absf(s))
	var out := PackedVector2Array()
	out.resize(mix.size())
	for i in range(mix.size()):
		var s := mix[i] / peak * 0.85
		out[i] = Vector2(s, s)
	return out
