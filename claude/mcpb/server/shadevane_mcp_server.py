#!/usr/bin/env python3
"""Shadevane - MCP server (stdio transport, zero dependencies).

Any MCP-capable agent (Claude Desktop, Claude Code, Codex CLI, Cursor,
Antigravity, Windsurf, ...) can launch this file as an MCP server:

    {"command": "python", "args": ["C:/path/to/shadevane_mcp_server.py"]}

It forwards tool calls to the "Shadevane" add-on running inside
Blender over a localhost-only HTTP JSON-RPC bridge.  The bridge's port and
per-session token are discovered automatically from a small file in the
system temp folder, so there is nothing to configure.

Environment overrides (optional):
    SHADEVANE_URL     e.g. http://127.0.0.1:9876
    SHADEVANE_TOKEN   bridge token (when not using discovery)
    SHADEVANE_DEBUG=1          verbose logging to stderr
    SHADEVANE_CONTENT_DIR      folder with references/ and prompts/ (auto-detected otherwise)

Besides tools, the server exposes the markdown reference guides as MCP resources
(shadevane://references/<name>) and the task templates as MCP prompts when they are
found next to the server or in the repository (tools stay the only required capability).

CLI helpers:
    python shadevane_mcp_server.py --check      verify the connection to Blender
    python shadevane_mcp_server.py --version
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import traceback
import urllib.error
import urllib.request

SERVER_NAME = "shadevane"
SERVER_VERSION = "0.7.0"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PORT = 9876
DISCOVERY_FILENAME = "shadevane.json"
DEFAULT_TIMEOUT = 120.0
DEBUG = os.environ.get("SHADEVANE_DEBUG", "") not in ("", "0", "false", "False")

# Bypass system/env proxies: the bridge is always on 127.0.0.1.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(message):
    if DEBUG:
        sys.stderr.write(f"[shadevane] {message}\n")
        sys.stderr.flush()


# ---------------------------------------------------------------------------
# Bridge client
# ---------------------------------------------------------------------------

class BridgeError(Exception):
    """The bridge answered with an error (or refused the request)."""


class BridgeUnavailable(BridgeError):
    """No bridge could be reached on any candidate address."""


def _load_discovery():
    # Prefer the current discovery file, but fall back to the legacy filename so
    # an already-running older add-on stays reachable during migration.
    for name in (DISCOVERY_FILENAME, "bpybridge.json", "blender-agent-bridge.json"):
        path = os.path.join(tempfile.gettempdir(), name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except Exception:  # noqa: BLE001
            continue
    return None


def _candidates():
    """Ordered list of (base_url, token) pairs to try."""
    env_url = (
        os.environ.get("SHADEVANE_URL")
        or os.environ.get("BPYBRIDGE_URL")
        or os.environ.get("BLENDER_AGENT_BRIDGE_URL")
        or ""
    ).strip()
    env_token = (
        os.environ.get("SHADEVANE_TOKEN")
        or os.environ.get("BPYBRIDGE_TOKEN")
        or os.environ.get("BLENDER_AGENT_BRIDGE_TOKEN")
    )
    if env_url:
        return [(env_url.rstrip("/"), env_token)]
    out, seen = [], set()
    disc = _load_discovery()
    if disc and disc.get("port"):
        url = f"http://127.0.0.1:{int(disc['port'])}"
        out.append((url, disc.get("token")))
        seen.add(url)
    fallback = f"http://127.0.0.1:{DEFAULT_PORT}"
    if fallback not in seen:
        out.append((fallback, env_token))
    return out


def _post(url, token, payload, timeout):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url + "/rpc", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    if token:
        req.add_header("X-Bridge-Token", token)
    with _OPENER.open(req, timeout=timeout + 15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def call_bridge(method, params=None, timeout=None, request_id=None):
    """Call one RPC method on the Blender bridge and return its result."""
    payload = {"method": method, "params": params or {}}
    if request_id:
        payload["request_id"] = request_id
    if timeout:
        payload["timeout"] = float(timeout)
    wait = float(timeout or DEFAULT_TIMEOUT)
    tried, last_problem = [], None
    for url, token in _candidates():
        tried.append(url)
        try:
            resp = _post(url, token, payload, wait)
        except urllib.error.HTTPError as exc:
            body = {}
            try:
                body = json.loads(exc.read().decode("utf-8"))
            except Exception:  # noqa: BLE001
                pass
            err = (body or {}).get("error") or {}
            if exc.code == 401:
                last_problem = f"{url} rejected the access token ({err.get('message', 'unauthorized')})"
                continue
            message = err.get("message") or f"HTTP {exc.code} from {url}"
            raise BridgeError(f"[{err.get('type', 'Error')}] {message}")
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            last_problem = f"{url}: {getattr(exc, 'reason', exc)}"
            continue
        if resp.get("ok"):
            return resp.get("result")
        err = resp.get("error") or {}
        message = err.get("message") or "Blender reported an unknown error."
        text = f"[{err.get('type', 'Error')}] {message}"
        tb = err.get("traceback")
        if tb and err.get("type") not in ("OpError", "BadParams", "UnknownMethod"):
            text += "\n\nTraceback (Blender side):\n" + str(tb)[-2000:]
        raise BridgeError(text)
    raise BridgeUnavailable(
        "Cannot reach Blender. Make sure Blender is open with the 'Shadevane' add-on enabled "
        "and its bridge running (3D Viewport > Sidebar (N) > Shadevane > Start Bridge; it normally "
        f"auto-starts). Tried: {', '.join(tried)}. Last problem: {last_problem}"
    )


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

def _vec3(description):
    return {
        "type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3,
        "description": description,
    }


def _color(description):
    return {
        "type": ["string", "array"],
        "items": {"type": "number"},
        "description": description,
    }


def _scale(description):
    return {
        "type": ["number", "array"],
        "items": {"type": "number"}, "minItems": 3, "maxItems": 3,
        "description": description,
    }


_COLOR_DESC = "Hex like '#ff8800' (sRGB, converted to linear), or [r, g, b] linear floats 0-1."
_MATERIAL_SPEC_DESC = (
    "Existing material name, a hex colour like '#ff8800', or [r, g, b] to auto-create and assign a material."
)

TOOLS = [
    {
        "name": "get_scene_info",
        "description": (
            "Inspect the current Blender scene: objects (name, type, transform, dimensions, materials, "
            "modifiers), active/selected objects, collections, materials, world and render settings. "
            "Call this first to learn what exists before changing anything."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "detail": {
                    "type": "string", "enum": ["summary", "full"],
                    "description": "'summary' (default) = transforms and materials; 'full' adds mesh stats, modifier names, light/camera data and collections per object.",
                },
                "max_objects": {
                    "type": "integer", "minimum": 1, "maximum": 2000,
                    "description": "Maximum objects to list (default 200).",
                },
            },
        },
    },
    {
        "name": "run_python",
        "description": (
            "Run arbitrary Python inside Blender's main thread with full access to bpy, bmesh and mathutils. "
            "Use this for anything the high-level tools don't cover: custom meshes, geometry nodes, "
            "animation, drivers, custom materials, file operations. Capture output with print(); assign a "
            "JSON-serialisable value to the variable `result` to return structured data. Returns "
            "{stdout, result?, execution_time_s}. Each call runs in a fresh namespace; the Blender scene "
            "is the persistent state. Long operations are allowed: raise `timeout` if needed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python source. Pre-defined globals: bpy, bmesh, mathutils, Vector, Euler, Matrix, math, json, random, os, time. Set `result = ...` to return data.",
                },
                "description": {"type": "string", "description": "Optional short note about what the code does."},
                "timeout": {"type": "number", "description": "Seconds to wait before giving up (default 120, max 3600)."},
            },
            "required": ["code"],
        },
        "timeout": 120,
    },
    {
        "name": "create_primitive",
        "description": (
            "Add a primitive mesh object (cube, sphere, ico_sphere, cylinder, cone, plane, torus, monkey). "
            "Returns the new object's name, transform, dimensions and materials. Shape it afterwards with "
            "modify_object / add_modifier / assign_material."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["cube", "sphere", "ico_sphere", "cylinder", "cone", "plane", "torus", "monkey"],
                    "description": "Primitive kind.",
                },
                "name": {"type": "string", "description": "Object name (default: Blender's auto name)."},
                "location": _vec3("World position [x, y, z] in metres (default [0, 0, 0])."),
                "rotation": _vec3("Rotation in degrees [rx, ry, rz]."),
                "scale": _scale("Uniform number or [sx, sy, sz]."),
                "size": {"type": "number", "description": "cube / plane / monkey edge length (default 2)."},
                "radius": {"type": "number", "description": "sphere / ico_sphere / cylinder radius (default 1)."},
                "depth": {"type": "number", "description": "cylinder / cone depth (default 2)."},
                "segments": {"type": "integer", "description": "UV sphere longitude segments (default 32)."},
                "ring_count": {"type": "integer", "description": "UV sphere latitude rings (default 16)."},
                "subdivisions": {"type": "integer", "description": "ico_sphere subdivisions (default 2)."},
                "vertices": {"type": "integer", "description": "cylinder / cone base vertex count (default 32)."},
                "major_radius": {"type": "number", "description": "torus major radius (default 1.25)."},
                "minor_radius": {"type": "number", "description": "torus minor radius (default 0.25)."},
                "material": _color(_MATERIAL_SPEC_DESC),
                "collection": {"type": "string", "description": "Link the object into this collection (created if missing)."},
                "shade_smooth": {"type": "boolean", "description": "Smooth-shade all polygons."},
            },
            "required": ["type"],
        },
    },
    {
        "name": "modify_object",
        "description": "Change an object's transform, name, visibility or shading. Only the parameters you pass are changed.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Current object name."},
                "location": _vec3("New world position [x, y, z]."),
                "rotation": _vec3("New rotation in degrees [rx, ry, rz]."),
                "scale": _scale("New scale: uniform number or [sx, sy, sz]."),
                "rename": {"type": "string", "description": "New object name."},
                "hide_render": {"type": "boolean"},
                "hide_viewport": {"type": "boolean"},
                "shade_smooth": {"type": "boolean", "description": "Smooth-shade (true) or flat-shade (false) a mesh."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "delete_objects",
        "description": (
            "Delete objects by name (optionally with their children). With auto_checkpoint=true "
            "(or the add-on preference enabled) a .blend safety copy is saved first; if the copy "
            "cannot be written, nothing is deleted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "names": {"type": "array", "items": {"type": "string"}, "description": "Object names to delete."},
                "include_children": {"type": "boolean", "description": "Also delete all descendants of each object."},
                "auto_checkpoint": {"type": "boolean", "description": "Save a checkpoint copy before deleting (default false; also on when the add-on preference is enabled)."},
            },
            "required": ["names"],
        },
    },
    {
        "name": "create_material",
        "description": (
            "Create (or update) a Principled BSDF material. Returns the resulting base colour, metallic, "
            "roughness and emission. Assign it with assign_material or pass `material` to create_primitive."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Material name."},
                "color": _color(_COLOR_DESC + " Default '#cccccc'."),
                "metallic": {"type": "number", "minimum": 0, "maximum": 1},
                "roughness": {"type": "number", "minimum": 0, "maximum": 1},
                "emission": _color("Emission colour (hex or [r, g, b]); enables emission."),
                "emission_strength": {"type": "number", "minimum": 0, "description": "Emission strength (default 1.0 when emission colour is given)."},
                "alpha": {"type": "number", "minimum": 0, "maximum": 1, "description": "Opacity (< 1 enables alpha blending)."},
                "transmission": {"type": "number", "minimum": 0, "maximum": 1, "description": "Glass-like transmission weight."},
                "ior": {"type": "number", "minimum": 1, "maximum": 3},
                "coat": {"type": "number", "minimum": 0, "maximum": 1, "description": "Clear coat weight."},
                "sheen": {"type": "number", "minimum": 0, "maximum": 1},
                "specular": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["name"],
        },
    },
    {
        "name": "assign_material",
        "description": "Assign an existing material to an object (replaces all of its material slots with that material).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Object name."},
                "material": {"type": "string", "description": "Material name (create it first with create_material)."},
            },
            "required": ["object", "material"],
        },
    },
    {
        "name": "add_modifier",
        "description": (
            "Add a modifier to an object and optionally set its properties. Examples: type 'SUBSURF' with "
            "params {levels: 2, render_levels: 2}; 'BEVEL' with {width: 0.05, segments: 3}; 'ARRAY' with "
            "{count: 5, relative_offset_displace: [1.2, 0, 0]}; 'SOLIDIFY' with {thickness: 0.05}; 'MIRROR'; "
            "'BOOLEAN' with {object: 'OtherName', operation: 'DIFFERENCE'}. Returns the modifier's current properties."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Object name."},
                "type": {"type": "string", "description": "Modifier type, e.g. SUBSURF, BEVEL, ARRAY, SOLIDIFY, MIRROR, BOOLEAN, DISPLACE, DECIMATE, WEIGHTED_NORMAL, SCREW, SKIN."},
                "name": {"type": "string", "description": "Optional modifier name."},
                "params": {"type": "object", "description": "Property name -> value map applied to the new modifier.", "additionalProperties": True},
            },
            "required": ["object", "type"],
        },
    },
    {
        "name": "add_geo_nodes",
        "description": (
            "Attach a version-safe Geometry Nodes preset modifier to a MESH or CURVE object. Presets: "
            "'scatter_on_faces' (Poisson-disk scatter of a source/instance cube on mesh faces), "
            "'array_along_curve' (resample curve or an X-axis line and instance along it), "
            "'instance_points' (replace mesh vertices with instances), 'grid_array' (instanced XY grid). "
            "Replaces any modifier of the same name. Visible in get_scene_info(detail='full') as a NODES "
            "modifier with its node_group name."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Target MESH or CURVE object."},
                "preset": {"type": "string", "enum": ["scatter_on_faces", "array_along_curve", "instance_points", "grid_array"]},
                "source": {"type": "string", "description": "Optional MESH object to instance; defaults to a unit cube sized by `size`."},
                "density": {"type": "number", "minimum": 0.01, "description": "scatter_on_faces max density (default 20)."},
                "distance": {"type": "number", "minimum": 0.001, "description": "scatter_on_faces minimum distance between points (default 0.35)."},
                "count": {"type": "integer", "minimum": 1, "maximum": 500, "description": "array_along_curve resample count (default 12)."},
                "size": {"type": "number", "minimum": 0.001, "description": "Half-extent of the default cube instance (default 0.15)."},
                "seed": {"type": "integer", "description": "Random seed for scatter (default 42)."},
                "spacing": {"type": "number", "minimum": 0.01, "description": "grid_array spacing (default 1.0)."},
                "count_x": {"type": "integer", "minimum": 1, "maximum": 100, "description": "grid_array columns (default 4)."},
                "count_y": {"type": "integer", "minimum": 1, "maximum": 100, "description": "grid_array rows (default 4)."},
                "length": {"type": "number", "minimum": 0.01, "description": "Fallback line length for array_along_curve on a mesh (default 5.0)."},
                "realize": {"type": "boolean", "description": "Append Realize Instances to the graph (default false)."},
                "name": {"type": "string", "description": "Modifier name (default 'ShadevaneGN_<preset>')."},
            },
            "required": ["object", "preset"],
        },
    },
    {
        "name": "edit_material_nodes",
        "description": (
            "Apply a procedural material graph recipe, replacing the material's node tree with a "
            "version-safe shader graph. Recipes: 'triplanar_mapping' (normal-weighted triplanar noise), "
            "'gradient_ramp' (axis gradient mapped through a colour ramp), 'emissive_mask' (noise-thresholded "
            "emission mask), 'pbr_surface' (macro albedo + cavity AO, per-pixel roughness variation, "
            "micro bump/normal relief and optional true displacement). Creates the material if needed; "
            "optionally assign it to one or more objects."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "material": {"type": "string", "description": "Material name (created if it does not exist)."},
                "recipe": {"type": "string",
                           "enum": ["triplanar_mapping", "gradient_ramp", "emissive_mask", "pbr_surface"]},
                "color_a": _color(_COLOR_DESC + " Default '#6b5a45'."),
                "color_b": _color(_COLOR_DESC + " Default '#d9c5a0'."),
                "scale": {"type": "number", "minimum": 0.01, "description": "Noise/projection scale (default 8.0)."},
                "roughness": {"type": "number", "minimum": 0, "maximum": 1,
                              "description": "Principled BSDF roughness (default 0.5); pbr_surface adds +/-0.2 variation."},
                "strength": {"type": "number", "minimum": 0, "description": "emissive_mask emission strength / pbr_surface bump strength (default 2.0)."},
                "threshold": {"type": "number", "minimum": 0.05, "maximum": 0.95, "description": "emissive_mask cutoff (default 0.6)."},
                "axis": {"type": "string", "enum": ["X", "Y", "Z"], "description": "gradient_ramp axis (default Z)."},
                "displacement": {"type": "number", "minimum": 0,
                                 "description": "pbr_surface true displacement scale in metres (0 = bump only, default 0). Requires subdivided geometry."},
                "assign_to": {
                    "type": ["string", "array"],
                    "items": {"type": "string"},
                    "description": "Object name or list of object names to assign the material to.",
                },
            },
            "required": ["material", "recipe"],
        },
    },
    {
        "name": "apply_pbr_material",
        "description": (
            "Wire a local PBR texture set into a Principled BSDF material — base color (albedo), "
            "roughness, metallic, tangent-space normal map, AO, height/displacement, and packed "
            "ARM/ORM maps (R=AO, G=Roughness, B=Metallic). Data maps are set to Non-Color and the "
            "normal map goes through a Normal Map node. Relative paths resolve against the bridge "
            "output folder; absolute paths are used as-is. No network access: download CC0 sets "
            "from Poly Haven / ambientCG first (see references/asset-libraries.md)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Material name (created or replaced)."},
                "base_color": {"type": "string", "description": "Path to albedo/base colour image (sRGB)."},
                "roughness": {"type": "string", "description": "Path to roughness map (Non-Color)."},
                "metallic": {"type": "string", "description": "Path to metallic map (Non-Color)."},
                "normal": {"type": "string", "description": "Path to tangent-space normal map (Non-Color)."},
                "ao": {"type": "string", "description": "Path to ambient occlusion map (Non-Color)."},
                "displacement": {"type": "string", "description": "Path to height/displacement map (Non-Color)."},
                "arm": {"type": "string", "description": "Path to packed AO/Roughness/Metallic map (R=AO, G=Rough, B=Metal)."},
                "uv_scale": {"type": "number", "minimum": 0.001, "description": "UV tiling multiplier (default 1.0)."},
                "normal_strength": {"type": "number", "minimum": 0, "description": "Normal Map node strength (default 1.0)."},
                "ao_strength": {"type": "number", "minimum": 0, "maximum": 1,
                                "description": "How strongly AO darkens base colour (default 0.5)."},
                "displacement_scale": {"type": "number",
                                       "description": "Displacement scale in metres; negative inverts (default 0.05)."},
                "true_displacement": {"type": "boolean",
                                      "description": "Enable Cycles 'BOTH' displacement (moves geometry; needs subdivisions)."},
                "color": _color(_COLOR_DESC + " Fallback tint when no base_color map is given."),
                "roughness_default": {"type": "number", "minimum": 0, "maximum": 1,
                                      "description": "Fallback roughness when no roughness map is given (default 0.5)."},
                "metallic_default": {"type": "number", "minimum": 0, "maximum": 1,
                                     "description": "Fallback metallic when no metallic map is given (default 0.0)."},
                "assign_to": {
                    "type": ["string", "array"],
                    "items": {"type": "string"},
                    "description": "Object name or list of object names to assign the material to.",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "optimize_mesh",
        "description": (
            "Decimate a mesh to a triangle budget (or ratio) and optionally generate LOD copies "
            "for game engines. Modifiers are baked using the data API (headless-safe); by default "
            "the object's mesh is replaced, or set keep_original=true to create a <name>_OPT object "
            "instead. LODs are named <name>_LOD1..N, hidden in render, and flagged with "
            "shadevane_lod / shadevane_lod_base custom properties."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Mesh object to optimize."},
                "target_triangles": {"type": "integer", "minimum": 1,
                                    "description": "Maximum triangle budget (takes precedence over ratio)."},
                "ratio": {"type": "number", "minimum": 0.001, "maximum": 1,
                          "description": "Decimation ratio if target_triangles is not given."},
                "lod_count": {"type": "integer", "minimum": 0, "maximum": 8,
                              "description": "Number of LOD copies to generate (default 0)."},
                "lod_floor": {"type": "number", "minimum": 0.01, "maximum": 0.95,
                              "description": "Minimum LOD triangle fraction of the optimized mesh (default 0.2)."},
                "keep_original": {"type": "boolean", "description": "Create a copy instead of replacing the mesh."},
            },
            "required": ["object"],
        },
    },
    {
        "name": "create_collision_mesh",
        "description": (
            "Create a named collision proxy object aligned with a mesh, for Unity/Unreal/Godot export. "
            "Supports CONVEX_HULL (default, named <object>_UCX), BOX (bounding box, <object>_UBX), "
            "and MESH_COPY (<object>_COL). Flagged with shadevane_collision and "
            "shadevane_collision_source custom properties; hidden from render by default."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Source mesh object."},
                "shape": {"type": "string", "enum": ["CONVEX_HULL", "BOX", "MESH_COPY"],
                          "description": "Collision geometry type (default CONVEX_HULL)."},
                "name": {"type": "string", "description": "Override the generated collider object name."},
                "hide_render": {"type": "boolean", "description": "Hide the collider from renders (default true)."},
            },
            "required": ["object"],
        },
    },
    {
        "name": "pack_uvs",
        "description": (
            "Generate a non-overlapping UV atlas by grouping connected faces by dominant normal "
            "axis and shelf-packing the islands with a margin. Pure data-API operation (no edit-mode "
            "context), safe in background mode."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Mesh object to unwrap."},
                "island_margin": {"type": "number", "minimum": 0, "maximum": 0.2,
                                  "description": "UV-space padding between islands (default 0.02)."},
                "uv_layer": {"type": "string", "description": "UV layer name to write (default active or UVMap)."},
            },
            "required": ["object"],
        },
    },
    {
        "name": "create_camera",
        "description": "Create a camera. Give `look_at` (world point to aim at) or `rotation` in degrees. Becomes the scene camera when make_active is true or none exists.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Camera name (default 'Camera')."},
                "location": _vec3("Camera position [x, y, z] (default [7, -7, 5])."),
                "look_at": _vec3("World point the camera should point at."),
                "rotation": _vec3("Explicit rotation in degrees (overrides look_at)."),
                "lens": {"type": "number", "minimum": 1, "description": "Focal length in mm (default 50)."},
                "make_active": {"type": "boolean", "description": "Make this the scene's active render camera (default true)."},
                "collection": {"type": "string"},
            },
        },
    },
    {
        "name": "add_light",
        "description": "Create a light. POINT/SPOT/AREA energy is in Watts (default 1000); SUN energy is irradiance (default 3.0). Use look_at to aim SPOT/AREA lights.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["POINT", "SUN", "SPOT", "AREA"], "description": "Light type (default POINT)."},
                "name": {"type": "string"},
                "location": _vec3("Light position [x, y, z] (default [4, -4, 6])."),
                "look_at": _vec3("World point to aim at (for SPOT / AREA / SUN)."),
                "rotation": _vec3("Explicit rotation in degrees (overrides look_at)."),
                "energy": {"type": "number", "minimum": 0, "description": "Power in Watts (SUN: irradiance, default 3.0)."},
                "color": _color(_COLOR_DESC + " Default '#ffffff'."),
                "size": {"type": "number", "description": "AREA: square size in metres. POINT/SPOT: radius of the emitting sphere."},
                "spot_size_deg": {"type": "number", "description": "SPOT cone angle in degrees."},
                "collection": {"type": "string"},
            },
        },
    },
    {
        "name": "set_render_settings",
        "description": "Update render and output settings (engine, resolution, samples, film transparency, frames, active camera, world colour, output format) and return the resulting configuration.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "engine": {"type": "string", "description": "'CYCLES' (ray traced, best quality), 'EEVEE' (fast realtime), or 'WORKBENCH'."},
                "resolution_x": {"type": "integer", "minimum": 1},
                "resolution_y": {"type": "integer", "minimum": 1},
                "resolution_percentage": {"type": "integer", "minimum": 1, "maximum": 1000},
                "samples": {"type": "integer", "minimum": 1, "description": "Render samples for the active engine (Cycles: scene.cycles.samples, EEVEE: taa_render_samples)."},
                "film_transparent": {"type": "boolean", "description": "Transparent background instead of the world colour."},
                "fps": {"type": "integer", "minimum": 1},
                "frame_start": {"type": "integer"},
                "frame_end": {"type": "integer"},
                "frame_current": {"type": "integer"},
                "camera": {"type": "string", "description": "Name of the camera object to use for rendering."},
                "output_format": {"type": "string", "enum": ["PNG", "JPEG", "BMP", "TIFF", "WEBP"]},
                "world_color": _color("World background colour."),
                "world_strength": {"type": "number", "minimum": 0, "description": "World background brightness (0 = black)."},
            },
        },
    },
    {
        "name": "render_image",
        "description": (
            "Render a still image of the current scene (uses the scene camera unless `camera` is given) and "
            "return the saved file path. Resolution/engine/samples can be overridden for this render. "
            "Set include_image=true to also receive the rendered picture so you can inspect it visually."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "filepath": {"type": "string", "description": "Output image path. Relative paths go to the bridge output folder; default is a timestamped PNG there."},
                "camera": {"type": "string", "description": "Camera object name to render from."},
                "resolution_x": {"type": "integer", "minimum": 1},
                "resolution_y": {"type": "integer", "minimum": 1},
                "engine": {"type": "string", "description": "'CYCLES', 'EEVEE' or 'WORKBENCH'."},
                "samples": {"type": "integer", "minimum": 1},
                "frame": {"type": "integer", "description": "Frame to render (default: current frame)."},
                "film_transparent": {"type": "boolean"},
                "include_image": {"type": "boolean", "description": "Also return the rendered image as an image block (default false)."},
                "timeout": {"type": "number", "description": "Seconds to wait for the render (default 600)."},
            },
        },
        "timeout": 600,
    },
    {
        "name": "get_viewport_screenshot",
        "description": (
            "Capture the current 3D Viewport exactly as the user sees it (what you see in the viewport: solid/"
            "material preview, overlays, camera view). Returns the PNG path plus an image block. Requires the "
            "Blender GUI; in background mode use render_image instead. Call it after building or changing "
            "something to visually verify the result."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_size": {"type": "integer", "minimum": 64, "maximum": 8192, "description": "Longest side of the returned image in pixels (default 1200; larger shots are downscaled)."},
                "filepath": {"type": "string", "description": "Where to save the PNG (default: timestamped file in the output folder)."},
                "timeout": {"type": "number", "description": "Seconds to wait (default 60)."},
            },
        },
        "timeout": 60,
    },
    {
        "name": "export_scene",
        "description": "Export the scene (or only the selected objects) to glb, gltf, fbx, obj or stl and return the file path and size.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filepath": {"type": "string", "description": "Destination path. Relative paths go to the bridge output folder; the extension is fixed to match the format."},
                "format": {"type": "string", "enum": ["glb", "gltf", "fbx", "obj", "stl"], "description": "Export format (default: from the file extension, else glb)."},
                "selected_only": {"type": "boolean", "description": "Export only selected objects (default false = whole scene)."},
                "apply_modifiers": {"type": "boolean", "description": "Apply modifiers to the exported mesh (default true)."},
                "timeout": {"type": "number", "description": "Seconds to wait (default 300)."},
            },
            "required": ["filepath"],
        },
        "timeout": 300,
    },
    {
        "name": "import_scene",
        "description": "Import a 3D file (glb, gltf, fbx, obj, stl) into the current scene. Returns the names of the newly created objects.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filepath": {"type": "string", "description": "Absolute path of the file to import."},
                "format": {"type": "string", "enum": ["glb", "gltf", "fbx", "obj", "stl"], "description": "Format (default: from the file extension)."},
                "timeout": {"type": "number", "description": "Seconds to wait (default 300)."},
            },
            "required": ["filepath"],
        },
        "timeout": 300,
    },
    {
        "name": "save_blend",
        "description": "Save the current scene as a .blend file (Save As when `filepath` is given, otherwise save in place).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filepath": {"type": "string", "description": "Destination .blend path. Relative paths go to the bridge output folder. Omit to save over the currently open file."},
                "timeout": {"type": "number", "description": "Seconds to wait (default 300)."},
            },
        },
        "timeout": 300,
    },
    {
        "name": "select_objects",
        "description": "Select objects and/or set the active object (useful before export_scene with selected_only, or to frame something in the viewport).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "names": {"type": "array", "items": {"type": "string"}, "description": "Objects to select."},
                "active": {"type": "string", "description": "Object to make active."},
                "deselect_all": {"type": "boolean", "description": "Deselect everything else first (default true)."},
            },
        },
    },
    {
        "name": "render_multiview",
        "description": (
            "Render the current scene from several angles in one call for visual inspection "
            "(default: three_quarter, front, top). Automatically frames visible mesh objects "
            "with a temporary camera, then restores the original camera and render settings. "
            "layout='separate' (default) returns one image block per view; layout='sheet' composites "
            "the views into a labelled contact-sheet PNG (columns, cell_size) and returns a single "
            "image block. Set include_image=true to receive the image(s)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "views": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["three_quarter", "front", "back", "right", "left", "top", "bottom"]},
                    "description": "Angles to render (default ['three_quarter', 'front', 'top']).",
                },
                "layout": {"type": "string", "enum": ["separate", "sheet"], "description": "'separate' = one image per view (default); 'sheet' = one labelled contact-sheet PNG plus the individual files."},
                "columns": {"type": "integer", "minimum": 1, "maximum": 7, "description": "Grid columns for layout='sheet' (default 3; clamped to the number of views)."},
                "cell_size": {"type": "integer", "minimum": 16, "description": "Cell width in pixels for layout='sheet' (default: rendered width; height follows the render aspect ratio)."},
                "target": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "World point [x, y, z] to aim at; defaults to the bounding-box centre of visible meshes."},
                "distance": {"type": "number", "minimum": 0.1, "description": "Camera distance in metres; defaults to ~1.4x the scene diagonal."},
                "name_prefix": {"type": "string", "description": "Filename prefix when 'filepath' is omitted (default 'inspect_<timestamp>')."},
                "filepath": {"type": "string", "description": "Directory or output filename stem for the rendered view PNGs."},
                "resolution_x": {"type": "integer", "minimum": 1},
                "resolution_y": {"type": "integer", "minimum": 1},
                "samples": {"type": "integer", "minimum": 1},
                "engine": {"type": "string", "description": "'CYCLES', 'EEVEE' or 'WORKBENCH'."},
                "include_image": {"type": "boolean", "description": "Also return the rendered image(s) as image blocks (one per view, or one sheet for layout='sheet')."},
            },
        },
        "timeout": 600,
    },
    {
        "name": "render_turntable",
        "description": (
            "Render a turntable orbit around the subject and encode an MP4 video using Blender's "
            "built-in FFmpeg output (no external tools needed). Creates a temporary orbit rig, renders "
            "`frames` frames at `fps` (linear, seamless loop for a 360 degree angle), then removes the "
            "rig and restores the original camera and render settings. Set include_image=true to also "
            "receive a mid-orbit poster still as an image block."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "frames": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "Number of frames in the loop (default 24)."},
                "fps": {"type": "integer", "minimum": 1, "maximum": 120, "description": "Frames per second (default 24)."},
                "angle": {"type": "number", "description": "Total orbit angle in degrees (default 360 for a seamless loop)."},
                "elevation": {"type": "number", "minimum": -89, "maximum": 89, "description": "Camera elevation above the target in degrees (default 20)."},
                "target": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "World point [x, y, z] to orbit around; defaults to the bounding-box centre of visible meshes."},
                "distance": {"type": "number", "minimum": 0.1, "description": "Orbit radius in metres; defaults to ~1.4x the scene diagonal."},
                "filepath": {"type": "string", "description": "Output .mp4 path (relative paths go to the bridge output folder); default is a timestamped MP4 there."},
                "name_prefix": {"type": "string", "description": "Filename prefix when 'filepath' is omitted (default 'turntable_<timestamp>')."},
                "resolution_x": {"type": "integer", "minimum": 1, "description": "Video width in pixels (default 640)."},
                "resolution_y": {"type": "integer", "minimum": 1, "description": "Video height in pixels (default 400)."},
                "samples": {"type": "integer", "minimum": 1, "description": "Render samples per frame (default 24)."},
                "engine": {"type": "string", "description": "'CYCLES', 'EEVEE' or 'WORKBENCH'."},
                "include_image": {"type": "boolean", "description": "Also return a mid-orbit poster still as an image block (default false)."},
                "timeout": {"type": "number", "description": "Seconds to wait for the animation render (default 900)."},
            },
        },
        "timeout": 900,
    },
    {
        "name": "keyframe_object",
        "description": (
            "Insert or delete a keyframe on an object's location, rotation_euler (degrees) or scale at a "
            "given frame, with BEZIER / LINEAR / CONSTANT interpolation. Combine with "
            "set_render_settings(frame_start/frame_end/fps) and render_image(frame=...) or "
            "render_turntable to preview animation."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["name", "frame"],
            "properties": {
                "name": {"type": "string", "description": "Object name."},
                "frame": {"type": "integer", "description": "Frame number for the keyframe."},
                "channel": {"type": "string", "enum": ["location", "rotation_euler", "scale"], "description": "Property to keyframe (default 'location')."},
                "value": {"description": "Value to keyframe: [x, y, z] (rotation in degrees). A single number works for scale (uniform) and rotation_euler (rotation about Z, degrees). Not needed when delete=true."},
                "interpolation": {"type": "string", "enum": ["BEZIER", "LINEAR", "CONSTANT"], "description": "Interpolation from this keyframe to the next (default 'BEZIER')."},
                "delete": {"type": "boolean", "description": "Delete the keyframe at 'frame' instead of inserting (default false)."},
            },
        },
    },
    {
        "name": "compare_renders",
        "description": (
            "Build a labelled side-by-side before/after PNG from two image files (e.g. an earlier "
            "preview and the fixed render) so you can judge the change in one image. Both sides are "
            "scaled to the same size; returns the PNG path, and with include_image=true the image itself."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["before", "after"],
            "properties": {
                "before": {"type": "string", "description": "Path to the 'before' image (PNG/JPEG)."},
                "after": {"type": "string", "description": "Path to the 'after' image (PNG/JPEG)."},
                "filepath": {"type": "string", "description": "Output PNG path, or a directory; default is a timestamped PNG in the bridge output folder."},
                "labels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2, "description": "Two labels drawn above the images (default ['BEFORE', 'AFTER'])."},
                "cell_size": {"type": "integer", "minimum": 16, "description": "Width of each side in pixels (default: width of the 'before' image)."},
                "include_image": {"type": "boolean", "description": "Also return the comparison image as an image block (default false)."},
                "timeout": {"type": "number", "description": "Seconds to wait (default 120)."},
            },
        },
    },
    {
        "name": "create_checkpoint",
        "description": (
            "Save a .blend snapshot copy of the current scene without changing the open file. "
            "Use before large or destructive edits; roll back later with restore_checkpoint(name=...)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short label for the checkpoint (default timestamped)."},
                "filepath": {"type": "string", "description": "Absolute .blend path; relative paths go to the bridge output folder."},
            },
        },
        "timeout": 300,
    },
    {
        "name": "list_checkpoints",
        "description": "List checkpoints created via create_checkpoint in this bridge session, with existence and size.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "Maximum checkpoints to return (default 20)."}},
        },
    },
    {
        "name": "restore_checkpoint",
        "description": (
            "Roll the open Blender session back to a checkpoint saved with create_checkpoint (by name) "
            "or any .blend path (filepath). A safety copy of the current scene is saved first unless "
            "safety_copy=false, so a wrong rollback can itself be undone. The reply is sent before the "
            "file opens; the reopen runs on the next bridge tick, so call ping (file, last_restore.ok) "
            "or get_scene_info afterwards to confirm the restored scene."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Checkpoint name from list_checkpoints (or its .blend basename)."},
                "filepath": {"type": "string", "description": "Path to a .blend to open instead of a session checkpoint; relative paths resolve in the bridge output folder."},
                "safety_copy": {"type": "boolean", "description": "Save a pre-restore copy of the current scene first (default true); pass false to skip."},
            },
        },
        "timeout": 300,
    },
    {
        "name": "get_request_history",
        "description": (
            "Return recent mutating requests (method, request_id, timestamp, ok/error) for auditing "
            "and checkpoint planning. Never includes tokens."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "Maximum entries to return (default 25)."}},
        },
    },
    {
        "name": "get_request_status",
        "description": (
            "Look up a client-supplied request_id: returns status (queued/running/done/failed/cancelled), "
            "timestamps, ok/error and a compact result summary. Use after a timed-out call to find out "
            "whether Blender finished the work; up to 200 recent ids are tracked per bridge session."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["request_id"],
            "properties": {
                "request_id": {"type": "string", "description": "The id passed to a mutating tool call (see get_request_history)."},
            },
        },
    },
    {
        "name": "validate_scene",
        "description": (
            "Audit visible meshes for floating objects, significant bounding-box intersections, "
            "missing materials, degenerate scale and leftover temp objects. Read-only; returns "
            "concrete fix hints. Bounding boxes are approximate - confirm findings with render_multiview."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_objects": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "Maximum meshes to check (default 300)."},
                "ground_tolerance": {"type": "number", "minimum": 0, "description": "Gap in metres above support before flagging floating (default 0.05)."},
                "intersection_tolerance": {"type": "number", "minimum": 0.001, "description": "Minimum overlap in metres to count as an intersection (default 0.02)."},
                "include_bounds": {"type": "boolean", "description": "Include world-space bounding boxes for every checked mesh."},
            },
        },
    },
    {
        "name": "scatter_objects",
        "description": (
            "Seeded procedural scatter of an existing mesh object or a primitive type, with optional "
            "raycast snapping onto a target surface, minimum XY spacing, rotation/scale jitter and "
            "linked mesh instances. Use for pebbles, grass, debris, trees, repeated bricks or props."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["source"],
            "properties": {
                "source": {"type": "string", "description": "Existing mesh object name, or a primitive type: cube, sphere, ico_sphere, cylinder, cone, plane, torus, monkey."},
                "count": {"type": "integer", "minimum": 1, "maximum": 300, "description": "Number of objects to place (default 10)."},
                "seed": {"type": "integer", "description": "Deterministic RNG seed (default 42); reuse for reproducible layouts."},
                "area": {"description": "[xmin, xmax, ymin, ymax] or {'x': [min, max], 'y': [min, max]} (default [-5, 5, -5, 5])."},
                "surface": {"type": "string", "description": "Name of a mesh to raycast onto from above (e.g. 'Ground' or 'Road'); omit to place at z_offset."},
                "min_distance": {"type": "number", "minimum": 0, "description": "Minimum XY distance between placed objects in metres (default 0)."},
                "z_offset": {"type": "number", "description": "Offset added to the snapped or default Z height (default 0)."},
                "rotation_jitter": {"type": "number", "minimum": 0, "description": "Random Z rotation in degrees, +/- (default 15)."},
                "scale_min": {"type": "number", "minimum": 0.01, "description": "Minimum uniform scale (default 0.85)."},
                "scale_max": {"type": "number", "minimum": 0.01, "description": "Maximum uniform scale (default 1.15)."},
                "name_prefix": {"type": "string", "description": "Prefix for placed object names (default '<source>_')."},
                "collection": {"type": "string", "description": "Move placed objects into this collection (created if missing)."},
                "material": {"description": "Material name, hex colour or RGB list applied to the scatter template."},
                "instance": {"type": "boolean", "description": "Share one mesh among all copies (default true); false gives each its own mesh."},
                "auto_checkpoint": {"type": "boolean", "description": "For large scatters (count >= 20), save a checkpoint copy first (default false; also on when the add-on preference is enabled)."},
            },
        },
        "timeout": 300,
    },
    {
        "name": "build_material",
        "description": (
            "Create a procedural weathered Principled BSDF material from a named preset with "
            "noise-driven colour, roughness and bump variation (brick and cracked plaster include "
            "dedicated patterns). Optionally assign it to one or more objects."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {"type": "string", "description": "Material name (created or updated)."},
                "preset": {
                    "type": "string",
                    "enum": ["plaster", "cracked_plaster", "weathered_wood", "rusty_metal", "asphalt",
                             "concrete", "brick", "fabric", "foliage", "dirty_glass", "puddle"],
                    "description": "Procedural recipe (default 'plaster').",
                },
                "color": {"description": "Override base colour: hex '#rrggbb' or linear [r, g, b]."},
                "roughness": {"type": "number", "minimum": 0, "maximum": 1, "description": "Override base roughness."},
                "metallic": {"type": "number", "minimum": 0, "maximum": 1, "description": "Override metallic."},
                "noise_scale": {"type": "number", "minimum": 0.1, "description": "Override procedural texture scale."},
                "dirt": {"type": "number", "minimum": 0, "maximum": 1, "description": "Override grime amount (0 = clean base colour)."},
                "bump": {"type": "number", "minimum": 0, "description": "Override bump strength (0 = flat)."},
                "assign_to": {"description": "Object name or list of object names to assign this material to."},
            },
        },
    },
    {
        "name": "set_atmosphere",
        "description": (
            "Apply a complete mood preset in one call: world colour/strength, a dedicated sun light, "
            "optional distance haze (world volume scatter) and colour-management exposure. "
            "Creates or updates 'ShadevaneAtmosSun' without touching other lights."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {
                    "type": "string",
                    "enum": ["dusk", "overcast", "daylight", "golden_hour", "neon_night", "abandoned"],
                    "description": "Mood preset (default 'dusk').",
                },
                "world_color": {"description": "Override world background colour (hex or linear RGB)."},
                "world_strength": {"type": "number", "minimum": 0, "description": "Override world strength."},
                "sun_energy": {"type": "number", "minimum": 0, "description": "Override sun energy."},
                "sun_color": {"description": "Override sun colour (hex or linear RGB)."},
                "sun_rotation": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "Sun Euler rotation in degrees [x, y, z]."},
                "fog_density": {"type": "number", "minimum": 0, "description": "Override haze density (0 disables fog)."},
                "fog_color": {"description": "Override haze colour."},
                "exposure": {"type": "number", "description": "Override view exposure (EV)."},
                "create_sun": {"type": "boolean", "description": "Create/update the atmosphere sun (default true)."},
                "create_fog": {"type": "boolean", "description": "Enable world volume haze (default true)."},
            },
        },
    },
    {
        "name": "get_blender_capabilities",
        "description": (
            "Inspect the Blender studio before choosing an approach: Blender version, headless mode, "
            "available render engines, Cycles compute devices, enabled add-ons, Geometry/Shader node "
            "groups, key studio capabilities and Python modules available inside Blender. Call once at "
            "session start so you can use Geometry Nodes, installed add-ons and the full bpy API when "
            "they are the right tool."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ping",
        "description": "Check that Blender is reachable; returns the bridge version, Blender version, open file and active scene.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

TOOL_MAP = {tool["name"]: tool for tool in TOOLS}

# Optional idempotency/status id on every mutating tool. Read-only tools stay clean.
_READ_ONLY_TOOLS = frozenset({
    "ping", "get_scene_info", "get_blender_capabilities", "get_viewport_screenshot",
    "list_checkpoints", "get_request_history", "get_request_status", "render_multiview",
    "render_turntable", "compare_renders", "validate_scene",
})
for _tool in TOOLS:
    if _tool["name"] not in _READ_ONLY_TOOLS:
        _tool["inputSchema"].setdefault("properties", {})["request_id"] = {
            "type": "string", "minLength": 1, "maxLength": 128,
            "description": (
                "Optional client-supplied id for idempotency and status tracking. Reusing the same "
                "id (with the same arguments) returns the original result instead of re-running; "
                "check progress with get_request_status. Up to 200 recent ids are kept."
            ),
        }

INSTRUCTIONS = (
    "You control a live Blender session through these tools. Start with get_scene_info to see what exists "
    "and get_blender_capabilities to learn the Blender version, installed add-ons, engines and devices. "
    "You have the WHOLE Blender studio: high-level tools (create_primitive, modify_object, add_modifier, "
    "add_geo_nodes, create_material, edit_material_nodes, apply_pbr_material, build_material, "
    "assign_material, scatter_objects, optimize_mesh, create_collision_mesh, pack_uvs, create_camera, "
    "add_light, set_render_settings, set_atmosphere, render_image, render_multiview, render_turntable, "
    "keyframe_object, compare_renders), plus run_python with full bpy/bmesh/mathutils access for Geometry "
    "Nodes, custom shader/compositor graphs, sculpt/remesh, rigging, simulation, VSE and installed "
    "add-ons. Choose the right subsystem for the job; do not force everything through primitives. "
    "Match fidelity to the request: 'highly detailed, realistic, photoreal, lifelike' locks photoreal "
    "and forbids stylized/toy shortcuts — see shadevane://references/fidelity-and-realism and "
    "shadevane://references/real-world-references; cite real references before modeling. "
    "For believable surfaces use PBR maps, not flat colours: vary roughness per pixel, keep metallic "
    "near 0 (dielectric) or 1 (conductor), use normal maps for micro-relief, AO/cavity for crevices, "
    "and true displacement for silhouette/height — see shadevane://references/pbr-materials. "
    "For complex builds: create_checkpoint before big edits, validate_scene to catch floating/clipping "
    "geometry, render_multiview(include_image=true) to inspect several angles (layout='sheet' gives one "
    "contact-sheet image) plus close-ups, compare_renders(before, after) to judge a fix, then fix what "
    "you see. Never declare photoreal work done while it reads as a stylized 3D model. "
    "If a build goes wrong, restore_checkpoint(name=...) reopens the snapshot in the same session "
    "(a safety copy of the current scene is saved first); delete_objects and large scatter_objects "
    "accept auto_checkpoint=true for the same protection. "
    "Pass request_id on mutating calls for idempotent retries and use get_request_status(request_id) "
    "to check whether a timed-out render actually finished; get_request_history lists recent ids. "
    "Units are metres, rotations are in degrees, colours are hex strings like '#ff8800' or linear RGB lists. "
    "Relative file paths are written to the bridge's output folder; absolute paths are used as-is. "
    "Errors come back as tool results with isError=true - read them and adjust. "
    "Changes apply immediately to the open scene; use save_blend to persist when asked. "
    "Reference guides are MCP resources (shadevane://references/<name>); category skills "
    "(skill_*), agent roles (agent_*) and task templates are MCP prompts when your client supports them. "
    "For detailed builds use the production multi-agent workflow in "
    "shadevane://references/multi-agent-workflow with a single-writer phase order and an independent "
    "review-qa pass. Never download/install add-ons or change global preferences without user approval."
)


# ---------------------------------------------------------------------------
# Content: references as MCP resources, task templates as MCP prompts
# ---------------------------------------------------------------------------

RESOURCE_URI_PREFIX = "shadevane://references/"
CONTENT_ENV = "SHADEVANE_CONTENT_DIR"
PROMPT_ARGUMENTS = [
    {
        "name": "details",
        "description": "Optional extra context appended to the prompt (subject, style, file paths, constraints).",
        "required": False,
    },
]


def _content_roots():
    """Folders that may contain references/ and prompts/ near this server file.

    Works for a repo checkout (mcp_server/ -> repo root with references/ + templates/prompts/),
    a bundled skill or plugin skill (scripts/ -> skill root with references/ + prompts/), the
    Claude Code plugin's server copy (server/ -> plugin root's skills/shadevane/) and the .mcpb
    desktop extension (server/ -> bundle root with references/ + prompts/).
    """
    here = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(here)
    roots = []
    env = os.environ.get(CONTENT_ENV, "").strip()
    if env:
        roots.append(env)
    roots.append(here)
    roots.append(parent)
    roots.append(os.path.join(parent, "skills", "shadevane"))
    roots.append(os.path.dirname(parent))
    out, seen = [], set()
    for root in roots:
        if not root:
            continue
        norm = os.path.normpath(root)
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _strip_frontmatter(text):
    """Remove YAML frontmatter (--- ... ---) from a SKILL.md / agent prompt."""
    if not text.startswith("---"):
        return text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            return "\n".join(lines[index + 1:]).lstrip("\n")
    return text


def _first_heading(text, fallback):
    text = _strip_frontmatter(text)
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip() or fallback
    return fallback


def _first_summary(text):
    """First descriptive line after the heading, with markdown emphasis stripped."""
    started = False
    for line in _strip_frontmatter(text).splitlines():
        stripped = line.strip()
        if not started:
            if stripped.startswith("#"):
                started = True
            continue
        if not stripped or stripped.startswith(("#", "```", "|", "---", ">")):
            continue
        summary = stripped.replace("**", "").replace("`", "")
        if len(summary) > 180:
            summary = summary[:177].rstrip() + "..."
        return summary
    return ""


def _discover_references():
    """Ordered mapping {name: path} of reference markdown files found near the server."""
    found = {}
    for root in _content_roots():
        folder = os.path.join(root, "references")
        if not os.path.isdir(folder):
            continue
        try:
            entries = sorted(os.listdir(folder))
        except OSError:
            continue
        for entry in entries:
            if not entry.lower().endswith(".md"):
                continue
            found.setdefault(entry[:-3], os.path.join(folder, entry))
    return found


def _prompt_name(stem, namespace=""):
    """MCP prompt name: lowercase, hyphens -> underscores, optional namespace prefix."""
    clean = stem[:-3] if stem.lower().endswith(".md") else stem
    clean = clean.replace("-", "_").lower()
    return f"{namespace}_{clean}" if namespace else clean


def _discover_prompts():
    """Ordered mapping {name: path} of task templates, category skills and agent roles.

    Templates live in prompts/ or templates/prompts/; category skills in skills/<category>/SKILL.md
    (exposed as skill_<category>); agent roles in agents/<role>.md (exposed as agent_<role>).
    One canonical markdown file per prompt — no duplicated content between repo and bundles.
    """
    found = {}
    for root in _content_roots():
        for sub in (("prompts",), ("templates", "prompts")):
            folder = os.path.join(root, *sub)
            if not os.path.isdir(folder):
                continue
            try:
                entries = [e for e in sorted(os.listdir(folder)) if e.lower().endswith(".md")]
            except OSError:
                continue
            for entry in entries:
                found.setdefault(entry[:-3], os.path.join(folder, entry))
            if entries:
                break
        skills = os.path.join(root, "skills")
        if os.path.isdir(skills):
            try:
                for category in sorted(os.listdir(skills)):
                    if category == "shadevane":  # Claude plugin's own SKILL.md wrapper, not a category skill
                        continue
                    skill_md = os.path.join(skills, category, "SKILL.md")
                    if os.path.isfile(skill_md):
                        found.setdefault(_prompt_name(category, "skill"), skill_md)
            except OSError:
                pass
        agents = os.path.join(root, "agents")
        if os.path.isdir(agents):
            try:
                for entry in sorted(os.listdir(agents)):
                    if entry.lower().endswith(".md"):
                        found.setdefault(_prompt_name(entry, "agent"), os.path.join(agents, entry))
            except OSError:
                pass
    return found


def _resources_list():
    resources = []
    for name, path in _discover_references().items():
        text = _read_text(path)
        if text is None:
            continue
        resources.append({
            "uri": RESOURCE_URI_PREFIX + name,
            "name": name,
            "title": _first_heading(text, name),
            "description": _first_summary(text),
            "mimeType": "text/markdown",
            "size": len(text.encode("utf-8")),
        })
    return resources


def _resources_read(uri):
    if not isinstance(uri, str) or not uri.startswith(RESOURCE_URI_PREFIX):
        return None
    name = uri[len(RESOURCE_URI_PREFIX):].strip().strip("/")
    if name.lower().endswith(".md"):
        name = name[:-3]
    path = _discover_references().get(name)
    if not path:
        return None
    text = _read_text(path)
    if text is None:
        return None
    return {
        "contents": [{
            "uri": RESOURCE_URI_PREFIX + name,
            "mimeType": "text/markdown",
            "text": text,
        }]
    }


def _extract_prompt_body(text):
    """Return the ```text fenced block of a template if present, otherwise the whole document."""
    text = _strip_frontmatter(text)
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip().lower() in ("```text", "```txt", "```"):
            block = []
            for body_line in lines[index + 1:]:
                if body_line.strip() == "```":
                    break
                block.append(body_line)
            body = "\n".join(block).strip()
            if body:
                return body
    return text.strip()


def _prompt_parts(text, fallback_name):
    """Split a prompt template into (title, use_when, prompt_body)."""
    text = _strip_frontmatter(text)
    title = _first_heading(text, fallback_name)
    use_when = ""
    for line in text.splitlines():
        stripped = line.strip()
        low = stripped.lower()
        if low.startswith(("**use when:**", "use when:")):
            use_when = stripped.split(":", 1)[1].strip().strip("*").strip()
            break
    if not use_when:
        use_when = _first_summary(text)
    return title, use_when, _extract_prompt_body(text)


def _prompts_list():
    prompts = []
    for name, path in _discover_prompts().items():
        text = _read_text(path)
        if text is None:
            continue
        title, use_when, _body = _prompt_parts(text, name)
        prompts.append({
            "name": name,
            "title": title,
            "description": use_when,
            "arguments": PROMPT_ARGUMENTS,
        })
    return prompts


def _prompts_get(name, arguments=None):
    if not isinstance(name, str) or not name.strip():
        return None
    path = _discover_prompts().get(name.strip())
    if not path:
        return None
    text = _read_text(path)
    if text is None:
        return None
    title, use_when, body = _prompt_parts(text, name)
    if isinstance(arguments, dict):
        details = arguments.get("details")
        if isinstance(details, str) and details.strip():
            body = body.rstrip() + "\n\nAdditional context from the user:\n" + details.strip()
    return {
        "description": use_when or title,
        "messages": [{"role": "user", "content": {"type": "text", "text": body}}],
    }


# ---------------------------------------------------------------------------
# Tool call handling
# ---------------------------------------------------------------------------

def _tool_error(text):
    return {"content": [{"type": "text", "text": text}], "isError": True}


def _tool_result(name, result):
    image_b64 = None
    extra_images = []
    if isinstance(result, dict):
        if result.get("base64"):
            image_b64 = result.pop("base64")
        if isinstance(result.get("views"), list):
            for item in result["views"]:
                if isinstance(item, dict) and item.get("base64"):
                    b64 = item.pop("base64")
                    path = str(item.get("filepath", "")).lower()
                    mime = "image/jpeg" if path.endswith((".jpg", ".jpeg")) else "image/png"
                    extra_images.append({"type": "image", "data": b64, "mimeType": mime})
    text = json.dumps(result, indent=2, ensure_ascii=False) if not isinstance(result, str) else result
    content = [{"type": "text", "text": text}]
    if image_b64:
        path = str(result.get("filepath", "")).lower() if isinstance(result, dict) else ""
        mime = "image/jpeg" if path.endswith((".jpg", ".jpeg")) else "image/png"
        content.append({"type": "image", "data": image_b64, "mimeType": mime})
    content.extend(extra_images)
    return {"content": content, "isError": False}


def handle_tool_call(params):
    name = params.get("name")
    args = params.get("arguments") or {}
    spec = TOOL_MAP.get(name)
    if spec is None:
        return _tool_error(f"Unknown tool '{name}'. Available tools: {', '.join(sorted(TOOL_MAP))}")
    if not isinstance(args, dict):
        return _tool_error("Tool 'arguments' must be an object.")
    args = dict(args)
    # get_request_status takes request_id as its own argument; other tools treat it
    # as a transport-level idempotency key and strip it from the handler params.
    request_id = args.pop("request_id", None) if name != "get_request_status" else None
    timeout = args.pop("timeout", None) or spec.get("timeout") or DEFAULT_TIMEOUT
    if name in ("render_image", "render_multiview", "render_turntable", "compare_renders"):
        include_image = bool(args.pop("include_image", False))
        if include_image:
            args["return_base64"] = True
    try:
        result = call_bridge(name, args, request_id=request_id, timeout=float(timeout))
    except BridgeUnavailable as exc:
        return _tool_error(str(exc))
    except BridgeError as exc:
        return _tool_error(str(exc))
    return _tool_result(name, result)


# ---------------------------------------------------------------------------
# JSON-RPC / MCP plumbing
# ---------------------------------------------------------------------------

def _error(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _initialize(params):
    requested = params.get("protocolVersion") if isinstance(params, dict) else None
    version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
    capabilities = {"tools": {"listChanged": False}}
    # resources/prompts are optional extras: advertise them only when content is present.
    if _discover_references():
        capabilities["resources"] = {"subscribe": False, "listChanged": False}
    if _discover_prompts():
        capabilities["prompts"] = {"listChanged": False}
    return {
        "protocolVersion": version,
        "capabilities": capabilities,
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        "instructions": INSTRUCTIONS,
    }


def dispatch(msg):
    """Handle one JSON-RPC message.  Returns the response dict, or None for notifications."""
    if not isinstance(msg, dict):
        return _error(None, -32600, "Invalid Request")
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    is_notification = "id" not in msg
    if is_notification and isinstance(method, str) and method.startswith("notifications/"):
        return None
    try:
        if method == "initialize":
            result = _initialize(params)
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = handle_tool_call(params if isinstance(params, dict) else {})
        elif method == "resources/list":
            result = {"resources": _resources_list()}
        elif method == "resources/read":
            uri = params.get("uri") if isinstance(params, dict) else None
            result = _resources_read(uri)
            if result is None:
                if is_notification:
                    return None
                return _error(msg_id, -32002, f"Resource not found: {uri}")
        elif method == "resources/templates/list":
            templates = []
            if _discover_references():
                templates.append({
                    "uriTemplate": "shadevane://references/{name}",
                    "name": "shadevane-references",
                    "description": "Shadevane reference guides (tool cookbook, visual inspection, environment composition, ...).",
                    "mimeType": "text/markdown",
                })
            result = {"resourceTemplates": templates}
        elif method == "prompts/list":
            result = {"prompts": _prompts_list()}
        elif method == "prompts/get":
            pname = params.get("name") if isinstance(params, dict) else None
            pargs = params.get("arguments") if isinstance(params, dict) else None
            result = _prompts_get(pname, pargs)
            if result is None:
                if is_notification:
                    return None
                return _error(msg_id, -32602, f"Unknown prompt: {pname}")
        elif method == "logging/setLevel":
            result = {}
        elif method == "completion/complete":
            result = {"completion": {"values": [], "total": 0, "hasMore": False}}
        else:
            if is_notification:
                return None
            return _error(msg_id, -32601, f"Method not found: {method}")
    except Exception as exc:  # noqa: BLE001
        log("dispatch failed:\n" + traceback.format_exc())
        if is_notification:
            return None
        return _error(msg_id, -32603, f"Internal error: {exc}")
    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _read_message(stream):
    """Read one JSON-RPC message from stdin (newline-delimited JSON)."""
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith(b"content-length:") or low.startswith(b"content-type:"):
            continue  # tolerate LSP-style header lines
        return json.loads(line.decode("utf-8"))


def _write_message(stream, payload):
    data = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    stream.write(data)
    stream.flush()


def serve():
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    log(f"started (pid {os.getpid()}), candidates: {[u for u, _ in _candidates()]}")
    while True:
        try:
            msg = _read_message(stdin)
        except json.JSONDecodeError as exc:
            _write_message(stdout, _error(None, -32700, f"Parse error: {exc}"))
            continue
        if msg is None:
            break
        if isinstance(msg, list):
            responses = [r for r in (dispatch(m) for m in msg) if r is not None]
            if responses:
                _write_message(stdout, responses)
        else:
            resp = dispatch(msg)
            if resp is not None:
                _write_message(stdout, resp)
    log("stdin closed, exiting")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cli_check():
    """--check: verify that the bridge is reachable and print a short scene summary."""
    try:
        info = call_bridge("ping", {}, timeout=10)
        scene = call_bridge("get_scene_info", {"detail": "summary"}, timeout=20)
    except BridgeError as exc:
        print(f"[FAIL] {exc}")
        return 1
    render = scene.get("render") or {}
    print(f"[OK] Connected to Blender {info.get('blender_version')} via bridge {info.get('bridge_version')}")
    print(f"     file: {scene.get('file') or '(unsaved)'} | scene: {scene.get('scene')} | objects: {scene.get('object_count')} | engine: {render.get('engine')}")
    for ob in scene.get("objects", [])[:15]:
        print(f"     - {ob['name']} ({ob['type']}) at {ob['location']}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shadevane MCP server (stdio).")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--check", action="store_true", help="check the connection to Blender and exit")
    args = parser.parse_args(argv)
    if args.version:
        print(f"{SERVER_NAME} {SERVER_VERSION}")
        return 0
    if args.check:
        return cli_check()
    try:
        serve()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
