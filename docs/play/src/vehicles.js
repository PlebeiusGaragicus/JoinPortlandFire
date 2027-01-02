import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { ARTERIAL_CORRIDORS } from "./world.js";

const DRACO_DECODER_URL = "https://www.gstatic.com/draco/versioned/decoders/1.5.7/";

const AIRBAG_NAMES = new Set(["Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]);
const WHEEL_NAMES = ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"];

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
  v15_trimet_walkin_bus: { label: "TriMet Line 14 Walk-In Bus", group: "civic", w: 2.59, h: 3.15, speed: 9.0, nativePaint: true },
  v15_ppb_interceptor: { label: "PPB Ford Interceptor", group: "civic", w: 2.15, h: 1.82, speed: 12.2, nativePaint: true, strobe: true },
  v15_ppb_sert_bearcat: { label: "PPB SERT BearCat G3", group: "civic", w: 2.42, h: 2.55, speed: 10.2, nativePaint: true, strobe: true },
  v15_mcso_sheriff_suv: { label: "MCSO Sheriff SUV", group: "civic", w: 2.08, h: 1.88, speed: 11.8, nativePaint: true, strobe: true },
  v15_federal_tactical_suv: { label: "Federal Tactical SUV", group: "civic", w: 2.06, h: 1.88, speed: 11.8, nativePaint: true, strobe: true },
  v15_pge_bucket_truck: { label: "PGE Utility Bucket Truck", group: "civic", w: 2.48, h: 3.25, speed: 9.4, nativePaint: true },
  v15_pbot_maintenance_truck: { label: "PBOT Maintenance Truck", group: "civic", w: 2.45, h: 2.95, speed: 9.6, nativePaint: true },
  v15_trimet_supervisor_suv: { label: "TriMet Supervisor SUV", group: "civic", w: 2.02, h: 1.82, speed: 11.4, nativePaint: true },
  v15_portland_garbage_truck: { label: "Portland Automated Refuse", group: "civic", w: 2.55, h: 3.35, speed: 8.6, nativePaint: true },

  v15_car_tesla_cybertruck: { label: "Tesla Cybertruck (30X Stainless)", group: "civilian", w: 2.03, h: 1.79, speed: 12.4, nativePaint: true, stainless: true },
  v15_car_tesla_modely: { label: "Tesla Model Y", group: "civilian", w: 1.92, h: 1.62, speed: 12.2, paints: ["tesla_ultra_red", "tesla_pearl_white", "tesla_deep_blue", "tesla_quicksilver", "tesla_stealth_grey", "tesla_solid_black"] },
  v15_car_tesla_cybercab: { label: "Tesla Cybercab (Champagne Gold)", group: "civilian", w: 1.88, h: 1.44, speed: 11.4, nativePaint: true, champagne: true },
  v15_car_subaru_outback: { label: "Subaru Outback", group: "civilian", w: 1.88, h: 1.72, speed: 11.4, paints: ["forest_green", "slate_blue", "pearl_white", "sage_green", "ruby_red", "sandstone_bronze"] },
  v15_car_toyota_prius: { label: "Toyota Prius", group: "civilian", w: 1.80, h: 1.45, speed: 11.5, paints: ["royal_blue", "pearl_white", "metallic_silver", "crimson", "obsidian_black"] },
  v15_car_honda_crv: { label: "Honda CR-V", group: "civilian", w: 1.90, h: 1.75, speed: 11.3, paints: ["ruby_red", "midnight_navy", "pearl_white", "charcoal_graphite", "forest_green"] },
  v15_car_rivian_r1s: { label: "Rivian R1S", group: "civilian", w: 2.04, h: 1.92, speed: 11.8, paints: ["forest_green", "burnt_copper", "pearl_white", "royal_blue", "charcoal_graphite"] },
  v15_car_ford_f150: { label: "Ford F-150", group: "civilian", w: 2.08, h: 1.98, speed: 11.5, paints: ["midnight_navy", "crimson", "pearl_white", "obsidian_black", "metallic_silver"] },
  v15_car_sprinter_van: { label: "Mercedes Sprinter Van", group: "civilian", w: 2.16, h: 2.68, speed: 10.4, paints: ["pearl_white", "metallic_silver", "charcoal_graphite", "midnight_navy"] },
};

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

export class AssetLoader {
  constructor() {
    this.draco = new DRACOLoader();
    this.draco.setDecoderPath(DRACO_DECODER_URL);
    this.draco.setDecoderConfig({ type: "js" });
    this.gltf = new GLTFLoader();
    this.gltf.setDRACOLoader(this.draco);
    this.cache = new Map();
  }

  async loadGLB(url) {
    if (this.cache.has(url)) return this.cache.get(url);
    const promise = new Promise((resolve) => {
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
    this.cache.set(url, promise);
    return promise;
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
    };
    this.engine9.root.name = "Playable_Pierce_Engine_9";
    this.engine9.root.add(this.engine9.bodyPivot);
    this.scene.add(this.engine9.root);

    const sp = this.world.heroPlacements.engine9_spawn;
    this.engine9.pos.set(sp.x, this.world.sampleDriveHeight(sp.x, sp.z), sp.z);
    // Station 9 Bay 1 opens West (-X) toward Chavez Blvd; normalize +/-90 deg spawn yaw so Engine 9 faces West cleanly
    this.engine9.yaw = Math.abs(Math.abs(sp.yaw_deg) - 90) < 5 && sp.x > -30 ? Math.PI * 0.5 : THREE.MathUtils.degToRad(sp.yaw_deg);
    this.engine9.root.position.copy(this.engine9.pos);
    this.engine9.root.rotation.y = this.engine9.yaw;

    this._buildEngine9EmergencyLights();
    this._mountEngine9Fallback();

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

    this._tmpNormal = new THREE.Vector3();
    this._tmpFwd = new THREE.Vector3();
    this._tmpRight = new THREE.Vector3();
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
    this.engine9.wigWagL = hlMatL;
    this.engine9.wigWagR = hlMatR;

    // Dynamic red & white/blue strobe point lights illuminating Station 9 apron & wet asphalt
    this.engine9.strobeLightL = new THREE.PointLight(0xff1e27, 18, 28, 1.8);
    this.engine9.strobeLightL.position.set(-0.9, 3.35, -3.15);
    this.engine9.strobeLightR = new THREE.PointLight(0x93c5fd, 14, 24, 1.8);
    this.engine9.strobeLightR.position.set(0.9, 3.35, -3.15);
    bp.add(this.engine9.strobeLightL, this.engine9.strobeLightR);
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
        if (o.material) {
          o.material.envMapIntensity = 1.25;
        }
      }
      if (o.name && /wheel/i.test(o.name)) {
        this.engine9.wheels.push(o);
      }
    });

    this.engine9.model = gltfScene;
    this.engine9.bodyPivot.add(gltfScene);
  }

  // ---- Vehicle Template Normalization & Clearcoat PBR Material Crafting ----
  registerFleetTemplate(id, rawScene) {
    if (!rawScene) return;
    const spec = FLEET_SPECS[id] || { label: id, group: "civilian", w: 1.95, h: 1.65, speed: 11.2 };

    // Hide airbags before measuring bounding box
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
        mat.envMapIntensity = 1.25;
        if (spec.stainless && mat.metalness > 0.4) {
          mat.metalness = 0.92;
          mat.roughness = 0.22;
          mat.envMapIntensity = 1.55;
        } else if (spec.champagne && mat.metalness > 0.35) {
          mat.metalness = 0.72;
          mat.roughness = 0.24;
          mat.envMapIntensity = 1.45;
        }
      }
    });

    wrapper.add(inner);
    this.templates.set(id, wrapper);
    this.fleetLoadedCount = this.templates.size;

    // Immediately upgrade showcase slot & live traffic slots!
    this._populateShowcaseSlot(id);
    this._upgradeTrafficWithTemplate(id);
  }

  _cloneVehicleInstance(id, paintIdx = 0) {
    const tpl = this.templates.get(id);
    const spec = FLEET_SPECS[id] || { w: 1.95, h: 1.65, speed: 11.0 };
    if (!tpl) return null;

    const clone = tpl.clone(true);
    const wheels = [];
    let strobeRed = null;
    let strobeBlue = null;

    // Optional clearcoat body paint variation for civilian fleet & Tesla Model Y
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
        const isBodyPart = /chassis|body|door|hood|trunk|bumper|fender|roof/i.test(o.name) ||
          (o.material.name && /paint|body|exterior/i.test(o.material.name));
        if (paintColor && isBodyPart && !/glass|window|chrome|tire|rubber|black|interior|light|trim/i.test(o.material.name || "")) {
          const m = o.material.clone();
          m.color.copy(paintColor);
          m.roughness = Math.min(m.roughness ?? 0.3, 0.24);
          m.metalness = Math.max(m.metalness ?? 0.2, 0.32);
          m.envMapIntensity = 1.35;
          o.material = m;
        }
      }
    });

    // Subtle crisp LED headlights & crimson taillights so traffic pops day and night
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

    return { mesh: clone, wheels, strobeRed, strobeBlue, spec };
  }

  // ---- Directional Right-Hand Traffic Lanes along Major Portland Corridors ----
  _buildDirectionalLanes() {
    const lanes = [];
    const offsetByHw = { primary: 3.3, secondary: 2.9, tertiary: 2.4, residential: 2.0 };
    const major = ARTERIAL_CORRIDORS.slice(0, 5); // Chavez, Hawthorne, Belmont, Division, Stark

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
          // Right-hand side of travel direction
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
    // Nose = -Z -> yaw = atan2(-dx, -dz)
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

    // Weight Chavez (lanes 0,1) and Hawthorne (lanes 2,3) heavily so traffic is lively right outside Station 9!
    const laneOrder = [0, 1, 2, 3, 0, 1, 2, 3, 4, 5, 6, 7, 0, 1, 2, 3, 4, 5, 0, 1, 2, 3, 6, 7, 8, 9, 0, 2];

    for (let i = 0; i < desiredIds.length; i++) {
      const laneIdx = laneOrder[i % laneOrder.length] % this.lanes.length;
      const lane = this.lanes[laneIdx];
      // Start near Station 9 / Hawthorne area along lane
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
    // [3] Emergency & Civic Fleet staged cleanly on open paved SE Chavez Blvd roadway (clear of poles/houses!)
    CIVIC_LINEUP_IDS.forEach((id, idx) => {
      const col = idx < 5 ? 0 : 1;
      const row = idx < 5 ? idx : idx - 5;
      const x = col === 0 ? -31.8 : -40.2;
      const z = 22.0 + row * 11.5;
      const yaw = col === 0 ? Math.PI * 0.22 : -Math.PI * 0.22;
      this.showcaseSlots.set(id, { id, x, z, yaw, group: "civic", paintIdx: idx, mounted: false });
    });

    // [4] Portland Civilian & Tesla Lineup staged cleanly along SE Hawthorne Blvd paved curb (facing South)
    CIVILIAN_LINEUP_IDS.forEach((id, idx) => {
      const x = -60.0 - idx * 6.8;
      const z = -153.5;
      const yaw = Math.PI * 0.85;
      this.showcaseSlots.set(id, { id, x, z, yaw, group: "civilian", paintIdx: idx, mounted: false });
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
    slot.mounted = true;
  }

  // ---- Engine 9 Controls & Driving Physics ----
  toggleStrobes() {
    this.engine9.strobesOn = !this.engine9.strobesOn;
    return this.engine9.strobesOn;
  }

  toggleSiren() {
    this.engine9.sirenOn = !this.engine9.sirenOn;
    if (this.engine9.sirenOn) this.engine9.strobesOn = true;
    this.audio?.setSiren(this.engine9.sirenOn);
    return this.engine9.sirenOn;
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
    e9.root.position.copy(e9.pos);
    e9.root.rotation.set(0, e9.yaw, 0);
    e9.bodyPivot.rotation.set(0, 0, 0);
  }

  getEngine9ExitPosition() {
    const e9 = this.engine9;
    // Left (driver) side of Engine 9: local -X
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

  update(dt, time, isDriving, input) {
    const e9 = this.engine9;

    // 1. Update Engine 9 driving physics
    let throttle = 0;
    let steerInput = 0;
    let braking = false;
    if (isDriving && input) {
      throttle = clamp(input.throttle ?? 0, -1, 1);
      steerInput = clamp(input.steer ?? 0, -1, 1);
      braking = Boolean(input.brake);
    }

    const prevSpeed = e9.speed;
    if (isDriving) {
      if (braking) {
        const decel = 14.0 * dt;
        e9.speed = Math.abs(e9.speed) <= decel ? 0 : e9.speed - Math.sign(e9.speed) * decel;
      } else if (throttle > 0.05) {
        if (e9.speed < -0.5) e9.speed = Math.min(0, e9.speed + 12.0 * dt);
        else e9.speed = Math.min(26.5, e9.speed + 6.4 * throttle * dt);
      } else if (throttle < -0.05) {
        if (e9.speed > 0.5) e9.speed = Math.max(0, e9.speed - 12.0 * dt);
        else e9.speed = Math.max(-8.5, e9.speed + 5.2 * throttle * dt);
      } else {
        // Rolling drag
        const drag = 2.8 * dt;
        e9.speed = Math.abs(e9.speed) <= drag ? 0 : e9.speed - Math.sign(e9.speed) * drag;
      }
    } else {
      // Parked damping
      const drag = 8.0 * dt;
      e9.speed = Math.abs(e9.speed) <= drag ? 0 : e9.speed - Math.sign(e9.speed) * drag;
    }

    // Speed-sensitive steering curve
    const speedAbs = Math.abs(e9.speed);
    const maxSteer = 0.56 / (1 + speedAbs * 0.045);
    const targetSteer = -steerInput * maxSteer;
    e9.steer += (targetSteer - e9.steer) * Math.min(1, dt * 7.5);

    if (speedAbs > 0.05) {
      const wheelbase = 5.25;
      const yawRate = (e9.speed / wheelbase) * Math.tan(e9.steer);
      e9.yaw += yawRate * dt;

      // Forward is local -Z
      const fx = -Math.sin(e9.yaw);
      const fz = -Math.cos(e9.yaw);
      e9.pos.x = clamp(e9.pos.x + fx * e9.speed * dt, -1150, 1150);
      e9.pos.z = clamp(e9.pos.z + fz * e9.speed * dt, -1150, 1150);

      // Building collision bounce
      if (this.world.resolveBuildingCollision(e9.pos, 2.2)) {
        e9.speed *= -0.25;
      }

      // Spin Engine 9 wheels
      for (const w of e9.wheels) {
        w.rotation.x -= (e9.speed * dt) / 0.52;
      }
    }

    // Smooth terrain height & slope alignment
    const targetY = this.world.sampleDriveHeight(e9.pos.x, e9.pos.z);
    e9.pos.y += (targetY - e9.pos.y) * Math.min(1, dt * 14);
    this.world.sampleNormal(e9.pos.x, e9.pos.z, 2.4, this._tmpNormal);
    this._tmpFwd.set(-Math.sin(e9.yaw), 0, -Math.cos(e9.yaw));
    this._tmpRight.set(Math.cos(e9.yaw), 0, -Math.sin(e9.yaw));
    const goalSlopePitch = Math.asin(clamp(this._tmpNormal.dot(this._tmpFwd), -0.35, 0.35));
    const goalSlopeRoll = -Math.asin(clamp(this._tmpNormal.dot(this._tmpRight), -0.35, 0.35));
    e9.slopePitch += (goalSlopePitch - e9.slopePitch) * Math.min(1, dt * 8);
    e9.slopeRoll += (goalSlopeRoll - e9.slopeRoll) * Math.min(1, dt * 8);

    // Suspension dive/squat + cornering roll
    const accel = (e9.speed - prevSpeed) / Math.max(dt, 1e-3);
    const goalPitch = clamp(-accel * 0.0045, -0.04, 0.03);
    const latAccel = (e9.speed * e9.speed / 5.25) * Math.tan(e9.steer);
    const goalRoll = clamp(-latAccel * 0.009, -0.055, 0.055);
    e9.pitch += (goalPitch - e9.pitch) * Math.min(1, dt * 7);
    e9.roll += (goalRoll - e9.roll) * Math.min(1, dt * 7);

    e9.root.position.copy(e9.pos);
    e9.root.rotation.set(0, e9.yaw, 0);
    e9.bodyPivot.rotation.set(e9.slopePitch + e9.pitch, 0, e9.slopeRoll + e9.roll);

    // Emergency LED strobes + wig-wag headlights
    const phase = Math.floor(time * 9.5) % 4;
    const leftFlash = e9.strobesOn && (phase === 0 || phase === 1);
    const rightFlash = e9.strobesOn && (phase === 2 || phase === 3);
    const doubleBlink = Math.sin(time * 38) > -0.2;

    if (e9.strobeLeftMat && e9.strobeRightMat) {
      e9.strobeLeftMat.emissiveIntensity = leftFlash && doubleBlink ? 6.5 : 0.15;
      e9.strobeRightMat.emissiveIntensity = rightFlash && doubleBlink ? 6.5 : 0.15;
      e9.strobeLightL.intensity = leftFlash && doubleBlink ? (this.world.isNight ? 36 : 14) : 0;
      e9.strobeLightR.intensity = rightFlash && doubleBlink ? (this.world.isNight ? 28 : 11) : 0;
    }
    if (e9.wigWagL && e9.wigWagR) {
      const baseHl = this.world.isNight ? 3.2 : 0.9;
      e9.wigWagL.emissiveIntensity = e9.strobesOn ? (phase < 2 ? 5.2 : 0.4) : baseHl;
      e9.wigWagR.emissiveIntensity = e9.strobesOn ? (phase >= 2 ? 5.2 : 0.4) : baseHl;
    }

    // Update diesel engine audio
    this.audio?.setEngineRpm(isDriving ? Math.min(1, speedAbs / 24 + Math.abs(throttle) * 0.25) : 0.04, isDriving);

    // 2. Update Live Portland Traffic along OSM Corridors
    const code3Active = e9.strobesOn || e9.sirenOn;
    for (let i = 0; i < this.trafficAgents.length; i++) {
      const a = this.trafficAgents[i];
      if (!a.mounted) continue;
      const lane = this.lanes[a.laneIdx];

      // Distance check against Engine 9 for Code 3 yielding + avoiding collision
      const curPos = a.root.position;
      const dE9 = curPos.distanceTo(e9.pos);
      let targetSpeed = a.cruise;
      if (dE9 < 14) targetSpeed = 0;
      else if (code3Active && dE9 < 32) targetSpeed = a.cruise * 0.2;

      // Simple headway check against vehicles ahead in same lane
      for (let j = 0; j < this.trafficAgents.length; j++) {
        if (i === j) continue;
        const b = this.trafficAgents[j];
        if (!b.mounted || b.laneIdx !== a.laneIdx) continue;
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

      // Spin real Wheel_FL/FR/RL/RR meshes!
      if (a.speed > 0.05 && a.wheels.length > 0) {
        const dRot = (a.speed * dt) / 0.36;
        for (const w of a.wheels) w.rotation.x -= dRot;
      }

      // Subtle PPB/Law Enforcement lightbar pulse
      if (a.strobeRed || a.strobeBlue) {
        const p = Math.floor(time * 7 + i) % 2;
        if (a.strobeRed) a.strobeRed.visible = p === 0;
        if (a.strobeBlue) a.strobeBlue.visible = p === 1;
      }
    }
  }
}
