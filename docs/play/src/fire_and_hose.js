import * as THREE from "three";

const FALLBACK_DISPATCH_TARGETS = [
  { name: "Hawthorne Fred Meyer Loading Dock", category: "Commercial Structure Fire", x: -64.0, z: -182.0, eta_min: 0.7, dist_km: 0.18 },
  { name: "3702 SE Hawthorne — Bagdad Theater", category: "2-Alarm Commercial Fire", x: -214.0, z: -145.0, eta_min: 1.1, dist_km: 0.28 },
  { name: "1705 SE 39th Ave — Chavez Residence", category: "Residential Structure Fire", x: -58.0, z: -16.0, eta_min: 0.3, dist_km: 0.05 },
  { name: "SE 39th & Hawthorne — Commercial Corner", category: "Electrical / Vehicle Fire", x: -24.0, z: -142.0, eta_min: 0.6, dist_km: 0.15 },
  { name: "Belmont Library & 39th Plaza", category: "Commercial Structure Fire", x: -42.0, z: -632.0, eta_min: 1.6, dist_km: 0.64 },
  { name: "Tom's Restaurant — 39th & Division", category: "Kitchen Grease Fire", x: -16.0, z: 626.0, eta_min: 1.5, dist_km: 0.63 },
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

    this.activeFire = null; // { target, pos, intensity (0..1), maxIntensity, extinguished, radius }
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
    // 1. Soft radial flame texture
    const makeRadial = (stops) => {
      const c = document.createElement("canvas");
      c.width = 128;
      c.height = 128;
      const ctx = c.getContext("2d");
      const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 62);
      for (const [offset, color] of stops) g.addColorStop(offset, color);
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, 128, 128);
      const tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      return tex;
    };

    this.flameTex = makeRadial([
      [0.0, "rgba(255, 255, 225, 1.0)"],
      [0.24, "rgba(255, 200, 70, 0.96)"],
      [0.55, "rgba(245, 88, 18, 0.72)"],
      [0.82, "rgba(165, 22, 5, 0.25)"],
      [1.0, "rgba(0, 0, 0, 0.0)"],
    ]);

    this.smokeTex = makeRadial([
      [0.0, "rgba(255, 255, 255, 0.78)"],
      [0.45, "rgba(220, 225, 232, 0.48)"],
      [0.78, "rgba(180, 186, 195, 0.16)"],
      [1.0, "rgba(140, 145, 155, 0.0)"],
    ]);

    this.emberTex = makeRadial([
      [0.0, "rgba(255, 248, 200, 1.0)"],
      [0.45, "rgba(255, 140, 20, 0.9)"],
      [1.0, "rgba(255, 60, 0, 0.0)"],
    ]);
  }

  _buildFireVisuals() {
    this.fireGroup = new THREE.Group();
    this.fireGroup.name = "Pyrolysis_Fire_Rig";
    this.scene.add(this.fireGroup);

    // Dynamic flickering firelight
    this.fireLight = new THREE.PointLight(0xff7722, 48, 46, 1.6);
    this.fireLight.position.set(0, 3.2, 0);
    this.fireGroup.add(this.fireLight);

    // Multi-layered volumetric additive flame tongues
    this.flames = [];
    const flameCount = 26;
    for (let i = 0; i < flameCount; i++) {
      const mat = new THREE.SpriteMaterial({
        map: this.flameTex,
        transparent: true,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const sp = new THREE.Sprite(mat);
      this.fireGroup.add(sp);
      this.flames.push({
        sprite: sp,
        angle: (i / flameCount) * Math.PI * 2,
        ring: 0.4 + (i % 5) * 0.65,
        phase: Math.random() * 10,
        speed: 1.8 + Math.random() * 1.4,
        baseScale: 2.2 + Math.random() * 2.4,
      });
    }

    // Rising turbulent pyrolysis smoke plume (dark charcoal -> white steam when hit with water!)
    this.smokePuffs = [];
    const smokeCount = 36;
    for (let i = 0; i < smokeCount; i++) {
      const mat = new THREE.SpriteMaterial({
        map: this.smokeTex,
        color: new THREE.Color(0x1f2228),
        transparent: true,
        opacity: 0.65,
        depthWrite: false,
      });
      const sp = new THREE.Sprite(mat);
      this.fireGroup.add(sp);
      this.smokePuffs.push({
        sprite: sp,
        life: i / smokeCount,
        speed: 0.14 + Math.random() * 0.08,
        driftX: (Math.random() - 0.5) * 2.8,
        driftZ: (Math.random() - 0.5) * 2.8,
        spin: (Math.random() - 0.5) * 0.9,
      });
    }

    // Glowing rising embers
    const emberCount = 72;
    this.emberPositions = new Float32Array(emberCount * 3);
    this.emberMeta = [];
    for (let i = 0; i < emberCount; i++) {
      this.emberMeta.push({
        life: Math.random(),
        speed: 0.25 + Math.random() * 0.35,
        rad: 0.5 + Math.random() * 3.0,
        ang: Math.random() * Math.PI * 2,
      });
    }
    const emberGeo = new THREE.BufferGeometry();
    emberGeo.setAttribute("position", new THREE.BufferAttribute(this.emberPositions, 3));
    const emberMat = new THREE.PointsMaterial({
      map: this.emberTex,
      size: 0.48,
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

  // ---- Pressurized Ballistic Water Stream + Splash Mist (InstancedMesh) ----
  _buildHoseStream() {
    this.maxDroplets = 160;
    this.droplets = [];
    for (let i = 0; i < this.maxDroplets; i++) {
      this.droplets.push({
        active: false,
        pos: new THREE.Vector3(),
        vel: new THREE.Vector3(),
        life: 0,
        maxLife: 1.25,
      });
    }
    this.dropCursor = 0;
    this.emitAccum = 0;

    const dropGeo = new THREE.SphereGeometry(0.16, 6, 5);
    const dropMat = new THREE.MeshStandardMaterial({
      color: 0xdff5ff,
      emissive: 0x38bdf8,
      emissiveIntensity: 0.35,
      roughness: 0.12,
      metalness: 0.05,
      transparent: true,
      opacity: 0.78,
    });
    this.waterInst = new THREE.InstancedMesh(dropGeo, dropMat, this.maxDroplets);
    this.waterInst.frustumCulled = false;
    this.waterInst.name = "Pressurized_Water_Stream";
    const zero = new THREE.Matrix4().makeScale(0, 0, 0);
    for (let i = 0; i < this.maxDroplets; i++) this.waterInst.setMatrixAt(i, zero);
    this.waterInst.instanceMatrix.needsUpdate = true;
    this.scene.add(this.waterInst);

    // Impact mist / steam burst sprites
    this.splashes = [];
    for (let i = 0; i < 18; i++) {
      const mat = new THREE.SpriteMaterial({
        map: this.smokeTex,
        color: 0xe6f7ff,
        transparent: true,
        opacity: 0,
        depthWrite: false,
      });
      const sp = new THREE.Sprite(mat);
      this.scene.add(sp);
      this.splashes.push({ sprite: sp, life: 1, pos: new THREE.Vector3(), scale: 1.5 });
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
    // Place staging 18m toward Station 9 / road side facing the fire
    const dx = -36 - fp.x;
    const dz = -4 - fp.z;
    const len = Math.hypot(dx, dz) || 1;
    const sx = fp.x + (dx / len) * 19.0;
    const sz = fp.z + (dz / len) * 19.0;
    const sy = this.world.sampleDriveHeight(sx, sz);
    const yaw = Math.atan2(sx - fp.x, sz - fp.z); // nose -Z points toward fp
    return { x: sx, y: sy, z: sz, yaw };
  }

  _spawnSplash(pos, isSteam) {
    const s = this.splashes[this.splashCursor];
    this.splashCursor = (this.splashCursor + 1) % this.splashes.length;
    s.pos.copy(pos);
    s.life = 0;
    s.scale = isSteam ? 3.2 : 1.6;
    s.sprite.material.color.setHex(isSteam ? 0xf8fafc : 0xcceeff);
  }

  update(dt, time, spraying, nozzleOrigin, aimDir, listenerPos) {
    this.isSpraying = spraying;
    this.steamBoost = Math.max(0, this.steamBoost - dt * 0.85);

    // 1. Emit pressurized water droplets
    if (spraying && nozzleOrigin && aimDir) {
      this.emitAccum += dt * 115;
      while (this.emitAccum >= 1) {
        this.emitAccum -= 1;
        const d = this.droplets[this.dropCursor];
        this.dropCursor = (this.dropCursor + 1) % this.maxDroplets;
        d.active = true;
        d.life = 0;
        d.maxLife = 1.35;
        d.pos.copy(nozzleOrigin);
        const speed = 25.5;
        d.vel.copy(aimDir).multiplyScalar(speed);
        d.vel.x += (Math.random() - 0.5) * 0.85;
        d.vel.y += 2.2 + (Math.random() - 0.5) * 0.65;
        d.vel.z += (Math.random() - 0.5) * 0.85;
      }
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
      d.vel.y -= 13.8 * dt;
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
          if (Math.random() < 0.35) this._spawnSplash(d.pos, true);
        }
      }

      if (!hit && (d.pos.y <= groundY + 0.1 || d.life >= d.maxLife)) {
        if (d.pos.y <= groundY + 0.15 && Math.random() < 0.25) {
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

      // Stretch droplet along velocity vector for cohesive high-pressure jet look
      this._dir.copy(d.vel).normalize();
      this._dummy.position.copy(d.pos);
      this._dummy.quaternion.setFromUnitVectors(this._up, this._dir);
      const spread = 0.85 + d.life * 1.4;
      this._dummy.scale.set(spread, 2.8 + d.life * 1.5, spread);
      this._dummy.updateMatrix();
      this.waterInst.setMatrixAt(i, this._dummy.matrix);
    }
    this.waterInst.instanceMatrix.needsUpdate = true;

    // 3. Apply water knockdown to active fire!
    if (fireHitCount > 0 && fire && !fire.extinguished) {
      fire.intensity = Math.max(0, fire.intensity - fireHitCount * 0.0042);
      this.steamBoost = Math.min(1.0, this.steamBoost + dt * 2.2);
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

    // 4. Animate splash/steam bursts
    for (const s of this.splashes) {
      if (s.life < 1.0) {
        s.life += dt * 1.6;
        s.pos.y += dt * 2.4;
        s.sprite.position.copy(s.pos);
        const sc = s.scale * (0.6 + s.life * 1.4);
        s.sprite.scale.set(sc, sc, 1);
        s.sprite.material.opacity = Math.max(0, (1 - s.life) * 0.52);
      } else {
        s.sprite.material.opacity = 0;
      }
    }

    // 5. Animate flames, pyrolysis smoke -> white steam, embers, and beacon
    if (fire) {
      const inten = fire.intensity;
      const flicker = 0.82 + Math.sin(time * 17.3) * 0.12 + Math.sin(time * 29.7) * 0.08;
      this.fireLight.intensity = inten > 0.01 ? 52 * inten * flicker : 0;

      for (const f of this.flames) {
        const sp = f.sprite;
        if (inten <= 0.01) {
          sp.visible = false;
          continue;
        }
        sp.visible = true;
        const cycle = (time * f.speed + f.phase) % 1.0;
        const rad = f.ring * (0.45 + inten * 0.55) * (1 - cycle * 0.35);
        const y = 0.6 + cycle * (4.8 * inten + 1.2);
        sp.position.set(
          Math.cos(f.angle + time * 0.7) * rad,
          y,
          Math.sin(f.angle + time * 0.7) * rad
        );
        const sc = f.baseScale * (0.45 + inten * 0.85) * (1 - cycle * 0.45);
        sp.scale.set(sc * 0.85, sc * 1.35, 1);
        sp.material.opacity = Math.sin(cycle * Math.PI) * 0.92;
      }

      // Smoke plume: transitions from dense black pyrolysis smoke -> billowing white steam as water hits / fire knocks down!
      const steamMix = Math.min(1, this.steamBoost * 0.85 + (1 - inten) * 0.85);
      const smokeVisible = inten > 0.01 || this.steamBoost > 0.05;
      for (const p of this.smokePuffs) {
        const sp = p.sprite;
        if (!smokeVisible) {
          sp.visible = false;
          continue;
        }
        sp.visible = true;
        p.life = (p.life + dt * p.speed) % 1.0;
        const h = 2.0 + p.life * (26.0 * (0.4 + inten * 0.6));
        const wind = p.life * p.life * 8.5;
        sp.position.set(p.driftX * p.life * 2.2 + wind, h, p.driftZ * p.life * 2.2 + wind * 0.35);
        const sc = 3.2 + p.life * (10.5 + inten * 4.0);
        sp.scale.set(sc, sc, 1);
        // Dark charcoal pyrolysis -> bright white steam
        const lum = 0.12 + steamMix * 0.82;
        sp.material.color.setRGB(lum, lum * 1.01, lum * 1.03);
        sp.material.opacity = Math.sin(p.life * Math.PI) * (0.58 * Math.max(inten, this.steamBoost * 0.75));
      }

      // Rising glowing embers
      this.emberPoints.visible = inten > 0.04;
      if (this.emberPoints.visible) {
        for (let i = 0; i < this.emberMeta.length; i++) {
          const em = this.emberMeta[i];
          em.life = (em.life + dt * em.speed) % 1.0;
          const ang = em.ang + time * 1.1;
          const r = em.rad * (0.6 + em.life * 1.4);
          this.emberPositions[i * 3] = Math.cos(ang) * r + em.life * 4.5;
          this.emberPositions[i * 3 + 1] = 0.8 + em.life * 16.0 * inten;
          this.emberPositions[i * 3 + 2] = Math.sin(ang) * r + em.life * 1.8;
        }
        this.emberPoints.geometry.attributes.position.needsUpdate = true;
      }

      // Pulsing waypoint beacon
      if (this.beaconGroup.visible) {
        const pulse = 0.14 + Math.abs(Math.sin(time * 2.6)) * 0.16;
        this.beaconBeam.material.opacity = pulse;
        const rScale = 1.0 + Math.sin(time * 3.5) * 0.16;
        this.beaconRing.scale.set(rScale, rScale, 1);
      }

      // Fire roar audio attenuation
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
