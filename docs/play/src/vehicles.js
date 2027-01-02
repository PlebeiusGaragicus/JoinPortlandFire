import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { ARTERIAL_CORRIDORS } from "./world.js";

const DRACO_DECODER_URL = "https://www.gstatic.com/draco/versioned/decoders/1.5.7/";

const AIRBAG_NAMES = new Set(["Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]);
const WHEEL_NAMES = ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"];

const PAINTED_PART = /chassis|body|door|hood|trunk|bumper|fender|roof/i;
const PAINTED_MATERIAL = /paint|body|exterior/i;
const UNPAINTED_MATERIAL = /glass|window|chrome|tire|rubber|black|interior|light|trim/i;

const PAINT_HEX = {
  forest_green: 0x244736,
  slate_blue: 0x3b5978,
  ruby_red: 0x8f1d2c,
  pearl_white: 0xe9edf2,
  sandstone_bronze: 0x7d6b58,
  sage_green: 0x6c826e,
  burnt_copper: 0x9c4a26,
  royal_blue: 0x1e4b8f,
  crimson: 0x9e1c28,
  metallic_silver: 0xaeb6c2,
  obsidian_black: 0x1a1d22,
  midnight_navy: 0x1b2b48,
  charcoal_graphite: 0x353b45,
  tesla_pearl_white: 0xf0f3f7,
  tesla_stealth_grey: 0x3f4652,
  tesla_deep_blue: 0x1a386b,
  tesla_ultra_red: 0xa61522,
  tesla_solid_black: 0x17191e,
  tesla_quicksilver: 0x9ba4b2,
};

export const FLEET_SPECS = {
  v15_trimet_walkin_bus: { label: "TriMet Line 14 Walk-In Bus", group: "civic", w: 2.59, h: 3.15, len: 12.2, massKg: 12500, rigidity: 1.60, speed: 9.0, nativePaint: true, isBus: true },
  v15_ppb_interceptor: { label: "PPB Ford Interceptor", group: "civic", w: 2.15, h: 1.82, len: 5.05, massKg: 2350, rigidity: 1.30, speed: 12.2, nativePaint: true, strobe: true },
  v15_ppb_sert_bearcat: { label: "PPB SERT BearCat G3", group: "civic", w: 2.42, h: 2.55, len: 6.40, massKg: 7900, rigidity: 2.10, speed: 10.2, nativePaint: true, strobe: true },
  v15_mcso_sheriff_suv: { label: "MCSO Sheriff SUV", group: "civic", w: 2.08, h: 1.88, len: 5.05, massKg: 2350, rigidity: 1.30, speed: 11.8, nativePaint: true, strobe: true },
  v15_federal_tactical_suv: { label: "Federal Tactical SUV", group: "civic", w: 2.06, h: 1.88, len: 5.73, massKg: 2750, rigidity: 1.40, speed: 11.8, nativePaint: true, strobe: true },
  v15_pge_bucket_truck: { label: "PGE Utility Bucket Truck", group: "civic", w: 2.48, h: 3.25, len: 7.40, massKg: 8800, rigidity: 1.65, speed: 9.4, nativePaint: true },
  v15_pbot_maintenance_truck: { label: "PBOT Maintenance Truck", group: "civic", w: 2.45, h: 2.95, len: 6.50, massKg: 7800, rigidity: 1.60, speed: 9.6, nativePaint: true },
  v15_trimet_supervisor_suv: { label: "TriMet Supervisor SUV", group: "civic", w: 2.02, h: 1.82, len: 4.85, massKg: 2100, rigidity: 1.15, speed: 11.4, nativePaint: true },
  v15_portland_garbage_truck: { label: "Portland Automated Refuse", group: "civic", w: 2.55, h: 3.35, len: 8.90, massKg: 14200, rigidity: 1.80, speed: 8.6, nativePaint: true },

  v15_car_tesla_cybertruck: { label: "Tesla Cybertruck (30X Stainless)", group: "civilian", w: 2.03, h: 1.79, len: 5.68, massKg: 3104, rigidity: 1.75, speed: 12.4, nativePaint: true, stainless: true },
  v15_car_tesla_modely: { label: "Tesla Model Y", group: "civilian", w: 1.92, h: 1.62, len: 4.75, massKg: 2003, rigidity: 1.35, speed: 12.2, paints: ["tesla_ultra_red", "tesla_pearl_white", "tesla_deep_blue", "tesla_quicksilver", "tesla_stealth_grey", "tesla_solid_black"] },
  v15_car_tesla_cybercab: { label: "Tesla Cybercab (Champagne Gold)", group: "civilian", w: 1.88, h: 1.44, len: 4.45, massKg: 1750, rigidity: 1.25, speed: 11.4, nativePaint: true, champagne: true },
  v15_car_subaru_outback: { label: "Subaru Outback", group: "civilian", w: 1.88, h: 1.72, len: 4.86, massKg: 1850, rigidity: 1.05, speed: 11.4, paints: ["forest_green", "slate_blue", "pearl_white", "sage_green", "ruby_red", "sandstone_bronze"] },
  v15_car_toyota_prius: { label: "Toyota Prius", group: "civilian", w: 1.80, h: 1.45, len: 4.60, massKg: 1550, rigidity: 0.95, speed: 11.5, paints: ["royal_blue", "pearl_white", "metallic_silver", "crimson", "obsidian_black"] },
  v15_car_honda_crv: { label: "Honda CR-V", group: "civilian", w: 1.90, h: 1.75, len: 4.69, massKg: 1720, rigidity: 1.00, speed: 11.3, paints: ["ruby_red", "midnight_navy", "pearl_white", "charcoal_graphite", "forest_green"] },
  v15_car_rivian_r1s: { label: "Rivian R1S", group: "civilian", w: 2.04, h: 1.92, len: 5.10, massKg: 2950, rigidity: 1.45, speed: 11.8, paints: ["forest_green", "burnt_copper", "pearl_white", "royal_blue", "charcoal_graphite"] },
  v15_car_ford_f150: { label: "Ford F-150", group: "civilian", w: 2.08, h: 1.98, len: 5.89, massKg: 2450, rigidity: 1.35, speed: 11.5, paints: ["midnight_navy", "crimson", "pearl_white", "obsidian_black", "metallic_silver"] },
  v15_car_sprinter_van: { label: "Mercedes Sprinter Van", group: "civilian", w: 2.16, h: 2.68, len: 5.93, massKg: 2650, rigidity: 1.25, speed: 10.4, paints: ["pearl_white", "metallic_silver", "charcoal_graphite", "midnight_navy"] },
};

// Engine 9's body for every collision: half width, half length, and the circles that stand in for it against walls and cars
const RIG_HALF_W = 1.29;
const RIG_HALF_L = 4.7;
const RIG_CIRCLES = [3.4, 1.13, -1.13, -3.4];
const RIG_CIRCLE_R = 1.3;
const RIG_MASS_KG = 18500;
const RIG_VALUE_USD = 850000;
const RIG_REPAIR_USD = 3200;   // per hull point

// Hull percentages at which something else on the rig gives up
const HULL_STEAM = 65;
const HULL_TIRE_1 = 55;
const HULL_LIGHTS = 45;
const HULL_TIRE_2 = 30;
const HULL_RELIEF = 15;
const HULL_STALL = 10;

/* Roadside props. r: radius, shear: speed (m/s) from which it gives way, below that it is solid. keep: share of the speed left,
   hull: [fixed, per m/s] damage to the rig, fall: topples over this height, fly: thrown clear, flat: squashed where it stands. */
const PROP_HITS = {
  power_poles: { r: 0.17, shear: 7.0, keep: 0.6, hull: [7, 1.35], cost: 18500, label: "PGE utility pole", wood: true },
  streetlights: { r: 0.13, shear: 3.5, keep: 0.84, hull: [1.5, 0.45], cost: 6800, label: "PBOT LED streetlight", fall: 8.4 },
  signal_gantries: { r: 0.16, shear: 7.5, keep: 0.62, hull: [5, 1.0], cost: 86000, label: "PBOT traffic signal mast", fall: 7.6 },
  lot_poles: { r: 0.13, shear: 4.0, keep: 0.82, hull: [1.5, 0.5], cost: 4200, label: "parking lot light pole", fall: 6.5 },
  signs_stop: { r: 0.06, shear: 0, keep: 0.985, hull: [0.4, 0.05], cost: 420, label: "stop sign", fall: 2.7 },
  signs_speed20: { r: 0.06, shear: 0, keep: 0.985, hull: [0.4, 0.05], cost: 380, label: "speed limit sign", fall: 2.7 },
  signs_streetname: { r: 0.07, shear: 0, keep: 0.985, hull: [0.4, 0.05], cost: 460, label: "street name sign", fall: 3.4 },
  fences_cedar: { r: 0.25, shear: 1.0, keep: 0.95, hull: [0.4, 0.1], cost: 640, label: "cedar fence", fall: 1.8, wood: true },
  curb_bins: { r: 0.3, shear: 0, keep: 0.985, hull: [0.1, 0.03], cost: 95, label: "roll cart", fly: true },
  hedges_boxwood: { r: 0.3, shear: 0, keep: 0.97, hull: [0, 0.02], cost: 260, label: "boxwood hedge", flat: true },
  bushes: { r: 0.25, shear: 0, keep: 0.985, hull: [0, 0], cost: 0, label: "", flat: true },
  tree: { r: 0.3, shear: 5.5, keep: 0.45, hull: [6, 1.1], cost: 5200, label: "street tree" },
};

const UP = new THREE.Vector3(0, 1, 0);

const CIVIC_LINEUP_IDS = [
  "v15_ppb_interceptor",
  "v15_ppb_sert_bearcat",
  "v15_mcso_sheriff_suv",
  "v15_federal_tactical_suv",
  "v15_pge_bucket_truck",
  "v15_pbot_maintenance_truck",
  "v15_trimet_walkin_bus",
  "v15_trimet_supervisor_suv",
  "v15_portland_garbage_truck",
];

const CIVILIAN_LINEUP_IDS = [
  "v15_car_tesla_cybertruck",
  "v15_car_tesla_modely",
  "v15_car_tesla_cybercab",
  "v15_car_subaru_outback",
  "v15_car_toyota_prius",
  "v15_car_honda_crv",
  "v15_car_rivian_r1s",
  "v15_car_ford_f150",
  "v15_car_sprinter_van",
];

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
}

// Continuous in position, so vertices that share a place move together and the dented panels never tear
function dentNoise(x, y, z) {
  return 0.5 + 0.5 * Math.sin(x * 4.1 + Math.sin(y * 3.3) * 2.0 + z * 2.7) * Math.cos(y * 5.1 - x * 2.3);
}

function softSpriteTexture(stops, lumps = 0) {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d");
  const blob = (x, y, r, alpha) => {
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    for (const [at, rgb, a] of stops) g.addColorStop(at, `rgba(${rgb}, ${a * alpha})`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 128, 128);
  };
  if (!lumps) blob(64, 64, 62, 1);
  for (let i = 0; i < lumps; i++) {
    const a = i * 2.4;
    const d = 8 + ((i * 37) % 22);
    blob(64 + Math.cos(a) * d, 64 + Math.sin(a) * d, 26 + ((i * 13) % 14), 0.5);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export class AssetLoader {
  constructor(vault = null) {
    this.vault = vault;
    this.draco = new DRACOLoader();
    this.draco.setDecoderPath(DRACO_DECODER_URL);
    const forcePhone = /[?&]phone=1\b/.test(location.search || "");
    const isTouch = forcePhone || "ontouchstart" in window || navigator.maxTouchPoints > 0;
    const isPhone = forcePhone || (isTouch && (
      /iPhone|iPod|Android.*Mobile|Mobile/i.test(navigator.userAgent || "") ||
      Math.min(window.screen?.width || window.innerWidth, window.screen?.height || window.innerHeight) <= 500
    ));
    // Use 1 Draco worker on iPhone (prevents WebKit Jetsam RAM spikes), 2 on iPad, up to 4 on Desktop
    this.draco.setWorkerLimit(isPhone ? 1 : isTouch ? 2 : Math.min(navigator.hardwareConcurrency || 4, 4));
    this.draco.preload();
    this.gltf = new GLTFLoader();
    this.gltf.setDRACOLoader(this.draco);
    this.cache = new Map();
  }

  _parseArrayBuffer(buf, url) {
    return new Promise((resolve) => {
      this.gltf.parse(
        buf,
        "./assets/",
        (gltf) => resolve(gltf.scene),
        (err) => {
          console.warn(`[AssetLoader] Parse failed for ${url}:`, err?.message || err);
          resolve(null);
        }
      );
    });
  }

  async loadGLB(url, opts = {}) {
    const id = opts.id || url;
    const ver = opts.ver || "";
    const keepInMemory = Boolean(opts.keepInMemory);
    if (keepInMemory && this.cache.has(id)) return this.cache.get(id);

    const run = (async () => {
      try {
        if (this.vault) {
          const { buffer } = await this.vault.fetchAndStoreBuffer(id, url, ver);
          return await this._parseArrayBuffer(buffer, url);
        }
        return await new Promise((resolve) => {
          this.gltf.load(
            url,
            (gltf) => resolve(gltf.scene),
            undefined,
            (err) => {
              console.warn(`[AssetLoader] Failed to load ${url}:`, err?.message || err);
              resolve(null);
            }
          );
        });
      } catch (err) {
        console.warn(`[AssetLoader] Failed to load ${url}:`, err?.message || err);
        return null;
      }
    })();

    if (keepInMemory) this.cache.set(id, run);
    return run;
  }
}

export class VehicleSystem {
  constructor(scene, world, audio) {
    this.scene = scene;
    this.world = world;
    this.audio = audio;

    this.templates = new Map(); // id -> normalized THREE.Group template
    this.fleetLoadedCount = 0;
    this.fleetTotalCount = Object.keys(FLEET_SPECS).length;

    // Playable Pierce Engine 9 state
    this.engine9 = {
      root: new THREE.Group(),
      bodyPivot: new THREE.Group(),
      model: null,
      cockpitGroup: new THREE.Group(),
      cockpitModel: null,
      steeringWheelPivot: null,
      glbSteeringWheelNode: null,
      cabDomeLight: null,
      mdtCanvas: null,
      mdtCtx: null,
      mdtTex: null,
      inCockpitView: false,
      pos: new THREE.Vector3(-22.2, this.world.st9Z0 + 0.08, -4.55),
      yaw: Math.PI * 0.5, // nose -Z rotated +90 deg -> points West (-X) onto Chavez Blvd!
      speed: 0,
      steer: 0,
      pitch: 0,
      roll: 0,
      slopePitch: 0,
      slopeRoll: 0,
      strobesOn: true,
      sirenOn: false,
      strobeLeftMat: null,
      strobeRightMat: null,
      wigWagL: null,
      wigWagR: null,
      strobeLightL: null,
      strobeLightR: null,
      wheels: [],
      damage: 0,               // hull = 100 - damage
      fireHeat: 0,
      tires: { front: 0, rear: 0 }, // side of a blown tire: -1 left, 1 right, 0 intact
      tirePitch: 0,
      tireRoll: 0,
      tireDrop: 0,
      crumple: 0,              // metres the nose is pushed in
      crumpleSide: 0,
      deadLight: 0,            // side of the headlight that broke
      stalled: false,
      impactCooldown: 0,
      steamTimer: 0,
      rimTimer: 0,
    };
    this.cameraShake = 0;
    this.onIncident = null;    // ({ type, description, severity, cost }) => Service Record
    this.fxGroup = new THREE.Group();
    this.fxGroup.name = "Portland_Crash_Destruction_FX";
    this.scene.add(this.fxGroup);
    this.sparks = [];
    this.debris = [];
    this.smokePuffs = [];
    this.crashFires = [];
    this.hydrantGeysers = [];
    this.shearedHydrants = new Set();
    this.fallers = [];       // poles, signs, trees and fences on their way down
    this.tumblers = [];      // roll carts in the air
    this.arcs = [];          // live 12.4 kV wire ends on the ground
    this.looseCars = [];     // parked cars that were hit and now obey crash physics
    this.busCasualties = [];
    this._near = [];
    this._fxGeos = {
      spark: new THREE.BoxGeometry(0.11, 0.11, 0.36),
      panel: new THREE.BoxGeometry(0.95, 0.08, 0.65),
      airbag: new THREE.SphereGeometry(0.32, 8, 6),
      puddle: new THREE.CircleGeometry(1.35, 14),
      geyserJet: new THREE.CylinderGeometry(0.14, 0.34, 11.5, 10, 1, true),
      geyserMist: new THREE.DodecahedronGeometry(0.95, 1),
      splinter: new THREE.ConeGeometry(0.035, 0.5, 4),
      stump: new THREE.CylinderGeometry(0.15, 0.17, 0.5, 9).translate(0, 0.22, 0),
      spike: new THREE.ConeGeometry(0.05, 0.42, 4).translate(0, 0.16, 0),
    };
    this._fxMats = {
      // Colours above 1 are what the bloom pass picks up
      spark: new THREE.MeshBasicMaterial({ color: new THREE.Color(4.2, 2.3, 0.5) }),
      arcSpark: new THREE.MeshBasicMaterial({ color: new THREE.Color(2.6, 4.2, 7.5) }),
      arcLine: new THREE.LineBasicMaterial({ color: new THREE.Color(4, 6.5, 11) }),
      wood: new THREE.MeshStandardMaterial({ color: 0x9a7648, roughness: 0.95 }),
      bark: new THREE.MeshStandardMaterial({ color: 0x4a3524, roughness: 0.95 }),
      wire: new THREE.LineBasicMaterial({ color: 0x15181c }),
      steam: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, transparent: true, opacity: 0.55, depthWrite: false, roughness: 1.0 }),
      airbag: new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.9 }),
      oil: new THREE.MeshStandardMaterial({ color: 0x0a0d12, roughness: 0.12, metalness: 0.4, transparent: true, opacity: 0.82 }),
      blood: new THREE.MeshStandardMaterial({ color: 0x7f1116, roughness: 0.25, transparent: true, opacity: 0.85 }),
      water: new THREE.MeshStandardMaterial({ color: 0xbae6fd, emissive: 0x38bdf8, emissiveIntensity: 0.35, transparent: true, opacity: 0.72, depthWrite: false, side: THREE.DoubleSide }),
    };
    this._puffTex = softSpriteTexture([[0, "255, 255, 255", 0.9], [0.5, "255, 255, 255", 0.34], [1, "255, 255, 255", 0]], 9);
    this._flameTex = softSpriteTexture([[0, "255, 236, 170", 1], [0.3, "255, 150, 40", 0.8], [0.7, "225, 55, 8", 0.28], [1, "120, 10, 0", 0]]);
    this._arcTex = softSpriteTexture([[0, "255, 255, 255", 1], [0.12, "190, 220, 255", 0.9], [0.4, "90, 150, 255", 0.25], [1, "40, 90, 255", 0]]);
    // One light for arcs and engine fires, there from the start: adding a light later would recompile every shader in the city
    this.fxLight = new THREE.PointLight(0x9cc4ff, 0, 46, 1.6);
    this.fxGroup.add(this.fxLight);
    this.arcFlash = 0;
    this.arcPos = new THREE.Vector3();

    this.engine9.root.name = "Playable_Pierce_Engine_9";
    this.engine9.cockpitGroup.name = "Engine9_Cockpit_AAA_Container";
    this.engine9.cockpitGroup.visible = false;
    this.engine9.root.add(this.engine9.bodyPivot);
    this.engine9.bodyPivot.add(this.engine9.cockpitGroup);
    this.scene.add(this.engine9.root);

    const sp = this.world.heroPlacements.engine9_spawn;
    this.engine9.pos.set(sp.x, this.world.sampleDriveHeight(sp.x, sp.z), sp.z);
    // Station 9 Bay 1 opens West (-X) toward Chavez Blvd; normalize +/-90 deg spawn yaw so Engine 9 faces West cleanly
    this.engine9.yaw = Math.abs(Math.abs(sp.yaw_deg) - 90) < 5 && sp.x > -30 ? Math.PI * 0.5 : THREE.MathUtils.degToRad(sp.yaw_deg);
    this.engine9.root.position.copy(this.engine9.pos);
    this.engine9.root.rotation.y = this.engine9.yaw;

    this._tmpNormal = new THREE.Vector3();
    this._tmpFwd = new THREE.Vector3();
    this._tmpRight = new THREE.Vector3();
    this._tmpHit = new THREE.Vector3();
    this._tmpPush = new THREE.Vector3();

    this._buildEngine9EmergencyLights();
    this._buildEngine9DamageParts();
    this._mountEngine9Fallback();
    this._buildCockpitWheelAndMDT();

    // Traffic lanes & active moving Portland vehicles
    this.trafficGroup = new THREE.Group();
    this.trafficGroup.name = "Portland_Live_Traffic";
    this.scene.add(this.trafficGroup);

    this.showcaseGroup = new THREE.Group();
    this.showcaseGroup.name = "Portland_Fleet_Showcases";
    this.scene.add(this.showcaseGroup);

    this.lanes = this._buildDirectionalLanes();
    this.trafficAgents = [];
    this.showcaseSlots = new Map();
    this._spawnInitialTrafficSlots();
    this._initShowcaseSlots();
  }

  // ---- Playable Pierce Engine 9 Setup & Emergency Lightbar ----
  _buildEngine9EmergencyLights() {
    const bp = this.engine9.bodyPivot;

    const redMat = new THREE.MeshStandardMaterial({
      color: 0xff2222,
      emissive: 0xff1111,
      emissiveIntensity: 3.5,
      roughness: 0.2,
    });
    const whiteMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      emissive: 0xdbeafe,
      emissiveIntensity: 3.5,
      roughness: 0.2,
    });
    this.engine9.strobeLeftMat = redMat;
    this.engine9.strobeRightMat = whiteMat;

    // Roof LED lightbar pods (nose = -Z, cab roof at y ~ 2.95, z ~ -3.2)
    const podGeo = new THREE.BoxGeometry(0.95, 0.16, 0.30);
    const leftPod = new THREE.Mesh(podGeo, redMat);
    leftPod.position.set(-0.56, 3.04, -3.15);
    const rightPod = new THREE.Mesh(podGeo, whiteMat);
    rightPod.position.set(0.56, 3.04, -3.15);
    bp.add(leftPod, rightPod);

    // Wig-wag front LED headlights
    const hlGeo = new THREE.BoxGeometry(0.32, 0.18, 0.08);
    const hlMatL = new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xfff8e0, emissiveIntensity: 2.8 });
    const hlMatR = new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xfff8e0, emissiveIntensity: 2.8 });
    const hlL = new THREE.Mesh(hlGeo, hlMatL);
    hlL.position.set(-0.88, 1.05, -4.68);
    const hlR = new THREE.Mesh(hlGeo, hlMatR);
    hlR.position.set(0.88, 1.05, -4.68);
    bp.add(hlL, hlR);
    this.engine9.headlights = [hlL, hlR];
    this.engine9.wigWagL = hlMatL;
    this.engine9.wigWagR = hlMatR;

    // Dynamic red & white/blue strobe point lights illuminating Station 9 apron & wet asphalt
    this.engine9.strobeLightL = new THREE.PointLight(0xff1e27, 18, 28, 1.8);
    this.engine9.strobeLightL.position.set(-0.9, 3.35, -3.15);
    this.engine9.strobeLightR = new THREE.PointLight(0x93c5fd, 14, 24, 1.8);
    this.engine9.strobeLightR.position.set(0.9, 3.35, -3.15);
    bp.add(this.engine9.strobeLightL, this.engine9.strobeLightR);
  }

  // ---- What a wrecked Engine 9 shows: cracked windshield, engine-bay fire, contact shadow ----
  _buildEngine9DamageParts() {
    const e9 = this.engine9;
    const c = document.createElement("canvas");
    c.width = 1024;
    c.height = 420;
    const ctx = c.getContext("2d");
    let seed = 91;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    ctx.lineCap = "round";
    for (const [ox, oy, reach] of [[300, 210, 420], [745, 150, 330]]) {
      const rays = [];
      for (let i = 0; i < 19; i++) {
        let a = (i / 19) * Math.PI * 2 + rnd() * 0.2;
        const pts = [[ox, oy]];
        const len = reach * (0.35 + rnd() * 0.65);
        for (let d = 0; d < len; d += 22 + rnd() * 20) {
          a += (rnd() - 0.5) * 0.24;
          const [px, py] = pts[pts.length - 1];
          pts.push([px + Math.cos(a) * 28, py + Math.sin(a) * 28]);
        }
        rays.push(pts);
        ctx.strokeStyle = `rgba(236, 244, 250, ${0.5 + rnd() * 0.45})`;
        ctx.lineWidth = 0.8 + rnd() * 1.7;
        ctx.beginPath();
        pts.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.stroke();
      }
      // Rings between neighbouring rays make the spider web
      ctx.lineWidth = 0.9;
      for (let ring = 1; ring < 8; ring++) {
        for (let i = 0; i < rays.length; i++) {
          const p0 = rays[i][ring];
          const p1 = rays[(i + 1) % rays.length][ring];
          if (!p0 || !p1 || rnd() < 0.25) continue;
          ctx.strokeStyle = `rgba(226, 238, 248, ${0.65 - ring * 0.06})`;
          ctx.beginPath();
          ctx.moveTo(p0[0], p0[1]);
          ctx.lineTo(p1[0], p1[1]);
          ctx.stroke();
        }
      }
      const g = ctx.createRadialGradient(ox, oy, 2, ox, oy, 62);
      g.addColorStop(0, "rgba(214, 224, 232, 0.5)");
      g.addColorStop(1, "rgba(246, 250, 253, 0)");
      ctx.fillStyle = g;
      ctx.fillRect(ox - 62, oy - 62, 124, 124);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 8;
    e9.crack = new THREE.Mesh(
      new THREE.PlaneGeometry(2.16, 0.86),
      new THREE.MeshStandardMaterial({ map: tex, color: 0x98a4ad, transparent: true, depthWrite: false, side: THREE.DoubleSide, roughness: 0.6, envMapIntensity: 0.4, polygonOffset: true, polygonOffsetFactor: -2 })
    );
    e9.crack.visible = false;
    e9.crack.renderOrder = 3;
    e9.windshieldZ = -4.72;
    e9.crack.position.set(0, 2.2, e9.windshieldZ);
    e9.bodyPivot.add(e9.crack);

    e9.fireGroup = this._makeFlames(16, 1.15);
    e9.fireGroup.position.set(0, 1.0, -4.5);
    e9.fireGroup.visible = false;
    e9.bodyPivot.add(e9.fireGroup);

    e9.contactShadow = new THREE.Mesh(this.world.contactShadowGeometry(2.58, 9.4), this.world.contactShadowMaterial());
    e9.root.add(e9.contactShadow);

    e9.scorch = { uDamage: { value: 0 }, uSoot: { value: 0 } };
  }

  _makeFlames(count, size) {
    const g = new THREE.Group();
    for (let i = 0; i < count; i++) {
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({
        map: this._flameTex, color: new THREE.Color(3.4, 2.0, 1.0), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      }));
      sp.userData = { x: (((i * 0.618) % 1) - 0.5) * 2.0 * size, z: (((i * 0.382) % 1) - 0.5) * 0.7 * size, phase: (i * 0.37) % 1, size };
      g.add(sp);
    }
    return g;
  }

  _animateFlames(group, time) {
    for (const sp of group.children) {
      const u = sp.userData;
      const t = (time * 1.5 + u.phase) % 1;
      sp.position.set(u.x * (1 - t * 0.6) + Math.sin(time * 9 + u.phase * 20) * 0.07, t * 1.7 * u.size, u.z * (1 - t * 0.5));
      const w = (0.85 - t * 0.55) * u.size;
      sp.scale.set(w, w * 1.7, 1);
      sp.material.opacity = Math.min(1, t * 6) * (1 - t) * 0.95;
    }
  }

  // ---- Real 3D Pierce Enforcer Rotating Steering Wheel + Illuminated BOEC MDT CAD Display ----
  _buildCockpitWheelAndMDT() {
    const cg = this.engine9.cockpitGroup;

    // Exact Pierce Enforcer steering column & leather-wrapped wheel pose from engine9_controller.gd!
    const colMount = new THREE.Group();
    colMount.position.set(-0.62, 1.615, -3.72);
    colMount.rotation.x = THREE.MathUtils.degToRad(26.0);
    cg.add(colMount);

    const colMat = new THREE.MeshStandardMaterial({ color: 0x16191f, roughness: 0.65, metalness: 0.35 });
    const leatherMat = new THREE.MeshStandardMaterial({ color: 0x181a1e, roughness: 0.42, metalness: 0.12 });
    const chromeMat = new THREE.MeshStandardMaterial({ color: 0xd9e1ec, roughness: 0.18, metalness: 0.90 });
    const hornRedMat = new THREE.MeshStandardMaterial({ color: 0x991b1b, roughness: 0.32, metalness: 0.25 });

    const column = new THREE.Mesh(new THREE.CylinderGeometry(0.048, 0.058, 0.42, 12), colMat);
    column.rotation.x = Math.PI / 2;
    column.position.set(0, 0, -0.22);
    colMount.add(column);

    const wheelPivot = new THREE.Group();
    wheelPivot.name = "Engine9_Steering_Wheel_Pivot";
    colMount.add(wheelPivot);

    const rim = new THREE.Mesh(new THREE.TorusGeometry(0.225, 0.022, 12, 32), leatherMat);
    wheelPivot.add(rim);

    // 3 brushed aluminum Pierce spokes + center PF&R crest hub
    const spokeGeo = new THREE.BoxGeometry(0.036, 0.21, 0.018);
    for (const ang of [Math.PI * 0.5, -Math.PI * 0.5, Math.PI]) {
      const sp = new THREE.Mesh(spokeGeo, chromeMat);
      sp.rotation.z = ang;
      sp.position.set(-Math.sin(ang) * 0.105, Math.cos(ang) * 0.105, -0.004);
      wheelPivot.add(sp);
    }
    const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.068, 0.072, 0.042, 16), leatherMat);
    hub.rotation.x = Math.PI / 2;
    wheelPivot.add(hub);
    const badge = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.036, 0.048, 16), hornRedMat);
    badge.rotation.x = Math.PI / 2;
    wheelPivot.add(badge);

    // Subtle top red alignment marker on the steering wheel rim
    const topMarker = new THREE.Mesh(new THREE.BoxGeometry(0.018, 0.046, 0.046), hornRedMat);
    topMarker.position.set(0, 0.225, 0);
    wheelPivot.add(topMarker);

    this.engine9.steeringWheelPivot = wheelPivot;

    // Live Toughbook BOEC MDT CAD Display angled cleanly toward the driver on center console
    const mdtCanvas = document.createElement("canvas");
    mdtCanvas.width = 512;
    mdtCanvas.height = 320;
    const mdtCtx = mdtCanvas.getContext("2d");
    const mdtTex = new THREE.CanvasTexture(mdtCanvas);
    mdtTex.colorSpace = THREE.SRGBColorSpace;
    this.engine9.mdtCanvas = mdtCanvas;
    this.engine9.mdtCtx = mdtCtx;
    this.engine9.mdtTex = mdtTex;

    const mdtGroup = new THREE.Group();
    mdtGroup.position.set(-0.02, 1.68, -3.96);
    mdtGroup.rotation.set(-0.14, 0.34, 0);
    const mdtBezel = new THREE.Mesh(
      new THREE.BoxGeometry(0.36, 0.24, 0.028),
      new THREE.MeshStandardMaterial({ color: 0x14181f, roughness: 0.45, metalness: 0.55 })
    );
    const mdtScreen = new THREE.Mesh(
      new THREE.PlaneGeometry(0.32, 0.20),
      new THREE.MeshStandardMaterial({
        map: mdtTex,
        emissive: new THREE.Color(0xffffff),
        emissiveMap: mdtTex,
        emissiveIntensity: 0.92,
        roughness: 0.15,
      })
    );
    mdtScreen.position.z = 0.016;
    mdtGroup.add(mdtBezel, mdtScreen);
    cg.add(mdtGroup);

    // Subtle interior cab dome illumination for night/rain driving
    this.engine9.cabDomeLight = new THREE.PointLight(0xffeed4, 2.2, 5.5, 1.8);
    this.engine9.cabDomeLight.position.set(-0.2, 2.38, -3.15);
    cg.add(this.engine9.cabDomeLight);

    this.updateCockpitMDT({
      street: "SE Cesar E Chavez Blvd",
      fireName: "FMA 09 Standby",
      distM: 0,
      speedMph: 0,
      strobesOn: true,
      sirenOn: false,
    });
  }

  updateCockpitMDT(info) {
    const ctx = this.engine9.mdtCtx;
    const tex = this.engine9.mdtTex;
    if (!ctx || !tex) return;

    ctx.fillStyle = "#08101c";
    ctx.fillRect(0, 0, 512, 320);

    // Top BOEC CAD header bar
    ctx.fillStyle = info.sirenOn ? "#991b1b" : "#12263f";
    ctx.fillRect(0, 0, 512, 46);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 22px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText("PF&R ENGINE 9 • BOEC CAD MDT", 16, 30);

    ctx.fillStyle = info.sirenOn ? "#fca5a5" : "#34d399";
    ctx.font = "700 18px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(info.sirenOn ? "CODE 3" : info.strobesOn ? "STROBES" : "AVAIL", 408, 30);

    // Incident box
    ctx.fillStyle = "#0f1c2e";
    ctx.fillRect(14, 60, 484, 118);
    ctx.strokeStyle = "#f59e0b";
    ctx.lineWidth = 2;
    ctx.strokeRect(14, 60, 484, 118);

    ctx.fillStyle = "#fbbf24";
    ctx.font = "700 16px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText("ACTIVE 911 INCIDENT", 26, 86);

    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 24px system-ui, -apple-system, sans-serif";
    ctx.fillText(String(info.fireName || "FMA 09 Standby").slice(0, 32), 26, 122);

    ctx.fillStyle = "#93c5fd";
    ctx.font = "600 18px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(`DIST: ${info.distM ?? 0} m   LOC: ${String(info.street || "SE Chavez").slice(0, 24)}`, 26, 158);

    // Telemetry strip
    ctx.fillStyle = "#0d1726";
    ctx.fillRect(14, 194, 234, 108);
    ctx.fillRect(264, 194, 234, 108);

    ctx.fillStyle = "#94a3b8";
    ctx.font = "700 15px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText("SPEED / PUMP", 28, 220);
    ctx.fillText("WATER TANK", 278, 220);

    ctx.fillStyle = "#38bdf8";
    ctx.font = "800 38px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText(`${Math.round(info.speedMph || 0)} MPH`, 28, 268);

    ctx.fillStyle = "#34d399";
    ctx.fillText("500 GAL", 278, 268);

    ctx.fillStyle = "#cbd5e1";
    ctx.font = "600 14px ui-monospace, SFMono-Regular, monospace";
    ctx.fillText("PIERCE ENFORCER 1500 GPM", 28, 292);
    ctx.fillText("PRESSURE: 125 PSI READY", 278, 292);

    tex.needsUpdate = true;
  }

  mountEngine9CockpitGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.world?.optimizeVehicleTextures) this.world.optimizeVehicleTextures(gltfScene, { keepNormals: true });
    if (this.engine9.cockpitModel) {
      this.engine9.cockpitGroup.remove(this.engine9.cockpitModel);
    }

    gltfScene.position.set(0, 0, 0);
    gltfScene.scale.set(1, 1, 1);

    let foundWheel = null;
    gltfScene.traverse((o) => {
      if (o.name && /steer.*wheel|steering_wheel/i.test(o.name)) {
        foundWheel = o;
      }
      if (!o.isMesh) return;
      o.castShadow = false;
      o.receiveShadow = true;

      const polishMat = (m) => {
        if (!m) return m;
        const mat = m.clone();
        const nm = (mat.name || "").toLowerCase();
        // Match Godot's engine9_cab_upgrade.gd material polish (rich matte charcoal aluminum & deep PF&R crimson)
        if (nm.includes("gauge") || nm.includes("dial")) {
          mat.emissive = new THREE.Color(0xffe0a3);
          mat.emissiveIntensity = 0.65;
          mat.roughness = 0.25;
        } else if (nm.includes("mdt") || nm.includes("screen")) {
          mat.emissive = new THREE.Color(0x38bdf8);
          mat.emissiveIntensity = 0.55;
          mat.roughness = 0.2;
        } else if (mat.color && mat.color.r > 0.45 && mat.color.g > 0.12 && mat.color.r > mat.color.g * 1.18) {
          if (nm.includes("pillar") || nm.includes("frame") || nm.includes("dash") || nm.includes("console") || mat.color.g > 0.30) {
            mat.color.setRGB(0.11, 0.12, 0.14);
            mat.metalness = 0.25;
            mat.roughness = 0.58;
          } else {
            mat.color.setRGB(0.28, 0.018, 0.018);
            mat.roughness = 0.48;
          }
        }
        mat.envMapIntensity = 0.9;
        return mat;
      };

      if (Array.isArray(o.material)) o.material = o.material.map(polishMat);
      else if (o.material) o.material = polishMat(o.material);
    });

    this.engine9.cockpitModel = gltfScene;
    this.engine9.glbSteeringWheelNode = foundWheel;
    this.engine9.cockpitGroup.add(gltfScene);
  }

  setCockpitView(inCockpit) {
    const active = Boolean(inCockpit);
    this.engine9.inCockpitView = active;
    this.engine9.cockpitGroup.visible = active;
    if (this.engine9.model) {
      // Hide opaque exterior shell in 1P driver seat so windshield & side windows are 100% crystal clear!
      this.engine9.model.visible = !active;
    }
  }

  getCabCameraPose(outPos = new THREE.Vector3(), outQuat = new THREE.Quaternion()) {
    this.engine9.root.updateMatrixWorld(true);
    // Exact driver eye position inside Pierce Enforcer cab from engine9_controller.gd: (-0.62, 2.06, -3.26)
    outPos.set(-0.62, 2.06, -3.26).applyMatrix4(this.engine9.bodyPivot.matrixWorld);
    this.engine9.bodyPivot.getWorldQuaternion(outQuat);
    return { pos: outPos, quat: outQuat };
  }

  _mountEngine9Fallback() {
    const g = new THREE.Group();
    const redMat = new THREE.MeshStandardMaterial({ color: 0xb8141f, roughness: 0.22, metalness: 0.35 });
    const chromeMat = new THREE.MeshStandardMaterial({ color: 0xdce4ee, roughness: 0.18, metalness: 0.88 });
    const darkMat = new THREE.MeshStandardMaterial({ color: 0x1e242c, roughness: 0.65 });

    const body = new THREE.Mesh(new THREE.BoxGeometry(2.52, 2.25, 9.1), redMat);
    body.position.set(0, 1.65, 0);
    body.castShadow = true;
    g.add(body);

    const stripe = new THREE.Mesh(new THREE.BoxGeometry(2.56, 0.22, 9.14), chromeMat);
    stripe.position.set(0, 1.48, 0);
    g.add(stripe);

    const glass = new THREE.Mesh(new THREE.BoxGeometry(2.36, 0.78, 0.12), darkMat);
    glass.position.set(0, 2.22, -4.55);
    g.add(glass);

    const wGeo = new THREE.CylinderGeometry(0.52, 0.52, 0.36, 14);
    wGeo.rotateZ(Math.PI / 2);
    for (const [wx, wz] of [[-1.12, -2.55], [1.12, -2.55], [-1.12, 2.45], [1.12, 2.45]]) {
      const w = new THREE.Mesh(wGeo, darkMat);
      w.position.set(wx, 0.52, wz);
      w.castShadow = true;
      g.add(w);
      this.engine9.wheels.push(w);
    }

    this.engine9.model = g;
    this.engine9.bodyPivot.add(g);
  }

  mountEngine9GLB(gltfScene) {
    if (!gltfScene) return;
    if (this.world?.optimizeVehicleTextures) this.world.optimizeVehicleTextures(gltfScene, { keepNormals: true });
    if (this.engine9.model) {
      this.engine9.bodyPivot.remove(this.engine9.model);
    }
    // Exact real US Pierce Fire Engine proportions from engine9_controller.gd: 2.58m W x 3.08m H x 9.40m L, tires at Y=0!
    gltfScene.scale.set(2.58 / 3.91, 3.08 / 4.10, 1.0);
    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    if (Math.abs(box.min.y) > 0.02) {
      gltfScene.position.y -= box.min.y;
    }

    this.engine9.wheels = [];
    gltfScene.traverse((o) => {
      if (o.isMesh) {
        o.castShadow = true;
        o.receiveShadow = true;
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        for (const m of mats) {
          if (!m) continue;
          if (m.map) m.map.anisotropy = this.world.maxAnisotropy || 8;
          m.envMapIntensity = 1.3;
        }
      }
      if (o.name && /wheel/i.test(o.name)) {
        this.engine9.wheels.push(o);
      }
    });

    this.engine9.model = gltfScene;
    this.engine9.model.visible = !this.engine9.inCockpitView;
    this._prepareEngine9Dents(gltfScene);
    this.engine9.bodyPivot.add(gltfScene);
    this._applyEngine9Crumple();
  }

  // Keeps the undamaged nose, so it can be dented step by step and come back new, and lets the paint blacken from the front
  _prepareEngine9Dents(model) {
    const e9 = this.engine9;
    e9.dents = [];
    model.updateMatrixWorld(true); // not parented yet: matrixWorld is mesh -> rig
    const v = new THREE.Vector3();
    let glassZ = 0;
    const patched = new Set();
    model.traverse((o) => {
      if (!o.isMesh) return;
      const pos = o.geometry.attributes.position;
      const nor = o.geometry.attributes.normal;
      const rig = new Float32Array(pos.count * 3);
      const nose = [];
      for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld);
        v.toArray(rig, i * 3);
        if (v.z < -2.9) nose.push(i);
        if (v.y > 1.95 && v.y < 2.5 && Math.abs(v.x) < 0.9) glassZ = Math.min(glassZ, v.z);
      }
      o.geometry.setAttribute("aRig", new THREE.BufferAttribute(rig, 3));
      e9.dents.push({
        pos, nor, rig, nose,
        normal0: nor ? Float32Array.from(nose.flatMap((i) => [nor.getX(i), nor.getY(i), nor.getZ(i)])) : null,
        toMesh: o.matrixWorld.clone().invert(),
      });
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
        if (!m || patched.has(m)) continue;
        patched.add(m);
        this._patchScorch(m);
      }
    });
    if (glassZ < -3.5) e9.windshieldZ = glassZ - 0.03;
  }

  _patchScorch(mat) {
    mat.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, this.engine9.scorch);
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nattribute vec3 aRig;\nvarying vec3 vRig;")
        .replace("#include <begin_vertex>", "#include <begin_vertex>\nvRig = aRig;");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", `#include <common>
          varying vec3 vRig;
          uniform float uDamage;
          uniform float uSoot;
          float rigHash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
          float rigNoise(vec2 p) {
            vec2 i = floor(p);
            vec2 f = fract(p);
            f = f * f * (3.0 - 2.0 * f);
            return mix(mix(rigHash(i), rigHash(i + vec2(1, 0)), f.x), mix(rigHash(i + vec2(0, 1)), rigHash(i + vec2(1, 1)), f.x), f.y);
          }`)
        .replace("#include <map_fragment>", `#include <map_fragment>
          float rigBlotch = rigNoise(vRig.xy * 2.3 + vRig.z * 1.7) * 0.6 + rigNoise(vRig.zy * 7.0 + vRig.x * 5.0) * 0.4;
          // Soot creeps back from the engine bay. Scrapes run along the sides and across the bumper
          float rigSoot = smoothstep(-1.2 - 2.2 * (1.0 - uSoot), -4.7, vRig.z) * smoothstep(0.75 - uSoot * 0.75, 1.05 - uSoot * 0.6, rigBlotch);
          float rigScrape = smoothstep(0.7, 0.86, rigNoise(vec2(vRig.y * 34.0, vRig.z * 1.3 + vRig.x * 1.1)))
            * smoothstep(1.9, 0.7, vRig.y) * smoothstep(-1.0, -4.6, vRig.z) * uDamage;
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.34, 0.33, 0.32), rigScrape * 0.75);
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.012, 0.011, 0.010), clamp(rigSoot, 0.0, 0.94));`)
        .replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.95, clamp(rigSoot + rigScrape * 0.5, 0.0, 1.0));");
    };
    mat.customProgramCacheKey = () => "station9-e9-scorch";
    mat.needsUpdate = true;
  }

  // The nose folds in, deeper on the side that took the hits. The bumper hangs bent below it.
  _applyEngine9Crumple() {
    const e9 = this.engine9;
    const depth = e9.crumple;
    const side = e9.crumpleSide;
    const v = new THREE.Vector3();
    const n = new THREE.Vector3();
    for (const d of e9.dents || []) {
      d.nose.forEach((i, k) => {
        const x = d.rig[i * 3];
        const y = d.rig[i * 3 + 1];
        const z = d.rig[i * 3 + 2];
        const w = smoothstep(-2.9, -4.6, z);
        const dent = dentNoise(x * 1.4, y * 1.3, z);
        const lean = 1 + 0.55 * side * (x / RIG_HALF_W);
        const low = smoothstep(2.3, 1.0, y); // a wall meets the bumper first, the cab roof moves least
        v.set(x, y, z);
        v.z += depth * w * lean * (0.35 + 0.4 * low + 0.45 * dent);
        v.x += depth * w * 0.22 * (dentNoise(y * 1.7, z, x) - 0.5);
        v.y -= depth * w * 0.16 * dent;
        if (y < 1.0 && z < -4.2) {
          const bent = (side * x) / RIG_HALF_W;
          v.y -= depth * 0.3 * Math.max(0, bent + 0.25);
          v.z += depth * 0.35 * Math.max(0, -bent) - depth * 0.12;
        }
        v.y = Math.max(v.y, 0.12);
        v.applyMatrix4(d.toMesh);
        d.pos.setXYZ(i, v.x, v.y, v.z);
        if (d.normal0) {
          n.fromArray(d.normal0, k * 3);
          const rough = depth * w * 2.4;
          n.x += (dentNoise(x * 3.1, y * 2.7, z) - 0.5) * rough;
          n.y += (dentNoise(y * 3.3, x * 2.9, z) - 0.5) * rough;
          n.normalize();
          d.nor.setXYZ(i, n.x, n.y, n.z);
        }
      });
      d.pos.needsUpdate = true;
      if (d.nor) d.nor.needsUpdate = true;
    }
    if (!e9.dents?.length && e9.model) {
      e9.model.scale.z = 1 - depth * 0.07;
      e9.model.position.z = depth * 0.33;
    }
    // Lamps and glass ride on the displaced nose
    (e9.headlights || []).forEach((h, i) => {
      const s = i ? 1 : -1;
      h.position.z = -4.68 + depth * (0.85 + 0.45 * side * s);
      h.rotation.z = depth * 0.5 * (side === s ? s : 0);
    });
    if (e9.crack) e9.crack.position.z = e9.windshieldZ + depth * 0.5;
    if (e9.fireGroup) e9.fireGroup.position.z = -4.75 + depth * 0.55;
  }

  // ---- Hull damage: every hit on Engine 9 goes through here ----
  get hull() {
    return Math.max(0, 100 - this.engine9.damage);
  }

  /**
   * amount: hull points. normalSpeed: m/s into the obstacle, folds the nose when front is set. side: -1 left, 1 right.
   * Returns what broke, as text for the incident.
   */
  _damageEngine9(amount, { normalSpeed = 0, front = false, side = 0 } = {}) {
    const e9 = this.engine9;
    const before = this.hull;
    e9.damage = clamp(e9.damage + amount, 0, 100);
    const hull = this.hull;
    const s = side || (Math.random() < 0.5 ? -1 : 1);
    const broke = [];
    if (front && normalSpeed > 1.5) {
      e9.crumpleSide = clamp(e9.crumpleSide * 0.6 + side * 0.5, -1, 1);
      e9.crumple = Math.min(0.95, e9.crumple + normalSpeed * 0.02);
      this._applyEngine9Crumple();
    }
    const crossed = (limit) => before > limit && hull <= limit;
    if (crossed(HULL_STEAM)) broke.push("radiator holed");
    if (!e9.tires.front && (crossed(HULL_TIRE_1) || (front && normalSpeed > 13))) this._blowTire("front", s, broke);
    if (crossed(HULL_LIGHTS)) {
      e9.deadLight = s;
      broke.push("headlight and lightbar failing");
    }
    if (!e9.tires.rear && crossed(HULL_TIRE_2)) this._blowTire("rear", e9.tires.front || s, broke);
    if (crossed(HULL_STALL)) {
      e9.stalled = true;
      broke.push("engine dead and burning");
      this.audio?.playTireBlow?.();
    }
    if (before > 0 && hull <= 0) broke.push("TOTALED");
    this._syncEngine9DamageLook();
    return broke;
  }

  _blowTire(axle, side, broke) {
    this.engine9.tires[axle] = side;
    broke.push(`${axle} ${side < 0 ? "left" : "right"} tire blown`);
    this.audio?.playTireBlow?.();
    this.cameraShake = Math.max(this.cameraShake, 0.4);
  }

  _syncEngine9DamageLook() {
    const e9 = this.engine9;
    const hull = this.hull;
    e9.crack.visible = hull <= 78;
    e9.crack.material.opacity = hull <= 50 ? 1 : 0.6;
    e9.scorch.uDamage.value = clamp(e9.damage / 60, 0, 1);
    e9.scorch.uSoot.value = clamp(Math.max((e9.damage - 25) / 75, (e9.fireHeat - 20) / 90), 0, 1);
    e9.fireGroup.visible = e9.stalled;
    // A flat drops its corner about 17 cm onto the rim. Nose down and left side down are -x and +z rotations of the body
    const { front, rear } = e9.tires;
    e9.tirePitch = (front ? -0.03 : 0) + (rear ? 0.03 : 0);
    e9.tireRoll = -(front + rear) * 0.042;
    e9.tireDrop = (front ? 0.07 : 0) + (rear ? 0.07 : 0);
  }

  /** Bare hull percentage and repair bill of one hit, appended to what was hit. */
  _logIncident(type, what, { hullLoss = 0, cost = 0, broke = [], severity = null } = {}) {
    const bill = cost + hullLoss * RIG_REPAIR_USD;
    const level = severity || (this.hull <= HULL_RELIEF || bill > 250000 ? "critical" : bill > 60000 ? "major" : bill > 6000 ? "moderate" : "minor");
    const detail = broke.length ? `, ${broke.join(", ")}` : "";
    const hull = hullLoss >= 0.5 || broke.length ? ` (hull ${Math.round(this.hull)}%${detail})` : "";
    this.onIncident?.({ type, description: `${what}${hull}`, severity: level, cost: Math.round(bill / 10) * 10 });
  }

  _hitFx(level, pos, sparks = 14) {
    this.cameraShake = Math.max(this.cameraShake, clamp(level, 0.12, 0.98));
    this.audio?.playCrashImpact?.(clamp(level, 0.15, 1));
    if (sparks) this._spawnSparks(pos, sparks);
  }

  /** Fresh rig on the nearest traffic lane, clear of whatever wrecked the last one. */
  dispatchReliefEngine9() {
    const e9 = this.engine9;
    let best = null;
    let bestD = 90;
    for (const lane of this.lanes) {
      for (let s = 0; s < lane.totalLen; s += 6) {
        const p = this._sampleLane(lane, s);
        const d = Math.hypot(p.x - e9.pos.x, p.z - e9.pos.z);
        if (d >= bestD || this.trafficAgents.some((a) => a.mounted && Math.hypot(a.root.position.x - p.x, a.root.position.z - p.z) < 10)) continue;
        best = p;
        bestD = d;
      }
    }
    if (best) this.resetEngine9(best.x, best.z, best.yaw);
    else this.resetEngine9();
  }

  // ---- Vehicle Template Normalization & Clearcoat PBR Material Crafting ----
  registerFleetTemplate(id, rawScene) {
    if (!rawScene) return;
    if (this.world?.optimizeVehicleTextures) this.world.optimizeVehicleTextures(rawScene);
    const spec = FLEET_SPECS[id] || { label: id, group: "civilian", w: 1.95, h: 1.65, speed: 11.2 };

    rawScene.traverse((o) => {
      if (AIRBAG_NAMES.has(o.name)) o.visible = false;
    });
    rawScene.updateMatrixWorld(true);

    const box = new THREE.Box3();
    rawScene.traverse((o) => {
      if (o.isMesh && o.visible) {
        box.expandByObject(o);
      }
    });

    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    const wrapper = new THREE.Group();
    wrapper.name = `Template_${id}`;
    const inner = rawScene;

    const sx = size.x > 0.2 ? clamp(spec.w / size.x, 0.55, 1.45) : 1.0;
    const sy = size.y > 0.2 ? clamp(spec.h / size.y, 0.55, 1.45) : 1.0;
    const sz = (sx + sy) * 0.5;
    inner.scale.set(sx, sy, sz);
    inner.position.set(-center.x * sx, -box.min.y * sy, -center.z * sz);

    inner.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = true;
      o.receiveShadow = true;
      const mat = o.material;
      if (mat && mat.isMeshStandardMaterial) {
        if (mat.map) mat.map.anisotropy = this.world.maxAnisotropy || 8;
        mat.envMapIntensity = 1.28;
        if (spec.stainless && mat.metalness > 0.4) {
          mat.metalness = 0.92;
          mat.roughness = 0.22;
          mat.envMapIntensity = 1.6;
        } else if (spec.champagne && mat.metalness > 0.35) {
          mat.metalness = 0.72;
          mat.roughness = 0.24;
          mat.envMapIntensity = 1.48;
        }
      }
    });

    wrapper.add(inner);
    this._mergeStaticParts(wrapper);
    this.templates.set(id, wrapper);
    this.fleetLoadedCount = this.templates.size;

    this._populateShowcaseSlot(id);
    this._upgradeTrafficWithTemplate(id);
  }

  // A car arrives as dozens of meshes. Whatever never moves on its own becomes one mesh per material, painted parts apart
  _mergeStaticParts(wrapper) {
    wrapper.updateMatrixWorld(true);
    const moving = (o) => {
      for (let n = o; n && n !== wrapper; n = n.parent) {
        if (!n.visible || WHEEL_NAMES.includes(n.name) || AIRBAG_NAMES.has(n.name) || /^Strobe_/.test(n.name)) return true;
      }
      return false;
    };
    const groups = new Map();
    wrapper.traverse((o) => {
      if (!o.isMesh || o.isSkinnedMesh || Array.isArray(o.material) || o.geometry.morphAttributes?.position || moving(o)) return;
      const painted = PAINTED_PART.test(o.name) || PAINTED_MATERIAL.test(o.material.name || "");
      const key = `${o.material.uuid}|${painted}|${Object.keys(o.geometry.attributes).sort().join()}`;
      if (!groups.has(key)) groups.set(key, { painted, list: [] });
      groups.get(key).list.push(o);
    });
    for (const { painted, list } of groups.values()) {
      if (list.length < 2) continue;
      const parts = list.map((o) => {
        const g = o.geometry.clone().applyMatrix4(o.matrixWorld);
        return g.index ? g.toNonIndexed() : g;
      });
      const merged = mergeGeometries(parts, false);
      if (!merged) continue; // mixed attribute types: keep the separate meshes
      const mesh = new THREE.Mesh(merged, list[0].material);
      mesh.name = painted ? "Body_Merged" : "Static_Merged";
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      wrapper.add(mesh);
      for (const o of list) {
        // Its children may still be needed, a wheel for example
        if (o.children.length) o.geometry = new THREE.BufferGeometry();
        else o.removeFromParent();
      }
    }
  }

  _cloneVehicleInstance(id, paintIdx = 0) {
    const tpl = this.templates.get(id);
    const spec = FLEET_SPECS[id] || { w: 1.95, h: 1.65, speed: 11.0 };
    if (!tpl) return null;

    const clone = tpl.clone(true);
    const wheels = [];
    let strobeRed = null;
    let strobeBlue = null;

    let paintColor = null;
    if (!spec.nativePaint && Array.isArray(spec.paints) && spec.paints.length > 0) {
      const pName = spec.paints[paintIdx % spec.paints.length];
      if (PAINT_HEX[pName] !== undefined) paintColor = new THREE.Color(PAINT_HEX[pName]);
    }

    clone.traverse((o) => {
      if (AIRBAG_NAMES.has(o.name)) {
        o.visible = false;
        return;
      }
      if (WHEEL_NAMES.includes(o.name)) {
        wheels.push(o);
      }
      if (o.name === "Strobe_Red") strobeRed = o;
      if (o.name === "Strobe_Blue") strobeBlue = o;

      if (o.isMesh && o.material) {
        const isBodyPart = PAINTED_PART.test(o.name) || PAINTED_MATERIAL.test(o.material.name || "");
        if (paintColor && isBodyPart && !UNPAINTED_MATERIAL.test(o.material.name || "")) {
          const m = o.material.clone();
          m.color.copy(paintColor);
          m.roughness = Math.min(m.roughness ?? 0.3, 0.24);
          m.metalness = Math.max(m.metalness ?? 0.2, 0.32);
          m.envMapIntensity = 1.38;
          o.material = m;
        }
      }
    });

    const halfW = spec.w * 0.36;
    const box = new THREE.Box3().setFromObject(clone);
    const hlMat = new THREE.MeshBasicMaterial({ color: 0xfff6dc });
    const tlMat = new THREE.MeshBasicMaterial({ color: 0xff2424 });
    const lampGeo = new THREE.BoxGeometry(0.24, 0.11, 0.05);
    const ly = Math.min(box.max.y * 0.44, 0.92);
    for (const side of [-1, 1]) {
      const hl = new THREE.Mesh(lampGeo, hlMat);
      hl.position.set(side * halfW, ly, box.min.z - 0.02);
      clone.add(hl);
      const tl = new THREE.Mesh(lampGeo, tlMat);
      tl.position.set(side * halfW, ly, box.max.z + 0.02);
      clone.add(tl);
    }

    clone.add(new THREE.Mesh(this.world.contactShadowGeometry(spec.w, spec.len ?? 4.8), this.world.contactShadowMaterial()));

    return { mesh: clone, wheels, strobeRed, strobeBlue, spec };
  }

  // ---- Directional Right-Hand Traffic Lanes along Major Portland Corridors ----
  _buildDirectionalLanes() {
    const lanes = [];
    const offsetByHw = { primary: 3.3, secondary: 2.9, tertiary: 2.4, residential: 2.0 };
    const major = ARTERIAL_CORRIDORS.slice(0, 5);

    for (const corr of major) {
      const off = offsetByHw[corr.hw] ?? 2.9;
      for (const dir of [1, -1]) {
        const src = dir === 1 ? corr.pts : [...corr.pts].reverse();
        const pts = [];
        let totalLen = 0;
        const cum = [0];
        for (let i = 0; i < src.length; i++) {
          const prev = src[Math.max(0, i - 1)];
          const next = src[Math.min(src.length - 1, i + 1)];
          let tx = next[0] - prev[0];
          let tz = next[1] - prev[1];
          const tl = Math.hypot(tx, tz) || 1;
          tx /= tl;
          tz /= tl;
          const rx = -tz;
          const rz = tx;
          const px = src[i][0] + rx * off;
          const pz = src[i][1] + rz * off;
          if (i > 0) {
            totalLen += Math.hypot(px - pts[i - 1][0], pz - pts[i - 1][1]);
            cum.push(totalLen);
          }
          pts.push([px, pz]);
        }
        if (totalLen > 120) {
          lanes.push({ name: corr.name, pts, cum, totalLen });
        }
      }
    }
    return lanes;
  }

  _sampleLane(lane, s) {
    const dist = ((s % lane.totalLen) + lane.totalLen) % lane.totalLen;
    let lo = 0;
    let hi = lane.cum.length - 1;
    while (lo < hi - 1) {
      const mid = (lo + hi) >> 1;
      if (lane.cum[mid] <= dist) lo = mid;
      else hi = mid;
    }
    const segLen = Math.max(lane.cum[hi] - lane.cum[lo], 1e-4);
    const t = (dist - lane.cum[lo]) / segLen;
    const a = lane.pts[lo];
    const b = lane.pts[hi];
    const x = a[0] + (b[0] - a[0]) * t;
    const z = a[1] + (b[1] - a[1]) * t;
    const dx = b[0] - a[0];
    const dz = b[1] - a[1];
    const yaw = Math.atan2(-dx, -dz);
    return { x, z, yaw };
  }

  _spawnInitialTrafficSlots() {
    const desiredIds = [
      "v15_trimet_walkin_bus",
      "v15_ppb_interceptor",
      "v15_car_tesla_cybertruck",
      "v15_car_tesla_modely",
      "v15_car_tesla_cybercab",
      "v15_car_subaru_outback",
      "v15_car_toyota_prius",
      "v15_car_honda_crv",
      "v15_car_rivian_r1s",
      "v15_car_ford_f150",
      "v15_car_sprinter_van",
      "v15_pge_bucket_truck",
      "v15_pbot_maintenance_truck",
      "v15_ppb_sert_bearcat",
      "v15_mcso_sheriff_suv",
      "v15_portland_garbage_truck",
      "v15_trimet_supervisor_suv",
      "v15_federal_tactical_suv",
      "v15_car_tesla_modely",
      "v15_car_subaru_outback",
      "v15_car_toyota_prius",
      "v15_car_rivian_r1s",
      "v15_car_tesla_cybertruck",
      "v15_car_honda_crv",
      "v15_car_ford_f150",
      "v15_trimet_walkin_bus",
      "v15_ppb_interceptor",
      "v15_car_sprinter_van",
    ];

    const laneOrder = [0, 1, 2, 3, 0, 1, 2, 3, 4, 5, 6, 7, 0, 1, 2, 3, 4, 5, 0, 1, 2, 3, 6, 7, 8, 9, 0, 2];

    for (let i = 0; i < desiredIds.length; i++) {
      const laneIdx = laneOrder[i % laneOrder.length] % this.lanes.length;
      const lane = this.lanes[laneIdx];
      const baseS = lane.totalLen * 0.42 + ((i * 57) % Math.max(200, lane.totalLen * 0.55));
      const root = new THREE.Group();
      this.trafficGroup.add(root);
      this.trafficAgents.push({
        id: desiredIds[i],
        paintIdx: i,
        laneIdx,
        s: baseS % lane.totalLen,
        speed: 0,
        cruise: (FLEET_SPECS[desiredIds[i]]?.speed ?? 11.0) * (0.9 + (i % 4) * 0.05),
        root,
        wheels: [],
        strobeRed: null,
        strobeBlue: null,
        mounted: false,
      });
    }
  }

  _upgradeTrafficWithTemplate(id) {
    for (const agent of this.trafficAgents) {
      if (agent.id === id && !agent.mounted) {
        const inst = this._cloneVehicleInstance(id, agent.paintIdx);
        if (!inst) continue;
        agent.root.add(inst.mesh);
        agent.wheels = inst.wheels;
        agent.strobeRed = inst.strobeRed;
        agent.strobeBlue = inst.strobeBlue;
        agent.mounted = true;
      }
    }
  }

  // ---- Staged Showcase Fleet Lineups ([3] Emergency/Civic & [4] Portland Civilian/Tesla) ----
  _initShowcaseSlots() {
    CIVIC_LINEUP_IDS.forEach((id, idx) => {
      const col = idx < 5 ? 0 : 1;
      const row = idx < 5 ? idx : idx - 5;
      const x = col === 0 ? -31.8 : -40.2;
      const z = 22.0 + row * 11.5;
      const yaw = col === 0 ? Math.PI * 0.22 : -Math.PI * 0.22;
      this.showcaseSlots.set(id, { id, x, z, yaw, group: "civic", paintIdx: idx, mounted: false, holder: null });
    });

    CIVILIAN_LINEUP_IDS.forEach((id, idx) => {
      const x = -60.0 - idx * 6.8;
      const z = -153.5;
      const yaw = Math.PI * 0.85;
      this.showcaseSlots.set(id, { id, x, z, yaw, group: "civilian", paintIdx: idx, mounted: false, holder: null });
    });
  }

  _makeVehiclePlate(label) {
    const c = document.createElement("canvas");
    c.width = 512;
    c.height = 96;
    const ctx = c.getContext("2d");
    ctx.fillStyle = "rgba(10, 15, 25, 0.84)";
    ctx.strokeStyle = "rgba(245, 158, 11, 0.85)";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.roundRect(8, 10, 496, 76, 16);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 28px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(label.slice(0, 32), 256, 48);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
    sp.scale.set(4.8, 0.9, 1);
    return sp;
  }

  _populateShowcaseSlot(id) {
    const slot = this.showcaseSlots.get(id);
    if (!slot || slot.mounted) return;
    const inst = this._cloneVehicleInstance(id, slot.paintIdx);
    if (!inst) return;

    const holder = new THREE.Group();
    const y = this.world.sampleDriveHeight(slot.x, slot.z);
    holder.position.set(slot.x, y, slot.z);
    holder.rotation.y = slot.yaw;
    holder.add(inst.mesh);

    const spec = FLEET_SPECS[id];
    const plate = this._makeVehiclePlate(spec?.label || id);
    plate.position.set(0, (spec?.h ?? 1.8) + 1.15, 0);
    holder.add(plate);

    this.showcaseGroup.add(holder);
    slot.holder = holder;
    slot.mounted = true;
  }

  realignShowcaseHeights() {
    for (const slot of this.showcaseSlots.values()) {
      if (slot.holder) {
        slot.holder.position.y = this.world.sampleDriveHeight(slot.x, slot.z);
      }
    }
  }

  // ---- Engine 9 Controls & Driving Physics ----
  setStrobes(on) {
    this.engine9.strobesOn = Boolean(on);
    return this.engine9.strobesOn;
  }

  toggleStrobes() {
    this.engine9.strobesOn = !this.engine9.strobesOn;
    return this.engine9.strobesOn;
  }

  setGrowler(pressed) {
    this.engine9.sirenOn = Boolean(pressed);
    this.audio.setGrowler(Boolean(pressed));
    return this.engine9.sirenOn;
  }

  toggleSiren() {
    return this.setGrowler(!this.engine9.sirenOn);
  }

  resetEngine9(x, z, yaw) {
    const e9 = this.engine9;
    const rx = x ?? e9.pos.x;
    const rz = z ?? e9.pos.z;
    e9.pos.set(rx, this.world.sampleDriveHeight(rx, rz), rz);
    if (yaw !== undefined) e9.yaw = yaw;
    e9.speed = 0;
    e9.steer = 0;
    e9.pitch = 0;
    e9.roll = 0;
    this.engine9.root.position.copy(e9.pos);
    e9.root.rotation.set(0, e9.yaw, 0);
    e9.bodyPivot.rotation.set(0, 0, 0);
    e9.damage = 0;
    e9.fireHeat = 0;
    e9.tires.front = 0;
    e9.tires.rear = 0;
    e9.deadLight = 0;
    e9.stalled = false;
    e9.crumple = 0;
    e9.crumpleSide = 0;
    this._applyEngine9Crumple();
    this._syncEngine9DamageLook();
  }

  consumeCameraShake(dt) {
    if (this.cameraShake <= 0.002) {
      this.cameraShake = 0;
      return 0;
    }
    const val = this.cameraShake;
    this.cameraShake = Math.max(0, this.cameraShake - dt * 2.6);
    return val;
  }

  _spawnSparks(pos, count = 14, mat = this._fxMats.spark, power = 1) {
    for (let i = 0; i < count && this.sparks.length < 110; i++) {
      const m = new THREE.Mesh(this._fxGeos.spark, mat);
      m.scale.setScalar(0.28 + Math.random() * 0.4);
      m.position.copy(pos);
      const ang = Math.random() * Math.PI * 2;
      const spd = (4 + Math.random() * 11) * power;
      this.fxGroup.add(m);
      this.sparks.push({
        mesh: m, vx: Math.cos(ang) * spd, vy: (3.5 + Math.random() * 6.5) * power, vz: Math.sin(ang) * spd, life: 0.35 + Math.random() * 0.4,
      });
    }
  }

  _spawnDetachedDebris(pos, baseVx, baseVz, colorHex = 0x475569, count = 4) {
    for (let i = 0; i < count && this.debris.length < 36; i++) {
      const mat = new THREE.MeshStandardMaterial({
        color: i % 2 === 0 ? colorHex : 0x1e242c,
        roughness: 0.45,
        metalness: 0.55,
      });
      const m = new THREE.Mesh(this._fxGeos.panel, mat);
      m.scale.set(0.55 + Math.random() * 0.9, 0.7 + Math.random() * 0.8, 0.55 + Math.random() * 0.9);
      m.position.set(pos.x + (Math.random() - 0.5) * 1.6, pos.y + 0.9 + Math.random() * 0.8, pos.z + (Math.random() - 0.5) * 1.6);
      this.fxGroup.add(m);
      this.debris.push({
        mesh: m,
        vx: baseVx * 0.7 + (Math.random() - 0.5) * 10,
        vy: 4.5 + Math.random() * 5.5,
        vz: baseVz * 0.7 + (Math.random() - 0.5) * 10,
        rx: (Math.random() - 0.5) * 12,
        ry: (Math.random() - 0.5) * 12,
        rz: (Math.random() - 0.5) * 12,
        bounces: 0,
      });
    }
  }

  _spawnSmokePuff(pos, isDark = false) {
    if (this.smokePuffs.length >= 90) return;
    // Sprites are unlit: steam must not glow at night
    const tone = isDark ? 0.045 : this.world.isNight ? 0.2 : 0.86;
    const m = new THREE.Sprite(new THREE.SpriteMaterial({
      map: this._puffTex, color: new THREE.Color(tone, tone, tone * 1.03), transparent: true, depthWrite: false, rotation: Math.random() * 6.28,
    }));
    m.position.set(pos.x + (Math.random() - 0.5) * 0.6, pos.y + 0.2, pos.z + (Math.random() - 0.5) * 0.6);
    m.scale.setScalar(0.55 + Math.random() * 0.4);
    this.fxGroup.add(m);
    this.smokePuffs.push({
      mesh: m,
      vx: (Math.random() - 0.5) * 1.2,
      vy: 2.2 + Math.random() * 1.8,
      vz: (Math.random() - 0.5) * 1.2,
      age: 0,
      maxAge: isDark ? 2.8 : 1.7,
      density: isDark ? 0.62 : 0.5,
      spin: (Math.random() - 0.5) * 0.8,
    });
  }

  _applyVehicleCrashDamage(targetObj, targetRoot, spec, impactSpeed, hitDirX, hitDirZ) {
    const mass = spec?.massKg ?? 1850;
    const rigid = spec?.rigidity ?? 1.0;
    const e9Mass = 18500;
    const dmgDelta = clamp((impactSpeed * 8.5 * (e9Mass / (mass * 4.5))) / rigid, 14, 95);
    targetObj.damage = clamp((targetObj.damage || 0) + dmgDelta, 0, 100);
    const prevStage = targetObj.crashStage || 0;
    const stage = targetObj.damage >= 70 ? 3 : targetObj.damage >= 40 ? 2 : 1;
    targetObj.crashStage = Math.max(prevStage, stage);

    // Launch into real 2D rigid-body crash sliding & spinning!
    const launchSpeed = clamp(impactSpeed * (e9Mass / (e9Mass + mass * rigid)) * 1.45, 3.5, 24.0);
    targetObj.crashed = true;
    targetObj.vx = hitDirX * launchSpeed + (Math.random() - 0.5) * 2.5;
    targetObj.vz = hitDirZ * launchSpeed + (Math.random() - 0.5) * 2.5;
    targetObj.angVel = (Math.random() > 0.5 ? 1 : -1) * clamp(impactSpeed * 0.28 / Math.sqrt(mass / 1800), 0.8, 5.2);

    const hitPos = targetRoot.position.clone().add(new THREE.Vector3(0, 0.9, 0));
    this._spawnSparks(hitPos, 16 + stage * 6);

    // Visible progressive crumpling + tilt on the struck vehicle mesh
    const sCrushZ = 1.0 - stage * 0.055;
    const sCrushY = 1.0 - stage * 0.032;
    targetRoot.scale.set(1.0 + stage * 0.025, sCrushY, sCrushZ);
    targetObj.crashPitch = (Math.random() - 0.5) * 0.08 * stage;
    targetObj.crashRoll = (Math.random() > 0.5 ? 1 : -1) * (0.04 + 0.045 * stage);

    // Stage 2+: Deploy white interior airbags + asphalt coolant/oil slick
    if (stage >= 2 && !targetObj.airbagsSpawned) {
      targetObj.airbagsSpawned = true;
      for (const bx of [-0.42, 0.42]) {
        const bag = new THREE.Mesh(this._fxGeos.airbag, this._fxMats.airbag);
        bag.position.set(bx, (spec?.h ?? 1.6) * 0.62, -0.35);
        targetRoot.add(bag);
      }
      const oil = new THREE.Mesh(this._fxGeos.puddle, this._fxMats.oil);
      oil.rotation.x = -Math.PI * 0.5;
      oil.position.set(targetRoot.position.x, this.world.sampleDriveHeight(targetRoot.position.x, targetRoot.position.z) + 0.04, targetRoot.position.z);
      this.fxGroup.add(oil);
    }

    // Stage 3: Rip off metallic doors/hood/bumper debris + ignite live 3D engine fire + blacken bodywork!
    if (stage >= 3 && !targetObj.burning) {
      targetObj.burning = true;
      this._spawnDetachedDebris(hitPos, targetObj.vx, targetObj.vz, 0x64748b, 5);
      const fireGroup = this._makeFlames(6, 0.85);
      fireGroup.position.set(0, (spec?.h ?? 1.6) * 0.55, -(spec?.len ?? 4.8) * 0.3);
      targetRoot.add(fireGroup);
      this.crashFires.push({ target: targetRoot, group: fireGroup, smokeAcc: 0 });
      targetRoot.traverse((o) => {
        if (o.isMesh && o.material && !Array.isArray(o.material) && o.material.color && o.material !== this.world.contactShadowMaterial()) {
          // clone() drops shader patches, and the parked cars carry their paint in one
          const { onBeforeCompile, customProgramCacheKey } = o.material;
          o.material = o.material.clone();
          Object.assign(o.material, { onBeforeCompile, customProgramCacheKey });
          o.material.color.multiplyScalar(0.55);
          o.material.roughness = Math.min(1.0, (o.material.roughness ?? 0.5) + 0.35);
        }
      });
    } else if (stage >= 2) {
      this._spawnDetachedDebris(hitPos, targetObj.vx, targetObj.vz, 0x94a3b8, 2);
    }

    // TriMet Bus Mass-Casualty Crash Trauma (injured/frantic passengers + triage rings + blood decals)
    if (spec?.isBus && impactSpeed > 4.5 && !targetObj.mciTriggered) {
      targetObj.mciTriggered = true;
      this._spawnBusMassCasualties(targetRoot.position);
    }
  }

  _spawnBusMassCasualties(busPos) {
    const triageCols = [0xef4444, 0xef4444, 0xf59e0b, 0xf59e0b, 0x22c55e, 0xef4444];
    for (let i = 0; i < 6 && this.busCasualties.length < 18; i++) {
      const ang = (i / 6) * Math.PI * 2 + 0.4;
      const dist = 3.6 + (i % 3) * 1.4;
      const cx = busPos.x + Math.cos(ang) * dist;
      const cz = busPos.z + Math.sin(ang) * dist;
      const cy = this.world.sampleHeight(cx, cz);
      const isProne = i % 2 === 0;

      const g = new THREE.Group();
      g.position.set(cx, cy, cz);
      g.rotation.y = ang + Math.PI * 0.5;

      const coatMat = new THREE.MeshStandardMaterial({ color: [0x2b4560, 0x6b3a3a, 0x3b5240, 0x5c4b37][i % 4], roughness: 0.8 });
      const skinMat = new THREE.MeshStandardMaterial({ color: 0xd9ad8b, roughness: 0.68 });
      const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.18, 0.72, 4, 8), coatMat);
      const head = new THREE.Mesh(new THREE.SphereGeometry(0.13, 8, 6), skinMat);
      if (isProne) {
        body.rotation.x = Math.PI * 0.5;
        body.position.y = 0.20;
        head.position.set(0, 0.22, -0.58);
        const blood = new THREE.Mesh(new THREE.CircleGeometry(0.55, 10), this._fxMats.blood);
        blood.rotation.x = -Math.PI * 0.5;
        blood.position.set(0.1, 0.03, -0.15);
        g.add(blood);
      } else {
        body.position.y = 0.78;
        head.position.y = 1.40;
      }
      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.45, 0.62, 16),
        new THREE.MeshBasicMaterial({ color: triageCols[i], side: THREE.DoubleSide, transparent: true, opacity: 0.88 })
      );
      ring.rotation.x = -Math.PI * 0.5;
      ring.position.y = 0.04;
      g.add(body, head, ring);
      this.fxGroup.add(g);
      this.busCasualties.push({ group: g, frantic: !isProne, baseX: cx, baseZ: cz, phase: i * 1.1 });
    }
  }

  // ---- Engine 9 against the street: hydrants, poles, signs, trees, fences, carts and parked cars ----
  /** Position of a point in the rig's own frame: along (nose positive), lat (right positive). */
  _toRig(x, z) {
    const e9 = this.engine9;
    const s = Math.sin(e9.yaw);
    const c = Math.cos(e9.yaw);
    const dx = x - e9.pos.x;
    const dz = z - e9.pos.z;
    return { along: -dx * s - dz * c, lat: dx * c - dz * s };
  }

  _collideStreetProps(speedAbs) {
    const e9 = this.engine9;
    const fx = -Math.sin(e9.yaw);
    const fz = -Math.cos(e9.yaw);

    const hyds = this.world.hydrantPositions || [];
    for (let i = 0; i < hyds.length; i++) {
      const h = hyds[i];
      if (Math.abs(h.x - e9.pos.x) > 6 || Math.abs(h.z - e9.pos.z) > 6 || this.shearedHydrants.has(i)) continue;
      const q = this._toRig(h.x, h.z);
      if (Math.abs(q.along) < RIG_HALF_L + 0.2 && Math.abs(q.lat) < RIG_HALF_W + 0.2) this._shearHydrant(i, h, speedAbs);
    }

    for (const rec of this.world.propsNear(e9.pos.x, e9.pos.z, 7.5, this._near)) {
      if (rec.kind === "parked_cars") {
        if (this._rigContact(rec.x, rec.z, rec.yaw, FLEET_SPECS[rec.fleetId])) this._wakeParkedCar(rec);
        continue;
      }
      const hit = PROP_HITS[rec.kind];
      if (!hit) continue;
      const q = this._toRig(rec.x, rec.z);
      const overL = RIG_HALF_L + hit.r - Math.abs(q.along);
      const overW = RIG_HALF_W + hit.r - Math.abs(q.lat);
      if (overL <= 0 || overW <= 0) continue;
      const side = Math.abs(q.lat) < 0.25 ? 0 : Math.sign(q.lat);
      if (speedAbs < hit.shear) {
        // Solid: step back out the short way
        const headOn = overL < overW;
        const push = headOn ? -Math.sign(q.along) * overL : -Math.sign(q.lat) * overW;
        e9.pos.x += headOn ? fx * push : Math.cos(e9.yaw) * push;
        e9.pos.z += headOn ? fz * push : -Math.sin(e9.yaw) * push;
        if (!headOn) {
          e9.speed *= 0.97;
        } else {
          e9.speed *= -0.18;
          if (speedAbs > 1.5 && e9.impactCooldown <= 0) {
            e9.impactCooldown = 0.5;
            const loss = speedAbs * 1.5;
            const broke = this._damageEngine9(loss, { normalSpeed: speedAbs, front: q.along > 0, side });
            this._hitFx(speedAbs / 11, this._tmpHit.set(rec.x, rec.y + 0.9, rec.z), 10);
            this._logIncident("collision", `Engine 9 struck a ${hit.label}, which held`, { hullLoss: loss, cost: hit.cost * 0.08, broke });
          }
        }
        continue;
      }
      const dir = Math.sign(e9.speed) || 1;
      const loss = hit.hull[0] + hit.hull[1] * speedAbs;
      if (rec.kind === "power_poles") this._shearPowerPole(rec, fx * dir, fz * dir, speedAbs);
      else this._knockDown(rec, hit, fx * dir, fz * dir, speedAbs);
      e9.speed *= hit.keep;
      if (!hit.cost) continue;
      const broke = loss > 0.3 ? this._damageEngine9(loss, { normalSpeed: hit.shear >= 5 ? speedAbs : 0, front: q.along > 0, side }) : [];
      const heavy = hit.shear > 3;
      this._hitFx(heavy ? 0.35 + speedAbs / 26 : 0.14, this._tmpHit.set(rec.x, rec.y + 0.8, rec.z), heavy ? 12 : 3);
      const what = {
        power_poles: "Sheared a PGE utility pole, 12.4 kV lines down",
        tree: "Felled a street tree",
      }[rec.kind] || `Knocked down a ${hit.label}`;
      this._logIncident("property", what, { hullLoss: loss, cost: hit.cost, broke });
    }
  }

  _shearHydrant(i, h, speedAbs) {
    this.shearedHydrants.add(i);
    if (this.world.hydrantInstanced) {
      this.world.hydrantInstanced.setMatrixAt(i, new THREE.Matrix4().makeScale(0.001, 0.001, 0.001));
      this.world.hydrantInstanced.instanceMatrix.needsUpdate = true;
    }
    const geyser = new THREE.Group();
    geyser.position.set(h.x, h.y, h.z);
    const jet = new THREE.Mesh(this._fxGeos.geyserJet, this._fxMats.water);
    jet.position.y = 5.75;
    const mist = new THREE.Mesh(this._fxGeos.geyserMist, this._fxMats.steam);
    mist.position.y = 11.4;
    mist.scale.set(2.2, 1.4, 2.2);
    geyser.add(jet, mist);
    this.fxGroup.add(geyser);
    this.hydrantGeysers.push({ group: geyser, jet, mist });
    this.audio?.playHydrantShear?.();
    this.cameraShake = Math.max(this.cameraShake, 0.35);
    const loss = 2 + speedAbs * 0.35;
    const broke = this._damageEngine9(loss);
    this.engine9.speed *= 0.9;
    this._logIncident("hydrant", "Hydrant sheared, 12 m water main geyser", { hullLoss: loss, cost: 9800, broke });
  }

  _knockDown(rec, hit, dx, dz, speed) {
    const world = this.world;
    const group = world.detachProp(rec) || (rec.kind === "tree" ? this._standInTree(rec) : null);
    if (!group) return;
    this.fxGroup.add(group);
    if (hit.flat) {
      group.scale.set(1.15, 0.3, 1.15);
      return;
    }
    if (hit.fly) {
      this.tumblers.push({
        group, vx: dx * speed * 0.9 + (Math.random() - 0.5) * 3, vy: 1.5 + speed * 0.22, vz: dz * speed * 0.9 + (Math.random() - 0.5) * 3,
        axis: new THREE.Vector3(dz, (Math.random() - 0.5) * 0.6, -dx).normalize(), spin: 2 + speed * 0.5,
      });
      return;
    }
    const height = hit.fall || rec.h;
    if (hit.wood) this._spawnSplinters(rec, dx, dz, speed, 6);
    this._topple(group, dx, dz, height, speed, rec.kind === "tree" ? rec.h * 0.12 : 0.1);
  }

  _standInTree(rec) {
    const g = new THREE.Group();
    g.position.set(rec.x, rec.y, rec.z);
    const log = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.34, rec.h * 0.65, 7), this._fxMats.bark);
    log.position.y = rec.h * 0.32;
    const crown = new THREE.Mesh(new THREE.ConeGeometry(rec.h * 0.24, rec.h * 0.55, 7), new THREE.MeshStandardMaterial({ color: 0x2f4f2b, roughness: 0.9 }));
    crown.position.y = rec.h * 0.68;
    g.add(log, crown);
    return g;
  }

  /** Lets a group fall over its own origin towards (dx, dz), down to the slope it lands on. rest: thickness it lies on. */
  _topple(group, dx, dz, height, speed, rest = 0.1, onLand = null) {
    const p = group.position;
    const reach = height * 0.9;
    const rise = this.world.sampleHeight(p.x + dx * reach, p.z + dz * reach) + rest - p.y;
    this.fallers.push({
      group, height, onLand,
      axis: new THREE.Vector3(dz, 0, -dx),
      angle: 0.03,
      vel: clamp((speed / height) * 0.55, 0.25, 2.4),
      stop: Math.PI / 2 - Math.atan2(rise, reach),
      slideX: dx * speed * 0.22,
      slideZ: dz * speed * 0.22,
      groundLift: 0,
    });
  }

  _spawnSplinters(rec, dx, dz, speed, count) {
    for (let i = 0; i < count && this.debris.length < 70; i++) {
      const m = new THREE.Mesh(this._fxGeos.splinter, i % 3 ? this._fxMats.wood : this._fxMats.bark);
      m.scale.set(0.7 + Math.random() * 1.6, 0.5 + Math.random() * 1.5, 0.7 + Math.random());
      m.position.set(rec.x + (Math.random() - 0.5) * 0.4, rec.y + 0.4 + Math.random() * 0.6, rec.z + (Math.random() - 0.5) * 0.4);
      m.castShadow = true;
      this.fxGroup.add(m);
      this.debris.push({
        mesh: m, vx: dx * speed * 0.6 + (Math.random() - 0.5) * 8, vy: 2 + Math.random() * 5.5, vz: dz * speed * 0.6 + (Math.random() - 0.5) * 8,
        rx: (Math.random() - 0.5) * 22, ry: (Math.random() - 0.5) * 16, rz: (Math.random() - 0.5) * 22, bounces: 0,
      });
    }
  }

  // ---- Shearing a PGE pole: stump, falling pole with its crossarm, dropped spans, live 12.4 kV on the ground ----
  _shearPowerPole(rec, dx, dz, speed) {
    const world = this.world;
    const ends = world.dropWireSpans(rec);
    const pole = world.detachProp(rec);

    const stump = new THREE.Group();
    stump.position.set(rec.x, rec.y, rec.z);
    const base = new THREE.Mesh(this._fxGeos.stump, this._fxMats.bark);
    base.castShadow = true;
    stump.add(base);
    for (let i = 0; i < 7; i++) {
      // Torn fibres stand longest on the side the pole broke away from
      const a = (i / 7) * Math.PI * 2;
      const away = -(Math.cos(a) * dx + Math.sin(a) * dz);
      const spike = new THREE.Mesh(this._fxGeos.spike, this._fxMats.wood);
      spike.position.set(Math.cos(a) * 0.09, 0.45, Math.sin(a) * 0.09);
      spike.rotation.set(Math.sin(a) * 0.25, a, -Math.cos(a) * 0.25);
      spike.scale.set(1, 0.7 + Math.max(0, away) * 1.1, 1);
      stump.add(spike);
    }
    this.fxGroup.add(stump);
    this._spawnSplinters(rec, dx, dz, speed, 14);
    this.audio?.playWoodSnap?.();

    if (pole) {
      // The stump stays behind, so the falling part starts half a metre up
      for (const part of pole.children) {
        const geo = part.geometry;
        if (!geo.boundingBox) geo.computeBoundingBox();
        if (geo.boundingBox.min.y > 0.5) continue;
        part.getMatrixAt(0, this._tmpMat || (this._tmpMat = new THREE.Matrix4()));
        if (this._tmpMat.elements[13] > 0.5) continue; // crossarm and transformer hang far above
        const broken = geo.clone();
        const pos = broken.attributes.position;
        for (let i = 0; i < pos.count; i++) if (pos.getY(i) < 0.5) pos.setY(i, 0.5 + dentNoise(pos.getX(i) * 9, 0, pos.getZ(i) * 9) * 0.25);
        part.geometry = broken;
      }
      this.fxGroup.add(pole);
      this._topple(pole, dx, dz, 11.0, speed, 0.2, () => {
        this.cameraShake = Math.max(this.cameraShake, 0.4);
        this.audio?.playCrashImpact?.(0.5);
        const tip = { x: pole.position.x + dx * 10.4, z: pole.position.z + dz * 10.4 };
        this._dropLiveWires(rec, tip, ends);
      });
    } else {
      this._dropLiveWires(rec, { x: rec.x + dx * 8, z: rec.z + dz * 8 }, ends);
    }
    // The primary faults the instant the insulators go
    const top = new THREE.Vector3(rec.x, rec.y + 9.8, rec.z);
    this._flashArc(top, 1);
    this._spawnSparks(top, 26, this._fxMats.arcSpark, 1.1);
  }

  _dropLiveWires(rec, tip, ends) {
    const world = this.world;
    const ground = (x, z) => world.sampleHeight(x, z) + 0.05;
    const live = [[tip.x, tip.z]];
    for (const end of ends) {
      // Each conductor hangs from the next pole, meets the street short of the break and snakes on to the fallen crossarm
      for (let w = 0; w < 3; w++) {
        const pts = [];
        const touch = 0.3 + w * 0.06;
        for (let i = 0; i <= 26; i++) {
          const t = i / 26;
          const sway = Math.sin(t * 17 + w * 2.1) * 0.55 * smoothstep(touch, touch + 0.2, t) * (1 - t * 0.5);
          const nx = -(tip.z - end.z);
          const nz = tip.x - end.x;
          const nl = Math.hypot(nx, nz) || 1;
          const off = sway + (w - 1) * (0.85 - 0.4 * t);
          const x = end.x + (tip.x - end.x) * t + (nx / nl) * off;
          const z = end.z + (tip.z - end.z) * t + (nz / nl) * off;
          const g = ground(x, z);
          const hang = t < touch ? Math.pow(1 - t / touch, 1.7) : 0;
          pts.push(new THREE.Vector3(x, g + (end.y - g) * hang, z));
        }
        const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), this._fxMats.wire);
        this.fxGroup.add(line);
        if (w === 1) live.push([pts[Math.ceil(touch * 26) + 1].x, pts[Math.ceil(touch * 26) + 1].z]);
      }
    }
    for (const [x, z] of live) {
      const pos = new THREE.Vector3(x, ground(x, z), z);
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: this._arcTex, color: new THREE.Color(3.5, 4.5, 7), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      }));
      sprite.position.copy(pos).y += 0.25;
      const bolt = new THREE.LineSegments(
        new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(10 * 6), 3)), this._fxMats.arcLine
      );
      bolt.frustumCulled = false;
      bolt.position.copy(pos);
      this.fxGroup.add(sprite, bolt);
      this.arcs.push({ pos, sprite, bolt, life: 20, burst: 0.25, next: 0 });
    }
  }

  _flashArc(pos, level) {
    this.arcFlash = Math.max(this.arcFlash, level);
    this.arcPos.copy(pos);
    const ear = this.engine9.pos.distanceTo(pos);
    this.audio?.playElectricArc?.(level * clamp(1 - ear / 90, 0, 1));
    if (!this._arcGlow) {
      this._arcGlow = new THREE.Sprite(new THREE.SpriteMaterial({
        map: this._arcTex, color: new THREE.Color(5, 7, 11), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      }));
      this.fxGroup.add(this._arcGlow);
    }
    this._arcGlow.position.copy(pos);
  }

  _updateArcs(dt) {
    for (let i = this.arcs.length - 1; i >= 0; i--) {
      const a = this.arcs[i];
      a.life -= dt;
      a.burst -= dt;
      a.next -= dt;
      if (a.life <= 0) {
        // Recloser locks out: the line is dead
        this.fxGroup.remove(a.sprite, a.bolt);
        a.sprite.material.dispose();
        a.bolt.geometry.dispose();
        this.arcs.splice(i, 1);
        continue;
      }
      if (a.next <= 0) {
        a.burst = 0.12 + Math.random() * 0.35;
        a.next = a.burst + 0.15 + Math.random() * (1.2 + (20 - a.life) * 0.12);
        this._flashArc(a.pos, 0.45 + Math.random() * 0.3);
        this._spawnSparks(a.pos, 7, this._fxMats.arcSpark, 0.55);
      }
      const on = a.burst > 0 && Math.random() > 0.2;
      a.sprite.visible = on;
      a.bolt.visible = on;
      if (!on) continue;
      a.sprite.scale.setScalar(0.9 + Math.random() * 1.6);
      const arr = a.bolt.geometry.attributes.position.array;
      for (let b = 0, o = 0; b < 2; b++) {
        let x = 0;
        let y = 0.03;
        let z = 0;
        for (let k = 0; k < 5; k++) {
          arr[o++] = x; arr[o++] = y; arr[o++] = z;
          x += (Math.random() - 0.5) * 0.55;
          y = Math.max(0.02, y + (Math.random() - 0.35) * 0.3);
          z += (Math.random() - 0.5) * 0.55;
          arr[o++] = x; arr[o++] = y; arr[o++] = z;
        }
      }
      a.bolt.geometry.attributes.position.needsUpdate = true;
    }

    this.arcFlash = Math.max(0, this.arcFlash - dt * 3.2);
    if (this._arcGlow) {
      this._arcGlow.visible = this.arcFlash > 0.02;
      this._arcGlow.scale.setScalar(1.5 + this.arcFlash * 9 * (0.7 + Math.random() * 0.3));
      this._arcGlow.material.opacity = Math.min(1, this.arcFlash * 1.5);
    }
    const e9 = this.engine9;
    if (this.arcFlash > 0.02 || !e9.stalled) {
      this.fxLight.color.setHex(0x9cc4ff);
      this.fxLight.intensity = this.arcFlash * 950 * (0.6 + Math.random() * 0.4);
      this.fxLight.position.copy(this.arcPos).y += 0.7;
    } else {
      this.fxLight.color.setHex(0xff7a24);
      this.fxLight.intensity = (this.world.isNight ? 34 : 16) * (0.8 + Math.random() * 0.4);
      e9.fireGroup.getWorldPosition(this.fxLight.position).y += 1.2;
    }
  }

  // ---- Engine 9 against other vehicles: circles along both bodies instead of one big one around each centre ----
  _rigContact(x, z, yaw, spec) {
    const e9 = this.engine9;
    const len = spec?.len ?? 4.8;
    const r = (spec?.w ?? 1.95) * 0.5;
    if (Math.hypot(x - e9.pos.x, z - e9.pos.z) > RIG_HALF_L + len * 0.5 + 0.5) return null;
    const n = Math.max(2, Math.round(len / (r * 1.7)));
    let best = null;
    for (const off of RIG_CIRCLES) {
      const ax = e9.pos.x - Math.sin(e9.yaw) * off;
      const az = e9.pos.z - Math.cos(e9.yaw) * off;
      for (let k = 0; k < n; k++) {
        const o = (k / (n - 1) - 0.5) * (len - 2 * r);
        const dx = x - Math.sin(yaw) * o - ax;
        const dz = z - Math.cos(yaw) * o - az;
        const d = Math.hypot(dx, dz) || 1e-3;
        const overlap = RIG_CIRCLE_R + r - d;
        if (overlap > 0 && (!best || overlap > best.overlap)) best = { nx: dx / d, nz: dz / d, overlap, off };
      }
    }
    return best;
  }

  /** One contact between Engine 9 and a vehicle. body: { vx, vz } of the struck one. Returns whether it counted as a crash. */
  _crashInto(state, root, spec, vx, vz) {
    const e9 = this.engine9;
    const c = this._rigContact(root.position.x, root.position.z, root.rotation.y, spec);
    if (!c) return false;
    root.position.x += c.nx * c.overlap * 0.85;
    root.position.z += c.nz * c.overlap * 0.85;
    e9.pos.x -= c.nx * c.overlap * 0.15;
    e9.pos.z -= c.nz * c.overlap * 0.15;
    const fx = -Math.sin(e9.yaw);
    const fz = -Math.cos(e9.yaw);
    const rx = fx * e9.speed - vx;
    const rz = fz * e9.speed - vz;
    const closing = rx * c.nx + rz * c.nz; // m/s along the contact: sliding past is no crash
    if (closing < -0.5) return false;
    const rel = Math.max(closing, Math.hypot(rx, rz) * 0.35);
    if (rel < 1.6 || (state.hitCd || 0) > 0) return false;
    state.hitCd = 1.2; // shoving a wreck along is one crash, not ten
    const mass = spec.massKg ?? 1850;
    const rigid = spec.rigidity ?? 1.0;
    const before = state.damage || 0;
    this._applyVehicleCrashDamage(state, root, spec, rel, c.nx, c.nz);
    e9.speed *= 1 - (1 - clamp(RIG_MASS_KG / (RIG_MASS_KG + mass * rigid * 1.15), 0.32, 0.92)) * clamp(Math.abs(fx * c.nx + fz * c.nz), 0.15, 1);
    const loss = Math.min(60, rel * (mass / 2800) * rigid);
    const lat = Math.cos(e9.yaw) * c.nx - Math.sin(e9.yaw) * c.nz;
    const broke = this._damageEngine9(loss, { normalSpeed: rel * clamp(mass / 6000, 0.35, 1), front: c.off > 2, side: Math.abs(lat) < 0.3 ? 0 : Math.sign(lat) });
    this._hitFx(0.28 + rel / 17, this._tmpHit.set(e9.pos.x + fx * c.off + c.nx * RIG_CIRCLE_R, e9.pos.y + 0.9, e9.pos.z + fz * c.off + c.nz * RIG_CIRCLE_R), 8);
    const value = mass * (spec.group === "civic" ? 42 : 22);
    this._logIncident("vehicle", spec.isBus
      ? "Collided with a TriMet bus, 6 riders injured, AMR requested"
      : `Struck a ${spec.label || "vehicle"}, stage ${state.crashStage} damage`, {
      hullLoss: loss, cost: (((state.damage || 0) - before) / 100) * value, broke, severity: spec.isBus && state.mciTriggered ? "critical" : null,
    });
    return true;
  }

  _slideCrashed(state, root, dt) {
    const spd = Math.hypot(state.vx || 0, state.vz || 0);
    if (spd > 0.12 || Math.abs(state.angVel || 0) > 0.05) {
      root.position.x += (state.vx || 0) * dt;
      root.position.z += (state.vz || 0) * dt;
      root.rotation.y += (state.angVel || 0) * dt;
      root.rotation.x = state.crashPitch || 0;
      root.rotation.z = state.crashRoll || 0;
      this.world.resolveBuildingCollision(root.position, 1.6);
      root.position.y = this.world.sampleDriveHeight(root.position.x, root.position.z);
      const damp = Math.exp(-3.15 * dt);
      state.vx *= damp;
      state.vz *= damp;
      state.angVel *= Math.exp(-2.7 * dt);
    }
    if (state.crashStage >= 1 && !state.burning && Math.random() < dt * 2.2) {
      this._spawnSmokePuff(this._tmpHit.copy(root.position).setY(root.position.y + 1.2), state.crashStage >= 2);
    }
  }

  // A parked car leaves its instanced batch the moment the rig touches it
  _wakeParkedCar(rec) {
    const group = this.world.detachProp(rec);
    if (!group) return;
    // Batch matrices hold the car's own heading. Crash physics wants it on the root
    const holder = new THREE.Group();
    holder.position.copy(group.position);
    holder.rotation.y = rec.yaw;
    group.position.set(0, 0, 0);
    group.rotation.y = -rec.yaw;
    holder.add(group);
    this.fxGroup.add(holder);
    this.looseCars.push({ holder, spec: FLEET_SPECS[rec.fleetId], crashed: false });
  }

  _checkPedestrians(dt, speedAbs) {
    const e9 = this.engine9;
    for (const p of this.world.pedestrians) {
      if (p.nearCd > 0) p.nearCd -= dt;
      if (p.down || speedAbs < 1.5) continue;
      if (Math.abs(p.pos.x - e9.pos.x) > 9 || Math.abs(p.pos.z - e9.pos.z) > 9) continue;
      const q = this._toRig(p.pos.x, p.pos.z);
      const gapL = Math.abs(q.along) - RIG_HALF_L;
      const gapW = Math.abs(q.lat) - RIG_HALF_W;
      if (gapL < 0.25 && gapW < 0.25) {
        const dir = Math.sign(e9.speed);
        const out = Math.sign(q.lat || 1);
        p.down = {
          t: 0, lift: 0, vy: 1.5 + speedAbs * 0.12,
          vx: -Math.sin(e9.yaw) * e9.speed * 0.75 + Math.cos(e9.yaw) * out * 2.5,
          vz: -Math.cos(e9.yaw) * e9.speed * 0.75 - Math.sin(e9.yaw) * out * 2.5,
        };
        p.yaw = e9.yaw + (dir > 0 ? 0 : Math.PI);
        p.nearCd = 25;
        e9.speed *= 0.97;
        this._hitFx(0.2, this._tmpHit.copy(p.pos), 0);
        this._logIncident("pedestrian", "Pedestrian struck, AMR requested Code 3", { cost: 40000 + speedAbs * 14000, severity: "critical" });
      } else if (speedAbs > 5 && gapL < 1.8 && gapW < 1.5 && !(p.nearCd > 0)) {
        p.nearCd = 12;
        this._logIncident("near-miss", `Pedestrian near-miss at ${Math.round(speedAbs * 2.237)} mph`, { severity: "moderate" });
      }
    }
  }

  // ---- Engine 9 against walls: nose, middle and tail each meet the footprint on their own ----
  _collideBuildings() {
    const e9 = this.engine9;
    let hitOff = null;
    const normal = this._tmpPush;
    const sumN = this._tmpRight.set(0, 0, 0);
    for (const off of [3.35, 0, -3.35]) {
      const fx = -Math.sin(e9.yaw);
      const fz = -Math.cos(e9.yaw);
      const p = this._tmpHit.set(e9.pos.x + fx * off, 0, e9.pos.z + fz * off);
      const x0 = p.x;
      const z0 = p.z;
      if (!this.world.resolveBuildingCollision(p, 1.35, normal)) continue;
      const px = p.x - x0;
      const pz = p.z - z0;
      e9.pos.x += px;
      e9.pos.z += pz;
      // A push on one end also turns the rig along the wall
      if (off) e9.yaw -= clamp((px * Math.cos(e9.yaw) - pz * Math.sin(e9.yaw)) / off, -0.06, 0.06) * 0.6;
      sumN.add(normal);
      if (hitOff === null || Math.sign(off) === Math.sign(e9.speed)) hitOff = off;
    }
    if (hitOff === null || sumN.lengthSq() < 1e-6) return;
    sumN.normalize();
    const fx = -Math.sin(e9.yaw);
    const fz = -Math.cos(e9.yaw);
    const into = -(fx * sumN.x + fz * sumN.z) * e9.speed; // m/s straight into the wall
    if (into <= 0.05) return;
    const square = clamp(into / Math.max(Math.abs(e9.speed), 1e-3), 0, 1);
    const point = new THREE.Vector3(e9.pos.x + fx * hitOff - sumN.x * 1.35, e9.pos.y + 1.0, e9.pos.z + fz * hitOff - sumN.z * 1.35);
    if (square > 0.6) e9.speed *= -0.2;
    else e9.speed *= 1 - square * 0.5;
    if (into < 1.6) {
      if (square <= 0.6 && Math.abs(e9.speed) > 3 && Math.random() < 0.35) this._spawnSparks(point, 2, this._fxMats.spark, 0.5);
      return;
    }
    if (e9.impactCooldown > 0) return;
    e9.impactCooldown = 0.5;
    const loss = into * 2.5;
    const lat = -(Math.cos(e9.yaw) * sumN.x - Math.sin(e9.yaw) * sumN.z);
    const broke = this._damageEngine9(loss, { normalSpeed: into, front: hitOff > 0, side: Math.abs(lat) < 0.25 ? 0 : Math.sign(lat) });
    this._hitFx(0.25 + into / 15, point, 18);
    if (into > 7.5) this._spawnDetachedDebris(point, sumN.x * 5, sumN.z * 5, 0xb91c1c, 3);
    this._logIncident("building", `${hitOff > 0 ? "Nose" : hitOff < 0 ? "Tailboard" : "Side"} into a building at ${Math.round(into * 2.237)} mph`, {
      hullLoss: loss, cost: 1800 + into * into * 260, broke,
    });
  }

  _updateFallingProps(dt) {
    for (let i = this.fallers.length - 1; i >= 0; i--) {
      const f = this.fallers[i];
      f.vel += ((1.5 * 9.81) / f.height) * Math.sin(f.angle) * dt;
      f.angle += f.vel * dt;
      const damp = Math.exp(-2.4 * dt);
      f.group.position.x += f.slideX * dt;
      f.group.position.z += f.slideZ * dt;
      f.slideX *= damp;
      f.slideZ *= damp;
      if (f.angle >= f.stop) {
        f.angle = f.stop;
        if (!f.landed) {
          f.landed = true;
          f.onLand?.();
        }
        if (f.vel < 0.35) {
          f.group.quaternion.setFromAxisAngle(f.axis, f.angle);
          this.fallers.splice(i, 1);
          continue;
        }
        f.vel *= -0.2;
      }
      f.group.quaternion.setFromAxisAngle(f.axis, f.angle);
    }
    for (let i = this.tumblers.length - 1; i >= 0; i--) {
      const t = this.tumblers[i];
      const p = t.group.position;
      t.vy -= 14 * dt;
      p.x += t.vx * dt;
      p.y += t.vy * dt;
      p.z += t.vz * dt;
      t.group.rotateOnWorldAxis(t.axis, t.spin * dt);
      const gy = this.world.sampleHeight(p.x, p.z) + 0.25;
      if (p.y > gy) continue;
      p.y = gy;
      t.vy = Math.abs(t.vy) * 0.3;
      t.vx *= 0.6;
      t.vz *= 0.6;
      t.spin *= 0.5;
      if (Math.hypot(t.vx, t.vz) < 0.5) {
        // Comes to rest on its side
        t.group.quaternion.setFromAxisAngle(t.axis.setY(0).normalize(), Math.PI / 2);
        this.tumblers.splice(i, 1);
      }
    }
  }

  _updateDestructionFX(dt, time) {
    // Sparks
    for (let i = this.sparks.length - 1; i >= 0; i--) {
      const s = this.sparks[i];
      s.life -= dt;
      if (s.life <= 0) {
        this.fxGroup.remove(s.mesh);
        this.sparks.splice(i, 1);
        continue;
      }
      s.vy -= 18 * dt;
      s.mesh.position.x += s.vx * dt;
      s.mesh.position.y += s.vy * dt;
      s.mesh.position.z += s.vz * dt;
      s.mesh.rotation.x += 10 * dt;
    }

    // Detached tumbling vehicle panels (doors, hoods, bumpers)
    for (let i = 0; i < this.debris.length; i++) {
      const d = this.debris[i];
      if (d.bounces >= 3) continue;
      d.vy -= 16 * dt;
      d.mesh.position.x += d.vx * dt;
      d.mesh.position.y += d.vy * dt;
      d.mesh.position.z += d.vz * dt;
      d.mesh.rotation.x += d.rx * dt;
      d.mesh.rotation.y += d.ry * dt;
      d.mesh.rotation.z += d.rz * dt;
      const gy = this.world.sampleDriveHeight(d.mesh.position.x, d.mesh.position.z) + 0.08;
      if (d.mesh.position.y <= gy) {
        d.mesh.position.y = gy;
        d.vy = Math.abs(d.vy) * 0.35;
        d.vx *= 0.55;
        d.vz *= 0.55;
        d.rx *= 0.45;
        d.ry *= 0.45;
        d.rz *= 0.45;
        d.bounces++;
      }
    }

    // Smoke & radiator steam puffs
    for (let i = this.smokePuffs.length - 1; i >= 0; i--) {
      const p = this.smokePuffs[i];
      p.age += dt;
      if (p.age >= p.maxAge) {
        this.fxGroup.remove(p.mesh);
        p.mesh.material.dispose();
        this.smokePuffs.splice(i, 1);
        continue;
      }
      p.mesh.position.x += p.vx * dt;
      p.mesh.position.y += p.vy * dt;
      p.mesh.position.z += p.vz * dt;
      const k = p.age / p.maxAge;
      p.mesh.scale.setScalar(0.8 + k * 3.2);
      p.mesh.material.opacity = p.density * Math.min(1, k * 8) * (1 - k);
      p.mesh.material.rotation += p.spin * dt;
    }

    // Active engine fires on Stage-3 wrecked vehicles
    for (const cf of this.crashFires) {
      this._animateFlames(cf.group, time + cf.target.position.x);
      cf.smokeAcc += dt;
      if (cf.smokeAcc >= 0.28) {
        cf.smokeAcc = 0;
        const wp = new THREE.Vector3();
        cf.group.getWorldPosition(wp);
        wp.y += 1.3;
        this._spawnSmokePuff(wp, true);
      }
    }

    // 12 m Hydrant Geysers
    for (const g of this.hydrantGeysers) {
      const pulse = 0.92 + Math.sin(time * 18) * 0.1;
      g.jet.scale.set(pulse, 1.0 + Math.sin(time * 12) * 0.06, pulse);
      g.jet.rotation.y += dt * 4.5;
      g.mist.rotation.y -= dt * 2.0;
      g.mist.scale.setScalar(1.8 + Math.sin(time * 9) * 0.25);
    }

    this._updateFallingProps(dt);
    this._updateArcs(dt);

    // Frantic walking injured bus passengers
    for (const bc of this.busCasualties) {
      if (!bc.frantic) continue;
      bc.group.position.x = bc.baseX + Math.sin(time * 2.2 + bc.phase) * 0.9;
      bc.group.position.z = bc.baseZ + Math.cos(time * 1.8 + bc.phase) * 0.9;
      bc.group.rotation.y = time * 1.4 + bc.phase;
    }
  }

  // Steam, smoke, rim sparks and the engine fire, for as long as the rig stays wounded
  _updateEngine9Wounds(dt, time, speedAbs) {
    const e9 = this.engine9;
    const hull = this.hull;
    const fx = -Math.sin(e9.yaw);
    const fz = -Math.cos(e9.yaw);
    const nose = 4.55 - e9.crumple * 0.8;
    if (hull <= HULL_STEAM || e9.fireHeat >= 35) {
      e9.steamTimer -= dt;
      if (e9.steamTimer <= 0) {
        e9.steamTimer = hull <= 30 ? 0.085 : 0.14;
        e9.puffs = (e9.puffs || 0) + 1;
        this._tmpHit.set(e9.pos.x + fx * nose, e9.pos.y + 1.15, e9.pos.z + fz * nose);
        // White coolant steam throughout. The darker the hood smoke, the closer the engine is to dying
        this._spawnSmokePuff(this._tmpHit, e9.stalled || e9.puffs % (hull <= 40 ? 2 : 4) === 0);
      }
    }
    if (speedAbs > 1.8 && (e9.tires.front || e9.tires.rear)) {
      e9.rimTimer -= dt;
      if (e9.rimTimer <= 0) {
        e9.rimTimer = 0.05;
        for (const [axle, off] of [["front", 2.65], ["rear", -2.5]]) {
          const side = e9.tires[axle];
          if (!side) continue;
          this._tmpHit.set(
            e9.pos.x + fx * off + Math.cos(e9.yaw) * side * 1.15,
            e9.pos.y + 0.08,
            e9.pos.z + fz * off - Math.sin(e9.yaw) * side * 1.15
          );
          this._spawnSparks(this._tmpHit, speedAbs > 7 ? 3 : 1, this._fxMats.spark, 0.32);
        }
      }
    }
    if (e9.stalled) {
      this._animateFlames(e9.fireGroup, time);
      if (this.hull > 0) {
        // Nobody puts an engine-bay fire out from the driver's seat: about 40 s from stall to total loss
        e9.damage = Math.min(100, e9.damage + dt * 0.25);
        if (this.hull <= 0) this._logIncident("apparatus", "Engine 9 burned out, TOTALED", { cost: RIG_VALUE_USD, severity: "critical" });
        this._syncEngine9DamageLook();
      }
    }
  }

  getEngine9ExitPosition() {
    const e9 = this.engine9;
    const lx = -Math.cos(e9.yaw) * 2.4;
    const lz = Math.sin(e9.yaw) * 2.4;
    const px = e9.pos.x + lx;
    const pz = e9.pos.z + lz;
    return new THREE.Vector3(px, this.world.sampleHeight(px, pz), pz);
  }

  getDeckGunNozzle() {
    const e9 = this.engine9;
    const origin = new THREE.Vector3(0, 3.25, -1.2).applyAxisAngle(new THREE.Vector3(0, 1, 0), e9.yaw).add(e9.pos);
    const dir = new THREE.Vector3(-Math.sin(e9.yaw), 0.14, -Math.cos(e9.yaw)).normalize();
    return { origin, dir };
  }

  update(dt, time, isDriving, input, activeFire = null, focusPos = null) {
    const e9 = this.engine9;
    e9.impactCooldown = Math.max(0, (e9.impactCooldown || 0) - dt);
    const cullRef = focusPos || e9.pos;

    // 1. Update Engine 9 driving physics
    let throttle = 0;
    let steerInput = 0;
    let braking = false;
    if (isDriving && input) {
      throttle = clamp(input.throttle ?? 0, -1, 1);
      steerInput = clamp(input.steer ?? 0, -1, 1);
      braking = Boolean(input.brake);
    }
    const flats = (e9.tires.front ? 1 : 0) + (e9.tires.rear ? 1 : 0);
    const topSpeed = [26.5, 12.5, 7.0][flats];
    if (e9.stalled) throttle = 0;

    const prevSpeed = e9.speed;
    if (isDriving) {
      if (braking) {
        const decel = 14.0 * dt;
        e9.speed = Math.abs(e9.speed) <= decel ? 0 : e9.speed - Math.sign(e9.speed) * decel;
      } else if (throttle > 0.05) {
        if (e9.speed < -0.5) e9.speed = Math.min(0, e9.speed + 12.0 * dt);
        else e9.speed = e9.speed > topSpeed ? e9.speed - 5.0 * dt : Math.min(topSpeed, e9.speed + 6.4 * throttle * dt);
      } else if (throttle < -0.05) {
        if (e9.speed > 0.5) e9.speed = Math.max(0, e9.speed - 12.0 * dt);
        else e9.speed = Math.max(-8.5, e9.speed + 5.2 * throttle * dt);
      } else {
        const drag = (2.8 + flats * 1.6) * dt;
        e9.speed = Math.abs(e9.speed) <= drag ? 0 : e9.speed - Math.sign(e9.speed) * drag;
      }
    } else {
      const drag = 8.0 * dt;
      e9.speed = Math.abs(e9.speed) <= drag ? 0 : e9.speed - Math.sign(e9.speed) * drag;
    }

    const speedAbs = Math.abs(e9.speed);
    const maxSteer = 0.56 / (1 + speedAbs * 0.045);
    // A flat drags the nose towards its own side
    const pull = -(e9.tires.front * 0.055 + e9.tires.rear * 0.02) * clamp(speedAbs / 6, 0, 1);
    const targetSteer = -steerInput * maxSteer + pull;
    e9.steer += (targetSteer - e9.steer) * Math.min(1, dt * 7.5);

    // Smoothly turn the 3D Pierce steering wheel inside the cockpit!
    if (e9.steeringWheelPivot) {
      e9.steeringWheelPivot.rotation.z = e9.steer * 4.5;
    }
    if (e9.glbSteeringWheelNode) {
      e9.glbSteeringWheelNode.rotation.z = e9.steer * 4.5;
    }
    if (e9.cabDomeLight) {
      e9.cabDomeLight.intensity = this.world.isNight ? 3.8 : 1.1;
    }

    if (speedAbs > 0.05) {
      const wheelbase = 5.25;
      const yawRate = (e9.speed / wheelbase) * Math.tan(e9.steer);
      e9.yaw += yawRate * dt;

      const fx = -Math.sin(e9.yaw);
      const fz = -Math.cos(e9.yaw);
      e9.pos.x = clamp(e9.pos.x + fx * e9.speed * dt, -1150, 1150);
      e9.pos.z = clamp(e9.pos.z + fz * e9.speed * dt, -1150, 1150);

      this._collideBuildings();
      this._collideStreetProps(speedAbs);

      for (const w of e9.wheels) {
        w.rotation.x -= (e9.speed * dt) / 0.52;
      }
    }

    // Engine 9 radiant heat damage & blown tire if parked inside an active fire
    if (activeFire && !activeFire.extinguished && activeFire.pos) {
      const dFire = e9.pos.distanceTo(activeFire.pos);
      if (dFire < 9.5 && activeFire.intensity > 0.2) {
        e9.fireHeat = Math.min(100, (e9.fireHeat || 0) + dt * 11 * activeFire.intensity);
        if (e9.fireHeat > 45 && !e9.tires.front) {
          const broke = [];
          this._blowTire("front", this._toRig(activeFire.pos.x, activeFire.pos.z).lat < 0 ? -1 : 1, broke);
          this._syncEngine9DamageLook();
          this._logIncident("heat", "Parked too close to the fire", { cost: 1900, broke });
        }
      }
    }
    this._checkPedestrians(dt, speedAbs);
    this._updateEngine9Wounds(dt, time, speedAbs);

    const targetY = this.world.sampleDriveHeight(e9.pos.x, e9.pos.z);
    e9.pos.y += (targetY - e9.pos.y) * Math.min(1, dt * 14);
    this.world.sampleNormal(e9.pos.x, e9.pos.z, 2.4, this._tmpNormal);
    this._tmpFwd.set(-Math.sin(e9.yaw), 0, -Math.cos(e9.yaw));
    this._tmpRight.set(Math.cos(e9.yaw), 0, -Math.sin(e9.yaw));
    const goalSlopePitch = Math.asin(clamp(this._tmpNormal.dot(this._tmpFwd), -0.35, 0.35));
    const goalSlopeRoll = -Math.asin(clamp(this._tmpNormal.dot(this._tmpRight), -0.35, 0.35));
    e9.slopePitch += (goalSlopePitch - e9.slopePitch) * Math.min(1, dt * 8);
    e9.slopeRoll += (goalSlopeRoll - e9.slopeRoll) * Math.min(1, dt * 8);

    const accel = (e9.speed - prevSpeed) / Math.max(dt, 1e-3);
    const goalPitch = clamp(-accel * 0.0045, -0.04, 0.03);
    const latAccel = (e9.speed * e9.speed / 5.25) * Math.tan(e9.steer);
    const goalRoll = clamp(-latAccel * 0.009, -0.055, 0.055);
    e9.pitch += (goalPitch - e9.pitch) * Math.min(1, dt * 7);
    e9.roll += (goalRoll - e9.roll) * Math.min(1, dt * 7);

    e9.root.position.copy(e9.pos);
    e9.root.rotation.set(0, e9.yaw, 0);
    // The rim hops once per turn of the wheel
    const hop = flats && speedAbs > 0.5 ? Math.sin(time * speedAbs * 2.4) * 0.007 * flats : 0;
    const ease = Math.min(1, dt * 9);
    e9.leanX = (e9.leanX || 0) + (e9.tirePitch - (e9.leanX || 0)) * ease;
    e9.leanZ = (e9.leanZ || 0) + (e9.tireRoll - (e9.leanZ || 0)) * ease;
    e9.bodyPivot.position.y += (-e9.tireDrop - e9.bodyPivot.position.y) * ease;
    e9.bodyPivot.rotation.set(e9.slopePitch + e9.pitch + e9.leanX + hop, 0, e9.slopeRoll + e9.roll + e9.leanZ + hop);
    e9.contactShadow.rotation.set(e9.slopePitch, 0, e9.slopeRoll);

    // Emergency LED strobes + wig-wag headlights
    const phase = Math.floor(time * 9.5) % 4;
    const leftFlash = e9.strobesOn && (phase === 0 || phase === 1);
    const rightFlash = e9.strobesOn && (phase === 2 || phase === 3);
    const doubleBlink = Math.sin(time * 38) > -0.2;
    // Chafed wiring: below 45 % hull the lamps drop out at random, and one side stays dark
    const failing = this.hull <= HULL_LIGHTS;
    const flicker = failing && Math.sin(time * 31.7) + Math.sin(time * 13.3) + Math.sin(time * 71.1) > 0.35 ? 0.06 : 1;
    const lampL = e9.stalled || (failing && e9.deadLight < 0) ? 0 : flicker;
    const lampR = e9.stalled || (failing && e9.deadLight > 0) ? 0 : flicker;

    if (e9.strobeLeftMat && e9.strobeRightMat) {
      // The lightbar has its own battery feed: it flickers, but outlives the engine
      const onL = leftFlash && doubleBlink ? flicker : 0;
      const onR = rightFlash && doubleBlink && !(failing && e9.deadLight > 0 && e9.stalled) ? flicker : 0;
      e9.strobeLeftMat.emissiveIntensity = 0.15 + onL * 9.0;
      e9.strobeRightMat.emissiveIntensity = 0.15 + onR * 7.0;
      e9.strobeLightL.intensity = onL * (this.world.isNight ? 36 : 14);
      e9.strobeLightR.intensity = onR * (this.world.isNight ? 28 : 11);
    }
    if (e9.wigWagL && e9.wigWagR) {
      const baseHl = this.world.isNight ? 4.6 : 0.9;
      e9.wigWagL.emissiveIntensity = lampL * (e9.strobesOn ? (phase < 2 ? 6.0 : 0.4) : baseHl);
      e9.wigWagR.emissiveIntensity = lampR * (e9.strobesOn ? (phase >= 2 ? 6.0 : 0.4) : baseHl);
      e9.wigWagL.color.setScalar(lampL ? 1 : 0.08);
      e9.wigWagR.color.setScalar(lampR ? 1 : 0.08);
    }

    this.audio?.setEngineRpm(isDriving ? Math.min(1, speedAbs / 24 + Math.abs(throttle) * 0.25) : 0.04, isDriving, e9.stalled);

    // 2. Update Live Portland Traffic + REAL SOLID-MASS VEHICLE CRASH PHYSICS!
    const code3Active = e9.strobesOn || e9.sirenOn;

    // 2A. Check Engine 9 <-> Staged Showcase Vehicles (solid collision + full crash physics + distance culling!)
    for (const slot of this.showcaseSlots.values()) {
      if (!slot.mounted || !slot.holder) continue;
      const dCull = Math.hypot(slot.holder.position.x - cullRef.x, slot.holder.position.z - cullRef.z);
      slot.holder.visible = dCull < 260;
      if (!slot.holder.visible && !slot.crashed) continue;
      const spec = FLEET_SPECS[slot.id] || {};
      if (slot.hitCd > 0) slot.hitCd -= dt;
      this._crashInto(slot, slot.holder, spec, slot.vx || 0, slot.vz || 0);
      if (slot.crashed) this._slideCrashed(slot, slot.holder, dt);
    }
    for (const car of this.looseCars) {
      car.holder.visible = Math.hypot(car.holder.position.x - cullRef.x, car.holder.position.z - cullRef.z) < 420;
      if (!car.holder.visible) continue;
      if (car.hitCd > 0) car.hitCd -= dt;
      this._crashInto(car, car.holder, car.spec, car.vx || 0, car.vz || 0);
      if (car.crashed) this._slideCrashed(car, car.holder, dt);
    }

      // 2B. Live Traffic Agents + Engine 9 <-> Traffic Crash Collisions + Distance Culling!
    for (let i = 0; i < this.trafficAgents.length; i++) {
      const a = this.trafficAgents[i];
      if (!a.mounted) continue;
      if (a.hitCd > 0) a.hitCd -= dt;
      const spec = FLEET_SPECS[a.id] || {};
      const curPos = a.root.position;
      const dCam = Math.hypot(curPos.x - cullRef.x, curPos.z - cullRef.z);
      a.root.visible = dCam < 320;

      const aV = a.crashed ? 0 : a.speed;
      this._crashInto(
        a, a.root, spec,
        a.crashed ? a.vx || 0 : -Math.sin(a.root.rotation.y) * aV,
        a.crashed ? a.vz || 0 : -Math.cos(a.root.rotation.y) * aV
      );
      if (a.crashed) {
        this._slideCrashed(a, a.root, dt);
        continue;
      }

      const lane = this.lanes[a.laneIdx];
      const dE9 = curPos.distanceTo(e9.pos);
      let targetSpeed = a.cruise;
      if (dE9 < 11) targetSpeed = 0;
      else if (code3Active && dE9 < 28) targetSpeed = a.cruise * 0.25;

      for (let j = 0; j < this.trafficAgents.length; j++) {
        if (i === j) continue;
        const b = this.trafficAgents[j];
        if (!b.mounted || b.laneIdx !== a.laneIdx) continue;
        if (b.crashed) {
          if (curPos.distanceTo(b.root.position) < 12) targetSpeed = 0;
          continue;
        }
        let gap = b.s - a.s;
        if (gap < 0) gap += lane.totalLen;
        if (gap > 0 && gap < 17) {
          targetSpeed = Math.min(targetSpeed, gap < 10 ? 0 : b.speed * 0.85);
        }
      }

      a.speed += (targetSpeed - a.speed) * Math.min(1, dt * 3.5);
      a.s = (a.s + a.speed * dt) % lane.totalLen;

      const pose = this._sampleLane(lane, a.s);
      const y = this.world.sampleDriveHeight(pose.x, pose.z);
      a.root.position.set(pose.x, y, pose.z);
      a.root.rotation.y = pose.yaw;

      if (a.speed > 0.05 && a.wheels.length > 0) {
        const dRot = (a.speed * dt) / 0.36;
        for (const w of a.wheels) w.rotation.x -= dRot;
      }

      if (a.strobeRed || a.strobeBlue) {
        const p = Math.floor(time * 7 + i) % 2;
        if (a.strobeRed) a.strobeRed.visible = p === 0;
        if (a.strobeBlue) a.strobeBlue.visible = p === 1;
      }
    }

    // 3. Tick all live crash sparks, tumbling detached doors/panels, engine fires, geysers, fallen trees & bus casualties!
    this._updateDestructionFX(dt, time);
  }
}
