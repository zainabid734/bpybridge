#!/usr/bin/env python3
"""Demo: build a small studio scene in a running Blender purely through the bridge.

Prerequisite: Blender is open with the Blender Agent Bridge add-on enabled
(the bridge auto-starts).

    python examples/demo_scene.py
    python examples/demo_scene.py --out dist --samples 48 --size 900x560

Everything here goes through the same localhost JSON-RPC endpoints the MCP
server uses - it is a compact reference for what an AI agent can do.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def connect():
    """Find the bridge via its discovery file; returns (base_url, token)."""
    path = os.path.join(tempfile.gettempdir(), "blender-agent-bridge.json")
    with open(path, "r", encoding="utf-8") as fh:
        disc = json.load(fh)
    return f"http://127.0.0.1:{int(disc['port'])}", disc.get("token")


def rpc(base, token, method, params=None, timeout=600):
    body = json.dumps({"method": method, "params": params or {}, "timeout": timeout}).encode("utf-8")
    req = urllib.request.Request(base + "/rpc", data=body, method="POST", headers={"Content-Type": "application/json"})
    if token:
        req.add_header("X-Bridge-Token", token)
    try:
        with _OPENER.open(req, timeout=timeout + 20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        payload = json.loads(exc.read().decode("utf-8"))
    if not payload.get("ok"):
        err = payload.get("error") or {}
        raise RuntimeError(f"{method}: [{err.get('type')}] {err.get('message')}")
    return payload.get("result")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=os.path.join(ROOT, "dist"), help="output folder for render / .blend / .glb")
    parser.add_argument("--size", default="900x560", help="render resolution WxH")
    parser.add_argument("--samples", type=int, default=48, help="Cycles samples")
    parser.add_argument("--no-render", action="store_true")
    args = parser.parse_args(argv)

    base, token = connect()
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    call = lambda method, timeout=600, **params: rpc(base, token, method, params, timeout)  # noqa: E731
    width, height = (int(v) for v in args.size.lower().split("x"))

    info = call("ping")
    print(f"Connected to Blender {info['blender_version']} ({base})")

    # 1. start from a clean slate
    existing = [o["name"] for o in call("get_scene_info")["objects"]]
    if existing:
        call("delete_objects", names=existing)

    # 2. materials
    call("create_material", name="Floor", color="#232734", roughness=0.55, specular=0.4)
    call("create_material", name="Pedestal", color="#3a3f4d", roughness=0.4, metallic=0.2)
    call("create_material", name="Crimson", color="#e63946", roughness=0.12, coat=0.7)
    call("create_material", name="Gold", color="#ffc24a", metallic=1.0, roughness=0.16)
    call("create_material", name="Cobalt", color="#2f6fed", roughness=0.28, coat=0.3)
    call("create_material", name="MintGlow", color="#0b3d2e", emission="#39ffb0", emission_strength=6.0)

    # 3. geometry
    call("create_primitive", type="plane", name="Ground", size=40, location=[0, 0, 0], material="Floor")
    call("create_primitive", type="cylinder", name="Pedestal", radius=1.35, depth=0.3, vertices=64,
         location=[0, 0, 0.15], material="Pedestal", shade_smooth=True)
    call("add_modifier", object="Pedestal", type="BEVEL", params={"width": 0.04, "segments": 3})

    call("create_primitive", type="sphere", name="Hero", radius=0.72, segments=64, ring_count=32,
         location=[0, 0, 1.02], material="Crimson", shade_smooth=True)
    call("add_modifier", object="Hero", type="SUBSURF", params={"levels": 1, "render_levels": 1})

    call("create_primitive", type="torus", name="GoldRing", major_radius=0.95, minor_radius=0.21,
         major_segments=72, minor_segments=24, location=[2.35, 0.35, 1.35], rotation=[62, 0, 24],
         material="Gold", shade_smooth=True)

    call("create_primitive", type="cube", name="CobaltBlock", size=1.15, location=[-2.35, 0.25, 0.85],
         rotation=[0, 0, 28], material="Cobalt")
    call("add_modifier", object="CobaltBlock", type="BEVEL", params={"width": 0.07, "segments": 4})

    call("create_primitive", type="ico_sphere", name="GlowOrb", radius=0.26, subdivisions=3,
         location=[1.15, -1.55, 0.42], material="MintGlow", shade_smooth=True)

    # 4. lighting: warm key, cool fill, soft rim + moody world
    call("add_light", type="AREA", name="KeyLight", location=[4.2, -4.4, 6.0], look_at=[0, 0, 1.0],
         energy=1100, size=5.0, color="#ffe2c4")
    call("add_light", type="AREA", name="FillLight", location=[-5.2, -2.6, 4.2], look_at=[0, 0, 1.0],
         energy=420, size=6.0, color="#9db8ff")
    call("add_light", type="SUN", name="RimLight", rotation=[52, 0, 155], energy=2.2, color="#ffd2a1")
    call("set_render_settings", world_color="#0b1020", world_strength=0.55)

    # 5. camera + render settings
    call("create_camera", name="DemoCam", location=[6.4, -7.6, 4.3], look_at=[0, 0, 1.05], lens=50)
    settings = call("set_render_settings", engine="CYCLES", resolution_x=width, resolution_y=height,
                    resolution_percentage=100, samples=args.samples, camera="DemoCam")
    call("run_python", code=(
        "scene = bpy.context.scene\n"
        "scene.cycles.use_denoising = True\n"
        "try:\n"
        "    scene.view_settings.look = 'AgX - Medium High Contrast'\n"
        "except Exception as exc:\n"
        "    print('look not changed:', exc)\n"
    ))
    print(f"Scene built: {call('get_scene_info')['object_count']} objects, {settings['effective_resolution']} @ {settings['engine']}, {args.samples} samples")

    # 6. save + export + render
    blend = call("save_blend", filepath=os.path.join(out_dir, "demo_scene.blend"))
    print(f"Saved   : {blend['filepath']}")
    glb = call("export_scene", filepath=os.path.join(out_dir, "demo_scene.glb"))
    print(f"Exported: {glb['filepath']} ({glb['size_bytes']} bytes)")
    if not args.no_render:
        render = call("render_image", filepath=os.path.join(out_dir, "demo_render.png"), return_base64=True, timeout=900)
        raw = base64.b64decode(render.pop("base64"))
        with open(render["filepath"], "wb") as fh:
            fh.write(raw)
        print(f"Rendered: {render['filepath']} ({render['width']}x{render['height']}, {render['render_time_s']}s)")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
