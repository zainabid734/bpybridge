## Summary

<!-- What does this PR change, and why? -->

## Related issue

<!-- e.g. Closes #12 -->

## How I tested it

- [ ] `python tests/e2e_test.py` passes (or explain why not)
- [ ] Verified manually in Blender (version: ______, OS: ______)
- [ ] Verified with an MCP client (Claude Desktop / Claude Code / Codex / Cursor / other: ______)

## Ground rules checklist

- [ ] No third-party Python dependencies added (stdlib only)
- [ ] All `bpy` access stays on Blender's main thread (`@handler` in `ops.py`, not socket threads)
- [ ] Compatible with Blender 3.6 → 5.x (version-specific APIs guarded with `bpy.app.version`)
- [ ] Localhost-only binding and session-token security preserved; no token logged or echoed
- [ ] README / `CONTRIBUTING.md` / `claude/skill/shadevane/SKILL.md` updated if tools or behaviour changed
- [ ] If generated bundles (`dist/`, `claude/mcpb/`) were rebuilt, note the command used:

```text
<!-- e.g. python scripts/build_addon.py && python scripts/build_claude_bundles.py -->
```

## Screenshots / demo

<!-- Optional: before/after, render, or terminal output -->
