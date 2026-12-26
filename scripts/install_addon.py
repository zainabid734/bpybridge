#!/usr/bin/env python3
"""Install (or update) the BpyBridge add-on into Blender.

Builds the add-on zip, then launches Blender in background mode to install it,
enable it and save the user preferences.  Run this with any Python 3.8+ - it
only needs to find the ``blender`` executable.

Usage:
    python scripts/install_addon.py
    python scripts/install_addon.py --blender "D:/Softwares/Blender/blender.exe"
    python scripts/install_addon.py --no-enable        # install only, don't touch preferences

Close Blender before running this if you have it open, otherwise the running
instance may overwrite the saved preferences when it exits.
"""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_addon  # noqa: E402

MODULE_NAME = "bpybridge"


def _candidates():
    seen = []

    def add(path):
        if path and path not in seen:
            seen.append(path)

    env = os.environ.get("BLENDER_EXE")
    if env:
        add(env)
    which = shutil.which("blender")
    if which:
        add(which)
    if sys.platform.startswith("win"):
        patterns = []
        for drive in "CDEFGH":
            if not Path(f"{drive}:/").exists():
                continue
            patterns += [
                f"{drive}:/Program Files/Blender Foundation/Blender */blender.exe",
                f"{drive}:/Program Files/Blender*/blender.exe",
                f"{drive}:/Softwares/Blender*/blender.exe",
                f"{drive}:/Software/Blender*/blender.exe",
                f"{drive}:/Blender*/blender.exe",
                f"{drive}:/Steam/steamapps/common/Blender/blender.exe",
                f"{drive}:/SteamLibrary/steamapps/common/Blender/blender.exe",
                f"{drive}:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe",
            ]
        patterns += [
            r"C:/Program Files/WindowsApps/BlenderFoundation.Blender*/Blender/blender.exe",
            os.path.expandvars(r"%LOCALAPPDATA%/Programs/Blender Foundation/Blender */blender.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%/Microsoft/WindowsApps/Blender*/blender.exe"),
        ]
    elif sys.platform == "darwin":
        patterns = ["/Applications/Blender*.app/Contents/MacOS/Blender"]
    else:
        patterns = [
            "/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender",
            "/var/lib/flatpak/exports/bin/org.blender.Blender",
            os.path.expanduser("~/.local/bin/blender"),
        ]
    for pattern in patterns:
        for match in sorted(glob.glob(pattern), reverse=True):  # newest version first
            add(match.replace("\\", "/"))
    return seen


def find_blender(explicit=None):
    """Return the path of a working Blender executable, or raise SystemExit."""
    if explicit:
        if Path(explicit).exists():
            return str(explicit)
        raise SystemExit(f"Blender executable not found: {explicit}")
    candidates = _candidates()
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    raise SystemExit(
        "Could not find blender.exe / blender. Pass --blender PATH or set the BLENDER_EXE "
        "environment variable.\nLooked in:\n  " + "\n  ".join(candidates or ["(no candidates)"])
    )


def install(blender, zip_path, enable=True, timeout=300):
    """Run Blender headless to install the add-on.  Returns (ok, combined_output)."""
    env = dict(os.environ)
    env["BPYBRIDGE_ZIP"] = str(zip_path)
    env["BPYBRIDGE_MODULE"] = MODULE_NAME
    steps = [
        "import bpy, os",
        "zip_path = os.environ['BPYBRIDGE_ZIP']",
        "print('BPYBRIDGE_INSTALL', sorted(bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True)))",
    ]
    if enable:
        steps += [
            # Avoid port 9876 conflicts when upgrading from the old Blender Agent Bridge add-on.
            "print('BPYBRIDGE_DISABLE_LEGACY', sorted(bpy.ops.preferences.addon_disable(module='blender_agent_bridge')) if 'blender_agent_bridge' in bpy.context.preferences.addons else 'none')",
            "print('BPYBRIDGE_ENABLE', sorted(bpy.ops.preferences.addon_enable(module=os.environ['BPYBRIDGE_MODULE'])))",
            "print('BPYBRIDGE_SAVEPREF', sorted(bpy.ops.wm.save_userpref()))",
        ]
    expr = "; ".join(steps)
    proc = subprocess.run(
        [blender, "--background", "--python-expr", expr],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )
    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    ok = "BPYBRIDGE_INSTALL" in output and "RuntimeError" not in output and "Error:" not in output.split("BPYBRIDGE_INSTALL")[-1][:400]
    if enable:
        ok = ok and "BPYBRIDGE_ENABLE" in output and "BPYBRIDGE_SAVEPREF" in output
    return ok, output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blender", default=None, help="path to the Blender executable (auto-detected if omitted)")
    parser.add_argument("--no-enable", action="store_true", help="install the add-on files but do not enable/save preferences")
    parser.add_argument("--no-build", action="store_true", help="use the existing zip in dist/ instead of rebuilding")
    args = parser.parse_args(argv)

    blender = find_blender(args.blender)
    print(f"Blender : {blender}")
    zip_path = None
    if not args.no_build:
        zip_path = build_addon.build()
    if zip_path is None:
        import re
        versioned = []
        for candidate in (ROOT / "dist").glob(f"{MODULE_NAME}-*.zip"):
            match = re.fullmatch(re.escape(MODULE_NAME) + r"-(\d+)\.(\d+)\.(\d+)\.zip", candidate.name)
            if match:
                versioned.append((tuple(int(x) for x in match.groups()), candidate))
        if not versioned:
            raise SystemExit("No versioned add-on zip in dist/. Run without --no-build first.")
        zip_path = max(versioned, key=lambda item: item[0])[1]
    print(f"Add-on  : {zip_path}")
    ok, output = install(blender, zip_path, enable=not args.no_enable)
    interesting = [ln for ln in output.splitlines() if ln.startswith("BPYBRIDGE_") or "Error" in ln or "Traceback" in ln or "WARNING" in ln]
    for line in interesting[-12:]:
        print("  " + line)
    if not ok:
        print("\nInstall FAILED. Full Blender output:\n" + output[-3000:])
        return 1
    print("\nInstalled" + ("" if args.no_enable else " and enabled") + ".")
    if not args.no_enable:
        print("Open Blender -> 3D Viewport -> press N -> 'BpyBridge' tab: the bridge starts automatically.")
    print("Next: python scripts/install_mcp.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
