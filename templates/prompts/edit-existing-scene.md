# Safely edit an existing scene

**Use when:** the user already has work open in Blender and wants a targeted change.

**Prompt to paste:**

```text
Inspect my currently open Blender scene with the bpybridge tools first and tell me what
is in it. Then, without deleting or overwriting any of my existing objects, add a small
brass desk lamp on the table, light it softly, and show me a cheap preview render.
Do not save over my .blend file; if you need to save, use a new path and tell me.
```

**Why it's phrased this way:** it forces `get_scene_info` first, explicitly forbids destructive
edits and in-place saves, and asks for a cheap preview before any final render.

**Reference:** [`../../references/live-scene-safety.md`](../../references/live-scene-safety.md)
