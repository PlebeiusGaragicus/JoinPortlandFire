# V16 Facade Pipeline Audit (Phase 0A)

Audited 2027-01-01, after `overnight_block_factory.py` was stopped. Scope: `godot_sim/textures/ai_facades/`, `data/overnight_facade_queue.json`, `data/building_overrides/*.json` and `data/buildings.geojson`, the GIS source `v10_facade_atlas_packer.py` reads. (`data/portland_buildings.geojson` does not exist.)

## Summary

1. **The files are intact, but the content often is not.** All 1,032 albedo/normal pairs decode cleanly. Yet 452 of the 1,028 mapped textures (44%) show more storeys than their wall can hold.
2. **The QC score carries no information.** All 1,020 scored textures got exactly 9.0, the value in the example JSON of the QC prompt. `--qc-min 6.5` has never rejected anything.
3. **`NUM_STORY` does not say what a texture shows.** It matches the visible window rows on 409 of 983 buildings (42%), so the packer now reads the rows from the image.
4. **The packer is fixed.** Textures are cropped or repeated at a locked aspect ratio. Remaining stretch is at most 1.30x, and the 3D hero buildings are excluded.
5. **Keep flat AI panels for residential walls only.** 122 mapped buildings are commercial and should move to 3D reconstruction, Hawthorne first.

## 1. Inventory

| Item | Count |
|---|---:|
| Albedo / normal textures | 1,032 / 1,032 |
| Valid pairs (CRC, decode, equal size) | 1,032 |
| Corrupt, empty, duplicate or orphaned | 0 |
| Extra `_depth.png` files | 4 |
| Buildings mapped by the old packer rules | 1,028 (11 hero map + 1,017 queue) |
| QC score 9.0 / missing / below 7.5 | 1,020 / 7 / 0 |
| Textures with no detectable window or door | 39 |

Queue: 15,464 buildings, 1,027 done, 14,433 pending, 4 without usable Street View.

| Ring | Done | Pending | Wall ≤ 4.2 m | Too many storeys | Aspect off > 1.35x | 3+ window rows |
|---|---:|---:|---:|---:|---:|---:|
| 1 Chavez core | 421 | 0 | 91 | 161 | 34 | 107 |
| 2 Hawthorne | 227 | 0 | 72 | 110 | 46 | 76 |
| 3 Belmont | 333 | 0 | 76 | 160 | 47 | 130 |
| 4 Division | 46 | 314 | 12 | 21 | 10 | 17 |
| 5 Inner neighborhoods | 0 | 5,017 | | | | |
| 6 Outer FMA 9 | 0 | 9,102 | | | | |

The Fred Meyer main store is mapped outside the queue; it accounts for the last of the 138 aspect mismatches below.

## 2. Storey and aspect mismatches

| Check | Buildings |
|---|---:|
| Wall ≤ 4.2 m | 251 |
| ... with 2+ window rows | 143 |
| ... with 3+ window rows | 62 |
| ... whose `notes` say two-story or more | 1 (`1S2E06BD-27900-B1`) |
| ... with `NUM_STORY` ≥ 2 | 5 |
| Any wall: texture shows more storeys than fit at 3.25 m each | 452 |
| Texture vs wall aspect ratio off by more than 1.35x | 138 |
| Either problem | 531 (59 have both) |
| `NUM_STORY` ≥ 2 but shell eave under 80% of storeys x 3.25 m | 145 of 543 |

**How rows were counted.** A detector finds openings that differ from the wall colour and counts vertically separate rows. Against hand labels for 347 textures it found 173 of 182 multi-row textures, with 32 false alarms (95% recall, 84% precision). Treat the counts as good estimates. The labels cover low walls and low-eave multi-storey buildings, not a random sample.

**What the fault looks like.** Most textures are not literally pancaked. The factory drew on a canvas shaped like the low wall, and the image model filled it with two or three rows of miniature windows. Median opening height is 0.80 m, and 567 of 989 textures with openings have a median below 0.9 m. Scaling such a texture vertically would distort it; magnifying a crop fixes it.

**Causes of the aspect mismatches**
- The factory clamps the canvas to 2.8:1, so long low walls get stretched.
- It uses the bounding-box width, while the packer uses the actual street-front span.
- It assumes 18 ft where GIS has no height; the packer uses storeys x 3.2 m, or 5 m.

**No lidar height:** 87 mapped buildings. The Powell's block (`1S1E01AD-23900-B5/B6/B7`, `1S1E01AD-24000-B1`) therefore has a 2.8 m eave, far too low for a retail front.

## 3. Commercial vs residential

| Class | Count | Action |
|---|---:|---|
| Commercial | 122 | Rebuild in 3D |
| Uncertain: the VLM says "office", nothing else agrees | 15 | Check the photo |
| Residential | 891 | Keep as flat panels |

Commercial means GIS commercial use, a storefront/awning/sign in the notes, storefront glass, or a shop category. GIS use alone misses most of them: many shops are recorded as "Single Family Residential", including Chase Bank. Keyword evidence can also mislabel the odd house, so check the photo before modelling.

Corridor split: Hawthorne 60, Belmont 45, Division 12, Chavez 4, side street 1. Three more need 3D but fail the test above: Chase and the two Fred Meyer footprints.

Of the 891 residential textures, 437 have neither a storey nor an aspect problem. In 274 of those the openings are also at least 0.9 m tall: that is the verified-good core.

**3D priority**
1. **Heroes:** Bagdad `1S1E01DA-12300-B1`, Powell's `1S1E01AD-23900-B5`, Chase `1S1E01DA-8500-B1`, Game Exchange `1S1E01AC-2800-B1`. Fred Meyer is done.
2. **Hawthorne 3600-3900 blocks:** `1S1E01DA-12200-B1`, `1S1E01AD-23900-B6`, `-B7`, `1S1E01AD-24000-B1`, `1S1E01AD-23500-B1`, `1S1E01AD-23600-B2`, `1S1E01DA-11900-B1`, `1S1E01DA-11800-B1`, `1S1E01DA-8600-B1`, `1S1E01DB-2600-B1`, `-B2`, `1S1E01AC-2500-B1`.
3. **Hawthorne near Station 9:** `1S1E01AD-24200-B1`, `1S1E01AD-24300-B1`, `1S1E01DA-4700-B1`, `1S1E01DA-4800-B1`, `1S1E01DA-100-B1`, `1S1E01AD-25300-B1`, `1S2E06BC-21700-B1`.
4. **Chavez:** `1S1E01DA-6200-B1`, `1S1E01DA-10100-B1`, `1S1E01AD-13300-B1`, `1S1E01AA-8600-B1`.
5. **Belmont and Division shops with a readable sign:** Avalon Theatre `1S1E01AB-20000-B2`, Nectar `1S1E02DD-9100-B1`, Crisp `1S1E02DD-9400-B2`, Plaid Pantry `1S1E11AA-3400-B1` and `1S1E01CC-18800-B1`, Rosemary's `1S2E06BB-12800-B1`.

**Address conflicts**
- **Game Exchange:** the brief says 3728 SE Hawthorne. OSM and `hawthorne_real_interiors_and_shops.gd` say 1428 SE 36th, which is footprint `1S1E01AC-2800-B1`. The 3728 footprint (`1S1E01DA-12200-B1`) shows Nick's and Rudy's in Street View. Both are excluded from flat panels.
- **3902 SE Hawthorne:** Street View and OSM confirm Chase. When audited, two game scripts still labelled it "jiffy lube" and "CHAVEZ AUTO & TIRE".

## 4. Flat AI panels vs 3D reconstruction

| | Flat AI panel | V16 3D reconstruction |
|---|---|---|
| Coverage | 1,032 buildings already done | Modelled per building |
| Siding colour and material | Good | Good, from Street View |
| Windows | Painted on; no reveal or parallax | Recessed reveals, mullions, glass |
| Storey count | Invented by the image model | Set from photo and height data |
| Storefronts and signs | Often garbled or invented | Real bays, doors and sign text |
| Height | Inherits shell errors | Set on the footprint |
| Close-up quality | 512x256 px per facade | Holds up at walking distance |
| Best use | Houses, side streets, distance | Commercial corridors, heroes |

## 5. Packer changes (`scripts/v10_facade_atlas_packer.py`)

- **Storey fit:** window rows come from the image, or from the `notes` if they state more. If a wall is too low, the ground-up rows that fit are kept and width and height are magnified equally, up to 2.5x. The crop is placed where it cuts the fewest windows.
- **Left alone:** textures whose ground-floor openings are already at least 1.2 m tall.
- **Aspect lock:** narrow walls crop the width; wide walls repeat the texture.
- **Hero exclusions:** seven footprints, plus an optional `data/v16_hero_exclusions.json` and `--exclude-ids`.
- **Offset:** 0.065 m.
- **`--lift-eaves` (off by default):** raises panels to storeys x 3.25 m, capped at lidar maximum height. The shell roof starts at the old eave, so lifting panels alone would push them through the roof. It would affect 409 buildings.

Dry run of the real packing code with Blender stubbed out (no atlas or GLB written to the project):

| | Before | After |
|---|---:|---:|
| Buildings mapped | 1,028 | 1,022 |
| Worst remaining stretch | 2.50x | 1.30x |
| Buildings stretched more than 1.35x | 57 | 0 |
| Median opening height on the 395 cropped walls | 0.55 m | 1.04 m |
| UVs outside their atlas slot | not measured | 0 |

One BLDG_ID covers two footprints, so 1,022 panels use 1,021 textures.

**Known limits**
- Cropped walls show fewer windows, and some are cut at the eave.
- Magnified textures are softer.
- Repeated walls repeat their doors.
- Scattered or invented window layouts stay wrong until regenerated or modelled.

## 6. Open issue: 0.065 m does not clear the shell trim

Within 390 m of Station 9, `build_v4_pbr_world.py` adds door casings at 0.070 m and window sills and casings at 0.075 m, plus porches. All stand in front of a 0.065 m panel. Door casings are now only 5 mm from it, down from 15 mm, so flicker there may get worse. 414 mapped buildings lie in that zone, and only seven have a street wall without trim.

Fix, in order of preference:
1. Skip street-side trim in the shell for every building that gets an AI panel.
2. Raise the offset to about 0.09 m. Porches would still show through.

## 7. Overrides

All 216 untracked overrides parse, match a footprint and have a texture. **None needs deleting.**

| Group | Count | Action |
|---|---:|---|
| Clean residential | 90 | Keep and commit |
| Residential with a bad field | 80 | Keep, fix the field |
| Commercial | 32 | Keep as reference for 3D |
| Uncertain office | 14 | Check the photo |

**Bad fields (80 residential files: 62 with a wrong colour, 36 with a junk sign, 18 with both)**
- **`siding_slot` 0 (cream) although the notes name another colour first.** The factory has no slot for gray, red, green or black and falls back to cream. This shows on the walls without a panel.
- **`sign_text` holds house numbers or the Google watermark.** `extract_v15_business_catalog.py` has a filter for such text; other readers should not trust the field.
- **`roof_slot` 0 and `shrub_density` 0.3 in all 216 files.** These are defaults, not observations.

<details><summary>62 residential overrides with a suspect <code>siding_slot</code></summary>

`1S1E01AA-18800-B2`, `1S1E01AA-18900-B1`, `1S1E01AA-1900-B1`, `1S1E01AA-19100-B1`, `1S1E01AA-19500-B1`, `1S1E01AA-19900-B1`, `1S1E01AA-2000-B1`, `1S1E01AA-2100-B1`, `1S1E01AA-21100-B1`, `1S1E01AA-2300-B1`, `1S1E01AA-6500-B1`, `1S1E01AA-7400-B1`, `1S1E01AA-7500-B1`, `1S1E01AA-7600-B1`, `1S1E01AA-7900-B1`, `1S1E01AA-8000-B1`, `1S1E01AA-9100-B1`, `1S1E01AB-4900-B1`, `1S1E01AB-5000-B1`, `1S1E01AB-5100-B1`, `1S1E01CC-18300-B3`, `1S1E01CC-18400-B1`, `1S1E01CC-18700-B1`, `1S1E02DD-8400-B2`, `1S1E02DD-8500-B1`, `1S1E02DD-8700-B1`, `1S1E02DD-8700-B2`, `1S1E11AA-100-B1`, `1S1E11AA-2002-B2`, `1S1E12BB-6800-B1`, `1S2E05BB-8900-B1`, `1S2E05BB-9100-B1`, `1S2E06AA-1100-B1`, `1S2E06AA-11800-B1`, `1S2E06AA-11900-B1`, `1S2E06AA-12100-B1`, `1S2E06AA-12200-B1`, `1S2E06AA-12300-B1`, `1S2E06AA-12500-B1`, `1S2E06AA-1300-B2`, `1S2E06AA-7900-B1`, `1S2E06AA-8300-B1`, `1S2E06AA-8400-B1`, `1S2E06AB-10600-B1`, `1S2E06AB-4700-B1`, `1S2E06AB-4800-B1`, `1S2E06AB-4800-B2`, `1S2E06AB-5200-B1`, `1S2E06AB-5900-B2`, `1S2E06AB-8200-B2`, `1S2E06AB-9000-B1`, `1S2E06AB-9000-B2`, `1S2E06BA-11900-B3`, `1S2E06BA-17100-B1`, `1S2E06BA-17300-B1`, `1S2E06BB-12300-B1`, `1S2E06BB-12400-B1`, `1S2E06BB-14000-B1`, `1S2E06BB-20600-B1`, `1S2E06BB-20600-B2`, `1S2E06BB-20900-B1`, `1S2E06BB-7900-B3`

</details>

<details><summary>46 overrides with junk <code>sign_text</code> (36 residential, 10 commercial or uncertain)</summary>

`1S1E01AA-1500-B1`, `1S1E01AA-18900-B1`, `1S1E01AA-19800-B1`, `1S1E01AA-20100-B1`, `1S1E01AA-20200-B1`, `1S1E01AA-20300-B1`, `1S1E01AA-2300-B1`, `1S1E01AA-7500-B1`, `1S1E01AA-7700-B1`, `1S1E01AA-7900-B1`, `1S1E01AB-5000-B1`, `1S1E01AB-5600-B1`, `1S1E01CC-18300-B2`, `1S1E01CC-18300-B4`, `1S1E01CC-18300-B5`, `1S1E01CC-18400-B1`, `1S1E02DD-21000-B1`, `1S1E02DD-8700-B1`, `1S1E11AA-100-B1`, `1S1E11AA-2700-B1`, `1S1E11AA-2802-B2`, `1S1E11AA-3500-B1`, `1S1E12BB-6600-B1`, `1S1E12BB-6700-B1`, `1S1E12BB-6800-B1`, `1S2E05BB-9100-B1`, `1S2E06AA-1100-B1`, `1S2E06AA-1100-B2`, `1S2E06AA-12100-B1`, `1S2E06AA-12600-B1`, `1S2E06AA-8400-B1`, `1S2E06AB-10400-B1`, `1S2E06AB-10700-B1`, `1S2E06AB-4700-B1`, `1S2E06AB-5300-B2`, `1S2E06AB-5600-B2`, `1S2E06AB-9000-B1`, `1S2E06BA-11900-B3`, `1S2E06BA-17100-B1`, `1S2E06BB-13500-B1`, `1S2E06BB-13800-B1`, `1S2E06BB-14000-B1`, `1S2E06BB-20800-B1`, `1S2E06BB-7900-B1`, `1S2E06BB-8000-B1`, `1S2E06BB-90000-B3`

</details>

<details><summary>32 commercial overrides</summary>

`1S1E01AA-1500-B1`, `1S1E01AA-19700-B1`, `1S1E01AA-19800-B1`, `1S1E01AA-6700-B1`, `1S1E01AA-8600-B1`, `1S1E01AA-90000-B1`, `1S1E01CC-18500-B1`, `1S1E01CC-18800-B1`, `1S1E02DD-9100-B1`, `1S1E02DD-9300-B1`, `1S1E02DD-9400-B2`, `1S1E11AA-2700-B1`, `1S1E11AA-2700-B2`, `1S1E11AA-2801-B1`, `1S1E11AA-3400-B1`, `1S1E11AA-3500-B1`, `1S1E11AA-700-B1`, `1S1E12BB-6600-B1`, `1S2E06AA-1400-B1`, `1S2E06AA-6500-B1`, `1S2E06AA-6900-B1`, `1S2E06AB-11800-B1`, `1S2E06BA-10201-B2`, `1S2E06BA-11800-B1`, `1S2E06BA-14700-B1`, `1S2E06BA-5700-B1`, `1S2E06BB-12800-B1`, `1S2E06BB-13800-B1`, `1S2E06BB-7700-B4`, `1S2E06BB-9300-B1`, `1S2E06BB-9702-B1`, `1S2E06BB-9702-B3`

</details>

<details><summary>14 uncertain overrides</summary>

`1S1E02DD-21000-B1`, `1S1E02DD-8200-B1`, `1S1E11AA-2003-B2`, `1S1E11AA-2004-B1`, `1S1E11AA-2004-B2`, `1S1E11AA-2802-B2`, `1S1E12BB-6700-B1`, `1S2E06AA-4100-B1`, `1S2E06AA-7804-B3`, `1S2E06BA-5600-B2`, `1S2E06BB-11100-B1`, `1S2E06BB-13400-B1`, `1S2E06BB-70000-B1`, `1S2E06BB-8000-B1`

</details>

## 8. Recommendations

**Phase 0**
1. Decide on the trim conflict in section 6, then repack once.
2. Expect bare shell walls at the excluded heroes until their models land.
3. Do not restart the factory for rings 5 and 6 (14,119 buildings) until:
   - the QC prompt no longer contains an example score, and known-bad images are shown to fail;
   - the prompt states the storey count and a real window size;
   - the canvas uses the packer's street span and height.
4. Use one shared eave-height function for the shell, factory and packer. Only then turn on `--lift-eaves`.

**Phase 3**
1. Build the commercial list in section 3 order, and add each finished footprint to `data/v16_hero_exclusions.json`.
2. Take heights from Street View where lidar is missing, starting with the Powell's block.
3. Regenerate the worst residential textures: 3+ window rows on walls ≤ 4.2 m first.
