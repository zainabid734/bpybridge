# Materials & lighting reference

Numeric starting points for `create_material`, `add_light`, `create_camera`, and
`set_render_settings`. These are calibrated for **Cycles** in metres with Z up; adjust after
looking at a preview render.

## Principled BSDF recipes (`create_material`)

| Look | Parameters |
|---|---|
| **Brushed metal / gold** | `color="#e8b44c"`, `metallic=0.95`, `roughness=0.22` |
| **Chrome** | `color="#e6e9ef"`, `metallic=1.0`, `roughness=0.06` |
| **Matte plastic** | `color="#c85a4a"`, `metallic=0`, `roughness=0.55` |
| **Glazed ceramic** | `color="#f2ece1"`, `roughness=0.32`, `coat=0.35` |
| **Glass** | `color="#d8ecff"`, `transmission=1.0`, `roughness=0.02`, `ior=1.45` |
| **Emissive orb / neon** | `color="#4ff5c3"`, `emission="#4ff5c3"`, `emission_strength=8` |
| **Soft fabric** | `color="#3c4a6b"`, `roughness=0.85`, `sheen=0.4` |
| **Dark studio floor** | `color="#141720"`, `roughness=0.45`, `metallic=0.1` |

Tips:
- Hex colours are **sRGB** and converted to linear automatically; linear RGB lists `[r, g, b]`
  are taken as-is (0–1).
- `emission_strength` 1–3 gives a soft glow, 5–15 a strong light source in Cycles.
- Call `create_material` with an existing `name` to update it in place (all assigned objects follow).
- For anything beyond scalar Principled BSDF knobs, prefer `edit_material_nodes(recipe="pbr_surface")`
  (procedural roughness variation, bump/normal and optional displacement) or `apply_pbr_material`
  (local texture sets: albedo, roughness, metallic, normal, AO, displacement, packed ARM).
  See [`pbr-materials.md`](pbr-materials.md) for the full PBR vocabulary, colour-space rules and
  real-world values; use `run_python` only for custom node graphs.

## Lighting presets (`add_light`)

### 3-point studio (product / hero shot)
Subject ~1 m tall at origin, camera at `[3.5, -4, 2.2]` looking at `[0, 0, 0.6]`:

| Role | Type | Location | Look at | Energy | Colour | Size |
|---|---|---|---|---|---|---|
| Warm key | AREA | `[3, -3, 4]` | `[0, 0, 0.6]` | 900 W | `#ffe0b8` | 2.5 |
| Cool fill | AREA | `[-3, -2, 2.5]` | `[0, 0, 0.6]` | 300 W | `#b9d4ff` | 3.0 |
| Rim | AREA | `[0, 3, 3]` | `[0, 0, 0.6]` | 600 W | `#fff2e0` | 1.5 |

### Soft daylight (architectural / outdoor)
- `SUN` at `rotation=[45, 0, -30]`, `energy=3.5`, `color="#fff5e0"`.
- World: `world_color="#8fb4e8"`, `world_strength=0.6` (via `set_render_settings`).
- Add a large weak `AREA` opposite the sun (`energy=150`, `size=6`) to lift shadows.

### Moody neon / sci-fi
- Dark world: `world_color="#080a10"`, `world_strength=0.15`.
- Two small coloured `AREA` lights (`energy=400`, `size=0.6`) from opposite sides, plus an
  emissive mesh (`emission_strength=8–15`) for local bounce in Cycles.

## Camera cheat sheet (`create_camera`)

Always pass `location` **and** `look_at` (rather than hand-computing Euler rotations).

| Look | Lens | Distance for a ~1 m subject |
|---|---|---|
| Wide / interior | 24 mm | 2–3 m |
| Natural product shot | 45–50 mm | 3–4 m |
| Portrait / compressed | 85 mm | 5–6 m |

A slightly elevated camera (`z` ≈ subject height + 0.6–1.0 m) reads better than dead level.

## Render settings (`set_render_settings` / `render_image`)

| Stage | Engine | Resolution | Samples | Notes |
|---|---|---|---|---|
| Fast preview | CYCLES | 640×400 | 16–32 | `include_image=true`, finishes in seconds |
| Medium check | CYCLES | 960×600 | 48–64 | Check materials and shadows |
| Final still | CYCLES | 1600×1000+ | 96–192 | Pass `timeout: 600–1200` |
| Real-time / weak GPU | EEVEE | 1280×800 | — | Needs a GPU/OpenGL context; fails headless |

- **Headless Blender**: always use `CYCLES` (CPU). EEVEE requires a display/OpenGL context.
- `engine` aliases `'EEVEE'`, `'CYCLES'`, `'WORKBENCH'` are resolved against the installed Blender,
  so you don't need to know `BLENDER_EEVEE` vs `BLENDER_EEVEE_NEXT`.
- `render_image` overrides `resolution_x/y`, `engine`, `samples`, `film_transparent` for that one
  render without permanently changing scene settings.
