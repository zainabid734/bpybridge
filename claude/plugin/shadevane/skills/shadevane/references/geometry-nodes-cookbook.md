# Geometry Nodes cookbook

Geometry Nodes is the right tool for repeated, procedural, and attribute-driven geometry. Use
`add_geo_nodes` for the built-in presets, and `run_python` to build custom node trees when the preset
is not enough. Read [`full-blender-studio.md`](full-blender-studio.md) first.

## Built-in presets (`add_geo_nodes`)

| Preset | Use for |
|---|---|
| `scatter_points` | Distribute points on a surface (density, seed, Poisson distance) |
| `instance_on_points` | Instance a source object on generated points (rotation/scale variation) |
| `curve_to_mesh` | Turn curves into pipes, cables, ropes, lantern strings |
| `grid_array` | Regular arrays of panels, windows, tiles, bricks |
| `displace_noise` | Procedural surface variation |
| `proximity_scatter` | Density falloff around a target object |

Pass `preset`, `source` (object name where needed), `density`, `distance`, `count`, `size`, `seed`,
`spacing`, `count_x`, `count_y`, `length`, `realize`, and `name`. Check `get_scene_info(detail="full")`
to see the resulting `NODES` modifier and its `node_group` name.

## Reusable graph patterns

1. **Surface scatter with masks** — `Group Input (Geometry)` → `Distribute Points on Faces`
   (Poisson Disk, `Distance Min` for no overlap) → `Instance on Points` (instance a collection with
   `Pick Instance` = True) → `Realize Instances` only if downstream materials or exports require it.
   Drive `Density` with a `Noise Texture` × `Map Range` or a `Geometry Proximity` to avoid uniform grids.
2. **Facade / window array** — `Grid` → `Instance on Points` with a window module + random
   `Rotation`/`Scale` via `Random Value` seeded by `Index`; delete points with `Delete Geometry` using
   a mask attribute for doors, corners, or damage.
3. **Cables, pipes, lantern strings** — `Curve Line` or `Quadratic Bezier` → `Resample Curve` →
   `Set Position` with `Noise Texture` for sag → `Curve to Mesh` with a `Curve Circle` profile →
   `Set Material`. Add `Instance on Points` along the curve for bulbs/lamps.
4. **Procedural crowd / vegetation** — `Distribute Points on Faces` → `Align Rotation to Vector`
   (surface normal) → `Random Value` for Z rotation and scale → `Instance on Points` from a collection
   of 3–8 variants. Keep `Realize Instances` **off** for memory-efficient crowds.
5. **Attribute-driven materials** — `Store Named Attribute` (e.g. `wear`, `tint`, `variant`) on points
   or faces → read with `Attribute` node in the Shader Editor → drive roughness/colour variation.
6. **Boolean / remesh / debris** — `Mesh Boolean` for cutouts, `Merge by Distance` after joining,
   `Subdivide Mesh` + `Set Position` noise for rocks and rubble.

## Building a custom node tree with `run_python`

**Critical:** node creation and link methods live on the node **tree** (`ng.nodes`, `ng.links`), while
`interface.new_socket` lives on `ng.interface`. Always pass the node tree itself (`ng`) to helper
functions — passing `ng.nodes` instead of `ng` is a common bug.

```python
import bpy

obj = bpy.context.active_object
ng = bpy.data.node_groups.new("SV_ProceduralScatter", "GeometryNodeTree")
ng.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
ng.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

nodes, links = ng.nodes, ng.links
inp = nodes.new("NodeGroupInput")
out = nodes.new("NodeGroupOutput")
dist = nodes.new("GeometryNodeDistributePointsOnFaces")
dist.distribute_method = 'POISSON'
dist.inputs["Distance Min"].default_value = 0.35
dist.inputs["Density Max"].default_value = 20.0

ico = nodes.new("GeometryNodeMeshIcoSphere")
ico.inputs["Radius"].default_value = 0.15
ico.inputs["Subdivisions"].default_value = 2

inst = nodes.new("GeometryNodeInstanceOnPoints")
rnd = nodes.new("FunctionNodeRandomValue")
rnd.data_type = 'FLOAT'
rnd.inputs["Min"].default_value = 0.6
rnd.inputs["Max"].default_value = 1.4

links.new(inp.outputs["Geometry"], dist.inputs["Mesh"])
links.new(dist.outputs["Points"], inst.inputs["Points"])
links.new(ico.outputs["Mesh"], inst.inputs["Instance"])
links.new(rnd.outputs["Value"], inst.inputs["Scale"])
links.new(inst.outputs["Instances"], out.inputs["Geometry"])

mod = obj.modifiers.new("SV_ProceduralScatter", 'NODES')
mod.node_group = ng
result = {"node_group": ng.name, "modifier": mod.name, "nodes": len(nodes)}
```

## Blender version notes

- Blender 4.0+ uses `ng.interface.new_socket(...)`; older `ng.inputs.new(...)` is deprecated.
- Socket names vary slightly across 3.6 / 4.x / 5.x. Inspect `[s.name for s in node.inputs]` before
  setting values rather than guessing.
- In Blender 5.x, some `GeometryNode*` node `bl_idname`s were renamed; check
  `hasattr(bpy.types, "GeometryNode...")` before creating and fall back to an equivalent node.
- `Set Shade Smooth` / `Set Material` nodes work on realized geometry; instanced geometry inherits the
  source object's materials unless overridden.

## Performance and safety

- Prefer **instances** over `Realize Instances` for large counts; realize only when exporting or when a
  downstream operation needs actual vertices.
- Use seeded `Random Value` nodes for deterministic results across runs.
- Huge evaluations can stall the main thread: `create_checkpoint` first, start with low density/count,
  raise `timeout`, and pass `request_id` for idempotent retries.
- Verify with `render_multiview` and `get_scene_info(detail="full")` that the modifier is present and
  the evaluated geometry actually matches the intent — a node tree with an unconnected socket silently
  produces nothing.
