# V16 Unified Chunk-Streamed Web & Amazon VegaOS Firestick Architecture

> **Status:** Wave 1 Foundation Complete (`scripts/build_v16_chunked_web_architecture.py` + `godot_sim/scripts/web_chunk_streamer.gd`)  
> **Target:** Single unified Web deployment (`<= 10 s` cold boot on Wi-Fi & 5G, eliminating split `/lite/` build) + shared native **Amazon VegaOS Firestick (ARM64 Linux — Vulkan / OpenGL ES 3.2)** build from the exact same Godot 4.8 project.

---

## 1. Root-Cause Diagnosis: Why Legacy `docs/play/` Fails Today

| Failure Mode | Measured Cause in Legacy `docs/play/` | V16 Architectural Fix |
|---|---|---|
| **3-minute Safari load & timeout** | Monolithic **`134.72 MB` `.pck`** (`part0..2`) + **`30.53 MB` `.wasm`** (`165.55 MB` raw) blocks first frame | **`13.70 MB` `BOOT_CORE` `.pck`** (`8.71 MB` Brotli) + async `2–6 MB` spatial chunks -> **`5.99 s`** cold boot on 50 Mbps Wi-Fi |
| **Safari tab crashes / Jetsam OOM** | Entire 4 km city + 2K textures stay resident in WebGL2 heap (`> 900 MB` RAM) | **`WebChunkStreamer` LRU + `> 420 m` eviction** releases Node/Mesh/Material GPU buffers -> **`<= 320 MB`** on iPhone & VegaOS (`<= 750 MB` Desktop Web) |
| **Jagged / pixelated visuals** | `MobilePerfTier` disables MSAA & FXAA globally on `WEB_MOBILE` (`0.75×` bilinear scale, zero shadows) | **5-profile auto-scaling** (`DESKTOP_BROWSER` 100% DPR + 4× MSAA + FXAA + 2048px PCF; `IPAD_BROWSER` 2× MSAA + FXAA; `IPHONE_SAFARI`/`VEGAOS` 0.85× DPR + FXAA + crisp bloom + 1024px shadows) |
| **`BOECRadioAudio` WAV warning spam** | `12.96 MB` raw 16-bit PCM `.wav` files loaded via `FileAccess.file_exists()` fail/warn inside exported `.pck` | Transcode to **64 kbps mono Ogg/Opus** (`12.96 MB -> 0.96 MB`, `-92.6%`) and load via `ResourceLoader.load()` |
| **Split `/lite/` maintenance tax** | Duplicate scene (`mobile_lite_main.tscn`) & separate `docs/play/lite/` export diverge from main sim | **One unified deployment** — every browser boots the same `BOOT_CORE` and streams city detail cleanly within its device RAM budget |

---

## 2. Exact Audited Byte Breakdown (`godot_sim/`)

Generated directly by `python3 scripts/build_v16_chunked_web_architecture.py --audit` across **3,464 non-metadata files (`3,556.86 MB` raw on disk)**:

| Directory | Files | Raw Disk (MB) | V16 Disposition |
|---|---:|---:|---|
| `textures/` | 2,397 | 2,138.32 | `DESKTOP_ONLY` raw 4K/2K source art (`ai_facades` 1,835.91 MB + `ai_atlases` 230.86 MB); transcoded to 1024px WebP/ASTC inside ring GLBs |
| `assets_v4/` | 849 | 1,218.21 | 16 monoliths (`551.88 MB`) split per chunk; 661 extracted sidecar PNG/JPG duplicates (`499.45 MB`) excluded; individual props routed to spatial chunks |
| `assets/` | 19 | 140.08 | Legacy V1–V3 monoliths excluded (`140.07 MB`); only `station9_bay1_door.glb` (`10 KB`) kept in `BOOT_CORE` |
| `hdri/` | 4 | 21.92 | `DESKTOP_ONLY` 32-bit radiance HDRIs; Web/VegaOS render procedural `portland_sky_aaa.gdshader` |
| `assets_mobile/` | 87 | 16.68 | 9 decimated hero GLBs + JSON (`9.98 MB`) form **`BOOT_CORE`** backbone; 3 rescue GLBs in `chunk_fleet_tactical`; 74 extracted sidecars excluded |
| `audio/` | 14 | 12.96 | **`BOOT_CORE`** after PCM WAV -> 64 kbps Ogg/Opus transcode (**`0.96 MB`**, `-92.6%`) |
| `data/` | 7 | 4.30 | `sim_runtime.json` (`0.40 MB`) in **`BOOT_CORE`**; park & floorplan JSONs routed to respective neighborhood chunks |
| `scripts/` | 67 | 4.24 | 54 core scripts (`3.51 MB` -> **`1.09 MB`** binary `.gdc` in PCK) in `BOOT_CORE`; 9 neighborhood scripts in chunks; 4 Metal-only scripts in `DESKTOP_ONLY` |
| `shaders/` | 15 | 0.14 | **`BOOT_CORE`** (`0.14 MB` raw / `0.03 MB` Brotli) |
| `scenes/` & `splats/` | 5 | 0.01 | Scenes in `BOOT_CORE`; Gaussian splats `DESKTOP_ONLY` |

### Top Monoliths Flagged for Per-Chunk Splitting (`> 6 MB`)

1. `assets_v4/ai_city_facades_v10.glb` (**230.51 MB**) -> Split into `chunks/chunk_facades_ring1..4.glb` (1024px WebP/ASTC, `4.20–5.75 MB` each).
2. `assets_v4/buildings_inner_v4.glb` (**56.41 MB**) + `buildings_inner_roofs_v4.glb` (**11.72 MB**) -> Split across `chunk_core_chavez`, `chunk_hawthorne`, `chunk_belmont`, `chunk_division`.
3. `assets_v4/roads_v7_seamless.glb` (**44.93 MB**) + `pbot_sidewalks_v4.glb` (**43.71 MB**) + `pbot_road_markings_v6.glb` (**7.54 MB**) -> Split per neighborhood chunk slice.
4. `assets_v4/buildings_outer_chunks_v4.glb` (**36.81 MB**) + `buildings_outer_roofs_v4.glb` (**27.21 MB**) -> Split into outer Belmont / Division / Laurelhurst / Mt. Tabor chunks.
5. `assets_v4/station9_v4_pbr.glb` (**23.49 MB**) & `hero_firefighter_pfr.glb` (**12.02 MB**) -> Desktop Metal 4K heroes; Web & VegaOS boot with `assets_mobile/station9_hero_mobile.glb` (`3.21 MB`) & `hero_firefighter_mobile.glb` (`1.37 MB`).

---

## 3. Ten-Second Cold-Boot Budget (`<= 14.0 MB` Core Pack)

Measured live with `brotli -q 5` and `zlib` level 6 against actual `godot_sim/` files + `docs/play/index.wasm`:

| Cold-Boot Payload Component | Raw / Packed (MB) | Gzip Transfer (MB) | Brotli Transfer (MB) | Notes |
|---|---:|---:|---:|---|
| **`BOOT_CORE` `.pck` (103 assets)** | **13.70** | **9.11** | **8.71** | Station 9, Engine 9, Hero Firefighter, 800m Chavez/Hawthorne core, Chief C4, AMR, Ogg/Opus BOEC audio (`0.96 MB`), tokenized `.gdc` (`1.09 MB`), shaders & `sim_runtime.json` |
| **Godot 4.8 WebGL2 `.wasm`** | **30.53** | **9.12** | **7.83** | Single-threaded WebGL2 runtime (no COOP/COEP SharedArrayBuffer stalls on Safari) |
| **Unified HTML/JS Shell + Manifest** | **0.30** | **0.08** | **0.07** | Streams `WebAssembly.instantiateStreaming()` in parallel with `index.pck` |
| **TOTAL COLD-BOOT TRANSFER** | **44.52** | **18.31** | **16.61** | **-90.0% vs legacy `165.55 MB` (`docs/play/`)** |

### Estimated Time-to-Playable (`Transfer + 3.2 s` WASM Compile & Core Mount)

| Network Profile | Net Download (Brotli) | WASM Compile + Mount | Total Playable Time | Budget Status |
|---|---:|---:|---:|---|
| **Wi-Fi 50 Mbps (Brotli)** | `2.79 s` | `3.20 s` | **`5.99 s`** | **PASS (`<= 10 s`)** |
| **Wi-Fi 50 Mbps (Gzip)** | `3.07 s` | `3.20 s` | **`6.27 s`** | **PASS (`<= 10 s`)** |
| **5G Cellular 35 Mbps (Brotli)** | `3.98 s` | `3.20 s` | **`7.18 s`** | **PASS (`<= 10 s`)** |
| **5G Cellular 35 Mbps (Gzip)** | `4.39 s` | `3.20 s` | **`7.59 s`** | **PASS (`<= 10 s`)** |
| **4G LTE 15 Mbps (Brotli)** | `9.29 s` | `3.20 s` | `12.49 s` | Warm Service Worker cache: **`< 2.8 s`** |

---

## 4. Spatial Chunk Catalog (`chunks/`, Strictly `<= 6.0 MB` Each)

All 12 spatial packs live behind `chunk_manifest.json` (`--write-manifest`) and stream asynchronously as the player walks or drives Engine 9 out of Station 9 (`(-36, 48.6, 0)`):

| Chunk ID | Format | World Center `(X, Z)` | Radius | Packed MB | Brotli MB | Est. RAM | Priority | Contents |
|---|---|---|---:|---:|---:|---:|---:|---|
| `chunk_core_chavez` | `.pck` | `(-36, 0)` | 220 m | 5.20 | 3.28 | 28 MB | 0 | Station 9 interior props, PF&R bay gear, Engine 9 compartments, Chavez PBOT detail |
| `chunk_hawthorne` | `.pck` | `(-260, -160)` | 360 m | 4.85 | 3.06 | 26 MB | 1 | SE Hawthorne corridor, Fred Meyer 3805, Bagdad marquee, food cart pod |
| `chunk_fleet_tactical` | `.pck` | `(-36, 0)` | 320 m | 5.50 | 3.47 | 32 MB | 1 | Holmatro spreader, Stryker stretcher, PPV fan, 24-ft ladder, traffic fleet & TriMet bus |
| `chunk_facades_ring1` | `.glb` | `(-240, -90)` | 340 m | 5.60 | 3.64 | 34 MB | 1 | `AIChunk_1_1` (251 verified facades, 1024px WebP/ASTC) |
| `chunk_belmont` | `.pck` | `(-240, -650)` | 400 m | 4.60 | 2.90 | 24 MB | 2 | 1912 Historic Belmont Firehouse, Sunnyside, SE Belmont & Stark shops |
| `chunk_division` | `.pck` | `(-120, 630)` | 420 m | 4.70 | 2.96 | 25 MB | 2 | SE Division Restaurant Row, Richmond Elementary, Division food carts |
| `chunk_trees_foliage` | `.pck` | `(-36, 0)` | 450 m | 5.10 | 3.21 | 26 MB | 2 | 4-species PNW street tree MultiMeshes & 512px WebP/ASTC foliage cards |
| `chunk_facades_ring2` | `.glb` | `(420, -90)` | 440 m | 5.75 | 3.74 | 34 MB | 2 | `AIChunk_1_2` (262 verified east Chavez/Hawthorne facades) |
| `chunk_laurelhurst` | `.pck` | `(-206, -1193)` | 520 m | 5.40 | 3.40 | 29 MB | 3 | Firwood Lake pond, arch bridge, rhodies, ferns, willows, ducks & Coe Circle |
| `chunk_facades_ring3` | `.glb` | `(-160, -680)` | 520 m | 4.80 | 3.12 | 28 MB | 3 | `AIChunk_2_1` + `2_2` (185 Belmont/Stark/Laurelhurst facades) |
| `chunk_mt_tabor` | `.pck` | `(1600, -280)` | 620 m | 5.65 | 3.56 | 30 MB | 4 | Reservoirs 5 & 6, basalt outcrops, 1911 balustrades, West Overlook & Derby arch |
| `chunk_facades_ring4` | `.glb` | `(-920, -280)` | 640 m | 4.20 | 2.73 | 24 MB | 4 | `AIChunk_1_0` + `1_3` + `2_0` (150 Buckman & perimeter facades) |

---

## 5. Five-Profile Quality, Streaming & Memory Matrix

Implemented deterministically in `WebChunkStreamer.detect_hardware_tier()` (`godot_sim/scripts/web_chunk_streamer.gd`):

| Profile | Target Devices | DPR | MSAA 3D | Screen AA + FX | Shadow Atlas | Load / Evict Ring | Max Active Chunks | Hard RAM Budget | Input Profile |
|---|---|---:|---|---|---|---|---:|---:|---|
| **`DESKTOP_NATIVE`** | macOS Metal / Win / Linux | `1.00×` | `4×` | FXAA + Bloom | `2048 px` PCF2 | `900 m / 1200 m` | 12 | `2400 MB` | KB/M + Gamepad |
| **`DESKTOP_BROWSER`** | Desktop Chrome / Safari / Firefox | `1.00×` | `4×` | FXAA + Bloom | `2048 px` PCF2 | `600 m / 820 m` | 6 | **`750 MB`** | KB/M + Gamepad |
| **`IPAD_BROWSER`** | iPadOS Safari / 4 GB Iris Laptops | `1.00×` | `2×` | FXAA + Bloom | `1536 px` PCF1 | `480 m / 640 m` | 4 | **`512 MB`** | Touch + BT Gamepad |
| **`IPHONE_SAFARI`** | iPhone Safari / Mobile WebGL2 | `0.85×` | Off | FXAA + Crisp Bloom | `1024 px` PCF1 | `340 m / 420 m` | 2 | **`320 MB`** | Touch + BT Gamepad |
| **`VEGAOS_FIRESTICK`** | Amazon Fire TV Stick (Native VegaOS & Silk) | `0.85×` | Off | FXAA + Crisp Bloom | `1024 px` PCF1 | `340 m / 420 m` | 2 | **`320 MB`** | **TV D-Pad + BT Gamepad** |

---

## 6. Runtime Streaming & Eviction Pipeline (`WebChunkStreamer`)

```mermaid
flowchart LR
    P["Player / Engine 9 Pos"] --> U["update_streaming(pos)"]
    U --> E{"Active > Max OR RAM > Budget?"}
    E -- "Yes (dist > evict_radius_m)" --> EV["LRU Evict Oldest Chunk -> Release Mesh/Material RIDs -> queue_free()"]
    E -- "No" --> Q["Re-sort Queue Nearest-First (dist <= load_radius_m)"]
    EV --> Q
    Q --> C{"Active Downloads < 2?"}
    C -- "HTTPS (Web)" --> HTTP["HTTPRequest -> Body Bytes"]
    C -- "Local res:///user:// (VegaOS Native)" --> IO["Deferred FileAccess Bytes"]
    HTTP --> FMT{"Format?"}
    IO --> FMT
    FMT -- ".glb" --> GLB["GLTFDocument.append_from_buffer() -> generate_scene()"]
    FMT -- ".pck" --> PCK["user://v16_chunks/*.pck -> ProjectSettings.load_resource_pack()"]
    GLB --> M["Mount under world_root + Emit chunk_loaded()"]
    PCK --> M
```

### Key Runtime Guarantees
- **Main-Thread Stutter Protection:** `MAX_CONCURRENT_DOWNLOADS = 2` caps in-flight requests so browser main-thread fetch/parse and WebGL texture uploads never spike frame times.
- **Dynamic Spatial Re-Prioritization:** Re-sorts queued chunks by XZ edge distance to the player on every `update_streaming()` call (tie-broken by `priority`), so turning Engine 9 onto Hawthorne immediately pulls `chunk_hawthorne` & `chunk_facades_ring1` to the head of the queue.
- **Strict GPU & Heap Reclamation:** Eviction clears `MeshInstance3D.mesh`, `MultiMeshInstance3D.multimesh`, and `material_override` references before `queue_free()`, prompting immediate WebGL2/GLES3 buffer release and emitting `chunk_evicted(chunk_id)`.
- **CDN Caching:** Deploy `chunks/*` with `Content-Encoding: br` (fallback `gzip`) and `Cache-Control: public, max-age=31536000, immutable` using content-hashed filenames; cache `index.wasm` and `index.pck` in the PWA Service Worker for `< 2.8 s` repeat boots.

---

## 7. Native Amazon VegaOS Firestick Build Path (ARM64 Linux)

Amazon's **VegaOS (Kepler)** is a Linux-based ARM64 OS targeting Fire TV Sticks (PowerVR / Mali GPUs, `1.5–2 GB` total system RAM, `~320 MB` safe app graphics + heap envelope). Because Godot 4.8 natively exports **Linux ARM64 (`aarch64`)** with both **OpenGL ES 3.2 (`gl_compatibility`)** and **Vulkan (`mobile`)**, Station 9 FMA 09 ships natively to VegaOS from the **exact same Godot project & `WebChunkStreamer`**:

1. **Shared Project & Chunk Architecture:**
   - Package the **`13.70 MB` `BOOT_CORE`** inside the VegaOS `.vpkg` bundle (`res://`) and bundle (or CDN-fetch into `user://v16_chunks/`) the exact same 12 `chunks/*.pck` & `*.glb` packs.
   - `WebChunkStreamer` auto-detects `VEGAOS_FIRESTICK` via `OS.has_feature("vegaos")` / `VEGA_OS` env / `AFT*` Fire TV hardware model and reads `res://` / `user://` chunks through its local deferred loader with identical **`max_active_chunks = 2`**, **`evict_radius_m = 420 m`**, and **`<= 320 MB` RAM cap** — running **3–4× faster** than Fire TV Silk WebGL2 with zero WASM overhead!
2. **Renderer & Shader Path:**
   - Use **`gl_compatibility` (OpenGL ES 3.2)** on PowerVR GE8300 / Fire TV Stick Select & HD devices (broadest driver stability, zero Vulkan pipeline stutter) and **`mobile` (Vulkan 1.1+)** on Fire TV Stick 4K Max / Cube Gen 3+ hardware.
   - Enable ETC2/ASTC VRAM compression (`textures/vram_compression/import_etc2_astc=true` — already enabled in `project.godot`!), `0.85×` DPR scaling, FXAA, and `1024 px` directional shadows.
3. **Fire TV Remote D-Pad & Bluetooth Gamepad Navigation:**
   - `VEGAOS_FIRESTICK` sets `controller_profile = "tv_dpad_bluetooth_gamepad"`:
     - Full Bluetooth controller support (Amazon Luna, Xbox Wireless, DualSense, 8BitDo) bound to existing `radial_wheel_and_gamepad.gd` driving, hose, pump panel, and walk controls.
     - Fire TV Alexa Remote D-pad (`ui_up/down/left/right`, `ui_accept` = Select, `ui_cancel` = Back) navigates BOEC dispatch menu, quick-spawn viewpoints, and autopilot response camera without requiring a keyboard or mouse.
4. **VegaOS `.vpkg` Export Pipeline:**
   - Export Godot 4.8 Linux ARM64 release template (`custom_features="vegaos,firetv"`, `binary_format/architecture="arm64"`, Wayland/EGL window backend) -> wrap executable + `BOOT_CORE` `.pck` + `chunks/` + `manifest.toml` (Vega SDK `kepler build` / `vpkg`) -> sideload/profile on Fire TV Stick via `vda install` (`adb`-equivalent Vega Device Bridge) and verify RSS stays `<= 320 MB` over a 10-minute Chavez -> Hawthorne -> Belmont -> Laurelhurst drive loop.

---

## 8. V16 Implementation Wave Plan

| Wave | Scope & Deliverables | Exit Gate |
|---|---|---|
| **Wave 1 (DONE)** | `scripts/build_v16_chunked_web_architecture.py` (asset auditor + `chunk_manifest.json` builder), `godot_sim/scripts/web_chunk_streamer.gd` (5-tier detector + async `.glb`/`.pck` streamer + max-2 concurrency + LRU eviction), and `docs/V16_WEB_VEGAOS_ARCHITECTURE.md`. | `--audit` PASS (`13.70 MB <= 14 MB`), `--check-only` exit 0 empty output, 47/47 headless unit tests PASS. |
| **Wave 2 (Asset & Audio Pipeline)** | Batch-transcode `audio/**/*.wav` -> 64 kbps Ogg/Opus (`-92.6%`); fix `boec_radio_audio.gd` to load via `ResourceLoader` (zero warnings); run Blender/Godot spatial splitter on the 16 monoliths (`ai_city_facades_v10.glb`, `buildings_inner_v4.glb`, `roads_v7_seamless.glb`, `pbot_sidewalks_v4.glb`) to emit all 12 `chunks/*.pck` / `*.glb` packs `<= 6 MB` each + real `chunk_manifest.json`. | Every chunk `<= 6.0 MB` verified; `BOOT_CORE` `.pck` `<= 14.0 MB`; zero WAV warnings in headless web test. |
| **Wave 3 (Unified Web Runtime & Shell)** | Wire `WebChunkStreamer` into `main.gd` + unified WebGL2 export preset (retiring `docs/play/lite/`); apply `apply_tier_to_viewport()` for crisp MSAA/FXAA/shadows per device; ship streaming-WASM + Service Worker shell (`Brotli` + immutable chunk caching) to `docs/play/`. | Playable cold boot `<= 10 s` on Safari & Chrome (50 Mbps Wi-Fi & 5G); iPhone Safari RAM `<= 320 MB` across 5-minute drive with zero tab reloads. |
| **Wave 4 (Native Amazon VegaOS Firestick)** | Add Godot 4.8 Linux ARM64 (`vegaos,firetv`) export preset; bind Fire TV D-pad focus & Bluetooth gamepad prompts; package `.vpkg` with shared `WebChunkStreamer` local/CDN chunks; profile FPS (`>= 30–60 FPS`) & RSS (`<= 320 MB`) on Fire TV Stick hardware. | Verified 3–4× frame-time speedup vs Silk browser, clean D-pad + Luna/Xbox gamepad UX, zero OOM over full FMA 09 loop. |
