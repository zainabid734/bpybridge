# Shadevane (Claude Code plugin)

Drive a live Blender window from Claude Code through **Shadevane**. The plugin bundles:

- an MCP server (`server/shadevane_mcp_server.py`, pure Python stdlib) exposing 31 tools for
  inspecting, modelling, materialing, lighting, rendering and exporting in Blender;
- a **shadevane** skill (`skills/shadevane/SKILL.md`) with the working loop, conventions, recipes,
  bundled `references/` (tool cookbook, materials/lighting, safety, compatibility), and a fallback
  CLI (`scripts/shadevane_cli.py`) that talks to the bridge directly.

## Requirements

Blender must be open with the **Shadevane** add-on enabled (it auto-starts the bridge
about 1.5 seconds after launch). Nothing else to install — the server uses only the Python standard
library and auto-discovers the bridge port and token.

## Install

From your clone of the Shadevane repo (use the absolute path to the `claude/plugin` folder):

```bash
claude plugin marketplace add "/absolute/path/to/shadevane/claude/plugin"
claude plugin install shadevane@shadevane
```

Then start Claude Code in any folder and type `/mcp` — `shadevane` should show as connected.

**Platform note:** Windows' `py -3` launcher and macOS/Linux's `python3` are mutually exclusive, so
the committed `.mcp.json` targets Windows out of the box. On macOS/Linux, run the bundled helper
once to adapt it (no manual JSON editing needed):

```bash
python3 scripts/setup_mcp.py            # macOS / Linux
# (Windows users can verify with: py -3 scripts/setup_mcp.py --check)
```

It writes:
```json
{
  "mcpServers": {
    "shadevane": {
      "command": "python3",
      "args": ["${CLAUDE_PLUGIN_ROOT}/server/shadevane_mcp_server.py"]
    }
  }
}
```
(On Windows the command is `"py"` with args `["-3", "${CLAUDE_PLUGIN_ROOT}/server/shadevane_mcp_server.py"]`.)

## Use

Just ask, e.g. *"Use the shadevane tools to model a low-poly desk lamp, light it warmly, render a
preview and show me."* The skill teaches Claude to inspect first, preview cheaply, look at the
render, then iterate and save/export.
