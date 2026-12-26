"""Sidebar panel and start/stop operators (3D Viewport > N > Blender Agent)."""

import bpy

from . import bridge
from .prefs import get_prefs


class BAMBER_OT_start(bpy.types.Operator):
    bl_idname = "bamber.start_bridge"
    bl_label = "Start Bridge"
    bl_description = "Start the local bridge server so AI agents can connect"

    def execute(self, context):
        prefs = get_prefs()
        try:
            port = bridge.start_server(
                port=prefs.port if prefs else None,
                require_token=prefs.require_token if prefs else True,
            )
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Could not start bridge: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Blender Agent Bridge listening on http://127.0.0.1:{port}")
        return {"FINISHED"}


class BAMBER_OT_stop(bpy.types.Operator):
    bl_idname = "bamber.stop_bridge"
    bl_label = "Stop Bridge"
    bl_description = "Stop the bridge server"

    def execute(self, context):
        bridge.stop_server()
        self.report({"INFO"}, "Blender Agent Bridge stopped")
        return {"FINISHED"}


class BAMBER_PT_panel(bpy.types.Panel):
    bl_label = "Blender Agent Bridge"
    bl_idname = "BAMBER_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Blender Agent"

    def draw(self, context):
        layout = self.layout
        st = bridge.status()

        box = layout.box()
        col = box.column(align=True)
        if st["running"]:
            col.label(text="Bridge running", icon="LINKED")
            col.label(text=f"http://127.0.0.1:{st['port']}")
        else:
            col.label(text="Bridge stopped", icon="UNLINKED")

        row = layout.row(align=True)
        if st["running"]:
            row.operator("bamber.stop_bridge", icon="PAUSE")
        else:
            row.operator("bamber.start_bridge", icon="PLAY")

        info = layout.column(align=True)
        info.label(text=f"Requests served: {st['requests_served']}")
        if st["last_method"]:
            info.label(text=f"Last tool: {st['last_method']}")
        info.label(text="Token: " + ("required" if st["token_required"] else "OFF"))

        if st["last_error"]:
            err = layout.box()
            err.alert = True
            err.label(text="Last error:")
            first = str(st["last_error"]).splitlines()[0]
            err.label(text=first[:64])

        tip = layout.box()
        tip.label(text="Connect an agent:", icon="INFO")
        tip.label(text="Register mcp_server/")
        tip.label(text="blender_mcp_server.py as an")
        tip.label(text="MCP server (see README).")
