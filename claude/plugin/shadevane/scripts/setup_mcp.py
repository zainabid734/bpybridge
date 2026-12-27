#!/usr/bin/env python3
"""Write the platform-correct .mcp.json for the Claude Code plugin.

Windows' ``py -3`` launcher and macOS/Linux's ``python3`` are mutually
exclusive, so a single static .mcp.json cannot launch the MCP server on every
OS. Run this stdlib helper once after installing the plugin:

    py -3 scripts/setup_mcp.py           # Windows
    python3 scripts/setup_mcp.py         # macOS / Linux

Options:
    --check                          only verify .mcp.json matches this platform (exit 1 if not)
    --print                          print the expected config as JSON without writing
    --platform {win32,darwin,linux}  override OS detection (useful for testing)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
MCP_CONFIG = PLUGIN_ROOT / ".mcp.json"
SERVER_ARG = "${CLAUDE_PLUGIN_ROOT}/server/shadevane_mcp_server.py"


def expected_config(platform):
    """Return the .mcp.json contents appropriate for ``platform``."""
    if platform == "win32":
        entry = {"command": "py", "args": ["-3", SERVER_ARG]}
    else:
        entry = {"command": "python3", "args": [SERVER_ARG]}
    return {"mcpServers": {"shadevane": entry}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="verify .mcp.json matches this platform without writing")
    parser.add_argument("--print", dest="print_config", action="store_true", help="print the expected config without writing")
    parser.add_argument("--platform", choices=["win32", "darwin", "linux"], default=sys.platform)
    args = parser.parse_args(argv)

    expected = expected_config(args.platform)
    if args.print_config:
        print(json.dumps(expected, indent=2))
        return 0

    actual = None
    if MCP_CONFIG.exists():
        try:
            actual = json.loads(MCP_CONFIG.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            actual = None

    launcher = "py -3" if args.platform == "win32" else "python3"
    if args.check:
        if actual == expected:
            print(f"[OK] {MCP_CONFIG.name} matches {args.platform}")
            return 0
        print(f"[FAIL] {MCP_CONFIG.name} does not match {args.platform}. Run: {launcher} scripts/setup_mcp.py")
        return 1

    MCP_CONFIG.write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[OK] wrote {MCP_CONFIG} for {args.platform} ({expected['mcpServers']['shadevane']['command']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
