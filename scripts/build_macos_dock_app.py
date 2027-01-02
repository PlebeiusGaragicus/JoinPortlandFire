#!/usr/bin/env python3
"""Builds "Station 9 Simulator.app", a Dock-ready launcher for the Godot simulator, with a hand-drawn icon.

    python3 scripts/build_macos_dock_app.py                          build the app in the project folder
    python3 scripts/build_macos_dock_app.py --preview-icon out.png   also write the 1024x1024 icon
    python3 scripts/build_macos_dock_app.py --install-applications   also link it into /Applications

Only macOS itself is needed: the icon is drawn with CoreGraphics through ctypes. The launcher is compiled with
clang when the Command Line Tools are installed, and is a zsh script otherwise.
"""
import argparse
import ctypes
import math
import plistlib
import shutil
import subprocess
import sys
import tempfile
from ctypes import c_bool, c_char_p, c_double, c_int32, c_long, c_size_t, c_uint32, c_void_p
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "godot_sim"
APP_NAME = "Station 9 Simulator"
APP = ROOT / f"{APP_NAME}.app"
EXECUTABLE = "Station9Simulator"
BUNDLE_ID = "com.plebeiusgaragicus.station9fma"
GODOT = "/Applications/Godot.app/Contents/MacOS/Godot"
LOG = "/tmp/station9_simulator.log"

# ------------------------------------------------------------------------------------------ CoreGraphics

CG = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
CF = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
CT = ctypes.CDLL("/System/Library/Frameworks/CoreText.framework/CoreText")
IO = ctypes.CDLL("/System/Library/Frameworks/ImageIO.framework/ImageIO")


class Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("w", c_double), ("h", c_double)]


def _bind(lib, name, res, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, args
    return fn


_UTF8 = 0x08000100
_cfstr = _bind(CF, "CFStringCreateWithCString", c_void_p, c_void_p, c_char_p, c_uint32)
_cfurl = _bind(CF, "CFURLCreateFromFileSystemRepresentation", c_void_p, c_void_p, c_char_p, c_long, c_bool)
_cfdict = _bind(CF, "CFDictionaryCreate", c_void_p, c_void_p, c_void_p, c_void_p, c_long, c_void_p, c_void_p)
_attrstr = _bind(CF, "CFAttributedStringCreate", c_void_p, c_void_p, c_void_p, c_void_p)
_rgb_space = _bind(CG, "CGColorSpaceCreateDeviceRGB", c_void_p)
_bitmap = _bind(CG, "CGBitmapContextCreate", c_void_p, c_void_p, c_size_t, c_size_t, c_size_t, c_size_t, c_void_p, c_uint32)
_image = _bind(CG, "CGBitmapContextCreateImage", c_void_p, c_void_p)
_color = _bind(CG, "CGColorCreate", c_void_p, c_void_p, c_void_p)
_gradient = _bind(CG, "CGGradientCreateWithColorComponents", c_void_p, c_void_p, c_void_p, c_void_p, c_size_t)
_linear = _bind(CG, "CGContextDrawLinearGradient", None, c_void_p, c_void_p, Point, Point, c_uint32)
_radial = _bind(CG, "CGContextDrawRadialGradient", None, c_void_p, c_void_p, Point, c_double, Point, c_double, c_uint32)
_shadow = _bind(CG, "CGContextSetShadowWithColor", None, c_void_p, Point, c_double, c_void_p)
_save = _bind(CG, "CGContextSaveGState", None, c_void_p)
_restore = _bind(CG, "CGContextRestoreGState", None, c_void_p)
_scale = _bind(CG, "CGContextScaleCTM", None, c_void_p, c_double, c_double)
_translate = _bind(CG, "CGContextTranslateCTM", None, c_void_p, c_double, c_double)
_begin = _bind(CG, "CGContextBeginPath", None, c_void_p)
_move = _bind(CG, "CGContextMoveToPoint", None, c_void_p, c_double, c_double)
_line = _bind(CG, "CGContextAddLineToPoint", None, c_void_p, c_double, c_double)
_close = _bind(CG, "CGContextClosePath", None, c_void_p)
_fill = _bind(CG, "CGContextFillPath", None, c_void_p)
_stroke = _bind(CG, "CGContextStrokePath", None, c_void_p)
_clip = _bind(CG, "CGContextClip", None, c_void_p)
_fill_rgba = _bind(CG, "CGContextSetRGBFillColor", None, c_void_p, c_double, c_double, c_double, c_double)
_stroke_rgba = _bind(CG, "CGContextSetRGBStrokeColor", None, c_void_p, c_double, c_double, c_double, c_double)
_line_width = _bind(CG, "CGContextSetLineWidth", None, c_void_p, c_double)
_line_join = _bind(CG, "CGContextSetLineJoin", None, c_void_p, c_int32)
_begin_layer = _bind(CG, "CGContextBeginTransparencyLayer", None, c_void_p, c_void_p)
_end_layer = _bind(CG, "CGContextEndTransparencyLayer", None, c_void_p)
_text_pos = _bind(CG, "CGContextSetTextPosition", None, c_void_p, c_double, c_double)
_font = _bind(CT, "CTFontCreateWithName", c_void_p, c_void_p, c_double, c_void_p)
_ct_line = _bind(CT, "CTLineCreateWithAttributedString", c_void_p, c_void_p)
_ct_bounds = _bind(CT, "CTLineGetBoundsWithOptions", Rect, c_void_p, ctypes.c_ulong)
_ct_draw = _bind(CT, "CTLineDraw", None, c_void_p, c_void_p)
_png_dest = _bind(IO, "CGImageDestinationCreateWithURL", c_void_p, c_void_p, c_void_p, c_size_t, c_void_p)
_png_add = _bind(IO, "CGImageDestinationAddImage", None, c_void_p, c_void_p, c_void_p)
_png_done = _bind(IO, "CGImageDestinationFinalize", c_bool, c_void_p)

_SPACE = _rgb_space()
_GLYPH_BOUNDS = 1 << 3          # kCTLineBoundsUseGlyphPathBounds
_BOTH_ENDS = 3                  # extend a gradient past its start and end


def _cf(text):
    return _cfstr(None, text.encode(), _UTF8)


def _doubles(values):
    return (c_double * len(values))(*values)


def _cg_color(rgba):
    return _color(_SPACE, _doubles(rgba))


def _make_gradient(stops):
    comps = [v for _, rgba in stops for v in rgba]
    return _gradient(_SPACE, _doubles(comps), _doubles([at for at, _ in stops]), len(stops))


class Canvas:
    """A square bitmap with its origin in the middle and y up. One unit is 1/1024 of its width."""

    def __init__(self, px):
        self.px = px
        self.ctx = _bitmap(None, px, px, 8, 0, _SPACE, 1)     # premultiplied RGBA
        _scale(self.ctx, px / 1024.0, px / 1024.0)
        _translate(self.ctx, 512, 512)
        _line_join(self.ctx, 1)

    def path(self, pts):
        _begin(self.ctx)
        _move(self.ctx, *pts[0])
        for p in pts[1:]:
            _line(self.ctx, *p)
        _close(self.ctx)

    def shadow(self, dy, blur, alpha):
        # Shadows ignore the CTM, so they are scaled by hand
        k = self.px / 1024.0
        _shadow(self.ctx, Point(0, dy * k), blur * k, _cg_color((0, 0, 0, alpha)))

    def fill(self, pts, rgba):
        self.path(pts)
        _fill_rgba(self.ctx, *rgba)
        _fill(self.ctx)

    def stroke(self, pts, width, rgba):
        self.path(pts)
        _stroke_rgba(self.ctx, *rgba)
        _line_width(self.ctx, width)
        _stroke(self.ctx)

    def fill_linear(self, pts, stops, top, bottom):
        _save(self.ctx)
        self.path(pts)
        _clip(self.ctx)
        _linear(self.ctx, _make_gradient(stops), Point(0, top), Point(0, bottom), _BOTH_ENDS)
        _restore(self.ctx)

    def fill_radial(self, pts, stops, centre, radius):
        _save(self.ctx)
        self.path(pts)
        _clip(self.ctx)
        _radial(self.ctx, _make_gradient(stops), Point(*centre), 0, Point(*centre), radius, _BOTH_ENDS)
        _restore(self.ctx)

    def text(self, text, centre, height, rgba, font, max_width=None):
        """Draws text whose visible glyphs are `height` tall (narrower if max_width asks) and centred on `centre`."""
        def build(size):
            keys = (c_void_p * 2)(_cf("NSFont"), _cf("CTForegroundColor"))
            vals = (c_void_p * 2)(_font(_cf(font), size, None), _cg_color(rgba))
            ln = _ct_line(_attrstr(None, _cf(text), _cfdict(None, keys, vals, 2, None, None)))
            return ln, _ct_bounds(ln, _GLYPH_BOUNDS)
        _, b = build(100.0)
        size = 100.0 * height / b.h
        if max_width:
            size = min(size, 100.0 * max_width / b.w)
        ln, b = build(size)
        _text_pos(self.ctx, centre[0] - b.x - b.w / 2, centre[1] - b.y - b.h / 2)
        _ct_draw(ln, self.ctx)

    def write_png(self, path):
        raw = str(path).encode()
        dest = _png_dest(_cfurl(None, raw, len(raw), False), _cf("public.png"), 1, None)
        _png_add(dest, _image(self.ctx), None)
        if not _png_done(dest):
            raise RuntimeError(f"could not write {path}")


# ---------------------------------------------------------------------------------------------- the icon

GOLD = [(0.0, (1.0, 0.93, 0.66, 1)), (0.35, (0.91, 0.69, 0.27, 1)), (0.62, (0.66, 0.43, 0.11, 1)), (1.0, (0.96, 0.79, 0.41, 1))]
CRIMSON = [(0.0, (0.90, 0.13, 0.12, 1)), (0.5, (0.68, 0.04, 0.06, 1)), (1.0, (0.38, 0.01, 0.03, 1))]
CREAM = (1.0, 0.95, 0.80, 1)


def circle(r, centre=(0, 0), n=120):
    return [(centre[0] + r * math.cos(math.tau * i / n), centre[1] + r * math.sin(math.tau * i / n)) for i in range(n)]


def squircle(half, exponent=5.0, n=360):
    """The superellipse macOS icons use."""
    out = []
    for i in range(n):
        c, s = math.cos(math.tau * i / n), math.sin(math.tau * i / n)
        out.append((math.copysign(abs(c) ** (2 / exponent), c) * half, math.copysign(abs(s) ** (2 / exponent), s) * half))
    return out


def maltese_cross(r, inset=0.0):
    """A fire service cross: four flared arms with rounded ends. boot_splash.gd draws the same outline."""
    rim = 0.98 * r - inset
    half = math.radians(28.0) - inset / r * 0.95
    end = (rim * math.cos(half), rim * math.sin(half))
    c1 = (0.28 * r - inset * 0.9, 0.22 * r - inset * 1.1)
    quarter = [(rim * math.cos(-half + 2 * half * i / 20), rim * math.sin(-half + 2 * half * i / 20)) for i in range(21)]
    for i in range(1, 24):
        t = i / 24.0
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        quarter.append((a * end[0] + b * c1[0] + c * c1[1] + d * end[1], a * end[1] + b * c1[1] + c * c1[0] + d * end[0]))
    out = []
    for q in range(4):
        cq, sq = round(math.cos(q * math.pi / 2)), round(math.sin(q * math.pi / 2))
        out += [(x * cq - y * sq, x * sq + y * cq) for x, y in quarter]
    return out


def draw_icon(px, with_tile=True):
    """Small sizes drop the lettering and rivets and get a larger cross, as they would only be noise there."""
    c = Canvas(px)
    tiny, small = px <= 32, px <= 64
    if with_tile:
        tile = squircle(412)
        _save(c.ctx)
        c.shadow(-12, 28, 0.45)
        c.fill(tile, (0.05, 0.06, 0.08, 1))
        _restore(c.ctx)
        c.fill_radial(tile, [(0.0, (0.24, 0.28, 0.35, 1)), (0.55, (0.10, 0.125, 0.17, 1)), (1.0, (0.035, 0.045, 0.07, 1))], (0, 150), 620)
        if not tiny:
            c.stroke(squircle(408), 7, (1, 1, 1, 0.13))

    r = 455 if not with_tile else (385 if tiny else 362)
    trim = 30 if tiny else 17
    _save(c.ctx)
    c.shadow(-14, 30, 0.75)
    _begin_layer(c.ctx, None)
    c.fill_linear(maltese_cross(r), GOLD, r, -r)
    _end_layer(c.ctx)
    _restore(c.ctx)
    if not small:
        c.fill(maltese_cross(r, trim - 4), (0.20, 0.02, 0.02, 1))       # dark gap inside the trim
    body = maltese_cross(r, trim)
    c.fill_linear(body, CRIMSON, r, -r)

    if not small:
        # Enamel sheen: a soft highlight over the upper half
        _save(c.ctx)
        c.path(body)
        _clip(c.ctx)
        gloss = [(-r, 30 - 0.16 * r), (-r, r), (r, r), (r, 30 - 0.16 * r)]
        gloss += [(r - 2 * r * i / 40, 30 - 0.16 * r + 0.24 * r * math.sin(math.pi * i / 40)) for i in range(1, 40)]
        c.fill_linear(gloss, [(0.0, (1, 1, 1, 0.34)), (1.0, (1, 1, 1, 0.04))], r, 0)
        _restore(c.ctx)
        c.stroke(maltese_cross(r, trim + 13), 3.5, (1.0, 0.80, 0.42, 0.75))
        _save(c.ctx)
        c.shadow(-3, 4, 0.8)
        for label, at, tall, wide in [("PORTLAND", (0, r * 0.663), r * 0.138, r * 0.508), ("STN 9", (0, -r * 0.685), r * 0.149, r * 0.508),
                                      ("FIRE", (-r * 0.680, 0), r * 0.138, r * 0.287), ("RESCUE", (r * 0.680, 0), r * 0.138, r * 0.309)]:
            c.text(label, at, tall, CREAM, "DINCondensed-Bold", wide)
        _restore(c.ctx)
        for q in range(4):
            for side in (-1, 1):
                a = q * math.pi / 2 + side * math.radians(20.5)
                at = (math.cos(a) * r * 0.875, math.sin(a) * r * 0.875)
                c.fill(circle(9.5, (at[0], at[1] - 2), 32), (0.15, 0.01, 0.01, 0.8))
                c.fill_radial(circle(8.5, at, 32), [(0.0, (1, 0.96, 0.78, 1)), (1.0, (0.62, 0.40, 0.10, 1))], (at[0] - 3, at[1] + 3), 12)

    hub = 205 if tiny else (r * 0.459)
    _save(c.ctx)
    c.shadow(-8, 18, 0.7)
    _begin_layer(c.ctx, None)
    c.fill_linear(circle(hub), GOLD, hub, -hub)
    _end_layer(c.ctx)
    _restore(c.ctx)
    c.fill_radial(circle(hub - trim), [(0.0, (0.17, 0.19, 0.24, 1)), (1.0, (0.03, 0.035, 0.055, 1))], (0, 50), hub)
    if not small:
        c.stroke(circle(hub - trim - 9), 3, (1.0, 0.80, 0.42, 0.7))
    _save(c.ctx)
    c.shadow(-5, 8, 0.8)
    _begin_layer(c.ctx, None)
    c.text("9", (0, 0), 262 if tiny else (r * 0.541), (1.0, 0.86, 0.44, 1), "ArialRoundedMTBold" if tiny else "Arial-Black")
    _end_layer(c.ctx)
    _restore(c.ctx)
    return c


def build_icns(out):
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        for pt in (16, 32, 128, 256, 512):
            draw_icon(pt).write_png(iconset / f"icon_{pt}x{pt}.png")
            draw_icon(pt * 2).write_png(iconset / f"icon_{pt}x{pt}@2x.png")
        subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(out)], check=True)


# ------------------------------------------------------------------------------------------ the launcher

# exec keeps the process macOS launched, so the app and the game are one Dock item and quit together.
LAUNCHER_C = r"""
#include <fcntl.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void fail(const char *why) {
    char script[2048];
    fprintf(stderr, "Station 9 Simulator: %s\n", why);
    snprintf(script, sizeof script,
        "display alert \"Station 9 Simulator could not start\" message \"%s\" as critical", why);
    execl("/usr/bin/osascript", "osascript", "-e", script, (char *)NULL);
    _exit(1);
}

int main(int argc, char **argv) {
    int log = open(LOG_PATH, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0644);
    if (log >= 0) { dup2(log, 1); dup2(log, 2); close(log); }

    char exe[PATH_MAX], icon[PATH_MAX];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size) == 0 && realpath(exe, icon)) {
        char *cut = strstr(icon, "/Contents/MacOS/");
        if (cut) {
            strlcpy(cut, "/Contents/Resources/AppIcon.png", sizeof icon - (size_t)(cut - icon));
            setenv("STATION9_ICON", icon, 1);          /* boot_splash.gd puts it on the Dock */
        }
    }
    if (access(GODOT_PATH, X_OK) != 0) fail("Godot is missing. Install it as /Applications/Godot.app.");
    if (access(PROJECT_PATH "/project.godot", R_OK) != 0)
        fail("The game files could not be read. If macOS asked for access to your Documents folder, allow it in "
             "System Settings > Privacy & Security > Files and Folders.");

    char **args = calloc((size_t)argc + 3, sizeof *args);
    int n = 0;
    args[n++] = GODOT_PATH;
    args[n++] = "--path";
    args[n++] = PROJECT_PATH;
    for (int i = 1; i < argc; i++)
        if (strncmp(argv[i], "-psn_", 5) != 0) args[n++] = argv[i];
    execv(GODOT_PATH, args);
    fail("Godot could not be launched.");
}
"""

LAUNCHER_ZSH = """#!/bin/zsh
exec >| {log} 2>&1
export STATION9_ICON="${{0:A:h:h}}/Resources/AppIcon.png"
if [[ ! -x {godot} ]]; then
  exec osascript -e 'display alert "Station 9 Simulator could not start" message "Install Godot as /Applications/Godot.app." as critical'
fi
exec {godot} --path {project} "$@"
"""


def build_launcher(out):
    """Returns which kind was built. A native one starts without macOS asking to install Rosetta for a script."""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "launcher.c"
        src.write_text(LAUNCHER_C)
        defines = [f'-D{k}="{v}"' for k, v in (("LOG_PATH", LOG), ("GODOT_PATH", GODOT), ("PROJECT_PATH", PROJECT))]
        cmd = ["/usr/bin/clang", "-O2", "-Wall", "-mmacosx-version-min=13.0", *defines, str(src), "-o", str(out)]
        # /usr/bin/clang is a stub that opens an install dialog when the Command Line Tools are missing
        if subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True).returncode == 0:
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                return "native"
            print(res.stderr, file=sys.stderr)
    import shlex
    out.write_text(LAUNCHER_ZSH.format(log=shlex.quote(LOG), godot=shlex.quote(GODOT), project=shlex.quote(str(PROJECT))))
    out.chmod(0o755)
    return "zsh"


def build_app():
    if APP.exists():
        shutil.rmtree(APP)
    contents = APP / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump({
            "CFBundleDevelopmentRegion": "en",
            "CFBundleDisplayName": APP_NAME,
            "CFBundleExecutable": EXECUTABLE,
            "CFBundleIconFile": "AppIcon",
            "CFBundleIdentifier": BUNDLE_ID,
            "CFBundleInfoDictionaryVersion": "6.0",
            "CFBundleName": APP_NAME,
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "15.0",
            "CFBundleVersion": "15",
            "LSApplicationCategoryType": "public.app-category.simulation-games",
            "LSMinimumSystemVersion": "13.0",
            "NSDocumentsFolderUsageDescription": "The simulator's world and game files are in your Documents folder.",
            "NSMicrophoneUsageDescription": "Used for live voice-activated firefighter MAYDAY radio calls (LUNAR).",
            "NSHighResolutionCapable": True,
            "NSSupportsAutomaticGraphicsSwitching": False,
        }, f)
    (contents / "PkgInfo").write_text("APPL????")
    build_icns(contents / "Resources" / "AppIcon.icns")
    draw_icon(512).write_png(contents / "Resources" / "AppIcon.png")
    kind = build_launcher(contents / "MacOS" / EXECUTABLE)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(APP)], check=True, capture_output=True)
    APP.touch()         # makes Finder and the Dock look at the icon again
    return kind


def install_to_applications():
    link = Path("/Applications") / APP.name
    if link.is_symlink():
        link.unlink()
    elif link.exists():
        sys.exit(f"{link} already exists and is not a link made by this script. Move it away first.")
    link.symlink_to(APP)
    return link


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preview-icon", metavar="PNG", help="also write the 1024x1024 icon to this file")
    ap.add_argument("--install-applications", action="store_true", help="also link the app into /Applications")
    args = ap.parse_args()
    if sys.platform != "darwin":
        sys.exit("This builds a macOS app, so it has to run on a Mac.")
    print(f"Built {APP} ({build_app()} launcher)")
    if args.preview_icon:
        draw_icon(1024).write_png(args.preview_icon)
        print(f"Icon preview: {args.preview_icon}")
    if args.install_applications:
        print(f"Linked {install_to_applications()}")
    print("Drag it from Finder to the Dock to keep it there.")


if __name__ == "__main__":
    main()
