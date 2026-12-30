# Fidelity and realism contract

The single most common failure in agent-driven Blender work is **silent fidelity downgrade**: the user asks
for "a highly detailed realistic character" and gets a smooth, stylized 3D figurine made of primitives.
This document is the binding contract that prevents that. Every category skill and every review agent
must enforce it.

Read alongside [`style-presets.md`](style-presets.md), [`pbr-materials.md`](pbr-materials.md),
[`real-world-references.md`](real-world-references.md) and [`visual-inspection.md`](visual-inspection.md).

## 1. Fidelity router — do this before planning

Classify the request explicitly and write the chosen tier into `.shadevane/brief.md` before touching Blender.

| Tier | Trigger words | Allowed geometry | Allowed materials | Review bar |
|---|---|---|---|---|
| `photoreal` | highly detailed, realistic, photoreal, lifelike, film-grade, anatomically accurate, real-world, production quality, scanned look, "not stylized" | real anatomy, secondary/tertiary forms, high subdivision, seam/fold/hardware detail, UV-unwrapped with adequate texel density | layered PBR maps, per-pixel roughness, micro-normal, AO/cavity, SSS for skin, anisotropy where relevant, true displacement for silhouette | Must survive close-up inspection and read as a photograph of a real object/person, not a 3D render |
| `stylized` | stylized, Pixar-like, soft-toy, illustrative, game art, hand-crafted, exaggerated | clean forms, controlled exaggeration, intentional bevels, simplified secondary detail | curated PBR with wider roughness ranges, painterly variation, clean edge highlights | Must read as intentional art direction, not as a failed photoreal attempt |
| `lowpoly` | low-poly, faceted, retro, game-ready, minimalist, geometric | flat-shaded planes, deliberate silhouette, minimal topology | flat or subtle procedural variation, no fine micro-detail | Crisp silhouette, intentional facets |
| `toon` | cel-shaded, anime, cartoon, comic, 2D look | simplified clean shapes | shader-to-RGB / colour ramp bands, ink outlines | Flat bands and clean outlines, no PBR realism |

**Rules:**
- If the request contains any `photoreal` trigger, lock `fidelity=photoreal`. Never downgrade to save time.
- If the request is ambiguous (e.g. "make a character" with no style), **ask the user** which tier they want
  instead of defaulting to stylized.
- If the user says "realistic" *and* names a style (e.g. "realistic claymation"), match both: real-world
  material behaviour and construction logic, stylized proportions/surface treatment. Record both in the brief.
- The reviewer checks the tier first. A `photoreal` result that reads as a toy is an automatic **FAIL**.

## 2. Anti-stylization guardrails (mandatory for `photoreal`)

Forbidden unless the user explicitly asked for them:

- Stacking 3–10 primitives (`create_primitive`) to approximate a human, animal, or complex object.
- Low-poly faceting, flat shading, or "blockout" silhouettes left as the final mesh.
- Chibi / toy / bobblehead proportions (oversized head, short limbs, stubby hands).
- Uniform roughness on any material, single-hex-colour materials, or plastic-looking dielectric surfaces.
- Painted-on eyes, solid hair caps, featureless mittens, or untextured flat fabric.
- Missing construction logic: no seams, no fasteners, no panel gaps, no thickness, no edge wear, no folds.
- Default studio lighting that makes everything look like a product render when the brief calls for a
  real environment (use an HDRI or physically motivated light sources).
- Declaring the model finished without close-up renders.

## 3. Per-category photoreal checklists

### Humanoid characters
- **Proportions:** adult ~7.5–8 heads tall; eye line at ~50% of head height; shoulder width ≈ 2 head widths;
  elbows near natural waist; wrists near crotch; fingertips near mid-thigh; knees at half the leg length.
  Children, elderly, and stylized-but-realistic builds shift these deliberately — cite the reference used.
- **Head:** cranium + jaw + zygomatic arches + brow ridge + nasal bridge + ear helix/antihelix + eye sockets;
  eyeballs as separate spheres with cornea, iris, pupil, wetness and tear duct; eyelids with thickness.
- **Hands:** palm, 5 distinct fingers with 3 phalanges each, knuckles, nails, thumb opposition; never a mitten.
- **Body:** clavicles, sternum, ribcage, scapula, pelvis, deltoid/bicep/tricep, quadriceps/calf, tendon definition
  appropriate to age/build; asymmetric weight shift rather than a symmetric T-pose.
- **Surface:** skin with subsurface scattering, pore-scale bump/normal, roughness variation (T-zone/oily vs dry),
  subtle colour variation (redness at ears/nose/knuckles); hair as strands/cards or sculpted locks with
  anisotropy, not a smooth helmet.
- **Clothing:** real thickness, seams, stitching, folds following tension/compression points, buttons/zippers/
  buckles, fabric weave normal map, hem and cuff detail; no clothing fused into the body mesh.

### Animals and creatures
- Species-specific skeletal proportions and joint direction (digitigrade vs plantigrade, tendon/hoof/paw).
- Scapula and pelvis silhouette, ribcage depth, neck-to-head attachment, tail base.
- Layered coat, feathers, or scales with directionality; eyes with cornea and species-appropriate iris.
- Reference a real species photograph/skeleton/turnaround before building, and cite it in the brief.

### Props and hard-surface objects
- Real dimensions and manufacturing logic: how is it assembled, what are the panel gaps, fasteners,
  hinge axes, bezels, labels, seams, and wear points?
- Edge bevels at physically plausible radii (sharp enough to catch a highlight, never razor-sharp CG edges).
- Material layering: paint over primer over bare metal, anodized vs brushed vs cast, rubber/gasket contrast,
  dirt and AO in crevices, polished wear on touch points.
- Metallic 0 for dielectrics / 1 for bare conductors; roughness variation across every large surface.

### Environments and architecture
- Human-scale anchors (door 2.1 m, chair seat 0.45 m, table 0.75 m, ceiling ≥ 2.4 m).
- Construction logic: wall thickness, trim, skirting, window reveals, mullions, structural rhythm,
  floor/ceiling junctions, exterior weathering gradients.
- Layered detail: shell → structure → architectural trim → furniture → props → micro-detail → atmosphere.
- No floating or sunken objects; every Z computed from actual dimensions; walkways clear.

### Vehicles
- Real wheelbase/track/ground clearance, panel gaps, glazing thickness and reflections, tyre tread +
  sidewall lettering, lights with lenses and housings, interior visible through glass.

### Nature and foliage
- Branch hierarchy tapering from trunk to twig, leaf vein/curl variation, bark displacement, rock strata
  and erosion, terrain height variation rather than a flat plane, clustered rather than uniform scattering.

## 4. Mesh, UV and texture budgets

| Asset | Minimum topology / density |
|---|---|
| Hero photoreal human | ~50k–150k+ tris with subdivision, clean edge flow around eyes/mouth/joints, UV-unwrapped |
| Hero photoreal animal | ~30k–100k+ tris, clean silhouette and joint deformation |
| Hero hard-surface prop | bevelled production mesh, ~10k–60k tris, weighted normals where appropriate |
| Background / crowd figure | lower density acceptable if never shown in close-up — state this in the brief |

- Use `pack_uvs` or explicit `bpy.ops.uv` via `run_python` so image-based maps have sane coverage.
- Aim for consistent texel density across adjacent parts; avoid stretched UVs on visible surfaces.
- For local CC0 maps, wire with `apply_pbr_material` (`sRGB` for albedo/emission, `Non-Color` for
  roughness/metallic/normal/AO/height). For procedural detail, use `edit_material_nodes(recipe="pbr_surface")`
  or build a full custom shader graph via `run_python`.

## 5. Lighting, camera and render realism

- Use an HDRI (e.g. Poly Haven via `set_atmosphere` or a locally supplied `.hdr`) or physically sized
  area/sun lights with believable colour temperatures; avoid a single flat key + flat fill.
- AgX colour management where available; realistic exposure, no blown highlights or crushed blacks.
- Realistic focal length (35–85 mm for portraits/product shots, 24–35 mm for environments), subtle DOF,
  and a camera height matching the intended viewpoint.
- Headless-first: `engine="CYCLES"` CPU only; never EEVEE or `get_viewport_screenshot` when Blender GUI is closed.
- Use `request_id` and raised `timeout` for high-sample renders; check `get_request_status` if a call times out.

## 6. Realism inspection gate (the reviewer's core duty)

1. `render_multiview` at 640×400 / 16–32 samples, `layout="sheet"`, `include_image=true`.
2. **Close-up renders** of the highest-risk areas: face/eyes/hands, seams/fasteners, material transitions,
   ground contact. Use `render_image` with a dedicated camera or `render_multiview(target=..., distance=...)`.
3. Compare against the cited references side by side — not against the agent's memory of "3D quality".
4. Write concrete defects before editing, e.g. "eyes are painted spheres, no cornea highlight",
   "coat has fabric weave but no folds at the elbow", "roughness is uniform → plastic look".
5. Fix only those defects, then prove the change with `compare_renders(before=..., after=...)`.
6. Only pass when the result reads as a real object/person/place in the requested medium.

## 7. Honest limits and base meshes

A film-grade photoreal human built **100% procedurally from primitives** in a single text prompt is not a
realistic promise. For `photoreal` characters and animals, prefer starting from an open/licensed base mesh
or CC0 scan (MakeHuman, MB-Lab, Blender demo assets, Sketchfab CC0, or a local file the user provides),
then sculpt, clothe, detail, shade, and light it. If no suitable base is available, say so plainly in the
plan and agree scope with the user rather than presenting a mannequin as "realistic".

## 8. Reference discipline

Before modeling `photoreal` work, collect **at least 3 concrete real-world references** (anatomy/proportion,
surface/material, and lighting/composition or turnaround). Record each source and *what specific feature*
was taken from it in `.shadevane/brief.md`. See [`real-world-references.md`](real-world-references.md).
