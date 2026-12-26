# Low-poly asset + GLB export

**Use when:** you want a stylised game-ready object with clean geometry and an exported `.glb`.

**Prompt to paste:**

```text
Use the bpybridge tools to model a low-poly coffee mug on a small wooden coaster:
a tapered cylinder body, a torus handle, flat-shaded facets, warm ceramic and wood
materials. Keep the poly count low, place it on a neutral backdrop, preview the render,
then save the .blend and export only the mug + coaster as a GLB to an absolute path
of your choice and report the path.
```

**Expected flow:** `get_scene_info` → `create_primitive` + `modify_object` / `run_python` (taper
via `bmesh`) → `create_material` → `select_objects` → `export_scene(format='glb',
selected_only=true)` → `save_blend`.

**Tips:** keep `segments` low (8–12), `shade_smooth: false` for the faceted look, use absolute
export paths.
