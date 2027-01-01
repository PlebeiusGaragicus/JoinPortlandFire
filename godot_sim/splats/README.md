# Gaussian splat slots

Scan a real room with an iPhone, drop the file in this folder, and it renders in the simulator at its real position. Splats are picture only: you still walk on and bump into the existing solid floors and walls.

## Step 1: Record (about 2 minutes per area)

- Shoot 4K at 30 fps on the 1x lens. Press and hold to **lock exposure and focus** before you start.
- Walk slowly, sideways around the room rather than spinning on the spot. Do one loop at chest height and one higher or lower, and finish where you started.
- Turn all the lights on. Keep people and vehicles still, and avoid pointing straight at windows.
- Check the frame for faces, patient information, door codes and whiteboards. They will be readable in the scan.
- Write down one real measurement, such as the Bay 1 door width. You need it in step 3 if you train from video.

## Step 2: Make the splat file (pick one)

**A. From a phone app (easiest).** Scan in the app instead of recording video.
- Scaniverse: export the splat as **PLY**, not SPZ.
- Polycam: choose **Splat PLY**, not plain PLY, which is only a point cloud. Splat export needs a paid plan.

**B. Train offline on the M1 Ultra.** Brush and OpenSplat both need camera positions, so COLMAP runs on the video frames first.

```bash
brew install ffmpeg colmap
mkdir -p ~/splat/bay1/raw && cd ~/splat/bay1
ffmpeg -i ~/Movies/bay1.mov -vf "fps=2,scale=1920:-2" -q:v 2 raw/%04d.jpg     # about 240 frames
colmap automatic_reconstructor --workspace_path . --image_path raw --data_type video --single_camera 1 --dense 0
colmap image_undistorter --image_path raw --input_path sparse/0 --output_path train
mkdir train/sparse/0 && mv train/sparse/*.bin train/sparse/0/
```

Then train on the `train` folder with either tool:
- **Brush:** download the Apple Silicon build from [its releases page](https://github.com/ArthurBrussee/brush/releases), then run `./brush_app ~/splat/bay1/train --max-splats 500000 --with-viewer`. It exports a `.ply` as it trains.
- **OpenSplat:** build it with Metal using [its macOS steps](https://github.com/pierotofy/OpenSplat#macos), then run `./opensplat ~/splat/bay1/train -n 15000 -o bay1.ply`. It also writes `.splat`.

Optional: [SuperSplat](https://playcanvas.com/supersplat/editor) (free, in the browser) removes floating blobs and straightens the scan. Export it as an **uncompressed** PLY.

## Step 3: Drop it in and switch it on

1. Copy the file here, for example `godot_sim/splats/station9_bay1.ply`.
2. In `splat_manifest.json`, make `"file"` match and set `"enabled": true`.
3. Launch the simulator. The console prints the splat count and the scan's size in metres.

| Slot | `pos_godot` | Real-world spot |
|---|---|---|
| `Station9_Bay1_Scan` | -17.47, 48.76, -4.55 | Bay 1 door line, centre of the opening, on the floor |
| `Station9_Exterior_Scan` | -17.80, 48.68, -7.42 | Apron, foot of the brick pier between Bay 1 and Bay 2 |
| `Belmont1912_Museum_Scan` | -444.02, 47.91, -637.44 | Belmont St side, centre of the open carriage door, on the floor |

`pos_godot` is where the scan's own origin lands. **Start the scan at that spot** and it will be close on the first try. For a dayroom or bunkroom, copy a slot and change the name, file and position.

### Lining it up

Axes: **+X east, +Y up, +Z south**. Station 9 faces west (-X). Set these in order:

1. **Upright:** if the scan is upside down, use `"rot_deg": [180, 0, 0]` (usual for Brush and OpenSplat). If it lies on its side, use `[-90, 0, 0]` or `[90, 0, 0]`.
2. **Size:** `scale` = real measurement / the same distance in the scan. LiDAR app scans are normally 1.0. Scans trained from video have no real scale, so this is required.
3. **Heading:** change the middle `rot_deg` number. Positive turns counter-clockwise seen from above.
4. **Position:** adjust `pos_godot`.

To do this live, run from the Godot editor, open the **Remote** scene tree, select the slot under `GaussianSplatLoader` and edit its Transform. Copy the final numbers into the manifest, because live edits are not saved.

## Settings

| Key | Meaning |
|---|---|
| `max_splats` | Larger scans are thinned evenly to this. Try 300000 to 500000 on the M1 Ultra; lower it if the frame rate drops. |
| `cull_dist_m` | Hidden beyond this distance from the scan. |
| `brightness` (optional, 1.0) | Scans keep the light they were recorded in and do not darken at night. |
| `depth_bias_m` (optional, 0.10) | Lets a scanned wall win over the modelled wall at the same spot. Raise it if the model pokes through. |

## If nothing shows up

Look for a `GaussianSplatLoader` warning in the console. It names the cause: missing file, point cloud instead of a splat, compressed or ASCII `.ply`. `.spz` is not supported. If it loaded but you cannot see it, check the printed size (usually `scale`) and that you are within `cull_dist_m`.

Scans are large, and GitHub rejects files over 100 MB, so keep them out of git.
