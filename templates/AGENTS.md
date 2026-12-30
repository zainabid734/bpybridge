# Shadevane agent rules (drop-in template)

> Copy this file into your project as `AGENTS.md` (Codex), `CLAUDE.md` (Claude Code),
> `.cursorrules` (Cursor), or equivalent, and replace `<…>` placeholders with your paths.
> It teaches any MCP-capable agent how to drive a live Blender session safely.

## Connection

- Blender must be open with the **Shadevane** add-on enabled (N-panel → **Shadevane** → *Bridge running*).
- If `shadevane` MCP tools are unavailable, check with:
  `python <path/to/shadevane>/mcp_server/shadevane_mcp_server.py --check`
  or use the CLI fallback: `python <path/to/shadevane>/claude/skill/shadevane/scripts/shadevane_cli.py check`.
- Never launch Blender yourself, and never expose or log the bridge session token.

## Mandatory workflow

1. **Inspect first** — call `get_scene_info` and `get_blender_capabilities` before any edit (learn the
   Blender version, engines, installed add-ons, node groups and `run_python` availability). Also `ping`
   if you need the open file.
2. **Plan, then get approval for large tasks** — for complete environments or multi-step builds,
   write a short spatial plan (bounds, coordinate convention, layers, collections) and wait for
   the user's approval before editing. See `references/environment-composition.md`.
3. **Checkpoint before risky edits** — call `create_checkpoint(name="before_<task>")` before large
   batches, deletions, or destructive changes. It saves a `.blend` *copy* without touching the
   open scene. Use `get_request_history` before retrying a batch so you don't duplicate work.
4. **Respect existing work** — if the scene is the user's own file, never delete or overwrite their
   objects without permission. Give new objects unique names (`Mug_Body`, `Key_Light`) and use
   collections to group them.
5. **Use the whole Blender studio** — high-level tools (`create_primitive`, `create_material`,
   `build_material`, `assign_material`, `scatter_objects`, `add_modifier`, `add_geo_nodes`,
   `add_light`, `set_atmosphere`, `create_camera`, `modify_object`) for simple steps, and
   `run_python` with full `bpy`/`bmesh`/`mathutils` access for Geometry Nodes, custom shader and
   compositor graphs, sculpt/remesh, rigging, simulation, VSE and installed add-ons. Choose the
   right subsystem for the job; do not force everything through primitives. Match fidelity to the
   request: "highly detailed / realistic / photoreal" locks `photoreal` and forbids stylized or
   toy-like shortcuts — see `references/fidelity-and-realism.md` and `references/real-world-references.md`.
   Never install third-party add-ons or change global preferences without user approval.
6. **Preview cheaply and LOOK from multiple angles** — `render_multiview` with
   `views: ["three_quarter", "front", "top"]`, 640×400, 16 samples, `include_image: true`
   (or `render_image(include_image=true)` for a single hero angle). Actually inspect every image
   block: floating objects, intersections, scale, lighting, framing. Never claim a scene looks
   good without seeing it. See `references/visual-inspection.md`.
7. **Fix concrete defects, re-preview, then final render** — run `validate_scene` to catch floating
   objects, intersections and missing materials, fix them, re-preview until the multi-angle checks
   are clean, then render the hero shot at higher resolution/samples and look at it too.
   See `references/advanced-tools.md` for `scatter_objects`, `build_material` and `set_atmosphere`.
8. **Deliver** — `save_blend` and/or `export_scene` with absolute paths, and report those paths.

## Conventions

- Metres, **Z up**, rotations in **degrees** (Euler XYZ).
- Colours: hex `'#ff8800'` (sRGB → linear) or linear `[r, g, b]` floats 0–1.
- `create_camera(location=…, look_at=…)` aims automatically; 45–50 mm is a natural product look.
- `add_light`: AREA energy in Watts, SUN in irradiance; aim AREA/SPOT with `look_at`.
- `set_render_settings(engine='CYCLES' | 'EEVEE' | 'WORKBENCH')` — aliases resolve across Blender versions.
- Relative file paths land in the add-on's output folder; prefer absolute paths for deliverables.
- Pass a larger `timeout` (seconds) for heavy renders, exports, or `run_python`.

## References (read when needed)

- `<path/to/shadevane>/references/tool-cookbook.md` — exact JSON shapes for all 38 tools
- `<path/to/shadevane>/references/advanced-tools.md` — validation, seeded scatter, procedural materials, atmosphere presets
- `<path/to/shadevane>/references/visual-inspection.md` — multi-angle feedback loop and defect checklist
- `<path/to/shadevane>/references/environment-composition.md` — spatial planning, layering and scale anchors
- `<path/to/shadevane>/references/materials-and-lighting.md` — numeric material & lighting recipes
- `<path/to/shadevane>/references/live-scene-safety.md` — shared-scene safety checklist
- `<path/to/shadevane>/references/blender-compatibility.md` — Blender 3.6 → 5.x and headless gotchas
- `<path/to/shadevane>/references/asset-libraries.md` — CC0 asset references (Poly Haven, ambientCG, Kenney) and Sketchfab links; propose before downloading
- `<path/to/shadevane>/references/pbr-materials.md` — PBR maps (albedo, roughness, metallic, normal, AO, displacement), colour spaces and real-world values
- `<path/to/shadevane>/templates/prompts/` — copy-paste task prompts (including full environments)

## Reporting back

State what you built/changed (object names), the full paths of any render/export/save files, and
anything you noticed but deliberately left untouched. Keep it brief.
