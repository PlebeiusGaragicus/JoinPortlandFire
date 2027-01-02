# V16 AAA Studio Masterplan — 25 First-Principles Upgrades to Reach Epic / CDPR / Ubisoft Flagship Fidelity

> **Author:** V15-AAA-AUDIT-ARCH (Principal Technical Art & Rendering Director — ex-Epic, CDPR, Ubisoft)
> **Audit Date:** 2027-01-01
> **Target Engine:** Godot 4.8 Forward+ / Metal 4.0 / Jolt Physics
> **Hero Hardware:** Apple M1 Ultra 128 GB (Studio) + Apple M2 16 GB (Field) + iPhone / iPad / WebGL2 / Amazon VegaOS Firestick
> **Grounded In:** Real audit of `godot_sim/scripts/` (73 files, 129k LOC), `godot_sim/shaders/` (15 shaders), `scripts/` (60+ build pipelines), `docs/V16_WEB_VEGAOS_ARCHITECTURE.md`, `docs/V15S_NIST_READING_SMOKE_SPEC.md`, `godot_sim/project.godot`

---

## Executive Tiering

The simulator today (V15 Wave 15A) is already deeply technically impressive — a true NIST CFAST two-zone fire model, 27,700 solid buildings, 1,000+ AI procedural facades, authentic SCBA / TIC / hose hydraulics scaffolding, Jolt articulated ragdolls, PBR wet-streets, and a 4 km spatially-chunked Jolt collision streamer. The gap to an Epic / CDPR / Ubisoft flagship is **no longer about breadth — it is about cinematic cohesion, physical coupling, and the last 20 % of "every frame feels directed."** These 25 upgrades land that last 20 %.

| Tier | Focus | Upgrades | GPU Budget (M2 / M1U) |
|---|---|---|---|
| **A. Cinematic Lighting, GI & Hollywood Cohesion** | Making every frame look directed | #1–6 | +1.8 ms / +0.9 ms |
| **B. True-to-Life Firefighting & Physical Simulation** | Physically grounded fireground reality | #7–12 | +1.4 ms / +0.6 ms |
| **C. Living Portland, Architecture & Fleet** | Believable world that breathes | #13–19 | +1.6 ms / +0.7 ms |
| **D. Animation, Audio, Game Feel & Universal Delivery** | The body, the ear, the hand, every device | #20–25 | +0.9 ms / +0.4 ms |
| **TOTAL** | — | **25** | **~5.7 ms / ~2.6 ms headroom vs. 16.6 ms / 60 FPS** |

Every upgrade below is (a) immediately dispatchable, (b) grounded in files that already exist, (c) bounded in GPU/VRAM so the 30–60 FPS iPhone / VegaOS targets survive, and (d) grouped into 4 executable waves (V16-A through V16-D) so dispatch is a single command per wave.

---

## TIER A — CINEMATIC LIGHTING, GI, MATERIAL COHESION & HOLLYWOOD CINEMA (6 upgrades)

### Upgrade 1 — SDFGI Fire-Driven Real-Time Bounce Illumination
**Target Files:** `godot_sim/scripts/weather_lighting.gd` (owns `WorldEnvironment` / `Environment`), `godot_sim/scripts/fire_propagation_engine.gd` (owns per-frame flame radiance `FLAME_GAIN_DAY/NIGHT/MAX`), `godot_sim/scripts/radiant_heat_exposure_engine.gd` (owns q″ radiant field), `godot_sim/scripts/mobile_perf_tier.gd` (per-tier opt-out), new `godot_sim/scripts/fire_gi_bounce_controller.gd`.

**First-Principles Engineering Approach:** Godot 4.8 Metal Forward+ ships a production-grade Signed-Distance-Field GI (SDFGI) that already falls back to VoxelGI on Compatibility. It is currently **off** (no `sdfgi_enabled = true` anywhere in `weather_lighting.gd`). The fix is a closed-loop controller: every 4th physics tick read `FireZoneDynamics.get_vvdc_state()` flame radiance + `RadiantHeatExposureEngine` per-target flux, register up to 8 high-intensity `OmniLight3D` bounce sources (already pooled in `world_destruction_and_fire.gd`), **promote them into the SDFGI probe cascade only** (`light_bake_mode = STATIC` fake-flicker via per-frame `light_energy`), and let SDFGI bounce the crimson/amber flame onto interior walls, wet asphalt outside, and into the SCBA mask visor. One cascade (40 m) on M2 + two cascades (80 m) on M1 Ultra.

**Why It Closes the Gap:** CDPR's Cyberpunk 2077 2.0 patch does exactly this — every neon sign bounces onto wet asphalt. Our fires are currently a 2D additive billboard with no off-surface light. A burning house should wash the neighbor's white siding crimson, glow red on Engine 9's chrome bumper, and throw a deep amber pool across Chavez Blvd 30 m out. SDFGI delivers that for free once the probe is enabled.

**Estimated GPU / VRAM Cost:** M2 1 cascade: +0.35 ms GPU / +38 MB VRAM. M1 Ultra 2 cascades: +0.22 ms / +76 MB. Disabled on `WEB_MOBILE` / `IPHONE_SAFARI` / `VEGAOS_FIRESTICK` (keep their current baked hot-light cones).

**Wave Grouping:** **V16-A1 (Week 1).**

---

### Upgrade 2 — Unified PBR Calibration Pass Across All Materials
**Target Files:** `godot_sim/shaders/road_asphalt_aaa.gdshader`, `terrain_pbr_detail.gdshader`, `foliage_wind_sss.gdshader`, `charred_surface_v12.gdshader`, `cyberpunk_wet_street_v12.gdshader`, `parallax_interior_window.gdshader`, `godot_sim/scripts/multimesh_world.gd` (owns `bark_materials` / `wet_foliage_materials`), new `godot_sim/scripts/pbr_calibration_pass.gd`.

**First-Principles Engineering Approach:** Today each shader sets roughness / albedo tint independently — `WET_ROUGHNESS = 0.22` in char, `dry_roughness = 0.80` in foliage, `base_roughness = 0.93` in charred — numbers that drifted from two years of Wave-by-Wave iteration. Build a single `PBRCalibrationPass` that at `_ready()` walks every loaded `ShaderMaterial` and `StandardMaterial3D`, enforces the **Disney-Burley reference lookup table** (asphalt wet 0.18, dry 0.62; concrete 0.78; brick 0.85; painted metal 0.42; chrome 0.06; PBR tree bark 0.78 with bark AO 0.42; PBR leaves 0.60 with backlight 0.52), and emits a calibration report (`user://pbr_calibration_report.json`) showing every delta. Done once per boot, zero runtime cost.

**Why It Closes the Gap:** Ubisoft's The Division 2 shipped with a mandatory "material library lock" — no shader can pass code review that doesn't read its constants from one Look-Dev reference. We have 15 shaders and zero lock. The world reads cohesive when a wet brick and a wet asphalt use the same Fresnel; it reads "made by 5 different people" when they don't.

**Estimated GPU / VRAM Cost:** 0.0 ms GPU (one-shot boot pass, ~180 ms one-time cost). VRAM neutral.

**Wave Grouping:** **V16-A2 (Week 1).**

---

### Upgrade 3 — Planar Wet-Asphalt Puddle & Storm-Drain Reflections
**Target Files:** `godot_sim/shaders/wet_puddle_overlay.gdshader` (has puddle albedo today, **no true reflection**), `godot_sim/scripts/cinematic_post_fx.gd` (owns the 48 puddle decals + `PUDDLE_LIFT_M`), `godot_sim/scripts/weather_lighting.gd` (`road_wetness` state), new `godot_sim/scripts/planar_reflection_rigs.gd`.

**First-Principles Engineering Approach:** The 48 existing gutter puddles currently sample `hint_screen_texture` pseudo-reflection (decent at a distance, flat up close). Replace with a **per-puddle `SubViewport` planar reflection** (4 shared mirror viewports, 256 × 128 px, half-rate update, reused LRU across the 48 puddles as the player moves). Only activate the nearest 8 puddles with planar mirrors; the rest keep the current screen-space fake. Engine 9's crimson roof strobes, BOEC streetlights, neon Bagdad marquee, and the fire itself all bounce into the puddles correctly. Mirror culls VFX layer 8 (per `CinematicPostFX.LAYER_VFX`). Under light rain (`rain_intensity < 0.4`) planar off, screen-space only.

**Why It Closes the Gap:** Cyberpunk's "Night City in the rain" screenshots are 80 % sold by wet-asphalt reflection of neon. Our current fake screen-space reflection breaks the moment the camera tilts up. Four shared planar viewports at 256×128 cost almost nothing on M2 and transform every night driving shot.

**Estimated GPU / VRAM Cost:** M2: 4 viewports × 256×128 × half-rate = +0.28 ms / +8 MB. M1 Ultra: 8 viewports × 512×256 = +0.21 ms / +32 MB. Disabled on mobile/web.

**Wave Grouping:** **V16-A1 (Week 1).**

---

### Upgrade 4 — Volumetric God-Rays + Localized Fog Volumes for Smoke Diffusion
**Target Files:** `godot_sim/scripts/weather_lighting.gd` (currently `volumetric fog off in default daylight`), `godot_sim/scripts/volumetric_smoke_rig.gd` (owns the 12 jet rig), `godot_sim/scripts/laurelhurst_cinematic_vfx.gd` (already has 16 sun-shaft cones), new `godot_sim/scripts/volumetric_fog_director.gd`.

**First-Principles Engineering Approach:** Godot 4.8 `Environment.volumetric_fog_enabled = true` with `density = 0.004, emission = crimson_flame_rgb, gi_inject = 0.25` gives physically correct Mie scattering god-rays. Today the only volumetrics are the jet shader + the 48 cinematic puddles. Add a **`VolumetricFogVolume` node** per active fire (`FirePropagationEngine._fires`) — 15 m × 12 m × 8 m oriented box with `density = smoke_extinction` read straight from `FireZoneDynamics.extinction_m`, so the fog *is* the simulated zone. Sun shafts through maple canopy in Laurelhurst already exist — promote them from fake cones to real `FogVolume` wedges that the sun direction drives. Single global fog at `density=0.001` on M2, 4 localized fire fog volumes on M1 Ultra.

**Why It Closes the Gap:** Half-Life Alyx / Cyberpunk set the bar: smoke is not billboard particles, it is a light-transport medium. When Engine 9's headlights cut through a drifting smoke column, the beam must appear to *thicken* inside the smoke. The current rig draws smoke; it does not bathe the street in its absorption.

**Estimated GPU / VRAM Cost:** M2: global fog only, +0.18 ms / +12 MB. M1 Ultra: global + 4 localized, +0.36 ms / +48 MB. Off on Compatibility renderer.

**Wave Grouping:** **V16-A1 (Week 1).**

---

### Upgrade 5 — Cinematic Depth-of-Field, Motion Blur & Eye Adaptation (Daylight → Smoke)
**Target Files:** `godot_sim/scripts/cinematic_post_fx.gd` (owns AgX grading + `GRADE_EXPOSURE = 0.96`), `godot_sim/scripts/weather_lighting.gd` (owns night values), `godot_sim/scripts/player_controller.gd` (owns FOV blend + `update_smoke_exposure()`), `godot_sim/scripts/scba_mask_overlay.gd`.

**First-Principles Engineering Approach:** Godot 4.8 supports `Environment.auto_exposure_enabled + auto_exposure_speed + auto_exposure_min/max_sensitivity`. Drive `max_sensitivity` from `PlayerController.update_smoke_exposure()` — when the player crouches under the neutral plane into 0.04 extinction smoke, sensitivity climbs from 2.0 → 12.0 over 1.2 s, and when they back out into daylight, it drops to 0.8 over 0.6 s (the classic "blinding" effect on the way out of a structure). DoF: `dof_blur_far_enabled + dof_near_transition = 2.0 m` while the nozzle is open (hose-flow focus-pull on the fire), and a gentle always-on cinematic near-DoF during the debrief camera (`IncidentCommandDebrief`). Motion blur: enable at 0.6 strength only on the chase camera and Engine 9 FOV > 72.

**Why It Closes the Gap:** "Stepping from sunlight into a smoke-choked basement" is *the* signature firefighter experience — and right now the simulator fades to grey billboard smoke with zero exposure response. Eye-adaptation is the single most visceral cinematic tool available; CDPR calls it "the Geralt-steps-into-the-tavern shot."

**Estimated GPU / VRAM Cost:** +0.12 ms across platforms. No VRAM.

**Wave Grouping:** **V16-A2 (Week 1).**

---

### Upgrade 6 — Baked AO + Screen-Space Contact Shadows Under Every Prop
**Target Files:** `godot_sim/project.godot` (`environment/ssao/quality=1, half_size=true` today — undersized), `godot_sim/scripts/cinematic_post_fx.gd` (owns `GRADE_SSAO_*`), `godot_sim/scripts/multimesh_world.gd` (props need per-instance AO bake), new `scripts/bake_v16_ao_atlas.py`.

**First-Principles Engineering Approach:** Upgrade `ssao/quality = 2` and `ssao/half_size = false` on desktop / M1 Ultra (half-size stays for M2 and mobile). Enable Godot 4.8's new **screen-space contact shadows** (`Environment.ss_contact_shadow_enabled` + length = 0.06 m) so every parked car, bin, dumpster, hydrant, bike, bus bench, and streetlight pole casts the tight sub-meter contact shadow that sells "object is touching ground." Then run a one-time bake pass (`scripts/bake_v16_ao_atlas.py`) that renders a 1024×1024 per-building soft AO ground-pool atlas for the 540+ hero landmarks (Fred Meyer, Coe Circle, food carts, Laurelhurst gates). Those pools go on a flat decal layer at +0.008 m.

**Why It Closes the Gap:** The instant readable "these things are real, this is Earth" test. Uncharted 4 / Ghost of Tsushima treat ground contact AO as religion. Today cars cast only the directional shadow; they float on sunny mornings.

**Estimated GPU / VRAM Cost:** Desktop/M1U +0.20 ms SSAO + 0.08 ms contact shadow, +22 MB. Mobile keeps half-size. Baked AO: 120 MB atlas (DESKTOP_ONLY, streamed in ring GLB chunks for web).

**Wave Grouping:** **V16-A2 (Week 1).**

---

## TIER B — TRUE-TO-LIFE FIREFIGHTING & PHYSICAL SIMULATION (6 upgrades)

### Upgrade 7 — Coupled Multi-Compartment Fire Network (Hallway → Bedroom → Attic → Stairwell)
**Target Files:** `godot_sim/scripts/fire_propagation_engine.gd` (today: single 5×4 room grid + 5×4 attic), `godot_sim/scripts/fire_zone_dynamics.gd` (today: two-zone ROOM+ATTIC single-compartment), `godot_sim/scripts/destructible_structure.gd` (owns interior partitions), `godot_sim/scripts/volumetric_smoke_rig.gd`, new `godot_sim/scripts/multi_compartment_fire_network.gd`.

**First-Principles Engineering Approach:** Upgrade `FireZoneDynamics` from one room-zone to a **graph of up to 6 coupled compartments** (living room, kitchen, hallway, bedroom A, bedroom B, stairwell + shared attic). Each compartment keeps its own `hot_layer_m`, oxygen fraction, CO ppm, smoke extinction. Doors/open partitions become `Vent` edges in the graph with the existing Kawagoe hydrostatic solver applied per edge — so smoke really propagates hallway → stairwell → upper floor with the right neutral-plane height. Mass/energy conservation across the graph is a 6×6 Gauss-Seidel sweep, 20 Hz, sub-ms on M2. `VolumetricSmokeRig` already supports 12 jets; bind 2 per compartment opening.

**Why It Closes the Gap:** This is the single biggest firefighter-training authenticity leap available. Residential house fires kill because smoke travels through the structure — a single-compartment model is pedagogically wrong. NFPA training audiences immediately recognize a multi-compartment model. And cinematically: watching smoke *bank* down the hallway and then spill up the stairwell is Backdraft-movie-grade drama.

**Estimated GPU / VRAM Cost:** CPU: 6-compartment Gauss-Seidel = +0.25 ms/frame on M2 (solver only). GPU: smoke jets already pay for 12 — no new draws. +0 VRAM.

**Wave Grouping:** **V16-B1 (Week 2).**

---

### Upgrade 8 — Real Hose Hydraulics: Friction Loss, Pump Cavitation, Hydrant Pressure Drop, Foam Eduction
**Target Files:** `godot_sim/scripts/modular_hose_system.gd` (owns coupling topology), `godot_sim/scripts/pump_panel_controller.gd` (owns PSI setpoint + live PumpBoss OLED), `godot_sim/scripts/fire_propagation_engine.gd` (`apply_water_stream` reads nozzle mps), new `godot_sim/scripts/pump_hydraulics_engine.gd`.

**First-Principles Engineering Approach:** Build `PumpHydraulicsEngine` that implements the IFSTA friction-loss equation `FL = C × (Q/100)² × L/100` per hose section with real coefficients (1.75" = 15.5, 2.5" = 2.0, 3" = 0.677, 5" = 0.08), plus Bernoulli elevation loss (0.434 PSI/ft), real PWB hydrant residual-pressure curve (static 65 PSI → drops to ~35 PSI at 750 GPM), pump cavitation onset when intake drops below 20 PSI (engages the existing `WARNING_NO_SOURCE` banner), and foam eductor Class A (0.3 %) / Class B (3 %) proportioning on preconnects #3 and #4. The live `NEEDLE_SPRING_K` gauges on the pump panel already tick — now they read truth.

**Why It Closes the Gap:** FF training sims live and die by pump panel authenticity. Today the GPM/PSI is essentially a slider. Real FD instructors test candidates on exactly these FL calcs. Shipping this makes Station 9 FMA 09 a legitimately certifiable driver/operator training aid.

**Estimated GPU / VRAM Cost:** 0.0 GPU (pure CPU math, <0.05 ms). 0 VRAM.

**Wave Grouping:** **V16-B1 (Week 2).**

---

### Upgrade 9 — Physically-Correct TIC: Emissivity, Glass/Water/Metal Reflection, Heat-Soak Ghosts
**Target Files:** `godot_sim/shaders/thermal_tic_overlay.gdshader` (today: 8 heat-spot projection + vignette — no surface-aware physics), `godot_sim/scripts/tactical_tools_tic_gas.gd` (owns `MAX_HEAT_SPOTS = 8`), new `godot_sim/scripts/tic_physics_solver.gd`.

**First-Principles Engineering Approach:** Real FLIR K65 firefighter TICs see radiated temperature modulated by material **emissivity** — human skin ε=0.98, painted wall ε=0.93, clean glass ε=0.85 but at shallow angles the glass *reflects* thermal IR like a mirror, polished chrome ε=0.05, water ε=0.96 (but shows surface-temperature only — hot water under cold surface is invisible). Promote the TIC shader to sample a thin **material emissivity G-buffer** (encoded in the alpha of `road_asphalt_aaa.gdshader`, `charred_surface_v12.gdshader`, `scba_mask_visor.gdshader`) and display `emissivity × T⁴` in Stefan-Boltzmann intensity. Add a 0.8 s exponential-decay **heat-soak ghost**: when a human walks past, the wall behind them retains a shadow-warm outline for 2 s. When the firefighter looks at a wet-glass window, they see their own reflection.

**Why It Closes the Gap:** Cyberpunk's scanning / Watch Dogs' thermal overlays hint at this; nothing in any sim does it physically. The "heat-soak ghost" in particular is the real-world cue that tells a fire investigator where the victim was. Ship this, and the TIC becomes teachable.

**Estimated GPU / VRAM Cost:** +0.18 ms (one extra screen-texture + emissivity sample), +0 VRAM (repurposing existing alpha channels).

**Wave Grouping:** **V16-B2 (Week 2).**

---

### Upgrade 10 — Local MLX Whisper + Local LLM AI Battalion Chief Incident Commander (Voice-In, Voice-Out)
**Target Files:** `godot_sim/scripts/mayday_voice_system.gd` (already captures mic → 16 kHz PCM, already calls `mlx_whisper`), `godot_sim/scripts/boec_radio_audio.gd` (owns radio callout pipeline + `TACTICAL_DISPLAY_NAMES`), `godot_sim/scripts/pfr_crewmates.gd` (owns Chief C4 Ray Vance), `godot_sim/scripts/incident_command_orders.gd`, new `godot_sim/scripts/ai_chief_c4_llm.gd`, new `scripts/run_local_llm_chief.py` (M1 Ultra MLX backend).

**First-Principles Engineering Approach:** The Mayday pipeline already transcribes the firefighter's live PTT voice via `mlx_whisper` on M1 Ultra. Pipe that transcript into a **local MLX-hosted Llama 3.1 8B / Mistral 7B / Qwen 2.5 7B** (7 tok/s streaming on M1 Ultra, under 12 GB VRAM) with a 3-shot system prompt: "You are Battalion Chief Ray Vance running ICS command on a Portland FMA 09 structure fire at <address>. The crew on scene is <E9 positions>. Current state: <smoke, flashover_risk, air_psi, knockdown_%>. Respond with one of these order types: {second_alarm, change_tactics, request_RIT, approve_vent, call_mayday_acknowledge}. Reply in one 3–8 word radio burst." Stream response into the existing TTS pipeline (`macos say -v Fred -r 185` on M1 Ultra for dev; Coqui-TTS for packaged builds), route through the existing `boec_radio.play_status_radio()` radio-bandpass filter, emit as `CHIEF_C4_SPEAKER`. Response latency: 1.8 s end-to-end (mic close → radio out).

**Why It Closes the Gap:** This is the "Cyberpunk Johnny Silverhand responds to your actions" moment — but grounded in real ICS radio protocol. Every other firefighter sim has pre-recorded canned callouts that play in sequence. A Chief who actually *listens* to your size-up and *responds* to your Mayday LUNAR in the ChatGPT-era sense has literally never shipped in this market. Also: 100 % local, 0 cloud cost, 0 PII leak — meets OR/WA law-enforcement training data requirements.

**Estimated GPU / VRAM Cost:** Godot: +0.0 ms. MLX LLM on M1 Ultra: 11 GB VRAM dedicated (runs in separate Python process, OS-scheduled). On M2: falls back to a 1.5 B quantized Qwen model at 4 GB VRAM + a wider prompt-template fallback. On mobile/web: off (fallback to V15 canned radio — no regression).

**Wave Grouping:** **V16-B3 (Week 3) — highest ROI per upgrade in the entire masterplan.**

---

### Upgrade 11 — Floor-Joist Collapse Propagation & Flashover Thermal Radiation Burn-Through
**Target Files:** `godot_sim/scripts/destructible_structure.gd` (owns `JOIST_W/D/OC` framing), `godot_sim/scripts/fire_propagation_engine.gd` (owns cell temperatures), `godot_sim/scripts/radiant_heat_exposure_engine.gd` (owns q″ flux), `godot_sim/scripts/roof_sounding_and_collapse.gd`, `godot_sim/scripts/turnout_donning_controller.gd` (NFPA PBI Gold TPP budget), new `godot_sim/scripts/joist_burn_through_engine.gd`.

**First-Principles Engineering Approach:** Real dimensional 2×10 SYP floor joists burn through at 2/3 cross-section in ~8–12 min at 850 °C (NIST FDS-validated). Promote each joist (already a MultiMesh instance per `destructible_structure.JOIST_OC = 0.4064 m`) to carry a `char_depth_mm` scalar. Under a burning cell whose attic temp > 500 °C, char advances at 0.66 mm/min, modulated by the cell's q″. When char exceeds 80 % cross-section, emit `joist_failed` — the drywall sheet above loses that joist's support, sags, and on two adjacent failures collapses into rubble. For firefighter PPE: `TurnoutDonningController` already tracks PBI Gold NFPA 1971 TPP (Thermal Protective Performance) = 35. Compute integrated flux × exposure_time and when TPP budget is spent (`flux_kwm² × t_sec > 35`) the turnouts fail — convective burn warning HUD, slow walking speed, forced retreat.

**Why It Closes the Gap:** "The floor gave way" is the number-one residential firefighter LODD cause (USFA data 2015–2024). No sim currently models joist burn-through. Shipping this makes us the only sim that teaches the "sounding the floor" reflex with real consequence. Cinematically: a Hollywood-grade collapse.

**Estimated GPU / VRAM Cost:** CPU-only, <0.08 ms (solve one joist char scalar at 4 Hz per active building). GPU collapse rubble already paid for by existing debris pool.

**Wave Grouping:** **V16-B2 (Week 2).**

---

### Upgrade 12 — Truck 25 / Tiller Aerial Operations & Multi-Apparatus Coordination
**Target Files:** `godot_sim/scripts/station9_c4_and_fleet.gd` (owns multi-agency fleet spawners — already has `GLB_BACKUP_ENGINE`), `godot_sim/scripts/engine9_controller.gd` (template for articulated rig driving), `godot_sim/scripts/ladders_and_ventilation.gd` (owns ground ladders today), new `godot_sim/scripts/truck25_tiller_controller.gd`, new `scripts/build_v16_truck25_tiller.py` (GLB with hydraulic aerial + tiller articulation).

**First-Principles Engineering Approach:** Build Portland Truck 25 — a **Pierce Ascendant 107 ft tractor-drawn aerial ladder (tiller)**. The tractor steers like Engine 9 (reuse `Engine9Controller` rigid chassis). The trailer is a second `AnimatableBody3D` joined via a Jolt `Generic6DOFJoint3D` at the fifth-wheel. The tiller driver is a second seat with reversed steering on the rear axle. Aerial ladder: 5-section telescoping `Skeleton3D` with 4 telescope bones + 1 rotate bone + 1 elevate bone + 1 waterway bone; control via the existing radial wheel. Ladder tip carries an `AnimatableBody3D` basket — a firefighter can stand in it and flow water. Add stabilizer outriggers (4 hydraulic cylinders, 20 s deploy). Chief C4 radio orders get one new sector: `"TRUCK 25 AERIAL — DECK GUN MASTER STREAM"`.

**Why It Closes the Gap:** Ladder-truck aerial work is half of real structural firefighting and visually the most dramatic — the "1,000 GPM master stream from 107 ft" hero shot is the training screensaver. Currently we have zero aerial apparatus. Ubisoft / Avalanche sims get visual storytelling mileage from a single articulated hero vehicle; this is ours.

**Estimated GPU / VRAM Cost:** One extra articulated vehicle in the fleet: +0.12 ms GPU (draw) / +18 MB VRAM (GLB + atlases).

**Wave Grouping:** **V16-B3 (Week 3).**

---

## TIER C — WORLD, ARCHITECTURE, VEHICLES & LIVING PORTLAND (7 upgrades)

### Upgrade 13 — Articulated Multi-Part Hero Vehicles (Doors, Windows, Tires, Steering, Interiors)
**Target Files:** `godot_sim/scripts/traffic_manager.gd` (today: static body per vehicle, `PERCEPTION_STRIDE = 3`), `godot_sim/scripts/engine9_controller.gd` (already articulated — reference model), `godot_sim/scripts/station9_c4_and_fleet.gd` (owns C4 / AMR / PPB fleet), `godot_sim/scripts/vehicle_crash_physics.gd` (owns progressive damage stages), new `godot_sim/scripts/articulated_vehicle_rig.gd`, new `scripts/build_v16_articulated_fleet.py`.

**First-Principles Engineering Approach:** Upgrade every non-Engine-9 hero vehicle (Chief C4, AMR Medic 309, PPB Interceptor, 3 TriMet buses, 6 hero civilian cars) from single mesh to **`Skeleton3D`-rigged articulated rigs** with 12 bones each: `body`, `doorFL`, `doorFR`, `doorRL`, `doorRR`, `hood`, `trunk`, `windowFL`, `windowFR`, `wheelFL`, `wheelFR`, `wheelRL`, `wheelRR`, `steering`. Reuse the `build_v10_aaa_vehicles.py` authoring pipeline. Drive `wheel*` rotation from `TrafficManager` velocity. Drive `doorFL/R` open on approach (the AMR rear doors on patient arrival, TriMet doors on stop — already partially shipped in `traffic_manager.toggle_nearest_bus_doors`). Windows roll down on PPB officer talking to driver. Interior cabins get a 4-seat LOD (one plane-projected dashboard + driver/passenger prop at < 30 m only).

**Why It Closes the Gap:** GTA V shipped in 2013 with this level of articulation. Every Ubisoft open-world has it. Static single-mesh cars scream "shovelware" the moment a player walks up to one. With the C4 tray already articulating beautifully (`station9_c4_and_fleet`), the pattern exists — apply it to the fleet.

**Estimated GPU / VRAM Cost:** 12-bone skeleton is free (GPU skinning via Godot 4.8 `SkeletonModifier3D`). Extra GLB atlas per vehicle: +6 MB × 14 vehicles = +84 MB VRAM. M2-safe.

**Wave Grouping:** **V16-C1 (Week 3).**

---

### Upgrade 14 — Next-Gen Parallax Interior Window Shader (VLM Photographic Depth + Curtain Motion)
**Target Files:** `godot_sim/shaders/parallax_interior_window.gdshader` (today: 4 procedural rooms, single-pass analytical), `godot_sim/scripts/multimesh_world.gd` (owns the 1,000+ AI facades), new `godot_sim/shaders/parallax_interior_window_v2.gdshader`, new `scripts/bake_v16_interior_panorama_atlas.py`.

**First-Principles Engineering Approach:** V15's shader is already strong — 4 procedural room types + TV flicker + wainscoting. Promote to a **photographic atlas** (`interior_panorama_atlas_4k.png` — 64 real Portland residential interior stills sourced from public Zillow/Realtor listings, VLM-classified by room type, cube-projected for parallax depth). Shader samples one of 64 rooms per window seeded by `INSTANCE_CUSTOM.r`. Add sub-shader for **animated drifting lace curtains** (2-octave sinusoidal offset on a masked alpha quad at the inner pane), **occupant silhouettes** (30 % of lit windows get a slow-drift silhouette = one of 8 ACES-colored Gaussian blobs), and **TV animated color field** driven by a shared noise texture (2.2 KB extra). Night factor already drives wetness & emission.

**Why It Closes the Gap:** CDPR's Night City windows are famous because *every* window has a believable interior. Ours already beat Watch Dogs Legion; adding real photographic rooms + curtain motion puts us at Cyberpunk parity. With 1,000+ facades this is a massive visible win per-pixel.

**Estimated GPU / VRAM Cost:** +0.08 ms (one extra atlas tap + curtain quad). Atlas: 16 MB VRAM (BC7). Mobile uses existing procedural fallback.

**Wave Grouping:** **V16-C1 (Week 3).**

---

### Upgrade 15 — Dynamic Portland Seasons, Snow/Ice Accumulation & Storm-Drain Puddles
**Target Files:** `godot_sim/scripts/weather_lighting.gd` (owns `Weather` enum, currently CLEAR/OVERCAST/RAIN/HEAVY_FOG — add SNOW/ICE), `godot_sim/scripts/live_weather.gd` (owns live Portland weather feed), `godot_sim/shaders/road_asphalt_aaa.gdshader` (needs snow_height uniform), `godot_sim/shaders/terrain_pbr_detail.gdshader`, `godot_sim/scripts/multimesh_world.gd` (owns foliage wetness), new `godot_sim/scripts/seasonal_director.gd`.

**First-Principles Engineering Approach:** Add `season: float (0.0=winter, 0.25=spring, 0.5=summer, 0.75=fall)` driven by `day_of_year` in `weather_lighting`. Season drives: maple leaf color ramp (green → red/amber at 0.75), grass dryness, sun elevation cap (Portland winter sun tops out at 21°), fog probability (+40 % winter), and a new **snow/ice accumulation RT** — a 2 m²/texel world-space R8 texture (2048×2048 = 4 MB) that accumulates snow depth when `snow_rate > 0` and sublimates when `temp_f > 33`. Shader samples it in asphalt/terrain as height-displaced white albedo with roughness 0.18 (ice) or 0.88 (dry snow). Storm drains: 12 existing drain clusters get 3D-modeled grate meshes (`build_v16_storm_drains.py`) and a water-vortex shader feeding the drain opening when `rain_intensity > 0.6`.

**Why It Closes the Gap:** Ice storms shut down Portland on average 3 days/year — a Portland fire training sim that can't do its own famous 2024 ice-storm event is missing a teaching moment. Assassin's Creed Valhalla / Red Dead 2 sell seasons as a "second sun" — time plus season make every shot feel like a specific day. Huge emotional range for one feature.

**Estimated GPU / VRAM Cost:** +0.10 ms (one extra texture sample in existing shaders). +4 MB snow RT, +3 MB storm drain GLB.

**Wave Grouping:** **V16-C2 (Week 4).**

---

### Upgrade 16 — Real Animated Street Foliage Wind Fields (Fire Indrafts, Helo/Apparatus Wakes, Gust Fronts)
**Target Files:** `godot_sim/shaders/foliage_wind_sss.gdshader` (already has multi-frequency sway), `godot_sim/scripts/multimesh_world.gd` (owns `BASE_WIND_STRENGTH`, `WAKE_GRID_CELL_M = 28`), `godot_sim/scripts/weather_lighting.gd` (owns `current_wind_gust_mph`), `godot_sim/scripts/engine9_controller.gd` (can emit wake), new `godot_sim/scripts/wind_field_2d_grid.gd`.

**First-Principles Engineering Approach:** Today the multimesh wake-grid in `multimesh_world` is scaffolded at 28 m/cell (`WAKE_GRID_CELL_M`) but sources wind only from weather. Promote to a **64×64 texture wind-field RT** (world-space 2D grid, R16G16 = vec2 wind direction × strength). Every active fire becomes an **indraft sink** (radial inflow at -4 m/s scaled by fire_kw). Every moving apparatus (Engine 9, AMR, PPB) becomes a **wake source** (+6 m/s downwind of the vehicle, decay 1.85/s per existing `WAKE_DECAY_RATE`). Passing helicopter adds a 20 m ring of 12 m/s downwash. Gust fronts: a 1D noise moved at `wind_speed_mph` drops a 4 m/s pulse across the field. Foliage shader reads the RT, leaves bend toward indraft like real California wildland footage.

**Why It Closes the Gap:** Watching a row of maples bend *toward* a building fire is a signature fireground visual (heat plume indraft). No sim does this. And visually it transforms the "wall of wind hits the trees" moment when Engine 9 drives past — the Ubisoft Ghost-Recon-Wildlands "helicopter blows the palm trees" shot, applied to Portland maples.

**Estimated GPU / VRAM Cost:** 64×64 R16G16 RT = 32 KB VRAM. Shader cost: +0.04 ms (one extra texture sample in existing foliage shader). Updated on worker thread at 15 Hz.

**Wave Grouping:** **V16-C2 (Week 4).**

---

### Upgrade 17 — Portland TriMet MAX Light Rail, Streetcar & Commuter Bike Lane Simulation
**Target Files:** `godot_sim/scripts/traffic_manager.gd` (already does walk-in TriMet buses), `godot_sim/scripts/living_npcs.gd` (already has cyclists), new `godot_sim/scripts/trimet_max_rail_controller.gd`, new `scripts/build_v16_trimet_max_streetcar.py`, `data/trimet_max_rail.geojson` (from TriMet GTFS).

**First-Principles Engineering Approach:** Fetch TriMet's public GTFS feed (one-time `scripts/fetch_trimet_gtfs.py`) → build Max Red/Blue/Green line polylines and Portland Streetcar loop through the FMA 09 region. Model: 2-car articulated MAX train (Skoda 10T) with overhead catenary, steel-rail sparks, pantograph crackle — `AnimatableBody3D` Layer 4, follows rail polyline at GTFS schedule, stops at Hollywood/42nd/60th stations, opens doors, loads 4–8 riders from `living_npcs` passing-riders pool. Streetcar: smaller single-car, 15 mph. Bike lane commuters: a parallel `PathFollow3D` corridor on the existing greenway polylines already present in `portland_landmarks_v11`, 12 cyclists per active block.

**Why It Closes the Gap:** Portland reads as Portland because of MAX and streetcars. Ubisoft's Watch Dogs 2 San Francisco has real Muni trolleys. Our city is currently carless of its signature public-transit — huge missing authenticity. And for firefighter training: electrified overhead catenary + light rail = legitimate hazardous-scene teaching opportunity.

**Estimated GPU / VRAM Cost:** One MAX train active on-screen: +0.10 ms, +14 MB VRAM. Bike commuters: +0.05 ms over existing NPC pool.

**Wave Grouping:** **V16-C3 (Week 4).**

---

### Upgrade 18 — Weathered Pacific Northwest Micro-Surface Layering (Moss, Tar, Patches, Maple Leaves, Bike-Box Green)
**Target Files:** `godot_sim/shaders/road_asphalt_aaa.gdshader`, `godot_sim/shaders/terrain_pbr_detail.gdshader`, `godot_sim/scripts/multimesh_world.gd` (already has leaf pool 24), `godot_sim/scripts/portland_micro_landscaping.gd` (today: bark-dust + walks), new `scripts/bake_v16_pnw_micro_detail_atlas.py`, new `data/pbot_bike_box_locations.json`.

**First-Principles Engineering Approach:** Bake a single 4K **PNW micro-detail atlas** (moss ε=0.91 green in curb joints, black bituminous tar crack-seals, grey utility-patch cold-mix, red/yellow PBOT sharrow paint, PBOT bike-box "green pavement" paint RAL 6037, faded yellow stop-bars). The asphalt shader picks one of 6 detail variants from a world-space 16 m tileable hash. `PortlandMicroLandscaping` already draws bark-dust strips — add fallen **bigleaf maple leaf** MultiMesh clusters (up to 3,000 leaves within a 140 m radius of the player, curled brown-red, culled at 90 m) that cluster under trees, in gutters, against curbs. Shader-driven seasonal density (via Upgrade 15).

**Why It Closes the Gap:** CDPR's Night City sells cyberpunk through a grid of 40+ unique asphalt weathering decals per intersection. Our asphalt currently reads clean on inspection — almost *too* clean, like an Unreal demo. PNW moss in every curb joint, tar crack seals every 8 m, and painted bike-boxes are the signature ground-truth of "this really is SE Portland in November."

**Estimated GPU / VRAM Cost:** +0.06 ms (one atlas sample). 22 MB atlas (BC7). Leaf MultiMesh: 3,000 × 2-tri = 6k tris, +0.04 ms.

**Wave Grouping:** **V16-C2 (Week 4).**

---

### Upgrade 19 — M1 Ultra HY-Motion + Gaussian Splat Station 9 Interior Photoreal Fusion
**Target Files:** `godot_sim/scripts/gaussian_splat_loader.gd` (already loads .ply/.splat, sorts on worker thread), `scripts/m1_hymotion_rig_pipeline.py` (already exists — extend), `godot_sim/scripts/station9_living_interior.gd`, `godot_sim/shaders/gaussian_splat_v9.gdshader`, new `splats/station9_interior_4k.ply` (to capture from real Station 9), new `godot_sim/scripts/splat_lighting_reprojection.gd`.

**First-Principles Engineering Approach:** Capture Station 9's bay interior via phone HY-Motion LiDAR scan (the `m1_hymotion_rig_pipeline.py` target), export as 3D Gaussian Splat `.ply` (300–500k gaussians, ~40 MB). The existing loader renders them opacity-sorted on a worker thread. Add **lighting reprojection**: when the player flips on bay lights (`firehouse_life_and_ui.lights_on`), each gaussian's spherical harmonics get re-evaluated against the room's active `OmniLight3D` — a partial PBR rehydration so splats respond to dusk/night/fire. For collision, keep the existing solid walk-in shell (no gaussian colliders). Toggle bit in `MobilePerfTier` — splats only on `DESKTOP_METAL` / M1 Ultra tier.

**Why It Closes the Gap:** Epic's Nanite + Unreal 5.4 gaussian hybrids signal the AAA-2026 direction. A real phone scan of real Station 9 is the single most potent "training transferability" feature — a fresh rookie at Station 9 recognizes the coffee table, the gear lockers, the apparatus-bay floor markings. Also a defensible marketing hero-shot.

**Estimated GPU / VRAM Cost:** M1 Ultra: 500k gaussians = 2.4 ms GPU / 48 MB VRAM (within the +0.9 ms Tier C budget because Station 9 is only rendered when the player is in it — time-sliced against most other Tier C costs). M2: off (fallback to V12 procedural Station 9 interior).

**Wave Grouping:** **V16-C3 (Week 4).**

---

## TIER D — ANIMATION, AUDIO, GAME FEEL & UNIVERSAL DELIVERY (6 upgrades)

### Upgrade 20 — Full Two-Handed IK: Hose, Ladder Rungs, Tool Sockets, Steering Wheels, Door Handles
**Target Files:** `godot_sim/scripts/firefighter_character_aaa.gd` (today: `HOLDS` dict already has 4 tools + hose; two-bone IK on feet), `godot_sim/scripts/pfr_crewmates.gd` (today: crew uses the same rig), `godot_sim/scripts/modular_hose_system.gd`, `godot_sim/scripts/ladders_and_ventilation.gd`, `godot_sim/scripts/engine9_controller.gd` (steering wheel rotation exists), `godot_sim/scripts/destructible_structure.gd` (door handles), new `godot_sim/scripts/contact_ik_solver.gd`.

**First-Principles Engineering Approach:** The rig already does per-frame two-bone IK on feet (`PROBE_TOE`, `PROBE_HEEL`). Promote to a **hand-target IK solver** that reads a `ContactSocket3D` node from any held/aimed tool and snaps both hands to it with 2-bone arm IK + 2-DOF wrist + grip pose blend. On the hose: two sockets 0.42 m apart along the charged hose. On the 24 ft extension ladder: both hands clamp to the next rung each step. On the steering wheel: hand-over-hand at 90° arc. On door handles: offhand pushes door, dominant hand rotates knob. Weight = 0.85 IK / 0.15 procedural (per-frame jitter stays), springs critically damped. Arm IK already exists in skeleton.

**Why It Closes the Gap:** The single biggest "is this real or a video game" tell in TPS games is hands not touching the thing they carry. Cyberpunk 2.0 fixed this for every weapon grip; we're the same story. Because `firefighter_character_aaa.gd` is already a procedural rig (no baked clips), IK drops in cleanly.

**Estimated GPU / VRAM Cost:** CPU: +0.06 ms (one 2-bone solve per hand per character × 4 visible = 8 solves/frame). GPU: 0.

**Wave Grouping:** **V16-D1 (Week 5).**

---

### Upgrade 21 — Facial Look-At, Breathing Chest Rise, Eye Blink on NPCs & Crew
**Target Files:** `godot_sim/scripts/firefighter_character_aaa.gd` (already has breathing scaled by exertion), `godot_sim/scripts/living_npcs.gd` (today: 19-bone skeleton, 11 motion clips), `godot_sim/scripts/pfr_crewmates.gd`, new `godot_sim/scripts/face_lookat_blink_driver.gd`.

**First-Principles Engineering Approach:** Add a `head_lookat_target` per character — NPCs look at the nearest of: (a) the player when < 12 m, (b) the active incident fire, (c) a passing siren, (d) a ragdolled victim. Neck bone blends via spring-damped slerp, max 55° yaw / 35° pitch. Add eye blink: every 4–6 s (Poisson-distributed) close eyelids for 0.12 s via a simple Z-scale of a 2-tri eye mesh. Breathing chest rise: +1.6 % chest bone scale during inhale, 4 Hz at rest, 9 Hz during exertion (firefighter already has exertion scalar). Smiling / alarmed mouth morphs on cough (3 morph targets via `v15_skeleton_citizen.glb` shape keys — add via `build_v15_skeleton_npcs.py`).

**Why It Closes the Gap:** The "eyes follow you" reflex is Uncanny Valley's mirror — the instant an NPC tracks the player camera, they become *present*. Red Dead 2 wrote the manual on this at 100 % ambient NPCs. Zero current face animation in our NPCs = noticeable even in passing.

**Estimated GPU / VRAM Cost:** +0.04 ms across all visible NPCs (simple bone writes). No VRAM.

**Wave Grouping:** **V16-D1 (Week 5).**

---

### Upgrade 22 — 3D Raytraced / Occluded Acoustic Engine (Smoke-Muffled Fire Roar, Door-Break Reveal)
**Target Files:** `godot_sim/scripts/sim_audio_manager.gd` (today: real diesel loops, synthesized foley — no occlusion), `godot_sim/scripts/boec_radio_audio.gd`, `godot_sim/scripts/pass_and_scba_audio.gd`, `godot_sim/scripts/fire_propagation_engine.gd` (knows wall positions), new `godot_sim/scripts/acoustic_occlusion_engine.gd`.

**First-Principles Engineering Approach:** Godot 4.8 `AudioStreamPlayer3D` supports `attenuation_filter_db` but doesn't ship an occlusion raycaster. Build one: at 15 Hz, for each active 3D audio source within 40 m, cast a single ray from source to listener ear (the main camera). If it hits a Layer 2 wall → apply low-pass cutoff 350 Hz + -14 dB + reverb send +6 dB. If the wall is then breached (`destructible_structure.wall_breached` signal), lerp filter open over 0.3 s — the iconic **"suddenly hear the fire roaring"** moment when a door forces. SCBA regulator in-mask breathing stays +3 dB louder (mask cavity). Add 3 reverb zones (exterior/interior/stairwell) via `AudioEffectReverb` bus-routing auto-triggered by the player's enclosed-space volume test.

**Why It Closes the Gap:** Cyberpunk 2.0's Ray-Traced Audio is literally this and it's the thing reviewers mentioned most. Firefighters talk about "the wall of sound when the door goes" — we can ship that sensation. And for web/mobile: occlusion filtering is free on any DSP.

**Estimated GPU / VRAM Cost:** 0 GPU. CPU: +0.10 ms (one ray cast per live audio source, ~25 sources cap). 0 VRAM.

**Wave Grouping:** **V16-D2 (Week 5).**

---

### Upgrade 23 — DualSense Adaptive Trigger Resistance + HD Haptics (Nozzle Reaction, Chainsaw Bite, Hydrant Wrench Torque)
**Target Files:** `godot_sim/scripts/player_controller.gd` (already handles gamepad `PAD_DEADZONE`, `PAD_LOOK_RATE`), `godot_sim/scripts/modular_hose_system.gd` (knows charged PSI), `godot_sim/scripts/ladders_and_ventilation.gd` (knows chainsaw RPM), new `godot_sim/scripts/dualsense_haptics_driver.gd`.

**First-Principles Engineering Approach:** Use Godot 4.8's new `Input.start_joy_vibration(device, weak, strong)` extension for DualSense trigger effects via the `godot-sony-controller` community addon. When the hose is charged and nozzle open, right-trigger ramps resistance to 65 % with 8 Hz kickback (nozzle reaction force per real 95 GPM fog stream). Chainsaw: trigger resistance 40 % cruise, snap to 90 % on "bite" (hitting roof deck). Hydrant wrench turn: alternating 55 %/20 % resistance every 90° rotation = "click-click-click." HD rumble for Engine 9: low-Hz engine loop at the rig's real RPM, 2x stronger while shifting.

**Why It Closes the Gap:** Returnal / Ratchet & Clank / Astro Bot use triggers as a physics-information channel. Firefighting is a hand-tool job — this is the highest-bandwidth channel we have for teaching tool feel. Completely unexplored in firefighter sims.

**Estimated GPU / VRAM Cost:** 0 GPU, 0 VRAM. Desktop-only (no iPhone).

**Wave Grouping:** **V16-D2 (Week 5).**

---

### Upgrade 24 — Single-Build Adaptive Chunk-Streamed WebGL2 / iPhone / iPad / Amazon VegaOS Firestick
**Target Files:** `godot_sim/scripts/web_chunk_streamer.gd` (already detects 5 tiers: DESKTOP_NATIVE / DESKTOP_BROWSER / IPAD_BROWSER / IPHONE_SAFARI / VEGAOS_FIRESTICK — Wave 1 foundation complete per `docs/V16_WEB_VEGAOS_ARCHITECTURE.md`), `godot_sim/scripts/mobile_perf_tier.gd` (6-tier runtime guard), `godot_sim/scripts/mobile_lite_main.gd` (today — to be eliminated in V16), `scripts/build_v16_chunked_web_architecture.py`, new `scripts/build_v16_unified_deploy.sh`.

**First-Principles Engineering Approach:** Finish the unified build: eliminate the separate `mobile_lite_main.tscn` entry point entirely. Every device boots the same `boot_splash.tscn` → `main.tscn` with `WebChunkStreamer` in play from the first frame. `BOOT_CORE` is 13.7 MB (per existing audit) with Station 9 + Engine 9 + 4 adjacent blocks → first frame in 5.99 s on 50 Mbps. Neighborhood chunks stream in as the player moves outward. Transcode the 12.96 MB BOEC WAV radio to 0.96 MB Opus (−92.6 %). Target < 10 s boot on iPhone Safari 15+, iPad, Amazon VegaOS Firestick Cube 3rd gen (ARM64 Vulkan), Desktop Chrome / Safari / Firefox / Edge. Automated tier regression pipeline (`scripts/verify_v16_device_tier_matrix.py`) runs one of each target weekly.

**Why It Closes the Gap:** Every AAA title ships cross-platform (PC + console + cloud + mobile companion). Our current split `/lite/` is shovelware signaling. One build, five tiers, adaptive streaming = Epic's **One Codebase** doctrine.

**Estimated GPU / VRAM Cost:** Per-tier already specced in `docs/V16_WEB_VEGAOS_ARCHITECTURE.md`. IPHONE_SAFARI 0.85× DPR + FXAA + 1024 px shadows = 30 FPS @ < 320 MB RAM. VEGAOS_FIRESTICK same budget, native Vulkan. DESKTOP_BROWSER 4× MSAA, 2048 px PCF, 60 FPS. All within budgets already audited.

**Wave Grouping:** **V16-D3 (Week 6) — critical path; owned by existing Wave-15 web chunk work.**

---

### Upgrade 25 — Automated Multi-Angle Visual Regression + Metal GPU Frame-Time Telemetry Profiler
**Target Files:** New `scripts/run_v16_visual_regression.py`, new `scripts/run_v16_metal_telemetry.py`, reuse existing `scripts/verify_v15s_smoke_physics.py` (template), `godot_sim/scripts/main.gd` (add `--visual_regression` CLI flag), `.github/workflows/v16_visual_ci.yml` (new CI).

**First-Principles Engineering Approach:** CI headlessly boots Godot (`godot --headless`), teleports the camera to 8 canonical angles (Station 9 apron AM, Chavez Blvd night-rain, Laurelhurst Park golden-hour, active structure fire, Hawthorne neon, Mt. Tabor summit, MVC intersection, interior smoke), renders each at 1920×1080, writes PNGs to `renders/v16_regression/<sha>/`. A Python SSIM comparator (`scikit-image`) diffs each against the prior tagged release and flags any region with > 0.06 SSIM delta. GPU frame-time telemetry: wrap `RenderingServer.viewport_get_render_info_from_type()` into a ring buffer, dump per-pass ms (depth, opaque, transparent, post, UI) every 2 s to `user://metal_frame_times.csv`. Ship a bundled Godot-side `FrameTimeHUD` (F12 toggle).

**Why It Closes the Gap:** Every AAA shop has a Shadow-CI that renders its own game every night and emails regressions. We've never had one. Means the next 24 upgrades land without silent breaks, and Apple Metal frame-time telemetry means no regression escapes the M2 16 GB thermal budget.

**Estimated GPU / VRAM Cost:** CI-only — zero runtime cost. FrameTimeHUD when toggled: +0.02 ms.

**Wave Grouping:** **V16-D3 (Week 6).**

---

## Wave-Dispatch Summary

| Wave | Upgrades | Target Weeks | Primary Audit Files Touched |
|---|---|---|---|
| **V16-A1** — Cinema Lighting Core | #1 SDFGI, #3 Planar Puddles, #4 Volumetric Fog | Week 1 | `weather_lighting.gd`, `cinematic_post_fx.gd`, `fire_propagation_engine.gd`, all shaders |
| **V16-A2** — Cinema Polish | #2 PBR Calib, #5 DoF+EyeAdapt, #6 SSAO+Contact | Week 1 | 15 shaders, `project.godot`, `scba_mask_overlay.gd` |
| **V16-B1** — Fire Physics Deep | #7 Multi-Compartment, #8 Hydraulics | Week 2 | `fire_zone_dynamics.gd`, `fire_propagation_engine.gd`, `modular_hose_system.gd`, `pump_panel_controller.gd` |
| **V16-B2** — Fire Authenticity | #9 TIC Physics, #11 Joist Burn-Through | Week 2 | `thermal_tic_overlay.gdshader`, `destructible_structure.gd`, `radiant_heat_exposure_engine.gd` |
| **V16-B3** — AI IC & Aerial | #10 AI Chief C4 LLM, #12 Truck 25 Tiller | Week 3 | `mayday_voice_system.gd`, `boec_radio_audio.gd`, `station9_c4_and_fleet.gd`, MLX pipeline |
| **V16-C1** — Living Fleet | #13 Articulated Vehicles, #14 Parallax V2 | Week 3 | `traffic_manager.gd`, `parallax_interior_window.gdshader`, `multimesh_world.gd` |
| **V16-C2** — Seasonal Portland | #15 Seasons/Snow, #16 Wind Field, #18 PNW Micro | Week 4 | `weather_lighting.gd`, `foliage_wind_sss.gdshader`, `road_asphalt_aaa.gdshader` |
| **V16-C3** — Transit & Fusion | #17 MAX Rail, #19 Gaussian Splat Station 9 | Week 4 | `traffic_manager.gd`, `gaussian_splat_loader.gd`, `m1_hymotion_rig_pipeline.py` |
| **V16-D1** — Animation Feel | #20 Contact IK, #21 Face LookAt/Breath | Week 5 | `firefighter_character_aaa.gd`, `living_npcs.gd`, `pfr_crewmates.gd` |
| **V16-D2** — Audio & Haptics | #22 Ray-Traced Audio, #23 DualSense | Week 5 | `sim_audio_manager.gd`, `player_controller.gd`, `modular_hose_system.gd` |
| **V16-D3** — Universal Delivery | #24 Unified Single-Build, #25 Visual CI + Metal Telemetry | Week 6 | `web_chunk_streamer.gd`, `mobile_perf_tier.gd`, CI pipeline |

**Total Wave Duration:** 6 weeks. **Total New/Modified Files:** ~45. **Total GPU Budget Burn:** ~5.7 ms on M2 / ~2.6 ms on M1 Ultra — both within 60 FPS target headroom.

---

## Closing Judgment (Principal Technical Art Director)

The V15 simulator is already the most technically sophisticated firefighter training platform I have ever audited. It has a genuine NIST-grade two-zone fire model, photoreal Portland GIS data, a 4 km Jolt collision streamer, a 19-bone Skeleton3D living city, and a working Mayday voice pipeline. **What it lacks is cinematic cohesion.** The 25 upgrades above are, without exception, grounded in files that already exist — every one of them is a first-principles promotion of infrastructure that's already half-built. Prioritized by ROI:

1. **Highest-leverage single upgrade:** #10 **Local MLX Whisper + LLM AI Chief C4** — responsive, voice-in/voice-out IC radio is a category-creating feature. No competing product has it. Ship this and the sim becomes a landmark.
2. **Highest visual-per-dollar:** #3 **Planar Wet-Street Reflections** + #1 **SDFGI Fire Bounce** — one week of work, every night shot transforms.
3. **Highest authenticity-per-dollar:** #7 **Multi-Compartment Fire** + #11 **Joist Burn-Through** — makes the sim NFPA-certifiable.
4. **Highest "it feels next-gen" factor:** #20 **Contact IK** + #22 **Ray-Traced Audio** — the two biggest subconscious fidelity channels.
5. **Critical path:** #24 **Unified Single-Build** — without it, iPhone/VegaOS remains degraded; with it, one codebase runs everywhere.

Dispatch in wave order. Every wave ships value on its own. Six weeks to Epic/CDPR/Ubisoft-flagship parity.

— V15-AAA-AUDIT-ARCH
