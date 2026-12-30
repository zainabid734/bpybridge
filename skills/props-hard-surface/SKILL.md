---
name: shadevane-skill-props-hard-surface
description: Build detailed props, weapons, gadgets, furniture and mechanical hard-surface assets in Blender via Shadevane with manufacturing logic and layered PBR materials.
---

# Skill: Props & Hard-Surface

**Use when:** creating a weapon, tool, gadget, electronic device, piece of furniture, machine, container, mechanical assembly, or hero prop.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, photoreal,
product-grade, mechanically accurate*, lock `fidelity=photoreal` in `.shadevane/brief.md`. Photoreal
hard-surface means real bevel radii, panel gaps, fasteners, assembly logic, and layered PBR wear —
not a beveled primitive with a flat colour.

## 1. References before geometry

Cite real references for `photoreal`: product photographs/technical drawings (Wikimedia Commons,
manufacturer pages), material references (Poly Haven / ambientCG metals, plastics, rubber, wood),
and an HDRI for realistic metal reflections. Record real-world dimensions.

## 2. Full-studio freedom

- **Modifier stack:** Bevel (real radii), Weighted Normal, Solidify, Array, Mirror, Boolean (panel cuts), Subdivision
- **Geometry Nodes** for repeated screws, vents, knurling, chain links, cables, surface detail (`geometry-nodes-cookbook`)
- **Sculpt / noise displacement** for cast metal, worn edges, leather grain, chipped paint
- **Shader Node graphs** for edge wear masks, layered paint/primer/metal, decals, labels, roughness variation
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → confirm dimensions,
   assembly logic (how is it built and opened?), material breakdown & **wait for approval**.
2. `create_checkpoint(name="before_prop")`.
3. **Silhouette & primary forms:** real dimensions and proportions, functional geometry first.
4. **Mechanical detail:** panel gaps, bezels, hinges with real axes, latches, screws/bolts, handles,
   vents, seams, gaskets, labels/decals, cabling; real thickness on every shell.
5. **Edges & wear:** physically plausible bevels so highlights catch; weighted normals on flat panels;
   touch-point polishing, crevice dirt, paint chips exposing primer/metal.
6. **Materials:** metallic 0 for dielectrics / 1 for bare conductors (mask transitions), per-pixel
   roughness variation, normal maps for micro-relief, `apply_pbr_material` for local CC0 maps or
   `edit_material_nodes(recipe="pbr_surface")` for procedural variation.
7. **Inspection loop:** `render_multiview(layout="sheet", include_image=true)` + close-ups of edges,
   seams, fasteners and material transitions → concrete defect list → fix → `compare_renders` → hero render.
8. `save_blend` to absolute path; report paths and defects fixed.

## 4. Style parameter

`shadevane://references/style-presets`: `photoreal`, `lowpoly-stylized`, `isometric-diorama`,
`cyberpunk-neon`, `clay-maquette`, `painterly`.

## 5. Review gate (PASS criteria)

- Real dimensions, assembly logic, panel gaps, fasteners and bevels visible in close-ups.
- Layered PBR with roughness variation and correct colour spaces; no uniform plastic look.
- Multiview + close-ups inspected; headless Cycles CPU; checkpoints used; no temp helpers left.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
