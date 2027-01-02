# Portland Fire Station 9 & FMA 09 Simulator — Agent & Engineering Architecture

> **Audience:** AI coding agents and engine developers. Human/player-facing gameplay showcase lives in [`README.md`](../README.md).

---

## 1. Deployment Targets (Strictly Two Supported Paths)

1. **Desktop Native macOS (Primary AAA Target — Godot 4.8 Metal 4.0 Forward+ + Jolt Physics):**
   - Launcher app: `Station 9 Simulator.app` (generated via `python3 scripts/build_macos_dock_app.py --install-applications`, includes `NSMicrophoneUsageDescription` for `[M]` voice Mayday).
   - CLI / Terminal launcher: `./Launch_Station9_Simulator.command` or `/Applications/Godot.app/Contents/MacOS/Godot --path godot_sim`.
   - Entry scene: `godot_sim/scenes/boot_splash.tscn` -> threaded async load of `godot_sim/scenes/main.tscn` (`~13–15 s` playable, deferred outer-district streaming).
   - Rendering: Native Apple Silicon EDR/HDR (`DisplayServer.window_request_hdr_output(true)`, `viewport/hdr_2d=true`), `Environment.TONE_MAPPER_AGX`, 4× MSAA + FXAA, 16× AF, High PSSM shadows, SSAO.
   - Performance targets on Apple M2 16 GB: **`38–60 FPS`**, **`< 1.85 GB` VRAM**, **`9/9` Jolt collision self-test**, **0 errors / 0 leaked RIDs at exit**.

2. **GitHub Pages Native Three.js Full Desktop-Parity Web & iPad Simulator (`docs/index.html` + `docs/play/`):**
   - Native zero-build **Three.js r170 PBR + 4-worker WASM Draco + WebP** engine in `docs/play/` (`index.html`, `sw.js`, `src/{main,world,vehicles,fire_and_hose,ui_and_audio}.js`).
   - Streams all **57 desktop GLBs** (`5` core, `11` real world/trees/cockpit/skeletal citizen, `18` rebuilt AAA fleet vehicles, `23` bespoke hero landmarks & props) compressed via **`python3 scripts/sync_web_and_desktop.py`** (which also rebuilds `Station 9 Simulator.app` on every release commit!).
   - **Full Desktop Visual & Animation Parity on M1+ iPad & Desktop** (Retina DPR `1.5–2.0`, 3D Pierce Engine 9 cockpit w/ live BOEC MDT, 19-bone skeletal firefighter & citizens, full landmarks).
   - **Platform & Control Rules:** Strictly **landscape-only** across all devices; **mobile phones require Home Screen PWA (`Add to Home Screen`)**; iPad & Desktop play directly in landscape browser; authentic Engine 9 driving uses **linear left/right steering**, simultaneous **Brake/Rev & Gas pedals**, **Master Code 3 switch**, **overhead Air Horn pull cord**, and momentary **Federal Signal Q2B Mechanical Growler** (spins up while held, coasts down on release).

---

## 2. Core Simulation & Subsystems Map (`godot_sim/scripts/`)

| Domain | Key Scripts & Shaders |
| --- | --- |
| **Orchestrator & Boot** | `main.gd` (incl. `--v16-p0..p4` verification + `_clean_quit()` audio teardown), `boot_splash.gd`, `world_data.gd` (`data/sim_runtime.json`, `data/sim_v4_instances.json`) |
| **V16 Bespoke Digital-Twin Landmarks (20 + Fred Meyer)** | `portland_v16_hero_landmarks.gd` (mounts 20 `v16_hero_*.glb` 1:1 in world meters, builds exact Jolt `*_Markers` colliders, cuts generic shells & AI panels), `scripts/build_v16_hero_*.py`, repeatable playbook in [`docs/V16_DIGITAL_TWIN_BUILDING_METHOD.md`](V16_DIGITAL_TWIN_BUILDING_METHOD.md) |
| **Rendering, HDR & Atmosphere** | `weather_lighting.gd`, `live_portland_weather.gd`, `cinematic_post_fx.gd`, `night_city_atmosphere.gd`, `facade_parallax_enhancer.gd` + `shaders/parallax_city_facade_v15.gdshader`, `pnw_street_microdetail.gd` + `shaders/pnw_asphalt_decal_v15.gdshader` |
| **NIST / UL FSRI Reading Smoke** | `fire_zone_dynamics.gd` (2-zone compartment + attic ODE), `volumetric_smoke_rig.gd`, `shaders/volumetric_smoke_jet.gdshader`, `shaders/volumetric_smoke_interior.gdshader`, `shaders/volumetric_fire_smoke.gdshader`, `fire_propagation_engine.gd`, `reading_smoke_sizeup_hud.gd`, `sim_audio_manager.gd` (`docs/V15S_NIST_READING_SMOKE_SPEC.md`, `docs/V15S_VOLUMETRIC_SHADER_ARCH.md`) |
| **SCBA, PASS, Zero-Vis & Mayday** | `turnout_donning_controller.gd`, `pass_and_scba_audio.gd`, `scba_mask_overlay.gd` + `shaders/scba_mask_visor.gdshader`, `tactile_wall_contact.gd`, `roof_sounding_and_collapse.gd`, `mayday_voice_system.gd`, `ai_command_radio_client.gd` + `scripts/ai_incident_commander_bridge.py` |
| **Radiant Exposure & Utility Grid** | `radiant_heat_exposure_engine.gd`, `portland_utility_grid_and_downed_lines.gd`, `portland_bins_and_dumpsters.gd`, `safety_accountability_system.gd` (NW Natural AC-250 gas meters + PGE ring-style glass-dome electric meters + NFPA 1500 Investigation Debrief) |
| **Apparatus, Hydraulics & EMS** | `engine9_controller.gd`, `engine9_cab_upgrade.gd`, `engine9_compartments.gd`, `pump_panel_controller.gd` (direct 3D levers/knobs/gauges), `modular_hose_system.gd`, `hydraulics_and_foam_engine.gd`, `ladders_and_ventilation.gd`, `overhaul_and_ventilation.gd` (BlowHard BH-20 Quickee PPV), `extrication_and_ems.gd` (Holmatro Jaws + Stryker cot + LIFEPAK 35), `victim_search_and_rescue.gd`, `tactical_tools_tic_gas.gd` |
| **Portland World, Traffic & Physics** | `collision_streamer.gd`, `interior_furniture_physics.gd`, `yard_and_prop_physics_streamer.gd`, `destructible_structure.gd` (16"-OC Douglas fir wall framing), `vehicle_crash_physics.gd`, `traffic_manager.gd` (6 multi-part real Portland cars + walk-in TriMet Gillig bus), `portland_civic_and_agency_fleet.gd` (PPB, SERT BearCat, MCSO, Federal, PGE bucket truck, PBOT, TriMet Sup, Garbage truck), `station9_c4_and_fleet.gd`, `pfr_crewmates.gd` (RIT rescue), `living_npcs.gd` (Skeleton3D + Jolt ragdolls), `multimesh_world.gd` (Far-Cry PNW foliage), `portland_parking_lots.gd`, `portland_hero_landmarks.gd` (Hawthorne Fred Meyer), `portland_monuments_v15.gd` (Coe Circle Joan of Arc + Laurelhurst gates), `chavez_real_businesses_and_interiors.gd`, `portland_micro_landscaping.gd`, `detailed_building_interiors.gd`, `station9_living_interior.gd`, `gaussian_splat_loader.gd` |
| **Studio HUD & Menus** | `sim_hud.gd` (top-left stats, zero bottom keybar), `tactical_minimap_hud.gd` (top-right radar), `controls_help_overlay.gd` (`[?]` modal), `boec_dispatch_menu.gd`, `firehouse_life_and_ui.gd`, `incident_command_orders.gd`, `incident_command_debrief.gd`, `radial_wheel_and_gamepad.gd` |

---

## 3. Asset Pipeline, M1 Ultra Facade Factory & VRAM Rules

- **Strict Hardware & Safety Rules:**
  - Never run multiple graphical Metal Godot windows concurrently on 16 GB M2 laptops; subagents must run `--headless --check-only` / headless tests ONLY, while the coordinator runs ONE sequential live Metal capture pass at a time.
  - Never read, print, log, or commit the Street View API key secret file, and never modify `/Users/anon/Downloads/Cyberstudio/ABVStudio`.
  - Do NOT remodel Station 9's Bay 2 apparatus or station interior rooms (reserved for the user's real iPhone Gaussian Splat scans — see [`docs/IPHONE_GAUSSIAN_SPLAT_HOWTO.md`](IPHONE_GAUSSIAN_SPLAT_HOWTO.md) and `scripts/m1_video_to_gaussian_splat.py`).
  - Never use `blend_premul_alpha` in any Godot shader.
  - Always use `inst.free()` (not `queue_free()`) on detached unparented `PackedScene.instantiate()` nodes to prevent exit RID leaks.

- **M1 Ultra Facade Repack & BC7 Texture Compression:**
  ```bash
  # 1. Repack all verified M1 Ultra facades (data/building_overrides/*.json) -> ai_city_facades_v10.glb
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/v10_facade_atlas_packer.py

  # 2. Import GLBs -> Enforce BC7 + mipmaps + 2K facade / 1K prop / 512 aux caps -> Reimport
  /Applications/Godot.app/Contents/MacOS/Godot --headless --path godot_sim --import --quit
  python3 scripts/optimize_v10_texture_imports.py
  /Applications/Godot.app/Contents/MacOS/Godot --headless --path godot_sim --import --quit
  ```

- **Hydrant GIS Verification (Official City of Portland PWB ArcGIS):**
  ```bash
  python3 scripts/verify_and_sync_portlandmaps_hydrants.py --audit
  ```
  Verified `641 / 641` hydrants in FMA 09 match official `Fire_MDT_Data_Monitor/MapServer/2` with `0.0 m` drift (see [`docs/PORTLANDMAPS_HYDRANTS_AUDIT.md`](PORTLANDMAPS_HYDRANTS_AUDIT.md)).

---

## 4. Verification & Showcase Media Commands

```bash
# Headless GDScript parse check
/Applications/Godot.app/Contents/MacOS/Godot --headless --path godot_sim --check-only --no-header --script res://scripts/main.gd

# Headless NIST 2-zone Reading-Smoke ODE physics check (112 checks)
python3 scripts/verify_v15s_smoke_physics.py

# Live Metal 4.0 verification suites (run ONE at a time!)
/Applications/Godot.app/Contents/MacOS/Godot --path godot_sim --resolution 1600x960 res://scenes/main.tscn -- --capture-test --v15b
/Applications/Godot.app/Contents/MacOS/Godot --path godot_sim --resolution 1600x960 res://scenes/main.tscn -- --capture-test --v15c
/Applications/Godot.app/Contents/MacOS/Godot --path godot_sim --resolution 1600x960 res://scenes/main.tscn -- --capture-test --v15s
/Applications/Godot.app/Contents/MacOS/Godot --path godot_sim --resolution 1600x960 res://scenes/main.tscn -- --capture-test --v15fg
/Applications/Godot.app/Contents/MacOS/Godot --path godot_sim --resolution 1600x960 -- --boot-bench

# Pack 480p showcase JPEGs, 36-frame GIFs & H.264 MP4s and refresh README.md + docs/index.html
python3 scripts/pack_v15_showcase_media.py --src renders/godot_v15_truelife --out docs/media/v15_truelife --tour-gif
python3 scripts/generate_v15_readme_and_docs.py --verify-links
```

---

## 5. Next-Phase AAA Roadmap

See [`docs/V16_AAA_STUDIO_MASTERPLAN.md`](V16_AAA_STUDIO_MASTERPLAN.md) for the full 25-item first-principles Epic / CDPR / Ubisoft engineering masterplan across Cinema GI/Lighting, Multi-Room Fire Physics & AI Command, Living Portland, and Universal Web/iPhone/VegaOS Delivery.
