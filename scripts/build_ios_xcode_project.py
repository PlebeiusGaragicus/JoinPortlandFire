#!/usr/bin/env python3
"""Turn the Station 9 Godot project into an Xcode project for iPhone / iPad.

Typical order:
  1. --check                   what is installed, what is missing, how big the app will be
  2. --download-ios-template   fetch Godot's official ios.zip (about 185 MB) if --check says it is missing
  3. --export --team-id XXXXXXXXXX [--mode compact|full]
  4. open the .xcodeproj, pick your iPhone, press Run; or Product > Archive for TestFlight

Modes:
  compact   mobile_lite_main.tscn plus assets_mobile/, budget 350 MB. The default.
  full      the whole FMA 09 city. Large, and it needs about twice the memory the iPhone guard allows.

Your Team ID is at https://developer.apple.com/account under Membership details (10 letters and digits).
Generating the project does not need Xcode. Running it on a phone or archiving it does.
"""

from __future__ import annotations

import argparse
import fnmatch
import io
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import urllib.request
import zipfile
import zlib
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
PRESETS_CFG = GODOT_SIM_DIR / "export_presets.cfg"
PROJECT_GODOT = GODOT_SIM_DIR / "project.godot"
MOBILE_PACK_DIR = GODOT_SIM_DIR / "assets_mobile"
MOBILE_SCENE = "scenes/mobile_lite_main.tscn"
DEFAULT_OUT = REPO_ROOT / "build" / "ios" / "Station9FMA.xcodeproj"
DEFAULT_GODOT_BIN = Path("/Applications/Godot.app/Contents/MacOS/Godot")
TEMPLATES_ROOT = Path.home() / "Library" / "Application Support" / "Godot" / "export_templates"

PRESET_NAMES = {
    "full": "iOS (Native Metal — Full FMA 09)",
    "compact": "iOS (Native Metal — Compact 800m Mobile Pack)",
}
WEB_PRESET_NAME = "Web (iPhone Safari PWA — WebGL2 Lite)"
COMPACT_BUDGET_MB = 350.0
ENGINE_BINARY_MB = 45.0  # Rough compressed size of the linked Godot arm64 binary; only an archive gives the real one
SAMPLE_BYTES = 65536

# A preset cannot choose its start scene. These project.godot lines do it, through each preset's custom feature tag.
MAIN_SCENE_LINES = {
    "compact": 'run/main_scene.ios_compact="res://scenes/mobile_lite_main.tscn"',
    "web": 'run/main_scene.pwa_lite="res://scenes/mobile_lite_main.tscn"',
}

INFO_PLIST_KEYS = {
    "UIRequiresFullScreen": True,
    "UIStatusBarHidden": True,
    "UIViewControllerBasedStatusBarAppearance": False,
    "UISupportedInterfaceOrientations": ["UIInterfaceOrientationLandscapeLeft", "UIInterfaceOrientationLandscapeRight"],
    "UISupportedInterfaceOrientations~ipad": ["UIInterfaceOrientationLandscapeLeft", "UIInterfaceOrientationLandscapeRight"],
    "CADisableMinimumFrameDurationOnPhone": True,
    "GCSupportsControllerUserInteraction": True,
    "GCSupportedGameControllers": [{"ProfileName": "ExtendedGamepad"}],
}


class BuildError(Exception):
    """A problem the user can act on. The message says how."""


def mb(num_bytes: float) -> float:
    return num_bytes / 1048576.0


def line(ok: Optional[bool], label: str, detail: str) -> None:
    mark = {True: " OK ", False: "MISS", None: "NOTE"}[ok]
    print(f"  [{mark}] {label:<20} {detail}")


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def run_text(cmd: List[str]) -> Tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def find_godot(explicit: Optional[Path]) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            raise BuildError(f"No Godot binary at {explicit}")
        return explicit
    if DEFAULT_GODOT_BIN.is_file():
        return DEFAULT_GODOT_BIN
    found = shutil.which("godot") or shutil.which("Godot")
    if found:
        return Path(found)
    raise BuildError("Godot not found. Install Godot 4.8 in /Applications or pass --godot PATH.")


def godot_version(godot: Path) -> str:
    """'4.8.stable', which is also the name of the export template directory."""
    _, out = run_text([str(godot), "--version"])
    m = re.match(r"^(\d+\.\d+(?:\.\d+)?)\.(stable|dev\d*|alpha\d*|beta\d*|rc\d*)", out)
    if not m:
        raise BuildError(f"Could not read a version from `{godot} --version`: {out[:200]}")
    return f"{m.group(1)}.{m.group(2)}"


def xcode_status() -> Tuple[bool, str]:
    rc, out = run_text(["xcodebuild", "-version"])
    if rc == 0:
        return True, out.splitlines()[0]
    apps = sorted(Path("/Applications").glob("Xcode*.app"))
    if apps:
        return False, f"{apps[0]} is installed but not selected: sudo xcode-select -s '{apps[0]}/Contents/Developer'"
    return False, "only Command Line Tools or nothing. Install Xcode from the Mac App Store, then open it once"


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------

class Preset(NamedTuple):
    index: int
    values: Dict[str, str]
    options: Dict[str, str]


def parse_presets(text: str) -> Dict[str, Preset]:
    """Presets by name. Values keep Godot's own notation, minus the quotes of plain strings."""
    sections: Dict[str, Dict[str, str]] = {}
    current: Dict[str, str] = {}
    for raw in text.splitlines():
        head = re.match(r"^\[(.+)\]$", raw.strip())
        if head:
            current = sections.setdefault(head.group(1), {})
            continue
        key, sep, val = raw.partition("=")
        if sep:
            val = val.strip()
            current[key.strip()] = val[1:-1] if re.match(r'^".*"$', val) else val
    out: Dict[str, Preset] = {}
    for sec, vals in sections.items():
        m = re.match(r"^preset\.(\d+)$", sec)
        if m and "name" in vals:
            out[vals["name"]] = Preset(int(m.group(1)), vals, sections.get(sec + ".options", {}))
    return out


def load_preset(name: str) -> Preset:
    if not PRESETS_CFG.is_file():
        raise BuildError(f"{PRESETS_CFG} is missing")
    presets = parse_presets(PRESETS_CFG.read_text(encoding="utf-8"))
    if name not in presets:
        raise BuildError(f"{PRESETS_CFG.name} has no preset named '{name}'")
    return presets[name]


def patch_options(text: str, index: int, changes: Dict[str, str]) -> str:
    """Replaces string options inside one [preset.N.options] section and leaves everything else byte for byte."""
    start = text.index(f"[preset.{index}.options]")
    nxt = text.find("\n[", start)
    end = len(text) if nxt < 0 else nxt
    body = text[start:end]
    for key, val in changes.items():
        body, n = re.subn(rf'(?m)^{re.escape(key)}=.*$', lambda _m: f'{key}="{val}"', body)
        if n != 1:
            raise BuildError(f"{PRESETS_CFG.name}: expected one {key} in preset {index}, found {n}")
    return text[:start] + body + text[end:]


def has_project_line(setting: str) -> bool:
    wanted = setting.replace(" ", "")
    return any(l.replace(" ", "") == wanted for l in PROJECT_GODOT.read_text(encoding="utf-8").splitlines())


# ---------------------------------------------------------------------------
# Size estimate
# ---------------------------------------------------------------------------

def split_filter(value: str) -> List[str]:
    return [f.strip().lower() for f in value.split(",") if f.strip()]


def matches(rel: str, filters: List[str]) -> bool:
    return any(fnmatch.fnmatchcase(rel.lower(), f) for f in filters)


def packed_sources(preset: Preset) -> Iterator[str]:
    """Project files the preset packs. For "scenes" presets this is the include filter plus the scene itself."""
    inc = split_filter(preset.values.get("include_filter", ""))
    exc = split_filter(preset.values.get("exclude_filter", ""))
    everything = preset.values.get("export_filter") in ("exclude", "all_resources")
    scenes = re.findall(r'"res://([^"]+)"', preset.values.get("export_files", ""))
    for root, dirs, files in os.walk(GODOT_SIM_DIR):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not Path(root, d, ".gdignore").exists()]
        for f in files:
            if f.endswith((".import", ".uid", ".cfg", ".godot")) or f.startswith("."):
                continue
            p = Path(root, f)
            rel = p.relative_to(GODOT_SIM_DIR).as_posix()
            resource = p.suffix in (".gd", ".tscn", ".tres", ".res", ".gdshader") or Path(str(p) + ".import").is_file()
            wanted = (everything and resource) or rel in scenes or matches(rel, inc)
            if wanted and not matches(rel, exc):
                yield rel


def packed_payload(rel: str) -> Tuple[List[Path], bool]:
    """Files that really land in the .pck for one source, and whether they have been imported yet."""
    src = GODOT_SIM_DIR / rel
    imp = Path(str(src) + ".import")
    if not imp.is_file():
        return [src], src.suffix.lower() not in (".glb", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".ogg", ".mp3", ".hdr")
    m = re.search(r"(?m)^dest_files=\[(.*)\]$", imp.read_text(encoding="utf-8", errors="replace"))
    dests = [GODOT_SIM_DIR / d for d in re.findall(r'"res://([^"]+)"', m.group(1))] if m else []
    mobile = [d for d in dests if ".etc2." in d.name or ".astc." in d.name]
    dests = mobile or dests
    if dests and all(d.is_file() for d in dests):
        return dests, True
    return [src], False


def deflated_size(path: Path) -> float:
    """An .ipa is a zip. Compress a few samples per file instead of gigabytes."""
    size = path.stat().st_size
    if size == 0:
        return 0.0
    count = min(4, size // SAMPLE_BYTES + 1)
    raw = packed = 0
    with path.open("rb") as f:
        for i in range(count):
            f.seek(0 if count == 1 else (size - SAMPLE_BYTES) * i // (count - 1))
            chunk = f.read(SAMPLE_BYTES)
            raw += len(chunk)
            packed += len(zlib.compress(chunk, 6))
    return size * min(1.0, packed / max(raw, 1))


class SizeReport(NamedTuple):
    groups: Dict[str, float]
    pck_mb: float
    ipa_mb: float
    files: int
    unimported: int


def estimate_size(preset: Preset) -> SizeReport:
    groups: Dict[str, float] = {}
    raw = packed = 0.0
    files = unimported = 0
    for rel in packed_sources(preset):
        payload, imported = packed_payload(rel)
        files += 1
        unimported += not imported
        for p in payload:
            n = p.stat().st_size
            raw += n
            packed += deflated_size(p)
            top = rel.split("/")[0]
            groups[top] = groups.get(top, 0.0) + mb(n)
    return SizeReport(groups, mb(raw), mb(packed) + ENGINE_BINARY_MB, files, unimported)


def print_size(title: str, rep: SizeReport, budget: Optional[float]) -> None:
    ok = None if budget is None else rep.ipa_mb <= budget
    verdict = "" if budget is None else (f"  (budget {budget:.0f} MB)" if ok else f"  (OVER the {budget:.0f} MB budget)")
    line(ok, title, f"about {rep.ipa_mb:,.0f} MB .ipa, {rep.pck_mb:,.0f} MB .pck from {rep.files} files{verdict}")
    for name, size in sorted(rep.groups.items(), key=lambda kv: -kv[1]):
        if size >= 0.5:
            print(f"           {'':<20}   {name:<14}{size:9,.1f} MB")
    if rep.unimported:
        print(f"           {'':<20}   {rep.unimported} files are not imported yet, so their source size was used")


# ---------------------------------------------------------------------------
# --check
# ---------------------------------------------------------------------------

def cmd_check(godot_arg: Optional[Path]) -> int:
    todo: List[str] = []
    broken = False
    print("STATION 9 iOS BUILD CHECK\n\nTools")
    try:
        godot = find_godot(godot_arg)
        version = godot_version(godot)
        line(version.startswith("4.8"), "Godot", f"{version}  {godot}")
        tpl = TEMPLATES_ROOT / version / "ios.zip"
        if tpl.is_file():
            line(True, "iOS template", f"{mb(tpl.stat().st_size):.0f} MB  {tpl}")
        else:
            line(False, "iOS template", str(tpl))
            todo.append("python3 scripts/build_ios_xcode_project.py --download-ios-template")
    except BuildError as e:
        line(False, "Godot", str(e))
        broken = True
    has_xcode, detail = xcode_status()
    line(has_xcode, "Xcode", detail)
    if not has_xcode:
        todo.append("Install or select the full Xcode.app (needed to run or archive, not to generate the project)")

    print("\nProject")
    sized: List[Tuple[str, Preset]] = []
    for label, name in (*PRESET_NAMES.items(), ("web", WEB_PRESET_NAME)):
        try:
            preset = load_preset(name)
            line(True, f"Preset: {label}", f"[preset.{preset.index}] {name}")
            if label in PRESET_NAMES:
                sized.append((label, preset))
        except BuildError as e:
            line(False, f"Preset: {label}", str(e))
            broken = True
    scene_ok = (GODOT_SIM_DIR / MOBILE_SCENE).is_file()
    line(scene_ok, "Mobile scene", MOBILE_SCENE)
    broken = broken or not scene_ok
    for label, setting in MAIN_SCENE_LINES.items():
        ok = has_project_line(setting)
        line(ok, f"Start scene: {label}", "set in project.godot" if ok else f"project.godot [application] needs {setting}")
        if not ok:
            todo.append(f"Add to [application] in godot_sim/project.godot: {setting}")
    if MOBILE_PACK_DIR.is_dir():
        pack = [p for p in MOBILE_PACK_DIR.rglob("*") if p.is_file() and p.suffix != ".import"]
        line(bool(pack), "assets_mobile/", f"{len(pack)} files, {mb(sum(p.stat().st_size for p in pack)):.1f} MB of sources")
    else:
        line(False, "assets_mobile/", "not built yet. Compact still packs the 12 iPhone Lite models")
        todo.append("Build the 800 m mobile asset pack into godot_sim/assets_mobile/")
    for setting, why in (
        ("window/handheld/orientation=4", "[display] lets the launch screen use both landscape sides"),
        ("sensors/enable_accelerometer=true", "[input_devices] needed before Input.get_accelerometer() returns data"),
    ):
        if not has_project_line(setting):
            line(None, "Optional setting", f"{setting}  {why}")

    print("\nSize (asset figures measured from the import cache; compression sampled; engine binary assumed "
          f"{ENGINE_BINARY_MB:.0f} MB)")
    for label, preset in sized:
        print_size(label, estimate_size(preset), COMPACT_BUDGET_MB if label == "compact" else None)

    print()
    if todo:
        print("TO DO")
        for i, t in enumerate(todo, 1):
            print(f"  {i}. {t}")
    else:
        print("READY: python3 scripts/build_ios_xcode_project.py --export --team-id YOURTEAMID")
    return 1 if broken else 0


# ---------------------------------------------------------------------------
# --download-ios-template
# ---------------------------------------------------------------------------

class HttpRangeFile(io.RawIOBase):
    """Read-only seekable view of a remote file, so one member can be taken out of a 1.3 GB archive."""

    def __init__(self, url: str) -> None:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
            self.url = r.url
            self.size = int(r.headers["Content-Length"])
        self.pos = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self.pos = offset + {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence]
        return self.pos

    def readinto(self, buf) -> int:  # type: ignore[override]
        if self.pos >= self.size:
            return 0
        last = min(self.size, self.pos + len(buf)) - 1
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{last}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.status != 206:
                raise BuildError("The download server ignored the range request")
            data = r.read()
        buf[: len(data)] = data
        self.pos += len(data)
        return len(data)


def download_ios_template(version: str, dest: Path) -> None:
    number, channel = version.rsplit(".", 1)
    if channel != "stable":
        raise BuildError(f"Godot {version} is not a stable release. Install its templates from Editor > Manage Export Templates.")
    url = (f"https://github.com/godotengine/godot/releases/download/{number}-stable/"
           f"Godot_v{number}-stable_export_templates.tpz")
    print(f"Source: {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(".zip.part")
    try:
        with zipfile.ZipFile(io.BufferedReader(HttpRangeFile(url), 8 << 20)) as tpz:
            packed_version = tpz.read("templates/version.txt").decode().strip()
            if packed_version != version:
                raise BuildError(f"The archive holds templates for {packed_version}, but Godot is {version}")
            info = tpz.getinfo("templates/ios.zip")
            # zipfile checks the member's CRC-32 when the last byte is read
            with tpz.open(info) as src, part.open("wb") as out:
                done = 0
                while chunk := src.read(4 << 20):
                    out.write(chunk)
                    done += len(chunk)
                    print(f"\r  {mb(done):6.1f} / {mb(info.file_size):.1f} MB", end="", flush=True)
        print()
        if not zipfile.is_zipfile(part):
            raise BuildError("The downloaded ios.zip is not a valid zip file")
        part.replace(dest)
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        raise BuildError(f"Download failed: {e}") from e
    finally:
        part.unlink(missing_ok=True)
    print(f"Installed {dest}")


def cmd_download(godot_arg: Optional[Path]) -> int:
    version = godot_version(find_godot(godot_arg))
    dest = TEMPLATES_ROOT / version / "ios.zip"
    if dest.is_file() and zipfile.is_zipfile(dest):
        print(f"Already installed: {dest}")
        return 0
    download_ios_template(version, dest)
    return 0


# ---------------------------------------------------------------------------
# --export
# ---------------------------------------------------------------------------

def patch_info_plist(xcodeproj: Path) -> Path:
    found = sorted(p for p in xcodeproj.parent.glob(f"{xcodeproj.stem}/*Info.plist") if p.is_file())
    if len(found) != 1:
        raise BuildError(f"Expected one Info.plist in {xcodeproj.parent / xcodeproj.stem}, found {len(found)}")
    with found[0].open("rb") as f:
        data = plistlib.load(f)
    data.update(INFO_PLIST_KEYS)
    with found[0].open("wb") as f:
        plistlib.dump(data, f, sort_keys=False)
    return found[0]


def flatten_icons(xcodeproj: Path) -> None:
    """App Store Connect rejects app icons with an alpha channel. JPEG has none, so a round trip removes it."""
    for png in xcodeproj.parent.glob(f"{xcodeproj.stem}/Images.xcassets/AppIcon.appiconset/*.png"):
        jpg = png.with_suffix(".jpg")
        for cmd in (["sips", "-s", "format", "jpeg", "-s", "formatOptions", "best", str(png), "--out", str(jpg)],
                    ["sips", "-s", "format", "png", str(jpg), "--out", str(png)]):
            rc, out = run_text(cmd)
            if rc != 0:
                raise BuildError(f"Could not flatten {png.name}: {out[:200]}")
        jpg.unlink()


def cmd_export(args: argparse.Namespace) -> int:
    if not args.team_id:
        raise BuildError("--export needs --team-id. Find it at https://developer.apple.com/account under Membership details.")
    if not re.fullmatch(r"[A-Z0-9]{10}", args.team_id):
        raise BuildError("--team-id must be 10 capital letters and digits")
    if args.bundle_id and not re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", args.bundle_id):
        raise BuildError("--bundle-id must look like com.example.app (letters, digits, hyphens, dots)")
    out = args.out.expanduser().resolve()
    if out.suffix != ".xcodeproj":
        raise BuildError("--out must end in .xcodeproj")
    name = PRESET_NAMES[args.mode]
    preset = load_preset(name)
    if args.mode == "compact" and not has_project_line(MAIN_SCENE_LINES["compact"]):
        raise BuildError("Without this line the compact app would start the full city, which it does not contain.\n"
                         f"Add it to [application] in {PROJECT_GODOT}:\n  {MAIN_SCENE_LINES['compact']}")
    godot = find_godot(args.godot)
    version = godot_version(godot)

    changes = {"application/app_store_team_id": args.team_id}
    if args.bundle_id:
        changes["application/bundle_identifier"] = args.bundle_id
    original = PRESETS_CFG.read_text(encoding="utf-8")
    patched = patch_options(original, preset.index, changes)
    cmd = [str(godot), "--headless", "--path", str(GODOT_SIM_DIR), "--export-release", name, str(out)]

    print(f"Preset    {name}\nBundle ID {args.bundle_id or preset.options['application/bundle_identifier']}\nOutput    {out}")
    print("Command   " + " ".join(f"'{c}'" if " " in c else c for c in cmd))
    if args.dry_run:
        print("Dry run: nothing was written.")
        return 0
    if not (TEMPLATES_ROOT / version / "ios.zip").is_file() and not preset.options.get("custom_template/release"):
        raise BuildError("The iOS export template is not installed. Run --download-ios-template first.")

    out.parent.mkdir(parents=True, exist_ok=True)
    if REPO_ROOT in out.parents and not (out.parent / ".gitignore").exists():
        (out.parent / ".gitignore").write_text("*\n", encoding="utf-8")  # Gigabytes of generated files
    before = (out / "project.pbxproj").stat().st_mtime_ns if (out / "project.pbxproj").is_file() else 0

    # Godot only reads presets from the project folder, so the IDs go in for the length of the export
    previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        PRESETS_CFG.write_text(patched, encoding="utf-8")
        sys.stdout.flush()
        rc = subprocess.run(cmd, check=False).returncode
    finally:
        if PRESETS_CFG.read_text(encoding="utf-8") == patched:
            PRESETS_CFG.write_text(original, encoding="utf-8")
        else:
            print(f"WARNING: {PRESETS_CFG} was edited during the export, so it was left alone. "
                  "It still contains your Team ID.", file=sys.stderr)
        signal.signal(signal.SIGTERM, previous)

    pbx = out / "project.pbxproj"
    if rc != 0 or not pbx.is_file() or pbx.stat().st_mtime_ns == before:
        raise BuildError(f"Godot did not produce a new Xcode project (exit code {rc}). Its messages are above.")
    plist = patch_info_plist(out)
    flatten_icons(out)

    total = sum(p.stat().st_size for p in out.parent.glob("*.pck"))
    print(f"\nXcode project ready: {out}\nGame data: {mb(total):,.0f} MB .pck\nUpdated:   {plist}")
    has_xcode, detail = xcode_status()
    if not has_xcode:
        print(f"\nXcode is not ready: {detail}")
    print(f"""
Run on your iPhone
  1. open '{out}'
  2. Xcode > Settings > Accounts: sign in with the Apple ID of team {args.team_id}
  3. Connect the iPhone, tap Trust, and turn on Settings > Privacy & Security > Developer Mode
  4. Choose the iPhone in the toolbar and press Run

Send to TestFlight (paid Apple Developer Program)
  1. Create the app at https://appstoreconnect.apple.com with the bundle ID above
  2. Choose Any iOS Device (arm64), then Product > Archive
  3. In the Organizer: Distribute App > TestFlight & App Store
  Raise application/version in export_presets.cfg for every upload.""")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="audit tools, presets, assets and app size; changes nothing")
    what.add_argument("--download-ios-template", action="store_true", help="install Godot's official ios.zip for your Godot version")
    what.add_argument("--export", action="store_true", help="generate the Xcode project")
    ap.add_argument("--mode", choices=sorted(PRESET_NAMES), default="compact", help="default: compact")
    ap.add_argument("--team-id", help="Apple Developer Team ID; used for this export only, never saved")
    ap.add_argument("--bundle-id", help="override the bundle ID of the preset")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="default: build/ios/Station9FMA.xcodeproj")
    ap.add_argument("--dry-run", action="store_true", help="with --export: validate and print the command, write nothing")
    ap.add_argument("--godot", type=Path, help="Godot binary; default: /Applications/Godot.app, then PATH")
    args = ap.parse_args(argv)
    try:
        if args.check:
            return cmd_check(args.godot)
        if args.download_ios_template:
            return cmd_download(args.godot)
        return cmd_export(args)
    except BuildError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
