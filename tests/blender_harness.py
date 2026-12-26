"""Runs INSIDE Blender (background mode) as part of tests/e2e_test.py.

Installs the add-on from the zip, starts the bridge and pumps its main-thread
queue until the driver creates the stop file.  In background mode Blender does
not run its event loop, so bpy.app.timers never fire - calling bridge.pump()
directly is the same code path the timer uses in the GUI.
"""

import os
import sys
import time
import traceback

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
zip_path, stop_file = argv[0], argv[1]


def main():
    import bpy

    res = bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True)
    print("HARNESS install:", sorted(res), flush=True)
    res = bpy.ops.preferences.addon_enable(module="blender_agent_bridge")
    print("HARNESS enable:", sorted(res), flush=True)

    import blender_agent_bridge.bridge as bridge

    port = bridge.start_server(require_token=True)
    print(f"HARNESS_READY port={port}", flush=True)

    deadline = time.time() + 300
    while time.time() < deadline and not os.path.exists(stop_file):
        bridge.pump()
        time.sleep(0.02)
    bridge.stop_server()
    print("HARNESS_DONE", flush=True)


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stdout.flush()
    os._exit(1)
