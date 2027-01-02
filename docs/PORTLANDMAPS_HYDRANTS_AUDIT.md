# PortlandMaps / PWB Hydrants Audit — FMA 09

_Run: 2027-01-01 23:19:53 UTC_  
_Source: `https://www.portlandmaps.com/arcgis/rest/services/Public/Fire_MDT_Data_Monitor/MapServer/2`_  
_Origin: Portland Fire Station 9 at lat=45.510639854, lon=-122.622343983_  
_FMA 9 envelope (lon/lat): [-122.64808729128858, 45.494395615794495, -122.59721312513791, 45.53190792424461]_

## Counts

| Source | Count |
| --- | ---: |
| `godot_sim/data/sim_runtime.json` &rarr; `hydrants` (2D) | **641** |
| `godot_sim/data/sim_v4_instances.json` &rarr; `hydrants_3d` (MultiMesh) | **640** |
| Live PWB ArcGIS (raw envelope intersect) | 1136 |
| Live PWB ArcGIS (point-in-polygon inside FMA 09) | **641** |
| Live PWB ArcGIS dropped (missing geometry) | 0 |

## Match Against Official PWB Coordinates

For every currently placed simulator hydrant, we find the closest live PWB hydrant in the XZ plane and bucket the horizontal drift.

| Tolerance | Matched |
| --- | ---: |
| &le; 2 m (exact PWB fix) | **641** |
| 2 &ndash; 5 m | 0 |
| 5 &ndash; 15 m | 0 |
| > 15 m or no nearest within 40 m (drifted / removed) | 0 |
| PWB hydrants **MISSING** from the map | **0** |

### Horizontal Drift Distribution (sim &rarr; PWB nearest neighbour)

- median = **0.0 m**
- p90    = 0.0 m
- p99    = 0.0 m
- max    = 0.0 m

## Internal 2D vs 3D Mismatch (`521` vs `641` investigation)

- `sim_runtime.json` 2D hydrants (used for hose attach + analytics): **641**
- `sim_v4_instances.json` 3D MultiMesh instances: **640**
- present in 2D, missing from 3D MultiMesh: **1**
- present in 3D, missing from 2D: 0

The MultiMeshWorldBuilder 'hydrant' log line counts live 3D instances from `hydrants_3d`, 
not the 2D tactical list, which is why the two counts differ.  
The 2D list is authoritative for analytics (`pct_buildings_within_100m_hydrant`, `hydrant_dist_median_m`) and for `find_nearest_hydrant`; 
the 3D list is a render-only subset (one instance was filtered during the v4 3D pass).

## Ready-To-Run Sync

If the simulator should be resynchronised to 100 % official PortlandMaps PWB GIS fixes (with a timestamped backup):

```sh
python3 scripts/verify_and_sync_portlandmaps_hydrants.py --apply
```

> This writes ONLY the `hydrants` key of `godot_sim/data/sim_runtime.json` and the `hydrants_3d` key of `godot_sim/data/sim_v4_instances.json`; every other key in both JSON files is preserved byte-for-byte.  A backup (`*.bak-YYYYMMDDTHHMMSSZ`) is written before either file is touched.  
> Do **NOT** run `--apply` while live Metal captures are recording the simulator &mdash; it rewrites Godot data files the running session may have open.