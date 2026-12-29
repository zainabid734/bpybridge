"""Add-on preferences and accessor."""

import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty

ADDON_ID = __package__  # "shadevane"


class SHADEVANE_Preferences(bpy.types.AddonPreferences):
    bl_idname = ADDON_ID

    port: IntProperty(
        name="Bridge port",
        description="Preferred localhost port for the bridge. If it is busy, the next free port is used",
        default=9876, min=1024, max=65535,
    )
    auto_start: BoolProperty(
        name="Start bridge with Blender",
        description="Start the bridge automatically when the add-on is enabled / Blender launches",
        default=True,
    )
    require_token: BoolProperty(
        name="Require access token",
        description=(
            "Only clients presenting the random per-session token (written to the discovery file in "
            "the temp folder) may send commands"
        ),
        default=True,
    )
    allow_python: BoolProperty(
        name="Allow 'run_python' tool",
        description="Allow connected agents to run arbitrary Python inside Blender (powerful, but anything goes)",
        default=True,
    )
    auto_checkpoint: BoolProperty(
        name="Auto-checkpoint before destructive edits",
        description=(
            "Save a .blend snapshot copy automatically before delete_objects and large scatter_objects "
            "(20+ objects), so the edit can be rolled back with restore_checkpoint. "
            "Individual calls can also opt in with auto_checkpoint=true"
        ),
        default=False,
    )
    output_dir: StringProperty(
        name="Output folder",
        description=(
            "Folder for renders, screenshots, exports and saves when a relative path is given. "
            "Leave empty to use the system temp folder"
        ),
        default="", subtype="DIR_PATH",
    )

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.prop(self, "port")
        col.prop(self, "auto_start")
        col.prop(self, "require_token")
        col.prop(self, "allow_python")
        col.prop(self, "auto_checkpoint")
        col.prop(self, "output_dir")
        layout.label(text="Port / token changes apply after restarting the bridge.", icon="INFO")


def get_prefs():
    """Return the add-on preferences object, or None when unavailable."""
    try:
        addon = bpy.context.preferences.addons.get(ADDON_ID)
        if addon is not None:
            return addon.preferences
    except Exception:  # noqa: BLE001
        pass
    return None
