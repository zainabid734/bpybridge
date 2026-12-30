---
name: shadevane-skill-animation-cinematics
description: Animate characters, props and cameras in Blender via Shadevane, including rigs, walk cycles, lighting setups, cinematic rendering and MP4 delivery.
---

# Skill: Animation & Cinematics

**Use when:** creating a walk cycle, turntable, camera move, product animation, animated crowd scene, or rendered MP4/video deliverable.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, cinematic,
film-grade*, lock `fidelity=photoreal` in `.shadevane/brief.md`: real motion weight, physically
motivated lighting, motion blur where appropriate, and high-quality sampling — not stiff linear keyframes
under flat studio light.

## 1. References before geometry

Cite motion and lighting references: real footage/turnaround videos for weight transfer and timing,
photographic lighting references, and an HDRI for reflections. Record duration, fps, frame range,
camera language and output format in `.shadevane/brief.md`.

## 2. Full-studio freedom

- **Armature, constraints, IK, drivers, shape keys, NLA, Action slots** for rigged animation
- **Keyframes / f-curves / Graph Editor via `run_python`** for easing, follow-through, overlap, secondary motion
- **Geometry Nodes** with scene-time driven attributes for procedural motion (crowd, foliage wind, flicker)
- **Particles / cloth / fluid / smoke** with baked caches (checkpoint + `request_id` + raised `timeout`)
- **Compositor** for glare, colour grade, vignette; **VSE + FFmpeg** for MP4 assembly
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only — never EEVEE or viewport capture

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → confirm frame range, fps,
   camera plan, output path & **wait for approval**.
2. `create_checkpoint(name="before_animation")`.
3. **Rig & block motion:** key poses first, then interpolation with easing; check arcs, weight shift,
   ground contact (feet never slide through the floor), follow-through on hair/cloth/props.
4. **Camera & lighting:** 24–85 mm lens, motivated camera height and movement (dolly/pan/orbit),
   `set_atmosphere` or HDRI, key/fill/rim with intentional colour temperature, AgX, subtle DOF.
5. **Preview frames:** render frames 1 / mid / end (and any action beats) with `render_image(include_image=true)`
   or `render_multiview`; actually **look** at them, list concrete defects (stiff pose, foot slide,
   blown highlights, wrong framing), fix and re-render.
6. **Final render & encode:** raise `timeout`, pass `request_id`, poll `get_request_status` for long jobs.
   Encode H.264/MPEG4 via Blender's built-in FFmpeg (on Blender 5.x set `image_settings.media_type='VIDEO'`
   before `file_format='FFMPEG'` — Shadevane's `_set_output_format` handles this). Verify the MP4 exists
   and has expected frame count.
7. **Delivery:** save hero still PNG and `.blend` to absolute paths; report all paths and defects fixed.

## 4. Style parameter

`shadevane://references/style-presets` affects motion as well as look: `photoreal` (natural timing,
subtle camera), `cel-toon` (snappier poses, held frames), `clay-maquette` (stop-motion cadence),
`cyberpunk-neon` (flicker, haze, reflections).

## 5. Review gate (PASS criteria)

- Motion matches cited references: arcs, weight, ground contact, follow-through, no stiff linear rigs.
- Preview frames at start/middle/end inspected; defects fixed and verified.
- MP4/still/.blend exist at reported paths; headless Cycles CPU; no temp helpers left.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
