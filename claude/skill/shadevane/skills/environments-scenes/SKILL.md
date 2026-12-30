---
name: shadevane-skill-environments-scenes
description: Build complete interiors, exteriors, streets, crowds and animated environments in Blender via Shadevane, with spatial planning, layered construction, PBR lookdev and visual inspection.
---

# Skill: Environments & Scenes

**Use when:** building a room, building, street, landscape, night market, game environment, diorama, or crowded animated scene.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, photoreal,
film-grade, cinematic* environments, lock `fidelity=photoreal` in `.shadevane/brief.md`. Photoreal
means real construction logic, layered PBR surfaces, physically motivated lighting, and no flat-colour
primitive walls or uniform roughness. If unspecified, ask.

## 1. References before geometry

Cite at least 3 real references for `photoreal`:
- Layout/composition: reference photographs of the real place type, `assets/reference-sheets/human-proportions.svg` for human-scale anchors
- Materials: Poly Haven / ambientCG PBR textures and HDRIs for the dominant surfaces
- Lighting/atmosphere: reference photos or film stills for time of day, colour temperature, haze

## 2. Full-studio freedom

- **Geometry Nodes** for scattered props, cobblestones, vegetation, facade windows, cables, lantern strings, crowds (`add_geo_nodes`, `geometry-nodes-cookbook`)
- **Modifier stack** (Array, Mirror, Bevel, Boolean, Displace) for architectural rhythm and trim
- **Shader Node graphs** for weathering, wetness masks, grime, decals, procedural variation
- **Compositor** for glare, grade, vignette; **VSE** for animated delivery (`animation-cinematics` skill)
- **Physics / Particles** for smoke, steam, rain, cloth, foliage wind — checkpoint + `request_id`
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → read
   `shadevane://references/environment-composition`, `visual-inspection`, `pbr-materials`,
   `live-scene-safety`, `asset-libraries`, `fidelity-and-realism`. Show a **spatial plan** (footprint,
   Z=0, front direction, layers, collections, style/scale assumptions) and **wait for approval**.
2. `create_checkpoint(name="before_environment")`.
3. **Shell & human-scale anchors:** door 2.1 m, chair seat 0.45 m, table 0.75 m, ceiling ≥ 2.4 m,
   eye height 1.5–1.7 m. Compute every Z from actual dimensions; nothing floats or sinks.
4. **Layers:** shell → structure → architectural trim → furniture/stalls → props → vegetation/crowd →
   micro-detail → lighting/atmosphere. Group into named collections (`Env_Shell`, `Env_Props`, ...).
5. **PBR surfaces:** no flat colours. `apply_pbr_material` for local CC0 maps or
   `edit_material_nodes(recipe="pbr_surface")` for procedural roughness, normal/bump, cavity AO and
   displacement. Keep walkways clear; mask wear and dirt in crevices.
6. **Inspection loop:** `render_multiview(views=["three_quarter","front","top"], layout="sheet",
   include_image=true)` after the shell and again after props. Actually **look** at the images, list
   concrete defects, fix, re-render the same angles, prove with `compare_renders`.
7. **Lighting & hero:** HDRI or physically motivated sources, `create_camera` (24–45 mm), AgX,
   `render_image(include_image=true)` and inspect the hero too.
8. **Delivery:** `save_blend` to an absolute path; report all paths and the defects fixed.

## 4. Animated crowded scenes

Use Geometry Nodes or scoped `run_python` + `bmesh` for 30–40 varied pedestrians with named parents,
clear walkways, and deterministic seeds; animate walking/bob/sway, lantern sway, steam, flicker, slow
camera dolly via `keyframe_object` / `run_python`. Preview frames 1 / mid / end before encoding MP4 with
Blender's FFmpeg (on Blender 5.x set `media_type='VIDEO'` first). Use `request_id` for long renders.

## 5. Style parameter

`shadevane://references/style-presets`: `photoreal`, `cyberpunk-neon`, `isometric-diorama`,
`painterly`, `clay-maquette`, `lowpoly-stylized`, `cel-toon`.

## 6. Review gate (PASS criteria)

- Matches cited references and requested fidelity; no flat-colour CG look or stylized default.
- Multiview + hero inspected; concrete defects fixed and verified; scale anchors respected.
- Headless Cycles CPU; checkpoints used; no temp cameras/helpers; existing objects untouched without asking.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
