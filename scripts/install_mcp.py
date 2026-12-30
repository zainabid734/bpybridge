#!/usr/bin/env python3
"""Register the Blender MCP server in the desktop AI agents installed on this machine.

Supported clients (auto-detected when --client is omitted):
    antigravity     ~/.gemini/antigravity/mcp_config.json        (JSON  mcpServers)
    codex           ~/.codex/config.toml                         (TOML  [mcp_servers.shadevane])
    claude-desktop  %APPDATA%/Claude/claude_desktop_config.json  (JSON  mcpServers)
    cursor          ~/.cursor/mcp.json                           (JSON  mcpServers)
    claude-code     `claude mcp add --scope user ...`            (CLI)

Existing config files are backed up next to the original as
``<name>.bak-YYYYmmdd-HHMMSS`` before being modified, and other MCP servers in
them are left untouched.

Usage:
    python scripts/install_mcp.py                 # detected clients only
    python scripts/install_mcp.py --client all    # every known client
    python scripts/install_mcp.py --client cursor --client codex
    python scripts/install_mcp.py --dry-run       # show what would change
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER_PATH = ROOT / "mcp_server" / "shadevane_mcp_server.py"
SERVER_NAME = "shadevane"
ALL_CLIENTS = ("antigravity", "codex", "claude-desktop", "cursor", "claude-code")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def home():
    return Path.home()


def claude_desktop_config_path():
    """Locate the claude_desktop_config.json that Claude Desktop actually reads.

    Windows has three generations of config location:
      * classic installer ........ %APPDATA%\\Claude\\claude_desktop_config.json
      * MSIX, virtualised AppData  %LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude\\
      * newer MSIX builds ........ %LOCALAPPDATA%\\Claude-Data\\claude_*\\claude_desktop_config.json
    The newest file that exists wins; if none exists we fall back to the classic path.
    """
    if os.name != "nt":
        if sys.platform == "darwin":
            return home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        return home() / ".config" / "Claude" / "claude_desktop_config.json"

    appdata = Path(os.environ.get("APPDATA", home() / "AppData" / "Roaming"))
    local = Path(os.environ.get("LOCALAPPDATA", home() / "AppData" / "Local"))
    classic = appdata / "Claude" / "claude_desktop_config.json"

    data_root = local / "Claude-Data"
    migrated_dirs = []
    if data_root.is_dir():
        # Newer MSIX builds name the profile "anthropicpbc.claude_<hash>" or "claude_<hash>".
        migrated_dirs = sorted(
            (d for d in data_root.iterdir() if d.is_dir() and "claude" in d.name.lower()),
            key=lambda d: d.stat().st_mtime, reverse=True,
        )
    for folder in migrated_dirs:  # newest first
        cfg = folder / "claude_desktop_config.json"
        if cfg.exists():
            return cfg

    virtualised = sorted((local / "Packages").glob("Claude_*/LocalCache/Roaming/Claude/claude_desktop_config.json"))
    if virtualised:
        return virtualised[0]
    if classic.exists():
        return classic
    # Nothing exists yet: if the app left its "data moved" marker in the old folder, create the file in Claude-Data.
    marker = list((local / "Packages").glob("Claude_*/LocalCache/Roaming/Claude/.user-data-left.*"))
    if migrated_dirs and marker:
        return migrated_dirs[0] / "claude_desktop_config.json"
    return classic


def client_paths():
    return {
        "antigravity": home() / ".gemini" / "antigravity" / "mcp_config.json",
        "codex": home() / ".codex" / "config.toml",
        "claude-desktop": claude_desktop_config_path(),
        "cursor": home() / ".cursor" / "mcp.json",
    }


def is_installed(client):
    if client == "claude-code":
        return bool(shutil.which("claude")) or (home() / ".claude").exists()
    path = client_paths()[client]
    # The config file may not exist until the client is first run; the data folder is the signal.
    return path.exists() or path.parent.exists()


def pick_python():
    """Return (command, extra_args) that reliably launches Python 3 on this machine."""
    if os.name == "nt":
        py = shutil.which("py")
        if py:
            return py, ["-3"]
    found = shutil.which("python3") or shutil.which("python")
    if found:
        return found, []
    return sys.executable, []


def make_entry():
    command, extra = pick_python()
    return {"command": command, "args": extra + [SERVER_PATH.as_posix()]}


def backup(path):
    if not path.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, target)
    return target


# ---------------------------------------------------------------------------
# JSON clients (Claude Desktop, Cursor, Antigravity)
# ---------------------------------------------------------------------------

def install_json(path, entry, dry_run=False):
    data = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8").strip()
        if raw:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"{path} is not valid JSON ({exc}). Fix it manually or paste the snippet from configs/."
                )
            if not isinstance(data, dict):
                raise RuntimeError(f"{path} does not contain a JSON object; refusing to modify it.")
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise RuntimeError(f"'mcpServers' in {path} is not an object; refusing to modify it.")
    existed = SERVER_NAME in servers
    servers[SERVER_NAME] = entry
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        bak = backup(path)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        bak = None
    return {"path": path, "backup": bak, "replaced": existed}


# ---------------------------------------------------------------------------
# Codex (TOML)
# ---------------------------------------------------------------------------

def _toml_str(value):
    if "'" not in value and "\n" not in value and "\\" not in value:
        return f"'{value}'"
    return json.dumps(value)  # JSON string escaping is valid TOML basic-string escaping


def install_codex(path, entry, dry_run=False):
    block = (
        f"[mcp_servers.{SERVER_NAME}]\n"
        f"command = {_toml_str(entry['command'])}\n"
        f"args = [{', '.join(_toml_str(a) for a in entry['args'])}]\n"
        # Codex aborts MCP tool calls after 60 s by default; renders need much longer.
        "startup_timeout_sec = 30\n"
        "tool_timeout_sec = 900\n"
    )
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    pattern = re.compile(rf"(?ms)^\[mcp_servers\.{re.escape(SERVER_NAME)}\]\s*\n.*?(?=^\[|\Z)")
    match = pattern.search(text)
    if match:
        tail = text[match.end():]
        new_text = text[:match.start()] + block + ("\n" + tail if tail.strip() else "")
    else:
        new_text = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block
    new_text = new_text.rstrip("\n") + "\n"
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        bak = backup(path)
        path.write_text(new_text, encoding="utf-8")
    else:
        bak = None
    return {"path": path, "backup": bak, "replaced": bool(match)}


# ---------------------------------------------------------------------------
# Claude Code (official CLI)
# ---------------------------------------------------------------------------

def install_claude_code(entry, dry_run=False):
    claude = shutil.which("claude")
    if not claude:
        return {"path": None, "backup": None, "replaced": False, "note": "claude CLI not found on PATH - skipped"}
    if dry_run:
        return {"path": None, "backup": None, "replaced": False, "note": f"would run: claude mcp add --scope user {SERVER_NAME} -- ..."}
    # Remove a previous registration so the command is idempotent, then add.
    subprocess.run([claude, "mcp", "remove", "--scope", "user", SERVER_NAME], capture_output=True, text=True)
    proc = subprocess.run(
        [claude, "mcp", "add", "--scope", "user", SERVER_NAME, "--", entry["command"], *entry["args"]],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    note = (proc.stdout + proc.stderr).strip().splitlines()
    return {"path": Path("claude user config"), "backup": None, "replaced": False, "note": note[-1] if note else f"exit {proc.returncode}"}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None):
    global SERVER_NAME
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--client", action="append", choices=list(ALL_CLIENTS) + ["all"], default=None,
                        help="client to configure (repeatable). Default: auto-detect installed clients.")
    parser.add_argument("--name", default=SERVER_NAME, help="MCP server name (default: shadevane)")
    parser.add_argument("--dry-run", action="store_true", help="show what would change without writing files")
    args = parser.parse_args(argv)

    SERVER_NAME = args.name
    if not SERVER_PATH.exists():
        raise SystemExit(f"MCP server not found at {SERVER_PATH}")

    if args.client:
        clients = list(ALL_CLIENTS) if "all" in args.client else list(dict.fromkeys(args.client))
    else:
        clients = [c for c in ALL_CLIENTS if is_installed(c)]
        if not clients:
            print("No known AI agents detected. Use --client all (or name specific clients) to configure anyway.")
            return 1

    entry = make_entry()
    print(f"MCP server : {SERVER_PATH}")
    print(f"Launch cmd : {entry['command']} {' '.join(entry['args'])}")
    print(f"Clients    : {', '.join(clients)}{' (dry run)' if args.dry_run else ''}\n")

    paths = client_paths()
    failures = 0
    for client in clients:
        try:
            if client == "codex":
                res = install_codex(paths["codex"], entry, args.dry_run)
            elif client == "claude-code":
                res = install_claude_code(entry, args.dry_run)
            else:
                res = install_json(paths[client], entry, args.dry_run)
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"[FAIL] {client}: {exc}")
            continue
        if res.get("note") and res.get("path") is None:
            print(f"[SKIP] {client}: {res['note']}")
            continue
        action = "Updated" if res["replaced"] else "Added"
        print(f"[OK]   {client}: {action} '{SERVER_NAME}' -> {res['path']}")
        if res["backup"]:
            print(f"       backup: {res['backup']}")
        if res.get("note"):
            print(f"       {res['note']}")
    print("\nRestart the agent (or reload its MCP servers) and open Blender - the 'shadevane' tools will appear.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
