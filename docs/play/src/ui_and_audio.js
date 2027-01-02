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

  setGrowler(pressed) {
    this.sirenTarget = pressed ? 1 : 0;
  }

  getGrowlerSpin() {
    return this.sirenSpin;
  }

  setAirHorn(active) {
    this.hornActive = active;
    if (!this.unlocked || !this.nodes.horn) return;
    const now = this.ctx.currentTime;
    this.nodes.horn.gain.gain.setTargetAtTime(active ? 0.22 : 0.0, now, 0.03);
  }

  setEngineRpm(normRpm, active, stalled = false) {
    if (!this.unlocked || !this.nodes.diesel) return;
    const now = this.ctx.currentTime;
    const d = this.nodes.diesel;
    const baseFreq = 42 + normRpm * 78;
    d.osc1.frequency.setTargetAtTime(baseFreq, now, 0.08);
    d.osc2.frequency.setTargetAtTime(baseFreq * 1.98, now, 0.08);
    d.filter.frequency.setTargetAtTime(160 + normRpm * 420, now, 0.08);
    d.gain.gain.setTargetAtTime(stalled ? 0 : active ? 0.11 + normRpm * 0.08 : 0.015, now, stalled ? 0.35 : 0.12);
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

  playCrashImpact(intensity = 0.7) {
    if (!this.unlocked || !this.ctx || !this.nodes.master) return;
    const now = this.ctx.currentTime;
    const amp = Math.max(0.15, Math.min(1.0, intensity));

    // 1. Heavy metallic crunch noise burst
    const sr = this.ctx.sampleRate;
    const len = Math.floor(sr * (0.28 + amp * 0.25));
    const buf = this.ctx.createBuffer(1, len, sr);
    const data = buf.getChannelData(0);
    for (let i = 0; i < len; i++) {
      const env = Math.pow(1 - i / len, 1.8);
      data[i] = (Math.random() * 2 - 1) * env;
    }
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    const filt = this.ctx.createBiquadFilter();
    filt.type = "bandpass";
    filt.frequency.setValueAtTime(620 + amp * 950, now);
    filt.Q.value = 0.6;
    const g = this.ctx.createGain();
    g.gain.setValueAtTime(0.42 * amp, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + 0.35 + amp * 0.2);
    src.connect(filt);
    filt.connect(g);
    g.connect(this.nodes.master);
    src.start(now);

    // 2. Low chassis thud
    const thud = this.ctx.createOscillator();
    const tg = this.ctx.createGain();
    thud.type = "triangle";
    thud.frequency.setValueAtTime(115 + amp * 40, now);
    thud.frequency.exponentialRampToValueAtTime(34, now + 0.22);
    tg.gain.setValueAtTime(0.45 * amp, now);
    tg.gain.exponentialRampToValueAtTime(0.001, now + 0.24);
    thud.connect(tg);
    tg.connect(this.nodes.master);
    thud.start(now);
    thud.stop(now + 0.26);
  }

  playHydrantShear() {
    if (!this.unlocked || !this.ctx || !this.nodes.master) return;
    this.playCrashImpact(0.55);
    const now = this.ctx.currentTime;
    const sr = this.ctx.sampleRate;
    const buf = this.ctx.createBuffer(1, Math.floor(sr * 1.4), sr);
    const d = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    const bp = this.ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 1850;
    bp.Q.value = 0.45;
    const g = this.ctx.createGain();
    g.gain.setValueAtTime(0.28, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + 1.35);
    src.connect(bp);
    bp.connect(g);
    g.connect(this.nodes.master);
    src.start(now);
  }

  _noiseBurst(seconds, type, freq, q, gain) {
    const ctx = this.ctx;
    const now = ctx.currentTime;
    const buf = ctx.createBuffer(1, Math.floor(ctx.sampleRate * seconds), ctx.sampleRate);
    const d = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    const filter = ctx.createBiquadFilter();
    filter.type = type;
    filter.frequency.value = freq;
    filter.Q.value = q;
    const g = ctx.createGain();
    g.gain.setValueAtTime(gain, now);
    g.gain.exponentialRampToValueAtTime(0.001, now + seconds);
    src.connect(filter);
    filter.connect(g);
    g.connect(this.nodes.master);
    src.start(now);
    return { now, src, g };
  }

  /** 12.4 kV arc: 120 Hz buzz chopped into crackles, under a bright snap. */
  playElectricArc(level = 1) {
    if (!this.unlocked || !this.ctx || !this.nodes.master || level < 0.02) return;
    const dur = 0.16 + Math.random() * 0.3;
    const { now } = this._noiseBurst(dur, "highpass", 2600, 0.7, 0.3 * level);
    const buzz = this.ctx.createOscillator();
    const bg = this.ctx.createGain();
    buzz.type = "sawtooth";
    buzz.frequency.value = 120;
    bg.gain.setValueAtTime(0.0001, now);
    for (let t = 0; t < dur; t += 0.03) bg.gain.setValueAtTime(Math.random() > 0.35 ? 0.2 * level : 0.0001, now + t);
    bg.gain.setValueAtTime(0.0001, now + dur);
    buzz.connect(bg);
    bg.connect(this.nodes.master);
    buzz.start(now);
    buzz.stop(now + dur + 0.02);
  }

  playWoodSnap() {
    if (!this.unlocked || !this.ctx || !this.nodes.master) return;
    this._noiseBurst(0.09, "bandpass", 1500, 1.1, 0.85);
    this._noiseBurst(0.5, "bandpass", 420, 0.9, 0.5);
  }

  playTireBlow() {
    if (!this.unlocked || !this.ctx || !this.nodes.master) return;
    this._noiseBurst(0.07, "lowpass", 900, 0.6, 0.9);
    this._noiseBurst(0.9, "highpass", 3200, 0.5, 0.14);
  }

  update(dt, _time) {
    if (!this.unlocked || !this.nodes.siren) return;
    // Authentic Federal Signal Q2B Mechanical Growler:
    // Momentary push-button spins heavy bronze rotor UP; releasing lets flywheel WIND DOWN naturally (no electronic wail/yelp/phaser!)
    if (this.sirenTarget > 0.5) {
      const accel = 0.56 * (1.08 - 0.35 * this.sirenSpin);
      this.sirenSpin = Math.min(1.0, this.sirenSpin + dt * accel);
    } else {
      const drag = 0.125 + 0.095 * this.sirenSpin;
      this.sirenSpin = Math.max(0.0, this.sirenSpin - dt * drag);
    }

    const s = this.nodes.siren;
    const now = this.ctx.currentTime;
    if (this.sirenSpin > 0.015) {
      const freq = 95 + Math.pow(this.sirenSpin, 1.18) * 865;
      s.osc1.frequency.setTargetAtTime(freq, now, 0.035);
      s.osc2.frequency.setTargetAtTime(freq * 1.98, now, 0.035);
      s.filter.frequency.setTargetAtTime(freq * 1.45, now, 0.04);
      s.gain.gain.setTargetAtTime(Math.min(0.20, Math.pow(this.sirenSpin, 0.72) * 0.21), now, 0.04);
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
      menuDrawer: document.getElementById("menu-drawer"),
      btnMenuToggle: document.getElementById("btn-menu-toggle"),
      btnHudToggle: document.getElementById("btn-hud-toggle"),
      btnDispatch: document.getElementById("btn-dispatch"),
      btnBayDoor: document.getElementById("btn-bay-door"),
      btnLights: document.getElementById("btn-lights"),
      btnSiren: document.getElementById("btn-siren"),
      btnDriveToggle: document.getElementById("btn-drive-toggle"),
      btnMasterCode3: document.getElementById("btn-master-code3"),
      btnHorn: document.getElementById("btn-horn"),
      btnCamView: document.getElementById("btn-cam-view"),
      touchStick: document.getElementById("touch-stick"),
      touchKnob: document.getElementById("touch-knob"),
      touchHose: document.getElementById("touch-hose"),
      touchDrive: document.getElementById("touch-drive"),
      touchSiren: document.getElementById("touch-siren"),
      touchJump: document.getElementById("touch-jump"),
      touchSteerTrack: document.getElementById("touch-steer-track"),
      touchSteerKnob: document.getElementById("touch-steer-knob"),
      touchPedalGas: document.getElementById("touch-pedal-gas"),
      touchPedalBrake: document.getElementById("touch-pedal-brake"),
      touchDriveExit: document.getElementById("touch-drive-exit"),
      touchDriveCam: document.getElementById("touch-drive-cam"),
      touchMasterCode3: document.getElementById("touch-master-code3"),
      touchGrowler: document.getElementById("touch-growler"),
      hull: document.getElementById("hud-hull"),
      recordBadge: document.getElementById("record-badge"),
      recordCount: document.getElementById("record-count"),
      recordTotal: document.getElementById("record-total"),
      recordList: document.getElementById("record-list"),
      btnClearRecord: document.getElementById("btn-clear-record"),
      airHornCord: document.getElementById("air-horn-cord-wrap"),
      airHornRope: document.getElementById("air-horn-cord-rope"),
    };

    this.toastTimer = 0;
    this.serviceRecord = []; // { timestamp, type, description, severity, cost }
    this.touchState = {
      moveX: 0,
      moveY: 0,
      steerX: 0,
      gas: false,
      brake: false,
      spraying: false,
      stickId: null,
      steerId: null,
    };
    this._wireControls();
    this._wireTouchControls();
    this._renderServiceRecord();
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
    this.el.menuDrawer?.classList.toggle("open");
    this.el.btnMenuToggle?.classList.toggle("active", Boolean(this.el.menuDrawer?.classList.contains("open")));
  }

  closeMenu() {
    this.el.menuDrawer?.classList.remove("open");
    this.el.btnMenuToggle?.classList.remove("active");
  }

  // ---- PF&R Service Record: driving is never interrupted. A 3 s toast, a count on MENU, the details in the drawer ----
  logIncident({ type = "collision", description, severity = "minor", cost = 0 }) {
    this.serviceRecord.push({ timestamp: new Date(), type, description, severity, cost: Math.max(0, Math.round(cost)) });
    this._renderServiceRecord();
    this.showRadioMessage(description, 3000, true);
  }

  clearServiceRecord() {
    this.serviceRecord.length = 0;
    this._renderServiceRecord();
  }

  _renderServiceRecord() {
    const rec = this.serviceRecord;
    const usd = (v) => `$${v.toLocaleString("en-US")}`;
    if (this.el.recordBadge) {
      this.el.recordBadge.textContent = rec.length > 99 ? "99+" : String(rec.length);
      this.el.recordBadge.classList.toggle("show", rec.length > 0);
    }
    if (this.el.recordCount) this.el.recordCount.textContent = `${rec.length} incident${rec.length === 1 ? "" : "s"}`;
    if (this.el.recordTotal) this.el.recordTotal.textContent = `${usd(rec.reduce((sum, r) => sum + r.cost, 0))} liability`;
    if (!this.el.recordList) return;
    const rows = rec.slice(-40).reverse().map((r) => {
      const row = document.createElement("div");
      row.className = `record-row ${r.severity}`;
      const meta = document.createElement("div");
      meta.className = "record-meta";
      const when = document.createElement("span");
      when.textContent = `${r.timestamp.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })} · ${r.severity.toUpperCase()}`;
      const cost = document.createElement("span");
      cost.textContent = r.cost ? usd(r.cost) : "no damage";
      meta.append(when, cost);
      const text = document.createElement("div");
      text.textContent = r.description;
      row.append(meta, text);
      return row;
    });
    if (!rows.length) {
      const empty = document.createElement("div");
      empty.className = "record-empty";
      empty.textContent = "Clean record. No incidents on this shift.";
      rows.push(empty);
    }
    this.el.recordList.replaceChildren(...rows);
  }

  showRadioMessage(msg, ms = 5200, incident = false) {
    if (!this.el.radioToast) return;
    this.el.radioToast.textContent = msg;
    this.el.radioToast.classList.toggle("incident", incident);
    this.el.radioToast.classList.add("show");
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => {
      this.el.radioToast?.classList.remove("show");
    }, ms);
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
    this.el.btnMenuToggle?.addEventListener("click", () => this.toggleHudCollapse());
    this.el.btnDispatch?.addEventListener("click", () => { this.closeMenu(); this.cb.onDispatch?.(); });
    this.el.btnBayDoor?.addEventListener("click", () => { this.closeMenu(); this.cb.onBayDoor?.(); });
    this.el.btnLights?.addEventListener("click", () => this.cb.onMasterCode3?.());
    // Momentary Q2B Growler push-button (hold to spin up rotor, release to wind down!)
    const wireMomentaryGrowler = (el) => {
      if (!el) return;
      const down = (e) => {
        if (e && e.cancelable) e.preventDefault();
        el.classList.add("active");
        this.cb.onGrowler?.(true);
      };
      const up = (e) => {
        if (e && e.cancelable) e.preventDefault();
        el.classList.remove("active");
        this.cb.onGrowler?.(false);
      };
      el.addEventListener("touchstart", down, { passive: false });
      el.addEventListener("touchend", up, { passive: false });
      el.addEventListener("touchcancel", up, { passive: false });
      el.addEventListener("mousedown", down);
      el.addEventListener("mouseup", up);
      el.addEventListener("mouseleave", up);
    };
    wireMomentaryGrowler(this.el.btnSiren);
    wireMomentaryGrowler(this.el.touchSiren);
    wireMomentaryGrowler(this.el.touchGrowler);
    this.el.btnDriveToggle?.addEventListener("click", () => this.cb.onDriveToggle?.());
    this.el.btnCamView?.addEventListener("click", () => this.cb.onCameraToggle?.());

    if (this.el.btnHorn) {
      const startHorn = () => this.cb.onHorn?.(true);
      const stopHorn = () => this.cb.onHorn?.(false);
      this.el.btnHorn.addEventListener("pointerdown", startHorn);
      this.el.btnHorn.addEventListener("pointerup", stopHorn);
      this.el.btnHorn.addEventListener("pointerleave", stopHorn);
    }

    this.el.btnClearRecord?.addEventListener("click", () => this.clearServiceRecord());
    document.querySelectorAll("[data-relief]").forEach((btn) => btn.addEventListener("click", () => this.cb.onRelief?.()));

    document.querySelectorAll("[data-jump]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const slot = Number(btn.getAttribute("data-jump"));
        this.closeMenu();
        this.cb.onQuickJump?.(slot);
      });
    });

    document.querySelectorAll("[data-weather]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-weather");
        this.setActiveWeatherButton(key);
        this.closeMenu();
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
    this.el.touchJump?.addEventListener("click", () => this.cb.onDispatch?.());

    // Master Light Switch (Activates Full Code 3: Strobes + Wig-Wags + Q2B Siren)
    this.el.btnMasterCode3?.addEventListener("click", () => this.cb.onMasterCode3?.());
    this.el.touchMasterCode3?.addEventListener("click", () => this.cb.onMasterCode3?.());

    // Interactive Overhead Air Horn Pull Cord (Pull Down or Hold to Blast Grover Stuttertone!)
    const cord = this.el.airHornCord;
    const rope = this.el.airHornRope;
    if (cord) {
      let cordTouchId = null;
      let startY = 0;
      const pullDown = (clientY) => {
        const pullPx = Math.max(0, Math.min(48, clientY - startY));
        if (rope) rope.style.height = `${42 + Math.max(18, pullPx)}px`;
        cord.classList.add("pulled");
        this.cb.onHorn?.(true);
      };
      const releaseCord = () => {
        cordTouchId = null;
        if (rope) rope.style.height = "";
        cord.classList.remove("pulled");
        this.cb.onHorn?.(false);
      };
      cord.addEventListener("touchstart", (e) => {
        e.preventDefault();
        const t = e.changedTouches[0];
        cordTouchId = t.identifier;
        startY = t.clientY;
        pullDown(t.clientY);
      }, { passive: false });
      cord.addEventListener("touchmove", (e) => {
        e.preventDefault();
        for (const t of e.changedTouches) {
          if (t.identifier === cordTouchId) pullDown(t.clientY);
        }
      }, { passive: false });
      const endTouchCord = (e) => {
        for (const t of e.changedTouches) {
          if (t.identifier === cordTouchId) releaseCord();
        }
      };
      cord.addEventListener("touchend", endTouchCord);
      cord.addEventListener("touchcancel", endTouchCord);

      let mouseCordDown = false;
      cord.addEventListener("mousedown", (e) => {
        e.preventDefault();
        mouseCordDown = true;
        startY = e.clientY;
        pullDown(e.clientY);
      });
      window.addEventListener("mousemove", (e) => {
        if (mouseCordDown) pullDown(e.clientY);
      });
      window.addEventListener("mouseup", () => {
        if (mouseCordDown) {
          mouseCordDown = false;
          releaseCord();
        }
      });
    }

    // Driving Left/Right Linear Steering Control (independent multi-touch ID)
    const steerTrack = this.el.touchSteerTrack;
    const steerKnob = this.el.touchSteerKnob;
    if (steerTrack && steerKnob) {
      const updateSteer = (clientX) => {
        const rect = steerTrack.getBoundingClientRect();
        const cx = rect.left + rect.width * 0.5;
        const maxX = Math.max(24, rect.width * 0.5 - 32);
        const dx = Math.max(-maxX, Math.min(maxX, clientX - cx));
        const norm = dx / maxX;
        steerKnob.style.transform = `translate(${dx}px, 0px) rotate(${(norm * 68).toFixed(1)}deg)`;
        this.touchState.steerX = Math.abs(norm) < 0.04 ? 0 : norm;
      };
      const resetSteer = () => {
        this.touchState.steerId = null;
        this.touchState.steerX = 0;
        steerKnob.style.transform = "translate(0px, 0px) rotate(0deg)";
      };
      steerTrack.addEventListener("touchstart", (e) => {
        e.preventDefault();
        const t = e.changedTouches[0];
        this.touchState.steerId = t.identifier;
        updateSteer(t.clientX);
      }, { passive: false });
      steerTrack.addEventListener("touchmove", (e) => {
        e.preventDefault();
        for (const t of e.changedTouches) {
          if (t.identifier === this.touchState.steerId) updateSteer(t.clientX);
        }
      }, { passive: false });
      const endSteer = (e) => {
        for (const t of e.changedTouches) {
          if (t.identifier === this.touchState.steerId) resetSteer();
        }
      };
      steerTrack.addEventListener("touchend", endSteer);
      steerTrack.addEventListener("touchcancel", endSteer);
    }

    // Driving Gas & Brake/Reverse Pedals (simultaneous multi-touch with linear steering!)
    const wirePedal = (el, key) => {
      if (!el) return;
      const down = (e) => {
        e.preventDefault();
        this.touchState[key] = true;
        el.classList.add("pressed");
      };
      const up = (e) => {
        if (e && e.cancelable) e.preventDefault();
        this.touchState[key] = false;
        el.classList.remove("pressed");
      };
      el.addEventListener("touchstart", down, { passive: false });
      el.addEventListener("touchend", up, { passive: false });
      el.addEventListener("touchcancel", up, { passive: false });
      el.addEventListener("mousedown", down);
      el.addEventListener("mouseup", up);
      el.addEventListener("mouseleave", up);
    };
    wirePedal(this.el.touchPedalGas, "gas");
    wirePedal(this.el.touchPedalBrake, "brake");

    this.el.touchDriveExit?.addEventListener("click", () => this.cb.onDriveToggle?.());
    this.el.touchDriveCam?.addEventListener("click", () => this.cb.onCameraToggle?.());
  }

  resetDrivingTouchState() {
    this.touchState.steerX = 0;
    this.touchState.steerId = null;
    this.touchState.gas = false;
    this.touchState.brake = false;
    if (this.el.touchSteerKnob) this.el.touchSteerKnob.style.transform = "translate(0px, 0px)";
    this.el.touchPedalGas?.classList.remove("pressed");
    this.el.touchPedalBrake?.classList.remove("pressed");
    this.el.airHornCord?.classList.remove("pulled");
    if (this.el.airHornRope) this.el.airHornRope.style.height = "";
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

    document.body.classList.toggle("driving-mode", Boolean(state.isDriving));
    const hull = Math.round(state.hullPct ?? 100);
    document.body.classList.toggle("e9-disabled", hull <= 15);
    if (this.el.hull) this.el.hull.textContent = hull > 0 ? `E9 Hull ${hull}%` : "E9 TOTALED";
    const code3Active = Boolean(state.strobesOn);
    this.el.btnMasterCode3?.classList.toggle("active", code3Active);
    this.el.touchMasterCode3?.classList.toggle("active", code3Active);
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
      else if (hull <= 10) this.el.rigState.textContent = "OUT OF SERVICE";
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

    // Dispatch / Fire status (compact single-line pill)
    if (state.fire) {
      if (this.el.score) this.el.score.textContent = `KD: ${state.fire.knockdowns}`;
      if (this.el.dispatchName) this.el.dispatchName.textContent = state.fire.intensityPct > 0 ? `🔥 ${state.fire.name}` : "Standby";
      if (this.el.dispatchDist) this.el.dispatchDist.textContent = state.fire.intensityPct > 0 ? `${state.fire.distM}m` : "";
      if (this.el.dispatchCat) this.el.dispatchCat.textContent = state.fire.category;
      if (this.el.firePct) this.el.firePct.textContent = `Fire ${state.fire.intensityPct}%`;
      if (this.el.fireBar) this.el.fireBar.style.width = `${state.fire.intensityPct}%`;
    }
  }
}
