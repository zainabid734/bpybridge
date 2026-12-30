---
name: shadevane-skill-vehicles
description: Build cars, motorcycles, aircraft, boats and sci-fi vehicles in Blender via Shadevane with accurate proportions, panel gaps, glazing and mechanical detail.
---

# Skill: Vehicles

**Use when:** creating a car, truck, motorcycle, bicycle, aircraft, spacecraft, boat, train, or vehicle hero asset.

## 0. Fidelity router (mandatory)

Read `shadevane://references/fidelity-and-realism`. For *highly detailed, realistic, photoreal,
showroom-grade, mechanically accurate*, lock `fidelity=photoreal` in `.shadevane/brief.md`. Photoreal
vehicles require real proportions, panel gaps, glazing thickness, tyre tread, lighting assemblies and
layered automotive PBR — not a rounded box on four cylinders.

## 1. References before geometry

Cite real references for `photoreal`: vehicle orthographic/three-quarter photographs or technical
dimensions (Wikimedia Commons), tyre/paint/glass material references, and a studio or outdoor HDRI
(Oil Rig / studio HDRI from Poly Haven) for believable reflections. Confirm wheelbase, length, width,
height and era with the user if not stated.

## 2. Full-studio freedom

- **Subdivision Surface + Crease / Support loops** for smooth body panels with crisp character lines
- **Geometry Nodes** for tyre tread, grilles, rivets, vents, repeating fasteners (`geometry-nodes-cookbook`)
- **Boolean + Bevel + Weighted Normal** for panel gaps, intakes, wheel arches, cutouts
- **Armature / drivers** for steering, suspension, wheel rotation and door hinges
- **Shader Nodes** for metallic car paint (clearcoat), brushed alloy, rubber, tinted glass, emissive lamps
- **Installed add-ons** from `get_blender_capabilities`; headless Cycles CPU only

## 3. Build workflow

1. `ping` → `get_scene_info(detail="full")` → `get_blender_capabilities` → confirm dimensions,
   reference vehicle/type, and material scheme & **wait for approval**.
2. `create_checkpoint(name="before_vehicle")`.
3. **Underlying mechanics:** wheelbase, track, ground clearance, wheel radius; wheels sit exactly on
   Z = 0 (tyre compressed contact patch). Chassis, suspension, axles before the body shell.
4. **Body shell:** primary silhouette, panel gaps (2–5 mm), hood/door/trunk seams, window apertures
   with real glass thickness, mirrors, bumpers, grilles, exhaust, underbody.
5. **Detail:** tyre tread + sidewall lettering, brake discs/calipers, alloy spokes, headlight lens +
   reflector + housing, taillights, badges, wipers, interior visible through glass, cargo/cockpit.
6. **Materials:** clearcoated paint with metallic flake, roughness variation, realistic glass IOR and
   reflections, rubber roughness, emissive lamps; `apply_pbr_material` for local CC0 maps.
7. **Inspection loop:** `render_multiview` (front, side, three_quarter, top, rear) + close-ups of wheels,
   panel gaps and lights → concrete defects → fix → `compare_renders` → hero render with HDRI.
8. `save_blend` to absolute path; report paths and defects fixed.

## 4. Style parameter

`shadevane://references/style-presets`: `photoreal`, `cyberpunk-neon`, `lowpoly-stylized`,
`isometric-diorama`, `clay-maquette`, `painterly`.

## 5. Review gate (PASS criteria)

- Wheels touch Z = 0; wheelbase/track/clearance match references; panel gaps and glazing visible.
- No floating wheels, paper-thin glass, uniform plastic paint, or omitted mechanical understructure.
- Multiview + close-ups inspected; headless Cycles CPU; checkpoints used; no temp helpers left.

See `shadevane://references/multi-agent-workflow` for the `production` pipeline and `agent_review_qa`.
