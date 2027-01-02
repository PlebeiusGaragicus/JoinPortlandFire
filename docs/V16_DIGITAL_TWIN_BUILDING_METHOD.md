# V16 Digital Twin Building Construction Method (Repeatable FMA-Wide Playbook)

This document captures the exact ground-truth architectural reconstruction pipeline proved on the V16 hero landmarks (**Hawthorne Fred Meyer**, **Chase Bank**, **Jiffy Lube**, **Hawthorne Theatre**, **McMenamins Bagdad Theater & Pub**, **Powell's Books & 3709–3747 SE Hawthorne Block**, **Nick's Famous Coney Island & Rudy's Barbershop**, **Hawthorne Game Exchange**, **Tom's Restaurant & Bar**, and **Belmont Library**) so it can be copy-pasted and scaled systematically across every building in Portland Fire Station 9's FMA 09.

---

## 1. Ground-Truth Data Inputs (Never Guess Geometry or Businesses)

Every building script MUST start from four authoritative local datasets before writing a single vertex:

1. **Exact Portland Surveyed Footprint (`data/buildings.geojson`):**
   - Look up the parcel's exact `BLDG_ID` (`MAX_HEIGHT`, `AVG_HEIGHT`, `NUM_STORY`, and WGS84 polygon ring).
   - Convert WGS84 `(lon, lat)` to Station 9 Godot world meters (`+X` east, `+Y` up, `+Z` south) using the exact repo projection constants in `scripts/build_v15_fred_meyer_hero.py`.
2. **Exact USGS 3DEP DEM Terrain Draping (`godot_sim/data/sim_runtime.json`):**
   - Sample ground elevation at every footprint vertex, doorway, and sidewalk point using exact bilinear `dem(x, z)` matching `WorldData._sample_dem()`.
   - Extend foundation concrete plinth/skirts `0.90–1.35 m` below `min(dem)` so sloped Portland blocks never show floating gaps under walls.
   - Author 1:1 in Godot world coordinates so the GLB mounts cleanly at `Vector3.ZERO` in both Godot Desktop and Three.js Web/iPad.
3. **Unobstructed Multi-Angle Reference Imagery (`data/street_level_refs/` + `data/street_view/` + Web Verification):**
   - Inspect every reference image directly with multimodal vision (`read_file`) BEFORE modeling.
   - Reject foliage-blocked or indoor photosphere frames (`haw_02`, `haw_10`, `haw_11`) and cross-check adjacent corner angles (e.g., `haw_15_39th_sw_corner.jpg`, `haw_17_39th_se_corner.jpg`, aerial orthophotos) to verify exact story count, roof type, cornice, window rhythm, brick/stucco palette, awnings, and canopies.
   - **Rule of Evidence:** When an unobstructed photo contradicts a verbal assumption, follow the photo and explicitly note any unseen rear/side faces modeled from architectural context.
4. **100% Real Portland Business Registry (`godot_sim/data/portland_v15_businesses.json` + OSM + Web):**
   - Zero invented names, zero permanently closed businesses (verify current tenant via OSM + web search).

---

## 2. Geometry & Material Architecture (Zero Flat Boxes)

Every building script is a self-contained Blender 5.3 + pure-NumPy generator (`scripts/build_v16_hero_<slug>.py`) outputting `godot_sim/assets_v4/v16_hero_<slug>.glb`:

- **Triangle Budget:** `10,000–20,000` triangles per hero building/block (`5,000–9,000` for smaller residential/corner lots at scale), keeping total draw calls to `4–9` shared PBR materials.
- **True 3D Architectural Relief (Never Painted Flat Quads):**
  - **Recessed Window & Door Apertures:** Carve real wall openings or push window glass cleanly proud/recessed relative to the wall plane (never leave a solid outer wall quad covering recessed frames — verify in Cycles!). Model 3D mullions, transoms, sills, lintels, soldier-course brick arches, pilasters, and stone keystones.
  - **3D Roofs & Cornices:** Scalloped multi-course 3D Spanish barrel clay tiles, standing-seam metal ribs, stepped brick parapets with metal coping, bracketed eaves, rain gutters, downspouts, rooftop HVAC units, exhaust stacks, and skylights.
  - **Authentic Signage & Awnings:** 3D sloped canvas/metal awnings with scalloped valances, backlit blade signs, marquee lightboxes with individually spaced 3D chase bulbs, recessed letterboxes, and gooseneck lamps.
  - **Visible Lit 3D Interiors:** Behind clear (`alpha ~0.22–0.36`, `roughness ~0.04–0.08`, `CULL_DISABLED`) storefront glazing, place actual 3D interior rooms (diner booths, liquor wall shelves, bookshelves, teller counters, lobby chandeliers, warm ceiling fixtures) with dedicated emissive maps that glow at dusk/night.
  - **Sidewalk & Entry Furniture:** Integrated ADA yellow tactile domes, curb ramps, bollards, bike staple racks, newspaper boxes, planters, and entrance stoops aligned to real DEM.
- **Procedural 2048×2048 PBR Texture Packing (Blender 5.3 Safe):**
  - Generate crisp 2048×2048 **Albedo**, Sobel-derived **Tangent-Space Normal**, **ORM** (Occlusion → `glTF Material Output`, Roughness, Metallic), and **Emission** PNGs using NumPy + system TrueType fonts (`PIL`/FreeType or pure NumPy rasterizer — note Blender 5.3's bundled Python has NumPy without PIL).
  - Always **save PNG to temp disk → reload → `img.pack()`** before glTF export so packed textures are never blank black.
  - Filter degenerate (`v0==v1 | v1==v2 | v0==v2`) and duplicate faces BEFORE `mesh.from_pydata()` + `normals_split_custom_set()` to prevent Blender 5.3 C++ SIGSEGV.
- **Exact Physics Markers Hierarchy (`<Hero>_Markers`):**
  - Emit empty transforms inside `<Hero>_Markers` so runtime (`PortlandV16HeroLandmarks`) auto-generates exact Jolt colliders:
    - `BOX_*` / `OBOX_*` → Layer 2 wall `BoxShape3D`
    - `FLOOR_*` / `SILL_*` → Layer 1 walkable floor & auto-graded entry ramps
    - `RAMP_*` → Layer 1|2 ramp slabs
    - `BOLLARD_*` / `POLE_*` → Layer 16 cylinder colliders
    - `PROP_*` / `CORRAL_*` → Layer 16 box colliders

---

## 3. Mandatory Double Visual Gate (Zero Slop Guarantee)

No building GLB is ever accepted or committed without passing **BOTH** visual gates inspected pixel-by-pixel via `read_file`:

1. **Gate 1 — 4-Angle Offline Cycles Inspection Sheet (`--render /tmp/<slug>_sheet`):**
   - Run Blender sequentially (1 process at a time on 16 GB Apple M2) to export the GLB, run automated `verify_glb()` (bounds, `min_y`, triangle budget, zero black textures, marker presence), re-import the exported GLB (proving what ships is what renders), and render a 2×2 studio Cycles sheet covering front, corner, side/rear, and dusk/night emissive close-up.
   - Inspect `sheet.png` directly via `read_file`. Reject and immediately fix any wall covering windows, Z-fighting, floating trim, flipped normals, misspelled signage, or bad proportions before proceeding.
2. **Gate 2 — Live Metal 4.0 In-World Capture + Three.js Web/iPad Parity:**
   - Register the building in `HERO_SPECS` inside `godot_sim/scripts/portland_v16_hero_landmarks.gd` (clips old generic shells/roofs/AI facades, hides old procedural plaques, swaps old `CollisionStreamer` colliders for exact `*_Markers`).
   - Run `scripts/sync_web_and_desktop.py`, which **auto-discovers** every `v16_hero_*.glb`, Draco+WebP compresses it at full desktop quality into `docs/play/assets/`, writes its `hero_rects` shell-clipping rectangle into `sim_runtime_web.json`, and updates `Station 9 Simulator.app` simultaneously.
   - Inspect live Metal 4.0 screenshots (`--capture-test --v16-p3`) AND live Three.js browser screenshots via `read_file`.

---

## 4. Scaling to Every Building in FMA 09

To expand from the initial 10 hero landmarks to full FMA-wide digital twin coverage:
1. Partition FMA 09 into non-overlapping blocks by corridor (SE Hawthorne 30th–50th, SE Cesar Chavez Stark–Powell, SE Belmont 30th–45th, SE Division 30th–45th, then residential quadrants).
2. Run parallel agent waves (`1` exclusive `scripts/build_v16_hero_<block>.py` per worker, zero shared file edits) where each worker reads the block's `buildings.geojson` footprints, unobstructed Street View photos, and `portland_v15_businesses.json`.
3. Run sequential Blender build + 4-angle Cycles visual gate on each block GLB.
4. Add each verified block's entry to `HERO_SPECS` in `portland_v16_hero_landmarks.gd` (and exclude its `BLDG_ID`s from `v10_facade_atlas_packer.py`), then run `scripts/sync_web_and_desktop.py` so Desktop, iPad, and Web all receive the exact same full-quality 3D digital twin in lockstep.
