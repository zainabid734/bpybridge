---
name: shadevane-skill-architecture
description: Build buildings, facades, interiors, modular architectural kits and structurally coherent sets in Blender via Shadevane.
---

# Skill: Architecture

**Use when:** creating a building, facade, house, tower, interior shell, modular kit, courtyard, or architectural set piece.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, photoreal,
architecturally accurate*, lock `fidelity=photoreal` in `.shadevane/brief.md`. Realistic architecture
needs wall thickness, reveals, structural rhythm, material layering and weathering — not thin flat boxes.

## 1. References before geometry

Cite real references for `photoreal`: architectural photographs/blueprints or Wikimedia Commons plates,
Poly Haven / ambientCG textures for masonry/plaster/concrete/wood, and an HDRI matching the time of day.
Confirm architectural style, period, and real-world dimensions with the user if not stated.

## 2. Full-studio freedom

- **Geometry Nodes** for repeated facade modules, windows, bricks, tiles, balustrades (`add_geo_nodes`, `geometry-nodes-cookbook`)
- **Array / Mirror / Bevel / Solidify / Boolean** modifiers for structural rhythm and openings
- **Sculpt / Displace** for aged plaster, stone erosion, uneven masonry
- **Shader Nodes** for weathering gradients, moss/dirt masks, mortar lines, glass roughness
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → plan (footprint, grid,
   Z=0, structural rhythm, collections, materials) & **wait for approval**.
2. `create_checkpoint(name="before_architecture")`.
3. **Scale anchors:** door 2.1 m, ceiling ≥ 2.4 m, stair riser 0.17–0.19 m, window sill 0.8–1.0 m.
   Real wall thickness (≥ 0.15 m exterior), window/door reveals, lintels, sills, skirting, cornice.
4. **Structure:** foundation → primary walls/columns/beams → floor slabs → roof → openings →
   trim and glazing → hardware → weathering/props. Compute every Z from dimensions; no floating trim.
5. **Materials:** layered PBR — plaster over masonry, paint over primer, stone/grain variation,
   roughness variation on every large surface, AO in junctions; glass with realistic reflections/roughness.
6. **Inspection loop:** `render_multiview` (three_quarter, front, top, interior camera) → list defects
   (gaps at wall/ceiling junctions, misaligned window grid, floating trim, flat surfaces) → fix →
   `compare_renders` → hero `render_image`.
7. `save_blend` to absolute path; report paths and defects fixed.

## 4. Style parameter

`shadevane://references/style-presets`: `photoreal`, `isometric-diorama`, `cyberpunk-neon`,
`clay-maquette`, `lowpoly-stylized`, `painterly`.

## 5. Review gate (PASS criteria)

- Structural logic and scale anchors match cited references; real thickness and reveals.
- No paper-thin walls, window grids misaligned, floating trim, or flat uniform materials.
- Multiview + hero inspected; headless Cycles CPU; checkpoints used; no temp helpers left.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
