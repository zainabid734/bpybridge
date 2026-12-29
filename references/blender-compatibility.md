# Blender compatibility & environment reference

Shadevane supports **Blender 3.6 → 5.x** (CI-tested on 4.0.2, 4.2.3, 4.5.0 and 5.0.1) and
**Python 3.8+** with zero third-party dependencies. Version differences that matter to agents:

| Area | What to know |
|---|---|
| **Render engine names** | 3.6/4.0 use `BLENDER_EEVEE`; 4.2+ renamed it `BLENDER_EEVEE_NEXT` (and 5.x may change again). Just pass `engine='EEVEE'` or `'CYCLES'` or `'WORKBENCH'` — `set_render_settings` resolves the identifier by probing the live Blender. |
| **Grease Pencil** | `GPENCIL` was replaced by `GREASEPENCIL` in 4.3. Both are accepted by `create_material`. |
| **Video output (5.0+)** | Blender 5.0 split image settings into `media_type` (`IMAGE` / `VIDEO` / `MULTI_LAYER_IMAGE`) plus a media-specific `file_format` enum — `FFMPEG` only exists while `media_type='VIDEO'`, and `PNG`/`JPEG` only while it is `IMAGE`. Shadevane switches `media_type` internally, so `set_render_settings(output_format=...)` and `render_turntable` behave the same on 3.6 → 5.x. |
| **Legacy add-on label** | Blender 4.2+ calls non-extension add-ons "legacy add-ons". Harmless — Shadevane installs and runs normally. |
| **Headless / background** | EEVEE needs a GPU/OpenGL context and fails headless. Use `engine='CYCLES'` (CPU). `get_viewport_screenshot` is GUI-only; fall back to `render_image`. To run Blender as a headless bridge worker with no GUI at all, use `python scripts/headless_bridge.py --blender PATH` (isolated profile; `--check` / `--smoke` verify connectivity). Background mode has no `bpy.app.timers` event loop, so the launcher calls `bridge.pump()` directly on the main thread. |
| **UI-context operators** | `bpy.ops.mesh.*`, `bpy.ops.uv.*`, `bpy.ops.object.editmode_toggle` depend on viewport context and can crash Blender 4.0 on heavy meshes. Prefer `bmesh` / data-API code in `run_python`, one object at a time. |
| **Main-thread rule** | All `bpy` access happens on Blender's main thread via a persistent `bpy.app.timers` pump. Never call `bpy` from socket threads (add-on developer rule). |

## Connection & configuration

- Add-on writes `%TEMP%/shadevane.json` (port, per-session token, pid, Blender version) with
  mode `0600` on POSIX. The MCP server reads it on **every** call, so a Blender restart (new
  token) is picked up automatically.
- Preferred port `9876`; if busy, the next 19 free ports are tried. Override auto-discovery with
  `SHADEVANE_URL` and `SHADEVANE_TOKEN` (legacy `BLENDER_AGENT_BRIDGE_URL` / `_TOKEN` still work).
- `SHADEVANE_DEBUG=1` prints verbose MCP stderr logging.
- CLI check: `python mcp_server/shadevane_mcp_server.py --check`.
- Output folder: relative paths in `render_image`, `export_scene`, `import_scene`, `save_blend`
  resolve to the add-on's output folder (system temp by default). Use **absolute paths** for
  deliverables.
- Status codes on `POST /rpc`: `401` bad/missing token, `400` malformed request,
  `504` main-thread timeout (request cancelled), `503` bridge stopping.
