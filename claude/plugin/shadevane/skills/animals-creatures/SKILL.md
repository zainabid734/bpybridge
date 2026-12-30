---
name: shadevane-skill-animals-creatures
description: Build anatomically grounded animals, quadrupeds, birds and fantasy creatures in Blender via Shadevane, with species-specific proportions, coat/feather detail and rigging.
---

# Skill: Animals & Creatures

**Use when:** creating a real animal (quadruped, bird, fish, insect), a fantasy creature, a stylised mascot, or a rigged creature asset in Blender.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, lifelike,
anatomically accurate, wildlife/natural-history* requests, lock `fidelity=photoreal` in
`.shadevane/brief.md`. Never substitute a toy-like "3D animal" or primitive stack. If fidelity is
unspecified, ask the user. For `photoreal`, start from a licensed base mesh/scan or sculpt from a
species-specific skeleton — do not bluff anatomy.

## 1. References before geometry

Collect at least 3 real references for `photoreal` and cite them in the brief:
- Skeleton/proportions: `assets/reference-sheets/quadruped-anatomy.svg`, Wikimedia Commons species
  skeletons and anatomical plates (e.g. `Category:Animal_anatomy`)
- Surface: real species photographs for coat/feather/scale pattern, eye shape, hoof/paw/beak detail
- Motion: turnaround or locomotion video references for joint direction and weight transfer

Record the species and each reference's specific contribution.

## 2. Full-studio freedom

- **Sculpt / Voxel Remesh / QuadriFlow / Subdivision** for organic body mass via `run_python`
- **Geometry Nodes** for fur cards, feathers, scales, quills, instanced detail (`geometry-nodes-cookbook`)
- **Particle / Hair systems**, cloth and fluid sims where physically appropriate (checkpoint + `request_id`)
- **Armature + IK constraints + shape keys** for quadruped/bird rigs and locomotion
- **Shader Nodes** for fur sheen, subsurface ears/nose, wet eyes, feather iridescence, scale roughness
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → plan & **wait for approval**.
2. `create_checkpoint(name="before_creature")`.
3. **Joint direction first:** plantigrade (human, bear) vs digitigrade (dog, cat, horse); check hock,
   carpus, scapula and pelvis angles against the skeleton reference. Build a simple armature/blockout
   before surface detail so proportions are testable.
4. **Form:** ribcage depth, spine curve, neck-to-head attachment, scapula/pelvis silhouette, tail base,
   species-specific skull, jaw, beak/snout, ear shape, eye placement and orbit.
5. **Surface detail:** layered coat/feathers/scales with directional flow; paws with toes and pads,
   hooves with coronary band, claws, or webs; separate cornea/iris/pupil and wet tear line.
6. **Materials:** PBR coat with roughness variation and sheen/anisotropy, SSS on thin ears/nose,
   `apply_pbr_material` for local CC0 maps, `edit_material_nodes(recipe="pbr_surface")` for procedural variation.
7. **Inspection loop:** `render_multiview(layout="sheet", include_image=true)` (front/side/three-quarter/top)
   + close-ups of head, eyes, paws/hooves and coat transition. List defects, fix, re-render, prove with
   `compare_renders`.
8. **Delivery:** pose or animation if requested, hero `render_image`, `save_blend` absolute path, report.

## 4. Style parameter

See `shadevane://references/style-presets`: `photoreal`, `soft-toy`, `stylized` (game art), `clay-maquette`,
`cel-toon`, `lowpoly-stylized`. Species anatomy still follows the chosen reference even when stylized.

## 5. Review gate (PASS criteria)

- Species-specific skeletal proportions and joint direction match cited references.
- No symmetric blob body, mitten paws, painted eyes, or uniform plastic roughness.
- Close-ups inspected and defects fixed; headless Cycles CPU; checkpoints used; no temp helpers left.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
