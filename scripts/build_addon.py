#!/usr/bin/env python3
"""Zip blender_addon/blender_agent_bridge into dist/blender_agent_bridge-<version>.zip.

The resulting zip is what Blender's "Install from Disk" (or scripts/install_addon.py)
expects. Pure standard library.
"""

from __future__ import annotations

import argparse
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "blender_addon" / "blender_agent_bridge"
MODULE_NAME = "blender_agent_bridge"


def read_version():
    text = (SRC / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'"version"\s*:\s*\((\d+)\s*,\s*(\d+)\s*,\s*(\d+)\)', text)
    return ".".join(match.groups()) if match else "0.0.0"


def build(out_dir=None):
    """Build the add-on zip and return its Path."""
    out_dir = Path(out_dir) if out_dir else ROOT / "dist"
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{MODULE_NAME}-{read_version()}.zip"
    files = [p for p in sorted(SRC.rglob("*.py")) if "__pycache__" not in p.parts]
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, Path(MODULE_NAME) / path.relative_to(SRC))
    return zip_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=None, help="output directory (default: dist/)")
    args = parser.parse_args()
    print(build(args.out))
