# Station 9 iPhone Video -> 3D Gaussian Splatting Capture Guide

Your Godot 4.8 Metal 4.0 simulator already has a built-in GPU **3D Gaussian Splatting slot loader** ([gaussian_splat_loader.gd](file:///Users/anon/Documents/Station9FMA/godot_sim/scripts/gaussian_splat_loader.gd) + `godot_sim/splats/splats_manifest.json`) ready to drop real scans of Station 9's bays, apparatus, kitchen, dorms, and gear rooms directly into the 1:1 world!

---

## Straight iPhone Video vs. Scanning App — Which Should You Use?

**Short answer: Straight iPhone Camera video (`.MOV`) is actually BETTER than a consumer app** — and faster for you while walking around the firehouse!

| Method | Best For | Pros | Cons |
|---|---|---|---|
| **Option A: Straight iPhone Camera Video (Recommended!)** | Apparatus bays, Engine 9 / Bay 2 rig, lockers, kitchen, watch office, dorms | **Highest raw quality**, zero paywalls/watermarks, zero cloud upload limits; we train full-fidelity splats locally on your **M1 Ultra** (`nerfstudio` / `gsplat` / `Brush` / `COLMAP`) and export clean `.ply`/`.splat` files directly into `godot_sim/splats/`. | Takes ~5–15 min per room on the M1 Ultra after you copy the `.MOV` files over. |
| **Option B: Scaniverse (Free, On-Device)** | Quick 2-minute single-object test (e.g., Engine 9 pump panel, Chief C4 tray, turnout locker) | Exports standard `.ply` / `.splat` **100% free** directly from iPhone with zero cloud account; instant preview on your phone. | Slightly lower detail & splat cap than M1 Ultra desktop training. |
| **Option C: Polycam / Luma AI** | Quick cloud previews | Easy UI. | Cloud queues & paid tiers for raw `.ply` export (not needed since you own an M1 Ultra!). |

> **Recommendation:** Record **straight iPhone Camera videos** (one 45–90 second clip per room or apparatus) — and if you want to sanity-check a single object on your phone immediately, **Scaniverse** (free on the App Store, choose **"Splat"** mode) exports `.ply`/`.splat` directly!

---

## Exact iPhone Camera Settings (Before You Hit Record)

1. **Lens:** Use the **1× Main Wide (24 mm)** lens for apparatus & interiors, or **0.5× Ultra-Wide** ONLY for tight rooms (bathrooms, narrow stairwells, inside Engine 9's cab). **Never zoom in/out mid-video!**
2. **Resolution & FPS:** **4K at 30 fps** (best sharpness per frame; zero reason for 60 fps unless walking fast — 30 fps gives cleaner low-light exposure in bays).
3. **Turn OFF HDR Video & Action Mode:**
   - *Settings → Camera → Record Video →* **HDR Video: OFF** (HDR tone-shifts between bright bay doors and dark corners break splat color consistency).
   - **Auto FPS: OFF**, **Lock Camera: ON** (stops iPhone from secretly switching lenses mid-shot!).
4. **Lock Exposure & Focus (Optional but Huge Upgrade):** Press and hold on a mid-tone surface (e.g., red apparatus paint or concrete wall) until **`AE/AF LOCK`** appears so brightness doesn't pump when you pass a bright bay window.
5. **Orientation:** Hold the phone **Landscape (horizontal)** for rooms and apparatus exteriors, and keep it level (minimal Dutch tilt).

---

## How to Walk & Film Each Area of Station 9

Think of Gaussian Splatting like **painting every surface from overlapping viewpoints**:

### 1. Filming an Apparatus (Engine 9, Bay 2 Rig, Chief C4)
- **Clip length:** `60–90 seconds` per vehicle.
- **Path:** Walk **2 slow, steady 360° loops** around the rig at ~1.5–2.5 m distance:
  - **Loop 1 (Chest height):** Aim straight at the body/compartments/wheels, walking slowly (~1 step/sec).
  - **Loop 2 (High/Low wave):** Hold the phone slightly higher angled gently down toward the hood/fenders/steps, then dip slightly lower near wheel wells & bumper.
- **Open compartments / pump panel:** Pause for 3 seconds and do a slow left-to-right arc (`±45°`) across the open pump panel or slide-out tray so gauges & levers reconstruct razor-sharp!
- **Reflections / chrome:** Shiny chrome bumpers and wet glass work best with **consistent diffuse lighting** (bay doors closed with overhead bay lights ON, OR overcast Portland sky outside — avoid harsh direct sunbeams cutting half the truck!).

### 2. Filming a Room (Apparatus Bay, Lockers, Kitchen/Dayroom, Dorms, Watch Office)
- **Clip length:** `60–120 seconds` per room.
- **CRITICAL RULE — Walk + Translate, Don't Just Stand and Spin!**
  - Standing in the center and spinning 360° gives **zero parallax depth** and breaks reconstruction.
  - Instead, **walk slowly around the room perimeter facing INWARD** toward the opposite wall/center, then walk across the middle pointing gently left/right in smooth figure-8s.
- **Doorways & Transitions:** Film **one room per clip** (e.g. `01_bay1_engine9.mov`, `02_bay2_reserve.mov`, `03_lockers_wall.mov`, `04_kitchen_dayroom.mov`, `05_dormitory.mov`). Keep each clip self-contained so it drops cleanly into its own Station 9 splat slot (`<= 250K–450K` splats/slot = locked 60 FPS!).
- **People & Moving Objects:** Make sure nobody walks through the frame and ceiling fans / bay doors stay still during the clip!

### 3. Quick Quality Checklist While Filming
- Move **slowly & smoothly** — motion blur is the #1 enemy of Gaussian splats.
- Keep **70–80% visual overlap** between consecutive seconds (don't whip-pan around corners!).
- Include **floor-to-ceiling reference corners** (e.g., Bay 1 yellow floor stripes, brick doorway jambs) so we can snap the splat into Station 9's exact 1:1 coordinate frame with sub-centimeter accuracy!

---

## What Happens After You Record (Automated on Your M1 Ultra)

1. AirDrop or copy your `.MOV` clips into `/Users/anon/Documents/Station9FMA/data/raw_splat_videos/` (gitignored — stays local, never pushed to GitHub!).
2. Tell me the clip filenames — I will run the automated pipeline on your **M1 Ultra**:
   - Extract crisp non-blurry keyframes (`ffmpeg` + Laplacian blur rejection, ~150–250 frames/clip).
   - Solve exact camera poses (`COLMAP` / `glomap`).
   - Train high-fidelity 3D Gaussian Splats on the M1 Ultra GPU (`Brush` / `gsplat`, pruned to `150K–350K` splats for locked 60 FPS).
   - Export compact `.splat` files into `godot_sim/splats/` and align each slot's exact `(position, rotation, scale)` in `godot_sim/splats/splats_manifest.json` so it snaps seamlessly right into Station 9!
