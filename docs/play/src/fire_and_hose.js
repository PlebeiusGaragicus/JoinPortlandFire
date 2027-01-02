import * as THREE from "three";

const FALLBACK_DISPATCH_TARGETS = [
  { name: "Hawthorne Fred Meyer Loading Dock", category: "Commercial Structure Fire", x: -64.0, z: -182.0, eta_min: 0.7, dist_km: 0.18 },
  { name: "3702 SE Hawthorne — Bagdad Theater", category: "2-Alarm Commercial Fire", x: -244.0, z: -145.0, eta_min: 1.1, dist_km: 0.28 },
  { name: "1705 SE 39th Ave — Chavez Residence", category: "Residential Structure Fire", x: -58.0, z: -16.0, eta_min: 0.3, dist_km: 0.05 },
  { name: "SE 39th & Hawthorne — Commercial Corner", category: "Electrical / Vehicle Fire", x: -24.0, z: -142.0, eta_min: 0.6, dist_km: 0.15 },
  { name: "Belmont Library & 39th Plaza", category: "Commercial Structure Fire", x: -42.0, z: -516.0, eta_min: 1.5, dist_km: 0.52 },
  { name: "Tom's Restaurant — 39th & Division", category: "Kitchen Grease Fire", x: -45.0, z: 623.0, eta_min: 1.5, dist_km: 0.63 },
];

export class FireAndHoseSystem {
  constructor(scene, world, runtimeData, audio, onRadioMessage) {
    this.scene = scene;
    this.world = world;
    this.audio = audio;
    this.onRadioMessage = onRadioMessage || (() => {});

    this.targets = this._buildTargets(runtimeData);
    this.targetIndex = -1;
    this.knockdowns = 0;

    this.activeFire = null; // { target, pos, intensity (0..1), extinguished, radius }
    this.isSpraying = false;
    this.waterPressurePsi = 125;

    this._createParticleTextures();
    this._buildFireVisuals();
    this._buildHoseStream();
    this._buildWaypointBeacon();

    // Start with an active fire right near Station 9 / Hawthorne so [5] and fire combat work immediately!
    this.dispatchNextCall(true);
  }

  _buildTargets(runtimeData) {
    const out = [...FALLBACK_DISPATCH_TARGETS];
    const raw = Array.isArray(runtimeData?.dispatch_targets) ? runtimeData.dispatch_targets : [];
    for (const t of raw) {
      if (!t || !t.name) continue;
      const x = Number(t.x ?? 0);
      const z = Number(t.z ?? 0);
      if (Math.abs(x) > 1200 || Math.abs(z) > 1200) continue;
      out.push({
        name: String(t.name),
        category: String(t.category || "Structure Fire"),
        x,
        z,
        y: Number(t.y ?? this.world.sampleHeight(x, z)),
        eta_min: Number(t.eta_min ?? 1.2),
        dist_km: Number(t.dist_km ?? Math.hypot(x, z) / 1000),
      });
    }
    return out;
  }

  _createParticleTextures() {
    // Rich 256px procedural volumetric textures with organic wispy edges (zero flat dots!)
    const makeWispyRadial = (stops, wispSeed) => {
      const sz = 256;
      const c = document.createElement("canvas");
      c.width = sz;
      c.height = sz;
      const ctx = c.getContext("2d");

      const g = ctx.createRadialGradient(128, 128, 6, 128, 128, 120);
      for (const [offset, color] of stops) g.addColorStop(offset, color);
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, sz, sz);

      // Add organic turbulent lobes for volumetric depth
      let s = wispSeed >>> 0;
      const rnd = () => {
        s = (s * 1664525 + 1013904223) >>> 0;
        return s / 4294967296;
      };
      for (let i = 0; i < 12; i++) {
        const ang = rnd() * Math.PI * 2;
        const dist = 16 + rnd() * 44;
        const cx = 128 + Math.cos(ang) * dist;
        const cy = 128 + Math.sin(ang) * dist;
        const rad = 28 + rnd() * 42;
        const lg = ctx.createRadialGradient(cx, cy, 2, cx, cy, rad);
        lg.addColorStop(0, stops[1][1]);
        lg.addColorStop(1, "rgba(0,0,0,0)");
        ctx.globalAlpha = 0.24;
        ctx.fillStyle = lg;
        ctx.beginPath();
        ctx.arc(cx, cy, rad, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1.0;

      const tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      return tex;
    };

    this.flameTex = makeWispyRadial([
      [0.0, "rgba(255, 255, 235, 1.0)"],
      [0.20, "rgba(255, 212, 82, 0.96)"],
      [0.50, "rgba(248, 96, 18, 0.78)"],
      [0.80, "rgba(175, 24, 6, 0.28)"],
      [1.0, "rgba(0, 0, 0, 0.0)"],
    ], 1101);

    this.smokeTex = makeWispyRadial([
      [0.0, "rgba(255, 255, 255, 0.86)"],
      [0.38, "rgba(226, 232, 240, 0.56)"],
      [0.72, "rgba(182, 189, 198, 0.20)"],
      [1.0, "rgba(140, 145, 155, 0.0)"],
    ], 2202);

    this.emberTex = makeWispyRadial([
      [0.0, "rgba(255, 252, 215, 1.0)"],
      [0.42, "rgba(255, 148, 22, 0.92)"],
      [1.0, "rgba(255, 55, 0, 0.0)"],
    ], 3303);

    this.sprayMistTex = makeWispyRadial([
      [0.0, "rgba(240, 252, 255, 0.92)"],
      [0.42, "rgba(175, 232, 255, 0.55)"],
      [0.78, "rgba(120, 210, 255, 0.16)"],
      [1.0, "rgba(120, 210, 255, 0.0)"],
    ], 4404);
  }

  _buildFireVisuals() {
    this.fireGroup = new THREE.Group();
    this.fireGroup.name = "Pyrolysis_Fire_Rig";
    this.scene.add(this.fireGroup);

    // Primary dynamic flickering orange firelight + warm ground-level radiant bounce
    this.fireLight = new THREE.PointLight(0xff741c, 68, 58, 1.5);
    this.fireLight.position.set(0, 3.6, 0);
    this.fireGroup.add(this.fireLight);

    this.fireBounceLight = new THREE.PointLight(0xff420a, 28, 32, 1.8);
    this.fireBounceLight.position.set(0, 1.1, 0);
    this.fireGroup.add(this.fireBounceLight);

    // Multi-layered volumetric additive flame tongues (inner hot core + mid orange + outer licking flames)
    this.flames = [];
    const flameCount = 38;
    for (let i = 0; i < flameCount; i++) {
      const layer = i % 3; // 0 = white-gold core, 1 = deep orange mid, 2 = crimson outer
      const mat = new THREE.SpriteMaterial({
        map: this.flameTex,
        color: layer === 0 ? 0xfff3c4 : layer === 1 ? 0xff8c2b : 0xff4c1a,
        transparent: true,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const sp = new THREE.Sprite(mat);
      this.fireGroup.add(sp);
      this.flames.push({
        sprite: sp,
        layer,
        angle: (i / flameCount) * Math.PI * 2,
        ring: layer === 0 ? 0.35 + (i % 3) * 0.45 : 0.75 + (i % 5) * 0.65,
        phase: Math.random() * 10,
        speed: 1.7 + Math.random() * 1.6,
        baseScale: layer === 0 ? 2.1 + Math.random() * 1.6 : 2.6 + Math.random() * 2.5,
      });
    }

    // Rising multi-layer turbulent pyrolysis smoke plume (dense dark soot -> billowing white steam under hose attack!)
    this.smokePuffs = [];
    const smokeCount = 52;
    for (let i = 0; i < smokeCount; i++) {
      const mat = new THREE.SpriteMaterial({
        map: this.smokeTex,
        color: new THREE.Color(0x1b1e24),
        transparent: true,
        opacity: 0.72,
        depthWrite: false,
      });
      const sp = new THREE.Sprite(mat);
      this.fireGroup.add(sp);
      this.smokePuffs.push({
        sprite: sp,
        life: i / smokeCount,
        speed: 0.12 + Math.random() * 0.08,
        driftX: (Math.random() - 0.5) * 3.4,
        driftZ: (Math.random() - 0.5) * 3.4,
        swirlPhase: Math.random() * Math.PI * 2,
        sizeMult: 0.8 + Math.random() * 0.55,
      });
    }

    // Glowing swirling embers rising into the night/PNW sky
    const emberCount = 110;
    this.emberPositions = new Float32Array(emberCount * 3);
    this.emberMeta = [];
    for (let i = 0; i < emberCount; i++) {
      this.emberMeta.push({
        life: Math.random(),
        speed: 0.22 + Math.random() * 0.38,
        rad: 0.45 + Math.random() * 3.4,
        ang: Math.random() * Math.PI * 2,
      });
    }
    const emberGeo = new THREE.BufferGeometry();
    emberGeo.setAttribute("position", new THREE.BufferAttribute(this.emberPositions, 3));
    const emberMat = new THREE.PointsMaterial({
      map: this.emberTex,
      size: 0.52,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.emberPoints = new THREE.Points(emberGeo, emberMat);
    this.emberPoints.frustumCulled = false;
    this.fireGroup.add(this.emberPoints);
  }

  _buildWaypointBeacon() {
    this.beaconGroup = new THREE.Group();
    const beamGeo = new THREE.CylinderGeometry(0.42, 1.35, 110, 12, 1, true);
    beamGeo.translate(0, 55, 0);
    const beamMat = new THREE.MeshBasicMaterial({
      color: 0xff3b30,
      transparent: true,
      opacity: 0.22,
      side: THREE.DoubleSide,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.beaconBeam = new THREE.Mesh(beamGeo, beamMat);
    this.beaconGroup.add(this.beaconBeam);

    const ringGeo = new THREE.RingGeometry(3.2, 4.4, 28);
    ringGeo.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xf97316,
      transparent: true,
      opacity: 0.65,
      side: THREE.DoubleSide,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.beaconRing = new THREE.Mesh(ringGeo, ringMat);
    this.beaconRing.position.y = 0.28;
    this.beaconGroup.add(this.beaconRing);
    this.scene.add(this.beaconGroup);
  }

  // ---- High-Pressure Ballistic Water Arc Stream + Nozzle Mist + Impact Steam ----
  _buildHoseStream() {
    this.maxDroplets = 240;
    this.droplets = [];
    for (let i = 0; i < this.maxDroplets; i++) {
      this.droplets.push({
        active: false,
        pos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        life: 0,
        maxLife: 1.35,
      });
    }
    this.dropCursor = 0;
    this.emitAccum = 0;

    const dropGeo = new THREE.SphereGeometry(0.145, 7, 5);
    const dropMat = new THREE.MeshStandardMaterial({
      color: 0xe6f8ff,
      emissive: 0x38bdf8,
      emissiveIntensity: 0.42,
      roughness: 0.08,
      metalness: 0.08,
      transparent: true,
      opacity: 0.84,
    });
    this.waterInst = new THREE.InstancedMesh(dropGeo, dropMat, this.maxDroplets);
    this.waterInst.frustumCulled = false;
    this.waterInst.name = "Pressurized_Water_Stream";
    const zero = new THREE.Matrix4().makeScale(0, 0, 0);
    for (let i = 0; i < this.maxDroplets; i++) this.waterInst.setMatrixAt(i, zero);
    this.waterInst.instanceMatrix.needsUpdate = true;
    this.scene.add(this.waterInst);

    // Fog-pattern cone mist sprite right at the brass nozzle tip
    this.nozzleMist = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: this.sprayMistTex,
        transparent: true,
        opacity: 0.0,
        depthWrite: false,
      })
    );
    this.nozzleMist.scale.set(0.95, 0.95, 1);
    this.scene.add(this.nozzleMist);

    // Impact mist / thermal steam burst sprites
    this.splashes = [];
    for (let i = 0; i < 28; i++) {
      const mat = new THREE.SpriteMaterial({
        map: this.smokeTex,
        color: 0xe6f7ff,
        transparent: true,
        opacity: 0,
        depthWrite: false,
      });
      const sp = new THREE.Sprite(mat);
      this.scene.add(sp);
      this.splashes.push({ sprite: sp, life: 1, pos: new THREE.Vector3(), scale: 1.8 });
    }
    this.splashCursor = 0;
    this.steamBoost = 0;

    this._dummy = new THREE.Object3D();
    this._up = new THREE.Vector3(0, 1, 0);
    this._dir = new THREE.Vector3();
  }

  dispatchNextCall(silent = false) {
    this.targetIndex = (this.targetIndex + 1) % this.targets.length;
    const t = this.targets[this.targetIndex];
    const y = this.world.sampleHeight(t.x, t.z);
    this.activeFire = {
      target: t,
      pos: new THREE.Vector3(t.x, y, t.z),
      intensity: 1.0,
      extinguished: false,
      radius: 5.8,
    };
    this.steamBoost = 0;
    this.fireGroup.position.copy(this.activeFire.pos);
    this.fireGroup.visible = true;
    this.beaconGroup.position.copy(this.activeFire.pos);
    this.beaconGroup.visible = true;

    if (!silent) {
      this.audio?.playDispatchTone();
      this.onRadioMessage(`BOEC Dispatch: Engine 9 respond Code 3 — ${t.name} (${t.category})`);
    }
    return this.activeFire;
  }

  getActiveFirePosition() {
    return this.activeFire ? this.activeFire.pos.clone() : null;
  }

  getSafeStagingPose() {
    if (!this.activeFire) return null;
    const fp = this.activeFire.pos;
    const dx = -36 - fp.x;
    const dz = -4 - fp.z;
    const len = Math.hypot(dx, dz) || 1;
    const sx = fp.x + (dx / len) * 19.0;
    const sz = fp.z + (dz / len) * 19.0;
    const sy = this.world.sampleDriveHeight(sx, sz);
    const yaw = Math.atan2(sx - fp.x, sz - fp.z);
    return { x: sx, y: sy, z: sz, yaw };
  }

  _spawnSplash(pos, isSteam) {
    const s = this.splashes[this.splashCursor];
    this.splashCursor = (this.splashCursor + 1) % this.splashes.length;
    s.pos.copy(pos);
    s.life = 0;
    s.scale = isSteam ? 3.8 : 1.8;
    s.sprite.material.color.setHex(isSteam ? 0xf8fafc : 0xcceeff);
  }

  update(dt, time, spraying, nozzleOrigin, aimDir, listenerPos) {
    this.isSpraying = spraying;
    this.steamBoost = Math.max(0, this.steamBoost - dt * 0.80);

    // 1. Emit cohesive pressurized water stream droplets + nozzle mist halo
    if (spraying && nozzleOrigin && aimDir) {
      this.nozzleMist.visible = true;
      this.nozzleMist.position.copy(nozzleOrigin).addScaledVector(aimDir, 0.45);
      const mistPulse = 0.85 + Math.sin(time * 28) * 0.15;
      this.nozzleMist.scale.set(0.95 * mistPulse, 0.95 * mistPulse, 1);
      this.nozzleMist.material.opacity = 0.62;

      this.emitAccum += dt * 165;
      while (this.emitAccum >= 1) {
        this.emitAccum -= 1;
        const d = this.droplets[this.dropCursor];
        this.dropCursor = (this.dropCursor + 1) % this.maxDroplets;
        d.active = true;
        d.life = 0;
        d.maxLife = 1.4;
        d.pos.copy(nozzleOrigin);
        const speed = 26.5;
        d.vel.copy(aimDir).multiplyScalar(speed);
        d.vel.x += (Math.random() - 0.5) * 0.72;
        d.vel.y += 2.1 + (Math.random() - 0.5) * 0.55;
        d.vel.z += (Math.random() - 0.5) * 0.72;
      }
    } else {
      this.nozzleMist.visible = false;
    }

    // 2. Step ballistic droplets + hit detection against ground & active fire
    const fire = this.activeFire;
    let fireHitCount = 0;
    for (let i = 0; i < this.maxDroplets; i++) {
      const d = this.droplets[i];
      if (!d.active) {
        this._dummy.scale.set(0, 0, 0);
        this._dummy.updateMatrix();
        this.waterInst.setMatrixAt(i, this._dummy.matrix);
        continue;
      }
      d.life += dt;
      d.vel.y -= 13.6 * dt;
      d.pos.addScaledVector(d.vel, dt);

      const groundY = this.world.sampleHeight(d.pos.x, d.pos.z);
      let hit = false;

      if (fire && !fire.extinguished) {
        const dx = d.pos.x - fire.pos.x;
        const dz = d.pos.z - fire.pos.z;
        const dy = d.pos.y - (fire.pos.y + 2.2);
        if (dx * dx + dz * dz < fire.radius * fire.radius && Math.abs(dy) < 5.5) {
          fireHitCount++;
          hit = true;
          if (Math.random() < 0.42) this._spawnSplash(d.pos, true);
        }
      }

      if (!hit && (d.pos.y <= groundY + 0.1 || d.life >= d.maxLife)) {
        if (d.pos.y <= groundY + 0.15 && Math.random() < 0.30) {
          this._spawnSplash(d.pos, false);
        }
        d.active = false;
        this._dummy.scale.set(0, 0, 0);
        this._dummy.updateMatrix();
        this.waterInst.setMatrixAt(i, this._dummy.matrix);
        continue;
      }

      if (hit) {
        d.active = false;
        this._dummy.scale.set(0, 0, 0);
        this._dummy.updateMatrix();
        this.waterInst.setMatrixAt(i, this._dummy.matrix);
        continue;
      }

      // Stretch droplet along velocity vector for cohesive pressurized fire-hose arc
      this._dir.copy(d.vel).normalize();
      this._dummy.position.copy(d.pos);
      this._dummy.quaternion.setFromUnitVectors(this._up, this._dir);
      const spread = 0.72 + d.life * 1.65;
      this._dummy.scale.set(spread, 3.1 + d.life * 1.8, spread);
      this._dummy.updateMatrix();
      this.waterInst.setMatrixAt(i, this._dummy.matrix);
    }
    this.waterInst.instanceMatrix.needsUpdate = true;

    // 3. Apply water knockdown to active fire!
    if (fireHitCount > 0 && fire && !fire.extinguished) {
      fire.intensity = Math.max(0, fire.intensity - fireHitCount * 0.0034);
      this.steamBoost = Math.min(1.0, this.steamBoost + dt * 2.4);
      if (fire.intensity <= 0.02) {
        fire.intensity = 0;
        fire.extinguished = true;
        this.knockdowns++;
        this.steamBoost = 1.0;
        this.beaconGroup.visible = false;
        this.audio?.playKnockdownChime();
        this.onRadioMessage(`Engine 9 to Dispatch: Fire under control at ${fire.target.name}! Press [N] for next 911 call.`);
      }
    }

    // 4. Animate splash / steam bursts
    for (const s of this.splashes) {
      if (s.life < 1.0) {
        s.life += dt * 1.45;
        s.pos.y += dt * 2.8;
        s.sprite.position.copy(s.pos);
        const sc = s.scale * (0.65 + s.life * 1.5);
        s.sprite.scale.set(sc, sc, 1);
        s.sprite.material.opacity = Math.max(0, (1 - s.life) * 0.58);
      } else {
        s.sprite.material.opacity = 0;
      }
    }

    // 5. Animate multi-layer volumetric flames, pyrolysis smoke -> white steam, embers, and flickering firelight
    if (fire) {
      const inten = fire.intensity;
      const flicker = 0.78 + Math.sin(time * 17.3) * 0.14 + Math.sin(time * 31.7) * 0.09 + Math.cos(time * 9.1) * 0.06;
      this.fireLight.intensity = inten > 0.01 ? 74 * inten * flicker : 0;
      this.fireBounceLight.intensity = inten > 0.01 ? 30 * inten * (0.85 + Math.sin(time * 23.4) * 0.15) : 0;

      for (const f of this.flames) {
        const sp = f.sprite;
        if (inten <= 0.01) {
          sp.visible = false;
          continue;
        }
        sp.visible = true;
        const cycle = (time * f.speed + f.phase) % 1.0;
        const rad = f.ring * (0.42 + inten * 0.58) * (1 - cycle * 0.38);
        const heightScale = f.layer === 0 ? 3.8 : f.layer === 1 ? 5.2 : 6.2;
        const y = 0.5 + cycle * (heightScale * inten + 1.1);
        const swirl = f.angle + time * (f.layer === 0 ? 1.1 : 0.75);
        sp.position.set(
          Math.cos(swirl) * rad + cycle * 0.6,
          y,
          Math.sin(swirl) * rad + cycle * 0.25
        );
        const sc = f.baseScale * (0.45 + inten * 0.90) * (1 - cycle * 0.42);
        sp.scale.set(sc * 0.84, sc * 1.45, 1);
        sp.material.opacity = Math.sin(cycle * Math.PI) * (f.layer === 0 ? 0.96 : 0.86);
      }

      // Billowing dark pyrolysis smoke plume -> white steam when hit with water!
      const steamMix = Math.min(1, this.steamBoost * 0.88 + (1 - inten) * 0.85);
      const smokeVisible = inten > 0.01 || this.steamBoost > 0.05;
      for (const p of this.smokePuffs) {
        const sp = p.sprite;
        if (!smokeVisible) {
          sp.visible = false;
          continue;
        }
        sp.visible = true;
        p.life = (p.life + dt * p.speed) % 1.0;
        const h = 1.8 + p.life * (32.0 * (0.42 + inten * 0.58));
        const wind = p.life * p.life * 9.5;
        const turb = Math.sin(time * 1.3 + p.swirlPhase + p.life * 4.0) * p.life * 1.8;
        sp.position.set(
          p.driftX * p.life * 2.2 + wind + turb,
          h,
          p.driftZ * p.life * 2.2 + wind * 0.35 - turb * 0.6
        );
        const sc = (3.4 + p.life * (12.5 + inten * 4.5)) * p.sizeMult;
        sp.scale.set(sc, sc, 1);
        const lum = 0.10 + steamMix * 0.84;
        sp.material.color.setRGB(lum, lum * 1.01, lum * 1.04);
        sp.material.opacity = Math.sin(p.life * Math.PI) * (0.64 * Math.max(inten, this.steamBoost * 0.78));
      }

      // Swirling rising embers
      this.emberPoints.visible = inten > 0.04;
      if (this.emberPoints.visible) {
        for (let i = 0; i < this.emberMeta.length; i++) {
          const em = this.emberMeta[i];
          em.life = (em.life + dt * em.speed) % 1.0;
          const ang = em.ang + time * 1.25;
          const r = em.rad * (0.55 + em.life * 1.5);
          this.emberPositions[i * 3] = Math.cos(ang) * r + em.life * 5.2;
          this.emberPositions[i * 3 + 1] = 0.7 + em.life * 19.0 * inten;
          this.emberPositions[i * 3 + 2] = Math.sin(ang) * r + em.life * 2.1;
        }
        this.emberPoints.geometry.attributes.position.needsUpdate = true;
      }

      if (this.beaconGroup.visible) {
        const pulse = 0.14 + Math.abs(Math.sin(time * 2.6)) * 0.16;
        this.beaconBeam.material.opacity = pulse;
        const rScale = 1.0 + Math.sin(time * 3.5) * 0.16;
        this.beaconRing.scale.set(rScale, rScale, 1);
      }

      if (listenerPos && this.audio) {
        const dist = listenerPos.distanceTo(fire.pos);
        const fireVol = inten > 0.02 ? Math.max(0, 1 - dist / 65) * inten : 0;
        this.audio.setFireRoar(fireVol);
      }
    }

    this.audio?.setHoseFlow(spraying ? 1.0 : 0.0);
  }

  getHudState(playerPos) {
    if (!this.activeFire) {
      return { name: "Standby — Press [N]", category: "FMA 09 Ready", distM: 0, intensityPct: 0, knockdowns: this.knockdowns };
    }
    const distM = playerPos ? Math.round(playerPos.distanceTo(this.activeFire.pos)) : 0;
    return {
      name: this.activeFire.target.name,
      category: this.activeFire.extinguished ? "UNDER CONTROL" : this.activeFire.target.category,
      distM,
      intensityPct: Math.round(this.activeFire.intensity * 100),
      knockdowns: this.knockdowns,
    };
  }
}
