# Blender add-ons and plugins

Blender's installed add-ons are part of the studio an agent may use. Shadevane's `run_python` gives full
access to `bpy.ops` and add-on Python APIs, so an agent is not limited to Shadevane's own tools.

## Discover first

Call `get_blender_capabilities` at the start of a session. It reports:
- `blender_version`, `background`, `render_engines`, `active_engine`, `cycles_devices`
- `enabled_addons` (module name, display name, version)
- `node_groups`, `capabilities` (geometry nodes, compositor, grease pencil, video output, `run_python`)
- `python_modules` available inside Blender (numpy, PIL, scipy, requests, ...)

If `capabilities.run_python` is false, ask the user to enable **Allow run_python tool** in
Edit → Preferences → Add-ons → Shadevane; you cannot use add-on APIs without it.

## Enabling a bundled add-on

Some add-ons ship with Blender but are disabled by default (e.g. `io_scene_gltf2` is usually on,
`node_wrangler`, `mesh_extra_tools`, `builtin_brush_*` vary by version). Enable only when needed and
tell the user what you changed:

```python
import bpy
name = "node_wrangler"
if name not in bpy.context.preferences.addons:
    bpy.ops.preferences.addon_enable(module=name)
result = {"enabled": name in bpy.context.preferences.addons}
```

To list *available* (not yet enabled) add-ons in Blender 4.x/5.x:

```python
import addon_utils
result = {"available": [m.__name__ for m in addon_utils.modules()]}
```

## Calling add-on operators

Once enabled, call its operators/API directly via `run_python`:

```python
import bpy
# Example: an add-on operator found via dir(bpy.ops.<category>)
op = getattr(bpy.ops, "some_category", None)
result = {"available": hasattr(op, "some_operator")}
```

Inspect `bpy.ops.<category>.<operator>.get_rna_type().properties` to learn arguments before calling.

## Headless caveats

- Blender is usually running with `--background` (no GUI). Operators that require a 3D Viewport,
  Image Editor, or active region may raise `RuntimeError: context is incorrect`.
- Try a data-level API first (e.g. `bmesh`, `ob.modifiers`, `ng.nodes`, `bpy.data.*`).
- For operators that need a view context, use `bpy.context.temp_override(...)` with a VIEW_3D area
  only when one exists; otherwise skip that operator rather than forcing it.
- Some UI-focused add-ons register panels but no usable headless operators — `get_blender_capabilities`
  tells you they are installed, not that their operators work in background mode. Test with a small
  call before building a whole pipeline on top of one.
- Simulation bakes and add-on batch operations can be long: `create_checkpoint`, raise `timeout`,
  pass `request_id`, and poll `get_request_status`.

## Hard rules

- **Never download or install a third-party add-on from the network without explicit user approval.**
  Installing arbitrary Python into Blender is a security decision for the user.
- **Never silently change global preferences** (enable/disable add-ons, switch render engine globally,
  change colour management) without stating it in the plan or brief. Restore temporary overrides.
- Respect the user's `allow_python` preference and `live-scene-safety.md`: checkpoint before destructive
  operations, never delete existing objects without asking, clean up temporary helpers.
- If an add-on is not installed, say so and propose a native Blender solution instead of pretending it
  exists.
