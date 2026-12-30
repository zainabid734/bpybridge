#!/usr/bin/env python3
"""End-to-end test: real Blender (background) <-HTTP-> MCP server <-stdio-> this driver.

    python tests/e2e_test.py
    python tests/e2e_test.py --blender "D:/Softwares/Blender/blender.exe" --keep

The add-on is installed into a throw-away BLENDER_USER_SCRIPTS folder, so your
real Blender configuration is never touched by the test.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_addon  # noqa: E402
import install_addon  # noqa: E402
import install_mcp  # noqa: E402

DISCOVERY = Path(tempfile.gettempdir()) / "shadevane.json"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _write_test_png(path, rgb):
    """Write a tiny 4x4 RGB PNG using only the stdlib (for PBR texture-map tests)."""
    import struct
    import zlib

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    row = b"\x00" + bytes(rgb) * 4
    blob = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * 4))
            + chunk(b"IEND", b""))
    path.write_bytes(blob)
    return str(path)


class McpClient:
    """Minimal MCP stdio client."""

    def __init__(self, cmd, env=None):
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env
        )
        self._id = 0
        self._messages = queue.Queue()
        self.stderr_lines = []
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self):
        for raw in iter(self.proc.stdout.readline, b""):
            raw = raw.strip()
            if not raw:
                continue
            try:
                self._messages.put(json.loads(raw.decode("utf-8")))
            except Exception as exc:  # noqa: BLE001
                self._messages.put({"_parse_error": str(exc), "_raw": raw[:300].decode("utf-8", "replace")})

    def _read_stderr(self):
        for raw in iter(self.proc.stderr.readline, b""):
            self.stderr_lines.append(raw.decode("utf-8", "replace").rstrip())

    def notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def request(self, method, params=None, timeout=120):
        self._id += 1
        mid = self._id
        msg = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError(f"No response to {method} in {timeout}s. stderr: {self.stderr_lines[-10:]}")
            try:
                incoming = self._messages.get(timeout=min(0.2, remaining))
            except queue.Empty:
                if self.proc.poll() is not None:
                    raise RuntimeError(f"MCP server exited early (code {self.proc.returncode}). stderr: {self.stderr_lines[-10:]}")
                continue
            if incoming.get("id") == mid:
                return incoming
            if "_parse_error" in incoming:
                raise RuntimeError(f"Non-JSON line on MCP stdout: {incoming}")

    def call_tool(self, name, arguments=None, timeout=700):
        resp = self.request("tools/call", {"name": name, "arguments": arguments or {}}, timeout=timeout)
        if "error" in resp:
            return {"text": json.dumps(resp["error"]), "is_error": True, "images": [], "raw": resp}
        result = resp["result"]
        texts = [c["text"] for c in result.get("content", []) if c.get("type") == "text"]
        images = [c for c in result.get("content", []) if c.get("type") == "image"]
        return {"text": "\n".join(texts), "is_error": bool(result.get("isError")), "images": images, "raw": resp}

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            self.proc.kill()


def _http(method, url, body=None, headers=None, timeout=10):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return exc.code, {}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blender", default=None)
    parser.add_argument("--keep", action="store_true", help="keep the temp work dir for inspection")
    args = parser.parse_args(argv)

    blender = install_addon.find_blender(args.blender)
    zip_path = build_addon.build()
    work = Path(tempfile.mkdtemp(prefix="shadevane-e2e-"))
    stop_file = work / "stop"
    print(f"Blender : {blender}\nZip     : {zip_path}\nWork dir: {work}\n")

    env = dict(os.environ)
    env["BLENDER_USER_SCRIPTS"] = str(work / "scripts")
    env["BLENDER_USER_CONFIG"] = str(work / "config")
    env["BLENDER_USER_EXTENSIONS"] = str(work / "extensions")
    blender_proc = subprocess.Popen(
        [blender, "-b", "--factory-startup", "--python", str(ROOT / "tests" / "blender_harness.py"), "--", str(zip_path), str(stop_file)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env,
    )
    blender_lines = []
    ready = threading.Event()

    def _pump_blender_stdout():
        for line in blender_proc.stdout:
            line = line.rstrip()
            blender_lines.append(line)
            if line.startswith("HARNESS_READY"):
                ready.set()
        ready.set()

    threading.Thread(target=_pump_blender_stdout, daemon=True).start()
    if not ready.wait(150) or not any(l.startswith("HARNESS_READY") for l in blender_lines):
        print("Blender harness never became ready. Output:\n" + "\n".join(blender_lines[-40:]))
        blender_proc.kill()
        return 2

    discovery = json.loads(DISCOVERY.read_text(encoding="utf-8"))
    port = discovery["port"]
    base = f"http://127.0.0.1:{port}"
    print(f"Bridge  : {base} (token {'set' if discovery.get('token') else 'unset'})\n")

    mcp_env = {k: v for k, v in os.environ.items() if not k.startswith("SHADEVANE")}
    py_cmd, py_extra = install_mcp.pick_python()
    mcp = McpClient([py_cmd, *py_extra, str(ROOT / "mcp_server" / "shadevane_mcp_server.py")], env=mcp_env)

    results = []

    def check(name, fn):
        try:
            detail = fn()
            results.append((name, True, ""))
            print(f"PASS  {name}" + (f"  ({detail})" if detail else ""), flush=True)
        except Exception as exc:  # noqa: BLE001
            results.append((name, False, f"{type(exc).__name__}: {exc}"))
            print(f"FAIL  {name}\n      {type(exc).__name__}: {str(exc)[:900]}", flush=True)

    def jdata(out):
        if out["is_error"]:
            raise AssertionError("tool returned isError: " + out["text"][:500])
        return json.loads(out["text"])

    def tool(name, arguments=None, timeout=700):
        return mcp.call_tool(name, arguments or {}, timeout=timeout)

    # ---- protocol ---------------------------------------------------------
    init_state = {}

    def t_initialize():
        resp = mcp.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "e2e", "version": "1.0"}})
        res = resp["result"]
        assert res["protocolVersion"] == "2025-06-18", res
        assert res["serverInfo"]["name"] == "shadevane", res
        assert "tools" in res["capabilities"], res
        init_state["capabilities"] = res["capabilities"]
        mcp.notify("notifications/initialized")
        return res["serverInfo"]["version"]

    check("initialize handshake", t_initialize)

    def t_tools_list():
        res = mcp.request("tools/list")["result"]
        names = {t["name"] for t in res["tools"]}
        expected = {
            "get_scene_info", "run_python", "create_primitive", "modify_object", "delete_objects",
            "create_material", "assign_material", "add_modifier", "create_camera", "add_light",
            "set_render_settings", "render_image", "get_viewport_screenshot", "export_scene",
            "import_scene", "save_blend", "select_objects", "ping",
            "render_multiview", "render_turntable", "keyframe_object", "compare_renders", "create_checkpoint",
            "list_checkpoints", "restore_checkpoint", "get_request_history", "get_request_status",
            "validate_scene", "scatter_objects", "build_material", "set_atmosphere",
            "optimize_mesh", "create_collision_mesh", "pack_uvs",
        }
        assert expected <= names, f"missing: {expected - names}"
        for t in res["tools"]:
            assert t.get("description") and isinstance(t.get("inputSchema"), dict), t["name"]
        return f"{len(names)} tools"

    check("tools/list exposes the full tool set", t_tools_list)

    def t_unknown_method():
        resp = mcp.request("bogus/method")
        assert resp["error"]["code"] == -32601, resp
        return "-32601"

    check("unknown JSON-RPC method is rejected", t_unknown_method)

    def t_resources():
        caps = init_state.get("capabilities", {})
        assert "tools" in caps and "resources" in caps and "prompts" in caps, caps
        res = mcp.request("resources/list")["result"]["resources"]
        uris = [r["uri"] for r in res]
        assert len(res) == 16, f"expected 16 resources, got {len(res)}: {uris}"
        assert all(u.startswith("shadevane://references/") for u in uris), uris
        assert "shadevane://references/asset-libraries" in uris, uris
        assert "shadevane://references/fidelity-and-realism" in uris, uris
        assert all(r["mimeType"] == "text/markdown" and r.get("title") and r.get("description") for r in res), res[:2]
        data = mcp.request("resources/read", {"uri": "shadevane://references/tool-cookbook"})["result"]
        text = data["contents"][0]["text"]
        assert data["contents"][0]["mimeType"] == "text/markdown", data["contents"][0]
        assert text.startswith("# Tool cookbook") and "render_multiview" in text, text[:120]
        assets = mcp.request("resources/read", {"uri": "shadevane://references/asset-libraries"})["result"]
        assert "Poly Haven" in assets["contents"][0]["text"] and "CC0" in assets["contents"][0]["text"]
        tpl = mcp.request("resources/templates/list")["result"]["resourceTemplates"]
        assert any(t["uriTemplate"] == "shadevane://references/{name}" for t in tpl), tpl
        err = mcp.request("resources/read", {"uri": "shadevane://references/does-not-exist"})
        assert err["error"]["code"] == -32002, err
        return f"16 resources; tool-cookbook read ({len(text)} chars); asset-libraries; template; -32002 on unknown"

    check("MCP resources expose the 16 reference guides", t_resources)

    def t_prompts():
        prompts = mcp.request("prompts/list")["result"]["prompts"]
        names = {p["name"] for p in prompts}
        assert len(prompts) == 21, f"expected 21 prompts, got {len(prompts)}: {sorted(names)}"
        assert {"product-shot", "turntable-animation", "environment-scene"} <= names, sorted(names)
        assert {"skill_characters", "skill_animals_creatures", "skill_environments_scenes",
                "agent_orchestrator", "agent_review_qa"} <= names, sorted(names)
        skill = mcp.request("prompts/get", {"name": "skill_characters"})["result"]
        assert "fidelity=photoreal" in skill["messages"][0]["content"]["text"], "skill body missing"
        assert "---" not in skill["messages"][0]["content"]["text"][:40], "frontmatter leaked"
        assert all(p.get("title") and p.get("description") and isinstance(p.get("arguments"), list) for p in prompts), prompts[:2]
        got = mcp.request("prompts/get", {"name": "product-shot"})["result"]
        msg = got["messages"][0]
        assert msg["role"] == "user" and msg["content"]["type"] == "text", got
        text = msg["content"]["text"]
        assert text.startswith("Use the shadevane tools to build a studio product scene"), text[:90]
        assert "```" not in text and "**Use when:**" not in text, "prompt body should be the fenced prompt text only"
        with_details = mcp.request("prompts/get", {"name": "product-shot", "arguments": {"details": "make the sphere blue"}})["result"]
        assert with_details["messages"][0]["content"]["text"].endswith("Additional context from the user:\nmake the sphere blue"), with_details
        err = mcp.request("prompts/get", {"name": "no-such-prompt"})
        assert err["error"]["code"] == -32602, err
        return f"21 prompts; product-shot body {len(text)} chars; details appended; -32602 on unknown"

    check("MCP prompts expose 7 task templates, 8 skills and 6 agent roles", t_prompts)

    def t_ping():
        data = jdata(tool("ping"))
        assert data["pong"] is True and data.get("blender_version"), data
        return f"Blender {data['blender_version']}"

    check("ping reaches Blender", t_ping)

    def t_capabilities():
        data = jdata(tool("get_blender_capabilities"))
        assert data.get("blender_version"), data
        assert isinstance(data.get("render_engines"), list) and "CYCLES" in data["render_engines"], data
        assert isinstance(data.get("enabled_addons"), list), data
        assert isinstance(data.get("cycles"), dict) and isinstance(data.get("node_groups"), list), data
        caps = data.get("capabilities", {})
        assert caps.get("geometry_nodes") is True and caps.get("run_python") is True, caps
        assert isinstance(data.get("python_modules"), dict), data
        assert data.get("bridge_version"), data
        return f"Blender {data['blender_version']}, {len(data['enabled_addons'])} add-ons, {len(data['render_engines'])} engines"

    check("get_blender_capabilities reports the Blender studio", t_capabilities)

    # ---- scene inspection -------------------------------------------------
    def t_scene_info():
        data = jdata(tool("get_scene_info", {"detail": "full"}))
        names = {o["name"] for o in data["objects"]}
        assert {"Cube", "Camera", "Light"} <= names, names
        assert data["render"]["engine"], data
        return f"{data['object_count']} objects, engine {data['render']['engine']}"

    check("get_scene_info sees the default startup scene", t_scene_info)

    # ---- objects ----------------------------------------------------------
    def t_create_cube():
        data = jdata(tool("create_primitive", {"type": "cube", "name": "TestCube", "location": [1, 2, 3]}))
        assert data["name"] == "TestCube" and data["location"] == [1.0, 2.0, 3.0], data
        assert data["dimensions"] == [2.0, 2.0, 2.0], data
        return "TestCube at [1, 2, 3]"

    check("create_primitive cube", t_create_cube)

    def t_create_sphere_material():
        data = jdata(tool("create_primitive", {"type": "sphere", "name": "RedBall", "location": [0, 0, 1.5], "radius": 0.6, "material": "#ff0000", "shade_smooth": True}))
        assert data["materials"] == ["RedBall_mat"], data
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        ball = next(o for o in info["objects"] if o["name"] == "RedBall")
        assert ball["mesh"]["polygons"] > 100, ball["mesh"]
        return f"{ball['mesh']['polygons']} polys"

    check("create_primitive sphere with hex colour material", t_create_sphere_material)

    def t_modify():
        data = jdata(tool("modify_object", {"name": "TestCube", "location": [0, 0, 2], "rotation": [0, 0, 45], "scale": 2}))
        assert data["location"] == [0.0, 0.0, 2.0], data
        assert data["rotation_euler_deg"] == [0.0, 0.0, 45.0], data
        assert data["dimensions"] == [4.0, 4.0, 4.0], data
        return "moved / rotated / scaled"

    check("modify_object transform", t_modify)

    def t_rename():
        data = jdata(tool("modify_object", {"name": "TestCube", "rename": "TestCubeRenamed"}))
        assert data["name"] == "TestCubeRenamed", data
        jdata(tool("modify_object", {"name": "TestCubeRenamed", "rename": "TestCube"}))
        return "round-trip rename ok"

    check("modify_object rename", t_rename)

    # ---- materials --------------------------------------------------------
    def t_material():
        mat = jdata(tool("create_material", {"name": "Gold", "color": "#ffcc33", "metallic": 1.0, "roughness": 0.2}))
        assert mat["metallic"] == 1.0 and abs(mat["roughness"] - 0.2) < 1e-6, mat
        r, g, b, a = mat["base_color"]
        assert r > 0.9 and 0.5 < g < 0.75 and b < 0.1, mat["base_color"]  # sRGB #ffcc33 -> linear
        assigned = jdata(tool("assign_material", {"object": "RedBall", "material": "Gold"}))
        assert assigned["materials"] == ["Gold"], assigned
        return f"base_color linear {mat['base_color']}"

    check("create_material + assign_material", t_material)

    def t_emission():
        mat = jdata(tool("create_material", {"name": "Glow", "color": "#000000", "emission": "#00ff88", "emission_strength": 4.0}))
        assert mat["emission_strength"] == 4.0, mat
        assert mat["emission_color"][1] > 0.9, mat["emission_color"]
        return "emission ok"

    check("create_material emission", t_emission)

    # ---- modifiers --------------------------------------------------------
    def t_subsurf():
        data = jdata(tool("add_modifier", {"object": "RedBall", "type": "SUBSURF", "params": {"levels": 2, "render_levels": 2}}))
        props = data["modifier"]["properties"]
        assert props["levels"] == 2 and props["render_levels"] == 2, props
        assert "SUBSURF" in data["modifiers"], data
        return f"SUBSURF levels={props['levels']}"

    check("add_modifier SUBSURF with params", t_subsurf)

    def t_bevel():
        data = jdata(tool("add_modifier", {"object": "TestCube", "type": "BEVEL", "params": {"width": 0.15, "segments": 3}}))
        props = data["modifier"]["properties"]
        assert abs(props["width"] - 0.15) < 1e-6 and props["segments"] == 3, props
        assert not data.get("warnings"), data.get("warnings")
        return f"BEVEL width={props['width']}"

    check("add_modifier BEVEL with params", t_bevel)

    def t_bad_modifier():
        out = tool("add_modifier", {"object": "TestCube", "type": "NOT_A_MODIFIER"})
        assert out["is_error"] and "Valid types" in out["text"], out["text"][:200]
        return "friendly error"

    check("add_modifier rejects unknown types with a helpful error", t_bad_modifier)

    # ---- cameras / lights -------------------------------------------------
    def t_camera():
        data = jdata(tool("create_camera", {"name": "E2ECam", "location": [6, -6, 4], "look_at": [0, 0, 1], "lens": 35}))
        assert data["camera"]["is_scene_camera"] is True and data["camera"]["lens"] == 35.0, data
        rot = data["rotation_euler_deg"]
        assert 55 < rot[0] < 75 and abs(rot[1]) < 1e-6 and 35 < rot[2] < 55, rot
        return f"aimed at origin, rot {rot}"

    check("create_camera aims at look_at and becomes scene camera", t_camera)

    def t_lights():
        sun = jdata(tool("add_light", {"type": "SUN", "name": "E2ESun", "rotation": [50, 0, 30], "energy": 3.0}))
        assert sun["light"]["type"] == "SUN" and sun["light"]["energy"] == 3.0, sun
        area = jdata(tool("add_light", {"type": "AREA", "name": "E2EArea", "location": [3, -3, 5], "look_at": [0, 0, 0], "energy": 600, "size": 3}))
        assert area["light"]["type"] == "AREA", area
        return "SUN + AREA created"

    check("add_light SUN and AREA", t_lights)

    # ---- render settings + rendering ---------------------------------------
    def t_render_settings():
        data = jdata(tool("set_render_settings", {"engine": "CYCLES", "resolution_x": 96, "resolution_y": 64, "samples": 2, "world_color": "#223344", "world_strength": 0.4, "film_transparent": False}))
        assert data["engine"] == "CYCLES", data
        assert data["effective_resolution"] == [96, 64], data
        assert data["samples"] == 2, data
        assert data["camera"] == "E2ECam", data
        assert data["world_strength"] == 0.4, data
        return f"{data['effective_resolution']} @ {data['engine']}"

    check("set_render_settings", t_render_settings)

    def t_engine_aliases():
        code = (
            "from shadevane import ops\n"
            "result = {k: ops._resolve_engine(k) for k in ('EEVEE', 'CYCLES', 'WORKBENCH')}\n"
        )
        data = jdata(tool("run_python", {"code": code}))
        assert data["result"]["CYCLES"] == "CYCLES", data
        assert "EEVEE" in data["result"]["EEVEE"], data
        assert "WORKBENCH" in data["result"]["WORKBENCH"], data
        return str(data["result"])

    check("engine aliases resolve against the installed Blender", t_engine_aliases)

    def t_render():
        out_file = work / "render.png"
        data = jdata(tool("render_image", {"filepath": str(out_file), "include_image": True}))
        assert out_file.exists() and out_file.stat().st_size > 1000, data
        assert data["width"] == 96 and data["height"] == 64, data
        assert "base64" not in data, "base64 should be moved into an image block"
        return f"{out_file.name}, {data['size_bytes']} bytes in {data['render_time_s']}s"

    check("render_image writes a PNG and returns an image block", t_render)

    def t_render_overrides_restored():
        out_file = work / "render_override.png"
        data = jdata(tool("render_image", {
            "filepath": str(out_file), "resolution_x": 128, "resolution_y": 80, "samples": 1,
        }))
        assert data["width"] == 128 and data["height"] == 80, data
        assert out_file.exists() and out_file.stat().st_size > 1000, data
        render = jdata(tool("get_scene_info"))["render"]
        assert render["effective_resolution"] == [96, 64], render
        assert render["samples"] == 2 and render["engine"] == "CYCLES", render
        return "override render at 128x80 did not change scene settings"

    check("render_image restores overridden settings", t_render_overrides_restored)

    def t_render_image_block():
        out = tool("render_image", {"filepath": str(work / "render2.png"), "include_image": True})
        assert not out["is_error"], out["text"][:300]
        assert len(out["images"]) == 1 and out["images"][0]["mimeType"] == "image/png", out["images"]
        assert len(out["images"][0]["data"]) > 500, "image data suspiciously small"
        return f"image block {len(out['images'][0]['data'])} b64 chars"

    check("render_image(include_image) returns MCP image content", t_render_image_block)

    def t_render_multiview():
        out = tool("render_multiview", {
            "views": ["front", "top"], "resolution_x": 96, "resolution_y": 64,
            "samples": 4, "include_image": True, "filepath": str(work / "multiview"),
        })
        assert not out["is_error"], out["text"][:400]
        data = jdata(out)
        assert data["count"] == 2 and len(data["views"]) == 2, data
        assert data["camera_restored"] is True, data
        assert len(out["images"]) == 2, f"expected 2 image blocks, got {len(out['images'])}"
        for item in data["views"]:
            assert "base64" not in item, "base64 should be moved into image blocks"
            assert Path(item["filepath"]).exists(), item
        return f"2 angles, {len(out['images'])} image blocks, camera restored"

    check("render_multiview renders several angles with image blocks", t_render_multiview)

    def t_render_multiview_sheet():
        out = tool("render_multiview", {
            "views": ["front", "top"], "resolution_x": 96, "resolution_y": 64, "samples": 4,
            "layout": "sheet", "columns": 2, "include_image": True, "filepath": str(work / "grid"),
        })
        assert not out["is_error"], out["text"][:400]
        data = jdata(out)
        assert data["layout"] == "sheet" and data["count"] == 2, data
        sheet = data["sheet"]
        assert sheet["columns"] == 2 and sheet["rows"] == 1, sheet
        assert sheet["width"] == 2 * 96 and sheet["height"] == 64, sheet
        assert sheet["cell_width"] == 96 and sheet["cell_height"] == 64, sheet
        sheet_path = Path(sheet["filepath"])
        assert sheet_path.exists() and sheet_path.name == "grid_sheet.png", sheet
        assert len(out["images"]) == 1, f"expected 1 sheet image block, got {len(out['images'])}"
        assert "base64" not in data and "base64" not in sheet, "base64 should be moved into an image block"
        for item in data["views"]:
            assert Path(item["filepath"]).exists() and "base64" not in item, item
        # cell_size scales the grid; 3 views over 2 columns -> 2 rows of 48x32 cells
        data2 = jdata(tool("render_multiview", {
            "views": ["front", "top", "three_quarter"], "resolution_x": 96, "resolution_y": 64, "samples": 4,
            "layout": "sheet", "columns": 2, "cell_size": 48, "filepath": str(work / "grid_small"),
        }))
        s2 = data2["sheet"]
        assert s2["columns"] == 2 and s2["rows"] == 2, s2
        assert s2["width"] == 96 and s2["height"] == 64, s2
        assert s2["cell_width"] == 48 and s2["cell_height"] == 32, s2
        # default layout still separate: one image block per view
        out3 = tool("render_multiview", {
            "views": ["front", "top"], "resolution_x": 96, "resolution_y": 64, "samples": 4,
            "include_image": True, "filepath": str(work / "multiview_plain"),
        })
        data3 = jdata(out3)
        assert data3["layout"] == "separate" and "sheet" not in data3, data3.get("layout")
        assert len(out3["images"]) == 2, f"expected 2 image blocks in separate mode, got {len(out3['images'])}"
        err = tool("render_multiview", {"views": ["front"], "layout": "poster"})
        assert err["is_error"] and "layout" in err["text"], err["text"][:200]
        return "sheet 192x64 -> 1 image block; cell_size 48 -> 2x2 of 48x32; separate unchanged"

    check("render_multiview layout='sheet' composites a labelled contact sheet", t_render_multiview_sheet)

    def t_compare_renders():
        before = work / "render.png"             # from t_render (96x64)
        after = work / "multiview_front.png"     # from t_render_multiview (96x64)
        out = tool("compare_renders", {
            "before": str(before), "after": str(after), "labels": ["blocking", "fixed"],
            "include_image": True, "filepath": str(work / "compare.png"),
        })
        assert not out["is_error"], out["text"][:400]
        data = jdata(out)
        assert Path(data["filepath"]) == work / "compare.png" and Path(data["filepath"]).exists(), data
        assert data["cell_width"] == 96 and data["cell_height"] == 64, data
        assert data["width"] == 96 * 2 + data["gap"], data
        assert data["height"] == data["label_bar_height"] + 64, data
        assert data["labels"] == ["blocking", "fixed"], data
        assert len(out["images"]) == 1, f"expected 1 comparison image block, got {len(out['images'])}"
        assert "base64" not in data, "base64 should be moved into an image block"
        data2 = jdata(tool("compare_renders", {
            "before": str(before), "after": str(after), "cell_size": 48,
            "filepath": str(work / "compare_small.png"),
        }))
        assert data2["cell_width"] == 48 and data2["cell_height"] == 32, data2
        assert data2["labels"] == ["BEFORE", "AFTER"], data2
        assert data2["width"] == 48 * 2 + data2["gap"], data2
        err = tool("compare_renders", {"before": str(work / "nope.png"), "after": str(after)})
        assert err["is_error"] and "not found" in err["text"].lower(), err["text"][:300]
        return "labelled side-by-side, 1 image block, cell_size 48 -> 48x32 sides, clear missing-file error"

    check("compare_renders builds a labelled before/after image", t_compare_renders)

    def t_keyframe_location():
        data = jdata(tool("keyframe_object", {
            "name": "TestCube", "frame": 1, "channel": "location",
            "value": [0, 0, 2], "interpolation": "LINEAR",
        }))
        assert data["channel"] == "location" and data["keyframes"] == [1], data
        data = jdata(tool("keyframe_object", {
            "name": "TestCube", "frame": 25, "channel": "location", "value": [0, 0, 4],
        }))
        assert data["keyframes"] == [1, 25], data
        assert data["interpolation"] == "BEZIER", data
        code = (
            "ob = bpy.data.objects['TestCube']\n"
            "ad = ob.animation_data\n"
            "act = ad.action if ad else None\n"
            "curves = []\n"
            "if act:\n"
            "    try:\n"
            "        curves = list(act.fcurves)\n"
            "    except Exception:\n"
            "        curves = []\n"
            "    if not curves:\n"
            "        for layer in getattr(act, 'layers', []):\n"
            "            for strip in getattr(layer, 'strips', []):\n"
            "                for bag in getattr(strip, 'channelbags', []):\n"
            "                    curves.extend(bag.fcurves)\n"
            "loc = [fc for fc in curves if fc.data_path == 'location']\n"
            "scene = bpy.context.scene\n"
            "scene.frame_set(13)\n"
            "mid = [round(v, 3) for v in bpy.data.objects['TestCube'].location]\n"
            "scene.frame_set(1)\n"
            "result = {'paths': sorted({fc.data_path for fc in curves}),\n"
            "          'frames': sorted({int(round(kp.co.x)) for fc in loc for kp in fc.keyframe_points}),\n"
            "          'interp': sorted({kp.interpolation for fc in loc for kp in fc.keyframe_points}),\n"
            "          'mid': mid}\n"
        )
        data = jdata(tool("run_python", {"code": code}))["result"]
        assert "location" in data["paths"], data
        assert data["frames"] == [1, 25], data
        assert data["interp"] == ["BEZIER", "LINEAR"], data
        assert abs(data["mid"][2] - 3.0) < 1e-2, f"frame 13 should sit midway between 2 and 4: {data['mid']}"
        return f"keys at {data['frames']}, mid z={data['mid'][2]}"

    check("keyframe_object keys location and interpolates between keys", t_keyframe_location)

    def t_keyframe_rotation_delete():
        data = jdata(tool("keyframe_object", {
            "name": "TestCube", "frame": 1, "channel": "rotation_euler", "value": 0, "interpolation": "LINEAR",
        }))
        assert data["value_deg"] == [0.0, 0.0, 0.0], data
        data = jdata(tool("keyframe_object", {
            "name": "TestCube", "frame": 11, "channel": "rotation_euler", "value": 90,
        }))
        assert data["keyframes"] == [1, 11] and abs(data["value_deg"][2] - 90.0) < 1e-3, data
        code = (
            "scene = bpy.context.scene\n"
            "scene.frame_set(11)\n"
            "deg = round(math.degrees(bpy.data.objects['TestCube'].rotation_euler.z), 2)\n"
            "scene.frame_set(1)\n"
            "result = deg\n"
        )
        deg = jdata(tool("run_python", {"code": code}))["result"]
        assert abs(deg - 90.0) < 0.05, deg
        # scale accepts a single uniform number
        data = jdata(tool("keyframe_object", {
            "name": "TestCube", "frame": 5, "channel": "scale", "value": 1.5,
        }))
        assert data["value"] == [1.5, 1.5, 1.5], data
        deleted = jdata(tool("keyframe_object", {
            "name": "TestCube", "frame": 11, "channel": "rotation_euler", "delete": True,
        }))
        assert deleted["keyframes"] == [1] and deleted["deleted_frame"] == 11, deleted
        out = tool("keyframe_object", {"name": "TestCube", "frame": 99, "channel": "rotation_euler", "delete": True})
        assert out["is_error"] and "No rotation_euler keyframe at frame 99" in out["text"], out["text"][:300]
        # clean up so later checks see a static, un-keyframed cube
        for channel, frame in (("location", 1), ("location", 25), ("rotation_euler", 1), ("scale", 5)):
            jdata(tool("keyframe_object", {"name": "TestCube", "frame": frame, "channel": channel, "delete": True}))
        jdata(tool("modify_object", {"name": "TestCube", "location": [0, 0, 2], "rotation": [0, 0, 45], "scale": 2}))
        jdata(tool("set_render_settings", {"frame_current": 1}))
        return "90 deg about Z at frame 11, scale 1.5 uniform, keys deleted cleanly"

    check("keyframe_object keys rotation in degrees, scale and deletes keys", t_keyframe_rotation_delete)

    def t_render_turntable():
        before = jdata(tool("get_scene_info"))["render"]
        out_file = work / "turntable.mp4"
        out = tool("render_turntable", {
            "frames": 4, "fps": 8, "resolution_x": 64, "resolution_y": 40, "samples": 1,
            "filepath": str(out_file), "include_image": True, "timeout": 300,
        }, timeout=320)
        assert not out["is_error"], out["text"][:500]
        data = jdata(out)
        assert Path(data["filepath"]) == out_file, f"expected exact output path {out_file}, got {data['filepath']}"
        assert out_file.exists() and out_file.stat().st_size > 500, data
        assert data["frames"] == 4 and data["fps"] == 8, data
        assert data["width"] == 64 and data["height"] == 40, data
        assert data["camera_restored"] is True, data
        assert len(out["images"]) == 1, f"expected 1 poster image block, got {len(out['images'])}"
        assert "base64" not in data and "base64" not in data.get("poster", {}), "base64 should be moved into an image block"
        assert Path(data["poster"]["filepath"]).exists(), data.get("poster")
        after = jdata(tool("get_scene_info"))["render"]
        for field in ("effective_resolution", "samples", "engine", "camera", "output_format",
                      "frame_range", "fps", "film_transparent"):
            assert after[field] == before[field], f"{field} not restored: {before[field]!r} -> {after[field]!r}"
        info = jdata(tool("get_scene_info"))
        names = {o["name"] for o in info["objects"]}
        assert not any("ShadevaneTurntable" in n for n in names), f"turntable rig left behind: {names}"
        return f"{data['size_bytes']}B mp4, {data['frames']} frames @ {data['fps']} fps, settings restored"

    check("render_turntable renders an MP4 orbit and restores the scene", t_render_turntable)

    def t_turntable_bad_params():
        out = tool("render_turntable", {"angle": 0})
        assert out["is_error"] and "angle" in out["text"], out["text"][:300]
        out = tool("render_turntable", {"elevation": 95})
        assert out["is_error"] and "elevation" in out["text"], out["text"][:300]
        return "rejects zero angle and out-of-range elevation"

    check("render_turntable validates parameters", t_turntable_bad_params)

    def t_screenshot_background():
        out = tool("get_viewport_screenshot", {})
        assert out["is_error"] and "render_image" in out["text"] and "GUI" in out["text"], out["text"][:300]
        return "explains GUI requirement in background mode"

    check("get_viewport_screenshot degrades gracefully in background mode", t_screenshot_background)

    # ---- run_python -------------------------------------------------------
    def t_python():
        data = jdata(tool("run_python", {"code": "print('hello from blender')\nresult = {'verts': len(bpy.data.objects['TestCube'].data.vertices), 'count': len(bpy.data.objects)}"}))
        assert "hello from blender" in data["stdout"], data
        assert data["result"]["verts"] == 8 and data["result"]["count"] >= 7, data
        return f"stdout captured, {data['result']['count']} objects visible"

    check("run_python captures stdout and returns `result`", t_python)

    def t_python_error():
        out = tool("run_python", {"code": "x = 1 / 0"})
        assert out["is_error"] and "ZeroDivisionError" in out["text"], out["text"][:300]
        return "ZeroDivisionError surfaced"

    check("run_python reports exceptions to the agent", t_python_error)

    def t_python_exit():
        out = tool("run_python", {"code": "import sys; sys.exit(3)"})
        assert out["is_error"] and "sys.exit" in out["text"], out["text"][:300]
        # Blender must still be alive afterwards
        assert jdata(tool("ping"))["pong"] is True
        return "sys.exit blocked, Blender still alive"

    check("run_python survives sys.exit", t_python_exit)

    def t_python_custom_mesh():
        code = (
            "import bmesh\n"
            "me = bpy.data.meshes.new('DiamondMesh')\n"
            "bm = bmesh.new()\n"
            "bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=0.8, radius2=0.0, depth=1.6)\n"
            "bm.to_mesh(me); bm.free()\n"
            "ob = bpy.data.objects.new('Diamond', me)\n"
            "bpy.context.scene.collection.objects.link(ob)\n"
            "ob.location = (0, 0, 3)\n"
            "result = {'verts': len(me.vertices), 'faces': len(me.polygons)}\n"
        )
        data = jdata(tool("run_python", {"code": code}))
        assert data["result"]["verts"] == 7 and data["result"]["faces"] == 7, data
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        diamond = next(o for o in info["objects"] if o["name"] == "Diamond")
        assert diamond["mesh"]["vertices"] == 7, diamond["mesh"]
        return "bmesh cone created via run_python"

    check("run_python builds a custom bmesh mesh", t_python_custom_mesh)

    # ---- export / import / save ------------------------------------------
    def t_exports():
        sizes = {}
        for fmt in ("glb", "obj", "fbx", "stl"):
            target = work / f"export.{fmt}"
            data = jdata(tool("export_scene", {"filepath": str(target), "format": fmt}))
            assert target.exists() and target.stat().st_size > 200, (fmt, data)
            sizes[fmt] = data["size_bytes"]
        return " ".join(f"{k}:{v}B" for k, v in sizes.items())

    check("export_scene glb / obj / fbx / stl", t_exports)

    def t_export_relative():
        data = jdata(tool("export_scene", {"filepath": "e2e_relative_export.glb"}))
        p = Path(data["filepath"])
        assert p.is_absolute() and p.exists() and p.parent.name == "shadevane", data
        assert p.suffix == ".glb", data
        p.unlink(missing_ok=True)
        return "relative path resolved into output folder"

    check("export_scene relative path goes to the output folder", t_export_relative)

    def t_import():
        before = jdata(tool("get_scene_info"))["object_count"]
        data = jdata(tool("import_scene", {"filepath": str(work / "export.glb")}))
        assert data["count"] >= 1, data
        after = jdata(tool("get_scene_info"))["object_count"]
        assert after == before + data["count"], (before, after, data)
        jdata(tool("delete_objects", {"names": data["imported"]}))
        return f"imported {data['count']} objects"

    check("import_scene glb round-trip", t_import)

    def t_save():
        target = work / "e2e_scene.blend"
        data = jdata(tool("save_blend", {"filepath": str(target)}))
        assert target.exists() and target.stat().st_size > 1000, data
        assert Path(data["filepath"]).resolve() == target.resolve(), data
        return f"{target.name} ({target.stat().st_size} bytes)"

    check("save_blend writes the file", t_save)

    # ---- visual feedback & project safety ---------------------------------
    def t_create_checkpoint():
        target = work / "before_delete.blend"
        data = jdata(tool("create_checkpoint", {"name": "before_delete", "filepath": str(target)}))
        assert data["name"] == "before_delete", data
        assert Path(data["filepath"]).resolve() == target.resolve(), data
        assert target.exists() and target.stat().st_size > 1000, data
        assert data["size_bytes"] == target.stat().st_size, data
        assert "copy" in data["note"].lower(), data
        assert Path(data["current_file"]).resolve() == (work / "e2e_scene.blend").resolve(), data
        return f"{target.name} ({data['size_bytes']} bytes, open file unchanged)"

    check("create_checkpoint saves a .blend copy", t_create_checkpoint)

    def t_list_checkpoints():
        data = jdata(tool("list_checkpoints"))
        assert data["count"] >= 1, data
        first = data["checkpoints"][0]
        assert first["name"] == "before_delete" and first["exists"] is True, data
        assert first["size_bytes"] > 1000, data
        return f"{data['count']} checkpoint(s), latest exists"

    check("list_checkpoints reports session snapshots", t_list_checkpoints)

    def t_request_history():
        data = jdata(tool("get_request_history", {"limit": 100}))
        assert data["count"] >= 10 and data["total_served"] >= data["count"], data
        methods = {item["method"] for item in data["history"]}
        assert "create_primitive" in methods, methods
        assert "render_multiview" not in methods and "ping" not in methods, methods
        for item in data["history"]:
            assert set(item) == {"method", "ok", "timestamp", "error", "request_id"}, item
            assert isinstance(item["ok"], bool) and isinstance(item["timestamp"], (int, float)), item
        return f"{data['count']} mutating calls recorded with request_id, read-only excluded"

    check("get_request_history audits mutating calls", t_request_history)

    # ---- request IDs, idempotency and status -------------------------------
    def t_request_id_schema():
        res = mcp.request("tools/list")["result"]["tools"]
        assert len(res) == 38, f"expected 38 tools, got {len(res)}"
        by = {t["name"]: t for t in res}
        for mutating in ("create_primitive", "delete_objects", "run_python", "render_image",
                         "add_geo_nodes", "edit_material_nodes", "apply_pbr_material", "get_request_status"):
            assert "request_id" in by[mutating]["inputSchema"]["properties"], mutating
        for ro in ("get_scene_info", "get_blender_capabilities", "ping", "list_checkpoints",
                   "get_request_history", "render_multiview", "render_turntable",
                   "compare_renders", "validate_scene"):
            assert "request_id" not in by[ro]["inputSchema"]["properties"], ro
        return "38 tools; request_id on mutating tools only"

    check("request_id is exposed on mutating tools only", t_request_id_schema)

    def t_request_id_idempotency():
        rid = "e2e-idem-create"
        before = jdata(tool("get_scene_info"))["object_count"]
        args = {"type": "cube", "name": "IdemCube", "location": [7, 7, 1], "request_id": rid}
        first = jdata(tool("create_primitive", args))
        second = jdata(tool("create_primitive", args))
        assert first == second, (first, second)
        after = jdata(tool("get_scene_info"))["object_count"]
        assert after == before + 1, (before, after)
        st = jdata(tool("get_request_status", {"request_id": rid}))
        assert st["status"] == "done" and st["ok"] is True and st["replay_count"] == 1, st
        assert st["method"] == "create_primitive" and st["result_summary"].get("name") == "IdemCube", st
        assert st["created_at"] <= st["started_at"] <= st["finished_at"], st
        hist = jdata(tool("get_request_history", {"limit": 100}))["history"]
        matches = [h for h in hist if h["request_id"] == rid]
        assert len(matches) == 1 and matches[0]["ok"] is True, matches
        assert set(matches[0]) == {"method", "ok", "timestamp", "error", "request_id"}, matches[0]
        # Reusing an id with different arguments is rejected, not replayed blindly.
        out = tool("create_primitive", {"type": "cube", "name": "OtherCube", "request_id": rid})
        assert out["is_error"] and "already used for a different call" in out["text"], out["text"][:300]
        jdata(tool("delete_objects", {"names": ["IdemCube"]}))
        return "duplicate id replayed without double-executing; mismatch rejected; status=done"

    check("request_id makes mutating calls idempotent", t_request_id_idempotency)

    def t_request_status_transitions():
        rid = "e2e-status-sleep"
        box = {}

        def _post():
            box["resp"] = _http(
                "POST", base + "/rpc",
                {"method": "run_python",
                 "params": {"code": "import time\ntime.sleep(0.7)\nresult = 'slept'"},
                 "request_id": rid, "timeout": 60},
                headers={"X-Bridge-Token": discovery["token"]}, timeout=60,
            )

        th = threading.Thread(target=_post, daemon=True)
        th.start()
        seen = []
        deadline = time.time() + 12
        while time.time() < deadline:
            out = tool("get_request_status", {"request_id": rid})
            # The background POST may not have reached the bridge yet.
            if out["is_error"] and "Unknown request_id" in out["text"]:
                time.sleep(0.02)
                continue
            st = jdata(out)
            seen.append(st["status"])
            if st["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.05)
        th.join(timeout=20)
        assert box.get("resp", (0, {}))[0] == 200, box
        assert seen[-1] == "done", seen
        assert any(s in ("queued", "running") for s in seen), f"never observed in-flight status: {seen}"
        st = jdata(tool("get_request_status", {"request_id": rid}))
        assert st["status"] == "done" and st["started_at"] and st["finished_at"], st
        assert st["result_summary"].get("result") == "slept", st
        return f"observed {' -> '.join(dict.fromkeys(seen))}; result_summary captured"

    check("get_request_status observes queued/running -> done", t_request_status_transitions)

    def t_request_status_unknown():
        out = tool("get_request_status", {"request_id": "never-used-id"})
        assert out["is_error"] and "Unknown request_id" in out["text"], out["text"][:300]
        out = tool("get_request_status", {})
        assert out["is_error"] and "Provide 'request_id'" in out["text"], out["text"][:300]
        status, data = _http("POST", base + "/rpc", {"method": "ping", "params": {}, "request_id": "   "},
                             headers={"X-Bridge-Token": discovery["token"]})
        assert status == 400 and "request_id" in data["error"]["message"], (status, data)
        return "unknown id, missing id and blank id all rejected cleanly"

    check("get_request_status rejects unknown and invalid ids", t_request_status_unknown)

    # ---- quality tools ----------------------------------------------------
    def t_validate_scene():
        data = jdata(tool("validate_scene", {"include_bounds": False}))
        assert data["checked_objects"] >= 3 and data["ground_z"] is not None, data
        assert isinstance(data["issues"], list) and isinstance(data["ok_to_render"], bool), data
        for issue in data["issues"]:
            assert "type" in issue and "hint" in issue, issue
        return f"{data['checked_objects']} meshes, {data['issue_count']} issues"

    check("validate_scene audits visible meshes", t_validate_scene)

    def t_validate_floating():
        jdata(tool("create_primitive", {"type": "cube", "name": "FloatingProbe",
                                        "location": [8, 8, 2.5], "size": 0.4}))
        data = jdata(tool("validate_scene"))
        hits = [i for i in data["issues"] if i["type"] == "floating" and i["object"] == "FloatingProbe"]
        assert hits and hits[0]["gap"] > 1.0, data["issues"][:10]
        jdata(tool("delete_objects", {"names": ["FloatingProbe"]}))
        return f"floating object flagged, gap {hits[0]['gap']} m"

    check("validate_scene detects floating objects", t_validate_floating)

    def t_scatter_objects():
        jdata(tool("create_primitive", {"type": "plane", "name": "ScatterGround", "size": 20}))
        data = jdata(tool("scatter_objects", {
            "source": "ico_sphere", "count": 6, "seed": 7, "surface": "ScatterGround",
            "area": [-4, 4, -4, 4], "min_distance": 1.0,
            "name_prefix": "Pebble_", "scale_min": 0.2, "scale_max": 0.4,
        }))
        assert data["count"] == 6 and len(data["objects"]) == 6, data
        assert all(abs(p[2]) < 0.001 for p in data["positions"]), data["positions"]
        again = jdata(tool("scatter_objects", {
            "source": "ico_sphere", "count": 2, "seed": 7, "surface": "ScatterGround",
            "area": [-4, 4, -4, 4], "min_distance": 1.0,
        }))
        assert again["positions"][0] == data["positions"][0], (again["positions"][0], data["positions"][0])
        jdata(tool("delete_objects", {"names": data["objects"] + again["objects"] + ["ScatterGround"]}))
        return "6 surface-snapped seeded instances, deterministic"

    check("scatter_objects places seeded surface-snapped instances", t_scatter_objects)

    def t_build_material():
        data = jdata(tool("build_material", {
            "name": "Mat_WeatheredWood", "preset": "weathered_wood",
            "noise_scale": 12, "dirt": 0.4, "assign_to": "TestCube",
        }))
        assert data["preset"] == "weathered_wood" and data["node_count"] >= 8, data
        assert data["assigned"] == ["TestCube"], data
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        cube = next(o for o in info["objects"] if o["name"] == "TestCube")
        assert "Mat_WeatheredWood" in cube["materials"], cube
        for preset in ("brick", "cracked_plaster"):
            assert jdata(tool("build_material", {"name": f"Mat_{preset}", "preset": preset}))["use_nodes"]
        return f"{data['node_count']} shader nodes, 3 presets built"

    check("build_material creates procedural presets and assigns", t_build_material)

    def t_set_atmosphere():
        data = jdata(tool("set_atmosphere", {"preset": "abandoned", "fog_density": 0.01, "exposure": -0.2}))
        assert data["preset"] == "abandoned" and data["sun"]["name"] == "ShadevaneAtmosSun", data
        assert data["fog"]["enabled"] is True and data["fog"]["density"] == 0.01, data
        assert data["exposure"] == -0.2, data
        again = jdata(tool("set_atmosphere", {"preset": "dusk", "create_fog": False}))
        assert again["preset"] == "dusk" and again["fog"]["enabled"] is False, again
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        suns = [o for o in info["objects"] if o["name"] == "ShadevaneAtmosSun"]
        assert len(suns) == 1, "duplicate atmosphere sun created"
        return "abandoned + dusk presets, single sun, haze toggled off"

    check("set_atmosphere applies mood presets and haze", t_set_atmosphere)

    # ---- Geometry Nodes presets & material recipes ------------------------
    jdata(tool("create_primitive", {"type": "plane", "name": "GNPlane", "location": [-8, 0, 0], "size": 4}))
    jdata(tool("create_primitive", {"type": "cube", "name": "GNSource", "location": [-8, 3, 0], "size": 0.2}))
    jdata(tool("run_python", {"code": (
        "import bpy\n"
        "cu = bpy.data.curves.new('GNCurveData', 'CURVE')\n"
        "cu.dimensions = '3D'\n"
        "sp = cu.splines.new('POLY')\n"
        "sp.points.add(3)\n"
        "for i, p in enumerate(sp.points):\n"
        "    p.co = (i, 0.0, 0.0, 1.0)\n"
        "ob = bpy.data.objects.new('GNCurve', cu)\n"
        "bpy.context.collection.objects.link(ob)\n"
        "result = ob.name\n"
    )}))

    def _gn_visible(obj_name, preset):
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        ob = next((o for o in info["objects"] if o["name"] == obj_name), None)
        assert ob is not None, f"{obj_name} missing from scene"
        mods = [m for m in ob.get("modifiers", []) if m["type"] == "NODES"]
        assert mods, f"no NODES modifier on {obj_name}: {ob.get('modifiers')}"
        matches = [m for m in mods if m.get("node_group") == f"Shadevane_{preset}_{obj_name}"]
        assert matches, mods
        return matches[0]

    def t_gn_scatter_on_faces():
        data = jdata(tool("add_geo_nodes", {
            "object": "GNPlane", "preset": "scatter_on_faces",
            "density": 12.0, "distance": 0.4, "size": 0.08, "seed": 7, "realize": True,
        }))
        assert data["preset"] == "scatter_on_faces" and data["node_count"] >= 6, data
        assert data["realize"] is True and data["source"] is None, data
        assert _gn_visible("GNPlane", "scatter_on_faces")["name"] == "ShadevaneGN_scatter_on_faces"
        again = jdata(tool("add_geo_nodes", {"object": "GNPlane", "preset": "scatter_on_faces"}))
        assert again["modifier"] == "ShadevaneGN_scatter_on_faces", again
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        ob = next(o for o in info["objects"] if o["name"] == "GNPlane")
        assert len([m for m in ob["modifiers"] if m["type"] == "NODES"]) == 1, "preset duplicated modifier"
        return f"{data['node_count']} nodes, replaceable modifier"

    check("add_geo_nodes scatter_on_faces creates modifier visible in get_scene_info", t_gn_scatter_on_faces)

    def t_gn_array_along_curve():
        data = jdata(tool("add_geo_nodes", {
            "object": "GNCurve", "preset": "array_along_curve", "count": 6, "size": 0.05,
        }))
        assert data["preset"] == "array_along_curve" and data["node_count"] >= 6, data
        assert _gn_visible("GNCurve", "array_along_curve")["name"] == "ShadevaneGN_array_along_curve"
        fallback = jdata(tool("add_geo_nodes", {
            "object": "GNPlane", "preset": "array_along_curve", "count": 4, "length": 2.0,
            "name": "ShadevaneGN_MeshCurve",
        }))
        assert fallback["modifier"] == "ShadevaneGN_MeshCurve", fallback
        return f"{data['node_count']} nodes on curve + mesh fallback"

    check("add_geo_nodes array_along_curve works on curves and meshes", t_gn_array_along_curve)

    def t_gn_instance_points():
        data = jdata(tool("add_geo_nodes", {
            "object": "GNPlane", "preset": "instance_points", "source": "GNSource",
        }))
        assert data["preset"] == "instance_points" and data["source"] == "GNSource", data
        assert data["node_count"] >= 5, data
        assert _gn_visible("GNPlane", "instance_points")["name"] == "ShadevaneGN_instance_points"
        return f"{data['node_count']} nodes, source=GNSource"

    check("add_geo_nodes instance_points uses an existing source object", t_gn_instance_points)

    def t_gn_grid_array():
        data = jdata(tool("add_geo_nodes", {
            "object": "GNPlane", "preset": "grid_array", "count_x": 3, "count_y": 2, "spacing": 0.5,
        }))
        assert data["preset"] == "grid_array" and data["params"]["count_x"] == 3, data
        assert data["node_count"] >= 5, data
        assert _gn_visible("GNPlane", "grid_array")["name"] == "ShadevaneGN_grid_array"
        return f"{data['node_count']} nodes, 3x2 grid"

    check("add_geo_nodes grid_array creates modifier visible in get_scene_info", t_gn_grid_array)

    def t_gn_errors():
        bad = tool("add_geo_nodes", {"object": "GNPlane", "preset": "no_such_preset"})
        assert bad["is_error"] and "Unknown Geometry Nodes preset" in bad["text"], bad["text"][:300]
        bad_type = tool("add_geo_nodes", {"object": "E2ESun", "preset": "instance_points"})
        assert bad_type["is_error"] and "MESH or CURVE" in bad_type["text"], bad_type["text"][:300]
        bad_source = tool("add_geo_nodes", {"object": "GNPlane", "preset": "instance_points", "source": "E2ESun"})
        assert bad_source["is_error"] and "must be a MESH" in bad_source["text"], bad_source["text"][:300]
        return "preset, object-type and source validation"

    check("add_geo_nodes validates preset and object types", t_gn_errors)

    def t_material_triplanar():
        data = jdata(tool("edit_material_nodes", {
            "material": "Mat_Triplanar", "recipe": "triplanar_mapping",
            "color_a": "#223344", "color_b": "#ccaa77", "scale": 6.0, "assign_to": "TestCube",
        }))
        assert data["recipe"] == "triplanar_mapping" and data["node_count"] >= 15, data
        assert data["assigned"] == ["TestCube"], data
        info = jdata(tool("get_scene_info", {"detail": "full"}))
        cube = next(o for o in info["objects"] if o["name"] == "TestCube")
        assert "Mat_Triplanar" in cube["materials"], cube
        return f"{data['node_count']} shader nodes, assigned to TestCube"

    check("edit_material_nodes triplanar_mapping builds a full graph", t_material_triplanar)

    def t_material_gradient():
        data = jdata(tool("edit_material_nodes", {
            "material": "Mat_Gradient", "recipe": "gradient_ramp",
            "color_a": "#112233", "color_b": "#ffcc00", "axis": "Y",
        }))
        assert data["recipe"] == "gradient_ramp" and data["node_count"] >= 5, data
        assert data["assigned"] == [], data
        return f"{data['node_count']} shader nodes"

    check("edit_material_nodes gradient_ramp builds a full graph", t_material_gradient)

    def t_material_emissive():
        data = jdata(tool("edit_material_nodes", {
            "material": "Mat_Emissive", "recipe": "emissive_mask",
            "color_a": "#101010", "color_b": "#ff5500", "strength": 3.0, "threshold": 0.5,
            "assign_to": ["GNPlane", "GNSource"],
        }))
        assert data["recipe"] == "emissive_mask" and data["node_count"] >= 6, data
        assert set(data["assigned"]) == {"GNPlane", "GNSource"}, data
        bad = tool("edit_material_nodes", {"material": "Mat_X", "recipe": "nope"})
        assert bad["is_error"] and "Unknown material recipe" in bad["text"], bad["text"][:300]
        bad_axis = tool("edit_material_nodes", {"material": "Mat_X", "recipe": "gradient_ramp", "axis": "W"})
        assert bad_axis["is_error"] and "axis" in bad_axis["text"], bad_axis["text"][:300]
        return f"{data['node_count']} shader nodes, multi-object assignment + validation"

    check("edit_material_nodes emissive_mask builds a graph and validates inputs", t_material_emissive)

    # ---- PBR materials (roughness maps, normal maps, displacement) ---------
    def t_material_pbr_surface():
        data = jdata(tool("edit_material_nodes", {
            "material": "Mat_PBRSurface", "recipe": "pbr_surface",
            "color_a": "#5f5b52", "color_b": "#9a9384", "scale": 6.0,
            "roughness": 0.72, "strength": 1.5, "displacement": 0.06,
            "assign_to": ["PBRBlock"],
        }))
        assert data["recipe"] == "pbr_surface" and data["node_count"] >= 10, data
        assert data["displacement"]["scale"] == 0.06 and data["displacement"]["method"] == "BOTH", data
        assert data["assigned"] == ["PBRBlock"], data
        links = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "nt = bpy.data.materials['Mat_PBRSurface'].node_tree\n"
            "bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')\n"
            "out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')\n"
            "result = {'roughness': bsdf.inputs['Roughness'].is_linked,\n"
            "          'normal': bsdf.inputs['Normal'].is_linked,\n"
            "          'base_color': bsdf.inputs['Base Color'].is_linked,\n"
            "          'displacement': out.inputs['Displacement'].is_linked,\n"
            "          'types': sorted({n.type for n in nt.nodes})}\n"
        )}))["result"]
        assert links["roughness"] and links["normal"] and links["base_color"], links
        assert links["displacement"] and "BUMP" in links["types"] and "DISPLACEMENT" in links["types"], links
        return f"{data['node_count']} nodes; roughness/normal/displacement wired"

    jdata(tool("create_primitive", {"type": "cube", "name": "PBRBlock", "location": [15, 0, 0], "size": 1.0}))
    check("edit_material_nodes pbr_surface builds roughness, normal and displacement", t_material_pbr_surface)

    tex_dir = Path(tempfile.gettempdir()) / "shadevane_pbr_e2e"
    tex_dir.mkdir(parents=True, exist_ok=True)
    tex = {
        "base_color": _write_test_png(tex_dir / "albedo.png", (140, 110, 80)),
        "roughness": _write_test_png(tex_dir / "rough.png", (180, 180, 180)),
        "normal": _write_test_png(tex_dir / "normal.png", (128, 128, 255)),
        "ao": _write_test_png(tex_dir / "ao.png", (200, 200, 200)),
        "displacement": _write_test_png(tex_dir / "height.png", (90, 90, 90)),
    }

    def t_apply_pbr_material():
        data = jdata(tool("apply_pbr_material", dict(
            {"name": "Mat_PBRTexture", "uv_scale": 2.0, "normal_strength": 0.8,
             "ao_strength": 0.45, "displacement_scale": 0.03, "assign_to": ["PBRBlock"]},
            **tex,
        )))
        assert set(data["maps"]) == set(tex), data
        assert data["uv_scale"] == 2.0 and data["normal_strength"] == 0.8, data
        assert data["displacement"]["scale"] == 0.03 and data["assigned"] == ["PBRBlock"], data
        graph = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "mat = bpy.data.materials['Mat_PBRTexture']\n"
            "nt = mat.node_tree\n"
            "bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')\n"
            "out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')\n"
            "colors = {n.image.name: n.image.colorspace_settings.name for n in nt.nodes\n"
            "          if n.type == 'TEX_IMAGE' and n.image}\n"
            "result = {'colors': colors,\n"
            "          'roughness': bsdf.inputs['Roughness'].is_linked,\n"
            "          'metallic': bsdf.inputs['Metallic'].is_linked,\n"
            "          'normal': bsdf.inputs['Normal'].is_linked,\n"
            "          'base_color': bsdf.inputs['Base Color'].is_linked,\n"
            "          'displacement': out.inputs['Displacement'].is_linked,\n"
            "          'types': sorted({n.type for n in nt.nodes})}\n"
        )}))["result"]
        assert graph["colors"].get("albedo.png") == "sRGB", graph
        assert all(v == "Non-Color" for k, v in graph["colors"].items() if k != "albedo.png"), graph
        assert graph["base_color"] and graph["roughness"] and graph["normal"], graph
        assert graph["displacement"] and "NORMAL_MAP" in graph["types"], graph
        return f"{len(data['maps'])} maps, Non-Color data, normal+displacement"

    check("apply_pbr_material wires albedo, roughness, normal, AO and displacement", t_apply_pbr_material)

    def t_apply_pbr_arm_displacement():
        arm = _write_test_png(tex_dir / "arm.png", (220, 120, 0))
        data = jdata(tool("apply_pbr_material", {
            "name": "Mat_PBRARM", "base_color": tex["base_color"], "arm": arm,
            "displacement": tex["displacement"], "displacement_scale": -0.02,
            "true_displacement": True,
        }))
        assert set(data["maps"]) == {"base_color", "arm", "displacement"}, data
        assert data["displacement"]["true_displacement"] is True, data
        assert data["displacement"]["method"] == "BOTH", data
        graph = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "nt = bpy.data.materials['Mat_PBRARM'].node_tree\n"
            "bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')\n"
            "result = {'roughness': bsdf.inputs['Roughness'].is_linked,\n"
            "          'metallic': bsdf.inputs['Metallic'].is_linked,\n"
            "          'separate': any(n.type == 'SEPARATE_COLOR' for n in nt.nodes),\n"
            "          'bump': any(n.type == 'BUMP' for n in nt.nodes)}\n"
        )}))["result"]
        assert graph["roughness"] and graph["metallic"] and graph["separate"] and graph["bump"], graph
        return "packed ARM split + true displacement (BOTH)"

    check("apply_pbr_material supports packed ARM maps and true displacement", t_apply_pbr_arm_displacement)

    def t_apply_pbr_errors():
        empty = tool("apply_pbr_material", {"name": "Mat_NoMaps"})
        assert empty["is_error"] and "at least one texture path" in empty["text"], empty["text"][:300]
        missing = tool("apply_pbr_material", {"name": "Mat_Missing", "normal": str(tex_dir / "nope.png")})
        assert missing["is_error"] and "not found" in missing["text"], missing["text"][:300]
        return "rejects empty and missing-map requests"

    check("apply_pbr_material validates texture paths", t_apply_pbr_errors)

    # ---- game-dev helpers -------------------------------------------------
    def t_optimize_mesh():
        jdata(tool("create_primitive", {"type": "ico_sphere", "name": "GameSphere",
                                        "subdivisions": 4, "radius": 1.0, "location": [9, 0, 0]}))
        data = jdata(tool("optimize_mesh", {"object": "GameSphere", "target_triangles": 320, "lod_count": 2}))
        assert data["triangles_before"] > 1000, data
        assert 0 < data["triangles_after"] <= 320, data
        assert len(data["lods"]) == 2, data
        assert data["lods"][0]["triangles"] >= data["lods"][1]["triangles"], data["lods"]
        flags = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "result = {o.name: (o.get('shadevane_lod'), o.get('shadevane_lod_base'), o.hide_render)\n"
            "           for o in bpy.data.objects if o.get('shadevane_lod') is not None}\n"
        )}))["result"]
        assert flags["GameSphere_LOD1"] == [1, "GameSphere", True], flags
        assert flags["GameSphere_LOD2"] == [2, "GameSphere", True], flags
        orig = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "result = sum(len(p.vertices) - 2 for p in bpy.data.objects['GameSphere'].data.polygons)\n"
        )}))["result"]
        copy = jdata(tool("optimize_mesh", {"object": "GameSphere", "ratio": 0.5, "keep_original": True}))
        assert copy["object"] == "GameSphere_OPT" and copy["triangles_before"] == orig, copy
        jdata(tool("delete_objects", {"names": ["GameSphere", "GameSphere_OPT",
                                                "GameSphere_LOD1", "GameSphere_LOD2"]}))
        return f"{data['triangles_before']} -> {data['triangles_after']} tris + 2 LODs"

    check("optimize_mesh decimates to budget and generates LODs", t_optimize_mesh)

    def t_create_collision_mesh():
        jdata(tool("create_primitive", {"type": "monkey", "name": "GameProp",
                                        "location": [11, 0, 0], "size": 1.5}))
        created = []
        for shape in ("CONVEX_HULL", "BOX", "MESH_COPY"):
            d = jdata(tool("create_collision_mesh", {"object": "GameProp", "shape": shape}))
            assert d["shape"] == shape and d["collision_flag"] == shape and d["triangles"] > 0, d
            assert d["hide_render"] is True, d
            created.append(d["object"])
        flags = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "result = {o.name: (o.get('shadevane_collision'), o.get('shadevane_collision_source'))\n"
            "           for o in bpy.data.objects if o.get('shadevane_collision')}\n"
        )}))["result"]
        assert flags["GameProp_UCX"] == ["CONVEX_HULL", "GameProp"], flags
        assert flags["GameProp_UBX"] == ["BOX", "GameProp"], flags
        assert flags["GameProp_COL"] == ["MESH_COPY", "GameProp"], flags
        jdata(tool("delete_objects", {"names": ["GameProp"] + created}))
        return "UCX hull, UBX box and COL mesh copy flagged for export"

    check("create_collision_mesh builds hull, box and mesh-copy proxies", t_create_collision_mesh)

    def t_pack_uvs():
        jdata(tool("create_primitive", {"type": "cube", "name": "UVCube", "location": [13, 0, 0]}))
        d = jdata(tool("pack_uvs", {"object": "UVCube", "island_margin": 0.03, "uv_layer": "GameUV"}))
        assert d["uv_layer"] == "GameUV" and d["islands"] >= 1 and d["faces"] == 6, d
        assert d["coverage"] > 0, d
        uv = jdata(tool("run_python", {"code": (
            "import bpy\n"
            "m = bpy.data.objects['UVCube'].data\n"
            "coords = [tuple(d.uv) for d in m.uv_layers['GameUV'].data]\n"
            "result = {'count': len(coords),\n"
            "          'in_range': all(0 <= a <= 1 and 0 <= b <= 1 for a, b in coords)}\n"
        )}))["result"]
        assert uv["count"] == 24 and uv["in_range"], uv
        jdata(tool("delete_objects", {"names": ["UVCube"]}))
        return f"{d['islands']} islands, coverage {d['coverage']}, UVs in [0,1]"

    check("pack_uvs builds a padded UV atlas", t_pack_uvs)

    # ---- selection / deletion / errors ------------------------------------
    def t_select():
        data = jdata(tool("select_objects", {"names": ["TestCube"], "active": "TestCube"}))
        assert data["selected"] == ["TestCube"] and data["active"] == "TestCube", data
        return "selected + active"

    check("select_objects", t_select)

    def t_delete():
        data = jdata(tool("delete_objects", {"names": ["TestCube"]}))
        assert data["deleted"] == ["TestCube"], data
        info = jdata(tool("get_scene_info"))
        assert all(o["name"] != "TestCube" for o in info["objects"]), "TestCube still present"
        return f"{data['remaining_objects']} objects remain"

    check("delete_objects removes the object", t_delete)

    def t_delete_missing():
        out = tool("delete_objects", {"names": ["NoSuchThing"]})
        assert out["is_error"] and "Not found" in out["text"], out["text"][:300]
        return "clear error"

    check("delete_objects reports missing names", t_delete_missing)

    def t_unknown_tool():
        out = tool("does_not_exist", {})
        assert out["is_error"] and "Unknown tool" in out["text"], out["text"][:200]
        return "Unknown tool error"

    check("unknown tool name is rejected", t_unknown_tool)

    def t_bad_object():
        out = tool("modify_object", {"name": "RedBal", "location": [0, 0, 0]})
        assert out["is_error"] and "Did you mean: RedBall" in out["text"], out["text"][:300]
        return "suggests closest name"

    check("unknown object name gives a did-you-mean hint", t_bad_object)

    # ---- checkpoints: auto-checkpoint & in-session restore ----------------
    def t_delete_auto_checkpoint():
        jdata(tool("create_primitive", {"type": "cube", "name": "AutoCpProbe", "location": [9, 0, 1]}))
        plain = jdata(tool("delete_objects", {"names": ["AutoCpProbe"]}))
        assert "auto_checkpoint" not in plain, plain
        jdata(tool("create_primitive", {"type": "cube", "name": "AutoCpProbe", "location": [9, 0, 1]}))
        data = jdata(tool("delete_objects", {"names": ["AutoCpProbe"], "auto_checkpoint": True}))
        assert data["deleted"] == ["AutoCpProbe"], data
        cp = data["auto_checkpoint"]
        assert cp["auto"] is True and cp["reason"] == "delete_objects", cp
        assert cp["name"].startswith("before_delete_"), cp
        assert Path(cp["filepath"]).exists() and cp["size_bytes"] > 1000, cp
        listed = jdata(tool("list_checkpoints", {"limit": 5}))
        assert listed["checkpoints"][0]["name"] == cp["name"], listed["checkpoints"][0]
        # The add-on preference turns it on for calls that do not pass the parameter.
        jdata(tool("run_python", {"code": "bpy.context.preferences.addons['shadevane'].preferences.auto_checkpoint = True"}))
        jdata(tool("create_primitive", {"type": "cube", "name": "PrefCpProbe", "location": [9, 0, 1]}))
        pref_data = jdata(tool("delete_objects", {"names": ["PrefCpProbe"]}))
        jdata(tool("run_python", {"code": "bpy.context.preferences.addons['shadevane'].preferences.auto_checkpoint = False"}))
        assert pref_data.get("auto_checkpoint", {}).get("auto") is True, pref_data
        assert pref_data["auto_checkpoint"]["reason"] == "delete_objects", pref_data
        return f"off by default; param and pref both save a copy ({cp['name']}, {cp['size_bytes']} bytes)"

    check("delete_objects auto_checkpoint saves a copy first", t_delete_auto_checkpoint)

    def t_scatter_auto_checkpoint():
        small = jdata(tool("scatter_objects", {
            "source": "cube", "count": 5, "seed": 3, "area": [10, 12, 0, 2],
            "name_prefix": "SmallScatter_", "auto_checkpoint": True,
        }))
        assert "auto_checkpoint" not in small, small
        jdata(tool("delete_objects", {"names": small["objects"]}))
        big = jdata(tool("scatter_objects", {
            "source": "cube", "count": 20, "seed": 3, "area": [10, 14, 0, 4],
            "name_prefix": "BigScatter_", "auto_checkpoint": True,
        }))
        assert big["count"] == 20, big["count"]
        cp = big.get("auto_checkpoint")
        assert cp and cp["auto"] is True and cp["reason"] == "scatter_objects", cp
        assert cp["name"].startswith("before_scatter_") and Path(cp["filepath"]).exists(), cp
        jdata(tool("delete_objects", {"names": big["objects"]}))
        return f"small scatter skipped; 20-object scatter saved {cp['name']}"

    check("scatter_objects auto-checkpoints only large scatters", t_scatter_auto_checkpoint)

    def t_restore_bad_target():
        out = tool("restore_checkpoint", {"name": "no_such_checkpoint"})
        assert out["is_error"] and "No checkpoint named" in out["text"], out["text"][:300]
        out = tool("restore_checkpoint", {})
        assert out["is_error"] and "Provide 'name'" in out["text"], out["text"][:300]
        out = tool("restore_checkpoint", {"filepath": str(work / "missing.blend")})
        assert out["is_error"] and "not found" in out["text"].lower(), out["text"][:300]
        return "unknown name, empty target and missing file all rejected"

    check("restore_checkpoint validates its target", t_restore_bad_target)

    def t_restore_checkpoint():
        before = {o["name"] for o in jdata(tool("get_scene_info"))["objects"]}
        cp_file = work / "before_restore.blend"
        cp = jdata(tool("create_checkpoint", {"name": "before_restore", "filepath": str(cp_file)}))
        assert Path(cp["filepath"]).resolve() == cp_file.resolve(), cp
        jdata(tool("create_primitive", {"type": "sphere", "name": "RestoreProbe", "location": [0, 0, 3]}))
        jdata(tool("delete_objects", {"names": ["RedBall"]}))
        mutated = {o["name"] for o in jdata(tool("get_scene_info"))["objects"]}
        assert "RestoreProbe" in mutated and "RedBall" not in mutated, mutated
        history_before = jdata(tool("get_request_history", {"limit": 100}))["total_served"]
        res = jdata(tool("restore_checkpoint", {"name": "before_restore"}))
        assert res["scheduled"] is True, res
        assert Path(res["filepath"]).resolve() == cp_file.resolve(), res
        assert res["checkpoint"] == "before_restore", res
        assert Path(res["previous_file"]).resolve() == (work / "e2e_scene.blend").resolve(), res
        safety = res["safety_copy"]
        assert safety and Path(safety["filepath"]).exists() and safety["size_bytes"] > 1000, res
        # The reply arrives before the reopen; poll ping until the restore has run.
        last = None
        status = {}
        deadline = time.time() + 20
        while time.time() < deadline:
            status = jdata(tool("ping"))
            last = status.get("last_restore")
            if last and last.get("ok") and Path(last["filepath"]).resolve() == cp_file.resolve():
                break
            time.sleep(0.1)
        assert last and last["ok"] is True, last
        restore_seconds = last["duration_seconds"]
        assert Path(status["file"]).resolve() == cp_file.resolve(), status
        assert last["previous_file"] and Path(last["previous_file"]).resolve() == (work / "e2e_scene.blend").resolve(), last
        assert Path(last["safety_copy"]).resolve() == Path(safety["filepath"]).resolve(), last
        restored = {o["name"] for o in jdata(tool("get_scene_info"))["objects"]}
        assert restored == before, (sorted(before - restored), sorted(restored - before))
        # Session state (checkpoints, request history) and the HTTP bridge survived the reopen.
        listed = jdata(tool("list_checkpoints", {"limit": 10}))
        names = [c["name"] for c in listed["checkpoints"]]
        assert "before_restore" in names and safety["name"] in names, names
        assert all(c["exists"] for c in listed["checkpoints"]), listed["checkpoints"]
        hist = jdata(tool("get_request_history", {"limit": 100}))
        assert hist["total_served"] > history_before and hist["count"] >= 10, hist
        assert any(item["method"] == "restore_checkpoint" and item["ok"] for item in hist["history"]), hist["history"][:5]
        assert _http("GET", base + "/health")[0] == 200
        # Mutating tools still work on the restored scene.
        probe = jdata(tool("create_primitive", {"type": "cube", "name": "AfterRestoreProbe", "location": [2, 2, 1]}))
        assert probe["name"] == "AfterRestoreProbe", probe
        jdata(tool("delete_objects", {"names": ["AfterRestoreProbe"]}))
        # The pre-restore safety copy can itself be restored by filepath, undoing the rollback.
        undo = jdata(tool("restore_checkpoint", {"filepath": safety["filepath"], "safety_copy": False}))
        assert undo["scheduled"] is True and undo["safety_copy"] is None, undo
        assert Path(undo["filepath"]).resolve() == Path(safety["filepath"]).resolve(), undo
        last = None
        deadline = time.time() + 20
        while time.time() < deadline:
            status = jdata(tool("ping"))
            last = status.get("last_restore")
            if last and last.get("ok") and Path(last["filepath"]).resolve() == Path(safety["filepath"]).resolve():
                break
            time.sleep(0.1)
        assert last and last["ok"] and last["safety_copy"] is None, last
        assert Path(status["file"]).resolve() == Path(safety["filepath"]).resolve(), status
        undone = {o["name"] for o in jdata(tool("get_scene_info"))["objects"]}
        assert undone == mutated, (sorted(mutated - undone), sorted(undone - mutated))
        return (f"restored {len(restored)} objects from before_restore in {restore_seconds}s; "
                f"safety copy {safety['name']} undid the rollback; bridge, checkpoints and history intact")

    check("restore_checkpoint rolls back the scene and keeps the bridge alive", t_restore_checkpoint)

    # ---- HTTP layer / auth ------------------------------------------------
    def t_health():
        status, data = _http("GET", base + "/health")
        assert status == 200 and data.get("ok") and data.get("requires_token") is True, (status, data)
        return "health ok, token required"

    check("GET /health", t_health)

    def t_discovery_private():
        if os.name == "nt":
            return "skipped on Windows (ACLs)"
        mode = DISCOVERY.stat().st_mode & 0o777
        assert mode & 0o077 == 0, f"discovery file is group/world accessible: {oct(mode)}"
        return f"mode {oct(mode)}"

    check("discovery file with session token is private", t_discovery_private)

    def t_auth_required():
        status, data = _http("POST", base + "/rpc", {"method": "ping", "params": {}})
        assert status == 401 and data["error"]["type"] == "Unauthorized", (status, data)
        status, data = _http("POST", base + "/rpc", {"method": "ping", "params": {}}, headers={"X-Bridge-Token": "wrong"})
        assert status == 401, (status, data)
        status, data = _http("POST", base + "/rpc", {"method": "ping", "params": {}}, headers={"X-Bridge-Token": discovery["token"]})
        assert status == 200 and data["ok"] is True, (status, data)
        return "401 without token, 200 with token"

    check("bridge rejects requests without the session token", t_auth_required)

    def t_bad_json():
        status, data = _http("POST", base + "/rpc", None, headers={"X-Bridge-Token": discovery["token"]})
        assert status == 400, (status, data)
        return "400 on empty body"

    check("bridge validates malformed requests", t_bad_json)

    # ---- headless launcher smoke -----------------------------------------
    def t_headless_launcher():
        original_discovery = DISCOVERY.read_bytes() if DISCOVERY.exists() else None
        try:
            launcher = str(ROOT / "scripts" / "headless_bridge.py")
            cmd = [
                sys.executable, launcher, "--blender", blender, "--port", "9976",
                "--factory-startup", "--file", str(work / "e2e_scene.blend"),
                "--output-dir", str(work / "headless"), "--smoke",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=240)
            out = (proc.stdout or "") + "\n" + (proc.stderr or "")
            assert proc.returncode == 0 and "SHADEVANE_HEADLESS_OK" in out, out[-1500:]
            assert "SHADEVANE_HEADLESS_READY" in out and "port=9976" in out, out[-1500:]
            assert not DISCOVERY.exists() or json.loads(DISCOVERY.read_text(encoding="utf-8")).get("pid") != int(
                [l for l in out.splitlines() if "SHADEVANE_HEADLESS_READY" in l][0].split("pid=")[1].split()[0]
            ), "launcher left a stale discovery file"
            # Restore the harness discovery file, then check that --check reaches it.
            if original_discovery is not None:
                DISCOVERY.write_bytes(original_discovery)
            check_proc = subprocess.run(
                [sys.executable, launcher, "--check"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            )
            assert check_proc.returncode == 0 and "SHADEVANE_HEADLESS_OK" in check_proc.stdout, check_proc.stdout + check_proc.stderr
            return "launcher --smoke with --file/--output-dir and standalone --check both pass"
        finally:
            if original_discovery is not None:
                DISCOVERY.write_bytes(original_discovery)
            elif DISCOVERY.exists():
                DISCOVERY.unlink()

    check("headless bridge launcher starts, checks and cleans up", t_headless_launcher)

    # ---- cleanup ----------------------------------------------------------
    mcp.close()
    stop_file.write_text("stop")
    try:
        blender_proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        blender_proc.kill()
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"\nKept work dir: {work}")

    failed = [r for r in results if not r[1]]
    print("\n" + "=" * 64)
    print(f"RESULT: {len(results) - len(failed)}/{len(results)} passed")
    for name, ok, detail in failed:
        print(f"  FAILED: {name}\n          {detail[:500]}")
    if failed:
        print("\nLast Blender output:\n" + "\n".join(blender_lines[-25:]))
        print("\nMCP stderr tail:\n" + "\n".join(mcp.stderr_lines[-15:]))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
