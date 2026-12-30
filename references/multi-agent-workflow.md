# Multi-agent production workflow

By default a single agent can use Shadevane's quick task prompts. For detailed realistic assets and
scenes, split the work into **specialist agents with a single-writer rule** plus an **independent review
agent**. This prevents self-grading and keeps the shared Blender session coherent.

> **Architecture note:** Shadevane's MCP server is a stdio bridge into one Blender session. It cannot
> spawn subagents itself — orchestration happens in the client (Claude Code `Agent`, Codex subagents,
> Cursor Composer, etc.). Shadevane provides the role prompts (`prompts/list` → `agent_*`), the shared
> brief format, and the review contract.

## Two presets

| Preset | When | Agents |
|---|---|---|
| `quick` | simple edits, single props, fast previews | 1 general agent using the 7 task prompts |
| `production` | `photoreal` work, complex characters/animals/scenes, animation | 6 roles below, with mandatory review gate |

## Roles (in `agents/*.md`, registered as MCP prompts `agent_*`)

1. **`orchestrator`** — parses the goal, sets `fidelity` + `style`, writes `.shadevane/brief.md`,
   presents the spatial plan and waits for approval, creates checkpoints, dispatches phases. **Read-only on Blender.**
2. **`reference-researcher`** — gathers and cites at least 3 real-world references (bundled sheets,
   curated CC0/open links, user-supplied local files) and writes the reference brief. **No Blender writes.**
3. **`modeler`** — geometry, proportions, sculpt, Geometry Nodes, retopo, UVs. **Sole Blender writer, phase 1.**
4. **`lookdev-artist`** — PBR materials, shader graphs, maps, lighting, compositor. **Sole Blender writer, phase 2.**
5. **`animation-delivery`** — rig, keyframes, camera, render settings, VSE/MP4, `save_blend`.
   **Sole Blender writer, phase 3.**
6. **`review-qa`** — independent goal check, own renders + closeups, defect list, PASS/FAIL, sends back
   to the responsible specialist. **Read-only + its own inspection renders; the only agent allowed to say "done".**

## Single-writer rule (critical)

All agents share **one** Blender scene through the same bridge. Never run two writing agents concurrently:

```
orchestrator (read) + reference-researcher (no Blender)
        │  user approves brief + checkpoint
        ▼
modeler (exclusive write) ──► handoff
        ▼
lookdev-artist (exclusive write) ──► handoff
        ▼
animation-delivery (exclusive write) ──► handoff
        ▼
review-qa (inspect) ──► PASS or numbered defect list ──► back to responsible specialist
```

Between phases, the next agent calls `get_scene_info(detail="full")` and compares object counts/names
against the previous handoff to catch accidental deletions or leftover helpers. `create_checkpoint` at
the start and before each handoff gives a rollback point.

## Shared brief: `.shadevane/brief.md`

Subagents do not share each other's chat context. This file is the single source of truth. Create it in
the workspace root (or ask the user where to put it) and update it at each handoff:

```markdown
# Shadevane brief

## Goal
<verbatim user request>

## Fidelity & style
fidelity: photoreal | stylized | lowpoly | toon
style: <preset from references/style-presets.md>
locked_constraints: [headless Cycles CPU, no stylized shortcuts, PBR maps, ...]

## References
| Source | Feature used | License |
|---|---|---|
| <URL or local path> | <specific anatomical/material/lighting detail> | CC0 / CC-BY / study only |

## Scale & layout
units: metres, Z up, rotations degrees
anchors: door 2.1 m, eye 1.65 m, ...
collections: <planned names>

## Phase status
- [x] plan (approved YYYY-MM-DD)
- [x] references
- [ ] modeler
- [ ] lookdev-artist
- [ ] animation-delivery
- [ ] review-qa: PENDING

## Handoffs
<agent>: <what changed, files/objects touched, known issues>

## Defect log
| # | Round | Owner | Defect | Fix | Verified by |
|---|---|---|---|---|---|

## Review verdict
PASS / FAIL — <reason> — reviewer: review-qa
```

## Review gate (binding)

`review-qa` checks, in order:
1. **Fidelity** — does it match the locked tier? For `photoreal`, does it avoid every forbidden shortcut in
   [`fidelity-and-realism.md`](fidelity-and-realism.md)?
2. **Goal & references** — every requested element exists and matches cited references.
3. **Geometry** — `render_multiview` contact sheet + closeups; floating/sunken/intersecting geometry,
   proportions, silhouette, normals, scale.
4. **Materials & lighting** — PBR correctness (`sRGB` vs `Non-Color`, roughness variation, normal maps,
   metallic 0/1), lighting motivation, exposure.
5. **Safety & delivery** — no temp objects, `get_scene_info` matches brief, requested outputs exist
   (`.blend`, PNG, MP4), headless Cycles CPU only.
6. **Proof** — `compare_renders(before, after)` for every fix round.

On FAIL, return a numbered defect list naming the responsible specialist and concrete fix. Cap at 3 fix
rounds, then report unresolved issues to the user honestly instead of declaring success.

## How to launch in a client

- **Claude Code:** load `agent_orchestrator` via `prompts/get`, then spawn subagents with the other
  `agent_*` prompt bodies and the path to `.shadevane/brief.md`.
- **Codex CLI / Cursor:** fetch each role prompt with `prompts/get` and pass it to a subagent/task with
  the brief path; enforce the single-writer order manually.
- **Single-agent fallback:** if the client has no subagent support, run the roles sequentially in one
  conversation and still let `review-qa` perform the final independent pass before declaring done.
