import * as THREE from "three";
import { Sky } from "three/addons/objects/Sky.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";

// Exact Station 9 apron & street pad elevation constants matching FMA 09 world_data
const STREET_RISE = 0.06;
const STREET_X_MIN = -46.0;
const STREET_X_MAX = -26.0;
const STREET_Z_MIN = -45.5;
const STREET_Z_MAX = 40.5;
const STREET_END_BLEND = 3.0;
const STREET_EAST_BLEND = 2.5;
const STREET_WEST_BLEND = 1.5;

const PAD_RISE = 0.08;
const PAD_X_MIN = -46.0;
const PAD_X_MAX = 16.0;
const PAD_Z_MIN = -18.0;
const PAD_Z_MAX = 15.0;
const PAD_LIP = 1.0;
const ROAD_CLEARANCE_M = 0.24;
const INNER_BUILDINGS_HIDE_RADIUS = 390.0;

// Continuous OSM arterial centerlines covering FMA 09 (bridges fragments in traffic_lanes)
export const ARTERIAL_CORRIDORS = [
  { name: "SE Cesar E Chavez Blvd", hw: "primary", pts: [[-54.9, -1120.0], [-55.1, -969.1], [-44.3, -416.2], [-46.1, -357.1], [-46.5, -319.5], [-46.0, -288.7], [-45.7, -261.0], [-42.8, -227.0], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-35.6, 20.0], [-33.0, 140.0], [-29.8, 290.0], [-26.1, 460.0], [-22.0, 680.0]] },
  { name: "SE Hawthorne Blvd", hw: "secondary", pts: [[-1100.0, -159.0], [-811.1, -158.1], [-499.7, -157.6], [-180.0, -156.5], [-38.5, -156.0], [180.0, -155.2], [520.0, -154.3], [815.0, -153.0]] },
  { name: "SE Belmont St", hw: "secondary", pts: [[-1050.0, -644.0], [-887.5, -646.7], [-420.0, -645.2], [-91.9, -644.2], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [218.7, -659.2], [764.4, -656.9], [1050.0, -656.2]] },
  { name: "SE Division St", hw: "secondary", pts: [[-1050.0, 648.5], [-500.0, 650.0], [-49.0, 651.0], [193.3, 650.9], [227.0, 647.2], [247.2, 634.9], [271.3, 608.2], [294.5, 598.3], [600.0, 594.5], [1050.0, 591.7]] },
  { name: "SE Stark St", hw: "tertiary", pts: [[-1050.0, -964.0], [-664.8, -962.5], [-268.2, -961.8], [-55.0, -961.5], [98.0, -960.8], [550.0, -959.6], [1050.0, -958.4]] },
  { name: "SE 50th Ave", hw: "secondary", pts: [[842.5, -118.0], [864.0, 297.2], [868.7, 510.1], [873.9, 584.5], [886.5, 625.5], [885.8, 778.5], [884.9, 988.6]] },
  { name: "SE 30th Ave", hw: "tertiary", pts: [[-971.0, -952.0], [-972.2, -855.4], [-973.7, -653.2], [-972.0, -487.4], [-971.5, -170.0]] },
  { name: "SE Market St", hw: "residential", pts: [[-450.0, -17.1], [-180.0, -17.1], [-36.0, -17.1], [40.0, -17.1], [420.0, -17.1]] },
];

// Exact V16 Phase 3 + Fred Meyer shell-cut rects (world XZ [x0, z0, x1, z1]) matching portland_v16_hero_landmarks.gd
export const HERO_SHELL_CUTS = {
  v15_fred_meyer_hero: [-164.5, -323.0, -47.5, -161.8],
  v16_hero_chase_bank: [-26.5, -148.8, -3.3, -125.0],
  v16_hero_jiffy_lube: [-22.8, -192.2, -8.0, -167.7],
  v16_hero_hawthorne_theatre: [-79.8, -145.6, -47.6, -114.4],
  v16_hero_bagdad_theater: [-260.8, -148.8, -228.8, -95.0],
  v16_hero_powells_block: [-272.0, -211.5, -190.4, -166.9],
  v16_hero_nicks_rudys: [-231.5, -149.0, -176.7, -112.5],
  v16_hero_game_exchange: [-347.8, -197.8, -304.6, -165.8],
  v16_hero_toms_bar: [-56.4, 604.6, -34.2, 641.6],
  v16_hero_belmont_library: [-37.8, -533.5, -14.8, -498.7],
  v16_hero_gas_arco_belmont: [-81.6, -637.4, -56.8, -610.6],
  v16_hero_gas_shell_stark: [-110.2, -952.4, -76.2, -925.2],
  v16_hero_gas_76_division: [-59.4, 672.5, -37.0, 691.2],
  v16_hero_horse_brass: [512.0, -651.5, 548.5, -626.5],
  v16_hero_avalon_theatre: [-509.5, -690.0, -463.5, -654.0],
  v16_hero_movie_madness: [386.0, -651.4, 403.2, -611.8],
  v16_hero_hmart_belmont: [-666.0, -687.5, -603.5, -655.8],
  v16_hero_belmont_station: [487.2, -954.4, 504.6, -924.0],
  v16_hero_goodfoot_babydoll: [-1134.0, -1005.0, -1088.0, -972.0],
  v16_hero_laurelhurst_theater: [-1196.0, -1428.3, -1175.6, -1372.5],
  v16_hero_music_millennium: [-770.8, -1347.5, -740.2, -1322.8],
  // Wave 3D: Safeway Hawthorne, TaborSpace, All 10 FMA 09 Public Schools & 3 Grocery Anchors
  v16_hero_safeway_hawthorne: [-1230.0, -154.0, -1128.5, -81.0],
  v16_hero_taborspace: [1152.0, -725.5, 1204.5, -665.0],
  v16_hero_sunnyside_school: [-558.5, -503.0, -467.0, -417.0],
  v16_hero_richmond_school: [161.0, 403.0, 219.5, 498.0],
  v16_hero_glencoe_school: [856.0, -779.0, 919.0, -670.5],
  v16_hero_franklin_high: [[1133.5, 872.0, 1278.5, 1009.0], [1064.0, 972.0, 1134.0, 1009.0], [1261.0, 719.0, 1292.0, 797.0]],
  v16_hero_mt_tabor_middle: [1372.5, -1204.0, 1493.5, -1095.5],
  v16_hero_laurelhurst_school: [137.5, -2089.0, 258.5, -2024.5],
  v16_hero_hosford_middle: [-1243.0, 417.0, -1132.0, 541.0],
  v16_hero_atkinson_school: [1324.5, 596.0, 1463.5, 683.5],
  v16_hero_creston_school: [569.5, 1603.0, 716.5, 1717.5],
  v16_hero_davinci_school: [-1440.5, -1586.0, -1345.0, -1522.0],
  v16_hero_new_seasons_hawthorne: [90.0, -152.5, 157.5, -117.0],
  v16_hero_whole_foods_burnside: [-1161.5, -1436.5, -1110.5, -1370.0],
  v16_hero_safeway_powell: [-8.5, 1488.5, 69.5, 1552.5],
  // Wave 4: Complete SE Division St Corridor + TriMet FX2 BRT Stations
  v16_hero_div_salt_straw_block: [[-698.85, 616.0, -671.5, 640.2], [-667.5, 616.0, -633.8, 640.5], [-606.4, 609.2, -574.3, 640.4]],
  v16_hero_div_lauretta_block: [[-690.0, 657.0, -650.3, 681.8], [-632.8, 657.0, -604.4, 677.2], [-600.0, 670.2, -578.9, 684.1], [-559.8, 657.0, -543.0, 683.0]],
  v16_hero_div_bollywood_block: [[-950.6, 656.7, -888.4, 688.2], [-960.0, 620.5, -935.7, 638.9], [-879.1, 610.3, -846.9, 639.3]],
  v16_hero_div_crossing_32nd: [[-875.45, 656.5, -810.0, 680.5], [-791.85, 657.4, -775.95, 686.9], [-846.5, 615.9, -816.5, 639.3], [-802.2, 617.5, -786.81, 639.5], [-786.81, 619.3, -748.91, 640.5]],
  v16_hero_div_cibo_block: [[-454.0, 608.8, -421.6, 640.5], [-431.1, 657.4, -394.4, 681.8]],
  v16_hero_div_37th_plaza: [[-255.2, 576.5, -231.4, 640.6], [-232.0, 609.3, -205.6, 640.6]],
  v16_hero_div_reel_m_inn: [[-1438.9, 656.1, -1421.6, 687.1], [-1450.9, 665.4, -1441.3, 680.2], [-1413.9, 609.1, -1401.2, 639.5]],
  v16_hero_div_new_seasons_7corners: [-1888.8, 654.8, -1847.6, 733.6],
  v16_hero_div_woodsman_block: [[519.8, 554.4, 551.2, 585.8], [520.3, 606.3, 537.9, 626.0]],
  v16_hero_div_fx2_stations: [-540.0, 648.0, -540.0, 648.0],
  // Wave 5: Complete SE Hawthorne Blvd Remaining Historic Blocks (20th -> 51st)
  v16_hero_haw_apizza_porqueno: [[566.9, -182.8, 578.3, -165.2], [577.5, -185.3, 588.4, -165.2], [587.3, -200.3, 607.6, -165.1], [618.2, -182.25, 628.45, -165.75], [627.75, -191.55, 678.0, -165.15], [677.25, -196.1, 769.5, -164.4]],
  v16_hero_haw_spaceroom_quarterworld: [[727.2, -145.4, 746.3, -125.5], [741.3, -196.1, 769.7, -164.3], [849.7, -144.4, 881.6, -124.6], [784.2, -145.5, 816.0, -115.2], [784.7, -192.4, 815.3, -166.0], [815.9, -192.8, 846.3, -164.6]],
  v16_hero_haw_waffle_friedegg: [[-453.3, -196.95, -422.3, -168.25], [-423.1, -197.3, -406.7, -168.2], [-407.2, -210.6, -388.2, -168.1], [-403.3, -148.5, -387.9, -126.7], [-388.3, -148.1, -375.7, -122.2], [-375.9, -147.9, -367.5, -121.3], [-367.5, -148.3, -343.7, -117.1], [-331.6, -148.0, -303.7, -129.1], [-305.0, -148.0, -275.0, -117.0]],
  v16_hero_haw_cubo_bazi_32nd: [[-883.4, -148.3, -870.15, -132.45], [-853.75, -148.6, -832.85, -117.4], [-833.25, -148.55, -822.85, -117.4], [-805.4, -148.85, -769.8, -117.4], [-848.0, -190.35, -837.2, -170.15], [-834.45, -193.2, -819.85, -170.45], [-792.7, -186.0, -774.25, -177.35]],
  v16_hero_haw_common_grounds_43rd: [[317.1, -196.7, 336.9, -166.1], [345.6, -197.9, 357.4, -166.8], [358.4, -201.7, 368.1, -166.7], [374.5, -196.2, 386.5, -166.8], [387.8, -192.4, 401.6, -167.0], [330.7, -146.0, 346.9, -128.1]],
  v16_hero_haw_jam_22nd_gateway: [[-1646.8, -217.6, -1585.6, -170.8], [-1741.7, -150.5, -1713.2, -123.7], [-1698.2, -151.0, -1668.5, -127.3], [-1840.6, -161.3, -1814.7, -136.9]],
  // Wave 6: Belmont, Burnside, Glisan, Powell Gas Stations, Parks, Lone Fir & Providence Hospital (16 GLBs)
  v16_hero_belmont_firehouse: [-449.6, -637.8, -421.0, -626.0],
  v16_hero_belmont_33rd_row: [[-665.2, -639.6, -630.1, -619.8], [-629.9, -639.75, -613.7, -623.77], [-614.2, -637.1, -604.1, -607.6], [-604.1, -637.5, -590.8, -616.5], [-588.5, -637.5, -573.2, -615.0], [-604.6, -676.57, -573.2, -655.67]],
  v16_hero_belmont_42nd_44th: [[281.42, -650.8, 310.92, -619.4], [311.8, -651.0, 352.4, -615.9], [458.1, -651.1, 475.6, -632.3]],
  v16_hero_belmont_bare_bones: [[-1067.9, -635.9, -1050.9, -604.6], [-1066.5, -683.4, -1052.5, -653.8], [-1020.1, -682.2, -987.0, -656.9]],
  v16_hero_gas_astro_powell: [[-3.8, 1416.0, 10.7, 1458.2], [24.9, 1437.4, 30.5, 1445.3]],
  v16_hero_gas_chevron_powell: [[1472.7, 1431.0, 1484.9, 1447.2], [1464.8, 1418.2, 1471.9, 1423.3]],
  v16_hero_gas_76_burnside: [[-1794.0, -1334.8, -1762.3, -1323.6], [-1789.1, -1313.5, -1771.3, -1298.3]],
  v16_hero_gas_glisan_pair: [[1437.6, -1750.2, 1447.4, -1733.9], [1425.0, -1730.4, 1447.1, -1716.6], [1592.5, -1792.5, 1607.7, -1774.9], [1591.5, -1803.9, 1610.4, -1792.3]],
  v16_hero_east_burnside_tabor: [[1084.6, -1386.0, 1104.2, -1371.0], [1221.6, -1351.2, 1273.2, -1285.7]],
  v16_hero_burnside_22nd_25th: [[-1643.8, -1399.7, -1590.6, -1371.9], [-1518.9, -1396.6, -1505.6, -1372.0], [-1485.6, -1347.9, -1440.3, -1319.75], [-1425.95, -1347.9, -1394.45, -1319.99], [-1431.5, -1347.3, -1425.85, -1337.5]],
  v16_hero_28th_kens_laurelhurst_mkt: [[-1162.3, -1111.4, -1130.6, -1095.2], [-1160.8, -1350.2, -1136.65, -1287.6], [-771.3, -1402.75, -751.4, -1387.7]],
  v16_hero_mt_tabor_architecture: [[1934.6, -120.3, 1947.9, -103.0], [1639.8, -80.5, 1651.8, -68.3], [1811.9, -84.5, 1828.5, -69.3], [2036.2, -593.6, 2049.4, -579.6], [2070.3, -576.1, 2082.7, -566.6]],
  v16_hero_laurelhurst_park_hero: [-301.2, -1284.8, -282.0, -1275.6],
  v16_hero_lone_fir_cemetery: [-1594.2, -787.8, -1585.5, -780.8],
  v16_hero_plaid_pantries: [[880.8, 552.2, 900.2, 567.4], [-669.2, 1565.3, -649.1, 1581.5], [-1378.5, 607.7, -1364.6, 639.5], [-1199.8, -1731.7, -1182.1, -1717.7]],
  v16_hero_providence_hospital: [[592.3, -2004.9, 745.5, -1806.1], [745.5, -1971.6, 825.6, -1841.6], [825.6, -1914.8, 926.7, -1841.6], [777.8, -1841.6, 908.1, -1786.6]],
};

// Draw distance (m) of each instanced streetscape layer: [iPad / iPhone, desktop]
const STREET_RANGE = {
  streetlights: [440, 640], power_poles: [440, 640], wires: [320, 460], signal_gantries: [520, 760],
  signs_stop: [200, 300], signs_speed20: [200, 300], signs_streetname: [180, 280],
  bushes: [140, 230], hedges_boxwood: [140, 230], fences_cedar: [170, 280], curb_bins: [140, 230],
  parked_cars: [260, 420], lot_poles: [300, 460], hardware: [150, 240],
};
const TREE_CELL_M = 140;
const TREE_LOD_M = [150, 240];      // from here on a canopy is drawn with a third of its leaves, each larger [touch, desktop]
const SHADOW_REACH_M = 52;          // from the player to the far corner of the 68 m shadow box, which sits ahead of them
const STREET_CELL_M = 280;
const PROP_GRID_M = 16;
const COLLIDER_GRID_M = 32;
const COLLIDER_GRID_PAD_M = 4;      // largest radius resolveBuildingCollision() is asked for
const WALK_GRID_M = 32;
const WALK_EDGE_PAD_M = 0.04;
const HERO_STEP_UP_M = 0.42;
const ENTRY_RAMP_M = 1.35;

// Attachment heights on power_pole_pge.glb, from portland_utility_grid_and_downed_lines.gd
const POLE_CROSSARM_Y = 10.55;
const POLE_TRANSFORMER_Y = 8.9;
const POLE_STUMP_H = 0.55;
const WIRE_SEGMENTS = 8;
const WIRE_TIERS = [
  { y: 10.81, dx: [-0.85, 0, 0.85], sag: 0.42 },  // 12.4 kV primary
  { y: 9.43, dx: [-0.68, 0.68], sag: 0.54 },      // 120/240 V secondary
  { y: 7.55, dx: [0], sag: 0.68 },                // telecom
];
const WIRES_PER_SPAN = WIRE_TIERS.reduce((n, t) => n + t.dx.length, 0);
const STATION9_WIRE_CLEAR = [-46.5, -20.0, 17.5, 18.0];

const PARKED_CAR_NODES = [
  "ParkedCar_Subaru", "ParkedCar_Prius", "ParkedCar_CRV", "ParkedCar_Rivian",
  "ParkedCar_F150", "ParkedCar_ModelY", "ParkedCar_Cybertruck", "ParkedCar_Cybercab",
];
const PARKED_CAR_FLEET_IDS = [
  "v15_car_subaru_outback", "v15_car_toyota_prius", "v15_car_honda_crv", "v15_car_rivian_r1s",
  "v15_car_ford_f150", "v15_car_tesla_modely", "v15_car_tesla_cybertruck", "v15_car_tesla_cybercab",
];
// Linear RGB, the 16-colour palette of portland_parking_lots.gd
const PARKED_CAR_PAINTS = [
  [0.83, 0.85, 0.87], [0.51, 0.54, 0.59], [0.095, 0.18, 0.32], [0.028, 0.135, 0.052], [0.51, 0.014, 0.012], [0.012, 0.033, 0.148],
  [0.055, 0.064, 0.078], [0.018, 0.02, 0.025], [0.16, 0.009, 0.016], [0.34, 0.21, 0.105], [0.54, 0.085, 0.014], [0.15, 0.23, 0.155],
  [0.018, 0.108, 0.42], [0.23, 0.24, 0.26], [0.69, 0.71, 0.75], [0.42, 0.285, 0.095],
];

const TEXTURE_SLOTS = ["map", "normalMap", "roughnessMap", "metalnessMap", "aoMap", "emissiveMap", "alphaMap", "bumpMap"];

const CURATED_BUSINESSES = [
  { name: "Portland Fire Station 9", x: -16.5, z: -4.5, corridor: "SE Cesar E Chavez Blvd", category: "Fire Station" },
  { name: "Hawthorne Fred Meyer", x: -106.0, z: -228.0, corridor: "SE Hawthorne Blvd & 39th", category: "Grocery" },
  { name: "Bagdad Theater & Pub", x: -244.8, z: -121.9, corridor: "SE Hawthorne Blvd", category: "Historic Theater" },
  { name: "Powell's Books on Hawthorne", x: -224.0, z: -189.0, corridor: "SE Hawthorne Blvd", category: "Bookstore" },
  { name: "Nick's Famous Coney Island", x: -204.4, z: -130.8, corridor: "SE Hawthorne Blvd", category: "Landmark Diner" },
  { name: "Hawthorne Theatre", x: -63.7, z: -130.1, corridor: "SE Hawthorne Blvd", category: "Live Music Venue" },
  { name: "Chase Bank — Hawthorne", x: -14.9, z: -137.0, corridor: "SE 39th & Hawthorne", category: "Bank" },
  { name: "Jiffy Lube — Chavez", x: -15.5, z: -179.9, corridor: "SE Cesar E Chavez Blvd", category: "Auto Service" },
  { name: "Hawthorne Game Exchange", x: -326.2, z: -181.8, corridor: "SE 36th & Hawthorne", category: "Game Shop" },
  { name: "Tom's Restaurant & Bar", x: -45.3, z: 623.1, corridor: "SE 39th & Division", category: "Landmark Diner" },
  { name: "Belmont Library", x: -26.3, z: -516.1, corridor: "SE Belmont & 39th", category: "Public Library" },
];

// 18 authentic Portland sidewalk patrol paths along SE Cesar E Chavez Blvd & SE Hawthorne Blvd
const PEDESTRIAN_ROUTES = [
  // SE Cesar E Chavez Blvd — West & East sidewalks near Station 9 & Hawthorne
  { ax: -45.8, az: -12.0, bx: -45.5, bz: -118.0, phase: 0.15, speed: 1.32 },
  { ax: -45.2, az: -135.0, bx: -44.8, bz: -24.0, phase: 0.62, speed: 1.24 },
  { ax: -26.8, az: 16.0, bx: -26.2, bz: 92.0, phase: 0.30, speed: 1.28 },
  { ax: -27.2, az: -26.0, bx: -27.6, bz: -124.0, phase: 0.50, speed: 1.38 },
  { ax: -45.5, az: 24.0, bx: -44.0, bz: 112.0, phase: 0.80, speed: 1.20 },
  { ax: -27.8, az: -170.0, bx: -28.4, bz: -265.0, phase: 0.22, speed: 1.35 },
  // SE Hawthorne Blvd — North & South sidewalks (Fred Meyer, Hawthorne Theatre, Nick's, Bagdad, Powell's!)
  { ax: -48.0, az: -148.8, bx: -142.0, bz: -149.2, phase: 0.12, speed: 1.36 },
  { ax: -132.0, az: -149.0, bx: -248.0, bz: -149.4, phase: 0.44, speed: 1.28 },
  { ax: -242.0, az: -163.2, bx: -158.0, bz: -163.0, phase: 0.71, speed: 1.42 },
  { ax: -150.0, az: -162.8, bx: -52.0, bz: -162.6, phase: 0.28, speed: 1.22 },
  { ax: -18.0, az: -148.6, bx: 78.0, bz: -148.2, phase: 0.55, speed: 1.34 },
  { ax: 68.0, az: -162.4, bx: -22.0, bz: -162.6, phase: 0.18, speed: 1.26 },
  { ax: -255.0, az: -149.5, bx: -338.0, bz: -149.8, phase: 0.35, speed: 1.30 },
  { ax: -328.0, az: -163.4, bx: -235.0, bz: -163.1, phase: 0.88, speed: 1.40 },
  // Cross-corridor walkers near Station 9 & SE Market St / Hawthorne Fred Meyer plaza
  { ax: -46.0, az: -64.0, bx: -46.2, bz: 18.0, phase: 0.40, speed: 1.25 },
  { ax: -27.0, az: -92.0, bx: -27.4, bz: -18.0, phase: 0.76, speed: 1.45 },
  { ax: -96.0, az: -163.0, bx: -195.0, bz: -163.2, phase: 0.58, speed: 1.33 },
  { ax: -65.0, az: -148.9, bx: -175.0, bz: -149.1, phase: 0.08, speed: 1.29 },
];

const PORTLAND_JACKET_COLORS = [
  0x1e4d5c, // Patagonia PNW teal
  0x2c3540, // Charcoal rain shell
  0x4a5d3f, // Olive waxed canvas
  0xa64628, // Burnt rust puffer
  0x6b2737, // Burgundy fleece
  0x243b61, // Navy Gore-Tex
  0x8a6d3b, // Ochre mustard parka
  0x3b4d5e, // Slate blue hoodie
  0x593d54, // Plum windbreaker
  0x2b5945, // Forest emerald shell
];

const PORTLAND_PANTS_COLORS = [
  0x243248, // Dark indigo denim
  0x32373d, // Charcoal chinos
  0x4f463a, // Khaki / olive duck canvas
  0x1d2026, // Black jeans
  0x3c4f65, // Medium wash denim
];

const PORTLAND_SKIN_TONES = [0xe8c3a8, 0xd8a888, 0xc08b69, 0x8d5b3e, 0xf0d2bc, 0xa87654];
const PORTLAND_HAIR_COLORS = [0x1c1815, 0x3b281c, 0x6b472b, 0x9e7442, 0x7c341f, 0x5c5e62];
const PORTLAND_UMBRELLA_COLORS = [0x1f5a46, 0x8f2432, 0x233b5c, 0xc99624, 0x3d4550, 0x2c7874, 0x6c4278];

const WEATHER_PRESETS = {
  day: {
    label: "PNW Sunny Day",
    elevation: 42,
    azimuth: 148,
    turbidity: 3.2,
    rayleigh: 1.65,
    mieCoefficient: 0.004,
    mieDirectionalG: 0.82,
    sunColor: 0xfff3de,
    sunIntensity: 2.45,
    hemiSky: 0x82b9f8,
    hemiGround: 0x2b3626,
    hemiIntensity: 0.62,
    fogColor: 0xb2cbe0,
    fogDensity: 0.00042,
    exposure: 0.94,
    emissiveScale: 0.12,
    wetness: 0.04,
    bloom: { strength: 0.16, radius: 0.42, threshold: 2.2 },
    rain: false,
  },
  sunset: {
    label: "Portland Golden Hour",
    elevation: 9.5,
    azimuth: 252,
    turbidity: 7.5,
    rayleigh: 2.8,
    mieCoefficient: 0.011,
    mieDirectionalG: 0.88,
    sunColor: 0xffa657,
    sunIntensity: 2.65,
    hemiSky: 0xf9a875,
    hemiGround: 0x2c2938,
    hemiIntensity: 0.74,
    fogColor: 0xd19479,
    fogDensity: 0.00068,
    exposure: 1.06,
    emissiveScale: 0.72,
    wetness: 0.16,
    bloom: { strength: 0.34, radius: 0.42, threshold: 0.88 },
    rain: false,
  },
  overcast: {
    label: "Overcast PNW",
    elevation: 32,
    azimuth: 170,
    turbidity: 14.0,
    rayleigh: 0.45,
    mieCoefficient: 0.024,
    mieDirectionalG: 0.65,
    sunColor: 0xd9e4f0,
    sunIntensity: 1.48,
    hemiSky: 0x9eb2c7,
    hemiGround: 0x363e38,
    hemiIntensity: 1.25,
    fogColor: 0x98a9b8,
    fogDensity: 0.00095,
    exposure: 1.04,
    emissiveScale: 0.35,
    wetness: 0.42,
    bloom: { strength: 0.22, radius: 0.42, threshold: 1.5 },
    rain: false,
  },
  night_rain: {
    label: "Night + Portland Rain",
    elevation: -4,
    azimuth: 210,
    turbidity: 12.0,
    rayleigh: 0.25,
    mieCoefficient: 0.008,
    mieDirectionalG: 0.7,
    sunColor: 0x6f92cc,
    sunIntensity: 0.54,
    hemiSky: 0x233554,
    hemiGround: 0x11151d,
    hemiIntensity: 0.50,
    fogColor: 0x0e1624,
    fogDensity: 0.00145,
    exposure: 1.16,
    emissiveScale: 1.65,
    wetness: 1.0,
    bloom: { strength: 0.34, radius: 0.42, threshold: 0.88 },
    rain: true,
  },
};

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function lerpAngle(a, b, t) {
  let diff = ((b - a + Math.PI) % (Math.PI * 2)) - Math.PI;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return a + diff * t;
}

function smoothstep(edge0, edge1, x) {
  const t = clamp((x - edge0) / (edge1 - edge0), 0, 1);
  return t * t * (3 - 2 * t);
}

function seededRand(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function hashXZ(x, z) {
  const n = Math.sin(x * 12.9898 + z * 78.233) * 43758.5453;
  return n - Math.floor(n);
}

function isInsideRect(x, z, rect, pad = 0) {
  return x >= rect[0] - pad && x <= rect[2] + pad && z >= rect[1] - pad && z <= rect[3] + pad;
}

export class WorldManager {
  constructor(scene, renderer, runtimeData) {
    this.scene = scene;
    this.renderer = renderer;
    this.data = runtimeData || {};
    this.maxAnisotropy = Math.min(renderer.capabilities.getMaxAnisotropy?.() || 8, 16);

    this.st9Z0 = Number(this.data.st9_z0 ?? 48.6);
    this.chavezX = Number(this.data.chavez_x ?? -36.03);
    this.heroPlacements = this._normalizeHeroPlacements(this.data.hero_placements);

    const d = this.data.dem || {};
    this.dem = {
      xmin: Number(d.xmin ?? -2174.21),
      xmax: Number(d.xmax ?? 2126.35),
      ymin: Number(d.ymin ?? -1965.46),
      ymax: Number(d.ymax ?? 2523.81),
      nx: Number(d.nx ?? 0),
      ny: Number(d.ny ?? 0),
      heights: Array.isArray(d.heights) ? Float32Array.from(d.heights) : new Float32Array(0),
    };

    this.businesses = this._buildBusinesses();
    this.streetNames = Array.isArray(this.data.street_names) ? this.data.street_names : [];
    this.buildingColliders = []; // { cx, cz, hx, hz, cos, sin, topY, minY?, maxY?, heroId?, disabledByHero? }
    this._colliderGrid = new Map();
    this.heroWalkSurfaces = []; // { heroId, cx, cz, hx, hz, cos, sin, topY, baseY, slopeX, slopeZ, isRamp, minX, maxX, minZ, maxZ }
    this._walkSurfaceGrid = new Map();
    this._heroWallColliders = new Map();
    this._heroDisabledGeneric = new Map();
    this.hydrantPositions = [];
    this.streetlampPositions = [];
    const forcePhone = /[?&]phone=1\b/.test(location.search || "");
    this.isTouch = forcePhone || "ontouchstart" in window || navigator.maxTouchPoints > 0;
    this.isPhone = forcePhone || (this.isTouch && (
      /iPhone|iPod|Android.*Mobile|Mobile/i.test(navigator.userAgent || "") ||
      Math.min(window.screen?.width || window.innerWidth, window.screen?.height || window.innerHeight) <= 500
    ));
    this.maxAnisotropy = Math.min(renderer.capabilities.getMaxAnisotropy?.() || 8, this.isPhone ? 4 : 16);

    // Procedural fallback references (seamlessly replaced as real desktop GLBs stream in!)
    this.fallbackTerrainMesh = null;
    this.fallbackRoadMesh = null;
    this.fallbackBuildingsGroup = new THREE.Group();
    this.fallbackBuildingsGroup.name = "Portland_Fallback_Buildings";
    this.rawBuildingEntries = [];
    this.fallbackConiferMesh = null;
    this.fallbackBroadleafMesh = null;

    // Real Desktop World GLB mounts
    this.realTerrainRoot = null;
    this.realRoadsRoot = null;
    this.realRoadsMounted = false;
    this.realSidewalksRoot = null;
    this.realBuildingsRoot = null;
    this.realRoofsRoot = null;
    this.innerBuildingsMounted = false;
    this.realRoadMaterials = [];
    this.realOuterRoot = null;
    this.realOuterRoofsRoot = null;
    this.outerBuildingsMounted = false;
    this.roadMarkingsRoot = null;
    this.parkingLotsRoot = null;
    this.coeCircleRoot = null;
    this.facadeTiles = new Map(); // id -> root of one streamed 400 m Street View facade tile
    this.heroLandmarks = new Map();
    this.heroCutRects = [];
    this.heroEmissiveMaterials = [];

    // Real 4-species PNW trees
    this.treeRecords = { conifers: [], broadleaf: [] };
    this.realTreeTemplates = new Map();
    this.realConiferGroup = new THREE.Group();
    this.realConiferGroup.name = "Portland_Real_PNW_Conifers";
    this.realBroadleafGroup = new THREE.Group();
    this.realBroadleafGroup.name = "Portland_Real_PNW_Broadleaves";

    // Living bone-animated Portland pedestrians
    this.citizenSkeletonTemplate = null;
    this.pedestrianGroup = new THREE.Group();
    this.pedestrianGroup.name = "Portland_Living_Pedestrians";
    this.pedestrians = [];

    // Instanced streetscape: one record per real pole, sign, shrub, fence panel, cart and parked car
    this.streetscapeGroup = new THREE.Group();
    this.streetscapeGroup.name = "Portland_Streetscape";
    this.streetChunks = []; // { mesh, x, z, r, maxDist }
    this.streetProps = {};
    this.wireSpans = [];
    this.signalPhases = [];
    this.nightUniform = { value: 0 };
    this.windowGlowUniform = { value: 0 };
    this.bloomSettings = WEATHER_PRESETS.day.bloom;
    this._propGrid = new Map();

    this.facadeMaterials = [];
    this.asphaltMaterial = null;
    this.lampHeadMaterial = null;
    this.lampHaloGroup = null;
    this.rainSystem = null;
    this.bay1DoorPivot = null;
    this.bay1Open = true;
    this.bay1OpenT = 1.0;
    this.bay1BaseY = this.st9Z0 + PAD_RISE;
    this.station9Root = null;
    this.fredMeyerRoot = null;
    this.hydrantInstanced = null;
    this.weatherKey = "day";
    this.isNight = false;
    this.isRain = false;

    this.worldGroup = new THREE.Group();
    this.worldGroup.name = "Portland_FMA09_World";
    this.scene.add(this.worldGroup);
    this.worldGroup.add(this.fallbackBuildingsGroup);
    this.worldGroup.add(this.realConiferGroup);
    this.worldGroup.add(this.realBroadleafGroup);
    this.worldGroup.add(this.pedestrianGroup);
    this.worldGroup.add(this.streetscapeGroup);

    this._initLightingAndSky();
    this._buildProceduralTextures();
    this._buildTerrain();
    this._loadPreExtractedWalkSurfaces();
    this._buildRoadNetwork();
    this._buildBuildings();
    this._buildTrees();
    this._buildStreetlights();
    this._buildStreetPropRecords();
    this._buildBusinessSignage();
    this._buildRainParticles();

    this.setWeather("day");
  }

  _normalizeHeroPlacements(hp) {
    const raw = hp && typeof hp === "object" ? hp : {};
    const z0 = this.st9Z0;
    return {
      station9: {
        x: Number(raw.station9?.x ?? 0),
        y: Number(raw.station9?.y ?? z0),
        z: Number(raw.station9?.z ?? 0),
        yaw_deg: Number(raw.station9?.yaw_deg ?? 0),
      },
      bay1_door: {
        x: Number(raw.bay1_door?.x ?? -17.47),
        y: Number(raw.bay1_door?.y ?? z0 + PAD_RISE),
        z: Number(raw.bay1_door?.z ?? -4.55),
        yaw_deg: Number(raw.bay1_door?.yaw_deg ?? 0),
      },
      engine9_spawn: {
        x: Number((raw.engine9 ?? raw.engine9_spawn)?.x ?? -22.2),
        y: Number((raw.engine9 ?? raw.engine9_spawn)?.y ?? z0 + PAD_RISE),
        z: Number((raw.engine9 ?? raw.engine9_spawn)?.z ?? -4.55),
        yaw_deg: Number((raw.engine9 ?? raw.engine9_spawn)?.yaw_deg ?? 90),
      },
      fred_meyer: {
        x: Number(raw.fred_meyer?.x ?? -106.0),
        y: Number(raw.fred_meyer?.y ?? 48.6),
        z: Number(raw.fred_meyer?.z ?? -235.0),
        yaw_deg: Number(raw.fred_meyer?.yaw_deg ?? 0),
      },
    };
  }

  _buildBusinesses() {
    const out = [...CURATED_BUSINESSES];
    const raw = Array.isArray(this.data.businesses) ? this.data.businesses : [];
    for (const b of raw) {
      if (!b || !b.name) continue;
      const exists = out.some(
        (e) => Math.hypot(e.x - Number(b.x), e.z - Number(b.z)) < 18 && e.name.toLowerCase() === String(b.name).toLowerCase()
      );
      if (!exists) {
        out.push({
          name: String(b.name),
          x: Number(b.x ?? 0),
          z: Number(b.z ?? 0),
          corridor: String(b.corridor ?? "Portland FMA 09"),
          category: String(b.category ?? "Business"),
        });
      }
    }
    return out;
  }

  // ---- Exact USGS 3DEP DEM Sampling (matches FMA 09 world_data) ----
  _onPad(gx, gz) {
    return gx >= PAD_X_MIN && gx <= PAD_X_MAX && gz >= PAD_Z_MIN && gz <= PAD_Z_MAX;
  }

  _streetWeight(gx, gz) {
    const ends = Math.max(STREET_Z_MIN - gz, gz - STREET_Z_MAX) / STREET_END_BLEND;
    const sides = Math.max((STREET_X_MIN - gx) / STREET_WEST_BLEND, (gx - STREET_X_MAX) / STREET_EAST_BLEND);
    if (ends >= 1.0 || sides >= 1.0) return 0.0;
    return (1.0 - smoothstep(0.0, 1.0, ends)) * (1.0 - smoothstep(0.0, 1.0, sides));
  }

  _sampleDem(gx, gz) {
    const { xmin, xmax, ymin, ymax, nx, ny, heights } = this.dem;
    if (!heights.length || nx < 2 || ny < 2) return this.st9Z0;
    const by = -gz; // Blender Y_north = -World Z
    const fx = clamp(((gx - xmin) / Math.max(xmax - xmin, 1.0)) * (nx - 1), 0.0, nx - 1.001);
    const fy = clamp(((by - ymin) / Math.max(ymax - ymin, 1.0)) * (ny - 1), 0.0, ny - 1.001);
    const ix = Math.floor(fx);
    const iy = Math.floor(fy);
    const tx = fx - ix;
    const ty = fy - iy;
    const i00 = iy * nx + ix;
    const h0 = lerp(heights[i00], heights[i00 + 1], tx);
    const h1 = lerp(heights[i00 + nx], heights[i00 + nx + 1], tx);
    return lerp(h0, h1, ty);
  }

  sampleHeight(gx, gz) {
    if (!this.dem.heights.length) return this.st9Z0;
    if (this._onPad(gx, gz)) return this.st9Z0 + PAD_RISE;
    const sw = this._streetWeight(gx, gz);
    if (sw <= 0.0) return this._sampleDem(gx, gz);
    const offPad = Math.max(PAD_Z_MIN - gz, gz - PAD_Z_MAX);
    const flat = this.st9Z0 + lerp(PAD_RISE, STREET_RISE, clamp(offPad / PAD_LIP, 0.0, 1.0));
    return sw >= 1.0 ? flat : lerp(this._sampleDem(gx, gz), flat, sw);
  }

  sampleWalkHeight(gx, gz, curY = null) {
    const baseY = this.sampleHeight(gx, gz);
    if (!this.heroWalkSurfaces.length) return baseY;
    const cell = this._walkSurfaceGrid.get(`${Math.floor(gx / WALK_GRID_M)}_${Math.floor(gz / WALK_GRID_M)}`);
    if (!cell || !cell.length) return baseY;

    let bestY = baseY;
    const hasCur = curY !== null && curY !== undefined && Number.isFinite(curY);
    const maxStepY = hasCur ? curY + HERO_STEP_UP_M : Infinity;
    const minSurfY = baseY - 0.05;

    for (let i = 0; i < cell.length; i++) {
      const s = cell[i];
      if (gx < s.minX || gx > s.maxX || gz < s.minZ || gz > s.maxZ) continue;
      const dx = gx - s.cx;
      const dz = gz - s.cz;
      const lx = dx * s.cos - dz * s.sin;
      const lz = dx * s.sin + dz * s.cos;
      if (Math.abs(lx) > s.hx + WALK_EDGE_PAD_M || Math.abs(lz) > s.hz + WALK_EDGE_PAD_M) continue;
      let surfY;
      if (s.slopeX !== 0 || s.slopeZ !== 0) {
        const clx = clamp(lx, -s.hx, s.hx);
        const clz = clamp(lz, -s.hz, s.hz);
        const cdx = clx * s.cos + clz * s.sin;
        const cdz = -clx * s.sin + clz * s.cos;
        surfY = s.topY + s.slopeX * cdx + s.slopeZ * cdz;
      } else {
        surfY = s.topY;
      }
      if (surfY < minSurfY || surfY > maxStepY) continue;
      if (surfY > bestY) bestY = surfY;
    }
    return bestY;
  }

  _registerWalkSurface(entry) {
    const cos = entry.cos ?? Math.cos(entry.yaw || 0);
    const sin = entry.sin ?? Math.sin(entry.yaw || 0);
    const ex = entry.hx * Math.abs(cos) + entry.hz * Math.abs(sin) + WALK_EDGE_PAD_M;
    const ez = entry.hx * Math.abs(sin) + entry.hz * Math.abs(cos) + WALK_EDGE_PAD_M;
    const s = {
      heroId: entry.heroId,
      cx: entry.cx,
      cz: entry.cz,
      hx: entry.hx,
      hz: entry.hz,
      cos,
      sin,
      topY: entry.topY,
      baseY: entry.baseY ?? (entry.topY - 0.3),
      slopeX: entry.slopeX || 0,
      slopeZ: entry.slopeZ || 0,
      isRamp: Boolean(entry.isRamp),
      minX: entry.cx - ex,
      maxX: entry.cx + ex,
      minZ: entry.cz - ez,
      maxZ: entry.cz + ez,
    };
    this.heroWalkSurfaces.push(s);
    this._insertWalkSurfaceIntoGrid(s);
    return s;
  }

  _insertWalkSurfaceIntoGrid(s) {
    const gx0 = Math.floor(s.minX / WALK_GRID_M);
    const gx1 = Math.floor(s.maxX / WALK_GRID_M);
    const gz0 = Math.floor(s.minZ / WALK_GRID_M);
    const gz1 = Math.floor(s.maxZ / WALK_GRID_M);
    for (let gx = gx0; gx <= gx1; gx++) {
      for (let gz = gz0; gz <= gz1; gz++) {
        const key = `${gx}_${gz}`;
        let bucket = this._walkSurfaceGrid.get(key);
        if (!bucket) {
          bucket = [];
          this._walkSurfaceGrid.set(key, bucket);
        }
        bucket.push(s);
      }
    }
  }

  _removeHeroWalkSurfaces(heroId) {
    const before = this.heroWalkSurfaces.length;
    if (!before) return;
    let removed = false;
    const kept = [];
    for (let i = 0; i < before; i++) {
      if (this.heroWalkSurfaces[i].heroId === heroId) removed = true;
      else kept.push(this.heroWalkSurfaces[i]);
    }
    if (!removed) return;
    this.heroWalkSurfaces = kept;
    this._walkSurfaceGrid.clear();
    for (let i = 0; i < kept.length; i++) {
      this._insertWalkSurfaceIntoGrid(kept[i]);
    }
  }

  _loadPreExtractedWalkSurfaces() {
    const rows = Array.isArray(this.data.hero_walk_surfaces) ? this.data.hero_walk_surfaces : [];
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      if (!Array.isArray(r) || r.length < 8) continue;
      const cx = Number(r[0]);
      const cz = Number(r[1]);
      const hx = Number(r[2]);
      const hz = Number(r[3]);
      const yaw = Number(r[4]);
      const topY = Number(r[5]);
      const slopeX = Number(r[6]);
      const slopeZ = Number(r[7]);
      if (!Number.isFinite(cx) || !Number.isFinite(cz) || !Number.isFinite(topY) || hx < 0.04 || hz < 0.04) continue;
      this._registerWalkSurface({
        heroId: "__pre__",
        cx,
        cz,
        hx,
        hz,
        yaw,
        topY,
        baseY: topY - 0.3,
        slopeX,
        slopeZ,
        isRamp: Math.hypot(slopeX, slopeZ) > 0.015,
      });
    }
  }

  _registerStation9WalkSurfaces() {
    const z0 = this.st9Z0;
    const rampRad = THREE.MathUtils.degToRad(48.0);
    const rampCos = Math.cos(rampRad);
    const rampSlope = Math.tan(rampRad);
    this._registerWalkSurface({ heroId: "station9_hero", cx: -11.0, cz: -2.5, hx: 15.0, hz: 12.0, yaw: 0, topY: z0 + 0.16, baseY: z0 - 0.34, slopeX: 0, slopeZ: 0, isRamp: false });
    this._registerWalkSurface({ heroId: "station9_hero", cx: -12.2, cz: 3.75, hx: 13.1, hz: 4.45, yaw: 0, topY: z0 + 4.19, baseY: z0 + 3.97, slopeX: 0, slopeZ: 0, isRamp: false });
    this._registerWalkSurface({ heroId: "station9_hero", cx: 1.9, cz: 5.2, hx: 1.25, hz: 3.0, yaw: 0, topY: z0 + 4.19, baseY: z0 + 3.97, slopeX: 0, slopeZ: 0, isRamp: false });
    this._registerWalkSurface({ heroId: "station9_hero", cx: 1.2, cz: 0.2, hx: 2.6 * rampCos, hz: 0.7, yaw: 0, topY: z0 + 2.15 + 0.10 / rampCos, baseY: z0 + 0.16, slopeX: rampSlope, slopeZ: 0, isRamp: true });
  }

  sampleDriveHeight(gx, gz) {
    const ground = this.sampleHeight(gx, gz);
    if (this._onPad(gx, gz)) return ground;
    // Once real roads_v7_seamless.glb is mounted, align tires cleanly with real crowned asphalt (+0.10m)
    if (this.realRoadsMounted) return ground + 0.10;
    return ground + ROAD_CLEARANCE_M + 0.05;
  }

  sampleNormal(gx, gz, step = 2.0, out = new THREE.Vector3()) {
    const hL = this.sampleHeight(gx - step, gz);
    const hR = this.sampleHeight(gx + step, gz);
    const hD = this.sampleHeight(gx, gz - step);
    const hU = this.sampleHeight(gx, gz + step);
    return out.set(hL - hR, 2.0 * step, hD - hU).normalize();
  }

  // Defensive [x, y, z] vs [x, z, y] elevation resolver
  resolvePointXYZ(arr) {
    const x = Number(arr[0] ?? 0);
    const v1 = Number(arr[1] ?? 0);
    const v2 = Number(arr[2] ?? 0);
    const demAsXYZ = this.sampleHeight(x, v2);
    const demAsXZY = this.sampleHeight(x, v1);
    if (Math.abs(v1 - demAsXYZ) <= 35) {
      return { x, y: demAsXYZ, z: v2 };
    }
    if (Math.abs(v2 - demAsXZY) <= 35) {
      return { x, y: demAsXZY, z: v1 };
    }
    return { x, y: demAsXYZ, z: v2 };
  }

  // ---- Sky, PMREM Environment IBL, Directional Sun + Tight 68 m Tracking Shadow Box ----
  _initLightingAndSky() {
    this.pmrem = new THREE.PMREMGenerator(this.renderer);
    this.pmrem.compileEquirectangularShader();

    this.sky = new Sky();
    this.sky.scale.setScalar(12000);
    this.scene.add(this.sky);

    this.skyScene = new THREE.Scene();
    this.skyForEnv = new Sky();
    this.skyForEnv.scale.setScalar(400);
    this.skyScene.add(this.skyForEnv);
    // Without a ground the lower half of every reflection would be sky: chrome and wet asphalt need a dark horizon line
    this.envGround = new THREE.Mesh(
      new THREE.CircleGeometry(95, 40).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: 0x3b4836 })
    );
    this.envGround.position.y = -3;
    this.skyScene.add(this.envGround);
    this.envRenderTarget = null;

    this.shadowHalf = 34;
    this.shadowMapSize = this.isPhone ? 1024 : (this.isTouch ? 2048 : 4096);
    this.sunLight = new THREE.DirectionalLight(0xfff4e0, 2.45);
    this.sunLight.castShadow = true;
    this.sunLight.shadow.mapSize.set(this.shadowMapSize, this.shadowMapSize);
    this.sunLight.shadow.camera.left = -this.shadowHalf;
    this.sunLight.shadow.camera.right = this.shadowHalf;
    this.sunLight.shadow.camera.top = this.shadowHalf;
    this.sunLight.shadow.camera.bottom = -this.shadowHalf;
    this.sunLight.shadow.camera.near = 10;
    this.sunLight.shadow.camera.far = 360;
    this.sunLight.shadow.bias = -0.00022;
    this.sunLight.shadow.normalBias = 0.022;
    this.scene.add(this.sunLight);
    this.scene.add(this.sunLight.target);

    this.hemiLight = new THREE.HemisphereLight(0x8ec5ff, 0x3b4836, 0.72);
    this.scene.add(this.hemiLight);

    // Warm overhead apparatus bay work light inside Station 9 Bay 1
    this.bayLight = new THREE.PointLight(0xfff0d4, 14, 26, 1.5);
    this.bayLight.position.set(-10.5, this.st9Z0 + 4.3, -4.55);
    this.scene.add(this.bayLight);

    this.sunDir = new THREE.Vector3(0.4, 0.8, 0.3).normalize();
    this.scene.fog = new THREE.FogExp2(0xb2cbe0, 0.00042);
  }

  _applyWeatherToMaterialLists(p) {
    // Update fallback facade night emissive windows
    for (const mat of this.facadeMaterials) {
      mat.emissiveIntensity = p.emissiveScale;
    }

    // Update hero landmark signage, marquees & lit interior windows
    for (const entry of this.heroEmissiveMaterials) {
      const target = entry.isWindow
        ? entry.base * (this.isNight ? 1.85 : this.weatherKey === "sunset" ? 1.0 : 0.12)
        : entry.base * (this.isNight ? 2.1 : this.weatherKey === "sunset" ? 1.25 : 0.45);
      entry.mat.emissiveIntensity = target;
    }

    // Wet Portland asphalt sheen in rain/overcast on BOTH fallback and real roads_v7_seamless.glb!
    if (this.asphaltMaterial) {
      this.asphaltMaterial.roughness = lerp(0.84, 0.16, p.wetness);
      this.asphaltMaterial.metalness = lerp(0.03, 0.26, p.wetness);
      this.asphaltMaterial.color.setHex(this.isRain ? 0x525d6b : 0x8a929e);
    }
    for (const r of this.realRoadMaterials) {
      r.mat.roughness = lerp(r.baseRoughness, r.wetRoughness ?? 0.16, p.wetness);
      r.mat.metalness = r.wetRoughness ? 0 : lerp(r.baseMetalness, 0.28, p.wetness);
      r.mat.envMapIntensity = lerp(0.85, 1.65, p.wetness);
    }

    for (const m of this._coeGlobeMats || []) m.emissiveIntensity = this.isNight ? 4.5 : this.weatherKey === "sunset" ? 1.8 : 0.1;

    // Toggle Portland umbrellas on living pedestrians during rain!
    for (const ped of this.pedestrians) {
      if (ped.umbrellas && ped.umbrellas.length) {
        const showUmb = this.isRain && ped.hasUmbrella;
        for (const u of ped.umbrellas) u.visible = showUmb;
      } else if (ped.umbrella) {
        ped.umbrella.visible = this.isRain && ped.hasUmbrella;
      }
    }
  }

  setWeather(presetKey) {
    const p = WEATHER_PRESETS[presetKey] || WEATHER_PRESETS.day;
    this.weatherKey = presetKey in WEATHER_PRESETS ? presetKey : "day";
    this.isNight = this.weatherKey === "night_rain";
    this.isRain = Boolean(p.rain);

    const phi = THREE.MathUtils.degToRad(90 - Math.max(p.elevation, 1.5));
    const theta = THREE.MathUtils.degToRad(p.azimuth);
    this.sunDir.setFromSphericalCoords(1, phi, theta);

    for (const s of [this.sky, this.skyForEnv]) {
      const u = s.material.uniforms;
      u.turbidity.value = p.turbidity;
      u.rayleigh.value = p.rayleigh;
      u.mieCoefficient.value = p.mieCoefficient;
      u.mieDirectionalG.value = p.mieDirectionalG;
      u.sunPosition.value.copy(this.sunDir);
    }

    // Generate crisp HDR-like PMREM cube map for chrome, stainless steel, clearcoat, wet asphalt & glass reflections
    if (this.envRenderTarget) this.envRenderTarget.dispose();
    if (this.isNight) {
      this.skyForEnv.material.uniforms.rayleigh.value = 0.06;
      this.skyForEnv.material.uniforms.turbidity.value = 2.0;
      this.skyForEnv.material.uniforms.sunPosition.value.set(0.2, -0.15, -0.95);
      this.sky.material.uniforms.rayleigh.value = 0.05;
      this.sky.material.uniforms.turbidity.value = 1.8;
      this.sky.material.uniforms.sunPosition.value.set(0.2, -0.18, -0.95);
    }
    this.envGround.material.color.setHex(p.hemiGround).multiplyScalar(this.isNight ? 0.5 : 1.0);
    this.envRenderTarget = this.pmrem.fromScene(this.skyScene, 0.03);
    this.scene.environment = this.envRenderTarget.texture;
    this.scene.environmentIntensity = this.isNight ? 0.34 : 0.72;

    this.sunLight.color.setHex(p.sunColor);
    this.sunLight.intensity = p.sunIntensity;
    this.hemiLight.color.setHex(p.hemiSky);
    this.hemiLight.groundColor.setHex(p.hemiGround);
    this.hemiLight.intensity = p.hemiIntensity;
    this.scene.fog.color.setHex(p.fogColor);
    this.scene.fog.density = p.fogDensity;
    this.renderer.toneMappingExposure = p.exposure;
    this.bayLight.intensity = this.isNight ? 34 : 12;

    this.bloomSettings = p.bloom;
    this.nightUniform.value = this.isNight ? 1.0 : this.weatherKey === "sunset" ? 0.35 : 0.0;
    this.windowGlowUniform.value = this.isNight ? 1.5 : this.weatherKey === "sunset" ? 0.85 : this.weatherKey === "overcast" ? 0.12 : 0.0;
    this._applyWeatherToMaterialLists(p);

    if (this.lampHeadMaterial) {
      this.lampHeadMaterial.emissiveIntensity = this.isNight ? 5.5 : this.weatherKey === "sunset" ? 2.0 : 0.15;
    }
    if (this.lampHaloGroup) {
      this.lampHaloGroup.visible = this.isNight || this.weatherKey === "sunset";
    }
    if (this.rainSystem) {
      this.rainSystem.visible = this.isRain;
    }
  }

  updateShadowFocus(focusPos, viewDir = null) {
    // The box is only 68 m wide, so it sits ahead of the player, where the camera looks. Its centre moves in whole shadow
    // texels along the light's own axes, otherwise every edge shimmers while driving.
    const ahead = this.shadowHalf * 0.42;
    const px = focusPos.x + (viewDir ? viewDir.x * ahead : 0);
    const pz = focusPos.z + (viewDir ? viewDir.z * ahead : 0);
    const dir = this._sunOffset || (this._sunOffset = new THREE.Vector3());
    dir.set(this.sunDir.x, Math.max(this.sunDir.y, 0.25), this.sunDir.z).normalize();
    const right = this._sunRight || (this._sunRight = new THREE.Vector3());
    const up = this._sunUp || (this._sunUp = new THREE.Vector3());
    right.set(0, 1, 0).cross(dir).normalize();
    up.copy(dir).cross(right);
    const texel = (this.shadowHalf * 2) / this.shadowMapSize;
    const target = this.sunLight.target.position.set(px, focusPos.y, pz);
    const r = target.dot(right);
    const u = target.dot(up);
    target.addScaledVector(right, Math.round(r / texel) * texel - r).addScaledVector(up, Math.round(u / texel) * texel - u);
    this.sunLight.position.copy(target).addScaledVector(dir, 165);
    this.sunLight.target.updateMatrixWorld();
  }

  // ---- Procedural High-Res PBR Canvas2D Textures (temporary fast first-frame stand-ins) ----
  _buildProceduralTextures() {
    this.asphaltTextures = this._createAsphaltTextures();
    this.terrainTextures = this._createTerrainTextures();
    this.facadeMaterials = [
      this._createFacadeMaterial("brick", "#8a4a3a", "#5f3228", "#2d2522", 0.78),
      this._createFacadeMaterial("clapboard", "#597387", "#445a6b", "#e8eef2", 0.74),
      this._createFacadeMaterial("stucco", "#c4b299", "#a39178", "#423a33", 0.82),
      this._createFacadeMaterial("modern", "#363d47", "#232931", "#93a2b5", 0.48),
      this._createFacadeMaterial("sage", "#6f826c", "#546552", "#e8e6d8", 0.76),
      this._createFacadeMaterial("sandstone", "#b39878", "#8f775b", "#3a3530", 0.72),
    ];
  }

  _createAsphaltTextures() {
    const w = 512;
    const h = 512;
    const cColor = document.createElement("canvas");
    cColor.width = w;
    cColor.height = h;
    const ctx = cColor.getContext("2d");

    const cBump = document.createElement("canvas");
    cBump.width = w;
    cBump.height = h;
    const bctx = cBump.getContext("2d");

    ctx.fillStyle = "#2b2f36";
    ctx.fillRect(0, 0, w, h);
    bctx.fillStyle = "#808080";
    bctx.fillRect(0, 0, w, h);

    ctx.fillStyle = "#6c7076";
    ctx.fillRect(0, 0, 26, h);
    ctx.fillRect(w - 26, 0, 26, h);
    ctx.fillStyle = "#484d55";
    ctx.fillRect(26, 0, 6, h);
    ctx.fillRect(w - 32, 0, 6, h);

    const grad = ctx.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0.18, "rgba(18,20,24,0)");
    grad.addColorStop(0.28, "rgba(18,20,24,0.28)");
    grad.addColorStop(0.38, "rgba(18,20,24,0)");
    grad.addColorStop(0.62, "rgba(18,20,24,0)");
    grad.addColorStop(0.72, "rgba(18,20,24,0.28)");
    grad.addColorStop(0.82, "rgba(18,20,24,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    const rand = seededRand(909);
    for (let i = 0; i < 6500; i++) {
      const x = rand() * w;
      const y = rand() * h;
      const sz = 1 + rand() * 2.2;
      const shade = Math.floor(34 + rand() * 44);
      ctx.fillStyle = `rgba(${shade},${shade + 2},${shade + 5},0.55)`;
      ctx.fillRect(x, y, sz, sz);
      const b = Math.floor(90 + rand() * 85);
      bctx.fillStyle = `rgb(${b},${b},${b})`;
      bctx.fillRect(x, y, sz, sz);
    }

    ctx.fillStyle = "#e6b422";
    ctx.fillRect(w * 0.5 - 7, 0, 4.5, h);
    ctx.fillRect(w * 0.5 + 2.5, 0, 4.5, h);

    ctx.fillStyle = "rgba(235, 240, 248, 0.85)";
    for (let y = 20; y < h; y += 96) {
      ctx.fillRect(68, y, 4, 42);
      ctx.fillRect(w - 72, y, 4, 42);
    }

    const map = new THREE.CanvasTexture(cColor);
    map.colorSpace = THREE.SRGBColorSpace;
    map.wrapS = THREE.RepeatWrapping;
    map.wrapT = THREE.RepeatWrapping;
    map.anisotropy = 8;

    const bumpMap = new THREE.CanvasTexture(cBump);
    bumpMap.wrapS = THREE.RepeatWrapping;
    bumpMap.wrapT = THREE.RepeatWrapping;
    bumpMap.anisotropy = 4;

    return { map, bumpMap };
  }

  _createTerrainTextures() {
    const sz = 512;
    const c = document.createElement("canvas");
    c.width = sz;
    c.height = sz;
    const ctx = c.getContext("2d");

    ctx.fillStyle = "#4d6342";
    ctx.fillRect(0, 0, sz, sz);

    const rand = seededRand(404);
    for (let i = 0; i < 4500; i++) {
      const x = rand() * sz;
      const y = rand() * sz;
      const r = 2 + rand() * 9;
      const g = Math.floor(82 + rand() * 38);
      const red = Math.floor(g * (0.72 + rand() * 0.16));
      const blu = Math.floor(g * (0.58 + rand() * 0.12));
      ctx.fillStyle = `rgba(${red},${g},${blu},0.28)`;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
    }

    const map = new THREE.CanvasTexture(c);
    map.colorSpace = THREE.SRGBColorSpace;
    map.wrapS = THREE.RepeatWrapping;
    map.wrapT = THREE.RepeatWrapping;
    map.repeat.set(64, 64);
    map.anisotropy = 4;
    return { map };
  }

  _createFacadeMaterial(style, baseHex, trimHex, frameHex, roughness) {
    const w = 512;
    const h = 512;
    const cAlb = document.createElement("canvas");
    cAlb.width = w;
    cAlb.height = h;
    const ctx = cAlb.getContext("2d");

    const cEm = document.createElement("canvas");
    cEm.width = w;
    cEm.height = h;
    const ectx = cEm.getContext("2d");

    const cBump = document.createElement("canvas");
    cBump.width = w;
    cBump.height = h;
    const bctx = cBump.getContext("2d");

    ctx.fillStyle = baseHex;
    ctx.fillRect(0, 0, w, h);
    ectx.fillStyle = "#000000";
    ectx.fillRect(0, 0, w, h);
    bctx.fillStyle = "#888888";
    bctx.fillRect(0, 0, w, h);

    const rand = seededRand(style.charCodeAt(0) * 97 + style.length * 31);

    if (style === "brick") {
      ctx.strokeStyle = "rgba(225,212,198,0.22)";
      ctx.lineWidth = 1.2;
      bctx.strokeStyle = "#505050";
      for (let row = 0; row < h; row += 16) {
        ctx.beginPath();
        ctx.moveTo(0, row);
        ctx.lineTo(w, row);
        ctx.stroke();
        bctx.beginPath();
        bctx.moveTo(0, row);
        bctx.lineTo(w, row);
        bctx.stroke();
        const off = (row / 16) % 2 === 0 ? 0 : 18;
        for (let col = off; col < w; col += 36) {
          ctx.fillStyle = rand() > 0.5 ? "rgba(0,0,0,0.06)" : "rgba(255,200,160,0.05)";
          ctx.fillRect(col, row, 35, 15);
        }
      }
    } else if (style === "clapboard" || style === "sage") {
      for (let y = 0; y < h; y += 14) {
        ctx.fillStyle = "rgba(0,0,0,0.14)";
        ctx.fillRect(0, y, w, 2);
        ctx.fillStyle = "rgba(255,255,255,0.07)";
        ctx.fillRect(0, y + 2, w, 2);
        bctx.fillStyle = "#626262";
        bctx.fillRect(0, y, w, 2);
      }
    } else if (style === "modern") {
      ctx.fillStyle = "rgba(255,255,255,0.05)";
      for (let x = 0; x < w; x += 64) ctx.fillRect(x, 0, 2, h);
      for (let y = 0; y < h; y += 64) ctx.fillRect(0, y, w, 2);
    }

    ctx.fillStyle = trimHex;
    ctx.fillRect(0, 0, w, 18);
    ctx.fillRect(0, h - 28, w, 28);

    const cols = 4;
    const rows = 4;
    const cellW = w / cols;
    const cellH = (h - 46) / rows;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const isGround = r === rows - 1;
        const winW = isGround && (style === "brick" || style === "modern" || style === "sandstone") ? cellW * 0.76 : cellW * 0.54;
        const winH = isGround ? cellH * 0.72 : cellH * 0.58;
        const wx = c * cellW + (cellW - winW) * 0.5;
        const wy = 24 + r * cellH + (cellH - winH) * 0.45;

        ctx.fillStyle = frameHex;
        ctx.fillRect(wx - 4, wy - 4, winW + 8, winH + 8);
        ctx.fillStyle = "rgba(255,255,255,0.22)";
        ctx.fillRect(wx - 5, wy + winH + 2, winW + 10, 5);

        const g = ctx.createLinearGradient(wx, wy, wx, wy + winH);
        g.addColorStop(0, "#1c2838");
        g.addColorStop(0.55, "#2b3e54");
        g.addColorStop(1, "#121a24");
        ctx.fillStyle = g;
        ctx.fillRect(wx, wy, winW, winH);

        ctx.fillStyle = frameHex;
        ctx.fillRect(wx + winW * 0.5 - 1.2, wy, 2.4, winH);
        ctx.fillRect(wx, wy + winH * 0.5 - 1.2, winW, 2.4);

        bctx.fillStyle = "#353535";
        bctx.fillRect(wx, wy, winW, winH);

        if (rand() > 0.34) {
          const warm = rand() > 0.25 ? "#ffcf86" : "#b8dcff";
          ectx.fillStyle = warm;
          ectx.fillRect(wx + 2, wy + 2, winW - 4, winH - 4);
        }
      }
    }

    const map = new THREE.CanvasTexture(cAlb);
    map.colorSpace = THREE.SRGBColorSpace;
    map.wrapS = THREE.RepeatWrapping;
    map.wrapT = THREE.RepeatWrapping;
    map.anisotropy = 4;

    const emissiveMap = new THREE.CanvasTexture(cEm);
    emissiveMap.colorSpace = THREE.SRGBColorSpace;
    emissiveMap.wrapS = THREE.RepeatWrapping;
    emissiveMap.wrapT = THREE.RepeatWrapping;

    const bumpMap = new THREE.CanvasTexture(cBump);
    bumpMap.wrapS = THREE.RepeatWrapping;
    bumpMap.wrapT = THREE.RepeatWrapping;

    return new THREE.MeshStandardMaterial({
      map,
      bumpMap,
      bumpScale: 0.08,
      emissive: new THREE.Color(0xffd291),
      emissiveMap,
      emissiveIntensity: 0.12,
      roughness,
      metalness: style === "modern" ? 0.28 : 0.06,
    });
  }

  // ---- Temporary Stand-In DEM Terrain (hidden seamlessly once terrain_roads_v4.glb loads!) ----
  _buildTerrain() {
    const spanX = 2400;
    const spanZ = 2400;
    const segs = 128;
    const geo = new THREE.PlaneGeometry(spanX, spanZ, segs, segs);
    geo.rotateX(-Math.PI / 2);

    const pos = geo.attributes.position;
    const colors = new Float32Array(pos.count * 3);
    const c = new THREE.Color();

    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      const y = this.sampleHeight(x, z);
      pos.setY(i, y);

      if (this._onPad(x, z)) {
        c.setRGB(0.62, 0.63, 0.64);
      } else if (x > 350 && y > 68) {
        c.setRGB(0.42, 0.56, 0.36);
      } else if (Math.abs(x - this.chavezX) < 35 || Math.abs(z + 156) < 28 || Math.abs(z + 650) < 28 || Math.abs(z - 648) < 28) {
        c.setRGB(0.50, 0.53, 0.48);
      } else {
        const elevBoost = clamp((y - 45) / 80, 0, 0.14);
        c.setRGB(0.46 + elevBoost * 0.2, 0.57 + elevBoost * 0.1, 0.41);
      }
      colors[i * 3] = c.r;
      colors[i * 3 + 1] = c.g;
      colors[i * 3 + 2] = c.b;
    }

    geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    geo.computeVertexNormals();

    const mat = new THREE.MeshStandardMaterial({
      map: this.terrainTextures.map,
      vertexColors: true,
      roughness: 0.92,
      metalness: 0.02,
    });

    const terrain = new THREE.Mesh(geo, mat);
    terrain.receiveShadow = true;
    terrain.name = "Portland_DEM_Terrain";
    this.fallbackTerrainMesh = terrain;
    this.worldGroup.add(terrain);
  }

  // ---- Temporary Stand-In Road Ribbons (hidden seamlessly once roads_v7_seamless.glb loads!) ----
  _buildRoadNetwork() {
    const hwWidths = { primary: 14.4, secondary: 12.2, tertiary: 10.2, residential: 8.6 };
    const roadList = [...ARTERIAL_CORRIDORS];
    const jsonLanes = Array.isArray(this.data.traffic_lanes) ? this.data.traffic_lanes : [];
    for (const lane of jsonLanes) {
      if (lane && Array.isArray(lane.pts) && lane.pts.length >= 2) {
        roadList.push(lane);
      }
    }

    const positions = [];
    const normals = [];
    const uvs = [];
    const indices = [];
    let vOffset = 0;

    for (const road of roadList) {
      const halfW = (hwWidths[road.hw] ?? 9.5) * 0.5;
      const dense = [];
      const pts = road.pts;
      for (let i = 0; i < pts.length - 1; i++) {
        const ax = Number(pts[i][0]);
        const az = Number(pts[i][1]);
        const bx = Number(pts[i + 1][0]);
        const bz = Number(pts[i + 1][1]);
        if (Math.abs(ax) > 1350 && Math.abs(bx) > 1350) continue;
        if (Math.abs(az) > 1350 && Math.abs(bz) > 1350) continue;
        const segLen = Math.hypot(bx - ax, bz - az);
        const steps = Math.max(1, Math.ceil(segLen / 12.0));
        for (let s = 0; s < steps; s++) {
          const t = s / steps;
          dense.push([lerp(ax, bx, t), lerp(az, bz, t)]);
        }
      }
      if (pts.length >= 2) {
        const last = pts[pts.length - 1];
        if (Math.abs(Number(last[0])) <= 1350 && Math.abs(Number(last[1])) <= 1350) {
          dense.push([Number(last[0]), Number(last[1])]);
        }
      }
      if (dense.length < 2) continue;

      let accumLen = 0;
      const startVert = vOffset;
      for (let i = 0; i < dense.length; i++) {
        const [x, z] = dense[i];
        const prev = dense[Math.max(0, i - 1)];
        const next = dense[Math.min(dense.length - 1, i + 1)];
        let tx = next[0] - prev[0];
        let tz = next[1] - prev[1];
        const tl = Math.hypot(tx, tz) || 1;
        tx /= tl;
        tz /= tl;
        const rx = -tz;
        const rz = tx;

        if (i > 0) accumLen += Math.hypot(x - dense[i - 1][0], z - dense[i - 1][1]);

        const lx = x - rx * halfW;
        const lz = z - rz * halfW;
        const rrx = x + rx * halfW;
        const rrz = z + rz * halfW;

        const lift = ROAD_CLEARANCE_M + (road.hw === "primary" ? 0.05 : road.hw === "secondary" ? 0.03 : 0.01);
        const cy = this.sampleHeight(x, z);
        const ly = Math.max(this.sampleHeight(lx, lz), cy) + lift;
        const ry = Math.max(this.sampleHeight(rrx, rrz), cy) + lift;

        positions.push(lx, ly, lz, rrx, ry, rrz);
        normals.push(0, 1, 0, 0, 1, 0);
        const vCoord = accumLen / 16.0;
        uvs.push(0, vCoord, 1, vCoord);
        vOffset += 2;
      }

      const segCount = dense.length - 1;
      for (let i = 0; i < segCount; i++) {
        const a = startVert + i * 2;
        const b = a + 1;
        const c = a + 2;
        const d = a + 3;
        indices.push(a, b, c, b, d, c);
      }
    }

    if (!positions.length) return;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
    geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    geo.computeVertexNormals();

    this.asphaltMaterial = new THREE.MeshStandardMaterial({
      map: this.asphaltTextures.map,
      bumpMap: this.asphaltTextures.bumpMap,
      bumpScale: 0.06,
      color: 0x8a929e,
      roughness: 0.84,
      metalness: 0.03,
      side: THREE.DoubleSide,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    });

    const roadMesh = new THREE.Mesh(geo, this.asphaltMaterial);
    roadMesh.receiveShadow = true;
    roadMesh.name = "Portland_Road_Ribbons";
    this.fallbackRoadMesh = roadMesh;
    this.worldGroup.add(roadMesh);
  }

  // ---- Buildings (colliders + temporary stand-in boxes replaced inside 440m by buildings_inner_v4.glb!) ----
  _buildBuildings() {
    let raw = Array.isArray(this.data.buildings) ? this.data.buildings : [];
    if (raw.length === 0) {
      raw = this._generateFallbackBuildings();
    }

    this.rawBuildingEntries = [];
    for (const b of raw) {
      const cx = Number(b[0] ?? 0);
      const cz = Number(b[1] ?? 0);
      const w = clamp(Number(b[2] ?? 10), 4, 80);
      const d = clamp(Number(b[3] ?? 10), 4, 80);
      const yaw = Number(b[4] ?? 0);
      const groundY = this.sampleHeight(cx, cz);
      const rawBase = Number(b[5] ?? groundY);
      const baseY = Math.abs(rawBase - groundY) < 25 ? rawBase : groundY;
      const rawTop = Number(b[6] ?? baseY + 7.5);
      const h = clamp(rawTop - rawBase, 3.6, 36.0);
      const styleId = Math.abs(Math.floor(Number(b[7] ?? 0))) % 6;

      if (cx > -30 && cx < 26 && cz > -24 && cz < 24) continue;
      if (cx > -168 && cx < -46 && cz > -326 && cz < -160) continue;
      if (Math.abs(cx - (this.chavezX + 0.015 * cz)) < 11) continue;

      this.rawBuildingEntries.push({ cx, cz, w, d, h, yaw, baseY, styleId });
      this._addBuildingCollider(cx, cz, w, d, yaw);
    }

    // Every further house is solid as well: flat [x, z, w, d, yaw, ...] in decimetres and hundredths of a radian
    const outer = Array.isArray(this.data.colliders) ? this.data.colliders : [];
    for (let i = 0; i + 4 < outer.length; i += 5) {
      const cx = outer[i] * 0.1;
      const cz = outer[i + 1] * 0.1;
      if (Math.abs(cx - (this.chavezX + 0.015 * cz)) < 11) continue;
      if (cx > -30 && cx < 26 && cz > -24 && cz < 24) continue;
      this._addBuildingCollider(cx, cz, outer[i + 2] * 0.1, outer[i + 3] * 0.1, outer[i + 4] * 0.01);
    }

    this._rebuildFallbackBuildings();
  }

  _addBuildingCollider(cx, cz, w, d, yaw) {
    const c = { cx, cz, hx: w * 0.5, hz: d * 0.5, cos: Math.cos(-yaw), sin: Math.sin(-yaw) };
    this.buildingColliders.push(c);
    this._insertColliderIntoGrid(c);
    return c;
  }

  _insertColliderIntoGrid(c) {
    const ex = c.hx * Math.abs(c.cos) + c.hz * Math.abs(c.sin) + COLLIDER_GRID_PAD_M;
    const ez = c.hx * Math.abs(c.sin) + c.hz * Math.abs(c.cos) + COLLIDER_GRID_PAD_M;
    for (let gx = Math.floor((c.cx - ex) / COLLIDER_GRID_M); gx <= Math.floor((c.cx + ex) / COLLIDER_GRID_M); gx++) {
      for (let gz = Math.floor((c.cz - ez) / COLLIDER_GRID_M); gz <= Math.floor((c.cz + ez) / COLLIDER_GRID_M); gz++) {
        const key = `${gx}_${gz}`;
        let bucket = this._colliderGrid.get(key);
        if (!bucket) {
          bucket = [];
          this._colliderGrid.set(key, bucket);
        }
        bucket.push(c);
      }
    }
  }

  _removeHeroWallColliders(heroId) {
    const walls = this._heroWallColliders.get(heroId);
    if (walls && walls.length) {
      const wallSet = new Set(walls);
      for (const c of walls) {
        const ex = c.hx * Math.abs(c.cos) + c.hz * Math.abs(c.sin) + COLLIDER_GRID_PAD_M;
        const ez = c.hx * Math.abs(c.sin) + c.hz * Math.abs(c.cos) + COLLIDER_GRID_PAD_M;
        for (let gx = Math.floor((c.cx - ex) / COLLIDER_GRID_M); gx <= Math.floor((c.cx + ex) / COLLIDER_GRID_M); gx++) {
          for (let gz = Math.floor((c.cz - ez) / COLLIDER_GRID_M); gz <= Math.floor((c.cz + ez) / COLLIDER_GRID_M); gz++) {
            const key = `${gx}_${gz}`;
            const bucket = this._colliderGrid.get(key);
            if (!bucket) continue;
            for (let i = bucket.length - 1; i >= 0; i--) {
              if (wallSet.has(bucket[i])) bucket.splice(i, 1);
            }
          }
        }
      }
      this._heroWallColliders.delete(heroId);
    }
    const disabled = this._heroDisabledGeneric.get(heroId);
    if (disabled) {
      for (const c of disabled) {
        if (c.disabledByHero === heroId) c.disabledByHero = null;
      }
      this._heroDisabledGeneric.delete(heroId);
    }
  }

  _extractHeroMarkers(heroId, gltfScene) {
    this._removeHeroWalkSurfaces(heroId);
    this._removeHeroWallColliders(heroId);

    const pos = new THREE.Vector3();
    const quat = new THREE.Quaternion();
    const scale = new THREE.Vector3();
    const ux = new THREE.Vector3();
    const uy = new THREE.Vector3();
    const uz = new THREE.Vector3();
    const heroWalls = [];
    const extractedWalks = [];

    gltfScene.traverse((o) => {
      const nm = o.name || "";
      if (!/^(FLOOR|RAMP|STAIR|STEP|SILL|BOX|OBOX)_/i.test(nm)) return;
      o.matrixWorld.decompose(pos, quat, scale);
      const sx = Math.abs(scale.x);
      const sy = Math.abs(scale.y);
      const sz = Math.abs(scale.z);
      if (sx < 0.04 || sy < 0.01 || sz < 0.04) return;

      ux.set(1, 0, 0).applyQuaternion(quat);
      uy.set(0, 1, 0).applyQuaternion(quat);
      uz.set(0, 0, 1).applyQuaternion(quat);

      if (/^SILL_/i.test(nm)) {
        const uzH = Math.hypot(uz.x, uz.z);
        if (uzH < 0.1 || sx < 0.05) return;
        const ox = uz.x / uzH;
        const oz = uz.z / uzH;
        const footX = pos.x + ox * ENTRY_RAMP_M;
        const footZ = pos.z + oz * ENTRY_RAMP_M;
        const footY = this.sampleHeight(footX, footZ);
        const rise = pos.y - footY;
        if (rise < 0.02) return;
        const s = this._registerWalkSurface({
          heroId,
          cx: pos.x + ox * (ENTRY_RAMP_M * 0.5),
          cz: pos.z + oz * (ENTRY_RAMP_M * 0.5),
          hx: sx * 0.5,
          hz: ENTRY_RAMP_M * 0.5 + 0.06,
          yaw: Math.atan2(ox, oz),
          topY: (pos.y + footY) * 0.5,
          baseY: footY,
          slopeX: -ox * (rise / ENTRY_RAMP_M),
          slopeZ: -oz * (rise / ENTRY_RAMP_M),
          isRamp: true,
        });
        extractedWalks.push(s);
        return;
      }

      if (/^(FLOOR|RAMP|STAIR|STEP)_/i.test(nm)) {
        if (uy.y < 0) uy.negate();
        if (uy.y < 0.3) return;
        const uxH = Math.hypot(ux.x, ux.z);
        const uzH = Math.hypot(uz.x, uz.z);
        const hx = sx * 0.5 * uxH;
        const hz = sz * 0.5 * uzH;
        if (hx < 0.04 || hz < 0.04) return;
        const hy = sy * 0.5;
        const cx = pos.x + uy.x * hy;
        const topY = pos.y + uy.y * hy;
        const cz = pos.z + uy.z * hy;
        const baseY = pos.y - uy.y * hy;
        const yaw = uxH >= uzH ? Math.atan2(-ux.z, ux.x) : Math.atan2(uz.x, uz.z);
        const slopeX = -uy.x / uy.y;
        const slopeZ = -uy.z / uy.y;
        const isRamp = /^(RAMP|STAIR|STEP)_/i.test(nm) || /_RAMP_/i.test(nm) || Math.hypot(slopeX, slopeZ) > 0.015;
        const s = this._registerWalkSurface({
          heroId,
          cx,
          cz,
          hx,
          hz,
          yaw,
          topY,
          baseY,
          slopeX,
          slopeZ,
          isRamp,
        });
        extractedWalks.push(s);
        return;
      }

      // BOX_ / OBOX_ solid wall markers (filtered vertically in resolveBuildingCollision so overhead canopies & low curbs never block!)
      const halfY = 0.5 * (Math.abs(ux.y) * sx + Math.abs(uy.y) * sy + Math.abs(uz.y) * sz);
      const minY = pos.y - halfY;
      const maxY = pos.y + halfY;
      const groundY = this.sampleHeight(pos.x, pos.z);
      if (maxY - minY < 0.42 || maxY - groundY < 0.42) return; // never block low curbs/steps/floor slabs
      const uxH = Math.hypot(ux.x, ux.z);
      const uzH = Math.hypot(uz.x, uz.z);
      const hx = Math.max(sx * 0.5 * uxH, 0.04);
      const hz = Math.max(sz * 0.5 * uzH, 0.04);
      const yaw = uxH >= uzH ? Math.atan2(-ux.z, ux.x) : Math.atan2(uz.x, uz.z);
      const c = {
        heroId,
        cx: pos.x,
        cz: pos.z,
        hx,
        hz,
        cos: Math.cos(yaw),
        sin: Math.sin(yaw),
        minY,
        maxY,
      };
      heroWalls.push(c);
    });

    // Fallback for heroes with very few FLOOR_ markers that expose named low exterior step/stoop/porch/ramp meshes
    if (extractedWalks.length < 2) {
      const meshBox = new THREE.Box3();
      const meshSize = new THREE.Vector3();
      const meshCenter = new THREE.Vector3();
      gltfScene.traverse((o) => {
        if (!o.isMesh || !o.name) return;
        if (!/(stair|step|stoop|porch|ramp|landing|platform)/i.test(o.name)) return;
        meshBox.setFromObject(o);
        if (meshBox.isEmpty()) return;
        meshBox.getSize(meshSize);
        meshBox.getCenter(meshCenter);
        const groundY = this.sampleHeight(meshCenter.x, meshCenter.z);
        if (meshSize.y > 0.55 || meshSize.x < 0.35 || meshSize.z < 0.25) return;
        if (meshBox.max.y < groundY + 0.04 || meshBox.max.y > groundY + 1.25) return;
        const alreadyCovered = extractedWalks.some(
          (w) => Math.abs(w.cx - meshCenter.x) < w.hx + 0.25 && Math.abs(w.cz - meshCenter.z) < w.hz + 0.25
        );
        if (alreadyCovered) return;
        const s = this._registerWalkSurface({
          heroId,
          cx: meshCenter.x,
          cz: meshCenter.z,
          hx: meshSize.x * 0.5,
          hz: meshSize.z * 0.5,
          yaw: 0,
          topY: meshBox.max.y,
          baseY: meshBox.min.y,
          slopeX: 0,
          slopeZ: 0,
          isRamp: /ramp|stair/i.test(o.name),
        });
        extractedWalks.push(s);
      });
    }

    if (heroWalls.length > 0) {
      // Disable overlapping generic city OBB boxes inside this hero's shell cut so doorways, vestibules & stairs stay open!
      const rawCut = HERO_SHELL_CUTS[heroId];
      if (rawCut) {
        const cutRects = Array.isArray(rawCut[0]) ? rawCut : [rawCut];
        const disabled = [];
        for (let i = 0; i < this.buildingColliders.length; i++) {
          const bc = this.buildingColliders[i];
          if (bc.disabledByHero) continue;
          for (let r = 0; r < cutRects.length; r++) {
            if (isInsideRect(bc.cx, bc.cz, cutRects[r], 1.5)) {
              bc.disabledByHero = heroId;
              disabled.push(bc);
              break;
            }
          }
        }
        if (disabled.length > 0) this._heroDisabledGeneric.set(heroId, disabled);
      }
      for (let i = 0; i < heroWalls.length; i++) {
        this._insertColliderIntoGrid(heroWalls[i]);
      }
      this._heroWallColliders.set(heroId, heroWalls);
    }
  }

  _rebuildFallbackBuildings() {
    // Clear existing synthetic building meshes
    while (this.fallbackBuildingsGroup.children.length > 0) {
      const child = this.fallbackBuildingsGroup.children.pop();
      this.fallbackBuildingsGroup.remove(child);
      if (child.geometry) child.geometry.dispose();
    }

    const buckets = [[], [], [], [], [], []];
    const roofs = [];

    const hideRadius = Number(this.data?.inner_mesh_radius_m) || INNER_BUILDINGS_HIDE_RADIUS;
    for (const entry of this.rawBuildingEntries) {
      // Once real Poly Haven PBR buildings_inner_v4.glb is mounted, hide ALL synthetic boxes inside inner_mesh_radius_m (390m)!
      // and the ones beyond it once buildings_outer_chunks_v4.glb stands there.
      if (Math.hypot(entry.cx, entry.cz) <= hideRadius ? this.innerBuildingsMounted : this.outerBuildingsMounted) {
        continue;
      }
      // Hide synthetic boxes overlapping any mounted hero landmark (Fred Meyer or V16 Phase 3 heroes)
      let hiddenByHero = false;
      for (const rect of this.heroCutRects) {
        if (isInsideRect(entry.cx, entry.cz, rect, 4.0)) {
          hiddenByHero = true;
          break;
        }
      }
      if (hiddenByHero) continue;

      buckets[entry.styleId].push(entry);
      if ((entry.styleId === 1 || entry.styleId === 2 || entry.styleId === 4) && entry.w < 22 && entry.d < 22 && entry.h < 12) {
        roofs.push(entry);
      }
    }

    const boxGeo = new THREE.BoxGeometry(1, 1, 1);
    const dummy = new THREE.Object3D();
    const tint = new THREE.Color();

    for (let s = 0; s < 6; s++) {
      const list = buckets[s];
      if (!list.length) continue;
      const inst = new THREE.InstancedMesh(boxGeo.clone(), this.facadeMaterials[s], list.length);
      inst.castShadow = false;
      inst.receiveShadow = true;
      inst.name = `Portland_Buildings_Style_${s}`;

      for (let i = 0; i < list.length; i++) {
        const b = list[i];
        dummy.position.set(b.cx, b.baseY + b.h * 0.5 - 0.35, b.cz);
        dummy.rotation.set(0, b.yaw, 0);
        dummy.scale.set(b.w, b.h + 0.7, b.d);
        dummy.updateMatrix();
        inst.setMatrixAt(i, dummy.matrix);
        const v = 0.88 + ((i * 37) % 25) * 0.008;
        tint.setRGB(v, v * (0.98 + ((i * 13) % 5) * 0.008), v * 0.97);
        inst.setColorAt(i, tint);
      }
      inst.instanceMatrix.needsUpdate = true;
      if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
      this.fallbackBuildingsGroup.add(inst);
    }
    boxGeo.dispose();

    if (roofs.length > 0) {
      const roofGeo = new THREE.ConeGeometry(Math.SQRT1_2, 1, 4);
      roofGeo.rotateY(Math.PI / 4);
      const roofMat = new THREE.MeshStandardMaterial({
        color: 0x3b4048,
        roughness: 0.88,
        metalness: 0.05,
      });
      const roofInst = new THREE.InstancedMesh(roofGeo, roofMat, roofs.length);
      roofInst.castShadow = false;
      roofInst.receiveShadow = true;
      roofInst.name = "Portland_Residential_Roofs";
      for (let i = 0; i < roofs.length; i++) {
        const b = roofs[i];
        const roofH = clamp(Math.min(b.w, b.d) * 0.24, 1.4, 3.6);
        dummy.position.set(b.cx, b.baseY + b.h + roofH * 0.5, b.cz);
        dummy.rotation.set(0, b.yaw, 0);
        dummy.scale.set(b.w + 0.6, roofH, b.d + 0.6);
        dummy.updateMatrix();
        roofInst.setMatrixAt(i, dummy.matrix);
        const shade = 0.78 + ((i * 19) % 10) * 0.03;
        tint.setRGB(shade, shade * 0.96, shade * 0.94);
        roofInst.setColorAt(i, tint);
      }
      roofInst.instanceMatrix.needsUpdate = true;
      if (roofInst.instanceColor) roofInst.instanceColor.needsUpdate = true;
      this.fallbackBuildingsGroup.add(roofInst);
    }
  }

  _generateFallbackBuildings() {
    const out = [];
    const rand = seededRand(1706);
    for (let x = -420; x <= 420; x += 38) {
      for (let z = -420; z <= 320; z += 44) {
        if (Math.abs(x - this.chavezX) < 26) continue;
        if (Math.abs(z + 156) < 22) continue;
        const isCommercial = Math.abs(z + 156) < 55 || Math.abs(x - this.chavezX) < 62;
        const w = isCommercial ? 16 + rand() * 14 : 9 + rand() * 6;
        const d = isCommercial ? 12 + rand() * 10 : 9 + rand() * 7;
        const baseY = this.sampleHeight(x, z);
        const h = isCommercial ? 7 + rand() * 8 : 5.5 + rand() * 3.5;
        const style = isCommercial ? [0, 3, 5][Math.floor(rand() * 3)] : [1, 2, 4][Math.floor(rand() * 3)];
        out.push([x + (rand() - 0.5) * 6, z + (rand() - 0.5) * 6, w, d, 0, baseY, baseY + h, style]);
      }
    }
    return out;
  }

  // ---- Trees: Temporary Stand-In Replaced by REAL 4-Species PNW GLBs (v10_tree_*.glb) ----
  _buildTrees() {
    let raw = Array.isArray(this.data.trees) ? this.data.trees : [];
    if (raw.length === 0) {
      const rand = seededRand(503);
      for (let i = 0; i < 240; i++) {
        const x = (rand() - 0.5) * 900;
        const z = (rand() - 0.5) * 900;
        raw.push([x, this.sampleHeight(x, z), z, 9 + rand() * 12, rand() > 0.45 ? 1 : 0]);
      }
    }

    const conifers = [];
    const broadleaf = [];
    for (const t of raw) {
      const x = Number(t[0] ?? 0);
      const yRaw = Number(t[1] ?? 0);
      const z = Number(t[2] ?? 0);
      const h = clamp(Number(t[3] ?? 12), 5, 28);
      const isConifer = Boolean(t[4]);
      if (this._onPad(x, z)) continue;
      if (Math.abs(x - this.chavezX) < 9.5) continue;
      if (Math.abs(z + 156) < 9.0) continue;
      const y = this.sampleHeight(x, z);
      const pt = { x, y: Math.abs(yRaw - y) < 12 ? yRaw : y, z, h };
      if (isConifer) conifers.push(pt);
      else broadleaf.push(pt);
    }

    this.treeRecords = { conifers, broadleaf };

    // Fast stand-in until real v10_tree_*.glb models stream in (completely removed upon load!)
    const dummy = new THREE.Object3D();
    const col = new THREE.Color();

    if (conifers.length > 0) {
      const parts = [];
      const addPart = (geo, r, g, b) => {
        const gNonIdx = geo.index ? geo.toNonIndexed() : geo;
        const cnt = gNonIdx.attributes.position.count;
        const cols = new Float32Array(cnt * 3);
        for (let i = 0; i < cnt; i++) {
          cols[i * 3] = r;
          cols[i * 3 + 1] = g;
          cols[i * 3 + 2] = b;
        }
        gNonIdx.setAttribute("color", new THREE.BufferAttribute(cols, 3));
        parts.push(gNonIdx);
      };
      const trunk = new THREE.CylinderGeometry(0.05, 0.09, 0.36, 6);
      trunk.translate(0, 0.18, 0);
      addPart(trunk, 0.10, 0.055, 0.03);
      const c1 = new THREE.ConeGeometry(0.32, 0.44, 7);
      c1.translate(0, 0.48, 0);
      addPart(c1, 0.035, 0.095, 0.042);
      const c2 = new THREE.ConeGeometry(0.25, 0.38, 7);
      c2.translate(0, 0.69, 0);
      addPart(c2, 0.045, 0.12, 0.052);
      const c3 = new THREE.ConeGeometry(0.16, 0.28, 7);
      c3.translate(0, 0.88, 0);
      addPart(c3, 0.055, 0.14, 0.062);

      const firGeo = mergeGeometries(parts, false);
      const firMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.9, metalness: 0.02 });
      const firInst = new THREE.InstancedMesh(firGeo, firMat, conifers.length);
      firInst.castShadow = true;
      firInst.receiveShadow = true;
      firInst.name = "Portland_Fallback_Conifers";
      for (let i = 0; i < conifers.length; i++) {
        const t = conifers[i];
        dummy.position.set(t.x, t.y - 0.15, t.z);
        dummy.rotation.set(0, (i * 1.618) % (Math.PI * 2), 0);
        const rScale = t.h * 0.72;
        dummy.scale.set(rScale, t.h, rScale);
        dummy.updateMatrix();
        firInst.setMatrixAt(i, dummy.matrix);
        const shade = 0.84 + ((i * 23) % 10) * 0.032;
        col.setRGB(shade, shade * 1.03, shade * 0.96);
        firInst.setColorAt(i, col);
      }
      firInst.instanceMatrix.needsUpdate = true;
      if (firInst.instanceColor) firInst.instanceColor.needsUpdate = true;
      this.fallbackConiferMesh = firInst;
      this.worldGroup.add(firInst);
    }

    if (broadleaf.length > 0) {
      const parts = [];
      const addPart = (geo, r, g, b) => {
        const gNonIdx = geo.index ? geo.toNonIndexed() : geo;
        const cnt = gNonIdx.attributes.position.count;
        const cols = new Float32Array(cnt * 3);
        for (let i = 0; i < cnt; i++) {
          cols[i * 3] = r;
          cols[i * 3 + 1] = g;
          cols[i * 3 + 2] = b;
        }
        gNonIdx.setAttribute("color", new THREE.BufferAttribute(cols, 3));
        parts.push(gNonIdx);
      };
      const trunk = new THREE.CylinderGeometry(0.055, 0.09, 0.48, 6);
      trunk.translate(0, 0.24, 0);
      addPart(trunk, 0.11, 0.068, 0.04);
      const s1 = new THREE.DodecahedronGeometry(0.32, 0);
      s1.translate(0, 0.66, 0);
      addPart(s1, 0.068, 0.16, 0.052);
      const s2 = new THREE.DodecahedronGeometry(0.24, 0);
      s2.translate(0.16, 0.59, 0.12);
      addPart(s2, 0.088, 0.19, 0.065);
      const s3 = new THREE.DodecahedronGeometry(0.22, 0);
      s3.translate(-0.15, 0.62, -0.1);
      addPart(s3, 0.055, 0.135, 0.045);

      const oakGeo = mergeGeometries(parts, false);
      const oakMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.88, metalness: 0.02 });
      const oakInst = new THREE.InstancedMesh(oakGeo, oakMat, broadleaf.length);
      oakInst.castShadow = true;
      oakInst.receiveShadow = true;
      oakInst.name = "Portland_Fallback_Broadleaves";
      for (let i = 0; i < broadleaf.length; i++) {
        const t = broadleaf[i];
        dummy.position.set(t.x, t.y - 0.15, t.z);
        dummy.rotation.set(0, (i * 2.399) % (Math.PI * 2), 0);
        const rScale = t.h * 0.78;
        dummy.scale.set(rScale, t.h, rScale);
        dummy.updateMatrix();
        oakInst.setMatrixAt(i, dummy.matrix);
        const shade = 0.86 + ((i * 17) % 8) * 0.03;
        col.setRGB(shade, shade * 1.04, shade * 0.88);
        oakInst.setColorAt(i, col);
      }
      oakInst.instanceMatrix.needsUpdate = true;
      if (oakInst.instanceColor) oakInst.instanceColor.needsUpdate = true;
      this.fallbackBroadleafMesh = oakInst;
      this.worldGroup.add(oakInst);
    }
  }

  // ---- REAL 4-Species PNW Trees (v10_tree_*.glb) with Alpha-Cutout Leaves & GPU Instancing ----
  installTreeSpeciesGLB(speciesKey, gltfScene) {
    if (!gltfScene) return;
    gltfScene.updateMatrixWorld(true);

    const overallBox = new THREE.Box3().setFromObject(gltfScene);
    const modelH = Math.max(overallBox.max.y - overallBox.min.y, 1.0);
    const minY = overallBox.min.y;

    const primitives = [];
    gltfScene.traverse((child) => {
      if (!child.isMesh || !child.geometry) return;
      const geo = child.geometry.clone();
      geo.applyMatrix4(child.matrixWorld);
      if (Math.abs(minY) > 0.01) geo.translate(0, -minY, 0);

      const rawMat = Array.isArray(child.material) ? child.material[0] : child.material;
      const mat = rawMat ? rawMat.clone() : new THREE.MeshStandardMaterial({ color: 0x3b5932, roughness: 0.85 });
      const nm = `${child.name || ""} ${mat.name || ""}`.toLowerCase();
      const isFoliage =
        /foliage|leaf|leaves|needle|blossom|canopy|crown|frond/i.test(nm) ||
        Boolean(mat.alphaMap) ||
        Boolean(mat.transparent) ||
        (mat.alphaTest !== undefined && mat.alphaTest > 0);

      if (mat.map) mat.map.anisotropy = Math.min(this.maxAnisotropy, 8);
      if (geo.attributes.color) mat.vertexColors = true;

      if (isFoliage) {
        mat.alphaTest = 0.42;
        mat.transparent = false;
        mat.side = THREE.DoubleSide;
        mat.depthWrite = true;
        mat.roughness = Math.max(mat.roughness ?? 0.78, 0.72);
        mat.metalness = 0.0;
        mat.envMapIntensity = 0.65;
      } else {
        mat.roughness = Math.max(mat.roughness ?? 0.9, 0.86);
        mat.metalness = 0.0;
        mat.envMapIntensity = 0.5;
      }

      primitives.push({ geo, mat, isFoliage, farGeo: isFoliage ? this._sparseFoliage(geo) : null });
    });

    if (!primitives.length) return;
    this.realTreeTemplates.set(speciesKey, { primitives, modelH });

    if (speciesKey === "douglas_fir") {
      this._rebuildRealConiferTrees();
    } else {
      this._rebuildRealBroadleafTrees();
    }
  }

  // Keeps every third leaf card (connected piece of mesh), scaled up around its own middle so the crown stays just as dense
  _sparseFoliage(geo) {
    const pos = geo.attributes.position;
    const idx = geo.index ? geo.index.array : Uint32Array.from({ length: pos.count }, (_, i) => i);
    const parent = Uint32Array.from({ length: pos.count }, (_, i) => i);
    const find = (i) => {
      while (parent[i] !== i) i = parent[i] = parent[parent[i]];
      return i;
    };
    const at = new Map(); // vertices split by normals or UVs still belong to one card
    for (let i = 0; i < pos.count; i++) {
      const key = `${Math.round(pos.getX(i) * 500)}_${Math.round(pos.getY(i) * 500)}_${Math.round(pos.getZ(i) * 500)}`;
      if (at.has(key)) parent[find(i)] = find(at.get(key));
      else at.set(key, i);
    }
    for (let i = 0; i < idx.length; i += 3) {
      parent[find(idx[i + 1])] = find(idx[i]);
      parent[find(idx[i + 2])] = find(idx[i]);
    }
    const cards = new Map();
    for (let i = 0; i < pos.count; i++) {
      const root = find(i);
      let c = cards.get(root);
      if (!c) cards.set(root, (c = { n: 0, x: 0, y: 0, z: 0, keep: cards.size % 3 === 0 }));
      c.n++;
      c.x += pos.getX(i);
      c.y += pos.getY(i);
      c.z += pos.getZ(i);
    }
    if (cards.size < 60) return null; // one solid crown, nothing to thin out
    const far = geo.clone();
    const fp = far.attributes.position;
    for (let i = 0; i < fp.count; i++) {
      const c = cards.get(find(i));
      fp.setXYZ(i, lerp(c.x / c.n, fp.getX(i), 1.62), lerp(c.y / c.n, fp.getY(i), 1.62), lerp(c.z / c.n, fp.getZ(i), 1.62));
    }
    far.setIndex(Array.from(idx).filter((_, i) => cards.get(find(idx[i - (i % 3)])).keep));
    return far;
  }

  _clearGroupInstancedMeshes(group) {
    while (group.children.length > 0) {
      const child = group.children.pop();
      group.remove(child);
    }
  }

  _createTreeBatch(group, tpl, allRecords, batchName) {
    const records = allRecords.filter((t) => !t.down);
    if (!tpl || !records.length) return;
    const dummy = new THREE.Object3D();
    const tint = new THREE.Color();

    // Spatial chunking so Three.js frustum-culls & distance-culls off-screen PNW trees
    // (cuts per-frame tree rasterization from ~2.8M tris down to ~220K with ZERO quality drop!)
    const CELL = TREE_CELL_M;
    const cells = new Map();
    for (let i = 0; i < records.length; i++) {
      const t = records[i];
      const cx = Math.floor(t.x / CELL);
      const cz = Math.floor(t.z / CELL);
      const key = `${cx}_${cz}`;
      let arr = cells.get(key);
      if (!arr) {
        arr = [];
        cells.set(key, arr);
      }
      arr.push(t);
    }

    for (const [cellKey, cellRecs] of cells.entries()) {
      let sumX = 0;
      let sumZ = 0;
      for (let i = 0; i < cellRecs.length; i++) {
        sumX += cellRecs[i].x;
        sumZ += cellRecs[i].z;
      }
      const center = { x: sumX / cellRecs.length, z: sumZ / cellRecs.length };
      center.r = Math.max(...cellRecs.map((t) => Math.hypot(t.x - center.x, t.z - center.z))) + 8;

      for (const t of cellRecs) t.slots = [];
      for (let pIdx = 0; pIdx < tpl.primitives.length; pIdx++) {
        const prim = tpl.primitives[pIdx];
        const inst = new THREE.InstancedMesh(prim.geo, prim.mat, cellRecs.length);
        inst.castShadow = true;
        inst.receiveShadow = true;
        inst.frustumCulled = true;
        inst.name = `${batchName}_${cellKey}_P${pIdx}`;
        inst.userData.chunkCenter = center;

        for (let i = 0; i < cellRecs.length; i++) {
          const t = cellRecs[i];
          const sY = clamp(t.h / tpl.modelH, 0.45, 2.6);
          const sXZ = sY * (0.90 + hashXZ(t.x + 11, t.z - 7) * 0.22);
          dummy.position.set(t.x, t.y - 0.12, t.z);
          dummy.rotation.set(0, hashXZ(t.x, t.z) * Math.PI * 2, 0);
          dummy.scale.set(sXZ, sY, sXZ);
          dummy.updateMatrix();
          inst.setMatrixAt(i, dummy.matrix);
          t.slots.push({ inst, i });

          if (prim.isFoliage) {
            const shade = 0.86 + hashXZ(t.z, t.x) * 0.24;
            tint.setRGB(shade, shade * 1.02, shade * 0.96);
            inst.setColorAt(i, tint);
          }
        }
        inst.instanceMatrix.needsUpdate = true;
        if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
        inst.computeBoundingBox();
        inst.computeBoundingSphere();
        group.add(inst);
        if (prim.farGeo) {
          const far = new THREE.InstancedMesh(prim.farGeo, prim.mat, cellRecs.length);
          far.instanceMatrix = inst.instanceMatrix; // shared: a felled tree disappears from both
          far.instanceColor = inst.instanceColor;
          far.boundingSphere = inst.boundingSphere;
          far.name = `${inst.name}_Far`;
          far.userData = { chunkCenter: center, lod: 1 };
          inst.userData.lod = 0;
          group.add(far);
        }
      }
    }
    this.updateTreeChunkVisibility(
      this._lastTreeFocusX ?? 0,
      this._lastTreeFocusZ ?? 0,
      this._lastTreeMaxDist ?? 760
    );
  }

  updateTreeChunkVisibility(px, pz, maxDist = 760) {
    this._lastTreeFocusX = px;
    this._lastTreeFocusZ = pz;
    this._lastTreeMaxDist = maxDist;
    const groups = [this.realConiferGroup, this.realBroadleafGroup];
    for (const grp of groups) {
      if (!grp) continue;
      for (let i = 0; i < grp.children.length; i++) {
        const child = grp.children[i];
        const c = child.userData?.chunkCenter;
        if (!c) continue;
        const d = Math.hypot(c.x - px, c.z - pz);
        const { lod } = child.userData;
        const isFar = d - c.r > TREE_LOD_M[this.isTouch ? 0 : 1];
        child.visible = d <= maxDist && (lod === undefined || (lod === 1) === isFar);
        // Leaves are the costliest thing in the shadow pass: only the chunks the shadow box can touch go through it
        child.castShadow = d - c.r < SHADOW_REACH_M;
      }
    }
  }

  _rebuildRealConiferTrees() {
    const firTpl = this.realTreeTemplates.get("douglas_fir");
    if (!firTpl) return;
    this._clearGroupInstancedMeshes(this.realConiferGroup);
    this._createTreeBatch(this.realConiferGroup, firTpl, this.treeRecords.conifers, "PNW_DouglasFir");

    // Completely remove primitive cone trees!
    if (this.fallbackConiferMesh) {
      this.worldGroup.remove(this.fallbackConiferMesh);
      this.fallbackConiferMesh.geometry?.dispose();
      this.fallbackConiferMesh = null;
    }
  }

  _rebuildRealBroadleafTrees() {
    const available = [];
    if (this.realTreeTemplates.has("bigleaf_maple")) available.push("bigleaf_maple");
    if (this.realTreeTemplates.has("oregon_oak")) available.push("oregon_oak");
    if (this.realTreeTemplates.has("flowering_cherry")) available.push("flowering_cherry");
    if (!available.length) return;

    this._clearGroupInstancedMeshes(this.realBroadleafGroup);

    const bySpecies = new Map(available.map((k) => [k, []]));
    for (const t of this.treeRecords.broadleaf) {
      const h = hashXZ(t.x * 0.73, t.z * 0.91);
      let chosen = available[0];
      if (available.length === 3) {
        // Authentic Portland urban canopy mix: 48% Bigleaf Maple, 34% Oregon White Oak, 18% Flowering Cherry!
        if (h < 0.48) chosen = "bigleaf_maple";
        else if (h < 0.82) chosen = "oregon_oak";
        else chosen = "flowering_cherry";
      } else if (available.length === 2) {
        chosen = h < 0.58 ? available[0] : available[1];
      }
      bySpecies.get(chosen).push(t);
    }

    for (const [speciesKey, recs] of bySpecies.entries()) {
      this._createTreeBatch(
        this.realBroadleafGroup,
        this.realTreeTemplates.get(speciesKey),
        recs,
        `PNW_${speciesKey}`
      );
    }

    // Completely remove primitive dodecahedron broadleaf trees!
    if (this.fallbackBroadleafMesh) {
      this.worldGroup.remove(this.fallbackBroadleafMesh);
      this.fallbackBroadleafMesh.geometry?.dispose();
      this.fallbackBroadleafMesh = null;
    }
  }

  // ---- REAL Desktop World GLB Mounting & Mobile-Safe GPU Memory Hygiene ----
  _scheduleBitmapClose(img) {
    if (!img || typeof img.close !== "function") return;
    if (!this._deferredBitmapClose) this._deferredBitmapClose = new Set();
    if (this._deferredBitmapClose.has(img)) return;
    this._deferredBitmapClose.add(img);
    queueMicrotask(() => {
      this._deferredBitmapClose.delete(img);
      try { img.close(); } catch {}
    });
  }

  // Deduplicated by tex.source so shared ORM (ao/roughness/metalness) and multi-chunk materials
  // share ONE downscaled CanvasTexture and never detach a live ImageBitmap before upload.
  _downscaleTexture(tex, maxDim, isColor) {
    if (!tex || !tex.source) return tex;
    if (!this._slimTexCache) this._slimTexCache = new WeakMap();
    let perSource = this._slimTexCache.get(tex.source);
    if (!perSource) {
      perSource = new Map();
      this._slimTexCache.set(tex.source, perSource);
    }
    const cacheKey = `${maxDim}_${isColor ? 1 : 0}`;
    const existing = perSource.get(cacheKey);
    if (existing) return existing;

    const img = tex.image;
    const w = img?.width || 0;
    const h = img?.height || 0;
    if (!w || !h || (w <= maxDim && h <= maxDim)) {
      perSource.set(cacheKey, tex);
      return tex;
    }
    const scale = maxDim / Math.max(w, h);
    const nw = Math.max(16, Math.round(w * scale));
    const nh = Math.max(16, Math.round(h * scale));
    const c = document.createElement("canvas");
    c.width = nw;
    c.height = nh;
    const ctx = c.getContext("2d");
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, 0, 0, nw, nh);
    const small = new THREE.CanvasTexture(c);
    small.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    small.wrapS = tex.wrapS;
    small.wrapT = tex.wrapT;
    small.flipY = tex.flipY;
    small.repeat.copy(tex.repeat);
    small.offset.copy(tex.offset);
    small.center.copy(tex.center);
    small.rotation = tex.rotation;
    small.anisotropy = this.maxAnisotropy;
    perSource.set(cacheKey, small);
    tex.dispose();
    this._scheduleBitmapClose(img);
    return small;
  }

  _polishTexturesAnisotropy(mat, opts = {}) {
    if (!mat) return;
    if (mat.userData?._polished) return;
    if (!mat.userData) mat.userData = {};
    mat.userData._polished = true;

    const maxAlbedo = this.isPhone ? (opts.maxAlbedo || 512) : 0;
    const maxSecondary = this.isPhone ? 256 : (this.isTouch ? 512 : 0);
    const dropNormals = this.isPhone && !opts.keepNormals;
    const dropPbrMaps = this.isPhone && !opts.keepPbrMaps;

    // On iPhone, drop normalMap (and secondary ORM maps on world/building layers where scalar roughness/metalness handles dry & wet rain sheen!)
    // Saves >110 MB GPU VRAM so iOS Safari WebContent stays far below the Jetsam kill limit on 4-6 GB iPhones!
    if (dropNormals && mat.normalMap) {
      const oldN = mat.normalMap;
      mat.normalMap = null;
      this._scheduleBitmapClose(oldN.image);
      oldN.dispose();
    }
    if (dropPbrMaps) {
      for (const pk of ["roughnessMap", "metalnessMap", "aoMap"]) {
        if (!mat[pk]) continue;
        const oldP = mat[pk];
        mat[pk] = null;
        this._scheduleBitmapClose(oldP.image);
        oldP.dispose();
      }
      if (mat.roughness === 1.0 && !/glass|chrome|metal/i.test(mat.name || "")) mat.roughness = 0.84;
      if (mat.metalness === 1.0 && !/chrome|steel|stainless|metal|brass/i.test(mat.name || "")) mat.metalness = 0.08;
    }

    for (const k of ["map", "emissiveMap"]) {
      if (!mat[k]) continue;
      if (maxAlbedo > 0) mat[k] = this._downscaleTexture(mat[k], maxAlbedo, true);
      mat[k].anisotropy = this.maxAnisotropy;
    }
    for (const k of ["normalMap", "roughnessMap", "metalnessMap", "aoMap"]) {
      if (!mat[k]) continue;
      if (maxSecondary > 0) mat[k] = this._downscaleTexture(mat[k], maxSecondary, false);
      mat[k].anisotropy = this.maxAnisotropy;
    }
  }

  optimizeVehicleTextures(root, opts = {}) {
    if (!root) return;
    const seen = new Set();
    root.traverse((o) => {
      if (!o.isMesh) return;
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
        if (!m || seen.has(m)) continue;
        seen.add(m);
        this._polishTexturesAnisotropy(m, opts);
      }
    });
  }

  // Frees CPU-side TypedArrays immediately after WebGL2 bufferData() upload (cuts RAM in half on iOS & Desktop!).
  _releaseCpuGeometry(root, keepPosForClip = false) {
    if (!root) return;
    const seen = new Set();
    root.traverse((o) => {
      if (!o.isMesh || !o.geometry || seen.has(o.geometry)) return;
      const geo = o.geometry;
      seen.add(geo);
      if (!geo.boundingBox) geo.computeBoundingBox();
      if (!geo.boundingSphere) geo.computeBoundingSphere();
      for (const [name, attr] of Object.entries(geo.attributes)) {
        if (!attr || attr.isInterleavedBufferAttribute) continue;
        if (keepPosForClip && name === "position") continue;
        if (attr.onUpload) attr.onUpload(function () { this.array = null; });
      }
      if (!keepPosForClip && geo.index && !geo.index.isInterleavedBufferAttribute && geo.index.onUpload) {
        geo.index.onUpload(function () { this.array = null; });
      }
    });
  }

  // On iPhone, drop off-horizon 4x4 grid chunks beyond maxRadiusM BEFORE GPU upload (keeps seamless 2.2 km core at 1/3 RAM!)
  _pruneFarChunksOnPhone(root, maxRadiusM = 1150, nameRegex = null) {
    if (!this.isPhone || !root) return;
    root.updateMatrixWorld(true);
    const box = new THREE.Box3();
    const center = new THREE.Vector3();
    const toRemove = [];
    root.traverse((o) => {
      if (!o.isMesh) return;
      if (nameRegex && !nameRegex.test(o.name || "")) return;
      box.setFromObject(o);
      if (box.isEmpty()) return;
      box.getCenter(center);
      if (Math.hypot(center.x, center.z) > maxRadiusM) {
        toRemove.push(o);
      }
    });
    for (const o of toRemove) {
      if (o.parent) o.parent.remove(o);
      if (o.geometry) o.geometry.dispose();
    }
  }

  mountTerrainGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realTerrainRoot) this.worldGroup.remove(this.realTerrainRoot);

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    gltfScene.position.set(0, box.max.y < 35 ? this.st9Z0 : 0, 0);

    gltfScene.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = false;
      o.receiveShadow = true;
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (!m) continue;
        this._polishTexturesAnisotropy(m, { maxAlbedo: 1024 });
        if (o.geometry?.attributes?.color) m.vertexColors = true;
        const nm = (m.name || "").toLowerCase();
        if (nm.includes("water") || nm.includes("reservoir") || nm.includes("pond")) {
          m.roughness = 0.14;
          m.metalness = 0.22;
          m.envMapIntensity = 1.45;
        } else {
          m.roughness = Math.max(m.roughness ?? 0.9, 0.88);
          m.metalness = 0.0;
          m.envMapIntensity = 0.45;
          if (/ortho/.test(nm)) this._detailOrtho(m);
        }
      }
    });

    this._releaseCpuGeometry(gltfScene, false);
    this.realTerrainRoot = gltfScene;
    this.worldGroup.add(gltfScene);

    // Hide procedural green DEM stand-in seamlessly so real 20cm Summer 2024 PortlandMaps HD Ortho takes over!
    if (this.fallbackTerrainMesh) {
      this.fallbackTerrainMesh.visible = false;
    }
  }

  // At 1024 px the aerial photo has 80 cm pixels: up close its green and shaded parts smear into blue water. It keeps deciding
  // what is lawn and how bright it is, and a tiling lawn texture supplies the blades.
  _detailOrtho(mat) {
    if (!this._lawnTex) {
      const c = document.createElement("canvas");
      c.width = c.height = 512;
      const ctx = c.getContext("2d");
      const rand = seededRand(2024);
      ctx.fillStyle = "rgb(112, 124, 66)";
      ctx.fillRect(0, 0, 512, 512);
      const wrapped = (x, y, draw) => {
        for (const ox of [0, -512, 512]) for (const oy of [0, -512, 512]) if (x + ox > -40 && x + ox < 552 && y + oy > -40 && y + oy < 552) draw(x + ox, y + oy);
      };
      for (let i = 0; i < 150; i++) {
        const r = 14 + rand() * 24;
        const dry = rand() < 0.4;
        const tone = `${dry ? 150 : 84}, ${dry ? 142 : 112}, ${dry ? 88 : 48}`;
        wrapped(rand() * 512, rand() * 512, (x, y) => {
          const g = ctx.createRadialGradient(x, y, 0, x, y, r);
          g.addColorStop(0, `rgba(${tone}, 0.3)`);
          g.addColorStop(1, `rgba(${tone}, 0)`);
          ctx.fillStyle = g;
          ctx.fillRect(x - r, y - r, r * 2, r * 2);
        });
      }
      for (let i = 0; i < 15000; i++) {
        const v = rand();
        const a = rand() * 6.283;
        const l = 4 + rand() * 7;
        ctx.strokeStyle = `rgba(${Math.floor(70 + v * 100)}, ${Math.floor(88 + v * 92)}, ${Math.floor(34 + v * 52)}, 0.55)`;
        wrapped(rand() * 512, rand() * 512, (x, y) => {
          ctx.beginPath();
          ctx.moveTo(x, y);
          ctx.lineTo(x + Math.cos(a) * l, y + Math.sin(a) * l);
          ctx.stroke();
        });
      }
      this._lawnTex = new THREE.CanvasTexture(c);
      this._lawnTex.colorSpace = THREE.SRGBColorSpace;
      this._lawnTex.wrapS = this._lawnTex.wrapT = THREE.RepeatWrapping;
      this._lawnTex.anisotropy = Math.min(this.maxAnisotropy, 8);
    }
    mat.onBeforeCompile = (shader) => {
      shader.uniforms.uLawn = { value: this._lawnTex };
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nvarying vec3 vGround;")
        .replace("#include <begin_vertex>", "#include <begin_vertex>\nvGround = (modelMatrix * vec4(position, 1.0)).xyz;");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", "#include <common>\nvarying vec3 vGround;\nuniform sampler2D uLawn;")
        .replace("#include <map_fragment>", `#include <map_fragment>
          float orthoLum = dot(diffuseColor.rgb, vec3(0.3, 0.55, 0.15));
          // Roofs, drives and pavement are bright and grey. Lawns and the tree shade over them are dark, or greener than red
          float lawn = max(smoothstep(0.0, 0.035, diffuseColor.g - diffuseColor.r), smoothstep(0.16, 0.07, orthoLum));
          vec3 blades = texture2D(uLawn, vGround.xz * 0.37).rgb * 0.62 + texture2D(uLawn, vGround.zx * 0.071).rgb * 0.38;
          float grain = dot(blades, vec3(0.33)) / 0.145;
          vec3 turf = blades * clamp(0.42 + orthoLum * 3.4, 0.5, 1.25);
          diffuseColor.rgb = mix(diffuseColor.rgb * mix(1.0, grain, 0.3), turf, lawn * 0.9);`);
    };
    mat.customProgramCacheKey = () => "station9-ortho-lawn";
  }

  mountRoadsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realRoadsRoot) this.worldGroup.remove(this.realRoadsRoot);

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    gltfScene.position.set(0, box.max.y < 35 ? this.st9Z0 : 0, 0);
    this._pruneFarChunksOnPhone(gltfScene, 1150);

    const seenMats = new Set();
    gltfScene.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = false;
      o.receiveShadow = true;
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (!m) continue;
        this._polishTexturesAnisotropy(m);
        if (o.geometry?.attributes?.color) m.vertexColors = true;
        m.polygonOffset = true;
        m.polygonOffsetFactor = -1;
        m.polygonOffsetUnits = -1;
        if (!seenMats.has(m)) {
          seenMats.add(m);
          this.realRoadMaterials.push({
            mat: m,
            baseRoughness: clamp(m.roughness ?? 0.78, 0.45, 0.95),
            baseMetalness: clamp(m.metalness ?? 0.04, 0.0, 0.25),
          });
        }
      }
    });

    this._releaseCpuGeometry(gltfScene, false);
    this.realRoadsRoot = gltfScene;
    this.realRoadsMounted = true;
    this.worldGroup.add(gltfScene);

    // Hide procedural road ribbons so real PBOT seamless asphalt + crosswalks + bike boxes shine!
    if (this.fallbackRoadMesh) {
      this.fallbackRoadMesh.visible = false;
    }
    this._applyWeatherToMaterialLists(WEATHER_PRESETS[this.weatherKey] || WEATHER_PRESETS.day);
  }

  mountSidewalksGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realSidewalksRoot) this.worldGroup.remove(this.realSidewalksRoot);

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    gltfScene.position.set(0, box.max.y < 35 ? this.st9Z0 : 0, 0);
    this._pruneFarChunksOnPhone(gltfScene, 1150);

    gltfScene.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = false;
      o.receiveShadow = true;
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (!m) continue;
        this._polishTexturesAnisotropy(m);
        if (o.geometry?.attributes?.color) m.vertexColors = true;
        m.roughness = Math.max(m.roughness ?? 0.85, 0.80);
        m.envMapIntensity = 0.55;
        this._contactShadeKerb(m);
      }
    });

    this._releaseCpuGeometry(gltfScene, false);
    this.realSidewalksRoot = gltfScene;
    this.worldGroup.add(gltfScene);
  }

  // Kerb faces sit in the gutter, where little sky reaches them: darken everything that is not level
  _contactShadeKerb(mat) {
    if (mat.userData.kerbShaded) return;
    mat.userData.kerbShaded = true;
    mat.onBeforeCompile = (shader) => {
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nvarying float vUpness;")
        .replace("#include <beginnormal_vertex>", "#include <beginnormal_vertex>\nvUpness = abs(normalize(mat3(modelMatrix) * objectNormal).y);");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", "#include <common>\nvarying float vUpness;")
        .replace("#include <map_fragment>", "#include <map_fragment>\ndiffuseColor.rgb *= mix(0.72, 1.0, smoothstep(0.25, 0.97, vUpness));");
    };
    mat.customProgramCacheKey = () => "station9-kerb-ao";
  }

  // Common to every city-wide layer: stand it at its elevation, set shadows, sharpen textures, turn vertex colours on
  _prepareLayer(gltfScene, perMaterial, castShadow = false) {
    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    gltfScene.position.set(0, box.max.y < 35 ? this.st9Z0 : 0, 0);
    const seen = new Set();
    gltfScene.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = castShadow;
      o.receiveShadow = true;
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
        if (!m) continue;
        if (o.geometry?.attributes?.color) m.vertexColors = true;
        if (seen.has(m)) continue;
        seen.add(m);
        this._polishTexturesAnisotropy(m);
        perMaterial?.(m, (m.name || "").toLowerCase());
      }
    });
    return gltfScene;
  }

  _shellRoots() {
    return [this.realBuildingsRoot, this.realRoofsRoot, this.realOuterRoot, this.realOuterRoofsRoot, ...this.facadeTiles.values()];
  }

  _clipByActiveHeroes(root) {
    for (const rect of this.heroCutRects) this._clipShellGroupByRect(root, rect);
  }

  mountInnerBuildingsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realBuildingsRoot) this.worldGroup.remove(this.realBuildingsRoot);
    this._prepareLayer(gltfScene, (m, nm) => {
      if (nm.includes("glass")) {
        m.side = THREE.DoubleSide;
        m.roughness = 0.14;
        m.metalness = 0.2;
        m.envMapIntensity = 1.35;
        this._litWindowGlass(m);
      } else {
        m.envMapIntensity = 0.72;
      }
    }, true);
    // Panes cast no shadow, only the walls around them
    gltfScene.traverse((o) => {
      if (o.isMesh && /glass/i.test(o.material?.name || "")) o.castShadow = false;
    });
    this.realBuildingsRoot = gltfScene;
    this.innerBuildingsMounted = true;
    this.worldGroup.add(gltfScene);
    this._clipByActiveHeroes(gltfScene);
    this._releaseCpuGeometry(gltfScene, true);
    this._rebuildFallbackBuildings();
  }

  mountInnerRoofsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realRoofsRoot) this.worldGroup.remove(this.realRoofsRoot);
    this._prepareLayer(gltfScene, (m) => { m.envMapIntensity = 0.65; }, true);
    this.realRoofsRoot = gltfScene;
    this.worldGroup.add(gltfScene);
    this._clipByActiveHeroes(gltfScene);
    this._releaseCpuGeometry(gltfScene, true);
  }

  // Real Portland houses beyond 390 m. Once they stand, the last synthetic boxes go.
  mountOuterBuildingsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realOuterRoot) this.worldGroup.remove(this.realOuterRoot);
    this._prepareLayer(gltfScene, (m) => { m.envMapIntensity = 0.6; });
    this.realOuterRoot = gltfScene;
    this.outerBuildingsMounted = true;
    this.worldGroup.add(gltfScene);
    this._clipByActiveHeroes(gltfScene);
    this._releaseCpuGeometry(gltfScene, true);
    this._rebuildFallbackBuildings();
  }

  mountOuterRoofsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realOuterRoofsRoot) this.worldGroup.remove(this.realOuterRoofsRoot);
    this._prepareLayer(gltfScene, (m) => { m.envMapIntensity = 0.55; });
    this.realOuterRoofsRoot = gltfScene;
    this.worldGroup.add(gltfScene);
    this._clipByActiveHeroes(gltfScene);
    this._releaseCpuGeometry(gltfScene, true);
  }

  // About half of the panes are lit at dusk, each block of roughly one room with its own warmth
  _litWindowGlass(mat) {
    mat.onBeforeCompile = (shader) => {
      shader.uniforms.uWindowGlow = this.windowGlowUniform;
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nvarying vec3 vPaneWorld;")
        .replace("#include <begin_vertex>", "#include <begin_vertex>\nvPaneWorld = (modelMatrix * vec4(position, 1.0)).xyz;");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", "#include <common>\nvarying vec3 vPaneWorld;\nuniform float uWindowGlow;")
        .replace(
          "#include <emissivemap_fragment>",
          `#include <emissivemap_fragment>
          vec3 paneCell = floor(vPaneWorld / vec3(4.5, 3.0, 4.5));
          float paneHash = fract(sin(dot(paneCell, vec3(12.9898, 78.233, 37.719))) * 43758.5453);
          float paneLit = step(0.48, paneHash) * uWindowGlow;
          totalEmissiveRadiance += mix(vec3(1.0, 0.62, 0.28), vec3(1.0, 0.84, 0.6), fract(paneHash * 7.31)) * paneLit;
          diffuseColor.a = max(diffuseColor.a, min(paneLit, 0.85));`
        );
    };
    mat.customProgramCacheKey = () => "station9-lit-pane";
  }

  // ---- PBOT thermoplastic: crosswalks, double yellows, bike lanes, arrows and stop bars ----
  mountRoadMarkingsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.roadMarkingsRoot) this.worldGroup.remove(this.roadMarkingsRoot);
    this._prepareLayer(gltfScene, (m, nm) => {
      // The asphalt below has an offset of -1, so paint wins the depth test at any distance
      m.polygonOffset = true;
      m.polygonOffsetFactor = -3;
      m.polygonOffsetUnits = -3;
      m.metalness = 0;
      m.envMapIntensity = 0.5;
      if (nm.includes("stencil")) {
        m.transparent = false;
        m.alphaTest = 0.4;
      }
      this.realRoadMaterials.push({ mat: m, baseRoughness: clamp(m.roughness ?? 0.62, 0.5, 0.9), baseMetalness: 0, wetRoughness: 0.3 });
    });
    gltfScene.traverse((o) => { if (o.isMesh) o.renderOrder = 1; });
    this._releaseCpuGeometry(gltfScene, false);
    this.roadMarkingsRoot = gltfScene;
    this.worldGroup.add(gltfScene);
    this._applyWeatherToMaterialLists(WEATHER_PRESETS[this.weatherKey] || WEATHER_PRESETS.day);
  }

  // ---- 334 real parking lots: striped asphalt chunks, 339 parked cars and 384 LED poles ----
  mountParkingLotsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.parkingLotsRoot) this.worldGroup.remove(this.parkingLotsRoot);
    const templates = new Map();
    const lots = new THREE.Group();
    lots.name = "Portland_Parking_Lots";
    gltfScene.updateMatrixWorld(true);
    this._pruneFarChunksOnPhone(gltfScene, 1150, /^ParkingLots_Chunk_/);
    const chunks = [];
    gltfScene.traverse((o) => {
      if (!o.isMesh) return;
      const name = o.name || "";
      if (/^(ParkedCar_|LotLightPole)/.test(name)) templates.set(name, o);
      // The Fred Meyer hero GLB brings its own north lot
      else if (/^ParkingLots_/.test(name) && !/FredMeyerHero/.test(name)) chunks.push(o);
    });
    const seen = new Set();
    for (const o of chunks) {
      o.matrixWorld.decompose(o.position, o.quaternion, o.scale);
      o.castShadow = false;
      o.receiveShadow = true;
      const m = o.material;
      if (!seen.has(m)) {
        seen.add(m);
        m.vertexColors = Boolean(o.geometry.attributes.color);
        m.metalness = 0;
        m.polygonOffset = true;
        m.polygonOffsetFactor = -2;
        m.polygonOffsetUnits = -2;
        this._polishTexturesAnisotropy(m);
        this.realRoadMaterials.push({ mat: m, baseRoughness: clamp(m.roughness ?? 0.85, 0.6, 1), baseMetalness: 0, wetRoughness: 0.24 });
      }
      lots.add(o);
    }
    this._releaseCpuGeometry(lots, false);
    this.parkingLotsRoot = lots;
    this.worldGroup.add(lots);

    const mat = this._parkingPropMaterial();
    const partOf = (name) => {
      const src = templates.get(name);
      return src ? [{ geo: this._parkingPropGeometry(src), mat }] : null;
    };
    PARKED_CAR_NODES.forEach((name, model) => {
      const parts = partOf(name);
      if (!parts) return;
      parts[0].geo.computeBoundingBox();
      const size = parts[0].geo.boundingBox.getSize(new THREE.Vector3());
      const shade = { geo: this.contactShadowGeometry(size.x, size.z), mat: this.contactShadowMaterial() };
      this._spawnStreetInstances([shade], this.streetProps.parked_cars.filter((r) => r.model === model), { name: `${name}_Contact`, range: "parked_cars" });
      this._spawnStreetInstances(parts, this.streetProps.parked_cars.filter((r) => r.model === model), {
        name, range: "parked_cars", castShadow: true, color: (r, c) => c.setRGB(...PARKED_CAR_PAINTS[r.paint % PARKED_CAR_PAINTS.length]),
      });
    });
    const pole = partOf("LotLightPole");
    if (pole) {
      this._spawnStreetInstances(pole, this.streetProps.lot_poles, {
        name: "LotLightPole", range: "lot_poles", castShadow: true,
        color: (r, c) => (hashXZ(r.x, r.z) < 0.3 ? c.setRGB(1, 0.72, 0.42) : c.setRGB(0.9, 0.95, 1)),
      });
    }
    this._applyWeatherToMaterialLists(WEATHER_PRESETS[this.weatherKey] || WEATHER_PRESETS.day);
  }

  // These meshes keep numbers in their UVs: UV = roughness, metallic. UV2 = body paint mask, LED mask.
  _parkingPropGeometry(mesh) {
    const src = mesh.geometry;
    const count = src.attributes.position.count;
    const geo = new THREE.BufferGeometry();
    geo.setIndex(src.index);
    geo.setAttribute("position", src.attributes.position);
    geo.setAttribute("normal", src.attributes.normal);
    const color = new Float32Array(count * 3);
    const prop = new Float32Array(count * 4);
    const { color: c, uv, uv1 } = src.attributes;
    for (let i = 0; i < count; i++) {
      color[i * 3] = c ? c.getX(i) : 0.5;
      color[i * 3 + 1] = c ? c.getY(i) : 0.5;
      color[i * 3 + 2] = c ? c.getZ(i) : 0.5;
      prop[i * 4] = uv ? uv.getX(i) : 0.5;
      prop[i * 4 + 1] = uv ? uv.getY(i) : 0;
      prop[i * 4 + 2] = uv1 ? uv1.getX(i) : 0;
      prop[i * 4 + 3] = uv1 ? uv1.getY(i) : 0;
    }
    geo.setAttribute("color", new THREE.BufferAttribute(color, 3));
    geo.setAttribute("aProp", new THREE.BufferAttribute(prop, 4));
    return geo;
  }

  _parkingPropMaterial() {
    const mat = new THREE.MeshStandardMaterial({ vertexColors: true, envMapIntensity: 1.25 });
    mat.name = "ParkingProp_Instanced";
    mat.onBeforeCompile = (shader) => {
      shader.uniforms.uNight = this.nightUniform;
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nattribute vec4 aProp;\nvarying vec4 vProp;\nvarying vec3 vTint;")
        .replace(
          "#include <color_vertex>",
          `vProp = aProp;
          vTint = vec3(1.0);
          #ifdef USE_INSTANCING_COLOR
            vTint = instanceColor;
          #endif
          vColor = mix(color, vTint, step(0.5, aProp.z));`
        );
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", "#include <common>\nvarying vec4 vProp;\nvarying vec3 vTint;\nuniform float uNight;")
        .replace("#include <roughnessmap_fragment>", "float roughnessFactor = clamp(vProp.x, 0.05, 1.0);")
        .replace("#include <metalnessmap_fragment>", "float metalnessFactor = clamp(vProp.y, 0.0, 1.0);")
        .replace("#include <emissivemap_fragment>", "totalEmissiveRadiance += vTint * step(0.5, vProp.w) * uNight * 6.0;");
    };
    mat.customProgramCacheKey = () => "station9-parking-prop";
    return mat;
  }

  // ---- Coe Circle: gilded Joan of Arc, pedestal, lawn island, heritage lamps and the 1910 Laurelhurst gates ----
  getCoeCircleDistance(x, z) {
    const c = this.data.hero_placements?.coe_circle;
    if (!c) return Infinity;
    return Math.min(Math.hypot(c.x - x, c.z - z), ...(c.gates || []).map((g) => Math.hypot(g[0] - x, g[2] - z)));
  }

  mountCoeCircleGLB(gltfScene) {
    const c = this.data.hero_placements?.coe_circle;
    if (!gltfScene || !c) return;
    this.unmountCoeCircle();
    const parts = new Map();
    for (const child of gltfScene.children) parts.set(child.name, child);
    const root = new THREE.Group();
    root.name = "Coe_Circle_Monument";
    this._coeGlobeMats = [];
    this._prepareLayer(gltfScene, (m, nm) => {
      if (nm.includes("gildedbronze")) {
        m.metalness = 1;
        m.roughness = Math.min(m.roughness ?? 0.3, 0.34);
        m.envMapIntensity = 1.7;
      } else if (nm.includes("foliage")) {
        m.alphaTest = 0.4;
        m.transparent = false;
        m.side = THREE.DoubleSide;
      } else if (nm.includes("globe")) {
        m.emissive.setRGB(1, 0.74, 0.42);
        this._coeGlobeMats.push(m);
      }
    }, true);
    const place = (name, x, y, z, yaw = 0) => {
      const part = parts.get(name)?.clone(true);
      if (!part) return;
      part.position.set(x, y, z);
      part.rotation.set(0, yaw, 0);
      root.add(part);
    };
    // Offsets printed by build_v15_coe_circle_statue.py: island datum 1.710, planting bed 1.411, pedestal 3.06
    const [sx, sz] = c.statue || [c.x, c.z];
    const foot = c.y - 1.71 + 1.411 - 0.03;
    place("CoeCircle_Island", c.x, c.y - 1.71, c.z);
    place("CoeCircle_Pedestal", sx, foot, sz);
    place("JoanOfArc_Statue", sx, foot + 3.06, sz);
    for (let i = 0; i < 4; i++) {
      const a = Math.PI * 0.25 + i * Math.PI * 0.5;
      place("Heritage_Lamp", sx + Math.cos(a) * 5.6, foot, sz + Math.sin(a) * 5.6, Math.PI * 0.5 - a);
    }
    for (const [x, y, z, yaw] of c.gates || []) place("Laurelhurst_Gate_Pier", x, y - 0.45, z, THREE.MathUtils.degToRad(yaw));
    this.coeCircleRoot = root;
    this.worldGroup.add(root);
    this._applyWeatherToMaterialLists(WEATHER_PRESETS[this.weatherKey] || WEATHER_PRESETS.day);
  }

  unmountCoeCircle() {
    if (!this.coeCircleRoot) return;
    this.worldGroup.remove(this.coeCircleRoot);
    this._disposeTree(this.coeCircleRoot);
    this.coeCircleRoot = null;
    this._coeGlobeMats = [];
  }

  // ---- Street View facades of 1,015 buildings, streamed in 400 m tiles ----
  mountFacadeTile(id, gltfScene) {
    if (!gltfScene || this.facadeTiles.has(id)) return;
    this._prepareLayer(gltfScene, (m) => {
      if (this.isTouch) this._slimTileMaterial(m);
      // The photographs lie a few centimetres in front of the modelled walls
      m.polygonOffset = true;
      m.polygonOffsetFactor = -1;
      m.polygonOffsetUnits = -2;
      m.envMapIntensity = 0.6;
    });
    this._clipByActiveHeroes(gltfScene);
    this._releaseCpuGeometry(gltfScene, true);
    this.facadeTiles.set(id, gltfScene);
    this.worldGroup.add(gltfScene);
  }

  unmountFacadeTile(id) {
    const root = this.facadeTiles.get(id);
    if (!root) return false;
    this.worldGroup.remove(root);
    this.facadeTiles.delete(id);
    this._disposeTree(root);
    return true;
  }

  // iPad and iPhone: half-size pages without normal maps, an eighth of the video memory. Nothing is uploaded before this.
  _slimTileMaterial(m) {
    if (m.normalMap) {
      m.normalMap.image?.close?.();
      m.normalMap.dispose();
      m.normalMap = null;
    }
    const img = m.map?.image;
    if (!img || img.width <= 512) return;
    const c = document.createElement("canvas");
    c.width = img.width >> 1;
    c.height = img.height >> 1;
    const ctx = c.getContext("2d");
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, 0, 0, c.width, c.height);
    img.close?.();
    const small = new THREE.CanvasTexture(c);
    small.colorSpace = THREE.SRGBColorSpace;
    small.flipY = m.map.flipY;
    small.anisotropy = m.map.anisotropy;
    m.map.dispose();
    m.map = small;
  }

  // Frees every geometry, texture and material below root. Returns the materials, for lists that still hold them.
  _disposeTree(root) {
    const mats = new Set();
    const freed = new Set();
    root.traverse((o) => {
      if (!o.isMesh) return;
      if (o.geometry && !freed.has(o.geometry)) {
        freed.add(o.geometry);
        o.geometry.dispose();
      }
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
        if (!m || mats.has(m)) continue;
        mats.add(m);
        for (const k of TEXTURE_SLOTS) {
          const t = m[k];
          if (t && !freed.has(t)) {
            freed.add(t);
            t.dispose();
            t.image?.close?.(); // the decoded ImageBitmap is as large as the texture itself
          }
        }
        m.dispose();
      }
    });
    return mats;
  }

  // Cleanly removes triangles from buildings_inner_v4 / roofs that overlap a mounted V16 hero landmark
  _clipShellGroupByRect(root, rect) {
    if (!root || !rect) return;
    root.updateMatrixWorld(true);
    const [x0, z0, x1, z1] = rect;
    if (x1 <= x0 || z1 <= z0) return;
    const meshBox = new THREE.Box3();
    const va = new THREE.Vector3();
    const vb = new THREE.Vector3();
    const vc = new THREE.Vector3();

    root.traverse((o) => {
      if (!o.isMesh || !o.geometry) return;
      const geo = o.geometry;
      if (!geo.boundingBox) geo.computeBoundingBox();
      meshBox.copy(geo.boundingBox).applyMatrix4(o.matrixWorld);
      if (meshBox.max.x < x0 || meshBox.min.x > x1 || meshBox.max.z < z0 || meshBox.min.z > z1) return;

      const pos = geo.attributes.position;
      if (!pos) return;
      const matW = o.matrixWorld;
      const idx = geo.index;

      if (idx) {
        const arr = idx.array;
        const kept = [];
        let dropped = 0;
        for (let i = 0; i < arr.length; i += 3) {
          const i0 = arr[i];
          const i1 = arr[i + 1];
          const i2 = arr[i + 2];
          va.fromBufferAttribute(pos, i0).applyMatrix4(matW);
          vb.fromBufferAttribute(pos, i1).applyMatrix4(matW);
          vc.fromBufferAttribute(pos, i2).applyMatrix4(matW);
          const cx = (va.x + vb.x + vc.x) / 3;
          const cz = (va.z + vb.z + vc.z) / 3;
          if (cx >= x0 && cx <= x1 && cz >= z0 && cz <= z1) {
            dropped++;
          } else {
            kept.push(i0, i1, i2);
          }
        }
        if (dropped > 0) {
          geo.setIndex(kept);
        }
      }
    });
  }

  // ---- Hero Landmarks (Station 9, Bay 1 Door, Fred Meyer + ALL 9 V16 Phase 3 Heroes!) ----
  mountStation9Hero(gltfScene) {
    if (!gltfScene) return;
    if (this.station9Root) this.worldGroup.remove(this.station9Root);

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3();
    gltfScene.traverse((o) => {
      if (o.isMesh && !/_Markers$/i.test(o.name) && !/^(BOX|OBOX|FLOOR|RAMP|STAIR|STEP|SILL|BOLLARD|POLE|PROP|CORRAL)_/i.test(o.name)) {
        box.expandByObject(o);
      }
    });
    if (!box.isEmpty() && box.max.y < 35) {
      const p = this.heroPlacements.station9;
      gltfScene.position.set(p.x, p.y, p.z);
      gltfScene.rotation.y = THREE.MathUtils.degToRad(p.yaw_deg);
    } else {
      gltfScene.position.set(0, 0, 0);
    }
    gltfScene.updateMatrixWorld(true);
    this._extractHeroMarkers("station9_hero", gltfScene);
    this._registerStation9WalkSurfaces();
    gltfScene.traverse((o) => {
      if (/_Markers$/i.test(o.name) || /^(BOX|OBOX|FLOOR|RAMP|STAIR|STEP|SILL|BOLLARD|POLE|PROP|CORRAL)_/i.test(o.name)) {
        o.visible = false;
      }
      if (o.isMesh && o.visible) {
        o.castShadow = true;
        o.receiveShadow = true;
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        for (const m of mats) {
          if (!m) continue;
          this._polishTexturesAnisotropy(m);
          if (o.geometry?.attributes?.color) m.vertexColors = true;
          if (/glass/i.test(m.name || "")) m.side = THREE.DoubleSide;
          m.envMapIntensity = 1.08;
        }
      }
    });
    this._releaseCpuGeometry(gltfScene, false);
    this.station9Root = gltfScene;
    this.worldGroup.add(gltfScene);
  }

  mountBay1Door(gltfScene) {
    if (!gltfScene) return;
    if (this.bay1DoorPivot) this.worldGroup.remove(this.bay1DoorPivot);
    const p = this.heroPlacements.bay1_door;
    this.bay1BaseY = p.y;
    const pivot = new THREE.Group();
    pivot.name = "Station9_Bay1_Door_Pivot";
    pivot.position.set(p.x, this.bay1BaseY + (this.bay1Open ? 4.05 : 0.0), p.z);
    pivot.rotation.y = THREE.MathUtils.degToRad(p.yaw_deg);
    gltfScene.traverse((o) => {
      if (o.isMesh) {
        o.castShadow = true;
        o.receiveShadow = true;
      }
    });
    pivot.add(gltfScene);
    this.bay1DoorPivot = pivot;
    this.worldGroup.add(pivot);
  }

  mountFredMeyerHero(gltfScene) {
    this.mountHeroLandmarkGLB("v15_fred_meyer_hero", gltfScene);
    this.fredMeyerRoot = this.heroLandmarks.get("v15_fred_meyer_hero") || null;
  }

  mountHeroLandmarkGLB(id, gltfScene) {
    if (!gltfScene) return;
    if (this.heroLandmarks.has(id)) {
      this.worldGroup.remove(this.heroLandmarks.get(id));
    }

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3();
    gltfScene.traverse((o) => {
      if (o.isMesh && !/_Markers$/i.test(o.name) && !/^(BOX|OBOX|FLOOR|RAMP|STAIR|STEP|SILL|BOLLARD|POLE|PROP|CORRAL)_/i.test(o.name)) {
        box.expandByObject(o);
      }
    });

    if (!box.isEmpty() && box.max.y < 35) {
      if (id === "v15_fred_meyer_hero") {
        const p = this.heroPlacements.fred_meyer;
        gltfScene.position.set(p.x, p.y, p.z);
        gltfScene.rotation.y = THREE.MathUtils.degToRad(p.yaw_deg);
      } else {
        gltfScene.position.set(0, this.st9Z0, 0);
      }
    } else {
      gltfScene.position.set(0, 0, 0);
    }

    // Parse FLOOR_/RAMP_/STAIR_/STEP_/SILL_ walkable surfaces & BOX_/OBOX_ wall colliders BEFORE hiding *_Markers!
    gltfScene.updateMatrixWorld(true);
    this._extractHeroMarkers(id, gltfScene);

    // Hide Godot invisible collider/marker helper nodes inside V16 hero GLBs
    gltfScene.traverse((o) => {
      if (/_Markers$/i.test(o.name) || /^(BOX|OBOX|FLOOR|RAMP|STAIR|STEP|SILL|BOLLARD|POLE|PROP|CORRAL)_/i.test(o.name)) {
        o.visible = false;
      }
    });

    const seenMats = new Set();
    gltfScene.traverse((o) => {
      if (!o.isMesh || !o.visible) return;
      o.castShadow = true;
      o.receiveShadow = true;
      const hasVcol = Boolean(o.geometry?.attributes?.color);
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (!m) continue;
        this._polishTexturesAnisotropy(m);
        if (hasVcol) m.vertexColors = true;
        const nm = (m.name || "").toLowerCase();
        if (nm.includes("glass") || nm.includes("pane")) {
          m.side = THREE.DoubleSide;
          m.envMapIntensity = 1.35;
        } else {
          m.envMapIntensity = 0.95;
        }

        if (!seenMats.has(m)) {
          seenMats.add(m);
          const isSign = /emissive|sign|neon|marquee/i.test(nm);
          const isWindow = /window|storefront|interior/i.test(nm);
          const hasEmissive =
            Boolean(m.emissiveMap) ||
            (m.emissive && (m.emissive.r + m.emissive.g + m.emissive.b) > 0.05);
          if (hasEmissive || isSign) {
            if (!hasEmissive && isSign && m.emissive) {
              m.emissive.setHex(0xffdf9e);
            }
            const base = clamp(m.emissiveIntensity > 0.05 ? m.emissiveIntensity : 1.0, 0.5, 3.0);
            this.heroEmissiveMaterials.push({ mat: m, base, isWindow: isWindow && !isSign });
          }
        }
      }
    });

    this._releaseCpuGeometry(gltfScene, false);
    this.heroLandmarks.set(id, gltfScene);
    this.worldGroup.add(gltfScene);

    // Cut overlapping generic buildings ONCE per hero ID (never re-clips on proximity remount!)
    if (!this._cutHeroIds) this._cutHeroIds = new Set();
    if (!this._cutHeroIds.has(id)) {
      this._cutHeroIds.add(id);
      let rawCut = HERO_SHELL_CUTS[id];
      const cutRects = rawCut
        ? (Array.isArray(rawCut[0]) ? rawCut : [rawCut])
        : (!box.isEmpty() ? [[box.min.x - 1.0, box.min.z - 1.0, box.max.x + 1.0, box.max.z + 1.0]] : []);
      if (cutRects.length > 0) {
        for (const cr of cutRects) {
          this.heroCutRects.push(cr);
          for (const shell of this._shellRoots()) this._clipShellGroupByRect(shell, cr);
        }
        this._rebuildFallbackBuildings();
      }
    }

    this._applyWeatherToMaterialLists(WEATHER_PRESETS[this.weatherKey] || WEATHER_PRESETS.day);
  }

  unmountHeroLandmarkGLB(id) {
    const root = this.heroLandmarks.get(id);
    if (!root) return false;
    this._removeHeroWalkSurfaces(id);
    this._removeHeroWallColliders(id);
    this.worldGroup.remove(root);
    this.heroLandmarks.delete(id);
    const disposedMats = this._disposeTree(root);
    if (this.heroEmissiveMaterials && disposedMats.size > 0) {
      this.heroEmissiveMaterials = this.heroEmissiveMaterials.filter((e) => !disposedMats.has(e.mat));
    }
    return true;
  }

  static getHeroCenter(id) {
    const raw = HERO_SHELL_CUTS[id];
    if (!raw) return { x: 0, z: 0 };
    const r = Array.isArray(raw[0]) ? raw[0] : raw;
    return { x: (r[0] + r[2]) * 0.5, z: (r[1] + r[3]) * 0.5 };
  }

  // ---- Living Bone-Animated Portland Pedestrians (18 Citizens using SkeletonUtils.clone!) ----
  installCitizenSkeletonGLB(gltfScene) {
    if (!gltfScene) return;
    this.citizenSkeletonTemplate = gltfScene;

    // Clear any prior pedestrians
    while (this.pedestrianGroup.children.length > 0) {
      this.pedestrianGroup.remove(this.pedestrianGroup.children.pop());
    }
    this.pedestrians = [];

    const rand = seededRand(5039);

    for (let i = 0; i < PEDESTRIAN_ROUTES.length; i++) {
      const route = PEDESTRIAN_ROUTES[i];
      const clone = SkeletonUtils.clone(gltfScene);
      const scaleH = 0.94 + rand() * 0.12;
      clone.scale.setScalar(scaleH);

      const jacketHex = PORTLAND_JACKET_COLORS[i % PORTLAND_JACKET_COLORS.length];
      const pantsHex = PORTLAND_PANTS_COLORS[(i * 3) % PORTLAND_PANTS_COLORS.length];
      const skinHex = PORTLAND_SKIN_TONES[(i * 5) % PORTLAND_SKIN_TONES.length];
      const hairHex = PORTLAND_HAIR_COLORS[(i * 7) % PORTLAND_HAIR_COLORS.length];
      const umbHex = PORTLAND_UMBRELLA_COLORS[i % PORTLAND_UMBRELLA_COLORS.length];
      const hasBeanie = rand() < 0.36;
      const hasLongHair = !hasBeanie && rand() < 0.48;
      const hasBackpack = rand() < 0.42;
      const hasPhone = rand() < 0.28;
      const hasUmbrella = rand() < 0.78;

      const bones = {};
      let umbrellaNode = null;
      const umbrellaNodes = [];
      let phoneNode = null;

      clone.traverse((o) => {
        if (o.isBone) {
          bones[o.name] = o;
        }
        if (o.isMesh) {
          o.castShadow = true;
          o.receiveShadow = true;
          o.frustumCulled = false;

          const nmChain = `${o.name || ""} ${o.parent?.name || ""}`;
          if (/beanie/i.test(nmChain)) o.visible = hasBeanie;
          else if (/hair_long/i.test(nmChain)) o.visible = hasLongHair;
          else if (/hair_short/i.test(nmChain)) o.visible = !hasBeanie && !hasLongHair;
          else if (/backpack/i.test(nmChain)) o.visible = hasBackpack;
          else if (/smartphone/i.test(nmChain)) {
            o.visible = hasPhone;
            phoneNode = o;
          } else if (/umbrella/i.test(nmChain)) {
            o.visible = this.isRain && hasUmbrella;
            umbrellaNode = o;
            umbrellaNodes.push(o);
          }

          // Clone & tint clothing materials cleanly per pedestrian
          const tintOne = (mat) => {
            if (!mat) return mat;
            const m = mat.clone();
            const nm = (m.name || "").toLowerCase();
            if (nm === "jacket") m.color.setHex(jacketHex);
            else if (nm === "pants") m.color.setHex(pantsHex);
            else if (nm === "skin") m.color.setHex(skinHex);
            else if (nm === "hair") m.color.setHex(hairHex);
            else if (nm === "beanie") m.color.setHex(PORTLAND_JACKET_COLORS[(i + 4) % PORTLAND_JACKET_COLORS.length]);
            else if (nm === "umbrella") m.color.setHex(umbHex);
            else if (nm === "backpack") m.color.setHex(i % 2 === 0 ? 0x262c35 : 0x5c3c28);
            m.roughness = Math.max(m.roughness ?? 0.72, 0.65);
            return m;
          };
          if (Array.isArray(o.material)) {
            o.material = o.material.map(tintOne);
          } else if (o.material) {
            o.material = tintOne(o.material);
          }
        }
      });

      const root = new THREE.Group();
      root.name = `Portland_Citizen_${i + 1}`;
      root.add(clone);

      const startT = route.phase;
      const sx = lerp(route.ax, route.bx, startT);
      const sz = lerp(route.az, route.bz, startT);
      const sy = this.sampleHeight(sx, sz) + 0.08;
      const yaw = Math.atan2(-(route.bx - route.ax), -(route.bz - route.az));
      root.position.set(sx, sy, sz);
      root.rotation.y = yaw;
      this.pedestrianGroup.add(root);

      this.pedestrians.push({
        root,
        bones,
        pelvisRestY: bones.Pelvis ? bones.Pelvis.position.y : 0.94,
        route,
        t: startT,
        dir: i % 2 === 0 ? 1 : -1,
        baseSpeed: route.speed,
        curSpeed: route.speed,
        yaw,
        walkPhase: rand() * Math.PI * 2,
        umbrella: umbrellaNode,
        umbrellas: umbrellaNodes,
        phone: phoneNode,
        hasUmbrella,
        fleeSide: i % 2 === 0 ? 1 : -1,
        pos: new THREE.Vector3(sx, sy, sz),
      });
    }
  }

  _animatePedestrians(dt, time, ctx) {
    if (!this.pedestrians.length) return;
    const firePos = ctx?.fireActive ? ctx.firePos : null;
    const engine9Pos = ctx?.engine9Pos || null;
    const code3Active = Boolean(ctx?.code3Active);

    for (let i = 0; i < this.pedestrians.length; i++) {
      const p = this.pedestrians[i];
      const r = p.route;
      const segLen = Math.max(Math.hypot(r.bx - r.ax, r.bz - r.az), 4.0);
      if (p.down && this._animateStruckPedestrian(p, dt)) continue;

      let mode = "walk"; // "walk" | "flee" | "wave"
      let targetYaw = p.yaw;
      let moveSpeed = p.baseSpeed;

      // React to active 911 fire (flee if too close, watch/wave at safe distance!)
      if (firePos) {
        const dFire = Math.hypot(p.pos.x - firePos.x, p.pos.z - firePos.z);
        if (dFire < 20.0) {
          mode = "flee";
          moveSpeed = 3.35;
          const ax = p.pos.x - firePos.x;
          const az = p.pos.z - firePos.z;
          const al = Math.hypot(ax, az) || 1;
          p.pos.x += (ax / al) * moveSpeed * dt;
          p.pos.z += (az / al) * moveSpeed * dt;
          targetYaw = Math.atan2(-(ax / al), -(az / al));
        } else if (dFire < 34.0) {
          mode = "wave";
          moveSpeed = 0;
          targetYaw = Math.atan2(-(firePos.x - p.pos.x), -(firePos.z - p.pos.z));
        }
      }

      // React to Code 3 Engine 9 siren/strobes nearby
      if (mode === "walk" && code3Active && engine9Pos) {
        const dRig = Math.hypot(p.pos.x - engine9Pos.x, p.pos.z - engine9Pos.z);
        if (dRig < 24.0) {
          mode = "wave";
          moveSpeed = 0;
          targetYaw = Math.atan2(-(engine9Pos.x - p.pos.x), -(engine9Pos.z - p.pos.z));
        }
      }

      if (mode === "walk") {
        p.t += (p.dir * moveSpeed * dt) / segLen;
        if (p.t >= 1.0) {
          p.t = 1.0;
          p.dir = -1;
        } else if (p.t <= 0.0) {
          p.t = 0.0;
          p.dir = 1;
        }
        const nx = lerp(r.ax, r.bx, p.t);
        const nz = lerp(r.az, r.bz, p.t);
        const dx = (r.bx - r.ax) * p.dir;
        const dz = (r.bz - r.az) * p.dir;
        p.pos.x = lerp(p.pos.x, nx, Math.min(1, dt * 6.0));
        p.pos.z = lerp(p.pos.z, nz, Math.min(1, dt * 6.0));
        targetYaw = Math.atan2(-dx, -dz);
      }

      p.curSpeed = lerp(p.curSpeed, moveSpeed, Math.min(1, dt * 7.0));
      p.yaw = lerpAngle(p.yaw, targetYaw, Math.min(1, dt * 7.5));
      p.pos.y = this.sampleHeight(p.pos.x, p.pos.z) + 0.08;
      p.root.position.copy(p.pos);
      p.root.rotation.y = p.yaw;

      // Procedural 19-bone skeletal stride / jog / wave animation!
      const b = p.bones;
      const strideFreq = mode === "flee" ? 8.8 : 4.9;
      const strideAmp = clamp(p.curSpeed / 1.35, 0, 1.55);
      p.walkPhase += dt * strideFreq * Math.max(0.25, Math.min(strideAmp, 1.6));
      const ph = p.walkPhase;
      const sinP = Math.sin(ph);
      const cosP = Math.cos(ph);
      const moveMix = clamp(p.curSpeed / 0.65, 0, 1);

      const legSwing = (mode === "flee" ? 0.68 : 0.48) * moveMix;
      const kneeMax = (mode === "flee" ? 0.92 : 0.56) * moveMix;
      const armSwing = (mode === "flee" ? 0.72 : 0.40) * moveMix;

      if (b.Pelvis) {
        b.Pelvis.position.y = p.pelvisRestY + Math.abs(sinP) * (mode === "flee" ? 0.055 : 0.032) * moveMix;
        b.Pelvis.rotation.y = sinP * 0.06 * moveMix;
        b.Pelvis.rotation.z = cosP * 0.028 * moveMix;
      }
      if (b.Spine) {
        b.Spine.rotation.x = -(mode === "flee" ? 0.16 : 0.04) * moveMix + Math.sin(time * 2.1 + i) * 0.015;
        b.Spine.rotation.y = -sinP * 0.08 * moveMix;
      }
      if (b.Chest) {
        b.Chest.rotation.x = -(mode === "flee" ? 0.10 : 0.02) * moveMix;
        b.Chest.rotation.y = -sinP * 0.06 * moveMix;
      }
      if (b.Head) {
        b.Head.rotation.y = mode === "wave" ? Math.sin(time * 2.4 + i) * 0.18 : Math.sin(time * 0.9 + i * 1.7) * 0.12;
        b.Head.rotation.x = mode === "wave" ? -0.08 : 0.02;
      }

      // Legs (+X swings thigh forward toward -Z; -X bends shin back at knee!)
      if (b.Thigh_L) b.Thigh_L.rotation.x = sinP * legSwing;
      if (b.Thigh_R) b.Thigh_R.rotation.x = -sinP * legSwing;
      if (b.Shin_L) b.Shin_L.rotation.x = -Math.max(0, -cosP) * kneeMax - 0.05 * moveMix;
      if (b.Shin_R) b.Shin_R.rotation.x = -Math.max(0, cosP) * kneeMax - 0.05 * moveMix;
      if (b.Foot_L) b.Foot_L.rotation.x = Math.max(0, sinP) * 0.18 * moveMix;
      if (b.Foot_R) b.Foot_R.rotation.x = Math.max(0, -sinP) * 0.18 * moveMix;

      // Arms (counter-swing while walking/jogging; wave at Engine 9/fire; hold umbrella up in rain!)
      const holdingUmbrella = Boolean(p.umbrella && p.umbrella.visible);
      if (mode === "wave") {
        if (b.UpperArm_R) {
          b.UpperArm_R.rotation.x = 2.45;
          b.UpperArm_R.rotation.z = -0.35 + Math.sin(time * 7.5 + i) * 0.28;
        }
        if (b.Forearm_R) b.Forearm_R.rotation.x = 0.45 + Math.sin(time * 7.5 + i) * 0.22;
        if (b.UpperArm_L) {
          b.UpperArm_L.rotation.x = 0.15;
          b.UpperArm_L.rotation.z = 0.08;
        }
        if (b.Forearm_L) b.Forearm_L.rotation.x = 0.25;
      } else {
        if (b.UpperArm_L) {
          b.UpperArm_L.rotation.x = -sinP * armSwing;
          b.UpperArm_L.rotation.z = 0.06;
        }
        if (b.Forearm_L) {
          b.Forearm_L.rotation.x = (mode === "flee" ? 1.15 : 0.26) * moveMix + Math.max(0, -sinP) * 0.25 * moveMix;
        }
        if (b.UpperArm_R) {
          b.UpperArm_R.rotation.x = holdingUmbrella ? 0.55 : sinP * armSwing;
          b.UpperArm_R.rotation.z = -0.06;
        }
        if (b.Forearm_R) {
          b.Forearm_R.rotation.x = holdingUmbrella
            ? 0.95
            : (mode === "flee" ? 1.15 : 0.26) * moveMix + Math.max(0, sinP) * 0.25 * moveMix;
        }
      }
    }
  }

  // Knocked over by the rig: slides to rest, lies injured, gets back up after 20 s. Returns false once walking again.
  _animateStruckPedestrian(p, dt) {
    const d = p.down;
    d.t += dt;
    if (d.t > 20) {
      p.down = null;
      p.root.rotation.set(0, p.yaw, 0);
      return false;
    }
    const damp = Math.exp(-2.6 * dt);
    p.pos.x += d.vx * dt;
    p.pos.z += d.vz * dt;
    d.vx *= damp;
    d.vz *= damp;
    this.resolveBuildingCollision(p.pos, 0.4);
    d.vy -= 9.8 * dt;
    d.lift = Math.max(0, d.lift + d.vy * dt);
    p.pos.y = this.sampleHeight(p.pos.x, p.pos.z) + 0.08;
    const lie = smoothstep(0, 0.45, d.t) * (1 - smoothstep(18, 20, d.t));
    p.root.position.set(p.pos.x, p.pos.y + d.lift + lie * 0.14, p.pos.z);
    p.root.rotation.set(-lie * Math.PI * 0.49, p.yaw, 0, "YXZ");
    const b = p.bones;
    if (b.UpperArm_L) b.UpperArm_L.rotation.z = 0.06 + lie * 0.9;
    if (b.UpperArm_R) b.UpperArm_R.rotation.z = -0.06 - lie * 0.7;
    if (b.Thigh_L) b.Thigh_L.rotation.x = lie * 0.5;
    if (b.Shin_L) b.Shin_L.rotation.x = -lie * 0.8;
    return true;
  }

  // ---- Real GLB Fire Hydrants (1 InstancedMesh Draw Call for 640+ Hydrants!) ----
  installHydrantsFromGLB(hydrantScene) {
    const raw = Array.isArray(this.data.hydrants) ? this.data.hydrants : [];
    const pts = [];
    for (const h of raw) {
      const p = this.resolvePointXYZ(h);
      if (Math.abs(p.x) > 1300 || Math.abs(p.z) > 1300) continue;
      pts.push(p);
    }
    if (pts.length === 0) {
      pts.push(
        { x: -28.4, y: this.sampleHeight(-28.4, 2.2), z: 2.2 },
        { x: -44.4, y: this.sampleHeight(-44.4, -1.8), z: -1.8 },
        { x: -45.2, y: this.sampleHeight(-45.2, -148.0), z: -148.0 }
      );
    }
    this.hydrantPositions = pts;

    let geo = null;
    let mat = null;
    if (hydrantScene) {
      const meshList = [];
      hydrantScene.updateMatrixWorld(true);
      hydrantScene.traverse((child) => {
        if (child.isMesh && child.geometry) {
          const cloned = child.geometry.clone();
          cloned.applyMatrix4(child.matrixWorld);
          meshList.push(cloned.index ? cloned.toNonIndexed() : cloned);
          if (!mat && child.material) mat = child.material;
        }
      });
      if (meshList.length === 1) geo = meshList[0];
      else if (meshList.length > 1) {
        for (const g of meshList) {
          if (!g.attributes.normal) g.computeVertexNormals();
          for (const k of Object.keys(g.attributes)) {
            if (k !== "position" && k !== "normal" && k !== "uv") g.deleteAttribute(k);
          }
        }
        try {
          geo = mergeGeometries(meshList, false);
        } catch {
          geo = meshList[0];
        }
      }
    }

    if (!geo) {
      const body = new THREE.CylinderGeometry(0.14, 0.17, 0.82, 8);
      body.translate(0, 0.41, 0);
      geo = body;
      mat = new THREE.MeshStandardMaterial({ color: 0xd92626, roughness: 0.42, metalness: 0.35 });
    }
    if (!mat) {
      mat = new THREE.MeshStandardMaterial({ color: 0xd92626, roughness: 0.42, metalness: 0.35 });
    }

    if (this.hydrantInstanced) {
      this.worldGroup.remove(this.hydrantInstanced);
    }

    const inst = new THREE.InstancedMesh(geo, mat, pts.length);
    inst.castShadow = false;
    inst.receiveShadow = true;
    inst.name = "Portland_Real_Fire_Hydrants";
    const dummy = new THREE.Object3D();
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i];
      dummy.position.set(p.x, p.y + 0.04, p.z);
      dummy.rotation.set(0, (i * 0.7) % (Math.PI * 2), 0);
      dummy.scale.setScalar(1.0);
      dummy.updateMatrix();
      inst.setMatrixAt(i, dummy.matrix);
    }
    inst.instanceMatrix.needsUpdate = true;
    this.hydrantInstanced = inst;
    this.worldGroup.add(inst);
  }

  // ---- PBOT LED cobra-head streetlights: stand-in until pbot_streetlight_led.glb arrives, plus the night glow ----
  _buildStreetlights() {
    let raw = Array.isArray(this.data.streetlights) ? this.data.streetlights : [];
    if (raw.length === 0) {
      raw = [];
      for (let z = -340; z <= 280; z += 42) {
        raw.push([this.chavezX - 9.5, this.sampleHeight(this.chavezX - 9.5, z), z, -Math.PI * 0.5]);
        raw.push([this.chavezX + 9.5, this.sampleHeight(this.chavezX + 9.5, z), z, Math.PI * 0.5]);
      }
      for (let x = -360; x <= 260; x += 48) {
        raw.push([x, this.sampleHeight(x, -148), -148, 0]);
      }
    }

    const lamps = [];
    for (const sl of raw) {
      const x = Number(sl[0] ?? 0);
      const yRaw = Number(sl[1] ?? 0);
      const z = Number(sl[2] ?? 0);
      const y = this.sampleHeight(x, z);
      lamps.push({ kind: "streetlights", x, y: Math.abs(yRaw - y) < 12 ? yRaw : y, z, yaw: Number(sl[3] ?? 0), scale: 1, slots: [] });
    }
    this.streetlampPositions = lamps;
    this.streetProps.streetlights = lamps;
    if (!lamps.length) return;

    const shaft = new THREE.CylinderGeometry(0.08, 0.13, 8.2, 6).translate(0, 4.1, 0);
    const arm = new THREE.BoxGeometry(0.1, 0.1, 2.5).translate(0, 8.25, -1.2);
    const poleGeo = mergeGeometries([shaft.toNonIndexed(), arm.toNonIndexed()], false);
    const poleMat = new THREE.MeshStandardMaterial({ color: 0x3b424c, roughness: 0.5, metalness: 0.72 });
    const headGeo = new THREE.BoxGeometry(0.24, 0.04, 0.5).translate(0, 8.3, -2.36);
    this.lampHeadMaterial = new THREE.MeshStandardMaterial({ color: 0xffefc9, emissive: 0xffd29a, emissiveIntensity: 0.15, roughness: 0.2 });
    this._spawnStreetInstances([{ geo: poleGeo, mat: poleMat }, { geo: headGeo, mat: this.lampHeadMaterial }], lamps, {
      name: "Streetlight_Standin", range: "streetlights",
    });

    // One Points cloud for all 600 halos: a single draw call instead of a sprite per lamp
    const c = document.createElement("canvas");
    c.width = c.height = 64;
    const ctx = c.getContext("2d");
    const g = ctx.createRadialGradient(32, 32, 2, 32, 32, 30);
    g.addColorStop(0, "rgba(255, 224, 155, 0.9)");
    g.addColorStop(0.35, "rgba(255, 188, 95, 0.34)");
    g.addColorStop(1, "rgba(255, 150, 50, 0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 64, 64);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    const pos = new Float32Array(lamps.length * 3);
    lamps.forEach((l, i) => {
      pos[i * 3] = l.x - Math.sin(l.yaw) * 2.36;
      pos[i * 3 + 1] = l.y + 8.2;
      pos[i * 3 + 2] = l.z - Math.cos(l.yaw) * 2.36;
      l.halo = i;
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    this.lampHaloGroup = new THREE.Points(geo, new THREE.PointsMaterial({
      map: tex, size: 3.6, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
    }));
    this.lampHaloGroup.name = "Portland_Streetlight_Halos";
    this.lampHaloGroup.visible = false;
    this.worldGroup.add(this.lampHaloGroup);
  }

  // ---- Instanced Portland streetscape: one record per real prop, drawn in 280 m chunks ----
  _buildStreetPropRecords() {
    const read = (key, fill) => {
      const rows = Array.isArray(this.data[key]) ? this.data[key] : [];
      const out = [];
      for (const r of rows) {
        const rec = { kind: key, x: +r[0], y: +r[1], z: +r[2], yaw: +(r[3] ?? 0), scale: 1, slots: [] };
        if (!Number.isFinite(rec.x + rec.y + rec.z + rec.yaw)) continue;
        fill?.(rec, r);
        out.push(rec);
      }
      this.streetProps[key] = out;
      return out;
    };
    const scaled = (rec, r) => { rec.scale = clamp(+(r[4] ?? 1) || 1, 0.3, 3); };
    for (const key of ["signal_gantries", "power_poles", "signs_stop", "signs_speed20", "signs_streetname", "lot_poles"]) read(key);
    for (const key of ["bushes", "hedges_boxwood", "fences_cedar"]) read(key, scaled);
    read("parked_cars", (rec, r) => {
      rec.model = clamp(r[6] | 0, 0, PARKED_CAR_NODES.length - 1);
      rec.paint = clamp(r[7] | 0, 0, PARKED_CAR_PAINTS.length - 1);
      rec.fleetId = PARKED_CAR_FLEET_IDS[rec.model];
      rec.up = new THREE.Vector3(-(+r[4] || 0), 1, -(+r[5] || 0)).normalize();
    });

    // A house puts out three carts side by side: trash, recycling, glass
    const carts = [];
    for (const r of Array.isArray(this.data.curb_bins) ? this.data.curb_bins : []) {
      const yaw = +(r[3] ?? 0);
      [-0.76, 0.02, 0.76].forEach((along, cart) => {
        const x = +r[0] + Math.cos(yaw) * along;
        const z = +r[2] - Math.sin(yaw) * along;
        carts.push({ kind: "curb_bins", cart, x, y: +r[1], z, yaw: yaw + (hashXZ(x, z) - 0.5) * 0.3, scale: 1, slots: [] });
      });
    }
    this.streetProps.curb_bins = carts;

    for (const list of Object.values(this.streetProps)) for (const rec of list) this._indexProp(rec);
    for (const t of this.treeRecords.conifers) { t.kind = "tree"; t.conifer = true; this._indexProp(t); }
    for (const t of this.treeRecords.broadleaf) { t.kind = "tree"; this._indexProp(t); }
    this._linkPowerPoles();
  }

  // Soft dark patch under a vehicle: the contact darkening a 68 m shadow map cannot resolve, and all there is at night
  contactShadowMaterial() {
    if (this._contactMat) return this._contactMat;
    const c = document.createElement("canvas");
    c.width = c.height = 64;
    const ctx = c.getContext("2d");
    const img = ctx.createImageData(64, 64);
    for (let i = 0; i < 4096; i++) {
      const u = Math.abs(((i % 64) + 0.5) / 32 - 1);
      const v = Math.abs((Math.floor(i / 64) + 0.5) / 32 - 1);
      const a = (1 - smoothstep(0.5, 1, u)) * (1 - smoothstep(0.7, 1, v));
      img.data[i * 4 + 3] = a * 165;
    }
    ctx.putImageData(img, 0, 0);
    this._contactMat = new THREE.MeshBasicMaterial({
      map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4,
    });
    return this._contactMat;
  }

  contactShadowGeometry(width, length) {
    return new THREE.PlaneGeometry(width * 1.35, length * 1.12).rotateX(-Math.PI / 2).translate(0, 0.035, 0);
  }

  _indexProp(rec) {
    const key = `${Math.floor(rec.x / PROP_GRID_M)}_${Math.floor(rec.z / PROP_GRID_M)}`;
    if (!this._propGrid.has(key)) this._propGrid.set(key, []);
    this._propGrid.get(key).push(rec);
  }

  /** Every standing prop whose origin lies within r of (x, z). */
  propsNear(x, z, r, out = []) {
    out.length = 0;
    for (let gx = Math.floor((x - r) / PROP_GRID_M); gx <= Math.floor((x + r) / PROP_GRID_M); gx++) {
      for (let gz = Math.floor((z - r) / PROP_GRID_M); gz <= Math.floor((z + r) / PROP_GRID_M); gz++) {
        const cell = this._propGrid.get(`${gx}_${gz}`);
        if (!cell) continue;
        for (const rec of cell) {
          if (!rec.down && (rec.x - x) ** 2 + (rec.z - z) ** 2 < r * r) out.push(rec);
        }
      }
    }
    return out;
  }

  // World-space primitives of a GLB, or of one named node in that node's own space
  _streetParts(gltfScene, nodeName = null, polish = null) {
    gltfScene.updateMatrixWorld(true);
    const root = nodeName ? gltfScene.getObjectByName(nodeName) : gltfScene;
    if (!root) return null;
    const inv = nodeName ? root.matrixWorld.clone().invert() : new THREE.Matrix4();
    const local = new THREE.Matrix4();
    const parts = [];
    root.traverse((o) => {
      if (!o.isMesh) return;
      const mat = Array.isArray(o.material) ? o.material[0] : o.material;
      const geo = o.geometry.clone().applyMatrix4(local.multiplyMatrices(inv, o.matrixWorld));
      if (geo.attributes.color) mat.vertexColors = true;
      this._polishTexturesAnisotropy(mat);
      if (mat.transparent) {
        // Leaves and sign faces are cut-outs. Sorted blending would neither write depth nor work inside one instanced draw
        mat.transparent = false;
        mat.alphaTest = 0.45;
        mat.side = THREE.DoubleSide;
      }
      mat.envMapIntensity = 0.8;
      parts.push({ geo, mat: polish?.(mat) || mat });
    });
    return parts.length ? parts : null;
  }

  _recordMatrix(rec, out, yawOffset = 0, lift = 0) {
    const q = this._recQ || (this._recQ = new THREE.Quaternion());
    const t = this._recT || (this._recT = new THREE.Quaternion());
    const up = this._recUp || (this._recUp = new THREE.Vector3(0, 1, 0));
    const pos = this._recP || (this._recP = new THREE.Vector3());
    const scl = this._recS || (this._recS = new THREE.Vector3());
    q.setFromAxisAngle(up, rec.yaw + yawOffset);
    if (rec.up) q.premultiply(t.setFromUnitVectors(up, rec.up));
    return out.compose(pos.set(rec.x, rec.y + lift, rec.z), q, scl.setScalar(rec.scale ?? 1));
  }

  _spawnStreetInstances(parts, records, { name, range, castShadow = false, yawOffset = 0, lift = 0, color = null }) {
    const standing = records.filter((r) => !r.down);
    const cells = new Map();
    for (const rec of standing) {
      const key = `${Math.floor(rec.x / STREET_CELL_M)}_${Math.floor(rec.z / STREET_CELL_M)}`;
      if (!cells.has(key)) cells.set(key, []);
      cells.get(key).push(rec);
    }
    const m = new THREE.Matrix4();
    const c = new THREE.Color();
    for (const [key, recs] of cells) {
      for (let p = 0; p < parts.length; p++) {
        const inst = new THREE.InstancedMesh(parts[p].geo, parts[p].mat, recs.length);
        inst.name = `${name}_${key}_${p}`;
        inst.castShadow = castShadow;
        inst.receiveShadow = true;
        recs.forEach((rec, i) => {
          inst.setMatrixAt(i, this._recordMatrix(rec, m, yawOffset, lift));
          if (color) {
            color(rec, c);
            inst.setColorAt(i, c);
          }
          rec.slots.push({ inst, i });
        });
        inst.computeBoundingSphere();
        this._addStreetChunk(inst, inst.boundingSphere, STREET_RANGE[range], name);
      }
    }
  }

  _addStreetChunk(mesh, sphere, range, name) {
    const chunk = { mesh, name, x: sphere.center.x, z: sphere.center.z, r: sphere.radius, maxDist: range[this.isTouch ? 0 : 1] };
    mesh.visible = Math.hypot(chunk.x - (this._streetFocusX ?? 0), chunk.z - (this._streetFocusZ ?? 0)) - chunk.r <= chunk.maxDist;
    this.streetChunks.push(chunk);
    this.streetscapeGroup.add(mesh);
  }

  _removeStreetChunks(name) {
    this.streetChunks = this.streetChunks.filter((c) => {
      if (c.name !== name) return true;
      this.streetscapeGroup.remove(c.mesh);
      c.mesh.geometry.dispose();
      c.mesh.dispose();
      return false;
    });
  }

  updateStreetscapeVisibility(px, pz) {
    this._streetFocusX = px;
    this._streetFocusZ = pz;
    for (const c of this.streetChunks) c.mesh.visible = Math.hypot(c.x - px, c.z - pz) - c.r <= c.maxDist;
    for (const p of this.pedestrians) {
      const d = Math.hypot(p.pos.x - px, p.pos.z - pz);
      p.root.visible = d < (this.isTouch ? 170 : 240);
      const shadow = d < SHADOW_REACH_M;
      if (p.shadow === shadow) continue;
      p.shadow = shadow;
      p.root.traverse((o) => { if (o.isMesh) o.castShadow = shadow; });
    }
  }

  mountStreetscapeGLB(id, gltfScene) {
    if (!gltfScene) return false;
    this.optimizeVehicleTextures(gltfScene);
    const sp = this.streetProps;
    const simple = (key, opts = {}, polish = null) => {
      const parts = this._streetParts(gltfScene, null, polish);
      if (parts) this._spawnStreetInstances(parts, sp[key] || [], { name: id, range: key, castShadow: true, ...opts });
    };
    if (id === "pbot_streetlight_led") {
      this._removeStreetChunks("Streetlight_Standin");
      for (const rec of sp.streetlights) rec.slots = [];
      simple("streetlights", {}, (m) => {
        if (!/lens/i.test(m.name || "")) return m;
        m.emissive.setHex(0xffdcae);
        m.emissiveMap = null;
        m.emissiveIntensity = this.lampHeadMaterial?.emissiveIntensity ?? 0.15;
        this.lampHeadMaterial = m;
        return m;
      });
    } else if (id === "pbot_traffic_signal_gantry") {
      this._mountSignalGantries(gltfScene);
    } else if (id === "pbot_sign_stop") {
      simple("signs_stop", { yawOffset: Math.PI * 0.5 });
    } else if (id === "pbot_sign_speed20") {
      simple("signs_speed20", { yawOffset: Math.PI * 0.5 });
    } else if (id === "pbot_sign_streetname") {
      simple("signs_streetname");
    } else if (id === "bush_pnw_shrub") {
      simple("bushes", { castShadow: false });
    } else if (id === "hedge_boxwood_row") {
      simple("hedges_boxwood");
    } else if (id === "fence_wood_cedar") {
      simple("fences_cedar");
    } else if (id === "power_pole_pge") {
      simple("power_poles");
      this._buildWireMeshes();
    } else if (id === "v15_utility_hardware_kit") {
      const poles = (sp.power_poles || []).filter((p) => !p.bare);
      const kit = (node, list, lift) => {
        const parts = this._streetParts(gltfScene, node);
        if (parts) this._spawnStreetInstances(parts, list, { name: node, range: "hardware", castShadow: true, lift });
      };
      kit("PGE_Crossarm_Insulators", poles, POLE_CROSSARM_Y);
      kit("PGE_Transformer_Can", poles.filter((_, i) => i % 4 === 0), POLE_TRANSFORMER_Y);
      kit("Telecom_Splice_Enclosure", poles.filter((_, i) => i % 5 === 2), 7.55);
    } else if (id === "v15_portland_bins_dumpsters") {
      ["Bin_Trash_DarkGreen", "Bin_Recycle_LightBlue", "Bin_Glass_Curby"].forEach((node, cart) => {
        const parts = this._streetParts(gltfScene, node);
        if (parts) this._spawnStreetInstances(parts, sp.curb_bins.filter((r) => r.cart === cart), { name: node, range: "curb_bins", castShadow: true });
      });
    } else {
      return false;
    }
    return true;
  }

  // ---- Live signals: 12 s green, 3 s amber, 15 s red, with the cross street on the opposite phase ----
  _mountSignalGantries(gltfScene) {
    const list = this.streetProps.signal_gantries || [];
    const offsets = [];
    list.forEach((g, i) => {
      // All gantries of one intersection share a clock
      const mate = list.findIndex((o, j) => j < i && Math.hypot(o.x - g.x, o.z - g.z) < 45);
      offsets[i] = mate >= 0 ? offsets[mate] : hashXZ(g.x, g.z) > 0.5 ? 7 : 0;
      g.phase = (Math.abs(Math.sin(g.yaw)) > 0.7 ? 1 : 0) + (offsets[i] ? 2 : 0);
    });
    const base = this._streetParts(gltfScene);
    if (!base) return;
    for (let phase = 0; phase < 4; phase++) {
      const recs = list.filter((g) => g.phase === phase);
      if (!recs.length) continue;
      const lenses = {};
      const parts = base.map(({ geo, mat }) => {
        const lens = /Sig_(Red|Amber|Green)Lens/.exec(mat.name || "")?.[1];
        if (!lens) return { geo, mat };
        const m = mat.clone();
        m.emissive.setHex({ Red: 0xff1a12, Amber: 0xffa200, Green: 0x14ff86 }[lens]);
        m.emissiveMap = null;
        m.color.copy(m.emissive).multiplyScalar(0.22);
        m.emissiveIntensity = 0;
        lenses[lens] = m;
        return { geo, mat: m };
      });
      this._spawnStreetInstances(parts, recs, { name: `SignalGantry_${phase}`, range: "signal_gantries", castShadow: true });
      this.signalPhases.push({ shift: (phase & 1 ? 15 : 0) + (phase & 2 ? 7 : 0), lenses, lit: "" });
    }
  }

  _updateSignals(time) {
    for (const s of this.signalPhases) {
      const t = (time + s.shift) % 30;
      const lit = t < 12 ? "Green" : t < 15 ? "Amber" : "Red";
      if (lit === s.lit) continue;
      s.lit = lit;
      for (const [name, m] of Object.entries(s.lenses)) m.emissiveIntensity = name === lit ? 4.2 : 0.02;
    }
  }

  // ---- Overhead lines: each pole is strung to the next one ahead of it on the same side of the street ----
  _linkPowerPoles() {
    const poles = this.streetProps.power_poles || [];
    const [cx0, cz0, cx1, cz1] = STATION9_WIRE_CLEAR;
    const inClear = (x, z) => x > cx0 && x < cx1 && z > cz0 && z < cz1;
    for (const p of poles) {
      p.spans = [];
      p.bare = inClear(p.x, p.z);
    }
    const linked = new Set();
    poles.forEach((a, i) => {
      if (a.bare) return;
      const ax = -Math.sin(a.yaw);
      const az = -Math.cos(a.yaw);
      for (const dir of [1, -1]) {
        let best = -1;
        let bestD = 75;
        poles.forEach((b, j) => {
          if (j === i || b.bare) return;
          const dx = b.x - a.x;
          const dz = b.z - a.z;
          const along = (dx * ax + dz * az) * dir;
          if (along < 12 || along >= bestD || Math.abs(dx * az - dz * ax) > 4.5) return;
          if (Math.abs(Math.cos(b.yaw - a.yaw)) < 0.906) return; // more than 25 degrees apart
          best = j;
          bestD = along;
        });
        if (best < 0) continue;
        const key = i < best ? `${i}_${best}` : `${best}_${i}`;
        if (linked.has(key)) continue;
        linked.add(key);
        const b = poles[best];
        let crosses = false;
        for (let k = 1; k < 8; k++) crosses = crosses || inClear(a.x + ((b.x - a.x) * k) / 8, a.z + ((b.z - a.z) * k) / 8);
        if (crosses) continue;
        const span = { a, b, attr: null, start: 0 };
        this.wireSpans.push(span);
        a.spans.push(span);
        b.spans.push(span);
      }
    });
  }

  _wireEnd(pole, tier, dx, out) {
    return out.set(pole.x + Math.cos(pole.yaw) * dx, pole.y + tier.y, pole.z - Math.sin(pole.yaw) * dx);
  }

  _buildWireMeshes() {
    const live = this.wireSpans.filter((s) => !s.a.down && !s.b.down);
    if (!live.length) return;
    const mat = new THREE.LineBasicMaterial({ color: 0x15181c });
    const cells = new Map();
    for (const s of live) {
      const key = `${Math.floor((s.a.x + s.b.x) / 2 / STREET_CELL_M)}_${Math.floor((s.a.z + s.b.z) / 2 / STREET_CELL_M)}`;
      if (!cells.has(key)) cells.set(key, []);
      cells.get(key).push(s);
    }
    const p0 = new THREE.Vector3();
    const p1 = new THREE.Vector3();
    const vertsPerSpan = WIRES_PER_SPAN * WIRE_SEGMENTS * 2;
    for (const spans of cells.values()) {
      const arr = new Float32Array(spans.length * vertsPerSpan * 3);
      const attr = new THREE.BufferAttribute(arr, 3);
      let o = 0;
      spans.forEach((s, n) => {
        s.attr = attr;
        s.start = n * vertsPerSpan;
        s.count = vertsPerSpan;
        const flip = Math.cos(s.a.yaw - s.b.yaw) < 0 ? -1 : 1; // poles facing opposite ways: do not cross the phases
        const slack = clamp(Math.hypot(s.a.x - s.b.x, s.a.z - s.b.z) / 45, 0.4, 1.5);
        for (const tier of WIRE_TIERS) {
          for (const dx of tier.dx) {
            this._wireEnd(s.a, tier, dx, p0);
            this._wireEnd(s.b, tier, dx * flip, p1);
            for (let k = 0; k < WIRE_SEGMENTS; k++) {
              for (const t of [k / WIRE_SEGMENTS, (k + 1) / WIRE_SEGMENTS]) {
                arr[o++] = lerp(p0.x, p1.x, t);
                arr[o++] = lerp(p0.y, p1.y, t) - tier.sag * slack * 4 * t * (1 - t);
                arr[o++] = lerp(p0.z, p1.z, t);
              }
            }
          }
        }
      });
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", attr);
      geo.computeBoundingSphere();
      const lines = new THREE.LineSegments(geo, mat);
      lines.name = "PGE_Overhead_Lines";
      this._addStreetChunk(lines, geo.boundingSphere, STREET_RANGE.wires, "wires");
    }
  }

  /** Takes the lines off a pole that fell. Returns where each dropped span is still fastened at its far end. */
  dropWireSpans(pole) {
    const ends = [];
    for (const s of pole.spans || []) {
      if (s.cut) continue;
      s.cut = true;
      const far = s.a === pole ? s.b : s.a;
      if (s.attr) {
        const { attr, start, count } = s;
        for (let i = start + 1; i < start + count; i++) attr.setXYZ(i, attr.getX(start), attr.getY(start), attr.getZ(start));
        attr.addUpdateRange(start * 3, count * 3);
        attr.needsUpdate = true;
      }
      ends.push({ x: far.x, y: far.y + 9.4, z: far.z });
    }
    return ends;
  }

  /**
   * Takes one prop out of its instanced batches. Returns the very same model as a free group whose origin is the prop's foot,
   * or null while its GLB has not arrived.
   */
  detachProp(rec) {
    rec.down = true;
    if (rec.halo !== undefined && this.lampHaloGroup) {
      this.lampHaloGroup.geometry.attributes.position.setY(rec.halo, -500);
      this.lampHaloGroup.geometry.attributes.position.needsUpdate = true;
    }
    if (!rec.slots?.length) return null;
    const group = new THREE.Group();
    group.position.set(rec.x, rec.y, rec.z);
    const m = new THREE.Matrix4();
    const gone = new THREE.Matrix4().makeScale(0, 0, 0).setPosition(rec.x, rec.y, rec.z);
    const c = new THREE.Color();
    for (const { inst, i } of rec.slots) {
      inst.getMatrixAt(i, m);
      m.elements[12] -= rec.x;
      m.elements[13] -= rec.y;
      m.elements[14] -= rec.z;
      // An instanced mesh of one keeps the paint or leaf tint, and every custom shader, exactly as they were
      const one = new THREE.InstancedMesh(inst.geometry, inst.material, 1);
      one.setMatrixAt(0, m);
      if (inst.instanceColor) {
        inst.getColorAt(i, c);
        one.setColorAt(0, c);
      }
      one.castShadow = true;
      one.receiveShadow = true;
      group.add(one);
      inst.setMatrixAt(i, gone);
      inst.instanceMatrix.needsUpdate = true;
    }
    rec.slots = [];
    return group;
  }

  // ---- Crisp World-Space Landmark & Portland Business Signage ----
  _buildBusinessSignage() {
    const signGroup = new THREE.Group();
    signGroup.name = "Portland_Landmark_Signs";

    const featured = this.businesses.slice(0, 14);
    for (const b of featured) {
      const tex = this._makeSignTexture(b.name, b.corridor || b.category);
      const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: true, depthWrite: false });
      const sp = new THREE.Sprite(mat);
      const y = this.sampleHeight(b.x, b.z) + (b.name.includes("Station 9") ? 11.5 : 13.5);
      sp.position.set(b.x, y, b.z);
      sp.scale.set(16, 4, 1);
      signGroup.add(sp);
    }
    this.worldGroup.add(signGroup);
  }

  _makeSignTexture(title, subtitle) {
    const c = document.createElement("canvas");
    c.width = 512;
    c.height = 128;
    const ctx = c.getContext("2d");

    ctx.fillStyle = "rgba(11, 18, 28, 0.84)";
    ctx.strokeStyle = "rgba(52, 211, 153, 0.85)";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.roundRect(8, 12, 496, 104, 18);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 30px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(title.slice(0, 30), 256, 50);

    ctx.fillStyle = "#86efac";
    ctx.font = "600 18px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(String(subtitle || "PORTLAND FMA 09").toUpperCase().slice(0, 38), 256, 88);

    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  toggleBayDoor() {
    this.bay1Open = !this.bay1Open;
    return this.bay1Open;
  }

  // ---- Portland Rain Streak Curtain ----
  _buildRainParticles() {
    const count = 2000;
    const positions = new Float32Array(count * 3);
    const rand = seededRand(888);
    for (let i = 0; i < count; i++) {
      positions[i * 3] = (rand() - 0.5) * 76;
      positions[i * 3 + 1] = rand() * 34;
      positions[i * 3 + 2] = (rand() - 0.5) * 76;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({
      color: 0xc2daf8,
      size: 0.24,
      transparent: true,
      opacity: 0.56,
      depthWrite: false,
    });
    this.rainSystem = new THREE.Points(geo, mat);
    this.rainSystem.frustumCulled = false;
    this.rainSystem.visible = false;
    this.scene.add(this.rainSystem);
  }

  update(dt, focusPos, simContext = null) {
    // Animate Bay 1 overhead door smoothly
    if (this.bay1DoorPivot) {
      const target = this.bay1Open ? 1.0 : 0.0;
      this.bay1OpenT += (target - this.bay1OpenT) * Math.min(1, dt * 3.5);
      this.bay1DoorPivot.position.y = this.bay1BaseY + this.bay1OpenT * 4.05;
    }

    // Keep the tight 68 m shadow box around the active player/rig
    this.updateShadowFocus(focusPos, simContext?.viewDir);
    this._updateSignals(simContext?.time ?? performance.now() * 0.001);

    // Animate 18 living bone-rigged Portland pedestrians
    if (this.pedestrians.length > 0) {
      const t = simContext?.time ?? performance.now() * 0.001;
      this._animatePedestrians(dt, t, simContext);
    }

    // Rain animation around camera/player
    if (this.rainSystem && this.isRain) {
      this.rainSystem.position.set(focusPos.x, focusPos.y - 2, focusPos.z);
      const arr = this.rainSystem.geometry.attributes.position.array;
      const drop = dt * 26.0;
      for (let i = 1; i < arr.length; i += 3) {
        arr[i] -= drop;
        if (arr[i] < 0) arr[i] += 34;
      }
      this.rainSystem.geometry.attributes.position.needsUpdate = true;
    }
  }

  // ---- OBB Building Collision Helper for Engine 9 & On-Foot Player ----
  /** Pushes pos out of every footprint within radius (4 m at most). `normal` receives the direction of the push. */
  resolveBuildingCollision(pos, radius, normal = null) {
    let hit = false;
    const near = this._colliderGrid.get(`${Math.floor(pos.x / COLLIDER_GRID_M)}_${Math.floor(pos.z / COLLIDER_GRID_M)}`);
    if (!near) return false;
    const bodyTop = pos.y + (radius > 0.8 ? 3.1 : 1.85);
    const stepClear = pos.y + 0.40;
    for (let i = 0; i < near.length; i++) {
      const b = near[i];
      if (b.disabledByHero) continue;
      if (b.minY !== undefined && b.maxY !== undefined) {
        if (b.minY > bodyTop || b.maxY < stepClear) continue;
      }
      const dx = pos.x - b.cx;
      const dz = pos.z - b.cz;
      const lx = dx * b.cos - dz * b.sin;
      const lz = dx * b.sin + dz * b.cos;

      const cx = clamp(lx, -b.hx, b.hx);
      const cz = clamp(lz, -b.hz, b.hz);
      const px = lx - cx;
      const pz = lz - cz;
      const distSq = px * px + pz * pz;

      if (distSq < radius * radius) {
        hit = true;
        let pushX = 0;
        let pushZ = 0;
        if (distSq > 1e-6) {
          const d = Math.sqrt(distSq);
          const overlap = radius - d;
          pushX = (px / d) * overlap;
          pushZ = (pz / d) * overlap;
        } else {
          const penX = b.hx - Math.abs(lx) + radius;
          const penZ = b.hz - Math.abs(lz) + radius;
          if (penX < penZ) pushX = lx >= 0 ? penX : -penX;
          else pushZ = lz >= 0 ? penZ : -penZ;
        }
        const wx = pushX * b.cos + pushZ * b.sin;
        const wz = -pushX * b.sin + pushZ * b.cos;
        pos.x += wx;
        pos.z += wz;
        if (normal) {
          const l = Math.hypot(wx, wz) || 1;
          normal.set(wx / l, 0, wz / l);
        }
      }
    }
    return hit;
  }

  getNearestStreetAndLandmark(x, z) {
    let street = "SE Cesar E Chavez Blvd";
    if (Math.abs(x - this.chavezX) < 28 && Math.abs(z) < 75) {
      street = "SE Cesar E Chavez Blvd (Station 9)";
    } else if (Math.abs(z + 156) < 28) {
      street = "SE Hawthorne Blvd";
    } else if (Math.abs(z + 650) < 28) {
      street = "SE Belmont St";
    } else if (Math.abs(z - 648) < 32) {
      street = "SE Division St";
    } else if (this.streetNames.length > 0) {
      let bestD2 = Infinity;
      for (let i = 0; i < this.streetNames.length; i++) {
        const s = this.streetNames[i];
        const dx = Number(s[0]) - x;
        const dz = Number(s[1]) - z;
        const d2 = dx * dx + dz * dz;
        if (d2 < bestD2) {
          bestD2 = d2;
          street = String(s[2]);
        }
      }
    }

    let bestBiz = "Portland Fire & Rescue — FMA 09";
    let bestBizD = 260;
    for (const b of this.businesses) {
      const d = Math.hypot(b.x - x, b.z - z);
      if (d < bestBizD) {
        bestBizD = d;
        bestBiz = `${b.name} (${Math.round(d)}m)`;
      }
    }

    return { street, landmark: bestBiz };
  }
}
