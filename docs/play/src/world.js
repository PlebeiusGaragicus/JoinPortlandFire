import * as THREE from "three";
import { Sky } from "three/addons/objects/Sky.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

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

const CURATED_BUSINESSES = [
  { name: "Portland Fire Station 9", x: -16.5, z: -4.5, corridor: "SE Cesar E Chavez Blvd", category: "Fire Station" },
  { name: "Hawthorne Fred Meyer", x: -106.0, z: -228.0, corridor: "SE Hawthorne Blvd & 39th", category: "Grocery" },
  { name: "Bagdad Theater & Pub", x: -220.0, z: -140.0, corridor: "SE Hawthorne Blvd", category: "Historic Theater" },
  { name: "Powell's Books on Hawthorne", x: -206.0, z: -172.0, corridor: "SE Hawthorne Blvd", category: "Bookstore" },
  { name: "Nick's Famous Coney Island", x: -145.0, z: -171.0, corridor: "SE Hawthorne Blvd", category: "Landmark Diner" },
  { name: "Chase Bank — Hawthorne", x: -22.0, z: -138.0, corridor: "SE 39th & Hawthorne", category: "Bank" },
  { name: "Jiffy Lube — Chavez", x: -58.0, z: -120.0, corridor: "SE Cesar E Chavez Blvd", category: "Auto Service" },
  { name: "Tom's Restaurant & Bar", x: -16.0, z: 632.0, corridor: "SE 39th & Division", category: "Landmark Diner" },
  { name: "Belmont Library", x: -42.0, z: -632.0, corridor: "SE Belmont & 39th", category: "Public Library" },
];

const WEATHER_PRESETS = {
  day: {
    label: "PNW Sunny Day",
    elevation: 42,
    azimuth: 148,
    turbidity: 3.4,
    rayleigh: 1.7,
    mieCoefficient: 0.004,
    mieDirectionalG: 0.82,
    sunColor: 0xfff2dc,
    sunIntensity: 2.35,
    hemiSky: 0x7cb6f5,
    hemiGround: 0x263122,
    hemiIntensity: 0.56,
    fogColor: 0xaac4dc,
    fogDensity: 0.00048,
    exposure: 0.88,
    emissiveScale: 0.08,
    wetness: 0.0,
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
    sunIntensity: 2.6,
    hemiSky: 0xf9a875,
    hemiGround: 0x2c2938,
    hemiIntensity: 0.72,
    fogColor: 0xd19479,
    fogDensity: 0.00072,
    exposure: 1.06,
    emissiveScale: 0.55,
    wetness: 0.12,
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
    sunIntensity: 1.45,
    hemiSky: 0x9eb2c7,
    hemiGround: 0x363e38,
    hemiIntensity: 1.25,
    fogColor: 0x98a9b8,
    fogDensity: 0.00105,
    exposure: 1.04,
    emissiveScale: 0.25,
    wetness: 0.35,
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
    sunIntensity: 0.52,
    hemiSky: 0x233554,
    hemiGround: 0x11151d,
    hemiIntensity: 0.48,
    fogColor: 0x0e1624,
    fogDensity: 0.00155,
    exposure: 1.15,
    emissiveScale: 1.45,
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

export class WorldManager {
  constructor(scene, renderer, runtimeData) {
    this.scene = scene;
    this.renderer = renderer;
    this.data = runtimeData || {};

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
    // Match the raised dark asphalt road ribbon (+ROAD_CLEARANCE_M + 0.05 on arterials) so tires sit 100% flush on asphalt!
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

  // ---- Sky, PMREM Environment IBL, Directional Sun + Tracking Shadows ----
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

    this.sunLight = new THREE.DirectionalLight(0xfff4e0, 3.0);
    this.sunLight.castShadow = true;
    this.sunLight.shadow.mapSize.set(2048, 2048);
    const shadowHalf = 86;
    this.sunLight.shadow.camera.left = -shadowHalf;
    this.sunLight.shadow.camera.right = shadowHalf;
    this.sunLight.shadow.camera.top = shadowHalf;
    this.sunLight.shadow.camera.bottom = -shadowHalf;
    this.sunLight.shadow.camera.near = 10;
    this.sunLight.shadow.camera.far = 360;
    this.sunLight.shadow.bias = -0.00045;
    this.sunLight.shadow.normalBias = 0.03;
    this.scene.add(this.sunLight);
    this.scene.add(this.sunLight.target);

    this.hemiLight = new THREE.HemisphereLight(0x8ec5ff, 0x3b4836, 0.95);
    this.scene.add(this.hemiLight);

    // Warm overhead apparatus bay work light inside Station 9 Bay 1
    this.bayLight = new THREE.PointLight(0xfff0d4, 14, 24, 1.5);
    this.bayLight.position.set(-10.5, this.st9Z0 + 4.3, -4.55);
    this.scene.add(this.bayLight);

    this.sunDir = new THREE.Vector3(0.4, 0.8, 0.3).normalize();
    this.scene.fog = new THREE.FogExp2(0xb9cfe3, 0.00052);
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

    // Generate crisp HDR-like environment cube map for chrome, stainless steel, clearcoat & glass reflections
    if (this.envRenderTarget) this.envRenderTarget.dispose();
    if (this.isNight) {
      // Dark twilight sky dome for believable night reflections
      this.skyForEnv.material.uniforms.rayleigh.value = 0.06;
      this.skyForEnv.material.uniforms.turbidity.value = 2.0;
      this.skyForEnv.material.uniforms.sunPosition.value.set(0.2, -0.15, -0.95);
      this.sky.material.uniforms.rayleigh.value = 0.05;
      this.sky.material.uniforms.turbidity.value = 1.8;
      this.sky.material.uniforms.sunPosition.value.set(0.2, -0.18, -0.95);
    }
    this.envRenderTarget = this.pmrem.fromScene(this.skyScene, 0.03);
    this.scene.environment = this.envRenderTarget.texture;
    this.scene.environmentIntensity = this.isNight ? 0.30 : 0.62;

    this.sunLight.color.setHex(p.sunColor);
    this.sunLight.intensity = p.sunIntensity;
    this.hemiLight.color.setHex(p.hemiSky);
    this.hemiLight.groundColor.setHex(p.hemiGround);
    this.hemiLight.intensity = p.hemiIntensity;
    this.scene.fog.color.setHex(p.fogColor);
    this.scene.fog.density = p.fogDensity;
    this.renderer.toneMappingExposure = p.exposure;
    this.bayLight.intensity = this.isNight ? 32 : 12;

    // Update facade night emissive windows
    for (const mat of this.facadeMaterials) {
      mat.emissiveIntensity = p.emissiveScale;
    }

    // Wet Portland asphalt sheen in rain/overcast
    if (this.asphaltMaterial) {
      this.asphaltMaterial.roughness = lerp(0.84, 0.18, p.wetness);
      this.asphaltMaterial.metalness = lerp(0.03, 0.24, p.wetness);
      this.asphaltMaterial.color.setHex(this.isRain ? 0x56606d : 0x8a929e);
    }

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
    // Snap shadow camera center to shadow texel increments to prevent edge shimmer
    const texelWorld = (86 * 2) / 2048;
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

  // ---- Procedural High-Res PBR Canvas2D Textures (cached once < 50 ms) ----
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

    // Subtle concrete sidewalks/curb edges on outer 10%
    ctx.fillStyle = "#6c7076";
    ctx.fillRect(0, 0, 26, h);
    ctx.fillRect(w - 26, 0, 26, h);
    ctx.fillStyle = "#484d55";
    ctx.fillRect(26, 0, 6, h);
    ctx.fillRect(w - 32, 0, 6, h);

    // Tire wear tracks
    const grad = ctx.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0.18, "rgba(18,20,24,0)");
    grad.addColorStop(0.28, "rgba(18,20,24,0.28)");
    grad.addColorStop(0.38, "rgba(18,20,24,0)");
    grad.addColorStop(0.62, "rgba(18,20,24,0)");
    grad.addColorStop(0.72, "rgba(18,20,24,0.28)");
    grad.addColorStop(0.82, "rgba(18,20,24,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    // Mineral aggregate speckles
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

    // Crisp Portland double-yellow centerline
    ctx.fillStyle = "#e6b422";
    ctx.fillRect(w * 0.5 - 7, 0, 4.5, h);
    ctx.fillRect(w * 0.5 + 2.5, 0, 4.5, h);

    // White dashed outer bike/lane markers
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

    // Wall texture pattern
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

    // Cornice & ground plinth band
    ctx.fillStyle = trimHex;
    ctx.fillRect(0, 0, w, 18);
    ctx.fillRect(0, h - 28, w, 28);

    // Architectural windows grid (4 columns x 4 floors) with warm emissive night lighting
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

        // Window frame & sill
        ctx.fillStyle = frameHex;
        ctx.fillRect(wx - 4, wy - 4, winW + 8, winH + 8);
        ctx.fillStyle = "rgba(255,255,255,0.22)";
        ctx.fillRect(wx - 5, wy + winH + 2, winW + 10, 5);

        // Recessed glass pane with sky-to-interior gradient
        const g = ctx.createLinearGradient(wx, wy, wx, wy + winH);
        g.addColorStop(0, "#1c2838");
        g.addColorStop(0.55, "#2b3e54");
        g.addColorStop(1, "#121a24");
        ctx.fillStyle = g;
        ctx.fillRect(wx, wy, winW, winH);

        // Subtle mullion crossbars
        ctx.fillStyle = frameHex;
        ctx.fillRect(wx + winW * 0.5 - 1.2, wy, 2.4, winH);
        ctx.fillRect(wx, wy + winH * 0.5 - 1.2, winW, 2.4);

        bctx.fillStyle = "#353535";
        bctx.fillRect(wx, wy, winW, winH);

        // Randomly lit cozy interior rooms at dusk/night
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
      emissiveIntensity: 0.08,
      roughness,
      metalness: style === "modern" ? 0.28 : 0.06,
    });
  }

  // ---- USGS 3DEP DEM Terrain Mesh ----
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

      // Subtle regional color variation: Mt Tabor East slopes lush conifer green, urban corridors warm slate-olive, Station 9 pad clean concrete
      if (this._onPad(x, z)) {
        c.setRGB(0.62, 0.63, 0.64);
      } else if (x > 350 && y > 68) {
        // Mt Tabor volcanic park green
        c.setRGB(0.42, 0.56, 0.36);
      } else if (Math.abs(x - this.chavezX) < 35 || Math.abs(z + 156) < 28 || Math.abs(z + 650) < 28 || Math.abs(z - 648) < 28) {
        // Urban corridor tint
        c.setRGB(0.50, 0.53, 0.48);
      } else {
        // Portland residential lawns & tree canopy ground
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
    this.worldGroup.add(terrain);
  }

  // ---- Continuous Terrain-Hugging Road Ribbons (1 Draw Call!) ----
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
      // Densify long segments so ribbons hug the 3DEP DEM hills smoothly without cutting through terrain
      const dense = [];
      const pts = road.pts;
      for (let i = 0; i < pts.length - 1; i++) {
        const ax = Number(pts[i][0]);
        const az = Number(pts[i][1]);
        const bx = Number(pts[i + 1][0]);
        const bz = Number(pts[i + 1][1]);
        // Clip far outside our 1300m playable radius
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
        // Right perpendicular
        const rx = -tz;
        const rz = tx;

        if (i > 0) accumLen += Math.hypot(x - dense[i - 1][0], z - dense[i - 1][1]);

        const lx = x - rx * halfW;
        const lz = z - rz * halfW;
        const rrx = x + rx * halfW;
        const rrz = z + rz * halfW;

        // Ensure dark asphalt road ribbons sit cleanly above coarse DEM terrain triangles everywhere!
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
        // Right-handed +Y upward normal winding: (b - a) x (c - a) = +Y!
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
    this.worldGroup.add(roadMesh);
  }

  // ---- Batched 6-Style Portland Buildings + Pitched Roofs (7 Draw Calls Total!) ----
  _buildBuildings() {
    let raw = Array.isArray(this.data.buildings) ? this.data.buildings : [];

    // If runtime JSON has no buildings array yet, synthesize a tasteful Portland FMA 09 neighborhood grid so the world is never empty
    if (raw.length === 0) {
      raw = this._generateFallbackBuildings();
    }

    const buckets = [[], [], [], [], [], []];
    const roofs = [];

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

      // Keep hero footprints clear for Station 9 GLB and Hawthorne Fred Meyer GLB
      if (cx > -30 && cx < 26 && cz > -24 && cz < 24) continue;
      if (cx > -168 && cx < -46 && cz > -326 && cz < -160) continue;
      // Keep Chavez road centerline clear
      if (Math.abs(cx - (this.chavezX + 0.015 * cz)) < 11) continue;

      const entry = { cx, cz, w, d, h, yaw, baseY, styleId };
      buckets[styleId].push(entry);

      // Pitched hipped roofs on residential Craftsman/bungalow styles (styles 1, 2, 4) when footprint is residential scale
      if ((styleId === 1 || styleId === 2 || styleId === 4) && w < 22 && d < 22 && h < 12) {
        roofs.push(entry);
      }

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

    const boxGeo = new THREE.BoxGeometry(1, 1, 1);
    const dummy = new THREE.Object3D();
    const tint = new THREE.Color();

    for (let s = 0; s < 6; s++) {
      const list = buckets[s];
      if (!list.length) continue;
      const inst = new THREE.InstancedMesh(boxGeo, this.facadeMaterials[s], list.length);
      inst.castShadow = true;
      inst.receiveShadow = true;
      inst.name = `Portland_Buildings_Style_${s}`;

      for (let i = 0; i < list.length; i++) {
        const b = list[i];
        dummy.position.set(b.cx, b.baseY + b.h * 0.5 - 0.35, b.cz);
        dummy.rotation.set(0, b.yaw, 0);
        dummy.scale.set(b.w, b.h + 0.7, b.d);
        dummy.updateMatrix();
        inst.setMatrixAt(i, dummy.matrix);
        // Subtle per-building architectural variation
        const v = 0.88 + ((i * 37) % 25) * 0.008;
        tint.setRGB(v, v * (0.98 + ((i * 13) % 5) * 0.008), v * 0.97);
        inst.setColorAt(i, tint);
      }
      inst.instanceMatrix.needsUpdate = true;
      if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
      this.worldGroup.add(inst);
    }

    // Batched pitched residential roofs (4-sided pyramid rotated 45 deg -> crisp hipped Portland roof!)
    if (roofs.length > 0) {
      const roofGeo = new THREE.ConeGeometry(Math.SQRT1_2, 1, 4);
      roofGeo.rotateY(Math.PI / 4);
      const roofMat = new THREE.MeshStandardMaterial({
        color: 0x3b4048,
        roughness: 0.88,
        metalness: 0.05,
      });
      const roofInst = new THREE.InstancedMesh(roofGeo, roofMat, roofs.length);
      roofInst.castShadow = true;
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
      this.worldGroup.add(roofInst);
    }
  }

  _generateFallbackBuildings() {
    const out = [];
    const rand = seededRand(1706);
    // Hawthorne commercial strip + Chavez residential blocks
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

  // ---- Multi-Tier PNW Douglas Firs & Broadleaf Street Trees (2 Draw Calls!) ----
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

    const dummy = new THREE.Object3D();
    const col = new THREE.Color();

    // 1. Multi-tier PNW Douglas Fir geometry (trunk + 3 layered cones merged into 1 vertex-colored geometry -> 1 draw call!)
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
      firInst.name = "Portland_Douglas_Firs";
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
      this.worldGroup.add(firInst);
    }

    // 2. Broadleaf PNW Maples / Oaks (trunk + 3 organic canopy lobes merged -> 1 draw call!)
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
      oakInst.name = "Portland_Broadleaf_Trees";
      for (let i = 0; i < broadleaf.length; i++) {
        const t = broadleaf[i];
        dummy.position.set(t.x, t.y - 0.15, t.z);
        dummy.rotation.set(0, (i * 2.399) % (Math.PI * 2), 0);
        const rScale = t.h * 0.78;
        dummy.scale.set(rScale, t.h, rScale);
        dummy.updateMatrix();
        oakInst.setMatrixAt(i, dummy.matrix);
        // Hint of warm PNW golden foliage variation
        const autumn = i % 9 === 0;
        const shade = 0.86 + ((i * 17) % 8) * 0.03;
        col.setRGB(autumn ? shade * 1.25 : shade, autumn ? shade * 0.92 : shade * 1.04, shade * 0.85);
        oakInst.setColorAt(i, col);
      }
      oakInst.instanceMatrix.needsUpdate = true;
      if (oakInst.instanceColor) oakInst.instanceColor.needsUpdate = true;
      this.worldGroup.add(oakInst);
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
        // Ensure compatible attributes before merge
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
    inst.castShadow = true;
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

    // Soft additive halo sprite texture for night atmosphere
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

  // ---- Hero GLB Mounting (auto-checks absolute vs local DEM elevation!) ----
  mountStation9Hero(gltfScene) {
    if (!gltfScene) return;
    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    // station9_hero.glb bakes world Y (~48.6m) into its transforms; only offset if local-space (< 35m)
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
        if (o.material) {
          o.material.envMapIntensity = 1.05;
        }
      }
    });
    this.station9Root = gltfScene;
    this.worldGroup.add(gltfScene);
  }

  mountBay1Door(gltfScene) {
    if (!gltfScene) return;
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
    if (!gltfScene) return;
    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    if (box.max.y < 35) {
      const p = this.heroPlacements.fred_meyer;
      gltfScene.position.set(p.x, p.y, p.z);
      gltfScene.rotation.y = THREE.MathUtils.degToRad(p.yaw_deg);
    } else {
      gltfScene.position.set(0, 0, 0);
    }
    gltfScene.traverse((o) => {
      if (o.isMesh) {
        o.castShadow = true;
        o.receiveShadow = true;
        if (o.material) o.material.envMapIntensity = 0.95;
      }
    });
    this.fredMeyerRoot = gltfScene;
    this.worldGroup.add(gltfScene);
  }

  toggleBayDoor() {
    this.bay1Open = !this.bay1Open;
    return this.bay1Open;
  }

  // ---- Portland Rain Streak Curtain ----
  _buildRainParticles() {
    const count = 1600;
    const positions = new Float32Array(count * 3);
    const rand = seededRand(888);
    for (let i = 0; i < count; i++) {
      positions[i * 3] = (rand() - 0.5) * 70;
      positions[i * 3 + 1] = rand() * 34;
      positions[i * 3 + 2] = (rand() - 0.5) * 70;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({
      color: 0xbcd4f5,
      size: 0.24,
      transparent: true,
      opacity: 0.52,
      depthWrite: false,
    });
    this.rainSystem = new THREE.Points(geo, mat);
    this.rainSystem.frustumCulled = false;
    this.rainSystem.visible = false;
    this.scene.add(this.rainSystem);
  }

  update(dt, focusPos) {
    // Animate Bay 1 overhead door smoothly
    if (this.bay1DoorPivot) {
      const target = this.bay1Open ? 1.0 : 0.0;
      this.bay1OpenT += (target - this.bay1OpenT) * Math.min(1, dt * 3.5);
      this.bay1DoorPivot.position.y = this.bay1BaseY + this.bay1OpenT * 4.05;
    }

    // Update shadow frustum around active player/rig
    this.updateShadowFocus(focusPos);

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
          // Inside box: push out along shallowest axis
          const penX = b.hx - Math.abs(lx) + radius;
          const penZ = b.hz - Math.abs(lz) + radius;
          if (penX < penZ) pushX = lx >= 0 ? penX : -penX;
          else pushZ = lz >= 0 ? penZ : -penZ;
        }
        // Rotate push back to world space (inverse of -yaw is +yaw)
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
