---
name: shadevane-skill-nature-foliage
description: Build trees, plants, rocks, terrain and natural ecosystems in Blender via Shadevane with botanical structure, Geometry Nodes scattering and realistic PBR surfaces.
---

# Skill: Nature & Foliage

**Use when:** creating a tree, bush, flower, grass field, rock formation, cliff, terrain, forest, garden, or natural landscape.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, photoreal,
botanically accurate*, lock `fidelity=photoreal` in `.shadevane/brief.md`. Photoreal nature means
real branching hierarchy, leaf/rock variation, terrain relief and layered PBR — not green spheres on
cylinders or a flat plane with uniform scatter.

## 1. References before geometry

Cite real references for `photoreal`: species photographs/botanical plates (Wikimedia Commons),
bark/rock/soil PBR maps (Poly Haven / ambientCG), and outdoor HDRIs for natural light. Confirm species,
season, terrain scale and biome with the user if not stated.

## 2. Full-studio freedom

- **Geometry Nodes** is the primary tool: branch growth, `Distribute Points on Faces` with slope/height
  masks, `Instance on Points` from a collection of leaf/rock/grass variants, seeded variation
  (`add_geo_nodes`, `geometry-nodes-cookbook`)
- **Curve to Mesh** for trunks, branches, roots, vines with tapering radius
- **Sculpt / Displace / Noise** for rocks, erosion, terrain strata, bark relief
- **Particle / Hair systems** for grass, moss, fur-like foliage; **physics** for wind where needed
- **Shader Nodes** for leaf translucency/SSS, colour variation per instance, wetness, bark roughness
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → plan (biome, species,
   footprint, scatter masks, collections, seed) & **wait for approval**.
2. `create_checkpoint(name="before_nature")`.
3. **Terrain:** real height variation, slope-aware material masks, ground contact; no flat green plane
   for a photoreal landscape. Scale anchors (human 1.7 m, tree heights, rock sizes).
4. **Botanical structure:** trunk → primary branches → secondary → twigs with tapering radii and
   natural angles; leaves with vein/curl/colour variation, grouped into 3–8 instanced variants.
5. **Rocks & ground cover:** strata, chipped edges, moss in crevices, clustered rather than uniform
   scattering; keep instances unrealized unless export requires it.
6. **Materials:** bark displacement + roughness variation, leaf SSS/translucency and per-instance hue
   variation, soil/rock PBR maps; `apply_pbr_material` for local CC0 maps or `pbr_surface` recipe.
7. **Inspection loop:** `render_multiview(layout="sheet", include_image=true)` + close-ups of leaf
   attachment, trunk base/ground contact, rock detail → concrete defects → fix → `compare_renders`.
8. `save_blend` to absolute path; report paths and defects fixed.

## 4. Style parameter

`shadevane://references/style-presets`: `photoreal`, `lowpoly-stylized`, `isometric-diorama`,
`painterly`, `clay-maquette`, `cel-toon`.

## 5. Review gate (PASS criteria)

- Branch hierarchy and clustering match cited species/materials; no green spheres or uniform grid scatter.
- Ground contact clean, terrain has relief, leaf/rock close-ups inspected and defects fixed.
- Headless Cycles CPU; no realized million-vertex instances unless needed; no temp helpers left.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
