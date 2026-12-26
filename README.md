# Blender Agent Bridge

[![CI](https://github.com/zainabid734/blender-agent-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/zainabid734/blender-agent-bridge/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Blender 3.6+](https://img.shields.io/badge/Blender-3.6%2B%20%7C%204.x-orange.svg)](https://www.blender.org/)

Let **Claude, Codex, Cursor, Antigravity** — or any MCP-capable AI agent — build models, materials and whole scenes inside a **live Blender session**.

You keep working in Blender; the agent connects over MCP, sees the scene, builds geometry, renders previews and checks its own work visually.

![Demo scene rendered through the bridge](dist/demo_render.png)

*The scene above was built and rendered entirely through the bridge by [`examples/demo_scene.py`](examples/demo_scene.py) — no manual clicks.*

---

## How it works

```
┌──────────────────────────┐   MCP (stdio, JSON-RPC)   ┌────────────────────────────┐   HTTP POST /rpc     ┌────────────────────────────────┐
│  Claude Desktop / Codex  │◄─────────────────────────►│  blender_mcp_server.py     │◄────────────────────►│  Blender add-on                │
│  Cursor / Antigravity …  │   tools/list, tools/call  │  (zero dependencies)       │  localhost + token   │  ┌──────────────────────────┐  │
└──────────────────────────┘                           └────────────────────────────┘                      │  │ HTTP thread → job queue  │  │
                                                                                                            │  │ main thread (timer) pump │  │
                                                                                                            │  └────────────┬─────────────┘  │
                                                                                                            │        bpy.ops / bpy.data      │
                                                                                                            └────────────────────────────────┘
```

* **Add-on (`blender_addon/blender_agent_bridge`)** — runs a tiny HTTP JSON-RPC server on `127.0.0.1` (default port `9876`, next free port if busy). Socket threads never touch `bpy`: every request is queued and executed on Blender's **main thread** by a persistent `bpy.app.timers` callback, so it is safe while you keep using the UI.
* **MCP server (`mcp_server/blender_mcp_server.py`)** — a single file, **pure Python standard library** (no `pip install`). Any agent that speaks MCP over stdio can launch it.
* **Discovery** — while running, the add-on writes `%TEMP%/blender-agent-bridge.json` (port + random per-session token + pid). The MCP server reads it automatically, so you never configure ports or tokens.
* **Security** — binds `127.0.0.1` only, every request needs the session token, and arbitrary Python can be switched off in the add-on preferences.

## Requirements

| | |
|---|---|
| Blender | 3.6 or newer (developed and tested on **4.0.2**; 4.2+ EEVEE Next supported) |
| Python | 3.8+ for the MCP server and scripts (only the standard library is used) |
| Agent | Any MCP client: Claude Desktop, Claude Code, Codex CLI, Cursor, Antigravity, Windsurf, Cline, Zed, … |

## Quick start

Run from the repo root (close Blender first if it is open):

```bash
python scripts/install_addon.py   # 1. installs + enables the add-on in your Blender (auto-detects blender.exe)
python scripts/install_mcp.py     # 2. registers the MCP server in the AI agents found on this machine
```

3. Open Blender → 3D Viewport → press **N** → **Blender Agent** tab. The bridge starts automatically (green "Bridge running").
4. Restart your agent and ask something like:

> *"Use the blender tools to model a low-poly coffee mug on a wooden table, light it with warm light, render it, and show me the result."*

To check the connection at any time:

```bash
python mcp_server/blender_mcp_server.py --check
# [OK] Connected to Blender 4.0.2 via bridge 0.1.0
#      file: (unsaved) | scene: Scene | objects: 3 | engine: BLENDER_EEVEE
```

### Manual add-on install

If you prefer the Blender UI: build the zip with `python scripts/build_addon.py`, then **Edit → Preferences → Add-ons → Install… →** pick `dist/blender_agent_bridge-0.1.0.zip` → enable **Blender Agent Bridge**. (Blender 4.2+ may call it a "legacy add-on" — it works fine.)

### Add-on preferences & sidebar

| Setting | Default | Meaning |
|---|---|---|
| Bridge port | `9876` | Preferred port; the next 19 free ports are tried if busy |
| Start bridge with Blender | on | Auto-start ~1.5 s after Blender loads |
| Require access token | on | Random token per session, stored in the discovery file |
| Allow `run_python` tool | on | Turn off to restrict agents to the high-level tools |
| Output folder | system temp | Where relative render / export / save paths are written |

The **Blender Agent** sidebar tab shows status, port, request counter, last tool, last error, and Start/Stop buttons.

## Claude-native install (extension · plugin · skill)

Instead of hand-editing MCP config, you can add the bridge to Claude from a single file. All three are built from the same sources by `python scripts/build_claude_bundles.py` (outputs in `dist/`):

| Format | File / folder | Where it works | How to install |
|---|---|---|---|
| **Desktop extension (MCPB)** | `dist/blender-agent-bridge.mcpb` (unpacked source: `claude/mcpb/`) | Claude Desktop — every chat | Claude Desktop app menu (☰) → **Extensions → Install Extension…** → pick the `.mcpb` → confirm **Install Extension?** · or **Extensions → Install Unpacked Extension…** → choose the `claude/mcpb` folder |
| **Claude Code plugin** | `claude/plugin/` (or `dist/blender-claude-code-plugin.zip`) | Claude Code, including the **Code** tab in Desktop | `claude plugin marketplace add "<repo>/claude/plugin"` then `claude plugin install blender@blender-agent-bridge` |
| **Skill zip** | `dist/blender-skill.zip` | Claude Desktop (and Claude Code skills) | Claude Desktop → **Settings → Capabilities → Skills → Upload skill** → pick the zip → confirm **Upload** |

### What each one gives you

* **Extension (`.mcpb`)** — the 18 MCP tools as a native Claude Desktop extension. The manifest uses `server.type: "python"` so Claude Desktop runs it on its own managed Python runtime (nothing to install, no config file to edit); the bundled server auto-discovers the bridge port + token. Two optional settings (**Bridge URL**, **Bridge token**) are shown at install time — leave both empty for auto-discovery. `mcpb validate` passes and the packed bundle was unpacked and driven against live Blender (handshake, 18 tools, create/inspect/delete).
* **Plugin** — one install gives you both the MCP server (`.mcp.json`) and the **blender** skill (`skills/blender/SKILL.md` + CLI fallback). `claude plugin validate` passes. After install it appears in `claude mcp list` as `plugin:blender:blender`. On macOS/Linux edit `claude/plugin/blender/.mcp.json` to `"command": "python3"` with args `["${CLAUDE_PLUGIN_ROOT}/server/blender_mcp_server.py"]`.
* **Skill zip** — the "upload a zip with SKILL.md" format. A skill cannot register an MCP server, so this one bundles `scripts/blender_bridge.py`, a stdlib CLI over the same engine: Claude runs `python scripts/blender_bridge.py call create_primitive '{…}'` against the live bridge. It works wherever Claude can run Python on this machine and reach `127.0.0.1` (Claude Code, Desktop on the host). When the `blender` MCP tools are also present, the skill tells Claude to prefer them.

### Which one should I use?

* **Claude Desktop only** → the **`.mcpb` extension** is the most reliable: tools show up as native tools and rendered images come back inline.
* **Claude Code** → the **plugin** (tools + skill in one install, survives across projects).
* **You just want a zip to upload** → the **skill zip**; pair it with the extension or plugin for the best experience.

### Rebuilding

```bash
python scripts/build_claude_bundles.py            # manifest + icon + .mcpb (via npx @anthropic-ai/mcpb) + both zips
python scripts/build_claude_bundles.py --no-pack  # skip npx validate/pack; folder still installable unpacked
```

Sources: `claude/skill/blender/SKILL.md` (shared by the skill zip and the plugin), `claude/skill/blender/scripts/blender_bridge.py`, `claude/plugin/`; generated: `claude/mcpb/` (`manifest.json`, `icon.png`, `server/`).

## Connecting agents manually

`scripts/install_mcp.py` does this for you (backing up every config file it touches). If you prefer to edit by hand, use `"command": "python"` (or the `py` launcher on Windows) with the absolute path to `mcp_server/blender_mcp_server.py`:

| Agent | Config file | Format |
|---|---|---|
| Claude Desktop | classic: `%APPDATA%\Claude\claude_desktop_config.json` · Store/MSIX builds: `%LOCALAPPDATA%\Claude-Data\claude_*\claude_desktop_config.json` (auto-detected by `install_mcp.py`) | `mcpServers` JSON — see [`configs/claude_desktop_config.json`](configs/claude_desktop_config.json) |
| Cursor | `~/.cursor/mcp.json` or `.cursor/mcp.json` | `mcpServers` JSON — see [`configs/cursor_mcp.json`](configs/cursor_mcp.json) |
| Antigravity | `~/.gemini/antigravity/mcp_config.json` | `mcpServers` JSON — see [`configs/antigravity_mcp_config.json`](configs/antigravity_mcp_config.json) |
| Codex CLI | `~/.codex/config.toml` | `[mcp_servers.blender]` — see [`configs/codex_config.toml`](configs/codex_config.toml) |
| Claude Code | — | Plugin (recommended): see [Claude-native install](#claude-native-install-extension--plugin--skill) · or `claude mcp add --scope user blender -- python "…/blender_mcp_server.py"` |

Installer options: `python scripts/install_mcp.py --client all`, `--client cursor --client codex`, `--name blender`, `--dry-run`.

Environment overrides for the MCP server (rarely needed): `BLENDER_AGENT_BRIDGE_URL`, `BLENDER_AGENT_BRIDGE_TOKEN`, `BLENDER_MCP_DEBUG=1`.

## Tools exposed to the agent

| Tool | What it does |
|---|---|
| `get_scene_info` | Objects (type, transform, dimensions, materials, modifiers), selection, collections, materials, world, render settings. `detail="full"` adds mesh stats and light/camera data |
| `run_python` | Run arbitrary Python on Blender's main thread (`bpy`, `bmesh`, `mathutils`). `print()` is captured; assign to `result` to return data |
| `create_primitive` | Cube, UV sphere, ico sphere, cylinder, cone, plane, torus, monkey — with transform, shape params, material, collection, smooth shading |
| `modify_object` | Location / rotation (degrees) / scale / rename / visibility / smooth shading |
| `delete_objects` | Delete by name, optionally with children |
| `create_material` | Principled BSDF: base colour, metallic, roughness, emission, alpha, transmission, IOR, coat, sheen, specular |
| `assign_material` | Assign an existing material to an object |
| `add_modifier` | Any modifier (SUBSURF, BEVEL, ARRAY, SOLIDIFY, MIRROR, BOOLEAN, …) with property values; returns the resulting properties |
| `create_camera` | Camera aimed via `look_at` or `rotation`, focal length, becomes scene camera |
| `add_light` | POINT / SUN / SPOT / AREA with energy, colour, size, cone angle, `look_at` |
| `set_render_settings` | Engine (CYCLES / EEVEE / WORKBENCH), resolution, samples, film transparency, frames, camera, world colour/strength, output format |
| `render_image` | Render a still; returns path, size and timing; `include_image=true` returns the picture to the model |
| `get_viewport_screenshot` | PNG of the 3D Viewport exactly as the user sees it (GUI mode); downscales to `max_size` |
| `export_scene` | glb, gltf, fbx, obj, stl — whole scene or selection |
| `import_scene` | glb, gltf, fbx, obj, stl |
| `save_blend` | Save As or save in place |
| `select_objects` | Select objects and set the active object |
| `ping` | Connection check: versions, open file, active scene |

**Conventions** — units are metres; rotations are degrees; colours are hex strings (`"#ff8800"`, sRGB → linear) or linear `[r, g, b]` floats; relative file paths go to the output folder, absolute paths are used as-is. Errors come back as `isError: true` with an explanation and (for unexpected failures) the Blender-side traceback, plus "did you mean" hints for misspelled object/material names.

## The bridge protocol (for custom clients)

Everything the MCP server does is a plain JSON POST, so any script can drive Blender:

```bash
# port + token live in the discovery file
curl -s http://127.0.0.1:9876/health
curl -s -X POST http://127.0.0.1:9876/rpc \
  -H "Content-Type: application/json" -H "X-Bridge-Token: <token>" \
  -d '{"method":"create_primitive","params":{"type":"torus","name":"Ring","material":"#ffc24a"}}'
```

* `POST /rpc` — body `{"method": str, "params": {…}, "timeout": seconds}` → `{"ok": true, "result": …}` or `{"ok": false, "error": {type, message, traceback?}}`.
* `GET /health` — liveness, version, whether a token is required.
* Status codes: `401` bad/missing token, `400` malformed request, `504` main-thread timeout (the request is cancelled), `503` bridge stopping.
* HTTP/1.0-style one request per connection; `127.0.0.1` only.
* Default timeouts: 120 s per call (3600 s max); `render_image` defaults to 600 s in the MCP layer.

## Security notes

* The bridge listens on **localhost only** and every call needs the per-session token written to the temp discovery file.
* `run_python` is **arbitrary code execution inside Blender** — which is also a full Python interpreter on your machine. Treat any agent you connect like a local user. Disable it in the preferences if you only want the high-level tools.
* Only install agents' MCP configs you trust; the token is readable by any process running as your user (that is the point of the discovery file).
* Don't expose the bridge port through tunnels/reverse proxies. For remote use you would add TLS + authentication in front — out of scope for this version.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot reach Blender…` | Is Blender open with the add-on enabled? Check the **Blender Agent** tab (Start Bridge). Run `python mcp_server/blender_mcp_server.py --check`. |
| `rejected the access token` | The bridge was restarted (new token). The MCP server re-reads the discovery file on every call, so this usually means the agent was pointed at an old URL via env vars — unset `BLENDER_AGENT_BRIDGE_URL`/`TOKEN`, or restart the bridge. |
| Tool times out on a long render | Pass a bigger `timeout` (seconds) to the tool, or lower resolution/samples. |
| `Viewport screenshots need Blender's GUI…` | You are in background mode (or no 3D Viewport is open). Use `render_image` instead. |
| EEVEE render fails headless | EEVEE needs a GPU/OpenGL context. Use `engine="CYCLES"` (CPU works headless) in background mode. |
| Blender 4.2+ shows "legacy add-on" warning | Harmless — the add-on still installs and runs. |
| Updated the add-on but old behaviour persists | Restart Blender after re-running `install_addon.py`. |
| `install_addon.py` couldn't find Blender | `python scripts/install_addon.py --blender "D:/Softwares/Blender/blender.exe"` or set `BLENDER_EXE`. |

## Development

```
blender-agent-bridge/
├─ blender_addon/blender_agent_bridge/   # the Blender add-on (legacy layout, 3.6 – 4.x)
│  ├─ __init__.py   bl_info, register/unregister, autostart timer
│  ├─ bridge.py     HTTP server thread, job queue, main-thread pump, discovery file
│  ├─ ops.py        RPC handlers (the actual scene operations)
│  ├─ prefs.py      AddonPreferences
│  └─ ui.py         N-panel + Start/Stop operators
├─ mcp_server/blender_mcp_server.py      # zero-dependency MCP stdio server + tool schemas
├─ claude/           Claude-native packages: skill/ (SKILL.md + CLI), plugin/ (Claude Code marketplace), mcpb/ (generated Desktop extension)
├─ scripts/          build_addon.py · install_addon.py · install_mcp.py · build_claude_bundles.py
├─ configs/          ready-made snippets for each agent
├─ examples/demo_scene.py                # builds + renders the demo picture above
├─ tests/            blender_harness.py (runs inside Blender) + e2e_test.py
├─ .github/workflows/ci.yml              # CI: e2e suite on Ubuntu with Blender 4.0.2 + 4.2.3
├─ CONTRIBUTING.md · CHANGELOG.md
└─ dist/             built add-on zip, Claude bundles (.mcpb / skill zip / plugin zip) + demo outputs
```

```bash
python tests/e2e_test.py                  # 36 checks against real Blender (headless, isolated temp profile)
python examples/demo_scene.py             # build the demo scene in your open Blender session
python scripts/build_addon.py             # rebuild dist/blender_agent_bridge-0.1.0.zip
python scripts/build_claude_bundles.py    # rebuild the Claude .mcpb / skill zip / plugin zip
```

The end-to-end test launches Blender with `--factory-startup` and a throw-away `BLENDER_USER_SCRIPTS` folder (your real setup is untouched), then drives the MCP server over stdio: handshake, all 18 tools, Cycles render, image blocks, glb/obj/fbx/stl export + import round-trip, `.blend` save, `run_python` error paths, token rejection and malformed requests.

**Adding a tool** takes three edits: a `@handler("name")` function in `ops.py`, a schema entry in `TOOLS` in `blender_mcp_server.py`, and a test step in `tests/e2e_test.py`.

## Roadmap ideas

* Undo grouping per agent request + a `get_undo_history` tool
* Animation helpers (keyframes, interpolation, timeline playback)
* Geometry Nodes / material node graph builders
* Asset library browsing and Poly Haven / BlenderKit import
* Multiple Blender instances with named routing
* Optional remote mode (TLS + auth) for headless render farms

## Contributing

Contributions are welcome — see [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to run the tests, add a
new tool, and rebuild the bundles. The end-to-end suite runs in CI on Ubuntu with Blender 4.0.2 and
4.2.3 (`.github/workflows/ci.yml`).

## License

[MIT](LICENSE) © Zain Abid

