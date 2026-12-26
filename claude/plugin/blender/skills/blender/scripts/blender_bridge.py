#!/usr/bin/env python3
"""blender_bridge.py - command-line access to a running Blender session.

Bundled with the Blender skill so Claude can drive Blender even when the MCP
server is not registered: it speaks the same RPC protocol to the Blender Agent
Bridge add-on (localhost) using only the Python standard library.

    python scripts/blender_bridge.py check
    python scripts/blender_bridge.py tools
    python scripts/blender_bridge.py schema create_primitive
    python scripts/blender_bridge.py scene [--detail full] [--max-objects 50]
    python scripts/blender_bridge.py call create_primitive '{"type":"sphere","name":"Ball","location":[0,0,1],"material":"#ff8800"}'
    echo '{"name":"Cube","location":[0,0,2]}' | python scripts/blender_bridge.py call modify_object

Exit code is 0 on success and 1 when the tool reported an error (or Blender is unreachable).
"""
import argparse
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_mcp_server as bridge  # noqa: E402  (sibling copy of the MCP engine)


def _emit(result, save_dir=None):
    """Print a tool result; save any returned image to disk and report its path."""
    blocks = result.get("content") or []
    image_paths = []
    for block in blocks:
        if block.get("type") == "text":
            text = block.get("text", "")
            # Pretty-print JSON payloads; leave plain text as-is.
            try:
                parsed = json.loads(text)
            except Exception:  # noqa: BLE001
                print(text)
                continue
            if isinstance(parsed, dict):
                print(json.dumps(parsed, indent=2, ensure_ascii=False))
            else:
                print(text)
        elif block.get("type") == "image":
            data = base64.b64decode(block.get("data", ""))
            ext = ".jpg" if block.get("mimeType") == "image/jpeg" else ".png"
            path = None
            # The bridge normally wrote the file already; find its path in the text block.
            for other in blocks:
                if other.get("type") == "text":
                    try:
                        meta = json.loads(other.get("text", ""))
                        if isinstance(meta, dict) and meta.get("filepath"):
                            cand = meta["filepath"]
                            if os.path.isabs(cand) and os.path.exists(cand):
                                path = cand
                    except Exception:  # noqa: BLE001
                        pass
            if path is None:
                target_dir = save_dir or os.path.join(os.environ.get("TEMP") or os.environ.get("TMPDIR") or "/tmp",
                                                      "blender-agent-bridge")
                os.makedirs(target_dir, exist_ok=True)
                path = os.path.join(target_dir, f"bridge_image_{int(time.time())}{ext}")
                with open(path, "wb") as fh:
                    fh.write(data)
            image_paths.append(path)
    for path in image_paths:
        print(f"\n[image saved: {path}]")
    return 1 if result.get("isError") else 0


def cmd_check(_args):
    return bridge.cli_check()


def cmd_tools(_args):
    for tool in bridge.TOOLS:
        first = tool["description"].split(". ")[0].strip()
        print(f"- {tool['name']}: {first}")
    print(f"\n{len(bridge.TOOLS)} tools available. Show a full schema with: "
          f"python {os.path.basename(__file__)} schema <tool>")


def cmd_schema(args):
    spec = bridge.TOOL_MAP.get(args.tool)
    if spec is None:
        print(f"Unknown tool '{args.tool}'. Available: {', '.join(sorted(bridge.TOOL_MAP))}")
        return 1
    print(json.dumps(spec, indent=2, ensure_ascii=False))
    return 0


def cmd_scene(args):
    params = {"detail": args.detail, "max_objects": args.max_objects}
    return _emit(bridge.handle_tool_call({"name": "get_scene_info", "arguments": params}), args.save_dir)


def cmd_call(args):
    raw = args.args_json
    if raw is None:
        raw = "" if sys.stdin.isatty() else sys.stdin.read()
    raw = (raw or "").strip()
    try:
        arguments = json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        print(f"Arguments are not valid JSON: {exc}")
        return 1
    if not isinstance(arguments, dict):
        print("Arguments must be a JSON object, e.g. '{\"type\": \"sphere\"}'")
        return 1
    return _emit(bridge.handle_tool_call({"name": args.tool, "arguments": arguments}), args.save_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Drive a running Blender session through Blender Agent Bridge.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="check the connection to Blender and print a scene summary")

    sub.add_parser("tools", help="list available Blender tools")

    p_schema = sub.add_parser("schema", help="show the full parameter schema of one tool")
    p_schema.add_argument("tool")

    p_scene = sub.add_parser("scene", help="show the current scene (get_scene_info)")
    p_scene.add_argument("--detail", default="summary", choices=["summary", "full"])
    p_scene.add_argument("--max-objects", type=int, default=200, dest="max_objects")
    p_scene.add_argument("--save-dir", dest="save_dir")

    p_call = sub.add_parser("call", help="call a Blender tool with JSON arguments (or JSON on stdin)")
    p_call.add_argument("tool")
    p_call.add_argument("args_json", nargs="?", help="JSON object of arguments; omit to read from stdin")
    p_call.add_argument("--save-dir", dest="save_dir")

    args = parser.parse_args(argv)
    handlers = {"check": cmd_check, "tools": cmd_tools, "schema": cmd_schema, "scene": cmd_scene, "call": cmd_call}
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
