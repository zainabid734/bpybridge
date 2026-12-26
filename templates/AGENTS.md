# BpyBridge agent rules (drop-in template)

> Copy this file into your project as `AGENTS.md` (Codex), `CLAUDE.md` (Claude Code),
> `.cursorrules` (Cursor), or equivalent, and replace `<…>` placeholders with your paths.
> It teaches any MCP-capable agent how to drive a live Blender session safely.

## Connection

- Blender must be open with the **BpyBridge** add-on enabled (N-panel → **BpyBridge** → *Bridge running*).
- If `bpybridge` MCP tools are unavailable, check with:
  `python <path/to/bpybridge>/mcp_server/bpybridge_mcp_server.py --check`
  or use the CLI fallback: `python <path/to/bpybridge>/claude/skill/bpybridge/scripts/bpybridge_cli.py check`.
- Never launch Blender yourself, and never expose or log the bridge session token.

## Mandatory workflow

1. **Inspect first** — call `get_scene_info` before any edit. Also `ping` if you need the open file.
2. **Respect existing work** — if the scene is the user's own file, never delete or overwrite their
   objects without permission. Give new objects unique names (`Mug_Body`, `Key_Light`) and use
   collections to group them.
3. **Build with high-level tools** — `create_primitive`, `create_material`, `assign_material`,
   `add_modifier`, `add_light`, `create_camera`, `modify_object`. Use `run_python` only for custom
   `bmesh`, node trees, keyframes, drivers, or batch operations.
4. **Preview cheaply and LOOK** — `render_image` at 640×400, 16–32 samples, `include_image: true`
   (or `get_viewport_screenshot` in GUI mode). Never claim a scene looks good without seeing it.
5. **Iterate in place**, then do the final render at higher resolution/samples.
6. **Deliver** — `save_blend` and/or `export_scene` with absolute paths, and report those paths.

## Conventions

- Metres, **Z up**, rotations in **degrees** (Euler XYZ).
- Colours: hex `'#ff8800'` (sRGB → linear) or linear `[r, g, b]` floats 0–1.
- `create_camera(location=…, look_at=…)` aims automatically; 45–50 mm is a natural product look.
- `add_light`: AREA energy in Watts, SUN in irradiance; aim AREA/SPOT with `look_at`.
- `set_render_settings(engine='CYCLES' | 'EEVEE' | 'WORKBENCH')` — aliases resolve across Blender versions.
- Relative file paths land in the add-on's output folder; prefer absolute paths for deliverables.
- Pass a larger `timeout` (seconds) for heavy renders, exports, or `run_python`.

## References (read when needed)

- `<path/to/bpybridge>/references/tool-cookbook.md` — exact JSON shapes for all 18 tools
- `<path/to/bpybridge>/references/materials-and-lighting.md` — numeric material & lighting recipes
- `<path/to/bpybridge>/references/live-scene-safety.md` — shared-scene safety checklist
- `<path/to/bpybridge>/references/blender-compatibility.md` — Blender 3.6 → 5.x and headless gotchas
- `<path/to/bpybridge>/templates/prompts/` — copy-paste task prompts

## Reporting back

State what you built/changed (object names), the full paths of any render/export/save files, and
anything you noticed but deliberately left untouched. Keep it brief.
