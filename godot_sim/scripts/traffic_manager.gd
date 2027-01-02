class_name TrafficManager
extends Node3D
signal player_struck_by_traffic(vehicle_name: String, speed_mps: float)
## V8 PORTLAND MULTI-CORRIDOR AI TRAFFIC
##   - Closed right-hand lane loops baked along the real OSM centerlines of the FMA 09 arterials. Chavez is NOT
##     straight (x drifts from -55 at Laurelhurst Park to -26 at z=+460), so lanes follow the centerline, not chavez_x.
##   - Wheels are snapped to the rendered V7 road mesh; WorldData.sample_height() + 0.06 is the fallback.
##   - Bumper-to-bumper following, intersection yielding, cyclist passing clearance & Engine 9 Code 3 pull-over.
##   - Emissive head/tail/brake lights per vehicle (shared materials, so they batch).
##   - Every vehicle is an AnimatableBody3D on Layer 3 (collision_layer = 4).
##   - V10 fleet + crash hooks: VehicleCrashPhysics takes over a vehicle with mark_crashed() & returns it with recover_vehicle().
##   - V15 walk-in TriMet buses: hollow collision hull, folding doors, rolling wheels & riders. See "Walk-in TriMet buses" below:
##       toggle_nearest_bus_doors(pos)  the [E] key. Wired to the player's interact_requested signal; also callable directly
##       get_bus_prompt(pos)            {found, prompt} for the HUD. Shown through player.context_prompt without any wiring
##       is_pos_inside_bus(pos), get_bus_at(pos), get_bus_carry_delta(pos)

const VEHICLE_LAYER := 4
const CULL_DIST := 215.0
const LIGHT_CULL_DIST := 200.0
const SHADOW_ON_DIST := 75.0         # a vehicle starts to cast a shadow this close to the camera...
const SHADOW_OFF_DIST := 85.0        # ...and stops out here, so that one at the edge does not flicker
const DETAIL_DIST := 110.0           # beyond this, wheels, steering & lamps move at 15 Hz; the vehicle itself still moves every tick
const DETAIL_STRIDE := 4             # physics ticks between those updates
const HIDE_DIST := 220.0             # not drawn at all. Its meshes are already out of range at CULL_DIST,
const SHOW_DIST := 216.0             # and it is switched back on before they come into range again
const LOD_JUMP_M := 12.0             # a camera cut: sort everything at once instead of waiting for the next pass
const MIN_SPAWN_GAP := 28.0
const PERCEPTION_STRIDE := 3        # each vehicle re-evaluates its surroundings every 3rd physics tick
const STANDSTILL_GAP := 2.4
const COMFORT_BRAKE := 5.0
const OBSTACLE_STOP_MARGIN := 4.5   # bumper-to-obstacle stopping gap (>= 4.0 m short of fallen trees / geysers)
const OBSTACLE_SENSE_DIST := 48.0   # lookahead beyond obstacle radius + half_len
const YIELD_RADIUS := 34.0          # traffic eases off this close to a parked rig with its strobes on

# Code 3: what traffic does for Engine 9 running with strobes, Q2B siren, or Grover air horn
const YIELD_AHEAD_M := 72.0         # vehicles ahead in Engine 9's corridor signal right, steer to right curb & decelerate smoothly
const YIELD_Q2B_AHEAD_M := 84.0     # extended acoustic pickup when Engine 9's Federal Q2B growler is roaring
const YIELD_HORN_AHEAD_M := 96.0    # extended acoustic pickup when Engine 9 blasts the Grover air horn
const YIELD_RELEASE_M := 18.0       # hold cleanly at curb until Engine 9 passes...
const YIELD_MERGE_DELAY := 3.5      # ...then resume smoothly 3.5 s after Engine 9 passes (left signal + clean merge)
const YIELD_LATERAL_M := 12.0       # further to the side is another street
const YIELD_PULL_MIN := 1.15        # minimum preferred pull-right offset toward curb (m)
const YIELD_PULL_RIGHT := 2.40      # preferred curb pull-right on 2-lane streets (up to 3.6 m on multi-lane Chavez), strictly clamped inside curb
const YIELD_PULL_MULTILANE := 3.60  # inner-lane Chavez vehicles pull decisively across into the right curb lane when clear
const YIELD_CURB_MARGIN := 0.38     # strict inside-curb buffer (38 cm) guaranteeing zero sidewalk driving or pole clipping
const YIELD_DECEL := 3.2            # m/s^2 realistic smooth pull-over deceleration once at right curb
const DISTRACTED_DRIVER_RATE := 0.05  # 5% distracted Portland drivers (headphones/coffee)
const DISTRACTED_HESITATION_S := 0.90 # ~0.9 s delayed reaction to Code-3, cleared immediately by an Engine 9 air-horn blast
const AIR_HORN_WAKE_DIST_M := 96.0    # distance within which Engine 9's air horn immediately wakes distracted drivers
const AIR_HORN_PULSE_HOLD_S := 0.55   # brief acoustic latch so even a short air-horn tap clears hesitation across perception ticks
const CROSS_HOLD_M := 85.0          # cross-street traffic holds cleanly behind its stop bar while Engine 9 clears
const CODE3_IDLE_S := 6.0           # a rig standing still for longer no longer holds traffic up
const SHADOW_STRIDE := 4            # physics ticks between shadow & detail range updates
const JUNCTION_CELL := 32.0
const SENSE_DIST := 48.0            # drivers react to other vehicles this close
const NEIGHBOUR_TICKS := 12         # lifetime of a cached neighbour list, physics ticks
const NEIGHBOUR_DIST := 56.0        # SENSE_DIST plus the most two vehicles can close in that time
const FAR_SIM_DIST := 225.0         # beyond HIDE_DIST from both camera & rig: whole vehicle ticks at 1/PERCEPTION_STRIDE
const LANE_PT_SPACING := 4.5        # longest gap between two baked lane points, m

# V11 City-Wide Camera-Bubble Traffic Streaming (zero extra draw calls, zero CPU spikes)
const STREAM_INTERVAL := 1.25           # seconds between amortized streaming passes
const STREAM_MAX_PER_PASS := 2          # max vehicles relocated per pass
const STREAM_SLOT_CHECKS := 36          # max placement tests per pass; an unlucky pass just tries again next time
const STREAM_RECYCLE_DIST := 340.0      # cars beyond this distance from camera may relocate
const STREAM_SPECIAL_DIST := 750.0      # buses & cyclists stay on route unless > 750 m away
const STREAM_LANE_MIN_DIST := 90.0      # never pop a vehicle inside 90 m of camera
const STREAM_LANE_MAX_DIST := 250.0     # candidate corridor search radius
const STREAM_SPAWN_MIN_DIST := 120.0    # preferred arc-length placement band (min)
const STREAM_SPAWN_MAX_DIST := 235.0    # preferred arc-length placement band (max)
const STREAM_CORRIDOR_LOW_COUNT := 4    # prefer nearby lanes with < 4 nearby vehicles
const STREAM_BUBBLE_TARGET := 16        # desired lively traffic density within 250 m of camera

# V16 Phase 1D: Forward lane-swept player sensor, ABS emergency braking, horns, tire screech & pedestrian impacts
const PLAYER_SENSOR_MAX_AHEAD := 24.0
const PLAYER_STAGE1_MIN_AHEAD := 4.0
const PLAYER_STAGE1_MAX_AHEAD := 22.0
const PLAYER_LATERAL_PAD := 0.85
const PLAYER_STOP_BUFFER := 2.2
const PLAYER_WAIT_PATIENCE_S := 0.8
const PLAYER_APPROACH_MIN_SPEED := 2.0
const PLAYER_SCREECH_MIN_SPEED := 6.0
const PLAYER_IMPACT_MIN_SPEED := 2.2
const PLAYER_IMPACT_COOLDOWN_S := 1.5
const PLAYER_HAZARD_STOP_S := 4.5
const PLAYER_CAPSULE_RADIUS := 0.35
const WHEEL_STEER_MAX := 0.48
const FIRE_ZONE_REFRESH_S := 0.35
const FIRE_DAMAGE_SMOKE := 15.0
const FIRE_DAMAGE_STALL := 45.0

const LANE_OFFSET := {"primary": 3.4, "secondary": 2.9, "tertiary": 2.5, "residential": 2.0}
## Curb-to-curb half widths used by build_v6_pbot_roads_and_streetscape.py
const ROAD_HALF_WIDTH := {"primary": 7.35, "secondary": 6.15, "tertiary": 5.35, "residential": 4.55}
const ROAD_RANK := {"primary": 3, "secondary": 2, "tertiary": 1, "residential": 0}

## Continuous [x, z] street centerlines from OSM. world_data.traffic_lanes only holds disconnected fragments of these
## streets (nothing for Chavez between z=-217 and z=+808), so through-corridors live here and the remaining
## traffic_lanes are used for the other collectors.
const CORRIDORS := {
	"chavez": {"hw": "primary", "pts": [[-54.9, -1120.0], [-55.1, -969.1], [-44.3, -416.2], [-46.1, -357.1], [-46.5, -319.5], [-46.0, -288.7], [-46.2, -279.5], [-45.7, -261.0], [-42.8, -227.0], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0]]},
	"hawthorne": {"hw": "secondary", "pts": [[-1545.0, -160.4], [-1410.4, -160.1], [-1407.5, -157.5], [-1396.2, -157.7], [-1392.5, -160.2], [-1307.9, -159.6], [-1243.0, -160.1], [-1164.1, -159.2], [-811.1, -158.1], [-499.7, -157.6], [774.1, -153.8], [815.0, -153.0]]},
	"belmont": {"hw": "secondary", "pts": [[-1355.0, -645.8], [-1317.1, -645.8], [-1239.6, -644.6], [-1074.2, -643.4], [-980.3, -643.5], [-942.2, -646.3], [-887.5, -646.7], [-91.9, -644.2], [-81.9, -644.8], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [218.7, -659.2], [764.4, -656.9], [1186.9, -656.1]]},
	"stark_west": {"hw": "tertiary", "pts": [[-1800.0, -966.7], [-664.8, -962.5], [-268.2, -961.8], [-161.7, -962.2], [98.0, -960.8]]},
	"stark_east": {"hw": "tertiary", "pts": [[228.0, -960.6], [1550.0, -957.8]]},
	"division": {"hw": "secondary", "pts": [[-1640.0, 647.0], [-1294.7, 648.6], [-49.0, 651.0], [193.3, 650.9], [207.6, 650.5], [219.3, 649.2], [227.0, 647.2], [233.0, 644.9], [242.0, 639.4], [247.2, 634.9], [271.3, 608.2], [278.5, 603.7], [285.1, 600.9], [294.5, 598.3], [302.9, 597.0], [864.9, 592.4], [1051.4, 591.7], [1351.6, 588.7], [1619.6, 586.8], [1860.0, 585.8]]},
	"se_50th": {"hw": "secondary", "pts": [[842.5, -118.0], [864.0, 297.2], [868.7, 510.1], [868.9, 559.7], [871.3, 576.4], [873.9, 584.5], [883.2, 606.0], [886.1, 618.7], [886.5, 625.5], [885.7, 653.1], [885.8, 778.5], [884.9, 988.6], [880.7, 1012.7], [860.0, 1092.5], [858.5, 1099.6], [857.7, 1111.5], [857.8, 1375.0]]},
	"se_30th": {"hw": "tertiary", "pts": [[-971.0, -952.0], [-971.0, -874.3], [-972.2, -855.4], [-972.8, -825.6], [-973.7, -653.2], [-972.7, -635.7], [-972.0, -487.4], [-971.5, -170.0]]},
	"glisan_east": {"hw": "secondary", "pts": [[105.0, -1754.4], [533.3, -1752.5], [553.9, -1753.6], [565.8, -1755.2], [580.5, -1760.2], [592.6, -1762.7], [605.0, -1764.2], [1679.9, -1760.1], [1855.0, -1759.9]]},
	"glisan_west": {"hw": "tertiary", "pts": [[-905.0, -1758.2], [-451.8, -1756.1], [-372.5, -1756.3], [-225.0, -1755.7]]},
}

## [corridor, cars, buses, cyclists, bus headsign]
const CORRIDOR_FLEET := [
	["hawthorne", 9, 3, 2, "14 HAWTHORNE"],
	["belmont", 8, 3, 2, "15 BELMONT"],
	["division", 8, 0, 0, ""],
	["stark_west", 5, 0, 1, ""],
	["stark_east", 3, 0, 0, ""],
	["se_50th", 4, 0, 0, ""],
	["se_30th", 2, 0, 1, ""],
	["glisan_east", 4, 0, 0, ""],
	["glisan_west", 1, 0, 0, ""],
]
const EXTRA_LANE_CARS := 8

## [path, target width incl. mirrors, target height, body half width, cruise m/s]. Length is native. The bus, van &
## Subaru GLBs are up to 40% too wide/tall for a Portland lane, so width/height are normalized like Engine 9's.
const CAR_MODELS := [
	# Liveried units, plus the V10 civilian fleet as stand-ins (retired legacy blobby shells; nose = -Z, exact real-world dimensions)
	["res://assets_v4/v10_veh_subaru_outback.glb", 1.88, 1.72, 0.92, 11.4, 0.86, 0.73],
	["res://assets_v4/v10_veh_toyota_prius.glb", 1.80, 1.45, 0.88, 11.5, 0.97, 0.65],
	["res://assets_v4/v10_veh_rivian_suv.glb", 2.02, 1.86, 0.98, 11.8, 1.13, 1.03],
	["res://assets_v4/v15_ppb_interceptor.glb", 2.30, 1.82, 0.99, 12.0, 1.00, 0.91],
	["res://assets_v4/v10_veh_pfr_battalion.glb", 2.02, 1.92, 0.98, 11.6, 1.06, 0.94],
	["res://assets_v4/v10_veh_delivery_van.glb", 2.15, 2.65, 1.04, 10.4, 0.84, 0.88],
]
## Stands in for the patrol car only when its GLB is missing.
const PPB_MODEL_V10 := ["res://assets_v4/v10_veh_ppb_interceptor.glb", 1.98, 1.82, 0.96, 12.0, 1.02, 0.88]
## V15K Museum-Grade Multi-Part Real Portland Fleet: every GLB holds the exact 19-node hierarchy (Chassis_Body,
## Interior_Cabin, Engine_Bay, Bumper_Front/Rear, Hood, Trunk_Tailgate, Door_FL/FR/RL/RR, Windshield, Wheel_FL/FR/RL/RR,
## Airbag_Driver/Passenger/Curtain). When a GLB is missing or incomplete, traffic gracefully falls back to V15K_FALLBACK.
const V15K_CAR_MODELS := [
	["res://assets_v4/v15_car_subaru_outback.glb", 1.88, 1.72, 0.92, 11.4, 0.86, 0.73],
	["res://assets_v4/v15_car_toyota_prius.glb", 1.80, 1.45, 0.88, 11.5, 0.97, 0.65],
	["res://assets_v4/v15_car_honda_crv.glb", 1.90, 1.75, 0.93, 11.3, 0.92, 0.75],
	["res://assets_v4/v15_car_rivian_r1s.glb", 2.04, 1.92, 0.99, 11.8, 1.14, 1.04],
	["res://assets_v4/v15_car_ford_f150.glb", 2.08, 1.98, 1.00, 11.5, 1.08, 0.94],
	["res://assets_v4/v15_car_sprinter_van.glb", 2.16, 2.68, 1.05, 10.4, 0.84, 0.88],
	# V16 Phase 2: 5-Star Tesla Fleet (gracefully skipped until Blender GLB export is present on disk)
	["res://assets_v4/v15_car_tesla_cybertruck.glb", 2.03, 1.79, 1.02, 12.4, 1.14, 0.98],
	["res://assets_v4/v15_car_tesla_modely.glb", 1.92, 1.62, 0.96, 12.2, 0.94, 0.72],
	["res://assets_v4/v15_car_tesla_cybercab.glb", 1.88, 1.44, 0.94, 11.4, 0.88, 0.64],
]
const V15K_PARTS := ["Chassis_Body", "Interior_Cabin", "Engine_Bay", "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
	"Door_FL", "Door_FR", "Door_RL", "Door_RR", "Windshield", "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
	"Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]
const V15K_WHEELS := ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"]
const V15K_AIRBAGS := ["Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]
## Which legacy v10 body stands in for each V15K car while its GLB is not yet imported.
const V15K_FALLBACK := {
	"res://assets_v4/v15_car_subaru_outback.glb": "res://assets_v4/v10_veh_subaru_outback.glb",
	"res://assets_v4/v15_car_toyota_prius.glb": "res://assets_v4/v10_veh_toyota_prius.glb",
	"res://assets_v4/v15_car_honda_crv.glb": "res://assets_v4/v10_veh_subaru_outback.glb",
	"res://assets_v4/v15_car_rivian_r1s.glb": "res://assets_v4/v10_veh_rivian_suv.glb",
	"res://assets_v4/v15_car_ford_f150.glb": "res://assets_v4/v10_veh_pfr_battalion.glb",
	"res://assets_v4/v15_car_sprinter_van.glb": "res://assets_v4/v10_veh_delivery_van.glb",
}
## Which legacy v10 civilian bodies are retired once their V15K multi-part GLB loads (keeps liveried PPB & Battalion 4).
const V15K_REPLACED_LEGACY := {
	"res://assets_v4/v15_car_subaru_outback.glb": "res://assets_v4/v10_veh_subaru_outback.glb",
	"res://assets_v4/v15_car_toyota_prius.glb": "res://assets_v4/v10_veh_toyota_prius.glb",
	"res://assets_v4/v15_car_rivian_r1s.glb": "res://assets_v4/v10_veh_rivian_suv.glb",
	"res://assets_v4/v15_car_sprinter_van.glb": "res://assets_v4/v10_veh_delivery_van.glb",
}
## Paints per model, by name in NightCityLifeController.PAINT_PALETTE, so moving and parked cars wear the same colours.
const V15K_PAINTS := {
	"res://assets_v4/v15_car_subaru_outback.glb": ["forest_green", "slate_blue", "ruby_red", "pearl_white", "sandstone_bronze", "sage_green", "burnt_copper"],
	"res://assets_v4/v15_car_toyota_prius.glb": ["royal_blue", "pearl_white", "crimson", "sage_green", "slate_blue", "metallic_silver", "obsidian_black"],
	"res://assets_v4/v15_car_honda_crv.glb": ["ruby_red", "midnight_navy", "pearl_white", "forest_green", "sandstone_bronze", "royal_blue", "charcoal_graphite"],
	"res://assets_v4/v15_car_rivian_r1s.glb": ["forest_green", "royal_blue", "burnt_copper", "pearl_white", "crimson", "sandstone_bronze", "charcoal_graphite"],
	"res://assets_v4/v15_car_ford_f150.glb": ["midnight_navy", "crimson", "pearl_white", "obsidian_black", "burnt_copper", "metallic_silver", "forest_green"],
	"res://assets_v4/v15_car_sprinter_van.glb": ["pearl_white", "metallic_silver", "charcoal_graphite", "midnight_navy", "ice_silver", "sandstone_bronze"],
	# Model Y wears Tesla's 6 factory paint colours; Cybertruck & Cybercab keep their native raw 30X brushed stainless & champagne-gold finishes.
	"res://assets_v4/v15_car_tesla_modely.glb": ["tesla_pearl_white", "tesla_stealth_grey", "tesla_deep_blue", "tesla_ultra_red", "tesla_solid_black", "tesla_quicksilver"],
	"res://assets_v4/v15_car_tesla_cybertruck.glb": [],
	"res://assets_v4/v15_car_tesla_cybercab.glb": [],
}
const V15K_STEER_MAX := 0.48
const V15K_STEER_GAIN := 0.45
const BUS_MODEL := ["res://assets_v4/v15_trimet_walkin_bus.glb", 2.59, 3.15, 1.295, 9.2, 1.10, 0.83]
const BUS_MODEL_V10 := ["res://assets_v4/v10_veh_trimet_bus.glb", 2.52, 3.05, 1.24, 9.2, 0.88, 0.78]
const BUS_MODEL_FALLBACK := ["res://assets_v4/portland_trimet_bus.glb", 3.08, 3.20, 1.30, 9.2]
## Liveried one-off units: at most this many on the road at once (there is only one Battalion 4).
const FLEET_CAP := {"res://assets_v4/v10_veh_pfr_battalion.glb": 1, "res://assets_v4/v15_ppb_interceptor.glb": 3, "res://assets_v4/v10_veh_ppb_interceptor.glb": 3}
## Kerb mass in kg. Realistic per-model weights used by crash & pedestrian impact physics.
const VEHICLE_MASS := {
	"res://assets_v4/v15_trimet_walkin_bus.glb": 12500.0,
	"res://assets_v4/v10_veh_trimet_bus.glb": 12500.0, "res://assets_v4/portland_trimet_bus.glb": 12500.0,
	"res://assets_v4/v15_car_tesla_cybertruck.glb": 3104.0,
	"res://assets_v4/v15_car_tesla_modely.glb": 2003.0,
	"res://assets_v4/v15_car_tesla_cybercab.glb": 1750.0,
	"res://assets_v4/v15_car_toyota_prius.glb": 1550.0, "res://assets_v4/v10_veh_toyota_prius.glb": 1550.0,
	"res://assets_v4/v15_car_subaru_outback.glb": 1850.0, "res://assets_v4/v10_veh_subaru_outback.glb": 1850.0,
	"res://assets_v4/v15_car_honda_crv.glb": 1850.0,
	"res://assets_v4/v15_car_ford_f150.glb": 2400.0,
	"res://assets_v4/v15_car_rivian_r1s.glb": 2950.0, "res://assets_v4/v10_veh_rivian_suv.glb": 2950.0,
	"res://assets_v4/v15_car_sprinter_van.glb": 2400.0, "res://assets_v4/v10_veh_delivery_van.glb": 2400.0,
	"res://assets_v4/car_delivery_van.glb": 2400.0, "res://assets_v4/v10_veh_pfr_battalion.glb": 2400.0,
	"res://assets_v4/v15_ppb_interceptor.glb": 2150.0, "res://assets_v4/v10_veh_ppb_interceptor.glb": 2150.0, "res://assets_v4/car_white_suv.glb": 1850.0,
	"res://assets_v4/car_tesla_y.glb": 2003.0, "res://assets_v4/cyclist_portland.glb": 95.0,
}
const CYCLIST_MODEL := ["res://assets_v4/cyclist_portland.glb", 0.65, 1.78, 0.33, 4.7]

## Walk-in bus, in the bus frame: nose -Z, curb side +X, road at Y = 0. Same numbers as build_v15_trimet_walkin_bus.py.
const BUS_FLOOR_Y := 0.34
const BUS_DECK_Y := 0.62
const BUS_DOOR_Z := [-4.60, -0.10]      # centre of the front & rear doorway
const BUS_DOOR_HALF := 0.50             # hinge distance from the doorway centre; 0.96 m stays clear between the open leaves
const BUS_WHEEL_R := 0.49
## Solid parts as [x0, x1, y0, y1, z0, z1]. The aisle is 0.80 m wide with 2.25 m of headroom from the front door to the rear bench.
const BUS_HULL := [
	[-1.295, 1.295, 2.88, 3.06, -5.90, 6.08],     # roof
	[-1.235, 1.235, 0.16, 0.34, -5.85, 1.15],     # low floor
	[-1.235, 1.235, 0.20, 0.62, 1.10, 5.80],      # rear deck
	[-1.295, 1.295, 0.28, 2.92, -6.095, -5.84],   # front bulkhead
	[-1.295, 1.295, 0.28, 2.92, 5.72, 6.095],     # rear bulkhead
	[-1.295, -1.215, 0.28, 2.92, -5.85, 5.80],    # left wall
	[1.215, 1.295, 0.28, 2.92, -5.85, -5.10],     # right wall: ahead of, between & behind the doorways
	[1.215, 1.295, 0.28, 2.92, -4.10, -0.60],
	[1.215, 1.295, 0.28, 2.92, 0.40, 5.80],
	[1.17, 1.295, 2.42, 2.92, -5.15, -4.05],      # door headers
	[1.17, 1.295, 2.42, 2.92, -0.65, 0.45],
	[-1.235, -0.385, 0.30, 2.25, -5.85, -4.21],   # cockpit behind its shield
	[-0.40, 1.235, 0.30, 1.20, -5.85, -5.42],     # dashboard
	[-0.16, 0.51, 0.30, 1.40, -5.45, -5.17],      # farebox & Hop reader
	[-1.235, -0.74, 0.30, 1.24, -4.22, -2.84],    # front wheel boxes & luggage rails
	[0.74, 1.235, 0.30, 1.24, -4.02, -2.84],
	[-1.235, -0.62, 0.30, 1.40, -2.86, -1.36],    # fold-up benches facing the aisle
	[0.62, 1.235, 0.30, 1.40, -2.86, -1.84],
	[-1.235, -0.40, 0.30, 1.40, -1.38, 0.20],     # two forward-facing pairs on the low floor
	[0.72, 1.235, 0.30, 1.16, -0.74, -0.71],      # modesty panels
	[0.72, 1.235, 0.30, 1.16, 0.51, 0.54],
	[-1.235, -0.40, 0.58, 1.72, 1.28, 5.10],      # three pairs each side on the rear deck
	[0.40, 1.235, 0.58, 1.72, 1.28, 5.10],
	[-1.235, 1.235, 0.58, 1.72, 5.10, 5.75],      # rear bench
]
const BUS_LEAVES := ["Door_Front_L", "Door_Front_R", "Door_Rear_L", "Door_Rear_R"]
const BUS_WHEELS := ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"]
const BUS_DOOR_TIME := 0.9              # s to swing open or shut
const BUS_DOOR_REACH := 3.5             # m from a door at which [E] works & the driver waits
const BUS_HOLD_S := 6.0                 # s the driver waits for someone boarding
const BUS_HAIL_SPEED := 3.0             # m/s: a bus rolling slower than this still stops for someone at the door
const BUS_INTERIOR_DIST := 90.0         # seats & rails are not drawn beyond this


## Raycasts the rendered road/sidewalk meshes so wheels & boots sit exactly on the visible surface.
class SurfaceProbe:
	var _tris: Array[TriangleMesh] = []
	var _boxes: Array[AABB] = []
	var _xforms: Array[Transform3D] = []

	func add_glb(path: String) -> void:
		if not ResourceLoader.exists(path):
			return
		var sc := load(path) as PackedScene
		if sc == null:
			return
		var root := sc.instantiate()
		_collect(root, Transform3D.IDENTITY)
		root.free()

	func _collect(n: Node, parent_xf: Transform3D) -> void:
		var xf := parent_xf
		if n is Node3D:
			xf = parent_xf * (n as Node3D).transform
		if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
			var mesh := (n as MeshInstance3D).mesh
			var tm := mesh.generate_triangle_mesh()
			if tm != null:
				_tris.append(tm)
				_boxes.append(xf * mesh.get_aabb())
				_xforms.append(xf.affine_inverse())
		for c in n.get_children():
			_collect(c, xf)

	## Topmost surface within 0.9 m of y_ref, or `fallback` when nothing is rendered there.
	func height(x: float, z: float, y_ref: float, fallback: float) -> float:
		var best := -INF
		var from := Vector3(x, y_ref + 0.9, z)
		for i in range(_tris.size()):
			var b := _boxes[i]
			if x < b.position.x or x > b.end.x or z < b.position.z or z > b.end.z:
				continue
			var inv := _xforms[i]
			var hit := _tris[i].intersect_ray(inv * from, inv.basis * Vector3.DOWN)
			if hit.is_empty():
				continue
			var p: Vector3 = inv.affine_inverse() * (hit["position"] as Vector3)
			if p.y > y_ref - 0.9 and p.y > best:
				best = p.y
		return best if best > -INF else fallback


## Arc-length parameterized 3D path. `closed` paths are right-hand loops (out one side, U-turn, back the other).
class LanePath:
	var pts: PackedVector3Array = PackedVector3Array()
	var dirs: PackedVector2Array = PackedVector2Array()
	var cum: PackedFloat32Array = PackedFloat32Array()
	var vmax: PackedFloat32Array = PackedFloat32Array()
	var length: float = 0.0
	var closed: bool = false
	var _base_len: float = 0.0

	## Resample a [[x, z], ...] centerline at ~step metres and round its corners.
	static func smooth_centerline(raw: Array, step: float) -> PackedVector2Array:
		var out := PackedVector2Array()
		for i in range(raw.size() - 1):
			var a := Vector2(float(raw[i][0]), float(raw[i][1]))
			var b := Vector2(float(raw[i + 1][0]), float(raw[i + 1][1]))
			var n := maxi(1, int(ceil(a.distance_to(b) / step)))
			for k in range(n):
				out.append(a.lerp(b, float(k) / float(n)))
		out.append(Vector2(float(raw[-1][0]), float(raw[-1][1])))
		for _pass in range(4):
			var src := out.duplicate()
			for i in range(1, src.size() - 1):
				out[i] = src[i - 1] * 0.25 + src[i] * 0.5 + src[i + 1] * 0.25
		return out

	static func _offset_side(center: PackedVector2Array, off: float) -> PackedVector2Array:
		var out := PackedVector2Array()
		var n := center.size()
		for i in range(n):
			var d := (center[mini(i + 1, n - 1)] - center[maxi(i - 1, 0)]).normalized()
			out.append(center[i] + Vector2(-d.y, d.x) * off)
		return out

	static func make_loop(center: PackedVector2Array, off: float) -> LanePath:
		var lp := LanePath.new()
		lp.closed = true
		var right := _offset_side(center, off)
		var left := _offset_side(center, -off)
		left.reverse()
		var flat := right.duplicate()
		var n := center.size()
		_append_arc(flat, center[n - 1], (center[n - 1] - center[n - 2]).normalized(), off)
		flat.append_array(left)
		_append_arc(flat, center[0], (center[0] - center[1]).normalized(), off)
		lp._finish(flat)
		return lp

	static func make_open(center: PackedVector2Array, off: float) -> LanePath:
		var lp := LanePath.new()
		lp._finish(_offset_side(center, off))
		return lp

	static func _append_arc(flat: PackedVector2Array, c: Vector2, d: Vector2, r: float) -> void:
		var rt := Vector2(-d.y, d.x)
		var n := maxi(5, int(ceil(PI * r / 1.2)))
		for k in range(1, n):
			var a := PI * float(k) / float(n)
			flat.append(c + rt * (r * cos(a)) + d * (r * sin(a)))

	func _finish(flat: PackedVector2Array) -> void:
		var n := flat.size()
		pts.resize(n)
		dirs.resize(n)
		cum.resize(n)
		vmax.resize(n)
		var acc := 0.0
		for i in range(n):
			pts[i] = Vector3(flat[i].x, 0.0, flat[i].y)
			if i > 0:
				acc += flat[i].distance_to(flat[i - 1])
			cum[i] = acc
			var nx := flat[(i + 1) % n] if closed else flat[mini(i + 1, n - 1)]
			var pv := flat[(i - 1 + n) % n] if closed else flat[maxi(i - 1, 0)]
			dirs[i] = (nx - pv).normalized()
		_base_len = acc
		length = acc + (flat[0].distance_to(flat[n - 1]) if closed else 0.0)
		# Cornering speed from curvature, then a backward pass so vehicles brake smoothly INTO each turn.
		for i in range(n):
			var pr := (i - 1 + n) % n if closed else maxi(i - 1, 0)
			var nt := (i + 1) % n if closed else mini(i + 1, n - 1)
			var ds := maxf(flat[pr].distance_to(flat[i]) + flat[i].distance_to(flat[nt]), 0.1)
			var kappa := absf(dirs[pr].angle_to(dirs[nt])) / ds
			vmax[i] = clampf(sqrt(2.6 / maxf(kappa, 0.0001)), 3.0, 40.0)
		for _pass in range(2 if closed else 1):
			for i in range(n - 1, -1, -1):
				if i == n - 1 and not closed:
					continue
				var nt := (i + 1) % n
				var ds := flat[i].distance_to(flat[nt])
				vmax[i] = minf(vmax[i], sqrt(vmax[nt] * vmax[nt] + 2.0 * 2.2 * ds))

	## Drape on the rendered surface. rise is added to the hit, dem_rise to the DEM fallback.
	func drape(wd: WorldData, probe: SurfaceProbe, rise: float, dem_rise: float) -> void:
		var n := pts.size()
		var ys := PackedFloat32Array()
		ys.resize(n)
		for i in range(n):
			var dem := wd.sample_height(pts[i].x, pts[i].z)
			ys[i] = (probe.height(pts[i].x, pts[i].z, dem, dem + dem_rise - rise) if probe else dem + dem_rise - rise) + rise
		for i in range(n):
			var a := ys[(i - 1 + n) % n] if closed else ys[maxi(i - 1, 0)]
			var b := ys[(i + 1) % n] if closed else ys[mini(i + 1, n - 1)]
			pts[i].y = a * 0.25 + ys[i] * 0.5 + b * 0.25

	func wrap_s(s: float) -> float:
		return fposmod(s, length) if closed else clampf(s, 0.0, length)

	## Index of the segment containing arc length s.
	func seg_at(s: float) -> int:
		return clampi(cum.bsearch(s, false) - 1, 0, pts.size() - 1 if closed else pts.size() - 2)

	func _seg_t(i: int, s: float) -> float:
		var e := cum[i + 1] if i + 1 < pts.size() else length
		return clampf((s - cum[i]) / maxf(e - cum[i], 0.001), 0.0, 1.0)

	func pos_at(s: float) -> Vector3:
		var w := wrap_s(s)
		var i := seg_at(w)
		return pts[i].lerp(pts[(i + 1) % pts.size()], _seg_t(i, w))

	func dir_at(s: float) -> Vector2:
		var w := wrap_s(s)
		var i := seg_at(w)
		return dirs[i].lerp(dirs[(i + 1) % pts.size()], _seg_t(i, w)).normalized()

	func vmax_at(s: float) -> float:
		return vmax[seg_at(wrap_s(s))]


## Moving parts & passenger state of one walk-in bus. The doors are open whenever AIVehicle.bus_dwell runs, as the NPCs expect.
class BusRig:
	var leaves: Array[Node3D] = []               # front L, front R, rear L, rear R. L = nearer the nose
	var wheels: Array[Node3D] = []
	var shut_shapes: Array[CollisionShape3D] = []    # per doorway: solid while fully shut
	var leaf_shapes: Array[CollisionShape3D] = []    # folded-back leaves, solid while fully open
	var ramp_shapes: Array[CollisionShape3D] = []    # boarding lip from the road up to the floor while open
	var stop_sign: Node3D
	var open: float = 0.0                        # 0 = shut, 1 = folded back
	var pose: float = -1.0                       # door position last applied to the nodes
	var stop_requested: bool = false             # [E] cord or hail: ease to curb and open
	var stop_sign_lit: bool = false              # illuminated STOP REQUESTED sign (scheduled approach or cord)
	var unscheduled: bool = false                # this stop was asked for with [E]
	var waited: bool = false                     # the driver has already waited for someone walking up at this stop
	var prev_xf: Transform3D                     # where the bus was one physics tick ago
	var visuals: Array[Node3D] = []              # everything drawn, see _glide_ridden_bus()


class AIVehicle:
	var body: AnimatableBody3D
	var path: LanePath
	var s: float = 0.0
	var base_speed: float = 11.0
	var cur_speed: float = 0.0
	var target_spd: float = 0.0
	var accel: float = 2.6
	var half_len: float = 2.4
	var half_wid: float = 0.95
	var rank: int = 1
	var is_bus: bool = false
	var is_cyclist: bool = false
	var max_right: float = 0.0       # room between the vehicle's right side and the curb
	var lat: float = 0.0             # current sideways shift (+ = right, toward the curb)
	var lat_target: float = 0.0
	var lat_vel: float = 0.0
	var yield_t: float = 0.0         # >0: pulled over for Engine 9; refreshed while approaching, then 3.5 s smooth resume countdown
	var yield_age: float = 0.0
	var yield_side: float = 0.0      # sideways distance from Engine 9's line, m
	var yield_near: bool = false     # Engine 9 is right behind in the same direction
	var yield_passed_e9: bool = false # Engine 9 passed this vehicle -> counting down 3.5 s to smooth resume
	var is_distracted_driver: bool = false   # 5% distracted Portland driver (~0.9 s hesitation, woken immediately by air horn)
	var distract_base_s: float = DISTRACTED_HESITATION_S
	var distract_delay_t: float = 0.0
	var distract_triggered: bool = false
	var horn_alerted: bool = false           # snapped awake by Engine 9's Grover air horn
	var merging: bool = false        # easing back into the lane after a yield
	var soft_brake: bool = false
	var near_ids: PackedInt32Array = PackedInt32Array()
	var near_expiry: int = -1        # tick after which near_ids is rebuilt
	var far: bool = false            # out of sight: simulated in coarser steps
	var lod: int = 0                 # 0 full detail, 1 beyond DETAIL_DIST, 2 hidden
	var wheel_dist: float = 0.0      # rolled, and time passed, since the wheels were last turned
	var wheel_dt: float = 0.0
	var blocked: bool = false
	var braking: bool = false
	var brake_hold: float = 0.0
	var jam_time: float = 0.0        # time stopped by crossing/opposing traffic only
	var ghost_time: float = 0.0      # >0: ignore stationary cross traffic to dissolve a gridlock
	var tail_mesh: MeshInstance3D
	var head_mesh: MeshInstance3D
	var turn_l_mesh: MeshInstance3D
	var turn_r_mesh: MeshInstance3D
	var tail_state: int = -1
	var head_state: int = -1
	var signal_mode: int = 0          # 0=off, 1=left, 2=right, 3=4-way hazard
	var bus_stop_id: int = -1
	var bus_dwell: float = 0.0
	var bus_cooldown: float = 0.0
	var stop_sign_id: int = -1
	var stop_sign_dwell: float = 0.0
	var mass: float = 1600.0          # kg
	var height: float = 1.6
	var model_path: String = ""
	var crashed: bool = false         # true = VehicleCrashPhysics owns the body, lights & cur_speed
	var shadow_meshes: Array[GeometryInstance3D] = []
	var shadows_on: bool = true
	var turn_state: int = -1         # bit 0 = left lamp lit, bit 1 = right
	var rig: BusRig                  # walk-in TriMet buses only
	# V15K Multi-Part Real Portland Fleet: cached 19-node parts, live-spinning steering wheels & stowed SRS airbags.
	var v15k: bool = false
	var v15k_parts: Dictionary = {}                    # part name (see V15K_PARTS) -> Node3D on this instance
	var wheel_nodes: Array[Node3D] = []                # [FL, FR, RL, RR]
	var wheel_radius: float = 0.34
	var wheel_spin: float = 0.0                        # accumulated rolling angle
	var steer_cur: float = 0.0                         # smoothed steer angle on FL/FR
	var prev_yaw: float = 0.0                          # to derive yaw rate for steering
	var airbag_nodes: Array[Node3D] = []               # stowed on intact cars (hidden), unhidden on crash
	var car_paint_mat: StandardMaterial3D              # per-instance duplicate tinted with V15K_PAINTS
	var base_paint_color: Color = Color.WHITE
	# V16 Phase 1D: Player reactivity, ABS emergency braking, horns, pedestrian impact & fire damage
	var emergency_decel: float = 11.0                  # ABS decel (9.5..11.5 m/s^2)
	var emergency_brake: bool = false
	var player_speed_limit: float = INF
	var player_hold_stop: bool = false
	var player_wait_timer: float = 0.0                 # +0.8 s patience buffer after player clears lane
	var hazard_stop_timer: float = 0.0                 # 4.5 s full hazard stop after pedestrian impact
	var horn_cooldown: float = 0.0
	var horn_pitch: float = 1.0
	var horn_count: int = 0
	var screech_cooldown: float = 0.0
	var screech_count: int = 0
	var impact_cooldown: float = 0.0
	var fire_damage: float = 0.0
	var fire_stalled: bool = false
	var fire_smoke: CPUParticles3D

	func clear_maneuver() -> void:
		lat = 0.0
		lat_target = 0.0
		lat_vel = 0.0
		yield_t = 0.0
		yield_age = 0.0
		yield_near = false
		yield_passed_e9 = false
		distract_delay_t = 0.0
		distract_triggered = false
		horn_alerted = false
		merging = false
		soft_brake = false
		emergency_brake = false
		player_speed_limit = INF
		player_hold_stop = false
		player_wait_timer = 0.0
		hazard_stop_timer = 0.0


var world_data: WorldData
var engine9_ref: Engine9Controller
var weather_ref: WeatherLightingController
var signal_ctrl: TrafficSignalController

var vehicles: Array[AIVehicle] = []
## Crashed vehicles every driver must stop for: struck AI vehicles plus MVC scene wrecks. Owned by VehicleCrashPhysics.
var wrecks: Array[AIVehicle] = []
var crash_physics: VehicleCrashPhysics

var _road_obstacles: Dictionary = {}                          # id -> Vector3(x, z, radius)
var _obstacle_xz_r: PackedVector3Array = PackedVector3Array() # flat (x, z, radius) cache for <10 us/frame hot path
var _obs_min_x: float = INF
var _obs_max_x: float = -INF
var _obs_min_z: float = INF
var _obs_max_z: float = -INF

var _models: Dictionary = {}          # glb path -> {scene, scale, half_len, tail, head}
var _placed: PackedVector2Array = PackedVector2Array()
var _pos: PackedVector2Array = PackedVector2Array()
var _fwd: PackedVector2Array = PackedVector2Array()
var _tick: int = 0
var _lod_focus: Vector3 = Vector3.INF         # camera position at the last _update_vehicle_lod()
var _blink_t: float = 0.0
var _tail_mats: Array[StandardMaterial3D] = []    # 0 = off, 1 = running, 2 = braking
var _head_mats: Array[StandardMaterial3D] = []    # 0 = off, 1 = on
var _amber_mats: Array[StandardMaterial3D] = []   # 0 = off, 1 = amber flash ON
var _probe: SurfaceProbe
var _bus_spec: Array = BUS_MODEL
var _bus_boxes: Array[BoxShape3D] = []        # shared by all walk-in buses, in BUS_HULL order
var _led_mats: Dictionary = {}                # headsign texture row -> material
var _player: Node3D
var _player_bus: AIVehicle                    # the bus the player is riding
var _glide_bus: AIVehicle                     # the bus whose visuals are currently drawn between physics ticks
var _bus_prompt: String = ""
var _fleet_count: Dictionary = {}
var _paint_count: Dictionary = {}                  # V15K car path -> how many have been painted
var _car_lanes: Array[Dictionary] = []   # {path, lane_off, road_half_w, hw, rank, name, bbox}
var _bus_lanes: Array[Dictionary] = []
var _bike_lanes: Array[Dictionary] = []
var _stream_accum: float = 0.0
var _stream_rng := RandomNumberGenerator.new()
var _stream_relocated_total: int = 0
var _stream_lanes: Dictionary = {}      # pool instance key -> lanes near the camera & their free-slot arc lengths, per pass
var _stream_ready: bool = false

var _junctions: PackedVector3Array = PackedVector3Array()    # x, z, half width of the widest street there
var _junction_grid: Dictionary = {}                           # Vector2i cell -> PackedInt32Array of junction indices

# Engine 9 as traffic sees it, refreshed once per tick
var _code3: bool = false
var _e9_alarm: bool = false
var _e9_moving: bool = false
var _e9_still_t: float = 999.0
var _e9_siren_prev: int = 0
var _e9_driven_prev: bool = false
var _e9_q2b: bool = false
var _e9_air_horn: bool = false
var _e9_horn_pulse_t: float = 0.0
var _e9_xz: Vector2 = Vector2.INF
var _e9_travel: Vector2 = Vector2.UP
var _curb_box: BoxShape3D
var _curb_query: PhysicsShapeQueryParameters3D
var _civilian_spawn_idx: int = 0

# V16 Phase 1D: Procedural 3D horn / tire-screech / impact audio pool + fire-zone integration
var _sfx_pool: Array[AudioStreamPlayer3D] = []
var _sfx_pool_i: int = 0
var _car_horn_wav: AudioStreamWAV
var _bus_horn_wav: AudioStreamWAV
var _screech_wav: AudioStreamWAV
var _impact_thud_wav: AudioStreamWAV
var _global_horn_cooldown: float = 0.0
var _player_impact_cooldown: float = 0.0
var _last_horn_vehicle: String = ""
var _last_screech_vehicle: String = ""
var _world_fx_ref: Node
var _fire_engine_ref: Node
var _fire_refs_scanned: bool = false
var _fire_zone_accum: float = 0.0
var _fire_zones: Array[Dictionary] = []
var _manual_fire_zones: Dictionary = {}
var _smoke_mesh: SphereMesh
var _smoke_mat: StandardMaterial3D


static func get_vehicle_mass_kg(path: String, is_bus_flag: bool = false, is_cyclist_flag: bool = false) -> float:
	if VEHICLE_MASS.has(path):
		return float(VEHICLE_MASS[path])
	if is_bus_flag:
		return 12500.0
	if is_cyclist_flag:
		return 95.0
	var low := path.to_lower()
	if "cybertruck" in low:
		return 3104.0
	if "modely" in low or "model_y" in low or "tesla_y" in low:
		return 2003.0
	if "cybercab" in low:
		return 1750.0
	if "rivian" in low:
		return 2950.0
	if "prius" in low:
		return 1550.0
	if "outback" in low or "crv" in low or "cr_v" in low:
		return 1850.0
	if "interceptor" in low:
		return 2150.0
	if "f150" in low or "f_150" in low or "sprinter" in low or "delivery" in low or "battalion" in low:
		return 2400.0
	if "bus" in low:
		return 12500.0
	if "cyclist" in low:
		return 95.0
	return 1600.0


## V16 5-Star NHTSA crash mass & structural rigidity profile for a vehicle model path.
static func get_vehicle_crash_profile(model_path: String) -> Dictionary:
	var low := model_path.to_lower()
	var is_bus_flag := "bus" in low
	var is_cyc_flag := "cyclist" in low
	var mass_kg := get_vehicle_mass_kg(model_path, is_bus_flag, is_cyc_flag)
	if "cybertruck" in low:
		return {"mass_kg": 3104.0, "rigidity": 1.75, "five_star": true}
	if "modely" in low or "model_y" in low or "tesla_y" in low:
		return {"mass_kg": 2003.0, "rigidity": 1.35, "five_star": true}
	if "cybercab" in low:
		return {"mass_kg": 1750.0, "rigidity": 1.30, "five_star": true}
	if is_bus_flag:
		return {"mass_kg": 12500.0, "rigidity": 1.45, "five_star": true}
	if "rivian" in low:
		return {"mass_kg": 2950.0, "rigidity": 1.35, "five_star": true}
	if "f150" in low or "f_150" in low:
		return {"mass_kg": 2400.0, "rigidity": 1.15, "five_star": false}
	if "interceptor" in low or "battalion" in low:
		return {"mass_kg": mass_kg, "rigidity": 1.20, "five_star": true}
	if "sprinter" in low or "delivery" in low:
		return {"mass_kg": 2400.0, "rigidity": 1.05, "five_star": false}
	if is_cyc_flag:
		return {"mass_kg": 95.0, "rigidity": 0.35, "five_star": false}
	return {"mass_kg": mass_kg, "rigidity": 1.0, "five_star": false}


static func _vehicle_emergency_decel(path: String, is_bus_flag: bool, is_cyclist_flag: bool) -> float:
	if is_cyclist_flag:
		return 7.5
	if is_bus_flag:
		return 9.5
	var low := path.to_lower()
	if "modely" in low or "model_y" in low or "cybercab" in low or "prius" in low:
		return 11.5
	if "cybertruck" in low:
		return 10.4
	if "outback" in low or "crv" in low or "interceptor" in low:
		return 11.0
	if "f150" in low or "rivian" in low or "sprinter" in low or "delivery" in low or "battalion" in low:
		return 10.2
	return 10.8


func _exit_tree() -> void:
	## Cleanly release all audio playbacks, pooled emitters & shared resources with zero exit RID leaks.
	for ap in _sfx_pool:
		if is_instance_valid(ap):
			ap.stop()
			ap.stream = null
	_sfx_pool.clear()
	_car_horn_wav = null
	_bus_horn_wav = null
	_screech_wav = null
	_impact_thud_wav = null
	for v in vehicles:
		if v.fire_smoke != null and is_instance_valid(v.fire_smoke):
			v.fire_smoke.emitting = false
		v.fire_smoke = null
	_smoke_mesh = null
	_smoke_mat = null
	_curb_query = null
	_curb_box = null
	_probe = null
	_bus_boxes.clear()
	_tail_mats.clear()
	_head_mats.clear()
	_amber_mats.clear()
	_led_mats.clear()
	_models.clear()
	_fire_zones.clear()
	_manual_fire_zones.clear()


static func corridor_centerline(corridor: String, step: float = 2.5) -> PackedVector2Array:
	return LanePath.smooth_centerline(CORRIDORS[corridor]["pts"] as Array, step)


func spawn_traffic(wd: WorldData, e9: Engine9Controller, wx: WeatherLightingController = null, sig: TrafficSignalController = null) -> void:
	world_data = wd
	engine9_ref = e9
	weather_ref = wx
	signal_ctrl = sig
	if weather_ref == null and e9 != null:
		weather_ref = e9.weather_ctrl
	if world_data == null:
		return
	_build_light_materials()
	var cars: Array = []
	var v15k_paths: Dictionary = {}
	var replaced_legacy: Dictionary = {}
	# V15K Museum-Grade Multi-Part Real Portland Fleet: preferred primary civilian road fleet. Each missing GLB
	# gracefully degrades to its V15K_FALLBACK v10 stand-in so headless tests never break before --import.
	for spec: Array in V15K_CAR_MODELS:
		var sp_path := str(spec[0])
		if _prepare_model(spec):
			cars.append(spec)
			v15k_paths[sp_path] = true
			if V15K_REPLACED_LEGACY.has(sp_path):
				replaced_legacy[str(V15K_REPLACED_LEGACY[sp_path])] = true
		else:
			var fb_path: String = V15K_FALLBACK.get(sp_path, "")
			if fb_path != "":
				var fb_spec: Array = spec.duplicate()
				fb_spec[0] = fb_path
				if _prepare_model(fb_spec):
					var already := false
					for c: Array in cars:
						if str(c[0]) == fb_path:
							already = true
							break
					if not already:
						cars.append(fb_spec)
	for spec: Array in CAR_MODELS:
		var sp_path := str(spec[0])
		if v15k_paths.has(sp_path) or replaced_legacy.has(sp_path):
			continue
		if sp_path.ends_with("v15_ppb_interceptor.glb") and not _prepare_model(spec):
			spec = PPB_MODEL_V10
			sp_path = str(spec[0])
		if _prepare_model(spec):
			var already := false
			for c: Array in cars:
				if str(c[0]) == sp_path:
					already = true
					break
			if not already:
				cars.append(spec)
	if cars.is_empty():
		push_warning("TrafficManager: no car models available")
		return
	var has_bus := false
	for spec: Array in [BUS_MODEL, BUS_MODEL_V10, BUS_MODEL_FALLBACK]:
		_bus_spec = spec
		has_bus = _prepare_model(spec)
		if has_bus:
			break
	process_priority = 10        # after the player has written its own prompt
	var has_cyc := _prepare_model(CYCLIST_MODEL)

	_probe = SurfaceProbe.new()
	_probe.add_glb("res://assets_v4/roads_v7_seamless.glb")

	var rng := RandomNumberGenerator.new()
	rng.seed = 9091706
	_stream_rng.seed = 9091711
	_car_lanes.clear()
	_bus_lanes.clear()
	_bike_lanes.clear()
	_spawn_chavez(cars, has_bus, has_cyc)
	for fleet: Array in CORRIDOR_FLEET:
		_spawn_corridor(fleet, cars, has_bus, has_cyc, rng)
	_spawn_extra_lanes(cars, rng)
	_register_outer_streaming_lanes()
	_probe = null    # only needed while baking lanes
	_build_junctions()

	_pos.resize(vehicles.size())
	_fwd.resize(vehicles.size())
	for v in vehicles:
		_place_vehicle(v, 0.0)
		v.prev_yaw = v.body.transform.basis.get_euler().y
	_refresh_kinematics()
	_track_engine9(0.0)
	_apply_lights()
	_update_vehicle_lod()


# --- Spawning ---------------------------------------------------------------------------------------------------

func _spawn_chavez(cars: Array, has_bus: bool, has_cyc: bool) -> void:
	var center := corridor_centerline("chavez")
	var outer := _bake_loop(center, 5.1)
	# Inner lanes turn around ~22 m earlier, clear of the swinging tail of a bus turning in the outer lane.
	var inner := _bake_loop(center.slice(9, center.size() - 9), 1.8)
	var bike := _bake_loop(center, 6.3)
	var hrw: float = ROAD_HALF_WIDTH["primary"]
	_register_lane(_car_lanes, outer, 5.1, hrw, "primary", "chavez_outer")
	_register_lane(_bus_lanes, outer, 5.1, hrw, "primary", "chavez_outer")
	_register_lane(_car_lanes, inner, 1.8, hrw, "primary", "chavez_inner")
	_register_lane(_bike_lanes, bike, 6.3, hrw, "primary", "chavez_bike")
	# [start z, +1 = northbound / -1 = southbound]. The first entry becomes vehicles[0]: a bus by Station 9.
	if has_bus:
		for st: Array in [[52.0, 1], [-64.0, -1], [-520.0, 1], [330.0, -1]]:
			_add_vehicle(_bus_spec, outer, _s_near_z(outer, st[0], st[1]), 5.1, hrw, "primary", 0.0)
	var car_i := 0
	for st: Array in [[112.0, 1], [-290.0, 1], [-820.0, -1], [150.0, -1]]:
		_add_vehicle(_pick_car(cars, car_i), outer, _s_near_z(outer, st[0], st[1]), 5.1, hrw, "primary", 0.3)
		car_i += 1
	for st: Array in [[82.0, 1], [-34.0, -1], [-96.0, 1], [205.0, -1], [240.0, 1], [-232.0, -1], [-700.0, 1], [-470.0, -1]]:
		_add_vehicle(_pick_car(cars, car_i), inner, _s_near_z(inner, st[0], st[1]), 1.8, hrw, "primary", 0.9)
		car_i += 1
	if has_cyc:
		for st: Array in [[20.0, -1], [-130.0, 1], [270.0, 1]]:
			_add_vehicle(CYCLIST_MODEL, bike, _s_near_z(bike, st[0], st[1]), 6.3, hrw, "primary", 0.0)


func _spawn_corridor(fleet: Array, cars: Array, has_bus: bool, has_cyc: bool, rng: RandomNumberGenerator) -> void:
	var corridor: Dictionary = CORRIDORS[fleet[0]]
	var hw: String = corridor["hw"]
	var off: float = LANE_OFFSET[hw]
	var hrw: float = ROAD_HALF_WIDTH[hw]
	var center := corridor_centerline(fleet[0])
	var n_bus: int = fleet[2] if has_bus else 0
	var n_total: int = int(fleet[1]) + n_bus
	var n_cyc: int = fleet[3] if has_cyc else 0
	if n_total > 0:
		var lane := _bake_loop(center, off)
		_register_lane(_car_lanes, lane, off, hrw, hw, str(fleet[0]))
		if hw == "primary" or hw == "secondary":
			_register_lane(_bus_lanes, lane, off, hrw, hw, str(fleet[0]))
		var phase := rng.randf()
		var bus_every := int(ceil(float(n_total) / float(n_bus))) if n_bus > 0 else 0
		var buses_left := n_bus
		for i in range(n_total):
			var s := lane.length * (float(i) + phase + rng.randf_range(-0.12, 0.12)) / float(n_total)
			var is_bus := buses_left > 0 and (i % bus_every == 0 or n_total - i <= buses_left)
			if is_bus:
				buses_left -= 1
				_add_vehicle(_bus_spec, lane, s, off, hrw, hw, 0.0, str(fleet[4]))
			else:
				_add_vehicle(_pick_car(cars, rng.randi_range(0, cars.size() - 1)), lane, s, off, hrw, hw, rng.randf_range(-0.8, 1.2))
	if n_cyc > 0:
		var bike_off := hrw - 1.0
		var bike := _bake_loop(center, bike_off)
		_register_lane(_bike_lanes, bike, bike_off, hrw, hw, str(fleet[0]) + "_bike")
		for i in range(n_cyc):
			_add_vehicle(CYCLIST_MODEL, bike, bike.length * (float(i) + 0.37) / float(n_cyc), bike_off, hrw, hw, rng.randf_range(-0.4, 0.4))


func _spawn_extra_lanes(cars: Array, rng: RandomNumberGenerator) -> void:
	## Remaining collectors from world_data.traffic_lanes (SE 20th, Burnside, 26th, 60th, ...), longest first.
	## Skips streets already covered above, and one-way carriageways (Powell, circles) where a two-way loop is wrong.
	var skip := ["Hawthorne", "Belmont", "Stark", "Division", "Glisan", "50th", "30th", "Ch\u00e1vez", "Chavez", "Powell", "Circle", "Sandy"]
	var picks: Array = []
	for lane: Dictionary in world_data.traffic_lanes:
		var nm := str(lane["name"])
		var covered := false
		for k: String in skip:
			if k in nm:
				covered = true
				break
		if covered or not LANE_OFFSET.has(str(lane["hw"])):
			continue
		var pts: Array = lane["pts"]
		var total := 0.0
		for i in range(pts.size() - 1):
			total += Vector2(float(pts[i][0]), float(pts[i][1])).distance_to(Vector2(float(pts[i + 1][0]), float(pts[i + 1][1])))
		if total > 300.0:
			picks.append([total, lane])
	picks.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	for i in range(mini(EXTRA_LANE_CARS, picks.size())):
		var lane: Dictionary = picks[i][1]
		var hw := str(lane["hw"])
		var off: float = LANE_OFFSET[hw]
		var hrw: float = float(ROAD_HALF_WIDTH[hw])
		var path := _bake_loop(LanePath.smooth_centerline(lane["pts"] as Array, 2.5), off)
		_register_lane(_car_lanes, path, off, hrw, hw, str(lane["name"]))
		if hw == "primary" or hw == "secondary":
			_register_lane(_bus_lanes, path, off, hrw, hw, str(lane["name"]))
		_add_vehicle(_pick_car(cars, rng.randi_range(0, cars.size() - 1)), path, rng.randf() * path.length, off, hrw, hw, 0.0)


func _register_lane(pool: Array[Dictionary], path: LanePath, lane_off: float, road_half_w: float, hw: String, lane_name: String) -> void:
	if path == null or path.pts.is_empty():
		return
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in path.pts:
		lo.x = minf(lo.x, p.x)
		lo.y = minf(lo.y, p.z)
		hi.x = maxf(hi.x, p.x)
		hi.y = maxf(hi.y, p.z)
	pool.append({
		"path": path,
		"lane_off": lane_off,
		"road_half_w": road_half_w,
		"hw": hw,
		"rank": ROAD_RANK.get(hw, 1),
		"name": lane_name,
		"bbox": Rect2(lo, hi - lo),
	})


func _register_outer_streaming_lanes() -> void:
	## Pre-bakes additional outer FMA 09 collector lanes (Mt. Tabor SE 60th / Thorburn / outer Belmont,
	## Laurelhurst Burnside / SE 28th, Buckman SE 20th / Morrison, Richmond SE 42nd / 52nd) for bubble
	## streaming ONLY — spawns ZERO extra vehicles so draw calls and physics stay constant!
	if world_data == null:
		return
	var one_way_skip := ["Powell", "Circle", "Sandy"]
	var candidates: Array = []
	for lane: Dictionary in world_data.traffic_lanes:
		var nm := str(lane.get("name", ""))
		var bad := false
		for k: String in one_way_skip:
			if k in nm:
				bad = true
				break
		var hw := str(lane.get("hw", ""))
		if bad or not LANE_OFFSET.has(hw):
			continue
		var pts: Array = lane.get("pts", [])
		if pts.size() < 2:
			continue
		var total := 0.0
		for i in range(pts.size() - 1):
			total += Vector2(float(pts[i][0]), float(pts[i][1])).distance_to(Vector2(float(pts[i + 1][0]), float(pts[i + 1][1])))
		if total >= 230.0:
			candidates.append([total, lane])
	candidates.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
	var added := 0
	for entry: Array in candidates:
		if added >= 20:
			break
		var lane: Dictionary = entry[1]
		var pts: Array = lane["pts"]
		var p_start := Vector2(float(pts[0][0]), float(pts[0][1]))
		var p_mid := Vector2(float(pts[pts.size() / 2][0]), float(pts[pts.size() / 2][1]))
		var p_end := Vector2(float(pts[-1][0]), float(pts[-1][1]))
		if _lane_already_covered(p_start, p_mid, p_end):
			continue
		var hw := str(lane["hw"])
		var off: float = LANE_OFFSET[hw]
		var hrw: float = float(ROAD_HALF_WIDTH[hw])
		var path := _bake_loop(LanePath.smooth_centerline(pts, 4.0), off)
		_register_lane(_car_lanes, path, off, hrw, hw, str(lane["name"]))
		if hw == "primary" or hw == "secondary":
			_register_lane(_bus_lanes, path, off, hrw, hw, str(lane["name"]))
		added += 1


func _lane_already_covered(p_start: Vector2, p_mid: Vector2, p_end: Vector2) -> bool:
	for info: Dictionary in _car_lanes:
		var box: Rect2 = info["bbox"]
		if not box.grow(45.0).has_point(p_mid):
			continue
		var path: LanePath = info["path"]
		var hits := 0
		for probe_p: Vector2 in [p_start, p_mid, p_end]:
			var best_d2 := INF
			for i in range(0, path.pts.size(), 4):
				var d2 := Vector2(path.pts[i].x, path.pts[i].z).distance_squared_to(probe_p)
				if d2 < best_d2:
					best_d2 = d2
			if best_d2 < 36.0 * 36.0:
				hits += 1
		if hits >= 2:
			return true
	return false


func _build_junctions() -> void:
	## Finds where two different streets' lanes cross, so drivers know where the stop lines are and never park in the box.
	_junctions.clear()
	_junction_grid.clear()
	var cells: Dictionary = {}
	for li in range(_car_lanes.size()):
		var path: LanePath = _car_lanes[li]["path"]
		for i in range(0, path.pts.size(), 2):
			var p := Vector2(path.pts[i].x, path.pts[i].z)
			var key := Vector2i((p / 6.0).floor())
			if not cells.has(key):
				cells[key] = []
			var here: Array = cells[key]
			for e: Array in here:
				var other: int = e[0]
				if other != li and absf(path.dirs[i].dot(e[2])) < 0.6:
					var mid: Vector2 = (p + (e[1] as Vector2)) * 0.5
					_add_junction(mid, maxf(_car_lanes[li]["road_half_w"], _car_lanes[other]["road_half_w"]))
			here.append([li, p, path.dirs[i]])
	if signal_ctrl != null:
		for q in signal_ctrl._signal_xz:
			_add_junction(q, ROAD_HALF_WIDTH["primary"])
	for i in range(_junctions.size()):
		var key := Vector2i((Vector2(_junctions[i].x, _junctions[i].y) / JUNCTION_CELL).floor())
		var ids: PackedInt32Array = _junction_grid.get(key, PackedInt32Array())
		ids.append(i)
		_junction_grid[key] = ids


func _add_junction(p: Vector2, half_w: float) -> void:
	## Each crossing is seen once per lane pair; the box of everything within 14 m is the junction.
	for i in range(_junctions.size()):
		var j := _junctions[i]
		if Vector2(j.x, j.y).distance_squared_to(p) < 14.0 * 14.0:
			_junctions[i] = Vector3(lerpf(j.x, p.x, 0.25), lerpf(j.y, p.y, 0.25), maxf(j.z, half_w))
			return
	_junctions.append(Vector3(p.x, p.y, half_w))


func _junction_near(p: Vector2, radius: float) -> Vector3:
	## Nearest junction (x, z, half width) within `radius` (<= JUNCTION_CELL), or Vector3.INF.
	var best := Vector3.INF
	var best_d2 := radius * radius
	var c := Vector2i((p / JUNCTION_CELL).floor())
	for dx in range(-1, 2):
		for dy in range(-1, 2):
			var ids: PackedInt32Array = _junction_grid.get(Vector2i(c.x + dx, c.y + dy), PackedInt32Array())
			for id in ids:
				var d2 := Vector2(_junctions[id].x, _junctions[id].y).distance_squared_to(p)
				if d2 < best_d2:
					best_d2 = d2
					best = _junctions[id]
	return best


func _bake_loop(center: PackedVector2Array, off: float) -> LanePath:
	var lp := LanePath.make_loop(center, off)
	lp.drape(world_data, _probe, 0.01, 0.06)
	return lp


func _s_near_z(path: LanePath, z: float, heading: int) -> float:
	## Arc length where a Chavez loop passes z travelling north (+1, -Z) or south (-1, +Z).
	var best := 0.0
	var best_d := INF
	for i in range(path.pts.size()):
		if signf(-path.dirs[i].y) != float(heading):
			continue
		var d := absf(path.pts[i].z - z)
		if d < best_d:
			best_d = d
			best = path.cum[i]
	return best


func _free_slot(path: LanePath, s: float) -> float:
	## Slide forward until at least MIN_SPAWN_GAP from every vehicle already placed, in any lane.
	for k in range(200):
		var cand := path.wrap_s(s + float(k) * 4.0)
		var p := path.pos_at(cand)
		var p2 := Vector2(p.x, p.z)
		var ok := true
		for q in _placed:
			if p2.distance_squared_to(q) < MIN_SPAWN_GAP * MIN_SPAWN_GAP:
				ok = false
				break
		if ok:
			return cand
	return path.wrap_s(s)


func _pick_car(cars: Array, i: int) -> Array:
	## cars[i], or the next model along once a liveried unit has reached its FLEET_CAP.
	for k in range(cars.size()):
		var spec: Array = cars[(i + k) % cars.size()]
		var n := int(_fleet_count.get(spec[0], 0))
		if n < int(FLEET_CAP.get(spec[0], 1 << 20)):
			_fleet_count[spec[0]] = n + 1
			return spec
	return cars[i % cars.size()]


func _add_vehicle(spec: Array, path: LanePath, s: float, lane_off: float, road_half_w: float, hw: String, spd_jitter: float, headsign: String = "") -> void:
	var v := AIVehicle.new()
	v.path = path
	v.s = _free_slot(path, s)
	v.base_speed = float(spec[4]) + spd_jitter
	v.cur_speed = v.base_speed * 0.6
	v.target_spd = v.base_speed
	v.rank = ROAD_RANK[hw]
	_build_body(v, spec, headsign, str(vehicles.size()))
	v.max_right = maxf(0.0, road_half_w - lane_off - v.half_wid - YIELD_CURB_MARGIN)
	# Deterministic exact 5% distracted Portland driver assignment (civilian cars only; never buses, cyclists, or agency rigs)
	var low_p := v.model_path.to_lower()
	var is_civilian_car := not v.is_bus and not v.is_cyclist and not ("ppb" in low_p) and not ("battalion" in low_p)
	if is_civilian_car:
		if _civilian_spawn_idx % 20 == 7:
			v.is_distracted_driver = true
			v.distract_base_s = 0.85 + float(posmod(_civilian_spawn_idx * 13, 11)) * 0.01
		_civilian_spawn_idx += 1
	add_child(v.body)

	vehicles.append(v)
	var p := path.pos_at(v.s)
	_placed.append(Vector2(p.x, p.z))


func _build_body(v: AIVehicle, spec: Array, headsign: String, tag: String) -> void:
	## Fill in the model-dependent fields and build the solid body, visuals & lamps. Does not enter the tree.
	var model: Dictionary = _models[spec[0]]
	v.half_len = model["half_len"]
	v.half_wid = spec[3]
	v.height = spec[2]
	v.model_path = str(spec[0])
	v.is_bus = spec == _bus_spec
	v.is_cyclist = spec == CYCLIST_MODEL
	v.mass = get_vehicle_mass_kg(v.model_path, v.is_bus, v.is_cyclist)
	v.emergency_decel = _vehicle_emergency_decel(v.model_path, v.is_bus, v.is_cyclist)
	v.accel = 1.5 if v.is_bus else (1.1 if v.is_cyclist else 2.8)
	var pitch_seed := posmod(hash(tag) + hash(v.model_path), 100) / 100.0
	if v.is_bus:
		v.horn_pitch = lerpf(0.94, 1.04, pitch_seed)
	elif "prius" in v.model_path:
		v.horn_pitch = lerpf(1.06, 1.16, pitch_seed)
	elif "modely" in v.model_path or "cybercab" in v.model_path:
		v.horn_pitch = lerpf(1.00, 1.10, pitch_seed)
	elif "cybertruck" in v.model_path or "f150" in v.model_path or "sprinter" in v.model_path or "rivian" in v.model_path or "delivery" in v.model_path or "battalion" in v.model_path:
		v.horn_pitch = lerpf(0.84, 0.94, pitch_seed)
	else:
		v.horn_pitch = lerpf(0.96, 1.06, pitch_seed)

	var body := AnimatableBody3D.new()
	body.name = "AI_%s_%s" % ["Bus" if v.is_bus else ("Cyclist" if v.is_cyclist else "Car"), tag]
	body.sync_to_physics = false
	body.collision_layer = VEHICLE_LAYER
	body.collision_mask = 0
	var size := Vector3(v.half_wid * 2.0, float(spec[2]), v.half_len * 2.0)
	var inst := (model["scene"] as PackedScene).instantiate() as Node3D
	inst.scale = model["scale"]
	if model["walk_in"]:
		_build_walk_in(v, body, inst, headsign)
	if bool(model.get("v15k", false)):
		_build_v15k(v, inst, str(spec[0]))
	elif bool(model["own_wheels"]):
		_bind_wheel_nodes(v, inst)
	elif not model["walk_in"] and not v.is_cyclist and model.has("legacy_wheels"):
		_attach_legacy_wheels(v, inst, model["legacy_wheels"] as Dictionary)
	var box := BoxShape3D.new()
	box.size = size
	var cs := CollisionShape3D.new()
	cs.name = "Envelope"
	cs.shape = box
	cs.position.y = size.y * 0.5
	# VehicleCrashPhysics measures & dents the last shape. A walk-in bus keeps it switched off: its hull is the hollow one.
	cs.disabled = v.rig != null
	body.add_child(cs)
	_apply_cull_dist(inst, CULL_DIST, v.shadow_meshes)
	if v.rig != null:
		_trim_interior(inst, v)
	body.add_child(inst)
	if not v.is_cyclist:
		v.tail_mesh = _make_light_node("TailBrakeLights", model["tail"])
		v.head_mesh = _make_light_node("Headlights", model["head"])
		body.add_child(v.tail_mesh)
		body.add_child(v.head_mesh)
		# Crisp glowing amber left & right turn-signal / 4-way hazard corner quads (front + rear)!
		var tl_m: ArrayMesh = model.get("turn_l")
		var tr_m: ArrayMesh = model.get("turn_r")
		if tl_m == null:
			tl_m = _build_turn_signal_mesh(-v.half_wid + 0.08, size.y * (0.26 if v.is_bus else 0.45), v.half_len - 0.04)
			tr_m = _build_turn_signal_mesh( v.half_wid - 0.08, size.y * (0.26 if v.is_bus else 0.45), v.half_len - 0.04)
		v.turn_l_mesh = _make_light_node("TurnSignalL", tl_m)
		v.turn_r_mesh = _make_light_node("TurnSignalR", tr_m)
		v.turn_l_mesh.material_override = _amber_mats[0]
		v.turn_r_mesh.material_override = _amber_mats[0]
		body.add_child(v.turn_l_mesh)
		body.add_child(v.turn_r_mesh)
	if headsign != "" and v.rig == null:
		_replace_headsign(body, inst, headsign, size)
	if v.rig != null:
		v.rig.visuals = [inst, v.tail_mesh, v.head_mesh, v.turn_l_mesh, v.turn_r_mesh]
	v.body = body


func _apply_cull_dist(n: Node, dist: float, shadow_out: Array[GeometryInstance3D] = []) -> void:
	if n is GeometryInstance3D:
		var gi := n as GeometryInstance3D
		gi.visibility_range_end = dist
		if gi.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_OFF:
			shadow_out.append(gi)
	for c in n.get_children():
		_apply_cull_dist(c, dist, shadow_out)


# --- Models & lights --------------------------------------------------------------------------------------------

func _prepare_model(spec: Array) -> bool:
	var path := str(spec[0])
	if _models.has(path):
		return true
	if not ResourceLoader.exists(path):
		return false
	var sc := load(path) as PackedScene
	if sc == null:
		return false
	var root := sc.instantiate() as Node3D
	if root == null:
		return false
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(root, meshes)
	if meshes.is_empty():
		root.free()
		return false
	# The largest mesh is the body; overlays (bus headsign/stripe) must not skew the measured size.
	var hull := meshes[0]
	for m in meshes:
		if m.mesh.get_aabb().get_volume() > hull.mesh.get_aabb().get_volume():
			hull = m
	var ab := hull.mesh.get_aabb()
	var scl := Vector3(float(spec[1]) / maxf(ab.size.x, 0.01), float(spec[2]) / maxf(ab.size.y, 0.01), 1.0)
	var walk_in := spec == BUS_MODEL
	if walk_in:
		scl = Vector3.ONE     # built to size; its bounds include the mirrors
		for part: String in BUS_LEAVES + BUS_WHEELS:
			if root.find_child(part, true, false) == null:
				push_warning("TrafficManager: %s has no %s, using the older bus" % [path, part])
				root.free()
				return false
	var v15k := path.contains("v15_car_")
	var is_tesla_v15k := path.contains("v15_car_tesla_")
	if v15k:
		# Tesla fleet (incl. 2-door Cybercab) requires all 4 separate Wheel_FL/FR/RL/RR nodes; standard V15K cars require all 19 parts.
		var req_parts: Array = V15K_WHEELS if is_tesla_v15k else V15K_PARTS
		for part: String in req_parts:
			if root.find_child(part, true, false) == null:
				push_warning("TrafficManager: %s missing V15K part %s — falling back to v10 stand-in" % [path, part])
				root.free()
				return false
		# Multi-part V15K cars are built to size in Blender; trust their native dimensions.
		scl = Vector3.ONE
	var half_len := ab.size.z * 0.5
	if is_tesla_v15k:
		var z_bounds := _collect_non_airbag_z_bounds(root, Transform3D.IDENTITY)
		if z_bounds.y > z_bounds.x + 1.0:
			half_len = (z_bounds.y - z_bounds.x) * 0.5
	var own_wheels := not walk_in and not v15k and spec != CYCLIST_MODEL
	for part: String in V15K_WHEELS:
		own_wheels = own_wheels and root.find_child(part, true, false) != null
	if own_wheels:
		# Built to size as well: squashing the body would shear the wheels as they steer. The push bumper counts as length.
		scl = Vector3.ONE
		var z0 := ab.position.z
		var z1 := ab.end.z
		for m in meshes:
			var at_z := m.position.z       # every part hangs straight off the root
			z0 = minf(z0, at_z + m.mesh.get_aabb().position.z)
			z1 = maxf(z1, at_z + m.mesh.get_aabb().end.z)
		half_len = (z1 - z0) * 0.5
	var entry := {"scene": sc, "scale": scl, "half_len": half_len, "tail": null, "head": null, "walk_in": walk_in, "v15k": v15k, "own_wheels": own_wheels}
	if spec != CYCLIST_MODEL and not walk_in and not v15k and not own_wheels:
		var lw := _extract_legacy_wheels(hull)
		if not lw.is_empty():
			entry["legacy_wheels"] = lw
	if spec != CYCLIST_MODEL:
		var is_bus := spec == _bus_spec
		var h: float = spec[2]
		var tail_y := float(spec[5]) if spec.size() > 6 else h * (0.30 if is_bus else 0.51)
		var head_y := float(spec[6]) if spec.size() > 6 else h * (0.22 if is_bus else 0.40)
		var lx := float(spec[3]) - 0.24
		var tm := hull.mesh.generate_triangle_mesh()
		entry["tail"] = _build_light_pair(tm, ab, scl, lx, tail_y, 1.0, Vector2(0.24, 0.13))
		entry["head"] = _build_light_pair(tm, ab, scl, lx, head_y, -1.0, Vector2(0.26, 0.12))
		if spec.size() > 6:
			# V10 corners taper (and the bus has a bike rack), so flat quads at the hull's extremes would hang in the air.
			for side: float in [-1.0, 1.0]:
				var sig := _build_light_pair(tm, ab, scl, lx, head_y - 0.11, -1.0, Vector2(0.22, 0.07), [side])
				entry["turn_l" if side < 0.0 else "turn_r"] = _build_light_pair(tm, ab, scl, lx, tail_y - 0.12, 1.0, Vector2(0.22, 0.07), [side], sig)
	root.free()
	_models[path] = entry
	return true


func _collect_meshes(n: Node, out: Array[MeshInstance3D]) -> void:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		var mi := n as MeshInstance3D
		# Enforce solid glossy dark automotive privacy glass (eliminates hollow X-ray greenhouse look & alpha overdraw!)
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			if mat is StandardMaterial3D:
				var sm := mat as StandardMaterial3D
				var nm := sm.resource_name.to_lower()
				if nm.begins_with("trimettintedglass"):
					# The walk-in bus has a cabin worth looking into. Plain alpha panes cast no shadow, so daylight gets in too.
					sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					sm.cull_mode = BaseMaterial3D.CULL_DISABLED
				elif "headlight_glass" in nm or "taillight_glass" in nm:
					# Preserve crisp sculpted LED headlight/taillight textures & clearcoat!
					sm.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
					if sm.albedo_texture == null:
						sm.albedo_color = Color(0.90, 0.93, 0.96) if "headlight" in nm else Color(0.60, 0.025, 0.02)
					sm.clearcoat_enabled = true
					sm.clearcoat = 0.85
					sm.clearcoat_roughness = 0.04
				elif "glass" in nm or "window" in nm:
					# V16 Phase 2: preserve transparent tinted glass over full 3D sculpted cabins!
					sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					sm.cull_mode = BaseMaterial3D.CULL_DISABLED
					if sm.albedo_texture == null:
						sm.albedo_color = Color(0.03, 0.045, 0.06, 0.42)
					sm.metallic = 0.16
					sm.roughness = 0.045
					sm.clearcoat_enabled = true
					sm.clearcoat = 1.0
					sm.clearcoat_roughness = 0.02
		out.append(mi)
	for c in n.get_children():
		_collect_meshes(c, out)


func _build_light_pair(tm: TriangleMesh, ab: AABB, scl: Vector3, lx: float, ly: float, end_sign: float, size: Vector2, sides: Array = [-1.0, 1.0], append_to: ArrayMesh = null) -> ArrayMesh:
	## Two light panels in one mesh, draped 3 cm proud of the real bumper surface. Bumpers are curved, so flat quads
	## at a fixed half_len - 0.05 would end up half buried in the bodywork.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var half := ab.size.z * 0.5
	var nx := 6
	var ny := 3
	for side: float in sides:
		var grid := PackedVector3Array()
		var depth := 0.0
		for iy in range(ny + 1):
			for ix in range(nx + 1):
				var x := side * lx + (float(ix) / float(nx) - 0.5) * size.x
				var y := ly + (float(iy) / float(ny) - 0.5) * size.y
				var z := -1.0
				if tm != null:
					var hit := tm.intersect_ray(Vector3(x / scl.x, y / scl.y, end_sign * (half + 2.0)), Vector3(0.0, 0.0, -end_sign))
					if not hit.is_empty():
						z = absf((hit["position"] as Vector3).z)
				depth = maxf(depth, z)
				grid.append(Vector3(x, y, z))
		if depth <= 0.0:
			depth = half - 0.05
		for k in range(grid.size()):
			# Limit the wrap-around so a ray that slips past the corner can't drag the panel down the flank.
			grid[k].z = end_sign * (clampf(grid[k].z, depth - 0.22, depth) + 0.03)
		for iy in range(ny):
			for ix in range(nx):
				var q := iy * (nx + 1) + ix
				for idx: int in [q, q + 1, q + nx + 2, q, q + nx + 2, q + nx + 1]:
					st.set_normal(Vector3(0.0, 0.0, end_sign))
					st.add_vertex(grid[idx])
	return st.commit(append_to)


func _make_light_node(node_name: String, mesh: ArrayMesh) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = LIGHT_CULL_DIST
	return mi


func _build_turn_signal_mesh(sx: float, ly: float, hz: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var hw := 0.09
	var hh := 0.07
	for z_end: float in [-hz - 0.02, hz + 0.02]:
		var n := Vector3(0.0, 0.0, signf(z_end))
		var v0 := Vector3(sx - hw, ly - hh, z_end)
		var v1 := Vector3(sx + hw, ly - hh, z_end)
		var v2 := Vector3(sx + hw, ly + hh, z_end)
		var v3 := Vector3(sx - hw, ly + hh, z_end)
		for p in [v0, v1, v2, v0, v2, v3]:
			st.set_normal(n); st.add_vertex(p)
	return st.commit()


func _build_light_materials() -> void:
	# Deep-red emission colours: a saturated (1, 0, 0) at energy 6 tonemaps to orange under ACES.
	_tail_mats = [
		_light_mat(Color(0.22, 0.01, 0.01), Color.BLACK, 0.0),
		_light_mat(Color(0.20, 0.0, 0.01), Color(0.32, 0.0, 0.015), 1.8),
		_light_mat(Color(0.20, 0.0, 0.01), Color(0.40, 0.0, 0.03), 6.0),
	]
	_head_mats = [
		_light_mat(Color(0.80, 0.80, 0.78), Color(1.0, 0.93, 0.80), 0.0),
		_light_mat(Color(1.0, 0.96, 0.88), Color(1.0, 0.93, 0.80), 5.0),
	]
	_amber_mats = [
		_light_mat(Color(0.32, 0.18, 0.02), Color.BLACK, 0.0),
		_light_mat(Color(1.0, 0.62, 0.04), Color(1.0, 0.56, 0.02), 6.5),
	]


func _light_mat(albedo: Color, glow: Color, energy: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = albedo
	m.roughness = 0.25
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	if energy > 0.0:
		m.emission_enabled = true
		m.emission = glow
		m.emission_energy_multiplier = energy
	return m


func _replace_headsign(body: Node3D, inst: Node3D, text: String, size: Vector3) -> void:
	## The bus GLB has "75 CESAR CHAVEZ" baked into its LED sign; Routes 14 & 15 need their own.
	var overlay := inst.find_child("TriMet_Overlay*", true, false) as MeshInstance3D
	if overlay == null or overlay.mesh == null:
		return
	var dark := StandardMaterial3D.new()
	dark.albedo_color = Color(0.02, 0.02, 0.025)
	dark.roughness = 0.3
	overlay.set_surface_override_material(0, dark)
	# The V10 bus repeats the baked Route 75 text on its side & rear boards.
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(inst, meshes)
	for mi in meshes:
		for si in range(mi.mesh.get_surface_count()):
			var sm := mi.mesh.surface_get_material(si)
			if sm != null and sm.resource_name == "TriMetLEDSide":
				mi.set_surface_override_material(si, dark)
	var lbl := Label3D.new()
	lbl.name = "LED_Headsign"
	lbl.text = text
	lbl.font_size = 48
	lbl.pixel_size = 0.0050
	lbl.outline_size = 0
	lbl.modulate = Color(1.0, 0.62, 0.08)
	lbl.double_sided = false
	lbl.position = Vector3(0.0, size.y * 0.85, overlay.mesh.get_aabb().position.z - 0.03)
	lbl.rotation.y = PI
	lbl.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	lbl.visibility_range_end = 160.0
	body.add_child(lbl)


func _lights_wanted() -> bool:
	if weather_ref == null:
		return false
	return weather_ref.night_factor > 0.25 \
		or weather_ref.weather == WeatherLightingController.Weather.RAIN \
		or weather_ref.weather == WeatherLightingController.Weather.HEAVY_FOG


func _apply_lights() -> void:
	var on := _lights_wanted()
	var head := 1 if on else 0
	var blink_on := fposmod(_blink_t, 0.46) < 0.23
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.lod > 0 and (v.lod == 2 or (i + _tick) % DETAIL_STRIDE != 0):
			continue
		if v.tail_mesh == null or v.crashed:
			continue
		var tail := 2 if v.braking else (1 if on else 0)
		if tail != v.tail_state:
			v.tail_state = tail
			v.tail_mesh.material_override = _tail_mats[tail]
		if head != v.head_state:
			v.head_state = head
			v.head_mesh.material_override = _head_mats[head]
		if v.turn_l_mesh != null:
			var l_lit := blink_on and (v.signal_mode == 1 or v.signal_mode == 3)
			var r_lit := blink_on and (v.signal_mode == 2 or v.signal_mode == 3)
			var turn := (1 if l_lit else 0) | (2 if r_lit else 0)
			if turn != v.turn_state:
				v.turn_state = turn
				v.turn_l_mesh.material_override = _amber_mats[1 if l_lit else 0]
				v.turn_r_mesh.material_override = _amber_mats[1 if r_lit else 0]


# --- Driving ----------------------------------------------------------------------------------------------------

func _physics_process(delta: float) -> void:
	if world_data == null or vehicles.is_empty():
		return
	_tick += 1
	_blink_t += delta
	_global_horn_cooldown = maxf(0.0, _global_horn_cooldown - delta)
	_player_impact_cooldown = maxf(0.0, _player_impact_cooldown - delta)
	_track_engine9(delta)
	_refresh_fire_zones(delta)
	var tick_delta := delta
	# Step walk-in buses first so _player_bus is up-to-date before evaluating on-foot player reactivity.
	for i in range(vehicles.size()):
		var vb := vehicles[i]
		if vb.rig != null:
			_step_bus(vb, tick_delta)
	var on_foot_player := _get_on_foot_player()
	var player_xz := Vector2(on_foot_player.global_position.x, on_foot_player.global_position.z) if on_foot_player != null else Vector2.INF
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.horn_cooldown > 0.0:
			v.horn_cooldown = maxf(0.0, v.horn_cooldown - tick_delta)
		if v.screech_cooldown > 0.0:
			v.screech_cooldown = maxf(0.0, v.screech_cooldown - tick_delta)
		if v.impact_cooldown > 0.0:
			v.impact_cooldown = maxf(0.0, v.impact_cooldown - tick_delta)
		if v.hazard_stop_timer > 0.0:
			v.hazard_stop_timer = maxf(0.0, v.hazard_stop_timer - tick_delta)
		if v.crashed:
			_refresh_vehicle(i)
			continue
		if on_foot_player != null and v.far and _pos[i].distance_squared_to(player_xz) < 64.0 * 64.0:
			v.far = false
		delta = tick_delta
		if (i + _tick) % PERCEPTION_STRIDE == 0:
			_perceive(i, tick_delta * float(PERCEPTION_STRIDE))
			if v.far:
				delta = tick_delta * float(PERCEPTION_STRIDE)
		elif v.far:
			continue
		if not v.far:
			_step_player_reactivity(v, i, on_foot_player, tick_delta)
		var prev := v.cur_speed
		var tgt := minf(minf(v.target_spd, v.path.vmax_at(v.s)), v.player_speed_limit)
		if v.hazard_stop_timer > 0.0 or v.fire_stalled or v.player_hold_stop or (v.rig != null and v.rig.open > 0.0):
			tgt = 0.0                         # never pull away with open doors, stalled, hazard-stopped, or player in lane
		var decel_rate := v.emergency_decel if v.emergency_brake else ((YIELD_DECEL * 1.3 if v.horn_alerted else YIELD_DECEL) if v.soft_brake else 9.0)
		v.cur_speed = move_toward(v.cur_speed, tgt, (v.accel if tgt > v.cur_speed else decel_rate) * delta)
		var decel := (prev - v.cur_speed) / maxf(delta, 0.0001)
		if v.blocked or v.emergency_brake or v.player_hold_stop or v.hazard_stop_timer > 0.0 or v.fire_stalled or prev > tgt + 1.2 or decel > 1.0:
			v.brake_hold = maxf(v.brake_hold, 0.35 if v.emergency_brake else 0.25)
		else:
			v.brake_hold = maxf(0.0, v.brake_hold - delta)
		v.braking = v.brake_hold > 0.0
		if v.hazard_stop_timer > 0.0 or v.fire_stalled:
			v.signal_mode = 3
		var prev_lat := v.lat
		# Smooth curb pull-over steering while rolling (crisper when pulling right for Code-3; strictly inside v.max_right so zero sidewalk driving!)
		var pulling_over := v.yield_t > 0.0 and v.lat_target > v.lat + 0.04
		var lat_cap := minf(1.55 if pulling_over else 1.05, maxf(v.cur_speed * (0.42 if pulling_over else 0.26), 0.28 if (pulling_over and v.cur_speed > 0.25) else 0.0))
		var lat_acc := (3.0 if v.horn_alerted else 2.4) if pulling_over else 1.6
		var lat_gain := 2.2 if pulling_over else 1.8
		v.lat_vel = clampf(move_toward(v.lat_vel, (v.lat_target - v.lat) * lat_gain, lat_acc * delta), -lat_cap, lat_cap)
		v.lat = clampf(v.lat + v.lat_vel * delta, -0.65, v.max_right)
		if v.cur_speed > 0.02 or v.lat != prev_lat:
			var dist := v.cur_speed * delta
			v.s = v.path.wrap_s(v.s + dist)
			_place_vehicle(v, (v.lat - prev_lat) / maxf(dist, 0.02))
			_refresh_vehicle(i)
			_turn_wheels(i, dist, delta)
		else:
			_turn_wheels(i, 0.0, delta)
	_turn_rider()
	if _tick % 6 == 0:
		_refresh_bus_prompt()
	_apply_lights()
	if _tick % SHADOW_STRIDE == 0:
		_update_vehicle_lod()
	_stream_bubble_around_camera(tick_delta)


func _turn_wheels(i: int, dist: float, delta: float) -> void:
	## Every tick close by; from DETAIL_DIST on, one larger step every DETAIL_STRIDE ticks, staggered across the fleet.
	var v := vehicles[i]
	if v.lod == 2 or v.wheel_nodes.is_empty():
		return
	v.wheel_dist += dist
	v.wheel_dt += delta
	if v.lod == 1 and (i + _tick) % DETAIL_STRIDE != 0:
		return
	_update_vehicle_wheels(v, v.wheel_dist, v.wheel_dt)
	v.wheel_dist = 0.0
	v.wheel_dt = 0.0


func _update_vehicle_lod() -> void:
	## Shadow, detail & visibility of every vehicle by its distance from the active camera.
	var focus := _resolve_stream_focus()
	if not focus.is_finite():
		return
	_lod_focus = focus
	var focus2 := Vector2(focus.x, focus.z)
	for v in vehicles:
		if v.body != null and is_instance_valid(v.body):
			_sort_vehicle(v, focus2)
	for v in wrecks:
		if v.path == null and v.body != null and is_instance_valid(v.body):      # staged scenes; the others are in the list above
			_sort_vehicle(v, focus2)


func _sort_vehicle(v: AIVehicle, focus2: Vector2) -> void:
	var p := v.body.global_position if v.body.is_inside_tree() else v.body.position
	var xz := Vector2(p.x, p.z)
	var d2 := xz.distance_squared_to(focus2)
	v.far = d2 > FAR_SIM_DIST * FAR_SIM_DIST and xz.distance_squared_to(_e9_xz) > FAR_SIM_DIST * FAR_SIM_DIST
	var edge := SHADOW_OFF_DIST if v.shadows_on else SHADOW_ON_DIST
	var want_sh := d2 <= edge * edge
	if want_sh != v.shadows_on:
		v.shadows_on = want_sh
		var mode := GeometryInstance3D.SHADOW_CASTING_SETTING_ON if want_sh else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		for gi in v.shadow_meshes:
			if is_instance_valid(gi):
				gi.cast_shadow = mode
	var out := HIDE_DIST if v.lod < 2 else SHOW_DIST
	var lod := 0
	if d2 > out * out and not v.crashed and v.path != null and v.fire_smoke == null:      # smoke is seen from further away
		lod = 2
	elif d2 > DETAIL_DIST * DETAIL_DIST:
		lod = 1
	if lod != v.lod:
		if (lod == 2) != (v.lod == 2):
			v.body.visible = lod != 2
			v.wheel_dist = 0.0
			v.wheel_dt = 0.0
		v.lod = lod


# --- City-Wide Camera-Bubble Streaming --------------------------------------------------------------------------

func get_vehicle_count_near(center: Vector3, radius: float = 220.0) -> int:
	## Count active AI vehicles within horizontal `radius` metres of `center` (for HUD telemetry & verification).
	var r2 := radius * radius
	var c2 := Vector2(center.x, center.z)
	var count := 0
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.body == null or not is_instance_valid(v.body):
			continue
		var p := v.body.global_position if v.body.is_inside_tree() else v.body.position
		if Vector2(p.x, p.z).distance_squared_to(c2) <= r2:
			count += 1
	return count


func _resolve_stream_focus(focus_override: Vector3 = Vector3.INF) -> Vector3:
	if focus_override.is_finite():
		return focus_override
	if is_inside_tree() and get_viewport() != null:
		var cam := get_viewport().get_camera_3d()
		if cam != null:
			return cam.global_position
	if engine9_ref != null and is_instance_valid(engine9_ref):
		return engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position
	return Vector3.INF


func _stream_bubble_around_camera(dt: float, focus_override: Vector3 = Vector3.INF) -> int:
	## Amortized city-wide traffic streaming (~1.25 s cadence, max 2 vehicles relocated per pass).
	## Smoothly recycles distant unseen vehicles onto active corridors 120-235 m around the camera
	## (never inside 90 m, and always >= MIN_SPAWN_GAP from every other vehicle, wreck & Engine 9).
	if not focus_override.is_finite():
		_stream_accum += dt
		if _stream_accum < STREAM_INTERVAL:
			return 0
	if vehicles.is_empty() or _car_lanes.is_empty():
		return 0
	var focus := _resolve_stream_focus(focus_override)
	if not focus.is_finite():
		return 0
	var focus2 := Vector2(focus.x, focus.z)
	# One tick scans the car lanes, the next relocates, so neither costs a visible slice of the frame.
	if not _stream_ready or focus_override.is_finite():
		_stream_lanes.clear()
		_lanes_in_bubble(_car_lanes, focus2)
		_stream_ready = true
		if not focus_override.is_finite():
			return 0
	_stream_ready = false
	_stream_accum = 0.0
	var checks_left := (1 << 30) if focus_override.is_finite() else STREAM_SLOT_CHECKS

	# Gather eligible distant vehicles (non-crashed, non-bus-dwelling, non-stalled; skip buses/cyclists unless > 750 m away).
	var eligible: Array = []
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.crashed or v.bus_dwell > 0.0 or v.hazard_stop_timer > 0.0 or v.fire_stalled or v.body == null or not is_instance_valid(v.body):
			continue
		var dist := _pos[i].distance_to(focus2)
		var min_far := STREAM_SPECIAL_DIST if (v.is_bus or v.is_cyclist) else STREAM_RECYCLE_DIST
		if dist > min_far:
			eligible.append([dist, i])
	if eligible.is_empty():
		return 0
	eligible.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))

	var nearby_total := get_vehicle_count_near(focus, STREAM_LANE_MAX_DIST)
	var relocated := 0
	for item: Array in eligible:
		if relocated >= STREAM_MAX_PER_PASS or checks_left <= 0:
			break
		var vi: int = item[1]
		var v := vehicles[vi]
		var pool: Array[Dictionary] = _bike_lanes if v.is_cyclist else (_bus_lanes if v.is_bus else _car_lanes)
		if pool.is_empty():
			continue
		var cands := _find_stream_candidate_lanes(pool, focus2, v)
		if cands.is_empty():
			continue
		# Stop pulling cars in once the local bubble is already bustling and every nearby corridor has >= 4 vehicles.
		if nearby_total >= STREAM_BUBBLE_TARGET and int(cands[0]["nearby"]) >= STREAM_CORRIDOR_LOW_COUNT:
			break
		var moved := false
		for cand: Dictionary in cands:
			var lane_info: Dictionary = cand["lane"]
			var path: LanePath = lane_info["path"]
			var slots: PackedFloat32Array = cand["slots"]
			if slots.is_empty():
				continue
			var n_slots := slots.size()
			var start_idx := _stream_rng.randi_range(0, n_slots - 1)
			var tries := mini(mini(n_slots, 18), checks_left)
			for k in range(tries):
				checks_left -= 1
				var s := slots[(start_idx + k * 3) % n_slots]
				var p := path.pos_at(s)
				var p2 := Vector2(p.x, p.z)
				if not _is_stream_slot_clear(p2, focus2, vi):
					continue
				v.path = path
				v.s = s
				v.rank = int(lane_info["rank"])
				v.max_right = maxf(0.0, float(lane_info["road_half_w"]) - float(lane_info["lane_off"]) - v.half_wid - YIELD_CURB_MARGIN)
				v.clear_maneuver()
				v.cur_speed = v.base_speed * 0.72
				v.target_spd = v.base_speed
				v.blocked = false
				v.braking = false
				v.brake_hold = 0.0
				v.jam_time = 0.0
				v.ghost_time = 0.0
				v.stop_sign_id = -1
				v.stop_sign_dwell = 0.0
				v.bus_stop_id = -1
				v.bus_dwell = 0.0
				v.bus_cooldown = 2.0 if v.is_bus else 0.0
				v.signal_mode = 0
				v.horn_cooldown = 0.0
				v.screech_cooldown = 0.0
				v.impact_cooldown = 0.0
				v.steer_cur = 0.0
				_clear_vehicle_fire_state(v)
				_shut_bus_now(v)
				_place_vehicle(v, 0.0)
				v.prev_yaw = v.body.transform.basis.get_euler().y
				var t := v.body.transform
				_pos[vi] = Vector2(t.origin.x, t.origin.z)
				_fwd[vi] = Vector2(-t.basis.z.x, -t.basis.z.z).normalized()
				_sort_vehicle(v, focus2)
				relocated += 1
				_stream_relocated_total += 1
				nearby_total += 1
				moved = true
				break
			if moved:
				break
	return relocated


func _find_stream_candidate_lanes(pool: Array[Dictionary], focus2: Vector2, v: AIVehicle) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var max_r2 := STREAM_LANE_MAX_DIST * STREAM_LANE_MAX_DIST
	for entry: Dictionary in _lanes_in_bubble(pool, focus2):
		var path: LanePath = entry["lane"]["path"]
		var nearby := 0
		for j in range(vehicles.size()):
			if vehicles[j].path == path and _pos[j].distance_squared_to(focus2) <= max_r2:
				nearby += 1
		var score := (1000.0 if nearby < STREAM_CORRIDOR_LOW_COUNT else 0.0) - float(nearby) * 50.0 + _stream_rng.randf_range(0.0, 12.0)
		if v.is_bus and path == v.path:
			score += 80.0   # keep TriMet buses on their signed route when that route passes near the camera
		out.append({"lane": entry["lane"], "slots": entry["slots"], "nearby": nearby, "score": score})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
	return out


func _lanes_in_bubble(pool: Array[Dictionary], focus2: Vector2) -> Array:
	## Lanes of `pool` passing the camera bubble and the arc lengths on them where a vehicle may appear. Cached per pass.
	var key := 0 if is_same(pool, _car_lanes) else (1 if is_same(pool, _bus_lanes) else 2)
	if _stream_lanes.has(key):
		return _stream_lanes[key]
	var found: Array = []
	for info: Dictionary in pool:
		var box: Rect2 = info["bbox"]
		if not box.grow(STREAM_LANE_MAX_DIST + 12.0).has_point(focus2):
			continue
		var path: LanePath = info["path"]
		var preferred := PackedFloat32Array()
		var fallback := PackedFloat32Array()
		var n_pts := path.pts.size()
		var step := 2 if n_pts > 40 else 1
		var i := 0
		while i < n_pts:
			var at := i
			var d := Vector2(path.pts[at].x, path.pts[at].z).distance_to(focus2)
			# Out of range by this much = no point within that distance along the lane can be in range either.
			var miss := maxf(d - STREAM_LANE_MAX_DIST, STREAM_LANE_MIN_DIST - d)
			i += maxi(step, int(miss / LANE_PT_SPACING))
			if d >= STREAM_SPAWN_MIN_DIST and d <= STREAM_SPAWN_MAX_DIST:
				preferred.append(path.cum[at])
			elif d >= STREAM_LANE_MIN_DIST + 4.0 and d <= STREAM_LANE_MAX_DIST:
				fallback.append(path.cum[at])
		var slots := preferred if not preferred.is_empty() else fallback
		if not slots.is_empty():
			found.append({"lane": info, "slots": slots})
	_stream_lanes[key] = found
	return found


func _is_stream_slot_clear(p2: Vector2, focus2: Vector2, ignore_idx: int) -> bool:
	if p2.distance_to(focus2) < STREAM_LANE_MIN_DIST:
		return false
	var gap2 := MIN_SPAWN_GAP * MIN_SPAWN_GAP
	for j in range(vehicles.size()):
		if j == ignore_idx:
			continue
		if _pos[j].distance_squared_to(p2) < gap2:
			return false
	for w in wrecks:
		if w.body == null or not is_instance_valid(w.body):
			continue
		var wp := w.body.global_position if w.body.is_inside_tree() else w.body.position
		if Vector2(wp.x, wp.z).distance_squared_to(p2) < gap2:
			return false
	if engine9_ref != null and is_instance_valid(engine9_ref):
		var ep := engine9_ref.global_position if engine9_ref.is_inside_tree() else engine9_ref.position
		if Vector2(ep.x, ep.z).distance_squared_to(p2) < gap2:
			return false
	if not _road_obstacles.is_empty():
		for obs: Vector3 in _obstacle_xz_r:
			var keep := MIN_SPAWN_GAP + obs.z
			var ox := obs.x - p2.x
			var oz := obs.y - p2.y
			if ox * ox + oz * oz < keep * keep:
				return false
	return true


func _refresh_kinematics() -> void:
	for i in range(vehicles.size()):
		_refresh_vehicle(i)
		vehicles[i].near_expiry = -1      # callers may have moved anything anywhere


func _refresh_vehicle(i: int) -> void:
	var t := vehicles[i].body.transform
	_pos[i] = Vector2(t.origin.x, t.origin.z)
	_fwd[i] = Vector2(-t.basis.z.x, -t.basis.z.z).normalized()


func _place_vehicle(v: AIVehicle, steer: float) -> void:
	var p := v.path.pos_at(v.s)
	var d := v.path.dir_at(v.s)
	var wb := v.half_len * 0.62
	var front := v.path.pos_at(v.s + wb)
	var back := v.path.pos_at(v.s - wb)
	# Chord length, not 2 * wb: in a U-turn the axles are closer together than the arc between them.
	var run := maxf(Vector2(front.x - back.x, front.z - back.z).length(), wb)
	var pitch := atan2(front.y - back.y, run)
	var yaw := atan2(-d.x, -d.y) - clampf(steer, -0.16, 0.16)
	var origin := Vector3(p.x - d.y * v.lat, (front.y + back.y) * 0.5, p.z + d.x * v.lat)
	v.body.transform = Transform3D(Basis.from_euler(Vector3(pitch, yaw, 0.0)), origin)


static func _speed_for_gap(gap: float, lead_speed: float) -> float:
	## Highest speed from which we can still stop comfortably behind something `gap` metres ahead.
	return sqrt(lead_speed * lead_speed + 2.0 * COMFORT_BRAKE * maxf(gap - STANDSTILL_GAP, 0.0)) if gap > STANDSTILL_GAP \
		else minf(lead_speed * 0.8, maxf(gap, 0.0))


func _perceive(i: int, dt: float) -> void:
	var v := vehicles[i]
	var p := _pos[i]
	var f := _fwd[i]
	var r := Vector2(-f.y, f.x)
	var limit := v.base_speed
	var shift := 0.0
	var cross_stop := false
	v.ghost_time = maxf(0.0, v.ghost_time - dt)
	var ghost := v.ghost_time > 0.0
	v.yield_t = maxf(0.0, v.yield_t - dt)
	# How far this vehicle can shift before it touches one alongside
	var room_r := INF
	var room_l := -INF
	# Pre-query signal ahead once per perception tick so both crossing-traffic anti-deadlock & stop-bar logic share it.
	var vp3 := v.body.global_position
	var sq: Dictionary = signal_ctrl.query_signal_ahead(vp3, f) if signal_ctrl != null else {}
	var my_sig_green := bool(sq.get("active", false)) and int(sq.get("state", 2)) == TrafficSignalController.LightState.GREEN
	# Anti-gridlock: detect a junction ahead so we never creep into an intersection box whose far side is jammed.
	var box_ahead := _junction_near(p + f * (v.half_len + 10.0), 16.0)
	var box_bar_gap := INF
	if box_ahead.is_finite():
		var b_along := (Vector2(box_ahead.x, box_ahead.y) - p).dot(f)
		if b_along > 0.0:
			box_bar_gap = b_along - box_ahead.z - 1.5 - v.half_len

	if _tick >= v.near_expiry:
		v.near_expiry = _tick + NEIGHBOUR_TICKS
		v.near_ids.clear()
		for j in range(_pos.size()):
			if j != i and p.distance_squared_to(_pos[j]) < NEIGHBOUR_DIST * NEIGHBOUR_DIST:
				v.near_ids.append(j)
	for j in v.near_ids:
		var o := vehicles[j]
		if o.crashed:
			continue    # handled by _avoid_wrecks: it may be sideways or off its lane
		var rel := _pos[j] - p
		if rel.length_squared() > SENSE_DIST * SENSE_DIST:
			continue
		# Same lane loop: exact spacing along the lane, correct on bends and through U-turns.
		if o.path == v.path:
			var ds := v.path.wrap_s(o.s - v.s)
			if ds < 48.0:
				# A long vehicle's tail swings out while it turns around, so hang further back from it.
				var swing := o.half_len * 0.5 if o.path.vmax_at(o.s) < 6.0 else 0.0
				limit = minf(limit, _speed_for_gap(ds - v.half_len - o.half_len - swing, o.cur_speed))
				# Keep-box-clear anti-gridlock: if a stopped/crawling lead vehicle leaves no room on the far side of an
				# intersection we have not yet entered, wait cleanly behind the near stop bar!
				if box_ahead.is_finite() and box_bar_gap > 0.25 and o.cur_speed < 0.7:
					var need_clear := box_bar_gap + box_ahead.z * 2.0 + v.half_len * 2.0 + 1.2
					if ds - v.half_len - o.half_len < need_clear:
						limit = minf(limit, _speed_for_gap(box_bar_gap, 0.0))
			continue

		var along := rel.dot(f)
		var side := rel.dot(r)
		var hd := f.dot(_fwd[j])
		var sn := sqrt(maxf(0.0, 1.0 - hd * hd))
		var ext_lat := o.half_len * sn + o.half_wid * absf(hd)
		var ext_fwd := o.half_len * absf(hd) + o.half_wid * sn
		var gap := along - v.half_len - ext_fwd

		if absf(hd) > 0.7:
			if absf(along) < v.half_len + ext_fwd + 2.5:
				var need := v.half_wid + ext_lat + 0.2
				if side > 0.0:
					room_r = minf(room_r, v.lat + side - need)
				else:
					room_l = maxf(room_l, v.lat + side + need)
			if o.is_cyclist and not v.is_cyclist and hd > 0.0 and along > -(v.half_len + ext_fwd) and gap < 26.0:
				# Give riders passing room by easing left within the lane.
				var want := side + v.lat - (v.half_wid + ext_lat + 0.12)
				if want < 0.0 and want > -0.8:
					shift = minf(shift, want)
			var clear := v.half_wid + ext_lat + (0.02 if o.is_cyclist or v.is_cyclist else 0.25)
			if along <= 0.0 or absf(side) >= clear:
				continue
			if hd > 0.0:
				if gap < 26.0:
					limit = minf(limit, _speed_for_gap(gap, o.cur_speed * hd))
			elif gap < 7.0 and i > j and not ghost:
				# Head-on only happens around U-turns: exactly one of the pair gives way.
				limit = minf(limit, _speed_for_gap(gap, 0.0))
				cross_stop = true
			continue

		# Crossing traffic: find where the two headings intersect.
		var det := f.cross(_fwd[j])
		if absf(det) < 0.3:
			continue
		var t_me := rel.cross(_fwd[j]) / det
		var t_ot := rel.cross(f) / det
		var my_gap := t_me - v.half_len - o.half_wid - 1.2
		var ot_gap := t_ot - o.half_len - v.half_wid - 1.2
		if my_gap < -0.6 or my_gap > 26.0 or t_ot + o.half_len + v.half_wid + 0.8 < 0.0:
			continue    # already committed / too far away / the other vehicle has cleared
		# Anti-deadlock: never yield to a stationary cross-street vehicle stopped cleanly outside our physical corridor
		# (e.g., waiting behind its own red-light / stop-sign bar while we hold GREEN!).
		if o.cur_speed < 0.25 and t_ot > o.half_len + v.half_wid + 0.35:
			if my_sig_green or ghost or ot_gap > 0.0:
				continue
		var must_yield := false
		if ot_gap <= 0.0:
			must_yield = not (ghost and o.cur_speed < 0.25)
		elif o.cur_speed > 0.4 and ot_gap < 30.0:
			var other_first := o.rank > v.rank
			if o.rank == v.rank:
				other_first = ot_gap < my_gap - 0.5 or (absf(ot_gap - my_gap) <= 0.5 and j < i)
			var clear_time := (maxf(my_gap, 0.0) + 2.0 * v.half_len + 2.0 * o.half_wid + 2.4) / maxf(v.cur_speed, 3.0)
			must_yield = other_first and ot_gap / o.cur_speed < clear_time + 0.8
		if must_yield:
			limit = minf(limit, sqrt(2.0 * COMFORT_BRAKE * maxf(my_gap - 0.4, 0.0)))
			cross_stop = true

	if not wrecks.is_empty():
		limit = _avoid_wrecks(v, p, f, r, limit)

	var obstacle_blocked := false
	if not _obstacle_xz_r.is_empty() and p.x >= _obs_min_x and p.x <= _obs_max_x and p.y >= _obs_min_z and p.y <= _obs_max_z:
		var obs_lim := _avoid_road_obstacles(v, p, f, r)
		if obs_lim < limit:
			limit = obs_lim
		obstacle_blocked = obs_lim <= 0.5

	var fire_blocked := false
	if not _fire_zones.is_empty():
		var f_res := _react_to_fire_zones(v, p, f, r, limit, shift, dt)
		limit = f_res.x
		shift = f_res.y
		fire_blocked = f_res.z > 0.5
		if v.fire_stalled:
			limit = 0.0
			fire_blocked = true

	if engine9_ref != null:
		var e9_res := _react_to_engine9(v, p, f, r, limit, shift, dt)
		limit = e9_res.x
		shift = e9_res.y
		var e9_rel := _e9_xz - p
		var e9_side := e9_rel.dot(r)
		if e9_side < 0.0 and absf(e9_rel.dot(f)) < v.half_len + 7.0 and absf(f.dot(_e9_travel)) > 0.7:
			room_l = maxf(room_l, v.lat + e9_side + v.half_wid + 1.29 + 0.3)    # never merge into the rig

	# Official PBOT Live Traffic Signals, STOP Signs & Real TriMet Bus Stop Pull-Ins!
	# V16: cyclists obey signals cleanly behind the stop bar AND follow through once inside an intersection box!
	var sig_mode := 0
	if signal_ctrl != null:
		# 1. Obey Red & Yellow Traffic Signals (stop cleanly behind stop bar; never freeze inside intersection box!)
		if bool(sq.get("should_stop", false)):
			var s_dist := float(sq.get("dist_m", 10.0))
			var is_preempt := bool(sq.get("preempted", false))
			var box := _junction_near(p + f * s_dist, 15.0)
			var bar_gap := s_dist - v.half_len - (box.z if box.is_finite() else 6.0) - (1.65 if is_preempt else 1.5)
			var brake_use := COMFORT_BRAKE * 1.2 if is_preempt else COMFORT_BRAKE
			if bar_gap >= (-0.45 if is_preempt else -0.25) and _can_stop_in(v, maxf(bar_gap, 0.0)):
				limit = minf(limit, sqrt(2.0 * brake_use * maxf(bar_gap, 0.0)))
			elif bar_gap >= 0.0 and (is_preempt or int(sq.get("state", 2)) != 1) and not v.is_cyclist:
				# Approaching red or Opticom-preempted cross street before entering the box: hold cleanly behind stop bar
				limit = minf(limit, _speed_for_gap(maxf(bar_gap, 0.0), 0.0))
			# Else: already past stop bar inside the intersection box -> maintain speed & clear the intersection!
		# 2. Obey Official PBOT STOP Signs (full 1.6s stop behind stop line, then proceed!)
		if not v.is_cyclist:
			if v.stop_sign_dwell > 0.0:
				v.stop_sign_dwell = maxf(0.0, v.stop_sign_dwell - dt)
				limit = 0.0
			else:
				var stq := signal_ctrl.query_stop_sign_ahead(vp3, f)
				if bool(stq.get("found", false)):
					var sid := int(stq.get("id", -1))
					if sid != v.stop_sign_id:
						var sg_gap := maxf(float(stq.get("dist_m", 8.0)) - v.half_len - 1.5, 0.0)
						limit = minf(limit, _speed_for_gap(sg_gap, 0.0))
						if sg_gap < STANDSTILL_GAP + 0.6 and v.cur_speed < 0.8:    # _speed_for_gap() stops that far short
							v.stop_sign_id = sid
							v.stop_sign_dwell = 1.6
		# 3. Authentic TriMet Bus Behavior: signal right -> pull to curb -> 4-way amber hazards for 5s -> signal left & merge!
		if v.is_bus:
			v.bus_cooldown = maxf(0.0, v.bus_cooldown - dt)
			if v.bus_dwell > 0.0:
				v.bus_dwell = maxf(0.0, v.bus_dwell - dt)
				limit = 0.0
				shift = maxf(shift, v.max_right)
				sig_mode = 3   # 4-way amber hazards flashing while boarding passengers!
				if v.bus_dwell <= 0.0:
					v.bus_cooldown = 24.0
					if v.rig != null and v.rig.unscheduled:
						v.bus_cooldown = 4.0      # the next real stop is still to come
						v.merging = true
			elif v.bus_cooldown <= 0.0:
				var bsq := signal_ctrl.query_bus_stop_ahead(vp3, f)
				if bool(bsq.get("found", false)):
					var bsid := int(bsq.get("id", -1))
					if bsid != v.bus_stop_id:
						var bd := float(bsq.get("dist_m", 18.0))
						shift = maxf(shift, v.max_right)
						sig_mode = 2   # Right amber turn signal approaching TriMet bus stop!
						if v.rig != null:
							v.rig.stop_sign_lit = v.rig.stop_requested or _player_bus == v    # light sign cleanly without triggering early pull-over
						var bgap := maxf(bd - v.half_len - 1.0, 0.0)
						limit = minf(limit, _speed_for_gap(bgap, 0.0))
						if bgap < STANDSTILL_GAP + 0.6 and v.cur_speed < 1.0:
							v.bus_stop_id = bsid
							v.bus_dwell = 5.0
							sig_mode = 3
			elif v.bus_cooldown > 20.5 and v.lat > 0.08:
				sig_mode = 1   # Left amber turn signal merging back out of TriMet bus stop!

	# Somebody pulled the stop cord, or waved at the door of a crawling bus: ease to the curb, stop & open up.
	var easing := false
	if v.rig != null and v.rig.stop_requested and v.bus_dwell <= 0.0:
		var in_box := _junction_near(p, 16.0)
		var clear_of_box := not in_box.is_finite() or Vector2(in_box.x, in_box.y).distance_to(p) > in_box.z + v.half_len + 0.5
		shift = maxf(shift, _yield_shift(v, room_r))
		limit = minf(limit, _yield_speed(v, p, shift))
		easing = true
		sig_mode = 2
		if v.cur_speed < 0.1 and clear_of_box:
			_open_bus(v, BUS_HOLD_S)

	# Code 3 pull-over, last so that it can only slow the vehicle further.
	v.soft_brake = easing
	if v.yield_t > 0.0:
		v.yield_age += dt
		v.merging = true
		shift = _yield_shift(v, room_r)
		var yield_limit := _yield_speed(v, p, shift)
		v.soft_brake = yield_limit < limit and limit > v.cur_speed - 0.2
		limit = minf(limit, yield_limit)
		sig_mode = 2
	else:
		v.yield_age = 0.0
		v.yield_near = false
		v.yield_passed_e9 = false
		if v.merging:
			v.merging = v.lat > 0.10
			if sig_mode == 0:
				sig_mode = 1
		else:
			v.horn_alerted = false

	# Automatic amber turn signals when pulling right for siren or shifting left around cyclists!
	if sig_mode == 0:
		if shift > 0.28 and v.lat < shift - 0.05:
			sig_mode = 2
		elif shift < -0.18 and v.lat > shift + 0.05:
			sig_mode = 1
	# Flash 4-way amber hazards when halted short of a fallen tree, fire, pedestrian impact, or stalled.
	if (obstacle_blocked or fire_blocked) and v.cur_speed < 0.8:
		sig_mode = 3
	if v.hazard_stop_timer > 0.0 or v.fire_stalled:
		sig_mode = 3
	v.signal_mode = sig_mode

	v.target_spd = maxf(limit, 0.0)
	if shift > 0.0:
		shift = minf(shift, maxf(room_r, 0.0))
	v.lat_target = clampf(shift, -0.65, v.max_right)
	if v.lat_target < v.lat:
		v.lat_target = maxf(v.lat_target, minf(v.lat, room_l))
	v.blocked = v.target_spd < 1.5 and v.target_spd < v.base_speed - 1.0

	# Fast deterministic anti-gridlock release: dissolves any rare cross-traffic / corner stalemate before queues lock up.
	if cross_stop and v.cur_speed < 0.18:
		v.jam_time += dt
		if v.jam_time > 4.5 + float(i % 4) * 0.75:
			v.jam_time = 0.0
			v.ghost_time = 4.5
	else:
		v.jam_time = 0.0


func _track_engine9(delta: float) -> void:
	_code3 = false
	_e9_q2b = false
	_e9_air_horn = false
	if engine9_ref == null or not is_instance_valid(engine9_ref):
		_e9_horn_pulse_t = maxf(0.0, _e9_horn_pulse_t - delta)
		return
	var e9 := engine9_ref
	var b := e9.global_transform.basis
	_e9_xz = Vector2(e9.global_position.x, e9.global_position.z)
	_e9_moving = absf(e9.speed_mps) > 0.6
	_e9_travel = Vector2(-b.z.x, -b.z.z).normalized() * (signf(e9.speed_mps) if _e9_moving else 1.0)
	var siren_node := e9.siren_audio
	var siren := siren_node.siren_mode if siren_node != null else 0
	var growler := bool(siren_node.growler_pressed) if siren_node != null else false
	var horn_now := bool(siren_node.air_horn_active) if siren_node != null else false
	_e9_q2b = growler or siren == SirenAudioSynthesizer.MODE_Q2B
	_e9_air_horn = horn_now
	if horn_now:
		_e9_horn_pulse_t = AIR_HORN_PULSE_HOLD_S
	else:
		_e9_horn_pulse_t = maxf(0.0, _e9_horn_pulse_t - delta)
	_e9_alarm = e9.strobes_on or siren > 0 or growler or horn_now
	# Starting the siren, Q2B pedal, air horn, or climbing into the cab counts as setting off, even before the wheels turn.
	if _e9_moving or siren != _e9_siren_prev or growler or horn_now or (e9.is_driven and not _e9_driven_prev):
		_e9_still_t = 0.0
	else:
		_e9_still_t += delta
	_e9_siren_prev = siren
	_e9_driven_prev = e9.is_driven
	_code3 = _e9_alarm and (e9.is_driven or _e9_moving or siren > 0 or growler or horn_now) and _e9_still_t < CODE3_IDLE_S


func is_code3_active() -> bool:
	## True while traffic is clearing a path for Engine 9.
	return _code3


func _react_to_engine9(v: AIVehicle, p: Vector2, f: Vector2, r: Vector2, limit_in: float, shift_in: float, dt: float = 0.05) -> Vector2:
	## Returns (speed limit, sideways shift) after accounting for Engine 9.
	## Starts or refreshes a Code-3 right-curb pull-over with 5% distracted Portland driver hesitation (~0.9 s,
	## cleared immediately by an Engine 9 air-horn blast) and smooth 3.5 s resume after Engine 9 passes.
	var limit := limit_in
	var shift := shift_in
	var e9 := engine9_ref
	var rel := _e9_xz - p
	var dist := rel.length()
	var horn_blast := _e9_air_horn or _e9_horn_pulse_t > 0.0
	var yield_reach := YIELD_HORN_AHEAD_M if horn_blast else (YIELD_Q2B_AHEAD_M if _e9_q2b else YIELD_AHEAD_M)
	if dist > maxf(yield_reach, CROSS_HOLD_M) + 25.0:
		if v.yield_t <= 0.0:
			v.distract_triggered = false
			v.distract_delay_t = 0.0
			v.horn_alerted = false
		return Vector2(limit, shift)
	var e_speed := absf(e9.speed_mps)
	var travel := _e9_travel
	var hd := f.dot(travel)
	var sn := sqrt(maxf(0.0, 1.0 - hd * hd))
	var ext_lat := 4.7 * sn + 1.29 * absf(hd)
	var ext_fwd := 4.7 * absf(hd) + 1.29 * sn
	var gap := rel.dot(f) - v.half_len - ext_fwd

	# Solid obstacle in our lane, parked or driving. (gap < -0.6 = it is beside us, so keep rolling past it.)
	if gap > -0.6 and absf(rel.dot(r)) < v.half_wid + ext_lat + 0.35:
		limit = minf(limit, _speed_for_gap(gap - 0.8, e_speed * maxf(hd, 0.0) if _e9_moving else 0.0))

	if absf(hd) < 0.7:
		limit = minf(limit, _hold_for_crossing(v, p, f, rel, e_speed))
	elif _code3:
		var ahead := -rel.dot(travel)                                  # distance ahead of Engine 9 along its travel direction
		v.yield_side = absf(rel.dot(Vector2(-travel.y, travel.x)))
		v.yield_near = hd > 0.0 and ahead > -2.0 and ahead < 42.0
		# Mid U-turn there is no right-hand curb to pull over to, so finish the turn first.
		if ahead > -3.0 and ahead < yield_reach and v.yield_side < YIELD_LATERAL_M and v.path.vmax_at(v.s) > 6.0:
			# 5% distracted Portland driver hesitation (~0.9 s delayed reaction, cleared promptly by an air-horn blast!)
			if v.is_distracted_driver and v.yield_t <= 0.0:
				if horn_blast and dist <= AIR_HORN_WAKE_DIST_M:
					v.distract_triggered = true
					v.distract_delay_t = 0.0
					v.horn_alerted = true
				elif not v.distract_triggered:
					v.distract_triggered = true
					v.distract_delay_t = v.distract_base_s
				elif v.distract_delay_t > 0.0:
					v.distract_delay_t = maxf(0.0, v.distract_delay_t - dt)
			if not (v.is_distracted_driver and v.distract_delay_t > 0.0):
				if horn_blast and dist <= AIR_HORN_WAKE_DIST_M:
					v.horn_alerted = true
				v.yield_t = YIELD_MERGE_DELAY
				v.yield_passed_e9 = false
		elif v.yield_t > 0.0 and ahead <= -3.0:
			# Engine 9 has cleanly passed: let yield_t count down the full 3.5 s before smooth left-signal resume!
			v.yield_passed_e9 = true
	else:
		if v.yield_t <= 0.0:
			v.distract_triggered = false
			v.distract_delay_t = 0.0
			v.horn_alerted = false

	if _e9_alarm and not _code3 and dist < YIELD_RADIUS:
		# Strobes flashing on the parked rig (its default state): ease off, but don't freeze Chavez forever.
		limit = minf(limit, v.base_speed * 0.7)
	return Vector2(limit, shift)


func _hold_for_crossing(v: AIVehicle, p: Vector2, f: Vector2, rel: Vector2, e_speed: float) -> float:
	## Speed limit for a vehicle whose path crosses Engine 9's. The engine always goes first. At Code 3 traffic waits at
	## the stop line from CROSS_HOLD_M out; with the siren going it also holds short of the apron before the rig rolls.
	var siren_on := _e9_siren_prev > 0 or _e9_q2b or _e9_air_horn or _e9_horn_pulse_t > 0.0
	if not (_code3 or _e9_moving or (engine9_ref.is_driven and siren_on)):
		return INF
	var det := f.cross(_e9_travel)
	if absf(det) < 0.3:
		return INF
	var to_line := rel.cross(_e9_travel) / det      # along our heading to Engine 9's line of travel
	var to_cross := rel.cross(f) / det              # along Engine 9's line to our crossing point
	if to_line + v.half_len + 1.79 < 0.0 or to_cross < -(7.5 + v.half_wid):
		return INF     # we have crossed, or Engine 9's tailboard has cleanly cleared the intersection
	if _code3 and (_e9_moving or siren_on) and to_cross < CROSS_HOLD_M + 4.7:
		var junction := _junction_near(p + f * to_line, 15.0)
		if junction.is_finite():
			var line_gap := (Vector2(junction.x, junction.y) - p).dot(f) - junction.z - 1.8 - v.half_len
			if _can_stop_in(v, line_gap):
				return sqrt(2.0 * COMFORT_BRAKE * maxf(line_gap, 0.0))
	# No marked junction (the apron, a side street), or already past the stop line: stop short of the rig itself.
	if to_cross - 4.7 < e_speed * 4.0 + 8.0:
		var near_gap := to_line - v.half_len - 3.29
		if _can_stop_in(v, near_gap):
			return sqrt(2.0 * COMFORT_BRAKE * maxf(near_gap - 0.6, 0.0))
	return INF         # too late to stop short, or already in front of the bumper: clear out, don't park there


static func _can_stop_in(v: AIVehicle, gap: float) -> bool:
	## Full braking, allowing the nose up to 0.9 m over the line.
	return v.cur_speed * v.cur_speed < 17.0 * maxf(gap + 0.9, 0.0) or (gap > -1.2 and v.cur_speed < 1.0)


func _yield_shift(v: AIVehicle, room_r: float) -> float:
	## Sideways target of a Code-3 pull-over: steers cleanly to the right curb (strictly clamped inside road half-width
	## `v.max_right` for guaranteed zero sidewalk driving!) and verified clear of parked cars, poles, trees & buildings.
	if v.cur_speed < 0.05 and v.lat > 0.15:
		return clampf(v.lat, 0.0, v.max_right)     # stopped cleanly at curb: hold position
	var preferred_cap := YIELD_PULL_MULTILANE if v.max_right > 2.6 else YIELD_PULL_RIGHT
	var preferred := clampf(preferred_cap - maxf(v.half_wid - 0.92, 0.0) * 0.9, YIELD_PULL_MIN, preferred_cap)
	var want := minf(minf(preferred, v.max_right), maxf(room_r, 0.0))
	for share: float in [1.0, 0.80, 0.60, 0.40]:
		var cand := want * share
		if cand <= v.lat + 0.05 or _curb_is_clear(v, cand):
			return clampf(cand, 0.0, v.max_right)
	return clampf(v.lat, 0.0, v.max_right)


func _yield_speed(v: AIVehicle, p: Vector2, shift: float) -> float:
	## Steers cleanly to the right curb while rolling, THEN decelerates smoothly to 0 instead of freezing in the center lane.
	## Never stops inside an intersection box, and rolls forward past parked cars when the right curb is temporarily occupied.
	var box := _junction_near(p, 16.0)
	if box.is_finite() and Vector2(box.x, box.y).distance_to(p) < box.z + v.half_len + 1.0:
		return 5.8
	# Still steering toward the right curb: keep gentle rolling speed so tires smoothly reach the curb without stalling mid-lane!
	if shift > 0.25 and v.lat < shift - 0.14:
		if v.horn_alerted:
			return clampf(v.base_speed * 0.54, 3.8, 6.0)
		return clampf(v.base_speed * 0.46, 3.2, 5.4)
	# Curb temporarily occupied right here (or narrow 1-lane street directly ahead of Engine 9): keep rolling forward to clear!
	if shift <= 0.25 and v.yield_near and v.yield_side < v.half_wid + 1.85 and not v.yield_passed_e9:
		return clampf(v.base_speed * (0.62 if v.max_right <= 0.45 else 0.52), 3.6, 6.2)
	# Cleanly pulled to the right curb (or already held for > 7.5 s): decelerate smoothly to a calm stop and hold until 3.5 s post-pass.
	if (shift > 0.20 and v.lat >= shift - 0.14) or v.yield_age > 7.5 or v.max_right <= 0.45:
		return 0.0
	return clampf(v.base_speed * 0.40, 2.6, 4.6)


func _curb_is_clear(v: AIVehicle, lat: float) -> bool:
	## False when a parked car, pole, wall or person stands where the vehicle would pull over. AI traffic is handled by
	## the spacing rules instead. Skipped for culled/far AI to preserve 60-FPS Jolt physics budget.
	if v.far or v.lod == 2 or not is_inside_tree() or get_world_3d() == null:
		return true
	if _curb_box == null:
		_curb_box = BoxShape3D.new()
		_curb_query = PhysicsShapeQueryParameters3D.new()
		_curb_query.shape = _curb_box
		_curb_query.collision_mask = 2 | VEHICLE_LAYER | 16
	_curb_box.size = Vector3(v.half_wid * 2.0 + 0.25, 0.9, v.half_len * 2.0 + 6.0)
	var xf := v.body.transform
	_curb_query.transform = Transform3D(xf.basis, xf.origin + xf.basis * Vector3(lat - v.lat, 0.95, -3.0))
	_curb_query.exclude = [v.body.get_rid()]       # a hollow bus would fill all the results with its own walls & seats
	for hit in get_world_3d().direct_space_state.intersect_shape(_curb_query, 8):
		var col := hit["collider"] as Node
		if col != null and col != engine9_ref and col.get_parent() != self:
			return false
	return true


func push_traffic_clear_of(pos: Vector3, radius_m: float) -> int:
	## Moves every AI vehicle within `radius_m` of `pos` along its own lane to the nearest free spot outside it, clear of
	## all other traffic, wrecks & Engine 9. Crashed vehicles stay where they are, as does one with nowhere to go.
	## Returns the number moved. Cheap to call repeatedly: once the area is clear it only measures distances.
	var center := Vector2(pos.x, pos.z)
	var moved := 0
	for i in range(vehicles.size()):
		var v := vehicles[i]
		if v.crashed or v.path == null or not is_instance_valid(v.body) or _pos[i].distance_to(center) > radius_m + v.half_len:
			continue
		if v.rig != null and v == _player_bus:
			continue        # not out from under its rider
		var s := _nearest_free_s(i, center, radius_m + v.half_len + 2.0)
		if s < 0.0:
			continue
		v.s = s
		v.clear_maneuver()
		v.cur_speed = v.base_speed * 0.6
		v.target_spd = v.base_speed
		v.bus_dwell = 0.0
		v.stop_sign_dwell = 0.0
		v.signal_mode = 0
		_shut_bus_now(v)
		_place_vehicle(v, 0.0)
		_refresh_vehicle(i)
		moved += 1
	if moved > 0:
		for v in vehicles:
			v.near_expiry = -1
	return moved


func _nearest_free_s(i: int, center: Vector2, keep_out: float) -> float:
	var v := vehicles[i]
	for k in range(1, int(v.path.length / 8.0) + 1):
		for dir: float in [1.0, -1.0]:
			var s := v.path.wrap_s(v.s + dir * 4.0 * float(k))
			var p3 := v.path.pos_at(s)
			var p := Vector2(p3.x, p3.z)
			if p.distance_to(center) < keep_out or p.distance_to(_e9_xz) < v.half_len + 12.0:
				continue
			var free := true
			for j in range(vehicles.size()):
				if j != i and _pos[j].distance_to(p) < v.half_len + vehicles[j].half_len + 5.0:
					free = false
					break
			for w in wrecks:
				if free and is_instance_valid(w.body):
					var wp := w.body.transform.origin
					free = Vector2(wp.x, wp.z).distance_to(p) > v.half_len + w.half_len + 5.0
			if free:
				return s
	return -1.0


# --- Walk-in TriMet buses ---------------------------------------------------------------------------------------
#   The body is an AnimatableBody3D with a hollow hull. sync_to_physics stays OFF: it would hold the node one tick behind (every
#   spacing & NPC query reads body.transform) and it forbids move_and_collide(), which crashed vehicles slide with. Riders are
#   still carried: Jolt derives the velocity of a kinematic body from its moves, and CharacterBody3D adds its floor's velocity.

func _build_walk_in(v: AIVehicle, body: AnimatableBody3D, inst: Node3D, headsign: String) -> void:
	var rig := BusRig.new()
	v.rig = rig
	if _bus_boxes.is_empty():
		for b: Array in BUS_HULL:
			var shape := BoxShape3D.new()
			shape.size = Vector3(b[1] - b[0], b[3] - b[2], b[5] - b[4])
			_bus_boxes.append(shape)
	for i in range(BUS_HULL.size()):
		var b: Array = BUS_HULL[i]
		_add_shape(body, _bus_boxes[i], Transform3D(Basis.IDENTITY, Vector3(b[0] + b[1], b[2] + b[3], b[4] + b[5]) * 0.5))
	# The two steps up to the rear deck are one 25 degree slope along their nosings
	_add_shape(body, _slope_box(2.47, Vector2(0.50, BUS_FLOOR_Y), Vector2(1.10, BUS_DECK_Y)), _slope_xf(Vector2(0.50, BUS_FLOOR_Y), Vector2(1.10, BUS_DECK_Y), 0.0, 0.0))
	var lip_out := Vector2(-1.90, 0.0)          # seen along the bus: 0.6 m from the road or curb up to the sill
	var lip_in := Vector2(-1.27, BUS_FLOOR_Y)
	for z: float in BUS_DOOR_Z:
		var shut := BoxShape3D.new()
		shut.size = Vector3(0.07, 2.12, BUS_DOOR_HALF * 2.0 + 0.02)
		rig.shut_shapes.append(_add_shape(body, shut, Transform3D(Basis.IDENTITY, Vector3(1.26, 1.37, z))))
		rig.ramp_shapes.append(_add_shape(body, _slope_box(0.98, lip_out, lip_in), _slope_xf(lip_out, lip_in, -PI * 0.5, z)))
		for side: float in [-1.0, 1.0]:
			var leaf := BoxShape3D.new()
			leaf.size = Vector3(0.47, 2.04, 0.036)
			rig.leaf_shapes.append(_add_shape(body, leaf, Transform3D(Basis.IDENTITY, Vector3(1.01, 1.38, z + side * BUS_DOOR_HALF))))

	for nm: String in BUS_LEAVES:
		rig.leaves.append(inst.find_child(nm, true, false) as Node3D)
	v.wheel_nodes.clear()
	for nm: String in BUS_WHEELS:
		var w := inst.find_child(nm, true, false) as Node3D
		rig.wheels.append(w)
		if w != null:
			w.rotation_order = EULER_ORDER_YXZ
			v.wheel_nodes.append(w)
	v.wheel_radius = BUS_WHEEL_R
	rig.stop_sign = inst.find_child("StopRequested_LED", true, false) as Node3D
	var other := inst.find_child("FleetNo_3214" if vehicles.size() % 2 == 0 else "FleetNo_3909", true, false) as Node3D
	if other != null:
		other.visible = false
	# Every route is a row of the LED texture
	var row := 1 if headsign.begins_with("14") else (2 if headsign.begins_with("15") else 0)
	var sign_mesh := inst.find_child("TriMet_Overlay", true, false) as MeshInstance3D
	if row > 0 and sign_mesh != null:
		if not _led_mats.has(row):
			var mat := sign_mesh.mesh.surface_get_material(0).duplicate() as BaseMaterial3D
			mat.uv1_offset.y = 0.25 * float(row)
			_led_mats[row] = mat
		sign_mesh.set_surface_override_material(0, _led_mats[row])
	_pose_doors(v)


func _add_shape(body: Node3D, shape: Shape3D, xf: Transform3D) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.transform = xf
	body.add_child(cs)
	return cs


static func _slope_box(width: float, from: Vector2, to: Vector2) -> BoxShape3D:
	var b := BoxShape3D.new()
	b.size = Vector3(width, 0.10, from.distance_to(to))
	return b


static func _slope_xf(from: Vector2, to: Vector2, yaw: float, z: float) -> Transform3D:
	## A slope_box whose top face runs between two (distance, height) points along +Z, then turned by `yaw` and moved to `z`.
	var d := (to - from).normalized()
	var b := Basis(Vector3.RIGHT, -atan2(d.y, d.x))
	var mid := (from + to) * 0.5
	return Transform3D(Basis(Vector3.UP, yaw), Vector3(0.0, 0.0, z)) * Transform3D(b, Vector3(0.0, mid.y, mid.x) - b.y * 0.05)


func _trim_interior(inst: Node3D, v: AIVehicle) -> void:
	## Seats & rails are only drawn close by and never cast shadows; the LED signs & fleet numbers cast none either.
	for nm: String in ["TriMet_Interior", "TriMet_Overlay", "StopRequested_LED", "FleetNo_3909", "FleetNo_3214"]:
		var gi := inst.find_child(nm, true, false) as GeometryInstance3D
		if gi == null:
			continue
		gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		v.shadow_meshes.erase(gi)
		if nm == "TriMet_Interior" or nm == "StopRequested_LED":
			gi.visibility_range_end = BUS_INTERIOR_DIST


func _step_bus(v: AIVehicle, delta: float) -> void:
	## Doors, and the driver's patience with whoever is standing in them. Once per physics tick, before the bus moves.
	var rig := v.rig
	rig.prev_xf = v.body.transform
	var stopped := v.cur_speed < 0.15
	var near := false
	var in_door := false
	var who := _find_player()
	if who != null:
		var at := v.body.transform.affine_inverse() * who.global_position
		near = absf(at.x) < 1.295 + BUS_DOOR_REACH and absf(at.z) < v.half_len + BUS_DOOR_REACH and at.y > -1.0 and at.y < 2.7
		if near:
			if _inside_bus_local(at):
				_player_bus = v
			elif _player_bus == v:
				_player_bus = null
			in_door = _bus_door_at(at) >= 0
			if v.bus_dwell > 0.0 and stopped:
				if in_door:
					v.bus_dwell = maxf(v.bus_dwell, BUS_HOLD_S)
				elif not rig.waited and at.x > 1.295 and _bus_door_dist(at) < BUS_DOOR_REACH:
					rig.waited = true             # once per stop, or a bystander would keep it there for good
					v.bus_dwell = maxf(v.bus_dwell, BUS_HOLD_S)
	if not near and _player_bus == v:
		_player_bus = null

	# A wreck opens its doors by itself: nobody gets trapped aboard.
	var want := stopped and (v.bus_dwell > 0.05 or v.crashed)
	if not want and in_door and rig.open > 0.0 and stopped:
		v.bus_dwell = maxf(v.bus_dwell, 2.0)      # the sensitive edge felt somebody
		want = true
	if want and rig.open == 0.0:
		rig.waited = false
		rig.stop_requested = false
		rig.stop_sign_lit = false
		if near and who.get("audio_mgr") != null and who.get("audio_mgr").has_method("play_trimet_air_brake"):
			who.get("audio_mgr").play_trimet_air_brake()
	rig.open = move_toward(rig.open, 1.0 if want else 0.0, delta / BUS_DOOR_TIME)
	if rig.open == 0.0 and v.bus_dwell <= 0.0:
		rig.unscheduled = rig.unscheduled and v.bus_cooldown > 0.0
	_pose_doors(v)


func _pose_doors(v: AIVehicle) -> void:
	var rig := v.rig
	if rig.stop_sign != null:
		rig.stop_sign.visible = rig.stop_requested or rig.stop_sign_lit
	if rig.pose == rig.open:
		return
	rig.pose = rig.open
	var a := smoothstep(0.0, 1.0, rig.open) * PI * 0.5
	for i in range(rig.leaves.size()):
		rig.leaves[i].rotation.y = -a if i % 2 == 0 else a
	for cs in rig.shut_shapes:
		cs.disabled = rig.open > 0.0
	for cs in rig.leaf_shapes:
		cs.disabled = rig.open < 1.0
	for cs in rig.ramp_shapes:
		cs.disabled = rig.open < 0.35


func _shut_bus_now(v: AIVehicle) -> void:
	## For a bus that is about to be put somewhere else.
	if v.rig == null:
		return
	v.rig.open = 0.0
	v.rig.stop_requested = false
	v.rig.stop_sign_lit = false
	v.rig.unscheduled = false
	_pose_doors(v)


func _open_bus(v: AIVehicle, hold: float) -> void:
	if v.bus_dwell <= 0.0:
		v.rig.unscheduled = true
	v.bus_dwell = maxf(v.bus_dwell, hold)
	v.rig.stop_requested = false
	v.rig.stop_sign_lit = false


func _roll_wheels(v: AIVehicle, dist: float) -> void:
	_update_vehicle_wheels(v, dist, 1.0 / 60.0)


# --- V15K Multi-Part Real Portland Fleet & Unified 4-Wheel Spin/Steer -----------------------------------------------

func _build_v15k(v: AIVehicle, inst: Node3D, path: String) -> void:
	## Cache the 19 museum-grade sculpted parts, stow the SRS airbags, clone Car_Paint per instance and tint it with an
	## authentic Portland palette from V15K_PAINTS. Called once per traffic car during _build_body.
	v.v15k = true
	v.prev_yaw = 0.0
	for nm: String in V15K_PARTS:
		var node := inst.find_child(nm, true, false) as Node3D
		if node != null:
			v.v15k_parts[nm] = node
	_bind_wheel_nodes(v, inst)
	for nm: String in V15K_AIRBAGS:
		var ab := v.v15k_parts.get(nm) as Node3D
		if ab != null:
			ab.visible = false
			if not v.airbag_nodes.has(ab):
				v.airbag_nodes.append(ab)
	_hide_airbag_nodes(inst, v.airbag_nodes)
	_apply_v15k_paint(v, inst, path)


static func _hide_airbag_nodes(node: Node, out: Array[Node3D]) -> void:
	if node is Node3D and String(node.name).begins_with("Airbag_"):
		var n3 := node as Node3D
		n3.visible = false
		if not out.has(n3):
			out.append(n3)
	for c in node.get_children():
		_hide_airbag_nodes(c, out)


static func _collect_non_airbag_z_bounds(node: Node, parent_xf: Transform3D) -> Vector2:
	if String(node.name).begins_with("Airbag_"):
		return Vector2(INF, -INF)
	var xf := parent_xf
	if node is Node3D:
		xf = parent_xf * (node as Node3D).transform
	var z0 := INF
	var z1 := -INF
	if node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
		var b := xf * (node as MeshInstance3D).mesh.get_aabb()
		z0 = minf(z0, b.position.z)
		z1 = maxf(z1, b.end.z)
	for c in node.get_children():
		var cb := _collect_non_airbag_z_bounds(c, xf)
		z0 = minf(z0, cb.x)
		z1 = maxf(z1, cb.y)
	return Vector2(z0, z1)


func _bind_wheel_nodes(v: AIVehicle, inst: Node3D) -> void:
	## Hands the GLB's own Wheel_FL/FR/RL/RR nodes to _update_vehicle_wheels(), which wants them in that order.
	v.wheel_nodes.clear()
	for nm: String in V15K_WHEELS:
		var w := inst.find_child(nm, true, false) as Node3D
		if w != null:
			w.rotation_order = EULER_ORDER_YXZ
			v.wheel_nodes.append(w)
	if not v.wheel_nodes.is_empty():
		v.wheel_radius = maxf(_v15k_wheel_radius(v.wheel_nodes[0]), 0.18)


static func _v15k_wheel_radius(wheel: Node3D) -> float:
	## Largest half-height/half-depth across the wheel node itself and its descendant meshes; used for exact roll angular velocity.
	var r := _wheel_mesh_radius_recursive(wheel)
	return r if r > 0.0 else 0.34


static func _wheel_mesh_radius_recursive(n: Node) -> float:
	var r := 0.0
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		var ab := (n as MeshInstance3D).mesh.get_aabb()
		r = maxf(r, ab.size.y * 0.5)
		r = maxf(r, ab.size.z * 0.5)
	for c in n.get_children():
		r = maxf(r, _wheel_mesh_radius_recursive(c))
	return r


func _apply_v15k_paint(v: AIVehicle, inst: Node3D, path: String) -> void:
	## Duplicate the Car_Paint material onto THIS instance only, then tint to the picked V15K palette colour.
	var palette: Array = V15K_PAINTS.get(path, [])
	if palette.is_empty():
		return
	# Counted per model: models repeat with a fixed stride through the fleet, so picking by fleet size would repeat colours too.
	var n := int(_paint_count.get(path, 0))
	_paint_count[path] = n + 1
	var finish: Array = NightCityLifeController.PAINT_PALETTE[palette[n % palette.size()]]
	var col: Color = finish[0]
	v.base_paint_color = col
	v.car_paint_mat = null
	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(inst, meshes)
	for mi in meshes:
		if mi.mesh == null:
			continue
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(s)
			if mat is StandardMaterial3D:
				var rname := (mat as StandardMaterial3D).resource_name
				if rname == "Car_Paint" or rname.begins_with("Car_Paint."):
					if v.car_paint_mat == null:
						v.car_paint_mat = mat.duplicate() as StandardMaterial3D
						v.car_paint_mat.albedo_color = col
						v.car_paint_mat.metallic_texture = null      # a flat swatch that would scale the finish down
						v.car_paint_mat.roughness_texture = null
						v.car_paint_mat.metallic = finish[1]
						v.car_paint_mat.roughness = finish[2]
						v.car_paint_mat.clearcoat_enabled = true
						v.car_paint_mat.clearcoat = 1.0
						v.car_paint_mat.clearcoat_roughness = 0.05
					mi.set_surface_override_material(s, v.car_paint_mat)


func _spin_v15k_wheels(v: AIVehicle, dist: float, delta: float) -> void:
	_update_vehicle_wheels(v, dist, delta)


func _update_vehicle_wheels(v: AIVehicle, dist: float, delta: float) -> void:
	## Unified 4-wheel spin + Ackermann front-wheel steering for ALL moving vehicles (V15K cars, Sprinter, F-150,
	## TriMet walk-in buses & legacy v10 fallback models). Uses EULER_ORDER_YXZ so Y-steer + X-roll never gimbal-locks.
	if v.wheel_nodes.size() < 4:
		return
	var radius := maxf(v.wheel_radius, 0.15)
	# Forward is -Z in vehicle local space: top of tire (+Y) moves toward -Z -> negative rotation around +X.
	if absf(dist) > 0.00001:
		v.wheel_spin = wrapf(v.wheel_spin - dist / radius, -TAU, TAU)
	var target_steer := 0.0
	if v.path != null and v.path.length > 0.1:
		var look_ds := clampf(v.half_len * 1.4, 2.5, 6.0)
		var d_now := v.path.dir_at(v.s)
		var d_ahead := v.path.dir_at(v.s + look_ds)
		# In XZ (x, z), turning left (-Z -> -X) gives negative angle_to, which maps to +Y steer rotation.
		var curve_yaw := -d_now.angle_to(d_ahead)
		var wb := maxf(v.half_len * 1.24, 2.2)
		var curve_steer := atan(wb * (curve_yaw / look_ds))
		# +lat_vel shifts right (+X), requiring negative Y steer rotation.
		var lat_steer := -atan2(v.lat_vel, maxf(v.cur_speed, 2.2)) * 0.85 if absf(v.lat_vel) > 0.01 else 0.0
		target_steer = clampf(curve_steer + lat_steer, -WHEEL_STEER_MAX, WHEEL_STEER_MAX)
		if v.cur_speed < 0.08:
			target_steer *= 0.35
	else:
		var cur_yaw := v.body.transform.basis.get_euler().y
		var dy := wrapf(cur_yaw - v.prev_yaw, -PI, PI)
		var yaw_rate := dy / maxf(delta, 0.0001)
		target_steer = clampf(yaw_rate * V15K_STEER_GAIN, -WHEEL_STEER_MAX, WHEEL_STEER_MAX)
	v.prev_yaw = v.body.transform.basis.get_euler().y
	if absf(dist) <= 0.00001 and absf(v.steer_cur - target_steer) < 0.001:
		return        # standing still with the wheels where they belong
	v.steer_cur = lerpf(v.steer_cur, target_steer, clampf(delta * 8.0, 0.0, 1.0))
	for k in range(4):
		var w := v.wheel_nodes[k]
		if w == null or not is_instance_valid(w) or not w.visible:
			continue
		w.rotation_order = EULER_ORDER_YXZ
		w.rotation = Vector3(v.wheel_spin, v.steer_cur if k < 2 else 0.0, 0.0)


static func _extract_legacy_wheels(hull: MeshInstance3D) -> Dictionary:
	## Split baked TireRubber & WheelAlloy surfaces from a single-mesh legacy v10 GLB into 4 real rotatable wheel meshes
	## (Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR) centered on their axle hubs, leaving body & pushbar rubber intact.
	if hull == null or hull.mesh == null:
		return {}
	var src := hull.mesh
	var n_surf := src.get_surface_count()
	var alloy_surfs: Array[int] = []
	var tire_surfs: Array[int] = []
	for s in range(n_surf):
		var mat := src.surface_get_material(s)
		if mat == null:
			continue
		var nm := mat.resource_name.to_lower()
		if "wheel" in nm and "alloy" in nm:
			alloy_surfs.append(s)
		elif "tire" in nm:
			tire_surfs.append(s)
	if alloy_surfs.is_empty():
		return {}
	# Pass 1: find 4 rim hub centers from WheelAlloy quadrants (0=FL, 1=FR, 2=RL, 3=RR).
	var q_min: Array[Vector3] = [Vector3(INF, INF, INF), Vector3(INF, INF, INF), Vector3(INF, INF, INF), Vector3(INF, INF, INF)]
	var q_max: Array[Vector3] = [Vector3(-INF, -INF, -INF), Vector3(-INF, -INF, -INF), Vector3(-INF, -INF, -INF), Vector3(-INF, -INF, -INF)]
	var q_cnt: Array[int] = [0, 0, 0, 0]
	for s in alloy_surfs:
		var arr := src.surface_get_arrays(s)
		if arr.is_empty() or arr[Mesh.ARRAY_VERTEX] == null:
			continue
		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		for p in verts:
			var q := (0 if p.z < 0.0 else 2) + (0 if p.x < 0.0 else 1)
			q_min[q] = q_min[q].min(p)
			q_max[q] = q_max[q].max(p)
			q_cnt[q] += 1
	for q in range(4):
		if q_cnt[q] == 0:
			return {}
	var rim_hubs: Array[Vector3] = []
	for q in range(4):
		rim_hubs.append((q_min[q] + q_max[q]) * 0.5)
	# Pass 2: partition triangles into body vs 4 wheel quadrants.
	var body_mesh := ArrayMesh.new()
	var w_min: Array[Vector3] = [Vector3(INF, INF, INF), Vector3(INF, INF, INF), Vector3(INF, INF, INF), Vector3(INF, INF, INF)]
	var w_max: Array[Vector3] = [Vector3(-INF, -INF, -INF), Vector3(-INF, -INF, -INF), Vector3(-INF, -INF, -INF), Vector3(-INF, -INF, -INF)]
	# wheel_buckets[q] -> Array of {mat, verts, norms, uvs}
	var wheel_buckets: Array = [[], [], [], []]
	for s in range(n_surf):
		var arr := src.surface_get_arrays(s)
		if arr.is_empty() or arr[Mesh.ARRAY_VERTEX] == null:
			continue
		var mat := src.surface_get_material(s)
		var is_alloy := alloy_surfs.has(s)
		var is_tire := tire_surfs.has(s)
		if not is_alloy and not is_tire:
			body_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			body_mesh.surface_set_material(body_mesh.get_surface_count() - 1, mat)
			continue
		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var norms: PackedVector3Array = arr[Mesh.ARRAY_NORMAL] if arr[Mesh.ARRAY_NORMAL] != null else PackedVector3Array()
		var uvs: PackedVector2Array = arr[Mesh.ARRAY_TEX_UV] if arr[Mesh.ARRAY_TEX_UV] != null else PackedVector2Array()
		var idx_arr: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array()
		var n_idx := idx_arr.size() if not idx_arr.is_empty() else verts.size()
		var q_verts: Array[PackedVector3Array] = [PackedVector3Array(), PackedVector3Array(), PackedVector3Array(), PackedVector3Array()]
		var q_norms: Array[PackedVector3Array] = [PackedVector3Array(), PackedVector3Array(), PackedVector3Array(), PackedVector3Array()]
		var q_uvs: Array[PackedVector2Array] = [PackedVector2Array(), PackedVector2Array(), PackedVector2Array(), PackedVector2Array()]
		var rem_v := PackedVector3Array()
		var rem_n := PackedVector3Array()
		var rem_uv := PackedVector2Array()
		var has_n := norms.size() == verts.size()
		var has_uv := uvs.size() == verts.size()
		var k := 0
		while k + 2 < n_idx:
			var i0 := idx_arr[k] if not idx_arr.is_empty() else k
			var i1 := idx_arr[k + 1] if not idx_arr.is_empty() else k + 1
			var i2 := idx_arr[k + 2] if not idx_arr.is_empty() else k + 2
			k += 3
			var p0 := verts[i0]
			var p1 := verts[i1]
			var p2 := verts[i2]
			var cent := (p0 + p1 + p2) * (1.0 / 3.0)
			var best_q := 0
			var best_d := INF
			for q in range(4):
				var d := Vector2(cent.y - rim_hubs[q].y, cent.z - rim_hubs[q].z).length()
				if (cent.x < 0.0) == (q % 2 == 0) and d < best_d:
					best_d = d
					best_q = q
			var belongs := is_alloy or (best_d <= rim_hubs[best_q].y + 0.14 and absf(cent.x - rim_hubs[best_q].x) <= 0.44)
			if belongs:
				for vi: int in [i0, i1, i2]:
					var vp := verts[vi]
					q_verts[best_q].append(vp)
					w_min[best_q] = w_min[best_q].min(vp)
					w_max[best_q] = w_max[best_q].max(vp)
					if has_n:
						q_norms[best_q].append(norms[vi])
					if has_uv:
						q_uvs[best_q].append(uvs[vi])
			else:
				for vi: int in [i0, i1, i2]:
					rem_v.append(verts[vi])
					if has_n:
						rem_n.append(norms[vi])
					if has_uv:
						rem_uv.append(uvs[vi])
		for q in range(4):
			if not q_verts[q].is_empty():
				(wheel_buckets[q] as Array).append({"mat": mat, "verts": q_verts[q], "norms": q_norms[q], "uvs": q_uvs[q]})
		if not rem_v.is_empty():
			var r_arr := []
			r_arr.resize(Mesh.ARRAY_MAX)
			r_arr[Mesh.ARRAY_VERTEX] = rem_v
			if not rem_n.is_empty():
				r_arr[Mesh.ARRAY_NORMAL] = rem_n
			if not rem_uv.is_empty():
				r_arr[Mesh.ARRAY_TEX_UV] = rem_uv
			body_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, r_arr)
			body_mesh.surface_set_material(body_mesh.get_surface_count() - 1, mat)
	var hubs: Array[Vector3] = []
	var wheel_meshes: Array[ArrayMesh] = []
	var radius := 0.34
	for q in range(4):
		if (wheel_buckets[q] as Array).is_empty():
			return {}
		var hub := (w_min[q] + w_max[q]) * 0.5
		hubs.append(hub)
		if q == 0:
			radius = maxf((w_max[q].y - w_min[q].y) * 0.5, (w_max[q].z - w_min[q].z) * 0.5)
		var wm := ArrayMesh.new()
		for b: Dictionary in wheel_buckets[q]:
			var sv: PackedVector3Array = b["verts"]
			var shifted := PackedVector3Array()
			shifted.resize(sv.size())
			for vi in range(sv.size()):
				shifted[vi] = sv[vi] - hub
			var s_arr := []
			s_arr.resize(Mesh.ARRAY_MAX)
			s_arr[Mesh.ARRAY_VERTEX] = shifted
			var sn: PackedVector3Array = b["norms"]
			if not sn.is_empty():
				s_arr[Mesh.ARRAY_NORMAL] = sn
			var suv: PackedVector2Array = b["uvs"]
			if not suv.is_empty():
				s_arr[Mesh.ARRAY_TEX_UV] = suv
			wm.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, s_arr)
			wm.surface_set_material(wm.get_surface_count() - 1, b["mat"] as Material)
		wheel_meshes.append(wm)
	return {"body_mesh": body_mesh, "wheel_meshes": wheel_meshes, "hubs": hubs, "radius": maxf(radius, 0.18), "hull_name": hull.name}


func _attach_legacy_wheels(v: AIVehicle, inst: Node3D, lw: Dictionary) -> void:
	var hull := inst.find_child(str(lw["hull_name"]), true, false) as MeshInstance3D
	if hull == null:
		var meshes: Array[MeshInstance3D] = []
		_collect_meshes(inst, meshes)
		if not meshes.is_empty():
			hull = meshes[0]
	if hull == null:
		return
	hull.mesh = lw["body_mesh"] as ArrayMesh
	var wheel_meshes: Array = lw["wheel_meshes"]
	var hubs: Array = lw["hubs"]
	var wheel_parent := hull.get_parent() if hull.get_parent() != null else inst
	v.wheel_nodes.clear()
	for q in range(4):
		var wm := MeshInstance3D.new()
		wm.name = V15K_WHEELS[q]
		wm.mesh = wheel_meshes[q] as ArrayMesh
		wm.position = hull.position + (hubs[q] as Vector3)
		wm.rotation_order = EULER_ORDER_YXZ
		wheel_parent.add_child(wm)
		v.wheel_nodes.append(wm)
	var sc_y := maxf(absf(inst.scale.y), 0.1)
	v.wheel_radius = maxf(float(lw["radius"]) * sc_y, 0.18)


func _turn_rider() -> void:
	## The floor carries the rider's feet; this turns their view with the bus through bends.
	if _player_bus == null or _player == null or not is_instance_valid(_player) or _player_bus.crashed or not "look_yaw" in _player:
		return
	var was := _player_bus.rig.prev_xf.basis.z
	var now := _player_bus.body.transform.basis.z
	var turn := wrapf(atan2(now.x, now.z) - atan2(was.x, was.z), -PI, PI)
	if absf(turn) < 0.2:
		_player.set("look_yaw", float(_player.get("look_yaw")) + turn)


static func _inside_bus_local(at: Vector3) -> bool:
	return absf(at.x) < 1.26 and at.z > -5.85 and at.z < 5.75 and at.y > BUS_FLOOR_Y - 0.15 and at.y < 2.6


static func _bus_door_at(at: Vector3) -> int:
	## Doorway (0 = front, 1 = rear) whose leaves or boarding lip `at` is standing in, or -1.
	if at.x > 0.45 and at.x < 2.05 and at.y > -0.6 and at.y < 2.2:
		for k in range(BUS_DOOR_Z.size()):
			if absf(at.z - float(BUS_DOOR_Z[k])) < BUS_DOOR_HALF + 0.25:
				return k
	return -1


static func _bus_door_dist(at: Vector3) -> float:
	var best := INF
	for z: float in BUS_DOOR_Z:
		best = minf(best, Vector2(at.x - 1.295, at.z - z).length())
	return best


func _find_player() -> Node3D:
	## The firefighter on foot, or null while they drive the rig or fly.
	if _player == null or not is_instance_valid(_player):
		_player = null
		if not is_inside_tree() or _tick % 30 != 1:
			return null
		_player = get_tree().get_first_node_in_group(&"touch_player") as Node3D
		if _player == null:
			return null
		if _player.has_signal(&"interact_requested") and not _player.is_connected(&"interact_requested", _on_player_interact):
			_player.connect(&"interact_requested", _on_player_interact)
	if not _player.is_inside_tree() or _player.get("is_active") == false or _player.get("is_god_mode") == true:
		return null
	return _player


func _on_player_interact(pos: Vector3, _aim_origin: Vector3, _aim_dir: Vector3) -> void:
	if _player == null or _player.get("interact_consumed") == true:
		return           # a rig compartment, hose or patient at arm's reach took the press
	if bool(toggle_nearest_bus_doors(pos)["consumed"]):
		_player.set("interact_consumed", true)


func _bus_for(pos: Vector3) -> AIVehicle:
	## The walk-in bus around `pos`, else the one with the nearest door within BUS_DOOR_REACH that is standing or crawling.
	var best: AIVehicle = null
	var best_d := BUS_DOOR_REACH
	for v in vehicles:
		if v.rig == null or not is_instance_valid(v.body):
			continue
		var at := v.body.transform.affine_inverse() * pos
		if _inside_bus_local(at):
			return v
		if absf(at.y) > 1.5 or v.cur_speed > BUS_HAIL_SPEED or at.x < 0.0:
			continue
		var d := _bus_door_dist(at)
		if d < best_d:
			best_d = d
			best = v
	return best


func toggle_nearest_bus_doors(pos: Vector3) -> Dictionary:
	## [E] at a bus. Standing: opens or shuts the doors. Rolling: asks the driver to pull over and open them.
	## Returns {consumed, open, msg}; `open` is what the doors are about to be.
	var v := _bus_for(pos)
	if v == null:
		return {"consumed": false, "open": false, "msg": ""}
	if v.crashed:
		return {"consumed": true, "open": true, "msg": "TriMet emergency door release"}
	if v.cur_speed >= 0.15:
		v.rig.stop_requested = true
		return {"consumed": true, "open": false, "msg": "Stop requested"}
	if v.bus_dwell > 0.05:
		if _bus_door_at(v.body.transform.affine_inverse() * pos) >= 0:
			return {"consumed": true, "open": true, "msg": "Step clear of the doors"}
		v.bus_dwell = 0.05        # runs out on the driver's next look, which also starts the merge
		return {"consumed": true, "open": false, "msg": "TriMet doors closing"}
	_open_bus(v, BUS_HOLD_S)
	return {"consumed": true, "open": true, "msg": "TriMet doors opening"}


func get_bus_prompt(pos: Vector3) -> Dictionary:
	var v := _bus_for(pos)
	if v == null or v.crashed:
		return {"found": false, "prompt": ""}
	if v.cur_speed >= 0.15:
		if v.rig.stop_requested:
			return {"found": true, "prompt": "STOP REQUESTED"}
		return {"found": true, "prompt": "[E] PULL STOP CORD" if v == get_bus_at(pos) else "[E] HAIL TRIMET BUS"}
	return {"found": true, "prompt": "[E] CLOSE BUS DOORS" if v.bus_dwell > 0.05 else "[E] OPEN BUS DOORS"}


func _refresh_bus_prompt() -> void:
	var who := _find_player()
	_bus_prompt = str(get_bus_prompt(who.global_position)["prompt"]) if who != null else ""


func _glide_ridden_bus() -> void:
	## PlayerController draws the firefighter between two physics ticks. At 9 m/s a cabin drawn on the tick would shudder 15 cm
	## around its rider, so the ridden bus is drawn the same way.
	if _glide_bus != null and _glide_bus != _player_bus:
		_settle_visuals(_glide_bus)
	_glide_bus = _player_bus
	if _glide_bus == null or _glide_bus.crashed or not is_instance_valid(_glide_bus.body):
		return
	var now := _glide_bus.body.transform
	var then := _glide_bus.rig.prev_xf
	if then.origin.distance_squared_to(now.origin) > 1.0:
		then = now          # put somewhere else
	var off := now.affine_inverse() * then.interpolate_with(now, Engine.get_physics_interpolation_fraction())
	for n in _glide_bus.rig.visuals:
		n.transform = off


func _settle_visuals(v: AIVehicle) -> void:
	for n in v.rig.visuals:
		if is_instance_valid(n):
			n.transform = Transform3D.IDENTITY


func _process(_delta: float) -> void:
	_glide_ridden_bus()
	var focus := _resolve_stream_focus()
	if focus.is_finite() and focus.distance_squared_to(_lod_focus) > LOD_JUMP_M * LOD_JUMP_M and not vehicles.is_empty():
		_update_vehicle_lod()
	if _bus_prompt != "" and _find_player() != null and str(_player.get("context_prompt")) == "":
		_player.set("context_prompt", _bus_prompt)


func get_bus_at(pos: Vector3) -> AIVehicle:
	## The walk-in bus whose cabin contains `pos` (feet), or null.
	for v in vehicles:
		if v.rig != null and is_instance_valid(v.body) and _inside_bus_local(v.body.transform.affine_inverse() * pos):
			return v
	return null


func is_pos_inside_bus(pos: Vector3) -> bool:
	return get_bus_at(pos) != null


func get_bus_carry_delta(pos: Vector3) -> Vector3:
	## How far the bus under `pos` moved that spot in the last physics tick. For things that are not physics bodies: a
	## CharacterBody3D standing on the floor is carried already, and adding this would move it twice.
	var v := get_bus_at(pos)
	if v == null:
		return Vector3.ZERO
	return v.body.transform * (v.rig.prev_xf.affine_inverse() * pos) - pos


# --- Dynamic Road Obstacles (fallen trees, sheared hydrant geysers, scene hazards) ------------------------------

func register_road_obstacle(id: String, pos: Vector3, radius: float = 3.2) -> void:
	## Register a dynamic road hazard (e.g., fallen tree trunk or sheared hydrant geyser) that halts AI traffic.
	_road_obstacles[id] = Vector3(pos.x, pos.z, maxf(radius, 0.5))
	_rebuild_road_obstacle_cache()


func clear_road_obstacle(id: String) -> void:
	## Remove a cleared road hazard (e.g., bucked tree or shut-off hydrant) so queued AI traffic resumes.
	if _road_obstacles.erase(id):
		_rebuild_road_obstacle_cache()


func clear_all_road_obstacles() -> void:
	_road_obstacles.clear()
	_obstacle_xz_r.clear()
	_obs_min_x = INF
	_obs_max_x = -INF
	_obs_min_z = INF
	_obs_max_z = -INF


func _rebuild_road_obstacle_cache() -> void:
	_obstacle_xz_r.resize(_road_obstacles.size())
	_obs_min_x = INF
	_obs_max_x = -INF
	_obs_min_z = INF
	_obs_max_z = -INF
	var k := 0
	for entry in _road_obstacles.values():
		var obs := entry as Vector3
		_obstacle_xz_r[k] = obs
		var pad := OBSTACLE_SENSE_DIST + obs.z + 8.0
		_obs_min_x = minf(_obs_min_x, obs.x - pad)
		_obs_max_x = maxf(_obs_max_x, obs.x + pad)
		_obs_min_z = minf(_obs_min_z, obs.y - pad)
		_obs_max_z = maxf(_obs_max_z, obs.y + pad)
		k += 1


func _avoid_road_obstacles(v: AIVehicle, p: Vector2, f: Vector2, r: Vector2) -> float:
	## Brake smoothly to a complete stop >= 4 m short of any registered road obstacle; crawl past adjacent-lane hazards.
	var limit := INF
	for obs: Vector3 in _obstacle_xz_r:
		var ox := obs.x - p.x
		var oz := obs.y - p.y
		var rad := obs.z
		var max_d := OBSTACLE_SENSE_DIST + rad + v.half_len
		if ox * ox + oz * oz > max_d * max_d:
			continue
		var along := ox * f.x + oz * f.y
		if along <= 0.0:
			continue
		var gap := along - v.half_len - rad
		if gap < -rad:
			continue
		var clear := absf(ox * r.x + oz * r.y) - v.half_wid - rad
		if clear < 0.35:
			limit = minf(limit, _speed_for_gap(gap - (OBSTACLE_STOP_MARGIN - STANDSTILL_GAP), 0.0))
		elif clear < 2.8 and gap < 18.0:
			limit = minf(limit, 4.5)
	return limit


# --- Crashes (driven by VehicleCrashPhysics) --------------------------------------------------------------------

func _avoid_wrecks(v: AIVehicle, p: Vector2, f: Vector2, r: Vector2, limit_in: float) -> float:
	## Stop short of anything wrecked in our lane and roll past wrecks beside it at a crawl.
	var limit := limit_in
	for o in wrecks:
		if o == v or not is_instance_valid(o.body):
			continue
		var t := o.body.transform
		var rel := Vector2(t.origin.x, t.origin.z) - p
		if rel.length_squared() > 48.0 * 48.0:
			continue
		var hd := f.dot(Vector2(-t.basis.z.x, -t.basis.z.z).normalized())
		var sn := sqrt(maxf(0.0, 1.0 - hd * hd))
		var ext_lat := o.half_len * sn + o.half_wid * absf(hd)
		var ext_fwd := o.half_len * absf(hd) + o.half_wid * sn
		var along := rel.dot(f)
		var gap := along - v.half_len - ext_fwd
		if along <= 0.0 or gap < -1.5:
			continue
		var clear := absf(rel.dot(r)) - v.half_wid - ext_lat
		if clear < 0.3:
			limit = minf(limit, _speed_for_gap(gap - 1.5, 0.0))
		elif clear < 3.0 and gap < 16.0:
			limit = minf(limit, 4.5)
	return limit


func find_vehicle(body: Object) -> AIVehicle:
	## The AI vehicle or scene wreck that owns a physics body, or null.
	for v in vehicles:
		if v.body == body:
			return v
	for v in wrecks:
		if v.body == body:
			return v
	return null


func mark_crashed(v: AIVehicle) -> void:
	v.crashed = true
	v.body.visible = true
	v.lod = mini(v.lod, 1)
	if v.rig != null:
		_settle_visuals(v)       # the crumple solver measures the parts where they stand
	v.yield_t = 0.0
	v.braking = false
	v.bus_dwell = 0.0
	v.signal_mode = 3
	if not wrecks.has(v):
		wrecks.append(v)


func recover_vehicle(v: AIVehicle, avoid: Vector3 = Vector3.INF) -> void:
	## Put a repaired (or cleared-away) vehicle back on its route, in a free slot as far as possible from `avoid`.
	wrecks.erase(v)
	v.crashed = false
	var best_s := v.s
	var best_score := -INF
	for k in range(48):
		var s := v.path.wrap_s(v.s + v.path.length * float(k) / 48.0)
		var p := v.path.pos_at(s)
		var near := INF
		for list: Array[AIVehicle] in [vehicles, wrecks]:
			for o in list:
				if o != v:
					near = minf(near, o.body.transform.origin.distance_to(p))
		if engine9_ref != null:
			near = minf(near, engine9_ref.position.distance_to(p))
		var score := minf(near, MIN_SPAWN_GAP) * 100.0
		if avoid.is_finite():
			score += minf(avoid.distance_to(p), CULL_DIST)
		if score > best_score:
			best_score = score
			best_s = s
	v.s = best_s
	v.clear_maneuver()
	v.turn_state = -1
	v.cur_speed = v.base_speed * 0.5
	v.target_spd = v.base_speed
	v.signal_mode = 0
	v.jam_time = 0.0
	v.ghost_time = 0.0
	v.stop_sign_dwell = 0.0
	v.tail_state = -1
	v.head_state = -1
	v.horn_cooldown = 0.0
	v.screech_cooldown = 0.0
	v.impact_cooldown = 0.0
	v.steer_cur = 0.0
	_clear_vehicle_fire_state(v)
	_shut_bus_now(v)
	_place_vehicle(v, 0.0)
	v.prev_yaw = v.body.transform.basis.get_euler().y
	_refresh_kinematics()


func create_wreck(model_paths: Array) -> AIVehicle:
	## A vehicle with no route, for scripted MVC scenes, using the first loaded model in model_paths.
	var spec: Array = []
	for path: String in model_paths:
		for s: Array in V15K_CAR_MODELS + CAR_MODELS + [PPB_MODEL_V10, _bus_spec]:
			if spec.is_empty() and s[0] == path and _models.has(path):
				spec = s
	if spec.is_empty():
		for s: Array in V15K_CAR_MODELS + CAR_MODELS + [PPB_MODEL_V10]:
			if spec.is_empty() and _models.has(s[0]):
				spec = s
	if spec.is_empty():
		return null
	var v := AIVehicle.new()
	_build_body(v, spec, "", "Wreck_%d" % (Time.get_ticks_usec() % 100000000))
	add_child(v.body)
	return v


func road_points_near(center: Vector3, radius: float) -> PackedVector3Array:
	## Lane points within `radius`. Their Y is the rendered road surface + 1 cm (see LanePath.drape).
	var out := PackedVector3Array()
	var seen: Dictionary = {}
	var paths: Array[LanePath] = []
	for info: Dictionary in _car_lanes:
		var lp: LanePath = info["path"]
		if lp != null and not seen.has(lp):
			seen[lp] = true
			paths.append(lp)
	for v in vehicles:
		if v.path != null and not seen.has(v.path):
			seen[v.path] = true
			paths.append(v.path)
	for lp in paths:
		var pts := lp.pts
		for i in range(0, pts.size(), 8):
			if Vector2(pts[i].x - center.x, pts[i].z - center.z).length() > radius + 24.0:
				continue
			for k in range(i, mini(i + 8, pts.size())):
				if Vector2(pts[k].x - center.x, pts[k].z - center.z).length() <= radius:
					out.append(pts[k])
	return out


# --- V16 Phase 1D: Player Reactivity, Emergency ABS Braking, Horns, Tire Screech & Pedestrian Impacts ----------

func _get_on_foot_player() -> Node3D:
	## Active firefighter on foot: excludes Engine 9 driving, god-mode flight & riding inside a TriMet bus.
	if engine9_ref != null and is_instance_valid(engine9_ref) and engine9_ref.is_driven:
		return null
	if _player_bus != null:
		return null
	return _find_player()


func _step_player_reactivity(v: AIVehicle, _i: int, who: Node3D, delta: float) -> void:
	## Forward lane-swept player sensor (Stage 1: horn, ABS braking, tire screech, +0.8 s patience wait)
	## and real physical pedestrian impact detector (Stage 2: OBB vs capsule at >= 2.2 m/s, 4.5 s hazard stop).
	v.player_speed_limit = INF
	v.player_hold_stop = false
	v.emergency_brake = v.hazard_stop_timer > 0.0
	if v.hazard_stop_timer > 0.0:
		v.player_hold_stop = true
		v.signal_mode = 3
		if who != null and is_instance_valid(who):
			var lp_hz := v.body.transform.affine_inverse() * who.global_position
			var ah_hz := -lp_hz.z - v.half_len
			if ah_hz >= -0.35 and ah_hz <= 10.0 and absf(lp_hz.x) <= v.half_wid + PLAYER_LATERAL_PAD:
				v.player_wait_timer = PLAYER_WAIT_PATIENCE_S
		return
	if who == null or not is_instance_valid(who):
		if v.player_wait_timer > 0.0:
			v.player_wait_timer = maxf(0.0, v.player_wait_timer - delta)
			if v.player_wait_timer > 0.0:
				v.player_hold_stop = true
		return
	var p_pos := who.global_position
	var body_pos := v.body.transform.origin
	var dx_w := p_pos.x - body_pos.x
	var dz_w := p_pos.z - body_pos.z
	var max_r := v.half_len + PLAYER_SENSOR_MAX_AHEAD + 2.0
	if dx_w * dx_w + dz_w * dz_w > max_r * max_r:
		if v.player_wait_timer > 0.0:
			v.player_wait_timer = maxf(0.0, v.player_wait_timer - delta)
			if v.player_wait_timer > 0.0:
				v.player_hold_stop = true
		return
	var local_p := v.body.transform.affine_inverse() * p_pos
	if v.rig != null and _inside_bus_local(local_p):
		return
	if local_p.y < -1.1 or local_p.y > v.height + 1.0:
		if v.player_wait_timer > 0.0:
			v.player_wait_timer = maxf(0.0, v.player_wait_timer - delta)
			if v.player_wait_timer > 0.0:
				v.player_hold_stop = true
		return

	# Reaction Stage 2: real physical OBB vs player capsule contact when vehicle cannot stop in time.
	var boarding_bus := v.is_bus and v.bus_dwell > 0.0 and local_p.x > v.half_wid * 0.5
	if not v.is_cyclist and not boarding_bus and v.cur_speed >= PLAYER_IMPACT_MIN_SPEED and v.impact_cooldown <= 0.0 and _player_impact_cooldown <= 0.0:
		var sweep := v.cur_speed * delta
		var cx := clampf(local_p.x, -v.half_wid, v.half_wid)
		var cz := clampf(local_p.z, -v.half_len - sweep, v.half_len)
		var cy := clampf(local_p.y + 0.85, 0.15, v.height)
		var ox := local_p.x - cx
		var oz := local_p.z - cz
		var hit_h := (ox * ox + oz * oz) <= PLAYER_CAPSULE_RADIUS * PLAYER_CAPSULE_RADIUS
		var hit_v := local_p.y <= v.height + 0.15 and (local_p.y + 1.70) >= -0.15
		if hit_h and hit_v:
			_trigger_pedestrian_impact(v, who, Vector3(cx, cy, clampf(cz, -v.half_len, v.half_len)))
			return

	# Reaction Stage 1: forward lane-swept player sensor (ahead in 0..24 m, lateral within half_wid + 0.85 m).
	var ahead := -local_p.z - v.half_len
	var lateral := absf(local_p.x)
	var in_corridor := not boarding_bus and ahead >= -0.35 and ahead <= PLAYER_SENSOR_MAX_AHEAD and lateral <= (v.half_wid + PLAYER_LATERAL_PAD)
	if in_corridor:
		var stop_gap := maxf(ahead - PLAYER_STOP_BUFFER, 0.0)
		var stopping_dist_abs := (v.cur_speed * v.cur_speed) / maxf(2.0 * v.emergency_decel, 0.1)
		var req_decel := (v.cur_speed * v.cur_speed) / maxf(2.0 * maxf(stop_gap, 0.05), 0.1)
		if stop_gap <= 0.15 or (ahead <= 6.0 and v.cur_speed <= 3.5):
			v.player_speed_limit = 0.0
			v.player_hold_stop = true
			v.emergency_brake = true
		else:
			var hard := ahead <= PLAYER_STAGE1_MAX_AHEAD and (req_decel >= 3.8 or ahead <= 12.0)
			if hard:
				v.emergency_brake = true
			var decel_use := v.emergency_decel if hard else COMFORT_BRAKE
			v.player_speed_limit = sqrt(2.0 * decel_use * stop_gap)
			if hard and ahead <= PLAYER_STOP_BUFFER + 1.0:
				v.player_speed_limit = 0.0
		if ahead <= 14.0 or v.cur_speed < 3.5 or v.emergency_brake:
			v.player_wait_timer = PLAYER_WAIT_PATIENCE_S
		if not v.is_cyclist and ahead >= 0.1 and ahead <= PLAYER_STAGE1_MAX_AHEAD and v.cur_speed > PLAYER_APPROACH_MIN_SPEED:
			if v.horn_cooldown <= 0.0 and _global_horn_cooldown <= 0.0:
				_play_vehicle_horn(v)
				v.horn_cooldown = lerpf(3.2, 4.8, float(posmod(hash(v.body.name) + _tick, 100)) / 100.0)
				_global_horn_cooldown = 0.18
			var tight_stop := stopping_dist_abs >= maxf(ahead - PLAYER_STOP_BUFFER, 0.1) * 0.45 or req_decel >= 6.0 or ahead <= stopping_dist_abs + 4.0
			if v.emergency_brake and v.cur_speed > PLAYER_SCREECH_MIN_SPEED and v.screech_cooldown <= 0.0 and tight_stop:
				_play_tire_screech(v)
				v.screech_cooldown = 2.6
	elif v.player_wait_timer > 0.0:
		v.player_wait_timer = maxf(0.0, v.player_wait_timer - delta)
		if v.player_wait_timer > 0.0:
			v.player_hold_stop = true


func _trigger_pedestrian_impact(v: AIVehicle, who: Node3D, local_contact: Vector3) -> void:
	var impact_speed := v.cur_speed
	var xf := v.body.transform
	var car_fwd := (-xf.basis.z).normalized()
	var car_right := xf.basis.x.normalized()
	var car_vel := car_fwd * impact_speed + car_right * v.lat_vel
	var car_mass_kg := v.mass
	var contact_pt := xf * local_contact

	v.impact_cooldown = PLAYER_IMPACT_COOLDOWN_S
	_player_impact_cooldown = PLAYER_IMPACT_COOLDOWN_S
	v.hazard_stop_timer = PLAYER_HAZARD_STOP_S
	v.player_wait_timer = PLAYER_WAIT_PATIENCE_S
	v.emergency_brake = true
	v.player_hold_stop = true
	v.target_spd = 0.0
	v.braking = true
	v.brake_hold = PLAYER_HAZARD_STOP_S
	v.signal_mode = 3

	_play_impact_thud(contact_pt)
	if v.screech_cooldown <= 0.0 and impact_speed >= 4.0:
		_play_tire_screech(v)
		v.screech_cooldown = 2.6
	if v.horn_cooldown <= 0.0:
		_play_vehicle_horn(v)
		v.horn_cooldown = 3.5

	if who.has_method("apply_vehicle_impact"):
		who.call("apply_vehicle_impact", car_vel, car_mass_kg, contact_pt)
	player_struck_by_traffic.emit(v.body.name, impact_speed)


# --- Procedural 3D Horn, Tire Screech & Impact Audio Pool -------------------------------------------------------

func _ensure_sfx_pool() -> void:
	if not _sfx_pool.is_empty():
		return
	if _car_horn_wav == null:
		_car_horn_wav = _make_horn_wav(false)
		_bus_horn_wav = _make_horn_wav(true)
		_screech_wav = _make_screech_wav()
		_impact_thud_wav = _make_impact_thud_wav()
	if not is_inside_tree():
		return
	for i in range(6):
		var ap := AudioStreamPlayer3D.new()
		ap.name = "TrafficSFX_%d" % i
		ap.unit_size = 10.0
		ap.max_distance = 75.0
		ap.volume_db = -2.0
		add_child(ap)
		_sfx_pool.append(ap)


static func _make_horn_wav(is_bus: bool) -> AudioStreamWAV:
	## Authentic dual-tone procedural horn (car: 400+500 Hz F/A brassy dual horn; TriMet bus: 220+277 Hz deep air horn).
	const RATE := 22050
	var dur_s := 0.62 if is_bus else 0.42
	var n := int(dur_s * float(RATE))
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var f1 := 220.0 if is_bus else 400.0
	var f2 := 277.18 if is_bus else 500.0
	for i in range(n):
		var t := float(i) / float(RATE)
		var env := smoothstep(0.0, 0.022, t) * (1.0 - smoothstep(dur_s - 0.055, dur_s, t))
		var s1 := sin(TAU * f1 * t) * 0.46 + sin(TAU * f1 * 2.0 * t) * 0.18 + sin(TAU * f1 * 3.0 * t) * 0.09
		var s2 := sin(TAU * f2 * t) * 0.44 + sin(TAU * f2 * 2.0 * t) * 0.16 + sin(TAU * f2 * 3.0 * t) * 0.07
		var s := tanh((s1 + s2) * (1.45 if is_bus else 1.25)) * env * 0.72
		var v16 := clampi(int(round(s * 28000.0)), -32767, 32767)
		pcm[i * 2] = v16 & 0xff
		pcm[i * 2 + 1] = (v16 >> 8) & 0xff
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = RATE
	wav.stereo = false
	wav.data = pcm
	return wav


static func _make_screech_wav() -> AudioStreamWAV:
	## Stick-slip ABS emergency tire screech: modulated 740..960 Hz squeal with harmonics + rubber scrub noise.
	const RATE := 22050
	const DUR := 0.85
	var n := int(DUR * float(RATE))
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var seed_v := 90917
	var phase := 0.0
	var wander := 0.0
	var low := 0.0
	for i in range(n):
		var t := float(i) / float(RATE)
		seed_v = (seed_v * 1103515245 + 12345) & 0x7fffffff
		var white := (float(seed_v & 0xffff) / 32768.0) - 1.0
		wander += (white - wander) * 0.004
		var abs_pulse := 0.76 + 0.24 * sin(TAU * 11.0 * t)
		var freq := 910.0 - 150.0 * (t / DUR) + wander * 720.0
		phase += TAU * freq / float(RATE)
		low += (white - low) * 0.28
		var env := smoothstep(0.0, 0.03, t) * (1.0 - smoothstep(DUR - 0.14, DUR, t))
		var s := (sin(phase) * 0.42 + sin(phase * 2.02) * 0.20 + sin(phase * 3.01) * 0.10 + low * 0.45) * abs_pulse * env * 0.78
		var v16 := clampi(int(round(s * 28000.0)), -32767, 32767)
		pcm[i * 2] = v16 & 0xff
		pcm[i * 2 + 1] = (v16 >> 8) & 0xff
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = RATE
	wav.stereo = false
	wav.data = pcm
	return wav


static func _make_impact_thud_wav() -> AudioStreamWAV:
	const RATE := 22050
	const DUR := 0.30
	var n := int(DUR * float(RATE))
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var seed_v := 44119
	for i in range(n):
		var t := float(i) / float(RATE)
		var u := t / DUR
		seed_v = (seed_v * 1103515245 + 12345) & 0x7fffffff
		var white := (float(seed_v & 0xffff) / 32768.0) - 1.0
		var env := exp(-t * 13.0) * smoothstep(0.0, 0.005, t)
		var f := lerpf(135.0, 46.0, minf(u * 1.8, 1.0))
		var s := (sin(TAU * f * t) * 0.72 + sin(TAU * f * 1.9 * t) * 0.18 + white * 0.24 * exp(-t * 22.0)) * env
		var v16 := clampi(int(round(s * 28000.0)), -32767, 32767)
		pcm[i * 2] = v16 & 0xff
		pcm[i * 2 + 1] = (v16 >> 8) & 0xff
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = RATE
	wav.stereo = false
	wav.data = pcm
	return wav


func _play_sfx(pos: Vector3, wav: AudioStreamWAV, db: float, pitch: float = 1.0) -> void:
	if wav == null or not is_inside_tree() or DisplayServer.get_name() == "headless":
		return
	_ensure_sfx_pool()
	if _sfx_pool.is_empty():
		return
	var ap := _sfx_pool[_sfx_pool_i % _sfx_pool.size()]
	_sfx_pool_i += 1
	if not is_instance_valid(ap):
		return
	ap.global_position = pos
	ap.stream = wav
	ap.volume_db = db
	ap.pitch_scale = clampf(pitch, 0.65, 1.45)
	ap.play()


func _play_vehicle_horn(v: AIVehicle) -> void:
	v.horn_count += 1
	_last_horn_vehicle = v.body.name if v.body != null else ""
	if DisplayServer.get_name() == "headless":
		return
	_ensure_sfx_pool()
	var pos := v.body.global_position + (-v.body.transform.basis.z * v.half_len) + Vector3.UP * 1.1
	_play_sfx(pos, _bus_horn_wav if v.is_bus else _car_horn_wav, 0.0 if v.is_bus else -2.5, v.horn_pitch)


func _play_tire_screech(v: AIVehicle) -> void:
	v.screech_count += 1
	_last_screech_vehicle = v.body.name if v.body != null else ""
	if DisplayServer.get_name() == "headless":
		return
	_ensure_sfx_pool()
	var pos := v.body.global_position + Vector3.UP * 0.35
	_play_sfx(pos, _screech_wav, -1.5 if v.is_bus else -3.5, 0.88 if v.is_bus else 1.0)


func _play_impact_thud(pos: Vector3) -> void:
	if DisplayServer.get_name() == "headless":
		return
	_ensure_sfx_pool()
	_play_sfx(pos, _impact_thud_wav, 0.5, 1.0)


# --- Vehicle Fire Zone Avoidance & Fire Damage Integration ------------------------------------------------------

func register_fire_zone(id: String, pos: Vector3, radius: float = 6.0, intensity: float = 1.0) -> void:
	_manual_fire_zones[id] = {"pos": pos, "radius": maxf(radius, 1.0), "intensity": clampf(intensity, 0.1, 2.0)}
	_rebuild_fire_zones()


func clear_fire_zone(id: String) -> void:
	if _manual_fire_zones.erase(id):
		_rebuild_fire_zones()


func _refresh_fire_zones(delta: float) -> void:
	_fire_zone_accum += delta
	if _fire_zone_accum < FIRE_ZONE_REFRESH_S:
		return
	_fire_zone_accum = 0.0
	if not _fire_refs_scanned and is_inside_tree() and get_parent() != null:
		_fire_refs_scanned = true
		for sib in get_parent().get_children():
			if sib == self:
				continue
			if _world_fx_ref == null and sib.has_method("get_world_fires"):
				_world_fx_ref = sib
			if _fire_engine_ref == null and sib.has_method("get_fire_status") and sib.has_method("get_fire_center"):
				_fire_engine_ref = sib
	_rebuild_fire_zones()


func _rebuild_fire_zones() -> void:
	_fire_zones.clear()
	for entry in _manual_fire_zones.values():
		_fire_zones.append(entry as Dictionary)
	if _world_fx_ref != null and is_instance_valid(_world_fx_ref):
		var wf: Array = _world_fx_ref.call("get_world_fires")
		for f: Dictionary in wf:
			var inten := float(f.get("intensity", 0.0))
			if inten > 0.08:
				var fp: Vector3 = f.get("pos", Vector3.ZERO)
				_fire_zones.append({"pos": fp, "radius": clampf(4.2 + inten * 3.2, 4.2, 8.8), "intensity": inten})
	if _fire_engine_ref != null and is_instance_valid(_fire_engine_ref):
		var st: Dictionary = _fire_engine_ref.call("get_fire_status")
		if bool(st.get("active", false)):
			var fc: Vector3 = _fire_engine_ref.call("get_fire_center")
			_fire_zones.append({"pos": fc, "radius": 9.5, "intensity": 1.2})


func _react_to_fire_zones(v: AIVehicle, p: Vector2, f: Vector2, r: Vector2, limit_in: float, shift_in: float, dt: float) -> Vector3:
	## Brake or swerve away from road-blocking flames; apply fire damage if the vehicle enters active flames.
	var limit := limit_in
	var shift := shift_in
	var blocked := false
	var car_y := v.body.transform.origin.y
	for fz: Dictionary in _fire_zones:
		var fp: Vector3 = fz["pos"]
		var rad := float(fz["radius"])
		var inten := float(fz.get("intensity", 1.0))
		if absf(fp.y - car_y) > 5.0:
			continue
		var rel := Vector2(fp.x - p.x, fp.z - p.y)
		var max_d := 42.0 + rad + v.half_len
		var d2 := rel.length_squared()
		if d2 > max_d * max_d:
			continue
		# Direct exposure inside active fire zone -> accumulate fire damage (smoke & stall!).
		var hit_r := rad + v.half_len * 0.8
		if d2 < hit_r * hit_r:
			apply_fire_damage(v, inten * 28.0 * dt, fp)
		var along := rel.dot(f)
		if along <= -v.half_len:
			continue
		var side := rel.dot(r)
		var gap := along - v.half_len - rad
		var clear := absf(side) - v.half_wid - rad
		if clear < 0.8:
			# Road-blocking flames: swerve away if off-center with room, else brake to a safe standoff stop!
			var can_swerve_left := side > 0.35 and (v.half_wid + rad - side) < 0.65
			var can_swerve_right := side < -0.35 and (v.half_wid + rad + side) < v.max_right
			if can_swerve_left:
				shift = minf(shift, -0.65)
				limit = minf(limit, 4.2)
			elif can_swerve_right:
				shift = maxf(shift, v.max_right)
				limit = minf(limit, 4.2)
			else:
				limit = minf(limit, _speed_for_gap(gap - 3.6, 0.0))
				if gap < 10.0:
					blocked = true
					v.emergency_brake = true
		elif clear < 4.0 and gap < 22.0:
			# Adjacent fire edge: steer away slightly and crawl past cautiously.
			if side > 0.0:
				shift = minf(shift, -0.45)
			else:
				shift = maxf(shift, minf(v.max_right, 0.55))
			limit = minf(limit, 5.5)
	return Vector3(limit, shift, 1.0 if blocked else 0.0)


func apply_fire_damage(target: Variant, amount: float, _source_pos: Vector3 = Vector3.INF) -> bool:
	## Apply heat/fire damage to an AI vehicle (by AIVehicle, AnimatableBody3D, body name, or Vector3 radius query).
	if amount <= 0.0:
		return false
	if target is Vector3:
		return apply_fire_damage_at(target as Vector3, 6.0, amount) > 0
	var v: AIVehicle = null
	if target is AIVehicle:
		v = target as AIVehicle
	elif target is Object:
		v = find_vehicle(target as Object)
	elif target is String:
		var nm := String(target)
		for cand in vehicles:
			if cand.body != null and cand.body.name == nm:
				v = cand
				break
	if v == null or v.body == null or not is_instance_valid(v.body):
		return false
	v.fire_damage = clampf(v.fire_damage + amount, 0.0, 100.0)
	if v.fire_damage >= FIRE_DAMAGE_SMOKE:
		_ensure_vehicle_smoke(v)
		v.emergency_brake = true
		v.target_spd = minf(v.target_spd, 2.5)
	if v.fire_damage >= FIRE_DAMAGE_STALL:
		v.fire_stalled = true
		v.emergency_brake = true
		v.target_spd = 0.0
		v.braking = true
		v.brake_hold = 4.0
		v.signal_mode = 3
		if v.fire_smoke != null and is_instance_valid(v.fire_smoke):
			v.fire_smoke.amount = 18
			v.fire_smoke.initial_velocity_min = 1.6
			v.fire_smoke.initial_velocity_max = 3.2
	if v.car_paint_mat != null:
		var scorch := clampf(v.fire_damage / 100.0, 0.0, 0.82)
		v.car_paint_mat.albedo_color = v.base_paint_color.lerp(Color(0.06, 0.055, 0.05), scorch)
	return true


func apply_fire_damage_at(world_pos: Vector3, radius: float, amount: float) -> int:
	var hits := 0
	var r2 := maxf(radius, 0.5) * maxf(radius, 0.5)
	for v in vehicles:
		if v.body == null or not is_instance_valid(v.body):
			continue
		var p := v.body.global_position if v.body.is_inside_tree() else v.body.position
		if p.distance_squared_to(world_pos) <= r2:
			if apply_fire_damage(v, amount, world_pos):
				hits += 1
	return hits


func cool_vehicle_fire(world_pos: Vector3, radius: float, amount: float) -> int:
	var cooled := 0
	var r2 := maxf(radius, 0.5) * maxf(radius, 0.5)
	for v in vehicles:
		if v.fire_damage <= 0.0 or v.body == null or not is_instance_valid(v.body):
			continue
		var p := v.body.global_position if v.body.is_inside_tree() else v.body.position
		if p.distance_squared_to(world_pos) <= r2:
			v.fire_damage = maxf(0.0, v.fire_damage - maxf(amount, 0.0))
			if v.fire_damage < FIRE_DAMAGE_SMOKE:
				_clear_vehicle_fire_state(v)
			cooled += 1
	return cooled


func _ensure_vehicle_smoke(v: AIVehicle) -> void:
	if v.fire_smoke != null and is_instance_valid(v.fire_smoke):
		v.fire_smoke.emitting = true
		return
	if v.body == null or not is_instance_valid(v.body):
		return
	if _smoke_mesh == null:
		_smoke_mesh = SphereMesh.new()
		_smoke_mesh.radius = 0.24
		_smoke_mesh.height = 0.48
		_smoke_mesh.radial_segments = 6
		_smoke_mesh.rings = 4
		_smoke_mat = StandardMaterial3D.new()
		_smoke_mat.albedo_color = Color(0.14, 0.14, 0.15, 0.68)
		_smoke_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		_smoke_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_smoke_mesh.material = _smoke_mat
	var p := CPUParticles3D.new()
	p.name = "FireDamageSmoke"
	p.mesh = _smoke_mesh
	p.amount = 10
	p.lifetime = 1.6
	p.direction = Vector3.UP
	p.spread = 28.0
	p.gravity = Vector3(0.0, 0.8, 0.0)
	p.initial_velocity_min = 1.0
	p.initial_velocity_max = 2.0
	p.scale_amount_min = 0.6
	p.scale_amount_max = 1.9
	p.position = Vector3(0.0, v.height * 0.55, -v.half_len * 0.55)
	p.emitting = true
	v.body.add_child(p)
	v.fire_smoke = p


func _clear_vehicle_fire_state(v: AIVehicle) -> void:
	v.fire_damage = 0.0
	v.fire_stalled = false
	if v.fire_smoke != null and is_instance_valid(v.fire_smoke):
		v.fire_smoke.emitting = false
		if v.fire_smoke.is_inside_tree():
			v.fire_smoke.queue_free()
		else:
			v.fire_smoke.free()
	v.fire_smoke = null
	if v.car_paint_mat != null and v.base_paint_color != Color.WHITE:
		v.car_paint_mat.albedo_color = v.base_paint_color
