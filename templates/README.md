# Agent templates & prompt library

Ready-to-use resources so AI agents drive Shadevane reliably instead of improvising:

| File | What it's for |
|---|---|
| [`AGENTS.md`](AGENTS.md) | **Drop-in rules file** for Codex (`AGENTS.md`), Claude Code (`CLAUDE.md`), Cursor (`.cursorrules`), Antigravity, etc. Copy it into a project folder to load the workflow, conventions and safety rules automatically. |
| [`prompts/product-shot.md`](prompts/product-shot.md) | Studio hero render with materials, 3-point lighting and camera |
| [`prompts/low-poly-asset.md`](prompts/low-poly-asset.md) | Stylised low-poly asset + GLB export for games |
| [`prompts/edit-existing-scene.md`](prompts/edit-existing-scene.md) | Safely modifying the user's open `.blend` |
| [`prompts/material-lighting-study.md`](prompts/material-lighting-study.md) | Comparing material / lighting looks side by side |
| [`prompts/turntable-animation.md`](prompts/turntable-animation.md) | Keyframed orbit + MP4 turntable via `keyframe_object` / `render_turntable` |
| [`prompts/export-deliverable.md`](prompts/export-deliverable.md) | Clean-up + save `.blend` + export in multiple formats |
| [`prompts/environment-scene.md`](prompts/environment-scene.md) | Full environment: plan → approval → checkpoint → layered build → multi-angle visual inspection |

Deeper technical details live in [`../references/`](../references/):

- [`tool-cookbook.md`](../references/tool-cookbook.md) — exact JSON arguments for all 37 tools
- [`advanced-tools.md`](../references/advanced-tools.md) — validation, scatter, procedural materials, atmosphere presets
- [`visual-inspection.md`](../references/visual-inspection.md) — multi-angle feedback loop and defect checklist
- [`environment-composition.md`](../references/environment-composition.md) — spatial planning, layering and scale anchors
- [`materials-and-lighting.md`](../references/materials-and-lighting.md) — numeric material & lighting recipes
- [`live-scene-safety.md`](../references/live-scene-safety.md) — shared-scene safety checklist
- [`blender-compatibility.md`](../references/blender-compatibility.md) — Blender 3.6 → 5.x gotchas
- [`asset-libraries.md`](../references/asset-libraries.md) — CC0 asset references (Poly Haven, ambientCG, Kenney) and Sketchfab links
- [`pbr-materials.md`](../references/pbr-materials.md) — roughness maps, normal maps, displacement, AO and real-world PBR values

The same references are bundled inside the Claude skill and plugin packages, so Claude Desktop
and Claude Code can read them directly when the skill is active.
