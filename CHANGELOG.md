# Changelog

All notable changes to Blender Agent Bridge are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-25

Initial public release.

### Added

- **Blender add-on** (`blender_addon/blender_agent_bridge`) — localhost-only HTTP JSON-RPC bridge
  on port 9876 (next free port if busy), main-thread job queue via a persistent `bpy.app.timers`
  callback, per-session access token, temp-folder discovery file, auto-start and N-panel status UI.
- **MCP server** (`mcp_server/blender_mcp_server.py`) — single-file, standard-library-only stdio
  server exposing 18 tools: `get_scene_info`, `run_python`, `create_primitive`, `modify_object`,
  `delete_objects`, `create_material`, `assign_material`, `add_modifier`, `create_camera`,
  `add_light`, `set_render_settings`, `render_image`, `get_viewport_screenshot`, `export_scene`,
  `import_scene`, `save_blend`, `select_objects`, `ping`.
- **Claude-native packages** — Claude Desktop extension (`.mcpb`), Claude Code plugin, and an
  uploadable skill zip, all built from one source tree by `scripts/build_claude_bundles.py`.
- **Installers** — `scripts/install_addon.py` (auto-detects Blender) and `scripts/install_mcp.py`
  (Claude Desktop, Claude Code, Cursor, Codex, Antigravity; backs up configs before editing).
- **Demo scene** — `examples/demo_scene.py` builds and renders the picture in the README entirely
  through the bridge.
- **Tests** — 38-check headless end-to-end suite (`tests/e2e_test.py`) covering the MCP handshake,
  every tool, Cycles rendering with inline images, export/import round-trips, `run_python` error
  paths, token rejection, private discovery-file permissions and malformed requests.
- **CI** — GitHub Actions workflow running the end-to-end suite on Ubuntu with Blender 4.0.2,
  4.2.3, 4.5.0 and 5.0.1.
