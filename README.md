# Portland Fire Station 9 & FMA 09 — 3D Digital Twin & AAA Firefighting Simulator

Real-world 1:1 3D architectural digital twin & native **Godot 4.8 (Apple Silicon Metal 4.0 Forward+ + Jolt Physics)** third-person firefighting, apparatus driving, and multi-agency emergency operations simulator for **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd, Portland, OR 97214`) and **Fire Management Area 09 (FMA 09)** — spanning **4 km × 4 km** of Southeast Portland from Buckman and Hawthorne to Belmont, Division, Laurelhurst Park, and Mt. Tabor.

**[Live Showcase & Mobile Web Portal (GitHub Pages) ↗](https://plebeiusgaragicus.github.io/JoinPortlandFire/)**

Built from official City of Portland GIS (`PortlandMaps` & `PBOT_Assets`), USGS 3DEP Bare-Earth LiDAR DEM, OpenStreetMap (`51.8 km` routed street network), live Portland weather & solar/lunar telemetry, **232+ AI-rectified real Portland street-level building facades** packed into BC7/ASTC GPU atlases, and bespoke Blender 5.3 PBR apparatus & firefighting gear.

<p align="center">
  <img src="docs/media/v11_ops/v11_highlights_tour_360p.gif" alt="Portland Fire Station 9 & FMA 09 V11 Highlights Tour" width="760"/>
</p>

## V11 Live Motion Captures (Metal 4.0 Forward+ — Apple M2)

| 5-Stage Turnout Donning, Station Uniform & Engine 9 Crew | Pressurized 1.75" Preconnect Attack & Flashover Knockdown |
| :---: | :---: |
| ![Turnout Donning Live Clip](docs/media/v11_ops/v11_anim_c4_donning_360p.gif)<br/><sub>[480p H.264 MP4](docs/media/v11_ops/v11_anim_c4_donning_480p.mp4)</sub> | ![Fire Ops Live Clip](docs/media/v11_ops/v11_anim_fire_ops_360p.gif)<br/><sub>[480p H.264 MP4](docs/media/v11_ops/v11_anim_fire_ops_480p.mp4)</sub> |

## V11 Visual Showcase (480p Captures — `31–52 FPS` · `< 1.89 GB VRAM` · `9/9` Jolt Physics)

| Chief C4 Slide-Out Command Tray, NY Hook & PF&R Crew | Station 9 Turnout Lockers, BOEC Alert Lights & Uniform |
| :---: | :---: |
| ![Chief C4 & Crewmates](docs/media/v11_ops/01_chief_c4_tray_crewmates.jpg) | ![Station 9 Lockers & Alert Lights](docs/media/v11_ops/02_station9_lockers_alert_uniform.jpg) |

| Engine 9 1500 GPM Pump Panel & Hydrant Supply Ops | Car-Into-Building Crash, AMR Medic 309, PPB & Fire-Line Tape |
| :---: | :---: |
| ![Engine 9 Pump Panel](docs/media/v11_ops/03_engine9_pump_panel_hydrant.jpg) | ![Vehicle Into Building Multi-Agency](docs/media/v11_ops/04_car_into_building_amr_ppb.jpg) |

| Handheld FLIR K65 Thermal Camera & Concealed Attic Fire | Structure Flashover, Ceiling Pull & Living Neighborhood |
| :---: | :---: |
| ![FLIR K65 TIC Scan](docs/media/v11_ops/05_flir_k65_thermal_attic_fire.jpg) | ![Structure Flashover & Ceiling Pull](docs/media/v11_ops/06_structure_flashover_ceiling_pull.jpg) |

| Portland BOEC 911 CAD Dispatch (49 Calls) & OSM GPS | Laurelhurst Park Timber-and-Stone Arch Footbridge & Pond |
| :---: | :---: |
| ![BOEC 911 CAD Dispatch](docs/media/v11_ops/07_boec_cad_dispatch_gps.jpg) | ![Laurelhurst Arch Footbridge](docs/media/v11_ops/08_laurelhurst_arch_footbridge.jpg) |

| Cyberpunk Night Rain, Wet Strobes & Hawthorne Food Cart Pod | GTA 8-Slice Radial Wheel & Zero-Overlap Mobile Touch HUD |
| :---: | :---: |
| ![Cyberpunk Rain Hawthorne Cart Pod](docs/media/v11_ops/09_cyberpunk_night_rain_cart_pod.jpg) | ![GTA Radial Wheel & Mobile Touch](docs/media/v11_ops/10_gta_radial_wheel_mobile_touch.jpg) |

<details>
<summary><strong>More Captures — Engine 9 Cab, Station 9 Living Quarters, Stairwell Cutouts & 4 km Aerial LOD (56 FPS)</strong></summary>

| Engine 9 Cab — Live Mirrors, Gauges & BOEC MDT | Station 9 Floor 2 Living Quarters (Dayroom & Kitchen) |
| :---: | :---: |
| ![Engine 9 Cab & Live MDC](docs/media/showcase/04_engine9_cab_live_mdc.jpg) | ![Station 9 Living Quarters](docs/media/showcase/05_station9_living_quarters.jpg) |

| Walk-In 2-Story Residential Interiors & Stairwell Cutouts | 4 km × 4 km Portland FMA 09 Aerial View (56 FPS LOD 2) |
| :---: | :---: |
| ![Walk-In Residential Stairwell](docs/media/showcase/10_walkin_stairwell_interior.jpg) | ![4 km Portland Aerial](docs/media/showcase/11_aerial_4km_portland_fma09.jpg) |

</details>

## What's Inside V11
- **Authentic PF&R Firefighting Operations:**
  - **5-Stage Turnout Donning & 3M Scott SCBA Mask-Up:** Switch between Station Uniform (with crossbody leather radio sling) and full NFPA turnout gear (stepping into bunker pants, pulling on hood *before* coat, buckling helmet); hold `O` to mask up and go On Air with authentic rhythmic Scott breathing, Vibralert low-air alarm, and toxic-smoke coughing when off-air.
  - **Modular Hose Beds, Hydrant Wrench & 1500 GPM Pump Panel:** Pull 200-ft 1.75" crosslay preconnects and 3"/5" rear supply hoses, break/couple brass couplings, uncap any of **641 Portland fire hydrants** with a hydrant wrench, and operate Engine 9's interactive stainless Pump Panel (`Tank-to-Pump`, `Hydrant Steamer`, 4 discharges, `0–250 PSI` electronic pressure governor).
  - **Destructible Structures, 24-ft Ground Ladders & Roof Ventilation:** Pull drywall ceilings with a Pike Pole or 6-ft New York Roof Hook to expose charred attic joists, breach interior walls, smash 36,249 indexed breakable props, throw 75° NFPA 24-ft aluminum extension ladders onto building eaves, climb smoothly onto hip roofs, and cut smoking 4×4 roof ventilation holes with a Stihl chainsaw (`1001°C → 688°C`).
  - **Tactical Instruments & Fireground Safety:** Handheld **FLIR K65 Thermal Imaging Camera** (3 modes, renders heat blooms through drywall with 16"-OC structural rafter modulation & FSX architectural edges), **MSA Altair 4XR 4-Gas Detector** with physical NW Natural curb gas shutoff valves, plus flickering road flares, telescoping LED scene floodlights, wheel chocks, and `"FIRE LINE — DO NOT CROSS"` perimeter tape.
- **Multi-Agency Emergency Fleet & Autonomous Crew:**
  - **Engine 9 (Pierce Enforcer):** Heavy-rig braking dive/squat/roll suspension, air-brake park interlock, pump-shift neutral interlock, 4-mode windshield wipers synced to the raindrop glass shader, curved reverse backup guidelines, real CC0 inline-6 diesel idle/load/turbo/Jake brake audio, Federal Q2B siren & Grover air horn, and Opticom PBOT traffic-signal preemption.
  - **Chief C4, AMR Medic 309 & Portland Police Bureau:** Battalion Chief C4 canopy pickup with 1.45 m slide-out Extendobed command tray (whiteboard, Scott bottles, Lifepak AED), AMR Type III ALS Ambulance, and PPB Interceptor automatically dispatched by call type alongside 5 autonomous PF&R crewmates wearing authentic **Yellow (FF), Red (Captain), and White (Battalion Chief)** Cairns helmets.
- **49-Call BOEC 911 CAD Dispatch, 51.8 km OSM GPS & NFPA 1710 Career Debrief:** Filter across Structure Fire, Commercial Fire, Car Fire, Vehicle-Into-Building, MVC, Medical, Overdose, and Gas Leak calls; follow live turn-by-turn Dijkstra OSM routing; assess/stabilize scene patients and evacuate GTA-style interactive bystanders; earn post-incident NFPA 1710 grades (`S–D`) and climb from Firefighter to Battalion Chief.
- **Living Cyberpunk Portland (4 km × 4 km):** **232+ AI-rectified real Portland building facades** packed into 8 hardware-compressed BC7/ASTC GPU atlases, 244+ walk-in interiors with 105 stairwell cutouts, Laurelhurst Park's curved timber-and-stone arch footbridge & Firwood Lake mist, Hawthorne & Division Food Cart Pods with wet-reactive slate courtyards, Mt. Tabor Overlook binoculars & Adult Soapbox Derby arch, 8 Benson Bubblers, 12 live TriMet TransitTracker LED signs, 83 dynamically streamed solid AI vehicles, 207 articulated pedestrians/dog-walkers/cyclists/cats/crows, real-time hourly Portland weather + double-strike PNW sheet lightning, and drop-in **3D Gaussian Splatting (`.ply`/`.splat`)** support.
- **Controller, Mobile Touch & Keyboard-First UX:** Built-in GTA-style **8-Slice Context Radial Action Wheel** (`Tab` / `LB`), automatic **Xbox / DualSense / Touch / Keyboard** prompt glyph rewriting, and a zero-overlap **Mobile Touch Thumbstick HUD** (`F2`) with a curated `43.8 MB` WebGL2 Mobile Core packer (`scripts/build_mobile_web_export.py`).

## Quick Launch (macOS Apple Silicon)
Double-click `Launch_Station9_Simulator.command` or run:
```bash
/Applications/Godot.app/Contents/MacOS/Godot --path ./godot_sim
```

## Unified Controls (Gamepad · Mobile Touch · Keyboard)
| Action | Bluetooth Gamepad (Xbox / PS) | Mobile Touch (`F2`) | Keyboard & Mouse |
|---|---|---|---|
| Move / Look / Drive | Left Stick / Right Stick / `RT`·`LT` | Left `MOVE` Stick / Right Drag | `WASD` + Mouse (`Shift` Sprint) |
| **8-Slice Tactical Radial Wheel** | Hold `LB` / `L1` + Right Stick | Top-Right Tactical Pill Bar | Hold `Tab` + Mouse |
| Context Interact (Tools, Doors, Hydrants, NPCs) | `X` / `Square` | Gold `[E] ACT` Button | `E` (Bay / Roll-up doors: `G`) |
| Use Tool / Spray Hoseline / Aim | `RT` / `R2` (Aim: `LT` / `L2`) | Red `USE / SPRAY` Hold | `Left Click` (Aim: `Right Click`, Drop: `Q`) |
| Enter / Exit Engine 9 | `Y` / `Triangle` | Cyan `DRIVE` Button | `F` |
| Jump / Superman Flight | `A` / `Cross` (2× Fly) | Slate `JUMP` (2× Fly) | `Space` (2× Fly, Scroll speed) |
| 1st / 3rd Person View & Emergency | `R3` · D-Pad (`Siren`/`Strobes`/`Wipers`) | `3P/1P` · `TURNOUTS` · `ON AIR` · `TIC` · `DISPATCH` · `PUMP` | `V` · `T` Turnouts · Hold `O` On Air · `I` Gear · `N` BOEC CAD · `P` Pump · `Y` TIC · `U` Dev HUD |

## Reproducible Pipeline
1. **GIS, LiDAR DEM & PBOT Streetscape:** `scripts/fetch_gis_data.py`, `scripts/build_v6_pbot_roads_and_streetscape.py`
2. **Blender 5.3 Master World & V10/V11 PBR Assets:** `scripts/build_fma9_scene.py`, `scripts/build_v10_*.py`, `scripts/build_v11_*.py`, `scripts/v10_facade_atlas_packer.py`
3. **VRAM Texture Compression & Headless Import:** `python3 scripts/optimize_v10_texture_imports.py && Godot --headless --path godot_sim --import --quit`
4. **Compact 480p Showcase Media Packer:** `python3 scripts/pack_github_media.py img|gif|mp4 ...`
5. **Curated 44 MB WebGL2 Mobile Core Pack:** `python3 scripts/build_mobile_web_export.py --dry-run`
