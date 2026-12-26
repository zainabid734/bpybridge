# Blender (Claude Code plugin)

Drive a live Blender window from Claude Code through **Blender Agent Bridge**. The plugin bundles:

- an MCP server (`server/blender_mcp_server.py`, pure Python stdlib) exposing 18 tools for
  inspecting, modelling, materialing, lighting, rendering and exporting in Blender;
- a **blender** skill (`skills/blender/SKILL.md`) with the working loop, conventions, recipes and
  a fallback CLI (`scripts/blender_bridge.py`) that talks to the bridge directly.

## Requirements

Blender must be open with the **Blender Agent Bridge** add-on enabled (it auto-starts the bridge
about 3 seconds after launch). Nothing else to install — the server uses only the Python standard
library and auto-discovers the bridge port and token.

## Install

From your clone of the Blender Agent Bridge repo (use the absolute path to the `claude/plugin` folder):

```bash
claude plugin marketplace add "/absolute/path/to/blender-agent-bridge/claude/plugin"
claude plugin install blender@blender-agent-bridge
```

Then start Claude Code in any folder and type `/mcp` — `blender` should show as connected.

**Platform note:** `.mcp.json` launches the server with `py -3` (the Windows Python launcher).
On macOS/Linux change `"command": "py"` to `"command": "python3"` and drop the `"-3"` arg, i.e.
`"args": ["${CLAUDE_PLUGIN_ROOT}/server/blender_mcp_server.py"]`. (`scripts/install_mcp.py` at the
repo root does this automatically for every agent it configures.)

## Use

Just ask, e.g. *"Use the blender tools to model a low-poly desk lamp, light it warmly, render a
preview and show me."* The skill teaches Claude to inspect first, preview cheaply, look at the
render, then iterate and save/export.
