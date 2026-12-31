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

## V5 Highlights
- **Rendering & AA:** Metal 4.0 Forward+, Apple Silicon **MetalFX Spatial** upscaling, **2× MSAA + SMAA + 8× Anisotropic Filtering**, debanding, MSAA Alpha-to-Coverage foliage, 2× MSAA live vehicle mirrors, hardware occlusion culling, and 2-tier spatial-chunked MultiMesh forest LODs.
- **Solid Jolt Physics Collisions:** Native Godot 4.8 **Jolt Physics** + continuous 4 km × 4 km USGS DEM `HeightMapShape3D` + spatial 72m `CollisionStreamer` (solid rotated OBBs for all 27,700+ buildings, hollow 4-wall walk-in core buildings with open doorways, solid Station 9 piers/animated Bay 1 door/lockers/roof, solid AI traffic with bumper-to-bumper spacing, and solid tree trunks/streetlights/hydrants).
- **Accurate Architecture:** Real 0.24m solid double-sided walls and closed overhanging architectural asphalt shingle hipped/gabled roofs (with fascia, soffits & chimneys) + commercial parapet/HVAC rooftops.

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
