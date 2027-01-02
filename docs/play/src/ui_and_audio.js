// Procedural Web Audio API Soundscape (Diesel, Federal Q2B Siren, Air Horn, Hose, Fire, Rain, BOEC Chime)
// + Glassmorphic Tactical HUD, Mobile Dual-Thumb Touch Controls & HTML5 Gamepad API

export class AudioEngine {
  constructor() {
    this.ctx = null;
    this.unlocked = false;
    this.muted = false;

    this.sirenTarget = 0;
    this.sirenSpin = 0; // mechanical Federal Q2B rotor inertia (0..1)
    this.hornActive = false;

    this.nodes = {};
  }

  unlock() {
    if (this.unlocked) {
      if (this.ctx && this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
      return;
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;

    try {
      this.ctx = new AudioCtx();
      this.unlocked = true;
      this._buildGraph();
    } catch {
      this.unlocked = false;
    }
  }

  _createNoiseBuffer(seconds = 2.0) {
    const sr = this.ctx.sampleRate;
    const buf = this.ctx.createBuffer(1, Math.floor(sr * seconds), sr);
    const data = buf.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
    return buf;
  }

  _buildGraph() {
    const ctx = this.ctx;
    const master = ctx.createGain();
    master.gain.value = 0.55;
    master.connect(ctx.destination);
    this.nodes.master = master;

    const noiseBuf = this._createNoiseBuffer(2.5);

    // 1. Pierce Engine 9 Diesel Rumble (dual sawtooth + warm lowpass)
    const engOsc1 = ctx.createOscillator();
    const engOsc2 = ctx.createOscillator();
    engOsc1.type = "sawtooth";
    engOsc2.type = "triangle";
    engOsc1.frequency.value = 46;
    engOsc2.frequency.value = 92;
    const engFilter = ctx.createBiquadFilter();
    engFilter.type = "lowpass";
    engFilter.frequency.value = 180;
    const engGain = ctx.createGain();
    engGain.gain.value = 0.0;
    engOsc1.connect(engFilter);
    engOsc2.connect(engFilter);
    engFilter.connect(engGain);
    engGain.connect(master);
    engOsc1.start();
    engOsc2.start();
    this.nodes.diesel = { osc1: engOsc1, osc2: engOsc2, filter: engFilter, gain: engGain };

    // 2. Federal Q2B Mechanical Rotor Siren (dual harmonic oscillators + resonant bandpass)
    const sirOsc1 = ctx.createOscillator();
    const sirOsc2 = ctx.createOscillator();
    sirOsc1.type = "sawtooth";
    sirOsc2.type = "triangle";
    sirOsc1.frequency.value = 320;
    sirOsc2.frequency.value = 640;
    const sirFilter = ctx.createBiquadFilter();
    sirFilter.type = "bandpass";
    sirFilter.frequency.value = 780;
    sirFilter.Q.value = 1.8;
    const sirGain = ctx.createGain();
    sirGain.gain.value = 0.0;
    sirOsc1.connect(sirFilter);
    sirOsc2.connect(sirFilter);
    sirFilter.connect(sirGain);
    sirGain.connect(master);
    sirOsc1.start();
    sirOsc2.start();
    this.nodes.siren = { osc1: sirOsc1, osc2: sirOsc2, filter: sirFilter, gain: sirGain };

    // 3. Grover Pneumatic Air Horn (rich dual-chord brass blast)
    const horn1 = ctx.createOscillator();
    const horn2 = ctx.createOscillator();
    horn1.type = "sawtooth";
    horn2.type = "sawtooth";
    horn1.frequency.value = 233.1; // Bb3
    horn2.frequency.value = 293.7; // D4
    const hornFilter = ctx.createBiquadFilter();
    hornFilter.type = "lowpass";
    hornFilter.frequency.value = 1100;
    const hornGain = ctx.createGain();
    hornGain.gain.value = 0.0;
    horn1.connect(hornFilter);
    horn2.connect(hornFilter);
    hornFilter.connect(hornGain);
    hornGain.connect(master);
    horn1.start();
    horn2.start();
    this.nodes.horn = { gain: hornGain };

    // 4. Pressurized Water Hose Hiss
    const hoseSrc = ctx.createBufferSource();
    hoseSrc.buffer = noiseBuf;
    hoseSrc.loop = true;
    const hoseFilter = ctx.createBiquadFilter();
    hoseFilter.type = "bandpass";
    hoseFilter.frequency.value = 1450;
    hoseFilter.Q.value = 0.7;
    const hoseGain = ctx.createGain();
    hoseGain.gain.value = 0.0;
    hoseSrc.connect(hoseFilter);
    hoseFilter.connect(hoseGain);
    hoseGain.connect(master);
    hoseSrc.start();
    this.nodes.hose = { gain: hoseGain };

    // 5. Roaring Structure Fire Crackle
    const fireSrc = ctx.createBufferSource();
    fireSrc.buffer = noiseBuf;
    fireSrc.loop = true;
    const fireFilter = ctx.createBiquadFilter();
    fireFilter.type = "lowpass";
    fireFilter.frequency.value = 340;
    const fireGain = ctx.createGain();
    fireGain.gain.value = 0.0;
    fireSrc.connect(fireFilter);
    fireFilter.connect(fireGain);
    fireGain.connect(master);
    fireSrc.start();
    this.nodes.fire = { gain: fireGain, filter: fireFilter };

    // 6. Portland Rain Ambience
    const rainSrc = ctx.createBufferSource();
    rainSrc.buffer = noiseBuf;
    rainSrc.loop = true;
    const rainFilter = ctx.createBiquadFilter();
    rainFilter.type = "bandpass";
    rainFilter.frequency.value = 950;
    rainFilter.Q.value = 0.45;
    const rainGain = ctx.createGain();
    rainGain.gain.value = 0.0;
    rainSrc.connect(rainFilter);
    rainFilter.connect(rainGain);
    rainGain.connect(master);
    rainSrc.start();
    this.nodes.rain = { gain: rainGain };
  }

  setSiren(on) {
    this.sirenTarget = on ? 1 : 0;
  }

  setAirHorn(active) {
    this.hornActive = active;
    if (!this.unlocked || !this.nodes.horn) return;
    const now = this.ctx.currentTime;
    this.nodes.horn.gain.gain.setTargetAtTime(active ? 0.22 : 0.0, now, 0.03);
  }

  setEngineRpm(normRpm, active) {
    if (!this.unlocked || !this.nodes.diesel) return;
    const now = this.ctx.currentTime;
    const d = this.nodes.diesel;
    const baseFreq = 42 + normRpm * 78;
    d.osc1.frequency.setTargetAtTime(baseFreq, now, 0.08);
    d.osc2.frequency.setTargetAtTime(baseFreq * 1.98, now, 0.08);
    d.filter.frequency.setTargetAtTime(160 + normRpm * 420, now, 0.08);
    d.gain.gain.setTargetAtTime(active ? 0.11 + normRpm * 0.08 : 0.015, now, 0.12);
  }

  setHoseFlow(level) {
    if (!this.unlocked || !this.nodes.hose) return;
    this.nodes.hose.gain.gain.setTargetAtTime(level * 0.18, this.ctx.currentTime, 0.05);
  }

  setFireRoar(level) {
    if (!this.unlocked || !this.nodes.fire) return;
    const now = this.ctx.currentTime;
    this.nodes.fire.gain.gain.setTargetAtTime(level * 0.26, now, 0.09);
    this.nodes.fire.filter.frequency.setTargetAtTime(220 + level * 420 + Math.random() * 60, now, 0.08);
  }

  setRainAmbience(active) {
    if (!this.unlocked || !this.nodes.rain) return;
    this.nodes.rain.gain.gain.setTargetAtTime(active ? 0.09 : 0.0, this.ctx.currentTime, 0.3);
  }

  playDispatchTone() {
    if (!this.unlocked || !this.ctx) return;
    const now = this.ctx.currentTime;
    const playBeep = (freq, start, dur) => {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      g.gain.setValueAtTime(0.001, start);
      g.gain.linearRampToValueAtTime(0.18, start + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, start + dur);
      osc.connect(g);
      g.connect(this.nodes.master);
      osc.start(start);
      osc.stop(start + dur + 0.02);
    };
    // Classic BOEC two-tone fire station alert
    playBeep(784, now, 0.32);
    playBeep(1046.5, now + 0.34, 0.52);
  }

  playKnockdownChime() {
    if (!this.unlocked || !this.ctx) return;
    const now = this.ctx.currentTime;
    const freqs = [523.25, 659.25, 783.99];
    freqs.forEach((f, idx) => {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = "triangle";
      osc.frequency.value = f;
      g.gain.setValueAtTime(0.001, now + idx * 0.11);
      g.gain.linearRampToValueAtTime(0.14, now + idx * 0.11 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.11 + 0.35);
      osc.connect(g);
      g.connect(this.nodes.master);
      osc.start(now + idx * 0.11);
      osc.stop(now + idx * 0.11 + 0.38);
    });
  }

  update(dt, time) {
    if (!this.unlocked || !this.nodes.siren) return;
    // Federal Q2B mechanical rotor wind-up & wail oscillation
    if (this.sirenTarget > 0.5) {
      const wail = 0.68 + 0.32 * Math.sin(time * 1.45);
      this.sirenSpin += (wail - this.sirenSpin) * Math.min(1, dt * 2.2);
    } else {
      this.sirenSpin = Math.max(0, this.sirenSpin - dt * 0.42);
    }

    const s = this.nodes.siren;
    const now = this.ctx.currentTime;
    if (this.sirenSpin > 0.02) {
      const freq = 240 + this.sirenSpin * 720;
      s.osc1.frequency.setTargetAtTime(freq, now, 0.04);
      s.osc2.frequency.setTargetAtTime(freq * 1.5, now, 0.04);
      s.filter.frequency.setTargetAtTime(freq * 1.35, now, 0.04);
      s.gain.gain.setTargetAtTime(Math.min(0.16, this.sirenSpin * 0.17), now, 0.05);
    } else {
      s.gain.gain.setTargetAtTime(0.0, now, 0.06);
    }
  }
}

export class HUDController {
  constructor(callbacks) {
    this.cb = callbacks || {};
    this.el = {
      bootOverlay: document.getElementById("boot-overlay"),
      bootFill: document.getElementById("boot-bar-fill"),
      bootMsg: document.getElementById("boot-msg"),
      bootPct: document.getElementById("boot-pct"),
      bootError: document.getElementById("boot-error"),
      hud: document.getElementById("hud"),
      modeLabel: document.getElementById("hud-mode-label"),
      street: document.getElementById("hud-street"),
      landmark: document.getElementById("hud-landmark"),
      renderer: document.getElementById("hud-renderer"),
      fps: document.getElementById("hud-fps"),
      draws: document.getElementById("hud-draws"),
      tris: document.getElementById("hud-tris"),
      fleet: document.getElementById("hud-fleet"),
      score: document.getElementById("hud-score"),
      dispatchName: document.getElementById("hud-dispatch-name"),
      dispatchDist: document.getElementById("hud-dispatch-dist"),
      dispatchCat: document.getElementById("hud-dispatch-cat"),
      firePct: document.getElementById("hud-fire-pct"),
      fireBar: document.getElementById("hud-fire-bar"),
      radioToast: document.getElementById("radio-toast"),
      speed: document.getElementById("hud-speed"),
      speedUnit: document.getElementById("hud-speed-unit"),
      psi: document.getElementById("hud-psi"),
      rigState: document.getElementById("hud-rig-state"),
      contextPrompt: document.getElementById("context-prompt"),
      crosshair: document.getElementById("crosshair"),
      btnHudToggle: document.getElementById("btn-hud-toggle"),
      btnDispatch: document.getElementById("btn-dispatch"),
      btnBayDoor: document.getElementById("btn-bay-door"),
      btnLights: document.getElementById("btn-lights"),
      btnSiren: document.getElementById("btn-siren"),
      btnDriveToggle: document.getElementById("btn-drive-toggle"),
      btnHorn: document.getElementById("btn-horn"),
      btnCamView: document.getElementById("btn-cam-view"),
      touchStick: document.getElementById("touch-stick"),
      touchKnob: document.getElementById("touch-knob"),
      touchHose: document.getElementById("touch-hose"),
      touchDrive: document.getElementById("touch-drive"),
      touchSiren: document.getElementById("touch-siren"),
      touchJump: document.getElementById("touch-jump"),
    };

    this.toastTimer = 0;
    this.touchState = { moveX: 0, moveY: 0, spraying: false, stickId: null };
    this._wireControls();
    this._wireTouchControls();
  }

  setBootProgress(pct, msg) {
    if (this.el.bootFill) this.el.bootFill.style.width = `${Math.max(4, Math.min(100, pct))}%`;
    if (this.el.bootPct) this.el.bootPct.textContent = `${Math.round(pct)}%`;
    if (this.el.bootMsg && msg) this.el.bootMsg.textContent = msg;
  }

  showBootError(text) {
    if (!this.el.bootError) return;
    this.el.bootError.style.display = "block";
    this.el.bootError.textContent = text;
  }

  hideBoot() {
    this.el.bootOverlay?.classList.add("hidden");
  }

  setRendererBadge(label) {
    if (this.el.renderer) this.el.renderer.textContent = label;
  }

  toggleHudCollapse() {
    this.el.hud?.classList.toggle("collapsed");
  }

  showRadioMessage(msg) {
    if (!this.el.radioToast) return;
    this.el.radioToast.textContent = msg;
    this.el.radioToast.classList.add("show");
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => {
      this.el.radioToast?.classList.remove("show");
    }, 5200);
  }

  setContextPrompt(text) {
    if (!this.el.contextPrompt) return;
    if (text) {
      this.el.contextPrompt.textContent = text;
      this.el.contextPrompt.classList.add("show");
    } else {
      this.el.contextPrompt.classList.remove("show");
    }
  }

  _wireControls() {
    this.el.btnHudToggle?.addEventListener("click", () => this.toggleHudCollapse());
    this.el.btnDispatch?.addEventListener("click", () => this.cb.onDispatch?.());
    this.el.btnBayDoor?.addEventListener("click", () => this.cb.onBayDoor?.());
    this.el.btnLights?.addEventListener("click", () => this.cb.onLights?.());
    this.el.btnSiren?.addEventListener("click", () => this.cb.onSiren?.());
    this.el.btnDriveToggle?.addEventListener("click", () => this.cb.onDriveToggle?.());
    this.el.btnCamView?.addEventListener("click", () => this.cb.onCameraToggle?.());

    if (this.el.btnHorn) {
      const startHorn = () => this.cb.onHorn?.(true);
      const stopHorn = () => this.cb.onHorn?.(false);
      this.el.btnHorn.addEventListener("pointerdown", startHorn);
      this.el.btnHorn.addEventListener("pointerup", stopHorn);
      this.el.btnHorn.addEventListener("pointerleave", stopHorn);
    }

    document.querySelectorAll("[data-jump]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const slot = Number(btn.getAttribute("data-jump"));
        this.cb.onQuickJump?.(slot);
      });
    });

    document.querySelectorAll("[data-weather]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-weather");
        this.setActiveWeatherButton(key);
        this.cb.onWeather?.(key);
      });
    });
  }

  setActiveWeatherButton(key) {
    document.querySelectorAll("[data-weather]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-weather") === key);
    });
  }

  _wireTouchControls() {
    const isTouch = "ontouchstart" in window || navigator.maxTouchPoints > 0;
    if (isTouch) document.body.classList.add("touch-device");

    const stick = this.el.touchStick;
    const knob = this.el.touchKnob;
    if (stick && knob) {
      const updateStick = (touch) => {
        const rect = stick.getBoundingClientRect();
        const cx = rect.left + rect.width * 0.5;
        const cy = rect.top + rect.height * 0.5;
        const maxR = rect.width * 0.36;
        let dx = touch.clientX - cx;
        let dy = touch.clientY - cy;
        const dist = Math.hypot(dx, dy);
        if (dist > maxR) {
          dx = (dx / dist) * maxR;
          dy = (dy / dist) * maxR;
        }
        knob.style.transform = `translate(${dx}px, ${dy}px)`;
        this.touchState.moveX = dx / maxR;
        this.touchState.moveY = -dy / maxR; // up = +1 forward
      };
      stick.addEventListener("touchstart", (e) => {
        e.preventDefault();
        const t = e.changedTouches[0];
        this.touchState.stickId = t.identifier;
        updateStick(t);
      }, { passive: false });
      stick.addEventListener("touchmove", (e) => {
        e.preventDefault();
        for (const t of e.changedTouches) {
          if (t.identifier === this.touchState.stickId) updateStick(t);
        }
      }, { passive: false });
      const endStick = (e) => {
        for (const t of e.changedTouches) {
          if (t.identifier === this.touchState.stickId) {
            this.touchState.stickId = null;
            this.touchState.moveX = 0;
            this.touchState.moveY = 0;
            knob.style.transform = "translate(0px, 0px)";
          }
        }
      };
      stick.addEventListener("touchend", endStick);
      stick.addEventListener("touchcancel", endStick);
    }

    if (this.el.touchHose) {
      this.el.touchHose.addEventListener("touchstart", (e) => {
        e.preventDefault();
        this.touchState.spraying = true;
      }, { passive: false });
      const stop = () => { this.touchState.spraying = false; };
      this.el.touchHose.addEventListener("touchend", stop);
      this.el.touchHose.addEventListener("touchcancel", stop);
    }
    this.el.touchDrive?.addEventListener("click", () => this.cb.onDriveToggle?.());
    this.el.touchSiren?.addEventListener("click", () => this.cb.onSiren?.());
    this.el.touchJump?.addEventListener("click", () => this.cb.onDispatch?.());
  }

  pollGamepad() {
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    const gp = pads && pads[0];
    if (!gp) return null;
    const dz = (v) => (Math.abs(v) < 0.14 ? 0 : v);
    return {
      moveX: dz(gp.axes[0] || 0),
      moveY: -dz(gp.axes[1] || 0),
      lookX: dz(gp.axes[2] || 0),
      lookY: dz(gp.axes[3] || 0),
      rt: gp.buttons[7]?.value || 0,
      lt: gp.buttons[6]?.value || 0,
      a: Boolean(gp.buttons[0]?.pressed),
      x: Boolean(gp.buttons[2]?.pressed),
      y: Boolean(gp.buttons[3]?.pressed),
    };
  }

  update(state) {
    if (this.el.fps) this.el.fps.textContent = `${state.fps} FPS`;
    if (this.el.draws) this.el.draws.textContent = `${state.drawCalls} DC`;
    if (this.el.tris) this.el.tris.textContent = `${(state.triangles / 1000).toFixed(0)}K tris`;
    if (this.el.fleet) this.el.fleet.textContent = `Fleet ${state.fleetLoaded}/${state.fleetTotal}`;

    if (this.el.modeLabel) {
      this.el.modeLabel.textContent = state.isDriving
        ? `DRIVING PIERCE ENGINE 9 • ${state.camLabel}`
        : `ON FOOT FIREFIGHTER • ${state.camLabel}`;
    }
    if (this.el.street) this.el.street.textContent = state.street;
    if (this.el.landmark) this.el.landmark.textContent = state.landmark;

    if (this.el.speed) {
      this.el.speed.textContent = String(Math.round(Math.abs(state.speedMps) * 2.23694));
    }
    if (this.el.psi) {
      this.el.psi.textContent = state.spraying ? "150 PSI FLOW" : "125 PSI READY";
    }
    if (this.el.rigState) {
      if (state.sirenOn) this.el.rigState.textContent = "CODE 3 Q2B";
      else if (state.strobesOn) this.el.rigState.textContent = "STROBES ON";
      else this.el.rigState.textContent = state.isDriving ? "DRIVING" : "PARKED";
    }

    if (this.el.btnDriveToggle) {
      this.el.btnDriveToggle.textContent = state.isDriving ? "Exit Rig [E]" : "Drive Engine 9 [E]";
      this.el.btnDriveToggle.classList.toggle("active", state.isDriving);
    }
    this.el.btnLights?.classList.toggle("active", state.strobesOn);
    this.el.btnSiren?.classList.toggle("active", state.sirenOn);
    this.el.btnBayDoor?.classList.toggle("active", state.bay1Open);
    if (this.el.crosshair) this.el.crosshair.style.opacity = state.isDriving ? "0.25" : "0.7";

    // Dispatch / Fire status
    if (state.fire) {
      if (this.el.score) this.el.score.textContent = `KNOCKDOWNS: ${state.fire.knockdowns}`;
      if (this.el.dispatchName) this.el.dispatchName.textContent = state.fire.name;
      if (this.el.dispatchDist) this.el.dispatchDist.textContent = `${state.fire.distM} m away`;
      if (this.el.dispatchCat) this.el.dispatchCat.textContent = state.fire.category;
      if (this.el.firePct) this.el.firePct.textContent = `Fire ${state.fire.intensityPct}%`;
      if (this.el.fireBar) this.el.fireBar.style.width = `${state.fire.intensityPct}%`;
    }
  }
}
