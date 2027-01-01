# Portland Fire Station 9 & FMA 09 — 3D Digital Twin & AAA Firefighting Simulator

Real-world 1:1 3D architectural digital twin & native **Godot 4.8 (Apple Silicon Metal 4.0 Forward+ + Jolt Physics)** third-person firefighting, heavy apparatus driving, zero-visibility rescue, direct 3D pump operations, and multi-company incident command simulator for **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd, Portland, OR 97214`) and **Fire Management Area 09 (FMA 09)** — spanning **4 km × 4 km** of Southeast Portland from Buckman and Hawthorne to Belmont, Division, Laurelhurst Park, and Mt. Tabor.

**[Live Showcase Portal (GitHub Pages) ↗](https://plebeiusgaragicus.github.io/JoinPortlandFire/)** · **[Station 9 iPhone Video -> 3D Gaussian Splatting Guide](docs/STATION9_GAUSSIAN_SPLAT_CAPTURE_GUIDE.md)**

Built from official City of Portland GIS (`PortlandMaps` & `PBOT_Assets`), USGS 3DEP Bare-Earth LiDAR DEM, OpenStreetMap (`51.8 km` routed street network), live Portland weather & solar/lunar telemetry, **680+ AI-rectified real Portland street-level building facades** packed into 22 BC7/ASTC GPU atlases, bespoke Blender 5.3 sculpted PBR apparatus & firefighting gear, and a **V14 Native iOS Metal + Rebuilt iPhone Safari WebGL2 PWA (`4.74 MB` `.pck`, `75–83 MB` VRAM)** edition!

<p align="center">
  <img src="docs/media/v13_gameplay/v13_highlights_tour.gif" alt="Portland Fire Station 9 & FMA 09 V13 Gameplay & Rescue Showcase Tour" width="760"/>
</p>

## V13 Live Motion Captures & 480p Videos (36-Frame Cinema Loops · Metal 4.0 Forward+ — Apple M2)

| Cyberpunk Night Rain — Code-3 Engine 9 GTA 3P Chase Driving (`56 FPS`) | Victim Fireman's Carry-Out Past Spinning PPV Fan -> Emerald EMS Triage |
| :---: | :---: |
| ![Cyberpunk Night Rain Code-3 Chase Driving](docs/media/v13_gameplay/anim_01_code3_chase_driving.gif)<br/><sub>[480p H.264 MP4 Video (1.0 MB)](docs/media/v13_gameplay/video_01_code3_chase_driving.mp4)</sub> | ![Victim Carry-Out & Spinning PPV Fan Ops](docs/media/v13_gameplay/anim_02_rescue_ppv_ops.gif)<br/><sub>[480p H.264 MP4 Video (625 KB)](docs/media/v13_gameplay/video_02_rescue_ppv_ops.mp4)</sub> |

## V14 iPhone & Mobile Optimization (Native iOS Metal + Rebuilt `4.74 MB` WebGL2 Safari PWA)

| iPhone Night-Rain Code-3 Chase — Smoked-Glass Pedals & Crimson/Blue Wet Sheen | iPhone Direct-Touch 3D Physical Pierce Pump Panel (Drag T-Handles & Spin Dial) |
| :---: | :---: |
| ![iPhone Night Rain Code-3 Driving](docs/media/v14_mobile/anim_iphone_night_rain_code3.gif)<br/><sub>[iPhone 480p H.264 MP4 Video (338 KB)](docs/media/v14_mobile/video_iphone_night_rain_code3.mp4) · **[Play Live on iPhone Safari ↗](https://plebeiusgaragicus.github.io/JoinPortlandFire/play/lite/)**</sub> | ![iPhone Direct Touch 3D Pump Panel](docs/media/v14_mobile/02_iphone_direct_touch_3d_pump.jpg)<br/><sub>Zero 2D menu • Point-scaled Dynamic Island safe insets • `119 FPS` Forward Mobile / `300 FPS` (`82 MB` VRAM) WebGL2</sub> |

| iPhone 16 Pro Landscape — Station 9, Engine 9, Chief C4 & 317 Solid Buildings | iPhone Active Structure Fire — 125 PSI Foaming Hose Arc & Victim Rescue |
| :---: | :---: |
| ![iPhone Station 9 & CoD-Style Touch HUD](docs/media/v14_mobile/01_iphone_station9_touch_hud.jpg) | ![iPhone House Fire Hose Attack](docs/media/v14_mobile/04_iphone_house_fire_attack.jpg) |

- **Zero Wall / Vehicle Clipping (`0.000 m` Penetration):** Water-tight swept colliders for Station 9 walls/piers/bay doors, Engine 9, Chief C4 + slide-out tray, AMR Medic 309, TriMet bus, and 317 real 800 m × 800 m Portland buildings (`19,612 → 8` surface audit reduction; `0 / 3,240` camera wall-clips!).
- **Call-of-Duty / GTA-Mobile Touch Feel & Bluetooth Controller Auto-Hide:** Real iOS point-sized floating left virtual thumbstick, DPI-normalized drag-to-look with `0.11 s` velocity inertia, smoked-glass treaded driving pedals + iPhone tilt-steering option, Dynamic Island & Home Bar safe insets, and auto-hiding touch overlays when a Backbone / Xbox / PlayStation controller connects.
- **Direct Finger Touch on the 3D Pump Panel:** Slide physical 3D T-handles (`0..100%`), spin the 3D FRC PumpBoss Governor dial (`~1.6 PSI/pt`), and tap intake/quick-charge switches right on Engine 9's stainless panel (`STEP BACK` safe-area pill top-right).
- **Turnkey Native iOS Metal Xcode Pipeline (`~76 MB` Compact `.ipa`) & Bulletproof Safari PWA (`4.74 MB` `.pck`):**
  - Export an Xcode project ready for iPhone/TestFlight: `python3 scripts/build_ios_xcode_project.py --check` / `--download-ios-template` / `--export --mode compact` (`MobilePerfTier` dynamic thermal resolution scaling + `< 900 MB` Jetsam guard + `Forward Mobile` Metal renderer!).
  - Bulletproof Safari WebGL2 shell with authentic Linux `systemd` boot console, Retina DPR cap (`<= 1.5×`) eliminating post-load black screens, fixed `touchend` WebKit audio unlock, bottom-center live `DBG` toggle & 1-tap safe-mode retry, and network-first `sw.js`.

## V13 Desktop Visual Showcase (480p Live Metal 4.0 Forward+ — `31–56 FPS` · `1.63 GB VRAM` · `680+` Facades · `9/9` Jolt)

| Direct 3D Physical 1500 GPM Pierce Pump Panel — Drag Levers, Spin Governor & Live 3D Needles (`53 FPS`) | Cyberpunk Rain-Night Code-3 Chase Driving — Wet Strobes, Rain & Live GPS (`56 FPS`) |
| :---: | :---: |
| ![Direct 3D Physical Pierce Pump Panel](docs/media/v13_gameplay/06_direct_3d_pump_panel.jpg) | ![Cyberpunk Night Rain Code-3 Chase](docs/media/v13_gameplay/02_cyberpunk_night_rain_code3.jpg) |

| Zero-Visibility Primary Search — FLIR K65 TIC `VICTIM ~99°F` & Concealed Hot-Spot (`51 FPS`) | Fireman's-Carry Victim Rescue Past Spinning Honda PPV Fan -> Emerald EMS Triage |
| :---: | :---: |
| ![Zero-Vis Primary Search FLIR K65 TIC](docs/media/v13_gameplay/03_primary_search_flir_tic.jpg) | ![Victim Carry-Out & PPV Fan Triage](docs/media/v13_gameplay/04_victim_carryout_ppv_triage.jpg) |

| Incident Command Radio Orders Wheel (`[`]`) — 2nd-Alarm Box, Chief C4, Engine 2 & Waving PPB Officer | MVC Extrication — Holmatro Jaws, Articulated AMR Medics, Stryker Patient & PPB Traffic Officer (`51 FPS`) |
| :---: | :---: |
| ![Incident Command Radio Orders Wheel & 2nd Alarm](docs/media/v13_gameplay/05_incident_command_orders_2nd_alarm.jpg) | ![MVC Holmatro Jaws, Articulated AMR & PPB Officer](docs/media/v13_gameplay/07_mvc_holmatro_ppb_stryker.jpg) |

| Hero Fleet & 680+ M1 Ultra Facades — 4-Wheel Grounded AMR Medic 309, Firefighter, Chief C4 & Engine 9 | 24-Hr Shift Loop & Persistent Career Progression (`user://career_save.json`) (`45 FPS`) |
| :---: | :---: |
| ![V13 Hero Fleet & 680+ Portland Facades](docs/media/v13_gameplay/01_hero_fleet_560_facades.jpg) | ![24-Hr Shift & Career Menu](docs/media/v13_gameplay/08_shift_career_station9.jpg) |

| 4 km × 4 km SE Portland & Mt. Tabor Golden-Sunset Aerial — 680+ Real Facades (`56 FPS`) | Earlier V12 Live Motion & Landmarks Archive |
| :---: | :---: |
| ![4 km SE Portland Sunset Aerial](docs/media/v13_gameplay/09_se_portland_sunset_aerial.jpg) | ![SE Hawthorne 3D Parallax Windows](docs/media/v12_aaa/03_hawthorne_parallax_windows.jpg) |

<details>
<summary><strong>More Captures — BOEC 911 CAD Dispatch, Laurelhurst Park Arch Bridge, Engine 9 Cab & V12 Highlights</strong></summary>

| Portland BOEC 911 CAD Dispatch (49 Calls) & OSM GPS | Laurelhurst Park Curved Arch Footbridge & Pond Reflections |
| :---: | :---: |
| ![BOEC 911 CAD Dispatch](docs/media/v11_ops/07_boec_cad_dispatch_gps.jpg) | ![Laurelhurst Arch Footbridge](docs/media/v11_ops/08_laurelhurst_arch_footbridge.jpg) |

| Engine 9 Cab — Live Mirrors, Rotating Needles & Live MDC | F9 Cinematic Photo Mode — PNW Ground Micro-Detail |
| :---: | :---: |
| ![Engine 9 Cab & Live MDC](docs/media/showcase/04_engine9_cab_live_mdc.jpg) | ![F9 Photo Mode PNW Micro-Detail](docs/media/v12_aaa/08_photo_mode_pnw_ground_detail.jpg) |

</details>

## What's New in V13 ("Butter-Smooth 60 FPS AAA Firefighting Gameplay & Rescue Mechanics")
- **Direct Physical 3D Pierce Enforcer 1500 GPM Pump Panel (Zero 2D Menu!):**
  - Walk up to Engine 9's brushed stainless-steel driver-side pump panel (or press `[E]`/`[P]` to glide straight into the close-up 3D Pump Operator Station) and **directly manipulate every physical 3D knob, lever, valve, and switch** right on the truck:
  - Drag/toggle **4 sliding color-coded 3D T-handle discharge pull-levers** (`Preconnect 1 Red 1.75"`, `Preconnect 2 Blue 1.75"`, `Discharge 3 Gold 2.5"`, `Discharge 4 White 2.5"`), pull physical **Tank-to-Pump** & **Hydrant Steamer** intake knobs, flip the physical **`QUICK 125` chrome toggle switch** and backlit **`IDLE` / `MAX`** push-buttons, and spin/scroll the **knurled 3D FRC PumpBoss Governor rotary dial** (`0–250 PSI`) while watching **6 spring-damped 3D red needles** and the **live 3D OLED PSI/GPM display** respond in real time (full mouse, crosshair walk-up, keyboard, and gamepad control!).
- **Zero-Visibility Primary Search & Fireman's-Carry Victim Rescue:**
  - Active structure fires spawn 1–2 unconscious trapped civilians on verified interior floor plans with muffled cough audio and **FLIR K65 thermal signatures (`VICTIM ~99°F`)** visible right through dense smoke and drywall.
  - Low-crawl beneath the thermal smoke layer (`C`), press `[E]` to hoist victims cleanly onto your right shoulder (anatomical fireman's carry with weighted stride gait), and carry them out the front doorway to the **pulsing emerald EMS Triage Zone** for handoff to articulated **AMR paramedics & Stryker stretcher**!
- **Spinning Honda/SuperVac PPV Blower Fan & Post-Knockdown Overhaul:**
  - Deploy the sculpted 9,412-tri yellow/red **PPV Blower Fan** (`v13_ppv_fan.glb`) outside any smoking doorway to visibly purge interior smoke and cool rooms over 15 seconds, then complete post-knockdown **Overhaul** using FLIR K65 TIC + NY Roof Hook / Pike Pole + hoseline to extinguish hidden wall/attic hot spots before they rekindle!
- **Interactive Incident Command Radio Orders Wheel (`\`` / `,` / Gamepad D-Pad Left) & Multi-Company 2nd Alarms:**
  - Sleek translucent frosted-glass 6-sector command wheel to dispatch live tactical orders (**Brooks: Hit Hydrant**, **Reyes: Advance 1.75" Line**, **Lindholm: 360° / Search**, **Request 2nd Alarm Box**, **AMR: Stage Triage**, **All Companies Standby**) with obstacle-avoiding crew AI, Motorola APX radio acknowledgments, real street-arriving mutual-aid **Engine 2 + Chief C4 + AMR + PPB Cruisers**, and **sculpted hi-vis PPB Traffic-Control Officers** waving glowing traffic wands around emergency scenes!
- **Butter-Smooth Third-Person Locomotion, Heavy Apparatus Driving & 24-Hr Shift Career:**
  - **0.34 m smooth curb/stair step-up interpolation**, 0.12 s coyote jump, 0.10 s jump buffer, 0.43 s sprint-to-crouch slide, 4-wheel road-mesh slope grounding across the flat Station 9 corridor & 4 km DEM, speed-sensitive Pierce steering (`33° -> 2.3°`), critically damped chassis suspension, auto-centering GTA 3P Chase Camera (`64°–74°` speed FOV), smart Code-3 traffic pull-over & intersection yielding, and **persistent 24-hour PF&R Shift Career (`user://career_save.json`)** with 7 ranks, 4 medals, 60 s NFPA 1710 scramble timer, Stumptown coffee sprint buff, daily rig check, and animated **Tactical Objective Checklist**.
- **Metal 4.0 Forward+ Frame-Pacing & VRAM Optimization (`560+` Real Portland Facades):**
  - Cut peak VRAM by **`385 MB`** (`2,047 -> 1,662 MB`) while scaling to **560+ AI-rectified real Portland facades** across 18 BC7/ASTC GPU atlases, amortized collision streaming (`0` boundary hitches), mid-LOD tree shadow proxies (`-970K` shadow tris), per-archetype interior frustum culling, and **`41–56 FPS`** across live driving, FLIR search, direct 3D pump ops, MVC extrication, and golden-sunset aerial flight on Apple M2!
  - **Drop-In 3D Gaussian Splatting (`.ply`/`.splat`):** Built-in Metal 4.0 GPU splat slot loader ready for real iPhone walkthrough video scans of Station 9 ([Capture Guide](docs/STATION9_GAUSSIAN_SPLAT_CAPTURE_GUIDE.md)).

## Quick Launch (macOS Apple Silicon)
Double-click `Launch_Station9_Simulator.command` or run:
```bash
/Applications/Godot.app/Contents/MacOS/Godot --path ./godot_sim
```

## Unified Controls (Gamepad · Keyboard & Mouse)
| Action | Bluetooth Gamepad (Xbox / PS) | Keyboard & Mouse |
|---|---|---|
| Move / Crouch / Slide / Look / Drive | Left Stick / `R3` / Right Stick / `RT`·`LT` | `WASD` + `Shift` Sprint + `C` Crouch/Slide + Mouse |
| **8-Slice Gear Wheel / Command Orders Wheel** | Hold `LB` / `L1` (Gear) · `D-Pad Left` (Orders) | Hold `Tab` (Gear) · `` ` `` or `,` (Command Orders) |
| **Direct 3D Pump Panel** (Drag Levers / Spin Dial) | `X` near panel -> `D-Pad` focus · `A` toggle · `RT/LT` dial · `B` exit | `E` / `P` near panel (or crosshair click empty-handed) · Drag T-handles · Scroll Governor · `Q` Quick 125 |
| Context Interact (Tools, Doors, Victims, PPV Fan, Hydrants, EMS) | `X` / `Square` | `E` (Bay / Roll-up doors: `G` · Holmatro Jaws: Bay `R3` or `Shift+H`) |
| Use Tool / Spread Door / Spray Hoseline / Aim | `RT` / `R2` (Aim: `LT` / `L2`) | `Left Click` (Aim: `Right Click`, Drop: `Q`) |
| Enter / Exit Engine 9 | `Y` / `Triangle` | `F` |
| Jump / Superman Flight | `A` / `Cross` (2× Fly) | `Space` (2× Fly, Scroll speed `8–300 m/s`) |
| 1st / 3rd Person · Gear · CAD · TIC · Photo Mode | `D-Pad` (`Siren`/`Strobes`/`Wipers`) | `V` View · `T` Turnouts · Hold `O` On Air · `I` Shift/Career · `N` BOEC CAD · `Y` TIC · `F9` Photo Mode (`P` Snap) · `U` Dev HUD |

## Reproducible Pipeline
1. **GIS, LiDAR DEM & PBOT Streetscape:** `scripts/fetch_gis_data.py`, `scripts/build_v6_pbot_roads_and_streetscape.py`
2. **Blender 5.3 Master World & V10–V13 Sculpted PBR Assets:** `scripts/build_fma9_scene.py`, `scripts/build_v10_cab_details.py`, `scripts/build_v13_ppv_fan_and_tools.py`, `scripts/v10_facade_atlas_packer.py`
3. **VRAM Texture Compression & Headless Import:** `python3 scripts/optimize_v10_texture_imports.py && Godot --headless --path godot_sim --import --quit`
4. **V14 Mobile Asset Pack, iPhone Safari WebGL2 PWA & Native iOS Xcode Pipeline:** `scripts/build_mobile_asset_pack.py`, `python3 scripts/build_mobile_web_export.py --export-lite`, `python3 scripts/build_ios_xcode_project.py --check`
5. **Compact 480p Showcase Media Packer:** `python3 scripts/pack_github_media.py img|gif|mp4 ...`
