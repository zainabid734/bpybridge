# Product / hero shot

**Use when:** you want a polished studio render of a product-like object built from primitives.

**Prompt to paste:**

```text
Use the shadevane tools to build a studio product scene on a dark floor:
a crimson sphere on a beveled pedestal, a gold torus ring, a cobalt beveled cube
and a glowing mint orb. Light it with a warm key, cool fill and soft rim light,
then render a preview and show me.
```

**Expected flow:** `get_scene_info` → build floor + pedestal + objects (`create_primitive`,
`add_modifier`, `create_material`) → `create_camera(look_at=…)` → 3 × `add_light(AREA)` →
`set_render_settings(engine='CYCLES')` → cheap preview `render_image(include_image=true)` →
iterate → final render → `save_blend` / `export_scene` if asked.

**Reference:** [`../../references/materials-and-lighting.md`](../../references/materials-and-lighting.md) (3-point studio preset)
