# Turntable / camera animation

**Use when:** you want a short animated showcase in the live Blender scene.

**Prompt to paste:**

```text
Use the shadevane tools to build a simple hero object (a beveled rounded cube on a dark
pedestal with a metallic material), then animate a smooth 360° camera orbit around it over
120 frames at 24 fps using run_python with keyframe_insert and linear interpolation.
Set the frame range and camera, preview frame 1 and frame 60 with render_image,
and save the .blend to an absolute path. Do not start a full animation render yet.
```

**Expected flow:** `get_scene_info` → build + light → `set_render_settings(fps=24,
frame_start=1, frame_end=120)` → `run_python` with `keyframe_insert(data_path='location')` and
`keyframe_insert(data_path='rotation_euler')` on the camera (or rotate the subject) → preview
individual frames via `render_image(frame=…)` → `save_blend`.

**Reference:** [`../../references/tool-cookbook.md`](../../references/tool-cookbook.md) §7 (`run_python`)
