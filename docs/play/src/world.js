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
};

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
    this.buildingColliders = []; // { cx, cz, hx, hz, cos, sin, topY }
    this.hydrantPositions = [];
    this.streetlampPositions = [];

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

    this._initLightingAndSky();
    this._buildProceduralTextures();
    this._buildTerrain();
    this._buildRoadNetwork();
    this._buildBuildings();
    this._buildTrees();
    this._buildStreetlights();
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

  // ---- Sky, PMREM Environment IBL, Directional Sun + Tight 70m Tracking Shadows ----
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
    this.envRenderTarget = null;

    this.shadowHalf = 70;
    this.sunLight = new THREE.DirectionalLight(0xfff4e0, 2.45);
    this.sunLight.castShadow = true;
    this.sunLight.shadow.mapSize.set(2048, 2048);
    this.sunLight.shadow.camera.left = -this.shadowHalf;
    this.sunLight.shadow.camera.right = this.shadowHalf;
    this.sunLight.shadow.camera.top = this.shadowHalf;
    this.sunLight.shadow.camera.bottom = -this.shadowHalf;
    this.sunLight.shadow.camera.near = 10;
    this.sunLight.shadow.camera.far = 360;
    this.sunLight.shadow.bias = -0.00035;
    this.sunLight.shadow.normalBias = 0.025;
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
      r.mat.roughness = lerp(r.baseRoughness, 0.16, p.wetness);
      r.mat.metalness = lerp(r.baseMetalness, 0.28, p.wetness);
      r.mat.envMapIntensity = lerp(0.85, 1.65, p.wetness);
    }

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

    this._applyWeatherToMaterialLists(p);

    if (this.lampHeadMaterial) {
      this.lampHeadMaterial.emissiveIntensity = this.isNight ? 3.2 : this.weatherKey === "sunset" ? 1.5 : 0.2;
    }
    if (this.lampHaloGroup) {
      this.lampHaloGroup.visible = this.isNight || this.weatherKey === "sunset";
    }
    if (this.rainSystem) {
      this.rainSystem.visible = this.isRain;
    }
  }

  updateShadowFocus(focusPos) {
    // Snap shadow camera center to shadow texel increments to eliminate edge shimmer
    const texelWorld = (this.shadowHalf * 2) / 2048;
    const fx = Math.round(focusPos.x / texelWorld) * texelWorld;
    const fy = Math.round(focusPos.y / texelWorld) * texelWorld;
    const fz = Math.round(focusPos.z / texelWorld) * texelWorld;
    this.sunLight.target.position.set(fx, fy, fz);
    this.sunLight.position.set(
      fx + this.sunDir.x * 165,
      fy + Math.max(this.sunDir.y, 0.25) * 165,
      fz + this.sunDir.z * 165
    );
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

      this.buildingColliders.push({
        cx,
        cz,
        hx: w * 0.5,
        hz: d * 0.5,
        cos: Math.cos(-yaw),
        sin: Math.sin(-yaw),
        topY: baseY + h,
      });
    }

    this._rebuildFallbackBuildings();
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
      if (this.innerBuildingsMounted && Math.hypot(entry.cx, entry.cz) <= hideRadius) {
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

      primitives.push({ geo, mat, isFoliage });
    });

    if (!primitives.length) return;
    this.realTreeTemplates.set(speciesKey, { primitives, modelH });

    if (speciesKey === "douglas_fir") {
      this._rebuildRealConiferTrees();
    } else {
      this._rebuildRealBroadleafTrees();
    }
  }

  _clearGroupInstancedMeshes(group) {
    while (group.children.length > 0) {
      const child = group.children.pop();
      group.remove(child);
    }
  }

  _createTreeBatch(group, tpl, records, batchName) {
    if (!tpl || !records.length) return;
    const dummy = new THREE.Object3D();
    const tint = new THREE.Color();

    // Spatial 280m x 280m chunking so Three.js frustum-culls & distance-culls off-screen PNW trees
    // (cuts per-frame tree rasterization from ~2.8M tris down to ~220K with ZERO quality drop!)
    const CELL = 280;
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

      for (let pIdx = 0; pIdx < tpl.primitives.length; pIdx++) {
        const prim = tpl.primitives[pIdx];
        const inst = new THREE.InstancedMesh(prim.geo, prim.mat, cellRecs.length);
        inst.castShadow = false;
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
        child.visible = Math.hypot(c.x - px, c.z - pz) <= maxDist;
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

  // ---- REAL Desktop World GLB Mounting (Terrain, Seamless Roads, PBOT Sidewalks, PBR Inner Buildings & Roofs) ----
  _polishTexturesAnisotropy(mat) {
    if (!mat) return;
    for (const k of ["map", "normalMap", "roughnessMap", "metalnessMap", "aoMap", "emissiveMap"]) {
      if (mat[k]) mat[k].anisotropy = this.maxAnisotropy;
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
        this._polishTexturesAnisotropy(m);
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
        }
      }
    });

    this.realTerrainRoot = gltfScene;
    this.worldGroup.add(gltfScene);

    // Hide procedural green DEM stand-in seamlessly so real 20cm Summer 2024 PortlandMaps HD Ortho takes over!
    if (this.fallbackTerrainMesh) {
      this.fallbackTerrainMesh.visible = false;
    }
  }

  mountRoadsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realRoadsRoot) this.worldGroup.remove(this.realRoadsRoot);

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    gltfScene.position.set(0, box.max.y < 35 ? this.st9Z0 : 0, 0);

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
      }
    });

    this.realSidewalksRoot = gltfScene;
    this.worldGroup.add(gltfScene);
  }

  mountInnerBuildingsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realBuildingsRoot) this.worldGroup.remove(this.realBuildingsRoot);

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
        this._polishTexturesAnisotropy(m);
        if (o.geometry?.attributes?.color) m.vertexColors = true;
        const nm = (m.name || "").toLowerCase();
        if (nm.includes("glass")) {
          m.side = THREE.DoubleSide;
          m.roughness = 0.14;
          m.metalness = 0.20;
          m.envMapIntensity = 1.35;
        } else {
          m.envMapIntensity = 0.72;
        }
      }
    });

    this.realBuildingsRoot = gltfScene;
    this.innerBuildingsMounted = true;
    this.worldGroup.add(gltfScene);

    // Clip any hero landmarks that already loaded before buildings_inner_v4.glb
    for (const rect of this.heroCutRects) {
      this._clipShellGroupByRect(this.realBuildingsRoot, rect);
    }
    // Hide all synthetic box buildings inside 440m (keep only distant skyline > 440m!)
    this._rebuildFallbackBuildings();
  }

  mountInnerRoofsGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.realRoofsRoot) this.worldGroup.remove(this.realRoofsRoot);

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
        this._polishTexturesAnisotropy(m);
        if (o.geometry?.attributes?.color) m.vertexColors = true;
        m.envMapIntensity = 0.65;
      }
    });

    this.realRoofsRoot = gltfScene;
    this.worldGroup.add(gltfScene);

    for (const rect of this.heroCutRects) {
      this._clipShellGroupByRect(this.realRoofsRoot, rect);
    }
  }

  // Cleanly removes triangles from buildings_inner_v4 / roofs that overlap a mounted V16 hero landmark
  _clipShellGroupByRect(root, rect) {
    if (!root || !rect) return;
    root.updateMatrixWorld(true);
    const [x0, z0, x1, z1] = rect;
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
    const box = new THREE.Box3().setFromObject(gltfScene);
    if (box.max.y < 35) {
      const p = this.heroPlacements.station9;
      gltfScene.position.set(p.x, p.y, p.z);
      gltfScene.rotation.y = THREE.MathUtils.degToRad(p.yaw_deg);
    } else {
      gltfScene.position.set(0, 0, 0);
    }
    gltfScene.traverse((o) => {
      if (o.isMesh) {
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

    // Hide Godot invisible collider/marker helper nodes inside V16 hero GLBs
    gltfScene.traverse((o) => {
      if (/_Markers$/i.test(o.name) || /^(BOX|OBOX|FLOOR|RAMP|SILL|BOLLARD|POLE|PROP|CORRAL)_/i.test(o.name)) {
        o.visible = false;
      }
    });

    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3();
    gltfScene.traverse((o) => {
      if (o.isMesh && o.visible) box.expandByObject(o);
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

    this.heroLandmarks.set(id, gltfScene);
    this.worldGroup.add(gltfScene);

    // Cut overlapping generic buildings ONCE per hero ID (never re-clips on proximity remount!)
    if (!this._cutHeroIds) this._cutHeroIds = new Set();
    if (!this._cutHeroIds.has(id)) {
      this._cutHeroIds.add(id);
      let cutRect = HERO_SHELL_CUTS[id];
      if (!cutRect && !box.isEmpty()) {
        cutRect = [box.min.x - 1.0, box.min.z - 1.0, box.max.x + 1.0, box.max.z + 1.0];
      }
      if (cutRect) {
        this.heroCutRects.push(cutRect);
        this._rebuildFallbackBuildings();
        if (this.realBuildingsRoot) this._clipShellGroupByRect(this.realBuildingsRoot, cutRect);
        if (this.realRoofsRoot) this._clipShellGroupByRect(this.realRoofsRoot, cutRect);
      }
    }

    this._applyWeatherToMaterialLists(WEATHER_PRESETS[this.weatherKey] || WEATHER_PRESETS.day);
  }

  unmountHeroLandmarkGLB(id) {
    const root = this.heroLandmarks.get(id);
    if (!root) return false;
    this.worldGroup.remove(root);
    this.heroLandmarks.delete(id);
    const disposedMats = new Set();
    const seenGeo = new Set();
    const seenTex = new Set();
    const texKeys = ["map", "normalMap", "roughnessMap", "metalnessMap", "aoMap", "emissiveMap", "alphaMap", "bumpMap"];
    root.traverse((o) => {
      if (!o.isMesh) return;
      if (o.geometry && !seenGeo.has(o.geometry)) {
        seenGeo.add(o.geometry);
        o.geometry.dispose();
      }
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      for (const m of mats) {
        if (!m || disposedMats.has(m)) continue;
        disposedMats.add(m);
        for (const k of texKeys) {
          const t = m[k];
          if (t && typeof t.dispose === "function" && !seenTex.has(t)) {
            seenTex.add(t);
            t.dispose();
          }
        }
        m.dispose?.();
      }
    });
    if (this.heroEmissiveMaterials && disposedMats.size > 0) {
      this.heroEmissiveMaterials = this.heroEmissiveMaterials.filter((e) => !disposedMats.has(e.mat));
    }
    return true;
  }

  static getHeroCenter(id) {
    const r = HERO_SHELL_CUTS[id];
    if (!r) return { x: 0, z: 0 };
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

  // ---- PBOT Cobra-Head Streetlights + Night Halo Glows ----
  _buildStreetlights() {
    let raw = Array.isArray(this.data.streetlights) ? this.data.streetlights : [];
    if (raw.length === 0) {
      raw = [];
      for (let z = -340; z <= 280; z += 42) {
        raw.push([this.chavezX - 9.5, this.sampleHeight(this.chavezX - 9.5, z), z, 0]);
        raw.push([this.chavezX + 9.5, this.sampleHeight(this.chavezX + 9.5, z), z, Math.PI]);
      }
      for (let x = -360; x <= 260; x += 48) {
        raw.push([x, this.sampleHeight(x, -148), -148, Math.PI * 0.5]);
      }
    }

    const lamps = [];
    for (const sl of raw) {
      const x = Number(sl[0] ?? 0);
      const yRaw = Number(sl[1] ?? 0);
      const z = Number(sl[2] ?? 0);
      const yaw = Number(sl[3] ?? 0);
      if (Math.abs(x) > 1050 || Math.abs(z) > 1050) continue;
      const y = this.sampleHeight(x, z);
      lamps.push({ x, y: Math.abs(yRaw - y) < 12 ? yRaw : y, z, yaw });
    }
    this.streetlampPositions = lamps;
    if (!lamps.length) return;

    const poleParts = [];
    const shaft = new THREE.CylinderGeometry(0.08, 0.13, 8.2, 6);
    shaft.translate(0, 4.1, 0);
    poleParts.push(shaft.toNonIndexed());
    const arm = new THREE.BoxGeometry(2.1, 0.12, 0.12);
    arm.translate(1.0, 8.05, 0);
    poleParts.push(arm.toNonIndexed());
    const poleGeo = mergeGeometries(poleParts, false);
    const poleMat = new THREE.MeshStandardMaterial({ color: 0x3b424c, roughness: 0.5, metalness: 0.72 });

    const poleInst = new THREE.InstancedMesh(poleGeo, poleMat, lamps.length);
    poleInst.name = "Portland_Streetlight_Poles";

    const headGeo = new THREE.BoxGeometry(0.68, 0.14, 0.34);
    this.lampHeadMaterial = new THREE.MeshStandardMaterial({
      color: 0xffefc9,
      emissive: 0xffbe66,
      emissiveIntensity: 0.25,
      roughness: 0.2,
    });
    const headInst = new THREE.InstancedMesh(headGeo, this.lampHeadMaterial, lamps.length);
    headInst.name = "Portland_Streetlight_Heads";

    const haloCanvas = document.createElement("canvas");
    haloCanvas.width = 64;
    haloCanvas.height = 64;
    const hctx = haloCanvas.getContext("2d");
    const hg = hctx.createRadialGradient(32, 32, 2, 32, 32, 30);
    hg.addColorStop(0, "rgba(255, 224, 155, 0.95)");
    hg.addColorStop(0.35, "rgba(255, 188, 95, 0.42)");
    hg.addColorStop(1, "rgba(255, 150, 50, 0)");
    hctx.fillStyle = hg;
    hctx.fillRect(0, 0, 64, 64);
    const haloTex = new THREE.CanvasTexture(haloCanvas);
    haloTex.colorSpace = THREE.SRGBColorSpace;
    const haloMat = new THREE.SpriteMaterial({
      map: haloTex,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.lampHaloGroup = new THREE.Group();
    this.lampHaloGroup.visible = false;

    const dummy = new THREE.Object3D();
    for (let i = 0; i < lamps.length; i++) {
      const l = lamps[i];
      dummy.position.set(l.x, l.y, l.z);
      dummy.rotation.set(0, l.yaw, 0);
      dummy.scale.setScalar(1);
      dummy.updateMatrix();
      poleInst.setMatrixAt(i, dummy.matrix);

      const hx = l.x + Math.cos(l.yaw) * 1.95;
      const hz = l.z - Math.sin(l.yaw) * 1.95;
      dummy.position.set(hx, l.y + 7.98, hz);
      dummy.updateMatrix();
      headInst.setMatrixAt(i, dummy.matrix);

      if (i % 2 === 0 && Math.hypot(l.x, l.z) < 520) {
        const sp = new THREE.Sprite(haloMat);
        sp.position.set(hx, l.y + 7.85, hz);
        sp.scale.set(5.2, 5.2, 1);
        this.lampHaloGroup.add(sp);
      }
    }
    poleInst.instanceMatrix.needsUpdate = true;
    headInst.instanceMatrix.needsUpdate = true;
    this.worldGroup.add(poleInst, headInst, this.lampHaloGroup);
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

    // Update tight 70m shadow frustum around active player/rig
    this.updateShadowFocus(focusPos);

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
  resolveBuildingCollision(pos, radius) {
    let hit = false;
    for (let i = 0; i < this.buildingColliders.length; i++) {
      const b = this.buildingColliders[i];
      if (Math.abs(pos.x - b.cx) > b.hx + radius + 8) continue;
      if (Math.abs(pos.z - b.cz) > b.hz + radius + 8) continue;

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
