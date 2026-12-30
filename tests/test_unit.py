#!/usr/bin/env python3
"""Blender-free unit tests for the MCP protocol, config installer, bundles and
schema/handler contract.

    python -m unittest discover tests -v

No Blender installation, bridge process or network access is required.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SERVER = _load("shadevane_server_under_test", ROOT / "mcp_server" / "shadevane_mcp_server.py")
INSTALL_MCP = _load("shadevane_install_mcp_under_test", ROOT / "scripts" / "install_mcp.py")


def _norm(data):
    """Compare text files independent of CRLF/LF checkout and zip-build conventions."""
    return data.replace(b"\r\n", b"\n")


def _handler_signatures():
    """Parse @handler(name) function signatures from ops.py without importing bpy."""
    tree = ast.parse((ROOT / "blender_addon" / "shadevane" / "ops.py").read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for deco in node.decorator_list:
            if (
                isinstance(deco, ast.Call)
                and isinstance(deco.func, ast.Name)
                and deco.func.id == "handler"
                and deco.args
                and isinstance(deco.args[0], ast.Constant)
            ):
                args = node.args
                positional = [a.arg for a in args.args]
                defaults = [None] * (len(positional) - len(args.defaults)) + [
                    ast.unparse(d) for d in args.defaults
                ]
                params = dict(zip(positional, defaults))
                if args.kwarg:
                    params.setdefault("**" + args.kwarg.arg, None)
                out[deco.args[0].value] = params
    return out


def _module_constants():
    """Read preset/recipe tuples and dict keys from ops.py without importing bpy."""
    tree = ast.parse((ROOT / "blender_addon" / "shadevane" / "ops.py").read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if isinstance(node.value, (ast.Tuple, ast.List)) and all(
                isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.value.elts
            ):
                out[name] = [e.value for e in node.value.elts]
            elif isinstance(node.value, ast.Dict) and all(
                isinstance(k, ast.Constant) and isinstance(k.value, str) for k in node.value.keys
            ):
                out[name] = [k.value for k in node.value.keys]
    return out


class McpProtocolTests(unittest.TestCase):
    def test_initialize_handshake(self):
        resp = SERVER.dispatch({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "unit"}},
        })
        res = resp["result"]
        self.assertEqual(res["protocolVersion"], "2025-06-18")
        self.assertEqual(res["serverInfo"]["name"], "shadevane")
        for cap in ("tools", "resources", "prompts"):
            self.assertIn(cap, res["capabilities"])
        self.assertIn("get_scene_info", res["instructions"])
        self.assertIn("add_geo_nodes", res["instructions"])
        # Unsupported versions fall back to the first supported version.
        fallback = SERVER.dispatch({"jsonrpc": "2.0", "id": 2, "method": "initialize",
                                    "params": {"protocolVersion": "1999-01-01"}})["result"]
        self.assertEqual(fallback["protocolVersion"], SERVER.SUPPORTED_PROTOCOL_VERSIONS[0])

    def test_tools_list_schema_integrity(self):
        tools = SERVER.dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        self.assertEqual(len(tools), len(SERVER.TOOLS))
        names = [t["name"] for t in tools]
        self.assertEqual(len(set(names)), len(names))
        for tool in tools:
            schema = tool["inputSchema"]
            self.assertEqual(schema["type"], "object", tool["name"])
            props = schema.get("properties", {})
            required = schema.get("required", [])
            self.assertTrue(set(required).issubset(props), tool["name"])
            self.assertTrue(tool["description"].strip(), tool["name"])

    def test_resources_and_prompts(self):
        resources = SERVER.dispatch({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})["result"]["resources"]
        self.assertEqual(len(resources), 16)
        self.assertTrue(all(r["uri"].startswith("shadevane://references/") for r in resources))
        read = SERVER.dispatch({"jsonrpc": "2.0", "id": 2, "method": "resources/read",
                                "params": {"uri": resources[0]["uri"]}})["result"]
        self.assertTrue(read["contents"] and read["contents"][0]["text"].strip())
        templates = SERVER.dispatch({"jsonrpc": "2.0", "id": 3,
                                     "method": "resources/templates/list"})["result"]["resourceTemplates"]
        self.assertTrue(any("{name}" in t["uriTemplate"] for t in templates))

        prompts = SERVER.dispatch({"jsonrpc": "2.0", "id": 4, "method": "prompts/list"})["result"]["prompts"]
        self.assertEqual(len(prompts), 21)
        names = {p["name"] for p in prompts}
        self.assertTrue(any(n.startswith("skill_") for n in names))
        self.assertTrue(any(n.startswith("agent_") for n in names))
        got = SERVER.dispatch({"jsonrpc": "2.0", "id": 5, "method": "prompts/get",
                               "params": {"name": prompts[0]["name"]}})["result"]
        self.assertTrue(got["messages"])
        skill = SERVER.dispatch({"jsonrpc": "2.0", "id": 8, "method": "prompts/get",
                                 "params": {"name": "skill_characters"}})["result"]
        self.assertIn("fidelity=photoreal", skill["messages"][0]["content"]["text"])

        bad_res = SERVER.dispatch({"jsonrpc": "2.0", "id": 6, "method": "resources/read",
                                   "params": {"uri": "shadevane://references/missing"}})
        self.assertEqual(bad_res["error"]["code"], -32002)
        bad_prompt = SERVER.dispatch({"jsonrpc": "2.0", "id": 7, "method": "prompts/get",
                                      "params": {"name": "nope"}})
        self.assertEqual(bad_prompt["error"]["code"], -32602)

    def test_error_codes_and_notifications(self):
        self.assertEqual(SERVER.dispatch({"jsonrpc": "2.0", "id": 1, "method": "nope"})["error"]["code"], -32601)
        self.assertEqual(SERVER.dispatch(["not", "an", "object"])["error"]["code"], -32600)
        self.assertIsNone(SERVER.dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(SERVER.dispatch({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"], {})

    def test_tool_call_transport_handling(self):
        seen = {}

        def fake_call(method, params=None, timeout=None, request_id=None):
            seen.update(method=method, params=dict(params or {}), timeout=timeout, request_id=request_id)
            return {"ok": True}

        with mock.patch.object(SERVER, "call_bridge", side_effect=fake_call):
            out = SERVER.handle_tool_call({
                "name": "create_primitive",
                "arguments": {"type": "cube", "request_id": "abc", "timeout": 42},
            })
            self.assertFalse(out["isError"])
            self.assertEqual(seen["method"], "create_primitive")
            self.assertEqual(seen["params"], {"type": "cube"})
            self.assertEqual(seen["request_id"], "abc")
            self.assertEqual(seen["timeout"], 42.0)

            seen.clear()
            SERVER.handle_tool_call({"name": "render_image", "arguments": {"include_image": True}})
            self.assertEqual(seen["params"], {"return_base64": True})

            # get_request_status keeps request_id as its handler argument.
            seen.clear()
            SERVER.handle_tool_call({"name": "get_request_status", "arguments": {"request_id": "status-1"}})
            self.assertEqual(seen["method"], "get_request_status")
            self.assertEqual(seen["params"], {"request_id": "status-1"})
            self.assertIsNone(seen["request_id"])

        unknown = SERVER.handle_tool_call({"name": "not_a_tool", "arguments": {}})
        self.assertTrue(unknown["isError"])
        self.assertIn("Unknown tool", unknown["content"][0]["text"])

    def test_stdio_subprocess(self):
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "mcp_server" / "shadevane_mcp_server.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        )
        try:
            messages = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "unknown/method"},
            ]
            proc.stdin.write("\n".join(json.dumps(m) for m in messages) + "\n")
            proc.stdin.flush()
            proc.stdin.close()
            lines = [json.loads(line) for line in proc.stdout.read().splitlines() if line.strip()]
            by_id = {m.get("id"): m for m in lines}
            self.assertEqual(by_id[1]["result"]["serverInfo"]["name"], "shadevane")
            self.assertEqual(len(by_id[2]["result"]["tools"]), len(SERVER.TOOLS))
            self.assertEqual(by_id[3]["error"]["code"], -32601)
            self.assertEqual([m for m in lines if "id" not in m], [])
        finally:
            proc.stdout.close()
            proc.stderr.close()
            proc.wait(timeout=10)


class InstallMcpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.patch = mock.patch.object(INSTALL_MCP, "home", return_value=self.home)
        self.patch.start()
        self.old_name = INSTALL_MCP.SERVER_NAME
        INSTALL_MCP.SERVER_NAME = "shadevane"

    def tearDown(self):
        INSTALL_MCP.SERVER_NAME = self.old_name
        self.patch.stop()
        self.tmp.cleanup()

    def test_json_install_idempotent_backup_and_preserves_others(self):
        cfg = self.home / ".cursor" / "mcp.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "keep"}}}), encoding="utf-8")
        entry = {"command": "python", "args": ["/repo/server.py"]}

        first = INSTALL_MCP.install_json(cfg, entry)
        self.assertFalse(first["replaced"])
        self.assertIsNotNone(first["backup"])
        data = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertEqual(data["mcpServers"]["shadevane"], entry)
        self.assertEqual(data["mcpServers"]["other"], {"command": "keep"})

        second = INSTALL_MCP.install_json(cfg, {"command": "python3", "args": ["/new/server.py"]})
        self.assertTrue(second["replaced"])
        data = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertEqual(data["mcpServers"]["shadevane"], {"command": "python3", "args": ["/new/server.py"]})
        self.assertEqual(data["mcpServers"]["other"], {"command": "keep"})
        self.assertTrue(list(cfg.parent.glob("mcp.json.bak-*")))

    def test_json_dry_run_and_invalid_files(self):
        cfg = self.home / "fresh" / "mcp_config.json"
        entry = {"command": "python", "args": []}
        INSTALL_MCP.install_json(cfg, entry, dry_run=True)
        self.assertFalse(cfg.exists())

        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("{broken", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            INSTALL_MCP.install_json(cfg, entry)
        cfg.write_text('{"mcpServers": []}', encoding="utf-8")
        with self.assertRaises(RuntimeError):
            INSTALL_MCP.install_json(cfg, entry)

    def test_codex_toml_idempotent_preserves_other_blocks(self):
        cfg = self.home / ".codex" / "config.toml"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(
            'model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "keep"\n\n'
            '[mcp_servers.shadevane]\ncommand = "old"\n',
            encoding="utf-8",
        )
        entry = {"command": "python", "args": ["D:/Projects/shadevane/mcp_server/shadevane_mcp_server.py"]}
        first = INSTALL_MCP.install_codex(cfg, entry)
        self.assertTrue(first["replaced"])
        self.assertIsNotNone(first["backup"])
        second = INSTALL_MCP.install_codex(cfg, entry)
        self.assertTrue(second["replaced"])

        text = cfg.read_text(encoding="utf-8")
        self.assertEqual(text.count("[mcp_servers.shadevane]"), 1)
        self.assertIn("[mcp_servers.other]", text)
        self.assertIn("tool_timeout_sec = 900", text)
        parsed = __import__("tomllib").loads(text)
        self.assertEqual(parsed["model"], "gpt-5")
        self.assertEqual(parsed["mcp_servers"]["other"]["command"], "keep")
        self.assertEqual(parsed["mcp_servers"]["shadevane"]["args"], entry["args"])
        self.assertEqual(parsed["mcp_servers"]["shadevane"]["startup_timeout_sec"], 30)
        self.assertEqual(parsed["mcp_servers"]["shadevane"]["tool_timeout_sec"], 900)

    def test_codex_toml_escapes_special_characters(self):
        cfg = self.home / ".codex" / "config.toml"
        entry = {"command": "C:\\Program Files\\Python\\py.exe", "args": ["it's/a server.py"]}
        INSTALL_MCP.install_codex(cfg, entry)
        parsed = __import__("tomllib").loads(cfg.read_text(encoding="utf-8"))
        self.assertEqual(parsed["mcp_servers"]["shadevane"]["command"], entry["command"])
        self.assertEqual(parsed["mcp_servers"]["shadevane"]["args"], entry["args"])

    def test_make_entry_targets_repo_server(self):
        entry = INSTALL_MCP.make_entry()
        self.assertEqual(entry["args"][-1], (ROOT / "mcp_server" / "shadevane_mcp_server.py").as_posix())


class SchemaHandlerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = {t["name"]: t for t in SERVER.TOOLS}
        cls.handlers = _handler_signatures()
        cls.constants = _module_constants()
        # Server-injected or stripped transport fields; never forwarded verbatim to handlers.
        cls.transport_fields = {"request_id", "timeout", "include_image"}
        cls.internal_handler_fields = {"return_base64"}

    def test_handler_and_tool_names_match(self):
        self.assertEqual(set(self.tools), set(self.handlers),
                         "TOOLS and @handler() registries have drifted")

    def test_required_fields_match_handler_parameters(self):
        for name, tool in self.tools.items():
            schema = tool["inputSchema"]
            required = set(schema.get("required", []))
            params = self.handlers[name]
            self.assertTrue(required.issubset(params), f"{name}: required field not accepted by handler")
            no_default = {p for p, default in params.items() if default is None and not p.startswith("**")}
            self.assertTrue(no_default.issubset(required),
                            f"{name}: handler requires parameters missing from schema.required: {no_default - required}")

    def test_schema_properties_match_handler_parameters(self):
        for name, tool in self.tools.items():
            schema = tool["inputSchema"]
            props = set(schema.get("properties", {}))
            params = self.handlers[name]
            has_kwargs = any(p.startswith("**") for p in params)
            # get_request_status receives request_id as its own handler argument.
            transport = set(self.transport_fields) - ({"request_id"} if name == "get_request_status" else set())
            extra_schema = props - set(params) - transport
            self.assertTrue(has_kwargs or not extra_schema,
                            f"{name}: schema properties with no handler parameter: {sorted(extra_schema)}")
            extra_handler = {p for p in set(params) - props - self.internal_handler_fields
                             if not p.startswith("**")}
            self.assertFalse(extra_handler,
                             f"{name}: handler parameters missing from inputSchema: {sorted(extra_handler)}")

    def test_enum_values_match_addon_presets(self):
        by_name = self.tools
        self.assertEqual(
            by_name["add_geo_nodes"]["inputSchema"]["properties"]["preset"]["enum"],
            self.constants["_GN_PRESETS"],
        )
        self.assertEqual(
            by_name["edit_material_nodes"]["inputSchema"]["properties"]["recipe"]["enum"],
            self.constants["_MATERIAL_RECIPES"],
        )
        self.assertEqual(
            by_name["build_material"]["inputSchema"]["properties"]["preset"]["enum"],
            self.constants["_MATERIAL_PRESETS"],
        )

    def test_bundled_server_copies_match_canonical(self):
        canonical = _norm((ROOT / "mcp_server" / "shadevane_mcp_server.py").read_bytes())
        for rel in (
            "claude/skill/shadevane/scripts/shadevane_mcp_server.py",
            "claude/plugin/shadevane/server/shadevane_mcp_server.py",
            "claude/mcpb/server/shadevane_mcp_server.py",
        ):
            self.assertEqual(_norm((ROOT / rel).read_bytes()), canonical,
                             f"{rel} is out of sync with the canonical server")


class LaunchVideoGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.video = _load("shadevane_make_launch_video", ROOT / "scripts" / "make_launch_video.py")

    def test_png_writer_and_procedural_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "bg.png"
            self.video.make_backdrop(png, 16, 9)
            data = png.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (16, 9))
            scrim = Path(tmp) / "scrim.png"
            self.video.make_scrim(scrim, 16, 9)
            self.assertTrue(scrim.stat().st_size > 30)

            wav = Path(tmp) / "sound.wav"
            self.video.make_soundtrack(wav, 1.0)
            with wave.open(str(wav), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getframerate(), 44100)
                self.assertEqual(wf.getnframes(), 44100)


class BundleTests(unittest.TestCase):
    def test_addon_zip_matches_version(self):
        init = (ROOT / "blender_addon" / "shadevane" / "__init__.py").read_text(encoding="utf-8")
        bl_info = next(ast.literal_eval(node.value) for node in ast.parse(init).body
                       if isinstance(node, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == "bl_info" for t in node.targets))
        tag = ".".join(str(v) for v in bl_info["version"])
        zf = zipfile.ZipFile(ROOT / "dist" / f"shadevane-{tag}.zip")
        names = set(zf.namelist())
        for module in ("__init__.py", "ops.py", "bridge.py", "prefs.py", "ui.py"):
            self.assertIn(f"shadevane/{module}", names)
        self.assertEqual(_norm(zf.read("shadevane/ops.py")),
                         _norm((ROOT / "blender_addon" / "shadevane" / "ops.py").read_bytes()))

    def test_claude_bundles_and_mcpb(self):
        canonical = _norm((ROOT / "mcp_server" / "shadevane_mcp_server.py").read_bytes())
        refs = sorted(p.name for p in (ROOT / "references").glob("*.md"))
        prompts = sorted(p.name for p in (ROOT / "templates" / "prompts").glob("*.md"))
        skills = sorted(p.relative_to(ROOT / "skills").as_posix() for p in (ROOT / "skills").glob("*/SKILL.md"))
        agents = sorted(p.name.lower() for p in (ROOT / "agents").glob("*.md"))
        sheets = sorted(p.name for p in (ROOT / "assets" / "reference-sheets").glob("*.svg"))
        self.assertEqual(len(refs), 16)
        self.assertEqual(len(prompts), 7)
        self.assertEqual(len(skills), 8)
        self.assertEqual(len(agents), 6)
        self.assertEqual(len(sheets), 4)

        bundles = {
            "dist/shadevane-skill.zip": (
                "shadevane/scripts/shadevane_mcp_server.py",
                "shadevane/references/",
                "shadevane/prompts/",
                "shadevane/skills/",
                "shadevane/agents/",
                "shadevane/assets/reference-sheets/",
            ),
            "dist/shadevane-claude-code-plugin.zip": (
                "shadevane-plugin/shadevane/server/shadevane_mcp_server.py",
                "shadevane-plugin/shadevane/skills/shadevane/references/",
                "shadevane-plugin/shadevane/skills/shadevane/prompts/",
                "shadevane-plugin/shadevane/skills/shadevane/skills/",
                "shadevane-plugin/shadevane/skills/shadevane/agents/",
                "shadevane-plugin/shadevane/skills/shadevane/assets/reference-sheets/",
            ),
            "dist/shadevane.mcpb": (
                "server/shadevane_mcp_server.py",
                "references/",
                "prompts/",
                "skills/",
                "agents/",
                "assets/reference-sheets/",
            ),
        }
        for rel, (server_path, ref_prefix, prompt_prefix, skill_prefix, agent_prefix, sheet_prefix) in bundles.items():
            zf = zipfile.ZipFile(ROOT / rel)
            names = zf.namelist()
            self.assertEqual(_norm(zf.read(server_path)), canonical, f"{rel}: stale server copy")
            self.assertEqual(
                sorted(n[len(ref_prefix):] for n in names if n.startswith(ref_prefix) and n.endswith(".md")),
                refs, f"{rel}: reference docs mismatch",
            )
            self.assertEqual(
                sorted(n[len(prompt_prefix):] for n in names if n.startswith(prompt_prefix) and n.endswith(".md")),
                prompts, f"{rel}: prompt templates mismatch",
            )
            self.assertEqual(
                sorted(n[len(skill_prefix):] for n in names
                       if n.startswith(skill_prefix) and n.endswith("SKILL.md")),
                skills, f"{rel}: category skills mismatch",
            )
            self.assertEqual(
                sorted(n[len(agent_prefix):].lower() for n in names
                       if n.startswith(agent_prefix) and n.endswith(".md")),
                agents, f"{rel}: agent roles mismatch",
            )
            self.assertEqual(
                sorted(n[len(sheet_prefix):] for n in names if n.startswith(sheet_prefix) and n.endswith(".svg")),
                sheets, f"{rel}: reference sheets mismatch",
            )

        manifest = json.loads((ROOT / "claude" / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([t["name"] for t in manifest["tools"]], [t["name"] for t in SERVER.TOOLS])
        self.assertEqual(json.loads(_norm(zipfile.ZipFile(ROOT / "dist" / "shadevane.mcpb").read("manifest.json"))),
                         json.loads(_norm((ROOT / "claude" / "mcpb" / "manifest.json").read_bytes())))

        # Version consistency across add-on, bridge, MCP server and manifests.
        self.assertEqual(SERVER.SERVER_VERSION, "0.7.0")
        self.assertEqual(json.loads((ROOT / "claude" / "mcpb" / "manifest.json").read_text(encoding="utf-8"))["version"], "0.7.0")
        self.assertIn("0.7.0", (ROOT / "blender_addon" / "shadevane" / "bridge.py").read_text(encoding="utf-8"))


class SkillsAgentsContractTests(unittest.TestCase):
    """Contract tests for 0.7.0 category skills, agent roles and reference sheets."""

    EXPECTED_SKILLS = {
        "characters", "animals-creatures", "environments-scenes", "architecture",
        "props-hard-surface", "vehicles", "nature-foliage", "animation-cinematics",
    }
    EXPECTED_AGENTS = {
        "orchestrator", "reference-researcher", "modeler", "lookdev-artist",
        "animation-delivery", "review-qa",
    }

    def test_skills_frontmatter_and_required_sections(self):
        found = set()
        for path in sorted((ROOT / "skills").glob("*/SKILL.md")):
            category = path.parent.name
            found.add(category)
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{category}: missing YAML frontmatter")
            self.assertIn("\nname: shadevane-skill-", text[:200], f"{category}: missing name")
            self.assertIn("\ndescription: ", text[:400], f"{category}: missing description")
            self.assertIn("**Use when:**", text, f"{category}: missing use_when")
            self.assertIn("fidelity=photoreal", text, f"{category}: missing fidelity contract")
            for required in ("References", "Full-studio freedom", "Review gate"):
                self.assertIn(required, text, f"{category}: missing section '{required}'")
            self.assertIn("fidelity-and-realism", text, f"{category}: missing realism reference")
            self.assertNotIn("```text", text, f"{category}: fenced block would truncate prompts/get body")
        self.assertEqual(found, self.EXPECTED_SKILLS)

    def test_agent_roles_frontmatter_and_single_writer(self):
        found = set()
        for path in sorted((ROOT / "agents").glob("*.md")):
            role = path.stem
            found.add(role)
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{role}: missing frontmatter")
            self.assertIn("name: shadevane-agent-", text[:200], f"{role}: missing name")
            self.assertIn("description: ", text[:400], f"{role}: missing description")
            self.assertIn("**Use when:**", text, f"{role}: missing use_when")
            self.assertIn(".shadevane/brief.md", text, f"{role}: missing shared brief")
            self.assertNotIn("```text", text, f"{role}: fenced block would truncate prompts/get body")
        self.assertEqual(found, self.EXPECTED_AGENTS)
        reviewer = (ROOT / "agents" / "review-qa.md").read_text(encoding="utf-8")
        self.assertIn("FAIL", reviewer)
        self.assertIn("PASS", reviewer)
        self.assertIn("only agent", reviewer)

    def test_reference_sheets_and_style_presets(self):
        import xml.etree.ElementTree as ET
        sheets = sorted((ROOT / "assets" / "reference-sheets").glob("*.svg"))
        self.assertEqual(len(sheets), 4)
        for sheet in sheets:
            root = ET.parse(sheet).getroot()
            self.assertTrue(root.tag.endswith("svg"), sheet.name)
            self.assertIn("viewBox", root.attrib, sheet.name)
        styles = (ROOT / "references" / "style-presets.md").read_text(encoding="utf-8")
        for preset in ("photoreal", "lowpoly-stylized", "soft-toy", "cel-toon",
                       "clay-maquette", "cyberpunk-neon", "isometric-diorama", "painterly"):
            self.assertIn(preset, styles, f"missing style preset {preset}")

    def test_all_mcp_prompts_resolve_to_nonempty_bodies(self):
        prompts = SERVER.dispatch({"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})["result"]["prompts"]
        for prompt in prompts:
            got = SERVER.dispatch({"jsonrpc": "2.0", "id": 2, "method": "prompts/get",
                                   "params": {"name": prompt["name"]}})["result"]
            body = got["messages"][0]["content"]["text"]
            self.assertTrue(len(body) > 100, f"{prompt['name']}: suspiciously short body")
            self.assertFalse(body.lstrip().startswith("---"), f"{prompt['name']}: frontmatter leaked")


if __name__ == "__main__":
    unittest.main()
