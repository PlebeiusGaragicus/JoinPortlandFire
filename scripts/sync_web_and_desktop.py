#!/usr/bin/env python3
"""One-command release sync: GitHub Pages web app (docs/play/) + macOS desktop app, from the same Godot sources.

    python3 scripts/sync_web_and_desktop.py                  web data, stale GLBs, manifest, legacy purge, desktop app
    python3 scripts/sync_web_and_desktop.py --data-only      only docs/play/data/sim_runtime_web.json (no Blender, no app)
    python3 scripts/sync_web_and_desktop.py --skip-glb       everything except the Blender pass
    python3 scripts/sync_web_and_desktop.py --skip-desktop   everything except "Station 9 Simulator.app"
    python3 scripts/sync_web_and_desktop.py --force          recompress every GLB, not just the stale ones
    python3 scripts/sync_web_and_desktop.py --dry-run        print the plan, write nothing

Writes docs/play/data/sim_runtime_web.json, docs/play/assets/*.glb and docs/play/assets/manifest.json.
Never writes docs/play/index.html, docs/play/sw.js or docs/play/src/.

Stale GLBs are compressed (Draco + WebP) in ONE headless Blender, which runs this same file with --blender-batch. A GLB is
stale when its source is newer or when its settings in CURATED differ from the "recipe" the manifest recorded for it.

Manifest tiers, in streaming order: core (before the first frame), world (the real city), fleet, landmarks.

World axes are Godot's and Three.js's: x east, y up, z south, metres, origin at Station 9. Only the DEM grid is indexed
by north: row 0 is ymin, and y = -z (see WorldData._sample_dem).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from array import array
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GODOT = ROOT / "godot_sim"
DATA = GODOT / "data"
PLAY = ROOT / "docs" / "play"
WEB_ASSETS = PLAY / "assets"
WEB_JSON = PLAY / "data" / "sim_runtime_web.json"
MANIFEST = WEB_ASSETS / "manifest.json"
APP_EXE = ROOT / "Station 9 Simulator.app" / "Contents" / "MacOS" / "Station9Simulator"
BLENDER = os.environ.get("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")

VERSION = "V16"
CORE_BUDGET_BYTES = 4_000_000       # what a cold load fetches before the first playable frame
MAX_GLB_BYTES = 18_000_000          # per file. GitHub warns at 50 MB and refuses 100 MB
EXPORT_REV = 2                      # raise it when the Blender pass itself changes, to recompress everything once
TIERS = {"core": "core", "world": "world", "fleet": "fleet", "landmarks": "landmark"}       # manifest key: asset tier
HERO_SPECS_GD = GODOT / "scripts" / "portland_v16_hero_landmarks.gd"
LEGACY_GODOT = ("index.pck.part0", "index.pck.part1", "index.pck.part2", "index.wasm", "index.js",
                "index.audio.worklet.js", "index.audio.position.worklet.js", "index.png")

# ------------------------------------------------------------------------------------------------ assets


def _asset(tier, name, label, color, folder="assets_v4", tex=512, quality=78, decimate=1.0, airbags=False, src_name=None,
           world_pos=False, preserve_skin=False):
    """world_pos: modelled in world metres, always 16-bit positions. preserve_skin: fail unless the skeleton survives."""
    return {"id": name, "tier": tier, "label": label, "default_color": color, "src": GODOT / folder / f"{src_name or name}.glb",
            "dst": WEB_ASSETS / f"{name}.glb", "max_tex_px": tex, "webp_quality": quality, "decimate_ratio": decimate,
            "strip_airbags": airbags, "world_pos": world_pos, "preserve_skin": preserve_skin}


def _world(name, label, color, tex=1024, quality=80, **more):
    return _asset("world", name, label, color, tex=tex, quality=quality, **more)


def _car(name, label, color, decimate=0.75):
    return _asset("fleet", f"v15_car_{name}", label, color, decimate=decimate, airbags=True)


CURATED = [
    # Core: fetched before the first frame (real Poly Haven PBR Station 9 + sculpted PF&R firefighter!)
    _asset("core", "station9_hero", "Portland Fire Station 9", "#9c4a36", "assets_v4", tex=1024, quality=80, src_name="station9_v4_pbr"),
    _asset("core", "station9_bay1_door", "Station 9 Bay 1 Door", "#b3201f", "assets"),
    _asset("core", "engine9_exterior_pierce", "Engine 9 (Pierce Enforcer)", "#b3141a", tex=1024, quality=82),
    _asset("core", "firefighter_player", "PF&R Firefighter", "#c9a24b", "assets_v4", tex=512, quality=78, src_name="firefighter_male"),
    _asset("core", "fire_hydrant_real", "Fire Hydrant", "#d9a81e"),
    # World: streamed right after the core, replaces the procedural terrain, roads, houses and trees
    _world("terrain_roads_v4", "HD Ortho Terrain", "#5f6b4a", world_pos=True),
    _world("roads_v7_seamless", "PBOT Roads", "#3d3f42", world_pos=True),
    _world("pbot_sidewalks_v4", "PBOT Sidewalks & Verges", "#a8a69f", world_pos=True),
    _world("buildings_inner_v4", "Walk-in Houses", "#b9a98c", tex=512, quality=76, world_pos=True),
    _world("buildings_inner_roofs_v4", "House Roofs", "#4a4744", tex=512, quality=76, world_pos=True),
    _world("v10_tree_douglas_fir", "Douglas Fir", "#2f4a2c", tex=512, decimate=0.80),
    _world("v10_tree_bigleaf_maple", "Bigleaf Maple", "#4f7236", tex=512, decimate=0.80),
    _world("v10_tree_flowering_cherry", "Flowering Cherry", "#e3b3c0", tex=512, decimate=0.80),
    _world("v10_tree_oregon_oak", "Oregon White Oak", "#556b35", tex=512, decimate=0.80),
    _world("engine9_cockpit_aaa", "Engine 9 Cab Interior", "#2a2b2e", quality=82, decimate=0.85),
    _world("v15_skeleton_citizen", "Portland Citizen", "#56616e", tex=512, preserve_skin=True),
    # Fleet: streamed after the world
    _asset("fleet", "v15_trimet_walkin_bus", "TriMet Bus", "#1f4e8c", tex=1024),
    _asset("fleet", "v15_ppb_interceptor", "PPB Interceptor", "#f2f3f5", decimate=0.80),
    _asset("fleet", "v15_ppb_sert_bearcat", "PPB SERT BearCat", "#23272b", decimate=0.80),
    _asset("fleet", "v15_mcso_sheriff_suv", "MCSO Sheriff SUV", "#1d5c3a", decimate=0.80),
    _asset("fleet", "v15_federal_tactical_suv", "Federal Tactical SUV", "#15171a", decimate=0.80),
    _asset("fleet", "v15_pge_bucket_truck", "PGE Bucket Truck", "#f4f5f6", decimate=0.80),
    _asset("fleet", "v15_pbot_maintenance_truck", "PBOT Maintenance Truck", "#f0a11c", decimate=0.80),
    _asset("fleet", "v15_trimet_supervisor_suv", "TriMet Supervisor SUV", "#f2f3f5", decimate=0.80),
    _asset("fleet", "v15_portland_garbage_truck", "Portland Garbage Truck", "#2f6b3c", decimate=0.80),
    _car("subaru_outback", "Subaru Outback", "#3f5a4a"),
    _car("toyota_prius", "Toyota Prius", "#b9bec3"),
    _car("honda_crv", "Honda CR-V", "#6d7378"),
    _car("rivian_r1s", "Rivian R1S", "#4a5d52"),
    _car("ford_f150", "Ford F-150", "#1f3f6e"),
    _car("sprinter_van", "Sprinter Van", "#eceef0"),
    _car("tesla_cybertruck", "Tesla Cybertruck", "#a9adb1", 0.80),
    _car("tesla_modely", "Tesla Model Y", "#e9ebed", 0.80),
    _car("tesla_cybercab", "Tesla Cybercab", "#b59a63", 0.80),
    # Landmarks and props
    _asset("landmark", "v15_fred_meyer_hero", "Fred Meyer Hawthorne", "#e2dbcb", tex=1024, quality=80, decimate=0.85, world_pos=True),
    _asset("landmark", "v15_portland_bins_dumpsters", "Bins & Dumpsters", "#2f5d3a", decimate=0.85),
    _asset("landmark", "v15_portland_utility_meters", "Utility Meters", "#8e9499"),
]


LANDMARK_GLOBS = ("v16_hero_*.glb", "v16_*_hero.glb", "v16_landmark_*.glb")


def hero_specs():
    """{GLB id: (name, [x0, z0, x1, z1])} from HERO_SPECS in portland_v16_hero_landmarks.gd, the desktop app's own table."""
    if not HERO_SPECS_GD.is_file():
        return {}
    specs, name, glb = {}, None, None
    for line in HERO_SPECS_GD.read_text(encoding="utf-8").splitlines():
        if m := re.match(r'\s*"name":\s*"(.+)",', line):
            name = m[1]
        elif m := re.match(r'\s*"glb":\s*"res://.*/(\w+)\.glb"', line):
            glb = m[1]
        elif (m := re.match(r'\s*"shell_cut":\s*Rect2\(([^)]*)\)', line)) and glb:
            x, z, w, d = (float(v) for v in m[1].split(","))
            specs[glb] = (name, [num(x), num(z), num(x + w), num(z + d)])
            glb = None
    return specs


def asset_list():
    """The curated list plus every v16 landmark GLB, whether it is in the sources or already published."""
    assets, specs = list(CURATED), hero_specs()
    known = {a["id"] for a in assets}
    found = {p.stem for folder in (GODOT / "assets_v4", WEB_ASSETS) for pattern in LANDMARK_GLOBS for p in folder.glob(pattern)}
    for name in sorted(found - known):
        label = re.sub(r"^(hero|landmark)_|_hero$", "", name[4:]).replace("_", " ").title()
        assets.append(_asset("landmark", name, specs[name][0] if name in specs else label, "#b8b2a6", tex=1024, quality=80,
                             decimate=0.85, world_pos=True))
    return assets


def recipe(asset, no_decimate=False):
    """The settings a GLB was compressed with. A changed recipe makes the published copy stale."""
    return (f"r{EXPORT_REV} tex{asset['max_tex_px']} q{asset['webp_quality']} "
            f"d{1.0 if no_decimate else asset['decimate_ratio']:.2f}{' world' if asset['world_pos'] else ''}"
            f"{' skin' if asset['preserve_skin'] else ''}")


def published_recipes():
    try:
        return {e["id"]: e.get("recipe") for e in json.loads(MANIFEST.read_text(encoding="utf-8"))["assets"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def read_glb(path):
    """Counts from a GLB's JSON chunk. Works on Draco files too: their accessors keep the real index counts."""
    with open(path, "rb") as f:
        magic, _version, length = struct.unpack("<4sII", f.read(12))
        size, kind = struct.unpack("<I4s", f.read(8))
        if magic != b"glTF" or kind != b"JSON" or length != os.path.getsize(path):
            raise ValueError(f"{path} is not a complete GLB")
        g = json.loads(f.read(size))
    acc, tris, extent, colored = g.get("accessors", []), 0, 0.0, 0
    for prim in (p for m in g.get("meshes", []) for p in m["primitives"]):
        pos = acc[prim["attributes"]["POSITION"]]
        tris += (acc[prim["indices"]] if "indices" in prim else pos)["count"] // 3
        extent = max([extent] + [hi - lo for lo, hi in zip(pos.get("min", []), pos.get("max", []))])
        colored += "COLOR_0" in prim["attributes"]
    return {"tris": tris, "extent": extent, "colored": colored, "extensions": set(g.get("extensionsUsed", [])),
            "mesh_nodes": {n.get("name", "") for n in g.get("nodes", []) if "mesh" in n},
            "skins": len(g.get("skins", [])), "animations": len(g.get("animations", [])),
            "joints": {g["nodes"][j].get("name", "") for s in g.get("skins", []) for j in s["joints"]},
            "skinned_prims": sum("JOINTS_0" in p["attributes"] for m in g.get("meshes", []) for p in m["primitives"]),
            "image_types": {i.get("mimeType") for i in g.get("images", [])}}


def uv_span(path):
    """Largest UV range of any primitive, in texture repeats. A road chunk repeats its asphalt over 1000 times."""
    data = Path(path).read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    g, start, span = json.loads(data[20:20 + size]), 28 + size, 1.0
    used = {i for m in g.get("meshes", []) for p in m["primitives"] for k, i in p["attributes"].items() if k.startswith("TEXCOORD_")}
    for acc in (g["accessors"][i] for i in used):
        if acc["componentType"] != 5126 or "bufferView" not in acc or not acc["count"]:
            continue        # normalised integers stay within 0..1
        view = g["bufferViews"][acc["bufferView"]]
        step = view.get("byteStride", 8) // 4
        at = start + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        floats = array("f", data[at:at + ((acc["count"] - 1) * step + 2) * 4])
        for axis in (floats[0::step], floats[1::step]):
            span = max(span, max(axis) - min(axis))
    return span


def draco_bits(asset, info):
    """(position, texcoord) bits. Draco quantises each primitive over its own range, so large ranges need more of them.

    Positions: 14 bits is 4 mm over 64 m but 4 cm over 634 m. UVs: half a texel, since 12 bits over 1700 repeats would be
    almost half a texture per step.
    """
    position = 16 if asset["world_pos"] or info["extent"] > 64.0 else 14
    texels = uv_span(asset["src"]) * asset["max_tex_px"]
    return position, min(22, max(12, math.ceil(math.log2(texels * 2))))


def check_export(asset):
    """Problems found in one exported GLB, compared with its source."""
    src, dst = read_glb(asset["src"]), read_glb(asset["dst"])
    wanted = {n for n in src["mesh_nodes"] if not (asset["strip_airbags"] and n.startswith("Airbag"))}
    bad = []
    if wanted - dst["mesh_nodes"]:
        bad.append("lost nodes " + ", ".join(sorted(wanted - dst["mesh_nodes"])[:6]))
    if asset["strip_airbags"] and any(n.startswith("Airbag") for n in dst["mesh_nodes"]):
        bad.append("airbags still present")
    if "KHR_draco_mesh_compression" not in dst["extensions"]:
        bad.append("no Draco compression")
    if dst["image_types"] - {"image/webp"}:
        bad.append(f"images are {sorted(map(str, dst['image_types']))}, not WebP")
    if src["image_types"] and not dst["image_types"]:
        bad.append("textures are missing")
    if src["colored"] and not dst["colored"]:
        bad.append("vertex colours are missing")
    if src["skins"] or asset["preserve_skin"]:
        if not dst["skins"] or dst["skinned_prims"] < src["skinned_prims"]:
            bad.append(f"skinning lost ({dst['skinned_prims']} of {src['skinned_prims']} skinned primitives)")
        if src["joints"] - dst["joints"]:
            bad.append("lost bones " + ", ".join(sorted(src["joints"] - dst["joints"])[:6]))
    if dst["animations"] < src["animations"]:
        bad.append(f"{dst['animations']} of {src['animations']} animations left")
    if asset["dst"].stat().st_size >= MAX_GLB_BYTES:
        bad.append(f"{asset['dst'].stat().st_size / 1e6:.1f} MB, the limit is {MAX_GLB_BYTES / 1e6:.0f} MB")
    return bad


def sync_glbs(assets, force, no_decimate, dry_run):
    """Compresses what is missing or out of date. Returns the number of failures."""
    stale, failures, recorded = [], 0, published_recipes()
    for a in assets:
        if not a["src"].is_file():
            state = "keeping the published copy" if a["dst"].is_file() else "skipped"
            print(f"  notice: {a['src'].relative_to(ROOT)} does not exist, {state}")
            continue
        if not a["dst"].is_file():
            reason = "new"
        elif a["dst"].stat().st_mtime < a["src"].stat().st_mtime:
            reason = "source changed"
        elif recorded.get(a["id"]) != recipe(a, no_decimate):
            reason = "settings changed"
        elif force:
            reason = "forced"
        else:
            continue
        try:
            a["info"] = read_glb(a["src"])
            a["bits"] = draco_bits(a, a["info"])
        except (ValueError, KeyError, struct.error) as e:       # most likely still being written by its build script
            failures += 1
            print(f"  FAILED {a['id']}: unreadable source ({e})")
            continue
        if a["preserve_skin"] and not a["info"]["skins"]:
            failures += 1
            print(f"  FAILED {a['id']}: the source has no skeleton to preserve")
            continue
        a["reason"] = reason
        stale.append(a)
    print(f"  {len(stale)} of {len(assets)} GLBs to compress")
    if not stale:
        return failures
    if dry_run:
        for a in stale:
            print(f"    {a['tier']:<8} {a['id']}: {a['src'].stat().st_size / 1e6:.2f} MB, {a['info']['tris']} tris, "
                  f"{a['info']['extent']:.0f} m, {recipe(a, no_decimate)}, Draco {a['bits'][0]}-bit xyz {a['bits'][1]}-bit uv"
                  f"{', ' + str(len(a['info']['joints'])) + ' bones' if a['info']['skins'] else ''} ({a['reason']})")
        return failures
    if not os.access(BLENDER, os.X_OK):
        sys.exit(f"Blender is missing at {BLENDER}. Set BLENDER=/path/to/Blender, or pass --skip-glb.")
    WEB_ASSETS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="st9_web_glb_") as tmp:
        jobs = []
        for a in stale:
            jobs.append({"src": str(a["src"]), "dst": str(a["dst"]), "max_tex_px": a["max_tex_px"], "webp_quality": a["webp_quality"],
                         "decimate_ratio": 1.0 if no_decimate else a["decimate_ratio"], "strip_airbags": a["strip_airbags"],
                         "position_bits": a["bits"][0], "texcoord_bits": a["bits"][1],
                         "skinned": a["preserve_skin"] or a["info"]["skins"] > 0, "landmark": a["tier"] == "landmark"})
        batch = Path(tmp) / "batch.json"
        batch.write_text(json.dumps({"tmp": tmp, "jobs": jobs}))
        code = subprocess.run([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1", "--python",
                               str(Path(__file__).resolve()), "--", "--blender-batch", str(batch)], cwd=ROOT).returncode
        done_file = Path(tmp) / "done.json"
        done = set(json.loads(done_file.read_text())) if done_file.is_file() else set()
    blender_failures = 0
    for a in stale:
        problems = check_export(a) if str(a["dst"]) in done else ["not exported, see the Blender log above"]
        if problems:
            blender_failures += 1
            print(f"  FAILED {a['id']}: {'; '.join(problems)}")
            if str(a["dst"]) in done:
                a["dst"].unlink()       # so the next run tries again
        else:
            a["recipe"] = recipe(a, no_decimate)
    if code and not blender_failures:
        blender_failures = 1
        print(f"  FAILED: Blender exited with code {code}")
    return failures + blender_failures


def write_manifest(assets, sha, now, dry_run):
    """Lists every published GLB. Returns how many of them are too large to push."""
    recorded = published_recipes()      # a GLB that was not recompressed in this run keeps the recipe it was made with
    entries = [{"id": a["id"], "file": a["dst"].name, "tier": a["tier"], "bytes": a["dst"].stat().st_size, "label": a["label"],
                "default_color": a["default_color"], "recipe": a.get("recipe", recorded.get(a["id"]))}
               for a in assets if a["dst"].is_file()]
    tiers = {key: [e for e in entries if e["tier"] == tier] for key, tier in TIERS.items()}
    core, total = (sum(e["bytes"] for e in rows) for rows in (tiers["core"], entries))
    if dry_run:
        print("  known: " + ", ".join(f"{sum(a['tier'] == tier for a in assets)} {key}" for key, tier in TIERS.items()))
    else:
        write_json(MANIFEST, {"version": VERSION, "git_sha": sha, "updated_at": now, "core_bytes": core, "total_bytes": total,
                              **tiers, "assets": entries}, indent=1)
    print(f"  {'published now' if dry_run else 'manifest'}: {len(entries)} GLBs ("
          + ", ".join(f"{len(rows)} {key}" for key, rows in tiers.items()) + f"), core {core / 1e6:.2f} MB, total {total / 1e6:.2f} MB")
    if core > CORE_BUDGET_BYTES:
        print(f"  WARNING: core tier is over its {CORE_BUDGET_BYTES / 1e6:.0f} MB cold-load budget")
    oversized = [e for e in entries if e["bytes"] >= MAX_GLB_BYTES]
    for e in oversized:
        print(f"  FAILED {e['id']}: {e['bytes'] / 1e6:.1f} MB published, the limit is {MAX_GLB_BYTES / 1e6:.0f} MB per file")
    return len(oversized)


# ------------------------------------------------------------------------------------------------ world data

WEB_DEM_N = 96
ST9_RECT = (-26.0, -14.5, 4.0, 9.0)             # walls of station9_hero.glb: x0, z0, x1, z1
FM_RECT = (-163.9, -322.5, -48.2, -162.3)       # bounds of v15_fred_meyer_hero.glb: store, roof deck and north lot
INNER_RADIUS_M = 440                            # the web client's switch-over radius between real houses and fallback boxes
INNER_MESH_RADIUS_M = 390                       # build_v4_pbr_world.py puts a house in buildings_inner_v4.glb up to this far out
LIMITS = {"buildings": (1000, 1100.0), "trees": (900, 950.0), "streetlights": (260, 950.0), "businesses": (180, 950.0)}


def num(v, digits=1):
    """Rounded finite number; whole values become ints, which also turns -0.0 into 0."""
    v = round(float(v), digits)
    if not math.isfinite(v):
        raise ValueError("non-finite number in the source data")
    return int(v) if v == int(v) else v


def rect_distance(x, z, rect):
    return math.hypot(max(rect[0] - x, 0.0, x - rect[2]), max(rect[1] - z, 0.0, z - rect[3]))


def closest(rows, key, x=0, z=1):
    count, radius = LIMITS[key]
    near = [(math.hypot(r[x], r[z]), i) for i, r in enumerate(rows)]
    return [rows[i] for d, i in sorted(near) if d <= radius][:count]


def resample_dem(dem, n=WEB_DEM_N):
    """Bilinear n x n copy over the same extent, in the same layout: heights[row * nx + col], row 0 = ymin (south)."""
    nx, ny, h = dem["nx"], dem["ny"], dem["heights"]
    if len(h) != nx * ny:
        raise ValueError(f"DEM has {len(h)} heights for a {nx} x {ny} grid")
    out = []
    for row in range(n):
        fy = row * (ny - 1) / (n - 1)
        j = min(int(fy), ny - 2)
        ty = fy - j
        for col in range(n):
            fx = col * (nx - 1) / (n - 1)
            i = min(int(fx), nx - 2)
            tx = fx - i
            a, b = j * nx + i, (j + 1) * nx + i
            out.append(num((h[a] * (1 - tx) + h[a + 1] * tx) * (1 - ty) + (h[b] * (1 - tx) + h[b + 1] * tx) * ty))
    return {**{k: num(dem[k], 2) for k in ("xmin", "xmax", "ymin", "ymax")}, "nx": n, "ny": n, "heights": out}


def building_style(cx, cz, w, d, height):
    """0 brick commercial, 1 cream stucco, 2 craftsman wood, 3 charcoal modern, 4 sage/blue clapboard, 5 warm tan."""
    big = w * d > 320.0 or height > 11.0
    return (0, 0, 1, 3, 3, 5, 0, 1)[_hash(cx, cz)] if big else (2, 2, 4, 4, 1, 5, 2, 4)[_hash(cx, cz)]


def _hash(cx, cz):
    return zlib.crc32(f"{cx:.1f},{cz:.1f}".encode()) % 8


def web_buildings(inst):
    # Obb: [x, z, w, d, yaw, base, top]. Walk-in: [x, z, w, d, yaw, base, eave, peak], given the same mid-roof top as an obb.
    rows = [b[:7] for b in inst["building_obbs"]]
    rows += [[*b[:6], b[6] + (b[7] - b[6]) * 0.45] for b in inst["walkin_colliders"]]
    seen, kept = set(), []
    for b in rows:
        key = (round(b[0]), round(b[1]))
        if key in seen or (abs(b[0]) < 22 and abs(b[1]) < 18) or rect_distance(b[0], b[1], FM_RECT) == 0.0:
            continue
        seen.add(key)
        kept.append(b)
    return [[num(x), num(z), num(w), num(d), num(yaw, 3), num(y0), num(max(y1, y0 + 2.4)), building_style(x, z, w, d, y1 - y0)]
            for x, z, w, d, yaw, y0, y1 in closest(kept, "buildings")]


def web_trees(inst):
    rows = [[*t[:4], 1] for t in inst["conifers"]] + [[*t[:4], 0] for t in inst["broadleaves"]]
    rows = [t for t in rows if rect_distance(t[0], t[2], ST9_RECT) >= 20.0 and rect_distance(t[0], t[2], FM_RECT) > 0.0]
    return [[num(x), num(y), num(z), num(h), conifer] for x, y, z, h, conifer in closest(rows, "trees", 0, 2)]


def hero_rects(assets, planned):
    """World XZ rects [x0, z0, x1, z1] that a published hero GLB fills, so nothing else is drawn there.

    planned also counts heroes that are about to be compressed (dry run).
    """
    known = {"station9_hero": list(ST9_RECT), "v15_fred_meyer_hero": list(FM_RECT), **{k: rect for k, (_, rect) in hero_specs().items()}}
    rects = []
    for a in assets:
        if not (a["dst"].is_file() or planned and a["src"].is_file()):
            continue
        if a["id"] in known:
            rects.append({"id": a["id"], "rect": known[a["id"]]})
        elif a["id"].startswith("v16_"):
            print(f"  WARNING: {a['id']} has no shell_cut in {HERO_SPECS_GD.name}, so old buildings will show inside it")
    return rects


def hero_placements(z0):
    """Mount points, as in main.gd and portland_hero_landmarks.gd.

    station9_hero.glb and v15_fred_meyer_hero.glb are modelled in world metres with their real elevation baked in (Station 9's
    floor is at y = 48.6 inside the file), so both mount at the origin. Adding st9_z0 would lift Station 9 by 48.6 m.
    """
    at = lambda x, y, z, yaw=0, **more: {"x": x, "y": num(y, 2), "z": z, "yaw_deg": yaw, "scale": 1, **more}
    return {
        "station9": at(0, 0, 0, asset="station9_hero", ground_y=num(z0, 2)),
        "bay1_door": at(-17.47, z0, -4.55, asset="station9_bay1_door", open_dy=4.05),
        "fred_meyer": at(0, 0, 0, asset="v15_fred_meyer_hero", center=[-107.1, 49.7, -243.0], bounds_xz=list(FM_RECT)),
        # The GLB is 3.91 m wide and 4.10 m tall; Engine9Controller squeezes it to the real 2.58 x 3.08 m. It faces -x.
        "engine9": at(-22.2, z0 + 0.08, -4.55, 90, asset="engine9_exterior_pierce",
                      scale_xyz=[num(2.58 / 3.91, 4), num(3.08 / 4.10, 4), 1]),
        "player": at(-28.4, z0 + 0.14, -7.8, -118, asset="firefighter_player"),
    }


def build_web_data(sha, now, assets, planned):
    names = ("sim_runtime.json", "sim_v4_instances.json", "portland_v15_businesses.json")
    missing = [n for n in names if not (DATA / n).is_file()]
    if missing:
        sys.exit(f"Missing in {DATA}: {', '.join(missing)}. The web world data cannot be built without them.")
    rt, inst, biz = (json.loads((DATA / n).read_text(encoding="utf-8")) for n in names)
    z0 = float(rt["st9_z0"])
    shops = [b for b in biz["businesses"] if b.get("name") and "osm" in b.get("source", "")]    # vlm-only names are unconfirmed
    return {
        "version": VERSION, "git_sha": sha, "updated_at": now,
        "st9_z0": num(z0, 2), "chavez_x": num(rt["chavez_x"], 2),
        "dem": resample_dem(rt["dem"]),
        "traffic_lanes": [{"name": t["name"], "hw": t["hw"], "pts": [[num(x), num(z)] for x, z in t["pts"]]} for t in rt["traffic_lanes"]],
        "buildings": web_buildings(inst),
        "trees": web_trees(inst),
        "hydrants": [[num(v) for v in h[:3]] for h in inst["hydrants_3d"]],
        "streetlights": [[num(x), num(y), num(z), num(yaw, 2)] for x, y, z, yaw in closest(inst["streetlights"], "streetlights", 0, 2)],
        "businesses": [{"name": b["name"], "x": num(b["x"]), "z": num(b["z"]), "corridor": b["corridor"], "category": b["category"]}
                       for b in closest(shops, "businesses", "x", "z")],
        "dispatch_targets": [{"name": t["name"], "category": t["category"], "x": num(t["x"]), "y": num(t["y"]), "z": num(t["z"]),
                              "eta_min": num(t["eta_min"], 2), "dist_km": num(t["dist_km"], 2)} for t in rt["dispatch_targets"]],
        "street_names": [[num(x), num(z), name] for x, z, name in rt["street_names"]],
        "hero_placements": hero_placements(z0),
        "inner_radius_m": INNER_RADIUS_M, "inner_mesh_radius_m": INNER_MESH_RADIUS_M,
        "hero_rects": hero_rects(assets, planned),
    }


def write_json(path, obj, indent=None):
    """Strict JSON (NaN raises), swapped in whole so a crash never publishes half a file."""
    text = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=indent, separators=None if indent else (",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sync_data(sha, now, assets, planned, dry_run):
    data = build_web_data(sha, now, assets, planned)
    counts = ", ".join(f"{len(data[k])} {k}" for k in ("buildings", "trees", "hydrants", "streetlights", "businesses",
                                                       "traffic_lanes", "dispatch_targets", "street_names", "hero_rects"))
    print(f"  {counts}, DEM {data['dem']['nx']} x {data['dem']['ny']}")
    if dry_run:
        print(f"  would write {WEB_JSON.relative_to(ROOT)}")
        return
    write_json(WEB_JSON, data)
    print(f"  wrote {WEB_JSON.relative_to(ROOT)} ({WEB_JSON.stat().st_size / 1024:.0f} KB)")


# ------------------------------------------------------------------------------------------------ legacy and desktop


def purge_legacy(explicit, dry_run):
    files = [PLAY / n for n in LEGACY_GODOT if (PLAY / n).is_file()]
    if not files:
        print("  nothing left to remove")
        return
    index = PLAY / "index.html"
    if not explicit and index.is_file() and "GODOT_CONFIG" in index.read_text(encoding="utf-8", errors="replace"):
        print("  WARNING: kept. docs/play/index.html still boots the Godot build and would break without these files.\n"
              "  They go once the Three.js page is in place, or now with --purge-legacy-godot.")
        return
    size = sum(f.stat().st_size for f in files) / 1e6
    if not dry_run:
        for f in files:
            f.unlink()
    print(f"  {'would remove' if dry_run else 'removed'} {len(files)} files, {size:.0f} MB")


def sync_desktop(dry_run):
    if dry_run:
        print("  would run scripts/build_macos_dock_app.py --install-applications")
        return 0
    started = time.time()
    code = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_macos_dock_app.py"), "--install-applications"], cwd=ROOT).returncode
    if code:
        print(f"  FAILED: build_macos_dock_app.py exited with code {code}")
        return 1
    if not os.access(APP_EXE, os.X_OK) or APP_EXE.stat().st_mtime < started - 2:
        print(f"  FAILED: {APP_EXE} is missing, not executable or was not rebuilt")
        return 1
    print(f"  fresh: {APP_EXE.relative_to(ROOT)}")
    return 0


# ------------------------------------------------------------------------------------------------ inside Blender

MAX_DEVIATION_M = 0.03      # no original vertex may end up further than this from the decimated surface
LANDMARK_DEVIATION_M = 0.01
SIGNAGE = re.compile(r"sign|marquee|letter|logo|mural|neon|atlas|emissive|storefront", re.I)


def _tris(mesh):
    return sum(len(p.vertices) - 2 for p in mesh.polygons)


def _deviation(original, mesh, scale):
    """Largest distance from a vertex of the original mesh to the surface of the new one: catches holes and lost parts."""
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([v.co[:] for v in mesh.vertices], [p.vertices[:] for p in mesh.polygons])
    hits = (tree.find_nearest(v.co)[3] for v in original.vertices)
    return max((math.inf if h is None else h for h in hits), default=0.0) * scale


def _weld(mesh):
    """glTF splits vertices at every seam and hard edge. Decimating that soup tears it open, so join it back together first."""
    import bmesh
    if "custom_normal" in mesh.attributes:      # stored per corner fan, meaningless once corners are joined
        mesh.attributes.remove(mesh.attributes["custom_normal"])
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(mesh)
    bm.free()


def _decimate(bpy, obj, ratio, tolerance):
    """Decimates one mesh, more gently if the shape suffers. Leaves it untouched if even that is too much."""
    original, colour = obj.data, obj.data.color_attributes.render_color_index
    before, scale = _tris(original), max(abs(s) for s in obj.matrix_world.to_scale())
    for attempt in (ratio, (1 + ratio) / 2, (3 + ratio) / 4):
        obj.data = original.copy()
        _weld(obj.data)
        mod = obj.modifiers.new("WebDecimate", "DECIMATE")
        mod.ratio = attempt
        mod.delimit = {"UV"}
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        obj.data.set_sharp_from_angle(angle=math.radians(35.0))
        if colour >= 0:
            obj.data.color_attributes.render_color_index = colour
        if 0 < _tris(obj.data) < before and _deviation(original, obj.data, scale) <= tolerance:
            name = original.name
            if original.users == 0:
                bpy.data.meshes.remove(original)
            obj.data.name = name
            return
        rejected, obj.data = obj.data, original
        bpy.data.meshes.remove(rejected)
    print(f"    {obj.name}: kept at full detail, decimation moved its surface by more than {tolerance * 100:.0f} cm")


def _shrink_images(bpy, limit, folder):
    """Scales oversized textures. Each goes through a file and is loaded back: packing edited pixels can turn black in 5.3."""
    for n, img in enumerate(list(bpy.data.images)):
        w, h = img.size
        if img.source != "FILE" or max(w, h) <= limit:
            continue
        k, name, path = limit / max(w, h), img.name, os.path.join(folder, f"tex_{n}.png")
        img.scale(max(1, round(w * k)), max(1, round(h * k)))
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
        small = bpy.data.images.load(path)
        small.colorspace_settings.name = img.colorspace_settings.name
        small.alpha_mode = img.alpha_mode
        small.pack()
        img.user_remap(small)
        bpy.data.images.remove(img)
        small.name = name


def _is_rigged(obj):
    return obj.type == "ARMATURE" or len(obj.vertex_groups) > 0 or any(m.type == "ARMATURE" for m in obj.modifiers)


def _has_signage(obj):
    """Collapsing edges smears the UVs of lettering, so these meshes stay whole."""
    return any(SIGNAGE.search(n) for n in (obj.name, *(m.name for m in obj.data.materials if m)))


def _export(bpy, path, job, rigged):
    # Applying modifiers would bake the armature's pose into the mesh and drop the skin
    wanted = dict(
        export_format="GLB", export_yup=True, export_apply=not rigged, export_skins=True, export_animations=True,
        export_texcoords=True, export_normals=True, export_materials="EXPORT",
        export_image_format="WEBP", export_image_quality=job["webp_quality"], export_jpeg_quality=job["webp_quality"],
        # COLOR_0 as it was in the source. "All colours" would add a white COLOR_0 in front and hide Fred Meyer's paint.
        export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_active_vertex_color_when_no_material=False,
        export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6,
        export_draco_position_quantization=job["position_bits"], export_draco_normal_quantization=10,
        export_draco_texcoord_quantization=job["texcoord_bits"])
    known = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    ignored = sorted(set(wanted) - known)
    if ignored:
        print(f"    this Blender's glTF exporter has no {', '.join(ignored)}")
    bpy.ops.export_scene.gltf(filepath=path, **{k: v for k, v in wanted.items() if k in known})


def _run_job(bpy, job, folder):
    bpy.ops.wm.read_factory_settings(use_empty=True)        # a reused scene breaks glTF materials in Blender 5.3
    # Bones keep the axes they have in the file, and no helper mesh is added to draw them with
    bpy.ops.import_scene.gltf(filepath=job["src"], **({"bone_heuristic": "BLENDER", "disable_bone_shape": True} if job["skinned"] else {}))
    if job["strip_airbags"]:
        for obj in [o for o in bpy.data.objects if o.name.startswith("Airbag")]:
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    before = sum(_tris(o.data) for o in meshes)
    rigged = job["skinned"] or any(_is_rigged(o) for o in bpy.data.objects)
    if job["decimate_ratio"] < 1.0 and not rigged:
        for obj in meshes:
            if _tris(obj.data) > 400 and not obj.data.shape_keys and not (job["landmark"] and _has_signage(obj)):
                _decimate(bpy, obj, job["decimate_ratio"], LANDMARK_DEVIATION_M if job["landmark"] else MAX_DEVIATION_M)
    _shrink_images(bpy, job["max_tex_px"], folder)
    out = os.path.join(folder, "out.glb")
    _export(bpy, out, job, rigged)
    os.makedirs(os.path.dirname(job["dst"]), exist_ok=True)
    shutil.copyfile(out, job["dst"] + ".tmp")
    os.replace(job["dst"] + ".tmp", job["dst"])
    a, b = os.path.getsize(job["src"]), os.path.getsize(job["dst"])
    print(f"  {os.path.basename(job['dst'])}: {a / 1e6:.2f} MB -> {b / 1e3:.0f} KB ({a / b:.1f}x), "
          f"{before} -> {sum(_tris(o.data) for o in meshes)} tris", flush=True)


def blender_batch(path):
    import traceback
    import bpy
    batch = json.loads(Path(path).read_text())
    done = []
    for n, job in enumerate(batch["jobs"], 1):
        print(f"[{n}/{len(batch['jobs'])}] {os.path.basename(job['src'])}", flush=True)
        try:
            with tempfile.TemporaryDirectory(dir=batch["tmp"]) as folder:
                _run_job(bpy, job, folder)
            done.append(job["dst"])
        except Exception:       # one bad file must not cost the rest of the batch; the parent reports it
            traceback.print_exc()
        (Path(batch["tmp"]) / "done.json").write_text(json.dumps(done))
    if len(done) < len(batch["jobs"]):
        raise RuntimeError(f"{len(batch['jobs']) - len(done)} GLBs failed")


# ------------------------------------------------------------------------------------------------ main


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="recompress every GLB")
    ap.add_argument("--skip-desktop", action="store_true", help="leave the macOS app alone")
    ap.add_argument("--skip-glb", action="store_true", help="do not start Blender")
    ap.add_argument("--data-only", action="store_true", help="only the world data JSON: no GLBs, manifest or desktop app")
    ap.add_argument("--no-decimate", action="store_true", help="compress GLBs at full mesh detail")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    legacy = ap.add_mutually_exclusive_group()
    legacy.add_argument("--purge-legacy-godot", action="store_true",
                        help="remove the old Godot web build even if index.html still uses it (default: remove it once unused)")
    legacy.add_argument("--keep-legacy-godot", action="store_true", help="keep the old Godot web build")
    args = ap.parse_args()

    started = time.time()
    git = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    sha = git.stdout.strip() or "unknown"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    failures = 0

    print(f"Station 9 release sync, {VERSION} {sha}{' (dry run)' if args.dry_run else ''}")
    assets = asset_list()
    if not args.data_only:
        print("Web GLBs")
        if args.skip_glb:
            print("  compression skipped")
        else:
            failures += sync_glbs(assets, args.force, args.no_decimate, args.dry_run)
        failures += write_manifest(assets, sha, now, args.dry_run)
    print("World data")      # after the GLBs: hero_rects may only list heroes that were really published
    sync_data(sha, now, assets, args.dry_run and not (args.skip_glb or args.data_only), args.dry_run)
    print("Legacy Godot web build")
    if args.keep_legacy_godot or failures:
        print("  kept" + (" because of the failures above" if failures else ""))
    else:
        purge_legacy(args.purge_legacy_godot, args.dry_run)
    if not (args.skip_desktop or args.data_only):
        print("Desktop app")
        failures += sync_desktop(args.dry_run)
    print(f"{f'FAILED: {failures} problem(s)' if failures else 'Done'} in {time.time() - started:.1f} s")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    if "--blender-batch" in sys.argv:
        blender_batch(sys.argv[sys.argv.index("--blender-batch") + 1])
    else:
        main()
