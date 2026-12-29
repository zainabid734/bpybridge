# Contributing to Shadevane

Thanks for wanting to help! Bug reports, fixes, new tools and documentation improvements are all
welcome. This guide covers the few things you need to know.

## Ground rules

- **Standard library only.** The MCP server, the add-on and every script must run on a plain
  Python 3.8+ install with no `pip install` step. Keep it that way.
- **The add-on supports Blender 3.6 → 5.x** (CI-tested on 4.0.2, 4.2.3, 4.5.0 and 5.0.1). Guard
  version-specific `bpy` APIs with `bpy.app.version` checks instead of assuming the newest Blender.
- **Everything on Blender's main thread.** Socket threads in `bridge.py` must never touch `bpy`;
  scene operations belong in `@handler` functions in `ops.py`.
- **Keep the security model intact.** The bridge binds `127.0.0.1` only, requires the per-session
  token, and must never log or echo the token.

## Getting set up

```bash
git clone https://github.com/zainabid734/shadevane.git
cd shadevane

python scripts/install_addon.py   # builds + installs the add-on into your local Blender
python scripts/install_mcp.py     # registers the MCP server in the agents found on your machine
```

Requirements: Python 3.8+ and Blender 3.6+ (the scripts auto-detect `blender`; override with
`--blender PATH` or the `BLENDER_EXE` environment variable).

## Running the tests

```bash
python -m unittest discover tests         # no Blender required (unit + contract tests)
python tests/e2e_test.py
# or point it at a specific Blender:
python tests/e2e_test.py --blender "/path/to/blender"
```

The unit suite covers MCP protocol dispatch and stdio transport, `install_mcp.py` JSON/TOML
edits (idempotence, backups, dry-run), bundle contents, and a contract test that parses the
`@handler` signatures in `ops.py` and compares them with `TOOLS` in the server (parameter names,
required fields, enum values). It fails fast if a tool schema and its handler drift.

The end-to-end suite launches Blender headless with `--factory-startup` and a throw-away
`BLENDER_USER_SCRIPTS` folder, so your real Blender setup is never touched. It then drives the MCP
server over stdio and checks the handshake, all 33 tools, the MCP resources and prompts, Cycles
renders (single, multi-angle, contact sheet, before/after compare, plus an MP4 turntable), image
blocks, glb/obj/fbx/stl export + import, `.blend` save, checkpoints (auto-checkpoint, in-session restore, safety-copy undo), request ids / idempotency / status and history,
scene validation, seeded scatter, procedural materials, Geometry Nodes & material recipes,
atmosphere presets, `run_python` error paths, token rejection, malformed HTTP requests, and a
headless launcher `--smoke` / `--check` check (73 checks total). A full run takes about a minute.

To run Blender as a persistent headless worker yourself (no GUI), see
[Headless mode](README.md#headless-mode): `python scripts/headless_bridge.py --blender PATH`.

CI runs the unit/contract suite on Ubuntu and Windows, plus the e2e suite on Ubuntu with Blender
4.0.2, 4.2.3, 4.5.0 and 5.0.1 and on Windows with Blender 4.0.2 (see
[`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## Adding a new MCP tool

It takes three edits (plus a rebuild):

1. **`blender_addon/shadevane/ops.py`** — add a `@handler("your_tool")` function.
   Raise `OpError("...")` for user-facing errors; return a JSON-serialisable dict.
2. **`mcp_server/shadevane_mcp_server.py`** — add the tool's schema entry to `TOOLS`
   (`name`, `description`, `inputSchema`). Descriptions are what the agent reads, so make them
   concrete and mention defaults.
3. **`tests/e2e_test.py`** — add a `check("your tool ...", t_your_tool)` step.
4. **Rebuild the bundles** so the Claude packages and dist artifacts pick up the change:

   ```bash
   python scripts/build_addon.py
   python scripts/build_claude_bundles.py            # needs npx; --no-pack skips the .mcpb pack step
   ```

5. Update the tool table in `README.md` (and the tool list in `claude/skill/shadevane/SKILL.md`).

## Project layout

```
blender_addon/shadevane/   Blender add-on: bridge.py (HTTP + queue), ops.py (handlers), prefs.py, ui.py
mcp_server/shadevane_mcp_server.py      zero-dependency MCP stdio server + tool schemas
references/                           tool cookbook, material/lighting & safety references for agents
templates/                            drop-in AGENTS.md rules + copy-paste task prompts
claude/                               Claude-native packages (skill, plugin, mcpb)
scripts/                              build / install helpers
examples/demo_scene.py                builds + renders the demo picture in README
tests/                                headless end-to-end suite
dist/                                 built artifacts (zips, .mcpb, demo outputs)
```

## Style

- Match the existing code: `from __future__ import annotations`, 4-space indent, type hints where
  they help, no third-party imports.
- Keep functions focused; `ops.py` handlers are small and return plain dicts.
- No new files in `dist/` by hand — they are generated by the build scripts.

## Pull requests

- One logical change per PR, with a short description of what it does and how you tested it.
- Run `python tests/e2e_test.py` and make sure it passes before opening the PR.
- If you change generated bundles (`claude/`, `dist/`), mention the rebuild command you ran.
- New features are welcome — check the roadmap ideas at the bottom of the README first, and open an
  issue to discuss anything large before writing a lot of code.

## Reporting bugs

Please include:

- Blender version (`blender --version`) and OS
- which agent/client you used (Claude Desktop, Claude Code, Cursor, Codex, …)
- the output of `python mcp_server/shadevane_mcp_server.py --check`
- the tool call (or `run_python` snippet) and the full error text / traceback

## Security

`run_python` executes arbitrary code inside Blender. If you find a security issue (token bypass,
request handling bug, unsafe default), please **do not** open a public issue — report it privately
via GitHub's **Security → Report a vulnerability** on the repository. See [`SECURITY.md`](SECURITY.md).

All participants are expected to follow our [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
