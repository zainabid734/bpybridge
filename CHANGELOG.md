# Changelog

All notable changes to Shadevane are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.7.0] - 2026-12-30

### Added

- **Category skills (8)** — `skills/<category>/SKILL.md` for `characters`, `animals-creatures`,
  `environments-scenes`, `architecture`, `props-hard-surface`, `vehicles`, `nature-foliage` and
  `animation-cinematics`. Each has YAML frontmatter, a mandatory fidelity router, real-reference
  requirements, a full-studio tool mandate, a category-specific photoreal checklist and a review gate.
  Style is a parameter (`references/style-presets.md`), not one file per category × style.
- **Fidelity & realism contract** — `references/fidelity-and-realism.md` locks `photoreal` on
  "highly detailed / realistic / photoreal" requests, forbids stylized/toy shortcuts, sets per-category
  anatomy and PBR checklists, mesh/texel budgets, lighting rules and a close-up realism inspection gate.
- **Real-world references** — `references/real-world-references.md` (curated CC0/open image, anatomy
  and video sources, license rules, camera-background alignment) plus 4 original offline SVG reference
  sheets in `assets/reference-sheets/` (human proportions, head & hands, quadruped anatomy, PBR values).
- **Full Blender studio freedom** — `references/full-blender-studio.md`,
  `references/geometry-nodes-cookbook.md` and `references/addons-and-plugins.md` instruct agents to
  use Geometry Nodes, custom shader/compositor graphs, sculpt/remesh, rigging, simulation, VSE and
  installed add-ons via `run_python`, not just a few high-level primitives. Enabling add-ons or
  downloading anything from the network still requires user approval.
- **Multi-agent production workflow** — 6 role prompts in `agents/` (`orchestrator`,
  `reference-researcher`, `modeler`, `lookdev-artist`, `animation-delivery`, `review-qa`), a shared
  `.shadevane/brief.md` format and `references/multi-agent-workflow.md`. Single-writer phase order
  protects the shared Blender session; `review-qa` is the only agent allowed to declare PASS/FAIL.
- **`get_blender_capabilities`** — 38th tool reporting Blender version, headless mode, render engines,
  Cycles compute devices, enabled add-ons, node groups, studio capabilities and Python modules.
- **MCP prompt discovery** — `_discover_prompts()` now registers `skills/*/SKILL.md` as `skill_*` and
  `agents/*.md` as `agent_*` alongside the 7 task templates (21 prompts total), with YAML frontmatter
  stripped. Reference resources grow from 9 to 16. All new content is bundled into the Claude skill
  zip, the Claude Code plugin and the `.mcpb` extension.

- **Request IDs, idempotency and `get_request_status`** — every mutating tool accepts an optional
  `request_id` (1-128 chars); the bridge tracks up to 200 recent ids with status
  (`queued` / `running` / `done` / `failed` / `cancelled`), timestamps, ok/error, a compact
  `result_summary` and a `replay_count`. Replaying an id with the same arguments returns the original
  result (waiting on the same in-flight job if still running) instead of double-executing; reusing an
  id with different arguments is rejected. `get_request_status` and `get_request_history` are served
  on the HTTP thread so they work even while Blender's main thread is busy in a long render.
  `get_request_history` entries now include `request_id`.
- **Headless bridge launcher** — `scripts/headless_bridge.py` (+ `headless_bridge_blender.py`) runs
  Blender in `--background` as a CI / render-farm worker with `--blender`, `--port`,
  `--factory-startup`, `--file` and `--output-dir`. It installs the add-on into an isolated profile,
  writes the same discovery file as the GUI add-on, and supports `--check` (ping a running bridge)
  and `--smoke` (start, verify, stop). Ctrl+C / SIGTERM shuts Blender down cleanly and removes the
  discovery file.
- **External asset reference guide** — `references/asset-libraries.md` (also served as
  `shadevane://references/asset-libraries`) documents CC0 lookup sources (Poly Haven, ambientCG,
  Kenney, Quaternius), Sketchfab link-only search with license caveats, API endpoints, and an
  approval-first workflow. Shadevane still makes no network calls itself; reference count grew to
  9 guides (and 16 in 0.7.0).
- **Game-dev helpers** — `optimize_mesh` (triangle budget / ratio + optional `_LOD1..N` copies),
  `create_collision_mesh` (`CONVEX_HULL` / `BOX` / `MESH_COPY` proxies flagged for export), and
  `pack_uvs` (connected-face UV atlas with `island_margin`). All use Blender's data API, so they
  work headless with no edit-mode context.
- **Headless launch video generator** — `scripts/make_launch_video.py` builds a 40-second
  `dist/shadevane-launch-video.mp4` + poster entirely with Blender closed: pure-stdlib PNG/WAV
  generators, a Cycles orbit of `demo_scene.blend`, Ken Burns gallery shots, animated title and
  feature captions, and Blender's built-in H.264/AAC encoder. `--quick` produces a fast preview.
- **Blender-free unit tests & Windows CI leg** — `python -m unittest discover tests` runs 19
  protocol, config-installer, bundle and schema/handler contract checks without Blender; the
  contract test parses `@handler` signatures in `ops.py` and fails if `TOOLS` drifts. CI now
  includes a `windows-latest` headless e2e leg on Blender 4.0.2.
- **Geometry Nodes & material graph presets** — `add_geo_nodes` attaches a version-safe `NODES`
  modifier (`scatter_on_faces`, `array_along_curve`, `instance_points`, `grid_array`) with a
  generated node group; `edit_material_nodes` replaces a material's shader graph with a
  `triplanar_mapping`, `gradient_ramp`, `emissive_mask` or `pbr_surface` recipe and can assign it
  to objects. Socket/node names are resolved across Blender versions, and `get_scene_info(detail="full")`
  now includes `node_group` on `NODES` modifiers.
- **PBR materials** — `references/pbr-materials.md` (9th MCP resource) teaches agents real surface
  vocabulary: albedo, per-pixel roughness maps, metallic 0/1, tangent-space normal maps, AO/cavity,
  bump vs true displacement, `sRGB` vs `Non-Color` rules, and real-world value tables.
  `apply_pbr_material` wires local texture sets (base colour, roughness, metallic, normal, AO,
  displacement, packed ARM/ORM) with correct colour spaces, UV tiling, normal strength, displacement
  and optional assignment; `edit_material_nodes(recipe="pbr_surface")` builds a procedural PBR graph
  (macro albedo + cavity AO, roughness variation, micro bump, optional displacement) with no files.
- End-to-end suite expanded from 60 to **81** checks (schema exposure, idempotent replay and
  argument-mismatch rejection, observed `queued -> running -> done` transitions during an in-flight
  call, compact result summary, unknown/missing/invalid id errors, one e2e check per Geometry Nodes
  preset, one per material recipe, a headless launcher `--smoke` / `--check` smoke test, one
  check per game-dev helper, and four PBR checks covering procedural roughness/displacement,
  wired texture sets, packed ARM maps and path validation).

### Changed

- Docs, skill, prompt templates and the landing page updated for **38 tools**, **16** MCP reference
  resources and **21** MCP prompts.
- `INSTRUCTIONS` now mandate capability discovery, full-studio tool freedom, fidelity matching,
  real references, close-up inspection and the production review gate.
- Unit tests cover skill/agent frontmatter, required sections, style presets, reference sheets and
  bundle integrity; e2e suite grows from 80 to **81** checks.

### Fixed

- **Blender 5.0.1: `render_turntable` failed with `enum "FFMPEG" not found`.** Blender 5.0 split
  `image_settings` into `media_type` (`IMAGE` / `VIDEO` / `MULTI_LAYER_IMAGE`) and a media-specific
  `file_format` enum; `FFMPEG` only exists while `media_type='VIDEO'` and still formats only while
  it is `IMAGE`. A new `_set_output_format` helper switches `media_type` before setting
  `file_format` (used by `render_turntable`, `render_image` and `set_render_settings`), and every
  render tool now snapshots and restores `media_type` alongside `file_format`. Older Blender
  versions without `media_type` are unaffected.

## [0.6.0] - 2026-12-29

### Added

- **MCP resources & prompts** — the server now serves the 7 `references/*.md` guides as resources
  (`shadevane://references/<name>`, with `resources/list`, `resources/read`,
  `resources/templates/list`) and the 7 `templates/prompts/*.md` task templates as MCP prompts
  (`prompts/list`, `prompts/get`, optional `details` argument). Capabilities advertise
  `resources`/`prompts` only when content is found; `tools` stays the only required capability and
  a standalone server without the files degrades to tools-only. Content is located next to the
  server (`references/`, `prompts/` or `templates/prompts/`, or `SHADEVANE_CONTENT_DIR`) and is
  bundled into the skill zip, plugin and `.mcpb` extension.
- **`render_multiview(layout="sheet")`** — composites the rendered views into one labelled
  contact-sheet PNG (`columns`, optional `cell_size` cell width) alongside the individual files, so
  `include_image=true` returns a single image block instead of one per view. The default
  `layout="separate"` behaviour is unchanged.
- **`compare_renders`** — builds a labelled side-by-side before/after PNG from two image files
  (`before`, `after`, optional `labels`, `cell_size`); returns the path and, with `include_image=true`,
  the image itself. Read-only in `get_request_history`.
- **`render_turntable`** — renders an orbiting camera move around the visible meshes (or a `target`)
  and encodes an MP4 with Blender's built-in FFmpeg output (no external tools): `frames`, `fps`,
  `angle` (360° = seamless loop), `elevation`, `target`, `distance`, resolution, samples and engine
  overrides. Uses a temporary pivot + aimed-camera rig with linear keyframes, then removes the rig
  and restores the camera, frame range, fps, resolution, samples, engine and output format.
  `include_image=true` also returns a mid-orbit poster still as an image block.
- **`keyframe_object`** — inserts or deletes a keyframe on an object's `location`, `rotation_euler`
  (degrees; a single number rotates about Z) or `scale` (a single number is uniform) at any frame,
  with `BEZIER` / `LINEAR` / `CONSTANT` interpolation; handles both legacy and layered (4.4+) actions.
- **`restore_checkpoint`** — safe in-session rollback: reopens a checkpoint saved with
  `create_checkpoint` (by `name`, or any `.blend` `filepath`) in the running Blender session. A
  pre-restore safety copy of the current scene is saved first (`safety_copy=false` to skip) so a
  wrong rollback can itself be restored. The RPC replies *before* the file opens; the reopen runs
  on a later bridge tick (`schedule_open_mainfile` → `pump`), a persistent `load_post` handler
  re-arms the pump and rewrites the discovery file, and `ping` reports `last_restore`
  (`ok`, `error`, `filepath`, `previous_file`, `safety_copy`, duration). Session state —
  checkpoints and request history — survives the reopen.
- **Auto-checkpoint before destructive edits** — new `auto_checkpoint` parameter on
  `delete_objects` and on `scatter_objects` when `count >= 20`, plus an add-on preference of the
  same name (default **off**) that enables it for every call. The result carries an
  `auto_checkpoint` entry (`auto: true`, `reason`); if the copy cannot be written the destructive
  edit is refused instead of silently losing work.
- End-to-end suite expanded from 48 to **60** checks (keyframe insert/interpolate/delete, turntable
  MP4 output with the exact requested filename, scene-state restoration, parameter validation,
  contact-sheet layout with a single image block and `cell_size`, `compare_renders` output and
  validation, MCP resources and prompts including error codes and prompt arguments, auto-checkpoint
  via parameter and preference, and a full checkpoint → mutate → restore → undo-the-rollback cycle
  that proves the bridge, checkpoints and request history survive the reopen).
- CI sanity step now also asserts 7 references + 7 prompts inside the skill zip, plugin zip and
  `.mcpb` extension.
- `render_turntable` is treated as read-only in `get_request_history` (like `render_multiview`).

### Changed

- Docs, skill, prompt templates and the landing page updated for **30 tools**; the turntable prompt
  template now uses `render_turntable` / `keyframe_object` instead of raw `run_python` keyframes.
- `references/live-scene-safety.md` and the tool cookbook now document `restore_checkpoint`,
  auto-checkpoint and the pre-restore safety copy.
- README roadmap: the v0.6 "showcase" milestone shipped (turntable, contact sheets, comparisons,
  resources & prompts, in-session restore); the remaining plan is re-labelled v0.7 "depth &
  reliability" and v0.8 "trust & distribution".

### Fixed

- `scripts/build_claude_bundles.py` now copies `references/` into the skill tree as well as the
  plugin tree, so `dist/shadevane-skill.zip` ships the 7 reference docs its `SKILL.md` points to.
- `render_image` now restores the render, frame and output settings it temporarily overrides
  (`engine`, resolution, `samples`, `film_transparent`, `camera`, frame), matching the docs.
  `render_multiview` also restores EEVEE's `taa_render_samples`.
- `validate_scene` no longer crashes when an object's bounds could not be computed.
- Corrected stale docs: the `visual-inspection.md` example view (`side` → `right`), the plugin
  marketplace description (18 → 26 tools), the README build comment, the plugin README bridge
  start-up timing, and the 0.1.0/0.2.0 changelog entries (restored to their historical names).
- End-to-end suite expanded from 47 to **48** checks (`render_image` override restoration).

## [0.5.0] - 2026-12-27

Project renamed from **BpyBridge** to **Shadevane** to give the tool a distinct,
ownable studio identity (no name collisions with other Blender/MCP projects).

### Changed

- Renamed display name, repo slug, add-on package (`blender_addon/shadevane/`), MCP server
  (`mcp_server/shadevane_mcp_server.py`), MCP client alias (`shadevane`), discovery file
  (`%TEMP%/shadevane.json`), env vars (`SHADEVANE_URL` / `TOKEN` / `DEBUG`) and all Claude
  skill/plugin/Desktop bundles.
- `install_mcp.py` now registers the server under `shadevane`; `install_addon.py` disables
  legacy `bpybridge` and `blender_agent_bridge` add-ons automatically to avoid port 9876 conflicts.
- Updated README, `llms.txt`, `SECURITY.md`, `CONTRIBUTING.md`, CI, templates, references,
  configs, examples and tests.

### Compatibility

- The MCP server still reads `bpybridge.json` and `blender-agent-bridge.json` discovery files
  and `BPYBRIDGE_*` / `BLENDER_AGENT_BRIDGE_*` env vars as migration fallbacks.
- Re-run `python scripts/install_mcp.py --client all`, install `shadevane-0.5.0.zip` in Blender,
  and restart your agents to switch to the `shadevane` MCP alias.

## [0.4.0] - 2026-12-27

High-leverage quality tools for taking a blocking pass to a finished render (22 → 26 tools).

### Added

- **`validate_scene`** — read-only audit for floating objects, significant bounding-box
  intersections, missing materials, degenerate scale and leftover temp objects, with concrete
  fix hints.
- **`scatter_objects`** — seeded procedural placement of an existing mesh or a primitive type,
  with raycast surface snapping, minimum XY spacing, rotation/scale jitter and linked mesh
  instances.
- **`build_material`** — procedural weathered Principled BSDF shaders from 11 presets (plaster,
  cracked plaster, weathered wood, rusty metal, asphalt, concrete, brick, fabric, foliage,
  dirty glass, puddle), with overrides and optional assignment.
- **`set_atmosphere`** — six mood presets (`dusk`, `overcast`, `daylight`, `golden_hour`,
  `neon_night`, `abandoned`) applying world colour/strength, a dedicated `ShadevaneAtmosSun`,
  optional distance haze and exposure in one call.
- **`references/advanced-tools.md`** — preset tables, exact JSON recipes and a combined workflow.

### Changed

- Tool count is now **26**; `templates/AGENTS.md`, both `SKILL.md` copies, `tool-cookbook.md`,
  `llms.txt`, `README.md` and `templates/README.md` document the new tools.
- End-to-end suite expanded from 42 to **47** checks.

## [0.3.0] - 2026-12-26

Visual feedback loop and project safety, based on community feedback about professional 3D workflows.

### Added

- **`render_multiview`** — render up to seven named angles (`three_quarter`, `front`, `back`,
  `right`, `left`, `top`, `bottom`) in one call with inline image blocks. Auto-frames the visible
  mesh bounds (or an explicit `target`/`distance`) and restores the original camera and render
  settings afterwards.
- **`create_checkpoint` / `list_checkpoints`** — save a safe `.blend` snapshot **copy** before
  risky edits without changing the open scene. Up to 50 checkpoints are tracked per session.
  To roll back, open the snapshot `.blend` in Blender (in-session rollback via `open_mainfile`
  was deliberately avoided because it can hang a live bridge request).
- **`get_request_history`** — audit recent mutating calls (method, timestamp, ok/error) so agents
  don't duplicate a batch that partially succeeded. Read-only calls and tokens are excluded.
- **Visual inspection reference** (`references/visual-inspection.md`) — multi-angle preview loop,
  defect checklist by category, and fixes for common render problems.
- **Environment composition reference** (`references/environment-composition.md`) — spatial
  planning, human-scale anchors, layered building, and room / street / vegetation recipes.
- **Environment prompt template** (`templates/prompts/environment-scene.md`) — plan → approval →
  checkpoint → layered build → multi-angle visual inspection → iterate → deliver.

### Changed

- Tool count is now **22**; agent rules (`templates/AGENTS.md`), Claude skill/plugin `SKILL.md`,
  `references/tool-cookbook.md`, `llms.txt` and `README.md` now teach the plan → approval →
  checkpoint → multi-angle visual verification workflow.
- End-to-end suite expanded from 38 to **42** checks.

## [0.2.0] - 2026-12-26

Project renamed from **Blender Agent Bridge** to **BpyBridge** to avoid name collisions, with
agent templates, references and community infrastructure added.

### Added

- **Agent templates** (`templates/`) — drop-in `AGENTS.md` rules file for Codex / Claude Code /
  Cursor plus 6 copy-paste task prompts (product shot, low-poly asset, safe scene edit,
  material & lighting study, turntable animation, export deliverable).
- **Agent references** (`references/`) — exact JSON cookbook for all 18 tools, materials &
  lighting recipes, live-scene safety checklist, and Blender 3.6 → 5.x compatibility notes.
  Bundled into the Claude skill zip, Claude Code plugin, and Desktop `.mcpb`.
- **Community files** — `CODE_OF_CONDUCT.md`, `SECURITY.md`, issue/PR templates, GitHub
  Discussions, and contributor labels.
- **Polished README** — table of contents, compact Mermaid architecture diagram, collapsible
  setup details, and updated troubleshooting (stale MCP paths, Blender extension port conflict).

### Changed

- Renamed display name, repo slug, add-on package (`blender_addon/bpybridge/`), MCP server file
  (`mcp_server/bpybridge_mcp_server.py`), MCP client alias (`bpybridge`), discovery file
  (`%TEMP%/bpybridge.json`), env vars (`BPYBRIDGE_URL` / `TOKEN` / `DEBUG`) and all Claude bundles.
- `install_mcp.py` now registers the server under `bpybridge`; `install_addon.py` disables a
  legacy `blender_agent_bridge` add-on automatically to avoid port 9876 conflicts.

### Compatibility

- The MCP server still reads the legacy `blender-agent-bridge.json` discovery file and
  `BLENDER_AGENT_BRIDGE_*` env vars as migration fallbacks.
- Re-run `python scripts/install_mcp.py --client all` and restart your agents to switch to the
  `bpybridge` MCP alias.

## [0.1.0] - 2026-12-25

Initial public release (originally published as **Blender Agent Bridge**).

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
- **Tests** — 36-check headless end-to-end suite (`tests/e2e_test.py`) covering the MCP handshake,
  every tool, Cycles rendering with inline images, export/import round-trips, `run_python` error
  paths, token rejection and malformed requests.
- **CI** — GitHub Actions workflow running the end-to-end suite on Ubuntu with Blender 4.0.2 and
  4.2.3.
