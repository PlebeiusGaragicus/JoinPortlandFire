#!/usr/bin/env python3
"""Builds the standalone, downloadable macOS (Apple Silicon) release of Station 9 Simulator.

    python3 scripts/build_macos_release.py --dry-run                 size and readiness report; starts no Godot
    python3 scripts/build_macos_release.py --version v17.0           build, verify and package the .dmg
    python3 scripts/build_macos_release.py --version v17.0 --publish ...and create the GitHub Release

The build never runs in godot_sim/. It works on a copy in /tmp/station9_macos_stage made of APFS clones, which take no
disk space and share nothing writable with the originals. The copy leaves out orphaned import cache files and everything
the export preset excludes, so an open editor, and the full-resolution textures, are left alone.

A GitHub Release asset has to stay under 2 GiB. When the .dmg would not, or with --compact-pck, the top mip levels of
large textures are cut off in the copy. A .ctex already holds every smaller mip, so this needs no re-encoding.
Python 3.9+ and macOS only; `zstd` (Homebrew) is used for the texture reference audit when it is installed.
"""
from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import os
import plistlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import threading
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "godot_sim"
PRESET_NAME = "macOS (Apple Silicon)"
APP_NAME = "Station 9 Simulator"
GODOT = Path("/Applications/Godot.app/Contents/MacOS/Godot")
TEMPLATE = Path.home() / "Library/Application Support/Godot/export_templates/4.8.stable/macos.zip"
TEMPLATE_BINARY = "macos_template.app/Contents/MacOS/godot_macos_release.arm64"
TEMPLATE_ICON = "macos_template.app/Contents/Resources/icon.icns"
DOCK_ICON = ROOT / f"{APP_NAME}.app/Contents/Resources/AppIcon.icns"       # from build_macos_dock_app.py
OVERRIDES = ROOT / "data/building_overrides"

OUT = Path("/tmp/Station9Release")
STAGE = Path("/tmp/station9_macos_stage")
STAGE_MARKER = ".station9_macos_stage"

GITHUB_LIMIT = 2_147_483_648        # GitHub: each asset must be under 2 GiB
DMG_LIMIT = 2_000_000_000           # what we accept, a margin below that
COMPACT_STEPS = (1024, 512)         # largest texture side, tried in this order when the .dmg is too big

ARM64_FEATURES = {"etc2", "astc"}   # the texture variants Godot packs for macOS arm64; s3tc/bptc is for x86_64
RESOURCE_EXT = {".gd", ".gdshader", ".gdshaderinc", ".tscn", ".scn", ".tres", ".res", ".json"}
REQUIRED = ("scenes/boot_splash.tscn", "scenes/main.tscn", "scripts/main.gd", "assets_v4/npc_motion_clips.json",
            "data/sim_runtime.json", "data/sim_v4_instances.json", "data/interior_floorplans.json")


class BuildError(Exception):
    pass


def gb(n):
    return f"{n / 1e9:6.3f} GB"


def head(title):
    print(f"\n== {title}", flush=True)


def ok(text):
    print(f"  ok    {text}", flush=True)


def note(text):
    print(f"  note  {text}", flush=True)


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)


def must(cmd, what):
    r = run(cmd)
    if r.returncode:
        raise BuildError(f"{what} failed ({r.returncode}):\n{r.stdout[-3000:]}")
    return r.stdout


# ------------------------------------------------------------------------------------------ export_presets.cfg

def find_preset(text, name=PRESET_NAME):
    """(index, {option: value}) of a preset. Strings are unquoted, everything else stays as written."""
    section, sections = "", {}
    for line in text.splitlines():
        m = re.match(r"\[(preset\.\d+(?:\.options)?)\]$", line.strip())
        if m:
            section = m[1]
            sections[section] = {}
        elif section and "=" in line:
            key, value = line.split("=", 1)
            sections[section][key] = value[1:-1] if value[:1] == '"' and value[-1:] == '"' else value
    for sec, values in sections.items():
        if not sec.endswith(".options") and values.get("name") == name:
            return int(sec.split(".")[1]), {**values, **sections.get(sec + ".options", {})}
    raise BuildError(f"export_presets.cfg has no preset named {name!r}")


def set_option(text, index, key, value):
    start = text.index(f"[preset.{index}.options]")
    end = text.find("\n[preset.", start)
    end = len(text) if end < 0 else end
    body, n = re.subn(rf"(?m)^{re.escape(key)}=.*$", lambda _: f'{key}="{value}"', text[start:end])
    if n != 1:
        raise BuildError(f"{key} is not in [preset.{index}.options]")
    return text[:start] + body + text[end:]


def check_preset(p):
    want = {"platform": "macOS", "export_filter": "exclude", "binary_format/architecture": "arm64",
            "codesign/codesign": "1", "notarization/notarization": "0"}
    wrong = [f"{k}={p.get(k)!r}, expected {v!r}" for k, v in want.items() if p.get(k) != v]
    if not p.get("privacy/microphone_usage_description"):
        wrong.append("privacy/microphone_usage_description is empty")
    if wrong:
        raise BuildError("the macOS preset is wrong: " + "; ".join(wrong))


def matcher(filters):
    """Godot's export filters: comma separated, case-insensitive, and * also crosses folders."""
    pats = [f.strip() for f in filters.split(",") if f.strip()]
    if not pats:
        return lambda path: False
    rx = re.compile("|".join("(?:%s)" % re.escape(p).replace(r"\*", ".*").replace(r"\?", ".") for p in pats), re.I)
    return lambda path: rx.fullmatch(path) is not None


# ------------------------------------------------------------------------------------------ what gets exported

class Inventory:
    """What an export of `project` with this preset packs."""

    def __init__(self, project, preset):
        self.project = project
        self.excluded = matcher(preset["exclude_filter"])
        included = matcher(preset["include_filter"])
        self.payload = {}                   # packed file -> size, paths relative to the project
        self.source_of = {}                 # packed file -> the asset it was imported from
        self.sources = set()                # assets and resources that are part of the export
        self.scenes = {}                    # source .glb -> imported .scn
        self.keep = set()                   # import cache files of exported assets, all variants
        self.referenced = set()             # import cache files of any asset
        self.left_out = Counter()           # excluded filter group -> bytes for arm64
        self.other_arch = 0                 # s3tc/bptc variants of exported textures
        self.missing = []
        self.reimport = []
        for folder, dirs, files in os.walk(project):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(folder) / d / ".gdignore").exists())
            names = set(files)
            for f in sorted(files):
                rel = os.path.relpath(os.path.join(folder, f), project)
                if f.endswith(".import"):
                    self._imported(rel, f[:-7] in names)
                elif f + ".import" not in names and (Path(f).suffix in RESOURCE_EXT or included(rel)):
                    if not self.excluded(rel):
                        self.sources.add(rel)
                        self.payload[rel] = (project / rel).stat().st_size
        self.orphans = self.orphan_count = self.cache_total = 0
        for e in os.scandir(project / ".godot/imported"):
            size = e.stat().st_size
            self.cache_total += size
            if f".godot/imported/{e.name}" not in self.referenced:
                self.orphans += size
                self.orphan_count += 1

    def _imported(self, rel, has_source):
        text = (self.project / rel).read_text()
        src = rel[:-7]
        paths = re.findall(r'^path(?:\.(\w+))?="res://([^"]+)"', text, re.M)
        m = re.search(r"^dest_files=\[(.*)\]", text, re.M)
        dests = re.findall(r'"res://([^"]+)"', m[1]) if m else []
        cache = {p for _, p in paths} | set(dests)
        for p in list(cache):               # X.png-<md5>.etc2.ctex -> X.png-<md5>.md5
            cache.add(re.sub(r"(-[0-9a-f]{32})\..*$", r"\1.md5", p))
        self.referenced |= cache
        if not has_source:                  # the asset is gone; Godot drops the .import file
            return
        sizes = {}
        for feature, p in paths:
            f = self.project / p
            if not f.exists():
                if not self.excluded(src):
                    self.missing.append(p)
                continue
            if not feature or feature in ARM64_FEATURES:
                sizes[p] = f.stat().st_size
            elif not self.excluded(src):
                self.other_arch += f.stat().st_size
        if self.excluded(src):
            self.left_out["/".join(src.split("/")[:2]) if src.startswith("textures/") else src.split("/")[0]] += \
                sum(sizes.values())
            return
        self.sources.add(src)
        self.keep |= cache
        self.payload.update(sizes)
        self.source_of.update(dict.fromkeys(sizes, src))
        self.payload[rel] = len(text.split("[deps]")[0])        # only the [remap] part is packed
        if 'importer="scene"' in text and sizes:
            self.scenes[src] = next(iter(sizes))
        md5 = next((self.project / p for p in cache if p.endswith(".md5")), None)
        source = self.project / src
        if md5 and md5.exists() and source.stat().st_mtime > md5.stat().st_mtime:
            if hashlib.md5(source.read_bytes()).hexdigest() not in md5.read_text():
                self.reimport.append(src)

    def total(self):
        return sum(self.payload.values())

    def groups(self):
        out = Counter()
        for p, size in self.payload.items():
            src = self.source_of.get(p, p)
            kind = {".ctex": "textures", ".scn": "scenes"}.get(Path(p).suffix, "other")
            out[f"{src.split('/')[0]} {kind}" if p in self.source_of else "scripts, shaders, JSON, remaps"] += size
        return out


def read_scn(path):
    """The bytes of an imported scene. Godot writes them in zstd blocks; zstd decodes those as one stream."""
    data = path.read_bytes()
    if data[:4] != b"RSCC":
        return data
    mode, block, total = struct.unpack_from("<III", data, 4)
    if mode != 2:
        raise BuildError(f"{path.name}: unexpected compression mode {mode}")
    sizes = struct.unpack_from(f"<{total // block + 1}I", data, 16)
    start = 16 + 4 * len(sizes)
    return subprocess.run(["zstd", "-dc"], input=data[start:start + sum(sizes)], stdout=subprocess.PIPE, check=True).stdout


def audit_references(inv):
    """Stops the build if an exported scene uses a file the preset excludes: it would show up untextured."""
    if not shutil.which("zstd"):
        note("zstd is not installed: skipped the check that no exported scene uses an excluded texture")
        return
    refs = set()
    broken = defaultdict(set)
    for src, scn in inv.scenes.items():
        for m in re.findall(rb"res://([ -~]+?\.(?:png|jpe?g|hdr|exr|webp|tres|res|material|gdshader|glb))", read_scn(inv.project / scn)):
            ref = m.decode()
            refs.add(ref)
            if ref not in inv.sources:
                broken[ref].add(src)
    sidecars = {s for s in inv.sources if re.fullmatch(r"assets_v4/.*\.(png|jpe?g)", s)}
    if broken:
        ref, users = next(iter(broken.items()))
        raise BuildError(f"{len(broken)} files used by exported scenes are not exported, e.g. {ref} (used by {sorted(users)[0]}). "
                         "Fix exclude_filter in the macOS preset.")
    ok(f"{len(inv.scenes)} imported scenes use {len(refs)} files, and all of them are exported")
    note(f"{len(sidecars & refs)} of the {len(sidecars)} assets_v4/*.png|jpg are used by scenes, so the preset must not exclude them")


# ------------------------------------------------------------------------------------------ .ctex mip trimming

CTEX = struct.Struct("<4sIIIIi12xIHHII")      # magic, version, w, h, flags, mip limit, format kind, w, h, mips, format


def _level_blocks(w, h):
    return ((w + 3) // 4) * ((h + 3) // 4)


def plan_trim(head_bytes, size, max_side, read_u32):
    """(levels to drop, bytes to drop, header fields) for a .ctex, or None if it cannot or need not shrink."""
    f = CTEX.unpack_from(head_bytes)
    kind, w, h, mips = f[6], f[7], f[8], f[9]
    if f[0] != b"GST2" or not mips or max(w, h) <= max_side:
        return None
    pos, drop, unit = CTEX.size, 0, 0
    if kind == 0:                               # VRAM compressed: 8 or 16 bytes per 4x4 block, all levels in a row
        blocks, a, b = 0, w, h
        for _ in range(mips + 1):
            blocks += _level_blocks(a, b)
            a, b = max(1, a >> 1), max(1, b >> 1)
        unit = (size - pos) / blocks
        if unit not in (8, 16):
            return None
    elif kind not in (1, 2):                    # PNG / WebP: every level is a length and a blob
        return None
    while max(w, h) > max_side and mips - drop > 0:
        if kind == 0 and ((w >> 1) % 4 or (h >> 1) % 4):
            break                               # the base level of a block format has to stay a multiple of 4
        pos += int(_level_blocks(w, h) * unit) if kind == 0 else 4 + read_u32(pos)
        w, h, drop = max(1, w >> 1), max(1, h >> 1), drop + 1
    return (drop, pos - CTEX.size, f, w, h) if drop else None


def trim_savings(inv, max_side):
    saved = count = 0
    for p, size in inv.payload.items():
        if p.endswith(".ctex"):
            with open(inv.project / p, "rb") as fh:
                def u32(pos):
                    fh.seek(pos)
                    return struct.unpack("<I", fh.read(4))[0]
                plan = plan_trim(fh.read(CTEX.size), size, max_side, u32)
            if plan:
                saved += plan[1]
                count += 1
    return saved, count


def trim_ctex(path, max_side):
    data = path.read_bytes()
    plan = plan_trim(data, len(data), max_side, lambda pos: struct.unpack_from("<I", data, pos)[0])
    if not plan:
        return 0
    drop, cut, f, w, h = plan
    header = CTEX.pack(f[0], f[1], max(1, f[2] >> drop), max(1, f[3] >> drop), f[4], f[5], f[6], w, h, f[9] - drop, f[10])
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(header + data[CTEX.size + cut:])
    os.replace(tmp, path)
    return cut


def compact_stage(project, inv, max_side):
    """Trims textures in the staged copy, and updates their .md5 files so Godot does not import them again."""
    if not (STAGE / STAGE_MARKER).exists() or STAGE.resolve() not in project.resolve().parents:
        raise BuildError(f"refusing to trim textures outside {STAGE}")
    saved = count = 0
    for p in sorted(p for p in inv.payload if p.endswith(".ctex")):
        cut = trim_ctex(project / p, max_side)
        if not cut:
            continue
        saved += cut
        count += 1
        text = (project / (inv.source_of[p] + ".import")).read_text()
        dests = re.findall(r'"res://([^"]+)"', re.search(r"^dest_files=\[(.*)\]", text, re.M)[1])
        md5_file = project / re.sub(r"(-[0-9a-f]{32})\..*$", r"\1.md5", p)
        digest = hashlib.md5()
        for d in dests:
            digest.update((project / d).read_bytes())
        md5_file.write_text(re.sub(r'dest_md5="[0-9a-f]*"', f'dest_md5="{digest.hexdigest()}"', md5_file.read_text()))
    ok(f"{count} textures trimmed to {max_side} px, {gb(saved).strip()} less (only in {STAGE})")


# ------------------------------------------------------------------------------------------ size estimate

def measure_lzfse(inv):
    """Compressed size of the payload and the engine with LZFSE in 1 MiB blocks, close to what a ULFO image does."""
    tool = subprocess.Popen(["/usr/bin/compression_tool", "-encode", "-A", "lzfse", "-b", "1m"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    size = [0]

    def drain():
        for chunk in iter(lambda: tool.stdout.read(1 << 20), b""):
            size[0] += len(chunk)
    reader = threading.Thread(target=drain)
    reader.start()
    with zipfile.ZipFile(TEMPLATE) as z, z.open(TEMPLATE_BINARY) as engine:
        shutil.copyfileobj(engine, tool.stdin, 1 << 20)
    for p in sorted(inv.payload):
        with open(inv.project / p, "rb") as fh:
            shutil.copyfileobj(fh, tool.stdin, 1 << 20)
    tool.stdin.close()
    reader.join()
    if tool.wait():
        raise BuildError("compression_tool failed")
    return size[0]


def check_template():
    if not TEMPLATE.exists():
        raise BuildError(f"the Godot 4.8 macOS export template is missing: {TEMPLATE}")
    with zipfile.ZipFile(TEMPLATE) as z:
        if TEMPLATE_BINARY not in z.namelist():
            raise BuildError(f"{TEMPLATE} has no {TEMPLATE_BINARY}")
        ok(f"export template {TEMPLATE.stat().st_size / 1e6:.1f} MB, with a native arm64 release binary")
        return z.getinfo(TEMPLATE_BINARY).file_size


def report(inv, engine):
    head("Import cache (godot_sim/.godot/imported)")
    print(f"  {gb(inv.cache_total)}  total")
    print(f"  {gb(inv.orphans)}  orphans no .import file points to ({inv.orphan_count} files): never exported")
    for name, size in inv.left_out.most_common():
        print(f"  {gb(size)}  {name}: excluded by the preset")
    print(f"  {gb(inv.other_arch)}  s3tc/bptc variants of exported textures: for x86_64 only")
    head("Runtime payload (.pck)")
    for name, size in inv.groups().most_common():
        print(f"  {gb(size)}  {name}")
    pck = inv.total() + 160 * len(inv.payload)          # directory entry and alignment
    print(f"  {gb(pck)}  .pck, {len(inv.payload)} files ({pck:,} bytes, before new imports)")
    print(f"  {gb(pck + engine)}  .app with the arm64 engine")
    if inv.missing:
        note(f"{len(inv.missing)} import results are missing; Godot creates them in the staged copy, e.g. {inv.missing[0]}")
    if inv.reimport:
        note(f"{len(inv.reimport)} assets changed since their import and are imported again in the staged copy, e.g. {inv.reimport[0]}")
    return pck


def dry_run(args, inv, engine):
    pck = report(inv, engine)
    head("Download size (.dmg, ULFO / LZFSE)")
    dmg = measure_lzfse(inv)
    print(f"  {gb(dmg)}  measured by compressing the real payload ({dmg:,} bytes, {dmg / (pck + engine):.0%} of the .app)")
    print(f"  {gb(DMG_LIMIT)}  limit of this script;  {gb(GITHUB_LIMIT).strip()} is GitHub's")
    head("Texture trimming (--compact-pck), in the staged copy only")
    for side in COMPACT_STEPS:
        saved, count = trim_savings(inv, side)
        print(f"  max {side:4} px: {count:4} textures, .pck {gb(pck - saved).strip()}, .dmg about {gb(dmg * (1 - saved / (pck + engine))).strip()}")
    head("Verdict")
    if dmg < DMG_LIMIT:
        print(f"  FITS: about {gb(dmg).strip()}, {gb(GITHUB_LIMIT - dmg).strip()} below GitHub's limit. No trimming needed: "
              "textures ship as they are imported now.")
        if args.compact_pck:
            print(f"  --compact-pck was given, so the build would still trim to {args.max_texture} px.")
    else:
        print("  TOO BIG as it is: the build will trim textures in the staged copy until the .dmg fits.")
    print("  This is an estimate. The build checks the finished .dmg.")


# ------------------------------------------------------------------------------------------ staging

_libc = ctypes.CDLL(None, use_errno=True)


def clone(src, dst):
    """An APFS copy-on-write clone, or a plain copy where that is not possible."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if _libc.clonefile(os.fsencode(src), os.fsencode(dst), 0) == 0:
        return
    err = ctypes.get_errno()
    if err not in (errno.EXDEV, errno.ENOTSUP):
        raise OSError(err, os.strerror(err), str(dst))
    shutil.copy2(src, dst)


def remove_stage():
    if STAGE.is_symlink() or STAGE.exists():
        if STAGE.is_symlink() or not (STAGE / STAGE_MARKER).exists():
            raise BuildError(f"{STAGE} was not made by this script; move it away first")
        shutil.rmtree(STAGE)


def make_stage(inv, preset_text, index, short):
    remove_stage()
    STAGE.mkdir()
    (STAGE / STAGE_MARKER).touch()
    dst = STAGE / "godot_sim"
    for folder, dirs, files in os.walk(PROJECT):
        dirs[:] = [d for d in dirs if d != ".godot"]
        for f in files:
            rel = os.path.relpath(os.path.join(folder, f), PROJECT)
            if f != ".DS_Store" and not inv.excluded(rel[:-7] if f.endswith(".import") else rel):
                clone(PROJECT / rel, dst / rel)
    for rel in inv.keep:
        if (PROJECT / rel).exists():
            clone(PROJECT / rel, dst / rel)
    for rel in (".godot/.gdignore", ".godot/uid_cache.bin", ".godot/global_script_class_cache.cfg",
                ".godot/editor/filesystem_cache10"):
        if (PROJECT / rel).exists():
            clone(PROJECT / rel, dst / rel)

    # Scripts look for these in ../data first, which an app does not have, and then in res://data/building_overrides
    names = set()
    for gd in (PROJECT / "scripts").glob("*.gd"):
        names.update(re.findall(r'"(\w+-\w+-B\d+)"', gd.read_text()))
    overrides = [n for n in sorted(names) if (OVERRIDES / f"{n}.json").exists()]
    for n in overrides:
        clone(OVERRIDES / f"{n}.json", dst / f"data/building_overrides/{n}.json")

    text = set_option(preset_text, index, "application/short_version", short)
    text = set_option(text, index, "application/version", short.split(".")[0])
    if DOCK_ICON.exists():
        clone(DOCK_ICON, dst / "release_icon.icns")
        text = set_option(text, index, "application/icon", "res://release_icon.icns")
    else:
        clone(ROOT / "docs/icon-512.png", STAGE / "docs/icon-512.png")      # the preset's ../docs/icon-512.png
    presets = dst / "export_presets.cfg"
    presets.unlink()
    presets.write_text(text)
    ok(f"staged project in {dst} ({len(overrides)} building overrides added)")
    return dst


# ------------------------------------------------------------------------------------------ Godot

def godot(project, log_name, *args):
    log = OUT / log_name
    print(f"  ...   Godot {' '.join(shlex.quote(str(a)) for a in args)}  (log: {log})", flush=True)
    with open(log, "w") as fh:
        code = subprocess.run([str(GODOT), "--headless", "--path", str(project), *map(str, args)],
                              stdout=fh, stderr=subprocess.STDOUT, timeout=3 * 3600).returncode
    lines = log.read_text(errors="replace").splitlines()
    errors = [l.strip() for l in lines if re.match(r"\s*(SCRIPT )?ERROR:|\s*Parse Error", l)]
    if code:
        raise BuildError(f"Godot exited with {code}, see {log}\n  " + "\n  ".join(errors[-15:] or lines[-15:]))
    if errors:
        note(f"Godot reported {len(errors)} errors in {log}; the first: {errors[0][:200]}")


def export_app(project):
    app = OUT / f"{APP_NAME}.app"
    if app.exists():
        shutil.rmtree(app)
    godot(project, "godot_export.log", "--export-release", PRESET_NAME, app)
    if not app.is_dir():
        raise BuildError(f"Godot made no {app}; see {OUT / 'godot_export.log'}")
    return app


# ------------------------------------------------------------------------------------------ verification

def read_pck(path):
    """{file: size} from a .pck directory, or None for a format newer than this parser."""
    with open(path, "rb") as fh:
        magic, version, _, _, _, flags, _ = struct.unpack("<4s5IQ", fh.read(32))
        if magic != b"GDPC":
            raise BuildError(f"{path.name} is not a Godot .pck")
        if version not in (2, 3) or flags & 1:
            return None
        if version == 3:
            fh.seek(struct.unpack("<Q", fh.read(8))[0])
        else:
            fh.seek(32 + 64)
        files = {}
        for _ in range(struct.unpack("<I", fh.read(4))[0]):
            n = struct.unpack("<I", fh.read(4))[0]
            name = fh.read(n).rstrip(b"\0").decode()
            files[name[6:] if name.startswith("res://") else name] = struct.unpack("<QQ16xI", fh.read(36))[1]
        return files


def verify_pck(pck, inv):
    files = read_pck(pck)
    if files is None:
        note(f"{pck.name} uses a pack format this script cannot read: contents NOT checked")
        return
    lost = [p for p in inv.payload if p in inv.source_of and files.get(p) != inv.payload[p]]
    for r in REQUIRED:
        if not any(n in files for n in (r, r + ".remap", r + "c")):
            lost.append(r)
    extra = [f for f in files if inv.excluded(re.sub(r"\.(import|remap)$", "", f))]
    if lost or extra:
        raise BuildError(f".pck contents are wrong: {len(lost)} missing or different {lost[:3]}, {len(extra)} should be excluded {extra[:3]}")
    ok(f".pck holds all {len(inv.source_of)} imported scenes, textures and sounds, and nothing excluded ({len(files)} files)")


def verify_app(app, inv, short, bundle_id):
    plist = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    for key, want in {"CFBundleIdentifier": bundle_id, "CFBundleShortVersionString": short}.items():
        if plist.get(key) != want:
            raise BuildError(f"Info.plist {key} is {plist.get(key)!r}, expected {want!r}")
    if not plist.get("NSMicrophoneUsageDescription"):
        raise BuildError("Info.plist has no NSMicrophoneUsageDescription: macOS would kill the app when it opens the microphone")
    # Godot names both after the project, not after the .app, and the engine looks for a .pck named like its executable
    exe = app / "Contents/MacOS" / plist["CFBundleExecutable"]
    pck = app / "Contents/Resources" / f"{exe.name}.pck"
    if not exe.is_file() or not os.access(exe, os.X_OK):
        raise BuildError(f"no executable at {exe}")
    if not pck.is_file():
        raise BuildError(f"no game data at {pck}")
    archs = must(["/usr/bin/lipo", "-archs", exe], "lipo").split()
    if archs != ["arm64"]:
        raise BuildError(f"the executable is built for {archs}, expected arm64")
    ok(f"Info.plist, arm64 executable and {pck.name} ({gb(pck.stat().st_size).strip()})")
    icon = app / "Contents/Resources" / plist.get("CFBundleIconFile", "")
    with zipfile.ZipFile(TEMPLATE) as z:
        if not icon.is_file() or icon.read_bytes() == z.read(TEMPLATE_ICON):
            raise BuildError("the app has no icon of its own")
    ok("app icon")
    verify_pck(pck, inv)
    r = run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app])
    if r.returncode:
        note(f"Godot's own signature does not verify ({r.stdout.strip()[:200]}); signing again with codesign")
        must(["/usr/bin/codesign", "--force", "--sign", "-", "--preserve-metadata=entitlements", app], "codesign")
        must(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], "codesign --verify")
    ok("ad-hoc code signature is valid")


def make_dmg(app, dmg):
    root = STAGE / "dmg"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir()
    must(["/bin/cp", "-cR", app, root / app.name], "copying the app")
    (root / "Applications").symlink_to("/Applications")
    must(["/usr/bin/hdiutil", "create", "-volname", APP_NAME, "-srcfolder", root, "-fs", "HFS+", "-ov", "-format", "ULFO", dmg],
         "hdiutil create")
    shutil.rmtree(root)
    return dmg.stat().st_size


def verify_dmg(dmg, app_name):
    must(["/usr/bin/hdiutil", "verify", dmg], "hdiutil verify")
    r = subprocess.run(["/usr/bin/hdiutil", "attach", "-plist", "-readonly", "-nobrowse", "-noautoopen", "-mountrandom", "/tmp", str(dmg)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        raise BuildError(f"the disk image does not mount: {r.stderr.decode().strip()}")
    mount = next(Path(e["mount-point"]) for e in plistlib.loads(r.stdout)["system-entities"] if "mount-point" in e)
    try:
        if os.readlink(mount / "Applications") != "/Applications":
            raise BuildError("the disk image has no /Applications link")
        must(["/usr/bin/codesign", "--verify", "--deep", "--strict", mount / app_name], "codesign --verify inside the disk image")
    finally:
        if run(["/usr/bin/hdiutil", "detach", mount]).returncode:
            run(["/usr/bin/hdiutil", "detach", "-force", mount])
    ok("disk image checksum, mount, /Applications link and the signature inside")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------ release

def github_repo():
    url = run(["git", "-C", ROOT, "remote", "get-url", "origin"]).stdout.strip()
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?$", url)
    return m[1] if m else None


def release(dmg, tag, min_macos, publish):
    size, digest = dmg.stat().st_size, sha256(dmg)
    notes = OUT / f"release-notes-{tag}.md"
    notes.write_text(f"""Standalone macOS app for Apple Silicon (M1 or later, macOS {min_macos} or later). Nothing else to install.

1. Download `{dmg.name}` ({size / 1e9:.2f} GB), open it, and drag **{APP_NAME}** to **Applications**.
2. Open it once. macOS blocks it, because the app is not notarized by Apple.
3. Go to **System Settings > Privacy & Security**, scroll down, and click **Open Anyway**. This is needed only once.

SHA-256: `{digest}`
""")
    repo = github_repo()
    cmd = ["gh", "release", "create", tag, str(dmg), *(["--repo", repo] if repo else []),
           "--title", f"{APP_NAME} {tag} (macOS, Apple Silicon)", "--notes-file", str(notes)]
    head("Ready to publish")
    print(f"  file     {dmg}\n  size     {size:,} bytes ({size / 1e9:.3f} GB, {size / GITHUB_LIMIT:.0%} of GitHub's limit)\n  sha256   {digest}")
    if repo:
        print(f"  download https://github.com/{repo}/releases/download/{tag}/{dmg.name}")
    print(f"\n  {' '.join(shlex.quote(c) for c in cmd)}\n")
    note(f"if the tag {tag} does not exist yet, GitHub puts it on the last pushed commit: push this version's source first")
    if publish:
        if subprocess.run(cmd).returncode:
            raise BuildError("gh release create failed")
        ok("published")
    else:
        note("not published; run the command above, or add --publish")


def build(args, inv, preset_text, index, preset):
    short = args.version.lstrip("v")
    dmg = OUT / f"Station-9-Simulator-v{short}-macOS-arm64.dmg"
    if not GODOT.exists():
        raise BuildError(f"Godot is not installed at {GODOT}")
    engine = must([GODOT, "--version"], "godot --version").strip().splitlines()[-1]
    if not engine.startswith("4.8.stable"):
        raise BuildError(f"Godot is {engine}, but the export template is for 4.8.stable")
    OUT.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(OUT).free
    if free < 4 * inv.total():
        raise BuildError(f"only {gb(free).strip()} free in {OUT}, about {gb(4 * inv.total()).strip()} needed")
    dmg.unlink(missing_ok=True)             # so that a failed build leaves no old image to publish by mistake

    head("Stage")
    project = make_stage(inv, preset_text, index, short)
    godot(project, "godot_import.log", "--import")
    staged = Inventory(project, preset)
    if staged.missing:
        raise BuildError(f"Godot did not import {len(staged.missing)} files, e.g. {staged.missing[0]}; see {OUT / 'godot_import.log'}")
    audit_references(staged)

    steps = [args.max_texture] if args.compact_pck else [None]
    steps += [s for s in COMPACT_STEPS if steps[0] is None or s < steps[0]]
    for side in steps:
        head("Export" if side is None else f"Export with textures up to {side} px")
        if side is not None:
            compact_stage(project, staged, side)
            staged = Inventory(project, preset)
        app = export_app(project)
        verify_app(app, staged, short, preset["application/bundle_identifier"])
        head("Disk image")
        size = make_dmg(app, dmg)
        if size < DMG_LIMIT:
            break
        note(f"{dmg.name} is {size:,} bytes, over the limit of {DMG_LIMIT:,}")
        dmg.unlink()
    else:
        raise BuildError("the disk image is still too big with the smallest textures")
    verify_dmg(dmg, app.name)
    ok(f"{size:,} bytes, under {DMG_LIMIT:,}")
    if not args.keep_stage:
        remove_stage()
    release(dmg, f"v{short}", preset.get("application/min_macos_version_arm64", "13.0"), args.publish)


def main():
    ap = argparse.ArgumentParser(description="Build the standalone macOS (Apple Silicon) release.")
    ap.add_argument("--version", default="v17.0", help="release tag, such as v17.0")
    ap.add_argument("--dry-run", action="store_true", help="report sizes and readiness only; does not start Godot")
    ap.add_argument("--compact-pck", action="store_true", help="trim large textures in the staged copy even if the .dmg would fit")
    ap.add_argument("--max-texture", type=int, default=1024, choices=(2048, 1024, 512, 256), help="largest side with --compact-pck")
    ap.add_argument("--keep-stage", action="store_true", help=f"keep {STAGE} after a successful build")
    ap.add_argument("--publish", action="store_true", help="create the GitHub Release once everything is verified")
    args = ap.parse_args()
    if not re.fullmatch(r"v?\d+\.\d+(\.\d+)?", args.version):
        ap.error("--version must look like v17.0")
    if args.dry_run and args.publish:
        ap.error("--dry-run and --publish exclude each other")
    try:
        head("Preset and template")
        preset_text = (PROJECT / "export_presets.cfg").read_text()
        index, preset = find_preset(preset_text)
        check_preset(preset)
        ok(f"[preset.{index}] {PRESET_NAME}")
        engine = check_template()
        inv = Inventory(PROJECT, preset)
        audit_references(inv)
        if args.dry_run:
            dry_run(args, inv, engine)
        else:
            build(args, inv, preset_text, index, preset)
    except BuildError as e:
        print(f"\nFAILED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
