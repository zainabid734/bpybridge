# Advanced quality tools

Six high-leverage tools for taking a blocking pass to a finished render. They target the
mechanical problems agents struggle with when eyeballing a scene: floating props, intersections,
copy-paste repetition, flat materials, node graphs and inconsistent mood.

## `validate_scene` — find defects before rendering

Read-only audit of visible meshes. Returns `issue_count`, a `summary` by category, actionable
`issues` (up to 60) and `ok_to_render`.

```json
{"name": "validate_scene", "arguments": {"ground_tolerance": 0.05, "include_bounds": false}}
```

| Issue type | Meaning | Typical fix |
|---|---|---|
| `floating` | Mesh bottom sits above ground or any supporting object by more than `ground_tolerance`, within 4 m of ground | Lower by `gap` metres, or add a support |
| `intersections` | Two bounding boxes overlap > 5% of the smaller object's volume | `modify_object` to separate, or fix sheet/blanket clipping |
| `missing_material` | Mesh has no material slot | `assign_material` or `build_material(assign_to=…)` |
| `degenerate_scale` | A scale axis is near zero | Reset scale to ~1 |
| `temp_object` | Name contains `tmp`, `temp`, `_debug` or `ShadevaneInspect` | Delete before delivery |

Bounding-box checks are approximate — always confirm with
`render_multiview(include_image=true)` and inspect the images. Use `include_bounds: true` when you
need exact world-space coordinates for a fix.

## `scatter_objects` — seeded, snapped, spaced placement

Duplicates an existing mesh object or creates a primitive template, then places `count` copies
with deterministic randomness (`seed`), optional raycast snapping onto a `surface`, minimum XY
spacing, rotation/scale jitter and shared mesh data.

```json
{
  "name": "scatter_objects",
  "arguments": {
    "source": "PebbleMesh",
    "count": 40,
    "seed": 42,
    "surface": "Road",
    "area": [-5, 5, -12, 12],
    "min_distance": 0.35,
    "z_offset": 0.01,
    "rotation_jitter": 180,
    "scale_min": 0.6,
    "scale_max": 1.4,
    "name_prefix": "Road_Pebble_",
    "collection": "Env_Props"
  }
}
```

- `source`: an existing mesh name, or one of `cube`, `sphere`, `ico_sphere`, `cylinder`, `cone`,
  `plane`, `torus`, `monkey`.
- `area`: `[xmin, xmax, ymin, ymax]` or `{"x": [min, max], "y": [min, max]}`; defaults to
  `[-5, 5, -5, 5]`.
- `surface`: mesh name to raycast onto from above. Omit to place everything at `z_offset`.
  Raycast hit Z + `z_offset` becomes the object origin — for a cube with `size: 0.2`, add
  `z_offset: 0.1` so it rests on the surface instead of sinking halfway in.
- `instance: true` (default) shares one mesh across all copies (lightweight); `false` gives each
  copy its own editable mesh.
- `material` applies to the template only — existing source objects are never modified.
- Reuse the same `seed` for reproducible layouts; change it to try a different arrangement.

Good uses: pebbles, rubble, fallen bricks, grass tufts, trees, floor debris, repeated windows or
fence posts. Call `create_checkpoint` first for large counts, and `validate_scene` afterwards.

## `build_material` — procedural weathered shaders

Creates a Principled BSDF with noise-driven colour, roughness and bump variation from a named
preset, with optional overrides and assignment to objects.

```json
{
  "name": "build_material",
  "arguments": {
    "name": "Mat_CrackedWall",
    "preset": "cracked_plaster",
    "color": "#cfc6b6",
    "dirt": 0.5,
    "bump": 0.3,
    "assign_to": ["Wall_North", "Wall_South"]
  }
}
```

| Preset | Look | Notable parameters |
|---|---|---|
| `plaster` | Aged painted plaster | dirt, bump, noise_scale |
| `cracked_plaster` | Plaster with Voronoi crack veins | stronger default bump, cracks in normal |
| `weathered_wood` | Grained timber with grime | stretched mapping for wood grain |
| `rusty_metal` | Oxidised metal | metallic 0.8, rust-coloured grime |
| `asphalt` | Coarse road surface | high-frequency noise, bump 0.25 |
| `concrete` | Weathered concrete | neutral grime |
| `brick` | Brick courses with mortar | `ShaderNodeTexBrick`, colour1 = `color`, colour2 = grime |
| `fabric` | Woven cloth | soft, high roughness |
| `foliage` | Leaves / moss | organic colour variation |
| `dirty_glass` | Translucent grimy pane | transmission 0.85, ior 1.45 |
| `puddle` | Wet reflective water | roughness 0.03, coat 1.0 |

Overrides: `color`, `roughness`, `metallic`, `noise_scale`, `dirt` (0–1), `bump`, `assign_to`
(single object name or list). The shader uses `Object` texture coordinates, so scaling an object
scales the grain with it.

## `set_atmosphere` — mood in one call

Applies a coherent world background, a dedicated sun (`ShadevaneAtmosSun`), optional distance
haze (world volume scatter) and exposure. Existing lights are untouched.

```json
{"name": "set_atmosphere", "arguments": {"preset": "abandoned", "fog_density": 0.012, "exposure": -0.2}}
```

| Preset | Mood |
|---|---|
| `dusk` | Cool blue ambient + warm low sun, light haze |
| `overcast` | Soft grey daylight, minimal haze |
| `daylight` | Clear blue sky, bright warm sun |
| `golden_hour` | Low amber sun with warm haze |
| `neon_night` | Deep blue night, cool key light, heavy haze |
| `abandoned` | Desaturated cool light, dusty haze, slightly underexposed |

Overrides: `world_color`, `world_strength`, `sun_energy`, `sun_color`, `sun_rotation` (degrees),
`fog_density`, `fog_color`, `exposure`, `create_sun`, `create_fog`.

- Pass `"fog_density": 0` or `"create_fog": false` to remove haze (world volume scatter adds
  render time in Cycles).
- Combine with practical lights (`add_light`) for warm lamps against a cool dusk world — that
  contrast is what makes the abandoned street and bedroom scenes read well.

## `add_geo_nodes` — version-safe Geometry Nodes presets

Attaches a `NODES` modifier with a generated node group to a MESH or CURVE object. Unlike
`run_python`, socket names are resolved across Blender versions and the result is visible in
`get_scene_info(detail="full")` as a modifier with its `node_group` name. Re-applying the same
preset replaces that modifier rather than stacking duplicates.

```json
{"name": "add_geo_nodes", "arguments": {
  "object": "Ground", "preset": "scatter_on_faces",
  "source": "PebbleMesh", "density": 20, "distance": 0.35, "seed": 42, "realize": true
}}
```

| Preset | Graph | Key parameters |
|---|---|---|
| `scatter_on_faces` | Distribute Points on Faces → Instance on Points (mesh input) | `density`, `distance`, `seed`, `realize` |
| `array_along_curve` | Resample Curve → Curve to Points → Instance on Points (uses the object's curve, or an X-axis line on a mesh) | `count`, `length`, `realize` |
| `instance_points` | Mesh to Points → Instance on Points | `source`, `realize` |
| `grid_array` | Mesh Grid → Mesh to Points → Instance on Points | `count_x`, `count_y`, `spacing`, `realize` |

`source` must be a MESH object whose geometry is instanced; when omitted, a unit cube sized by
`size` (half-extent, default `0.15`) is generated inside the node group. `realize: true` appends
Realize Instances so the output can be edited as real geometry.

## `edit_material_nodes` — procedural shader graph recipes

Replaces a material's node tree with a version-safe node graph and optionally assigns it to one
or more objects. Creates the material if it does not exist. Useful when you need a specific
procedural pattern rather than one of `build_material`'s weathered presets.

```json
{"name": "edit_material_nodes", "arguments": {
  "material": "Mat_Triplanar", "recipe": "triplanar_mapping",
  "color_a": "#223344", "color_b": "#ccaa77", "scale": 6.0,
  "roughness": 0.5, "assign_to": ["Wall_North", "Wall_South"]
}}
```

| Recipe | Graph | Key parameters |
|---|---|---|
| `triplanar_mapping` | Three axis-projected Noise textures blended by absolute world normal → Color Ramp → Base Color | `scale`, `color_a`, `color_b`, `roughness` |
| `gradient_ramp` | Generated coordinates → Separate XYZ → Color Ramp → Base Color | `axis` (`X`/`Y`/`Z`), `color_a`, `color_b`, `roughness` |
| `emissive_mask` | Noise → threshold Color Ramp → mixed Base Color + Emission Strength | `scale`, `threshold`, `strength`, `color_a`, `color_b` |

## `optimize_mesh`, `create_collision_mesh`, `pack_uvs` — game-dev export prep

All three use Blender's data API only (no edit-mode / viewport operators), so they work with
Blender closed and no GUI context.

| Tool | Output |
|---|---|
| `optimize_mesh` | Decimates to `target_triangles` (or `ratio`), bakes existing modifiers, and optionally creates `<name>_LOD1..N` (`shadevane_lod`, `shadevane_lod_base`, `hide_render=true`). Set `keep_original=true` to create `<name>_OPT` instead of replacing the mesh. |
| `create_collision_mesh` | Creates `<name>_UCX` (`CONVEX_HULL`), `<name>_UBX` (`BOX`) or `<name>_COL` (`MESH_COPY`), aligned with the source transform and flagged with `shadevane_collision` / `shadevane_collision_source`. |
| `pack_uvs` | Groups connected faces by dominant normal axis, shelf-packs the UV islands with `island_margin`, and returns island count and atlas coverage. |

```json
{"name": "optimize_mesh", "arguments": {
  "object": "HeroProp", "target_triangles": 2000, "lod_count": 2, "lod_floor": 0.2
}}
{"name": "create_collision_mesh", "arguments": {"object": "HeroProp", "shape": "CONVEX_HULL"}}
{"name": "pack_uvs", "arguments": {"object": "HeroProp", "island_margin": 0.02}}
```

## Recommended combined workflow

```
get_scene_info → create_checkpoint → build in layers
  → scatter_objects / add_geo_nodes for repeated props
  → build_material / edit_material_nodes for surfaces
  → set_atmosphere for mood → validate_scene → render_multiview(include_image=true)
  → fix defects → re-render → final render_image → save_blend / export_scene
```
