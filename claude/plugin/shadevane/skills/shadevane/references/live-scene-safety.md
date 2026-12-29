# Live-scene safety checklist

Shadevane drives **the user's open Blender window**, not a throw-away background file. Treat the
scene as shared property. Follow this checklist on every task.

## Before changing anything

- [ ] Call `get_scene_info` first. Note object names, selection, active camera, render engine,
      and whether a `.blend` file is open (`ping` reports the open file).
- [ ] Decide which case you're in:
  - **Default startup** (Cube, Light, Camera, no saved file): free to build fresh, still prefer
    adding over deleting.
  - **User's own work** (many objects, named file, custom collections): read-only until you
    understand it; never delete or overwrite their objects without explicit permission.
- [ ] For large or risky edits, call `create_checkpoint(name="before_<task>")` first. It writes a
      `.blend` **copy** without changing the open scene. Never call `save_blend` over the user's
      file unless they asked.
- [ ] Roll back with `restore_checkpoint(name="before_<task>")` instead of asking the user to open
      the `.blend` by hand. It saves a `pre_restore_<timestamp>` safety copy of the current scene
      first (`safety_copy=false` skips that), replies immediately, and reopens the checkpoint on
      the next bridge tick. Confirm with `ping` (`last_restore.ok`, `file`) and `get_scene_info`
      before continuing — a restore replaces everything added or deleted since the checkpoint.
- [ ] For destructive tools you can ask for a safety copy per call: `delete_objects` and
      `scatter_objects` (from 20 objects upwards) accept `auto_checkpoint=true`. The add-on
      preference *Auto-checkpoint before destructive edits* (default **off**) turns this on for
      every call. If the copy cannot be written, the edit is refused — fix the path/disk first.
- [ ] For complex tasks (complete environments, large batches), write a short plan and get user
      approval before editing; see [`environment-composition.md`](environment-composition.md).

## While building

- [ ] Give every created object, material, camera and light a unique, descriptive name
      (`Mug_Body`, `Key_Light`, `Mat_Brass`). Avoid `Cube.001` soup.
- [ ] Use `collection` on `create_primitive` / `create_camera` / `add_light` to group your work
      so it's easy to identify and undo later.
- [ ] Prefer `modify_object`, `assign_material`, and `add_modifier` over deleting and recreating.
- [ ] Call `delete_objects` only on objects you created (or after explicit user approval).
      Misspelled names come back with a `"Did you mean"` hint — check it before retrying.
- [ ] Keep `run_python` scoped: prefer data-API / `bmesh` code over UI-context `bpy.ops.*`
      operators, which can crash Blender 4.0 on heavy meshes. One object at a time.
- [ ] Before retrying a large batch, call `get_request_history` so you don't duplicate a run
      that partially succeeded.
- [ ] For long or background renders/builds, pass a unique `request_id` on mutating calls. If a call
      times out, `get_request_status(request_id)` reports `queued` / `running` / `done` / `failed` /
      `cancelled` with timestamps and a compact result summary — it is answered even while Blender's
      main thread is busy, so you won't accidentally duplicate a render that already finished.
- [ ] If a change went wrong, `restore_checkpoint` returns `scheduled: true` before the file opens;
      wait for `ping.last_restore.ok == true` (and `file` pointing at the checkpoint) before
      building again. The `pre_restore_*` copy from `list_checkpoints` undoes the rollback itself.
- [ ] Add a `timeout` (seconds) for slow renders, big exports or heavy `run_python` calls
      (default is 120 s; `render_image` and `render_multiview` default to 600 s in the MCP layer).

## Before declaring done

- [ ] Preview cheaply from multiple angles with `render_multiview` (`three_quarter`, `front`,
      `top`; `640×400`, 16 samples, `include_image=true`) or `render_image(include_image=true)`.
      **Actually look** at every image, list concrete defects, and fix them. See
      [`visual-inspection.md`](visual-inspection.md).
- [ ] Final render at higher resolution/samples from the real scene camera, then look at that
      image too.
- [ ] If asked for a deliverable, `save_blend` and/or `export_scene` with **absolute paths** and
      report those full paths back to the user.
- [ ] Report what you created/changed (object names) and anything you noticed but deliberately
      left untouched.

## Never do

- Never expose or log the session token from the discovery file.
- Never point the bridge at a non-localhost address or set up tunnels/proxies.
- Never claim a render looks good without seeing it (`include_image=true` or
  `get_viewport_screenshot`).
- Never restore a checkpoint over the user's unsaved work without telling them first — the
  `pre_restore_*` safety copy exists, but the rollback should still be what they want.
- Never launch Blender yourself — ask the user to open it and enable the add-on.
