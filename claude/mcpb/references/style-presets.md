# Style presets

Style is a **parameter**, not a separate skill. Pick one preset (or a named blend) and record it in
`.shadevane/brief.md`. Each category skill inherits these defaults and overrides only what its subject
requires. Read [`fidelity-and-realism.md`](fidelity-and-realism.md) first: `photoreal` is a fidelity
tier with hard requirements, while the presets below describe the visual language on top of it.

## Quick comparison

| Preset | Proportions | Edges | Surface | Lighting | Typical use |
|---|---|---|---|---|---|
| `photoreal` | real-world anatomy | real radius bevels | layered PBR maps, micro-detail | HDRI / physically motivated | film, product, realistic character |
| `lowpoly-stylized` | simplified, readable | sharp/faceted or clean small bevel | flat or subtle procedural variation | soft directional + bounce | games, icons, dioramas |
| `soft-toy` | head ~1/4–1/5 body, soft limbs | generous rounded bevels | matte / velvet / soft plastic, roughness 0.55–0.85 | soft large area lights | collectibles, family-friendly |
| `cel-toon` | exaggerated readable silhouette | clean ink / outline | shader-to-RGB colour bands, no PBR micro-detail | flat key + rim | anime, comic, illustration |
| `clay-maquette` | real or slightly condensed | sculpted thumb-soft edges | matte clay, roughness 0.75–0.95, fingerprint bump | warm single soft key + cool fill | concept sculptures, stop-motion |
| `cyberpunk-neon` | real-world | crisp machined edges | wet/dirty PBR, emissive strips, metallic contrast | neon + cool dusk, volumetric haze | night markets, sci-fi streets |
| `isometric-diorama` | slightly condensed, readable from above | clean chamfers | hand-painted-feel PBR, colour-blocking | bright soft sun + AO | game dioramas, miniature towns |
| `painterly` | real-to-slightly-exaggerated | softened, brush-like | layered colour noise, broken roughness | golden hour / dramatic | concept art, illustrated scenes |

## Preset details

### `photoreal`
- **Geometry:** real anatomy, secondary and tertiary forms, manufacturing/assembly logic, no primitive shortcuts.
- **Material:** full PBR — albedo in `sRGB`, roughness/metallic/normal/AO/height in `Non-Color`; per-pixel
  roughness variation; SSS for skin/wax/foliage; anisotropy for hair/brushed metal; displacement where the
  silhouette depends on it. Metallic 0 or 1.
- **Lighting:** HDRI or physically sized sources, AgX, realistic exposure, subtle DOF, 35–85 mm lens.
- **Never:** uniform roughness, flat colours, toy proportions, faceted blockouts.

### `lowpoly-stylized`
- **Geometry:** deliberate facets, strong silhouette, 300–5k tris, flat shading or weighted normals.
- **Material:** 2–4 harmonious colour families, subtle procedural roughness variation, optional vertex colour.
- **Lighting:** clear key/fill, soft shadows, slightly saturated grade.
- **Note:** low-poly is a *choice*, never a fallback for a photoreal request.

### `soft-toy`
- **Geometry:** rounded bevels, plush/soft-body silhouettes, simplified fingers/features.
- **Material:** matte fabric/velvet/vinyl, roughness 0.55–0.85, subtle weave or fingerprint bump.
- **Lighting:** large softboxes, low contrast, warm palette.

### `cel-toon`
- **Geometry:** exaggerated, readable silhouette; clean topology for crisp outlines.
- **Material:** custom shader with `ShaderToRGB` → `ColorRamp` (2–3 bands), solid ink outline via inverted
  hull (solidify with flipped normals) or Freestyle/Line Art. Avoid PBR micro-normal noise.
- **Lighting:** one strong key + rim, flat ambient, no soft realistic falloff.

### `clay-maquette`
- **Geometry:** sculpted organic forms, visible tool marks, softened edges.
- **Material:** single clay family with subtle tone variation, roughness 0.75–0.95, fingerprint/clay bump.
- **Lighting:** warm key from one side, cool fill, strong sculptural shadows.

### `cyberpunk-neon`
- **Geometry:** real-world structure with layered signage, cables, grates, wet surfaces.
- **Material:** wet PBR (roughness 0.08–0.35 on rain-slick surfaces), emissive tubes/screens, grime in
  crevices, metallic contrast.
- **Lighting:** cool blue-hour ambient + warm amber/neon accents, subtle volumetric haze, strong reflections.

### `isometric-diorama`
- **Geometry:** compact readable footprint, bevels on edges, slightly condensed height.
- **Material:** colour-blocked PBR with gentle weathering and strong AO.
- **Lighting:** orthographic or long-lens camera, bright soft sun, readable top-down shadows.

### `painterly`
- **Geometry:** real forms with slightly softened edges; detail concentrated where the eye lands.
- **Material:** layered noise-driven colour variation, broken roughness, subtle brush-stroke bump.
- **Lighting:** golden hour or dramatic directional, warm/cool separation, gentle bloom in compositor.

## Mixing rules

- You may combine a **fidelity tier** with a **style preset** when the user asks for both (e.g. "photoreal
  clay stop-motion" → `photoreal` construction + `clay-maquette` surface treatment).
- State the combination explicitly in the brief: `fidelity=photoreal`, `style=clay-maquette`.
- Never use a stylized preset to excuse skipping `photoreal` geometry/material checks.
- When in doubt, ask the user rather than inventing a hybrid.
