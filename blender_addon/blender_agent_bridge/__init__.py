"""Blender Agent Bridge - let AI agents (Claude, Codex, Cursor, Antigravity, ...) drive Blender.

The add-on exposes a localhost HTTP JSON-RPC bridge (see bridge.py) that the
bundled MCP server (mcp_server/blender_mcp_server.py) talks to.  All commands
run on Blender's main thread via a persistent timer.
"""

bl_info = {
    "name": "Blender Agent Bridge",
    "author": "Zain + WorkBuddy",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "3D Viewport > Sidebar (N) > Blender Agent",
    "description": "Drive Blender from AI agents (Claude, Codex, Cursor, Antigravity, ...) through the bundled MCP server",
    "category": "Interface",
}

import traceback  # noqa: E402

import bpy  # noqa: E402

from . import bridge, ops, prefs, ui  # noqa: E402,F401

_CLASSES = (
    prefs.BAMBER_Preferences,
    ui.BAMBER_OT_start,
    ui.BAMBER_OT_stop,
    ui.BAMBER_PT_panel,
)


def _autostart():
    """One-shot timer: start the bridge once Blender is fully up."""
    try:
        p = prefs.get_prefs()
        if p is None or p.auto_start:
            bridge.start_server(port=p.port if p else None, require_token=p.require_token if p else True)
    except Exception:  # noqa: BLE001
        bridge._state.last_error = traceback.format_exc()
    return None  # returning None unregisters this timer


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    if bpy.app.timers.is_registered(_autostart):
        bpy.app.timers.unregister(_autostart)
    bpy.app.timers.register(_autostart, first_interval=1.5, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_autostart):
        bpy.app.timers.unregister(_autostart)
    bridge.stop_server()
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001
            pass
