# Real-world references

High-detail realistic work is impossible to guarantee from text alone. Agents must ground proportions,
silhouette, materials, and lighting in **real references**, not memory. This file is a curated, stable
catalog of free/open sources plus the rules for using them.

## Rules

1. **Reference-only by default.** Shadevane never fetches the network at runtime. Do not download meshes,
   textures, or images into a scene without explicit user approval. This guide gives places to *look* and
   license-clean sources the user can choose to download.
2. **Cite what you used.** In `.shadevane/brief.md`, list at least 3 sources for `photoreal` work and the
   specific feature taken from each (e.g. "Wikimedia Commons human skull lateral view → eye socket depth
   and zygomatic arch").
3. **User-supplied local references win.** If the user provides photos, turnarounds, or videos on disk,
   inspect them first (Claude/Codex with vision can open local images directly) and follow them over any
   generic source.
4. **Respect licenses.** CC0 / Public Domain can be used freely including redistributed derivatives.
   CC-BY requires attribution. All-rights-reserved images are for visual study only — never embed or trace
   them into a distributed asset.
5. **No blind web scraping** and no unlicensed assets in the delivered `.blend` or bundle.

## Curated free sources

### Textures, HDRIs and CC0 models
| Source | URL | Best for | License |
|---|---|---|---|
| Poly Haven | https://polyhaven.com/ | HDRIs, PBR texture sets, CC0 3D models | CC0 |
| ambientCG | https://ambientcg.com/ | PBR material sets (albedo/roughness/normal/AO/displacement) | CC0 |
| Sketchfab (filter: Downloadable + CC0) | https://sketchfab.com/search?features=downloadable&licenses=cc0 | Reference scans, turnarounds, anatomy, props | CC0 / CC-BY (check each) |
| Blender demo files | https://download.blender.org/demo/ | Official example scenes and character rigs | mostly CC0 / CC-BY (check file) |
| Blender Studio open movies | https://studio.blender.org/ | Production-quality character, lookdev and lighting breakdowns | CC-BY / CC0 on many assets |

### Anatomy, proportion and real-world photography
| Source | URL | Best for | License |
|---|---|---|---|
| Wikimedia Commons | https://commons.wikimedia.org/ | Human/animal anatomy plates, skulls, skeletons, species photos, historical objects | CC0 / CC-BY / Public Domain (check each file) |
| Wikimedia Commons — human anatomy category | https://commons.wikimedia.org/wiki/Category:Human_anatomy | Proportion and anatomical plates | varies |
| Wikimedia Commons — animal anatomy | https://commons.wikimedia.org/wiki/Category:Animal_anatomy | Quadruped/bird skeletons and muscle plates | varies |
| Public Lab / Smithsonian Open Access | https://www.si.edu/openaccess | Museum object photography and scans | CC0 |
| MakeHuman Community | https://www.makehumancommunity.org/ | Open humanoid base meshes and anthropometric proportion data | CC0 / AGPL (check assets) |
| MB-Lab | https://github.com/animate1978/MB-Lab | Parametric human base meshes for Blender | AGPL (check license before redistribution) |

### Video references (motion, turnaround, construction)
| Source | URL | Best for |
|---|---|---|
| YouTube — anatomy for artists search | https://www.youtube.com/results?search_query=anatomy+for+artists+proportions | Proportion and anatomical demonstration |
| YouTube — character turnaround search | https://www.youtube.com/results?search_query=character+turnaround+reference | Silhouette and 360° form |
| YouTube — Blender Geometry Nodes tutorial search | https://www.youtube.com/results?search_query=Blender+geometry+nodes+tutorial | Node graph construction patterns |
| Blender Studio open movies | https://studio.blender.org/ | Production lighting, lookdev, animation breakdowns |
| Vimeo — stop motion / sculpture reference search | https://vimeo.com/search?q=clay+stop+motion+reference | Material and motion reference |

Use video references for **motion and construction logic** (how fabric folds, how a walk cycle shifts weight,
how light wraps around a face), not as a source of pixels to embed.

## Bundled offline reference sheets

Shadevane ships original, license-clean SVG diagrams in `assets/reference-sheets/` (also available inside
the MCP bundles). Open them with any image viewer or load them into Blender as a reference plane:

- `human-proportions.svg` — 7.5/8-head canon, landmark lines, shoulder/hip/elbow/wrist/knee alignment
- `human-head-hands.svg` — skull planes, eye-line placement, facial thirds, finger/knuckle breakdown
- `quadruped-anatomy.svg` — skeleton, joint direction, digitigrade vs plantigrade limb comparison
- `pbr-value-chart.svg` — dielectric/conductor roughness ranges, colour-space rules, map stack order

These are schematic guides, **not** substitutes for real photographic/anatomical references on `photoreal`
jobs. Use them together with at least 3 cited real-world sources.

## Using a reference inside Blender

If the user supplies a local image (or explicitly downloads a CC0 one), an agent can load it as a camera
background image for proportion matching via `run_python`:

```python
import bpy
cam = bpy.context.scene.camera
if cam is None:
    raise RuntimeError("Create a camera first")
cam.data.show_background_images = True
bg = cam.data.background_images.new()
bg.image = bpy.data.images.load("C:/path/to/reference.png", check_existing=True)
bg.image_user.frame_duration = 1
bg.alpha = 0.35
bg.display_depth = 'BACK'
result = {"background_image": bg.image.name, "camera": cam.name}
```

Remove the background image before final delivery so it does not pollute the `.blend` unless the user wants
it kept. For side-by-side judgment of a fix, use `compare_renders(before=..., after=...)`.
