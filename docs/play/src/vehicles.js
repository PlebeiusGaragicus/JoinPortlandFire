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
    this.draco.setWorkerLimit(Math.min(navigator.hardwareConcurrency || 4, 4));
    this.draco.preload();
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
    };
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

    this._buildEngine9EmergencyLights();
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
    this.engine9.bodyPivot.add(gltfScene);
  }

  // ---- Vehicle Template Normalization & Clearcoat PBR Material Crafting ----
  registerFleetTemplate(id, rawScene) {
    if (!rawScene) return;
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
    this.templates.set(id, wrapper);
    this.fleetLoadedCount = this.templates.size;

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
    e9.root.position.copy(e9.pos);
    e9.root.rotation.set(0, e9.yaw, 0);
    e9.bodyPivot.rotation.set(0, 0, 0);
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
        const drag = 2.8 * dt;
        e9.speed = Math.abs(e9.speed) <= drag ? 0 : e9.speed - Math.sign(e9.speed) * drag;
      }
    } else {
      const drag = 8.0 * dt;
      e9.speed = Math.abs(e9.speed) <= drag ? 0 : e9.speed - Math.sign(e9.speed) * drag;
    }

    const speedAbs = Math.abs(e9.speed);
    const maxSteer = 0.56 / (1 + speedAbs * 0.045);
    const targetSteer = -steerInput * maxSteer;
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

      if (this.world.resolveBuildingCollision(e9.pos, 2.2)) {
        e9.speed *= -0.25;
      }

      for (const w of e9.wheels) {
        w.rotation.x -= (e9.speed * dt) / 0.52;
      }
    }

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

    this.audio?.setEngineRpm(isDriving ? Math.min(1, speedAbs / 24 + Math.abs(throttle) * 0.25) : 0.04, isDriving);

    // 2. Update Live Portland Traffic along OSM Corridors
    const code3Active = e9.strobesOn || e9.sirenOn;
    for (let i = 0; i < this.trafficAgents.length; i++) {
      const a = this.trafficAgents[i];
      if (!a.mounted) continue;
      const lane = this.lanes[a.laneIdx];

      const curPos = a.root.position;
      const dE9 = curPos.distanceTo(e9.pos);
      let targetSpeed = a.cruise;
      if (dE9 < 14) targetSpeed = 0;
      else if (code3Active && dE9 < 32) targetSpeed = a.cruise * 0.2;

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
  }
}
