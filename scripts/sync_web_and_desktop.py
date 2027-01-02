#!/usr/bin/env python3
"""One-command release sync: GitHub Pages web app (docs/play/) + macOS desktop app, from the same Godot sources.

    python3 scripts/sync_web_and_desktop.py                  web data, stale GLBs, manifest, legacy purge, desktop app
    python3 scripts/sync_web_and_desktop.py --data-only      only the world data and motion clips (no Blender, no app)
    python3 scripts/sync_web_and_desktop.py --skip-glb       everything except the Blender pass
    python3 scripts/sync_web_and_desktop.py --skip-desktop   everything except "Station 9 Simulator.app"
    python3 scripts/sync_web_and_desktop.py --skip-ai-facades  leave the published AI facade tiles as they are
    python3 scripts/sync_web_and_desktop.py --force          recompress every GLB, not just the stale ones
    python3 scripts/sync_web_and_desktop.py --only ID,ID     compress only these GLBs or facade tiles
    python3 scripts/sync_web_and_desktop.py --no-ktx2        WebP textures instead of KTX2
    python3 scripts/sync_web_and_desktop.py --dry-run        print the plan, write nothing

Writes docs/play/data/sim_runtime_web.json, docs/play/assets/*.glb, npc_motion_clips_web.json and manifest.json.
Never writes docs/play/index.html, docs/play/sw.js or docs/play/src/.

Stale GLBs are compressed (Draco + KTX2) in ONE headless Blender, which runs this same file with --blender-batch. A GLB is
stale when its source is newer or when its settings in CURATED differ from the "recipe" the manifest recorded for it.

KTX2 textures stay compressed in video memory, at a quarter of the size of a decoded WebP. They are used when gltf-transform
and KTX-Software are installed and docs/play/src attaches a KTX2Loader, otherwise the textures are WebP.

Manifest tiers, in streaming order: core (before the first frame), world (the real city), streetscape (small props the
client instances from sim_runtime_web.json), fleet, characters (crew models), landmarks. "facade_tiles" lists the photographic Street View facades:
ai_city_facades_v10.glb is 284 MB with 32 city-wide atlases, so it is cut into 400 m tiles and each tile gets new 1024 px
pages that hold only the pixels its own walls use. The client streams them by distance.

World axes are Godot's and Three.js's: x east, y up, z south, metres, origin at Station 9. Only the DEM grid is indexed
by north: row 0 is ymin, and y = -z (see WorldData._sample_dem).
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import mmap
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
from collections import Counter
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
MAX_GLB_BYTES = 30_000_000          # per file. GitHub warns at 50 MB and refuses 100 MB. UASTC puts the crew heads at 22 MB
EXPORT_REV = 2                      # raise it when the Blender pass itself changes, to recompress everything once
TIERS = {"core": "core", "world": "world", "streetscape": "streetscape", "fleet": "fleet", "characters": "character",
         "landmarks": "landmark"}   # manifest key: asset tier
MOTION_SRC = GODOT / "assets_v4" / "npc_motion_clips.json"
MOTION_WEB = WEB_ASSETS / "npc_motion_clips_web.json"
# Seen from close up, so all their textures are UASTC. Everything else is ETC1S, with UASTC normal maps
UASTC_IDS = {"station9_hero", "v16_hero_station9", "engine9_exterior_pierce", "engine9_pfr_real", "engine9_cockpit_aaa",
             "hero_firefighter_pfr", "pfr_station_uniform_kit", "pfr_crew_heads_v17", "v15_skeleton_citizen", "v17_citizen_female_coat",
             "v17_citizen_pnw_hiker", "v17_citizen_puffer_casual", "v17_citizen_runner_senior"}
HERO_SPECS_GD = GODOT / "scripts" / "portland_v16_hero_landmarks.gd"
LEGACY_GODOT = ("index.pck.part0", "index.pck.part1", "index.pck.part2", "index.wasm", "index.js",
                "index.audio.worklet.js", "index.audio.position.worklet.js", "index.png")

# ------------------------------------------------------------------------------------------------ assets


def _asset(tier, name, label, color, folder="assets_v4", tex=512, quality=78, decimate=1.0, airbags=False, src_name=None,
           world_pos=False, preserve_skin=False, merge=False):
    """world_pos: modelled in world metres, always 16-bit positions. preserve_skin: fail unless the skeleton survives.
    merge: join the static meshes, see merge_plan. "textures" becomes ktx2-uastc or ktx2-etc1s once KTX2 is switched on.
    """
    return {"id": name, "tier": tier, "label": label, "default_color": color, "src": GODOT / folder / f"{src_name or name}.glb",
            "dst": WEB_ASSETS / f"{name}.glb", "max_tex_px": tex, "webp_quality": quality, "decimate_ratio": decimate,
            "strip_airbags": airbags, "world_pos": world_pos, "preserve_skin": preserve_skin, "merge": merge, "textures": "webp"}


def _world(name, label, color, tex=1024, quality=80, **more):
    return _asset("world", name, label, color, tex=tex, quality=quality, **more)


def _prop(name, label, color, **more):
    return _asset("streetscape", name, label, color, **more)


def _citizen(name, label):
    return _world(name, label, "#56616e", quality=82, preserve_skin=True)


def _car(name, label, color, decimate=0.75):
    return _asset("fleet", f"v15_car_{name}", label, color, decimate=decimate, airbags=True)


CURATED = [
    # Core: fetched before the first frame (real Poly Haven PBR Station 9 + sculpted PF&R firefighter!)
    _asset("core", "station9_hero", "Portland Fire Station 9", "#9c4a36", "assets_v4", tex=1024, quality=82, src_name="station9_v4_pbr"),
    _asset("core", "station9_bay1_door", "Station 9 Bay 1 Door", "#b3201f", "assets"),
    _asset("core", "engine9_exterior_pierce", "Engine 9 (Pierce Enforcer)", "#b3141a", tex=1024, quality=82),
    _asset("core", "firefighter_player", "PF&R Firefighter", "#c9a24b", "assets_v4", tex=512, quality=78, src_name="firefighter_male"),
    _asset("core", "fire_hydrant_real", "Fire Hydrant", "#d9a81e"),
    # World: streamed right after the core, replaces the procedural terrain, roads, houses and trees
    _world("terrain_roads_v4", "HD Ortho Terrain", "#5f6b4a", quality=82, world_pos=True),
    _world("roads_v7_seamless", "PBOT Roads", "#3d3f42", world_pos=True),
    _world("pbot_sidewalks_v4", "PBOT Sidewalks & Verges", "#a8a69f", world_pos=True),
    _world("buildings_inner_v4", "Walk-in Houses", "#b9a98c", tex=512, quality=76, world_pos=True),
    _world("buildings_inner_roofs_v4", "House Roofs", "#4a4744", tex=512, quality=76, world_pos=True),
    _world("pbot_road_markings_v6", "PBOT Road Markings", "#e8e8e2", quality=82, world_pos=True),
    _world("v15_parking_lots", "Parking Lots & Parked Cars", "#55585c", quality=82, world_pos=True),
    # 512 px: these three carry 64 textures between them, which at 1024 px would be over 300 MB of video memory on an iPad
    _world("buildings_outer_chunks_v4", "Outer Portland Houses", "#b3a58c", tex=512, quality=80, world_pos=True),
    _world("buildings_outer_roofs_v4", "Outer House Roofs", "#4a4744", tex=512, quality=80, world_pos=True),
    _world("v15_coe_circle_monument", "Coe Circle & Joan of Arc", "#c79a3a", tex=512, quality=82),
    _world("v10_tree_douglas_fir", "Douglas Fir", "#2f4a2c", tex=512, decimate=0.80),
    _world("v10_tree_bigleaf_maple", "Bigleaf Maple", "#4f7236", tex=512, decimate=0.80),
    _world("v10_tree_flowering_cherry", "Flowering Cherry", "#e3b3c0", tex=512, decimate=0.80),
    _world("v10_tree_oregon_oak", "Oregon White Oak", "#556b35", tex=512, decimate=0.80),
    _world("engine9_cockpit_aaa", "Engine 9 Cab Interior", "#2a2b2e", quality=82, decimate=0.85),
    _citizen("v15_skeleton_citizen", "Portland Citizen"),
    _citizen("v17_citizen_female_coat", "Portland Citizen, Coat"),
    _citizen("v17_citizen_pnw_hiker", "Portland Citizen, Hiker"),
    _citizen("v17_citizen_puffer_casual", "Portland Citizen, Puffer Jacket"),
    _citizen("v17_citizen_runner_senior", "Portland Citizen, Senior Runner"),
    # Streetscape: one GLB each, instanced from the coordinate lists in sim_runtime_web.json
    _prop("pbot_streetlight_led", "PBOT LED Streetlight", "#8d9296"),
    _prop("pbot_traffic_signal_gantry", "PBOT Signal Mast Arm", "#3b3f44"),
    _prop("pbot_sign_stop", "Stop Sign", "#b3201f"),
    _prop("pbot_sign_speed20", "Speed 20 Sign", "#f2f3f5"),
    _prop("pbot_sign_streetname", "Street Name Sign", "#0f5c33"),
    _prop("bush_pnw_shrub", "PNW Shrub", "#3f5c30"),
    _prop("hedge_boxwood_row", "Boxwood Hedge", "#35512b"),
    _prop("fence_wood_cedar", "Cedar Fence", "#8a6a48"),
    _prop("power_pole_pge", "PGE Power Pole", "#6b5138"),
    _prop("v15_utility_hardware_kit", "Crossarms & Transformers", "#8e9499"),
    _prop("v15_portland_bins_dumpsters", "Bins & Dumpsters", "#2f5d3a", decimate=0.70),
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
    # Crew: separate parts on named nodes, without a skeleton. In a tier of their own, so nobody downloads them before the client uses them
    _asset("character", "hero_firefighter_pfr", "PF&R Firefighter, Sculpted", "#c9a24b", tex=1024, quality=82),
    _asset("character", "pfr_station_uniform_kit", "PF&R Station Uniform", "#1f2a3c", tex=1024, quality=82),
    _asset("character", "pfr_crew_heads_v17", "PF&R Crew Heads", "#b98d72", tex=1024, quality=82),
    # Landmarks and props
    _asset("landmark", "v15_fred_meyer_hero", "Fred Meyer Hawthorne", "#e2dbcb", tex=1024, quality=82, decimate=0.85, world_pos=True),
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
        assets.append(_asset("landmark", name, specs[name][0] if name in specs else label, "#b8b2a6", tex=1024, quality=82,
                             decimate=0.85, world_pos=True, merge=name.startswith("v16_")))
    return assets


def recipe(asset, no_decimate=False):
    """The settings a GLB was compressed with. A changed recipe makes the published copy stale."""
    textures = f"q{asset['webp_quality']}" if asset["textures"] == "webp" else asset["textures"]
    return (f"r{EXPORT_REV} tex{asset['max_tex_px']} {textures} "
            f"d{1.0 if no_decimate else asset['decimate_ratio']:.2f}{' world' if asset['world_pos'] else ''}"
            f"{' skin' if asset['preserve_skin'] else ''}{f' merge{MERGE_CELL_M}' if asset['merge'] else ''}")


def published_recipes():
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        return {e["id"]: e.get("recipe") for e in manifest["assets"] + manifest.get("facade_tiles", [])}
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
    acc, tris, extent, colored, second_uv = g.get("accessors", []), 0, 0.0, 0, 0
    for prim in (p for m in g.get("meshes", []) for p in m["primitives"]):
        pos = acc[prim["attributes"]["POSITION"]]
        tris += (acc[prim["indices"]] if "indices" in prim else pos)["count"] // 3
        extent = max([extent] + [hi - lo for lo, hi in zip(pos.get("min", []), pos.get("max", []))])
        colored += "COLOR_0" in prim["attributes"]
        second_uv += "TEXCOORD_1" in prim["attributes"]
    return {"tris": tris, "extent": extent, "colored": colored, "second_uv": second_uv, "extensions": set(g.get("extensionsUsed", [])),
            "mesh_nodes": {n.get("name", "") for n in g.get("nodes", []) if "mesh" in n},
            "skins": len(g.get("skins", [])), "animations": len(g.get("animations", [])),
            "joints": {g["nodes"][j].get("name", "") for s in g.get("skins", []) for j in s["joints"]},
            "skinned_prims": sum("JOINTS_0" in p["attributes"] for m in g.get("meshes", []) for p in m["primitives"]),
            "image_types": {i.get("mimeType") for i in g.get("images", [])}}


def uv_span(path, merged=False):
    """Largest UV range of any primitive, in texture repeats. A road chunk repeats its asphalt over 1000 times.

    merged: the range of all primitives together, which is the most that joining them can lead to.
    """
    data = Path(path).read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    g, start, span, lows, highs = json.loads(data[20:20 + size]), 28 + size, 1.0, [], []
    used = {i for m in g.get("meshes", []) for p in m["primitives"] for k, i in p["attributes"].items() if k.startswith("TEXCOORD_")}
    for acc in (g["accessors"][i] for i in used):
        if acc["componentType"] != 5126 or "bufferView" not in acc or not acc["count"]:
            continue        # normalised integers stay within 0..1
        view = g["bufferViews"][acc["bufferView"]]
        step = view.get("byteStride", 8) // 4
        at = start + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        floats = array("f", data[at:at + ((acc["count"] - 1) * step + 2) * 4])
        for axis in (floats[0::step], floats[1::step]):
            lows.append(min(axis))
            highs.append(max(axis))
            span = max(span, highs[-1] - lows[-1])
    return max(highs) - min(lows) if merged and lows else span


MERGE_CELL_M = 120          # parts further apart stay separate, so they can still be culled. mountHeroLandmarkGLB uses the same size
# Names that world.js looks up in a landmark: markers, and the steps it falls back to when a hero has hardly any floor markers
KEEP_NODE = re.compile(r"_Markers$|^(BOX|OBOX|FLOOR|RAMP|STAIR|STEP|SILL|STOOP|LANDING|PROP|POLE|BOLLARD|CORRAL)_"
                       r"|stair|step|stoop|porch|ramp|landing|platform", re.I)


def merge_plan(g):
    """(groups of node names to join, draw calls before, draw calls after) for the static meshes of one landmark.

    Left alone: markers, steps, anything skinned, animated, instanced, scaled or with children. Each joined mesh keeps the name
    of the first node in its group and needs one draw call per material.
    """
    nodes, meshes, world = g.get("nodes", []), g.get("meshes", []), _gltf_world_matrices(g)
    names, users = Counter(n.get("name", "") for n in nodes), Counter(n["mesh"] for n in nodes if "mesh" in n)
    moving = {c["target"].get("node") for a in g.get("animations", []) for c in a["channels"]}
    draws = lambda members: len({p.get("material") for n in members for p in meshes[n["mesh"]]["primitives"]})
    found, after = [], 0
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        prims, m = meshes[n["mesh"]]["primitives"], world[i]
        x, y, z = m[0:3], m[4:7], m[8:11]
        det = (x[0] * (y[1] * z[2] - y[2] * z[1]) - x[1] * (y[0] * z[2] - y[2] * z[0]) + x[2] * (y[0] * z[1] - y[1] * z[0]))
        rigid = det > 0 and all(abs(math.hypot(*axis) - 1) < 1e-4 for axis in (x, y, z))
        if ("skin" in n or n.get("children") or i in moving or names[n.get("name", "")] > 1 or users[n["mesh"]] > 1 or not rigid
                or not n.get("name") or KEEP_NODE.search(n["name"]) or any("targets" in p or p.get("mode", 4) != 4 for p in prims)):
            after += draws([n])
            continue
        boxes = [g["accessors"][p["attributes"]["POSITION"]] for p in prims]
        mid = [(min(b["min"][k] for b in boxes) + max(b["max"][k] for b in boxes)) / 2 for k in range(3)]
        at = [m[k] * mid[0] + m[4 + k] * mid[1] + m[8 + k] * mid[2] + m[12 + k] for k in (0, 2)]
        # Joining a mesh without vertex colours to one that has them would paint it black
        found.append((at, tuple(sorted({k for p in prims for k in p["attributes"]})), n))
    groups, origin = {}, [min((f[0][k] for f in found), default=0.0) for k in (0, 1)]
    for at, attributes, n in found:
        cell = tuple(math.floor((at[k] - origin[k]) / MERGE_CELL_M) for k in (0, 1))
        groups.setdefault((cell, attributes), []).append(n)
    after += sum(draws(members) for members in groups.values())
    before = sum(len(meshes[n["mesh"]]["primitives"]) for n in nodes if "mesh" in n)
    return [[n["name"] for n in members] for members in groups.values() if len(members) > 1], before, after


def _bounds(g):
    """World bounds [lo x, y, z, hi x, y, z] of every mesh in a GLB's JSON."""
    lo, hi, world = [math.inf] * 3, [-math.inf] * 3, _gltf_world_matrices(g)
    for n, m in zip(g["nodes"], world):
        for p in g["meshes"][n["mesh"]]["primitives"] if "mesh" in n else ():
            box = g["accessors"][p["attributes"]["POSITION"]]
            for corner in range(8):
                c = [box["max" if corner >> k & 1 else "min"][k] for k in range(3)]
                for k in range(3):
                    v = m[k] * c[0] + m[4 + k] * c[1] + m[8 + k] * c[2] + m[12 + k]
                    lo[k], hi[k] = min(lo[k], v), max(hi[k], v)
    return lo + hi


def check_nodes(asset):
    """Problems with the helper nodes of a landmark or the parts of a crew model, and with what joining did to a landmark."""
    src, dst, bad = _glb_json(asset["src"]), _glb_json(asset["dst"]), []
    joined = {name for group in asset.get("groups", ()) for name in group[1:]}
    wanted, got = ({n["name"]: m for n, m in zip(g["nodes"], _gltf_world_matrices(g)) if "name" in n} for g in (src, dst))
    lost = sorted(wanted.keys() - got.keys() - joined)
    if lost:
        bad.append(f"lost {len(lost)} nodes: {', '.join(lost[:6])}")
    moved = sorted(n for n in wanted.keys() & got.keys() if max(abs(a - b) for a, b in zip(wanted[n], got[n])) > 0.01)
    if moved:
        bad.append(f"moved {len(moved)} nodes: {', '.join(moved[:6])}")
    if joined:
        materials = [{g["materials"][p["material"]].get("name") for m in g["meshes"] for p in m["primitives"] if "material" in p} for g in (src, dst)]
        if materials[0] - materials[1]:
            bad.append("lost materials " + ", ".join(sorted(map(str, materials[0] - materials[1]))[:6]))
        shift = max(abs(a - b) for a, b in zip(_bounds(src), _bounds(dst)))
        if shift > 0.05:
            bad.append(f"joining moved the bounds by {shift:.2f} m")
        tris = [read_glb(asset[k])["tris"] for k in ("src", "dst")]
        if not tris[0] * asset["decimate_ratio"] * 0.95 <= tris[1] <= tris[0]:
            bad.append(f"{tris[1]} of {tris[0]} triangles left after joining")
    return bad


def draco_bits(asset, info):
    """(position, texcoord) bits. Draco quantises each primitive over its own range, so large ranges need more of them.

    Positions: 14 bits is 4 mm over 64 m but 4 cm over 634 m. UVs: half a texel, since 12 bits over 1700 repeats would be
    almost half a texture per step.
    """
    position = 16 if asset["world_pos"] or info["extent"] > 64.0 else 14
    texels = uv_span(asset["src"], asset["merge"]) * asset["max_tex_px"]
    return position, min(22, max(12, math.ceil(math.log2(texels * 2))))


IMAGE_TYPES = {"webp": "image/webp", "ktx2": "image/ktx2"}


def check_export(asset):
    """Problems found in one exported GLB, compared with its source."""
    src, dst = read_glb(asset["src"]), read_glb(asset["dst"])
    wanted = {n for n in src["mesh_nodes"] if not (asset["strip_airbags"] and n.startswith("Airbag"))}
    wanted -= {name for group in asset.get("groups", ()) for name in group[1:]}
    image_type, bad = IMAGE_TYPES[asset["textures"].split("-")[0]], []
    if wanted - dst["mesh_nodes"]:
        bad.append("lost nodes " + ", ".join(sorted(wanted - dst["mesh_nodes"])[:6]))
    if asset["strip_airbags"] and any(n.startswith("Airbag") for n in dst["mesh_nodes"]):
        bad.append("airbags still present")
    if "KHR_draco_mesh_compression" not in dst["extensions"]:
        bad.append("no Draco compression")
    if dst["image_types"] - {image_type}:
        bad.append(f"images are {sorted(map(str, dst['image_types']))}, not {image_type}")
    if image_type == "image/ktx2" and dst["image_types"] and "KHR_texture_basisu" not in dst["extensions"]:
        bad.append("KTX2 textures without KHR_texture_basisu")
    if src["image_types"] and not dst["image_types"]:
        bad.append("textures are missing")
    if src["colored"] and not dst["colored"]:
        bad.append("vertex colours are missing")
    if src["second_uv"] and not dst["second_uv"]:
        bad.append("the second UV set is missing")
    if src["skins"] or asset["preserve_skin"]:
        if not dst["skins"] or dst["skinned_prims"] < src["skinned_prims"]:
            bad.append(f"skinning lost ({dst['skinned_prims']} of {src['skinned_prims']} skinned primitives)")
        if src["joints"] - dst["joints"]:
            bad.append("lost bones " + ", ".join(sorted(src["joints"] - dst["joints"])[:6]))
    if asset["tier"] in ("landmark", "character"):
        bad += check_nodes(asset)
    if dst["animations"] < src["animations"]:
        bad.append(f"{dst['animations']} of {src['animations']} animations left")
    if asset["dst"].stat().st_size >= MAX_GLB_BYTES:
        bad.append(f"{asset['dst'].stat().st_size / 1e6:.1f} MB, the limit is {MAX_GLB_BYTES / 1e6:.0f} MB")
    return bad


def sync_glbs(assets, tiles, force, no_decimate, dry_run, ktx2=None):
    """Compresses what is missing or out of date. ktx2: find_ktx2_tools(), or None for WebP. Returns the number of failures."""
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
            if a["merge"]:
                a["groups"], a["draws"], a["draws_after"] = merge_plan(_glb_json(a["src"]))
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
    stale_tiles = []
    for t in tiles:
        if force or not t["dst"].is_file() or t["dst"].stat().st_mtime < FACADES_SRC.stat().st_mtime or recorded.get(t["id"]) != facade_recipe(t):
            stale_tiles.append(t)
    print(f"  {len(stale)} of {len(assets)} GLBs to compress, {len(stale_tiles)} of {len(tiles)} AI facade tiles to build")
    if not stale and not stale_tiles:
        return failures
    if dry_run:
        textures, total = Counter(), 0
        for a in stale:
            counts, size = texture_plan(a["src"], a["max_tex_px"], a["textures"])
            textures += counts
            total += size
            print(f"    {a['tier']:<9} {a['id']}: {a['src'].stat().st_size / 1e6:.2f} MB, {a['info']['tris']} tris, "
                  f"{a['info']['extent']:.0f} m, {recipe(a, no_decimate)}, Draco {a['bits'][0]}-bit xyz {a['bits'][1]}-bit uv"
                  f"{', ' + str(len(a['info']['joints'])) + ' bones' if a['info']['skins'] else ''}"
                  f"{', draw calls ' + str(a['draws']) + ' -> ' + str(a['draws_after']) if a['merge'] else ''}"
                  f", {_texture_text(counts, size)} ({a['reason']})")
        for t in stale_tiles:
            counts, size = facade_texture_plan(t)
            textures += counts
            total += size
            print(f"    facade    {t['id']}: {t['walls']} walls, {t['tris']} tris, {len(t['pages'])} pages of {FACADE_PAGE} px "
                  f"from {len(t['crops'])} atlases, centre {t['cx']}, {t['cz']}, radius {t['radius']} m, {_texture_text(counts, size)}")
        print(f"  {_texture_text(textures, total)} in total")
        merged = [a for a in stale if a["merge"]]
        if merged:
            before, after = (sum(a[k] for a in merged) for k in ("draws", "draws_after"))
            print(f"  {len(merged)} landmarks go from {before} to {after} draw calls ({1 - after / before:.0%} fewer)")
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
                         "skinned": a["preserve_skin"] or a["info"]["skins"] > 0, "landmark": a["tier"] == "landmark",
                         "textures": a["textures"], "join": a.get("groups", [])})
        for t in stale_tiles:
            jobs.append({"src": str(FACADES_SRC), "dst": str(t["dst"]), "facade_tile": t["id"], "max_tex_px": FACADE_PAGE,
                         "webp_quality": FACADE_QUALITY, "decimate_ratio": 1.0, "strip_airbags": False, "position_bits": 16,
                         "texcoord_bits": 14, "skinned": False, "landmark": False, "textures": t["textures"], "join": []})
        batch = Path(tmp) / "batch.json"
        batch.write_text(json.dumps({"tmp": tmp, "ktx2": ktx2, "jobs": jobs}))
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
    for t in stale_tiles:
        problems = check_facade_tile(t) if str(t["dst"]) in done else ["not exported, see the Blender log above"]
        if problems:
            blender_failures += 1
            print(f"  FAILED {t['id']}: {'; '.join(problems)}")
            if str(t["dst"]) in done:
                t["dst"].unlink()
        else:
            t["recipe"] = facade_recipe(t)
    if code and not blender_failures:
        blender_failures = 1
        print(f"  FAILED: Blender exited with code {code}")
    return failures + blender_failures


def facade_entries(tiles):
    """Manifest rows of every published facade tile. Without the source GLB the rows of the last manifest are kept."""
    if not tiles:
        try:
            rows = json.loads(MANIFEST.read_text(encoding="utf-8")).get("facade_tiles", [])
        except (OSError, ValueError):
            rows = []
        return [r for r in rows if (WEB_ASSETS / r["file"]).is_file()]
    recorded = published_recipes()
    return [{"id": t["id"], "file": t["dst"].name, "tier": "facade", "cx": t["cx"], "cz": t["cz"], "radius": t["radius"],
             "bytes": t["dst"].stat().st_size, "recipe": t.get("recipe", recorded.get(t["id"])),
             "textures": texture_format(t["dst"], t.get("recipe", recorded.get(t["id"])))} for t in tiles if t["dst"].is_file()]


def texture_format(path, made_with):
    """"ktx2-uastc", "ktx2-etc1s", "webp", or None without textures. Read from the file, the recipe only tells the codec."""
    types = read_glb(path)["image_types"]
    if "image/ktx2" in types:
        return (re.search(r"ktx2-\w+", made_with or "") or ["ktx2"])[0]
    return "webp" if "image/webp" in types else None


def write_manifest(assets, tiles, motion, sha, now, dry_run):
    """Lists every published GLB. Returns how many of them are too large to push."""
    recorded = published_recipes()      # a GLB that was not recompressed in this run keeps the recipe it was made with
    entries = [{"id": a["id"], "file": a["dst"].name, "tier": a["tier"], "bytes": a["dst"].stat().st_size, "label": a["label"],
                "default_color": a["default_color"], "recipe": a.get("recipe", recorded.get(a["id"])),
                "textures": texture_format(a["dst"], a.get("recipe", recorded.get(a["id"])))}
               for a in assets if a["dst"].is_file()]
    tiers = {key: [e for e in entries if e["tier"] == tier] for key, tier in TIERS.items()}
    facades = facade_entries(tiles)
    core, total = (sum(e["bytes"] for e in rows) for rows in (tiers["core"], entries + facades))
    formats = Counter(e.get("textures") or "none" for e in entries + facades)
    if dry_run:
        print("  known: " + ", ".join(f"{sum(a['tier'] == tier for a in assets)} {key}" for key, tier in TIERS.items())
              + f", {len(tiles)} AI facade tiles")
    else:
        write_json(MANIFEST, {"version": VERSION, "git_sha": sha, "updated_at": now, "core_bytes": core, "total_bytes": total,
                              "texture_formats": formats, "motion_clips": motion, **tiers, "facade_tiles": facades, "assets": entries}, indent=1)
    print(f"  {'published now' if dry_run else 'manifest'}: {len(entries)} GLBs ("
          + ", ".join(f"{len(rows)} {key}" for key, rows in tiers.items()) + f", plus {len(facades)} facade tiles), core {core / 1e6:.2f} MB, total {total / 1e6:.2f} MB, textures: "
          + ", ".join(f"{n} {name}" for name, n in formats.most_common()))
    if core > CORE_BUDGET_BYTES:
        print(f"  WARNING: core tier is over its {CORE_BUDGET_BYTES / 1e6:.0f} MB cold-load budget")
    oversized = [e for e in entries + facades if e["bytes"] >= MAX_GLB_BYTES]
    for e in oversized:
        print(f"  FAILED {e['id']}: {e['bytes'] / 1e6:.1f} MB published, the limit is {MAX_GLB_BYTES / 1e6:.0f} MB per file")
    return len(oversized)


# ------------------------------------------------------------------------------------------------ AI facade tiles

FACADES_SRC = GODOT / "assets_v4" / "ai_city_facades_v10.glb"
FACADE_TILE_M = 400
FACADE_PAGE = 1024              # texture page of a tile, at the full resolution of the source atlas
FACADE_PAD = 4                  # repeated border pixels, so mipmaps do not bleed between neighbouring walls
FACADE_QUALITY = 82
FACADE_PREFIX = "ai_facades_"


def facade_recipe(tile):
    textures = f"q{FACADE_QUALITY}" if tile["textures"] == "webp" else tile["textures"]
    return f"r{EXPORT_REV} facade{FACADE_TILE_M} tex{FACADE_PAGE} {textures} pages1"


def open_glb(path):
    """(JSON, memory map, offset of the binary chunk). The map keeps a 284 MB file off the heap."""
    with open(path, "rb") as f:
        data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    size = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + size]), data, 28 + size


def _accessor(g, data, start, index):
    acc = g["accessors"][index]
    view, width = g["bufferViews"][acc["bufferView"]], {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[acc["type"]]
    values = array({5126: "f", 5123: "H", 5125: "I"}[acc["componentType"]])
    if view.get("byteStride", width * values.itemsize) != width * values.itemsize:
        raise ValueError("interleaved vertex data is not supported")
    at = start + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    values.frombytes(data[at:at + acc["count"] * width * values.itemsize])
    return list(values) if width == 1 else [tuple(values[i:i + width]) for i in range(0, len(values), width)]


def _walls(indices, count):
    """Splits triangles into connected pieces. In this GLB each piece is one photographed wall."""
    parent = list(range(count))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    tris = [indices[i:i + 3] for i in range(0, len(indices), 3)]
    for a, b, c in tris:
        parent[find(b)] = find(a)
        parent[find(c)] = find(a)
    pieces = {}
    for tri in tris:
        pieces.setdefault(find(tri[0]), []).append(tri)
    return list(pieces.values())


def _merge_rects(rects):
    """Unites overlapping pixel rects [x0, y0, x1, y1] wherever one larger crop costs no more than the two."""
    rects = sorted(set(map(tuple, rects)))
    merged = True
    while merged:
        merged = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                u = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
                if area(u) <= area(a) + area(b) and max(u[2] - u[0], u[3] - u[1]) <= FACADE_PAGE - 2 * FACADE_PAD:
                    rects = [r for k, r in enumerate(rects) if k not in (i, j)] + [u]
                    merged = True
                    break
            if merged:
                break
    return rects


def _pack(crops):
    """Shelf packing. crops: [(material, rect)]. Returns ({(material, rect): (page, x, y)}, number of pages)."""
    placed, pages = {}, []       # page: list of shelves [y, height, used width]
    for key in sorted(crops, key=lambda c: (-(c[1][3] - c[1][1]), -(c[1][2] - c[1][0]), c)):
        w, h = key[1][2] - key[1][0] + 2 * FACADE_PAD, key[1][3] - key[1][1] + 2 * FACADE_PAD
        if max(w, h) > FACADE_PAGE:
            raise ValueError(f"facade crop of {w} x {h} px does not fit a {FACADE_PAGE} px page")
        spot = None
        for n, shelves in enumerate(pages):
            for shelf in shelves:
                if h <= shelf[1] and shelf[2] + w <= FACADE_PAGE:
                    spot = (n, shelf)
                    break
            top = shelves[-1][0] + shelves[-1][1]
            if spot is None and top + h <= FACADE_PAGE:
                shelves.append([top, h, 0])
                spot = (n, shelves[-1])
            if spot:
                break
        if spot is None:
            pages.append([[0, h, 0]])
            spot = (len(pages) - 1, pages[-1][0])
        placed[key] = (spot[0], spot[1][2] + FACADE_PAD, spot[1][0] + FACADE_PAD)
        spot[1][2] += w
    return placed, len(pages)


def plan_facade_tiles(only=None):
    """Cuts ai_city_facades_v10.glb into FACADE_TILE_M tiles by the XZ centroid of each wall. Geometry only, no pixels.

    Each tile: id, dst, cx, cz, radius, walls, tris, crops {material: [rect]}, placed, pages [(pos, normal, uv, index)].
    """
    if not FACADES_SRC.is_file():
        return []
    g, data, start = open_glb(FACADES_SRC)
    if any({"translation", "rotation", "scale", "matrix"} & set(n) for n in g["nodes"] if "mesh" in n):
        raise ValueError(f"{FACADES_SRC.name} has transformed nodes, its vertices are not in world metres")
    sizes = {}
    for m, mat in enumerate(g["materials"]):
        view = g["bufferViews"][g["images"][g["textures"][mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]]["bufferView"]]
        sizes[m] = struct.unpack(">II", data[start + view.get("byteOffset", 0) + 16:start + view.get("byteOffset", 0) + 24])
    tiles = {}
    for prim in (p for m in g["meshes"] for p in m["primitives"]):
        pos, normal, uv = (_accessor(g, data, start, prim["attributes"][k]) for k in ("POSITION", "NORMAL", "TEXCOORD_0"))
        m = prim["material"]
        w, h = sizes[m]
        for tris in _walls(_accessor(g, data, start, prim["indices"]), len(pos)):
            used = sorted({i for t in tris for i in t})
            cx, cz = (sum(pos[i][k] for i in used) / len(used) for k in (0, 2))
            u, v = [uv[i][0] * w for i in used], [uv[i][1] * h for i in used]
            # Even coordinates, because the normal maps are kept at half the resolution
            rect = (max(0, math.floor(min(u) / 2 + 0.01) * 2), max(0, math.floor(min(v) / 2 + 0.01) * 2),
                    min(w, math.ceil(max(u) / 2 - 0.01) * 2), min(h, math.ceil(max(v) / 2 - 0.01) * 2))
            tiles.setdefault((math.floor(cx / FACADE_TILE_M), math.floor(cz / FACADE_TILE_M)), []).append((m, rect, [
                (pos[i], normal[i], (uv[i][0] * w, uv[i][1] * h)) for i in used], [[used.index(i) for i in t] for t in tris]))
    out = []
    for (tx, tz), walls in sorted(tiles.items()):
        name = f"{FACADE_PREFIX}{tx}_{tz}"
        if only and name != only:
            continue
        crops = {m: _merge_rects([r for n, r, _, _ in walls if n == m]) for m in sorted({w[0] for w in walls})}
        placed, count = _pack([(m, r) for m, rects in crops.items() for r in rects])
        pages = [([], [], [], []) for _ in range(count)]
        for m, r, verts, tris in walls:
            crop = next(c for c in crops[m] if c[0] <= r[0] and c[1] <= r[1] and c[2] >= r[2] and c[3] >= r[3])
            page, px, py = placed[(m, crop)]
            p, n, t, idx = pages[page]
            idx.extend(len(p) + i for tri in tris for i in tri)
            for at, nor, (u, v) in verts:
                p.append(at)
                n.append(nor)
                t.append(((u - crop[0] + px) / FACADE_PAGE, (v - crop[1] + py) / FACADE_PAGE))
        xs, zs = ([v[0][k] for w in walls for v in w[2]] for k in (0, 2))
        out.append({"id": name, "dst": WEB_ASSETS / f"{name}.glb", "cx": num((min(xs) + max(xs)) / 2), "cz": num((min(zs) + max(zs)) / 2),
                    "radius": num(math.hypot(max(xs) - min(xs), max(zs) - min(zs)) / 2), "walls": len(walls),
                    "tris": sum(len(w[3]) for w in walls), "crops": crops, "placed": placed, "pages": pages,
                    "textures": "webp"})
    data.close()
    return out


def check_facade_tile(tile):
    dst, bad = read_glb(tile["dst"]), []
    if dst["tris"] != tile["tris"]:
        bad.append(f"{dst['tris']} of {tile['tris']} triangles")
    if "KHR_draco_mesh_compression" not in dst["extensions"]:
        bad.append("no Draco compression")
    image_type = IMAGE_TYPES[tile["textures"].split("-")[0]]
    if dst["image_types"] != {image_type}:
        bad.append(f"images are {sorted(map(str, dst['image_types']))}, not {image_type}")
    if tile["dst"].stat().st_size >= MAX_GLB_BYTES:
        bad.append("too large")
    return bad


def purge_old_facade_tiles(tiles, dry_run):
    """Tiles that the current source no longer fills. Only files this script makes itself."""
    keep = {t["dst"].name for t in tiles}
    for f in sorted(WEB_ASSETS.glob(f"{FACADE_PREFIX}*.glb")):
        if f.name not in keep:
            print(f"  {'would remove' if dry_run else 'removed'} {f.name}, no walls are left in it")
            if not dry_run:
                f.unlink()


def compose_pages(np, tile, kind, load_rgb):
    """The texture pages of one tile as uint8 arrays. kind: "albedo", or "normal" at half size. load_rgb(material, kind)."""
    k = 2 if kind == "normal" else 1
    blank = (128, 128, 255) if kind == "normal" else (96, 92, 86)
    pages = [np.full((FACADE_PAGE // k, FACADE_PAGE // k, 3), blank, np.uint8) for _ in tile["pages"]]
    for m, rects in tile["crops"].items():
        atlas = load_rgb(m, kind)
        for rect in rects:
            page, px, py = tile["placed"][(m, rect)]
            crop = atlas[rect[1]:rect[3], rect[0]:rect[2]]
            if k == 2:
                h, w = crop.shape[:2]
                crop = (crop.reshape(h // 2, 2, w // 2, 2, 3).astype(np.uint16).sum((1, 3)) + 2 >> 2).astype(np.uint8)
            pad = FACADE_PAD // k
            crop = np.pad(crop, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
            y, x = py // k - pad, px // k - pad
            pages[page][y:y + crop.shape[0], x:x + crop.shape[1]] = crop
    return pages


def _png(pixels):
    h, w = pixels.shape[:2]
    chunk = lambda tag, body: struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    rows = b"".join(b"\0" + pixels[y].tobytes() for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


def write_facade_glb(path, tile, albedo, normal):
    """Uncompressed GLB of one tile: one mesh in world metres with one material per page. Blender compresses it next."""
    blob, views, accessors, prims = bytearray(), [], [], []

    def view(raw):
        blob.extend(b"\0" * (-len(blob) % 4))
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        blob.extend(raw)
        return len(views) - 1

    def accessor(rows, kind, code, component):
        flat = array(code, [v for row in rows for v in row] if kind != "SCALAR" else rows)
        accessors.append({"bufferView": view(flat.tobytes()), "componentType": component, "count": len(rows), "type": kind})
        if kind == "VEC3":
            accessors[-1].update(min=[min(r[i] for r in rows) for i in range(3)], max=[max(r[i] for r in rows) for i in range(3)])
        return len(accessors) - 1

    for n, (p, nor, t, idx) in enumerate(tile["pages"]):
        prims.append({"attributes": {"POSITION": accessor(p, "VEC3", "f", 5126), "NORMAL": accessor(nor, "VEC3", "f", 5126),
                                     "TEXCOORD_0": accessor(t, "VEC2", "f", 5126)}, "indices": accessor(idx, "SCALAR", "I", 5125), "material": n})
    images = [{"bufferView": view(_png(im)), "mimeType": "image/png", "name": f"{tile['id']}_{kind}_{n}"}
              for kind, pages in (("albedo", albedo), ("normal", normal)) for n, im in enumerate(pages)]
    count = len(albedo)
    gltf = {"asset": {"version": "2.0", "generator": "sync_web_and_desktop.py"}, "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"name": tile["id"], "mesh": 0}], "meshes": [{"name": tile["id"], "primitives": prims}],
            "materials": [{"name": f"AIFacade_Page_{n}", "normalTexture": {"index": count + n, "scale": 0.8}, "pbrMetallicRoughness": {
                "baseColorTexture": {"index": n}, "metallicFactor": 0, "roughnessFactor": 0.78}} for n in range(count)],
            "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
            "textures": [{"sampler": 0, "source": i} for i in range(len(images))], "images": images,
            "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    _write_glb(path, gltf, blob)


def extract_atlas(folder, m, kind):
    """Writes one source atlas to a PNG file, as it is in the GLB, and returns the path."""
    g, data, start = open_glb(FACADES_SRC)
    mat = g["materials"][m]
    index = (mat["normalTexture"] if kind == "normal" else mat["pbrMetallicRoughness"]["baseColorTexture"])["index"]
    view = g["bufferViews"][g["images"][g["textures"][index]["source"]]["bufferView"]]
    path, at = os.path.join(folder, f"atlas_{m}_{kind}.png"), start + view.get("byteOffset", 0)
    with open(path, "wb") as f:
        f.write(data[at:at + view["byteLength"]])
    data.close()
    return path


# ------------------------------------------------------------------------------------------------ KTX2 textures

# gltf-transform reads Draco but cannot pass it through: it decodes the geometry, drops the extension, and its own encoder stops
# at 16-bit UVs where the road chunks need up to 22. It also skips WebP textures and still exits with 0. So Blender exports PNG
# or JPEG textures, gltf-transform only ever sees a carrier GLB with those textures in it, and the finished KTX2 images go back
# into Blender's file, whose Draco data is copied byte for byte.
KTX2_DIRS = (Path.home() / ".local/ktx/bin", Path.home() / ".local/gltf_tools/node_modules/.bin")
KTX2_COMMANDS = {"uastc": ["uastc", "--level", "2", "--rdo", "--zstd", "18"], "etc1s": ["etc1s", "--quality", "192"]}
KTX2_MAGIC = b"\xabKTX 20\xbb\r\n\x1a\n"
SRGB_SLOTS = {"baseColorTexture", "emissiveTexture", "sheenColorTexture", "specularColorTexture", "diffuseTexture"}


def find_ktx2_tools():
    """{"cli", "path", "versions"} when gltf-transform and KTX-Software both run, else None. 4.5 calls "ktx", older ones "toktx"."""
    path = os.pathsep.join([*map(str, KTX2_DIRS), os.environ.get("PATH", "")])
    versions = []
    for name in ("gltf-transform", "ktx", "toktx"):
        exe = shutil.which(name, path=path)
        if not exe:
            return None
        try:
            run = subprocess.run([exe, "--version"], env={**os.environ, "PATH": path}, stdin=subprocess.DEVNULL, capture_output=True,
                                 text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if run.returncode:
            return None
        versions.append(f"{name} {(run.stdout or run.stderr).split()[-1].lstrip('v')}")
    return {"cli": shutil.which("gltf-transform", path=path), "path": path, "versions": ", ".join(versions)}


def client_reads_ktx2():
    """GLTFLoader refuses a whole GLB with KTX2 textures until a KTX2Loader is attached to it."""
    return any("setKTX2Loader" in f.read_text(encoding="utf-8", errors="replace") for f in sorted((PLAY / "src").glob("*.js")))


def missing_transcoder():
    """Basis transcoder files that the client loads from docs/play but that are not there. From a CDN it needs none."""
    text = "".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted((PLAY / "src").glob("*.js")))
    folders = [PLAY / url for url in re.findall(r"""["'`]([^"'`\s]*basis/)["'`]""", text) if not url.startswith("http")]
    return [p for folder in folders for p in (folder / "basis_transcoder.js", folder / "basis_transcoder.wasm") if not p.is_file()]


def choose_textures(args):
    """find_ktx2_tools() for KTX2 textures, None for WebP."""
    if args.no_ktx2:
        print("  textures: WebP (--no-ktx2)")
        return None
    tools, problem = find_ktx2_tools(), None
    if not tools:
        problem = "gltf-transform, ktx and toktx are not all installed (looked in " + ", ".join(map(str, KTX2_DIRS)) + " and PATH)"
    elif not args.force_ktx2 and not client_reads_ktx2():
        problem = "no file in docs/play/src calls setKTX2Loader, so the page could not open such a GLB"
    elif not args.force_ktx2 and missing_transcoder():
        problem = "the page looks for " + ", ".join(str(p.relative_to(ROOT)) for p in missing_transcoder())
    if problem and (args.ktx2 or args.force_ktx2):
        sys.exit(f"No KTX2: {problem}.")
    print(f"  textures: WebP, {problem}" if problem else f"  textures: KTX2 with {tools['versions']}")
    return None if problem else tools


# Bytes per pixel with mipmaps, measured on the V17 citizens and crew heads at 1024 px. Only used for the estimate of a dry run
KTX2_BYTES_PER_PX = {("uastc", "color"): 0.52, ("uastc", "data"): 0.28, ("uastc", "normal"): 0.9,
                     ("etc1s", "color"): 0.12, ("etc1s", "data"): 0.1}


def _image_size(data, at, length):
    """(width, height) of a PNG or JPEG inside data."""
    if data[at:at + 4] == b"\x89PNG":
        return struct.unpack(">II", data[at + 16:at + 24])
    i = at + 2
    while i < at + length - 9:
        if data[i + 1] in (0xC0, 0xC1, 0xC2):
            return struct.unpack(">HH", data[i + 5:i + 9])[::-1]
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    raise ValueError("unreadable image")


def texture_plan(src, limit, textures):
    """(Counter of codecs, estimated bytes) for the textures of one source GLB. WebP sizes are not estimated."""
    g, data, start = open_glb(src)
    roles, counts, size = _image_roles(g), Counter(), 0
    for i, image in enumerate(g.get("images", [])):
        role = roles.get(i, ("color", True))[0]
        codec = "webp" if textures == "webp" else "uastc" if role == "normal" else textures.removeprefix("ktx2-")
        view = g["bufferViews"][image["bufferView"]]
        w, h = _image_size(data, start + view.get("byteOffset", 0), view["byteLength"])
        eff_limit = min(limit, 512) if (textures != "webp" and role in ("normal", "data") and limit > 512) else limit
        k = min(1.0, eff_limit / max(w, h))
        counts[codec] += 1
        size += w * h * k * k * KTX2_BYTES_PER_PX.get((codec, role), 0)
    data.close()
    return counts, size


def facade_texture_plan(tile):
    pages, codec = len(tile["pages"]), tile["textures"].removeprefix("ktx2-")
    if codec == "webp":
        return Counter(webp=2 * pages), 0
    return (Counter({codec: pages}) + Counter(uastc=pages),
            pages * FACADE_PAGE ** 2 * (KTX2_BYTES_PER_PX[(codec, "color")] + KTX2_BYTES_PER_PX[("uastc", "normal")] / 4))


def _texture_text(counts, size):
    if not counts:
        return "no textures"
    return " + ".join(f"{n} {codec.upper()}" for codec, n in sorted(counts.items())) + " textures" + (f", about {size / 1e6:.1f} MB" if size else "")


def _write_glb(path, gltf, blob):
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    blob = bytes(blob) + b"\0" * (-len(blob) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(blob), len(text), b"JSON") + text)
        f.write(struct.pack("<I4s", len(blob), b"BIN\0") + blob)


def _texture_image(texture):
    for ext in ("KHR_texture_basisu", "EXT_texture_webp"):
        if ext in texture.get("extensions", {}):
            return texture["extensions"][ext]["source"]
    return texture.get("source")


def _image_roles(g):
    """{image: (role, needs alpha)}. Roles: color (sRGB), normal, data (linear)."""
    roles = {}

    def walk(node, alpha):
        for key, value in node.items():
            if not isinstance(value, dict):
                continue
            if key.endswith("Texture") and "index" in value:
                image = _texture_image(g["textures"][value["index"]])
                role = "color" if key in SRGB_SLOTS else "normal" if "normal" in key.lower() else "data"
                old = roles.get(image, (role, False))
                roles[image] = (old[0] if old[0] == "color" else role, old[1] or (alpha and key == "baseColorTexture"))
            else:
                walk(value, alpha)

    for material in g.get("materials", []):
        walk(material, material.get("alphaMode", "OPAQUE") != "OPAQUE")
    return roles


def ktx2_textures(src, dst, codec, tools, folder, resize=None):
    """Writes src to dst with every texture as KTX2 and everything else unchanged. Returns (texture bytes before, after).

    codec "uastc": near-lossless everywhere. "etc1s": a fraction of the size, but normal maps stay UASTC because ETC1S
    blocks show up as dents in the lighting.
    """
    data = Path(src).read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    g, start = json.loads(data[20:20 + size]), 28 + size

    def view_bytes(gltf, raw, at, index):
        v = gltf["bufferViews"][index]
        return raw[at + v.get("byteOffset", 0):at + v.get("byteOffset", 0) + v["byteLength"]]

    images = g.get("images", [])
    if not images:
        if str(src) != str(dst):
            shutil.copyfile(src, dst)
        return 0, 0
    roles, blob, views, carrier_images, materials, used = _image_roles(g), bytearray(), [], [], [], set()
    for i, image in enumerate(images):
        if image.get("mimeType") not in ("image/png", "image/jpeg"):
            raise ValueError(f"texture {image.get('name', i)} is {image.get('mimeType')}, gltf-transform only converts PNG and JPEG")
        role, alpha = roles.get(i, ("color", True))
        own = "uastc" if role == "normal" else codec
        cap = 512 if role in ("normal", "data") else (int(resize) if resize else 0)
        tag = f"{own}_{cap}"
        used.add((own, cap, tag))
        raw = view_bytes(g, data, start, image["bufferView"])
        blob.extend(b"\0" * (-len(blob) % 4))
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        blob.extend(raw)
        carrier_images.append({"bufferView": i, "mimeType": image["mimeType"], "name": f"{tag}_{i}"})
        # The slot tells gltf-transform the colour space and the channels. One plain material per image: a texture that fills only
        # the green channel of an extension slot would otherwise be stored as RRRG, which three.js does not unswizzle.
        slot = {"index": i}
        materials.append({"normalTexture": slot} if role == "normal" else
                         {"occlusionTexture": slot, "pbrMetallicRoughness": {"metallicRoughnessTexture": slot}} if role == "data" else
                         {"pbrMetallicRoughness": {"baseColorTexture": slot}, "alphaMode": "BLEND" if alpha else "OPAQUE"})
    at = os.path.join(folder, "ktx2_0.glb")
    _write_glb(at, {"asset": {"version": "2.0"}, "images": carrier_images, "textures": [{"source": i} for i in range(len(images))],
                    "materials": materials, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}, blob)
    for n, (own, cap, tag) in enumerate(sorted(used), 1):
        out = os.path.join(folder, f"ktx2_{n}.glb")
        command = [tools["cli"], KTX2_COMMANDS[own][0], at, out, *KTX2_COMMANDS[own][1:], "--pattern", f"{tag}_*", "--jobs", str(os.cpu_count() or 4)]
        eff = min(cap, int(resize)) if (cap and resize) else (cap or resize)
        run = subprocess.run(command + (["--resize", str(eff)] if eff else []), env={**os.environ, "PATH": tools["path"]},
                             stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if run.returncode or not os.path.isfile(out):
            raise RuntimeError(f"gltf-transform {own} failed: {(run.stderr or run.stdout).strip()[-600:]}")
        at = out
    done = Path(at).read_bytes()
    size = struct.unpack_from("<I", done, 12)[0]
    h = json.loads(done[20:20 + size])
    converted = {int(im["name"].rsplit("_", 1)[1]): view_bytes(h, done, 28 + size, im["bufferView"]) for im in h.get("images", [])}
    failed = [images[i].get("name", str(i)) for i in range(len(images)) if not converted.get(i, b"").startswith(KTX2_MAGIC)]
    if failed:      # the command line still exits with 0 when single textures fail
        raise RuntimeError(f"no KTX2 for {', '.join(failed[:6])}: {run.stderr.strip()[-600:]}")

    before, blob = sum(v["byteLength"] for v in views), bytearray()
    replaced = {image["bufferView"]: converted[i] for i, image in enumerate(images)}
    for i, v in enumerate(g["bufferViews"]):
        raw = replaced[i] if i in replaced else view_bytes(g, data, start, i)
        blob.extend(b"\0" * (-len(blob) % 8))
        v.update(byteOffset=len(blob), byteLength=len(raw))
        blob.extend(raw)
    for image in images:
        image["mimeType"] = "image/ktx2"
    for texture in g.get("textures", []):
        source = _texture_image(texture)
        texture.pop("source", None)
        others = {k: v for k, v in texture.get("extensions", {}).items() if k != "EXT_texture_webp"}
        texture["extensions"] = {**others, "KHR_texture_basisu": {"source": source}}
    for key in ("extensionsUsed", "extensionsRequired"):
        g[key] = [e for e in g.get(key, []) if e not in ("EXT_texture_webp", "KHR_texture_basisu")] + ["KHR_texture_basisu"]
    g["buffers"][0]["byteLength"] = len(blob)
    _write_glb(dst, g, blob)
    return before, sum(map(len, converted.values()))


# ------------------------------------------------------------------------------------------------ world data

WEB_DEM_N = 96
ST9_RECT = (-26.0, -14.5, 4.0, 9.0)             # walls of station9_hero.glb: x0, z0, x1, z1
FM_RECT = (-163.9, -322.5, -48.2, -162.3)       # bounds of v15_fred_meyer_hero.glb: store, roof deck and north lot
INNER_RADIUS_M = 440                            # the web client's switch-over radius between real houses and fallback boxes
INNER_MESH_RADIUS_M = 390                       # build_v4_pbr_world.py puts a house in buildings_inner_v4.glb up to this far out
LIMITS = {"buildings": (1000, 1100.0), "trees": (900, 950.0), "streetlights": (600, 1200.0), "businesses": (180, 950.0),
          "power_poles": (700, 1200.0), "signs_stop": (250, 1200.0), "signs_speed20": (120, 1200.0), "signs_streetname": (200, 1200.0),
          "bushes": (1200, 1200.0), "hedges_boxwood": (400, 1200.0), "fences_cedar": (500, 1200.0), "curb_bins": (200, 1200.0),
          "signal_gantries": (46, math.inf), "colliders": (12000, 1190.0)}
WEB_JSON_BUDGET = 750_000
PARKED_CAR_NAMES = (
    "ParkedCar_Subaru", "ParkedCar_Prius", "ParkedCar_CRV", "ParkedCar_Rivian",
    "ParkedCar_F150", "ParkedCar_ModelY", "ParkedCar_Cybertruck", "ParkedCar_Cybercab",
)
PARKED_CAR_MODELS, PARKED_CAR_PAINTS = len(PARKED_CAR_NAMES), 16    # CAR_NODES and PAINTS in portland_parking_lots.gd
COE_CIRCLE, COE_STATUE = (-51.27, -1755.21), (-53.05, -1742.76)     # portland_monuments_v15.gd
COE_GATES = ((-46.55, -974.0, 180, 0.22), (-63.45, -974.0, 0, 0.2), (-717.0, -1365.85, 90, 0.22), (-717.0, -1350.95, -90, 0.4),
             (-717.0, -1763.95, 90, 0.165), (-717.0, -1751.05, -90, 0.125))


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


def dem_height(dem, x, z):
    """Full-resolution ground height, as WorldData._sample_dem reads it."""
    nx, ny, h = dem["nx"], dem["ny"], dem["heights"]
    fx = min(max((x - dem["xmin"]) / (dem["xmax"] - dem["xmin"]) * (nx - 1), 0.0), nx - 1.001)
    fy = min(max((-z - dem["ymin"]) / (dem["ymax"] - dem["ymin"]) * (ny - 1), 0.0), ny - 1.001)
    i, j = int(fx), int(fy)
    tx, ty, a = fx - i, fy - j, j * nx + i
    return (h[a] * (1 - tx) + h[a + 1] * tx) * (1 - ty) + (h[a + nx] * (1 - tx) + h[a + nx + 1] * tx) * ty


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


def web_colliders(inst):
    """Footprints beyond the drawn stand-in boxes, so Engine 9 cannot drive through the outer houses.

    Flat [x, z, width, depth, yaw, ...] in decimetres and hundredths of a radian: 12,000 of them have to fit the JSON.
    """
    rows = [b for b in inst["building_obbs"] if b[2] * b[3] >= 30.0 and rect_distance(b[0], b[1], FM_RECT) > 0.0]
    drawn = {(round(b[0]), round(b[1])) for b in web_buildings(inst)}
    return [round(v * k) for b in closest(rows, "colliders") if (round(b[0]), round(b[1])) not in drawn
            for v, k in zip(b[:5], (10, 10, 10, 10, 100))]


def web_streetscape(inst):
    """[x, y, z, yaw] rows, with a scale as fifth number where desktop has one (multimesh_world.gd yaw_scale_tf)."""
    out = {}
    for key in ("signal_gantries", "power_poles", "signs_stop", "signs_speed20", "signs_streetname"):
        out[key] = [[num(x), num(y, 2), num(z), num(yaw, 2)] for x, y, z, yaw in (r[:4] for r in closest(inst[key], key, 0, 2))]
    for key in ("bushes", "hedges_boxwood", "fences_cedar"):
        out[key] = [[num(x), num(y, 2), num(z), num(yaw, 2), num(k, 2)] for x, y, z, yaw, k in closest(inst[key], key, 0, 2)]
    return out


def web_curb_bins(inst, dem, lanes):
    """One row [x, y, z, yaw] per house with its carts out, 0.9 m in front of the wall that faces the nearest street.

    The rule is that of portland_bins_and_dumpsters.gd, measured against the real street centrelines. The client stands
    a trash cart, a recycling cart and a glass crate on each row.
    """
    cells, walls = {}, [b[:5] for b in inst["building_obbs"] + inst["walkin_colliders"]]
    for b in walls:
        cells.setdefault((int(b[0] // 40), int(b[1] // 40)), []).append(b)
    segments = [(*a, *b) for t in lanes for a, b in zip(t["pts"], t["pts"][1:])]

    def nearest_street(x, z):
        best = (math.inf, 0.0, 0.0)
        for ax, az, bx, bz in segments:
            dx, dz = bx - ax, bz - az
            t = min(max(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz or 1.0), 0.0), 1.0)
            qx, qz = ax + dx * t - x, az + dz * t - z
            best = min(best, (math.hypot(qx, qz), qx, qz))
        return best

    def blocked(x, z):
        for i in range(int(x // 40) - 1, int(x // 40) + 2):
            for j in range(int(z // 40) - 1, int(z // 40) + 2):
                for bx, bz, w, d, yaw in cells.get((i, j), ()):
                    c, s, dx, dz = math.cos(yaw), math.sin(yaw), x - bx, z - bz
                    if abs(dx * c - dz * s) < w / 2 + 0.45 and abs(dx * s + dz * c) < d / 2 + 0.45:
                        return True
        return False

    out, (count, radius) = [], LIMITS["curb_bins"]
    for bx, bz, w, d, yaw in sorted(walls, key=lambda b: math.hypot(b[0], b[1])):
        if len(out) == count or math.hypot(bx, bz) > radius:
            break
        if not 34.0 <= w * d <= 420.0 or rect_distance(bx, bz, (-47.0, -37.0, 27.0, 22.0)) == 0.0 or rect_distance(bx, bz, FM_RECT) == 0.0:
            continue
        dist, qx, qz = nearest_street(bx, bz)
        if dist > 45.0:
            continue
        u, v = (math.cos(yaw), -math.sin(yaw)), (math.sin(yaw), math.cos(yaw))
        du, dv = u[0] * qx + u[1] * qz, v[0] * qx + v[1] * qz
        (nx, nz), depth, sign = (u, w / 2, du) if abs(du) >= abs(dv) else (v, d / 2, dv)
        nx, nz = (nx, nz) if sign >= 0 else (-nx, -nz)
        for slide in (0.0, 1.6, -1.6, 3.2, -3.2):
            x, z = bx + nx * (depth + 0.9) - nz * slide, bz + nz * (depth + 0.9) + nx * slide
            if nearest_street(x, z)[0] > 6.5 and not any(blocked(x - nz * a, z + nx * a) for a in (-0.76, 0.02, 0.76)):
                out.append([num(x), num(dem_height(dem, x, z), 2), num(z), num(math.atan2(-nx, -nz), 2)])
                break
    return out


def web_parking():
    """(cars, light poles) of v15_parking_lots.glb. They live in node extras, which the Blender export drops.

    Car: [x, y, z, yaw, slope x, slope z, model, paint]. The Fred Meyer hero brings its own lot, as in portland_parking_lots.gd.
    """
    src = GODOT / "assets_v4" / "v15_parking_lots.glb"
    if not src.is_file():
        return [], []
    g, data, _ = open_glb(src)
    data.close()
    info = json.loads(next(n["extras"]["parking_json"] for n in g["nodes"] if "parking_json" in n.get("extras", {})))
    name_to_idx = {nm: i for i, nm in enumerate(PARKED_CAR_NAMES)}
    cars = [[num(c[0]), num(c[1], 2), num(c[2]), num(c[3], 2), num(c[4], 3), num(c[5], 3),
             name_to_idx.get(str(c[7]), _hash(c[0], c[2]) % PARKED_CAR_MODELS) if len(c) > 7 else (_hash(c[0], c[2]) % PARKED_CAR_MODELS),
             zlib.crc32(f"{c[2]:.1f},{c[0]:.1f}".encode()) % PARKED_CAR_PAINTS]
            for c in info["cars"] if not c[6]]
    return cars, [[num(x), num(y, 2), num(z), num(yaw, 2)] for x, y, z, yaw, hero in info["poles"] if not hero]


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


HERO_WALK_RADIUS_M = 650.0
HERO_WALK_MAX_SURFACE_M = 760.0
WALK_MARKER_PREFIXES = ("FLOOR_", "RAMP_", "STAIR_", "STEP_", "SILL_")
ENTRY_RAMP_M = 1.35


def _glb_json(path):
    """Reads only the JSON chunk of a GLB file without loading the binary payload."""
    with open(path, "rb") as f:
        magic, _version, _length = struct.unpack("<4sII", f.read(12))
        size, kind = struct.unpack("<I4s", f.read(8))
        if magic != b"glTF" or kind != b"JSON":
            raise ValueError(f"{path} is not a valid GLB")
        return json.loads(f.read(size))


def _mat4_mul(a, b):
    """Column-major 4x4 matrix product a @ b (glTF convention)."""
    out = [0.0] * 16
    for col in range(4):
        c4 = col * 4
        b0, b1, b2, b3 = b[c4], b[c4 + 1], b[c4 + 2], b[c4 + 3]
        out[c4] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3
        out[c4 + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3
        out[c4 + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3
        out[c4 + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3
    return out


def _node_local_mat4(node):
    if "matrix" in node:
        return [float(v) for v in node["matrix"]]
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    qx, qy, qz, qw = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    x2, y2, z2 = qx + qx, qy + qy, qz + qz
    xx, xy, xz = qx * x2, qx * y2, qx * z2
    yy, yz, zz = qy * y2, qy * z2, qz * z2
    wx, wy, wz = qw * x2, qw * y2, qw * z2
    return [
        (1.0 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0.0,
        (xy - wz) * sy, (1.0 - (xx + zz)) * sy, (yz + wx) * sy, 0.0,
        (xz + wy) * sz, (yz - wx) * sz, (1.0 - (xx + yy)) * sz, 0.0,
        float(tx), float(ty), float(tz), 1.0,
    ]


def _gltf_world_matrices(g):
    nodes = g.get("nodes", [])
    n_count = len(nodes)
    has_parent = [False] * n_count
    for node in nodes:
        for ch in node.get("children", ()):
            if 0 <= ch < n_count:
                has_parent[ch] = True
    identity = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    world = [None] * n_count

    def visit(idx, parent_m):
        m = _mat4_mul(parent_m, _node_local_mat4(nodes[idx]))
        world[idx] = m
        for ch in nodes[idx].get("children", ()):
            if 0 <= ch < n_count:
                visit(ch, m)

    for i in range(n_count):
        if not has_parent[i]:
            visit(i, identity)
    return world


def _walk_surface_from_node(name, m, dem):
    """Extracts compact [cx, cz, hx, hz, yaw, topY, slopeX, slopeZ] from a marker empty's world matrix."""
    px, py, pz = m[12], m[13], m[14]
    vx, vy, vz = (m[0], m[1], m[2]), (m[4], m[5], m[6]), (m[8], m[9], m[10])
    sx = math.hypot(*vx)
    sy = math.hypot(*vy)
    sz = math.hypot(*vz)
    if sx < 0.05 or sy < 0.01 or sz < 0.05:
        return None
    ux = (vx[0] / sx, vx[1] / sx, vx[2] / sx)
    uy = (vy[0] / sy, vy[1] / sy, vy[2] / sy)
    uz = (vz[0] / sz, vz[1] / sz, vz[2] / sz)

    if name.startswith("SILL_"):
        uz_h = math.hypot(uz[0], uz[2])
        if uz_h < 0.1:
            return None
        ox, oz = uz[0] / uz_h, uz[2] / uz_h
        foot_x, foot_z = px + ox * ENTRY_RAMP_M, pz + oz * ENTRY_RAMP_M
        foot_y = dem_height(dem, foot_x, foot_z)
        rise = py - foot_y
        if rise < 0.02:
            return None
        cx = px + ox * (ENTRY_RAMP_M * 0.5)
        cz = pz + oz * (ENTRY_RAMP_M * 0.5)
        top_y = (py + foot_y) * 0.5
        hx, hz = sx * 0.5, ENTRY_RAMP_M * 0.5 + 0.06
        yaw = math.atan2(ox, oz)
        slope_x = -ox * (rise / ENTRY_RAMP_M)
        slope_z = -oz * (rise / ENTRY_RAMP_M)
    else:
        if uy[1] < 0.0:
            uy = (-uy[0], -uy[1], -uy[2])
        if uy[1] < 0.3:
            return None
        ux_h = math.hypot(ux[0], ux[2])
        uz_h = math.hypot(uz[0], uz[2])
        hx = 0.5 * sx * ux_h
        hz = 0.5 * sz * uz_h
        if hx < 0.04 or hz < 0.04:
            return None
        hy = 0.5 * sy
        cx = px + uy[0] * hy
        top_y = py + uy[1] * hy
        cz = pz + uy[2] * hy
        yaw = math.atan2(-ux[2], ux[0]) if ux_h >= uz_h else math.atan2(uz[0], uz[2])
        slope_x = -uy[0] / uy[1]
        slope_z = -uy[2] / uy[1]

    if abs(yaw) < 0.0005:
        yaw = 0.0
    if abs(slope_x) < 0.0005:
        slope_x = 0.0
    if abs(slope_z) < 0.0005:
        slope_z = 0.0
    return [num(cx, 2), num(cz, 2), num(hx, 2), num(hz, 2), num(yaw, 3), num(top_y, 2), num(slope_x, 3), num(slope_z, 3)]


def web_hero_walk_surfaces(assets, dem, z0):
    """Compact walkable FLOOR_/RAMP_/STAIR_/STEP_/SILL_ boxes for core nearby heroes (within 650 m of Station 9).

    Format: [cx, cz, hx, hz, yaw, topY, slopeX, slopeZ].
    """
    # Station 9 Floor 1 interior bay/living slab, Floor 2 crew quarters deck, and smooth stairwell ramp (main.gd)
    st9_ramp_rad = math.radians(48.0)
    st9_ramp_cos = math.cos(st9_ramp_rad)
    st9_ramp_slope = math.tan(st9_ramp_rad)
    surfaces = [
        [-11, -2.5, 15, 12, 0, num(z0 + 0.16, 2), 0, 0],
        [-12.2, 3.75, 13.1, 4.45, 0, num(z0 + 4.19, 2), 0, 0],
        [1.9, 5.2, 1.25, 3, 0, num(z0 + 4.19, 2), 0, 0],
        [1.2, 0.2, num(2.6 * st9_ramp_cos, 2), 0.7, 0, num(z0 + 2.15 + 0.10 / st9_ramp_cos, 2), num(st9_ramp_slope, 3), 0],
    ]
    for a in assets:
        if a["tier"] != "landmark" and a["id"] != "station9_hero":
            continue
        path = a["src"] if a["src"].is_file() else (a["dst"] if a["dst"].is_file() else None)
        if path is None:
            continue
        try:
            g = _glb_json(path)
        except (OSError, ValueError, struct.error):
            continue
        nodes = g.get("nodes", [])
        if not any(n.get("name", "").upper().startswith(WALK_MARKER_PREFIXES) for n in nodes):
            continue
        world = _gltf_world_matrices(g)
        hero_rows = []
        min_d = math.inf
        for i, n in enumerate(nodes):
            nm = n.get("name", "").upper()
            if not nm.startswith(WALK_MARKER_PREFIXES) or world[i] is None:
                continue
            row = _walk_surface_from_node(nm, world[i], dem)
            if row is None:
                continue
            d = math.hypot(row[0], row[1])
            if d < min_d:
                min_d = d
            hero_rows.append((d, row))
        if min_d <= HERO_WALK_RADIUS_M:
            for d, row in hero_rows:
                if d <= HERO_WALK_MAX_SURFACE_M:
                    surfaces.append(row)
    return surfaces


def hero_placements(z0, dem):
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
        # Parts modelled around their own origin. y is the ground at each spot, the client adds the part offsets.
        "coe_circle": at(COE_CIRCLE[0], dem_height(dem, *COE_CIRCLE), COE_CIRCLE[1], asset="v15_coe_circle_monument", statue=list(COE_STATUE),
                         gates=[[x, num(dem_height(dem, x, z) + lift, 2), z, yaw] for x, z, yaw, lift in COE_GATES]),
    }


def build_web_data(sha, now, assets, planned):
    names = ("sim_runtime.json", "sim_v4_instances.json", "portland_v15_businesses.json")
    missing = [n for n in names if not (DATA / n).is_file()]
    if missing:
        sys.exit(f"Missing in {DATA}: {', '.join(missing)}. The web world data cannot be built without them.")
    rt, inst, biz = (json.loads((DATA / n).read_text(encoding="utf-8")) for n in names)
    if len(rt["hydrants"]) != len(inst["hydrants_3d"]):
        print(f"  WARNING: {len(rt['hydrants'])} hydrants in sim_runtime.json but {len(inst['hydrants_3d'])} in sim_v4_instances.json")
    z0 = float(rt["st9_z0"])
    parked, lot_poles = web_parking()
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
        **web_streetscape(inst),
        "curb_bins": web_curb_bins(inst, rt["dem"], rt["traffic_lanes"]),
        "parked_cars": parked, "lot_poles": lot_poles,
        "colliders": web_colliders(inst),
        "hero_placements": hero_placements(z0, rt["dem"]),
        "inner_radius_m": INNER_RADIUS_M, "inner_mesh_radius_m": INNER_MESH_RADIUS_M,
        "hero_rects": hero_rects(assets, planned),
        "hero_walk_surfaces": web_hero_walk_surfaces(assets, rt["dem"], z0),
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
                                                       "traffic_lanes", "dispatch_targets", "street_names", "hero_rects", "hero_walk_surfaces",
                                                       "signal_gantries", "power_poles", "signs_stop", "signs_speed20", "signs_streetname", "bushes",
                                                       "hedges_boxwood", "fences_cedar", "curb_bins", "parked_cars", "lot_poles"))
    size = len(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
    print(f"  {counts}, {len(data['colliders']) // 5} outer colliders, DEM {data['dem']['nx']} x {data['dem']['ny']}, {size / 1000:.0f} KB")
    if size > WEB_JSON_BUDGET:
        print(f"  WARNING: the world data is over its {WEB_JSON_BUDGET / 1000:.0f} KB budget")
    if dry_run:
        print(f"  would write {WEB_JSON.relative_to(ROOT)}")
        return
    write_json(WEB_JSON, data)
    print(f"  wrote {WEB_JSON.relative_to(ROOT)} ({WEB_JSON.stat().st_size / 1024:.0f} KB)")


# ------------------------------------------------------------------------------------------------ motion clips

MOTION_FPS = 30
MOTION_GZIP_BUDGET = 150_000        # GitHub Pages serves JSON gzipped


def web_motion_clips():
    """npc_motion_clips.json at 30 frames per second and three decimals, with every clip and bone under its own name."""
    src = json.loads(MOTION_SRC.read_text(encoding="utf-8"))
    step, rest = divmod(src["fps"], MOTION_FPS)
    if rest or not step:
        raise ValueError(f"{MOTION_SRC.name} has {src['fps']} fps, which is no multiple of {MOTION_FPS}")
    bones, clips = src["skeleton"]["bone_order"], {}
    thin = lambda rows: [[num(v, 3) for v in row] for row in rows[::step]]
    for name, c in src["clips"].items():
        if set(c["bones"]) != set(bones) or any(len(rows) != c["num_frames"] for rows in (c["root_pos"], *c["bones"].values())):
            raise ValueError(f"motion clip {name} is incomplete")
        root = thin(c["root_pos"])
        clips[name] = {"name": name, "loop": c["loop"], "fps": MOTION_FPS, "num_frames": len(root), "duration_s": c["duration_s"],
                       "move_speed_mps": c["move_speed_mps"], "root_pos": root, "bones": {b: thin(c["bones"][b]) for b in bones}}
    if len(clips) != src["clip_count"]:
        raise ValueError(f"{MOTION_SRC.name} lists {src['clip_count']} clips but has {len(clips)}")
    return {"format_version": src["format_version"], "fps": MOTION_FPS, "coord_system": src["coord_system"],
            "rotation_format": src["rotation_format"], "skeleton": src["skeleton"], "clip_count": len(clips), "clips": clips}


def motion_targets():
    """docs/play/assets/, and wherever docs/play/src fetches the file from if that is another folder."""
    text = "".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted((PLAY / "src").glob("*.js")))
    found = re.findall(r"""["'`](?:\./)?((?:[\w-]+/)*)""" + re.escape(MOTION_WEB.name), text)
    return list(dict.fromkeys([MOTION_WEB, *(PLAY / folder / MOTION_WEB.name for folder in found)]))


def sync_motion(dry_run):
    """Writes the web motion clips. Returns their manifest row."""
    if not MOTION_SRC.is_file():
        print(f"  notice: {MOTION_SRC.relative_to(ROOT)} does not exist, keeping the published clips")
        try:
            return json.loads(MANIFEST.read_text(encoding="utf-8")).get("motion_clips")
        except (OSError, ValueError):
            return None
    data = web_motion_clips()
    raw = (json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()
    zipped = len(gzip.compress(raw, 6))
    print(f"  {len(data['clips'])} clips, {len(data['skeleton']['bone_order'])} bones, {sum(c['num_frames'] for c in data['clips'].values())} "
          f"frames at {MOTION_FPS} fps, {len(raw) / 1000:.0f} KB, {zipped / 1000:.0f} KB gzipped")
    if zipped > MOTION_GZIP_BUDGET:
        print(f"  WARNING: the motion clips are over their {MOTION_GZIP_BUDGET / 1000:.0f} KB gzip budget")
    for path in motion_targets():
        if not dry_run:
            write_json(path, data)
        print(f"  {'would write' if dry_run else 'wrote'} {path.relative_to(ROOT)}")
    return {"id": MOTION_WEB.stem, "file": MOTION_WEB.name, "bytes": len(raw), "gzip_bytes": zipped, "fps": MOTION_FPS, "clips": list(data["clips"])}


def update_manifest(motion, sha, now, dry_run):
    """After --data-only. The client keeps its stored world data until updated_at changes."""
    if not MANIFEST.is_file():
        return
    print(f"  {'would update' if dry_run else 'updated'} motion_clips and updated_at in {MANIFEST.relative_to(ROOT)}")
    if not dry_run:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        write_json(MANIFEST, {**manifest, "git_sha": sha, "updated_at": now, "motion_clips": motion}, indent=1)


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


def _join_static(bpy, groups):
    """Joins the meshes that merge_plan() listed. A name that is missing here fails the job: the plan no longer fits the file."""
    for names in groups:
        objects = [bpy.data.objects[name] for name in names]
        bpy.ops.object.select_all(action="DESELECT")
        for obj in objects:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = objects[0]
        if "FINISHED" not in bpy.ops.object.join():
            raise RuntimeError(f"could not join {', '.join(names[:6])}")


def _export(bpy, path, job, rigged):
    # Applying modifiers would bake the armature's pose into the mesh and drop the skin
    wanted = dict(
        export_format="GLB", export_yup=True, export_apply=not rigged, export_skins=True, export_animations=True,
        export_texcoords=True, export_normals=True, export_materials="EXPORT",
        # AUTO keeps PNG as PNG and JPEG as JPEG, which is what ktx2_textures() can read
        export_image_format="WEBP" if job["textures"] == "webp" else "AUTO", export_image_quality=job["webp_quality"], export_jpeg_quality=job["webp_quality"],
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


def _facade_source(bpy, job, folder):
    """Builds the uncompressed GLB of one facade tile and returns its path."""
    import numpy as np
    tile = plan_facade_tiles(job["facade_tile"])[0]

    def load_rgb(m, kind):
        path = extract_atlas(folder, m, kind)
        img = bpy.data.images.load(path)
        img.colorspace_settings.name = "Non-Color"          # the stored bytes, whatever the texture means
        w, h = img.size
        pixels = np.empty(w * h * img.channels, np.float32)
        img.pixels.foreach_get(pixels)
        rgb = (pixels.reshape(h, w, img.channels)[::-1, :, :3] * 255.0 + 0.5).astype(np.uint8)       # Blender counts rows from below
        bpy.data.images.remove(img)
        os.unlink(path)
        return rgb

    path = os.path.join(folder, f"{tile['id']}.glb")
    write_facade_glb(path, tile, compose_pages(np, tile, "albedo", load_rgb), compose_pages(np, tile, "normal", load_rgb))
    return path


def _run_job(bpy, job, folder, ktx2):
    bpy.ops.wm.read_factory_settings(use_empty=True)        # a reused scene breaks glTF materials in Blender 5.3
    if job.get("facade_tile"):
        job = {**job, "src": _facade_source(bpy, job, folder)}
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
    if job["join"]:     # last, because decimation judges each part by its own name and shape
        if rigged:
            raise RuntimeError("will not join the meshes of a rigged model")
        _join_static(bpy, job["join"])
    _shrink_images(bpy, job["max_tex_px"], folder)
    out = os.path.join(folder, "out.glb")
    _export(bpy, out, job, rigged)
    if job["textures"] != "webp":
        plain, out = out, os.path.join(folder, "out_ktx2.glb")
        ktx2_textures(plain, out, job["textures"].removeprefix("ktx2-"), ktx2, folder)
    os.makedirs(os.path.dirname(job["dst"]), exist_ok=True)
    shutil.copyfile(out, job["dst"] + ".tmp")
    os.replace(job["dst"] + ".tmp", job["dst"])
    a, b = os.path.getsize(job["src"]), os.path.getsize(job["dst"])
    print(f"  {os.path.basename(job['dst'])}: {a / 1e6:.2f} MB -> {b / 1e3:.0f} KB ({a / b:.1f}x), "
          f"{before} -> {sum(_tris(o.data) for o in bpy.data.objects if o.type == 'MESH')} tris", flush=True)


def blender_batch(path):
    import traceback
    import bpy
    batch = json.loads(Path(path).read_text())
    done = []
    for n, job in enumerate(batch["jobs"], 1):
        print(f"[{n}/{len(batch['jobs'])}] {os.path.basename(job['src'])}", flush=True)
        try:
            with tempfile.TemporaryDirectory(dir=batch["tmp"]) as folder:
                _run_job(bpy, job, folder, batch["ktx2"])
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
    ap.add_argument("--skip-ai-facades", action="store_true", help="do not build AI facade tiles, keep the published ones")
    ap.add_argument("--data-only", action="store_true", help="only the world data and motion clips: no GLBs or desktop app")
    ap.add_argument("--only", metavar="ID,ID", help="compress only these GLBs or facade tiles, e.g. to try one before the full run")
    ap.add_argument("--no-decimate", action="store_true", help="compress GLBs at full mesh detail")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    textures = ap.add_mutually_exclusive_group()
    textures.add_argument("--ktx2", action="store_true", help="KTX2 textures, or stop if that is not possible (default: KTX2 if possible)")
    textures.add_argument("--force-ktx2", action="store_true", help="KTX2 textures even if the page cannot read them yet")
    textures.add_argument("--no-ktx2", action="store_true", help="WebP textures")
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
        tiles = plan_facade_tiles()
        if not tiles:
            print(f"  notice: {FACADES_SRC.relative_to(ROOT)} does not exist, keeping the published facade tiles")
        if args.skip_glb:
            print("  compression skipped")
        else:
            ktx2 = choose_textures(args)
            for a in assets if ktx2 else ():
                a["textures"] = "ktx2-uastc" if a["id"] in UASTC_IDS else "ktx2-etc1s"
            for t in tiles if ktx2 else ():
                t["textures"] = "ktx2-etc1s"
            only = set(args.only.split(",")) if args.only else None
            unknown = (only or set()) - {x["id"] for x in assets + tiles}
            if unknown:
                sys.exit(f"--only: unknown id {', '.join(sorted(unknown))}")
            pick = lambda rows: [r for r in rows if only is None or r["id"] in only]
            failures += sync_glbs(pick(assets), [] if args.skip_ai_facades else pick(tiles), args.force, args.no_decimate, args.dry_run, ktx2)
            if tiles and not args.skip_ai_facades:
                purge_old_facade_tiles(tiles, args.dry_run)
    print("Motion clips")
    motion = sync_motion(args.dry_run)
    if args.data_only:
        update_manifest(motion, sha, now, args.dry_run)
    else:
        failures += write_manifest(assets, tiles, motion, sha, now, args.dry_run)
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
