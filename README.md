# Portland Fire Station 9 & FMA 09 — 3D Digital Twin & Real-Time Firefighter Training Simulator

Real-world 3D architectural model & native **Godot 4.8 (Apple Silicon Metal Forward+)** firefighter familiarization simulator for **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd, Portland, OR 97214`) and **Fire Management Area 09 (FMA 09)**.

Built from official City of Portland public GIS data (PortlandMaps), USGS 3DEP Bare-Earth LiDAR DEM, OpenStreetMap, Poly Haven CC0 4K HDRI skies & PBR texture packs, and CC0 realistic 3D models.

## Quick Launch (macOS)
Double-click `Launch_Station9_Simulator.command` or run:
```bash
/opt/homebrew/bin/godot --path ./godot_sim
```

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
