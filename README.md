# Portland Fire Station 9 & FMA 09 — 3D Digital Twin & AAA Firefighting Simulator

Real-world 1:1 3D architectural digital twin & native **Godot 4.8 (Apple Silicon Metal 4.0 Forward+ + Jolt Physics)** third-person firefighting, apparatus driving, rescue extrication, and multi-agency emergency operations simulator for **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd, Portland, OR 97214`) and **Fire Management Area 09 (FMA 09)** — spanning **4 km × 4 km** of Southeast Portland from Buckman and Hawthorne to Belmont, Division, Laurelhurst Park, and Mt. Tabor.

**[Live Showcase Portal (GitHub Pages) ↗](https://plebeiusgaragicus.github.io/JoinPortlandFire/)** · **[Station 9 iPhone Video -> 3D Gaussian Splatting Guide](docs/STATION9_GAUSSIAN_SPLAT_CAPTURE_GUIDE.md)**

Built from official City of Portland GIS (`PortlandMaps` & `PBOT_Assets`), USGS 3DEP Bare-Earth LiDAR DEM, OpenStreetMap (`51.8 km` routed street network), live Portland weather & solar/lunar telemetry, **412+ AI-rectified real Portland street-level building facades** packed into 13 BC7/ASTC GPU atlases, and bespoke Blender 5.3 sculpted PBR apparatus & firefighting gear.

<p align="center">
  <img src="docs/media/v12_aaa/v12_highlights_tour.gif" alt="Portland Fire Station 9 & FMA 09 V12 Hollywood Cyberpunk Portland Highlights Tour" width="760"/>
</p>

## V12 Live Motion Captures & Videos (Metal 4.0 Forward+ — Apple M2)

| Cyberpunk Night Rain Rollout, Wet Strobe Reflections & Headlight Cones | Live Fireground: Ballistic Water Arc, Autonomous PF&R Crew & Steam |
| :---: | :---: |
| ![Cyberpunk Night Rain Rollout](docs/media/v12_aaa/anim_01_cyberpunk_night_rollout.gif)<br/><sub>[480p H.264 MP4 Video](docs/media/v12_aaa/video_01_cyberpunk_night_rollout.mp4)</sub> | ![Fireground Ballistic Water & Autonomous Crew](docs/media/v12_aaa/anim_02_fireground_water_crew.gif)<br/><sub>[480p H.264 MP4 Video](docs/media/v12_aaa/video_02_fireground_water_crew.mp4)</sub> |

## V12 Visual Showcase (480p Live Metal 4.0 Captures — `29–55 FPS` · `1.88 GB VRAM` · `9/9` Jolt Physics)

| Sculpted AAA Hero Fleet: 47K AMR Medic 309, 32K Firefighter, 42K Chief C4 & 71K Engine 9 | Cyberpunk Rain-Night Wet-Asphalt Strobe Bounce, Headlight Cones & Bike Commuter |
| :---: | :---: |
| ![V12 Hero Fleet Lineup](docs/media/v12_aaa/01_hero_fleet_lineup.jpg) | ![V12 Cyberpunk Night Rain](docs/media/v12_aaa/02_cyberpunk_night_rain.jpg) |

| SE Hawthorne Blvd: 3D Parallax Interior Windows, Cherry Blossoms & 3D GPS (`55 FPS`) | Fireground Attack: Ballistic 1.75" Preconnect Stream, Autonomous Crew & Radio Subtitles |
| :---: | :---: |
| ![SE Hawthorne 3D Parallax Windows](docs/media/v12_aaa/03_hawthorne_parallax_windows.jpg) | ![Fireground Ballistic Water & Crew](docs/media/v12_aaa/04_fireground_ballistic_water.jpg) |

| MVC Extrication: Holmatro "Jaws of Life" Spreader, Stryker Stretcher & AMR Paramedics | Lived-In Portland Interior (Art, Curtains, TV, Rugs) & Thermal Smoke-Layer Crouch |
| :---: | :---: |
| ![MVC Holmatro Jaws & Stryker Stretcher](docs/media/v12_aaa/05_mvc_holmatro_stryker_amr.jpg) | ![Lived-In Interior & Thermal Crouch](docs/media/v12_aaa/06_livedin_interior_crouch.jpg) |

| Station 9 Bay: 17K Sculpted Uniform, Live Turnout Status Board, Fluorescents & Bay R3 | `F9` Cinematic Photo Mode: PBOT Manholes, Cherry Petals, Maple Leaves & 412 AI Facades |
| :---: | :---: |
| ![Station 9 Uniform & Bay Status Board](docs/media/v12_aaa/07_station9_uniform_status_board.jpg) | ![F9 Photo Mode PNW Micro-Detail](docs/media/v12_aaa/08_photo_mode_pnw_ground_detail.jpg) |

| 4 km × 4 km SE Portland & Mt. Tabor Golden-Hour Aerial (`48 FPS` · `AERIAL LOD 2`) | Handheld FLIR K65 Thermal Camera & Engine 9 1500 GPM Pump Panel |
| :---: | :---: |
| ![4 km SE Portland & Mt. Tabor Aerial](docs/media/v12_aaa/09_aerial_4km_se_portland_tabor.jpg) | ![Engine 9 1500 GPM Pump Panel](docs/media/v11_ops/03_engine9_pump_panel_hydrant.jpg) |

<details>
<summary><strong>More Captures — FLIR K65 TIC, BOEC 911 CAD Dispatch, Laurelhurst Park Arch Bridge & Engine 9 Cab</strong></summary>

| Handheld FLIR K65 Thermal Imaging Camera & Attic Scan | Portland BOEC 911 CAD Dispatch (49 Calls) & OSM GPS |
| :---: | :---: |
| ![FLIR K65 TIC Scan](docs/media/v11_ops/05_flir_k65_thermal_attic_fire.jpg) | ![BOEC 911 CAD Dispatch](docs/media/v11_ops/07_boec_cad_dispatch_gps.jpg) |

| Laurelhurst Park Curved Arch Footbridge & Pond Reflections | Engine 9 Cab — Live Mirrors, Gauges & BOEC MDT |
| :---: | :---: |
| ![Laurelhurst Arch Footbridge](docs/media/v11_ops/08_laurelhurst_arch_footbridge.jpg) | ![Engine 9 Cab & Live MDC](docs/media/showcase/04_engine9_cab_live_mdc.jpg) |

</details>

## What's New in V12 ("Hollywood Cyberpunk Portland")
- **Sculpted AAA Hero Characters & Apparatus:**
  - **31,968-tri Sculpted PF&R Firefighter & 17,328-tri Station Uniform:** Cloth wrinkle normal maps, `PORTLAND FIRE / STATION 9` turnout lettering, Scott 4500 PSI SCBA pack w/ blinking PASS LED, heel-and-toe 2-bone slope foot IK (zero foot skating), and tailored dark-navy Class-B Station Uniform with badge, gold nameplate, shoulder patch & crossbody leather radio sling.
  - **42,489-tri Chief C4, 47,341-tri AMR Medic 309 & 71,394-tri Engine 9 Chrome/Livery Kit:** Sculpted Ford Super Duty Battalion 4 command truck (see-through tinted glass with interior steering wheel & seats, twin-bar chrome grille, Oregon `E 90404` plate, 1.45 m slide-out Extendobed command tray), Ford E-450 AMR Type III ALS Ambulance, and Engine 9 chrome Federal Q2B bumper siren, twin brass air horns, diamond-plate steps & Opticom roof emitter.
- **Real Firefighting, Extrication & Autonomous Crew Operations:**
  - **Ballistic Water Physics, Alligator-Char Shader & Sparks:** True gravity-curved ballistic hoseline arcs scaled by pump PSI (`4 m @ 30 PSI -> 22 m @ 150 PSI`), pressurized white steam bursts on >180°C surfaces, fading wall splash patches, progressive `charred_surface_v12.gdshader` soot-black alligator charring with cherry-orange ember fissures, and indoor arcing electrical sparks.
  - **Holmatro "Jaws of Life" & Stryker Power-PRO XT EMS Operations:** Grab the 11,516-tri cordless Holmatro Pentheon spreader from Engine 9 **Bay R3** (or `Shift+H`), pry jammed MVC car doors open with steel-shear sparks until the door pops cleanly onto the asphalt, then stabilize trapped patients and load them onto the 13,826-tri wheeled yellow **Stryker stretcher** beside AMR Medic 309.
  - **Autonomous Fireground Crew & Bystander AI:** FF Marcus Brooks sprints to the nearest real Portland hydrant and deploys 5" yellow supply hose; FF Elena Reyes advances a 1.75" attack line and flows real knockdown water onto flames; Capt. Sarah Lindholm walks a 360° perimeter size-up; Chief Vance runs Command beside C4's tray; 2 AMR Paramedics deploy on medical/overdose/MVC scenes; bystanders gather behind the perimeter filming on glowing smartphones or coughing/stepping back from smoke.
  - **True Thermal Smoke-Layer Crouching (`C`):** Smoothly drops your collision capsule (`1.80 -> 1.08 m`) and eye height (`1.62 -> 0.92 m`) with overhead beam clearance checks so firefighters low-crawl beneath the superheated upper smoke neutral plane (`>= 1.08 m`).
- **Cyberpunk Portland Architecture, Interiors, Audio & `F9` Photo Mode:**
  - **412+ AI-Rectified Real Portland Building Facades** packed into 13 BC7/ASTC GPU atlases, **25,272 3D ray-box parallax interior windows**, 285 Portland chimneys/gutters/porch canopies, **594 PNW ground micro-details** (cherry blossom petal drifts, damp Bigleaf Maple leaves, PBOT storm grates, manhole covers, curb weeds) & vehicle-wake foliage gusts.
  - **Lived-In 244 Walk-In Interiors & Living Station 9:** 2,200+ framed PNW wall artworks, 2,400 curtain pairs, 736 lamps, glowing animated TVs, kitchen appliances & woven rugs, plus Station 9 overhead bay fluorescents, live turnout timer whiteboard, coffee station w/ steam & 1912 blueprint.
  - **Spatial Soundscape, Multi-Voice BOEC Radio, 3D GPS Chevrons & `F9` Photo Mode:** Surface-aware rain acoustics (cab roof vs concrete vs park canopy), roaring fire crackle, Holmatro hydraulic pump whine, Lifepak 15 ECG beeps, cached Motorola APX MDC-1200 tactical radio profiles with live HUD subtitles, sleek 3D holographic road-surface GPS chevrons, and a full free-camera **`F9` Cinematic Photo Mode** (`WASD` dolly, mouse orbit, `Q/E` tilt, scroll FOV `28°–85°`, `[P]` PNG capture to `user://photos/`).
  - **Drop-In 3D Gaussian Splatting (`.ply`/`.splat`):** Built-in Metal 4.0 GPU splat slot loader ready for real iPhone walkthrough video scans of Station 9 ([Capture Guide](docs/STATION9_GAUSSIAN_SPLAT_CAPTURE_GUIDE.md)).

## Quick Launch (macOS Apple Silicon)
Double-click `Launch_Station9_Simulator.command` or run:
```bash
/Applications/Godot.app/Contents/MacOS/Godot --path ./godot_sim
```

## Unified Controls (Gamepad · Keyboard & Mouse)
| Action | Bluetooth Gamepad (Xbox / PS) | Keyboard & Mouse |
|---|---|---|
| Move / Crouch / Look / Drive | Left Stick / `R3` / Right Stick / `RT`·`LT` | `WASD` + `Shift` Sprint + `C` Crouch + Mouse |
| **8-Slice Tactical Radial Wheel** | Hold `LB` / `L1` + Right Stick | Hold `Tab` + Mouse |
| Context Interact (Tools, Doors, Hydrants, EMS, NPCs) | `X` / `Square` | `E` (Bay / Roll-up doors: `G` · Holmatro Jaws: Bay `R3` or `Shift+H`) |
| Use Tool / Spread Door / Spray Hoseline / Aim | `RT` / `R2` (Aim: `LT` / `L2`) | `Left Click` (Aim: `Right Click`, Drop: `Q`) |
| Enter / Exit Engine 9 | `Y` / `Triangle` | `F` |
| Jump / Superman Flight | `A` / `Cross` (2× Fly) | `Space` (2× Fly, Scroll speed `8–300 m/s`) |
| 1st / 3rd Person · Gear · CAD · Pump · Photo Mode | D-Pad (`Siren`/`Strobes`/`Wipers`) | `V` View · `T` Turnouts · Hold `O` On Air · `I` Gear · `N` BOEC CAD · `P` Pump · `Y` TIC · `F9` Photo Mode (`P` Snap) · `U` Dev HUD |

## Reproducible Pipeline
1. **GIS, LiDAR DEM & PBOT Streetscape:** `scripts/fetch_gis_data.py`, `scripts/build_v6_pbot_roads_and_streetscape.py`
2. **Blender 5.3 Master World & V10–V12 Sculpted PBR Assets:** `scripts/build_fma9_scene.py`, `scripts/build_v12_*.py`, `scripts/v10_facade_atlas_packer.py`
3. **VRAM Texture Compression & Headless Import:** `python3 scripts/optimize_v10_texture_imports.py && Godot --headless --path godot_sim --import --quit`
4. **Compact 480p Showcase Media Packer:** `python3 scripts/pack_github_media.py img|gif|mp4 ...`
