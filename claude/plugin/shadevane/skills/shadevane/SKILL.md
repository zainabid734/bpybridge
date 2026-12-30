---
name: shadevane
description: Build, edit, light, render, animate and export 3D scenes in a live Blender session through Shadevane. Use when the user asks to model or modify anything in Blender, make a 3D scene or product shot, apply materials or modifiers, set up cameras and lighting, render a preview, or export .blend/.glb/.fbx/.obj/.stl files. Requires Blender to be open with the Shadevane add-on enabled.
---

# Shadevane (live Blender session)

You are driving a **real, running Blender window** on the user's machine through the
Shadevane add-on. Everything you build appears immediately in their viewport,
and the user may have their own work open — treat the scene as shared and handle it with care.

## 1. Check the connection first

Use the `shadevane` MCP tools when they are available (names: `get_scene_info`, `run_python`,
`create_primitive`, `modify_object`, `delete_objects`, `create_material`, `assign_material`,
`add_modifier`, `create_camera`, `add_light`, `set_render_settings`, `render_image`,
`render_multiview`, `compare_renders`, `render_turntable`, `keyframe_object`, `get_viewport_screenshot`, `export_scene`, `import_scene`, `save_blend`,
`select_objects`, `create_checkpoint`, `list_checkpoints`, `restore_checkpoint`, `get_request_history`, `get_request_status`,
`validate_scene`, `scatter_objects`, `build_material`, `set_atmosphere`, `ping`).

If no `shadevane` tools are exposed, use the bundled CLI (this skill's folder is the one containing
this `SKILL.md`):

```bash
python scripts/shadevane_cli.py check            # connection + scene summary
python scripts/shadevane_cli.py tools            # list the 38 tools
python scripts/shadevane_cli.py schema <tool>    # full parameter schema
python scripts/shadevane_cli.py scene --detail summary
python scripts/shadevane_cli.py call <tool> '{"json": "args"}'
```

`call` prints the same result the MCP tool would return and exits non-zero on error. When a tool
returns an image (render / viewport screenshot), the picture is saved to the `filepath` in the
result — open that file to actually look at it.

If neither works and you see *"Cannot reach Blender"*: Blender isn't open, or the add-on is
disabled. Ask the user to open Blender (the bridge auto-starts ~1.5 s after launch; they can confirm
under 3D Viewport → `N` → **Shadevane** → "Bridge running"). Do not try to launch Blender yourself.

## 2. Look before you touch

1. Call `get_scene_info` (default summary). Learn what already exists: object names, types,
   what is selected, the active camera, render engine, world colour.
2. If the scene is **the user's own work** (many objects, a named file, not the default cube):
   - Never delete or overwrite their objects unless they asked.
   - Give everything you create a clear, unique name (`Mug_Body`, `Key_Light`, …).
   - Call `create_checkpoint(name="before_<task>")` before large or destructive edits. It saves a
     `.blend` **copy** without changing the open file. If the edit goes wrong,
     `restore_checkpoint(name="before_<task>")` reopens it in the same session (a `pre_restore_*`
     safety copy is saved first; confirm with `ping.last_restore.ok`). `delete_objects` and
     `scatter_objects` (20+ objects) also accept `auto_checkpoint: true`.
   - Don't save over their file unless they say so.
3. For a **large or multi-step request** (e.g. a full environment), write a short plan — bounds,
   coordinate convention, layers, collections — and get approval before editing. See
   `references/environment-composition.md`.
4. If the scene is the default startup (Cube, Light, Camera), it's fine to reuse the camera/light
   or build fresh, but still prefer adding over deleting.

## 3. The working loop

```
inspect → plan / approval → checkpoint → build with high-level tools
        → cheap multiview preview → LOOK at every image → list defects → fix
        → re-preview → final render → save / export
```

- **Checkpoint first**: `create_checkpoint` before big batches or deletions; use
  `get_request_history` before retrying a batch so you don't duplicate a partial run. Pass a unique
  `request_id` on mutating calls and check `get_request_status(request_id)` after a timeout to see
  whether Blender finished the work (it answers even while a long render is running).
  If a step ruins the scene, `restore_checkpoint(name=...)` rolls back in-session — it replies
  before the file reopens, so poll `ping` until `last_restore.ok` is true before continuing.
- **Preview cheaply and from several angles**: `render_multiview` with
  `views: ["three_quarter", "front", "top"]`, `resolution_x: 640, resolution_y: 400,
  samples: 16, include_image: true` (or `render_image` for a single hero angle,
  `get_viewport_screenshot` in a GUI session). Low samples render in seconds.
  `render_multiview` auto-frames the scene and restores the original camera afterwards.
- **Actually look**: `include_image: true` puts every picture into your context — check framing,
  lighting, materials, scale, floating or intersecting objects. Write down concrete defects before
  editing. Never claim a scene looks good without seeing it. See `references/visual-inspection.md`.
- **Use the quality tools**: `validate_scene` flags floating props, intersections and missing
  materials; `scatter_objects` places repeated props with seeded spacing and surface snapping;
  `build_material` creates weathered procedural shaders from presets; `set_atmosphere` applies
  a coherent lighting/fog/exposure mood. See `references/advanced-tools.md`.
- **Iterate in place**: tweak with `modify_object` / `create_material` / `build_material` /
  `add_modifier`, re-render the same angles, and only then do the final `render_image` at higher
  samples/resolution.
- **Finalize**: `save_blend` (new path or user's path as agreed) and/or `export_scene` when a
  deliverable was asked for. Report the absolute paths of the files you produced.

## 4. Conventions

- Units are **metres**, **Z is up**, rotations are in **degrees** (Euler XYZ).
- Colours: hex strings like `'#ff8800'` (sRGB) or linear RGB lists `[r, g, b]` 0–1. Passing a colour
  to `create_primitive(material='#…')` auto-creates and assigns a Principled material.
- `create_primitive`: `type` ∈ cube, sphere, ico_sphere, cylinder, cone, plane, torus, monkey.
  `location` is the object origin. `size` (cube/plane), `radius` (sphere/ico/cylinder/cone),
  `depth`, `major_radius`/`minor_radius` (torus), `segments`, `subdivisions`. `shade_smooth: true`
  for organic shapes. Always pass `name`.
- `create_camera`: give `location` **and** `look_at` — it aims the camera for you. `lens` 35–50 mm
  is a natural product-shot look, 85 mm for portraits, 24 mm for interiors. `make_active` defaults true.
- `add_light`: `type` POINT / SUN / SPOT / AREA. `AREA` with `size` 1–3 m and `energy` 300–1500 W at
  2–4 m distance gives soft studio light; `SUN` energy 3–5 for daylight. Use `look_at` to aim it.
  A classic 3-point setup: warm key AREA front-left, cooler fill AREA front-right (weaker), rim behind.
- `create_material`: Principled BSDF knobs — `metallic`, `roughness`, `emission` + `emission_strength`,
  `alpha`, `transmission`, `ior`, `coat`, `sheen`. Glass ≈ transmission 1, roughness 0, ior 1.45.
  Glowing orb ≈ emission colour + strength 5–15.
- `edit_material_nodes(recipe="pbr_surface")` and `apply_pbr_material`: for realistic surfaces, use PBR
  maps instead of flat colours — per-pixel roughness variation, tangent-space `Normal Map` for
  micro-relief, AO/cavity for crevices, and real displacement for silhouette. Data maps must be
  `Non-Color`; `apply_pbr_material` handles this. See `references/pbr-materials.md`.
- `add_modifier`: `type` e.g. BEVEL (`params: {"width": 0.02, "segments": 3}`), SUBSURF (`levels`),
  SOLIDIFY (`thickness`), MIRROR, ARRAY, DISPLACE, BOOLEAN (`object` name).
- `set_render_settings`: `engine` CYCLES or EEVEE (BLENDER_EEVEE_NEXT / BLENDER_WORKBENCH on 4.2+ also
  accepted), `resolution_x/y`, `samples`, `film_transparent`, `world_color`, `world_strength`, `camera`.
- File paths: **absolute paths** go where you say; relative paths land in the add-on's output folder
  (`%TEMP%/shadevane` by default). Prefer absolute paths for deliverables.
- Object-name mistakes come back as errors with *"Did you mean: …"* — use the suggestion instead of guessing.
- Long operations: pass `timeout` (seconds) for big Cycles renders, heavy `run_python`, or large exports.
  Keep previews small first.

## 5. When to use `run_python`

The 36 high-level tools cover most modelling; `run_python` is the escape hatch for anything custom.
Pre-defined globals: `bpy`, `bmesh`, `mathutils`, `Vector`, `Euler`, `Matrix`, `math`, `json`,
`random`, `os`, `time`. Capture output with `print()`; assign a JSON-serialisable value to
`result = …` to return structured data. Each call gets a fresh namespace; the scene is the persistent state.

Good uses: procedural meshes via `bmesh`, geometry-nodes modifiers, drivers, custom node trees,
parenting/collections, batch operations. For simple animation prefer `keyframe_object` and
`render_turntable`; use `run_python` (`obj.keyframe_insert`) for complex rigs.

```python
# example: tapered procedural tower via bmesh
import bmesh, math
me = bpy.data.meshes.new("Tower"); bm = bmesh.new()
bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=1.0, radius2=0.6, depth=3.0)
bm.to_mesh(me); bm.free()
ob = bpy.data.objects.new("Tower", me); bpy.context.collection.objects.link(ob)
result = {"name": ob.name, "verts": len(me.vertices)}
```

Caution: Blender operators that depend on UI context (`bpy.ops.uv.*`, `bpy.ops.object.editmode_toggle`,
`bpy.ops.mesh.*`) can crash Blender 4.0 on heavy meshes. On large scenes, run them on **one object at a
time**, `save_blend` first, and prefer data-API/bmesh code over operators.

## 6. Recipes

- **Product / hero shot from an empty-ish scene**: create a ground `plane` (size 20, matte material) →
  build subject from primitives + bevel/subsurf → materials → `create_camera(location=[…], look_at=subject)`
  → key/fill/rim AREA lights → `set_render_settings(engine='CYCLES', samples=…, world_color='#101014')`
  → preview render → adjust → final render at 1280×800+, `save_blend`, `export_scene`.
- **Edit existing objects**: `get_scene_info` → `modify_object(name=…, location/rotation/scale/rename)` or
  `add_modifier` → preview. To recolour: `create_material` then `assign_material(object, material)`.
- **Deliver a 3D file**: `export_scene(filepath='C:/…/model.glb', format='glb', selected_only=…)` —
  formats: glb, gltf, fbx, obj, stl. Use `select_objects` first if exporting only part of the scene.
- **Animation**: `keyframe_object(name, frame, channel='location'|'rotation_euler'|'scale', value=…,
  interpolation='LINEAR')` at two frames → set `frame_start`/`frame_end`/`fps` via `set_render_settings` →
  preview a `frame` with `render_image`, or render a spinning MP4 with `render_turntable(frames=…, fps=…,
  include_image=true)` (Blender's built-in FFmpeg, no external tools; restores camera and settings).
- **Check the viewport**: `get_viewport_screenshot` returns what the user actually sees (GUI only; it fails
  in background mode — fall back to `render_image`).

## 7. Reporting back

When done, tell the user briefly: what you built/changed (object names), where the render and any
exported/saved files are (full paths), and anything you noticed but didn't touch. Keep it short.

## 8. Bundled references

Read these when you need exact parameters or recipes (they sit next to this `SKILL.md`):

- `references/tool-cookbook.md` — copy-paste JSON arguments for all 38 tools
- `references/advanced-tools.md` — validate_scene, scatter_objects, build_material, set_atmosphere recipes
- `references/visual-inspection.md` — multi-angle feedback loop, defect checklist, multiview recipes
- `references/environment-composition.md` — spatial planning, layers, scale anchors, room/street/vegetation recipes
- `references/materials-and-lighting.md` — Principled BSDF recipes, 3-point/daylight/neon presets, camera & render settings
- `references/live-scene-safety.md` — checklist for editing a user's open scene safely
- `references/blender-compatibility.md` — Blender 3.6 → 5.x, headless limits, discovery/env vars
- `references/asset-libraries.md` — CC0 reference sources (Poly Haven, ambientCG, Kenney), Sketchfab links, license rules; propose before downloading
- `references/pbr-materials.md` — PBR vocabulary, colour-space rules, real-world roughness/metallic values, normal vs bump vs displacement
- `references/fidelity-and-realism.md` — fidelity router, anti-stylization guardrails, per-category photoreal checklists, close-up inspection gate
- `references/style-presets.md` — 8 style presets as a parameter
- `references/real-world-references.md` — curated CC0/open image, anatomy and video references, license rules
- `references/full-blender-studio.md` — subsystem selection matrix for Geometry Nodes, shader/compositor, sculpt, rigging, physics, VSE
- `references/geometry-nodes-cookbook.md` — reusable graphs and safe `run_python` node-tree construction
- `references/addons-and-plugins.md` — discovering and using installed Blender add-ons, headless caveats
- `references/multi-agent-workflow.md` — 6 agent roles, single-writer phases, `.shadevane/brief.md`, independent reviewer
- `skills/` — 8 category skills (`characters`, `animals-creatures`, `environments-scenes`, `architecture`, `props-hard-surface`, `vehicles`, `nature-foliage`, `animation-cinematics`)
- `agents/` — 6 production workflow role prompts (`orchestrator`, `reference-researcher`, `modeler`, `lookdev-artist`, `animation-delivery`, `review-qa`)
- `assets/reference-sheets/` — 4 original offline SVG anatomy and PBR charts

The same guides are also exposed over MCP as resources (`shadevane://references/<name>`), and the
7 task templates, 8 `skill_*` category skills and 6 `agent_*` roles as MCP prompts when your client
supports resources/prompts. Copy-paste task prompts also live in `prompts/` next to this file
(or `templates/prompts/` in the repository), plus a drop-in `AGENTS.md` rules template in `templates/`.
