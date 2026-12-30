# Use the whole Blender studio

Shadevane is a **bridge to Blender**, not a miniature modelling API. The 38 high-level tools are
convenience entry points; `run_python` exposes the full `bpy`, `bmesh`, and `mathutils` API on Blender's
main thread. Do not restrict a build to `create_primitive` + `create_material`. Pick the right Blender
subsystem for the job.

Read alongside [`geometry-nodes-cookbook.md`](geometry-nodes-cookbook.md),
[`addons-and-plugins.md`](addons-and-plugins.md), [`fidelity-and-realism.md`](fidelity-and-realism.md),
and [`live-scene-safety.md`](live-scene-safety.md).

## Subsystem selection matrix

| Goal | Best Blender capability | Shadevane entry point |
|---|---|---|
| Rapid blockout / simple shapes | high-level primitives + transforms | `create_primitive`, `modify_object` |
| Repeated / scattered geometry, procedural facades, vegetation, cables, crowds | **Geometry Nodes** | `add_geo_nodes` presets, or custom node tree via `run_python` |
| Procedural surface variation, masks, wear, toon bands | **Shader Node graphs** | `edit_material_nodes(recipe=...)`, `apply_pbr_material`, or `run_python` |
| Final colour grade, glare, vignette, passes | **Compositor** | `run_python` (`scene.use_nodes` / `scene.compositing_node_group` on 5.x) |
| Organic sculpting, voxel remesh, retopo | **Sculpt / Voxel Remesh / QuadriFlow / Decimate** | `add_modifier`, `run_python` (`bpy.ops.object.voxel_remesh`, `bpy.ops.object.quadriflow_remesh`) |
| Clean non-destructive shaping | **Modifier stack** (Bevel, Subdivision, Array, Mirror, Curve, Boolean, Solidify, WeightedNormal, Displace) | `add_modifier` |
| Characters, rigged props, animation | **Armature, constraints, shape keys, drivers, NLA, Action slots** | `run_python`, `keyframe_object` |
| Hair, fur, grass, cloth, smoke, fluid, rigid body | **Particle/Hair systems, physics modifiers, simulation + bake** | `run_python` + `request_id` / raised `timeout` |
| 2D overlays, sketched linework | **Grease Pencil** | `run_python` |
| Animation assembly, titles, MP4 delivery | **Video Sequence Editor + FFmpeg** | `run_python`, `render_image`/`encode` helpers |
| Specialized tasks (retopo, UV packing, hard-surface kits, rigging) | **Installed Blender add-ons** | `get_blender_capabilities`, then their `bpy.ops` / Python API via `run_python` |

## Operating principles

1. **Start with `get_blender_capabilities`.** Learn the Blender version, installed add-ons, render engines,
   Cycles devices, and whether `run_python` is enabled before choosing an approach.
2. **High-level tools for simple steps, full studio for real work.** Use `create_primitive` for a box;
   use Geometry Nodes for a facade with 400 instanced windows; use an Armature for a walking character;
   use a Compositor graph for final grade. Never fake a complex subsystem with hundreds of primitives.
3. **Keep it non-destructive where possible.** Modifiers and Geometry Nodes preserve editability. Only
   apply/bake when needed (export, performance, or a downstream modifier requires it).
4. **Checkpoint before major subsystem changes.** `create_checkpoint(name=...)` before sculpt/remesh,
   simulation bakes, bulk Geometry Nodes evaluation, or enabling add-ons.
5. **Long operations use `request_id` + `timeout`.** Bakes, high-sample renders, and large node evaluations
   can exceed the default 120 s. Poll `get_request_status(request_id)` if a call times out.
6. **Headless-first.** Blender GUI is usually closed: `engine="CYCLES"` CPU; never EEVEE or
   `get_viewport_screenshot`. Some add-ons and `bpy.ops` assume a 3D Viewport context — see
   [`addons-and-plugins.md`](addons-and-plugins.md) for temp_override patterns and fallbacks.
7. **Clean up after yourself.** Remove temporary cameras, helper empties, debug meshes, and background
   reference images before delivering. `get_scene_info(detail="full")` confirms the final scene state.

## Example: choosing the right tool for a crowded night market

- Street shell, stalls, awnings → `create_primitive` + `add_modifier` + PBR materials
- Lantern strings, cables, wet cobblestone variation → **Geometry Nodes** (curve-to-mesh, instancing,
  attribute-driven material variation)
- 30–40 pedestrians → **Geometry Nodes** instancing on point distributions with random orientation/scale,
  or scoped `run_python` + `bmesh` for unique silhouettes; **Armature** + keyframes for walk cycles
- Steam plumes, neon flicker → **Particle/Volume** + procedural shader animation + drivers
- Final look → HDRI/dusk lighting + **Compositor** glare/grade + **VSE** for MP4 encoding

## When a `bpy.ops` call needs context

Many studio operators (`bpy.ops.object.voxel_remesh`, `bpy.ops.uv.smart_project`, add-on operators)
require a specific area/region. In background mode there is no window, so use a `temp_override` with a
temporary VIEW_3D area only when available, otherwise prefer the data/operator-free API:

```python
import bpy
ob = bpy.context.active_object
# Data-level equivalent of many operators: works reliably in background mode
mod = ob.modifiers.new("VoxelRemesh", "REMESH")
mod.mode = 'VOXEL'
mod.voxel_size = 0.02
bpy.ops.object.modifier_apply(modifier=mod.name)  # or leave non-destructive
result = {"object": ob.name, "verts": len(ob.data.vertices)}
```

If an operator genuinely requires a GUI context, report that limitation and use the data-level equivalent
instead of silently failing or half-applying a workflow.
