# Tool cookbook

Exact call shapes for all 31 `shadevane` MCP tools. Use these when you want a reliable starting
point instead of guessing parameter names. In Claude/Codex the tools are called directly; with the
CLI fallback the same JSON goes into `python scripts/shadevane_cli.py call <tool> '<json>'`.

Conventions: metres, **Z up**, rotations in **degrees (Euler XYZ)**, colours as hex `'#rrggbb'`
(sRGB) or linear `[r, g, b]`. Always give created objects a descriptive `name`. Every mutating
tool accepts an optional `request_id` for idempotent retries and status tracking (see section 9).

## 1. Inspect

```json
// get_scene_info — call this FIRST
{"detail": "summary"}
{"detail": "full", "max_objects": 200}
```

`summary` gives objects, transforms, materials, modifiers, selection, world and render settings.
`full` adds mesh stats and light/camera data.

```json
// ping — connection + Blender version + open file
{}
```

## 2. Build geometry

```json
// create_primitive — type: cube | sphere | ico_sphere | cylinder | cone | plane | torus | monkey
{"type": "cube", "name": "Pedestal", "location": [0, 0, 0.2], "size": 1.2,
 "material": "#23262e", "collection": "Product"}
{"type": "torus", "name": "GoldRing", "location": [0, 0, 0.9],
 "major_radius": 0.55, "minor_radius": 0.05, "material": "#e8b44c", "shade_smooth": true}
{"type": "plane", "name": "Floor", "size": 20, "material": "#11131a"}
```

`location` is the object **origin**, so a cube of `size: 1.2` centred at `z: 0.2` spans `-0.4…0.8`.
`material` accepts a hex string (auto-creates a Principled material) or an existing material name.

```json
// modify_object — only pass the fields you want to change
{"name": "Pedestal", "location": [0, 0, 0.25], "rotation": [0, 0, 15], "scale": [1, 1, 0.8]}
{"name": "Pedestal", "rename": "Base_Pedestal"}
{"name": "Floor", "hide_viewport": false, "hide_render": false}
```

```json
// add_modifier — 'params' are the modifier's RNA properties
{"object": "Base_Pedestal", "type": "BEVEL", "params": {"width": 0.03, "segments": 3}}
{"object": "HeroSphere", "type": "SUBSURF", "params": {"levels": 2, "render_levels": 2}}
{"object": "Wall", "type": "SOLIDIFY", "params": {"thickness": 0.05}}
{"object": "Pillar", "type": "ARRAY", "params": {"count": 5, "relative_offset_displace": [1.2, 0, 0]}}
{"object": "Wing", "type": "MIRROR"}
{"object": "Block", "type": "BOOLEAN", "params": {"object": "Cutter", "operation": "DIFFERENCE"}}
```

```json
// delete_objects — destructive; use only on objects you created or with user permission
{"names": ["Cube", "Light"], "include_children": false}
// optional: "auto_checkpoint": true saves a .blend copy first (result.auto_checkpoint)
{"names": ["Temp_*"], "include_children": true, "auto_checkpoint": true}
```

Misspelled names return a `"Did you mean: …"` hint — use it instead of guessing again.

## 3. Materials

```json
// create_material — Principled BSDF; call again with the same name to update
{"name": "Mat_Gold", "color": "#e8b44c", "metallic": 0.95, "roughness": 0.18}
{"name": "Mat_Glass", "color": "#cfe8ff", "transmission": 1.0, "roughness": 0.02, "ior": 1.45}
{"name": "Mat_MintGlow", "color": "#4ff5c3", "emission": "#4ff5c3", "emission_strength": 8}
{"name": "Mat_Ceramic", "color": "#f2ece1", "roughness": 0.35, "coat": 0.3}
```

Other knobs: `alpha`, `sheen`, `specular`. Then assign:

```json
{"object": "HeroSphere", "material": "Mat_Gold"}
```

## 4. Cameras & lights

```json
// create_camera — look_at aims it for you; make_active defaults true
{"name": "HeroCam", "location": [3.5, -4.0, 2.2], "look_at": [0, 0, 0.6], "lens": 45}
```

```json
// add_light — POINT / SUN / SPOT / AREA; AREA energy in W, SUN in irradiance
{"type": "AREA", "name": "Key_Light", "location": [3, -3, 4], "look_at": [0, 0, 0.6],
 "energy": 900, "color": "#ffe0b8", "size": 2.5}
{"type": "AREA", "name": "Fill_Light", "location": [-3, -2, 2.5], "look_at": [0, 0, 0.6],
 "energy": 300, "color": "#b9d4ff", "size": 3.0}
{"type": "SUN", "name": "Sun", "rotation": [45, 0, -30], "energy": 3.5, "color": "#fff5e0"}
{"type": "SPOT", "name": "Rim", "location": [0, 3, 3], "look_at": [0, 0, 0.6],
 "energy": 700, "spot_size_deg": 40}
```

## 5. Render & inspect

```json
// set_render_settings — engine: CYCLES | EEVEE | WORKBENCH (resolved for your Blender version)
{"engine": "CYCLES", "resolution_x": 640, "resolution_y": 400, "samples": 24,
 "world_color": "#10131c", "world_strength": 0.4, "camera": "HeroCam"}
```

```json
// render_image — cheap preview first, include_image=true so you can SEE it
{"filepath": "C:/tmp/preview.png", "resolution_x": 640, "resolution_y": 400,
 "samples": 24, "include_image": true}
// final render
{"filepath": "C:/tmp/hero.png", "resolution_x": 1600, "resolution_y": 1000,
 "samples": 128, "include_image": true, "timeout": 900}
```

```json
// get_viewport_screenshot — GUI only (fails headless; use render_image there)
{"max_size": 1024, "filepath": "C:/tmp/viewport.png"}
```

```json
// render_multiview — several angles in one call; returns one image block per view
{"views": ["three_quarter", "front", "top"], "resolution_x": 640, "resolution_y": 400,
 "samples": 16, "engine": "CYCLES", "include_image": true, "filepath": "C:/tmp/preview"}
// angles: three_quarter | front | back | right | left | top | bottom
// optional: "target": [0, 0, 1], "distance": 6
// contact sheet: one labelled grid image + ONE image block (individual PNGs still saved)
{"views": ["three_quarter", "front", "right", "top"], "layout": "sheet", "columns": 2,
 "resolution_x": 640, "resolution_y": 400, "samples": 16, "include_image": true,
 "filepath": "C:/tmp/preview"}
// optional: "cell_size": 480 (cell width in px; height follows the render aspect ratio)
```

```json
// compare_renders — labelled side-by-side before/after PNG from two image files
{"before": "C:/tmp/preview_front.png", "after": "C:/tmp/fixed_front.png",
 "labels": ["blocking", "fixed"], "include_image": true, "filepath": "C:/tmp/compare.png"}
// optional: "cell_size": 480 (width of each side; both sides are scaled to the same size)
```

The temporary inspection camera is deleted and the original camera + render settings are restored.
See [`visual-inspection.md`](visual-inspection.md) for the defect → fix loop.

```json
// render_turntable — orbit the subject and encode an MP4 with Blender's built-in FFmpeg (no ffmpeg CLI)
{"frames": 36, "fps": 24, "angle": 360, "elevation": 20, "resolution_x": 960, "resolution_y": 600,
 "samples": 48, "include_image": true, "filepath": "C:/tmp/turntable.mp4", "timeout": 900}
// optional: "target": [0, 0, 1], "distance": 6, "engine": "CYCLES"
// frame N+1 == frame 1, so 360° gives a seamless loop; include_image adds a mid-orbit poster still
```

`render_turntable` creates a temporary orbit rig, renders frames `1..frames` at `fps` (linear
interpolation), removes the rig and restores the camera, frame range, fps, resolution, samples, engine
and output format. The requested `.mp4` path is used verbatim.

### Animation

```json
// keyframe_object — location / rotation_euler (degrees) / scale at a frame
{"name": "Hero", "frame": 1, "channel": "location", "value": [0, 0, 0], "interpolation": "LINEAR"}
{"name": "Hero", "frame": 48, "channel": "location", "value": [0, 0, 2]}
{"name": "Hero", "frame": 1, "channel": "rotation_euler", "value": 0}
{"name": "Hero", "frame": 48, "channel": "rotation_euler", "value": 180}   // single number = Z rotation
{"name": "Hero", "frame": 1, "channel": "scale", "value": 1.5}             // single number = uniform
{"name": "Hero", "frame": 48, "channel": "rotation_euler", "delete": true}
```

`keyframes` in the reply lists every keyed frame for that channel. Set the range with
`set_render_settings(frame_start=1, frame_end=48, fps=24)`, preview any frame with
`render_image(frame=24)`, or render the whole move with `render_turntable`.

## 6. Deliverables

```json
// save_blend — absolute path recommended; omit filepath to save in place
{"filepath": "C:/output/my_scene.blend"}
```

```json
// export_scene — format: glb | gltf | fbx | obj | stl
{"filepath": "C:/output/model.glb", "format": "glb", "selected_only": false, "apply_modifiers": true}
```

To export only part of the scene, call `select_objects` first:

```json
{"names": ["HeroSphere", "GoldRing"], "active": "HeroSphere", "deselect_all": true}
```

```json
// import_scene
{"filepath": "C:/assets/chair.glb", "format": "glb"}
```

## 7. Escape hatch

```json
// run_python — required: code; optional description + timeout (seconds)
{"description": "Build a tapered tower via bmesh", "code": "import bmesh\nbm = bmesh.new()\n...\nresult = {'name': ob.name}"}
```

Pre-defined globals: `bpy`, `bmesh`, `mathutils`, `Vector`, `Euler`, `Matrix`, `math`, `json`,
`random`, `os`, `time`. `print()` is captured; assign JSON-serialisable data to `result`.
Use it for procedural meshes, node trees, keyframes, drivers, collections, and batch operations —
but prefer the high-level tools when they cover the job.

## 8. Selection

```json
{"names": ["HeroSphere"], "active": "HeroSphere"}
{"deselect_all": true}
```

## 9. Project safety & audit

```json
// create_checkpoint — saves a .blend COPY; the open scene is unchanged
{"name": "before_destructive_edit"}
{"name": "before_scatter", "filepath": "C:/output/checkpoints/before_scatter.blend"}
```

```json
// list_checkpoints — snapshots created in this bridge session (max 50 kept in memory)
{"limit": 20}
// each entry: name, filepath, size_bytes, exists, auto, optional reason
```

```json
// restore_checkpoint — reopen a checkpoint in this session (by name, or any .blend path)
{"name": "before_destructive_edit"}
// optional: "safety_copy": false skips the automatic pre_restore_<stamp> copy of the current scene
{"filepath": "C:/output/checkpoints/before_scatter.blend", "safety_copy": false}
// reply: {"scheduled": true, "filepath": ..., "previous_file": ..., "safety_copy": {...}}
// the file opens on the next bridge tick, AFTER the reply: poll ping until last_restore.ok is true
```

```json
// get_request_history — recent mutating calls (method, request_id, ok, timestamp, error)
{"limit": 25}

// get_request_status — check a request_id (queued/running/done/failed/cancelled)
// served on the HTTP thread, so it works while Blender's main thread is busy in a long render
{"request_id": "scene_build_phase1"}
// reply: request_id, method, status, created_at, started_at, finished_at, ok, error,
//        result_summary (compact), replay_count. Unknown id -> OpError.

// idempotency: attach request_id to any mutating call; retrying with the same id and
// arguments returns the original result instead of running twice
{"type": "cube", "name": "Hero", "request_id": "create_hero_01"}
```

Checkpoints are safe `.blend` copies made with `save_as_mainfile(copy=True)`; creating one does
not change the file open in Blender. `restore_checkpoint` performs the rollback in-session: it
saves a `pre_restore_<timestamp>` safety copy of the current scene (unless `safety_copy=false`),
replies immediately, then reopens the checkpoint on the next bridge tick. Confirm the result with
`ping` (`file`, `last_restore.ok`) and `get_scene_info`. Restoring the `pre_restore_*` copy undoes
the rollback. `delete_objects` and `scatter_objects` (from 20 objects) accept `auto_checkpoint=true`
— the add-on preference *Auto-checkpoint before destructive edits* (default off) turns that on for
every call. Use `get_request_history` before retrying a large batch so you don't duplicate work
that partially succeeded.

## 10. Advanced quality tools

```json
// validate_scene — read-only audit for floating / intersecting / unmaterialed meshes
{"ground_tolerance": 0.05, "include_bounds": false}
```

```json
// scatter_objects — seeded placement with surface snapping and shared mesh instances
{"source": "PebbleMesh", "count": 40, "seed": 42, "surface": "Road",
 "area": [-5, 5, -12, 12], "min_distance": 0.35, "z_offset": 0.05,
 "collection": "Env_Props", "auto_checkpoint": true}
// 'source' can also be a primitive: cube | sphere | ico_sphere | cylinder | cone | plane | torus | monkey
```

```json
// build_material — procedural weathered presets (plaster, cracked_plaster, weathered_wood,
// rusty_metal, asphalt, concrete, brick, fabric, foliage, dirty_glass, puddle)
{"name": "Mat_CrackedWall", "preset": "cracked_plaster", "dirt": 0.5,
 "bump": 0.3, "assign_to": ["Wall_North", "Wall_South"]}
```

```json
// set_atmosphere — mood presets: dusk | overcast | daylight | golden_hour | neon_night | abandoned
{"preset": "abandoned", "fog_density": 0.012, "exposure": -0.2}
// pass "create_fog": false or "fog_density": 0 to remove haze
```

```json
// add_geo_nodes — presets: scatter_on_faces | array_along_curve | instance_points | grid_array
{"object": "Ground", "preset": "scatter_on_faces", "source": "PebbleMesh",
 "density": 20, "distance": 0.35, "seed": 42, "realize": true}
// 'source' is optional (unit cube sized by `size`); visible in get_scene_info(detail="full")

// edit_material_nodes — recipes: triplanar_mapping | gradient_ramp | emissive_mask | pbr_surface
{"material": "Mat_Triplanar", "recipe": "triplanar_mapping",
 "color_a": "#223344", "color_b": "#ccaa77", "scale": 6.0, "assign_to": ["Wall_North"]}
// pbr_surface: macro albedo + cavity AO + per-pixel roughness + bump + optional displacement
{"material": "Mat_Stone", "recipe": "pbr_surface", "color_a": "#5f5b52", "color_b": "#9a9384",
 "scale": 6.0, "roughness": 0.72, "strength": 1.5, "displacement": 0.06,
 "assign_to": ["Wall_North"]}

// apply_pbr_material — local PBR texture set (data maps automatically set to Non-Color)
{"name": "Mat_Cobblestone", "base_color": "C:/tex/cobble_diff.jpg",
 "roughness": "C:/tex/cobble_rough.jpg", "normal": "C:/tex/cobble_nor_gl.png",
 "ao": "C:/tex/cobble_ao.jpg", "displacement": "C:/tex/cobble_disp.png",
 "uv_scale": 2.0, "normal_strength": 0.8, "ao_strength": 0.45,
 "displacement_scale": 0.03, "true_displacement": false, "assign_to": ["Ground"]}
// or packed ARM (R=AO, G=Roughness, B=Metallic): {"name": "Mat_Concrete", "arm": "C:/tex/concrete_arm.jpg"}
```

```json
// optimize_mesh — triangle budget + LODs (headless-safe data API, bakes modifiers)
{"object": "HeroProp", "target_triangles": 2000, "lod_count": 2, "lod_floor": 0.2}
// or keep the original and create HeroProp_OPT: {"object": "HeroProp", "ratio": 0.5, "keep_original": true}

// create_collision_mesh — CONVEX_HULL (*_UCX) | BOX (*_UBX) | MESH_COPY (*_COL)
{"object": "HeroProp", "shape": "CONVEX_HULL", "hide_render": true}

// pack_uvs — padded UV atlas, no edit-mode context required
{"object": "HeroProp", "island_margin": 0.02, "uv_layer": "UVMap"}
```

Full preset tables, parameters and workflow: [`advanced-tools.md`](advanced-tools.md).
