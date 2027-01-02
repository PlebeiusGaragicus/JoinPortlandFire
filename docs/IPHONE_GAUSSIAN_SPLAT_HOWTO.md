# iPhone Gaussian Splat How-To — Field Guide for Fire Station 9

Shoot a single video walking around Engine 9, the apparatus floor, the kitchen, or the dorms, and the simulator will render that exact room over the solid Jolt collision world. This guide is written for the firefighter holding the phone — plain English, no academic jargon.

The whole pipeline is two commands after you AirDrop the video:

```bash
python3 scripts/m1_video_to_gaussian_splat.py --video ~/Desktop/bay2_engine9.mov --slot Station9_Bay1_Scan
open godot_sim/project.godot          # hit Play, the scan appears at its real spot
```

Everything else below is the *how* and the *why*.

---

## 1. Straight iPhone Video vs. a Scanning App

**Record straight video with the stock Camera app.** On the M1 Ultra Cyberstudio we train a full-fidelity splat offline — more detail, no paywalls, no cloud upload, no re-encoding behind your back.

| Option | Use it when | Notes |
|---|---|---|
| **Stock Camera app, 4K 60 fps** (recommended) | Everything — bays, apparatus, rooms, exterior | Highest raw quality. One `.mov` per area. Trains on the M1 Ultra in 5–15 min. |
| **Scaniverse** (free, LiDAR + on-device splat) | Quick phone-only preview, tight single rooms, single props | Tap *Splat → Detail*. Export **PLY** (not SPZ). Good enough for a living-quarters preview the same evening. |
| **Polycam** (paid) | Not needed — same result as stock video | Splat PLY export requires Pro. Plain PLY is a point cloud and will *not* load. |
| **Luma / Kiri / RealityScan** | Cloud fallback if the M1 Ultra is busy | Slower, lossy upload, watermark tiers. |

**Why stock video wins for our setup:** the M1 Ultra runs `brush`/`opensplat`/`ns-train splatfacto` with 1–2 million splats during training, then we thin and prune to fit the 120 000-splat slot budget Station 9 uses. No app pipes that much data back out.

> TL;DR — **walk with the Camera app open, hit record, walk the pattern, hit stop, AirDrop the `.mov`.**

---

## 2. iPhone Camera Settings Checklist

Do this once in *Settings → Camera*, then leave it:

- **Record Video:** 4K at 60 fps (drop to 4K 30 fps only in low-light bunkroom/dorm).
- **Video Formats:** *High Efficiency* (HEVC `.mov` — smaller, sharp).
- **HDR Video:** **OFF**. HDR tone-shifts between a bright bay door and a dark compartment will make the splat's color pulse.
- **Lock Camera:** **ON**. Stops the phone silently swapping lenses mid-clip.
- **Auto FPS:** **OFF**. Keeps motion blur consistent.

In the Camera app, right before you hit record:

- **Lens:** stay on **1× Main Wide (24 mm)** for apparatus and rooms. Drop to **0.5× Ultra-Wide** only inside the cab of Engine 9 or in a walk-in closet / bathroom where you can't back up. **Never pinch-zoom** — digital zoom throws away the pixels the splat trainer needs.
- **Action Mode:** **OFF**. It crops, warps, and re-stabilises frames in ways COLMAP hates.
- **Lock AE/AF:** press-and-hold on a mid-tone surface (red apparatus door, concrete floor, grey turnout coat) until the yellow **AE/AF LOCK** badge appears. Now the exposure won't pump when you pass a window.
- **Orientation:** landscape, held level. Avoid Dutch tilt.

**Lighting:**

- **Turn every overhead bay fluorescent / LED on.** All of them. The scan bakes in whatever light you recorded in — shadows are permanent.
- **Close bay doors** (or commit to leaving them fully open and film at noon on an overcast Portland day). What you can't do is start with the door half open and film for 90 seconds — the lighting will change and the reconstruction falls apart.
- **Avoid direct sun cutting diagonally across a rig.** Overcast or bay-lights-only is better than half-sun / half-shadow.

---

## 3. Fire Station 9 Walking Capture Patterns

A Gaussian splat is built from **parallax** — the same surface seen from many angles with a baseline between shots. Standing still and rotating your wrist gives no parallax and the trainer produces a smeared fog.

### 3A. Bay 2 apparatus & Engine 9 close-up (60–90 s per rig)

Walk **three concentric orbits** around the rig at roughly 1.5–2.5 m away.

1. **Waist-height orbit** — phone pointed straight at the body, walking sideways. One full lap, ~35 s.
2. **Low bumper / wheel-well pass** — phone down near your thigh, tilted slightly up at the running boards, lockers, wheels, diamond plate. Half a lap, ~20 s.
3. **High hood / cab-roof pass** — phone up at forehead, tilted slightly down onto the hood, cab roof, light bar, ladder tips. Half a lap, ~20 s.

Finish with a **slow figure-8 into the open compartments and pump panel** — pause 2–3 s in front of each open tray so the gauges and levers get many overlapping looks. Do *not* reach the phone inside — step your whole body sideways instead.

### 3B. Apparatus bay floor and turnout lockers (90–120 s)

Two passes, in order:

1. **Perimeter strafe facing inward** — walk the inside edge of the bay, sideways, phone pointed across the bay at the opposite wall and the rig. This gives the trainer the long baseline it needs to place the floor and ceiling in real scale.
2. **Center 360° pivot outward** — walk to the middle of the open bay floor and slow-pivot, phone pointed *outward* at the walls / lockers / bay doors. Pivot by **walking a 1.5 m circle**, not by standing on one foot. Ten seconds per quarter turn.

For the turnout lockers, add a slow sideways glide along the front of the locker row at arm's length, phone level with the helmet shelf.

### 3C. Living quarters — kitchen, dayroom, dorm, watch office, fire pole (60–120 s each, one clip per room)

One room per clip. Name them like `04_kitchen.mov`, `05_dayroom.mov`, `06_dorm.mov`.

- **Walk the perimeter facing inward** at a slow step/sec pace, one full loop.
- **Cross the middle** in a figure-8, phone panning gently (±20°) left and right — never whip-pan.
- **Every doorway** gets scanned from both sides: stand 1 m outside looking in for 3 s, walk through, stand 1 m inside looking back out for 3 s. That's how the trainer stitches connected rooms.
- **Fire pole:** orbit it three times (low, middle, high) at roughly 1 m — it's thin and chrome, it needs extra looks.

### 3D. Exterior / apron (90–120 s)

One 360° walk around the apparatus bay exterior, staying ~3–5 m off the brick. Include the apron, both bay doors (closed, lit consistently), and one corner of the parking lot for alignment reference. Skip this if it's raining hard — wet chrome and wet glass confuse the trainer.

---

## 4. What to Avoid

- **Crewmates walking through frame.** Moving people become ghost smears. Radio the bay before you start: "90 seconds, hold the floor, please."
- **Ceiling fans running, open bay doors swaying in wind, kitchen TV on.** Anything that moves during the clip ends up as fog. Power the TV off.
- **Fast whip-pans around corners.** Slow walking, overlapping ~70–80 % between consecutive frames.
- **Standing in one spot and rotating only the wrist.** No parallax — the trainer can't solve depth.
- **Pointing straight at a bay window at noon.** The sensor clips to white and the splat behind the highlight becomes a hole.
- **Shiny chrome mirror reflections seen from one angle only.** Chrome *looks* sharp in video but the splat trainer sees a moving surface. Orbit chrome from many angles or expect soft spots on it.
- **Digital zoom or lens switching mid-clip.** Lock the lens.
- **Recording longer than ~3 minutes.** COLMAP pose solving scales with frame count; two shorter clips beat one long one.

---

## 5. The Drop-In Workflow

Everything lives at paths you already know.

```text
~/Desktop/bay2_engine9.mov                           # your AirDrop lands here
/Users/anon/Documents/Station9FMA/data/raw_splat_videos/   # (optional) stash originals (gitignored)
/Users/anon/Documents/Station9FMA/scripts/m1_video_to_gaussian_splat.py   # the script
/Users/anon/Documents/Station9FMA/godot_sim/splats/         # trained .ply lands here
/Users/anon/Documents/Station9FMA/godot_sim/splats/splat_manifest.json   # slot list
```

### Step 1 — AirDrop the `.mov` from iPhone to Mac

Finder → AirDrop → drop the clip on this Mac. It lands in `~/Downloads/` or `~/Desktop/`.

### Step 2 — Run the pipeline

```bash
cd /Users/anon/Documents/Station9FMA
python3 scripts/m1_video_to_gaussian_splat.py \
    --video ~/Desktop/bay2_engine9.mov \
    --slot  Station9_Bay1_Scan \
    --target-frames 200 \
    --backend auto
```

What the script does, in order:

1. Extracts ~600 candidate frames with `ffmpeg`.
2. Scores every frame with a Laplacian-variance sharpness filter and keeps the **sharpest** `--target-frames` (default 200). Blurry / motion-smeared frames are thrown out.
3. Runs `colmap feature_extractor`, `exhaustive_matcher`, `mapper` to solve camera poses.
4. Undistorts the images and runs the chosen Gaussian-splat trainer:
   - `brush` (default on Apple Silicon — Metal)
   - `opensplat` (CPU/Metal fallback)
   - `nerfstudio` / `ns-train splatfacto` (if installed)
   - `auto` picks the first one it finds.
5. Prunes low-opacity floaters, crops to a tight bounding box.
6. Converts from COLMAP's `+Y down, +Z forward` into Godot's `+X east, +Y up, +Z south` (meters), writes an **uncompressed binary-little-endian 3DGS `.ply`** into `godot_sim/splats/<slot_file>.ply`.
7. Prints the exact JSON block to paste into `godot_sim/splats/splat_manifest.json`.

Add `--remote-m1` to train on the M1 Ultra Cyberstudio over Tailscale (`bot@cyberstudio.tailacb9e2.ts.net`) — the frames upload once, training happens there, the `.ply` comes back. The GPU-broker lease file (`~/.config/station9/gpu-broker.lease`) is honored: if the lease is busy the script waits for it.

Add `--dry-run` to print the full command plan without touching anything.

### Step 3 — Enable the slot

Open `godot_sim/splats/splat_manifest.json`, find your slot (e.g. `Station9_Bay1_Scan`), set `"enabled": true`, save.

### Step 4 — Launch the simulator

```bash
open godot_sim/project.godot
```

Hit Play. The splat appears at its manifest position. If it's upside down, on its side, or wrong-scaled, see **Lining it up** in `godot_sim/splats/README.md` — normally it lands within a few cm on the first try because `pos_godot` is the spot you started walking from.

---

## 6. Slot Reference (where `pos_godot` means to start walking)

| Slot | `pos_godot` (Godot m) | Real-world spot to start your walk |
|---|---|---|
| `Station9_Bay1_Scan` | `-17.47, 48.76, -4.55` | Bay 1 door threshold, center of the opening, on the floor |
| `Station9_Exterior_Scan` | `-17.80, 48.68, -7.42` | Apron, foot of the brick pier between Bay 1 and Bay 2 |
| `Belmont1912_Museum_Scan` | `-444.02, 47.91, -637.44` | Belmont St carriage-door center, on the floor |

For a new room (dayroom, dorm, watch office, kitchen), copy a slot, change the `name`, `file`, and `pos_godot`. Grab the `pos_godot` by standing where you'll start the video in-sim and reading the player coords.

---

## 7. If Something Looks Wrong

| Symptom | Likely cause | Fix |
|---|---|---|
| "GaussianSplatLoader: slot '…' is enabled but … does not exist" | `.ply` didn't land in `godot_sim/splats/`, or the `"file"` name doesn't match | Check the filename case and spelling in the manifest |
| "this is a compressed .ply; re-export …" | App exported SOGS / SPZ | Re-run the script, or in Scaniverse choose **PLY**, not SPZ |
| "PLY has no 'f_dc_0' property …" | You got a point cloud, not a splat | Polycam free tier exports point clouds. Upgrade tier, or use stock video + the script |
| Scan is upside down | COLMAP convention | Set `"rot_deg": [180, 0, 0]` in the manifest (the script tries to normalise but some clips still need it) |
| Scan is too big / too small | Trained from video has no real scale | Measure one real distance (e.g. Bay 1 door width ≈ 3.66 m), compare to the same distance in-sim, set `"scale"` = real / scan |
| Fog / smears everywhere | Too fast, too little parallax, or moving people in frame | Re-shoot slower, with figure-8 paths, clear the bay |
| Exposure pulses | HDR Video was ON, or AE/AF wasn't locked | Reshoot with HDR off and AE/AF locked |

---

## 8. One-Line Summary

**Stock Camera, 4K 60 fps, 1× lens, AE/AF locked, HDR and Action Mode off, lights on, walk slow overlapping orbits (waist / low / high) or perimeter-inward + center-outward for rooms, one clip per area, AirDrop the `.mov`, run `python3 scripts/m1_video_to_gaussian_splat.py --video <clip> --slot <slot>`, enable the slot, press Play.**
