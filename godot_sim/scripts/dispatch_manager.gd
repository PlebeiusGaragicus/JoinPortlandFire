class_name DispatchManager
extends Node3D
## Portland FMA 09 BOEC Emergency Dispatch System
##   - 25 real-address incidents over 8 call types with multi-agency pairings (E9 / C4 / AMR / PPB), plus the
##     24 GIS landmarks in world_data.dispatch_targets
##   - Dijkstra GPS router over a street graph built from the FMA 09 arterials, OSM side streets and traffic_lanes
##   - Live turn-by-turn guidance that trims behind the driver and re-routes when they leave the route
##   - Call-specific scene visuals, an animated patient, and bystanders who wave, point and give size-up info
##   - 3D cyan route ribbon + NFPA 1710 travel-time clock
##
## Address sources: coordinates are City of Portland building footprints (data/buildings.geojson), TriMet stops and
## OSM intersections, all in the FMA 09 frame (x east, z south, Station 9 at (-10, 0)).

signal call_activated(call: Dictionary)
signal callout_cleared()
signal scene_interaction(result: Dictionary)
signal auto_dispatch_changed(enabled: bool)
signal turnout_completed(seconds: float)

const STATION_EXIT := Vector3(-22.2, 48.7, -4.55)
## Station 9 and its apron, x/z. Bay 1's door is at x = -17.5 and the 39th Ave curb at about x = -29.
const QUARTERS := Rect2(-30.5, -16.0, 38.5, 32.0)
const FMA09_BOUNDS := Rect2(-2300.0, -2600.0, 4500.0, 4300.0)   # covers every street in STREETS
const RESPONSE_MPS := 13.5                # average emergency travel speed
const TURNOUT_MIN := 0.25
const ARRIVE_RADIUS_M := 48.0
const NODE_SNAP_M := 16.0                 # endpoints / T-intersections this close share a graph node
const RESIDENTIAL_COST := 1.5            # Engine 9 stays on arterials unless a side street is much shorter
const GAP_BRIDGE_M := 260.0               # longest hole in one named street that gets bridged
const TURN_ANGLE_DEG := 28.0
const TURN_WINDOW_M := 14.0
const REROUTE_OFF_M := 55.0
const REROUTE_MOVE_M := 40.0
const REROUTE_COOLDOWN_S := 1.0
const SHORT_TAIL_M := 45.0                # a final curb-to-door leg shorter than this is not its own turn
const SCENE_ANIM_DIST := 130.0
const INTERACT_RADIUS_M := 3.2
const PED_MODEL := "res://assets_v4/anim_pedestrian_casual.glb"
const CONE_MODEL := "res://assets_v4/traffic_cone_orange.glb"
const CAR_MODELS: Array[String] = [
	"res://assets_v4/v10_veh_subaru_outback.glb",
	"res://assets_v4/v10_veh_toyota_prius.glb",
]
const HIP_Y := 0.88                       # hip height of PED_MODEL

const CALL_TYPES := {
	"structure_fire": {"group": "FIRE", "label": "STRUCTURE FIRE", "title": "Residential Structure Fire", "category": "Residential Structure Fire", "agencies": ["E9", "C4", "AMR"]},
	"commercial_fire": {"group": "FIRE", "label": "COMMERCIAL FIRE", "title": "Commercial Storefront Fire", "category": "Commercial Structure Fire", "agencies": ["E9", "C4", "AMR", "PPB"]},
	"car_fire": {"group": "FIRE", "label": "CAR FIRE", "title": "Vehicle Fire", "category": "Vehicle Fire", "agencies": ["E9", "PPB"]},
	"car_into_building": {"group": "CRASH", "label": "CAR INTO BLDG", "title": "Vehicle Into Building", "category": "Vehicle Into Building Crash", "agencies": ["E9", "C4", "AMR", "PPB"]},
	"mvc": {"group": "CRASH", "label": "MVC", "title": "Traffic Accident / MVC", "category": "MVC — Motor Vehicle Crash", "agencies": ["E9", "AMR", "PPB"]},
	"medical": {"group": "MEDICAL", "label": "MEDICAL", "title": "Medical Emergency", "category": "Medical Emergency", "agencies": ["E9", "AMR"]},
	"medical_overdose": {"group": "MEDICAL", "label": "OVERDOSE", "title": "Medical Overdose — Unresponsive", "category": "Medical Overdose", "agencies": ["E9", "AMR", "PPB"]},
	"gas_leak": {"group": "HAZMAT", "label": "GAS LEAK", "title": "Natural Gas Leak", "category": "HazMat — Natural Gas Leak", "agencies": ["E9", "C4", "PPB"]},
}

## Incident points sit on the street side of the verified footprint, at the curb lane, or at the patient.
const CATALOG := [
	{"id": "sf_1713_39th", "call_type": "structure_fire", "address": "1713 SE 39th Ave", "x": -53.5, "z": 6.3, "notes": "Caller is across the street. Heavy smoke showing — possible trapped occupants reported inside."},
	{"id": "sf_1734_39th", "call_type": "structure_fire", "address": "1734 SE 39th Ave", "x": -14.8, "z": 39.5, "notes": "Kitchen fire extending to the second floor. One resident accounted for."},
	{"id": "sf_1800_39th", "call_type": "structure_fire", "address": "1800 SE 39th Ave", "x": -13.2, "z": 54.7, "notes": "Flames from a rear bedroom window, possible attic extension."},
	{"id": "sf_3930_salmon", "call_type": "structure_fire", "address": "3930 SE Salmon St", "x": 5.8, "z": -393.0, "notes": "Basement fire, heavy smoke at the eaves. Exposure on the Bravo side."},
	{"id": "cf_bagdad", "call_type": "commercial_fire", "address": "Bagdad Theater — 3702 SE Hawthorne Blvd", "x": -247.0, "z": -144.8, "notes": "Fire in the back of house. Theater is evacuating onto Hawthorne."},
	{"id": "cf_horse_brass", "call_type": "commercial_fire", "address": "Horse Brass Pub — 4534 SE Belmont St", "x": 536.5, "z": -647.6, "notes": "Kitchen hood fire, suppression system discharged, smoke still building."},
	{"id": "cf_fred_meyer", "call_type": "commercial_fire", "address": "Fred Meyer — 3805 SE Hawthorne Blvd", "x": -90.0, "z": -170.2, "notes": "Stock room fire, sprinklers flowing. Store staff clearing the building."},
	{"id": "vf_chavez_hawthorne", "call_type": "car_fire", "address": "SE Cesar E Chavez & SE Hawthorne Blvd", "x": -18.0, "z": -151.2, "notes": "Engine compartment fully involved, driver is out. Eastbound curb lane."},
	{"id": "vf_belmont_37th", "call_type": "car_fire", "address": "SE Belmont St & SE 37th Ave", "x": -262.0, "z": -639.9, "notes": "Smoke then flames from under the hood, parked cars exposed."},
	{"id": "vf_division_39th", "call_type": "car_fire", "address": "SE Division St & SE 39th Ave", "x": -43.0, "z": 655.9, "notes": "Passenger compartment fire, unknown if occupied. PPB blocking traffic."},
	{"id": "cb_3739_hawthorne", "call_type": "car_into_building", "address": "3739 SE Hawthorne Blvd", "x": -212.0, "z": -168.3, "patient": "trauma_driver", "notes": "Vehicle through the storefront glass. Driver out and down, building needs a structural check."},
	{"id": "cb_4014_belmont", "call_type": "car_into_building", "address": "4014 SE Belmont St", "x": 117.2, "z": -645.7, "patient": "trauma_driver", "notes": "Car into the front of the building, possible gas meter involvement."},
	{"id": "cb_1737_chavez", "call_type": "car_into_building", "address": "1737 SE Cesar E Chavez Blvd", "x": -49.6, "z": 45.3, "patient": "trauma_driver", "notes": "Vehicle left the roadway into a house. One patient on the sidewalk."},
	{"id": "mvc_chavez_division", "call_type": "mvc", "address": "SE Cesar E Chavez & SE Division St", "x": -27.3, "z": 634.0, "patient": "trauma_mvc", "notes": "Two-vehicle rear-end, airbags deployed, one patient out walking then sat down."},
	{"id": "mvc_hawthorne_34th", "call_type": "mvc", "address": "SE Hawthorne Blvd & SE 34th Ave", "x": -551.0, "z": -162.3, "patient": "trauma_mvc", "notes": "Two vehicles, fluids down, westbound curb lane blocked."},
	{"id": "mvc_chavez_stark", "call_type": "mvc", "address": "SE Cesar E Chavez & SE Stark St", "x": -50.5, "z": -942.0, "patient": "trauma_mvc", "notes": "T-bone at moderate speed, neck and chest pain reported."},
	{"id": "med_laurelhurst_lake", "call_type": "medical", "address": "Laurelhurst Park — Firwood Lake", "title": "Medical — Possible Cardiac", "x": -113.5, "z": -1209.5, "patient": "cardiac", "notes": "62 y/o collapsed on the lake path with chest pain. Access from Chavez."},
	{"id": "med_sunnyside_school", "call_type": "medical", "address": "Sunnyside Environmental School — 3421 SE Salmon St", "title": "Medical — Difficulty Breathing", "x": -513.0, "z": -415.8, "patient": "breathing", "notes": "Asthma attack at the front entrance, inhaler not helping."},
	{"id": "med_1722_39th", "call_type": "medical", "address": "1722 SE 39th Ave", "title": "Medical — Fall", "x": -26.3, "z": 24.0, "patient": "fall", "notes": "78 y/o fell on the front walk, hip pain, conscious and alert."},
	{"id": "od_hawthorne_37th", "call_type": "medical_overdose", "address": "SE Hawthorne & SE 37th TriMet Stop", "x": -249.5, "z": -148.9, "patient": "overdose", "notes": "Unresponsive at the bus stop, slow breathing. PPB en route for scene safety."},
	{"id": "od_belmont_34th", "call_type": "medical_overdose", "address": "SE Belmont & SE 34th Ave", "x": -542.0, "z": -637.2, "patient": "overdose", "notes": "Person down, blue lips, bystander has no narcan."},
	{"id": "od_chavez_main", "call_type": "medical_overdose", "address": "SE Chavez & SE Main St", "x": -36.9, "z": -312.5, "patient": "overdose", "notes": "Unresponsive on the sidewalk by the stop, breathing about four times a minute."},
	{"id": "gas_3914_taylor", "call_type": "gas_leak", "address": "3914 SE Taylor St", "x": -17.0, "z": -477.6, "notes": "Contractor hit the service line at the meter. Audible hiss, strong odor."},
	{"id": "gas_3628_hawthorne", "call_type": "gas_leak", "address": "3628 SE Hawthorne Blvd", "x": -290.0, "z": -148.6, "notes": "Odor inside and outside the business, neighbors self-evacuating."},
	{"id": "gas_40th_yamhill", "call_type": "gas_leak", "address": "SE 40th Ave & SE Yamhill St", "x": 90.6, "z": -575.2, "notes": "Excavator ruptured a main in the intersection. NW Natural notified."},
]

## Centerlines for the router: [name, roadway half width, sidewalk offset, points]. The ten arterials match
## TacticalMinimapHUD.ARTERIAL_CORRIDORS. Their extensions and the side streets come from OSM (1 m simplification).
const STREETS := [
	["SE Cesar E Chavez Blvd", 7.4, 9.45, [[-53.1, -1431.9], [-53.2, -1422.3], [-54.9, -1120.0], [-55.1, -969.1], [-44.3, -416.2], [-46.1, -357.1], [-46.5, -319.5], [-46.0, -288.7], [-46.2, -279.5], [-45.7, -261.0], [-42.8, -227.0], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0], [-22.8, 820.0], [-22.6, 1474.1], [-24.1, 1923.8]]],
	["NE Cesar E Chavez Blvd", 7.4, 9.45, [[-51.4, -1672.8], [-53.1, -1431.9]]],
	["NE Cesar E Chavez Blvd", 6.5, 8.6, [[-50.9, -1837.7], [-50.0, -2264.7], [-47.4, -2446.6]]],
	["E Burnside St", 6.5, 8.6, [[-1881.9, -1360.6], [-451.7, -1357.9], [-390.1, -1362.2], [-328.8, -1372.0], [-281.4, -1383.4], [-193.8, -1412.0], [-137.4, -1425.3], [-108.1, -1429.4], [-53.1, -1431.9], [-3.4, -1429.1], [51.7, -1418.3], [106.3, -1401.2], [152.7, -1389.7], [182.0, -1378.3], [225.0, -1355.7], [260.8, -1346.9], [283.9, -1346.9], [302.3, -1349.8], [320.8, -1355.2], [354.9, -1371.5], [374.6, -1377.9], [439.6, -1386.5], [529.2, -1385.7], [597.4, -1364.9], [676.7, -1362.2], [1677.0, -1359.5]]],
	["SE Powell Blvd", 8.5, 11.0, [[-1789.4, 1232.3], [-1666.8, 1279.2], [-1379.2, 1397.5], [-1336.6, 1406.3], [-1168.8, 1428.0], [-1132.6, 1437.4], [-970.5, 1497.5], [-765.4, 1531.8], [-599.7, 1535.2], [-230.5, 1498.4], [-123.8, 1484.1], [122.6, 1459.7], [279.2, 1449.0], [838.3, 1450.9], [894.6, 1455.6], [2044.9, 1460.8]]],
	["SE Hawthorne Blvd", 6.5, 8.49, [[-2126.7, -173.3], [-1823.5, -171.8], [-1784.9, -162.6], [-1624.2, -161.2], [-1577.9, -157.6], [-1545.0, -160.4], [-1410.4, -160.1], [-1307.9, -159.6], [-1164.1, -159.2], [-811.1, -158.1], [-499.7, -157.6], [-160.0, -156.6], [774.1, -153.8], [815.0, -153.0], [863.1, -153.3], [1216.3, -152.5], [1222.6, -120.7], [1307.7, -124.0], [1600.4, -140.5]]],
	["SE Belmont St", 5.6, 7.2, [[-1821.5, -649.0], [-1447.0, -647.3], [-1380.1, -642.2], [-1355.0, -645.8], [-1239.6, -644.6], [-1074.2, -643.4], [-942.2, -646.3], [-91.9, -644.2], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [218.7, -659.2], [764.4, -656.9], [1055.1, -656.2], [1211.9, -663.9], [1232.8, -674.8], [1588.7, -680.1]]],
	["SE Division St", 6.5, 8.49, [[-1799.0, 646.3], [-1640.0, 647.0], [-1294.7, 648.6], [-49.0, 651.0], [193.3, 650.9], [219.3, 649.2], [247.2, 634.9], [278.5, 603.7], [302.9, 597.0], [864.9, 592.4], [1351.6, 588.7], [1860.0, 585.8]]],
	["SE Stark St", 5.6, 7.7, [[-1800.0, -966.7], [-664.8, -962.5], [-268.2, -961.8], [-161.7, -962.2], [98.0, -960.8], [180.4, -961.3], [228.0, -960.6], [1550.0, -957.8]]],
	["SE 50th Ave", 6.2, 8.2, [[836.0, -142.7], [841.2, -132.1], [842.5, -118.0], [864.0, 297.2], [868.9, 559.7], [886.5, 625.5], [884.9, 988.6], [857.7, 1111.5], [857.8, 1375.0]]],
	["SE 50th Ave", 4.6, 7.3, [[855.7, -152.8], [849.4, -402.0], [867.7, -401.9], [867.1, -656.9]]],
	["SE 30th Ave", 5.2, 7.5, [[-971.0, -963.6], [-972.8, -825.6], [-973.7, -653.2], [-972.0, -487.4], [-971.5, -170.0], [-971.5, -158.6]]],
	["NE Glisan St", 6.2, 8.2, [[105.0, -1754.4], [533.3, -1752.5], [565.8, -1755.2], [605.0, -1764.2], [1679.9, -1760.1], [1855.0, -1759.9]]],
	["NE Glisan St", 5.6, 7.7, [[-905.0, -1758.2], [-451.8, -1756.1], [-225.0, -1755.7]]],
	["SE 60th Ave", 5.8, 7.9, [[1582.1, -957.5], [1588.5, -688.4], [1593.3, -511.8], [1605.7, 134.3], [1612.4, 532.4], [1612.2, 586.9]]],
	["NE 47th Ave", 5.6, 7.7, [[575.4, -2469.4], [572.7, -2017.3], [574.6, -1370.6]]],
	["SE 47th Ave", 5.4, 7.6, [[574.6, -1370.6], [572.8, -959.7]]],
	["SE 28th Ave", 5.4, 7.6, [[-1166.5, -1359.8], [-1171.7, -964.6]]],
	["SE 52nd Ave", 5.4, 7.6, [[1042.4, 590.9], [1044.3, 703.0], [1040.6, 958.3], [1038.1, 1457.0]]],
	["SE Salmon St", 4.6, 7.3, [[516.9, -405.5], [-888.0, -409.5], [-963.3, -409.3], [-972.0, -405.9]]],
	["SE Taylor St", 4.6, 7.3, [[483.0, -485.3], [-458.7, -487.0]]],
	["SE Taylor St", 4.6, 7.3, [[-972.0, -487.5], [-564.9, -486.5]]],
	["SE Yamhill St", 4.6, 7.3, [[-47.5, -581.8], [13.0, -581.4], [27.6, -579.3], [304.1, -578.8], [319.7, -576.8], [329.2, -569.1], [339.5, -564.6], [483.0, -564.1]]],
	["SE Yamhill St", 4.6, 7.3, [[-679.5, -566.3], [-47.2, -565.3]]],
	["SE Main St", 4.6, 7.3, [[-673.5, -320.9], [-660.1, -328.9], [-566.6, -329.7], [-77.0, -326.9], [190.4, -327.3], [201.7, -324.2], [222.3, -312.6], [230.1, -311.0], [301.6, -310.6], [319.4, -310.9], [327.4, -313.9], [343.0, -325.5], [348.1, -327.1], [489.2, -326.0]]],
	["SE 34th Ave", 4.6, 7.3, [[-564.2, -645.6], [-566.5, -157.7]]],
	["SE 37th Ave", 4.6, 7.3, [[-275.3, -644.8], [-276.6, -166.9], [-271.6, -156.9]]],
	["SE 40th Ave", 4.6, 7.3, [[90.7, -659.1], [90.6, -578.8]]],
	["SE 40th Ave", 4.6, 7.3, [[63.3, -485.9], [62.0, -155.7]]],
	["SE 45th Ave", 4.6, 7.3, [[482.9, -154.5], [481.9, -247.1], [483.7, -658.1]]],
]

## Outdoor staging for landmarks, whose own coordinates are building centroids: [scene, bystanders...]. Chosen
## against the City footprints and OSM roads: outside every building and off the roadway.
const LANDMARK_SCENES := {
	"Providence Portland Medical Ctr": [[740.4, -1846.1], [740.4, -1846.1], [746.4, -1852.1], [737.4, -1838.6]] ,
	"Mt. Tabor Reservoirs 5 & 6": [[1592.7, -120.9], [1592.7, -129.9], [1592.7, -111.9], [1588.2, -131.4]] ,
	"Historic Belmont Firehouse (1912)": [[-440.7, -652.8], [-440.7, -652.8], [-449.7, -652.8], [-431.7, -652.8]] ,
	"SE Division & 20th / Buckman": [[-1659.2, 560.3], [-1659.2, 560.3], [-1668.2, 560.3], [-1650.2, 560.3]] ,
	"Richmond Elementary": [[163.0, 453.4], [163.0, 453.4], [163.0, 462.4], [161.5, 444.4]] ,
	"Sunnyside Environmental": [[-510.4, -417.7], [-510.4, -417.7], [-519.4, -417.7], [-501.4, -417.7]] ,
	"Laurelhurst": [[187.6, -2028.4], [187.6, -2028.4], [180.1, -2025.4], [196.6, -2028.4]] ,
	"Glencoe Elementary": [[924.1, -725.9], [924.1, -725.9], [924.1, -734.9], [924.1, -716.9]] ,
	"Belmont Academy": [[-94.2, -652.4], [-94.2, -652.4], [-103.2, -652.4], [-85.2, -652.4]] ,
	"Trillium Family Services - Parry Center SCIP": [[-469.8, 1512.6], [-469.8, 1512.6], [-477.3, 1515.6], [-460.8, 1512.6]] ,
	"Western Seminary": [[1224.6, -160.0], [1224.6, -160.0], [1224.6, -169.0], [1224.6, -151.0]] ,
	"Parry Center for Children (DART)": [[-535.8, 1519.3], [-535.8, 1519.3], [-543.3, 1522.3], [-526.8, 1519.3]] ,
	"Fuel / HazMat #1": [[-4.0, 1464.7], [-13.0, 1464.7], [5.0, 1464.7], [-14.5, 1460.2]] ,
	"Fuel / HazMat #2": [[-29.6, 670.5], [-29.6, 661.5], [-29.6, 679.5], [-34.1, 660.0]] ,
	"Fuel / HazMat #3": [[-57.6, -630.4], [-57.6, -639.4], [-56.1, -621.4], [-62.1, -640.9]] ,
	"Life Safety Care Facility #1": [[-546.9, 115.8], [-555.9, 115.8], [-537.9, 115.8], [-557.4, 111.3]] ,
	"Life Safety Care Facility #2": [[-1005.5, -1284.5], [-1014.5, -1284.5], [-996.5, -1284.5], [-995.0, -1289.0]] ,
	"Life Safety Care Facility #3": [[-1557.2, -479.9], [-1566.2, -479.9], [-1548.2, -479.9], [-1567.7, -475.4]] ,
	"Life Safety Care Facility #4": [[502.5, -1379.1], [493.5, -1379.1], [511.5, -1379.1], [492.0, -1374.6]] ,
	"Life Safety Care Facility #5": [[-1673.3, -244.3], [-1682.3, -244.3], [-1664.3, -244.3], [-1664.3, -239.8]] ,
	"Life Safety Care Facility #6": [[1058.2, 448.1], [1049.2, 448.1], [1067.2, 448.1], [1047.7, 452.6]] ,
	"Life Safety Care Facility #7": [[167.3, 959.0], [158.3, 959.0], [176.3, 959.0], [156.8, 954.5]] ,
	"Life Safety Care Facility #8": [[-1399.7, 111.6], [-1395.2, 104.1], [-1401.2, 104.1], [-1401.2, 119.1]] ,
}

const PATIENTS := {
	"cardiac": {"pose": "supine", "breaths": 22.0, "label": "62 y/o — chest pain, near-syncope",
		"assess": "Pale and diaphoretic, 8/10 chest pressure. BP 92/58, HR 118 irregular, SpO2 91%.",
		"treat_prompt": "Oxygen, aspirin & 12-lead", "treat": "O2 at 15 L/min, 324 mg aspirin, 12-lead shows an inferior STEMI. STEMI alert sent to Providence.",
		"v0": {"bp": "92/58", "hr": 118, "rr": 22, "spo2": 91, "gcs": 14, "oxygen": "room air", "narcan": "not indicated"},
		"v1": {"bp": "108/66", "hr": 96, "rr": 18, "spo2": 97, "gcs": 15, "oxygen": "15 L/min NRB", "narcan": "not indicated"}},
	"breathing": {"pose": "seated", "breaths": 32.0, "label": "Asthma attack — difficulty breathing",
		"assess": "Tripod position, wheezing, two-word sentences. BP 138/84, HR 126, RR 32, SpO2 88%.",
		"treat_prompt": "Oxygen & albuterol nebulizer", "treat": "Albuterol/ipratropium nebulizer running at 8 L/min. Wheezing easing, SpO2 up to 95%.",
		"v0": {"bp": "138/84", "hr": 126, "rr": 32, "spo2": 88, "gcs": 15, "oxygen": "room air", "narcan": "not indicated"},
		"v1": {"bp": "130/80", "hr": 110, "rr": 22, "spo2": 95, "gcs": 15, "oxygen": "8 L/min nebulizer", "narcan": "not indicated"}},
	"fall": {"pose": "supine", "breaths": 18.0, "label": "78 y/o — ground-level fall, hip pain",
		"assess": "Alert, left leg shortened and rotated, no head strike. BP 146/82, HR 98, SpO2 96%.",
		"treat_prompt": "Splint hip & check circulation", "treat": "Hip splinted on a scoop stretcher, distal pulses intact, pain 8 down to 4.",
		"v0": {"bp": "146/82", "hr": 98, "rr": 18, "spo2": 96, "gcs": 15, "oxygen": "not needed", "narcan": "not indicated"},
		"v1": {"bp": "136/78", "hr": 84, "rr": 16, "spo2": 97, "gcs": 15, "oxygen": "not needed", "narcan": "not indicated"}},
	"overdose": {"pose": "supine", "breaths": 4.0, "label": "Unresponsive — suspected opioid overdose",
		"assess": "Unresponsive, pinpoint pupils, cyanotic lips. RR 4, SpO2 74%, pulse present at 52.",
		"treat_prompt": "Ventilate with BVM & give 4 mg narcan", "treat": "BVM with O2, 4 mg intranasal narcan given. Breathing 14/min, SpO2 96%, now opening eyes.",
		"v0": {"bp": "96/54", "hr": 52, "rr": 4, "spo2": 74, "gcs": 3, "oxygen": "room air", "narcan": "not given"},
		"v1": {"bp": "112/70", "hr": 92, "rr": 14, "spo2": 96, "gcs": 13, "oxygen": "15 L/min BVM", "narcan": "4 mg IN given"}},
	"trauma_mvc": {"pose": "seated", "breaths": 22.0, "label": "MVC patient — neck & chest pain",
		"assess": "Alert, seatbelt mark across the chest, midline neck tenderness. BP 128/78, HR 108, SpO2 96%.",
		"treat_prompt": "C-collar & trauma exam", "treat": "C-collar on, lungs clear and equal, abdomen soft. Ready for AMR transport.",
		"v0": {"bp": "128/78", "hr": 108, "rr": 22, "spo2": 96, "gcs": 15, "oxygen": "not needed", "narcan": "not indicated"},
		"v1": {"bp": "126/76", "hr": 94, "rr": 18, "spo2": 98, "gcs": 15, "oxygen": "not needed", "narcan": "not indicated"}},
	"trauma_driver": {"pose": "supine", "breaths": 24.0, "label": "Driver — head laceration, leg fracture",
		"assess": "Confused, scalp laceration, deformed right lower leg. BP 104/64, HR 116, SpO2 94%.",
		"treat_prompt": "Control bleeding, splint & oxygen", "treat": "Bleeding controlled, leg splinted, c-collar on, O2 running. Trauma entry to Emanuel.",
		"v0": {"bp": "104/64", "hr": 116, "rr": 24, "spo2": 94, "gcs": 13, "oxygen": "room air", "narcan": "not indicated"},
		"v1": {"bp": "114/70", "hr": 98, "rr": 18, "spo2": 98, "gcs": 14, "oxygen": "15 L/min NRB", "narcan": "not indicated"}},
}

## [callout bubble, size-up info] for each bystander, in spawn order.
const BYSTANDER_LINES := {
	"structure_fire": [["Fire in the back room!", "It started in the back room, I saw flames at the rear window."], ["I don't see everybody!", "Some of the family is across the street, but I can't account for everyone."], ["Smoke's coming from the attic!", "The smoke at the roofline turned darker a minute ago."]],
	"commercial_fire": [["Fire in the back room!", "It's in the back, past the kitchen. The rear door is propped open."], ["Somebody's still in there!", "The manager did a head count and came up short."], ["It's spreading fast!", "Smoke is pushing out above the front windows now."]],
	"car_fire": [["The engine's on fire!", "The driver got out. It started under the hood."], ["Get back from the car!", "I heard a couple of pops, maybe the tires."], ["Nobody's inside!", "I looked before it got bad. The car is empty."]],
	"car_into_building": [["Car went right into the storefront!", "It jumped the curb and never braked."], ["The driver's hurt!", "The driver climbed out and went down on the sidewalk."], ["Careful, the wall moved!", "That front wall shifted when the car hit. I smell fluids, not gas."]],
	"mvc": [["They got hit hard!", "The second car never slowed down. Airbags went off in both."], ["Over here! They need help!", "One person is hurt. The other driver says they're fine."], ["Watch the glass!", "There's glass and coolant all over that lane."]],
	"medical": [["Over here! They collapsed!", "It was about five minutes ago. They were talking, then went down."], ["Please hurry!", "They said they take medication, but I don't know which."]],
	"medical_overdose": [["Over here! They won't wake up!", "I found them like this. They were breathing, but really slowly."], ["They're turning blue!", "I saw foil next to them. I don't have any narcan."]],
	"gas_leak": [["I smell gas! Everybody back!", "You can hear it hissing from the line. The smell is strongest right there."], ["Don't start your car!", "I told the neighbors on both sides to leave."], ["They hit a gas line!", "A digging crew hit it about ten minutes ago. Nobody has shut it off."]],
}

const OUTFITS := [
	[Color("d9a520"), Color("2b3a55"), Color("3d2618"), Color("d2a07c")],
	[Color("1f5f4a"), Color("7a6a50"), Color("1c1410"), Color("8a5a3c")],
	[Color("a52a2a"), Color("27303f"), Color("b98b4e"), Color("e8bfa0")],
	[Color("2a5d8f"), Color("3b3d42"), Color("1c1410"), Color("b27a55")],
	[Color("6a4a86"), Color("2e3544"), Color("6e4526"), Color("e8bfa0")],
]

const RIBBON_SHADER := "shader_type spatial;
render_mode unshaded, cull_disabled, blend_mix, depth_draw_never, shadows_disabled;
uniform float trim_m = 0.0;
void fragment() {
	if (UV.x < trim_m) { discard; }
	float side = abs(UV.y - 0.5) * 2.0;
	float chevron = smoothstep(0.62, 0.78, fract((UV.x + side * 1.6 - TIME * 9.0) / 9.0));
	ALBEDO = mix(vec3(0.08, 0.80, 1.0), vec3(0.75, 1.0, 1.0), chevron);
	ALPHA = (0.36 + 0.34 * chevron) * (1.0 - smoothstep(0.82, 1.0, side)) * smoothstep(trim_m, trim_m + 6.0, UV.x);
}"


class StreetEdge:
	var a: int
	var b: int
	var pts: PackedVector2Array
	var cum: PackedFloat32Array
	var length: float
	var cost: float                       # routing cost per metre
	var street: String
	var half: float
	var walk: float
	var rect: Rect2
	var main := false                     # reachable from Station 9


class SceneNPC:
	var role := ""                        # "patient" or "bystander"
	var root: Node3D
	var limbs: Dictionary = {}
	var pose := "stand"
	var phase := 0.0
	var profile := ""
	var stage := 0                        # patient: 0 found, 1 assessed, 2 treated. bystander: times interviewed
	var line := ""
	var info := ""
	var label: Label3D
	var ring: MeshInstance3D
	var ring_mat: StandardMaterial3D
	var base_yaw := 0.0
	var grounded := false


var world_data: WorldData
var active_call: Dictionary = {}
var elapsed_sec: float = 0.0
var arrived: bool = false
var call_idx: int = -1                    # position of the last random callout in get_all_calls()
var incident_root: Node3D
var fire_light: OmniLight3D
var route_mesh_inst: MeshInstance3D
## False when another system (the minimap's road chevrons) draws the route. Takes effect at once and survives reroutes.
var ribbon_enabled: bool = true:
	set(v):
		ribbon_enabled = v
		if not v:
			_free_route_ribbon()
## Live shift: tones out a random call after a quiet spell. Off by default; manual dispatch always works.
var auto_dispatch_enabled: bool = false
var auto_dispatch_interval_range := Vector2(75.0, 135.0)   # seconds between calls
## The rig whose departure ends turnout time. Without one, the tracked actor is used.
var turnout_unit: Node3D
var reroute_count: int = 0
var graph_build_ms: float = 0.0
var last_route_ms: float = 0.0

var _auto_left: float = -1.0             # < 0: pick a new interval on the next idle tick
var _turnout_s: float = 0.0
var _turnout_running: bool = false
var _flicker_t: float = 0.0
var _clock: float = 0.0
var _actor_pos := STATION_EXIT
var _rng := RandomNumberGenerator.new()
var _bag: PackedInt32Array = PackedInt32Array()
var _catalog: Array[Dictionary] = []
var _landmarks: Array[Dictionary] = []

var _nodes: PackedVector2Array = PackedVector2Array()
var _adj: Array[PackedInt32Array] = []
var _edges: Array[StreetEdge] = []
var _node_grid: Dictionary = {}
var _proj_cache: Dictionary = {}

var _route_pts := PackedVector2Array()
var _route_cum := PackedFloat32Array()
var _route_turns: Array = []
var _route_progress: float = 0.0
var _route_lateral: float = 0.0
var _reroute_clock: float = -100.0
var _reroute_from := Vector2.ZERO
var _ribbon_mat: ShaderMaterial

var _npcs: Array[SceneNPC] = []
var _strobe_light: OmniLight3D
var _pulse_ring: MeshInstance3D
var _pulse_mat: StandardMaterial3D
var _soft_tex: GradientTexture2D


func setup(wd: WorldData) -> void:
	world_data = wd
	_rng.randomize()
	_bag.clear()
	_proj_cache.clear()
	_catalog.clear()
	_landmarks.clear()
	if world_data == null:
		return
	_build_street_graph()
	_build_catalog()


# =============================================================================
# CALL CATALOG
# =============================================================================

## The curated real-address FMA 09 incidents. Entries are copies, safe to modify.
func get_call_catalog() -> Array[Dictionary]:
	return _catalog.duplicate(true)


## The world_data.dispatch_targets landmarks, in the same shape as the catalog.
func get_landmark_calls() -> Array[Dictionary]:
	return _landmarks.duplicate(true)


func get_all_calls() -> Array[Dictionary]:
	var out := get_call_catalog()
	out.append_array(get_landmark_calls())
	return out


func _build_catalog() -> void:
	for src: Dictionary in CATALOG:
		var c := _complete_call(src)
		c["eta_min"] = compute_street_route(_xz(STATION_EXIT), Vector2(c["x"], c["z"]))["eta_min"]
		_catalog.append(c)
	for i in range(world_data.dispatch_targets.size()):
		var t: Dictionary = (world_data.dispatch_targets[i] as Dictionary).duplicate(true)
		t["id"] = "landmark_%02d" % i
		t["call_type"] = _landmark_call_type(str(t["name"]), str(t["category"]))
		t["address"] = str(t["name"])
		var scene: Array = LANDMARK_SCENES.get(str(t["name"]), [])
		if not scene.is_empty():
			t["scene_x"] = scene[0][0]
			t["scene_z"] = scene[0][1]
			t["bystander_spots"] = scene.slice(1)
		t["notes"] = "%s. Verify the address with BOEC on arrival." % str(t["category"])
		_landmarks.append(_complete_call(t))


func _landmark_call_type(nm: String, category: String) -> String:
	if category.begins_with("Fuel"):
		return "gas_leak"
	if category.begins_with("Life Safety") or nm.begins_with("Mt. Tabor"):
		return "medical"
	if nm.begins_with("Coe Circle"):
		return "mvc"
	return "commercial_fire"


## Copy of `src` with every catalog key present. Only x and z are required.
func _complete_call(src: Dictionary) -> Dictionary:
	var c := src.duplicate(true)
	var x := float(c.get("x", 0.0))
	var z := float(c.get("z", 0.0))
	var ct := str(c.get("call_type", "commercial_fire"))
	if not CALL_TYPES.has(ct):
		ct = "commercial_fire"
	var spec: Dictionary = CALL_TYPES[ct]
	c["x"] = x
	c["z"] = z
	c["y"] = float(c["y"]) if c.has("y") else world_data.sample_height(x, z)
	c["scene_x"] = float(c.get("scene_x", x))      # where patients, cones and beacons go
	c["scene_z"] = float(c.get("scene_z", z))
	c["call_type"] = ct
	c["category_group"] = spec["group"]
	c["type_label"] = spec["label"]
	c["title"] = str(c.get("title", spec["title"]))
	c["address"] = str(c.get("address", c.get("name", world_data.find_nearest_street(x, z))))
	c["box"] = str(c.get("box", world_data.find_fire_block(x, z)))
	c["agencies"] = PackedStringArray(c.get("agencies", spec["agencies"]))
	c["notes"] = str(c.get("notes", ""))
	c["category"] = str(c.get("category", spec["category"]))
	c["name"] = str(c.get("name", "%s — %s" % [c["title"], c["address"]]))
	c["id"] = str(c.get("id", "custom_%d_%d" % [roundi(x), roundi(z)]))
	c["eta_min"] = float(c.get("eta_min", 0.0))
	return c


# =============================================================================
# DISPATCH
# =============================================================================

## Random callout: every catalog incident and landmark comes up once before any repeats.
func trigger_next_callout() -> Dictionary:
	if world_data == null or _catalog.is_empty():
		return {}
	var total := _catalog.size() + _landmarks.size()
	if _bag.is_empty():
		for i in range(total):
			_bag.append(i)
		for i in range(total - 1, 0, -1):
			var j := _rng.randi_range(0, i)
			var tmp := _bag[i]
			_bag[i] = _bag[j]
			_bag[j] = tmp
		if _bag[total - 1] == call_idx:
			_bag[total - 1] = _bag[0]
			_bag[0] = call_idx
	call_idx = _bag[_bag.size() - 1]
	_bag.resize(_bag.size() - 1)
	var c := _catalog[call_idx] if call_idx < _catalog.size() else _landmarks[call_idx - _catalog.size()]
	return dispatch_custom_call(c, _actor_pos)


func dispatch_custom_call(call_dict: Dictionary, from_pos: Vector3 = Vector3(-22.2, 48.7, -4.55)) -> Dictionary:
	if world_data == null or not (call_dict.has("x") and call_dict.has("z")):
		push_warning("DispatchManager: a call needs x and z, and setup() must run first")
		return {}
	_clear_scene()
	_actor_pos = from_pos
	active_call = _complete_call(call_dict)
	_auto_left = -1.0
	_turnout_s = 0.0
	_turnout_running = is_in_quarters(_turnout_pos())
	active_call["from_quarters"] = _turnout_running
	elapsed_sec = 0.0
	arrived = false
	reroute_count = 0
	_apply_route(compute_street_route(_xz(from_pos), _incident_xz()), true)
	_spawn_incident_fx(active_call)
	_build_route_ribbon(active_call)
	call_activated.emit(active_call)
	return active_call


func clear_callout() -> void:
	var had := not active_call.is_empty()
	active_call = {}
	_auto_left = -1.0
	_turnout_running = false
	arrived = false
	_route_pts = PackedVector2Array()
	_route_cum = PackedFloat32Array()
	_route_turns = []
	_clear_scene()
	if had:
		callout_cleared.emit()


# --- LIVE SHIFT AUTO-DISPATCH & TURNOUT CLOCK ---

func set_auto_dispatch_enabled(on: bool) -> void:
	if on == auto_dispatch_enabled:
		return
	auto_dispatch_enabled = on
	_auto_left = -1.0
	auto_dispatch_changed.emit(on)


## Call every frame while no menu is open. Counts down only between calls, and only while the player is in
## quarters or inside FMA 09. Returns true on the frame it tones out a call.
func tick_shift_auto_dispatch(delta: float, actor_pos: Vector3, in_quarters: bool) -> bool:
	if not auto_dispatch_enabled:
		return false
	if not active_call.is_empty():
		_auto_left = -1.0
		return false
	if not in_quarters and not FMA09_BOUNDS.has_point(_xz(actor_pos)):
		return false
	if _auto_left < 0.0:
		var lo := maxf(1.0, minf(auto_dispatch_interval_range.x, auto_dispatch_interval_range.y))
		_auto_left = _rng.randf_range(lo, maxf(lo, maxf(auto_dispatch_interval_range.x, auto_dispatch_interval_range.y)))
	_auto_left -= delta
	if _auto_left > 0.0:
		return false
	_auto_left = -1.0
	_actor_pos = actor_pos
	return not trigger_next_callout().is_empty()


## Seconds from the alarm until Engine 9 cleared the apron: live while it is still in quarters, then frozen
## until the next alarm. 0 when the rig was already out when the tones dropped.
func get_turnout_elapsed_s() -> float:
	return _turnout_s


func is_turnout_running() -> bool:
	return _turnout_running


## True inside Station 9 or on its apron.
static func is_in_quarters(pos: Vector3) -> bool:
	return QUARTERS.has_point(_xz(pos))


func _turnout_pos() -> Vector3:
	return turnout_unit.global_position if is_instance_valid(turnout_unit) else _actor_pos


func set_actor_pos(pos: Vector3) -> void:
	_actor_pos = pos


func _clear_scene() -> void:
	_npcs.clear()
	fire_light = null
	_strobe_light = null
	_pulse_ring = null
	_pulse_mat = null
	if incident_root:
		incident_root.queue_free()
		incident_root = null
	_free_route_ribbon()


func _incident_xz() -> Vector2:
	return Vector2(float(active_call["x"]), float(active_call["z"]))


static func _xz(p: Vector3) -> Vector2:
	return Vector2(p.x, p.z)


func update_tracking(delta: float, actor_pos: Vector3) -> Dictionary:
	_clock += delta
	_actor_pos = actor_pos
	if active_call.is_empty():
		return {}
	if _turnout_running:
		_turnout_s += delta
		if not is_in_quarters(_turnout_pos()):
			_turnout_running = false
			turnout_completed.emit(_turnout_s)
	_flicker_t += delta
	var dist := _xz(actor_pos).distance_to(_incident_xz())
	_animate_scene(delta, dist)
	if not arrived:
		elapsed_sec += delta
		arrived = dist < ARRIVE_RADIUS_M
	return {
		"name": active_call["name"],
		"category": active_call["category"],
		"dist_m": dist,
		"elapsed_sec": elapsed_sec,
		"eta_min": active_call["eta_min"],
		"arrived": arrived,
		"call_type": active_call["call_type"],
		"address": active_call["address"],
		"agencies": active_call["agencies"],
	}


# =============================================================================
# STREET GRAPH
# =============================================================================

static func street_display_name(osm_name: String) -> String:
	var s := osm_name
	if "Chávez" in s or "Chavez" in s:
		return ("NE" if s.begins_with("Northeast") else "SE") + " Cesar E Chavez Blvd"
	for pair: Array in [["Southeast ", "SE "], ["Northeast ", "NE "], ["East ", "E "], [" Avenue", " Ave"], [" Street", " St"],
			[" Boulevard", " Blvd"], [" Drive", " Dr"], [" Place", " Pl"], [" Road", " Rd"]]:
		s = s.replace(pair[0], pair[1])
	return s


## Street identity without the SE/NE prefix: Chavez and Glisan keep one identity across Burnside.
static func _street_key(nm: String) -> String:
	var sp := nm.find(" ")
	return nm.substr(sp + 1) if sp > 0 and sp <= 2 else nm


func _build_street_graph() -> void:
	var t0 := Time.get_ticks_usec()
	_nodes = PackedVector2Array()
	_adj.clear()
	_edges.clear()
	_node_grid.clear()

	# 1. Centerlines. traffic_lanes only contribute what the curated streets do not already cover.
	var lines: Array[Dictionary] = []
	for row: Array in STREETS:
		var pts := PackedVector2Array()
		for p: Array in row[3]:
			pts.append(Vector2(p[0], p[1]))
		lines.append(_make_line(row[0], row[1], row[2], pts))
	var curated := lines.size()
	for lane: Dictionary in world_data.traffic_lanes:
		var nm := street_display_name(str(lane.get("name", "")))
		var hw := str(lane.get("hw", "tertiary"))
		var half := 7.0 if hw == "primary" else (6.2 if hw == "secondary" else 5.4)
		var pts := PackedVector2Array()
		for p: Array in lane.get("pts", []):
			pts.append(Vector2(float(p[0]), float(p[1])))
		for run: PackedVector2Array in _uncovered_runs(pts, _street_key(nm), lines, curated):
			lines.append(_make_line(nm, half, half + 2.1, run))

	# 2. Intersections: true crossings first so they own their node, then endpoints onto other streets.
	var cuts: Array = []
	for i in range(lines.size()):
		cuts.append([])
	for i in range(lines.size()):
		for j in range(i + 1, lines.size()):
			if (lines[i]["rect"] as Rect2).intersects(lines[j]["rect"]):
				_cut_crossings(lines[i], lines[j], cuts[i], cuts[j])
	for i in range(lines.size()):
		var pts: PackedVector2Array = lines[i]["pts"]
		for e in [0, pts.size() - 1]:
			var end_arc: float = 0.0 if e == 0 else float(lines[i]["len"])
			var best := NODE_SNAP_M
			var hit := {}
			var hit_j := -1
			for j in range(lines.size()):
				if j == i or not (lines[j]["rect"] as Rect2).has_point(pts[e]):
					continue
				var pr := _project_polyline(pts[e], lines[j]["pts"], lines[j]["cum"])
				if float(pr["dist"]) < best:
					best = pr["dist"]
					hit = pr
					hit_j = j
			var node := _node_at(hit["pos"] if hit_j >= 0 else pts[e])
			if hit_j >= 0:
				(cuts[hit_j] as Array).append([float(hit["arc"]), node])
			(cuts[i] as Array).append([end_arc, node])

	# 3. Edges between consecutive cuts.
	for i in range(lines.size()):
		var cl: Array = cuts[i]
		cl.sort_custom(func(p: Array, q: Array) -> bool: return p[0] < q[0])
		for k in range(cl.size() - 1):
			if cl[k][1] != cl[k + 1][1]:
				_add_edge(lines[i], cl[k][0], cl[k + 1][0], cl[k][1], cl[k + 1][1])
	_bridge_street_gaps()
	_mark_main_network()
	graph_build_ms = float(Time.get_ticks_usec() - t0) / 1000.0


func _make_line(nm: String, half: float, walk: float, pts: PackedVector2Array) -> Dictionary:
	var cum := _cumulative(pts)
	return {"name": nm, "half": half, "walk": walk, "pts": pts, "cum": cum, "len": cum[cum.size() - 1],
		"rect": _bounds(pts).grow(NODE_SNAP_M)}


static func _bounds(pts: PackedVector2Array) -> Rect2:
	var r := Rect2(pts[0], Vector2.ZERO)
	for p in pts:
		r = r.expand(p)
	return r


static func _cumulative(pts: PackedVector2Array) -> PackedFloat32Array:
	var cum := PackedFloat32Array()
	cum.resize(pts.size())
	for i in range(1, pts.size()):
		cum[i] = cum[i - 1] + pts[i - 1].distance_to(pts[i])
	return cum


## Pieces of a lane not already covered by a curated street of the same name. One covered point is kept at each
## end so the piece still joins that street.
func _uncovered_runs(pts: PackedVector2Array, key: String, lines: Array[Dictionary], curated: int) -> Array[PackedVector2Array]:
	var runs: Array[PackedVector2Array] = []
	if pts.size() < 2:
		return runs
	var covered: Array[bool] = []
	for p in pts:
		var c := false
		for k in range(curated):
			if _street_key(lines[k]["name"]) == key and (lines[k]["rect"] as Rect2).has_point(p) \
					and float(_project_polyline(p, lines[k]["pts"], lines[k]["cum"])["dist"]) < NODE_SNAP_M:
				c = true
				break
		covered.append(c)
	var run := PackedVector2Array()
	for i in range(pts.size()):
		if covered[i]:
			if run.size() > 0 and not covered[i - 1]:
				run.append(pts[i])
				runs.append(run)
			run = PackedVector2Array([pts[i]])
		else:
			run.append(pts[i])
	if run.size() >= 2:
		runs.append(run)
	return runs


func _cut_crossings(la: Dictionary, lb: Dictionary, ca: Array, cb: Array) -> void:
	var pa: PackedVector2Array = la["pts"]
	var pb: PackedVector2Array = lb["pts"]
	var ra: Rect2 = la["rect"]
	var rb: Rect2 = lb["rect"]
	for i in range(pa.size() - 1):
		var sa := Rect2(pa[i], Vector2.ZERO).expand(pa[i + 1]).grow(0.5)
		if not sa.intersects(rb):
			continue
		for j in range(pb.size() - 1):
			if not sa.intersects(Rect2(pb[j], Vector2.ZERO).expand(pb[j + 1]).grow(0.5)):
				continue
			var x: Variant = Geometry2D.segment_intersects_segment(pa[i], pa[i + 1], pb[j], pb[j + 1])
			if x != null and ra.has_point(x):
				var node := _node_at(x)
				ca.append([float(la["cum"][i]) + pa[i].distance_to(x), node])
				cb.append([float(lb["cum"][j]) + pb[j].distance_to(x), node])


## Existing node within NODE_SNAP_M of p, or a new one.
func _node_at(p: Vector2) -> int:
	var cell := Vector2i((p / NODE_SNAP_M).floor())
	var best := -1
	var best_d := NODE_SNAP_M
	for cx in range(cell.x - 1, cell.x + 2):
		for cy in range(cell.y - 1, cell.y + 2):
			for n: int in _node_grid.get(Vector2i(cx, cy), []):
				var d := _nodes[n].distance_to(p)
				if d < best_d:
					best_d = d
					best = n
	if best >= 0:
		return best
	_nodes.append(p)
	_adj.append(PackedInt32Array())
	if not _node_grid.has(cell):
		_node_grid[cell] = []
	(_node_grid[cell] as Array).append(_nodes.size() - 1)
	return _nodes.size() - 1


func _add_edge(line: Dictionary, arc0: float, arc1: float, a: int, b: int) -> void:
	var pts := PackedVector2Array([_nodes[a]])
	var src: PackedVector2Array = line["pts"]
	var cum: PackedFloat32Array = line["cum"]
	for i in range(src.size()):
		# Vertices beside a shared node would only add a kink where the node was snapped.
		if cum[i] > arc0 + 4.0 and cum[i] < arc1 - 4.0:
			pts.append(src[i])
	pts.append(_nodes[b])
	var e := StreetEdge.new()
	e.a = a
	e.b = b
	e.pts = pts
	e.cum = _cumulative(pts)
	e.length = e.cum[e.cum.size() - 1]
	e.street = line["name"]
	e.half = line["half"]
	e.cost = RESIDENTIAL_COST if e.half < 5.0 else 1.0
	e.walk = line["walk"]
	e.rect = _bounds(pts)
	_edges.append(e)
	_adj[a].append(_edges.size() - 1)
	_adj[b].append(_edges.size() - 1)


## OSM extracts drop short pieces of a street. Join dead ends of one street that face each other across a gap.
func _bridge_street_gaps() -> void:
	var ends: Array = []                  # [node, outward direction, edge]
	for n in range(_nodes.size()):
		if _adj[n].size() == 1:
			var e := _edges[_adj[n][0]]
			var last := e.pts.size() - 1
			var out := (e.pts[0] - e.pts[1]) if e.a == n else (e.pts[last] - e.pts[last - 1])
			ends.append([n, out.normalized(), e])
	var pairs: Array = []
	for i in range(ends.size()):
		for j in range(i + 1, ends.size()):
			var ei: StreetEdge = ends[i][2]
			var ej: StreetEdge = ends[j][2]
			if _street_key(ei.street) != _street_key(ej.street):
				continue
			var gap: Vector2 = _nodes[ends[j][0]] - _nodes[ends[i][0]]
			var d := gap.length()
			if d > GAP_BRIDGE_M or d < 0.1:
				continue
			var dir := gap / d
			if dir.dot(ends[i][1]) > 0.7 and dir.dot(ends[j][1]) < -0.7:
				pairs.append([d, ends[i][0], ends[j][0], ei])
	pairs.sort_custom(func(p: Array, q: Array) -> bool: return p[0] < q[0])
	var used := {}
	for p: Array in pairs:
		if used.has(p[1]) or used.has(p[2]):
			continue
		used[p[1]] = true
		used[p[2]] = true
		var e: StreetEdge = p[3]
		_add_edge(_make_line(e.street, e.half, e.walk, PackedVector2Array([_nodes[p[1]], _nodes[p[2]]])), 0.0, p[0], p[1], p[2])


func _mark_main_network() -> void:
	var start := 0
	var best := INF
	for n in range(_nodes.size()):
		if not _adj[n].is_empty() and _nodes[n].distance_to(_xz(STATION_EXIT)) < best:
			best = _nodes[n].distance_to(_xz(STATION_EXIT))
			start = n
	var seen := {start: true}
	var stack: Array[int] = [start]
	while not stack.is_empty():
		var n: int = stack.pop_back()
		for ei in _adj[n]:
			var e := _edges[ei]
			e.main = true
			var o := e.b if e.a == n else e.a
			if not seen.has(o):
				seen[o] = true
				stack.append(o)


func get_graph_stats() -> Dictionary:
	var main_edges := 0
	var metres := 0.0
	for e in _edges:
		if e.main:
			main_edges += 1
			metres += e.length
	return {"nodes": _nodes.size(), "edges": _edges.size(), "main_edges": main_edges, "main_km": metres / 1000.0, "build_ms": graph_build_ms}


# =============================================================================
# ROUTER
# =============================================================================

static func _project_polyline(p: Vector2, pts: PackedVector2Array, cum: PackedFloat32Array) -> Dictionary:
	var best := INF
	var pos := pts[0]
	var arc := 0.0
	for i in range(pts.size() - 1):
		var q := Geometry2D.get_closest_point_to_segment(p, pts[i], pts[i + 1])
		var d := p.distance_squared_to(q)
		if d < best:
			best = d
			pos = q
			arc = cum[i] + pts[i].distance_to(q)
	return {"dist": sqrt(best), "pos": pos, "arc": arc}


static func _rect_distance(r: Rect2, p: Vector2) -> float:
	return p.distance_to(p.clamp(r.position, r.end))


## Nearest point on the connected street network: {edge, pos, arc, dist}.
func _nearest_street_point(p: Vector2) -> Dictionary:
	var best := {"edge": -1, "dist": INF}
	for i in range(_edges.size()):
		var e := _edges[i]
		if not e.main or _rect_distance(e.rect, p) >= float(best["dist"]):
			continue
		var pr := _project_polyline(p, e.pts, e.cum)
		if float(pr["dist"]) < float(best["dist"]):
			best = pr
			best["edge"] = i
	return best


## Dijkstra from a point part-way along an edge. Stops early once `goal` (from _nearest_street_point) is settled.
func _dijkstra(start: Dictionary, goal: Dictionary = {}) -> Dictionary:
	var cost := PackedFloat32Array()
	cost.resize(_nodes.size())
	cost.fill(INF)
	var metres := cost.duplicate()
	var via := PackedInt32Array()
	via.resize(_nodes.size())
	via.fill(-1)
	# Queue kept sorted by negated cost, so the nearest node is always popped off the back.
	var keys := PackedFloat32Array()
	var vals := PackedInt32Array()
	var se := _edges[start["edge"]]
	for s: Array in [[se.a, float(start["arc"])], [se.b, se.length - float(start["arc"])]]:
		var sc: float = s[1] * se.cost
		cost[s[0]] = sc
		metres[s[0]] = s[1]
		var k := keys.bsearch(-sc)
		keys.insert(k, -sc)
		vals.insert(k, s[0])
	while not keys.is_empty():
		var top := keys.size() - 1
		var c := -keys[top]
		var n := vals[top]
		keys.resize(top)
		vals.resize(top)
		if c > cost[n]:
			continue
		if not goal.is_empty() and c >= minf(_goal_cost(cost, goal, true), _goal_cost(cost, goal, false)):
			break
		for ei in _adj[n]:
			var e := _edges[ei]
			var o := e.b if e.a == n else e.a
			var nc := c + e.length * e.cost
			if nc < cost[o] - 0.001:
				cost[o] = nc
				metres[o] = metres[n] + e.length
				via[o] = ei
				var k := keys.bsearch(-nc)
				keys.insert(k, -nc)
				vals.insert(k, o)
	return {"cost": cost, "metres": metres, "via": via}


## Cost of reaching a point on an edge by entering from its a end or its b end.
func _goal_cost(cost: PackedFloat32Array, goal: Dictionary, from_a: bool) -> float:
	var e := _edges[goal["edge"]]
	var arc := float(goal["arc"])
	return cost[e.a] + arc * e.cost if from_a else cost[e.b] + (e.length - arc) * e.cost


## Points of an edge strictly between two arc positions, in travel order.
static func _edge_slice(e: StreetEdge, from_arc: float, to_arc: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for i in range(e.pts.size()):
		if e.cum[i] > minf(from_arc, to_arc) + 0.01 and e.cum[i] < maxf(from_arc, to_arc) - 0.01:
			out.append(e.pts[i])
	if from_arc > to_arc:
		out.reverse()
	return out


## Street route, preferring arterials over residential blocks: {path: [[x, z]...], dist_m, eta_min, turns: [{pos, maneuver, street, cum_m}...]}.
func compute_street_route(from_xz: Vector2, to_xz: Vector2) -> Dictionary:
	var t0 := Time.get_ticks_usec()
	var pts := PackedVector2Array([from_xz])
	var names := PackedStringArray()      # street travelled to reach pts[i + 1]
	var s := _nearest_street_point(from_xz)
	var g := _nearest_street_point(to_xz)
	if int(s["edge"]) < 0 or int(g["edge"]) < 0:
		_push_point(pts, names, to_xz, "")
		return _finish_route(pts, names, t0)

	var se := _edges[s["edge"]]
	var ge := _edges[g["edge"]]
	_push_point(pts, names, s["pos"], se.street)
	if se == ge:
		for p in _edge_slice(se, s["arc"], g["arc"]):
			_push_point(pts, names, p, se.street)
	else:
		var sp := _dijkstra(s, g)
		var cost: PackedFloat32Array = sp["cost"]
		var via: PackedInt32Array = sp["via"]
		var from_a := _goal_cost(cost, g, true) <= _goal_cost(cost, g, false)
		var n := ge.a if from_a else ge.b
		var chain: Array = []             # [edge, entered from a]
		while via[n] >= 0:
			var e := _edges[via[n]]
			chain.push_front([e, e.b == n])
			n = e.a if e.b == n else e.b
		for p in _edge_slice(se, s["arc"], 0.0 if n == se.a and cost[n] <= float(s["arc"]) * se.cost + 0.01 else se.length):
			_push_point(pts, names, p, se.street)
		_push_point(pts, names, _nodes[n], se.street)
		for c: Array in chain:
			var e: StreetEdge = c[0]
			for i in range(1, e.pts.size()):
				_push_point(pts, names, e.pts[i if c[1] else e.pts.size() - 1 - i], e.street)
		for p in _edge_slice(ge, 0.0 if from_a else ge.length, g["arc"]):
			_push_point(pts, names, p, ge.street)
	_push_point(pts, names, g["pos"], ge.street)
	_push_point(pts, names, to_xz, ge.street)
	return _finish_route(pts, names, t0)


static func _push_point(pts: PackedVector2Array, names: PackedStringArray, p: Vector2, street: String) -> void:
	if pts[pts.size() - 1].distance_to(p) >= 0.5:
		pts.append(p)
		names.append(street)


func _finish_route(pts: PackedVector2Array, names: PackedStringArray, t0: int) -> Dictionary:
	if pts.size() < 2:
		pts.append(pts[0] + Vector2(0.01, 0.0))
		names.append("")
	var cum := _cumulative(pts)
	var total := cum[cum.size() - 1]
	var path: Array = []
	for p in pts:
		path.append([p.x, p.y])
	var turns := _compute_turns(pts, cum, names)
	last_route_ms = float(Time.get_ticks_usec() - t0) / 1000.0
	return {"path": path, "dist_m": total, "eta_min": total / (RESPONSE_MPS * 60.0) + TURNOUT_MIN, "turns": turns}


static func _point_at(pts: PackedVector2Array, cum: PackedFloat32Array, arc: float) -> Vector2:
	var i := clampi(cum.bsearch(arc), 1, pts.size() - 1)
	var seg := cum[i] - cum[i - 1]
	return pts[i - 1].lerp(pts[i], clampf((arc - cum[i - 1]) / seg, 0.0, 1.0) if seg > 0.001 else 0.0)


func _compute_turns(pts: PackedVector2Array, cum: PackedFloat32Array, names: PackedStringArray) -> Array:
	var turns: Array = []
	var total := cum[cum.size() - 1]
	var last := pts.size() - 1
	var tail_arc := cum[last - 1] if total - cum[last - 1] < SHORT_TAIL_M else INF
	# Vertices that bend or change street. Ones closer together than a junction is wide are a single maneuver.
	var groups: Array = []
	for i in range(1, last):
		if cum[i] >= tail_arc - 0.01:
			break
		if absf(_bend_deg(pts, cum, cum[i], cum[i])) <= TURN_ANGLE_DEG and _street_key(names[i]) == _street_key(names[i - 1]):
			continue
		if not groups.is_empty() and cum[i] - cum[groups[-1][1]] < 22.0:
			groups[-1][1] = i
		else:
			groups.append([i, i])
	for g: Array in groups:
		var i0: int = g[0]
		var i1: int = g[1]
		var bend := _bend_deg(pts, cum, cum[i0], cum[i1])
		var street := names[i1]
		var renamed := _street_key(street) != _street_key(names[i0 - 1])
		if renamed and absf(bend) <= TURN_ANGLE_DEG:
			bend = _bend_deg(pts, cum, cum[i0], cum[i1], 40.0)     # sweeping ramps and circles
		if absf(bend) <= TURN_ANGLE_DEG and not renamed:
			continue
		var m := "STRAIGHT"
		if absf(bend) > TURN_ANGLE_DEG:
			m = ("SLIGHT_" if absf(bend) < 50.0 else "") + ("RIGHT" if bend > 0.0 else "LEFT")
		if i1 == last - 1:
			street = "Incident Access"    # long final leg off the street network
		turns.append({"pos": pts[i0], "maneuver": m, "street": street, "cum_m": cum[i0]})
	turns.append({"pos": pts[last], "maneuver": "ARRIVE", "street": names[names.size() - 1], "cum_m": total})
	return turns


## Heading change across [arc0, arc1] in degrees, clockwise (right) positive.
func _bend_deg(pts: PackedVector2Array, cum: PackedFloat32Array, arc0: float, arc1: float, window: float = TURN_WINDOW_M) -> float:
	var total := cum[cum.size() - 1]
	var into := _point_at(pts, cum, arc0) - _point_at(pts, cum, maxf(arc0 - window, 0.0))
	var out := _point_at(pts, cum, minf(arc1 + window, total)) - _point_at(pts, cum, arc1)
	return rad_to_deg(into.angle_to(out))


## Driving distance from one point to many, using a single search. Used by the CAD menu.
func compute_street_distances(from_xz: Vector2, targets: PackedVector2Array) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	var s := _nearest_street_point(from_xz)
	if int(s["edge"]) < 0:
		for t in targets:
			out.append(from_xz.distance_to(t))
		return out
	var sp := _dijkstra(s)
	var cost: PackedFloat32Array = sp["cost"]
	var metres: PackedFloat32Array = sp["metres"]
	for t in targets:
		if not _proj_cache.has(t):
			_proj_cache[t] = _nearest_street_point(t)
		var g: Dictionary = _proj_cache[t]
		var e := _edges[g["edge"]]
		var along := metres[e.a] + float(g["arc"]) if _goal_cost(cost, g, true) <= _goal_cost(cost, g, false) \
				else metres[e.b] + e.length - float(g["arc"])
		if int(g["edge"]) == int(s["edge"]):
			along = absf(float(g["arc"]) - float(s["arc"]))
		out.append(float(s["dist"]) + along + float(g["dist"]))
	return out


# =============================================================================
# LIVE GPS GUIDANCE
# =============================================================================

func _apply_route(route: Dictionary, initial: bool) -> void:
	active_call["path"] = route["path"]
	active_call["turns"] = route["turns"]
	active_call["dist_m"] = route["dist_m"]
	if initial:
		active_call["eta_min"] = route["eta_min"]      # the "optimal ETA" stays the one from dispatch
	_route_pts = PackedVector2Array()
	for p: Array in route["path"]:
		_route_pts.append(Vector2(p[0], p[1]))
	_route_cum = _cumulative(_route_pts)
	_route_turns = route["turns"]
	_route_progress = 0.0
	_route_lateral = 0.0
	_reroute_clock = _clock
	_reroute_from = _route_pts[0]


## Turn-by-turn state for the driver. heading_rad is Godot Y-yaw (0 = north). Re-routes after leaving the route.
func get_gps_guidance(actor_pos: Vector3, heading_rad: float) -> Dictionary:
	if active_call.is_empty() or _route_pts.size() < 2:
		return {"active": false, "arrived": false, "remaining_path": PackedVector2Array()}
	var p := _xz(actor_pos)
	_track_progress(p)
	if _route_lateral > REROUTE_OFF_M and not arrived and _clock - _reroute_clock >= REROUTE_COOLDOWN_S \
			and p.distance_to(_reroute_from) > REROUTE_MOVE_M:
		_apply_route(compute_street_route(p, _incident_xz()), false)
		_build_route_ribbon(active_call)
		reroute_count += 1
	if _ribbon_mat:
		_ribbon_mat.set_shader_parameter("trim_m", maxf(_route_progress - 2.0, 0.0))

	var total := _route_cum[_route_cum.size() - 1]
	var remaining := total - _route_progress + _route_lateral
	var on_scene := arrived or p.distance_to(_incident_xz()) < ARRIVE_RADIUS_M
	var turn: Dictionary = _route_turns[-1]
	for t: Dictionary in _route_turns:
		if float(t["cum_m"]) > _route_progress + 4.0:
			turn = t
			break
	var turn_pos: Vector2 = turn["pos"]
	var to_turn := turn_pos - p
	var rem := PackedVector2Array([p])
	if _route_lateral > 2.0:
		rem.append(_point_at(_route_pts, _route_cum, _route_progress))
	for i in range(_route_pts.size()):
		if _route_cum[i] > _route_progress + 0.5:
			rem.append(_route_pts[i])
	return {
		"active": true,
		"arrived": on_scene,
		"next_maneuver": "ARRIVE" if on_scene else turn["maneuver"],
		"next_street": turn["street"],
		"next_turn_pos": turn_pos,
		"turn_bearing_deg": rad_to_deg(Vector2(-sin(heading_rad), -cos(heading_rad)).angle_to(to_turn)),
		"dist_to_turn_m": maxf(float(turn["cum_m"]) - _route_progress, 0.0) + _route_lateral,
		"remaining_m": remaining,
		"eta_sec": 0.0 if on_scene else remaining / RESPONSE_MPS,
		"remaining_path": rem,
		"address": active_call["address"],
		"title": active_call["title"],
		"call_type": active_call["call_type"],
		"agencies": active_call["agencies"],
		"rerouted": reroute_count,
	}


## Advance along the route. Looks near the current position first so parallel legs cannot steal the match.
func _track_progress(p: Vector2) -> void:
	for whole in [false, true]:
		var best := INF
		var best_arc := _route_progress
		for i in range(_route_pts.size() - 1):
			if not whole and (_route_cum[i + 1] < _route_progress - 30.0 or _route_cum[i] > _route_progress + 150.0):
				continue
			var q := Geometry2D.get_closest_point_to_segment(p, _route_pts[i], _route_pts[i + 1])
			var d := p.distance_to(q)
			if d < best:
				best = d
				best_arc = _route_cum[i] + _route_pts[i].distance_to(q)
		_route_lateral = best
		if best < 25.0 or whole:
			_route_progress = best_arc
			return


# =============================================================================
# 3D ROUTE RIBBON
# =============================================================================

func _free_route_ribbon() -> void:
	_ribbon_mat = null
	if route_mesh_inst:
		route_mesh_inst.queue_free()
		route_mesh_inst = null


func _build_route_ribbon(call: Dictionary) -> void:
	_free_route_ribbon()
	if not ribbon_enabled:
		return
	var raw: Array = call.get("path", [])
	if raw.size() < 2 or world_data == null:
		return
	# Resample so the ribbon follows the terrain on long straight blocks.
	var pts := PackedVector2Array()
	for i in range(raw.size()):
		var p := Vector2(raw[i][0], raw[i][1])
		if i > 0:
			var prev := pts[pts.size() - 1]
			var steps := maxi(1, ceili(prev.distance_to(p) / 10.0))
			for k in range(1, steps):
				pts.append(prev.lerp(p, float(k) / float(steps)))
		pts.append(p)
	var cum := _cumulative(pts)
	var verts := PackedVector3Array()
	var uvs := PackedVector2Array()
	var idx := PackedInt32Array()
	for i in range(pts.size()):
		var dir := pts[mini(i + 1, pts.size() - 1)] - pts[maxi(i - 1, 0)]
		dir = dir.normalized() if dir.length_squared() > 1e-6 else Vector2.RIGHT
		var side := Vector2(-dir.y, dir.x) * 0.9
		var y := world_data.sample_height(pts[i].x, pts[i].y) + 0.48
		verts.append(Vector3(pts[i].x - side.x, y, pts[i].y - side.y))
		verts.append(Vector3(pts[i].x + side.x, y, pts[i].y + side.y))
		uvs.append(Vector2(cum[i], 0.0))
		uvs.append(Vector2(cum[i], 1.0))
		if i > 0:
			var b := i * 2
			idx.append_array([b - 2, b - 1, b + 1, b - 2, b + 1, b])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)

	var sh := Shader.new()
	sh.code = RIBBON_SHADER
	_ribbon_mat = ShaderMaterial.new()
	_ribbon_mat.shader = sh
	route_mesh_inst = MeshInstance3D.new()
	route_mesh_inst.name = "ActiveDispatchRoute"
	route_mesh_inst.mesh = mesh
	route_mesh_inst.layers = 8            # not drawn in the 220 m mirrors
	route_mesh_inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	route_mesh_inst.material_override = _ribbon_mat
	add_child(route_mesh_inst)


# =============================================================================
# INCIDENT VISUALS
# =============================================================================

func _spawn_incident_fx(call: Dictionary) -> void:
	incident_root = Node3D.new()
	incident_root.name = "ActiveIncidentFX"
	var burning := str(call["category_group"]) == "FIRE"
	var hazard := Vector2(call["x"], call["z"]) if burning else Vector2(call["scene_x"], call["scene_z"])
	incident_root.position = Vector3(hazard.x, world_data.sample_height(hazard.x, hazard.y), hazard.y)
	add_child(incident_root)

	var street := _nearest_street_point(hazard)
	var ct := str(call["call_type"])
	match ct:
		"structure_fire", "commercial_fire":
			_add_fire(1.0)
			_add_fire_beacon(Vector2(call["scene_x"], call["scene_z"]) - hazard)
		"car_fire":
			_add_car(0, Vector2.ZERO, _street_yaw(street))
			_add_fire(0.42)
		"gas_leak":
			_add_gas_plume()
			_add_cones(hazard, street)
			_add_strobe(Color(1.0, 0.62, 0.08))
		_:
			# "mvc" and "car_into_building" get their wrecks from VehicleCrashPhysics, so no cars are added here
			var amber := str(call["category_group"]) == "CRASH"
			_add_pulse(Color(1.0, 0.66, 0.12) if amber else Color(0.25, 0.62, 1.0))
	_spawn_scene_npcs(call, hazard, street)


func _street_yaw(street: Dictionary) -> float:
	if int(street["edge"]) < 0:
		return 0.0
	var t := _street_tangent(street)
	return atan2(t.x, t.y)


func _street_tangent(street: Dictionary) -> Vector2:
	var e := _edges[street["edge"]]
	var a := _point_at(e.pts, e.cum, maxf(float(street["arc"]) - 3.0, 0.0))
	var b := _point_at(e.pts, e.cum, minf(float(street["arc"]) + 3.0, e.length))
	return (b - a).normalized()


func _soft_particle_texture() -> GradientTexture2D:
	if _soft_tex == null:
		var g := Gradient.new()
		g.offsets = PackedFloat32Array([0.0, 0.45, 1.0])
		g.colors = PackedColorArray([Color(1, 1, 1, 1), Color(1, 1, 1, 0.55), Color(1, 1, 1, 0)])
		_soft_tex = GradientTexture2D.new()
		_soft_tex.gradient = g
		_soft_tex.fill = GradientTexture2D.FILL_RADIAL
		_soft_tex.fill_from = Vector2(0.5, 0.5)
		_soft_tex.fill_to = Vector2(1.0, 0.5)
		_soft_tex.width = 64
		_soft_tex.height = 64
	return _soft_tex


## Billboard particle plume. `colors` fade over each particle's life.
func _add_plume(nm: String, amount: int, lifetime: float, radius: float, speed: Vector2, size: Vector2, grow: float,
		drift: Vector3, colors: PackedColorArray, additive: bool, y: float, height: float) -> void:
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = radius
	pm.direction = Vector3.UP
	pm.spread = 14.0
	pm.initial_velocity_min = speed.x
	pm.initial_velocity_max = speed.y
	pm.gravity = drift
	pm.angle_max = 360.0
	pm.scale_min = size.x
	pm.scale_max = size.y
	var curve := Curve.new()
	curve.max_value = maxf(grow, 1.0)
	curve.add_point(Vector2(0.0, 1.0))
	curve.add_point(Vector2(1.0, grow))
	var ct := CurveTexture.new()
	ct.curve = curve
	pm.scale_curve = ct
	var g := Gradient.new()
	var offs := PackedFloat32Array()
	for i in range(colors.size()):
		offs.append(float(i) / float(colors.size() - 1))
	g.offsets = offs
	g.colors = colors
	var gt := GradientTexture1D.new()
	gt.gradient = g
	pm.color_ramp = gt

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD if additive else BaseMaterial3D.BLEND_MODE_MIX
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	mat.billboard_keep_scale = true
	mat.vertex_color_use_as_albedo = true
	mat.albedo_texture = _soft_particle_texture()
	var quad := QuadMesh.new()
	quad.material = mat

	var p := GPUParticles3D.new()
	p.name = nm
	p.amount = amount
	p.lifetime = lifetime
	p.preprocess = lifetime * 0.6
	p.process_material = pm
	p.draw_pass_1 = quad
	p.position.y = y
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.visibility_aabb = AABB(Vector3(-height * 0.35, -2.0, -height * 0.35), Vector3(height * 0.7, height, height * 0.7))
	incident_root.add_child(p)


func _add_fire(s: float) -> void:
	_add_plume("Flames", int(110.0 * sqrt(s)), 1.15, 2.4 * s, Vector2(3.0, 6.5) * s, Vector2(1.6, 3.2) * s, 0.35, Vector3(0.0, 2.0 * s, 0.0),
		PackedColorArray([Color(1.0, 0.86, 0.45, 0.9), Color(1.0, 0.45, 0.08, 0.8), Color(0.7, 0.12, 0.02, 0.0)]), true, 1.4 * s + 0.3, 24.0 * s)
	_add_plume("SmokeColumn", int(120.0 * sqrt(s)), 6.0 * sqrt(s), 2.4 * s, Vector2(7.0, 12.0) * sqrt(s), Vector2(3.5, 7.0) * s, 2.6, Vector3(0.5, 0.5, -0.25),
		PackedColorArray([Color(0.10, 0.09, 0.09, 0.0), Color(0.09, 0.09, 0.10, 0.62), Color(0.17, 0.18, 0.19, 0.38), Color(0.3, 0.31, 0.32, 0.0)]), false, 4.5 * s, 130.0 * s)
	fire_light = OmniLight3D.new()
	fire_light.name = "FireGlow"
	fire_light.position.y = 5.0 * s + 1.0
	fire_light.light_color = Color(1.0, 0.42, 0.10)
	fire_light.omni_range = 46.0 * sqrt(s)
	fire_light.shadow_enabled = false
	fire_light.set_meta("base_energy", 18.0 * s)
	fire_light.light_energy = 18.0 * s
	incident_root.add_child(fire_light)


func _add_gas_plume() -> void:
	_add_plume("GasVapor", 70, 2.8, 0.35, Vector2(2.6, 4.6), Vector2(0.7, 1.4), 3.2, Vector3(0.5, 0.25, -0.2),
		PackedColorArray([Color(0.92, 1.0, 0.90, 0.34), Color(0.78, 0.98, 0.76, 0.20), Color(0.80, 1.0, 0.82, 0.0)]), false, 0.25, 18.0)


func _add_cones(hazard: Vector2, street: Dictionary) -> void:
	var sc: PackedScene = load(CONE_MODEL) as PackedScene if ResourceLoader.exists(CONE_MODEL) else null
	# Full ring for a break in the roadway, street-side arc when the leak is against a building.
	var out := Vector2(0.0, 1.0)
	var arc := TAU * 6.0 / 7.0
	if int(street["edge"]) >= 0 and float(street["dist"]) > _edges[street["edge"]].half:
		out = (street["pos"] - hazard).normalized()
		arc = deg_to_rad(170.0)
	for i in range(7):
		var d := out.rotated(lerpf(-arc * 0.5, arc * 0.5, float(i) / 6.0)) * 4.6
		var cone: Node3D
		if sc != null:
			cone = sc.instantiate() as Node3D
		else:
			var cyl := CylinderMesh.new()
			cyl.top_radius = 0.03
			cyl.bottom_radius = 0.17
			cyl.height = 0.72
			cyl.material = _flat_material(Color(1.0, 0.72, 0.05))
			var mi := MeshInstance3D.new()
			mi.mesh = cyl
			mi.position.y = 0.36
			cone = Node3D.new()
			cone.add_child(mi)
		cone.name = "CautionCone%d" % i
		cone.position = Vector3(d.x, _ground_offset(hazard + d), d.y)
		incident_root.add_child(cone)


func _add_strobe(col: Color) -> void:
	var sph := SphereMesh.new()
	sph.radius = 0.13
	sph.height = 0.26
	sph.radial_segments = 12
	sph.rings = 6
	var mat := _flat_material(col)
	mat.emission_enabled = true
	mat.emission = col
	mat.emission_energy_multiplier = 3.0
	sph.material = mat
	var mi := MeshInstance3D.new()
	mi.name = "WarningStrobe"
	mi.mesh = sph
	mi.position = Vector3(0.0, 1.1, 0.0)
	incident_root.add_child(mi)
	_strobe_light = OmniLight3D.new()
	_strobe_light.name = "WarningStrobeLight"
	_strobe_light.light_color = col
	_strobe_light.omni_range = 11.0
	_strobe_light.light_energy = 0.0
	_strobe_light.position = Vector3(0.0, 1.5, 0.0)
	incident_root.add_child(_strobe_light)


func _add_pulse(col: Color) -> void:
	_pulse_mat = _flat_material(col)
	_pulse_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_pulse_ring = MeshInstance3D.new()
	_pulse_ring.name = "SceneLocatorPulse"
	_pulse_ring.mesh = _ring_mesh()
	_pulse_ring.material_override = _pulse_mat
	_pulse_ring.position.y = 0.3
	_pulse_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	incident_root.add_child(_pulse_ring)
	_add_beam(Color(col.r, col.g, col.b, 0.10), 30.0, 0.5)


## Structure fires: a faint ring on the pavement at the scene and a 14 m glow over the fire that fades out upward.
func _add_fire_beacon(scene_offset: Vector2) -> void:
	var ring_mat := _flat_material(Color(1.0, 0.34, 0.10, 0.30))
	ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	var ring := MeshInstance3D.new()
	ring.name = "FireSceneRing"
	ring.mesh = _ring_mesh()
	ring.material_override = ring_mat
	ring.scale = Vector3(2.6, 0.5, 2.6)
	ring.position = Vector3(scene_offset.x,
		_ground_offset(Vector2(incident_root.position.x, incident_root.position.z) + scene_offset) + 0.12, scene_offset.y)
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	incident_root.add_child(ring)

	var fade := Gradient.new()
	fade.set_color(0, Color(1.0, 1.0, 1.0, 0.0))
	fade.set_color(1, Color.WHITE)
	var tex := GradientTexture2D.new()
	tex.gradient = fade
	tex.width = 4
	tex.height = 64
	tex.fill_from = Vector2.ZERO
	tex.fill_to = Vector2(0.0, 0.5)           # the side of a CylinderMesh uses the upper half of the texture
	var mat := _flat_material(Color(1.0, 0.30, 0.08, 0.07))
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.albedo_texture = tex
	var cyl := CylinderMesh.new()
	cyl.top_radius = 2.4
	cyl.bottom_radius = 1.6
	cyl.height = 14.0
	cyl.radial_segments = 16
	cyl.rings = 1
	cyl.cap_top = false
	cyl.cap_bottom = false
	cyl.material = mat
	var glow := MeshInstance3D.new()
	glow.name = "FireBeaconGlow"
	glow.mesh = cyl
	glow.position.y = 7.0
	glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	incident_root.add_child(glow)


func _add_beam(col: Color, height: float, radius: float) -> void:
	var cyl := CylinderMesh.new()
	cyl.top_radius = radius * 0.4
	cyl.bottom_radius = radius
	cyl.height = height
	cyl.radial_segments = 16
	cyl.rings = 1
	var mat := _flat_material(col)
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	cyl.material = mat
	var beam := MeshInstance3D.new()
	beam.name = "LocatorBeam"
	beam.mesh = cyl
	beam.position.y = height * 0.5
	beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	incident_root.add_child(beam)


func _add_car(i: int, offset: Vector2, yaw: float) -> void:
	if not ResourceLoader.exists(CAR_MODELS[i]):
		return
	var car := (load(CAR_MODELS[i]) as PackedScene).instantiate() as Node3D
	var body := StaticBody3D.new()
	body.name = "IncidentVehicle%d" % i
	body.collision_layer = 4              # vehicle hulls
	body.collision_mask = 0
	var box := BoxShape3D.new()
	box.size = Vector3(1.8, 1.4, 4.5)
	var cs := CollisionShape3D.new()
	cs.shape = box
	cs.position.y = 0.75
	body.add_child(car)
	body.add_child(cs)
	body.position = Vector3(offset.x, _ground_offset(Vector2(incident_root.position.x, incident_root.position.z) + offset), offset.y)
	body.rotation.y = yaw
	incident_root.add_child(body)


func _flat_material(col: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = col
	return m


func _ring_mesh() -> TorusMesh:
	var t := TorusMesh.new()
	t.inner_radius = 0.92
	t.outer_radius = 1.0
	t.rings = 32
	t.ring_segments = 6
	return t


## Terrain height at p relative to incident_root.
func _ground_offset(p: Vector2) -> float:
	return world_data.sample_height(p.x, p.y) - incident_root.position.y


# =============================================================================
# SCENE PATIENT & BYSTANDERS
# =============================================================================

func _spawn_scene_npcs(call: Dictionary, hazard: Vector2, street: Dictionary) -> void:
	var ct := str(call["call_type"])
	var taken: Array[Vector2] = [hazard]
	if ct in ["medical", "medical_overdose", "mvc", "car_into_building"]:
		var key := str(call.get("patient", {"medical": "cardiac", "medical_overdose": "overdose", "mvc": "trauma_mvc"}.get(ct, "trauma_driver")))
		if not PATIENTS.has(key):
			key = "cardiac"
		var at := hazard
		if (ct == "mvc" or ct == "car_into_building") and int(street["edge"]) >= 0:
			# On the sidewalk beside the crash, clear of both vehicles.
			var e := _edges[street["edge"]]
			var side: Vector2 = (hazard - street["pos"]).normalized()
			at = street["pos"] + side * e.walk + _street_tangent(street) * 4.2
		taken.append(at)
		_add_npc("patient", at, hazard, key, [])
		_npcs[-1].root.rotation.y = _street_yaw(street)      # lies along the sidewalk, not across it
	var lines: Array = BYSTANDER_LINES[ct]
	var spots: Array[Vector2] = []
	for p: Array in call.get("bystander_spots", []):
		if spots.size() < lines.size():
			spots.append(Vector2(p[0], p[1]))
	if spots.is_empty():
		spots = _bystander_spots(hazard, taken, lines.size(), _edges[street["edge"]].street if int(street["edge"]) >= 0 else "")
	for i in range(spots.size()):
		_add_npc("bystander", spots[i], hazard, "", lines[i])


## Spots 6-12 m from the hazard, off every roadway and as close as possible to the sidewalk line of `street`.
func _bystander_spots(hazard: Vector2, taken: Array[Vector2], count: int, street: String) -> Array[Vector2]:
	var near: Array = []                  # [a, b, roadway half, sidewalk offset, on the incident's street]
	for e in _edges:
		if _rect_distance(e.rect, hazard) > 40.0:
			continue
		for i in range(e.pts.size() - 1):
			if hazard.distance_to(Geometry2D.get_closest_point_to_segment(hazard, e.pts[i], e.pts[i + 1])) < 40.0:
				near.append([e.pts[i], e.pts[i + 1], e.half, e.walk, e.street == street])
	var options: Array = []
	for r: float in [6.6, 7.6, 8.6, 9.6, 10.6, 11.6]:
		for k in range(48):
			var p := hazard + Vector2.from_angle(TAU * float(k) / 48.0) * r
			var clear := INF
			var d_street := INF
			var walk := 0.0
			var crosses := false
			for s: Array in near:
				var d := p.distance_to(Geometry2D.get_closest_point_to_segment(p, s[0], s[1]))
				clear = minf(clear, d - float(s[2]))
				if s[4] and d < d_street:
					d_street = d
					walk = s[3]
				if Geometry2D.segment_intersects_segment(p, hazard, s[0], s[1]) != null:
					crosses = true
			if clear > 0.9:
				# Past the sidewalk line lies a building, so stepping that way costs more.
				var off_walk := 0.0
				if d_street < INF:
					off_walk = (d_street - walk) * 4.0 if d_street > walk else (walk - d_street) * 1.5
				options.append([off_walk + (6.0 if crosses else 0.0) + absf(r - 8.6) * 0.15, p])
	options.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	var out: Array[Vector2] = []
	for spacing: float in [2.6, 1.5]:
		for o: Array in options:
			if out.size() >= count:
				return out
			var ok := true
			for q in taken + out:
				if q.distance_to(o[1]) < spacing:
					ok = false
					break
			if ok:
				out.append(o[1])
	return out


func _add_npc(role: String, at: Vector2, hazard: Vector2, profile: String, lines: Array) -> void:
	var n := SceneNPC.new()
	n.role = role
	n.phase = float(_npcs.size()) * 1.7
	n.root = Node3D.new()
	n.root.name = "ScenePatient" if role == "patient" else "SceneBystander%d" % _npcs.size()
	n.root.position = Vector3(at.x - hazard.x, _ground_offset(at) + 0.14, at.y - hazard.y)
	incident_root.add_child(n.root)
	var body := _make_person(n, OUTFITS[(_npcs.size() + int(absf(hazard.x))) % OUTFITS.size()])
	n.root.add_child(body)
	n.limbs["root"] = body

	n.label = Label3D.new()
	n.label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	n.label.pixel_size = 0.0055
	n.label.font_size = 40
	n.label.outline_size = 12
	n.label.outline_modulate = Color(0.02, 0.04, 0.07, 0.95)
	n.label.visibility_range_end = 48.0
	n.root.add_child(n.label)

	if role == "patient":
		n.profile = profile
		n.pose = PATIENTS[profile]["pose"]
		n.label.position.y = 1.55
		n.ring_mat = _flat_material(Color(1.0, 0.2, 0.15))
		n.ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		n.ring = MeshInstance3D.new()
		n.ring.name = "TriageIndicator"
		n.ring.mesh = _ring_mesh()
		n.ring.material_override = n.ring_mat
		n.ring.position.y = 0.06
		n.ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		n.root.add_child(n.ring)
		_refresh_patient_label(n)
	else:
		n.line = lines[0]
		n.info = lines[1]
		# The first one waves the crew in, the others point at the scene.
		var waving := true
		for o in _npcs:
			if o.role == "bystander":
				waving = false
		n.pose = "wave" if waving else "point"
		n.label.text = n.line
		n.label.modulate = Color(1.0, 0.93, 0.62)
		n.label.position.y = 2.12
		var d := hazard - at
		n.base_yaw = atan2(-d.x, -d.y)
		body.rotation.y = n.base_yaw
	_npcs.append(n)
	_pose_npc(n)


## Articulated pedestrian, or a capsule figure with the same limb names if the model is missing.
func _make_person(n: SceneNPC, outfit: Array) -> Node3D:
	var body: Node3D
	if ResourceLoader.exists(PED_MODEL):
		body = (load(PED_MODEL) as PackedScene).instantiate() as Node3D
		for nm: String in ["Backpack", "Beanie", "Hair_Long" if int(n.phase) % 2 == 0 else "Hair_Short"]:
			var extra := body.find_child(nm, true, false)
			if extra != null:
				extra.get_parent().remove_child(extra)
				extra.free()
		var tints := {"Jacket": outfit[0], "Pants": outfit[1], "Hair": outfit[2], "Skin": outfit[3]}
		for node in body.find_children("*", "MeshInstance3D", true, false):
			var mi := node as MeshInstance3D
			mi.visibility_range_end = 210.0
			mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			for s in range(mi.mesh.get_surface_count()):
				var base := mi.mesh.surface_get_material(s) as StandardMaterial3D
				if base != null and tints.has(base.resource_name):
					var m := base.duplicate() as StandardMaterial3D
					m.albedo_color = tints[base.resource_name]
					mi.set_surface_override_material(s, m)
	else:
		body = _capsule_person(outfit)
	for nm: String in ["Head", "Body", "Arm_L", "Arm_R", "Forearm_L", "Forearm_R", "Leg_L", "Leg_R", "Shin_L", "Shin_R"]:
		var limb := body.find_child(nm, true, false) as Node3D
		if limb != null:
			n.limbs[nm] = limb
	return body


func _capsule_person(outfit: Array) -> Node3D:
	var body := Node3D.new()
	# [name, parent, pivot, radius, length, mesh centre, colour]
	for p: Array in [
			["Body", "", Vector3.ZERO, 0.19, 0.66, Vector3(0.0, 1.16, 0.0), outfit[0]],
			["Head", "", Vector3(0.0, 1.50, 0.0), 0.11, 0.27, Vector3(0.0, 0.13, 0.0), outfit[3]],
			["Arm_L", "", Vector3(-0.205, 1.40, 0.0), 0.055, 0.32, Vector3(0.0, -0.14, 0.0), outfit[0]],
			["Arm_R", "", Vector3(0.205, 1.40, 0.0), 0.055, 0.32, Vector3(0.0, -0.14, 0.0), outfit[0]],
			["Forearm_L", "Arm_L", Vector3(0.0, -0.275, 0.0), 0.045, 0.32, Vector3(0.0, -0.15, 0.0), outfit[3]],
			["Forearm_R", "Arm_R", Vector3(0.0, -0.275, 0.0), 0.045, 0.32, Vector3(0.0, -0.15, 0.0), outfit[3]],
			["Leg_L", "", Vector3(-0.10, HIP_Y, 0.0), 0.08, 0.46, Vector3(0.0, -0.21, 0.0), outfit[1]],
			["Leg_R", "", Vector3(0.10, HIP_Y, 0.0), 0.08, 0.46, Vector3(0.0, -0.21, 0.0), outfit[1]],
			["Shin_L", "Leg_L", Vector3(0.0, -0.42, 0.0), 0.07, 0.48, Vector3(0.0, -0.22, 0.0), outfit[1]],
			["Shin_R", "Leg_R", Vector3(0.0, -0.42, 0.0), 0.07, 0.48, Vector3(0.0, -0.22, 0.0), outfit[1]]]:
		var cap := CapsuleMesh.new()
		cap.radius = p[3]
		cap.height = p[4]
		cap.radial_segments = 12
		cap.rings = 4
		var mat := StandardMaterial3D.new()
		mat.albedo_color = p[6]
		mat.roughness = 0.85
		cap.material = mat
		var mi := MeshInstance3D.new()
		mi.mesh = cap
		mi.position = p[5]
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var pivot := Node3D.new()
		pivot.name = p[0]
		pivot.position = p[2]
		pivot.add_child(mi)
		var parent: Node3D = body if p[1] == "" else body.find_child(p[1], true, false)
		parent.add_child(pivot)
	return body


func _limb_rot(n: SceneNPC, nm: String, rot: Vector3) -> void:
	if n.limbs.has(nm):
		(n.limbs[nm] as Node3D).rotation = rot


func _pose_npc(n: SceneNPC) -> void:
	var t := _flicker_t + n.phase
	var body: Node3D = n.limbs["root"]
	if n.role == "patient":
		var prof: Dictionary = PATIENTS[n.profile]
		var rate := float(prof["v1"]["rr"]) if n.stage >= 2 else float(prof["breaths"])
		var breath := 0.5 - 0.5 * cos(t * TAU * rate / 60.0)
		if n.limbs.has("Body"):
			(n.limbs["Body"] as Node3D).scale = Vector3(1.0 + breath * 0.02, 1.0, 1.0 + breath * 0.085)
		if n.pose == "supine":
			body.rotation = Vector3(PI * 0.5, 0.0, 0.0)
			body.position = Vector3(0.0, 0.13, -0.85)
			_limb_rot(n, "Arm_L", Vector3(0.05, 0.0, -0.38))
			_limb_rot(n, "Arm_R", Vector3(0.05, 0.0, 0.24))
			_limb_rot(n, "Forearm_R", Vector3(0.55, 0.0, 0.0))
			_limb_rot(n, "Leg_L", Vector3(0.0, 0.0, -0.10))
			_limb_rot(n, "Leg_R", Vector3(0.14, 0.0, 0.07))
			_limb_rot(n, "Shin_R", Vector3(-0.28, 0.0, 0.0))
			_limb_rot(n, "Head", Vector3(0.0, 0.22 + 0.08 * sin(t * 0.5) * float(n.stage >= 2), 0.0))
		else:
			body.rotation = Vector3.ZERO
			body.position = Vector3(0.0, 0.11 - HIP_Y, 0.0)
			_limb_rot(n, "Leg_L", Vector3(1.50, 0.0, -0.12))
			_limb_rot(n, "Leg_R", Vector3(1.86, 0.0, 0.10))
			_limb_rot(n, "Shin_R", Vector3(-0.72, 0.0, 0.0))
			_limb_rot(n, "Arm_L", Vector3(0.72 + breath * 0.05, 0.0, -0.10))
			_limb_rot(n, "Arm_R", Vector3(0.72 + breath * 0.05, 0.0, 0.10))
			_limb_rot(n, "Forearm_L", Vector3(1.05, 0.0, 0.0))
			_limb_rot(n, "Forearm_R", Vector3(1.25, 0.0, 0.0))
			_limb_rot(n, "Head", Vector3(-0.24 + breath * 0.10, 0.12 * sin(t * 0.6), 0.0))
		return

	var calm := 0.35 if n.stage > 0 else 1.0
	body.position.y = absf(sin(t * 2.6)) * 0.018 * calm
	if n.pose == "wave":
		# Face the arriving crew and wave overhead.
		var to := _actor_pos - n.root.global_position if n.root.is_inside_tree() else Vector3.FORWARD
		var yaw := atan2(-to.x, -to.z) if Vector2(to.x, to.z).length() > 1.0 else body.rotation.y
		body.rotation.y = lerp_angle(body.rotation.y, yaw, 0.08)
		var s := sin(t * 7.0)
		_limb_rot(n, "Arm_R", Vector3(0.0, 0.0, 2.55 + s * 0.20 * calm))
		_limb_rot(n, "Forearm_R", Vector3(0.0, 0.0, s * 0.55 * calm))
		_limb_rot(n, "Arm_L", Vector3(0.10, 0.0, -0.35 - 0.10 * s))
		_limb_rot(n, "Forearm_L", Vector3(0.50, 0.0, 0.0))
		_limb_rot(n, "Head", Vector3(0.05, 0.08 * sin(t * 1.1), 0.0))
	else:
		# Face the scene, jab a pointing arm at it, and glance back to the crew.
		body.rotation.y = n.base_yaw + 0.10 * sin(t * 0.7)
		_limb_rot(n, "Arm_R", Vector3(1.42 + 0.14 * sin(t * 4.2) * calm, 0.0, 0.10))
		_limb_rot(n, "Forearm_R", Vector3(0.10, 0.0, 0.0))
		_limb_rot(n, "Arm_L", Vector3(0.50, 0.0, -0.18))
		_limb_rot(n, "Forearm_L", Vector3(1.70, 0.0, 0.0))
		_limb_rot(n, "Head", Vector3(0.0, 0.75 * smoothstep(0.2, 0.9, sin(t * 0.9)), 0.0))


func _animate_scene(_delta: float, dist: float) -> void:
	if fire_light:
		var base: float = fire_light.get_meta("base_energy")
		fire_light.light_energy = base * (1.0 + 0.24 * sin(_flicker_t * 14.0) + 0.16 * cos(_flicker_t * 23.0))
	if _strobe_light:
		_strobe_light.light_energy = 3.2 if fmod(_flicker_t, 0.9) < 0.12 else 0.0
	if _pulse_ring:
		var ph := fmod(_flicker_t * 0.55, 1.0)
		_pulse_ring.scale = Vector3(lerpf(1.0, 4.5, ph), 1.0, lerpf(1.0, 4.5, ph))
		_pulse_mat.albedo_color.a = (1.0 - ph) * 0.65
	if dist > SCENE_ANIM_DIST:
		return
	for n in _npcs:
		if not n.grounded and dist < 60.0:
			_settle_on_ground(n)
		_pose_npc(n)
		if n.ring:
			var w := 0.5 + 0.5 * sin(_flicker_t * 5.0)
			n.ring.scale = Vector3(1.05 + 0.12 * w, 1.0, 1.05 + 0.12 * w)
			n.ring_mat.albedo_color.a = lerpf(0.35, 0.9, w)


## Once streamed ground collision exists near the scene, drop the figure onto the real sidewalk surface.
func _settle_on_ground(n: SceneNPC) -> void:
	if not n.root.is_inside_tree():
		return
	var at := n.root.global_position
	var q := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 1.2, at + Vector3.DOWN * 1.5, 1)
	var hit := get_world_3d().direct_space_state.intersect_ray(q)
	if not hit.is_empty():
		n.root.global_position.y = (hit["position"] as Vector3).y
		n.grounded = true


func _refresh_patient_label(n: SceneNPC) -> void:
	var prof: Dictionary = PATIENTS[n.profile]
	match n.stage:
		0:
			n.label.text = "[E] Assess Patient"
			n.label.modulate = Color(1.0, 0.55, 0.45)
		1:
			n.label.text = "%s\n[E] %s" % [_vitals_line(prof["v0"]), prof["treat_prompt"]]
			n.label.modulate = Color(1.0, 0.82, 0.35)
		_:
			n.label.text = "STABILIZED\n%s" % _vitals_line(prof["v1"])
			n.label.modulate = Color(0.45, 1.0, 0.65)
	var col: Color = [Color(1.0, 0.20, 0.15), Color(1.0, 0.72, 0.15), Color(0.25, 0.95, 0.50)][mini(n.stage, 2)]
	n.ring_mat.albedo_color = col


static func _vitals_line(v: Dictionary) -> String:
	return "BP %s  HR %d  RR %d  SpO2 %d%%  GCS %d" % [v["bp"], v["hr"], v["rr"], v["spo2"], v["gcs"]]


func _nearest_npc(player_pos: Vector3) -> SceneNPC:
	var best: SceneNPC = null
	var best_d := INTERACT_RADIUS_M
	for n in _npcs:
		var at := n.root.position + incident_root.position
		if absf(at.y - player_pos.y) > 4.0:
			continue
		var d := _xz(at).distance_to(_xz(player_pos))
		if d < best_d:
			best_d = d
			best = n
	return best


## Positions and roles of the people on scene: [{role, pos, pose, stage}...].
func get_scene_npcs() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for n in _npcs:
		out.append({"role": n.role, "pos": n.root.position + incident_root.position, "pose": n.pose, "stage": n.stage})
	return out


## {found, prompt, kind, dist_m, pos} for whoever is in reach. `found` is false when nobody is.
func get_scene_interact_prompt(player_pos: Vector3) -> Dictionary:
	var n := _nearest_npc(player_pos)
	if n == null:
		return {"found": false, "prompt": ""}
	var prompt := "[E] Talk to Witness"
	if n.role == "patient":
		prompt = ["[E] Assess Patient", "[E] %s" % PATIENTS[n.profile]["treat_prompt"], "[E] Recheck Vitals"][mini(n.stage, 2)]
	elif n.stage > 0:
		prompt = "[E] Ask Witness Again"
	var at := n.root.position + incident_root.position
	return {"found": true, "prompt": prompt, "kind": n.role, "dist_m": _xz(at).distance_to(_xz(player_pos)), "pos": at}


## Assess, then treat the patient, or interview a bystander. {ok, kind, title, message, vitals, stage, stabilized}.
func interact_scene_npc(player_pos: Vector3) -> Dictionary:
	var n := _nearest_npc(player_pos)
	if n == null:
		return {"ok": false, "message": ""}
	var res := {"ok": true, "kind": n.role, "call_type": active_call["call_type"], "address": active_call["address"]}
	if n.role == "patient":
		var prof: Dictionary = PATIENTS[n.profile]
		n.stage = mini(n.stage + 1, 3)
		res["title"] = prof["label"]
		res["vitals"] = (prof["v0"] if n.stage == 1 else prof["v1"]).duplicate()
		res["stabilized"] = n.stage >= 2
		match n.stage:
			1: res["message"] = "PATIENT: " + str(prof["assess"])
			2: res["message"] = "STABILIZED: " + str(prof["treat"])
			_: res["message"] = "Patient stable, ready for AMR. %s" % _vitals_line(prof["v1"])
		_refresh_patient_label(n)
	else:
		n.stage += 1
		res["title"] = "Witness size-up"
		res["vitals"] = {}
		res["stabilized"] = false
		res["message"] = "WITNESS: \"%s\"" % n.info
		n.label.text = n.info
	res["stage"] = n.stage
	scene_interaction.emit(res)
	return res
