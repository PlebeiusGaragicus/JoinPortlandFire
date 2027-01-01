# Portland Fire Station 9 & FMA 09 — 3D Digital Twin & Firefighting Simulator

Real-world 1:1 3D architectural digital twin & native **Godot 4.8 (Apple Silicon Metal 4.0 Forward+ + Jolt Physics)** third-person firefighting, apparatus driving, and emergency operations simulator for **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd, Portland, OR 97214`) and **Fire Management Area 09 (FMA 09)** — spanning **4 km × 4 km** of Southeast Portland from Buckman and Hawthorne to Belmont, Division, Laurelhurst Park, and Mt. Tabor.

Built from official City of Portland GIS (`PortlandMaps` & `PBOT_Assets`), USGS 3DEP Bare-Earth LiDAR DEM, OpenStreetMap, live Portland weather telemetry, local Street View architectural rectification, and bespoke Blender 5.3 PBR assets.

<p align="center">
  <img src="docs/media/showcase/station9_fma09_highlights_360p.gif" alt="Portland Fire Station 9 & FMA 09 Simulator Tour" width="760"/>
</p>

## Visual Showcase (480p Captures — Live Metal 4.0 Forward+)

| Third-Person Firefighter & Engine 9 Compartments | Pulling Ceiling & Concealed Attic Fire Extension |
| :---: | :---: |
| ![3P Firefighter & Engine 9](docs/media/showcase/01_hero_3p_firefighter_engine9.jpg) | ![Pulling Ceiling Attic Fire](docs/media/showcase/02_pulling_ceiling_attic_fire.jpg) |

| Active Structure Fire & Hoseline Knockdown | Engine 9 Cab — Animated Gauges, Mirrors & Live BOEC MDT |
| :---: | :---: |
| ![Hoseline Knockdown](docs/media/showcase/03_hoseline_fire_knockdown.jpg) | ![Engine 9 Cab & Live MDC](docs/media/showcase/04_engine9_cab_live_mdc.jpg) |

| Cyberpunk Rain-Night SE Hawthorne Blvd & Skyline | Golden-Hour Laurelhurst Park Sun Shafts & PNW Trees |
| :---: | :---: |
| ![Night City Hawthorne](docs/media/showcase/08_night_city_hawthorne.jpg) | ![Laurelhurst Park Sun Shafts](docs/media/showcase/07_laurelhurst_sun_shafts.jpg) |

| Station 9 Floor 2 Living Quarters (Dayroom & Kitchen) | Rain Dusk Wet Puddles, Steam Vents & Pump Panel |
| :---: | :---: |
| ![Station 9 Living Quarters](docs/media/showcase/05_station9_living_quarters.jpg) | ![Rain Dusk Wet Puddles](docs/media/showcase/06_rain_dusk_puddles_steam.jpg) |

| Rigid-Body MVC Crash Deformation & Radiator Steam | Walk-In 2-Story Residential Interiors & Stairwell Cutouts |
| :---: | :---: |
| ![MVC Vehicle Crash](docs/media/showcase/09_mvc_crash_deformation.jpg) | ![Walk-In Residential Stairwell](docs/media/showcase/10_walkin_stairwell_interior.jpg) |

<p align="center">
  <img src="docs/media/showcase/11_aerial_4km_portland_fma09.jpg" alt="4 km x 4 km Portland FMA 09 Aerial View (56 FPS Aerial LOD 2)" width="760"/><br/>
  <em>Full 4 km × 4 km FMA 09 Portland aerial view running at 56 FPS with altitude-adaptive God-mode LOD</em>
</p>

## Key Features
- **AAA Third-Person Firefighting & Wall-Safe Camera:** Articulated PF&R firefighter with smooth locomotion, multi-probe wall-safe over-the-shoulder `SpringArm3D` camera, and physical tool interaction (Fire Axe, Halligan, Pike Pole, New York Roof Hook, Hydrant Wrench, 1.75" & 3"/5" Hoselines).
- **Interactive Engine 9 Apparatus:** Sit-in cab with live 2× MSAA West-Coast mirrors, overhead backup camera, live BOEC MDT CAD screen, 6 interactive roll-up compartments, crosslay & rear hose beds, exterior pump panel (`0–250 PSI`), Opticom traffic-signal preemption, Federal Q2B siren & Grover air horn, and real diesel drivetrain audio.
- **Destructible Building Mass & Dynamic Fire Spread:** Pull drywall ceilings to expose charred attic joists, breach interior walls, force locked doors, shatter windows, fight spreading structure & concealed attic fires with volumetric flames/smoke, and experience rigid-body MVC & vehicle-into-building crash deformation.
- **244+ Walk-In Portland Interiors & Living Neighborhoods:** Walk smoothly through aligned entryways and real Floor 2/3 stairwell cutouts across Craftsman homes, Station 9's living wing, and verified SE Hawthorne / Belmont / Division shops (Bagdad Theater, Powell's, Horse Brass Pub, Movie Madness, Salt & Straw, Pine State Biscuits).
- **Living City & Real PBOT Traffic:** 83+ solid AI vehicles (TriMet Line 14/15/75 buses boarding real passengers at stops, Subarus, Priuses, Rivians, PPB Interceptors, Battalion Chief C4, AMR Ambulances), 149+ articulated pedestrians, dog-walkers, cyclists, stray cats, ground crows, 23 live PBOT signalized intersections, and 3,534+ neighborhood props.
- **Hollywood PNW Atmosphere & Live Portland Weather:** Real-time hourly Portland weather & celestial sun/moon sync, volumetric rain + windshield wiper clearing shader, Laurelhurst Park (Firwood Lake, ferns, rhodies, sun shafts) & Mt. Tabor volcanic reservoirs (#5 & #6), cyberpunk rain-night streetlamp cones & wet neon bounce pools, plus a Godot 4.8 Metal **3D Gaussian Splatting (`.ply`/`.splat`)** drop-in slot system for iPhone room/building scans.
- **Apple Silicon Metal 4.0 Optimization:** Hardware-compressed ASTC/BC7 textures (`1.72 GB VRAM`), 3-tier 70m PNW tree LOD, altitude-adaptive aerial God-mode LOD (`56 FPS` over 4 km), and Jolt Physics spatial collision streaming (`9/9` collision self-test).

## Quick Launch (macOS Apple Silicon)
Double-click `Launch_Station9_Simulator.command` or run:
```bash
/Applications/Godot.app/Contents/MacOS/Godot --path ./godot_sim
```

## Core Controls (Keyboard + Gamepad)
| Action | Control |
|---|---|
| Walk / Sprint / Crouch / Jump | `WASD` + `Shift` + `C` + `Space` |
| Superman Double-Jump Flight | Double-tap `Space` (or `Tab`) — scroll adjusts flight speed (`8–300 m/s`) |
| Drive / Exit Engine 9 | `F` |
| Interact (Tools, Compartments, Doors, Hydrants, NPCs) | `E` (Roll-up / Bay doors: `G`) |
| Use Equipped Tool / Spray Hoseline | `Left Click` (Drop / Stow: `Q`) |
| 1st / 3rd Person View | `V` |
| Emergency Systems | Strobes `L` · Siren `H` · Headlights `K` · Wipers `W/Auto` |
| BOEC Dispatch / MVC Crash / Tactical Minimap | Dispatch `N` · MVC `X` · Minimap `M` · Dev Drawer `U` · Reset `R` |

## Reproducible Pipeline
1. **GIS, LiDAR DEM & PBOT Streetscape:** `scripts/fetch_gis_data.py`, `scripts/fetch_gis_extra.py`, `scripts/fetch_gis_training.py`, `scripts/build_v6_pbot_roads_and_streetscape.py`
2. **Blender 5.3 Master World & PBR Assets:** `scripts/build_fma9_scene.py`, `scripts/build_v4_pbr_world.py`, `scripts/build_v10_*.py`, `scripts/v10_facade_atlas_packer.py`
3. **Texture Compression & Headless Import:** `python3 scripts/optimize_v10_texture_imports.py && Godot --headless --path godot_sim --import --quit`
4. **Compact 480p Showcase Media Packer:** `python3 scripts/pack_github_media.py img|gif|mp4 ...`
