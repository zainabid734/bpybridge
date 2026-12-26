# Clean up & export deliverable

**Use when:** a scene is ready and you want a tidy `.blend` plus game/3D-format exports.

**Prompt to paste:**

```text
Inspect my open scene with the bpybridge tools, list the objects and any obvious issues
(missing materials, intersecting geometry, default names), then:
1. Save the scene as a new .blend file at an absolute path you choose.
2. Export the whole scene as GLB, and export just the hero object (select it first) as FBX.
3. Report every output path and file size, plus anything you noticed but did not change.
Do not delete or rename my existing objects.
```

**Expected flow:** `get_scene_info(detail='full')` → `save_blend(filepath='C:/…')` →
`export_scene(format='glb')` → `select_objects` → `export_scene(format='fbx', selected_only=true)`.

**Reference:** [`../../references/tool-cookbook.md`](../../references/tool-cookbook.md) §6
