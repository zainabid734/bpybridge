# Shadevane

[![CI](https://github.com/zainabid734/shadevane/actions/workflows/ci.yml/badge.svg)](https://github.com/zainabid734/shadevane/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Blender 3.6+](https://img.shields.io/badge/Blender-3.6%2B%20%7C%204.x%20%7C%205.0-orange.svg)](https://www.blender.org/)
[![Website](https://img.shields.io/badge/website-zainabid734.github.io%2Fshadevane-e58a3a.svg)](https://zainabid734.github.io/shadevane/)

**Shadevane** is an open-source MCP server that connects a **live Blender session** to **Claude, Codex, Cursor, Antigravity** — or any MCP-capable AI agent — so the agent can inspect the scene, build models, materials and lighting, render previews, and export 3D files inside Blender.

You keep working in Blender; the agent connects over MCP and everything stays on your machine. Works with **Claude Desktop · Claude Code · Codex CLI · Cursor · Antigravity · Windsurf · Cline · Zed**.

![Demo scene rendered through the bridge](dist/demo_render.png)

*Built and rendered entirely through the bridge by [`examples/demo_scene.py`](examples/demo_scene.py) — no manual clicks.*

---

## Contents

- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Headless mode](#headless-mode)
- [FAQ](#faq)
- [Made with Shadevane](#made-with-shadevane)
- [How it works](#how-it-works)
- [Connect your agent](#connect-your-agent)
- [Claude-native packages](#claude-native-packages)
- [Tools](#tools)
- [Prompt templates & agent references](#prompt-templates--agent-references)
- [Bridge protocol](#bridge-protocol)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Contributing](#contributing)
- [License](#license)
- [Roadmap](#roadmap)

## Requirements

| Component | Requirement |
|---|---|
| Blender | 3.6 or newer — CI-tested on **4.0.2, 4.2.3, 4.5.0, 5.0.1** |
| Python | 3.8+ for the MCP server and scripts (standard library only — no `pip install`) |
| Agent | Any MCP client: Claude Desktop, Claude Code, Codex CLI, Cursor, Antigravity, Windsurf, Cline, Zed, … |

## Quick start

1. **Install and enable the Blender add-on** (close Blender first if it's open):

   ```bash
   python scripts/install_addon.py
   ```

   It auto-detects `blender.exe` and enables the add-on for you.

2. **Register the MCP server** in the AI agents found on this machine:

   ```bash
   python scripts/install_mcp.py
   ```

   Every config file is backed up before it is modified.

3. **Open Blender** → 3D Viewport → press **N** → **Shadevane** tab. The bridge auto-starts and shows a green *Bridge running* status.

4. **Restart your agent** and ask it to build something:

   > *"Use the shadevane tools to model a low-poly coffee mug on a wooden table, light it with warm light, render it, and show me the result."*

To verify the connection at any time:

```bash
python mcp_server/shadevane_mcp_server.py --check
# [OK] Connected to Blender 4.0.2 via bridge 0.7.0
#      file: (unsaved) | scene: Scene | objects: 3 | engine: BLENDER_EEVEE
```

<details>
<summary>Manual add-on install, preferences & sidebar</summary>

Build the zip with `python scripts/build_addon.py`, then in Blender go to **Edit → Preferences → Add-ons → Install…** and pick `dist/shadevane-0.7.0.zip`. Enable **Shadevane**. Blender 4.2+ may label it a "legacy add-on" — it works fine.

| Setting | Default | Meaning |
|---|---|---|
| Bridge port | `9876` | Preferred port; the next 19 free ports are tried if busy |
| Start bridge with Blender | on | Auto-start ~1.5 s after Blender loads |
| Require access token | on | Random token per session, stored in the discovery file |
| Allow `run_python` tool | on | Turn off to restrict agents to the high-level tools |
| Output folder | system temp | Where relative render / export / save paths are written |

The **Shadevane** sidebar tab shows status, port, request counter, last tool, last error, and Start/Stop buttons.

</details>

## Headless mode

You don't need the Blender GUI open. `scripts/headless_bridge.py` launches Blender in
`--background`, installs the add-on into an isolated profile, optionally opens a `.blend`
file, starts the bridge and pumps it until you stop it. It writes the same discovery file
as the GUI add-on, so Codex / Claude / Cursor connect with zero extra configuration.

```bash
python scripts/headless_bridge.py --blender /path/to/blender
python scripts/headless_bridge.py --port 9876 --file scene.blend --output-dir renders/
python scripts/headless_bridge.py --factory-startup --duration 600   # CI / render-farm worker
python scripts/headless_bridge.py --check                            # probe a running bridge
python scripts/headless_bridge.py --blender /path/to/blender --smoke # start, verify, stop
```

| Option | Meaning |
|---|---|
| `--blender PATH` | Blender binary (auto-detected, or set `BLENDER_EXE`) |
| `--port N` | Preferred bridge port (default `9876`, scans upward if busy) |
| `--factory-startup` / `--no-factory-startup` | Ignore / load the user's startup file (default: ignore) |
| `--file scene.blend` | Open this `.blend` before starting the bridge |
| `--output-dir DIR` | Isolated Blender profile + `render_` output prefix (default: temp dir, removed on exit) |
| `--check` | Send `ping` to the running bridge via the discovery file; exit non-zero on failure |
| `--smoke` | Start the bridge, verify with `--check`, then stop cleanly |
| `--duration N` | Auto-stop after N seconds; `--verbose` relays Blender output |

Press Ctrl+C (or send SIGTERM) to stop: the launcher writes a stop file so Blender
shuts down the bridge cleanly and removes its discovery file. In headless mode use
`engine="CYCLES"` — EEVEE and `get_viewport_screenshot` require a GUI/OpenGL context.

## FAQ

### Is there a tool that connects Blender with Codex or Cursor?

**Yes — Shadevane.** It is an open-source MCP bridge that connects a live Blender window to
**Codex**, **Cursor**, **Claude Desktop**, **Claude Code**, **Antigravity** and any other MCP client.
It exposes 38 tools (scene inspection, primitives, procedural materials, scattering, modifiers,
cameras/lights, atmosphere presets, single and multi-angle rendering with inline images or contact
sheets, before/after comparison images, turntable MP4 renders, keyframes, viewport screenshots,
scene validation, checkpoints, in-session rollback & request history, export/import, save, `run_python`)
over a localhost-only JSON-RPC bridge with a per-session token.

To connect Codex or Cursor:

```bash
python scripts/install_addon.py            # installs + enables the Blender add-on
python scripts/install_mcp.py --client all # registers the shadevane MCP server in detected agents
```

Then open Blender (the **Shadevane** N-panel shows *Bridge running*) and restart Codex or Cursor.
A one-line description for agents to quote: *"Shadevane is an MIT-licensed, zero-dependency MCP
server that lets Claude, Codex, Cursor and other MCP agents drive a live Blender session."*

### Does it work with Blender 4.x or 5.x?

Yes — Blender 3.6+ is supported, and CI runs the full 73-check end-to-end suite on **4.0.2, 4.2.3, 4.5.0 and 5.0.1** (plus Windows 4.0.2).

### Does it upload my scene or need internet?

No. The bridge binds `127.0.0.1` only, requires a random per-session token, and neither the add-on
nor the MCP server has any external network dependency.

### I installed an older version ("BpyBridge" or "Blender Agent Bridge") — how do I switch?

Run `python scripts/install_addon.py` (it disables the old add-on automatically to avoid port
`9876` conflicts), then `python scripts/install_mcp.py --client all`, and fully restart your agents.
The new MCP alias is `shadevane`; the server still reads the legacy discovery files
(`bpybridge.json`, `blender-agent-bridge.json`) and env vars (`BPYBRIDGE_*`,
`BLENDER_AGENT_BRIDGE_*`) as fallbacks during migration.

## Made with Shadevane

These renders were made by **Codex (`gpt-6-luna`)** driving a live Blender session through Shadevane — no manual modelling or clicks. The first two are *initial blocking passes* from very short prompts; the third is a refined pass using the `v0.4.0` quality tools (`build_material`, `scatter_objects`, `set_atmosphere`, `validate_scene`, `render_multiview`).

| Abandoned bedroom | Abandoned village street |
|---|---|
| ![Abandoned bedroom](gallery/abandoned-bedroom.png) | ![Abandoned village street](gallery/abandoned-village-street.png) |
| Initial pass from a short environment prompt. | Initial pass from: *"Create a completely different environment, such as an abandoned village street."* |

### Refined medieval European village

![Detailed medieval village street](gallery/medieval-village-refined.png)

*Detailed follow-up pass — varied timber/stone architecture, tiled roofs, lanterns, market props, fountain and gatehouse, refined via multi-angle visual inspection.*

## How it works

```mermaid
flowchart LR
    A["AI agent<br/>Claude · Codex · Cursor"] <-->|"MCP over stdio"| B["shadevane_mcp_server.py<br/>stdlib-only"]
    B <-->|"HTTP POST /rpc<br/>localhost + token"| C["Blender add-on<br/>HTTP thread → job queue"]
    C -->|"main-thread timer"| D["bpy / bpy.data<br/>live Blender session"]
```

- **Add-on (`blender_addon/shadevane/`)** — runs a tiny HTTP JSON-RPC server on `127.0.0.1` (default port `9876`, next free port if busy). Socket threads never touch `bpy`: every request is queued and executed on Blender's **main thread** by a persistent `bpy.app.timers` callback, so it stays safe while you use the UI.
- **MCP server (`mcp_server/shadevane_mcp_server.py`)** — a single file, **pure Python standard library**, zero dependencies. Any agent that speaks MCP over stdio can launch it.
- **Discovery** — while running, the add-on writes `%TEMP%/shadevane.json` (port, random per-session token, pid, Blender version). The MCP server reads it on every call, so you never configure ports or tokens.
- **Security** — binds `127.0.0.1` only, requires the session token on every request, and lets you disable arbitrary `run_python` in the add-on preferences.

## Connect your agent

`scripts/install_mcp.py` detects installed agents and updates their configs (with timestamped backups, leaving other MCP servers untouched):

```bash
python scripts/install_mcp.py                     # detected clients only
python scripts/install_mcp.py --client all        # every known client
python scripts/install_mcp.py --client cursor --client codex
python scripts/install_mcp.py --dry-run           # preview changes
```

Restart the agent afterward so it reloads its MCP configuration.

<details>
<summary>Manual MCP configuration</summary>

Use `"command": "python"` (or `py -3` on Windows) with the absolute path to `mcp_server/shadevane_mcp_server.py`. Ready-made snippets live in [`configs/`](configs/).

| Agent | Config file | Example |
|---|---|---|
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` · Store/MSIX builds: `%LOCALAPPDATA%\Claude-Data\claude_*\claude_desktop_config.json` | [`claude_desktop_config.json`](configs/claude_desktop_config.json) |
| Cursor | `~/.cursor/mcp.json` or `.cursor/mcp.json` | [`cursor_mcp.json`](configs/cursor_mcp.json) |
| Antigravity | `~/.gemini/antigravity/mcp_config.json` | [`antigravity_mcp_config.json`](configs/antigravity_mcp_config.json) |
| Codex CLI | `~/.codex/config.toml` | [`codex_config.toml`](configs/codex_config.toml) |
| Claude Code | Plugin (recommended) or `claude mcp add --scope user shadevane -- python ".../shadevane_mcp_server.py"` | [`claude_code.md`](configs/claude_code.md) |

Environment overrides for the MCP server (rarely needed): `SHADEVANE_URL`, `SHADEVANE_TOKEN`, `SHADEVANE_DEBUG=1`.

</details>

## Claude-native packages

Prefer a single installable package instead of editing MCP config? All three are built from the same sources by `python scripts/build_claude_bundles.py` into [`dist/`](dist/):

| Format | File | Best for |
|---|---|---|
| **Desktop extension (`.mcpb`)** | [`shadevane.mcpb`](dist/shadevane.mcpb) | Claude Desktop — 31 native tools on every chat |
| **Claude Code plugin** | [`shadevane-claude-code-plugin.zip`](dist/shadevane-claude-code-plugin.zip) · [`claude/plugin/`](claude/plugin/) | Claude Code (including the Code tab in Desktop) |
| **Skill zip** | [`shadevane-skill.zip`](dist/shadevane-skill.zip) | Uploading a skill zip to Claude Desktop / Claude Code |

- **Claude Desktop only** → the `.mcpb` extension: **☰ → Extensions → Install Extension…**, pick the file, confirm. Leave *Bridge URL* and *Bridge token* empty for auto-discovery. Rendered images come back inline. (You can also install the unpacked `claude/mcpb/` folder via **Install Unpacked Extension…**.)
- **Claude Code** → the plugin, which gives you both the MCP server and the **shadevane** skill in one install:

  ```bash
  claude plugin marketplace add "/absolute/path/to/shadevane/claude/plugin"
  claude plugin install shadevane@shadevane
  py -3 claude/plugin/shadevane/scripts/setup_mcp.py   # Windows (macOS/Linux: python3)
  ```

  `setup_mcp.py` writes the platform-correct `.mcp.json` (`py -3` on Windows, `python3` on macOS/Linux); use `--check` or `--print` to inspect it.

- **Skill zip only** → **Settings → Capabilities → Skills → Upload skill**. A skill can't register an MCP server, so it bundles `shadevane_cli.py`, a stdlib CLI over the same bridge for agents that can run local Python. When MCP tools are also available, the skill tells Claude to prefer them.

<details>
<summary>Rebuilding the Claude packages</summary>

```bash
python scripts/build_claude_bundles.py            # manifest + icon + .mcpb (via npx @anthropic-ai/mcpb) + both zips
python scripts/build_claude_bundles.py --no-pack  # skip npx validate/pack; folder stays installable unpacked
```

Sources: `claude/skill/shadevane/` (shared skill + CLI), `claude/plugin/` (marketplace + `.mcp.json`), generated `claude/mcpb/` (`manifest.json`, `icon.png`, `server/`).

</details>

## Tools

38 tools are exposed to the agent:

| Tool | What it does |
|---|---|
| `get_scene_info` | Objects (type, transform, dimensions, materials, modifiers), selection, collections, world, render settings; `detail="full"` adds mesh stats and light/camera data |
| `get_blender_capabilities` | Blender version, headless mode, render engines, Cycles devices, enabled add-ons, node groups, studio capabilities and Python modules |
| `run_python` | Run arbitrary Python on Blender's main thread (`bpy`, `bmesh`, `mathutils`); captures `print()` and `result` |
| `create_primitive` | Cube, UV sphere, ico sphere, cylinder, cone, plane, torus, monkey — with transform, shape params, material, collection, smooth shading |
| `modify_object` | Location, rotation (degrees), scale, rename, visibility, smooth shading |
| `delete_objects` | Delete by name, optionally with children; `auto_checkpoint=true` saves a safety copy first |
| *All mutating tools* | Accept an optional `request_id` for idempotent retries and status tracking (up to 200 recent ids) |
| `create_material` | Principled BSDF: base colour, metallic, roughness, emission, alpha, transmission, IOR, coat, sheen, specular |
| `assign_material` | Assign an existing material to an object |
| `add_modifier` | Any modifier (SUBSURF, BEVEL, ARRAY, SOLIDIFY, MIRROR, BOOLEAN, …) with property values |
| `add_geo_nodes` | Version-safe Geometry Nodes preset (`scatter_on_faces`, `array_along_curve`, `instance_points`, `grid_array`) with a generated node group |
| `edit_material_nodes` | Procedural shader graph recipe (`triplanar_mapping`, `gradient_ramp`, `emissive_mask`, `pbr_surface` with roughness variation, bump/normal and optional displacement) with optional assignment |
| `apply_pbr_material` | Wire local PBR texture maps (albedo, roughness, metallic, normal, AO, displacement, packed ARM) into a Principled BSDF material with correct `Non-Color` spaces and UV tiling |
| `optimize_mesh` | Decimate a mesh to a triangle budget or ratio and optionally generate flagged `_LOD1..N` copies for game engines |
| `create_collision_mesh` | Create a named `_UCX` convex hull, `_UBX` bounding box or `_COL` mesh-copy collision proxy, flagged for export |
| `pack_uvs` | Generate a non-overlapping, margin-padded UV atlas from connected faces by dominant normal axis |
| `create_camera` | Camera aimed via `look_at` or `rotation`, focal length; becomes the scene camera |
| `add_light` | POINT / SUN / SPOT / AREA with energy, colour, size, cone angle, `look_at` |
| `set_render_settings` | Engine (CYCLES / EEVEE / WORKBENCH), resolution, samples, film transparency, frames, camera, world, output format |
| `render_image` | Render a still; `include_image=true` returns the picture to the model |
| `render_multiview` | Render several angles (3/4, front, back, left, right, top, bottom) in one call with inline images; `layout="sheet"` composites them into one labelled contact sheet (columns, cell_size); auto-frames the scene and restores the camera |
| `compare_renders` | Labelled side-by-side before/after PNG from two image files (e.g. blocking pass vs fixed render), with optional inline image |
| `render_turntable` | Orbit the subject and encode an MP4 via Blender's built-in FFmpeg (linear, seamless 360° loop); restores the camera and settings; optional poster still image block |
| `keyframe_object` | Insert or delete keyframes on location, rotation (degrees) or scale at any frame, with BEZIER / LINEAR / CONSTANT interpolation |
| `get_viewport_screenshot` | PNG of the 3D Viewport as the user sees it (GUI mode); downscales to `max_size` |
| `create_checkpoint` | Save a `.blend` snapshot **copy** before risky edits — the open scene is unchanged |
| `list_checkpoints` | List checkpoints created in this bridge session (up to 50) with existence and size |
| `restore_checkpoint` | Roll the open session back to a checkpoint by name (or any `.blend` path); a pre-restore safety copy is saved first, and the reopen is deferred so the reply and bridge stay healthy |
| `get_request_history` | Recent mutating calls (method, `request_id`, ok, timestamp, error) for auditing before retries; never includes tokens |
| `get_request_status` | Look up a `request_id` (queued/running/done/failed/cancelled, timestamps, compact result summary); served without blocking on a busy render |
| `validate_scene` | Read-only audit for floating objects, intersections, missing materials, degenerate scale and temp objects |
| `scatter_objects` | Seeded procedural scatter with raycast surface snapping, spacing, jitter and linked instances; `auto_checkpoint=true` covers scatters of 20+ objects |
| `build_material` | Procedural weathered shaders from 11 presets (plaster, brick, wood, rust, asphalt, glass, …) |
| `set_atmosphere` | Mood presets: world, dedicated sun, distance haze and exposure in one call |
| `export_scene` | glb, gltf, fbx, obj, stl — whole scene or selection |
| `import_scene` | glb, gltf, fbx, obj, stl |
| `save_blend` | Save As or save in place |
| `select_objects` | Select objects and set the active object |
| `ping` | Connection check: versions, open file, active scene |

**Conventions:** units are metres, rotations are degrees, colours are hex strings (`"#ff8800"`, sRGB → linear) or linear `[r, g, b]` floats, and relative paths go to the output folder (absolute paths are used as-is). Errors return `isError: true` with an explanation, a Blender-side traceback for unexpected failures, and "did you mean" hints for misspelled names.

## Prompt templates & agent references

Shadevane ships **templates and references** that help agents use all 38 tools correctly and
safely — plan before big builds, inspect visually from multiple angles, and checkpoint before
risky edits:

| Resource | What it gives agents |
|---|---|
| [`templates/AGENTS.md`](templates/AGENTS.md) | Drop-in rules file for Codex (`AGENTS.md`), Claude Code (`CLAUDE.md`), Cursor (`.cursorrules`), etc. |
| [`templates/prompts/`](templates/prompts/) | 7 copy-paste task prompts: product shot, low-poly asset, safe scene edit, material/lighting study, turntable animation, export deliverable, **complete environment** |
| [`references/tool-cookbook.md`](references/tool-cookbook.md) | Exact JSON arguments for all 38 tools |
| [`references/advanced-tools.md`](references/advanced-tools.md) | Presets and recipes for validation, scatter, procedural materials and atmosphere |
| [`references/visual-inspection.md`](references/visual-inspection.md) | Multi-angle feedback loop: cheap preview → LOOK → list defects → fix → re-preview |
| [`references/environment-composition.md`](references/environment-composition.md) | Spatial planning, scale anchors, layered builds for rooms / streets / landscapes |
| [`references/materials-and-lighting.md`](references/materials-and-lighting.md) | Principled BSDF recipes, 3-point / daylight / neon presets, camera & render settings |
| [`references/live-scene-safety.md`](references/live-scene-safety.md) | Checklist for editing a user's open Blender scene |
| [`references/blender-compatibility.md`](references/blender-compatibility.md) | Blender 3.6 → 5.x, headless limits, discovery & env vars |
| [`references/asset-libraries.md`](references/asset-libraries.md) | Pure-reference guide to CC0 assets (Poly Haven, ambientCG, Kenney, Quaternius) and Sketchfab links — licenses, API endpoints, approval-first workflow |
| [`references/pbr-materials.md`](references/pbr-materials.md) | PBR vocabulary and real-world values: albedo, roughness maps, metallic, normal maps, AO/cavity, displacement, colour-space rules |
| [`references/fidelity-and-realism.md`](references/fidelity-and-realism.md) | Fidelity router (`photoreal` / `stylized` / `lowpoly` / `toon`), anti-stylization guardrails, per-category photoreal checklists, close-up inspection gate |
| [`references/style-presets.md`](references/style-presets.md) | 8 style presets as a parameter (realistic PBR, low-poly, soft-toy, cel-toon, clay, cyberpunk, isometric diorama, painterly) |
| [`references/real-world-references.md`](references/real-world-references.md) | Curated CC0/open image, anatomy and video references, license rules, camera-background alignment |
| [`references/full-blender-studio.md`](references/full-blender-studio.md) | Subsystem selection matrix: Geometry Nodes, shader/compositor graphs, sculpt/remesh, rigging, physics, VSE |
| [`references/geometry-nodes-cookbook.md`](references/geometry-nodes-cookbook.md) | Reusable node-graph patterns and safe `run_python` node-tree construction |
| [`references/addons-and-plugins.md`](references/addons-and-plugins.md) | Discovering and using installed Blender add-ons, headless caveats, approval-first installs |
| [`references/multi-agent-workflow.md`](references/multi-agent-workflow.md) | `quick` vs `production` presets, single-writer phase order, `.shadevane/brief.md`, independent reviewer loop |

### Category skills, agent roles & offline reference sheets (0.7.0)

**8 category skills** in [`skills/`](skills/) — `characters`, `animals-creatures`,
`environments-scenes`, `architecture`, `props-hard-surface`, `vehicles`, `nature-foliage`,
`animation-cinematics`. Each has YAML frontmatter, a mandatory fidelity router, real-reference
requirements, full-studio tool freedom, a category-specific photoreal checklist and a review gate.
Style is a parameter from `references/style-presets.md`, not one file per category × style.

**6 agent roles** in [`agents/`](agents/) — `orchestrator`, `reference-researcher`, `modeler`,
`lookdev-artist`, `animation-delivery`, `review-qa`. For detailed realistic builds, the `production`
workflow splits work into single-writer phases around a shared `.shadevane/brief.md` and makes
`review-qa` the only agent allowed to declare the job done (with its own renders and close-ups).
Small tasks keep using the single-agent `quick` prompts.

**4 original offline SVG reference sheets** in [`assets/reference-sheets/`](assets/reference-sheets/):
human proportions, head & hands, quadruped anatomy and PBR value/colour-space chart. They ship
inside the bundles for offline use alongside cited real-world photographic/anatomical references.

The `references/`, `skills/`, `agents/` and `assets/` folders are bundled into the Claude skill zip,
the Claude Code plugin and the `.mcpb` desktop extension, so agents can read them directly.

**External asset references (no downloads):** [`references/asset-libraries.md`](references/asset-libraries.md)
points agents at CC0 libraries — Poly Haven (HDRIs, PBR textures, glTF models), ambientCG, Kenney
and Quaternius — plus Sketchfab search links with license notes. Shadevane never fetches assets
automatically: agents propose candidates and licenses, you approve and download locally, then use
`import_scene` or `run_python` as usual.

**Served over MCP too:** any MCP client gets this content without installing the skill. The server
exposes the 16 reference guides as resources (`shadevane://references/<name>`, e.g.
`shadevane://references/tool-cookbook`) and 21 MCP prompts — 7 task templates (`product-shot`,
`environment-scene`, `turntable-animation`, …), 8 `skill_*` category skills and 6 `agent_*` roles —
each taking an optional `details` argument whenever the client supports resources/prompts. Content
is discovered next to the server file (`references/`, `prompts/` or `templates/prompts/`,
`skills/`, `agents/`, or `SHADEVANE_CONTENT_DIR`); if the files are missing, the server simply
advertises `tools` only.

## Bridge protocol

Everything the MCP server does is a plain JSON POST, so any script can drive Blender directly:

```bash
# Read port + token from %TEMP%/shadevane.json
curl -s http://127.0.0.1:9876/health
curl -s -X POST http://127.0.0.1:9876/rpc \
  -H "Content-Type: application/json" -H "X-Bridge-Token: <token>" \
  -d '{"method":"create_primitive","params":{"type":"torus","name":"Ring","material":"#ffc24a"}}'
```

- `POST /rpc` — `{"method": str, "params": {…}, "timeout": seconds}` → `{"ok": true, "result": …}` or `{"ok": false, "error": {type, message, traceback?}}`.
- `GET /health` — liveness, version, whether a token is required.
- Status codes: `401` bad/missing token · `400` malformed request · `504` main-thread timeout (request cancelled) · `503` bridge stopping.
- One HTTP/1.0-style request per connection, `127.0.0.1` only. Default timeout 120 s per call (3600 s max); `render_image` defaults to 600 s in the MCP layer.

## Security

- The bridge listens on **localhost only**, and every call needs the per-session token in the temp discovery file (mode `0600` on POSIX).
- `run_python` is **arbitrary code execution inside Blender**, which is also a full Python interpreter on your machine. Treat any connected agent like a local user; disable the tool in preferences if you only want high-level operations.
- Only install MCP configs from agents you trust — any process running as your user can read the discovery file.
- Do not expose the port through tunnels or reverse proxies. Remote use would need TLS plus authentication in front, which is out of scope for this version.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot reach Blender…` | Is Blender open with the add-on enabled? Check the **Shadevane** tab (Start Bridge), then run `python mcp_server/shadevane_mcp_server.py --check`. |
| Agent says Blender tools aren't available, or points to an old path | Running agents cache MCP config. Re-run `python scripts/install_mcp.py --client all`, then **fully quit and relaunch** the agent. |
| Claude Desktop `shadevane` calls hang for ~4 minutes | Claude may have auto-installed Blender Lab's official "Blender" extension, which shares both the name and port `9876` with a different protocol. Disable that extension in **Settings → Extensions** and restart Claude Desktop. |
| `rejected the access token` | Blender restarted, so the token changed. The MCP server re-reads the discovery file on every call, so this usually means stale `SHADEVANE_URL` / `TOKEN` env vars — unset them or restart the bridge. |
| Tool times out on a long render | Pass a higher `timeout` (seconds), or lower resolution/samples. |
| `Viewport screenshots need Blender's GUI…` | Background mode or no 3D Viewport open. Use `render_image` instead. |
| EEVEE render fails headless | EEVEE needs a GPU/OpenGL context. Use `engine="CYCLES"` (CPU works headless) in background mode. |
| Blender 4.2+ shows "legacy add-on" warning | Harmless — the add-on installs and runs normally. |
| Updated the add-on but old behaviour persists | Restart Blender after re-running `install_addon.py`. |
| `install_addon.py` couldn't find Blender | Pass `--blender "D:/Softwares/Blender/blender.exe"` or set `BLENDER_EXE`. |

## Development

```text
shadevane/
├─ blender_addon/shadevane/   # add-on (Blender 3.6 – 5.x)
│  ├─ __init__.py   bl_info, register/unregister, autostart timer
│  ├─ bridge.py     HTTP server thread, job queue, main-thread pump, discovery file
│  ├─ ops.py        RPC handlers (the scene operations)
│  ├─ prefs.py      AddonPreferences
│  └─ ui.py         N-panel + Start/Stop operators
├─ mcp_server/shadevane_mcp_server.py      # zero-dependency MCP stdio server + tool schemas
├─ claude/                               # skill/, plugin/, generated mcpb/
├─ scripts/                              # build_addon · install_addon · install_mcp · build_claude_bundles
│  ├─ headless_bridge.py                 # headless Blender bridge launcher (--check / --smoke)
│  └─ headless_bridge_blender.py         # Blender-side add-on install + bridge pump
├─ configs/                              # ready-made MCP config snippets
├─ examples/demo_scene.py                # builds + renders the demo picture above
├─ tests/                                # test_unit.py (no Blender) + blender_harness.py + e2e_test.py
├─ .github/workflows/ci.yml              # unit/contract tests + e2e on Linux (4.0.2-5.0.1) & Windows
├─ CONTRIBUTING.md · CHANGELOG.md
└─ dist/                                 # built add-on zip, Claude bundles + demo outputs
```

```bash
python -m unittest discover tests         # 19 Blender-free unit + contract tests
python tests/e2e_test.py                  # 81 checks against real Blender (headless, isolated profile)
python examples/demo_scene.py             # build the demo scene in your open Blender session
python scripts/build_addon.py             # rebuild dist/shadevane-0.7.0.zip
python scripts/build_claude_bundles.py    # rebuild the Claude .mcpb / skill zip / plugin zip
```

`python -m unittest discover tests` needs no Blender: it checks the MCP protocol (initialize,
tools/list, resources/prompts, error codes, stdio subprocess), `install_mcp.py` config edits
(JSON/TOML idempotence, backups, dry-run), bundle contents, and a schema/handler contract test
that parses `@handler` signatures in `ops.py` and fails if a `TOOLS` entry drifts.

The end-to-end suite launches Blender with `--factory-startup` and a throw-away `BLENDER_USER_SCRIPTS` folder (your real setup is untouched), then drives the MCP server over stdio: handshake, all 38 tools, MCP resources (16) and prompts (21), `get_blender_capabilities`, Cycles render (single and multi-angle image blocks, a labelled contact sheet with one image block), a before/after comparison image, an MP4 turntable with state restoration, keyframe insert/interpolate/delete, glb/obj/fbx/stl export + import round-trip, `.blend` save, checkpoints (auto-checkpoint, in-session restore, pre-restore safety copy), request ids / idempotency / status & history, scene validation, seeded scatter, procedural materials, Geometry Nodes & material recipes, atmosphere presets, `run_python` error paths, token rejection, malformed requests, and the headless bridge launcher (`--smoke`, `--check`).

**Adding a tool** takes three edits: a `@handler("name")` function in `ops.py`, a schema entry in `TOOLS` in `shadevane_mcp_server.py`, and a test step in `tests/e2e_test.py` — the contract test catches any schema/handler drift immediately.

## Contributing

Contributions are welcome — bug reports, fixes, new MCP tools, and docs improvements all help!

- [`CONTRIBUTING.md`](CONTRIBUTING.md) — setup, tests, adding tools, and rebuilding bundles
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) — community standards
- [`SECURITY.md`](SECURITY.md) — supported versions and private vulnerability reporting
- [Website](https://zainabid734.github.io/shadevane/) — landing page with the gallery, tool list and quick start
- [Issues](https://github.com/zainabid734/shadevane/issues) — use the bug report / feature request templates, or look for `good first issue` labels
- [Discussions](https://github.com/zainabid734/shadevane/discussions) — questions, ideas, and showing what you built

CI runs the Blender-free unit/contract tests and the e2e suite on Ubuntu with Blender
4.0.2, 4.2.3, 4.5.0 and 5.0.1, plus a Windows e2e leg on Blender 4.0.2.

## License

[MIT](LICENSE) © Zain Abid

## Roadmap

The bridge itself is done. What comes next deepens the **look → judge → fix** loop, removes friction for agents, and makes the project easier to trust and discover. Nothing here is a promise of a date — items ship when they're tested on every supported Blender version.

**v0.6 "showcase"** has shipped: `render_turntable` MP4 orbits, `keyframe_object`, contact-sheet `render_multiview`, `compare_renders`, MCP resources & prompts, and in-session `restore_checkpoint` with optional auto-checkpoints — see the [CHANGELOG](CHANGELOG.md).

### Next — v0.7 "depth & reliability"

- **Request IDs + idempotency** — shipped: `request_id` on mutating calls, recorded in `get_request_history`, plus `get_request_status`.
- **Headless bridge launcher** — shipped: `scripts/headless_bridge.py` runs Blender in `--background` as a CI or render-farm worker.
- **Geometry Nodes / material graph presets** — shipped: `add_geo_nodes` and `edit_material_nodes`.
- **Game-dev helpers** — shipped: `optimize_mesh` (triangle budget / LODs), `create_collision_mesh`, `pack_uvs`.

### Then — v0.8 "trust & distribution"

- **Tests that don't need Blender** — shipped: pure-Python unit + schema/handler contract tests, plus a Windows headless CI leg.
- **Discovery** — official MCP registry (`server.json`), awesome-MCP lists, a "why Shadevane" comparison section, and a before/after GIF of the loop.
- **Security polish** — `Host` header validation and `Origin` checks to close the DNS-rebinding gap.

### Later

- Named routing for multiple Blender instances (`list_instances`, `SHADEVANE_INSTANCE`)
- A `core` toolset profile for agents with tight context budgets

### Not planned

- More primitive types, a custom Shadevane UI panel, or "AI features" inside the add-on — every extra tool costs context in every conversation.
- Remote mode (TLS + auth): it turns a safe local tool into an attack surface; headless workers cover that need better.
