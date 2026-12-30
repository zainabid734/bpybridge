#!/usr/bin/env python3
"""Build the Claude-native packages for Shadevane.

Outputs (in dist/):
  shadevane.mcpb          Claude Desktop extension (one-click install)
  shadevane-skill.zip                  Agent Skill for Claude Desktop "Upload skill"
  shadevane-claude-code-plugin.zip     Claude Code plugin marketplace bundle

Sources live in claude/:
  claude/mcpb/       generated Desktop extension folder (manifest, icon, server)
  claude/skill/      SKILL.md + scripts (also copied into the plugin)
  claude/plugin/     Claude Code plugin marketplace (.claude-plugin/ + shadevane/)

Usage:
  python scripts/build_claude_bundles.py            # build everything
  python scripts/build_claude_bundles.py --no-pack  # skip the .mcpb pack step (npx)
"""
import argparse
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_SRC = ROOT / "mcp_server" / "shadevane_mcp_server.py"
CLAUDE = ROOT / "claude"
DIST = ROOT / "dist"

DESCRIPTION = (
    "Control a live Blender session: model, material, light, render and export 3D scenes. "
    "Requires Blender to be open with the Shadevane add-on enabled."
)
LONG_DESCRIPTION = (
    "Connects Claude to your running Blender window through the Shadevane add-on. "
    "Inspect the scene, create and modify meshes, assign PBR materials, add modifiers, set up "
    "cameras and lights, render previews that Claude can see, take viewport screenshots, "
    "run custom bpy scripts, and export .blend / .glb / .gltf / .fbx / .obj / .stl files. "
    "Everything happens live in the Blender you have open; nothing is uploaded anywhere."
)
KEYWORDS = ["blender", "shadevane", "3d", "modeling", "rendering", "materials", "mcp"]


def load_server():
    spec = importlib.util.spec_from_file_location("shadevane_mcp_server", SERVER_SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _hex(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _in_poly(x, y, pts):
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _in_rounded_rect(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def make_icon(path, size=256, ss=None):
    """Render the extension icon (rounded orange tile with an isometric cube) as RGBA PNG."""
    top_bg, bot_bg = _hex("#ff9a3c"), _hex("#e8630a")
    cx, cy = size / 2.0, size * 0.52
    w, h = size * 0.245, size * 0.285
    cube = [
        # (polygon, fill colour) - painted back to front
        ([(cx, cy - h * 1.14), (cx + w, cy - h * 0.57), (cx, cy), (cx - w, cy - h * 0.57)], _hex("#fff8ec")),   # top
        ([(cx - w, cy - h * 0.57), (cx, cy), (cx, cy + h * 1.14), (cx - w, cy + h * 0.57)], _hex("#ffd9ad")),   # left
        ([(cx + w, cy - h * 0.57), (cx + w, cy + h * 0.57), (cx, cy + h * 1.14), (cx, cy)], _hex("#f7b06a")),   # right
    ]
    margin, radius = size * 0.045, size * 0.21
    ss = ss or (2 if size > 256 else 3)
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            r = g = b = a = 0.0
            for sy in range(ss):
                y = py + (sy + 0.5) / ss
                for sx in range(ss):
                    x = px + (sx + 0.5) / ss
                    if not _in_rounded_rect(x, y, margin, margin, size - margin, size - margin, radius):
                        continue
                    t = y / size
                    cr = top_bg[0] + (bot_bg[0] - top_bg[0]) * t
                    cg = top_bg[1] + (bot_bg[1] - top_bg[1]) * t
                    cb = top_bg[2] + (bot_bg[2] - top_bg[2]) * t
                    for pts, col in cube:
                        if _in_poly(x, y, pts):
                            cr, cg, cb = col
                            break
                    r += cr
                    g += cg
                    b += cb
                    a += 1.0
            if a == 0:
                row += b"\x00\x00\x00\x00"
            else:
                row += bytes((int(round(r / a)), int(round(g / a)), int(round(b / a)), int(round(255 * a / (ss * ss)))))
        rows.append(bytes(row))

    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def _first_sentence(text):
    text = text.strip()
    idx = text.find(". ")
    return (text[: idx + 1] if idx != -1 else text).strip()


def mcpb_manifest(mod):
    return {
        "manifest_version": "0.3",
        "name": "shadevane",
        "display_name": "Shadevane",
        "version": mod.SERVER_VERSION,
        "description": DESCRIPTION,
        "long_description": LONG_DESCRIPTION,
        "author": {"name": "Zain"},
        "license": "MIT",
        "icon": "icon.png",
        "server": {
            "type": "python",
            "entry_point": "server/shadevane_mcp_server.py",
            "mcp_config": {
                "command": "python",
                "args": ["${__dirname}/server/shadevane_mcp_server.py"],
                "env": {
                    "SHADEVANE_URL": "${user_config.bridge_url}",
                    "SHADEVANE_TOKEN": "${user_config.bridge_token}",
                },
            },
        },
        "tools": [{"name": t["name"], "description": _first_sentence(t["description"])} for t in mod.TOOLS],
        "tools_generated": False,
        "keywords": KEYWORDS,
        "compatibility": {
            "platforms": ["darwin", "win32", "linux"],
            "runtimes": {"python": ">=3.8,<4.0"},
        },
        "user_config": {
            "bridge_url": {
                "type": "string",
                "title": "Bridge URL (optional)",
                "description": "Leave empty to find the bridge automatically. Set e.g. http://127.0.0.1:9876 only if auto-discovery fails.",
                "default": "",
            },
            "bridge_token": {
                "type": "string",
                "title": "Bridge token (optional)",
                "description": "Leave empty to use the token from the auto-discovered bridge file.",
                "sensitive": True,
                "default": "",
            },
        },
    }


def _copy(src, dst):
    if dst.exists() and os.path.samefile(src, dst):
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def _copy_tree(src_dir, dst_dir):
    """Sync a reference folder into a skill package (without copying bytecode caches)."""
    if not src_dir.is_dir():
        return
    dst_dir.mkdir(parents=True, exist_ok=True)
    for file in sorted(src_dir.rglob("*")):
        if not file.is_file() or "__pycache__" in file.parts:
            continue
        _copy(file, dst_dir / file.relative_to(src_dir))


def _npx(args):
    exe = shutil.which("npx") or shutil.which("npx.cmd")
    if not exe:
        return None
    return subprocess.run([exe, "--yes", "@anthropic-ai/mcpb", *args], text=True, capture_output=True)


def _zip_dir(src_dir, zip_path, arc_root):
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(src_dir.rglob("*")):
            if not file.is_file() or "__pycache__" in file.parts or file.suffix.lower() == ".zip":
                continue  # never pack stray build artifacts or caches into the bundle
            zf.write(file, arcname=f"{arc_root}/{file.relative_to(src_dir).as_posix()}")
    return zip_path


def build_mcpb(mod, pack=True):
    out_dir = CLAUDE / "mcpb"
    # `mcpb pack` archives the whole folder, so strip any bytecode caches first.
    for cache in out_dir.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    _copy(SERVER_SRC, out_dir / "server" / "shadevane_mcp_server.py")
    # Content served over MCP: references as resources, templates/skills/agents as prompts.
    _copy_tree(ROOT / "references", out_dir / "references")
    _copy_tree(ROOT / "templates" / "prompts", out_dir / "prompts")
    _copy_tree(ROOT / "skills", out_dir / "skills")
    _copy_tree(ROOT / "agents", out_dir / "agents")
    _copy_tree(ROOT / "assets", out_dir / "assets")
    make_icon(out_dir / "icon.png")
    manifest = mcpb_manifest(mod)
    (out_dir / "manifest.json").write_bytes((json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(f"[mcpb] wrote {out_dir.relative_to(ROOT)} (manifest, icon.png, server/, references/, prompts/, skills/, agents/, assets/)")
    if not pack:
        return None
    bundle = DIST / "shadevane.mcpb"
    res = _npx(["validate", str(out_dir / "manifest.json")])
    if res is None:
        print("[mcpb] npx not found - skipping validate/pack (the folder is still installable via 'Install Unpacked Extension')")
        return None
    if res.returncode != 0:
        print("[mcpb] VALIDATION FAILED:\n" + (res.stdout + res.stderr)[-2000:])
        raise SystemExit(1)
    res = _npx(["pack", str(out_dir), str(bundle)])
    if res.returncode != 0:
        print("[mcpb] PACK FAILED:\n" + (res.stdout + res.stderr)[-2000:])
        raise SystemExit(1)
    print(f"[mcpb] packed {bundle.relative_to(ROOT)} ({bundle.stat().st_size // 1024} KB)")
    return bundle


def sync_plugin_and_skill(mod):
    """Copy the single sources (MCP engine, SKILL.md, CLI) into the plugin and skill trees."""
    skill_src = CLAUDE / "skill" / "shadevane"
    plugin_skill = CLAUDE / "plugin" / "shadevane" / "skills" / "shadevane"
    for base in (skill_src, plugin_skill):
        _copy(SERVER_SRC, base / "scripts" / "shadevane_mcp_server.py")
        _copy(CLAUDE / "skill" / "shadevane" / "scripts" / "shadevane_cli.py", base / "scripts" / "shadevane_cli.py")
        _copy(CLAUDE / "skill" / "shadevane" / "SKILL.md", base / "SKILL.md")
        _copy_tree(ROOT / "references", base / "references")
        _copy_tree(ROOT / "templates" / "prompts", base / "prompts")
        _copy_tree(ROOT / "skills", base / "skills")
        _copy_tree(ROOT / "agents", base / "agents")
        _copy_tree(ROOT / "assets", base / "assets")
    # The plugin's MCP server resolves content from the plugin root, not from skills/shadevane/.
    plugin_root = CLAUDE / "plugin" / "shadevane"
    _copy_tree(ROOT / "skills", plugin_root / "skills")
    _copy_tree(ROOT / "agents", plugin_root / "agents")
    _copy_tree(ROOT / "assets", plugin_root / "assets")
    _copy(SERVER_SRC, plugin_root / "server" / "shadevane_mcp_server.py")
    make_icon(plugin_root / ".claude-plugin" / "icon.png", size=512)

    # Keep versions in sync with the server.
    version = mod.SERVER_VERSION
    pj = CLAUDE / "plugin" / "shadevane" / ".claude-plugin" / "plugin.json"
    data = json.loads(pj.read_text(encoding="utf-8"))
    data["version"] = version
    pj.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    mj = CLAUDE / "plugin" / ".claude-plugin" / "marketplace.json"
    data = json.loads(mj.read_text(encoding="utf-8"))
    for entry in data.get("plugins", []):
        if entry.get("name") == "shadevane":
            entry["version"] = version
    mj.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def build_zips():
    DIST.mkdir(parents=True, exist_ok=True)
    skill_zip = _zip_dir(CLAUDE / "skill" / "shadevane", DIST / "shadevane-skill.zip", "shadevane")
    plugin_zip = _zip_dir(CLAUDE / "plugin", DIST / "shadevane-claude-code-plugin.zip", "shadevane-plugin")
    for z in (skill_zip, plugin_zip):
        print(f"[zip]  {z.relative_to(ROOT)} ({z.stat().st_size // 1024} KB)")
    return skill_zip, plugin_zip


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-pack", action="store_true", help="skip mcpb validate/pack (no npx needed)")
    args = parser.parse_args(argv)

    mod = load_server()
    sync_plugin_and_skill(mod)
    build_mcpb(mod, pack=not args.no_pack)
    build_zips()
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
