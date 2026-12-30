---
name: shadevane-skill-characters
description: Build humanoid characters in Blender via Shadevane with anatomically grounded proportions, clothing, hair, rigging and photoreal or stylised lookdev.
---

# Skill: Characters

**Use when:** creating a human, humanoid, hero character, crowd figure, portrait bust, or rigged character in Blender.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism` before planning. If the request says *highly detailed,
realistic, photoreal, lifelike, anatomically accurate, film-grade*, lock `fidelity=photoreal` and record
it in `.shadevane/brief.md`. **Never** downgrade to a stylized/toy/low-poly result, and never approximate
a photoreal human with stacked primitives. If fidelity is unspecified, ask the user.

For `photoreal` humans, prefer starting from an open/licensed base mesh or CC0 scan (MakeHuman, MB-Lab,
Blender demo assets, Sketchfab CC0, or a local file the user supplies) and then sculpt, clothe, detail,
shade and light it. If no base is available, state the limitation plainly and agree scope before building.

## 1. References before geometry

Collect at least 3 real references for `photoreal` and cite them in the brief:
- Proportion/skeleton: `assets/reference-sheets/human-proportions.svg`, `assets/reference-sheets/human-head-hands.svg`, Wikimedia Commons anatomy plates
- Surface/material: skin pore/SSS references, hair, fabric weave, leather — Poly Haven / ambientCG PBR maps
- Pose/lighting: photographic portraits or turnaround videos

Record *what specific feature* each reference supplies (e.g. "eye socket depth", "elbow fold pattern").

## 2. Full-studio freedom

Do not limit yourself to `create_primitive`. Use the right Blender subsystem:
- **Sculpt / Voxel Remesh / QuadriFlow / Multires** for organic anatomy via `run_python` + `add_modifier`
- **Armature, bones, constraints, IK, shape keys, drivers, NLA** for rigs and facial expressions
- **Geometry Nodes** for hair cards, braids, cloth accessories, buttons, crowd variation (`add_geo_nodes`, `geometry-nodes-cookbook`)
- **Shader Nodes** for skin SSS, eye cornea/iris, hair anisotropy, fabric weave (`edit_material_nodes(recipe="pbr_surface")`, `apply_pbr_material`, or custom graphs)
- **Installed add-ons** discovered via `get_blender_capabilities` (see `addons-and-plugins`)
- Headless Cycles CPU only — never EEVEE or `get_viewport_screenshot` when the GUI is closed

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → present plan & **wait for approval**.
2. `create_checkpoint(name="before_character")`.
3. **Blocking & proportions:** adult 7.5–8 heads tall; eye line at 50% of head; shoulder ≈ 2 head widths;
   elbow at waist; wrist at crotch; fingertips mid-thigh; knee at half leg. Asymmetric weight shift, never
   a symmetric T-pose for a final asset.
4. **Form & anatomy:** cranium/jaw/zygomatic/brow/nasal bridge, eye sockets, ear helix; clavicles,
   sternum, ribcage, scapula, pelvis, muscle/tendon definition; palm + 5 distinct fingers with 3 phalanges,
   knuckles and nails. Clothing as separate meshes with real thickness, seams, stitching, folds at tension
   points, buttons/zippers/buckles.
5. **Hair & eyes:** separate eyeball with cornea, iris, pupil, wetness and tear duct; eyelids with
   thickness; hair as strands/cards or sculpted locks with anisotropy, never a solid smooth cap.
6. **Materials:** skin SSS + pore-scale normal + roughness variation (T-zone vs dry); fabric weave +
   roughness variation; metallic 0 for dielectrics / 1 for hardware; local CC0 maps via
   `apply_pbr_material` (`sRGB` albedo, `Non-Color` data maps).
7. **Inspection loop:** `render_multiview(layout="sheet", include_image=true)` then **close-ups of face,
   eyes, hands and garment seams**. Write concrete defects, fix, re-render, prove with `compare_renders`.
8. **Delivery:** rig/pose if requested, hero `render_image`, `save_blend` to an absolute path, report paths
   and the defects you fixed.

## 4. Style parameter

Apply `shadevane://references/style-presets` (`photoreal`, `soft-toy`, `cel-toon`, `clay-maquette`,
`lowpoly-stylized`, `painterly`, ...). Style changes proportions/surface treatment by agreement — it
never excuses skipped `photoreal` checks when `fidelity=photoreal`.

## 5. Review gate (PASS criteria)

- Proportions and landmarks match the cited references; silhouette reads as a real person/creature.
- No primitive-stacked mannequin, mitten hands, painted-on eyes, solid hair cap, or uniform roughness.
- Close-up renders inspected; every listed defect fixed and verified.
- Headless Cycles CPU, checkpoints used, no temporary helpers left, existing objects untouched without asking.

See `shadevane://references/multi-agent-workflow` for the `production` subagent pipeline and `agent_review_qa`.
