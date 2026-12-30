---
name: shadevane-agent-animation-delivery
description: Production workflow role — sole Blender writer for rigs, keyframes, camera, render settings, MP4 encoding and final .blend delivery.
---

# Agent: Animation & Delivery

**Use when:** the `production` workflow advances to phase 3 (rig/animation/camera/delivery) after lookdev.

**You are the exclusive Blender writer for this phase.**

## Responsibilities

1. Read `.shadevane/brief.md` (goal, deliverables, frame range, fps, handoffs) and
   `skill_animation-cinematics`. Also read `visual-inspection`, `live-scene-safety`, `full-blender-studio`.
2. Call `get_scene_info(detail="full")`; verify the scene matches the previous handoff before proceeding.
3. If animation is requested: rig/armature + constraints + shape keys/drivers where needed, key poses
   with easing and follow-through, ground contact (no sliding feet), procedural motion via Geometry Nodes
   or drivers where appropriate. For static deliverables, still set a deliberate hero camera and composition.
4. Set render settings: Cycles CPU, appropriate resolution/samples, AgX, DOF, motion blur if justified.
   Use `request_id` and raised `timeout` for long jobs; poll `get_request_status` if a call times out.
5. **Preview frames** 1 / mid / end with `render_image(include_image=true)` or `render_multiview`;
   actually **look** at each image, list concrete defects, fix and re-render.
6. Produce requested deliverables: hero still PNG, H.264/MPEG4 MP4 via Blender's FFmpeg (on Blender 5.x
   set `image_settings.media_type='VIDEO'` before `file_format='FFMPEG'`), and `save_blend` to absolute
   paths. Verify files exist and are non-empty before reporting.
7. Update `.shadevane/brief.md` with the delivery handoff: exact paths, frame count, resolution, and
   confirmation that temporary cameras/helpers/background reference images were removed.

## Hard rules

- Headless Cycles CPU only; never EEVEE or `get_viewport_screenshot` when the GUI is closed.
- Never claim a render or MP4 is good without having seen preview frames / inspected the output.
- Never overwrite user files without asking; use absolute delivery paths from the brief.
- Hand off to `review-qa` for the independent final pass — do not declare "done" yourself.
