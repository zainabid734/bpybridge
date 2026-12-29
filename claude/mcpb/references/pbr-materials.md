# PBR materials reference

Why some Blender scenes look "flat" or "AI-generated": the agent assigns a single base
colour plus one roughness number. Real surfaces are defined by **maps that vary across the
surface** — roughness breakup, tangent-space normal micro-relief, ambient occlusion in
crevices, and (when silhouette matters) real displacement. This guide gives agents the
technical vocabulary and exact Shadevane calls to use them. Calibrated for **Cycles** in
metres with Z up.

## The vocabulary (and what each term actually controls)

| Term | Physical meaning | Typical values / rules |
|---|---|---|
| **Base colour / albedo** | Diffuse reflectance of the surface, *without* lighting, shadows or baked grime | sRGB hex; dielectric albedo roughly `#202020`–`#e0e0e0` (never pure black/white); metal albedo is its tint (gold `#e8b44c`, copper `#c87533`) |
| **Metallic** | 0 = dielectric (wood, stone, plastic, paint), 1 = conductor (bare metal) | Mostly **binary**: 0 or 1. `0.4` is not "a bit metallic", it is physically wrong. Painted metal = dielectric paint (0) with metal exposed only in worn mask (1) |
| **Roughness** | Microfacet scatter: 0 = mirror, 1 = fully diffuse | The **strongest realism lever**. A fixed scalar looks CG; use a roughness map or `pbr_surface` so roughness varies 0.15–0.35 across a surface |
| **Roughness map** | Per-pixel roughness in a grayscale image | `Non-Color` colour space; multiply/override with `roughness` where appropriate |
| **Normal map** | Tangent-space XYZ vector that perturbs the shading normal | `Non-Color` colour space → `Normal Map` node → `BSDF Normal`. Adds crisp micro-relief (grooves, pores, brick joints) **without moving geometry**; requires UVs |
| **Bump / height map** | Scalar height whose gradient perturbs the normal | Cheaper than a normal map, softer detail, no silhouette change. `Bump` node → `BSDF Normal` |
| **Displacement** | Actually moves vertices along the normal | `Material Output > Displacement` + Cycles `displacement_method='BOTH'` + subdivided geometry (or adaptive subdivision). Needed for real silhouette, rock/terrain relief, deep masonry; expensive, so use only where the outline is visible |
| **AO / cavity map** | Occlusion in creases, joints and contact zones | `Non-Color`; multiply subtly (strength 0.3–0.6) into base colour. Darkens corners so props stop looking pasted on |
| **ARM / ORM map** | Packed data texture: **R = AO, G = Roughness, B = Metallic** | ambientCG calls this `ARM`, Poly Haven often ships `arm`. One `Non-Color` image, split into three channels |
| **Specular / IOR** | Dielectric reflection strength and refractive index | `IOR` 1.45–1.5 for most dielectrics, 1.33 water, 1.52 glass; `Specular IOR Level` ~0.5 default |
| **Coat / sheen / transmission** | Clear lacquer, fabric fuzz, light passing through | Coat 0.2–0.5 glazed ceramic/car paint; sheen 0.3–0.6 cloth; transmission 1.0 glass/water |
| **UV scale / tiling** | Repeats a texture set across world space | `uv_scale` in `apply_pbr_material`; `pack_uvs` builds a non-overlapping atlas first if no UVs exist |

### Colour space rule (most common mistake)

- **Base colour / albedo → `sRGB`** (colour data).
- **Roughness, metallic, normal, AO, height, ARM/ORM → `Non-Color`** (math data).

`apply_pbr_material` sets this automatically. If you wire images manually in `run_python`,
set `img.colorspace_settings.name = "Non-Color"` for every data map or the shading will be
wrong even though the graph looks right.

## Real-world starting values

| Surface | Albedo (sRGB) | Metallic | Roughness | Extra detail |
|---|---|---|---|---|
| Fresh concrete | `#a8a6a0` | 0 | 0.75–0.9 | macro blotches + fine bump; AO at seams |
| Aged plaster | `#d6cbb8` | 0 | 0.7–0.9 | cracked plaster preset, subtle cavity AO |
| Weathered wood | `#6b4c32` | 0 | 0.55–0.8 | directional grain normal, rougher in cracks |
| Painted wood | `#4a6470` | 0 | 0.35–0.55 | chipped edges expose dielectric primer (still 0) |
| Red brick | `#8c4638` | 0 | 0.75–0.95 | normal map on mortar joints; displacement for close-ups |
| Bare rusted iron | `#5a4335` | 0.85–1.0 on bare metal, **0 on rust** | 0.35 bare / 0.85 rust | blend via rust mask; never one uniform metallic |
| Brushed gold | `#e8b44c` | 0.95–1.0 | 0.18–0.28 | anisotropic-looking micro normal along brush axis |
| Asphalt | `#33363a` | 0 | 0.7–0.9 | high-frequency bump; roughness drops when wet |
| Cotton / linen | `#3c4a6b` | 0 | 0.8–0.95 | sheen 0.3–0.5, woven micro normal |
| Glazed ceramic | `#f2ece1` | 0 | 0.2–0.35 | coat 0.3–0.5 |
| Glass | `#d8ecff` | 0 | 0.02–0.06 | transmission 1.0, IOR 1.45–1.52 |
| Water / puddle | `#1a2b33` | 0 | 0.02–0.08 | transmission + low normal strength; coat 1.0 |

## Choose the right relief technique

| Need | Use | Tool |
|---|---|---|
| Subtle grain, pores, stucco | Bump from scalar height | `build_material(bump=...)`, `edit_material_nodes(recipe="pbr_surface")` |
| Sharp grooves, brick joints, woven fabric | Tangent-space normal map | `apply_pbr_material(normal=...)` |
| Real silhouette, terrain, rock outcrops, close-up masonry | True displacement | `apply_pbr_material(displacement=..., true_displacement=true)` or `edit_material_nodes(recipe="pbr_surface", displacement=0.08)` |
| No texture files available | Procedural macro + micro noise driving albedo, roughness, bump, displacement | `edit_material_nodes(recipe="pbr_surface")` |

True displacement only shows on meshes with enough geometry: subdivide first (e.g.
`add_modifier(object, type="SUBSURF", properties={"levels": 3, "render_levels": 4})` or
adaptive subdivision in Cycles), otherwise vertices cannot move and the map looks like bump.
For distant props use bump/normal — displacement is wasted render time.

## Shadevane tool patterns

**Fast procedural PBR surface (no files):**
```json
{"material": "Mat_WeatheredStone", "recipe": "pbr_surface",
 "color_a": "#5f5b52", "color_b": "#9a9384", "scale": 6.0,
 "roughness": 0.72, "strength": 1.5, "displacement": 0.0,
 "assign_to": ["Wall_North", "Wall_South"]}
```
This wires macro albedo + cavity AO, a per-pixel roughness map (±0.2 around `roughness`),
micro bump driven by `strength`, and optionally a real `Displacement` output when
`displacement > 0`.

**Local CC0 texture set (Poly Haven / ambientCG, after you download it):**
```json
{"name": "Mat_Cobblestone",
 "base_color": "C:/textures/cobblestone_diff_2k.jpg",
 "roughness":  "C:/textures/cobblestone_rough_2k.jpg",
 "normal":     "C:/textures/cobblestone_nor_gl_2k.png",
 "ao":         "C:/textures/cobblestone_ao_2k.jpg",
 "displacement": "C:/textures/cobblestone_disp_2k.png",
 "uv_scale": 2.0, "normal_strength": 0.8, "ao_strength": 0.45,
 "displacement_scale": 0.03, "true_displacement": false,
 "assign_to": ["Ground"]}
```
Or with a packed ambientCG ARM map:
```json
{"name": "Mat_Concrete", "base_color": "C:/textures/concrete_color.jpg",
 "arm": "C:/textures/concrete_arm.jpg", "uv_scale": 1.5,
 "assign_to": ["Floor"]}
```
Relative paths resolve against the bridge output folder. The tool loads the images, sets
`Non-Color` on data maps, creates `Normal Map` / `Bump` / `Displacement` / `Separate Color`
nodes, and returns the map list, node count and displacement method.

**Principled BSDF scalar knobs only:** `create_material` (metallic, roughness, ior, coat,
sheen, transmission, specular, emission). Good for hero props and quick look-dev; layer a
texture set or `pbr_surface` on top for environment surfaces.

## Approval-first workflow with asset libraries

1. Read `references/asset-libraries.md` (MCP resource `shadevane://references/asset-libraries`).
2. Propose candidate CC0 sets with **source URL, license, and map list** — do not download
   automatically, and never use Sketchfab models without verifying their per-model license.
3. Once the user places the files locally, call `apply_pbr_material` with their paths.
4. If the mesh has no UVs, call `pack_uvs` first (or use `edit_material_nodes(recipe="pbr_surface")`).
5. Render a preview (`render_image(include_image=true)`), inspect for flatness, plastic
   sheen, wrong tiling or over-strong displacement, and adjust `roughness`, `normal_strength`,
   `uv_scale`, `ao_strength`.

## Visual inspection checklist

- **Flat / plastic look** → no roughness variation; add a roughness map or `pbr_surface`.
- **Too shiny everywhere** → roughness below 0.3 on stone/wood/fabric; raise to 0.55–0.9.
- **Metallics look grey/dirty** → `metallic` set to an intermediate value; use 0 or 1 and
  check the albedo tint.
- **Normal map has no effect** → wrong colour space (`sRGB` instead of `Non-Color`), missing
  UVs, or `normal_strength` too low.
- **Displacement does nothing** → mesh is not subdivided, or `true_displacement=false` /
  `displacement_method` still `BUMP`.
- **Props look pasted on** → add AO/cavity darkening at joints and contact shadows from lighting.
- **Texture repeats obviously** → lower `uv_scale`, add macro colour variation via
  `edit_material_nodes(recipe="pbr_surface")` or a second noise layer.

See also: [`materials-and-lighting.md`](materials-and-lighting.md) (numeric lighting and
camera presets), [`visual-inspection.md`](visual-inspection.md) (defect → fix loop),
[`tool-cookbook.md`](tool-cookbook.md) (compact call syntax), and
[`asset-libraries.md`](asset-libraries.md) (where to find CC0 maps).
