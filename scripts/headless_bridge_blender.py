"""Runs INSIDE headless Blender, launched by scripts/headless_bridge.py.

Installs the add-on into the isolated BLENDER_USER_SCRIPTS profile, optionally
opens a .blend file, starts the HTTP bridge and pumps its main-thread queue
until the launcher creates the stop file.  In background mode Blender does not
run its event loop, so bpy.app.timers never fire - calling bridge.pump()
directly is the same code path the timer uses in the GUI.
"""

import os
import sys
import time
import traceback

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
zip_path, stop_file, port_arg, file_path, output_dir = (argv + [""] * 5)[:5]


def main():
    import bpy

    res = bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True)
    print("SHADEVANE_HEADLESS install:", sorted(res), flush=True)
    for legacy in ("blender_agent_bridge", "bpybridge"):
        if legacy in bpy.context.preferences.addons:
            bpy.ops.preferences.addon_disable(module=legacy)
    res = bpy.ops.preferences.addon_enable(module="shadevane")
    if "shadevane" not in bpy.context.preferences.addons:
        raise RuntimeError(f"Could not enable shadevane add-on: {sorted(res)}")
    print("SHADEVANE_HEADLESS enable:", sorted(res), flush=True)

    if file_path:
        bpy.ops.wm.open_mainfile(filepath=file_path)
        print("SHADEVANE_HEADLESS opened:", file_path, flush=True)

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        bpy.context.scene.render.filepath = os.path.join(output_dir, "render_").replace("\\", "/")

    import shadevane.bridge as bridge

    port = bridge.start_server(port=int(port_arg) if port_arg else None, require_token=True)
    # Re-announce readiness with the actual bound port (start_server scans upward).
    print(
        f"SHADEVANE_HEADLESS_READY port={port} pid={os.getpid()} "
        f"blender={bpy.app.version_string}",
        flush=True,
    )

    deadline = time.time() + 365 * 24 * 3600
    while time.time() < deadline and not os.path.exists(stop_file):
        bridge.pump()
        time.sleep(0.02)
    bridge.stop_server()
    print("SHADEVANE_HEADLESS_DONE", flush=True)


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
