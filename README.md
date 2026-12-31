# Portland Fire Station 9 & FMA 09 — 3D Digital Twin & Real-Time Firefighter Training Simulator

Real-world 3D architectural model & native **Godot 4.8 (Apple Silicon Metal Forward+)** firefighter familiarization simulator for **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd, Portland, OR 97214`) and **Fire Management Area 09 (FMA 09)**.

Built from official City of Portland public GIS data (PortlandMaps), USGS 3DEP Bare-Earth LiDAR DEM, OpenStreetMap, Poly Haven CC0 4K HDRI skies & PBR texture packs, and CC0 realistic 3D models.

## Quick Launch (macOS)
Double-click `Launch_Station9_Simulator.command` or run:
```bash
/opt/homebrew/bin/godot --path ./godot_sim
```

## Key Controls (Keyboard + Bluetooth Gamepad)
- **Walk / Sprint / Jump:** `WASD` + `Shift` + `Space` (Gamepad: Left Stick + `RT` + `A`)
- **Superman Double-Jump Flight:** Double-tap `Space` (or `A` on Gamepad, or `Tab`/`RB`) — fly freely across all of FMA 09; `Shift`/`RT` for Mach boost, scroll wheel adjusts flight speed (`8–300 m/s`), double-tap `Space`/`A` again to land cleanly on any street or rooftop!
- **Drive Engine 9:** `F` (Gamepad `Y`) — sit-in driver's seat with live 2× MSAA West-Coast side mirrors, overhead backup camera, BOEC MDT CAD, strobes (`L`), siren (`H`), headlights (`K`), Bay 1 door (`G`), instant clear-road reset (`R`).
- **Views & Quick Jump:** `V` (Gamepad `LB`) toggles 1st/3rd person; `1–6` quick-jump across Station 9, Engine 9 Cab, 1912 Belmont Firehouse, Laurelhurst, Mt. Tabor & Providence Hospital; `U` toggles the Time-of-Day, Weather & GIS control drawer.

## V6 Highlights
- **Procedural Spatial Audio Engine (`SimAudioManager` + `SirenAudioSynthesizer`):** RPM-responsive Cummins diesel rumble, turbo spool, Allison automatic shift curve, pneumatic air-brake release hiss, OSHA reverse alarm, 4-mode PF&R siren (`Wail`/`Yelp`/`Phaser`) + Grover brass air horn, material-aware footsteps, Bay 1 door motor rumble, Motorola Quick-Call II BOEC Station 9 dispatch tones, PNW rain/thunder, and Superman flight wind rush.
- **1:1 Official PortlandMaps PBOT Road Markings & Streetscape:** Built directly from City of Portland `PBOT_Assets` & `Transportation` GIS (`1,577` surveyed lane/crosswalk/stop-bar lines, `38` green bike boxes & red Rose Lane bus-only lanes, `428` turn arrows & bike sharrows, `3,396` concrete curbs, `285` improved street corners, `39` concrete islands, `45` landscaped bioswales, `848` cobra-head LED streetlights, `190` STOP signs, `177` green street-name signs, `152` blue staple bike racks, `47` TriMet bus stop poles, and `330` NW Natural gas meters with yellow quarter-turn shutoff valves).
- **PBR Ground & Architecturally Rich Buildings:** Custom world-space `terrain_pbr_detail.gdshader` (lush PNW grass, dark damp Oregon dirt/mulch, and pebbled concrete driveways with dynamic rain wetness) + 1,228 3D grass tufts + horizontal Craftsman clapboard lap siding, white 3D window frames/mullions, concrete stem-wall foundations, front porches, and a per-building 1:1 street-level override pipeline (`scripts/street_level_pipeline.py` + `data/building_overrides/`).
- **Rendering, Physics & Flight:** Metal 4.0 Forward+, Apple Silicon MetalFX Spatial + 2× MSAA + SMAA + 8× Aniso, 2× MSAA live West-Coast side mirrors, live windshield wipers & digital dash readout, native Jolt Physics + 4 km DEM `HeightMapShape3D` + spatial 72m `CollisionStreamer`, and Superman double-jump flight (`2× Space` / `2× A`).

## Full Reproducible Data & Asset Pipeline
1. Pull official PortlandMaps GIS, USGS 3DEP DEM, Urban Forestry trees, water mains, PBOT sidewalks/streetlights & CC0 PBR/3D assets:
   ```bash
   python3 scripts/fetch_gis_data.py
   python3 scripts/fetch_gis_extra.py
   python3 scripts/fetch_gis_training.py
   python3 scripts/compute_response_analytics.py
   python3 scripts/fetch_aaa_assets.py
   python3 scripts/fetch_mint_catalog.py
   python3 scripts/download_aaa_models.py
   ```
2. Build Blender master scene & export V4 PBR world + normalized CC0 assets + GPU MultiMesh GPS tables:
   ```bash
   /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_fma9_scene.py
   /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/prepare_aaa_assets.py
   /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v4_pbr_world.py
   ```
3. Launch Godot 4.8 simulator:
   ```bash
   /opt/homebrew/bin/godot --path ./godot_sim
   ```
