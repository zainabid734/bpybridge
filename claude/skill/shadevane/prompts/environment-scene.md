# Prompt: complete environment with visual feedback loop

Use for rooms, streets, outdoor scenes or game environments where layout and coherence matter.
Replace the bracketed parts and paste into Codex, Claude, Cursor, or any agent with Shadevane tools.

```text
Build a complete [environment description, e.g. "cosy cluttered artist's studio with a large
north-facing window, wooden desk, shelving, plants and a warm reading corner"] in my open Blender
session using the shadevane tools.

First, do NOT edit the scene yet. Read references/environment-composition.md and
references/visual-inspection.md if available, call get_scene_info and ping, then show me a short
spatial plan:
- ground footprint and coordinate convention (where is Z = 0, which way is front)
- the layers you will build (shell → structure → furniture → props → vegetation → lighting)
- collections you will create, and any assumptions about style and scale

Wait for my approval before making changes. Once I approve:
1. Call create_checkpoint(name="before_environment") so I can roll back.
2. Build in layers using high-level tools first (create_primitive, create_material,
   add_modifier, add_light, create_camera, modify_object); use run_python only for
   repeated placement / procedural details, with deterministic seeds.
3. Compute every object's Z from its actual dimensions so nothing floats or sinks. Use
   human-scale anchors (door 2.1 m, desk 0.75 m, chair seat 0.45 m). Keep walkways clear
   and group objects into named collections (Env_Shell, Env_Furniture, Env_Props, ...).
   For surfaces, use PBR rather than flat colours: read references/pbr-materials.md,
   call edit_material_nodes(recipe="pbr_surface") for procedural roughness variation,
   normal/bump relief, cavity AO and displacement where silhouette matters; if you have
   local CC0 texture maps from Poly Haven / ambientCG, wire them with apply_pbr_material
   (data maps use Non-Color, normal maps need UVs). Keep metallic near 0 or 1.
4. After the shell and again after props, call render_multiview with
   views=["three_quarter", "front", "top"], resolution_x=640, resolution_y=400,
   samples=16, engine="CYCLES", include_image=true. Actually LOOK at every returned image,
   list concrete defects (floating objects, intersections, bad proportions, lighting),
   fix them, and re-render the same angles until clean.
5. Set up lighting and a final composition with create_camera + set_render_settings,
   render a hero image with render_image(include_image=true), and inspect it too.
6. Save with save_blend to an absolute path [C:/path/to/environment.blend] and report
   all file paths plus a short list of what you fixed after visual inspection.

Never delete or overwrite my existing objects without asking. Do not claim the result looks
good unless you have seen the rendered images.
```

## Expected tool flow

`get_scene_info` → `ping` → **present plan, wait for approval** → `create_checkpoint` →
shell (`create_primitive`, `create_material`) → `render_multiview` → fix → furniture & props
(`create_primitive`, `add_modifier`, scoped `run_python`) → `render_multiview` → fix →
`add_light`, `create_camera`, `set_render_settings` → `render_image(include_image=true)` →
`save_blend` → report.

## References

- [`references/environment-composition.md`](../references/environment-composition.md) — layout
  planning, scale anchors, layering, placement rules, room/street/vegetation recipes
- [`references/visual-inspection.md`](../references/visual-inspection.md) — multiview setup,
  what to look for, defect → fix loop
- [`references/live-scene-safety.md`](../references/live-scene-safety.md) — shared-scene rules
