# Turntable / camera animation

**Use when:** you want a short animated showcase in the live Blender scene.

**Prompt to paste:**

```text
Use the shadevane tools to build a simple hero object (a beveled rounded cube on a dark
pedestal with a metallic material), light it with warm key light and a cool rim, then render a
smooth 360° turntable MP4 around it: 36 frames at 24 fps, 960x600, with a mid-orbit poster
still returned so I can check it. Save the .blend to an absolute path and export a .glb.
```

**Expected flow:** `get_scene_info` → build + light → `render_multiview(include_image=true)` to
check the blocking → `render_turntable(frames=36, fps=24, resolution_x=960, resolution_y=600,
include_image=true, filepath='C:/output/turntable.mp4')` → inspect the poster still → fix what you
see → re-render → `save_blend` + `export_scene`.

For a custom camera move instead of an orbit, keyframe an object with
`keyframe_object(name=…, frame=…, channel='location'|'rotation_euler'|'scale', value=…,
interpolation='LINEAR')`, set the range with `set_render_settings(frame_start/frame_end/fps)` and
preview frames with `render_image(frame=…)`.

**Reference:** [`../../references/tool-cookbook.md`](../../references/tool-cookbook.md) §5 (render,
turntable and animation)
