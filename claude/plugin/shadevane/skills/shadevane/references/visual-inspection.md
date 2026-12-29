# Visual inspection loop

The single biggest quality gain in agent-driven Blender work is **looking at the result from more
than one angle before calling it done**. Shadevane returns renders as inline MCP image blocks, so
the agent can actually see what it built and fix problems instead of guessing.

## Which tool to use

| Tool | Best for | Returns |
|---|---|---|
| `get_viewport_screenshot` | What the user currently sees in the 3D Viewport (GUI only) | One image block |
| `render_image(include_image=true)` | Hero shot from the active camera, final look-dev | One image block |
| `render_multiview(include_image=true)` | Multi-angle inspection in a single call, auto-frames the scene | One image block **per view** |
| `render_multiview(layout="sheet", include_image=true)` | Same views composited into one labelled contact sheet — cheaper on context | **One** image block for the whole sheet |
| `compare_renders(before, after, include_image=true)` | Judge a fix: labelled side-by-side before/after image | One image block |

`render_multiview` creates a temporary camera, aims at the bounding-box centre of visible meshes
(or an explicit `target`), renders each angle, then restores the original camera and render
settings and deletes the temp camera. It is read-only with respect to your scene configuration.

### Recommended call

```json
{
  "name": "render_multiview",
  "arguments": {
    "views": ["three_quarter", "front", "top"],
    "resolution_x": 640,
    "resolution_y": 400,
    "samples": 16,
    "engine": "CYCLES",
    "include_image": true,
    "filepath": "C:/path/to/preview"
  }
}
```

Angles: `three_quarter`, `front`, `back`, `right`, `left`, `top`, `bottom`.

For routine inspection passes prefer the contact sheet — it costs one image block instead of
several, and the labels make it obvious which angle is which:

```json
{
  "name": "render_multiview",
  "arguments": {
    "views": ["three_quarter", "front", "right", "top"],
    "layout": "sheet",
    "columns": 2,
    "resolution_x": 640,
    "resolution_y": 400,
    "samples": 16,
    "include_image": true,
    "filepath": "C:/path/to/preview"
  }
}
```

After fixing defects, prove the change with `compare_renders(before="...", after="...",
labels=["blocking", "fixed"], include_image=true)` and inspect the side-by-side.

Use `"views": ["three_quarter", "front", "right", "top"]` style coverage for assets; for interiors
use `front` + `back` + `top` + a camera inside the room via `render_image`. Pass `target` and
`distance` when you want to inspect one specific object or detail.

## The loop

```
plan → checkpoint → build → cheap multiview preview → LOOK → list defects → fix → re-preview → final render → deliver
```

1. **Cheap first**: 640×400, 16–32 samples, Cycles. Takes seconds and is enough to spot
   geometry and layout errors.
2. **Actually look at every image block**: check framing, proportions, floating/sunken objects,
   intersections, normals, scale, lighting direction, and whether the result matches the prompt.
3. **Write down concrete defects** before editing (e.g. "chair legs float 0.12 m above the floor",
   "top view shows a gap between the wall and ceiling", "key light blows out the left side").
4. **Fix only those defects** with `modify_object`, `create_material`, `add_modifier`, or a small
   scoped `run_python`, then re-render the same angles to compare.
5. **Final hero render** from the real scene camera with higher resolution/samples, then look at
   that image too before delivering.

## What to look for, by category

### Geometry & composition

- Floating or buried objects — compare Z positions against the ground plane and each other.
- Unwanted intersections — especially furniture vs walls, props vs floors, overlapping meshes.
- Silhouette from `three_quarter` and `front`: is the subject recognisable?
- Symmetry / alignment from `top` — rows, grids, doorways, and walls should line up.
- Scale relative to known references (door ~2.1 m, chair seat ~0.45 m, table ~0.75 m).
- Back faces / inverted normals / missing caps — show up as black or see-through patches.

### Materials & lighting

- Overexposed highlights or crushed shadows; lower AREA energy or raise world strength.
- Materials that look flat or plastic — a single roughness scalar is the usual cause. Add a
  roughness map (`apply_pbr_material`) or `edit_material_nodes(recipe="pbr_surface")` so
  roughness varies per pixel; layer a normal map for micro-relief and AO/cavity for crevices.
  See [`pbr-materials.md`](pbr-materials.md).
- Colour cast from world or lights; keep key/fill/rim temperatures intentional.
- Transparent/glass materials in Cycles need enough samples or they look noisy/black.

### Framing

- Subject fills ~60–80% of the frame, with breathing room on all sides.
- Horizon / camera height: eye level ~1.5–1.7 m for interiors, slightly above for product shots.
- `get_scene_info` confirms the active camera; `render_multiview` does **not** change it.

## Common failure patterns

| What you see in the image | Likely cause | Fix |
|---|---|---|
| Everything tiny or off-frame | Auto-framed bounds include a huge ground plane or hidden helper | Pass an explicit `target` and `distance`, or hide the ground from bounds |
| Blank/dark render | No lights, or EEVEE in background mode without a GL context | Add lights; use `engine: "CYCLES"` headless |
| Objects overlap from one angle only | Wrong depth/offset in one axis | Check `top` and `front` renders, then adjust location |
| Same render every iteration | Forgot `include_image: true` or cached filepath | Use a new `filepath` per iteration and inspect the returned image block |
| Render times out | Resolution/samples too high for CPU Cycles | Preview at 640×400 / 16 samples; raise `timeout` for finals |
| Surfaces look flat / CG | Uniform roughness, no normal or AO detail | `apply_pbr_material` (roughness + normal + AO) or `edit_material_nodes(recipe="pbr_surface")` |
| Normal map has no effect | Image in `sRGB` instead of `Non-Color`, or missing UVs | `apply_pbr_material` sets `Non-Color`; call `pack_uvs` if no UV map |
| Displacement does nothing | Mesh not subdivided or `true_displacement=false` | Add SUBSURF, pass `true_displacement=true` (Cycles `BOTH`) |
| Metal looks muddy grey | `metallic` between 0 and 1 | Use 0 for dielectrics / 1 for bare metal; mask rust vs bare metal |

## Never do

- Never tell the user a scene "looks great" without having seen at least one rendered image.
- Never iterate blind: if the preview is wrong, inspect it before changing parameters.
- Never leave temporary inspection cameras or debug meshes in the final scene — `render_multiview`
  cleans up its own camera, but `run_python` helpers must clean up after themselves.
