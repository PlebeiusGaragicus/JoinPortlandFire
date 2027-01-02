import * as THREE from "three";
import { WorldManager } from "./world.js";
import { AssetLoader, VehicleSystem, FLEET_SPECS } from "./vehicles.js";
import { FireAndHoseSystem } from "./fire_and_hose.js";
import { AudioEngine, HUDController } from "./ui_and_audio.js";

const DEFAULT_CORE = [
  { id: "station9_hero", file: "station9_hero.glb" },
  { id: "station9_bay1_door", file: "station9_bay1_door.glb" },
  { id: "engine9_exterior_pierce", file: "engine9_exterior_pierce.glb" },
  { id: "firefighter_player", file: "firefighter_player.glb" },
  { id: "fire_hydrant_real", file: "fire_hydrant_real.glb" },
];

const DEFAULT_LANDMARKS = [
  { id: "v15_fred_meyer_hero", file: "v15_fred_meyer_hero.glb" },
];

const DEFAULT_FLEET = Object.keys(FLEET_SPECS).map((id) => ({
  id,
  file: `${id}.glb`,
  label: FLEET_SPECS[id].label,
}));

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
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

class Station9Simulator {
  constructor() {
    this.canvas = document.getElementById("viewport");
    this.audio = new AudioEngine();
    this.hud = new HUDController({
      onDispatch: () => this.dispatchNextFire(),
      onBayDoor: () => this.toggleBayDoor(),
      onLights: () => this.toggleStrobes(),
      onSiren: () => this.toggleSiren(),
      onDriveToggle: () => this.toggleDriveMode(),
      onCameraToggle: () => this.toggleCameraView(),
      onHorn: (down) => this.setAirHorn(down),
      onQuickJump: (slot) => this.quickJump(slot),
      onWeather: (key) => this.setWeather(key),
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
    this.camYaw = -Math.PI * 0.42; // Looking East-Northeast toward Station 9 Bay 1 & Engine 9!
    this.camPitch = 0.14;
    this.orbitIdleTimer = 0;

    // On-foot firefighter state
    this.player = {
      root: new THREE.Group(),
      pos: new THREE.Vector3(-30.2, 48.7, 0.5),
      velY: 0,
      yaw: -Math.PI * 0.42,
      grounded: true,
      model: null,
    };

    // FPS & adaptive DPR tracking
    this.maxDpr = Math.min(window.devicePixelRatio || 1, 2.0);
    this.currentDpr = this.maxDpr;
    this.fpsFrames = 0;
    this.fpsTimer = 0;
    this.currentFps = 60;
    this.hudUpdateTimer = 0;
    this.gpPrevButtons = { x: false, y: false, a: false };

    this._tmpCamTarget = new THREE.Vector3();
    this._tmpAimDir = new THREE.Vector3();
    this._tmpNozzle = new THREE.Vector3();
  }

  async boot() {
    try {
      this.hud.setBootProgress(10, "Checking GPU capabilities...");
      const hasWebGPU = Boolean(navigator.gpu);
      this.hud.setRendererBadge(hasWebGPU ? "WebGPU Ready · WebGL2 PBR" : "WebGL2 PBR");

      // High-craft WebGL2 PBR Renderer (zero black-screens across Safari/Chrome/Firefox/iOS!)
      this.renderer = new THREE.WebGLRenderer({
        canvas: this.canvas,
        antialias: true,
        powerPreference: "high-performance",
      });
      this.renderer.setPixelRatio(this.currentDpr);
      this.renderer.setSize(window.innerWidth, window.innerHeight);
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.08;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(62, window.innerWidth / window.innerHeight, 0.15, 2400);

      this.hud.setBootProgress(22, "Fetching FMA 09 GIS terrain & asset manifest...");
      const [runtimeData, manifest] = await Promise.all([
        fetchJsonSafe("./data/sim_runtime_web.json"),
        fetchJsonSafe("./assets/manifest.json"),
      ]);
      this.runtimeData = runtimeData || {};
      this.manifest = manifest || {};

      this.hud.setBootProgress(42, "Building USGS 3DEP DEM terrain, roads & Portland FMA 09...");
      this.world = new WorldManager(this.scene, this.renderer, this.runtimeData);
      this.vehicles = new VehicleSystem(this.scene, this.world, this.audio);
      this.fireSystem = new FireAndHoseSystem(
        this.scene,
        this.world,
        this.runtimeData,
        this.audio,
        (msg) => this.hud.showRadioMessage(msg)
      );

      this._initPlayerRig();
      this._bindInputs();
      this.assetLoader = new AssetLoader();

      // Phase 1: Core GLBs (Station 9, Bay 1 Door, Pierce Engine 9, Firefighter, Fire Hydrant)
      this.hud.setBootProgress(62, "Streaming Station 9, Pierce Engine 9 & core hero GLBs...");
      const coreItems = Array.isArray(this.manifest.core) && this.manifest.core.length ? this.manifest.core : DEFAULT_CORE;
      let coreDone = 0;
      await Promise.all(
        coreItems.map(async (item) => {
          const url = `./assets/${item.file}`;
          const glb = await this.assetLoader.loadGLB(url);
          this._mountCoreAsset(item.id, glb);
          coreDone++;
          this.hud.setBootProgress(62 + (coreDone / coreItems.length) * 34, `Loaded ${item.id} (${coreDone}/${coreItems.length})`);
        })
      );

      // Ensure hydrants are always mounted (real GLB if loaded, procedural fallback otherwise)
      if (!this.world.hydrantInstanced) {
        this.world.installHydrantsFromGLB(null);
      }

      // Snap player cleanly onto Station 9 apron looking at Bay 1 & Engine 9
      this.quickJump(1, true);

      this.hud.setBootProgress(100, "Station 9 FMA 09 Simulator Ready!");
      this._startLoop();
      setTimeout(() => this.hud.hideBoot(), 220);

      // Phase 2: Stream Landmarks (Fred Meyer Hero) & all 18 Fleet GLBs in background without blocking!
      this._streamBackgroundAssets();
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

  async _streamBackgroundAssets() {
    const landmarks = Array.isArray(this.manifest.landmarks) && this.manifest.landmarks.length
      ? this.manifest.landmarks
      : DEFAULT_LANDMARKS;
    const fleet = Array.isArray(this.manifest.fleet) && this.manifest.fleet.length
      ? this.manifest.fleet
      : DEFAULT_FLEET;

    this.vehicles.fleetTotalCount = fleet.length;

    // Load Hawthorne Fred Meyer hero landmark first
    for (const lm of landmarks) {
      const glb = await this.assetLoader.loadGLB(`./assets/${lm.file}`);
      if (glb && lm.id === "v15_fred_meyer_hero") {
        this.world.mountFredMeyerHero(glb);
      }
    }

    // Stream fleet GLBs with 2 concurrent fetches so 60 FPS stays butter-smooth
    const queue = [...fleet];
    const worker = async () => {
      while (queue.length > 0) {
        const item = queue.shift();
        if (!item) break;
        const glb = await this.assetLoader.loadGLB(`./assets/${item.file}`);
        if (glb) {
          this.vehicles.registerFleetTemplate(item.id, glb);
        }
      }
    };
    await Promise.all([worker(), worker()]);
  }

  // ---- On-Foot Firefighter Rig ----
  _initPlayerRig() {
    this.player.root.name = "Firefighter_Player";
    const turnoutMat = new THREE.MeshStandardMaterial({ color: 0xc29b59, roughness: 0.75 });
    const helmetMat = new THREE.MeshStandardMaterial({ color: 0xd92626, roughness: 0.35, metalness: 0.2 });
    const fallback = new THREE.Group();
    const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.24, 0.86, 4, 8), turnoutMat);
    torso.position.y = 0.92;
    torso.castShadow = true;
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.18, 10, 8), helmetMat);
    head.position.y = 1.62;
    head.castShadow = true;
    fallback.add(torso, head);
    this.player.model = fallback;
    this.player.root.add(fallback);
    this.scene.add(this.player.root);
  }

  _mountPlayerGLB(gltfScene) {
    if (!gltfScene) return;
    if (this.player.model) this.player.root.remove(this.player.model);
    gltfScene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(gltfScene);
    const h = box.max.y - box.min.y;
    if (h > 0.2) {
      const scale = 1.78 / h;
      gltfScene.scale.setScalar(scale);
      gltfScene.position.y = -box.min.y * scale;
    }
    gltfScene.traverse((o) => {
      if (o.isMesh) {
        o.castShadow = true;
        o.receiveShadow = true;
      }
    });
    this.player.model = gltfScene;
    this.player.root.add(gltfScene);
  }

  // ---- Actions & Controls ----
  toggleDriveMode() {
    this.audio.unlock();
    if (this.isDriving) {
      this.isDriving = false;
      this.player.pos.copy(this.vehicles.getEngine9ExitPosition());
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
      this.orbitIdleTimer = 2.0;
      this.hud.showRadioMessage("Boarding Pierce Engine 9 — WASD to drive, [L] Strobes, [Q] Q2B Siren, [Space] Deck Gun.");
    }
  }

  toggleCameraView() {
    this.firstPerson = !this.firstPerson;
    this.player.root.visible = !this.isDriving && !this.firstPerson;
  }

  toggleBayDoor() {
    const open = this.world.toggleBayDoor();
    this.hud.showRadioMessage(`Station 9 Bay 1 Overhead Door: ${open ? "OPENING" : "CLOSING"}`);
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
      // [1] Station 9 Apron (looking at open Bay 1 + Pierce Engine 9 + Firefighter)
      this.isDriving = false;
      this.player.root.visible = !this.firstPerson;
      const x = -30.5;
      const z = 1.6;
      this.player.pos.set(x, this.world.sampleHeight(x, z), z);
      this.player.yaw = -Math.PI * 0.42;
      this.camYaw = -Math.PI * 0.42;
      this.camPitch = 0.14;
      this.camDist = 5.6;
      if (!silent) this.hud.showRadioMessage("Station 9 Apron — 1706 SE Cesar E Chavez Blvd");
    } else if (slot === 2) {
      // [2] Hawthorne & 39th / Fred Meyer Commercial Corridor
      const x = -54.0;
      const z = -156.0;
      const y = this.world.sampleDriveHeight(x, z);
      if (this.isDriving) {
        this.vehicles.resetEngine9(x, z, Math.PI * 0.35);
        this.camYaw = Math.PI * 0.35;
      } else {
        this.player.pos.set(x, y, z);
        this.player.yaw = Math.PI * 0.32;
        this.camYaw = Math.PI * 0.32;
      }
      this.camPitch = 0.16;
      if (!silent) this.hud.showRadioMessage("SE Hawthorne Blvd & 39th — Hawthorne Fred Meyer Hero Corridor");
    } else if (slot === 3) {
      // [3] Emergency & Civic Fleet Lineup (staged cleanly on paved SE Chavez Blvd)
      this.isDriving = false;
      this.player.root.visible = !this.firstPerson;
      const x = -36.0;
      const z = 15.0;
      this.player.pos.set(x, this.world.sampleDriveHeight(x, z), z);
      this.player.yaw = Math.PI;
      this.camYaw = Math.PI;
      this.camPitch = 0.20;
      this.camDist = 8.5;
      if (!silent) this.hud.showRadioMessage("Emergency & Civic Fleet Showcase — PPB, BearCat, MCSO, Fed SUV, PGE, PBOT, TriMet & Refuse");
    } else if (slot === 4) {
      // [4] Portland Civilian & Tesla Lineup (Cybertruck, Model Y, Cybercab, Outback, Prius, CR-V, Rivian, F-150, Sprinter)
      this.isDriving = false;
      this.player.root.visible = !this.firstPerson;
      const x = -78.0;
      const z = -144.0;
      this.player.pos.set(x, this.world.sampleDriveHeight(x, z), z);
      this.player.yaw = 0.0;
      this.camYaw = 0.0;
      this.camPitch = 0.16;
      this.camDist = 8.5;
      if (!silent) this.hud.showRadioMessage("Portland Civilian & Tesla Fleet — Cybertruck 30X Stainless, Model Y, Cybercab, Outback & Rivian");
    } else if (slot === 5) {
      // [5] Active 911 Structure Fire Dispatch Scene (framed cleanly facing live flames & smoke!)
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
          this.player.pos.set(px, this.world.sampleDriveHeight(px, pz), pz);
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
      this.renderer.setSize(window.innerWidth, window.innerHeight);
    });

    window.addEventListener("keydown", (e) => {
      if (e.repeat) return;
      this.audio.unlock();
      const code = e.code;
      this.keys.add(code);

      if (code === "KeyE") this.toggleDriveMode();
      else if (code === "KeyG") this.toggleBayDoor();
      else if (code === "KeyL") this.toggleStrobes();
      else if (code === "KeyQ") this.toggleSiren();
      else if (code === "KeyN") this.dispatchNextFire();
      else if (code === "KeyV") this.toggleCameraView();
      else if (code === "KeyU") this.hud.toggleHudCollapse();
      else if (code === "KeyH") {
        if (this.isDriving) this.setAirHorn(true);
        else this.hud.toggleHudCollapse();
      } else if (code === "KeyF") {
        this.setAirHorn(true);
      } else if (code === "KeyR" && this.isDriving) {
        this.vehicles.resetEngine9(this.vehicles.engine9.pos.x, this.vehicles.engine9.pos.z, this.vehicles.engine9.yaw);
        this.hud.showRadioMessage("Pierce Engine 9 reset upright on road.");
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
      }
    });

    // Mouse drag look + left-click pressurized water hose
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
      this.camYaw -= dx * 0.0052;
      this.camPitch = clamp(this.camPitch + dy * 0.0042, -0.45, 1.15);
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
    const speed = sprint ? 9.6 : 5.4;

    if (len > 0.05) {
      const sinY = Math.sin(this.camYaw);
      const cosY = Math.cos(this.camYaw);
      // Forward along camera look (-sinY, -cosY), right (+cosY, -sinY)
      const vx = (-sinY * fwd + cosY * strafe) * speed;
      const vz = (-cosY * fwd - sinY * strafe) * speed;
      this.player.pos.x = clamp(this.player.pos.x + vx * dt, -1150, 1150);
      this.player.pos.z = clamp(this.player.pos.z + vz * dt, -1150, 1150);
      this.world.resolveBuildingCollision(this.player.pos, 0.55);

      const moveYaw = Math.atan2(-vx, -vz);
      this.player.yaw = lerpAngle(this.player.yaw, moveYaw, Math.min(1, dt * 11));
    }

    // Jump & gravity
    if ((k.has("Space") || gp?.a) && this.player.grounded) {
      this.player.velY = 6.2;
      this.player.grounded = false;
    }
    this.player.velY -= 16.5 * dt;
    this.player.pos.y += this.player.velY * dt;

    const groundY = this.world.sampleHeight(this.player.pos.x, this.player.pos.z);
    if (this.player.pos.y <= groundY) {
      this.player.pos.y = groundY;
      this.player.velY = 0;
      this.player.grounded = true;
    }

    this.player.root.position.copy(this.player.pos);
    this.player.root.rotation.y = this.player.yaw;
  }

  _updateCamera(dt, gp) {
    if (gp && (Math.abs(gp.lookX) > 0.05 || Math.abs(gp.lookY) > 0.05)) {
      this.camYaw -= gp.lookX * dt * 2.2;
      this.camPitch = clamp(this.camPitch + gp.lookY * dt * 1.6, -0.42, 1.1);
      this.orbitIdleTimer = 0;
    } else {
      this.orbitIdleTimer += dt;
    }

    if (this.isDriving) {
      const e9 = this.vehicles.engine9;
      // Gently re-center behind Pierce Engine 9 when driving forward after 1.5s without manual orbit
      if (this.orbitIdleTimer > 1.5 && Math.abs(e9.speed) > 1.2) {
        this.camYaw = lerpAngle(this.camYaw, e9.yaw, Math.min(1, dt * 2.4));
      }

      if (this.firstPerson) {
        // Cab / Hood tactical driving view
        const eyeOffset = new THREE.Vector3(-0.48, 2.38, -2.55).applyAxisAngle(new THREE.Vector3(0, 1, 0), e9.yaw);
        this.camera.position.copy(e9.pos).add(eyeOffset);
        const lookPt = new THREE.Vector3(-Math.sin(e9.yaw), -0.05, -Math.cos(e9.yaw)).multiplyScalar(25).add(this.camera.position);
        this.camera.lookAt(lookPt);
      } else {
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
        const minGround = this.world.sampleHeight(cx, cz) + 0.65;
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

      // Driving inputs
      let driveInput = null;
      if (this.isDriving) {
        const k = this.keys;
        let throttle = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
        let steer = (k.has("KeyD") || k.has("ArrowRight") ? 1 : 0) - (k.has("KeyA") || k.has("ArrowLeft") ? 1 : 0);
        throttle += this.hud.touchState.moveY;
        steer += this.hud.touchState.moveX;
        if (gp) {
          throttle += gp.rt - gp.lt + gp.moveY;
          steer += gp.moveX;
        }
        driveInput = { throttle, steer, brake: k.has("ShiftLeft") || k.has("ShiftRight") };
      } else {
        this._updateOnFoot(dt, gp);
      }

      // Update Vehicles, World, Camera
      this.vehicles.update(dt, time, this.isDriving, driveInput);
      const focusPos = this.isDriving ? this.vehicles.engine9.pos : this.player.pos;
      this.world.update(dt, focusPos);
      this._updateCamera(dt, gp);

      // Pressurized Water Hose (Left Click hold on foot or Space / Touch Spray on foot or deck gun!)
      const clickHose = this.mouseDown && this.dragDist < 14;
      const spraying = this.hud.touchState.spraying ||
        (this.isDriving ? (this.keys.has("Space") || clickHose) : (clickHose || Boolean(gp && gp.rt > 0.3)));

      if (this.isDriving) {
        const deck = this.vehicles.getDeckGunNozzle();
        this._tmpNozzle.copy(deck.origin);
        this.camera.getWorldDirection(this._tmpAimDir);
        this._tmpAimDir.y = clamp(this._tmpAimDir.y + 0.12, -0.2, 0.55);
        this._tmpAimDir.normalize();
      } else {
        this._tmpNozzle.set(this.player.pos.x, this.player.pos.y + 1.28, this.player.pos.z);
        this.camera.getWorldDirection(this._tmpAimDir);
        this._tmpAimDir.y = clamp(this._tmpAimDir.y + 0.08, -0.35, 0.65);
        this._tmpAimDir.normalize();
        if (spraying) {
          this.player.yaw = lerpAngle(this.player.yaw, this.camYaw, Math.min(1, dt * 12));
          this.player.root.rotation.y = this.player.yaw;
        }
      }

      this.fireSystem.update(dt, time, spraying, this._tmpNozzle, this._tmpAimDir, focusPos);
      this.audio.update(dt, time);

      // Render frame
      this.renderer.render(this.scene, this.camera);

      // Adaptive DPR & Telemetry (updated 4x/sec for zero DOM overhead)
      this.fpsFrames++;
      this.fpsTimer += dt;
      if (this.fpsTimer >= 0.75) {
        this.currentFps = Math.round(this.fpsFrames / this.fpsTimer);
        this.fpsFrames = 0;
        this.fpsTimer = 0;
        if (this.currentFps < 44 && this.currentDpr > 1.0) {
          this.currentDpr = Math.max(1.0, this.currentDpr - 0.25);
          this.renderer.setPixelRatio(this.currentDpr);
        } else if (this.currentFps >= 57 && this.currentDpr < this.maxDpr) {
          this.currentDpr = Math.min(this.maxDpr, this.currentDpr + 0.15);
          this.renderer.setPixelRatio(this.currentDpr);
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

        this.hud.update({
          fps: this.currentFps,
          drawCalls: info.calls,
          triangles: info.triangles,
          fleetLoaded: this.vehicles.fleetLoadedCount,
          fleetTotal: this.vehicles.fleetTotalCount,
          isDriving: this.isDriving,
          camLabel: this.firstPerson ? "1P VIEW" : "3P CHASE",
          street: loc.street,
          landmark: loc.landmark,
          speedMps: this.isDriving ? this.vehicles.engine9.speed : 0,
          spraying,
          strobesOn: this.vehicles.engine9.strobesOn,
          sirenOn: this.vehicles.engine9.sirenOn,
          bay1Open: this.world.bay1Open,
          fire: this.fireSystem.getHudState(focusPos),
        });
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
