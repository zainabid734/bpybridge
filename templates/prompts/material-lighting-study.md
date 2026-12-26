# Material & lighting study

**Use when:** you want to compare looks or dial in a specific material/lighting mood.

**Prompt to paste:**

```text
Using the bpybridge tools, set up three identical spheres on a neutral matte floor and
give them brushed gold, frosted glass and glowing mint materials. Light the row with a
soft 3-point studio setup, render a cheap preview with include_image=true, look at it,
then improve the roughness/lighting based on what you see and render a final image.
Tell me the exact material and light parameters you chose.
```

**Expected flow:** `create_material` recipes from
[`../../references/materials-and-lighting.md`](../../references/materials-and-lighting.md) →
`create_camera` → `add_light` → preview → inspect → adjust → final render → report parameters.

**Why "look at it":** forces the `include_image: true` visual verification loop instead of
blindly declaring success.
