import * as THREE from "three";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { WorldManager } from "./world.js";
import { AssetLoader, VehicleSystem, FLEET_SPECS } from "./vehicles.js";
import { FireAndHoseSystem } from "./fire_and_hose.js";
import { AudioEngine, HUDController } from "./ui_and_audio.js";
import { AssetVault } from "./asset_vault.js";

const DEFAULT_CORE = [
  { id: "station9_hero", file: "station9_hero.glb" },
  { id: "station9_bay1_door", file: "station9_bay1_door.glb" },
  { id: "engine9_exterior_pierce", file: "engine9_exterior_pierce.glb" },
  { id: "firefighter_player", file: "firefighter_player.glb" },
  { id: "fire_hydrant_real", file: "fire_hydrant_real.glb" },
];

// Full Desktop-Parity World Tier GLBs (streamed 4-way parallel immediately after first frame!)
const DEFAULT_WORLD = [
  { id: "terrain_roads_v4", file: "terrain_roads_v4.glb" },
  { id: "roads_v7_seamless", file: "roads_v7_seamless.glb" },
  { id: "pbot_sidewalks_v4", file: "pbot_sidewalks_v4.glb" },
  { id: "buildings_inner_v4", file: "buildings_inner_v4.glb" },
  { id: "buildings_inner_roofs_v4", file: "buildings_inner_roofs_v4.glb" },
  { id: "buildings_outer_chunks_v4", file: "buildings_outer_chunks_v4.glb" },
  { id: "buildings_outer_roofs_v4", file: "buildings_outer_roofs_v4.glb" },
  { id: "pbot_road_markings_v6", file: "pbot_road_markings_v6.glb" },
  { id: "v15_parking_lots", file: "v15_parking_lots.glb" },
  { id: "v15_coe_circle_monument", file: "v15_coe_circle_monument.glb" },
  { id: "v15_skeleton_citizen", file: "v15_skeleton_citizen.glb" },
  { id: "engine9_cockpit_aaa", file: "engine9_cockpit_aaa.glb" },
  { id: "v10_tree_douglas_fir", file: "v10_tree_douglas_fir.glb" },
  { id: "v10_tree_bigleaf_maple", file: "v10_tree_bigleaf_maple.glb" },
  { id: "v10_tree_flowering_cherry", file: "v10_tree_flowering_cherry.glb" },
  { id: "v10_tree_oregon_oak", file: "v10_tree_oregon_oak.glb" },
];

// One GLB each, instanced from the coordinate lists of sim_runtime_web.json
const DEFAULT_STREETSCAPE = [
  "pbot_streetlight_led", "pbot_traffic_signal_gantry", "pbot_sign_stop", "pbot_sign_speed20", "pbot_sign_streetname",
  "bush_pnw_shrub", "hedge_boxwood_row", "fence_wood_cedar", "power_pole_pge", "v15_utility_hardware_kit", "v15_portland_bins_dumpsters",
].map((id) => ({ id, file: `${id}.glb` }));

// Coe Circle stands 1.75 km north of the station: it loads when somebody gets near it, not at boot
const COE_CIRCLE_ID = "v15_coe_circle_monument";
const COE_MOUNT_M = [560, 900]; // [touch, desktop]

const FACADE_MOUNT_M = 420;
const FACADE_UNMOUNT_M = 640;

// All Desktop Hero Landmarks (Fred Meyer + Phase 3 V16 Hero Buildings!)
const DEFAULT_LANDMARKS = [
  { id: "v15_fred_meyer_hero", file: "v15_fred_meyer_hero.glb" },
  { id: "v16_hero_chase_bank", file: "v16_hero_chase_bank.glb" },
  { id: "v16_hero_jiffy_lube", file: "v16_hero_jiffy_lube.glb" },
  { id: "v16_hero_hawthorne_theatre", file: "v16_hero_hawthorne_theatre.glb" },
  { id: "v16_hero_bagdad_theater", file: "v16_hero_bagdad_theater.glb" },
  { id: "v16_hero_powells_block", file: "v16_hero_powells_block.glb" },
  { id: "v16_hero_nicks_rudys", file: "v16_hero_nicks_rudys.glb" },
  { id: "v16_hero_game_exchange", file: "v16_hero_game_exchange.glb" },
  { id: "v16_hero_toms_bar", file: "v16_hero_toms_bar.glb" },
  { id: "v16_hero_belmont_library", file: "v16_hero_belmont_library.glb" },
  { id: "v16_hero_gas_arco_belmont", file: "v16_hero_gas_arco_belmont.glb" },
  { id: "v16_hero_gas_shell_stark", file: "v16_hero_gas_shell_stark.glb" },
  { id: "v16_hero_gas_76_division", file: "v16_hero_gas_76_division.glb" },
  { id: "v16_hero_horse_brass", file: "v16_hero_horse_brass.glb" },
  { id: "v16_hero_avalon_theatre", file: "v16_hero_avalon_theatre.glb" },
  { id: "v16_hero_movie_madness", file: "v16_hero_movie_madness.glb" },
  { id: "v16_hero_hmart_belmont", file: "v16_hero_hmart_belmont.glb" },
  { id: "v16_hero_belmont_station", file: "v16_hero_belmont_station.glb" },
  { id: "v16_hero_goodfoot_babydoll", file: "v16_hero_goodfoot_babydoll.glb" },
  { id: "v16_hero_laurelhurst_theater", file: "v16_hero_laurelhurst_theater.glb" },
  { id: "v16_hero_music_millennium", file: "v16_hero_music_millennium.glb" },
  { id: "v16_hero_safeway_hawthorne", file: "v16_hero_safeway_hawthorne.glb" },
  { id: "v16_hero_taborspace", file: "v16_hero_taborspace.glb" },
  { id: "v16_hero_sunnyside_school", file: "v16_hero_sunnyside_school.glb" },
  { id: "v16_hero_richmond_school", file: "v16_hero_richmond_school.glb" },
  { id: "v16_hero_glencoe_school", file: "v16_hero_glencoe_school.glb" },
  { id: "v16_hero_franklin_high", file: "v16_hero_franklin_high.glb" },
  { id: "v16_hero_mt_tabor_middle", file: "v16_hero_mt_tabor_middle.glb" },
  { id: "v16_hero_laurelhurst_school", file: "v16_hero_laurelhurst_school.glb" },
  { id: "v16_hero_hosford_middle", file: "v16_hero_hosford_middle.glb" },
  { id: "v16_hero_atkinson_school", file: "v16_hero_atkinson_school.glb" },
  { id: "v16_hero_creston_school", file: "v16_hero_creston_school.glb" },
  { id: "v16_hero_davinci_school", file: "v16_hero_davinci_school.glb" },
  { id: "v16_hero_new_seasons_hawthorne", file: "v16_hero_new_seasons_hawthorne.glb" },
  { id: "v16_hero_whole_foods_burnside", file: "v16_hero_whole_foods_burnside.glb" },
  { id: "v16_hero_safeway_powell", file: "v16_hero_safeway_powell.glb" },
  { id: "v16_hero_div_salt_straw_block", file: "v16_hero_div_salt_straw_block.glb" },
  { id: "v16_hero_div_lauretta_block", file: "v16_hero_div_lauretta_block.glb" },
  { id: "v16_hero_div_bollywood_block", file: "v16_hero_div_bollywood_block.glb" },
  { id: "v16_hero_div_crossing_32nd", file: "v16_hero_div_crossing_32nd.glb" },
  { id: "v16_hero_div_cibo_block", file: "v16_hero_div_cibo_block.glb" },
  { id: "v16_hero_div_37th_plaza", file: "v16_hero_div_37th_plaza.glb" },
  { id: "v16_hero_div_reel_m_inn", file: "v16_hero_div_reel_m_inn.glb" },
  { id: "v16_hero_div_new_seasons_7corners", file: "v16_hero_div_new_seasons_7corners.glb" },
  { id: "v16_hero_div_woodsman_block", file: "v16_hero_div_woodsman_block.glb" },
  { id: "v16_hero_div_fx2_stations", file: "v16_hero_div_fx2_stations.glb" },
  { id: "v16_hero_haw_apizza_porqueno", file: "v16_hero_haw_apizza_porqueno.glb" },
  { id: "v16_hero_haw_spaceroom_quarterworld", file: "v16_hero_haw_spaceroom_quarterworld.glb" },
  { id: "v16_hero_haw_waffle_friedegg", file: "v16_hero_haw_waffle_friedegg.glb" },
  { id: "v16_hero_haw_cubo_bazi_32nd", file: "v16_hero_haw_cubo_bazi_32nd.glb" },
  { id: "v16_hero_haw_common_grounds_43rd", file: "v16_hero_haw_common_grounds_43rd.glb" },
  { id: "v16_hero_haw_jam_22nd_gateway", file: "v16_hero_haw_jam_22nd_gateway.glb" },
  { id: "v16_hero_belmont_firehouse", file: "v16_hero_belmont_firehouse.glb" },
  { id: "v16_hero_belmont_33rd_row", file: "v16_hero_belmont_33rd_row.glb" },
  { id: "v16_hero_belmont_42nd_44th", file: "v16_hero_belmont_42nd_44th.glb" },
  { id: "v16_hero_belmont_bare_bones", file: "v16_hero_belmont_bare_bones.glb" },
  { id: "v16_hero_gas_astro_powell", file: "v16_hero_gas_astro_powell.glb" },
  { id: "v16_hero_gas_chevron_powell", file: "v16_hero_gas_chevron_powell.glb" },
  { id: "v16_hero_gas_76_burnside", file: "v16_hero_gas_76_burnside.glb" },
  { id: "v16_hero_gas_glisan_pair", file: "v16_hero_gas_glisan_pair.glb" },
  { id: "v16_hero_east_burnside_tabor", file: "v16_hero_east_burnside_tabor.glb" },
  { id: "v16_hero_burnside_22nd_25th", file: "v16_hero_burnside_22nd_25th.glb" },
  { id: "v16_hero_28th_kens_laurelhurst_mkt", file: "v16_hero_28th_kens_laurelhurst_mkt.glb" },
  { id: "v16_hero_mt_tabor_architecture", file: "v16_hero_mt_tabor_architecture.glb" },
  { id: "v16_hero_laurelhurst_park_hero", file: "v16_hero_laurelhurst_park_hero.glb" },
  { id: "v16_hero_lone_fir_cemetery", file: "v16_hero_lone_fir_cemetery.glb" },
  { id: "v16_hero_plaid_pantries", file: "v16_hero_plaid_pantries.glb" },
  { id: "v16_hero_providence_hospital", file: "v16_hero_providence_hospital.glb" },
];

const DEFAULT_FLEET = Object.keys(FLEET_SPECS).map((id) => ({
  id,
  file: `${id}.glb`,
  label: FLEET_SPECS[id].label,
}));

const WORLD_PRIORITY = [
  "terrain_roads_v4",
  "roads_v7_seamless",
  "pbot_road_markings_v6",
  "buildings_inner_v4",
  "buildings_inner_roofs_v4",
  "buildings_outer_chunks_v4",
  "buildings_outer_roofs_v4",
  "v15_parking_lots",
  "v15_skeleton_citizen",
  "pbot_sidewalks_v4",
  "engine9_cockpit_aaa",
  "v10_tree_douglas_fir",
  "v10_tree_bigleaf_maple",
  "v10_tree_oregon_oak",
  "v10_tree_flowering_cherry",
];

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

async function fetchJsonSafe(url) {
  try {
    const res = await fetch(url, { cache: "no-cache" });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

// The query changes with the file's size and recipe, so neither the HTTP cache nor the service worker can hand out an older build
// of the same name. An unchanged model never gets this far: it comes from IndexedDB.
function assetUrl(item) {
  let h = 5381;
  const key = AssetVault.versionKey(item);
  for (let i = 0; i < key.length; i++) h = ((h * 33) ^ key.charCodeAt(i)) >>> 0;
  return `./assets/${item.file}?v=${h.toString(36)}`;
}

function isWorldHeroLandmark(id) {
  return id === "v15_fred_meyer_hero" || /^v16_(hero|landmark)_/i.test(id);
}

class Station9Simulator {
  constructor() {
    this.canvas = document.getElementById("viewport");
    this.audio = new AudioEngine();
    this.hud = new HUDController({
      onDispatch: () => this.dispatchNextFire(),
      onBayDoor: () => this.toggleBayDoor(),
      onLights: () => this.toggleMasterCode3(),
      onSiren: () => this.setGrowler(true),
      onGrowler: (pressed) => this.setGrowler(pressed),
      onMasterCode3: () => this.toggleMasterCode3(),
      onDriveToggle: () => this.toggleDriveMode(),
      onCameraToggle: () => this.toggleCameraView(),
      onHorn: (down) => this.setAirHorn(down),
      onQuickJump: (slot) => this.quickJump(slot),
      onWeather: (key) => this.setWeather(key),
      onRelief: () => this.dispatchReliefEngine(),
    });

    this.keys = new Set();
    this.mouseDown = false;
    this.isDragging = false;
    this.dragDist = 0;
    this.lastPtrX = 0;
    this.lastPtrY = 0;
    this.lookTouchId = null;

    this.isDriving = false;
    this.firstPerson = false;
    this.camDist = 5.4;
    this.camYaw = -Math.PI * 0.42;
    this.camPitch = 0.14;
    this.cabLookYaw = 0;
    this.cabLookPitch = -0.04;
    this.orbitIdleTimer = 0;

    // Articulated PF&R Firefighter player state (ZERO frozen sliding statues!)
    this.player = {
      root: new THREE.Group(),
      pos: new THREE.Vector3(-30.2, 48.7, 0.5),
      velY: 0,
      moveSpeed: 0,
      isSprinting: false,
      yaw: -Math.PI * 0.42,
      grounded: true,
      model: null,
      bones: {},
      pelvisRestY: 0.94,
      nozzleTip: null,
      walkPhase: 0,
      hoseAimBlend: 0,
      isSkinnedRig: false,
    };

    // World & Landmark streaming counters + proximity GPU memory manager (prevents iPad Safari Jetsam crashes!)
    this.worldLoadedCount = 0;
    this.worldTotalCount = DEFAULT_WORLD.length;
    this.landmarksLoadedCount = 0;
    this.landmarksTotalCount = DEFAULT_LANDMARKS.length;
    this.landmarkCatalog = [];
    this.landmarkLoading = new Set();
    this.landmarkStreamTimer = 0;
    const forcePhone = /[?&]phone=1\b/.test(location.search || "");
    this.isTouchDevice = forcePhone || "ontouchstart" in window || navigator.maxTouchPoints > 0;
    this.isPhone = forcePhone || (this.isTouchDevice && (
      /iPhone|iPod|Android.*Mobile|Mobile/i.test(navigator.userAgent || "") ||
      Math.min(window.screen?.width || window.innerWidth, window.screen?.height || window.innerHeight) <= 500
    ));
    this.maxMountedLandmarks = this.isPhone ? 2 : (this.isTouchDevice ? 5 : 12);
    this.facadeCatalog = [];
    this.facadeLoading = null; // id of the one tile being decoded
    this.maxFacadeTiles = this.isPhone ? 1 : (this.isTouchDevice ? 3 : 8);
    this.coeItem = null;
    this.coeLoading = false;
    this.vault = new AssetVault();

    // Full M1+ iPad & Desktop Retina DPR (up to 2.0, minimum 1.5 — NEVER crush to blurry 0.75!)
    this.maxDpr = this._pickMaxDpr();
    this.currentDpr = this.maxDpr;
    this.lowFpsStreak = 0;
    this.fpsFrames = 0;
    this.fpsTimer = 0;
    this.currentFps = 60;
    this.hudUpdateTimer = 0;
    this.gpPrevButtons = { x: false, y: false, a: false };

    this._tmpCamTarget = new THREE.Vector3();
    this._tmpAimDir = new THREE.Vector3();
    this._viewDir = new THREE.Vector3(0, 0, -1);
    this._tmpNozzle = new THREE.Vector3();
    this._tmpCabPos = new THREE.Vector3();
    this._tmpCabQuat = new THREE.Quaternion();
    this._tmpLookQuat = new THREE.Quaternion();
    this._tmpEuler = new THREE.Euler(0, 0, 0, "YXZ");
  }

  // Full Retina on Desktop/iPad; cap iPhone at 1.5x DPR (4x smaller framebuffer, razor-sharp on 6-inch screens)
  _pickMaxDpr() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2.0);
    if (this.isPhone) return Math.min(dpr, 1.5);
    if (!this.isTouchDevice) return dpr;
    const fit = Math.sqrt(3.6e6 / Math.max(1, window.innerWidth * window.innerHeight));
    return Math.min(dpr, Math.max(1.5, fit));
  }

  // ---- HDR pipeline: scene -> multisampled half-float buffer -> bloom -> ACES + sRGB (skipped on iPhone to prevent Jetsam OOM!) ----
  _buildComposer() {
    if (this.isPhone) return; // iPhone uses direct WebGL2 MSAA + ACES Filmic (saves ~110 MB GPU framebuffer RAM!)
    const ext = this.renderer.extensions;
    if (!ext.has("EXT_color_buffer_float") && !ext.has("EXT_color_buffer_half_float")) return; // plain rendering still works
    const size = this.renderer.getDrawingBufferSize(new THREE.Vector2());
    const target = new THREE.WebGLRenderTarget(size.x, size.y, { type: THREE.HalfFloatType, samples: this.isTouchDevice ? 2 : 4 });
    this.composer = new EffectComposer(this.renderer, target);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloomPass = new UnrealBloomPass(size.clone(), 0.34, 0.42, 0.88);
    // The sun's disc is thousands of times brighter than a lamp. Unclamped it would veil half the picture
    const high = this.bloomPass.materialHighPassFilter;
    high.fragmentShader = high.fragmentShader.replace("texture2D( tDiffuse, vUv );", "min( texture2D( tDiffuse, vUv ), vec4( 6.0 ) );");
    this.composer.addPass(this.bloomPass);
    this.composer.addPass(new OutputPass());
    this._resizeRenderer();
  }

  _resizeRenderer() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.renderer.setPixelRatio(this.currentDpr);
    this.renderer.setSize(w, h);
    if (!this.composer) return;
    this.composer.setPixelRatio(this.currentDpr);
    this.composer.setSize(w, h);
    // Bloom is a blur: from about 1440p up, half the resolution looks the same and costs a quarter
    if (this.isTouchDevice || w * h * this.currentDpr ** 2 > 3.2e6) this.bloomPass.setSize(w * this.currentDpr * 0.5, h * this.currentDpr * 0.5);
  }

  _renderFrame() {
    this.renderer.info.reset();
    if (!this.composer) {
      this.renderer.render(this.scene, this.camera);
      return;
    }
    const b = this.world.bloomSettings;
    this.bloomPass.strength = b.strength;
    this.bloomPass.radius = b.radius;
    this.bloomPass.threshold = b.threshold;
    this.composer.render();
  }

  async boot() {
    try {
      this.hud.setBootProgress(10, "Checking Apple Silicon / GPU capabilities...");
      const hasWebGPU = Boolean(navigator.gpu);
      this.hud.setRendererBadge(hasWebGPU ? "WebGPU Ready · WebGL2 PBR" : "WebGL2 PBR");

      // High-craft WebGL2 PBR Renderer (direct MSAA on iPhone to save ~110 MB VRAM; HDR EffectComposer on iPad & Desktop!)
      this.renderer = new THREE.WebGLRenderer({
        canvas: this.canvas,
        antialias: this.isPhone, // phone renders directly with MSAA; iPad/Desktop use multisampled EffectComposer target
        powerPreference: "high-performance",
      });
      this.canvas.addEventListener("webglcontextlost", (e) => {
        e.preventDefault();
        console.error("[Station9Simulator] WebGL context lost!");
        this.hud.showBootError("WebGL graphics context was interrupted by iOS/GPU memory pressure. Tap Reload to recover.");
      }, false);
      this.renderer.setPixelRatio(this.currentDpr);
      this.renderer.setSize(window.innerWidth, window.innerHeight);
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.04;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer.info.autoReset = false; // one frame is several passes: count them together

      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(62, window.innerWidth / window.innerHeight, 0.12, 1250);
      this._buildComposer();

      this.hud.setBootProgress(14, "Opening persistent device asset vault...");
      await this.vault.init();

      this.hud.setBootProgress(18, "Checking asset manifest & device cache...");
      const manifest = (await fetchJsonSafe("./assets/manifest.json")) || {};
      this.manifest = manifest;
      const rtVer = manifest.updated_at || manifest.git_sha || manifest.version || "v16";
      const rtRes = await this.vault.getOrFetchJson("__sim_runtime_web__", "./data/sim_runtime_web.json", rtVer);
      this.runtimeData = rtRes.data || (await fetchJsonSafe("./data/sim_runtime_web.json")) || {};

      this.hud.setBootProgress(24, "Initializing Portland FMA 09 world & Pierce Engine 9...");
      this.world = new WorldManager(this.scene, this.renderer, this.runtimeData);
      this.vehicles = new VehicleSystem(this.scene, this.world, this.audio);
      this.fireSystem = new FireAndHoseSystem(
        this.scene,
        this.world,
        this.runtimeData,
        this.audio,
        (msg) => this.hud.showRadioMessage(msg)
      );

      this.vehicles.onIncident = (incident) => this.hud.logIncident(incident);

      this._initPlayerRig();
      this._bindInputs();
      this.assetLoader = new AssetLoader(this.vault);

      // Resolve all asset tiers from manifest (with version keys for permanent IndexedDB persistence)
      const coreItems = Array.isArray(this.manifest.core) && this.manifest.core.length ? this.manifest.core : DEFAULT_CORE;
      let worldItems = Array.isArray(this.manifest.world) && this.manifest.world.length
        ? [...this.manifest.world]
        : Array.isArray(this.manifest.assets)
          ? this.manifest.assets.filter((a) => a.tier === "world")
          : [];
      if (!worldItems.length) worldItems = [...DEFAULT_WORLD];
      this.coeItem = worldItems.find((it) => it.id === COE_CIRCLE_ID) || null;
      worldItems = worldItems.filter((it) => it.id !== COE_CIRCLE_ID);
      if (this.isPhone) {
        // On iPhone, skip faraway >390m outer building/roof meshes (saves ~114 MB); real inner buildings + 69 streamed heroes + horizon cover all of FMA 09!
        worldItems = worldItems.filter((it) => it.id !== "buildings_outer_chunks_v4" && it.id !== "buildings_outer_roofs_v4");
      }
      // A manifest without this tier was published before these models existed
      const streetItems = Array.isArray(this.manifest.streetscape) ? this.manifest.streetscape : this.manifest.assets ? [] : DEFAULT_STREETSCAPE;
      this.facadeCatalog = Array.isArray(this.manifest.facade_tiles) ? this.manifest.facade_tiles : [];
      const start = this.world.heroPlacements.station9;
      const nearFacades = this.isPhone
        ? []
        : this.facadeCatalog
            .map((t) => ({ t, d: Math.hypot(t.cx - start.x, t.cz - start.z) }))
            .filter((x) => x.d < FACADE_MOUNT_M)
            .sort((a, b) => a.d - b.d)
            .slice(0, this.isTouchDevice ? 2 : 4)
            .map((x) => x.t);
      worldItems.sort((a, b) => {
        const ia = WORLD_PRIORITY.indexOf(a.id);
        const ib = WORLD_PRIORITY.indexOf(b.id);
        return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
      });

      const rawLandmarks = Array.isArray(this.manifest.landmarks) && this.manifest.landmarks.length
        ? this.manifest.landmarks
        : DEFAULT_LANDMARKS;
      const landmarkItems = rawLandmarks.filter((lm) => isWorldHeroLandmark(lm.id)).map((lm) => ({
        ...lm,
        ver: AssetVault.versionKey(lm),
        center: WorldManager.getHeroCenter(lm.id),
      }));
      this.landmarkCatalog = landmarkItems;
      this.landmarksTotalCount = landmarkItems.length;

      let fleetItems = Array.isArray(this.manifest.fleet) && this.manifest.fleet.length
        ? this.manifest.fleet
        : DEFAULT_FLEET;
      if (this.isPhone) {
        const PHONE_FLEET_KEEP = new Set([
          "v15_trimet_walkin_bus", "v15_ppb_interceptor", "v15_ppb_sert_bearcat", "v15_pge_bucket_truck",
          "v15_car_tesla_cybertruck", "v15_car_tesla_modely", "v15_car_tesla_cybercab",
          "v15_car_subaru_outback", "v15_car_toyota_prius", "v15_car_ford_f150",
        ]);
        fleetItems = fleetItems.filter((f) => PHONE_FLEET_KEEP.has(f.id));
      }
      this.worldTotalCount = worldItems.length + streetItems.length;
      this.vehicles.fleetTotalCount = fleetItems.length;

      // Nearest hero landmarks around Station 9 (on iPhone, stream right AFTER Frame 1 so boot stays well under iOS Jetsam cap!)
      const nearLandmarks = this.isPhone
        ? []
        : [...landmarkItems]
            .sort((a, b) => Math.hypot(a.center.x, a.center.z) - Math.hypot(b.center.x, b.center.z))
            .slice(0, this.isTouchDevice ? 3 : 6);

      // STEP 1: Persist Core + World + Nearby Landmarks + Fleet into IndexedDB ONCE (instant on repeat runs!)
      const bootItems = [...coreItems, ...worldItems, ...streetItems, ...nearLandmarks, ...nearFacades, ...fleetItems];
      const missingCount = bootItems.filter((it) => !this.vault.hasCached(it.id, AssetVault.versionKey(it))).length;
      if (missingCount > 0) {
        let dlDone = 0;
        let dlBytes = 0;
        const dlQueue = bootItems.filter((it) => !this.vault.hasCached(it.id, AssetVault.versionKey(it)));
        const dlWorker = async () => {
          while (dlQueue.length > 0) {
            const it = dlQueue.shift();
            if (!it) break;
            const r = await this.vault.ensureCached(it.id, assetUrl(it), AssetVault.versionKey(it));
            dlDone++;
            dlBytes += r.bytes || 0;
            const pct = 24 + (dlDone / missingCount) * 44;
            this.hud.setBootProgress(
              pct,
              `Saving Portland assets to device storage (${dlDone}/${missingCount} · ${(dlBytes / 1048576).toFixed(1)} MB — instant next launch)`
            );
          }
        };
        await Promise.all(Array.from({ length: this.isPhone ? 2 : (this.isTouchDevice ? 3 : 5) }, () => dlWorker()));
      } else {
        this.hud.setBootProgress(68, `Loaded from device storage (${bootItems.length}/${bootItems.length} cached — 0 MB downloaded!)`);
      }

      // Position camera on Station 9 apron BEFORE mounting so GPU flushes upload directly against real view!
      this.quickJump(1, true);
      this._updateCamera(0.016);
      window.__station9 = this;

      // STEP 2: Decode & mount Core + World sequentially on mobile, flushing GPU uploads after heavy GLBs so CPU arrays & ImageBitmaps release BEFORE the next GLB decodes!
      const mountList = [
        ...coreItems.map((it) => ({ kind: "core", it })),
        ...worldItems.map((it) => ({ kind: "world", it })),
        ...streetItems.map((it) => ({ kind: "street", it })),
        ...nearLandmarks.map((it) => ({ kind: "landmark", it })),
        ...nearFacades.map((it) => ({ kind: "facade", it })),
      ];
      let mountedDone = 0;
      const mountConcurrency = this.isPhone ? 1 : (this.isTouchDevice ? 2 : 4);
      const mQueue = [...mountList];
      const mWorker = async () => {
        while (mQueue.length > 0) {
          const entry = mQueue.shift();
          if (!entry) break;
          const { kind, it } = entry;
          const glb = await this.assetLoader.loadGLB(assetUrl(it), {
            id: it.id,
            ver: AssetVault.versionKey(it),
            keepInMemory: false,
          });
          if (glb) {
            if (kind === "core") this._mountCoreAsset(it.id, glb);
            else if (kind === "world") {
              this._mountWorldAsset(it.id, glb);
              this.worldLoadedCount++;
            } else if (kind === "street") {
              this.world.mountStreetscapeGLB(it.id, glb);
              this.worldLoadedCount++;
            } else if (kind === "facade") {
              this.world.mountFacadeTile(it.id, glb);
            } else if (kind === "landmark") {
              this.world.mountHeroLandmarkGLB(it.id, glb);
              this.landmarksLoadedCount = this.world.heroLandmarks.size;
            }
          }
          mountedDone++;
          this.hud.setBootProgress(
            68 + (mountedDone / mountList.length) * 30,
            `Building Portland scene (${mountedDone}/${mountList.length})...`
          );
          // Flush WebGL upload & release CPU TypedArrays/ImageBitmaps between heavy GLBs on iOS so RAM never spikes!
          if (this.isTouchDevice && (kind === "core" || kind === "world" || kind === "landmark") && (it.bytes || 0) > 250_000) {
            this._renderFrame();
            await new Promise((r) => requestAnimationFrame(r));
          }
        }
      };
      await Promise.all(Array.from({ length: mountConcurrency }, () => mWorker()));

      if (!this.world.hydrantInstanced) {
        this.world.installHydrantsFromGLB(null);
      }

      // Snap player cleanly onto Station 9 apron looking at Bay 1 & Engine 9
      this.quickJump(1, true);

      this.hud.setBootProgress(100, "Station 9 FMA 09 Ready — Full Quality!");
      this._startLoop();
      setTimeout(() => this.hud.hideBoot(), 180);

      // STEP 3: Mount fleet sequentially (low memory pressure!) + silently cache remaining faraway hero GLBs to IndexedDB DISK ONLY (0 MB GPU RAM!)
      this._streamFleetAndDiskVault(fleetItems, landmarkItems);
    } catch (err) {
      console.error("[Station9Simulator] Boot error:", err);
      this.hud.showBootError(`Simulator failed to initialize:\n${err?.stack || err?.message || err}`);
    }
  }

  _mountCoreAsset(id, glb) {
    if (!glb) return;
    if (id === "station9_hero") {
      this.world.mountStation9Hero(glb);
    } else if (id === "station9_bay1_door") {
      this.world.mountBay1Door(glb);
    } else if (id === "engine9_exterior_pierce") {
      this.vehicles.mountEngine9GLB(glb);
    } else if (id === "firefighter_player") {
      this._mountPlayerGLB(glb);
    } else if (id === "fire_hydrant_real") {
      this.world.installHydrantsFromGLB(glb);
    }
  }

  _mountWorldAsset(id, glb) {
    if (!glb) return;
    if (id === "terrain_roads_v4") {
      this.world.mountTerrainGLB(glb);
    } else if (id === "roads_v7_seamless") {
      this.world.mountRoadsGLB(glb);
      this.vehicles.realignShowcaseHeights();
    } else if (id === "pbot_sidewalks_v4") {
      this.world.mountSidewalksGLB(glb);
    } else if (id === "buildings_inner_v4") {
      this.world.mountInnerBuildingsGLB(glb);
    } else if (id === "buildings_inner_roofs_v4") {
      this.world.mountInnerRoofsGLB(glb);
    } else if (id === "buildings_outer_chunks_v4") {
      this.world.mountOuterBuildingsGLB(glb);
    } else if (id === "buildings_outer_roofs_v4") {
      this.world.mountOuterRoofsGLB(glb);
    } else if (id === "pbot_road_markings_v6") {
      this.world.mountRoadMarkingsGLB(glb);
    } else if (id === "v15_parking_lots") {
      this.world.mountParkingLotsGLB(glb);
    } else if (id === "v10_tree_douglas_fir") {
      this.world.installTreeSpeciesGLB("douglas_fir", glb);
    } else if (id === "v10_tree_bigleaf_maple") {
      this.world.installTreeSpeciesGLB("bigleaf_maple", glb);
    } else if (id === "v10_tree_flowering_cherry") {
      this.world.installTreeSpeciesGLB("flowering_cherry", glb);
    } else if (id === "v10_tree_oregon_oak") {
      this.world.installTreeSpeciesGLB("oregon_oak", glb);
    } else if (id === "engine9_cockpit_aaa") {
      this.vehicles.mountEngine9CockpitGLB(glb);
    } else if (id === "v15_skeleton_citizen") {
      this.world.installCitizenSkeletonGLB(glb);
      this._upgradePlayerToSkeleton(glb);
    }
  }

  async _streamFleetAndDiskVault(fleetItems, landmarkItems) {
    // 1. Decode cached Fleet GLBs gently (1-2 at a time so Safari WebGL memory stays rock-solid!)
    const fQueue = [...fleetItems];
    const fWorker = async () => {
      while (fQueue.length > 0) {
        const it = fQueue.shift();
        if (!it) break;
        const glb = await this.assetLoader.loadGLB(assetUrl(it), {
          id: it.id,
          ver: AssetVault.versionKey(it),
          keepInMemory: false,
        });
        if (glb) this.vehicles.registerFleetTemplate(it.id, glb);
        await new Promise((r) => setTimeout(r, this.isPhone ? 150 : (this.isTouchDevice ? 80 : 15)));
      }
    };
    await Promise.all(Array.from({ length: this.isTouchDevice ? 1 : 2 }, () => fWorker()));

    // On iPhone, skip bulk-downloading 105 MB of faraway hero GLBs in the background (avoids Safari memory/storage pressure; heroes cache into IndexedDB on-demand as you drive near them!)
    if (this.isPhone) return;

    // 2. Quietly save the faraway hero landmarks, facade tiles and Coe Circle to IndexedDB (DISK ONLY, 0 MB GPU RAM until driven near!)
    const far = [...landmarkItems, ...this.facadeCatalog, ...(this.coeItem ? [this.coeItem] : [])];
    for (const it of far) {
      const ver = AssetVault.versionKey(it);
      if (this.vault.hasCached(it.id, ver)) continue;
      await this.vault.ensureCached(it.id, assetUrl(it), ver).catch(() => {});
      await new Promise((r) => setTimeout(r, 120));
    }
  }

  // Street View facades: one 400 m tile is decoded at a time, and everything beyond 640 m is freed from the GPU
  _updateFacadeTiles(focusPos) {
    const mounted = this.world.facadeTiles;
    const dist = (t) => Math.hypot(t.cx - focusPos.x, t.cz - focusPos.z);
    for (const t of this.facadeCatalog) {
      if (mounted.has(t.id) && dist(t) > FACADE_UNMOUNT_M) this.world.unmountFacadeTile(t.id);
    }
    if (this.facadeLoading) return;
    const next = this.facadeCatalog.filter((t) => !mounted.has(t.id) && !t.failed && dist(t) < FACADE_MOUNT_M).sort((a, b) => dist(a) - dist(b))[0];
    if (!next) return;
    if (mounted.size >= this.maxFacadeTiles) {
      const farthest = this.facadeCatalog.filter((t) => mounted.has(t.id)).sort((a, b) => dist(b) - dist(a))[0];
      if (!farthest || dist(farthest) < dist(next) + 60) return; // 60 m: no swapping back and forth on a tile edge
      this.world.unmountFacadeTile(farthest.id);
    }
    this.facadeLoading = next.id;
    this.assetLoader.loadGLB(assetUrl(next), { id: next.id, ver: AssetVault.versionKey(next), keepInMemory: false }).then((glb) => {
      this.facadeLoading = null;
      if (glb) this.world.mountFacadeTile(next.id, glb);
      else next.failed = true;
    });
  }

  _updateCoeCircle(focusPos) {
    if (!this.coeItem || this.coeLoading) return;
    const d = this.world.getCoeCircleDistance(focusPos.x, focusPos.z);
    const range = COE_MOUNT_M[this.isTouchDevice ? 0 : 1];
    if (this.world.coeCircleRoot) {
      if (d > range + 200) this.world.unmountCoeCircle();
      return;
    }
    if (d > range) return;
    this.coeLoading = true;
    this.assetLoader.loadGLB(assetUrl(this.coeItem), { id: this.coeItem.id, ver: AssetVault.versionKey(this.coeItem), keepInMemory: false }).then((glb) => {
      if (!glb) return; // coeLoading stays set: a missing file is not asked for again
      this.coeLoading = false;
      this.world.mountCoeCircleGLB(glb);
    });
  }

  _updateProximityLandmarks(focusPos) {
    if (!this.world) return;
    this.world.updateTreeChunkVisibility(focusPos.x, focusPos.z, this.isPhone ? 450 : (this.isTouchDevice ? 680 : 1000));
    this.world.updateStreetscapeVisibility(focusPos.x, focusPos.z);
    if (this.assetLoader) {
      this._updateFacadeTiles(focusPos);
      this._updateCoeCircle(focusPos);
    }
    if (!this.landmarkCatalog.length || !this.assetLoader) return;
    const MOUNT_RADIUS = this.isPhone ? 340 : (this.isTouchDevice ? 460 : 620);
    const UNMOUNT_RADIUS = this.isPhone ? 480 : (this.isTouchDevice ? 660 : 880);

    // 1. Unmount faraway hero landmarks & dispose their WebGL textures/geometries (keeps iPad Safari < 500 MB VRAM!)
    for (const id of [...this.world.heroLandmarks.keys()]) {
      const c = WorldManager.getHeroCenter(id);
      const d = Math.hypot(c.x - focusPos.x, c.z - focusPos.z);
      if (d > UNMOUNT_RADIUS) {
        this.world.unmountHeroLandmarkGLB(id);
      }
    }

    // 2. Mount nearest landmarks within MOUNT_RADIUS directly from IndexedDB vault (strictly <= maxMountedLandmarks!)
    const candidates = this.landmarkCatalog
      .map((lm) => ({ lm, d: Math.hypot(lm.center.x - focusPos.x, lm.center.z - focusPos.z) }))
      .filter((x) => x.d <= MOUNT_RADIUS && !this.world.heroLandmarks.has(x.lm.id) && !this.landmarkLoading.has(x.lm.id))
      .sort((a, b) => a.d - b.d);

    for (const { lm } of candidates) {
      if (this.world.heroLandmarks.size + this.landmarkLoading.size >= this.maxMountedLandmarks) {
        // Evict the farthest currently mounted landmark if this new one is substantially closer
        let farId = null;
        let farD = -1;
        for (const id of this.world.heroLandmarks.keys()) {
          const c = WorldManager.getHeroCenter(id);
          const d = Math.hypot(c.x - focusPos.x, c.z - focusPos.z);
          if (d > farD) {
            farD = d;
            farId = id;
          }
        }
        const candD = Math.hypot(lm.center.x - focusPos.x, lm.center.z - focusPos.z);
        if (farId && farD > candD + 120) {
          this.world.unmountHeroLandmarkGLB(farId);
        } else {
          break;
        }
      }
      this.landmarkLoading.add(lm.id);
      this.assetLoader
        .loadGLB(assetUrl(lm), { id: lm.id, ver: lm.ver, keepInMemory: false })
        .then((glb) => {
          this.landmarkLoading.delete(lm.id);
          if (glb) {
            this.world.mountHeroLandmarkGLB(lm.id, glb);
            this.landmarksLoadedCount = this.world.heroLandmarks.size;
          }
        })
        .catch(() => {
          this.landmarkLoading.delete(lm.id);
        });
      // Mount max 1 new landmark per proximity tick to prevent frame hiccups
      break;
    }
    this.landmarksLoadedCount = this.world.heroLandmarks.size;
  }

  // ---- Real Articulated PF&R Turnout Firefighter (ZERO Frozen Sliding Statues!) ----
  _buildFireHelmet() {
    const g = new THREE.Group();
    g.name = "PFR_Leather_Helmet";
    const redLeather = new THREE.MeshStandardMaterial({ color: 0xb91c1c, roughness: 0.34, metalness: 0.16 });
    const brassMat = new THREE.MeshStandardMaterial({ color: 0xe5b84b, roughness: 0.25, metalness: 0.85 });
    const shieldBlack = new THREE.MeshStandardMaterial({ color: 0x16191f, roughness: 0.45 });
    const visorMat = new THREE.MeshStandardMaterial({ color: 0x93c5fd, roughness: 0.12, metalness: 0.2, transparent: true, opacity: 0.55 });

    // Classic Cairns N6A Houston/Portland ribbed leather dome
    const dome = new THREE.Mesh(new THREE.SphereGeometry(0.132, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.58), redLeather);
    dome.position.set(0, 0.06, 0.0);
    dome.castShadow = true;
    g.add(dome);

    // Swept rear ducktail brim (+Z is back of head)
    const brim = new THREE.Mesh(new THREE.CylinderGeometry(0.155, 0.185, 0.022, 16), redLeather);
    brim.position.set(0, 0.055, 0.025);
    brim.scale.set(0.95, 1.0, 1.24);
    brim.rotation.x = 0.14;
    brim.castShadow = true;
    g.add(brim);

    // Brass eagle finial + black leather PF&R E9 front shield facing -Z
    const shield = new THREE.Mesh(new THREE.BoxGeometry(0.088, 0.105, 0.018), shieldBlack);
    shield.position.set(0, 0.125, -0.128);
    shield.rotation.x = -0.14;
    g.add(shield);

    const badge = new THREE.Mesh(new THREE.BoxGeometry(0.052, 0.052, 0.022), brassMat);
    badge.position.set(0, 0.125, -0.132);
    badge.rotation.x = -0.14;
    g.add(badge);

    const visor = new THREE.Mesh(new THREE.CylinderGeometry(0.132, 0.134, 0.065, 14, 1, true, Math.PI * 0.65, Math.PI * 0.7), visorMat);
    visor.position.set(0, 0.02, -0.01);
    g.add(visor);

    return g;
  }

  _buildSCBAPack() {
    const g = new THREE.Group();
    g.name = "PFR_SCBA_AirPack";
    const yellowMat = new THREE.MeshStandardMaterial({ color: 0xeab308, roughness: 0.28, metalness: 0.22 });
    const frameMat = new THREE.MeshStandardMaterial({ color: 0x1c2026, roughness: 0.55, metalness: 0.45 });
    const limeMat = new THREE.MeshStandardMaterial({
      color: 0xd9f948,
      emissive: 0x84cc16,
      emissiveIntensity: 0.28,
      roughness: 0.4,
    });

    // Backplate harness (+Z is firefighter's back)
    const plate = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.42, 0.05), frameMat);
    plate.position.set(0, 0.02, 0.14);
    plate.castShadow = true;
    g.add(plate);

    // 45-minute carbon-wrapped Scott Air-Pak yellow air cylinder
    const tank = new THREE.Mesh(new THREE.CylinderGeometry(0.088, 0.088, 0.46, 14), yellowMat);
    tank.position.set(0, 0.03, 0.22);
    tank.castShadow = true;
    g.add(tank);

    const capTop = new THREE.Mesh(new THREE.SphereGeometry(0.088, 12, 8), yellowMat);
    capTop.position.set(0, 0.26, 0.22);
    g.add(capTop);

    const valve = new THREE.Mesh(new THREE.CylinderGeometry(0.026, 0.032, 0.07, 8), frameMat);
    valve.position.set(0, -0.22, 0.22);
    g.add(valve);

    // High-visibility 3M lime-yellow & silver shoulder straps wrapping over front chest
    for (const side of [-1, 1]) {
      const strap = new THREE.Mesh(new THREE.BoxGeometry(0.052, 0.34, 0.28), frameMat);
      strap.position.set(side * 0.105, 0.08, 0.02);
      g.add(strap);
      const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.034, 0.30, 0.015), limeMat);
      stripe.position.set(side * 0.105, 0.06, -0.125);
      g.add(stripe);
    }

    return g;
  }

  _buildReflectiveTurnoutBands() {
    const g = new THREE.Group();
    const limeMat = new THREE.MeshStandardMaterial({
      color: 0xd9f948,
      emissive: 0x84cc16,
      emissiveIntensity: 0.22,
      roughness: 0.35,
    });
    const silverMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.2, metalness: 0.78 });

    // Waist & chest triple-trim 3M Scotchlite bands
    const bandOuter = new THREE.Mesh(new THREE.CylinderGeometry(0.168, 0.175, 0.065, 16, 1, true), limeMat);
    bandOuter.position.set(0, -0.05, 0);
    const bandSilver = new THREE.Mesh(new THREE.CylinderGeometry(0.171, 0.178, 0.024, 16, 1, true), silverMat);
    bandSilver.position.set(0, -0.05, 0);
    g.add(bandOuter, bandSilver);
    return g;
  }

  _buildBrassFogNozzle() {
    const g = new THREE.Group();
    g.name = "PFR_Brass_Fog_Nozzle";
    const brassMat = new THREE.MeshStandardMaterial({ color: 0xd4a437, roughness: 0.26, metalness: 0.86 });
    const gripMat = new THREE.MeshStandardMaterial({ color: 0x181b20, roughness: 0.72 });
    const hoseMat = new THREE.MeshStandardMaterial({ color: 0xca8a04, roughness: 0.65 }); // High-vis yellow 1-3/4" attack line

    // Pistol grip + bail handle + brass fog barrel extending forward (-Z when arm is raised!)
    const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.038, 0.34, 12), brassMat);
    barrel.rotation.x = Math.PI / 2;
    barrel.position.set(0, -0.02, -0.14);
    g.add(barrel);

    const bumper = new THREE.Mesh(new THREE.CylinderGeometry(0.044, 0.040, 0.065, 12), gripMat);
    bumper.rotation.x = Math.PI / 2;
    bumper.position.set(0, -0.02, -0.32);
    g.add(bumper);

    const coupling = new THREE.Mesh(new THREE.CylinderGeometry(0.034, 0.034, 0.22, 10), hoseMat);
    coupling.rotation.x = Math.PI / 2;
    coupling.position.set(0, -0.02, 0.12);
    g.add(coupling);

    const tip = new THREE.Object3D();
    tip.position.set(0, -0.02, -0.36);
    g.add(tip);
    return { group: g, tip };
  }

  _initPlayerRig() {
    this.player.root.name = "Firefighter_Player";
    this.scene.add(this.player.root);
    this._buildArticulatedFallbackFirefighter();
  }

  _buildArticulatedFallbackFirefighter() {
    if (this.player.model) this.player.root.remove(this.player.model);

    const khakiCoat = new THREE.MeshStandardMaterial({ color: 0xc29b57, roughness: 0.72, metalness: 0.04 });
    const navyPants = new THREE.MeshStandardMaterial({ color: 0x222938, roughness: 0.78 });
    const bootMat = new THREE.MeshStandardMaterial({ color: 0x16181c, roughness: 0.45, metalness: 0.12 });
    const gloveMat = new THREE.MeshStandardMaterial({ color: 0x3b2c1e, roughness: 0.75 });
    const skinMat = new THREE.MeshStandardMaterial({ color: 0xdcb092, roughness: 0.65 });
    const limeMat = new THREE.MeshStandardMaterial({ color: 0xd9f948, emissive: 0x84cc16, emissiveIntensity: 0.22, roughness: 0.4 });

    const rig = new THREE.Group();
    rig.name = "Articulated_PFR_Firefighter";
    const bones = {};

    // Pelvis (root at hip height 0.94m)
    const pelvis = new THREE.Group();
    pelvis.position.set(0, 0.94, 0);
    rig.add(pelvis);
    bones.Pelvis = pelvis;

    const hipMesh = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.16, 0.22), khakiCoat);
    hipMesh.castShadow = true;
    pelvis.add(hipMesh);

    // Spine -> Chest -> Neck -> Head
    const spine = new THREE.Group();
    spine.position.set(0, 0.11, 0);
    pelvis.add(spine);
    bones.Spine = spine;

    const lowerTorso = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.24, 0.23), khakiCoat);
    lowerTorso.position.y = 0.10;
    lowerTorso.castShadow = true;
    spine.add(lowerTorso);
    spine.add(this._buildReflectiveTurnoutBands());

    const chest = new THREE.Group();
    chest.position.set(0, 0.20, 0);
    spine.add(chest);
    bones.Chest = chest;

    const upperTorso = new THREE.Mesh(new THREE.BoxGeometry(0.39, 0.30, 0.25), khakiCoat);
    upperTorso.position.y = 0.12;
    upperTorso.castShadow = true;
    chest.add(upperTorso);
    const scba = this._buildSCBAPack();
    scba.position.set(0, 0.12, 0);
    chest.add(scba);

    const neck = new THREE.Group();
    neck.position.set(0, 0.28, 0);
    chest.add(neck);
    bones.Neck = neck;

    const head = new THREE.Group();
    head.position.set(0, 0.08, 0);
    neck.add(head);
    bones.Head = head;

    const headMesh = new THREE.Mesh(new THREE.SphereGeometry(0.115, 12, 10), skinMat);
    headMesh.position.y = 0.05;
    headMesh.castShadow = true;
    head.add(headMesh);
    const helmet = this._buildFireHelmet();
    helmet.position.set(0, 0.05, 0);
    head.add(helmet);

    // Articulated Legs (Thigh -> Shin -> Boot)
    for (const [side, suf] of [[-1, "L"], [1, "R"]]) {
      const thigh = new THREE.Group();
      thigh.position.set(side * 0.10, -0.04, 0);
      pelvis.add(thigh);
      bones[`Thigh_${suf}`] = thigh;

      const thighMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.082, 0.072, 0.43, 10), navyPants);
      thighMesh.position.y = -0.215;
      thighMesh.castShadow = true;
      thigh.add(thighMesh);

      const shin = new THREE.Group();
      shin.position.set(0, -0.43, 0);
      thigh.add(shin);
      bones[`Shin_${suf}`] = shin;

      const shinMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.068, 0.062, 0.40, 10), navyPants);
      shinMesh.position.y = -0.19;
      shinMesh.castShadow = true;
      shin.add(shinMesh);

      const calfStripe = new THREE.Mesh(new THREE.CylinderGeometry(0.068, 0.066, 0.055, 10), limeMat);
      calfStripe.position.y = -0.28;
      shin.add(calfStripe);

      const foot = new THREE.Group();
      foot.position.set(0, -0.41, 0);
      shin.add(foot);
      bones[`Foot_${suf}`] = foot;

      const bootMesh = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.11, 0.25), bootMat);
      bootMesh.position.set(0, 0.0, -0.045);
      bootMesh.castShadow = true;
      foot.add(bootMesh);
    }

    // Articulated Arms (UpperArm -> Forearm -> Hand + Brass Fog Nozzle on Hand_R)
    for (const [side, suf] of [[-1, "L"], [1, "R"]]) {
      const upperArm = new THREE.Group();
      upperArm.position.set(side * 0.23, 0.23, 0);
      chest.add(upperArm);
      bones[`UpperArm_${suf}`] = upperArm;

      const uaMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.062, 0.055, 0.29, 10), khakiCoat);
      uaMesh.position.y = -0.145;
      uaMesh.castShadow = true;
      upperArm.add(uaMesh);

      const forearm = new THREE.Group();
      forearm.position.set(0, -0.28, 0);
      upperArm.add(forearm);
      bones[`Forearm_${suf}`] = forearm;

      const faMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.054, 0.048, 0.26, 10), khakiCoat);
      faMesh.position.y = -0.13;
      faMesh.castShadow = true;
      forearm.add(faMesh);

      const cuffStripe = new THREE.Mesh(new THREE.CylinderGeometry(0.054, 0.052, 0.045, 10), limeMat);
      cuffStripe.position.y = -0.20;
      forearm.add(cuffStripe);

      const hand = new THREE.Group();
      hand.position.set(0, -0.255, 0);
      forearm.add(hand);
      bones[`Hand_${suf}`] = hand;

      const glove = new THREE.Mesh(new THREE.BoxGeometry(0.072, 0.095, 0.082), gloveMat);
      glove.position.y = -0.04;
      hand.add(glove);

      if (suf === "R") {
        const noz = this._buildBrassFogNozzle();
        noz.group.position.set(0, -0.05, -0.04);
        noz.group.rotation.x = -Math.PI * 0.5;
        hand.add(noz.group);
        this.player.nozzleTip = noz.tip;
      }
    }

    this.player.model = rig;
    this.player.bones = bones;
    this.player.pelvisRestY = 0.94;
    this.player.isSkinnedRig = false;
    this.player.root.add(rig);
  }

  _mountPlayerGLB(gltfScene) {
    if (!gltfScene) return;
    // Only replace our articulated turnout rig if firefighter_player.glb actually has a real skeleton!
    let hasSkin = false;
    gltfScene.traverse((o) => {
      if (o.isSkinnedMesh || o.isBone) hasSkin = true;
    });
    if (!hasSkin) {
      // Static unskinned statue mesh (e.g. firefighter_male.glb) — keep articulated turnout rig until v15_skeleton_citizen arrives!
      return;
    }
    this._bindSkinnedPlayerRig(gltfScene, false);
  }

  _upgradePlayerToSkeleton(citizenGlb) {
    if (!citizenGlb) return;
    const cloned = SkeletonUtils.clone(citizenGlb);
    this._bindSkinnedPlayerRig(cloned, true);
  }

  _bindSkinnedPlayerRig(rigScene, dressAsPFR) {
    if (this.player.model) this.player.root.remove(this.player.model);

    const bones = {};
    rigScene.traverse((o) => {
      if (o.isBone) bones[o.name] = o;
      if (!o.isMesh) return;
      o.castShadow = true;
      o.receiveShadow = true;
      o.frustumCulled = false;

      if (dressAsPFR) {
        // Hide ALL civilian accessories (including glTF multi-primitive splits like Umbrella_1, Hair_Short_1, Backpack_1)
        const nmChain = `${o.name || ""} ${o.parent?.name || ""}`;
        if (/(backpack|beanie|hair|smartphone|phone|umbrella|canopy|bag)/i.test(nmChain)) {
          o.visible = false;
          return;
        }
        // Retint CitizenBody materials into authentic PF&R Khaki Turnout Gear + Lime-Yellow 3M Trim + Black Boots!
        const recolor = (mat) => {
          if (!mat) return mat;
          const m = mat.clone();
          const nm = (m.name || "").toLowerCase();
          if (nm === "jacket") {
            m.color.setHex(0xc49c54); // PF&R Tan/Khaki Turnout Coat
            m.roughness = 0.74;
          } else if (nm === "trim") {
            m.color.setHex(0xd9f948); // 3M Lime-Yellow Reflective Trim
            m.emissive = new THREE.Color(0x84cc16);
            m.emissiveIntensity = 0.25;
            m.roughness = 0.35;
          } else if (nm === "pants") {
            m.color.setHex(0x232936); // Dark Navy Bunker Pants
            m.roughness = 0.78;
          } else if (nm === "shoes" || nm === "sole") {
            m.color.setHex(0x14171c); // Heavy Black Rubber Firefighter Boots
            m.roughness = 0.42;
          }
          return m;
        };
        if (Array.isArray(o.material)) o.material = o.material.map(recolor);
        else if (o.material) o.material = recolor(o.material);
      }
    });

    // Attach 3D Red PF&R Cairns Helmet, Yellow SCBA Air Pack, 3M Reflective Stripes & Brass Fog Nozzle directly to Skeleton Bones!
    if (dressAsPFR) {
      if (bones.Head) {
        const helmet = this._buildFireHelmet();
        helmet.position.set(0, 0.08, 0.0);
        bones.Head.add(helmet);
      }
      if (bones.Chest) {
        const scba = this._buildSCBAPack();
        scba.position.set(0, 0.06, 0.0);
        bones.Chest.add(scba);
        const bands = this._buildReflectiveTurnoutBands();
        bands.position.set(0, -0.02, 0.0);
        bones.Chest.add(bands);
      }
      if (bones.Hand_R) {
        const noz = this._buildBrassFogNozzle();
        noz.group.position.set(0, -0.04, -0.03);
        noz.group.rotation.x = -Math.PI * 0.5;
        bones.Hand_R.add(noz.group);
        this.player.nozzleTip = noz.tip;
      }
    }

    this.player.model = rigScene;
    this.player.bones = bones;
    this.player.pelvisRestY = bones.Pelvis ? bones.Pelvis.position.y : 0.94;
    this.player.isSkinnedRig = true;
    this.player.root.add(rigScene);
  }

  _animatePlayer(dt, time, isSpraying) {
    const b = this.player.bones;
    if (!b || !b.Pelvis) return;

    const speed = this.player.moveSpeed;
    const sprint = this.player.isSprinting && speed > 5.8;
    const moveMix = clamp(speed / 4.2, 0, 1);
    const airborne = !this.player.grounded;

    const strideFreq = sprint ? 10.6 : 7.4;
    if (moveMix > 0.04 && !airborne) {
      this.player.walkPhase += dt * strideFreq * clamp(speed / 5.4, 0.45, 1.45);
    }
    const ph = this.player.walkPhase;
    const sinP = Math.sin(ph);
    const cosP = Math.cos(ph);

    // Smooth blend into two-handed hose aiming posture
    this.player.hoseAimBlend = lerp(this.player.hoseAimBlend, isSpraying ? 1.0 : 0.0, Math.min(1, dt * 11.0));
    const hose = this.player.hoseAimBlend;

    // 1. Pelvis bounce, sway & breathing
    const bobAmp = sprint ? 0.068 : 0.038;
    const breath = Math.sin(time * 2.4) * 0.012;
    b.Pelvis.position.y = this.player.pelvisRestY + (airborne ? 0.04 : Math.abs(sinP) * bobAmp * moveMix) + breath * (1 - moveMix);
    b.Pelvis.rotation.y = sinP * (sprint ? 0.10 : 0.06) * moveMix * (1 - hose * 0.65);
    b.Pelvis.rotation.z = cosP * 0.035 * moveMix;

    // 2. Spine & Chest lean / counter-twist / hose nozzle recoil brace
    const fwdLean = (sprint ? 0.19 : 0.07) * moveMix - hose * 0.10;
    if (b.Spine) {
      b.Spine.rotation.x = -fwdLean + breath * 1.4;
      b.Spine.rotation.y = -sinP * 0.09 * moveMix * (1 - hose * 0.7);
    }
    if (b.Chest) {
      b.Chest.rotation.x = -(sprint ? 0.11 : 0.04) * moveMix + breath * 1.8;
      b.Chest.rotation.y = -sinP * 0.07 * moveMix * (1 - hose * 0.75);
    }
    if (b.Head) {
      b.Head.rotation.x = clamp(-this.camPitch * 0.35 * hose, -0.35, 0.35);
      b.Head.rotation.y = (1 - moveMix) * (1 - hose) * Math.sin(time * 0.85) * 0.12;
    }

    // 3. Legs: genuine stride, knee bend, boot planting, or airborne tuck!
    const legSwing = (sprint ? 0.86 : 0.56) * moveMix;
    const kneeMax = (sprint ? 1.22 : 0.72) * moveMix;
    if (airborne) {
      if (b.Thigh_L) b.Thigh_L.rotation.x = 0.42;
      if (b.Thigh_R) b.Thigh_R.rotation.x = -0.18;
      if (b.Shin_L) b.Shin_L.rotation.x = -0.68;
      if (b.Shin_R) b.Shin_R.rotation.x = -0.45;
      if (b.Foot_L) b.Foot_L.rotation.x = 0.15;
      if (b.Foot_R) b.Foot_R.rotation.x = 0.15;
    } else {
      if (b.Thigh_L) b.Thigh_L.rotation.x = sinP * legSwing;
      if (b.Thigh_R) b.Thigh_R.rotation.x = -sinP * legSwing;
      if (b.Shin_L) b.Shin_L.rotation.x = -Math.max(0, -cosP) * kneeMax - 0.06 * moveMix;
      if (b.Shin_R) b.Shin_R.rotation.x = -Math.max(0, cosP) * kneeMax - 0.06 * moveMix;
      if (b.Foot_L) b.Foot_L.rotation.x = Math.max(0, sinP) * 0.22 * moveMix;
      if (b.Foot_R) b.Foot_R.rotation.x = Math.max(0, -sinP) * 0.22 * moveMix;
    }

    // 4. Arms: dynamic running/walking pump smoothly blended with two-handed fog-nozzle aiming!
    const armSwing = (sprint ? 0.88 : 0.48) * moveMix;
    const walkUpperL = -sinP * armSwing;
    const walkUpperR = sinP * armSwing;
    const walkElbowL = (sprint ? 1.28 : 0.34) * moveMix + Math.max(0, -sinP) * 0.32 * moveMix + 0.08;
    const walkElbowR = (sprint ? 1.28 : 0.34) * moveMix + Math.max(0, sinP) * 0.32 * moveMix + 0.08;

    const aimLift = clamp(1.18 - this.camPitch * 0.65, 0.55, 1.75);
    if (b.UpperArm_L) {
      b.UpperArm_L.rotation.x = lerp(walkUpperL, aimLift, hose);
      b.UpperArm_L.rotation.z = lerp(0.08, 0.28, hose);
    }
    if (b.Forearm_L) {
      b.Forearm_L.rotation.x = lerp(walkElbowL, 0.52, hose);
      b.Forearm_L.rotation.y = lerp(0, 0.32, hose);
    }
    if (b.UpperArm_R) {
      b.UpperArm_R.rotation.x = lerp(walkUpperR, aimLift + 0.06, hose);
      b.UpperArm_R.rotation.z = lerp(-0.08, -0.18, hose);
    }
    if (b.Forearm_R) {
      b.Forearm_R.rotation.x = lerp(walkElbowR, 0.38, hose);
      b.Forearm_R.rotation.y = lerp(0, -0.16, hose);
    }
  }

  // ---- Actions & Controls ----
  toggleDriveMode() {
    this.audio.unlock();
    if (this.isDriving) {
      this.isDriving = false;
      this.vehicles.setCockpitView(false);
      this.player.pos.copy(this.vehicles.getEngine9ExitPosition());
      this.player.pos.y = this.world.sampleWalkHeight(this.player.pos.x, this.player.pos.z, this.player.pos.y);
      this.player.velY = 0;
      this.player.grounded = true;
      this.player.yaw = this.vehicles.engine9.yaw;
      this.player.root.visible = !this.firstPerson;
      this.camYaw = this.vehicles.engine9.yaw;
      this.camDist = 5.4;
      this.hud.showRadioMessage("Exited Pierce Engine 9 — On foot with 1-3/4\" attack line ready.");
    } else {
      this.isDriving = true;
      this.player.root.visible = false;
      this.camYaw = this.vehicles.engine9.yaw;
      this.camPitch = 0.22;
      this.camDist = 10.2;
      this.cabLookYaw = 0;
      this.cabLookPitch = -0.04;
      this.orbitIdleTimer = 2.0;
      this.vehicles.setCockpitView(this.firstPerson);
      this.hud.showRadioMessage("Boarding Pierce Engine 9 — WASD or Steer Stick + Gas/Brake Pedals, [V] 3D Cab Cockpit.");
    }
    document.body.classList.toggle("driving-mode", this.isDriving);
    this.hud.resetDrivingTouchState();
  }

  toggleCameraView() {
    this.firstPerson = !this.firstPerson;
    this.player.root.visible = !this.isDriving && !this.firstPerson;
    if (this.isDriving) {
      this.cabLookYaw = 0;
      this.cabLookPitch = -0.04;
      this.vehicles.setCockpitView(this.firstPerson);
      this.hud.showRadioMessage(this.firstPerson ? "Engine 9 Driver Seat — 3D Pierce Enforcer Cockpit" : "Engine 9 3rd-Person Chase Camera");
    } else {
      this.vehicles.setCockpitView(false);
    }
  }

  toggleBayDoor() {
    const open = this.world.toggleBayDoor();
    this.hud.showRadioMessage(`Station 9 Bay 1 Overhead Door: ${open ? "OPENING" : "CLOSING"}`);
  }

  toggleMasterCode3() {
    this.audio.unlock();
    const enable = !this.vehicles.engine9.strobesOn;
    this.vehicles.setStrobes(enable);
    this.hud.showRadioMessage(
      enable
        ? "MASTER LIGHT SWITCH ON — Engine 9 CODE 3 Lights & Wig-Wags Active (Hold GROWLER [Q] or Pull Air Horn Cord)!"
        : "MASTER LIGHT SWITCH OFF — Code 3 emergency lights secured."
    );
  }

  setGrowler(pressed) {
    this.audio.unlock();
    this.vehicles.setGrowler(pressed);
  }

  toggleStrobes() {
    this.audio.unlock();
    const on = this.vehicles.toggleStrobes();
    this.hud.showRadioMessage(`Engine 9 Emergency Lightbar & Wig-Wags: ${on ? "ON" : "OFF"}`);
  }

  toggleSiren() {
    this.audio.unlock();
    const on = this.vehicles.toggleSiren();
    this.hud.showRadioMessage(`Federal Q2B Mechanical Siren: ${on ? "ENGAGED (CODE 3)" : "COASTING DOWN"}`);
  }

  setAirHorn(active) {
    this.audio.unlock();
    this.audio.setAirHorn(active);
  }

  /** A new Engine 9 after the old one is wrecked, or the same one set upright and repaired. */
  dispatchReliefEngine() {
    this.audio.unlock();
    const e9 = this.vehicles.engine9;
    if (this.vehicles.hull <= 15) {
      this.vehicles.dispatchReliefEngine9();
      this.hud.showRadioMessage("Relief Engine 9 on scene, in service. Old rig towed to the shop.");
    } else if (this.isDriving) {
      this.vehicles.resetEngine9(e9.pos.x, e9.pos.z, e9.yaw);
      this.hud.showRadioMessage("Pierce Engine 9 reset upright on road.");
    } else {
      return;
    }
    if (this.isDriving) this.camYaw = e9.yaw;
  }

  dispatchNextFire() {
    this.audio.unlock();
    this.fireSystem.dispatchNextCall(false);
  }

  setWeather(key) {
    this.world.setWeather(key);
    this.audio.setRainAmbience(this.world.isRain);
    this.hud.setActiveWeatherButton(key);
  }

  quickJump(slot, silent = false) {
    if (!silent) this.audio.unlock();

    if (slot === 1) {
      this.isDriving = false;
      this.vehicles.setCockpitView(false);
      this.player.root.visible = !this.firstPerson;
      const x = -30.5;
      const z = 1.6;
      const baseY = this.world.sampleHeight(x, z);
      this.player.pos.set(x, this.world.sampleWalkHeight(x, z, baseY), z);
      this.player.velY = 0;
      this.player.grounded = true;
      this.player.yaw = -Math.PI * 0.42;
      this.camYaw = -Math.PI * 0.42;
      this.camPitch = 0.14;
      this.camDist = 5.6;
      if (!silent) this.hud.showRadioMessage("Station 9 Apron — 1706 SE Cesar E Chavez Blvd");
    } else if (slot === 2) {
      const x = -54.0;
      const z = -156.0;
      const y = this.world.sampleDriveHeight(x, z);
      if (this.isDriving) {
        this.vehicles.resetEngine9(x, z, Math.PI * 0.35);
        this.camYaw = Math.PI * 0.35;
      } else {
        const baseY = this.world.sampleHeight(x, z);
        this.player.pos.set(x, Math.max(y, this.world.sampleWalkHeight(x, z, baseY)), z);
        this.player.velY = 0;
        this.player.grounded = true;
        this.player.yaw = Math.PI * 0.32;
        this.camYaw = Math.PI * 0.32;
      }
      this.camPitch = 0.16;
      if (!silent) this.hud.showRadioMessage("SE Hawthorne Blvd & 39th — Hawthorne Fred Meyer & Hero Corridor");
    } else if (slot === 3) {
      this.isDriving = false;
      this.vehicles.setCockpitView(false);
      this.player.root.visible = !this.firstPerson;
      const x = -36.0;
      const z = 15.0;
      const baseY = this.world.sampleHeight(x, z);
      this.player.pos.set(x, Math.max(this.world.sampleDriveHeight(x, z), this.world.sampleWalkHeight(x, z, baseY)), z);
      this.player.velY = 0;
      this.player.grounded = true;
      this.player.yaw = Math.PI;
      this.camYaw = Math.PI;
      this.camPitch = 0.20;
      this.camDist = 8.5;
      if (!silent) this.hud.showRadioMessage("Emergency & Civic Fleet Showcase — PPB, BearCat, MCSO, Fed SUV, PGE, PBOT, TriMet & Refuse");
    } else if (slot === 4) {
      this.isDriving = false;
      this.vehicles.setCockpitView(false);
      this.player.root.visible = !this.firstPerson;
      const x = -78.0;
      const z = -149.5;
      const baseY = this.world.sampleHeight(x, z);
      this.player.pos.set(x, Math.max(this.world.sampleDriveHeight(x, z), this.world.sampleWalkHeight(x, z, baseY)), z);
      this.player.velY = 0;
      this.player.grounded = true;
      this.player.yaw = 0.0;
      this.camYaw = 0.0;
      this.camPitch = 0.16;
      this.camDist = 3.4; // any further back is inside the shops behind
      if (!silent) this.hud.showRadioMessage("Portland Civilian & Tesla Fleet — Cybertruck 30X Stainless, Model Y, Cybercab, Outback & Rivian");
    } else if (slot === 5) {
      if (!this.fireSystem.activeFire || this.fireSystem.activeFire.extinguished) {
        this.fireSystem.dispatchNextCall(true);
      }
      const fire = this.fireSystem.activeFire;
      const pose = this.fireSystem.getSafeStagingPose();
      if (pose && fire) {
        this.vehicles.resetEngine9(pose.x, pose.z, pose.yaw);
        this.vehicles.engine9.strobesOn = true;
        const aimYaw = Math.atan2(pose.x - fire.pos.x, pose.z - fire.pos.z);
        if (this.isDriving) {
          this.camYaw = aimYaw;
        } else {
          const px = fire.pos.x + Math.sin(aimYaw) * 15.0;
          const pz = fire.pos.z + Math.cos(aimYaw) * 15.0;
          const baseY = this.world.sampleHeight(px, pz);
          this.player.pos.set(px, Math.max(this.world.sampleDriveHeight(px, pz), this.world.sampleWalkHeight(px, pz, baseY)), pz);
          this.player.velY = 0;
          this.player.grounded = true;
          this.player.yaw = aimYaw;
          this.camYaw = aimYaw;
        }
        this.camPitch = 0.14;
        if (!silent) {
          this.hud.showRadioMessage(
            `On Scene: ${fire.target.name} — Hold Click / Space to spray water!`
          );
        }
      }
    }
  }

  _bindInputs() {
    window.addEventListener("resize", () => {
      this.camera.aspect = window.innerWidth / window.innerHeight;
      this.camera.updateProjectionMatrix();
      this.maxDpr = this._pickMaxDpr();
      this.currentDpr = Math.min(this.currentDpr, this.maxDpr);
      this._resizeRenderer();
    });

    window.addEventListener("keydown", (e) => {
      if (e.repeat) return;
      this.audio.unlock();
      const code = e.code;
      this.keys.add(code);

      if (code === "KeyE") this.toggleDriveMode();
      else if (code === "KeyG") this.toggleBayDoor();
      else if (code === "KeyL") this.toggleMasterCode3();
      else if (code === "KeyQ") this.setGrowler(true);
      else if (code === "KeyN") this.dispatchNextFire();
      else if (code === "KeyV") this.toggleCameraView();
      else if (code === "KeyU") this.hud.toggleHudCollapse();
      else if (code === "KeyH") {
        if (this.isDriving) this.setAirHorn(true);
        else this.hud.toggleHudCollapse();
      } else if (code === "KeyF") {
        this.setAirHorn(true);
      } else if (code === "KeyR") {
        this.dispatchReliefEngine();
      } else if (code === "Digit1") this.quickJump(1);
      else if (code === "Digit2") this.quickJump(2);
      else if (code === "Digit3") this.quickJump(3);
      else if (code === "Digit4") this.quickJump(4);
      else if (code === "Digit5") this.quickJump(5);
    });

    window.addEventListener("keyup", (e) => {
      this.keys.delete(e.code);
      if (e.code === "KeyF" || e.code === "KeyH") {
        this.setAirHorn(false);
      } else if (e.code === "KeyQ") {
        this.setGrowler(false);
      }
    });

    this.canvas.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      this.audio.unlock();
      this.mouseDown = true;
      this.isDragging = true;
      this.dragDist = 0;
      this.lastPtrX = e.clientX;
      this.lastPtrY = e.clientY;
      this.canvas.classList.add("dragging");
      if (e.pointerType === "touch") this.lookTouchId = e.pointerId;
    });

    window.addEventListener("pointermove", (e) => {
      if (!this.isDragging) return;
      if (e.pointerType === "touch" && this.lookTouchId !== null && e.pointerId !== this.lookTouchId) return;
      const dx = e.clientX - this.lastPtrX;
      const dy = e.clientY - this.lastPtrY;
      this.lastPtrX = e.clientX;
      this.lastPtrY = e.clientY;
      this.dragDist += Math.hypot(dx, dy);
      if (this.isDriving && this.firstPerson) {
        this.cabLookYaw = clamp(this.cabLookYaw - dx * 0.0045, -1.25, 1.25);
        this.cabLookPitch = clamp(this.cabLookPitch - dy * 0.0038, -0.42, 0.35);
      } else {
        this.camYaw -= dx * 0.0052;
        this.camPitch = clamp(this.camPitch + dy * 0.0042, -0.45, 1.15);
      }
      this.orbitIdleTimer = 0;
    });

    const endPtr = (e) => {
      if (e.pointerType === "touch" && this.lookTouchId !== null && e.pointerId !== this.lookTouchId) return;
      this.mouseDown = false;
      this.isDragging = false;
      this.lookTouchId = null;
      this.canvas.classList.remove("dragging");
    };
    window.addEventListener("pointerup", endPtr);
    window.addEventListener("pointercancel", endPtr);

    this.canvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        this.camDist = clamp(this.camDist + e.deltaY * 0.006, 2.8, 22.0);
      },
      { passive: false }
    );
  }

  _updateOnFoot(dt, gp) {
    const k = this.keys;
    let fwd = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
    let strafe = (k.has("KeyD") || k.has("ArrowRight") ? 1 : 0) - (k.has("KeyA") || k.has("ArrowLeft") ? 1 : 0);

    fwd += this.hud.touchState.moveY;
    strafe += this.hud.touchState.moveX;
    if (gp) {
      fwd += gp.moveY;
      strafe += gp.moveX;
    }

    const len = Math.hypot(fwd, strafe);
    if (len > 1) {
      fwd /= len;
      strafe /= len;
    }

    const sprint = k.has("ShiftLeft") || k.has("ShiftRight");
    const maxSpeed = sprint ? 9.6 : 5.4;
    let actualSpeed = 0;

    if (len > 0.05) {
      const sinY = Math.sin(this.camYaw);
      const cosY = Math.cos(this.camYaw);
      const vx = (-sinY * fwd + cosY * strafe) * maxSpeed;
      const vz = (-cosY * fwd - sinY * strafe) * maxSpeed;
      this.player.pos.x = clamp(this.player.pos.x + vx * dt, -1150, 1150);
      this.player.pos.z = clamp(this.player.pos.z + vz * dt, -1150, 1150);
      this.world.resolveBuildingCollision(this.player.pos, 0.55);

      const moveYaw = Math.atan2(-vx, -vz);
      this.player.yaw = lerpAngle(this.player.yaw, moveYaw, Math.min(1, dt * 11));
      actualSpeed = Math.hypot(vx, vz);
    }

    this.player.moveSpeed = lerp(this.player.moveSpeed, actualSpeed, Math.min(1, dt * 12));
    this.player.isSprinting = sprint;

    const prevY = this.player.pos.y;
    let jumped = false;
    if ((k.has("Space") || gp?.a) && this.player.grounded) {
      this.player.velY = 6.2;
      this.player.grounded = false;
      jumped = true;
    }

    const walkY = this.world.sampleWalkHeight(this.player.pos.x, this.player.pos.z, prevY);

    if (this.player.grounded && !jumped) {
      const dy = walkY - prevY;
      if (dy >= -0.42 && dy <= 0.42) {
        // Smooth stair / ramp / porch step-up & step-down with tight anti-clip floor
        if (dy > 0) {
          const damped = lerp(prevY, walkY, Math.min(1, dt * 24));
          this.player.pos.y = Math.max(damped, walkY - 0.025);
        } else {
          this.player.pos.y = Math.max(walkY, lerp(prevY, walkY, Math.min(1, dt * 22)));
        }
        this.player.velY = 0;
        this.player.grounded = true;
      } else if (dy < -0.42) {
        // Stepped off an elevated landing / balcony — transition cleanly to gravity drop
        this.player.grounded = false;
        this.player.velY -= 16.5 * dt;
        this.player.pos.y += this.player.velY * dt;
      } else {
        this.player.pos.y = walkY;
        this.player.velY = 0;
      }
    } else {
      this.player.velY -= 16.5 * dt;
      this.player.pos.y += this.player.velY * dt;
      const landY = this.world.sampleWalkHeight(this.player.pos.x, this.player.pos.z, Math.max(prevY, this.player.pos.y));
      if (this.player.velY <= 0 && this.player.pos.y <= landY) {
        this.player.pos.y = landY;
        this.player.velY = 0;
        this.player.grounded = true;
      }
    }

    this.player.root.position.copy(this.player.pos);
    this.player.root.rotation.y = this.player.yaw;
  }

  _updateCamera(dt, gp) {
    if (gp && (Math.abs(gp.lookX) > 0.05 || Math.abs(gp.lookY) > 0.05)) {
      if (this.isDriving && this.firstPerson) {
        this.cabLookYaw = clamp(this.cabLookYaw - gp.lookX * dt * 1.9, -1.25, 1.25);
        this.cabLookPitch = clamp(this.cabLookPitch - gp.lookY * dt * 1.4, -0.42, 0.35);
      } else {
        this.camYaw -= gp.lookX * dt * 2.2;
        this.camPitch = clamp(this.camPitch + gp.lookY * dt * 1.6, -0.42, 1.1);
      }
      this.orbitIdleTimer = 0;
    } else {
      this.orbitIdleTimer += dt;
    }

    if (this.isDriving) {
      const e9 = this.vehicles.engine9;
      if (this.orbitIdleTimer > 1.5 && Math.abs(e9.speed) > 1.2) {
        if (this.firstPerson) {
          this.cabLookYaw = lerp(this.cabLookYaw, 0, Math.min(1, dt * 3.0));
          this.cabLookPitch = lerp(this.cabLookPitch, -0.04, Math.min(1, dt * 3.0));
        } else {
          this.camYaw = lerpAngle(this.camYaw, e9.yaw, Math.min(1, dt * 2.4));
        }
      }

      if (this.firstPerson) {
        // Real 3D Pierce Enforcer Interior Driver Seat Camera (looking over steering wheel, gauges & BOEC MDT!)
        if (!e9.inCockpitView) this.vehicles.setCockpitView(true);
        if (this.camera.fov !== 74) {
          this.camera.fov = 74;
          this.camera.updateProjectionMatrix();
        }
        this.vehicles.getCabCameraPose(this._tmpCabPos, this._tmpCabQuat);
        this.camera.position.copy(this._tmpCabPos);
        this._tmpEuler.set(this.cabLookPitch, this.cabLookYaw, 0, "YXZ");
        this._tmpLookQuat.setFromEuler(this._tmpEuler);
        this.camera.quaternion.copy(this._tmpCabQuat).multiply(this._tmpLookQuat);
      } else {
        if (e9.inCockpitView) this.vehicles.setCockpitView(false);
        if (this.camera.fov !== 62) {
          this.camera.fov = 62;
          this.camera.updateProjectionMatrix();
        }
        const dist = clamp(this.camDist + Math.abs(e9.speed) * 0.08, 7.2, 22.0);
        this._tmpCamTarget.set(e9.pos.x, e9.pos.y + 2.55, e9.pos.z);
        const cx = this._tmpCamTarget.x + Math.sin(this.camYaw) * Math.cos(this.camPitch) * dist;
        const cy = this._tmpCamTarget.y + Math.sin(this.camPitch) * dist + 1.2;
        const cz = this._tmpCamTarget.z + Math.cos(this.camYaw) * Math.cos(this.camPitch) * dist;
        const minGround = this.world.sampleHeight(cx, cz) + 0.85;
        this.camera.position.set(cx, Math.max(cy, minGround), cz);
        this.camera.lookAt(this._tmpCamTarget);
      }
    } else {
      if (this.vehicles.engine9.inCockpitView) this.vehicles.setCockpitView(false);
      if (this.camera.fov !== 62) {
        this.camera.fov = 62;
        this.camera.updateProjectionMatrix();
      }
      if (this.firstPerson) {
        this.camera.position.set(this.player.pos.x, this.player.pos.y + 1.66, this.player.pos.z);
        const lx = this.camera.position.x - Math.sin(this.camYaw) * Math.cos(this.camPitch) * 10;
        const ly = this.camera.position.y - Math.sin(this.camPitch) * 10;
        const lz = this.camera.position.z - Math.cos(this.camYaw) * Math.cos(this.camPitch) * 10;
        this.camera.lookAt(lx, ly, lz);
      } else {
        const dist = clamp(this.camDist, 2.8, 16.0);
        this._tmpCamTarget.set(this.player.pos.x, this.player.pos.y + 1.55, this.player.pos.z);
        const cx = this._tmpCamTarget.x + Math.sin(this.camYaw) * Math.cos(this.camPitch) * dist;
        const cy = this._tmpCamTarget.y + Math.sin(this.camPitch) * dist + 0.65;
        const cz = this._tmpCamTarget.z + Math.cos(this.camYaw) * Math.cos(this.camPitch) * dist;
        const minGround = this.world.sampleWalkHeight(cx, cz, this.player.pos.y) + 0.65;
        this.camera.position.set(cx, Math.max(cy, minGround), cz);
        this.camera.lookAt(this._tmpCamTarget);
      }
    }
  }

  _startLoop() {
    let last = performance.now();
    const tick = (now) => {
      requestAnimationFrame(tick);
      const dt = Math.min((now - last) * 0.001, 0.05);
      last = now;
      const time = now * 0.001;

      const gp = this.hud.pollGamepad();
      if (gp) {
        if (gp.x && !this.gpPrevButtons.x) this.toggleDriveMode();
        if (gp.y && !this.gpPrevButtons.y) this.toggleStrobes();
        this.gpPrevButtons.x = gp.x;
        this.gpPrevButtons.y = gp.y;
      }

      // Pressurized Water Hose (Left Click hold or Space / Touch Spray)
      const clickHose = this.mouseDown && this.dragDist < 14;
      const spraying = this.hud.touchState.spraying ||
        (this.isDriving ? (this.keys.has("Space") || clickHose) : (clickHose || Boolean(gp && gp.rt > 0.3)));

      // Driving vs On-Foot updates
      let driveInput = null;
      if (this.isDriving) {
        const k = this.keys;
        const ts = this.hud.touchState;
        let throttle = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
        let steer = (k.has("KeyD") || k.has("ArrowRight") ? 1 : 0) - (k.has("KeyA") || k.has("ArrowLeft") ? 1 : 0);
        if (ts.gas) throttle += 1.0;
        if (ts.brake) throttle -= 1.0;
        throttle += ts.moveY;
        steer += ts.steerX + ts.moveX;
        if (gp) {
          throttle += gp.rt - gp.lt + gp.moveY;
          steer += gp.moveX;
        }
        const pedalHardBrake = ts.brake && this.vehicles.engine9.speed > 1.8;
        driveInput = {
          throttle: clamp(throttle, -1, 1),
          steer: clamp(steer, -1, 1),
          brake: k.has("ShiftLeft") || k.has("ShiftRight") || pedalHardBrake,
        };
      } else {
        this._updateOnFoot(dt, gp);
        if (spraying) {
          this.player.yaw = lerpAngle(this.player.yaw, this.camYaw, Math.min(1, dt * 12));
          this.player.root.rotation.y = this.player.yaw;
        }
        this._animatePlayer(dt, time, spraying);
      }

      // Update Vehicles (with full solid-mass crash, destruction, hydrant geyser & fire damage physics!), World, and Camera
      const fire = this.fireSystem.activeFire;
      const focusPos = this.isDriving ? this.vehicles.engine9.pos : this.player.pos;
      this.vehicles.update(dt, time, this.isDriving, driveInput, fire, focusPos);
      this.landmarkStreamTimer += dt;
      if (this.landmarkStreamTimer >= 0.65) {
        this.landmarkStreamTimer = 0;
        this._updateProximityLandmarks(focusPos);
      }
      this.world.update(dt, focusPos, {
        time,
        firePos: fire ? fire.pos : null,
        fireActive: Boolean(fire && !fire.extinguished),
        engine9Pos: this.vehicles.engine9.pos,
        code3Active: this.vehicles.engine9.strobesOn || this.vehicles.engine9.sirenOn,
        viewDir: this._viewDir,
      });
      this._updateCamera(dt, gp);
      const shake = this.vehicles.consumeCameraShake(dt);
      if (shake > 0.002) {
        this.camera.position.x += (Math.random() - 0.5) * shake * 0.45;
        this.camera.position.y += (Math.random() - 0.5) * shake * 0.38;
        this.camera.position.z += (Math.random() - 0.5) * shake * 0.45;
      }
      // The shadow box follows where the camera looks, on the ground plane
      this.camera.getWorldDirection(this._viewDir).setY(0).normalize();

      // Compute exact nozzle world origin (deck gun in Engine 9 or firefighter's hand-held brass fog nozzle!)
      if (this.isDriving) {
        const deck = this.vehicles.getDeckGunNozzle();
        this._tmpNozzle.copy(deck.origin);
        this.camera.getWorldDirection(this._tmpAimDir);
        this._tmpAimDir.y = clamp(this._tmpAimDir.y + 0.12, -0.2, 0.55);
        this._tmpAimDir.normalize();
      } else {
        if (!this.firstPerson && this.player.nozzleTip) {
          this.player.root.updateMatrixWorld(true);
          this.player.nozzleTip.getWorldPosition(this._tmpNozzle);
        } else {
          this._tmpNozzle.set(this.player.pos.x, this.player.pos.y + 1.32, this.player.pos.z);
        }
        this.camera.getWorldDirection(this._tmpAimDir);
        this._tmpAimDir.y = clamp(this._tmpAimDir.y + 0.08, -0.35, 0.65);
        this._tmpAimDir.normalize();
      }

      this.fireSystem.update(dt, time, spraying, this._tmpNozzle, this._tmpAimDir, focusPos);
      this.audio.update(dt, time);

      // Render frame at full Retina quality
      this._renderFrame();

      // Conservative Retina DPR guard (keeps 2.0 on M1+ iPad/Desktop; only steps down if FPS truly drops < 24!)
      this.fpsFrames++;
      this.fpsTimer += dt;
      if (this.fpsTimer >= 0.8) {
        this.currentFps = Math.round(this.fpsFrames / this.fpsTimer);
        this.fpsFrames = 0;
        this.fpsTimer = 0;
        if (this.currentFps < 24) {
          this.lowFpsStreak++;
          if (this.lowFpsStreak >= 2 && this.currentDpr > 1.25) {
            this.currentDpr = Math.max(1.25, this.currentDpr - 0.25);
            this._resizeRenderer();
            this.lowFpsStreak = 0;
          }
        } else {
          this.lowFpsStreak = 0;
          if (this.currentFps >= 48 && this.currentDpr < this.maxDpr) {
            this.currentDpr = Math.min(this.maxDpr, this.currentDpr + 0.25);
            this._resizeRenderer();
          }
        }
      }

      this.hudUpdateTimer += dt;
      if (this.hudUpdateTimer >= 0.22) {
        this.hudUpdateTimer = 0;
        const loc = this.world.getNearestStreetAndLandmark(focusPos.x, focusPos.z);
        const info = this.renderer.info.render;
        const distToRig = this.player.pos.distanceTo(this.vehicles.engine9.pos);
        if (!this.isDriving && distToRig < 8.5) {
          this.hud.setContextPrompt("Press [E] to Board & Drive Pierce Engine 9");
        } else {
          this.hud.setContextPrompt("");
        }

        const fireHud = this.fireSystem.getHudState(focusPos);
        this.hud.update({
          fps: this.currentFps,
          drawCalls: info.calls,
          triangles: info.triangles,
          fleetLoaded: this.vehicles.fleetLoadedCount,
          fleetTotal: this.vehicles.fleetTotalCount,
          isDriving: this.isDriving,
          camLabel: this.firstPerson ? (this.isDriving ? "1P CAB" : "1P VIEW") : "3P CHASE",
          street: loc.street,
          landmark: loc.landmark,
          speedMps: this.isDriving ? this.vehicles.engine9.speed : 0,
          spraying,
          strobesOn: this.vehicles.engine9.strobesOn,
          sirenOn: this.vehicles.engine9.sirenOn,
          hullPct: this.vehicles.hull,
          bay1Open: this.world.bay1Open,
          fire: fireHud,
        });

        // Show live Desktop World + Fleet streaming progress cleanly in top-right HUD telemetry badge!
        if (this.hud.el.fleet) {
          this.hud.el.fleet.textContent = `World ${this.worldLoadedCount}/${this.worldTotalCount} · Fleet ${this.vehicles.fleetLoadedCount}/${this.vehicles.fleetTotalCount}`;
        }

        // Refresh Engine 9 cab live BOEC MDT CAD screen when driving in 1P cockpit!
        if (this.isDriving && this.firstPerson) {
          this.vehicles.updateCockpitMDT({
            street: loc.street,
            fireName: fireHud.name,
            distM: fireHud.distM,
            speedMph: Math.abs(this.vehicles.engine9.speed) * 2.23694,
            strobesOn: this.vehicles.engine9.strobesOn,
            sirenOn: this.vehicles.engine9.sirenOn,
          });
        }
      }
    };
    requestAnimationFrame(tick);
  }
}

function shouldGateMobileBrowser() {
  const isStandalone =
    window.matchMedia("(display-mode: standalone)").matches ||
    window.matchMedia("(display-mode: fullscreen)").matches ||
    window.navigator.standalone === true;
  if (isStandalone) return false;
  const ua = navigator.userAgent || "";
  const minScreen = Math.min(window.screen?.width || window.innerWidth, window.screen?.height || window.innerHeight);
  // Phones (iPhone/iPod/Android phones) MUST install & launch from Home Screen PWA; iPads (minScreen >= 744) & Desktop play directly in landscape browser!
  const isPhone = /iPhone|iPod/i.test(ua) || (/Android/i.test(ua) && (/Mobile/i.test(ua) || minScreen < 620));
  return isPhone;
}

if (shouldGateMobileBrowser()) {
  const gate = document.getElementById("pwa-mobile-gate");
  const boot = document.getElementById("boot-overlay");
  if (boot) boot.style.display = "none";
  if (gate) gate.classList.add("active");
  const installBtn = document.getElementById("btn-pwa-install");
  window.addEventListener("beforeinstallprompt", (ev) => {
    ev.preventDefault();
    if (installBtn) {
      installBtn.style.display = "block";
      installBtn.onclick = async () => {
        ev.prompt();
        await ev.userChoice;
      };
    }
  });
} else {
  const sim = new Station9Simulator();
  sim.boot();
}
